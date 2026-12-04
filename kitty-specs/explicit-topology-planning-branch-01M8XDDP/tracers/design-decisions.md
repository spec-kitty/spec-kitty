# Design decisions

- Reuse `switch_write_checkout` (one switch authority) rather than `_switch_to_start_branch`, which creates missing branches and checks no dirtiness.
- Reuse `PlanningCheckoutMissing` with an explicit-target wording instead of a new code (C-005).
- The explicit read rule stops at landing, like FR-061, to protect merged history (R-3).
- Planning branch discovered from the coordination branch's MissionCreated event, confirmed by the target ref's own meta.json.
