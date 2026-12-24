#!/usr/bin/env python3
"""Report the MIC successions that SWIFT's own notes state (ADR 0018).

SWIFT's file has no successor column. Where one MIC replaced another,
SWIFT sometimes says so in the COMMENTS column, which iso10383.json
carries verbatim as `note`: "REPLACED BY OTXB.", "IFCA REPLACES MIC
XWCE.", "DUPLICATE. MIC TO USE IS XBXO.". An edge exists only where
SWIFT's note says so, and only once a person has read the sentence and
recorded a verdict in REVIEWED below. Matching dates, names or LEIs is
iso10383's own derivation and never creates an edge
(docs/mic_succession_source.md measures why).

This tool writes nothing. It reads iso10383.json, applies RULES to
every note, and lists each candidate statement with its evidence: the
MIC whose note states it, the note verbatim, the rule that matched and
the snapshot. Every candidate must have a verdict in REVIEWED:

  edge            one or more (kind, old MIC, new MIC), old -> new
  not_succession  the note does not state a succession; why
  name_only       the note gives a former name, not a former MIC

A verdict judges SWIFT's sentence, never outside facts; when unsure it
is not_succession, with the reason.

Edge kinds, always old -> new:

  replaced_by   SWIFT names the MIC to use instead ("REPLACED BY Y",
                "MIC TO USE IS Y", "CHANGE OF CODE TO Y", "X IS CHANGED
                INTO Y"); "Y REPLACES MIC X" in Y's note is normalised
                to X -> Y
  duplicate_of  SWIFT says the two codes are the same venue ("DUPLICATE",
                "X AND Y ARE THE SAME")
  merged_into   SWIFT states a merger and names the resulting MIC

Two rule kinds never imply an edge by themselves: `formerly` (FORMERLY,
PREVIOUSLY, RENAMED: a former name, an edge only if a MIC is named as
the old code) and `mention` ("(MIC: Y)": SWIFT names another MIC in
passing). Their candidates are reviewed like any other.

--check (validate.yml) fails when a candidate has no verdict, when a
reviewed MIC is gone, when a reviewed note's text changed, or when a
reviewed note no longer matches any rule. Consistency observations
(status, dates, chains, cycles) and the history across release tags
are reported, never failed.

  python3 tools/succession_report.py [--registry PATH] [--json]
  python3 tools/succession_report.py --check [--registry PATH]
  python3 tools/succession_report.py --history [--json]

Exit codes:
  0  report printed; with --check, every candidate reviewed, nothing stale
  1  --check only: an unreviewed candidate or a stale review
  2  could not run: iso10383.json (or a tag's copy) is missing or not JSON
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "iso10383.json"

M = r"[A-Z0-9]{4}"
KINDS = ("replaced_by", "duplicate_of", "merged_into")


@dataclass(frozen=True)
class Rule:
    name: str
    kind: str       # replaced_by, replaces, duplicate_of, merged_into, formerly, mention
    phrase: str     # what the rule reads, as documented
    pattern: str    # regex; groups `old` / `new` when the phrase places the MIC
    broad: bool = False   # no group: every other MIC of the file named in the note


RULES = (
    Rule("replaced-by", "replaced_by", "[X] REPLACED BY Y",
         rf"(?:\b(?P<old>{M}) )?\bREPLACED BY (?P<new>{M})\b"),
    Rule("mic-to-use-is", "replaced_by", "MIC TO USE [AS FROM ...] IS Y / MIC TO USE: Y",
         rf"\bMIC TO USE(?: AS FROM [^.]*?)? ?(?:IS|:) ?(?P<new>{M})\b"),
    Rule("is-the-mic-to-use", "replaced_by", "Y IS / WILL BE THE [VALID] MIC|CODE TO USE",
         rf"\b(?P<new>{M}) (?:IS|WILL BE) THE (?:VALID )?(?:MIC|CODE) TO USE\b"),
    Rule("change-of-code-to", "replaced_by", "CHANGE OF CODE TO Y",
         rf"\bCHANGE OF CODE TO (?P<new>{M})\b"),
    Rule("is-changed-into", "replaced_by", "X IS CHANGED INTO Y",
         rf"\b(?P<old>{M}) IS CHANGED INTO (?P<new>{M})\b"),
    Rule("use-mic", "replaced_by", "USE MIC Y / NEW MIC [IS] Y",
         rf"\b(?:USE MIC|NEW MIC(?: IS)?) (?P<new>{M})\b"),
    Rule("replaces-mic", "replaces", "[Y] REPLACES MIC X",
         rf"(?:\b(?P<new>{M}) )?\bREPLACES MIC (?P<old>{M})\b"),
    Rule("are-the-same", "duplicate_of", "X AND Y ARE THE SAME",
         rf"\b(?P<a>{M}) AND (?P<b>{M}) ARE THE SAME\b"),
    Rule("duplicate", "duplicate_of", "DUPLICATE (with another MIC named)",
         r"\bDUPLICATE\b", broad=True),
    Rule("merge", "merged_into", "MERGE / MERGED / MERGER / UNIFICATION (with another MIC named)",
         r"\bMERGE[DR]?\b|\bUNIFICATION\b", broad=True),
    Rule("formerly", "formerly", "FORMERLY / PREVIOUSLY / RENAMED (with another MIC named)",
         r"\bFORMERLY\b|\bPREVIOUSLY\b|\bPREVISOULY\b|\bRENAMED\b", broad=True),
    Rule("mic-in-parentheses", "mention", "(MIC: Y)",
         rf"\(MIC: ?(?P<new>{M})\)"),
)

# The reviewed table. One entry per MIC whose note is a candidate, keyed
# by that MIC, with the note exactly as reviewed. Verdicts judge SWIFT's
# sentence only. Reviewed on the 2026-12-15 snapshot (v1.1.10 data).
REVIEWED: dict[str, dict] = {
    'AIXE': {
        "note": "REPLACED BY OTXB.",
        "verdict": "edge",
        "edges": [("replaced_by", "AIXE", "OTXB")],
    },
    'ASXT': {
        "note": "MERGER BETWEEN XASX AND XSFE.",
        "verdict": "not_succession",
        "why": "venue description: names the two exchanges whose merger formed the venue; no MIC to use",
    },
    'ATSA': {
        "note": "MIC TO USE IS XATS (ALPHA EXCHANGE)",
        "verdict": "edge",
        "edges": [("replaced_by", "ATSA", "XATS")],
    },
    'BAMP': {
        "note": "DARK POOL REQUESTED BY MISTAKE. BAML AND BAMP ARE THE SAME.",
        "verdict": "edge",
        "edges": [("duplicate_of", "BAMP", "BAML")],
    },
    'CEUE': {
        "note": "PAN-EUROPEAN RECOGNISED INVESTMENT EXCHANGE. CHANGE OF CODE TO CEUX.",
        "verdict": "edge",
        "edges": [("replaced_by", "CEUE", "CEUX")],
    },
    'DAMP': {
        "note": "MIC TO USE IS GXGR.",
        "verdict": "edge",
        "edges": [("replaced_by", "DAMP", "GXGR")],
    },
    'EBSD': {
        "note": "REPLACED BY EBSF.",
        "verdict": "edge",
        "edges": [("replaced_by", "EBSD", "EBSF")],
    },
    'EBSI': {
        "note": "REPLACED BY IEBS.",
        "verdict": "edge",
        "edges": [("replaced_by", "EBSI", "IEBS")],
    },
    'EXPA': {
        "note": "STARTING FROM 22ND JUNE 2009 EXPANDI WILL MERGE IN MTA MARKETS (MTAA)",
        "verdict": "edge",
        "edges": [("merged_into", "EXPA", "MTAA")],
    },
    'ICAT': {
        "note": "MIC TO USE IS ICAH",
        "verdict": "edge",
        "edges": [("replaced_by", "ICAT", "ICAH")],
    },
    'ICUS': {
        "note": "NEW YORK BOARD OF TRADE (NYBOT) IS RENAMED IN ICE FUTURES US. XNYF IS CHANGED INTO ICUS (ALREADY CREATED IN MAY 08 - V48) AS PER EXCHANGE REQUEST",
        "verdict": "edge",
        "edges": [("replaced_by", "XNYF", "ICUS")],
    },
    'IFCA': {
        "note": "ELECTRONIC PLATFORM TO TRADE FUTURES AND OPTIONS PRODUCTS. IFCA REPLACES MIC XWCE.",
        "verdict": "edge",
        "edges": [("replaced_by", "XWCE", "IFCA")],
    },
    'IFUS': {
        "note": "ELECTRONIC PLATFORM TO TRADE FUTURES AND OPTIONS PRODUCTS. IFUS REPLACES MIC ICUS.",
        "verdict": "edge",
        "edges": [("replaced_by", "ICUS", "IFUS")],
    },
    'ISDX': {
        "note": "MIC TO USE IS NEXX AND RELATED SEGMENT MICS.",
        "verdict": "edge",
        "edges": [("replaced_by", "ISDX", "NEXX")],
    },
    'JSEF': {
        "note": "REGISTERED SEF FOR INTEREST RATE DERIVATIVES. BOUGHT BY BATS HOTSPOT FX (MIC: BHSF).",
        "verdict": "not_succession",
        "why": "states that the operator of BHSF bought the venue; names no MIC to use",
    },
    'LCUR': {
        "note": "LDFX IS THE CURRENEX (MIC: XCUR) LONDON MATCHING ENGINE.",
        "verdict": "not_succession",
        "why": "venue description: XCUR is named as the parent platform; no MIC to use",
    },
    'MACX': {
        "note": "MERGE OF AIM ITALIA AND MAC, MAC WILL BE OPENED TILL END 2012. AFTER, XAIM WILL BE THE MIC TO USE.",
        "verdict": "edge",
        "edges": [("merged_into", "MACX", "XAIM")],
    },
    'MSTC': {
        "note": "REGISTERED ATS FOR EQUITIES IN THE U.S. MIC TO USE: MSTX.",
        "verdict": "edge",
        "edges": [("replaced_by", "MSTC", "MSTX")],
    },
    'MTAX': {
        "note": "UNIFICATION OF MTA AND MTAX ON MARCH 3RD 2008. MTAA IS THE MIC TO USE.",
        "verdict": "edge",
        "edges": [("merged_into", "MTAX", "MTAA")],
    },
    'NBXO': {
        "note": "DUPLICATE. MIC TO USE IS XBXO.",
        "verdict": "edge",
        "edges": [("duplicate_of", "NBXO", "XBXO")],
    },
    'NOME': {
        "note": "MIC TO USE IS NURO",
        "verdict": "edge",
        "edges": [("replaced_by", "NOME", "NURO")],
    },
    'PCDS': {
        "note": "MIC TO USE IS TPCD.  TULLETT PREBON HAS MIGRATED BUSINESS TO ITS NEW TPCREDITDEAL PLATFORM.",
        "verdict": "edge",
        "edges": [("replaced_by", "PCDS", "TPCD")],
    },
    'PDQX': {
        "note": "PREVISOULY PDQ ATS. REPLACED BY CODA MIC.",
        "verdict": "edge",
        "edges": [("replaced_by", "PDQX", "CODA")],
    },
    'PINC': {
        "note": "REPLACED BY OTCD AS OF JULY 1ST, 2025.",
        "verdict": "edge",
        "edges": [("replaced_by", "PINC", "OTCD")],
    },
    'PLSX': {
        "note": "MIC TO USE IS ISDX",
        "verdict": "edge",
        "edges": [("replaced_by", "PLSX", "ISDX")],
    },
    'RESE': {
        "note": "RISK MITIGATION SERVICES.REPLACED BY RESF.",
        "verdict": "edge",
        "edges": [("replaced_by", "RESE", "RESF")],
    },
    'TRQD': {
        "note": "MIC TO USE IS XLOD - LONDON STOCK EXCHANGE PLC HAD ENTERED INTO AN AGREEMENT WITH TURQUOISE TO ACQUIRE ITS DERIVATIVES BUSINESS.",
        "verdict": "edge",
        "edges": [("replaced_by", "TRQD", "XLOD")],
    },
    'UBST': {
        "note": "UBS TRADING PLATFORMS - MIC TO USE IS UBSG.",
        "verdict": "edge",
        "edges": [("replaced_by", "UBST", "UBSG")],
    },
    'VRXP': {
        "note": "THIS MTF HAS MERGED WITH NYSE EURONEXT MARCHE LIBRE PARIS (XMLI) IN JANUARY 2008",
        "verdict": "edge",
        "edges": [("merged_into", "VRXP", "XMLI")],
    },
    'XCNQ': {
        "note": "FORMERLY KNOWN AS PURE (CSE OTHER LISTED) FORMERLY KNOWN AS THE CANADIAN NATIONAL STOCK EXCHANGE (CNSX).",
        "verdict": "name_only",
        "why": "former names of the venue (PURE, CNSX); PURE is also an active segment of XCNQ, not a former code",
    },
    'XEAS': {
        "note": "MIC TO USE IS XEQT",
        "verdict": "edge",
        "edges": [("replaced_by", "XEAS", "XEQT")],
    },
    'XHON': {
        "note": "MIC TO USE IS XBCV",
        "verdict": "edge",
        "edges": [("replaced_by", "XHON", "XBCV")],
    },
    'XJKT': {
        "note": "THE JAKARTA (JSX) AND SURABAYA (SSX) STOCK EXCHANGES HAVE MERGED TO BECOME THE INDONESIA STOCK EXCHANGE (IDX). MIC TO USE IS XIDX",
        "verdict": "edge",
        "edges": [("merged_into", "XJKT", "XIDX")],
    },
    'XLOF': {
        "note": "MERGER BETWEEN THE MALAYSIA DERIVATIVES EXCHANGE AND THE BURSA MALAYSIA. XKLS IS THE VALID CODE TO USE",
        "verdict": "edge",
        "edges": [("merged_into", "XLOF", "XKLS")],
    },
    'XMIC': {
        "note": "MIC TO USE AS FROM 19 DEC 2011 IS MISX. MERGER BETWEEN RTS AND MICEX GROUPS.",
        "verdict": "edge",
        "edges": [("merged_into", "XMIC", "MISX")],
    },
    'XNCM': {
        "note": "PREVIOUSLY (2005) NAMED NASDAQ SMALLCAP MARKET.NASDAQ CAPITAL MARKET SECURITY SATISFIES ALL APPLICABLE QUALIFICATION REQUIREMENTS FOR NASDAQ SECURITIES IN RULE 4300 OTHER THAN THOSE APPLICABLE TO NASDAQ NATIONAL MARKET SECURITIES.",
        "verdict": "name_only",
        "why": "former name (NASDAQ SMALLCAP MARKET); RULE is a word in the note, not a MIC",
    },
    'XNYF': {
        "note": "NEW YORK BOARD OF TRADE (NYBOT) IS RENAMED IN ICE FUTURES US. XNYF IS CHANGED INTO ICUS AS PER EXCHANGE REQUEST",
        "verdict": "edge",
        "edges": [("replaced_by", "XNYF", "ICUS")],
    },
    'XSUR': {
        "note": "THE JAKARTA (JSX) AND SURABAYA (SSX) STOCK EXCHANGES HAVE MERGED TO BECOME THE INDONESIA STOCK EXCHANGE (IDX). MIC TO USE IS XIDX",
        "verdict": "edge",
        "edges": [("merged_into", "XSUR", "XIDX")],
    },
    'XTAA': {
        "note": "XTAA REPLACED BY FNEE.",
        "verdict": "edge",
        "edges": [("replaced_by", "XTAA", "FNEE")],
    },
    'XTPZ': {
        "note": "MIC TO USE IS GMNI",
        "verdict": "edge",
        "edges": [("replaced_by", "XTPZ", "GMNI")],
    },
    'XTUR': {
        "note": "MIC TO USE IS XIST",
        "verdict": "edge",
        "edges": [("replaced_by", "XTUR", "XIST")],
    },
}


# --- Extraction ----------------------------------------------------------------

def candidates_of(mic: str, note: str, mics: set[str]) -> list[dict]:
    """Every rule match in one note: [{rule, kind, old, new}], old -> new."""
    out = []
    text = note.upper()
    for rule in RULES:
        for m in re.finditer(rule.pattern, text):
            if rule.broad:
                named = sorted({t for t in re.findall(rf"\b{M}\b", text) if t in mics and t != mic})
                pairs = [(mic, t) for t in named]
            elif rule.name == "are-the-same":
                a, b = m.group("a"), m.group("b")
                if mic not in (a, b):
                    continue
                pairs = [(mic, b if a == mic else a)]
            else:
                g = m.groupdict()
                old, new = g.get("old"), g.get("new")
                # A captured side that is not a MIC of the file (a word) is the note's own MIC.
                if rule.kind == "replaces":
                    new = new if new in mics else mic
                else:
                    old = old if old in mics else mic
                pairs = [(old, new)]
            for old, new in pairs:
                if old == new:
                    continue
                c = {"rule": rule.name, "kind": rule.kind if rule.kind != "replaces" else "replaced_by",
                     "old": old, "new": new}
                if c not in out:
                    out.append(c)
    return out


def extract(registry: dict) -> list[dict]:
    """Candidate statements: one per MIC whose note matches a rule."""
    mics = {m["mic"] for m in registry["mics"]}
    snapshot = registry.get("meta", {}).get("source_snapshot")
    found = []
    for m in registry["mics"]:
        note = m.get("note")
        if not note:
            continue
        matches = candidates_of(m["mic"], note, mics)
        if matches:
            found.append({"mic": m["mic"], "note": note, "snapshot": snapshot, "matches": matches})
    return found


def unmatched(registry: dict, found: list[dict]) -> list[str]:
    """MICs whose note names a MIC of the file, other than itself and its own
    operating MIC, but matches no rule. Reported, never failed: most are
    words that happen to be MICs (CBOE, SWAP, BOND)."""
    mics = {m["mic"] for m in registry["mics"]}
    stated = {c["mic"] for c in found}
    return sorted(m["mic"] for m in registry["mics"]
                  if m.get("note") and m["mic"] not in stated
                  and {t for t in re.findall(rf"\b{M}\b", m["note"].upper()) if t in mics}
                  - {m["mic"], m.get("operating_mic")})


# --- Review --------------------------------------------------------------------

def review(found: list[dict], registry: dict, reviewed: dict) -> dict:
    mics = {m["mic"] for m in registry["mics"]}
    by_mic = {c["mic"]: c for c in found}
    notes = {m["mic"]: m.get("note") for m in registry["mics"]}
    unreviewed, stale, edges = [], [], []
    for c in found:
        r = reviewed.get(c["mic"])
        if r is None:
            unreviewed.append({"mic": c["mic"], "note": c["note"], "why": "no verdict in REVIEWED"})
        elif r["note"] != c["note"]:
            stale.append({"mic": c["mic"], "why": "the note changed since it was reviewed",
                          "reviewed": r["note"], "now": c["note"]})
    for mic, r in reviewed.items():
        if mic not in mics:
            stale.append({"mic": mic, "why": "the MIC is no longer in iso10383.json", "reviewed": r["note"]})
        elif mic not in by_mic and notes.get(mic) == r["note"]:
            stale.append({"mic": mic, "why": "the note no longer matches any rule", "reviewed": r["note"]})
        elif mic not in by_mic:
            stale.append({"mic": mic, "why": "the note changed and no longer matches any rule",
                          "reviewed": r["note"], "now": notes.get(mic)})
        elif r["note"] == by_mic[mic]["note"] and r["verdict"] == "edge":
            for kind, old, new in r["edges"]:
                edges.append({"kind": kind, "old": old, "new": new, "stated_by": mic,
                              "note": r["note"], "snapshot": by_mic[mic]["snapshot"]})
    edges.sort(key=lambda e: (e["old"], e["new"], e["stated_by"]))
    return {"unreviewed": unreviewed, "stale": stale, "edges": edges}


def table_problems(reviewed: dict) -> list[str]:
    """The review table's own shape: verdicts, kinds, reasons."""
    out = []
    for mic, r in reviewed.items():
        v = r.get("verdict")
        if v not in ("edge", "not_succession", "name_only"):
            out.append(f"{mic}: verdict {v!r}")
        elif v == "edge":
            if not r.get("edges") or any(k not in KINDS or o == n for k, o, n in r["edges"]):
                out.append(f"{mic}: an edge verdict needs edges (kind in {KINDS}, old != new)")
        elif r.get("edges") or not r.get("why"):
            out.append(f"{mic}: {v} has no edges and needs a reason")
        if not r.get("note"):
            out.append(f"{mic}: the reviewed note is missing")
    return out


# --- Observations --------------------------------------------------------------

def date_relation(old: dict | None, new: dict | None) -> str:
    if old is None or new is None:
        return "a MIC is missing"
    exp, cre = old.get("expiration_date"), new.get("creation_date")
    if not exp:
        return "old MIC has no expiration_date"
    if exp == cre:
        return "equal"
    return "expired before the new MIC was created" if exp < cre else "expired after the new MIC was created"


def observe(edges: list[dict], registry: dict) -> dict:
    by = {m["mic"]: m for m in registry["mics"]}
    rows = []
    seen = set()
    for e in edges:
        key = (e["kind"], e["old"], e["new"])
        if key in seen:
            continue
        seen.add(key)
        old, new = by.get(e["old"]), by.get(e["new"])
        stated = sorted({x["stated_by"] for x in edges if (x["kind"], x["old"], x["new"]) == key})
        rows.append({"kind": e["kind"], "old": e["old"], "new": e["new"], "stated_by": stated,
                     "old_status": old["status"] if old else None,
                     "new_status": new["status"] if new else None,
                     "dates": date_relation(old, new)})
    succ: dict[str, set[str]] = {}
    for r in rows:
        succ.setdefault(r["old"], set()).add(r["new"])
    chains, cycles = [], []

    def walk(path: list[str]):
        nxt = sorted(succ.get(path[-1], ()))
        if not nxt:
            if len(path) > 2:
                chains.append(path)
            return
        for n in nxt:
            if n in path:
                cyc = path[path.index(n):] + [n]
                if sorted(cyc[:-1]) not in [sorted(c[:-1]) for c in cycles]:
                    cycles.append(cyc)
            else:
                walk(path + [n])
    heads = sorted(set(succ) - {n for v in succ.values() for n in v}) or sorted(succ)
    for h in heads:
        walk([h])
    for h in sorted(succ):            # cycles with no head
        walk([h])
    chains = [c for i, c in enumerate(chains) if c not in chains[:i]]
    return {"edges": rows, "chains": chains, "cycles": cycles}


# --- History -------------------------------------------------------------------

def tags() -> list[str]:
    out = subprocess.run(["git", "tag", "--sort=creatordate"], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout
    return [t for t in out.split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]


def tag_registry(tag: str) -> dict:
    out = subprocess.run(["git", "show", f"{tag}:iso10383.json"], cwd=ROOT, capture_output=True,
                         check=True).stdout
    return json.loads(out)


def history(reviewed: dict, load=tag_registry, tag_list=None) -> dict:
    rows, changes, prev = [], [], None
    for tag in (tag_list if tag_list is not None else tags()):
        reg = load(tag)
        found = extract(reg)
        res = review(found, reg, {k: v for k, v in reviewed.items()})
        notes = {m["mic"]: m.get("note") for m in reg["mics"]}
        rows.append({"tag": tag, "snapshot": reg.get("meta", {}).get("source_snapshot"),
                     "candidates": len(found), "edges": len(res["edges"]),
                     "edges_distinct": len({(e["kind"], e["old"], e["new"]) for e in res["edges"]}),
                     "without_verdict": len(res["unreviewed"])
                     + sum(1 for s in res["stale"] if s["why"].startswith("the note changed"))})
        if prev is not None:
            for mic in sorted(reviewed):
                if prev[1].get(mic) != notes.get(mic):
                    changes.append({"mic": mic, "from_tag": prev[0], "to_tag": tag,
                                    "before": prev[1].get(mic), "after": notes.get(mic)})
        prev = (tag, notes)
    return {"tags": rows, "note_changes": changes}


# --- Output --------------------------------------------------------------------

def run(registry: dict, reviewed: dict | None = None) -> dict:
    reviewed = REVIEWED if reviewed is None else reviewed
    found = extract(registry)
    res = review(found, registry, reviewed)
    verdicts = {}
    for c in found:
        r = reviewed.get(c["mic"])
        verdicts[c["mic"]] = r["verdict"] if r and r["note"] == c["note"] else None
    counts = {"candidates": len(found),
              "edge": sum(v == "edge" for v in verdicts.values()),
              "not_succession": sum(v == "not_succession" for v in verdicts.values()),
              "name_only": sum(v == "name_only" for v in verdicts.values()),
              "edges": len(res["edges"]),
              "edges_distinct": len({(e["kind"], e["old"], e["new"]) for e in res["edges"]})}
    for k in KINDS:
        counts[k] = len({(e["old"], e["new"]) for e in res["edges"] if e["kind"] == k})
    return {"snapshot": registry.get("meta", {}).get("source_snapshot"), "counts": counts,
            "candidates": [{**c, "verdict": verdicts[c["mic"]],
                            "why": (reviewed.get(c["mic"]) or {}).get("why")} for c in found],
            "unreviewed": res["unreviewed"], "stale": res["stale"],
            "table_problems": table_problems(reviewed),
            "observations": observe(res["edges"], registry), "edge_list": res["edges"],
            "unmatched": unmatched(registry, found)}


def render(r: dict) -> str:
    c = r["counts"]
    lines = [f"Snapshot {r['snapshot']}: {c['candidates']} candidate notes; verdicts edge {c['edge']}, "
             f"not_succession {c['not_succession']}, name_only {c['name_only']}; "
             f"{c['edges_distinct']} edges (replaced_by {c['replaced_by']}, duplicate_of {c['duplicate_of']}, "
             f"merged_into {c['merged_into']})", ""]
    for cand in r["candidates"]:
        rules = ", ".join(sorted({m["rule"] for m in cand["matches"]}))
        lines.append(f"{cand['mic']:5} {cand['verdict'] or 'UNREVIEWED':15} [{rules}] {cand['note']}")
    lines.append("")
    lines.append("Edges (old -> new, kind, stated by; status old/new; dates):")
    for e in r["observations"]["edges"]:
        lines.append(f"  {e['old']} -> {e['new']}  {e['kind']:12} by {','.join(e['stated_by']):9} "
                     f"{e['old_status']}/{e['new_status']}; {e['dates']}")
    lines.append("Chains: " + ("; ".join(" -> ".join(ch) for ch in r["observations"]["chains"]) or "none"))
    lines.append("Cycles: " + ("; ".join(" -> ".join(cy) for cy in r["observations"]["cycles"]) or "none"))
    lines.append(f"Notes naming another MIC with no rule: {len(r['unmatched'])} (not candidates)")
    for u in r["unreviewed"]:
        lines.append(f"UNREVIEWED {u['mic']}: {u['note']}")
    for s in r["stale"]:
        lines.append(f"STALE {s['mic']}: {s['why']}")
    for p in r["table_problems"]:
        lines.append(f"TABLE {p}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--registry", type=Path, default=REGISTRY)
    ap.add_argument("--json", action="store_true")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="exit 1 on an unreviewed or stale candidate")
    mode.add_argument("--history", action="store_true", help="the extraction on every release tag")
    args = ap.parse_args(argv)

    if args.history:
        try:
            h = history(REVIEWED)
        except (subprocess.CalledProcessError, ValueError, KeyError) as e:
            print(f"succession_report: could not read the tags: {e}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps(h, indent=2, ensure_ascii=False))
        else:
            print("tag      snapshot    candidates  edges  without verdict")
            for t in h["tags"]:
                print(f"{t['tag']:8} {t['snapshot']}  {t['candidates']:10}  {t['edges_distinct']:5}  "
                      f"{t['without_verdict']:15}")
            for ch in h["note_changes"]:
                print(f"NOTE CHANGED {ch['mic']} {ch['from_tag']} -> {ch['to_tag']}: "
                      f"{ch['before']!r} -> {ch['after']!r}")
        return 0

    try:
        registry = json.loads(args.registry.read_text(encoding="utf-8"))
        registry["mics"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"succession_report: cannot read {args.registry}: {e}", file=sys.stderr)
        return 2
    r = run(registry)
    failing = bool(r["unreviewed"] or r["stale"] or r["table_problems"])
    code = 1 if args.check and failing else 0
    if args.json:
        print(json.dumps({**r, "exit": code}, indent=2, ensure_ascii=False))
    elif args.check:
        if failing:
            for u in r["unreviewed"]:
                print(f"UNREVIEWED {u['mic']}: {u['note']}")
            for s in r["stale"]:
                print(f"STALE {s['mic']}: {s['why']}")
            for p in r["table_problems"]:
                print(f"TABLE {p}")
            print("Add or update the verdict in REVIEWED (tools/succession_report.py); "
                  "CONTRIBUTING.md, Review a succession statement.")
        else:
            c = r["counts"]
            print(f"OK: {c['candidates']} candidate notes, every one reviewed; {c['edges_distinct']} edges")
    else:
        print(render(r))
    return code


if __name__ == "__main__":
    sys.exit(main())
