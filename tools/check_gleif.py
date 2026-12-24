#!/usr/bin/env python3
"""Cross-check iso10383.json's LEIs against GLEIF's MIC-to-LEI file (ADR 0015).

GLEIF publishes, monthly, a file pairing operating MICs with LEIs, on
https://www.gleif.org/en/lei-data/lei-mapping/download-mic-to-lei-relationship-files
under its MIC/LEI Mapping Table License Agreement. The download URL
carries a per-publication UUID, so this tool reads the source page,
takes the newest link named LEI-MIC-YYYYMMDD.zip, downloads it, and
reads the one CSV inside, whose format docs/mic_lei_source_format.md
records: header `LEI,MIC`, comma-separated, UTF-8. A file in another
format is not guessed at: the tool exits 2 and names what changed.
Nothing from GLEIF is kept: the file is read in memory and discarded.

GLEIF is an independent cross-check, never a source of edits: `lei` is
SWIFT's, published as is (ADR 0015, ADR 0001). The comparison, against
the operating MICs of iso10383.json:

  DISAGREE        a MIC in both, with a different LEI (or none in
                  iso10383.json)
  GLEIF_ONLY_MIC  GLEIF maps a MIC that iso10383.json does not have,
                  or has as a segment
  SWIFT_ONLY      an operating MIC with an LEI in iso10383.json and no
                  GLEIF pair: expected (ADR 0008 counted 120), counted
                  only

LEI status, information for consumers and never data: for every LEI on
an operating MIC, GLEIF's public API (api.gleif.org/api/v1/lei-records,
filter[lei] with up to 200 LEIs per request, one request every
STATUS_PAUSE seconds, well under the documented 60 requests a minute)
gives each record's registration status and entity status. A status
finding is an LEI whose registration status is not ISSUED, whose entity
status is not ACTIVE, or that GLEIF does not return. If the API cannot
be read, the status check is reported as not done. Status findings never
change the exit code (ADR 0015, amendment of 2026-12-24): on the first
run 168 of 1,013 LEIs were findings, a standing condition that would
keep the issue open and hide a real DISAGREE. They are printed in every
run's summary (--summary) and in the issue body when it is open.

What is printed never copies GLEIF's values: a DISAGREE row names the
MIC, iso10383's LEI and how many LEIs GLEIF's file pairs it with, not
those LEIs. GLEIF's licence requires a SWIFT notice on any copy of the
Mapping Table "in whole or in part"; printing none of it needs none.

  python3 tools/check_gleif.py [--json] [--no-status]
  python3 tools/check_gleif.py --escalate REPORT --issue-open true|false \\
      --body-out FILE --decision-out FILE [--run-url URL]

--escalate turns a --json report (or a missing one) into the decision
of tools/audit_escalate.py's issue_action for the one issue
"GLEIF cross-check", and its body. gleif-watch.yml runs both.

Exit codes:
  0  no DISAGREE, no GLEIF_ONLY_MIC, no status finding
  1  any of those
  2  could not run: the source page, the ZIP or the CSV format
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_escalate  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "iso10383.json"
SOURCE_PAGE = "https://www.gleif.org/en/lei-data/lei-mapping/download-mic-to-lei-relationship-files"
API_URL = "https://api.gleif.org/api/v1/lei-records"
TITLE = "GLEIF cross-check"
LABEL = "gleif-watch"
USER_AGENT = "iso10383-gleif-watch (+https://github.com/slimissa/iso10383)"
HEADER = ["LEI", "MIC"]
LINK = re.compile(r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)["'][^>]*>\s*(LEI-MIC-(\d{8})\.zip)\s*</a>""", re.I)
STATUS_BATCH = 200
STATUS_PAUSE = 2.0


class Unreadable(Exception):
    pass


def http_get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# --- GLEIF's file --------------------------------------------------------------

def newest_link(html: str, base: str) -> tuple[str, str, str]:
    """(url, file name, YYYYMMDD) of the newest LEI-MIC-YYYYMMDD.zip link."""
    links = [(m.group(3), m.group(2), urllib.parse.urljoin(base, m.group(1))) for m in LINK.finditer(html)]
    if not links:
        raise Unreadable(f"{base}: no link named LEI-MIC-YYYYMMDD.zip")
    date, name, url = max(links)
    return url, name, date


def read_pairs(zip_bytes: bytes) -> tuple[str, list[tuple[str, str]]]:
    """(inner file name, [(LEI, MIC)]) from GLEIF's ZIP, in the documented format."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as e:
        raise Unreadable(f"the download is not a ZIP: {e}") from e
    members = [n for n in zf.namelist() if not n.endswith("/")]
    if len(members) != 1 or not members[0].lower().endswith(".csv"):
        raise Unreadable(f"the ZIP holds {members}, not one CSV")
    try:
        text = zf.read(members[0]).decode("utf-8")
    except UnicodeDecodeError as e:
        raise Unreadable(f"{members[0]} is not UTF-8: {e}") from e
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if header != HEADER:
        raise Unreadable(f"{members[0]}: header {header}, not {HEADER} "
                         "(docs/mic_lei_source_format.md)")
    pairs = []
    for n, row in enumerate(reader, 2):
        if not row:
            continue
        if len(row) != 2:
            raise Unreadable(f"{members[0]}: line {n} has {len(row)} columns, not 2")
        pairs.append((row[0], row[1]))
    return members[0], pairs


def compare(pairs: list[tuple[str, str]], registry: dict) -> dict:
    by_mic = {m["mic"]: m for m in registry["mics"]}
    gleif: dict[str, set[str]] = {}
    for lei, mic in pairs:
        gleif.setdefault(mic, set()).add(lei)
    disagree, gleif_only = [], []
    for mic in sorted(gleif):
        entry = by_mic.get(mic)
        if entry is None or entry["mic_type"] != "OPERATING":
            gleif_only.append({"mic": mic, "gleif_lei": sorted(gleif[mic]),
                               "why": "not in iso10383.json" if entry is None else "a segment in iso10383.json"})
        elif gleif[mic] != {entry.get("lei")}:
            disagree.append({"mic": mic, "gleif_lei": sorted(gleif[mic]), "iso10383_lei": entry.get("lei")})
    swift_only = sorted(m["mic"] for m in registry["mics"]
                        if m["mic_type"] == "OPERATING" and m.get("lei") and m["mic"] not in gleif)
    return {"disagree": disagree, "gleif_only_mic": gleif_only, "swift_only": len(swift_only),
            "swift_only_mics": swift_only}


# --- LEI status ----------------------------------------------------------------

def lei_status(leis: list[str], get=http_get, pause: float = STATUS_PAUSE, sleep=time.sleep) -> dict[str, dict]:
    """{LEI: {"registration": ..., "entity": ...}} from GLEIF's API, in batches."""
    out: dict[str, dict] = {}
    batches = [leis[i:i + STATUS_BATCH] for i in range(0, len(leis), STATUS_BATCH)]
    for k, batch in enumerate(batches):
        if k:
            sleep(pause)
        query = urllib.parse.urlencode({"filter[lei]": ",".join(batch), "page[size]": str(STATUS_BATCH)})
        try:
            body = get(f"{API_URL}?{query}")
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
            sleep(float(e.headers.get("Retry-After", "60")) if e.headers else 60.0)
            body = get(f"{API_URL}?{query}")
        for rec in json.loads(body)["data"]:
            attrs = rec["attributes"]
            out[rec["id"]] = {"registration": attrs["registration"]["status"],
                              "entity": attrs["entity"]["status"]}
    return out


def status_findings(leis: list[str], status: dict[str, dict]) -> list[dict]:
    found = []
    for lei in leis:
        s = status.get(lei)
        if s is None:
            found.append({"lei": lei, "registration": None, "entity": None, "why": "not returned by GLEIF"})
        elif s["registration"] != "ISSUED" or s["entity"] != "ACTIVE":
            found.append({"lei": lei, **s, "why": f"registration {s['registration']}, entity {s['entity']}"})
    return found


# --- The run -------------------------------------------------------------------

def run(registry: dict, source_page: str = SOURCE_PAGE, get=http_get, with_status: bool = True,
        status_get=None, sleep=time.sleep) -> dict:
    try:
        html = get(source_page).decode("utf-8", "replace")
    except (OSError, urllib.error.URLError, ValueError) as e:
        raise Unreadable(f"{source_page}: {e}") from e
    url, name, date = newest_link(html, source_page)
    try:
        zip_bytes = get(url)
    except (OSError, urllib.error.URLError, ValueError) as e:
        raise Unreadable(f"{url}: {e}") from e
    inner, pairs = read_pairs(zip_bytes)
    result = {"publication": f"{date[:4]}-{date[4:6]}-{date[6:]}", "file": name, "inner": inner,
              "url": url, "pairs": len(pairs), **compare(pairs, registry),
              "status_checked": False, "status_note": "skipped (--no-status)", "status_findings": []}
    if with_status:
        leis = sorted({m["lei"] for m in registry["mics"] if m["mic_type"] == "OPERATING" and m.get("lei")})
        try:
            status = lei_status(leis, get=status_get or get, sleep=sleep)
        except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError) as e:
            result["status_note"] = f"not done: GLEIF's API could not be read ({e})"
        else:
            result.update(status_checked=True, status_leis=len(leis),
                          status_note=f"{len(leis)} LEIs queried",
                          status_findings=status_findings(leis, status))
    return result


def exit_code(result: dict) -> int:
    return 1 if result["disagree"] or result["gleif_only_mic"] else 0


def render(r: dict) -> str:
    lines = [f"GLEIF publication {r['publication']} ({r['file']}, {r['inner']}): {r['pairs']} MIC-LEI pairs"]
    lines.append(f"  DISAGREE        {len(r['disagree'])}")
    lines += [f"    {d['mic']}: iso10383 {d['iso10383_lei']}; GLEIF's file pairs it with "
              f"{len(d['gleif_lei'])} other LEI(s)" for d in r["disagree"]]
    lines.append(f"  GLEIF_ONLY_MIC  {len(r['gleif_only_mic'])}")
    lines += [f"    {g['mic']}: {g['why']}" for g in r["gleif_only_mic"]]
    lines.append(f"  SWIFT_ONLY      {r['swift_only']} (operating MICs with an LEI and no GLEIF pair; expected)")
    lines.append(f"  LEI status      {r['status_note']}"
                 + (f"; {len(r['status_findings'])} finding(s), information only" if r["status_checked"] else ""))
    lines += [f"    {s['lei']}: {s['why']}" for s in r["status_findings"][:100]]
    if len(r["status_findings"]) > 100:
        lines.append(f"    ... and {len(r['status_findings']) - 100} more (--json lists them all)")
    return "\n".join(lines)


def summary(report: dict | None) -> str:
    """Every run's job summary: the full report, status findings included."""
    if report is None or "pairs" not in report:
        why = report.get("error") if report else None
        return f"GLEIF cross-check: no report{': ' + why if why else ''}.\n"
    return f"### GLEIF cross-check\n\n```\n{render(report)}\n```\n"


def escalate(report: dict | None, issue_open: bool, run_url: str = "") -> tuple[dict, str]:
    failing = report is None or report.get("exit") != 0
    decision = {"title": TITLE, "failing": failing, "action": audit_escalate.issue_action(failing, issue_open)}
    if not failing:
        return decision, ""
    body = ("No report: `tools/check_gleif.py --json` could not run; see the run's log."
            if report is None or "pairs" not in report else
            f"```\n{render(report)}\n```\n\nGLEIF is a cross-check, never a source of edits (ADR 0015).")
    if report is not None and report.get("error"):
        body = f"`tools/check_gleif.py` could not run: {report['error']}"
    return decision, body + (f"\n\nRun: {run_url}\n" if run_url else "\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-status", action="store_true", help="skip the LEI status queries")
    ap.add_argument("--registry", type=Path, default=REGISTRY)
    ap.add_argument("--source-page", default=SOURCE_PAGE)
    ap.add_argument("--escalate", type=Path, metavar="REPORT")
    ap.add_argument("--issue-open", choices=["true", "false"])
    ap.add_argument("--body-out", type=Path)
    ap.add_argument("--decision-out", type=Path)
    ap.add_argument("--run-url", default="")
    ap.add_argument("--summary", type=Path, metavar="REPORT",
                    help="print a --json report as Markdown for the run's summary")
    args = ap.parse_args(argv)

    if args.summary is not None:
        try:
            report = json.loads(args.summary.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = None
        print(summary(report))
        return 0

    if args.escalate is not None:
        for need in ("issue_open", "body_out", "decision_out"):
            if getattr(args, need) is None:
                ap.error(f"--{need.replace('_', '-')} is required with --escalate")
        try:
            report = json.loads(args.escalate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = None
        decision, body = escalate(report, args.issue_open == "true", args.run_url)
        args.body_out.write_text(body, encoding="utf-8")
        args.decision_out.write_text(json.dumps(decision, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(decision))
        return 0

    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    try:
        result = run(registry, args.source_page, with_status=not args.no_status)
    except Unreadable as e:
        if args.json:
            print(json.dumps({"error": str(e), "exit": 2}, indent=2))
        print(f"check_gleif: could not run: {e}", file=sys.stderr)
        return 2
    code = exit_code(result)
    if args.json:
        print(render(result), file=sys.stderr)
        print(json.dumps({**result, "exit": code}, indent=2))
    else:
        print(render(result))
    return code


if __name__ == "__main__":
    sys.exit(main())
