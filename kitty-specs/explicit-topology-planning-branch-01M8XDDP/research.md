# Research: Explicit-topology planning branch

## R-1 Reproduction on current `main` (`538f41cf`), 2026-12-03

The scratch repository was built with `git init -b main`, `spec-kitty init --ai claude --non-interactive` and `git branch mission/example`.

- **#7979.** `agent mission create example --mission-type software-dev --target-branch mission/example --topology lanes_with_coord --json` returned `result: success`, with `branch_matches_target: false` and `uncommitted_artifacts` (`meta.json`, `tasks/README.md`, `tasks/.gitkeep`) carrying the reason "Generated scaffold could not be committed to the protected or unavailable target branch." Afterwards `git status` showed `?? kitty-specs/`. The coordination worktree held only a committed `status.events.jsonl`, and `mission/example` had no `kitty-specs/` entry. **Reproduced.**
- **#7980.** The scaffold was moved onto `mission/example` by hand, then planned and finalized (one WP), and the root checkout was switched back to `main`.
  - `agent action implement WP01 --mission <h> --agent claude` printed `Error: No mission found for handle "<h>"`. On current main the Mission lookup misses before the WP locator runs.
  - With a stale untracked Mission directory in the root (the reporter's layout), it printed `Error locating work package: Mission '<h>' has no tasks directory at <root>/kitty-specs/<h>/tasks.`, the reporter's exact message.
  - **Reproduced, both variants.**
- The coordination branch carries `status.events.jsonl`, `status.json` and `acceptance-matrix.json`, but no `meta.json`. Its `MissionCreated` event payload records `target_branch: "mission/example"`.

## R-2 Grounding (two read-only grounding passes)

- **Create.** `_resolve_planning_branch` (`core/mission_creation_protected_mint.py`) keeps an explicit `--target-branch` as the planning branch. The scaffold commit raises `SafeCommitHeadMismatch`, which is in `_BOOTSTRAP_META_COMMIT_SKIPS` (`core/mission_creation_errors.py`), so the scaffold is marked as skipped and create succeeds. `--start-branch` switches before any write and is rolled back by `_rollback_start_branch_on_failure`, but it checks neither dirtiness, occupancy nor existence (a missing branch is created with `-c`). The one write-checkout switch core, `core/write_checkout_switch.switch_write_checkout`, refuses `WRITE_CHECKOUT_OCCUPIED` and `WRITE_CHECKOUT_DIRTY`.
- **Read.** `agent action implement` reaches `resolve_planning_read_dir`, whose PRIMARY leg composes the directory under the root and then asks `default_mission_topic_dir`. That function returns `None` for every Mission whose `topology_source` is not `default` (`_read_path_resolver.py:2166`).
- **Lookup.** `context/mission_resolver._iter_mission_dirs` lists the root's `kitty-specs/` plus coordination-worktree directories that carry a `meta.json`. An explicit Mission whose root checkout lacks the directory is not listed, so the lookup raises `MissionNotFoundError`.

## R-3 Population check (this repository)

Of 862 Mission `meta.json` files on `main`, 5 are `lanes_with_coord` without `topology_source: default`. All 5 have no `topology_source` at all (legacy), and 2 of them have no `merged_at`. Decision: the explicit rule covers only `topology_source: explicit` Missions that have not landed. Legacy and landed Missions keep the composed root read.

## R-4 Alternatives considered

- **Reading the PRIMARY partition straight off the ref (`git show <T>:...`) with no checkout.** Rejected: every PRIMARY consumer takes a `Path`, and writes need a checkout. The default rule also uses the holder, so one rule serves both.
- **Discovering the planning branch by scanning every local branch for `kitty-specs/<dir>/meta.json`.** Rejected: its cost grows with the number of branches. The coordination branch name follows from the directory name, and its creation event records the target.
- **Making a stale root copy the fallback when nothing holds the branch.** Rejected: the operator ruled "refuse, never no tasks directory" (NFR-002).
