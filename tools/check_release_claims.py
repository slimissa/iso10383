#!/usr/bin/env python3
"""
tools/check_release_claims.py

Read tools/release_claims.json and verify every claim for a given
version against the current repository state.

Each claim is one of:

  {"file": "path"}                     — path must exist
  {"file": "path", "contains": "text"} — path must exist and include text
  {"file": "path", "absent": "text"}   — path must not include text

A claim about a file that does not exist FAILS, whatever its shape,
including an absent-only claim: a claim cannot be verified against a
file that is not there, and renaming a file must not silence every
absence claim on it. (An earlier version let a missing path pass an
absent-only claim; that was a bug, fixed before v1.1.1.)

`contains` and `absent` may be combined in one claim. Any other key is
an error: a misspelled key must not silently weaken a claim.

The manifest holds two kinds of section: one list of claims per
released version (checked only for the version named on the command
line), and a "doc-facts" list checked on every run. Doc-facts are
claims about the documentation that must stay true on every commit:
counts, tool names, version strings, structural markers.

Two modes, for two moments:

  At release (scripts/release.sh gate):
      python3 tools/check_release_claims.py X.Y.Z
  checks the list of the version being released, plus doc-facts.

  On push (validate.yml, refresh.yml):
      python3 tools/check_release_claims.py --pending
  reads VERSION and checks doc-facts, plus the list of every version key
  greater than VERSION (the pending releases), if any. It never checks a
  released version's list (VERSION or lower).

A released version's list is a release-time snapshot: it describes the
tree at that version's tag and is not checked on later trees, so a
change between releases to a fact it pins (a re-vendor, a count) does
not turn main red. That forced v1.1.10's release-day re-vendor onto a
[skip ci] push. The rule is docs/RELEASE_PATTERN.md, invariant 6:
"Some checks are gate-only by design: their inputs are version-scoped
in a way CI cannot reproduce. `check_release_claims.py` is the
reference case: the manifest has claims about a version that does not
exist until the release commit lands." Per-version lists are kept
(never deleted or edited) and stay checkable by hand at their tag.

Usage:
    python3 tools/check_release_claims.py 1.6.5
    python3 tools/check_release_claims.py 1.6.5 --list
    python3 tools/check_release_claims.py 1.6.5 --json
    python3 tools/check_release_claims.py --pending [--list | --json]

Exit codes:
    0  all claims verified
    1  at least one claim failed
    2  fatal (manifest missing, version not in manifest, malformed entry,
       VERSION missing or not X.Y.Z in --pending mode)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
MANIFEST = PROJECT_ROOT / "tools" / "release_claims.json"


class FatalError(SystemExit):
    def __init__(self, message: str, code: int = 2) -> None:
        print(f"error: {message}", file=sys.stderr)
        super().__init__(code)


def load_manifest() -> dict:
    if not MANIFEST.exists():
        raise FatalError(f"manifest not found: {MANIFEST}")
    try:
        return json.loads(MANIFEST.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FatalError(f"{MANIFEST}: invalid JSON: {exc}") from exc


ALLOWED_KEYS = {"file", "contains", "absent"}
DOC_FACTS_KEY = "doc-facts"


def describe_claim(claim: object) -> str:
    if not isinstance(claim, dict):
        return f"not an object: {claim!r}"
    parts = [str(claim.get("file", "<no file>"))]
    if "contains" in claim:
        parts.append(f"contains {claim['contains']!r}")
    if "absent" in claim:
        parts.append(f"absent {claim['absent']!r}")
    if len(parts) == 1:
        parts.append("exists")
    return ": ".join([parts[0], ", ".join(parts[1:])])


def check_claim(claim: dict) -> tuple[bool, str]:
    if "file" not in claim:
        return False, "claim has no 'file' key"
    unknown = sorted(set(claim) - ALLOWED_KEYS)
    if unknown:
        return False, (f"{claim['file']}: unknown claim key(s) {unknown}; "
                       f"allowed: contains, absent")
    path = PROJECT_ROOT / claim["file"]
    if not path.exists():
        # A claim cannot be verified against a missing file. An
        # absent-only claim on a missing file used to pass, which
        # meant renaming the file would silence every absence claim
        # on it. Missing is a failure for any claim shape.
        return False, f"missing file: {claim['file']}"
    text = path.read_text(encoding="utf-8")
    notes = []
    if "contains" in claim:
        needle = claim["contains"]
        if needle not in text:
            return False, f"{claim['file']} does not contain {needle!r}"
        notes.append(f"contains {needle!r}")
    if "absent" in claim:
        needle = claim["absent"]
        if needle in text:
            return False, (f"{claim['file']} contains {needle!r}, "
                           f"which must be absent")
        notes.append(f"does not contain {needle!r}")
    if not notes:
        return True, f"{claim['file']} exists"
    return True, f"{claim['file']} " + " and ".join(notes)


def _semver(text: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(x) for x in m.groups()) if m else None


def pending_versions(manifest: dict, current: str) -> list[str]:
    """Version keys greater than `current`, lowest first."""
    cur = _semver(current)
    if cur is None:
        raise FatalError(f"VERSION {current!r} is not X.Y.Z")
    keys = [(_semver(k), k) for k in manifest if _semver(k) is not None]
    return [k for v, k in sorted(keys) if v > cur]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="check_release_claims")
    p.add_argument("version", nargs="?",
                   help="release mode: the version being released")
    p.add_argument("--pending", action="store_true",
                   help="push mode: doc-facts plus every version key above VERSION")
    p.add_argument("--list", action="store_true",
                   help="Print claims without checking")
    p.add_argument("--json", action="store_true",
                   help="Machine-readable output")
    args = p.parse_args(argv)
    if args.pending == (args.version is not None):
        p.error("give a version (release) or --pending (push), not both")

    manifest = load_manifest()
    doc_facts = manifest.get(DOC_FACTS_KEY, [])
    if not isinstance(doc_facts, list):
        raise FatalError(f"{DOC_FACTS_KEY!r} is not a list")

    if args.pending:
        version_file = PROJECT_ROOT / "VERSION"
        if not version_file.is_file():
            raise FatalError(f"VERSION not found: {version_file}")
        current = version_file.read_text(encoding="utf-8").strip()
        versions = pending_versions(manifest, current)
        title = (f"pending (VERSION {current}; newer keys: "
                 f"{', '.join(versions) if versions else 'none, doc-facts only'})")
    else:
        versions = [args.version]
        title = f"v{args.version}"

    labelled = []
    for v in versions:
        claims = manifest.get(v)
        if claims is None:
            raise FatalError(
                f"no claims for version {v} in {MANIFEST.name}. "
                f"Every release must have a manifest entry."
            )
        if not isinstance(claims, list):
            raise FatalError(f"claims for {v} is not a list")
        labelled += [(v, c) for c in claims]
    labelled += [(DOC_FACTS_KEY, c) for c in doc_facts]

    if args.list:
        for section, claim in labelled:
            print(f"[{section}] {describe_claim(claim)}")
        return 0

    results = []
    for section, claim in labelled:
        prefix = "" if section == args.version else f"[{section}] "
        if not isinstance(claim, dict):
            results.append((False, f"{prefix}not an object: {claim!r}"))
            continue
        ok, detail = check_claim(claim)
        results.append((ok, prefix + detail))

    if args.json:
        print(json.dumps({
            "version": args.version if args.version else "pending",
            "checked": versions + [DOC_FACTS_KEY],
            "total": len(results),
            "passed": sum(1 for ok, _ in results if ok),
            "failed": sum(1 for ok, _ in results if not ok),
            "results": [{"ok": ok, "detail": d} for ok, d in results],
        }, indent=2))
    else:
        rule = "=" * 60
        print(rule)
        print(f"  release claims — {title}")
        print(rule)
        for ok, detail in results:
            marker = "OK  " if ok else "FAIL"
            print(f"  [{marker}] {detail}")
        print(rule)
        failed = [d for ok, d in results if not ok]
        if failed:
            print(f"  {len(failed)} claim(s) failed")
        else:
            print(f"  all {len(results)} claim(s) verified")

    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except FatalError as exc:
        sys.exit(exc.code)
