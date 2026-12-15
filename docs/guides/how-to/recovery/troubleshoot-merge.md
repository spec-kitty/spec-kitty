---
title: How to Troubleshoot Merge Issues
description: 'How to troubleshoot spec-kitty consolidate: resume or abort a stopped run and fix the refusals operators meet most, each with its command.'
doc_status: active
kind: How-To
updated: '2026-12-13T00:00:00Z'
audience:
- profile: external/project-owner
  guidance_text: Written for the Project Owner reader.
related:
- guides/how-to/missions/accept-and-merge
- guides/how-to/missions/handle-dependencies
- guides/how-to/missions/merge-mission
---
# How to Troubleshoot Merge Issues

Use this guide when `spec-kitty consolidate` stopped, refused to start, or was interrupted.

`consolidate` lands a Mission's lane branches on its mission branch, then lands the mission branch on the **local** target branch. It never publishes to origin unless you pass `--push`.

Each section gives what you see, what it means, and the command to run. The full list of exit codes and refusal codes is in the [CLI reference](../../../api/cli-commands.md#spec-kitty-consolidate-exit-codes-and-refusal-codes); this guide covers the cases you are likely to meet.

## Quick Reference

| What happened | Run |
| --- | --- |
| The run was interrupted (terminal closed, process killed, a lane failed to merge) | `spec-kitty consolidate --resume` (a run that failed and rolled back completely: `spec-kitty consolidate --mission <slug>`, see [below](#a-failed-run-that-rolled-back-completely-drops-its-baseline)) |
| You want to undo what the run moved and start over | `spec-kitty consolidate --abort` |
| You want to check readiness without changing anything | `spec-kitty consolidate --dry-run` (it refuses like the real run when the mission branch is missing) |
| `UNEXPLAINED_BRANCH_MOVE` on a re-run or `--resume` | Inspect the branch, see [A branch moved without a record](#a-branch-moved-without-a-record) |
| `--abort` keeps reporting a branch `NOT restored` | `spec-kitty consolidate --abort --release-branch <branch> --release-reason "<why>"`, see [Keep a branch that cannot be restored](#keep-a-branch-that-cannot-be-restored) |
| Exit code 75, `COORD_MOVED_AFTER_LANDING` | `spec-kitty consolidate --resume`, see [Exit code 75](#exit-code-75-the-landing-stands) |

A clean `--dry-run` does not prove the real run will land. The dry run refuses with the real run's "Missing mission branch" refusal when the mission branch does not exist (#7267). Under the default squash strategy it also previews only what is already merged into the mission branch, so it can refuse a landing the real run makes (#7268). It does not run the real run's canceled-content checks, so it can also pass a landing the real run refuses (#7296).

## Resume an Interrupted Consolidation

Run the command from the repository root checkout:

```bash
spec-kitty consolidate --resume
```

Add `--mission <slug>` to name the Mission. Resume reads the record in `.kittify/runtime/merge/<mission_id>/state.json` and continues from the progress it holds.

Running `spec-kitty consolidate --mission <slug>` on a Mission with an unfinished record has the same effect: it prints `Detected interrupted merge` and resumes.

- **Strategy.** A resume keeps the strategy of the interrupted run. Passing a different `--strategy` is refused. Resume without `--strategy`, or run `--abort` and start again.
- **No record.** `No interrupted merge to resume.` means there is nothing to continue. Start a fresh run with `spec-kitty consolidate --mission <slug>`.
- **Worktree that shows staged deletions.** Do not commit them. See [Recover from an Interrupted Consolidation](recover-from-interrupted-merge.md#a-worktree-that-shows-staged-deletions-after-an-interruption).

## Undo a Run with --abort

```bash
spec-kitty consolidate --abort
```

`--abort` restores the branches the run moved (the target branch, the mission branch and the coordination branch) to the commits they had before the run. It restores a branch only while that branch is still at the commit this run recorded, or at a commit the run saved as its next move before it was interrupted. A rollback never overwrites a commit that someone else added to the target, Mission or coordination branch, whether they added it between two run steps or while a step was running. This holds for every rollback, not only `--abort`: a reconciliation FAIL or REFUSE, a squash-projection refusal, an error and an interrupted run behave the same way. A branch at a commit the record cannot explain is reported `NOT restored`, the commit stays on the branch, and the record is kept. The next `consolidate` or `consolidate --resume` refuses with `UNEXPLAINED_BRANCH_MOVE` and names the branch. To go on, read the commit and release the branch as described in [Keep a branch that cannot be restored](#keep-a-branch-that-cannot-be-restored).

The command prints a rollback report with one line per branch. A branch is restored, already at its snapshot (`unchanged`), kept by an operator release (`kept`), or marked `NOT restored` with the reason. A restore marked `adopted interrupted advance` undid a move the interrupted run had saved before making it.

- **Everything restored.** The command exits 0 and clears the record.
- **A branch could not be restored.** The command exits 1 and keeps the record. Running `--abort` again gives the same answer until you decide what happens to that branch; see [Keep a branch that cannot be restored](#keep-a-branch-that-cannot-be-restored).
- **The landing was already verified.** The command prints `Kept the landing verified by an earlier reconciliation`, rolls nothing back, exits 1 and keeps the record. Finish with `spec-kitty consolidate --resume` instead.

A lane branch is moved back only when this run's own auto-rebase merged into it: the rollback restores that recorded move, and only while the lane is still at the merge the run made. A lane that moved again since then is reported and kept. No other lane move is restored. For a Mission with a coordination topology, `--abort` also removes the coordination worktree unless the Mission's `meta.json` retains worktrees.

For the full description, see [Recover from an Interrupted Consolidation](recover-from-interrupted-merge.md#aborting-a-consolidation).

### Keep a branch that cannot be restored

A branch is `NOT restored` when it holds a commit this run did not record: a commit someone else added on top of the landing, or a move the interrupted run made without saving it. `--abort` will not move such a branch. When you want to keep its current commits, release it:

```bash
git log <restore-target>..<branch>
spec-kitty consolidate --abort --release-branch <branch> --release-reason "<why you keep it>"
```

Take `<restore-target>` from the report or the refusal. The released branch is left at its current commit and reported:

```text
  kept       <branch>  (released by operator: <why you keep it>; at <sha>; may contain this consolidation's unverified changes)
```

Review those changes afterwards: the kept commits can include what this consolidation landed without verifying it. A kept commit cannot ship a mission without its approved code: when the kept branch drops a work package's approved change (for example a commit of a lagging checkout's staged deletions), the next consolidation refuses with `APPROVED_CONTENT_MISSING` naming that work package. A kept mission branch that already carries a lane is also refused by the next consolidation, even with the lane's code intact, under either strategy (squash: its files read as belonging to no approved work package; merge: its commits do), so prefer `--abort` without a release when the branch can be restored. Every other branch is restored as usual. When nothing else is left unrestored, the command exits 0, clears the record, and its closing line names the kept branch instead of saying all branches were restored.

- **Repeatable.** Pass `--release-branch` once per branch. `--release-reason` is required and applies to all of them.
- **Only the record's own branches.** You can release the target branch, the mission branch or the coordination branch, never a lane branch.
- **Never a restorable branch.** If the branch can in fact be restored, `--abort` restores it and the release has no effect.
- **Bound to the commit.** The release is saved for the commit the branch is at when you run the command. If the branch moves afterwards, the release no longer applies and the branch is reported `NOT restored` again.
- **A release survives a failed abort.** If the same `--abort` cannot restore another branch, the release stays in the record. A later plain `spec-kitty consolidate --abort` still keeps the released branch while it sits at that commit, and reports it as `kept`.

If you do not want to keep the commits, move the branch yourself after reviewing them; spec-kitty never moves a commit it cannot prove is its own.

Misuse is refused before anything changes, with exit code 2 and `Error code: RELEASE_BRANCH_INVALID.`: `--release-branch` without `--abort`, without `--release-reason`, naming a lane branch or a branch the record does not know, or naming a branch that does not resolve to a commit.

## The Run Refused Before Moving Anything

These refusals stop the run before any branch moves. Fix the cause, then run `spec-kitty consolidate` again.

### Wrong branch or uncommitted changes

```text
Refusing destructive operation (MERGE_UNSAFE_PRIMARY_OFF_TARGET).
```

The repository root checkout is not on the branch `consolidate` expects. The refusal names the branch. Check it out in the repository root checkout:

```bash
git checkout <target-branch>
```

```text
Refusing destructive operation (MERGE_UNSAFE_PRIMARY_DIRTY).
Refusing destructive operation (MERGE_UNSAFE_WORKTREE_DIRTY).
```

The first code names the repository root checkout. The second names a lane worktree or the coordination worktree. The refusal lists the worktree and its dirty entries. Commit, stash or revert the changes in that worktree, then resume.

A lane worktree is checked only when the run is going to remove it. With `--keep-worktree`, a dirty lane worktree does not stop the run.

### Target-Branch Content Conflicts During Squash

```text
Default squash integration would conflict with newer target-branch content.
  diagnostic_code: TARGET_BRANCH_CONTENT_CONFLICT
  mission_branch: <mission-branch>
  target_branch: <target-branch>
  conflicting_path: <path>
```

The mission branch and a newer target-branch commit changed the same content. Spec Kitty does not pick a side. `--dry-run` reports the same code before anything moves, and it checks the mission branch as it stands now.

The remedy is to update the mission branch against the current target branch, resolve the listed paths, then rerun. Do the update in a separate worktree. `consolidate` refuses to run when the repository root checkout is off the target branch, so a checkout of the mission branch there would block the rerun.

```bash
git worktree add <path> <mission-branch>
git -C <path> merge <target-branch>
# Resolve each conflicting_path, stage it, then commit.
git -C <path> add src/path/to/file.py
git -C <path> commit
git worktree remove <path>
spec-kitty consolidate --dry-run
spec-kitty consolidate
```

### Origin is ahead of this clone (`ORIGIN_*` codes)

Before anything moves, `consolidate` (and `accept`) asks the remote that owns each branch it is about to trust, so a teammate's pushed rejection cannot land as done. A refusal prints the code, the branch and the command to run; nothing was moved. Re-run `spec-kitty consolidate` after the fix. A repository with no remote, or a branch that was never pushed, is not checked.

| Code | What it means | Fix |
|---|---|---|
| `ORIGIN_STATUS_STALE` | Origin has status events for this Mission that your clone lacks. | Run the printed `git pull` in the checkout that holds the branch (or `git fetch <remote> <branch>:<branch>`). With a consolidation record present, run `spec-kitty consolidate --abort` first, as the message says. |
| `ORIGIN_LANE_STALE` | An approved lane branch is behind origin, diverged from it, or missing here. | Behind: `git fetch <remote> <lane>` then `git -C <lane worktree> merge --ff-only <remote>/<lane>`. Missing: `git branch <lane> <remote>/<lane>`. Diverged: merge origin's lane in or rebase onto it, then push. Do not `git branch -f` a diverged lane. |
| `ORIGIN_UNREACHABLE` | The remote did not answer. The text says whether it timed out (maybe only slow: retry) or failed. | Retry, or check network access and credentials. |
| `ORIGIN_REMOTE_AMBIGUOUS` | Several remotes exist and none owns the branch. | `git config branch.<name>.remote <remote>`. |
| `ORIGIN_COMPARE_FAILED` | The remote answered but git could not compare the branch with it (shallow clone or damaged ref). | `git fetch --unshallow <remote>`, or repair the ref. |
| `ORIGIN_LANE_DIVERGED` | `spec-kitty agent action review` only: the reviewed lane diverged from origin. | Merge origin's lane in, or merge or rebase yours onto `<remote>/<lane>` and push. |

To go on anyway, `--origin-check warn` (or `SPEC_KITTY_ORIGIN_CHECK=warn`) prints each finding as a warning and continues. `--origin-check off` (or `SPEC_KITTY_ORIGIN_CHECK=off`) contacts nothing and accepts stale evidence: use it only when you cannot reach the remote and accept that a rejection your teammate pushed can land as done. `agent action review` has no flag and honors only the variable; `ORIGIN_LANE_DIVERGED` is lifted only by `SPEC_KITTY_ORIGIN_CHECK=warn`, never by a flag. Any other value of the variable enforces and prints a warning.

### Not synchronized with origin (only with --push)

```text
diagnostic_code: TARGET_BRANCH_NOT_SYNCHRONIZED
```

This check runs only when `--push` is in effect. A plain `consolidate` does not need the target branch to match origin for push safety. (It does ask origin about the Mission's own status log and approved lanes: see [Origin is ahead](#origin-is-ahead-of-this-clone-origin_-codes).) The code means the local target branch is ahead of, behind or diverged from its tracking branch.

Do not push the local target branch to satisfy the check; its extra commits may belong to other Missions. Choose one:

- **Run without `--push`.** Land locally, then publish through a topic branch and a pull request.
- **Use the focused pull request path the refusal prints.** It creates a branch from the mission branch, pushes that branch, and opens the pull request into the target branch.

### `merge.renormalize` is refused

```text
Reconciliation refused (fail-closed): ... git config merge.renormalize is true for the merge of <paths>; it rewrites each side before git merges it; refusing to classify a merge whose resolution git would compute with an unregistered driver
```

`consolidate` re-runs git's merge to judge a merge commit on a lane, and it refuses when this clone could make a hand resolution look like a clean merge: a `merge=` attribute from `.git/info/attributes`, an uncommitted `.gitattributes` or `core.attributesFile`, a custom merge driver, `merge.default`, or `merge.renormalize=true`. Teams that mix Windows and Unix machines often set `merge.renormalize` for line endings. Turn it off for this repository, which overrides a global or system value, then re-run:

```bash
git config --local merge.renormalize false
spec-kitty consolidate --mission <slug>
```

A `merge=union` committed on the target branch is honored (git 2.40 or newer); spec-kitty's own registered merge drivers always are. For any other refusal of this kind, remove the clone-local attribute or driver it names.

## The Run Stopped After Moving Branches

### A lane failed to merge

```text
✗ <lane>: <error>
```

A lane could not be merged into the mission branch. The run exits 1 and rolls back the branches it moved. Fix the lane branch, then run `spec-kitty consolidate --resume`. If `--resume` answers `No interrupted merge to resume.`, the run left no record; run `spec-kitty consolidate --mission <slug>` instead. To drop the run, use `--abort`.

### Reconciliation FAILED or refused

```text
Reconciliation FAILED: <divergence>
Reconciliation refused (fail-closed): <reason>
```

After landing, `consolidate` checks that the target holds exactly the approved work. When the check fails or cannot decide, the run restores the branches it moved and prints the rollback report that starts `Rollback to the pre-consolidation snapshot:`. If someone else committed on the target after the landing, that commit is kept: the target is reported `NOT restored ... moved by another actor`, and the record stays open (see [Keep a branch that cannot be restored](#keep-a-branch-that-cannot-be-restored)).

Read the divergence or reason. It names the WP, the lane and the paths. Correct the lane, then run `spec-kitty consolidate` again. If the rollback restored every branch, the run re-baselined its record, so the re-run starts from the target's current tip (see [A failed run that rolled back completely drops its baseline](#a-failed-run-that-rolled-back-completely-drops-its-baseline)). On a Mission with a coordination branch the same re-run works; clearing the record first with `spec-kitty consolidate --abort --mission <slug>` is optional (see [Coordination Missions: clearing the record before a re-run is optional](#coordination-missions-clearing-the-record-before-a-re-run-is-optional)). A run that left a branch `NOT restored` keeps its record: resolve the branch, then `--abort` or `--resume`.

- **A FAIL cannot be overridden.** Correct the content on the lane through a surviving WP.
- **Missing or contradictory attribution about a canceled WP** can be attested after you check by hand that the canceled content is absent or superseded:

  ```bash
  spec-kitty consolidate --attest-canceled-superseded WP03 --attest-reason "<what you checked>"
  ```

  The flag is repeatable, one WP per use, and `--attest-reason` is required. It never lifts a FAIL. A `--dry-run` does not apply it.

### A failed run that rolled back completely drops its baseline

```text
Rollback to the pre-consolidation snapshot:
  restored   <target>      <post> -> <pre>
  restored   <mission>     <post> -> <pre>
  unchanged  <lane>        (already at <sha>)
Rebaselined the consolidation record: nothing of this attempt remains, so the next run reads <target>'s current tip as its pre-mutation baseline instead of this attempt's. `spec-kitty consolidate --abort` clears the record.
```

Every branch the run moved is back at its pre-run commit, so nothing of that attempt is on the target. The run then drops the transaction geometry that attempt anchored — its target baseline, its pre-mutation snapshot, its restore targets and its per-attempt progress — and says so.

- **What it means.** The next run re-derives its reconciliation baseline from the target's **current** tip. Anything committed on the target since the failed attempt — your own fix for the cause, a teammate's commit, another Mission's status commit — is already landed content, not Mission content, so it is neither reported un-attributable nor rolled back over.
- **What to run.** Fix the cause. On a Mission without a coordination branch, then run `spec-kitty consolidate --mission <slug>`; `--resume` also works, and it re-derives the target baseline from the live tip. On a Mission with a coordination branch the same re-run works too (#8051); see the next section for a Mission an earlier release left refused.
- **`--abort`.** With nothing left to restore, `--abort` prints `Aborted ... state and workspace cleaned up`, clears what remains of the record and exits 0. It does not refuse; on a coordination Mission it can also tear down the coordination worktree and marker (the coordination branch is kept), and it holds the consolidation lock for that.
- **The boundary.** A rollback that leaves a branch `NOT restored` keeps the attempt's baseline and snapshot untouched, because that content is still on the target: resolve the branch, then `--abort` — or `--resume` once the branch is back at a tip the record can explain. When the kept content is yours to keep, release it as described in [Keep a branch that cannot be restored](#keep-a-branch-that-cannot-be-restored).

### Coordination Missions: clearing the record before a re-run is optional

A rebaselined record keeps one thing on a Mission with a coordination branch (`lanes_with_coord` or `coord` topology): the coordination anchor, the coordination tip from before the failed attempt. The reconciliation claim needs it.

The next plain `consolidate`, or `--resume`, picks the record up. It judges the coordination branch like a first run: only what was committed after the coordination tip it captured itself, so the rework you committed between the attempts is not judged as a late change (#8051). Clearing the record with `--abort` first is optional. The same holds when that re-run refuses before it changes anything (for example `LANE_MOVED_AFTER_APPROVAL`) and you run it again, and when it is interrupted and you `--resume` it.

Before that fix, such a re-run judged the coordination branch from the old anchor. The landing verified, but the teardown then refused over a Mission planning file the target had finalized on its side, for example:

```text
Error: coordination teardown incomplete: ... the target authors its own copy: kitty-specs/<slug>/tasks/WP01-<name>.md ... this is a spec-kitty defect, report it with this output. ... Error code: COORD_LATE_PROJECTION_REFUSED.
```

Clearing the record first is still safe, and the recovery that `OTHER_MISSION_STATUS_CHANGED` prints still includes it:

```bash
spec-kitty consolidate --abort --mission <slug>   # clears the rolled-back attempt's record; nothing is left to restore
spec-kitty consolidate --mission <slug>
```

The rollback already restored every branch, so the `--abort` restores nothing. It prints a notice that the record holds no pre-mutation snapshot (`aborting without restoring branches`, which is expected after a rebaseline), then `Aborted merge for <slug>. State and workspace cleaned up.`, and exits 0. It exits non-zero only when another consolidation holds the lock, or when the coordination worktree holds the only copy of files; that refusal names them, and you save them and run `--abort` again.

**If an earlier release already left your Mission in this refusal**, nothing is lost: the approved work is on the target, the work packages are `done`, and the coordination branch, its worktree and the lane branch are kept. The fix does not repair that state: `--resume` and a re-run still refuse the same way, and `--abort` refuses because the landing is verified (it then points at `--resume`). Do not delete the coordination branch or worktree by hand; add the refusal output to [#8051](https://github.com/spec-kitty/spec-kitty/issues/8051).

### An `un-attributable` verdict after merging a dependency branch

```text
Reconciliation FAILED: ... un-attributable ...
```

A lane that merged an external dependency branch (`git merge --no-ff <dep>`) brings that
branch's commits in as a merge's second parent. No approved work package owns them, so the
closed-world check names them as un-attributable, and the run rolls back. If those commits
really are an external dependency, declare the ref on the preview and the run:

```bash
spec-kitty consolidate --mission <slug> --dependency-ref <dependency-branch> --dry-run
spec-kitty consolidate --mission <slug> --dependency-ref <dependency-branch>
```

A declaration that names Mission work, a ref that moved since the claim, or a different set on
`--resume` is refused with a `DEPENDENCY_REF_*` code (see the
[refusal codes](../../../api/cli-commands.md#spec-kitty-consolidate-exit-codes-and-refusal-codes)).
The check cannot detect every removed work package: a raw-SHA declaration skips the branch-name guard, and a removed work package that left no recorded lane head, no lane-tip ref and no namespaced branch looks like any other dependency. If the commits are a removed or canceled work package's, do not declare them; see
[restack onto a newer dependency branch](../missions/merge-mission.md#restack-onto-a-newer-dependency-branch).

### A lane changed after its work package was approved

```text
Reconciliation refused (fail-closed) at claim time, before any change: LANE_MOVED_AFTER_APPROVAL: ...
```

`consolidate` only lands what review approved. It compares each code lane with the lane commit recorded when the WP was approved, and refuses before any branch moves. The message names the lane, the WP and the commit, and prints the commands to run.

| Code | What happened | What to do |
|---|---|---|
| `LANE_MOVED_AFTER_APPROVAL` | A commit was made on the lane after the WP was approved | Send the WP back with the printed `spec-kitty agent tasks move-task <WP> --to in_progress --mission <slug>`, have it reviewed, approve it again, then re-run `consolidate`. This also applies to a fix made after approval |
| `APPROVAL_STAMP_NOT_ON_LANE` | The lane was rewritten (amended or rebased) after approval | Same: send the WP back and approve it again |
| `APPROVAL_STAMP_MISSING` | The approval recorded no lane commit. Every approval made with a release before 4.0.0rc5 is in this state | Approve the WP again, or attest it (below) |

For `APPROVAL_STAMP_MISSING` only, you can attest that the lane as it stands is what was reviewed. Check the lane by hand first:

```bash
spec-kitty consolidate --mission <slug> --attest-approved-reviewed WP01 --attest-approved-reviewed WP02 --attest-reason "<what you checked>"
```

The attestation is recorded with your name and reason. It does not lift the other two codes, and `orchestrator-api consolidate-mission` has no attestation flag: use the CLI.

If a `--resume` is refused this way after an earlier attempt already moved the target, the message says so. Run `spec-kitty consolidate --abort` first: until then the local target holds content from the interrupted attempt.

On a lane that holds both an approved and a canceled WP, `--attest-canceled-superseded` no longer covers work done after the approval. The approved WP must be approved again as well.

The codes are defined in the [CLI reference](../../../api/cli-commands.md#spec-kitty-consolidate-exit-codes-and-refusal-codes). The attribution rules and the full verdict table are in the [status model](../../../architecture/status-model.md#commit-attribution-stamp-policy_metadatalane_head).

### A merge on an approved lane was never reviewed

```text
Reconciliation refused (fail-closed) at claim time, before any change: RESOLUTION_MERGE_UNREVIEWED: lane <id> (<WP>): merge <sha> carries its own content on <n> path(s) (e.g. '<path>') and no review approval of the lane reaches it.
```

A merge commit on an approved lane resolved something itself (typically a conflict you resolved by hand), and no review approval of that lane came after it. A conflict resolution is new content, so it must be reviewed. Nothing moved. Run the commands the refusal prints:

```bash
spec-kitty agent tasks move-task <WP> --to in_progress --mission <slug>
```

A work package that is already done needs `--force --note "<why>"` on that command. Resolve the conflict if needed: to bring a sibling lane in at its approval stamp, run `spec-kitty agent action implement <WP> --mission <slug> --incorporate <lane> --agent <agent>`, which stops on a conflict with exit code 3 and leaves the merge for you to resolve and commit in the checkout it names. Then move the work package to `for_review`, have an independent reviewer approve it again (the new approval must reach the merge), and re-run `spec-kitty consolidate --mission <slug>`. No attestation lifts this code. A merge made inside a canceled work package's window stays refused after a new approval: rebuild the lane without it.

### Two approved lanes conflict (stale lane)

When a sibling lane consolidated ahead of it changed the same lines, `consolidate` stops, names the sibling lane and the auto-rebase halt reason, and prints a re-review route, one command per line: reopen the work package (`move-task <WP> --to planned --review-feedback-file <file>`), re-enter it with `spec-kitty agent action implement <WP> --mission <slug> --agent <agent>`, incorporate each sibling with `spec-kitty agent action implement <WP> --mission <slug> --incorporate <lane> --agent <agent>`, resolve and commit, `move-task <WP> --to for_review`, an independent approval, then `consolidate`. Run them as printed, filling in `<agent>` and `<file>`; never `git merge` the sibling lane's branch by hand: that merges the sibling's live tip, not its approval stamp, and the run refuses it as `RESOLUTION_MERGE_UNREVIEWED` until an independent approval reaches the merge.

**A lane that depends on the sibling it must incorporate** (tracked by [#7880](https://github.com/spec-kitty/spec-kitty/issues/7880)): the first `implement` re-entry merges the dependency lane's current tip before any `--incorporate` and refuses with `DEPENDENCY_LANE_MERGE_CONFLICT`, asking for a manual merge. Follow that message (merge the dependency lane's branch in the lane checkout, resolve, commit), then continue with the rest of the printed route. The independent re-approval must cover that merge too.

### A branch moved without a record

```text
Error: Refusing to continue this consolidation: the merge record cannot explain where these branches are now (neither their restore target nor a tip this consolidation recorded or provably wrote):
  <branch>: restore target <sha>, live <sha>
Nothing was changed and the merge record is kept. To continue:
...
Error code: UNEXPLAINED_BRANCH_MOVE.
```

A re-run or `--resume` found a branch of an unfinished consolidation at a commit the merge record cannot account for. Typical causes: the earlier run was killed right after it moved the branch and before it recorded the move, or someone committed on the branch while the record was still open. The command stops before it moves anything, exits 1 and keeps the record. Running it again gives the same answer.

1. Inspect the commits the message names: `git log <restore-target>..<live>`.
2. If these commits should not stay, move the branch yourself; spec-kitty never moves a commit it cannot prove is its own.
3. To keep them, release the branch and clear the record: `spec-kitty consolidate --abort --release-branch <branch> --release-reason "<why>"` (see [Keep a branch that cannot be restored](#keep-a-branch-that-cannot-be-restored)). A release keeps every commit the `git log` listed on the branch, including any change of this consolidation that was never verified; the next consolidation still verifies them, and refuses with `APPROVED_CONTENT_MISSING` if one dropped approved code. Then start the consolidation again.

A resume whose landing was already verified, with the target still at that commit, is not refused; it finishes the cleanup.

Known cases that refuse this way, even though nobody else touched the branch:

- The run was killed right after a commit it makes without first saving where it moves the branch: the mission-number bake commit in the repository root checkout, or a plain status commit on the target.
- You ran `git pull` (or committed) on the target after a hard kill, before re-running or aborting.

Not covered yet: `orchestrator-api`'s planning-closeout path reports this refusal as `PREFLIGHT_FAILED` without the code, and `spec-kitty consolidate --dry-run` does not predict it.

### Exit code 75: the landing stands

Exit code 75 with `Error code: COORD_MOVED_AFTER_LANDING.` means the landing is verified, but a commit reached the coordination branch (or the mission branch) before it could be deleted. The branch is kept and nothing is rolled back. For a coordination branch, review the late commits with the `git log` command in the message, then run `spec-kitty consolidate --resume`.

See [Exit code 75](recover-from-interrupted-merge.md#exit-code-75-the-landing-stands-the-cleanup-did-not-finish) for the mission-branch variant.

## See Also

- [How to Merge a Mission](../missions/merge-mission.md): the normal consolidation flow
- [Accept and Merge](../missions/accept-and-merge.md): validation before consolidation
- [Handle Dependencies](../missions/handle-dependencies.md): WP dependency management
- [CLI reference: exit codes and refusal codes](../../../api/cli-commands.md#spec-kitty-consolidate-exit-codes-and-refusal-codes)
- [Git workflow](../../../architecture/git-workflow.md#4-consolidated): what each consolidation step does
