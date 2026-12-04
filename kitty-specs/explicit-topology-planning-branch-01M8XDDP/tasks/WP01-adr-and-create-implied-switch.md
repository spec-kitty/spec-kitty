---
work_package_id: WP01
title: ADR amendment + implied switch at create (#7979)
dependencies: []
requirement_refs:
- FR-001
- FR-002
- FR-003
- FR-004
- FR-005
- FR-006
- FR-007
- NFR-003
- NFR-004
planning_base_branch: issue-7979-7980-explicit-topology-planning-branch
merge_target_branch: issue-7979-7980-explicit-topology-planning-branch
branch_strategy: Planning artifacts for this mission were generated on issue-7979-7980-explicit-topology-planning-branch. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-7979-7980-explicit-topology-planning-branch unless the human explicitly redirects the landing branch.
subtasks:
- T001
- T002
- T003
- T004
- T005
- T006
phase: Phase 1 - Create side
history: []
agent_profile: implementer-ivan
authoritative_surface: src/specify_cli/core/mission_creation_target_switch.py
create_intent:
- src/specify_cli/core/mission_creation_target_switch.py
- tests/core/test_mission_creation_target_switch.py
- tests/specify_cli/cli/commands/agent/test_mission_create_implied_switch_7979.py
execution_mode: code_change
owned_files:
- src/specify_cli/core/write_checkout_switch.py
- docs/adr/4.x/2026-11-06-3-topology-is-settled-once-at-first-finalize.md
- src/specify_cli/core/mission_creation_target_switch.py
- src/specify_cli/core/mission_creation_errors.py
- src/specify_cli/cli/commands/agent/mission_create.py
- tests/core/test_mission_creation_target_switch.py
- tests/specify_cli/cli/commands/agent/test_mission_create_implied_switch_7979.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# WP01 – ADR amendment + implied switch at create (#7979)

## Objective

Land the accepted amendment ([adr-amendment.md](../adr-amendment.md)) in ADR `2026-11-06-3`. Then make an explicit-topology create whose target differs from the checked-out branch switch to the target before any write, or refuse with a named code. Design: [plan.md](../plan.md) "Create side".

## Subtasks

- **T001** Append the amendment section; update the header status line and `updated:`.
- **T002** Red-first: write the CLI reproduction (scratch repo, `main` checked out, existing `mission/example`), and watch it fail on the unchanged code (`branch_matches_target: false`, uncommitted scaffold).
- **T003/T004** New module `core/mission_creation_target_switch.py` with `implied_switch_branch(...) -> str | None` (pure) and `switch_to_target(write_root, repository_root, target)` (preflight + `switch_write_checkout`). New errors `TargetBranchMissingError` (`TARGET_BRANCH_MISSING`) and `TargetCheckedOutElsewhereError` (`TARGET_CHECKED_OUT_ELSEWHERE`), both `MissionCreationError` subclasses with `error_code`.
- **T005** In `create_mission`, compute the implied branch before `_rollback_start_branch_on_failure` and pass `start_branch or implied` to it. Run the switch in a new phase that emits `{error_code, error}` and exits 1. Add `checkout_switched` to the success payload, and print the human line.
- **T006** Tests: every explicit topology switches and reports `branch_matches_target: true` (FR-007); the no-switch case; the human line; four refusals (missing, with the remote hint; dirty; occupied; elsewhere), each with byte-identical repository state; a switch onto a protected target (`lanes_with_coord`, and `single_branch --commit-to-target`) keeps today's protected handling; the protected `single_branch` mint and protected `lanes` refusal are unchanged.

## Validation (targeted)

- `pytest tests/core/test_mission_creation_target_switch.py tests/specify_cli/cli/commands/agent/test_mission_create_implied_switch_7979.py`
- `pytest tests/specify_cli/cli/commands/agent/test_mission_create.py tests/specify_cli/cli/commands/agent/test_mission_create_phases.py tests/specify_cli/cli/commands/agent/test_mission_create_golden_cli.py tests/specify_cli/cli/commands/agent/test_mission_create_provisional_topology.py tests/core/test_mission_create_coord_status_seed.py tests/core/test_mission_creation_golden_coord.py tests/core/test_mission_creation_golden_protected.py tests/core/test_mission_creation_golden_refusals.py tests/specify_cli/test_specify_topology_flag.py`
- Explicit-topology create blast radius (A17): `tests/agent/test_agent_feature.py tests/coordination/test_setup_plan_coord_lifecycle_3933.py tests/core/test_mission_create_protected_single_branch.py tests/specify_cli/cli/commands/agent/test_mission_cli_golden_contract.py tests/specify_cli/cli/commands/agent/test_setup_plan_commits_lifecycle_3933.py tests/specify_cli/cli/commands/test_implement_placement_reachability.py tests/specify_cli/coordination/test_coord_clone_writer_5936.py tests/status/test_lane_head_single_branch.py tests/consolidation/test_single_branch_stamp_warnings.py tests/cli/commands/test_retrospect_autocommit_index_sweep.py` and the `tests/integration/` files that create explicit Missions (`test_5939_*`, `test_6715_*`, `test_7793_*`, `test_analysis_freshness_claim_7106.py`, `test_consolidate_canceled_dependency_content_5932.py`, `test_issue_4863_merge_abort_no_state.py`, `test_owned_lifecycle_acceptance_e2e.py`, `test_planning_evidence_window_e2e.py`)
- `ruff check`, `ruff format --check --force-exclude`, `mypy` on changed files
