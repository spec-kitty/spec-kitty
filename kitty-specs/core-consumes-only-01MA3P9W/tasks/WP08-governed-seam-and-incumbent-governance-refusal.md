---
work_package_id: WP08
title: Governed seam and the thin guidance command
dependencies:
- WP05
requirement_refs:
- FR-012
- FR-017
- NFR-002
- NFR-003
- SC-004
- FR-020
planning_base_branch: feat/core-consumes-only
merge_target_branch: feat/core-consumes-only
branch_strategy: Planning artifacts for this mission were generated on feat/core-consumes-only. During /spec-kitty.implement this WP may branch from a dependency-specific base, but completed changes must merge back into feat/core-consumes-only unless the human explicitly redirects the landing branch.
subtasks:
- T032
- T033
- T043
- T045
- T046
phase: Phase 2 - Replacement
history:
- at: '2026-12-18T05:46:43Z'
  actor: system
  action: Prompt generated via /spec-kitty.tasks
agent_profile: python-pedro
authoritative_surface: src/specify_cli/core/governance_provider.py
create_intent:
- src/specify_cli/cli/commands/agent/profile.py
- tests/core/provider_double.py
- tests/integration/test_governed_seam.py
execution_mode: code_change
model: ''
owned_files:
- src/specify_cli/core/governance_provider.py
- src/specify_cli/core/mission_creation.py
- src/specify_cli/cli/commands/charter/**
- src/specify_cli/cli/commands/next_cmd.py
- src/specify_cli/cli/commands/agent/workflow.py
- src/specify_cli/cli/commands/agent/workflow_executor.py
- src/specify_cli/cli/commands/agent/mission_create.py
- src/runtime/next/prompt_builder.py
- src/runtime/next/runtime_bridge.py
- src/runtime/next/runtime_bridge_engine.py
- tests/core/test_governance_provider.py
- tests/core/provider_double.py
- tests/integration/test_governed_seam.py
- src/specify_cli/services/policies.py
- src/specify_cli/cli/commands/agent/profile.py
role: implementer
tags: []
task_type: implement
tracker_refs: []
---

# Work Package Prompt: WP08 – Governed seam and the thin guidance command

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

- D-3 holds against a contract double: operations requiring the provider's input refuse while it is unavailable (absent `on_unavailable` == `refuse`), inspection and recovery stay usable, one step-scoped consultation happens before the advance, and `charter context` answers nothing locally.
- FR-008's refusal is retired (Operator, round 4): incumbent governance paths are only reported by `upgrade` (WP10). This WP builds no incumbent detection, predicate, seeds or refusal code.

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

### Subtask T032 – The provider states (R-3 as refined by the `on_unavailable` ruling)

Purpose: FR-017. Operator's ruling (dispatcher, 2026-12-18; spec Decisions recorded; open-kitty/wayfinder#83): "distinguish operational failure handling from governance exemptions. Core may own the former, not the latter. For the current integration, absence and explicit `refuse` should have equivalent semantics for operations requiring the unavailable input. Unrelated inspection and recovery remain usable."

- Operations requiring the provider's input (create; next, implement, review) refuse while the provider is unavailable, whether `on_unavailable` is absent or `refuse`.
- An explicit provider refusal refuses; an unreadable pointer is unavailable.
- `status`, `doctor`, `upgrade`, `migrate ledger` and `charter context` (reporting the unavailability) stay usable on the same fixture.
- Core adds no policy keys and no exemption semantics. Do not implement a `report`/"proceed with the gap" mode; record it as referred to Charter/First Contact (wayfinder#83).
- Creation needs the provider's definition and refuses until #8334 supplies one; SC-004's create case is covered by that refusal (settled in squad §5 row 21).

### Subtask T033 – Thin `charter context` and the bound

Purpose: FR-012, NFR-002. `charter context` answers from the provider or "no provider established"; sentinel fixture, base-revision control. A contract double that answers, refuses, hangs until released, and counts calls; the 3 s bound measured through the CLI so production code enforces the timeout; at most one consultation per operation.

### Subtask T043 – One step-scoped consultation, before the advance

Purpose: governed work never silently proceeds as ungoverned (input from SG-3 via the dispatcher, 2026-12-18). Today `next` asks a project-level question before advancing and the prompt builder asks the step's question after the run has advanced. A refusal or failure at the second question only reaches the prompt: it is not announced to the operator and not refused under `on_unavailable: refuse`. `implement`/`review` ask twice.

Steps:
- Resolve the step first.
- Ask the provider once, for that step, before the run advances.
- Apply refusal or unavailability (T032) to that one answer.
- Then advance and render the same answer into the prompt.

No second consultation (NFR-002: at most one per operation).

Tests:
- With a double that answers the project question but refuses the step question, `next` refuses before advancing, and the run state is unchanged.
- `implement` and `review` consult once (the counting double).

### Subtask T045 – `agent profile show` through the provider (FR-020)

Add `spec-kitty agent profile show <id>` (human and `--json`). Governed: read the profile in force in the pointer's activation through the provider seam (Charter `GET /api/v1/activations/{activation}/artifacts/agent_profile/{id}`); add that one read to `core/governance_provider.py` beside `consult`, keeping existing public functions stable (C-002). No provider: "no provider established" with the stable code `CHARTER_PROVIDER_NOT_ESTABLISHED`, which `charter context` (FR-012) also uses, added to the provider states family (NFR-003), non-zero exit. Unavailable: the `CHARTER_*` code, refuse (on_unavailable ruling). No local store, list or browse. Append both `agent profile` (group) and `agent profile show` to `tests/architectural/data/added_commands.json` (WP06 creates it and runs before WP08 in lane order; if it is absent, create it; WP05's rule is `tree == base − removed + added`, and `removed_commands.json` holds both). Tests with the contract double: answers, absent, unavailable; an ungoverned fixture with a stale local profile and a sentinel never shows the sentinel.

### Subtask T046 – `analyze` without a provider; Charter launch residue

- Core delivers `analyze` the governance it consults through T043's consultation (one complementary route among direct Charter consultation and native guidance; Operator qualification 2026-12-19). When no provider is established, **only the analyze step** (step id `analyze` in the recorded definition) renders the line "No provider established: no governance alignment checked." (Operator ruling, round 6: analyze only; other ungoverned steps stay silent, `render(NotEstablished)` keeps returning None). This is a step-specific rule in Core keyed on the step id, chosen by the Operator knowing it is not a declared capability (FR-014 tension recorded in spec Decisions). Test: ungoverned `next` at the analyze step shows the line; another ungoverned step does not; governed shows the provider's answer instead. Core holds no alignment or severity rule.
- `analysis_report.py` keys report staleness on `charter.yaml`/`charter.md` (incumbent paths no longer consumed). Drop them as staleness inputs: governed staleness follows the provider's answer, not local files.
- Remove the never-enabled `CHARTER_SERVICE` launch policy and `_charter_service_args` from `src/specify_cli/services/policies.py`, and any test pinning it; write and read service policies unchanged.

## Implementation Guidance

Keep `governance_provider.py`'s public functions stable for #8334 (C-002).

## Pre-implement squad remediations (2026-12-18)

Sources: `analysis-report.md`, `research/post-spec-squad.md` §6–§7. These bind.

- **Base revision for retained evidence checks:** the WP05-approved tip of `feat/core-consumes-only` (the qualified tree), recorded by SHA in the WP history.
- **FR-017 / T043 evidence (retained under the ATDD waiver):** show the "step refusal leaves run state unchanged" test failing on that base for the behavioural reason (the run advances, then asks), not by import error or missing code; record the run.
- **T032 evidence:** the unavailable double with `on_unavailable` absent refuses exactly as with `refuse`; a control shows `status` and `doctor` run on the same fixture.
- **NFR-002:** the 3 s bound is enforced in `src/`, measured through the CLI with a hanging double.
- **Ownership:** `prompt_builder.py` and the advance path (`runtime_bridge.py`, `runtime_bridge_engine.py`) are this WP's; `runtime_bridge_cores.py` and `runtime_bridge_composition.py` are WP07's (out-of-map edit with rationale if needed).
- **Tests to run:** `tests/core/test_governance_provider.py`, `tests/integration/test_governed_seam.py`, `tests/next/`, `tests/runtime/`, and the test files of every module touched.

- **Charter launch residue (Operator ruling 2026-12-18: Charter retires native-image and ships a JVM jar; Charter's own installer provisions it).** Remove the `CHARTER_SERVICE` launch policy recorded "for shape only" (`launchable=False`) in `src/specify_cli/services/policies.py`, with its `_charter_service_args` and any test that pins it. This Mission adds no Core-managed start and no Charter pin or provisioning; Charter is reached through the pointer. A Core- or aggregator-managed start stays a permitted future arrangement (Wayfinder strategic direction, 12 December), deferred, not foreclosed (Operator, 2026-12-19). Keep the write and read service policies unchanged.

- **`analyze` and governance (Operator ruling 2026-12-18, round 5).** Core delivers `analyze` the governance it consults through this WP's one step-scoped consultation (T043), like any other step (not the only route: Operator qualification 2026-12-19). Ungoverned: its report says plainly "no provider established: no governance alignment checked". Core keeps no charter-alignment or severity rule of its own; a rule such as "governance conflicts are CRITICAL" lives in the governance material the provider returns.
- **Thin profile read (Operator ruling 2026-12-18, round 5).** Add `spec-kitty agent profile show <id>`: governed, it asks the provider for that profile and prints it (human and `--json`); with no provider it says "no provider established" and exits non-zero with `CHARTER_PROVIDER_NOT_ESTABLISHED`; an unavailable provider follows the `on_unavailable` ruling (refuse). No local profile store, no list or browse. Append both `agent profile` (group) and `agent profile show` to `tests/architectural/data/added_commands.json` (see T045). Test with the contract double: provider answers, provider absent, provider unavailable.

- **Complementary routes (Operator qualification, 2026-12-19).** T043 is how Core delivers the governance it consults for a step; it is not the exclusive route. Rendered guidance must not tell the agent that Core's rendering is the only governance it may use, nor discourage consulting Charter directly or using native guidance. The analyze no-provider line states only that *Core* checked no alignment; it does not claim no governance exists elsewhere. Severity and alignment semantics stay in governance material.

## Definition of Done

- [ ] FR-012, FR-017, NFR-002 tests pass with controls, through the CLI.
- [ ] No incumbent-governance detection, seeds or refusal code exist in Core.
- [ ] T043's base-revision run is recorded with the behavioural failure reason.
- [ ] T045: `agent profile show` tests pass with the double (answers, absent, unavailable, sentinel control); both paths in `added_commands.json`.
- [ ] T046: ungoverned analyze guidance carries the no-alignment line (test); `CHARTER_SERVICE` gone.

## Risks

- Merge conflict with #8334: whichever lands second rebases.

## Reviewer Guidance

Check absent and explicit `refuse` behave the same; check the timeout is enforced in production code; check no `report` mode or incumbent detection was added.

## Activity Log

- 2026-12-18T05:46:43Z – system – Prompt created.
