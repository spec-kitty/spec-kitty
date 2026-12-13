"""Pre-commit hook entry point.

Invoked by the git pre-commit hook installed by hook_installer.py.
Reads staged files, detects WP context from branch name and lanes.json,
loads policy, and runs the commit guard.

Exit code 0 = allow, 1 = block.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from kernel.git import GitCommandError, changed_paths

if TYPE_CHECKING:
    from specify_cli.policy.commit_guard import OwnershipScope


def main() -> int:
    """Run the commit guard. Returns exit code."""
    from specify_cli.policy.commit_guard import validate_staged_files
    from specify_cli.policy.config import load_policy_config

    # Find repo root.
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return 0  # Not in a git repo — allow

    worktree_root = Path(result.stdout.strip())

    # Find main repo root (for policy config).
    result = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
    )
    repo_root = Path(result.stdout.strip()).parent if result.returncode == 0 else worktree_root

    # Get current branch.
    result = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return 0
    branch = result.stdout.strip()

    # Load policy first: a disabled guard must not fail on a staged-files probe.
    policy = load_policy_config(repo_root)
    if not policy.commit_guard.enabled or policy.commit_guard.mode == "off":
        return 0

    # Get staged files (NUL-delimited, so a quoted path is seen as it is).
    # Renames are detected as before: only the new path is listed.
    try:
        staged = [str(path) for path in changed_paths(worktree_root, cached=True, renames=True)]
    except GitCommandError as exc:
        # Guard (FR-013): a staged-files probe that failed must not read as
        # "nothing staged". Fail closed and say why.
        print(f"[spec-kitty guard] BLOCKED: could not list staged files: {exc}", file=sys.stderr)
        return 1
    if not staged:
        return 0

    # Try to find owned_files from active WP context.
    ownership_scope = _detect_ownership_scope(worktree_root, repo_root, branch)

    merge_in_progress, carried, homes = _lane_specs_context(worktree_root, repo_root, branch, staged)

    # Run guard.
    guard_result = validate_staged_files(
        staged,
        ownership_scope.owned_files,
        branch,
        policy.commit_guard,
        ownership_scope=ownership_scope,
        merge_in_progress=merge_in_progress,
        carried_paths=carried,
        artifact_homes=homes,
    )

    if guard_result.warnings:
        for w in guard_result.warnings:
            print(f"[spec-kitty guard] WARNING: {w}", file=sys.stderr)

    if not guard_result.allowed:
        for v in guard_result.violations:
            print(f"[spec-kitty guard] BLOCKED: {v}", file=sys.stderr)
        print("[spec-kitty guard] Commit blocked by ownership policy.", file=sys.stderr)
        return 1

    return 0


def _lane_specs_context(worktree_root: Path, repo_root: Path, branch: str, staged: list[str]) -> tuple[bool, set[str], dict[str, str]]:
    """Facts the guard's ``kitty-specs/`` rule needs on a lane branch (#5744).

    Whether a merge is being committed, which staged ``kitty-specs/`` paths already equal
    their copy on the Mission's lane artifact home, and that home per Mission slug. Read
    only for a lane branch with staged ``kitty-specs/`` paths; nothing is read otherwise.
    """
    from specify_cli.core.constants import KITTY_SPECS_DIR
    from specify_cli.lanes.branch_naming import is_lane_branch
    from specify_cli.lanes.lane_specs_hygiene import carried_to_home, mission_slug_of, resolve_lane_artifact_home

    specs = [path for path in staged if path.startswith(f"{KITTY_SPECS_DIR}/")]
    if not specs or not is_lane_branch(branch):
        return False, set(), {}
    for op_head in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        # A merge, cherry-pick or revert brings content made elsewhere; move-task judges the result.
        if subprocess.run(["git", "rev-parse", "-q", "--verify", op_head], cwd=str(worktree_root), capture_output=True, check=False).returncode == 0:
            return True, set(), {}
    carried: set[str] = set()
    homes: dict[str, str] = {}
    for slug in sorted({slug for slug in map(mission_slug_of, specs) if slug}):
        home = resolve_lane_artifact_home(repo_root, slug)
        if home is None:
            continue
        homes[slug] = home.branch
        own = [path for path in specs if mission_slug_of(path) == slug]
        # Not a lane write: content equal to the home's copy, the planning branch's copy
        # (what the move-task gate measures against) or the lane's merge-base with it
        # (a lane change undone, such as the gate's restore of a deleted file).
        merge_base = subprocess.run(
            ["git", "merge-base", "HEAD", home.planning], cwd=str(worktree_root), capture_output=True, text=True, check=False
        ).stdout.strip()
        for ref in (home.branch, home.planning, merge_base):
            if ref:
                carried |= carried_to_home(worktree_root, own, ref, lane_rev="")
    return False, carried, homes


def _detect_ownership_scope(
    worktree_root: Path,
    repo_root: Path,
    branch: str,
) -> OwnershipScope:
    """Resolve active WP ownership scope for the current lane branch."""
    from specify_cli.policy.commit_guard import OwnershipScope

    _ = worktree_root  # Reserved for future path-based diagnostics.
    try:
        from specify_cli.workspace.context import resolve_active_wp_for_branch

        resolved = resolve_active_wp_for_branch(repo_root, branch)
        return OwnershipScope(
            owned_files=list(resolved.owned_files),
            active_wp_id=resolved.wp_id,
            lane_id=resolved.lane_id,
            context_source=resolved.context_source,
            diagnostic_code=resolved.diagnostic_code,
            diagnostic_message=resolved.diagnostic_message,
            warnings=list(resolved.warnings),
        )
    except Exception as exc:
        return OwnershipScope(
            owned_files=[],
            context_source="workspace_context",
            diagnostic_code="ACTIVE_WP_CONTEXT_ERROR",
            diagnostic_message=f"ACTIVE_WP_CONTEXT_ERROR: Could not resolve active WP ownership: {exc}",
        )


if __name__ == "__main__":
    sys.exit(main())
