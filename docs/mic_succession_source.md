# MIC Succession from SWIFT's Notes — Ground Truth

Reconnaissance for ADR 0018, performed on 2026-12-24 against the
2026-12-15 snapshot (`iso10383.json` at v1.1.10 data, commit
`823eee1`) and the `iso10383.json` of every release tag, v1.0.0 to
v1.1.10. It establishes which MIC successions SWIFT itself states,
how they were found and reviewed, and why the other ways of guessing a
successor were set aside. The companion file built from it,
`iso10383-succession.json`, is planned for v1.3.0 (ADR 0018); this
document creates no data.

---

## Source

| | |
|--|--|
| Field | `note` in `iso10383.json`, SWIFT's `COMMENTS` column verbatim (ADR 0001) |
| Notes present | 1,560 of 2,904 entries |
| Snapshot | 2026-12-15 |
| Tool | `tools/succession_report.py` (report only; writes nothing) |
| Review table | `REVIEWED` in the same file |

SWIFT's file has no successor column. Where one MIC replaced another,
SWIFT sometimes says so in free text, in the note of the old MIC ("REPLACED
BY OTXB."), of the new one ("IFCA REPLACES MIC XWCE."), or of both
(`XNYF` and `ICUS` both say "XNYF IS CHANGED INTO ICUS"). The note is
the only published text that names a successor, so it is the only
source of an edge.

---

## Phrase rules

`succession_report.py` applies these rules to every note, upper-cased.
`M` is a four-character code. A rule with no position for the MIC
(`duplicate`, `merge`, `formerly`) takes every other MIC of the file
the note names, the note's own operating MIC included. A captured word
that is not a MIC of the file (`HAS BEEN REPLACED BY`) is read as the
note's own MIC.

| Rule | Phrase | Kind it implies |
|---|---|---|
| `replaced-by` | [X] REPLACED BY Y | `replaced_by` |
| `mic-to-use-is` | MIC TO USE [AS FROM ...] IS Y / MIC TO USE: Y | `replaced_by` |
| `is-the-mic-to-use` | Y IS / WILL BE THE [VALID] MIC|CODE TO USE | `replaced_by` |
| `change-of-code-to` | CHANGE OF CODE TO Y | `replaced_by` |
| `is-changed-into` | X IS CHANGED INTO Y | `replaced_by` |
| `use-mic` | USE MIC Y / NEW MIC [IS] Y | `replaced_by` |
| `replaces-mic` | [Y] REPLACES MIC X | `replaces` |
| `are-the-same` | X AND Y ARE THE SAME | `duplicate_of` |
| `duplicate` | DUPLICATE (with another MIC named) | `duplicate_of` |
| `merge` | MERGE / MERGED / MERGER / UNIFICATION (with another MIC named) | `merged_into` |
| `formerly` | FORMERLY / PREVIOUSLY / RENAMED (with another MIC named) | `formerly` |
| `mic-in-parentheses` | (MIC: Y) | `mention` |

`replaces` is normalised to `replaced_by`, old → new: "Y REPLACES MIC
X" in Y's note gives X → Y, stated by Y. `formerly` and `mention` never
imply an edge by themselves. A candidate is a note with at least one
rule match naming another MIC; notes that name no MIC ("WAS REPLACED
BY TBS POLAND MARKET", "FORMERLY KNOWN AS THE CANADIAN NATIONAL STOCK
EXCHANGE") are not candidates.

The four words that most often happen to be MICs (`CBOE` 29 notes,
`SWAP` 28, `BOND` 8, `VWAP` 4) never reach a candidate on their own:
they need a rule around them. 84 notes name another MIC of the file,
not their own operating MIC, and match no rule; the tool counts them
and does not review them.

---

## Review method

Every candidate gets a verdict in `REVIEWED`, keyed by the MIC whose
note states it, with the note as reviewed:

- `edge`: one or more (kind, old, new), old → new;
- `not_succession`: the sentence does not state a succession, and why;
- `name_only`: a former name, not a former MIC.

A verdict judges SWIFT's sentence and nothing else: not dates, names,
LEIs or outside knowledge of the venues. When the sentence is unclear,
the verdict is `not_succession`. A merger note is `merged_into` only
where SWIFT names the resulting MIC.

`--check` fails when a candidate has no verdict, a reviewed MIC is
gone, a reviewed note changed, or a reviewed note no longer matches a
rule. It runs in `validate.yml`, and as an advisory step of the refresh.

---

## Counts

| | |
|--|--|
| Candidate notes | 41 |
| `edge` verdicts | 36 |
| `not_succession` | 3 |
| `name_only` | 2 |
| Distinct edges | 35 (`replaced_by` 25, `duplicate_of` 2, `merged_into` 8) |

36 edge verdicts give 35 edges because one edge, `XNYF` → `ICUS`, is
stated in both MICs' notes. Every other edge is stated on one side.

---

## The edges

Each edge with the note that states it, verbatim.

| Edge (old → new) | Kind | Stated by | SWIFT's note |
|---|---|---|---|
| `BAMP` → `BAML` | `duplicate_of` | `BAMP` | DARK POOL REQUESTED BY MISTAKE. BAML AND BAMP ARE THE SAME. |
| `NBXO` → `XBXO` | `duplicate_of` | `NBXO` | DUPLICATE. MIC TO USE IS XBXO. |
| `EXPA` → `MTAA` | `merged_into` | `EXPA` | STARTING FROM 22ND JUNE 2009 EXPANDI WILL MERGE IN MTA MARKETS (MTAA) |
| `MACX` → `XAIM` | `merged_into` | `MACX` | MERGE OF AIM ITALIA AND MAC, MAC WILL BE OPENED TILL END 2012. AFTER, XAIM WILL BE THE MIC TO USE. |
| `MTAX` → `MTAA` | `merged_into` | `MTAX` | UNIFICATION OF MTA AND MTAX ON MARCH 3RD 2008. MTAA IS THE MIC TO USE. |
| `VRXP` → `XMLI` | `merged_into` | `VRXP` | THIS MTF HAS MERGED WITH NYSE EURONEXT MARCHE LIBRE PARIS (XMLI) IN JANUARY 2008 |
| `XJKT` → `XIDX` | `merged_into` | `XJKT` | THE JAKARTA (JSX) AND SURABAYA (SSX) STOCK EXCHANGES HAVE MERGED TO BECOME THE INDONESIA STOCK EXCHANGE (IDX). MIC TO USE IS XIDX |
| `XLOF` → `XKLS` | `merged_into` | `XLOF` | MERGER BETWEEN THE MALAYSIA DERIVATIVES EXCHANGE AND THE BURSA MALAYSIA. XKLS IS THE VALID CODE TO USE |
| `XMIC` → `MISX` | `merged_into` | `XMIC` | MIC TO USE AS FROM 19 DEC 2011 IS MISX. MERGER BETWEEN RTS AND MICEX GROUPS. |
| `XSUR` → `XIDX` | `merged_into` | `XSUR` | THE JAKARTA (JSX) AND SURABAYA (SSX) STOCK EXCHANGES HAVE MERGED TO BECOME THE INDONESIA STOCK EXCHANGE (IDX). MIC TO USE IS XIDX |
| `AIXE` → `OTXB` | `replaced_by` | `AIXE` | REPLACED BY OTXB. |
| `ATSA` → `XATS` | `replaced_by` | `ATSA` | MIC TO USE IS XATS (ALPHA EXCHANGE) |
| `CEUE` → `CEUX` | `replaced_by` | `CEUE` | PAN-EUROPEAN RECOGNISED INVESTMENT EXCHANGE. CHANGE OF CODE TO CEUX. |
| `DAMP` → `GXGR` | `replaced_by` | `DAMP` | MIC TO USE IS GXGR. |
| `EBSD` → `EBSF` | `replaced_by` | `EBSD` | REPLACED BY EBSF. |
| `EBSI` → `IEBS` | `replaced_by` | `EBSI` | REPLACED BY IEBS. |
| `ICAT` → `ICAH` | `replaced_by` | `ICAT` | MIC TO USE IS ICAH |
| `ICUS` → `IFUS` | `replaced_by` | `IFUS` | ELECTRONIC PLATFORM TO TRADE FUTURES AND OPTIONS PRODUCTS. IFUS REPLACES MIC ICUS. |
| `ISDX` → `NEXX` | `replaced_by` | `ISDX` | MIC TO USE IS NEXX AND RELATED SEGMENT MICS. |
| `MSTC` → `MSTX` | `replaced_by` | `MSTC` | REGISTERED ATS FOR EQUITIES IN THE U.S. MIC TO USE: MSTX. |
| `NOME` → `NURO` | `replaced_by` | `NOME` | MIC TO USE IS NURO |
| `PCDS` → `TPCD` | `replaced_by` | `PCDS` | MIC TO USE IS TPCD.  TULLETT PREBON HAS MIGRATED BUSINESS TO ITS NEW TPCREDITDEAL PLATFORM. |
| `PDQX` → `CODA` | `replaced_by` | `PDQX` | PREVISOULY PDQ ATS. REPLACED BY CODA MIC. |
| `PINC` → `OTCD` | `replaced_by` | `PINC` | REPLACED BY OTCD AS OF JULY 1ST, 2025. |
| `PLSX` → `ISDX` | `replaced_by` | `PLSX` | MIC TO USE IS ISDX |
| `RESE` → `RESF` | `replaced_by` | `RESE` | RISK MITIGATION SERVICES.REPLACED BY RESF. |
| `TRQD` → `XLOD` | `replaced_by` | `TRQD` | MIC TO USE IS XLOD - LONDON STOCK EXCHANGE PLC HAD ENTERED INTO AN AGREEMENT WITH TURQUOISE TO ACQUIRE ITS DERIVATIVES BUSINESS. |
| `UBST` → `UBSG` | `replaced_by` | `UBST` | UBS TRADING PLATFORMS - MIC TO USE IS UBSG. |
| `XEAS` → `XEQT` | `replaced_by` | `XEAS` | MIC TO USE IS XEQT |
| `XHON` → `XBCV` | `replaced_by` | `XHON` | MIC TO USE IS XBCV |
| `XNYF` → `ICUS` | `replaced_by` | `ICUS` | NEW YORK BOARD OF TRADE (NYBOT) IS RENAMED IN ICE FUTURES US. XNYF IS CHANGED INTO ICUS (ALREADY CREATED IN MAY 08 - V48) AS PER EXCHANGE REQUEST |
| `XNYF` → `ICUS` | `replaced_by` | `XNYF` | NEW YORK BOARD OF TRADE (NYBOT) IS RENAMED IN ICE FUTURES US. XNYF IS CHANGED INTO ICUS AS PER EXCHANGE REQUEST |
| `XTAA` → `FNEE` | `replaced_by` | `XTAA` | XTAA REPLACED BY FNEE. |
| `XTPZ` → `GMNI` | `replaced_by` | `XTPZ` | MIC TO USE IS GMNI |
| `XTUR` → `XIST` | `replaced_by` | `XTUR` | MIC TO USE IS XIST |
| `XWCE` → `IFCA` | `replaced_by` | `IFCA` | ELECTRONIC PLATFORM TO TRADE FUTURES AND OPTIONS PRODUCTS. IFCA REPLACES MIC XWCE. |

## The candidates that are not edges

| MIC | Verdict | SWIFT's note | Why |
|---|---|---|---|
| `ASXT` | `not_succession` | MERGER BETWEEN XASX AND XSFE. | venue description: names the two exchanges whose merger formed the venue; no MIC to use |
| `JSEF` | `not_succession` | REGISTERED SEF FOR INTEREST RATE DERIVATIVES. BOUGHT BY BATS HOTSPOT FX (MIC: BHSF). | states that the operator of BHSF bought the venue; names no MIC to use |
| `LCUR` | `not_succession` | LDFX IS THE CURRENEX (MIC: XCUR) LONDON MATCHING ENGINE. | venue description: XCUR is named as the parent platform; no MIC to use |
| `XCNQ` | `name_only` | FORMERLY KNOWN AS PURE (CSE OTHER LISTED) FORMERLY KNOWN AS THE CANADIAN NATIONAL STOCK EXCHANGE (CNSX). | former names of the venue (PURE, CNSX); PURE is also an active segment of XCNQ, not a former code |
| `XNCM` | `name_only` | PREVIOUSLY (2005) NAMED NASDAQ SMALLCAP MARKET.NASDAQ CAPITAL MARKET SECURITY SATISFIES ALL APPLICABLE QUALIFICATION REQUIREMENTS FOR NASDAQ SECURITIES IN RULE 4300 OTHER THAN THOSE APPLICABLE TO NASDAQ NATIONAL MARKET SECURITIES. | former name (NASDAQ SMALLCAP MARKET); RULE is a word in the note, not a MIC |

---

## Consistency observations

Reported by the tool, never failed:

- **Status.** 35 of 35 old MICs are `EXPIRED`. 10 new MICs are
  `EXPIRED` too: `GXGR`, `ICAH`, `NEXX`, `XAIM`, `NURO`, `TPCD`, `ISDX`, `XLOD`, `ICUS`, `IFCA`. SWIFT states their own successor
  only for `ICUS` (→ `IFUS`) and `ISDX` (→ `NEXX`).
- **Dates** (old `expiration_date` against new `creation_date`):
  equal: 13; expired after the new MIC was created: 21; expired before the new MIC was created: 1. Most successors
  existed before the old MIC expired; the stated successor is often an
  existing MIC, not a new one.
- **Chains:** `PLSX` → `ISDX` → `NEXX`; `XNYF` → `ICUS` → `IFUS`.
- **Cycles:** none.
- **Country.** One edge crosses countries: `XEAS` → `XEQT`.

---

## Across history

`succession_report.py --history` runs the extraction on each release
tag's `iso10383.json`:

| Tags | Snapshot | Candidates | Edges | Without verdict |
|---|---|---:|---:|---:|
| v1.0.0 – v1.1.3 | 2026-09-23 | 41 | 35 | 0 |
| v1.1.4 – v1.1.7 | 2026-11-09 | 41 | 35 | 0 |
| v1.1.8 – v1.1.9 | 2026-11-15 | 41 | 35 | 0 |
| v1.1.10 | 2026-12-15 | 41 | 35 | 0 |

No reviewed note changed between any two tags. The four snapshots
since 2026-09 added no succession statement.

---

## The heuristics, measured and set aside

### Date adjacency

Every pair (A, B) where A is `EXPIRED`, B is in the same country, and
A's `expiration_date` equals B's `creation_date`:

| | |
|--|--|
| Pairs | 1,149 |
| Pairs that also share the LEI, the legal entity name, the operating MIC or the market name | 58 |
| Stated edges (35) the adjacency finds | 13 |
| Stated edges the adjacency with a shared field finds | 9 |
| Adjacent pairs that are not stated edges | 1,136 |
| Adjacent pairs sharing a field that are not stated edges | 49 |

SWIFT publishes changes on fixed days, so hundreds of MICs share an
expiry or creation date: `CMED`, `MTSS` and `MTSW` each pair with 45
MICs. `AIXE` pairs with `OTXB` (the successor SWIFT states, and the
same LEI), and with `ROSR`, `XREP` and `XROT`, which SWIFT does not
name. Adjacency finds 13 of the 35 stated edges, misses 22 (most
successors existed before the old MIC expired), and proposes over a
thousand pairs SWIFT never states.

### Shared LEI or name

294 expired MICs share their LEI with another MIC; 12 of the 35
stated edges join two MICs with the same LEI. A shared operator says
that one firm runs both venues, not that one replaced the other.

### Why neither creates an edge

Both are iso10383's derivation from fields that SWIFT does not publish
as a successor statement, and both are noisy in both directions. An
edge built on them could not be traced to a sentence SWIFT wrote, which
is the rule this registry keeps for every derived structure (ADR 0001,
ADR 0015, ADR 0018).

---

## Comparison with ga-group/iso10383

| | |
|--|--|
| Repository | https://github.com/ga-group/iso10383 (MIT, per its README badge; no LICENSE file in the tree) |
| Commit | `523b3aeaa58a32863f45bdca707d36bc90da3fb6` (2026-12-15, "update to ISO10383 December 2026 release") |
| File | `MarketsIndividuals-chronic.ttl` (845 bytes; last changed 2022-08-13) |
| Model | FIBO individuals; `dct:replaces` / `dct:isReplacedBy` |

Used as a comparison only, never as a source: nothing from it is
copied.

The file has four `dct:replaces` triples. Two are MIC-to-MIC edges;
two model the second notion, an entity change under a stable code,
with a dated identifier:

| ga-group edge | Kind of edge | SWIFT's notes |
|---|---|---|
| `XWCE` → `IFCA` | code change | **Supported.** `IFCA`: "IFCA REPLACES MIC XWCE." |
| `JSEF` → `BHSF` (through `BHSF_2022-08-22`) | code change | **Not an edge here.** `JSEF`: "BOUGHT BY BATS HOTSPOT FX (MIC: BHSF)." states an acquisition and names no MIC to use: reviewed `not_succession` |
| `BHSF_2022-08-22` → `BHSF` | entity change | Out of scope (ADR 0018, alternative d) |
| `CITX_2022-07-25` → `CITX` | entity change | Out of scope |

Of iso10383's 35 edges, ga-group has one (`XWCE` → `IFCA`); the other
34 are stated by SWIFT and absent from its file. Its entity-change
notion needs each MIC's field history across snapshots, which ADR 0017
left out; ADR 0018 does not model it.

---

## What a future maintainer should do

- During a refresh, read each `UNREVIEWED` or `STALE` line the advisory
  step prints and record a verdict in `REVIEWED` (CONTRIBUTING.md,
  Review a succession statement).
- If SWIFT adds a structured successor column, or the review table
  grows past what one refresh can review, reopen ADR 0018.

---

## Reproduction

```bash
python3 tools/succession_report.py             # candidates, verdicts, edges, observations
python3 tools/succession_report.py --check     # exit 1 on an unreviewed or stale candidate
python3 tools/succession_report.py --history   # the same on every release tag
python3 tools/succession_report.py --json      # everything above, as JSON
```
