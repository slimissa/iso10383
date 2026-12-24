"""Counts in the prose are derived from the tree, never typed and forgotten.

Each count is computed from the files it counts:

  workflows            .github/workflows/*.yml
  per-push workflows   the workflows whose `on:` has `push`
  scheduled workflows  the workflows whose `on:` has `schedule`
  jobs                 the keys of `jobs:` in validate.yml
  written ADRs         docs/decisions/[0-9][0-9][0-9][0-9]-*.md
  reserved ADRs        rows of the ADR index whose status is Reserved
  gates                `gate ` lines in scripts/release.sh: one
                       `[dry-run]` line each, one line each in the
                       verification document
  wrappers             wrappers/*/ with a package manifest
  flat exports         the exporters' outputs (export_csv.OUTPUTS,
                       export_sql.DIALECTS, export_parquet's file)

In README.md, CONTRIBUTING.md, docs/decisions/README.md and
docs/LAYERS.md, every `<number> <noun>` with a noun these counts use
(digits, or one to twenty in words, any case, up to two of the words
in ADJECTIVES between) is either classified by CLASSIFY and must equal
its count, or is in ALLOWLIST with the reason it means something else.
Two phrasings have their own pattern: the ADR index's "One more number,
... is reserved" (or "<n> more numbers, ... are reserved") and the README workflow table's "<n>, below" for
validate.yml's jobs. An allowlist entry that matches nothing fails.
"""
import ast
import glob
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
FILES = ["README.md", "CONTRIBUTING.md", "docs/decisions/README.md", "docs/LAYERS.md"]

WORDS = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
         "eighteen", "nineteen", "twenty", "twenty-one", "twenty-two", "twenty-three",
         "twenty-four", "twenty-five", "twenty-six", "twenty-seven", "twenty-eight", "twenty-nine"]
# Longest first, so "twenty-one" is not read as "twenty" followed by "-one".
WORD_ALT = "|".join(sorted(WORDS, key=len, reverse=True))
ADJECTIVES = ["CI", "flat", "language", "wrapper", "release", "written", "Python", "per-push",
              "bundled", "export", "more"]
NOUNS = ["workflows?", "per push", "jobs?", "ADRs?", "reserved", "scheduled", "gates?", "checks?",
         "wrappers?", "exports?"]

NUMBER = r"(?<![\w.,/#-])(?P<n>\d+|" + WORD_ALT + r")"
SEP = r"[ \t\[\]`]+"
OCCURRENCE = re.compile(
    NUMBER + r"(?P<mid>(?:" + SEP + r"(?:" + "|".join(ADJECTIVES) + r")){0,2})"
    + SEP + r"(?P<noun>" + "|".join(NOUNS) + r")\b", re.I)
# The ADR index says "One more number, `0014`, is reserved" (or, with more,
# "Two more numbers, ..., are reserved").
RESERVED_SENTENCE = re.compile(r"(?P<n>" + WORD_ALT + r") more numbers?, [^.]*?, (?:are|is) reserved",
                               re.I)
# The README's workflow table gives validate.yml's jobs as "eight, below".
VALIDATE_ROW = re.compile(r"\| \*\*`validate\.yml`\*\* \|[^|\n]*\| (?P<n>" + WORD_ALT
                          + r"), below \|", re.I)


def value(word):
    return int(word) if word.isdigit() else WORDS.index(word.lower()) + 1


# --- The counts -------------------------------------------------------------

def _workflows():
    out = {}
    for p in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        out[p.name] = doc.get("on", doc.get(True)) or {}   # YAML 1.1 reads `on` as True
    return out


def _dict_keys(path, name):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return [ast.literal_eval(k) for k in node.value.keys]
    raise AssertionError(f"{name} not found in {path}")


def derived():
    flows = _workflows()
    jobs = yaml.safe_load((ROOT / ".github/workflows/validate.yml").read_text(encoding="utf-8"))["jobs"]
    index = (ROOT / "docs/decisions/README.md").read_text(encoding="utf-8")
    parquet = re.findall(r'default=Path\("([^"]+\.parquet)"\)',
                         (ROOT / "tools/export_parquet.py").read_text(encoding="utf-8"))
    manifests = ("package.json", "pyproject.toml", "Cargo.toml", "go.mod")
    return {
        "workflows": len(flows),
        "per-push workflows": sum("push" in on for on in flows.values()),
        "scheduled workflows": sum("schedule" in on for on in flows.values()),
        "jobs": len(jobs),
        "written ADRs": len(glob.glob("docs/decisions/[0-9][0-9][0-9][0-9]-*.md", root_dir=ROOT)),
        "reserved ADRs": len(re.findall(r"(?m)^\| \d{4} \|[^|\n]*\| Reserved\b", index)),
        "gates": len(re.findall(r"(?m)^gate ",
                                (ROOT / "scripts/release.sh").read_text(encoding="utf-8"))),
        "wrappers": sum(any((d / m).exists() for m in manifests)
                        for d in (ROOT / "wrappers").iterdir() if d.is_dir()),
        "flat exports": (len(_dict_keys("tools/export_csv.py", "OUTPUTS"))
                         + len(_dict_keys("tools/export_sql.py", "DIALECTS")) + len(parquet)),
    }


# --- What each occurrence counts --------------------------------------------

def classify(mid, noun):
    """The count an occurrence states, or None if CLASSIFY has no rule."""
    mid, noun = mid.lower().split(), noun.lower()
    if noun == "per push":
        return "per-push workflows"
    if noun.startswith("workflow"):
        return "per-push workflows" if "per-push" in mid else "workflows"
    if noun == "scheduled":
        return "scheduled workflows"
    if noun.startswith("job"):
        return "jobs"
    if noun.startswith("adr"):
        return "written ADRs"
    if noun == "reserved":
        return "reserved ADRs"
    if noun.startswith(("gate", "check")) and mid in ([], ["release"]):
        return "gates"
    if noun.startswith("wrapper") and mid in ([], ["language"]):
        return "wrappers"
    if noun.startswith("export") and mid == ["flat"]:
        return "flat exports"
    return None


# (file, occurrence text, reason): an occurrence that is not the count
# its noun suggests.
ALLOWLIST = [
    ("README.md", "38 Python wrapper", "a test count: the Python wrapper's 38 tests"),
    ("README.md", "4217 check", "ISO 4217, a standard's number"),
    ("README.md", "one `Scheduled", "one issue per failing audit, titled `Scheduled <name> audit failing`"),
    ("README.md", "one job", "one job per audit tool in scheduled-audits.yml, not validate.yml's jobs"),
    ("README.md", "0014 reserved", "the ADR number 0014, not a count"),
    ("README.md", "8 wrapper", "sync_wrappers' copy count: four wrappers, two bundled files each"),
    ("docs/LAYERS.md", "8 wrapper", "sync_wrappers' copy count: four wrappers, two bundled files each"),
    ("CONTRIBUTING.md", "three export",
     "the export tools' --check modes (csv, sql, parquet), not the nine exports"),
    ("CONTRIBUTING.md", "Three export",
     "the export tools' --check modes (csv, sql, parquet), not the nine exports"),
]


def occurrences(text):
    """(line, text, number, mid, noun) for every count-like phrase."""
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in OCCURRENCE.finditer(line):
            out.append((n, m.group(0), m.group("n"), m.group("mid"), m.group("noun")))
        for m in RESERVED_SENTENCE.finditer(line):
            out.append((n, m.group(0), m.group("n"), "", "reserved"))
        for m in VALIDATE_ROW.finditer(line):
            out.append((n, m.group("n") + ", below", m.group("n"), "", "jobs"))
    return out


def check(texts, counts, allowlist=ALLOWLIST):
    """(failure messages, list of checked occurrences)."""
    listed = {(f, t) for f, t, _ in allowlist}
    seen, failures, checked = set(), [], []
    for f, text in texts.items():
        for n, phrase, num, mid, noun in occurrences(text):
            kind = classify(mid, noun)
            key = (f, phrase.strip(" `[]"))
            if key in listed:
                seen.add(key)
                continue
            if kind is None:
                failures.append(f"{f}:{n}: {phrase!r} is neither classified nor allowlisted")
                continue
            checked.append((f, n, phrase, kind))
            if value(num) != counts[kind]:
                failures.append(f"{f}:{n}: {phrase!r} says {value(num)} {kind}; the tree has {counts[kind]}")
    failures += [f"ALLOWLIST ({f}, {t!r}) matches nothing" for f, t, _ in allowlist
                 if (f, t) not in seen]
    return failures, checked


TEXTS = {f: (ROOT / f).read_text(encoding="utf-8") for f in FILES}
COUNTS = derived()


def test_derived_counts():
    # Pinned so a change in the tree is seen here as well as in the prose.
    assert COUNTS == {"workflows": 8, "per-push workflows": 1, "scheduled workflows": 7,
                      "jobs": 8, "written ADRs": 17, "reserved ADRs": 1, "gates": 21,
                      "wrappers": 4, "flat exports": 9}


def test_every_count_in_the_prose_equals_the_tree():
    failures, checked = check(TEXTS, COUNTS)
    assert failures == []
    assert len(checked) == 43, [c[:3] for c in checked]


def test_every_kind_is_checked_at_least_once():
    _, checked = check(TEXTS, COUNTS)
    assert {k for *_, k in checked} == set(COUNTS)


def test_allowlist_reasons_are_written():
    assert all(reason for *_, reason in ALLOWLIST)


# --- The checks fail when they should --------------------------------------

@pytest.mark.parametrize("old,new,message", [
    ("CI runs eight jobs on every push", "CI runs seven jobs on every push",
     "'seven jobs' says 7 jobs; the tree has 8"),
    ("Eight workflows in", "Seven workflows in", "'Seven workflows' says 7 workflows; the tree has 8"),
    ("All nine flat exports", "All ten flat exports", "'ten flat exports' says 10 flat exports"),
    ("| 21 checks in", "| 20 checks in", "'20 checks' says 20 gates; the tree has 21"),
    ("manual dispatch | eight, below |", "manual dispatch | seven, below |",
     "'seven, below' says 7 jobs; the tree has 8"),
])
def test_a_wrong_count_fails(old, new, message):
    texts = dict(TEXTS)
    assert texts["README.md"].count(old) == 1, old
    texts["README.md"] = texts["README.md"].replace(old, new)
    failures, _ = check(texts, COUNTS)
    assert len(failures) == 1 and message in failures[0], failures


def test_a_wrong_reserved_count_fails():
    texts = dict(TEXTS)
    texts["docs/decisions/README.md"] = texts["docs/decisions/README.md"].replace(
        "One more number", "Two more number")
    failures, _ = check(texts, COUNTS)
    assert failures == ["docs/decisions/README.md:4: 'Two more number, `0014`, "
                        "is reserved' says 2 reserved ADRs; the tree has 1"]


def test_an_unclassified_count_fails():
    failures, _ = check({"README.md": "It has 3 Python wrapper exports.\n"}, COUNTS, [])
    assert failures == ["README.md:1: '3 Python wrapper exports' is neither classified nor allowlisted"]


def test_a_stale_allowlist_entry_fails():
    failures, _ = check({"README.md": "nothing here\n"}, COUNTS,
                        [("README.md", "4217 check", "a standard's number")])
    assert failures == ["ALLOWLIST (README.md, '4217 check') matches nothing"]


def test_number_words_and_digits_any_case():
    found = [(o[2], o[4]) for o in occurrences("Six workflows, 19 gates, TWO reserved, eight jobs.")]
    assert found == [("Six", "workflows"), ("19", "gates"), ("TWO", "reserved"), ("eight", "jobs")]
    assert [value(x) for x in ("Six", "19", "TWO", "twenty")] == [6, 19, 2, 20]
