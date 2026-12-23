"""The README's code examples run and print what the README says.

tools/check_readme_examples.py does the work; these tests run its Python
group (every block that needs only Python), check that every fenced
block is either run or listed with a reason, and show that each kind of
comparison fails when the README text is wrong. The JavaScript, Go and
Rust quickstarts run in the check-cross-language job
(`--lang js --lang go --lang rust --strict`); here only the skip rule
and the program each one is turned into are tested.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_readme_examples as cre  # noqa: E402

BLOCKS = cre.parse_blocks(cre.README.read_text(encoding="utf-8"))
BY_KIND = {}
for _b in BLOCKS:
    BY_KIND.setdefault(cre.PLAN.get(_b.name, ("?", ""))[0], []).append(_b)


def _one(kind):
    assert len(BY_KIND.get(kind, [])) == 1, kind
    return BY_KIND[kind][0]


def _mutate(block, old, new):
    assert block.text.count(old) == 1, (block.name, old)
    return cre.Block(block.lang, block.text.replace(old, new), block.line)


# --- Every block is run or listed ------------------------------------------

def test_every_readme_block_is_run_or_listed():
    assert cre.plan_problems(BLOCKS) == []


def test_a_new_block_that_is_neither_run_nor_listed_fails():
    extra = cre.Block("bash", "echo new example\n", 9999)
    problems = cre.plan_problems(BLOCKS + [extra])
    assert problems == [f"README.md:9999: {extra.name} is neither run nor listed "
                        "in tools/check_readme_examples.py PLAN"]


def test_a_plan_entry_for_a_removed_block_fails():
    problems = cre.plan_problems(BLOCKS[1:])
    assert problems == [f"PLAN names {BLOCKS[0].name}, which is no longer a block in README.md"]


def test_blocks_are_named_by_language_and_the_hash_of_their_code():
    b = cre.parse_blocks("text\n```sql\nSELECT 1;\n-- 1\n```\n\n```\nplain\n```\n")
    assert [(x.lang, x.line, x.text) for x in b] == [("sql", 2, "SELECT 1;\n-- 1\n"), ("plain", 7, "plain\n")]
    import hashlib
    assert b[0].name == "sql-" + hashlib.sha256(b"SELECT 1;\n-- 1\n").hexdigest()[:8]
    assert cre.Block("sql", "SELECT 2;\n", 2).name != b[0].name
    # The output the check compares is not part of the name, so --write
    # can rewrite it without renaming the block.
    assert cre.Block("sql", "SELECT 1;\n-- A|1, B|2\n", 2).name == cre.Block("sql", "SELECT 1;\n-- C|3\n", 2).name
    assert cre.Block("python", "print(1)  # 1\n", 1).name == cre.Block("python", "print(1)  # 2\n", 1).name
    assert cre.Block("python", "print(1)  # 1\n", 1).name != cre.Block("python", "print(2)  # 1\n", 1).name
    assert cre.Block("bash", "$ a\nout\n", 1).name == cre.Block("bash", "$ a\nother\n", 1).name


def test_output_only_blocks_are_named_by_language_and_ordinal():
    b = cre.parse_blocks("```json\n{}\n```\n```text\nx\n```\n```json\n[]\n```\n")
    assert [x.name for x in b] == ["json-1", "text-1", "json-2"]


def test_an_unclosed_fence_is_an_error():
    with pytest.raises(ValueError, match="README.md:2: fence is never closed"):
        cre.parse_blocks("x\n```bash\necho\n")


@pytest.mark.parametrize("marker", [
    "git clone https://github.com/slimissa/iso10383.git",   # clone
    "curl -O https://raw.githubusercontent.com/",          # download
    "pip install -e wrappers/python",                      # install
    "cp iso10383.json /tmp/iso10383.old.json",             # refresh
    "bash scripts/release.sh <version> --dry-run",         # release
])
def test_install_clone_download_release_blocks_are_listed_with_a_reason(marker):
    hits = [b for b in BLOCKS if b.text.startswith(marker)]
    assert len(hits) == 1, marker
    kind, reason = cre.PLAN[hits[0].name]
    assert kind == "skip" and reason


def test_every_listed_block_has_a_reason():
    assert all(note.strip() for kind, note in cre.PLAN.values())


def test_the_orders_install_line_is_not_run():
    cmd = _one("orders-5k-command")
    assert cre.orders_command(cmd) == "python3 generate_facts.py && python3 analyze.py"


# --- The Python group runs --------------------------------------------------

CHAINS = cre.python_chain(BLOCKS)


@pytest.mark.parametrize("chain", CHAINS, ids=[" + ".join(b.name for b in c) for c in CHAINS])
def test_python_examples_print_what_the_readme_says(chain):
    cre.check_python_chain(chain)


def test_the_worked_example_part_two_runs_after_part_one():
    chained = [c for c in CHAINS if len(c) > 1]
    assert len(chained) == 1 and len(chained[0]) == 2
    first, second = chained[0]
    assert cre.PLAN[second.name][1].startswith(f"after:{first.name};")
    assert "df = pd.read_parquet" in first.text and "df = " not in second.text


def test_the_cli_session_matches_exactly():
    cre.check_session(_one("session"))


@pytest.mark.parametrize("block", BY_KIND["sql"], ids=lambda b: b.name)
def test_sql_examples_return_rows(block):
    cre.check_sql(block)


@pytest.mark.parametrize("block", BY_KIND["json"], ids=lambda b: b.name)
def test_json_examples_equal_the_registry(block):
    cre.check_json(block)


@pytest.mark.parametrize("block", BY_KIND["shell"] + BY_KIND["shell-expect"], ids=lambda b: b.name)
def test_shell_examples_run(block):
    cre.check_shell(block, cre.EXPECT.get(block.name))


@pytest.fixture(scope="module")
def orders_runs():
    """Two runs of the README's orders-5k command, each in its own copy."""
    command = cre.orders_command(_one("orders-5k-command"))
    return cre.run_orders(command), cre.run_orders(command)


def test_orders_5k_output_is_stable_and_matches_the_readme(orders_runs):
    cre.compare_orders(_one("orders-5k-output"), *orders_runs)


def test_orders_5k_runs_differ_would_fail(orders_runs):
    (out, files), run2 = orders_runs
    with pytest.raises(cre.CheckFailed, match="output differs between two runs"):
        cre.compare_orders(_one("orders-5k-output"), (out + "x", files), run2)
    changed = dict(files, **{next(iter(files)): b"other"})
    with pytest.raises(cre.CheckFailed, match="generated files differ between two runs"):
        cre.compare_orders(_one("orders-5k-output"), (out, changed), run2)


# --- Each comparison fails on a wrong README --------------------------------

def test_a_wrong_python_comment_fails():
    quick = next(b for b in BLOCKS if b.text.startswith("from iso10383 import MICRegistry"))
    bad = _mutate(quick, "# 97", "# 98")
    with pytest.raises(cre.CheckFailed, match="output differs"):
        cre.check_python_chain([bad])


def test_a_print_without_an_expectation_fails():
    with pytest.raises(cre.CheckFailed, match="a print has no expected output"):
        cre.python_expected(cre.Block("python", "print(1)\n", 1))


def test_a_wrong_session_line_fails():
    bad = _mutate(_one("session"), "XTKS -> XJPX\n", "XTKS -> XOSE\n")
    with pytest.raises(cre.CheckFailed, match=r"`\$ iso10383 parent XTKS` differs"):
        cre.check_session(bad)


def test_a_wrong_sql_row_fails():
    block = next(b for b in BY_KIND["sql"] if "WITH RECURSIVE" in b.text)
    with pytest.raises(cre.CheckFailed, match="output differs"):
        cre.check_sql(_mutate(block, "EXPA|XMIL|2", "EXPA|XMIL|3"))


def test_a_query_without_rows_fails():
    block = next(b for b in BY_KIND["sql"] if "'XJPX'" in b.text)
    with pytest.raises(cre.CheckFailed, match="no rows"):
        cre.check_sql(_mutate(block, "'XJPX'", "'ZZZZ'"))


def test_a_wrong_json_value_fails():
    block = next(b for b in BY_KIND["json"] if '"mic": "XNYS"' in b.text)
    with pytest.raises(cre.CheckFailed, match="acronym"):
        cre.check_json(_mutate(block, '"acronym": "NYSE"', '"acronym": "NYX"'))


def test_a_wrong_orders_line_fails(orders_runs):
    out = _one("orders-5k-output")
    bad = _mutate(out, "5,000 of 5,000 orders", "4,999 of 5,000 orders")
    with pytest.raises(cre.CheckFailed, match="output differs"):
        cre.compare_orders(bad, *orders_runs)


def test_orders_comparison_keeps_the_final_empty_line(orders_runs):
    out = _one("orders-5k-output")
    assert out.text.endswith("rewritten\n\n")
    bad = cre.Block(out.lang, out.text[:-1], out.line)  # drop the empty line
    with pytest.raises(cre.CheckFailed, match="output differs"):
        cre.compare_orders(bad, *orders_runs)


# --- JavaScript, Go, Rust: the programs and the skip rule ------------------

def test_go_quickstart_becomes_a_main_package():
    gomod, main = cre.go_program(_one("go"))
    assert gomod.startswith("module readmequickstart\n\ngo 1.21\n\n")
    assert "require github.com/slimissa/iso10383/wrappers/go v0.0.0\n" in gomod
    assert f"=> {ROOT / 'wrappers' / 'go'}\n" in gomod
    assert main.startswith("package main\n\nimport (\n")
    assert "\nfunc main() {\n\treg, _ := iso10383.LoadRegistry()\n" in main
    assert main.endswith("}\n")


def test_rust_and_js_quickstarts_have_their_expected_lines():
    assert cre._expected_lines(_one("rust")) == [None, 'Some("XJPX")']
    assert cre._expected_lines(_one("javascript")) == ["OPERATING US", "XJPX", "9"]
    assert cre._expected_lines(_one("go")) == ["OPERATING US", "XJPX"]


def test_a_wrong_line_count_or_value_fails():
    js = _one("javascript")
    with pytest.raises(cre.CheckFailed, match="2 lines printed, 3 print calls"):
        cre._compare_lines(js, "OPERATING US\nXJPX\n")
    with pytest.raises(cre.CheckFailed, match="line 3: README '9', actual '8'"):
        cre._compare_lines(js, "OPERATING US\nXJPX\n8\n")


def _tool(args, path):
    env = dict(os.environ, PATH=path)
    return subprocess.run([sys.executable, str(TOOLS / "check_readme_examples.py"), *args],
                          cwd=ROOT, env=env, capture_output=True, text=True)


@pytest.mark.parametrize("lang,toolchain", [("js", "node"), ("go", "go"), ("rust", "cargo")])
def test_a_missing_toolchain_is_a_skip_and_fails_under_strict(tmp_path, lang, toolchain):
    r = _tool(["--lang", lang], str(tmp_path))
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"SKIP {lang}: {toolchain} not on PATH\n" in r.stdout
    r = _tool(["--lang", lang, "--strict"], str(tmp_path))
    assert r.returncode == 1
    assert f"SKIP {lang}: {toolchain} not on PATH (--strict: a skip fails)\n" in r.stdout
    assert r.stdout.rstrip().endswith("0 failed, 1 skipped")


def test_the_rust_quickstart_builds_locked_on_the_committed_lock():
    assert "--locked" in cre.RUST_RUN
    lock = (ROOT / "wrappers" / "rust" / "Cargo.lock").read_text(encoding="utf-8")
    scratch = cre.scratch_lock(lock)
    names = [line.split('"')[1] for line in scratch.splitlines() if line.startswith("name = ")]
    assert names == sorted(names) and "readme-quickstart" in names
    # Every committed entry is kept byte for byte.
    entry = 'name = "readme-quickstart"\nversion = "0.0.0"\ndependencies = [\n "iso10383-registry",\n]\n'
    assert scratch.replace("[[package]]\n" + entry + "\n", "") == lock
