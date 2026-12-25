"""Python wrapper tests. Every expected value reads from anchors.py."""

import os
import subprocess
import sys
import zipfile
from pathlib import Path

from iso10383 import MICRegistry

from anchors import CASES, CONTRACT, REG, XNYS, XTKS


# --- shape of the bundled snapshot ---

def test_load_bundled():
    r = MICRegistry()
    assert len(r) > 0
    assert r.version == REG.version
    assert r.source_snapshot == REG.source_snapshot
    assert r.source_hash.startswith("sha256:")


def test_load_bundled_from_zip(tmp_path):
    # A zipapp or frozen install has no data file on disk, only a
    # Traversable into the archive. Import the package from a zip and
    # load the bundled snapshot there.
    pkg = Path(__file__).resolve().parents[1] / "src" / "iso10383"
    archive = tmp_path / "app.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for f in sorted(pkg.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, Path("iso10383") / f.relative_to(pkg))
    r = subprocess.run(
        [sys.executable, "-c",
         "from iso10383 import MICRegistry; print(len(MICRegistry()))"],
        capture_output=True, text=True, cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(archive)},
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == str(len(REG))


def test_load_from_explicit_path():
    p = Path(__file__).resolve().parents[3] / "iso10383.json"
    r = MICRegistry(p)
    assert len(r) == len(REG)


def test_counts_add_up():
    c = REG.counts
    assert c["operating"] + c["segment"] == c["total"]
    assert c["active"] + c["updated"] + c["expired"] == c["total"]


# --- contract fixture cases ---

def test_contract_lookup_xnys():
    c = CASES["lookup_xnys"]
    m = REG.by_mic(c["args"][0])
    assert m is not None
    for k, v in c["expect"].items():
        assert getattr(m, k) == v, f"{k}: {getattr(m, k)!r} != {v!r}"


def test_contract_lookup_xtks():
    c = CASES["lookup_xtks"]
    m = REG.by_mic(c["args"][0])
    assert m is not None
    for k, v in c["expect"].items():
        assert getattr(m, k) == v


def test_contract_lookup_missing():
    c = CASES["lookup_missing"]
    assert REG.by_mic(c["args"][0]) is None


def test_contract_segments_contains_xtks():
    c = CASES["segments_xjpx_contains_xtks"]
    segs = REG.segments(c["args"][0])
    want = c["expect_contains"]
    assert any(
        all(getattr(s, k) == v for k, v in want.items())
        for s in segs
    )


def test_contract_segments_xjpx_not_empty():
    assert len(REG.segments("XJPX")) > 0


def test_contract_parent_xtks():
    c = CASES["parent_xtks"]
    assert REG.operating_mic(c["args"][0]) == c["expect"]


def test_contract_parent_of_operating_is_self():
    c = CASES["parent_of_operating_is_self"]
    assert REG.operating_mic(c["args"][0]) == c["expect"]


def test_contract_expired_since_2024():
    c = CASES["expired_since_2024"]
    rows = REG.expired(since=c["args"][0])
    assert len(rows) >= c["expect_count_min"]
    for r in rows:
        assert r.status == c["expect_all_status"]
        assert (r.expiration_date or "") >= c["expect_all_expiration_ge"]


def test_contract_search_nasdaq():
    c = CASES["search_nasdaq_count"]
    assert len(REG.search(c["args"][0])) >= c["expect_count_min"]


def test_contract_by_country_us():
    c = CASES["list_by_country_us"]
    rows = REG.by_country(c["args"][0])
    assert len(rows) >= c["expect_count_min"]
    for r in rows:
        for k, v in c["expect_all_field"].items():
            assert getattr(r, k) == v


def test_contract_by_status_active():
    c = CASES["list_by_status_active"]
    rows = REG.by_status(c["args"][0])
    assert len(rows) >= c["expect_count_min"]
    for r in rows:
        for k, v in c["expect_all_field"].items():
            assert getattr(r, k) == v


def test_contract_by_mic_type_segment():
    c = CASES["list_by_mic_type_segment"]
    rows = REG.by_mic_type(c["args"][0])
    assert len(rows) >= c["expect_count_min"]
    for r in rows:
        for k, v in c["expect_all_field"].items():
            assert getattr(r, k) == v


def test_contract_expired_tie_order_stable():
    c = CASES["expired_tie_order_stable"]
    fields = c["expect_order_by"]
    rows = REG.expired(since=c["args"][0])
    keys = [tuple(getattr(m, f) or "" for f in fields) for m in rows]
    # Ascending by the listed fields, in order.
    assert keys == sorted(keys)


def test_contract_expired_tie_break_is_mic():
    c = CASES["expired_tie_break_mic_synthetic"]
    rows = MICRegistry(c["registry"]).expired(since=c["args"][0])
    assert [m.mic for m in rows] == c["expect_mic_order"]


def test_contract_lookup_lowercase():
    c = CASES["lookup_lowercase"]
    m = REG.by_mic(c["args"][0])
    assert m is not None
    for k, v in c["expect"].items():
        assert getattr(m, k) == v


def test_contract_segments_lowercase():
    c = CASES["segments_lowercase"]
    segs = REG.segments(c["args"][0])
    want = c["expect_contains"]
    assert any(
        all(getattr(s, k) == v for k, v in want.items())
        for s in segs
    )


def test_contract_by_status_lowercase():
    c = CASES["by_status_lowercase"]
    rows = REG.by_status(c["args"][0])
    assert len(rows) >= c["expect_count_min"]
    for r in rows:
        for k, v in c["expect_all_field"].items():
            assert getattr(r, k) == v


def test_contract_by_category_rmkt():
    c = CASES["by_category_rmkt"]
    rows = REG.by_category(c["args"][0])
    assert len(rows) >= c["expect_count_min"]
    for r in rows:
        for k, v in c["expect_all_field"].items():
            assert getattr(r, k) == v


def test_contract_by_category_lowercase():
    c = CASES["by_category_lowercase"]
    rows = REG.by_category(c["args"][0])
    assert len(rows) >= c["expect_count_min"]
    for r in rows:
        for k, v in c["expect_all_field"].items():
            assert getattr(r, k) == v


def test_contract_validate_lowercase_input():
    c = CASES["validate_lowercase_input"]
    ok, missing = REG.validate(c["args"][0])
    assert ok is c["expect_ok"]
    assert missing == []


def test_validate_is_case_insensitive():
    r = MICRegistry()
    assert r.validate(["xnys"]) == (True, [])
    assert r.validate(["XNYS"]) == (True, [])
    # Misses are reported as the caller spelled them.
    assert r.validate(["xnys", "zzzz"]) == (False, ["zzzz"])


def test_pipe_annotations_require_future_import():
    # requires-python is >=3.9. There, `X | None` in an annotation is
    # evaluated when the function is defined and raises TypeError,
    # unless annotations are deferred with the __future__ import.
    import ast

    src = Path(__file__).resolve().parents[1] / "src" / "iso10383"
    for path in sorted(src.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        deferred = any(
            isinstance(n, ast.ImportFrom)
            and n.module == "__future__"
            and any(a.name == "annotations" for a in n.names)
            for n in tree.body
        )
        uses_pipe = False
        for node in ast.walk(tree):
            anns = []
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = node.args
                anns = [node.returns] + [
                    a.annotation
                    for a in args.posonlyargs + args.args + args.kwonlyargs
                ]
            elif isinstance(node, ast.AnnAssign):
                anns = [node.annotation]
            for ann in anns:
                if ann is not None and any(
                    isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr)
                    for n in ast.walk(ann)
                ):
                    uses_pipe = True
        assert deferred or not uses_pipe, (
            f"{path.name} uses X | Y annotations without "
            "from __future__ import annotations"
        )


def test_package_version_matches_version_file():
    import iso10383

    version_file = Path(__file__).resolve().parents[3] / "VERSION"
    assert iso10383.__version__ == version_file.read_text(encoding="utf-8").strip()


def test_contract_validate_all_present():
    c = CASES["validate_all_present"]
    ok, missing = REG.validate(c["args"][0])
    assert ok is c["expect_ok"]
    assert missing == []


def test_contract_validate_missing():
    c = CASES["validate_missing_returns_false"]
    ok, missing = REG.validate(c["args"][0])
    assert ok is c["expect_ok"]
    assert set(missing) == set(c["expect_missing"])


# --- copy semantics ---

def test_lookup_returns_fresh_object():
    a = REG.by_mic("XNYS")
    b = REG.by_mic("XNYS")
    assert a is not None and b is not None
    assert a == b and a is not b


def test_all_is_defensive_copy():
    rows = REG.all()
    n = len(rows)
    rows.append(rows[0])
    assert len(REG.all()) == n


# --- Succession (ADR 0018): every "successors" / "predecessors" case ---

EDGE_FIELDS = ("old", "new", "kind", "stated_by")


def test_contract_succession_cases():
    cases = [c for c in CONTRACT["cases"] if c["op"] in ("successors", "predecessors")]
    assert cases
    for c in cases:
        got = getattr(REG, c["op"])(c["args"][0])
        assert [{f: getattr(e, f) for f in EDGE_FIELDS} for e in got] == c["expect_edges"], c["id"]


def test_succession_records_carry_the_note_and_snapshot():
    (e,) = REG.successors(CASES["successors_xwce"]["args"][0])
    assert e.note == REG.by_mic(e.stated_by).note
    assert e.source_snapshot == REG.source_snapshot
    import dataclasses
    import pytest
    with pytest.raises(dataclasses.FrozenInstanceError):
        e.new = "ZZZZ"


def test_succession_source_is_read_lazily_and_can_be_given():
    from iso10383 import MICRegistry
    doc = {"meta": {}, "edges": [{"old": "AAAA", "new": "BBBB", "kind": "replaced_by", "stated_by": "AAAA",
                                  "note": "REPLACED BY BBBB.", "source_snapshot": "2026-12-15"}]}
    reg = MICRegistry(succession=doc)
    assert reg._edges is None
    assert [e.new for e in reg.successors("aaaa")] == ["BBBB"]
    assert [e.old for e in reg.predecessors("BBBB")] == ["AAAA"]
    assert reg.successors("BBBB") == []


# --- valid_on (ADR 0017): every "valid_on" case ---

def test_contract_valid_on_cases():
    cases = [c for c in CONTRACT["cases"] if c["op"] == "valid_on"]
    assert cases
    for c in cases:
        assert REG.valid_on(*c["args"]) is c["expect"], c["id"]


def test_valid_on_accepts_a_date_and_a_datetime():
    import datetime
    c = CASES["valid_on_creation_day"]
    mic, day = c["args"]
    assert REG.valid_on(mic, datetime.date.fromisoformat(day)) is True
    assert REG.valid_on(mic, datetime.datetime.fromisoformat(day + "T23:59:00")) is True


def test_valid_on_malformed_date_is_an_error():
    import pytest
    mic = CASES["valid_on_creation_day"]["args"][0]
    for bad in ("2026-02-30", "2026-1-01", "20260101", "", "2026-01-01T00:00", 20260101, None):
        with pytest.raises(ValueError):
            REG.valid_on(mic, bad)


def test_valid_on_creation_equal_to_expiration_is_never_valid():
    from iso10383 import MICRegistry
    reg = MICRegistry({"meta": dict(REG._meta), "mics": [
        {"mic": "AAAA", "mic_type": "OPERATING", "status": "EXPIRED", "operating_mic": "AAAA",
         "creation_date": "2026-11-09", "expiration_date": "2026-11-09"}]})
    assert [reg.valid_on("AAAA", d) for d in ("2026-11-08", "2026-11-09", "2026-11-10")] == [False, False, False]


# --- by_acronym: every "by_acronym" case ---

def test_contract_by_acronym_cases():
    cases = [c for c in CONTRACT["cases"] if c["op"] == "by_acronym"]
    assert cases
    for c in cases:
        mics = [m.mic for m in REG.by_acronym(c["args"][0])]
        assert mics == sorted(mics), c["id"]
        assert (len(mics), mics[0] if mics else None, mics[-1] if mics else None) == \
            (c["expect_count"], c["expect_first_mic"], c["expect_last_mic"]), c["id"]


def test_by_acronym_matches_a_value_with_surrounding_spaces_and_not_empty():
    from iso10383 import MICRegistry
    reg = MICRegistry({"meta": dict(REG._meta), "mics": [
        {"mic": "BBBB", "mic_type": "OPERATING", "status": "ACTIVE", "operating_mic": "BBBB", "acronym": " ABC\t"},
        {"mic": "AAAA", "mic_type": "OPERATING", "status": "ACTIVE", "operating_mic": "AAAA", "acronym": "abc"},
        {"mic": "CCCC", "mic_type": "OPERATING", "status": "ACTIVE", "operating_mic": "CCCC", "acronym": None}]})
    assert [m.mic for m in reg.by_acronym("ABC")] == ["AAAA", "BBBB"]
    assert reg.by_acronym("AB") == [] and reg.by_acronym("  ") == []


# --- source_generated (schema 1.1.0): every "source_generated" case ---

def test_contract_source_generated_cases():
    from iso10383 import MICRegistry
    cases = [c for c in CONTRACT["cases"] if c["op"] == "source_generated"]
    assert cases
    for c in cases:
        reg = MICRegistry(c["registry"]) if "registry" in c else REG
        assert reg.source_generated == c["expect"], c["id"]
