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
```

Manual reproduction of the defect: start a `consolidate` run, land a commit on the target from another
shell after the run advanced the target and before the phase ends, then run `consolidate --abort`.
Before: the foreign commit is gone from the target. After: the target keeps it, the abort reports it
`NOT restored`, and `--release-branch` is offered.
