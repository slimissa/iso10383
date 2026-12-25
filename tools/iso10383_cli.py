#!/usr/bin/env python3
"""iso10383 — command-line interface to the ISO 10383 MIC registry.

Eleven subcommands:

  lookup MIC            all fields for one MIC
  list                  filter across the registry (--country, --category,
                        --status, --mic-type, --acronym)
  segments MIC          direct segment children of an operating MIC
  parent MIC            the operating_mic field of a segment
  expired --since DATE  expired MICs on or after DATE
  validate MIC...       exit 0 if all exist
  search QUERY          substring on market_name and acronym
  info                  registry metadata
  check                 built-in smoke test
  successor MIC         the MIC(s) SWIFT's notes name as its successor;
                        --reverse for its predecessors (ADR 0018)
  valid-on MIC DATE     whether the MIC is valid on DATE in the
                        loaded snapshot (ADR 0017)

Five output modes (mutually exclusive):

  --json   JSON object or array
  --jsonl  one JSON object per line
  --csv    columns match iso10383.csv
  --tsv    columns match iso10383.tsv
  --raw F  bare FIELD values, one per line

Exit codes: 0 OK, 1 not found, 2 usage, 3 registry missing.

`successor` reads iso10383-succession.json beside the registry (or
--succession PATH, or $ISO10383_SUCCESSION). It prints one line per
edge, `old → new  kind  (stated by X)`, one step only: XNYF gives ICUS,
and ICUS gives IFUS. No edge prints nothing and exits 0; a MIC not in
the registry exits 1, as `lookup`; a missing succession file exits 3.

`valid-on` prints `valid` or `not valid`, then `(snapshot DATE)`: valid
on D means creation_date <= D < expiration_date (half-open; a null
expiration_date is open-ended), on the loaded snapshot only. A date
after the snapshot adds `, scheduled as of the snapshot`: a later
snapshot can change the answer. Its own exit codes: 0 valid, 4 not
valid, 1 MIC not in the registry, 2 malformed date, 3 missing or
invalid registry (as every subcommand). Each code has one meaning.

Color: on when stdout is a TTY, off when piped. Override with
ISO10383_COLOR=never|auto|always or --color/--no-color. NO_COLOR is
respected unless --color=always is given.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import signal
import sys
from pathlib import Path
from typing import Any, Iterable

from export_columns import CSV_COLUMNS

EXIT_OK = 0
EXIT_NOT_FOUND = 1
EXIT_USAGE = 2
EXIT_NO_REGISTRY = 3
EXIT_NOT_VALID = 4   # valid-on only: the MIC is not valid on the date (3 is a missing registry)

DEFAULT_REGISTRY = Path("iso10383.json")
ENV_REGISTRY = "ISO10383_REGISTRY"
ENV_COLOR = "ISO10383_COLOR"
ENV_SUCCESSION = "ISO10383_SUCCESSION"
SUCCESSION_NAME = "iso10383-succession.json"

MIC_RE = re.compile(r"^[A-Z0-9]{4}$")


def _upper(s: str) -> str:
    """argparse type: MIC and filter arguments are case-insensitive, as in
    the four wrappers. Folding happens before the pattern and choices checks."""
    return s.upper()

# ---------------------------------------------------------------- color

class C:
    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.reset = "\033[0m" if enabled else ""
        self.bold  = "\033[1m"  if enabled else ""
        self.dim   = "\033[2m"  if enabled else ""
        self.red   = "\033[31m" if enabled else ""
        self.green = "\033[32m" if enabled else ""
        self.cyan  = "\033[36m" if enabled else ""


def _install_sigpipe() -> None:
    """Match Unix conventions: die silently when stdout's pipe closes."""
    try:
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    except (AttributeError, ValueError):
        pass


def color_decision(args: argparse.Namespace) -> bool:
    if getattr(args, "no_color", False):
        return False
    if getattr(args, "color", None) == "always":
        return True
    if getattr(args, "color", None) == "never":
        return False
    env = os.environ.get(ENV_COLOR, "auto").lower()
    if env == "always":
        return True
    if env == "never":
        return False
    if os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()

# ---------------------------------------------------------------- registry

def load_registry(path: Path) -> dict:
    if not path.is_file():
        print(f"registry not found: {path}", file=sys.stderr)
        sys.exit(EXIT_NO_REGISTRY)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"registry unreadable: {e}", file=sys.stderr)
        sys.exit(EXIT_NO_REGISTRY)
    if "mics" not in data or "meta" not in data:
        print(f"registry missing 'mics' or 'meta': {path}", file=sys.stderr)
        sys.exit(EXIT_NO_REGISTRY)
    return data


def index_by_mic(data: dict) -> dict[str, dict]:
    return {m["mic"]: m for m in data["mics"]}

# ---------------------------------------------------------------- output

def _scalar(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return " ".join(str(x) for x in v)
    return str(v)


def emit_csv(rows: list[dict], delimiter: str) -> None:
    buf = io.StringIO(newline="")
    w = csv.DictWriter(
        buf, fieldnames=list(CSV_COLUMNS), delimiter=delimiter,
        quoting=csv.QUOTE_MINIMAL, lineterminator="\n",
    )
    w.writeheader()
    for r in rows:
        w.writerow({c: _scalar(r.get(c)) for c in CSV_COLUMNS})
    sys.stdout.write(buf.getvalue())


def emit_json(obj: Any) -> None:
    sys.stdout.write(
        json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )


def emit_jsonl(rows: Iterable[dict]) -> None:
    for r in rows:
        sys.stdout.write(
            json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n"
        )


def emit_raw(rows: Iterable[dict], field: str) -> None:
    for r in rows:
        v = r.get(field)
        if v is None:
            continue
        if isinstance(v, list):
            for x in v:
                sys.stdout.write(f"{x}\n")
        else:
            sys.stdout.write(f"{v}\n")


def emit_table(rows: list[dict], fields: list[str], c: C) -> None:
    if not rows:
        return
    widths = {f: max(len(f), max(len(_scalar(r.get(f))) for r in rows))
              for f in fields}
    header = "  ".join(f"{c.bold}{f.upper():<{widths[f]}}{c.reset}"
                       for f in fields)
    print(header)
    for r in rows:
        print("  ".join(f"{_scalar(r.get(f)):<{widths[f]}}" for f in fields))


def emit_kv(entry: dict, c: C) -> None:
    width = max(len(k) for k in entry)
    for k in sorted(entry):
        v = entry[k]
        if v is None:
            v = ""
        print(f"{c.bold}{k:<{width}}{c.reset}  {v}")


def dispatch(rows: list[dict], args: argparse.Namespace, c: C,
             human: bool = True, human_fields: list[str] | None = None) -> None:
    """Route to the requested output mode. `human` is the fallback when
    no mode is set."""
    if args.json:
        emit_json(rows if len(rows) != 1 else rows[0])
    elif args.jsonl:
        emit_jsonl(rows)
    elif args.csv:
        emit_csv(rows, ",")
    elif args.tsv:
        emit_csv(rows, "\t")
    elif args.raw:
        emit_raw(rows, args.raw)
    elif human:
        if len(rows) == 1:
            emit_kv(rows[0], c)
        else:
            emit_table(rows, human_fields or list(CSV_COLUMNS), c)

# ---------------------------------------------------------------- commands

def cmd_lookup(data: dict, mic: str, args, c) -> int:
    if not MIC_RE.fullmatch(mic):
        print(f"invalid MIC: {mic!r}", file=sys.stderr)
        return EXIT_USAGE
    by = index_by_mic(data)
    entry = by.get(mic)
    if entry is None:
        print(f"not found: {mic}", file=sys.stderr)
        return EXIT_NOT_FOUND
    dispatch([entry], args, c)
    return EXIT_OK


def cmd_list(data: dict, args, c) -> int:
    rows = data["mics"]
    if args.country:
        rows = [m for m in rows if m.get("country_code") == args.country]
    if args.category:
        rows = [m for m in rows if m.get("market_category") == args.category]
    if args.status:
        rows = [m for m in rows if m.get("status") == args.status]
    if args.mic_type:
        rows = [m for m in rows if m.get("mic_type") == args.mic_type]
    if args.acronym is not None:
        # Exact, as the wrappers' by_acronym: case-insensitive, surrounding
        # whitespace ignored on both sides; a blank key matches nothing.
        key = args.acronym.strip().upper()
        rows = [m for m in rows if key and (m.get("acronym") or "").strip().upper() == key]
        rows = sorted(rows, key=lambda m: m["mic"])
    dispatch(rows, args, c,
             human_fields=["mic", "mic_type", "status",
                           "country_code", "market_category", "market_name"])
    return EXIT_OK


def cmd_segments(data: dict, mic: str, args, c) -> int:
    if not MIC_RE.fullmatch(mic):
        print(f"invalid MIC: {mic!r}", file=sys.stderr)
        return EXIT_USAGE
    by = index_by_mic(data)
    if mic not in by:
        print(f"not found: {mic}", file=sys.stderr)
        return EXIT_NOT_FOUND
    # Direct children only. A grandchild whose parent is another segment
    # is not listed here; use `parent` to walk one hop at a time.
    rows = [m for m in data["mics"]
            if m["mic_type"] == "SEGMENT" and m["operating_mic"] == mic]
    dispatch(rows, args, c,
             human_fields=["mic", "mic_type", "status",
                           "country_code", "market_category", "market_name"])
    return EXIT_OK


def cmd_parent(data: dict, mic: str, args, c) -> int:
    if not MIC_RE.fullmatch(mic):
        print(f"invalid MIC: {mic!r}", file=sys.stderr)
        return EXIT_USAGE
    by = index_by_mic(data)
    entry = by.get(mic)
    if entry is None:
        print(f"not found: {mic}", file=sys.stderr)
        return EXIT_NOT_FOUND
    parent = entry["operating_mic"]
    if args.raw:
        print(parent)
        return EXIT_OK
    if args.json:
        emit_json({"mic": mic, "operating_mic": parent,
                   "is_self": parent == mic})
        return EXIT_OK
    # Human
    if parent == mic:
        print(f"{c.dim}{mic} is an operating MIC (self-referencing){c.reset}")
    else:
        print(f"{mic} -> {parent}")
    return EXIT_OK


def cmd_expired(data: dict, since: str, args, c) -> int:
    if since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", since):
        print(f"invalid --since (want YYYY-MM-DD): {since!r}", file=sys.stderr)
        return EXIT_USAGE
    rows = [m for m in data["mics"] if m["status"] == "EXPIRED"]
    if since:
        rows = [m for m in rows
                if (m.get("expiration_date") or "") >= since]
    rows.sort(key=lambda m: m.get("expiration_date") or "")
    dispatch(rows, args, c,
             human_fields=["mic", "expiration_date",
                           "country_code", "market_name"])
    return EXIT_OK


def load_succession(path: Path) -> list[dict]:
    if not path.is_file():
        print(f"succession file not found: {path}", file=sys.stderr)
        sys.exit(EXIT_NO_REGISTRY)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return list(doc["edges"])
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        print(f"succession file unreadable: {path}: {e}", file=sys.stderr)
        sys.exit(EXIT_NO_REGISTRY)


def succession_path(args) -> Path:
    if args.succession is not None:
        return args.succession
    env = os.environ.get(ENV_SUCCESSION)
    return Path(env) if env else args.registry.with_name(SUCCESSION_NAME)


def cmd_successor(data: dict, mic: str, args, c) -> int:
    if not MIC_RE.fullmatch(mic):
        print(f"invalid MIC: {mic!r}", file=sys.stderr)
        return EXIT_USAGE
    if mic not in index_by_mic(data):
        print(f"not found: {mic}", file=sys.stderr)
        return EXIT_NOT_FOUND
    if args.csv or args.tsv:
        print("successor: --csv and --tsv are not available; use --json, --jsonl or --raw",
              file=sys.stderr)
        return EXIT_USAGE
    side = "new" if args.reverse else "old"
    rows = [e for e in load_succession(succession_path(args)) if e[side] == mic]
    if args.json:
        emit_json(rows)
    elif args.jsonl:
        emit_jsonl(rows)
    elif args.raw:
        emit_raw(rows, args.raw)
    else:
        for e in rows:
            print(f"{e['old']} → {e['new']}  {e['kind']}  {c.dim}(stated by {e['stated_by']}){c.reset}")
    return EXIT_OK


def _is_day(s: str) -> bool:
    import datetime
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return False
    try:
        datetime.date.fromisoformat(s)
    except ValueError:
        return False
    return True


def cmd_valid_on(data: dict, mic: str, day: str, args, c) -> int:
    if not MIC_RE.fullmatch(mic):
        print(f"invalid MIC: {mic!r}", file=sys.stderr)
        return EXIT_USAGE
    if not _is_day(day):
        print(f"invalid date (want YYYY-MM-DD): {day!r}", file=sys.stderr)
        return EXIT_USAGE
    entry = index_by_mic(data).get(mic)
    if entry is None:
        print(f"not found: {mic}", file=sys.stderr)
        return EXIT_NOT_FOUND
    end = entry.get("expiration_date")
    valid = entry["creation_date"] <= day and (end is None or day < end)
    snapshot = data["meta"]["source_snapshot"]
    scheduled = day > snapshot
    if args.json:
        emit_json({"mic": mic, "date": day, "valid": valid, "source_snapshot": snapshot,
                   "scheduled": scheduled})
    else:
        word = f"{c.green}valid{c.reset}" if valid else f"{c.red}not valid{c.reset}"
        tail = ", scheduled as of the snapshot" if scheduled else ""
        print(f"{word} {c.dim}(snapshot {snapshot}{tail}){c.reset}")
    return EXIT_OK if valid else EXIT_NOT_VALID


def cmd_validate(data: dict, mics: list[str], args, c) -> int:
    by = index_by_mic(data)
    missing = [m for m in mics if m not in by]
    if missing:
        for m in missing:
            print(f"not found: {m}", file=sys.stderr)
        return EXIT_NOT_FOUND
    if not args.quiet:
        print(f"{c.green}OK{c.reset}: {len(mics)} MIC(s) validated")
    return EXIT_OK


def cmd_search(data: dict, query: str, args, c) -> int:
    q = query.lower()
    rows = [m for m in data["mics"]
            if q in (m.get("market_name") or "").lower()
            or q in (m.get("acronym") or "").lower()]
    dispatch(rows, args, c,
             human_fields=["mic", "mic_type", "status",
                           "acronym", "market_name"])
    return EXIT_OK


def cmd_info(data: dict, args, c) -> int:
    meta = data["meta"]
    if args.json:
        emit_json(meta)
        return EXIT_OK
    emit_kv({k: meta[k] for k in ("version", "updated", "source_snapshot",
                                  "source_url", "source_hash")}, c)
    counts = meta["counts"]
    print()
    print(f"{c.bold}counts{c.reset}")
    for k in ("operating", "segment", "active", "updated", "expired", "total"):
        print(f"  {k:<10}  {counts[k]}")
    broken = len(meta.get("broken_chains", []))
    print(f"  {'broken':<10}  {broken}")
    return EXIT_OK


def cmd_check(data: dict, args, c) -> int:
    """Built-in smoke test. Loads the registry and asserts invariants."""
    by = index_by_mic(data)
    failures: list[str] = []

    def expect(cond: bool, msg: str) -> None:
        if not cond:
            failures.append(msg)

    ground_truth = {
        "XNYS": {"mic_type": "OPERATING", "country_code": "US"},
        "XLON": {"mic_type": "OPERATING", "country_code": "GB"},
        "XTKS": {"mic_type": "SEGMENT",   "country_code": "JP"},
        "XPAR": {"country_code": "FR"},
    }
    for mic, want in ground_truth.items():
        e = by.get(mic)
        if e is None:
            failures.append(f"{mic} missing")
            continue
        for field, expected in want.items():
            expect(e.get(field) == expected,
                   f"{mic}.{field} = {e.get(field)!r}, want {expected!r}")

    for m in data["mics"]:
        if m["mic_type"] == "OPERATING" and m["operating_mic"] != m["mic"]:
            failures.append(f"{m['mic']}: operating not self-referencing")
            break

    expect(len(data["meta"].get("broken_chains", [])) == 0,
           "broken_chains not empty")
    expect(data["meta"]["counts"]["operating"] >= 1500,
           "operating count below 1500")
    expect(data["meta"]["counts"]["segment"] >= 1000,
           "segment count below 1000")
    expect(data["meta"]["counts"]["total"] >= 2500,
           "total count below 2500")

    if failures:
        for f in failures:
            print(f"{c.red}FAIL{c.reset}: {f}", file=sys.stderr)
        return EXIT_NOT_FOUND

    if not args.quiet:
        c_meta = data["meta"]["counts"]
        print(f"{c.green}OK{c.reset}: {len(data['mics'])} MICs, "
              f"{c_meta['operating']} operating, "
              f"{c_meta['segment']} segment, 0 broken chains")
    return EXIT_OK

# ---------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="iso10383",
        description="Query the ISO 10383 MIC registry.",
    )
    p.add_argument("--registry", type=Path,
                   default=Path(os.environ.get(ENV_REGISTRY,
                                               str(DEFAULT_REGISTRY))),
                   help=f"Path to iso10383.json (default: $"
                        f"{ENV_REGISTRY} or ./{DEFAULT_REGISTRY})")
    # Output flags live on every subparser so they may be given after
    # the subcommand, e.g. `iso10383 lookup XNYS --json`.
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--color", choices=["never", "auto", "always"],
                        default=None)
    output.add_argument("--no-color", action="store_true")
    output.add_argument("--quiet", action="store_true")
    out = output.add_mutually_exclusive_group()
    out.add_argument("--json", action="store_true")
    out.add_argument("--jsonl", action="store_true")
    out.add_argument("--csv", action="store_true")
    out.add_argument("--tsv", action="store_true")
    out.add_argument("--raw", metavar="FIELD")

    sub = p.add_subparsers(dest="cmd", required=True, metavar="SUBCOMMAND")

    sp = sub.add_parser("lookup", help="all fields for one MIC",
                        parents=[output])
    sp.add_argument("mic", type=_upper)

    sp = sub.add_parser("list", help="filter across the registry",
                        parents=[output])
    sp.add_argument("--country", metavar="CC", type=_upper)
    sp.add_argument("--category", metavar="CODE", type=_upper)
    sp.add_argument("--status", choices=["ACTIVE", "UPDATED", "EXPIRED"],
                    type=_upper)
    sp.add_argument("--mic-type", choices=["OPERATING", "SEGMENT"],
                    type=_upper)
    sp.add_argument("--acronym", metavar="TEXT",
                    help="exact acronym, case-insensitive (several MICs can share one)")

    sp = sub.add_parser("segments", help="direct segments of a parent MIC",
                        parents=[output])
    sp.add_argument("mic", type=_upper)

    sp = sub.add_parser("parent", help="the operating_mic of a MIC",
                        parents=[output])
    sp.add_argument("mic", type=_upper)

    sp = sub.add_parser("expired", help="expired MICs",
                        parents=[output])
    sp.add_argument("--since", metavar="YYYY-MM-DD", default="")

    sp = sub.add_parser("validate", help="exit 0 if every MIC exists",
                        parents=[output])
    sp.add_argument("mics", nargs="+", type=_upper)

    sp = sub.add_parser("search", help="substring on market_name and acronym",
                        parents=[output])
    sp.add_argument("query")

    sub.add_parser("info", help="registry metadata",
                   parents=[output])
    sub.add_parser("check", help="built-in smoke test",
                   parents=[output])

    sp = sub.add_parser("successor", help="successors SWIFT's notes state (ADR 0018)",
                        parents=[output])
    sp.add_argument("mic", type=_upper)
    sp.add_argument("--reverse", action="store_true",
                    help="print the predecessors instead")
    sp.add_argument("--succession", type=Path, default=None,
                    help=f"path to {SUCCESSION_NAME} (default: ${ENV_SUCCESSION}, "
                         "or beside the registry)")

    sp = sub.add_parser("valid-on", help="whether a MIC is valid on a date (ADR 0017)",
                        parents=[output])
    sp.add_argument("mic", type=_upper)
    sp.add_argument("date", metavar="YYYY-MM-DD")

    return p


def main(argv: list[str] | None = None) -> int:
    _install_sigpipe()
    args = build_parser().parse_args(argv)
    c = C(color_decision(args))
    data = load_registry(args.registry)

    try:
        if args.cmd == "lookup":
            return cmd_lookup(data, args.mic, args, c)
        if args.cmd == "list":
            return cmd_list(data, args, c)
        if args.cmd == "segments":
            return cmd_segments(data, args.mic, args, c)
        if args.cmd == "parent":
            return cmd_parent(data, args.mic, args, c)
        if args.cmd == "expired":
            return cmd_expired(data, args.since, args, c)
        if args.cmd == "validate":
            return cmd_validate(data, args.mics, args, c)
        if args.cmd == "search":
            return cmd_search(data, args.query, args, c)
        if args.cmd == "info":
            return cmd_info(data, args, c)
        if args.cmd == "check":
            return cmd_check(data, args, c)
        if args.cmd == "successor":
            return cmd_successor(data, args.mic, args, c)
        if args.cmd == "valid-on":
            return cmd_valid_on(data, args.mic, args.date, args, c)
    except BrokenPipeError:
        # Consumer closed the pipe (e.g. `| head`). Not an error.
        try:
            sys.stdout.close()
        finally:
            return EXIT_OK

    print(f"unknown subcommand: {args.cmd}", file=sys.stderr)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
