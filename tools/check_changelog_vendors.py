#!/usr/bin/env python3
"""Release gate: a re-vendor is named in the release's CHANGELOG section.

  python3 tools/check_changelog_vendors.py --version X.Y.Z

For each tools/*_snapshot.meta.json at HEAD, compare its source_version
with the same file at the previous release tag (the highest vX.Y.Z tag
below X.Y.Z). If it changed, the CHANGELOG.md section [X.Y.Z] must name
both the old and the new version string. v1.1.8's section omitted the
ISO 3166 re-vendor 1.12.5 -> 1.12.7, and v1.1.10's omitted ISO 3166
1.12.13 -> 1.15.2 and Exchange Calendar 2.34.0 -> 2.43.3.

A snapshot with no meta file at the previous tag is new: its section
must name the new version. With no release tag below X.Y.Z (the first
release) there is nothing to compare, and the check passes with a note.

A version string matches only as a whole version: 1.12.13 does not match
inside 1.12.135 or 11.12.13.

Exit codes:
  0  every changed source_version is named (or nothing changed)
  1  a re-vendor is not named; the sibling and both versions are printed
  2  could not run: not a git repository, no [X.Y.Z] section, a meta
     file that is not valid JSON, or a bad --version
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"(\d+)\.(\d+)\.(\d+)")


class CannotRun(Exception):
    pass


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise CannotRun(f"git {' '.join(args)}: {r.stderr.strip() or r.returncode}")
    return r.stdout


def previous_tag(version: tuple[int, int, int]) -> str | None:
    below = []
    for name in git("tag", "--list", "v*").split():
        m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", name)
        if m and tuple(map(int, m.groups())) < version:
            below.append((tuple(map(int, m.groups())), name))
    return max(below)[1] if below else None


def meta_paths(ref: str) -> list[str]:
    out = git("ls-tree", "--name-only", ref, "tools/")
    return sorted(p for p in out.split("\n") if p.endswith("_snapshot.meta.json"))


def source_version(ref: str, path: str) -> str | None:
    r = subprocess.run(["git", "-C", str(ROOT), "show", f"{ref}:{path}"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)["source_version"]
    except (json.JSONDecodeError, KeyError) as exc:
        raise CannotRun(f"{ref}:{path}: no source_version ({exc})") from exc


def section(text: str, version: str) -> str | None:
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## |\Z)", text, re.S | re.M)
    return m.group(1) if m else None


def names(body: str, v: str) -> bool:
    return re.search(rf"(?<![0-9.]){re.escape(v)}(?![0-9]|\.[0-9])", body) is not None


def check(version: str) -> int:
    vt = SEMVER.fullmatch(version)
    if vt is None:
        raise CannotRun(f"--version {version!r} is not X.Y.Z")
    changelog = ROOT / "CHANGELOG.md"
    if not changelog.is_file():
        raise CannotRun("CHANGELOG.md not found")
    body = section(changelog.read_text(encoding="utf-8"), version)
    if body is None:
        raise CannotRun(f"CHANGELOG.md has no [{version}] section")
    git("rev-parse", "--verify", "HEAD")
    prev = previous_tag(tuple(map(int, vt.groups())))
    if prev is None:
        print(f"NOTE: no release tag below v{version}: the first release, nothing to compare")
        return 0
    misses = 0
    for path in meta_paths("HEAD"):
        sibling = Path(path).name.removesuffix("_snapshot.meta.json")
        new = source_version("HEAD", path)
        old = source_version(prev, path)
        if new == old:
            print(f"OK: {sibling}: source_version {new} unchanged since {prev}")
            continue
        wanted = [v for v in (old, new) if v is not None]
        missing = [v for v in wanted if not names(body, v)]
        change = f"{old} ({prev}) -> {new} (HEAD)" if old else f"new at HEAD, {new} (none at {prev})"
        if missing:
            misses += 1
            print(f"FAIL: {sibling}: source_version {change}, but CHANGELOG [{version}] "
                  f"does not name {' or '.join(missing)}", file=sys.stderr)
        else:
            print(f"OK: {sibling}: source_version {change}, named in [{version}]")
    return 1 if misses else 0


def main(argv: list[str] | tuple[str, ...] = ()) -> int:
    ap = argparse.ArgumentParser(prog="check_changelog_vendors.py",
                                 description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", required=True, metavar="X.Y.Z")
    args = ap.parse_args(list(argv))
    try:
        return check(args.version)
    except CannotRun as exc:
        print(f"error: cannot run: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
