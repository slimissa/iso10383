"""Every repository path the docs name in backticks exists, or is listed.

Scope: README.md, CONTRIBUTING.md and docs/**/*.md, without the
verification documents (docs/v*-verification.md, never edited after
their release) and docs/README-AUDIT-NOTES.md. Inside every inline
backtick span (fenced blocks are tests/test_readme_examples.py's), a
token that starts with tools/, tests/, scripts/, docs/, wrappers/,
schema/, .github/ or examples/ is a path:

- `path::name` is the path, and `name` must be defined in it;
- a trailing `/` is a directory;
- `*` and `...` make a pattern, which must match a file;
- `<name>` makes a template (docs/v<version>-verification.md), whose
  instances come with releases: its directory must exist;
- anything else must exist.

A path that does not exist is in ALLOWLIST as (path, file, reason),
with one of the REASONS. An allowlisted path that now exists fails, and
so does one its file no longer names: the list only shrinks by hand.
A sibling-repository path names the sibling in the same sentence,
except in written ADR text and docs/RELEASE_PATTERN.md, which are not
edited.
"""
import glob
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

REASONS = {"hypothetical example", "stated as absent", "sibling repository",
           "placeholder", "written ADR text"}

ALLOWLIST = [
    # ADR 0010, the platform charter: written ADR text, never edited.
    ("docs/coursework/", "docs/decisions/0010-platform-charter.md", "written ADR text"),
    ("docs/decisions/D18-platform-charter.md", "docs/decisions/0010-platform-charter.md",
     "written ADR text"),
    ("tools/check_amendments.py", "docs/decisions/0010-platform-charter.md", "written ADR text"),
    ("tools/set_version.py", "docs/decisions/0010-platform-charter.md", "written ADR text"),
    # ADR 0005 names the verification document by its pattern.
    ("docs/vX.Y.Z-verification.md", "docs/decisions/0005-tag-discipline.md", "placeholder"),
    # ADR 0016: the escalation tool lives in Exchange Calendar.
    ("tools/cargo_audit_escalate.py", "docs/decisions/0016-dependency-audits-and-lock.md",
     "sibling repository"),
    ("tests/test_cargo_audit_escalate.py", "docs/decisions/0016-dependency-audits-and-lock.md",
     "sibling repository"),
    # README section 22: where Exchange Calendar keeps its copy of iso10383.json.
    ("tools/iso10383_snapshot.json", "README.md", "sibling repository"),
    # The README's open item: the file does not exist, and the README says so.
    ("docs/legal/SWIFT_REDISTRIBUTION.md", "README.md", "stated as absent"),
    # "Say you want an XML export": the walk-through of adding an export.
    ("tools/export_xml.py", "CONTRIBUTING.md", "hypothetical example"),
    ("tests/test_export_xml.py", "CONTRIBUTING.md", "hypothetical example"),
    ("tools/export_xml.py", "docs/LAYERS.md", "hypothetical example"),
    ("tests/test_export_xml.py", "docs/LAYERS.md", "hypothetical example"),
    # RELEASE_PATTERN, the pattern shared by the registries: sibling tools.
    ("tools/build.py", "docs/RELEASE_PATTERN.md", "sibling repository"),
    ("tools/check_verification_doc.py", "docs/RELEASE_PATTERN.md", "sibling repository"),
    ("tools/gen_iso4217_snapshot.py", "docs/RELEASE_PATTERN.md", "sibling repository"),
    ("tools/vendor_iso3166.py", "docs/RELEASE_PATTERN.md", "sibling repository"),
]

SIBLINGS = ("ISO 3166", "ISO 4217", "Exchange Calendar", "exchange-calendar",
            "slimissa/iso3166", "slimissa/iso4217", "slimissa/exchange-calendar")
NOT_EDITED = re.compile(r"docs/decisions/0\d{3}-.*\.md|docs/RELEASE_PATTERN\.md")

SPAN = re.compile(r"(?<!`)`([^`\n]+)`(?!`)")
TOKEN = re.compile(r"(?:^|(?<=[\s(=\[,:\"']))"
                   r"((?:tools|tests|scripts|docs|wrappers|schema|\.github|examples)/[^\s`'\"),;]*)")
FENCED = re.compile(r"(?ms)^```.*?^```[ \t]*$")


def doc_files():
    docs = sorted(p for p in glob.glob("docs/**/*.md", root_dir=ROOT, recursive=True)
                  if not re.fullmatch(r"docs/v[^/]*-verification\.md", p)
                  and p != "docs/README-AUDIT-NOTES.md")
    return ["README.md", "CONTRIBUTING.md"] + docs


def references(text):
    """(line number, token) for every path token in an inline backtick span."""
    text = FENCED.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for span in SPAN.findall(line):
            out += [(n, t.rstrip(".:")) for t in TOKEN.findall(span)]
    return out


def resolves(token, root=ROOT):
    """True if the path (or pattern, or path::name) exists in the tree."""
    path, _, name = token.partition("::")
    if "<" in path:
        # A template such as docs/v<version>-verification.md: its
        # instances come and go with releases, its directory must exist.
        return (root / path[:path.index("<")].rpartition("/")[0]).is_dir()
    if re.search(r"[*\[]|\.\.\.|…", path):
        pattern = re.sub(r"(\.\.\.|…)/", "**/", path)
        return bool(glob.glob(pattern, root_dir=root, recursive=True))
    target = root / path
    if path.endswith("/"):
        return target.is_dir()
    if not target.exists():
        return False
    if name:
        text = target.read_text(encoding="utf-8")
        return re.search(rf"^\s*(?:def|class)\s+{re.escape(name)}\b|^{re.escape(name)}\s*[:=]",
                         text, re.M) is not None
    return True


def problems(refs_by_file, allowlist, root=ROOT):
    """Failure messages for the references and the allowlist."""
    listed = {(p, f) for p, f, _ in allowlist}
    out = []
    for f, refs in refs_by_file.items():
        for n, tok in refs:
            if (tok, f) not in listed and not resolves(tok, root):
                out.append(f"{f}:{n}: `{tok}` does not exist and is not in ALLOWLIST")
    for p, f, reason in allowlist:
        if reason not in REASONS:
            out.append(f"ALLOWLIST ({p}, {f}): unknown reason {reason!r}")
        if resolves(p, root):
            out.append(f"ALLOWLIST ({p}, {f}): {p} exists now; remove the entry")
        if p not in {t for _, t in refs_by_file.get(f, [])}:
            out.append(f"ALLOWLIST ({p}, {f}): {f} no longer names {p}; remove the entry")
    return out


def sentence_around(text, needle):
    i = text.index(needle)
    start = max(text.rfind(". ", 0, i), text.rfind("\n\n", 0, i)) + 1
    ends = [e for e in (text.find(". ", i), text.find("\n\n", i)) if e != -1]
    return text[start:min(ends) if ends else len(text)]


REFS = {f: references((ROOT / f).read_text(encoding="utf-8")) for f in doc_files()}


def test_every_backticked_path_exists_or_is_allowlisted():
    assert problems(REFS, ALLOWLIST) == []


def test_the_scan_sees_paths_symbols_and_patterns():
    tokens = {t for refs in REFS.values() for _, t in refs}
    assert sum(len(r) for r in REFS.values()) > 500
    assert "tools/validate.py::KNOWN_EXCHANGE_CALENDAR_GAPS" in tokens
    assert ".github/workflows/*.yml" in tokens
    assert "docs/v<version>-verification.md" in tokens


def test_verification_docs_and_audit_notes_are_out_of_scope():
    files = doc_files()
    assert "docs/README-AUDIT-NOTES.md" not in files
    assert not [f for f in files if re.fullmatch(r"docs/v.*-verification\.md", f)]
    assert "docs/decisions/0016-dependency-audits-and-lock.md" in files


def test_every_reason_is_a_known_reason():
    assert {r for _, _, r in ALLOWLIST} <= REASONS


def test_sibling_paths_name_the_sibling_in_their_sentence():
    for path, f, reason in ALLOWLIST:
        if reason != "sibling repository" or NOT_EDITED.fullmatch(f):
            continue
        text = (ROOT / f).read_text(encoding="utf-8")
        sentence = sentence_around(text, f"`{path}")
        assert any(s in sentence for s in SIBLINGS), f"{f}: {sentence!r}"


# --- The checks fail when they should --------------------------------------

def test_a_new_missing_path_fails():
    refs = dict(REFS)
    refs["README.md"] = REFS["README.md"] + [(9999, "tools/no_such_tool.py")]
    assert problems(refs, ALLOWLIST) == [
        "README.md:9999: `tools/no_such_tool.py` does not exist and is not in ALLOWLIST"]


def test_an_undefined_symbol_fails():
    assert resolves("tools/validate.py::KNOWN_EXCHANGE_CALENDAR_GAPS")
    assert not resolves("tools/validate.py::NO_SUCH_NAME")


def test_an_allowlisted_path_that_now_exists_fails(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "export_xml.py").write_text("", encoding="utf-8")
    refs = {"CONTRIBUTING.md": [(1, "tools/export_xml.py")]}
    entry = [("tools/export_xml.py", "CONTRIBUTING.md", "hypothetical example")]
    assert problems(refs, entry, tmp_path) == [
        "ALLOWLIST (tools/export_xml.py, CONTRIBUTING.md): tools/export_xml.py exists now; "
        "remove the entry"]


def test_an_allowlisted_path_no_longer_named_fails(tmp_path):
    entry = [("tools/export_xml.py", "CONTRIBUTING.md", "hypothetical example")]
    assert problems({"CONTRIBUTING.md": []}, entry, tmp_path) == [
        "ALLOWLIST (tools/export_xml.py, CONTRIBUTING.md): CONTRIBUTING.md no longer names "
        "tools/export_xml.py; remove the entry"]


def test_an_unknown_reason_fails(tmp_path):
    entry = [("tools/x.py", "README.md", "because")]
    assert problems({"README.md": [(1, "tools/x.py")]}, entry, tmp_path) == [
        "ALLOWLIST (tools/x.py, README.md): unknown reason 'because'"]


@pytest.mark.parametrize("token,ok", [
    ("tools/", True), ("tools/validate.py/", False), (".github/workflows/*.yml", True),
    ("tools/<sibling>_snapshot.json", True), ("docs/v<version>-verification-errata.md", True),
    ("docs/no_such_dir/v<version>.md", False),
    ("wrappers/*/.../iso10383.json", True), ("tools/no_such_*.py", False),
])
def test_patterns_and_directories_resolve(token, ok):
    assert resolves(token) is ok


def test_references_skip_fenced_blocks_and_find_paths_in_commands():
    text = ("Run `python3 tools/validate.py --strict` or `tools/x.py`.\n"
            "```bash\n`tools/in_a_fence.py`\n```\n`see docs/`\n")
    assert references(text) == [(1, "tools/validate.py"), (1, "tools/x.py"), (5, "docs/")]
