"""#8083: every lane-cleanup path keeps a lane's unlanded work when a merge driver keeps the target's bytes.

The setup the absorption proofs used to accept: a committed ``p.txt merge=<driver>`` attribute,
a clone-local ``merge.<driver>.driver true``, and a lane and its landing ref that both edit
``p.txt`` -- the lane's edit is on no landing ref. Each cleanup entry runs against a real
repository with a bare ``origin``:

* ``spec-kitty doctor workspaces --prune`` (the CLI): a plain worktree, the plain proof;
* ``accept --mode pr``'s cleanup (``pr_mode_lane_cleanup``, the function accept calls): a Mission
  lane against the pushed PR head, the Mission-bookkeeping proof;
* ``consolidate``'s lane cleanup (``lane_cleanup.apply`` with the ``GuardedLaneRemover`` and the
  ``LocalTargetAtPass`` landing ``phase_teardown`` builds): a Mission lane against the local target.

Each case asserts the outcome that matters -- the lane's commit is still on a ref -- and that the
lane is kept, never removed on a driver's say-so. Before #8083 the lane was removed and its tip
survived only under ``refs/spec-kitty/discarded/<branch>``.
"""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from specify_cli.acceptance import pr_mode_lane_cleanup
from specify_cli.cli.commands import doctor as doctor_module
from specify_cli.consolidation.lane_cleanup import GuardedLaneRemover, LaneCleanupOutcome, LaneRetention, LocalTargetAtPass, apply, plan_lane_cleanup
from specify_cli.coordination.coherence import NothingIsResidue
from specify_cli.lanes.compute import lane_created_branch
from specify_cli.lanes.models import ExecutionLane, LanesManifest
from specify_cli.lanes.persistence import write_lanes_json
from specify_cli.lanes.worktree_allocator import predict_lane_worktree
from specify_cli.workspace import process_probe
from specify_cli.workspace.process_probe import ProcessProbeResult

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_SLUG = "drv-01ABCDEF"
_MISSION_BRANCH = f"kitty/mission-{_SLUG}"
_DRIVERS = pytest.mark.parametrize("driver", ["ours", "x"], ids=["merge-ours-driver", "custom-x-driver"])


def _git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    assert result.returncode == 0, f"git {' '.join(args)}: {result.stderr}"
    return result.stdout.strip()


def _edit(cwd: Path, content: str, message: str) -> str:
    (cwd / "p.txt").write_text(content, encoding="utf-8")
    _git(cwd, "commit", "-q", "-am", message)
    return _git(cwd, "rev-parse", "HEAD")


def _idle(_paths: Sequence[Path]) -> ProcessProbeResult:
    return ProcessProbeResult(available=True)


@pytest.fixture(autouse=True)
def _no_global_git_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty = tmp_path / "empty.gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))


def _repo(tmp_path: Path, driver: str) -> Path:
    """``main`` pushed to a bare ``origin``, with ``p.txt merge=<driver>`` committed and the driver configured."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "T"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    (root / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    (root / ".gitattributes").write_text(f"p.txt merge={driver}\n", encoding="utf-8")
    (root / "p.txt").write_text("a\nb\nc\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    _git(root, "remote", "add", "origin", str(origin))
    _git(root, "push", "-q", "-u", "origin", "main")
    _git(root, "config", f"merge.{driver}.driver", "true")
    return root


def _assert_kept_on_a_ref(root: Path, branch: str, tip: str) -> None:
    holders = _git(root, "for-each-ref", "--contains", tip, "--format=%(refname)").splitlines()
    assert holders, f"the lane's unlanded commit {tip} is on no ref"
    assert f"refs/heads/{branch}" in holders, f"#8083: the lane must be kept, not removed on a driver's say-so; refs holding it: {holders}"


# --- doctor workspaces --prune (CLI, plain proof) ------------------------------------------------


@_DRIVERS
def test_doctor_workspaces_prune_keeps_a_worktree_a_driver_would_call_landed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, driver: str) -> None:
    root = _repo(tmp_path, driver)
    branch = "lane-work"
    worktree = root / ".worktrees" / branch
    _git(root, "worktree", "add", "-q", "-b", branch, str(worktree), "main")
    tip = _edit(worktree, "a\nLANE\nc\n", "lane edit")
    _edit(root, "a\nTARGET\nc\n", "target edit")
    _git(root, "push", "-q", "origin", "main")
    _git(root, "fetch", "-q", "origin")
    monkeypatch.setattr(doctor_module, "locate_project_root", lambda *a, **k: root)
    monkeypatch.setattr(process_probe, "processes_with_cwd_under", _idle)
    monkeypatch.chdir(root)

    result = CliRunner().invoke(doctor_module.app, ["workspaces", "--prune"])

    assert result.exit_code in (0, 1), result.output
    _assert_kept_on_a_ref(root, branch, tip)
    assert worktree.exists(), result.output


# --- accept --mode pr cleanup and consolidate cleanup (Mission lane, bookkeeping proof) -----------


def _mission(tmp_path: Path, driver: str) -> tuple[Path, Path, LanesManifest, Path, str]:
    """One Mission lane editing ``p.txt``; the Mission branch edits it too and is pushed (the PR head)."""
    root = _repo(tmp_path, driver)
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
    tip = _edit(worktree, "a\nLANE\nc\n", "lane edit")
    return root, feature_dir, manifest, worktree, tip


@_DRIVERS
def test_accept_pr_mode_cleanup_keeps_a_lane_a_driver_would_call_landed(tmp_path: Path, driver: str) -> None:
    root, feature_dir, manifest, worktree, tip = _mission(tmp_path, driver)
    head = tmp_path / "pr-head"
    _git(root, "worktree", "add", "-q", str(head), _MISSION_BRANCH)
    _edit(head, "a\nPR-HEAD\nc\n", "the PR head's own edit")
    _git(head, "push", "-q", "origin", _MISSION_BRANCH)
    _git(root, "fetch", "-q", "origin")

    report = pr_mode_lane_cleanup(root, feature_dir, _MISSION_BRANCH, canceled_wp_ids=frozenset(), defer_to_consolidate=False, probe=_idle)

    assert report is not None
    (result,) = report.results
    assert result.outcome is not LaneCleanupOutcome.REMOVED, result
    _assert_kept_on_a_ref(root, lane_created_branch(manifest, "lane-a"), tip)
    assert worktree.exists()


@_DRIVERS
def test_consolidate_lane_cleanup_keeps_a_lane_a_driver_would_call_landed(tmp_path: Path, driver: str) -> None:
    root, _feature_dir, manifest, worktree, tip = _mission(tmp_path, driver)
    passed = _edit(root, "a\nTARGET\nc\n", "the target's own edit")
    remover = GuardedLaneRemover(root, context=NothingIsResidue(), probe=_idle, mission_slug=_SLUG)

    report = apply(
        plan_lane_cleanup(manifest, repo_root=root),
        remover,
        landing=LocalTargetAtPass(target_ref="main", passed_sha=passed),
        retention=LaneRetention(),
    )

    (result,) = report.results
    assert result.outcome is not LaneCleanupOutcome.REMOVED, result
    _assert_kept_on_a_ref(root, lane_created_branch(manifest, "lane-a"), tip)
    assert worktree.exists()
