"""Unit cells for #7940: which mission-branch commits the orchestrator call did not make, and the refusal."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from specify_cli.lanes.models import ExecutionLane, LanesManifest
from specify_cli.orchestrator_api.consolidation import (
    MergeTeardownRefused,
    MissionBranchWindow,
    _foreign_mission_branch_commits,
    _refuse_foreign_mission_branch_commits,
)

pytestmark = [pytest.mark.git_repo, pytest.mark.fast]

_BRANCH = "kitty/mission-unit-01M7940U"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(f"{name}\n", encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-qm", name)
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _git(root, "config", "commit.gpgsign", "false")
    _commit(root, "seed")
    _git(root, "checkout", "-qb", _BRANCH)
    return root


def _manifest() -> LanesManifest:
    return LanesManifest(
        version=1,
        mission_slug="unit-01M7940U",
        mission_id="unit-01M7940U",
        mission_branch=_BRANCH,
        target_branch="main",
        lanes=[ExecutionLane(lane_id="lane-a", wp_ids=("WP01",), write_scope=(), predicted_surfaces=(), depends_on_lanes=(), parallel_group=0)],
        computed_at="2026-01-01T00:00:00+00:00",
        computed_from="test",
    )


def test_only_commits_no_own_advance_made_are_foreign(repo: Path) -> None:
    start = _git(repo, "rev-parse", "HEAD")
    own = _commit(repo, "own")
    foreign = _commit(repo, "foreign")
    window = MissionBranchWindow(start_tip=start, own_advances=((_BRANCH, start, own), ("main", "a" * 40, "b" * 40)))

    assert _foreign_mission_branch_commits(repo, _BRANCH, window, foreign) == [foreign]


def test_an_advance_named_by_its_full_ref_counts_as_own(repo: Path) -> None:
    start = _git(repo, "rev-parse", "HEAD")
    own = _commit(repo, "own")

    window = MissionBranchWindow(start_tip=start, own_advances=((f"refs/heads/{_BRANCH}", start, own),))

    assert _foreign_mission_branch_commits(repo, _BRANCH, window, own) == []


def test_an_unborn_old_side_counts_from_the_start_tip(repo: Path) -> None:
    """``advance_branch_ref`` reports an unborn ref as the zero OID: counted from the start tip, never all history."""
    start = _git(repo, "rev-parse", "HEAD")
    own = _commit(repo, "own")
    foreign = _commit(repo, "foreign")
    window = MissionBranchWindow(start_tip=start, own_advances=((_BRANCH, "0" * 40, own),))

    assert _foreign_mission_branch_commits(repo, _BRANCH, window, foreign) == [foreign]


def test_no_start_tip_or_an_unmoved_branch_has_nothing_foreign(repo: Path) -> None:
    tip = _git(repo, "rev-parse", "HEAD")

    assert _foreign_mission_branch_commits(repo, _BRANCH, MissionBranchWindow(start_tip=None), tip) == []
    assert _foreign_mission_branch_commits(repo, _BRANCH, MissionBranchWindow(start_tip=tip), tip) == []


def test_the_refusal_names_the_commits_keeps_the_code_and_caps_the_list(repo: Path) -> None:
    start = _git(repo, "rev-parse", "HEAD")
    shas = [_commit(repo, f"foreign-{i}") for i in range(22)]

    with pytest.raises(MergeTeardownRefused) as refused:
        _refuse_foreign_mission_branch_commits(repo, _manifest(), MissionBranchWindow(start_tip=start), shas[-1])

    message = str(refused.value)
    assert refused.value.error_code == "COORD_MOVED_AFTER_LANDING"
    assert shas[0][:12] in message and "(and 2 more)" in message
    assert "NOT deleted" in message and f"git log main..{_BRANCH}" in message
    assert message.endswith("Error code: COORD_MOVED_AFTER_LANDING.")


def test_no_refusal_when_every_commit_is_the_calls_own(repo: Path) -> None:
    start = _git(repo, "rev-parse", "HEAD")
    own = _commit(repo, "own")

    _refuse_foreign_mission_branch_commits(repo, _manifest(), MissionBranchWindow(start_tip=start, own_advances=((_BRANCH, start, own),)), own)


def test_the_refusal_separates_commits_carried_into_the_landing_from_later_ones(repo: Path) -> None:
    start = _git(repo, "rev-parse", "HEAD")
    carried = _commit(repo, "carried")
    landing = carried
    after = _commit(repo, "after")

    with pytest.raises(MergeTeardownRefused) as refused:
        _refuse_foreign_mission_branch_commits(repo, _manifest(), MissionBranchWindow(start_tip=start, landed_source=landing), after)

    message = " ".join(str(refused.value).split())
    assert f"{carried[:12]} landed on 'main' as part of this merge without review" in message
    assert f"{after[:12]} came after the landing and is not on 'main'" in message


def test_an_unproven_landing_source_names_every_foreign_commit_as_possibly_carried(repo: Path) -> None:
    """The branch moved during the integration (``source_sha`` is ``None``): never claim a commit stayed off the target."""
    start = _git(repo, "rev-parse", "HEAD")
    foreign = _commit(repo, "foreign")

    with pytest.raises(MergeTeardownRefused) as refused:
        _refuse_foreign_mission_branch_commits(repo, _manifest(), MissionBranchWindow(start_tip=start, landed_source=None), foreign)

    message = " ".join(str(refused.value).split())
    assert f"{foreign[:12]} may have landed on 'main' as part of this merge without review" in message
    assert "came after the landing" not in message
