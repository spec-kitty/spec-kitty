---
work_package_id: WP02
title: BDD scenarios accept the Mission
dependencies: []
requirement_refs:
- FR-004
planning_base_branch: claude/ub2-rc9-nightly-reds
merge_target_branch: claude/ub2-rc9-nightly-reds
branch_strategy: Planning artifacts for this mission were generated on claude/ub2-rc9-nightly-reds. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into claude/ub2-rc9-nightly-reds unless the human explicitly redirects the landing branch.
subtasks:
- T006
- T007
- T008
phase: Phase 1 - Fixture repair
history:
- at: '2026-12-15T07:00:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: implementer-ivan
authoritative_surface: tests/scenarios/
create_intent: []
execution_mode: code_change
owned_files:
- tests/scenarios/consolidate/sparse-checkout.feature
- tests/scenarios/status/event-traceability.feature
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP02 – BDD scenarios accept the Mission

## Objective

The two acceptance-jvm scenarios reach the refusal they assert, with the Mission accepted as a ready-to-land Mission would be.

## Subtasks

- **T006** `sparse-checkout.feature` "Consolidating under sparse-checkout is refused and moves no branch": arrange an approved work package and `the mission "<x>" has been accepted` (existing `ArrangeSteps` steps); keep the When/Then.
- **T007** `event-traceability.feature` "A Mission whose work package was rejected after approval is refused at consolidation": insert `And the mission "demo" has been accepted` between the approval and the rejection (accept refuses a non-approved WP). The Then still asserts the consolidation refusal (#4941).
- **T008** Run the two scenarios with the cucumber name filter.

## Definition of Done

Both scenarios pass; no step definition changes unless a needed step is missing.
