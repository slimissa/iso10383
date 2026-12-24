"""tools/check_lei.py: ISO 17442-1 format and ISO 7064 MOD 97-10 check digits."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_lei as cl  # noqa: E402

GOOD = "969500HMVSZ0TCV65D58"          # Euronext London Limited, from SWIFT's file
BAD_DIGITS = GOOD[:-2] + "59"


def reg(*pairs):
    return {"mics": [{"mic": m, "lei": lei} for m, lei in pairs]}


def test_the_algorithm_on_a_published_lei():
    assert cl.mod97(GOOD) == 1 and cl.lei_problem(GOOD) is None


@pytest.mark.parametrize("lei,problem", [
    (BAD_DIGITS, "check digits"),
    (GOOD.lower(), "format"),
    (GOOD[:-1], "format"),
    (GOOD + "0", "format"),
    (GOOD[:17] + "-" + GOOD[18:], "format"),
    (GOOD[:18] + "A8", "format"),               # check digits must be digits
])
def test_invalid_leis(lei, problem):
    assert cl.lei_problem(lei).startswith(problem)


def test_null_is_skipped_and_valid_passes():
    r = cl.check(reg(("XAAA", GOOD), ("XBBB", None)), [])
    assert r == {"checked": 1, "failures": [], "excepted": [], "stale": []}


def test_a_failure_is_reported_never_corrected():
    registry = reg(("XAAA", BAD_DIGITS))
    before = json.dumps(registry)
    r = cl.check(registry, [])
    assert r["failures"] == [{"mic": "XAAA", "lei": BAD_DIGITS,
                              "problem": "check digits: MOD 97-10 remainder 2, not 1"}]
    assert json.dumps(registry) == before


def test_a_live_exception_accepts_the_failure():
    exc = [{"mic": "XAAA", "lei": BAD_DIGITS, "date": "2027-01-15", "evidence": "row as published"}]
    r = cl.check(reg(("XAAA", BAD_DIGITS)), exc)
    assert r["failures"] == [] and r["stale"] == [] and len(r["excepted"]) == 1


@pytest.mark.parametrize("registry,why", [
    (reg(("XBBB", GOOD)), "the MIC is no longer in iso10383.json"),
    (reg(("XAAA", GOOD)), "the MIC now carries"),
])
def test_stale_exception_mic_gone_or_lei_changed(registry, why):
    exc = [{"mic": "XAAA", "lei": BAD_DIGITS, "date": "2027-01-15", "evidence": "row"}]
    (s,) = cl.check(registry, exc)["stale"]
    assert s["why"].startswith(why)


def test_stale_exception_whose_lei_now_passes():
    exc = [{"mic": "XAAA", "lei": GOOD, "date": "2027-01-15", "evidence": "row"}]
    (s,) = cl.check(reg(("XAAA", GOOD)), exc)["stale"]
    assert s["why"] == "the LEI now passes both checks"


def test_the_exceptions_list_is_empty_and_well_formed():
    assert cl.EXCEPTIONS == []
    for e in cl.EXCEPTIONS:
        assert set(e) == {"mic", "lei", "date", "evidence"}


def _run(*args):
    return subprocess.run([sys.executable, str(TOOLS / "check_lei.py"), *args],
                          capture_output=True, text=True)


def test_the_committed_data_passes():
    r = _run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.startswith("OK: ") and "LEIs, every one valid" in r.stdout


def test_cli_exit_codes(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(reg(("XAAA", BAD_DIGITS))))
    r = _run("--registry", str(bad))
    assert r.returncode == 1 and r.stdout.startswith(f"FAIL XAAA: LEI {BAD_DIGITS}: check digits")
    j = json.loads(_run("--registry", str(bad), "--json").stdout)
    assert j["exit"] == 1 and j["failures"][0]["mic"] == "XAAA"
    assert _run("--registry", str(tmp_path / "missing.json")).returncode == 2
    (tmp_path / "broken.json").write_text("{")
    assert _run("--registry", str(tmp_path / "broken.json")).returncode == 2
