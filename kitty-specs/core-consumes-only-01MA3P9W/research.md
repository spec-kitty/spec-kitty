# Research: Core consumes only (Phase 0)

The evidence behind the spec is in Wayfinder PR #74, proposal §9, and in the squad record [research/post-spec-squad.md](./research/post-spec-squad.md). This file records the implementation decisions the plan rests on, in the format Decision / Rationale / Alternatives.

## R-01 Cut first, as a short sequence of codebase-wide work packages

- **Decision**: the cut is phase 1, before any replacement work:
  - WP01 pins the base-revision data, then deletes the package and its ring and moves Core's own assets with `git mv`;
  - WP02 makes the execution path import and run again;
  - WP03 does the same for delivery and tooling;
  - WP04 retires the migrations the deletion breaks;
  - WP05 rewrites the gates and qualifies the cut tree.

  They run as a strict sequence on one lane, declared codebase-wide. The tree may be red from WP01 until WP05. Replacement behaviour (explicit supply, closed-world definitions, the governed seam, shells, in-flight handling, docs) follows in phase 2, on the qualified tree.
- **Rationale**: the Operator's correction (removal before replacement), RC9 as the instrument, and the post-tasks squad. An earlier breakdown cut importers subsystem by subsystem while the package still existed. That kept the old and new code side by side for eight work packages, needed duplicate asset trees, and left about 280 tests and seven importers with no owner. Its import-blocked acceptance tests could not pass before the end (research/post-spec-squad.md §5).
- **Alternatives**:
  - *Strangle import by import with the package present*: rejected for the reasons above.
  - *One literal change*: rejected, because it cannot be reviewed alongside the replacement work.
  - *A stub `charter` package*: rejected as a shim.

## R-02 Census of what imports the package

- **Decision**: the first step of the cut regenerates the census, so it is measured, not estimated. It lists:
  - every module outside `src/charter` that imports it, top-level or lazily, with the modules reached;
  - the start-up path, found by blocking the import and running every command's `--help`.

  The result goes into `occurrence_map.yaml` as `manual_review` entries for `src/**`. The capability check of FR-001 is a symbol census over the wheel: the activation, DRG, synthesis and pack-registration entry points must be absent. It is paired with a CLI command-tree diff against the base revision.
- **Rationale**: a name-only check passes a rename (squad §4 row 2).
- **Alternatives**: *reuse the BDtH counts*: rejected. They were taken at `8d34df67`.

## R-03 Which migrations retire

- **Decision**: a migration is retired when the production registry cannot import it with the deleted package blocked, or when it reads the retired pack's files. Exception: a shared helper it imports (for example `skills.command_installer`) is repaired in the cut and still serves migrations whose effect is needed. For those, the migration stays registered.
- **Observed at `508cf25`**:
  - 7 modules import the package directly;
  - at least 5 more reach it or the retired pack through `_retired_activation`, `skills.command_installer`, `kernel.charter_pack_paths`, `pack_tiers` and `get_package_asset_root()`.
- **Effects**: the consolidated migration targets 4.0.0 and carries only effects post-retirement Core needs. The candidate today is removing pack-rendered command copies of removed commands (FR-011). It never touches incumbent governance paths.
- **Rationale**: the guarantee is an upgrade path and an audit trail, not the incumbent's transforms (squad §4 rows 3, 5, 6).
- **Alternatives**:
  - *Raise the floor to rc9*: superseded by the Operator's answer.
  - *Tombstones*: rejected. The ledger's retired records already keep history.

## R-04 Where moved code lives

- **Decision**:
  - utilities go to `src/kernel/`: `hasher` as `kernel/hasher.py`, the path constants into `kernel/paths`, `SEVERITY_ORDER` beside its consumer;
  - Core assets go to `src/specify_cli/assets/`: `skills/`, `templates/`, `schemas/occurrence-map.schema.yaml`;
  - `invocation_context` goes to `src/runtime/`.
- **Rationale**: these are the layers that consume them. `kernel` already received repository-root resolution and encoding recovery (`87e2ae84`, `8f0c79d0`).
- **Alternatives**: *a new `core_assets` package*: rejected. It needs a new layer in the enforced chain for no benefit.

## R-05 Which skills move

- **Decision**: every skill directory Core installs today moves unchanged, so `init`'s output is unchanged. Splitting independently useful skills into Open Packs is Open Packs' work (proposal §4.10) and outside this Mission.
- **Rationale**: no consumer-visible change rides on the deletion. The boundary question is real but separable.
- **Alternatives**: *move only the operating skills now*: rejected. It removes skills users have before Open Packs carries them.

## R-06 The review gate binding

- **Decision**: `review/gate_bindings.py` keeps exactly one binding as a constant: `in_progress->for_review` → `spec-kitty-pre-review`, fail-open. It applies to code-producing Missions (R-10). That is exactly where it runs today: only `software-dev`'s review step contract binds it (`built_in_step_contracts/review.step-contract.yaml`; `plan-review` binds no transition), and no type id is named. It is marked in code and docs as interim until the lifecycle transfer (R-1).
- **Rationale**: it keeps G-7 without a governance graph, and adds no lifecycle rule (Event Horizon D-7).
- **Alternatives**: *read the binding from the definition*: rejected for now. That is the lifecycle transfer (R-1), and Charter ADR-0089 is Proposed.

## R-07 Pinned Open Packs revision for qualification

- **Decision**: the journey and closed-world tests use Open Packs at a pinned SHA, `4e4b2c2` or the latest at work-package start, recorded in the test fixture. Pinning is a test-fixture fact, not a Core runtime pin, because Core fetches nothing.
- **Rationale**: Open Packs will add a lifecycle reference (Event Horizon L-1/L-2). FR-013 will then refuse those types, and the tests must say which revision they qualified.
- **Alternatives**: *vendor Open Packs into Core*: rejected (I-2).

## R-08 Explicit supply interface

- **Decision**: two commands accept a directory or a `.tar.gz` / `.zip` archive containing one or more mission-type directories:
  - `spec-kitty init --mission-type <path> [--mission-type <path> …]`;
  - `spec-kitty mission-type add <path>`.

  Each validates through the reader, refuses a duplicate id, and copies into `.kittify/mission-types/<id>/`. There is no network access and no default.
- **Rationale**: D-1a explicit supply. It mirrors how a project carries its own definitions (R-2).
- **Alternatives**: *a URL argument*: rejected. Fetching is offering and distribution.

## R-09 In-flight detection and salvage

- **Decision**: a Mission is finished when its landing is recorded (consolidation state or `meta.json` landing record) or every work package is `done` or `canceled`. `upgrade` lists unfinished Missions with no recorded definition and exits with `UPGRADE_IN_FLIGHT_MISSIONS` unless one of these is given:
  - `--in-flight wait`: exit without change;
  - `--in-flight salvage`: proceed.

  After salvage, `spec-kitty mission-type record <mission> <path>` records a supplied definition into an unfinished Mission, with `recorded_after_creation: true` in its provenance. A Mission whose current step is absent from that definition is refused by name.
- **Rationale**: the Operator's answer, as specified in US5.
- **Alternatives**: *guess the definition from the Mission's `mission_type`*: rejected. That is the silent fallback D-1a forbids.

## R-10 The code-producing capability

- **Decision**: a Mission Type is code-producing when its definition declares a step that iterates work packages. That is the property the executor already keys on: the `implement` / `review` step ids (`runtime/next/decision.py`), which the reader's supported subset states. `requires_substantive_spec` is read as declared, and absent means false.
- **Rationale**: it derives from what the contract declares, with no table and no Core default (ADR-0006 §1). `software-dev` keeps the implementation-commit prerequisite with no pack change.
- **Alternatives**:
  - *Keep the table*: rejected (a second authority).
  - *Invent a field*: rejected (it belongs to the contract owners).

## R-11 Things that end, and the stated losses

The following end with no replacement in Core, and IC-09 states them in the release notes:
- interview and synthesis;
- `doctor charter-packs`;
- activation, cascade and presets commands;
- organisation required floors;
- project-local packs;
- agent-profile projection without a provider;
- pack-skill projection;
- model-task and profile routing;
- SPDD block substitution;
- the glossary DRG bridge.

Retrospective policy, currently read from `charter.yaml`, becomes Core's default with no override until a provider answers it. That is a process setting, recorded here as an accepted simplification.

## Open questions (not blocking)

- **Installer placement** (aggregator or Charter service): with the Operator through the dispatcher. It is outside Core (C-007).
- **Ownership of the pointer key `on_unavailable`**: FR-017 reads it as R-3 answers. Ownership moving to the pointer schema's owner is open as open-kitty/wayfinder#83 (Operator ruling 2026-12-18: absent equals refuse for operations needing the input; Core adds no policy keys).
- **`agent profile show/list`**: with no provider they report "no provider established". Whether Open Packs keeps naming them is Open Packs'.
