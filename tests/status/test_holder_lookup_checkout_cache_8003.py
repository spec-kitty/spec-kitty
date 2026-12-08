"""The branch-holder lookup reads one checkout listing that a cache may serve, never a stale one (#8003).

#7989 made every PRIMARY read of an explicit ``lanes_with_coord`` Mission ask which checkout holds
its planning branch, one ``git worktree list`` each; a single-work-package ``consolidate`` grew from
500 to 834 git processes. The lookup (``status.read_surface.non_lane_checkout_holding_branch``) and
the worktree registry now read one projection, :func:`worktree_checkouts`, cached inside a run's
git read cache scope on the checkouts alone (``Depends(checkouts=True)``).

These tests pin both sides of that trade:

* **The saving.** A ref move (the run's own lane merges, branch advances and ref deletes) leaves
  the answer valid and costs no process.
* **No stale holder.** After every mutation that changes which checkout holds a branch (a
  checkout switch in the holder or in the repository root checkout, a detach, a branch rename, a
  symbolic branch retargeted, a worktree add, move, remove or prune), the cached lookup returns
  exactly what git itself says. The planning-branch verdict, the remedy-holder lookup and the
  lane-worktree exclusion are checked the same way.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from kernel.git.read_cache import git_read_cache_scope
from specify_cli.coordination.surface_resolver import read_worktree_registry
from specify_cli.git.commit_helpers import remedy_holder_of_ref
from specify_cli.missions.planning_branch_holder import (
    HolderKind,
    PlanningMetaNotCheckedOutError,
    explicit_planning_verdict,
    explicit_primary_dir,
)
from specify_cli.status import non_lane_checkout_holding_branch
from tests._support.git_spawns import GitSpawns, count_git_spawns

pytestmark = [pytest.mark.git_repo, pytest.mark.non_sandbox]

_TARGET = "mission/example"
_MISSION_ID = "01ABCDEFGHJKMNPQRSTVWXYZ00"
_DIR = "example-01ABCDEF"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@e", "-c", "commit.gpgsign=false", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _git_says_holder(repo: Path, branch: str) -> Path | None:
    """The checkout git itself reports holding *branch*, read with no cache involved."""
    current: Path | None = None
    for line in _git(repo, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            current = Path(line[len("worktree ") :])
        elif line == f"branch refs/heads/{branch}" and current is not None:
            return current
    return None


def _git_says_registry(repo: Path) -> frozenset[Path]:
    lines = _git(repo, "worktree", "list", "--porcelain").splitlines()
    return frozenset(Path(line[len("worktree ") :]).resolve() for line in lines if line.startswith("worktree "))


def _resolved(path: Path | None) -> Path | None:
    return path.resolve() if path is not None else None


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY", "GIT_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    for branch in ("side", "other", "spare"):
        _git(root, "branch", branch)
    return root


@pytest.fixture
def spawns() -> Iterator[GitSpawns]:
    with count_git_spawns() as counter:
        yield counter


def _assert_matches_git(repo: Path, *branches: str) -> None:
    for branch in branches:
        assert _resolved(non_lane_checkout_holding_branch(repo, branch)) == _resolved(_git_says_holder(repo, branch)), branch
    assert read_worktree_registry(repo) == _git_says_registry(repo)


def _free(spawns: GitSpawns, read: Callable[[], object]) -> object:
    before = spawns.count
    answer = read()
    assert spawns.count == before, "the lookup spawned git although no checkout changed"
    return answer


# ---------------------------------------------------------------------------
# The saving: ref moves keep the answer
# ---------------------------------------------------------------------------


def test_a_ref_move_keeps_the_holder_answer_without_a_process(repo: Path, tmp_path: Path, spawns: GitSpawns) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    with git_read_cache_scope():
        held = non_lane_checkout_holding_branch(repo, "side")
        assert _resolved(held) == linked.resolve()
        _git(linked, "commit", "-q", "--allow-empty", "-m", "advance the held branch")  # moves refs/heads/side
        _git(repo, "update-ref", "refs/heads/other", "side")  # moves a branch no checkout holds
        _git(repo, "branch", "-D", "spare")  # deletes a branch
        _git(repo, "update-ref", "refs/spec-kitty/lane-tip/side", "side")  # a bookkeeping ref
        assert _free(spawns, lambda: non_lane_checkout_holding_branch(repo, "side")) == held
        assert _free(spawns, lambda: read_worktree_registry(repo)) == _git_says_registry(repo)
        _assert_matches_git(repo, "side", "other", "main")


# ---------------------------------------------------------------------------
# No stale holder: every mutation that moves a checkout re-asks git
# ---------------------------------------------------------------------------


def test_a_checkout_switch_in_the_holder_is_seen(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    with git_read_cache_scope():
        _assert_matches_git(repo, "side", "other")
        _git(linked, "switch", "-q", "other")
        assert non_lane_checkout_holding_branch(repo, "side") is None
        _assert_matches_git(repo, "side", "other")
        _git(linked, "switch", "-q", "--detach")
        assert non_lane_checkout_holding_branch(repo, "other") is None
        _assert_matches_git(repo, "side", "other")


def test_a_checkout_switch_in_the_repository_root_checkout_is_seen(repo: Path) -> None:
    with git_read_cache_scope():
        assert _resolved(non_lane_checkout_holding_branch(repo, "main")) == repo.resolve()
        _git(repo, "switch", "-q", "side")
        assert non_lane_checkout_holding_branch(repo, "main") is None
        _assert_matches_git(repo, "main", "side")
        _git(repo, "switch", "-q", "main")
        _assert_matches_git(repo, "main", "side")


def test_worktree_add_move_remove_and_prune_are_seen(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    moved = tmp_path / "moved"
    with git_read_cache_scope():
        _assert_matches_git(repo, "side")
        _git(repo, "worktree", "add", "-q", str(linked), "side")
        _assert_matches_git(repo, "side")
        _git(repo, "worktree", "move", str(linked), str(moved))
        assert _resolved(non_lane_checkout_holding_branch(repo, "side")) == moved.resolve()
        _assert_matches_git(repo, "side")
        shutil.rmtree(moved)  # the checkout vanishes behind git's back, then is pruned
        _assert_matches_git(repo, "side")
        _git(repo, "worktree", "prune")
        _assert_matches_git(repo, "side")
        _git(repo, "worktree", "add", "-q", str(linked), "side")
        _git(repo, "worktree", "remove", "--force", str(linked))
        assert non_lane_checkout_holding_branch(repo, "side") is None
        _assert_matches_git(repo, "side")


def test_renaming_a_checked_out_branch_is_seen(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    with git_read_cache_scope():
        _assert_matches_git(repo, "side")
        _git(linked, "branch", "-m", "side", "renamed")
        assert non_lane_checkout_holding_branch(repo, "side") is None
        assert _resolved(non_lane_checkout_holding_branch(repo, "renamed")) == linked.resolve()
        _assert_matches_git(repo, "side", "renamed")


def test_retargeting_a_symbolic_branch_a_checkout_follows_is_seen(repo: Path, tmp_path: Path) -> None:
    """``HEAD`` -> ``refs/heads/alias`` -> ``refs/heads/side``: git reports the end of the chain."""
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", "--detach", str(linked))
    _git(repo, "symbolic-ref", "refs/heads/alias", "refs/heads/side")
    _git(linked, "symbolic-ref", "HEAD", "refs/heads/alias")
    with git_read_cache_scope():
        _assert_matches_git(repo, "alias", "side", "other")
        _git(repo, "symbolic-ref", "refs/heads/alias", "refs/heads/other")  # no HEAD file changes
        _assert_matches_git(repo, "alias", "side", "other")


def test_a_lane_worktree_taking_the_branch_is_never_named(repo: Path) -> None:
    lane = repo / ".worktrees" / "demo-lane-a"
    with git_read_cache_scope():
        assert non_lane_checkout_holding_branch(repo, "side") is None
        _git(repo, "worktree", "add", "-q", str(lane), "side")
        assert _git_says_holder(repo, "side") is not None
        assert non_lane_checkout_holding_branch(repo, "side") is None  # a lane worktree never holds it
        _git(lane, "switch", "-q", "other")
        assert non_lane_checkout_holding_branch(repo, "side") is None
        assert read_worktree_registry(repo) == _git_says_registry(repo)


def test_the_commit_remedy_names_the_current_holder(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    with git_read_cache_scope():
        assert _resolved(remedy_holder_of_ref(repo, repo, "side")) == linked.resolve()
        _git(linked, "switch", "-q", "other")
        assert remedy_holder_of_ref(repo, repo, "side") is None
        assert _resolved(remedy_holder_of_ref(repo, repo, "other")) == linked.resolve()


def test_a_failed_listing_is_never_stored(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A listing git refuses once (a transient failure) is asked again, by every reader of the shared listing."""
    from specify_cli.coordination import surface_resolver
    from specify_cli.coordination.surface_resolver import WorktreeRegistryUnavailable
    from specify_cli.git import ref_advance

    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    real_run: Any = subprocess.run
    failures = {"left": 3}

    def _flaky(args: list[str], *rest: object, **kwargs: object) -> object:
        if "worktree" in args and failures["left"] > 0:
            failures["left"] -= 1
            return subprocess.CompletedProcess(args, 128, "", "fatal: transient")
        return real_run(args, *rest, **kwargs)

    monkeypatch.setattr(surface_resolver.subprocess, "run", _flaky)
    with git_read_cache_scope():
        with pytest.raises(ref_advance.RefAdvanceError):  # the ref-advance reader shares the key
            ref_advance._list_worktrees(repo, None)
        assert non_lane_checkout_holding_branch(repo, "side") is None  # refused: fail closed
        with pytest.raises(WorktreeRegistryUnavailable):
            read_worktree_registry(repo)
        assert _resolved(non_lane_checkout_holding_branch(repo, "side")) == linked.resolve()  # asked again, not replayed
        assert read_worktree_registry(repo) == _git_says_registry(repo)


# ---------------------------------------------------------------------------
# The planning-branch verdict (#7980) never serves a stale holder
# ---------------------------------------------------------------------------


def _covered_mission(repo: Path) -> Path:
    meta = {
        "mission_id": _MISSION_ID,
        "mission_slug": _DIR,
        "topology": "lanes_with_coord",
        "topology_source": "explicit",
        "target_branch": _TARGET,
        "coordination_branch": f"kitty/mission-{_DIR}",
    }
    _git(repo, "switch", "-q", "-c", _TARGET)
    composed = repo / "kitty-specs" / _DIR
    composed.mkdir(parents=True)
    (composed / "meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "meta on the planning branch")
    _git(repo, "switch", "-q", "main")
    composed.mkdir(parents=True)
    (composed / "meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")  # the root's untracked copy
    return composed


def test_the_planning_verdict_follows_its_holder_through_switches(repo: Path, tmp_path: Path, spawns: GitSpawns) -> None:
    composed = _covered_mission(repo)
    holder = tmp_path / "holder"
    _git(repo, "worktree", "add", "-q", str(holder), _TARGET)
    with git_read_cache_scope():
        assert explicit_planning_verdict(repo, composed).kind is HolderKind.HELD
        _git(holder, "commit", "-q", "--allow-empty", "-m", "planning work")  # a ref move only
        assert _free(spawns, lambda: explicit_planning_verdict(repo, composed).kind) is HolderKind.HELD

        _git(holder, "switch", "-q", "--detach")  # nobody holds the planning branch now
        assert explicit_planning_verdict(repo, composed).kind is HolderKind.UNHELD
        with pytest.raises(PlanningMetaNotCheckedOutError):
            explicit_primary_dir(repo, composed)

        _git(holder, "switch", "-q", _TARGET)
        assert explicit_primary_dir(repo, composed) == holder / "kitty-specs" / _DIR

        _git(repo, "worktree", "remove", "--force", str(holder))
        _git(repo, "stash", "push", "-q", "--include-untracked")  # the root's copy would block the switch
        _git(repo, "switch", "-q", _TARGET)
        assert explicit_planning_verdict(repo, composed).kind is HolderKind.ROOT
