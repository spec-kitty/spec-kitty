# Design decisions

- Reuse `switch_write_checkout` (one switch authority) rather than `_switch_to_start_branch`, which creates missing branches and checks no dirtiness.
- Reuse `PlanningCheckoutMissing` with an explicit-target wording instead of a new code (C-005).
- The explicit read rule stops at landing, like FR-061, to protect merged history (R-3).
- Planning branch discovered from the coordination branch's MissionCreated event, confirmed by the target ref's own meta.json.
- 2026-12-04: analysis report 1 (blocked, 5 high) found the read-side raise would reach ~50 callers; resolved by raising subclasses of the two error types those callers already handle (MissionMetaReadError at the seam, MissionNotFoundError at the lookup) rather than a new type.
- 2026-12-04: no rename of default_mission_topic_dir, to keep docstrings in unowned files accurate; new logic goes into missions/planning_branch_holder.py (tidy-first by placement).
- Recorded residuals (follow-ups): explicit `coord` read side (ruled out of scope); planning-lane workspace when the root is moved off the target.
