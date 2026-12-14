"""Unit tests for the WP04 (coord-authority-trio-degod-01KX7094) extraction seams.

Direct in->out characterization of the NEW pure helpers extracted from
``acceptance/__init__.py`` in T021 (``summary_core``) and T022 (``gates_core``):

* ``summary_core.build_work_package_state`` -- the per-WP bucketing/metadata-issue
  computation ``collect_feature_summary``'s loop body used to run inline.
* ``summary_core.evaluate_path_conventions`` / ``build_warnings`` -- the mission
  path-convention block and the final warnings assembly.
* ``summary_core._has_blocked_check`` / ``_has_non_terminal_lane`` /
  ``_has_issue_containing`` -- the predicates ``_build_recommended_fix_order``'s
  data table now delegates to (replacing the CC22 if-chain).
* ``gates_core._resolve_lanes_manifest_or_stop`` / ``_evaluate_branch_gate`` /
  ``_evaluate_acceptance_matrix`` -- the three guard-clause stages
  ``_check_lane_gates`` (CC19) now delegates to.

These are additive coverage for the NEW branches introduced by the extraction;
the pre-existing end-to-end behaviour of ``collect_feature_summary`` /
``_check_lane_gates`` / ``_build_recommended_fix_order`` stays pinned by the
WP01 characterization suite (``tests/characterization/test_trio_pure_cores.py``),
which this PR keeps green unmodified.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from specify_cli.acceptance.gates_core import (
    PLANNING_ARTIFACT_ONLY_SKIP_REASON,
    AcceptanceCheckDiagnostic,
    _check_lane_gates,
    _evaluate_acceptance_matrix,
    _evaluate_branch_gate,
    _resolve_lanes_manifest_or_stop,
)
from specify_cli.acceptance.matrix import (
    AcceptanceMatrix,
    NegativeInvariant,
    read_acceptance_matrix,
    write_acceptance_matrix,
)
from specify_cli.acceptance.summary_core import (
    _build_recommended_fix_order,
    _has_blocked_check,
    _has_issue_containing,
    _has_non_terminal_lane,
    build_warnings,
    build_work_package_state,
    evaluate_path_conventions,
)
from specify_cli.acceptance import (
    _gather_primary_encoding_candidates,
    _recover_normalized_text,
)
from specify_cli.task_utils import WorkPackage

pytestmark = [pytest.mark.unit]


def _wp(
    *,
    path: Path,
    agent: str | None = "claude",
    assignee: str | None = "claude",
    shell_pid: str | None = "123",
    title: str = "Demo WP",
) -> WorkPackage:
    lines = [f"title: {title}"]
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
        relative_subpath=Path("WP01.md"),
        frontmatter=frontmatter,
        body="",
        padding="",
    )


# ===========================================================================
# summary_core.build_work_package_state
# ===========================================================================


class TestBuildWorkPackageState:
    def test_active_lane_missing_all_three_flags_all_issues(self, tmp_path: Path) -> None:
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent=None, assignee=None, shell_pid=None)

        state, issues = build_work_package_state(
            wp,
            "WP01",
            {"lane": "in_progress"},
            wp_path_root=tmp_path,
            strict_metadata=True,
            implementer=None,
        )

        assert issues == [
            # #5781: in_progress hands back to planned with only a reason, then a named agent claims it.
            (
                "WP01: missing agent in canonical runtime state (no implementing claim recorded; run "
                "`spec-kitty agent tasks move-task WP01 --to planned --review-feedback-file <file> --mission trio-mission`, then "
                "`spec-kitty agent tasks move-task WP01 --to claimed --agent <name> --mission trio-mission` to claim it)"
            ),
            "WP01: missing assignee in canonical runtime state",
            "WP01: missing shell_pid in canonical runtime state",
        ]
        assert state.lane == "in_progress"
        assert state.has_lane_entry is True
        assert state.latest_lane == "in_progress"
        assert state.metadata == {"lane": "in_progress", "agent": None, "assignee": None, "shell_pid": None}

    def test_terminal_lane_missing_assignee_and_shell_pid_is_exempt(self, tmp_path: Path) -> None:
        """#2369: a done/approved WP has no live shell -- only ``agent`` is
        still required; assignee/shell_pid are exempt outside active lanes."""
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent="claude", assignee=None, shell_pid=None)

        _state, issues = build_work_package_state(
            wp,
            "WP01",
            {"lane": "done", "agent": "claude"},
            wp_path_root=tmp_path,
            strict_metadata=True,
            implementer="claude",
        )

        assert issues == []

    def test_terminal_lane_still_requires_an_implementer_of_record(self, tmp_path: Path) -> None:
        """#5781: the gate reads the implementer of record, never the ``agent`` slot or the WP file."""
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent="authored-only")

        _state, issues = build_work_package_state(
            wp, "WP01", {"lane": "approved", "agent": "slot-only"}, wp_path_root=tmp_path, strict_metadata=True, implementer=None
        )

        assert issues == [
            (
                "WP01: missing agent in canonical runtime state (no implementing claim recorded; "
                "no command applies from lane 'approved': it is left only by a review rejection back to "
                "planned or a forced operator rewind, after which a named --agent claims it)"
            )
        ]

    def test_operator_canceled_wp_without_implementer_needs_no_agent(self, tmp_path: Path) -> None:
        """#7936: a WP the operator canceled before any claim has no implementer to record."""
        wp = _wp(path=tmp_path / "tasks" / "WP02.md", agent=None, assignee=None, shell_pid=None)

        state, issues = build_work_package_state(
            wp,
            "WP02",
            {"lane": "canceled", "reason_source": "operator"},
            wp_path_root=tmp_path,
            strict_metadata=True,
            implementer=None,
        )

        assert issues == []
        assert state.metadata["agent"] is None
        assert state.has_operator_provenance is True

    def test_synthetic_canceled_wp_without_implementer_still_requires_agent(self, tmp_path: Path) -> None:
        """#7936: the exemption is the acceptable ending only; a synthetic cancellation is unchanged."""
        wp = _wp(path=tmp_path / "tasks" / "WP02.md", agent=None)

        _state, issues = build_work_package_state(
            wp,
            "WP02",
            {"lane": "canceled", "reason_source": "synthetic"},
            wp_path_root=tmp_path,
            strict_metadata=True,
            implementer=None,
        )

        assert (
            "WP02: missing agent in canonical runtime state (no implementing claim recorded; "
            "no command applies from lane 'canceled': it is left only by a review rejection back to "
            "planned or a forced operator rewind, after which a named --agent claims it)"
        ) in issues

    def test_inferred_synthetic_canceled_wp_without_implementer_still_requires_agent(self, tmp_path: Path) -> None:
        """#7936: a cancellation with no ``reason_source`` and an empty reason is synthetic; the check stays."""
        wp = _wp(path=tmp_path / "tasks" / "WP02.md", agent=None)

        state, issues = build_work_package_state(
            wp,
            "WP02",
            {"lane": "canceled", "cancellation_reason": ""},
            wp_path_root=tmp_path,
            strict_metadata=True,
            implementer=None,
        )

        assert state.has_operator_provenance is False
        assert (
            "WP02: missing agent in canonical runtime state (no implementing claim recorded; "
            "no command applies from lane 'canceled': it is left only by a review rejection back to "
            "planned or a forced operator rewind, after which a named --agent claims it)"
        ) in issues

    def test_implementer_of_record_satisfies_the_gate_without_an_agent_slot(self, tmp_path: Path) -> None:
        """#5781: an API claim recorded no ``agent`` sidecar; its implementer of record still counts."""
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent=None)

        state, issues = build_work_package_state(wp, "WP01", {"lane": "approved"}, wp_path_root=tmp_path, strict_metadata=True, implementer="claude::")

        assert issues == []
        assert state.metadata["agent"] == "claude::"

    def test_a_canceled_wp_with_no_claim_history_needs_no_implementer(self, tmp_path: Path) -> None:
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent=None)

        _state, issues = build_work_package_state(
            wp, "WP01", {"lane": "canceled", "reason_source": "operator"}, wp_path_root=tmp_path, strict_metadata=True, implementer=None
        )

        assert issues == []

    @pytest.mark.parametrize("reason_source", ["operator", "synthetic"])
    def test_a_wp_canceled_after_a_claim_keeps_its_implementer(self, tmp_path: Path, reason_source: str) -> None:
        """Canceled after a claim: the implementer of record stands and no metadata issue is raised.

        Whether the cancellation is an acceptable ending (operator provenance) is decided elsewhere.
        """
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent=None)

        state, issues = build_work_package_state(
            wp, "WP01", {"lane": "canceled", "reason_source": reason_source}, wp_path_root=tmp_path, strict_metadata=True, implementer="claude::"
        )

        assert issues == []
        assert state.metadata["agent"] == "claude::"
        assert state.has_operator_provenance is (reason_source == "operator")

    @pytest.mark.parametrize(("lane", "target"), [("planned", "claimed"), ("claimed", "in_progress"), ("blocked", "in_progress")])
    def test_the_repair_names_the_implementing_claim_the_state_machine_allows(self, tmp_path: Path, lane: str, target: str) -> None:
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent=None, assignee="a", shell_pid="1")

        _state, issues = build_work_package_state(wp, "WP01", {"lane": lane}, wp_path_root=tmp_path, strict_metadata=True, implementer=None)

        assert issues[0] == (
            "WP01: missing agent in canonical runtime state (no implementing claim recorded; run "
            f"`spec-kitty agent tasks move-task WP01 --to {target} --agent <name> --mission trio-mission` to claim it)"
        )

    def test_non_strict_metadata_suppresses_all_issues(self, tmp_path: Path) -> None:
        wp = _wp(path=tmp_path / "tasks" / "WP01.md", agent=None, assignee=None, shell_pid=None)

        _state, issues = build_work_package_state(
            wp,
            "WP01",
            {"lane": "in_progress"},
            wp_path_root=tmp_path,
            strict_metadata=False,
            implementer=None,
        )

        assert issues == []

    def test_runtime_metadata_comes_only_from_snapshot(self, tmp_path: Path) -> None:
        wp = _wp(
            path=tmp_path / "tasks" / "WP01.md",
            agent="legacy-agent",
            assignee="legacy-assignee",
            shell_pid="111",
        )

        state, issues = build_work_package_state(
            wp,
            "WP01",
            {
                "lane": "in_progress",
                "agent": "resolved-agent",
                "assignee": "resolved-assignee",
                "shell_pid": "222",
            },
            wp_path_root=tmp_path,
            strict_metadata=True,
            implementer="resolved-agent",
        )

        assert issues == []
        assert state.metadata == {
            "lane": "in_progress",
            "agent": "resolved-agent",
            "assignee": "resolved-assignee",
            "shell_pid": "222",
        }

    def test_canonical_lane_none_buckets_to_planned(self, tmp_path: Path) -> None:
        wp = _wp(path=tmp_path / "tasks" / "WP01.md")

        state, _issues = build_work_package_state(wp, "WP01", None, wp_path_root=tmp_path, strict_metadata=True, implementer="claude")

        assert state.lane == "planned"
        assert state.has_lane_entry is False
        assert state.latest_lane is None

    def test_path_is_relative_to_repo_root(self, tmp_path: Path) -> None:
        wp_path = tmp_path / "kitty-specs" / "trio-mission" / "tasks" / "WP01.md"
        wp = _wp(path=wp_path)

        state, _issues = build_work_package_state(wp, "WP01", {"lane": "approved"}, wp_path_root=tmp_path, strict_metadata=True, implementer="claude")

        assert state.path == str(Path("kitty-specs") / "trio-mission" / "tasks" / "WP01.md")

    def test_title_strips_surrounding_quotes(self, tmp_path: Path) -> None:
        wp = _wp(path=tmp_path / "WP01.md", title='"Quoted Title"')

        state, _issues = build_work_package_state(wp, "WP01", {"lane": "approved"}, wp_path_root=tmp_path, strict_metadata=True, implementer="claude")

        assert state.title == "Quoted Title"


# ===========================================================================
# summary_core.evaluate_path_conventions / build_warnings
# ===========================================================================


class TestEvaluatePathConventions:
    def test_mission_none_is_a_noop(self, tmp_path: Path) -> None:
        result = evaluate_path_conventions(None, tmp_path, tmp_path, tmp_path, strict_metadata=True)

        assert result == ([], None, frozenset())

    def test_mission_without_path_conventions_is_a_noop(self, tmp_path: Path) -> None:
        mission = SimpleNamespace(config=SimpleNamespace(paths=None), domain="software-dev")

        result = evaluate_path_conventions(mission, tmp_path, tmp_path, tmp_path, strict_metadata=True)

        assert result == ([], None, frozenset())

    def test_no_missing_paths_is_a_noop(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        mission = SimpleNamespace(config=SimpleNamespace(paths=["src/"]), domain="software-dev")
        monkeypatch.setattr(
            "specify_cli.acceptance.summary_core.validate_mission_paths",
            lambda *_a, **_k: SimpleNamespace(missing_paths=[], missing_artifact_tokens=[]),
        )

        result = evaluate_path_conventions(mission, tmp_path, tmp_path, tmp_path, strict_metadata=True)

        assert result == ([], None, frozenset())

    def test_strict_metadata_true_blocks_with_violation(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        mission = SimpleNamespace(
            config=SimpleNamespace(
                paths=["src/"],
                artifacts=SimpleNamespace(optional=("contracts/",), required=()),
            ),
            domain="software-dev",
        )
        monkeypatch.setattr(
            "specify_cli.acceptance.summary_core.validate_mission_paths",
            lambda *_a, **_k: SimpleNamespace(
                missing_paths=["src/"],
                missing_artifact_tokens=["contracts", "src"],
                format_errors=lambda: "missing src/",
            ),
        )

        violations, warning, dedup_tokens = evaluate_path_conventions(mission, tmp_path, tmp_path, tmp_path, strict_metadata=True)

        assert violations == ["missing src/"]
        assert warning is None
        assert dedup_tokens == frozenset({"contracts"})

    def test_strict_metadata_false_downgrades_to_warning(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        mission = SimpleNamespace(config=SimpleNamespace(paths=["src/"]), domain="software-dev")
        monkeypatch.setattr(
            "specify_cli.acceptance.summary_core.validate_mission_paths",
            lambda *_a, **_k: SimpleNamespace(
                missing_paths=["src/"],
                missing_artifact_tokens=[],
                format_warnings=lambda: "missing src/ (advisory)",
            ),
        )

        violations, warning, dedup_tokens = evaluate_path_conventions(mission, tmp_path, tmp_path, tmp_path, strict_metadata=False)

        assert violations == []
        assert warning == "missing src/ (advisory)"
        assert dedup_tokens == frozenset()

    @staticmethod
    def _software_dev_mission() -> SimpleNamespace:
        return SimpleNamespace(
            name="Software Dev Kitty",
            domain="software-dev",
            path=Path("missions") / "software-dev",
            config=SimpleNamespace(
                paths={"workspace": "src/", "tests": "tests/", "deliverables": "contracts/", "documentation": "docs/"},
                artifacts=SimpleNamespace(optional=("contracts/",), required=()),
            ),
        )

    def test_strict_blocks_without_mkdir_for_build_layout_paths(self, tmp_path: Path) -> None:
        """#7512: a repo with no ``src/``/``tests/``/``docs/`` still blocks strict
        accept, but the violation text no longer tells the operator to create
        empty build directories -- only the mission-artifact path keeps a
        ``mkdir -p`` remedy."""
        feature_dir = tmp_path / "kitty-specs" / "demo-mission"
        feature_dir.mkdir(parents=True)

        violations, warning, dedup_tokens = evaluate_path_conventions(self._software_dev_mission(), tmp_path, feature_dir, feature_dir, strict_metadata=True)

        assert warning is None
        assert dedup_tokens == frozenset({"contracts"})
        assert len(violations) == 1  # blocking is unchanged
        text = violations[0]
        for missing in ("src/", "tests/", "docs/", "kitty-specs/demo-mission/contracts/"):
            assert f"{missing} (not found)" in text
        assert "project.path_conventions" in text
        assert "Required Actions:\n  - mkdir -p kitty-specs/demo-mission/contracts/" in text
        assert text.count("mkdir -p") == 1

    def test_lenient_warning_names_remap_without_mkdir_for_build_layout_paths(self, tmp_path: Path) -> None:
        """#7512: the ``--lenient`` warning carries the same remap guidance and
        the same no-``mkdir`` rule for build-layout paths."""
        feature_dir = tmp_path / "kitty-specs" / "demo-mission"
        feature_dir.mkdir(parents=True)

        violations, warning, _dedup_tokens = evaluate_path_conventions(self._software_dev_mission(), tmp_path, feature_dir, feature_dir, strict_metadata=False)

        assert violations == []
        assert warning is not None
        assert "project.path_conventions" in warning
        assert "Suggestions:\n  - mkdir -p kitty-specs/demo-mission/contracts/" in warning
        assert warning.count("mkdir -p") == 1
        assert warning.index("project.path_conventions") < warning.index("Suggestions:")

    def test_empty_format_errors_falls_back_to_default_message(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        mission = SimpleNamespace(config=SimpleNamespace(paths=["src/"]), domain="software-dev")
        monkeypatch.setattr(
            "specify_cli.acceptance.summary_core.validate_mission_paths",
            lambda *_a, **_k: SimpleNamespace(
                missing_paths=["src/"],
                missing_artifact_tokens=[],
                format_errors=lambda: "",
            ),
        )

        violations, _warning, dedup_tokens = evaluate_path_conventions(mission, tmp_path, tmp_path, tmp_path, strict_metadata=True)

        assert violations == ["Path conventions not satisfied."]
        assert dedup_tokens == frozenset()


class TestBuildWarnings:
    def test_no_inputs_yields_no_warnings(self) -> None:
        result = build_warnings(missing_optional=[], path_violations=[], path_convention_warning=None)

        assert result == []

    def test_missing_optional_only(self) -> None:
        result = build_warnings(missing_optional=["quickstart.md"], path_violations=[], path_convention_warning=None)

        assert result == ["Optional artifacts missing: quickstart.md"]

    def test_path_violations_wins_over_convention_warning(self) -> None:
        result = build_warnings(missing_optional=[], path_violations=["bad"], path_convention_warning="advisory")

        assert result == ["Path conventions not satisfied."]

    def test_convention_warning_alone_is_surfaced(self) -> None:
        result = build_warnings(missing_optional=[], path_violations=[], path_convention_warning="advisory")

        assert result == ["advisory"]


# ===========================================================================
# summary_core predicates powering _build_recommended_fix_order's data table
# ===========================================================================


class TestFixOrderPredicates:
    def test_has_blocked_check_true(self) -> None:
        checks = [AcceptanceCheckDiagnostic(check="mission_branch", detail="x")]

        assert _has_blocked_check(checks, "mission_branch") is True
        assert _has_blocked_check(checks, "acceptance_matrix") is False

    def test_has_non_terminal_lane(self) -> None:
        assert _has_non_terminal_lane({"approved": ["WP01"], "in_review": []}) is False
        assert _has_non_terminal_lane({"approved": [], "in_review": ["WP01"]}) is True

    def test_has_issue_containing(self) -> None:
        assert _has_issue_containing(["Evidence: WP01 missing"], "Evidence:") is True
        assert _has_issue_containing(["unrelated"], "Evidence:") is False


_MOVE_ALL = "Move all work packages to approved or done."


def _fix_order(lanes: dict[str, list[str]], *, all_packages_acceptable: bool | None) -> list[str]:
    return _build_recommended_fix_order(
        lanes=lanes,
        metadata_issues=[],
        activity_issues=[],
        unchecked_tasks=[],
        needs_clarification=[],
        missing_artifacts=[],
        git_dirty=[],
        path_violations=[],
        blocked_checks=[],
        all_packages_acceptable=all_packages_acceptable,
    )


class TestFixOrderMoveAllStep:
    """#7881: the "move all work packages" step never asks to undo an acceptable operator cancellation."""

    def test_operator_canceled_wp_beside_an_approved_one_needs_no_move(self) -> None:
        assert _MOVE_ALL not in _fix_order({"approved": ["WP01"], "canceled": ["WP02"]}, all_packages_acceptable=True)

    def test_a_wp_still_in_flight_needs_the_move(self) -> None:
        assert _MOVE_ALL in _fix_order({"approved": ["WP01"], "in_review": ["WP02"]}, all_packages_acceptable=False)

    def test_a_canceled_wp_without_operator_provenance_needs_the_move(self) -> None:
        assert _MOVE_ALL in _fix_order({"approved": ["WP01"], "canceled": ["WP02"]}, all_packages_acceptable=False)

    def test_a_mission_that_delivered_nothing_still_gets_the_step(self) -> None:
        assert _MOVE_ALL in _fix_order({"approved": [], "canceled": ["WP01"]}, all_packages_acceptable=True)

    def test_without_provenance_the_lane_view_is_unchanged(self) -> None:
        assert _MOVE_ALL in _fix_order({"approved": ["WP01"], "canceled": ["WP02"]}, all_packages_acceptable=None)

    def test_a_mission_with_no_work_packages_has_nothing_to_move(self) -> None:
        assert _MOVE_ALL not in _fix_order({}, all_packages_acceptable=False)
        assert _MOVE_ALL not in _fix_order({"approved": [], "planned": []}, all_packages_acceptable=False)


# ===========================================================================
# gates_core guard-clause stages
# ===========================================================================


class TestResolveLanesManifestOrStop:
    def test_missing_manifest_returns_none_and_blocks_and_skips(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        # #4891: a genuinely absent lanes.json is fail-closed, not a silent no-op.
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: None)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        result = _resolve_lanes_manifest_or_stop(tmp_path, activity_issues, skipped, blocked)

        assert result is None
        assert len(blocked) == 1 and blocked[0].check == "lanes_manifest"
        assert activity_issues != []
        assert {item.check for item in skipped} == {
            "acceptance_matrix_presence",
            "acceptance_matrix_evidence",
            "negative_invariants",
            "acceptance_matrix_verdict",
        }

    def test_corrupt_manifest_returns_none_with_blocked_and_skipped(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from specify_cli.lanes.persistence import CorruptLanesError

        def _raise(_fd: Path) -> Any:
            raise CorruptLanesError("lanes.json: invalid JSON")

        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", _raise)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        result = _resolve_lanes_manifest_or_stop(tmp_path, activity_issues, skipped, blocked)

        assert result is None
        assert len(blocked) == 1 and blocked[0].check == "lanes_manifest"
        assert len(skipped) == 4

    def test_valid_manifest_is_returned(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        manifest = SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x")
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: manifest)

        result = _resolve_lanes_manifest_or_stop(tmp_path, [], [], [])

        assert result is manifest


class TestEvaluateBranchGate:
    def _manifest(self) -> SimpleNamespace:
        return SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x")

    def test_target_branch_mismatch_stops(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("specify_cli.acceptance._target_branch_for_feature", lambda _fd: "main")
        activity_issues: list[str] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        should_continue = _evaluate_branch_gate(tmp_path, self._manifest(), tmp_path, "feat/target", activity_issues, [], blocked)

        assert should_continue is False
        assert len(blocked) == 1 and blocked[0].check == "mission_branch"
        assert "target branch mismatch" in activity_issues[0]

    def test_branch_outside_allowed_set_stops(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("specify_cli.acceptance._target_branch_for_feature", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: True)
        activity_issues: list[str] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        should_continue = _evaluate_branch_gate(tmp_path, self._manifest(), tmp_path, "some-other-branch", activity_issues, [], blocked)

        assert should_continue is False
        assert "must run on mission or target branch" in activity_issues[0]

    def test_planning_artifact_only_stops_with_skip_only(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("specify_cli.acceptance._target_branch_for_feature", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: False)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        should_continue = _evaluate_branch_gate(tmp_path, self._manifest(), tmp_path, "feat/target", activity_issues, skipped, blocked)

        assert should_continue is False
        assert activity_issues == [] and blocked == []
        assert len(skipped) == 4

    def test_all_gates_pass_continues(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("specify_cli.acceptance._target_branch_for_feature", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: True)

        should_continue = _evaluate_branch_gate(tmp_path, self._manifest(), tmp_path, "kitty/mission-x", [], [], [])

        assert should_continue is True


class TestPlanningOnlyMissionBranch:
    """#8260: a planning-only Mission is accepted on its Mission branch only when its planning lane writes there."""

    def _manifest(self) -> SimpleNamespace:
        return SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x", mission_slug="x")

    def _gate(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, write_ref: Any
    ) -> tuple[bool, list[str], list[AcceptanceCheckDiagnostic], list[AcceptanceCheckDiagnostic]]:
        import mission_runtime

        monkeypatch.setattr("specify_cli.acceptance._target_branch_for_feature", lambda _fd: None)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: False)
        monkeypatch.setattr(mission_runtime, "planning_write_ref", write_ref)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []
        should_continue = _evaluate_branch_gate(tmp_path, self._manifest(), tmp_path, "kitty/mission-x", activity_issues, skipped, blocked)
        return should_continue, activity_issues, skipped, blocked

    def test_accepted_on_the_mission_branch_its_planning_lane_writes_to(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from mission_runtime import PlanningWriteRef

        should_continue, activity_issues, skipped, blocked = self._gate(
            tmp_path, monkeypatch, lambda *_a, **_k: PlanningWriteRef(branch="kitty/mission-x", on_mission_branch=True, landed=False)
        )

        assert should_continue is False  # planning-only: no matrix to evaluate
        assert activity_issues == [] and blocked == []
        assert len(skipped) == 4

    def test_refused_when_the_planning_lane_writes_to_the_target(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A legacy or explicit-topology Mission: the Mission branch is not where its planning lane writes."""
        from mission_runtime import PlanningWriteRef

        _, activity_issues, _, blocked = self._gate(
            tmp_path, monkeypatch, lambda *_a, **_k: PlanningWriteRef(branch="feat/target", on_mission_branch=False, landed=False)
        )

        assert blocked and blocked[0].check == "mission_branch"
        assert "must run on mission or target branch (feat/target)" in activity_issues[0]

    def test_refused_when_the_write_branch_cannot_be_decided(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        from mission_runtime import PlanningWriteRefUnavailable

        def _unavailable(*_a: object, **_k: object) -> Any:
            raise PlanningWriteRefUnavailable("x", "meta.json is unreadable")

        _, _, _, blocked = self._gate(tmp_path, monkeypatch, _unavailable)

        assert blocked and blocked[0].check == "mission_branch"


class TestCheckLaneGatesPlanningOnlyBypass:
    """The pre-stamp guard bypass is granted only to a planning-only mission
    the branch gate did NOT block."""

    def _manifest(self) -> SimpleNamespace:
        return SimpleNamespace(target_branch="feat/target", mission_branch="kitty/mission-x")

    def _run(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, meta_target: str | None, branch: str) -> tuple[Any, list[AcceptanceCheckDiagnostic]]:
        monkeypatch.setattr("specify_cli.lanes.persistence.read_lanes_json", lambda _fd: self._manifest())
        monkeypatch.setattr("specify_cli.acceptance._target_branch_for_feature", lambda _fd: meta_target)
        monkeypatch.setattr("specify_cli.lanes.compute.mission_has_code", lambda _m, _k: False)
        blocked: list[AcceptanceCheckDiagnostic] = []
        outcome = _check_lane_gates(tmp_path, tmp_path, branch, [], [], blocked)
        return outcome, blocked

    def test_unblocked_planning_only_mission_gets_skip_reason(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        outcome, blocked = self._run(tmp_path, monkeypatch, meta_target=None, branch="feat/target")

        assert blocked == []
        assert outcome.skip_reason == PLANNING_ARTIFACT_ONLY_SKIP_REASON

    def test_target_mismatch_planning_only_mission_gets_no_skip_reason(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        outcome, blocked = self._run(tmp_path, monkeypatch, meta_target="main", branch="feat/target")

        assert blocked and blocked[0].check == "mission_branch"
        assert outcome.skip_reason is None

    def test_wrong_branch_planning_only_mission_gets_no_skip_reason(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        outcome, blocked = self._run(tmp_path, monkeypatch, meta_target=None, branch="some-other-branch")

        assert blocked and blocked[0].check == "mission_branch"
        assert outcome.skip_reason is None


class TestEvaluateAcceptanceMatrix:
    def test_missing_matrix_blocks(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: None)
        activity_issues: list[str] = []
        skipped: list[AcceptanceCheckDiagnostic] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        _evaluate_acceptance_matrix(tmp_path, tmp_path, activity_issues, skipped, blocked, mutate_matrix=True)

        assert len(blocked) == 1 and blocked[0].check == "acceptance_matrix"
        assert len(skipped) == 3

    def test_missing_matrix_message_names_regenerate_command(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Field report: the missing-file message gave no next step, so an
        operator hand-authored a matrix by copying an unrelated mission's file.
        The message must name the actual regenerate command."""
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: None)
        feature_dir = tmp_path / "kitty-specs" / "demo"
        feature_dir.mkdir(parents=True)
        activity_issues: list[str] = []
        blocked: list[AcceptanceCheckDiagnostic] = []

        _evaluate_acceptance_matrix(tmp_path, feature_dir, activity_issues, [], blocked, mutate_matrix=True)

        assert "spec-kitty agent mission finalize-tasks --mission demo" in blocked[0].detail
        assert "spec-kitty agent mission finalize-tasks --mission demo" in activity_issues[0]

    @pytest.mark.parametrize(
        ("verification_command", "expected_result", "expected_verdict"),
        [
            (f'"{sys.executable}" -c "import sys; sys.exit(0)"', "confirmed_absent", "pass"),
            (f'"{sys.executable}" -c "import sys; sys.exit(1)"', "still_present", "fail"),
        ],
    )
    def test_negative_invariants_enforced_and_persisted_when_mutate_true(
        self,
        tmp_path: Path,
        verification_command: str,
        expected_result: str,
        expected_verdict: str,
    ) -> None:
        """``mutate_matrix=True`` really runs the invariant and persists the judgement.

        No seam is stubbed: the real matrix file is read, the real invariant
        command runs, the result goes through the real
        ``locked_reread_splice_and_write`` critical section, and the on-disk
        matrix is the oracle. (Concurrent-writer survival through the same seam
        is pinned by ``test_issue_4974_accept_concurrent_verdict.py``.)
        """
        feature_dir = tmp_path / "kitty-specs" / "demo-mission"
        feature_dir.mkdir(parents=True)
        write_acceptance_matrix(
            feature_dir,
            AcceptanceMatrix(
                mission_slug="demo-mission",
                negative_invariants=[
                    NegativeInvariant(
                        invariant_id="NI-01",
                        description="no-secrets",
                        verification_method="custom_command",
                        verification_command=verification_command,
                    )
                ],
            ),
        )
        before = read_acceptance_matrix(feature_dir)
        assert before is not None
        assert before.negative_invariants[0].result == "pending"

        matrix_dir = _evaluate_acceptance_matrix(tmp_path, feature_dir, [], [], [], mutate_matrix=True)

        persisted = read_acceptance_matrix(feature_dir)
        assert matrix_dir == feature_dir
        assert persisted is not None
        assert persisted.negative_invariants[0].result == expected_result
        assert persisted.overall_verdict == expected_verdict

    def test_populate_criteria_from_review_evidence_called_when_mutate_true(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """FR-008 (IC-04, T3): ``_evaluate_acceptance_matrix`` threads the
        matrix's ``criteria`` and the coord-resolved status surface into
        :func:`~specify_cli.acceptance.matrix.populate_criteria_from_review_
        evidence` BEFORE the verdict is read, when ``mutate_matrix=True``."""
        original_criteria = [SimpleNamespace(criterion_id="AC-001", pass_fail="pending")]
        populated_criteria = [SimpleNamespace(criterion_id="AC-001", pass_fail="pass")]
        matrix = SimpleNamespace(criteria=original_criteria, negative_invariants=[], overall_verdict="pass")
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: matrix)
        monkeypatch.setattr("specify_cli.acceptance.matrix.validate_matrix_evidence", lambda _m: [])
        monkeypatch.setattr(
            "specify_cli.acceptance.matrix.locked_reread_splice_and_write",
            lambda **_kw: (matrix, None),
        )
        populate_calls: list[Any] = []

        def _populate(status_dir: Path, criteria: Any) -> Any:
            populate_calls.append((status_dir, criteria))
            return populated_criteria

        monkeypatch.setattr("specify_cli.acceptance.matrix.populate_criteria_from_review_evidence", _populate)

        _evaluate_acceptance_matrix(tmp_path, tmp_path, [], [], [], mutate_matrix=True)

        assert populate_calls
        assert populate_calls[0][1] is original_criteria
        assert matrix.criteria is populated_criteria

    def test_populate_criteria_from_review_evidence_skipped_when_mutate_false(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Diagnose mode (``mutate_matrix=False``) never mutates the matrix --
        the population call must not fire either, symmetric with the
        negative-invariants arm."""
        original_criteria = [SimpleNamespace(criterion_id="AC-001", pass_fail="pending")]
        matrix = SimpleNamespace(criteria=original_criteria, negative_invariants=[], overall_verdict="pass")
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: matrix)
        monkeypatch.setattr("specify_cli.acceptance.matrix.validate_matrix_evidence", lambda _m: [])

        def _fail(*_a: Any, **_k: Any) -> Any:
            raise AssertionError("must not populate/write in diagnose mode")

        monkeypatch.setattr("specify_cli.acceptance.matrix.populate_criteria_from_review_evidence", _fail)
        monkeypatch.setattr("specify_cli.acceptance.matrix.locked_reread_splice_and_write", _fail)

        _evaluate_acceptance_matrix(tmp_path, tmp_path, [], [], [], mutate_matrix=False)

        assert matrix.criteria is original_criteria

    def test_negative_invariants_skipped_when_mutate_false(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = SimpleNamespace(criteria=[], negative_invariants=[SimpleNamespace(name="no-secrets")], overall_verdict="pass")
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: matrix)
        monkeypatch.setattr("specify_cli.acceptance.matrix.validate_matrix_evidence", lambda _m: [])

        def _fail(*_a: Any, **_k: Any) -> Any:
            raise AssertionError("must not enforce/write in diagnose mode")

        monkeypatch.setattr("specify_cli.acceptance.matrix.enforce_negative_invariants", _fail)
        monkeypatch.setattr("specify_cli.acceptance.matrix.locked_reread_splice_and_write", _fail)
        skipped: list[AcceptanceCheckDiagnostic] = []

        _evaluate_acceptance_matrix(tmp_path, tmp_path, [], skipped, [], mutate_matrix=False)

        assert any(item.check == "negative_invariants" for item in skipped)

    @pytest.mark.parametrize(
        ("verdict", "expected_fragment"),
        [
            ("fail", "verdict is 'fail'"),
            ("pending", "verdict is 'pending'"),
        ],
    )
    def test_verdict_fail_and_pending_become_activity_issues(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, verdict: str, expected_fragment: str) -> None:
        matrix = SimpleNamespace(criteria=[], negative_invariants=[], overall_verdict=verdict)
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: matrix)
        monkeypatch.setattr("specify_cli.acceptance.matrix.validate_matrix_evidence", lambda _m: [])
        # WP04 / T016 (#2318): the gate now persists the recomputed verdict
        # unconditionally when mutate_matrix=True, not only when negative
        # invariants are present. This test's fixture is a bare SimpleNamespace
        # (no ``to_dict``), so the shared locked seam is stubbed out here (WP02
        # accept-fails-closed) -- the splice/write mechanics themselves are
        # covered by ``test_acceptance_verdict_command.py`` and WP01's own
        # ``test_matrix_write_seam*`` coverage.
        monkeypatch.setattr(
            "specify_cli.acceptance.matrix.locked_reread_splice_and_write",
            lambda **_kw: (matrix, None),
        )
        activity_issues: list[str] = []

        _evaluate_acceptance_matrix(tmp_path, tmp_path, activity_issues, [], [], mutate_matrix=True)

        assert any(expected_fragment in issue for issue in activity_issues)

    def test_verdict_pass_is_silent(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        matrix = SimpleNamespace(criteria=[], negative_invariants=[], overall_verdict="pass")
        monkeypatch.setattr("specify_cli.acceptance.matrix.read_acceptance_matrix", lambda _fd: matrix)
        monkeypatch.setattr("specify_cli.acceptance.matrix.validate_matrix_evidence", lambda _m: [])
        # WP04 / T016: see the comment in the parametrized test above.
        monkeypatch.setattr(
            "specify_cli.acceptance.matrix.locked_reread_splice_and_write",
            lambda **_kw: (matrix, None),
        )
        activity_issues: list[str] = []

        _evaluate_acceptance_matrix(tmp_path, tmp_path, activity_issues, [], [], mutate_matrix=True)

        assert activity_issues == []


class TestRecoverNormalizedText:
    """F1 campsite (#2464 squad); rewired onto the canonical
    ``charter.encoding_recovery.recover`` detector (#4968, WP03). The former
    cp1252-then-latin-1-then-``utf-8``-``errors="replace"`` fallback chain --
    which never refused and, for a strictly-decodable cp1252 file, silently
    flattened smart punctuation to ASCII instead of round-tripping byte-exact
    -- is retired. ``_recover_normalized_text`` now returns ``None`` for BOTH
    "nothing to repair" (already UTF-8) and "cannot confidently repair"
    (ambiguous) -- never a lossy guess -- and otherwise a
    ``_RecoveredArtifactText`` carrying the honest detected codepage and
    confidence alongside the recovered text."""

    def test_valid_utf8_returns_none(self) -> None:
        assert _recover_normalized_text(b"already clean\n") is None

    def test_cp1252_sentinel_recovers_byte_exact_with_honest_confidence(self) -> None:
        # José Peña, São Paulo + curly quotes/em dash: all cp1252-representable,
        # so recovery must round-trip byte-exact -- no ASCII substitution.
        sentinel = "Owner: José Peña, São Paulo. “freeze” — don’t ship.\n"
        result = _recover_normalized_text(sentinel.encode("cp1252"))
        assert result is not None
        assert result.text == sentinel
        assert result.source_encoding == "cp1252"
        # detector-contract.md guarantee #3: a tie-broken single-byte pick
        # must never claim a bare 1.0.
        assert 0.0 < result.confidence < 1.0

    def test_utf8_bom_is_recovered_with_bom_stripped(self) -> None:
        # A leading UTF-8 BOM decodes as valid UTF-8, but the canonical
        # detector treats it as a normalization case (BOM stripped,
        # confidence 1.0) rather than a no-op skip.
        data = "﻿heading".encode()
        result = _recover_normalized_text(data)
        assert result is not None
        assert result.text == "heading"
        assert result.source_encoding == "utf-8-sig"
        assert result.confidence == 1.0

    def test_undecodable_bytes_refuse_as_ambiguous(self) -> None:
        # The five byte values Windows-1252 leaves undefined: no single-byte
        # codepage candidate strictly decodes these, so the detector cannot
        # confidently settle -- refuse (None), never a lossy guess.
        ambiguous = bytes(sorted({0x81, 0x8D, 0x8F, 0x90, 0x9D}))
        assert _recover_normalized_text(ambiguous) is None


class TestGatherPrimaryEncodingCandidates:
    """F1 campsite: the candidate-gathering walk (primary docs + tasks/research/
    checklists markdown) extracted as a pure filesystem helper."""

    def test_gathers_existing_primary_docs_and_markdown_subtrees(self, tmp_path: Path) -> None:
        (tmp_path / "spec.md").write_text("s", encoding="utf-8")
        (tmp_path / "plan.md").write_text("p", encoding="utf-8")
        tasks = tmp_path / "tasks"
        tasks.mkdir()
        (tasks / "WP01.md").write_text("w", encoding="utf-8")
        (tmp_path / "research").mkdir()
        (tmp_path / "research" / "note.md").write_text("r", encoding="utf-8")

        found = {p.name for p in _gather_primary_encoding_candidates(tmp_path)}
        assert {"spec.md", "plan.md", "WP01.md", "note.md"} <= found

    def test_absent_subtrees_are_skipped(self, tmp_path: Path) -> None:
        # No tasks/research/checklists dirs and no primary docs -> empty result.
        assert _gather_primary_encoding_candidates(tmp_path) == []
