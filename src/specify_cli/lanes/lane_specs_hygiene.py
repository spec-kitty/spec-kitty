"""One rule for ``kitty-specs/`` writes on a lane branch (#5744, #3931 F-29/F-33).

A lane branch carries code. ``kitty-specs/`` content a lane writes (per-work-package
evidence, notes, review material) belongs on the Mission's **lane artifact home**:
the coordination branch when the Mission has one, otherwise its planning branch
(the Mission topic branch, or the branch the repository root checkout writes to).
That is where the placement seam puts a coordination-partition artifact
(``MissionArtifactKind.REVIEW_CYCLE``), so the home follows the seam on every
topology (operator ruling 2026-12-13).

The commit guard (``policy.commit_guard``) and the ``move-task`` lane-hygiene gate
read the same three facts from here:

- :func:`is_tool_written_lane_specs_path`: content spec-kitty itself writes or
  inherits on a lane (occurrence map, coordination residue, the Mission event
  log) is never the implementer's write;
- :func:`resolve_lane_artifact_home`: where the implementer's write belongs;
- a file whose content already equals the home branch's copy has been carried
  there, and nothing is lost by keeping the lane copy.
"""

from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from specify_cli.coordination.coherence import is_coord_residue_churn
from specify_cli.core.constants import KITTY_SPECS_DIR, is_occurrence_map_path
from specify_cli.mission_v1.events import is_mission_event_log_path

__all__ = [
    "LaneArtifactHome",
    "carried_to_home",
    "is_tool_written_lane_specs_path",
    "mission_slug_of",
    "present_at",
    "resolve_lane_artifact_home",
]

logger = logging.getLogger(__name__)


def is_tool_written_lane_specs_path(path: str) -> bool:
    """True for ``kitty-specs/`` content a lane holds without the implementer writing it.

    The occurrence map of a bulk-edit Mission (#2980), coordination-partition residue a
    lane inherits from its coordination parent (FIX-M2-04), and the Mission event log
    ``next`` commits there (#5938).
    """
    return bool(is_occurrence_map_path(path) or is_coord_residue_churn(path) or is_mission_event_log_path(path))


def mission_slug_of(path: str) -> str | None:
    """The Mission slug a ``kitty-specs/<slug>/...`` path belongs to, else ``None``."""
    parts = path.split("/")
    if len(parts) < 3 or parts[0] != KITTY_SPECS_DIR or not parts[1]:
        return None
    return parts[1]


@dataclass(frozen=True)
class LaneArtifactHome:
    """Where a lane's ``kitty-specs/`` writes belong, and the checkout that holds it (if any)."""

    branch: str
    checkout: Path | None
    is_coordination: bool
    planning: str


def resolve_lane_artifact_home(repo_root: Path, mission_slug: str) -> LaneArtifactHome | None:
    """The lane artifact home of *mission_slug*, or ``None`` when the seam cannot resolve it."""
    from mission_runtime import MissionArtifactKind, placement_seam
    from specify_cli.git.ref_advance import worktrees_with_branch_checked_out
    from specify_cli.lanes.branch_naming import is_lane_branch

    try:
        seam = placement_seam(repo_root, mission_slug)
        home = seam.write_target(MissionArtifactKind.REVIEW_CYCLE).ref
        planning = seam.write_target(MissionArtifactKind.SPEC).ref
    except Exception as exc:  # noqa: BLE001 - remedy text degrades to the generic wording
        logger.debug("Could not resolve the lane artifact home of %s: %s", mission_slug, exc)
        return None
    if is_lane_branch(home) or is_lane_branch(planning):
        # A Mission the seam cannot place (no lanes manifest or meta) falls back to the
        # current checkout's branch; a lane is never its own artifact home.
        return None
    try:
        holders = worktrees_with_branch_checked_out(repo_root, home)
    except Exception as exc:  # noqa: BLE001 - the remedy then names the branch without a checkout
        logger.debug("Could not list checkouts of %s: %s", home, exc)
        holders = []
    return LaneArtifactHome(branch=home, checkout=holders[0] if holders else None, is_coordination=home != planning, planning=planning)


def carried_to_home(worktree: Path, paths: list[str], home_branch: str, *, lane_rev: str = "HEAD") -> set[str]:
    """The *paths* whose content at *lane_rev* equals the copy on *home_branch*.

    Pass ``lane_rev=""`` to compare the index (staged content) instead. A path absent
    on either side, or any git failure, is never counted as carried.
    """
    carried: set[str] = set()
    for path in paths:
        lane_blob = _blob(worktree, f"{lane_rev}:{path}")
        if lane_blob is not None and lane_blob == _blob(worktree, f"{home_branch}:{path}"):
            carried.add(path)
    return carried


def present_at(worktree: Path, rev: str, path: str) -> bool:
    """Whether *path* exists at *rev* (``False`` on any git failure)."""
    return _blob(worktree, f"{rev}:{path}") is not None


def _blob(worktree: Path, spec: str) -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", spec],
        cwd=str(worktree),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None
