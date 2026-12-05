"""The implied switch to the target of an explicit-topology create (#7979).

Deliberately outside the ``mission_creation*`` module family: it runs in the CLI before the
create core, and only reads the core's protection decisions.

ADR 2026-11-06-3 Amendment 2026-12-03 (operator rulings 2026-12-03 and 2026-12-04): an
explicit-topology create whose target differs from the branch the write checkout holds
switches that checkout to the target before any Mission write, exactly as
``--start-branch <target>`` would, so the scaffold is committed on the target. When the
switch cannot happen it refuses with a named code, before anything is written:

* ``TARGET_BRANCH_MISSING`` -- no local ``refs/heads/<target>`` (a remote-only copy is
  named with its ``git branch`` remedy; nothing is created implicitly);
* ``WRITE_CHECKOUT_DETACHED`` -- the write checkout is on no branch, so no switch could tell
  where the scaffold would be committed (a silent skip would bring back the #7979 shape);
* ``TARGET_CHECKED_OUT_ELSEWHERE`` -- another worktree holds the target;
* ``WRITE_CHECKOUT_OCCUPIED`` / ``WRITE_CHECKOUT_DIRTY`` -- the one write-checkout switch
  core's own refusals (:func:`~specify_cli.core.write_checkout_switch.switch_write_checkout`).

Two shapes keep their own handling and are never switched: a protected-target
``single_branch`` create mints its own Mission branch off the target, and a ``lanes``
create on a protected target is refused by the core (``LANES_PROTECTED_TARGET_REFUSED``).
"""

from __future__ import annotations

from pathlib import Path

from kernel.git import LOCAL_REFS_PREFIX, GitCommandError, REMOTE_REFS_PREFIX, ref_exists, ref_names, run_git
from mission_runtime import MissionTopology
from specify_cli.core.mission_creation_errors import MissionCreationError

__all__ = [
    "implied_switch_branch",
    "preflight_target_switch",
    "remote_tracking_copy",
    "switch_to_target",
]


class TargetBranchMissingError(MissionCreationError):
    """An explicit-topology create whose target branch does not exist locally (#7979).

    Refused before any write (ADR 2026-11-06-3 Amendment 2026-12-03): the implied switch to the
    target never creates a branch, so a mistyped ``--target-branch`` cannot mint one silently.
    When a remote-tracking copy exists, the message names the ``git branch`` that creates it.
    """

    error_code: str = "TARGET_BRANCH_MISSING"

    def __init__(self, target_branch: str, *, remote_copy: str | None = None) -> None:
        self.target_branch = target_branch
        self.remote_copy = remote_copy
        remedy = (
            f"Create it from the remote copy with `git branch {target_branch} {remote_copy}`, then retry."
            if remote_copy
            else "Check the name, or create the branch first, then retry."
        )
        super().__init__(f"{self.error_code}: the target branch {target_branch!r} does not exist in this repository; nothing was written. {remedy}")


class TargetGitReadError(MissionCreationError):
    """A git read the implied target switch depends on failed (#7979).

    A failed read is never an absent branch or holder: the create refuses before any write.
    """

    error_code: str = "TARGET_GIT_READ_FAILED"

    def __init__(self, detail: str) -> None:
        super().__init__(f"{self.error_code}: {detail}; nothing was written. Check the repository (`git status`), then retry.")


class DetachedWriteCheckoutError(MissionCreationError):
    """An explicit-topology create run from a write checkout on a detached HEAD (#7979).

    The scaffold would be committed on the detached HEAD, not on the target, which is the
    #7979 shape. Refused before any write rather than skipping the implied switch.
    """

    error_code: str = "WRITE_CHECKOUT_DETACHED"

    def __init__(self, write_root: Path, target_branch: str) -> None:
        self.target_branch = target_branch
        super().__init__(
            f"{self.error_code}: the write checkout {write_root} is on a detached HEAD, so create cannot switch it to the target "
            f"branch {target_branch!r}; nothing was written. Check out a branch (for example `git switch {target_branch}`), then retry."
        )


class TargetCheckedOutElsewhereError(MissionCreationError):
    """An explicit-topology create whose target is checked out in another worktree (#7979).

    git allows a branch in one worktree at a time, so the write checkout cannot switch to it.
    Refused before any write (ADR 2026-11-06-3 Amendment 2026-12-03).
    """

    error_code: str = "TARGET_CHECKED_OUT_ELSEWHERE"

    def __init__(self, target_branch: str, holder: Path) -> None:
        self.target_branch = target_branch
        self.holder = holder
        super().__init__(
            f"{self.error_code}: the target branch {target_branch!r} is checked out in another worktree ({holder}); "
            "nothing was written. Run the create from that worktree, or switch it to another branch, then retry."
        )


#: Spec Kitty's own paths in the write checkout; their uncommitted state is not operator work.
_CREATE_OWNED_PATHS: tuple[str, ...] = (".kittify",)


def implied_switch_branch(
    write_root: Path | None,
    *,
    explicit_topology: MissionTopology | None,
    owned: bool,
    start_branch: str | None,
    target_branch: str | None,
    current_branch: str | None,
    commit_to_target: bool,
) -> str | None:
    """The branch an explicit-topology create switches to before writing, or ``None``.

    ``None`` -- no switch -- for a default create (no ``--topology``), an owned-checkout
    create, an explicit ``--start-branch`` (it switches by itself), no ``--target-branch``,
    a checkout already on the target, and the two shapes the core keeps
    (:func:`~specify_cli.core.mission_creation_protected_mint.create_handles_protected_target`).

    Raises:
        DetachedWriteCheckoutError: a switch is implied but the write checkout is on a detached HEAD.
    """
    if write_root is None or explicit_topology is None or owned or start_branch:
        return None
    target = (target_branch or "").strip()
    if not target or target == (current_branch or ""):
        return None
    from specify_cli.core.mission_creation_protected_mint import create_handles_protected_target

    if create_handles_protected_target(write_root, topology=explicit_topology, commit_to_target=commit_to_target, target_branch=target):
        return None
    if current_branch is None:
        raise DetachedWriteCheckoutError(write_root, target)
    return target


def remote_tracking_copy(repo_root: Path, branch: str) -> str | None:
    """``<remote>/<branch>`` when a configured remote has a remote-tracking ref of *branch*, else ``None``.

    Matched exactly as ``refs/remotes/<remote>/<branch>`` for each remote ``git remote`` names,
    so a remote name containing ``/`` is kept and a ref whose name merely ends like *branch*
    (``origin/mission/example`` for ``example``) is never taken for a copy. Two git calls.

    Raises:
        kernel.git.GitCommandError: git could not list the remotes or the refs; a failed read is
            never an absent copy (the caller refuses rather than answering "no such branch").
    """
    remotes = run_git(repo_root, "remote").stdout.decode("utf-8", "replace").split()
    if not remotes:
        return None
    listed = set(ref_names(repo_root, REMOTE_REFS_PREFIX))
    for remote in sorted(remotes):
        if f"{REMOTE_REFS_PREFIX}{remote}/{branch}" in listed:
            return f"{remote}/{branch}"
    return None


def _refuse_missing_target(write_root: Path, target: str) -> None:
    try:
        if ref_exists(write_root, f"{LOCAL_REFS_PREFIX}{target}"):
            return
        remote_copy = remote_tracking_copy(write_root, target)
    except GitCommandError as exc:
        raise TargetGitReadError(f"Cannot tell whether the target branch {target!r} exists: {exc}") from exc
    raise TargetBranchMissingError(target, remote_copy=remote_copy)


def _refuse_target_checked_out_elsewhere(write_root: Path, target: str) -> None:
    from specify_cli.git.ref_advance import RefAdvanceError, worktrees_with_branch_checked_out

    try:
        holders = worktrees_with_branch_checked_out(write_root, target)
    except RefAdvanceError as exc:
        raise TargetGitReadError(f"Cannot tell whether another worktree holds {target!r}: {exc}") from exc
    here = write_root.resolve()
    elsewhere = [path for path in holders if Path(path).resolve() != here]
    if elsewhere:
        raise TargetCheckedOutElsewhereError(target, Path(elsewhere[0]))


def preflight_target_switch(write_root: Path, repository_root: Path, target: str) -> None:
    """Every refusal of the implied switch, in order, without touching the repository (FR-004 to FR-006).

    Runs before the ``--start-branch`` rollback wrapper is entered, so a refusal never runs
    its restore and leaves the index byte-identical (NFR-003).
    """
    from specify_cli.core.write_checkout_switch import refuse_unswitchable_write_checkout

    _refuse_missing_target(write_root, target)
    _refuse_target_checked_out_elsewhere(write_root, target)
    refuse_unswitchable_write_checkout(write_root, repository_root, owned_paths=_CREATE_OWNED_PATHS)


def switch_to_target(write_root: Path, repository_root: Path, target: str) -> None:
    """Switch *write_root* to *target* through the one write-checkout switch core.

    The core re-runs the occupied and dirty refusals :func:`preflight_target_switch` already
    ran. That repetition is deliberate: the switch is the only step that changes the checkout,
    so it must stay safe on its own if the checkout changed since the preflight.
    """
    from specify_cli.core.write_checkout_switch import switch_write_checkout

    switch_write_checkout(write_root, target, start_point=None, repository_root=repository_root, owned_paths=_CREATE_OWNED_PATHS)
