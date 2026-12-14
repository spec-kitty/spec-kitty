"""#8149: "the Target Ref still exists" no longer stands in for "not yet published".

ADR 2026-07-30-1 Amendment 2026-12-13. A Mission whose ``baseline_merge_commit`` is recorded is:

* CONSOLIDATING while consolidate's transaction record is open (its own late-bookkeeping window):
  the coordination route is unchanged;
* PUBLISHED once the landing reached the Primary Branch -- the Target Ref is the Primary Branch,
  or the Primary Branch tip (local or ``origin``) carries the Mission's landing, merged or
  squashed -- even while the Target Ref is kept;
* CONSOLIDATED (E1) otherwise.

Once consolidation has closed, every coordination-partition write routes to the consolidated
surface (the Target Ref while E1, the Primary Branch once E2), ``DECISION_LOG`` included by
operator ruling 2026-12-13, so nothing is committed to a coordination branch no later step
integrates.
Real git repositories through the real baseline writer, as the sibling phase tests do.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mission_runtime import (
    CONSOLIDATION_RECORD_FILENAME,
    CommitTarget,
    MissionArtifactKind,
    consolidation_runtime_dir,
    placement_seam,
)
from mission_runtime.lifecycle_phase import LifecyclePhase, resolve_lifecycle_phase
from mission_runtime.resolution import resolve_placement_only
from tests.mission_runtime.test_consolidated_resolution import (
    _consolidate_e1,
    _git,
    _init_git_repo,
    _write_issue_matrix_file,
    _write_meta,
    _write_wp_file,
)

pytestmark = [pytest.mark.unit, pytest.mark.git_repo]

#: Every coordination-partition kind. ``DECISION_LOG`` joins after close by operator ruling
#: 2026-12-13 (#8149): a decision-log write on the coordination branch would be stranded.
_CLOSED_ON_SURFACE_KINDS = (
    MissionArtifactKind.ACCEPTANCE_MATRIX,
    MissionArtifactKind.ISSUE_MATRIX,
    MissionArtifactKind.STATUS_STATE,
    MissionArtifactKind.TRACER_FILE,
    MissionArtifactKind.REVIEW_CYCLE,
    MissionArtifactKind.DECISION_LOG,
)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    _init_git_repo(r)
    # The consolidate runtime dir is untracked in a real project.
    (r / ".git" / "info" / "exclude").write_text(".kittify/runtime/\n", encoding="utf-8")
    return r


def _landed_coord_mission(repo: Path, *, mid8: str, target_branch: str | None = None) -> tuple[str, str, str]:
    """A ``coord`` Mission landed on its Target Ref; the coordination branch is retained.

    *target_branch* ``None`` gives the Mission its own feature branch (left checked out);
    ``"main"`` consolidates straight onto the Primary Branch. Returns
    ``(mission_slug, mission_id, target_branch)``.
    """
    mission_id = f"{mid8}0000000000000000"
    mission_slug = f"verdict-after-close-{mid8}"
    target = target_branch or f"feat/{mid8.lower()}"
    if target != "main":
        _git(repo, "checkout", "-q", "-b", target)
    init_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    coordination_branch = f"kitty/mission-{mission_slug}"
    _git(repo, "branch", coordination_branch)
    feature_dir = repo / "kitty-specs" / mission_slug
    _write_meta(
        feature_dir,
        mission_slug=mission_slug,
        mission_id=mission_id,
        mid8=mid8,
        target_branch=target,
        topology="coord",
        coordination_branch=coordination_branch,
    )
    _write_wp_file(feature_dir, "WP01")
    _write_issue_matrix_file(feature_dir)
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", f"chore({mission_slug}): mission scaffold")
    _consolidate_e1(repo, feature_dir, mission_slug=mission_slug, mission_id=mission_id, baseline_commit=init_sha, mission_number=22)
    return mission_slug, mission_id, target


def _open_record(repo: Path, mission_id: str) -> Path:
    record = consolidation_runtime_dir(mission_id, repo) / CONSOLIDATION_RECORD_FILENAME
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("{}\n", encoding="utf-8")
    return record


def _merge_into_main(repo: Path, target: str, *, squash: bool = False) -> None:
    """The pull request merge of *target* into ``main``; *target* is kept."""
    _git(repo, "checkout", "-q", "main")
    if squash:
        _git(repo, "merge", "-q", "--squash", target)
        _git(repo, "commit", "-qm", f"Squash pull request: {target}")
    else:
        _git(repo, "merge", "-q", "--no-ff", target, "-m", f"Merge pull request: {target}")


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def test_open_consolidation_record_is_consolidating_and_closing_it_is_consolidated(repo: Path) -> None:
    slug, mission_id, _target = _landed_coord_mission(repo, mid8="01KZQ1AA")
    record = _open_record(repo, mission_id)

    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATING

    record.unlink()
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATED


def test_reopened_mission_is_not_closed(repo: Path) -> None:
    """``mission reopen`` clears ``merged_at`` but keeps ``baseline_merge_commit``: the coordination route stays."""
    from specify_cli.mission_metadata import clear_merge_metadata

    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ1FF")
    clear_merge_metadata(repo / "kitty-specs" / slug)
    _git(repo, "commit", "-qam", "reopen")

    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATING
    _merge_into_main(repo, target)
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATING


@pytest.mark.parametrize("squash", [False, True], ids=["merge-commit", "squash"])
def test_kept_target_ref_merged_into_primary_is_published(repo: Path, squash: bool) -> None:
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ1BB")
    _merge_into_main(repo, target, squash=squash)

    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.PUBLISHED


def test_landing_merged_only_on_the_remote_primary_is_published(repo: Path) -> None:
    """A pull request merged on the remote counts before the local Primary Branch is pulled."""
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ1CC")
    local_main = _git(repo, "rev-parse", "main").stdout.strip()
    _merge_into_main(repo, target)
    merged = _git(repo, "rev-parse", "main").stdout.strip()
    _git(repo, "update-ref", "refs/remotes/origin/main", merged)
    _git(repo, "update-ref", "refs/heads/main", local_main)
    _git(repo, "checkout", "-q", target)

    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.PUBLISHED


def test_primary_carrying_the_mission_without_its_landing_is_not_published(repo: Path) -> None:
    """Negative case: the Mission's planning reached ``main`` before consolidation; its landing did not."""
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ1DD")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", f"{target}~1", "-m", "Merge the planning only")
    _git(repo, "checkout", "-q", target)

    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATED


def test_target_ref_that_is_the_primary_branch_is_published_once_the_record_closes(repo: Path) -> None:
    slug, mission_id, _target = _landed_coord_mission(repo, mid8="01KZQ1EE", target_branch="main")
    record = _open_record(repo, mission_id)
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATING

    record.unlink()
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.PUBLISHED


# ---------------------------------------------------------------------------
# Routing once consolidation has closed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", _CLOSED_ON_SURFACE_KINDS, ids=lambda k: k.value)
def test_closed_unpublished_coordination_write_routes_to_the_target_ref(repo: Path, kind: MissionArtifactKind) -> None:
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ2AA")

    assert resolve_placement_only(repo, slug, kind=kind) == CommitTarget(ref=target)
    assert placement_seam(repo, slug).write_dir(kind).path == repo / "kitty-specs" / slug


@pytest.mark.parametrize("kind", _CLOSED_ON_SURFACE_KINDS, ids=lambda k: k.value)
def test_published_with_kept_target_ref_routes_to_the_primary_branch(repo: Path, kind: MissionArtifactKind) -> None:
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ2BB")
    _merge_into_main(repo, target)

    assert resolve_placement_only(repo, slug, kind=kind) == CommitTarget(ref="main")
    assert placement_seam(repo, slug).write_dir(kind).path == repo / "kitty-specs" / slug


@pytest.mark.parametrize("publish", [False, True], ids=["consolidated", "published"])
@pytest.mark.parametrize(
    "kind",
    [MissionArtifactKind.ACCEPTANCE_MATRIX, MissionArtifactKind.ISSUE_MATRIX, MissionArtifactKind.REVIEW_CYCLE, MissionArtifactKind.DECISION_LOG],
    ids=lambda k: k.value,
)
def test_closed_reads_follow_the_writes_to_the_consolidated_surface(repo: Path, kind: MissionArtifactKind, publish: bool) -> None:
    """Reads resolve where ``write_dir`` writes once consolidation has closed, never the retained coordination surface."""
    from mission_runtime import TopologySurface, resolve_artifact_surface

    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ3AA")
    if publish:
        _merge_into_main(repo, target)

    resolved = resolve_artifact_surface(repo, slug, kind)

    assert resolved.surface_kind is TopologySurface.CONSOLIDATED
    assert resolved.path == placement_seam(repo, slug).write_dir(kind).path == repo / "kitty-specs" / slug


def test_consolidating_reads_still_probe_the_coordination_surface(repo: Path) -> None:
    """consolidate's own window is unchanged: an unmaterialised coordination worktree still fails loud (#4959)."""
    from mission_runtime import resolve_artifact_surface
    from specify_cli.coordination.surface_resolver import CoordinationWorktreeUnmaterialized

    slug, mission_id, _target = _landed_coord_mission(repo, mid8="01KZQ3BB")
    _open_record(repo, mission_id)

    with pytest.raises(CoordinationWorktreeUnmaterialized):
        resolve_artifact_surface(repo, slug, MissionArtifactKind.ACCEPTANCE_MATRIX)


def test_the_write_gate_follows_the_invoking_branch_when_it_carries_the_landing(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Operator ruling 2026-12-13: a closed-phase write lands on the invoking checkout's branch.

    A branch made from the landed target carries the landing (content, whatever its name), so the
    gate returns it and the placement agrees. A branch at a pre-landing commit does not: the gate
    refuses before anything is written, naming a branch that does, while ``write_dir`` (shared by
    probes) keeps resolving.
    """
    from mission_runtime import ActionContextError, assert_consolidated_write_checkout

    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ4AA")
    _git(repo, "checkout", "-q", "-b", "topic/verdict", target)

    destination = assert_consolidated_write_checkout(repo, slug, MissionArtifactKind.ACCEPTANCE_MATRIX)

    assert destination is not None and destination[1] == "topic/verdict"
    assert resolve_placement_only(repo, slug, kind=MissionArtifactKind.ACCEPTANCE_MATRIX) == CommitTarget(ref="topic/verdict")

    stale = repo.parent / "stale"
    _git(repo, "worktree", "add", "-q", "-b", "stale", str(stale), f"{target}~1")
    monkeypatch.chdir(stale)
    with pytest.raises(ActionContextError) as refused:
        assert_consolidated_write_checkout(repo, slug, MissionArtifactKind.ACCEPTANCE_MATRIX)
    assert refused.value.code == "CONSOLIDATED_CHECKOUT_MISMATCH"
    assert target in str(refused.value)
    assert placement_seam(repo, slug).write_dir(MissionArtifactKind.ACCEPTANCE_MATRIX).path == repo / "kitty-specs" / slug


def test_a_published_status_write_location_resolves_from_a_checkout_off_the_primary_branch(repo: Path) -> None:
    """The normal state after a pull request merge: the operator stays on the feature branch.

    ``write_dir(STATUS_STATE)`` (retrospect, materialize, preflight probes) must keep resolving;
    only the write seam's gate refuses an actual commit from the wrong checkout.
    """
    from mission_runtime import assert_consolidated_write_checkout

    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ4BB")
    _merge_into_main(repo, target)
    _git(repo, "checkout", "-q", target)

    assert placement_seam(repo, slug).write_dir(MissionArtifactKind.STATUS_STATE).path == repo / "kitty-specs" / slug
    assert_consolidated_write_checkout(repo, slug, MissionArtifactKind.PRIMARY_METADATA)  # a PRIMARY kind is not gated


def _record_one_decision(slug: str, repo: Path) -> None:
    """Record one answered decision through the runtime's decision-log writer, as ``next`` does."""
    from spec_kitty_events.mission_next import DecisionInputAnsweredPayload, RuntimeActorIdentity

    from runtime.next._internal_runtime.events import NullEmitter
    from runtime.next.runtime_bridge_decision_log import _wrap_with_decision_git_log

    actor = RuntimeActorIdentity(actor_id="test-agent", actor_type="llm")
    wrapped = _wrap_with_decision_git_log(NullEmitter(), slug, repo)
    wrapped.emit_decision_input_answered(DecisionInputAnsweredPayload(run_id="run-001", decision_id="dec-001", answer="A", actor=actor))


@pytest.mark.parametrize("publish", [False, True], ids=["consolidated", "published"])
def test_a_decision_recorded_after_close_is_committed_on_the_invoking_branch(repo: Path, publish: bool) -> None:
    """The DECISION_LOG ruling, end to end through the one decision-log writer (the runtime bridge).

    After close a recorded decision is appended in the invoking checkout and committed on its
    branch, never on the coordination branch. Published and run on protected ``main``, the writer
    refuses before any event is appended, and a topic branch made from ``main`` takes the log.
    """
    from runtime.next.runtime_bridge_decision_log import DecisionGitLogUnavailable

    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ5AA")
    relative = f"kitty-specs/{slug}/decisions.events.jsonl"
    branch = target
    if publish:
        _merge_into_main(repo, target)
        with pytest.raises(DecisionGitLogUnavailable, match="PROTECTED_BRANCH_REFUSED"):
            _record_one_decision(slug, repo)
        assert not (repo / relative).exists()
        branch = "decisions/topic"
        _git(repo, "switch", "-q", "-c", branch)
    others_before = _git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "--exclude", f"refs/heads/{branch}").stdout
    tip_before = _git(repo, "rev-parse", branch).stdout.strip()

    _record_one_decision(slug, repo)

    assert _git(repo, "rev-parse", f"{branch}~1").stdout.strip() == tip_before
    assert _git(repo, "show", "--name-only", "--format=", branch).stdout.split() == [relative]
    assert '"DecisionInputAnswered"' in _git(repo, "show", f"{branch}:{relative}").stdout
    assert _git(repo, "status", "--porcelain", "--untracked-files=all").stdout.strip() == ""
    assert _git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "--exclude", f"refs/heads/{branch}").stdout == others_before


def test_a_decision_from_a_checkout_without_the_landing_is_refused_and_nothing_is_appended(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The stale-checkout row: ``CONSOLIDATED_CHECKOUT_MISMATCH`` before any event is appended."""
    from runtime.next.runtime_bridge_decision_log import DecisionGitLogUnavailable

    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ5BB")
    stale = repo.parent / "stale"
    _git(repo, "worktree", "add", "-q", "-b", "stale", str(stale), f"{target}~1")
    refs_before = _git(repo, "for-each-ref", "--format=%(refname) %(objectname)").stdout
    monkeypatch.chdir(stale)

    with pytest.raises(DecisionGitLogUnavailable, match="CONSOLIDATED_CHECKOUT_MISMATCH"):
        _record_one_decision(slug, repo)

    for checkout in (repo, stale):
        assert not (checkout / "kitty-specs" / slug / "decisions.events.jsonl").exists()
        assert _git(checkout, "status", "--porcelain", "--untracked-files=all").stdout.strip() == ""
    assert _git(repo, "for-each-ref", "--format=%(refname) %(objectname)").stdout == refs_before


def test_a_consolidate_run_keeps_its_whole_window_open(repo: Path) -> None:
    """A consolidate run (a re-run that finishes a refused teardown, say) still integrates the coordination branch.

    Before its claim opens the record, the run's own steps must not see the Mission as closed.
    """
    from mission_runtime import consolidation_run

    slug, _mission_id, _target = _landed_coord_mission(repo, mid8="01KZQ6AA")
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATED

    @consolidation_run
    def _inside() -> LifecyclePhase:
        return resolve_lifecycle_phase(slug, repo)

    assert _inside() is LifecyclePhase.CONSOLIDATING
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATED


# ---------------------------------------------------------------------------
# The open record of a landed Mission (the write entry points' operator notice)
# ---------------------------------------------------------------------------


def test_a_landed_mission_with_an_open_record_and_no_run_names_that_record(repo: Path) -> None:
    """The record is named only while it exists, and never to the consolidate run that owns it."""
    from mission_runtime import consolidation_run, open_consolidation_record_after_landing

    slug, mission_id, _target = _landed_coord_mission(repo, mid8="01KZQ7AA")
    assert open_consolidation_record_after_landing(slug, repo) is None

    record = _open_record(repo, mission_id)
    assert open_consolidation_record_after_landing(slug, repo) == record

    @consolidation_run
    def _inside() -> Path | None:
        return open_consolidation_record_after_landing(slug, repo)

    assert _inside() is None
    assert open_consolidation_record_after_landing(slug, repo) == record


def test_a_record_of_a_mission_that_has_not_landed_is_not_named(repo: Path) -> None:
    """Negative cases: a first consolidation in flight (no baseline yet) and a reopened Mission."""
    from mission_runtime import open_consolidation_record_after_landing
    from specify_cli.mission_metadata import clear_merge_metadata

    mission_id = "01KZQ7BB0000000000000000"
    unlanded = "never-landed-01KZQ7BB"
    _write_meta(repo / "kitty-specs" / unlanded, mission_slug=unlanded, mission_id=mission_id, mid8="01KZQ7BB", target_branch="main")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "scaffold")
    _open_record(repo, mission_id)
    assert open_consolidation_record_after_landing(unlanded, repo) is None

    slug, reopened_id, _target = _landed_coord_mission(repo, mid8="01KZQ7CC")
    record = _open_record(repo, reopened_id)
    assert open_consolidation_record_after_landing(slug, repo) == record
    clear_merge_metadata(repo / "kitty-specs" / slug)
    assert open_consolidation_record_after_landing(slug, repo) is None


# ---------------------------------------------------------------------------
# Publish detection reads the Primary Branch's own copy of meta.json
# ---------------------------------------------------------------------------


def test_a_corrupt_meta_reads_as_not_yet_consolidated(repo: Path) -> None:
    """The phase probe degrades an unreadable ``meta.json`` to the absent-baseline answer; it never raises."""
    slug, _mission_id, _target = _landed_coord_mission(repo, mid8="01KZQ8AA")
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATED

    (repo / "kitty-specs" / slug / "meta.json").write_text("{not json", encoding="utf-8")

    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.PRE_CONSOLIDATION


@pytest.mark.parametrize("primary_copy", ["{not json", "[]\n"], ids=["unparseable", "not-an-object"])
def test_an_unusable_meta_on_the_local_primary_is_not_published_until_the_remote_carries_the_landing(repo: Path, primary_copy: str) -> None:
    """A Primary Branch copy that records no baseline proves nothing; the ``origin`` tip is still asked."""
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ8BB")
    _git(repo, "checkout", "-q", "main")
    (repo / "kitty-specs" / slug).mkdir(parents=True)
    (repo / "kitty-specs" / slug / "meta.json").write_text(primary_copy, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "a damaged copy of the Mission on main")
    _git(repo, "checkout", "-q", target)

    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.CONSOLIDATED

    _git(repo, "update-ref", "refs/remotes/origin/main", _git(repo, "rev-parse", target).stdout.strip())
    assert resolve_lifecycle_phase(slug, repo) is LifecyclePhase.PUBLISHED


# ---------------------------------------------------------------------------
# Which checkout carries the landing
# ---------------------------------------------------------------------------


def test_only_a_landed_mission_is_carried_by_a_checkout(repo: Path) -> None:
    """A checkout holding an identical ``meta.json`` carries nothing while no baseline is recorded."""
    from mission_runtime.lifecycle_phase import landing_carried_by

    unlanded = "never-landed-01KZQ9AA"
    _write_meta(repo / "kitty-specs" / unlanded, mission_slug=unlanded, mission_id="01KZQ9AA0000000000000000", mid8="01KZQ9AA", target_branch="main")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "scaffold")
    slug, _mission_id, _target = _landed_coord_mission(repo, mid8="01KZQ9BB")

    assert landing_carried_by(slug, repo, repo) is True
    assert landing_carried_by(unlanded, repo, repo) is False


def _worktree(repo: Path, name: str, start: str) -> Path:
    path = repo.parent / name
    _git(repo, "worktree", "add", "-q", "-b", name, str(path), start)
    return path


def _assert_write_refused(repo: Path, slug: str, target: str, *, current: str) -> None:
    from mission_runtime import ActionContextError, assert_consolidated_write_checkout

    with pytest.raises(ActionContextError) as refused:
        assert_consolidated_write_checkout(repo, slug, MissionArtifactKind.ACCEPTANCE_MATRIX)
    assert refused.value.code == "CONSOLIDATED_CHECKOUT_MISMATCH"
    assert current in str(refused.value)
    assert f"git switch -c <topic> {target}" in str(refused.value)


def test_a_checkout_that_never_held_the_mission_is_refused(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A branch cut from ``main`` before the Mission existed has no ``meta.json`` for it at all."""
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ9CC")
    monkeypatch.chdir(_worktree(repo, "unrelated", "main"))

    _assert_write_refused(repo, slug, target, current="'unrelated'")


def test_a_checkout_whose_committed_meta_is_unreadable_is_refused(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The landing is proven by content: a branch whose ``meta.json`` cannot be read does not carry it."""
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ9DD")
    damaged = _worktree(repo, "damaged", target)
    (damaged / "kitty-specs" / slug / "meta.json").write_text("{not json", encoding="utf-8")
    _git(damaged, "commit", "-qam", "damage meta.json")
    monkeypatch.chdir(damaged)

    _assert_write_refused(repo, slug, target, current="'damaged'")


def test_a_detached_head_that_carries_the_landing_is_refused(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A closed-phase write commits to the invoking checkout's branch, so a checkout on no branch cannot take it."""
    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ9EE")
    _git(repo, "checkout", "-q", "--detach", target)
    monkeypatch.chdir(repo)

    _assert_write_refused(repo, slug, target, current="no branch (a detached HEAD)")


def test_a_write_run_from_outside_any_repository_lands_on_the_repository_root_checkout(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from mission_runtime import assert_consolidated_write_checkout

    slug, _mission_id, target = _landed_coord_mission(repo, mid8="01KZQ9FF")
    outside = tmp_path / "not-a-repository"
    outside.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.chdir(outside)

    assert assert_consolidated_write_checkout(repo, slug, MissionArtifactKind.ACCEPTANCE_MATRIX) == (repo, target)
    assert resolve_placement_only(repo, slug, kind=MissionArtifactKind.ACCEPTANCE_MATRIX) == CommitTarget(ref=target)
