"""Refuse-before-destroy guard primitive (mission #4752/#4753, WP01).

Merge and worktree cleanup previously forked roughly a dozen independent
dirty-worktree predicates across the codebase (the grounding squad found
~9). Each was a fresh chance to under-detect local state and let a
destructive git command (``reset --hard``, ``worktree remove --force``,
``merge --abort``) silently destroy uncommitted operator work. This module
is the ONE shared, git-plumbing-pure chokepoint (INV-3 / FR-007 / NFR-006):
every live destroy site routes through :func:`guarded_worktree_remove` (or
the narrower :func:`assert_checkout_on_target` /
:func:`assert_worktree_clean` assertions) instead of hand-rolling another
dirty check.

git-plumbing purity (C-005): this module imports **zero** ``specify_cli``
application modules or ``coordination.*`` — only its git-plumbing sibling
:mod:`specify_cli.git.ref_advance` and :mod:`specify_cli.git.worktree_listing`
(same layer, relative imports) and the
standard library. Disposability is decided from a caller-supplied CONTEXT
(``coordination.coherence.ResidueContext``, structurally a
:class:`ref_advance.ResidueClassifier`): the caller says which checkout and
Mission it is destroying, and the guard asks the context whether each dirty
path is regenerable residue (#5965 / #5966). This module
never imports the classifier itself (#1878 / #2795 / FR-012).

:class:`DestructiveOpRefused` is a NEW, distinct typed refusal. It must
never be conflated with
:class:`specify_cli.git.commit_helpers.SafeCommitHeadMismatch`, which has
several downstream catchers whose semantics this mission does not touch
(C-002).
"""

from __future__ import annotations

import re
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from kernel.git import GitCommandError, GitPath, changed_paths, status_entries
from kernel.git.remote import configured_remotes, tracking_ref
from kernel.paths import is_windows

from . import ref_advance
from .ref_advance import ResidueClassifier
from .worktree_listing import worktree_entries

MERGE_UNSAFE_PRIMARY_OFF_TARGET = "MERGE_UNSAFE_PRIMARY_OFF_TARGET"
MERGE_UNSAFE_PRIMARY_DIRTY = "MERGE_UNSAFE_PRIMARY_DIRTY"
MERGE_UNSAFE_WORKTREE_DIRTY = "MERGE_UNSAFE_WORKTREE_DIRTY"
DESTRUCTIVE_OP_ONLY_COPY = "DESTRUCTIVE_OP_ONLY_COPY"
BRANCH_HAS_UNIQUE_COMMITS = "BRANCH_HAS_UNIQUE_COMMITS"
WORKTREE_REMOVE_REFUSED_BY_GIT = "WORKTREE_REMOVE_REFUSED_BY_GIT"
"""``git worktree remove`` (no ``--force``) itself refused, e.g. a locked worktree; nothing was removed."""
WORKTREE_PARTIALLY_REMOVED = "WORKTREE_PARTIALLY_REMOVED"
"""``git worktree remove`` (no ``--force``) failed after it unregistered the worktree; a husk directory is left."""
BRANCH_TIP_MOVED = "BRANCH_TIP_MOVED"
"""The branch no longer holds the tip the caller approved; nothing was deleted (compare-and-swap refusal)."""
BRANCH_CHECKED_OUT = "BRANCH_CHECKED_OUT"
"""A worktree has the branch checked out, so deleting its ref would orphan that checkout; nothing was deleted."""
BRANCH_DELETE_REFUSED_BY_GIT = "BRANCH_DELETE_REFUSED_BY_GIT"
"""``git update-ref --no-deref -d`` refused the compare-and-swap delete for another reason; nothing was deleted."""

FORCE_RECREATE_INTENT = "force_recreate"
"""``operator_intent`` of ``mission create --force-recreate``: the operator asked for the branch to be discarded."""

DISCARD_INTENT = "discard"
"""``operator_intent`` of ``mission close --discard``: the operator explicitly abandoned the Mission.

A Mission's own branch can hold real work: on a protected single_branch Mission the
minted mission branch carries ALL of its implementation commits, and after an
interrupted ``consolidate`` the mission/coordination branch carries already-merged
lane code whose lane branches are deleted just before it. The unique-commit check
(FR-009) would refuse the one operation whose purpose is to drop that work, so this
intent skips it, on purpose and only after the discard has shown the operator the
commits that exist nowhere else. The tip of such a branch is kept as
``refs/spec-kitty/discarded/<branch>`` so the deletion can be undone with
``git branch <branch> refs/spec-kitty/discarded/<branch>``. The intent is accepted
only for the operator-explicit discard of a Mission's *own* branch; lane branches and
every other caller keep the full guard (a routing gate pins the exact callers allowed
to pass it)."""

LANDED_INTENT = "landed"
"""``operator_intent`` of the landed-worktree prune: the branch's work already landed on the target.

The guard is git-plumbing pure and does NOT verify absorption itself: the one
caller allowed to pass this intent, ``workspace/landed_worktrees.py::prune_landed``,
proves the branch's content is on the target first (a routing gate pins that
caller). A squash landing leaves the branch's own commits on no other ref, so the
unique-commit check (FR-009) would refuse; this intent skips it, but, exactly like
:data:`DISCARD_INTENT`, a branch holding commits found nowhere else first has its
tip recorded as ``refs/spec-kitty/discarded/<branch>`` (the deletion is refused,
nothing deleted, when that record cannot be written), so it stays recoverable with
``git branch <branch> refs/spec-kitty/discarded/<branch>``."""

DISCARDED_REF_PREFIX = "refs/spec-kitty/discarded/"
"""Namespace of the hidden, never-pushed refs that keep the tip of a branch deleted with :data:`DISCARD_INTENT` or :data:`LANDED_INTENT`.

Only ``refs/spec-kitty/lane-tip/`` and ``refs/spec-kitty/wp-base/`` are enumerated elsewhere, each by its own
prefix, so this sibling namespace is invisible to them."""

_OPERATOR_INTENTS: tuple[str | None, ...] = (None, FORCE_RECREATE_INTENT, DISCARD_INTENT, LANDED_INTENT)

PER_WORKTREE_REF_NAMESPACES: tuple[str, ...] = ("refs/worktree/", "refs/bisect/", "refs/rewritten/")
"""The ref namespaces git keeps per worktree (``git help worktree``): ``git worktree remove`` deletes them
with the worktree, and a commit only they held is then unreachable and ``git gc`` deletes it (#7302 item 2)."""

WORKTREE_REF_DISCARDED_PREFIX = f"{DISCARDED_REF_PREFIX}worktree-ref/"
"""Where a removal records a commit that only the removed worktree's own refs held (one ref per commit)."""


@dataclass(frozen=True)
class KeptWorktreeRef:
    """A commit only a removed worktree's own ref held, kept under :data:`WORKTREE_REF_DISCARDED_PREFIX` first (#7302 item 2)."""

    ref: str
    sha: str
    kept_ref: str

    @property
    def restore(self) -> str:
        """The command that puts the commit back on a branch, runnable as printed in the repository."""
        return shell_command("git", "branch", f"kitty-kept-{self.sha[:12]}", self.kept_ref)

    def line(self) -> str:
        return f"Kept commit {self.sha[:12]}, which only {self.ref} in the removed worktree held, under {self.kept_ref}; restore it with `{self.restore}`."


_RESUME_NOTE = "then resume the operation (e.g. `spec-kitty consolidate --resume`)"


class DestructiveOpRefused(Exception):
    """Pre-mutation refusal to run a destructive git operation.

    Raised BEFORE any destructive command (``reset --hard``,
    ``worktree remove --force``, ``merge --abort``) runs — the refusal
    itself is the invariant (NFR-001): on raise, nothing has mutated and the
    repository is byte-identical to before the call.

    Modeled on :class:`specify_cli.git.ref_advance.RefAdvanceDirtyWorktreeError`
    (``error_code`` + human message + remediation), but kept as a fully
    separate exception type — see the module docstring's C-002 note.
    """

    def __init__(
        self,
        *,
        error_code: str,
        remediation: str,
        worktree_path: Path | None = None,
        current_branch: str | None = None,
        expected_branch: str | None = None,
        dirty_entries: list[str] | None = None,
    ) -> None:
        self.error_code = error_code
        self.worktree_path = worktree_path
        self.current_branch = current_branch
        self.expected_branch = expected_branch
        self.dirty_entries = list(dirty_entries) if dirty_entries else []
        self.remediation = remediation
        super().__init__(self._build_message())

    def _build_message(self) -> str:
        lines = [f"Refusing destructive operation ({self.error_code})."]
        if self.worktree_path is not None:
            lines.append(f"  Worktree: {self.worktree_path}")
        if self.current_branch is not None or self.expected_branch is not None:
            lines.append(f"  Branch: currently on {self.current_branch!r}, expected {self.expected_branch!r}.")
        if self.dirty_entries:
            entries = ref_advance.format_entry_lines(self.dirty_entries)
            lines.append(f"  Dirty entries:\n{entries}")
        lines.append(f"  Remediation: {self.remediation}")
        return "\n".join(lines)


class RemoveOutcome(StrEnum):
    """Result bucket for :func:`guarded_worktree_remove` (contract: RemoveResult)."""

    REMOVED = "removed"
    RETAINED_DIRTY = "retained_dirty"


@dataclass(frozen=True)
class RemoveResult:
    """Outcome of a :func:`guarded_worktree_remove` call."""

    outcome: RemoveOutcome
    worktree_path: Path
    #: #7302 item 2: commits only the removed worktree's own refs held, kept before it went.
    kept_worktree_refs: tuple[KeptWorktreeRef, ...] = ()


def _run_git(
    cwd: Path,
    args: list[str],
    *,
    env: dict[str, str] | None = None,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        env=env,
        input=stdin,
    )


def _current_branch(repo_root: Path, env: dict[str, str] | None) -> str:
    """Reuse the rev-parse logic of ``merge/preflight._enforce_planning_artifact_target_branch``.

    Mirrored rather than imported: that function lives in
    ``specify_cli.consolidation.preflight`` (the application layer, not git
    plumbing) and this module must not import it (C-005).
    """
    result = _run_git(repo_root, ["rev-parse", "--abbrev-ref", "HEAD"], env=env)
    return result.stdout.strip() if result.returncode == 0 else ""


def assert_checkout_on_target(
    repo_root: Path,
    expected_branch: str,
    *,
    env: dict[str, str] | None = None,
) -> None:
    """Raise :class:`DestructiveOpRefused` when ``HEAD`` is off ``expected_branch``.

    No side effects; safe to call speculatively before any mutation.
    """
    current = _current_branch(repo_root, env)
    if current == expected_branch:
        return
    raise DestructiveOpRefused(
        error_code=MERGE_UNSAFE_PRIMARY_OFF_TARGET,
        worktree_path=repo_root,
        current_branch=current or None,
        expected_branch=expected_branch,
        remediation=(f"Checkout {expected_branch!r} in {repo_root} before retrying ({_RESUME_NOTE})."),
    )


def assert_worktree_clean(
    worktree: Path,
    *,
    new_sha: str | None = None,
    context: ResidueClassifier,
    env: dict[str, str] | None = None,
    error_code: str = MERGE_UNSAFE_WORKTREE_DIRTY,
    treat_untracked_as_dirty: bool = False,
) -> None:
    """Raise :class:`DestructiveOpRefused` when ``worktree`` holds local state.

    Delegates to :func:`ref_advance._dirty_entries` (residue-aware,
    ``--ignored``, tree-obstruction, meta-lock exemption) with the injected
    ``context`` classifier — this module introduces no new, parallel
    dirty predicate (INV-3).

    ``new_sha`` is optional: when supplied, an untracked/ignored path that
    would be clobbered by resetting to ``new_sha`` is also treated as dirty
    (mirrors ``advance_branch_ref``'s obstruction check). When omitted, only
    tracked local changes (net of the injected residue exemption) count.

    ``error_code`` lets the caller pick the refusal vocabulary for its site:
    the default is the lane/coord ``MERGE_UNSAFE_WORKTREE_DIRTY``; the
    merge preflight passes ``MERGE_UNSAFE_PRIMARY_DIRTY`` when guarding the
    primary checkout (US1 AC2 / FR-002). The refusal semantics are identical;
    only the operator-facing code differs.

    ``context`` is required (the guard decides disposability from the checkout
    role, #5965 / #5966), so a missing context can never default to a
    destructive answer. It is applied to ``worktree`` as-is: the caller names
    the role of the checkout it guards.

    ``treat_untracked_as_dirty`` (#4753 Finding A): forwarded to
    :func:`ref_advance._dirty_entries` unchanged — see that function's
    docstring. Pass ``True`` for a worktree this call is guarding ahead of a
    ``git worktree remove --force`` (an untracked-only operator file there is
    destroyed by the removal, unlike a ``reset --hard``'s obstruction-only
    exposure). Defaults to ``False``.
    """
    target_paths: frozenset[GitPath] = ref_advance._target_tree_paths(worktree, new_sha, env) if new_sha else frozenset()
    dirty = ref_advance._dirty_entries(
        worktree,
        env,
        new_sha=new_sha or "HEAD",
        target_paths=target_paths,
        is_disposable=context.is_disposable,
        treat_untracked_as_dirty=treat_untracked_as_dirty,
    )
    if not dirty:
        return
    raise DestructiveOpRefused(
        error_code=error_code,
        worktree_path=worktree,
        dirty_entries=dirty,
        remediation=(f"Commit, stash, or revert the local changes in {worktree}, {_RESUME_NOTE}."),
    )


def _repo_root_for_worktree(worktree: Path, env: dict[str, str] | None) -> Path:
    """Resolve the primary repository root from a linked worktree.

    ``git worktree remove`` must run against the shared repository, not
    inside the worktree being removed. ``--git-common-dir`` resolves to the
    primary repo's ``.git`` directory from any linked worktree.
    """
    result = _run_git(
        worktree,
        ["rev-parse", "--path-format=absolute", "--git-common-dir"],
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Could not resolve the repository root for worktree {worktree}: {result.stderr.strip() or result.stdout.strip()}")
    return Path(result.stdout.strip()).parent


def _per_worktree_refs(worktree: Path, env: dict[str, str] | None, *, git_dir: Path | None = None) -> list[tuple[str, str]]:
    """``(ref, commit)`` for every per-worktree ref of ``worktree`` naming a commit; raises when git cannot list them.

    ``git_dir`` reads them from a worktree's admin directory (``.git/worktrees/<id>``) instead, for a
    registration whose directory is already gone; ``worktree`` is then any directory of the repository.
    """
    args = ["for-each-ref", "--format=%(refname)%00%(objectname)%00%(*objectname)", *PER_WORKTREE_REF_NAMESPACES]
    listed = _run_git(worktree, [f"--git-dir={git_dir}", *args] if git_dir is not None else args, env=env)
    if listed.returncode != 0:
        raise DestructiveOpRefused(
            error_code=DESTRUCTIVE_OP_ONLY_COPY,
            worktree_path=worktree,
            remediation=f"Could not list the worktree's own refs ({listed.stderr.strip()}); nothing was removed.",
        )
    refs: list[tuple[str, str]] = []
    for line in listed.stdout.splitlines():
        name, obj, peeled = (line.split("\0") + ["", ""])[:3]
        if name.startswith(PER_WORKTREE_REF_NAMESPACES):
            refs.append((name, peeled or obj))
    return refs


def keep_per_worktree_only_commits(
    worktree: Path, *, env: dict[str, str] | None = None, git_dir: Path | None = None, repo_root: Path | None = None
) -> tuple[KeptWorktreeRef, ...]:
    """Record every commit only ``worktree``'s own refs hold, before the worktree goes (#7302 item 2).

    ``git worktree remove`` deletes the worktree's ``refs/worktree/*``, ``refs/bisect/*`` and
    ``refs/rewritten/*`` with it; a commit no local branch, tag or ``refs/spec-kitty/*`` ref reaches
    is then gone at the next ``git gc``. Each such ref's commit is kept under
    ``refs/spec-kitty/discarded/worktree-ref/<sha>`` (create-only), the same way a detached tip and a
    reflog-only commit are kept (O4). Nothing is refused: the removal completes and loses nothing.
    When a record cannot be written (or the refs cannot be listed) :class:`DestructiveOpRefused`
    (``DESTRUCTIVE_OP_ONLY_COPY``) is raised and the caller must remove nothing. ``git_dir`` and
    ``repo_root`` read a vanished worktree's refs from its admin directory (:func:`guarded_worktree_prune`).
    """
    repo_root = repo_root if repo_root is not None else _repo_root_for_worktree(worktree, env)
    kept: list[KeptWorktreeRef] = []
    for ref, sha in _per_worktree_refs(worktree if git_dir is None else repo_root, env, git_dir=git_dir):
        is_commit = _run_git(repo_root, ["cat-file", "-e", f"{sha}^{{commit}}"], env=env).returncode == 0
        if not is_commit:
            continue
        held_elsewhere = _run_git(repo_root, ["rev-list", "--max-count=1", sha, "--not", *_LOCAL_KEEPING_REFS], env=env)
        if held_elsewhere.returncode == 0 and not held_elsewhere.stdout.strip():
            continue
        kept_ref = f"{WORKTREE_REF_DISCARDED_PREFIX}{sha}"
        if not _keep_discarded_tip(repo_root, kept_ref, sha, env):
            raise DestructiveOpRefused(
                error_code=DESTRUCTIVE_OP_ONLY_COPY,
                worktree_path=worktree,
                remediation=f"Could not record commit {sha[:12]}, which only {ref} holds, under {WORKTREE_REF_DISCARDED_PREFIX}; nothing was removed.",
            )
        kept.append(KeptWorktreeRef(ref=ref, sha=sha, kept_ref=kept_ref))
    return tuple(kept)


def _remove_worktree(worktree: Path, env: dict[str, str] | None, *, force: bool) -> None:
    """Run ``git worktree remove`` from the shared repository; ``--force`` only when ``force`` is set.

    Without ``--force`` git refuses a locked worktree (and any it still finds
    dirty); that refusal is a :class:`DestructiveOpRefused` with
    :data:`WORKTREE_REMOVE_REFUSED_BY_GIT` so a caller can report it per
    worktree. git can also fail part-way (a file it cannot delete) after it
    already unregistered the worktree: that is
    :data:`WORKTREE_PARTIALLY_REMOVED`, the leftover directory being a husk.
    Ignored files (e.g. ``.venv/``) are removed either way.
    """
    repo_root = _repo_root_for_worktree(worktree, env)
    if force:
        result = _run_git(repo_root, ["worktree", "remove", "--force", "--", str(worktree)], env=env)
        if result.returncode != 0:
            raise RuntimeError(f"git worktree remove --force failed for {worktree}: {result.stderr.strip() or result.stdout.strip()}")
        return
    result = _run_git(repo_root, ["worktree", "remove", "--", str(worktree)], env=env)
    if result.returncode != 0:
        reason = result.stderr.strip() or result.stdout.strip() or f"git exited {result.returncode}"
        if not _still_registered(repo_root, worktree, env):
            raise DestructiveOpRefused(
                error_code=WORKTREE_PARTIALLY_REMOVED,
                worktree_path=worktree,
                dirty_entries=reason.splitlines(),
                remediation=f"git unregistered {worktree} but could not delete all of it; clear what is left with `spec-kitty doctor workspaces --fix`.",
            )
        raise DestructiveOpRefused(
            error_code=WORKTREE_REMOVE_REFUSED_BY_GIT,
            worktree_path=worktree,
            dirty_entries=reason.splitlines(),
            remediation=f"git refused to remove {worktree} (it is locked or holds local state); nothing was removed.",
        )


def _still_registered(repo_root: Path, worktree: Path, env: dict[str, str] | None) -> bool:
    """``True`` when ``worktree`` is still registered (or the list cannot be read: assume nothing changed)."""
    try:
        entries = worktree_entries(repo_root, env=env)
    except GitCommandError:
        return True
    target = worktree.resolve(strict=False)
    return any(entry.path.resolve(strict=False) == target for entry in entries)


def guarded_worktree_remove(
    worktree: Path,
    *,
    retain: bool,
    context: ResidueClassifier,
    env: dict[str, str] | None = None,
    force: bool = True,
) -> RemoveResult:
    """The shared removal chokepoint every live destroy site routes through.

    Runs :func:`assert_worktree_clean` unless ``retain`` is ``True``; on a
    clean worktree it performs the inline ``git worktree remove --force``;
    when ``retain`` is set and the worktree is dirty it KEEPS the worktree
    (no removal) and reports ``retained_dirty`` instead of raising. This is
    NOT ``core/vcs/git.py``'s ``remove_workspace`` (dead code, zero
    production callers) — it is the new single authority.

    Both dirty scans pass ``treat_untracked_as_dirty=True`` (#4753 Finding A):
    a removal — either branch — deletes the whole worktree directory tree, so
    an untracked-only operator file (never flagged by the obstruction-only
    default, which is correct only for a ``reset --hard``) must still be
    detected before it is destroyed.

    ``force`` (default ``True``, every existing caller) runs
    ``git worktree remove --force``. With ``force=False`` the same clean proof
    runs and then a plain ``git worktree remove`` (never ``--force``): git
    itself refuses a locked worktree, raised as :class:`DestructiveOpRefused`
    with :data:`WORKTREE_REMOVE_REFUSED_BY_GIT` (in either ``retain`` mode).
    """
    if not retain:
        assert_worktree_clean(
            worktree,
            context=context,
            env=env,
            treat_untracked_as_dirty=True,
        )
        kept = keep_per_worktree_only_commits(worktree, env=env)
        _remove_worktree(worktree, env, force=force)
        return RemoveResult(outcome=RemoveOutcome.REMOVED, worktree_path=worktree, kept_worktree_refs=kept)

    dirty = ref_advance._dirty_entries(
        worktree,
        env,
        new_sha="HEAD",
        target_paths=frozenset(),
        is_disposable=context.is_disposable,
        treat_untracked_as_dirty=True,
    )
    if dirty:
        return RemoveResult(outcome=RemoveOutcome.RETAINED_DIRTY, worktree_path=worktree)

    kept = keep_per_worktree_only_commits(worktree, env=env)
    _remove_worktree(worktree, env, force=force)
    return RemoveResult(outcome=RemoveOutcome.REMOVED, worktree_path=worktree, kept_worktree_refs=kept)


def _git_ok(cwd: Path, args: list[str], env: dict[str, str] | None) -> str:
    result = _run_git(cwd, args, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {cwd}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout


def guarded_reset_hard(
    worktree: Path,
    target: str,
    *,
    context: ResidueClassifier,
    env: dict[str, str] | None = None,
) -> None:
    """``git reset --hard <target>`` in ``worktree``, refusing first when it would destroy the only copy.

    Tracked changes and any untracked path ``target`` would overwrite count as
    local state unless ``context`` proves them disposable. Nothing is mutated
    on refusal.
    """
    assert_worktree_clean(worktree, new_sha=target, context=context, env=env)
    _git_ok(worktree, ["reset", "--hard", target], env)


def _merge_owned_paths(worktree: Path, env: dict[str, str] | None) -> frozenset[str]:
    """Paths an in-progress merge itself touched (auto-merged or conflicted): ``merge --abort`` regenerates them."""
    if _run_git(worktree, ["rev-parse", "-q", "--verify", "MERGE_HEAD"], env=env).returncode != 0:
        return frozenset()
    base = _run_git(worktree, ["merge-base", "HEAD", "MERGE_HEAD"], env=env)
    if base.returncode != 0:
        return frozenset()
    try:
        changed = changed_paths(worktree, base.stdout.strip(), "MERGE_HEAD", env=env)
    except GitCommandError:
        return frozenset()
    return frozenset(path.as_posix() for path in changed)


def _stage_blob(worktree: Path, stage: int, path: str, env: dict[str, str] | None) -> bytes | None:
    """The bytes of ``path`` at index ``stage`` (1 base, 2 ours, 3 theirs), or ``None`` when that stage is absent."""
    result = subprocess.run(["git", "show", f":{stage}:{path}"], cwd=str(worktree), capture_output=True, check=False, env=env)
    return result.stdout if result.returncode == 0 else None


def _strip_conflict_markers(data: bytes) -> bytes:
    """``data`` without conflict-marker lines and without a diff3 base section.

    Marker labels and the conflict style differ between ``git merge`` and
    ``git merge-file`` (and with the operator's ``merge.conflictStyle``); the
    ours/theirs content between the markers does not.
    """
    kept: list[bytes] = []
    in_base = False
    for line in data.split(b"\n"):
        if line.startswith(b"|||||||"):
            in_base = True
        elif line.startswith(b"======="):
            in_base = False
        elif not in_base and not line.startswith((b"<<<<<<<", b">>>>>>>")):
            kept.append(line)
    return b"\n".join(kept)


def _git_conflict_result(worktree: Path, path: str, env: dict[str, str] | None) -> bytes | None:
    """The file as ``git merge`` leaves it for an unmerged ``path`` (markers included), or ``None`` when git cannot say."""
    ours, theirs = _stage_blob(worktree, 2, path, env), _stage_blob(worktree, 3, path, env)
    if ours is None or theirs is None:
        return ours if theirs is None else theirs
    base = _stage_blob(worktree, 1, path, env) or b""
    with tempfile.TemporaryDirectory() as scratch:
        files = [Path(scratch) / name for name in ("ours", "base", "theirs")]
        for file, blob in zip(files, (ours, base, theirs), strict=True):
            file.write_bytes(blob)
        merged = subprocess.run(["git", "merge-file", "-p", *(str(file) for file in files)], capture_output=True, check=False)
    return merged.stdout if merged.returncode >= 0 and merged.returncode < 128 else None


def _edited_conflicts(worktree: Path, env: dict[str, str] | None) -> list[str]:
    """Display lines for unmerged paths whose working-tree file differs from git's own conflict result (an operator edit)."""
    edited: list[str] = []
    for entry in status_entries(worktree, env=env):
        if not entry.is_conflicted:
            continue
        rel = str(entry.path)
        expected = _git_conflict_result(worktree, rel, env)
        file = worktree / rel
        actual = file.read_bytes() if file.is_file() else None
        if expected is None or actual is None or _strip_conflict_markers(actual) != _strip_conflict_markers(expected):
            edited.append(f"{entry.display()} (conflict resolution edited in the working tree)")
    return edited


def guarded_merge_abort(
    worktree: Path,
    *,
    context: ResidueClassifier,
    env: dict[str, str] | None = None,
) -> None:
    """``git merge --abort`` in ``worktree``, refusing when it would discard an operator's own edit.

    The merge's own results are regenerable and exempt: a cleanly merged path
    outright, a conflicted path only while its working-tree file still equals
    what git left (an operator's half-done resolution of it is refused). Every
    other local change is judged by ``context``.
    """
    merge_paths = _merge_owned_paths(worktree, env)
    dirty = ref_advance._dirty_entries(
        worktree,
        env,
        new_sha="HEAD",
        target_paths=frozenset(),
        is_disposable=lambda path: path in merge_paths or context.is_disposable(path),
    )
    dirty = [*dirty, *_edited_conflicts(worktree, env)]
    if dirty:
        raise DestructiveOpRefused(
            error_code=DESTRUCTIVE_OP_ONLY_COPY,
            worktree_path=worktree,
            dirty_entries=dirty,
            remediation=f"Commit, stash, or move the local changes in {worktree}, {_RESUME_NOTE}.",
        )
    _git_ok(worktree, ["merge", "--abort"], env)


def _prunable_paths_on_disk(repo_root: Path, env: dict[str, str] | None) -> list[str]:
    """Registered worktrees git marks prunable whose directory nevertheless exists."""
    return [str(entry.path) for entry in worktree_entries(repo_root, env=env) if entry.prunable and entry.path.exists()]


def _vanished_worktree_admin_dirs(repo_root: Path, env: dict[str, str] | None) -> list[Path]:
    """The admin directories (``<common dir>/worktrees/<id>``) of registrations whose worktree directory is gone."""
    common = _run_git(repo_root, ["rev-parse", "--path-format=absolute", "--git-common-dir"], env=env)
    if common.returncode != 0:
        raise RuntimeError(f"Could not resolve the common git directory of {repo_root}: {common.stderr.strip()}")
    admin_root = Path(common.stdout.strip()) / "worktrees"
    vanished: list[Path] = []
    for admin in sorted(admin_root.iterdir()) if admin_root.is_dir() else []:
        gitdir = admin / "gitdir"
        try:
            checkout = Path(gitdir.read_text(encoding="utf-8").strip()).parent
        except OSError:
            continue  # no gitdir file: git prunes it as broken, and it has no worktree to read refs through
        if not checkout.exists():
            vanished.append(admin)
    return vanished


def guarded_worktree_prune(repo_root: Path, *, env: dict[str, str] | None = None) -> tuple[KeptWorktreeRef, ...]:
    """``git worktree prune``, refusing when a registration it would drop still has a directory on disk.

    #7302 item 2: the prune deletes a vanished worktree's admin directory, and with it that
    worktree's own refs (``refs/worktree/*``, ``refs/bisect/*``, ``refs/rewritten/*``). A commit
    only they held is first kept under ``refs/spec-kitty/discarded/worktree-ref/<sha>``, read from
    the admin directory; the kept records are returned for the caller to print. A record that cannot
    be written refuses the prune (:class:`DestructiveOpRefused`), nothing pruned.
    """
    present = _prunable_paths_on_disk(repo_root, env)
    if present:
        raise DestructiveOpRefused(
            error_code=DESTRUCTIVE_OP_ONLY_COPY,
            worktree_path=repo_root,
            dirty_entries=present,
            remediation="These registered worktrees still exist on disk; move or remove them deliberately, then re-run.",
        )
    kept = tuple(
        record
        for admin in _vanished_worktree_admin_dirs(repo_root, env)
        for record in keep_per_worktree_only_commits(repo_root, env=env, git_dir=admin, repo_root=repo_root)
    )
    _git_ok(repo_root, ["worktree", "prune"], env)
    return kept


_ALL_REF_NAMESPACES: tuple[str, ...] = ("refs/heads", "refs/remotes", "refs/tags")
"""Every ref that counts as "another ref" for the unique-commit check (FR-009)."""

_LOCAL_REF_NAMESPACES: tuple[str, ...] = ("refs/heads", "refs/tags")
"""The refs that count under :data:`LANDED_INTENT`: remote-tracking refs are left out.

A remote-tracking ref is a cache of the remote, read without a fetch: a stale
``refs/remotes/origin/main`` can still reach a commit that was since rewritten
off the remote, so it cannot vouch that a landed branch's commits exist
somewhere else. Under that intent a tip reached only by ``refs/remotes/*`` is
recorded before the delete."""


def _unique_commits(
    repo_root: Path,
    branch: str,
    extra_not: list[str],
    env: dict[str, str] | None,
    *,
    ignoring: Sequence[str] = (),
    namespaces: Sequence[str] = _ALL_REF_NAMESPACES,
) -> list[str]:
    """Commits on ``branch`` that no other ref in ``namespaces`` (and none of ``extra_not``) reaches.

    ``namespaces`` defaults to local refs, remote refs and tags.
    ``ignoring`` names local branches that do not count as "another ref" (the
    branches the caller is about to delete together with ``branch``).
    """
    own_ref = f"refs/heads/{branch}"
    skipped = {own_ref, *(f"refs/heads/{name}" for name in ignoring)}
    refs = _git_ok(repo_root, ["for-each-ref", "--format=%(refname) %(objectname)", *namespaces], env)
    others = [line.split(" ")[1] for line in refs.splitlines() if line and line.split(" ")[0] not in skipped]
    negated = "".join(f"^{rev}\n" for rev in [*others, *extra_not])
    result = _run_git(repo_root, ["rev-list", own_ref, "--stdin"], env=env, stdin=negated)
    if result.returncode != 0:
        raise RuntimeError(f"git rev-list failed in {repo_root}: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.split()


def branch_tip(repo_root: Path, branch: str, *, env: dict[str, str] | None = None) -> str | None:
    """The full tip SHA of local ``branch``, or ``None`` when it does not exist."""
    result = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}"], env=env)
    return result.stdout.strip() if result.returncode == 0 else None


def branch_only_commits(
    repo_root: Path,
    branch: str,
    *,
    ignoring: Sequence[str] = (),
    env: dict[str, str] | None = None,
) -> list[str]:
    """Commits on local ``branch`` that exist on no other ref once the ``ignoring`` branches are gone.

    The same count :func:`guarded_branch_delete` refuses on (FR-009), exposed
    read-only so a caller can show what a deletion would lose before it asks
    the operator to confirm. A missing branch has none.
    """
    if _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], env=env).returncode != 0:
        return []
    return _unique_commits(repo_root, branch, [], env, ignoring=ignoring)


def guarded_branch_delete(
    repo_root: Path,
    branch: str,
    *,
    creation_base: str | None,
    operator_intent: str | None = None,
    expected_tip: str | None = None,
    env: dict[str, str] | None = None,
) -> str | None:
    """Delete ``branch``, refused while it holds commits that exist nowhere else (FR-009).

    Deletion is allowed when the branch has no commit beyond ``creation_base``
    or every commit is reachable from another ref. A branch that does not exist
    is a no-op.

    ``operator_intent`` names the three explicit requests that skip the
    unique-commit check: :data:`FORCE_RECREATE_INTENT` (``mission create
    --force-recreate``) and :data:`DISCARD_INTENT` (``mission close --discard``),
    each a case where the operator asked for the branch to be discarded, and
    :data:`LANDED_INTENT` (the landed-worktree prune), where the caller has
    proven the branch's work is on the target. This guard does not verify that
    absorption itself; the caller does. Any other value is a
    :class:`ValueError`. A routing gate pins the exact callers allowed to pass
    any of them.

    Under :data:`DISCARD_INTENT` and :data:`LANDED_INTENT`, a branch holding
    commits that exist on no other ref (for :data:`LANDED_INTENT`, no other
    local branch or tag: remote-tracking refs do not count, see
    :data:`_LOCAL_REF_NAMESPACES`) first has its tip recorded as
    ``refs/spec-kitty/discarded/<branch>`` (the deletion is refused, nothing
    deleted, when that record cannot be written), and that tip SHA is returned
    so the caller can tell the operator how to restore it. Every other path
    returns ``None``.

    ``expected_tip`` binds the delete to a tip the caller approved: the branch
    is removed only while it still holds this commit, through one compare-and-
    swap ref delete. It is **required** under :data:`LANDED_INTENT` (the prune
    proved *this* tip's absorption, and only a bound delete keeps the proof
    true while it runs); omitting it raises :class:`ValueError` before any git
    call. It is accepted only with :data:`LANDED_INTENT`: the other intents pass
    no tip and keep their ``git branch -D`` path, and naming one there raises
    :class:`ValueError` rather than being silently ignored. A branch that moved
    is refused with :data:`BRANCH_TIP_MOVED` and nothing is deleted. The
    keep-record, when written, is written at ``expected_tip`` before the delete
    (crash safety); a refused compare-and-swap may leave that create-only record
    behind, which keeps the approved tip reachable and is harmless.
    """
    if operator_intent not in _OPERATOR_INTENTS:
        raise ValueError(f"unknown operator_intent {operator_intent!r}; expected None, {FORCE_RECREATE_INTENT!r}, {DISCARD_INTENT!r} or {LANDED_INTENT!r}")
    if operator_intent == LANDED_INTENT and expected_tip is None:
        raise ValueError(
            f"operator_intent={LANDED_INTENT!r} requires expected_tip: the landed prune deletes {branch!r} "
            "only at the tip whose absorption it proved (compare-and-swap)."
        )
    if expected_tip is not None and operator_intent != LANDED_INTENT:
        raise ValueError(f"expected_tip is only supported with operator_intent={LANDED_INTENT!r}; {operator_intent!r} keeps its unconditional path.")
    if _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], env=env).returncode != 0:
        return None
    if operator_intent == DISCARD_INTENT:
        return _discard_branch_keeping_tip(repo_root, branch, env, namespaces=_ALL_REF_NAMESPACES)
    if operator_intent == LANDED_INTENT:
        return _discard_branch_keeping_tip(repo_root, branch, env, namespaces=_LOCAL_REF_NAMESPACES, expected_tip=expected_tip)
    if operator_intent is not None:
        _git_ok(repo_root, ["branch", "-D", "--", branch], env)
        return None
    unique = _unique_commits(repo_root, branch, [], env)
    if unique and creation_base is not None:
        unique = _unique_commits(repo_root, branch, [creation_base], env)
    if unique:
        raise DestructiveOpRefused(
            error_code=BRANCH_HAS_UNIQUE_COMMITS,
            current_branch=branch,
            dirty_entries=[f"{sha[:12]} (only on {branch})" for sha in unique],
            remediation=f"Merge or keep branch {branch!r}; nothing was deleted.",
        )
    _git_ok(repo_root, ["branch", "-D", "--", branch], env)
    return None


def discarded_ref(repo_root: Path, branch: str, tip: str, *, env: dict[str, str] | None = None) -> str:
    """The ref a discard of ``branch`` at ``tip`` keeps that tip under.

    ``refs/spec-kitty/discarded/<branch>``, unless that ref already holds a
    different earlier tip, which is never overwritten: then
    ``refs/spec-kitty/discarded/<branch>@<short-sha>``. Idempotent once written.
    """
    ref = f"{DISCARDED_REF_PREFIX}{branch}"
    existing = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], env=env)
    return ref if existing.returncode != 0 or existing.stdout.strip() == tip else f"{ref}@{tip[:12]}"


def _keep_discarded_tip(repo_root: Path, ref: str, tip: str, env: dict[str, str] | None) -> bool:
    """Create ``ref`` at ``tip`` (never moving an existing ref); ``True`` when it holds ``tip`` afterwards."""
    held = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], env=env)
    if held.returncode == 0 and held.stdout.strip() == tip:
        return True
    return bool(ref_advance.write_bookkeeping_ref(repo_root, ref, tip, create_only=True))


DETACHED_DISCARDED_REF_PREFIX = f"{DISCARDED_REF_PREFIX}detached/"
"""Where :func:`keep_detached_tip` records the tip of a detached worktree before it is removed."""

REFLOG_DISCARDED_REF_PREFIX = f"{DISCARDED_REF_PREFIX}reflog/"
"""Where :func:`keep_reflog_tip` records a commit that only a destroyed reflog still reached (one ref per sha)."""


def keep_detached_tip(repo_root: Path, sha: str, *, env: dict[str, str] | None = None) -> str:
    """Record ``sha`` as ``refs/spec-kitty/discarded/detached/<sha>`` (create-only) and return that ref.

    A detached worktree has no branch to keep its commits reachable: once it is
    removed, a tip that no ref reaches lives only in the removed worktree's
    HEAD reflog. A caller about to remove one records the tip here first.
    Idempotent: a ref already holding ``sha`` is accepted. When the ref cannot
    be written, :class:`DestructiveOpRefused` (``DESTRUCTIVE_OP_ONLY_COPY``)
    is raised and the caller must remove nothing.
    """
    ref = f"{DETACHED_DISCARDED_REF_PREFIX}{sha}"
    if not _keep_discarded_tip(repo_root, ref, sha, env):
        raise DestructiveOpRefused(
            error_code=DESTRUCTIVE_OP_ONLY_COPY,
            worktree_path=repo_root,
            remediation=f"Could not record detached tip {sha[:12]} under {DETACHED_DISCARDED_REF_PREFIX}; nothing was removed.",
        )
    return ref


def keep_reflog_tip(repo_root: Path, sha: str, *, env: dict[str, str] | None = None) -> str:
    """Record ``sha`` as ``refs/spec-kitty/discarded/reflog/<sha>`` (create-only) and return that ref.

    ``git worktree remove`` deletes the removed worktree's ``HEAD`` reflog and
    ``git branch -D`` deletes the branch reflog (#7211). A commit that only one
    of those still reached is then reached by no ref at all, and the next
    ``git gc`` may collect it. A caller about to destroy such a reflog records
    each such commit here first, one ref per sha, so the commit stays
    reachable even when several commits are involved (the tip alone cannot
    hold a reflog-only commit that no tip reaches).
    Idempotent: a ref already holding ``sha`` is accepted. When the ref cannot
    be written, :class:`DestructiveOpRefused` (``DESTRUCTIVE_OP_ONLY_COPY``)
    is raised and the caller must remove nothing.
    """
    ref = f"{REFLOG_DISCARDED_REF_PREFIX}{sha}"
    if not _keep_discarded_tip(repo_root, ref, sha, env):
        raise DestructiveOpRefused(
            error_code=DESTRUCTIVE_OP_ONLY_COPY,
            worktree_path=repo_root,
            remediation=f"Could not record reflog-only commit {sha[:12]} under {REFLOG_DISCARDED_REF_PREFIX}; nothing was removed.",
        )
    return ref


def _discard_branch_keeping_tip(
    repo_root: Path,
    branch: str,
    env: dict[str, str] | None,
    *,
    namespaces: Sequence[str],
    expected_tip: str | None = None,
) -> str | None:
    """Delete ``branch`` under :data:`DISCARD_INTENT` or :data:`LANDED_INTENT`; keep its tip when no ref in ``namespaces`` holds its commits.

    With ``expected_tip``, the delete is a compare-and-swap at that commit: the
    tip is verified first, the keep-record (when needed) is written at the
    approved tip, and the ref is deleted only while it still holds it.
    """
    if expected_tip is not None:
        live = branch_tip(repo_root, branch, env=env)
        if live != expected_tip:
            raise DestructiveOpRefused(
                error_code=BRANCH_TIP_MOVED,
                current_branch=branch,
                dirty_entries=[f"{(live or 'missing')[:12]} (branch no longer at {expected_tip[:12]})"],
                remediation=f"Branch {branch!r} moved after its tip was approved; it was kept and nothing was deleted.",
            )
    recorded: str | None = None
    if _unique_commits(repo_root, branch, [], env, namespaces=namespaces):
        tip = expected_tip if expected_tip is not None else branch_tip(repo_root, branch, env=env)
        if tip is None or not _keep_discarded_tip(repo_root, discarded_ref(repo_root, branch, tip, env=env), tip, env):
            raise DestructiveOpRefused(
                error_code=DESTRUCTIVE_OP_ONLY_COPY,
                current_branch=branch,
                remediation=f"Could not record the tip of {branch!r} under {DISCARDED_REF_PREFIX}; nothing was deleted.",
            )
        recorded = tip
    if expected_tip is None:
        _git_ok(repo_root, ["branch", "-D", "--", branch], env)
        return recorded
    _delete_branch_cas(repo_root, branch, expected_tip, env)
    return recorded


def _delete_branch_cas(repo_root: Path, branch: str, expected_tip: str, env: dict[str, str] | None) -> None:
    """Delete ``refs/heads/<branch>`` only while it still holds ``expected_tip`` (#7212).

    Delegates to :func:`ref_advance.delete_branch_ref`, the one compare-and-swap
    branch delete in the tree (#5570): ``git update-ref --no-deref -d <ref>
    <expected>``, plus the checked-out-branch protection ``git branch -D`` gave.
    It deletes the ref it names and never a symbolic ref's target, so a branch
    made a symref cannot take a checked-out primary branch with it (#7212). Its
    refusals become this module's typed refusals so no untyped git error escapes
    for an expected race.
    """
    try:
        ref_advance.delete_branch_ref(repo_root, branch, expected_tip, env=env)
    except ref_advance.RefDeleteMismatchError as exc:
        raise DestructiveOpRefused(
            error_code=BRANCH_TIP_MOVED,
            current_branch=branch,
            dirty_entries=[f"{(exc.actual_sha or 'missing')[:12]} (branch no longer at {expected_tip[:12]})"],
            remediation=f"Branch {branch!r} moved while it was being deleted; it was kept and nothing was deleted.",
        ) from exc
    except ref_advance.RefDeleteCheckedOutError as exc:
        raise DestructiveOpRefused(
            error_code=BRANCH_CHECKED_OUT,
            current_branch=branch,
            remediation=f"Branch {branch!r} is checked out in a worktree; delete that worktree first. Nothing was deleted.",
        ) from exc
    except ref_advance.RefDeleteError as exc:
        raise DestructiveOpRefused(
            error_code=BRANCH_DELETE_REFUSED_BY_GIT,
            current_branch=branch,
            remediation=f"git refused to delete {branch!r}: {exc}. Nothing was deleted.",
        ) from exc
    except ref_advance.RefAdvanceError as exc:
        # The primitive's own worktree enumeration failed before any delete: nothing was deleted.
        raise DestructiveOpRefused(
            error_code=BRANCH_DELETE_REFUSED_BY_GIT,
            current_branch=branch,
            remediation=f"Could not read the worktrees that check {branch!r} out; nothing was deleted: {exc}",
        ) from exc


# ---------------------------------------------------------------------------
# Landed removal: the proof obligations of ADR 2026-11-06-1 (#7264).
#
# O1 clean tree, O2 no live process, O3 landed against a named remote,
# O4 reflog-only commits kept, O5 compare-and-swap, O6 rebase-merged SHAs only
# by a verbatim no-op-merge proof, O7 never --force, O8 a recreate hint. The caller
# supplies what this module cannot compute without application imports (C-005):
# the residue context, the process probe and the absorption proof.
# ---------------------------------------------------------------------------

LANDING_REF_UNNAMED = "LANDING_REF_UNNAMED"
"""O3: the landing ref is not ``refs/remotes/<remote>/<branch>`` of a configured remote, or does not resolve; nothing was removed."""
NOT_LANDED_ON_NAMED_REMOTE = "NOT_LANDED_ON_NAMED_REMOTE"
"""O3: the absorption proof does not hold for the tip on the landing ref; nothing was removed."""
WORKTREE_TIP_MOVED = "WORKTREE_TIP_MOVED"
"""O5: the worktree's ``HEAD`` is no longer the proven tip (or no longer on the proven branch); nothing was removed."""
PROCESS_IN_WORKTREE = "PROCESS_IN_WORKTREE"
"""O2: a process is standing in the worktree; nothing was removed."""
PROCESS_PROOF_UNAVAILABLE = "PROCESS_PROOF_UNAVAILABLE"
"""O2: the probe cannot tell whether a process is standing in the worktree; nothing was removed."""
LOCAL_TARGET_OFF_GATE_TIP = "LOCAL_TARGET_OFF_GATE_TIP"
"""O3-local: the local target is not a ``refs/heads/`` branch that still contains the gate-passed tip; nothing was removed."""
BRANCH_IS_PRIMARY = "BRANCH_IS_PRIMARY"
"""The branch is the local copy of the landing ref's own branch; it is never deleted (the worktree may still be removed)."""

ProcessProbe = Callable[[Path], "bool | None"]
"""O2 evidence: ``True`` when a process is standing in the path, ``False`` when none is, ``None`` when the probe cannot tell."""

AbsorptionProof = Callable[[str, str], bool]
"""O3 evidence: ``(tip, landing_ref) -> True`` when every commit of ``tip`` is on ``landing_ref`` (reachable, or absorbed by a no-op merge)."""

MergeEnvProvider = Callable[[Path, str, str, str, "dict[str, str] | None"], "dict[str, str] | None"]
"""O6 evidence: ``(repo_root, base, theirs, landing_commit, env) -> env`` to replay ``base..theirs`` with git's built-in merge only, or ``None``.

Injected by the caller (this module stays git-plumbing pure): a merge driver that keeps the landing
ref's bytes would make any commit look like a no-op, so a replay runs only when the caller's guard
proves every path it touches merges with git's own merge. Without a provider there is no replay proof.
"""

_LOCAL_KEEPING_REFS: tuple[str, ...] = ("--branches", "--tags", "--glob=refs/spec-kitty/*")
"""O4: the refs that keep a commit alive once its reflogs are gone. A remote-tracking ref never does (operator ruling 2026-11-06)."""


@dataclass(frozen=True)
class LandedRemoval:
    """What the caller proved: ``worktree`` at ``tip`` (on ``branch``, or detached) landed on ``landing_ref`` of ``remote``.

    The O3-local variant (``passed_sha`` set, ADR 2026-11-06-1 amendment): ``landing_ref`` is a
    local ``refs/heads/<target>`` that must still contain ``passed_sha``, the tip the reconciliation
    gate passed (it may have moved forward by the run's own bookkeeping, never off it); ``remote`` is
    then unused. Every other obligation is unchanged.
    """

    worktree: Path
    branch: str | None
    tip: str
    remote: str
    landing_ref: str
    passed_sha: str | None = None

    @property
    def landing_branch(self) -> str:
        """The branch name the landing ref names (``refs/remotes/<remote>/<b>`` or, O3-local, ``refs/heads/<b>`` -> ``<b>``)."""
        if self.passed_sha is not None:
            return self.landing_ref.removeprefix(_LOCAL_BRANCH_PREFIX)
        return self.landing_ref.removeprefix(tracking_ref(self.remote, ""))


@dataclass(frozen=True)
class LandedRemovalResult:
    """The worktree is gone (or a husk is left: ``refusal`` is :data:`WORKTREE_PARTIALLY_REMOVED`).

    ``refusal`` names what was refused AFTER the removal (the branch is kept);
    ``kept_ref`` is the detached-tip or discarded-branch record; ``kept_commits``
    are the reflog-only records (O4); ``recreate`` brings back what was destroyed (O8).
    """

    branch_deleted: bool
    kept_ref: str | None
    kept_commits: tuple[str, ...]
    refusal: str | None
    recreate: str
    #: #7302 item 2: commits only the removed worktree's own refs held, kept before it went.
    kept_worktree_refs: tuple[KeptWorktreeRef, ...] = ()


def shell_command(*args: str) -> str:
    """``args`` as one copy-pasteable command line for this platform's shell (POSIX quoting, or ``cmd.exe`` rules on Windows)."""
    if is_windows():
        return subprocess.list2cmdline(args)
    return shlex.join(args)


def recreate_command(worktree: Path, branch: str | None, tip: str, *, branch_kept: bool, checked_out_elsewhere: bool = False) -> str:
    """O8: the one command that brings back what a landed removal destroyed.

    A deleted branch comes back with ``git branch``; a kept branch gets its
    worktree back on it, unless another worktree has it checked out (git
    refuses a second checkout): then, like a detached worktree, the worktree
    comes back detached at the tip.
    """
    if branch is None or checked_out_elsewhere:
        return shell_command("git", "worktree", "add", "--detach", str(worktree), tip)
    if branch_kept:
        return shell_command("git", "worktree", "add", str(worktree), branch)
    return shell_command("git", "branch", branch, tip)


def _refuse(code: str, removal: LandedRemoval, remediation: str, *, entries: Sequence[str] = ()) -> DestructiveOpRefused:
    return DestructiveOpRefused(
        error_code=code,
        worktree_path=removal.worktree,
        current_branch=removal.branch,
        dirty_entries=list(entries),
        remediation=f"{remediation} Nothing was removed.",
    )


_LOCAL_BRANCH_PREFIX = "refs/heads/"


def _assert_local_target_at_pass(repo_root: Path, removal: LandedRemoval, env: dict[str, str] | None) -> None:
    """O3-local, the naming half: a local ``refs/heads/`` target that still contains the gate-passed tip."""
    passed = (removal.passed_sha or "").strip()
    named = removal.landing_ref.startswith(_LOCAL_BRANCH_PREFIX) and bool(removal.landing_branch) and bool(passed)
    if not named:
        raise _refuse(LOCAL_TARGET_OFF_GATE_TIP, removal, f"{removal.landing_ref!r} is not a local branch ref with a gate-passed tip.")
    live = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{removal.landing_ref}^{{commit}}"], env=env)
    if live.returncode != 0:
        raise _refuse(LOCAL_TARGET_OFF_GATE_TIP, removal, f"{removal.landing_ref} does not resolve.")
    # The run's own bookkeeping commits land on the target after the gate passed: the target may move
    # forward from the PASS tip, never off it (a rollback, a reset or a rewrite refuses).
    if _run_git(repo_root, ["merge-base", "--is-ancestor", passed, live.stdout.strip()], env=env).returncode != 0:
        raise _refuse(LOCAL_TARGET_OFF_GATE_TIP, removal, f"{removal.landing_ref} no longer contains the gate-passed tip {passed[:12]}.")


def _assert_named_landing_ref(repo_root: Path, removal: LandedRemoval, env: dict[str, str] | None) -> None:
    """O3, the naming half: the proof must be about one configured remote's tracking ref (or, O3-local, the target at its PASS tip), never "some ref"."""
    if removal.passed_sha is not None:
        _assert_local_target_at_pass(repo_root, removal, env)
        return
    remote = removal.remote.strip()
    named = bool(remote) and removal.landing_ref.startswith(tracking_ref(remote, "")) and bool(removal.landing_branch)
    if not named or remote not in configured_remotes(repo_root, env=env):
        raise _refuse(LANDING_REF_UNNAMED, removal, f"{removal.landing_ref!r} is not a tracking ref of a configured remote named {removal.remote!r}.")
    if _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{removal.landing_ref}^{{commit}}"], env=env).returncode != 0:
        raise _refuse(LANDING_REF_UNNAMED, removal, f"{removal.landing_ref} does not exist locally: run `git fetch {remote}`.")


def _assert_worktree_at_tip(removal: LandedRemoval, env: dict[str, str] | None) -> None:
    """O5, the worktree half: ``HEAD`` is still the proven tip, on the proven branch (or still detached)."""
    head = _run_git(removal.worktree, ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"], env=env)
    symbolic = _run_git(removal.worktree, ["symbolic-ref", "--quiet", "HEAD"], env=env)
    on = symbolic.stdout.strip() if symbolic.returncode == 0 else None
    expected = f"refs/heads/{removal.branch}" if removal.branch is not None else None
    live = head.stdout.strip() if head.returncode == 0 else None
    if live != removal.tip or on != expected:
        moved = f"{(live or 'unreadable')[:12]} on {on or 'a detached HEAD'}"
        raise _refuse(WORKTREE_TIP_MOVED, removal, f"{removal.worktree} moved after its tip {removal.tip[:12]} was proven landed.", entries=[moved])


def _assert_landed(removal: LandedRemoval, absorbed: AbsorptionProof) -> None:
    """O3, the proof half: re-run the caller's absorption proof on the named ref at the proven tip."""
    if not absorbed(removal.tip, removal.landing_ref):
        raise _refuse(NOT_LANDED_ON_NAMED_REMOTE, removal, f"{removal.tip[:12]} has work not on {removal.landing_ref}.")


def _assert_no_process(removal: LandedRemoval, processes_in: ProcessProbe) -> None:
    """O2: a probe that cannot tell is a refusal, never a pass."""
    busy = processes_in(removal.worktree)
    if busy is None:
        raise _refuse(PROCESS_PROOF_UNAVAILABLE, removal, f"Cannot tell whether a process is running in {removal.worktree}.")
    if busy:
        raise _refuse(PROCESS_IN_WORKTREE, removal, f"A process is running in {removal.worktree}; stop it first.")


def _on_a_local_branch_or_tag(repo_root: Path, sha: str, env: dict[str, str] | None) -> bool:
    """``True`` when a local branch or tag reaches ``sha``; ``False`` when none does or git cannot tell (keep it)."""
    listed = _run_git(repo_root, ["for-each-ref", "--count=1", "--contains", sha, "--format=%(refname)", *_LOCAL_REF_NAMESPACES], env=env)
    return listed.returncode == 0 and bool(listed.stdout.strip())


#: One reflog line: the old and new object ids, then the committer. A SHA-1 or SHA-256 repository.
_REFLOG_ENTRY = re.compile(rb"^[0-9a-f]{40,64} [0-9a-f]{40,64} ")


def _unreadable_reflog(cwd: Path, rev: str, reason: object) -> DestructiveOpRefused:
    return DestructiveOpRefused(
        error_code=DESTRUCTIVE_OP_ONLY_COPY,
        worktree_path=cwd,
        dirty_entries=[f"reflog of {rev}: {reason}"],
        remediation=f"The reflog of {rev} could not be read, so the commits only it holds are unknown. Nothing was removed.",
    )


def _reflog_shas(cwd: Path, rev: str, env: dict[str, str] | None) -> list[str]:
    """The shas ``rev``'s reflog records, newest first; ``[]`` when it has none.

    A reflog that exists but cannot be read raises: the commits it holds are
    unknown, so nothing may be destroyed (fail closed, O4). ``git reflog show``
    alone can't tell: it exits 0 on a file it can't open or parse, so the file
    itself is read and any line that is not a reflog entry refuses.
    """
    if _run_git(cwd, ["reflog", "exists", rev], env=env).returncode != 0:
        return []
    # A worktree keeps its own HEAD reflog; branch reflogs live in the common directory.
    git_dir = _run_git(cwd, ["rev-parse", "--git-dir" if rev == "HEAD" else "--git-common-dir"], env=env).stdout.strip()
    log_path = cwd / git_dir / "logs" / rev
    try:
        content = log_path.read_bytes()
    except FileNotFoundError:
        content = b""  # another ref backend keeps no such file; the listing below stands alone
    except OSError as exc:
        raise _unreadable_reflog(cwd, rev, exc) from exc
    listed = _run_git(cwd, ["reflog", "show", "--format=%H", rev], env=env)
    if listed.returncode != 0:
        raise _unreadable_reflog(cwd, rev, listed.stderr.strip() or listed.returncode)
    if any(line.strip() and not _REFLOG_ENTRY.match(line) for line in content.splitlines()):
        raise _unreadable_reflog(cwd, rev, f"{log_path} holds a line that is not a reflog entry")
    return listed.stdout.split()


def _reflog_candidates(repo_root: Path, removal: LandedRemoval, env: dict[str, str] | None) -> list[str]:
    """Every sha the worktree ``HEAD`` reflog and the branch reflog record, except the tip (the tip has its own record)."""
    found = dict.fromkeys(_reflog_shas(removal.worktree, "HEAD", env))
    if removal.branch is not None:
        found.update(dict.fromkeys(_reflog_shas(repo_root, f"refs/heads/{removal.branch}", env)))
    found.pop(removal.tip, None)
    return list(found)


def _unreached_by_local_refs(repo_root: Path, candidates: Sequence[str], env: dict[str, str] | None) -> list[str]:
    """O4: the candidates no local ref reaches. Anything git cannot answer for is returned, so the caller keeps it.

    The branch about to be deleted still counts here: its tip is protected by
    the landing proof and by the discarded-tip record, so its ancestors are not
    recorded twice. A commit only a reflog held is not its ancestor and surfaces.
    """
    if not candidates:
        return []
    listed = _run_git(repo_root, ["rev-list", "--stdin", "--not", *_LOCAL_KEEPING_REFS], env=env, stdin="".join(f"{sha}\n" for sha in candidates))
    if listed.returncode != 0:
        return list(candidates)
    unreached = set(listed.stdout.split())
    return [sha for sha in candidates if sha in unreached]


def _tree_of(repo_root: Path, rev: str, env: dict[str, str] | None) -> str | None:
    """The tree of commit ``rev``, or ``None`` when git cannot read it."""
    result = _run_git(repo_root, ["show", "-s", "--format=%T", rev, "--"], env=env)
    tree = result.stdout.strip() if result.returncode == 0 else ""
    return tree or None


def _change_is_a_no_op_on(repo_root: Path, landing_ref: str, commit: str, env: dict[str, str] | None, merge_env: MergeEnvProvider | None) -> bool:
    """``True`` when replaying ``commit``'s own change onto ``landing_ref`` changes nothing, byte for byte.

    A three-way ``merge-tree`` of ``commit^..commit`` onto the landing ref
    that leaves its tree unchanged means every line the commit wrote is
    already there, whitespace included (``git cherry``'s patch-id ignores
    whitespace, so it is not used). A root commit, a merge (no single parent
    to diff against), an empty commit (its message is the only content) and
    any git error are no proof, and so is a replay ``merge_env`` cannot run with git's built-in merge
    (or no ``merge_env`` at all).
    """
    if merge_env is None:
        return False
    parents = _run_git(repo_root, ["rev-list", "--parents", "--max-count=1", commit], env=env)
    line = parents.stdout.split() if parents.returncode == 0 else []
    if len(line) != 2:
        return False
    parent = line[1]
    own, before, landed = (_tree_of(repo_root, rev, env) for rev in (commit, parent, landing_ref))
    if own is None or landed is None or own == before:
        return False
    landed_commit = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"{landing_ref}^{{commit}}"], env=env).stdout.strip()
    replay_env = merge_env(repo_root, parent, commit, landed_commit, env) if landed_commit else None
    if replay_env is None:
        return False
    merged = _run_git(repo_root, ["merge-tree", "--write-tree", "--merge-base", parent, landing_ref, commit], env=replay_env)
    return merged.returncode == 0 and merged.stdout.split()[:1] == [landed]


def change_on_landing_ref(repo_root: Path, landing_ref: str, sha: str, *, env: dict[str, str] | None = None, merge_env: MergeEnvProvider | None = None) -> bool:
    """O6: ``True`` only when everything that would be lost with ``sha`` is provably on ``landing_ref`` already.

    "Lost with ``sha``" is every commit ``sha`` reaches that neither the
    landing ref nor a local keeping ref reaches; each must be a verbatim no-op
    on the landing ref (:func:`_change_is_a_no_op_on`). That is the pre-rebase
    half of a rebase landing. An empty range and any error are no proof: a
    wrong answer can only cost a kept ref.
    """
    listed = _run_git(repo_root, ["rev-list", sha, "--not", landing_ref, *_LOCAL_KEEPING_REFS], env=env)
    commits = listed.stdout.split() if listed.returncode == 0 else []
    return bool(commits) and all(_change_is_a_no_op_on(repo_root, landing_ref, commit, env, merge_env) for commit in commits)


def reflog_only_commits(repo_root: Path, removal: LandedRemoval, *, env: dict[str, str] | None = None, merge_env: MergeEnvProvider | None = None) -> list[str]:
    """O4 + O6: the commits that only the reflogs a landed removal destroys still reach, less those proven on the landing ref."""
    unreached = _unreached_by_local_refs(repo_root, _reflog_candidates(repo_root, removal, env), env)
    return [sha for sha in unreached if not change_on_landing_ref(repo_root, removal.landing_ref, sha, env=env, merge_env=merge_env)]


def _keep_before_removal(
    repo_root: Path, removal: LandedRemoval, env: dict[str, str] | None, merge_env: MergeEnvProvider | None
) -> tuple[str | None, tuple[str, ...]]:
    """O4: the create-only records written before anything is destroyed; raises when one cannot be written."""
    detached: str | None = None
    if removal.branch is None and not _on_a_local_branch_or_tag(repo_root, removal.tip, env):
        detached = keep_detached_tip(repo_root, removal.tip, env=env)
    kept = tuple(keep_reflog_tip(repo_root, sha, env=env) for sha in reflog_only_commits(repo_root, removal, env=env, merge_env=merge_env))
    return detached, kept


def _delete_landed_branch(repo_root: Path, removal: LandedRemoval, env: dict[str, str] | None) -> tuple[bool, str | None, str | None]:
    """O5, the branch half, after the worktree is gone: ``(deleted, kept_ref, refusal)``; a refusal keeps the branch."""
    branch = removal.branch
    if branch is None:
        return False, None, None
    if branch == removal.landing_branch:
        return False, None, BRANCH_IS_PRIMARY
    if branch_tip(repo_root, branch, env=env) is None:
        return False, None, None  # already gone: nothing to delete
    try:
        recorded = guarded_branch_delete(repo_root, branch, creation_base=None, operator_intent=LANDED_INTENT, expected_tip=removal.tip, env=env)
    except DestructiveOpRefused as exc:
        return False, None, exc.error_code
    except (GitCommandError, RuntimeError):
        return False, None, BRANCH_DELETE_REFUSED_BY_GIT
    return True, discarded_ref(repo_root, branch, recorded, env=env) if recorded is not None else None, None


def _result(
    removal: LandedRemoval,
    *,
    deleted: bool,
    kept_ref: str | None,
    kept: tuple[str, ...],
    refusal: str | None,
    worktree_refs: tuple[KeptWorktreeRef, ...] = (),
) -> LandedRemovalResult:
    return LandedRemovalResult(
        branch_deleted=deleted,
        kept_ref=kept_ref,
        kept_commits=kept,
        refusal=refusal,
        kept_worktree_refs=worktree_refs,
        recreate=recreate_command(
            removal.worktree,
            removal.branch,
            removal.tip,
            branch_kept=refusal is not None,
            checked_out_elsewhere=refusal == BRANCH_CHECKED_OUT,
        ),
    )


def guarded_landed_removal(
    repo_root: Path,
    removal: LandedRemoval,
    *,
    context: ResidueClassifier,
    processes_in: ProcessProbe,
    absorbed: AbsorptionProof,
    merge_env: MergeEnvProvider | None = None,
    env: dict[str, str] | None = None,
) -> LandedRemovalResult:
    """Remove a landed worktree, then its branch, discharging every obligation of ADR 2026-11-06-1 first.

    Before anything is destroyed (each failure raises :class:`DestructiveOpRefused`
    and only create-only records may have been written): the landing ref is a
    configured remote's tracking ref (O3), the worktree is still at the proven
    tip (O5), the tip is still landed on that ref (O3), no process stands in it
    (O2), it is clean (O1), and the detached tip and every reflog-only commit
    (O4, less those whose change is provably on the ref, O6, which needs ``merge_env``) are recorded. Then
    ``git worktree remove`` without ``--force`` (O7) and the compare-and-swap
    branch delete (O5). A refusal after the removal is returned, not raised,
    with the command that brings everything back (O8).
    """
    _assert_named_landing_ref(repo_root, removal, env)
    _assert_worktree_at_tip(removal, env)
    _assert_landed(removal, absorbed)
    _assert_no_process(removal, processes_in)
    assert_worktree_clean(removal.worktree, context=context, env=env, treat_untracked_as_dirty=True)
    detached, kept = _keep_before_removal(repo_root, removal, env, merge_env)
    worktree_refs = keep_per_worktree_only_commits(removal.worktree, env=env)
    _assert_worktree_at_tip(removal, env)  # O5 again, one git call before the removal: the slow checks above left a window
    try:
        _remove_worktree(removal.worktree, env, force=False)
    except DestructiveOpRefused as exc:
        if exc.error_code != WORKTREE_PARTIALLY_REMOVED:
            raise
        return _result(removal, deleted=False, kept_ref=detached, kept=kept, refusal=WORKTREE_PARTIALLY_REMOVED, worktree_refs=worktree_refs)
    deleted, kept_ref, refusal = _delete_landed_branch(repo_root, removal, env)
    return _result(removal, deleted=deleted, kept_ref=detached or kept_ref, kept=kept, refusal=refusal, worktree_refs=worktree_refs)


def _make_writable_and_retry(function: Callable[[str], object], name: str, _exc: object) -> None:
    """``shutil.rmtree`` error hook (``onerror`` and ``onexc`` alike): clear a read-only bit (git objects on Windows) and retry once."""
    for target in (Path(name), Path(name).parent):
        os.chmod(target, stat.S_IRWXU)  # removal is governed by the parent's write bit on POSIX
    function(name)


def _rmtree_writable(path: Path) -> None:
    # ``onexc`` replaced the deprecated ``onerror`` in 3.12; the project floor is 3.11.
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_make_writable_and_retry)
    else:
        shutil.rmtree(path, onerror=_make_writable_and_retry)


def _checkout_toplevel(path: Path, env: dict[str, str] | None) -> Path | None:
    result = _run_git(path, ["rev-parse", "--show-toplevel"], env=env)
    return Path(result.stdout.strip()).resolve() if result.returncode == 0 else None


def _ignored_local_state(toplevel: Path, prefix: str, context: ResidueClassifier, env: dict[str, str] | None) -> list[str]:
    """Display lines for ignored files under ``prefix`` that ``context`` does not prove disposable.

    A directory that is not itself a checkout root lies in its enclosing
    checkout, where ``git status`` hides ignored entries (an ignored
    ``.worktrees/`` husk holding ``work.py`` looks clean). Nothing there is
    regenerable unless the classifier says so, so each ignored file counts.
    """
    entries = status_entries(toplevel, untracked="all", ignored=True, env=env)
    return [
        f"{entry.display()} (ignored by the enclosing checkout, so git status hides it)"
        for entry in entries
        if entry.is_ignored and str(entry.path).startswith(prefix) and not context.is_disposable(str(entry.path))
    ]


def guarded_tree_delete(
    path: Path,
    *,
    context: ResidueClassifier,
    env: dict[str, str] | None = None,
) -> None:
    """Delete directory ``path``, which is (or lies inside) a git checkout, unless that discards the only copy.

    Only local state under ``path`` counts. A path that is not inside a git
    checkout cannot be proven disposable here and is refused: use
    ``kernel.tree_removal.remove_tool_owned_tree`` for a tree the tool owns.
    A missing path is a no-op.
    """
    if not path.exists():
        return
    resolved = path.resolve()
    toplevel = _checkout_toplevel(resolved, env)
    if toplevel is None:
        raise DestructiveOpRefused(
            error_code=DESTRUCTIVE_OP_ONLY_COPY,
            worktree_path=path,
            dirty_entries=[str(path)],
            remediation="This directory is not a git checkout, so nothing proves it disposable; nothing was deleted.",
        )
    prefix = "" if resolved == toplevel else resolved.relative_to(toplevel).as_posix() + "/"
    dirty = ref_advance._dirty_entries(
        toplevel,
        env,
        new_sha="HEAD",
        target_paths=frozenset(),
        is_disposable=lambda rel: (not rel.startswith(prefix)) or context.is_disposable(rel),
        treat_untracked_as_dirty=True,
    )
    if prefix:
        dirty += _ignored_local_state(toplevel, prefix, context, env)
    if dirty:
        raise DestructiveOpRefused(
            error_code=DESTRUCTIVE_OP_ONLY_COPY,
            worktree_path=path,
            dirty_entries=dirty,
            remediation=f"Commit, stash, or move the local changes under {path}, {_RESUME_NOTE}.",
        )
    _rmtree_writable(path)
