---
work_package_id: WP07
title: Closed-world definitions and declared capabilities
dependencies:
- WP06
requirement_refs:
- FR-013
- FR-014
- FR-016
- NFR-003
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T027
- T028
- T029
phase: Phase 2 - Replacement
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/review/gate_bindings.py
create_intent:
- tests/review/test_interim_gate_binding.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/review/gate_bindings.py
- tests/next/test_mission_definition.py
- tests/review/test_interim_gate_binding.py
- tests/_support/fixtures/open_packs/**
- src/runtime/next/runtime_bridge_cores.py
- src/runtime/next/runtime_bridge_composition.py
- src/specify_cli/mission.py
- src/specify_cli/design/context.py
- src/specify_cli/analysis_inputs.py
- src/specify_cli/runtime/resolver.py
- src/specify_cli/core/mission_creation_scaffold.py
- src/specify_cli/core/commit_recipe.py
- src/specify_cli/cli/commands/agent/mission_setup_plan.py
- src/specify_cli/cli/commands/agent/tasks_parsing_validation.py
- src/specify_cli/cli/commands/agent/mission_check_prerequisites.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP07 – Closed-world definitions and declared capabilities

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

- Definitions are executed as written or refused; capabilities come from what they declare; the interim gate keys on the declared capability.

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
- Prepare the workspace only with `spec-kitty agent action implement WP07 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP06 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T027 – Closed-world reader

Purpose: FR-013. Refuse any key not executed, top level and step level (`MISSION_DEFINITION_UNSUPPORTED_FIELD` naming it); `substeps` carried as written; provenance file accepted; the executed/carried sets documented in the module docstring. Tests: every Open Packs type at the pinned revision (foundation software-dev, research, plan; writing documentation; qa — pinned copies committed under `tests/_support/fixtures/open_packs/`) loads; `work_package_lifecycle` and `zz_unrecognised` at top level and step level each refuse.

### Subtask T028 – Declared capabilities

Purpose: FR-014, research R-10. `MissionDefinition.code_producing` from declared work-package steps; `requires_substantive_spec` as declared. Tests: software-dev keeps the implementation-commit prerequisite; a new id declaring the same steps behaves the same; a `software-dev` id with those steps removed is not code-producing; research is not.

### Subtask T029 – Gate binding on the declared capability

Purpose: FR-016. Switch `review/gate_bindings.py`'s predicate from today's software-dev to `code_producing`; tests: failing gate blocks, passing allows, gate tool missing → move proceeds (fail-open), research not gated.

## Implementation Guidance

Edits `mission_definition.py` after WP06 (out of this WP's map by design: WP06 owns the file; record it).

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Capability readers (ownership corrected after analyze v2):** the readers of the capability fields outside the deleted package are owned here (see `owned_files`). Readers owned elsewhere: `runtime/next/mission_definition.py` and `cli/commands/mission_type.py` (WP06), `runtime/next/prompt_builder.py` and `cli/commands/agent/workflow_executor.py` (WP08); edit those only as an out-of-map edit with a one-line rationale. Re-check with `grep -rln "requires_substantive_spec\|implementation_commit\|code_producing" src`.
- **FR-014 inverse case (retained evidence check):** a `software-dev` id whose work-package steps are removed is not code-producing; show this failing on the base revision (the WP05-approved tip of `feat/core-consumes-only`, recorded by SHA) for the behavioural reason: the base keys on the id.
- **Command tree:** re-run WP05's T022(b) check after this WP.
- **Tests to run:** `tests/next/test_mission_definition.py`, `tests/review/test_interim_gate_binding.py`, `tests/next/`, `tests/review/`, and the test files of every module touched.
- **NFR-003:** `MISSION_DEFINITION_UNSUPPORTED_FIELD` and the duplicate code are added to the definition error family and shown in `--json`.

- **Missing definition is not "not code-producing" (Operator ruling, round 5).** When deriving `code_producing` (FR-014, FR-016), a Mission with no recorded definition refuses `MISSION_DEFINITION_NOT_FOUND` (as WP02's review readiness does); FR-016's interim gate stays fail-open only for the gate's own failure to run.

## Definition of Done

- [ ] FR-013, FR-014, FR-016 tests pass with controls.
- [ ] New codes shown in human and `--json` output.

## Risks

- Open Packs adding a lifecycle reference will make 4.0 refuse those types: stated consequence (research R-07).

## Reviewer Guidance

Check the arbitrary-key case and the inverse capability case are present.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
