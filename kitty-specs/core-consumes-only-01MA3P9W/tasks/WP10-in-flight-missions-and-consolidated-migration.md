---
work_package_id: WP10
title: 'In-flight Missions, the upgrade notice and the consolidated migration'
dependencies:
- WP06
- WP09
requirement_refs:
- FR-006
- FR-008
- FR-009
- FR-010
- FR-011
- NFR-003
- SC-006
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T037
- T038
- T039
- T044
phase: Phase 2 - Replacement
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/upgrade/
create_intent:
- src/specify_cli/upgrade/in_flight.py
- src/specify_cli/upgrade/incumbent_notice.py
- src/specify_cli/upgrade/migrations/m_4_0_0_remove_pack_rendered_commands.py
- tests/specify_cli/upgrade/test_consolidated_migration.py
- src/specify_cli/cli/commands/mission_type_record.py
- tests/specify_cli/upgrade/test_in_flight.py
- tests/specify_cli/upgrade/test_incumbent_notice.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/upgrade/in_flight.py
- src/specify_cli/upgrade/incumbent_notice.py
- src/specify_cli/upgrade/migrations/m_4_0_0_remove_pack_rendered_commands.py
- src/specify_cli/cli/commands/mission_type_record.py
- tests/specify_cli/upgrade/test_in_flight.py
- tests/specify_cli/upgrade/test_incumbent_notice.py
- tests/specify_cli/upgrade/test_consolidated_migration.py
- pyproject.toml
- uv.lock
- src/specify_cli/cli/commands/upgrade.py
- src/specify_cli/upgrade/migrations/order_manifest.txt
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP10 – In-flight Missions, the upgrade notice and the consolidated migration

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `python-pedro`
- **Role**: `implementer`
- **Agent/tool**: `claude`

Then load the action context yourself: `spec-kitty charter context --action implement --profile python-pedro`. Read the referenced sources directly; this prompt points at them, it does not reproduce them.

---

## ⚠️ IMPORTANT: Review Feedback

- **Has review feedback?** Check the `review_ref` field in the event log (`spec-kitty agent tasks status`).
- Address every feedback item before your work is complete; record progress with `spec-kitty agent tasks add-history <WPID> --note "..."`.

---

## Objectives & Success Criteria

- `upgrade` reports the incumbent governance paths that exist, informationally (T044, FR-008).
- Work in progress is never stranded silently; salvage records a late definition marked as such; the consolidated migration carries only needed effects.

## Context & Constraints

- Spec: `kitty-specs/core-consumes-only-01MA3P9W/spec.md` (requirements this WP serves are listed in its frontmatter `requirement_refs` after finalize).
- Plan: `plan.md` (Implementation Concern Map), `research.md` (R-01..R-11), `data-model.md`, `contracts/cli-surface.md`, `quickstart.md`, `occurrence_map.yaml` (this Mission is a bulk edit: every `charter` import you touch is classified there; record per-file outcomes in your commit messages).
- Squad dispositions: `research/post-spec-squad.md`.
- Direction: Wayfinder ADR-0007 (Core executes and consumes; no local resolution, layering, default or fallback; three provider situations); Wayfinder PR #74 proposal §9 (deletion first). Read them yourself; do not rely on this summary.
- Constraint C-003: build nothing that only keeps the incumbent working. Phase 1 (WP01–WP05) is the cut: WP01 deletes the package, WP02–WP04 make the tree import and run again by removing Core's use of it (answering "none", the provider, or the recorded definition), WP05 qualifies the cut. The tree may be red between WP01 and WP05 (spec Assumptions; RC9 is the instrument). Phase 2 (WP06–WP11) adds replacement behaviour on the qualified tree.
- Constraint C-002: PRs #8333 and #8334 stay untouched; if you edit a file #8334 also edits, keep the provider interface (`core/governance_provider.py` public functions) stable.
- Test policy: `make test-fast`, the owning subsystems' test directories, and the specific architectural gate files you touch (CLAUDE.md "Test policy"). Every refusal or absence assertion is paired with a positive control on the same fixture (tactic `acceptance-criteria-non-vacuity`). ruff, mypy and `make format-check-files` clean; no new suppressions; complexity <= 15.
- Ownership: phase-1 WPs are codebase-wide (they reach every importer, including tests, CI and scripts); phase-2 WPs stay inside `owned_files`, and a small out-of-map edit needs a one-line rationale in the commit message.

## Branch Strategy

- **Strategy**: lane-based execution; `finalize-tasks` computes lanes from the declared dependencies.
- **Planning base branch**: `feat/core-consumes-only`
- **Merge target branch**: `feat/core-consumes-only`
- Prepare the workspace only with `spec-kitty agent action implement WP10 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP06, WP09 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T037 – In-flight detection and the upgrade stop

Purpose: FR-009, research R-09. Unfinished (landing not recorded, not every WP done/canceled) Missions with no recorded definition stop `upgrade` with `UPGRADE_IN_FLIGHT_MISSIONS` unless `--in-flight wait|salvage`. Control: a project whose only earlier Missions are finished upgrades without asking.

### Subtask T038 – `mission-type record` (salvage)

Purpose: FR-010. Records a supplied definition into an unfinished Mission with `recorded_after_creation: true`; refuses `MISSION_ALREADY_RECORDED` and `SALVAGE_STEP_NOT_IN_DEFINITION`. Test: `next` refuses before, continues after.

### Subtask T039 – Consolidated 4.0.0 migration

Purpose: FR-006, FR-011. Only if a needed effect remains: remove pack-rendered copies of removed commands (rc9 fixture with such copies is left with none). Never touches incumbent governance paths. If no effect remains, record that in the ADR amendment instead.

### Subtask T044 – Incumbent governance paths notice in `upgrade`

Purpose: FR-008 as rewritten (Operator, round 4). During `upgrade`, report which incumbent governance paths exist (the fixed list in `data-model.md`, by existence only), that they will no longer be consumed, and the re-authoring and Charter establishment route, pointing to `docs/how-to/core-consumes-only.md` (WP11), which distinguishes reusable Open Packs contributions from project-local packs. Human output and `--json` (`incumbent_governance_paths`).
- Informational only: no stop, no prompt, no confirmation, no exit-code change, no persisted acknowledgement state.
- No content inspection, no comparison with any `init` seed, no inference of applicability.
- Files byte-identical after the upgrade.
- Tests: a fixture with `.kittify/charter/charter.md` and `.kittify/charter-packs/` lists exactly those; the control without them lists nothing; a second run lists them again; every file is unchanged; the base revision (the WP05-approved tip of the Mission branch, named by SHA in the WP history) prints no such notice.

## Implementation Guidance

Register the new command and the manifest entry with one-line out-of-map edits (recorded).

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Version (Operator ruling 2026-12-18, overriding the charter's no-version-numbers rule for this Mission):** set `pyproject.toml` to `4.0.0`; the consolidated migration targets `4.0.0` (the registry treats the installed version as an upper bound, so `4.0.0rc10` would never select it). Add the order-manifest entry. The bump also covers `uv.lock` (CI runs `uv lock --check`; regenerate with `uv lock`) and `scripts/release/validate_release.py` if it checks the version (out-of-map edit with rationale if so). **Companion retired (Operator decision 2026-12-19, Core docs session's PR):** the `spec-kitty-services` extra, `packages/spec-kitty-services` and their version-lock test are being removed; do not edit them. If that PR has landed, rebase on it and touch nothing of the companion. If it is still open when WP10 runs, keep the companion in lock-step for now (bump the `services` extra pin and `packages/spec-kitty-services/pyproject.toml` to 4.0.0 so `tests/cross_cutting/packaging/test_companion_version_lock.py` stays green, and run that test), and say so in the WP history; the retirement PR then removes them.
- **`upgrade --in-flight`** edits `cli/commands/upgrade.py` (WP04's file; WP04 is done before this WP). Append `{path: "upgrade", option: "--in-flight", wp: WP10}` and `{path: "mission-type record", wp: WP10}` to `added_commands.json` (out-of-map edit of WP06's file; one-line rationale), and re-run WP05's T022(b) check.
- **Ownership proof (charter, User Customization Preservation):** T039 removes a generated command copy only when the command-skills manifest proves Core generated it; a user-authored command in the same directory is kept, with a control fixture.
- **Ordering edge case:** a project with incumbent governance paths and in-flight Missions: `upgrade` prints the T044 notice and applies the in-flight stop (FR-009); the notice itself never stops anything.
- **No provisioning:** the consolidated migration and `upgrade` provision and register no pack (Operator's installer ruling: Charter's).
- **Tests to run:** `tests/specify_cli/upgrade/test_in_flight.py`, `test_incumbent_notice.py`, `test_consolidated_migration.py`, `tests/specify_cli/upgrade/`, `tests/architectural/test_migration_order_manifest.py`, and the test files of every module touched.
- **NFR-003:** `UPGRADE_IN_FLIGHT_MISSIONS`, `SALVAGE_STEP_NOT_IN_DEFINITION`, `MISSION_ALREADY_RECORDED` live in the upgrade module and show in `--json`.

## Definition of Done

- [ ] FR-009, FR-010, FR-006 (consolidated) tests pass with controls.
- [ ] `pyproject.toml` at 4.0.0 and the migration selected on an rc9 fixture.
- [ ] User-authored command kept beside removed generated copies.
- [ ] T044 notice lists exactly the existing paths in human and `--json` output, files unchanged, no stop and no stored state.
- [ ] `pyproject.toml` and `uv.lock` agree with 4.0.0; no companion edits.

## Risks

- The rc9 orphan fixture must contain generated copies of removed commands.

## Reviewer Guidance

Check finished Missions never stop an upgrade.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
