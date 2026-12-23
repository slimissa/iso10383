""".github/workflows/consumer-watch.yml: the weekly consumer watch.

Scheduled (Tuesday 06:43 UTC) and dispatched only, contents: read and
issues: write only, every release tag fetched, one issue per consumer
through tools/check_consumers.py --escalate (audit_escalate's rule).
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TEXT = (ROOT / ".github" / "workflows" / "consumer-watch.yml").read_text(encoding="utf-8")
WF = yaml.safe_load(TEXT)


def _triggers():
    on = WF.get("on", WF.get(True))   # YAML 1.1 reads `on` as True
    return {on: None} if isinstance(on, str) else dict(on or {})


def _steps():
    (job,) = WF["jobs"].values()
    return job["steps"]


def test_tuesday_06_43_utc_and_dispatch_only():
    t = _triggers()
    assert set(t) == {"schedule", "workflow_dispatch"}
    assert [s["cron"] for s in t["schedule"]] == ["43 6 * * 2"]


def test_no_push_or_pull_request_trigger():
    assert not {"push", "pull_request"} & set(_triggers())


def test_permissions_are_contents_read_and_issues_write_only():
    assert WF["permissions"] == {"contents": "read", "issues": "write"}
    (job,) = WF["jobs"].values()
    assert "permissions" not in job


def test_checkout_fetches_every_tag():
    first = _steps()[0]
    assert first["uses"].startswith("actions/checkout@") and first["with"]["fetch-depth"] == 0


def test_the_check_writes_a_json_report_and_the_escalation_reads_it():
    (check,) = [s for s in _steps() if s.get("name") == "Check the consumers"]
    assert 'python3 tools/check_consumers.py --json > "$RUNNER_TEMP/report.json"' in check["run"]
    (esc,) = [s for s in _steps() if s.get("name", "").startswith("Escalate")]
    assert esc["if"] == "always()"
    run = esc["run"]
    for piece in ('python3 tools/check_consumers.py --escalate "$RUNNER_TEMP/report.json" --consumer "$name"',
                  'title="Consumer lag: $name"',
                  "gh issue list --label consumer-watch --state open",
                  'gh issue create --title "$title" --label consumer-watch --body-file body.md',
                  'gh issue edit "$num" --body-file body.md',
                  'gh issue close "$num"',
                  "tools/consumers.json",
                  'exit "$failed"'):
        assert piece in run, piece
    # The loop reads the names on fd 3, so gh and python cannot eat them.
    assert 'read -r name <&3' in run and 'done 3< "$RUNNER_TEMP/names"' in run
