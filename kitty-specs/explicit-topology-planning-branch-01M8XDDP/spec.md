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
4. **Given** a `single_branch` work package `in_progress` in the checkout, **When** the explicit create runs, **Then** it exits 1 with `WRITE_CHECKOUT_OCCUPIED`.
5. In every refusal case, nothing is written: no Mission directory, no coordination branch or worktree, and no branch switch.
6. **Given** a checkout on a topic branch and an explicit `lanes_with_coord` create whose target is the protected `main`, **When** create runs, **Then** it switches to `main` and today's protected-target handling applies (the scaffold commit is skipped as protected); the switch is reported.

---

### User Story 3 - Implement finds an explicit Mission's work package from another branch (Priority: P1)

An explicit `lanes_with_coord` Mission has finalized tasks on `mission/example`. The repository root checkout is on `main`.

**Why this priority**: `implement` is blocked with a false "no tasks" refusal (#7980).

**Independent Test**: create and finalize such a Mission, put the planning branch in a second checkout, switch the root to `main`, and run a PRIMARY read (`agent action implement WP01`, `agent tasks status`).

**Acceptance Scenarios**:

1. **Given** a non-lane checkout (other than the root) holding `mission/example`, and **no** copy of the Mission directory in the root on `main`, **When** a PRIMARY read runs from the root (`agent action implement WP01`), **Then** it finds the Mission by handle and reads that checkout's Mission directory.
2. **Given** no checkout holding `mission/example`, **When** `agent action implement WP01 --mission <h>` runs, **Then** it refuses with `PLANNING_CHECKOUT_MISSING`, naming `mission/example` and `git switch mission/example`, and never says "no tasks directory" or "No mission found".
3. **Given** a stale Mission directory left untracked in the root on `main` (the reporter's variant) and no checkout holding the planning branch, **When** the read runs, **Then** it refuses with `PLANNING_CHECKOUT_MISSING`, and the remedy first says to move or remove the stale untracked `kitty-specs/<mission>/` copy in the repository root checkout (otherwise `git switch` would refuse to overwrite it); a tracked copy gets no such advice.
4. **Given** a settled default Mission (`lanes_with_coord`) with the root on an unrelated branch, **When** the read runs, **Then** it still reads the coordination worktree's copy (regression).
5. **Given** the layouts of scenarios 1 and 2, **When** `agent tasks status --mission <h>` runs, **Then** it reports the Mission (held) or refuses with `PLANNING_CHECKOUT_MISSING` (unheld).
6. **Given** the layout of scenario 1, **When** a PRIMARY write commits (`spec-kitty spec-commit` of a planning file), **Then** the file is written in, and committed from, the holder on `mission/example`, never in the root checkout on `main` (the PRIMARY placement is one rule for reads and writes, as FR-061 is for default Missions).

### Edge Cases

- The root checkout holds the planning branch (the common case): the composed path is used and nothing else is probed.
- The planning branch is held only by a lane worktree: it does not count as a holder, as for FR-061.
- The holder's `meta.json` names another Mission, or the root carries a stale copy: never used as the holder.
- The coordination branch's creation event is unreadable or malformed, or the planning branch's `meta.json` does not confirm the Mission (absent, another `mission_id`, another topology or target): the read refuses and does not fall back to the root checkout.
- The planning lane's workspace (`implement` of a `planning_artifact` work package) follows the same holder (operator ruling 2026-12-04): the holder of the planning branch, the root when it holds it, else `PLANNING_CHECKOUT_MISSING`.
- A retry of an explicit create over a leftover untracked scaffold (a #7979 victim's) refuses `WRITE_CHECKOUT_DIRTY`, naming the paths: only `.kittify/` counts as Spec Kitty's own state for the switch.
- An explicit `coord` Mission keeps today's read placement (operator scope ruling 2026-12-04: the read side covers `lanes_with_coord` only); a follow-up issue is drafted in the PR for the operator to file.
- An owned-checkout create, or a protected-target `single_branch` create that mints its own Mission branch: the create side is unchanged.

## Requirements *(mandatory)*

### Functional Requirements

| ID | Title | User Story | Priority | Status | Delivery | No-op passable? |
|----|-------|------------|----------|--------|----------|-----------------|
| FR-001 | ADR amendment landed | As a maintainer, I want ADR `2026-11-06-3` to carry the accepted 2026-12-03 amendment (the text in `adr-amendment.md`) so that the create and read rules have one recorded authority. | High | Open | build | no |
| FR-002 | Create switches to the target | As an operator, I want an explicit-topology create (not owned, not a protected `single_branch` mint) whose target differs from the checked-out branch to switch the write checkout to the target before any Mission write and commit the scaffold there, so that the planning surface is usable as created. | High | Open | build | no |
| FR-003 | Switch is reported | As an operator, I want the create JSON to carry `checkout_switched` (`from`, `to`) and the human output to print one line naming both branches whenever the switch happened, and neither when it did not, so that I know my checkout moved. | High | Open | build | no |
| FR-004 | Missing target refused | As an operator, I want a create whose target branch does not exist locally to exit 1 with `TARGET_BRANCH_MISSING` before any write, naming `git branch <T> <remote>/<T>` when a remote-tracking ref exists, so that a typo never creates a branch silently. | High | Open | build | no |
| FR-005 | Dirty or occupied checkout refused | As an operator, I want a create that would switch a checkout with uncommitted changes, or one where a `single_branch` work package is `in_progress`, to exit 1 with `WRITE_CHECKOUT_DIRTY` or `WRITE_CHECKOUT_OCCUPIED` (the write-checkout switch core's own refusals) before any write, so that my work is never carried across branches. | High | Open | build | no |
| FR-006 | Occupied target refused | As an operator, I want a create whose target is checked out in another worktree to exit 1 with `TARGET_CHECKED_OUT_ELSEWHERE` naming that worktree, before any write. | High | Open | build | no |
| FR-007 | No silent uncommitted success | As an operator, I want every successful explicit-topology create (not owned) to report `branch_matches_target: true` or a minted Mission branch, so that the HEAD-mismatch "protected or unavailable target" skip is never the outcome; the only uncommitted scaffold file is the deliberately untracked `spec.md` (plus files skipped because the target is protected, as today). | High | Open | build | no |
| FR-008 | PRIMARY placement follows the planning branch | As an agent, I want the PRIMARY partition (reads and writes) of an explicit `lanes_with_coord` Mission that has not landed to resolve to the Mission directory in the non-lane checkout that holds its `target_branch`, through the existing FR-061 holder locator, so that `implement` finds its work packages whatever branch the root holds. | High | Open | build | no |
| FR-009 | Planning branch found without the root | As an agent, I want the planning branch of such a Mission to be found from its coordination branch's `MissionCreated` event when the root carries no `meta.json` for it, confirmed by the Mission's own `meta.json` (same `mission_id`, explicit `lanes_with_coord`, same `target_branch`): the holder's copy when a checkout holds the branch, else the copy committed on the branch; a failed confirmation refuses, so that the Mission is found by handle. | High | Open | build | no |
| FR-010 | Unheld planning branch refused precisely | As an agent, I want a lookup or PRIMARY read of such a Mission whose planning branch no non-lane checkout holds to refuse with `PLANNING_CHECKOUT_MISSING`, naming the target branch and `git switch <T>` (preceded by `git branch <T> <remote>/<T>` when only a remote has it, and by moving the stale root copy when one exists), never "no tasks directory" or "No mission found". The refusal is a kind existing handlers already render: a not-found refusal at the lookup (the not-found exit codes) and a PRIMARY-metadata refusal at the read. | High | Open | build | no |
| FR-012 | Planning lane follows the holder | As an agent, I want `implement` of a `planning_artifact` work package of a covered explicit Mission to resolve its workspace to the checkout holding the planning branch (the root when it holds it), refusing `PLANNING_CHECKOUT_MISSING` when none does, so that planning work is written on the planning branch (operator ruling 2026-12-04). | High | Open | build | no |
| FR-013 | One code at every handler | As a scripted caller, I want `agent action implement`, `agent tasks status --json` and `next --json` to report this refusal as `PLANNING_CHECKOUT_MISSING`, never `MISSION_NOT_FOUND` or `MISSION_META_READ_ERROR`. | Medium | Open | build | no |
| FR-011 | Default Missions unchanged | As a maintainer, I want the FR-061 default-Mission placement (settled and unsettled, landed and not) to behave exactly as before, pinned by a regression test with the root on an unrelated branch. | Medium | Open | ratchet | yes |

### Non-Functional Requirements

| ID | Title | Requirement | Category | Priority | Status |
|----|-------|-------------|----------|----------|--------|
| NFR-001 | Bounded cost | Asserted by tests, per path: a Mission the rule does not cover, read from its root copy (default, legacy, landed, other explicit topologies) adds 0 git subprocesses; a covered Mission held by the root or another checkout adds at most 1 (the worktree listing); an unheld covered Mission adds at most 2 more (the remote-tracking probe for the remedy, and the creation-event ref read only when no coordination worktree exists) plus 2 for the committed-copy confirmation; a lookup miss adds at most 1 (`for-each-ref` of `kitty/mission-*`) before any per-candidate cost; a lookup hit of an uncovered Mission adds 0 even when covered Missions exist; root-less discovery runs only on a lookup miss, for coordination-worktree directories or `kitty/mission-*` branches with no root copy and no coordination `meta.json`; the listing itself runs no git command. | Performance | Medium | Open |
| NFR-002 | Fail closed | 0 code paths fall back to the root checkout's composed directory for a covered Mission whose planning branch the root does not hold; a corrupt creation event, an unreadable confirming `meta.json` and a git failure of the worktree listing each refuse (one test each). A corrupt root `meta.json` keeps today's fail-closed reader verdict. | Reliability | High | Open |
| NFR-003 | Refusals write nothing | For each of the four create refusals, the repository state (branches, HEAD, index, working tree, worktree list) is byte-identical before and after (asserted by tests). | Reliability | High | Open |
| NFR-004 | Quality gates | New and changed code passes `ruff check`, `ruff format --check` and `mypy` with 0 new findings, and every new branch is covered by tests (diff-cover ≥ 90%). | Maintainability | High | Open |

### Constraints

| ID | Title | Constraint | Category | Priority | Status |
|----|-------|------------|----------|----------|--------|
| C-001 | Partition unchanged | The PRIMARY/COORD artifact partition (`mission_runtime/artifacts.py`) is not changed. | Technical | High | Open |
| C-002 | One predicate, one seam | Which Missions the planning-branch rule covers is decided by one predicate pair in `mission_runtime/resolution.py` (beside `default_mission_rule_applies`, whose home `test_default_mission_rule_single_home.py` enforces), read by the existing holder locator; no new read path or read-side-bypass caller is added. | Technical | High | Open |
| C-003 | Red-first from current main | Each fix starts from a failing reproduction through the pre-existing entry point (`agent mission create`, `agent action implement`) on current `main`. | Process | High | Open |
| C-004 | Keep clear of #7978 | No claim-path file is edited. The claim commit already stages from the PRIMARY holder through the shared locator (#7372), so a covered Mission held outside the root now claims from its holder; this behaviour change is reported to the dispatcher before WP02 starts. | Process | High | Open |
| C-005 | Reuse existing codes | `WRITE_CHECKOUT_DIRTY`, `WRITE_CHECKOUT_OCCUPIED` and `PLANNING_CHECKOUT_MISSING` are reused; only `TARGET_BRANCH_MISSING` and `TARGET_CHECKED_OUT_ELSEWHERE` are new. | Technical | Medium | Open |

### Key Entities

- **Planning branch**: the branch that carries a Mission's PRIMARY partition. For a default Mission it is `meta.mission_branch` until the Mission lands; for an explicit-topology Mission it is `meta.target_branch`.
- **Holder**: the non-lane checkout that has the planning branch checked out.
- **Creation event**: the `MissionCreated` event on the coordination branch, which records `target_branch`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: The #7979 reproduction (explicit create from `main` targeting an existing, unchecked-out branch) ends with 0 uncommitted Mission files besides `spec.md`, and the target branch carries the scaffold commit. — [build] · no-op passable: no
- **SC-002**: The #7980 reproduction (`implement WP01` with the root on `main`) either reads the holder or prints `PLANNING_CHECKOUT_MISSING` naming the planning branch, in 100% of runs; "no tasks directory" or "No mission found" appears in 0 runs. — [build] · no-op passable: no
- **SC-003**: All 4 create refusal causes exit 1 with their named code and leave the repository unchanged. — [build] · no-op passable: no
- **SC-004**: The existing FR-061 default-Mission placement tests stay green with 0 expectation changes. — [ratchet] · no-op passable: yes

## Assumptions

- The planning branch of an explicit `lanes_with_coord` Mission (`topology_source: explicit`) is `meta.target_branch` until it lands; a landed or legacy Mission is read where the root holds it (research R-3).
- A remote-only target is "missing" for the create (the remedy creates the local branch first), matching the existing `PLANNING_CHECKOUT_MISSING` remote wording.
