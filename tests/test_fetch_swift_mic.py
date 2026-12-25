"""The fetcher's input-shape contract (ADR 0003): a new column is a schema
change and requires a code change, not a silent absorb."""

from pathlib import Path

import pytest

import fetch_swift_mic as fetch  # tools/ is on sys.path via conftest.py

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_fetcher_raises_on_unknown_column():
    with pytest.raises(ValueError, match="unexpected columns"):
        fetch.parse(FIXTURES / "valid_seventeen_plus_one.csv", "0.0.0", "2026-01-01")


def test_fetcher_accepts_the_standard_columns():
    # The same three rows as the fixture above, without the extra column.
    data = fetch.parse(FIXTURES / "valid_three_level.csv", "0.0.0", "2026-01-01")
    assert len(data["mics"]) == 3
    assert data["meta"]["broken_chains"] == []


# --- SWIFT's text as published (v1.3.0) ---------------------------------------
# Free text keeps SWIFT's characters exactly; codes, enumerations and dates
# are stripped. Synthetic CSV fixtures, written in tmp_path.

import csv  # noqa: E402

HEADER = list(fetch.REQUIRED_COLUMNS)


def _csv(tmp_path, *overrides):
    path = tmp_path / "mic.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER, quoting=csv.QUOTE_ALL)
        w.writeheader()
        for i, over in enumerate(overrides):
            mic = f"XAA{i}"
            r = dict.fromkeys(HEADER, "")
            r.update({"MIC": mic, "OPERATING MIC": mic, "OPRT/SGMT": "OPRT",
                      "MARKET NAME-INSTITUTION DESCRIPTION": "EXCHANGE", "MARKET CATEGORY CODE": "RMKT",
                      "ISO COUNTRY CODE (ISO 3166)": "GB", "CITY": "LONDON", "STATUS": "ACTIVE",
                      "CREATION DATE": "20210927", "LAST UPDATE DATE": "20210927"})
            r.update(over)
            w.writerow(r)
    return fetch.parse(path, "0.0.0", "2026-01-01")["mics"]


def test_free_text_keeps_leading_and_trailing_spaces(tmp_path):
    (m,) = _csv(tmp_path, {"MARKET NAME-INSTITUTION DESCRIPTION": " TP ICAP  E AND C OTF",
                           "WEBSITE": " WWW.TRADEGATE.DE", "COMMENTS": "A NOTE. ",
                           "LEGAL ENTITY NAME": "FIRM AG ", "ACRONYM": " ABC", "CITY": "BERLIN "})
    assert (m["market_name"], m["website"], m["note"]) == (" TP ICAP  E AND C OTF", " WWW.TRADEGATE.DE", "A NOTE. ")
    assert (m["legal_entity_name"], m["acronym"], m["city"]) == ("FIRM AG ", " ABC", "BERLIN ")


def test_free_text_keeps_a_tab(tmp_path):
    (m,) = _csv(tmp_path, {"MARKET NAME-INSTITUTION DESCRIPTION": "\tEURONEXT ATHENS - CASH MARKET"})
    assert m["market_name"] == "\tEURONEXT ATHENS - CASH MARKET"


@pytest.mark.parametrize("blank", ["", " ", "\t", "  \t "])
def test_whitespace_only_free_text_is_none(tmp_path, blank):
    (m,) = _csv(tmp_path, {"WEBSITE": blank, "COMMENTS": blank, "ACRONYM": blank})
    assert (m["website"], m["note"], m["acronym"]) == (None, None, None)


def test_codes_enumerations_and_dates_are_stripped(tmp_path):
    (m,) = _csv(tmp_path, {"MIC": " XAA0", "OPERATING MIC": "XAA0 ", "STATUS": " ACTIVE\t",
                           "OPRT/SGMT": "OPRT ", "MARKET CATEGORY CODE": " RMKT",
                           "ISO COUNTRY CODE (ISO 3166)": "GB ", "LEI": " 969500HMVSZ0TCV65D58 ",
                           "CREATION DATE": " 20210927", "EXPIRY DATE": "\t"})
    assert (m["mic"], m["operating_mic"], m["status"], m["mic_type"]) == ("XAA0", "XAA0", "ACTIVE", "OPERATING")
    assert (m["market_category"], m["country_code"], m["lei"]) == ("RMKT", "GB", "969500HMVSZ0TCV65D58")
    assert (m["creation_date"], m["expiration_date"]) == ("2021-09-27", None)


def test_a_stripped_code_that_fails_its_pattern_is_still_an_error(tmp_path):
    with pytest.raises(ValueError, match="invalid country"):
        _csv(tmp_path, {"ISO COUNTRY CODE (ISO 3166)": " G B "})
    with pytest.raises(ValueError, match="invalid MIC"):
        _csv(tmp_path, {"MIC": " XA A0"})


def test_the_two_field_lists_cover_every_column_once():
    free = set(fetch.FREE_TEXT_COLUMNS)
    assert len(free) == 6 and free <= set(fetch.REQUIRED_COLUMNS)
    assert set(fetch.FREE_TEXT_FIELDS) == {"market_name", "legal_entity_name", "acronym", "city", "website", "note"}


# --- meta.source_generated (schema 1.1.0) ---------------------------------------

import json as _json  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402

import jsonschema  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _xml(tmp_path, root='<dataroot generated="2026-12-14T09:23:03">'):
    p = tmp_path / "MIC.xml"
    p.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + root + "<ISO10383_MIC><MIC>XAA0</MIC></ISO10383_MIC></dataroot>"
                 if root.startswith("<dataroot") else root, encoding="utf-8")
    return p


def test_read_xml_generated_takes_the_attribute_as_published(tmp_path):
    assert fetch.read_xml_generated(_xml(tmp_path)) == ("2026-12-14T09:23:03", "read from the XML")


@pytest.mark.parametrize("root,reason", [
    ('<dataroot>', "no generated attribute"),
    ('<dataroot generated="2026-12-14 09:23:03">', "is not YYYY-MM-DDTHH:MM:SS"),
    ('<dataroot generated="2026-12-14T09:23:03Z">', "is not YYYY-MM-DDTHH:MM:SS"),
    ('<other/>', "not <dataroot>"),
    ('not xml at all', "could not be read"),
])
def test_read_xml_generated_failures_give_a_reason(tmp_path, root, reason):
    value, why = fetch.read_xml_generated(_xml(tmp_path, root))
    assert value is None and reason in why


def test_parse_writes_source_generated_only_when_given(tmp_path):
    csv_path = FIXTURES / "valid_three_level.csv"
    with_key = fetch.parse(csv_path, "0.0.0", "2026-12-15", "2026-12-14T09:23:03")
    without = fetch.parse(csv_path, "0.0.0", "2026-12-15")
    assert with_key["meta"]["source_generated"] == "2026-12-14T09:23:03"
    assert with_key["meta"]["source_snapshot"] == "2026-12-15"
    assert "source_generated" not in without["meta"]
    schema = _json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))
    v = jsonschema.Draft7Validator(schema)
    for doc in (with_key, without):
        v.validate(_json.loads(_json.dumps(doc)))
    bad = _json.loads(_json.dumps(with_key))
    bad["meta"]["source_generated"] = "2026-12-14"
    assert list(v.iter_errors(bad))


def test_cli_xml_flag_writes_or_explains(tmp_path):
    cli = [sys.executable, str(ROOT / "tools" / "fetch_swift_mic.py"), "--raw", str(FIXTURES / "valid_three_level.csv"),
           "--version", "0.0.0", "--snapshot-date", "2026-12-15"]
    out = tmp_path / "a.json"
    r = subprocess.run(cli + ["--out", str(out), "--xml", str(_xml(tmp_path))], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert _json.loads(out.read_text())["meta"]["source_generated"] == "2026-12-14T09:23:03"
    r = subprocess.run(cli + ["--out", str(out), "--xml", str(tmp_path / "missing.xml")], capture_output=True, text=True)
    assert r.returncode == 0 and "source_generated not written: the XML could not be read" in r.stdout
    assert "source_generated" not in _json.loads(out.read_text())["meta"]
