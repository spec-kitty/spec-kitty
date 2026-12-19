---
work_package_id: WP04
title: 'Cut 4: retire the migrations the deletion breaks; amend the ledger ADR'
dependencies:
- WP03
requirement_refs:
- FR-006
- FR-007
- FR-019
- SC-003
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T015
- T016
- T017
- T018
- T019
phase: Phase 1 - The cut
scope: codebase-wide
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/upgrade/
create_intent:
- tests/specify_cli/upgrade/test_retirement_upgrade.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/upgrade/**
- src/specify_cli/cli/commands/upgrade.py
- src/specify_cli/cli/commands/migrate_cmd.py
- src/specify_cli/cli/commands/migrate/**
- src/specify_cli/migration/**
- docs/adr/4.x/2026-10-17-1-explicit-migration-ledger.md
- tests/specify_cli/upgrade/**
- tests/upgrade/**
- tests/migrate/**
- tests/architectural/test_migration_order_manifest.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP04 – Cut 4: retire the migrations the deletion breaks; amend the ledger ADR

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

- Every project from 3.2.7 upgrades on the cut tree; the registry imports; retired migrations stay in the audit trail; incumbent governance paths are never rewritten; the ADR says how.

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
- Prepare the workspace only with `spec-kitty agent action implement WP04 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP03 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T015 – Census and classification

Purpose: FR-006 scope rule, research R-03. With the package gone, import the production registry; list every migration that fails, and every migration reading the retired pack (`get_package_asset_root()`, `packs/built-in` paths). Classify each: retire (its effect only serves incumbent governance) or keep (repair the helper it imports). The classification goes into the ADR amendment (T018).

### Subtask T016 – Retire and repair

Purpose: FR-006, FR-007, C-006. Delete retired modules and their `order_manifest.txt` entries; repair kept helpers; never edit a kept shipped migration. `upgrade/assessment.py` and `cli/commands/upgrade.py`, `migrate_cmd.py`, `migrate/**`, `migration/**`: drop deleted-package use.

### Subtask T017 – Floor and history

Purpose: US3. Keep the floor at 3.2.7; re-check `floor.py::_ledger_floor_shortfall` against rc8- and rc9-written ledgers. `migrate ledger` lists retired ids as retired.

### Subtask T018 – Amend the ledger ADR

Purpose: FR-019. Amendment section in `docs/adr/4.x/2026-10-17-1-explicit-migration-ledger.md`: retiring shipped migrations above the floor when their code is retired; history in the ledger; the T015 census and classification; the manifest rule.

### Subtask T019 – Upgrade fixtures

Purpose: SC-003 (reviewer MED). `tests/specify_cli/upgrade/test_retirement_upgrade.py`: projects last upgraded at 3.2.7 (one lacking records for some retired ids), rc8, rc9, each carrying authored governance files; `upgrade` completes; the authored-governance tree is byte-identical before and after the whole upgrade; the production registry imports; `migrate ledger` lists the retired ids derived from the census (not a fixed count); below 3.2.7 refuses `UPGRADE_FLOOR_REFUSED`. Triage `tests/specify_cli/upgrade/**`, `tests/upgrade/**`, `tests/migrate/**` (nightly-only dirs: run locally, record counts).

## Implementation Guidance

Retire by removal; keep history in the ledger.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Repair before census (T015).** `upgrade/migrations/base.py` imports `kernel.activation_ledger_store` at module top; repair it and every shared helper (`_retired_activation`, `charter_pack_paths`, `pack_tiers` users; 15 upgrade files reach the deletion set) **before** classifying, or the census retires everything.
- **FR-019 negative case:** the order-manifest gate fails when a retired id is left in the manifest.
- **FR-007 control** is a ledger holding the census's retired ids (not "the 7").
- **Tests to run:** `tests/architectural/test_migration_order_manifest.py`, `tests/specify_cli/upgrade/`, `tests/upgrade/`, `tests/migrate/`.

- **`spec-kitty migrate` and the global home (WP02 review, cycle 2).** After WP02, `runtime/migrate.py` compares a project's files only against the global home (`~/.kittify/`), which nothing keeps current now that the runtime-asset bootstrap is deleted; it fails safe (files kept, not removed). Decide with evidence whether that comparison still serves any guarantee; if it does not, retire it, and if the answer depends on who owns user-global state, bring it to the coordinator as a question rather than choosing.

## Definition of Done

- [ ] Registry imports with the package absent; order-manifest gate passes.
- [ ] T019 fixtures pass, including byte-identical incumbent governance paths.
- [ ] ADR amendment lists the census.
- [ ] Census run after `base.py` and shared helpers import; FR-019 negative case passes.

## Risks

- A kept migration whose helper you repair must keep its effect: run its own tests.

## Reviewer Guidance

Check no shipped migration was edited; check the retired-id list comes from the census.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
