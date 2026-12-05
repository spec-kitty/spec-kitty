# Implementation Plan: Explicit-topology planning branch: create and read

**Mission**: `explicit-topology-planning-branch-01M8XDDP` | **Date**: 2026-12-04 | **Spec**: [spec.md](spec.md)
**Governing decision**: ADR `2026-11-06-3`, Amendment 2026-12-03, accepted 2026-12-04 ([adr-amendment.md](adr-amendment.md)).

## Summary

Two fixes to the explicit-topology layout, both from current `main` (`538f41cf`), where both bugs were reproduced in a scratch repository (see [research.md](research.md)):

1. **Create (#7979).** An explicit-topology create whose target differs from the checked-out branch switches the write checkout to the target before any write. It reuses the one write-checkout switch core and the existing `--start-branch` rollback. Three named refusals come first.
2. **Read (#7980).** For an explicit `lanes_with_coord` Mission that has not landed, PRIMARY reads go to the non-lane checkout holding `target_branch`, through the existing FR-061 holder locator, which is extended. When no checkout holds that branch, the read refuses with `PLANNING_CHECKOUT_MISSING`, and so does the Mission lookup seam.

## Technical Context

**Language/Version**: Python 3.11+ (typer, rich)
**Primary Dependencies**: git CLI through `kernel.git`; no new dependency
**Storage**: git refs, `kitty-specs/<mission>/meta.json`, the coordination branch's `status.events.jsonl`
**Testing**: pytest against real scratch git repositories (`tests/_factories/coord_mission.py`, `test_mission_create.py` helpers); red-first through `agent mission create` and `agent action implement`
**Target Platform**: Linux, macOS, Windows (paths through `pathlib`; no shell-specific code)
**Project Type**: single project (`src/`, `tests/`)
**Performance Goals**: a PRIMARY read of a Mission the rule does not cover adds 0 git subprocesses; a covered Mission adds at most one worktree listing (the same probe FR-061 pays)
**Constraints**: C-001 to C-005 in the spec; complexity ≤ 15 per function; no new read-side-bypass caller
**Scale/Scope**: 2 new and 11 changed source modules, 3 work packages

## Charter Check

- **Single canonical authority.** One predicate pair in `mission_runtime/resolution.py` names the planning branch for both rules; one locator reads it; the switch reuses `switch_write_checkout`; the refusal reuses the code `PLANNING_CHECKOUT_MISSING` (the existing `PlanningCheckoutMissing` at the planning lane, and two subclasses of the not-found and meta-read errors at lookup and read, sharing one message builder). Pass.
- **ATDD / red-first (Standing Order 4).** Each work package starts with a failing CLI-level reproduction on current `main`. Pass.
- **Architectural gates (Standing Order 5).** `test_default_mission_rule_single_home.py` keeps the predicate in `resolution.py`; `test_no_read_side_bypass.py` sees no new caller; `test_mission_runtime_surface.py` pins any new export. These are run targeted, not as a sweep. Pass.
- **Terminology.** Mission, planning branch, holder, repository root checkout, PRIMARY partition (not the primary branch). Pass.
- **Campsite (Standing Order 2).** Tidy-first by placement: the new create logic goes in a new module (`core/mission_creation_target_switch.py`) and the new read logic in another (`missions/planning_branch_holder.py`). The god-surfaces `_read_path_resolver.py` (2200+ lines) and `mission_create.py` gain only thin call sites, and no function crosses complexity 15. Decomposing those files further is a recorded deferral, outside this Mission's file set (RECONCILE_CHANGE_SCOPE_TENSIONS).
- **Tracer files (Standing Order 3).** Seeded under `tracers/`.

## Project Structure

### Documentation (this mission)

```
kitty-specs/explicit-topology-planning-branch-01M8XDDP/
├── spec.md, plan.md, research.md, adr-amendment.md
├── tracers/ (tooling-friction.md, approach.md, design-decisions.md)
└── tasks.md, tasks/
```

### Source Code (repository root)

```
src/mission_runtime/resolution.py                      # predicate: planning branch of a Mission (default + explicit lanes_with_coord)
src/specify_cli/missions/planning_branch_holder.py     # NEW: verdict, creation-event reader, confirmation, refusal kinds
src/specify_cli/missions/_read_path_resolver.py        # thin delegation in default_mission_topic_dir + resolve_planning_read_dir
src/specify_cli/context/mission_resolver.py            # lookup seam: discover coord-only explicit Missions; refuse unheld ones
src/specify_cli/cli/selector_resolution.py             # render PLANNING_CHECKOUT_MISSING from the lookup seam
src/specify_cli/status/read_surface.py                 # status door: covered Mission's PRIMARY dir -> holder
src/specify_cli/cli/commands/agent/tasks_shared.py     # emit error_code
src/specify_cli/cli/commands/next_cmd.py               # emit error_code
src/specify_cli/coordination/planning_commit.py        # planning_lane_target follows the holder (WP03)
src/specify_cli/workspace/context.py                   # _planning_workspace (WP03)
src/specify_cli/core/mission_creation_target_switch.py # NEW: implied switch decision + preflight refusals
src/specify_cli/core/mission_creation_errors.py        # TargetBranchMissingError, TargetCheckedOutElsewhereError
src/specify_cli/cli/commands/agent/mission_create.py   # implied-switch phase, checkout_switched reporting
docs/adr/4.x/2026-11-06-3-topology-is-settled-once-at-first-finalize.md  # amendment
```

**Structure Decision**: single project; no new package.

## Design

### Create side (#7979)

- **Phase order (B6).** The implied branch is computed first and given to the rollback context, the switch phase, *and* the branch-strategy gate as `start_branch or implied`. An implied switch therefore confirms the strategy exactly as `--start-branch` does. This is tested with `--pr-bound --json`.
- **Owned paths (B5).** Only `.kittify` counts as Spec Kitty's own state. A leftover untracked scaffold makes the checkout dirty, and the refusal names it. This is tested.
- **Decision (pure, `mission_creation_target_switch.implied_switch_branch`).** It returns `<target>` when all of these hold:
  - `--topology` was given;
  - this is not an owned create and no `--start-branch` was passed;
  - `--target-branch` was given and is not the checked-out branch;
  - it is not a protected `single_branch` mint (`_protected_mint_applies`);
  - it is not a `lanes` create on a protected target (`lanes_create_refused`; the core keeps refusing that with `LANES_PROTECTED_TARGET_REFUSED`).
  Otherwise it returns `None`.
- **Preflight, in order, before any write:**
  - no local `refs/heads/<T>` → `TARGET_BRANCH_MISSING`, with a remote hint when `refs/remotes/<r>/<T>` exists;
  - `<T>` checked out in another worktree (`worktrees_with_branch_checked_out`) → `TARGET_CHECKED_OUT_ELSEWHERE`, naming the path;
  - `WRITE_CHECKOUT_OCCUPIED`, then `WRITE_CHECKOUT_DIRTY` (owned paths `(".kittify",)`), through a new public `refuse_unswitchable_write_checkout` that `switch_write_checkout` now calls itself (a behaviour-preserving extraction).
  - **All four checks run before the `--start-branch` rollback wrapper is entered (C6).** A refusal therefore never runs the wrapper's restore (`git read-tree`), and the index stays byte-identical; the test compares raw `.git/index` bytes. Only the switch itself (`switch_write_checkout`) runs inside the wrapper.
- **CLI.** The implied branch is computed before `_rollback_start_branch_on_failure`, which then wraps it exactly as it wraps `--start-branch`, so a later failure switches back and restores the target tip. `_resolve_start_branch_phase` is left for the explicit flag. The new phase emits `{error_code, error}` and exits 1. The success payload gains `checkout_switched: {from, to}`, and human mode prints `Switched checkout to <to> (was <from>)`.

### Read side (#7980) — revised after analysis report 1 (A1–A9, A12, A15, A18)

- **Predicate.** `resolution.planning_branch_of(meta, *, landed)` returns:
  - `meta.mission_branch` when `default_mission_rule_applies` holds;
  - `meta.target_branch` when `explicit_planning_rule_applies(topology_source, topology, target_branch, landed)` holds: `topology_source == "explicit"`, stored topology `lanes_with_coord`, not landed, and `target_branch` a non-empty string;
  - `None` otherwise.
  Both predicates live in `resolution.py` (gate `test_default_mission_rule_single_home.py`). `default_mission_rule_applies` and `planning_write_ref` are unchanged.
- **New module `specify_cli/missions/planning_branch_holder.py` (campsite, A13).** The new logic goes here and the 2200-line `_read_path_resolver.py` gains only a thin delegation. The module holds:
  - `PlanningHolderVerdict`: one of `HELD(path)`, `ROOT`, `NOT_COVERED` or `UNHELD(branch, remote, stale_root_copy, reason)`;
  - `explicit_planning_verdict(repo_root, composed)`;
  - `creation_target_branch(repo_root, dir_name)`, the `MissionCreated` reader: it reads the coordination worktree's `status.events.jsonl`, or the `kitty/mission-<dir>` ref only when no coordination worktree exists;
  - `confirm_mission_meta(...)`: the holder's copy when held, else `blob_at(refs/heads/<T>)` or a remote-tracking ref;
  - the two refusal kinds, sharing one message builder: `PlanningBranchNotCheckedOutError(MissionNotFoundError)` and `PlanningMetaNotCheckedOutError(MissionMetaReadError)`, both with `error_code = PLANNING_CHECKOUT_MISSING`.
- **Locator (B1).** `default_mission_topic_dir` keeps its name and signature. Its meta sources become: the composed copy; the coordination-worktree copy (default Missions); and, new, when neither has `meta.json`, the creation event followed by confirmation. For a covered Mission, from either a root copy or the root-less source, it returns the holder on `HELD`. Its existing raise for a corrupt coordination copy is unchanged. It never raises for `UNHELD`, so the Mission listing, the root resolver (`canonicalize_feature_dir`, whose write redirect onto the holder is wanted) and `read_primary_meta`'s callers keep their contract.
- **Raising PRIMARY read, covered Missions only (B2).** In `resolve_planning_read_dir`'s PRIMARY leg, a covered Mission whose verdict is `UNHELD` raises `PlanningMetaNotCheckedOutError`, a `MissionMetaReadError`. That applies with or without a root copy. It is the fail-closed type the seam's consumers already handle; `_default_mission_facts`, for example, catches it and stays non-raising. Only the PRIMARY canonicalizer (`_canonicalize_primary_read_handle`) translates a `PlanningBranchNotCheckedOutError` into `PlanningMetaNotCheckedOutError`, so the PRIMARY read always refuses with the meta-read kind (C2). The other canonicalizers keep treating it as an ordinary miss, unchanged. A test pins `_default_mission_facts` and `placement_seam(...)` construction as non-raising for such a Mission. No other Mission's read changes.
- **Lookup seam (A2, A6, C1, C4, C5).** On a miss, and only then, the default path enumerates the candidate directories that have no root copy: coordination-worktree directories, plus local `kitty/mission-*` branches with no worktree (one `for-each-ref`). It matches the handle against them by the index's own rules (full name, mid8, ULID, human slug). For a match it returns the holder's row on `HELD` and raises only on `UNHELD`. The listing (`_iter_mission_dirs`) reads only coordination-worktree files, runs no git command, and **skips** a directory whose verdict errors, so one broken Mission never breaks the lookup of another; its refusal surfaces only when a handle or a read targets it.
- **Resolved row mapping (A6, D1).** After `resolve_mission` matches a row, and only when that Mission is covered, its `feature_dir` is mapped to the holder through the locator (one worktree listing). The index build, `_iter_mission_dirs` and `_topic_holder_or` run no git command, so a lookup of an uncovered Mission adds 0 git calls even when covered Missions exist (tested). `selector_resolution` renders `PlanningBranchNotCheckedOutError` with the not-found exit codes (1 with `--json`, 2 in human mode).
- **Remedy wording (A7, B10).** When the root carries a stale *untracked* copy (`git ls-files` reports none of it), the message first says to move `kitty-specs/<dir>/` out of the repository root checkout, then `git switch <T>`.
- **One code at every handler (B3, FR-013).** Both refusal kinds carry `error_code = PLANNING_CHECKOUT_MISSING`. `tasks_shared` (the `agent tasks status` lookup) and `next_cmd` (its meta-read handler) emit `exc.error_code` when present. `planning_write_ref` translates a `MissionMetaReadError` whose `error_code` is `PLANNING_CHECKOUT_MISSING` into `PlanningCheckoutMissing(slug, target, explicit_target=True)` (D2): one typed refusal on the planning-lane path, already caught by every caller (evidence gate, planning-lane walk, move-task advisory, workspace). It matches by code, so `mission_runtime`'s shrink-only outbound ledger gains no import. In `planning_mission_branch_target`, a covered Mission's explicit-target refusal is reached before `resolve_topology` (WP03), and the stored-`single_branch` exclusion stays on every arm (E1): a stored `single_branch` Mission still answers `None` even when `planning_lane_target` would raise a non-explicit `PlanningCheckoutMissing`. Only an `explicit_target=True` refusal, or a success, is acted on before the topology check. A regression test pins a settled `single_branch` default Mission with the root off its Mission branch (workspace, self-heal and waiver unchanged).
- **One message builder (C11).** `mission_runtime.planning_checkout_missing_message(slug, branch, *, explicit_target, remote, stale_copy, coordinated)` is the single wording authority. `PlanningCheckoutMissing` (which gains `explicit_target=`, added in WP02 for WP03 to use) and both specify_cli kinds call it. Each is covered by a JSON test.
- **Status door (B4).** `read_surface._locate_mission` maps a covered Mission's PRIMARY dir to its holder, through the same `planning_branch_holder` call, so the door reads the holder's `meta.json` (topology, coordination branch); on `UNHELD` the door raises `PlanningMetaNotCheckedOutError`, also over a stale root copy (C8). Status itself still comes from the coordination branch. Default-Mission handling in the door is unchanged; `test_read_surface_door.py:545` stays true.
- **Writes and claim (A3).** PRIMARY writes, the claim commit and the planning commit already follow the locator (#7372). A covered Mission held outside the root therefore writes and commits from its holder, the same as a default Mission. This is tested with one `spec-commit` from root ≠ holder. No claim-path file is edited, and the change is reported to the dispatcher (C-004).
- **The planning lane workspace (operator ruling 2026-12-04, FR-012).** `PlanningWriteRef` gains `follows_holder`, True for a covered explicit Mission (WP02, in `resolution.py`). `PlanningLaneTarget` also gains `follows_holder`, and `planning_mission_branch_target` keeps a target when `on_mission_branch or follows_holder` (C7). `planning_lane_target` then takes the default arm's path: the holder through `primary_partition_checkout`, else the root when it holds the branch, else `PlanningCheckoutMissing`, now with explicit-target wording. `_planning_workspace` uses that target under `MISSION_BRANCH_CHECKOUT_KIND`, documented as "the checkout holding the planning lane's write branch". `on_mission_branch` keeps its meaning, so the evidence window is unchanged (WP03). Through `planning_mission_branch_target`, three consumers follow the holder for a covered Mission, all intended because the holder is on the planning branch (D3): (a) `implement_support`'s planning self-heal workspace; (b) the #5296 code-lane waiver (`_planning_claim_waives_code_lanes`); (c) the move-task advisory checkout. Each gets a test. The "default Mission" docstrings in the unowned `implement_support.py` are a recorded campsite deferral.
- **Cost (A5, B12).** NFR-001 is restated per path, with the remote probe counted; T012 asserts each budget by counting git subprocess calls.
- **The landed boundary.** A landed explicit Mission (with `merged_at`) is read where the root holds it, the same as a default Mission. This protects Missions already merged to `main`. Legacy Missions with no `topology_source` are not covered (research R-3).

## Complexity Tracking

No charter violations.

## Implementation Concern Map

### IC-01 — The accepted amendment on record

- **Purpose**: land the accepted amendment text in ADR `2026-11-06-3` and its header, so code and decision ship together.
- **Relevant requirements**: FR-001
- **Affected surfaces**: `docs/adr/4.x/2026-11-06-3-topology-is-settled-once-at-first-finalize.md`
- **Sequencing/depends-on**: none
- **Risks**: the docs freshness date (`updated:`) must be bumped.

### IC-02 — Implied switch at create

- **Purpose**: an explicit create commits its scaffold on the target, or refuses by name before writing anything.
- **Relevant requirements**: FR-002 to FR-007, NFR-003
- **Affected surfaces**: `core/mission_creation_target_switch.py` (new), `core/mission_creation_errors.py`, `cli/commands/agent/mission_create.py`, tests under `tests/specify_cli/cli/commands/agent/` and `tests/core/`
- **Sequencing/depends-on**: IC-01
- **Risks**: the existing `--start-branch` tests and the create goldens (all HEAD == target) must stay unchanged. `create_mission` complexity must stay ≤ 15, so the logic goes in a phase helper.

### IC-03 — PRIMARY reads follow the planning branch

- **Purpose**: an explicit `lanes_with_coord` Mission's PRIMARY reads and its lookup by handle find the holder, or refuse with `PLANNING_CHECKOUT_MISSING`.
- **Relevant requirements**: FR-008 to FR-011, NFR-001, NFR-002
- **Affected surfaces**: `mission_runtime/resolution.py`, `missions/planning_branch_holder.py` (new), `missions/_read_path_resolver.py`, `context/mission_resolver.py`, `cli/selector_resolution.py`, `status/read_surface.py`, `cli/commands/agent/tasks_shared.py`, `cli/commands/next_cmd.py`; `workspace/root_resolver.py` changes behaviour only through the locator. Tests under `tests/mission_runtime/` and `tests/integration/`
- **Sequencing/depends-on**: IC-01; it is independent of IC-02 in code, but its end-to-end test uses the IC-02 create
- **Risks**: the listing must not raise; FR-061 regression tests must keep their expectations; `test_read_surface_door.py:545` asserts `resolve_primary_partition_dir is None` for explicit Missions, and that stays true because only `_locate_mission` changes in `read_surface`; the claim path is not touched (C-004, #7978).

### IC-04 — Planning lane follows the holder (FR-012)

- **Purpose**: `implement` of a planning work package of a covered explicit Mission works in the checkout holding its planning branch.
- **Relevant requirements**: FR-012
- **Affected surfaces**: `coordination/planning_commit.py`, `workspace/context.py`
- **Sequencing/depends-on**: IC-03 (`PlanningWriteRef.follows_holder`, the `explicit_target` wording)
- **Risks**: the #7860 default-Mission path must stay byte-identical; `on_mission_branch` keeps its meaning.

### IC-05 — One code at every handler (FR-013)

- **Purpose**: scripted callers see `PLANNING_CHECKOUT_MISSING`, never a relabelled code.
- **Relevant requirements**: FR-013
- **Affected surfaces**: `cli/commands/agent/tasks_shared.py`, `cli/commands/next_cmd.py`, `mission_runtime/resolution.py` (`planning_write_ref`)
- **Sequencing/depends-on**: IC-03
- **Risks**: an existing generic code must stay for every other error.
