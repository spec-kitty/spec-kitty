"""#7302 item 2 (follow-up to #8102 / #8101): the merge workspace's removal goes through the guard.

``cleanup_merge_workspace`` removed ``.kittify/runtime/merge/<id>/workspace`` with a raw
``git worktree remove``, so the guard's keep of per-worktree refs (#8102) never ran there: a commit
only the workspace's ``refs/worktree/*`` or ``refs/bisect/*`` held was deleted by the next
``git gc``. Each case runs the real removal, then ``git gc --prune=now``, looks the commit up and
runs the printed restore line as printed.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

import pytest

from specify_cli.consolidation.workspace import cleanup_merge_workspace, create_merge_workspace
from tests.terminus.conftest import run_terminus
from tests.terminus.lanes_fixture import build_lanes_mission

pytestmark = [pytest.mark.git_repo]

_REFS = pytest.mark.parametrize("ref", ["refs/worktree/wip", "refs/bisect/good-wip"], ids=["refs-worktree", "refs-bisect"])


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _hold_only_in(worktree: Path, ref: str) -> str:
    sha = _git(worktree, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "work only the merge workspace's ref holds")
    _git(worktree, "update-ref", ref, sha)
    return sha


def _assert_kept_and_restorable(root: Path, sha: str, text: str) -> None:
    _git(root, "gc", "-q", "--prune=now")
    assert subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=root, check=False).returncode == 0, (
        f"#7302: the commit only the merge workspace's ref held is gone after its removal and gc\n{text[-3000:]}"
    )
    restore = re.search(r"restore it with `(git branch \S+ \S+)`", text)
    assert restore is not None, text[-3000:]
    command = shlex.split(restore.group(1))
    subprocess.run(command, cwd=root, check=True, capture_output=True)
    assert _git(root, "rev-parse", f"refs/heads/{command[2]}") == sha


@_REFS
def test_cleanup_merge_workspace_keeps_what_only_its_refs_held(tmp_path: Path, ref: str) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "T"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    (root / "a.txt").write_text("a\n", encoding="utf-8")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-qm", "base")
    workspace = create_merge_workspace("01M7302W", "main", root)
    sha = _hold_only_in(workspace, ref)

    lines = cleanup_merge_workspace("01M7302W", root)

    assert not workspace.exists()
    _assert_kept_and_restorable(root, sha, "\n".join(lines))


@_REFS
def test_consolidate_abort_keeps_what_only_the_merge_workspaces_refs_held(tmp_path: Path, ref: str) -> None:
    mission = build_lanes_mission(tmp_path, mid8="01M7302A")
    workspace = create_merge_workspace(mission.mission_id, mission.target_branch, mission.repo)
    sha = _hold_only_in(workspace, ref)

    aborted = run_terminus(mission, ["consolidate", "--abort", "--mission", mission.slug])

    text = " ".join((aborted.stdout + aborted.stderr).split())
    assert aborted.returncode == 0, text[-3000:]
    assert not workspace.exists(), text[-3000:]
    _assert_kept_and_restorable(mission.repo, sha, text)


@_REFS
def test_consolidate_finalize_keeps_what_only_the_merge_workspaces_refs_held(tmp_path: Path, ref: str) -> None:
    """A real ``spec-kitty consolidate`` lands the Mission and, in its finalize phase, removes the merge workspace."""
    mission = build_lanes_mission(tmp_path, mid8="01M7302C")
    workspace = create_merge_workspace(mission.mission_id, mission.target_branch, mission.repo)
    sha = _hold_only_in(workspace, ref)

    landed = run_terminus(mission, ["consolidate", "--mission", mission.slug])

    text = " ".join((landed.stdout + landed.stderr).split())
    assert landed.returncode == 0, text[-3000:]
    assert not workspace.exists(), text[-3000:]
    _assert_kept_and_restorable(mission.repo, sha, text)
