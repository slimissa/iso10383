# 0015 — Is the LEI in scope, and how is it checked?

**Status:** Accepted
**Date:** 2026-12-24
**Supersedes:** none
**Superseded by:** none

---

## Context

SWIFT's file has an `LEI` column (ADR 0001), and every entry carries it
as `lei`, a string or null. The schema gives it no pattern, and until
v1.2.0 no tool read it: `validate.py` checked its type and nothing else.
In the 2026-12-15 snapshot (v1.1.10) 2,275 of the 2,904 entries carry an
LEI, 1,156 of them on operating MICs.

Three facts frame the question.

1. **Every published LEI is well formed.** ISO 17442-1 fixes the format,
   18 characters from `0-9` and `A-Z` followed by two check digits, and
   the check digits follow ISO/IEC 7064 MOD 97-10: with letters read as
   10 to 35, the 20 characters form an integer whose remainder modulo 97
   is 1. Every LEI in every tagged snapshot, v1.0.0 to v1.1.10, passes
   both checks: 2,254 in the 2026-09-23 snapshot, 2,264 in 2026-11-09
   and 2026-11-15, 2,275 in 2026-12-15. A failure has never happened, so
   no policy for one had been written.
2. **GLEIF publishes a second view.** GLEIF's MIC-to-LEI relationship
   file pairs operating MICs with LEIs, monthly, under its MIC/LEI
   Mapping Table License Agreement. ADR 0008 found its 1,024 pairs (the
   2026-09-18 publication) to be a strict subset of SWIFT's `lei` field
   and declined a companion file. ADR 0008 did not set up a recurring
   comparison: its reopening condition was checked by hand, and the
   README said that no CI monitored it.
3. **GLEIF also knows whether an LEI is alive.** A registered LEI can
   lapse, be retired or belong to an entity that no longer exists. SWIFT
   publishes the LEI it holds for a MIC's operator and says nothing about
   its status. GLEIF's public API returns each record's registration
   status and entity status.

The reports that cited this ADR before it was written (the v1.1.9 CTO
report and the Technical Report) asked whether the LEI is part of what
the registry vouches for, and if so how.

## Decision

1. **`lei` is SWIFT's, published as is.** It is a column of the source
   file, carried like every other (ADR 0001). iso10383 does not choose,
   correct or fill an LEI. A null is SWIFT's silence.

2. **The check digits are verified.** `tools/check_lei.py` checks every
   non-null `lei` for the ISO 17442-1 format and the MOD 97-10 check
   digits. It runs in `validate.yml` (blocking), in the refresh (an
   advisory step whose failure makes the pull request a draft and puts
   a warning in its body) and as release gate 20. It never edits a
   value. If SWIFT ever publishes an LEI that fails, the value is still
   published as SWIFT wrote it, and an entry is added to the tool's
   `EXCEPTIONS` list: the MIC, the LEI, the date it was seen and the
   evidence (the publication and what was checked). An exception that
   no longer applies (the MIC is gone, carries another LEI, or the LEI
   now passes) fails the check, so the list cannot go stale.

3. **GLEIF is an independent cross-check, never a source of edits.**
   `tools/check_gleif.py`, run monthly by `gleif-watch.yml`, downloads
   GLEIF's newest file, compares its pairs with the operating MICs of
   `iso10383.json` and reports `DISAGREE` (same MIC, a different LEI or
   none), `GLEIF_ONLY_MIC` (a MIC iso10383 does not have, or has as a
   segment) and the count of `SWIFT_ONLY` pairs (expected, ADR 0008).
   A finding opens or updates one issue, "GLEIF cross-check". It is
   evidence for a maintainer to read, and possibly to report to SWIFT;
   it never changes the data. Nothing from GLEIF is committed: the file
   is read in the job and discarded.

4. **GLEIF status findings are information for consumers, never data.**
   The same tool asks GLEIF's API for the registration status and entity
   status of every LEI on an operating MIC, and reports an LEI that is
   not `ISSUED` and `ACTIVE`, or that GLEIF does not return. These
   findings go into the issue. They do not null, flag or annotate the
   entry: SWIFT published the LEI, and whether a consumer should rely on
   a lapsed one is the consumer's decision. If the API cannot be read,
   the status check is reported as not done and the run is judged on the
   pair comparison alone.

5. **ADR 0008 stands.** There is still no MIC-to-LEI companion file.
   This ADR adds checks on the existing field; it does not add a field
   or a file.

## Not decided here

- **SWIFT's terms of use.** Whether and how SWIFT's terms constrain the
  republication of the file is ADR 0014's question, still reserved.
- **A status field.** Whether a later version should publish GLEIF's
  status alongside `lei` is not decided; alternative (c) below records
  why not now.
- **Reporting to SWIFT.** How a confirmed `DISAGREE` is raised with SWIFT
  is left to the maintainer reading the issue.
- **Other identifiers.** BIC (ADR 0009) and ISIN (D11) are unchanged.

## Consequences

- A malformed LEI in a future SWIFT file fails CI on the data commit and
  makes the refresh pull request a draft, so it cannot be released
  without an `EXCEPTIONS` entry that records it.
- The README's "no CI monitors it" for GLEIF no longer holds: the
  comparison runs every month, on the 20th, after GLEIF's and SWIFT's
  publications of that month.
- A disagreement with GLEIF shows up as an open issue, not as a changed
  value. Consumers who want GLEIF's view can read the issue or GLEIF
  directly.
- Release gate 20 makes the gate count 20; every sentence that counts
  gates was updated with it.
- The watch depends on GLEIF's page layout and file format.
  `check_gleif.py` exits 2 and names what changed rather than guessing,
  and the issue says the check could not run.

## Alternatives considered

**(a) Correct or null an LEI that fails its check digits.** Rejected.
The registry publishes SWIFT's file, and a corrected LEI is a value
SWIFT did not publish (ADR 0001). Nulling it hides that SWIFT published
something. The exceptions list keeps the value and records the failure.

**(b) Take GLEIF's LEI when the two disagree.** Rejected. It would make
GLEIF a second source of record, with its own cadence and licence, for
one column; and a disagreement does not say which side is right. ADR
0008 already declined to merge GLEIF's file into the registry.

**(c) Ship GLEIF's status as a field.** Rejected for now. A status is
true on the day it is read and changes between SWIFT's publications,
so a published field would be stale for most of each month. It would
also be data from a source other than SWIFT, which the schema does not
have. The monthly issue gives the same information with its date.

## Reopening triggers

- A `DISAGREE` that persists across two consecutive GLEIF publications.
- SWIFT publishes an LEI that fails the format or the check digits (the
  first `EXCEPTIONS` entry).
- GLEIF changes the licence of its MIC-to-LEI file, or the file's format.

## Amendment (2026-12-24) — status findings are information only; no copy of GLEIF's values

The first `gleif-watch` run (2026-12-24, GLEIF's 2026-12-14 file, 1,028 pairs)
found 0 `DISAGREE`, 0 `GLEIF_ONLY_MIC`, 128 `SWIFT_ONLY`, and 168 status
findings among the 1,013 distinct LEIs on operating MICs. As decision 4 was
wired, those 168 opened the "GLEIF cross-check" issue. They are a standing
condition of SWIFT's data, not an event: the issue would stay open every
month, and a real `DISAGREE` would arrive in an issue already open.

- **Status findings no longer change the exit code** and no longer open the
  issue. They are printed in every run's job summary, and in the issue body
  when the issue is open for a `DISAGREE`, a `GLEIF_ONLY_MIC` or a failure to
  run. Decision 4 is otherwise unchanged: they are never data.
- **No copy of GLEIF's values.** GLEIF's MIC/LEI Mapping Table License
  Agreement (v1.0, 2022-09-02, clause 2) allows any use, provided any copy of
  the Mapping Table, in whole or in part, carries a SWIFT notice. The report
  prints no value from the table: a `DISAGREE` row names the MIC, iso10383's
  LEI and how many LEIs GLEIF pairs it with; a `GLEIF_ONLY_MIC` row names the
  MIC and why. A maintainer who needs GLEIF's LEI reads GLEIF's file.

## References

- ISO 17442-1:2020, Legal Entity Identifier, part 1: assignment.
- ISO/IEC 7064:2003, check character systems (MOD 97-10).
- GLEIF, MIC-to-LEI relationship files:
  https://www.gleif.org/en/lei-data/lei-mapping/download-mic-to-lei-relationship-files
- GLEIF, MIC/LEI Mapping Table License Agreement v1.0 (2022-09-02),
  linked from the page above.
- GLEIF, LEI data terms of use: https://www.gleif.org/en/meta/lei-data-terms-of-use
- ADR 0001 (the source format), ADR 0008 (the MIC-to-LEI companion,
  declined), ADR 0011 (the refresh steps).
- `tools/check_lei.py`, `tools/check_gleif.py`,
  `.github/workflows/gleif-watch.yml`, `docs/mic_lei_source_format.md`.
