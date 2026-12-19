# Mission Specification: Core consumes only

**Mission Branch**: `kitty/mission-core-consumes-only-01MA3P9W` (lands on `feat/core-consumes-only`)
**Created**: 2026-12-18 (revised the same day; see "Revision history")
**Status**: Draft
**Input**:
- Operator instruction, 2026-12-18: "Specify now, answers as recommended".
- The architectural correction of the Operator and K4::Navigator, relayed by the dispatcher on 2026-12-18: the Operator rejects deferring demolition, and "the intended 4.0.0 includes the retirement of superseded governance machinery".
- The Operator's answers on 2026-12-18, given in this session; see "Decisions recorded".

Evidence: Wayfinder PR open-kitty/wayfinder#74, `docs/research/governance-responsibility-transfer-2026-12/`, under Wayfinder ADR-0007 (Accepted).

## Intent Summary

- **Primary actors**:
  - an operator or agent running a Mission in an *ungoverned* project;
  - one running it in a project that names a governance provider (*governed*);
  - a maintainer upgrading an existing project.
- **Trigger**: any Spec Kitty command after this release (init, create, next, implement, review, accept, consolidate, dispatch, the guidance command, upgrade, migrate ledger, doctor).
- **Desired outcome**: Core no longer carries governance machinery. The incumbent governance implementation is deleted, and Core:
  - runs a Mission only from the definition recorded at its creation (ADR-0007 I-1);
  - obtains that definition either from the provider or from the project's explicit supply (D-1a);
  - asks a provider one question when the project names one, and keeps the three provider situations apart (D-3);
  - delivers what it runs natively to harnesses.
- **What is preserved is guarantees, not mechanisms**:
  - an upgrade path from every supported release;
  - governance a team authored is never silently dropped;
  - work in flight is never silently stranded;
  - dispatched work leaves a trail;
  - a bound review gate still runs;
  - every harness still gets working commands.
- **Invariants**:
  - Nothing is resolved, layered, defaulted or fallen back to locally.
  - Unavailability is never read as absence.
  - A definition is executed as written or refused.
- **Out of scope**:
  - the work-package lifecycle transfer (R-1);
  - anything requiring a Charter release;
  - provisioning or registering packs in a Charter service, which belongs to product composition (Wayfinder candidate-realisations, "The intended product composition", Decided);
  - changes to PRs #8333 and #8334.

## Domain Language

| Term | Meaning here | Avoid |
|------|--------------|-------|
| Provider | The governance service a project names as authoritative (Charter) | "backend", "sync" |
| Governed project | A project whose tracked provider pointer names a provider | "connected" |
| Ungoverned project | A project that names no provider. Absence is an ordinary state | "offline", "unconfigured" |
| Incumbent governance paths | A fixed list of paths the deleted machinery wrote or read: `.kittify/charter/charter.md`, `.kittify/charter/charter.yaml`, `.kittify/charter/graph.yml`, `.kittify/charter/interview/`, `.kittify/charter/provenance/`, `.kittify/charter/synthesis-manifest.yaml`, `.kittify/charter/activation.yaml`, `.kittify/charter-packs/`, `.kittify/glossaries/` (exactly these; an org pack named in `.kittify/config.yaml` is not listed, because finding it means reading config content; the re-authoring guide covers it). Checked by existence only; their content is never read, compared or judged. After the cut nothing reads them; they are inert records the team re-authors as pack material (Open Packs for reusable material, a project-local pack for project-specific material) for Charter to establish | bare "legacy charter"; "authored incumbent governance" (retired predicate) |
| Deleted governance package | The Python package `src/charter` and the modules of its ring named in the plan. Not the `spec-kitty charter` command name and not the `.kittify/charter/` directory, which keep their meaning | bare "charter" |
| Supplied definition | A Mission Type definition the operator explicitly placed in the project's definitions directory | "override", "custom type", "default" |
| Recorded definition | The definition a Mission was created with, kept in the Mission with its digest and provenance | "cached definition" |
| In-flight Mission | A Mission an earlier release created that has no recorded definition **and** is not finished. Finished means its landing is recorded, or every work package is done or canceled. Finished Missions need no definition: their history stays readable | |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - An ungoverned project runs a Mission from a definition it supplied (Priority: P1)

An operator initialises a project and names a Mission Type definition to use. The definition is a directory or archive in the packs-contract layout, such as Open Packs' foundation `software-dev`. Spec Kitty copies it into the project's definitions directory and validates it. The operator then runs a Mission through specify, plan, tasks, implement, review, accept and consolidate. Every step comes from the Mission's recorded copy. Core bundles no definition and has no default source.

**Why this priority**: it is the journey most users run, and the one the deletion must not break.

**Independent Test**: in a fresh repository, `init` naming Open Packs `foundation/missions/software-dev` at a pinned revision is followed by the full journey to a consolidated change. Changing the source definition afterwards does not change the running Mission. Running `init` with no definition named, then creating a Mission, refuses with a named code that says how to supply one (the control).

**Acceptance Scenarios**:

1. **Given** a definition named explicitly at `init`, **When** the operator creates and runs a Mission of that type, **Then** every step comes from the recorded copy.
2. **Given** no supplied definition, **When** the operator creates a Mission, **Then** creation refuses before writing anything, names the missing type, and says how to supply a definition.
3. **Given** a supplied definition whose id is already present, **When** the operator supplies it again, **Then** the copy refuses intelligibly and does not overwrite.

---

### User Story 2 - The incumbent governance machinery is gone, and the product still builds and installs (Priority: P1)

A maintainer builds and installs a release, or works in a fresh checkout. The governance package and its ring are deleted:
- the charter command group's establishment and offering commands;
- the activation engine and ledger;
- the DRG;
- the synthesizer and interview;
- pack fetching and registration;
- bundle-freshness gates;
- profile and model selection;
- SPDD substitution.

The built-in pack is no longer pinned or shipped. The wheel builds with no build hook. The CLI starts. Nothing in the source tree imports the deleted package.

**Why this priority**: it is the retirement itself. ADR-0007 I-2 and the Operator's correction put it in 4.0.0.

**Independent Test**:
- A wheel builds and installs.
- `spec-kitty --help` and each command's `--help` run.
- An import-boundary check fails if anything references the deleted package. The control is the same check run against the base revision, where it fails.
- The status, lanes, consolidation and runtime suites pass. Only tests of deleted code are removed.

**Acceptance Scenarios**:

1. **Given** the source tree after the deletion, **When** the wheel is built and installed, **Then** it contains no governance package and no built-in pack, and the CLI runs.
2. **Given** the import-boundary check, **When** anything under the source tree references the deleted package, **Then** the check fails.

---

### User Story 3 - Upgrading from any supported release (Priority: P1)

A maintainer upgrades a project last upgraded by any release from 3.2.7 up to the present.
- **The retired migrations.** Every shipped migration that cannot be imported once the deleted package is gone, or that reads the retired pack, is retired (the scope rule of FR-006; at least the 7 that import it directly, and several that reach it through shared modules). Effects post-retirement Core still needs move into one consolidated migration, which never rewrites incumbent governance paths; if none remain, there is none.
- **The audit trail.** The migration ledger keeps the history of the retired migrations, which are listed as retired rather than dropped.
- **Unchanged migrations.** Migrations that do not depend on the deleted package run as before.
- **The floor.** The upgrade floor stays at 3.2.7 (Operator, 2026-12-18). The consolidated migration targets 4.0.0 (Operator, second round).

**Why this priority**: an upgrade path is a consumer guarantee, and the deletion breaks a dozen or so migrations outright, some directly and some through shared modules.

**Independent Test**:
- Projects recorded at 3.2.7 (including one that lacks records for some retired migrations), at an rc8 release and at rc9 each upgrade, with before/after assertions on the files the plan names; incumbent governance paths files are unchanged.
- The production registry imports with the deleted package blocked, and `migrate ledger` lists the retired migrations, with their recorded results, as retired.
- A project below 3.2.7 still refuses with the existing floor code.

**Acceptance Scenarios**:

1. **Given** a project last upgraded by 3.2.7 to rc9, **When** `upgrade` runs, **Then** it completes, the files the plan names reach their post-retirement state, and incumbent governance paths is untouched.
2. **Given** a ledger holding records of the retired migrations, **When** `migrate ledger` runs, **Then** it lists them as retired with their recorded results, and does not fail.

---

### User Story 4 - Incumbent governance paths are reported at upgrade, never rewritten (Priority: P1)

A project holds files the deleted machinery wrote or read. After the upgrade, Core no longer reads them. During `upgrade`, Core reports which incumbent governance paths exist, says they will no longer be consumed, and explains the route: re-author reusable material as Open Packs contributions and project-specific material as a project-local pack, for Charter to establish. Until a provider is established the project runs as an ordinary ungoverned consumer (ADR-0007 D-3). The files are left unchanged. This is an informational migration notice: not a governance assessment, not a refusal condition, not a confirmation gate, and it keeps no acknowledgement state (Operator, 2026-12-18, round 4).

**Why this priority**: a team's governance must not stop applying without a word to the person who chose to upgrade. Harness-run upgrades read no release notes, so the notice is in the upgrade's own output.

**Independent Test**:
- On a fixture holding `.kittify/charter/charter.md` and `.kittify/charter-packs/`, `upgrade` reports exactly those paths in human and `--json` output, behaves otherwise as it would without them, and every file is byte-identical afterwards.
- The same fixture with no incumbent path reports nothing (the control).
- A second `upgrade` reports the same paths again: nothing records an acknowledgement.

**Acceptance Scenarios**:

1. **Given** incumbent governance paths, **When** `upgrade` runs, **Then** it lists the existing paths, says they are no longer consumed, points to the re-authoring guide (Open Packs for reusable material, a project-local pack for project-specific material, Charter to establish), changes none of them, and does not stop or ask.
2. **Given** the same project after upgrade and no pointer, **When** an operator creates or advances a Mission, **Then** it runs ungoverned, and `charter context` answers "no provider established" (FR-012).

---

### User Story 5 - In-flight Missions are never stranded silently (Priority: P1)

A maintainer upgrades a project that has Missions created by an earlier release, so they have no recorded definition. Before changing anything, `upgrade` warns, names those Missions, and does not proceed until the operator chooses (Operator, 2026-12-18):
- **Wait:** stop now; the operator finishes the in-flight work with the earlier release, then upgrades.
- **Upgrade and salvage:** upgrade anyway, then attempt to continue each in-flight Mission by recording a definition the operator explicitly supplies for it. The record is marked as recorded after creation.

A Mission that cannot be salvaged is reported by name, never resumed silently.

**Why this priority**: work in progress is the most expensive thing to lose, and the deletion removes the fallback that ran it.

**Independent Test**:
- On a fixture with one in-flight Mission, `upgrade` with no choice refuses and changes nothing.
- With "wait", it exits without change.
- With "salvage" and a supplied definition, `next` continues the Mission from the late recording, which is marked as such.
- A fixture with no in-flight Mission upgrades without asking (the control).

**Acceptance Scenarios**:

1. **Given** an in-flight Mission, **When** `upgrade` runs without a choice, **Then** it changes nothing and names the Missions and the two options.
2. **Given** the salvage choice and an explicitly supplied definition, **When** `next` runs on the in-flight Mission, **Then** it proceeds from the late recording, and the recording says it was made after creation.

---

### User Story 6 - Every harness still gets working commands (Priority: P1)

A maintainer installs Spec Kitty for any configured harness. The slash commands and command skills are Core's own thin shells. They say how to drive Core and are not copied from a pack. The step guidance an agent receives comes at runtime from the Mission's recorded definition. No shipped command or skill names a command that no longer exists. A thin guidance command remains for the instructions packs serve (BDtH D-8). It returns the provider's answer, the provider's named unavailability, or "no provider established", and nothing local.

**Why this priority**: native delivery is Core's responsibility (ADR-0007 §1). Today's commands are rendered from the pack that is being retired.

**Independent Test**:
- `init` for the claude, codex and opencode harnesses, with no pack anywhere, installs commands that run.
- A scan of the shipped commands and skills finds no reference to a removed command.
- Upgrading an rc9 project leaves no orphaned generated copies.

**Acceptance Scenarios**:

1. **Given** no pack present, **When** `init` runs for each configured harness, **Then** every command and command skill is installed.
2. **Given** a running Mission, **When** an agent invokes a step command, **Then** the step guidance is that Mission's recorded step prompt.

---

### User Story 7 - A definition is executed as written, or refused (Priority: P2)

A pack author writes a definition with a field the executor does not act on. Examples are a declared work-package lifecycle, or the step fields of Charter's Proposed ADR-0089 (`work_package_lifecycle`, `work_package_moves`, `completes_when`). The executor refuses it and names the field, rather than running it under Core's own lifecycle. Fields the executor carries without interpreting, such as authored substeps rendered as prompt text, are accepted and documented as carried. Each Mission Type's capabilities that the executor needs come from the definition, not from a table of built-in type ids held in code.

**Why this priority**: present and valid is available (D-1a) only if what is accepted is executed. The dispatcher's planning input asks for this refusal under R-1.

**Independent Test**:
- Every current Open Packs Mission Type (foundation software-dev, research and plan; writing documentation; qa) loads at a pinned revision.
- The same software-dev definition with a `work_package_lifecycle` key added is refused, and the code names the key.
- A record shaped like #8334's provider record loads.

**Acceptance Scenarios**:

1. **Given** a definition declaring a work-package lifecycle, **When** it is supplied or recorded, **Then** it is refused with a code naming the field.
2. **Given** each current Open Packs Mission Type, **When** it is loaded, **Then** it is accepted.

---

### User Story 8 - Dispatch, the Op trail, the review gate and the governed seam work without the engine (Priority: P2)

- **Dispatch.** An agent dispatches a request. An Op is recorded and can be completed with no profile or guidance engine. A named profile is recorded as stated, unverified.
- **Review gate.** The pre-review gate bound to the move into review still runs. Its binding belongs to Core's one configured lifecycle in this release (R-1), not to a governance graph.
- **Governed project.** It takes the provider seam:
  - an operation that requires the provider's input (creation needs its definition; next, implement and review need its step-scoped answer) refuses while the provider is unavailable, with the same semantics whether `on_unavailable` is absent or `refuse` (Operator, 2026-12-18, `on_unavailable` ruling; wayfinder#83);
  - unrelated inspection and recovery (status, doctor, upgrade, `migrate ledger`, `charter context` reporting the unavailability) stay usable;
  - an explicit provider refusal always refuses;
  - Core adds no policy keys and no governance exemptions; any continuation of governed work with the gap stated is referred to Charter/First Contact.

**Why this priority**: each is a guarantee the deletion would otherwise break: G-8, G-7 and D-3.

**Independent Test**:
- Dispatch → record → complete works.
- A failing gate blocks the move into review, and a passing gate allows it, on the same fixture.
- A contract double covers the three provider situations; absent `on_unavailable` and explicit `refuse` behave the same.

**Acceptance Scenarios**:

1. **Given** a WP whose bound gate fails, **When** it is moved to review, **Then** the move is refused as today.
2. **Given** a governed project with an unreachable provider and no explicit `on_unavailable`, **When** next runs, **Then** it refuses with the provider-unavailable code, exactly as with `on_unavailable: refuse`, while `status` and `doctor` still run.

### Edge Cases

- **A pointer exists but cannot be read.** This is "provider established, unavailable", never "ungoverned".
- **A pointer and incumbent governance paths are both present.** The pointer governs; the incumbent files are not consulted. `upgrade`'s notice lists them the same way.
- **A supplied archive or directory is malformed, or its id does not match.** It is refused with the existing `MISSION_DEFINITION_*` codes, and nothing is copied.
- **An in-flight Mission is salvaged with a definition whose steps do not include its current step.** That Mission is refused by name; it is not resumed.
- **A project with incumbent governance paths also has in-flight Missions.** `upgrade` prints the incumbent-paths notice and applies the in-flight stop (FR-009); the notice never stops anything itself.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | Delete the incumbent governance capabilities | As a maintainer, I want the deleted governance package and its ring removed, and their capabilities gone from the product, so that Core carries no governance machinery (US2). The inventory of what goes and what is kept is proposal §2.1, §2.2 and §2.4 as revised by §9; the plan freezes it. The check is by capability, not by name: the removed commands are absent from the CLI command tree (computed as the base revision's tree minus the new one); no module in the wheel defines the activation, DRG, synthesis or pack-registration entry points (a symbol census); a project holding incumbent governance paths that names no provider produces the same work-command output as one without them (only `upgrade`'s informational notice, FR-008, differs). | High | Open | [build] | no — the census and the command-tree diff both fail on the base revision; a rename of the package still fails the symbol census |
| FR-002 | Build and install without the deleted machinery | As a maintainer, I want the wheel to build with no build hook declared in `pyproject.toml`, carry no `packs/built-in/`, and the installed CLI to start, so that the release is shippable (US2). | High | Open | [build] | no — asserted directly on the built wheel's file list and on `pyproject.toml`; both fail on the base revision |
| FR-003 | Recorded definition is the only executor input | As an operator, I want every Mission to run only from its recorded definition, so that nothing is resolved locally (US1, ADR-0007 I-1). | High | Open | [build] | yes, alone — the sentinel test (after create the copy in the definitions directory is edited, then deleted; the running Mission keeps its recorded sentinel both times) also passes on the base revision since #8316, so it is a regression guard; non-vacuity comes from WP05's capability evidence (the FR-001 census and command-tree diff) |
| FR-004 | Explicit supply of a definition | As an operator, I want to name a definition directory or archive at `init`, or later, and have it copied and validated into the project's definitions directory, with no bundled default and no fetching, so that an ungoverned project can run a Mission (US1, D-1a). | High | Open | [build] | no — creation with nothing supplied refuses (control) |
| FR-005 | Duplicate supply is refused | As an operator, I want supplying an id that is already present to refuse rather than overwrite, so that no definition silently replaces another (US1, I-3). | Medium | Open | [build] | no — a first supply of the same id succeeds |
| FR-006 | Upgrade from 3.2.7 survives the retirement | As a maintainer, I want every project from 3.2.7 onward to upgrade, and its migration history to stay auditable (US3). Scope rule, not a count: every registered migration that the production registry cannot import once the deleted package is gone, or that reads the retired pack's files, is retired; shared helpers whose effect is still needed are repaired in the cut instead. The plan lists the result from an import and asset census. A consolidated migration targeting 4.0.0 carries only effects post-retirement Core needs (for example removing pack-rendered command copies, FR-011); it never removes or rewrites incumbent governance paths (FR-008 only reports the paths). If no needed effect remains, there is no consolidated migration. | High | Open | [build] | no — the production registry must import with the deleted package blocked, which fails on the base revision; per-fixture before/after assertions on the files the plan names |
| FR-007 | Retired migrations stay in the audit trail | As a maintainer, I want `migrate ledger` to list the retired migrations' recorded history as retired, so that what ran stays auditable (US3). | Medium | Open | [ratchet] | yes — existing `retired_records` behaviour; the control is a ledger holding the retired ids of the plan's census, and detection is shown once by disabling `retired_records` handling |
| FR-008 | Upgrade reports incumbent governance paths; nothing refuses on them | As a maintainer, I want `upgrade` to report which incumbent governance paths exist (by existence only), say that they will no longer be consumed, and explain the re-authoring and Charter establishment route (Open Packs for reusable material, a project-local pack for project-specific material), in human and `--json` output, leaving the files unchanged, with no stop, no confirmation and no persisted acknowledgement; no work command refuses or warns because of these paths (US4). | High | Open | [build] | no — on a fixture with the paths the notice lists exactly them and every file is byte-identical after; the control without the paths reports nothing; the base revision prints no such notice |
| FR-009 | Upgrade stops on in-flight Missions until the operator chooses | As a maintainer, I want `upgrade` to name the in-flight Missions (unfinished, no recorded definition) and change nothing until I choose to wait or to upgrade and salvage, so that work in progress is never stranded silently (US5). | High | Open | [build] | no — a project whose only earlier Missions are finished upgrades without asking (control); one with an unfinished Mission stops |
| FR-010 | Salvage records a late definition, marked as such | As an operator, I want to continue an in-flight Mission by recording a definition I explicitly supply, marked as recorded after creation, or to see it named as not salvageable (US5). | Medium | Open | [build] | no — `next` refuses the same Mission before salvage |
| FR-011 | Core-owned command shells; step guidance from the recorded definition | As a maintainer, I want every harness's commands and command skills to be Core's own shells, with step guidance taken from the recorded definition at runtime, so that native delivery survives retiring the pack (US6). A shell "runs" when it invokes a real `spec-kitty` subcommand that exits 0. | High | Open | [build] | no — `init` with no pack present; a scan for removed commands (the FR-001 command-tree diff) catches a planted reference; an rc9 fixture with generated copies of removed commands is left with none; a sentinel in a recorded step prompt reaches the agent |
| FR-012 | Thin guidance command | As an agent, I want `spec-kitty charter context --action/--include`, which packs name, to return the provider's answer, its named unavailability, or "no provider established", and nothing local (US6, BDtH D-8). | Medium | Open | [build] | no — an ungoverned fixture holding incumbent guidance with a sentinel returns "no provider established" with no sentinel; a governed double's answer passes through; an unavailable double gives its code |
| FR-013 | Unexecuted fields are refused | As a pack author, I want a definition carrying any field the executor does not act on to be refused, naming the field, with the fields it carries as written listed and accepted, so that available means executed (US7). | Medium | Open | [build] | no — every current Open Packs type at the pinned revision loads (positive control); `work_package_lifecycle` and an arbitrary `zz_unrecognised` key, at top level and at step level, are each refused; the recorded provenance file is accepted |
| FR-014 | Capabilities come from what the definition declares | As a pack author, I want each capability the executor needs derived only from what the definition already declares, with no table of type ids and no Core-held default: a type that declares a step iterating work packages is code-producing; a definition that declares `requires_substantive_spec` has it. A capability the contract cannot express is requested from Open Packs and Charter, not invented (ADR-0006 §1). | Medium | Open | [build] | no — `software-dev` still gets the implementation-commit prerequisite with no pack change; a new id declaring the same steps behaves the same; research does not |
| FR-015 | Dispatch and the Op trail without the engine | As an agent, I want to dispatch, record and complete an Op through the CLI with the deleted package unimportable; a `--profile` I name is recorded as stated and marked unverified, and no guidance is loaded for it (US8, R-7 (a)). | Medium | Open | [build] | no — `dispatch` then `profile-invocation complete` run through the CLI with the import blocked, and the record carries the stated, unverified profile; on the base revision the CLI cannot start that way |
| FR-016 | The bound review gate still runs (interim) | As a maintainer, I want the one existing gate binding (`in_progress->for_review` → the pre-review gate, fail-open) to keep running as a single constant of Core's configured lifecycle, for code-producing Missions (FR-014), which is exactly where it runs today (only `software-dev`'s review step contract binds it), recorded as an interim retention that the lifecycle transfer (R-1) removes; no new lifecycle rule is added (Event Horizon D-7) (US8). | High | Open | [ratchet] | yes — already true on the base revision; non-vacuous only with FR-001; the control is a failing and a passing gate on one fixture; a research Mission is not gated, as today |
| FR-017 | The governed seam honours the provider situations | As an operator in a governed project, I want every operation that requires the provider's input (creation; next, implement and review) to refuse while the provider is unavailable, with the same semantics whether `on_unavailable` is absent or `refuse`, an unreadable pointer to count as unavailable, an explicit provider refusal to refuse, and unrelated inspection and recovery to stay usable; Core adds no policy keys or exemptions (US8, D-3; Operator's `on_unavailable` ruling, wayfinder#83). | Medium | Open | [build] | no — the one step-scoped consultation happens before the run advances (on the base the run advances, then asks); an unavailable double with the key absent refuses exactly as with `refuse`; `status` and `doctor` run against the same fixture; the double counts consultations and can hang |
| FR-018 | Core-owned assets and utilities move, not vanish | As a maintainer, I want Core's own operating skills, scaffold templates, the occurrence-map schema and the utilities still in the deleted package (hashing, path constants, operational context, the lint severity order) moved into Core before the package goes, so that native delivery and the execution path keep working (US2, US6, ADR-0007 §1 responsibility 5). | High | Open | [build] | no — `init` installs the same Core skills and scaffold as the base revision, less the seven retired skills declared in `declared_diffs.json`, with the deleted package absent |
| FR-019 | The ledger ADR says how migrations above the floor retire | As a maintainer, I want Core's migration-ledger ADR (2026-10-17-1) amended to allow retiring shipped migrations above the upgrade floor when the code they need is retired, with history kept by the ledger, and the order-manifest rules adjusted to match (US3, C-006). | Medium | Open | [build] | no — the order-manifest gate passes with the retired entries removed, and fails if a retired id is left in the manifest |
| FR-020 | Thin profile read | As an agent, I want `spec-kitty agent profile show <id>` to return the agent profile in force in the established Charter activation (the provider's `GET /api/v1/activations/{activation}/artifacts/agent_profile/{id}`), "no provider established", or the provider's named unavailability, and nothing local (Operator ruling, round 5). | Medium | Open | [build] | no: an ungoverned fixture holding a stale local profile with a sentinel gets "no provider established" and no sentinel; a governed double's profile passes through; an unavailable double gives its code |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | No capability of the deleted package survives | Zero modules define the entry points of the FR-001 census, and the command-tree diff holds; pinned by a check that fails on reintroduction under any name | Architecture | High | Open |
| NFR-002 | Bounded provider consultation | A governed operation facing an unreachable provider refuses (or, for inspection, reports) within 3 s, with at most one consultation per operation. The 3 s bound is for the atypical unreachable-provider path only; the charter's < 2 s target for typical operations is unchanged | Performance | High | Open |
| NFR-003 | Stable codes in their existing homes | Every new refusal carries a stable code added to its existing owner (the definition error family, the provider states, the upgrade module), shown in human and `--json` output | Operability | Medium | Open |
| NFR-004 | No new suppression | Zero new `# noqa`, `# type: ignore` or per-file ignores; complexity of every touched function ≤ 15 | Maintainability | Medium | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | No Charter release dependency | Nothing here requires a Charter release. The governed seam is exercised with contract doubles | Technical | High | Open |
| C-002 | PRs #8333 and #8334 untouched | They continue their own qualification. #8334 changes files this Mission also changes (governance_provider, mission_definition, mission_creation, prompt_builder, workflow_executor). This Mission builds on `main`; provenance recording of a provider-supplied definition stays #8334's; FR-013 accepts its provenance file. Whichever lands second rebases; neither is redundant | Process | High | Open |
| C-003 | No compensating machinery | Nothing is built only to keep the incumbent implementation working during its retirement. Released RC9 is the operational instrument meanwhile (Operator, 2026-12-18) | Architecture | High | Open |
| C-004 | No shadow resolver, no bundled default | No local resolution, layering, precedence, cache of a provider's answer, or bundled Mission Type (ADR-0007 §2–3, I-2). The recorded definition is not a cache (I-1) | Architecture | High | Open |
| C-005 | Lifecycle untouched | The work-package lifecycle stays Core's one configured lifecycle (R-1). FR-013 refuses a declared lifecycle instead of reading it. Field names follow Charter ADR-0089, which is Proposed; the refusal is closed-world, so it does not depend on those names | Architecture | High | Open |
| C-006 | Shipped migrations are not edited | Retired migrations are removed, and their history stays in the ledger. None is edited (DIRECTIVE_044) | Technical | High | Open |
| C-007 | Pack provisioning is not Core's | Core does not fetch, register or install packs into a Charter service. Default registration of the foundation pack is product composition (Wayfinder, Decided) | Architecture | High | Open |
| C-008 | Nothing on main | Work lands on the Mission's topic branch; nothing is pushed to `main` | Process | High | Open |

### Key Entities

- **Recorded definition**: the definition frozen into a Mission at create, or recorded late by salvage and marked as such.
- **Supplied definition**: a definition the operator placed explicitly in the project.
- **Provider pointer**: the tracked file naming the provider; the one discriminator for "governed".
- **Incumbent governance paths**: the fixed list of paths `upgrade` reports by existence; never read, never rewritten.
- **In-flight Mission**: an unfinished Mission with no recorded definition.
- **Consolidated migration**: the one migration, if any, that carries the effects of retired migrations that post-retirement Core still needs.
- **Op record**: the trail entry of a dispatched request.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: No capability of the deleted package survives: the command-tree diff and the symbol census of FR-001 hold — [build] · no-op passable: no
- **SC-002**: A fresh ungoverned project completes init → consolidate from an explicitly supplied Open Packs `software-dev`, with no pack bundled or fetched — [build] · no-op passable: no
- **SC-003**: Projects last upgraded by 3.2.7, rc8 and rc9 each upgrade successfully, the production registry imports with the deleted package blocked, and `migrate ledger` lists the retired migrations — [build] · no-op passable: no
- **SC-004**: Zero governed fixtures proceed on local governance; each is answered by the provider or refused. A fixture holding only incumbent governance paths runs ungoverned and its files are untouched — [build] · no-op passable: no
- **SC-005**: Every configured harness's commands install and run with no pack present — [build] · no-op passable: no
- **SC-006**: No unfinished Mission without a recorded definition is resumed without an operator choice, and no finished Mission stops an upgrade — [build] · no-op passable: no

## Assumptions

- Open Packs' current Mission Types load in Core's reader unchanged (observed for software-dev, research, plan, documentation and qa at `4e4b2c2`).
- The retired-migration list, the consolidated migration's effects and the post-retirement file state are fixed at plan from an import and asset census. They never include rewriting incumbent governance paths.
- An ungoverned user obtains a Mission Type definition from a published Open Packs artefact by hand. Core does not fetch it. Who publishes that artefact, and whether a release must, is product composition (C-007), outside this Mission.
- Core's own repository, with its authored charter and no pointer, runs ungoverned after the cut and is not refused. Its maintainers re-author its governance as pack material for Charter, outside this Mission; RC9 stays their instrument meanwhile. Agent guidance that tells agents to read `.kittify/charter/charter.md` keeps working as prose; guidance that relies on `charter context` returning local doctrine is a documentation fix (WP11).
- Open Packs' `charter pack asset path` instructions (qa) cannot run after the cut. That is a known break for Open Packs to resolve; the qa type still loads (US7).
- The deletion may leave the development checkout unusable between work packages. RC9 is the instrument meanwhile (C-003).

## Decisions recorded

- **R-2** (`01MA3PA91P230N09PFHHTCMRZM`): the project carries its Mission Types. *Revised 2026-12-18:* with one source left, the "while the built-in source exists" duplicate refusal falls away; FR-005 keeps the refusal on re-supply.
- **R-3** (`01MA3PADA66Q4QY0RWETMJ5AXF`): refuse only operations that need a provider input; report elsewhere. *Refined by the `on_unavailable` ruling (below):* absent and explicit `refuse` have the same semantics for operations requiring the unavailable input; any "report and continue" for governed work is Charter/First Contact's to define (FR-017).
- **R-4** (`01MA3PAHHAT4H8Q4N50TCV6F53`): *superseded 2026-12-18 by the Operator.* The answer was "See if we can write a single, consolidated 3.2.7 to current migration, note there is no 4.0 yet." FR-006 follows it. No tombstone.
- **R-1** (relayed by the dispatcher as the Operator's direction, 2026-12-18): no lifecycle transfer in 4.0. C-005 and FR-016 rest on it.
- **R-5** (not separately decided; follows ADR-0007 D-3): a governed project that cannot reach its provider is "unavailable", never served from a local copy.
- **R-7** (recommendation (a) of #74, adopted here for FR-015 and still the Operator's to overturn): no profile is resolved without a provider; a stated `--profile` is recorded as stated and marked unverified.
- **Authority of what follows.** The Operator gave the answers below to this Mission's session directly. The correction was relayed. In Wayfinder's sense (ADR-0001) neither is Accepted until the Architect records it; "4.0.0 embodies the replacement" stays the Architect's release decision (ADR-0007, release conditions).
- **Correction, 2026-12-18 (Operator and K4::Navigator, relayed)**: 4.0.0 includes the retirement; R-8 option (b) is rejected; removal is preferred over coexistence.
- **Operator, 2026-12-18**:
  - In-flight Missions: warn, and do not proceed until the operator decides (FR-009, FR-010).
  - Authored incumbent governance: refuse, name the error, recommend cleanup and re-initialisation (FR-008). *Superseded by the round-4 ruling below.*
  - Mission Types: Charter's side provisions the foundation pack by default; the CLI is not responsible (C-007; the squad's qualifications are in the research record).

- **Operator, 2026-12-18 (second round)**:
  - **Version:** "Commit to rc9 → 4.0.0". The next release is 4.0.0, the project version is set accordingly, and the consolidated migration (FR-006) targets 4.0.0. This replaces the line about the floor in US3 that depended on this decision.
  - **Installer:** "I am leaning on charter loads foundation pack by default, as an empty service is rather useless". Placement belongs to Charter and product composition, not Core (C-007). If the service itself seeds the pack, Wayfinder's Decided product composition needs the Architect's amendment.
  - **Governed 4.0.0:** "Wait for Charter". 4.0.0 is not released until a Charter release lets a governed project run end to end. This Mission still delivers the seam against a contract double (FR-017); that double is the Mission's acceptance, not the release's.
- **Pre-implement rulings, 2026-12-18 (Operator, round 3 and 4; verbatim in `research/post-spec-squad.md` §6):**
  - **ATDD-First (C-011): Architect-approved waiver of strict ATDD-first for this Mission.** A waiver of a prescribed development technique, not of the assurance obligations. WP01–WP04 use the recorded baseline (pinned before deletion) and WP05's qualification checks instead of red→green sequences during destructive disentanglement. WP06–WP10 keep discretion to work test-first where it gives design feedback or stronger behavioural evidence; it is neither prohibited nor required for compliance. The named evidence checks that establish consequential behavioural distinctions stay, including FR-017, and demonstrate the relevant failure reason rather than incidental absence of implementation; each names the revision it counts as "base". The Mission stays accountable for preserving required guarantees and qualifying new behaviour. Neither the charter's rule nor its applicability elsewhere is amended.
  - **Version:** bump the project to 4.0.0 (WP10); the consolidated migration targets 4.0.0. Overrides the charter's no-version-numbers rule for this Mission only.
  - **Skills:** retire all seven shipped skills that name removed commands (`spk-charter-profile-load`, `spk-charter-governance`, `spec-kitty`, `spec-kitty-runtime-next`, `spk-admin-agent-config`, `spec-kitty-mission-system`, `spk-practice-semantic-compression`); stated losses (WP11).
  - **Incumbent governance: re-author, don't salvage (round 4; FR-008 rewritten).** Ruling (verbatim in `research/post-spec-squad.md` §7): "Accept the re-authoring investigation and retire FR-008's detection, refusal and cleanup/re-initialisation machinery. Adopt the first reviewer's notification proposal: During upgrade, report existing incumbent governance paths that will no longer be consumed. Preserve the files unchanged. Communicate this in both human-readable and structured JSON output. Explain the re-authoring and Charter establishment route, referencing the appropriate guide. This is an informational migration notice, not a governance assessment, refusal condition or additional confirmation gate. Do not inspect the semantic contents, compare them against defaults, infer applicability or introduce persistent migration state merely to track acknowledgement. Without an established provider, Core operates as an ungoverned consumer. This is an ordinary supported arrangement under ADR-0007. Ensure the re-authoring guidance distinguishes reusable Open Packs contributions from project-local material. Report any remaining adoption limitations in the responsible domain. […] Preserve the reasoning behind the removal of FR-008, including the original concern and why the revised responsibility allocation makes the proposed machinery unnecessary."
    - *The original concern.* Silently treating a team's authored charter as "no governance" would be the silent fallback ADR-0007 D-3 forbids. Bring Down the House findings §5 (research, not decision) said a release without the incumbent "must refuse to treat a legacy charter as 'no governance' and say what to do instead". Round 1 answered with a refusal on the work commands.
    - *The decision squads.* Architecture intent: a stop is justified, but refusing six work commands is the wrong place and size, keeps a census of the deleted format alive in Core (C-003) and contradicts FR-001; detection belongs to `upgrade`, adoption to Charter. Consumer journey: refusal right in principle but announced only after the upgrade; "re-initialise" misdirects; byte-equality would falsely refuse rc8-migrated projects; Charter's adopt flow cannot yet carry the team's own material.
    - *The re-authoring investigation.* Every step of the route belongs to project authors (separating rules from history and inputs), Open Packs (authoring guides, the `pack-authoring` pack, validation against Charter-owned schemas), or Charter (registration of `org` and `project` level packs, Charter ADR-0065 D3; selections and exclusions, which carried across mechanically for 96% of entries; establishment). Core's only part is to read the provider pointer, consult the provider and say "no provider established". Charter #452 refused Core's project-local pack because of its incumbent representation (no `pack.yaml`, singular folders, a different graph format); re-authoring as a native pack removes that refusal rather than salvaging it. The opposed lens found the route sound on condition that the operator is told at the change itself, in the upgrade's own output.
    - *Why the machinery is unnecessary.* With governance re-authored by its authors and established by Charter, Core has nothing to protect at runtime. The absence of a pointer is the ordinary ungoverned state; the files are never destroyed (FR-006); and the one thing at risk, the operator not knowing, is met by an informational notice at the moment of change. Detection by content, a refusal code and cleanup advice would have kept incumbent knowledge alive inside Core to compensate for a transition that belongs to other domains.
- **Operator rulings relayed by the dispatcher, 2026-12-18 (about 08:05 UTC):**
  - **`on_unavailable`:** "distinguish operational failure handling from governance exemptions. Core may own the former, not the latter. For the current integration, absence and explicit `refuse` should have equivalent semantics for operations requiring the unavailable input. Unrelated inspection and recovery remain usable. Refer any governance-policy semantics to Charter/First Contact and reconcile with Wayfinder." Tracked as open-kitty/wayfinder#83 (interim reading: absent equals refuse for operations needing the provider's input; Core adds no policy keys; any "report"-style continuation of governed work is for Charter/First Contact). Applied to FR-017, US8 and WP08 T032; the rest is referred.
  - **Installer:** "Charter should provide an independently useful installation arrangement that provisions and registers the foundation pack. Product aggregation may compose this arrangement but must not be required for independent Charter utility. Registration does not imply establishment. Route the architectural amendment to K4." Core does not provision or register the foundation pack; no WP of this Mission provisions packs (WP06 supplies one explicitly named definition; WP10 copies none).
- **Round 5 rulings, 2026-12-18 (Operator):**
  - `analyze` reads governance only through the step-scoped consultation (WP08 T043); ungoverned, it states that no governance alignment was checked; Core holds no alignment or severity rule of its own.
  - A thin `agent profile show <id>` asks the provider for the profile (WP08); no local store, no list. The other removed profile commands stay removed.
  - Review readiness refuses a Mission with no recorded definition (`MISSION_DEFINITION_NOT_FOUND`), like the runtime; nothing fails open (WP02).
  - The status 👤 marker for sentinel profiles is dropped and stated as a loss (WP03 removes its dead code; WP11 documents it).
  - Charter launch residue: Charter ships as a JVM jar and its own installer provisions it (Operator, relayed 09:10); Core never launches, pins or provisions Charter, so WP08 removes the never-enabled `CHARTER_SERVICE` launch policy.
  - Review readiness's refusal of an unrecorded Mission is about a missing definition (D-1a); it is distinct from FR-016's interim gate, which stays fail-open when the gate itself cannot run.
- **Round 6 rulings, 2026-12-19 (Operator):**
  - The "no governance alignment checked" line appears only in the analyze step when no provider is established; other ungoverned steps stay silent. This is a step-specific rule keyed on the step id; the Operator chose it over a uniform line for every ungoverned step, accepting the tension with FR-014's declared capabilities.
  - The Open Packs software-dev `analyze` step prompt, which tells the agent to read `.kittify/charter/charter.md` itself and treat charter conflicts as CRITICAL, is routed to Open Packs as a gap (step prompts should take governance from what Core renders, not read incumbent paths directly).
  - The no-provider code is `CHARTER_PROVIDER_NOT_ESTABLISHED` (provider states family), used by `charter context` and `agent profile show`.
- **Qualification, 2026-12-19 (Operator, relayed by the dispatcher; recorded on open-packs#164):** "Removing direct references to the retired local Charter representation must not establish Core-mediated guidance as the exclusive consultation mechanism… Core's step-scoped delivery, direct Charter consultation and native guidance are complementary mechanisms. Alignment and severity semantics belong to applicable governance material, not the operational executor." Consequence for this Mission: Core's step-scoped consultation (FR-017, T043) is how Core delivers governance *it* consults; it is not the only route. Shells, step guidance and docs must not present it as exclusive, and must not stop an agent consulting Charter directly (Operation Open Door: consultation needs no Mission and no Core) or using native guidance (Operation Native Kitty, disposition D2: a native artefact may point to consultation; the objection is to unnecessary compulsory mediation). This corrects earlier wording in this Mission's records that governance reaches a step "only through" Core's consultation.
- **Deferred, not foreclosed (Operator, 2026-12-19):** removing the never-enabled `CHARTER_SERVICE` stub does not foreclose a Core- or aggregator-managed Charter start, which Wayfinder's strategic direction (12 December) keeps as one supported arrangement. This Mission adds none; earlier wording that "Core never launches Charter" means only that.
- **Round 7 rulings, 2026-12-19 (Operator):**
  - **Recorded definition contents.** "It should provide all required artefacts, the packs is to contain them, and ensure they are linked properly in the graph. If the charter service isn't supplying them, that is a provisioning bug that needs to be handled in charter." Core records what the definition supplies and links; it does not compensate. The research templates are shipped but not linked in the foundation pack's graph: filed as open-packs#427; the Charter supply check is spec-kitty-charter#810 (filed by the dispatcher on the Operator's approval). Until then `spec-kitty research` scaffolds nothing for templates the definition does not supply, and says so.
  - **Retrospective opt-out dropped.** Whether a retrospective runs is decided by governance or the operator's discretion; Core no longer reads `retrospective.enabled` from `.kittify/config.yaml`. Stated loss (WP11).
  - **Glossary pipeline retired from Core.** Glossary is governance; `src/glossary`, `spec-kitty glossary` and `kernel/glossary_runner.py` leave Core (WP03), with their tests retired; the capability is routed to Charter/Open Packs. Stated loss (WP11).

## Revision history

- 2026-12-18: first version (phase A of #74: close the governed leaks, keep the incumbent).
- 2026-12-18: rewritten deletion-first after the Operator's correction and answers. The first version's FR-001 to FR-003 (leak hardening), FR-007 (duplicate refusal while the built-in source exists), FR-011 (tombstone) and FR-012 (a new floor) fell. Dispositions are in `research/post-spec-squad.md`.
- 2026-12-18: pre-implement rulings recorded; FR-008 rewritten from a runtime refusal into an informational upgrade notice (round 4); FR-017 follows the `on_unavailable` ruling (absent equals refuse for operations needing the input); FR-003, FR-007, FR-018 controls and NFR-002 clarified after analyze v2.

## References

- Evidence and sequencing: open-kitty/wayfinder#74, `proposal.md` §9 (the revision) and `squad-ledger.md`.
- Direction: Wayfinder ADR-0007 (Accepted); Event Horizon disposition, 17 December 2026; Wayfinder candidate-realisations, "The intended product composition" (Decided); Charter ADR-0089 (Proposed, cited for C-005 only).
