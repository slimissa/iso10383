# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

The registry data version lives in `VERSION` and is mirrored to
`iso10383.json` -> `meta.version`. The CHANGELOG's top release heading
must match `VERSION`. CI enforces this with
`tools/check_version_consistency.py`.

---

## [Unreleased]

Nothing yet.

## [1.2.0] - 2026-12-24

### Added
- `tools/check_changelog_vendors.py --version X.Y.Z`, release gate 19 (appended, so gates 1 to 18 keep their numbers): for each `tools/*_snapshot.meta.json` whose `source_version` changed since the previous release tag, the `[X.Y.Z]` CHANGELOG section must name the old and the new version. Exit 1 names the sibling and both versions; exit 2 if it cannot run. On tag v1.1.10 it fails for both siblings, on v1.1.8 for ISO 3166.
- `tools/check_interpreter.py`, the release preflight: `python3` must be the repository's `.venv` (CONTRIBUTING.md, Getting started), and every distribution in `requirements-dev.txt` must import (`jsonschema`, `pyarrow`, `pytest`, `pyyaml` as `yaml`). `release.sh` runs it first, before anything is fetched or written, in a real run and a dry run.
- `check_version_consistency.py --released-heading X.Y.Z --release-date YYYY-MM-DD`: the `## [X.Y.Z] - YYYY-MM-DD` heading must exist, carry a real date and equal the release date. `release.sh` passes today in UTC and stops a real run on a mismatch; a dry run warns. v1.1.7's heading said 2026-11-12 and it was tagged 2026-11-13.
- `check_release_claims.py --pending`: `doc-facts` plus the list of every version key above `VERSION`.
- `.github/workflows/check-refresh.yml`: at 07:00 UTC on the 16th to 18th (and on dispatch, never on push) it opens or comments on a `Refresh did not run: YYYY-MM` issue when no `refresh.yml` run succeeded since the 15th at 00:00 UTC. The 2026-12-15 scheduled refresh never started. Permissions: `actions: read`, `contents: read`, `issues: write`.
- `release.sh` writes `docs/v<version>-verification.md.sha256` (`sha256sum` format) and stages it by name with the verification document. A wrong verification document is never edited; a `docs/v<version>-verification-errata.md` is added instead (README, CONTRIBUTING). The 17 existing documents are not back-filled.
- Tests: `tests/test_release_sh.py` (28; runs `release.sh`'s functions in bash), `tests/test_check_interpreter.py` (6), `tests/test_check_changelog_vendors.py` (9), `tests/test_refresh_diff.py` (5), `tests/test_check_refresh_workflow.py` (5), and new cases in `test_checks.py` (+10), `test_check_release_claims.py` (+6) and `test_prepare_release.py` (+2).
- ADR 0016, `docs/decisions/0016-dependency-audits-and-lock.md`: the lock policy, what is audited on push and daily, the escalation, the versions CI tests, and what is deliberately not audited. The decisions index reserves `0014` (SWIFT terms) and `0015` (LEI in scope), already cited in reports but not written; it counts fourteen written ADRs.
- `wrappers/rust/Cargo.lock`, committed (it was gitignored), generated at today's resolution: `serde` 1.0.230, `serde_json` 1.0.157, 11 crates. `Cargo.toml` declares `rust-version = "1.71"`, the highest `rust-version` among the locked crates; with it Cargo keeps the lock in format 3, which 1.71 can read.
- Dependency audits in `validate.yml`, blocking, as a new `audit` job (a matrix of three): `cargo audit` 0.23.0 on the committed lock, `govulncheck` v1.11.0 and `go vet` on `wrappers/go`, `pip-audit` 2.10.1 `-r requirements-dev.txt --strict` (resolved with its `-c constraints.txt`). The Rust wrapper job runs `cargo clippy --all-targets --locked -- -D warnings` on stable.
- `.github/workflows/scheduled-audits.yml`: the three audits daily at 05:17 UTC and on dispatch, never on push, one job per tool. `tools/audit_escalate.py --tool`, generalised from Exchange Calendar's `cargo_audit_escalate.py`, opens or updates one issue per failing tool (`Scheduled <name> audit failing`, label `security-audit`), closes it on the next green run, and treats a non-zero exit with no report as failing. Permissions: `contents: read`, `issues: write`.
- Tests: `tests/test_rust_lock.py` (5), `tests/test_no_dependencies.py` (4; the JavaScript, Python and Go wrappers declare no third-party dependency, so the first one must come with its audit), `tests/test_audit_escalate.py` (35, Exchange Calendar's cases for each tool, on real `cargo audit` and `pip-audit` reports), `tests/test_scheduled_audits_workflow.py` (4), `tests/test_ci_matrix.py` (5), `tests/test_ci_supply_chain.py` (5, modelled on ISO 4217's), and new cases in `test_release_sh.py` (+1) and `test_checks.py` (+1).
- `tools/check_readme_examples.py` and `tests/test_readme_examples.py`: every fenced block of the README is run and what it prints is compared with the README, or the block is listed with the reason it is not run (an install, a download, a refresh, a release step, a placeholder). Blocks are named by language and a hash of their text; a block neither run nor listed fails. The Python quickstart and the pandas and pyarrow blocks run in README order, the CLI session is compared exactly, the SQL blocks run on `iso10383.sqlite.sql` in memory, the JSON records equal `iso10383.json`, and orders-5k runs twice and must be byte-identical. The Python group runs in `validate-json` (`--strict`); the JavaScript, Go and Rust quickstarts run in `check-cross-language` (`--lang js --lang go --lang rust --strict`, the Rust one `--locked`). A missing toolchain is a skip, and a failure under `--strict`.
- `tests/test_docs_paths.py`: every repository path in backticks in the README, CONTRIBUTING and `docs/` (not the verification documents or the audit notes) exists, or is in an allowlist of 16 (path, file, reason) entries. An entry whose path appears, or whose file no longer names it, fails.
- `tests/test_prose_counts.py`: the workflows, `validate.yml`'s jobs, the written and reserved ADRs, the release gates, the wrappers and the flat exports are counted from the tree, and the 42 counts written in the README, CONTRIBUTING, `docs/decisions/README.md` and `docs/LAYERS.md` must equal them; 7 phrases that count something else are allowlisted with the reason.
- Tests: `tests/test_readme_examples.py` (46), `tests/test_docs_paths.py` (19), `tests/test_prose_counts.py` (13), and new cases in `test_release_sh.py` (+7).
- `check_readme_examples.py --write`: rewrites, in the README, the output of every block the check compares (the Python print output, the CLI session, the SQL rows, the JSON values, the orders-5k text, the JavaScript, Go and Rust comment lines), through the check's own parsers, so the check passes after it with no further edit. It never writes a code line, a fence or prose. It refuses, and writes nothing, when two orders-5k runs differ or an output holds an absolute path the code does not contain, a temporary name, a timestamp or today's date (the registry's snapshot date is allowed). Rehearsed on the v1.1.9 data: it rewrote exactly the seven data-dependent blocks.
- `tools/check_refresh.py`: the missed-refresh decision of `check-refresh.yml` (the month checked, the window from the 15th at 00:00 UTC, ok or missed, the issue title and body), until now inline shell that had never run. A ten-case decision table runs through it and through the old shell, which agree on every case.
- `tools/check_consumers.py` and `consumer-watch.yml` (Tuesday 06:43 UTC, and dispatch): each registry in `tools/consumers.json`, read at its latest release tag, is `CURRENT`, `BEHIND_FIELDS_CHANGED`, `BEHIND_FIELDS_SAME`, `REVIEW_DUE`, `INTEGRITY_FAIL` or `UNREADABLE`, with qlf-sentinel's CC-2 keys and `vendored_from` reported as notes. One `Consumer lag: <name>` issue per consumer, label `consumer-watch`. Against Exchange Calendar v2.44.0: `CURRENT`, integrity OK, a CC-2 note for `vendored_at` and a convention note for `vendored_from`.
- Tests: `tests/test_readme_write.py` (22), `tests/test_check_refresh.py` (26), `tests/test_check_consumers.py` (23), `tests/test_consumer_watch_workflow.py` (5), and new cases in `test_readme_examples.py` (+1) and `test_check_refresh_workflow.py` (+1).
- ADR 0017, what the dates mean and what "valid on date D" answers. Dates are published as is, including those after the snapshot date. `status` is what SWIFT's file said on `meta.source_snapshot`, nothing more. A MIC is valid on D when `creation_date ≤ D < expiration_date` on the latest snapshot, a null `expiration_date` meaning open-ended: iso10383's convention, since SWIFT's factsheet and FAQ do not say whether the expiry date is the last valid day. The ADR lists what that answer does not cover, and names the v1.3.0 API: `valid_on(mic, date) -> bool | None` in the four wrappers and `iso10383 valid-on MIC YYYY-MM-DD`, with one cross-language case set on the boundary days. No code ships in this release.
- `tools/check_lei.py`, release gate 20: every non-null `lei` is checked for the ISO 17442-1 format and its ISO 7064 MOD 97-10 check digits. A failing LEI is never corrected; it needs an entry in the tool's `EXCEPTIONS` list (MIC, LEI, date, evidence), and an entry that no longer applies fails. Every LEI in every tagged snapshot passes (2,275 in v1.1.10). It runs in `validate-json`, as an advisory step of the refresh and as gate 20.
- `tools/check_csv_xml.py` and `fetch_swift_mic.download_xml()`: SWIFT's XML of the same publication is read as a second reading of the CSV, record by record, whitespace included, exit 0, 1 or 2. The refresh downloads it after the CSV, runs the comparison as an advisory step and prints the XML's `generated` (SWIFT's publication time) in the pull request's body; `meta.source_snapshot` still means the fetch date, and `generated` is not stored (the schema's `meta` has no key for it). Against the 2026-12-14 XML the v1.1.10 data is identical, and the parser strips edge whitespace from six values.
- `tools/check_gleif.py` and `.github/workflows/gleif-watch.yml` (06:37 UTC on the 20th, and dispatch, never on push): GLEIF's newest MIC-to-LEI file is compared with the operating MICs (`DISAGREE`, `GLEIF_ONLY_MIC`, `SWIFT_ONLY` counted), and GLEIF's API gives each LEI's registration and entity status. One `GLEIF cross-check` issue, label `gleif-watch`, through `audit_escalate.issue_action`. Nothing from GLEIF is committed, and no finding edits the data. Permissions: `contents: read`, `issues: write`.
- ADR 0015, the LEI in scope: `lei` is SWIFT's, published as is; its check digits are verified with an exceptions policy; GLEIF is an independent cross-check and its status findings are information, never data; ADR 0008 stands. The decisions index counts sixteen written ADRs and one reserved number, `0014`.
- `tools/succession_report.py` (report only): the MIC successions SWIFT's notes state. Twelve documented phrase rules find 41 candidate notes in the 2026-12-15 snapshot; each has a verdict in the tool's `REVIEWED` table (36 `edge`, 3 `not_succession`, 2 `name_only`), giving 35 edges: `replaced_by` 25, `duplicate_of` 2, `merged_into` 8, old → new, each with SWIFT's note verbatim. `--check` exits 1 on a candidate with no verdict, a reviewed MIC that is gone, or a reviewed note that changed; it runs in `validate-json` and, advisory, in the refresh (a draft pull request listing each one). `--history` gives the same 41 and 35 on all 17 release tags. Status, date and chain observations are reported, never failed. No data, schema or export changes.
- `docs/mic_succession_source.md`: the reconnaissance behind ADR 0018: the rules, every edge with its note, date adjacency (1,149 pairs, 13 of the 35 edges) and shared LEIs measured and set aside, and ga-group/iso10383 compared (one of its two code edges is stated by SWIFT).
- ADR 0018, how MIC succession is recorded: an edge only where SWIFT's note states it, with a reviewed verdict; kinds `replaced_by`, `duplicate_of`, `merged_into`; a generated companion file `iso10383-succession.json` with `successors(mic)` / `predecessors(mic)` in v1.3.0, and `iso10383.json` unchanged; succession does not assert validity on a date (ADR 0017). The decisions index counts seventeen written ADRs and one reserved number, `0014`.
- Tests: `tests/test_succession_report.py` (40).
- Tests: `tests/test_check_lei.py` (16), `tests/test_check_csv_xml.py` (13), `tests/test_check_gleif.py` (17), `tests/test_gleif_watch_workflow.py` (5); `tests/test_prose_counts.py` pins 20 gates, 8 workflows (7 scheduled), 16 written ADRs and 1 reserved.

### Changed
- Re-vendored ISO 3166 1.15.2 → 1.15.7 (upstream `sha256:30cf0f70…`) and Exchange Calendar 2.43.3 → 2.44.0 (upstream `sha256:5290c2c0…`) with `tools/revendor.py`; no set change in either; `review_by` follows the cadence rule.
- `gleif-watch`: LEI status findings no longer open the `GLEIF cross-check` issue; they are printed in every run's summary (`check_gleif.py --summary`). The first run (2026-12-24) found 168 of 1,013 LEIs not `ISSUED` and `ACTIVE`, a standing condition that kept the issue open and would hide a real `DISAGREE`. The report no longer prints GLEIF's LEI values, so nothing from GLEIF's licensed Mapping Table is copied (its licence asks for a SWIFT notice on any copy, in whole or in part). ADR 0015, amendment of 2026-12-24.
- **This release is 1.2.0, not 1.1.11.** README §Versioning and CONTRIBUTING say new MICs or new tooling make a minor release; this release adds new tooling, released ahead of the 2027-01-15 SWIFT refresh, on the 2026-12-15 data. v1.1.1 to v1.1.10 added MICs or tooling as patch releases against that policy; their tags stay as they are. Every plan labelled v1.2.0 (raising the declared minimum versions, ADR 0016; `valid_on`, ADR 0017) now targets v1.3.0, recorded as dated amendments to both ADRs. This 1.2.0 is not the MIC→BIC companion release that ADR 0009 declined.
- `tests/test_readme_figures.py` (RCP-21) also checks the README's three statements of the current snapshot against `iso10383.json`: the Source row's date and `meta.source_hash` prefix, the date in the examples' introduction, and the date and category count in the `market_category` sentence. The manual refresh of 2026-12-23 (PR #4, closed unmerged) moved the snapshot date and opened a ready-for-review pull request with these sentences still on 2026-12-15; a refresh with stale ones is now a draft. Sentences that compare two snapshots stay a human's review.
- Every `setup-go` step sets `check-latest: true`. The first CI audit ran on the runner's cached go1.27.4 and reported GO-2026-7038 (`encoding/json`, fixed in go1.27.5, already published); the audit now reads the newest patch release. Consumers building the Go wrapper should use go1.27.5 or newer.
- The refresh's pull request is a draft in six cases, not three: also when an LEI fails its check digits, when SWIFT's CSV and XML differ or the XML cannot be read, and when a note stating a MIC succession has no verdict. The README's "no CI monitors it" for the GLEIF comparison is replaced by `gleif-watch.yml`.
- `dtolnay/rust-toolchain` is pinned to a commit on its `master` branch (`d915a31`), with `toolchain:` set in every step, instead of a commit no branch or tag still references (ADR 0016, amendment of 2026-12-23).
- The CI poll in `release.sh` reads only push runs of `validate.yml` (`gh run list --workflow validate.yml --event push`, filtered again on `headSha`, `event` and `workflowName`). It selected runs by `headSha` alone, so a scheduled workflow starting on the release commit could decide the tag.
- A dry run of `release.sh` ends with `Dry run complete: nothing released.`; it used to print `Released v<version>.`
- The release gate reports a check that could not run (`ModuleNotFoundError`, `ImportError` or a Python traceback in its output, or an exit code the tool documents as "could not run") as `TOOL ERROR: <tool>: <reason>`, apart from a failed check. Both stop the release.
- `validate.yml` and the refresh's advisory docs check run `check_release_claims.py --pending` instead of `check_release_claims.py "$(cat VERSION)"`. A released version's list is a release-time snapshot, checked by the release gate for that version and not on later trees (RELEASE_PATTERN invariant 6), so a change between releases to a fact it pins no longer turns `main` red, as it did before v1.1.10's release-day re-vendor. No per-version list was changed.
- `tools/refresh_diff.py` compares every field of an entry and counts MICs: on the 2026-12-15 refresh it reports 13 changed MICs, including `GOTC` and `NDIG`, where it reported 12. `last_update_date` and `last_validation_date` are reported on their own line, outside the count. Each changed MIC is listed with old and new values.
- `scripts/prepare_release.py`'s date argument is optional and defaults to today in UTC; `--help` says so.
- README, CONTRIBUTING, `docs/AUDIT.md` and `docs/RELEASE_PATTERN.md`: 19 gates, five workflows (four scheduled), the claims CI checks, the preflight, the hash and the errata convention. Tests: root 227 to 298, total 345 to 416, twenty-four to twenty-nine test files.
- `check-wrappers` tests each wrapper on its declared minimum and on the current version: Python 3.9 and 3.15, Node 18 and 26, Go 1.21 and 1.27, Rust 1.71 and stable (eight entries, each with only its own toolchain; current versions checked on 2026-12-22 against python.org, the Node.js release table and go.dev). It tested Python 3.12, Node 22, Go 1.22 and stable Rust only. `check-cross-language` moves to Python 3.15, Node 26 and Go 1.27. No declared minimum changes; Python 3.9, Node 18 and Go 1.21 are past their end of life, and raising them is open for v1.3.0 (ADR 0016). README's wrapper table gives Rust's minimum as 1.71 (`rust-version`) instead of "edition 2021".
- Every job in every workflow runs on `ubuntu-24.04` instead of `ubuntu-latest`.
- Every action is pinned to a full commit SHA with a version comment: `actions/checkout` v7.0.1, `actions/setup-python` v7.0.0, `actions/setup-node` v7.1.0, `actions/setup-go` v7.0.0, `dtolnay/rust-toolchain` stable, `taiki-e/install-action` v2.87.26 (the pins ISO 4217 uses) and `peter-evans/create-pull-request` v8.1.4 (from v6; the inputs `refresh.yml` passes are unchanged). `setup-go` runs with `cache: false`, since the Go wrapper has no `go.sum`.
- Every Rust build and test runs with `--locked`, in CI and in `tools/check_cross_language.sh`. `release.sh` bumps the crate's own entry in `Cargo.lock` with `Cargo.toml` and stages the lock by name (23 paths); `check_version_consistency.py` fails when the two differ. Clippy's one finding, `should_implement_trait` on the public `Registry::from_str`, is allowed in place: renaming it would change the crate's interface.
- README, CONTRIBUTING, `docs/AUDIT.md` and `docs/RELEASE_PATTERN.md`, after the figures in the bullet above: eight CI jobs (from seven), six workflows (five scheduled; from five and four), fourteen written ADRs (from thirteen). Tests: root 298 to 358, total 416 to 476, twenty-nine to thirty-five test files.
- `pandas==3.0.5` joins `requirements-dev.txt` and `constraints.txt` (on Python 3.12 it brings `numpy` 2.5.5, `python-dateutil` 4.0.0 and `tzdata` 2026.6; `pip-audit --strict` finds nothing). `validate-json` and `refresh.yml` install it, and the release preflight requires it.
- `refresh.yml` treats stale README examples as it treats stale figures: its Validate step deselects `tests/test_readme_examples.py`, and the advisory docs check runs it and makes the pull request a draft when it fails.
- `taiki-e/install-action` v2.87.26 to v2.91.7 (`4fead11`, a lightweight tag), the newest v2 release whose manifest has a prebuilt `cargo-audit` 0.23.0 for x86_64 Linux; v2.87.26's stops at 0.22.2, so CI fell back to `cargo-binstall`.
- README, after running its examples: the orders-5k output is regenerated (`iso10383.parquet` is 204,066 bytes since v1.1.10, not 204,065, so the sum is 312,128, not 312,127, and the block ends with the empty line `analyze.py` prints); three pandas examples show the lines pandas prints (index names; `.to_string()` and `reset_index` in place of a `dtype` line); the CLI session shows four `lookup` fields, not six, because the sixth line's empty field is padded by the CLI; the workflow table gives `validate.yml` eight jobs (it said seven).
- README (CI jobs, refresh, release step 7, the defences against README drift, the tree) and CONTRIBUTING (CI table; adding a README example, naming a path, derived counts) describe the new checks. CONTRIBUTING no longer says the root suite has eight files. Tests: root 358 to 443, total 476 to 561, thirty-five to thirty-eight test files.
- `refresh.yml` runs `check_readme_examples.py --write` for all four groups after regenerating the exports, in the pull request's commit; the JavaScript quickstart prints a segment count, which the data changes. The docs check runs only the figure test and the claims check. The pull request is also a draft when `--write` refuses, and its body says the example outputs were regenerated and must be reviewed, and that figures are never regenerated.
- `check-refresh.yml` checks out the repository and passes the `refresh.yml` runs to `tools/check_refresh.py`; it keeps only the `gh` calls.
- README examples are named by the hash of their code, their text without the output the check compares, so a rewritten output keeps its name; text and JSON blocks are named by ordinal.
- `tools/audit_escalate.py`: the one-issue rule is `issue_action()`, used by `decide()` and by `check_consumers.py`.
- README: seven workflows, six scheduled; the consumer watch in section 22 and in the workflow table; the refresh section names the `create-pull-request` version the workflow pins (v8.1.4; it said v6). CONTRIBUTING: the refresh runbook after a data change, and adding a consumer. Tests: root 443 to 521, total 561 to 639, thirty-eight to forty-two test files.
- README: the dates paragraph says what `status` answers and what "valid on D" is, and links ADR 0017; the ADR index, the tree and CONTRIBUTING count fifteen ADRs. `docs/source_format.md` points to ADR 0017 for date semantics.

### Fixed

- `scripts/release.sh` regenerates the README example outputs (`check_readme_examples.py --write`) after the exports and before the gates. The orders-5k example prints the size of `iso10383.parquet`, whose footer carries the version: `1.1.10` to `1.2.0` made it one byte shorter, and the first v1.2.0 release run stopped at the test gate (204,066 bytes in the README, 204,065 on disk). The two release claims that pinned that byte count are replaced by claims that do not (the block itself is compared, exactly, by `test_orders_5k_output_is_stable_and_matches_the_readme`).
- `tests/test_readme_write.py::test_leaks` read `iso10383.json`'s meta dates, and a refresh sets `meta.source_snapshot` to the run date: the manual refresh of 2026-12-23 (run 51407471965) failed its Validate step because the snapshot date equalled the date the test checks. `leaks()` takes the allowed dates as a parameter (`allowed`, default the meta dates); the tests pass it, so no result depends on the day or on the data in the tree.
- `tests/test_release_sh.py::test_write_doc_hash_is_sha256sum_format` compared the message of `sha256sum -c`, which is translated (a French locale prints `Réussi`, not `OK`), so the suite failed on a non-English machine and would have stopped `release.sh` at its pytest gate. The test now checks the exit code and the `.sha256` file's content only.
- `scripts/release.sh` cut the tag message at 4,000 characters (`[:4000]`). The message is now `Release vX.Y.Z`, a blank line and the whole section; before `git tag -a` its body is compared byte for byte with the section read again from `CHANGELOG.md`, and a dry run prints it in full. The v1.1.10 tag is not moved ([1.1.10], Corrected).
- The README's manifest example hashed `iso10383.json`, which a refresh changes, so on a refresh branch it printed `False` until `release.sh` regenerated `registry_release.json`, and the examples check failed. It now hashes `schema.json`, listed in the manifest and not touched by a refresh.

### Corrected
- The [1.1.10] section omits the re-vendor it shipped (commit `17acefc`): ISO 3166 1.12.13 to 1.15.2 and Exchange Calendar 2.34.0 to 2.43.3, no change to the code or MIC sets. Its `vendored_from` line was also out of date at the tag: it says the committed Exchange Calendar meta "still names `calendar.json` until the next re-vendor", but at v1.1.10 the meta names `checksums.json` (`https://github.com/slimissa/exchange-calendar/blob/v2.43.3/checksums.json`).

## [1.1.10] - 2026-12-15

### Added
- `tools/revendor.py`: re-vendors one or both sibling snapshots in one command (`{iso3166|exchange_calendar|all} [--to X.Y.Z | --latest] [--date YYYY-MM-DD] [--check]`). It sets `source_version`, runs the generator's own fetch at the tag, recomputes `upstream_sha256` (from the tag) and `snapshot_sha256`, and writes `vendored_at` (UTC), `vendored_from` and `meta.review_by` with `source`, `source_version` and `vendored_at` equal at the top level and in `meta`. `--check` writes nothing and exits 1 if anything would change. `make revendor SIBLING=all`. `tools/cadence.py` holds the `review_by` cadence rule, shared with `tests/test_snapshot_meta.py`.
- `.github/workflows/check-siblings.yml`: every Monday at 06:30 UTC and on manual dispatch, runs both sibling drift checks with `--strict` and opens or comments on a `Sibling drift: <sibling>` issue when one fails. Scheduled only: `validate.yml` stays the one per-push workflow the release polls.
- ADR 0013 (`docs/decisions/0013-sibling-drift-against-tags.md`): sibling drift against release tags, the re-vendor tool and the weekly check; version drift stays a release blocker (RELEASE_PATTERN, unchanged).
- `tools/sibling_tags.py`: the latest strict-SemVer `vX.Y.Z` tag of a sibling, from `git ls-remote --tags`.
- Tests: `tests/test_sibling_tags.py` (25), `tests/test_revendor.py` (15), `tests/test_check_siblings_workflow.py` (6). Root 180 to 226, total 298 to 344.

### Changed
- `tools/check_iso3166_current.py` and `tools/check_exchange_calendar_current.py` compare against the sibling's latest release tag, never `main`, and cross-check the tag against the file's `meta.version`. They print `upstream version: vX.Y.Z`. On 2026-11-24 Exchange Calendar's `main` reverted its v2.34.0 release commit while the tag stayed; against `main` the release-gate form failed, against the tag it passes.
- A file at the tag that a check cannot read (missing file or key, empty set) fails with `upstream format changed at vX.Y.Z: ...`, never as stale, even with `--advisory`. This replaces the ISO 3166 check's "version not compared" note and the Exchange Calendar check's fallback to the sibling's `VERSION` file. Exit semantics are otherwise unchanged: content drift fails under `--strict`, version drift fails only with `--fail-on-version-drift`, an unreachable sibling fails unless `--advisory`.
- README (cross-reference check, gates 7 and 8, CI section, workflow count), CONTRIBUTING (re-vendor workflow) and `docs/AUDIT.md` describe the tag-based checks.
- Source refresh: SWIFT `ISO10383_MIC.csv` of 2026-12-15 (`sha256:1a5f43d602ff...`). 11 new MICs (7 operating, 4 segment), 0 removed, 13 changed.
- Counts: 2,893 to 2,904 MICs (operating 1,599 to 1,606, segment 1,294 to 1,298); `ACTIVE` 2,304 to 2,322, `UPDATED` 9 to 1, `EXPIRED` 580 to 581; 0 broken chains.
- New MICs (11), all `ACTIVE`, each with `creation_date` 2026-12-28, after the snapshot date: operating `AXBM`, `SEBM`, `SMVA`, `TRMX`, `UPSI`, `WEEU`, `XSXF`; segment `AMEU` (under `TPIC`), `AMUK` (under `ICPM`), `CPMX` (under `FREX`), `TRMB` (under `TRMX`).
- `UPDATED` to `ACTIVE` (9), no other field changed: `3DXE`, `AFSE`, `ASEX`, `BXDA`, `ENAX`, `ETOR`, `XADE`, `XATH`, `XIPO`.
- Newly expired (1): operating none; segment `BRDS`, `ACTIVE` to `EXPIRED` with `expiration_date` 2026-12-28, after the snapshot date (`last_update_date` 2018-11-26 to 2026-12-28, `last_validation_date` null to 2026-12-28).
- `HMTF`: `ACTIVE` to `UPDATED`, `market_name` `VORVEL BONDS` to `VORVEL BONDS - VORVEL EQUITIES` (`last_update_date` 2024-06-24 to 2026-12-28, `last_validation_date` null to 2026-12-28).
- `GOTC` and `NDIG` (both `ACTIVE`) no longer carry an `expiration_date` (was 2026-09-28). No non-expired entry carries one in this snapshot.
- README (every figure the refresh changed, the section 10 worked example re-run on the 2026-12-15 data, and the `GOTC`/`NDIG`, `BRDS`, `UPDATED` and new-MIC prose), CONTRIBUTING and `docs/LAYERS.md` follow the data. Doc-facts claims pin the new figures and refuse the old ones; `registry_release.json` is regenerated at the release.
- `tools/revendor.py` writes a `vendored_from` that names the file `upstream_sha256` is taken from: `checksums.json` for Exchange Calendar, where it wrote `calendar.json`. The committed Exchange Calendar meta still names `calendar.json` until the next re-vendor. `tests/test_revendor.py` checks the pairing for both siblings, and its fixture now builds the scratch snapshots at fixed versions, so a re-vendor of the committed files no longer breaks four of its tests.
- Tests: root 226 to 227, total 344 to 345 (`tests/test_revendor.py` 15 to 16).

### Corrected
- The [1.1.8] entry says "README, CONTRIBUTING and the number-pinning claims updated to these figures". No figure changed in v1.1.8 (its counts equal v1.1.7's): the README diff from v1.1.7 to v1.1.8 is the version badge only, CONTRIBUTING is unchanged, and the only claims added are the `"1.1.8"` release list. The entry also omits the ISO 3166 re-vendor from 1.12.5 to 1.12.7 (commit `ee843f2`).
- The annotated tag `v1.1.10` holds only the first 4,000 characters of this section, which had 5,061 when it was tagged: `scripts/release.sh` cut the tag message at 4,000 characters (`[:4000]`). `git for-each-ref --format='%(contents)' refs/tags/v1.1.10` prints 4,019 characters (the line `Release v1.1.10`, a blank line, the 4,000 characters and two newlines, one of them added by `for-each-ref`); `git cat-file tag v1.1.10` prints 4,149 bytes, the tag object's header lines included. This section is the full text; the tag is not moved.

## [1.1.9] - 2026-11-24

### Added
- `tools/consumers.json` (qlf-sentinel client contract CC-5): the registries that vendor `iso10383.json`, in iso3166's format. One consumer, Exchange Calendar, which keeps `tools/iso10383_snapshot.json` and reads `mic` (its `tools/check_mic_codes.py`, cited in the file's `_comment`).
- `tests/test_consumers_json.py` (4 tests): the key set, the `repo` pattern, `snapshot_path`, `fields_read` against the record fields of `schema.json`, unique names and repos, each field in that consumer's `docs/JOINS.md` row, and each repo linked in README section 22.
- `tests/test_scripts.py` (2 tests): `release.sh` contains no `git add -A`, `git add .` or `git add --all`, prints `git diff --cached --stat`, and every path it stages exists and covers what the generators write.
- `tests/test_snapshot_meta.py` (20 tests): for every registry snapshot's `.meta.json`, the five qlf-sentinel CC-2 keys inside `meta` with their types, `refresh_cadence` in `monthly`/`quarterly`/`yearly`, `review_by` = `vendored_at` + 1 cadence period (month-end clamped), equal top-level and nested copies, and `meta.source_version` = the snapshot's `source_version`; one negative case per rule.

### Changed
- `scripts/release.sh` stages the paths it writes by name (the version sites, the nine exports, the four bundled copies and `registry_release.json`) instead of `git add -A`, prints `git diff --cached --stat`, and exits 1 if anything is left unstaged or untracked. `--dry-run` prints the list instead.
- Tests: root 154 to 160, total 272 to 278. README, CONTRIBUTING, `tests/test_counts.json` and the doc-facts claims are synced; `registry_release.json` (`counts.tests`, `counts.claims`) is regenerated at the next release.
- Vendored snapshots re-vendored by their generators at the upstream tags: Exchange Calendar 2.27.0 to 2.34.0, ISO 3166 1.12.7 to 1.12.13. No change to the MIC or code sets (74 MICs, 252 codes). New `upstream_sha256`: `dae087fe56d4ebf409557b71249b7dc7a125dac3410767c81eba48990d803a65` (Exchange Calendar `checksums.json` at v2.34.0), `c4752297d0427e3e6ec929defd1cb717538ea4dc3c6721d6cce618cb8877a974` (ISO 3166 `iso3166.json` at v1.12.13). `vendored_at` 2026-11-23.
- Vendoring meta files (qlf-sentinel client contract CC-2): `meta` now also holds `source`, `source_version` and `vendored_at`, equal to the top-level copies, which stay for `gen_registry_release.py` and `check_*_current.py`. `refresh_cadence` follows the windows both files have always used: Exchange Calendar `monthly` to `quarterly` (`review_by` 2027-02-23), ISO 3166 `monthly` to `yearly` (`review_by` 2027-11-23). Rule: `review_by` = `vendored_at` + 1 cadence period, recorded in each `$comment` and README section 9.
- Tests: root 160 to 180, total 278 to 298 (counts, README, CONTRIBUTING and doc-facts claims synced).

## [1.1.8] - 2026-11-16

### Changed
- Source refresh: SWIFT `ISO10383_MIC.csv` of 2026-11-15 (`sha256:1d7f8aadd0ff...`). 0 new MICs (0 operating, 0 segment), 0 removed. Status changes: none.
- Counts: 2,893 MICs (1,599 operating, 1,294 segment), 2,304 active, 9 updated, 580 expired, 0 broken chains.
- Newly expired (0): operating none; segment none.
- Non-expired entries that carry an `expiration_date`: `GOTC`, `NDIG`, kept as published.
- README, CONTRIBUTING and the number-pinning claims updated to these figures.

## [1.1.7] - 2026-11-12

### Corrected
- `upstream_sha256` in `tools/exchange_calendar_snapshot.meta.json` did not reproduce from the tag it names (recorded `9b69a8989b216aed327adb702f641b52fd7be7777075344beaf16b8cdd5492a9`, introduced in v1.1.2). The old value is the digest of `calendar.json` at an untagged commit (d797fb6, 2026-11-08), not at the pinned tag. It is now the SHA-256 of the sibling's `checksums.json` at the pinned tag, which lists the digest of every `exchanges/*.json` file the generator reads. The ISO 3166 value was checked and reproduces.
- README worked example (section 10) printed values from v1.1.0 (expired since 2024-01-01: 82 instead of 96; `df.shape` 2883; 2026 expirations 32 instead of 46), and the `examples/orders-5k` output was stale. Both now come from the v1.1.6 data.
- README reproduce-every-number row for the release gates printed 17; the count is 18.
- README null counts, category counts, country counts and the Exchange Calendar breakdown corrected, and the sentence "seventeen files in `tests/`" now states the real count. The manifest section no longer names a consumer.

### Added
- README: the two hashes in a snapshot's meta file and what the manifest does not prove; the refresh workflow as it behaves; `scripts/prepare_release.py`; the two-layer defence against README drift (claims pin text, the figure test pins figures to the data); five limitations, two FAQ entries and two deferred items.

### Documented
- README: an `EXPIRED` entry can carry an `expiration_date` after the snapshot date. In the 2026-11-09 data these are `BRED`, `MAQE`, `RVSA`, `TPSO`, `TUOB`, `VCMO` (dated 2026-11-23), kept as published.

### Changed
- Exchange Calendar snapshot re-vendored from 2.26.0 to 2.27.0 (the live sibling had moved; the release gate refuses drift). MICs: 74 to 74.
- `tools/release_claims.json`: doc-facts that pinned the corrected README sentences were updated (see the commit message for each).
- No data change. `iso10383.json` is the v1.1.6 file.

## [1.1.6] - 2026-11-10

### Corrected
- README quoted the test counts of v1.1.4 in three places after v1.1.5 had raised them (`| **Tests** |` row, the `147 passed` example, and the sentence on the root test suite). They now match `tests/test_counts.json`. v1.1.5 shipped with those three lines stale: the figure test checked data figures only.

### Changed
- `tests/test_readme_figures.py` also checks the README's test counts against `tests/test_counts.json`, and checks that the declared root count equals what pytest collects. No test was added, so the counts do not change.
- No data change. `iso10383.json` is the v1.1.4 file.

## [1.1.5] - 2026-11-10

### Added
- `tests/test_readme_figures.py` (RCP-21): the README figures about the data (counts, status split, hierarchy rows, LEI and date columns) must match `iso10383.json`, and `meta.counts` must match the entries. All mismatches are reported in one run.
- `scripts/prepare_release.py` and `tests/test_prepare_release.py` (RCP-25): the CHANGELOG step of a release, with refusals for a misplaced `[Unreleased]`, empty content, placeholders and an existing version.

### Changed
- `refresh.yml` gains an advisory docs step. A refresh pull request becomes a draft with a stale-figures warning when the figure test fails. It does not run a manifest check, which is always stale until `release.sh` regenerates it. Its Validate step deselects the figure test, so the pull request still opens when the README is stale.
- Tests: root 147 to 154, total 265 to 272. README, CONTRIBUTING, `tests/test_counts.json` and the claims are synced.

### Not changed
- No data change. `iso10383.json` is the v1.1.4 file.

## [1.1.4] - 2026-11-09

### Changed
- Source refresh: SWIFT `ISO10383_MIC.csv` of 2026-11-09 (`sha256:1d7f8aadd0ff...`). 10 new MICs (5 operating, 5 segment), 0 removed. Status changes: ACTIVE to EXPIRED 14, ACTIVE to UPDATED 9, UPDATED to ACTIVE 21.
- Counts: 2,893 MICs (1,599 operating, 1,294 segment), 2,304 active, 9 updated, 580 expired, 0 broken chains.
- Newly expired (14): operating `BRED`, `MAQE`, `NESI`, `RABL`, `RABO`, `RVSA`, `TPSO`, `VCMO`; segment `ILCM`, `IOFX`, `IOMM`, `MSCC`, `TSMM`, `TUOB`.
- README, CONTRIBUTING and docs/LAYERS.md figures updated to these counts.

### Corrected
- README stated that `expiration_date` is present exactly when `status` is `EXPIRED`. Two `ACTIVE` entries (`GOTC`, `NDIG`) carry a date in this snapshot, kept as published. The README now says to test `status`.
- README stated 376 operating MICs with at least one segment since the v1.1.1 rewrite. The registry gave 368 before this refresh and gives 369 now. The row is corrected.

## [1.1.3] - 2026-11-09

### Fixed

- `tools/iso3166_snapshot.meta.json`: `snapshot_sha256` held a value that
  was not the SHA-256 of `tools/iso3166_snapshot.json`. It now matches
  the file and the value in `registry_release.json`.

### Added

- Gate 18 (`gen_registry_release.py --check`) now also fails when a
  snapshot `.meta.json` `snapshot_sha256` differs from the actual hash of
  the snapshot file. The number of gates is unchanged.
- Tests: `test_meta_snapshot_sha256_matches_the_file` (two cases) and a
  `--fail-on-version-drift` test for each of the two `check_*_current.py`
  tools.

### Corrected

- The v1.1.2 notes above named a flag, `--update-readme-counts`, that
  never existed, and gave the test counts as 144 and 262. The counts at
  v1.1.2 are 143 root and 261 in all. The tag v1.1.2 is not moved (ADR 0005).
- The v1.1.2 release shipped a wrong ISO 3166 `snapshot_sha256` in its
  `.meta.json` (see Fixed). `registry_release.json` carried the right hash.

### Tests

- The root suite grows from 143 to 147 tests: 265 across all five suites.

## [1.1.2] - 2026-11-08

### Added

- `registry_release.json` and `registry_release.schema.json`. The
  file carries the version, tag and tag-object SHAs, a SHA-256 for
  every listed file, the counts, and the two vendoring edges. It is
  generated by `tools/gen_registry_release.py` and is gate 18 of the
  release script.
- `Makefile` target `registry-release`.
- `SECURITY.md` — how to report a vulnerability, what is in scope,
  and the `## Data integrity` section.
- `--fail-on-version-drift` on `check_iso3166_current.py` and
  `check_exchange_calendar_current.py`. `release.sh` passes it on
  gates 7 and 8; `validate.yml` does not.
- `upstream_sha256` and `snapshot_sha256` in the two snapshot
  `.meta.json` files, so a derived snapshot can prove what it read
  and what it wrote.
- `tests/test_fetch_swift_mic.py`, `tests/test_counts.json`, and
  the `valid_seventeen_plus_one.csv` fixture.
- `tests/test_cli.py::test_cli_is_case_insensitive`.

### Changed

- `iso10383_cli.py` is case-insensitive for `MIC` and the
  `--country`, `--status`, `--category`, `--mic-type` filters,
  matching the four wrappers. `list --country us` now returns rows.
- The fetcher raises on unexpected CSV columns, as ADR 0003
  states.
- The README prose carries no version number, claim count, or
  snapshot version; those are in `registry_release.json`.
- `docs/JOINS.md` no longer names a snapshot version.
- `docs/LAYERS.md` and D15 state that the wrappers are source-only.
- The test counts move from 140 root / 258 total to **143 root /
  261 total**. JavaScript counts 29 as `node --test` reports them
  (28 `test()` definitions plus the fixture-anchor module).
- The `[Unreleased]` section's compare base is `v1.1.2...HEAD`.

### Fixed

- The `v1.1.0` release notes claimed `descendants`, `root` and
  `siblings` methods on the four wrappers. They were never implemented; the wrapper surface is eleven query methods,
  unchanged.
- `check_release_claims.py`'s docstring now matches the code: a
  claim about a missing file fails.
- Three ADRs gained dated amendments: 0005 (Decision 4 and Scope),
  0010 (the `schedule:` sentence), 0011 (the `meta.updated`
  retraction).

## [1.1.1] - 2026-11-06
 
### Changed
- README rewritten to the ISO 4217 / ISO 3166 bar.
- 24 sections, 14 at-a-glance rows, 17 gates in the release pipeline.
- 18 data figures re-derived from the tree.
- 50 internal links, all verified against the tree's heading slugs.
- `release_claims.json`: 5 claims updated to match the new README counts
  (tests-258, 201 total, 179 doc-facts, 185 for 1.1.0, 15 examples).

## [1.1.0] - 2026-11-04

### Added
- `Makefile` with `package`, `build-wheel`, and `test` targets.
- `check-sources.yml` workflow for weekly SWIFT URL health monitoring.
- `examples/orders-5k/` demo showing the cost of not joining on MICs.
- `docs/ENRICHMENT.md` explaining why nullable fields are null.
- `docs/decisions/README.md` navigation index for the twelve ADRs.
- `descendants`, `root`, and `siblings` methods to all four wrappers.

### Changed
- `RELEASE_PATTERN.md` now sanctions the one-per-push-workflow variant.
- `docs/decisions/v1.0.0-decisions.md` now has per-decision `**Status:**` lines, stale references fixed, and D14 clarified.
- The README now carries durable framings ("A verification document exists per release", "twelve ADRs plus the register").
- Claims and test counts synced across the tree (184 claims, 140 tests).

### Fixed
- Resolved contradictions in ADRs 0003, 0005, 0007, 0008, 0009, and 0010.
- Added `dist/` and `build/` to `.gitignore` to prevent `release.sh` from failing after `make build-wheel`.

## [1.0.5] - 2026-11-03

### Added

- `--today` flag to `check_registry_freshness.py`.
- `expired_tie_break_mic_synthetic` fixture case to test the deterministic tie-break in `expired()`.
- `--allow-missing` flag to `sync_wrappers.py` for the "wrappers being built" case.
- `constraints.txt` pins output-affecting dependencies (`pyarrow`); every
  CI job that installs `pyarrow` uses `-c constraints.txt`.
- `export_parquet.py --check` compares bytes; footer metadata is sorted
  before write; two runs on the same pyarrow version are byte-identical.
- `gen_iso3166_snapshot.py --check` and `gen_exchange_calendar_snapshot.py
  --check` verify the committed snapshot against the pinned tag.
- New CI job `check-snapshots` runs both generator `--check`s; both also
  run in `release.sh`'s gate.
- `exchange_calendar_snapshot.json` now declares `source_version`.
- Two new mojibake byte patterns in `tools/check_mojibake.py`
  (`\xc3\xa2\xe2\x82\xac` for the cp1252 read of an em-dash or curly
  quote, `\xef\xbf\xbd` for the U+FFFD replacement character), with
  `tests/test_check_mojibake.py` exercising each class at runtime.
- `scripts/release.sh` verifies the tag message `git` recorded
  (`for-each-ref --format='%(contents)'`) against the intended file
  after tagging; on mismatch the local tag is deleted and nothing is
  pushed. Backstop for `--cleanup=verbatim`.
- `docs/RELEASE_PATTERN.md` synced with ISO 4217's copy: `[Unreleased]`
  rule, invariant 5 extensions (Rule A, gate-block shape), invariant 6
  extensions (`poll_ci` reference, `check_workflows_covered` trigger),
  version-pinned byte outputs + settings/render corollaries, and
  operator-hygiene rules 6, 6b, 6c, 6d, 7, 8. The self-trigger rule
  gains a whitespace-normalization note; rule 6d gains a wrong-parser
  extension (grep on JSON is blind to escaped characters).
- `README.md` rewritten to the ISO 4217 verifiable-claim bar; every number traces to a command recorded in `docs/README-AUDIT-NOTES.md`.
- ADRs 0008 to 0012 (MIC to LEI and MIC to BIC companions declined, the
  platform charter, reprocessing, the agent read surface), with the
  reconnaissance documents `docs/mic_lei_source_format.md` and
  `docs/mic_bic_source_format.md`. `docs/decisions/v1.0.0-decisions.md`
  gains amendments to D11 (two) and D17 (one); ADRs 0003, 0007, 0010 and
  0011 gain dated amendments.

### Changed

- `expired()` in all four wrappers now sorts by `(expiration_date, mic)` instead of source order.
- `check_iso3166_current.py` and `check_exchange_calendar_current.py` treat an unreachable sibling as a failure, not a silent pass.
- `release.sh` gate list drops the duplicate `test_pip_pins.py` call; the README now says "17 release-gate checks".
- README, CONTRIBUTING, and `release_claims.json` test counts synced to 140 root / 258 total.
- Cross-reference validation is now blocking by default.
- `check_iso3166_current.py` and `check_exchange_calendar_current.py`
  compare the local `source_version` against upstream and warn on version
  drift; content drift (code or MIC set difference) still fails `--strict`.
- `check_iso3166_current.py` and `check_exchange_calendar_current.py` exit 1
  when the sibling cannot be reached, because nothing was compared; the new
  `--advisory` flag restores exit 0 for that case. Before, an unreachable
  sibling exited 0 even under `--strict`.
- `check_cross_language.sh` accepts `--strict`; a skipped suite fails
  the release gate.
- `release.sh`'s verification-doc template runs each gate and records its
  exit code via `GATE_LOG`, replacing the hard-coded `pass` strings.
- `release.sh` invokes `check_cross_language.sh --strict`.
- `tools/check_mojibake.py`'s docstring: the provenance notes for the
  four existing patterns credited "check mark" and "box drawing" to
  patterns that actually match the Mathematical Operators and General
  Punctuation Unicode blocks. Corrected.
- `tools/check_snapshot_freshness.py` and
  `tools/check_registry_freshness.py` name the two mechanisms
  (scheduled re-verification vs cross-reference check) and the tools
  that implement each.
- `README.md` release step 5 gate list now names both
  `gen_*_snapshot.py --check` gates that `release.sh` runs.
- `refresh.yml` passes `--version "$(cat VERSION)"` to the fetcher, computes
  the branch name and PR title in a prior step, installs `pyarrow` with
  `-c constraints.txt`, and runs the version-consistency check.
- CI runs `check_iso3166_current.py` and
  `check_exchange_calendar_current.py` with `--strict`.
- The Exchange Calendar snapshot was regenerated after that registry
  renamed `XBEK`, `XNBO` and `XQSE` to `XBEY`, `XNAI` and `DSMD`;
  `KNOWN_EXCHANGE_CALENDAR_GAPS` in `tools/validate.py` is now empty
  (ADR 0007 amendment).
- `scripts/release.sh` preconditions: a fresh `git fetch origin main` with
  `HEAD` compared to `origin/main`, a check for the tag on `origin`, the
  `gh` CLI required for the CI poll, and the tag message written to a file.
  The gate gained the snapshot-freshness and mojibake checks. The CI poll
  waits up to 600 seconds.

### Fixed

- Go wrapper's `ByMIC` and query methods now return a deep copy (`cloneMIC`), preventing callers from mutating the registry through `*string` pointer aliases.
- Python wrapper's `_bundled_path()` uses `read_text()` directly, fixing a crash on zipapp/frozen installs.
- `validate.py` now rejects `--only` combined with `--skip`.
- Removed `check_iso4217_current.py` (it was an inactive no-op).
- Fixed stale references to `test_check_release_claims.py` in `docs/AUDIT.md`.
- Fixed the README's Tests table rows, which still showed T0's counts.
- Python `validate()` uppercases its input, matching `by_mic` and the
  other three wrappers.
- Python `__main__.py` uses `from __future__ import annotations`,
  restoring Python 3.9 compatibility.
- Go `Expired()` uses `sort.SliceStable`, matching the other three
  wrappers' tie order.
- The SQLite SQL file's self-referencing FK is deferrable; with `PRAGMA
  foreign_keys = ON`, the file loads cleanly.
- The generic SQL file is safe to run twice (category inserts now carry
  `ON CONFLICT DO NOTHING`).
- The PostgreSQL SQL file no longer references a `countries` table it
  never creates.
- `git tag -a -F` uses `--cleanup=verbatim`, preserving `### Heading`
  lines in tag messages.
- `check_no_orphan_variables` in `scripts/release.sh`: the comment
  filter was `^\s*#`, which never matched because `grep -n` prefixes
  every line with `LINENUM:`. Now `^[0-9]+:\s*#`. Variables mentioned
  in comments were being reported as orphans.
- `tools/check_release_claims.py`: an absent-only claim on a missing
  file used to pass vacuously; missing is now a failure for any claim
  shape. No current claim relied on the old behavior.
- The `REMOVED > 0` guard in `refresh.yml` never fired: the step read
  `tee`'s exit code, not the tool's. The refresh PR now opens as a draft
  when `refresh_diff.py` exits 1 (ADR 0003 and ADR 0011 amendments).
- `refresh.yml` computed its branch name and PR title with `$(date ...)`
  inside action inputs, which are not expanded. Now computed in a prior
  step.

### Tests

- The root suite grew from 132 to 140 tests.
- The release manifest grew from 148 to 182 claims.
- Fixture cases for lowercase `by_mic`, `segments`, `by_status`,
  `by_category`, and expired tie order.
- `test_checks.py` and `test_fixture.py` validate the checking tools and
  the shared fixture itself. Four tests pin the unreachable-sibling
  behavior of the two `check_*_current.py` scripts.
- Manifest grew from ~60 to 100+ claims covering every previously-fixed
  drift class.
- `tests/test_check_mojibake.py`'s docstring assertion normalizes
  whitespace (`" ".join(doc.split())`) before substring checks; a line
  break is a formatting choice, not a semantic change.

### Removed

- The ISO 4217 `--check` step is removed from CI (no ISO 4217 snapshot;
  the tool was first retained in the tree with a docstring note, then deleted in this same release; see Fixed).

## [1.0.4] - 2026-09-28

### Added

- `docs/JOINS.md` — the MIC join graph from the leaf side. Names
  every registry that references `mic`, the field on each, and the
  granularity (operating / segment / either). Surfaces the
  distinction no root registry can see.

### Changed

- `scripts/release.sh` polls every per-push workflow for the
  release SHA, not just the first. With one workflow today, the
  behavior is identical; when a second is added, the poll already
  covers it. Ported from ISO 3166 v1.6.3, which adopted it from
  ISO 4217 at commit `1f38fb4`.
- `docs/RELEASE_PATTERN.md` names the monthly-cadence shape:
  `meta.source_snapshot` as the freshness field for a registry
  whose source is a calendar publication, 60 days as two missed
  cycles. Contributed by ISO 10383.

### Fixed

- None. Registry data, schema, CLI, and wrapper APIs unchanged
  from v1.0.3.

### Corrected

- The annotated tag messages of v1.0.0–v1.0.4 lack every `###`
  heading line: git's default message cleanup removed them before
  `--cleanup=verbatim` (`8abd5bc`, 2026-10-17, in v1.0.5). The
  CHANGELOG sections are the full text; no tag is moved.
  
## [1.0.3] - 2026-09-28

### Added

- `scripts/release.sh` preflight `check_no_orphan_variables` — warns
  on variables that are expanded but never assigned. Catches the
  class of failure that produced ISO 3166's v1.6.2 partial release.
  Deferred from v1.0.2 due to a patch anchor mismatch.
- `tools/check_release_claims.py` and `tools/release_claims.json` —
  a release-claims gate that fails the release if the CHANGELOG's
  `[X.Y.Z]` section claims something the tree does not contain.
  Adopted from ISO 3166 v1.6.5.

### Changed

- `.github/workflows/validate.yml` and `scripts/release.sh` run the
  release-claims check.

### Fixed

- None. Registry data, schema, CLI, and wrapper APIs unchanged from
  v1.0.2.

## [1.0.2] - 2026-09-28

### Added

- `tools/check_snapshot_freshness.py` — checks each vendored snapshot
  against its `meta.review_by` date. Reads the date from a sibling
  `tools/<stem>.meta.json` when present, from the snapshot's own
  embedded `meta` block when not. Three states: ISO date (fail if
  past), `closed` (never checked), `null` (warn only).
- `tools/iso3166_snapshot.meta.json` and
  `tools/exchange_calendar_snapshot.meta.json` — vendoring metadata
  for the two cross-registry snapshots.
- `tools/check_mojibake.py` — scans committed files for the four byte
  patterns that indicate a decode/encode cycle went wrong. Adopted
  from ISO 3166 v1.5.3. `CONTRIBUTING.md` § Mojibake describes the
  skip marker.
- `docs/RELEASE_PATTERN.md` — the co-authored release-pattern
  document. ISO 10383's copy records this registry's divergences:
  one per-push workflow (the pattern assumes the general case), and
  the ADR 0005 tag-move exception.
- ADR 0005 Scope section, citing `RELEASE_PATTERN.md`'s
  tag-immutability exception. Names both cases: pipeline-failure
  before verification, and post-tag-step failure.

### Changed

- `tools/check_snapshot_freshness.py` renamed to
  `tools/check_registry_freshness.py`. The old name collided with
  ISO 4217's and ISO 3166's tool of the same name, which answers a
  different question. The rename matches the split ISO 4217
  established: registry freshness is one tool, snapshot freshness
  is another.
- `scripts/release.sh` header cites `docs/RELEASE_PATTERN.md` and
  records the two divergences.

### Fixed

- None. This release is a housekeeping release. The registry data,
  schema, CLI, and wrapper APIs are unchanged from v1.0.1.

## [1.0.1] - 2026-09-25

### Added

- ADR 0005, tag discipline: a release tag is created only after the CI
  run on the pushed commit completes successfully, and the verification
  document records the commit SHA and the tag-object SHA on separate
  lines.
- ADR 0006, CI toolchain parity: every CI job installs every package
  its code imports, and `tools/check_cross_language.sh` is the canary.
  A follow-up to the three CI-only failures found during the v1.0.0
  release.
- ADR 0007, cross-registry allowlist: `tools/validate.py` separates
  expected Exchange Calendar gaps from unexpected ones with an explicit
  allowlist (`KNOWN_EXCHANGE_CALENDAR_GAPS`); adding to it requires an
  ADR amendment.
- `docs/v1.0.1-verification.md`, recording the nine gates that passed.

### Changed

- Cross-registry validation is blocking by default (D6). A MIC that
  Exchange Calendar references, that is absent from `iso10383.json`
  and not in the allowlist, now fails `tools/validate.py`.
  `--advisory` restores the v1.0.0 behavior.

## [1.0.0] - 2026-09-24

### Added

- `iso10383.json`: one array of Market Identifier Codes parsed from
  SWIFT's published ISO 10383 file. Each entry is an operating or a
  segment MIC; operating MICs reference themselves and segment MICs
  point to a parent (D2, D3, ADR 0002). `market_category` uses the 16
  ISO codes exactly, as a closed enum (D4, D5, ADR 0004).
- `schema.json` and the six-layer validator `tools/validate.py`.
- SQL, CSV and Parquet exports, each generated by a tool with a
  `--check` mode (`export_sql.py`, `export_csv.py`, `export_parquet.py`).
- Four language wrappers (Python, JavaScript, Rust, Go), each bundling
  a byte-identical copy of the registry, with package versions that
  track the registry version (D15, D16), and `tools/sync_wrappers.py`.
- The command-line interface `tools/iso10383_cli.py`, with a `check-cli`
  CI job.
- `tools/check_version_consistency.py` (D8) and `scripts/release.sh`
  (D12).
- Cross-registry validation against committed snapshots of ISO 3166 and
  Exchange Calendar (D6), advisory in this release. Three Exchange
  Calendar MICs absent from the registry (`XBEK`, `XNBO`, `XQSE`) were
  reported as warnings; Exchange Calendar later renamed them (see the
  2026-10-10 amendment to ADR 0007).
- The monthly-refresh design (ADR 0003): a 60-day freshness gate (D9)
  and the rule that a removed MIC needs human confirmation (D10).
- `CONTRIBUTING.md` (D13).
- Verified at release: 66 root tests pass and five cross-language
  suites pass (`docs/v1.0.0-verification.md`).

## [0.1.0] - 2026-09-23

### Added

- The initial parser, `tools/fetch_swift_mic.py`, which turns SWIFT's
  published ISO 10383 file (the 2026-09-23 publication) into
  `iso10383.json`. The source format is recorded in
  `docs/source_format.md` and ADR 0001.
- The operating/segment type model (ADR 0002), the monthly-refresh
  design (ADR 0003) and the market category codes (ADR 0004).
- The initial `docs/PROVENANCE.md`, `docs/LAYERS.md` and
  `docs/action_types.md`.
- Wrapper packages for Python, JavaScript, Rust and Go, installed from
  the repository rather than from a package registry.

[Unreleased]: https://github.com/slimissa/iso10383/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/slimissa/iso10383/compare/v1.1.10...v1.2.0
[1.1.10]: https://github.com/slimissa/iso10383/compare/v1.1.9...v1.1.10
[1.1.9]: https://github.com/slimissa/iso10383/compare/v1.1.8...v1.1.9
[1.1.8]: https://github.com/slimissa/iso10383/compare/v1.1.7...v1.1.8
[1.1.7]: https://github.com/slimissa/iso10383/compare/v1.1.6...v1.1.7
[1.1.6]: https://github.com/slimissa/iso10383/compare/v1.1.5...v1.1.6
[1.1.5]: https://github.com/slimissa/iso10383/compare/v1.1.4...v1.1.5
[1.1.4]: https://github.com/slimissa/iso10383/compare/v1.1.3...v1.1.4
[1.1.3]: https://github.com/slimissa/iso10383/compare/v1.1.2...v1.1.3
[1.1.2]: https://github.com/slimissa/iso10383/compare/v1.1.1...v1.1.2
[1.1.1]: https://github.com/slimissa/iso10383/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/slimissa/iso10383/compare/v1.0.5...v1.1.0
[1.0.5]: https://github.com/slimissa/iso10383/compare/v1.0.4...v1.0.5
[1.0.4]: https://github.com/slimissa/iso10383/compare/v1.0.3...v1.0.4
[1.0.3]: https://github.com/slimissa/iso10383/compare/v1.0.2...v1.0.3
[1.0.2]: https://github.com/slimissa/iso10383/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/slimissa/iso10383/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/slimissa/iso10383/commits/v1.0.0
<!-- 0.1.0 was never tagged. The link is the Phase 1 commit that added the parser. -->
[0.1.0]: https://github.com/slimissa/iso10383/commit/5fd0bfd0a9d1b8a2856e781f7c724f2dda681276
