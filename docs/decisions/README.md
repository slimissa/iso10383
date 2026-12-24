# Architecture decision records

Seventeen ADRs, `0001` to `0013` and `0015` to `0018`, plus the register of locked decisions made
before v1.0.0. One more number, `0014`, is reserved: reports cite
it, and it is listed below so that no new ADR takes it, but it is not
written yet. Start here to find which one answers a question.

| ADR | Question it answers | Status | Amendments / Supersedes |
|-----|---------------------|--------|-------------------------|
| 0001 | [What is SWIFT's file, exactly?](./0001-source-format.md) | Accepted | none |
| 0002 | [How are operating MICs and segment MICs modelled?](./0002-operating-segment-model.md) | Accepted | none |
| 0003 | [How often does the registry refresh, and when is a snapshot too old?](./0003-monthly-refresh.md) | Accepted | Two amendments, both 2026-10-10: the `REMOVED > 0` guard did not fire; the guard's mechanism is a draft PR |
| 0004 | [Which market category codes are allowed?](./0004-market-category-codes.md) | Accepted | none |
| 0005 | [When is a release tag created, and what does the verification document record?](./0005-tag-discipline.md) | Accepted | none |
| 0006 | [How do the local gate and the CI gate agree on what "verified" means?](./0006-ci-toolchain-parity.md) | Accepted | none |
| 0007 | [How is a known gap against Exchange Calendar tolerated?](./0007-cross-registry-allowlist.md) | Accepted | Amendment 2026-10-10: the three allowlisted gaps closed, the allowlist is empty |
| 0008 | [Should there be a MIC→LEI companion file?](./0008-mic-lei-companion-declined.md) | Accepted (companion declined) | Supersedes D11's inclusion of "MIC→LEI" in the out-of-scope list |
| 0009 | [Should there be a MIC→BIC companion file?](./0009-mic-bic-companion-declined.md) | Accepted (companion declined) | Supersedes D11's inclusion of "MIC→BIC" in the out-of-scope list |
| 0010 | [What is the registry for, who consumes it, and what layers does it have?](./0010-platform-charter.md) | Accepted | Supersedes the undated draft `D18-platform-charter.md` (removed). Amendments: 2026-10-10; 2026-10-18 (two, on different claims) |
| 0011 | [What does the refresh do step by step, and is reprocessing a capability?](./0011-reprocessing.md) | Accepted | Amendments: 2026-10-10; 2026-10-18 |
| 0012 | [What may a future agent read, and what may it write?](./0012-agent-read-surface.md) | Accepted | none |
| 0013 | [What do the sibling drift checks compare against, and how is a sibling re-vendored?](./0013-sibling-drift-against-tags.md) | Accepted | none |
| 0014 | SWIFT terms (not written; cited in the v1.1.9 CTO report and the Technical Report) | Reserved (Proposed, not written) | none |
| 0015 | [Is the LEI in scope, and how is it checked?](./0015-lei-in-scope.md) | Accepted | Amendment 2026-12-24: status findings are information only; no copy of GLEIF's values |
| 0016 | [Which dependencies are audited, is the Rust lock committed, and which toolchain versions does CI test?](./0016-dependency-audits-and-lock.md) | Accepted | Amendments: 2026-12-23 (the toolchain pin and the Go patch release); 2026-12-23 (the v1.2.0 plans move to v1.3.0) |
| 0017 | [What do the dates mean, and what does "valid on date D" answer?](./0017-dates-and-point-in-time.md) | Accepted | Amendment 2026-12-23: `valid_on` targets v1.3.0 |
| 0018 | [How is MIC succession recorded?](./0018-mic-succession.md) | Accepted | none |

The Status column copies each ADR's own `**Status:**` header; a reserved
number has no file, and its row says so. No ADR is
superseded by another. "Amendments" lists the dated `## Amendment`
sections at the end of the ADR itself; read them with the body, because
an amendment corrects the text above it.

## The locked decisions D1 to D17

[`v1.0.0-decisions.md`](./v1.0.0-decisions.md) holds the seventeen
decisions locked before v1.0.0. Each carries a `**Status:**` line. The
ADRs above expand or amend several of them: D6 and D17 by ADR 0007, D9
and D10 by ADR 0003 (D10 also by ADR 0011), and D11 by ADRs 0008 and 0009.

## Keeping this index true

When an ADR is added, amended or superseded, update its row here in the
same commit. The table is not generated.
