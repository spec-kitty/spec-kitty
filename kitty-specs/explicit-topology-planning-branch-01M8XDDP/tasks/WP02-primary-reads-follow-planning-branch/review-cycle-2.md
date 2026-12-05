---
affected_files: []
cycle_number: 2
mission_slug: explicit-topology-planning-branch-01M8XDDP
reproduction_command:
reviewed_at: '2026-12-04T12:28:36Z'
reviewer_agent: claude::reviewer-rhea
wp_id: WP02
---

# WP02 review (cycle 2): changes requested, one narrow defect — reviewer claude::reviewer-rhea

Cycle 1 is resolved:
- A planning branch that does not exist now refuses with `PLANNING_CHECKOUT_MISSING`, with reason "it does not exist in this repository". This was verified at the lookup.
- The selector, budget, corrupt-holder, neighbour-isolation, `placement_seam`, status-door and `spec-commit` tests are all present.
- The selector test is non-vacuous: hard-coding `MISSION_NOT_FOUND` in `selector_resolution` makes it fail.
- The `__all__` comments are restored, and `cast` has replaced the suppressions.
- Gates: the 10 targeted files give 175 passed and 1 skipped; ruff and format are clean; mypy reports only the pre-existing `analysis_report.py:291`.

## MEDIUM: a target-branch mismatch now resolves as "No mission found" instead of refusing (FR-009, FR-010, NFR-002)

The cycle-2 `_confirms` change returns `None` (NOT_COVERED) whenever the Mission's own copy does not yield exactly *branch*. That also covers a copy that **is** explicit `lanes_with_coord` but whose `target_branch` differs from the `MissionCreated` event's. `meta.target_branch` can be rewritten after create (finalize branch contract, `mission_branch_context`), so this is reachable.

FR-009 says the confirmation requires the same `mission_id`, explicit `lanes_with_coord` and the same `target_branch`, and that a failed confirmation refuses. NFR-002 says no path falls back for a covered Mission. Cycle 1 refused this case; cycle 2 drops it to an ordinary miss.

Reproduction: an event naming `mission/x`, with a committed copy on `mission/x` whose meta says `target_branch: mission/y`, and no root copy.
- Unheld: `explicit_planning_verdict` returns `NOT_COVERED`, and `resolve_mission("01ABCDEF")` raises a plain `MissionNotFoundError`: "No mission found for handle ...".
- Held (a worktree on `mission/x`): the same result.

FR-010 explicitly forbids "No mission found".

Fix (small):
- In `_confirms`, return `None` only when the copy is this Mission's and the rule does not cover it at all. That is, `explicit_planning_rule_applies(...)` is false for its topology and source: a default or explicit `coord` Mission.
- Return `False` when the copy is covered but names a different target, so the result is UNHELD with the "does not confirm" reason.
- Add one test for each of the held and unheld mismatches. Keep the existing default/`coord` ordinary-miss test.

## Nits (non-blocking)

- The `GitCommandError` catch in `root_less_match` is now defence in depth: `_committed_meta` already catches it, and removing the catch breaks no test. That is fine to keep.
- `_checkout_root_of` (a holder nested under the repository root) is accepted as a recorded residual, given the re-keying risk to in-flight default Missions.
- FR-013 `next --json` reports through the global envelope (message prefix and `kind`), not an `error_code` field. Consider recording this as an accepted interpretation in the mission's FR notes.
