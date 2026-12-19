# Implementation Plan: Core consumes only

**Branch**: `kitty/mission-core-consumes-only-01MA3P9W` (lands on `feat/core-consumes-only`) | **Date**: 2026-12-18 | **Spec**: [spec.md](./spec.md)
**Input**: Mission specification from `kitty-specs/core-consumes-only-01MA3P9W/spec.md`

## Summary

Delete Core's incumbent governance implementation: the `src/charter` package and its ring in `specify_cli`. Replace each guarantee consumers rely on with the smallest mechanism that serves it. The deletion is the first and largest change. The slices that restore each journey (explicit supply, native delivery, closed-world definitions, the governed seam) are qualified after it.

There are no compatibility shims or bridging infrastructure for the incumbent (C-003). Released RC9 is the operational instrument meanwhile. Evidence and the revised sequence are in Wayfinder PR #74, proposal §9. Every squad finding is dispositioned in [research/post-spec-squad.md](./research/post-spec-squad.md).

## Engineering alignment (planning questions)

No separate planning interview was held. The Operator directed "run the post-spec squad, then plan" and answered every question this plan depends on (spec, "Decisions recorded"). The remaining choices are implementation choices, settled here with their rationale in [research.md](./research.md). None of them is an Operator decision; the one open question that is not Core's (installer placement) is with the Operator through the dispatcher and does not block this plan.

## Technical Context

**Language/Version**: Python 3.11+ (Core CLI). No change to the supported range.
**Primary Dependencies**: typer, rich, ruamel.yaml, PyYAML, `spec-kitty-events` (unchanged). Removed with the package: nothing external (`src/charter` imports only `kernel`). No dependency is added (DIRECTIVE_051: no supply-chain decision in this Mission).
**Storage**: Project files only. The affected files are:
- `kitty-specs/<mission>/mission-type/` (recorded definition);
- `.kittify/mission-types/<id>/` (supplied definitions);
- `.kittify/migration-ledger.jsonl` and `.kittify/migrations/clone-local.jsonl` (ledger);
- `.kittify/charter/charter-service.json` (provider pointer);
- the incumbent `.kittify/charter/*`, reported by existence at upgrade (FR-008) and never read or rewritten.

**Testing**: pytest through `make test-fast` plus the blast-radius rule in CLAUDE.md. New acceptance tests drive the production CLI (subprocess or Typer runner) on fixtures. Each refusal or absence assertion has a positive control on the same fixture (tactic `acceptance-criteria-non-vacuity`). The deleted package is made unimportable in the tests that must prove independence from it. Architectural gates are edited in the same change as the code they pin.
**Target Platform**: Linux, macOS and Windows, as today (`ci-windows.yml` stays).
**Project Type**: single (CLI)
**Performance Goals**: CLI start-up no slower than the base revision. Removing about 98k lines from the import graph should make it faster; the cut records the measurement and does not assert a gain. A governed consultation reports or refuses within 3 s (NFR-002).
**Constraints**:
- Nothing on `main` (C-008).
- #8333 and #8334 untouched (C-002).
- No Charter release required (C-001).
- Shipped migrations are not edited, only retired (C-006).
- No new suppression; function complexity ≤ 15 (NFR-004).

**Scale/Scope**: measured on the Mission branch, `508cf25`.
- `src/charter`: 77,154 lines.
- The ring, about 21,800 lines: `charter_runtime` 4,673, `charter_packs` 2,843, `charter_pack_synthesizer` 1,320, `mission_step_contracts` 886, `cli/commands/charter` 12,116; plus `specify_cli/drg_writers/`, `kernel/activation_ledger_store.py`, `kernel/charter_pack_paths.py`, `kernel/pack_tiers.py` and `lanes/lane_packs.py` (WP01 T003).
- Outside importers: 126 files.
- Tests of the removed code: about 120k lines.

## Charter Check

*GATE: must pass before Phase 0 research. Re-checked after Phase 1 design.*

Core's charter (`.kittify/charter/charter.md`) and CLAUDE.md, against this plan:

| Rule | How the plan meets it |
|---|---|
| Single canonical authority (DIRECTIVE_044) | One source of Mission Type definitions (the recorded copy). One retirement path for migrations (the ledger's retired records, through an ADR amendment, FR-019). Error codes are added to their existing owners (NFR-003) |
| Shipped migrations are never edited | Retired by removal with history kept (FR-006, FR-019); none is edited |
| Architectural gate discipline | `test_layer_rules`, `test_pyproject_shape`, `test_packaging_safety` and `ci-module-registry.yml` change in the same change as the package removal. The `charter` layer leaves the enforced chain, which becomes `kernel <- {runtime, mission_runtime} <- specify_cli` once WP03 retires `glossary` (Operator round 7). No gate is disabled; each gate that pinned the removed layer is rewritten or retired with it |
| ATDD-first, purpose before proxy | **Architect-approved waiver of strict ATDD-first for this Mission (Operator, 2026-12-18; spec Decisions recorded).** WP01–WP04 rely on the baseline pinned before deletion and WP05's qualification checks; WP06–WP10 use test-first where it gives design feedback or stronger evidence. The named evidence checks stay (including FR-017, FR-014's inverse case), each naming its base and showing the behavioural failure reason. Acceptance tests drive the production entry point. Tests that pinned the incumbent's wording or structure are retired with it, never kept green by shims |
| Test policy (blast radius, no full suite in Mission work) | Per work package: `make test-fast`, the owning subsystems' directories, and the specific architectural gate files touched (`NO_FULL_HEAVY_SUITES_IN_MISSION`) |
| Terminology | "Mission", never "feature". The overloaded word "charter" is named by sense (spec Domain Language) |
| ruff, mypy, format gates | Zero new findings; `make format-check-files` on touched files |
| Draft-PR-first, operator merges | Work lands on `feat/core-consumes-only` through the Mission; the PR to `main` is a draft for the operator |
| No version numbers in scope | **Overridden for this Mission by Operator ruling (2026-12-18):** WP10 sets the project to 4.0.0 so the consolidated migration is selected (the registry treats the installed version as an upper bound) |

**Status: passes with two recorded Operator rulings** (the ATDD-first waiver and the version-rule override above). One recorded tension, not a violation: the charter's own "Charter Activation and Doctrine Integrity Model" section, and CLAUDE.md's matching sections, describe the machinery this Mission removes. They are rewritten in the documentation concern (IC-09), not kept as stale guidance.

## Project Structure

### Documentation (this Mission)

```
kitty-specs/core-consumes-only-01MA3P9W/
├── spec.md
├── plan.md               # this file
├── research.md           # Phase 0
├── data-model.md         # Phase 1
├── quickstart.md         # Phase 1
├── contracts/
│   └── cli-surface.md    # Phase 1: commands, flags and refusal codes
├── occurrence_map.yaml   # bulk-edit classification
├── research/post-spec-squad.md
└── tasks.md              # /spec-kitty.tasks, not this command
```

### Source Code (repository root)

```
src/
├── charter/                       # DELETED (77k lines)
├── kernel/                        # receives: hasher, charter path constants, severity order (IC-02)
├── runtime/next/
│   ├── mission_definition.py      # the only executor input; closed-world reader (IC-05, IC-07)
│   ├── prompt_builder.py          # loses local governance resolution; keeps provider answer (IC-03, IC-08)
│   ├── runtime_bridge_io.py       # loses the incumbent template path (IC-03)
│   └── decision.py                # loses the charter exception import (IC-03)
├── specify_cli/
│   ├── charter_runtime/ charter_packs/ charter_pack_synthesizer/ mission_step_contracts/   # DELETED
│   ├── cli/commands/charter/      # reduced to the thin `charter context` (IC-08)
│   ├── core/governance_provider.py        # provider states; absent on_unavailable == refuse for input-requiring operations (IC-08)
│   ├── core/mission_creation*.py          # recorded/supplied definition only (IC-05)
│   ├── invocation/                         # record-only dispatch (IC-06)
│   ├── review/gate_bindings.py            # one interim constant (IC-06)
│   ├── skills/ tool_surface/              # Core shells; Core-owned assets moved in (IC-02, IC-07)
│   ├── upgrade/                            # retired migrations, consolidated migration, in-flight stop (IC-04)
│   └── assets/                             # NEW home of Core's operating skills and scaffold templates (IC-02)
├── glossary/                      # retired from Core by WP03 (Operator round 7)
hatch_build.py                     # build hook removed (IC-01)
packs/built-in.source.yaml, scripts/sync_packs.py, lanes/lane_packs.py   # DELETED (IC-01)
tests/charter/, tests/charter_offering/, tests/charter_pack_synthesizer/, ...   # DELETED with their code
tests/architectural/{test_layer_rules,test_pyproject_shape,...}.py, tests/conftest.py   # edited in the cut
docs/adr/4.x/2026-10-17-1-explicit-migration-ledger.md   # amended (FR-019)
```

**Structure Decision**: single project. No new top-level package. Core-owned assets move under `src/specify_cli/assets/`, and utilities under `src/kernel/` (research R-04).

## Complexity Tracking

No unjustified Charter Check deviation. The two deviations are Operator rulings recorded in the spec's Decisions: the ATDD-first waiver (a technique, not the assurance obligations) and the version-number override (4.0.0, WP10).

## Implementation Concern Map

> These are concerns, not work packages. `/spec-kitty.tasks` turns them into work packages.
>
> *Decomposition (2026-12-18, after the post-tasks squad):* IC-01, IC-02, IC-03 and the registry half of IC-04 form phase 1, the cut (WP01–WP05, codebase-wide, cut first; research R-01). IC-05, IC-07, IC-08, the in-flight half of IC-04, and IC-09 are phase 2 (WP06–WP11).

### IC-01 — Remove the package, the built-in pack pin and the build hook

- **Purpose**: the retirement itself. After it, the source tree, the wheel and the CLI carry no capability of the deleted package.
- **Relevant requirements**: FR-001, FR-002, NFR-001, SC-001
- **Affected surfaces**:
  - `src/charter/**`, the ring modules (plan tree above);
  - `hatch_build.py`, `packs/built-in.source.yaml`, `scripts/sync_packs.py`, `lanes/lane_packs.py`, `Makefile` (`sync-packs`);
  - `pyproject.toml` (packages, data globs);
  - tests: the architectural gates, `tests/conftest.py` (pin guard, charter plugins and seams), `.github/ci-module-registry.yml` (charter rows);
  - tests of deleted code.
- **Sequencing/depends-on**: IC-02 and IC-03 must land in the same change, or the tree does not import.
- **Risks**: the biggest single change in the Mission, so it is reviewed as "orphan, then delete" commits. A hidden import sends a command to `ModuleNotFoundError`; the capability census (research R-02) and the CLI-tree smoke test catch it.

### IC-02 — Move what Core owns out of the package first

- **Purpose**: Core's own delivery assets and utilities survive the deletion.
- **Relevant requirements**: FR-018
- **Affected surfaces**:
  - from `src/charter/offering/skills/`: the operating skills (`spec-kitty-*`, `spk-run-*`, `spk-gate-*`, `spk-admin-*`, `spk-start-*`, `spk-integrate-*`), and for now every other skill Core installs today (research R-05);
  - from `src/charter/offering/templates/`: the scaffold templates (`AGENTS.md`, `agent-file-template.md`, `claudeignore-template`, `structure/`);
  - `src/charter/offering/schemas/occurrence-map.schema.yaml`;
  - `src/charter/hasher.py`;
  - the charter path constants, `SEVERITY_ORDER`, `activation/invocation_context.py`;
  - `missions/models` used by `specify_cli/mission.py`.
- **Sequencing/depends-on**: none. It precedes IC-01's deletion within the same branch.
- **Risks**: moving a skill Core installs changes nothing a user sees. That is checked by an `init` byte comparison of the skill and scaffold set.

### IC-03 — Cut the execution path's imports

- **Purpose**: `init`, `create`, `next`, `implement`, `review`, `accept`, `consolidate` and `doctor` start and run without the package.
- **Relevant requirements**: FR-001, FR-003, FR-012 (local branch removed)
- **Affected surfaces**: the about 90 importer files (census R-02). The first chokepoints:
  - `runtime/next/decision.py:29`;
  - `prompt_builder.py` (9 module-level imports and the SPDD path);
  - `runtime_bridge_io.py`, `runtime_bridge_composition.py` (incumbent template path);
  - `runtime/resolver.py` (asset tiers);
  - `doctor` (`_profile_health_render.py` and the `charter-packs` checks);
  - `tool_surface/profiles`, `skills/catalog.py` (pack skills);
  - `upgrade/assessment.py`;
  - `glossary/**` (whole package, WP03, Operator round 7);
  - `dossier/*` (expected-artefact manifest).
- **Sequencing/depends-on**: with IC-01.
- **Risks**: answering "none" where the incumbent answered something. Each call site is classified in the occurrence map (`manual_review` for `src/**`).

### IC-04 — Upgrade, migrations and incumbent state

- **Purpose**: every project from 3.2.7 upgrades. Incumbent governance paths are reported by existence at upgrade and never rewritten; nothing refuses on them (round-4 ruling). In-flight Missions stop the upgrade until the operator chooses.
- **Relevant requirements**: FR-006, FR-007, FR-008, FR-009, FR-010, FR-019, SC-003, SC-006
- **Affected surfaces**:
  - `src/specify_cli/upgrade/migrations/` (retired modules and manifest entries; the consolidated migration if needed);
  - `upgrade/` (the in-flight stop, the salvage path);
  - `upgrade` output: the informational incumbent-paths notice (existence only; no detection in `core/governance_provider.py`);
  - the ledger ADR amendment.
- **Sequencing/depends-on**: the census (R-03) depends on IC-01's final deletion set. It lands in the cut, because the registry must import.
- **Risks**: the floor-shortfall rule in `upgrade/floor.py` assumes no release at or below the floor writes the ledger; it is re-qualified with rc8 and rc9 fixtures. The salvage path must not make up a definition: it only records one the operator supplies, marked as late.

### IC-05 — Explicit supply and the recorded definition as the only input

- **Purpose**: an ungoverned project runs a Mission from a definition the operator names.
- **Relevant requirements**: FR-003, FR-004, FR-005, SC-002
- **Affected surfaces**:
  - `runtime/next/mission_definition.py` (an archive reader alongside the directory reader);
  - `core/mission_creation*.py`;
  - `cli/commands/init.py` and a new `mission-type add` command (contracts);
  - `runtime_bridge_io.py` (frozen definition only).
- **Sequencing/depends-on**: IC-01 and IC-03.
- **Risks**: none structural. The journey test pins Open Packs at a revision (R-07).

### IC-06 — Dispatch, the Op trail and the review gate without the engine

- **Purpose**: keep G-8 and G-7.
- **Relevant requirements**: FR-015, FR-016
- **Affected surfaces**:
  - `invocation/executor.py`, `invocation/router.py` (profile routing removed), `cli/commands/dispatch.py`, `profile_invocation`;
  - `review/gate_bindings.py` (one interim constant), `cli/commands/agent/tasks_move_task_gates.py`.
- **Sequencing/depends-on**: IC-01 and IC-03.
- **Risks**: the gate binding must stay fail-open as today and apply only to code-producing Missions, which is exactly where it applies today: only `software-dev`'s step contract binds it (research R-06).

### IC-07 — Native delivery from Core shells and closed-world definitions

- **Purpose**: every harness gets working commands; definitions run as written.
- **Relevant requirements**: FR-011, FR-013, FR-014, SC-005
- **Affected surfaces**:
  - `skills/command_installer.py`, `command_renderer.py` (shells from Core assets, not pack `mission-steps`);
  - `tool_surface/*`;
  - `mission_definition.py` (closed-world key sets; the code-producing derivation);
  - `charter/offering/missions/capabilities.py`'s consumers (`mission_type_profiles` callers), which move to the definition.
- **Sequencing/depends-on**: IC-05.
- **Risks**: the shells must not reproduce authored step guidance (the ADR-0007 boundary). The shell content is "how to drive Core"; the step body comes from the recorded definition at runtime.

### IC-08 — Governed seam and the thin guidance command

- **Purpose**: D-3 behaviour against a contract double; R-3 applied.
- **Relevant requirements**: FR-012, FR-017, NFR-002, SC-004
- **Affected surfaces**: `core/governance_provider.py`, `prompt_builder.py`, `cli/commands/agent/workflow_executor.py`, `next_cmd.py`, `cli/commands/charter/context.py` (reduced).
- **Sequencing/depends-on**: IC-03. It must stay mergeable with #8334 (C-002): this concern changes behaviour, not the provider interface #8334 implements.
- **Risks**: a merge conflict with #8334 in `governance_provider.py`. Whichever lands second rebases.

### IC-09 — Documentation and stated losses

- **Purpose**: users and maintainers are told what ended and what replaces it.
- **Relevant requirements**: squad dispositions §2 row 14, §4 rows 23 and 25
- **Affected surfaces**:
  - `docs/changelog/unreleased/` (removed commands, ended capabilities, the in-flight path and the incumbent-governance notice and re-authoring route, the RC9 instrument);
  - Core's `CLAUDE.md` sections on charter activation, packs and template source;
  - the relevant `docs/` pages.
  - `.kittify/charter/charter.md` is the maintainers' to amend; the plan names it and does not edit it.
- **Sequencing/depends-on**: the other concerns.
- **Risks**: none.
