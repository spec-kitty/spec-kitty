"""#7302 item 2: a commit only a worktree's own refs hold survives that worktree's removal and ``git gc``.

``git worktree remove`` deletes the worktree's ``refs/worktree/*`` and ``refs/bisect/*`` with it;
a commit nothing else reaches is then unreachable, and ``git gc --prune=now`` deletes it. Every
removal path that goes through the destructive guard is run for real against a repository with a
bare ``origin``:

* ``spec-kitty doctor workspaces --prune`` (the CLI);
* ``accept --mode pr``'s cleanup (``pr_mode_lane_cleanup``, the function ``accept`` calls);
* ``consolidate``'s lane cleanup (``lane_cleanup.apply`` with the ``GuardedLaneRemover`` and the
  ``LocalTargetAtPass`` landing ``phase_teardown`` builds);
* the retained-branch / discard leg (``MainTodayRemover``, plain ``guarded_worktree_remove``);
* ``implement``'s leftover-worktree removal after a planning-commit conflict.

Then ``git gc --prune=now`` runs, the commit is looked up, and the printed restore line is run as
printed.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from specify_cli.acceptance import pr_mode_lane_cleanup
from specify_cli.cli.commands import doctor as doctor_module
from specify_cli.consolidation.lane_cleanup import (
    GuardedLaneRemover,
    LaneCleanupItem,
    LaneRetention,
    LocalTargetAtPass,
    MainTodayRemover,
    apply,
    plan_lane_cleanup,
)
from specify_cli.coordination.coherence import NothingIsResidue
from specify_cli.lanes import worktree_allocator
from specify_cli.lanes.compute import lane_created_branch
from specify_cli.lanes.models import ExecutionLane, LanesManifest
from specify_cli.lanes.persistence import write_lanes_json
from specify_cli.lanes.worktree_allocator import predict_lane_worktree
from specify_cli.workspace import process_probe
from specify_cli.workspace.process_probe import ProcessProbeResult

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_SLUG = "pwr-01ABCDEF"
_MISSION_BRANCH = f"kitty/mission-{_SLUG}"
_REFS = pytest.mark.parametrize("ref", ["refs/worktree/wip", "refs/bisect/good-wip"], ids=["refs-worktree", "refs-bisect"])


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    assert result.returncode == 0, f"git {' '.join(args)}: {result.stderr}"
    return result.stdout.strip()


def _idle(_paths: Sequence[Path]) -> ProcessProbeResult:
    return ProcessProbeResult(available=True)


@pytest.fixture(autouse=True)
def _no_global_git_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))


def _repo(tmp_path: Path) -> Path:
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "T"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    (root / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    (root / "base.txt").write_text("base\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "remote", "add", "origin", str(origin))
    _git(root, "push", "-q", "-u", "origin", "main")
    return root


def _hold_only_in(worktree: Path, ref: str) -> str:
    """A commit that only ``ref``, a per-worktree ref of ``worktree``, holds: no branch, no reflog."""
    sha = _git(worktree, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "work only this worktree's ref holds")
    _git(worktree, "update-ref", ref, sha)
    return sha


def _exists_after_gc(root: Path, sha: str) -> bool:
    _git(root, "gc", "-q", "--prune=now")
    return subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=root, check=False).returncode == 0


def _assert_kept_and_restorable(root: Path, sha: str, text: str) -> None:
    assert _exists_after_gc(root, sha), f"#7302: the commit only the worktree's ref held is gone after the removal and gc\n{text[-3000:]}"
    restore = re.search(r"restore it with `(git branch \S+ \S+)`", text)
    assert restore is not None, text[-3000:]
    command = shlex.split(restore.group(1))
    subprocess.run(command, cwd=root, check=True, capture_output=True)
    assert _git(root, "rev-parse", f"refs/heads/{command[2]}") == sha


# --- doctor workspaces --prune (CLI) -------------------------------------------------------------


@_REFS
def test_doctor_workspaces_prune(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ref: str) -> None:
    root = _repo(tmp_path)
    worktree = root / ".worktrees" / "landed"
    _git(root, "worktree", "add", "-q", "-b", "landed", str(worktree), "main")
    (worktree / "landed.txt").write_text("landed\n", encoding="utf-8")
    _git(worktree, "add", "landed.txt")
    _git(worktree, "commit", "-q", "-m", "landed work")
    _git(root, "merge", "-q", "--ff-only", "landed")
    _git(root, "push", "-q", "origin", "main")
    _git(root, "fetch", "-q", "origin")
    sha = _hold_only_in(worktree, ref)
    monkeypatch.setattr(doctor_module, "locate_project_root", lambda *a, **k: root)
    monkeypatch.setattr(process_probe, "processes_with_cwd_under", _idle)
    monkeypatch.chdir(root)

    result = CliRunner().invoke(doctor_module.app, ["workspaces", "--prune"], env={"COLUMNS": "2000"})

    assert not worktree.exists(), f"fixture: the landed worktree is pruned\n{result.output}"
    _assert_kept_and_restorable(root, sha, result.output)


# --- consolidate lane cleanup, accept --mode pr cleanup, the discard leg ---------------------------


def _mission(tmp_path: Path) -> tuple[Path, Path, LanesManifest, Path]:
    root = _repo(tmp_path)
    manifest = LanesManifest(
        version=1,
        mission_slug=_SLUG,
        mission_id="01ABCDEF" + "0" * 18,
        mission_branch=_MISSION_BRANCH,
        target_branch="main",
        lanes=[ExecutionLane(lane_id="lane-a", wp_ids=("WP01",), write_scope=(), predicted_surfaces=(), depends_on_lanes=(), parallel_group=0)],
        computed_at="2026-12-11T00:00:00+00:00",
        computed_from="test",
    )
    feature_dir = root / "kitty-specs" / _SLUG
    feature_dir.mkdir(parents=True)
    write_lanes_json(feature_dir, manifest)
    _git(root, "branch", _MISSION_BRANCH)
    worktree = Path(predict_lane_worktree(root, _SLUG, "lane-a")[0])
    _git(root, "worktree", "add", "-q", "-b", lane_created_branch(manifest, "lane-a"), str(worktree), _MISSION_BRANCH)
    (worktree / "lane.txt").write_text("lane work\n", encoding="utf-8")
    _git(worktree, "add", "lane.txt")
    _git(worktree, "commit", "-q", "-m", "lane work")
    return root, feature_dir, manifest, worktree


def _lines(report_lines: list[str]) -> str:
    return "\n".join(report_lines)


@_REFS
def test_consolidate_lane_cleanup(tmp_path: Path, ref: str) -> None:
    root, _feature_dir, manifest, worktree = _mission(tmp_path)
    _git(root, "merge", "-q", "--no-ff", "-m", "land the lane", lane_created_branch(manifest, "lane-a"))
    sha = _hold_only_in(worktree, ref)

    report = apply(
        plan_lane_cleanup(manifest, repo_root=root),
        GuardedLaneRemover(root, context=NothingIsResidue(), probe=_idle, mission_slug=_SLUG),
        landing=LocalTargetAtPass(target_ref="main", passed_sha=_git(root, "rev-parse", "main")),
        retention=LaneRetention(),
    )

    assert not worktree.exists(), _lines(report.render_lines())
    _assert_kept_and_restorable(root, sha, _lines(report.render_lines()))


@_REFS
def test_accept_pr_mode_cleanup(tmp_path: Path, ref: str) -> None:
    root, feature_dir, manifest, worktree = _mission(tmp_path)
    head = tmp_path / "pr-head"
    _git(root, "worktree", "add", "-q", str(head), _MISSION_BRANCH)
    _git(head, "merge", "-q", "--no-ff", "-m", "fold lane-a", lane_created_branch(manifest, "lane-a"))
    _git(head, "push", "-q", "origin", _MISSION_BRANCH)
    _git(root, "fetch", "-q", "origin")
    sha = _hold_only_in(worktree, ref)

    report = pr_mode_lane_cleanup(root, feature_dir, _MISSION_BRANCH, canceled_wp_ids=frozenset(), defer_to_consolidate=False, probe=_idle)

    assert report is not None
    assert not worktree.exists(), _lines(report.render_lines())
    _assert_kept_and_restorable(root, sha, _lines(report.render_lines()))


@_REFS
def test_discard_leg_plain_guarded_removal(tmp_path: Path, ref: str) -> None:
    root, _feature_dir, manifest, worktree = _mission(tmp_path)
    sha = _hold_only_in(worktree, ref)
    item = LaneCleanupItem(lane_id="lane-a", worktree=worktree, branch=None, expected_tip=None)

    report = apply((item,), MainTodayRemover(root, context=NothingIsResidue(), probe=_idle), landing=None, retention=LaneRetention())

    assert not worktree.exists(), _lines(report.render_lines())
    _assert_kept_and_restorable(root, sha, _lines(report.render_lines()))


@_REFS
def test_implement_leftover_worktree_removal(tmp_path: Path, ref: str, capsys: pytest.CaptureFixture[str]) -> None:
    root, _feature_dir, _manifest, worktree = _mission(tmp_path)
    sha = _hold_only_in(worktree, ref)
    remove: Callable[[Path, Path, str], None] = worktree_allocator._remove_lane_worktree

    remove(root, worktree, _SLUG)

    assert not worktree.exists()
    _assert_kept_and_restorable(root, sha, capsys.readouterr().out)


# --- git worktree prune of a worktree whose directory is already gone ------------------------------


@_REFS
def test_prune_of_a_vanished_worktree(tmp_path: Path, ref: str) -> None:
    """The prune deletes the admin directory that still holds the vanished worktree's own refs."""
    from specify_cli.git.destructive_guard import guarded_worktree_prune

    root, _feature_dir, _manifest, worktree = _mission(tmp_path)
    sha = _hold_only_in(worktree, ref)
    subprocess.run(["rm", "-rf", str(worktree)], check=True)

    kept = guarded_worktree_prune(root)

    assert str(worktree) not in _git(root, "worktree", "list", "--porcelain")
    _assert_kept_and_restorable(root, sha, "\n".join(record.line() for record in kept or ()))
