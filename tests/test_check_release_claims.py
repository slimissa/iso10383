"""Tests for tools/check_release_claims.py.

Each test pins one way the claim checker used to pass, or could pass,
without seeing a defect: an `absent` claim that was never implemented, a
claim on a missing file that passed vacuously, a manifest key that was
ignored, a missing manifest or version that did not stop the run.

The AST test for the snapshot generators lives in test_generators.py.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_release_claims  # noqa: E402


def test_absent_fails_when_text_present(tmp_path, monkeypatch):
    monkeypatch.setattr(check_release_claims, "PROJECT_ROOT", tmp_path)
    (tmp_path / "doc.md").write_text("old text and new text\n",
                                     encoding="utf-8")

    ok, detail = check_release_claims.check_claim(
        {"file": "doc.md", "absent": "old text"})
    assert not ok
    assert "must be absent" in detail

    ok, _ = check_release_claims.check_claim(
        {"file": "doc.md", "absent": "never written"})
    assert ok

    # A missing file fails any claim, including absent-only ones.
    # Absent-only claims on missing files used to pass vacuously;
    # that is the class the fix at audit time closed.
    ok, detail = check_release_claims.check_claim(
        {"file": "gone.md", "absent": "x"})
    assert not ok
    assert "missing" in detail
    ok, _ = check_release_claims.check_claim({"file": "gone.md"})
    assert not ok


def test_list_prints_claims_without_checking(capsys):
    assert check_release_claims.main(["1.0.4", "--list"]) == 0
    out = capsys.readouterr().out
    assert "[1.0.4]" in out
    assert "[doc-facts]" in out


def test_manifest_has_no_unknown_keys():
    manifest = json.loads(
        (TOOLS / "release_claims.json").read_text(encoding="utf-8"))
    allowed = {"file", "contains", "absent"}
    sections = {k: v for k, v in manifest.items() if not k.startswith("_")}
    assert "doc-facts" in sections and sections["doc-facts"]
    for name, claims in sections.items():
        assert isinstance(claims, list), name
        for claim in claims:
            assert "file" in claim, (name, claim)
            assert set(claim) <= allowed, (name, sorted(set(claim) - allowed))


def test_missing_manifest_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(check_release_claims, "MANIFEST",
                        tmp_path / "no_such_manifest.json")
    with pytest.raises(SystemExit) as exc:
        check_release_claims.main(["1.0.4"])
    assert exc.value.code == 2
    assert "manifest not found" in capsys.readouterr().err


def test_unknown_version_exits_2(capsys):
    with pytest.raises(SystemExit) as exc:
        check_release_claims.main(["0.0.0"])
    assert exc.value.code == 2
    assert "no claims for version 0.0.0" in capsys.readouterr().err


def test_claim_with_unknown_key_exits_1(tmp_path, monkeypatch, capsys):
    # A misspelled key must fail the run, not silently weaken the claim.
    manifest = tmp_path / "release_claims.json"
    manifest.write_text(json.dumps({
        "1.0.4": [{"file": "doc.md", "containz": "text"}],
        "doc-facts": [],
    }), encoding="utf-8")
    (tmp_path / "doc.md").write_text("text\n", encoding="utf-8")
    monkeypatch.setattr(check_release_claims, "MANIFEST", manifest)
    monkeypatch.setattr(check_release_claims, "PROJECT_ROOT", tmp_path)

    assert check_release_claims.main(["1.0.4"]) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out
    assert "unknown claim key" in out


# --- --pending: what CI checks on push ------------------------------------

def _pending_tree(tmp_path, monkeypatch, manifest, version="1.1.10"):
    m = tmp_path / "release_claims.json"
    m.write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "VERSION").write_text(version + "\n", encoding="utf-8")
    (tmp_path / "doc.md").write_text("current text\n", encoding="utf-8")
    monkeypatch.setattr(check_release_claims, "MANIFEST", m)
    monkeypatch.setattr(check_release_claims, "PROJECT_ROOT", tmp_path)


def test_pending_without_a_newer_key_checks_doc_facts_only(tmp_path, monkeypatch, capsys):
    _pending_tree(tmp_path, monkeypatch, {
        "1.1.10": [{"file": "doc.md", "contains": "current text"}],
        "doc-facts": [{"file": "doc.md", "contains": "current"}],
    })
    assert check_release_claims.main(["--pending"]) == 0
    out = capsys.readouterr().out
    assert "pending (VERSION 1.1.10; newer keys: none, doc-facts only)" in out
    assert "all 1 claim(s) verified" in out


def test_pending_with_a_newer_key_checks_it_too(tmp_path, monkeypatch, capsys):
    _pending_tree(tmp_path, monkeypatch, {
        "1.1.10": [],
        "1.1.11": [{"file": "doc.md", "contains": "not there yet"}],
        "1.2.0": [{"file": "doc.md", "contains": "current"}],
        "doc-facts": [{"file": "doc.md", "contains": "current"}],
    })
    assert check_release_claims.main(["--pending"]) == 1
    out = capsys.readouterr().out
    assert "newer keys: 1.1.11, 1.2.0" in out
    assert "doc.md does not contain 'not there yet'" in out
    assert "1 claim(s) failed" in out


def test_pending_ignores_a_failing_released_list(tmp_path, monkeypatch, capsys):
    """A re-vendor after v1.1.10 breaks a "1.1.10" pin; --pending stays green."""
    _pending_tree(tmp_path, monkeypatch, {
        "1.1.9": [{"file": "doc.md", "contains": "1.12.13"}],
        "1.1.10": [{"file": "doc.md", "contains": "2.43.3"}],
        "doc-facts": [{"file": "doc.md", "contains": "current"}],
    })
    assert check_release_claims.main(["--pending"]) == 0
    assert check_release_claims.main(["1.1.10"]) == 1


def test_release_form_is_unchanged(tmp_path, monkeypatch, capsys):
    _pending_tree(tmp_path, monkeypatch, {
        "1.1.10": [{"file": "doc.md", "contains": "current text"}],
        "1.1.11": [{"file": "doc.md", "contains": "not there yet"}],
        "doc-facts": [{"file": "doc.md", "absent": "old"}],
    })
    assert check_release_claims.main(["1.1.10"]) == 0
    out = capsys.readouterr().out
    assert "release claims — v1.1.10" in out
    assert "doc.md contains 'current text'" in out
    assert "[doc-facts] doc.md does not contain 'old'" in out
    assert "not there yet" not in out
    assert "all 2 claim(s) verified" in out


def test_pending_needs_version_and_takes_no_version_argument(tmp_path, monkeypatch, capsys):
    _pending_tree(tmp_path, monkeypatch, {"doc-facts": []})
    (tmp_path / "VERSION").unlink()
    with pytest.raises(SystemExit) as exc:
        check_release_claims.main(["--pending"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        check_release_claims.main(["--pending", "1.1.10"])
    assert exc.value.code == 2
    with pytest.raises(SystemExit) as exc:
        check_release_claims.main([])
    assert exc.value.code == 2


def test_ci_checks_pending_claims_and_release_checks_the_released_version():
    for wf in ("validate.yml", "refresh.yml"):
        text = (ROOT / ".github" / "workflows" / wf).read_text(encoding="utf-8")
        assert "check_release_claims.py --pending" in text, wf
        assert 'check_release_claims.py "$(cat VERSION)"' not in text, wf
    release = (ROOT / "scripts" / "release.sh").read_text(encoding="utf-8")
    assert 'gate python3 tools/check_release_claims.py "$VERSION"' in release
