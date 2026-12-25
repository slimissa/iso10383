"""Self-tests for the shared contract fixture.

The fixture drives four wrapper test suites. A typo in an expectation
key silently weakens a case in every wrapper; a duplicate id silently
drops a case. These tests validate the fixture itself, not the
wrappers.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "cross_language_consistency.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))

# Keys every case may carry. A wrapper test reads only the keys it
# knows; an unknown key is ignored, so a typo like "expect_all_feild"
# makes the case weaker without failing anything.
KNOWN_KEYS = frozenset({
    "args", "id", "op",
    "expect", "expect_contains", "expect_count_min", "expect_count_max",
    "expect_all_field", "expect_all_status", "expect_all_expiration_ge",
    "expect_missing", "expect_ok", "expect_order_by", "expect_mic_order",
    "expect_edges", "expect_count", "expect_first_mic", "expect_last_mic",
})

# Ops that every wrapper runs by looping over the cases (not by id), so a
# case added here runs in all four languages without a wrapper edit.
LOOPED_OPS = ("successors", "predecessors", "valid_on", "by_acronym", "source_generated")
WRAPPER_TESTS = ("wrappers/python/tests/test_registry.py", "wrappers/javascript/test/registry.test.js",
                 "wrappers/rust/tests/registry.rs", "wrappers/go/registry_test.go")


def test_case_ids_are_unique():
    ids = [c["id"] for c in DATA["cases"]]
    assert len(ids) == len(set(ids)), (
        f"duplicate case ids: "
        f"{sorted(i for i in ids if ids.count(i) > 1)}"
    )


def test_every_case_has_op_and_args():
    for c in DATA["cases"]:
        assert "id" in c, c
        assert "op" in c, c
        assert "args" in c, c


def test_no_unknown_expectation_keys():
    unknown = {}
    for c in DATA["cases"]:
        bad = {k for k in c if k.startswith("expect") and k not in KNOWN_KEYS}
        if bad:
            unknown[c["id"]] = sorted(bad)
    assert not unknown, f"unknown expectation keys: {unknown}"


def test_every_wrapper_loops_over_the_looped_ops():
    """Each wrapper's suite names every looped op, so it runs every case of it."""
    for rel in WRAPPER_TESTS:
        text = (ROOT / rel).read_text(encoding="utf-8")
        for op in LOOPED_OPS:
            assert f'"{op}"' in text, (rel, op)
    for op in LOOPED_OPS:
        assert any(c["op"] == op for c in DATA["cases"]), op


def test_edge_expectations_name_the_four_contract_fields():
    for c in DATA["cases"]:
        for e in c.get("expect_edges", []):
            assert set(e) == {"old", "new", "kind", "stated_by"}, c["id"]


def test_valid_on_cases_name_a_date_and_never_today():
    """valid_on cases are fixed dates: none may depend on the day the suite runs."""
    import re
    cases = [c for c in DATA["cases"] if c["op"] == "valid_on"]
    assert cases
    for c in cases:
        mic, day = c["args"]
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", day), c["id"]
        assert c["expect"] in (True, False, None), c["id"]


def test_valid_on_cases_follow_the_half_open_interval():
    """Each expectation equals creation_date <= D < expiration_date on the data."""
    mics = {m["mic"]: m for m in json.loads((ROOT / "iso10383.json").read_text(encoding="utf-8"))["mics"]}
    for c in DATA["cases"]:
        if c["op"] != "valid_on":
            continue
        mic, day = c["args"]
        m = mics.get(mic.upper())
        want = None if m is None else (m["creation_date"] <= day
                                       and (m["expiration_date"] is None or day < m["expiration_date"]))
        assert c["expect"] == want, c["id"]


def test_by_acronym_cases_follow_the_data():
    """Each by_acronym expectation is what an exact, case- and whitespace-
    insensitive match on `acronym` gives, sorted by MIC."""
    mics = json.loads((ROOT / "iso10383.json").read_text(encoding="utf-8"))["mics"]
    for c in DATA["cases"]:
        if c["op"] != "by_acronym":
            continue
        key = c["args"][0].strip().upper()
        hits = sorted(m["mic"] for m in mics if key and (m.get("acronym") or "").strip().upper() == key)
        assert (len(hits), hits[0] if hits else None, hits[-1] if hits else None) == \
            (c["expect_count"], c["expect_first_mic"], c["expect_last_mic"]), c["id"]


def test_source_generated_cases_carry_their_own_registry():
    """Every source_generated case reads a synthetic registry, one with the
    key and one without, and never the bundled iso10383.json: the bundled
    value changes with every refresh (the first one writes the key), so a
    case pinned to it would fail the refresh's own Validate step."""
    import re
    schema = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))
    pattern = schema["properties"]["meta"]["properties"]["source_generated"]["pattern"]
    cases = [c for c in DATA["cases"] if c["op"] == "source_generated"]
    assert cases and all("registry" in c for c in cases), [c["id"] for c in cases if "registry" not in c]
    assert {c["expect"] is None for c in cases} == {True, False}
    for c in cases:
        meta = c["registry"]["meta"]
        if c["expect"] is None:
            assert "source_generated" not in meta, c["id"]
        else:
            assert c["expect"] == meta["source_generated"] and re.fullmatch(pattern, c["expect"]), c["id"]
