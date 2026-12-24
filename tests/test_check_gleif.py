"""tools/check_gleif.py: GLEIF's MIC-to-LEI file against iso10383.json.

Local fixtures only, in tmp_path: a source page with ZIP links, ZIPs
holding a CSV, reached by file:// URLs; the API is a stand-in. No
network, and no GLEIF file is committed.
"""
import io
import json
import subprocess
import sys
import urllib.error
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import audit_escalate  # noqa: E402
import check_gleif as cg  # noqa: E402

L1, L2, L3 = "969500HMVSZ0TCV65D58", "529900T8BM49AURSDO55", "5493001KJTIIGC8Y1R12"
REG = {"mics": [
    {"mic": "XAAA", "mic_type": "OPERATING", "lei": L1},
    {"mic": "XBBB", "mic_type": "OPERATING", "lei": L2},
    {"mic": "XSEG", "mic_type": "SEGMENT", "lei": L1},
    {"mic": "XNOL", "mic_type": "OPERATING", "lei": None},
]}


def make_zip(path, rows, header="LEI,MIC", name="lei-mic-20261214T000007.csv", extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(name, header + "\n" + "".join(f"{lei},{mic}\n" for lei, mic in rows))
        if extra:
            zf.writestr(extra, "x")
    path.write_bytes(buf.getvalue())
    return path


def make_site(tmp_path, rows, **zip_kw):
    """A source page linking an older and a newer ZIP; only the newer is right."""
    make_zip(tmp_path / "old.zip", [("WRONGLEI000000000000", "XAAA")])
    make_zip(tmp_path / "new.zip", rows, **zip_kw)
    page = tmp_path / "page.html"
    page.write_text('<html><a href="old.zip">LEI-MIC-20261116.zip</a> '
                    '<a class="x" href="new.zip"> LEI-MIC-20261214.zip </a></html>', encoding="utf-8")
    return page.as_uri()


def run(tmp_path, rows, status=False, status_get=None, **zip_kw):
    return cg.run(REG, make_site(tmp_path, rows, **zip_kw), with_status=status,
                  status_get=status_get, sleep=lambda s: None)


def test_the_newest_link_is_taken():
    html = '<a href="/a/1/download">LEI-MIC-20261012.zip</a><a href="/a/2/download">LEI-MIC-20261214.zip</a>'
    url, name, date = cg.newest_link(html, "https://www.gleif.org/en/page")
    assert (url, name, date) == ("https://www.gleif.org/a/2/download", "LEI-MIC-20261214.zip", "20261214")


def test_agreement(tmp_path):
    r = run(tmp_path, [(L1, "XAAA"), (L2, "XBBB")])
    assert (r["publication"], r["pairs"], r["disagree"], r["gleif_only_mic"], r["swift_only"]) == \
        ("2026-12-14", 2, [], [], 0)
    assert cg.exit_code(r) == 0


def test_disagree_different_lei_or_none(tmp_path):
    r = run(tmp_path, [(L3, "XAAA"), (L2, "XBBB"), (L1, "XNOL")])
    assert r["disagree"] == [{"mic": "XAAA", "gleif_lei": [L3], "iso10383_lei": L1},
                             {"mic": "XNOL", "gleif_lei": [L1], "iso10383_lei": None}]
    assert cg.exit_code(r) == 1
    # GLEIF's licence asks for a SWIFT notice on any copy of the Mapping
    # Table, in whole or in part: the printed report copies none of its values.
    out = cg.render(r)
    assert L3 not in out and "XAAA: iso10383 " + L1 + "; GLEIF's file pairs it with 1 other LEI(s)" in out


def test_gleif_only_mic_unknown_or_segment(tmp_path):
    r = run(tmp_path, [(L1, "XAAA"), (L2, "XBBB"), (L3, "XNEW"), (L1, "XSEG")])
    assert [(g["mic"], g["why"]) for g in r["gleif_only_mic"]] == [
        ("XNEW", "not in iso10383.json"), ("XSEG", "a segment in iso10383.json")]
    assert cg.exit_code(r) == 1
    assert L3 not in cg.render(r) and "XNEW: not in iso10383.json" in cg.render(r)


def test_swift_only_is_counted_not_failed(tmp_path):
    r = run(tmp_path, [(L1, "XAAA")])
    assert (r["swift_only"], r["swift_only_mics"]) == (1, ["XBBB"])
    assert cg.exit_code(r) == 0


@pytest.mark.parametrize("zip_kw,message", [
    ({"header": "MIC,LEI"}, "header ['MIC', 'LEI'], not ['LEI', 'MIC']"),
    ({"header": "LEI,MIC,EXTRA"}, "header ['LEI', 'MIC', 'EXTRA']"),
    ({"extra": "second.csv"}, "not one CSV"),
    ({"name": "lei-mic.txt"}, "not one CSV"),
])
def test_a_changed_format_is_unreadable(tmp_path, zip_kw, message):
    with pytest.raises(cg.Unreadable, match=message.replace("[", r"\[").replace("]", r"\]")):
        run(tmp_path, [(L1, "XAAA")], **zip_kw)


def test_no_link_or_not_a_zip_is_unreadable(tmp_path):
    page = tmp_path / "page.html"
    page.write_text("<html>nothing</html>")
    with pytest.raises(cg.Unreadable, match="no link named LEI-MIC-YYYYMMDD.zip"):
        cg.run(REG, page.as_uri(), with_status=False)
    (tmp_path / "new.zip").write_bytes(b"not a zip")
    page.write_text('<a href="new.zip">LEI-MIC-20261214.zip</a>')
    with pytest.raises(cg.Unreadable, match="not a ZIP"):
        cg.run(REG, page.as_uri(), with_status=False)
    with pytest.raises(cg.Unreadable):
        cg.run(REG, (tmp_path / "missing.html").as_uri(), with_status=False)


def api(records, seen=None):
    def get(url):
        if seen is not None:
            seen.append(url)
        return json.dumps({"data": [{"id": lei, "attributes": {"registration": {"status": reg},
                                                               "entity": {"status": ent}}}
                                    for lei, reg, ent in records]}).encode()
    return get


def test_status_findings(tmp_path):
    seen = []
    r = run(tmp_path, [(L1, "XAAA"), (L2, "XBBB")], status=True,
            status_get=api([(L1, "ISSUED", "ACTIVE"), (L2, "LAPSED", "ACTIVE")], seen))
    assert r["status_checked"] and r["status_leis"] == 2
    assert r["status_findings"] == [{"lei": L2, "registration": "LAPSED", "entity": "ACTIVE",
                                     "why": "registration LAPSED, entity ACTIVE"}]
    assert len(seen) == 1 and "filter%5Blei%5D=" in seen[0] and "page%5Bsize%5D=200" in seen[0]
    # Information only (ADR 0015, amendment of 2026-12-24): no issue for status alone.
    assert cg.exit_code(r) == 0
    assert "1 finding(s), information only" in cg.render(r) and L2 in cg.summary({**r, "exit": 0})


def test_an_lei_gleif_does_not_return_is_a_finding():
    found = cg.status_findings([L1, L2], {L1: {"registration": "ISSUED", "entity": "ACTIVE"}})
    assert found == [{"lei": L2, "registration": None, "entity": None, "why": "not returned by GLEIF"}]


def test_status_batches_of_200_paced(monkeypatch):
    seen, sleeps = [], []
    leis = [f"{i:018d}00" for i in range(450)]
    cg.lei_status(leis, get=api([], seen), sleep=sleeps.append)
    assert len(seen) == 3 and sleeps == [cg.STATUS_PAUSE, cg.STATUS_PAUSE]


def test_status_honours_429_once():
    calls, sleeps = [], []

    def get(url):
        calls.append(url)
        if len(calls) == 1:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", {"Retry-After": "7"}, None)
        return api([(L1, "ISSUED", "ACTIVE")])(url)
    assert cg.lei_status([L1], get=get, sleep=sleeps.append) == {L1: {"registration": "ISSUED", "entity": "ACTIVE"}}
    assert sleeps == [7.0] and len(calls) == 2


def test_an_unreachable_api_is_a_note_not_a_failure(tmp_path):
    def down(url):
        raise urllib.error.URLError("unreachable")
    r = run(tmp_path, [(L1, "XAAA"), (L2, "XBBB")], status=True, status_get=down)
    assert not r["status_checked"] and r["status_note"].startswith("not done: GLEIF's API could not be read")
    assert cg.exit_code(r) == 0


def test_escalation_reuses_audit_escalates_rule():
    assert cg.audit_escalate.issue_action is audit_escalate.issue_action
    green = {"exit": 0, "pairs": 2}
    assert cg.escalate(green, issue_open=True)[0]["action"] == "close"
    assert cg.escalate(green, issue_open=False)[0]["action"] == "none"
    d, body = cg.escalate({"error": "no link", "exit": 2}, issue_open=False, run_url="URL")
    assert d == {"title": "GLEIF cross-check", "failing": True, "action": "upsert"}
    assert "could not run: no link" in body and body.endswith("Run: URL\n")
    assert cg.escalate(None, issue_open=True)[0]["action"] == "upsert"
    assert cg.summary(None) == "GLEIF cross-check: no report.\n"
    assert cg.summary({"error": "no link", "exit": 2}) == "GLEIF cross-check: no report: no link.\n"


def test_cli_exit_codes(tmp_path):
    page = make_site(tmp_path, [(L3, "XAAA")])
    reg = tmp_path / "reg.json"
    reg.write_text(json.dumps(REG))
    cli = [sys.executable, str(TOOLS / "check_gleif.py"), "--registry", str(reg), "--no-status"]
    r = subprocess.run(cli + ["--source-page", page, "--json"], capture_output=True, text=True)
    assert r.returncode == 1 and json.loads(r.stdout)["disagree"][0]["mic"] == "XAAA"
    make_site(tmp_path, [(L1, "XAAA"), (L2, "XBBB")])
    r = subprocess.run(cli + ["--source-page", page], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.startswith("GLEIF publication 2026-12-14 (LEI-MIC-20261214.zip")
    r = subprocess.run(cli + ["--source-page", (tmp_path / "none.html").as_uri(), "--json"],
                       capture_output=True, text=True)
    assert r.returncode == 2 and json.loads(r.stdout)["exit"] == 2
