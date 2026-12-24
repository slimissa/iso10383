"""tools/succession_report.py: MIC successions from SWIFT's notes (ADR 0018).

Synthetic registries only (the committed data is read by one test, as
validate.yml does); no network, no git history.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import succession_report as sr  # noqa: E402


def entry(mic, note=None, status="ACTIVE", created="2020-01-27", expired=None, mic_type="OPERATING",
          operating=None):
    return {"mic": mic, "mic_type": mic_type, "operating_mic": operating or mic, "status": status,
            "note": note, "creation_date": created, "expiration_date": expired, "country_code": "GB"}


def reg(*entries, snapshot="2026-12-15"):
    return {"meta": {"source_snapshot": snapshot}, "mics": list(entries)}


def pairs(note, mic="AAAA", others=("BBBB", "CCCC", "XAAA")):
    mics = {mic, *others}
    return [(c["rule"], c["kind"], c["old"], c["new"]) for c in sr.candidates_of(mic, note, mics)]


# --- Each rule ---------------------------------------------------------------

@pytest.mark.parametrize("note,expected", [
    ("REPLACED BY BBBB.", [("replaced-by", "replaced_by", "AAAA", "BBBB")]),
    ("AAAA REPLACED BY BBBB.", [("replaced-by", "replaced_by", "AAAA", "BBBB")]),
    ("SERVICES.REPLACED BY BBBB.", [("replaced-by", "replaced_by", "AAAA", "BBBB")]),
    ("MIC TO USE IS BBBB (THE VENUE)", [("mic-to-use-is", "replaced_by", "AAAA", "BBBB")]),
    ("MIC TO USE: BBBB.", [("mic-to-use-is", "replaced_by", "AAAA", "BBBB")]),
    ("MIC TO USE AS FROM 19 DEC 2011 IS BBBB.", [("mic-to-use-is", "replaced_by", "AAAA", "BBBB")]),
    ("AFTER, BBBB WILL BE THE MIC TO USE.", [("is-the-mic-to-use", "replaced_by", "AAAA", "BBBB")]),
    ("BBBB IS THE VALID CODE TO USE", [("is-the-mic-to-use", "replaced_by", "AAAA", "BBBB")]),
    ("CHANGE OF CODE TO BBBB.", [("change-of-code-to", "replaced_by", "AAAA", "BBBB")]),
    ("AAAA IS CHANGED INTO BBBB AS PER REQUEST", [("is-changed-into", "replaced_by", "AAAA", "BBBB")]),
    ("USE MIC BBBB", [("use-mic", "replaced_by", "AAAA", "BBBB")]),
    ("NEW MIC IS BBBB", [("use-mic", "replaced_by", "AAAA", "BBBB")]),
    ("BBBB AND AAAA ARE THE SAME.", [("are-the-same", "duplicate_of", "AAAA", "BBBB")]),
    ("DUPLICATE OF THE VENUE BBBB.", [("duplicate", "duplicate_of", "AAAA", "BBBB")]),
    ("THIS MTF HAS MERGED WITH THE MARKET (BBBB)", [("merge", "merged_into", "AAAA", "BBBB")]),
    ("UNIFICATION OF TWO MARKETS (BBBB)", [("merge", "merged_into", "AAAA", "BBBB")]),
    ("FORMERLY KNOWN AS BBBB (OLD NAME)", [("formerly", "formerly", "AAAA", "BBBB")]),
    ("BOUGHT BY A FIRM (MIC: BBBB).", [("mic-in-parentheses", "mention", "AAAA", "BBBB")]),
])
def test_each_rule(note, expected):
    assert pairs(note) == expected


def test_replaces_is_normalised_old_to_new():
    # "Y REPLACES MIC X" in Y's note: X -> Y, stated by Y.
    assert pairs("AAAA REPLACES MIC BBBB.") == [("replaces-mic", "replaced_by", "BBBB", "AAAA")]
    assert pairs("THE PLATFORM REPLACES MIC BBBB.") == [("replaces-mic", "replaced_by", "BBBB", "AAAA")]


def test_x_is_changed_into_y_stated_by_y():
    assert pairs("BBBB IS CHANGED INTO AAAA.") == [("is-changed-into", "replaced_by", "BBBB", "AAAA")]


def test_no_candidate_without_a_mic():
    assert pairs("WAS REPLACED BY TBS POLAND MARKET") == []
    assert pairs("FORMERLY KNOWN AS THE CANADIAN NATIONAL STOCK EXCHANGE (CNSX).") == []
    assert pairs("MIC TO USE FOR OFF-EXCHANGE TRANSACTIONS.") == []
    assert pairs("REGISTERED ATS.") == []


def test_a_word_before_replaced_by_is_not_the_old_mic():
    # BEEN is not a MIC of the file: the old MIC is the note's own.
    assert pairs("HAS BEEN REPLACED BY BBBB") == [("replaced-by", "replaced_by", "AAAA", "BBBB")]


def test_are_the_same_needs_the_notes_own_mic():
    assert pairs("BBBB AND CCCC ARE THE SAME.") == []


# --- Review, stale and unreviewed ---------------------------------------------

DATA = reg(entry("AAAA", "REPLACED BY BBBB.", status="EXPIRED", expired="2020-01-27"),
           entry("BBBB", created="2020-01-27"),
           entry("CCCC", "A VENUE."))
REV = {"AAAA": {"note": "REPLACED BY BBBB.", "verdict": "edge", "edges": [("replaced_by", "AAAA", "BBBB")]}}


def test_reviewed_data_passes_and_carries_its_evidence():
    r = sr.run(DATA, REV)
    assert (r["unreviewed"], r["stale"], r["table_problems"]) == ([], [], [])
    assert r["edge_list"] == [{"kind": "replaced_by", "old": "AAAA", "new": "BBBB", "stated_by": "AAAA",
                               "note": "REPLACED BY BBBB.", "snapshot": "2026-12-15"}]
    assert r["observations"]["edges"][0]["dates"] == "equal"
    assert r["counts"]["replaced_by"] == 1


def test_an_unreviewed_new_candidate_fails():
    data = reg(*DATA["mics"], entry("DDDD", "MIC TO USE IS CCCC"))
    r = sr.run(data, REV)
    assert r["unreviewed"] == [{"mic": "DDDD", "note": "MIC TO USE IS CCCC", "why": "no verdict in REVIEWED"}]
    assert [c["verdict"] for c in r["candidates"]] == ["edge", None]


def test_a_changed_note_is_stale():
    data = reg(entry("AAAA", "REPLACED BY BBBB AS OF 2020.", status="EXPIRED"), entry("BBBB"))
    r = sr.run(data, REV)
    assert [s["why"] for s in r["stale"]] == ["the note changed since it was reviewed"]
    assert r["edge_list"] == []


def test_a_gone_mic_is_stale():
    data = reg(entry("BBBB"), entry("CCCC"))
    r = sr.run(data, REV)
    assert r["stale"] == [{"mic": "AAAA", "why": "the MIC is no longer in iso10383.json",
                           "reviewed": "REPLACED BY BBBB."}]


def test_a_note_that_no_longer_matches_is_stale():
    data = reg(entry("AAAA", "A VENUE."), entry("BBBB"))
    assert [s["why"] for s in sr.run(data, REV)["stale"]] == ["the note changed and no longer matches any rule"]


@pytest.mark.parametrize("bad,problem", [
    ({"note": "X", "verdict": "maybe"}, "verdict 'maybe'"),
    ({"note": "X", "verdict": "edge", "edges": []}, "an edge verdict needs edges"),
    ({"note": "X", "verdict": "edge", "edges": [("renamed", "AAAA", "BBBB")]}, "an edge verdict needs edges"),
    ({"note": "X", "verdict": "not_succession"}, "needs a reason"),
    ({"note": "X", "verdict": "name_only", "why": "w", "edges": [("replaced_by", "A", "B")]}, "needs a reason"),
])
def test_the_table_shape_is_checked(bad, problem):
    assert problem in " ".join(sr.table_problems({"AAAA": bad}))


# --- Observations: chains and cycles -------------------------------------------

def edges(*triples):
    return [{"kind": "replaced_by", "old": o, "new": n, "stated_by": s} for o, n, s in triples]


def test_a_chain():
    data = reg(entry("AAAA", status="EXPIRED", expired="2008-06-23"),
               entry("BBBB", status="EXPIRED", created="2003-04-01", expired="2011-10-24"),
               entry("CCCC", created="2011-10-24"))
    obs = sr.observe(edges(("AAAA", "BBBB", "AAAA"), ("AAAA", "BBBB", "BBBB"), ("BBBB", "CCCC", "CCCC")), data)
    assert obs["chains"] == [["AAAA", "BBBB", "CCCC"]] and obs["cycles"] == []
    assert obs["edges"][0]["stated_by"] == ["AAAA", "BBBB"]
    assert [e["dates"] for e in obs["edges"]] == ["expired after the new MIC was created", "equal"]


def test_a_cycle():
    data = reg(entry("AAAA"), entry("BBBB"), entry("CCCC"))
    obs = sr.observe(edges(("AAAA", "BBBB", "AAAA"), ("BBBB", "CCCC", "BBBB"), ("CCCC", "AAAA", "CCCC")), data)
    assert len(obs["cycles"]) == 1 and sorted(obs["cycles"][0][:-1]) == ["AAAA", "BBBB", "CCCC"]


def test_date_relation_cases():
    old = entry("AAAA", status="EXPIRED", expired="2011-01-01")
    assert sr.date_relation(old, entry("BBBB", created="2012-01-01")) == "expired before the new MIC was created"
    assert sr.date_relation(entry("AAAA"), entry("BBBB")) == "old MIC has no expiration_date"
    assert sr.date_relation(old, None) == "a MIC is missing"


# --- History and unmatched -------------------------------------------------------

def test_history_counts_and_note_changes():
    older = reg(entry("AAAA", "REPLACED BY BBBB", status="EXPIRED"), entry("BBBB"), snapshot="2026-09-23")
    h = sr.history(REV, load={"v1": older, "v2": DATA}.__getitem__, tag_list=["v1", "v2"])
    assert [(t["tag"], t["candidates"], t["edges"], t["without_verdict"]) for t in h["tags"]] == \
        [("v1", 1, 0, 1), ("v2", 1, 1, 0)]
    assert h["note_changes"] == [{"mic": "AAAA", "from_tag": "v1", "to_tag": "v2",
                                  "before": "REPLACED BY BBBB", "after": "REPLACED BY BBBB."}]


def test_unmatched_skips_own_operating_mic():
    data = reg(entry("BBBB"), entry("SWAP"), entry("AAAA", "SEGMENT OF BBBB FOR SWAP TRADING", operating="BBBB",
                                                   mic_type="SEGMENT"), entry("CCCC", "SEGMENT OF BBBB", operating="BBBB"))
    assert sr.unmatched(data, sr.extract(data)) == ["AAAA"]


# --- The committed data, and the CLI --------------------------------------------------

def test_the_committed_data_is_fully_reviewed():
    registry = json.loads((ROOT / "iso10383.json").read_text(encoding="utf-8"))
    r = sr.run(registry)
    assert (r["unreviewed"], r["stale"], r["table_problems"]) == ([], [], [])


def test_cli_exit_codes(tmp_path):
    cli = [sys.executable, str(TOOLS / "succession_report.py")]
    p = tmp_path / "reg.json"
    p.write_text(json.dumps(reg(entry("ZZZZ", "MIC TO USE IS YYYY"), entry("YYYY"))))
    r = subprocess.run(cli + ["--check", "--registry", str(p)], capture_output=True, text=True)
    assert r.returncode == 1 and "UNREVIEWED ZZZZ" in r.stdout
    r = subprocess.run(cli + ["--registry", str(p), "--json"], capture_output=True, text=True)
    assert r.returncode == 0 and json.loads(r.stdout)["unreviewed"][0]["mic"] == "ZZZZ"
    r = subprocess.run(cli + ["--check", "--registry", str(tmp_path / "missing.json")],
                       capture_output=True, text=True)
    assert r.returncode == 2
    p.write_text(json.dumps(reg(entry("YYYY", "A VENUE."))))
    r = subprocess.run(cli + ["--check", "--registry", str(p)], capture_output=True, text=True)
    # Every reviewed MIC is gone from this registry: all stale.
    assert r.returncode == 1 and "STALE AIXE: the MIC is no longer in iso10383.json" in r.stdout
