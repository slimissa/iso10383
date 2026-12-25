# 0016 — Dependency audits, the Rust lock and the toolchain versions CI tests

**Status:** Accepted
**Date:** 2026-12-22
**Supersedes:** none
**Superseded by:** none

---

## Context

ISO 3166's return report of 2026-12-15 raised two findings that hold
here too.

1. **No dependency audit runs anywhere (H1).** No workflow runs
   `cargo audit`, `govulncheck`, `pip-audit` or `npm audit`. On
   2026-12-06 RustSec published RUSTSEC-2026-0649 and RUSTSEC-2026-0650
   against `serde_json`, a dependency of the Rust wrapper. The wrapper's
   `Cargo.lock` was gitignored ("Library crate: Cargo.lock is not
   committed, by Cargo convention for libraries"), so CI resolved
   `serde_json` afresh on every run and picked up the fixed release by
   itself. Nothing reported the advisory, and nothing would have
   reported one without a fixed release.
2. **One toolchain per language, on floating runners (M1).** The
   wrappers declare Python 3.9 (`requires-python = ">=3.9"`), Node 18
   (`"engines": {"node": ">=18"}`) and Go 1.21 (`go 1.21` in `go.mod`),
   and README's wrapper table repeats them. CI tested Python 3.12,
   Node 22, Go 1.22 and stable Rust only, on `ubuntu-latest`. The
   declared minimums were promises nothing checked, and the Rust crate
   declared no `rust-version`. Nothing ran `cargo clippy` or `go vet`.

What each wrapper depends on, read from its manifest on 2026-12-22:

| Wrapper | Third-party dependencies |
|---------|--------------------------|
| Rust | `serde` (feature `derive`) and `serde_json`; 11 crates once resolved, plus the crate itself |
| Python | none at run time (`pyproject.toml` has no `dependencies`); development tools in `requirements-dev.txt`: `jsonschema`, `pyarrow`, `pytest`, `pyyaml`, with `-c constraints.txt` |
| JavaScript | none: `package.json` has no `dependencies` or `devDependencies`, and there is no lockfile |
| Go | none: `go.mod` has no `require` and there is no `go.sum` |

---

## Decision

### 1. The Rust lock is committed

`wrappers/rust/Cargo.lock` is committed, as Exchange Calendar and
Corporate Actions do. The crates the audit reads are then the crates CI
builds and tests, and a new advisory against a locked crate turns the
audit red instead of disappearing into the next fresh resolution.

- Every Rust build and test runs with `--locked`, in CI and in
  `tools/check_cross_language.sh`, so a build never rewrites the lock.
- `scripts/release.sh` already bumps the crate version in
  `Cargo.toml`; it now bumps the crate's own entry in `Cargo.lock` in
  the same step and stages the lock by name.
  `tools/check_version_consistency.py` reads the lock as a version
  site.
- The lock is written in format 3, which Cargo reads from 1.53 on;
  Cargo 1.97 writes format 4 (readable from 1.78) unless the crate's
  `rust-version` is lower. With `rust-version = "1.71"` (decision 4)
  Cargo keeps format 3, so the minimum toolchain can read the lock it
  is tested with.
- **How the lock changes:** by hand, in a session, never by a bot:
  `cargo update` (or `cargo update -p <crate>` for one advisory), then
  `cargo audit`, `cargo test --locked` and `cargo clippy --all-targets
  --locked -- -D warnings` on the result, committed with the audit
  output in the session's record. Dependabot and Renovate are not
  adopted: a pull request opened by a bot is a change nobody has read,
  and this repository's changes go through reviewed sessions.

### 2. What is audited on every push, and why

`validate.yml` runs these on every push and pull request, and each one
blocks:

| Ecosystem | Command | What it reads |
|-----------|---------|---------------|
| Rust | `cargo audit` in `wrappers/rust` | the committed `Cargo.lock`, against the RustSec advisory database |
| Rust | `cargo clippy --all-targets --locked -- -D warnings` | the crate's code; a lint, not an audit, run on stable only (lints change between toolchains) |
| Go | `govulncheck ./...` in `wrappers/go` | the module (no dependencies) and the standard library of the Go version the job runs, against the Go vulnerability database |
| Go | `go vet ./...` | the module's code |
| Python | `pip-audit -r requirements-dev.txt --strict` | the development tools and everything they pull in: `pip-audit` resolves the file with pip, which applies its `-c constraints.txt` line (pyarrow 25.0.1), and audits the resolved set against the PyPI advisory data; `--strict` fails the run when a package cannot be resolved or audited |

The tool versions are pinned in the workflow: `cargo-audit` 0.23.0
(installed by `taiki-e/install-action`, pinned by commit),
`govulncheck` v1.11.0 and `pip-audit` 2.10.1.

`govulncheck` reads the standard library of the Go it runs with. The
audit therefore runs on the current Go, not on the declared minimum:
Go 1.21 is out of support, and its standard library carries advisories
that will never get a 1.21 fix, so an audit on 1.21 would be red for
ever without saying anything about this module.

### 3. Daily, and one issue per failing tool

The audit database changes without a commit here, so a green push says
nothing about tomorrow. `.github/workflows/scheduled-audits.yml` runs
the three audits daily at 05:17 UTC (and on manual dispatch, never on
push), one job per tool so that one red audit cannot hide another.
Each job hands its tool's JSON report and exit code to
`tools/audit_escalate.py --tool {cargo-audit,govulncheck,pip-audit}`,
which decides, from the report and the body of the open issue:

- **upsert:** failing (a vulnerability, or a non-zero exit with no
  readable report): create or update one issue, `Scheduled <tool>
  audit failing`, label `security-audit`, with the advisory IDs and the
  run URL. A missing report is said to be missing, never read as clean.
- **close:** green and the issue is open: close it with the run URL.
- **none:** green and no open issue.

The script generalises Exchange Calendar's
`tools/cargo_audit_escalate.py` to three tools; its tests carry over
that script's cases. The workflow has `contents: read` and
`issues: write` only. It is scheduled only, so `scripts/release.sh`
still polls one per-push workflow (`validate.yml`).

### 4. The versions CI tests

Each wrapper suite runs on the **declared minimum** and the **current**
version of its language, on a pinned runner image, `ubuntu-24.04`
(every version below installs there; `ubuntu-22.04` is not needed):

| Language | Minimum (declared) | Current (2026-12-22) | Source for "current" |
|----------|--------------------|----------------------|----------------------|
| Python | 3.9 | 3.15 (3.15.3, the newest stable) | python.org/downloads |
| Node | 18 | 26 (v26.15.1, the newest LTS line) | nodejs.org/en/about/previous-releases |
| Go | 1.21 | 1.27 (go1.27.5) | go.dev/doc/devel/release |
| Rust | 1.71 (declared here) | stable | the dependencies' `rust-version` |

- **Rust's minimum is 1.71.** Every crate in the lock declares a
  `rust-version`; the highest is 1.71 (`serde`, `serde_json`, `syn`,
  `proc-macro2`, `quote` and the others), and the crate's own code
  passes clippy's `incompatible_msrv` lint at 1.71. `Cargo.toml` now
  declares `rust-version = "1.71"`. A `cargo update` that pulls a crate
  needing a newer Rust fails the 1.71 job; the session that ran the
  update then raises `rust-version` deliberately, or pins the crate.
- `tools/check_cross_language.sh --strict` stays on one current version
  of each language. The matrix is for the wrapper suites.
- These versions are re-checked against the release pages in each
  session that touches CI. "Current" is a value, not a floating tag.

### 5. What is deliberately not audited

- **The JavaScript wrapper.** It has no dependencies and no lockfile,
  so `npm audit` has nothing to read. A test fails if `package.json`
  ever declares `dependencies`, `devDependencies`, `peerDependencies`
  or `optionalDependencies`: the first dependency must come with its
  audit.
- **The Python wrapper at run time, and the Go module's
  dependencies.** Neither has any. The same kind of test guards
  `pyproject.toml`'s `[project] dependencies` and `go.mod`'s `require`.
- **GitHub Actions.** They are pinned to commit SHAs with a version
  comment (`tests/test_ci_supply_chain.py`), so what CI runs changes
  only with a commit. No advisory feed for actions is wired in, and no
  bot proposes bumps (decision 1).
- **The toolchains.** Python, Node, Go and Rust are taken from the
  setup actions at the versions in decision 4. `govulncheck` covers
  the Go standard library; nothing audits the others.
- **The data.** `iso10383.json` and its exports are SWIFT's published
  content, checked by the validators and the release gate, not by a
  dependency audit.

---

## Not decided here

- **The end-of-life minimums.** All three declared minimums are past
  their end of life: Python 3.9 (last release 3.9.25, 2025-10-31; it is
  no longer in python.org's support table), Node 18 (end of life
  2025-03-27) and Go 1.21 (unsupported since Go 1.23; last release
  go1.21.13, 2024-08-06). CI keeps testing them. **Open for the
  maintainer:** raise the minimums in v1.2.0 (a breaking change for
  consumers on those versions), or keep supporting them as long as
  they build. This ADR changes no declared minimum.
- **The `dtolnay/rust-toolchain` pin.** It is pinned to
  `686976e191b89faba57d3206551f0f330d8cb249`, the commit ISO 4217 uses.
  The action regenerates its `stable` branch with each Rust release, so
  that commit is on no branch or tag any more; GitHub still serves it,
  but an unreferenced commit can be purged. If it is, CI fails at the
  setup step and the pin must move. A pin to a commit on the action's
  `master` branch with `toolchain: stable` would not have that risk.

---

## Consequences

- A new advisory against a locked crate, the Go standard library of the
  current Go, or a Python development tool turns `validate.yml` red on
  the next push and opens an issue on the next morning's scheduled run.
- An advisory with no fixed release blocks every push until the
  dependency is replaced, or the advisory is ignored by ID with a
  reason in the session's record. No ignore list exists today.
- The release gate does not run the audits: the audit database moves
  daily, so an audit result cannot be reproduced at a tag. The audits
  are CI-only checks, like `check_release_claims.py`'s per-version
  lists (docs/RELEASE_PATTERN.md, invariant 6).
- ADR 0006's open question ("The workflow pins `ubuntu-latest`, so the
  default Python is 3.12") no longer describes the workflow; its
  decision (every install line lists its imports) is unchanged.
- `cargo update` becomes a reviewed change with an audit, not a side
  effect of the next CI run.

---

## Alternatives considered

- **Keep the lock gitignored and audit a freshly generated one.** The
  audit would then read a resolution CI did not test, and a red audit
  could turn green by itself overnight. Rejected.
- **Dependabot or Renovate.** Rejected in decision 1: unreviewed
  changes.
- **`npm audit` on an empty dependency set.** It needs a lockfile and
  would audit nothing. The no-dependency test is the honest check.
- **Audit in the release gate.** Not reproducible at a tag (see
  Consequences).
- **Test only the current versions.** Leaves the declared minimums
  unchecked, which is the M1 finding.

---

## Reopening triggers

- A wrapper gains a third-party dependency (the guard tests fail until
  it is audited).
- A declared minimum is raised (v1.2.0), or a minimum version can no
  longer be installed on `ubuntu-24.04`.
- An advisory needs to be ignored.
- The pinned `dtolnay/rust-toolchain` commit stops resolving.

---

## Amendment (2026-12-23) — the toolchain pin moved; audits use the newest Go patch

Two facts from the first CI run on 2026-12-22 (`validate` run 51195694850) change two points above.

- **Go patch release.** `setup-go` with `go-version: "1.27"` used the runner's cached go1.27.4.
  `govulncheck` then reported GO-2026-7038 (`encoding/json`, found in go1.27.4, fixed in go1.27.5),
  reached from `LoadRegistryFromBytes` through `json.Unmarshal`. go1.27.5 was already published.
  Every `setup-go` step now sets `check-latest: true`, so the audit reads the standard library of the
  newest patch release. The finding concerns the Go toolchain that builds the wrapper, not this
  repository's code: a consumer building the Go wrapper with go1.27.4 or older is affected.
- **The `dtolnay/rust-toolchain` pin.** The risk recorded under "Not decided here" is closed: the
  pin is now `d915a31d3cb64096b97269d1c7dd6373c82e7d31`, the head of the action's `master` branch on
  2026-12-23, and every step that uses it sets `toolchain:` (`stable`, or the matrix version). A test
  checks both.

## Amendment (2026-12-23) — the v1.2.0 plans move to v1.3.0

The release that follows v1.1.10 is versioned **1.2.0**, under the versioning policy in README §Versioning and CONTRIBUTING (new MICs and new tooling are a minor release). Raising the declared minimum versions, which this ADR assigns to v1.2.0 under "Not decided here" and "Reopening triggers", now targets **v1.3.0**. Nothing else in this ADR changes.

## Amendment (2026-12-25) — the declared minimums are raised for v1.3.0

The maintainer decided on 2026-12-25 to raise the declared minimums in v1.3.0, which ships on 2027-01-15. This amendment records the rule and the versions it gives. It is a breaking change for consumers on the dropped versions.

**The rule.** Each declared minimum is the oldest release of its language still supported upstream on the release date, 2027-01-15, read from the official source. Each later release that raises a minimum applies the same rule on its own release date.

| Language | Source (retrieved 2026-12-25) | What the source says | Minimum |
|---|---|---|---|
| Python | https://devguide.python.org/versions/ (page last updated 2026-05-27) | 3.10 reached end of life on 2026-10-01; 3.11 is in its security phase, end of life 2027-10 (scheduled) | **3.11** (was 3.9) |
| Node.js | https://github.com/nodejs/Release (stored copy of 2026-11-22) | 22.x is Maintenance LTS until 2027-04-30; 18.x and 20.x are no longer listed as supported | **22** (was 18) |
| Go | https://go.dev/doc/devel/release (stored copy of 2026-12-24) | "Each major Go release is supported until there are two newer major releases." go1.26.0 was released 2026-02-10 and go1.27.0 on 2026-08-19; no go1.28 is listed, so on 2027-01-15 go1.26 has one newer release and go1.25 has two | **1.26** (was 1.21) |
| Rust | — | Unchanged: `rust-version` stays 1.71, set by the crates in the lock (decision above), not by an upstream support window | 1.71 |

This drops Python 3.9 and 3.10, Node.js 18 and 20, and Go 1.21 to 1.25. The declared minimums change in `wrappers/python/pyproject.toml` (`requires-python`), `wrappers/javascript/package.json` (`engines.node`) and `wrappers/go/go.mod` (`go`), with the `minimum` tier of `check-wrappers`, so CI keeps testing what the manifests promise. Code that only the older versions needed stays until a later clean-up.

If go1.28 is released before 2027-01-15, go1.26 then has two newer releases, and the rule gives 1.27 on the release date: whoever releases checks this.

## References

- ISO 3166's return report of 2026-12-15, findings H1 and M1
- RUSTSEC-2026-0649 and RUSTSEC-2026-0650 (`serde_json`)
- Exchange Calendar `tools/cargo_audit_escalate.py` and
  `tests/test_cargo_audit_escalate.py` (`slimissa/exchange-calendar`,
  `main`), the model for `tools/audit_escalate.py`
- ISO 4217 `tests/test_ci_supply_chain.py` (`slimissa/iso4217`, `main`)
- ADR [0006](./0006-ci-toolchain-parity.md) — install lines in CI
- `.github/workflows/validate.yml`, `.github/workflows/scheduled-audits.yml`
- `wrappers/rust/Cargo.toml`, `wrappers/rust/Cargo.lock`
