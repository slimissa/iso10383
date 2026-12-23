#!/usr/bin/env python3
"""Escalate a scheduled dependency audit to one issue per tool (ADR 0016).

Generalised from Exchange Calendar's tools/cargo_audit_escalate.py
(slimissa/exchange-calendar, main) to the three audits this repository
runs: `--tool cargo-audit`, `--tool govulncheck`, `--tool pip-audit`. The
decision is the same as there. The script reads the tool's JSON report,
the tool's exit code, and the body of the open issue for that tool, if any:

  failing    the tool exited non-zero, or the report lists a vulnerability:
             the scheduled job fails.
  action     "upsert" -- failing: create or update the tool's one issue
                         (title "Scheduled <name> audit failing", label
                         `security-audit`) with the advisory IDs and the
                         run URL
             "close"  -- green and the tool's issue is open: close it
             "none"   -- green and no issue to close

A non-zero exit with no readable report (the advisory database could not
be fetched, the tool could not be installed) is failing too: the body says
the report is missing rather than claiming the dependencies are clean.

What counts as a vulnerability, per tool:
  cargo-audit  entries of `vulnerabilities.list` in `cargo audit --json`.
               Warnings (unmaintained, unsound, yanked) do not fail, as
               `cargo audit` does not fail on them; a failing body lists them.
  govulncheck  `finding` messages of `govulncheck -json` whose first trace
               frame names a function: the vulnerable symbol is reachable,
               which is what makes text-mode govulncheck exit 3. Findings
               at package or module level (imported, not called) are listed
               as warnings. In -json mode govulncheck exits 0 even with
               findings, so the report decides.
  pip-audit    `vulns` of each entry in `pip-audit -f json`. An entry with a
               `skip_reason` (not audited) is a warning; `--strict` already
               makes pip-audit exit non-zero for it.

The issue is the only state: no commits from CI, so the workflow needs
`issues: write` and `contents: read`, nothing else.

Usage:
  python3 tools/audit_escalate.py --tool pip-audit --report report.json \\
      --exit-code 1 --previous-body prev.md --body-out body.md \\
      --decision-out decision.json [--run-url URL]
  python3 tools/audit_escalate.py --tool govulncheck --print-title
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

LABEL = "security-audit"
TOOLS = {
    # --tool: (name in the title, what was audited, the command)
    "cargo-audit": ("cargo", "the committed `wrappers/rust/Cargo.lock`", "cargo audit --json"),
    "govulncheck": ("govulncheck", "`wrappers/go` and the standard library of the Go it ran with",
                    "govulncheck -json ./..."),
    "pip-audit": ("pip-audit", "`requirements-dev.txt` resolved with `-c constraints.txt`",
                  "pip-audit -r requirements-dev.txt --strict -f json"),
}


def title(tool: str) -> str:
    return f"Scheduled {TOOLS[tool][0]} audit failing"


def _json_values(text: str) -> list:
    """Every JSON value in text: one document, or a stream of them (govulncheck)."""
    dec, i, out = json.JSONDecoder(), 0, []
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            return out
        value, i = dec.raw_decode(text, i)
        out.append(value)


def read_report(tool: str, text: str):
    """The parsed report, or None when there is none."""
    if not text.strip():
        return None
    try:
        values = _json_values(text)
    except ValueError:
        return None
    if tool == "govulncheck":
        msgs = [v for v in values if isinstance(v, dict)]
        return msgs if any("config" in m for m in msgs) else None
    if len(values) != 1 or not isinstance(values[0], dict):
        return None
    report = values[0]
    if tool == "pip-audit" and not isinstance(report.get("dependencies"), list):
        return None
    return report


def _row(id_, package, version, kind, title_="", patched=()):
    return {"id": id_, "package": package, "version": version, "kind": kind,
            "title": title_ or "", "patched": list(patched or [])}


def advisories(tool: str, report) -> tuple[list[dict], list[dict]]:
    """(vulnerabilities, warnings) as flat rows: id, package, version, kind,
    title, patched."""
    if report is None:
        return [], []
    if tool == "cargo-audit":
        def row(entry, kind):
            adv, pkg = entry.get("advisory") or {}, entry.get("package") or {}
            return _row(adv.get("id"), pkg.get("name"), pkg.get("version"), kind,
                        adv.get("title"), (entry.get("versions") or {}).get("patched"))
        vulns = [row(v, "vulnerability")
                 for v in ((report.get("vulnerabilities") or {}).get("list") or [])]
        warns = [row(w, kind) for kind, entries in sorted((report.get("warnings") or {}).items())
                 for w in (entries or [])]
        return vulns, warns
    if tool == "govulncheck":
        summaries = {m["osv"]["id"]: m["osv"].get("summary", "")
                     for m in report if isinstance(m.get("osv"), dict) and "id" in m["osv"]}
        vulns, warns, seen = [], [], set()
        for m in report:
            f = m.get("finding")
            if not isinstance(f, dict):
                continue
            frame = (f.get("trace") or [{}])[0]
            called = bool(frame.get("function"))
            key = (f.get("osv"), frame.get("module"), called)
            if key in seen:
                continue
            seen.add(key)
            fixed = [f["fixed_version"]] if f.get("fixed_version") else []
            r = _row(f.get("osv"), frame.get("module"), frame.get("version"),
                     "called" if called else "imported", summaries.get(f.get("osv"), ""), fixed)
            (vulns if called else warns).append(r)
        return vulns, warns
    vulns, warns, seen = [], [], set()
    for dep in report.get("dependencies") or []:
        if dep.get("skip_reason"):
            warns.append(_row(None, dep.get("name"), dep.get("version"), "not audited",
                              dep["skip_reason"]))
        for v in dep.get("vulns") or []:
            if (v.get("id"), dep.get("name")) in seen:
                continue
            seen.add((v.get("id"), dep.get("name")))
            vulns.append(_row(v.get("id"), dep.get("name"), dep.get("version"), "vulnerability",
                              ", ".join(v.get("aliases") or []), v.get("fix_versions")))
    return vulns, warns


def issue_action(failing: bool, issue_open: bool) -> str:
    """The one-issue rule: "upsert" while failing, "close" once green with
    the issue open, "none" otherwise. tools/check_consumers.py uses it too."""
    return "upsert" if failing else ("close" if issue_open else "none")


def decide(tool: str, report, exit_code: int, issue_open: bool) -> dict:
    vulns, warns = advisories(tool, report)
    failing = exit_code != 0 or bool(vulns)
    action = issue_action(failing, issue_open)
    return {
        "tool": tool,
        "failing": failing,
        "action": action,
        "exit_code": exit_code,
        "report": report is not None,
        "advisories": sorted({v["id"] for v in vulns if v["id"]}),
        "warnings": sorted({w["id"] for w in warns if w["id"]}),
    }


def _cell(text) -> str:
    return str(text or "").replace("|", "\\|").replace("\n", " ")[:160]


def render_body(tool: str, report, decision: dict, run_url: str = "") -> str:
    name, what, command = TOOLS[tool]
    vulns, warns = advisories(tool, report)
    lines = [f"Status: **Failing**: `{command}` exited {decision['exit_code']} against {what}.", ""]
    if decision["advisories"]:
        lines.append("Advisories: " + ", ".join(decision["advisories"]))
    if not decision["report"]:
        lines.append(f"No audit report was produced (the advisory database fetch or the {name} "
                     "install may have failed); see the run log. This says nothing about "
                     "whether the dependencies are clean.")
    elif not vulns:
        lines.append("The report lists no vulnerability; the non-zero exit came from elsewhere "
                     "(see the run log).")
    if run_url:
        lines.append(f"Run: {run_url}")
    if vulns:
        lines += ["", "| Advisory | Package | Version | Fixed in | Title |",
                  "|----------|---------|---------|----------|-------|"]
        for v in vulns:
            lines.append(f"| {_cell(v['id'])} | {_cell(v['package'])} | {_cell(v['version'])} | "
                         f"{_cell(', '.join(v['patched']) or 'none')} | {_cell(v['title'])} |")
    if warns:
        lines += ["", "Warnings (do not fail the run):", "",
                  "| Kind | Advisory | Package | Version |", "|------|----------|---------|---------|"]
        for w in warns:
            lines.append(f"| {_cell(w['kind'])} | {_cell(w['id'] or '-')} | {_cell(w['package'])} | "
                         f"{_cell(w['version'])} |")
    lines += ["", "Closed automatically on the next green scheduled run.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tool", required=True, choices=sorted(TOOLS))
    ap.add_argument("--print-title", action="store_true", help="print the tool's issue title and exit")
    ap.add_argument("--report", type=Path, help="the tool's JSON output (missing or empty: no report)")
    ap.add_argument("--exit-code", type=int, help="exit code of that run")
    ap.add_argument("--previous-body", type=Path, default=None,
                    help="body of the open issue (missing or empty file: no open issue)")
    ap.add_argument("--body-out", type=Path)
    ap.add_argument("--decision-out", type=Path)
    ap.add_argument("--run-url", default="")
    args = ap.parse_args(argv)
    if args.print_title:
        print(title(args.tool))
        return 0
    for need in ("report", "exit_code", "body_out", "decision_out"):
        if getattr(args, need) is None:
            ap.error(f"--{need.replace('_', '-')} is required")
    text = args.report.read_text(encoding="utf-8") if args.report.exists() else ""
    report = read_report(args.tool, text)
    prev = (args.previous_body.read_text(encoding="utf-8")
            if args.previous_body and args.previous_body.exists() else "")
    decision = decide(args.tool, report, args.exit_code, issue_open=bool(prev.strip()))
    body = render_body(args.tool, report, decision, args.run_url) if decision["failing"] else ""
    args.body_out.write_text(body, encoding="utf-8")
    args.decision_out.write_text(json.dumps(decision, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
