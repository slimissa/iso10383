"""check_readme_examples.py --write: the refresh rewrites the outputs it broke.

--write puts, in README.md, what each compared block prints, where the
check reads it. These tests run it in a copy of the repository: it is a
no-op on the clean tree, it restores altered outputs byte for byte (and
the check then passes with no further edit), it never changes a code
line or prose, and it refuses, writing nothing, when an output would not
be stable: two orders-5k runs that differ, an absolute path, a temporary
name, a timestamp or today's date.
"""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_readme_examples as cre  # noqa: E402

IGNORE = shutil.ignore_patterns(".git", ".venv", "venv", "node_modules", "target", "__pycache__",
                                ".pytest_cache", "raw", "*.pyc")

# One altered output per kind --write writes in the Python group.
ALTERATIONS = [
    ("print(len(reg.expired(since=\"2024-01-01\")))  # 97\n",
     "print(len(reg.expired(since=\"2024-01-01\")))  # 96\n"),                 # python, trailing
    ("# XSTO    36\n", "# XSTO    35\n"),                                       # python, lines below
    ("XTKS -> XJPX\n\n$ iso10383 segments", "XTKS -> XOSE\n\n$ iso10383 segments"),  # session
    ("-- PCDS|XTUP|2,", "-- PCDS|XTUP|3,"),                                     # sql rows
    ('"operating": 1606,', '"operating": 1605,'),                               # json
    ("5,000 of 5,000 orders found", "4,999 of 5,000 orders found"),             # orders-5k
]


def _tool(repo, *args):
    return subprocess.run([sys.executable, str(repo / "tools" / "check_readme_examples.py"), *args],
                          cwd=repo, capture_output=True, text=True, timeout=900)


def _code_fingerprint(text):
    """sha256 of every block's code, and every line outside block bodies."""
    blocks = cre.parse_blocks(text)
    lines, inside = text.splitlines(), set()
    for b in blocks:
        inside.update(range(b.line, b.line + len(b.text.splitlines())))
    code = [hashlib.sha256(cre.code_text(b.lang, b.text).encode()).hexdigest()
            for b in blocks if b.lang not in cre.OUTPUT_ONLY]
    prose = [line for i, line in enumerate(lines) if i not in inside]
    return [b.name for b in blocks], code, prose


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    dest = tmp_path_factory.mktemp("readme-write") / "repo"
    shutil.copytree(ROOT, dest, ignore=IGNORE, symlinks=True)
    return dest


@pytest.fixture(scope="module")
def clean_run(repo):
    before = (repo / "README.md").read_bytes()
    r = _tool(repo, "--write")
    return before, r, (repo / "README.md").read_bytes()


@pytest.fixture(scope="module")
def round_trip(repo, clean_run):
    readme = repo / "README.md"
    original = readme.read_text(encoding="utf-8")
    altered = original
    for old, new in ALTERATIONS:
        assert altered.count(old) == 1, old
        altered = altered.replace(old, new)
    readme.write_text(altered, encoding="utf-8")
    write = _tool(repo, "--write")
    written = readme.read_text(encoding="utf-8")
    check = _tool(repo)
    return original, altered, write, written, check


def test_write_on_the_clean_tree_changes_no_byte(clean_run):
    before, r, after = clean_run
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.rstrip().endswith("nothing to write: every compared output matches")
    assert after == before


def test_write_restores_every_altered_output(round_trip):
    original, altered, write, written, _ = round_trip
    assert altered != original
    assert write.returncode == 0, write.stdout + write.stderr
    assert written == original
    wrote = [line for line in write.stdout.splitlines() if line.startswith("write ")]
    assert len(wrote) == 6, write.stdout


def test_the_check_passes_after_write_with_no_further_edit(round_trip):
    *_, check = round_trip
    assert check.returncode == 0, check.stdout
    assert check.stdout.rstrip().endswith("README examples: all checks passed (0 group(s) skipped)")


def test_write_never_changes_code_or_prose(round_trip):
    original, altered, _, written, _ = round_trip
    assert _code_fingerprint(altered) == _code_fingerprint(original) == _code_fingerprint(written)


# --- Refusals: nothing is written -------------------------------------------

def test_orders_runs_that_differ_are_refused(monkeypatch):
    runs = iter([("out A\n", {"f": b"1"}), ("out B\n", {"f": b"1"})])
    monkeypatch.setattr(cre, "run_orders", lambda command: next(runs))
    cmd = cre.Block("bash", "cd examples/orders-5k && pip install -r requirements.txt\n"
                            "python3 generate_facts.py && python3 analyze.py\n", 1)
    with pytest.raises(cre.Refused, match="output differs between two runs"):
        cre.write_orders(cmd, cre.Block("text", "out A\n", 5))


def test_orders_files_that_differ_are_refused(monkeypatch):
    runs = iter([("out\n", {"f": b"1"}), ("out\n", {"f": b"2"})])
    monkeypatch.setattr(cre, "run_orders", lambda command: next(runs))
    cmd = cre.Block("bash", "pip install x\npython3 a.py && python3 b.py\n", 1)
    with pytest.raises(cre.Refused, match="generated files differ between two runs"):
        cre.write_orders(cmd, cre.Block("text", "out\n", 5))


@pytest.mark.parametrize("output,code,expect", [
    ("written to /tmp/x/data.parquet\n", "", ["absolute path /tmp/x/data.parquet"]),
    ("registry not found: /nonexistent.json\n", "iso10383 --registry /nonexistent.json info", []),
    ("see https://www.iso20022.org/sites/default/files/x.csv\n", "", []),
    ("file tmpab12cd34ef\n", "", ["temporary name tmpab12cd34ef"]),
    ("built 2026-12-23T10:41:07Z\n", "", ["timestamp 2026-12-23T10:41"]),
    ("as of 2026-12-23\n", "", ["today's date 2026-12-23"]),
    ("since 2026-12-23\n", "--since 2026-12-23", []),
])
def test_leaks(output, code, expect):
    # Both dates injected: a refresh sets meta.source_snapshot to the run date,
    # so reading iso10383.json here made this case pass or fail with the day
    # (refresh run 51407471965, 2026-12-23).
    assert cre.leaks(output, code, today={"2026-12-23"}, allowed=set()) == expect


def test_todays_date_is_allowed_when_it_is_the_snapshot_date(monkeypatch):
    # On refresh day the snapshot date is today.
    assert cre.leaks("registry snapshot 2027-01-15\n", "", today={"2027-01-15"},
                     allowed={"2027-01-15"}) == []
    # By default the allowed dates are iso10383.json's meta dates ...
    monkeypatch.setattr(cre, "registry_dates", lambda: {"2027-01-15"})
    assert cre.leaks("registry snapshot 2027-01-15\n", "", today={"2027-01-15"}) == []
    # ... and an explicit set replaces them: the failing case of refresh run
    # 51407471965, where the tree's snapshot date was the date tested.
    monkeypatch.setattr(cre, "registry_dates", lambda: {"2026-12-23"})
    assert cre.leaks("as of 2026-12-23\n", "", today={"2026-12-23"}, allowed=set()) == [
        "today's date 2026-12-23"]


def test_a_refusal_writes_nothing(tmp_path, monkeypatch, capsys):
    readme = tmp_path / "README.md"
    readme.write_text("x\n```python\nprint(1)  # 1\n```\n", encoding="utf-8")
    block = cre.parse_blocks(readme.read_text(encoding="utf-8"))[0]

    def refuse():
        raise cre.Refused("not stable")
    monkeypatch.setattr(cre, "README", readme)
    monkeypatch.setattr(cre, "writes_for", lambda group, blocks: [
        ("first", lambda: [(block, "print(1)  # 2\n")]), ("second", refuse)])
    assert cre.write(["python"], False, [block]) == 1
    assert "nothing written: 1 refused, 0 skipped" in capsys.readouterr().out
    assert readme.read_text(encoding="utf-8") == "x\n```python\nprint(1)  # 1\n```\n"


def test_a_skipped_group_fails_under_strict_and_writes_nothing(monkeypatch, capsys):
    monkeypatch.setattr(cre, "missing_toolchain", lambda group: "node not on PATH")
    assert cre.write(["js"], True, []) == 1
    assert cre.write(["js"], False, []) == 0
    out = capsys.readouterr().out
    assert "SKIP js: node not on PATH (--strict: a skip fails)" in out


# --- Rendering, through the parser the check uses ----------------------------

def test_render_keeps_each_form_and_column():
    text = ("x = 1\n"
            "print(x)      # 1\n"
            "print(df)\n"
            "# a\n"
            "# b\n"
            "print(y)  # first\n"
            "# second\n")
    new = cre.render_sites(text, "#", [["2"], ["c", "", " d"], ["one"]])
    assert new == ("x = 1\n"
                   "print(x)      # 2\n"
                   "print(df)\n"
                   "# c\n"
                   "#\n"
                   "#  d\n"
                   "print(y)  # one\n")
    assert cre.expected_prints(new, "#") == [["2"], ["c", "", " d"], ["one"]]


def test_render_leaves_a_site_without_output_alone():
    text = 'println!("{}", a);\nprintln!("{:?}", b);  // Some("X")\n'
    assert cre.render_sites(text, "//", [None, ['Some("Y")']]) == \
        'println!("{}", a);\nprintln!("{:?}", b);  // Some("Y")\n'


def test_a_one_line_comment_cannot_take_two_lines():
    with pytest.raises(cre.Refused, match="2 lines for a one-line `//` comment"):
        cre.render_sites("console.log(a);  // 1\n", "//", [["1", "2"]])


def test_js_go_rust_lines_are_written_in_their_comments():
    js = cre.Block("javascript", "console.log(a);  // 9\nconsole.log(b);  // XJPX\n", 1)
    [(block, new)] = cre._write_lines(js, "10\nXJPX\n")
    assert new == "console.log(a);  // 10\nconsole.log(b);  // XJPX\n"
    assert cre._write_lines(js, "9\nXJPX\n") == []
    with pytest.raises(cre.Refused, match="1 lines printed, 2 print calls"):
        cre._write_lines(js, "9\n")


def test_the_version_placeholder_stays_while_it_holds(monkeypatch):
    block = cre.Block("python", "print(meta[b'iso10383.version'])\n"
                                "# the contents of VERSION, as bytes\n", 1)
    value = repr(cre.version().encode())
    monkeypatch.setattr(cre, "run_python_chain",
                        lambda chain: [{"stdout": value + "\n", "calls": [value + "\n"]}])
    assert cre.write_python_chain([block]) == []
    monkeypatch.setattr(cre, "run_python_chain",
                        lambda chain: [{"stdout": "b'0.0.1'\n", "calls": ["b'0.0.1'\n"]}])
    with pytest.raises(cre.Refused, match="the placeholder no longer describes the output"):
        cre.write_python_chain([block])


def test_output_that_is_not_from_print_is_refused(monkeypatch):
    block = cre.Block("python", "print(1)  # 1\n", 1)
    monkeypatch.setattr(cre, "run_python_chain",
                        lambda chain: [{"stdout": "noise\n1\n", "calls": ["1\n"]}])
    with pytest.raises(cre.Refused, match="outside print"):
        cre.write_python_chain([block])
