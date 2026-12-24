"""tools/gen_succession.py and iso10383-succession.json (ADR 0018).

Nothing here pins a value that changes with the version: meta.version
and meta.registry_sha256 are compared with what the tree computes, and
the file's size is never read.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import gen_succession as gs  # noqa: E402
import succession_report as sr  # noqa: E402

FILE = ROOT / "iso10383-succession.json"
SCHEMA = json.loads((ROOT / "iso10383-succession.schema.json").read_text(encoding="utf-8"))
REG_BYTES = (ROOT / "iso10383.json").read_bytes()


def test_the_committed_file_matches_a_fresh_build():
    assert FILE.read_bytes() == gs.render(gs.build(REG_BYTES))


def test_the_build_is_deterministic():
    assert gs.render(gs.build(REG_BYTES)) == gs.render(gs.build(REG_BYTES))


def test_the_committed_file_is_valid_against_its_schema():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    jsonschema.Draft202012Validator(SCHEMA, format_checker=jsonschema.FormatChecker()).validate(
        json.loads(FILE.read_text(encoding="utf-8")))


def test_the_schema_closes_every_object():
    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False, node.get("title", node)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(SCHEMA)


@pytest.mark.parametrize("mutate", [
    lambda d: d["meta"].update(extra=1),
    lambda d: d["edges"][0].update(extra=1),
    lambda d: d["edges"][0].update(kind="formerly"),
    lambda d: d["edges"][0].update(old="xwce"),
    lambda d: d["meta"].update(registry_sha256="0" * 63),
    lambda d: d["edges"][0].pop("note"),
])
def test_the_schema_refuses(mutate):
    doc = json.loads(FILE.read_text(encoding="utf-8"))
    mutate(doc)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.Draft202012Validator(SCHEMA).validate(doc)


def test_meta_is_computed_from_the_tree():
    doc = json.loads(FILE.read_text(encoding="utf-8"))
    reg = json.loads(REG_BYTES)
    assert doc["meta"]["version"] == reg["meta"]["version"]
    assert doc["meta"]["source_snapshot"] == reg["meta"]["source_snapshot"]
    assert doc["meta"]["registry_sha256"] == hashlib.sha256(REG_BYTES).hexdigest()
    assert doc["meta"]["edge_count"] == len(doc["edges"])
    assert doc["meta"]["kinds"] == sorted({e["kind"] for e in doc["edges"]})
    assert doc["meta"]["derived_by"] == gs.DERIVED_BY


def test_edges_are_the_reviewed_edges_one_per_key_sorted():
    doc = json.loads(FILE.read_text(encoding="utf-8"))
    keys = [(e["old"], e["new"], e["kind"]) for e in doc["edges"]]
    assert keys == sorted(keys) and len(keys) == len(set(keys))
    report = sr.run(json.loads(REG_BYTES))
    assert set(keys) == {(e["old"], e["new"], e["kind"]) for e in report["edge_list"]}
    assert len(keys) == report["counts"]["edges_distinct"]
    notes = {m["mic"]: m.get("note") for m in json.loads(REG_BYTES)["mics"]}
    for e in doc["edges"]:
        assert e["note"] == notes[e["stated_by"]]
        assert list(e) == sorted(e)


def _registry(*entries):
    return json.dumps({"meta": {"version": "9.9.9", "source_snapshot": "2026-12-15"},
                       "mics": list(entries)}).encode()


def _m(mic, note=None):
    return {"mic": mic, "mic_type": "OPERATING", "operating_mic": mic, "status": "ACTIVE", "note": note,
            "creation_date": "2020-01-01", "expiration_date": None, "country_code": "US"}


def test_an_edge_stated_on_both_sides_keeps_the_old_mics_note():
    reviewed = {"AAAA": {"note": "AAAA IS CHANGED INTO BBBB", "verdict": "edge",
                         "edges": [("replaced_by", "AAAA", "BBBB")]},
                "BBBB": {"note": "AAAA IS CHANGED INTO BBBB.", "verdict": "edge",
                         "edges": [("replaced_by", "AAAA", "BBBB")]}}
    doc = gs.build(_registry(_m("AAAA", "AAAA IS CHANGED INTO BBBB"), _m("BBBB", "AAAA IS CHANGED INTO BBBB.")),
                   reviewed)
    assert [(e["stated_by"], e["note"]) for e in doc["edges"]] == [("AAAA", "AAAA IS CHANGED INTO BBBB")]
    assert doc["meta"]["edge_count"] == 1 and doc["meta"]["version"] == "9.9.9"


def test_unreviewed_and_stale_statements_are_left_out():
    reviewed = {"AAAA": {"note": "REPLACED BY BBBB.", "verdict": "edge", "edges": [("replaced_by", "AAAA", "BBBB")]}}
    doc = gs.build(_registry(_m("AAAA", "REPLACED BY BBBB AS OF 2020."), _m("BBBB"),
                             _m("CCCC", "MIC TO USE IS BBBB")), reviewed)
    assert doc["edges"] == [] and doc["meta"]["kinds"] == []


def test_cli_check_and_write(tmp_path):
    out = tmp_path / "s.json"
    cli = [sys.executable, str(TOOLS / "gen_succession.py"), "--out", str(out)]
    assert subprocess.run(cli + ["--check"], capture_output=True, text=True).returncode == 1
    assert subprocess.run(cli, capture_output=True, text=True).returncode == 0
    assert subprocess.run(cli + ["--check"], capture_output=True, text=True).returncode == 0
    out.write_bytes(out.read_bytes().replace(b'"edge_count"', b'"edge_count" ', 1))
    assert subprocess.run(cli + ["--check"], capture_output=True, text=True).returncode == 1
    r = subprocess.run(cli + ["--registry", str(tmp_path / "missing.json")], capture_output=True, text=True)
    assert r.returncode == 2
