# ISO 10383 Source Format — Ground Truth

**Source URL:** https://www.iso20022.org/sites/default/files/ISO10383_MIC/ISO10383_MIC.csv
**Downloaded:** 2026-09-23
**Size:** 589,482 bytes as of the 2026-09-23 download (historical;
current SWIFT file size will differ).
**Data rows:** 2883

## File format

- UTF-8, LF line endings
- **Every field is quoted with `"`**
- **Fields containing commas are present** in `MARKET NAME-INSTITUTION
  DESCRIPTION`, `LEGAL ENTITY NAME`, and `COMMENTS`. `cut -d,` and
  `awk -F,` corrupt output on these rows. The parser must use Python's
  `csv` module or equivalent.
- Header row present as line 1
- All header names are ALL CAPS

## Verbatim column headers (17 columns)

```text
1 MIC
2 OPERATING MIC
3 OPRT/SGMT
4 MARKET NAME-INSTITUTION DESCRIPTION
5 LEGAL ENTITY NAME
6 LEI
7 MARKET CATEGORY CODE
8 ACRONYM
9 ISO COUNTRY CODE (ISO 3166)
10 CITY
11 WEBSITE
12 STATUS
13 CREATION DATE
14 LAST UPDATE DATE
15 LAST VALIDATION DATE
16 EXPIRY DATE
17 COMMENTS
```


Mapping to JSON field names (from `v1.0.0-decisions.md`):

| Source column | JSON field |
|---------------|------------|
| MIC | `mic` |
| OPERATING MIC | `operating_mic` |
| OPRT/SGMT | (derives `mic_type`) |
| MARKET NAME-INSTITUTION DESCRIPTION | `market_name` |
| LEGAL ENTITY NAME | `legal_entity_name` |
| LEI | `lei` (out of scope v1.0.0, D11) |
| MARKET CATEGORY CODE | `market_category` |
| ACRONYM | `acronym` |
| ISO COUNTRY CODE (ISO 3166) | `country_code` |
| CITY | `city` |
| WEBSITE | `website` |
| STATUS | `status` |
| CREATION DATE | `creation_date` |
| LAST UPDATE DATE | `last_update_date` |
| LAST VALIDATION DATE | `last_validation_date` |
| EXPIRY DATE | `expiration_date` |
| COMMENTS | `note` |

What the dates and `status` mean, and how "valid on date D" is computed from them: [ADR 0017](decisions/0017-dates-and-point-in-time.md).

## OPRT/SGMT value set

```text
1594 OPRT
1289 SGMT
```


Two values. **Confirms D5**: `mic_type` ∈ {OPERATING, SEGMENT}.

## STATUS value set

```text
2296 ACTIVE
566 EXPIRED
21 UPDATED
```


Three values. **Confirms D2**: `status` ∈ {ACTIVE, UPDATED, EXPIRED}.

## MARKET CATEGORY CODE value set

```text
1307 NSPD
381 MLTF
351 SINT
303 RMKT
143 ATSS
129 OTHR
128 OTFS
30 CASP
30 SEFS
27 RMOS
26 APPA
22 DCMS
5 TRFS
1 IDQS
```

The file uses 14 of the 16 codes in the ISO 10383 category set; `ARMS` and `CTPS` do not occur.


## Self-reference case

Rows where `MIC == OPERATING MIC`: **1594**

This matches the `OPRT` count exactly. Every operating MIC has
`OPERATING MIC == MIC`. Every segment MIC has `OPERATING MIC`
pointing to its parent.

**Confirms D3**: `operating_mic` is non-null for every entry.
Operating MICs self-reference; segment MICs point to their parent.
No cycle-detection rule will be added; self-reference is the pattern.

## Date format

All dates are `YYYYMMDD` (e.g. `20210927`), not ISO 8601. The fetcher
converts to ISO 8601 on output.

## Snapshot date source

The file does not embed a publication date. The snapshot date is the
download date: **2026-09-23**.

## The XML of the same publication

*Added for v1.2.0 (Session J); the sections above describe the
2026-09-23 reconnaissance and are unchanged.*

SWIFT's page (https://www.iso20022.org/market-identifier-codes) links
the same publication in several formats: `ISO10383_MIC.csv` (the file
iso10383 parses), `ISO10383_MIC.xml`, its schema `ISO10383_MIC.xsd`,
an `.xlsx` and a `.pdf`, all under
`https://www.iso20022.org/sites/default/files/ISO10383_MIC/`.

The XML is a Microsoft Access export:

- the root is `<dataroot generated="YYYY-MM-DDTHH:MM:SS">`, and each MIC
  is one `<ISO10383_MIC>` element;
- each column is a child element named after the CSV header, with the
  characters an XML name cannot hold escaped as `_xHHHH_` (a space is
  `_x0020_`, so `OPERATING MIC` is `OPERATING_x0020_MIC`);
- an empty column is usually an absent element, not an empty one: in the
  2026-12-14 publication (2,904 records) `LEI` is present in 2,831,
  `LEGAL ENTITY NAME` in 2,759, `ACRONYM` in 2,066, `EXPIRY DATE` in
  2,460, `COMMENTS` in 2,218;
- values are written as in the CSV, including leading whitespace.

`tools/check_csv_xml.py` compares the CSV and the XML record by record:
the same MICs, and for every column the same string, whitespace
included (an absent element reads as an empty value). With `--data` it
compares a published `iso10383.json` with an XML through the CSV
parser's own mapping (`fetch_swift_mic.build_entry`). The refresh runs
it as an advisory step. On the 2026-12-14 XML against the v1.1.10 data
it found the two identical, and six values whose edge whitespace the
parser strips (`clean()` in `fetch_swift_mic.py`): four market names,
one comment and one website.

## What the dates mean

- `meta.source_snapshot` is the day iso10383 downloaded the file, in
  UTC (`--snapshot-date`, the refresh's run date). It is not SWIFT's
  publication date and does not change meaning.
- The XML's `generated` attribute is the time SWIFT exported the
  publication, as published, with no timezone. Since schema 1.1.0
  (v1.3.0) the refresh stores it as `meta.source_generated`
  (`fetch_swift_mic.py --xml`); when the XML cannot be read the key is
  left out and the pull request says why. Until then it was only
  printed in the pull request's body, because schema 1.0.0's `meta` had
  no key for it. The 2026-12-15 snapshot does not carry it.
- The four entry dates (`creation_date`, `last_update_date`,
  `last_validation_date`, `expiration_date`) are SWIFT's and can lie
  after the snapshot date: ADR 0017 says how to read them.

## Consequences for Phase 1 (parser)

1. **Use `csv.DictReader`**, not `cut` or `split(",")`. Quoted fields
   with internal commas exist.
2. **Convert `YYYYMMDD` → `YYYY-MM-DD`** for `creation_date`,
   `last_update_date`, `last_validation_date`, `expiration_date`.
3. **Empty string → `null`** for optional fields (`lei`, `expiration_date`,
   `comments`, `acronym`).
4. **`mic_type` is derived**, not sourced directly: `OPRT` → `OPERATING`,
   `SGMT` → `SEGMENT`. The parser maps, the schema enforces.
5. **`operating_mic` is never null.** For rows where `OPRT/SGMT == OPRT`,
   set `operating_mic = mic`. For rows where `OPRT/SGMT == SGMT`, set
   `operating_mic` to the source `OPERATING MIC` value.

## Consequences for Phase 2 (schema)

1. The `market_category` enum is the 16-code ISO set, closed (the file uses 14 of them).
2. The `status` enum is `{ACTIVE, UPDATED, EXPIRED}`, closed.
3. The `mic_type` enum is `{OPERATING, SEGMENT}`, closed.
4. `operating_mic` has the same `^[A-Z0-9]{4}$` pattern as `mic` and is
   never null.