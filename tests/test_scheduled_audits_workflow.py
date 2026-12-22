""".github/workflows/scheduled-audits.yml: the daily audits (ADR 0016).

Scheduled and dispatched only, contents: read and issues: write only, one
job per tool, each escalating through tools/audit_escalate.py.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WF = yaml.safe_load((ROOT / ".github" / "workflows" / "scheduled-audits.yml").read_text(encoding="utf-8"))


def _triggers():
    on = WF.get("on", WF.get(True))   # YAML 1.1 reads `on` as True
    return {on: None} if isinstance(on, str) else dict(on or {})


def test_daily_at_05_17_utc_and_dispatch_only():
    t = _triggers()
    assert set(t) == {"schedule", "workflow_dispatch"}
    assert [s["cron"] for s in t["schedule"]] == ["17 5 * * *"]


def test_permissions_are_contents_read_and_issues_write_only():
    assert WF["permissions"] == {"contents": "read", "issues": "write"}
    for job in WF["jobs"].values():
        assert "permissions" not in job


def test_one_job_per_tool_each_escalating_through_the_script():
    assert sorted(WF["jobs"]) == ["cargo-audit", "govulncheck", "pip-audit"]
    escalations = []
    for name, job in WF["jobs"].items():
        assert job["env"]["TOOL"] == name
        (step,) = [s for s in job["steps"] if s.get("name", "").startswith("Escalate")]
        assert step["if"] == "always()"
        escalations.append(step["run"])
        assert 'python3 tools/audit_escalate.py --tool "$TOOL" --print-title' in step["run"]
        assert "gh issue create --title \"$title\" --label security-audit" in step["run"]
        assert 'gh issue close "$num"' in step["run"]
    assert len(set(escalations)) == 1, "the three escalation steps must be identical"


def test_each_job_runs_its_tool_with_json_output():
    runs = {n: "\n".join(s.get("run", "") for s in j["steps"]) for n, j in WF["jobs"].items()}
    assert "cargo audit --json" in runs["cargo-audit"]
    assert "govulncheck\" -json ./..." in runs["govulncheck"]
    assert "pip-audit -r requirements-dev.txt --strict -f json" in runs["pip-audit"]
