"""ISO 10383 MIC registry fetcher.

Downloads and parses the SWIFT-published MIC file into iso10383.json.

Two phases, deliberately separated:
  download()  -- network, cached to raw/MIC_YYYYMMDD.csv
  parse()     -- reads the cached file, emits iso10383.json

download_xml() fetches the XML file SWIFT publishes beside the CSV, with
the same size floor and failure handling. Its records are never parsed
into the registry: tools/check_csv_xml.py compares the two readings of
one publication (ADR 0015's principle: check, never edit). One value is
taken from it: the root's `generated` attribute, SWIFT's own publication
time, as published (no timezone). With --xml PATH, parse writes it as
meta.source_generated (schema 1.1.0). When the XML cannot be read, or
the attribute is missing or malformed, the key is left out (it is
optional) and the reason is printed on a line starting
"source_generated not written:". meta.source_snapshot stays the fetch
date (ADR 0017).

The download is the only network step. The parse reads the cached file
so CI can re-run it without hitting SWIFT.

Ground truth: docs/source_format.md.

Design notes
------------
* Parsing and linking are separate steps. A row that is structurally
  malformed is a hard error (raise). A row that references a parent
  which does not resolve is a soft error (record, continue).
* A broken chain is a real-world condition, not a parse bug. The
  validator decides policy; the fetcher faithfully represents the source.
* Output is deterministic: sort_keys=True, entries sorted by mic, LF
  line endings, trailing newline. Two runs on the same input produce
  byte-identical output.
* SWIFT's text as published (ADR 0001, ADR 0011: the file is carried as
  SWIFT publishes it). Two rules, by kind of field:
  - free text (FREE_TEXT_FIELDS: market_name, legal_entity_name,
    acronym, city, website, note) goes through clean_text(): SWIFT's
    characters are kept exactly, leading and trailing spaces and tabs
    included. Only a value that is empty or whitespace-only becomes
    None, since it carries no text.
  - codes, enumerations and dates (mic, operating_mic, OPRT/SGMT,
    status, market_category, country_code, lei, every date) go through
    clean(), which strips: a space there is a framing error, not data,
    and a stripped value that then fails its pattern is still an error.
  Until v1.3.0 every field was stripped, and six values of the
  2026-12-14 publication lost a leading space or tab.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Iterator

# --- Constants ---------------------------------------------------------------

SOURCE_URL = (
    "https://www.iso20022.org/sites/default/files/ISO10383_MIC/ISO10383_MIC.csv"
)
# The same publication as XML, linked beside the CSV on SWIFT's page
# (https://www.iso20022.org/market-identifier-codes), with its schema at
# ISO10383_MIC.xsd in the same directory.
XML_URL = (
    "https://www.iso20022.org/sites/default/files/ISO10383_MIC/ISO10383_MIC.xml"
)
MIN_DOWNLOAD_BYTES = 100_000

MIC_RE = re.compile(r"^[A-Z0-9]{4}$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
DATE_RE = re.compile(r"^\d{8}$")

MIC_TYPE_MAP: dict[str, str] = {
    "OPRT": "OPERATING",
    "SGMT": "SEGMENT",
}

STATUS_MAP: dict[str, str] = {
    "ACTIVE": "ACTIVE",
    "UPDATED": "UPDATED",
    "EXPIRED": "EXPIRED",
}

# Union of the 16 codes defined by the Release 2.0 factsheet. The current
# snapshot uses 14 of them; the enum is the union so a future assignment
# of ARMS or CTPS does not fail the schema. See D4.
MARKET_CATEGORY_SET: set[str] = {
    "ATSS", "APPA", "ARMS", "CTPS", "CASP", "DCMS", "IDQS", "MLTF",
    "NSPD", "OTFS", "OTHR", "RMOS", "RMKT", "SEFS", "SINT", "TRFS",
}

REQUIRED_COLUMNS: frozenset[str] = frozenset({
    "MIC",
    "OPERATING MIC",
    "OPRT/SGMT",
    "MARKET NAME-INSTITUTION DESCRIPTION",
    "LEGAL ENTITY NAME",
    "LEI",
    "MARKET CATEGORY CODE",
    "ACRONYM",
    "ISO COUNTRY CODE (ISO 3166)",
    "CITY",
    "WEBSITE",
    "STATUS",
    "CREATION DATE",
    "LAST UPDATE DATE",
    "LAST VALIDATION DATE",
    "EXPIRY DATE",
    "COMMENTS",
})


# --- Small helpers -----------------------------------------------------------

def clean(raw: str | None) -> str | None:
    """Codes, enumerations and dates: strip whitespace; empty becomes None."""
    if raw is None:
        return None
    raw = raw.strip()
    return raw or None


# The six free-text columns, by their iso10383.json names and SWIFT's headers.
FREE_TEXT_FIELDS = ("market_name", "legal_entity_name", "acronym", "city", "website", "note")
FREE_TEXT_COLUMNS = ("MARKET NAME-INSTITUTION DESCRIPTION", "LEGAL ENTITY NAME", "ACRONYM",
                     "CITY", "WEBSITE", "COMMENTS")


def clean_text(raw: str | None) -> str | None:
    """Free text: SWIFT's characters exactly; empty or whitespace-only becomes None."""
    if raw is None or not raw.strip():
        return None
    return raw


def to_iso_date(raw: str | None, row_num: int, mic: str, field: str) -> str | None:
    v = clean(raw)
    if v is None:
        return None
    if not DATE_RE.fullmatch(v):
        raise ValueError(
            f"row {row_num} (MIC {mic}): {field} not YYYYMMDD: {v!r}"
        )
    return f"{v[:4]}-{v[4:6]}-{v[6:8]}"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


# --- Download ----------------------------------------------------------------

def download(force: bool = False, target: Path | None = None) -> Path:
    """Download the current ISO 10383 CSV. Cached: pass force=True to refetch."""
    if target is None:
        target = Path("raw") / f"MIC_{date.today():%Y%m%d}.csv"
    return _download(SOURCE_URL, target, force)


def download_xml(force: bool = False, target: Path | None = None) -> Path:
    """Download the current ISO 10383 XML, as download() does the CSV."""
    if target is None:
        target = Path("raw") / f"MIC_{date.today():%Y%m%d}.xml"
    return _download(XML_URL, target, force)


def _download(url: str, target: Path, force: bool) -> Path:
    """Fetch url to target, refusing a file under MIN_DOWNLOAD_BYTES."""
    import urllib.request

    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists() and not force:
        print(f"Using cached {target}")
        return target

    print(f"Downloading {url}")
    print(f"         to {target}")
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()

    if len(data) < MIN_DOWNLOAD_BYTES:
        raise RuntimeError(
            f"download too small ({len(data)} bytes); URL may have changed"
        )

    target.write_bytes(data)
    print(f"Wrote {len(data):,} bytes")
    return target


# --- Parse -------------------------------------------------------------------

def iter_rows(csv_path: Path) -> Iterator[tuple[int, dict[str, str]]]:
    """Yield (row_num, row_dict). Row 1 is the header, so the first data
    row is row_num=2. Missing or unexpected columns fail immediately: a
    new column is a schema change and needs a code change (ADR 0003)."""
    with csv_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        missing = REQUIRED_COLUMNS - set(headers)
        if missing:
            raise ValueError(
                f"{csv_path}: missing columns: {sorted(missing)}"
            )
        unexpected = set(headers) - REQUIRED_COLUMNS
        if unexpected:
            raise ValueError(
                f"{csv_path}: unexpected columns: {sorted(unexpected)}"
            )
        for i, row in enumerate(reader):
            yield i + 2, row


def build_entry(row: dict[str, str], row_num: int) -> dict[str, Any]:
    """Convert one CSV row to a JSON entry. Raises on structurally bad
    rows. Does not resolve operating_mic against the rest of the file."""
    mic = clean(row["MIC"])
    if mic is None:
        raise ValueError(f"row {row_num}: empty MIC")
    if not MIC_RE.fullmatch(mic):
        raise ValueError(f"row {row_num}: invalid MIC {mic!r}")

    os_flag = clean(row["OPRT/SGMT"])
    if os_flag not in MIC_TYPE_MAP:
        raise ValueError(
            f"row {row_num} (MIC {mic}): unknown OPRT/SGMT {os_flag!r}"
        )
    mic_type = MIC_TYPE_MAP[os_flag]

    operating_raw = clean(row["OPERATING MIC"])
    if operating_raw is None:
        raise ValueError(f"row {row_num} (MIC {mic}): empty OPERATING MIC")
    if not MIC_RE.fullmatch(operating_raw):
        raise ValueError(
            f"row {row_num} (MIC {mic}): invalid OPERATING MIC {operating_raw!r}"
        )

    if mic_type == "OPERATING":
        if operating_raw != mic:
            raise ValueError(
                f"row {row_num} (MIC {mic}): OPERATING MIC must self-reference; "
                f"found {operating_raw!r}"
            )
    else:  # SEGMENT
        if operating_raw == mic:
            raise ValueError(
                f"row {row_num} (MIC {mic}): SEGMENT must not self-reference"
            )

    status_raw = clean(row["STATUS"])
    if status_raw not in STATUS_MAP:
        raise ValueError(
            f"row {row_num} (MIC {mic}): unknown STATUS {status_raw!r}"
        )

    category_raw = clean(row["MARKET CATEGORY CODE"])
    if category_raw is not None and category_raw not in MARKET_CATEGORY_SET:
        raise ValueError(
            f"row {row_num} (MIC {mic}): unknown MARKET CATEGORY CODE "
            f"{category_raw!r}"
        )

    country = clean(row["ISO COUNTRY CODE (ISO 3166)"])
    if country is not None and not COUNTRY_RE.fullmatch(country):
        raise ValueError(
            f"row {row_num} (MIC {mic}): invalid country {country!r}"
        )

    return {
        "mic": mic,
        "mic_type": mic_type,
        "status": STATUS_MAP[status_raw],
        "operating_mic": operating_raw,
        "market_name": clean_text(row["MARKET NAME-INSTITUTION DESCRIPTION"]),
        "legal_entity_name": clean_text(row["LEGAL ENTITY NAME"]),
        "lei": clean(row["LEI"]),
        "market_category": category_raw,
        "acronym": clean_text(row["ACRONYM"]),
        "country_code": country,
        "city": clean_text(row["CITY"]),
        "website": clean_text(row["WEBSITE"]),
        "creation_date": to_iso_date(row["CREATION DATE"], row_num, mic, "CREATION DATE"),
        "last_update_date": to_iso_date(row["LAST UPDATE DATE"], row_num, mic, "LAST UPDATE DATE"),
        "last_validation_date": to_iso_date(row["LAST VALIDATION DATE"], row_num, mic, "LAST VALIDATION DATE"),
        "expiration_date": to_iso_date(row["EXPIRY DATE"], row_num, mic, "EXPIRY DATE"),
        "note": clean_text(row["COMMENTS"]),
    }


# --- Link --------------------------------------------------------------------

def resolve_chain(mic: str, by_mic: dict[str, dict[str, Any]],
                  max_depth: int = 8) -> dict[str, Any]:
    """Follow the parent chain from `mic` upward. Return a report:

    {"ok": True,  "terminates_at": "XBER", "depth": 2}
    {"ok": False, "reason": "...", "chain": [...]}
    """
    chain = [mic]
    seen = {mic}
    cur = by_mic[mic]["operating_mic"]
    depth = 0

    while depth < max_depth:
        chain.append(cur)
        if cur in seen:
            return {"ok": False, "reason": "cycle", "chain": chain}
        seen.add(cur)
        parent = by_mic.get(cur)
        if parent is None:
            return {"ok": False, "reason": "missing parent", "chain": chain}
        if parent["mic_type"] == "OPERATING":
            return {"ok": True, "terminates_at": cur, "depth": depth + 1}
        cur = parent["operating_mic"]
        depth += 1

    return {"ok": False, "reason": "chain too deep", "chain": chain}


def link_operating_mics(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Verify every segment's chain terminates at an operating MIC.

    Returns the list of segments whose chains are broken: cycles,
    missing parents, or chains deeper than 8 levels. The validator
    decides policy; the fetcher records.
    """
    by_mic = {e["mic"]: e for e in entries}
    broken: list[dict[str, Any]] = []

    for e in entries:
        if e["mic_type"] != "SEGMENT":
            continue
        report = resolve_chain(e["mic"], by_mic)
        if not report["ok"]:
            broken.append({
                "mic": e["mic"],
                "operating_mic": e["operating_mic"],
                "reason": report["reason"],
                "chain": report["chain"],
            })

    return broken

# --- Assemble ----------------------------------------------------------------

GENERATED_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


def read_xml_generated(path: Path) -> tuple[str | None, str]:
    """(generated, reason): SWIFT's XML root `generated` attribute, as
    published, or None with the reason it could not be taken."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as e:
        return None, f"the XML could not be read ({e})"
    if root.tag != "dataroot":
        return None, f"the XML root is <{root.tag}>, not <dataroot>"
    value = root.get("generated")
    if value is None:
        return None, "the XML root has no generated attribute"
    if not GENERATED_RE.fullmatch(value):
        return None, f"the generated attribute {value!r} is not YYYY-MM-DDTHH:MM:SS"
    return value, "read from the XML"


def assemble(entries: list[dict[str, Any]], broken: list[dict[str, Any]],
             version: str, snapshot_date: str, source_hash: str,
             generated: str | None = None) -> dict[str, Any]:
    status_counts = Counter(e["status"] for e in entries)
    operating = sum(1 for e in entries if e["mic_type"] == "OPERATING")
    segment = sum(1 for e in entries if e["mic_type"] == "SEGMENT")
    extra = {"source_generated": generated} if generated is not None else {}

    return {
        "meta": {
            **extra,
            "version": version,
            "updated": snapshot_date,
            "source_snapshot": snapshot_date,
            "source_url": SOURCE_URL,
            "source_hash": source_hash,
            "counts": {
                "operating": operating,
                "segment": segment,
                "expired": status_counts.get("EXPIRED", 0),
                "active": status_counts.get("ACTIVE", 0),
                "updated": status_counts.get("UPDATED", 0),
                "total": len(entries),
            },
            "broken_chains": broken,
        },
        "mics": sorted(entries, key=lambda e: e["mic"]),
    }


# --- Write -------------------------------------------------------------------

def write_json(data: dict[str, Any], path: Path) -> None:
    """Deterministic write: sorted keys, LF, trailing newline."""
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")


# --- Entry point -------------------------------------------------------------

def parse(csv_path: Path, version: str, snapshot_date: str,
          generated: str | None = None) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for row_num, row in iter_rows(csv_path):
        entries.append(build_entry(row, row_num))

    seen: set[str] = set()
    for e in entries:
        if e["mic"] in seen:
            raise ValueError(f"duplicate MIC in file: {e['mic']}")
        seen.add(e["mic"])

    broken = link_operating_mics(entries)
    source_hash = sha256_of(csv_path)
    return assemble(entries, broken, version, snapshot_date, source_hash, generated)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fetch_swift_mic",
        description="Parse the ISO 10383 MIC CSV into iso10383.json.",
    )
    parser.add_argument(
        "--raw", type=Path,
        help="Path to a cached raw CSV. Defaults to the newest raw/MIC_*.csv.",
    )
    parser.add_argument(
        "--download", action="store_true",
        help="Download a fresh copy before parsing.",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="With --download: refetch even if a cached file exists.",
    )
    parser.add_argument(
        "--out", "-o", type=Path, default=Path("iso10383.json"),
        help="Output JSON path (default: iso10383.json).",
    )
    parser.add_argument(
        "--version", default="0.1.0",
        help="Value for meta.version (default: 0.1.0).",
    )
    parser.add_argument(
        "--snapshot-date", default=date.today().isoformat(),
        help="Value for meta.source_snapshot, YYYY-MM-DD (default: today).",
    )
    parser.add_argument(
        "--xml", type=Path, default=None,
        help="SWIFT's XML of the same publication: its generated attribute "
             "becomes meta.source_generated.",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Fail if any broken chains are found.",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Parse and report, do not write the JSON.",
    )
    args = parser.parse_args(argv)

    raw = args.raw
    if args.download:
        raw = download(force=args.force, target=raw)
    elif raw is None:
        candidates = sorted(Path("raw").glob("MIC_*.csv"))
        if not candidates:
            print(
                "No raw/MIC_*.csv found. Use --download or --raw PATH.",
                file=sys.stderr,
            )
            return 2
        raw = candidates[-1]

    print(f"Parsing {raw}")
    generated = None
    if args.xml is not None:
        generated, reason = read_xml_generated(args.xml)
        if generated is None:
            print(f"source_generated not written: {reason}")
        else:
            print(f"  source_generated: {generated} (SWIFT's publication time, from {args.xml})")
    data = parse(raw, args.version, args.snapshot_date, generated)

    c = data["meta"]["counts"]
    print(
        f"  {c['operating']} operating, "
        f"{c['segment']} segment, "
        f"{c['active']} active, "
        f"{c['updated']} updated, "
        f"{c['expired']} expired, "
        f"{c['total']} total"
    )

    broken = data["meta"]["broken_chains"]
    if broken:
        print(f"  {len(broken)} broken chain(s):")
        for b in broken[:10]:
            chain = " -> ".join(b["chain"])
            print(f"    {chain}  ({b['reason']})")
        if len(broken) > 10:
            print(f"    ... and {len(broken) - 10} more")

    if args.strict and broken:
        print("FAIL: --strict and broken chains exist", file=sys.stderr)
        return 1

    if args.dry_run:
        print("Dry run: not writing JSON.")
        return 0

    write_json(data, args.out)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())