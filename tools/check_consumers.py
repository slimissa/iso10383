#!/usr/bin/env python3
"""Watch the registries that vendor iso10383.json (tools/consumers.json).

For each consumer, at its latest strict-SemVer release tag (never its
main branch: docs/decisions/0013-sibling-drift-against-tags.md), this
reads the consumer's copy, `snapshot_path`, and its vendoring metadata,
the same path with `.json` replaced by `.meta.json`, through a shallow
clone of the tag (the form tools/check_exchange_calendar_current.py
uses). It compares them with this repository's own release tags, which
the workflow fetches.

The classes are iso10383's own. They are unrelated to qlf-sentinel's
S0-S13, which are finding-lifecycle states
(src/qlf_sentinel/findings/lifecycle.py at 2e7e547).

  CURRENT                the vendored version is iso10383's latest
                         release.
  BEHIND_FIELDS_CHANGED  behind the latest iso10383 tag, and the values of
                         the consumer's `fields_read`, over all MICs in
                         iso10383.json, differ between the vendored tag and
                         the latest (a MIC added or removed, or a read field
                         changed).
  BEHIND_FIELDS_SAME     behind, and those values are identical: nothing
                         the consumer reads has changed.
  REVIEW_DUE             `review_by` is in the past (UTC today). Combines
                         with any other class.
  INTEGRITY_FAIL         `source_version` is not an iso10383 tag,
                         `source_commit` is not that tag's commit (annotated
                         tags peeled), or the snapshot's SHA-256 is not
                         `snapshot_sha256`.
  UNREADABLE             the consumer could not be read: unreachable, no
                         release tag, a missing file or key, invalid JSON.
                         Never reported as lag.

`source_version`, `source_commit`, `snapshot_sha256` and `review_by` are
read from the metadata's `meta` object, or from its top level when `meta`
lacks them.

Contract notes, informational only (they never change the exit code):
  - qlf-sentinel's CC-2 keys, exactly as src/qlf_sentinel/clients/
    collect.py:26 defines them at 2e7e547: source, source_version,
    vendored_at, review_by, refresh_cadence, in the `.meta.json`'s
    `meta` object. qlf-sentinel enforces the contract; this tool only
    reports.
  - vendored_from, an iso10383 convention (Session D), not CC-2: this
    repository's own tools/*_snapshot.meta.json carry it.

Exit codes: 0 every consumer is CURRENT or BEHIND_FIELDS_SAME, without
REVIEW_DUE; 1 a consumer is REVIEW_DUE, BEHIND_FIELDS_CHANGED or
INTEGRITY_FAIL; 2 a consumer is UNREADABLE (2 wins over 1).

  python3 tools/check_consumers.py [--json] [--today YYYY-MM-DD]
  python3 tools/check_consumers.py --escalate REPORT --consumer NAME \\
      --issue-open true|false --body-out FILE --decision-out FILE [--run-url URL]

--json prints the report as JSON on stdout and the text on stderr.
--escalate turns one consumer's entry of a --json report (or a missing
report) into the issue decision of tools/audit_escalate.py
(issue_action: upsert while failing, close once green) and its body.
consumer-watch.yml runs both.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_escalate  # noqa: E402
import sibling_tags  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CONSUMERS = ROOT / "tools" / "consumers.json"
URL_TEMPLATE = "https://github.com/{repo}.git"
LABEL = "consumer-watch"

CURRENT = "CURRENT"
BEHIND_FIELDS_CHANGED = "BEHIND_FIELDS_CHANGED"
BEHIND_FIELDS_SAME = "BEHIND_FIELDS_SAME"
REVIEW_DUE = "REVIEW_DUE"
INTEGRITY_FAIL = "INTEGRITY_FAIL"
UNREADABLE = "UNREADABLE"
FAILING = {BEHIND_FIELDS_CHANGED, REVIEW_DUE, INTEGRITY_FAIL}

CC2_KEYS = ("source", "source_version", "vendored_at", "review_by", "refresh_cadence")
CC2_REF = "qlf-sentinel src/qlf_sentinel/clients/collect.py:26 at 2e7e547"
REQUIRED = ("source_version", "source_commit", "snapshot_sha256", "review_by")
VERSION_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


class Unreadable(Exception):
    """The consumer could not be read."""


def title(name: str) -> str:
    return f"Consumer lag: {name}"


def _git(*args: str, cwd: Path | str | None = None) -> str:
    env = dict(os.environ, LC_ALL="C", GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, ["git", *args], r.stdout, r.stderr)
    return r.stdout


# --- this repository's releases ----------------------------------------------

def release_tags(repo: Path) -> dict[str, str]:
    """{"X.Y.Z": peeled commit} for every strict-SemVer tag of this repository."""
    out = {}
    for line in _git("for-each-ref", "refs/tags", "--format=%(refname:strip=2) %(objectname) %(*objectname)",
                     cwd=repo).splitlines():
        name, obj, peeled = (line.split(" ") + ["", ""])[:3]
        if VERSION_TAG.match(name):
            out[name[1:]] = peeled or obj
    return out


def _key(version: str) -> tuple[int, int, int]:
    return tuple(int(x) for x in version.split("."))


def latest_release(tags: dict[str, str]) -> str:
    if not tags:
        raise Unreadable("this repository has no release tag vX.Y.Z (fetch the tags)")
    return max(tags, key=_key)


def field_values(registry: dict, fields: list[str]) -> dict[str, tuple]:
    """{mic: (value of each field read)} over every MIC of iso10383.json."""
    return {m["mic"]: tuple(m.get(f) for f in fields) for m in registry["mics"]}


def compare_fields(old: dict[str, tuple], new: dict[str, tuple]) -> dict[str, int]:
    return {"added": len(new.keys() - old.keys()),
            "removed": len(old.keys() - new.keys()),
            "changed": sum(1 for k in old.keys() & new.keys() if old[k] != new[k])}


def registry_at(repo: Path, version: str) -> dict:
    return json.loads(_git("show", f"v{version}:iso10383.json", cwd=repo))


# --- one consumer ------------------------------------------------------------

def meta_path(snapshot_path: str) -> str:
    return re.sub(r"\.json$", ".meta.json", snapshot_path)


def fetch_at_tag(url: str, paths: list[str]) -> tuple[str, dict[str, bytes]]:
    """(latest release tag, {path: bytes}) of a consumer, from a shallow clone."""
    try:
        tag = sibling_tags.latest_semver_tag(url)
    except sibling_tags.NoReleaseTag as e:
        raise Unreadable(str(e)) from e
    except (subprocess.SubprocessError, OSError) as e:
        raise Unreadable(f"unreachable: {url} ({_why(e)})") from e
    with tempfile.TemporaryDirectory(prefix="consumer-") as td:
        try:
            _git("clone", "--quiet", "--depth", "1", "--branch", tag, "--no-checkout", url, td)
        except (subprocess.SubprocessError, OSError) as e:
            raise Unreadable(f"cannot clone {url} at {tag} ({_why(e)})") from e
        files = {}
        for p in paths:
            r = subprocess.run(["git", "show", f"HEAD:{p}"], cwd=td, capture_output=True,
                               env=dict(os.environ, LC_ALL="C"), timeout=60)
            if r.returncode != 0:
                raise Unreadable(f"{p} is missing at {tag}")
            files[p] = r.stdout
    return tag, files


def _why(e: Exception) -> str:
    err = getattr(e, "stderr", None)
    return (err or str(e)).strip().splitlines()[-1] if (err or str(e)).strip() else type(e).__name__


def _read_key(meta_doc: dict, key: str, path: str):
    inner = meta_doc.get("meta") if isinstance(meta_doc.get("meta"), dict) else {}
    if key in inner:
        return inner[key]
    if key in meta_doc:
        return meta_doc[key]
    raise Unreadable(f"{path} has no {key} (in meta or at the top level)")


def contract_notes(meta_doc: dict, path: str) -> list[str]:
    inner = meta_doc.get("meta") if isinstance(meta_doc.get("meta"), dict) else None
    notes = []
    if inner is None:
        notes.append(f"CC-2 ({CC2_REF}): {path} has no meta object")
    else:
        absent = [k for k in CC2_KEYS if k not in inner]
        if absent:
            notes.append(f"CC-2 ({CC2_REF}): {path} meta lacks {', '.join(absent)}")
    if "vendored_from" not in meta_doc and "vendored_from" not in (inner or {}):
        notes.append(f"iso10383 convention (Session D), not CC-2: {path} lacks vendored_from")
    return notes


def check_consumer(consumer: dict, *, repo: Path = ROOT, url_template: str = URL_TEMPLATE,
                   today: dt.date | None = None) -> dict:
    today = today or dt.datetime.now(dt.timezone.utc).date()
    snap, meta = consumer["snapshot_path"], meta_path(consumer["snapshot_path"])
    url = url_template.format(repo=consumer["repo"])
    result = {"name": consumer["name"], "repo": consumer["repo"], "fields_read": consumer["fields_read"],
              "snapshot_path": snap, "meta_path": meta, "tag": None, "source_version": None,
              "source_commit": None, "latest": None, "review_by": None, "classes": [],
              "integrity": {"ok": None, "problems": []}, "fields": None, "notes": [], "error": None}
    try:
        tags = release_tags(repo)
        latest = latest_release(tags)
        result["latest"] = latest
        result["tag"], files = fetch_at_tag(url, [snap, meta])
        try:
            meta_doc = json.loads(files[meta])
            if not isinstance(meta_doc, dict):
                raise ValueError("not a JSON object")
        except ValueError as e:
            raise Unreadable(f"{meta} at {result['tag']} is not valid JSON ({e})") from e
        version, commit, sha, review_by = (str(_read_key(meta_doc, k, meta)) for k in REQUIRED)
        try:
            review_date = dt.date.fromisoformat(review_by)
        except ValueError as e:
            raise Unreadable(f"{meta}: review_by {review_by!r} is not a YYYY-MM-DD date") from e
    except Unreadable as e:
        result["classes"], result["error"] = [UNREADABLE], str(e)
        return result
    result.update(source_version=version, source_commit=commit, review_by=review_by,
                  notes=contract_notes(meta_doc, meta))

    problems = []
    if version not in tags:
        problems.append(f"source_version {version} is not an iso10383 release tag")
    elif tags[version] != commit:
        problems.append(f"source_commit {commit} is not v{version}'s commit {tags[version]}")
    actual = hashlib.sha256(files[snap]).hexdigest()
    if actual != sha:
        problems.append(f"{snap} has SHA-256 {actual}, not snapshot_sha256 {sha}")
    result["integrity"] = {"ok": not problems, "problems": problems}

    classes = []
    if problems:
        classes.append(INTEGRITY_FAIL)
    if version in tags:
        if version == latest:
            classes.append(CURRENT)
        else:
            try:
                fields = compare_fields(field_values(registry_at(repo, version), consumer["fields_read"]),
                                        field_values(registry_at(repo, latest), consumer["fields_read"]))
            except (subprocess.SubprocessError, ValueError, KeyError) as e:
                result["classes"], result["error"] = [UNREADABLE], f"iso10383.json at a tag: {e}"
                return result
            result["fields"] = fields
            classes.append(BEHIND_FIELDS_CHANGED if any(fields.values()) else BEHIND_FIELDS_SAME)
    if review_date < today:
        classes.append(REVIEW_DUE)
    result["classes"] = classes
    return result


def consumer_exit(result: dict) -> int:
    if UNREADABLE in result["classes"]:
        return 2
    return 1 if FAILING & set(result["classes"]) else 0


def overall_exit(results: list[dict]) -> int:
    codes = [consumer_exit(r) for r in results]
    return 2 if 2 in codes else (1 if 1 in codes else 0)


# --- output ------------------------------------------------------------------

def render_text(r: dict) -> str:
    lines = [f"{r['name']} ({r['repo']}) at {r['tag'] or 'no tag read'}"]
    if r["error"]:
        lines += [f"  classes    {UNREADABLE}", f"  error      {r['error']}"]
        return "\n".join(lines)
    lines.append(f"  snapshot   {r['snapshot_path']}: iso10383 {r['source_version']} "
                 f"(source_commit {r['source_commit'][:12]})")
    if r["integrity"]["ok"]:
        lines.append(f"  integrity  OK: v{r['source_version']} is a release tag, source_commit is its "
                     "commit, snapshot_sha256 matches")
    else:
        lines += [f"  integrity  FAIL: {p}" for p in r["integrity"]["problems"]]
    if r["fields"] is not None:
        f = r["fields"]
        lines.append(f"  lag        behind: vendored {r['source_version']}, latest {r['latest']}; "
                     f"fields_read {r['fields_read']}: {f['added']} added, {f['removed']} removed, "
                     f"{f['changed']} changed")
    elif CURRENT in r["classes"]:
        lines.append(f"  lag        none: {r['source_version']} is the latest iso10383 release")
    lines.append(f"  review_by  {r['review_by']}" + (" (due)" if REVIEW_DUE in r["classes"] else ""))
    lines.append(f"  classes    {', '.join(r['classes'])}")
    lines += [f"  note       {n}" for n in r["notes"]]
    return "\n".join(lines)


def render_body(entry: dict | None, name: str, run_url: str = "") -> str:
    """The issue body for one consumer, from its report entry (None: no report)."""
    if entry is None:
        text = (f"**{name}**: no report. `tools/check_consumers.py --json` produced no entry for "
                "this consumer; see the run's log.")
    else:
        text = (f"**{name}** (`{entry['repo']}`) at `{entry['tag'] or 'no tag read'}`: "
                f"{', '.join(entry['classes'])}\n\n```\n{render_text(entry)}\n```")
    return text + (f"\n\nRun: {run_url}\n" if run_url else "\n")


def escalate(report: dict | None, name: str, issue_open: bool, run_url: str = "") -> tuple[dict, str]:
    """(decision, body) for one consumer: audit_escalate.issue_action's rule."""
    entry = None if report is None else next(
        (c for c in report.get("consumers", []) if c.get("name") == name), None)
    failing = entry is None or consumer_exit(entry) != 0
    decision = {"consumer": name, "title": title(name), "failing": failing,
                "classes": entry["classes"] if entry else [UNREADABLE],
                "action": audit_escalate.issue_action(failing, issue_open)}
    return decision, (render_body(entry, name, run_url) if failing else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true", help="report as JSON on stdout, text on stderr")
    ap.add_argument("--today", help="YYYY-MM-DD instead of the UTC date")
    ap.add_argument("--consumers", type=Path, default=CONSUMERS)
    ap.add_argument("--repo", type=Path, default=ROOT, help="this repository, with its tags")
    ap.add_argument("--url-template", default=URL_TEMPLATE)
    ap.add_argument("--escalate", type=Path, metavar="REPORT")
    ap.add_argument("--consumer")
    ap.add_argument("--issue-open", choices=["true", "false"])
    ap.add_argument("--body-out", type=Path)
    ap.add_argument("--decision-out", type=Path)
    ap.add_argument("--run-url", default="")
    args = ap.parse_args(argv)

    if args.escalate is not None:
        for need in ("consumer", "issue_open", "body_out", "decision_out"):
            if getattr(args, need) is None:
                ap.error(f"--{need.replace('_', '-')} is required with --escalate")
        try:
            report = json.loads(args.escalate.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = None
        decision, body = escalate(report, args.consumer, args.issue_open == "true", args.run_url)
        args.body_out.write_text(body, encoding="utf-8")
        args.decision_out.write_text(json.dumps(decision, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(decision))
        return 0

    today = dt.date.fromisoformat(args.today) if args.today else None
    consumers = json.loads(args.consumers.read_text(encoding="utf-8"))["consumers"]
    results = [check_consumer(c, repo=args.repo, url_template=args.url_template, today=today)
               for c in consumers]
    code = overall_exit(results)
    text = "\n\n".join(render_text(r) for r in results)
    if args.json:
        print(text, file=sys.stderr)
        print(json.dumps({"consumers": results, "exit": code}, indent=2))
    else:
        print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
