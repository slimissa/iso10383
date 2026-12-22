"""Tests for the checking tools other than check_release_claims.py.

Each test pins one way a check used to pass because it could not see the
defect: an unclosed code fence, a snapshot whose metadata disagrees with
it, a Parquet footer that was skipped when pyarrow was missing. The
release-claims checker has its own file, test_check_release_claims.py.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import check_mojibake  # noqa: E402
import check_snapshot_freshness  # noqa: E402
import check_version_consistency  # noqa: E402

FENCE = "`" * 3


def test_odd_fence_count_is_detected(tmp_path, capsys):
    bad = tmp_path / "bad.md"
    bad.write_text(f"{FENCE}python\nprint(1)\n\nprose after the fence\n",
                   encoding="utf-8")
    assert check_mojibake.count_fences(bad) == 1
    assert check_mojibake.main(["--path", str(tmp_path)]) == 1
    assert "bad.md" in capsys.readouterr().out

    bad.write_text(f"{FENCE}python\nprint(1)\n{FENCE}\n", encoding="utf-8")
    assert check_mojibake.count_fences(bad) == 2
    assert check_mojibake.main(["--path", str(tmp_path)]) == 0

    # The skip marker opts a file out of both rules.
    bad.write_text("# mojibake-scan: skip\n" + FENCE + "python\n",
                   encoding="utf-8")
    assert check_mojibake.count_fences(bad) is None


def test_snapshot_meta_version_mismatch_is_detected(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(check_snapshot_freshness, "TOOLS", tmp_path)
    snap = tmp_path / "x_snapshot.json"
    meta = tmp_path / "x_snapshot.meta.json"
    snap.write_text(json.dumps({"source_version": "1.0.0", "count": 0}),
                    encoding="utf-8")
    meta.write_text(json.dumps({"source_version": "2.0.0",
                                "meta": {"review_by": "2999-01-01"}}),
                    encoding="utf-8")

    assert check_snapshot_freshness.main(["--today", "2026-01-01"]) == 1
    err = capsys.readouterr().err
    assert "source_version mismatch" in err
    assert "1.0.0" in err and "2.0.0" in err

    meta.write_text(json.dumps({"source_version": "1.0.0",
                                "meta": {"review_by": "2999-01-01"}}),
                    encoding="utf-8")
    assert check_snapshot_freshness.main(["--today", "2026-01-01"]) == 0


def test_unreadable_parquet_fails_instead_of_skipping(
        monkeypatch, capsys):
    # A None entry in sys.modules makes `import pyarrow.parquet` raise
    # ImportError, which is what a runner without pyarrow sees.
    monkeypatch.setitem(sys.modules, "pyarrow", None)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", None)

    with pytest.raises(check_version_consistency.SiteUnreadable):
        check_version_consistency.read_parquet_version()

    assert check_version_consistency.main() == 1
    assert "iso10383.parquet" in capsys.readouterr().err


# --- shell scripts ---------------------------------------------------------

import os  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402


def _toolchain_free_path(tmp_path):
    """A PATH with python3, node and the bare minimum: no cargo, no go."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    # A symlink loses venv detection (the temp dir's python3 cannot
    # import the venv's packages). A shell shim that execs the real
    # interpreter preserves sys.prefix and site-packages.
    interp = bindir / "python3"
    interp.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    interp.chmod(0o755)
    for tool in ("bash", "dirname", "node", "env"):
        found = shutil.which(tool)
        if found:
            (bindir / tool).symlink_to(found)
    return str(bindir)


def _run_cross_language(tmp_path, *args):
    env = {**os.environ, "PATH": _toolchain_free_path(tmp_path)}
    return subprocess.run(
        [shutil.which("bash"), str(ROOT / "tools" / "check_cross_language.sh"),
         *args],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=300,
    )


def test_cross_language_reports_skips_instead_of_claiming_agreement(tmp_path):
    r = _run_cross_language(tmp_path)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "SKIP: cargo not installed" in out
    assert "SKIP: go not installed" in out
    assert "skipped (SKIP:" in out
    assert "all wrappers agree" not in out


def test_cross_language_strict_fails_when_a_suite_is_skipped(tmp_path):
    r = _run_cross_language(tmp_path, "--strict")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "--strict requires every suite to run" in r.stdout


def test_release_tag_keeps_hash_lines(tmp_path):
    """The tag command in release.sh must not strip lines starting with #."""
    lines = (ROOT / "scripts" / "release.sh").read_text(
        encoding="utf-8").splitlines()
    tag_lines = [ln.strip() for ln in lines if ln.strip().startswith("run git tag")]
    assert len(tag_lines) == 1, tag_lines

    msg = tmp_path / "message.txt"
    msg.write_text("Release v9.9.9\n\n### Fixed\n\n- a thing\n",
                   encoding="utf-8")
    cmd = (tag_lines[0].replace("run ", "", 1)
           .replace('"v$VERSION"', "v9.9.9")
           .replace('"$TAG_MSG_FILE"', str(msg)))

    repo = tmp_path / "repo"
    repo.mkdir()
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "c"]):
        subprocess.run(["git", *args], cwd=repo, env=env, check=True)
    subprocess.run(shlex.split(cmd), cwd=repo, env=env, check=True)
    body = subprocess.run(["git", "cat-file", "-p", "v9.9.9"], cwd=repo,
                          capture_output=True, text=True, check=True).stdout
    assert "### Fixed" in body


# --- generator --check tests (offline, no network) ----------------------

import importlib.util  # noqa: E402


def _load_tool(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_iso_build_snapshot_is_pure_and_sorted():
    mod = _load_tool("gen_iso3166_snapshot")
    snap = mod.build_snapshot("1.6.9", ["US", "GB", "FR"])
    assert snap["source_version"] == "1.6.9"
    assert snap["count"] == 3
    assert snap["alpha_2_set"] == ["US", "GB", "FR"]


def test_iso_render_is_deterministic():
    mod = _load_tool("gen_iso3166_snapshot")
    a = mod.build_snapshot("1.6.9", ["US", "GB"])
    b = mod.build_snapshot("1.6.9", ["US", "GB"])
    assert mod.render(a) == mod.render(b)
    assert mod.render(a).endswith("\n")


def test_ec_build_snapshot_is_pure_and_sorted():
    mod = _load_tool("gen_exchange_calendar_snapshot")
    snap = mod.build_snapshot("2.15.4", ["XNYS", "XLON", "XTKS"])
    assert snap["count"] == 3
    assert snap["mics"] == ["XNYS", "XLON", "XTKS"]


def test_ec_render_is_deterministic():
    mod = _load_tool("gen_exchange_calendar_snapshot")
    a = mod.build_snapshot("2.15.4", ["XNYS", "XLON"])
    b = mod.build_snapshot("2.15.4", ["XNYS", "XLON"])
    assert mod.render(a) == mod.render(b)


# --- a sibling comparison that cannot run must fail, not pass -------------

import check_exchange_calendar_current  # noqa: E402
import check_iso3166_current  # noqa: E402


def _network_down(*args, **kwargs):
    raise OSError("network down")


def _tag(version):
    """Fake tag discovery: the sibling's latest release tag is v<version>."""
    return lambda repo_url: f"v{version}"


def test_iso3166_current_fails_when_sibling_unreachable(monkeypatch, capsys):
    monkeypatch.setattr(check_iso3166_current.sibling_tags,
                        "latest_semver_tag", _tag("1.12.13"))
    monkeypatch.setattr(check_iso3166_current.urllib.request, "urlopen",
                        _network_down)
    assert check_iso3166_current.main(["--strict"]) == 1
    err = capsys.readouterr().err
    assert "sibling unreachable" in err and "--advisory" in err


def test_iso3166_current_advisory_tolerates_unreachable(monkeypatch, capsys):
    monkeypatch.setattr(check_iso3166_current.sibling_tags,
                        "latest_semver_tag", _tag("1.12.13"))
    monkeypatch.setattr(check_iso3166_current.urllib.request, "urlopen",
                        _network_down)
    assert check_iso3166_current.main(["--strict", "--advisory"]) == 0
    assert "sibling unreachable" in capsys.readouterr().err


def test_exchange_calendar_current_fails_when_sibling_unreachable(
        monkeypatch, capsys):
    monkeypatch.setattr(check_exchange_calendar_current.subprocess, "run",
                        _network_down)
    assert check_exchange_calendar_current.main(["--strict"]) == 1
    err = capsys.readouterr().err
    assert "sibling unreachable" in err and "--advisory" in err


def test_exchange_calendar_current_advisory_tolerates_unreachable(
        monkeypatch, capsys):
    monkeypatch.setattr(check_exchange_calendar_current.subprocess, "run",
                        _network_down)
    assert check_exchange_calendar_current.main(["--strict", "--advisory"]) == 0
    assert "sibling unreachable" in capsys.readouterr().err


import pytest as _pytest


@_pytest.mark.parametrize("stem", ["iso3166_snapshot", "exchange_calendar_snapshot"])
def test_meta_snapshot_sha256_matches_the_file(stem):
    import hashlib
    import json
    from pathlib import Path
    tools = Path(__file__).resolve().parent.parent / "tools"
    meta = json.loads((tools / f"{stem}.meta.json").read_text(encoding="utf-8"))
    actual = hashlib.sha256((tools / f"{stem}.json").read_bytes()).hexdigest()
    assert meta["snapshot_sha256"] == actual


def test_exchange_calendar_fail_on_version_drift(monkeypatch, capsys):
    import json
    from pathlib import Path
    mod = check_exchange_calendar_current
    mics = json.loads(mod.SNAPSHOT.read_text(encoding="utf-8"))["mics"]

    def fake_run(cmd, **kwargs):
        td = Path(cmd[-1])
        (td / "exchanges").mkdir(parents=True, exist_ok=True)
        for m in mics:
            (td / "exchanges" / f"{m}.json").write_text(
                json.dumps({"mic": m}), encoding="utf-8")
        (td / "calendar.json").write_text(
            json.dumps({"meta": {"version": "99.0.0"}}), encoding="utf-8")

    monkeypatch.setattr(mod.sibling_tags, "latest_semver_tag", _tag("99.0.0"))
    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    assert mod.main(["--strict", "--fail-on-version-drift"]) == 1
    assert "FAIL: version drift" in capsys.readouterr().err
    assert mod.main(["--strict"]) == 0


def test_iso3166_fail_on_version_drift(monkeypatch, capsys):
    import io
    import json
    mod = check_iso3166_current
    codes = json.loads(mod.SNAPSHOT.read_text(encoding="utf-8"))["alpha_2_set"]
    body = json.dumps({"countries": {"active": [{"alpha_2": c} for c in codes]},
                       "meta": {"version": "99.0.0"}}).encode()

    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(mod.sibling_tags, "latest_semver_tag", _tag("99.0.0"))
    monkeypatch.setattr(mod.urllib.request, "urlopen", lambda *a, **k: R(body))
    assert mod.main(["--strict", "--fail-on-version-drift"]) == 1
    assert "FAIL: version drift" in capsys.readouterr().err
    assert mod.main(["--strict"]) == 0


# --- Release day = heading day (check_version_consistency.py release mode) ---

def _changelog(tmp_path, monkeypatch, heading):
    (tmp_path / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [Unreleased]\n\nNothing yet.\n\n{heading}\n\n### Added\n- x\n\n"
        "## [1.0.0] - 2026-01-01\n\n### Added\n- y\n", encoding="utf-8")
    monkeypatch.setattr(check_version_consistency, "ROOT", tmp_path)


def _released(version, date):
    return check_version_consistency.main(
        ["--released-heading", version, "--release-date", date])


def test_release_heading_date_matches(tmp_path, monkeypatch, capsys):
    _changelog(tmp_path, monkeypatch, "## [1.2.3] - 2027-01-15")
    assert _released("1.2.3", "2027-01-15") == 0
    assert "OK: [1.2.3] - 2027-01-15 is the release date (UTC)" in capsys.readouterr().out


def test_release_heading_date_differs(tmp_path, monkeypatch, capsys):
    """v1.1.7: heading 2026-11-12, tagged 2026-11-13."""
    _changelog(tmp_path, monkeypatch, "## [1.1.7] - 2026-11-12")
    assert _released("1.1.7", "2026-11-13") == 1
    err = capsys.readouterr().err
    assert "dated 2026-11-12" in err and "2026-11-13" in err


@pytest.mark.parametrize("heading", [
    "## [1.2.3] - TBD", "## [1.2.3] - YYYY-MM-DD", "## [1.2.3] - 2027-02-30",
    "## [1.2.3]", "## [1.2.3] — 2027-01-15", "## [1.2.3] - 2027-01-15 (draft)",
])
def test_release_heading_without_a_real_date_fails(tmp_path, monkeypatch, capsys, heading):
    _changelog(tmp_path, monkeypatch, heading)
    assert _released("1.2.3", "2027-01-15") == 1
    assert "does not end in a real date" in capsys.readouterr().err


def test_release_heading_missing_section_fails(tmp_path, monkeypatch, capsys):
    _changelog(tmp_path, monkeypatch, "## [1.2.3] - 2027-01-15")
    assert _released("1.2.4", "2027-01-15") == 1
    assert "has no [1.2.4] section" in capsys.readouterr().err


def test_release_heading_needs_a_real_release_date(tmp_path, monkeypatch, capsys):
    _changelog(tmp_path, monkeypatch, "## [1.2.3] - 2027-01-15")
    assert _released("1.2.3", "TBD") == 2
    with pytest.raises(SystemExit) as exc:
        check_version_consistency.main(["--released-heading", "1.2.3"])
    assert exc.value.code == 2


def test_version_consistency_fails_when_the_rust_lock_lags(monkeypatch, capsys):
    """ADR 0016: the lock's own entry must follow Cargo.toml (--locked builds)."""
    assert check_version_consistency.read_cargo_lock_self_version() == \
        check_version_consistency.read_cargo_version()
    monkeypatch.setattr(check_version_consistency, "read_cargo_lock_self_version", lambda: "0.0.0")
    assert check_version_consistency.main() == 1
    assert "Cargo.lock must exist and its iso10383-registry entry" in capsys.readouterr().err
