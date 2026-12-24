""".github/workflows/gleif-watch.yml: the monthly GLEIF cross-check.

Scheduled (the 20th, 06:37 UTC) and dispatched only, contents: read and
issues: write only, one issue through tools/check_gleif.py --escalate
(audit_escalate's rule), and nothing from GLEIF committed.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TEXT = (ROOT / ".github" / "workflows" / "gleif-watch.yml").read_text(encoding="utf-8")
WF = yaml.safe_load(TEXT)


def _triggers():
    on = WF.get("on", WF.get(True))   # YAML 1.1 reads `on` as True
    return {on: None} if isinstance(on, str) else dict(on or {})


def _steps():
    (job,) = WF["jobs"].values()
    return job["steps"]


def test_the_20th_at_06_37_utc_and_dispatch_only():
    t = _triggers()
    assert set(t) == {"schedule", "workflow_dispatch"}
    assert [s["cron"] for s in t["schedule"]] == ["37 6 20 * *"]


def test_no_push_or_pull_request_trigger():
    assert not {"push", "pull_request"} & set(_triggers())


def test_permissions_are_contents_read_and_issues_write_only():
    assert WF["permissions"] == {"contents": "read", "issues": "write"}
    (job,) = WF["jobs"].values()
    assert "permissions" not in job


def test_the_check_writes_a_report_and_the_escalation_reads_it():
    (check,) = [s for s in _steps() if s.get("name") == "Cross-check against GLEIF"]
    assert 'python3 tools/check_gleif.py --json > "$RUNNER_TEMP/report.json"' in check["run"]
    (esc,) = [s for s in _steps() if s.get("name", "").startswith("Escalate")]
    assert esc["if"] == "always()"
    for piece in ('title="GLEIF cross-check"',
                  'python3 tools/check_gleif.py --escalate "$RUNNER_TEMP/report.json"',
                  "gh issue list --label gleif-watch --state open",
                  'gh issue create --title "$title" --label gleif-watch --body-file body.md',
                  'gh issue edit "$num" --body-file body.md',
                  'gh issue close "$num"'):
        assert piece in esc["run"], piece


def test_nothing_is_committed_or_uploaded():
    for forbidden in ("git commit", "git push", "upload-artifact", "create-pull-request"):
        assert forbidden not in TEXT
