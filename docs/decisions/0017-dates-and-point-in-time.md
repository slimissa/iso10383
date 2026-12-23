# 0017 — What the dates mean, and what "valid on date D" answers

**Status:** Accepted
**Date:** 2026-12-23
**Supersedes:** none
**Superseded by:** none

---

## Context

Every entry carries four dates from SWIFT's file, `creation_date`,
`last_update_date`, `last_validation_date` and `expiration_date`
(`CREATION DATE`, `LAST UPDATE DATE`, `LAST VALIDATION DATE` and
`EXPIRY DATE`, ADR 0001), and a `status` in {`ACTIVE`, `UPDATED`,
`EXPIRED`}. `meta.source_snapshot` is the day the file was downloaded
(ADR 0003). Three things make the dates hard to read correctly.

1. **Snapshots publish dates after their own snapshot date.** In the
   2026-12-15 snapshot, 11 MICs are `ACTIVE` with `creation_date`
   2026-12-28 (`AMEU`, `AMUK`, `AXBM`, `CPMX`, `SEBM`, `SMVA`, `TRMB`,
   `TRMX`, `UPSI`, `WEEU`, `XSXF`). `BRDS` is `EXPIRED` with
   `expiration_date` 2026-12-28. Thirteen entries carry that day as
   `last_update_date` and `last_validation_date`. Every snapshot so far
   has done this, and every such date was the fourth Monday of the
   snapshot's month: 2026-09-28 (snapshot 2026-09-23), 2026-11-23
   (2026-11-09 and 2026-11-15), 2026-12-28 (2026-12-15). SWIFT
   publishes on the second Monday, and modifications "become effective
   on the fourth Monday of the month" (its MIC page and FAQ; ADR 0003).
2. **`status` and the dates can disagree.** In the 2026-11-09 and
   2026-11-15 snapshots, `GOTC` and `NDIG` were `ACTIVE` with
   `expiration_date` 2026-09-28, a date already past. The 2026-12-15
   snapshot removed the date from both. `NDIG`'s `creation_date` is
   also 2026-09-28: for two snapshots its creation and expiry were the
   same day.
3. **Consumers ask a question `status` does not answer.** A registry
   keyed by MIC asks whether a MIC was, is or will be valid on a date D.
   Exchange Calendar publishes sessions for future years. The README
   said only that `status` describes the snapshot and that a
   point-in-time question compares the date with the point in time.
   Nothing defined the comparison, and no wrapper or the CLI offers
   one: `expired(since)` filters on `expiration_date` but says nothing
   about validity.

**What SWIFT says** (the MIC Release 2.0 factsheet and the FAQ of
January 2023, on iso20022.org, retrieved 2026-12-23):

- `STATUS`: active, updated "since last publication", expired
  "(= deactivated)".
- `CREATION DATE`: "when the MIC was originally created".
- `LAST UPDATE DATE`: "when the MIC was last modified".
- `LAST VALIDATION DATE`: "when the MIC was last reviewed for
  correctness".
- `EXPIRY DATE`: "populated when the MIC is deactivated", left blank
  at creation.

Neither document says whether the expiry date is the last day a MIC is
valid or the first day it is not, nor when a creation takes effect. The
effective-day rule is the only timing SWIFT states.

**Orderings observed**, over `iso10383.json` at every release tag
(`v1.0.0` to `v1.1.10`, four distinct snapshots) and at the base of
this ADR:

| Ordering | Violations |
|----------|-----------:|
| `expiration_date` ≥ `creation_date`, where both exist | 0 at every tag |
| `last_update_date` ≥ `creation_date` | 0 at every tag |
| every `EXPIRED` entry has an `expiration_date` | 0 at every tag |

The reverse of the third ordering does not hold. A non-`EXPIRED` entry
with an `expiration_date` appears in v1.1.4 to v1.1.9 (`GOTC`, `NDIG`)
and in no other tag.

---

## Decision

### 1. Published as is

iso10383 never recomputes `status`, and never edits or drops a date,
including a date after the snapshot date. The file is SWIFT's (ADR
0001). The refresh transforms it without judging it, and is rerun the
same way on the same input (ADR 0011). A future date is SWIFT's
scheduled information, and it stays.

### 2. `status` answers one question only

`status` is what SWIFT's file said on `meta.source_snapshot`. It is not
"valid today", and not "valid on D". `BRDS` is `EXPIRED` on 2026-12-15
although its expiry date is 2026-12-28; the 11 new MICs are `ACTIVE`
before their creation date.

### 3. "Valid on date D" is a half-open interval on the latest snapshot

A MIC is valid on D when

    creation_date ≤ D < expiration_date

computed from the dates of the latest snapshot alone, a null
`expiration_date` meaning open-ended. `status` takes no part in it.

**The half-open interval is iso10383's convention, not SWIFT's
wording.** SWIFT defines no inclusive or exclusive end (Context). The
interval is chosen because half-open intervals compose without gaps or
overlaps: a MIC deactivated on D and a successor created on D are never
both valid, and never both invalid, on any day. It also reads SWIFT's
one stated timing consistently. Each date is the day a change becomes
effective, so a MIC created on its effective day is valid from that
day, and one deactivated on its effective day is not valid on it.
`XJAS`'s own note, "CLOSURE OF THIS MARKET ON 4 APRIL 2022", with
`expiration_date` 2022-04-04, reads the same way.

A MIC whose `creation_date` equals its `expiration_date` (`NDIG` in
the 2026-11 snapshots) is valid on no day.

### 4. What the answer does not cover

- **Field changes over time.** Only the latest values are known. A
  `market_name` change, such as `HMTF`'s on 2026-12-28, is not
  reconstructed, and nor is any earlier operating MIC, name or
  category.
- **`UPDATED` entries.** The answer is computed from an `UPDATED`
  entry's dates like any other, but nothing says what changed or since
  when. The file keeps only the new values.
- **A MIC SWIFT later deletes from its file.** It is unknown to the
  answer (`None`), even for a date when it was valid. The refresh's
  `REMOVED > 0` guard (ADR 0003) is where a deletion shows.
- **D earlier than the history SWIFT keeps.** The earliest
  `creation_date` is 2003-04-01 (128 entries). Before a MIC's
  `creation_date` the answer is false: it says the code was not
  assigned, not that the market did not exist.
- **D after the snapshot date.** That answer comes only from what was
  scheduled on that date, and a later snapshot can change it. In the
  2026-11-15 snapshot, `GOTC` was not valid on any day from 2026-09-28
  on; in the 2026-12-15 snapshot it is valid with no end.

### 5. Scope chosen for v1.2.0

A pure function over one loaded registry:

    valid_on(mic, date) -> bool | None

- It is in all four wrappers and the CLI: `iso10383 valid-on MIC
  YYYY-MM-DD`.
- `None` means the MIC is unknown to the loaded registry.
- The result is computed from one snapshot, and the snapshot date goes
  with it. Each wrapper already exposes the loaded registry's
  `source_snapshot`, beside the function; the CLI prints the snapshot
  date with every answer, in text and in `--json`.
- No clock is read: the caller passes D.

This ADR writes no code. It ships in v1.2.0, in a later session.

**The cross-language contract** is one case set in
`tests/cross_language_consistency.json`, in the existing style: an `op`
with `args` and an expectation, checked by every wrapper's suite. For
each MIC chosen it covers four days:

| Day | Expected |
|-----|----------|
| the day before `creation_date` | false |
| `creation_date` | true |
| the day before `expiration_date` | true |
| `expiration_date` | false |

It also covers an open-ended MIC far in the future (true), and an
unknown MIC (`None`). `tests/test_fixture.py`'s `KNOWN_KEYS` gains the
new key in the same change.

### 6. The orderings are observations, not gates

The orderings above are recorded here, measured across every tag. They
are not added to `tools/validate.py`. A SWIFT file that broke one would
then fail the monthly refresh over a fact iso10383 does not own.

---

## Not decided here

- **The API's exact names in each language** (`valid_on`, `validOn`,
  `ValidOn`), the date type each accepts, and its error for a malformed
  date. These follow each wrapper's conventions, in the v1.2.0 session.
- **A range form** ("valid throughout [D1, D2)", "every MIC valid on
  D"). It could be added later on top of the same interval.
- **`last_update_date` and `last_validation_date`** take no part in
  validity. Nothing here gives them a meaning beyond SWIFT's.
- **ADR 0014 (SWIFT terms) and 0015 (LEI in scope)** stay reserved.

---

## Consequences

- The README's dates paragraph states decisions 2 and 3 and links
  here. `docs/source_format.md` points here for date semantics.
- **v1.2.0 has a definition to implement and a contract to test**,
  with the boundary days fixed in advance.
- **An answer for a future D can change at the next refresh** without
  any change of code. That is decision 4's last point, written down so
  that a consumer caching answers knows to cache the snapshot date too.
- **No data, schema, validator or wrapper changes** in this release.

---

## Alternatives considered

**(a) A history file built from every release tag.** Rejected. Its
granularity would be monthly, at best. It would mix iso10383's release
cadence with SWIFT's publication dates: ten tags (v1.0.0 to v1.1.3)
carry one snapshot. And it could not see a change made and undone
between two snapshots. Reopening trigger 1.

**(b) Recomputing `status` against today's date.** Rejected. It
contradicts decision 1. The output would also change from one day to
the next without any change of data, and two runs of the same release
would disagree.

**(c) Dropping or clamping dates after the snapshot date.** Rejected.
It contradicts decision 1, and it loses SWIFT's scheduled information:
the 11 creations and the `BRDS` expiry effective on 2026-12-28.

**(d) A closed interval, `creation_date ≤ D ≤ expiration_date`.**
Rejected. SWIFT's wording does not ask for it (Context). It would make
a MIC and its successor both valid on the changeover day, and it would
read "closure on 4 April 2022" as still valid on 4 April.

---

## Reopening triggers

Any of:

1. A consumer needs the history of a field (names, operating MICs,
   categories over time), not only validity on a date. Then revisit
   alternative (a), or a history SWIFT itself publishes.
2. SWIFT states whether the expiry date is the last valid day or the
   first invalid one. If it says the last valid day, decision 3 becomes
   the closed interval.
3. One of the orderings is violated at a refresh. Then decide whether
   the refresh reports it: an advisory line, or a draft pull request.
4. A date after the snapshot date that is not the fourth Monday of its
   month appears. That would break Context point 1's reading of future
   dates as effective days.

---

## Amendment (2026-12-23) — `valid_on` targets v1.3.0

The release that follows v1.1.10 is versioned **1.2.0**, under the versioning policy in README §Versioning and CONTRIBUTING (new MICs and new tooling are a minor release). This ADR itself ships in 1.2.0. The function it decides on (decision 5, "Scope chosen for v1.2.0", and every later mention of v1.2.0 as the release that implements `valid_on`) now targets **v1.3.0**. The definition, the boundaries and the contract are unchanged.

## References

- SWIFT, ISO 10383 MIC Release 2.0 Factsheet (v2), field descriptions:
  <https://www.iso20022.org/sites/default/files/media/file/ISO10383_MIC_Release_2_0_Factsheet_v2.pdf>,
  retrieved 2026-12-23
- SWIFT, ISO 10383 FAQ (January 2023):
  <https://www.iso20022.org/sites/default/files/media/file/FAQ_ISO_10383_January2023.pdf>,
  retrieved 2026-12-23
- SWIFT, Market identifier codes page (publication and effective days):
  <https://www.iso20022.org/market-identifier-codes>, retrieved
  2026-12-23
- [ADR 0001](./0001-source-format.md) (the file and its fields),
  [ADR 0003](./0003-monthly-refresh.md) (cadence, the `REMOVED > 0`
  guard), [ADR 0011](./0011-reprocessing.md) (reprocessing)
- `docs/source_format.md`; README § 6 (the dates paragraph)
- `tests/cross_language_consistency.json`, `tests/test_fixture.py`
