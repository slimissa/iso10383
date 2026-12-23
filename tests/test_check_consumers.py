"""tools/check_consumers.py: the consumer watch, against local fixture repos.

Every class is exercised against git repositories built in tmp_path (an
iso10383 with release tags, a consumer with a vendored copy), reached by
file:// URLs: no network.
"""
import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import audit_escalate  # noqa: E402
import check_consumers as cc  # noqa: E402

TODAY = dt.date(2026, 12, 23)
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid", LC_ALL="C")


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True,
                          capture_output=True, text=True).stdout.strip()


def mic(code, name="EXCHANGE", status="ACTIVE"):
    return {"mic": code, "market_name": name, "status": status}


def registry(*mics):
    return {"meta": {"version": "x"}, "mics": list(mics)}


def make_iso(root, versions):
    """iso10383 with an annotated tag per (version, registry)."""
    repo = root / "iso10383"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    for version, reg in versions:
        (repo / "iso10383.json").write_text(json.dumps(reg), encoding="utf-8")
        git(repo, "add", "iso10383.json")
        git(repo, "commit", "-q", "-m", f"release {version}")
        git(repo, "tag", "-a", f"v{version}", "-m", f"Release v{version}")
    return repo


def make_consumer(root, iso, version, *, tag="v2.0.0", snapshot=None, meta_over=None, drop=(),
                  write_snapshot=True, top_level=False):
    repo = root / "fixture" / "consumer"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    (repo / "tools").mkdir()
    snap = snapshot if snapshot is not None else json.dumps({"mics": ["XAAA"]}).encode()
    if write_snapshot:
        (repo / "tools" / "iso10383_snapshot.json").write_bytes(snap)
    commit = git(iso, "rev-parse", f"v{version}^{{commit}}") if version else "0" * 40
    meta = {"source": "github.com/slimissa/iso10383", "source_version": version,
            "source_commit": commit, "snapshot_sha256": hashlib.sha256(snap).hexdigest(),
            "refresh_cadence": "monthly", "review_by": "2027-03-01"}
    meta.update(meta_over or {})
    for k in drop:
        meta.pop(k)
    doc = meta if top_level else {"meta": meta}
    (repo / "tools" / "iso10383_snapshot.meta.json").write_text(json.dumps(doc), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "vendor")
    if tag:
        git(repo, "tag", tag)
    return repo


CONSUMER = {"name": "Fixture", "repo": "fixture/consumer",
            "snapshot_path": "tools/iso10383_snapshot.json", "fields_read": ["mic"]}


def run(tmp_path, iso, consumer=CONSUMER, today=TODAY):
    return cc.check_consumer(consumer, repo=iso, url_template=f"file://{tmp_path}/{{repo}}", today=today)


ONE = registry(mic("XAAA"))
TWO = registry(mic("XAAA"), mic("XBBB"))                 # a MIC added
RENAMED = registry(mic("XAAA", name="RENAMED"))          # only market_name changes


# --- The classes -------------------------------------------------------------

def test_current(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE), ("1.1.0", TWO)])
    make_consumer(tmp_path, iso, "1.1.0")
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.CURRENT] and r["integrity"]["ok"] and r["tag"] == "v2.0.0"
    assert cc.consumer_exit(r) == 0


def test_behind_fields_changed_when_a_mic_is_added(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE), ("1.1.0", TWO)])
    make_consumer(tmp_path, iso, "1.0.0")
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.BEHIND_FIELDS_CHANGED]
    assert r["fields"] == {"added": 1, "removed": 0, "changed": 0}
    assert (r["source_version"], r["latest"]) == ("1.0.0", "1.1.0")
    assert cc.consumer_exit(r) == 1


def test_behind_fields_same_when_only_an_unread_field_changes(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE), ("1.1.0", RENAMED)])
    make_consumer(tmp_path, iso, "1.0.0")
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.BEHIND_FIELDS_SAME]
    assert r["fields"] == {"added": 0, "removed": 0, "changed": 0}
    assert cc.consumer_exit(r) == 0


def test_the_same_change_is_fields_changed_for_a_consumer_reading_market_name(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE), ("1.1.0", RENAMED)])
    make_consumer(tmp_path, iso, "1.0.0")
    r = run(tmp_path, iso, dict(CONSUMER, fields_read=["mic", "market_name"]))
    assert r["classes"] == [cc.BEHIND_FIELDS_CHANGED]
    assert r["fields"] == {"added": 0, "removed": 0, "changed": 1}


def test_review_due_combines_with_another_class(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE), ("1.1.0", RENAMED)])
    make_consumer(tmp_path, iso, "1.0.0", meta_over={"review_by": "2026-12-22"})
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.BEHIND_FIELDS_SAME, cc.REVIEW_DUE]
    assert cc.consumer_exit(r) == 1


def test_review_by_today_is_not_due(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    make_consumer(tmp_path, iso, "1.0.0", meta_over={"review_by": TODAY.isoformat()})
    assert run(tmp_path, iso)["classes"] == [cc.CURRENT]


@pytest.mark.parametrize("over,problem", [
    ({"source_commit": "f" * 40}, "is not v1.0.0's commit"),
    ({"snapshot_sha256": "0" * 64}, "not snapshot_sha256"),
])
def test_integrity_fail(tmp_path, over, problem):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    make_consumer(tmp_path, iso, "1.0.0", meta_over=over)
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.INTEGRITY_FAIL, cc.CURRENT]
    assert not r["integrity"]["ok"] and problem in r["integrity"]["problems"][0]
    assert cc.consumer_exit(r) == 1


def test_integrity_fail_when_the_version_is_not_a_tag(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    make_consumer(tmp_path, iso, "1.0.0", meta_over={"source_version": "0.9.0"})
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.INTEGRITY_FAIL]
    assert "source_version 0.9.0 is not an iso10383 release tag" in r["integrity"]["problems"][0]


def test_source_commit_is_the_peeled_commit_not_the_tag_object(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    tag_object = git(iso, "rev-parse", "v1.0.0")
    assert git(iso, "cat-file", "-t", tag_object) == "tag"
    make_consumer(tmp_path, iso, "1.0.0", meta_over={"source_commit": tag_object})
    r = run(tmp_path, iso)
    assert cc.INTEGRITY_FAIL in r["classes"]


@pytest.mark.parametrize("setup,error", [
    ("unreachable", "unreachable"),
    ("no-tag", "no release tag"),
    ("no-snapshot", "tools/iso10383_snapshot.json is missing at v2.0.0"),
    ("no-key", "has no snapshot_sha256"),
    ("bad-json", "is not valid JSON"),
])
def test_unreadable(tmp_path, setup, error):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    if setup != "unreachable":
        repo = make_consumer(tmp_path, iso, "1.0.0", tag=None if setup == "no-tag" else "v2.0.0",
                             write_snapshot=setup != "no-snapshot",
                             drop=("snapshot_sha256",) if setup == "no-key" else ())
        if setup == "bad-json":
            (repo / "tools" / "iso10383_snapshot.meta.json").write_text("{", encoding="utf-8")
            git(repo, "commit", "-qam", "break")
            git(repo, "tag", "-f", "v2.0.0")
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.UNREADABLE] and error in r["error"]
    assert r["fields"] is None and cc.consumer_exit(r) == 2


def test_the_latest_release_tag_is_read_never_main(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE), ("1.1.0", TWO)])
    repo = make_consumer(tmp_path, iso, "1.0.0")
    meta = json.loads((repo / "tools" / "iso10383_snapshot.meta.json").read_text())
    meta["meta"]["source_version"] = "1.1.0"
    (repo / "tools" / "iso10383_snapshot.meta.json").write_text(json.dumps(meta))
    git(repo, "commit", "-qam", "re-vendor on main, not released")
    git(repo, "tag", "v2.0.0-rc1")                       # not strict SemVer: ignored
    assert run(tmp_path, iso)["source_version"] == "1.0.0"


def test_keys_at_the_top_level_are_read_when_meta_lacks_them(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    make_consumer(tmp_path, iso, "1.0.0", top_level=True)
    r = run(tmp_path, iso)
    assert r["classes"] == [cc.CURRENT]
    assert any("has no meta object" in n for n in r["notes"])


# --- Contract notes ------------------------------------------------------------

def test_contract_notes_name_cc2_keys_and_vendored_from_separately(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    make_consumer(tmp_path, iso, "1.0.0")
    r = run(tmp_path, iso)
    assert r["notes"] == [
        "CC-2 (qlf-sentinel src/qlf_sentinel/clients/collect.py:26 at 2e7e547): "
        "tools/iso10383_snapshot.meta.json meta lacks vendored_at",
        "iso10383 convention (Session D), not CC-2: tools/iso10383_snapshot.meta.json lacks vendored_from",
    ]
    assert cc.consumer_exit(r) == 0                      # notes never fail


def test_no_notes_when_every_key_is_there(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE)])
    make_consumer(tmp_path, iso, "1.0.0", meta_over={"vendored_at": "2026-12-01", "vendored_from": "x"})
    assert run(tmp_path, iso)["notes"] == []


def test_cc2_keys_are_qlf_sentinels():
    assert cc.CC2_KEYS == ("source", "source_version", "vendored_at", "review_by", "refresh_cadence")


# --- Exit codes, JSON, escalation ---------------------------------------------

def test_exit_code_precedence():
    ok, lag, bad = ({"classes": [cc.CURRENT]}, {"classes": [cc.BEHIND_FIELDS_CHANGED]},
                    {"classes": [cc.UNREADABLE]})
    assert [cc.overall_exit(x) for x in ([ok], [ok, lag], [lag, bad], [])] == [0, 1, 2, 0]


def test_cli_json_report(tmp_path):
    iso = make_iso(tmp_path, [("1.0.0", ONE), ("1.1.0", TWO)])
    make_consumer(tmp_path, iso, "1.0.0")
    (tmp_path / "consumers.json").write_text(json.dumps({"consumers": [CONSUMER]}))
    r = subprocess.run([sys.executable, str(TOOLS / "check_consumers.py"), "--json",
                        "--consumers", str(tmp_path / "consumers.json"), "--repo", str(iso),
                        "--url-template", f"file://{tmp_path}/{{repo}}", "--today", "2026-12-23"],
                       capture_output=True, text=True, env=ENV)
    assert r.returncode == 1, r.stderr
    report = json.loads(r.stdout)
    assert report["exit"] == 1
    (entry,) = report["consumers"]
    assert entry["classes"] == ["BEHIND_FIELDS_CHANGED"] and entry["fields"]["added"] == 1
    assert "classes    BEHIND_FIELDS_CHANGED" in r.stderr


def test_escalation_reuses_audit_escalates_rule():
    assert cc.audit_escalate.issue_action is audit_escalate.issue_action
    report = {"consumers": [
        {"name": "A", "repo": "o/a", "tag": "v1.0.0", "classes": [cc.CURRENT], "error": None},
        {"name": "B", "repo": "o/b", "tag": None, "classes": [cc.UNREADABLE], "error": "unreachable: x"},
    ]}
    a_open, _ = cc.escalate(report, "A", issue_open=True)
    a_shut, _ = cc.escalate(report, "A", issue_open=False)
    b, body = cc.escalate(report, "B", issue_open=False, run_url="URL")
    assert (a_open["action"], a_shut["action"], b["action"]) == ("close", "none", "upsert")
    assert b["title"] == "Consumer lag: B" and "UNREADABLE" in body and body.endswith("Run: URL\n")
    missing, body = cc.escalate(None, "A", issue_open=False)
    assert missing["action"] == "upsert" and "no report" in body
