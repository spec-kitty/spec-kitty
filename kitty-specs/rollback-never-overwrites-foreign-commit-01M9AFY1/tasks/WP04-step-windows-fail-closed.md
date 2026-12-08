---
work_package_id: WP04
title: The step windows fail closed
dependencies:
- WP03
requirement_refs:
- FR-005
- FR-006
- SC-002
- NFR-001
- C-002
- SC-004
planning_base_branch: issue-8030-rollback-foreign-commit
merge_target_branch: issue-8030-rollback-foreign-commit
branch_strategy: Planning artifacts for this mission were generated on issue-8030-rollback-foreign-commit. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-8030-rollback-foreign-commit unless the human explicitly redirects the landing branch.
base_branch: kitty/mission-rollback-never-overwrites-foreign-commit-01M9AFY1
base_commit: d4de984ef2ef15113392645aa3006a16d859e582
created_at: '2026-12-08T12:30:40.122129+00:00'
subtasks:
- T018
- T019
- T020
- T021
phase: Phase 4 - Step windows
history:
- at: '2026-12-08T10:30:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/consolidation/
create_intent:
- tests/consolidation/test_step_window_intent_proof_8030.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/consolidation/executor.py
- tests/consolidation/test_step_window_intent_proof_8030.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP04 – The step windows fail closed

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `python-pedro`
- **Role**: `implementer`
- **Agent/tool**: `claude`

---

## ⚠️ IMPORTANT: Review Feedback

Check `spec-kitty agent tasks status --mission rollback-never-overwrites-foreign-commit-01M9AFY1` for a `review_ref`; address every item and record it with `spec-kitty agent tasks add-history WP04 --note "..."`.

---

## Objectives & Success Criteria

The two pre-claim steps that move a run-movable branch (the operator attestations and the coordination-strand heal) can no longer fold a concurrent foreign commit into "this process's own move".

- **Attestations**: run inside a step-scoped, in-memory `reporting_advance_intents` collector. A branch's move across the step becomes an `OwnMove` only when the collected chain proves it (`rollback.intent_chain_proves(chain, before, after)`, from WP03). Otherwise it is not an own move, and `begin_attempt` classifies it as usual (unsettled + unexplained → `UNEXPLAINED_BRANCH_MOVE`).
- **Heal** (squad S9, adjudicated): the heal's move is **never** folded into own moves. A successful heal already settles the coordination branch (`_settle_healed_coordination_branch`; ADR A2 re-anchors at the live tip, which keeps any foreign commit). A partial heal leaves the branch unsettled, so the claim refuses `UNEXPLAINED_BRANCH_MOVE` and offers `--release-branch`. `coordination/coherence.py` is NOT changed (doctor `--fix` keeps its porcelain revert).

Done when the WP01 step-window fixtures pass, their positive controls pass, the WP02 attestation-window helper reports every attestation-window move as intent-reported (add that assertion to a test in this WP's new file), and the attestation/heal suites stay green.

## Context & Constraints

- Spec FR-005, FR-006, SC-002; research R-4; **squad S9, S10** binding.
- `src/specify_cli/consolidation/executor.py`: `_own_moves_after_step` (~225), the attestation step (~600-623: `_attestation_surface`, `_record_operator_attestations`, `own_pre_claim_moves = _own_moves_after_step(...)`), `persist_attestation_undo` (~670), the heal (~705-715: `_tips_before_heal`, `_heal_pending_coord_reconcile`, `_own_moves_after_step(... writes=(heal_ref,))`, `_settle_healed_coordination_branch`).
- Collector precedent: `src/specify_cli/orchestrator_api/consolidation.py` (~948) installs `reporting_advance_intents(lambda b, o, n: own_advances.append((b, o, n)))`.
- With a sink installed, `safe_commit` takes its expected-parent route (`git/commit_helpers.py::_in_span_parent`, `_commit_against_parent`): `commit-tree` + `advance_branch_ref_for_commit`, which requires the destination to be checked out exactly in the committing worktree and refuses a pre-commit hook that rewrites a requested path. Both routes are unsigned (`-c commit.gpgsign=false` on the porcelain path). Squad (debbie) found no legitimate attestation topology that breaks; T021 proves it per topology.
- An `index_deletions` safe_commit inside a span raises `ValueError`; attestations do not use it (verify).

## Branch Strategy

- **Strategy**: Planning artifacts were generated on issue-8030-rollback-foreign-commit; completed changes must merge back into issue-8030-rollback-foreign-commit.
- **Planning base branch**: issue-8030-rollback-foreign-commit
- **Merge target branch**: issue-8030-rollback-foreign-commit
- Run `spec-kitty agent action implement WP04 --agent claude --mission rollback-never-overwrites-foreign-commit-01M9AFY1`.

## Subtasks & Detailed Guidance

### Subtask T018 – Attestation intent collector

Wrap ONLY the `_record_operator_attestations(...)` call in `with reporting_advance_intents(collector.append):` where `collector` is a local list of `(branch, old, new)`. Normalise `refs/heads/` like WP03's `note_advance_intent`. Build per-branch chains the same way `note_advance_intent` does (extend when `old == chain[-1]`, else start `[old, new]`); factor a tiny pure helper (e.g. `_chains_from_reports(reports) -> dict[str, list[str]]`) and unit-test it.

### Subtask T019 – Proven own moves only

Change `_own_moves_after_step` (or its attestation call site) to take the step's chains and drop every branch whose `(before[b], after[b])` move is not proven by `rollback.intent_chain_proves(chains.get(b), before[b], after[b])`. Keep `writes=` filtering and the `undo` flag unchanged. `persist_attestation_undo` then only ever persists a proven move. Pre-fix persisted `attestation_undo` records stay trusted (named residual for WP05).

### Subtask T020 – Heal is not folded

Remove the heal's `_own_moves_after_step(...)` fold (and `_tips_before_heal` if it becomes unused). Keep `_settle_healed_coordination_branch` exactly (it settles on a cleared marker; its `own_pre_claim_moves.pop` becomes a harmless no-op — remove it if dead, keep behaviour). Update the docstrings that say the heal's own move is measured (`run_state.py` field comment is owned by WP03 — leave a one-line out-of-map edit there only if it would otherwise be false, with a rationale in the commit message).

### Subtask T021 – Positive controls and refusal text

`tests/consolidation/test_step_window_intent_proof_8030.py`:
- Attestation on a re-run, per topology: coordination; LANES (status surface = target in the repository root checkout); a retarget onto a coordination-less status surface if `tests/terminus/retarget_support.py` makes it cheap. Each: the attestation is recorded, the run proceeds, and the step's move IS an own move (proven).
- The WP02 `attestation_window_moves(...)` helper reports every attestation-window update as intent-reported (the tightened S10 assertion).
- A refusal before the claim prints the `UNEXPLAINED_BRANCH_MOVE` text (no traceback).
- `_chains_from_reports` unit tests.
Run the existing attestation/heal suites (Test Strategy).

## Test Strategy

- WP01 step-window file + this WP's file.
- `.venv/bin/python -m pytest tests/terminus/test_unstamped_approval_attestation.py tests/terminus/test_mixed_lane_fail_recovery_and_attestation.py tests/terminus/test_forced_approval_restamp.py tests/terminus/test_strand_heal_reverts_only_recorded_shas.py tests/terminus/test_status_reopen_keeps_coord_strand.py tests/terminus/test_consolidate_retarget*.py tests/coordination -q -n auto --dist loadfile`
- `.venv/bin/python -m pytest tests/consolidation -q -n auto --dist loadfile`
- `.venv/bin/python -m pytest tests/integration/test_7689_consolidate_git_spawn_ceiling.py -q` — record the count and the delta against the base (834 on `02df9a69`); report, never raise the ceiling (C-002).
- ruff/format/mypy clean; complexity <= 15.

## Risks & Mitigations

- The in-span route refuses an attestation in some topology: T021 per-topology controls; if one refuses legitimately, stop and report (do not fall back to porcelain silently).
- Partial-heal resume now refuses: intended (S9); WP05 records it.

## Review Guidance

- Half-fix proof (S12): reverting WP04 alone turns only the WP01 step-window cases red.
- The heal path in `coordination/coherence.py` is untouched.

## Activity Log

- 2026-12-08T10:30:00Z – system – Prompt created.
