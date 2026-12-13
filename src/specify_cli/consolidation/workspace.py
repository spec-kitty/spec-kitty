"""Dedicated merge worktree lifecycle management.

Implements FR-012: merge operations use a dedicated git worktree at
.kittify/runtime/merge/<mission_id>/workspace/ so the main repo's
checked-out branch is never changed.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from kernel.git import GitCommandError, status_entries
from kernel.locks import LockNotAcquired, SyncMachineFileLock
from kernel.tree_removal import remove_tool_owned_tree
from mission_runtime import CONSOLIDATION_RECORD_FILENAME, consolidation_runtime_dir
from specify_cli.coordination.coherence import CheckoutRole, ResidueContext
from specify_cli.git.destructive_guard import (
    DestructiveOpRefused,
    guarded_merge_abort,
    guarded_tree_delete,
    guarded_worktree_prune,
    guarded_worktree_remove,
    keep_detached_tip,
)
from specify_cli.git.worktree_listing import worktree_entries

logger = logging.getLogger(__name__)

# FR-012 reconciliation marker: one half of the per-mission transaction record
# (``state.json`` + this marker). Owned here, beside the runtime-dir layout, so
# ``state.clear_state`` and ``reconciliation`` share ONE definition (#5111).
_POST_FIX_MARKER_FILENAME = "reconciliation.post-fix"
# The other half of the transaction record, defined beside its marker so both
# filenames have one home (#5111 landing fold).
STATE_FILENAME = CONSOLIDATION_RECORD_FILENAME

# Files in the runtime directory that must survive cleanup for recovery.
_PRESERVED_FILES = {STATE_FILENAME, "lock", _POST_FIX_MARKER_FILENAME}

__all__ = [
    "STATE_FILENAME",
    "post_fix_marker_path",
    "create_merge_workspace",
    "cleanup_merge_workspace",
    "get_merge_workspace",
    "get_merge_workspace_path",
    "get_merge_runtime_dir",
    "_worktree_removal_delay",
    "abort_scratch_merge",
    "held_merge_scratch",
    "prune_dead_merge_scratch",
    "remove_scratch_worktree",
]

# A checkout this tool creates under ``.kittify/runtime`` or a temp root and removes again
# itself holds nothing a user wrote, so every path in it is disposable (#5965 / #5966).
_TOOL_OWNED = ResidueContext(role=CheckoutRole.TOOL_OWNED)


def get_merge_runtime_dir(mission_id: str, repo_root: Path) -> Path:
    """Return the per-mission runtime directory under .kittify/runtime/merge/.

    The layout's one home is :func:`mission_runtime.landing.consolidation_runtime_dir`, which the
    lifecycle-phase probe reads too (#8149).
    """
    return consolidation_runtime_dir(mission_id, repo_root)


def post_fix_marker_path(mission_id: str, repo_root: Path) -> Path:
    """Return the FR-012 reconciliation-marker path for *mission_id*'s transaction."""
    return get_merge_runtime_dir(mission_id, repo_root) / _POST_FIX_MARKER_FILENAME


def get_merge_workspace_path(mission_id: str, repo_root: Path) -> Path:
    """Return the path for the merge worktree workspace."""
    return get_merge_runtime_dir(mission_id, repo_root) / "workspace"


def remove_scratch_worktree(worktree: Path, *, env: dict[str, str] | None = None) -> bool:
    """Best-effort removal of a scratch worktree the calling function created itself.

    The one route for the detached merge / baseline / numbering scratch worktrees: it
    goes through :func:`guarded_worktree_remove` with a tool-owned context, so a removal
    that cannot be proven safe, or that git refuses, leaves the directory in place
    instead of raising out of a ``finally`` block. Returns whether it was removed.
    """
    try:
        guarded_worktree_remove(worktree, retain=False, context=_TOOL_OWNED, env=env)
    except (DestructiveOpRefused, RuntimeError, OSError) as exc:
        logger.debug("Scratch worktree %s was not removed: %s", worktree, exc)
        return False
    return True


#: The name prefix of the detached scratch worktree ``lanes.consolidation._merge_branch_into`` merges in.
MERGE_SCRATCH_PREFIX = "kitty-merge-"
#: The dry-run preview's scratch (``kitty-merge-preview-``): it writes no commit, takes no lock and is left alone.
_PREVIEW_SCRATCH_PREFIX = "kitty-merge-preview-"


def _scratch_lock_path(worktree: Path) -> Path:
    return worktree.with_name(f"{worktree.name}.lock")


@contextmanager
def held_merge_scratch() -> Iterator[Path]:
    """A new merge scratch directory, held alive by an OS lock on its sibling ``.lock`` for the ``with`` body (#8097).

    The lock dies with the process, so a scratch whose lock nobody holds belongs to a run that was
    killed (``SIGKILL`` skips every cleanup) and :func:`prune_dead_merge_scratch` may handle it; a
    scratch another live process merges in (``consolidate``, or ``orchestrator-api
    consolidate-mission``, which takes no merge lock) is never touched. The caller removes the
    worktree inside the body; the lock file goes on the way out.
    """
    path = Path(tempfile.mkdtemp(prefix=MERGE_SCRATCH_PREFIX))
    lock_path = _scratch_lock_path(path)
    lock = SyncMachineFileLock(lock_path)
    lock.__enter__()
    try:
        yield path
    finally:
        lock.__exit__(None, None, None)
        lock_path.unlink(missing_ok=True)


def _scratch_is_live(worktree: Path) -> bool:
    lock_path = _scratch_lock_path(worktree)
    if not lock_path.exists():
        return False  # no lock file: made before #8097 or its run is gone
    probe = SyncMachineFileLock(lock_path)
    try:
        probe.__enter__()
    except LockNotAcquired:
        return True
    probe.__exit__(None, None, None)
    return False


def _reached_by_a_ref(repo_root: Path, sha: str, env: dict[str, str] | None) -> bool:
    listed = subprocess.run(
        ["git", "for-each-ref", "--count=1", "--contains", sha, "--format=%(refname)"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    return listed.returncode == 0 and bool(listed.stdout.strip())


def _uncommitted(worktree: Path, env: dict[str, str] | None) -> bool | None:
    """Whether the scratch holds anything uncommitted (staged, modified, untracked or a merge in progress); ``None`` when git cannot tell."""
    try:
        return bool(status_entries(worktree, untracked="all", env=env))
    except (GitCommandError, OSError):
        return None


def _prune_one_scratch(repo_root: Path, worktree: Path, head: str | None, env: dict[str, str] | None) -> list[str]:
    if _uncommitted(worktree, env) is not False:
        # Uncommitted state in a killed run's scratch (a merge or squash in progress) cannot be shown
        # to be rebuildable from refs, so it is never removed for the operator: it is kept and named.
        return [
            f"Kept the scratch worktree {worktree} a killed consolidate left: it holds uncommitted changes. "
            f"Look at them with `git -C {worktree} status`; once nothing there is needed, remove it with "
            f"`git worktree remove --force {worktree}`."
        ]
    lines: list[str] = []
    if head and not _reached_by_a_ref(repo_root, head, env):
        try:
            kept = keep_detached_tip(repo_root, head, env=env)
        except DestructiveOpRefused as exc:
            return [
                f"Kept the scratch worktree {worktree} a killed consolidate left: "
                f"its commit {head[:12]} is on no ref and could not be recorded ({exc.remediation})."
            ]
        lines.append(
            f"Kept commit {head[:12]}, which only the scratch worktree of a killed consolidate held, under {kept}; "
            f"restore it with `git branch kitty-merge-recovered-{head[:12]} {kept}`."
        )
    if worktree.exists() and not remove_scratch_worktree(worktree, env=env):
        return [*lines, f"Could not remove the scratch worktree {worktree} a killed consolidate left; it is kept."]
    _scratch_lock_path(worktree).unlink(missing_ok=True)
    lines.append(f"Removed the scratch worktree {worktree} a killed consolidate left.")
    return lines


def prune_dead_merge_scratch(repo_root: Path, *, env: dict[str, str] | None = None) -> list[str]:
    """Remove the merge scratch worktrees no live process holds; return what was done, one line each (#8097).

    A consolidate killed mid-merge leaves its ``kitty-merge-*`` worktree registered, and it may hold
    the only copy of the commit it was making. Each one whose lock nobody holds
    (:func:`held_merge_scratch`) is handled so nothing is lost: a detached HEAD that no ref reaches is
    first recorded under ``refs/spec-kitty/discarded/detached/<sha>`` (create-only; when that fails
    the worktree is kept), then the worktree is removed through the tool-owned guard. A scratch with
    any uncommitted state (a merge or squash the kill interrupted) is kept and named with the
    commands to inspect and remove it: nothing proves that state is rebuildable from refs. A
    worktree whose directory is already gone is pruned from git's list. Any failure keeps the worktree.
    """
    try:
        entries = worktree_entries(repo_root, env=env)
    except (RuntimeError, OSError) as exc:
        logger.debug("Could not list worktrees to prune dead merge scratch: %s", exc)
        return []
    lines: list[str] = []
    missing = False
    for entry in entries:
        name = entry.path.name
        if not name.startswith(MERGE_SCRATCH_PREFIX) or name.startswith(_PREVIEW_SCRATCH_PREFIX) or not entry.detached:
            continue
        if _scratch_is_live(entry.path):
            continue
        if not entry.path.exists():
            missing = True
            continue
        lines.extend(_prune_one_scratch(repo_root, entry.path, entry.head, env))
    if missing:
        try:
            guarded_worktree_prune(repo_root, env=env)
        except (DestructiveOpRefused, RuntimeError, OSError) as exc:
            logger.debug("git worktree prune refused: %s", exc)
    return lines


def abort_scratch_merge(worktree: Path, *, env: dict[str, str] | None = None) -> bool:
    """Best-effort ``git merge --abort`` in a scratch worktree the calling function created itself.

    Nothing in a tool-owned scratch checkout is an only copy, so the guard's context is the
    tool-owned one. Returns whether a merge was aborted; ``False`` (logged) when none was in
    progress, which is the expected answer after a ``--squash`` (it leaves no ``MERGE_HEAD``).
    """
    try:
        guarded_merge_abort(worktree, context=_TOOL_OWNED, env=env)
    except (DestructiveOpRefused, RuntimeError, OSError) as exc:
        logger.debug("No merge was aborted in scratch worktree %s: %s", worktree, exc)
        return False
    return True


def _gitlink_dangles(git_entry: Path) -> bool:
    """Whether ``git_entry`` is a ``.git`` file whose ``gitdir:`` target no longer exists.

    Only a provably dead link qualifies. A link to a live (registered) git dir, an
    unparseable file, or a ``.git`` directory is not dangling: the guard's refusal stands.
    """
    if not git_entry.is_file():
        return False
    try:
        first_line = git_entry.read_text(encoding="utf-8").splitlines()[0]
    except (OSError, UnicodeDecodeError, IndexError):
        return False
    prefix = "gitdir:"
    if not first_line.startswith(prefix):
        return False
    target = Path(first_line[len(prefix) :].strip())
    if not target.is_absolute():
        target = git_entry.parent / target
    return not target.exists()


def _discard_scratch_tree(path: Path, *, tool_root: Path, reason: str) -> bool:
    """Delete a scratch directory under ``tool_root`` that this tool created; best effort.

    A plain directory goes through :func:`remove_tool_owned_tree`. A directory that is
    (or was) a git checkout goes through :func:`guarded_tree_delete` with a tool-owned
    context; one whose ``.git`` link provably dangles (its ``gitdir:`` target is gone) is not
    a checkout any more, so the dead link is dropped and the rest is deleted as a plain tree. A link to a live
    git dir is never dropped on a refusal: the tree is kept.
    """
    git_entry = path / ".git"
    try:
        if git_entry.exists() or git_entry.is_symlink():
            try:
                guarded_tree_delete(path, context=_TOOL_OWNED)
                return True
            except DestructiveOpRefused:
                if not _gitlink_dangles(git_entry):
                    raise
                git_entry.unlink()
        return remove_tool_owned_tree(path, tool_root=tool_root, reason=reason, best_effort=True)
    except (DestructiveOpRefused, RuntimeError, OSError, ValueError) as exc:
        logger.debug("Scratch tree %s was not removed (%s): %s", path, reason, exc)
        return False


def create_merge_workspace(mission_id: str, target_branch: str, repo_root: Path) -> Path:
    """Create a dedicated git worktree for merge operations.

    The worktree is placed at .kittify/runtime/merge/<mission_id>/workspace/
    so the main repository's checked-out branch is never changed.

    Args:
        mission_id: Mission/feature slug identifier (e.g. "057-feature-name")
        target_branch: The branch to check out in the worktree (e.g. "main")
        repo_root: Path to the repository root

    Returns:
        Path to the created workspace directory
    """
    workspace_path = get_merge_workspace_path(mission_id, repo_root)
    workspace_path.parent.mkdir(parents=True, exist_ok=True)

    if workspace_path.exists():
        # Already exists — verify it is a valid git worktree
        if get_merge_workspace(mission_id, repo_root) is not None:
            return workspace_path
        # Invalid state: remove and recreate
        _discard_scratch_tree(
            workspace_path,
            tool_root=get_merge_runtime_dir(mission_id, repo_root),
            reason="stale merge workspace",
        )

    # Use --detach so the worktree isn't bound to the branch name.
    # This allows adding a worktree for a branch that is currently checked out
    # in the main repository (e.g. "main" while still on "main").
    subprocess.run(
        ["git", "worktree", "add", "--detach", str(workspace_path), target_branch],
        cwd=str(repo_root),
        check=True,
    )
    return workspace_path


def _worktree_removal_delay() -> float:
    """Return the delay (in seconds) between worktree removals.

    macOS FSEvents needs time to catch up after worktree removal;
    configurable via SPEC_KITTY_WORKTREE_REMOVAL_DELAY env var.
    """
    env_val = os.environ.get("SPEC_KITTY_WORKTREE_REMOVAL_DELAY")
    if env_val is not None:
        return float(env_val)
    return 2.0 if sys.platform == "darwin" else 0.0


def cleanup_merge_workspace(mission_id: str, repo_root: Path) -> tuple[str, ...]:
    """Remove the dedicated merge worktree and non-state runtime artifacts; return the lines to print.

    Preserves ``state.json`` and ``lock`` files in the runtime directory so
    that interrupted merges can be resumed.  Call :func:`clear_state` after
    confirmed full completion to remove the state file.

    #7302 item 2: the worktree goes through the destructive guard, never a raw ``git worktree
    remove``, so a commit only its own refs (``refs/worktree/*``, ``refs/bisect/*``) held is kept
    under ``refs/spec-kitty/discarded/worktree-ref/<sha>`` first; each kept commit is one returned
    line with its restore command. A removal the guard refuses keeps the worktree (logged).

    Args:
        mission_id: Mission/feature slug identifier
        repo_root: Path to the repository root
    """
    workspace_path = get_merge_workspace_path(mission_id, repo_root)
    runtime_dir = get_merge_runtime_dir(mission_id, repo_root)

    kept: tuple[str, ...] = ()
    if workspace_path.exists():
        # The tool-owned scratch goes through the guard (the old graceful-then-force pair ended forced anyway).
        try:
            removed = guarded_worktree_remove(workspace_path, retain=False, context=_TOOL_OWNED)
            kept = tuple(record.line() for record in removed.kept_worktree_refs)
        except (DestructiveOpRefused, RuntimeError, OSError) as exc:
            logger.debug("Merge workspace %s was not removed: %s", workspace_path, exc)
    elif logger.isEnabledFor(logging.DEBUG):
        logger.debug("Workspace %s does not exist, skipping worktree removal", workspace_path)

    # Selectively delete runtime directory contents, preserving state files.
    if runtime_dir.exists():
        for child in list(runtime_dir.iterdir()):
            if child.name in _PRESERVED_FILES:
                continue
            if child.is_dir():
                _discard_scratch_tree(child, tool_root=runtime_dir, reason="merge runtime artifact")
            else:
                child.unlink(missing_ok=True)

        # Remove the directory itself only if it is now truly empty
        remaining = list(runtime_dir.iterdir())
        if not remaining:
            runtime_dir.rmdir()
    return kept


def get_merge_workspace(mission_id: str, repo_root: Path) -> Path | None:
    """Return the merge workspace path if it exists and is a valid git worktree.

    Args:
        mission_id: Mission/feature slug identifier
        repo_root: Path to the repository root

    Returns:
        Path to the workspace if valid, None otherwise
    """
    workspace_path = get_merge_workspace_path(mission_id, repo_root)

    if not workspace_path.exists():
        return None

    # Verify it is a registered git worktree
    result = subprocess.run(
        ["git", "worktree", "list", "--porcelain"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return None

    # Check if our workspace path appears in the worktree list
    workspace_str = str(workspace_path.resolve())
    for line in result.stdout.splitlines():
        if line.startswith("worktree "):
            listed_path = line[len("worktree "):].strip()
            if listed_path == workspace_str:
                return workspace_path

    return None
