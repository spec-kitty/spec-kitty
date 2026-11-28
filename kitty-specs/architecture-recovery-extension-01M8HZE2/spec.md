# Plan Specification: Architecture recovery assessment, extension

**Plan Branch**: `claude/spec-kitty-arch-reconnaissance-fdeicj`
**Created**: 2026-11-28
**Status**: Draft
**Input**: The human architect's instruction of 2026-11-28 after reading the first report, recorded as rulings R21 to R27 in `docs/reports/architecture-recovery-assessment/2026-11-28/00-mandate-and-rulings.md`.

## Problem Statement *(mandatory)*

The first edition of the assessment proposes a simpler architecture and a roadmap, but it did not examine the test suite as a possible obstruction, it treated the Charter and Events services too much as open questions, it did not consolidate the overlapping control surfaces inside the core CLI, and it did not establish whether operational Mission state can be derived fully from the event ledger. The architect needs these four points settled before committing to the roadmap.

## Goals & Non-Goals *(mandatory)*

### Goals

- A test suite obstruction map and a recovery strategy: which guarantees must be preserved, and a disposition for representative tests and families.
- A consolidation of the core CLI's control surfaces: one authoritative application-level operation per responsibility, with thin adapters.
- An assessment and a design for operational Mission state derived fully from the authoritative event ledger, with the Mission and work-package state machines preserved as concepts and no second authoritative store.
- Revisions to the target architecture, the dispositions, the obstruction map, the roadmap and the open decisions, including the order of test remediation and control-surface consolidation relative to the structural changes.

### Non-Goals

- No production remediation or implementation.
- No new comprehensive investigation; the first edition is extended and reused.
- No audit of every test; representative samples.
- No reopening of whether the Charter and Events services should exist.

## Stakeholders & Decision Owners *(mandatory)*

| Stakeholder | Interest / Concern | Decision Authority |
|-------------|---------------------|---------------------|
| Human architect (human in charge) | Architectural decisions and the later implementation mandate | Decides |
| Maintainers and agents working on 4.0 | What to preserve in tests, which operation owns each responsibility | Advised |
| Outside observer | Interprets the result | None |

## Constraints *(mandatory)*

- **Time-box**: one working session; proportionate methods.
- **Resourcing**: the coordinator and profile-loaded subagents; experiments only in disposable clones; 15 GB of memory, so no whole-suite runs.
- **Dependencies**: deliverables 01 to 09 of the first edition and the Wayfinder reconnaissance.
- **Other**: additive documentation on the research branch. The first edition stays as issued; the extension adds deliverables 10 to 14 and a second edition of the report.

## Success Criteria *(mandatory)*

1. The test hypothesis is answered with evidence in both directions: tests that cement implementation, and tests that protect failure scenarios a replacement must still handle.
2. For a representative selection of the mechanisms proposed for removal or replacement, the effect on the suite is established, with genuine regressions separated from obsolete or implementation-coupled expectations, corroborated in disposable environments.
3. Every state-changing operation of the core CLI is mapped to its interfaces, with differences in validation, authorisation and integrity named.
4. Every item of operational state is placed: in the ledger, redundant, or outside it; and the design states one authority and how the Mission ref relates to it.
5. The revised roadmap says whether test remediation and control-surface consolidation precede, accompany or follow the structural steps, and lists decisions that disappear, change or need validation.

## Open Questions *(carried into Research)*

- How much of the suite reaches code through a behavioural boundary, and how much through private structure?
- Which interfaces perform the same operation with different guarantees?
- Is the present event vocabulary sufficient to reconstruct operational state?
- Is the Mission ref the ledger's storage, a replica, or a second store?

## Out of Scope

- Hosted surfaces removed from core.
- The internal design of the Charter and Events services beyond their responsibility boundaries.
