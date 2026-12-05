# Design decisions

- Reuse `switch_write_checkout` (one switch authority) rather than `_switch_to_start_branch`, which creates missing branches and checks no dirtiness.
- Reuse `PlanningCheckoutMissing` with an explicit-target wording instead of a new code (C-005).
- The explicit read rule stops at landing, like FR-061, to protect merged history (R-3).
- Planning branch discovered from the coordination branch's MissionCreated event, confirmed by the target ref's own meta.json.
- 2026-12-04: analysis report 1 (blocked, 5 high) found the read-side raise would reach ~50 callers; resolved by raising subclasses of the two error types those callers already handle (MissionMetaReadError at the seam, MissionNotFoundError at the lookup) rather than a new type.
- 2026-12-04: no rename of default_mission_topic_dir, to keep docstrings in unowned files accurate; new logic goes into missions/planning_branch_holder.py (tidy-first by placement).
- Recorded residuals (follow-ups): explicit `coord` read side (ruled out of scope); planning-lane workspace when the root is moved off the target.
- 2026-12-04 (WP03, operator ruling `01M9072XQSQNHTR11PVRRYKBBE`): the planning-lane workspace now follows the holder, so the earlier "planning-lane workspace when the root is moved off the target" residual is closed in this Mission.
- 2026-12-04 (WP03 review, low, deferred): `lanes/for_review_gate.py` and `cli/commands/agent/tasks_move_task.py` still word an explicit Mission's target as "the Mission branch" in two messages (no longer "the coordination branch"); `mission_branch_label` tells default from explicit by the `kitty/mission-` prefix (an explicit Mission targeting a `kitty/mission-*` branch gets the default wording); `test_wp_evidence_planning_window.py` lost its explicit `lanes_with_coord` unheld shape in the re-pin and could regain one.

## Follow-up issue text (for the operator to file): explicit `coord` read side

> **Explicit `coord` Missions: PRIMARY reads do not follow the planning branch.** ADR 2026-11-06-3 Amendment 2026-12-03 makes the PRIMARY partition of an explicit `lanes_with_coord` Mission that has not landed follow the checkout holding its `target_branch` (#7980). The operator ruling of 2026-12-03 scoped the read side to `lanes_with_coord`; an explicit `coord` Mission created off its target (now switched at create, #7979) keeps today's root-composed placement, so moving the root off the target after create still yields "has no tasks directory". Decide whether `coord` joins `explicit_planning_rule_applies` (`mission_runtime/resolution.py`, one predicate) and, if so, extend the WP02 tests to it.
