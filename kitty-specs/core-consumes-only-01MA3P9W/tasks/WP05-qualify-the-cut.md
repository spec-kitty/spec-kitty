---
work_package_id: WP05
title: 'Cut 5: gates, CI and qualification of the cut tree'
dependencies:
- WP04
requirement_refs:
- FR-001
- FR-002
- NFR-001
- NFR-004
- SC-001
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T020
- T021
- T022
- T023
phase: Phase 1 - The cut
scope: codebase-wide
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: implementer-ivan
authoritative_surface: tests/architectural/
create_intent:
- tests/architectural/test_governance_package_absent.py
execution_mode: code_change
model: ''
owned_files:
- tests/architectural/**
- tests/conftest.py
- tests/_support/**
- tests/cross_cutting/packaging/test_packaging_safety.py
- .github/**
- scripts/**
- src/specify_cli/.contextive/**
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP05 – Cut 5: gates, CI and qualification of the cut tree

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

- The cut tree is qualified: gates describe the new module set, CI runs, the wheel builds and installs, no capability of the deleted package survives, the journeys pass after the deletion.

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
- Prepare the workspace only with `spec-kitty agent action implement WP05 --mission core-consumes-only-01MA3P9W --agent <name>`; never hand-pick a base branch.

**Dependencies**: WP04 (a claim gate: they must be approved or done).

## Subtasks & Detailed Guidance

### Subtask T020 – Rewrite the architectural gates

Purpose: plan Charter Check. `tests/architectural/test_layer_rules.py` and `conftest.py` (`landscape`: `kernel <- {runtime, mission_runtime} <- specify_cli`, `glossary` having been retired by WP03), `test_pyproject_shape.py`, `tests/cross_cutting/packaging/test_packaging_safety.py` (no packs ship); the ~30 charter-specific gates in `tests/architectural/` are rewritten if they still guard something, else retired with a reason; `tests/conftest.py` and `tests/_support/**` lose charter plugins, seams and the pin guard.

### Subtask T021 – CI and scripts

Purpose: the pipeline runs. `.github/ci-module-registry.yml` (charter rows and gates), `.github/workflows/ci-router.yml`, `ci-nightly.yml`, `packs.yml` (retire), `release.yml`, `.github/ci-shard-timings.json`, `ci-foreign-coverage-baseline.json`, `scripts/ci/packaging_scope.py`, `scripts/ci/consumer_census.py`, `scripts/dev/cloud-session-setup.sh`, `scripts/doctrine/inline_reference_inventory.py`, `src/specify_cli/.contextive/governance.yml`.

### Subtask T022 – Capability evidence

Purpose: FR-001, NFR-001, SC-001 (reviewer HIGH 1–3). `tests/architectural/test_governance_package_absent.py`:
(a) a name-based tripwire: no module in the built wheel defines the entry points in `deletion_set.json` (stated as a tripwire, not as proof);
(b) the CLI tree equals `cli_tree_base.json` minus (`removed_commands.json` ∪ `removed_commands_post_t001.json`) plus `added_commands.json` exactly — an undeclared loss fails;
(c) capability evidence: a project holding every incumbent governance path of the fixed list (data-model.md) plus other incumbent material (generated `.kittify/charter/governance.yaml`, `directives.yaml`, `references.yaml`, a `packs/` directory), each carrying a sentinel, gives the same full `next`, `charter context` and `agent action implement` output as a project without it, and the sentinel never appears (FR-001's third check, SC-004, US4 scenario 2); control: on the base revision (the Mission's start revision, recorded as `base_sha` by WP01 T001) the sentinel appears.
(a) and (b) fail on the base revision.

### Subtask T023 – Qualify after the deletion

Purpose: reviewer HIGH 6. On the cut tree: build the wheel, install it into a fresh venv, run every command's `--help`; assert no `charter/` and no `packs/built-in/` in the wheel and no build hook in `pyproject.toml`; `init` for claude/codex/opencode from the installed wheel matches the golden hashes from WP01 except the declared differences (no `activation.yaml`, removed commands); run `make test-fast`, `tests/integration/test_recorded_mission_definition_journey.py`, `tests/next/test_recorded_definition_only.py`, the WP04 upgrade fixtures and the architectural gates; record counts.

## Implementation Guidance

Rewrite gates that still guard something; retire those whose only subject is gone, with reasons. Do not disable a gate to get green.

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md` and `research/post-spec-squad.md` §6. These bind; where they differ from the subtasks above, they win.

- **Command-tree rule (T022b):** `tree == base − (removed ∪ post-T001) + added`, reading `removed_commands.json` (never regenerated), `removed_commands_post_t001.json` (Operator-ruled later removals) and `added_commands.json` (phase 2 appends).
- **Capability evidence scope (T022):** state which part of NFR-001 each check covers; extend (c) to `charter context` and `agent action implement` output; (a) is a name tripwire and is not counted as FR-001 evidence. Report the residual (a capability reintroduced under a new name that touches no prompt) in the PR.
- **Skills scan:** the removed-command scan covers `src/specify_cli/assets/skills/` as well as shells.
- **Catch-all census (T020):** every remaining importer of the deletion set (about 166 test files were unassigned) is repaired or retired with a `removed_tests.json` entry of kind `retired`.
- **`pyproject.toml`:** WP01 owns it, but WP05 may adjust `requests`/`charset-normalizer` justification and `test_pyproject_shape.py` (phase 1 is codebase-wide).
- **`init` seeding** of the migration ledger works (WP04 repaired the registry).
- **NFR-004:** grep the added lines for `noqa` / `type: ignore`; `ruff check --select C901` over touched files.
- **Diff coverage:** run diff-cover locally against the merge-base with `main` using the module tests' coverage; list uncovered changed lines and changed files with no measurement; cover with behaviour tests or escalate. No coverage-only tests.
- **Fresh clone:** run T023 from a fresh clone of the lane branch, not the lane checkout.
- **Review gate:** the pre-review gate only warns (`fail_on_pre_review_regression` unset); reviewers of WP01–WP04 saw no test evidence by design.
- **Tests to run:** `tests/architectural/test_layer_rules.py`, `test_pyproject_shape.py`, `tests/cross_cutting/packaging/test_packaging_safety.py`, the governance-absent gate, `make test-fast`; never `tests/architectural/` as a whole.

- **Post-T001 removals.** The tree check is `tree == base − (removed_commands.json ∪ removed_commands_post_t001.json) + added_commands.json`; the post-T001 file holds Operator-ruled removals made after the pin (the glossary group, WP03), each with its ruling.

## Definition of Done

- [ ] T022 (a)–(c) pass, and (a)/(b) and (c)'s control fail on the base revision.
- [ ] T023 run recorded with counts; CI workflows reference no deleted path.
- [ ] Command-tree rule uses removed and added lists; skills scan included.
- [ ] NFR-004 check and local diff-cover run recorded in the WP history.

## Risks

- CI changes can only be fully verified on a pushed branch: run what can be run locally and list the rest.

## Reviewer Guidance

Check (b) uses the pinned removal list, not a computed one; check (c) compares full prompts with sentinels.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
