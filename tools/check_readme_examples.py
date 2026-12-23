#!/usr/bin/env python3
"""Run the code examples in README.md and compare what they print.

Every fenced block in README.md is found by parsing (an opening line
of three backticks and a language, a closing line of three backticks)
and named `<language>-<hash>`, where <hash> is the first 8 hex digits
of the SHA-256 of the block's text. PLAN below lists every block by
that name: how it is checked, or why it is not run. A block that is
not in PLAN, or a name in PLAN that is no longer in the README, fails.
Editing a block changes its name, so PLAN is updated with it.

What "checked" means, per kind:

  python         Run with wrappers/python/src on PYTHONPATH, from the
                 repository root. A `print(...)  # text` line expects
                 `text`; `# ` lines right after a print (no blank line
                 between) expect the print's further lines. Every print
                 carries an expectation, and stdout must equal them all.
                 A block that continues another (`after`) runs in the
                 same interpreter, after it: the chaining is in PLAN.
  session        `$ command` lines run in bash, where `iso10383` is
                 `python3 tools/iso10383_cli.py`. stdout and stderr,
                 merged as a terminal shows them, must equal the lines
                 under the command up to the next blank line.
  sql            Every statement runs on iso10383.sqlite.sql loaded
                 into an in-memory SQLite database and returns at least
                 one row. `-- A|B|C, ...` lines after the last statement
                 are its expected rows, compared exactly.
  json           The block parses. A MIC record's every key equals the
                 registry entry's; the meta block's every key equals
                 iso10383.json's meta (`<the contents of VERSION>` is
                 VERSION, and `"mics"` is a placeholder).
  shell          The block runs in bash with `set -e` and exits 0.
  shell-expect   As shell, and stdout equals PLAN's expected lines.
  orders-5k      The README's second command line runs in a temporary
                 copy of examples/orders-5k (with iso10383.json and
                 iso10383.parquet beside it, as in the repository), twice.
                 analyze.py's stdout must be byte-identical across the
                 runs, and equal to the text block's lines, each ending
                 in a newline (analyze.py ends with an empty line, and
                 so does the block).
                 generate_facts.py prints the path it wrote to, which
                 is a temporary directory, so its line is not compared.
  javascript     Run with `node -` from the repository root; every
                 `console.log(...)  // text` line expects `text`.
  rust           The toml block is the [dependencies] of a scratch
                 crate (its path made absolute), the rust block its
                 main.rs, run with `cargo run --locked --quiet` on the
                 committed Cargo.lock plus the crate's own entry. Each println
                 prints one line; a `// text` comment is its expected
                 line, a println without one is not compared.
  go             The `// go.mod:` comment lines are the scratch
                 module's go.mod (the replace path made absolute); the
                 import block and the statements become `package main`
                 with the statements inside `func main()`. Expected
                 lines as for javascript.

Groups (--lang): python (every kind that needs only Python), js, go,
rust. A group whose toolchain (node, go, cargo) is not on PATH is
skipped with its reason; under --strict a skip is a failure.

    python3 tools/check_readme_examples.py [--lang L ...] [--strict]
    python3 tools/check_readme_examples.py --list

Exit codes: 0 every check passed; 1 a check failed, a block is
unplanned or stale, or (with --strict) a group was skipped.
"""

from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"

FENCE_OPEN = re.compile(r"```([A-Za-z0-9_+-]*)[ \t]*")
FENCE_CLOSE = re.compile(r"```[ \t]*")


@dataclass(frozen=True)
class Block:
    lang: str
    text: str   # the lines between the fences, each ending in "\n"
    line: int   # 1-based line of the opening fence

    @property
    def name(self) -> str:
        digest = hashlib.sha256(self.text.encode("utf-8")).hexdigest()[:8]
        return f"{self.lang}-{digest}"


def parse_blocks(text: str) -> list[Block]:
    """Every fenced block, in order. An unclosed fence is an error."""
    lines = text.splitlines()
    blocks, i = [], 0
    while i < len(lines):
        m = FENCE_OPEN.fullmatch(lines[i])
        if not m:
            i += 1
            continue
        j = i + 1
        while j < len(lines) and not FENCE_CLOSE.fullmatch(lines[j]):
            j += 1
        if j == len(lines):
            raise ValueError(f"README.md:{i + 1}: fence is never closed")
        body = "".join(line + "\n" for line in lines[i + 1:j])
        blocks.append(Block(m.group(1) or "plain", body, i + 1))
        i = j + 1
    return blocks


# --- The plan ---------------------------------------------------------------
#
# name -> (kind, note). A kind of "skip" means the block is not run, and
# the note is the reason. For other kinds the note says what is compared.
# "after:<name>" in a python note chains the block to an earlier one.

PLAN: dict[str, tuple[str, str]] = {
    # Section 3, getting the data.
    "bash-bd9e6c78": ("skip", "install: clones the repository from GitHub (network)"),
    "bash-7e8d812d": ("skip", "download: fetches release files with curl (network)"),
    "bash-9c8641c5": ("skip", "install: pip install of the Python wrapper"),
    "python-29cc77fa": ("python", "the Python quickstart"),
    "javascript-5ad146a4": ("javascript", "the JavaScript quickstart"),
    "toml-c87704a3": ("rust-manifest", "the scratch crate's [dependencies], for the Rust quickstart"),
    "rust-c94e4de4": ("rust", "the Rust quickstart"),
    "go-97219288": ("go", "the Go quickstart"),
    "bash-1f6cf42b": ("skip", "install: loads the dumps into PostgreSQL, MySQL and the sqlite3 "
                      "CLI, none of which CI has; the sql blocks load iso10383.sqlite.sql"),
    "python-7beabf9a": ("python", "reads iso10383.parquet with pandas; prints nothing"),
    "bash-e59c610e": ("shell", "two CLI calls"),
    "bash-34951571": ("skip", "release: make targets that rewrite the exports and build "
                      "packages; CI runs each step (check-exports, the wheel build)"),
    # Section 6, the registry file.
    "json-bf2b6c5f": ("json", "the meta object against iso10383.json"),
    "json-0f0bdaef": ("json", "the XNYS record against iso10383.json"),
    "json-30a74acd": ("json", "the XTKS record against iso10383.json"),
    "json-58a7be4f": ("json", "the XJAS record, keys shown, against iso10383.json"),
    # Section 7 and 8, the hierarchy and the flat exports.
    "python-3cb2de67": ("python", "the root of every MIC, with pandas"),
    "sql-e54ca0c6": ("sql", "chains of two hops or more; the eight rows are compared"),
    "sql-cd812fe6": ("sql", "two queries, each returns rows"),
    "python-1488d9dc": ("python", "the CSV export's shape, with pandas"),
    "python-7cb866d4": ("python", "the Parquet metadata, with pyarrow"),
    # Section 9 and 10, the CLI and the worked example.
    "bash-d1280597": ("session", "the CLI session, compared exactly"),
    "python-6c7b79a8": ("python", "the worked example, part 1"),
    "python-c050ffec": ("python", "after:python-6c7b79a8; the worked example, part 2, uses its df"),
    "bash-997193d8": ("orders-5k-command", "its second line runs (the orders-5k check); the "
                      "first line's pip install is not run (install)"),
    "text-e1223cd4": ("orders-5k-output", "analyze.py's stdout, compared exactly"),
    "bash-9c4190ab": ("skip", "a cookbook of separate commands with the `iso10383` entry point, "
                      "a `$MIC` placeholder and xargs; the session block runs the same "
                      "subcommands and compares their output"),
    # Section 12 to 15, checks, refresh and release.
    "bash-7b970233": ("skip", "runs every wrapper suite: that is the check-cross-language job"),
    "bash-cdbc26ef": ("shell", "validate.py with each flag shown"),
    "bash-af6ac6b6": ("skip", "refresh: downloads the SWIFT file and rewrites the registry (network)"),
    "bash-4b69febb": ("skip", "placeholder: raw/MIC_YYYYMMDD.csv names a cached raw file"),
    "bash-98019c16": ("skip", "release: release.sh with a <version> placeholder"),
    "bash-313d05ba": ("shell-expect", "registry_release.json's tag and a file hash"),
    "text-6310b668": ("skip", "a directory overview, not a command or its output"),
}

# Expected stdout for shell-expect blocks. "<version>" is VERSION.
EXPECT = {
    "bash-313d05ba": ["v<version> None", "True"],
}

GROUP_OF_KIND = {
    "python": "python", "session": "python", "sql": "python", "json": "python",
    "shell": "python", "shell-expect": "python", "orders-5k-command": "python",
    "orders-5k-output": "python",
    "javascript": "js", "rust": "rust", "rust-manifest": "rust", "go": "go",
    "skip": None,
}
TOOLCHAIN = {"js": ["node"], "go": ["go"], "rust": ["cargo"]}


class CheckFailed(Exception):
    pass


def version() -> str:
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def plan_problems(blocks: list[Block], plan: dict = PLAN) -> list[str]:
    """Blocks that are not in the plan, and plan names that are gone."""
    names = [b.name for b in blocks]
    out = [f"README.md:{b.line}: {b.name} is neither run nor listed in "
           f"tools/check_readme_examples.py PLAN" for b in blocks if b.name not in plan]
    out += [f"PLAN names {n}, which is no longer a block in README.md"
            for n in plan if n not in names]
    out += [f"PLAN gives {n} the unknown kind {k!r}" for n, (k, _) in plan.items()
            if k not in GROUP_OF_KIND]
    return out


def _diff(want: str, got: str) -> str:
    import difflib
    lines = difflib.unified_diff(want.splitlines(), got.splitlines(),
                                 "README", "actual", lineterm="", n=1)
    return "\n".join(list(lines)[:40])


def _compare(block: Block, want: str, got: str) -> None:
    if want != got:
        raise CheckFailed(f"README.md:{block.line} {block.name}: output differs\n"
                          + _diff(want, got))


def _run(cmd, *, cwd=ROOT, env=None, stdin=None, timeout=600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env=env, input=stdin, capture_output=True,
                          text=True, timeout=timeout)


# --- python -----------------------------------------------------------------

PRINT_COMMENT = re.compile(r"^(print|console\.log|println!|fmt\.Println)\(.*\)[;]?\s{2,}(#|//)\s?(.*)$")


def expected_prints(text: str, comment: str) -> list[list[str] | None]:
    """One entry per print line: its expected lines, or None."""
    lines = text.splitlines()
    out, i = [], 0
    starts = ("print(",) if comment == "#" else ("console.log(", "println!(", "fmt.Println(")
    while i < len(lines):
        s = lines[i].strip()
        if not s.startswith(starts):
            i += 1
            continue
        # A call may span lines: it ends where its parentheses balance.
        j, depth = i, 0
        while True:
            code = lines[j].split("  #")[0].split("  //")[0]
            depth += code.count("(") - code.count(")")
            j += 1
            if depth <= 0 or j == len(lines):
                break
        m = PRINT_COMMENT.match(s if j == i + 1 else s.split("(")[0] + "(" + lines[j - 1].strip())
        want = [m.group(3)] if m else []
        if comment == "#":
            while j < len(lines) and lines[j].startswith("#"):
                want.append(lines[j][2:] if lines[j].startswith("# ") else lines[j][1:])
                j += 1
        out.append(want or None)
        i = j
    return out


SUBSTITUTE = {"the contents of VERSION, as bytes": lambda: repr(version().encode("utf-8"))}


def python_expected(block: Block) -> str:
    groups = expected_prints(block.text, "#")
    if any(g is None for g in groups):
        raise CheckFailed(f"README.md:{block.line} {block.name}: a print has no expected output")
    lines = []
    for g in groups:
        lines += [SUBSTITUTE[x]() if x in SUBSTITUTE else x for x in g]
    return "".join(line + "\n" for line in lines)


DRIVER = r"""
import contextlib, io, json, sys
ns = {"__name__": "__main__"}
outs = []
for label, src in json.loads(sys.stdin.read()):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(src, label, "exec"), ns)
    outs.append(buf.getvalue())
sys.stdout.write(json.dumps(outs))
"""


def python_chain(blocks: list[Block], plan: dict = PLAN) -> list[list[Block]]:
    """Python blocks grouped into chains, each in README order."""
    by_name = {b.name: b for b in blocks}
    chains: dict[str, list[Block]] = {}
    for b in blocks:
        kind, note = plan.get(b.name, ("", ""))
        if kind != "python":
            continue
        m = re.match(r"after:(\S+?);", note)
        head = m.group(1) if m else b.name
        while head in by_name and re.match(r"after:(\S+?);", plan[head][1]):
            head = re.match(r"after:(\S+?);", plan[head][1]).group(1)
        chains.setdefault(head, []).append(b)
    return list(chains.values())


def check_python_chain(chain: list[Block]) -> None:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "wrappers" / "python" / "src"),
               PYTHONDONTWRITEBYTECODE="1")
    payload = json.dumps([[f"README.md:{b.line}", b.text] for b in chain])
    r = _run([sys.executable, "-c", DRIVER], env=env, stdin=payload)
    if r.returncode != 0:
        raise CheckFailed(f"README.md:{chain[0].line} {chain[0].name}: raised\n{r.stderr[-2000:]}")
    for b, got in zip(chain, json.loads(r.stdout)):
        _compare(b, python_expected(b), got)


# --- session, shell ---------------------------------------------------------

def session_steps(text: str) -> list[tuple[str, str]]:
    """(command, expected output) for every `$ ` line."""
    steps, cur, out = [], None, []
    for line in text.splitlines() + [""]:
        if line.startswith("$ "):
            cur, out = line[2:], []
        elif cur is not None and line == "":
            steps.append((cur, "".join(x + "\n" for x in out)))
            cur = None
        elif cur is not None:
            out.append(line)
    return steps


CLI_FUNCTION = 'iso10383() { "$PY" tools/iso10383_cli.py "$@"; }\n'


_BIN_DIR: list[Path] = []


def _python3_dir() -> Path:
    """A directory whose `python3` is this interpreter (made once, removed at exit)."""
    if not _BIN_DIR:
        bin_dir = Path(tempfile.mkdtemp(prefix="readme-py-"))
        atexit.register(shutil.rmtree, bin_dir, True)
        # A wrapper, not a symlink: a symlink outside a venv loses the venv.
        wrapper = bin_dir / "python3"
        wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        wrapper.chmod(0o755)
        _BIN_DIR.append(bin_dir)
    return _BIN_DIR[0]


def _bash_env() -> dict:
    env = dict(os.environ, PY=sys.executable, LC_ALL="C.UTF-8", LANG="C.UTF-8",
               PYTHONDONTWRITEBYTECODE="1")
    bin_dir = _python3_dir()
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    return env


def check_session(block: Block) -> None:
    env = _bash_env()
    for cmd, want in session_steps(block.text):
        r = _run(["bash", "-c", CLI_FUNCTION + "{ " + cmd + "\n} 2>&1"], env=env)
        if want != r.stdout:
            raise CheckFailed(f"README.md:{block.line} {block.name}: `$ {cmd}` differs\n"
                              + _diff(want, r.stdout))


def check_shell(block: Block, expect: list[str] | None = None) -> None:
    r = _run(["bash", "-c", "set -e\n" + block.text], env=_bash_env())
    if r.returncode != 0:
        raise CheckFailed(f"README.md:{block.line} {block.name}: exit {r.returncode}\n"
                          f"{r.stdout[-1500:]}{r.stderr[-1500:]}")
    if expect is not None:
        want = "".join(x.replace("<version>", version()) + "\n" for x in expect)
        _compare(block, want, r.stdout)


# --- sql, json --------------------------------------------------------------

def sql_statements(text: str) -> tuple[list[str], list[str]]:
    """The statements, and the expected rows from trailing comments."""
    code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("--"))
    stmts = [s.strip() for s in code.split(";") if s.strip()]
    tail = []
    for line in reversed(text.splitlines()):
        if not line.startswith("--") or "|" not in line:
            break
        tail.insert(0, line[2:])
    rows = [r.strip() for r in ",".join(tail).split(",") if r.strip()]
    return stmts, rows


def check_sql(block: Block) -> None:
    db = sqlite3.connect(":memory:")
    db.executescript((ROOT / "iso10383.sqlite.sql").read_text(encoding="utf-8"))
    stmts, want = sql_statements(block.text)
    got = []
    for s in stmts:
        rows = db.execute(s).fetchall()
        if not rows:
            raise CheckFailed(f"README.md:{block.line} {block.name}: no rows from\n{s}")
        got = ["|".join(str(v) for v in r) for r in rows]
    if want:
        _compare(block, "\n".join(want) + "\n", "\n".join(got) + "\n")


def check_json(block: Block) -> None:
    shown = json.loads(block.text)
    reg = json.loads((ROOT / "iso10383.json").read_text(encoding="utf-8"))
    if "mic" in shown:
        entry = next((m for m in reg["mics"] if m["mic"] == shown["mic"]), None)
        pairs = [(k, v, (entry or {}).get(k)) for k, v in shown.items()]
    else:
        meta = dict(shown["meta"])
        if meta.get("version") == "<the contents of VERSION>":
            meta["version"] = version()
        pairs = [(f"meta.{k}", v, reg["meta"].get(k)) for k, v in meta.items()]
        if shown.get("mics") != ["..."]:
            raise CheckFailed(f"README.md:{block.line} {block.name}: mics is not the placeholder")
    bad = [f"  {k}: README {v!r}, registry {r!r}" for k, v, r in pairs if v != r]
    if bad:
        raise CheckFailed(f"README.md:{block.line} {block.name}: differs from iso10383.json\n"
                          + "\n".join(bad))


# --- orders-5k --------------------------------------------------------------

def orders_command(block: Block) -> str:
    lines = [l for l in block.text.splitlines() if l.strip()]
    if len(lines) != 2 or "pip install" not in lines[0]:
        raise CheckFailed(f"README.md:{block.line} {block.name}: expected an install line "
                          "and a run line")
    return lines[1]


def run_orders(command: str) -> tuple[str, dict[str, bytes]]:
    """analyze.py's stdout and the generated files, from a scratch copy."""
    with tempfile.TemporaryDirectory(prefix="orders-5k-") as tmp:
        repo = Path(tmp) / "repo"
        shutil.copytree(ROOT / "examples" / "orders-5k", repo / "examples" / "orders-5k",
                        ignore=shutil.ignore_patterns("__pycache__"))
        for f in ("iso10383.json", "iso10383.parquet"):
            shutil.copy2(ROOT / f, repo / f)
        env = _bash_env()
        env["TMPDIR"] = str(Path(tmp) / "t")
        Path(env["TMPDIR"]).mkdir()
        first, _, second = command.partition(" && ")
        if not second:
            raise CheckFailed(f"the orders-5k run line is not `A && B`: {command}")
        cwd = repo / "examples" / "orders-5k"
        a = _run(["bash", "-c", first], cwd=cwd, env=env)
        if a.returncode != 0:
            raise CheckFailed(f"orders-5k: `{first}` exit {a.returncode}\n{a.stderr[-1500:]}")
        b = _run(["bash", "-c", second], cwd=cwd, env=env)
        if b.returncode != 0:
            raise CheckFailed(f"orders-5k: `{second}` exit {b.returncode}\n{b.stderr[-1500:]}")
        data = Path(env["TMPDIR"]) / "iso10383-orders-5k"
        files = {p.name: p.read_bytes() for p in sorted(data.iterdir())}
        return b.stdout, files


def check_orders(cmd_block: Block, out_block: Block) -> None:
    command = orders_command(cmd_block)
    compare_orders(out_block, run_orders(command), run_orders(command))


def compare_orders(out_block: Block, run1, run2) -> None:
    """Two (stdout, files) runs: identical to each other and to the block."""
    (out1, files1), (out2, files2) = run1, run2
    if out1.encode("utf-8") != out2.encode("utf-8"):
        raise CheckFailed("orders-5k: analyze.py output differs between two runs\n"
                          + _diff(out1, out2))
    if files1 != files2:
        raise CheckFailed("orders-5k: generated files differ between two runs: "
                          + ", ".join(k for k in files1 if files1.get(k) != files2.get(k)))
    _compare(out_block, out_block.text, out1)


# --- javascript, rust, go ---------------------------------------------------

def _expected_lines(block: Block) -> list[str | None]:
    return [g[0] if g else None for g in expected_prints(block.text, "//")]


def _compare_lines(block: Block, got: str) -> None:
    want = _expected_lines(block)
    lines = got.splitlines()
    if len(lines) != len(want):
        raise CheckFailed(f"README.md:{block.line} {block.name}: {len(lines)} lines printed, "
                          f"{len(want)} print calls\n{got}")
    bad = [f"  line {i + 1}: README {w!r}, actual {g!r}"
           for i, (w, g) in enumerate(zip(want, lines)) if w is not None and w != g]
    if bad:
        raise CheckFailed(f"README.md:{block.line} {block.name}: output differs\n" + "\n".join(bad))


def check_javascript(block: Block) -> None:
    r = _run(["node", "-"], stdin=block.text)
    if r.returncode != 0:
        raise CheckFailed(f"README.md:{block.line} {block.name}: exit {r.returncode}\n{r.stderr}")
    _compare_lines(block, r.stdout)


# --locked, as every Rust build in CI (ADR 0016): the scratch crate's
# lock is the committed wrappers/rust/Cargo.lock plus its own entry.
RUST_RUN = ["cargo", "run", "--locked", "--quiet"]


def scratch_lock(lock: str) -> str:
    """wrappers/rust/Cargo.lock with the scratch crate's entry, in name order."""
    head, sep, rest = lock.partition("\n[[package]]\n")
    entries = [e.strip("\n") for e in rest.split("\n[[package]]\n")]
    entries.append('name = "readme-quickstart"\nversion = "0.0.0"\n'
                   'dependencies = [\n "iso10383-registry",\n]')
    entries.sort(key=lambda e: e.split('"', 2)[1])
    return head + "".join(sep + e + "\n" for e in entries)


def check_rust(manifest: Block, block: Block) -> None:
    deps = manifest.text.replace('path = "wrappers/rust"',
                                 'path = ' + json.dumps(str(ROOT / "wrappers" / "rust")))
    if deps == manifest.text:
        raise CheckFailed(f"README.md:{manifest.line}: no `path = \"wrappers/rust\"` to rewrite")
    with tempfile.TemporaryDirectory(prefix="readme-rust-") as tmp:
        crate = Path(tmp)
        (crate / "src").mkdir()
        (crate / "Cargo.toml").write_text(
            '[package]\nname = "readme-quickstart"\nversion = "0.0.0"\nedition = "2021"\n'
            'publish = false\n\n[workspace]\n\n' + deps, encoding="utf-8")
        (crate / "Cargo.lock").write_text(
            scratch_lock((ROOT / "wrappers" / "rust" / "Cargo.lock").read_text(encoding="utf-8")),
            encoding="utf-8")
        (crate / "src" / "main.rs").write_text(block.text, encoding="utf-8")
        env = dict(os.environ)
        env.setdefault("CARGO_TARGET_DIR", str(Path(tempfile.gettempdir()) / "readme-rust-target"))
        r = _run(RUST_RUN, cwd=crate, env=env)
    if r.returncode != 0:
        raise CheckFailed(f"README.md:{block.line} {block.name}: exit {r.returncode}\n{r.stderr[-3000:]}")
    _compare_lines(block, r.stdout)


def go_program(block: Block) -> tuple[str, str]:
    """(go.mod, main.go) from the Go quickstart."""
    lines = block.text.splitlines()
    mod = [l[2:].strip() for l in lines if l.startswith("//   ")]
    rest = [l for l in lines if not l.startswith("//")]
    text = "\n".join(rest)
    m = re.search(r"^import \(\n.*?^\)\n", text, re.S | re.M)
    if not m or len(mod) != 2:
        raise CheckFailed(f"README.md:{block.line} {block.name}: no go.mod comment or import block")
    replace = re.sub(r"=> \S+$", "=> " + str(ROOT / "wrappers" / "go"), mod[1])
    gomod = "module readmequickstart\n\ngo 1.21\n\n" + mod[0] + "\n" + replace + "\n"
    body = text[m.end():].strip("\n")
    main = ("package main\n\n" + m.group(0) + "\nfunc main() {\n"
            + "".join("\t" + l + "\n" for l in body.splitlines()) + "}\n")
    return gomod, main


def check_go(block: Block) -> None:
    gomod, main = go_program(block)
    with tempfile.TemporaryDirectory(prefix="readme-go-") as tmp:
        (Path(tmp) / "go.mod").write_text(gomod, encoding="utf-8")
        (Path(tmp) / "main.go").write_text(main, encoding="utf-8")
        env = dict(os.environ, GOFLAGS="-mod=mod", GOWORK="off")
        r = _run(["go", "run", "."], cwd=tmp, env=env)
    if r.returncode != 0:
        raise CheckFailed(f"README.md:{block.line} {block.name}: exit {r.returncode}\n{r.stderr[-3000:]}")
    _compare_lines(block, r.stdout)


# --- driver -----------------------------------------------------------------

def checks_for(group: str, blocks: list[Block], plan: dict = PLAN):
    """(label, callable) for every check of one group, in README order."""
    by_kind: dict[str, list[Block]] = {}
    for b in blocks:
        by_kind.setdefault(plan[b.name][0], []).append(b)
    one = lambda k: by_kind[k][0] if len(by_kind.get(k, [])) == 1 else None
    out = []
    if group == "python":
        for chain in python_chain(blocks, plan):
            out.append(("python " + " + ".join(b.name for b in chain),
                        lambda c=chain: check_python_chain(c)))
        for b in by_kind.get("session", []):
            out.append((b.name, lambda b=b: check_session(b)))
        for b in by_kind.get("sql", []):
            out.append((b.name, lambda b=b: check_sql(b)))
        for b in by_kind.get("json", []):
            out.append((b.name, lambda b=b: check_json(b)))
        for b in by_kind.get("shell", []):
            out.append((b.name, lambda b=b: check_shell(b)))
        for b in by_kind.get("shell-expect", []):
            out.append((b.name, lambda b=b: check_shell(b, EXPECT[b.name])))
        cmd, res = one("orders-5k-command"), one("orders-5k-output")
        if cmd and res:
            out.append((f"orders-5k {cmd.name} -> {res.name}", lambda: check_orders(cmd, res)))
    elif group == "js":
        for b in by_kind.get("javascript", []):
            out.append((b.name, lambda b=b: check_javascript(b)))
    elif group == "rust":
        man, src = one("rust-manifest"), one("rust")
        if man and src:
            out.append((f"{man.name} + {src.name}", lambda: check_rust(man, src)))
    elif group == "go":
        for b in by_kind.get("go", []):
            out.append((b.name, lambda b=b: check_go(b)))
    return out


def missing_toolchain(group: str) -> str | None:
    gone = [t for t in TOOLCHAIN.get(group, []) if shutil.which(t) is None]
    return f"{', '.join(gone)} not on PATH" if gone else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--lang", action="append", choices=["python", "js", "go", "rust"],
                    help="group to run (repeatable; default: python)")
    ap.add_argument("--strict", action="store_true", help="a skipped group fails")
    ap.add_argument("--list", action="store_true", help="print every block and its plan")
    args = ap.parse_args(argv)

    blocks = parse_blocks(README.read_text(encoding="utf-8"))
    problems = plan_problems(blocks)
    if args.list:
        for b in blocks:
            kind, note = PLAN.get(b.name, ("UNPLANNED", ""))
            print(f"{b.line:>5}  {b.name:<22} {kind:<18} {note}")
    for p in problems:
        print(f"FAIL: {p}")
    if args.list or problems:
        return 1 if problems else 0

    failed = skipped = 0
    for group in args.lang or ["python"]:
        why = missing_toolchain(group)
        if why:
            skipped += 1
            print(f"SKIP {group}: {why}" + (" (--strict: a skip fails)" if args.strict else ""))
            continue
        for label, check in checks_for(group, blocks):
            try:
                check()
            except (CheckFailed, subprocess.TimeoutExpired, sqlite3.Error,
                    json.JSONDecodeError, OSError) as e:
                failed += 1
                print(f"FAIL {label}: {e}")
            else:
                print(f"ok   {label}")
    if failed or (skipped and args.strict):
        print(f"{failed} failed, {skipped} skipped")
        return 1
    print(f"README examples: all checks passed ({skipped} group(s) skipped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
