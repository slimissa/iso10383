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
