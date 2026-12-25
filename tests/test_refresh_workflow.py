""".github/workflows/refresh.yml: the Validate step is advisory (Session N).

A failing Validate used to stop the job, so no pull request opened (the
2026-12-25 dry run). Now it writes three exit codes and a report, makes
the pull request a draft and names the failure in its body. Regenerate
stays fatal: without parsed data there is nothing to open a pull
request with.

The structure is read from the parsed YAML. The step's shell is then run
hermetically, with a stub python3 on PATH, in a temporary directory.
"""
import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WF = yaml.safe_load((ROOT / ".github" / "workflows" / "refresh.yml").read_text(encoding="utf-8"))
(JOB,) = WF["jobs"].values()
STEPS = JOB["steps"]
CODES = ("schema", "versions", "tests")
DESELECTED = (
    "tests/test_readme_figures.py::test_readme_figures_match_data",
    "tests/test_readme_examples.py",
    "tests/test_check_lei.py::test_the_committed_data_passes",
    "tests/test_succession_report.py::test_the_committed_data_is_fully_reviewed",
)


def step(name):
    (s,) = [s for s in STEPS if s.get("name") == name]
    return s


def open_pr():
    (s,) = [s for s in STEPS if str(s.get("uses", "")).startswith("peter-evans/create-pull-request@")]
    return s["with"]


# --- Structure ---------------------------------------------------------------

def test_validate_has_an_id_and_never_stops_the_job():
    s = step("Validate")
    assert s["id"] == "validate"
    assert "continue-on-error" not in s
    lines = [line.strip() for line in s["run"].splitlines() if line.strip()]
    assert lines[0] == "set +e" and lines[-1] == "exit 0"
    assert "set -e" not in lines


def test_validate_writes_the_three_codes_and_a_report():
    run = step("Validate")["run"]
    for code in CODES:
        assert re.search(rf'echo "{code}=\${code}" >> "\$GITHUB_OUTPUT"', run), code
    assert 'echo "report<<$delim"' in run and "/dev/urandom" in run


def test_validate_keeps_its_three_commands_and_deselections():
    run = step("Validate")["run"]
    assert "python3 tools/validate.py " in run
    assert "python3 tools/check_version_consistency.py " in run
    pytest_line = next(line for line in run.splitlines() if "python3 -m pytest tests/" in line)
    assert " -q -rf " in pytest_line
    assert sorted(re.findall(r"--deselect (\S+)", pytest_line)) == sorted(DESELECTED)


def test_regenerate_stays_fatal():
    s = step("Regenerate")
    assert "continue-on-error" not in s
    assert "set +e" not in s["run"] and "exit 0" not in s["run"]
    names = [x.get("name") for x in STEPS]
    assert names.index("Regenerate") < names.index("Validate")


def test_the_draft_expression_reads_the_three_codes():
    draft = open_pr()["draft"]
    for code in CODES:
        assert f"steps.validate.outputs.{code} != '0'" in draft, code
    for earlier in ("steps.diff.outputs.code == '1'", "steps.succession.outputs.code != '0'",
                    "steps.lei.outputs.code != '0'", "steps.csvxml.outputs.code != '0'"):
        assert earlier in draft


def test_the_body_has_the_pass_line_the_fail_line_and_the_report():
    body = open_pr()["body"]
    assert "`Validate` passes: schema, versions and the test selection." in body
    assert "**`Validate` failed. Do not merge until it passes.**" in body
    assert "${{ steps.validate.outputs.report }}" in body
    line = next(x for x in body.splitlines() if "`Validate` passes" in x)
    for code in CODES:
        assert f"steps.validate.outputs.{code} == '0'" in line, code


# --- The step's shell, run hermetically ----------------------------------------

STUB = r"""#!/usr/bin/env bash
echo "$*" >> "$STUB_LOG"
case "$*" in
  *tools/validate.py*)
    echo "validate: line 1"; echo "validate: bad entry XAAA"; exit "$STUB_SCHEMA" ;;
  *tools/check_version_consistency.py*)
    echo "versions: VERSION 1.2.0, README badge 1.1.0"; exit "$STUB_VERSIONS" ;;
  *"-m pytest"*)
    i=1
    while [ "$i" -le "$STUB_FAILED" ]; do
      echo "FAILED tests/test_x.py::test_case_$i - AssertionError: assert 14 == 13"; i=$((i + 1))
    done
    echo "1 failed, 689 passed"; exit "$STUB_TESTS" ;;
esac
exit 99
"""


def parse_output(text):
    out, lines, i = {}, text.splitlines(), 0
    while i < len(lines):
        m = re.fullmatch(r"(\w+)<<(\S+)", lines[i])
        if m:
            key, delim, i, buf = m.group(1), m.group(2), i + 1, []
            while lines[i] != delim:
                buf.append(lines[i])
                i += 1
            out[key] = "\n".join(buf)
        elif "=" in lines[i]:
            k, v = lines[i].split("=", 1)
            out[k] = v
        i += 1
    return out


def run_step(tmp_path, schema=0, versions=0, tests=0, failed=0):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "python3"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    (tmp_path / "rt").mkdir()
    gh_out = tmp_path / "github_output"
    gh_out.write_text("", encoding="utf-8")
    script = tmp_path / "step.sh"
    script.write_text(step("Validate")["run"], encoding="utf-8")
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "RUNNER_TEMP": str(tmp_path / "rt"),
           "GITHUB_OUTPUT": str(gh_out), "STUB_LOG": str(tmp_path / "calls"), "STUB_SCHEMA": str(schema),
           "STUB_VERSIONS": str(versions), "STUB_TESTS": str(tests), "STUB_FAILED": str(failed), "LC_ALL": "C"}
    # GitHub runs a step's `run:` as `bash -e {0}`.
    r = subprocess.run(["bash", "-e", str(script)], cwd=tmp_path, env=env, capture_output=True, text=True)
    calls = (tmp_path / "calls").read_text(encoding="utf-8").splitlines()
    return r, parse_output(gh_out.read_text(encoding="utf-8")), calls


def test_all_pass(tmp_path):
    r, out, calls = run_step(tmp_path)
    assert r.returncode == 0, r.stderr
    assert {k: out[k] for k in CODES} == {"schema": "0", "versions": "0", "tests": "0"}
    assert out["report"] == "" and len(calls) == 3


def test_one_contract_test_fails(tmp_path):
    r, out, calls = run_step(tmp_path, tests=1, failed=1)
    assert r.returncode == 0 and len(calls) == 3
    assert {k: out[k] for k in CODES} == {"schema": "0", "versions": "0", "tests": "1"}
    rep = out["report"]
    assert "Failing: `pytest tests/` (the test selection)" in rep
    assert "- `tests/test_x.py::test_case_1`" in rep and "AssertionError" not in rep
    assert "Data-pinned contract cases (for example `by_acronym`, `successors`, `valid_on`)" in rep
    assert "does not validate against" not in rep and "and 0 more" not in rep


def test_validate_fails_and_25_tests_fail_shows_the_cap(tmp_path):
    r, out, calls = run_step(tmp_path, schema=1, tests=1, failed=25)
    assert r.returncode == 0
    assert [c.split()[0] for c in calls] == ["tools/validate.py", "tools/check_version_consistency.py", "-m"]
    assert {k: out[k] for k in CODES} == {"schema": "1", "versions": "0", "tests": "1"}
    rep = out["report"]
    assert rep.splitlines()[0] == "**The data does not validate against `schema.json`.**"
    assert "Failing: `validate.py` (schema), `pytest tests/` (the test selection)" in rep
    assert "validate: bad entry XAAA" in rep
    ids = re.findall(r"^- `tests/test_x\.py::test_case_(\d+)`$", rep, re.M)
    assert ids == [str(i) for i in range(1, 21)]
    assert "- ... and 5 more" in rep


def test_a_failure_skips_nothing_after_it(tmp_path):
    r, out, calls = run_step(tmp_path, schema=2, versions=1, tests=1, failed=0)
    assert r.returncode == 0 and len(calls) == 3
    assert {k: out[k] for k in CODES} == {"schema": "2", "versions": "1", "tests": "1"}
    rep = out["report"]
    assert "Last lines of `validate`:" in rep and "Last lines of `versions`:" in rep
    assert "pytest failed without a FAILED line; its last lines:" in rep


def test_the_heredoc_delimiter_is_random(tmp_path):
    delims = set()
    for i in range(3):
        d = tmp_path / str(i)
        d.mkdir()
        run_step(d)
        delims.add(re.search(r"^report<<(\S+)$", (d / "github_output").read_text(), re.M).group(1))
    assert len(delims) == 3 and all(re.fullmatch(r"VALIDATE_[0-9a-f]{24}", x) for x in delims)
