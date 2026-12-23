"""tools/check_refresh.py: the missed-refresh decision, tested.

Until Session H this logic was inline shell in check-refresh.yml and had
never run. The decision table below runs through the tool, and through
the old shell in a harness: `date` is pinned to the case's day and `gh`
is a stand-in that applies the filters the old command passed
(`--created ">=$since" --status success`), reading `>=YYYY-MM-DD` as
from 00:00 UTC that day. Both must agree on every case, and so must the
issue bodies.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_refresh as cr  # noqa: E402

# The step's shell as it was at c9dbe52 (.github/workflows/check-refresh.yml),
# verbatim.
OLD_LOOK = r'''
if [ "$(date -u +%d)" -ge 15 ]; then
  month="$(date -u +%Y-%m)"
else
  month="$(date -u -d "$(date -u +%Y-%m-01) -1 month" +%Y-%m)"
fi
since="$month-15"
count=$(gh run list --workflow refresh.yml --created ">=$since" --status success \
  --limit 50 --json databaseId --jq 'length')
echo "successful refresh.yml runs created since $since 00:00 UTC: $count"
echo "month=$month" >> "$GITHUB_OUTPUT"
echo "since=$since" >> "$GITHUB_OUTPUT"
echo "count=$count" >> "$GITHUB_OUTPUT"
'''

OLD_BODY = r'''
title="Refresh did not run: $MONTH"
{
  printf '%s\n\n' "No successful refresh.yml run was created since $SINCE 00:00 UTC. The scheduled run (cron \"0 0 15 * *\") did not start, or it failed."
  printf '%s\n\n' "Dispatch the refresh by hand:"
  printf '%s\n' '```' "gh workflow run refresh.yml --repo $GH_REPO" '```' ''
  printf '%s\n' "Run: $RUN_URL"
} > "$RUNNER_TEMP/body.md"
echo "$title" > "$RUNNER_TEMP/title.txt"
'''

FAKE_GH = r'''
import datetime as dt, json, os, sys
args = sys.argv[1:]
runs = json.load(open(os.environ["RUNS_FILE"]))
created = args[args.index("--created") + 1]
assert created.startswith(">=")
start = dt.datetime.fromisoformat(created[2:] + "T00:00:00+00:00")
status = args[args.index("--status") + 1] if "--status" in args else None
keep = [r for r in runs
        if dt.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")) >= start
        and (status is None or r["conclusion"] == status)]
print(len(keep))
'''


def run(created, conclusion="success"):
    return {"databaseId": 1, "createdAt": created, "conclusion": conclusion, "status": "completed"}


# (today, runs, month, since, decision)
CASES = [
    ("2026-12-16", [run("2026-12-15T11:22:31Z")], "2026-12", "2026-12-15", "ok"),
    ("2026-12-16", [run("2026-12-15T00:05:00Z", "failure")], "2026-12", "2026-12-15", "missed"),
    ("2026-12-18", [], "2026-12", "2026-12-15", "missed"),
    ("2027-01-03", [run("2026-12-15T11:22:31Z")], "2026-12", "2026-12-15", "ok"),
    ("2027-01-03", [], "2026-12", "2026-12-15", "missed"),
    ("2026-12-16", [run("2026-12-15T00:00:00Z")], "2026-12", "2026-12-15", "ok"),
    ("2026-12-16", [run("2026-12-14T23:59:59Z")], "2026-12", "2026-12-15", "missed"),
    ("2026-12-15", [run("2026-12-15T00:00:01Z")], "2026-12", "2026-12-15", "ok"),
    ("2026-03-01", [], "2026-02", "2026-02-15", "missed"),
    ("2026-12-17", [run("2026-12-15T01:00:00Z", "failure"), run("2026-12-16T09:00:00Z")],
     "2026-12", "2026-12-15", "ok"),
]
IDS = ["16th-success", "16th-failure-only", "18th-none", "dispatch-3rd-across-year",
       "dispatch-3rd-none", "exactly-15th-00:00", "14th-23:59:59", "15th-itself",
       "march-1st-to-february", "failure-then-success"]


@pytest.mark.parametrize("today,runs,month,since,decision", CASES, ids=IDS)
def test_decision_table(today, runs, month, since, decision):
    got = cr.decide(dt.date.fromisoformat(today), runs)
    assert (got["month"], got["since"], got["decision"]) == (month, since, decision)
    assert got["title"] == f"Refresh did not run: {month}"


def _old_shell(tmp_path, today, runs):
    """month, since, count as the old inline step wrote them to $GITHUB_OUTPUT."""
    (tmp_path / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
    (tmp_path / "fake_gh.py").write_text(FAKE_GH, encoding="utf-8")
    out = tmp_path / "out.txt"
    out.write_text("", encoding="utf-8")
    noon = int(dt.datetime.fromisoformat(today + "T12:00:00+00:00").timestamp())
    harness = (f'date() {{ for a in "$@"; do [ "$a" = -d ] && {{ command date "$@"; return; }}; done; '
               f'command date -d "@{noon}" "$@"; }}\n'
               f'gh() {{ "{sys.executable}" "{tmp_path / "fake_gh.py"}" "$@"; }}\n')
    env = dict(os.environ, RUNS_FILE=str(tmp_path / "runs.json"), GITHUB_OUTPUT=str(out),
               LC_ALL="C", TZ="UTC")
    subprocess.run(["bash", "-c", "set -euo pipefail\n" + harness + OLD_LOOK], env=env,
                   check=True, capture_output=True, text=True)
    return dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").split())


@pytest.mark.parametrize("today,runs,month,since,decision", CASES, ids=IDS)
def test_the_old_shell_agrees(tmp_path, today, runs, month, since, decision):
    old = _old_shell(tmp_path, today, runs)
    new = cr.decide(dt.date.fromisoformat(today), runs)
    assert (old["month"], old["since"]) == (new["month"], new["since"])
    assert ("ok" if int(old["count"]) else "missed") == new["decision"]
    assert int(old["count"]) == new["count"]


def test_the_issue_body_is_the_old_body(tmp_path):
    env = dict(os.environ, MONTH="2026-12", SINCE="2026-12-15", GH_REPO="slimissa/iso10383",
               RUN_URL="https://github.com/slimissa/iso10383/actions/runs/1", RUNNER_TEMP=str(tmp_path))
    subprocess.run(["bash", "-c", OLD_BODY], env=env, check=True)
    old_body = (tmp_path / "body.md").read_text(encoding="utf-8")
    old_title = (tmp_path / "title.txt").read_text(encoding="utf-8").strip()
    assert cr.render_body("2026-12-15", "slimissa/iso10383",
                          "https://github.com/slimissa/iso10383/actions/runs/1") == old_body
    assert cr.title("2026-12") == old_title
    assert "gh workflow run refresh.yml --repo slimissa/iso10383" in old_body


def test_cli_prints_github_output_lines_and_the_body(tmp_path):
    (tmp_path / "runs.json").write_text(json.dumps([run("2026-12-15T00:05:00Z", "failure")]))
    r = subprocess.run([sys.executable, str(TOOLS / "check_refresh.py"), "decide",
                        "--runs", str(tmp_path / "runs.json"), "--today", "2026-12-16",
                        "--repo", "o/r", "--run-url", "U", "--body-out", str(tmp_path / "b.md")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert r.stdout == ("month=2026-12\nsince=2026-12-15\ncount=0\ndecision=missed\n"
                        "title=Refresh did not run: 2026-12\n")
    assert (tmp_path / "b.md").read_text() == cr.render_body("2026-12-15", "o/r", "U")


def test_cli_since(tmp_path):
    r = subprocess.run([sys.executable, str(TOOLS / "check_refresh.py"), "since", "--today", "2027-01-03"],
                       capture_output=True, text=True)
    assert (r.returncode, r.stdout) == (0, "2026-12-15\n")


@pytest.mark.parametrize("content", ["not json", "{}", '[{"conclusion": "success"}]'])
def test_an_unreadable_runs_file_exits_2(tmp_path, content):
    (tmp_path / "runs.json").write_text(content)
    r = subprocess.run([sys.executable, str(TOOLS / "check_refresh.py"), "decide",
                        "--runs", str(tmp_path / "runs.json"), "--today", "2026-12-16"],
                       capture_output=True, text=True)
    assert r.returncode == 2 and r.stdout == ""
