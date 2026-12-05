---
work_package_id: WP03
title: Planning lane follows the holder
dependencies:
- WP02
requirement_refs:
- FR-012
- NFR-004
planning_base_branch: issue-7979-7980-explicit-topology-planning-branch
merge_target_branch: issue-7979-7980-explicit-topology-planning-branch
branch_strategy: Planning artifacts for this mission were generated on issue-7979-7980-explicit-topology-planning-branch. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into issue-7979-7980-explicit-topology-planning-branch unless the human explicitly redirects the landing branch.
subtasks:
- T013
- T014
- T015
phase: Phase 3 - Planning lane
history: []
agent_profile: implementer-ivan
authoritative_surface: src/specify_cli/coordination/planning_commit.py
create_intent:
- tests/integration/test_explicit_mission_planning_lane_holder.py
execution_mode: code_change
owned_files:
- tests/consolidation/test_wp_evidence_planning_window.py
- src/specify_cli/coordination/planning_commit.py
- src/specify_cli/workspace/context.py
- tests/integration/test_explicit_mission_planning_lane_holder.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# WP03 – Planning lane follows the holder

## Objective

Operator ruling 2026-12-04 (Decision Moment `01M9072XQSQNHTR11PVRRYKBBE`): a covered explicit Mission's planning lane workspace follows the checkout holding its planning branch (`target_branch`), exactly as a default Mission's follows its Mission branch (#7860). Design: [plan.md](../plan.md), "The planning lane workspace".

## Subtasks

- **T013** Red-first through `agent action implement <planning WP>` with the root on `main` and the planning branch held by another checkout.
- **T014** In `planning_lane_target`, when `ref.follows_holder`: use `primary_partition_checkout`, else the root when it holds the branch, else raise `PlanningCheckoutMissing` with the explicit-target wording. `_planning_workspace` uses the target under `MISSION_BRANCH_CHECKOUT_KIND`.
- **T015** Tests (see tasks.md).

## Validation (targeted)

- The new test file, plus `tests/specify_cli/coordination/test_planning_commit.py tests/mission_runtime/test_planning_write_ref.py tests/integration/test_default_mission_implement_claim.py tests/integration/test_planning_evidence_window_e2e.py tests/lanes/test_planning_claim_base.py` and `tests/specify_cli/workspace/` (the context resolver tests)
- `ruff`, `ruff format --check --force-exclude`, `mypy` on changed files
