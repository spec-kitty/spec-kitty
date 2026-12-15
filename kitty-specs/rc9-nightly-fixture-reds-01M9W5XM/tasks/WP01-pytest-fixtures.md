---
work_package_id: WP01
title: Pytest fixtures meet the acceptance and Mission-metadata refusals
dependencies: []
requirement_refs:
- FR-001
- FR-002
- FR-003
- FR-005
planning_base_branch: claude/ub2-rc9-nightly-reds
merge_target_branch: claude/ub2-rc9-nightly-reds
branch_strategy: Planning artifacts for this mission were generated on claude/ub2-rc9-nightly-reds. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into claude/ub2-rc9-nightly-reds unless the human explicitly redirects the landing branch.
subtasks:
- T001
- T002
- T003
- T004
- T005
phase: Phase 1 - Fixture repair
history:
- at: '2026-12-15T07:00:00Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: implementer-ivan
authoritative_surface: tests/
create_intent: []
execution_mode: code_change
owned_files:
- tests/_meta_write_support.py
- tests/specify_cli/upgrade/test_upgrade_single_branch_mission_journey.py
- tests/integration/test_consolidate_canceled_planning_wp.py
- tests/migration/test_birth_cutover.py
- tests/integration/test_coord_closeout_recovery_7544.py
- tests/integration/test_consolidate_upgraded_mission_recovery.py
- tests/specify_cli/test_cli/test_map_requirements.py
- tests/specify_cli/test_analysis_report.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP01 – Pytest fixtures meet the acceptance and Mission-metadata refusals

## Objective

Repair the 15 stale nightly pytest fixtures listed in the spec's grounding table, preserving every assertion.

## Subtasks

- **T001** `tests/_meta_write_support.py::accept_before_consolidate`: return without recording when `accept_record_dir(repo, slug)/"meta.json"` does not exist (mirrors `preflight_acceptance.py`'s absent-meta defer rule). `record_fixture_acceptance` called directly stays strict. Fixes the two post-abort re-runs (5406, 7544 accept-late-failure).
- **T002** Record acceptance before `consolidate` in: the upgrade journey test (a real `spec-kitty accept --mission <slug>` step if it passes, else `record_fixture_acceptance`); the canceled-planning test (after `_commit_bookkeeping`); `test_birth_cutover._run_real_merge`.
- **T003** Record acceptance before the pre-run snapshot: in `test_closeout_after_kill_in_done_commits` after `_build` (not inside `_build`: the accept-late-failure test runs the real `accept`); at the end of `_broken_project` and `_mission_branch_upgrade_project`.
- **T004** Write a `meta.json` (slug, ULID `mission_id`, `target_branch`, `friendly_name`) in `TestFinalizeTasksWithFrontmatterRefs` and the two `test_analysis_report.py` tests (committed with the initial project commit in the latter).
- **T005** Run each touched file only.

## Definition of Done

All tests in the touched files pass; no assertion removed or weakened; no `src/` change.
