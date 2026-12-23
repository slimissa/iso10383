#!/usr/bin/env python3
"""The missed-refresh decision of .github/workflows/check-refresh.yml.

The monthly refresh (refresh.yml, cron "0 0 15 * *") did not start on
2026-12-15 and nothing alerted. check-refresh.yml runs on the 16th, 17th
and 18th (and on dispatch), lists the refresh.yml runs created since the
15th, and opens one issue per month when none succeeded. The workflow
keeps only the `gh` calls; what they decide is here, where it is tested
(tests/test_check_refresh.py), with the behaviour of the inline shell it
replaces:

  month checked  today's month when today (UTC) is the 15th or later;
                 the previous month before the 15th, so a dispatch on
                 2027-01-03 checks 2026-12.
  since          the 15th of that month, 00:00 UTC.
  ok             at least one run with conclusion `success` created at
                 or after `since` (a run created at exactly 00:00:00
                 counts).
  missed         none: the workflow opens the issue
                 "Refresh did not run: YYYY-MM", or comments on it when
                 it is already open, with the body rendered here.

Usage (in the workflow):
  since="$(python3 tools/check_refresh.py since)"
  gh run list --workflow refresh.yml --created ">=$since" --limit 50 \\
      --json databaseId,createdAt,conclusion,status > runs.json
  python3 tools/check_refresh.py decide --runs runs.json --repo OWNER/NAME \\
      --run-url URL --body-out body.md >> "$GITHUB_OUTPUT"

`decide` prints `month=`, `since=`, `count=`, `decision=` (ok or
missed) and `title=` lines, the format of $GITHUB_OUTPUT. `--today
YYYY-MM-DD` replaces the UTC date, for tests and reruns.

Exit codes: 0 decided (ok or missed); 2 the runs file is unreadable.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

CRON = "0 0 15 * *"


def month_checked(today: dt.date) -> str:
    """YYYY-MM: this month from the 15th on, the previous month before it."""
    if today.day >= 15:
        return f"{today.year:04d}-{today.month:02d}"
    first = today.replace(day=1) - dt.timedelta(days=1)
    return f"{first.year:04d}-{first.month:02d}"


def since(month: str) -> str:
    """The 15th of the month checked, as `gh run list --created` takes it."""
    return f"{month}-15"


def _created(run: dict) -> dt.datetime:
    value = run["createdAt"]
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def successful_since(runs: list[dict], since_date: str) -> int:
    """Runs that succeeded and were created at or after since 00:00 UTC."""
    start = dt.datetime.fromisoformat(since_date + "T00:00:00+00:00")
    return sum(1 for r in runs if r.get("conclusion") == "success" and _created(r) >= start)


def decide(today: dt.date, runs: list[dict]) -> dict:
    month = month_checked(today)
    start = since(month)
    count = successful_since(runs, start)
    return {"month": month, "since": start, "count": count,
            "decision": "ok" if count else "missed", "title": title(month)}


def title(month: str) -> str:
    return f"Refresh did not run: {month}"


def render_body(since_date: str, repo: str, run_url: str) -> str:
    """The issue body, as the workflow's printf lines wrote it."""
    return (f"No successful refresh.yml run was created since {since_date} 00:00 UTC. "
            f"The scheduled run (cron \"{CRON}\") did not start, or it failed.\n\n"
            "Dispatch the refresh by hand:\n\n"
            "```\n"
            f"gh workflow run refresh.yml --repo {repo}\n"
            "```\n"
            "\n"
            f"Run: {run_url}\n")


def _today(value: str | None) -> dt.date:
    if value:
        return dt.date.fromisoformat(value)
    return dt.datetime.now(dt.timezone.utc).date()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("since", help="print the date runs are listed from")
    s.add_argument("--today")
    d = sub.add_parser("decide", help="decide ok or missed from a gh run list JSON file")
    d.add_argument("--runs", required=True)
    d.add_argument("--today")
    d.add_argument("--repo", default="")
    d.add_argument("--run-url", default="")
    d.add_argument("--body-out")
    args = p.parse_args(argv)

    today = _today(args.today)
    if args.cmd == "since":
        print(since(month_checked(today)))
        return 0
    try:
        runs = json.loads(Path(args.runs).read_text(encoding="utf-8"))
        if not isinstance(runs, list):
            raise ValueError("not a JSON array")
        result = decide(today, runs)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"check_refresh: cannot read {args.runs}: {e}", file=sys.stderr)
        return 2
    print(f"successful refresh.yml runs created since {result['since']} 00:00 UTC: "
          f"{result['count']}", file=sys.stderr)
    for key in ("month", "since", "count", "decision", "title"):
        print(f"{key}={result[key]}")
    if args.body_out:
        Path(args.body_out).write_text(render_body(result["since"], args.repo, args.run_url),
                                       encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
