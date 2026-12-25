"""tools/check_csv_xml.py: SWIFT's CSV and XML of one publication, compared.

Synthetic files only, written here: no SWIFT file is committed.
"""
import csv
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_csv_xml as cx  # noqa: E402
import fetch_swift_mic as fetch  # noqa: E402

HEADER = ["MIC", "OPERATING MIC", "OPRT/SGMT", "MARKET NAME-INSTITUTION DESCRIPTION", "LEGAL ENTITY NAME",
          "LEI", "MARKET CATEGORY CODE", "ACRONYM", "ISO COUNTRY CODE (ISO 3166)", "CITY", "WEBSITE",
          "STATUS", "CREATION DATE", "LAST UPDATE DATE", "LAST VALIDATION DATE", "EXPIRY DATE", "COMMENTS"]


def escape(col):
    return "".join(c if c.isalnum() or c in "-_" else f"_x{ord(c):04X}_" for c in col)


def row(mic, name="EXCHANGE  ONE", **over):
    r = dict.fromkeys(HEADER, "")
    r.update({"MIC": mic, "OPERATING MIC": mic, "OPRT/SGMT": "OPRT",
              "MARKET NAME-INSTITUTION DESCRIPTION": name, "MARKET CATEGORY CODE": "RMKT",
              "ISO COUNTRY CODE (ISO 3166)": "GB", "CITY": "LONDON", "STATUS": "ACTIVE",
              "CREATION DATE": "20210927", "LAST UPDATE DATE": "20210927"})
    r.update(over)
    return r


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HEADER)
        w.writeheader()
        w.writerows(rows)
    return path


def write_xml(path, rows, generated="2026-12-14T09:23:03", omit=(), root="dataroot", extra=""):
    out = io.StringIO()
    out.write('<?xml version="1.0" encoding="UTF-8"?>\n')
    out.write(f'<{root} xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
              f'xsi:noNamespaceSchemaLocation="ISO10383_MIC.xsd" generated="{generated}">\n')
    for r in rows:
        out.write("<ISO10383_MIC>\n")
        for col in HEADER:
            if (r["MIC"], col) in omit:
                continue                       # an absent element, as SWIFT's XML has
            val = r[col].replace("&", "&amp;").replace("<", "&lt;")
            out.write(f"<{escape(col)}>{val}</{escape(col)}>\n")
        out.write(extra)
        out.write("</ISO10383_MIC>\n")
    out.write(f"</{root}>\n")
    path.write_text(out.getvalue(), encoding="utf-8")
    return path


def test_unescape_access_names():
    assert cx.unescape("OPERATING_x0020_MIC") == "OPERATING MIC"
    assert cx.unescape("OPRT_x002F_SGMT") == "OPRT/SGMT"
    assert cx.unescape("ISO_x0020_COUNTRY_x0020_CODE_x0020__x0028_ISO_x0020_3166_x0029_") == \
        "ISO COUNTRY CODE (ISO 3166)"
    assert cx.unescape("MARKET_x0020_NAME-INSTITUTION_x0020_DESCRIPTION") == \
        "MARKET NAME-INSTITUTION DESCRIPTION"
    assert {cx.unescape(escape(c)) for c in HEADER} == fetch.REQUIRED_COLUMNS


def test_identical_files(tmp_path):
    rows = [row("XAAA"), row("XBBB", name="DOUBLE  SPACE  KEPT")]
    r = cx.run(write_csv(tmp_path / "a.csv", rows), None,
               write_xml(tmp_path / "a.xml", rows, omit={("XAAA", "COMMENTS")}))
    assert r["identical"] and r["compared"] == 2 and r["generated"] == "2026-12-14T09:23:03"


def test_an_absent_and_an_empty_element_both_equal_an_empty_cell(tmp_path):
    rows = [row("XAAA", ACRONYM="")]
    xml = write_xml(tmp_path / "a.xml", rows, omit={("XAAA", "LEI"), ("XAAA", "EXPIRY DATE")})
    assert cx.run(write_csv(tmp_path / "a.csv", rows), None, xml)["identical"]


def test_whitespace_is_compared_as_is(tmp_path):
    r = cx.run(write_csv(tmp_path / "a.csv", [row("XAAA", name="TWO  SPACES")]), None,
               write_xml(tmp_path / "a.xml", [row("XAAA", name="TWO SPACES")]))
    assert r["diffs"] == [{"mic": "XAAA", "field": "MARKET NAME-INSTITUTION DESCRIPTION",
                           "csv": "TWO  SPACES", "xml": "TWO SPACES"}]


def test_mics_in_one_file_only_and_a_field_difference(tmp_path):
    r = cx.run(write_csv(tmp_path / "a.csv", [row("XAAA"), row("XCSV")]), None,
               write_xml(tmp_path / "a.xml", [row("XAAA", CITY="PARIS"), row("XXML")]))
    assert (r["only_csv"], r["only_xml"]) == (["XCSV"], ["XXML"])
    assert r["diffs"] == [{"mic": "XAAA", "field": "CITY", "csv": "LONDON", "xml": "PARIS"}]
    assert not r["identical"]


def test_a_mic_twice_in_one_file(tmp_path):
    r = cx.run(write_csv(tmp_path / "a.csv", [row("XAAA")]), None,
               write_xml(tmp_path / "a.xml", [row("XAAA"), row("XAAA")]))
    assert r["duplicate_xml"] == ["XAAA"] and not r["identical"]


def test_the_parsers_stripping_is_a_finding_not_a_difference(tmp_path):
    # A code or date with a framing space is stripped by the parser: a finding.
    rows = [row("XAAA", LEI="969500HMVSZ0TCV65D58 ")]
    r = cx.run(write_csv(tmp_path / "a.csv", rows), None, write_xml(tmp_path / "a.xml", rows))
    assert r["identical"]
    assert r["stripped_by_parser"] == [{"mic": "XAAA", "field": "LEI", "value": "969500HMVSZ0TCV65D58 "}]


def test_free_text_with_surrounding_spaces_is_kept_not_a_finding(tmp_path):
    # v1.3.0: the parser keeps free text as published; CSV, XML and data agree.
    rows = [row("XAAA", WEBSITE=" WWW.EXAMPLE.COM"), row("XBBB", **{"MARKET NAME-INSTITUTION DESCRIPTION": "\tATHENS - CASH MARKET"})]
    r = cx.run(write_csv(tmp_path / "a.csv", rows), None, write_xml(tmp_path / "a.xml", rows))
    assert r["identical"] and r["stripped_by_parser"] == []
    entries = [fetch.build_entry(x, i) for i, x in enumerate(rows, 2)]
    assert (entries[0]["website"], entries[1]["market_name"]) == (" WWW.EXAMPLE.COM", "\tATHENS - CASH MARKET")
    data = tmp_path / "iso10383.json"
    data.write_text(json.dumps({"meta": {}, "mics": entries}))
    r = cx.run(None, data, write_xml(tmp_path / "a.xml", rows))
    assert r["identical"] and r["stripped_by_parser"] == []


def test_data_mode_goes_through_the_csv_parsers_mapping(tmp_path):
    rows = [row("XAAA"), row("XBBB", LEI="969500HMVSZ0TCV65D58 ")]
    entries = [fetch.build_entry(r, i) for i, r in enumerate(rows, 2)]
    data = tmp_path / "iso10383.json"
    data.write_text(json.dumps({"meta": {}, "mics": entries}))
    r = cx.run(None, data, write_xml(tmp_path / "a.xml", rows))
    assert r["identical"] and r["compared"] == 2 and len(r["stripped_by_parser"]) == 1
    entries[0]["city"] = "PARIS"
    data.write_text(json.dumps({"meta": {}, "mics": entries}))
    r = cx.run(None, data, write_xml(tmp_path / "a.xml", rows))
    assert r["diffs"] == [{"mic": "XAAA", "field": "city", "csv": "PARIS", "xml": "LONDON"}]


@pytest.mark.parametrize("make,message", [
    (lambda p: p.write_text("<dataroot><ISO10383_MIC>"), "no element found"),
    (lambda p: write_xml(p, [row("XAAA")], root="other"), "root element is <other>"),
    (lambda p: write_xml(p, [row("XAAA")], extra="<NEW_x0020_COLUMN>x</NEW_x0020_COLUMN>\n"),
     "unexpected column <NEW_x0020_COLUMN> ('NEW COLUMN')"),
])
def test_unreadable_xml(tmp_path, make, message):
    xml = tmp_path / "a.xml"
    make(xml)
    with pytest.raises(cx.Unreadable, match=message.replace("(", r"\(").replace(")", r"\)")):
        cx.run(write_csv(tmp_path / "a.csv", [row("XAAA")]), None, xml)


def _cli(*args):
    return subprocess.run([sys.executable, str(TOOLS / "check_csv_xml.py"), *map(str, args)],
                          capture_output=True, text=True)


def test_cli_exit_codes_and_json(tmp_path):
    csvf = write_csv(tmp_path / "a.csv", [row("XAAA")])
    same = write_xml(tmp_path / "same.xml", [row("XAAA")])
    other = write_xml(tmp_path / "other.xml", [row("XAAA", CITY="PARIS")])
    r = _cli("--csv", csvf, "--xml", same)
    assert r.returncode == 0 and r.stdout.startswith("XML generated (SWIFT's publication time): 2026-12-14T09:23:03")
    r = _cli("--csv", csvf, "--xml", other, "--json")
    assert r.returncode == 1 and json.loads(r.stdout)["diffs"][0]["field"] == "CITY"
    assert _cli("--csv", csvf, "--xml", tmp_path / "missing.xml").returncode == 2
    bad = tmp_path / "bad.csv"
    bad.write_text("MIC,ONLY\nXAAA,1\n")
    assert _cli("--csv", bad, "--xml", same).returncode == 2


def test_download_xml_has_the_csv_floor(tmp_path, monkeypatch):
    import urllib.request

    class Small:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"<dataroot/>"
    seen = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout: seen.append(url) or Small())
    with pytest.raises(RuntimeError, match="download too small"):
        fetch.download_xml(force=True, target=tmp_path / "MIC_new.xml")
    assert seen == [fetch.XML_URL] and fetch.XML_URL.endswith("/ISO10383_MIC/ISO10383_MIC.xml")
    assert not (tmp_path / "MIC_new.xml").exists()
