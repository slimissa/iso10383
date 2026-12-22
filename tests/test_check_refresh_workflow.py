""".github/workflows/check-refresh.yml: the missed-refresh alert.

The 2026-12-15 scheduled refresh never started and nothing alerted. This
workflow runs on the 16th to 18th, scheduled only, and opens one issue
per month when no refresh.yml run succeeded since the 15th.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WF_TEXT = (ROOT / ".github" / "workflows" / "check-refresh.yml").read_text(encoding="utf-8")
WF = yaml.safe_load(WF_TEXT)


def _triggers(doc):
    on = doc.get("on", doc.get(True))   # YAML 1.1 reads `on` as True
    return {on: None} if isinstance(on, str) else dict(on or {})


def _steps():
    (job,) = WF["jobs"].values()
    return job["steps"]


def test_scheduled_16th_to_18th_and_manual_dispatch_only():
    t = _triggers(WF)
    assert set(t) == {"schedule", "workflow_dispatch"}
    assert [s["cron"] for s in t["schedule"]] == ["0 7 16-18 * *"]


def test_no_push_or_pull_request_trigger():
    t = _triggers(WF)
    assert "push" not in t and "pull_request" not in t


def test_permissions_are_exactly_actions_read_contents_read_issues_write():
    assert WF["permissions"] == {"actions": "read", "contents": "read", "issues": "write"}
    for job in WF["jobs"].values():
        assert "permissions" not in job


def test_looks_for_a_successful_refresh_run_since_the_15th():
    (look,) = [s for s in _steps() if s.get("id") == "look"]
    run = look["run"]
    assert 'gh run list --workflow refresh.yml --created ">=$since" --status success' in run
    assert 'since="$month-15"' in run
    assert (ROOT / ".github" / "workflows" / "refresh.yml").is_file()


def test_opens_or_comments_on_one_issue_per_month_with_the_dispatch_command():
    (issue,) = [s for s in _steps() if "gh issue" in s.get("run", "")]
    assert issue["if"] == "steps.look.outputs.count == '0'"
    run = issue["run"]
    assert 'title="Refresh did not run: $MONTH"' in run
    for cmd in ('gh issue list --state open --search "\\"$title\\" in:title"',
                "gh issue comment", "gh issue create",
                "gh workflow run refresh.yml --repo $GH_REPO"):
        assert cmd in run, cmd
    assert "RUN_URL" in issue["env"] and "$RUN_URL" in run
