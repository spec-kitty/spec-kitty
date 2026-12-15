"""#8176: ``resolve_placement_only`` refuses, for every kind, when no PRIMARY ``meta.json`` is found but a ref claims the Mission.

The second state of #8176: a default Mission settled as ``lanes_with_coord`` whose coordination
worktree was removed. Its ``meta.json`` lives only on the Mission (coordination) branch, so the
seam found none and fell back to the branch the repository root checkout held, for ``SPEC``,
``WORK_PACKAGE_TASK`` and ``STATUS_STATE`` alike. A Mission no ref claims (legacy, or one still
being created) keeps today's answer.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import mission_runtime
from mission_runtime import MissionArtifactKind, resolve_placement_only
from tests._support.git_cli import git_out

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_SLUG = "fx-01M8BBBB"
_MISSION_BRANCH = f"kitty/mission-{_SLUG}"
_TARGET = "develop"


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git_out(repo, "init", "-q", "-b", "main")
    git_out(repo, "config", "user.email", "t@example.com")
    git_out(repo, "config", "user.name", "Test")
    git_out(repo, "config", "commit.gpgsign", "false")
    (repo / "README.md").write_text("x\n", encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", "init")
    git_out(repo, "switch", "-q", "-c", _TARGET)
    return repo


def _commit_meta_on_mission_branch(repo: Path, meta: dict[str, object]) -> None:
    """Commit *meta* on the Mission branch, then put the root checkout back on the target (no checkout holds the branch)."""
    git_out(repo, "switch", "-q", "-c", _MISSION_BRANCH)
    mission_dir = repo / "kitty-specs" / _SLUG
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", "meta")
    git_out(repo, "switch", "-q", _TARGET)
    (repo / "kitty-specs" / _SLUG).mkdir(parents=True, exist_ok=True)
    (repo / "kitty-specs" / _SLUG / "spec.md").write_text("# Spec\n", encoding="utf-8")  # an untracked root copy


def _settled_default_meta() -> dict[str, object]:
    return {
        "mission_slug": _SLUG,
        "mission_id": "01M8BBBBBBBBBBBBBBBBBBBBBB",
        "target_branch": _TARGET,
        "topology": "lanes_with_coord",
        "topology_source": "default",
        "topology_settled": True,
        "mission_branch": _MISSION_BRANCH,
        "coordination_branch": _MISSION_BRANCH,
    }


@pytest.mark.parametrize("kind", [MissionArtifactKind.SPEC, MissionArtifactKind.WORK_PACKAGE_TASK, MissionArtifactKind.STATUS_STATE])
def test_settled_default_mission_without_its_coordination_worktree_refuses(tmp_path: Path, kind: MissionArtifactKind) -> None:
    repo = _repo(tmp_path)
    _commit_meta_on_mission_branch(repo, _settled_default_meta())

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=kind)

    assert refusal.value.mission_branch == _MISSION_BRANCH
    assert "doctor coordination" in str(refusal.value)  # the coordination-worktree route, never the target


def test_a_mission_recorded_on_a_ref_that_names_no_destination_still_refuses(tmp_path: Path) -> None:
    """A landed Mission's stale copy on its retained Mission branch: recorded, so the checked-out branch is never the answer."""
    repo = _repo(tmp_path)
    _commit_meta_on_mission_branch(repo, {**_settled_default_meta(), "merged_at": "2026-12-01T00:00:00+00:00"})

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable, match="MISSION_METADATA_NOT_CHECKED_OUT") as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.SPEC)

    assert _MISSION_BRANCH in str(refusal.value)


@pytest.mark.parametrize("kind", [MissionArtifactKind.SPEC, MissionArtifactKind.STATUS_STATE, MissionArtifactKind.REVIEW_CYCLE])
def test_a_mission_no_ref_records_refuses_naming_the_identity_doctor(tmp_path: Path, kind: MissionArtifactKind) -> None:
    """A legacy folder without ``meta.json`` on any ref: nothing says where its work belongs, so no kind is guessed a branch."""
    repo = _repo(tmp_path)
    (repo / "kitty-specs" / _SLUG).mkdir(parents=True)

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable, match="MISSION_METADATA_UNRECORDED") as refusal:
        resolve_placement_only(repo, _SLUG, kind=kind)

    assert "spec-kitty doctor identity" in str(refusal.value)
    assert _TARGET not in str(refusal.value)  # the checked-out branch is never offered


def test_a_present_meta_is_unaffected(tmp_path: Path) -> None:
    """The Mission branch checked out in the root: its ``meta.json`` is found and placement is its Mission branch."""
    repo = _repo(tmp_path)
    _commit_meta_on_mission_branch(repo, {**_settled_default_meta(), "topology": "single_branch", "coordination_branch": None})
    git_out(repo, "switch", "-q", _MISSION_BRANCH)

    assert resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.SPEC).ref == _MISSION_BRANCH


def test_a_folder_no_repository_holds_is_placed_without_a_ref_probe(tmp_path: Path) -> None:
    """No git repository: no ref can claim the Mission, so the guard has nothing to refuse and must not fail on git."""
    (tmp_path / "kitty-specs" / _SLUG).mkdir(parents=True)

    assert resolve_placement_only(tmp_path, _SLUG, kind=MissionArtifactKind.SPEC).ref


@pytest.mark.parametrize("handle", ["01M8BBBB", "fx"], ids=["mid8", "human-slug"])
def test_a_short_handle_is_matched_off_the_refs_when_the_root_holds_no_directory(tmp_path: Path, handle: str) -> None:
    """Nothing in the root checkout names the Mission: the handle must still find it on the ref that records it."""
    repo = _repo(tmp_path)
    _commit_meta_on_mission_branch(repo, {**_settled_default_meta(), "topology": "single_branch", "coordination_branch": None})
    (repo / "kitty-specs" / _SLUG / "spec.md").unlink()
    (repo / "kitty-specs" / _SLUG).rmdir()

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, handle, kind=MissionArtifactKind.SPEC)

    assert f"git switch {_MISSION_BRANCH}" in str(refusal.value)


def _explicit_meta_on_target() -> dict[str, object]:
    return {"mission_slug": _SLUG, "mission_id": "01M8BBBBBBBBBBBBBBBBBBBBBB", "target_branch": _TARGET, "topology": "lanes", "topology_source": "explicit"}


def _record_on_remote_tracking_target(repo: Path, meta: dict[str, object]) -> None:
    """Make ``origin/<target>`` one commit ahead of the local target, carrying *meta*; the root checkout stays on the local target."""
    git_out(repo, "switch", "-q", "-c", "ahead")
    mission_dir = repo / "kitty-specs" / _SLUG
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", "meta")
    git_out(repo, "update-ref", f"refs/remotes/origin/{_TARGET}", "HEAD")
    git_out(repo, "switch", "-q", _TARGET)
    git_out(repo, "branch", "-q", "-D", "ahead")


def test_a_local_target_behind_its_remote_copy_is_told_to_catch_up(tmp_path: Path) -> None:
    """The remote-tracking target records the Mission and the local target exists: never "create the branch"."""
    repo = _repo(tmp_path)
    _record_on_remote_tracking_target(repo, _explicit_meta_on_target())

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.SPEC)

    assert f"is behind origin/{_TARGET}" in str(refusal.value)
    assert "git branch" not in str(refusal.value)


def test_a_mission_landed_on_the_local_target_names_that_target_not_a_stale_remote_copy(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _record_on_remote_tracking_target(repo, _explicit_meta_on_target())
    mission_dir = repo / "kitty-specs" / _SLUG
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(json.dumps({**_explicit_meta_on_target(), "merged_at": "2026-12-01T00:00:00+00:00"}), encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", "landed")
    git_out(repo, "switch", "-q", "-c", "unrelated", "main")

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.SPEC)

    assert f"git switch {_TARGET}`" in str(refusal.value)
    assert "git branch" not in str(refusal.value)  # the local target exists; nothing is created from the remote copy


def test_another_missions_record_does_not_vouch_for_a_folder_the_root_holds(tmp_path: Path) -> None:
    """``kitty-specs/fx/`` without ``meta.json`` is not recorded by Mission ``fx-<mid8>`` on some branch."""
    repo = _repo(tmp_path)
    _commit_meta_on_mission_branch(repo, _settled_default_meta())
    (repo / "kitty-specs" / "fx").mkdir(parents=True)

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable, match="MISSION_METADATA_UNRECORDED"):
        resolve_placement_only(repo, "fx", kind=MissionArtifactKind.SPEC)


def test_a_handle_that_names_nothing_says_so(tmp_path: Path) -> None:
    repo = _repo(tmp_path)

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable, match="MISSION_METADATA_UNRECORDED") as refusal:
        resolve_placement_only(repo, "no-such-mission", kind=MissionArtifactKind.SPEC)

    assert "names no Mission folder" in str(refusal.value)


def test_an_unreadable_recorded_meta_names_the_ref(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _commit_meta_on_mission_branch(repo, _settled_default_meta())
    git_out(repo, "switch", "-q", _MISSION_BRANCH)
    (repo / "kitty-specs" / _SLUG / "meta.json").write_text("{not json", encoding="utf-8")
    git_out(repo, "commit", "-q", "-am", "corrupt")
    git_out(repo, "switch", "-q", _TARGET)

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable, match=f"refs/heads/{_MISSION_BRANCH}"):
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.SPEC)


def test_a_mission_recorded_only_in_the_working_tree_under_its_composed_name_is_not_unrecorded(tmp_path: Path) -> None:
    """Before its first commit a Mission's ``meta.json`` is in no ref; a bare ``mission_slug`` handle must still find it."""
    repo = _repo(tmp_path)
    mission_dir = repo / "kitty-specs" / _SLUG
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(
        json.dumps({"mission_slug": "fx", "mission_id": "01M8BBBBBBBBBBBBBBBBBBBBBB", "target_branch": _TARGET}), encoding="utf-8"
    )

    assert resolve_placement_only(repo, "fx", kind=MissionArtifactKind.STATUS_STATE).ref == _TARGET


def _landed_with_a_retained_mission_branch(tmp_path: Path) -> Path:
    """A default Mission landed on its target (``merged_at`` there); its retained Mission branch keeps the un-landed record."""
    repo = _repo(tmp_path)
    meta = {**_settled_default_meta(), "topology": "single_branch"}
    del meta["coordination_branch"]
    git_out(repo, "switch", "-q", "-c", _MISSION_BRANCH)
    mission_dir = repo / "kitty-specs" / _SLUG
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", "meta")
    git_out(repo, "switch", "-q", _TARGET)
    git_out(repo, "merge", "-q", "--no-ff", _MISSION_BRANCH, "-m", "land")
    landed = {key: value for key, value in meta.items() if key != "mission_branch"} | {"merged_at": "2026-12-01T00:00:00+00:00"}
    (mission_dir / "meta.json").write_text(json.dumps(landed), encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", "landed")
    return repo


@pytest.mark.parametrize("kind", [MissionArtifactKind.SPEC, MissionArtifactKind.STATUS_STATE, MissionArtifactKind.ACCEPTANCE_MATRIX])
def test_a_landed_mission_is_never_sent_to_its_retained_mission_branch(tmp_path: Path, kind: MissionArtifactKind) -> None:
    """Both refs record the Mission; the target's landed record wins over the stale Mission-branch one (the #8149 stranding)."""
    repo = _landed_with_a_retained_mission_branch(tmp_path)
    git_out(repo, "switch", "-q", "-c", "unrelated", "main")

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=kind)

    text = str(refusal.value)
    assert refusal.value.mission_branch == _TARGET
    assert _MISSION_BRANCH not in text  # the retained branch is never a destination once the Mission landed
    assert f"has landed on {_TARGET}" in text
    assert f"`git switch -c <topic> {_TARGET}`" in text  # a record after close: a topic branch that carries the landing
    assert "Nothing was written" in text


def test_a_target_held_by_another_worktree_is_not_offered_as_a_switch(tmp_path: Path) -> None:
    """``git switch <target>`` is refused by git while another worktree holds the branch: the remedy names that worktree."""
    repo = _repo(tmp_path)
    mission_dir = repo / "kitty-specs" / _SLUG
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(json.dumps(_explicit_meta_on_target()), encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", "planned on target")
    git_out(repo, "switch", "-q", "-c", "unrelated", "main")
    holder = tmp_path / "holder"
    git_out(repo, "worktree", "add", "-q", str(holder), _TARGET)

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    text = str(refusal.value)
    assert str(holder.resolve()) in text
    assert "git switch --detach" in text
    assert "spec, plan" not in text  # a status write is not told about planning files only


# --- The landing carrier: the Mission's own target branch, local or on its owning remote, and nothing else ---

_LANDED_AT = "2026-12-01T00:00:00+00:00"


def _unlanded_single_branch_meta() -> dict[str, object]:
    meta = {**_settled_default_meta(), "topology": "single_branch"}
    del meta["coordination_branch"]
    return meta


def _landed_meta(**overrides: object) -> dict[str, object]:
    meta = {key: value for key, value in _unlanded_single_branch_meta().items() if key != "mission_branch"}
    return {**meta, "merged_at": _LANDED_AT, **overrides}


def _commit_meta(repo: Path, branch: str, meta: dict[str, object], *, directory: str = _SLUG, base: str = "main") -> str:
    """Commit *meta* as ``kitty-specs/<directory>/meta.json`` on *branch* (created from *base* when new); returns the commit."""
    existing = git_out(repo, "branch", "--list", branch)
    git_out(repo, "switch", "-q", branch) if existing else git_out(repo, "switch", "-q", "-c", branch, base)
    mission_dir = repo / "kitty-specs" / directory
    mission_dir.mkdir(parents=True, exist_ok=True)
    (mission_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    git_out(repo, "add", "-A")
    git_out(repo, "commit", "-q", "-m", f"meta on {branch}")
    return git_out(repo, "rev-parse", "HEAD").strip()


def _only_as_remote_tracking(repo: Path, refname: str, meta: dict[str, object]) -> None:
    """Record *meta* on the remote-tracking *refname* of ``origin`` only (no local branch keeps the commit)."""
    git_out(repo, "remote", "add", "origin", "https://example.invalid/repo.git")
    sha = _commit_meta(repo, "scratch", meta)
    git_out(repo, "update-ref", refname, sha)
    git_out(repo, "switch", "-q", "main")
    git_out(repo, "branch", "-q", "-D", "scratch")


def _leave_root_on_an_unrelated_branch(repo: Path) -> None:
    git_out(repo, "switch", "-q", "-C", "unrelated", "main")


def test_a_landing_only_on_the_remote_target_names_that_branch_never_the_remote_head(tmp_path: Path) -> None:
    """Landed on ``origin/<target>`` and never fetched locally: the carrier is that branch, not the ``origin/HEAD`` symref."""
    repo = _repo(tmp_path)
    _only_as_remote_tracking(repo, f"refs/remotes/origin/{_TARGET}", _landed_meta())
    git_out(repo, "symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{_TARGET}")
    git_out(repo, "branch", "-q", "-D", _TARGET)
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    text = str(refusal.value)
    assert refusal.value.error_code == "PLANNING_CHECKOUT_MISSING"
    assert f"has landed on origin/{_TARGET}" in text
    assert f"`git switch -c <topic> origin/{_TARGET}`" in text
    assert "origin/HEAD" not in text


def test_a_landing_record_on_an_unrelated_local_branch_does_not_land_the_mission(tmp_path: Path) -> None:
    """A stray branch carrying ``merged_at`` is not the Mission's target: the Mission is still written on its Mission branch."""
    repo = _repo(tmp_path)
    _commit_meta(repo, _MISSION_BRANCH, _unlanded_single_branch_meta())
    _commit_meta(repo, "backup", _landed_meta())
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    assert refusal.value.mission_branch == _MISSION_BRANCH
    assert f"git switch {_MISSION_BRANCH}" in str(refusal.value)
    assert "has landed" not in str(refusal.value)
    assert "backup" not in str(refusal.value)


def test_a_landing_record_on_a_remote_mission_branch_does_not_land_the_mission(tmp_path: Path) -> None:
    """``origin/kitty/mission-…`` is in the Mission namespace whatever the remote is called: it never carries a landing."""
    repo = _repo(tmp_path)
    _only_as_remote_tracking(repo, f"refs/remotes/origin/{_MISSION_BRANCH}", {**_unlanded_single_branch_meta(), "merged_at": _LANDED_AT})
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    assert refusal.value.error_code == "MISSION_METADATA_NOT_CHECKED_OUT"
    assert f"origin/{_MISSION_BRANCH}" in str(refusal.value)
    assert "has landed" not in str(refusal.value)
    assert "git switch -c" not in str(refusal.value)


def test_a_local_target_that_records_the_mission_as_not_landed_overrules_its_remote_copy(tmp_path: Path) -> None:
    """The local target's own record is the authority (for example after a reopen): a remote copy with ``merged_at`` does not land it."""
    repo = _repo(tmp_path)
    reopened = {key: value for key, value in _landed_meta().items() if key != "merged_at"}
    _only_as_remote_tracking(repo, f"refs/remotes/origin/{_TARGET}", _landed_meta())
    _commit_meta(repo, _TARGET, reopened)
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    assert refusal.value.mission_branch == _TARGET
    assert f"`git switch {_TARGET}`" in str(refusal.value)
    assert "has landed" not in str(refusal.value)
    assert "git switch -c" not in str(refusal.value)


def test_a_local_target_reopened_on_top_of_its_landed_remote_copy_is_not_landed(tmp_path: Path) -> None:
    """A reopen committed locally on top of the landing: the local target is ahead of its remote copy, so its record stands."""
    repo = _repo(tmp_path)
    git_out(repo, "remote", "add", "origin", "https://example.invalid/repo.git")
    landed = _commit_meta(repo, _TARGET, _landed_meta())
    git_out(repo, "update-ref", f"refs/remotes/origin/{_TARGET}", landed)
    _commit_meta(repo, _TARGET, {key: value for key, value in _landed_meta().items() if key != "merged_at"})
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    assert f"`git switch {_TARGET}`" in str(refusal.value)
    assert "has landed" not in str(refusal.value)


def test_a_local_target_merely_behind_its_landed_remote_copy_is_landed(tmp_path: Path) -> None:
    """A stale local target is not a reopened one: it records the Mission before the landing its remote copy carries.

    The Mission branch is retained, so reading the stale record as "not landed" would send
    the write to that branch, where nothing integrates it again.
    """
    repo = _repo(tmp_path)
    git_out(repo, "remote", "add", "origin", "https://example.invalid/repo.git")
    _commit_meta(repo, _MISSION_BRANCH, _unlanded_single_branch_meta())
    _commit_meta(repo, _TARGET, _unlanded_single_branch_meta())  # the pre-landing copy the local target still holds
    landed = _commit_meta(repo, "landing", _landed_meta(), base=_TARGET)
    git_out(repo, "update-ref", f"refs/remotes/origin/{_TARGET}", landed)
    _leave_root_on_an_unrelated_branch(repo)
    git_out(repo, "branch", "-q", "-D", "landing")

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    text = str(refusal.value)
    assert f"has landed on origin/{_TARGET}" in text
    assert f"`git switch -c <topic> origin/{_TARGET}`" in text
    assert _MISSION_BRANCH not in text


def test_a_landing_on_another_remotes_copy_of_the_target_does_not_land_the_mission(tmp_path: Path) -> None:
    """``origin`` owns the target: ``fork/<target>`` ends with the same name but is another remote's branch, not a carrier."""
    repo = _repo(tmp_path)
    _only_as_remote_tracking(repo, f"refs/remotes/fork/{_TARGET}", _landed_meta())
    git_out(repo, "remote", "add", "fork", "https://example.invalid/fork.git")
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    assert refusal.value.error_code == "MISSION_METADATA_NOT_CHECKED_OUT"
    assert "has landed" not in str(refusal.value)
    assert "git switch -c" not in str(refusal.value)


def test_a_landing_on_a_remote_copy_no_remote_owns_never_names_the_retained_mission_branch(tmp_path: Path) -> None:
    """Two remotes, none ``origin`` and none configured for the target: whether the Mission landed is unclear, and the text says so."""
    repo = _repo(tmp_path)
    _commit_meta(repo, _MISSION_BRANCH, _unlanded_single_branch_meta())  # retained by ``consolidate --keep-branch``
    landed = _commit_meta(repo, "landing", _landed_meta(), base=_TARGET)
    for remote in ("upstream", "fork"):
        git_out(repo, "remote", "add", remote, f"https://example.invalid/{remote}.git")
        git_out(repo, "update-ref", f"refs/remotes/{remote}/{_TARGET}", landed)
        git_out(repo, "update-ref", f"refs/remotes/{remote}/{_MISSION_BRANCH}", _MISSION_BRANCH)
    _leave_root_on_an_unrelated_branch(repo)
    git_out(repo, "branch", "-q", "-D", "landing")

    with pytest.raises(mission_runtime.PlanningWriteRefUnavailable) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    text = str(refusal.value)
    assert refusal.value.error_code == "MISSION_METADATA_NOT_CHECKED_OUT"
    assert _MISSION_BRANCH not in text
    assert f"`git config branch.{_TARGET}.remote <name>`" in text
    assert "records the Mission as landed" in text

    git_out(repo, "config", f"branch.{_TARGET}.remote", "upstream")  # the remedy, taken: the landing is now readable
    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as owned:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)
    assert f"has landed on upstream/{_TARGET}" in str(owned.value)


def test_a_handle_two_recorded_missions_share_is_refused_as_ambiguous(tmp_path: Path) -> None:
    """A bare slug naming a landed Mission and a not-landed one, neither in the root checkout: no Mission is picked."""
    repo = _repo(tmp_path)
    other = "fx-01M8AAAA"
    other_branch = f"kitty/mission-{other}"
    _commit_meta(
        repo,
        other_branch,
        {**_unlanded_single_branch_meta(), "mission_slug": "fx", "mission_id": "01M8AAAAAAAAAAAAAAAAAAAAAA", "mission_branch": other_branch},
        directory=other,
    )
    _commit_meta(repo, _TARGET, _landed_meta(mission_slug="fx"))
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.MissionSelectorAmbiguous) as refusal:
        resolve_placement_only(repo, "fx", kind=MissionArtifactKind.STATUS_STATE)

    assert refusal.value.error_code == "MISSION_AMBIGUOUS_SELECTOR"
    assert refusal.value.candidates == [other, _SLUG]
    assert isinstance(refusal.value, mission_runtime.PlanningWriteRefUnavailable)  # rendered wherever this guard's refusals are
    assert "git switch" not in str(refusal.value)  # no branch is named for either


def test_one_directory_recorded_under_two_mission_ids_is_refused_as_ambiguous(tmp_path: Path) -> None:
    """``mission_id`` is the identity: a directory name shared by two ids is two Missions, and a landing of one says nothing of the other."""
    repo = _repo(tmp_path)
    _commit_meta(repo, _MISSION_BRANCH, _unlanded_single_branch_meta())
    _commit_meta(repo, _TARGET, _landed_meta(mission_id="01M8CCCCCCCCCCCCCCCCCCCCCC"))
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.MissionSelectorAmbiguous) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    assert "01M8BBBBBBBBBBBBBBBBBBBBBB" in str(refusal.value)
    assert "01M8CCCCCCCCCCCCCCCCCCCCCC" in str(refusal.value)
    assert "has landed" not in str(refusal.value)


def test_an_unparseable_merged_at_on_the_target_is_not_a_landing(tmp_path: Path) -> None:
    """The ref read uses the rule the checked-out read uses: only a ``merged_at`` that parses as a timestamp is a landing."""
    repo = _repo(tmp_path)
    _commit_meta(repo, _TARGET, _landed_meta(merged_at="yes"))
    _leave_root_on_an_unrelated_branch(repo)

    with pytest.raises(mission_runtime.PlanningCheckoutMissing) as refusal:
        resolve_placement_only(repo, _SLUG, kind=MissionArtifactKind.STATUS_STATE)

    assert f"`git switch {_TARGET}`" in str(refusal.value)
    assert "has landed" not in str(refusal.value)
    assert "git switch -c" not in str(refusal.value)
