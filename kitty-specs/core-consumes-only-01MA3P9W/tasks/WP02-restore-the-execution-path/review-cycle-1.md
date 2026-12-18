---
affected_files: []
cycle_number: 1
mission_slug: core-consumes-only-01MA3P9W
reproduction_command:
reviewed_at: '2026-12-18T15:30:57Z'
reviewer_agent: claude::reviewer-renata
wp_id: WP02
---

# WP02 review, cycle 1: changes requested (reviewer-renata)

Range reviewed: 40a356c1..de2c2e9b, the lane-a work at de2c2e9b. Tests were run with the lane `.venv`.

## What holds
- All of the coordinator's and Operator's rulings are honoured:
  - `runtime/resolver.py` resolves only from the recorded definition and project-local files.
  - `runtime/bootstrap.py` is deleted, and its tests are retired with reasons.
  - `config --show-origin` reports, per template, the recorded-definition path or the project-local file (`tests/runtime/test_template_origins.py`).
  - Behaviour keyed on `software-dev` is left for WP07.
  - The HiC marker is dropped.
  - Acceptance never drops path conventions silently: it prints a notice instead.
  - Review readiness refuses an unrecorded Mission with `MISSION_DEFINITION_NOT_FOUND` and the `mission-type record` remedy. The refusal test is paired with a positive control in `tests/agent/test_review_validation_unit.py`.
- T010 (`tests/next/test_recorded_definition_only.py`) passes.
- The journey test fails at `spec-kitty init`, which is WP04 work. That is expected.
- All 109 WP02 entries in `removed_tests.json` carry a reason. I sampled the bootstrap, engine, resolver, parity and invocation-context entries, and none retires a test of surviving behaviour without that behaviour being covered elsewhere.
- ruff and `ruff format --check --force-exclude` are clean on all 185 touched `.py` files.
- No new mypy error in WP02's own lines: the remaining errors I sampled sit in pre-existing lines or in WP03/WP04 imports.
- Commit attribution is correct and the commits carry no model identifiers.

## Issue 1 (HIGH): the T009 triage of `tests/integration/**` is incomplete; about 150 reds there come from WP02's own changes
These failures do not come from WP03 or WP04 work. They come from this WP's changes, in directories T009 lists. They are reproducible with:
`pytest tests/integration tests/next tests/runtime tests/specify_cli/next tests/core tests/dossier tests/agent tests/cli -n 8 --dist loadfile`

- **97 failures: Mission fixtures record or supply no definition** (`MissionDefinitionNotFoundError` or `QUERY_MODE_VALIDATION_FAILED`). Examples:
  - The `owned-fixture` Missions in `test_owned_next_runtime` (8), `test_owned_lifecycle_acceptance_next` (24), `_review` (7) and `_e2e` (5).
  - `make_default_mission` in `tests/specify_cli/cli/commands/agent/test_finalize_topology_settlement.py`, used by `test_default_mission_*`.
  - `review/test_approve_without_force`, `test_lane_cleanup_landing_proof_7747`, `coord-topo-fixture`, `flat-review`.
  - These fixtures should use the shared definition-supplying fixture (T008) or record the pinned definition.
- **48 failures: fixtures still monkeypatch the removed `specify_cli.runtime.resolver.get_kittify_home`.** These are `tests/integration/test_owned_analysis_recording.py` (36) and the `repo` fixture of `tests/specify_cli/cli/commands/agent/test_analysis_report_transaction.py`, used by `test_analysis_template_mirrors` (12).
- **6 failures: call sites of signatures WP02 changed are stale.**
  - `_wp_iteration_action_and_state(..., "software-dev", ...)` in `test_explicit_checkout_commands.py:241` and `test_owned_next_runtime.py:477/668`.
  - `_build_wp_prompt(feature_dir=...)` in `test_mission_type_profile_live_wiring.py:155`.
  - `runtime_bridge._composition` in `test_explicit_checkout_commands.py:286`.
- **Consequence:** dc22a4b5 resolves the definition home through the owned checkout, but no passing test covers it. The owned-checkout suites that would prove it are red for the reasons above.
- **Fix:** repair each test against its guarantee, or retire it with a reason. Then show at least one owned-checkout `next`/query test green that reads the definition from P's copy.
- The evidence note's test table did not include `tests/integration`. Please add the run, with its counts.

## Issue 2 (MEDIUM): the research spec check still imports the deleted package and reads a built-in pack template
- In `src/specify_cli/missions/_substantive.py:205`, `_has_substantive_research_spec` does `from charter.missions import MissionTemplateRepository`. It then reads `default_missions_root()/research/templates/research-spec-template.md`.
- Reproduced: `is_substantive(<spec>, "spec", mission_type="research")` raises `ModuleNotFoundError: No module named 'charter'`.
- That function is reached from `agent mission setup-plan` (`mission_setup_plan.py:422`), `check-prerequisites` (`mission_check_prerequisites.py:437`) and `design/validation.py:140`. Every research Mission crashes at those points.
- WP02 edited this file in 2d1fa015 but missed this lazy import.
- **Fix:** take the template from the Mission's recorded definition (`mission-type/templates/`), or drop the comparison against template lines if the definition carries no template. Do not read any pack.
- Add a test that runs a research Mission with a recorded definition through `is_substantive`.

## Issue 3 (LOW): `get_package_asset_root` was not retired; the DoD item "callers repointed" is only partly met
- Callers remain in four places:
  - `src/specify_cli/runtime/migrate.py:384`. This is WP02 scope (`specify_cli/runtime/**`). It catches the refusal and runs on with `package_root=None`, so the comparison target disappears without any message.
  - `runtime/agent_commands.py:200` (WP03).
  - Two rc8 migrations (WP04).
- The `kernel/paths.py` comment says WP02 retires the door together with its callers.
- **Fix:** either repoint or retire the `runtime/migrate.py` use, and state what the migrate report does without a package target; or record the handoff explicitly (which WP, and why) in the WP history and in the kernel comment.

## Issue 4 (LOW): acceptance reads an unreadable definition as an absent one
- `acceptance/recorded_conventions.recorded_mission` turns a `MissionDefinitionError` into `None`. Acceptance then prints "the Mission recorded no mission-type definition" and skips the path-convention check.
- The runtime refuses an unreadable definition, and review readiness now refuses an unrecorded one.
- **Fix:** refuse with the runtime's code, or at least print a separate "definition unreadable" notice. Do not misstate the cause.

## Notes (not blocking; for the coordinator)
- `analysis_report.py` still keys report staleness on `charter.yaml`/`charter.md`. This is a question for WP08 (T046) and the coordinator; it is not a WP02 defect.
- The "no governance alignment checked" line for `analyze` is left to WP08 T046, which owns it.
- The runtime workflow registry (`_internal_runtime/workflow_registry.py`) still names the deleted built-in tier and has no caller left. This is for WP05's census.
- The new lazy imports carry `# noqa: PLC0415` with no inline rationale. This follows the house convention; adding a one-word reason would make each suppression traceable.
