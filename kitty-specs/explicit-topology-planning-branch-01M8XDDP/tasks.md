# Work Packages: Explicit-topology planning branch: create and read

**Mission**: `explicit-topology-planning-branch-01M8XDDP` · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Subtask Format: `[Txxx] [P?] Description`

## Work Package WP01: ADR amendment + implied switch at create (#7979) (Priority: P1)

**Goal**: land the accepted amendment and make an explicit-topology create commit its scaffold on the target, or refuse it by name before writing anything.
**Requirements**: FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, NFR-003, NFR-004

### Included Subtasks

- [ ] T001 Land the 2026-12-03 amendment in ADR `2026-11-06-3` (header status line, `updated:`, amendment section)
- [ ] T002 Red-first: CLI reproduction of #7979 (explicit `lanes_with_coord` create from `main` to an existing, unchecked-out target) fails on current main
- [ ] T003 `core/mission_creation_target_switch.py`: pure decision `implied_switch_branch` + preflight (`TARGET_BRANCH_MISSING`, `TARGET_CHECKED_OUT_ELSEWHERE`, then `refuse_unswitchable_write_checkout` extracted from `core/write_checkout_switch.py`) run BEFORE the rollback wrapper; switch through `switch_write_checkout` inside it
- [ ] T004 New error classes in `core/mission_creation_errors.py`
- [ ] T005 CLI phase in `mission_create.py`: compute the implied branch, wrap it in the existing rollback, report `checkout_switched` (JSON) and a human line
- [ ] T006 Tests: switched case for each explicit topology (asserting `branch_matches_target: true`, FR-007), `--pr-bound --json` switched create (gate confirmed), retry over a leftover untracked scaffold refuses `WRITE_CHECKOUT_DIRTY`, no-switch case, human line, four refusals (missing incl. remote hint, dirty, occupied, elsewhere) with byte-identical repo state (raw `.git/index` bytes), switch onto a protected target (`lanes_with_coord`, `single_branch --commit-to-target`), protected `single_branch` mint and protected `lanes` unchanged

### Dependencies

None.

### Risks & Mitigations

- Existing `--start-branch` and golden create tests: run them unchanged.
- `create_mission` complexity: logic lives in a helper phase.

## Work Package WP02: PRIMARY reads follow the planning branch (#7980) (Priority: P1)

**Goal**: an explicit `lanes_with_coord` Mission's PRIMARY reads and lookup by handle find the checkout holding its planning branch, or refuse with `PLANNING_CHECKOUT_MISSING`.
**Requirements**: FR-008, FR-009, FR-010, FR-011, NFR-001, NFR-002, NFR-004

### Included Subtasks

- [ ] T007 Red-first: `agent action implement WP01` with the root on `main` (both variants: no root copy, stale root copy) fails with the wrong message on current main
- [ ] T008 `mission_runtime.resolution.planning_branch_of` predicate (default + explicit `lanes_with_coord`, landed boundary) and export
- [ ] T009 New module `missions/planning_branch_holder.py` (also used for the root-less source: creation event → confirmation → holder): verdict (`HELD`/`ROOT`/`NOT_COVERED`/`UNHELD`), creation-event reader, confirmation (holder copy, else committed copy), the two refusal kinds; thin delegation from `default_mission_topic_dir` (no rename)
- [ ] T010 Raising PRIMARY read for covered Missions only: `resolve_planning_read_dir` raises `PlanningMetaNotCheckedOutError` (a `MissionMetaReadError`) on `UNHELD`, with or without a root copy; ONLY `_canonicalize_primary_read_handle` translates `PlanningBranchNotCheckedOutError` into that kind (other canonicalizers keep treating it as a miss); remedy names a stale untracked copy first; `planning_write_ref` gains `follows_holder` and translates the code-tagged meta-read error into `PlanningCheckoutMissing(explicit_target=True)`; one message builder `planning_checkout_missing_message` in mission_runtime
- [ ] T011 Status door (`read_surface._locate_mission`) maps a covered Mission to its holder and raises on `UNHELD`; `tasks_shared` and `next_cmd` emit `error_code`. Lookup seam: on a miss only, match the handle (full name, mid8, ULID, slug) against root-less candidates (coordination-worktree dirs; `kitty/mission-*` branches with no worktree, one `for-each-ref`); HELD returns the holder row, UNHELD raises `PlanningBranchNotCheckedOutError` (a `MissionNotFoundError`); the listing reads coordination-worktree files only and skips directories whose verdict errors; a matched covered row's `feature_dir` is mapped to the holder after the match; `selector_resolution` renders the code with the not-found exit codes
- [ ] T012 Tests: lookup by `--mission <mid8>` for a root-less held and a root-less unheld Mission; a Mission discovered from its `kitty/mission-*` branch with no coordination worktree; a corrupt event in Mission X does not break the lookup of Mission Y; `_default_mission_facts` and `placement_seam(...)` stay non-raising for an unheld Mission; status door raises on unheld over a stale copy; legacy-handle miss adds at most 1 git call; held holder (implement, tasks status, spec-commit writes in the holder), unheld refusal (no root copy; stale root copy with the move-first remedy; remote-only branch), landed and legacy not covered, failed confirmation refuses, corrupt event / unreadable confirming meta / git listing failure refuse, settled default Mission with root on an unrelated branch (regression), per-path subprocess budgets (NFR-001)

### Dependencies

Depends on WP01 (the ADR record and the create path used by the end-to-end fixture).

### Risks & Mitigations

- Listing must not raise for `UNHELD`: only the covered PRIMARY read and the lookup miss raise, each as a type existing handlers render.
- The claim commit follows the shared locator; no claim file is edited; the dispatcher is told (C-004, #7978).

## Work Package WP03: Planning lane follows the holder (Priority: P1)

**Goal**: `implement` of a `planning_artifact` work package of a covered explicit Mission works in the checkout holding its planning branch, or refuses `PLANNING_CHECKOUT_MISSING` (operator ruling 2026-12-04).
**Requirements**: FR-012, NFR-004

### Included Subtasks

- [ ] T013 Red-first: `agent action implement` of a planning work package of an explicit `lanes_with_coord` Mission, root on `main`, planning branch held by another checkout, resolves to the root today
- [ ] T014 `PlanningLaneTarget.follows_holder`; `planning_lane_target` takes the holder arm when `ref.follows_holder` (raising `PlanningCheckoutMissing(..., explicit_target=True)`, wording from WP02); `planning_mission_branch_target` keeps a target when `on_mission_branch or follows_holder`; `_planning_workspace` uses it
- [ ] T015 Tests: a settled `single_branch` default Mission with the root off its Mission branch keeps today's workspace, self-heal and waiver results (E1); held elsewhere → holder (`resolution_kind == mission_branch_checkout`, holder path); self-heal workspace, #5296 waiver and move-task advisory follow the holder; unheld → `PlanningCheckoutMissing` through `planning_write_ref` (evidence gate, workspace); root holds → root; unheld → `PLANNING_CHECKOUT_MISSING`; default Missions unchanged (existing #7860 tests)

### Dependencies

Depends on WP02 (`PlanningWriteRef.follows_holder`).

## Dependency & Execution Summary

WP01 → WP02 → WP03, sequential.

## Requirements Coverage Summary

| Requirement | WP |
|-------------|----|
| FR-001–FR-007, NFR-003 | WP01 |
| FR-008–FR-011, FR-013, NFR-001, NFR-002 | WP02 |
| FR-012 | WP03 |
| NFR-004 | WP01, WP02 |
