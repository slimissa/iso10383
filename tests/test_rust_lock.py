"""ADR 0016: wrappers/rust/Cargo.lock is committed and every Rust build is --locked.

The lock is what `cargo audit` reads; --locked makes the tested crates the
audited ones. The lock stays in format 3 so the declared minimum Rust
(rust-version 1.71) can read it.
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUST = ROOT / "wrappers" / "rust"


def test_lock_is_tracked_and_not_ignored():
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch",
                              "wrappers/rust/Cargo.lock"], capture_output=True)
    assert tracked.returncode == 0, "wrappers/rust/Cargo.lock is not tracked"
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^wrappers/rust/Cargo\.lock\s*$", ignore)
    assert "docs/decisions/0016-dependency-audits-and-lock.md" in ignore


def test_lock_format_3_and_rust_version_declared():
    lock = (RUST / "Cargo.lock").read_text(encoding="utf-8")
    assert re.search(r"(?m)^version = 3$", lock), "format 3 (readable by Cargo >= 1.53)"
    toml = (RUST / "Cargo.toml").read_text(encoding="utf-8")
    assert re.search(r'(?m)^rust-version = "1\.71"$', toml)


def test_lock_entry_for_the_crate_matches_cargo_toml():
    toml = (RUST / "Cargo.toml").read_text(encoding="utf-8")
    version = re.search(r'(?m)^version = "([^"]+)"', toml).group(1)
    lock = (RUST / "Cargo.lock").read_text(encoding="utf-8")
    assert f'name = "iso10383-registry"\nversion = "{version}"' in lock


def test_every_cargo_build_or_test_is_locked():
    sources = {
        "validate.yml": (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8"),
        "check_cross_language.sh": (ROOT / "tools" / "check_cross_language.sh").read_text(encoding="utf-8"),
    }
    seen = 0
    for name, text in sources.items():
        # commands only: "rust (cargo test)" is a label in check_cross_language.sh
        for cmd in re.findall(r"cargo (?:build|test|clippy|run)(?!\))[^&\n'\"]*", text):
            seen += 1
            assert "--locked" in cmd, f"{name}: {cmd}"
    assert seen >= 3


def test_clippy_denies_warnings_in_ci():
    text = (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
    assert "cargo clippy --all-targets --locked -- -D warnings" in text
