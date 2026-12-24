"""Behaviour of scripts/release.sh, run in bash where it can be isolated.

Each test extracts one function or block from release.sh and runs it, so
the code tested is the code the release runs. The CI-poll filter is run
through jq against `gh run list` JSON.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RELEASE_SH = (ROOT / "scripts" / "release.sh").read_text(encoding="utf-8")
WORKFLOWS = ROOT / ".github" / "workflows"


def bash_function(name):
    """The text of `name() { ... }` in release.sh, up to its closing brace."""
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", RELEASE_SH, re.S | re.M)
    assert m, f"{name}() not found in release.sh"
    return m.group(0)


def run_bash(script, cwd=None, env=None):
    return subprocess.run(["bash", "-c", "set -euo pipefail\n" + script],
                          cwd=cwd, env=env, capture_output=True, text=True)


# --- The CI poll selects push runs of validate (H3) -----------------------

def _poll_command():
    return RELEASE_SH.split('RUNS=$(gh run list', 1)[1].split('|| echo "")', 1)[0]


def test_poll_asks_gh_for_push_runs_of_validate_only():
    cmd = _poll_command()
    assert "--workflow validate.yml" in cmd
    assert "--event push" in cmd
    assert '--jq "$(ci_runs_jq "$SHA")"' in cmd
    assert "event" in cmd.split("--json", 1)[1].split()[0].split(",")


def test_poll_workflow_is_the_only_per_push_workflow():
    def triggers(p):
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        on = doc.get("on", doc.get(True))
        return {on: None} if isinstance(on, str) else dict(on or {})
    per_push = sorted(p.name for p in WORKFLOWS.glob("*.yml") if "push" in triggers(p))
    assert per_push == ["validate.yml"]
    name = yaml.safe_load((WORKFLOWS / "validate.yml").read_text(encoding="utf-8"))["name"]
    assert f'.workflowName == \\"{name}\\"' in bash_function("ci_runs_jq")


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_poll_filter_keeps_only_push_runs_of_validate_on_the_sha(tmp_path):
    sha = "a" * 40
    runs = [
        {"databaseId": 1, "headSha": sha, "status": "completed", "conclusion": "success",
         "workflowName": "validate", "event": "push"},
        {"databaseId": 2, "headSha": sha, "status": "completed", "conclusion": "failure",
         "workflowName": "check-siblings", "event": "schedule"},
        {"databaseId": 3, "headSha": sha, "status": "in_progress", "conclusion": None,
         "workflowName": "validate", "event": "workflow_dispatch"},
        {"databaseId": 4, "headSha": sha, "status": "completed", "conclusion": "failure",
         "workflowName": "refresh", "event": "push"},
        {"databaseId": 5, "headSha": "b" * 40, "status": "completed", "conclusion": "failure",
         "workflowName": "validate", "event": "push"},
        {"databaseId": 6, "headSha": sha, "status": "queued", "conclusion": None,
         "workflowName": "validate", "event": "push"},
    ]
    (tmp_path / "runs.json").write_text(json.dumps(runs))
    r = run_bash(bash_function("ci_runs_jq") + f'jq -r "$(ci_runs_jq {sha})" runs.json',
                 cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == ["1|completed|success|validate",
                                     "6|queued|pending|validate"]


# --- A dry run never says released ---------------------------------------

def _done_block():
    return RELEASE_SH.split("# --- Done ---", 1)[1].split("\n", 1)[1]


@pytest.mark.parametrize("dry_run, last", [
    ("--dry-run", "Dry run complete: nothing released."),
    ("", "Released v9.9.9."),
])
def test_closing_line(dry_run, last):
    r = run_bash(f'VERSION=9.9.9\nDRY_RUN="{dry_run}"\n' + _done_block())
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == last
    if dry_run:
        assert "Released" not in r.stdout


def test_done_block_is_the_end_of_release_sh():
    assert RELEASE_SH.rstrip().endswith("fi")
    assert RELEASE_SH.count('echo "Released v$VERSION."') == 1


# --- Release day = heading day (H2) ----------------------------------------

def _utc_day(offset=0):
    import datetime
    return (datetime.datetime.now(datetime.timezone.utc).date()
            + datetime.timedelta(days=offset)).isoformat()


def _heading_tree(tmp_path, heading):
    (tmp_path / "tools").mkdir()
    shutil.copy(ROOT / "tools" / "check_version_consistency.py", tmp_path / "tools")
    (tmp_path / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [Unreleased]\n\nNothing yet.\n\n{heading}\n\n### Added\n- x\n",
        encoding="utf-8")


def _check_heading(tmp_path, dry_run):
    script = (bash_function("check_heading_date")
              + f'VERSION=9.9.9\nDRY_RUN="{dry_run}"\nRELEASE_DATE="$(date -u +%F)"\n'
              + "check_heading_date\necho after")
    return run_bash(script, cwd=tmp_path)


def test_release_sh_sets_the_release_date_in_utc_before_any_write():
    pre = RELEASE_SH.split('step "Preconditions"', 1)[1].split('step "Version sites"', 1)[0]
    assert 'RELEASE_DATE="$(date -u +%F)"' in pre
    assert pre.index('RELEASE_DATE="$(date -u +%F)"') < pre.index("\ncheck_heading_date\n")


@pytest.mark.parametrize("dry_run", ["", "--dry-run"])
def test_heading_dated_today_utc_passes(tmp_path, dry_run):
    _heading_tree(tmp_path, f"## [9.9.9] - {_utc_day()}")
    r = _check_heading(tmp_path, dry_run)
    assert r.returncode == 0, r.stderr
    assert f"OK: [9.9.9] - {_utc_day()} is the release date (UTC)" in r.stdout
    assert r.stdout.rstrip().endswith("after")


@pytest.mark.parametrize("heading", ["## [9.9.9] - {yesterday}", "## [9.9.9] - TBD"])
def test_wrong_heading_stops_a_real_run(tmp_path, heading):
    _heading_tree(tmp_path, heading.format(yesterday=_utc_day(-1)))
    r = _check_heading(tmp_path, "")
    assert r.returncode == 1
    assert "after" not in r.stdout
    assert f"FAIL: the [9.9.9] heading date must be today in UTC ({_utc_day()})" in r.stderr


@pytest.mark.parametrize("heading", ["## [9.9.9] - {yesterday}", "## [9.9.9] - TBD"])
def test_wrong_heading_warns_in_a_dry_run(tmp_path, heading):
    _heading_tree(tmp_path, heading.format(yesterday=_utc_day(-1)))
    r = _check_heading(tmp_path, "--dry-run")
    assert r.returncode == 0, r.stderr
    assert "WARN (a real run stops here): FAIL:" in r.stdout
    assert r.stdout.rstrip().endswith("after")


def test_missing_section_stops_before_the_date_check():
    pre = RELEASE_SH.split('step "Preconditions"', 1)[1]
    assert pre.index('FAIL: CHANGELOG.md has no [${VERSION}] section') < pre.index("\ncheck_heading_date\n")


# --- TOOL ERROR versus a failed check (M2) ---------------------------------

def _gate_script(command):
    funcs = "".join(bash_function(n) for n in
                    ("gate", "gate_tool", "gate_could_not_run_codes", "gate_tool_error"))
    return f'DRY_RUN=""\nGATE_LOG=()\n{funcs}{command}\necho "after: ${{GATE_LOG[*]}}"\n'


def _fake_tool(tmp_path, rel, body):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_gate_reports_module_not_found_as_tool_error(tmp_path):
    _fake_tool(tmp_path, "tools/export_parquet.py", "import pyarrow_not_installed_here\n")
    r = run_bash(_gate_script(f"gate {sys.executable} tools/export_parquet.py --check"), cwd=tmp_path)
    assert r.returncode == 1
    assert ("TOOL ERROR: tools/export_parquet.py: ModuleNotFoundError: "
            "No module named 'pyarrow_not_installed_here'") in r.stderr
    assert "FAIL: gate failed" not in r.stderr
    assert "after:" not in r.stdout


def test_gate_reports_a_traceback_as_tool_error(tmp_path):
    _fake_tool(tmp_path, "tools/validate.py", "raise KeyError('mics')\n")
    r = run_bash(_gate_script(f"gate {sys.executable} tools/validate.py"), cwd=tmp_path)
    assert r.returncode == 1
    assert "TOOL ERROR: tools/validate.py: Python traceback: KeyError: 'mics'" in r.stderr


def test_gate_reports_a_documented_could_not_run_code_as_tool_error(tmp_path):
    _fake_tool(tmp_path, "tools/check_release_claims.py",
               "import sys\nprint('error: manifest not found', file=sys.stderr)\nsys.exit(2)\n")
    r = run_bash(_gate_script(f"gate {sys.executable} tools/check_release_claims.py 9.9.9"),
                 cwd=tmp_path)
    assert r.returncode == 2
    assert ('TOOL ERROR: tools/check_release_claims.py: exit 2, which the tool '
            'documents as "could not run"') in r.stderr


def test_gate_reports_a_clean_exit_1_as_a_failed_check(tmp_path):
    _fake_tool(tmp_path, "tools/check_release_claims.py",
               "import sys\nprint('  1 claim(s) failed')\nsys.exit(1)\n")
    cmd = f"gate {sys.executable} tools/check_release_claims.py 9.9.9"
    r = run_bash(_gate_script(cmd), cwd=tmp_path)
    assert r.returncode == 1
    assert f"FAIL: gate failed (exit 1): {cmd[5:]}" in r.stderr
    assert "TOOL ERROR" not in r.stderr
    assert "1 claim(s) failed" in r.stdout


def test_gate_passes_and_logs_a_green_check(tmp_path):
    _fake_tool(tmp_path, "tools/validate.py", "print('OK')\n")
    r = run_bash(_gate_script(f"gate {sys.executable} tools/validate.py"), cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert f"after: 0|{sys.executable} tools/validate.py" in r.stdout


def test_every_could_not_run_code_is_documented_by_its_tool():
    """Each entry in gate_could_not_run_codes is in the tool's own docstring."""
    import ast
    body = bash_function("gate_could_not_run_codes")
    entries = re.findall(r"^\s+(tools/\S+)\)\s+echo \"([0-9 ]+)\"", body, re.M)
    assert entries
    for tool, codes in entries:
        text = (ROOT / tool).read_text(encoding="utf-8")
        doc = ast.get_docstring(ast.parse(text)) if tool.endswith(".py") else text
        for code in codes.split():
            assert re.search(rf"(^|\s){code}(\s|$)", doc, re.M), (tool, code)


# --- Interpreter preflight (M2) --------------------------------------------

def test_interpreter_preflight_runs_first():
    pre = RELEASE_SH.split('step "Preconditions"', 1)[1]
    assert pre.lstrip().startswith("check_interpreter\n")


def _interp_tree(tmp_path, requirements):
    (tmp_path / "tools").mkdir()
    shutil.copy(ROOT / "tools" / "check_interpreter.py", tmp_path / "tools")
    (tmp_path / "requirements-dev.txt").write_text(requirements, encoding="utf-8")


@pytest.mark.parametrize("dry_run", ["", "--dry-run"])
def test_interpreter_preflight_stops_on_a_foreign_python(tmp_path, dry_run):
    """python3 outside the repository's .venv stops the run, dry or real."""
    _interp_tree(tmp_path, "-c constraints.txt\n")
    script = f'DRY_RUN="{dry_run}"\n' + bash_function("check_interpreter") + "check_interpreter\necho after"
    env = dict(os.environ, PATH=f"{Path(sys.executable).parent}:{os.environ['PATH']}")
    r = run_bash(script, cwd=tmp_path, env=env)
    assert r.returncode == 1
    assert "after" not in r.stdout
    assert "not the repository's .venv" in r.stdout
    assert "FAIL: interpreter preflight (exit 1)" in r.stderr


def test_interpreter_preflight_passes_in_the_repository_venv(tmp_path):
    _interp_tree(tmp_path, "# nothing to import\n-c constraints.txt\n")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(tmp_path / ".venv")],
                   check=True)
    script = 'DRY_RUN=""\n' + bash_function("check_interpreter") + "check_interpreter\necho after"
    env = dict(os.environ, PATH=f"{tmp_path / '.venv' / 'bin'}:{os.environ['PATH']}")
    env.pop("VIRTUAL_ENV", None)
    r = run_bash(script, cwd=tmp_path, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "OK: .venv interpreter" in r.stdout
    assert r.stdout.rstrip().endswith("after")


# --- Verification doc hash (M6) --------------------------------------------

@pytest.mark.skipif(shutil.which("sha256sum") is None, reason="sha256sum not installed")
def test_write_doc_hash_is_sha256sum_format(tmp_path):
    (tmp_path / "docs").mkdir()
    doc = tmp_path / "docs" / "v9.9.9-verification.md"
    doc.write_text("# v9.9.9 verification\n\nReleased: 2027-01-15T10:00:00Z\n", encoding="utf-8")
    r = run_bash(bash_function("write_doc_hash") + 'write_doc_hash "docs/v9.9.9-verification.md"\n'
                 "sha256sum -c docs/v9.9.9-verification.md.sha256", cwd=tmp_path)
    # The exit code of `sha256sum -c` is the check. Its message is translated
    # (French locale: "Réussi", not "OK"), so it is never compared.
    assert r.returncode == 0, r.stdout + r.stderr
    import hashlib
    line = (tmp_path / "docs" / "v9.9.9-verification.md.sha256").read_text(encoding="utf-8")
    assert line == f"{hashlib.sha256(doc.read_bytes()).hexdigest()}  docs/v9.9.9-verification.md\n"


def test_doc_and_hash_are_staged_by_name_in_one_commit():
    block = RELEASE_SH.split('step "Write verification doc"', 1)[1].split("# --- Done ---", 1)[0]
    assert 'DOC_PATHS=("$DOC" "$DOC.sha256")' in block
    real = block.split("else", 1)[1]
    assert real.index('write_doc_hash "$DOC"') < real.index('git add -- "${DOC_PATHS[@]}"') \
        < real.index('git commit -m "docs: v$VERSION verification"')
    assert "git add -A" not in block and 'git add "$DOC"' not in block


def test_dry_run_lists_the_hash_in_the_staging_list():
    block = RELEASE_SH.split('step "Write verification doc"', 1)[1].split("else", 1)[0]
    script = ('VERSION=9.9.9\nDRY_RUN="--dry-run"\nDOC="docs/v${VERSION}-verification.md"\n'
              'DOC_PATHS=("$DOC" "$DOC.sha256")\n' + block.split('DOC_PATHS=("$DOC" "$DOC.sha256")\n', 1)[1]
              + "fi\n")
    r = run_bash(script)
    assert r.returncode == 0, r.stderr
    assert "[dry-run]   docs/v9.9.9-verification.md.sha256" in r.stdout


def test_verification_hashes_start_after_v1_1_10_and_match():
    """The 17 docs up to v1.1.10 are not back-filled; every later one has a
    .sha256 that matches it."""
    import hashlib
    docs = {}
    for d in (ROOT / "docs").glob("v*-verification.md"):
        m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)-verification\.md", d.name)
        docs[tuple(map(int, m.groups()))] = d
    before = [d for v, d in docs.items() if v <= (1, 1, 10)]
    assert len(before) == 17
    for d in before:
        assert not d.with_name(d.name + ".sha256").exists(), d.name
    for v, d in docs.items():
        if v > (1, 1, 10):
            h = d.with_name(d.name + ".sha256").read_text(encoding="utf-8")
            assert h == f"{hashlib.sha256(d.read_bytes()).hexdigest()}  docs/{d.name}\n", d.name


# --- The release bumps the Rust lock with Cargo.toml (ADR 0016) ------------

def test_version_sites_bump_the_rust_lock_entry(tmp_path):
    """Run release.sh's version-sites snippet on a copy of the tree."""
    # The Parquet footer carries the version, so a README output that prints
    # its size changes with every bump (v1.2.0's first release run failed).
    block = RELEASE_SH.split('step "Regenerate exports"', 1)[1].split("# --- Gate", 1)[0]
    lines = [l.strip() for l in block.splitlines() if l.strip().startswith("run ")]
    assert lines[-1] == "run python3 tools/check_readme_examples.py --write"
    assert lines[-2].startswith("run python3 tools/gen_registry_release.py")
    assert "README.md" not in [f["path"] for f in json.loads((ROOT / "registry_release.json").read_text())["files"]]
    assert "    README.md\n" in RELEASE_SH.split("RELEASE_PATHS=(", 1)[1].split(")", 1)[0] + "\n"
    block = RELEASE_SH.split('step "Version sites"', 1)[1].split("# --- Regenerate", 1)[0]
    snippet = "python3 - <<PY" + block.split("python3 - <<PY", 1)[1].split("\nPY\n", 1)[0] + "\nPY\n"
    for rel in ("iso10383.json", "README.md", "wrappers/python/pyproject.toml",
                "wrappers/python/src/iso10383/__init__.py", "wrappers/javascript/package.json",
                "wrappers/rust/Cargo.toml", "wrappers/rust/Cargo.lock"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    r = run_bash("VERSION=9.9.9\n" + snippet, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    lock = (tmp_path / "wrappers/rust/Cargo.lock").read_text(encoding="utf-8")
    assert 'name = "iso10383-registry"\nversion = "9.9.9"' in lock
    assert re.search(r'(?m)^version = "9\.9\.9"$',
                     (tmp_path / "wrappers/rust/Cargo.toml").read_text(encoding="utf-8"))
    original = (ROOT / "wrappers/rust/Cargo.lock").read_text(encoding="utf-8")
    assert len(lock.splitlines()) == len(original.splitlines())
    assert "wrappers/rust/Cargo.lock" in RELEASE_SH.split("RELEASE_PATHS=(", 1)[1].split("\n)", 1)[0]


# --- The tag message is the whole CHANGELOG section (G1) -------------------

def _tag_block():
    """release.sh from `step "Tag v$VERSION"` up to the tag push."""
    block = RELEASE_SH.split('step "Tag v$VERSION"\n', 1)[1]
    return block.split('run git push origin "v$VERSION"\n', 1)[0]


def _tag_repo(tmp_path, section):
    """A one-commit repository whose CHANGELOG has a [9.9.9] section."""
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n## [9.9.9] - 2026-01-01\n\n"
        + section + "\n\n## [9.9.8] - 2025-12-01\n\n### Added\n- older\n",
        encoding="utf-8", newline="")
    for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "CHANGELOG.md"],
                ["git", "commit", "-q", "-m", "c"]):
        subprocess.run(cmd, cwd=tmp_path, env=env, check=True)
    return env


def _run_function():
    """release.sh's run(): echo under --dry-run, execute otherwise."""
    m = re.search(r"^run\(\)\s+\{\n.*?^\}\n", RELEASE_SH, re.S | re.M)
    assert m, "run() not found in release.sh"
    return m.group(0)


def _run_tag_block(tmp_path, env, block=None, dry_run=""):
    script = (f'VERSION=9.9.9\nDRY_RUN="{dry_run}"\n'
              + 'step() { echo "=== $* ==="; }\n' + _run_function()
              + (block if block is not None else _tag_block()) + "echo after\n")
    return run_bash(script, cwd=tmp_path, env=env)


def _recorded(tmp_path, env):
    r = subprocess.run(["git", "for-each-ref", "--format=%(contents)", "refs/tags/v9.9.9"],
                       cwd=tmp_path, env=env, capture_output=True, check=True)
    return r.stdout.decode("utf-8")


def _long_section():
    """Over 10,000 characters, with headings, non-ASCII text and '#' lines."""
    items = "".join(f"- item {i:03d}: ISO 10383 MIC é ü, `tools/x_{i}.py`.\n" for i in range(250))
    return ("### Added\n" + items + "\n### Changed\n- # not a comment, kept\n"
            "\n### Corrected\n- last line of the section")


# The tag code before G1 cut the section at 4,000 characters.
OLD_PRINT = 'print((m.group(1).strip() if m else "")[:4000])\n'
NEW_PRINT = 'print(m.group(1).strip() if m else "")\n'


def test_release_sh_no_longer_cuts_the_tag_message():
    assert "[:4000]" not in RELEASE_SH
    assert RELEASE_SH.count(NEW_PRINT) == 1


def test_tag_message_is_the_whole_section_over_10000_characters(tmp_path):
    section = _long_section()
    assert len(section) > 10_000
    env = _tag_repo(tmp_path, section)
    r = _run_tag_block(tmp_path, env)
    assert r.returncode == 0, r.stderr
    assert r.stdout.rstrip().endswith("after")
    recorded = _recorded(tmp_path, env)
    assert recorded == f"Release v9.9.9\n\n{section}\n\n"  # for-each-ref adds one newline
    assert recorded.rstrip("\n").splitlines()[-1] == "- last line of the section"


def test_tag_message_keeps_heading_lines_in_the_git_read_back(tmp_path):
    section = "### Added\n- a\n\n### Fixed\n- b\n\n### Corrected\n- c"
    env = _tag_repo(tmp_path, section)
    r = _run_tag_block(tmp_path, env)
    assert r.returncode == 0, r.stderr
    recorded = _recorded(tmp_path, env).splitlines()
    assert [l for l in recorded if l.startswith("### ")] == ["### Added", "### Fixed", "### Corrected"]


def test_old_tag_code_truncates_the_long_section(tmp_path):
    """The pre-G1 code without the new check: the tag loses everything past 4,000."""
    section = _long_section()
    env = _tag_repo(tmp_path, section)
    block = _tag_block().replace(NEW_PRINT, OLD_PRINT)
    check = block.index('if ! python3 - "$VERSION" "$TAG_MSG_FILE"')
    block = block[:check] + block[block.index('run git tag -a "v$VERSION"'):]
    r = _run_tag_block(tmp_path, env, block)
    assert r.returncode == 0, r.stderr  # the old read-back compares the file, so it passed
    body = _recorded(tmp_path, env).split("\n\n", 1)[1]
    assert len(body.rstrip("\n")) == 4000
    assert body.rstrip("\n") != section


def test_the_byte_check_refuses_the_old_code_before_tagging(tmp_path):
    section = _long_section()
    env = _tag_repo(tmp_path, section)
    r = _run_tag_block(tmp_path, env, _tag_block().replace(NEW_PRINT, OLD_PRINT))
    assert r.returncode == 1
    assert "after" not in r.stdout
    assert "FAIL: the tag message body is not the CHANGELOG.md [9.9.9] section byte for byte" in r.stderr
    assert _recorded(tmp_path, env) == ""  # no tag was created


def test_byte_check_runs_before_the_tag_and_after_the_message_is_written():
    block = _tag_block()
    assert (block.index('> "$TAG_MSG_FILE"') < block.index('if ! python3 - "$VERSION" "$TAG_MSG_FILE"')
            < block.index('run git tag -a "v$VERSION"') < block.index("RECORDED="))


def test_dry_run_prints_the_whole_tag_message(tmp_path):
    section = _long_section()
    env = _tag_repo(tmp_path, section)
    r = _run_tag_block(tmp_path, env, dry_run="--dry-run")
    assert r.returncode == 0, r.stderr
    printed = [l[6:] for l in r.stdout.splitlines() if l.startswith("    | ")]
    assert "\n".join(printed) == f"Release v9.9.9\n\n{section}"
    assert _recorded(tmp_path, env) == ""


# --- The GitHub release page (L1) --------------------------------------------

def _release_page_block():
    return RELEASE_SH.split("# --- GitHub release page ---", 1)[1].split("\n", 1)[1].split("# --- Done ---", 1)[0]


GH_COMMAND = ("gh release create v9.9.9 --verify-tag --notes-from-tag --title v9.9.9 --latest "
              "docs/v9.9.9-verification.md docs/v9.9.9-verification.md.sha256")


def test_release_page_comes_after_the_doc_push_and_before_released():
    push = RELEASE_SH.index("    git push origin main\nfi\n", RELEASE_SH.index('step "Write verification doc"'))
    page = RELEASE_SH.index('step "GitHub release page"')
    done = RELEASE_SH.index('echo "Released v$VERSION."')
    assert push < page < done
    assert RELEASE_SH.count("gh release create") == 1


def _run_page(tmp_path, dry_run, gh_exit):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(f'#!/bin/sh\necho "gh $*" > "{tmp_path}/gh-args"\nexit {gh_exit}\n', encoding="utf-8")
    gh.chmod(0o755)
    script = (f'export PATH="{bindir}:$PATH"\nstep() {{ echo "=== $* ==="; }}\n'
              f'VERSION=9.9.9\nDRY_RUN="{dry_run}"\nDOC="docs/v${{VERSION}}-verification.md"\n'
              + _release_page_block() + "echo after\n")
    return run_bash(script, cwd=tmp_path)


def test_release_page_failure_warns_with_the_exact_command_and_goes_on(tmp_path):
    r = _run_page(tmp_path, "", 1)
    assert r.returncode == 0, r.stderr
    assert f"WARN: the GitHub release page was not created; run: {GH_COMMAND}" in r.stderr
    assert r.stdout.strip().splitlines()[-1] == "after"
    assert (tmp_path / "gh-args").read_text(encoding="utf-8").strip() == GH_COMMAND


def test_release_page_success_prints_no_warning(tmp_path):
    r = _run_page(tmp_path, "", 0)
    assert r.returncode == 0 and "WARN" not in r.stderr


def test_release_page_dry_run_only_prints(tmp_path):
    r = _run_page(tmp_path, "--dry-run", 1)
    assert r.returncode == 0
    assert f"[dry-run] {GH_COMMAND}" in r.stdout
    assert not (tmp_path / "gh-args").exists()
