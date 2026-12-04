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
**Scale/Scope**: about 6 source modules, 2 work packages

## Charter Check

- **Single canonical authority.** One predicate in `mission_runtime/resolution.py` names the planning branch for both rules; one locator reads it; the switch reuses `switch_write_checkout`; the refusal reuses `PlanningCheckoutMissing`. Pass.
- **ATDD / red-first (Standing Order 4).** Each work package starts with a failing CLI-level reproduction on current `main`. Pass.
- **Architectural gates (Standing Order 5).** `test_default_mission_rule_single_home.py` keeps the predicate in `resolution.py`; `test_no_read_side_bypass.py` sees no new caller; `test_mission_runtime_surface.py` pins any new export. These are run targeted, not as a sweep. Pass.
- **Terminology.** Mission, planning branch, holder, repository root checkout, PRIMARY partition (not the primary branch). Pass.
- **Campsite (Standing Order 2).** `default_mission_topic_dir` is renamed to `planning_branch_holder_dir`, because it now serves both rules, and its four callers are updated. No other unrelated cleanup is done.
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
src/specify_cli/missions/_read_path_resolver.py        # holder locator (renamed), creation-event reader, raising PRIMARY read
src/specify_cli/context/mission_resolver.py            # lookup seam: discover coord-only explicit Missions; refuse unheld ones
src/specify_cli/cli/selector_resolution.py             # render PLANNING_CHECKOUT_MISSING from the lookup seam
src/specify_cli/workspace/root_resolver.py             # caller rename only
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

### Read side (#7980)

- **Predicate (`resolution.planning_branch_of(meta, landed)`).** It returns `meta.mission_branch` when `default_mission_rule_applies`. It returns `meta.target_branch` when `topology_source == "explicit"`, the stored topology is `lanes_with_coord`, the Mission has not landed and `target_branch` is a non-empty string. Otherwise it returns `None`. `default_mission_rule_applies` is kept unchanged; `planning_write_ref` already writes the explicit planning lane to `target_branch`.
- **Locator (`planning_branch_holder_dir`, formerly `default_mission_topic_dir`).** It stays non-raising: the Mission listing, `read_primary_meta` and the root resolver call it. Its verdict is the held directory, or `None`. A new internal `_planning_holder_verdict(repo_root, composed)` returns one of:
  - `HELD(path)`;
  - `ROOT` (the composed copy is right);
  - `NOT_COVERED`;
  - `UNHELD(branch, remote)`.
- **Where `meta` comes from:**
  1. the composed `meta.json`;
  2. the coordination worktree copy (default Missions);
  3. new: the `MissionCreated` event in the coordination worktree's `status.events.jsonl`, or else on the `kitty/mission-<dir>` ref. That gives `target_branch`, which is then confirmed by reading `kitty-specs/<dir>/meta.json` off `refs/heads/<T>` (or a remote-tracking ref) with `blob_at` and checking `mission_id`, explicit source, `lanes_with_coord` and the same target.
- **Raising PRIMARY read.** `resolve_planning_read_dir` (PRIMARY leg) and `read_primary_meta` raise `PlanningCheckoutMissing(..., explicit_target=True)` on `UNHELD`. The new explicit wording names the target branch and `git switch <T>`.
- **Lookup seam.** `_iter_mission_dirs` also lists coordination-worktree Mission directories that carry a creation event but no root copy, and `_topic_holder_or` maps them to their holder. On a miss, `resolve_mission` asks `unheld_explicit_mission(repo_root, handle)` before raising `MissionNotFoundError`, and raises `PlanningCheckoutMissing` instead. `selector_resolution.resolve_mission_handle` renders it with `error_code: PLANNING_CHECKOUT_MISSING` (exit 1).
- **The landed boundary.** A landed explicit Mission (one with `merged_at`) is read where the root holds it, the same as a default Mission (FR-061). This protects Missions already merged to `main`. Legacy Missions with no `topology_source` are not covered (5 such `lanes_with_coord` Missions exist in this repository; see research.md).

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
