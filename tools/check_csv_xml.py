#!/usr/bin/env python3
"""Compare SWIFT's CSV and XML readings of one MIC publication.

SWIFT publishes each ISO 10383 publication twice, on
https://www.iso20022.org/market-identifier-codes: ISO10383_MIC.csv,
which the refresh parses, and ISO10383_MIC.xml (schema ISO10383_MIC.xsd,
in the same directory). This tool reads both and compares them record
by record and field by field, keyed by MIC. It never edits anything:
a difference is reported for a human to decide (ADR 0015's principle).

The XML: a <dataroot> root whose `generated` attribute is SWIFT's
publication time, then one <ISO10383_MIC> element per record. Element
names escape characters in the CSV column names as _xHHHH_ (Microsoft
Access style): OPERATING_x0020_MIC is "OPERATING MIC", OPRT_x002F_SGMT
is "OPRT/SGMT". The tool un-escapes them and requires each to be one of
the seventeen columns tools/fetch_swift_mic.py reads (REQUIRED_COLUMNS).
Parsing uses the standard library only (xml.etree.ElementTree).

The comparison is exact string equality after one rule: a missing XML
element and an empty one both read as the empty string, which is what
an empty CSV cell reads as. Whitespace is compared as is: SWIFT's names
contain double spaces ("EURONEXT  UK - REPORTING SERVICES"), and so do
both files. tools/fetch_swift_mic.py keeps the six free-text columns
exactly as published (clean_text()) and strips leading and trailing
whitespace from codes, enumerations and dates (clean()); the tool does
not copy that, and reports, as a finding apart from the comparison,
every code or date value the parser would change that way. (Until
v1.3.0 the parser stripped every column, and the finding listed six
free-text values of the 2026-12-14 publication.)

  python3 tools/check_csv_xml.py --csv raw/MIC_new.csv --xml raw/MIC_new.xml [--json]
  python3 tools/check_csv_xml.py --data iso10383.json --xml FILE [--json]

--data compares the XML with a registry file already parsed from the
CSV, instead of the raw CSV: the XML's records then go through the CSV
parser's own mapping (fetch_swift_mic.build_entry), and the entries are
compared field by field. It is how a past publication is checked when
only its iso10383.json is kept.

Exit codes:
  0  identical: the same MICs, every field equal
  1  differences: a MIC in only one file, a field that differs, or a MIC
     twice in one file
  2  could not run: a file missing or unreadable, XML that does not
     parse, an unexpected root, record or column name
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_swift_mic as fetch  # noqa: E402

ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")
ROOT_TAG, RECORD_TAG = "dataroot", "ISO10383_MIC"
COLUMNS = sorted(fetch.REQUIRED_COLUMNS)


class Unreadable(Exception):
    pass


def unescape(name: str) -> str:
    """OPERATING_x0020_MIC -> OPERATING MIC."""
    return ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), name)


def read_xml(path: Path) -> tuple[str | None, list[dict[str, str]]]:
    """(generated, records): each record maps every column to its text."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as e:
        raise Unreadable(f"{path}: {e}") from e
    if root.tag != ROOT_TAG:
        raise Unreadable(f"{path}: root element is <{root.tag}>, not <{ROOT_TAG}>")
    records = []
    for i, rec in enumerate(root, 1):
        if rec.tag != RECORD_TAG:
            raise Unreadable(f"{path}: element {i} is <{rec.tag}>, not <{RECORD_TAG}>")
        row = dict.fromkeys(COLUMNS, "")
        for el in rec:
            col = unescape(el.tag)
            if col not in fetch.REQUIRED_COLUMNS:
                raise Unreadable(f"{path}: record {i}: unexpected column <{el.tag}> ({col!r})")
            row[col] = el.text or ""
        records.append(row)
    return root.get("generated"), records


def read_csv(path: Path) -> list[dict[str, str]]:
    try:
        return [row for _, row in fetch.iter_rows(path)]
    except (OSError, ValueError, csv.Error) as e:
        raise Unreadable(f"{path}: {e}") from e


def by_mic(records: list[dict], key: str) -> tuple[dict[str, dict], list[str]]:
    counts = Counter(r[key] for r in records)
    return {r[key]: r for r in records}, sorted(m for m, n in counts.items() if n > 1)


def compare(left: list[dict], right: list[dict], key: str, fields: list[str]) -> dict:
    """MICs in only one side, MICs twice in a side, and per-field differences."""
    a, dup_a = by_mic(left, key)
    b, dup_b = by_mic(right, key)
    diffs = [{"mic": m, "field": f, "csv": a[m][f], "xml": b[m][f]}
             for m in sorted(a.keys() & b.keys()) for f in fields if a[m][f] != b[m][f]]
    return {"only_csv": sorted(a.keys() - b.keys()), "only_xml": sorted(b.keys() - a.keys()),
            "duplicate_csv": dup_a, "duplicate_xml": dup_b, "diffs": diffs,
            "compared": len(a.keys() & b.keys())}


def stripped_by_parser(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Code, enumeration and date values that fetch_swift_mic.clean() changes
    beyond empty -> None. Free-text columns are kept as published."""
    out = []
    for row in rows:
        for col in COLUMNS:
            if col in fetch.FREE_TEXT_COLUMNS:
                continue
            raw = row.get(col) or ""
            if raw and raw != raw.strip():
                out.append({"mic": row.get("MIC", ""), "field": col, "value": raw})
    return out


def xml_as_entries(records: list[dict[str, str]]) -> list[dict]:
    """The XML records through the CSV parser's own mapping (build_entry)."""
    entries = []
    for i, row in enumerate(records, 2):
        try:
            entries.append(fetch.build_entry(row, i))
        except ValueError as e:
            raise Unreadable(f"XML record {i - 1}: the CSV parser rejects it: {e}") from e
    return entries


def run(csv_path: Path | None, data_path: Path | None, xml_path: Path) -> dict:
    generated, xml_records = read_xml(xml_path)
    if data_path is not None:
        try:
            data = json.loads(data_path.read_text(encoding="utf-8"))["mics"]
        except (OSError, ValueError, KeyError) as e:
            raise Unreadable(f"{data_path}: {e}") from e
        fields = sorted(data[0]) if data else []
        result = compare(data, xml_as_entries(xml_records), "mic", fields)
        # The registry holds values after clean(); the finding is then read
        # from the XML's own values.
        result["against"], result["stripped_by_parser"] = str(data_path), stripped_by_parser(xml_records)
    else:
        rows = read_csv(csv_path)
        result = compare(rows, xml_records, "MIC", COLUMNS)
        result["against"], result["stripped_by_parser"] = str(csv_path), stripped_by_parser(rows)
    result.update(generated=generated, xml=str(xml_path), xml_records=len(xml_records))
    result["identical"] = not any(result[k] for k in
                                  ("only_csv", "only_xml", "duplicate_csv", "duplicate_xml", "diffs"))
    return result


def render(r: dict) -> str:
    lines = [f"XML generated (SWIFT's publication time): {r['generated'] or 'not given'}",
             f"XML {r['xml']}: {r['xml_records']} records; compared with {r['against']}: "
             f"{r['compared']} MICs in both"]
    for key, label in (("only_csv", "only in the CSV side"), ("only_xml", "only in the XML"),
                       ("duplicate_csv", "twice in the CSV side"), ("duplicate_xml", "twice in the XML")):
        if r[key]:
            lines.append(f"  {label}: {len(r[key])}: {' '.join(r[key][:20])}"
                         + (" ..." if len(r[key]) > 20 else ""))
    for d in r["diffs"][:50]:
        lines.append(f"  {d['mic']} {d['field']}: CSV side {d['csv']!r}, XML {d['xml']!r}")
    if len(r["diffs"]) > 50:
        lines.append(f"  ... and {len(r['diffs']) - 50} more field differences")
    if r["stripped_by_parser"]:
        lines.append(f"finding: tools/fetch_swift_mic.py strips {len(r['stripped_by_parser'])} value(s) "
                     "with leading or trailing whitespace; the registry does not carry them as published:")
        lines += [f"  {s['mic']} {s['field']}: {s['value']!r}" for s in r["stripped_by_parser"][:20]]
    lines.append("identical: same MICs, every field equal" if r["identical"]
                 else f"differences: {len(r['only_csv']) + len(r['only_xml'])} MIC(s) in one side only, "
                      f"{len(r['diffs'])} field difference(s)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv", type=Path, help="SWIFT's CSV, as downloaded")
    src.add_argument("--data", type=Path, help="a registry file parsed from the CSV")
    ap.add_argument("--xml", type=Path, required=True, help="SWIFT's XML, as downloaded")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args(argv)
    try:
        result = run(args.csv, args.data, args.xml)
    except Unreadable as e:
        print(f"check_csv_xml: could not run: {e}", file=sys.stderr)
        return 2
    code = 0 if result["identical"] else 1
    print(json.dumps({**result, "exit": code}, indent=2) if args.json else render(result))
    return code


if __name__ == "__main__":
    sys.exit(main())
