---
title: 'ADR: a default Mission topology is settled once, by size, at the first finalize'
description: 'Create without --topology mints one topic branch; the first finalize-tasks settles single_branch or lanes_with_coord by size, once, and only then materializes it.'
status: Accepted
doc_status: active
kind: ADR
date: '2026-11-06'
updated: '2026-12-04T00:00:00Z'
---

# A default Mission topology is settled once, by size, at the first finalize

**Status:** Accepted (2026-11-24; proposed 2026-11-06). Acceptance record: [operator acceptance on PR #7840](https://github.com/spec-kitty/spec-kitty/pull/7840#issuecomment-7139051264). Amendment 2026-11-25 accepted 2026-11-28 (#7860; [operator ruling on PR #7894](https://github.com/spec-kitty/spec-kitty/pull/7894#issuecomment-7244324247)). Amendment 2026-12-03 accepted 2026-12-04 (#7979, #7980; operator Decision Moments `01M8XDG1A0BSKD4VCHPK0P9GF1`, `01M8XDG371Q2NZ3DE6JCGBXKCC`, `01M9072XQSQNHTR11PVRRYKBBE` in Mission `explicit-topology-planning-branch-01M8XDDP`).

**Date:** 2026-11-06

**Deciders:** Stijn Dejongh (operator). The rulings are recorded as resolved Decision Moments in Mission `lane-worktree-model-hardening-01M6QY1M` (`spec-kitty agent decision list --mission lane-worktree-model-hardening-01M6QY1M`).

**Technical Story:**

- [#7282](https://github.com/spec-kitty/spec-kitty/issues/7282) (S7): small Missions stay small; the topology is chosen once, at finalize. Epic [#7276](https://github.com/spec-kitty/spec-kitty/issues/7276).
- **Supersedes** [#5100](https://github.com/spec-kitty/spec-kitty/issues/5100) item 2, the "explicit-only topology" decision ([issue comment 5870360497](https://github.com/spec-kitty/spec-kitty/issues/5100#issuecomment-5870360497)). No ADR file held that decision; this record replaces it.
- **Amends** [ADR 2026-06-22-1](../3.x/2026-06-22-1-mission-topology-ssot.md) Decision 2 ("stored at create, read thereafter"), by an appended amendment on that file.
- **Depends on** the S8 bound ([#7283](https://github.com/spec-kitty/spec-kitty/issues/7283)), recorded as the 2026-11-06 amendment of [ADR 2026-10-04-5](2026-10-04-5-approval-stamp-bounds-the-approved-claim.md). Constraint C-010: S8 ships before or with this decision.
- **Read side:** [ADR 2026-11-06-2](2026-11-06-2-one-status-read-contract.md) (one status read contract, S1) carries the reads that this record's placement rule changes.

**Reader:** a maintainer who needs to know why `agent mission create` without `--topology` mints only a branch, when and how `finalize-tasks` turns that into `single_branch` or `lanes_with_coord`, and where a default Mission's planning artifacts live meanwhile.

**Terms.** "PRIMARY partition" is the artifact partition (spec, plan, tasks, WP files, `lanes.json`, `meta.json`; `_PRIMARY_ARTIFACT_KINDS` in `src/mission_runtime/artifacts.py`), never the primary branch; "repository root checkout" is the main working tree; "target branch" is the branch the Mission lands on at `consolidate`. "Lane consolidation" is the landing of lane branches into the Mission or coordination branch; the landing on the target is named as such. See [`docs/context/orchestration.md`](../../context/orchestration.md#primary-partition).

---

## Context and Problem Statement

Today `create` chooses the topology before any work package exists. On a protected target it mints a coordination branch and its worktree, so a Mission that later turns out to be two work packages carries a coordination topology it never needed. The Mission tracer files record operators hand-removing those scaffolds after `specify` chose a coordination topology on a protected branch.

The transitions are not symmetric. Shrinking a `lanes` or coordination topology into `single_branch` needs a worktree removal and a branch hand-over; growing from one topic branch needs neither a projection nor a deletion. The operator's rationale (ruling 1 and the S7 escalation answer, DM `01M6QY2SJ9ND1SKMH2230FS7JA` and `01M6QY46RJGFZN6WBVQQXCZSY6`): build nothing that may have to be torn down, and decide the shape when the work packages are known.

#5100 item 2 made the topology explicit-only; ADR 2026-06-22-1 Decision 2 stores it at create and reads it thereafter. Both have to change for a size-based default to be decided at finalize, and the change has to stay a stored, read-once value, not a re-inference.

## Decision Drivers

- Build nothing that might be torn down: a Mission is created with the least structure that can carry its planning work.
- One stored topology value (ADR 2026-06-22-1): settlement writes it once; nothing re-infers it from disk.
- No WP is ever re-homed: the topology is fixed before any WP is claimed.
- A failed settlement costs nothing (NFR-003): `meta.json`, branch tips and the repository root checkout come back byte for byte.
- No planning artifact reaches the target before `consolidate`.
- No user-reachable size default without the S8 bound (C-010), because the default sends most small Missions to `single_branch`.

## Considered Options

1. **Deferred materialization: one topic branch at create, settled by size at the first finalize, one settlement path on every target** (chosen).
2. Keep `lanes` or `coord` as the provisional default and re-stamp it to `single_branch` at finalize.
3. Store a new `topology: provisional` enum value.
4. Write pre-settlement artifacts by commit, with no checkout.
5. Keep the write checkout on the topic branch for a `lanes` Mission's whole life.
6. On an unprotected target, land the topic branch's planning commits on the target at settlement (fast-forward, else a git merge commit) and settle to plain `lanes`.

## Decision Outcome

**Chosen option:** Option 1, because it builds only what the settled size needs, keeps one stored topology value, and has one settlement path that never lands anything on the target.

### Decision 1: create without `--topology` mints one topic branch and nothing else

- `create` without `--topology` mints exactly one Mission topic branch, `kitty/mission-<slug>-<mid8>` (assumption A-1), whatever the target's protection. It creates no lane, no lane or coordination worktree, and no coordination branch (FR-051).
- The topic branch name is the existing Mission and coordination branch grammar (`mission_branch_name` / `coordination_branch_name`). Settlement assigns it a role; it never renames or re-mints it.
- `--topology <X>` records `topology_source: explicit`, and `--owned-checkout` records `topology_source: owned_checkout`. Both are settled at create and materialize exactly as today (FR-052). An explicit topology always wins, at create and at finalize.

### Decision 2: the size rule

At the first `finalize-tasks`, a provisional Mission settles to:

- **`single_branch`** when it has at most 2 non-canceled WPs, or at most 1 code lane. Planning-artifact WPs count toward the WP count; canceled WPs do not. `lane-planning` is not a code lane; 0 code lanes settles to `single_branch` (A-6).
- **`lanes_with_coord`** otherwise, on **every** target, protected or not, with the topic branch as the coordination branch under the same name (A-3; DM `01M6QZ02HDACM7A0VNYSAQ8MQB` for protected targets, extended to every target by DM `01M6R0B954ZPQN5NV4R1ZRE7NY`).

A tie (exactly 2 WPs in 2 code lanes) settles to `single_branch`: the WP-count arm wins. Plain `lanes` (no coordination) and `coord` (coordination, no lanes) are never default outcomes; both stay available through `--topology`. The recorded rule names are `wp_count_le_2`, `code_lanes_le_1` and `lanes_with_coord`.

Why `lanes_with_coord` on every target: create no longer mints a coordination branch, and a `lanes` Mission whose status lives on a protected target is refused at `consolidate` (`PROTECTED_BRANCH_REFUSED`). `coordination_branch` is a `meta.json` key (read through `COORDINATION_BRANCH_KEY` by about 32 readers) whose default name already uses the Mission branch grammar, and the reconstruct-from-slug paths (`coordination/coord_seed.py`, `coordination/workspace.py`) yield the same name, so the topic branch can carry the coordination designation unchanged (corroborated 2026-11-06). One settlement path removes the protection-dependent arm and its landing step.

### Decision 3: deferred materialization

- Settlement writes the lane manifest (`lanes.json`). Lane branches and lane checkouts appear only through the existing implement-time allocation (A-7); nothing is pre-allocated at finalize.
- Lanes are cut from the topic branch. Lane consolidation lands into it. It lands on the target branch at `consolidate`, as for an explicit `lanes_with_coord` Mission.
- Nothing lands on the target at settlement. There is no fast-forward or git merge step.

**Settlement to `single_branch`** has no git step: it writes `topology_settled: true` and `topology_decision`; the topic branch stays the Mission branch and stays checked out in the write checkout.

**Settlement to `lanes_with_coord`** is the one git-moving path:

1. Commit the Mission directory on the topic branch in the write checkout.
2. Move the repository root checkout off the topic branch, back to `create_return_branch`. Git forbids one branch checked out in two worktrees, so this precedes step 4.
3. Re-stamp `meta.json`: `coordination_branch` = the topic ref name, `mission_branch` kept (it now names the same ref), `topology: lanes_with_coord`, `topology_settled: true`, `topology_decision` written.
4. Materialize and seed the coordination worktree on the topic branch through `CoordinationWorkspace.resolve()`.
5. Write `lanes.json`.

### Decision 4: the provisional representation and `topology_source`

A provisional Mission is stored as (DM `01M6R0BDYC29D6XMDY72R22CP9`):

| `meta.json` key | Provisional value | Notes |
|---|---|---|
| `topology` | `single_branch` | Reuses the minted `single_branch` write path (`single_branch_write_ref`), so specify, plan and tasks land on the topic branch with no new placement code. |
| `mission_branch` | the topic branch | Kept at promotion to `lanes_with_coord`. |
| `topology_source` | `default` | New, additive. `explicit` / `owned_checkout` for explicit creates. **Absent means legacy, and legacy means settled** (FR-057). |
| `topology_settled` | `false` | New. Written only when `topology_source == default`; settlement sets `true`. Absent with `topology_source == default` is invalid and refuses. |
| `create_return_branch` | the branch the write checkout was on before create switched it | New. Read only by settlement to `lanes_with_coord`; kept afterwards for audit, never read once settled. |
| `topology_decision` | absent | Written once at settlement: `{rule, wp_count, code_lane_count, from, to, target_protected, decided_at}`. `target_protected` is informational. Write-once. |

`create --json` reports `topology: single_branch` with `topology_provisional: true` until finalize; `finalize-tasks --json` reports the decision and `--validate-only` previews it without writing (FR-058). These fields reach `orchestrator-api` in one additive contract bump, 1.24.0 to 1.25.0 (main took 1.24.0 for #7210 meanwhile), together with the S5 cleanup report (DM `01M6R0BJQ6Q1MV6492EH6HB66H`); no release ships 1.25.0 without all of them.

### Decision 5: the PRIMARY partition of a default Mission lives on the topic branch until `consolidate`

For `topology_source: default`, the PRIMARY partition resolves to the Mission topic branch (`meta.mission_branch`, which after a multi-lane settlement is also the coordination branch), before and after settlement, until `consolidate` lands it on `target_branch` (FR-061, DM `01M6R0QJVPVZG2QT8MWQD4NXJR`, which supersedes the mirror-an-explicit-create rule of DM `01M6R0B3YX291STRVVQ0HQCJD5`). `target_branch` stays the landing branch. Explicit `--topology` Missions keep today's placement: the PRIMARY partition on `target_branch`.

- **One "landed" signal, owned by the placement seam.** Before the landing, the seam resolves a default Mission's PRIMARY partition to `meta.mission_branch`; once `consolidate` records that the topic branch has landed on the target, it resolves to `target_branch`. `consolidate` does not decide placement itself: after the landing it re-reads the seam (analysis H1).
- **Readers go through the seam or the read door.** Settlement moves the repository root checkout back to `create_return_branch`, so the root checkout does not show the planning files of a settled `lanes_with_coord` default Mission. `agent context resolve` and `check-prerequisites --paths-only` return the PRIMARY-partition location from the resolver, never a fixed root path. The status read side is ADR 2026-11-06-2.
- **Landing.** The mission-to-target phase (`_phase_mission_to_target` through `integrate_mission_into_target`) already carries the topic branch's tip. FR-062 covers the PRIMARY commits after the consolidation checkpoint that that landing does not carry; the default-Mission landing decision is its own predicate, and `lands_mission_branch` keeps its `single_branch` meaning.

### Decision 6: decided once, before any WP starts

The topology is settled only at the first `finalize-tasks`, before finalize's first status write and before any WP is claimed (FR-054, C-011). Re-finalize, the legacy `tasks-finalize` repair path and doctor rebuilds never re-decide. Growth after settlement keeps the settled topology. A finalize that finds any WP with a lifecycle event past `planned`, or any recorded lane branch or worktree, does not settle; the topology stays.

### Decision 7: settlement is compensated

Settlement is a planned list of reversible steps executed in order, with an undo stack. Any failure restores `meta.json` byte for byte, every branch tip, the absence of a coordination worktree, and the repository root checkout on the topic branch (FR-056, NFR-003; fault-injected at every git step). Preconditions, each a refusal with nothing changed:

- the write checkout is not occupied by another in-progress WP (`WRITE_CHECKOUT_OCCUPIED`) and is clean (`WRITE_CHECKOUT_DIRTY`, #5676);
- `create_return_branch` exists and is not checked out in another worktree, the coordination worktree can be materialized, and no git step failed (`TOPOLOGY_SETTLEMENT_REFUSED`, new; its remedy names the branch).

### Decision 8: `--pr-bound` and `--commit-to-target`

- The `--pr-bound` coordination-unreachable fallback to plain `lanes` is dropped for default Missions (A-5, DM `01M6R0QQM5FCPY736008AD4W6V`). Multi-lane settlement always yields `lanes_with_coord`. The #2533 stranded-branch hazard the fallback guarded does not apply once the topic branch is the coordination branch.
- `--commit-to-target` still requires an explicit `--topology single_branch` (FR-060). A provisional Mission never writes straight to its target.

### Decision 9: S8 before or with S7 (C-010)

No user-reachable settlement ships in a release without the per-WP approval windows of the ADR 2026-10-04-5 amendment of 2026-11-06. A default `single_branch` Mission always consolidates its minted topic branch (A-4), so every size-default `single_branch` Mission falls inside that bound; only an explicit `--commit-to-target` Mission stays in the unbounded residual.

### Consequences

#### Positive

- A small Mission is created and finalized with one branch and no worktree; nothing is built only to be torn down.
- One settlement path for every target: no protection-dependent arm, no landing step at settlement, no conflict handling.
- The topology stays one stored value; settlement writes it once and records why (`topology_decision`).
- Pre-settlement placement needs no new code: the provisional Mission uses the existing minted `single_branch` write path.

#### Negative

- Every size-default multi-lane Mission carries a coordination worktree, also on unprotected targets where it would have been `lanes` before. This is the accepted cost of one settlement path.
- The `single_branch` population grows, which is why C-010 ties this decision to the S8 bound.
- Every no-topology `create` moves the repository root checkout onto the topic branch until settlement. A second `create` run from there could record the first Mission's topic branch as its target. Mitigation: target resolution never picks a branch recorded as another Mission's `mission_branch` or `coordination_branch`, and resolves the primary branch (the repository's default branch) instead. A refusal instead would be a new code, to be raised in review.
- After a `lanes_with_coord` settlement the repository root checkout no longer shows the planning files; any reader that reads a root-checkout path for a default Mission is wrong and must use the seam.
- `create_return_branch` may be deleted or checked out elsewhere by settlement time; settlement then refuses until the operator restores it.

#### Neutral

- Legacy Missions (no `topology_source`) are settled and never re-decided, so upgrading changes no in-flight Mission's shape.
- Plain `lanes` and `coord` remain available, explicitly.

### Confirmation

- `tests/specify_cli/cli/commands/agent/test_mission_create_provisional_topology.py` (WP13): create without `--topology` mints one branch and records the provisional keys; the explicit `--topology coord` control still creates its coordination branch.
- `tests/specify_cli/cli/commands/agent/test_finalize_topology_settlement.py` (WP14): the size rule, the tie, canceled and planning-artifact WP counting, decide-once on re-finalize, legacy Missions untouched, `--validate-only` and `--json`.
- `tests/lanes/test_topology_settlement_compensation.py` (WP14): fault injection at every git step leaves `meta.json` byte-identical, branch tips unchanged and the root checkout on the topic branch.
- `tests/integration/test_default_mission_primary_placement.py` (WP14): the PRIMARY partition of a default Mission resolves to the topic branch before and after settlement and to the target after `consolidate`; the explicit control keeps `target_branch`.
- `tests/integration/test_default_mission_consolidate_lands_primary.py` (WP20): `consolidate` leaves no PRIMARY change of the topic branch off the target.
- The S8 confirmation tests are named in the ADR 2026-10-04-5 amendment of 2026-11-06.

## Pros and Cons of the Options

### Option 1: deferred materialization, one settlement path

**Pros:** builds only what the size needs; growth only, never a shrink; one path on every target; reuses the minted `single_branch` write path before settlement.

**Cons:** a coordination worktree on every multi-lane default Mission; the root checkout move needs a recorded return branch and compensation.

### Option 2: provisional `lanes`/`coord`, re-stamped to `single_branch`

**Pros:** no change at create.

**Cons:** the most expensive transition (a worktree removal and a branch hand-over) becomes the common one. Rejected by the escalation ruling (DM `01M6QY46RJGFZN6WBVQQXCZSY6`).

### Option 3: a `topology: provisional` enum value

**Pros:** the provisional state is explicit in the type.

**Cons:** about 55 stored-topology readers would need a new arm; the `single_branch` representation needs none. Rejected.

### Option 4: pre-settlement writes by commit, no checkout

**Pros:** the repository root checkout never moves.

**Cons:** agents author spec, plan and tasks in a working tree. Rejected.

### Option 5: the write checkout holds the topic branch for a `lanes` Mission's life

**Pros:** no coordination worktree.

**Cons:** it occupies the repository root checkout for the whole Mission (#5550, #5676). Rejected (A-3).

### Option 6: land planning commits on an unprotected target at settlement and settle to `lanes`

**Pros:** today's `lanes` shape on unprotected targets.

**Cons:** planning artifacts reach the target before `consolidate`; a conflict path and a protection-dependent arm. This was the plan's original recommendation for OQ-2; rejected by the operator (DM `01M6R0B954ZPQN5NV4R1ZRE7NY`).

## More Information

- Mission artifacts: `kitty-specs/lane-worktree-model-hardening-01M6QY1M/spec.md` (User Story 3, FR-050 to FR-062, A-1 to A-7), `research.md` R-6, `data-model.md` §1, `contracts/finalize-tasks-json.md`, `contracts/mission-create-json.md`, `contracts/error-codes.yaml`.
- Decision Moments: `01M6QY2SJ9ND1SKMH2230FS7JA` (ruling 1), `01M6QY46RJGFZN6WBVQQXCZSY6` (deferred materialization), `01M6QZ02HDACM7A0VNYSAQ8MQB` and `01M6R0B954ZPQN5NV4R1ZRE7NY` (the "lanes otherwise" mapping), `01M6R0BDYC29D6XMDY72R22CP9` (provisional representation), `01M6R0BJQ6Q1MV6492EH6HB66H` (contract bump), `01M6R0QJVPVZG2QT8MWQD4NXJR` (PRIMARY placement), `01M6R0QQM5FCPY736008AD4W6V` (`--pr-bound`).
- Related: [ADR 2026-06-22-1](../3.x/2026-06-22-1-mission-topology-ssot.md) (stored topology, amended), [ADR 2026-10-04-5](2026-10-04-5-approval-stamp-bounds-the-approved-claim.md) (approval bound, amended for S8), [ADR 2026-11-06-2](2026-11-06-2-one-status-read-contract.md) (status read contract), [`docs/context/topology.md`](../../context/topology.md).

## Amendment 2026-11-13 (Accepted): an explicit `lanes` create on a protected target is refused

*Accepted with the ADR (operator acceptance 2026-11-24, [PR #7840](https://github.com/spec-kitty/spec-kitty/pull/7840#issuecomment-7139051264)), which this amendment predates.*

Operator ruling Q2 (2026-11-13), [#7632](https://github.com/spec-kitty/spec-kitty/issues/7632).

- **The gap.** `lanes` is explicit-only (Decision 1) and mints neither a Mission branch nor a coordination branch. On a protected target, `agent mission create --topology lanes` was admitted, its scaffold commit was skipped, and every later status write was refused with `PROTECTED_BRANCH_REFUSED`.
- **Decision.** Create refuses that shape before any write, with `LANES_PROTECTED_TARGET_REFUSED` (`LanesProtectedTargetError`, exit 1, the code in the `--json` payload). The message names two remedies: an unprotected target branch (`--target-branch`), or `--topology lanes_with_coord`. Create does not mint a branch for a `lanes` Mission; that would be Option 5, which stays rejected.
- **Predicate.** The refusal asks the predicate the later status write asks, `ProtectionPolicy.is_protected` with the operator hatch, over the repository root's configuration and, for an owned create, the owned checkout's as well. It does not ask the #5100 mint rule (`is_protected_target`, primary branch plus configured branches). A primary branch the project un-protects (`protection.protected_branches: []`) still admits `lanes`, because its status writes succeed there.
- **Scope.** Only create changes. A stored `lanes` Mission, the migrations that stamp or restamp `lanes`, and finalize (which never settles to `lanes`) are unchanged. The scaffold commit's `ProtectedBranchRefused` bootstrap skip is no longer reached by a `lanes` create; it stays for the other skip causes.

Nothing else in this record changes.

## Amendment 2026-11-22 (Accepted): a docs work package gets its own lane in a lane topology

*Accepted with the ADR (operator acceptance 2026-11-24, [PR #7840](https://github.com/spec-kitty/spec-kitty/pull/7840#issuecomment-7139051264)), which this amendment predates.*

Operator rulings of 2026-11-22 (Decision Moments `specify.planning.lane_rule`, `specify.planning.mixed_wp`, `specify.planning.settlement_count`), [#7809](https://github.com/spec-kitty/spec-kitty/issues/7809). Related: [#7759](https://github.com/spec-kitty/spec-kitty/issues/7759).

- **The gap.** In a lane topology a `planning_artifact` work package is placed on `lane-planning`, whose branch is the target branch. A docs work package that owns `docs/` paths did real work on the Mission topic branch, yet every gate looked for it on the target. #7759 shows the opposite failure, planning work committed on the target, so moving the gates alone would break that case again.
- **Decision ("Normalise kind").** In a lane topology (settled this run to `lanes_with_coord`, or an explicit or settled `lanes`, `lanes_with_coord` or `coord`), `finalize-tasks` records each `planning_artifact` work package that owns any path outside `kitty-specs/` (globs included) as `execution_mode: code_change`. It then gets its own code lane. The run prints one `Notice:` line per rewritten work package on stderr, and the JSON payload carries `kind_normalised` (an empty list when nothing was rewritten). `--validate-only` reports the same and writes nothing; a `--refresh-planning-commit` run never rewrites. A work package that owns only `kitty-specs/` paths keeps `planning_artifact` and stays on `lane-planning`. The pure rule lives in `src/specify_cli/ownership/kind_normalisation.py`.
- **Decision ("Refuse, split it").** A work package that owns both `kitty-specs/` paths and other paths is refused with the existing code `INVALID_WP_OWNED_FILES_KITTY_SPECS`, now with a remedy: split it into a `kitty-specs/`-only `planning_artifact` work package and a work package for the other paths. Before this amendment a `planning_artifact` work package confined to `kitty-specs/` and `docs/` was exempt from that ban; in a lane topology that exemption no longer covers a mix.
- **Decision ("Count it"), amending Decision 2.** The size rule counts such a work package as a code lane: `code_lane_count` is computed from the rewritten kinds. A Mission with one code work package and one docs work package that owns `docs/` paths, plus any third work package, now has two code lanes and settles `lanes_with_coord` where it used to settle `single_branch` by `code_lanes_le_1`. A Mission of at most two work packages still settles `single_branch` by `wp_count_le_2`.
- **Frozen membership (ADR 2026-10-04-2).** A started work package is never rewritten: a re-finalize keeps the recorded kind of any work package whose status history shows work began, so its lane membership stays frozen.
- **`single_branch` is untouched.** A Mission that settles, or is stored, as `single_branch` keeps every authored kind and writes nothing new.
- **The ownership warning.** `ownership.validation.validate_execution_mode_consistency` warns about a `code_change` work package that owns nothing under `src/` or `tests/`. It no longer warns when every owned path is under `docs/` (after the same path normalisation the `kitty-specs/` test uses: `./` and `\` are handled). This exemption applies on every topology, `single_branch` included, because the validator does not know the topology.
- **Follow-up (C-004).** The `execution_mode` authoring guidance in the `spec-kitty-open-packs` templates should say that a docs work package is a lane of its own in a lane topology.

Nothing else in this record changes.

## Amendment 2026-11-25 (Accepted): a default Mission's planning lane writes to its Mission branch until it lands (#7860)

*Accepted 2026-11-28: [operator ruling on PR #7894](https://github.com/spec-kitty/spec-kitty/pull/7894#issuecomment-7244324247).*

Operator rulings of 2026-11-25 on [#7860](https://github.com/spec-kitty/spec-kitty/issues/7860) (A', recorded on the issue), Mission `planning-lane-write-branch-01M8A725`. Related: [#7759](https://github.com/spec-kitty/spec-kitty/issues/7759).

- **The gap.** Decision 5 (FR-061) keeps a default Mission's PRIMARY partition on its Mission branch until it lands; after a `lanes_with_coord` settlement that branch is the coordination branch, checked out in the coordination worktree. Amendment 2026-11-22 kept `lane-planning` on the target branch, so `implement` sent a planning work package to the repository root checkout on the target, the implementation-evidence window ended at the target, and the review range (ADR 2026-11-08-2, Q10/Q12) read the Mission branch. Planning work committed on the Mission branch was refused with `IMPLEMENTATION_MISSING` (#7860); planning work committed on the target was reviewed from a range that did not contain it (#7759).
- **Decision.** Before a default Mission lands, its planning lane writes to its Mission branch, in the checkout that holds it (the coordination worktree once settled; the repository root checkout while it still holds the branch). One rule decides it: `mission_runtime.planning_write_ref` (the write branch, on `default_mission_primary_ref` and the one landed signal) and `coordination.planning_commit.planning_lane_target` (that branch and the checkout holding it, on `primary_partition_checkout`); the default-Mission predicate `default_mission_rule_applies` is shared with `default_mission_primary_ref`. `implement`, the claim base and the implementation-evidence window (ADR 2026-10-04-5, Amendment 2026-11-25) read it. After the landing, and for every explicit topology, the planning lane writes to the target, as before.
- **Fail closed.** An unreadable PRIMARY `meta.json` or a git failure raises `PlanningWriteRefUnavailable`; neither reads as "not a default Mission". The one landing reader stays non-raising: a landing record it cannot read answers "not landed", so the Mission branch is kept and a reader of a deleted Mission branch fails closed downstream. When no PRIMARY `meta.json` is found locally, the local and remote-tracking `kitty/mission-*` refs are probed by full refname: a ref whose own `meta.json` records it as the `mission_branch` of a default Mission that has not landed (no name is guessed from the slug; a lane branch carrying a copy names another branch, and an explicit-topology Mission never qualifies) means its checkout is gone, or the branch was never created locally (a fresh clone). The reader then refuses with `PlanningCheckoutMissing` (`PLANNING_CHECKOUT_MISSING`). Its remedy names `spec-kitty doctor coordination --mission <slug> --fix` for a Mission whose stored topology routes through coordination (`routes_through_coordination`, the one check on both paths), or `git switch <branch>` in the repository root checkout for a default Mission settled `single_branch`; a remote-only branch (any remote name, one containing `/` included) is first created with `git branch <branch> <remote>/<branch>`. The same refusal applies when `meta.json` is found but no checkout holds the Mission branch. Only a Mission with no such `meta.json` on any ref (legacy, or an explicit topology) keeps the target, as today.
- **#7759.** Planning work committed on the target before the landing, under the old guidance, is no longer the work package's evidence. The refusal names those commits and the remedies (operator ruling "guidance only"). There is no migration.
- **Recorded drift risk.** The review range (`review/wp_range.py`) reads the same rule through `default_mission_primary_ref` with "not landed" assumed. Folding it onto `planning_write_ref` waits for #5604 (operator ruling).
- **A removed coordination worktree** fails closed at Mission lookup (`MISSION_NOT_FOUND`, `WP_NOT_FOUND` or "no tasks directory") before the planning reader runs, so `PLANNING_CHECKOUT_MISSING` and its `spec-kitty doctor coordination --mission <slug> --fix` remedy are not printed in that case. Nothing falls back to the repository root checkout. The fix belongs in the shared Mission-lookup seam `_resolve_mission_dir_or_fail`.

Nothing else in this record changes.

## Amendment 2026-12-03 (Accepted): an explicit-topology Mission is created on its planning branch, and an explicit `lanes_with_coord` Mission is read from it (#7979, #7980)

*Proposed 2026-12-03; accepted 2026-12-04 by the operator (Decision Moments `01M8XDG1A0BSKD4VCHPK0P9GF1`, acceptance, and `01M8XDG371Q2NZ3DE6JCGBXKCC`, create-side scope, in Mission `explicit-topology-planning-branch-01M8XDDP`). Revised after the Mission's analysis gate and re-accepted 2026-12-04 with the planning lane added (Decision Moment `01M9072XQSQNHTR11PVRRYKBBE`).*

Operator rulings of 2026-12-03, recorded on [#7979](https://github.com/spec-kitty/spec-kitty/issues/7979) and [#7980](https://github.com/spec-kitty/spec-kitty/issues/7980). Mission `explicit-topology-planning-branch-01M8XDDP`. Parents: [#7545](https://github.com/spec-kitty/spec-kitty/issues/7545) (the CLI commits its own writes) and [#1619](https://github.com/spec-kitty/spec-kitty/issues/1619) (one Mission execution context).

- **The gap.** Decision 5 keeps an explicit-topology Mission's PRIMARY partition on `target_branch`, its *planning branch*. Two places assumed the repository root checkout holds that branch:
  - **Create (#7979).** `agent mission create --topology lanes_with_coord --target-branch <T>`, run from a checkout on another branch, wrote the scaffold in that checkout. It then committed the creation event to the coordination branch, but the scaffold commit to `<T>` hit the HEAD mismatch. The mismatch was classed as a bootstrap skip, so create reported `result: success` with `meta.json` and `tasks/` untracked on the wrong branch, and blamed a "protected or unavailable target".
  - **Read (#7980).** FR-061's branch-holder lookup (`default_mission_topic_dir`, `default_mission_rule_applies`) applies only to `topology_source: default`. An explicit Mission's PRIMARY reads were composed under the root checkout, whatever branch it held. `implement` then said "has no tasks directory" or "No mission found" while `<T>` carried the tasks.
- **Decision ("create implies `--start-branch`").** On an explicit-topology create (`--topology lanes_with_coord`, `coord`, `lanes` or `single_branch`; operator scope ruling 2026-12-04, widening the #7979 ruling from `lanes_with_coord` alone) that is not an owned-checkout create and does not mint its own Mission branch (a protected-target `single_branch` create keeps its mint), the write checkout is switched to the target when the target differs from its checked-out branch. This is the behaviour `--start-branch <T>` already has: the switch happens before any Mission write, and a failed create switches back. The scaffold is then committed on `<T>`. The JSON payload records the switch (`checkout_switched: {"from": <branch>, "to": <T>}`), and the human output prints one line naming both branches. Before any write, create refuses with a named code, exit 1, when:
  - the target branch is missing: `TARGET_BRANCH_MISSING`. When a remote-tracking `<remote>/<T>` exists, the remedy names `git branch <T> <remote>/<T>`.
  - the write checkout has uncommitted changes: `WRITE_CHECKOUT_DIRTY`, the existing code and the same dirtiness test the write-checkout switch uses.
  - another worktree has the target checked out: `TARGET_CHECKED_OUT_ELSEWHERE`. The message names that worktree.
  - the write checkout is on a detached HEAD: `WRITE_CHECKOUT_DETACHED`. The switch is never skipped silently, because the scaffold would then be committed on the detached HEAD, the #7979 shape.
  - a `single_branch` work package is `in_progress` in the write checkout: `WRITE_CHECKOUT_OCCUPIED`, the existing code of the same switch core.
  
  A create whose checkout already holds the target is unchanged, with no switch and no `checkout_switched`. The PRIMARY/COORD partition is unchanged too: spec, metadata and the decision ledger go on `<T>`, status events on the coordination branch.
- **Decision ("PRIMARY placement follows the planning branch"), amending Decision 5 / FR-061.** For an explicit `lanes_with_coord` Mission, the PRIMARY partition (work-package files, `lanes.json`, `meta.json`, spec, plan, decisions; reads and writes, as FR-061 places a default Mission's) resolves to the Mission directory in the non-lane checkout that holds its planning branch, `target_branch`. This is the default-Mission rule applied to a different branch:
  - **Rule.** For a default Mission the planning branch is `meta.mission_branch` until it lands. For an explicit `lanes_with_coord` Mission (`topology_source: explicit`) it is `meta.target_branch` until the Mission lands (the one landed signal, `mission_has_landed`). A landed explicit Mission is read where the repository root checkout has it, the same as a landed default Mission, so a Mission already merged to the primary branch keeps reading its merged copy. A legacy Mission with no `topology_source` is not covered. *(Clarification recorded at planning, 2026-12-04: research R-3 found five legacy `lanes_with_coord` Missions in this repository, two of them without a landing record.)*
  - **One owner, one seam.** One predicate in `mission_runtime` (`explicit_planning_rule_applies`) decides which Missions the rule covers and which branch is the planning branch. One module, `specify_cli.missions.planning_branch_holder`, finds the holder from it, through one verdict (`explicit_planning_verdict`) and three public entry points: `explicit_primary_dir` (raising `PLANNING_CHECKOUT_MISSING` when no checkout holds the branch), `held_dir` (the non-raising variant, for readers that keep the composed path) and `root_less_match` (a Mission with no root copy, found by its handle); `explicit_planning_checkout_root` answers which checkout a held directory is relative to. Their call sites are the FR-061 locator `default_mission_topic_dir` (whose name is kept), `read_primary_meta`, `resolve_planning_read_dir` and `_canonicalize_primary_read_handle` in `missions/_read_path_resolver.py`, `resolve_mission` and its listing in `context/mission_resolver.py`, the status read door (`status/read_surface.py::_locate_mission`), and the analysis-report and accept freshness checks (`analysis_report.py`, `acceptance/__init__.py`). No other read path is added.
  - **The status read door fails closed.** `_locate_mission` now reads `explicit_primary_dir`, so the status read door (ADR 2026-11-06-2) refuses `PLANNING_CHECKOUT_MISSING` when no checkout holds the planning branch of a covered Mission, also over a stale or only root copy, instead of reading the root checkout's `meta.json`. It is the one change to the status read contract; every other Mission reads as before.
  - **Finding the branch without the root.** When the repository root checkout carries no `meta.json` for the Mission, the planning branch is read from the `MissionCreated` event on its coordination branch (`target_branch`). This applies whether or not the repository root checkout carries a copy of the Mission directory. Only that event is read, and the Mission's own `meta.json` must confirm it (same `mission_id`, explicit `lanes_with_coord`, same `target_branch`): the holder's copy when a checkout holds the branch, else the copy committed on the branch. A failed confirmation refuses. A stale or foreign Mission directory in the root checkout never stands in for the holder.
  - **A read failure is a refusal, not a miss.** An unreadable `meta.json` or creation event and a failed git call (`rev-parse`, `ls-tree`, `cat-file`, `for-each-ref`, `git remote`), all read through the raising `kernel.git` helpers (`ref_exists`, `ref_names`, `blob_at`), raise `MissionMetaReadError` from all three entry points, never `No mission found`, a missing branch or an unheld verdict. The root-less lookup needs no carve-out for one broken Mission (C5): it filters its candidates by the handle first and reads only the Mission the handle names, so a broken Mission cannot break the lookup of another. The one failure read as "nothing" is git's own "not a git repository" answer to the branch listing, which has no branch and so no covered Mission to find.
- **Fail closed.** When no non-lane checkout holds the planning branch, the lookup and the PRIMARY read refuse with the existing code `PLANNING_CHECKOUT_MISSING`, carried by kinds existing handlers already render: at the Mission lookup a not-found refusal (a `MissionNotFoundError`), and at a PRIMARY read over a stale root copy a PRIMARY-metadata refusal (a `MissionMetaReadError`). The wording names the planning (target) branch and the remedy `git switch <T>` in the repository root checkout, preceded by `git branch <T> <remote>/<T>` when only a remote has it, and by moving the stale `kitty-specs/<mission>/` copy out of the way when the root carries an untracked one that the planning branch also commits. When the planning branch carries no confirming copy, the untracked root copy is the Mission's only copy (an in-flight #7979 create wrote it there): it is not called stale, and the remedy is to move it aside, `git switch <T>`, copy it back and commit it on `<T>`. Handlers that report a Mission error by code report this one as `PLANNING_CHECKOUT_MISSING`. It is never "no tasks directory" or "No mission found". An unreadable `meta.json` or creation event, or a git failure, refuses rather than falling back to the root checkout.
- **Scope.** On the create side, every explicit-topology create in the shape above changes; the existing refusals that run first (for example `LANES_PROTECTED_TARGET_REFUSED`) are unchanged, and a switch to a protected target keeps today's protected-target handling. On the read side, only explicit `lanes_with_coord` Missions change. Default Missions (Decision 5, Amendment 2026-11-25), the reads of explicit `lanes`, `coord` and `single_branch` Missions and owned-checkout creates are unchanged, and so is the status read contract (ADR 2026-11-06-2) apart from the fail-closed refusal named above. The planning lane's write branch (`planning_write_ref`) is already `target_branch` for this Mission; its workspace now follows the same holder (operator ruling 2026-12-04, Decision Moment `01M9072XQSQNHTR11PVRRYKBBE`): `planning_lane_target` answers the checkout holding `target_branch`, the repository root checkout when it holds it, and otherwise refuses with `PLANNING_CHECKOUT_MISSING`, exactly as it does for a default Mission's Mission branch. The claim and planning commits already stage from the PRIMARY holder (#7372), so a covered Mission held outside the root commits from its holder.

Nothing else in this record changes.
