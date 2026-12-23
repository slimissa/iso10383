"""tools/check_interpreter.py: the release's interpreter preflight.

The module list comes from requirements-dev.txt; the interpreter must be
the repository's .venv (CONTRIBUTING.md, Getting started).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_interpreter as ci  # noqa: E402


def test_requirement_names_come_from_requirements_dev():
    names = ci.requirement_names((ROOT / "requirements-dev.txt").read_text(encoding="utf-8"))
    assert names == ["jsonschema", "pandas", "pyarrow", "pytest", "pyyaml"]


def test_requirement_names_skip_options_comments_and_markers():
    text = "# c\n-c constraints.txt\n-r other.txt\nfoo>=1.0  # x\nBar_baz[extra]==2; python_version>'3'\n\n"
    assert ci.requirement_names(text) == ["foo", "Bar_baz"]


def test_pyyaml_imports_as_yaml():
    assert "yaml" in ci.import_names("pyyaml")
    assert ci.import_names("PyYAML") == ci.import_names("pyyaml")


def test_wrong_prefix_names_the_interpreter(tmp_path):
    f = ci.check(tmp_path, "/usr", "/usr/bin/python3", "")
    assert len(f) == 1
    assert "/usr/bin/python3" in f[0] and str((tmp_path / ".venv").resolve()) in f[0]


def test_missing_distribution_is_named(tmp_path):
    f = ci.check(tmp_path, str(tmp_path / ".venv"), "/x/python3",
                 "-c constraints.txt\nno-such-distribution-xyz>=1\n")
    assert f == ["no-such-distribution-xyz (requirements-dev.txt) is not installed for /x/python3"]


def test_right_prefix_and_installed_modules_pass(tmp_path):
    assert ci.check(tmp_path, str(tmp_path / ".venv"), "/x/python3", "pytest>=8\n") == []
