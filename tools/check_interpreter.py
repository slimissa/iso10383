#!/usr/bin/env python3
"""Release preflight: is `python3` the supported interpreter, and do the
release's modules import under it?

  python3 tools/check_interpreter.py

The supported environment is the one CONTRIBUTING.md ("Getting started")
sets up: `python3 -m venv .venv`, activated, then
`pip install -r requirements-dev.txt`. This tool checks, with the
standard library only, so that it runs under any interpreter:

  1. sys.prefix resolves to the repository's .venv;
  2. every distribution requirements-dev.txt lists is installed, and each
     of its top-level import names (from importlib.metadata) imports.

The module list is read from requirements-dev.txt, never hard-coded.
ISO 3166 lost two releases to the wrong python3 (another repository's
venv, without pyarrow). Here, without pyarrow, `export_parquet.py
--check` raises ModuleNotFoundError: the release would report a failed
check where the truth is a tool that could not run.

Exit codes:
  0  python3 is the repository's .venv and every module imports
  1  wrong interpreter, or a listed module is missing or fails to import
  2  could not run (requirements-dev.txt missing or unreadable)
"""
from __future__ import annotations

import importlib
import importlib.metadata as md
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENV = ".venv"
REQUIREMENTS = "requirements-dev.txt"


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_names(text: str) -> list[str]:
    """Distribution names in a requirements file; options (-c, -r) skipped."""
    names = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", line)
        if m:
            names.append(m.group(0))
    return names


def import_names(dist: str) -> list[str]:
    """Public top-level import names of an installed distribution."""
    by_dist: dict[str, set[str]] = {}
    for module, dists in md.packages_distributions().items():
        for d in dists:
            by_dist.setdefault(_norm(d), set()).add(module)
    names = sorted(n for n in by_dist.get(_norm(dist), ()) if not n.startswith("_"))
    return names or [dist.replace("-", "_").lower()]


def check(root: Path, prefix: str, executable: str, requirements: str) -> list[str]:
    """Failure messages; empty when the interpreter and its modules are right."""
    failures = []
    venv = (root / VENV).resolve()
    if Path(prefix).resolve() != venv:
        failures.append(
            f"python3 is {executable} (sys.prefix {prefix}), not the repository's "
            f"{VENV} ({venv}). Run: source {VENV}/bin/activate "
            f"(set up as in CONTRIBUTING.md, Getting started)")
    for dist in requirement_names(requirements):
        try:
            md.distribution(dist)
        except md.PackageNotFoundError:
            failures.append(f"{dist} ({REQUIREMENTS}) is not installed for {executable}")
            continue
        for name in import_names(dist):
            try:
                importlib.import_module(name)
            except Exception as exc:  # noqa: BLE001 - report every import failure
                failures.append(f"module {name} ({dist}, {REQUIREMENTS}) does not import "
                                f"under {executable}: {type(exc).__name__}: {exc}")
    return failures


def main(argv: list[str] | None = None) -> int:
    req = ROOT / REQUIREMENTS
    try:
        text = req.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read {req}: {exc}", file=sys.stderr)
        return 2
    print(f"interpreter: {sys.executable} (sys.prefix {sys.prefix}, "
          f"Python {sys.version.split()[0]})")
    failures = check(ROOT, sys.prefix, sys.executable, text)
    for f in failures:
        print(f"FAIL: {f}", file=sys.stderr)
    if failures:
        return 1
    names = ", ".join(n for d in requirement_names(text) for n in import_names(d))
    print(f"OK: {VENV} interpreter; {REQUIREMENTS} modules import: {names}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
