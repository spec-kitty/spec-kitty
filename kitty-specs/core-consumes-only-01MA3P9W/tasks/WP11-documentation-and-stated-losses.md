---
work_package_id: WP11
title: Documentation, release notes and stated losses
dependencies:
- WP07
- WP08
- WP10
requirement_refs:
- C-003
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T040
- T041
- T042
phase: Phase 3 - Polish
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: scribe-sally
authoritative_surface: docs/
create_intent:
- docs/how-to/core-consumes-only.md
execution_mode: code_change
model: ''
owned_files:
- CLAUDE.md
- AGENTS.md
- README.md
- docs/changelog/unreleased/**
- docs/development/how-to/sync-packs.md
- docs/how-to/core-consumes-only.md
role: documentarian
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP11 – Documentation, release notes and stated losses

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `scribe-sally`
- **Role**: `documentarian`
- **Agent/tool**: `claude`

Then load the action context yourself: `spec-kitty charter context --action implement --profile scribe-sally`. Read the referenced sources directly; this prompt points at them, it does not reproduce them.

---

## ⚠️ IMPORTANT: Review Feedback

- **Has review feedback?** Check the `review_ref` field in the event log (`spec-kitty agent tasks status`).
- Address every feedback item before your work is complete; record progress with `spec-kitty agent tasks add-history <WPID> --note "..."`.

---

## Objectives & Success Criteria

- Users and maintainers can read what ended, what replaces it, and how to supply, upgrade and clean up.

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
- Prepare the workspace only with `spec-kitty agent action implement WP11 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP07, WP08, WP10 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T040 – Changelog fragments

Purpose: research R-11. Removed commands (from `removed_commands.json` and `removed_commands_post_t001.json`), ended capabilities, new paths, the incumbent-governance notice and the re-authoring route (incumbent governance is no longer read; nothing refuses on it), RC9 for unfinished work.

### Subtask T041 – Core's own guidance

Purpose: CLAUDE.md, AGENTS.md, README.md, `docs/development/how-to/sync-packs.md` (retire). List the `.kittify/charter/charter.md` sections that need the maintainers' amendment in the PR; do not edit it.

### Subtask T042 – User how-to

Purpose: US1, US3, US4, US5. `docs/how-to/core-consumes-only.md`: supplying Mission Types, upgrading with in-flight Missions, and re-authoring incumbent governance. The re-authoring section distinguishes reusable material (contributed to Open Packs) from project-specific material (a project-local pack, `pack_level: project`), both established by Charter; it never advises deleting the old files (they stay as records; git keeps history), and names the adoption limitations that remain in other domains as reported by the dispatcher (no link to unpublished issues). `upgrade`'s notice (WP10 T044) points here.

## Implementation Guidance

Name the senses of 'charter' explicitly.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Stated losses:** the seven retired skills (Operator ruling: retire all seven; Open Packs may re-author), the interim period without mission-step commands (closed by WP09), every entry in `removed_commands.json` (except `agent profile show`, re-added by FR-020), and incumbent governance no longer being read: re-author via Open Packs (reusable) or a project-local pack, established by Charter. No refusal is documented: FR-008's refusal was retired.
- **Tests to run:** `tests/architectural/test_no_legacy_terminology.py`; check the how-to's commands against the CLI tree.
- **Requirement refs:** this WP serves the documentation of US2/US6 losses, not C-003; the frontmatter ref stays only as the constraint the docs must not contradict.

- **More stated losses (Operator rulings, round 5):** the 👤 human-in-the-loop marker in `agent tasks status` (it read the deleted profile repository's `sentinel` flag); `profiles` and `agent profile list/get` (only `agent profile show` remains, reading from the provider); `analyze`'s governance alignment when ungoverned.

- **Complementary routes (Operator qualification, 2026-12-19).** The how-to presents three complementary routes: Core's step-scoped delivery (governed Missions), direct Charter consultation (no Mission needed, Operation Open Door) and native harness guidance. None is described as the only one.

- **Round 7 stated losses:** the `retrospective.enabled` opt-out in `.kittify/config.yaml` (governance or the operator decides); the glossary pipeline and `spec-kitty glossary` (routed to Charter/Open Packs); `spec-kitty research` scaffolds only templates the recorded definition supplies (open-packs#427).

## Definition of Done

- [ ] Fragments, guidance and how-to present and consistent with the tree.

## Risks

- None structural.

## Reviewer Guidance

Check every removed command named in docs is gone from user-facing text.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
