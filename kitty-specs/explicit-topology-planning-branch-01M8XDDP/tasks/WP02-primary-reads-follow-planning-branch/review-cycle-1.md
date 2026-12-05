---
affected_files: []
cycle_number: 1
mission_slug: explicit-topology-planning-branch-01M8XDDP
reproduction_command:
reviewed_at: '2026-12-04T12:08:44Z'
reviewer_agent: claude::reviewer-rhea
wp_id: WP02
---

# WP02 review (cycle 1): changes requested — reviewer claude::reviewer-rhea

The design follows the accepted amendment. The two re-pinned existing tests are legitimate: the 7372 re-pin matches "PRIMARY writes follow the holder", and the feature_lifecycle matcher is a real tightening. ruff, ruff format and complexity are clean, mypy reports nothing new, and the 10 targeted files pass (158 passed, 1 skipped). Two defects block approval.

## 1. MEDIUM-HIGH: a raw GitCommandError escapes the lookup and the PRIMARY read (FR-010, NFR-002, C5)

`planning_branch_holder._committed_meta` calls `kernel.git.blob_at`, which raises `GitCommandError` when the ref cannot be read. It is not a `MissionMetaReadError`. When the planning branch exists neither locally nor as a remote-tracking ref (`remote is None`, so it reads `refs/heads/<T>`), `_verdict_for(..., root_copy=False)` raises out of:
- `root_less_match`, which breaks its documented C5 contract ("a candidate whose verdict cannot be read is skipped"). It catches only `MissionMetaReadError`.
- `explicit_primary_dir` and `held_dir`, which makes `read_primary_meta` raise although it is documented as non-raising.
- `resolve_mission`, on a lookup miss.

Reproduction: a coordination worktree whose `MissionCreated` names `mission/gone`, no such branch, and no root copy. The result:
- `spec-kitty agent tasks status --mission 01ABCDEF --json` returns `{"code": "status_failed", "message": "git --literal-pathspecs ls-tree ... refs/heads/mission/gone ... fatal: Not a valid object name"}`.
- `agent action implement WP01 --mission 01ABCDEF` prints `Error: git ... ls-tree ... failed`.

A planning branch that nothing holds must refuse `PLANNING_CHECKOUT_MISSING` (FR-010), not surface a raw git error.

Fix: when neither `refs/heads/<T>` nor a remote copy exists, do not read a committed copy. Return UNHELD with a reason (e.g. "does not exist"), or catch `GitCommandError` in `_committed_meta` and fail closed as UNHELD. Add a unit test of the missing-branch case for each of `root_less_match`, `explicit_primary_dir` and `resolve_mission`.

## 2. MEDIUM: T012 / NFR-001 / NFR-002 test coverage is incomplete, and the lookup refusal kind is untested

- `PlanningBranchNotCheckedOutError` appears in no test. Nothing covers:
  - the `selector_resolution` rendering (exit 1 with `--json`, exit 2 in human mode, its own code, `escape`d text);
  - `tasks_shared._find_mission_slug` reporting `PLANNING_CHECKOUT_MISSING`;
  - the "exactly one wording" JSON test for this kind (plan C11).
  Mutation check: replacing `return _resolve_root_less_explicit(handle, repo_root)` in `resolve_mission` with `raise` leaves `test_root_less_unheld_refuses_planning_checkout_missing` green. The canonicalizer refuses first, so the lookup refusal path is never exercised for the unheld case.
- NFR-001 is "asserted by tests, per path". Only two budgets are asserted: an uncovered root copy costs 0, and a root holder costs ≤ 1 listing per call. These are missing:
  - a lookup miss adds ≤ 1 git call (`for-each-ref`) before any per-candidate cost (T012: "legacy-handle miss adds at most 1 git call");
  - a lookup hit of an uncovered Mission adds 0 even when covered Missions exist (plan D1: "tested");
  - the listing (`_iter_mission_dirs`) runs no git;
  - the unheld budgets: the remote probe (2 calls), `rev-parse`, `ls-files`, the creation-event read and the committed-copy confirmation (2). Please count them. The root-copy unheld path with a missing branch looks like listing + rev-parse + 2 remote calls + ls-files, which is above "≤ 1 + 2".
- NFR-002 asks for "one test each". There is no test for an unreadable or corrupt confirming `meta.json` in the holder.
- T012 items not covered:
  - "a corrupt event in Mission X does not break the lookup of Mission Y". The existing test only re-queries X;
  - `placement_seam(...)` non-raising for an unheld Mission. Only `_default_mission_facts` is pinned;
  - the status door raising on unheld over a stale copy (C8);
  - a `spec-commit` written in the holder. The e2e test uses `decision open`, which proves the write but not the commit.

## Nits (non-blocking, please consider while fixing)

- FR-013 `next --json`: the test accepts the global envelope (`error` starts with the code, `kind`), which has no `error_code` field. The `_emit_meta_read_error` change in `next_cmd.py` does not appear to be reached on this path. Either route it so that `error_code: PLANNING_CHECKOUT_MISSING` is emitted, or record why the envelope is accepted.
- `analysis_report._checkout_root_of` uses `is_relative_to(repo_root)`. A holder worktree nested under the repository root (e.g. `.worktrees/<name>` on the target) would be relativized against the root, producing keys like `.worktrees/<name>/kitty-specs/...`. Prefer `feature_dir.parent.parent`, compared with the root.
- `src/mission_runtime/__init__.py` deletes about 20 unrelated rationale comments in `__all__`. That is an out-of-scope loss of documentation; please restore them.
- `explicit_planning_verdict` calls `mission_has_landed(composed)` before the coverage predicate, so every uncovered root copy pays the landed read. Check coverage with `landed=False` first.
- The new tests use `# type: ignore[no-any-return]` and `# type: ignore[call-overload,no-any-return]`. Use `cast(...)` instead (charter: no suppressions).
- A lookup miss on a default or explicit `coord` Mission that has a `kitty/mission-*` branch now refuses `PLANNING_CHECKOUT_MISSING` through a failed confirmation. The amendment permits this, but the "planning branch <T>" wording is misleading for a Mission the rule does not cover. Consider checking the creation event's topology when it carries one.
