---
work_package_id: WP02
title: 'Cut 2: the execution path runs again, from the recorded definition only'
dependencies:
- WP01
requirement_refs:
- FR-003
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T006
- T007
- T008
- T009
- T010
phase: Phase 1 - The cut
scope: codebase-wide
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/runtime/next/
create_intent:
- tests/next/test_recorded_definition_only.py
- tests/_support/mission_definition.py
execution_mode: code_change
model: ''
owned_files:
- src/runtime/**
- src/specify_cli/**
- tests/**
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP02 – Cut 2: the execution path runs again, from the recorded definition only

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

- `init`, `agent mission create`, `next`, `implement`, `review`, `accept`, `consolidate` import and run without the deleted package, on Missions created from a supplied definition.
- Shared tests use a supplied definition; execution-path tests are rewritten or retired with a reason.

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
- Prepare the workspace only with `spec-kitty agent action implement WP02 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP01 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T006 – Runtime and creation from the recorded or supplied definition only

Purpose: FR-003. `runtime/next/runtime_bridge_io.py`, `runtime_bridge_composition.py`, `decision.py`, `prompt_builder.py`, `_internal_runtime/discovery.py`, `specify_cli/runtime/**`: delete the incumbent template, tier, manifest, SPDD and local-governance paths; a Mission runs only from `mission-type/`; prompts carry the recorded step prompt and, governed, only `governance_provider.consult()`'s answer. `core/mission_creation*.py`, `cli/commands/agent/mission_*.py`, `core/owned_charter.py`: create from the existing `supplied_definition()` or refuse `MISSION_DEFINITION_NOT_FOUND` (explicit supply commands come in WP06).

### Subtask T007 – The other execution-path importers

Purpose: FR-001. Cut to "none", the provider or the recorded definition: `init.py` (no activation provisioning, no default charter, no profile projection), `provisioning/**`, `dossier/**`, `mission_loader/**`, `missions/**`, `mission.py`, `state/contract.py`, `kernel/paths.py` (`get_package_asset_root` callers repointed to `assets.*` or the recorded definition), `lanes/lane_checkout.py` (no pack placement), `cli/commands/implement_phases.py` and `next_cmd.py` (no charter preflight), `cli/commands/agent/workflow*.py` (no local governance rendering), `config/path_conventions.py`, `analysis_inputs.py`, `analysis_report.py`, `retrospective/policy.py` (Core defaults, research R-11), `template/**`, `bulk_edit/occurrence_map.py` (schema from `assets`). Decide and record what `analyze` reads once packs are gone (implementer HIGH): the recorded definition and the project's files only.

### Subtask T008 – A shared fixture that supplies a definition

Purpose: keep the shared test suite meaningful (implementer CRITICAL). Add `tests/_support/mission_definition.py` with a fixture that places a pinned Open Packs `software-dev` copy (committed under `tests/_support/fixtures/open_packs/<sha>/`) into `.kittify/mission-types/` before a Mission is created; switch the shared mission-creating fixtures (`tests/conftest.py`, `tests/_support/**`) to it.

### Subtask T009 – Triage execution-path tests

Purpose: US2. For `tests/next/**`, `tests/runtime/**`, `tests/specify_cli/next/**`, `tests/core/**`, `tests/specify_cli/cli/commands/agent/**`, `tests/cli/**`, `tests/integration/**`, `tests/dossier/**`, `tests/agent/**`: each test importing the deletion set is rewritten against the guarantee or retired with its reason added to `removed_tests.json`. Tests that pinned incumbent wording are retired.

### Subtask T010 – Proof: the runtime reads only the recorded copy

Purpose: FR-003 acceptance. `tests/next/test_recorded_definition_only.py` through `spec-kitty next`: sentinel prompt in a supplied definition; after create, edit then delete the definitions-directory copy → the prompt keeps the recorded sentinel. Because the deletion already happened, the 'no pack' condition is structural; the control is the same test on the base revision, where step 2 must show the live copy is not read either (it is not, since #8316) — so the non-vacuous part is that no incumbent path exists, proven by WP05's census.

## Implementation Guidance

Answer "none" where the incumbent answered something; do not rebuild it. Codebase-wide: you may touch any file on the execution path; leave delivery/tooling files to WP03 and upgrade files to WP04 where you can.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Repoint `get_package_asset_root`** (about 60 call sites in 20 files) to `specify_cli.assets`; WP01 left it raising.
- **Strip `pack_context`** from the moved `runtime/invocation_context.py` (it imports `charter.activation.pack_context`); keep `OperationalContext` for `runtime_bridge_io` (C-003).
- **Unnamed importers:** repair `src/specify_cli/git/report_transaction.py` and `src/specify_cli/cli/commands/mission_type.py` here.
- **`init` seeding:** `init` seeds the migration ledger through `MigrationRegistry` inside a try/except; it fails until WP04. State that in the WP's history; WP05 asserts it works.
- **T010 is a regression guard for FR-003**, not proof that no incumbent path exists (it also passes on the base revision since #8316). FR-003's non-vacuity comes from WP05's capability evidence.
- **Tests to run:** `tests/next/test_recorded_definition_only.py`, `tests/integration/test_recorded_mission_definition_journey.py`, `tests/runtime/`, `tests/next/`, plus the test files of every module you touch.

- **Operator ruling (round 5), added during implementation:** review readiness refuses a Mission with no recorded definition with `MISSION_DEFINITION_NOT_FOUND` and the `mission-type record` remedy (added by WP10); it never treats it as not code-producing. Implemented in de2c2e9b.

## Definition of Done

- [ ] `spec-kitty --help` and the listed commands' `--help` start with the package absent (WP03 may still be needed for other commands).
- [ ] `tests/integration/test_recorded_mission_definition_journey.py` and the T010 test pass.
- [ ] Triage recorded in `removed_tests.json`.
- [ ] `get_package_asset_root` callers repointed; `report_transaction.py` and `mission_type.py` import with the package absent.

## Risks

- `get_package_asset_root()` has about 50 callers: repoint each deliberately (assets vs recorded definition).

## Reviewer Guidance

Check no fallback to any pack or built-in definition remains; check retired tests each have a reason.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
