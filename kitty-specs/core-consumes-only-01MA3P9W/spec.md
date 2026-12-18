# Mission Specification: Core consumes only

**Mission Branch**: `kitty/mission-core-consumes-only-01MA3P9W` (lands on `feat/core-consumes-only`)
**Created**: 2026-12-18
**Status**: Draft
**Input**: Operator instruction, 2026-12-18: "Specify now, answers as recommended". This specifies phase A of the retirement proposal in Wayfinder PR open-kitty/wayfinder#74 (`docs/research/governance-responsibility-transfer-2026-12/proposal.md`), under Wayfinder ADR-0007 (Accepted).

## Intent Summary

The operator directed specification without a further interview. The confirmed intent below is the proposal's phase A plus the operator's answers to its decisions R-2, R-3 and R-4, which are recorded as resolved Decision Moments.

- **Primary actors**:
  - an operator or agent running Spec Kitty in a project that names a governance provider (*governed*);
  - one doing so in a project that names none (*ungoverned*);
  - a maintainer upgrading an existing project.
- **Trigger**: any Spec Kitty command that hands work to a performer or gives it guidance (create, next, implement, review, dispatch, the guidance command), and `upgrade`.
- **Desired outcome**: Core behaves as a consumer of governance only.
  - A governed project receives its provider's answer or a named unavailability, never a locally resolved substitute.
  - An ungoverned project runs on definitions it explicitly supplies or on the current built-in path, with no hidden precedence between them.
  - Core's own operating surface and upgrade path no longer depend on the governance machinery that a later phase will remove.
- **Invariant**:
  - Unavailability is never read as absence.
  - No source of governance or Mission Type definitions silently takes precedence over another.
- **Out of scope**: deleting the governance package itself (a later phase, after qualification); the work-package lifecycle; anything requiring a Charter release.

## Domain Language

| Term | Meaning here | Avoid |
|------|--------------|-------|
| Provider | The governance service a project names as authoritative (Charter) | "backend", "sync" |
| Governed project | A project whose tracked provider pointer names a provider | "connected" |
| Ungoverned project | A project that names no provider. Absence is an ordinary state | "offline", "unconfigured" |
| Incumbent governance | Governance state held by Core's own machinery: a project charter, activation ledger or synthesized material, with no provider pointer | "legacy charter" (without qualification) |
| Supplied definition | A Mission Type definition the project places explicitly in its own definitions directory | "override", "custom type" |
| Recorded definition | The definition a Mission was created with, kept in the Mission with its digest and provenance | "cached definition" |
| Named unavailability | A refusal or a stated gap that carries a stable code saying why the provider gave no answer | "fallback" |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A governed project never runs on local governance (Priority: P1)

An agent in a governed project runs `dispatch`, asks for guidance with the guidance command, or continues a Mission that was created before the project named its provider. Today these answer from Core's local engine. After this Mission, each one gets either the provider's answer or a named unavailability. If neither is possible, the operation refuses or reports the gap, as User Story 2 describes.

**Why this priority**: it is the leak that ADR-0007 sections 2 and 3 forbid, and it is live today.

**Independent Test**: in a fixture project with a provider pointer and no reachable provider, run each of the three operations. Each must produce a named unavailability and no locally resolved guidance. The same fixture without the pointer must still produce local guidance; that is the positive control.

**Acceptance Scenarios**:

1. **Given** a governed project whose provider is unreachable, **When** an agent runs the guidance command for an action, **Then** the output names the provider's unavailability with a stable code and contains no locally resolved governance.
2. **Given** a governed project, **When** an agent runs `dispatch`, **Then** the dispatch does not assemble guidance locally. The Op is still recorded, and its guidance section is the provider's answer or the named unavailability.
3. **Given** a governed project with a Mission created before the pointer existed (no recorded definition), **When** an agent advances it, **Then** Core reports that the Mission has no recorded definition and does not resolve one from local material.

---

### User Story 2 - Provider unavailability refuses only what needs it (Priority: P1)

An operator in a governed project works while the provider is down. Creating a Mission needs a definition the provider must supply, so creation refuses with a named code. `next`, `implement` and `review` proceed, and their prompts state the gap with the same code (decision R-3).

**Why this priority**: today the default refuses all hand-offs for the whole project. That is a blanket gate, which ADR-0007 section 3 excludes.

**Independent Test**: one governed fixture with an unreachable provider. Mission creation refuses, and `next`, `implement` and `review` proceed with the gap stated. An explicit refusal from a provider still refuses every operation; that is the control.

**Acceptance Scenarios**:

1. **Given** a governed project with an unreachable provider, **When** an operator creates a Mission, **Then** creation refuses before writing anything and names the unavailability.
2. **Given** the same project, **When** an agent runs `next`, `implement` or `review`, **Then** the operation proceeds and the prompt states that governance was unavailable, with the code.
3. **Given** a provider that answers with an explicit refusal, **When** any of these operations runs, **Then** it refuses.

---

### User Story 3 - Incumbent governance is never silently dropped (Priority: P1)

A maintainer upgrades a project that holds incumbent governance (a project charter or activation ledger) and names no provider. Today that project is "ungoverned" by the pointer test. Once the incumbent machinery is removed, it would quietly lose its governance. After this Mission, Core recognises incumbent governance without a pointer and says so: it names the state and the way to move the project to a provider. It does not treat the project as ungoverned without a word.

**Why this priority**: it is the guarantee that blocks demolition (proposal G-2), and it is cheapest to establish before anything is removed.

**Independent Test**:
- A fixture with an incumbent charter and no pointer: Core reports the incumbent state, with a stable code, on the operations the plan names.
- A fixture with neither: Core reports nothing (absence is ordinary).
- A fixture with a pointer: Core follows the governed path.

**Acceptance Scenarios**:

1. **Given** a project with incumbent governance and no pointer, **When** an operator runs `doctor` or a hand-off operation, **Then** Core names the incumbent state and the move, with a stable code.
2. **Given** a project with no incumbent governance and no pointer, **When** the same commands run, **Then** nothing about governance is reported.

---

### User Story 4 - An ungoverned project has one definition per Mission Type, never two (Priority: P2)

An operator places a Mission Type definition in the project's definitions directory under an id that the built-in path also provides. Today the supplied one silently wins. After this Mission, creation refuses, names the id and both sources, and says how to resolve the clash. A supplied id with no built-in twin runs as today (decision R-2).

**Why this priority**: D-1a excludes implicit precedence. The supplied directory is the only ungoverned source that survives the built-in pack's retirement, so the duplicate check must exist before that retirement.

**Independent Test**: on one fixture, a supplied `software-dev` definition makes creation refuse, and a supplied id that does not clash creates normally from the supplied copy.

**Acceptance Scenarios**:

1. **Given** a supplied definition whose id the built-in path also provides, **When** an operator creates a Mission of that type, **Then** creation refuses before writing anything, naming the id and both sources.
2. **Given** a supplied definition with a unique id, **When** an operator creates a Mission of that type, **Then** the Mission is created from the supplied definition and records it.

---

### User Story 5 - A definition is run as written or refused (Priority: P2)

A pack author writes a Mission Type definition with a field the executor does not act on, such as a declared lifecycle, step dependencies, substeps or on-demand steps. Today some such fields are read and ignored. After this Mission, the executor either acts on each field it accepts or refuses the definition with a code naming the unsupported field. A Mission Type's capabilities (for example, whether it produces code or needs a substantive specification) come from the definition itself, not from a table of known built-in types held in code.

**Why this priority**: "present and valid is available" (D-1a) is only honest if what is accepted is executed.

**Independent Test**: a definition containing one unsupported field is refused with that field named. The same definition without the field is accepted (positive control). A definition that declares a capability has it applied; one that omits it gets the documented default.

**Acceptance Scenarios**:

1. **Given** a definition with a `lifecycle` key, **When** it is loaded, **Then** it is refused with a code naming the key, until a later Mission supports lifecycles.
2. **Given** a definition declaring that it produces code, **When** a Mission runs, **Then** the code-producing behaviour applies without the type's id appearing in any built-in table.

---

### User Story 6 - Dispatch works without a provider (Priority: P2)

An agent in an ungoverned project dispatches a request. The Op is opened, recorded in the Op trail and can be closed, whether or not any profile or guidance is available (decision R-7, recommended and pending; this story does not depend on its outcome).

**Why this priority**: the Op trail is Core's execution record (proposal G-8), and dispatch currently imports the governance engine just to start.

**Independent Test**: in a fixture where the governance engine cannot be imported, dispatch opens, records and closes an Op.

**Acceptance Scenarios**:

1. **Given** an ungoverned project, **When** an agent dispatches a request with no profile, **Then** an Op is recorded and can be completed.

---

### User Story 7 - Upgrades survive the removal of the governance package (Priority: P2)

A maintainer upgrades a project from a supported earlier release. Several shipped migrations import the governance package. After this Mission, a migration can be retired without its module being importable. The retired migration keeps its id, its ledger partition and its recorded content hash, and the migration ledger reads unchanged. A project older than the ledger is told to upgrade through an earlier release first (decision R-4).

**Why this priority**: without it, removing the package later breaks every upgrade (proposal G-1).

**Independent Test**:
- A fixture registry in which one migration module cannot be imported: `upgrade` and `migrate ledger` still run.
- `migrate ledger` reports the retired migration with its recorded hash.
- A project below the floor is refused with a named code and the release to use.
- The same fixture with the module importable behaves as today (control).

**Acceptance Scenarios**:

1. **Given** a retired migration whose module cannot be imported, **When** `migrate ledger` runs, **Then** it lists the migration by id, with its partition and recorded hash, and does not fail.
2. **Given** a project whose recorded version is below the floor, **When** `upgrade` runs, **Then** it refuses before changing anything, naming the floor and the release to upgrade through.

---

### User Story 8 - Core's own operating surface does not depend on governance material (Priority: P3)

A maintainer installs Spec Kitty into a project for any configured harness. The slash commands and command skills that teach an agent how to drive Core come from Core's own assets, not from a governance pack's Mission Type step prompts. Utilities that live in the governance package for historical reasons (repository-root resolution, content hashing, encoding recovery, path constants) are reachable without importing it. So is the build's pack placement.

**Why this priority**: it removes the coupling that blocks retiring the built-in pack (ADR-0007 I-2). It is the largest of the eight changes and has no user-visible behaviour change, so it ranks last.

**Independent Test**:
- `init` for every configured harness installs the same command set whether or not the built-in pack's Mission Type step prompts are present.
- The listed utilities, the upgrade runner and the build's pack placement import without the governance package (an import-boundary check that fails if one is reintroduced; the control is that check run against the current tree).

**Acceptance Scenarios**:

1. **Given** a source tree without the built-in pack's step prompts, **When** `init` runs for each configured harness, **Then** every slash command and command skill is installed.
2. **Given** the moved utilities, **When** the import boundary is checked, **Then** no execution-path, upgrade or build module imports the governance package for them.

### Edge Cases

- **A pointer exists but cannot be read.** This is "provider established, unavailable", never "ungoverned" (unchanged from #8317).
- **Both a pointer and incumbent governance are present.** The pointer wins. The incumbent state is reported as residue to remove, and is not consulted.
- **A Mission created before the pointer and still in flight.** User Story 1, scenario 3 applies.
- **A supplied definition directory whose id does not match its content.** It is refused, as today.
- **A retired migration whose module is still importable.** Behaviour is unchanged; the tombstone is not used.
- **`dispatch` with an explicit profile in an ungoverned project.** Out of scope; R-7 is still open. The Op is recorded either way.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | The guidance command consults the provider in a governed project | As an agent in a governed project, I want the guidance command to return the provider's answer or a named unavailability, so that I never act on locally resolved governance. | High | Open | [build] | no — same fixture without the pointer must still produce local guidance |
| FR-002 | Dispatch consults the provider in a governed project | As an agent, I want dispatch in a governed project to carry the provider's answer or a named unavailability instead of local guidance, so that dispatched work follows established governance. | High | Open | [build] | no — paired with the ungoverned fixture |
| FR-003 | A governed Mission without a recorded definition is reported, not resolved locally | As an operator, I want a Mission without a recorded definition in a governed project to be reported as such, so that it never runs on a local definition. | High | Open | [build] | no — a Mission with a recorded definition on the same fixture advances |
| FR-004 | Unavailability refuses only operations that need provider input | As an operator, I want Mission creation to refuse and next/implement/review to proceed with the gap stated when the provider is unavailable, so that unrelated work is not blocked (R-3). | High | Open | [build] | no — today's default refuses next; the test asserts it proceeds |
| FR-005 | Explicit provider refusals still refuse | As an operator, I want an explicit refusal from the provider to stop every operation, so that a provider's obligations are honoured. | High | Open | [ratchet] | no — paired with FR-004 on the same fixture |
| FR-006 | Incumbent governance without a pointer is named | As a maintainer, I want Core to recognise a project charter or activation ledger with no provider pointer and report it with a stable code and the move to make, so that a governed project is never silently treated as ungoverned. | High | Open | [build] | no — a fixture with neither reports nothing |
| FR-007 | Duplicate Mission Type ids are refused | As an operator, I want creation to refuse when a supplied definition's id is also provided by the built-in path, naming both sources, so that no definition silently wins (R-2). | Medium | Open | [build] | no — a unique supplied id creates normally |
| FR-008 | Unsupported definition fields are refused | As a pack author, I want a definition containing a field the executor does not act on to be refused with that field named, so that "available" means "executed as written". | Medium | Open | [build] | no — the same definition without the field is accepted |
| FR-009 | Mission Type capabilities come from the definition | As a pack author, I want capabilities such as "produces code" and "requires a substantive specification" to come from the definition, with a documented default, instead of a table of built-in type ids held in code. | Medium | Open | [build] | no — a definition declaring a non-default value must change behaviour |
| FR-010 | Dispatch and the Op trail work without the governance engine | As an agent in an ungoverned project, I want to dispatch, record and complete an Op even when no profile or guidance is available. | Medium | Open | [build] | no — the test makes the governance engine unimportable |
| FR-011 | A migration can be retired without importing it | As a maintainer, I want a retired migration to keep its id, partition and recorded content hash without its module being importable, so that upgrades and the ledger read survive removal of the governance package (R-4). | Medium | Open | [build] | no — the same registry with the module importable behaves as today |
| FR-012 | Projects below the ledger floor are routed through an earlier release | As a maintainer, I want `upgrade` to refuse a project older than the migration ledger, naming the floor and the release to upgrade through, before changing anything (R-4). | Medium | Open | [build] | no — a project at the floor upgrades |
| FR-013 | Core's operating commands come from Core's own assets | As a maintainer, I want every configured harness's slash commands and command skills installed from Core-owned sources, so that retiring the built-in pack's step prompts does not remove them. | Low | Open | [build] | no — the test removes the pack's step prompts |
| FR-014 | Non-governance utilities are reachable without the governance package | As a maintainer, I want repository-root resolution, content hashing, encoding recovery, path constants and the build's pack placement to live outside the governance package, so that the execution path, upgrade runner and build do not import it. | Low | Open | [build] | no — an import-boundary check fails on reintroduction |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | Ungoverned behaviour unchanged | For a project with no pointer, no incumbent governance and no duplicate supplied id, the files `init` installs and the prompts `next` renders are byte-identical before and after the Mission, on the existing journey fixtures | Compatibility | High | Open |
| NFR-002 | Bounded provider consultation | An operation facing an unreachable provider reports or refuses within 3 s (the SG-3 trial measured 2.4 s), with at most one consultation per operation | Performance | High | Open |
| NFR-003 | Stable codes | Every new refusal or report carries a stable code documented in one place, and the code appears in both human and `--json` output | Operability | Medium | Open |
| NFR-004 | No new suppression | Zero new `# noqa`, `# type: ignore` or per-file ignores; complexity of every touched function ≤ 15 | Maintainability | Medium | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | No deletion of the governance package | This Mission does not remove `src/charter` or its CLI group. Demolition is a later phase, gated on qualification | Scope | High | Open |
| C-002 | No Charter release dependency | Nothing here requires a Charter release or the Charter client. The provider-answer path is exercised through the existing provider seam with test doubles | Technical | High | Open |
| C-003 | Do not block in-flight work | Do not block or alter PRs #8333 and #8334. Where this Mission touches the same seam (provider states), it builds on main and leaves the adapter's internals to its author | Process | High | Open |
| C-004 | No new shadow resolver | No change may add a local resolution, layering, precedence or cache of a provider's answer (ADR-0007 §2–3) | Architecture | High | Open |
| C-005 | Lifecycle untouched | The work-package lifecycle and its lanes are out of scope (Event Horizon D-7 interim freeze; ADR-0008 Proposed). FR-008 refuses a declared lifecycle instead of reading it | Architecture | High | Open |
| C-006 | Shipped migrations are not edited | Retirement uses the new tombstone or supersession, never an edit of a shipped migration module (DIRECTIVE_044) | Technical | High | Open |
| C-007 | Pointer schema is not Core's | Core does not add keys to the provider pointer. The existing `on_unavailable` key keeps working, and its semantics are narrowed by FR-004. Its ownership moves to the pointer schema's owner, outside this Mission | Architecture | Medium | Open |

### Key Entities

- **Provider pointer**: the tracked file naming the project's provider. Its presence is the one discriminator for "governed".
- **Incumbent governance state**: a project charter, activation ledger or synthesized material that Core's machinery holds, with no pointer.
- **Supplied definition**: a Mission Type definition directory placed by the project.
- **Recorded definition**: the definition frozen into a Mission at create, with its digest and provenance.
- **Retired migration (tombstone)**: a ledger entry that keeps id, partition and recorded content hash without its module being importable.
- **Op record**: the trail entry of a dispatched request.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In a governed fixture, zero of the six guidance-bearing operations (create, next, implement, review, dispatch, the guidance command) produce locally resolved governance. The same six in an ungoverned fixture still produce it — [build] · no-op passable: no
- **SC-002**: With the provider unreachable, Mission creation refuses, and `next`, `implement` and `review` complete with the gap stated, in a single run of the journey — [build] · no-op passable: no
- **SC-003**: A project with incumbent governance and no pointer is reported by name in 100% of the operations the plan designates, and a clean ungoverned project in none — [build] · no-op passable: no
- **SC-004**: `upgrade` and `migrate ledger` complete on a registry where every migration module that imports the governance package has been made unimportable — [build] · no-op passable: no
- **SC-005**: Installing for every configured harness yields the full command set with the built-in pack's step prompts absent — [build] · no-op passable: no
- **SC-006**: The count of execution-path, upgrade and build modules importing the governance package falls, and the import-boundary check pins it so that it cannot rise — [ratchet] · no-op passable: no

## Assumptions

- The provider seam from #8317 (main) is the integration point. The Charter adapter (#8334) plugs into it later without changes to this Mission's behaviour.
- "Supported earlier release" for FR-012 means the oldest release that wrote the migration ledger. The exact floor version is fixed at plan.
- The operations that report incumbent governance (FR-006) are fixed at plan. At least `doctor` and the hand-off operations are included.

## Decisions recorded

- **R-2** (`01MA3PA91P230N09PFHHTCMRZM`): the project carries its Mission Types, and Core reads only its supplied-definitions directory; a duplicate id is refused while the built-in source still exists.
- **R-3** (`01MA3PADA66Q4QY0RWETMJ5AXF`): refuse only operations that need a provider input, and report elsewhere; per-operation obligations are the target; the pointer key belongs to the pointer schema's owner.
- **R-4** (`01MA3PAHHAT4H8Q4N50TCV6F53`): an import-free tombstone for ledger-era migrations, plus a version floor below the ledger.

The operator gave all three on 2026-12-18 ("answers as recommended"). R-1 and R-5 to R-8 remain open and do not gate this Mission.

## References

- Evidence and sequencing: open-kitty/wayfinder#74, `proposal.md` §2.3 (G-1, G-2, G-8), §3 (X-1, X-3, X-4, X-9) and §5 phase A.
- Direction: Wayfinder ADR-0007 (Accepted); Event Horizon disposition, 17 December 2026; ADR-0008 (Proposed, cited only for C-005).
