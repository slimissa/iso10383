"""ADR 0016: the JavaScript, Python and Go wrappers declare no third-party
dependency, so they have nothing for an audit to read. These tests fail the
day one is added: the first dependency must come with its audit.

Also checks that validate.yml runs the audits that do have input.
"""
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WRAPPERS = ROOT / "wrappers"
ADD_AN_AUDIT = "a wrapper gained a dependency: add its audit to validate.yml and ADR 0016"


def test_package_json_declares_no_dependencies():
    pkg = json.loads((WRAPPERS / "javascript" / "package.json").read_text(encoding="utf-8"))
    for key in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies",
                "bundleDependencies", "bundledDependencies"):
        assert not pkg.get(key), f"package.json {key}: {ADD_AN_AUDIT}"
    assert not (WRAPPERS / "javascript" / "package-lock.json").exists()


def test_pyproject_declares_no_runtime_dependencies():
    project = tomllib.loads((WRAPPERS / "python" / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert not project.get("dependencies"), f"pyproject.toml [project] dependencies: {ADD_AN_AUDIT}"
    assert "dependencies" not in project.get("dynamic", []), ADD_AN_AUDIT


def test_go_mod_has_no_require():
    gomod = (WRAPPERS / "go" / "go.mod").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*require\b", gomod), f"go.mod require: {ADD_AN_AUDIT}"
    assert not (WRAPPERS / "go" / "go.sum").exists()


def test_the_push_audits_run_in_validate_yml():
    text = (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
    for needle in ("run: cargo audit", "govulncheck\" ./...", "go vet ./...",
                   "pip-audit -r requirements-dev.txt --strict",
                   "cargo clippy --all-targets --locked -- -D warnings"):
        assert needle in text, needle
