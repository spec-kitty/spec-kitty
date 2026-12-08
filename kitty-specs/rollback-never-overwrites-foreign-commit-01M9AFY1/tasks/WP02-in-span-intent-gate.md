---
work_package_id: WP02
title: In-span intent gate
dependencies:
- WP01
requirement_refs:
- FR-003
- FR-004
- SC-003
planning_base_branch: issue-8030-rollback-foreign-commit
merge_target_branch: issue-8030-rollback-foreign-commit
branch_strategy: Planning artifacts for this mission were generated on issue-8030-rollback-foreign-commit. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-8030-rollback-foreign-commit unless the human explicitly redirects the landing branch.
base_branch: kitty/mission-rollback-never-overwrites-foreign-commit-01M9AFY1
base_commit: f3e6b8119ba97f738b0c4f04a9e4dc4fb6afca5d
created_at: '2026-12-08T10:34:01.806331+00:00'
subtasks:
- T007
- T008
- T009
- T010
- T011
phase: Phase 2 - Gate
history:
- at: '2026-12-08T10:30:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: tests/consolidation/
create_intent:
- tests/consolidation/test_in_span_intent_gate_8030.py
- tests/terminus/ref_transaction_log.py
execution_mode: code_change
model: ''
owned_files:
- tests/consolidation/test_in_span_intent_gate_8030.py
- tests/terminus/ref_transaction_log.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP02 – In-span intent gate

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `python-pedro`
- **Role**: `implementer`
- **Agent/tool**: `claude`

---

## ⚠️ IMPORTANT: Review Feedback

Check `spec-kitty agent tasks status --mission rollback-never-overwrites-foreign-commit-01M9AFY1` for a `review_ref`; address every item and record it with `spec-kitty agent tasks add-history WP02 --note "..."`.

---

## Objectives & Success Criteria

Close the "intent-less in-span mover" defect class by construction (charter Standing Order #5, `architectural-gate-non-vacuity`): a gate that runs REAL consolidations and fails when any update of a run-movable branch (target, Mission branch, coordination branch) between the rollback span's start and end did not first report a matching advance intent.

Research R-1 found NO such mover today (#5931 closed the last one), so the gate is a **ratchet: green on the base**, with an empty allowlist. Its value is that a new mover cannot be added silently — proven by the self-mutation cases, which must fail.

Done when:
- Every matrix scenario passes; every per-kind floor is met.
- Every self-mutation case fails the gate's assertion (tested as `pytest.raises(AssertionError)` around the gate's check function, or as a separate test that asserts the gate's report lists the planted move).
- The attestation window is covered on a re-run (S10).

## Context & Constraints

- Spec FR-003, FR-004, SC-003; research R-1, R-3; **squad dispositions S2, S3, S10** (research.md) are binding.
- Intent seam: `src/specify_cli/git/ref_advance.py::reporting_advance_intents` (a ContextVar sink called with `(branch, old_sha, new_sha)` immediately before each compare-and-swap `update-ref` in `advance_branch_ref` / `advance_branch_ref_for_commit`). The executor installs its sink at `src/specify_cli/consolidation/executor.py` (~line 766, `_note_advance_intent`).
- A phase-exit observer is NOT enough (S2): moves in undecorated steps (`_phase_baseline_and_surface`, `_capture_pre_target_gate_artifacts`, `_switch_write_checkout_after_single_branch_landing`, `_phase_capture_and_baseline`, `_phase_porcelain_invariant`, `_phase_reconcile_before_teardown`) would only show up as a taint.
- This WP changes NO production code.

## Branch Strategy

- **Strategy**: Planning artifacts were generated on issue-8030-rollback-foreign-commit; completed changes must merge back into issue-8030-rollback-foreign-commit.
- **Planning base branch**: issue-8030-rollback-foreign-commit
- **Merge target branch**: issue-8030-rollback-foreign-commit
- Run `spec-kitty agent action implement WP02 --agent claude --mission rollback-never-overwrites-foreign-commit-01M9AFY1`.

## Subtasks & Detailed Guidance

### Subtask T007 – reference-transaction recorder + sink observer

`tests/terminus/ref_transaction_log.py`:
1. `install_ref_transaction_log(repo: Path, log: Path)`: write an executable `reference-transaction` hook into the repository's hooks dir (respect `core.hooksPath` if the fixture sets one; `git rev-parse --git-path hooks`). The hook receives the state (`prepared`/`committed`/`aborted`) as `$1` and lines `<old> <new> <ref>` on stdin; append only `committed` lines for `refs/heads/*` to `log` with a monotonic sequence number. Use `/bin/sh` (portable; the CI runs Linux; skip on Windows with a `pytest.mark.skipif(sys.platform == "win32", ...)` if needed). Git >= 2.28 is required for the hook; the repo already requires >= 2.40.
   - Caveat: the hook runs for every git process in the repo, including other worktrees (shared hooks dir) — that is what we want.
2. `observe_sink(monkeypatch)`: wrap `specify_cli.consolidation.executor._note_advance_intent` (the span's sink, installed via `functools.partial`) — patch the module attribute BEFORE the run so the partial captures the wrapper — recording `(branch, old, new)` in order, and also mark span entry/exit by wrapping `executor._phase_retarget_record` (first in-span step) and the span's end (wrap `_phase_reconcile_before_teardown`, record after it returns or raises).
   - Simpler alternative that is acceptable: record the reference-transaction log's sequence number at span start/end by wrapping the first and last in-span calls.
3. `unreported_moves(log, reported, movable_branches, window)`: every committed `refs/heads/<b>` update with `b` in the run-movable set (`rollback.run_movable_branches(state)`; read the state after the run or capture it in the wrapper) inside the span window that does not equal a reported `(b, old, new)` triple. Zero-OID updates (creation/deletion) of run-movable branches inside the span are also unreported moves.
4. Also check (debbie LOW / S2): every reported, observed move happened inside a recorded phase — wrap `run_state._records_post_mutation_tips`-decorated phases' recorder (`rollback.record_post_mutation_tips`) to collect `(phase entry seq, exit seq)` windows; a run-movable update outside every recorded window fails. And assert the nested recorder (`coord_strand._restore_and_guard_coord_coherence`) moves no ref (no committed update inside its window).

### Subtask T008 – Gate matrix

Scenarios (each a real consolidation in-process, like `tests/terminus/test_rollback_door.py::_consolidate`):
- LANES (`build_lanes_mission`, target `develop`), `--strategy squash` (default) and `merge`.
- Coordination (`build_coord_mission`), squash and merge.
- `--resume` after an interrupt: interrupt a coord run after `_phase_mission_to_target` (`_inject_after` with `KeyboardInterrupt` would roll back; instead interrupt WITHOUT the door — model a kill with the subprocess runner, or simply run a second attempt after a gate FAIL rollback), then a successful re-run; observe the second attempt.
- Retarget, planning-only, single_branch: include each only where an existing builder makes it cheap (`tests/terminus/retarget_support.py`, `tests/integration/test_consolidate_planning_lane.py` fixtures); otherwise record the gap in the WP history with a reason (S3).
The strategy flag: check `executor._run_lane_based_consolidation` / CLI for how the strategy is passed (`strategy=` param, `MergeStrategy`).

### Subtask T009 – Per-kind floors

Assert literal floors per run-movable kind across the matrix: at least one proven move of the target, of the Mission branch (where the topology has one distinct from the coordination branch), and of the coordination branch. Measure on the base and write the literal numbers in the test with a comment (`# measured on 02df9a69`). A gate that only ever sees the target is vacuous for the other kinds.

### Subtask T010 – Self-mutation cases

Each must FAIL the gate (assert the gate's report names the move):
1. Force `specify_cli.git.commit_helpers._in_span_parent` to return `None` (so in-span `safe_commit` takes the porcelain `git commit --only` route that reports no intent) in a scenario where `safe_commit` commits on a run-movable branch inside the span (LANES done bookkeeping on the target, `_phase_commit_and_assert` / `_phase_record_done_and_project`).
2. Plant a raw `git commit` / `update-ref` on the target between two recorded phases from inside the process (wrap an undecorated step, e.g. `executor._phase_capture_and_baseline`, to make the move then call the original). This proves the gate sees moves outside recorded phases.
Keep the self-mutation cases as ordinary tests that assert the gate DETECTS the planted move (they pass when the gate works), so CI stays green.

### Subtask T011 – Attestation window (S10)

A re-run with `--attest-*` (reuse the WP01 step-window fixture builders or `tests/terminus/test_unstamped_approval_attestation.py`), coordination and LANES. Collect sink reports around `executor._record_operator_attestations` via a temporary `reporting_advance_intents` installed by the test around that call... On the BASE the attestation commits are porcelain (no intent), so this part is a **floor of observed moves** only (the step moves the status-surface branch exactly once per attestation) recorded as data for WP04, plus a test marked to tighten in WP04: WP04 adds the assertion "every attestation-window update is reported" (WP04 owns that change; leave a clearly named helper `attestation_window_moves(...)` here that WP04's tests can call).

## Test Strategy

- `.venv/bin/python -m pytest tests/consolidation/test_in_span_intent_gate_8030.py -q -p no:randomly`; record the runtime (keep the matrix under ~2 minutes; mark `slow` if larger).
- ruff/format/mypy clean on both files.

## Risks & Mitigations

- Hook leaking into other tests: install only inside each test's own fixture repo.
- Hook script portability: `/bin/sh`, no bashisms.
- Vacuity: floors + self-mutation.

## Review Guidance

- Self-mutation cases genuinely exercise production movers (not a state-file edit).
- Floors are literal and per kind.
- No production code touched.

## Activity Log

- 2026-12-08T10:30:00Z – system – Prompt created.
