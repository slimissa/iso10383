#!/usr/bin/env python3
"""Check the check digits of every LEI in iso10383.json (ADR 0015).

An LEI is the 20-character Legal Entity Identifier of ISO 17442-1:
18 alphanumeric characters, then two check digits computed with
ISO/IEC 7064 MOD 97-10. A valid LEI has the form ^[0-9A-Z]{18}[0-9]{2}$,
and the number it spells, letters read as A=10 ... Z=35, is 1 modulo 97.

For every non-null `lei`, this tool checks both. It never edits the
data: `lei` is SWIFT's, published as is (ADR 0001; ADR 0011, no
reprocessing). A failing LEI is reported with its MIC and the check it
failed, and stays in the data. It is accepted only through EXCEPTIONS
below, one entry per (MIC, LEI), with the date it was accepted and the
evidence: the SWIFT row as published. An exception that no longer
applies fails too, so the list cannot rot:
  - its MIC is no longer in iso10383.json;
  - its MIC no longer carries that LEI;
  - its LEI now passes both checks.

  python3 tools/check_lei.py [--registry PATH] [--json]

Exit codes:
  0  every LEI passes, or fails with a live exception
  1  an LEI fails without an exception, or an exception is stale
  2  could not run: iso10383.json is missing or not valid JSON
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "iso10383.json"

LEI_FORMAT = re.compile(r"^[0-9A-Z]{18}[0-9]{2}$")

# Accepted failing LEIs: {"mic", "lei", "date", "evidence"}. "evidence" is
# the SWIFT row as published (CSV line, or the fields that matter). Empty:
# every LEI SWIFT has published passes (2,254 to 2,275 at every release
# tag, measured for ADR 0015).
EXCEPTIONS: list[dict[str, str]] = []


def mod97(lei: str) -> int:
    """The ISO/IEC 7064 MOD 97-10 remainder of an alphanumeric string."""
    return int("".join(str(int(ch, 36)) for ch in lei)) % 97


def lei_problem(lei: str) -> str | None:
    """None if the LEI is valid, else which check it fails."""
    if not LEI_FORMAT.fullmatch(lei):
        return "format: not 18 characters 0-9 or A-Z then 2 digits"
    if mod97(lei) != 1:
        return f"check digits: MOD 97-10 remainder {mod97(lei)}, not 1"
    return None


def check(registry: dict, exceptions: list[dict[str, str]] = EXCEPTIONS) -> dict:
    """{"checked", "failures", "excepted", "stale"} for one loaded registry."""
    excepted_keys = {(e["mic"], e["lei"]) for e in exceptions}
    by_mic = {m["mic"]: m for m in registry["mics"]}
    checked, failures, excepted = 0, [], []
    for m in registry["mics"]:
        lei = m.get("lei")
        if lei is None:
            continue
        checked += 1
        problem = lei_problem(lei)
        if problem is None:
            continue
        item = {"mic": m["mic"], "lei": lei, "problem": problem}
        (excepted if (m["mic"], lei) in excepted_keys else failures).append(item)
    stale = []
    for e in exceptions:
        entry = by_mic.get(e["mic"])
        if entry is None:
            stale.append({**e, "why": "the MIC is no longer in iso10383.json"})
        elif entry.get("lei") != e["lei"]:
            stale.append({**e, "why": f"the MIC now carries {entry.get('lei')!r}"})
        elif lei_problem(e["lei"]) is None:
            stale.append({**e, "why": "the LEI now passes both checks"})
    return {"checked": checked, "failures": failures, "excepted": excepted, "stale": stale}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--registry", type=Path, default=REGISTRY)
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args(argv)
    try:
        registry = json.loads(args.registry.read_text(encoding="utf-8"))
        registry["mics"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"check_lei: cannot read {args.registry}: {e}", file=sys.stderr)
        return 2
    result = check(registry)
    code = 1 if result["failures"] or result["stale"] else 0
    if args.json:
        print(json.dumps({**result, "exit": code}, indent=2))
        return code
    for f in result["failures"]:
        print(f"FAIL {f['mic']}: LEI {f['lei']}: {f['problem']}")
    for f in result["excepted"]:
        print(f"EXCEPTED {f['mic']}: LEI {f['lei']}: {f['problem']}")
    for s in result["stale"]:
        print(f"STALE EXCEPTION {s['mic']} {s['lei']} ({s['date']}): {s['why']}")
    if code == 0:
        print(f"OK: {result['checked']} LEIs, every one valid (ISO 17442-1, MOD 97-10)"
              + (f"; {len(result['excepted'])} accepted by exception" if result["excepted"] else ""))
    else:
        print(f"{len(result['failures'])} failing LEI(s), {len(result['stale'])} stale exception(s), "
              f"of {result['checked']} LEIs")
    return code


if __name__ == "__main__":
    sys.exit(main())
