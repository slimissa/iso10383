#!/usr/bin/env python3
"""Generate iso10383-succession.json, the MIC succession companion (ADR 0018).

The file is derived, never hand-edited. Its edges are the reviewed
edges of tools/succession_report.py (the module is imported; notes are
not parsed again here): an edge exists only where SWIFT's note states
it and REVIEWED holds a verdict on that sentence. iso10383.json is read
for its version, its snapshot date and its SHA-256, and is not changed.

Shape (iso10383-succession.schema.json):

  meta   version          iso10383.json meta.version (changes every release)
         source_snapshot  iso10383.json meta.source_snapshot
         registry_sha256  SHA-256 of iso10383.json's bytes (changes every release)
         edge_count       number of edges
         kinds            the edge kinds, sorted
         derived_by       this tool and its source
  edges  one record per (old, new, kind), sorted by (old, new, kind):
         old, new, kind, stated_by, note (SWIFT's, verbatim), source_snapshot

Where SWIFT states the same edge in both MICs' notes (XNYF -> ICUS),
the record keeps the old MIC's note: the one a reader looking up the
expired MIC sees.

Deterministic: no clock, sorted keys, ensure_ascii=False, indent 2,
trailing newline. Unreviewed or stale candidates are left out (they
are succession_report.py --check's business), so a refresh with a new
statement still regenerates the file.

  python3 tools/gen_succession.py            write iso10383-succession.json
  python3 tools/gen_succession.py --check    rebuild in memory, compare bytes

Exit codes:
  0  written, or --check and the committed file is identical
  1  --check: the committed file differs or is missing
  2  could not run: iso10383.json missing or not JSON
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import succession_report  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "iso10383.json"
OUT = ROOT / "iso10383-succession.json"
DERIVED_BY = "tools/gen_succession.py from tools/succession_report.py REVIEWED (ADR 0018)"
FIELDS = ("old", "new", "kind", "stated_by", "note", "source_snapshot")


def build(registry_bytes: bytes, reviewed: dict | None = None) -> dict:
    registry = json.loads(registry_bytes)
    meta = registry["meta"]
    report = succession_report.run(registry, reviewed)
    chosen: dict[tuple[str, str, str], dict] = {}
    for e in report["edge_list"]:
        key = (e["old"], e["new"], e["kind"])
        record = {"old": e["old"], "new": e["new"], "kind": e["kind"], "stated_by": e["stated_by"],
                  "note": e["note"], "source_snapshot": e["snapshot"]}
        held = chosen.get(key)
        if held is None or (record["stated_by"] == record["old"] and held["stated_by"] != held["old"]):
            chosen[key] = record
    edges = [chosen[k] for k in sorted(chosen)]
    return {
        "meta": {
            "version": meta["version"],
            "source_snapshot": meta["source_snapshot"],
            "registry_sha256": hashlib.sha256(registry_bytes).hexdigest(),
            "edge_count": len(edges),
            "kinds": sorted({e["kind"] for e in edges}),
            "derived_by": DERIVED_BY,
        },
        "edges": edges,
    }


def render(doc: dict) -> bytes:
    return (json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="compare the committed file with a fresh build")
    ap.add_argument("--registry", type=Path, default=REGISTRY)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    try:
        data = render(build(args.registry.read_bytes()))
    except (OSError, ValueError, KeyError) as e:
        print(f"gen_succession: cannot read {args.registry}: {e}", file=sys.stderr)
        return 2
    if args.check:
        if not args.out.is_file():
            print(f"FAIL: {args.out.name} is missing; run tools/gen_succession.py")
            return 1
        if args.out.read_bytes() != data:
            print(f"FAIL: {args.out.name} differs from a fresh build; run tools/gen_succession.py")
            return 1
        print(f"OK: {args.out.name} matches a fresh build")
        return 0
    args.out.write_bytes(data)
    print(f"wrote {args.out.name}: {json.loads(data)['meta']['edge_count']} edges")
    return 0


if __name__ == "__main__":
    sys.exit(main())
