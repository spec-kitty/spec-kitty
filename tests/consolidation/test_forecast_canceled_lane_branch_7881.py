"""The ``--dry-run`` forecast skips a fully-canceled lane, as the real run does (#7881).

doc-kitty Mission ``subprocessor-catalog-01M84X07``: WP07, the only work package of lane-f,
was canceled with no work, and ``accept``'s cleanup removed the never-pushed lane-f branch.
``lanes.json`` still lists lane-f. The real ``consolidate`` skips a lane whose every work
package is canceled with provenance (``phase_advance``, the #2945 lane skip), and the claim's
lane readers skip it too (``claim_inputs.live_lane_tips``). The forecast's content check did
not: it put every lane's branch into its landing refs, so ``git rev-list <target>..<lane-f>``
failed with "unknown revision" and the dry run refused the Mission (fail-closed) although the
real run lands it.

The contract pinned here, on the #2945 fixture (a mixed lane with a survivor and a
fully-canceled lane): the forecast passes when the fully-canceled lane's branch is absent,
both when it never existed and when it existed and was deleted, and it does not judge such a
lane's own commits, which the real run never lands; it still refuses when the absent branch
belongs to a lane that holds an approved work package.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import typer

from specify_cli.cli.commands.consolidate import _run_lane_based_consolidation
from specify_cli.consolidation import forecast
from specify_cli.consolidation.config import MergeStrategy
from tests.consolidation.test_merge_canceled_wp import (
    COORD_BRANCH,
    LANE_ALL_CANCELED,
    LANE_MIXED,
    MISSION_SLUG,
    SURVIVOR_CODE,
    _bootstrap_coord_mission,
    _branch_exists,
    _file_on_branch,
    _git,
    _init_git_repo,
    _merge_external_mocks,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.non_sandbox]

_CANCELED_LANE_BRANCH = f"kitty/mission-{MISSION_SLUG}-{LANE_ALL_CANCELED}"
_MIXED_LANE_BRANCH = f"kitty/mission-{MISSION_SLUG}-{LANE_MIXED}"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    _init_git_repo(root)
    _bootstrap_coord_mission(root)
    return root


def _forecast(repo: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, object]]:
    """Run the real dry-run forecast on the fixture Mission; return its exit code and JSON payload."""
    exit_code = 0
    try:
        forecast.run_dry_run_forecast(
            repo_root=repo,
            resolved_feature=MISSION_SLUG,
            resolved_target_branch="main",
            resolved_strategy=MergeStrategy.SQUASH,
            delete_branch=None,
            remove_worktree=None,
            push=False,
            json_output=True,
        )
    except typer.Exit as exc:
        exit_code = int(exc.exit_code or 0)
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return exit_code, json.loads(lines[-1])


def test_forecast_passes_when_a_fully_canceled_lane_branch_never_existed(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert not _branch_exists(repo, _CANCELED_LANE_BRANCH), "precondition: the fully-canceled lane has no branch"

    exit_code, payload = _forecast(repo, capsys)

    assert exit_code == 0, payload
    assert "error" not in payload, payload


def test_forecast_passes_after_accept_deleted_a_fully_canceled_lane_branch(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The #7881 shape: the lane branch existed (cut, no work), then ``accept``'s cleanup deleted it."""
    _git(repo, "branch", _CANCELED_LANE_BRANCH, COORD_BRANCH)
    _git(repo, "branch", "-D", _CANCELED_LANE_BRANCH)

    exit_code, payload = _forecast(repo, capsys)

    assert exit_code == 0, payload
    assert "error" not in payload, payload
    assert "unknown revision" not in str(payload.get("error", "")), payload


def test_forecast_still_refuses_when_a_lane_with_an_approved_wp_lost_its_branch(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The skip is for fully-canceled lanes only: a missing branch of a lane with approved work stays fail-closed."""
    _git(repo, "branch", "-D", _MIXED_LANE_BRANCH)

    exit_code, payload = _forecast(repo, capsys)

    assert exit_code == 1, payload
    assert payload.get("error_code") == forecast.CLAIM_REFUSED_FORECAST, payload
    assert _MIXED_LANE_BRANCH in str(payload.get("error", "")), payload


def test_forecast_passes_when_a_fully_canceled_lane_branch_holds_its_own_commits(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The real run never integrates a fully-canceled lane, so the forecast does not judge its commits either.

    Before #7881 the forecast scanned this branch and reported its commit as belonging to no
    approved work package, a refusal the real run never makes.
    """
    _git(repo, "branch", _CANCELED_LANE_BRANCH, COORD_BRANCH)
    _git(repo, "checkout", "-q", _CANCELED_LANE_BRANCH)
    (repo / "src").mkdir(exist_ok=True)
    (repo / "src" / "never_built.py").write_text("ABANDONED = True\n", encoding="utf-8")
    _git(repo, "add", "src/never_built.py")
    _git(repo, "commit", "-qm", "wip: canceled work")
    _git(repo, "checkout", "-q", "main")

    exit_code, payload = _forecast(repo, capsys)

    assert exit_code == 0, payload


def test_real_run_lands_after_accept_deleted_a_fully_canceled_lane_branch(repo: Path) -> None:
    """The real run on the #7881 shape lands the survivor, so the forecast above previews what it does."""
    _git(repo, "branch", _CANCELED_LANE_BRANCH, COORD_BRANCH)
    _git(repo, "branch", "-D", _CANCELED_LANE_BRANCH)

    with _merge_external_mocks():
        _run_lane_based_consolidation(
            repo_root=repo,
            mission_slug=MISSION_SLUG,
            push=False,
            delete_branch=False,
            remove_worktree=False,
            strategy=MergeStrategy.SQUASH,
            allow_sparse_checkout=True,
        )

    assert _file_on_branch(repo, "main", SURVIVOR_CODE)
    assert not _file_on_branch(repo, "main", "src/never_built.py")
