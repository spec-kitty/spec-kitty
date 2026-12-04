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
**Scale/Scope**: 2 new and 6 changed source modules, 2 work packages

## Charter Check

- **Single canonical authority.** One predicate in `mission_runtime/resolution.py` names the planning branch for both rules; one locator reads it; the switch reuses `switch_write_checkout`; the refusal reuses `PlanningCheckoutMissing`. Pass.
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
src/specify_cli/core/mission_creation_target_switch.py # NEW: implied switch decision + preflight refusals
src/specify_cli/core/mission_creation_errors.py        # TargetBranchMissingError, TargetCheckedOutElsewhereError
src/specify_cli/cli/commands/agent/mission_create.py   # implied-switch phase, checkout_switched reporting
docs/adr/4.x/2026-11-06-3-topology-is-settled-once-at-first-finalize.md  # amendment
```

**Structure Decision**: single project; no new package.

## Design

### Create side (#7979)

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
  - the switch itself goes through `switch_write_checkout(..., start_point=None, owned_paths=())`, which refuses `WRITE_CHECKOUT_OCCUPIED` and then `WRITE_CHECKOUT_DIRTY`.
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
- **Locator.** `default_mission_topic_dir` keeps its name (no rename, so no stale docstrings in unowned files; A15) and its signature. For a covered Mission whose root copy has `meta.json` it delegates to `explicit_planning_verdict` and returns the holder on `HELD`. Its existing raise for a corrupt coordination copy is unchanged. It still never raises for `UNHELD`, so the Mission listing, the root resolver and `read_primary_meta`'s callers keep their contract (A1).
- **Raising PRIMARY read, covered Missions only.** In `resolve_planning_read_dir`'s PRIMARY leg, a covered Mission whose root copy exists and whose verdict is `UNHELD` raises `PlanningMetaNotCheckedOutError`, a `MissionMetaReadError`. That is the fail-closed type the seam's consumers already handle and render; `_default_mission_facts`, for example, catches it and stays non-raising (A1). No other Mission's read changes.
- **Lookup seam (A2, A6).** `_iter_mission_dirs` also lists coordination-worktree directories that have a creation event but no root copy and no coordination `meta.json`. `_topic_holder_or` asks the locator for a covered root copy as well (A6). On a miss, `resolve_mission`'s default path (no injected resolver, so the port contract holds) asks `explicit_planning_verdict` for the handle's directory and raises `PlanningBranchNotCheckedOutError`, a `MissionNotFoundError`. Every existing handler still sees a not-found. `selector_resolution` renders the precise code and message and keeps the not-found exit codes: 1 with `--json`, 2 in human mode (A18).
- **Remedy wording (A7).** When the root carries a stale copy, the message first says to move `kitty-specs/<dir>/` out of the repository root checkout, then `git switch <T>`.
- **Writes and claim (A3).** PRIMARY writes, the claim commit and the planning commit already follow the locator (#7372). A covered Mission held outside the root therefore writes and commits from its holder, the same as a default Mission. This is tested with one `spec-commit` from root ≠ holder. No claim-path file is edited, and the change is reported to the dispatcher (C-004).
- **The planning lane workspace (A4).** Unchanged; the amendment sentence was corrected. A residual is recorded.
- **Cost (A5).** NFR-001 is restated per path; T012 asserts each budget by counting `subprocess.run` calls for git.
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
- **Affected surfaces**: `mission_runtime/resolution.py`, `missions/_read_path_resolver.py`, `context/mission_resolver.py`, `cli/selector_resolution.py`, `workspace/root_resolver.py`, tests under `tests/mission_runtime/`, `tests/missions/`, `tests/integration/`
- **Sequencing/depends-on**: IC-01; it is independent of IC-02 in code, but its end-to-end test uses the IC-02 create
- **Risks**: the listing must not raise; FR-061 regression tests must keep their expectations; `test_read_surface_door.py:545` asserts `resolve_primary_partition_dir is None` for explicit Missions, and that stays true because `read_surface` is not changed; the claim path is not touched (C-004, #7978).
