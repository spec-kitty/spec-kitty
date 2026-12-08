---
work_package_id: WP03
title: The phase recorder fails closed
dependencies:
- WP02
requirement_refs:
- FR-002
- FR-006
- NFR-002
- NFR-003
- C-001
- C-003
planning_base_branch: issue-8030-rollback-foreign-commit
merge_target_branch: issue-8030-rollback-foreign-commit
branch_strategy: Planning artifacts for this mission were generated on issue-8030-rollback-foreign-commit. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-8030-rollback-foreign-commit unless the human explicitly redirects the landing branch.
base_branch: kitty/mission-rollback-never-overwrites-foreign-commit-01M9AFY1
base_commit: e432b3877e52748f8e46c6dcc1afcdc2db470015
created_at: '2026-12-08T11:04:22.177299+00:00'
subtasks:
- T012
- T013
- T014
- T015
- T016
- T017
phase: Phase 3 - Recorder
history:
- at: '2026-12-08T10:30:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/consolidation/
create_intent:
- tests/consolidation/test_rollback_intent_proof_8030.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/consolidation/rollback.py
- src/specify_cli/consolidation/run_state.py
- tests/consolidation/test_executor_rollback_wiring.py
- tests/consolidation/test_rollback_intent_proof_8030.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP03 – The phase recorder fails closed

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `python-pedro`
- **Role**: `implementer`
- **Agent/tool**: `claude`

---

## ⚠️ IMPORTANT: Review Feedback

Check `spec-kitty agent tasks status --mission rollback-never-overwrites-foreign-commit-01M9AFY1` for a `review_ref`; address every item and record it with `spec-kitty agent tasks add-history WP03 --note "..."`.

---

## Objectives & Success Criteria

The phase recorder records a moved run-movable branch's tip only when this run's persisted intent chain proves it. Every other moved branch is not recorded, so every rollback door reports it `NOT restored`, keeps the record, and offers `--release-branch` (existing behaviour for unrecorded moves).

Done when:
- The WP01 door fixtures (`tests/consolidation/test_rollback_foreign_commit_8030.py`) all pass; their positive controls still pass.
- The WP02 gate still passes.
- `tests/consolidation`, `tests/specify_cli/git`, `tests/terminus` and the named integration files are green (see Test Strategy).
- There is exactly ONE proof predicate in `rollback.py`, used by the recorder, `_effective_post` (kill-window adoption) and exported for WP04.

## Context & Constraints

- Spec FR-002, FR-006; research R-2, R-3; **squad dispositions S1, S6, S7, S8, S13 are binding.**
- `src/specify_cli/consolidation/rollback.py`: `_effective_post` (~line 582), `phase_records_branch` (~877), `_phase_exit_tips` (~887), `record_post_mutation_tips` (~907), `note_advance_intent` (~822), module docstring (top, "Residuals").
- `src/specify_cli/consolidation/run_state.py::_records_post_mutation_tips` (~375): captures `entry_tips` and `expected` at phase entry, calls `record_post_mutation_tips(..., entry_tips=, expected_tips=)` at exit (also on the raising path unless a CAS refusal).
- C-001: `rollback_to_snapshot` stays the only door. C-003: `ref_advance` never imports consolidation state.

## Branch Strategy

- **Strategy**: Planning artifacts were generated on issue-8030-rollback-foreign-commit; completed changes must merge back into issue-8030-rollback-foreign-commit.
- **Planning base branch**: issue-8030-rollback-foreign-commit
- **Merge target branch**: issue-8030-rollback-foreign-commit
- Run `spec-kitty agent action implement WP03 --agent claude --mission rollback-never-overwrites-foreign-commit-01M9AFY1`.

## Subtasks & Detailed Guidance

### Subtask T012 – One proof predicate (campsite first, behaviour-preserving)

1. Add a public pure function in `rollback.py`:
   ```python
   def intent_chain_proves(chain: Sequence[str] | None, base: str | None, live: str | None) -> bool:
       """True when ``chain`` (``[base, new1, new2, ...]``) starts at ``base`` and contains ``live`` as one of this run's writes."""
       return bool(chain) and base is not None and live is not None and chain[0] == base and live in chain[1:]
   ```
   Add it to `__all__` (WP04 uses it from `executor.py`).
2. Rewrite `_effective_post` to call it (`intent_chain_proves(state.advance_intents.get(branch), _expected_tip(state, branch), live)`). Behaviour-preserving: commit this refactor separately ("refactor(8030): one intent-chain proof predicate").
3. S8: in `note_advance_intent`, normalise `branch` (strip a leading `refs/heads/`) before the run-movable check, so a long spelling is never silently dropped. Unit-test it.

### Subtask T013 – `_phase_exit_tips` requires the proof

1. Make `expected` a required argument of `_phase_exit_tips` (S7: no unchecked recording path). `record_post_mutation_tips`: when `entry_tips` is given, `expected_tips` is required (raise `ValueError` otherwise).
2. A moved branch is recorded iff ALL hold:
   - `phase_records_branch(entry, expected[branch], live)` (FR-011 taint, kept per S13);
   - `intent_chain_proves(state.advance_intents.get(branch), _expected_tip(state, branch), live)` — **the record's expected tip at phase EXIT** (S1). It differs from the entry-time expected tip only when a nested recorder recorded a tip it itself proved, so it is always this run's own; this keeps an outer phase's advance after a nested recorded move provable.
3. Every moved branch's chain is still cleared at exit (recorded or not), unchanged.
4. Return/collect the unproven moved branches (a third element or a small dataclass) so WP02's harness and diagnostics can read them; log them at DEBUG with branch, live and expected (no secrets).
5. Keep the `entry_tips is None` path of `record_post_mutation_tips` (whole-record write) only if it is still needed by tests; see T016.

### Subtask T014 – Re-pin `test_executor_rollback_wiring.py` with real intents (S6)

These tests move refs without intents and will break: lines ~124 (normal return), ~139 (early return), ~152 (phase raises), ~195 (`RefResyncError`), ~214 (foreign lane commit), ~238 (between phases), ~685 (between phases, under the next commit), ~712 (`"e"*40` fake intent), ~746 (nested recorders). Make their helpers (`_advance_run_target_only`, `_commit_on`, …) report the real new SHA through `rollback.note_advance_intent(repo, state, branch, old, new)` before moving the ref, exactly as production does. Do NOT delete assertions (tactic `delete-the-assertion-not-the-test`); in particular `test_nested_recorders_never_taint_the_outer_phase` (~746) must keep its assertion and pass because of S1. Explain each re-pin in a one-line comment.

### Subtask T015 – Unit tests (`tests/consolidation/test_rollback_intent_proof_8030.py`)

Pure/unit-level with a small real git repo or synthetic `ConsolidationState`:
- truth table of `intent_chain_proves` (empty chain, base mismatch, live == base, live in chain, live not in chain);
- recorder: proven move recorded; unproven move (foreign tip) not recorded and its chain cleared; tainted entry not recorded even if proven;
- `RefResyncError` path: chain contains the tip → recorded;
- chain restart: an advance whose `old` is a foreign tip starts `[F, x]` → not proven → not recorded;
- partial advance then raise → proven intermediate tip recorded;
- nested recorder that records a proven move, then the outer advances again → outer records;
- `note_advance_intent` normalises `refs/heads/<b>`;
- `_effective_post` adoption after a kill is unchanged (chain `[expected, n]`, live `n`).

### Subtask T016 – Pin the unchecked whole-record path

`record_post_mutation_tips(entry_tips=None)` records every live tip without proof. Production calls the recorder only from `run_state.py` (with `entry_tips`). Add a test that greps/AST-walks `src/` and asserts every call of `record_post_mutation_tips` passes `entry_tips=` and `expected_tips=` (empty allowlist). Test helpers that seed posts may keep using the whole-record path.

### Subtask T017 – Docstrings

- `rollback.py` module docstring: guarantee 2b gains the proof; the "Residuals" paragraph drops the same-phase foreign commit and the "in-span move made without an advance intent (a plain commit)" sentences (#5931 already closed the latter; the WP02 gate now enforces it). State what remains (if anything) truthfully.
- `run_state._records_post_mutation_tips` docstring: the recorder records only proven moves.

## Test Strategy

Record exact commands and counts in the WP history:
- `make test-fast`
- `.venv/bin/python -m pytest tests/consolidation tests/specify_cli/git -q -n auto --dist loadfile`
- `.venv/bin/python -m pytest tests/terminus -q -n auto --dist loadfile`
- `.venv/bin/python -m pytest tests/specify_cli/cli/commands/test_consolidate_abort_rollback.py tests/integration/test_merge_resume.py tests/integration/test_consolidate_after_abort_5406.py tests/integration/test_merge_abort_scope.py tests/integration/test_issue_4863_merge_abort_no_state.py tests/integration/test_rollback_coord_residue_7540.py tests/integration/test_coord_closeout_recovery_7544.py -q -n auto --dist loadfile`
- ruff check, `ruff format --check --force-exclude <files>`, mypy on changed files; complexity <= 15.
A failure that is red on the base too is not yours (AGENTS.md baseline-red gotcha): check on `02df9a69` before attributing.

## Risks & Mitigations

- False NOT_RESTORED in a legit run: the WP02 gate + the existing suites catch it; investigate any newly red rollback test as a real regression first.
- Signature change of `_phase_exit_tips` breaks private test imports: update them.

## Review Guidance

- One predicate; no second proof copy.
- Half-fix proof (S12): reverting T013 alone turns the WP01 door fixtures red.
- No assertion deleted in the re-pins.

## Activity Log

- 2026-12-08T10:30:00Z – system – Prompt created.
