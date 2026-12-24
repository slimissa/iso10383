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
    "expect_edges",
})

# Ops that every wrapper runs by looping over the cases (not by id), so a
# case added here runs in all four languages without a wrapper edit.
LOOPED_OPS = ("successors", "predecessors")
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
