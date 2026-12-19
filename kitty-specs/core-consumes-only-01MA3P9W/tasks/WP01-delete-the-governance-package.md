---
work_package_id: WP01
title: 'Cut 1: delete the governance package and its ring; move what Core owns'
dependencies: []
requirement_refs:
- FR-001
- FR-002
- FR-018
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
base_branch: kitty/mission-core-consumes-only-01MA3P9W
base_commit: 006013a49b9eeac80ed2eb26ba6bccd8fb332133
created_at: '2026-12-18T08:16:31.910803+00:00'
subtasks:
- T001
- T002
- T003
- T004
- T005
phase: Phase 1 - The cut
scope: codebase-wide
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: implementer-ivan
authoritative_surface: src/charter/
create_intent:
- tests/_support/base_capture.py
- src/specify_cli/assets/__init__.py
- src/kernel/hasher.py
- src/runtime/invocation_context.py
- tests/architectural/data/cli_tree_base.json
- tests/architectural/data/removed_commands.json
- tests/architectural/data/deletion_set.json
- tests/architectural/data/removed_tests.json
execution_mode: code_change
model: ''
owned_files:
- src/charter/**
- src/specify_cli/charter_runtime/**
- src/specify_cli/charter_packs/**
- src/specify_cli/charter_pack_synthesizer/**
- src/specify_cli/mission_step_contracts/**
- src/specify_cli/drg_writers/**
- src/kernel/**
- src/runtime/invocation_context.py
- src/specify_cli/assets/**
- src/specify_cli/lanes/lane_packs.py
- hatch_build.py
- packs/built-in.source.yaml
- scripts/sync_packs.py
- Makefile
- pyproject.toml
- .github/actions/**
- tests/charter/**
- tests/charter_offering/**
- tests/charter_pack_synthesizer/**
- tests/architectural/data/**
- tests/specify_cli/assets/**
- .gitattributes
- tests/_support/base_capture.py
- tests/specify_cli/assets/golden/**
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP01 – Cut 1: delete the governance package and its ring; move what Core owns

## ⚡ Do This First: Load Agent Profile

Use the `/spk-charter-profile-load` skill to load the agent profile specified in the frontmatter, and behave according to its guidance before parsing the rest of this prompt.

- **Profile**: `implementer-ivan`
- **Role**: `implementer`
- **Agent/tool**: `claude`

Then load the action context yourself: `spec-kitty charter context --action implement --profile implementer-ivan`. Read the referenced sources directly; this prompt points at them, it does not reproduce them.

---

## ⚠️ IMPORTANT: Review Feedback

- **Has review feedback?** Check the `review_ref` field in the event log (`spec-kitty agent tasks status`).
- Address every feedback item before your work is complete; record progress with `spec-kitty agent tasks add-history <WPID> --note "..."`.

---

## Objectives & Success Criteria

- The deletion set is gone; Core's own assets and utilities are moved (history kept by `git mv`), not copied; the build no longer fetches or ships packs.
- The removal inventory, base CLI tree, golden install hashes and removed-test map are pinned from the base revision before anything changes.
- The tree does not need to import after this WP; WP02–WP04 restore it and WP05 qualifies it.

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
- Prepare the workspace only with `spec-kitty agent action implement WP01 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: none (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T001 – Pin the declared removal inventory

Purpose: make every later check non-circular (squad post-tasks, reviewer HIGH 1). Before deleting anything, capture from the base revision and commit as test data under `tests/architectural/data/`:
- `cli_tree_base.json`: the full CLI command tree (every command and subcommand path);
- `removed_commands.json`: the commands this Mission removes, from `contracts/cli-surface.md` "Removed" (the `charter` subcommands other than `context`, `doctor charter-packs`, profile-health checks, `agent retrospect synthesize` and any other command whose only backend is deleted; list each with its reason);
- `deletion_set.json`: the modules deleted (below) and the entry points the symbol census looks for.
A command dropped later that is in neither `removed_commands.json` nor `removed_commands_post_t001.json` (Operator-ruled later removals, each with its ruling) fails WP05's check.

### Subtask T002 – Move Core-owned assets and utilities with `git mv`

Purpose: FR-018, research R-04/R-05; no duplicate trees (squad: opposed MEDIUM). `git mv`:
- `src/charter/offering/skills/` → `src/specify_cli/assets/skills/`;
- `src/charter/offering/templates/` → `src/specify_cli/assets/templates/`;
- `src/charter/offering/schemas/occurrence-map.schema.yaml` → `src/specify_cli/assets/schemas/`;
- `src/charter/hasher.py` → `src/kernel/hasher.py`;
- `src/charter/activation/invocation_context.py` → `src/runtime/invocation_context.py`;
- the charter path constants and `SEVERITY_ORDER` into `kernel/paths.py` / beside `analysis_report.py`.
Add `src/specify_cli/assets/__init__.py` with `skills_root()`, `templates_root()`, `schemas_root()`. Before moving, record a golden sha256 per installed file from the base revision's `init` (claude, codex, opencode) under `tests/specify_cli/assets/golden/`.

### Subtask T003 – Delete the package, its ring and the pack machinery

Purpose: FR-001. Delete `src/charter/**` (what remains after T002), `src/specify_cli/charter_runtime/**`, `charter_packs/**`, `charter_pack_synthesizer/**`, `mission_step_contracts/**`, `drg_writers/**`, `kernel/activation_ledger_store.py`, `kernel/charter_pack_paths.py`, `kernel/pack_tiers.py`, `lanes/lane_packs.py`.

### Subtask T004 – Build without the hook and the pin

Purpose: FR-002. Delete the `hatch_build.py` hook and its `pyproject.toml` registration, `packs/built-in.source.yaml`, `scripts/sync_packs.py`, the `sync-packs` Makefile target and `.github/actions/sync-packs`, `.github/actions/restore-open-packs`; drop `src/charter` from `pyproject` packages and data globs; add `src/specify_cli/assets/**`. Workflows that call sync-packs (`ci-router.yml`, `ci-nightly.yml`, `packs.yml`, `release.yml`) are edited in WP05; note the list in the commit.

### Subtask T005 – Delete the tests of deleted code

Purpose: US2. Delete `tests/charter/**`, `tests/charter_offering/**`, `tests/charter_pack_synthesizer/**` and every other test whose only subject was deleted; commit a removed-test map (each file → the deleted module it covered) as `tests/architectural/data/removed_tests.json`. Tests of surviving behaviour are triaged in WP02–WP04, not deleted here.

## Implementation Guidance

Do not repair importers here beyond what T002's moves require; that is WP02–WP04. Do not start until the Operator has approved this breakdown (dispatcher, 2026-12-18): this WP deletes about 99k lines.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Capture is reproducible (T001).** Commit the extractor as `tests/_support/base_capture.py`; WP05 reuses it on the cut tree. Every pinned JSON records `base_sha` and the exact command that produced it. Run `make sync-packs` first: the base capture needs the pinned pack tree. `removed_commands.json` entries are `{path, reason, backend_module}` and are **never regenerated after T001**; phase-2 additions go in `added_commands.json` (WP06, WP10 append). `make sync-packs` is not a CLI command: record it in `deletion_set.json` as build evidence (FR-002), not in `removed_commands.json`.
- **Delivered surface (T001).** Also pin `delivered_surface_base.json`: every file `init` installs for claude, codex and opencode (command files, command skills, skills). From WP01 until WP09 the mission-step slash commands have no source (the pack is retired and `mission-steps` is **not** copied into `assets/`, ADR-0007 I-2). Declare that interim loss here; WP09 restores Core shells.
- **Golden hashes (T002).** Hash only installed content files; exclude or normalise version- and time-bearing files (`.kittify/config.yaml`, manifests, ledger) and say which in a header of the golden file. Declared differences are a pinned file, `tests/specify_cli/assets/golden/declared_diffs.json`, never prose.
- **Retired skills (Operator ruling 2026-12-18: retire all seven).** Do not move `spk-charter-profile-load`, `spk-charter-governance`, `spec-kitty`, `spec-kitty-runtime-next`, `spk-admin-agent-config`, `spec-kitty-mission-system`, `spk-practice-semantic-compression`; delete them with the package and list each in `declared_diffs.json` with reason "names a removed command; re-authoring belongs to Open Packs". WP11 records the loss.
- **Kernel module rules (T002, charter):** modules moved into `src/kernel/` (`hasher.py`, the path constants) declare `__all__` and pass the dead-symbol gate; `kernel` stays the root layer (imports nothing above it).
- **Keep `kernel` importable (T003).** `src/kernel/paths.py` imports `kernel.pack_tiers.BUILT_IN` at module top and `get_package_asset_root` uses the deleted pack paths. In this WP drop the import and make `get_package_asset_root` raise a named error; WP02 repoints its callers. Without this nothing imports after WP01.
- **Leftovers (T002, T004).** Move the `.gitattributes` rule `src/charter/offering/skills/** text eol=lf` to `src/specify_cli/assets/skills/**` (#4998). Remove `sync-packs` from the Makefile's `dev-setup`.
- **Test deletions (T005).** Deleted-subject directories include `tests/specify_cli/{charter_runtime,charter_packs,mission_step_contracts,charter_lint,charter_preflight,charter}`. `removed_tests.json` entries are `{file, kind: subject_deleted|retired, subject, reason}`; WP01 writes only `subject_deleted`. A test that only imports `charter.hasher` is repointed, not deleted.
- **No stale tree in the lane.** `packs/built-in/` and `src/charter/__pycache__` are untracked: in the lane run `rm -rf packs/built-in packs/internal` and `git clean -fdX src/charter` after the deletion, or `import charter` and the pack resolver keep passing falsely.
- **Tests to run.** None (the tree is red by design). Evidence for review: `git log --reverse` (pins before deletion), `git diff --stat -M` (renames), and `python tests/_support/base_capture.py --at <base_sha>` reproducing the pins.
- **ATDD (operator ruling 2026-12-18).** Exception granted for WP01–WP04; see spec "Decisions recorded".

## Definition of Done

- [ ] Pinned data committed before the deletion commit (check commit order).
- [ ] Deletion set removed; moves done with `git mv`; build hook, pin and sync script gone.
- [ ] Removed-test map lists every deleted test file with its subject.
- [ ] `kernel` imports with the package absent (`python -c 'import kernel.paths'`).
- [ ] Extractor committed; each pin carries `base_sha`; re-running it at `base_sha` reproduces the pins.
- [ ] Seven retired skills absent and listed in `declared_diffs.json`; lane has no untracked `packs/built-in` or `src/charter` leftovers.

## Risks

- Deleting before the importers are cut leaves the tree red until WP04: expected; reviewers review the diff and the pinned data.

## Reviewer Guidance

Verify the pinned base data were generated from the base revision (commit order), and that nothing outside the deletion set was deleted.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
