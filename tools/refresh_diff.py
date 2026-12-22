#!/usr/bin/env python3
"""Diff two iso10383 snapshots. Print the change summary.

  python3 tools/refresh_diff.py OLD.json NEW.json

Every key of an entry is compared (the 17 fields of schema.json), not a
fixed list: until v1.1.10 the tool watched six fields and reported 12
changes for the 2026-12-15 refresh, missing GOTC and NDIG, whose
expiration_date was removed.

CHANGED counts MICs (an entry with two changed fields counts once) and
lists, per field, how many MICs changed it. Two bookkeeping dates,
last_update_date and last_validation_date, stay out of the CHANGED
count: SWIFT moves them when it touches or revalidates an entry. They
are reported on their own line, with the number of MICs whose only
change is there; they are never dropped. Each changed MIC is listed
with its fields, old and new values.

Exit codes:
  0  no removals (NEW has every OLD mic)
  1  REMOVED > 0, requires human confirmation before merge
  2  usage error
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BOOKKEEPING = ("last_update_date", "last_validation_date")
LISTED = 100


def index(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return {m["mic"]: m for m in data["mics"]}


def field_changes(old: dict, new: dict) -> dict[str, dict[str, tuple]]:
    """{mic: {field: (old, new)}} for every MIC in both files with a change."""
    out = {}
    for mic in sorted(set(old) & set(new)):
        keys = sorted((set(old[mic]) | set(new[mic])) - {"mic"})
        diff = {k: (old[mic].get(k), new[mic].get(k)) for k in keys
                if old[mic].get(k) != new[mic].get(k)}
        if diff:
            out[mic] = diff
    return out


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2

    old = index(Path(argv[0]))
    new = index(Path(argv[1]))

    added = sorted(set(new) - set(old))
    removed = sorted(set(old) - set(new))
    changes = field_changes(old, new)

    def bucket(mics):
        op = sum(1 for m in mics if old.get(m, new.get(m))["mic_type"] == "OPERATING")
        sg = sum(1 for m in mics if old.get(m, new.get(m))["mic_type"] == "SEGMENT")
        return op, sg

    added_op, added_sg = bucket(added)
    removed_op, removed_sg = bucket(removed)
    expired_added = sum(1 for m in added if new[m]["status"] == "EXPIRED")

    headline = {m: [f for f in d if f not in BOOKKEEPING] for m, d in changes.items()}
    changed = sorted(m for m, fs in headline.items() if fs)
    per_field: dict[str, int] = {}
    for m in changed:
        for f in headline[m]:
            per_field[f] = per_field.get(f, 0) + 1
    book: dict[str, int] = {}
    for d in changes.values():
        for f in d:
            if f in BOOKKEEPING:
                book[f] = book.get(f, 0) + 1
    book_only = sorted(m for m, fs in headline.items() if not fs)

    print(f"NEW:      {added_op} operating, {added_sg} segment")
    print(f"EXPIRED:  {expired_added} of the new entries are already expired")
    fields = ", ".join(f"{f}={n}" for f, n in sorted(per_field.items())) or "none"
    print(f"CHANGED:  {len(changed)} MICs ({fields})")
    dates = ", ".join(f"{f}={book.get(f, 0)}" for f in BOOKKEEPING)
    print(f"          not counted in CHANGED: {dates}; "
          f"{len(book_only)} MICs changed only these dates"
          + (f" ({', '.join(book_only)})" if book_only else ""))
    print(f"REMOVED:  {len(removed)} ({removed_op} operating, {removed_sg} segment)")

    if changes:
        print()
        print("Changed MICs:")
        for mic in (changed + book_only)[:LISTED]:
            parts = "; ".join(f"{f} {o!r} -> {n!r}" for f, (o, n) in changes[mic].items())
            print(f"  {mic}: {parts}")
        if len(changes) > LISTED:
            print(f"  ... and {len(changes) - LISTED} more")

    if removed:
        print()
        print("Removed MICs (need human confirmation):", file=sys.stderr)
        for m in removed[:20]:
            print(f"  {m}", file=sys.stderr)
        if len(removed) > 20:
            print(f"  ... and {len(removed) - 20} more", file=sys.stderr)
        print(file=sys.stderr)
        print("FAIL: REMOVED > 0. Confirm intentional before merging.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
