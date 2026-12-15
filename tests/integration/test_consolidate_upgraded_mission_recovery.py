"""A mission broken by a pre-fix upgrade consolidates through the real CLI (#5457, WP04).

Story 4 (AS-1/AS-2/AS-3) and Story 2 drive ``spec-kitty consolidate`` (the
pre-existing entry point) over the WP01 broken-state fixture: every lane branch
and the target carry their own divergent ``.kittify/metadata.yaml`` and the
identical ``.gitattributes`` line. The Story 5 controls run the same fixture
shapes with a genuine conflict and pin that it is still refused.

Each red assertion names the defect's exact text (``Merge of ... failed`` for
the lane, the stale refusal, or ``TARGET_BRANCH_CONTENT_CONFLICT`` naming
``.kittify/metadata.yaml``) before it checks the exit code.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from pathlib import Path
from typing import Literal

import pytest

from tests._meta_write_support import record_fixture_acceptance
from tests.integration.target_owned_fixtures import (
    DECISION_INDEX_GITATTRIBUTES_LINE,
    GITATTRIBUTES_PATH,
    LanesProject,
    build_older_version_lanes_project,
    commit_broken_upgrade_state,
    commit_file_on_branch,
    gitattributes_blob,
    metadata_blob,
    output_names_merge_failed,
    output_names_stale_metadata_refusal,
    output_names_target_content_conflict,
    stamp_approvals,
)
from tests.terminus.canceled_dependency_support import _approve

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.slow]

_SHARED_SOURCE = "src/shared.py"

#: The stale refusal the CLI renders for the Story 5 AS-1 control (whitespace-normalised: the
#: console wraps at its width). lane-a is consolidated first, so the overlap comes from it: the
#: refusal names lane-a's branch, which the run's rollback never moves (#7755), and starts with
#: the reopen step an approved work package needs (#7754). No lane worktree exists, so no in-run
#: auto-rebase ran, and the refusal says so before naming lane-a (#7886, FR-003). It never prints a
#: merge of the Mission branch, which the rollback restores without lane-a's change (CLAUDE.md, #7311).
_GITATTRIBUTES_STALE_REFUSAL = (
    "✗ lane-b: Lane lane-b is stale: overlapping files ['.gitattributes']. "
    "Lane lane-b has no lane checkout, so no in-run auto-rebase ran onto kitty/mission-target-owned-01M5457A. "
    "The overlapping change comes from lane lane-a (branch kitty/mission-target-owned-01M5457A-lane-a), "
    "consolidated into kitty/mission-target-owned-01M5457A ahead of it. "
)
_GITATTRIBUTES_STALE_REMEDY = (
    "spec-kitty agent tasks move-task WP02 --to planned --review-feedback-file <file> --mission target-owned-01M5457A. "
    # WP07 (ruling DM-01M88RZDBP57ZTYJHC5NP0ZH4R): the sibling lane is incorporated at its approval stamp, one command per line.
    "Then run, in order, naming yourself as <agent> (the first command claims WP02 again; each incorporation merges "
    "that sibling lane at its approval stamp, never its live tip): "
    "spec-kitty agent action implement WP02 --mission target-owned-01M5457A --agent <agent> "
    "spec-kitty agent action implement WP02 --mission target-owned-01M5457A --incorporate lane-a --agent <agent> "
    "If it stops on a conflict, resolve it in the lane checkout that command names and commit the merge there."
)


def _output(result: subprocess.CompletedProcess[str]) -> str:
    return (result.stdout or "") + (result.stderr or "")


def _normalised(text: str) -> str:
    return " ".join(text.split())


def _show(repo: Path, ref: str, path: str) -> str | None:
    result = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{path}"], capture_output=True, text=True, check=False)
    return result.stdout if result.returncode == 0 else None


ApprovedWhen = Literal["after_upgrade", "before_upgrade"]


def _broken_project(tmp_path: Path, *, lanes: int, status_json_divergence: bool = False, approved: ApprovedWhen | None = "after_upgrade") -> LanesProject:
    """The WP01 broken-state fixture, with review's approval of each lane recorded before or after the per-lane upgrade commit.

    ``consolidate`` bounds a lane to the commit its approval names, so an approval that
    predates the upgrade commit leaves that commit beyond it (``approved="before_upgrade"``,
    the usual order on a live mission); the recovery tests approve after it. A test that
    commits more onto a lane passes ``approved=None`` and calls :func:`stamp_approvals`
    once it has, so that commit is reviewed work too.
    """
    project = build_older_version_lanes_project(
        tmp_path, topology="lanes", lanes=lanes, status_json_divergence=status_json_divergence, approvals_stamped=approved == "before_upgrade"
    )
    commit_broken_upgrade_state(project)
    if approved == "after_upgrade":
        stamp_approvals(project)
    # Accepted while the fixture is built, so a test's pre-run branch snapshot already holds
    # the acceptance commit ``consolidate`` requires (#8241).
    record_fixture_acceptance(project.repo, project.slug)
    return project


def _diverge_target_status_json(project: LanesProject) -> None:
    """Make the target's ``status.json`` differ too, so the squash sees a mixed conflict set."""
    commit_file_on_branch(
        project.repo,
        project.target_branch,
        f"kitty-specs/{project.slug}/status.json",
        json.dumps({"side": "target"}, sort_keys=True) + "\n",
        "chore: status snapshot (target side)",
    )
    # Precondition: the fixture's ``status_json_divergence`` knob really planted a different
    # snapshot on the lane, or the "mixed conflict" these tests claim would be vacuous.
    status_path = f"kitty-specs/{project.slug}/status.json"
    lane_branch = next(iter(project.lane_branches.values()))
    assert _show(project.repo, lane_branch, status_path) != _show(project.repo, project.target_branch, status_path)


def _add_source_conflict(project: LanesProject) -> None:
    """Story 5 AS-2: the lane and the target both add ``src/shared.py`` differently."""
    commit_file_on_branch(project.repo, project.target_branch, _SHARED_SOURCE, "target = 1\n", "feat: target shared")
    commit_file_on_branch(project.repo, project.lane_branches["lane-a"], _SHARED_SOURCE, "lane = 1\n", "feat: lane shared")


def _consolidate(project: LanesProject, *extra: str) -> subprocess.CompletedProcess[str]:
    return project.run("consolidate", "--mission", project.slug, *extra)


def _assert_landed(project: LanesProject, result: subprocess.CompletedProcess[str], target_metadata: str | None) -> None:
    output = _output(result)
    assert result.returncode == 0, output
    for lane_id in project.lane_ids:
        lane_file = f"src/{lane_id.replace('-', '_')}/m.py"
        assert _show(project.repo, project.target_branch, lane_file) is not None, lane_file
    assert metadata_blob(project.repo, project.target_branch) == target_metadata
    attributes = gitattributes_blob(project.repo, project.target_branch)
    assert attributes is not None
    assert attributes.count(DECISION_INDEX_GITATTRIBUTES_LINE) == 1


# ---------------------------------------------------------------------------
# Story 4: the broken state recovers
# ---------------------------------------------------------------------------


def _branch_tips(project: LanesProject) -> dict[str, str]:
    return {branch: _git_rev(project.repo, branch) for branch in (project.target_branch, project.mission_branch, *project.lane_branches.values())}


def _git_rev(repo: Path, ref: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", ref], capture_output=True, text=True, check=True).stdout.strip()


def _reapprove_through_the_printed_recovery(project: LanesProject, refusal: str) -> None:
    """Run the move-back commands the refusal printed, then approve each work package again through the production status shell."""
    printed = re.findall(r"^\s+(spec-kitty agent tasks move-task .*)$", refusal, flags=re.MULTILINE)
    assert len(printed) == len(project.lane_ids), refusal
    for command in printed:
        argv = shlex.split(command)
        moved = project.run(*argv[1:])
        assert moved.returncode == 0, f"the printed recovery command failed: {command}\n{_output(moved)}"
    for wp_id in project.lane_wps.values():
        _approve(project.mission, wp_id, reference=f"review-{wp_id}-after-upgrade")


@pytest.mark.parametrize("approved", ["after_upgrade", "before_upgrade"])
def test_as1_two_lanes_with_worktrees_consolidate(tmp_path: Path, approved: ApprovedWhen) -> None:
    """AS-1 (FR-012): the lane -> mission merge keeps the mission side's metadata.

    The approved-bound is strict (#5668): a mission approved BEFORE the pre-fix upgrade
    committed on its lanes holds that commit beyond its approvals, so it is refused with
    nothing moved until each work package is reviewed again (the recovery the refusal
    prints); then it consolidates, the target keeping its own metadata.
    """
    project = _broken_project(tmp_path, lanes=2, approved=approved)
    target_metadata = metadata_blob(project.repo, project.target_branch)
    if approved == "before_upgrade":
        tips = _branch_tips(project)
        refused = _consolidate(project)
        refusal = _output(refused)
        assert refused.returncode != 0, refusal
        assert "LANE_MOVED_AFTER_APPROVAL" in refusal and "(e.g. '.gitattributes')" in refusal, refusal
        assert _branch_tips(project) == tips, "the refusal must fire before any branch moves"
        _reapprove_through_the_printed_recovery(project, refusal)

    result = _consolidate(project)

    output = _output(result)
    assert not output_names_merge_failed(output), output
    assert not output_names_stale_metadata_refusal(output), output
    _assert_landed(project, result, target_metadata)


def test_as2_two_lanes_without_worktrees_consolidate(tmp_path: Path) -> None:
    """AS-2 (FR-005/006/012): no auto-rebase can heal, so the stale rules and the
    lane -> mission merge are exercised directly."""
    project = _broken_project(tmp_path, lanes=2)
    project.remove_lane_worktrees()
    target_metadata = metadata_blob(project.repo, project.target_branch)

    result = _consolidate(project)

    output = _output(result)
    assert not output_names_stale_metadata_refusal(output), output
    assert "is stale" not in output, output
    assert not output_names_merge_failed(output), output
    _assert_landed(project, result, target_metadata)


def test_as3_squash_into_work_with_mixed_status_conflict(tmp_path: Path) -> None:
    """AS-3 / Story 2 (FR-007): the squash keeps the target's metadata even when a
    derived ``status.json`` conflicts in the same squash."""
    project = _broken_project(tmp_path, lanes=1, status_json_divergence=True)
    _diverge_target_status_json(project)
    target_metadata = metadata_blob(project.repo, project.target_branch)

    result = _consolidate(project)

    output = _output(result)
    assert not output_names_target_content_conflict(output), output
    assert "TARGET_BRANCH_CONTENT_CONFLICT" not in output, output
    _assert_landed(project, result, target_metadata)


def test_as3_dry_run_no_longer_forecasts_the_metadata_conflict(tmp_path: Path) -> None:
    """The dry-run preview shares ``_run_squash_merge``; a mission branch carrying
    its own divergent metadata (and a mixed ``status.json`` divergence) is not
    forecast as blocked."""
    project = _mission_branch_upgrade_project(tmp_path)

    result = _consolidate(project, "--dry-run", "--json")

    output = _output(result)
    assert not output_names_target_content_conflict(output), output
    assert result.returncode == 0, output
    payload = json.loads(result.stdout)
    assert not payload.get("blocked", False), payload


def _mission_branch_upgrade_project(tmp_path: Path) -> LanesProject:
    """The AS-3 dry-run fixture: the upgrade commit sits on every lane AND the mission branch.

    The mission branch's own upgrade commit touches ``.gitattributes`` (content no lane
    authored), so the per-commit closed-world scan calls it un-attributable, while the squash
    lands the target's identical ``.gitattributes`` line and changes nothing there. Review's
    approvals are stamped after the upgrade, as in :func:`_broken_project`.
    """
    project = build_older_version_lanes_project(tmp_path, topology="lanes", lanes=1, status_json_divergence=True)
    commit_broken_upgrade_state(project, branches=[*project.branches(), project.mission_branch])
    stamp_approvals(project)
    _diverge_target_status_json(project)
    record_fixture_acceptance(project.repo, project.slug)
    return project


def test_squash_dry_run_agrees_with_the_real_squash_run(tmp_path: Path) -> None:
    """#7244: under squash the dry run forecasts the check the real run makes (blob attribution
    of the squashed tree), not the merge-only per-commit scan, so a mission-branch commit whose
    content the squash does not change no longer previews a refusal the real run never makes."""
    project = _mission_branch_upgrade_project(tmp_path)
    target_metadata = metadata_blob(project.repo, project.target_branch)

    forecast = _consolidate(project, "--dry-run", "--json", "--strategy", "squash")
    landed = _consolidate(project, "--strategy", "squash")

    assert "UNATTRIBUTABLE_CONTENT_FORECAST" not in _output(forecast), _output(forecast)
    assert forecast.returncode == 0, _output(forecast)
    assert json.loads(forecast.stdout)["strategy"] == "squash"
    _assert_landed(project, landed, target_metadata)


def test_merge_dry_run_still_forecasts_the_unattributable_mission_branch_commit(tmp_path: Path) -> None:
    """#7244 control: under merge the real run's closed-world scan refuses the mission-branch
    commit no WP authored, so the dry run keeps forecasting it, and the real run agrees."""
    project = _mission_branch_upgrade_project(tmp_path)
    target_tip = _git_rev(project.repo, project.target_branch)

    forecast = _consolidate(project, "--dry-run", "--json", "--strategy", "merge")
    landed = _consolidate(project, "--strategy", "merge")

    assert forecast.returncode == 1, _output(forecast)
    assert json.loads(forecast.stdout)["error_code"] == "UNATTRIBUTABLE_CONTENT_FORECAST"
    assert landed.returncode != 0, _output(landed)
    assert _git_rev(project.repo, project.target_branch) == target_tip


# ---------------------------------------------------------------------------
# Genuine conflicts are still refused
# ---------------------------------------------------------------------------


def test_source_conflict_in_a_broken_mission_is_refused_naming_only_the_source_path(tmp_path: Path) -> None:
    """Story 5 AS-2: a genuine source conflict in the AS-3 fixture is still refused,
    names only the source path, and leaves the target untouched."""
    project = _broken_project(tmp_path, lanes=1, status_json_divergence=True, approved=None)
    _add_source_conflict(project)
    stamp_approvals(project)
    target_tip = _show(project.repo, project.target_branch, _SHARED_SOURCE)

    result = _consolidate(project)

    output = _output(result)
    assert result.returncode != 0, output
    assert "TARGET_BRANCH_CONTENT_CONFLICT" in output, output
    assert re.findall(r"conflicting_path:\s*(\S+)", output) == [_SHARED_SOURCE], output
    assert _show(project.repo, project.target_branch, _SHARED_SOURCE) == target_tip


def test_lanes_that_change_gitattributes_differently_are_still_refused_as_stale(tmp_path: Path) -> None:
    """Two lanes that change ``.gitattributes`` differently are still refused as stale."""
    project = _broken_project(tmp_path, lanes=2, approved=None)
    for index, branch in enumerate(project.lane_branches.values()):
        commit_file_on_branch(
            project.repo,
            branch,
            GITATTRIBUTES_PATH,
            DECISION_INDEX_GITATTRIBUTES_LINE + f"*.lane{index} text\n",
            "chore: lane attributes",
        )
    stamp_approvals(project)
    project.remove_lane_worktrees()

    result = _consolidate(project)

    output = _output(result)
    assert result.returncode != 0, output
    assert _GITATTRIBUTES_STALE_REFUSAL in _normalised(output), output
    assert _GITATTRIBUTES_STALE_REMEDY in _normalised(output), output
    assert "git merge" not in _normalised(output), output
    # The halt reason is pinned in the refusal above; no in-run auto-rebase stop is reported.
    assert "auto-rebase of lane lane-b" not in _normalised(output) and "stopped:" not in _normalised(output), output
