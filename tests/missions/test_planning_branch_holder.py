"""Unit tests for the explicit planning-branch holder (#7980, ADR 2026-11-06-3 Amendment 2026-12-03).

Built from plain git fixtures (no CLI): a repository root checkout on ``main``, an explicit
``lanes_with_coord`` Mission whose ``meta.json`` is committed on ``mission/example``, and its
coordination worktree carrying the ``MissionCreated`` event. The end-to-end behaviour is pinned
in ``tests/integration/test_explicit_mission_primary_placement_7980.py``.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from specify_cli.core.paths import MissionMetaReadError
from specify_cli.missions import planning_branch_holder as holder
from specify_cli.missions.planning_branch_holder import (
    HolderKind,
    PlanningMetaNotCheckedOutError,
    explicit_planning_verdict,
    explicit_primary_dir,
    held_dir,
    root_less_candidates,
    root_less_match,
)

pytestmark = [pytest.mark.git_repo]

_TARGET = "mission/example"
_MISSION_ID = "01ABCDEFGHJKMNPQRSTVWXYZ00"
_DIR = "example-01ABCDEF"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout


def _meta(**overrides: object) -> dict[str, object]:
    meta: dict[str, object] = {
        "mission_id": _MISSION_ID,
        "mission_slug": _DIR,
        "topology": "lanes_with_coord",
        "topology_source": "explicit",
        "target_branch": _TARGET,
        "coordination_branch": f"kitty/mission-{_DIR}",
    }
    meta.update(overrides)
    return meta


@dataclass
class Layout:
    root: Path
    tmp: Path

    @property
    def composed(self) -> Path:
        return self.root / "kitty-specs" / _DIR

    def hold(self) -> Path:
        path = self.tmp / "holder"
        _git(self.root, "worktree", "add", "-q", str(path), _TARGET)
        return path


def _commit_meta_on(root: Path, branch: str, meta: dict[str, object] | None) -> None:
    _git(root, "switch", "-q", branch)
    mission = root / "kitty-specs" / _DIR
    mission.mkdir(parents=True, exist_ok=True)
    if meta is not None:
        (mission / "meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", f"meta on {branch}")
    _git(root, "switch", "-q", "main")


def _coord_worktree(root: Path, events: str | None) -> None:
    branch = f"kitty/mission-{_DIR}"
    _git(root, "branch", branch, "main")
    coord = root / ".worktrees" / f"{_DIR}-coord"
    _git(root, "worktree", "add", "-q", str(coord), branch)
    if events is not None:
        mission = coord / "kitty-specs" / _DIR
        mission.mkdir(parents=True)
        (mission / "status.events.jsonl").write_text(events, encoding="utf-8")


def _created_event(target: str = _TARGET, mission_id: str = _MISSION_ID) -> str:
    event = {"event_type": "MissionCreated", "payload": {"target_branch": target, "mission_id": mission_id}}
    return json.dumps({"event_type": "SpecifyStarted", "payload": {}}) + "\n" + json.dumps(event) + "\n"


@pytest.fixture
def layout(tmp_path: Path) -> Iterator[Layout]:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    (root / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "init")
    _git(root, "branch", _TARGET)
    _commit_meta_on(root, _TARGET, _meta())
    yield Layout(root=root, tmp=tmp_path)


@pytest.fixture
def git_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Every git subprocess the holder module and its helpers start (NFR-001 budgets)."""
    calls: list[list[str]] = []
    real = subprocess.run

    def _spy(args: object, *a: object, **k: object) -> subprocess.CompletedProcess[str]:
        if isinstance(args, list) and args and args[0] == "git":
            calls.append([str(x) for x in args])
        result: subprocess.CompletedProcess[str] = cast(Any, real)(args, *a, **k)
        return result

    monkeypatch.setattr(subprocess, "run", _spy)
    return calls


# ---------------------------------------------------------------------------
# Root copy
# ---------------------------------------------------------------------------


def _root_copy(layout: Layout, meta: dict[str, object]) -> None:
    layout.composed.mkdir(parents=True, exist_ok=True)
    (layout.composed / "meta.json").write_text(json.dumps(meta) + "\n", encoding="utf-8")


@pytest.mark.parametrize(
    "meta",
    [
        _meta(topology_source="default"),
        _meta(topology="coord"),
        {k: v for k, v in _meta().items() if k != "topology_source"},
        _meta(merged_at="2026-12-04T00:00:00Z"),
    ],
    ids=["default", "explicit-coord", "legacy", "landed"],
)
def test_an_uncovered_root_copy_costs_no_git_call(layout: Layout, meta: dict[str, object], git_calls: list[list[str]]) -> None:
    _root_copy(layout, meta)
    git_calls.clear()
    assert explicit_planning_verdict(layout.root, layout.composed).kind is HolderKind.NOT_COVERED
    assert git_calls == []


def test_root_holding_the_planning_branch_is_root_with_one_listing(layout: Layout, git_calls: list[list[str]]) -> None:
    _git(layout.root, "switch", "-q", _TARGET)
    git_calls.clear()
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.ROOT
    assert explicit_primary_dir(layout.root, layout.composed) == layout.composed
    assert len(git_calls) <= 2  # one worktree listing per call above


def test_a_root_copy_held_elsewhere_reads_the_holder(layout: Layout) -> None:
    _root_copy(layout, _meta())
    holder_root = layout.hold()
    assert held_dir(layout.root, layout.composed, root_copy_only=True) == holder_root / "kitty-specs" / _DIR
    assert explicit_primary_dir(layout.root, layout.composed) == holder_root / "kitty-specs" / _DIR


@pytest.mark.parametrize("branch_carries_copy", [True, False], ids=["stale-duplicate", "only-copy"])
def test_an_untracked_root_copy_unheld_names_the_copy_and_says_whether_it_is_the_only_one(layout: Layout, branch_carries_copy: bool) -> None:
    """A copy the planning branch also commits is stale; one it does not is the Mission's only copy (#7979 in flight)."""
    target = _TARGET if branch_carries_copy else "mission/fresh"
    if not branch_carries_copy:
        _git(layout.root, "branch", target, "main")  # the planning branch exists but carries no kitty-specs/<mission>
    _root_copy(layout, _meta(target_branch=target))
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.UNHELD
    assert verdict.stale_copy == layout.composed
    assert verdict.only_copy is not branch_carries_copy
    with pytest.raises(PlanningMetaNotCheckedOutError) as caught:
        explicit_primary_dir(layout.root, layout.composed)
    assert caught.value.error_code == "PLANNING_CHECKOUT_MISSING"
    assert isinstance(caught.value, MissionMetaReadError)
    message = str(caught.value)
    if branch_carries_copy:
        assert "move the stale, untracked copy" in message and "only copy" not in message
    else:
        # Moving the copy away would make the Mission unreadable: the recovery puts it back on the target.
        assert "is the Mission's only copy" in message and "stale" not in message
        assert message.index("move the untracked copy") < message.index(f"git switch {target}") < message.index(f"commit it on {target}")
    assert held_dir(layout.root, layout.composed, root_copy_only=True) is None  # non-raising locator


def test_a_tracked_root_copy_gets_no_move_advice(layout: Layout) -> None:
    _root_copy(layout, _meta())
    _git(layout.root, "add", "-A")
    _git(layout.root, "commit", "-qm", "tracked copy on main")
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.UNHELD
    assert verdict.stale_copy is None


def test_a_holder_whose_copy_is_another_missions_does_not_confirm(layout: Layout) -> None:
    _commit_meta_on(layout.root, _TARGET, _meta(mission_id="01ZZZZZZZZZZZZZZZZZZZZZZZZ"))
    _root_copy(layout, _meta())
    layout.hold()
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.UNHELD
    assert verdict.reason is not None and "confirms" in verdict.reason


def test_a_failed_worktree_listing_fails_closed(layout: Layout, monkeypatch: pytest.MonkeyPatch) -> None:
    _root_copy(layout, _meta())
    layout.hold()
    monkeypatch.setattr(holder, "_holder_of", lambda _root, _branch: None)  # git worktree list failed
    with pytest.raises(PlanningMetaNotCheckedOutError):
        explicit_primary_dir(layout.root, layout.composed)


def test_a_remote_only_planning_branch_names_the_remote(layout: Layout) -> None:
    _root_copy(layout, _meta(target_branch="mission/remote-only"))
    _git(layout.root, "remote", "add", "origin", "https://example.invalid/o.git")
    _git(layout.root, "update-ref", "refs/remotes/origin/mission/remote-only", _TARGET)
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.UNHELD
    assert verdict.remote == "origin"


# ---------------------------------------------------------------------------
# Root-less
# ---------------------------------------------------------------------------


def test_root_less_held_mission_is_found_from_its_creation_event(layout: Layout) -> None:
    _coord_worktree(layout.root, _created_event())
    holder_root = layout.hold()
    assert held_dir(layout.root, layout.composed) == holder_root / "kitty-specs" / _DIR
    assert root_less_match(layout.root, "01ABCDEF") == (_DIR, explicit_planning_verdict(layout.root, layout.composed))


@pytest.mark.parametrize("handle", [_DIR, "01ABCDEF", _MISSION_ID, "example"], ids=["dir", "mid8", "ulid", "human-slug"])
def test_root_less_unheld_mission_is_matched_by_every_handle_form(layout: Layout, handle: str) -> None:
    _coord_worktree(layout.root, _created_event())
    match = root_less_match(layout.root, handle)
    assert match is not None
    assert match[0] == _DIR
    assert match[1].kind is HolderKind.UNHELD


def test_root_less_unheld_mission_refuses_at_the_primary_read(layout: Layout) -> None:
    _coord_worktree(layout.root, _created_event())
    with pytest.raises(PlanningMetaNotCheckedOutError):
        explicit_primary_dir(layout.root, layout.composed)
    assert held_dir(layout.root, layout.composed) is None


def test_root_less_mission_whose_planning_branch_lacks_its_meta_refuses(layout: Layout) -> None:
    _coord_worktree(layout.root, _created_event(target="mission/other"))
    _git(layout.root, "branch", "mission/other", "main")
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.UNHELD
    assert verdict.reason is not None and "no meta.json" in verdict.reason


def test_a_mission_with_only_its_coordination_branch_is_found(layout: Layout) -> None:
    """No coordination worktree: the creation event is read off ``kitty/mission-<dir>`` (one git call)."""
    branch = f"kitty/mission-{_DIR}"
    _git(layout.root, "switch", "-q", "-c", branch, "main")
    mission = layout.root / "kitty-specs" / _DIR
    mission.mkdir(parents=True)
    (mission / "status.events.jsonl").write_text(_created_event(), encoding="utf-8")
    _git(layout.root, "add", "-A")
    _git(layout.root, "commit", "-qm", "events")
    _git(layout.root, "switch", "-q", "main")
    assert _DIR in root_less_candidates(layout.root)
    match = root_less_match(layout.root, "01ABCDEF")
    assert match is not None and match[1].kind is HolderKind.UNHELD


def test_a_corrupt_creation_event_fails_closed_at_the_read_and_at_the_lookup(layout: Layout) -> None:
    _coord_worktree(layout.root, "{not json\n")
    with pytest.raises(MissionMetaReadError):
        explicit_primary_dir(layout.root, layout.composed)
    with pytest.raises(MissionMetaReadError):
        root_less_match(layout.root, "01ABCDEF")


def test_a_failed_git_read_refuses_instead_of_answering_no_such_mission(layout: Layout, monkeypatch: pytest.MonkeyPatch) -> None:
    """NFR-002: a git failure is a refusal at every entry point, never an unheld verdict or a plain miss."""
    from kernel.git import GitCommandError
    from specify_cli.context.mission_resolver import resolve_mission

    def _broken(*_a: object, **_k: object) -> bool:
        raise GitCommandError(argv=("rev-parse",), cwd=layout.root, returncode=128, stderr="fatal: broken")

    _root_copy(layout, _meta(target_branch="mission/gone"))
    monkeypatch.setattr(holder, "ref_exists", _broken)
    with pytest.raises(MissionMetaReadError, match="fatal: broken"):
        explicit_primary_dir(layout.root, layout.composed)
    layout.composed.joinpath("meta.json").unlink()
    _coord_worktree(layout.root, _created_event(target="mission/gone"))
    with pytest.raises(MissionMetaReadError, match="fatal: broken"):
        resolve_mission("01ABCDEF", layout.root)


def test_a_default_missions_coordination_copy_is_not_covered(layout: Layout) -> None:
    _coord_worktree(layout.root, _created_event())
    (layout.root / ".worktrees" / f"{_DIR}-coord" / "kitty-specs" / _DIR / "meta.json").write_text(json.dumps(_meta(topology_source="default")), encoding="utf-8")
    assert explicit_planning_verdict(layout.root, layout.composed).kind is HolderKind.NOT_COVERED


def test_an_ambiguous_handle_is_an_ordinary_miss(layout: Layout) -> None:
    _coord_worktree(layout.root, _created_event())
    other = layout.root / ".worktrees" / "example-01ZZZZZZ-coord" / "kitty-specs" / "example-01ZZZZZZ"
    other.mkdir(parents=True)
    (other / "status.events.jsonl").write_text(_created_event(), encoding="utf-8")
    assert root_less_match(layout.root, "example") is None


def test_no_creation_event_is_not_covered(layout: Layout) -> None:
    _coord_worktree(layout.root, json.dumps({"event_type": "SpecifyStarted"}) + "\n")
    assert explicit_planning_verdict(layout.root, layout.composed).kind is HolderKind.NOT_COVERED


def test_the_meta_read_seam_stays_non_raising_for_an_unheld_mission(layout: Layout) -> None:
    """``_default_mission_facts`` (placement) catches the meta-read kind (C2)."""
    from mission_runtime.resolution import _default_mission_facts

    _root_copy(layout, _meta())
    assert _default_mission_facts(layout.root, _DIR) == (None, None, False)


def test_analysis_inputs_are_relativized_against_the_holder(tmp_path: Path) -> None:
    """A Mission directory outside the repository root is hashed relative to its own checkout (#7980)."""
    from specify_cli.analysis_report import _checkout_root_of

    repo = tmp_path / "repo"
    inside = repo / "kitty-specs" / _DIR
    outside = tmp_path / "holder" / "kitty-specs" / _DIR
    inside.mkdir(parents=True)
    outside.mkdir(parents=True)
    assert _checkout_root_of(inside, repo) == repo
    assert _checkout_root_of(outside, repo) == (tmp_path / "holder").resolve()


# ---------------------------------------------------------------------------
# Review cycle 1 (WP02): a missing planning branch, the lookup refusal, budgets, isolation
# ---------------------------------------------------------------------------


def test_a_root_less_mission_whose_planning_branch_does_not_exist_refuses_at_every_entry_point(layout: Layout) -> None:
    """No raw git error escapes (FR-010, NFR-002): a planning branch nowhere is UNHELD."""
    from specify_cli.context.mission_resolver import resolve_mission
    from specify_cli.missions.planning_branch_holder import PlanningBranchNotCheckedOutError

    _coord_worktree(layout.root, _created_event(target="mission/gone"))
    match = root_less_match(layout.root, "01ABCDEF")
    assert match is not None
    assert match[1].kind is HolderKind.UNHELD
    assert match[1].reason == "it does not exist in this repository"
    with pytest.raises(PlanningMetaNotCheckedOutError, match="mission/gone"):
        explicit_primary_dir(layout.root, layout.composed)
    with pytest.raises(PlanningBranchNotCheckedOutError) as caught:
        resolve_mission("01ABCDEF", layout.root)
    assert caught.value.error_code == "PLANNING_CHECKOUT_MISSING"
    assert "mission/gone" in str(caught.value)


def test_the_lookup_returns_the_holders_row_for_a_held_root_less_mission(layout: Layout) -> None:
    from specify_cli.context.mission_resolver import resolve_mission

    _coord_worktree(layout.root, _created_event())
    holder_root = layout.hold()
    row = resolve_mission("01ABCDEF", layout.root)
    assert row.feature_dir == holder_root / "kitty-specs" / _DIR
    assert row.mission_id == _MISSION_ID


def test_the_lookup_can_opt_out_of_root_less_discovery(layout: Layout, monkeypatch: pytest.MonkeyPatch) -> None:
    """The owned-checkout probe skips the #7980 discovery: a plain miss, and no git call for it."""
    from specify_cli.context.mission_resolver import MissionNotFoundError, resolve_mission
    from specify_cli.missions.planning_branch_holder import PlanningBranchNotCheckedOutError

    _coord_worktree(layout.root, _created_event())
    layout.hold()

    def _no_discovery(*_a: object, **_k: object) -> object:
        raise AssertionError("root-less discovery ran")

    monkeypatch.setattr(holder, "root_less_match", _no_discovery)
    with pytest.raises(MissionNotFoundError) as caught:
        resolve_mission("01ABCDEF", layout.root, discover_root_less=False)
    assert not isinstance(caught.value, PlanningBranchNotCheckedOutError)


def test_the_lookup_maps_a_covered_root_copy_to_its_holder(layout: Layout) -> None:
    from specify_cli.context.mission_resolver import resolve_mission

    _root_copy(layout, _meta())
    holder_root = layout.hold()
    assert resolve_mission(_DIR, layout.root).feature_dir == holder_root / "kitty-specs" / _DIR


@pytest.mark.parametrize(("json_mode", "exit_code"), [(True, 1), (False, 2)], ids=["json", "human"])
def test_the_selector_renders_the_lookup_refusal_by_its_own_code(layout: Layout, json_mode: bool, exit_code: int, capsys: pytest.CaptureFixture[str]) -> None:
    from specify_cli.cli.selector_resolution import resolve_mission_handle

    _coord_worktree(layout.root, _created_event())
    with pytest.raises(SystemExit) as exited:
        resolve_mission_handle("01ABCDEF", layout.root, json_mode=json_mode)
    assert exited.value.code == exit_code
    captured = capsys.readouterr()
    out = " ".join((captured.out + captured.err).split())
    assert "PLANNING_CHECKOUT_MISSING" in out
    assert "No mission found" not in out
    if json_mode:
        payload = json.loads(captured.out[captured.out.index("{") :])
        assert payload["error_code"] == "PLANNING_CHECKOUT_MISSING"


def test_the_lookup_refusal_and_the_read_refusal_share_one_wording(layout: Layout) -> None:
    from specify_cli.context.mission_resolver import resolve_mission
    from specify_cli.missions.planning_branch_holder import PlanningBranchNotCheckedOutError

    _coord_worktree(layout.root, _created_event())
    with pytest.raises(PlanningBranchNotCheckedOutError) as lookup:
        resolve_mission("01ABCDEF", layout.root)
    with pytest.raises(PlanningMetaNotCheckedOutError) as read:
        explicit_primary_dir(layout.root, layout.composed)
    assert str(lookup.value) == str(read.value)


def test_a_lookup_miss_adds_at_most_one_git_call(layout: Layout, git_calls: list[list[str]]) -> None:
    from specify_cli.context.mission_resolver import MissionNotFoundError, resolve_mission

    git_calls.clear()
    with pytest.raises(MissionNotFoundError):
        resolve_mission("002-legacy", layout.root)
    assert len(git_calls) <= 1, git_calls


def test_a_lookup_hit_of_an_uncovered_mission_adds_no_git_call_while_covered_missions_exist(layout: Layout, git_calls: list[list[str]]) -> None:
    from specify_cli.context.mission_resolver import resolve_mission

    _coord_worktree(layout.root, _created_event())  # a covered, root-less Mission exists
    other = layout.root / "kitty-specs" / "other-01QQQQQQ"
    other.mkdir(parents=True)
    other_meta = _meta(mission_id="01QQQQQQ00000000000000000Q", mission_slug="other-01QQQQQQ", topology_source="default")
    (other / "meta.json").write_text(json.dumps(other_meta), encoding="utf-8")
    git_calls.clear()
    assert resolve_mission("other-01QQQQQQ", layout.root).feature_dir == other
    assert git_calls == []


def test_the_mission_listing_runs_no_git_call(layout: Layout, git_calls: list[list[str]]) -> None:
    from specify_cli.context.mission_resolver import _iter_mission_dirs

    _coord_worktree(layout.root, _created_event())
    _root_copy(layout, _meta())
    git_calls.clear()
    list(_iter_mission_dirs(layout.root))
    assert git_calls == []


def test_the_unheld_verdict_stays_within_its_budget(layout: Layout, git_calls: list[list[str]]) -> None:
    """NFR-001: listing + at most 4 more for an unheld covered Mission (here a root copy whose branch is gone)."""
    _root_copy(layout, _meta(target_branch="mission/gone"))
    git_calls.clear()
    assert explicit_planning_verdict(layout.root, layout.composed).kind is HolderKind.UNHELD
    assert len(git_calls) <= 5, git_calls


def test_a_corrupt_holder_copy_fails_closed(layout: Layout) -> None:
    _root_copy(layout, _meta())
    holder_root = layout.hold()
    (holder_root / "kitty-specs" / _DIR / "meta.json").write_text("{corrupt", encoding="utf-8")
    with pytest.raises(MissionMetaReadError):
        explicit_primary_dir(layout.root, layout.composed)


def test_a_corrupt_mission_does_not_break_the_lookup_of_another(layout: Layout) -> None:
    from specify_cli.context.mission_resolver import resolve_mission

    _coord_worktree(layout.root, "{not json\n")
    other = layout.root / "kitty-specs" / "other-01QQQQQQ"
    other.mkdir(parents=True)
    other_meta = _meta(mission_id="01QQQQQQ00000000000000000Q", mission_slug="other-01QQQQQQ", topology_source="default")
    (other / "meta.json").write_text(json.dumps(other_meta), encoding="utf-8")
    assert resolve_mission("01QQQQQQ", layout.root).feature_dir == other


def test_placement_seam_construction_stays_non_raising_for_an_unheld_mission(layout: Layout) -> None:
    from mission_runtime import placement_seam

    _root_copy(layout, _meta())
    placement_seam(layout.root, _DIR)  # constructing the seam reads nothing that refuses


def test_the_status_door_refuses_over_a_stale_root_copy(layout: Layout) -> None:
    """C8: the door never reads the stale root meta.json of an unheld covered Mission."""
    from specify_cli.status import read_surface

    _root_copy(layout, _meta())
    with pytest.raises(PlanningMetaNotCheckedOutError):
        read_surface._locate_mission(layout.root, _DIR)


@pytest.mark.parametrize("meta", [_meta(topology="coord"), _meta(topology_source="default")], ids=["explicit-coord", "default"])
def test_a_root_less_mission_the_rule_does_not_cover_is_an_ordinary_miss(layout: Layout, meta: dict[str, object]) -> None:
    """Its own committed copy says the rule does not cover it: no planning-branch refusal (review nit)."""
    from specify_cli.context.mission_resolver import MissionNotFoundError, resolve_mission
    from specify_cli.missions.planning_branch_holder import PlanningBranchNotCheckedOutError

    _commit_meta_on(layout.root, _TARGET, meta)
    _coord_worktree(layout.root, _created_event())
    assert explicit_planning_verdict(layout.root, layout.composed).kind is HolderKind.NOT_COVERED
    with pytest.raises(MissionNotFoundError) as caught:
        resolve_mission("01ABCDEF", layout.root)
    assert not isinstance(caught.value, PlanningBranchNotCheckedOutError)


def test_a_held_covered_copy_naming_another_target_refuses(layout: Layout) -> None:
    """Review cycle 2: the event and the Mission's own covered copy disagree on the target -> refuse (FR-009)."""
    _commit_meta_on(layout.root, _TARGET, _meta(target_branch="mission/renamed"))
    _coord_worktree(layout.root, _created_event())
    layout.hold()
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.UNHELD
    assert verdict.reason is not None and "confirms" in verdict.reason


def test_an_unheld_covered_committed_copy_naming_another_target_refuses(layout: Layout) -> None:
    from specify_cli.context.mission_resolver import resolve_mission
    from specify_cli.missions.planning_branch_holder import PlanningBranchNotCheckedOutError

    _commit_meta_on(layout.root, _TARGET, _meta(target_branch="mission/renamed"))
    _coord_worktree(layout.root, _created_event())
    verdict = explicit_planning_verdict(layout.root, layout.composed)
    assert verdict.kind is HolderKind.UNHELD
    assert verdict.reason == "the planning branch carries no meta.json that confirms this Mission"
    with pytest.raises(PlanningBranchNotCheckedOutError):
        resolve_mission("01ABCDEF", layout.root)
