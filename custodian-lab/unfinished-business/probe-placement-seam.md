# Probe: does a real command write a Mission's PRIMARY artifacts to the target branch?

Fresh-context runtime verification of the hypothesis in `stream-B.md` section 6.
Core at `origin/main` `80cb46df` (`spec-kitty-cli 4.0.0rc9`), `make sync-packs`, `make dev-setup`,
CLI run from that checkout's `.venv`. Every repository was a disposable one under a scratch
directory. Nothing was pushed or filed except this file.

Labels: [O] read in source, [RV] run and observed, [I] inferred, [H] hypothesis not verified.

## 1. Result first

**[RV] Yes. An unintended write to the target branch reproduces through real commands, in two
states, when the target branch is not protected.** `spec-kitty spec-commit` and
`spec-kitty agent mission setup-plan` commit a Mission's spec, plan and a second
`status.events.jsonl` to the target branch, exit 0, and report `"placement_ref": "<target>"`.
No refusal, no warning.

**[RV] When the target is the protected Primary Branch `main`, the same commands resolve the
same wrong placement (`"placement_ref": "main"`) and only the protection guard stops the
commit** (`PROTECTED_BRANCH_REFUSED`, exit 1). The refusal text advises
`SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS=1`; with it set, the spec is committed to `main`
(exit 0).

So Stream B's observation is confirmed as a defect in placement, contained on protected
targets by a different guard that does not know the placement is wrong.

| State | Target | Command | Exit | Branch that received the commit |
|---|---|---|---|---|
| Default Mission, root checkout switched to the target | `develop` (unprotected) | `spec-commit` | 0 | **`develop`** |
| same, continued | `develop` | `setup-plan` (substantive plan) | 0 | **`develop`** (`plan.md` + a new `status.events.jsonl`) |
| same | `develop` | `finalize-tasks` | 1 | none (`PLANNING_BRANCH_NOT_PERSISTED`) |
| Default Mission, root checkout on an unrelated branch | `develop` | `spec-commit` | 1 | none (`PLANNING_CHECKOUT_MISSING`, naming `develop` as the planning branch) |
| Default Mission, root switched to the target | `main` (protected) | `spec-commit` | 1 | none (`PROTECTED_BRANCH_REFUSED`, `placement_ref: main`) |
| same, with `SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS=1` | `main` | `spec-commit` | 0 | **`main`** |
| Settled `lanes_with_coord` (default-settled), coordination worktree intact | `develop` | `spec-commit` of a root-path copy | 1 | none (refused: "differs from the holder copy") |
| Settled `lanes_with_coord`, coordination worktree removed | `develop` | `spec-commit` | 0 | **`develop`** |
| same | `develop` | `agent tasks status`, `agent action implement`, `move-task` | 1 | none ("no tasks directory") |

## 2. Minimal reproductions

Both were run from an empty directory, with no copied state. `$SK` is the CLI at the pin.

### 2.1 Default Mission before landing (topology unsettled)

```bash
git init -q -b main . && echo x > README.md && git add . && git commit -qm init
$SK init --ai claude --non-interactive
git checkout -q -b develop
$SK agent mission create probe --json ...        # exit 0; mints and checks out kitty/mission-probe-<mid8>
# write a substantive kitty-specs/probe-<mid8>/spec.md   (untracked, as create leaves it)
git checkout develop                             # untracked spec.md travels; meta.json (tracked) disappears
$SK spec-commit --mission probe-<mid8> -m "Add spec" kitty-specs/probe-<mid8>/spec.md --json
```

[RV] Output and refs:

```
"result": "success", "placement_ref": "develop", "commit_hash": "bb15af4c…"      exit 0
develop                       bb15af4 Add spec
kitty/mission-probe-01M9QT96  65b79a4 Add scaffold for mission probe-01M9QT96
main                          baad5f1 chore: initialize spec-kitty project
files on develop under kitty-specs: kitty-specs/probe-01M9QT96/spec.md   (no meta.json)
```

The trigger is one plain `git checkout <target>` with the uncommitted spec in the working tree.
No `--force`, no environment variable. `git stash -u` first (Stream B's exact state) gives
"Mission not found" from `setup-plan` and `finalize-tasks` instead, because no Mission
directory is left; the write needs the Mission directory path to exist in the root checkout
without its `meta.json`.

[RV] Continued in the first repository: `setup-plan` scaffolded `plan.md` and created a new
`status.events.jsonl` on `develop` holding `SpecifyCompleted` and `PlanStarted` events (the
Mission branch's log holds `MissionCreated` and `SpecifyStarted`); a second `setup-plan` with
a filled Technical Context committed both to `develop` (`e62a35a Add plan for mission …`,
`"surfaces": [{"surface": "primary", "branch": "develop", "status": "committed", …}]`).
The Mission then has two divergent event logs on two branches.

### 2.2 Settled `lanes_with_coord` Mission (default create, settled by `finalize-tasks`)

```bash
# as 2.1 up to create, then on the Mission branch:
$SK spec-commit --mission $M -m "Add spec" $D/spec.md $D/meta.json    # placement_ref: kitty/mission-…
$SK agent mission setup-plan --mission $M --json   (twice; plan filled in between)
# tasks.md + three code_change WPs with disjoint owned_files
$SK agent mission finalize-tasks --mission $M --json   # settled_topology: lanes_with_coord; root returns to develop
git worktree remove --force .worktrees/$M-coord        # coordination worktree gone; no checkout holds the Mission branch
# operator recreates kitty-specs/$M/spec.md in the root checkout and edits it
$SK spec-commit --mission $M -m "Amend spec" $D/spec.md --json
```

[RV] Output and refs:

```
"result": "success", "placement_ref": "develop", "commit_hash": "70fcfca6…"      exit 0
develop                       70fcfca Amend spec
kitty/mission-probe-01M9QT9J  9a5577b Add tasks for mission probe-01M9QT9J
```

[RV] In that state the seam called directly returns `develop` for `SPEC`,
`WORK_PACKAGE_TASK` and `STATUS_STATE`; with the coordination worktree intact it returns the
Mission branch for all three. `agent tasks status`, `agent action implement WP01` and
`move-task WP01 --to claimed` exit 1 there ("no tasks directory"), so no status write to
`develop` was reproduced; they are stopped by a missing directory, not by a placement refusal.

Not tested: an explicit `--topology lanes_with_coord` Mission (its planning branch is the
target by design, so the root checkout on the target is its normal state); `coord`; `lanes`;
remote-only branches; `next`-driven writes beyond one query; `decision`, `record-analysis`,
`issue-verdict`, review-cycle writers.

## 3. Code path

[O] `spec-commit` → `coordination/commit_router.py::commit_for_mission` →
`mission_runtime/resolution.py::resolve_placement_only` (the body of
`PlacementSeam.write_target`). For a PRIMARY kind it computes

1. `target_branch = get_feature_target_branch(repo_root, slug)` (`core/paths.py:918`): reads
   `meta.json` from the directory `read_dir_for(..., PRIMARY_METADATA)` returns, and when no
   `meta.json` is there falls back to `resolve_primary_branch(main_root)`, whose method 2 is
   **the branch currently checked out** (`core/git_ops.py:392`).
2. `_default_mission_facts(...)` (`resolution.py:1161`): reads the same working-tree
   `meta.json`; absent gives `(None, None, False)`, so `default_mission_primary_ref` returns
   the fallback, the target.

[O] Why the lookup does not fail first: with no root `meta.json`,
`missions/planning_branch_holder.py::_explicit_planning_verdict` reads the `MissionCreated`
event from the `kitty/mission-<dir>` branch, takes its `target_branch` and treats that as the
"planning branch" of an explicit `lanes_with_coord` Mission (#7980). For a default Mission
that branch is the topic branch, not a coordination branch, but the event still names the
target. When the root checkout holds the target the verdict is `ROOT` and the composed root
path is used; when it holds anything else the verdict is `UNHELD` and the refusal names the
wrong branch ([RV] "the planning branch develop (the target branch) … run `git switch
develop`", which is the advice that leads into 2.1).

[RV] The second authority disagrees in both states. Called directly,
`mission_runtime.planning_write_ref(root, slug, "develop")` raises
`PLANNING_CHECKOUT_MISSING: the Mission branch kitty/mission-probe-… is not checked out
anywhere` for 2.1 and for 2.2 (the latter naming `doctor coordination --fix`). It gets there
through `_branch_claiming_mission` when the PRIMARY `meta.json` is absent
(`resolution.py:1414`); `resolve_placement_only` has no such step.

## 4. The docstring claim

[O] `PlacementSeam` (`resolution.py:2791`): "Both projections are CWD-invariant: they derive
from `repo_root` + `mission_slug` (the stored topology, read via `meta.json`), never from the
current checkout (T-2)."

[I] The claim holds for the working directory and fails for the checkout. The stored topology
is read from the `meta.json` *file in a working tree* (the root checkout's, or the coordination
worktree's), so which branch a checkout holds decides whether the stored topology is seen at
all, and the fallback for the target is literally the checked-out branch. [RV] Same
`repo_root`, same slug, same working directory: Mission branch with the Mission branch checked
out, target with the target checked out, a refusal naming the target with a third branch
checked out.

## 5. Containment options

For the operator to choose; none was applied.

1. **Refuse in the seam where `planning_write_ref` already refuses.** In
   `resolve_placement_only`, when the PRIMARY `meta.json` is absent, ask
   `_branch_claiming_mission` and raise `PLANNING_CHECKOUT_MISSING` instead of falling back to
   the target. One rule, both authorities agree; covers every seam caller, not only
   `spec-commit`. [I] Smallest change that removes the generating cause.
2. **Guard at the commit router only.** Have `commit_for_mission` call `planning_write_ref`
   before a PRIMARY-partition commit. Narrower; leaves `write_target` returning the target to
   its other callers (about 20 call sites).
3. **Stop treating a default Mission's topic branch as an explicit coordination branch** in
   `_explicit_planning_verdict` (the `MissionCreated` payload or the committed `meta.json` on
   that branch can tell them apart). Fixes the misleading `git switch <target>` advice; does
   not by itself close the write.
4. **Wording only, protected targets.** The `PROTECTED_BRANCH_REFUSED` text in this state says
   to start a Mission on a topic branch (it has one) and offers the override variable. It could
   name the Mission branch instead. Does nothing for unprotected targets.

[I] Until a fix: the exposure is a Mission whose target is not a protected branch, or any
target with `SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS=1` set. Recovery after the fact is
manual: the stray commits on the target carry a Mission directory with no `meta.json`
(write-seam residue), and the plan case also leaves a second event log.

## 6. What this does and does not establish

- Established [RV]: the two reproductions in section 2, the protected-target behaviour, the
  disagreement between `write_target` and `planning_write_ref`, at `80cb46df`.
- Not established: that any shipped prompt tells an agent to switch the root checkout to the
  target mid-Mission; how often the coordination worktree is lost in practice; behaviour of
  the untested topologies and writers listed in 2.2; whether an existing issue already tracks
  this (GitHub was not searched).
