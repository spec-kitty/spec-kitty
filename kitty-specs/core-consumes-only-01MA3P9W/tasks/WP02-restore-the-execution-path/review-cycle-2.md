---
affected_files: []
cycle_number: 2
mission_slug: core-consumes-only-01MA3P9W
reproduction_command:
reviewed_at: '2026-12-19T07:26:43Z'
reviewer_agent: claude::reviewer-renata
wp_id: WP02
---

# WP02 review, cycle 2: changes requested (reviewer-renata)

**Range:** 40a356c1..0d811401. This cycle covers commits ef295285, 0a7c8ab3, ddeb2193, 399dd7f9 and 0d811401. Tests ran in the lane `.venv`.

## Cycle-1 issues: all resolved
- **Issue 1:** resolved.
  - My reproduction run now shows no failure caused by an unrecorded definition or a stale signature. Before the rework it showed 151.
  - The test that proves the owned run reads the definition from P passes: `test_owned_next_runtime.py::TestRecordedDefinitionIsReadFromP` reads from P and refuses with P's path when only R holds the definition.
- **Issue 2:** resolved. `_substantive.py` takes the template named by the recorded definition (`spec_template()`), imports no charter code and reads no pack.
- **Issue 3:** resolved. `runtime/migrate.py` no longer calls the package door, the report carries a notice, and a test with a positive control covers it. The handoffs to WP03 and WP04 are recorded.
- **Issue 4:** resolved. Acceptance refuses an unreadable definition with the runtime's `MISSION_DEFINITION_*` code, and all three of read, absent and unreadable are tested.
- **noqa comments:** every new `# noqa` now carries an inline reason.

## Round-7 rulings: honoured
- `research` scaffolds only the templates the recorded definition supplies and names each one it lacks. There is no silent no-op, and each rewritten test has a control.
- The retrospective opt-out test is retired with the ruling given as its reason.

## Retirements
- I checked all 32 new entries, and each has a reason.
- Each coverage claim I followed up names a test that exists (`test_setup_plan_scaffolds_from_the_recorded_definition`, `test_missing_artifact_blocks_advancement_with_structured_error`, `TestRecordedDefinitionIsReadFromP`, `test_analysis_report_transaction`).
- Note: `test_documentation_negative_unfilled_scaffold` drops a negative case only because the pinned Open Packs revision has no documentation type. A test-local documentation definition could have kept it. This does not block.

## Reproduction run
Command: `pytest tests/next tests/runtime tests/specify_cli/next tests/integration tests/core tests/dossier tests/agent tests/cli -n 8 --dist loadfile`

Result: 271 failed, 6484 passed, 181 errors.

| Cause | Count | Owner |
|---|---|---|
| Migration discovery and `init` (includes the review-range `FileExistsError` cascade after an `init` failure) | 239 + 32 | WP04 |
| CLI app build: charter command, doctor, invocation, `design/context` (includes the orchestrator-api subprocess in `test_primary_landing_through_orchestrator_api`) | about 146 | WP03 |
| Command and skill template source | about 27 | WP03 |
| charter command tests | 3 | WP03 |
| Repaired below | 2 | WP02 |

## Issue A (MEDIUM): two tests still guarding operator-content preservation are left red by WP02's template-manager change
These tests guard the P0 #4931 and #4759 preservation fixes. They fail deterministically, they call `template/manager.py` directly, and they involve neither migrations nor `init`.

1. `tests/cli/test_init_templates_preservation.py::test_package_full_copy_backs_up_pre_existing_operator_templates`
   - Its fake package lays files out at `templates/`.
   - `copy_specify_base_from_package` now reads `assets/templates` (FR-018), so nothing is copied, nothing is backed up, and the test asserts `[]`.
   - Fix: re-point the fixture to `assets/templates` and keep the guarantee that operator templates are backed up or preserved.
2. `tests/cli/test_init_backup_then_proceed.py::test_copy_specify_base_from_local_preserves_existing_missions_and_memory`
   - It still asserts that `packs/built-in/missions` is copied into `.kittify/missions`. WP02 removed that copy (no Mission Type is seeded).
   - Fix: keep the memory-preservation assertion and the assertion that operator `missions/` content survives (it should now simply be left alone). Drop the fresh-missions-copy assertion, and record a partial retirement with its reason.

`template/**` is in WP02's own T007 list and `tests/cli/**` is in its T009 list, so these belong to WP02. The implementer's statement that none of the remaining reds are WP02's is therefore off by these two.

I missed both in cycle 1. They were in my failure list but I did not cite them.

## Issue B (LOW): a mypy error on a line WP02 wrote
- `src/runtime/next/prompt_builder.py:462` (written in 2d1fa015) returns `Any` from a function declared to return `str | None` (`no-any-return`).
- The project rule is that new code passes mypy with zero issues.
- Fix: type the `render(...)` result, for example with a typed local. Do not add a suppression.

Everything else is ready. ruff, `ruff format --check --force-exclude`, attribution and model identifiers are all clean on the 47 files the cycle-2 commits touch. The remaining mypy errors in `migrate_cmd.py` belong to WP04's imports.
