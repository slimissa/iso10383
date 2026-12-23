"""CI supply-chain pins (ADR 0016), modelled on ISO 4217's
tests/test_ci_supply_chain.py.

An action referenced by a movable tag or branch changes what CI runs
without a commit here. These tests read the workflow files as text and
fail if a tag, a branch or an uncommented SHA comes back.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))

# The pins, with how each was obtained: the ISO 4217 pins (slimissa/iso4217
# main, 2026-12-22) verbatim, each SHA re-read with `git ls-remote --tags`;
# create-pull-request's v8.1.4 is a lightweight tag on this commit.
# install-action v2.91.7 (2026-12-22) is the newest v2 tag whose
# manifests/cargo-audit.json has a prebuilt 0.23.0 for x86_64 Linux
# (x86_64_linux_musl); v2.87.26's has no 0.23.0. Lightweight tag; SHA
# from `git ls-remote --tags`.
PINS = {
    "actions/checkout": ("3d3c42e5aac5ba805825da76410c181273ba90b1", "v7.0.1"),
    "actions/setup-python": ("5fda3b95a4ea91299a34e894583c3862153e4b97", "v7.0.0"),
    "actions/setup-node": ("949feb2413d6458794dcd2491c4babbbce0c15c1", "v7.1.0"),
    "actions/setup-go": ("b7ad1dad31e06c5925ef5d2fc7ad053ef454303e", "v7.0.0"),
    "dtolnay/rust-toolchain": ("d915a31d3cb64096b97269d1c7dd6373c82e7d31", "master"),
    "taiki-e/install-action": ("4fead11d320dd82fe0017341561c0da863a5896b", "v2.91.7"),
    "peter-evans/create-pull-request": ("197560e40247a4a511e4a792e6dbcfbcabd37b03", "v8.1.4"),
}


def _uses():
    for path in WORKFLOWS:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = re.search(r"\buses:\s*(\S+)(.*)$", line)
            if m and "@" in m.group(1):
                yield path.name, number, line.strip(), m.group(1), m.group(2)


def test_every_action_is_a_full_sha_with_a_version_comment():
    bad, seen = [], 0
    for name, number, line, ref, rest in _uses():
        seen += 1
        action = ref.split("@", 1)[0]
        comment = r"\s+# master\s*" if action == "dtolnay/rust-toolchain" else r"\s+# v\d+(\.\d+)*\s*"
        if not re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref) or not re.fullmatch(comment, rest):
            bad.append(f"{name}:{number}: {line}")
    assert seen >= 30, f"only {seen} `uses:` lines found; the test is not reading the workflows"
    assert not bad, "unpinned or uncommented actions:\n" + "\n".join(bad)


def test_no_action_is_referenced_by_a_tag_or_branch():
    for name, number, line, ref, _ in _uses():
        assert not re.search(r"@(v\d+(\.\d+)*|stable|main|master|latest)$", ref), f"{name}:{number}: {line}"


def test_each_action_uses_the_recorded_pin():
    seen = set()
    for name, number, line, ref, rest in _uses():
        action, sha = ref.split("@", 1)
        assert action in PINS, f"{name}:{number}: {action} has no recorded pin"
        assert (sha, rest.strip().removeprefix("# ")) == PINS[action], f"{name}:{number}: {line}"
        seen.add(action)
    assert seen == set(PINS)


def test_setup_go_never_caches():
    """The Go wrapper has no go.sum, so setup-go's cache had nothing to key on."""
    count = 0
    for path in WORKFLOWS:
        for job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].values():
            for step in job["steps"]:
                if str(step.get("uses", "")).startswith("actions/setup-go@"):
                    count += 1
                    assert step.get("with", {}).get("cache") is False, f"{path.name}: {step}"
                    # An audit of the runner's cached Go audited go1.27.4 while go1.27.5
                    # fixed GO-2026-7038 (first CI run, 2026-12-22): always the newest patch.
                    assert step.get("with", {}).get("check-latest") is True, f"{path.name}: {step}"
                if str(step.get("uses", "")).startswith("dtolnay/rust-toolchain@"):
                    # The master branch of the action takes the toolchain as an input.
                    assert step.get("with", {}).get("toolchain"), f"{path.name}: {step}"
    assert count >= 4


def test_pip_never_upgrades_itself_and_npm_installs_nothing():
    for path in WORKFLOWS:
        text = path.read_text(encoding="utf-8")
        assert "--upgrade pip" not in text, path.name
        assert "npm install" not in text and "npm ci" not in text, path.name
