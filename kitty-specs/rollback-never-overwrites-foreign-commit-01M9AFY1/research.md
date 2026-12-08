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

## Squad findings and dispositions (post-plan point-cut, 2026-12-08)

The squad cast was architect-alphonso, debugger-debbie and reviewer-renata, each with its profile loaded. All three returned APPROVE-WITH-CHANGES.

| # | Source | Finding | Disposition |
|---|--------|---------|-------------|
| S1 | renata HIGH, debbie MED | Nested recorder: if an inner recorder moves a branch, it clears the chain, and the outer phase's later advance starts `[inner_tip, x]`, which is unproven against the outer entry-expected tip. `test_executor_rollback_wiring.py:746` models this case. | **Adopted.** The recorder proves `live` against the record's expected tip at phase exit (`_expected_tip`). That tip differs from the entry tip only when an inner recorder recorded a tip it had itself proved, so it is always the run's own. The FR-011 taint check (`entry == expected at entry`) is kept as an independent conjunct. The test at line 746 is re-armed with real intents, not deleted. The gate also asserts that the nested recorder moves no ref. |
| S2 | renata HIGH, alphonso MED, debbie LOW | A gate that observes only phase exits misses moves made in undecorated span steps. | **Adopted.** The gate installs a git `reference-transaction` hook in the fixture repositories and logs every committed `refs/heads/*` update of a run-movable branch. Each logged update must equal a `(branch, old, new)` reported through the intent sink, and each must fall inside a recorded phase. |
| S3 | renata HIGH | Floor and matrix are unspecified; self-mutation must hit a real mover. | **Adopted.** The matrix covers LANES squash and merge, coordination squash and merge, and a `--resume` after an interrupt. Floors are literal per-kind counts (target, Mission branch, coordination branch), each at least 1. Self-mutation forces `commit_helpers._in_span_parent` to return `None`, which sends `safe_commit` down the porcelain route, and must fail the gate. Retarget, planning-only and single_branch are covered where existing fixture builders make it cheap; any gap is named in the WP. |
| S4 | renata HIGH | The door fixtures could be faked. | **Adopted.** Injection happens only after the branch's last advance of the phase. The hook asserts its own precondition (fired once, `live == chain[-1]`, `chain[0] == expected`). After the door, the test asserts that the branch tip is F, that `F^` is the run's tip, the `NOT restored` line, that the record is kept, and that `--release-branch` is offered. F uses the run's author and environment. Each door has a same-fixture positive control. FAIL/REFUSE and exception/interrupt are separate cases. The branch-kind parametrisation covers target plus at least one of Mission branch or coordination branch. |
| S5 | renata MED | Step-window fixtures are vacuous on a first run, because the snapshot is taken after the step. | **Adopted.** The scenarios use the harmful configuration (a re-run or `--resume` with a record whose expected tip the step continues, or an `OwnMove.undo` retarget). The base precondition is `own_pre_claim_moves[b].after == F`. Each scenario pins exactly one outcome. |
| S6 | renata MED | Blast radius: `test_executor_rollback_wiring.py` lines 124, 139, 152, 195, 214, 238, 685, 712 move refs without intents. | **Adopted.** Re-pinned with real intents through `note_advance_intent`; each re-pin is listed in the WP. |
| S7 | alphonso MED | Not every post-tip writer is listed; `record_post_mutation_tips(entry_tips=None)` and `_phase_exit_tips(expected=None)` record without proof. | **Adopted.** IC-02 lists every writer: the recorder, the `begin_attempt` carry (via `_effective_post`, which already requires proof), the snapshot seed (an own move that is proven or persisted), and `_classify_own_move`. `_phase_exit_tips` takes `expected` as a required argument. The no-`entry_tips` path stays a whole-record write used only by test setup and is pinned as unreachable from production (an AST/grep gate over `src/`). Pre-fix persisted `attestation_undo` records stay trusted (named residual). |
| S8 | alphonso MED, debbie LOW | `note_advance_intent` drops a `refs/heads/` spelling. | **Adopted (defensive).** The sink normalises `refs/heads/<b>` to `<b>`. Debbie found every call site passes short names today. |
| S9 | debbie HIGH, alphonso MED | Heal: `run_committing_op` refuses `--no-commit`; `revert --no-commit` leaves REVERT_HEAD and sweeps staged content; `commit-tree` drops signing and hooks. | **Adopted the smaller option (alphonso); debbie's plumbing route was rejected.** The heal step is no longer folded into own moves at all. A successful heal settles the branch, which already happens and keeps a foreign commit (ADR A2). A partial heal leaves the branch unsettled, so the claim refuses with `UNEXPLAINED_BRANCH_MOVE` and offers `--release-branch`. `coherence.py` is unchanged. The rejected route would have added a second revert runner and lost hook and signing parity. |
| S10 | debbie HIGH, alphonso MED | Attestations on the in-span route: a writer that does not report through `safe_commit` turns `--resume --attest-*` into a refusal. | **Adopted.** The gate (or a sibling) covers the attestation window on a re-run or resume for coordination and LANES, with an observed-move floor. Positive controls per topology are added. A refusal before the claim must print a message, not a traceback. |
| S11 | renata MED | Quickstart omits nightly-only integration files. | **Adopted.** quickstart.md lists them. |
| S12 | renata LOW | Half-fix proof. | **Adopted.** In review, reverting the recorder change alone must turn only the door fixtures red, and reverting the step-window change alone only the step-window fixtures. |
| S13 | alphonso LOW | Is `entry == expected` redundant once proof is required? | **Kept** as an independent FR-011 defence (debbie concurs). |
