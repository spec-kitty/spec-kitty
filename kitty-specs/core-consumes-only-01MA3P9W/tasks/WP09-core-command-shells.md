---
work_package_id: WP09
title: Core command shells and step guidance from the recorded definition
dependencies:
- WP05
requirement_refs:
- FR-011
- SC-005
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T034
- T035
- T036
phase: Phase 2 - Replacement
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/skills/
create_intent:
- tests/specify_cli/skills/test_core_shells.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/assets/commands/**
- src/specify_cli/skills/command_renderer.py
- src/specify_cli/skills/command_installer.py
- tests/specify_cli/skills/test_core_shells.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP09 – Core command shells and step guidance from the recorded definition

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

- Every harness gets Core-owned shells; step guidance comes from the recorded definition at runtime.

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
- Prepare the workspace only with `spec-kitty agent action implement WP09 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP05 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T034 – Author the shells

Purpose: FR-011. `src/specify_cli/assets/commands/<command>.md`: how to drive Core (`spec-kitty next`, `agent action implement|review`); no authored step guidance; no `charter` shell (R-6).

### Subtask T035 – Render shells for every harness

Purpose: FR-011. `skills/command_renderer.py`, `command_installer.py`: render from `assets/commands/`; the step body reaches the agent through `next`/`agent action` from the recorded definition.

### Subtask T036 – Prove it

Purpose: SC-005 (reviewer MED). `tests/specify_cli/skills/test_core_shells.py`: `init` for claude, codex, opencode installs every shell; each shell's full `spec-kitty` invocation parses against the named subcommand's Click parameters; a scan against `removed_commands.json` catches a planted reference; a scan against the Open Packs step-prompt corpus finds no copied guidance; a sentinel in a recorded step prompt reaches the agent through `next`.

## Implementation Guidance

Shells are delivery assets; keep them short.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Restores the mission-step commands** WP03 stopped rendering; remove that entry from `declared_diffs.json` (an out-of-map edit; give the one-line rationale) once the shells install.
- **Removed-command scan** covers shells and `assets/skills/`.
- **Command tree:** re-run WP05's T022(b) check after this WP.
- **Tests to run:** `tests/specify_cli/skills/test_core_shells.py`, `tests/specify_cli/skills/`, and the test files of every module touched; install for claude, codex and opencode at least.

- **Complementary routes (Operator qualification, 2026-12-19).** Core shells say how to drive Core. They may point to Charter consultation, but must not present Core-rendered step guidance as the only route to governance, nor stop an agent consulting Charter directly or using native guidance (Native Kitty D2: no unnecessary compulsory mediation). Add a check to T036's scan: no shell text claims Core's guidance is exclusive.

## Definition of Done

- [ ] SC-005 tests pass.

## Risks

- 17 harnesses, three formats: test claude, codex, opencode at least.

## Reviewer Guidance

Check shells carry no step guidance (corpus scan) and every invocation parses.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
