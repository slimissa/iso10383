#!/usr/bin/env bash
#
# Deterministic release pipeline.
#
#   scripts/release.sh <version>            cut a release
#   scripts/release.sh <version> --dry-run  print every step without
#                                            changing files or pushing.
#                                            Read-only checks (git fetch,
#                                            git ls-remote, gh availability,
#                                            branch and tree checks) still run.
#
# Refuses on:
#   python3 not the repository's .venv, or a requirements-dev.txt module
#     missing (tools/check_interpreter.py; checked first, dry run too)
#   dirty tree / wrong branch / CHANGELOG section missing
#   a CHANGELOG [$VERSION] heading date that is not today in UTC
#     (a dry run warns instead)
#   HEAD different from a freshly fetched origin/main
#   VERSION already equal to the target
#   version sites not in agreement AFTER regeneration
#   failing test gate, reported as FAIL (the check found a defect) or
#     TOOL ERROR (the check could not run)
#   red CI on the pushed commit
#   the gh CLI missing (CI could not be polled, so nothing is tagged)
#   an already-existing tag (local or on origin)
#
# Order of operations is deliberate. The version-consistency check
# runs AFTER regeneration, because regeneration is what updates the
# Parquet footer. The check before regeneration would always fail.
#
# Conforms to docs/RELEASE_PATTERN.md (eight invariants).
#
# Step 4 shape: multi-generator. Five generators (export_csv,
# export_sql, export_parquet, gen_succession, sync_wrappers) regenerate
# eighteen artifacts: nine distribution exports, the succession companion
# iso10383-succession.json (its meta carries the version and
# iso10383.json's SHA-256), and four wrapper copies of each of
# iso10383.json and the companion. check_version_consistency.py then compares all
# nine version sites. Each generator is re-run with --check in the
# gate; that catches a generator that is not deterministic, not
# drift against HEAD (the files were just regenerated). See
# RELEASE_PATTERN.md, "Two shapes of step 4".
#
# Divergences:
#   - poll scope: push runs of validate.yml only. `gh run list
#     --workflow validate.yml --event push`, then ci_runs_jq keeps the
#     runs whose headSha, event and workflowName match, so a scheduled
#     workflow running on the release commit cannot decide the tag.
#     validate.yml is the only per-push workflow
#     (tests/test_check_siblings_workflow.py); when a second is added,
#     port ISO 4217's check_workflows_covered.
#   - tag-move procedure: ADR 0005 § Scope. Recovery-only.
#
# Operator hygiene: a generator command must be on its own line.
# A command joined to a message with a shell `&&` swallows the
# command's failure under set -e: the whole list exits non-zero
# from the left side, but set -e only fires on the final command
# of a list. Every generator is either run standalone or wrapped
# in gate(), which captures the code and re-exits.

set -euo pipefail

cd "$(dirname "$0")/.."

VERSION="${1:-}"
DRY_RUN="${2:-}"

if [[ -z "$VERSION" ]]; then
    echo "usage: scripts/release.sh <version> [--dry-run]" >&2
    exit 2
fi

if ! [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "FAIL: not semver: $VERSION" >&2
    exit 2
fi

check_no_orphan_variables() {
    # A variable expanded in a heredoc but never assigned fails at
    # expansion time under set -u. By then the release has started.
    # This runs before step 0 and warns on the class.
    #
    # Adapted from ISO 3166 v1.6.3.
    local orphans
    orphans="$(grep -nE '\$\{[A-Z_]+\}|\$[A-Z_]{3,}' scripts/release.sh \
        | grep -vE '^[0-9]+:\s*#' \
        | grep -oE '\$\{?[A-Z_]+' \
        | sort -u \
        | while read -r v; do
            v="${v#\$}"
            v="${v#\{}"
            if ! grep -qE "(^|\s)${v}=" scripts/release.sh; then
                echo "$v"
            fi
        done || true)"

    if [ -n "$orphans" ]; then
        echo "  WARN orphan variables (expanded nowhere assigned):"
        echo "$orphans" | sed 's/^/    /'
    fi
}

step() { echo; echo "=== $* ==="; }
run()  {
    if [[ "$DRY_RUN" == "--dry-run" ]]; then
        echo "[dry-run] $*"
    else
        "$@"
    fi
}

# gate: run a gate command, record "<exit code>|<command>" for the
# verification doc, and stop the release if it failed. The doc is written
# from this log, so a gate added here cannot be missing from the doc.
#
# A gate that fails is reported one of two ways; both stop the release:
#   FAIL: gate failed (exit N): <command>   the check ran and found a defect
#   TOOL ERROR: <tool>: <reason>            the check could not run: its output
#       shows ModuleNotFoundError, ImportError or a Python traceback, or it
#       exited with a code its docstring documents as "could not run"
#       (gate_could_not_run_codes).
GATE_LOG=()
gate() {
    local rc=0 out reason
    if [[ "$DRY_RUN" == "--dry-run" ]]; then
        echo "[dry-run] $*"
        GATE_LOG+=("0|$*")
        return 0
    fi
    out="$(mktemp)"
    "$@" 2>&1 | tee "$out" || rc=$?
    GATE_LOG+=("$rc|$*")
    if [[ "$rc" -ne 0 ]]; then
        reason="$(gate_tool_error "$rc" "$out" "$@")"
        rm -f "$out"
        if [[ -n "$reason" ]]; then
            echo "TOOL ERROR: $(gate_tool "$@"): $reason" >&2
        else
            echo "FAIL: gate failed (exit $rc): $*" >&2
        fi
        exit "$rc"
    fi
    rm -f "$out"
}

# gate_tool CMD...: the tool a gate command runs (a tools/ path, or pytest).
gate_tool() {
    local a prev=""
    for a in "$@"; do
        if [[ "$prev" == "-m" ]]; then echo "$a"; return; fi
        case "$a" in *.py|*.sh) echo "$a"; return ;; esac
        prev="$a"
    done
    echo "$1"
}

# gate_could_not_run_codes TOOL: exit codes the tool documents as "could not
# run" (usage error, input missing, fatal), from each tool's docstring. Tools
# with no such code are recognised by their traceback alone.
#   check_*_current.py exit 1 on an unreachable sibling by design (ADR 0013),
#   and gen_registry_release.py's code 2 also covers "versions disagree",
#   so neither has an entry here.
gate_could_not_run_codes() {
    case "$1" in
        tools/validate.py)                 echo "2" ;;
        tools/check_registry_freshness.py) echo "2" ;;
        tools/check_snapshot_freshness.py) echo "2" ;;
        tools/check_mojibake.py)           echo "2" ;;
        tools/check_release_claims.py)     echo "2" ;;
        tools/check_changelog_vendors.py)  echo "2" ;;
        tools/check_lei.py)                echo "2" ;;
        tools/gen_succession.py)           echo "2" ;;
        tools/iso10383_cli.py)             echo "2 3" ;;
        tools/check_cross_language.sh)     echo "2" ;;
        pytest)                            echo "2 3 4 5" ;;
        *)                                 echo "" ;;
    esac
}

# gate_tool_error RC OUTFILE CMD...: why a failed gate could not run, or
# nothing when it ran and failed.
gate_tool_error() {
    local rc="$1" outfile="$2" line code
    shift 2
    line="$(grep -m1 -E 'ModuleNotFoundError|ImportError' "$outfile" || true)"
    if [[ -n "$line" ]]; then echo "$line"; return; fi
    if grep -q 'Traceback (most recent call last)' "$outfile"; then
        echo "Python traceback: $(grep -v '^[[:space:]]*$' "$outfile" | tail -n 1)"
        return
    fi
    for code in $(gate_could_not_run_codes "$(gate_tool "$@")"); do
        if [[ "$rc" == "$code" ]]; then
            echo "exit $rc, which the tool documents as \"could not run\""
            return
        fi
    done
}

# check_interpreter: python3 must be the repository's .venv with every module
# requirements-dev.txt lists (tools/check_interpreter.py). Runs first, before
# anything is fetched or written; a dry run stops here too.
check_interpreter() {
    local out rc=0
    out="$(python3 tools/check_interpreter.py 2>&1)" || rc=$?
    echo "$out" | sed 's/^/  /'
    if [[ "$rc" -ne 0 ]]; then
        echo "FAIL: interpreter preflight (exit $rc): $(command -v python3 || echo 'python3 not found'); nothing was changed" >&2
        exit 1
    fi
}

# ci_runs_jq SHA: the jq filter the CI poll applies to `gh run list`. It keeps
# push runs of the validate workflow on SHA and prints id|status|conclusion|name.
# The gh flags already ask for those runs; the filter checks again, so a
# change to either one alone cannot let another workflow decide the tag.
ci_runs_jq() {
    local sha="$1"
    echo ".[] | select(.headSha == \"$sha\" and .event == \"push\" and .workflowName == \"validate\") | \"\(.databaseId)|\(.status)|\(.conclusion // \"pending\")|\(.workflowName)\""
}

# check_heading_date: the CHANGELOG "## [$VERSION] - YYYY-MM-DD" heading must
# carry RELEASE_DATE (today in UTC). A real run stops on a mismatch, a missing
# or non-date heading, or a check that cannot run; a dry run warns and goes on.
check_heading_date() {
    local out rc=0
    out="$(python3 tools/check_version_consistency.py \
        --released-heading "$VERSION" --release-date "$RELEASE_DATE" 2>&1)" || rc=$?
    if [[ "$rc" -eq 0 ]]; then
        echo "  $out"
    elif [[ "$DRY_RUN" == "--dry-run" ]]; then
        echo "  WARN (a real run stops here): $out"
    else
        echo "$out" >&2
        echo "FAIL: the [$VERSION] heading date must be today in UTC ($RELEASE_DATE)" >&2
        exit 1
    fi
}

# write_doc_hash DOC: write DOC.sha256 in sha256sum format, "<hex>  <DOC>",
# with DOC relative to the repository root, so `sha256sum -c DOC.sha256` run
# from the root verifies it. Python, so it runs where sha256sum does not.
write_doc_hash() {
    python3 - "$1" <<'PY'
import hashlib
import sys
doc = sys.argv[1]
digest = hashlib.sha256(open(doc, "rb").read()).hexdigest()
with open(doc + ".sha256", "w", encoding="utf-8", newline="\n") as f:
    f.write(f"{digest}  {doc}\n")
PY
}

# --- Preconditions ---------------------------------------------------------

step "Preconditions"

check_interpreter
check_no_orphan_variables

git fetch origin main \
    || { echo "FAIL: git fetch origin main failed" >&2; exit 1; }
echo "  fetched origin/main"

BRANCH="$(git rev-parse --abbrev-ref HEAD)"
[[ "$BRANCH" == "main" ]] || { echo "FAIL: not on main ($BRANCH)" >&2; exit 1; }
echo "  on branch: $BRANCH"

LOCAL_SHA="$(git rev-parse HEAD)"
REMOTE_SHA="$(git rev-parse origin/main)"
[[ "$LOCAL_SHA" == "$REMOTE_SHA" ]] || {
    echo "FAIL: HEAD ($LOCAL_SHA) != origin/main ($REMOTE_SHA)" >&2
    exit 1
}
echo "  HEAD matches origin/main"

if [[ -n "$(git status --porcelain)" ]]; then
    echo "FAIL: working tree is not clean" >&2
    git status --short >&2
    exit 1
fi
echo "  tree clean"

if git rev-parse "v$VERSION" >/dev/null 2>&1; then
    echo "FAIL: tag v$VERSION already exists locally" >&2
    exit 1
fi
# Capture the output instead of piping into grep -q: under pipefail,
# grep -q can exit early and fail the pipeline even when the tag exists.
REMOTE_TAG="$(git ls-remote --tags origin "refs/tags/v$VERSION")" \
    || { echo "FAIL: git ls-remote against origin failed" >&2; exit 1; }
if [[ -n "$REMOTE_TAG" ]]; then
    echo "FAIL: tag v$VERSION already exists on origin" >&2
    exit 1
fi
echo "  tag v$VERSION is free (local and origin)"

grep -q "## \[$VERSION\]" CHANGELOG.md \
    || { echo "FAIL: CHANGELOG.md has no [${VERSION}] section" >&2; exit 1; }
echo "  CHANGELOG.md has [$VERSION]"

# The heading date is the release day: today in UTC, the clock the tag and
# the verification doc use. v1.1.7's heading said 2026-11-12 and it was
# tagged 2026-11-13. A dry run may be run days ahead, so it warns.
RELEASE_DATE="$(date -u +%F)"
check_heading_date

command -v gh >/dev/null 2>&1 || {
    echo "FAIL: gh CLI is required to poll CI before tagging" >&2
    exit 1
}
echo "  gh CLI present"

# --- Version sites ---------------------------------------------------------

step "Version sites"

CURRENT="$(cat VERSION)"
echo "  current VERSION: $CURRENT"
echo "  new VERSION:     $VERSION"

if [[ "$CURRENT" == "$VERSION" ]]; then
    echo "FAIL: VERSION is already $VERSION" >&2
    exit 1
fi

if [[ "$DRY_RUN" != "--dry-run" ]]; then
    echo "$VERSION" > VERSION

    python3 - <<PY
import json, re
from pathlib import Path
v = "$VERSION"

# iso10383.json -> meta.version
p = Path("iso10383.json")
d = json.loads(p.read_text(encoding="utf-8"))
d["meta"]["version"] = v
p.write_text(json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False) + "\\n",
             encoding="utf-8")

# wrappers/python/pyproject.toml
p = Path("wrappers/python/pyproject.toml")
p.write_text(re.sub(r'^version\s*=\s*"[^"]+"', f'version = "{v}"',
                    p.read_text(encoding="utf-8"), count=1, flags=re.M),
             encoding="utf-8")

# wrappers/python/src/iso10383/__init__.py -> __version__
p = Path("wrappers/python/src/iso10383/__init__.py")
p.write_text(re.sub(r'^__version__\s*=\s*"[^"]+"', f'__version__ = "{v}"',
                    p.read_text(encoding="utf-8"), count=1, flags=re.M),
             encoding="utf-8")

# wrappers/javascript/package.json
p = Path("wrappers/javascript/package.json")
d = json.loads(p.read_text(encoding="utf-8"))
d["version"] = v
p.write_text(json.dumps(d, indent=2) + "\\n", encoding="utf-8")

# wrappers/rust/Cargo.toml
p = Path("wrappers/rust/Cargo.toml")
p.write_text(re.sub(r'^version\s*=\s*"[^"]+"', f'version = "{v}"',
                    p.read_text(encoding="utf-8"), count=1, flags=re.M),
             encoding="utf-8")

# wrappers/rust/Cargo.lock -> the crate's own entry (ADR 0016: the lock is
# committed and every build is --locked, so it must follow Cargo.toml)
p = Path("wrappers/rust/Cargo.lock")
text, n = re.subn(r'^(name = "iso10383-registry"\nversion = )"[^"]+"', rf'\g<1>"{v}"',
                  p.read_text(encoding="utf-8"), count=1, flags=re.M)
if n != 1:
    raise SystemExit("FAIL: no iso10383-registry entry in wrappers/rust/Cargo.lock")
p.write_text(text, encoding="utf-8")

# README.md -> registry badge
p = Path("README.md")
p.write_text(re.sub(r'badge/registry-[0-9]+\.[0-9]+\.[0-9]+-',
                    f'badge/registry-{v}-',
                    p.read_text(encoding="utf-8")),
             encoding="utf-8")
PY
fi

# --- Regenerate -----------------------------------------------------------

step "Regenerate exports"
run python3 tools/export_csv.py
run python3 tools/export_sql.py
run python3 tools/export_parquet.py
# The succession companion carries meta.version and iso10383.json's
# SHA-256, so it changes with every bump: regenerate it after the version
# sites, before sync_wrappers copies it into the wrappers and before the
# manifest that hashes it (ADR 0018).
run python3 tools/gen_succession.py
run python3 tools/sync_wrappers.py
run python3 tools/gen_registry_release.py --version "$VERSION"
# The README example outputs that print a byte count of iso10383.parquet
# change with the version string in its footer (1.1.10 -> 1.2.0 is one
# byte shorter): regenerate them last, from the files just written and
# the new manifest (registry_release.json does not hash README.md), before
# the test gate compares them. The v1.2.0 release run of 2026-12-24
# stopped there. README.md is in RELEASE_PATHS.
run python3 tools/check_readme_examples.py --write

# --- Gate -----------------------------------------------------------------


step "Version consistency (after regeneration)"
gate python3 tools/check_version_consistency.py

step "Validation gate"
gate python3 tools/validate.py
gate python3 tools/check_registry_freshness.py
gate python3 tools/check_snapshot_freshness.py
gate python3 tools/check_mojibake.py
gate python3 tools/check_release_claims.py "$VERSION"
gate python3 tools/check_iso3166_current.py --strict --fail-on-version-drift
gate python3 tools/check_exchange_calendar_current.py --strict --fail-on-version-drift
gate python3 tools/iso10383_cli.py check
gate python3 tools/export_csv.py --check
gate python3 tools/export_sql.py --check
gate python3 tools/export_parquet.py --check
gate python3 tools/sync_wrappers.py --check
gate python3 -m pytest tests/ -q
gate bash tools/check_cross_language.sh --strict
gate python3 tools/gen_iso3166_snapshot.py --check
gate python3 tools/gen_exchange_calendar_snapshot.py --check
gate python3 tools/gen_registry_release.py --check --version "$VERSION"
gate python3 tools/check_changelog_vendors.py --version "$VERSION"
gate python3 tools/check_lei.py
gate python3 tools/gen_succession.py --check

# --- Commit, push ---------------------------------------------------------

step "Commit and push"

# Every path the steps above write, staged by name. The tree was clean
# at the preconditions, so after staging nothing may be left unstaged
# or untracked: a path written but not listed here is a bug in this
# list, and a stray file stops the release instead of shipping in it.
#   Version sites (check_version_consistency.py). CHANGELOG.md is
#   written by hand beforehand; listed because it is a site. The
#   Parquet footer is a site and an export.
#   Exports: export_csv.py (4), export_sql.py (4), export_parquet.py (1).
#   Bundles: sync_wrappers.py TARGETS (4) and SUCCESSION_TARGETS (4).
#   Companion: gen_succession.py (1), iso10383-succession.json.
#   Manifest: gen_registry_release.py.
RELEASE_PATHS=(
    VERSION
    CHANGELOG.md
    iso10383.json
    wrappers/python/pyproject.toml
    wrappers/python/src/iso10383/__init__.py
    wrappers/javascript/package.json
    wrappers/rust/Cargo.toml
    wrappers/rust/Cargo.lock
    README.md
    iso10383.csv
    iso10383.excel.csv
    iso10383.european.csv
    iso10383.tsv
    iso10383.sql
    iso10383.postgresql.sql
    iso10383.mysql.sql
    iso10383.sqlite.sql
    iso10383.parquet
    iso10383-succession.json
    wrappers/python/src/iso10383/data/iso10383.json
    wrappers/javascript/src/data/iso10383.json
    wrappers/rust/data/iso10383.json
    wrappers/go/data/iso10383.json
    wrappers/python/src/iso10383/data/iso10383-succession.json
    wrappers/javascript/src/data/iso10383-succession.json
    wrappers/rust/data/iso10383-succession.json
    wrappers/go/data/iso10383-succession.json
    registry_release.json
)

if [[ "$DRY_RUN" == "--dry-run" ]]; then
    echo "[dry-run] would stage ${#RELEASE_PATHS[@]} paths:"
    printf '[dry-run]   %s\n' "${RELEASE_PATHS[@]}"
else
    git add -- "${RELEASE_PATHS[@]}"
    git diff --cached --stat
    # Fully staged entries read "X  path" (worktree column blank).
    # Anything else (unstaged change, untracked file) is left over.
    LEFTOVER="$(git status --porcelain | grep -vE '^[MADRCT] ' || true)"
    if [[ -n "$LEFTOVER" ]]; then
        echo "FAIL: paths left unstaged or untracked after staging:" >&2
        echo "$LEFTOVER" >&2
        exit 1
    fi
fi
run git commit -m "Release v$VERSION"
run git push origin main

# --- Poll CI --------------------------------------------------------------
# Polls the push runs of validate.yml, the only per-push workflow, for the
# release SHA. Scheduled workflows (refresh, check-sources, check-siblings,
# check-refresh, scheduled-audits) can start on the same commit; selecting by headSha alone
# let any of them decide the tag. When a second per-push workflow is added,
# port check_workflows_covered first: this poll sees only the runs that
# exist when it polls, and cannot tell that an expected workflow has not
# started yet.
#
# Ported from ISO 3166 v1.6.3, which adopted it from ISO 4217 at
# commit 1f38fb4 (function poll_ci).

CI_POLL_INTERVAL=15
CI_POLL_MAX=40

if [[ "$DRY_RUN" != "--dry-run" ]]; then
    step "Waiting for CI"

    SHA="$(git rev-parse HEAD)"
    elapsed=0
    CI_GREEN=false

    while [ "$elapsed" -lt $((CI_POLL_INTERVAL * CI_POLL_MAX)) ]; do
        sleep "$CI_POLL_INTERVAL"
        elapsed=$((elapsed + CI_POLL_INTERVAL))

        RUNS=$(gh run list --workflow validate.yml --event push --limit 30 \
            --json databaseId,headSha,status,conclusion,workflowName,event \
            --jq "$(ci_runs_jq "$SHA")" \
            2>/dev/null || echo "")

        if [ -z "$RUNS" ]; then
            echo "  no runs yet (${elapsed}s)"
            continue
        fi

        ALL_COMPLETE=true
        FAILED=false
        while IFS='|' read -r id status conclusion name; do
            if [ "$status" != "completed" ]; then
                ALL_COMPLETE=false
                break
            fi
            if [ "$conclusion" != "success" ]; then
                FAILED=true
                echo "  workflow '$name' (run $id) concluded '$conclusion'" >&2
            fi
        done <<< "$RUNS"

        if [ "$FAILED" = "true" ]; then
            echo "FAIL: CI failed on $SHA" >&2
            exit 1
        fi

        if [ "$ALL_COMPLETE" = "true" ]; then
            echo "  CI passed after ${elapsed}s"
            CI_GREEN=true
            break
        fi

        echo "  waiting... (${elapsed}s)"
    done

    if [ "$CI_GREEN" != "true" ]; then
        echo "FAIL: CI did not complete within " \
             "$((CI_POLL_INTERVAL * CI_POLL_MAX))s" >&2
        exit 1
    fi
fi

# --- Tag ------------------------------------------------------------------

step "Tag v$VERSION"
TAG_MSG="$(python3 - <<PY
import re
text = open("CHANGELOG.md", encoding="utf-8").read()
m = re.search(r"## \[$VERSION\][^\n]*\n(.*?)(?=\n## |\Z)", text, re.S)
print(m.group(1).strip() if m else "")
PY
)"
[[ -n "$TAG_MSG" ]] || {
    echo "FAIL: CHANGELOG.md [$VERSION] section has no body" >&2
    exit 1
}
TAG_MSG_FILE="$(mktemp)"
printf 'Release v%s\n\n%s\n' "$VERSION" "$TAG_MSG" > "$TAG_MSG_FILE"
# Read the file back and verify it before anything is tagged.
[[ -s "$TAG_MSG_FILE" ]] || { echo "FAIL: empty tag message" >&2; exit 1; }
[[ "$(head -n 1 "$TAG_MSG_FILE")" == "Release v$VERSION" ]] || {
    echo "FAIL: tag message header is wrong" >&2
    exit 1
}
if grep -qE '\[(TODO|TBD|PASTE|N|M|K|J)\]' "$TAG_MSG_FILE"; then
    echo "FAIL: tag message contains a placeholder" >&2
    exit 1
fi
# The body after "Release vX.Y.Z" and the blank line must be the
# CHANGELOG section byte for byte (the section as written, without
# surrounding blank lines, then one newline). The section is read again
# here, independently of the code above, so a cut or a rewrite fails.
if ! python3 - "$VERSION" "$TAG_MSG_FILE" <<'PY'
import re
import sys

version, msg_path = sys.argv[1], sys.argv[2]
with open("CHANGELOG.md", encoding="utf-8", newline="") as f:
    text = f.read()
m = re.search(r"## \[" + re.escape(version) + r"\][^\n]*\n(.*?)(?=\n## |\Z)", text, re.S)
section = (m.group(1).strip() if m else "").encode("utf-8")
with open(msg_path, "rb") as f:
    msg = f.read()
header = ("Release v%s\n\n" % version).encode("utf-8")
body = msg[len(header):] if msg.startswith(header) else b""
if body != section + b"\n":
    sys.exit("FAIL: the tag message body is not the CHANGELOG.md [%s] section "
             "byte for byte (body %d bytes, section %d bytes)"
             % (version, len(body), len(section) + 1))
PY
then
    rm -f "$TAG_MSG_FILE"
    exit 1
fi
if [[ "$DRY_RUN" == "--dry-run" ]]; then
    echo "[dry-run] tag message ($(wc -c < "$TAG_MSG_FILE") bytes), in full:"
    sed 's/^/    | /' "$TAG_MSG_FILE"
fi
run git tag -a "v$VERSION" -F "$TAG_MSG_FILE" --cleanup=verbatim

# Verify that git recorded the message we intended. Should always
# pass with --cleanup=verbatim; catches a future flag change.
if [[ "$DRY_RUN" != "--dry-run" ]]; then
    RECORDED="$(git for-each-ref --format='%(contents)' "refs/tags/v$VERSION")"
    WANTED="$(cat "$TAG_MSG_FILE")"
    if [[ "$RECORDED" != "$WANTED" ]]; then
        git tag -d "v$VERSION" >/dev/null
        rm -f "$TAG_MSG_FILE"
        echo "FAIL: git recorded a different tag message than the file; local tag v$VERSION deleted, nothing pushed" >&2
        exit 1
    fi
fi
rm -f "$TAG_MSG_FILE"
run git push origin "v$VERSION"

# --- Verification doc -----------------------------------------------------

step "Write verification doc"
# The doc and its sha256sum-format hash are committed together, staged by
# name. A wrong verification doc is never edited: a
# docs/vX.Y.Z-verification-errata.md is added instead (README, CONTRIBUTING).
DOC="docs/v${VERSION}-verification.md"
DOC_PATHS=("$DOC" "$DOC.sha256")
if [[ "$DRY_RUN" == "--dry-run" ]]; then
    echo "[dry-run] would write $DOC and $DOC.sha256, and stage ${#DOC_PATHS[@]} paths:"
    printf '[dry-run]   %s\n' "${DOC_PATHS[@]}"
    echo "[dry-run] git commit -m docs: v$VERSION verification"
    echo "[dry-run] git push origin main"
else
    {
        echo "# v$VERSION verification"
        echo
        echo "Released: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
        echo "Commit:     $(git rev-parse "v$VERSION^{commit}")"
        echo "Tag object: $(git rev-parse "v$VERSION")"
        echo
        echo "## Gates"
        echo
        echo "Exit codes, in the order the gates ran. A gate that failed would have stopped the release before this file was written."
        echo
        for g in "${GATE_LOG[@]}"; do
            echo "- \`${g#*|}\` — exit ${g%%|*}"
        done
        echo
        echo "Exit codes only. \`tools/check_cross_language.sh\` runs with --strict, so exit 0 means no suite was skipped."
    } > "$DOC"
    write_doc_hash "$DOC"
    git add -- "${DOC_PATHS[@]}"
    git diff --cached --stat
    git commit -m "docs: v$VERSION verification"
    git push origin main
fi

# --- GitHub release page --------------------------------------------------

step "GitHub release page"
# The page is a convenience, not the artifact: the tag is the release
# (ADR 0005). Its text is the annotated tag message (--notes-from-tag), so
# it cannot differ from the CHANGELOG section, and the verification doc and
# its hash are attached. The tag is already public by now, so a failure
# here does not undo the release: it prints the exact command to run by
# hand and the script carries on to "Released". (v1.2.0's page was created
# by hand with this command, without the attachments.)
GH_RELEASE=(gh release create "v$VERSION" --verify-tag --notes-from-tag
            --title "v$VERSION" --latest "$DOC" "$DOC.sha256")
if [[ "$DRY_RUN" == "--dry-run" ]]; then
    echo "[dry-run] ${GH_RELEASE[*]}"
elif ! "${GH_RELEASE[@]}"; then
    echo "WARN: the GitHub release page was not created; run: ${GH_RELEASE[*]}" >&2
fi

# --- Done -----------------------------------------------------------------

echo
if [[ "$DRY_RUN" == "--dry-run" ]]; then
    echo "Dry run complete: nothing released."
else
    echo "Released v$VERSION."
fi
