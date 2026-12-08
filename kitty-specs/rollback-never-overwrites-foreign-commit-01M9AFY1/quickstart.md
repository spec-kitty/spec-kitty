# Quickstart: verifying the Mission

```bash
make sync-packs
# Door fixtures (red on 02df9a69, green on the Mission tip)
.venv/bin/python -m pytest tests/consolidation/test_rollback_foreign_commit_8030.py -q
# Step windows
.venv/bin/python -m pytest tests/consolidation/test_step_window_foreign_commit_8030.py -q
# In-span intent gate (floor + self-mutation)
.venv/bin/python -m pytest tests/consolidation/test_in_span_intent_gate_8030.py -q
# Blast radius
make test-fast
.venv/bin/python -m pytest tests/specify_cli/git tests/consolidation -q -n auto --dist loadfile
.venv/bin/python -m pytest tests/integration/test_7689_consolidate_git_spawn_ceiling.py -q
# Nightly-only files, run explicitly (squad S11)
.venv/bin/python -m pytest tests/terminus tests/coordination tests/specify_cli/orchestrator_api \
  tests/specify_cli/cli/commands/test_consolidate_abort_rollback.py \
  tests/integration/test_merge_resume.py tests/integration/test_consolidate_after_abort_5406.py \
  tests/integration/test_merge_abort_scope.py tests/integration/test_issue_4863_merge_abort_no_state.py \
  tests/integration/test_rollback_coord_residue_7540.py tests/integration/test_coord_closeout_recovery_7544.py \
  tests/integration/test_default_mission_consolidate_retarget.py tests/integration/test_default_mission_consolidate_lands_primary.py \
  tests/integration/test_consolidate_planning_lane.py tests/integration/test_merge_primary_checkout_safety.py \
  tests/integration/test_merge_lane_worktree_safety.py tests/integration/test_merge_gates_coord_per_leg.py \
  tests/integration/test_7689_git_read_cache_call_sites.py -q -n auto --dist loadfile
```

Manual reproduction of the defect: start a `consolidate` run, land a commit on the target from another
shell after the run advanced the target and before the phase ends, then run `consolidate --abort`.
Before: the foreign commit is gone from the target. After: the target keeps it, the abort reports it
`NOT restored`, and `--release-branch` is offered.
