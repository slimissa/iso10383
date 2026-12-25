"""ADR 0016, decision 4: every wrapper suite runs on its declared minimum and
on the current version of its language, on pinned runners.

The minimums are read from the manifests, so the matrix cannot drift from
what the wrappers promise. "Current" is a value set in each session that
touches CI (checked against the release pages), not a floating tag.
"""
import json
import re
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
VALIDATE = yaml.safe_load((ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"))


def _entries():
    return VALIDATE["jobs"]["check-wrappers"]["strategy"]["matrix"]["include"]


def declared_minimums():
    w = ROOT / "wrappers"
    py = tomllib.loads((w / "python" / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
    node = json.loads((w / "javascript" / "package.json").read_text(encoding="utf-8"))["engines"]["node"]
    go = re.search(r"(?m)^go (\S+)$", (w / "go" / "go.mod").read_text(encoding="utf-8")).group(1)
    rust = tomllib.loads((w / "rust" / "Cargo.toml").read_text(encoding="utf-8"))["package"]["rust-version"]
    return {"python": py.removeprefix(">="), "javascript": node.removeprefix(">="), "go": go, "rust": rust}


def test_each_language_has_exactly_a_minimum_and_a_current_entry():
    by = {}
    for e in _entries():
        by.setdefault(e["lang"], {})[e["tier"]] = str(e["version"])
    assert sorted(by) == ["go", "javascript", "python", "rust"]
    for lang, tiers in by.items():
        assert sorted(tiers) == ["current", "minimum"], lang


def test_the_minimum_entries_are_the_declared_minimums():
    mins = {e["lang"]: str(e["version"]) for e in _entries() if e["tier"] == "minimum"}
    assert mins == declared_minimums() == {"python": "3.11", "javascript": "22", "go": "1.26", "rust": "1.71"}


def test_the_current_entries_are_newer_than_the_minimums_and_rust_is_stable():
    cur = {e["lang"]: str(e["version"]) for e in _entries() if e["tier"] == "current"}
    assert cur["rust"] == "stable"
    key = lambda v: tuple(int(x) for x in v.split("."))
    mins = declared_minimums()
    for lang in ("python", "javascript", "go"):
        assert key(cur[lang]) > key(mins[lang]), lang


def test_cross_language_runs_the_current_versions():
    cur = {e["lang"]: str(e["version"]) for e in _entries() if e["tier"] == "current"}
    steps = VALIDATE["jobs"]["check-cross-language"]["steps"]
    withs = {k: str(v) for s in steps for k, v in (s.get("with") or {}).items()}
    assert withs["python-version"] == cur["python"]
    assert withs["node-version"] == cur["javascript"]
    assert withs["go-version"] == cur["go"]


def test_every_job_runs_on_a_pinned_runner_image():
    for path in WORKFLOWS:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, job in doc["jobs"].items():
            assert job["runs-on"] == "ubuntu-24.04", f"{path.name}:{name}: {job['runs-on']}"
