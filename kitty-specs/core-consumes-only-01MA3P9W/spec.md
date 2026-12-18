# Mission Specification: Core consumes only

**Mission Branch**: `kitty/mission-core-consumes-only-01MA3P9W` (lands on `feat/core-consumes-only`)
**Created**: 2026-12-18 (revised the same day; see "Revision history")
**Status**: Draft
**Input**:
- Operator instruction, 2026-12-18: "Specify now, answers as recommended".
- The architectural correction of the Captain and K4::Navigator, relayed by the dispatcher on 2026-12-18: the Captain rejects deferring demolition, and "the intended 4.0.0 includes the retirement of superseded governance machinery".
- The Captain's answers on 2026-12-18, given in this session; see "Decisions recorded".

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
| Authored incumbent governance | Governance a team authored with the deleted machinery: a project charter document, interview answers, synthesis output or project-local packs. A seeded `activation.yaml` alone is not authored governance | bare "legacy charter" |
| Supplied definition | A Mission Type definition the operator explicitly placed in the project's definitions directory | "override", "custom type", "default" |
| Recorded definition | The definition a Mission was created with, kept in the Mission with its digest and provenance | "cached definition" |
| In-flight Mission | A Mission created by an earlier release, which has no recorded definition | |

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

**Why this priority**: it is the retirement itself. ADR-0007 I-2 and the Captain's correction put it in 4.0.0.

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
- **The 7 retired migrations.** The shipped migrations that transformed incumbent governance state are retired. One consolidated migration takes the project from its incumbent governance state to the post-retirement state.
- **The audit trail.** The migration ledger keeps the history of the retired migrations, which are listed as retired rather than dropped.
- **Unchanged migrations.** Migrations that do not depend on the deleted package run as before.
- **The floor.** The upgrade floor stays at 3.2.7 (Captain, 2026-12-18). The consolidated migration targets 4.0.0 (Captain, second round).

**Why this priority**: an upgrade path is a consumer guarantee, and the deletion breaks 7 migrations outright.

**Independent Test**:
- Projects recorded at 3.2.7, at an rc8 release and at rc9 each upgrade to the post-retirement state.
- `migrate ledger` lists the 7 retired migrations, with their recorded results, as retired.
- A project below 3.2.7 still refuses with the existing floor code.

**Acceptance Scenarios**:

1. **Given** a project last upgraded by 3.2.7 to rc9, **When** `upgrade` runs, **Then** it completes, and the consolidated migration's ledger record is written.
2. **Given** a ledger holding records of the retired migrations, **When** `migrate ledger` runs, **Then** it lists them as retired with their recorded results, and does not fail.

---

### User Story 4 - Authored incumbent governance is refused, never dropped (Priority: P1)

A project holds governance its team authored with the deleted machinery, and names no provider. Spec Kitty refuses to run a Mission there. It names the condition and recommends a cleanup and re-initialisation: move to a provider, or remove the incumbent material to run ungoverned (Captain, 2026-12-18). A project whose only incumbent file is the `activation.yaml` that `init` seeded is not refused.

**Why this priority**: D-3's "never read as absence". Without it, a team's governance would vanish without a word.

**Independent Test**:
- On a fixture with an authored project charter and no pointer, create and the hand-off commands refuse with the stable code.
- The same fixture with the charter removed runs normally (the control).
- A project produced by a released `init`, carrying only the seeded `activation.yaml`, runs normally.

**Acceptance Scenarios**:

1. **Given** authored incumbent governance and no pointer, **When** an operator creates a Mission or advances one, **Then** the command refuses with a stable code, names the files found, and recommends cleanup and re-initialisation.
2. **Given** only an `init`-seeded `activation.yaml`, **When** the same commands run, **Then** nothing is refused.

---

### User Story 5 - In-flight Missions are never stranded silently (Priority: P1)

A maintainer upgrades a project that has Missions created by an earlier release, so they have no recorded definition. Before changing anything, `upgrade` warns, names those Missions, and does not proceed until the operator chooses (Captain, 2026-12-18):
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
  - creation needs the provider's definition and refuses while the provider is unavailable;
  - next, implement and review proceed with the gap stated, unless the pointer explicitly says `refuse` (R-3 as the Captain answered it);
  - an explicit provider refusal always refuses.

**Why this priority**: each is a guarantee the deletion would otherwise break: G-8, G-7 and D-3.

**Independent Test**:
- Dispatch → record → complete works.
- A failing gate blocks the move into review, and a passing gate allows it, on the same fixture.
- A contract double covers the three provider situations, plus an explicit `on_unavailable: refuse`.

**Acceptance Scenarios**:

1. **Given** a WP whose bound gate fails, **When** it is moved to review, **Then** the move is refused as today.
2. **Given** a governed project with an unreachable provider and no explicit `on_unavailable`, **When** next runs, **Then** it proceeds and the prompt states the gap with its code. With `on_unavailable: refuse` it refuses.

### Edge Cases

- **A pointer exists but cannot be read.** This is "provider established, unavailable", never "ungoverned".
- **A pointer and authored incumbent governance are both present.** The pointer governs. The incumbent files are named as leftover state to remove, and are not consulted.
- **A supplied archive or directory is malformed, or its id does not match.** It is refused with the existing `MISSION_DEFINITION_*` codes, and nothing is copied.
- **An in-flight Mission is salvaged with a definition whose steps do not include its current step.** That Mission is refused by name; it is not resumed.
- **A project with authored governance also has in-flight Missions.** The authored-governance refusal (User Story 4) comes first.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | Delete the incumbent governance machinery | As a maintainer, I want the governance package and its ring removed from the source tree and the distribution, with no source module referencing it, so that Core carries no governance machinery (US2). | High | Open | [build] | no — the import-boundary check fails on the base revision |
| FR-002 | Build and install without the deleted machinery | As a maintainer, I want the wheel to build with no pack-fetching hook and carry no built-in pack, and the CLI to start, so that the release is shippable (US2). | High | Open | [build] | no — a build check that a no-op would fail, since the hook imports the deleted package |
| FR-003 | Recorded definition is the only executor input | As an operator, I want every Mission to run only from its recorded definition, with no other path, so that nothing is resolved locally (US1, ADR-0007 I-1). | High | Open | [build] | no — the incumbent path must be unreachable, proven by the US1 journey with no pack present |
| FR-004 | Explicit supply of a definition | As an operator, I want to name a definition directory or archive at `init`, or later, and have it copied and validated into the project's definitions directory, with no bundled default and no fetching, so that an ungoverned project can run a Mission (US1, D-1a). | High | Open | [build] | no — creation with nothing supplied refuses (control) |
| FR-005 | Duplicate supply is refused | As an operator, I want supplying an id that is already present to refuse rather than overwrite, so that no definition silently replaces another (US1, I-3). | Medium | Open | [build] | no — a first supply of the same id succeeds |
| FR-006 | One consolidated migration from 3.2.7 | As a maintainer, I want the 7 migrations that depend on the deleted package replaced by one consolidated migration targeting 4.0.0, with the project version set to the 4.0.0 line, so that every project from 3.2.7 onward upgrades (US3). | High | Open | [build] | no — fixtures at 3.2.7, rc8 and rc9 must reach the post-retirement state |
| FR-007 | Retired migrations stay in the audit trail | As a maintainer, I want `migrate ledger` to list the retired migrations' recorded history as retired, so that what ran stays auditable (US3). | Medium | Open | [ratchet] | yes — existing `retired_records` behaviour; the control is a ledger holding the 7 ids |
| FR-008 | Authored incumbent governance refuses | As a maintainer, I want a project holding authored incumbent governance and no pointer to be refused, with a stable code naming the files and recommending cleanup and re-initialisation, so that governance is never silently dropped (US4). | High | Open | [build] | no — the same fixture without the authored files runs |
| FR-009 | Upgrade stops on in-flight Missions until the operator chooses | As a maintainer, I want `upgrade` to name in-flight Missions and change nothing until I choose to wait or to upgrade and salvage, so that work in progress is never stranded silently (US5). | High | Open | [build] | no — a project with no in-flight Mission upgrades without asking |
| FR-010 | Salvage records a late definition, marked as such | As an operator, I want to continue an in-flight Mission by recording a definition I explicitly supply, marked as recorded after creation, or to see it named as not salvageable (US5). | Medium | Open | [build] | no — `next` refuses the same Mission before salvage |
| FR-011 | Core-owned command shells; step guidance from the recorded definition | As a maintainer, I want every harness's commands and command skills to be Core's own shells, with step guidance taken from the recorded definition at runtime, so that native delivery survives retiring the pack (US6). | High | Open | [build] | no — the test runs `init` with no pack present |
| FR-012 | Thin guidance command | As an agent, I want the guidance command that packs name to return the provider's answer, its named unavailability, or "no provider established", and nothing local (US6, BDtH D-8). | Medium | Open | [build] | no — a governed double returns its answer through the command |
| FR-013 | Unexecuted fields are refused | As a pack author, I want a definition carrying a field the executor does not act on to be refused, naming the field, with carried-as-written fields listed and accepted, so that available means executed (US7). | Medium | Open | [build] | no — every current Open Packs Mission Type loads (positive control) |
| FR-014 | Capabilities come from the definition | As a pack author, I want each executor-relevant capability of a Mission Type read from its definition, with a documented default, instead of from a table of built-in type ids (US7). | Medium | Open | [build] | no — a definition declaring a non-default value changes behaviour |
| FR-015 | Dispatch and the Op trail without the engine | As an agent, I want to dispatch, record and complete an Op with no profile or guidance engine, with a named profile recorded unverified (US8). | Medium | Open | [build] | no — `dispatch --help` fails on the base revision with the engine blocked |
| FR-016 | The bound review gate still runs | As a maintainer, I want the pre-review gate bound to the move into review to keep running from Core's configured lifecycle, so that deleting the governance graph does not silently drop a check (US8). | High | Open | [build] | no — a failing gate must block the move |
| FR-017 | The governed seam honours the provider situations and R-3 | As an operator in a governed project, I want creation to need the provider's definition, next, implement and review to proceed with the gap stated unless the pointer says `refuse`, and an explicit provider refusal to refuse (US8, D-3). | Medium | Open | [build] | no — today's default refuses next; the test asserts it proceeds |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | No reference to the deleted package | Zero source modules import or name the deleted governance package, pinned by a check that fails on reintroduction | Architecture | High | Open |
| NFR-002 | Bounded provider consultation | A governed operation facing an unreachable provider reports or refuses within 3 s, with at most one consultation per operation | Performance | High | Open |
| NFR-003 | Stable codes in their existing homes | Every new refusal carries a stable code added to its existing owner (the definition error family, the provider states, the upgrade module), shown in human and `--json` output | Operability | Medium | Open |
| NFR-004 | No new suppression | Zero new `# noqa`, `# type: ignore` or per-file ignores; complexity of every touched function ≤ 15 | Maintainability | Medium | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | No Charter release dependency | Nothing here requires a Charter release. The governed seam is exercised with contract doubles | Technical | High | Open |
| C-002 | PRs #8333 and #8334 untouched | They continue their own qualification. This Mission says which of their parts it makes redundant, if any, and changes neither | Process | High | Open |
| C-003 | No compensating machinery | Nothing is built only to keep the incumbent implementation working during its retirement. Released RC9 is the operational instrument meanwhile (Captain, 2026-12-18) | Architecture | High | Open |
| C-004 | No shadow resolver, no bundled default | No local resolution, layering, precedence, cache of a provider's answer, or bundled Mission Type (ADR-0007 §2–3, I-2) | Architecture | High | Open |
| C-005 | Lifecycle untouched | The work-package lifecycle stays Core's one configured lifecycle (R-1). FR-013 refuses a declared lifecycle instead of reading it. Field names follow Charter ADR-0089, which is Proposed; the refusal is closed-world, so it does not depend on those names | Architecture | High | Open |
| C-006 | Shipped migrations are not edited | Retired migrations are removed, and their history stays in the ledger. None is edited (DIRECTIVE_044) | Technical | High | Open |
| C-007 | Pack provisioning is not Core's | Core does not fetch, register or install packs into a Charter service. Default registration of the foundation pack is product composition (Wayfinder, Decided) | Architecture | High | Open |
| C-008 | Nothing on main | Work lands on the Mission's topic branch; nothing is pushed to `main` | Process | High | Open |

### Key Entities

- **Recorded definition**: the definition frozen into a Mission at create, or recorded late by salvage and marked as such.
- **Supplied definition**: a definition the operator placed explicitly in the project.
- **Provider pointer**: the tracked file naming the provider; the one discriminator for "governed".
- **Authored incumbent governance**: the files that mark governance authored with the deleted machinery.
- **In-flight Mission**: a Mission with no recorded definition.
- **Consolidated migration**: the one migration that replaces the 7 retired ones.
- **Op record**: the trail entry of a dispatched request.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The production source tree contains zero modules of the deleted governance package, and zero references to it — [build] · no-op passable: no
- **SC-002**: A fresh ungoverned project completes init → consolidate from an explicitly supplied Open Packs `software-dev`, with no pack bundled or fetched — [build] · no-op passable: no
- **SC-003**: Projects last upgraded by 3.2.7, rc8 and rc9 each upgrade successfully, and `migrate ledger` lists the 7 retired migrations — [build] · no-op passable: no
- **SC-004**: Zero governed or authored-governance fixtures proceed on local governance; each is answered by the provider, refused, or stated as a gap — [build] · no-op passable: no
- **SC-005**: Every configured harness's commands install and run with no pack present — [build] · no-op passable: no
- **SC-006**: No in-flight Mission is resumed without an operator choice — [build] · no-op passable: no

## Assumptions

- Open Packs' current Mission Types load in Core's reader unchanged (observed for software-dev, research, plan, documentation and qa at `4e4b2c2`).
- The consolidated migration's exact effects on incumbent state are fixed at plan. Its guarantee is that a project reaches the post-retirement state, or is refused under FR-008.
- The deletion may leave the development checkout unusable between work packages. RC9 is the instrument meanwhile (C-003).

## Decisions recorded

- **R-2** (`01MA3PA91P230N09PFHHTCMRZM`): the project carries its Mission Types. *Revised 2026-12-18:* with one source left, the "while the built-in source exists" duplicate refusal falls away; FR-005 keeps the refusal on re-supply.
- **R-3** (`01MA3PADA66Q4QY0RWETMJ5AXF`): refuse only operations that need a provider input; report elsewhere. An explicit pointer `refuse` is honoured (FR-017).
- **R-4** (`01MA3PAHHAT4H8Q4N50TCV6F53`): *superseded 2026-12-18 by the Captain.* The answer was "See if we can write a single, consolidated 3.2.7 to current migration, note there is no 4.0 yet." FR-006 follows it. No tombstone.
- **Correction, 2026-12-18 (Captain and K4::Navigator)**: 4.0.0 includes the retirement; R-8 option (b) is rejected; removal is preferred over coexistence.
- **Captain, 2026-12-18**:
  - In-flight Missions: warn, and do not proceed until the operator decides (FR-009, FR-010).
  - Authored incumbent governance: refuse, name the error, recommend cleanup and re-initialisation (FR-008).
  - Mission Types: Charter's side provisions the foundation pack by default; the CLI is not responsible (C-007; the squad's qualifications are in the research record).

- **Captain, 2026-12-18 (second round)**:
  - **Version:** "Commit to rc9 → 4.0.0". The next release is 4.0.0, the project version is set accordingly, and the consolidated migration (FR-006) targets 4.0.0. This replaces the line about the floor in US3 that depended on this decision.
  - **Installer:** "I am leaning on charter loads foundation pack by default, as an empty service is rather useless". Placement belongs to Charter and product composition, not Core (C-007). If the service itself seeds the pack, Wayfinder's Decided product composition needs the Architect's amendment.
  - **Governed 4.0.0:** "Wait for Charter". 4.0.0 is not released until a Charter release lets a governed project run end to end. This Mission still delivers the seam against a contract double (FR-017); that double is the Mission's acceptance, not the release's.

## Revision history

- 2026-12-18: first version (phase A of #74: close the governed leaks, keep the incumbent).
- 2026-12-18: rewritten deletion-first after the Captain's correction and answers. The first version's FR-001 to FR-003 (leak hardening), FR-007 (duplicate refusal while the built-in source exists), FR-011 (tombstone) and FR-012 (a new floor) fell. Dispositions are in `research/post-spec-squad.md`.

## References

- Evidence and sequencing: open-kitty/wayfinder#74, `proposal.md` §9 (the revision) and `squad-ledger.md`.
- Direction: Wayfinder ADR-0007 (Accepted); Event Horizon disposition, 17 December 2026; Wayfinder candidate-realisations, "The intended product composition" (Decided); Charter ADR-0089 (Proposed, cited for C-005 only).
