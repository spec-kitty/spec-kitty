"""The planning lane of a covered explicit Mission follows the holder of its planning branch.

Operator ruling 2026-12-04 (Decision Moment ``01M9072XQSQNHTR11PVRRYKBBE``), ADR 2026-11-06-3
Amendment 2026-12-03: a covered explicit ``lanes_with_coord`` Mission's planning lane writes in
the checkout holding its planning branch (``target_branch``) -- the repository root checkout when
it holds it -- and refuses ``PLANNING_CHECKOUT_MISSING`` when none does, exactly as a default
Mission's planning lane follows its Mission branch (#7860).
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

import mission_runtime
from mission_runtime import MissionTopology, PlanningCheckoutMissing, PlanningWriteRef
from specify_cli.coordination import planning_commit
from specify_cli.workspace import context as workspace_context

_TARGET = "mission/example"
_SLUG = "example-01ABCDEF"
RunCli = Callable[..., subprocess.CompletedProcess[str]]


def _stub_ref(monkeypatch: pytest.MonkeyPatch, *, follows_holder: bool = True, on_mission_branch: bool = False) -> None:
    ref = PlanningWriteRef(branch=_TARGET, on_mission_branch=on_mission_branch, landed=False, follows_holder=follows_holder)
    monkeypatch.setattr(mission_runtime, "planning_write_ref", lambda *_a, **_k: ref)


def _stub_current_branch(monkeypatch: pytest.MonkeyPatch, branch: str) -> None:
    import specify_cli.core.git_ops as git_ops

    monkeypatch.setattr(git_ops, "get_current_branch", lambda _root: branch)


@pytest.mark.fast
class TestPlanningLaneTarget:
    def test_a_covered_explicit_mission_held_elsewhere_writes_in_the_holder(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _stub_ref(monkeypatch)
        holder = tmp_path / "holder"
        monkeypatch.setattr(planning_commit, "primary_partition_checkout", lambda *_a: holder)
        target = planning_commit.planning_lane_target(tmp_path, _SLUG, _TARGET)
        assert (target.branch, target.checkout, target.on_mission_branch, target.follows_holder) == (_TARGET, holder, False, True)

    def test_the_root_holding_the_planning_branch_is_the_checkout(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _stub_ref(monkeypatch)
        monkeypatch.setattr(planning_commit, "primary_partition_checkout", lambda *_a: None)
        _stub_current_branch(monkeypatch, _TARGET)
        target = planning_commit.planning_lane_target(tmp_path, _SLUG, _TARGET)
        assert target.checkout.resolve() == tmp_path.resolve()
        assert target.follows_holder is True

    def test_no_holder_refuses_with_the_explicit_wording(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _stub_ref(monkeypatch)
        monkeypatch.setattr(planning_commit, "primary_partition_checkout", lambda *_a: None)
        _stub_current_branch(monkeypatch, "main")
        with pytest.raises(PlanningCheckoutMissing) as caught:
            planning_commit.planning_lane_target(tmp_path, _SLUG, _TARGET)
        assert "(the target branch)" in str(caught.value)
        assert f"git switch {_TARGET}" in str(caught.value)

    def test_an_uncovered_mission_keeps_the_repository_root(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _stub_ref(monkeypatch, follows_holder=False)
        monkeypatch.setattr(planning_commit, "primary_partition_checkout", lambda *_a: tmp_path / "elsewhere")
        target = planning_commit.planning_lane_target(tmp_path, _SLUG, _TARGET)
        assert target.checkout.resolve() == tmp_path.resolve()
        assert (target.on_mission_branch, target.follows_holder) == (False, False)


@pytest.mark.fast
class TestPlanningMissionBranchTarget:
    """The shared decision behind the planning workspace, its self-heal, the #5296 waiver and move-task's advisory (D3)."""

    def _stub_topology(self, monkeypatch: pytest.MonkeyPatch, topology: MissionTopology) -> None:
        monkeypatch.setattr(mission_runtime, "resolve_topology", lambda *_a, **_k: topology)

    def test_a_held_explicit_target_is_kept(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self._stub_topology(monkeypatch, MissionTopology.LANES_WITH_COORD)
        held = planning_commit.PlanningLaneTarget(branch=_TARGET, checkout=tmp_path / "holder", on_mission_branch=False, follows_holder=True)
        monkeypatch.setattr(planning_commit, "planning_lane_target", lambda *_a: held)
        assert workspace_context.planning_mission_branch_target(tmp_path, _SLUG, _TARGET) == held

    def test_an_unheld_explicit_target_is_the_workspace_refusal(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self._stub_topology(monkeypatch, MissionTopology.LANES_WITH_COORD)

        def _refuse(*_a: object) -> object:
            raise PlanningCheckoutMissing.for_explicit_target(_SLUG, _TARGET)

        monkeypatch.setattr(planning_commit, "planning_lane_target", _refuse)
        with pytest.raises(workspace_context.PlanningWorkspaceMissing, match="PLANNING_CHECKOUT_MISSING"):
            workspace_context.planning_mission_branch_target(tmp_path, _SLUG, _TARGET)

    def test_a_stored_single_branch_mission_keeps_none_even_when_the_lane_target_would_refuse(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """E1: the single_branch exclusion is decided first, on every arm."""
        self._stub_topology(monkeypatch, MissionTopology.SINGLE_BRANCH)

        def _refuse(*_a: object) -> object:
            raise PlanningCheckoutMissing(_SLUG, "kitty/mission-x", coordinated=False)

        monkeypatch.setattr(planning_commit, "planning_lane_target", _refuse)
        assert workspace_context.planning_mission_branch_target(tmp_path, _SLUG, _TARGET) is None

    def test_an_uncovered_root_target_is_none(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self._stub_topology(monkeypatch, MissionTopology.LANES_WITH_COORD)
        root = planning_commit.PlanningLaneTarget(branch=_TARGET, checkout=tmp_path, on_mission_branch=False)
        monkeypatch.setattr(planning_commit, "planning_lane_target", lambda *_a: root)
        assert workspace_context.planning_mission_branch_target(tmp_path, _SLUG, _TARGET) is None


# ---------------------------------------------------------------------------
# End to end: `implement` of a planning work package
# ---------------------------------------------------------------------------


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout


def _ok(result: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    assert result.returncode == 0, f"{result.args}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    return result


_READY = (
    "---\nschema: analysis-findings/v1\nfindings: []\ncounts: {critical: 0, high: 0, medium: 0, low: 0, info: 0}\n---\n\n"
    "## Specification Analysis Report\n\nNone.\n"
)


def _planning_mission(tmp_path: Path, run_cli: RunCli) -> tuple[Path, str]:
    """A finalized explicit lanes_with_coord Mission with one kitty-specs-only planning work package; root on main."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    _ok(run_cli(repo, "init", "--ai", "claude", "--non-interactive"))
    _git(repo, "branch", _TARGET)
    created = _ok(
        run_cli(
            repo,
            "agent",
            "mission",
            "create",
            "example",
            "--mission-type",
            "software-dev",
            "--topology",
            "lanes_with_coord",
            "--target-branch",
            _TARGET,
            "--friendly-name",
            "Example",
            "--purpose-tldr",
            "Deliver the example cleanly for the team.",
            "--purpose-context",
            "This mission delivers the example so the team can move forward with a clear outcome.",
            "--json",
        )
    )
    slug = str(json.loads(created.stdout[created.stdout.index("{") :])["mission_slug"])
    assert _git(repo, "branch", "--show-current").strip() == _TARGET
    mission = repo / "kitty-specs" / slug
    (mission / "spec.md").write_text("# Spec\n\n## Functional Requirements\n\n| ID | Requirement |\n|----|-------------|\n| FR-001 | Notes. |\n", encoding="utf-8")
    (mission / "plan.md").write_text("# Plan\n\nWrite notes.\n", encoding="utf-8")
    (mission / "tasks.md").write_text("# Tasks\n\n## WP01: Notes\n\n- [ ] T001 write notes\n\nRequirements: FR-001\nDependencies: none\n", encoding="utf-8")
    (mission / "tasks" / "WP01-notes.md").write_text(
        "---\nwork_package_id: WP01\ntitle: Notes\ndependencies: []\nrequirement_refs: [FR-001]\nsubtasks: [T001]\n"
        f"execution_mode: planning_artifact\nauthoritative_surface: kitty-specs/{slug}/\nowned_files: [kitty-specs/{slug}/notes.md]\n"
        f"create_intent: [kitty-specs/{slug}/notes.md]\n---\n# WP01\n\n- [ ] T001 notes\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A", f"kitty-specs/{slug}")
    _git(repo, "commit", "-q", "-m", "plan")
    _ok(run_cli(repo, "agent", "mission", "finalize-tasks", "--mission", slug, "--json"))
    report = tmp_path / "analysis.md"
    report.write_text(_READY, encoding="utf-8")
    _ok(run_cli(repo, "agent", "mission", "record-analysis", "--mission", slug, "--input-file", str(report), "--json"))
    _git(repo, "switch", "-q", "main")
    return repo, slug


@pytest.mark.integration
@pytest.mark.git_repo
@pytest.mark.timeout(900)
def test_planning_work_package_is_implemented_in_the_holder(tmp_path: Path, run_cli: RunCli) -> None:
    repo, slug = _planning_mission(tmp_path, run_cli)
    holder = tmp_path / "holder"
    _git(repo, "worktree", "add", "-q", str(holder), _TARGET)

    tips_before = {b: _git(repo, "rev-parse", b) for b in ("main", _TARGET)}

    result = _ok(run_cli(repo, "agent", "action", "implement", "WP01", "--mission", slug, "--agent", "claude"))
    out = " ".join((result.stdout + result.stderr).split())
    assert f"cd {holder.resolve()}" in out or f"cd {holder}" in out, out
    assert f"the planning branch {_TARGET} (the target branch)" in out, out
    assert f"{_TARGET} (the coordination branch)" not in out, out
    assert {b: _git(repo, "rev-parse", b) for b in ("main", _TARGET)} == tips_before  # the claim lands on the coordination branch

    # Inputs recorded or compared for a held Mission are relative to the checkout that holds it (#7980).
    from specify_cli.acceptance import _encoding_backup_scope_prefix
    from specify_cli.analysis_report import check_analysis_report_current
    from specify_cli.missions.planning_branch_holder import explicit_planning_checkout_root

    held = holder / "kitty-specs" / slug
    assert explicit_planning_checkout_root(repo, held) == holder
    assert check_analysis_report_current(held, repo).ok is True
    assert _encoding_backup_scope_prefix(repo, slug) == f"kitty-specs/{slug}/"


@pytest.mark.integration
@pytest.mark.git_repo
@pytest.mark.timeout(900)
def test_planning_work_package_with_no_holder_refuses(tmp_path: Path, run_cli: RunCli) -> None:
    repo, slug = _planning_mission(tmp_path, run_cli)

    result = run_cli(repo, "agent", "action", "implement", "WP01", "--mission", slug, "--agent", "claude")
    out = result.stdout + result.stderr
    assert result.returncode != 0, out
    assert "PLANNING_CHECKOUT_MISSING" in out, out
    assert "has no tasks directory" not in out and "No mission found" not in out, out


def _held_lane_target(monkeypatch: pytest.MonkeyPatch, checkout: Path) -> None:
    """Stub only the inner authority, so the real ``planning_mission_branch_target`` filter runs."""
    held = planning_commit.PlanningLaneTarget(branch=_TARGET, checkout=checkout, on_mission_branch=False, follows_holder=True)
    monkeypatch.setattr(mission_runtime, "resolve_topology", lambda *_a, **_k: MissionTopology.LANES_WITH_COORD)
    monkeypatch.setattr(planning_commit, "planning_lane_target", lambda *_a: held)


@pytest.mark.fast
def test_the_code_lane_waiver_follows_a_held_explicit_planning_branch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D3: the #5296 waiver reads the planning workspace's decision, so a held explicit planning lane waives code lanes."""
    from types import SimpleNamespace

    from specify_cli.lanes import implement_support
    from specify_cli.lanes.compute import PLANNING_LANE_ID

    _held_lane_target(monkeypatch, tmp_path / "holder")
    monkeypatch.setattr(implement_support, "_root_checkout_is_target", lambda *_a: False)
    lane = cast(Any, SimpleNamespace(lane_id=PLANNING_LANE_ID))
    manifest = cast(Any, SimpleNamespace(target_branch=_TARGET))
    assert implement_support._planning_claim_waives_code_lanes(tmp_path, _SLUG, lane, manifest) is True


@pytest.mark.fast
def test_the_planning_self_heal_reconciles_in_the_holder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D3: the self-heal reconciles in the checkout the claim's ancestry was judged in, the holder."""
    from types import SimpleNamespace

    from specify_cli.lanes import implement_support
    from specify_cli.lanes.compute import PLANNING_LANE_ID

    holder = tmp_path / "holder"
    _held_lane_target(monkeypatch, holder)
    lane = cast(Any, SimpleNamespace(lane_id=PLANNING_LANE_ID, write_scope=[]))
    manifest = cast(Any, SimpleNamespace(target_branch=_TARGET))
    assert implement_support._planning_self_heal_workspace(tmp_path, _SLUG, "WP01", lane, manifest) == holder


@pytest.mark.fast
def test_the_label_names_an_explicit_planning_branch_as_the_target() -> None:
    """Review cycle 1: an explicit planning branch is the target branch, never 'the coordination branch'."""
    assert workspace_context.mission_branch_label(_TARGET, follows_holder=True) == f"the planning branch {_TARGET} (the target branch)"
    default = "kitty/mission-example-01ABCDEF"
    assert workspace_context.mission_branch_label(default) == f"the Mission branch {default} (the coordination branch)"
    # A workspace carries the fact, so a target branch that happens to look like a Mission branch is still the target.
    workspace = workspace_context.ResolvedWorkspace(
        _SLUG, "WP01", "planning_artifact", "frontmatter", "mission_branch_checkout", "w", Path("/w"), default, "lane-planning", [], follows_holder=True
    )
    assert workspace.planning_branch_label == f"the planning branch {default} (the target branch)"
