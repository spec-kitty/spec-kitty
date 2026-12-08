# Implementation Plan: Rollback never overwrites a foreign commit

**Branch**: `kitty/mission-rollback-never-overwrites-foreign-commit-01M9AFY1` (lands on `issue-8030-rollback-foreign-commit`, PR to `main`) | **Date**: 2026-12-08 | **Spec**: [spec.md](spec.md)
**Input**: Mission specification from `kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/spec.md`

## Summary

A consolidation run records, at each ref-moving phase's exit, the live tip of every run-movable
branch that moved during the phase. It never checks that the tip is one the run wrote. A foreign
commit landing after the run's compare-and-swap advance and before the recorder is therefore
recorded as the run's own post tip, and the single rollback door (`rollback_to_snapshot`) restores
over it. The proof that would tell the two apart already exists: inside the door span every
advance persists an intent chain before its compare-and-swap (#5686).

The plan makes the recorder require that proof (fail closed), gates the claim that no in-span mover
lacks an intent, and applies the same proof to the two pre-claim step windows (operator
attestations and the coordination-strand heal). Those windows are today the only places where this
process moves a run-movable branch without reporting an intent.

## Engineering Alignment (from the dispatcher brief and the operator ruling)

- **The proof predicate** is the one `_effective_post` already applies to adopt a killed advance:
  the branch's persisted chain starts at the tip the record expected and contains the live tip
  (`chain[0] == expected`, `live in chain[1:]`). One function owns it; the recorder, the kill-window
  adoption and the step windows all call it.
- **Fail closed**: a moved branch that is not proven is not recorded. Its chain is cleared, as it
  is today, so nothing later adopts it. The rollback then reports it `NOT restored` and keeps the
  record, and `--abort --release-branch` is the existing route. No new operator surface is added.
- **(b) is already done in code (research R-1).** No intent-less in-span mover of a run-movable
  branch remains. #5931 routed `safe_commit` through the expected-parent mode inside a span, and
  bake commits through a scratch worktree plus `advance_branch_ref` or through that same
  `safe_commit`. What remains for (b) is the non-vacuous gate and correcting the stale residual
  text in ADR `2026-09-19-1` (Follow-up 2026-10-05) and in the `rollback.py` docstring.
- **Step windows** run inside a step-scoped, in-memory intent collector (the same
  `reporting_advance_intents` seam that `orchestrator_api/consolidation.py` already uses). A step's
  move counts as this process's own only when the step's collected chain proves it. Attestation
  commits then take `safe_commit`'s in-span route with no extra code. The coordination heal is no
  longer folded into own moves at all (squad S9): a successful heal already settles the branch,
  which keeps a foreign commit, and a partial heal now refuses `UNEXPLAINED_BRANCH_MOVE`.
  `coordination/coherence.py` is unchanged.
- **Squad dispositions** (research.md, S1–S13) are binding for tasks: the proof uses the record's
  expected tip at phase exit plus the FR-011 entry taint (S1); the gate observes every ref update via a
  `reference-transaction` hook (S2, S3, S10); the door fixtures carry self-checking preconditions (S4, S5).

## Technical Context

**Language/Version**: Python 3.11+
**Primary Dependencies**: git (plumbing: `commit-tree`, `update-ref` compare-and-swap), typer, the existing `specify_cli.consolidation` and `specify_cli.git` packages; no dependency is added, removed or upgraded.
**Storage**: the consolidation record `.kittify/runtime/merge/<mission_id>/state.json` (`advance_intents`, `post_mutation_refs`); no schema change.
**Testing**: pytest; real-git fixtures from `tests/terminus/` (`build_lanes_mission`, `build_coord_mission`, `rollback_harness`), the real CLI in a subprocess where a kill or an injection must be modelled, in-process driver otherwise.
**Target Platform**: Linux, macOS, Windows 10+ (the CLI).
**Project Type**: single
**Performance Goals**: the recorder change adds no git process (it reads the record); the step-window change adds at most a handful of git processes per attestation or heal, and none on a run without either step. The git-spawn ceiling scenario (`tests/integration/test_7689_consolidate_git_spawn_ceiling.py`, one approved WP, no attestation, no heal) must not move. Measured base: 834 on `02df9a69`; PR #8024 brings it to 497.
**Constraints**: C-001 to C-005 of the spec. `git/ref_advance.py` stays plumbing (C-003).
**Scale/Scope**: about 4 source modules (`consolidation/rollback.py`, `consolidation/executor.py`, `coordination/coherence.py`, possibly `consolidation/run_state.py`), 3 to 4 new test modules, ADR, `AGENTS.md`/`CLAUDE.md` text.

**Supply chain (DIRECTIVE_051)**: no dependency decision; not applicable.

## Charter Check

- **Single canonical authority**: one proof predicate in `rollback.py`; `rollback_to_snapshot` stays the only door (C-001). PASS.
- **Architectural alignment**: intents reach the record only through the installed sink; `ref_advance` imports no consolidation state (C-003). PASS.
- **ATDD-first / red-first**: the door and step-window fixtures are committed first and are red on the base (FR-001, SC-001, SC-002). PASS.
- **Architectural gate discipline (Standing Order #5)**: the in-span intent gate is non-vacuous, with a concrete floor of observed proven moves and a self-mutation case, and it starts with an empty allowlist. PASS.
- **Campsite (Standing Order #2)**: `rollback._phase_exit_tips` and `_effective_post` are refactored to share the predicate before the behavioural change. PASS.
- **No full heavy suites in mission work**: the targeted blast radius only; the integration consolidate and resume files are named explicitly. PASS.
- **Terminology**: Mission, `consolidate`, run-movable branch, rollback door; no "sync", no bare "routing" or "residue". PASS.

## Project Structure

### Documentation (this mission)

```
kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/
├── spec.md
├── plan.md            # this file
├── research.md
├── data-model.md
├── quickstart.md
└── tasks/             # /spec-kitty.tasks
```

### Source Code (repository root)

```
src/specify_cli/consolidation/rollback.py      # proof predicate, fail-closed recorder, own-move proof
src/specify_cli/consolidation/executor.py      # step-scoped intent collectors around attestations and heal
tests/consolidation/                            # door fixtures, recorder unit tests, in-span intent gate
tests/specify_cli/git/ or tests/coordination/   # heal revert route
docs/adr/3.x/2026-09-19-1-terminus-safety-invariant.md, AGENTS.md / CLAUDE.md
```

**Structure Decision**: single project; changes stay inside `consolidation`, `coordination` and their tests.

## Complexity Tracking

No charter violations.

## Implementation Concern Map

### IC-01 — Red-first fixtures

- **Purpose**: pin the defect at every rollback door and at both step windows before any behaviour changes.
- **Relevant requirements**: FR-001, FR-005 (its red cases), FR-006 (positive controls), SC-001, SC-002.
- **Affected surfaces**: new `tests/consolidation/test_rollback_foreign_commit_8030.py` (doors), new step-window module; a shared injection helper in `tests/terminus/` if #8029's fixture has not landed.
- **Sequencing/depends-on**: none.
- **Risks**: an injection that lands at the wrong moment proves nothing. The fixture asserts its own precondition: the foreign commit sits on the branch and was recorded as the post tip (red on the base). The squash-projection door and the exception door need an in-process trigger; the gate FAIL door reuses `failing_gate_run`'s planted canceled commit.

### IC-02 — One proof predicate and the in-span intent gate

- **Purpose**: one function decides whether an intent chain proves a tip, and a gate shows that every in-span move of a run-movable branch is proven today.
- **Relevant requirements**: FR-003, FR-004, SC-003.
- **Affected surfaces**: `consolidation/rollback.py` (`_effective_post`, `_phase_exit_tips` return the unproven moves), a new gate test running real consolidations (LANES, coordination, merge and squash).
- **Sequencing/depends-on**: IC-01.
- **Risks**: the gate is vacuous if no move is observed. Mitigation: a floor of observed proven moves per scenario, and a self-mutation case that suppresses one intent report and must fail.

### IC-03 — The phase recorder fails closed

- **Purpose**: record a moved branch only when the predicate proves the live tip.
- **Relevant requirements**: FR-002, FR-006.
- **Affected surfaces**: `consolidation/rollback.py::_phase_exit_tips` / `record_post_mutation_tips`; the `run_state._records_post_mutation_tips` docstring.
- **Sequencing/depends-on**: IC-02.
- **Risks**: a nested recorder clearing an outer phase's chain (research R-3: it moves no ref, so it clears nothing); a `RefResyncError` path (the chain contains the tip, so it is proven); `record_post_mutation_tips` without `entry_tips` (snapshot capture only, unchanged).

### IC-04 — The step windows fail closed

- **Purpose**: the attestation and heal steps count a move as this process's own only when the step's intent chain proves it.
- **Relevant requirements**: FR-005, FR-006, SC-002.
- **Affected surfaces**: `consolidation/executor.py` (collectors, `_own_moves_after_step`), `consolidation/rollback.py::own_moves_across` (takes the proof), no change to `coordination/coherence.py` (S9).
- **Sequencing/depends-on**: IC-02 (the predicate).
- **Risks**: attestation commits switch from porcelain to the expected-parent route. That route is stricter: it requires the destination to be checked out only in the committing worktree, and it refuses a hook that rewrites a path. Both commits were already unsigned. The heal's commit-object route must leave the coordination worktree clean, with no revert in progress, and must keep the revert message.

### IC-05 — Governance and docs

- **Purpose**: retire the closed residuals and state the stronger guarantee.
- **Relevant requirements**: FR-007; C-004.
- **Affected surfaces**: ADR `2026-09-19-1` (new amendment), `rollback.py` module docstring, `AGENTS.md`/`CLAUDE.md` "Refusals and failures roll back through one authority" paragraph; `troubleshoot-merge.md` only if #8029 has landed.
- **Sequencing/depends-on**: IC-03, IC-04.
- **Risks**: overstating the guarantee. The F7 same-Mission abort race and the non-span residuals stay listed.
