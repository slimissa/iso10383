"""tools/check_changelog_vendors.py: a re-vendor must be named in the
release's CHANGELOG section (v1.1.8 and v1.1.10 each shipped without).

Each test builds a throwaway git repository with release tags.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import check_changelog_vendors as ccv  # noqa: E402


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                        "PATH": "/usr/bin:/bin:/usr/local/bin"})


def _write_metas(repo, versions):
    (repo / "tools").mkdir(exist_ok=True)
    for stem, v in versions.items():
        (repo / "tools" / f"{stem}_snapshot.meta.json").write_text(
            json.dumps({"source_version": v, "meta": {"source_version": v}}), encoding="utf-8")


def _commit(repo, message, tag=None):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    if tag:
        _git(repo, "tag", "-a", tag, "-m", tag)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    monkeypatch.setattr(ccv, "ROOT", tmp_path)
    return tmp_path


def _changelog(repo, body):
    (repo / "CHANGELOG.md").write_text(
        f"# Changelog\n\n## [1.0.1] - 2027-01-15\n\n{body}\n\n## [1.0.0] - 2026-12-15\n\n- first\n",
        encoding="utf-8")


def _released_then_revendored(repo):
    _write_metas(repo, {"iso3166": "1.12.13", "exchange_calendar": "2.34.0"})
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [1.0.0] - 2026-12-15\n\n- first\n")
    _commit(repo, "1.0.0", tag="v1.0.0")
    _write_metas(repo, {"iso3166": "1.15.2", "exchange_calendar": "2.34.0"})


def test_a_named_revendor_passes(repo, capsys):
    _released_then_revendored(repo)
    _changelog(repo, "### Changed\n- Re-vendored ISO 3166 1.12.13 to 1.15.2.")
    _commit(repo, "1.0.1")
    assert ccv.main(["--version", "1.0.1"]) == 0
    out = capsys.readouterr().out
    assert "OK: iso3166: source_version 1.12.13 (v1.0.0) -> 1.15.2 (HEAD), named in [1.0.1]" in out
    assert "OK: exchange_calendar: source_version 2.34.0 unchanged since v1.0.0" in out


def test_an_omitted_revendor_fails_naming_the_sibling_and_versions(repo, capsys):
    _released_then_revendored(repo)
    _changelog(repo, "### Changed\n- Data refresh.")
    _commit(repo, "1.0.1")
    assert ccv.main(["--version", "1.0.1"]) == 1
    err = capsys.readouterr().err
    assert ("FAIL: iso3166: source_version 1.12.13 (v1.0.0) -> 1.15.2 (HEAD), but "
            "CHANGELOG [1.0.1] does not name 1.12.13 or 1.15.2") in err


def test_naming_only_the_new_version_fails(repo, capsys):
    _released_then_revendored(repo)
    _changelog(repo, "### Changed\n- ISO 3166 is now 1.15.2.")
    _commit(repo, "1.0.1")
    assert ccv.main(["--version", "1.0.1"]) == 1
    assert "does not name 1.12.13" in capsys.readouterr().err


def test_a_version_inside_a_longer_one_does_not_count(repo, capsys):
    _released_then_revendored(repo)
    _changelog(repo, "### Changed\n- Versions 11.12.13 and 1.15.23 elsewhere.")
    _commit(repo, "1.0.1")
    assert ccv.main(["--version", "1.0.1"]) == 1


def test_nothing_changed_passes(repo, capsys):
    _write_metas(repo, {"iso3166": "1.15.2"})
    (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [1.0.0] - 2026-12-15\n\n- first\n")
    _commit(repo, "1.0.0", tag="v1.0.0")
    _changelog(repo, "### Changed\n- Docs only.")
    _commit(repo, "1.0.1")
    assert ccv.main(["--version", "1.0.1"]) == 0
    assert "unchanged since v1.0.0" in capsys.readouterr().out


def test_the_first_release_passes_with_a_note(repo, capsys):
    _write_metas(repo, {"iso3166": "1.15.2"})
    _changelog(repo, "### Added\n- Everything.")
    _commit(repo, "first")
    assert ccv.main(["--version", "1.0.1"]) == 0
    assert "NOTE: no release tag below v1.0.1: the first release" in capsys.readouterr().out


def test_previous_tag_is_the_highest_below_the_version(repo, capsys):
    _write_metas(repo, {"iso3166": "1.0.0"})
    _changelog(repo, "### Added\n- x")
    _commit(repo, "a", tag="v1.0.0")
    _write_metas(repo, {"iso3166": "1.1.0"})
    _commit(repo, "b", tag="v0.9.10")   # lower version, later tag: ignored
    assert ccv.previous_tag((1, 0, 1)) == "v1.0.0"
    assert ccv.previous_tag((1, 0, 0)) == "v0.9.10"
    assert ccv.previous_tag((0, 9, 10)) is None


def test_a_missing_section_cannot_run(repo, capsys):
    _released_then_revendored(repo)
    _commit(repo, "x")
    assert ccv.main(["--version", "1.0.1"]) == 2
    assert "cannot run: CHANGELOG.md has no [1.0.1] section" in capsys.readouterr().err


def test_release_sh_runs_it_as_a_gate():
    text = (ROOT / "scripts" / "release.sh").read_text(encoding="utf-8")
    assert 'gate python3 tools/check_changelog_vendors.py --version "$VERSION"' in text
