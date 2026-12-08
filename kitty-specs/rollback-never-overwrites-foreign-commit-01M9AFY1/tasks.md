# Tasks: Rollback never overwrites a foreign commit

Mission: `rollback-never-overwrites-foreign-commit-01M9AFY1` (issue #8030, parent #8028).
Planning base and merge target: `issue-8030-rollback-foreign-commit`.
Design: [plan.md](plan.md), [research.md](research.md) (squad dispositions S1-S13 are binding), [data-model.md](data-model.md), [quickstart.md](quickstart.md).

All work packages are serial: WP01 -> WP02 -> WP03 -> WP04 -> WP05.

## Subtask Index

| ID | Description | WP | Parallel |
|----|-------------|----|----------|
| T001 | Foreign-commit injection helper (after the branch's last advance in a phase, self-checking precondition) | WP01 | |
| T002 | Door fixtures: `--abort` after a kill, gate FAIL, gate REFUSE | WP01 | |
| T003 | Door fixtures: squash-projection refusal, exception, interrupt | WP01 | |
| T004 | Same-fixture positive controls for every door | WP01 | |
| T005 | Step-window fixtures: attestation on a re-run with a record, attestation under an undoable retarget move, partial heal | WP01 | |
| T006 | Record red-on-base evidence (strict `xfail` NOT used: the tests are committed red) | WP01 | |
| T007 | `reference-transaction` hook recorder + intent-sink observer harness | WP02 | |
| T008 | Gate matrix: LANES squash/merge, coordination squash/merge, `--resume` after an interrupt | WP02 | |
| T009 | Literal per-kind floors (target, Mission branch, coordination branch) | WP02 | |
| T010 | Self-mutation cases: porcelain `safe_commit` in span, raw commit between phases | WP02 | |
| T011 | Attestation-window coverage on a re-run (coordination, LANES) | WP02 | |
| T012 | `intent_chain_proves` predicate; `_effective_post` uses it; sink normalises `refs/heads/` | WP03 | |
| T013 | `_phase_exit_tips` requires `expected` and the proof at the exit-time expected tip | WP03 | |
| T014 | Re-pin `test_executor_rollback_wiring.py` with real intents (lines 124-746) | WP03 | |
| T015 | Unit tests: nested recorder, RefResyncError, chain restart, partial advance, kill adoption | WP03 | |
| T016 | Pin: no production caller of `record_post_mutation_tips` without `entry_tips` | WP03 | |
| T017 | `rollback.py` module docstring and `run_state` recorder docstring | WP03 | |
| T018 | Step-scoped intent collector around the operator attestations | WP04 | |
| T019 | Own moves from the attestation step only when the collected chain proves them | WP04 | |
| T020 | The coordination heal is no longer folded into own moves | WP04 | |
| T021 | Positive controls per topology; clean refusal text before the claim | WP04 | |
| T022 | ADR `2026-09-19-1` amendment (retire same-phase and step-window residuals; correct the #5931 residual) | WP05 | |
| T023 | `AGENTS.md` paragraph update | WP05 | |
| T024 | Recovery guide wording only if #8029 has landed; otherwise a note for #8029 | WP05 | |

## WP01 - Red-first foreign-commit fixtures

**Goal**: pin the defect at every rollback door and at the step windows before any behaviour change. **Priority**: P1. **Requirements**: FR-001, FR-005, FR-006, SC-001, SC-002.
**Independent test**: the new modules fail on the planning base for every door and step-window case, and every positive control passes.
**Prompt**: [tasks/WP01-red-first-foreign-commit-fixtures.md](tasks/WP01-red-first-foreign-commit-fixtures.md)

T001 Foreign-commit injection helper (WP01)
T002 Door fixtures: abort after kill, gate FAIL, gate REFUSE (WP01)
T003 Door fixtures: squash-projection refusal, exception, interrupt (WP01)
T004 Same-fixture positive controls (WP01)
T005 Step-window fixtures (WP01)
T006 Red-on-base evidence (WP01)

Dependencies: none. Risks: an injection placed after an intermediate advance makes the next compare-and-swap refuse and the test green on the base for the wrong reason (squad S4).

## WP02 - In-span intent gate

**Goal**: a non-vacuous gate shows that every branch move a run makes inside the rollback span reports a matching advance intent. **Priority**: P1. **Requirements**: FR-003, FR-004, SC-003.
**Independent test**: green on the base (ratchet), with floors met; each self-mutation case fails.
**Prompt**: [tasks/WP02-in-span-intent-gate.md](tasks/WP02-in-span-intent-gate.md)

T007 reference-transaction recorder + sink observer (WP02)
T008 Gate matrix (WP02)
T009 Per-kind floors (WP02)
T010 Self-mutation cases (WP02)
T011 Attestation-window coverage (WP02)

Dependencies: WP01.

## WP03 - The phase recorder fails closed

**Goal**: one proof predicate; the recorder records a moved branch only when the intent chain proves it. **Priority**: P1. **Requirements**: FR-002, FR-006.
**Independent test**: the WP01 door fixtures turn green; the re-pinned wiring tests and the existing rollback suites stay green.
**Prompt**: [tasks/WP03-recorder-fails-closed.md](tasks/WP03-recorder-fails-closed.md)

T012 intent_chain_proves predicate (WP03)
T013 _phase_exit_tips requires expected + proof (WP03)
T014 Re-pin wiring tests with real intents (WP03)
T015 Unit tests for edge cases (WP03)
T016 Pin the no-entry-tips path as test-only (WP03)
T017 Docstrings (WP03)

Dependencies: WP02.

## WP04 - The step windows fail closed

**Goal**: the attestation step's move counts as this process's own only when proven; the heal is never folded in. **Priority**: P2. **Requirements**: FR-005, FR-006, SC-002.
**Independent test**: the WP01 step-window fixtures turn green; the attestation and heal suites stay green.
**Prompt**: [tasks/WP04-step-windows-fail-closed.md](tasks/WP04-step-windows-fail-closed.md)

T018 Attestation intent collector (WP04)
T019 Proven own moves only (WP04)
T020 Heal not folded (WP04)
T021 Positive controls + refusal text (WP04)

Dependencies: WP03.

## WP05 - Governance records

**Goal**: the ADR, `AGENTS.md` (and so `CLAUDE.md`, a symlink) state the stronger guarantee and the remaining residuals truthfully. **Priority**: P3. **Requirements**: FR-007; C-004.
**Prompt**: [tasks/WP05-governance-records.md](tasks/WP05-governance-records.md)

T022 ADR amendment (WP05)
T023 AGENTS.md (WP05)
T024 Recovery guide or #8029 note (WP05)

Dependencies: WP04.

## MVP

WP01 + WP02 + WP03 close the reported defect (#8028 parts a+b). WP04 closes the adjacent step-window residual; WP05 records it.
