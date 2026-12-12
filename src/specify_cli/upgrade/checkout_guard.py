"""Where ``spec-kitty upgrade`` may commit (R-3; operator decision 2026-12-11 on #8041).

An upgrade writes, and by default commits, its migration churn on the branch
checked out where it runs. What this module protects is contribution integrity
and approval evidence (ADR ``2026-10-04-5``), not a branch name or a checkout
location as such:

* **A worktree under ``.worktrees/``** is refused: project-global upgrade state
  is written once, in the repository root checkout, and reaches every other
  checkout by integration (#5457 keeps upgrade out of the worktrees it visits).
* **A lane or coordination branch** is refused for the same reason.
* **A ``single_branch`` Mission branch** is allowed while one of its work
  packages has an open window (claimed or in progress) and none is under
  review: the commit then lies inside that window, in the range its reviewer
  sees, so the approval that follows covers it
  (:mod:`specify_cli.consolidation.write_branch_bound`). In every other state
  the commit would be content outside every review window, or after an
  approval, and consolidate would refuse it; the refusal names that reason and
  the recovery consolidation accepts: upgrade on the primary branch, then merge
  it into the Mission branch (commits the target reaches are exempt there).
  Refusing outright instead deadlocked a ``single_branch`` Mission whose
  commands the compat gate blocked until an upgrade.
* **A detached HEAD** refuses a run that writes: its commit would belong to no
  branch. A preview (``--dry-run``, ``--plan-json``) still runs.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mission_runtime import MissionTopology
from specify_cli.core.constants import WORKTREES_DIR
from specify_cli.core.git_ops import get_current_branch, resolve_primary_branch
from specify_cli.core.paths import MissionMetaReadError, load_meta_fail_closed
from specify_cli.lanes.branch_naming import parse_mission_slug_from_branch
from specify_cli.migration.backfill_topology import topology_from_meta

#: The checkout is a worktree under ``.worktrees/``.
UPGRADE_IN_WORKTREE = "UPGRADE_IN_WORKTREE"
#: The checked-out branch is a Mission, lane or coordination branch an upgrade commit may not land on now.
UPGRADE_ON_MISSION_BRANCH = "UPGRADE_ON_MISSION_BRANCH"
#: HEAD is detached, so an upgrade commit would belong to no branch.
UPGRADE_ON_DETACHED_HEAD = "UPGRADE_ON_DETACHED_HEAD"

_OPEN_LANES = frozenset({"claimed", "in_progress"})
_REVIEW_LANES = frozenset({"for_review", "in_review"})
_APPROVED_LANES = frozenset({"approved", "done"})


@dataclass(frozen=True)
class CheckoutRefusal:
    """Why upgrade will not commit here, and the commands that bring the upgrade where it may."""

    code: str
    reason: str
    remedy: tuple[str, ...]

    @property
    def message(self) -> str:
        merges = any(step.startswith("git merge ") for step in self.remedy)
        keep = " Keep the merge free of edits of its own: resolve any conflict without changing content." if merges else ""
        return f"Refusing to upgrade: {self.reason}.{keep} Run from the repository root checkout instead:"


def _primary_branch(repo_root: Path, current: str | None) -> str:
    """The primary branch to name in a remedy; never a Mission branch (the resolver's last resort)."""
    primary = resolve_primary_branch(repo_root, current_branch=current, bias=False)
    return "<primary-branch>" if parse_mission_slug_from_branch(primary) is not None else primary


def _enclosing_worktrees_root(path: Path) -> Path | None:
    """The repository root checkout when *path* lies under its ``.worktrees/`` directory."""
    for ancestor in path.parents:
        if ancestor.name == WORKTREES_DIR and (ancestor.parent / ".git").exists():
            return ancestor.parent
    return None


def _inside_work_tree(path: Path) -> bool:
    try:
        result = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=path, capture_output=True, text=True, check=False, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def _unresolvable_reason(project: Path, token: str) -> str | None:
    """Why a Mission directory named for *token* is invisible to the resolver: no or unreadable ``meta.json``."""
    from specify_cli.context.mission_resolver import iter_kitty_specs_children

    for candidate in (child for child in iter_kitty_specs_children(project) if token in child.name):
        try:
            meta = load_meta_fail_closed(candidate)
        except MissionMetaReadError as exc:
            return f"the meta.json of Mission {candidate.name} is unreadable ({exc})"
        if meta is None:
            return f"Mission {candidate.name} has no meta.json"
    return None


def _owning_mission(project: Path, branch: str) -> tuple[Path, dict[str, Any]] | str:
    """The Mission in this checkout whose ``meta.json`` records *branch* as its Mission or coordination branch.

    Resolved through the Mission resolver by the branch's ``mid8`` (its slug for a legacy branch).
    When there is no such Mission the result is the reason, so the refusal can tell an absent
    ``meta.json`` from an unreadable one from a Mission that simply does not record the branch.
    """
    from specify_cli.context.mission_resolver import AmbiguousHandleError, MissionNotFoundError, resolve_mission

    unrecorded = "no Mission in this checkout records it"
    parsed = parse_mission_slug_from_branch(branch)
    if parsed is None:
        return unrecorded
    try:
        resolved = resolve_mission(parsed.mid8_token or parsed.slug, project, discover_root_less=False)
    except AmbiguousHandleError:
        return unrecorded
    except MissionNotFoundError:
        return _unresolvable_reason(project, parsed.mid8_token or parsed.slug) or unrecorded
    mission_dir = Path(resolved.feature_dir).resolve()
    if not mission_dir.is_relative_to(project):
        return unrecorded  # the Mission's files live in another checkout; this one cannot read its review state
    try:
        meta = load_meta_fail_closed(mission_dir)
    except MissionMetaReadError as exc:
        return f"the meta.json of Mission {mission_dir.name} is unreadable ({exc})"
    if meta is None:
        return f"Mission {mission_dir.name} has no meta.json"
    if branch not in (meta.get("mission_branch"), meta.get("coordination_branch")):
        return unrecorded
    return mission_dir, meta


def _lanes_by_wp(mission_dir: Path) -> dict[str, str]:
    from specify_cli.status import materialize_snapshot

    snapshot = materialize_snapshot(mission_dir)
    return {wp_id: str(state.get("lane")) for wp_id, state in snapshot.work_packages.items()}


def _named(wp_ids: Sequence[str]) -> str:
    return ", ".join(sorted(wp_ids))


def _single_branch_reason(lanes: dict[str, str]) -> str | None:
    """Why an upgrade commit on a single_branch Mission branch would escape review now, or ``None``."""
    under_review = [wp for wp, lane in lanes.items() if lane in _REVIEW_LANES]
    if under_review:
        return (
            f"{_named(under_review)} is under review: an upgrade commit now lands after the range its "
            "reviewer sees, so the approval would cover content nobody reviewed"
        )
    if any(lane in _OPEN_LANES for lane in lanes.values()):
        return None
    approved = [wp for wp, lane in lanes.items() if lane in _APPROVED_LANES]
    if approved:
        return (
            f"{_named(approved)} is approved and no work package is claimed or in progress: consolidate refuses "
            "content committed after an approval (LANE_MOVED_AFTER_APPROVAL)"
        )
    return "no work package is claimed or in progress: consolidate refuses content committed outside every work package's review window"


def _mission_branch_refusal(project: Path, branch: str) -> CheckoutRefusal | None:
    primary = _primary_branch(project, branch)
    to_primary = (f"git switch {primary}", "spec-kitty upgrade")
    owner = _owning_mission(project, branch)
    if isinstance(owner, str):
        return CheckoutRefusal(
            UPGRADE_ON_MISSION_BRANCH,
            f"{branch} is a Mission branch, and {owner}, so its review state cannot be read",
            to_primary,
        )
    mission_dir, meta = owner
    slug = mission_dir.name
    topology = topology_from_meta(meta, mission_dir)
    if topology is not MissionTopology.SINGLE_BRANCH or meta.get("coordination_branch") == branch:
        return CheckoutRefusal(
            UPGRADE_ON_MISSION_BRANCH,
            f"{branch} is a lane or coordination branch of Mission {slug} ({topology.value}); it receives upgrade state from {primary} by integration",
            to_primary,
        )
    try:
        lanes = _lanes_by_wp(mission_dir)
    except Exception as exc:  # noqa: BLE001 -- any unreadable status log must refuse, never allow
        reason: str | None = f"the status of Mission {slug} cannot be read ({exc}), so its review state is unknown"
    else:
        reason = _single_branch_reason(lanes)
    if reason is None:
        return None
    return CheckoutRefusal(
        UPGRADE_ON_MISSION_BRANCH,
        f"{branch} is the branch of Mission {slug}, and {reason}",
        (*to_primary, f"git switch {branch}", f"git merge {primary}"),
    )


def upgrade_checkout_refusal(project_path: Path, *, writes: bool = True) -> CheckoutRefusal | None:
    """Return why upgrade must not commit in *project_path*, or ``None`` when it may. Reads only.

    ``writes`` is False for a preview, which a detached HEAD does not refuse.
    """
    resolved = project_path.resolve()
    branch = get_current_branch(resolved)
    repo_root = _enclosing_worktrees_root(resolved)
    if repo_root is not None:
        on = f" (branch {branch})" if branch else ""
        primary = _primary_branch(repo_root, None)
        return CheckoutRefusal(
            UPGRADE_IN_WORKTREE,
            f"{resolved} is a worktree under {WORKTREES_DIR}/{on}; upgrade writes project-global state once, in the repository root checkout",
            (f"cd {repo_root}", f"git switch {primary}", "spec-kitty upgrade"),
        )
    if branch is None:
        if writes and _inside_work_tree(resolved):
            primary = _primary_branch(resolved, None)
            return CheckoutRefusal(
                UPGRADE_ON_DETACHED_HEAD,
                "HEAD is detached, so the upgrade commit would belong to no branch (a preview with --dry-run still runs)",
                (f"git switch {primary}", "spec-kitty upgrade"),
            )
        return None
    if parse_mission_slug_from_branch(branch) is not None:
        return _mission_branch_refusal(resolved, branch)
    return None
