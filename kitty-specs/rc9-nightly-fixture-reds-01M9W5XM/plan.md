# Implementation Plan: RC9 nightly fixture reds

**Branch**: `claude/ub2-rc9-nightly-reds` | **Date**: 2026-12-15 | **Spec**: [spec.md](spec.md)
**Input**: Mission specification from `kitty-specs/rc9-nightly-fixture-reds-01M9W5XM/spec.md`

## Summary

Every RC9 nightly red is a stale test fixture (see the spec's grounding table). Bring the fixtures in line with two intended product rules: `consolidate` refuses an unaccepted Mission first (#8241), and a write for a Mission with no `meta.json` is refused (#8176). No production code changes.

## Technical Context

**Language/Version**: Python 3.11+ (pytest), Java 25 + Gradle (acceptance-jvm Cucumber scenarios)
**Primary Dependencies**: `tests/_meta_write_support.py` (`record_fixture_acceptance`, `accept_before_consolidate`); acceptance-jvm `ArrangeSteps` step `the mission "<x>" has been accepted`
**Storage**: N/A
**Testing**: run each touched test file and the two BDD scenarios only (C-003)
**Target Platform**: CI nightly (Linux, macOS, Windows for BDD)
**Project Type**: single
**Performance Goals**: N/A
**Constraints**: no `src/` change, no gate change (C-001); assertions unchanged (NFR-001)
**Scale/Scope**: 9 pytest files, 1 shared helper, 2 feature files

## Charter Check

- Single canonical authority: acceptance is recorded through the one shared helper (C-002), never a per-test JSON write where `record_acceptance` can run.
- Standing Order #4 (judge the test, not git-blame): each red was reproduced on 0f655dce and its verdict grounded against the #8241 / #8176 commit messages; the defect each fixture models is unchanged.
- Purpose before proxy: no test is added; no assertion is weakened.
- No full heavy suites: targeted files only.

Pass.

## Project Structure

### Documentation (this mission)

```
kitty-specs/rc9-nightly-fixture-reds-01M9W5XM/
├── spec.md
├── plan.md
├── tasks.md
└── tasks/
```

### Source Code (repository root)

```
tests/_meta_write_support.py
tests/specify_cli/upgrade/test_upgrade_single_branch_mission_journey.py
tests/integration/test_consolidate_canceled_planning_wp.py
tests/migration/test_birth_cutover.py
tests/integration/test_coord_closeout_recovery_7544.py
tests/integration/test_consolidate_upgraded_mission_recovery.py
tests/specify_cli/test_cli/test_map_requirements.py
tests/specify_cli/test_analysis_report.py
acceptance-jvm/src/test/resources/... (sparse-checkout.feature, event-traceability.feature)
```

**Structure Decision**: test-only changes in place.

## Complexity Tracking

None.

## Implementation Concern Map

### IC-01 — Acceptance before consolidate (pytest)

- **Purpose**: tests that consolidate a ready Mission record acceptance at fixture-build time, before any branch snapshot.
- **Relevant requirements**: FR-001, FR-002, FR-003
- **Affected surfaces**: `tests/_meta_write_support.py::accept_before_consolidate` (skip when the record directory has no `meta.json`, mirroring `preflight_acceptance.py`'s defer rule); journey test (a real `spec-kitty accept` step where it passes, as a journey should); canceled-planning test and `_run_real_merge` (`record_fixture_acceptance`); `_build`-adjacent call in `test_closeout_after_kill_in_done_commits`; `_broken_project` and `_mission_branch_upgrade_project`.
- **Sequencing/depends-on**: none
- **Risks**: the wrapper guard must not hide a fixture that forgot acceptance; it does not, because the CLI still refuses (`ACCEPTANCE_NOT_RECORDED` or the placement refusal). Recording acceptance in shared fixture builders changes the snapshot of sibling tests consistently (they already received the same commit from the wrapper, just later).

### IC-02 — Mission folders carry meta.json (pytest, pre-existing)

- **Purpose**: the map-requirements and analysis-report fixtures model a created Mission.
- **Relevant requirements**: FR-005
- **Affected surfaces**: `test_map_requirements.py::TestFinalizeTasksWithFrontmatterRefs`, the two `test_analysis_report.py` tests.
- **Sequencing/depends-on**: none
- **Risks**: the dirty-worktree test must keep `spec.md` as its only dirt, so `meta.json` is committed with the initial project commit.

### IC-03 — BDD scenarios accept the Mission

- **Purpose**: the two scenarios reach the refusal they assert.
- **Relevant requirements**: FR-004
- **Affected surfaces**: `sparse-checkout.feature` (approved WP + accepted), `event-traceability.feature` (accept between approval and rejection).
- **Sequencing/depends-on**: none
- **Risks**: the rejected-after-approval scenario must still assert the consolidation refusal (#4941), not an `accept` refusal.
