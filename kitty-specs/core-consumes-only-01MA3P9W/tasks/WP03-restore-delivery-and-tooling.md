---
work_package_id: WP03
title: 'Cut 3: delivery, dispatch, doctor and tooling run without the engine'
dependencies:
- WP02
requirement_refs:
- FR-015
- FR-016
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T011
- T012
- T013
- T014
phase: Phase 1 - The cut
scope: codebase-wide
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/skills/
create_intent:
- tests/architectural/data/removed_commands_post_t001.json
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/**
- src/glossary/**
- tests/**
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP03 – Cut 3: delivery, dispatch, doctor and tooling run without the engine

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

- Every CLI command not removed starts and runs without the deleted package; dispatch records; doctor reports; the review gate still runs where it runs today.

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
- Prepare the workspace only with `spec-kitty agent action implement WP03 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP02 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T011 – Skills and tool surface

Purpose: FR-001, FR-018. `skills/**` and `tool_surface/**`: skills from `assets.skills_root()`; remove SPDD substitution, activation-ledger change detection and pack-skill projection; no projected agent profiles without a provider. Keep the names kept migrations import from `command_installer` (`CANONICAL_COMMANDS`, `InstallReport`, `InstallerError`, `is_legacy_rel_path`) stable (implementer HIGH). Slash commands still render from their current source until WP09 replaces them; if that source was the pack, render from the moved assets copy or stop rendering that command and list it in `removed_commands.json`.

### Subtask T012 – Record-only dispatch and the interim gate

Purpose: FR-015, FR-016. `invocation/**`, `cli/commands/dispatch.py`, `profiles_cmd.py`: dispatch opens and records the Op; `--profile` recorded with `profile_verified: false`; no routing, no registry. `review/gate_bindings.py`: the single interim constant (`in_progress->for_review` → pre-review gate, fail-open), applied where it applies today (software-dev Missions; WP07 switches the predicate to declared capabilities); `cli/commands/agent/tasks_*`.

### Subtask T013 – Doctor, glossary and the rest of the CLI

Purpose: FR-001. `cli/commands/doctor.py` and `_charter_pack_*`, `_profile_health_render.py`, `_mission_type_audit.py` (doctor reports provider state; no charter-pack checks), `charter_bundle.py`, `design/**`, `calibration/**`, `glossary/drg_builder.py`, `entity_pages.py` (drop the DRG bridge), `agent_retrospect.py` (remove `synthesize`; it is establishment), `cli/commands/charter/**` (keep only `context`, answering "no provider established" or the provider; WP08 completes it), `cli/commands/__init__.py` registration.

### Subtask T014 – Triage delivery and tooling tests

Purpose: US2. `tests/specify_cli/skills/**`, `tool_surface/**`, `invocation/**`, `tests/invocation/**`, `tests/review/**`, `tests/glossary/**`, doctor tests: rewrite against the guarantee or retire with a reason in `removed_tests.json`.

## Implementation Guidance

Delete routing and projection; do not replace them with local lookups.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Mission-step slash commands are not rendered until WP09** (decision, ADR-0007 I-2): `command_installer` installs no `mission-steps` commands; do not copy step prompts into `assets/`. The loss is already declared by WP01 in `declared_diffs.json`. Keep `command_installer`'s exported names stable for kept migrations.
- **FR-015 test:** `dispatch` then `profile-invocation complete` with the deleted package's import blocked; the record carries `profile_verified: false`; the same test fails on the base revision.
- **FR-016 test:** a failing and a passing pre-review gate on one code-producing fixture, and a research Mission that is not gated.
- **Tests to run:** the FR-015/FR-016 tests, `tests/review/`, `tests/invocation/`, `tests/glossary/`, `tests/specify_cli/skills/`, plus the test files of every module you touch.

- **Dead code left by WP02 (Operator ruling 2026-12-18, round 5: the HiC marker is dropped as a stated loss).** Remove `_get_hic_marker` and `SentinelMap` (in `cli/commands/agent/tasks.py` and `tasks_status_cmd.py`) and the shipped-workflow registry that now has no caller (find it with `grep -rn shipped_workflow src/specify_cli`), with the tests that only cover them (retired in `removed_tests.json`).

- **Glossary retired from Core (Operator ruling, round 7).** Importers to cut: `dispatch.py`, `invocation/executor.py`, `invocation/writer.py`, `state/retention.py`, `template/renderer.py` (re-grep for `glossary` imports); the glossary rows in `.github/ci-module-registry.yml`; its per-file entries in `pyproject.toml`; and the glossary architectural gates (retire with their subject). Also correct the `SPEC_KITTY_RETROSPECTIVE` deprecation warning (`retrospective/policy.py`, `deprecation.py`), which names `retrospective.enabled` as the replacement for a key Core no longer reads (round-7 ruling): say governance or the operator decides. Remove `src/glossary/**`, the `spec-kitty glossary` command group, `kernel/glossary_runner.py`, `dispatch.py`'s glossary observation, and their tests (retired in `removed_tests.json`). `glossary` commands are removals made after T001: since `removed_commands.json` is frozen, list them in `tests/architectural/data/removed_commands_post_t001.json` (`{path, reason, backend_module, ruling}`), which WP05's tree check reads as part of "removed". Update `pyproject.toml`'s package list and the layer rules (`tests/architectural/conftest.py` landscape) for the removed `glossary` package.

## Definition of Done

- [ ] Glossary package, command group and runner gone; importers cut; `removed_commands_post_t001.json` lists the glossary commands with the ruling.
- [ ] `spec-kitty <cmd> --help` for every command in the expected tree starts with the package absent.
- [ ] Kept-migration imports from `command_installer` resolve.
- [ ] Triage recorded.
- [ ] FR-015 and FR-016 tests pass, each with its control.

## Risks

- The cut runs as a strict sequence WP01→WP05 on one lane, so codebase-wide edits never race.

## Reviewer Guidance

Check no local profile or pack lookup survives; check the gate stays fail-open.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
