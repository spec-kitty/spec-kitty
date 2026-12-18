---
work_package_id: WP06
title: Explicit supply of Mission Types
dependencies:
- WP05
requirement_refs:
- FR-004
- FR-005
- SC-002
- NFR-003
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T024
- T025
- T026
phase: Phase 2 - Replacement
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/cli/commands/mission_type.py
create_intent:
- tests/architectural/data/added_commands.json
- tests/integration/test_explicit_supply_journey.py
- tests/specify_cli/cli/commands/test_mission_type_supply.py
execution_mode: code_change
model: ''
owned_files:
- src/runtime/next/mission_definition.py
- src/specify_cli/cli/commands/mission_type.py
- src/specify_cli/cli/commands/init.py
- tests/integration/test_explicit_supply_journey.py
- tests/specify_cli/cli/commands/test_mission_type_supply.py
- tests/architectural/data/added_commands.json
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP06 – Explicit supply of Mission Types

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

- An ungoverned project gets Mission Types only by explicit supply, refused on duplicates, with no default and no fetching (D-1a).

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
- Prepare the workspace only with `spec-kitty agent action implement WP06 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP05 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T024 – Supply reader: directory or archive

Purpose: FR-004, research R-08. `read_supply(path)` in `src/runtime/next/mission_definition.py`: a mission-type directory or a `.tar.gz`/`.zip` of them; reject traversal and absolute members; validate each; no network.

### Subtask T025 – `mission-type add` and `init --mission-type`

Purpose: FR-004, FR-005. Copy into `.kittify/mission-types/<id>/`; refuse `MISSION_DEFINITION_DUPLICATE` without overwriting; `init` repeatable `--mission-type`; without it, `init` prints how to supply one and `create` refuses `MISSION_DEFINITION_NOT_FOUND` naming the command.

### Subtask T026 – Supply journey

Purpose: SC-002. `tests/integration/test_explicit_supply_journey.py`: `init --mission-type <pinned Open Packs software-dev fixture>` → create → next → … → consolidate, through the CLI. Controls: second supply of the same id refuses and leaves the first intact; create with nothing supplied refuses and writes nothing.

## Implementation Guidance

Keep `mission_definition.py` the single home of the definition contract; WP07 also edits it — WP07 depends on WP06.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Edge case:** a supplied definition whose id does not match its directory is refused with a stable code (NFR-003), shown in human and `--json` output.
- **Append** the new commands to `tests/architectural/data/added_commands.json`, whose entries are `{path, option?, wp}` (a command path, and for a new option on an existing command the option): `{path: "mission-type add", wp: WP06}`, `{path: "init", option: "--mission-type", wp: WP06}`. Re-run WP05's T022(b) check after this WP.
- **No provisioning:** nothing here bundles, fetches or registers a pack; supply copies only the definition the operator names (Operator's installer ruling: provisioning is Charter's).
- **Tests to run:** `tests/integration/test_explicit_supply_journey.py`, `tests/specify_cli/cli/commands/test_mission_type_supply.py`, `tests/next/`, and the test files of every module touched.

## Definition of Done

- [ ] FR-004/FR-005 tests and the SC-002 journey pass with their controls.
- [ ] Id/directory mismatch refused with a stable code; added commands recorded.

## Risks

- Archive extraction safety.

## Reviewer Guidance

Check no default source exists and duplicates never overwrite.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
