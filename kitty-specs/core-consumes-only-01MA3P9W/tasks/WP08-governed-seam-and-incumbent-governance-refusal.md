---
work_package_id: WP08
title: Governed seam, authored-governance refusal and the thin guidance command
dependencies:
- WP05
requirement_refs:
- FR-008
- FR-012
- FR-017
- NFR-002
- NFR-003
- SC-004
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T030
- T031
- T032
- T033
- T043
phase: Phase 2 - Replacement
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/core/governance_provider.py
create_intent:
- tests/core/provider_double.py
- tests/integration/test_governed_seam.py
- tests/integration/test_incumbent_governance_refusal.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/core/governance_provider.py
- src/specify_cli/cli/commands/charter/**
- src/specify_cli/cli/commands/next_cmd.py
- src/specify_cli/cli/commands/agent/workflow.py
- src/specify_cli/cli/commands/agent/workflow_executor.py
- src/specify_cli/cli/commands/accept.py
- src/specify_cli/cli/commands/consolidate.py
- src/specify_cli/cli/commands/agent/mission_create.py
- tests/core/test_governance_provider.py
- tests/core/provider_double.py
- tests/core/fixtures/init_seeds/**
- tests/integration/test_governed_seam.py
- tests/integration/test_incumbent_governance_refusal.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP08 – Governed seam, authored-governance refusal and the thin guidance command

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

- D-3 holds against a contract double with R-3 applied; authored incumbent governance refuses work commands and leaves cleanup open; `charter context` answers nothing locally.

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
- Prepare the workspace only with `spec-kitty agent action implement WP08 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP05 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T030 – Authored incumbent governance predicate

Purpose: FR-008. `NotEstablished.incumbent` by presence: `.kittify/charter/charter.md`, `interview/`, `synthesis-manifest.yaml`, `.kittify/charter-packs/`, an org pack in `.kittify/config.yaml`, or an `activation.yaml` that differs from every released `init` seed. Commit golden seeds produced by released 3.2.7, rc8 and rc9 `init` with their provenance (reviewer HIGH 4); test the predicate against each and against one fixture per marker.

### Subtask T031 – Refusal on work commands through the CLI

Purpose: FR-008. `INCUMBENT_GOVERNANCE_PRESENT` naming the files and recommending cleanup and re-initialisation, from create, next, implement, review, accept, consolidate — one CLI-level test per command, each with its no-marker control and asserting the named files appear; upgrade, doctor, migrate ledger, status run on the same fixture.

### Subtask T032 – R-3 and the provider states

Purpose: FR-017. Absent `on_unavailable` → next/implement/review proceed with the gap stated; explicit `refuse` honoured; explicit provider refusal refuses; unreadable pointer unavailable; creation needs the provider's definition (refuses until #8334 supplies one — confirm SC-004's create case is out of scope here). Facts from the First Contact session (2026-12-18):
- `on_unavailable` is Core-originated (#8317). First Contact's pointer schema has only `{activation_id, revision, arrangement}`, and no owner has ratified the key.
- SG-3 reportedly plans an adopt command that writes `refuse` explicitly. If it does, R-3's default reaches only hand-written pointers.

Ownership and the absent-versus-explicit distinction are the dispatcher's and the Captain's to settle. Implement R-3 as specified, and follow their decision if it lands first.

### Subtask T033 – Thin `charter context` and the bound

Purpose: FR-012, NFR-002. `charter context` answers from the provider or "no provider established"; sentinel fixture, base-revision control. A contract double that answers, refuses, hangs until released, and counts calls; the 3 s bound measured through the CLI so production code enforces the timeout; at most one consultation per operation.

### Subtask T043 – One step-scoped consultation, before the advance

Purpose: governed work never silently proceeds as ungoverned (input from SG-3 via the dispatcher, 2026-12-18). Today `next` asks a project-level question before advancing and the prompt builder asks the step's question after the run has advanced. A refusal or failure at the second question only reaches the prompt: it is not announced to the operator and not refused under `on_unavailable: refuse`. `implement`/`review` ask twice.

Steps:
- Resolve the step first.
- Ask the provider once, for that step, before the run advances.
- Apply refusal or unavailability (R-3) to that one answer.
- Then advance and render the same answer into the prompt.

No second consultation (NFR-002: at most one per operation).

Tests:
- With a double that answers the project question but refuses the step question, `next` refuses before advancing, and the run state is unchanged.
- `implement` and `review` consult once (the counting double).

## Implementation Guidance

Keep `governance_provider.py`'s public functions stable for #8334 (C-002).

## Definition of Done

- [ ] FR-008, FR-012, FR-017, NFR-002 tests pass with controls, through the CLI.

## Risks

- Merge conflict with #8334: whichever lands second rebases.

## Reviewer Guidance

Check the seed goldens come from released inits; check the timeout is enforced in production code.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
