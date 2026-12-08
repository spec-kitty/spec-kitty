---
work_package_id: WP01
title: Red-first foreign-commit fixtures
dependencies: []
requirement_refs:
- FR-001
- FR-005
- FR-006
- SC-001
- SC-002
planning_base_branch: issue-8030-rollback-foreign-commit
merge_target_branch: issue-8030-rollback-foreign-commit
branch_strategy: Planning artifacts for this mission were generated on issue-8030-rollback-foreign-commit. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-8030-rollback-foreign-commit unless the human explicitly redirects the landing branch.
base_branch: kitty/mission-rollback-never-overwrites-foreign-commit-01M9AFY1
base_commit: 22031f6ce1a9b3e268b4d2d55a03e9f0c491dd16
created_at: '2026-12-08T09:54:46.077262+00:00'
subtasks:
- T001
- T002
- T003
- T004
- T005
- T006
phase: Phase 1 - Red-first acceptance
history:
- at: '2026-12-08T10:30:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: tests/consolidation/
create_intent:
- tests/terminus/foreign_commit_injection.py
- tests/consolidation/test_rollback_foreign_commit_8030.py
- tests/consolidation/test_step_window_foreign_commit_8030.py
execution_mode: code_change
model: ''
owned_files:
- tests/terminus/foreign_commit_injection.py
- tests/consolidation/test_rollback_foreign_commit_8030.py
- tests/consolidation/test_step_window_foreign_commit_8030.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP01 – Red-first foreign-commit fixtures

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `python-pedro`
- **Role**: `implementer`
- **Agent/tool**: `claude`

---

## ⚠️ IMPORTANT: Review Feedback

Check `spec-kitty agent tasks status --mission rollback-never-overwrites-foreign-commit-01M9AFY1` for a `review_ref`; address every item and record each with `spec-kitty agent tasks add-history WP01 --note "..."`.

---

## Objectives & Success Criteria

Write the acceptance tests that pin issue #8030 BEFORE any production change (charter: ATDD-first, Standing Order #4 red-first). They are committed in this WP and **are red on the planning base** (`02df9a69`) for every defect case, and green for every positive control. WP03 turns the door cases green, WP04 the step-window cases.

Done when:
- Every door case (T002, T003) and every step-window case (T005) FAILS on the base for the reason under test (the foreign commit is gone or adopted), and its precondition self-check passed first (so it is not failing for a fixture reason).
- Every positive control (T004) PASSES on the base.
- The red/green table is recorded in the WP history (T006).
- No `xfail`: the tests are committed red. Note: do NOT add them to any CI shard allowlist; the mission branch is red between WP01 and WP04 by design.

## Context & Constraints

- Spec: `kitty-specs/rollback-never-overwrites-foreign-commit-01M9AFY1/spec.md` (FR-001, FR-005, FR-006, SC-001, SC-002).
- Plan + research: `plan.md`, `research.md`. **Squad dispositions S4 and S5 in research.md are binding for this WP.**
- Defect: `src/specify_cli/consolidation/rollback.py::_phase_exit_tips` records a moved run-movable branch's live tip at a recorded phase's exit (`run_state._records_post_mutation_tips`) without checking the persisted intent chain (`state.advance_intents`). A foreign commit F that lands after this run's last compare-and-swap advance of that branch inside the phase and before the recorder is recorded as the run's post tip, so `rollback_to_snapshot` restores over it.
- Model to extend: `tests/terminus/test_rollback_door.py` (in-process driver `_consolidate`, `_force_gate_fail`, `_inject_after`, `_build` for `lanes`/`coord`), `tests/terminus/rollback_harness.py` (`failing_gate_run`, `run_hard_killed`, `ref_shas`, `flat`), `tests/consolidation/test_rollback_anchor_kill_window.py` (subprocess kill runners `_RUNNER`, `_PLAIN_COMMIT_RUNNER`), `tests/consolidation/test_squash_projection_refusal_paths.py` (projection refusal trigger).
- Sibling #8029 may land a reusable injection fixture; check `git log origin/main --oneline -20 -- tests/` first. If it exists, reuse it instead of T001's helper and note it.
- Markers: `pytestmark = [pytest.mark.integration, pytest.mark.git_repo]` like the models.

## Branch Strategy

- **Strategy**: Planning artifacts were generated on issue-8030-rollback-foreign-commit; completed changes must merge back into issue-8030-rollback-foreign-commit.
- **Planning base branch**: issue-8030-rollback-foreign-commit
- **Merge target branch**: issue-8030-rollback-foreign-commit
- Execution worktrees are allocated per computed lane from `lanes.json`; run `spec-kitty agent action implement WP01 --agent claude --mission rollback-never-overwrites-foreign-commit-01M9AFY1` and work in the checkout it names.

## Subtasks & Detailed Guidance

### Subtask T001 – Foreign-commit injection helper

**Purpose**: one reusable, self-checking way to land F after the run's LAST advance of a branch inside a phase and before that phase's recorder.

**Design** (`tests/terminus/foreign_commit_injection.py`):
1. Wrap `specify_cli.consolidation.rollback.record_post_mutation_tips` (the recorder's single write point, called from `run_state._records_post_mutation_tips` with `entry_tips=` and `expected_tips=`). Monkeypatch it on the `rollback` module object that `run_state` references (`run_state.rollback.record_post_mutation_tips`). Inside the wrapper, BEFORE calling the original:
   - Only fire for the configured phase invocation (count calls; fire once) and only when the configured branch moved during the phase (`live != entry_tips[branch]`).
   - **Precondition self-check (S4)**: assert `state.advance_intents[branch][-1] == live` and `state.advance_intents[branch][0] == expected_tips[branch]` (the run's own proven move), and `state.post_mutation_refs.get(branch) != live`.
   - Land F on `branch` with plumbing, with the run's own author/committer env (S4: a fix that filters by author must not pass): `git commit-tree <live>^{tree} -p <live> -m "foreign: <name>"` with a new blob in the tree (`git hash-object -w`, `git mktree` or `read-tree`+`update-index --add --cacheinfo`+`write-tree` using a temporary `GIT_INDEX_FILE`), then `git update-ref refs/heads/<branch> <F> <live>` (compare-and-swap). Do not touch any checkout (a foreign writer from another clone/tool; the checkout resync is the rollback's job and its dirty gate must not be what keeps F).
     - If the branch is checked out in a worktree and the door later resyncs, that is fine: the assertion is on the ref.
   - Record `(branch, live, F)` on the helper object.
2. Return a small dataclass/handle: `fired: bool`, `run_tip: str` (= live, the run's own tip), `foreign: str` (F).
3. Provide `assert_foreign_kept(repo, branch, handle, output)` asserting: `rev-parse refs/heads/<branch> == F`; `rev-parse F^ == handle.run_tip`; `re.search(rf"NOT restored {branch} .*moved by another actor", output)`.
4. Provide `assert_record_kept(repo, mission_id, branch, F)`: the record file exists (`specify_cli.consolidation.state.get_state_path`) and `post_mutation_refs.get(branch) != F`.

**Edge**: injecting after an intermediate advance makes the next CAS refuse (`RefAdvanceError`), nothing is recorded, and the test is green on the base for the wrong reason (S4). The recorder-level hook avoids this by construction; the precondition checks prove it.

### Subtask T002 – Door fixtures: `--abort` after a kill, gate FAIL, gate REFUSE

File: `tests/consolidation/test_rollback_foreign_commit_8030.py`.

- **Gate FAIL** (in-process): `_build("lanes"|"coord", ...)` + `_force_gate_fail` (copy the shape from `test_rollback_door.py`, or import it), inject on the target in `_phase_mission_to_target`'s recorder. Expect `typer.Exit(1)`, then `assert_foreign_kept` on the target and `assert_record_kept`, and the output offers `--release-branch` (the door's NOT_RESTORED next step; see `rollback._not_restored_step`).
- **Gate REFUSE**: same, with `MergeOutcomeVerifier.verify` returning a REFUSE verdict (see `VerifyResult` in `specify_cli/consolidation/reconciliation*.py` for the refuse constructor). Separate test from FAIL (S4).
- **`--abort` after a kill**: subprocess. Phase N records F on the base; the process must die in phase N+1 before the rollback door (a kill inside the same phase is not red on the base, because the persisted chain lacks F — debbie). Build a runner script like `_RUNNER` in `test_rollback_anchor_kill_window.py`: install the injection on `_phase_mission_to_target`'s recorder for the target and `os._exit(137)` at the start of the next recorded phase (wrap `executor._phase_record_done_and_project` or the next phase in `executor`'s phase list). Then `spec-kitty consolidate --abort --mission <slug>` via `run_terminus`, and assert F kept, NOT restored, record kept, `--release-branch` offered.
- **Branch kinds (S4)**: parametrize over target AND the coordination branch (coord topology: inject on `mission.coord_branch` in the phase that advances it, e.g. `_phase_bake_and_pre_target_done` or `_phase_record_done_and_project`; find which recorded phase moves it with a quick probe). A fix keyed on the target alone must fail one case. If the Mission-branch kind is cheap (LANES topology's mission branch in `_phase_merge_lanes`), include it too.

### Subtask T003 – Door fixtures: squash-projection refusal, exception, interrupt

- **Squash-projection refusal**: reuse the trigger from `tests/consolidation/test_squash_projection_refusal_paths.py` (read it first; pick the cheapest real refusal or a monkeypatched proof that refuses), with the injection on the target in `_phase_mission_to_target`.
- **Exception**: inject on the target in `_phase_mission_to_target`, then make a LATER phase raise `RuntimeError("planted")` (the `_inject_after` pattern on e.g. `_phase_porcelain_invariant`).
- **Interrupt**: same with `KeyboardInterrupt`. Separate test (S4).
- Each asserts `assert_foreign_kept`, `assert_record_kept`, and that the original error propagates (`pytest.raises`).

### Subtask T004 – Same-fixture positive controls

For each door, the SAME fixture with the injection helper installed in no-op mode (it fires its precondition checks but lands no F). Assert:
- the door restores the branch (`restored <branch> ... -> <pre>` line, `ref_shas` equal pre-run),
- the recorded post tip was the run's own tip (`post_mutation_refs[branch] == run_tip` observed in the wrapper after the original recorder ran),
This catches a "fix" that records nothing and relies on `_effective_post` adoption (S4).

### Subtask T005 – Step-window fixtures

File: `tests/consolidation/test_step_window_foreign_commit_8030.py`. **S5: a first run is vacuous** (the snapshot is taken after the step, so F is just part of the snapshot). Use the harmful configurations:
1. **Attestation continuing the run's effective post**: a record exists from an earlier attempt (e.g. an interrupted run whose status-surface branch has a recorded post tip / proven chain), then a re-run or `--resume` with an `--attest-*` flag that commits to that status-surface branch. Inject F on that branch right after the attestation step (wrap `executor._record_operator_attestations`: call the original, then land F on the status surface). Base precondition: `run.own_pre_claim_moves[b].after == F` (inspect via a wrapper on `phase_claim`'s `begin_attempt` call or on `executor._own_moves_after_step`'s return). Base outcome (red): a later rollback restores over F. Pick ONE expected outcome after the fix and pin it (S5): the claim refuses with `UNEXPLAINED_BRANCH_MOVE` naming the branch, F stays the tip, nothing moved.
   - Use the existing attestation fixtures: `tests/terminus/test_unstamped_approval_attestation.py` / `tests/terminus/test_mixed_lane_fail_recovery_and_attestation.py` / `tests/terminus/test_forced_approval_restamp.py` show how to get an attestation accepted (e.g. `--attest-approved-reviewed` on an unstamped approval).
2. **Attestation under an undoable retarget move** (`OwnMove.undo`, a retarget onto a coordination-less status surface; see `tests/terminus/retarget_support.py`, `test_consolidate_retarget*.py`): F injected after the attestation; base: the run's rollback (force a gate FAIL) restores over F. After the fix: refused `UNEXPLAINED_BRANCH_MOVE` before any mutation, F kept. If building this is disproportionate, record why in the WP history and keep case 1 + 3.
3. **Partial heal**: a resume with a `pending_coord_reconcile` marker where the heal reverts one recorded strand SHA and then fails on the next (see `tests/terminus/test_strand_heal_reverts_only_recorded_shas.py`, `test_status_reopen_keeps_coord_strand.py`), and F lands on the coordination ref after the heal step (wrap `executor._heal_pending_coord_reconcile`: original then F). Base precondition: the coordination branch is in `own_pre_claim_moves` with `after == F`. After the fix (S9): the claim refuses `UNEXPLAINED_BRANCH_MOVE`, F kept. If a partial heal cannot be produced cheaply, document it and pin instead that the heal's move never appears in `own_pre_claim_moves` (a unit-level assertion on `executor`) — but prefer the end-to-end case.
- Positive controls (same fixtures, no F): the attestation run proceeds exactly as today.

### Subtask T006 – Red-on-base evidence

Run each new test on the planning base and record in WP history (`spec-kitty agent tasks add-history WP01 --note ...`): test id → RED (reason) / GREEN. Expected: every defect case RED with an assertion on the foreign commit (not a fixture error), every positive control GREEN. Commit the tests as their own commit ("test(8030): red-first ...").

## Test Strategy

- Run: `.venv/bin/python -m pytest tests/consolidation/test_rollback_foreign_commit_8030.py tests/consolidation/test_step_window_foreign_commit_8030.py -q -p no:randomly`.
- `ruff check`, `ruff format --check --force-exclude`, and `mypy` (project config) on the new files: zero issues.

## Risks & Mitigations

- Wrong-place injection → green for the wrong reason: precondition asserts inside the hook (S4).
- Fixture cost: reuse terminus builders; no new repo builders unless unavoidable.
- `HOME` isolation: copy `_bootstrapped_home_template()` like the models, set `HOME` via monkeypatch.

## Review Guidance

- Each defect test fails on `02df9a69` for the foreign-commit reason; show the run output.
- Each positive control passes on the base and asserts a real restore.
- The hook's preconditions are asserted, not just logged.

## Activity Log

- 2026-12-08T10:30:00Z – system – Prompt created.
