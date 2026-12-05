"""Unit tests for the implied switch of an explicit-topology create (#7979).

The CLI behaviour is pinned end to end in
``tests/specify_cli/cli/commands/agent/test_mission_create_implied_switch_7979.py``; these
tests pin the decision and the preflight helpers branch by branch.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from mission_runtime import MissionTopology
from specify_cli.core.create_target_switch import (
    DetachedWriteCheckoutError,
    TargetBranchMissingError,
    TargetCheckedOutElsewhereError,
    implied_switch_branch,
    preflight_target_switch,
    switch_to_target,
)
from specify_cli.core.mission_creation_errors import MissionCreationError, WriteCheckoutSwitchDirtyError

pytestmark = [pytest.mark.git_repo]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    (root / "README.md").write_text("x\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    _git(root, "branch", "mission/example")
    return root


def _decide(repo: Path, **overrides: object) -> str | None:
    kwargs: dict[str, object] = {
        "explicit_topology": MissionTopology.LANES_WITH_COORD,
        "owned": False,
        "start_branch": None,
        "target_branch": "mission/example",
        "current_branch": "main",
        "commit_to_target": False,
    }
    kwargs.update(overrides)
    return implied_switch_branch(repo, **kwargs)  # type: ignore[arg-type]


def test_explicit_create_off_target_switches(repo: Path) -> None:
    assert _decide(repo) == "mission/example"


@pytest.mark.parametrize(
    "overrides",
    [
        {"explicit_topology": None},
        {"owned": True},
        {"start_branch": "feat/x"},
        {"target_branch": None},
        {"target_branch": "  "},
        {"current_branch": "mission/example"},
    ],
    ids=["default-create", "owned", "start-branch", "no-target", "blank-target", "already-on-target"],
)
def test_no_switch_shapes(repo: Path, overrides: dict[str, object]) -> None:
    assert _decide(repo, **overrides) is None


def test_a_detached_write_checkout_is_refused_not_skipped(repo: Path) -> None:
    """Skipping the switch would commit the scaffold on the detached HEAD: the #7979 shape."""
    with pytest.raises(DetachedWriteCheckoutError, match="WRITE_CHECKOUT_DETACHED"):
        _decide(repo, current_branch=None)


def test_no_write_root_means_no_switch() -> None:
    assert (
        implied_switch_branch(
            None,
            explicit_topology=MissionTopology.LANES_WITH_COORD,
            owned=False,
            start_branch=None,
            target_branch="t",
            current_branch="main",
            commit_to_target=False,
        )
        is None
    )


def test_protected_single_branch_keeps_its_mint(repo: Path) -> None:
    _git(repo, "checkout", "-q", "-b", "topic")
    assert _decide(repo, explicit_topology=MissionTopology.SINGLE_BRANCH, target_branch="main", current_branch="topic") is None


def test_single_branch_commit_to_target_switches_onto_protected_main(repo: Path) -> None:
    assert _decide(repo, explicit_topology=MissionTopology.SINGLE_BRANCH, target_branch="main", current_branch="topic", commit_to_target=True) == "main"


def test_unprotected_single_branch_switches(repo: Path) -> None:
    assert _decide(repo, explicit_topology=MissionTopology.SINGLE_BRANCH) == "mission/example"


def test_protected_lanes_is_left_to_the_core_refusal(repo: Path) -> None:
    assert _decide(repo, explicit_topology=MissionTopology.LANES, target_branch="main", current_branch="topic") is None


def test_unprotected_lanes_switches(repo: Path) -> None:
    assert _decide(repo, explicit_topology=MissionTopology.LANES) == "mission/example"


def test_missing_target_without_a_remote_copy(repo: Path) -> None:
    with pytest.raises(TargetBranchMissingError) as caught:
        preflight_target_switch(repo, repo, "mission/typo")
    assert caught.value.error_code == "TARGET_BRANCH_MISSING"
    assert caught.value.remote_copy is None
    assert "Check the name" in str(caught.value)


def test_missing_target_names_a_remote_copy_with_a_slash_in_the_remote(repo: Path) -> None:
    _git(repo, "remote", "add", "team/fork", "https://example.invalid/fork.git")
    _git(repo, "update-ref", "refs/remotes/team/fork/mission/remote-only", "HEAD")
    with pytest.raises(TargetBranchMissingError) as caught:
        preflight_target_switch(repo, repo, "mission/remote-only")
    assert caught.value.remote_copy == "team/fork/mission/remote-only"
    assert "git branch mission/remote-only team/fork/mission/remote-only" in str(caught.value)


def test_a_remote_branch_whose_name_only_ends_like_the_target_is_not_a_copy(repo: Path) -> None:
    """``origin/mission/example`` is not a copy of ``example``: the match never spans path segments."""
    _git(repo, "remote", "add", "origin", "https://example.invalid/origin.git")
    _git(repo, "update-ref", "refs/remotes/origin/mission/example-x", "HEAD")
    with pytest.raises(TargetBranchMissingError) as caught:
        preflight_target_switch(repo, repo, "example-x")
    assert caught.value.remote_copy is None


def test_a_remote_ref_without_a_configured_remote_is_not_a_copy(repo: Path) -> None:
    _git(repo, "update-ref", "refs/remotes/ghost/mission/example-x", "HEAD")
    with pytest.raises(TargetBranchMissingError) as caught:
        preflight_target_switch(repo, repo, "mission/example-x")
    assert caught.value.remote_copy is None


def test_target_held_by_another_worktree(repo: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    _git(repo, "worktree", "add", "-q", str(other), "mission/example")
    with pytest.raises(TargetCheckedOutElsewhereError) as caught:
        preflight_target_switch(repo, repo, "mission/example")
    assert caught.value.holder.resolve() == other.resolve()
    assert caught.value.error_code == "TARGET_CHECKED_OUT_ELSEWHERE"


def test_worktree_listing_failure_fails_closed(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from specify_cli.git import ref_advance

    def _boom(*_args: object, **_kwargs: object) -> list[Path]:
        raise ref_advance.RefAdvanceError("listing failed")

    monkeypatch.setattr(ref_advance, "worktrees_with_branch_checked_out", _boom)
    with pytest.raises(MissionCreationError, match="Cannot tell whether another worktree holds") as caught:
        preflight_target_switch(repo, repo, "mission/example")
    assert caught.value.error_code == "TARGET_GIT_READ_FAILED"


def test_dirty_checkout_is_refused_but_kittify_state_is_spec_kittys_own(repo: Path) -> None:
    (repo / ".kittify").mkdir()
    (repo / ".kittify" / "runtime.json").write_text("{}\n", encoding="utf-8")
    preflight_target_switch(repo, repo, "mission/example")  # .kittify is not operator work

    (repo / "notes.txt").write_text("work\n", encoding="utf-8")
    with pytest.raises(WriteCheckoutSwitchDirtyError, match="notes.txt"):
        preflight_target_switch(repo, repo, "mission/example")


def test_switch_to_target_checks_out_the_branch(repo: Path) -> None:
    switch_to_target(repo, repo, "mission/example")
    assert _git(repo, "branch", "--show-current").strip() == "mission/example"
