"""tools/refresh_diff.py compares every field of an entry.

Until v1.1.10 it watched six fields, and the 2026-12-15 refresh showed
12 changes instead of 13: GOTC and NDIG lost their expiration_date.
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import refresh_diff  # noqa: E402

SCHEMA_FIELDS = sorted(json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))
                       ["properties"]["mics"]["items"]["properties"])


def _entry(mic, **kw):
    e = {f: None for f in SCHEMA_FIELDS}
    e.update(mic=mic, mic_type="OPERATING", operating_mic=mic, status="ACTIVE",
             country_code="XX", market_category="OTHR", market_name=mic, city="C",
             creation_date="2020-01-01", last_update_date="2020-01-01")
    e.update(kw)
    return e


def _files(tmp_path, old, new):
    for name, mics in (("old.json", old), ("new.json", new)):
        (tmp_path / name).write_text(json.dumps({"meta": {}, "mics": mics}), encoding="utf-8")
    return [str(tmp_path / "old.json"), str(tmp_path / "new.json")]


def test_every_schema_field_is_compared(tmp_path, capsys):
    old = [_entry("AAAA")]
    for field in SCHEMA_FIELDS:
        if field == "mic":
            continue
        new = copy.deepcopy(old)
        new[0][field] = "changed-value"
        assert refresh_diff.field_changes(
            {"AAAA": old[0]}, {"AAAA": new[0]}) == {"AAAA": {field: (old[0][field], "changed-value")}}


def test_removed_expiration_date_is_a_change_gotc_ndig(tmp_path, capsys):
    old = [_entry("GOTC", expiration_date="2026-09-28"), _entry("NDIG", expiration_date="2026-09-28"),
           _entry("HMTF")]
    new = copy.deepcopy(old)
    new[0]["expiration_date"] = new[1]["expiration_date"] = None
    new[2].update(status="UPDATED", market_name="HMTF 2")
    assert refresh_diff.main(_files(tmp_path, old, new)) == 0
    out = capsys.readouterr().out
    assert "CHANGED:  3 MICs (expiration_date=2, market_name=1, status=1)" in out
    assert "  GOTC: expiration_date '2026-09-28' -> None" in out
    assert "  NDIG: expiration_date '2026-09-28' -> None" in out


def test_bookkeeping_dates_are_reported_not_counted(tmp_path, capsys):
    old = [_entry("AAAA"), _entry("BBBB")]
    new = copy.deepcopy(old)
    new[0]["last_validation_date"] = "2026-12-28"
    new[1].update(last_update_date="2026-12-28", lei="5493001KJTIIGC8Y1R12")
    assert refresh_diff.main(_files(tmp_path, old, new)) == 0
    out = capsys.readouterr().out
    assert "CHANGED:  1 MICs (lei=1)" in out
    assert ("not counted in CHANGED: last_update_date=1, last_validation_date=1; "
            "1 MICs changed only these dates (AAAA)") in out
    assert "  AAAA: last_validation_date None -> '2026-12-28'" in out


def test_removal_still_exits_1_and_usage_exits_2(tmp_path, capsys):
    assert refresh_diff.main(_files(tmp_path, [_entry("AAAA"), _entry("BBBB")], [_entry("AAAA")])) == 1
    assert "FAIL: REMOVED > 0" in capsys.readouterr().err
    assert refresh_diff.main(["only-one.json"]) == 2


def test_no_change_reports_zero(tmp_path, capsys):
    data = json.loads((ROOT / "iso10383.json").read_text(encoding="utf-8"))["mics"]
    assert refresh_diff.main(_files(tmp_path, data, data)) == 0
    out = capsys.readouterr().out
    assert "CHANGED:  0 MICs (none)" in out and "Changed MICs:" not in out


def test_whitespace_only_changes_are_their_own_class(tmp_path, capsys):
    # The six values of SWIFT's 2026-12-14 publication, as the v1.3.0 parser keeps them.
    old = [_entry("XATH", market_name="EURONEXT ATHENS - CASH MARKET"),
           _entry("TBSX", website="WWW.TRADEGATE.DE"),
           _entry("XGRM", note="TRADEGATE.", city="BERLIN"),
           _entry("XNOW", market_name="SAME")]
    new = [_entry("XATH", market_name="\tEURONEXT ATHENS - CASH MARKET"),
           _entry("TBSX", website=" WWW.TRADEGATE.DE"),
           _entry("XGRM", note=" TRADEGATE.", city="POTSDAM"),
           _entry("XNOW", market_name="SAME")]
    assert refresh_diff.main(_files(tmp_path, old, new)) == 0
    out = capsys.readouterr().out
    assert "CHANGED:  1 MICs (city=1)" in out
    assert ("WHITESPACE: 3 field(s), whitespace only, not counted in CHANGED "
            "(market_name=1, note=1, website=1); 2 MICs changed only that (TBSX, XATH)") in out
    assert "  XATH: market_name 'EURONEXT ATHENS - CASH MARKET' -> '\\tEURONEXT ATHENS - CASH MARKET' (whitespace only)" in out
    assert "  XGRM: city 'BERLIN' -> 'POTSDAM'; note 'TRADEGATE.' -> ' TRADEGATE.' (whitespace only)" in out
    assert "XNOW" not in out


def test_whitespace_only_needs_two_strings_and_the_same_text():
    ws = refresh_diff.whitespace_only
    assert ws("A", " A") and ws("A\t", "A") and not ws("A", "A")
    assert not ws(None, " A") and not ws("A", None) and not ws("A", "B") and not ws("A B", "AB")


def test_no_whitespace_change_reports_none(tmp_path, capsys):
    old = [_entry("AAAA")]
    refresh_diff.main(_files(tmp_path, old, copy.deepcopy(old)))
    assert "WHITESPACE: 0 field(s), whitespace only, not counted in CHANGED (none); 0 MICs changed only that" \
        in capsys.readouterr().out
