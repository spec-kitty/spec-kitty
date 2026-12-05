---
affected_files: []
cycle_number: 1
mission_slug: explicit-topology-planning-branch-01M8XDDP
reproduction_command:
reviewed_at: '2026-12-04T13:00:10Z'
reviewer_agent: claude::reviewer-rhea
wp_id: WP03
---

# WP03 review, cycle 1 (reviewer claude::reviewer-rhea): changes requested

The core change is right and I found no correctness leak: `planning_lane_target` / `planning_mission_branch_target` follow the holder for a covered explicit Mission, the default (#7860) path is unchanged (`follows_holder` is never True for `topology_source: default`), a stored `single_branch` Mission still returns `None` first, and the evidence window (`wp_evidence`, `planning_lane_walk`) still reads only `on_mission_branch`. An end-to-end probe (root on `main`, `mission/example` held by a worktree) resolves the workspace to the holder, records the claim on the coordination branch, and moves neither `main` nor the planning branch. ruff, format, mypy and C901 <= 15 are clean, and 103 targeted tests pass. Two items block approval.

## 1. (Medium) User-facing guidance calls the explicit planning branch "the coordination branch"

Through `MISSION_BRANCH_CHECKOUT_KIND`, every surface built on `mission_branch_label` (`src/specify_cli/workspace/context.py:97-99`) now names an explicit Mission's target as the coordination branch. Real `agent action implement` output from the probe:

    Planning work package: code dependency lanes are not merged into the Mission branch mission/example (the coordination branch), checked out in .../holder ...
    Commit this WP's planning-artifact work on the Mission branch mission/example (the coordination branch), in this checkout
    [implement] Commits recorded:
      - kitty/mission-example-01M90J4M  c81046f  chore: Start WP01 implementation

For an explicit `lanes_with_coord` Mission, `mission/example` is the target (planning) branch, not the Mission branch. The coordination branch is `kitty/mission-example-<mid8>`, which the same output names one line later. Telling an agent the wrong branch is the coordination branch is the confusion #7980 is about. Other places carry the same wording: the for_review gate message (`lanes/for_review_gate.py`, "the Mission branch checkout ... (branch X)"), `_mt_shared_checkout_phrase`, `prompt_builder`, `workflow_executor` and `tasks_dependency_graph`. plan.md calls this kind "the checkout holding the planning lane's write branch".

Recommendation: make the label depend on the rule. One option is to carry `follows_holder` on `ResolvedWorkspace` or to add a label helper that takes it, so an explicit Mission reads e.g. "the planning branch mission/example (the Mission's target branch)". Default-Mission wording must stay byte-identical (C1). Add an e2e assertion that the explicit output does not contain "(the coordination branch)". If fixing the unowned call sites is out of scope, get an operator ruling and record the deferral. Do not ship it silently.

## 2. (Medium) T015 tests are missing or vacuous

tasks.md T015 requires the self-heal workspace, the #5296 waiver and the move-task advisory to "follow the holder", plus `resolution_kind == mission_branch_checkout` with the holder path.

- `test_the_code_lane_waiver_follows_a_held_explicit_planning_branch` stubs `planning_mission_branch_target` itself, and `implement_support` is unchanged by this WP, so the test passes on the pre-WP03 code too (checklist item 2: synthetic). Drive it through the real `planning_mission_branch_target`, stubbing only `planning_write_ref` / `primary_partition_checkout` as the `TestPlanningLaneTarget` tests do.
- There is no test for `_planning_self_heal_workspace` returning the holder, and none for `_mt_mission_branch_checkout` naming it.
- The e2e test asserts only `cd <holder>` in the output. Also assert `resolve_workspace_for_wp(...).resolution_kind == MISSION_BRANCH_CHECKOUT_KIND` and `worktree_path == holder` (and `branch_name == _TARGET`). Ideally also assert that the claim leaves `main` and the planning branch unmoved.
- E1 (a settled `single_branch` default Mission with the root off its Mission branch keeps today's workspace, self-heal and waiver) is pinned only by a stubbed-topology unit test. That is acceptable if you point to an existing #7860 test covering it; otherwise add one.

## Non-blocking

- (Low) `planning_lane_target` takes `ref.branch` from the caller's `target_branch` (lanes.json), while coverage and the holder lookup use `meta.json`'s `target_branch`. If the two ever diverge, the root-holds check compares against the lanes.json value. Consider asserting they agree, or noting why they cannot diverge.
- (Low) The no-holder e2e test (`test_planning_work_package_with_no_holder_refuses`) still passes with WP03's `planning_commit.py` change reverted, because WP02's PRIMARY-read refusal fires first. It is a good regression pin, but not a red-first test for this WP. The unit test `test_no_holder_refuses_with_the_explicit_wording` covers the new branch.
- (Low) The implement banner says `target: main` for a Mission that targets `mission/example`. It is probably pre-existing; check it and file it if so.
