# Work Packages: Explicit-topology planning branch: create and read

**Mission**: `explicit-topology-planning-branch-01M8XDDP` · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

## Subtask Format: `[Txxx] [P?] Description`

## Work Package WP01: ADR amendment + implied switch at create (#7979) (Priority: P1)

**Goal**: land the accepted amendment and make an explicit-topology create commit its scaffold on the target, or refuse it by name before writing anything.
**Requirements**: FR-001, FR-002, FR-003, FR-004, FR-005, FR-006, FR-007, NFR-003, NFR-004

### Included Subtasks

- [ ] T001 Land the 2026-12-03 amendment in ADR `2026-11-06-3` (header status line, `updated:`, amendment section)
- [ ] T002 Red-first: CLI reproduction of #7979 (explicit `lanes_with_coord` create from `main` to an existing, unchecked-out target) fails on current main
- [ ] T003 `core/mission_creation_target_switch.py`: pure decision `implied_switch_branch` + preflight (`TARGET_BRANCH_MISSING`, `TARGET_CHECKED_OUT_ELSEWHERE`) + switch through `switch_write_checkout`
- [ ] T004 New error classes in `core/mission_creation_errors.py`
- [ ] T005 CLI phase in `mission_create.py`: compute the implied branch, wrap it in the existing rollback, report `checkout_switched` (JSON) and a human line
- [ ] T006 Tests: switched case for each explicit topology (asserting `branch_matches_target: true`, FR-007), no-switch case, human line, four refusals (missing incl. remote hint, dirty, occupied, elsewhere) with byte-identical repo state, switch onto a protected target (`lanes_with_coord`, `single_branch --commit-to-target`), protected `single_branch` mint and protected `lanes` unchanged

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
- [ ] T009 New module `missions/planning_branch_holder.py`: verdict (`HELD`/`ROOT`/`NOT_COVERED`/`UNHELD`), creation-event reader, confirmation (holder copy, else committed copy), the two refusal kinds; thin delegation from `default_mission_topic_dir` (no rename)
- [ ] T010 Raising PRIMARY read for covered Missions only: `resolve_planning_read_dir` raises `PlanningMetaNotCheckedOutError` (a `MissionMetaReadError`) on `UNHELD` with a root copy; remedy names the stale copy first
- [ ] T011 Lookup seam: list coordination-only explicit Missions, `_topic_holder_or` consults the locator for covered root copies, `resolve_mission` (default path only) raises `PlanningBranchNotCheckedOutError` (a `MissionNotFoundError`), `selector_resolution` renders the code with the not-found exit codes
- [ ] T012 Tests: held holder (implement, tasks status, spec-commit writes in the holder), unheld refusal (no root copy; stale root copy with the move-first remedy; remote-only branch), landed and legacy not covered, failed confirmation refuses, corrupt event / unreadable confirming meta / git listing failure refuse, settled default Mission with root on an unrelated branch (regression), per-path subprocess budgets (NFR-001)

### Dependencies

Depends on WP01 (the ADR record and the create path used by the end-to-end fixture).

### Risks & Mitigations

- Listing must not raise for `UNHELD`: only the covered PRIMARY read and the lookup miss raise, each as a type existing handlers render.
- The claim commit follows the shared locator; no claim file is edited; the dispatcher is told (C-004, #7978).

## Dependency & Execution Summary

WP01 → WP02, sequential.

## Requirements Coverage Summary

| Requirement | WP |
|-------------|----|
| FR-001–FR-007, NFR-003 | WP01 |
| FR-008–FR-011, NFR-001, NFR-002 | WP02 |
| NFR-004 | WP01, WP02 |
