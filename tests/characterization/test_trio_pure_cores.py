"""Direct in->out characterization of the coord-authority trio's pure cores.

WP01 (coord-authority-trio-degod-01KX7094) -- the squad's LAND-BLOCKER: the
functions targeted for SPLIT by WP02/WP03/WP04 must be pinned DIRECTLY, with
a branch-coverage matrix, against the untouched pre-refactor code. The
CLI-envelope (T003) and reducer (T004) layers only prove the scenarios they
happen to exercise -- an internal branch never hit by a chosen end-to-end
scenario can silently change behaviour during a refactor and the suite would
still go green (a false-green). Direct pure-core pinning with an exhaustive
branch matrix is the strong net.

Targets (CC19-37, all currently pure/deterministic given controlled inputs):

* ``acceptance._build_recommended_fix_order``  (pure, no I/O)
* ``acceptance._check_lane_gates``              (CC19; I/O collaborators mocked)
* ``acceptance.collect_feature_summary``        (CC25; wiring, collaborators mocked)
* ``workflow._resolve_review_context``          (CC37; the WP review range and git mocked; #7578 re-pin)
* ``workflow_cores.resolve_review_feedback_context`` / ``has_prior_rejection``
  (the rejection/rewind/resume paths feeding review-context)

Marker: unit only (no subprocess, no real git -- filesystem use is confined
to ``tmp_path``, per the ``unit`` marker's contract in ``pytest.ini``).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kernel.clock import now_utc_iso
from specify_cli import acceptance as acceptance_module
from specify_cli.acceptance import AcceptanceCheckDiagnostic, collect_feature_summary
from specify_cli.acceptance.gates_core import LaneGateOutcome
from specify_cli.cli.commands.agent import workflow as workflow_module
from specify_cli.cli.commands.agent import workflow_executor as executor_module
from specify_cli.cli.commands.agent.tasks_transition_core import (
    is_review_rejection_edge,
)
from specify_cli.cli.commands.agent.workflow import _resolve_review_context
from specify_cli.cli.commands.agent.workflow_cores import (
    has_prior_rejection as _has_prior_rejection,
)
from specify_cli.cli.commands.agent.workflow_cores import (
    resolve_review_feedback_context as _resolve_review_feedback_context,
)
from specify_cli.cli.commands.agent.workflow_cores import (
    validate_force_note,
)
from specify_cli.review.cycle import create_rejected_review_cycle
from specify_cli.review.wp_range import RangeCommit, RangeSource, RangeStatus, WpReviewRange
from specify_cli.status import Lane, StatusEvent
from specify_cli.task_utils import WorkPackage
from specify_cli.workspace.context import ResolvedWorkspace, WorkspaceContext
from tests._support.status_seed import seed_status_event

pytestmark = [pytest.mark.unit]


# ===========================================================================
# Section A -- ``_build_recommended_fix_order`` (pure, no mocking needed)
# ===========================================================================


def _base_fix_order_kwargs() -> dict[str, Any]:
    """All-clear inputs: nothing should recommend anything."""
    return {
        "lanes": {"approved": ["WP01"], "done": ["WP02"]},
        "metadata_issues": [],
        "activity_issues": [],
        "unchecked_tasks": [],
        "needs_clarification": [],
        "missing_artifacts": [],
        "git_dirty": [],
        "path_violations": [],
        "blocked_checks": [],
    }


class TestBuildRecommendedFixOrder:
    """Branch matrix: each independent trigger contributes exactly one line."""

    def test_no_issues_yields_empty_recommendations(self) -> None:
        # Arrange
        kwargs = _base_fix_order_kwargs()

        # Assumption check
        assert not any(v for k, v in kwargs.items() if k != "lanes")

        # Act
        result = acceptance_module._build_recommended_fix_order(**kwargs)

        # Assert
        assert result == []

    def test_git_dirty_recommends_commit_or_discard(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["git_dirty"] = ["kitty-specs/x/spec.md"]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Commit, stash, or discard working tree changes before acceptance."]

    def test_mission_branch_blocked_check_recommends_branch_switch(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["blocked_checks"] = [AcceptanceCheckDiagnostic(check="mission_branch", detail="x")]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Switch to the mission branch or configured target branch named in the branch failure."]

    def test_missing_artifacts_recommends_restore(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["missing_artifacts"] = ["spec.md"]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Restore required mission artifacts before acceptance."]

    def test_metadata_issues_recommends_fix_metadata(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["metadata_issues"] = ["WP01: missing agent"]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Fix work-package metadata issues."]

    def test_non_terminal_lane_recommends_move_to_approved_or_done(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["lanes"] = {"approved": [], "done": [], "in_review": ["WP01"]}

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Move all work packages to approved or done."]

    def test_terminal_only_lanes_do_not_recommend_move(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["lanes"] = {"approved": ["WP01"], "done": ["WP02"], "in_review": []}

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == []

    def test_unchecked_tasks_recommends_completion(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["unchecked_tasks"] = ["- [ ] do the thing"]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Complete unchecked items in tasks.md."]

    def test_needs_clarification_recommends_resolution(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["needs_clarification"] = ["spec.md: NEEDS CLARIFICATION"]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Resolve open NEEDS CLARIFICATION markers."]

    def test_missing_acceptance_matrix_blocked_check_recommends_restore(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["blocked_checks"] = [AcceptanceCheckDiagnostic(check="acceptance_matrix", detail="x")]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Create or restore kitty-specs/<mission>/acceptance-matrix.json."]

    def test_missing_lanes_manifest_blocked_check_recommends_restore(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["blocked_checks"] = [AcceptanceCheckDiagnostic(check="lanes_manifest", detail="x")]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Restore or regenerate kitty-specs/<mission>/lanes.json."]

    def test_evidence_activity_issue_recommends_fill_evidence(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["activity_issues"] = ["Evidence: WP01 criterion 1 missing artifact_ref"]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Fill missing acceptance matrix evidence fields."]

    def test_verdict_activity_issue_recommends_resolve_verdict(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["activity_issues"] = ["Acceptance matrix verdict is 'fail' — negative invariants or criteria not satisfied"]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Resolve pending or failing acceptance matrix criteria and negative invariants."]

    def test_workflow_evidence_activity_issue_recommends_run_evidence(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["activity_issues"] = ["Workflow run evidence required: this mission changes .github/workflows/ci.yml."]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Add successful GitHub Actions run evidence for workflow changes."]

    def test_path_violations_recommends_fix_path_conventions(self) -> None:
        kwargs = _base_fix_order_kwargs()
        kwargs["path_violations"] = ["Path conventions not satisfied."]

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == ["Fix mission path convention violations."]

    def test_every_trigger_together_preserves_fixed_source_order(self) -> None:
        """Recommendations are emitted in the FIXED order the source checks them in,
        regardless of which dict keys the caller happened to populate first --
        this ordering is itself part of current, pinned behaviour."""
        kwargs: dict[str, Any] = {
            "lanes": {"approved": [], "done": [], "for_review": ["WP01"]},
            "metadata_issues": ["WP01: missing agent"],
            "activity_issues": [
                "Evidence: WP01 missing artifact_ref",
                "Acceptance matrix verdict is 'pending' — criteria or invariants have not been verified",
                "Workflow run evidence required: changes .github/workflows/ci.yml.",
            ],
            "unchecked_tasks": ["- [ ] todo"],
            "needs_clarification": ["spec.md: NEEDS CLARIFICATION"],
            "missing_artifacts": ["spec.md"],
            "git_dirty": ["spec.md"],
            "path_violations": ["Path conventions not satisfied."],
            "blocked_checks": [
                AcceptanceCheckDiagnostic(check="mission_branch", detail="x"),
                AcceptanceCheckDiagnostic(check="acceptance_matrix", detail="x"),
                AcceptanceCheckDiagnostic(check="lanes_manifest", detail="x"),
            ],
        }

        result = acceptance_module._build_recommended_fix_order(**kwargs)

        assert result == [
            "Commit, stash, or discard working tree changes before acceptance.",
            "Switch to the mission branch or configured target branch named in the branch failure.",
            "Restore required mission artifacts before acceptance.",
            "Fix work-package metadata issues.",
            "Move all work packages to approved or done.",
            "Complete unchecked items in tasks.md.",
            "Resolve open NEEDS CLARIFICATION markers.",
            "Create or restore kitty-specs/<mission>/acceptance-matrix.json.",
            "Restore or regenerate kitty-specs/<mission>/lanes.json.",
            "Fill missing acceptance matrix evidence fields.",
            "Resolve pending or failing acceptance matrix criteria and negative invariants.",
            "Add successful GitHub Actions run evidence for workflow changes.",
            "Fix mission path convention violations.",
        ]


# ===========================================================================
# Section B -- ``_check_lane_gates`` (CC19) -- I/O collaborators mocked
# ===========================================================================


def _matrix(negative_invariants: list[Any] | None = None, overall_verdict: str = "pass") -> SimpleNamespace:
    # ``criteria`` is read by ``deferred_criteria_disclosures`` since #7308; a real
    # ``AcceptanceMatrix`` always carries it.
    return SimpleNamespace(negative_invariants=negative_invariants or [], overall_verdict=overall_verdict, criteria=[])


class TestCheckLaneGates:
    """Branch matrix over lanes.json / target-branch / matrix state."""

    def test_corrupt_lanes_json_blocks_and_skips_all_checks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # Arrange
        from specify_cli.lanes.persistence import CorruptLanesError

        def _raise(_feature_dir: Path) -> Any:
            raise CorruptLanesError("lanes.json: invalid JSON at line 3")

        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", _raise)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        # Assumption check
        assert activity_issues == [] and skipped == [] and blocked == []

        # Act
        acceptance_module._check_lane_gates(tmp_path, tmp_path, "main", activity_issues, skipped, blocked)

        # Assert
        assert {item.check for item in blocked} == {"lanes_manifest"}
        assert activity_issues and "invalid JSON" in activity_issues[0]
        assert {item.check for item in skipped} == {
            "acceptance_matrix_presence",
            "acceptance_matrix_evidence",
            "negative_invariants",
            "acceptance_matrix_verdict",
        }

    def test_missing_lanes_manifest_blocks_and_skips_all_checks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """#4891: a genuinely absent lanes.json must fail closed, not silently no-op."""
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "main", activity_issues, skipped, blocked)

        assert {item.check for item in blocked} == {"lanes_manifest"}
        assert activity_issues != []
        assert {item.check for item in skipped} == {
            "acceptance_matrix_presence",
            "acceptance_matrix_evidence",
            "negative_invariants",
            "acceptance_matrix_verdict",
        }

    def test_target_branch_mismatch_between_meta_and_lanes_blocks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr(acceptance_module, "read_target_branch_from_meta", lambda _fd: "main")
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "feat/target", activity_issues, skipped, blocked)

        assert {item.check for item in blocked} == {"mission_branch"}
        assert "target branch mismatch" in activity_issues[0]
        assert {item.check for item in skipped} == {  # include_matrix_presence=True
            "acceptance_matrix_presence",
            "acceptance_matrix_evidence",
            "negative_invariants",
            "acceptance_matrix_verdict",
        }

    def test_branch_outside_allowed_set_blocks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr(acceptance_module, "read_target_branch_from_meta", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: True)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "some-other-branch", activity_issues, skipped, blocked)

        assert {item.check for item in blocked} == {"mission_branch"}
        assert "must run on mission or target branch" in activity_issues[0]

    def test_detached_head_reports_detached_head_label(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr(acceptance_module, "read_target_branch_from_meta", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: True)
        activity_issues: list[str] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, None, activity_issues, [], [])

        assert "detached HEAD" in activity_issues[0]

    def test_planning_artifact_only_mission_skips_matrix_entirely(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr(acceptance_module, "read_target_branch_from_meta", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: False)

        def _fail_if_called(_fd: Path) -> Any:
            raise AssertionError("read_acceptance_matrix must not be called for planning-artifact-only missions")

        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", _fail_if_called)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "feat/target", activity_issues, skipped, blocked)

        assert activity_issues == [] and blocked == []
        assert {item.check for item in skipped} == {  # include_matrix_presence=True
            "acceptance_matrix_presence",
            "acceptance_matrix_evidence",
            "negative_invariants",
            "acceptance_matrix_verdict",
        }

    def test_missing_acceptance_matrix_blocks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr(acceptance_module, "read_target_branch_from_meta", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: True)
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: None)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "kitty/mission-x", activity_issues, skipped, blocked)

        assert {item.check for item in blocked} == {"acceptance_matrix"}
        assert {item.check for item in skipped} == {  # include_matrix_presence=False (default)
            "acceptance_matrix_evidence",
            "negative_invariants",
            "acceptance_matrix_verdict",
        }

    def _patch_matrix_reads(self, monkeypatch: pytest.MonkeyPatch, matrix: SimpleNamespace, *, evidence_errors: list[str] | None = None) -> None:
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr(acceptance_module, "read_target_branch_from_meta", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: True)
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: matrix)
        monkeypatch.setattr("specify_cli.acceptance.matrix.validate_matrix_evidence", lambda _m: evidence_errors or [])
        # WP02 (accept-fails-closed): the gate now persists the recomputed
        # verdict through the shared locked seam
        # (``locked_reread_splice_and_write``) instead of the raw
        # ``write_acceptance_matrix`` overwrite -- ``_matrix()`` here is a bare
        # SimpleNamespace whose rows carry none of the id/definition fields
        # ``splice_owned_rows`` needs, so the seam itself is stubbed (not
        # exercised -- that's WP01's own coverage in ``test_matrix_write_seam*``)
        # to just return the already-mutated matrix unchanged, mirroring a
        # re-read that found no concurrent writer. Tests that specifically
        # exercise the write override this with their own monkeypatch call
        # afterwards (setattr is last-wins).
        monkeypatch.setattr(
            "specify_cli.acceptance.matrix.locked_reread_splice_and_write",
            lambda **_kw: (matrix, None),
        )

    def test_negative_invariants_enforced_and_matrix_written_when_mutate_true(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = _matrix(negative_invariants=[SimpleNamespace(name="no-secrets")])
        self._patch_matrix_reads(monkeypatch, matrix)
        enforce_calls: list[Any] = []
        write_calls: list[Any] = []

        def _fake_enforce(_repo: Path, invariants: list[Any], *, context: Any = None) -> list[Any]:
            enforce_calls.append(invariants)
            return invariants

        def _fake_seam(**_kw: Any) -> tuple[Any, None]:
            write_calls.append(matrix)
            return matrix, None

        monkeypatch.setattr("specify_cli.acceptance.matrix.enforce_negative_invariants", _fake_enforce)
        monkeypatch.setattr("specify_cli.acceptance.matrix.locked_reread_splice_and_write", _fake_seam)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "kitty/mission-x", activity_issues, skipped, [], mutate_matrix=True)

        assert enforce_calls and write_calls
        assert not any(item.check == "negative_invariants" for item in skipped)

    def test_negative_invariants_skipped_when_mutate_false_diagnose_mode(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = _matrix(negative_invariants=[SimpleNamespace(name="no-secrets")])
        self._patch_matrix_reads(monkeypatch, matrix)

        def _fail_if_called(*_a: Any, **_k: Any) -> Any:
            raise AssertionError("enforce_negative_invariants must not run in diagnose (mutate_matrix=False) mode")

        monkeypatch.setattr("specify_cli.acceptance.matrix.enforce_negative_invariants", _fail_if_called)
        monkeypatch.setattr("specify_cli.acceptance.matrix.locked_reread_splice_and_write", _fail_if_called)
        skipped: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "kitty/mission-x", [], skipped, [], mutate_matrix=False)

        assert any(item.check == "negative_invariants" and "diagnose mode is read-only" in item.detail for item in skipped)

    def test_evidence_errors_become_activity_issues(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = _matrix()
        self._patch_matrix_reads(monkeypatch, matrix, evidence_errors=["WP01 criterion 1: missing artifact_ref"])
        activity_issues: list[str] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "kitty/mission-x", activity_issues, [], [])

        assert activity_issues == ["Evidence: WP01 criterion 1: missing artifact_ref"]

    def test_verdict_fail_becomes_activity_issue(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = _matrix(overall_verdict="fail")
        self._patch_matrix_reads(monkeypatch, matrix)
        activity_issues: list[str] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "kitty/mission-x", activity_issues, [], [])

        assert any("verdict is 'fail'" in issue for issue in activity_issues)

    def test_verdict_pending_becomes_activity_issue(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = _matrix(overall_verdict="pending")
        self._patch_matrix_reads(monkeypatch, matrix)
        activity_issues: list[str] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "kitty/mission-x", activity_issues, [], [])

        assert any("verdict is 'pending'" in issue for issue in activity_issues)

    def test_verdict_pass_is_silent(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = _matrix(overall_verdict="pass")
        self._patch_matrix_reads(monkeypatch, matrix)
        activity_issues: list[str] = []
        blocked: list[AcceptanceCheckDiagnostic] = []
        skipped: list[AcceptanceCheckDiagnostic] = []

        acceptance_module._check_lane_gates(tmp_path, tmp_path, "kitty/mission-x", activity_issues, skipped, blocked)

        assert activity_issues == [] and blocked == [] and skipped == []


# ===========================================================================
# Section C -- ``_resolve_review_context`` (CC37) -- the WP review range and git mocked
# ===========================================================================


def _lane_workspace(*, wp_id: str, branch_name: str | None, context: WorkspaceContext | None = None) -> ResolvedWorkspace:
    return ResolvedWorkspace(
        mission_slug="trio-mission",
        wp_id=wp_id,
        execution_mode="code_change",
        mode_source="frontmatter",
        resolution_kind="lane_workspace",
        workspace_name=f"trio-mission-lane-{wp_id.lower()}",
        worktree_path=Path("/does-not-matter"),
        branch_name=branch_name,
        lane_id="lane-a",
        lane_wp_ids=[wp_id],
        context=context,
    )


def _repo_root_workspace(*, wp_id: str) -> ResolvedWorkspace:
    return ResolvedWorkspace(
        mission_slug="trio-mission",
        wp_id=wp_id,
        execution_mode="planning_artifact",
        mode_source="frontmatter",
        resolution_kind="repo_root",
        workspace_name="trio-mission-repo-root",
        worktree_path=Path("/does-not-matter"),
        branch_name=None,
        lane_id=None,
        lane_wp_ids=[],
        context=None,
    )


def _seam_stub(read_dir: Path) -> SimpleNamespace:
    """A :class:`PlacementSeam` double whose ``.read_dir(kind)`` returns *read_dir*.

    2026-07-27 re-pin: ``_resolve_review_context`` used to resolve the mission
    dir through the kind-blind ``workflow.resolve_planning_read_dir``; the
    read-surface migration routed every workflow.py read onto
    ``_workflow_placement_seam(...).read_dir(<MissionArtifactKind>)``. Stubbing
    the seam *constructor* (rather than the per-read wrapper) keeps the tests
    exercising the production ``_resolve_workflow_read_dir`` kind routing while
    isolating them from real filesystem/topology resolution — the same
    isolation the old ``resolve_planning_read_dir`` stub provided.
    """
    return SimpleNamespace(read_dir=lambda _kind: read_dir)


_BASE = "a" * 40
_TIP = "b" * 40


def _review_range(*, base: str | None, commits: int = 0) -> WpReviewRange:
    if base is None:
        return WpReviewRange.unavailable("WP01", "not_recorded")
    return WpReviewRange(
        wp_id="WP01",
        base=base,
        tip=_TIP,
        base_source=RangeSource.RECORDED_WINDOW,
        tip_source=RangeSource.RECORDED_SUBMISSION,
        gap=None,
        status=RangeStatus.RECORDED,
        commits=tuple(RangeCommit(sha=f"{index:040d}", subject=f"c{index}") for index in range(commits)),
    )


def _patch_range(monkeypatch: pytest.MonkeyPatch, review_range: WpReviewRange) -> list[dict[str, Any]]:
    """Stub the one range authority; return the recorded calls (re-pin, #7578: the range replaces the claim-commit / base-search arms)."""
    calls: list[dict[str, Any]] = []

    def _resolve(repo_root: Path, mission_slug: str, wp_id: str, **kwargs: Any) -> WpReviewRange:
        calls.append({"repo_root": repo_root, "mission_slug": mission_slug, "wp_id": wp_id, **kwargs})
        return review_range

    monkeypatch.setattr(executor_module, "resolve_wp_review_range", _resolve)
    return calls


def _no_git(*args: Any, **_kw: Any) -> SimpleNamespace:
    raise AssertionError(f"unexpected git invocation: {args}")


class TestResolveReviewContext:
    """Branch matrix over workspace existence / resolution_kind / the WP review range (#7578 re-pin)."""

    def test_nonexistent_workspace_returns_default_context(self, tmp_path: Path) -> None:
        missing = tmp_path / "nope"

        ctx = _resolve_review_context(missing, tmp_path, "trio-mission", "WP01", [])

        assert ctx == {
            "branch_name": "unknown",
            "base_branch": "unknown",
            "mission_branch": "unknown",
            "lane_branch": "unknown",
            "base_ref": "unknown",
            "commit_count": 0,
        }

    def test_repo_root_kind_with_claim_commit_found(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): the base is the WP review range base, scoped to the WP's owned_files, never a claim commit."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _repo_root_workspace(wp_id="WP01"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        calls = _patch_range(monkeypatch, _review_range(base=_BASE, commits=3))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP01", ["src/a.py"])

        assert ctx["branch_name"] == "HEAD"
        assert ctx["base_branch"] == _BASE
        assert ctx["lane_branch"] == "HEAD"
        assert ctx["base_ref"] == _BASE
        assert ctx["commit_count"] == 3
        assert calls == [{"repo_root": tmp_path, "mission_slug": "trio-mission", "wp_id": "WP01", "owned_files": ["src/a.py"], "owned": None}]

    def test_repo_root_kind_claim_commit_not_found_returns_default(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): an unavailable range leaves the base unknown and carries the range for its notice."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _repo_root_workspace(wp_id="WP01"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        review_range = _review_range(base=None)
        _patch_range(monkeypatch, review_range)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP01", [])

        assert ctx["base_branch"] == "unknown" and ctx["base_ref"] == "unknown"
        assert ctx["commit_count"] == 0
        assert ctx["review_range"] is review_range

    def test_repo_root_kind_rev_list_failure_defaults_commit_count_to_one(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): the count is the range's listed commits (a failed listing lists none), never a rev-list fallback."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _repo_root_workspace(wp_id="WP01"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        _patch_range(monkeypatch, _review_range(base=_BASE, commits=0))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP01", [])

        assert ctx["commit_count"] == 0

    def test_lane_workspace_current_branch_missing_returns_default(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _lane_workspace(wp_id="WP02", branch_name="kitty/mission-x-lane-a"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        monkeypatch.setattr("specify_cli.core.git_ops.get_current_branch", lambda _wp: None)
        _patch_range(monkeypatch, _review_range(base=None))

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP02", [])

        assert ctx["branch_name"] == "unknown"
        assert ctx["mission_branch"] == "unknown"

    def test_base_ref_resolved_from_lanes_manifest_mission_branch(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): the manifest still names the mission branch; the review base is the range base, not that branch."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _lane_workspace(wp_id="WP02", branch_name="kitty/mission-x-lane-a"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr("specify_cli.core.git_ops.get_current_branch", lambda _wp: "kitty/mission-x-lane-a")
        _patch_range(monkeypatch, _review_range(base=_BASE, commits=5))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP02", [])

        assert ctx["mission_branch"] == "kitty/mission-x"
        assert ctx["base_branch"] == _BASE
        assert ctx["base_ref"] == _BASE
        assert ctx["commit_count"] == 5

    def test_base_ref_resolved_from_workspace_context_base_branch(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): a workspace context's ``base_branch`` no longer becomes the review base."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        wctx = WorkspaceContext(
            wp_id="WP02",
            mission_slug="trio-mission",
            worktree_path=".worktrees/trio-mission-lane-a",
            branch_name="kitty/mission-x-lane-a",
            base_branch="main",
            base_commit=None,
            dependencies=[],
            created_at="2026-01-01T00:00:00Z",
            created_by="implement-command",
            vcs_backend="git",
            lane_id="lane-a",
            lane_wp_ids=["WP02"],
        )
        monkeypatch.setattr(
            workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _lane_workspace(wp_id="WP02", branch_name="kitty/mission-x-lane-a", context=wctx)
        )
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        monkeypatch.setattr("specify_cli.core.git_ops.get_current_branch", lambda _wp: "kitty/mission-x-lane-a")
        _patch_range(monkeypatch, _review_range(base=_BASE, commits=2))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP02", [])

        assert ctx["base_branch"] == _BASE
        assert ctx["mission_branch"] == "main"
        assert ctx["commit_count"] == 2

    def test_unknown_base_ref_discovers_candidate_via_dependency(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): no dependency-branch candidate search runs; the range base stands."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        current = _lane_workspace(wp_id="WP02", branch_name="kitty/mission-x-lane-b")
        resolved: list[str] = []

        def _fake_resolve(_repo_root: Path, _slug: str, wp_id: str) -> ResolvedWorkspace:
            resolved.append(wp_id)
            return current

        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", _fake_resolve)
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        monkeypatch.setattr("specify_cli.core.git_ops.get_current_branch", lambda _wp: "kitty/mission-x-lane-b")
        _patch_range(monkeypatch, _review_range(base=_BASE, commits=1))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP02", [])

        assert ctx["base_branch"] == _BASE
        assert ctx["commit_count"] == 1
        assert resolved == ["WP02"], "the dependency WP's workspace is no longer resolved for a base search"

    def test_unknown_base_ref_falls_back_to_well_known_branch(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): no well-known-branch (``main`` / ``2.x`` / ...) fallback; the range base stands."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _lane_workspace(wp_id="WP02", branch_name="kitty/mission-x-lane-a"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        monkeypatch.setattr("specify_cli.core.git_ops.get_current_branch", lambda _wp: "kitty/mission-x-lane-a")
        _patch_range(monkeypatch, _review_range(base=_BASE, commits=7))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP02", [])

        assert ctx["base_branch"] == _BASE
        assert ctx["commit_count"] == 7

    def test_unknown_base_ref_no_candidate_survives_stays_unknown(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): an unavailable range leaves the base unknown; the branch is still shown."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _lane_workspace(wp_id="WP02", branch_name="kitty/mission-x-lane-a"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        monkeypatch.setattr("specify_cli.core.git_ops.get_current_branch", lambda _wp: "kitty/mission-x-lane-a")
        _patch_range(monkeypatch, _review_range(base=None))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP02", [])

        assert ctx["base_branch"] == "unknown"
        assert ctx["commit_count"] == 0
        # branch_name/lane_branch were resolved for display although the range is unavailable --
        # a genuine PARTIAL fill, not a full reset to the all-unknown default.
        assert ctx["branch_name"] == "kitty/mission-x-lane-a"

    def test_known_base_ref_rev_list_failure_yields_zero_commit_count(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Re-pin (#7578): the count is the range's listed commits; the mission branch is never the base."""
        workspace_path = tmp_path / "workspace"
        workspace_path.mkdir()
        monkeypatch.setattr(workflow_module, "resolve_workspace_for_wp", lambda *_a, **_k: _lane_workspace(wp_id="WP02", branch_name="kitty/mission-x-lane-a"))
        monkeypatch.setattr(workflow_module, "_workflow_placement_seam", lambda *_a, **_k: _seam_stub(tmp_path / "kitty-specs" / "trio-mission"))
        monkeypatch.setattr(
            "specify_cli.lanes.persistence.read_lanes_json",
            lambda _fd: SimpleNamespace(mission_branch="kitty/mission-x"),
        )
        monkeypatch.setattr("specify_cli.core.git_ops.get_current_branch", lambda _wp: "kitty/mission-x-lane-a")
        _patch_range(monkeypatch, _review_range(base=_BASE, commits=0))
        monkeypatch.setattr(workflow_module.subprocess, "run", _no_git)

        ctx = _resolve_review_context(workspace_path, tmp_path, "trio-mission", "WP02", [])

        assert ctx["base_branch"] == _BASE
        assert ctx["commit_count"] == 0


# ===========================================================================
# Section D -- rejection/rewind/resume paths feeding review-context
# ===========================================================================


def _write_events(feature_dir: Path, events: list[StatusEvent]) -> None:
    for event in events:
        seed_status_event(feature_dir, event)


def _seed_rejected_review_cycle(repo_root: Path, *, wp_id: str, wp_slug: str) -> str:
    """Create a REAL review-cycle artifact via the canonical writer.

    Uses ``create_rejected_review_cycle`` (the exact production write path
    ``tasks.py::_persist_review_feedback`` calls on rejection) rather than a
    hand-written markdown file, so the artifact's on-disk shape is genuinely
    valid and ``resolve_review_cycle_pointer`` accepts it.
    """
    feedback_source = repo_root / "feedback-source.md"
    feedback_source.write_text("Reviewer feedback: fix the thing.\n", encoding="utf-8")
    created = create_rejected_review_cycle(
        main_repo_root=repo_root,
        mission_slug="trio-mission",
        wp_id=wp_id,
        wp_slug=wp_slug,
        feedback_source=feedback_source,
        reviewer_agent="reviewer-renata",
    )
    pointer: str = created.pointer
    return pointer


def _event(*, wp_id: str, from_lane: Lane, to_lane: Lane, review_ref: str | None = None, event_id: str) -> StatusEvent:
    return StatusEvent(
        event_id=event_id,
        mission_slug="trio-mission",
        wp_id=wp_id,
        from_lane=from_lane,
        to_lane=to_lane,
        at=now_utc_iso(),
        actor="reviewer-renata",
        force=False,
        execution_mode="worktree",
        review_ref=review_ref,
    )


class TestReviewFeedbackAndRejectionResumePaths:
    """``_resolve_review_feedback_context`` / ``_has_prior_rejection`` pin the
    rejection -> rewind -> resume lifecycle that feeds the review-context
    surface with the reviewer's feedback pointer."""

    def test_no_events_and_no_frontmatter_marker_means_no_feedback(self, tmp_path: Path) -> None:
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        feature_dir.mkdir(parents=True)

        result = _resolve_review_feedback_context(feature_dir, "WP01", "work_package_id: WP01\n")

        assert result == (False, None, None, None)

    def test_canonical_review_ref_from_rejection_event_wins(self, tmp_path: Path) -> None:
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        feature_dir.mkdir(parents=True)
        pointer = _seed_rejected_review_cycle(tmp_path, wp_id="WP01", wp_slug="WP01")
        _write_events(
            feature_dir,
            [
                _event(wp_id="WP01", from_lane=Lane.IN_REVIEW, to_lane=Lane.PLANNED, review_ref=pointer, event_id="01REJECTEVT0000000000000A"),
            ],
        )

        result = _resolve_review_feedback_context(feature_dir, "WP01", "work_package_id: WP01\n")

        assert result[0] is True
        assert result[1] == pointer
        assert result[3] == "canonical"

    def test_sentinel_review_ref_is_skipped_without_frontmatter_fallback(self, tmp_path: Path) -> None:
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        feature_dir.mkdir(parents=True)
        _write_events(
            feature_dir,
            [
                _event(
                    wp_id="WP01",
                    from_lane=Lane.FOR_REVIEW,
                    to_lane=Lane.IN_REVIEW,
                    review_ref="action-review-claim",
                    event_id="01CLAIMEVT00000000000000A",
                ),
            ],
        )
        frontmatter = 'review_status: "has_feedback"\nreview_feedback: "legacy-ref"\n'

        result = _resolve_review_feedback_context(feature_dir, "WP01", frontmatter)

        assert result == (False, None, None, None)

    def test_has_prior_rejection_false_when_no_subtask_dir(self, tmp_path: Path) -> None:
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        feature_dir.mkdir(parents=True)

        assert _has_prior_rejection(feature_dir, "WP01-title", "WP01") is False

    def test_has_prior_rejection_false_when_no_review_cycle_files(self, tmp_path: Path) -> None:
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        (feature_dir / "tasks" / "WP01-title").mkdir(parents=True)

        assert _has_prior_rejection(feature_dir, "WP01-title", "WP01") is False

    def test_has_prior_rejection_true_for_active_rejection_awaiting_resume(self, tmp_path: Path) -> None:
        """The genuine rejection -> rewind -> resume case: reviewer rejected
        (in_review -> planned with a review_ref), implementer claimed again
        (planned -> in_progress) but has not yet been approved -- feedback is
        still active and must be surfaced on resume."""
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        feature_dir.mkdir(parents=True)
        pointer = _seed_rejected_review_cycle(tmp_path, wp_id="WP01", wp_slug="WP01-title")
        _write_events(
            feature_dir,
            [
                _event(wp_id="WP01", from_lane=Lane.FOR_REVIEW, to_lane=Lane.IN_REVIEW, event_id="01EVTA0000000000000000001"),
                _event(wp_id="WP01", from_lane=Lane.IN_REVIEW, to_lane=Lane.PLANNED, review_ref=pointer, event_id="01EVTB0000000000000000002"),
                _event(wp_id="WP01", from_lane=Lane.PLANNED, to_lane=Lane.IN_PROGRESS, event_id="01EVTC0000000000000000003"),
            ],
        )

        assert _has_prior_rejection(feature_dir, "WP01-title", "WP01") is True

    def test_has_prior_rejection_false_once_approved_after_rejection(self, tmp_path: Path) -> None:
        """Rewind resolved: implementer resumed and the WP was subsequently
        approved -- the rejection is no longer active."""
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        feature_dir.mkdir(parents=True)
        pointer = _seed_rejected_review_cycle(tmp_path, wp_id="WP01", wp_slug="WP01-title")
        _write_events(
            feature_dir,
            [
                _event(wp_id="WP01", from_lane=Lane.IN_REVIEW, to_lane=Lane.PLANNED, review_ref=pointer, event_id="01EVTD0000000000000000004"),
                _event(wp_id="WP01", from_lane=Lane.PLANNED, to_lane=Lane.IN_PROGRESS, event_id="01EVTE0000000000000000005"),
                _event(wp_id="WP01", from_lane=Lane.IN_PROGRESS, to_lane=Lane.FOR_REVIEW, event_id="01EVTF0000000000000000006"),
                _event(wp_id="WP01", from_lane=Lane.FOR_REVIEW, to_lane=Lane.IN_REVIEW, event_id="01EVTG0000000000000000007"),
                _event(wp_id="WP01", from_lane=Lane.IN_REVIEW, to_lane=Lane.APPROVED, event_id="01EVTH0000000000000000008"),
            ],
        )

        assert _has_prior_rejection(feature_dir, "WP01-title", "WP01") is False


# ===========================================================================
# Section E -- ``collect_feature_summary`` (CC25) wiring, collaborators mocked
# ===========================================================================


def _wp(work_package_id: str, *, path: Path, agent: str | None = "claude", assignee: str | None = "claude", shell_pid: str | None = "123") -> WorkPackage:
    lines = [f"work_package_id: {work_package_id}", "title: Demo WP"]
    if agent is not None:
        lines.append(f"agent: {agent}")
    if assignee is not None:
        lines.append(f"assignee: {assignee}")
    if shell_pid is not None:
        lines.append(f"shell_pid: {shell_pid}")
    frontmatter = "\n".join(lines) + "\n"
    return WorkPackage(
        feature="trio-mission",
        path=path,
        current_lane="approved",
        relative_subpath=Path(work_package_id + ".md"),
        frontmatter=frontmatter,
        body="",
        padding="",
    )


def _snapshot_reader(snapshot_wps: dict[str, dict[str, Any]], implementer_of_record: dict[str, str | None] | None = None) -> Any:
    """Stand-in for ``acceptance._collect_snapshot_wps``.

    Like the real reader it fills ``implementers`` (#5781). By default a WP's stand-in
    implementer of record is the ``agent`` its stub snapshot names; *implementer_of_record*
    sets it independently of the slot.
    """

    def _read(*_args: Any, implementers: dict[str, str | None] | None = None, **_kwargs: Any) -> dict[str, dict[str, Any]]:
        if implementers is not None:
            if implementer_of_record is not None:
                implementers.update(implementer_of_record)
            else:
                implementers.update({wp_id: state.get("agent") for wp_id, state in snapshot_wps.items()})
        return snapshot_wps

    return _read


class TestCollectFeatureSummaryWiring:
    """``collect_feature_summary`` orchestrates ~15 collaborators; these tests
    mock every collaborator and pin the WIRING: which computed value flows
    into which downstream call, and which conditional branch inside the
    function body selects which behaviour."""

    def _wire_common(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        *,
        strict_metadata: bool,
        wps: list[WorkPackage],
        snapshot_wps: dict[str, dict[str, Any]] | None = None,
        implementer_of_record: dict[str, str | None] | None = None,
    ) -> tuple[Path, dict[str, list[str]]]:
        feature_dir = tmp_path / "kitty-specs" / "trio-mission"
        feature_dir.mkdir(parents=True)
        (feature_dir / "tasks").mkdir()

        monkeypatch.setattr("mission_runtime.placement_seam", lambda *_a, **_k: SimpleNamespace(read_dir=lambda _kind: feature_dir))
        monkeypatch.setattr(acceptance_module, "_primary_anchor_feature_dir", lambda *_a, **_k: feature_dir)
        monkeypatch.setattr(acceptance_module, "check_pre30_layout", lambda _fd: None)
        monkeypatch.setattr(acceptance_module, "_resolve_git_context", lambda _repo: ("kitty/mission-x", tmp_path, tmp_path, []))
        monkeypatch.setattr(acceptance_module, "_status_read_feature_dir", lambda *_a, **_k: feature_dir)
        monkeypatch.setattr(acceptance_module, "_accept_dirty_gate", lambda *_a, **_k: [])
        monkeypatch.setattr(acceptance_module, "_collect_snapshot_wps", _snapshot_reader(snapshot_wps or {}, implementer_of_record))
        monkeypatch.setattr(acceptance_module, "_iter_work_packages", lambda *_a, **_k: iter(wps))
        monkeypatch.setattr(acceptance_module, "_planning_read_dir", lambda *_a, **_k: feature_dir)
        # #7641: ``collect_feature_summary`` also asks the placement seam which checkout
        # holds the PRIMARY partition (``write_dir(...).surface_root``, #7602); stub that
        # collaborator too, so the ``read_dir``-only seam stub above stays sufficient.
        monkeypatch.setattr(acceptance_module, "_planning_holding_checkout", lambda *_a, **_k: tmp_path)
        monkeypatch.setattr(acceptance_module, "_find_unchecked_tasks", lambda _f: [])
        monkeypatch.setattr(acceptance_module, "_check_needs_clarification", lambda _files: [])
        monkeypatch.setattr(acceptance_module, "_missing_artifacts", lambda *_a: ([], []))
        monkeypatch.setattr(acceptance_module, "get_mission_for_feature", lambda _fd: (_ for _ in ()).throw(acceptance_module.MissionError("no mission.yaml")))
        # WP02 (accept-fails-closed): ``_check_lane_gates`` now returns a
        # ``LaneGateOutcome`` (never a bare ``None``) -- ``collect_feature_summary``
        # unconditionally reads ``.matrix_dir``/``.skip_reason`` off it.
        monkeypatch.setattr(acceptance_module, "_check_lane_gates", lambda *_a, **_k: LaneGateOutcome())
        return feature_dir, {}

    def test_strict_metadata_true_flags_missing_agent_and_assignee(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        feature_dir, _ = self._wire_common(
            monkeypatch,
            tmp_path,
            strict_metadata=True,
            wps=[],
            snapshot_wps={"WP01": {"lane": "in_progress"}},
        )
        wp = _wp("WP01", path=feature_dir / "tasks" / "WP01.md", agent=None, assignee=None, shell_pid=None)
        monkeypatch.setattr(acceptance_module, "_iter_work_packages", lambda *_a, **_k: iter([wp]))

        summary = collect_feature_summary(tmp_path, "trio-mission", strict_metadata=True, mutate_matrix=False)

        assert any(i.startswith("WP01: missing agent in canonical runtime state") for i in summary.metadata_issues)
        assert "WP01: missing assignee in canonical runtime state" in summary.metadata_issues
        assert "WP01: missing shell_pid in canonical runtime state" in summary.metadata_issues

    def test_strict_metadata_false_suppresses_metadata_issues(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        feature_dir, _ = self._wire_common(
            monkeypatch,
            tmp_path,
            strict_metadata=False,
            wps=[],
            snapshot_wps={"WP01": {"lane": "in_progress"}},
        )
        wp = _wp("WP01", path=feature_dir / "tasks" / "WP01.md", agent=None, assignee=None, shell_pid=None)
        monkeypatch.setattr(acceptance_module, "_iter_work_packages", lambda *_a, **_k: iter([wp]))

        summary = collect_feature_summary(tmp_path, "trio-mission", strict_metadata=False, mutate_matrix=False)

        assert summary.metadata_issues == []

    def test_terminal_lane_wp_is_exempt_from_active_metadata_gate(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A done/approved WP has no live shell -- the assignee/shell_pid gate
        must not fire for it even under strict_metadata (issue #2369)."""
        feature_dir, _ = self._wire_common(
            monkeypatch,
            tmp_path,
            strict_metadata=True,
            wps=[],
            snapshot_wps={"WP01": {"lane": "done", "agent": "claude"}},
        )
        wp = _wp("WP01", path=feature_dir / "tasks" / "WP01.md", agent="claude", assignee=None, shell_pid=None)
        monkeypatch.setattr(acceptance_module, "_iter_work_packages", lambda *_a, **_k: iter([wp]))

        summary = collect_feature_summary(tmp_path, "trio-mission", strict_metadata=True, mutate_matrix=False)

        assert summary.metadata_issues == []

    def test_the_gate_reads_the_implementer_of_record_not_the_agent_slot(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """#5781 wiring: the strict gate is fed the implementer the reader projects, never the slot."""
        feature_dir, _ = self._wire_common(
            monkeypatch,
            tmp_path,
            strict_metadata=True,
            wps=[],
            snapshot_wps={"WP01": {"lane": "done", "agent": "slot-only"}},
            implementer_of_record={"WP01": None},
        )
        wp = _wp("WP01", path=feature_dir / "tasks" / "WP01.md", agent="slot-only", assignee=None, shell_pid=None)
        monkeypatch.setattr(acceptance_module, "_iter_work_packages", lambda *_a, **_k: iter([wp]))

        summary = collect_feature_summary(tmp_path, "trio-mission", strict_metadata=True, mutate_matrix=False)

        assert any(issue.startswith("WP01: missing agent") for issue in summary.metadata_issues)

    def test_planning_holding_checkout_flows_into_path_conventions(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """#7641 / #7602: the PRIMARY-partition holder the placement seam reports is the
        ``holding_checkout`` the path-convention check receives."""
        self._wire_common(monkeypatch, tmp_path, strict_metadata=False, wps=[])
        holder = tmp_path / "primary-holder"
        holder_calls: list[str] = []

        def _holder(_repo: Path, feature: str, **_k: Any) -> Path:
            holder_calls.append(feature)
            return holder

        monkeypatch.setattr(acceptance_module, "_planning_holding_checkout", _holder)
        received: list[Path] = []

        def _spy_path_conventions(*_a: Any, holding_checkout: Path, **_k: Any) -> tuple[list[str], str | None, set[str]]:
            received.append(holding_checkout)
            return [], None, set()

        monkeypatch.setattr(acceptance_module, "evaluate_path_conventions", _spy_path_conventions)

        collect_feature_summary(tmp_path, "trio-mission", strict_metadata=False, mutate_matrix=False)

        assert holder_calls == ["trio-mission"]
        assert received == [holder]

    def test_missing_feature_dir_raises_acceptance_error(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        absent = tmp_path / "kitty-specs" / "ghost-mission"
        monkeypatch.setattr("mission_runtime.placement_seam", lambda *_a, **_k: SimpleNamespace(read_dir=lambda _kind: absent))
        monkeypatch.setattr(acceptance_module, "_primary_anchor_feature_dir", lambda *_a, **_k: absent)

        with pytest.raises(acceptance_module.AcceptanceError, match="Mission directory not found"):
            collect_feature_summary(tmp_path, "ghost-mission")

    def test_recommended_fix_order_receives_the_assembled_issue_lists(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Pin the wiring: every accumulated issue bucket flows into
        ``_build_recommended_fix_order`` by name, and the summary's
        ``recommended_fix_order`` is exactly what that call returned."""
        feature_dir, _ = self._wire_common(
            monkeypatch,
            tmp_path,
            strict_metadata=False,
            wps=[],
            snapshot_wps={},
        )
        captured: dict[str, Any] = {}
        sentinel = ["do the specific thing"]

        def _spy(**kwargs: Any) -> list[str]:
            captured.update(kwargs)
            return sentinel

        monkeypatch.setattr(acceptance_module, "_build_recommended_fix_order", _spy)

        summary = collect_feature_summary(tmp_path, "trio-mission", strict_metadata=False, mutate_matrix=False)

        assert summary.recommended_fix_order == sentinel
        assert set(captured.keys()) == {
            "lanes",
            "metadata_issues",
            "activity_issues",
            "unchecked_tasks",
            "needs_clarification",
            "missing_artifacts",
            "git_dirty",
            "path_violations",
            "blocked_checks",
            "all_packages_acceptable",
        }
        # #7881: the provenance-aware lane decision rides along; with no tracked WP it is False.
        assert captured["all_packages_acceptable"] is False

    def test_lane_gates_read_from_coord_dir_not_primary(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """T028 / WP04-#2107: the lane-gate check must read from the
        coord-resolved ``read_feature_dir``, NOT the primary ``feature_dir`` --
        these differ under coord topology."""
        coord_dir = tmp_path / "coord-worktree" / "kitty-specs" / "trio-mission"
        coord_dir.mkdir(parents=True)
        primary_dir = tmp_path / "kitty-specs" / "trio-mission"
        primary_dir.mkdir(parents=True)
        (primary_dir / "tasks").mkdir()

        monkeypatch.setattr("mission_runtime.placement_seam", lambda *_a, **_k: SimpleNamespace(read_dir=lambda _kind: coord_dir))
        monkeypatch.setattr(acceptance_module, "_primary_anchor_feature_dir", lambda *_a, **_k: primary_dir)
        monkeypatch.setattr(acceptance_module, "check_pre30_layout", lambda _fd: None)
        monkeypatch.setattr(acceptance_module, "_resolve_git_context", lambda _repo: ("kitty/mission-x", tmp_path, tmp_path, []))
        monkeypatch.setattr(acceptance_module, "_status_read_feature_dir", lambda *_a, **_k: coord_dir)
        monkeypatch.setattr(acceptance_module, "_accept_dirty_gate", lambda *_a, **_k: [])
        monkeypatch.setattr(acceptance_module, "_collect_snapshot_wps", lambda *_a, **_k: {})
        monkeypatch.setattr(acceptance_module, "_iter_work_packages", lambda *_a, **_k: iter([]))
        monkeypatch.setattr(acceptance_module, "_planning_read_dir", lambda *_a, **_k: primary_dir)
        monkeypatch.setattr(acceptance_module, "_planning_holding_checkout", lambda *_a, **_k: tmp_path)  # #7641
        monkeypatch.setattr(acceptance_module, "_find_unchecked_tasks", lambda _f: [])
        monkeypatch.setattr(acceptance_module, "_check_needs_clarification", lambda _files: [])
        monkeypatch.setattr(acceptance_module, "_missing_artifacts", lambda *_a: ([], []))
        monkeypatch.setattr(acceptance_module, "get_mission_for_feature", lambda _fd: (_ for _ in ()).throw(acceptance_module.MissionError("no mission.yaml")))

        lane_gate_calls: list[Path] = []

        def _spy_check_lane_gates(_repo: Path, fd: Path, *_a: Any, **_k: Any) -> LaneGateOutcome:
            lane_gate_calls.append(fd)
            return LaneGateOutcome()

        monkeypatch.setattr(acceptance_module, "_check_lane_gates", _spy_check_lane_gates)

        collect_feature_summary(tmp_path, "trio-mission", strict_metadata=False, mutate_matrix=False)

        assert lane_gate_calls == [coord_dir]


# ===========================================================================
# Section F -- bonus: already-clean pure helpers touched by the same wiring
# ===========================================================================


class TestNormalizedUncheckedTasksHelper:
    def test_missing_tasks_file_sentinel_is_dropped(self) -> None:
        result = acceptance_module._normalized_unchecked_tasks(["tasks.md missing"], {"planned": ["WP01"]})

        assert result == []

    def test_all_terminal_work_packages_drops_unchecked_items(self) -> None:
        result = acceptance_module._normalized_unchecked_tasks(["- [ ] leftover"], {"approved": ["WP01"], "done": ["WP02"]})

        assert result == []

    def test_non_terminal_work_package_keeps_unchecked_items(self) -> None:
        result = acceptance_module._normalized_unchecked_tasks(["- [ ] leftover"], {"approved": [], "in_review": ["WP01"]})

        assert result == ["- [ ] leftover"]

    def test_no_tracked_work_packages_keeps_unchecked_items(self) -> None:
        result = acceptance_module._normalized_unchecked_tasks(["- [ ] leftover"], {"planned": []})

        assert result == ["- [ ] leftover"]


# ===========================================================================
# Section G -- ``is_review_rejection_edge`` truth table (#4899, WP01 T001)
#
# ``contracts/is-review-rejection-edge.md`` (FROZEN):
#     resolve_lane_alias(old) == IN_REVIEW and resolve_lane_alias(target) == IN_PROGRESS
#         OR
#     resolve_lane_alias(target) == PLANNED
#
# The union is load-bearing: the re-implement edge (``in_review -> in_progress``)
# is a NEW True case this WP introduces; every ``* -> planned`` edge that
# returns True today must keep returning True (non-regression of
# ``_planned_rollback_message``'s Arm A/Arm B guard); the arbiter-forward
# edges (``in_review -> {approved, done}``) must stay False (NFR-003).
# ===========================================================================


class TestIsReviewRejectionEdge:
    """Direct truth-table pin for the pure predicate (issue #4899)."""

    @pytest.mark.parametrize(
        ("old_lane", "target_lane", "expected"),
        [
            # The re-implement edge this WP introduces (True) -- canonical
            # spelling and the "doing" alias on both sides.
            ("in_review", "in_progress", True),
            ("in_review", "doing", True),
            ("doing", "doing", False),  # old resolves in_progress, not in_review
            # Any-source -> planned (True), preserved from today's behaviour.
            ("in_review", "planned", True),
            ("in_progress", "planned", True),
            ("for_review", "planned", True),
            ("approved", "planned", True),
            ("genesis", "planned", True),
            ("blocked", "planned", True),
            # Arbiter-forward edges (NFR-003) -- untouched, must stay False.
            ("in_review", "approved", False),
            ("in_review", "done", False),
            # Other non-rejection edges -- False.
            ("planned", "claimed", False),
            ("claimed", "in_progress", False),
            ("in_progress", "for_review", False),
            ("for_review", "in_review", False),
        ],
    )
    def test_truth_table(self, old_lane: str, target_lane: str, expected: bool) -> None:
        assert is_review_rejection_edge(old_lane, target_lane) is expected

    def test_pure_and_deterministic(self) -> None:
        """Same inputs -> same output, called repeatedly (no hidden state/I/O)."""
        first = is_review_rejection_edge("in_review", "in_progress")
        second = is_review_rejection_edge("in_review", "in_progress")

        assert first is second is True


@pytest.mark.parametrize(
    ("force", "note", "expected"),
    [
        pytest.param(True, "  reviewer away  ", "reviewer away", id="force-with-note-is-trimmed"),
        pytest.param(False, None, None, id="neither"),
        pytest.param(True, None, ValueError, id="force-without-note"),
        pytest.param(True, "  ", ValueError, id="force-with-blank-note"),
        pytest.param(False, "why", ValueError, id="note-without-force"),
    ],
)
def test_validate_force_note_pairing(force: bool, note: str | None, expected: object) -> None:
    """#5446: ``--force`` and ``--note`` come together; a bad pairing is refused before any status read or write."""
    if expected is ValueError:
        with pytest.raises(ValueError, match="--note"):
            validate_force_note(force, note)
    else:
        assert validate_force_note(force, note) == expected
