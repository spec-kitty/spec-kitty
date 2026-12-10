"""Where ``spec-kitty upgrade`` may run: the repository root checkout, off Mission branches (R-3).

An upgrade writes, and by default commits, its migration churn on the branch
checked out where it runs. On a Mission, lane or coordination branch that
commit is Mission content no review covered: ``consolidate`` then refuses the
lane (``LANE_MOVED_AFTER_APPROVAL``) or the work package needs a re-review.

#5457 keeps upgrade out of the Mission worktrees it *visits*
(:func:`~specify_cli.upgrade.worktree_selection.is_integrating_worktree`).
This module applies the same rule to the checkout upgrade *runs in*, and
refuses outright when that checkout sits under ``.worktrees/``: project-global
upgrade state is written once, in the repository root checkout, and reaches
every other checkout by integration.

A detached HEAD in the repository root checkout is not refused (CI checks out
commits detached), unlike a detached Mission worktree, which #5457 skips fail-safe.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from specify_cli.core.constants import WORKTREES_DIR
from specify_cli.core.git_ops import get_current_branch, resolve_primary_branch
from specify_cli.lanes.branch_naming import parse_mission_slug_from_branch

#: The checkout is a worktree under ``.worktrees/``.
UPGRADE_IN_WORKTREE = "UPGRADE_IN_WORKTREE"
#: The repository root checkout has a Mission, lane or coordination branch checked out.
UPGRADE_ON_MISSION_BRANCH = "UPGRADE_ON_MISSION_BRANCH"


@dataclass(frozen=True)
class CheckoutRefusal:
    """Why upgrade will not run here, and how to run it where it may."""

    code: str
    reason: str
    repo_root: Path
    primary_branch: str
    change_directory: bool

    @property
    def remedy(self) -> tuple[str, ...]:
        steps = [f"cd {self.repo_root}"] if self.change_directory else []
        return (*steps, f"git switch {self.primary_branch}", "spec-kitty upgrade")

    @property
    def message(self) -> str:
        return (
            f"Refusing to upgrade: {self.reason}. An upgrade commits its migrations onto the "
            "checked-out branch, so they would land on Mission work that consolidate refuses "
            "(LANE_MOVED_AFTER_APPROVAL) or that needs a re-review. Run it from the repository "
            "root checkout on the primary branch:"
        )


def _primary_branch(repo_root: Path, current: str | None) -> str:
    """The primary branch to name in the remedy; never a Mission branch (the resolver's last resort)."""
    primary = resolve_primary_branch(repo_root, current_branch=current, bias=False)
    return "<primary-branch>" if parse_mission_slug_from_branch(primary) is not None else primary


def _enclosing_worktrees_root(path: Path) -> Path | None:
    """The repository root checkout when *path* lies under its ``.worktrees/`` directory."""
    for ancestor in path.parents:
        if ancestor.name == WORKTREES_DIR and (ancestor.parent / ".git").exists():
            return ancestor.parent
    return None


def upgrade_checkout_refusal(project_path: Path) -> CheckoutRefusal | None:
    """Return why upgrade must not run in *project_path*, or ``None`` when it may. Reads only."""
    resolved = project_path.resolve()
    branch = get_current_branch(resolved)
    repo_root = _enclosing_worktrees_root(resolved)
    if repo_root is not None:
        on = f" (branch {branch})" if branch else ""
        return CheckoutRefusal(
            code=UPGRADE_IN_WORKTREE,
            reason=f"{resolved} is a worktree under {WORKTREES_DIR}/{on}, not the repository root checkout",
            repo_root=repo_root,
            primary_branch=_primary_branch(repo_root, None),
            change_directory=True,
        )
    if branch is not None and parse_mission_slug_from_branch(branch) is not None:
        return CheckoutRefusal(
            code=UPGRADE_ON_MISSION_BRANCH,
            reason=f"the checked-out branch {branch} is a Mission, lane or coordination branch",
            repo_root=resolved,
            primary_branch=_primary_branch(resolved, branch),
            change_directory=False,
        )
    return None
