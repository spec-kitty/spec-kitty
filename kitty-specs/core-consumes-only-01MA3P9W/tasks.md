# Tasks: Core consumes only

**Mission**: `core-consumes-only-01MA3P9W` · **Planning branch**: `kitty/mission-core-consumes-only-01MA3P9W` · **Lands on**: `feat/core-consumes-only`

Subtask rows are reference rows; completion is recorded with `spec-kitty agent tasks mark-status`. Phase 1 (WP01–WP05) is the cut, cut first (research R-01, proposal §9.5): WP01 deletes the package and pins the base-revision data, WP02–WP04 make the tree import and run again by removing Core's use of it, WP05 qualifies the cut tree. These are codebase-wide WPs; the tree may be red between WP01 and WP05. Phase 2 (WP06–WP11) adds the replacement behaviour on the qualified tree. Nothing starts until the Operator has approved this breakdown (dispatcher, 2026-12-18).

## Subtask Index

| ID | Description | WP | Parallel |
|----|-------------|----|----------|
| T001 | Pin the declared removal inventory | WP01 | |
| T002 | Move Core-owned assets and utilities with `git mv` | WP01 | |
| T003 | Delete the package, its ring and the pack machinery | WP01 | |
| T004 | Build without the hook and the pin | WP01 | |
| T005 | Delete the tests of deleted code | WP01 | |
| T006 | Runtime and creation from the recorded or supplied definition only | WP02 | |
| T007 | The other execution-path importers | WP02 | |
| T008 | A shared fixture that supplies a definition | WP02 | |
| T009 | Triage execution-path tests | WP02 | |
| T010 | Proof: the runtime reads only the recorded copy | WP02 | |
| T011 | Skills and tool surface | WP03 | |
| T012 | Record-only dispatch and the interim gate | WP03 | |
| T013 | Doctor, glossary and the rest of the CLI | WP03 | |
| T014 | Triage delivery and tooling tests | WP03 | |
| T015 | Census and classification | WP04 | |
| T016 | Retire and repair | WP04 | |
| T017 | Floor and history | WP04 | |
| T018 | Amend the ledger ADR | WP04 | |
| T019 | Upgrade fixtures | WP04 | |
| T020 | Rewrite the architectural gates | WP05 | |
| T021 | CI and scripts | WP05 | |
| T022 | Capability evidence | WP05 | |
| T023 | Qualify after the deletion | WP05 | |
| T024 | Supply reader: directory or archive | WP06 | |
| T025 | `mission-type add` and `init --mission-type` | WP06 | |
| T026 | Supply journey | WP06 | |
| T027 | Closed-world reader | WP07 | |
| T028 | Declared capabilities | WP07 | |
| T029 | Gate binding on the declared capability | WP07 | |
| T032 | R-3 and the provider states | WP08 | |
| T043 | One step-scoped consultation, before the advance | WP08 | |
| T045 | `agent profile show` through the provider | WP08 | |
| T046 | `analyze` without a provider; Charter launch residue | WP08 | |
| T033 | Thin `charter context` and the bound | WP08 | |
| T034 | Author the shells | WP09 | |
| T035 | Render shells for every harness | WP09 | |
| T036 | Prove it | WP09 | |
| T037 | In-flight detection and the upgrade stop | WP10 | |
| T038 | `mission-type record` (salvage) | WP10 | |
| T039 | Consolidated 4.0.0 migration | WP10 | |
| T044 | Incumbent governance paths notice in `upgrade` | WP10 | |
| T040 | Changelog fragments | WP11 | |
| T041 | Core's own guidance | WP11 | |
| T042 | User how-to | WP11 | |

## WP01 – Cut 1: delete the governance package and its ring; move what Core owns

**Phase**: Phase 1 - The cut · **Prompt**: [tasks/WP01-delete-the-governance-package.md](tasks/WP01-delete-the-governance-package.md)

**Goal**: The deletion set is gone; Core's own assets and utilities are moved (history kept by `git mv`), not copied; the build no longer fetches or ships packs.

Dependencies: none

Included subtasks:

T001 Pin the declared removal inventory (WP01)
T002 Move Core-owned assets and utilities with `git mv` (WP01)
T003 Delete the package, its ring and the pack machinery (WP01)
T004 Build without the hook and the pin (WP01)
T005 Delete the tests of deleted code (WP01)

## WP02 – Cut 2: the execution path runs again, from the recorded definition only

**Phase**: Phase 1 - The cut · **Prompt**: [tasks/WP02-restore-the-execution-path.md](tasks/WP02-restore-the-execution-path.md)

**Goal**: `init`, `agent mission create`, `next`, `implement`, `review`, `accept`, `consolidate` import and run without the deleted package, on Missions created from a supplied definition.

Dependencies: WP01

Included subtasks:

T006 Runtime and creation from the recorded or supplied definition only (WP02)
T007 The other execution-path importers (WP02)
T008 A shared fixture that supplies a definition (WP02)
T009 Triage execution-path tests (WP02)
T010 Proof: the runtime reads only the recorded copy (WP02)

## WP03 – Cut 3: delivery, dispatch, doctor and tooling run without the engine

**Phase**: Phase 1 - The cut · **Prompt**: [tasks/WP03-restore-delivery-and-tooling.md](tasks/WP03-restore-delivery-and-tooling.md)

**Goal**: Every CLI command not removed starts and runs without the deleted package; dispatch records; doctor reports; the review gate still runs where it runs today.

Dependencies: WP02

Included subtasks:

T011 Skills and tool surface (WP03)
T012 Record-only dispatch and the interim gate (WP03)
T013 Doctor, glossary and the rest of the CLI (WP03)
T014 Triage delivery and tooling tests (WP03)

## WP04 – Cut 4: retire the migrations the deletion breaks; amend the ledger ADR

**Phase**: Phase 1 - The cut · **Prompt**: [tasks/WP04-retire-migrations-and-amend-the-ledger-adr.md](tasks/WP04-retire-migrations-and-amend-the-ledger-adr.md)

**Goal**: Every project from 3.2.7 upgrades on the cut tree; the registry imports; retired migrations stay in the audit trail; incumbent governance paths are never rewritten; the ADR says how.

Dependencies: WP03

Included subtasks:

T015 Census and classification (WP04)
T016 Retire and repair (WP04)
T017 Floor and history (WP04)
T018 Amend the ledger ADR (WP04)
T019 Upgrade fixtures (WP04)

## WP05 – Cut 5: gates, CI and qualification of the cut tree

**Phase**: Phase 1 - The cut · **Prompt**: [tasks/WP05-qualify-the-cut.md](tasks/WP05-qualify-the-cut.md)

**Goal**: The cut tree is qualified: gates describe the new module set, CI runs, the wheel builds and installs, no capability of the deleted package survives, the journeys pass after the deletion.

Dependencies: WP04

Included subtasks:

T020 Rewrite the architectural gates (WP05)
T021 CI and scripts (WP05)
T022 Capability evidence (WP05)
T023 Qualify after the deletion (WP05)

## WP06 – Explicit supply of Mission Types

**Phase**: Phase 2 - Replacement · **Prompt**: [tasks/WP06-explicit-supply-of-mission-types.md](tasks/WP06-explicit-supply-of-mission-types.md)

**Goal**: An ungoverned project gets Mission Types only by explicit supply, refused on duplicates, with no default and no fetching (D-1a).

Dependencies: WP05

Included subtasks:

T024 Supply reader: directory or archive (WP06)
T025 `mission-type add` and `init --mission-type` (WP06)
T026 Supply journey (WP06)

## WP07 – Closed-world definitions and declared capabilities

**Phase**: Phase 2 - Replacement · **Prompt**: [tasks/WP07-closed-world-definitions-and-declared-capabilities.md](tasks/WP07-closed-world-definitions-and-declared-capabilities.md)

**Goal**: Definitions are executed as written or refused; capabilities come from what they declare; the interim gate keys on the declared capability.

Dependencies: WP06

Included subtasks:

T027 Closed-world reader (WP07)
T028 Declared capabilities (WP07)
T029 Gate binding on the declared capability (WP07)

## WP08 – Governed seam and the thin guidance command

**Phase**: Phase 2 - Replacement · **Prompt**: [tasks/WP08-governed-seam-and-incumbent-governance-refusal.md](tasks/WP08-governed-seam-and-incumbent-governance-refusal.md)

**Goal**: D-3 holds against a contract double: operations needing the provider's input refuse while it is unavailable (absent `on_unavailable` == `refuse`), inspection stays usable, one consultation before the advance; `charter context` answers nothing locally. FR-008's refusal is retired (round 4).

Dependencies: WP05

Included subtasks:

T032 R-3 and the provider states (WP08)
T033 Thin `charter context` and the bound (WP08)
T043 One step-scoped consultation, before the advance (WP08)
T045 `agent profile show` through the provider (WP08)
T046 `analyze` without a provider; Charter launch residue (WP08)

## WP09 – Core command shells and step guidance from the recorded definition

**Phase**: Phase 2 - Replacement · **Prompt**: [tasks/WP09-core-command-shells.md](tasks/WP09-core-command-shells.md)

**Goal**: Every harness gets Core-owned shells; step guidance comes from the recorded definition at runtime.

Dependencies: WP05

Included subtasks:

T034 Author the shells (WP09)
T035 Render shells for every harness (WP09)
T036 Prove it (WP09)

## WP10 – In-flight Missions, the upgrade notice and the consolidated migration

**Phase**: Phase 2 - Replacement · **Prompt**: [tasks/WP10-in-flight-missions-and-consolidated-migration.md](tasks/WP10-in-flight-missions-and-consolidated-migration.md)

**Goal**: Work in progress is never stranded silently; salvage records a late definition marked as such; the consolidated migration carries only needed effects.

Dependencies: WP06, WP09

Included subtasks:

T037 In-flight detection and the upgrade stop (WP10)
T038 `mission-type record` (salvage) (WP10)
T039 Consolidated 4.0.0 migration (WP10)
T044 Incumbent governance paths notice in `upgrade` (WP10)

## WP11 – Documentation, release notes and stated losses

**Phase**: Phase 3 - Polish · **Prompt**: [tasks/WP11-documentation-and-stated-losses.md](tasks/WP11-documentation-and-stated-losses.md)

**Goal**: Users and maintainers can read what ended, what replaces it, and how to supply, upgrade and clean up.

Dependencies: WP07, WP08, WP10

Included subtasks:

T040 Changelog fragments (WP11)
T041 Core's own guidance (WP11)
T042 User how-to (WP11)
