---
affected_files: []
cycle_number: 1
mission_slug: explicit-topology-planning-branch-01M8XDDP
reproduction_command:
reviewed_at: '2026-12-04T10:50:45Z'
reviewer_agent: claude-reviewer
wp_id: WP01
---

# WP01 review feedback (claude-reviewer, cycle 1): changes requested

The behaviour is right. Red-first is confirmed: on base `5a9d03ab`, 14 of the 17 new CLI tests fail, and the 3 that pass are the intended regression pins. The four refusals leave the raw index byte-identical, and ruff, format and C901 are clean. Two things block approval.

## Required

### R1. The WP's `owned_files`, `authoritative_surface` and `create_intent` still name the planned module, not the shipped one (gate-affecting)

`tasks/WP01-adr-and-create-implied-switch.md` frontmatter still lists:

- `src/specify_cli/core/mission_creation_target_switch.py`
- `tests/core/test_mission_creation_target_switch.py`

Commit 54eb643d renamed these to `src/specify_cli/core/create_target_switch.py` and `tests/core/test_create_target_switch.py`. The rename is sound: the module would otherwise have to join the `mission_creation*` facade/routing family. But the ownership declaration was not updated, and that causes two problems:

- The review range is built from `owned_files`, so `agent action review WP01` prints pathspecs that leave out the new module and its unit tests. A reviewer who follows the printed range does not see the core of the change.
- This is a default Mission whose WPs share `lane-planning`. The planning-lane reconciliation claim credits a path only when it is in an approved WP's `owned_files` (`consolidation/planning_lane_walk.py::_scoped_commits` / `_PlanningScope.owns`). Commits 7f3afd27 and 54eb643d touch `create_target_switch.py` and `test_create_target_switch.py`, which no WP owns. They are therefore "mixed" commits and never enter the claim as a whole, and that content is unattributable at `consolidate`.

**Fix:** update WP01's `owned_files` (and `authoritative_surface` / `create_intent`) to the real paths. Keep `mission_creation_errors.py` only if you still want it declared; its net diff is now empty.

### R2. Nothing pins the rollback of the implied switch

The ADR amendment's Decision says "a failed create switches back", and plan.md "Create side" says "a later failure switches back and restores the target tip". The code delivers this by passing `effective_start_branch` to `_rollback_start_branch_on_failure`. I checked it by hand: I injected a failure into `mission_creation._emit_create_events` and into `_commit_coord_create_events`, and both times the checkout returned to `main` with the target tip restored. No test covers it, though. Revert `effective_start_branch` to `start_branch` in the `with` statement and every test still passes, so the mutation survives.

**Fix:** add one CLI test to `test_mission_create_implied_switch_7979.py`. Patch a late core step to raise (for example `specify_cli.core.mission_creation._emit_create_events`), then assert:

- exit 1;
- `git branch --show-current == "main"`;
- `refs/heads/mission/example` is at its pre-create tip.

Make sure it fails red against `with _rollback_start_branch_on_failure(command_checkout, start_branch)`.

## Non-blocking (fix if cheap)

- **N1** `create_target_switch.py:131-138` `_remote_copy`: matching by suffix crosses path segments. For a target `example` and a ref `refs/remotes/origin/mission/example`, it suggests `git branch example origin/mission/example`, which is the wrong branch. The refusal itself stays correct; only the hint is wrong. Match against the configured remote names (`git remote`) instead: `refs/remotes/<remote>/<target>` exactly. The existing test `test_a_remote_branch_whose_name_only_ends_like_the_target_is_not_a_copy` does not exercise this case, because its target is not a suffix of the ref.
- **N2** Running `mypy src/specify_cli/core/create_target_switch.py` by itself reports 2 `[misc] Class cannot subclass "MissionCreationError" (has type "Any")`. The cause is the `follow_imports = "skip"` override on `specify_cli.*`. The errors go away when `src/specify_cli/core/mission_creation_errors.py` is on the same command line, and `consolidation/merge_attribute_guard.py` shows the same artifact. Not a code defect, but list the mypy command you ran in the PR's *Tests run* section.
- **N3** `mission_create.py`: the human line is printed through Rich markup, so a branch name containing `[...]` would be read as markup. Escape it with `rich.markup.escape`.
- **N4** A late failure leaves the scaffold untracked in the original checkout, so a retry then refuses `WRITE_CHECKOUT_DIRTY` with the paths named. `--start-branch` does the same today, so this is pre-existing and out of scope. Worth one sentence in the PR.
