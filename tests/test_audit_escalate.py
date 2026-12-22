"""tools/audit_escalate.py: one issue per failing scheduled audit (ADR 0016).

The cases are Exchange Calendar's tests/test_cargo_audit_escalate.py,
carried over and run for each of the three tools. Fixtures in
tests/fixtures/audits/:
  cargo_audit_serde_json_1.0.151.json  Exchange Calendar's real cargo audit
                                       report (serde_json 1.0.151, v2.43.2 lock)
  pip_audit_urllib3_1.26.4.json        a real pip-audit -f json run on
                                       urllib3==1.26.4, trimmed to three vulns
  govulncheck_example.json             a govulncheck -json stream built from
                                       its documented message types (config,
                                       progress, osv, finding); IDs are examples
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import audit_escalate as esc  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "audits"
TEXT = {
    "cargo-audit": (FIX / "cargo_audit_serde_json_1.0.151.json").read_text(encoding="utf-8"),
    "govulncheck": (FIX / "govulncheck_example.json").read_text(encoding="utf-8"),
    "pip-audit": (FIX / "pip_audit_urllib3_1.26.4.json").read_text(encoding="utf-8"),
}
VULN = {t: esc.read_report(t, text) for t, text in TEXT.items()}
CLEAN = {
    "cargo-audit": {"vulnerabilities": {"found": False, "count": 0, "list": []},
                    "warnings": {"unmaintained": VULN["cargo-audit"]["warnings"]["unmaintained"]}},
    "govulncheck": [m for m in VULN["govulncheck"]
                    if "finding" not in m or not m["finding"]["trace"][0].get("function")],
    "pip-audit": {"dependencies": [{"name": "pytest", "version": "9.2.0", "vulns": []}], "fixes": []},
}
WARN = {"cargo-audit": ["RUSTSEC-2026-0543"], "govulncheck": ["GO-2099-0002"], "pip-audit": []}
ADVISORIES = {
    "cargo-audit": ["RUSTSEC-2026-0649", "RUSTSEC-2026-0650", "RUSTSEC-2026-0659"],
    "govulncheck": ["GO-2099-0001"],
    "pip-audit": ["PYSEC-2021-108", "PYSEC-2023-192"],
}
TOOLS = sorted(esc.TOOLS)


@pytest.mark.parametrize("tool", TOOLS)
def test_clean_report_no_issue(tool):
    assert esc.decide(tool, CLEAN[tool], 0, issue_open=False) == {
        "tool": tool, "failing": False, "action": "none", "exit_code": 0, "report": True,
        "advisories": [], "warnings": WARN[tool]}


@pytest.mark.parametrize("tool", TOOLS)
def test_clean_report_closes_the_open_issue(tool):
    d = esc.decide(tool, CLEAN[tool], 0, issue_open=True)
    assert d["failing"] is False and d["action"] == "close"


@pytest.mark.parametrize("tool", TOOLS)
def test_vulnerabilities_fail_and_name_the_advisories(tool):
    exit_code = 0 if tool == "govulncheck" else 1      # govulncheck -json exits 0
    d = esc.decide(tool, VULN[tool], exit_code, issue_open=False)
    assert d["failing"] is True and d["action"] == "upsert"
    assert d["advisories"] == ADVISORIES[tool]


@pytest.mark.parametrize("tool, row", [
    ("cargo-audit", "| RUSTSEC-2026-0650 | serde_json | 1.0.151 | >=1.0.157 |"),
    ("govulncheck", "| GO-2099-0001 | stdlib | v1.27.5 | v1.27.6 | Example: request smuggling in net/http \\| chunked |"),
    ("pip-audit", "| PYSEC-2023-192 | urllib3 | 1.26.4 | 1.26.17, 2.0.6 |"),
])
def test_body_lists_ids_package_fix_and_run_url(tool, row):
    d = esc.decide(tool, VULN[tool], 1, issue_open=True)
    body = esc.render_body(tool, VULN[tool], d, "https://github.com/o/r/actions/runs/42")
    assert "Advisories: " + ", ".join(ADVISORIES[tool]) in body
    assert row in body
    assert "Run: https://github.com/o/r/actions/runs/42" in body


def test_cargo_warnings_are_shown_not_counted():
    d = esc.decide("cargo-audit", VULN["cargo-audit"], 1, issue_open=True)
    assert "| yanked | - | serde | 1.0.229 |" in esc.render_body("cargo-audit", VULN["cargo-audit"], d)


def test_govulncheck_imported_only_is_a_warning_not_a_failure():
    d = esc.decide("govulncheck", CLEAN["govulncheck"], 0, issue_open=False)
    assert d["failing"] is False and d["warnings"] == ["GO-2099-0002"]


def test_pip_audit_repeated_ids_count_once_and_skips_are_warnings():
    vulns, _ = esc.advisories("pip-audit", VULN["pip-audit"])
    assert [v["id"] for v in vulns] == ["PYSEC-2021-108", "PYSEC-2023-192"]
    skipped = {"dependencies": [{"name": "local-pkg", "skip_reason": "Dependency not found on PyPI"}]}
    vulns, warns = esc.advisories("pip-audit", skipped)
    assert vulns == [] and warns[0]["kind"] == "not audited"
    assert esc.decide("pip-audit", skipped, 1, issue_open=False)["failing"] is True   # --strict


@pytest.mark.parametrize("tool", TOOLS)
def test_warnings_alone_do_not_fail(tool):
    d = esc.decide(tool, CLEAN[tool], 0, issue_open=False)
    assert d["failing"] is False and d["action"] == "none"


@pytest.mark.parametrize("tool", TOOLS)
def test_no_report_with_nonzero_exit_fails_without_claiming_clean(tool):
    for text in ("", "error: couldn't fetch advisory database", "[]"):
        report = esc.read_report(tool, text)
        assert report is None
        d = esc.decide(tool, report, 1, issue_open=False)
        assert d["failing"] is True and d["action"] == "upsert" and d["report"] is False
        body = esc.render_body(tool, report, d)
        assert "No audit report was produced" in body and "says nothing" in body


@pytest.mark.parametrize("tool", TOOLS)
def test_nonzero_exit_with_an_empty_vulnerability_list_still_fails(tool):
    d = esc.decide(tool, CLEAN[tool], 2, issue_open=False)
    assert d["failing"] is True and d["advisories"] == []
    assert "non-zero exit came from elsewhere" in esc.render_body(tool, CLEAN[tool], d)


def test_pipe_in_title_is_escaped():
    rep = {"vulnerabilities": {"list": [{"advisory": {"id": "RUSTSEC-0000-0001", "title": "a | b"},
                                         "package": {"name": "x", "version": "1.0.0"}}]}}
    body = esc.render_body("cargo-audit", rep, esc.decide("cargo-audit", rep, 1, issue_open=False))
    assert "a \\| b" in body and "| none |" in body


@pytest.mark.parametrize("tool", TOOLS)
def test_main_writes_body_and_decision(tool, tmp_path, capsys):
    report = tmp_path / "report.json"
    report.write_text(TEXT[tool])
    prev = tmp_path / "prev.md"
    prev.write_text("Status: **Failing** ...")
    body, dec = tmp_path / "body.md", tmp_path / "decision.json"
    assert esc.main(["--tool", tool, "--report", str(report), "--exit-code", "1",
                     "--previous-body", str(prev), "--body-out", str(body),
                     "--decision-out", str(dec), "--run-url", "U"]) == 0
    d = json.loads(dec.read_text())
    assert d["action"] == "upsert" and ADVISORIES[tool][0] in body.read_text()


@pytest.mark.parametrize("tool", TOOLS)
def test_main_green_with_open_issue_closes_and_writes_empty_body(tool, tmp_path):
    report = tmp_path / "report.json"
    text = CLEAN[tool]
    report.write_text("".join(json.dumps(m) + "\n" for m in text) if tool == "govulncheck"
                      else json.dumps(text))
    prev = tmp_path / "prev.md"
    prev.write_text("old body")
    body, dec = tmp_path / "body.md", tmp_path / "decision.json"
    esc.main(["--tool", tool, "--report", str(report), "--exit-code", "0", "--previous-body", str(prev),
              "--body-out", str(body), "--decision-out", str(dec)])
    assert json.loads(dec.read_text())["action"] == "close" and body.read_text() == ""


@pytest.mark.parametrize("tool", TOOLS)
def test_main_missing_report_file_is_no_report(tool, tmp_path):
    body, dec = tmp_path / "body.md", tmp_path / "decision.json"
    esc.main(["--tool", tool, "--report", str(tmp_path / "absent.json"), "--exit-code", "1",
              "--body-out", str(body), "--decision-out", str(dec)])
    d = json.loads(dec.read_text())
    assert d["failing"] is True and d["report"] is False


def test_titles_and_label(capsys):
    assert [esc.title(t) for t in TOOLS] == [
        "Scheduled cargo audit failing", "Scheduled govulncheck audit failing",
        "Scheduled pip-audit audit failing"]
    assert esc.LABEL == "security-audit"
    assert esc.main(["--tool", "govulncheck", "--print-title"]) == 0
    assert capsys.readouterr().out == "Scheduled govulncheck audit failing\n"
