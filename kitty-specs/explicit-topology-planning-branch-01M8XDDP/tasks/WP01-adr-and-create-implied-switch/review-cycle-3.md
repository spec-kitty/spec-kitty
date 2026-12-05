---
affected_files: []
cycle_number: 3
mission_slug: explicit-topology-planning-branch-01M8XDDP
reproduction_command:
reviewed_at: '2026-12-04T11:52:27Z'
reviewer_agent: claude::implementer-ivan
wp_id: WP01
---

# WP01 reopened: dead-symbol gate (found by WP02's blast radius)

`tests/architectural/test_no_dead_symbols.py::test_no_public_symbol_in_all_is_unimported` flags
`specify_cli.core.create_target_switch::TargetBranchMissingError` and
`::TargetCheckedOutElsewhereError`: they are in `__all__` but no other src module imports them
(the CLI catches `MissionCreationError`). Fix per the gate's option 2: drop them from `__all__`
(they stay in the module, raised internally; tests import them directly).
