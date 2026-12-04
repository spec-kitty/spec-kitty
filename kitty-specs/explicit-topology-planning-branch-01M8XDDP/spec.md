# Mission Specification: Explicit-topology planning branch: create and read

**Mission**: `explicit-topology-planning-branch-01M8XDDP`
**Created**: 2026-12-03
**Status**: Draft
**Issues**: #7979 (create side), #7980 (read side). Parents (context only): #7545, #1619.
**Governing decision**: ADR `2026-11-06-3`, Amendment 2026-12-03 (accepted 2026-12-04). Text: [`adr-amendment.md`](adr-amendment.md).

## Intent Summary (confirmed)

- **Actor:** an operator, or an agent acting for one, who creates a Mission with an explicit `--topology` and later implements its work packages.
- **Trigger (create, #7979):** `agent mission create --topology <explicit> --target-branch <T>` is run from a checkout whose branch is not `<T>`.
- **Outcome (create):** the checkout is switched to `<T>` before anything is written, and the scaffold is committed there. The output says the checkout was switched, from which branch and to which. If the switch cannot happen, create refuses with a named code and writes nothing. It never reports success while leaving the scaffold uncommitted on another branch.
- **Trigger (read, #7980):** a command reads the PRIMARY partition of an explicit `lanes_with_coord` Mission (for example `agent action implement WP01`) while the repository root checkout is on an unrelated branch.
- **Outcome (read):** the read resolves against the Mission's planning branch (`target_branch`) in the checkout that holds it. When no checkout holds it, the command refuses with `PLANNING_CHECKOUT_MISSING`, which names the branch and the `git switch` remedy. It never says "no tasks directory" or "No mission found".
- **Invariant:** the PRIMARY/COORD partition is unchanged. Spec, metadata, decisions, work packages and `lanes.json` stay on the planning branch; status events stay on the coordination branch.
- **Operator rulings:** #7979 (2026-12-03), #7980 (2026-12-03), the ADR acceptance and the create-side scope widening to every explicit topology (2026-12-04; Decision Moments `01M8XDG1A0BSKD4VCHPK0P9GF1`, `01M8XDG371Q2NZ3DE6JCGBXKCC`).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - An explicit create lands its scaffold on the target (Priority: P1)

An operator in a repository root checkout on `main` creates a Mission with `--topology lanes_with_coord --target-branch mission/example`, where `mission/example` exists and is not checked out anywhere.

**Why this priority**: today create reports success and leaves the planning surface unusable (#7979).

**Independent Test**: run that create in a scratch repository and check the branch the checkout holds, the commits on `mission/example`, and `git status`.

**Acceptance Scenarios**:

1. **Given** a clean checkout on `main` and an existing, unchecked-out `mission/example`, **When** the explicit `lanes_with_coord` create runs, **Then** the checkout is on `mission/example`, the scaffold (`meta.json`, `tasks/`) is committed there, `git status` shows no Mission files other than the deliberately untracked `spec.md`, the JSON carries `checkout_switched: {"from": "main", "to": "mission/example"}`, and the human output prints one line naming both branches.
2. **Given** the checkout already on `mission/example`, **When** the same create runs, **Then** no switch happens, there is no `checkout_switched` key, and the result is the same as today.
3. **Given** the same layout with `--topology lanes`, `coord` or `single_branch` on an unprotected target, **When** create runs, **Then** it behaves as in scenario 1.

---

### User Story 2 - The create refuses up front when it cannot switch (Priority: P1)

**Why this priority**: the ruling forbids a silent success, and a half-written scaffold is worse than a refusal.

**Independent Test**: for each refusal cause, run the create and check the exit code, the error code, and that nothing changed (branch, index, working tree, branches, worktrees).

**Acceptance Scenarios**:

1. **Given** a target branch that does not exist, **When** the explicit create runs, **Then** it exits 1 with `TARGET_BRANCH_MISSING`. When `origin/<T>` exists, the remedy names `git branch <T> origin/<T>`.
2. **Given** uncommitted changes in the checkout, **When** the explicit create runs, **Then** it exits 1 with `WRITE_CHECKOUT_DIRTY`.
3. **Given** the target checked out in another worktree, **When** the explicit create runs, **Then** it exits 1 with `TARGET_CHECKED_OUT_ELSEWHERE`, naming that worktree's path.
4. In every refusal case, nothing is written: no Mission directory, no coordination branch or worktree, and no branch switch.

---

### User Story 3 - Implement finds an explicit Mission's work package from another branch (Priority: P1)

An explicit `lanes_with_coord` Mission has finalized tasks on `mission/example`. The repository root checkout is on `main`.

**Why this priority**: `implement` is blocked with a false "no tasks" refusal (#7980).

**Independent Test**: create and finalize such a Mission, put the planning branch in a second checkout, switch the root to `main`, and run a PRIMARY read (`agent action implement WP01`, `agent tasks status`).

**Acceptance Scenarios**:

1. **Given** a non-lane checkout (other than the root) holding `mission/example`, **When** a PRIMARY read runs from the root on `main`, **Then** it reads that checkout's Mission directory.
2. **Given** no checkout holding `mission/example`, **When** `agent action implement WP01 --mission <h>` runs, **Then** it refuses with `PLANNING_CHECKOUT_MISSING`, naming `mission/example` and `git switch mission/example`, and never says "no tasks directory" or "No mission found".
3. **Given** a stale Mission directory left untracked in the root on `main` (the reporter's variant) and no checkout holding the planning branch, **When** the read runs, **Then** the result is the same refusal as scenario 2.
4. **Given** a settled default Mission (`lanes_with_coord`) with the root on an unrelated branch, **When** the read runs, **Then** it still reads the coordination worktree's copy (regression).

### Edge Cases

- The root checkout holds the planning branch (the common case): the composed path is used and nothing else is probed.
- The planning branch is held only by a lane worktree: it does not count as a holder, as for FR-061.
- The holder's `meta.json` names another Mission, or the root carries a stale copy: never used as the holder.
- The coordination branch's creation event is unreadable or malformed: the read refuses and does not fall back to the root checkout.
- An owned-checkout create, or a protected-target `single_branch` create that mints its own Mission branch: the create side is unchanged.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | ADR amendment landed | As a maintainer, I want ADR `2026-11-06-3` to carry the accepted 2026-12-03 amendment (the text in `adr-amendment.md`) so that the create and read rules have one recorded authority. | High | Open | build | no |
| FR-002 | Create switches to the target | As an operator, I want an explicit-topology create (not owned, not a protected `single_branch` mint) whose target differs from the checked-out branch to switch the write checkout to the target before any Mission write and commit the scaffold there, so that the planning surface is usable as created. | High | Open | build | no |
| FR-003 | Switch is reported | As an operator, I want the create JSON to carry `checkout_switched` (`from`, `to`) and the human output to print one line naming both branches whenever the switch happened, and neither when it did not, so that I know my checkout moved. | High | Open | build | no |
| FR-004 | Missing target refused | As an operator, I want a create whose target branch does not exist locally to exit 1 with `TARGET_BRANCH_MISSING` before any write, naming `git branch <T> <remote>/<T>` when a remote-tracking ref exists, so that a typo never creates a branch silently. | High | Open | build | no |
| FR-005 | Dirty checkout refused | As an operator, I want a create that would switch a checkout with uncommitted changes to exit 1 with `WRITE_CHECKOUT_DIRTY` before any write, so that my work is never carried across branches. | High | Open | build | no |
| FR-006 | Occupied target refused | As an operator, I want a create whose target is checked out in another worktree to exit 1 with `TARGET_CHECKED_OUT_ELSEWHERE` naming that worktree, before any write. | High | Open | build | no |
| FR-007 | No silent uncommitted success | As an operator, I want an explicit create whose checkout matches the target never to report a branch mismatch as "protected or unavailable target"; the only uncommitted scaffold file after a successful create is the deliberately untracked `spec.md` (plus files skipped because the target is protected, as today). | High | Open | build | no |
| FR-008 | PRIMARY reads follow the planning branch | As an agent, I want PRIMARY-partition reads of an explicit `lanes_with_coord` Mission to resolve to the Mission directory in the non-lane checkout that holds its `target_branch`, through the existing holder lookup, so that `implement` finds its work packages whatever branch the root holds. | High | Open | build | no |
| FR-009 | Planning branch found without the root | As an agent, I want the planning branch of such a Mission to be found from its coordination branch's `MissionCreated` event when the root carries no `meta.json` for it, confirmed against the holder's own `meta.json` (same `mission_id`, explicit `lanes_with_coord`, same `target_branch`), so that the Mission is found by handle. | High | Open | build | no |
| FR-010 | Unheld planning branch refused precisely | As an agent, I want a PRIMARY read of such a Mission whose planning branch no non-lane checkout holds to refuse with `PLANNING_CHECKOUT_MISSING`, naming the target branch and `git switch <T>` (and `git branch <T> <remote>/<T>` when only a remote has it), never "no tasks directory" or "No mission found". | High | Open | build | no |
| FR-011 | Default Missions unchanged | As a maintainer, I want the FR-061 default-Mission placement (settled and unsettled, landed and not) to behave exactly as before, pinned by a regression test with the root on an unrelated branch. | Medium | Open | ratchet | yes |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | No extra cost outside the rule | A PRIMARY read of a Mission the rule does not cover (default, legacy, landed, other explicit topologies) runs 0 additional git subprocesses; a covered Mission runs at most 1 additional worktree listing (asserted by tests). | Performance | Medium | Open |
| NFR-002 | Fail closed | 0 code paths fall back to the root checkout's composed directory for an explicit `lanes_with_coord` Mission whose planning branch the root does not hold; an unreadable `meta.json`, creation event or git failure raises a typed error (asserted by tests for each). | Reliability | High | Open |
| NFR-003 | Refusals write nothing | For each of the three create refusals, the repository state (branches, HEAD, index, working tree, worktree list) is byte-identical before and after (asserted by tests). | Reliability | High | Open |
| NFR-004 | Quality gates | New and changed code passes `ruff check`, `ruff format --check` and `mypy` with 0 new findings, and every new branch is covered by tests (diff-cover ≥ 90%). | Maintainability | High | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | Partition unchanged | The PRIMARY/COORD artifact partition (`mission_runtime/artifacts.py`) is not changed. | Technical | High | Open |
| C-002 | One predicate, one seam | Which Missions the planning-branch rule covers is decided by one predicate in `mission_runtime/resolution.py` (the home `test_default_mission_rule_single_home.py` enforces), read by the existing holder locator; no new read path or read-side-bypass caller is added. | Technical | High | Open |
| C-003 | Red-first from current main | Each fix starts from a failing reproduction through the pre-existing entry point (`agent mission create`, `agent action implement`) on current `main`. | Process | High | Open |
| C-004 | Keep clear of #7978 | The claim diagnostic files a parallel runner changes for #7978 are not edited; any need to touch the claim path is coordinated through the dispatcher. | Process | High | Open |
| C-005 | Reuse existing codes | `WRITE_CHECKOUT_DIRTY` and `PLANNING_CHECKOUT_MISSING` are reused; only `TARGET_BRANCH_MISSING` and `TARGET_CHECKED_OUT_ELSEWHERE` are new. | Technical | Medium | Open |

### Key Entities

- **Planning branch**: the branch that carries a Mission's PRIMARY partition. For a default Mission it is `meta.mission_branch` until the Mission lands; for an explicit-topology Mission it is `meta.target_branch`.
- **Holder**: the non-lane checkout that has the planning branch checked out.
- **Creation event**: the `MissionCreated` event on the coordination branch, which records `target_branch`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The #7979 reproduction (explicit create from `main` targeting an existing, unchecked-out branch) ends with 0 uncommitted Mission files besides `spec.md`, and the target branch carries the scaffold commit. — [build] · no-op passable: no
- **SC-002**: The #7980 reproduction (`implement WP01` with the root on `main`) either reads the holder or prints `PLANNING_CHECKOUT_MISSING` naming the planning branch, in 100% of runs; "no tasks directory" or "No mission found" appears in 0 runs. — [build] · no-op passable: no
- **SC-003**: All 3 create refusal causes exit 1 with their named code and leave the repository unchanged. — [build] · no-op passable: no
- **SC-004**: The existing FR-061 default-Mission placement tests stay green with 0 expectation changes. — [ratchet] · no-op passable: yes

## Assumptions

- The planning branch of an explicit `lanes_with_coord` Mission (`topology_source: explicit`) is `meta.target_branch` until it lands; a landed or legacy Mission is read where the root holds it (research R-3).
- A remote-only target is "missing" for the create (the remedy creates the local branch first), matching the existing `PLANNING_CHECKOUT_MISSING` remote wording.
