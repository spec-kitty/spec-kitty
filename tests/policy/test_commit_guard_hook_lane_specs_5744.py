"""#5744: the pre-commit hook refuses a lane's kitty-specs write, but not a merge that brings one.

The 2026-10-27 report: spec-kitty's own coordination-to-lane sync merges carry
``kitty-specs/`` content through the same hook, so refusing lane writes at commit
time must not refuse a merge. ``move-task`` stays the judge of a merged result.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from specify_cli.policy import commit_guard_hook

pytestmark = [pytest.mark.git_repo]

LANE = "kitty/mission-demo-lane-a"
SPEC = "kitty-specs/demo/spec.md"


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=check)


@pytest.fixture
def lane_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "kitty/mission-demo")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "T")
    _git(repo, "config", "commit.gpgsign", "false")
    (repo / "src").mkdir()
    (repo / "src/app.py").write_text("x = 1\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", LANE)
    monkeypatch.chdir(repo)
    return repo


def _stage_spec(repo: Path, text: str) -> None:
    path = repo / SPEC
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    _git(repo, "add", SPEC)


def test_a_lane_kitty_specs_write_is_refused_at_commit_time(lane_repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _stage_spec(lane_repo, "# written on the lane\n")
    assert commit_guard_hook.main() == 1
    assert SPEC in capsys.readouterr().err


def test_a_merge_bringing_kitty_specs_content_is_not_refused(lane_repo: Path) -> None:
    _git(lane_repo, "checkout", "-q", "kitty/mission-demo")
    _stage_spec(lane_repo, "# from the coordination branch\n")
    _git(lane_repo, "commit", "-q", "--no-verify", "-m", "coordination artifact")
    _git(lane_repo, "checkout", "-q", LANE)
    (lane_repo / "src/app.py").write_text("x = 2\n")
    _git(lane_repo, "commit", "-q", "-am", "lane work")
    _git(lane_repo, "merge", "--no-commit", "--no-ff", "kitty/mission-demo")
    assert _git(lane_repo, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0

    assert commit_guard_hook.main() == 0


def test_undoing_a_lane_change_is_not_refused(lane_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Restoring a file to the lane's merge-base (the gate's printed restore) is not a lane write."""
    from specify_cli.lanes import lane_specs_hygiene

    _git(lane_repo, "checkout", "-q", "kitty/mission-demo")
    _stage_spec(lane_repo, "# planned\n")
    _git(lane_repo, "commit", "-q", "--no-verify", "-m", "plan")
    _git(lane_repo, "branch", "-f", LANE)
    _git(lane_repo, "checkout", "-q", LANE)
    _git(lane_repo, "rm", "-q", SPEC)
    _git(lane_repo, "commit", "-q", "--no-verify", "-m", "lane deleted the spec")
    _git(lane_repo, "checkout", "-q", "kitty/mission-demo")
    (lane_repo / SPEC).write_text("# planned, amended later\n")
    _git(lane_repo, "commit", "-q", "--no-verify", "-am", "planning amends the spec")
    _git(lane_repo, "checkout", "-q", LANE)
    home = lane_specs_hygiene.LaneArtifactHome(branch="kitty/mission-demo", checkout=None, is_coordination=False, planning="kitty/mission-demo")
    monkeypatch.setattr(lane_specs_hygiene, "resolve_lane_artifact_home", lambda _root, _slug: home)

    merge_base = _git(lane_repo, "merge-base", "HEAD", "kitty/mission-demo").stdout.strip()
    _git(lane_repo, "restore", "--source", merge_base, "--staged", "--worktree", "--", SPEC)

    assert commit_guard_hook.main() == 0
