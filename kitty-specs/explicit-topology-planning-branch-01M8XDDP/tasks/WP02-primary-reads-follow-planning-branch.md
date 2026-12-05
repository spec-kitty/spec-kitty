---
work_package_id: WP02
title: PRIMARY reads follow the planning branch (#7980)
dependencies:
- WP01
requirement_refs:
- FR-013
- FR-008
- FR-009
- FR-010
- FR-011
- NFR-001
- NFR-002
- NFR-004
planning_base_branch: issue-7979-7980-explicit-topology-planning-branch
merge_target_branch: issue-7979-7980-explicit-topology-planning-branch
branch_strategy: Planning artifacts for this mission were generated on issue-7979-7980-explicit-topology-planning-branch. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-7979-7980-explicit-topology-planning-branch unless the human explicitly redirects the landing branch.
subtasks:
- T007
- T008
- T009
- T010
- T011
- T012
phase: Phase 2 - Read side
history: []
agent_profile: implementer-ivan
authoritative_surface: src/specify_cli/missions/planning_branch_holder.py
create_intent:
- tests/missions/test_planning_branch_holder.py
- src/specify_cli/missions/planning_branch_holder.py
- tests/mission_runtime/test_planning_branch_of.py
- tests/integration/test_explicit_mission_primary_placement_7980.py
execution_mode: code_change
owned_files:
- tests/missions/test_feature_lifecycle_unit.py
- tests/specify_cli/coordination/test_transaction_primary_partition_holder_7372.py
- tests/missions/test_planning_branch_holder.py
- src/specify_cli/analysis_report.py
- src/specify_cli/cli/commands/agent/tasks_status_cmd.py
- src/specify_cli/status/read_surface.py
- src/specify_cli/cli/commands/agent/tasks_shared.py
- src/specify_cli/cli/commands/next_cmd.py
- src/specify_cli/missions/planning_branch_holder.py
- src/mission_runtime/resolution.py
- src/mission_runtime/__init__.py
- src/specify_cli/missions/_read_path_resolver.py
- src/specify_cli/context/mission_resolver.py
- src/specify_cli/cli/selector_resolution.py
- tests/architectural/test_mission_runtime_surface.py
- tests/mission_runtime/test_planning_branch_of.py
- tests/integration/test_explicit_mission_primary_placement_7980.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# WP02 – PRIMARY reads follow the planning branch (#7980)

## Objective

For an explicit `lanes_with_coord` Mission that has not landed, PRIMARY reads and the lookup by handle resolve to the non-lane checkout holding `target_branch`. When none holds it, they refuse with `PLANNING_CHECKOUT_MISSING`. Design: [plan.md](../plan.md) "Read side".

## Subtasks

- **T007** Red-first end-to-end reproduction: create through WP01's path, plan and finalize, switch the root to `main`, then run `agent action implement WP01`. It must refuse with `PLANNING_CHECKOUT_MISSING`, and it fails today. Cover both variants: no root copy, and a stale untracked root copy.
- **T008** `planning_branch_of(meta, *, landed)` in `resolution.py`; export it and pin it in the surface test.
- **T009–T011** See tasks.md (revised after analysis report 1): new module, thin delegation (no rename), covered-only raising PRIMARY read as a `MissionMetaReadError`, lookup miss as a `MissionNotFoundError`, selector rendering with the not-found exit codes.
- **T012** See tasks.md: held/unheld/landed/legacy/failed-confirmation/fail-closed cases, `tasks status`, a `spec-commit` written from the holder, the FR-061 regression, per-path subprocess budgets.

## Validation (targeted)

- New test files, plus `tests/status/test_read_surface_door.py tests/integration/test_default_mission_primary_placement.py tests/integration/test_default_mission_implement_claim.py tests/specify_cli/cli/commands/test_implement_claim_topic_holder_7372.py tests/specify_cli/coordination/test_transaction_primary_partition_holder_7372.py tests/specify_cli/coordination/test_planning_commit.py tests/mission_runtime/test_planning_write_ref.py tests/specify_cli/cli/commands/agent/test_context_resolve_primary_partition.py tests/specify_cli/cli/commands/test_implement_settled_protected_root.py`
- Gates: `tests/architectural/test_default_mission_rule_single_home.py tests/architectural/test_no_read_side_bypass.py tests/architectural/test_mission_runtime_surface.py tests/architectural/test_mission_resolver_walker_gate.py tests/architectural/test_no_dead_symbols.py`
- `tests/context/`, `tests/missions/` directories; `make test-fast`
