# 0018 — How is MIC succession recorded?

**Status:** Accepted
**Date:** 2026-12-24
**Supersedes:** none
**Superseded by:** none

---

## Context

When a MIC expires, consumers ask which MIC to use now: "XWCE expired;
which MIC replaced it?". ADR 0017 answers whether a MIC is valid on a
date. It does not say what replaced an expired one, and no field of
`iso10383.json` does either: SWIFT's file has no successor column.

SWIFT does state some successions, in free text. The `COMMENTS` column,
carried verbatim as `note` (ADR 0001), is non-null on 1,560 of the
2,904 entries of the 2026-12-15 snapshot, and some notes name the MIC
that replaced the entry, or the one the entry replaced:

- `AIXE`: "REPLACED BY OTXB."
- `IFCA`: "... IFCA REPLACES MIC XWCE."
- `NBXO`: "DUPLICATE. MIC TO USE IS XBXO."
- `XJKT`: "... HAVE MERGED TO BECOME THE INDONESIA STOCK EXCHANGE (IDX).
  MIC TO USE IS XIDX"

The direction varies: "X REPLACED BY Y" sits in X's note, "Y REPLACES
MIC X" in Y's. One pair, `XNYF` and `ICUS`, is stated in both notes.

`docs/mic_succession_source.md` is the reconnaissance. With twelve
documented phrase rules, `tools/succession_report.py` finds 41 notes
that state, or appear to state, a succession. Each was read and given a
verdict: 36 state one or more edges (35 distinct edges: `replaced_by`
25, `duplicate_of` 2, `merged_into` 8), 3 do not (`ASXT` describes the
venue's origin, `JSEF` an acquisition, `LCUR` a parent platform), and 2
give a former name (`XCNQ`, `XNCM`). The same 41 candidates and 35
edges appear in every release tag, v1.0.0 to v1.1.10.

Two other ways to guess a successor were measured and set aside:

1. **Date adjacency.** An expired MIC whose `expiration_date` equals
   another MIC's `creation_date` in the same country: 1,149 pairs, 58
   of them sharing a field (LEI, legal entity name, operating MIC or
   market name). It finds 13 of the 35 edges SWIFT states. `AIXE` pairs
   with `OTXB`, the successor SWIFT names, and with `ROSR`, `XREP` and
   `XROT`, which SWIFT does not.
2. **Shared LEI or name.** 294 expired MICs share their LEI with
   another MIC. A shared operator does not say one venue replaced
   another.

`ga-group/iso10383` (MIT, a FIBO view) records successions with
`dct:replaces`. At commit `523b3ae` it has two MIC-to-MIC edges:
`XWCE` → `IFCA`, which `IFCA`'s note states, and `JSEF` → `BHSF`, whose
note states an acquisition and names no MIC to use. It also models a
second notion, an entity change under a stable code (`BHSF`, `CITX`),
with dated identifiers.

## Decision

1. **Source.** An edge exists only where SWIFT's note states it and a
   person has recorded a verdict on that sentence in
   `succession_report.py`'s `REVIEWED` table. A verdict judges SWIFT's
   sentence, never outside facts; when the sentence is unclear the
   verdict is `not_succession`. SWIFT's sentence travels with the edge
   as its evidence.

2. **Kinds.** Three, always old → new:
   - `replaced_by`: SWIFT names the MIC to use instead ("REPLACED BY
     Y", "MIC TO USE IS Y", "CHANGE OF CODE TO Y", "X IS CHANGED INTO
     Y"; "Y REPLACES MIC X" is normalised to X → Y);
   - `duplicate_of`: SWIFT says the two codes are the same venue;
   - `merged_into`: SWIFT states a merger and names the resulting MIC.

   A former name (`formerly`: FORMERLY, PREVIOUSLY, RENAMED) is not an
   edge, unless SWIFT names a MIC as the old code.

3. **The v1.3.0 artifact is a companion file.**
   `iso10383-succession.json` is generated from `REVIEWED` and
   `iso10383.json` by a tool, never hand-edited. Each edge carries the
   old MIC, the new MIC, the kind, the MIC whose note states it, that
   note verbatim, and `source_snapshot`. The file has its own small
   JSON Schema. The wrappers gain `successors(mic)` and
   `predecessors(mic)`, and the CLI `iso10383 successor MIC`.
   **`iso10383.json` is not changed:** derived structure stays out of
   SWIFT's records, as ADR 0015 keeps GLEIF's view out of them.

4. **Point-in-time.** An edge says "SWIFT states that X's successor is
   Y". It does not say that Y is valid on any date: a stated successor
   may itself be expired (10 of the 35 are). ADR 0017 answers validity
   separately, and a consumer combines the two.

5. **Refresh.** `succession_report.py --check` runs in `validate.yml`.
   In the refresh it is an advisory step: a new or changed note that
   states a succession, without a verdict, makes the pull request a
   draft and is listed in its body. Reviewing it is part of releasing
   the refresh.

## Not decided here

- **The companion's exact layout and schema.** Decision 3 fixes what an
  edge carries; the file's top-level shape, its version field and the
  wrappers' return types are the v1.3.0 session's.
- **Successors of successors.** Whether `successors(mic)` follows
  chains (`XNYF` → `ICUS` → `IFUS`) or returns one step is the v1.3.0
  API's choice; the companion stores single steps.
- **A release gate.** `--check` is not a `release.sh` gate in v1.2.0;
  `validate.yml` already blocks an unreviewed note on `main`.
- **SWIFT's terms.** ADR 0014, still reserved.

## Consequences

- A consumer will be able to answer "XWCE expired; which MIC now?" from
  a file whose every edge cites a sentence SWIFT wrote.
- Successions SWIFT never wrote down stay unknown, by design. The
  answer for such a MIC is "SWIFT does not say", not a guess.
- Each refresh can bring a note that needs a verdict. The advisory step
  makes that visible; a draft pull request waits for it.
- `iso10383.json`, its schema and every export stay as they are; a
  consumer who does not want succession reads nothing new.
- The review table is code. A wrong verdict is fixed by a commit, which
  the next `--check` and the companion's generator pick up.

## Alternatives considered

**(a) Date adjacency or name matching.** Rejected. Both are iso10383's
derivation, not SWIFT's statement, and both are noisy: 1,149 adjacent
pairs against 35 stated edges, 13 of them found. An edge built on them
could not be traced to a published sentence.

**(b) Taking ga-group's edges.** Rejected. ga-group is a secondary
source; one of its two code edges is not stated by SWIFT, and it lacks
34 of the 35 that are.

**(c) `successor` fields inside `iso10383.json`.** Rejected. It mixes
derived structure with SWIFT's records, changes the schema every
consumer reads, and would make a review verdict look like source data.

**(d) Modelling entity changes under a stable MIC** (ga-group's dated
identifiers). Rejected for this ADR. It needs each MIC's field history
across snapshots, which ADR 0017 left out; its reopening trigger
stands.

## Reopening triggers

- SWIFT adds a structured successor column to its file.
- A consumer needs entity-change history under a stable MIC.
- The review table grows past what one person can review in a refresh.

## References

- `docs/mic_succession_source.md`: the reconnaissance, every edge with
  SWIFT's note, the heuristics measured, the ga-group comparison.
- `tools/succession_report.py`: the phrase rules, `REVIEWED`, `--check`,
  `--history`.
- ADR 0001 (the source format), ADR 0015 (derived views stay out of
  SWIFT's records), ADR 0017 (what the dates mean).
- ga-group/iso10383, `MarketsIndividuals-chronic.ttl`, commit
  `523b3aeaa58a32863f45bdca707d36bc90da3fb6`:
  https://github.com/ga-group/iso10383
