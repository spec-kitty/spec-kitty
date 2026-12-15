# Mission Specification: RC9 nightly fixture reds

**Mission Branch**: `claude/ub2-rc9-nightly-reds`
**Created**: 2026-12-15
**Status**: Draft
**Input**: Dispatcher brief: "remediate all of them. code grounding squad first, full mission, look for related tickets. establish if the issue is the production code or the test fixtures" (RC9 candidate `origin/main` 0f655dce, nightly runs 49466590868 and 49471291808).

## Context and grounding verdict

The RC9 nightly is red in five suites (issues #8270, #8271, #8276, #8277, #8278). A code-grounding squad reproduced every red on 0f655dce and traced each to its culprit. **Every red is a stale test fixture; no production defect was found.** Two intended product changes caused them:

- **#8241 / PR #8267** (167fcb57, b220ca2d, a551fefb, 04a0e10d, 7c9c1ab6): `consolidate` refuses a Mission whose `meta.json` has no `accepted_at` (`ACCEPTANCE_NOT_RECORDED`), checked first, before the origin gate, the sparse-checkout preflight and the claim. An absent `meta.json` defers to the placement refusal; only an unreadable one fails closed. The shared test wrappers were taught to record acceptance before a fresh `consolidate` (`tests/_meta_write_support.py::accept_before_consolidate`). Nightly-only tests were missed, and the wrapper hook itself breaks tests that snapshot branches before calling `consolidate` or that re-run after `--abort`.
- **#8176 / PR #8188** (b0fca0e2): a write for a Mission folder that no branch records (no `meta.json` anywhere) is refused with `MISSION_METADATA_UNRECORDED`. Four out-of-matrix fixtures build Mission folders without `meta.json`.

| Red | Cause | Verdict |
|-----|-------|---------|
| `tests/specify_cli/upgrade/test_upgrade_single_branch_mission_journey.py::test_the_printed_recovery_gets_a_planning_phase_mission_through_the_gate_to_claiming_a_work_package` | consolidates without accepting | stale fixture |
| `tests/integration/test_consolidate_canceled_planning_wp.py::test_a_dropped_planning_work_package_is_named_and_its_printed_remedy_lands` | consolidates without accepting | stale fixture |
| `tests/migration/test_birth_cutover.py` x4 | consolidates without accepting | stale fixture |
| `tests/integration/test_consolidate_after_abort_5406.py::test_consolidate_after_abort_rematerializes_coordination_worktree` | wrapper records acceptance into a post-abort directory with no `meta.json` (FileNotFoundError) before the CLI rematerializes the coordination worktree | stale fixture helper |
| `tests/integration/test_coord_closeout_recovery_7544.py::test_closeout_accept_late_failure_abort_rerun` | same as above | stale fixture helper |
| `tests/integration/test_coord_closeout_recovery_7544.py::test_closeout_after_kill_in_done_commits` | wrapper's acceptance commit moves the topic branch after the test's snapshot | stale fixture |
| `tests/integration/test_consolidate_upgraded_mission_recovery.py::test_as1_two_lanes_with_worktrees_consolidate[before_upgrade]` | same: acceptance commit after snapshot | stale fixture |
| `tests/integration/test_consolidate_upgraded_mission_recovery.py::test_merge_dry_run_still_forecasts_the_unattributable_mission_branch_commit` | same: acceptance commit after snapshot | stale fixture |
| BDD `Consolidating under sparse-checkout is refused and moves no branch` | Mission never accepted; acceptance-first order is intended (7c9c1ab6) | stale scenario |
| BDD `A Mission whose work package was rejected after approval is refused at consolidation` | Mission never accepted; `accept` needs approved WPs, so acceptance must precede the rejection | stale scenario |
| `tests/specify_cli/test_cli/test_map_requirements.py::TestFinalizeTasksWithFrontmatterRefs` x2 | Mission folder without `meta.json` | stale fixture (pre-existing) |
| `tests/specify_cli/test_analysis_report.py` x2 | Mission folder without `meta.json` | stale fixture (pre-existing) |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - The RC9 nightly tells the truth again (Priority: P1)

As the release operator, I want the nightly suites to be red only for real defects, so that "red CI == no release" judges RC9 on its merits.

**Why this priority**: RC9 cannot ship while five nightly suites are red.

**Independent Test**: Run each named test file (and the two BDD scenarios) on the branch; each passes with its original assertions.

**Acceptance Scenarios**:

1. **Given** a nightly-only test that consolidates a Mission ready to land, **When** the fixture records acceptance the way `spec-kitty accept` does, **Then** the test reaches and asserts the behaviour it was written for.
2. **Given** a test that snapshots branch tips before a refused `consolidate`, **When** acceptance is recorded while the fixture is built, **Then** "no branch moved" compares against a snapshot that already contains the acceptance commit.
3. **Given** a re-run of `consolidate` after `--abort` on a coordination Mission already accepted, **When** the shared wrapper finds no `meta.json` at the record directory, **Then** it leaves acceptance to the fixture and the CLI rematerializes the coordination surface itself.

### User Story 2 - Fixtures model real Missions (Priority: P2)

As a maintainer, I want fixtures that create Mission folders to carry a `meta.json`, because a real `agent mission create` always writes one.

**Acceptance Scenarios**:

1. **Given** the `finalize-tasks` and `record-analysis` fixtures, **When** they write a `meta.json`, **Then** the tests assert requirement mapping, dirty-worktree refusal and protected-branch materialization as before.

### Edge Cases

- A wrapper call on a fixture whose `meta.json` is absent must not mask a fixture that forgot to record acceptance: the CLI still refuses with `ACCEPTANCE_NOT_RECORDED` or the placement refusal, so the test still fails loudly.
- The rejected-after-approval scenario must keep asserting the consolidation refusal (#4941), not an `accept` refusal.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | Accept before consolidate in nightly-only acceptance reds | As the release operator, I want the upgrade journey, canceled-planning and birth-cutover tests to record acceptance before consolidating so that they assert their own behaviour. | High | Open | [ratchet] | no — each test is red on 0f655dce without it |
| FR-002 | Wrapper defers when meta.json is absent | As a maintainer, I want `accept_before_consolidate` to skip when the record directory has no `meta.json`, mirroring the production defer rule, so that post-abort re-runs reach the CLI. | High | Open | [ratchet] | no — two tests raise FileNotFoundError without it |
| FR-003 | Record acceptance before the pre-run snapshot | As a maintainer, I want snapshot-comparing tests to record acceptance while building the fixture so that "no branch moved" compares like with like. | High | Open | [ratchet] | no — three tests compare a moved tip without it |
| FR-004 | BDD scenarios accept the Mission | As the release operator, I want the sparse-checkout and rejected-after-approval scenarios to accept the Mission so that the refusal they assert is the one reached. | High | Open | [ratchet] | no — both scenarios fail with ACCEPTANCE_NOT_RECORDED without it |
| FR-005 | Mission folders in fixtures carry meta.json | As a maintainer, I want the map-requirements and analysis-report fixtures to write a `meta.json` so that they model a created Mission. | Medium | Open | [ratchet] | no — four tests are refused MISSION_METADATA_UNRECORDED without it |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | Assertion meaning preserved | 0 assertions removed or weakened across the touched tests | Reliability | High | Open |
| NFR-002 | Targeted verification | Every touched test file passes locally (100% of its collected tests) before the PR leaves draft | Reliability | High | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | No production change | No file under `src/` changes; no gate, allowlist or CI configuration changes | Technical | High | Open |
| C-002 | Shared helpers first | Acceptance is recorded through `tests/_meta_write_support.py` helpers, not per-test copies | Technical | High | Open |
| C-003 | No wide suites | Only the affected test files and the two BDD scenarios run locally | Technical | Medium | Open |

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: All 16 pytest reds and 2 BDD scenarios listed above pass on the branch with unchanged assertions — [ratchet] · no-op passable: no
- **SC-002**: The next nightly on main after merge shows none of these reds in issues #8270, #8271, #8276, #8277, #8278 — [ratchet] · no-op passable: no

## Assumptions

- The refusal order (acceptance first) and the `meta.json` reader are intended product behaviour, per the #8241 commit messages and `docs/guides/how-to/missions/merge-mission.md`; no ADR states the order.
