"""CLI subcommand, exit code, and output-mode tests."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "tools" / "iso10383_cli.py"


def run(*args):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        capture_output=True, text=True, cwd=ROOT,
    )


@pytest.mark.parametrize("args", [
    ["lookup", "XNYS"],
    ["list", "--country", "US"],
    ["segments", "XJPX"],
    ["parent", "XTKS"],
    ["expired", "--since", "2024-01-01"],
    ["validate", "XNYS", "XLON", "XTKS"],
    ["search", "nasdaq"],
    ["info"],
    ["check"],
    ["successor", "XWCE"],
    ["valid-on", "XNYS", "2005-05-23"],
])
def test_subcommand_runs(args):
    r = run(*args)
    assert r.returncode == 0, f"{args}: {r.stderr}"


def test_lookup_unknown_is_2():
    # "ZZZ" is three characters, so it is not the MIC pattern: a usage error.
    # (It used to be the lowercase "zzzz", which only failed because the CLI
    # was case-sensitive.)
    assert run("lookup", "ZZZ").returncode == 2


def test_lookup_missing_exits_1():
    # QQQQ is a valid MIC pattern but is not in the registry.
    assert run("lookup", "QQQQ").returncode == 1


def test_validate_missing_exits_1():
    assert run("validate", "XNYS", "QQQQ").returncode == 1


def test_missing_registry_is_3():
    r = run("--registry", "/nope.json", "info")
    assert r.returncode == 3


def test_json_mode_after_subcommand():
    r = run("lookup", "XNYS", "--json")
    assert r.returncode == 0
    obj = json.loads(r.stdout)
    assert obj["mic"] == "XNYS"


def test_csv_header_matches_artifact():
    r = run("lookup", "XNYS", "--csv")
    assert r.returncode == 0
    first = r.stdout.splitlines()[0]
    artifact = (ROOT / "iso10383.csv").read_text(encoding="utf-8").splitlines()[0]
    assert first == artifact


def test_tsv_header_matches_artifact():
    r = run("lookup", "XNYS", "--tsv")
    first = r.stdout.splitlines()[0]
    artifact = (ROOT / "iso10383.tsv").read_text(encoding="utf-8").splitlines()[0]
    assert first == artifact


def test_raw_mode():
    r = run("segments", "XJPX", "--raw", "mic")
    assert r.returncode == 0
    lines = [l for l in r.stdout.splitlines() if l]
    assert "XTKS" in lines


def test_cli_is_case_insensitive():
    """Every MIC and filter argument folds case, as the four wrappers do.
    Each lowercase invocation must give the same non-empty answer as its
    uppercase twin: a matched-zero-rows answer is a failure of the fold."""
    pairs = [
        (["lookup", "xnys"], ["lookup", "XNYS"]),
        (["segments", "xjpx", "--raw", "mic"], ["segments", "XJPX", "--raw", "mic"]),
        (["parent", "xtks"], ["parent", "XTKS"]),
        (["validate", "xnys", "xlon"], ["validate", "XNYS", "XLON"]),
        (["list", "--country", "us", "--raw", "mic"], ["list", "--country", "US", "--raw", "mic"]),
        (["list", "--status", "active", "--raw", "mic"], ["list", "--status", "ACTIVE", "--raw", "mic"]),
        (["list", "--category", "rmkt", "--raw", "mic"], ["list", "--category", "RMKT", "--raw", "mic"]),
        (["list", "--mic-type", "segment", "--raw", "mic"], ["list", "--mic-type", "SEGMENT", "--raw", "mic"]),
    ]
    for lower, upper in pairs:
        a, b = run(*lower), run(*upper)
        assert a.returncode == 0 and b.returncode == 0, (lower, a.stderr, b.stderr)
        assert a.stdout == b.stdout, lower
        assert a.stdout.strip(), f"{lower}: zero rows"


# --- successor (ADR 0018) -------------------------------------------------

def test_successor_prints_one_step():
    r = run("successor", "XWCE")
    assert (r.returncode, r.stdout) == (0, "XWCE → IFCA  replaced_by  (stated by IFCA)\n")
    assert run("successor", "XNYF").stdout == "XNYF → ICUS  replaced_by  (stated by XNYF)\n"
    assert run("successor", "ICUS").stdout == "ICUS → IFUS  replaced_by  (stated by IFUS)\n"


def test_successor_reverse_prints_predecessors():
    r = run("successor", "ifca", "--reverse")
    assert (r.returncode, r.stdout) == (0, "XWCE → IFCA  replaced_by  (stated by IFCA)\n")


def test_successor_no_edge_is_silent_and_0():
    r = run("successor", "XNYS")
    assert (r.returncode, r.stdout) == (0, "")


def test_successor_unknown_is_1_and_bad_pattern_is_2():
    assert run("successor", "QQQQ").returncode == 1
    assert run("successor", "ZZ").returncode == 2


def test_successor_json_carries_the_records():
    rows = json.loads(run("successor", "XWCE", "--json").stdout)
    assert [(e["old"], e["new"], e["kind"], e["stated_by"]) for e in rows] == [("XWCE", "IFCA", "replaced_by", "IFCA")]
    assert set(rows[0]) == {"old", "new", "kind", "stated_by", "note", "source_snapshot"}
    assert run("successor", "XWCE", "--raw", "new").stdout == "IFCA\n"
    assert run("successor", "XWCE", "--csv").returncode == 2


def test_successor_missing_file_is_3(tmp_path):
    r = run("successor", "XWCE", "--succession", str(tmp_path / "none.json"))
    assert r.returncode == 3 and "succession file not found" in r.stderr
    (tmp_path / "s.json").write_text('{"edges": [{"old": "XNYS", "new": "XLON", "kind": "replaced_by", '
                                     '"stated_by": "XNYS", "note": "X", "source_snapshot": "2026-12-15"}]}')
    r = run("successor", "XNYS", "--succession", str(tmp_path / "s.json"))
    assert r.stdout == "XNYS → XLON  replaced_by  (stated by XNYS)\n"


# --- valid-on (ADR 0017) ----------------------------------------------------

SNAPSHOT = json.loads((ROOT / "iso10383.json").read_text(encoding="utf-8"))["meta"]["source_snapshot"]
VALID_ON = [c for c in json.loads((ROOT / "tests" / "cross_language_consistency.json").read_text(encoding="utf-8"))["cases"]
            if c["op"] == "valid_on"]


@pytest.mark.parametrize("case", VALID_ON, ids=[c["id"] for c in VALID_ON])
def test_valid_on_follows_the_contract(case):
    mic, day = case["args"]
    r = run("valid-on", mic, day)
    if case["expect"] is None:
        assert r.returncode == 1 and r.stdout == ""
        return
    tail = ", scheduled as of the snapshot" if day > SNAPSHOT else ""
    word = "valid" if case["expect"] else "not valid"
    assert (r.returncode, r.stdout) == (0 if case["expect"] else 4, f"{word} (snapshot {SNAPSHOT}{tail})\n")


@pytest.mark.parametrize("bad", ["2026-02-30", "26-01-01", "2026-1-01", "20260101", "2026-01-01T00:00"])
def test_valid_on_malformed_date_is_2(bad):
    r = run("valid-on", "XNYS", bad)
    assert r.returncode == 2 and "invalid date" in r.stderr
    # 3 stays "registry missing or invalid", for every subcommand: "not valid"
    # is 4, so a script never confuses the two (it did before v1.3.0 shipped).
    if bad == "2026-02-30":
        r = run("--registry", "/nonexistent.json", "valid-on", "XNYS", "2026-01-01")
        assert r.returncode == 3 and r.stdout == ""


def test_valid_on_json_carries_the_snapshot():
    case = next(c for c in VALID_ON if c["id"] == "valid_on_creation_day")
    out = json.loads(run("valid-on", *case["args"], "--json").stdout)
    assert out == {"mic": case["args"][0].upper(), "date": case["args"][1], "valid": True,
                   "source_snapshot": SNAPSHOT, "scheduled": False}


# --- list --acronym -----------------------------------------------------------

def test_list_acronym_is_exact_and_case_insensitive():
    assert run("list", "--acronym", "NASDAQ", "--raw", "mic").stdout == "XNAS\n"
    assert run("list", "--acronym", " nasdaq ", "--raw", "mic").stdout == "XNAS\n"
    assert run("list", "--acronym", "NASDA", "--raw", "mic").stdout == ""


def test_list_acronym_returns_every_sharer_sorted():
    rows = json.loads(run("list", "--acronym", "six", "--json").stdout)
    mics = [m["mic"] for m in rows]
    assert len(mics) == 14 and mics == sorted(mics) and (mics[0], mics[-1]) == ("ROSR", "XVTX")
    assert {m["acronym"].strip().upper() for m in rows} == {"SIX"}


def test_list_acronym_combines_with_other_filters():
    all_six = run("list", "--acronym", "SIX", "--raw", "mic").stdout.split()
    seg = run("list", "--acronym", "SIX", "--mic-type", "SEGMENT", "--raw", "mic").stdout.split()
    op = run("list", "--acronym", "SIX", "--mic-type", "operating", "--raw", "mic").stdout.split()
    assert sorted(seg + op) == all_six and seg and op


def test_list_acronym_unknown_is_empty_and_0():
    r = run("list", "--acronym", "NO SUCH ACRONYM")
    assert (r.returncode, r.stdout.strip()) == (0, "")
    assert run("list", "--acronym", "NO SUCH ACRONYM", "--json").stdout.strip() == "[]"
