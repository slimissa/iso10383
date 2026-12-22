"""Behaviour of scripts/release.sh, run in bash where it can be isolated.

Each test extracts one function or block from release.sh and runs it, so
the code tested is the code the release runs. The CI-poll filter is run
through jq against `gh run list` JSON.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RELEASE_SH = (ROOT / "scripts" / "release.sh").read_text(encoding="utf-8")
WORKFLOWS = ROOT / ".github" / "workflows"


def bash_function(name):
    """The text of `name() { ... }` in release.sh, up to its closing brace."""
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", RELEASE_SH, re.S | re.M)
    assert m, f"{name}() not found in release.sh"
    return m.group(0)


def run_bash(script, cwd=None, env=None):
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + script],
                          cwd=cwd, env=env, capture_output=True, text=True)


# --- The CI poll selects push runs of validate (H3) -----------------------

def _poll_command():
    return RELEASE_SH.split('RUNS=$(gh run list', 1)[1].split('|| echo "")', 1)[0]


def test_poll_asks_gh_for_push_runs_of_validate_only():
    cmd = _poll_command()
    assert "--workflow validate.yml" in cmd
    assert "--event push" in cmd
    assert '--jq "$(ci_runs_jq "$SHA")"' in cmd
    assert "event" in cmd.split("--json", 1)[1].split()[0].split(",")


def test_poll_workflow_is_the_only_per_push_workflow():
    def triggers(p):
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        on = doc.get("on", doc.get(True))
        return {on: None} if isinstance(on, str) else dict(on or {})
    per_push = sorted(p.name for p in WORKFLOWS.glob("*.yml") if "push" in triggers(p))
    assert per_push == ["validate.yml"]
    name = yaml.safe_load((WORKFLOWS / "validate.yml").read_text(encoding="utf-8"))["name"]
    assert f'.workflowName == \\"{name}\\"' in bash_function("ci_runs_jq")


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_poll_filter_keeps_only_push_runs_of_validate_on_the_sha(tmp_path):
    sha = "a" * 40
    runs = [
        {"databaseId": 1, "headSha": sha, "status": "completed", "conclusion": "success",
         "workflowName": "validate", "event": "push"},
        {"databaseId": 2, "headSha": sha, "status": "completed", "conclusion": "failure",
         "workflowName": "check-siblings", "event": "schedule"},
        {"databaseId": 3, "headSha": sha, "status": "in_progress", "conclusion": None,
         "workflowName": "validate", "event": "workflow_dispatch"},
        {"databaseId": 4, "headSha": sha, "status": "completed", "conclusion": "failure",
         "workflowName": "refresh", "event": "push"},
        {"databaseId": 5, "headSha": "b" * 40, "status": "completed", "conclusion": "failure",
         "workflowName": "validate", "event": "push"},
        {"databaseId": 6, "headSha": sha, "status": "queued", "conclusion": None,
         "workflowName": "validate", "event": "push"},
    ]
    (tmp_path / "runs.json").write_text(json.dumps(runs))
    r = run_bash(bash_function("ci_runs_jq") + f'jq -r "$(ci_runs_jq {sha})" runs.json',
                 cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["1|completed|success|validate",
                                     "6|queued|pending|validate"]


# --- A dry run never says released ---------------------------------------

def _done_block():
    return RELEASE_SH.split("# --- Done ---", 1)[1].split("\n", 1)[1]


@pytest.mark.parametrize("dry_run, last", [
    ("--dry-run", "Dry run complete: nothing released."),
    ("", "Released v9.9.9."),
])
def test_closing_line(dry_run, last):
    r = run_bash(f'VERSION=9.9.9\nDRY_RUN="{dry_run}"\n' + _done_block())
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == last
    if dry_run:
        assert "Released" not in r.stdout


def test_done_block_is_the_end_of_release_sh():
    assert RELEASE_SH.rstrip().endswith("fi")
    assert RELEASE_SH.count('echo "Released v$VERSION."') == 1


# --- Release day = heading day (H2) ----------------------------------------

def _utc_day(offset=0):
    import datetime
    return (datetime.datetime.now(datetime.timezone.utc).date()
            + datetime.timedelta(days=offset)).isoformat()


def _heading_tree(tmp_path, heading):
    (tmp_path / "tools").mkdir()
    shutil.copy(ROOT / "tools" / "check_version_consistency.py", tmp_path / "tools")
    (tmp_path / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [Unreleased]\n\nNothing yet.\n\n{heading}\n\n### Added\n- x\n",
        encoding="utf-8")


def _check_heading(tmp_path, dry_run):
    script = (bash_function("check_heading_date")
              + f'VERSION=9.9.9\nDRY_RUN="{dry_run}"\nRELEASE_DATE="$(date -u +%F)"\n'
              + "check_heading_date\necho after")
    return run_bash(script, cwd=tmp_path)


def test_release_sh_sets_the_release_date_in_utc_before_any_write():
    pre = RELEASE_SH.split('step "Preconditions"', 1)[1].split('step "Version sites"', 1)[0]
    assert 'RELEASE_DATE="$(date -u +%F)"' in pre
    assert pre.index('RELEASE_DATE="$(date -u +%F)"') < pre.index("\ncheck_heading_date\n")


@pytest.mark.parametrize("dry_run", ["", "--dry-run"])
def test_heading_dated_today_utc_passes(tmp_path, dry_run):
    _heading_tree(tmp_path, f"## [9.9.9] - {_utc_day()}")
    r = _check_heading(tmp_path, dry_run)
    assert r.returncode == 0, r.stderr
    assert f"OK: [9.9.9] - {_utc_day()} is the release date (UTC)" in r.stdout
    assert r.stdout.rstrip().endswith("after")


@pytest.mark.parametrize("heading", ["## [9.9.9] - {yesterday}", "## [9.9.9] - TBD"])
def test_wrong_heading_stops_a_real_run(tmp_path, heading):
    _heading_tree(tmp_path, heading.format(yesterday=_utc_day(-1)))
    r = _check_heading(tmp_path, "")
    assert r.returncode == 1
    assert "after" not in r.stdout
    assert f"FAIL: the [9.9.9] heading date must be today in UTC ({_utc_day()})" in r.stderr


@pytest.mark.parametrize("heading", ["## [9.9.9] - {yesterday}", "## [9.9.9] - TBD"])
def test_wrong_heading_warns_in_a_dry_run(tmp_path, heading):
    _heading_tree(tmp_path, heading.format(yesterday=_utc_day(-1)))
    r = _check_heading(tmp_path, "--dry-run")
    assert r.returncode == 0, r.stderr
    assert "WARN (a real run stops here): FAIL:" in r.stdout
    assert r.stdout.rstrip().endswith("after")


def test_missing_section_stops_before_the_date_check():
    pre = RELEASE_SH.split('step "Preconditions"', 1)[1]
    assert pre.index('FAIL: CHANGELOG.md has no [${VERSION}] section') < pre.index("\ncheck_heading_date\n")
