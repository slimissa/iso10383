#!/usr/bin/env python3
"""Verify every version site agrees.

Sites:
  VERSION                              (text file)
  CHANGELOG.md                         (top released heading)
  iso10383.json                        (meta.version)
  iso10383.parquet                     (footer iso10383.version)
  wrappers/python/pyproject.toml       (version)
  wrappers/python/src/iso10383/__init__.py (__version__)
  wrappers/javascript/package.json     (version)
  wrappers/rust/Cargo.toml             (version)
  README.md                            (badge)

Every site must be present and readable at v1.x. A site that exists but
cannot be read (for example iso10383.parquet when pyarrow is not
installed) is a failure, never a skip.

The schema has its own version, independent of the registry version:
schema.json "version" must equal the README schema badge.

The Rust lock is not a site either: wrappers/rust/Cargo.lock is committed
(ADR 0016), and its entry for the crate itself must carry the version in
wrappers/rust/Cargo.toml, or every `cargo ... --locked` build fails.
release.sh rewrites both in the version-sites step.

Exit 0 if all agree, 1 otherwise.

Release-day mode (scripts/release.sh, preconditions):

  python3 tools/check_version_consistency.py \
      --released-heading X.Y.Z --release-date YYYY-MM-DD

checks only CHANGELOG.md: the "## [X.Y.Z] - YYYY-MM-DD" heading must
exist, its date must be a real ISO date (not "TBD" or a placeholder),
and it must equal --release-date, which release.sh passes as today in
UTC (date -u +%F). v1.1.7's heading said 2026-11-12 and it was tagged
2026-11-13; tools/gen_registry_release.py reads the release date from
this heading. Exit 0 on a match, 1 on a missing section, a date that is
not a date, or a different date, 2 on a bad --release-date or a missing
CHANGELOG.md. This mode reads no other site and needs no third-party
module.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_version_file() -> str:
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def read_changelog_top() -> str | None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    # The top released heading: skip [Unreleased].
    for m in re.finditer(r"^## \[([^\]]+)\]", text, re.MULTILINE):
        tag = m.group(1)
        if tag.lower() == "unreleased":
            continue
        return tag
    return None


def read_meta_version() -> str | None:
    p = ROOT / "iso10383.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8"))["meta"]["version"]


class SiteUnreadable(Exception):
    """A site that exists but cannot be read. A failure, never a skip."""


def read_parquet_version() -> str | None:
    p = ROOT / "iso10383.parquet"
    if not p.is_file():
        return None
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise SiteUnreadable(
            f"iso10383.parquet exists but pyarrow is not importable "
            f"({exc}); install pyarrow"
        ) from exc
    md = pq.ParquetFile(p).schema_arrow.metadata or {}
    v = md.get(b"iso10383.version")
    if not v:
        raise SiteUnreadable(
            "iso10383.parquet footer has no iso10383.version key")
    return v.decode()


def read_pyproject_version() -> str | None:
    p = ROOT / "wrappers" / "python" / "pyproject.toml"
    if not p.is_file():
        return None
    m = re.search(r'^version\s*=\s*"([^"]+)"', p.read_text(encoding="utf-8"),
                  re.MULTILINE)
    return m.group(1) if m else None


def read_package_json_version() -> str | None:
    p = ROOT / "wrappers" / "javascript" / "package.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8")).get("version")


def read_cargo_version() -> str | None:
    p = ROOT / "wrappers" / "rust" / "Cargo.toml"
    if not p.is_file():
        return None
    m = re.search(r'^version\s*=\s*"([^"]+)"', p.read_text(encoding="utf-8"),
                  re.MULTILINE)
    return m.group(1) if m else None


def read_cargo_lock_self_version() -> str | None:
    """The version of the iso10383-registry entry in wrappers/rust/Cargo.lock."""
    p = ROOT / "wrappers" / "rust" / "Cargo.lock"
    if not p.is_file():
        return None
    m = re.search(r'^name = "iso10383-registry"\nversion = "([^"]+)"',
                  p.read_text(encoding="utf-8"), re.MULTILINE)
    return m.group(1) if m else None


def read_readme_badge_version() -> str | None:
    p = ROOT / "README.md"
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8")
    m = re.search(r"badge/registry-([0-9]+\.[0-9]+\.[0-9]+)-", text)
    return m.group(1) if m else None


def read_python_dunder_version() -> str | None:
    p = ROOT / "wrappers" / "python" / "src" / "iso10383" / "__init__.py"
    if not p.is_file():
        return None
    m = re.search(r'^__version__\s*=\s*"([^"]+)"',
                  p.read_text(encoding="utf-8"), re.MULTILINE)
    if not m:
        raise SiteUnreadable(f"{p.name} has no __version__ assignment")
    return m.group(1)


def read_schema_version() -> str | None:
    p = ROOT / "schema.json"
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8")).get("version")


def read_readme_schema_badge() -> str | None:
    p = ROOT / "README.md"
    if not p.is_file():
        return None
    m = re.search(r"badge/schema-([0-9]+\.[0-9]+\.[0-9]+)-",
                  p.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def _major(version: str | None) -> int | None:
    try:
        return int((version or "").split(".")[0])
    except ValueError:
        return None


def _iso_date(text: str) -> datetime.date | None:
    """The date `text` names, if it is a real YYYY-MM-DD date; else None."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def check_released_heading(version: str, release_date: str) -> int:
    """Release-day mode: the [version] heading date equals release_date."""
    if _iso_date(release_date) is None:
        print(f"error: --release-date {release_date!r} is not a YYYY-MM-DD date",
              file=sys.stderr)
        return 2
    path = ROOT / "CHANGELOG.md"
    if not path.is_file():
        print(f"error: {path.name} not found", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\](.*)$", text, re.MULTILINE)
    if m is None:
        print(f"FAIL: CHANGELOG.md has no [{version}] section", file=sys.stderr)
        return 1
    heading = m.group(0).strip()
    dm = re.fullmatch(r" - (\S+)", m.group(1).rstrip())
    if dm is None or _iso_date(dm.group(1)) is None:
        print(f"FAIL: {heading!r} does not end in a real date; expected "
              f"'## [{version}] - YYYY-MM-DD'", file=sys.stderr)
        return 1
    if dm.group(1) != release_date:
        print(f"FAIL: {heading!r} is dated {dm.group(1)}, but the release "
              f"date (UTC) is {release_date}", file=sys.stderr)
        return 1
    print(f"OK: [{version}] - {release_date} is the release date (UTC)")
    return 0


def main(argv: list[str] | tuple[str, ...] = ()) -> int:
    ap = argparse.ArgumentParser(
        prog="check_version_consistency.py",
        description="Verify every version site agrees. With --released-heading "
                    "and --release-date, check only the CHANGELOG heading date.")
    ap.add_argument("--released-heading", metavar="X.Y.Z",
                    help="version whose CHANGELOG heading is checked")
    ap.add_argument("--release-date", metavar="YYYY-MM-DD",
                    help="the release day in UTC (date -u +%%F)")
    args = ap.parse_args(list(argv))
    if (args.released_heading is None) != (args.release_date is None):
        ap.error("--released-heading and --release-date go together")
    if args.released_heading is not None:
        return check_released_heading(args.released_heading, args.release_date)

    readers = {
        "VERSION": read_version_file,
        "CHANGELOG.md": read_changelog_top,
        "iso10383.json meta.version": read_meta_version,
        "iso10383.parquet footer": read_parquet_version,
        "wrappers/python/pyproject.toml": read_pyproject_version,
        "wrappers/python/src/iso10383/__init__.py":
            read_python_dunder_version,
        "wrappers/javascript/package.json": read_package_json_version,
        "wrappers/rust/Cargo.toml": read_cargo_version,
        "README.md badge": read_readme_badge_version,
    }

    sites: dict[str, str | None] = {}
    unreadable: dict[str, str] = {}
    for name, reader in readers.items():
        try:
            sites[name] = reader()
        except SiteUnreadable as exc:
            sites[name] = None
            unreadable[name] = str(exc)

    present = {k: v for k, v in sites.items() if v is not None}
    missing = [k for k, v in sites.items()
               if v is None and k not in unreadable]

    print("Version sites:")
    for k in sites:
        marker = "  " if sites[k] is not None else (
            "!!" if k in unreadable else "??")
        print(f"  {marker} {k:<40} {sites[k]}")

    failed = False

    if unreadable:
        print(file=sys.stderr)
        for name, reason in unreadable.items():
            print(f"FAIL: {name}: {reason}", file=sys.stderr)
        failed = True

    if missing:
        major = _major(sites.get("VERSION"))
        print()
        if major is not None and major >= 1:
            print("FAIL: sites not present (every site is required at "
                  "v1.x):", file=sys.stderr)
            for k in missing:
                print(f"      {k}", file=sys.stderr)
            failed = True
        else:
            print("Sites not present (allowed while still pre-1.0):")
            for k in missing:
                print(f"      {k}")

    values = set(present.values())
    if len(values) > 1:
        print(file=sys.stderr)
        print(f"FAIL: version mismatch: {sorted(values)}", file=sys.stderr)
        failed = True

    lock_v = read_cargo_lock_self_version()
    crate_v = sites.get("wrappers/rust/Cargo.toml")
    print()
    print(f"Rust lock: wrappers/rust/Cargo.lock iso10383-registry {lock_v}, "
          f"Cargo.toml {crate_v}")
    if lock_v is None or lock_v != crate_v:
        print("FAIL: wrappers/rust/Cargo.lock must exist and its "
              "iso10383-registry entry must equal Cargo.toml's version",
              file=sys.stderr)
        failed = True

    schema_v = read_schema_version()
    badge_v = read_readme_schema_badge()
    print()
    print(f"Schema version: schema.json {schema_v}, README badge {badge_v}")
    if schema_v is None or badge_v is None or schema_v != badge_v:
        print("FAIL: schema.json version and the README schema badge "
              "must both exist and agree", file=sys.stderr)
        failed = True

    if failed:
        return 1

    print()
    print(f"OK: all sites agree on {present['VERSION']}")
    return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
