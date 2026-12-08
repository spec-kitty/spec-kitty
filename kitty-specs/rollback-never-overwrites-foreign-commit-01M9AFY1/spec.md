# Mission Specification: Rollback never overwrites a foreign commit

**Mission Branch**: `kitty/mission-rollback-never-overwrites-foreign-commit-01M9AFY1`
**Created**: 2026-12-08
**Status**: Draft
**Input**: Issue #8030 (child of #8028), operator ruling recorded on #8028 (2026-12-08): parts (a) and (b) land before 4.0.0 as one Mission, and the adjacent `--attest-*` and coordination-heal step-window residual is included.

## Intent Summary (confirmed)

Intake mode. The issue body of #8030 and the operator ruling on #8028 are the confirmed brief; no
interview was run, and the dispatcher's brief is the confirmation.

- **Primary actor**: an operator running `spec-kitty consolidate` (or `--resume` / `--abort`), while
  another writer (a teammate, a hook, an IDE, a second tool) commits to a branch the run can move.
- **Trigger**: the run rolls back (a gate FAIL or REFUSE, a squash-projection refusal, an exception
  or interrupt, or an explicit `--abort`), or a re-run / `--resume` opens a new attempt.
- **Desired outcome**: the rollback never moves a branch off a commit this run did not provably
  write. A branch it cannot prove is reported `NOT restored`, the record is kept, and the operator is
  offered the existing non-destructive routes (inspect, move by hand, or `--abort --release-branch`).
- **Rule that must always hold**: a tip counts as this run's own only when the run's persisted
  advance-intent evidence proves the run wrote exactly that tip from the tip the record expected.
  Timing (it moved during our phase or our step) is never proof.
- **Canonical terms**: *run-movable branch* (target, Mission branch, coordination branch),
  *phase recorder*, *advance intent* / *intent chain*, *rollback door*, *step window*
  (the pre-claim operator attestations and the coordination-strand heal), *unexplained branch move*.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A foreign commit inside a phase survives every rollback door (Priority: P1)

A teammate's commit lands on the target (or Mission or coordination branch) after this run advanced
that branch and before the phase ended. The run then rolls back. Today the rollback treats the
teammate's tip as the run's own and restores over it. After this Mission the rollback keeps it.

**Why this priority**: it is the defect #8028 reports; the recovery guide promises the opposite.

**Independent Test**: a fixture injects a foreign commit between the run's compare-and-swap advance
and the phase recorder, then drives each rollback door; each door must leave the foreign commit on
the branch.

**Acceptance Scenarios**:

1. **Given** a foreign commit landed on a run-movable branch after this run's advance and before the
   phase recorder, **When** the operator runs `consolidate --abort`, **Then** the branch still holds
   the foreign commit, it is reported `NOT restored`, the record is kept and `--release-branch` is offered.
2. **Given** the same injection, **When** the reconciliation gate FAILs or REFUSEs, **Then** the
   single rollback door leaves the foreign commit and reports `NOT restored`.
3. **Given** the same injection, **When** the squash-projection proof refuses, **Then** the same holds.
4. **Given** the same injection, **When** a later phase raises an exception or the run is interrupted,
   **Then** the same holds.
5. **Given** no foreign commit, **When** any of those doors fires, **Then** every branch this run moved
   is restored exactly as today (positive control on the same fixture).

### User Story 2 - Every branch move inside the span is provable (Priority: P1)

Every branch move the run makes between the first mutation and the gate reports its intent before it
writes, so the stricter recorder never mistakes the run's own legitimate move for a foreign one.

**Why this priority**: without it the fail-closed recorder of Story 1 would turn ordinary runs into
`NOT restored` reports and `UNEXPLAINED_BRANCH_MOVE` refusals.

**Independent Test**: consolidations across the supported topologies and strategies run with an
observer at every phase exit; no branch moved by the run lacks intent evidence, and a deliberately
intent-less mover is caught.

**Acceptance Scenarios**:

1. **Given** an ordinary consolidation (any topology, squash or merge), **When** each recorded phase
   exits, **Then** every run-movable branch that moved is proven by its intent chain.
2. **Given** a test that bypasses the intent report for one in-span move, **When** the gate runs,
   **Then** it fails naming that branch (self-mutation check).

### User Story 3 - The pre-claim step windows fail closed the same way (Priority: P2)

The operator attestations (`--attest-*`) and the coordination-strand heal move a branch before the
claim. A foreign commit landing on that branch inside the step and still the tip at the claim is
today taken as this process's own move. After this Mission it is judged like any other unexplained move.

**Why this priority**: same defect class, narrower window; included by the operator ruling.

**Independent Test**: inject a foreign commit on the step's branch inside the attestation step and
inside the heal step; the claim refuses with `UNEXPLAINED_BRANCH_MOVE` (or the move is otherwise not
adopted), and the foreign commit is never restored over.

**Acceptance Scenarios**:

1. **Given** `--attest-*` is requested and a foreign commit lands on the status-surface branch during
   the attestation step, **When** the claim opens the attempt, **Then** the foreign tip is not counted
   as this process's own move.
2. **Given** a coordination heal and a foreign commit on the healed coordination ref during the heal,
   **When** the claim opens the attempt, **Then** the same holds.
3. **Given** no foreign commit, **When** the attestation or heal runs, **Then** behaviour is unchanged
   (positive control).

### User Story 4 - The documented guarantee matches the code (Priority: P3)

ADR `2026-09-19-1`, the `rollback.py` module docstring and `AGENTS.md` state the stronger guarantee
and no longer list the closed residuals.

**Independent Test**: the residual sentences are gone, the amendment names this Mission and the
remaining residuals are listed truthfully.

### Edge Cases

- A phase advances a branch several times (chain `[base, n1, n2]`) and stops at an intermediate tip
  after a failed compare-and-swap: that tip is still proven.
- A nested recorder inside an outer phase moves the same branch: the outer phase's own earlier
  advance must stay provable after the inner recorder exits.
- A foreign commit lands BETWEEN phases and the next phase builds on it: already not recorded (FR-011
  of the earlier follow-up); unchanged.
- A kill between the compare-and-swap write and the recorder: the persisted chain still adopts the
  run's own tip (unchanged behaviour, must not regress).
- A `RefResyncError` (our compare-and-swap won, only the checkout resync failed): still recorded.
- A branch deleted mid-run: unchanged (`NOT restored` with a recreate hint).

## Requirements *(mandatory)*

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | Red-first foreign-commit fixture for every rollback door | As a maintainer, I want a fixture that lands a foreign commit between this run's compare-and-swap advance and the phase recorder and then drives `--abort`, a gate FAIL/REFUSE, a squash-projection refusal and the exception/interrupt door, so that each door is proven to keep the foreign commit; it is red on the planning base for every door. | High | Open | [build] | no — each door case asserts the foreign commit is still the branch tip and pairs with a no-injection positive control on the same fixture |
| FR-002 | The phase recorder records only a proven tip | As an operator, I want the phase recorder to record a moved run-movable branch's tip only when the persisted intent chain proves this run wrote it (the chain starts at the tip the record expected and contains the live tip), so that a foreign tip is reported `NOT restored` instead of restored over. | High | Open | [build] | no — FR-001's cases are red without it |
| FR-003 | No intent-less in-span branch moves | As a maintainer, I want every branch move made between the first mutation and the reconciliation gate to report its advance intent before it writes, so that FR-002 never rejects one of the run's own moves. | High | Open | [build] | no — the FR-004 gate observes every in-span move and fails on an unproven one |
| FR-004 | Non-vacuous gate on in-span intents | As a maintainer, I want a gate that runs real consolidations, observes every phase exit and fails when a branch the run moved has no proving intent, with a concrete floor of observed moves and a self-mutation case, so that an intent-less mover cannot be added silently. | High | Open | [build] | no — the self-mutation case must fail and the floor must be met |
| FR-005 | Step windows require intent proof | As an operator, I want the operator-attestation and coordination-heal step windows to count a branch move as this process's own only when an intent chain from that step proves it, so that a concurrent foreign commit inside the step is never folded into the run's own move. | Medium | Open | [build] | no — the step-window injection cases are red without it and pair with no-injection positive controls |
| FR-006 | Existing rollback behaviour preserved | As an operator, I want every move the run provably made to keep being restored, adopted after a kill, and recorded after a resync-only failure, so that the stricter proof costs no legitimate recovery. | High | Open | [ratchet] | yes — paired with FR-001/FR-005 positive controls and the existing rollback suites on the same fixtures |
| FR-007 | Governance records retire the residuals | As a reader, I want ADR `2026-09-19-1` amended, and the `rollback.py` docstring and `AGENTS.md` updated, so that the same-phase and step-window residuals are recorded as closed and any remaining residual is named truthfully. | Medium | Open | [build] | no — reviewed against the diff; the closed residual sentences must be gone |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | Git-spawn ceiling | The git-spawn ceiling gate stays at or under its ceiling of 500 spawns without raising the ceiling; the spawn delta this Mission adds is measured and reported. | Performance | High | Open |
| NFR-002 | Blast radius green | `tests/specify_cli/git`, `tests/consolidation` and the integration consolidate and resume suites pass, run explicitly and recorded with counts. | Reliability | High | Open |
| NFR-003 | Static quality | Every changed file passes `ruff check`, `ruff format --check` and `mypy` with zero new issues and no new suppression; no touched function exceeds complexity 15. | Maintainability | High | Open |
| NFR-004 | New-code coverage | New and changed lines reach at least 90% coverage by the Mission's own tests. | Maintainability | Medium | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | One rollback authority | `rollback_to_snapshot` stays the single rollback door; no second restore path is added. | Technical | High | Open |
| C-002 | No ceiling raise | The git-spawn ceiling (500) is not raised; a breach is reported to the dispatcher instead. | Technical | High | Open |
| C-003 | Plumbing stays plumbing | `git/ref_advance.py` never imports consolidation state; intents reach the record only through the installed sink. | Technical | High | Open |
| C-004 | Recovery guide coordination | The recovery guide (`troubleshoot-merge.md`) is tightened to the stronger guarantee only after the docs sibling (#8029) lands; otherwise it is left to #8029 and noted. | Business | Medium | Open |
| C-005 | No release | No version bump, release tag or release candidate is cut by this Mission. | Business | High | Open |

### Key Entities

- **Advance intent chain**: per run-movable branch, the persisted sequence `[base, new1, new2, …]`
  the run reported before each compare-and-swap write.
- **Phase recorder**: the step at each ref-moving phase's exit that records the run's post tips.
- **Own move**: a branch this process moved itself in a pre-claim step window, with its tips before and after the step.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For each of the four rollback doors, the foreign-commit fixture fails on the planning base and passes on the Mission's final commit (4 of 4 doors). — [build] · no-op passable: no
- **SC-002**: For both step windows (attestations, coordination heal), the injection fixture fails on the planning base and passes on the final commit (2 of 2). — [build] · no-op passable: no
- **SC-003**: Zero in-span branch moves without intent evidence across the gate's consolidation runs, with the gate's floor of observed moves met and its self-mutation case failing as intended. — [build] · no-op passable: no
- **SC-004**: The blast-radius suites named in NFR-002 pass with zero new failures, and the git-spawn count stays at or under 500. — [ratchet] · no-op passable: yes

## Assumptions

- A foreign writer can only reach a run-movable branch through git itself; no tool-mediated undo of
  an unprovable landing is in scope (follow-up #5784 stays open).
- Lane branches keep their existing rules (#7767); they are not run-movable branches.
- The `orchestrator-api` consolidate path, which records its own advances in memory, keeps its
  current behaviour unless the plan finds it shares the recorder.

## Out of Scope

- The recovery-guide wording of #8029 (docs sibling), beyond C-004.
- Same-Mission `--abort` racing a live run (F7, the owner-token scheme).
- The other residuals of ADR `2026-09-19-1` that are not same-phase or step-window ones.
