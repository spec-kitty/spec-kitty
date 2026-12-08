# Research: Rollback never overwrites a foreign commit

Base: `main` at `02df9a69`. Read-only inventory of the consolidation span and the pre-claim steps.

## R-1 — In-span movers of a run-movable branch all report an intent

- **Decision**: part (b) needs no production rerouting; it needs the gate (FR-004) and a docs correction.
- **Evidence**:
  - `safe_commit` inside a `reporting_advance_intents` span goes through `_in_span_parent` (`git/commit_helpers.py:1869`), then `commit-tree`, then `advance_branch_ref_for_commit`.
  - `_run_commit_capture_sha` (the porcelain path) is reached only when no sink is installed (`commit_helpers.py:1927-1929`).
  - The mission-number bake commits through a detached scratch worktree plus `advance_branch_ref` (`bake.py:504`, `meta_write.py:266/284`), or through `commit_merge_bookkeeping` → `safe_commit` (`bake.py:436`).
  - Lane-to-mission and mission-to-target merges run in detached temporary worktrees, then call `advance_branch_ref` (`lanes/consolidation.py`).
  - Done recording and the coordination seed commit use `safe_commit`.
  - Porcelain moves in the span touch lane branches only (auto-rebase, recorded via `lane_rebase_moves`), which are not run-movable.
  - `index_deletions` commits refuse inside a span (`commit_helpers.py:2108`).
- **Stale text**: ADR `2026-09-19-1` Follow-up 2026-10-05 still lists "In-span moves that report no intent: a plain `safe_commit` … and the primary-tree `git commit` in bake.py" as a residual, and the `rollback.py` docstring keeps its last residual sentence. #5931 closed that residual (see the `tests/consolidation/test_rollback_anchor_kill_window.py` docstring).
- **Alternatives considered**: rerouting `_run_commit_capture_sha` itself. Rejected: it is unreachable in the span, and changing it would alter every out-of-span commit.

## R-2 — The recorder records an unproven tip

- `rollback._phase_exit_tips` records `live` when `live != entry` and `entry == expected` (`phase_records_branch`), and then clears the chain. It never consults `advance_intents`.
- `_effective_post` already holds the proof (`chain[0] == expected and live in chain[1:]`). It is used only to adopt a killed advance.
- **Decision**: extract `intent_proves(state, branch, expected, live)` and require it in the recorder.
- **Edge**: an advance whose `old` is not the chain's last entry starts a new chain `[old, new]`. A foreign commit under our next advance therefore breaks the proof, which is correct, because a restore would discard that commit.

## R-3 — Nested recorder

- `coord_strand._restore_and_guard_coord_coherence` is the only nested recorder. It restores file bytes and writes a marker; it moves no ref.
- Its entry tips already include the outer phase's moves, so it records nothing for those branches and clears none of their chains.
- **Decision**: no change; a unit test pins that an outer phase's earlier advance stays proven across the inner recorder.

## R-4 — Pre-claim step windows move a branch with no intent

- **Attestations**: `_record_operator_attestations` → `record_*_attestation` → `emit_status_transition_transactional` → porcelain `safe_commit` on the status-surface branch.
  - Own moves are measured as tip before / tip after (`executor._own_moves_after_step`, `rollback.own_moves_across`).
- **Heal**: `_heal_pending_coord_reconcile` → `repair_coord_strand` → `_revert_recorded_sha`, a porcelain `git revert` in the coordination worktree.
- **Harm**:
  - A foreign commit F on top of the step's commit, still the tip at the claim, becomes this process's own move.
  - With `OwnMove.undo` (a retarget onto a coordination-less status surface), or when the move continues this run's effective post, `begin_attempt` carries F's tip as the run's post, and a rollback restores over F.
- **Decision**: wrap each step in an in-memory collector (`reporting_advance_intents`, as `orchestrator_api/consolidation.py:948` does), and accept an own move only when the collected chain proves `after` from `before`.
  - Attestations: nothing more is needed (R-1 routing).
  - Heal: `_revert_recorded_sha` gets an in-span route. It runs `git revert --no-commit`, `write-tree` and `commit-tree -p <tip>` with the revert message, then `advance_branch_ref_for_commit`. The route is taken only when `advance_intents_reported()`, so `doctor --fix` is unchanged.
- **Alternatives considered**:
  - Observing commit SHAs from porcelain output: it leaves a race between the commit and the read, so it is not a proof.
  - Persisting the step's intents in the record: the attestations run before the record exists, so an in-memory proof is enough. The claim runs in the same process.

## R-5 — Git-spawn ceiling

- The ceiling scenario (one approved WP, LANES, no attestation, no heal) measured 834 on `02df9a69`. PR #8024 brings it to 497.
- The recorder change reads only the record: +0. The step-window change runs only with `--attest-*` or a pending heal marker: +0 on the ceiling scenario.
- **Decision**: measure on the final commit and report the delta; never raise the ceiling (C-002).

## R-6 — Sibling #8029

- No PR for #8029 was open when planning started. If its reusable injection fixture lands first, IC-01 reuses it. Otherwise IC-01 builds its own helper, and the recovery-guide wording is left to #8029 (C-004).
