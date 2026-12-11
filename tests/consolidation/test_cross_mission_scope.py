"""The R-7 scope rules: which ref's change to another Mission's file is judged against which declaration.

The real-CLI scenario lives in ``tests/terminus/test_other_mission_change_scope.py``; these pin the
rules it does not reach, on real repositories: a lane is judged by its own changes since it forked
from the Mission branch (so the Mission branch's declared change is not the lane's), a lane inherits
the declarations of the lanes it depends on, another Mission's status pair is left to
``OTHER_MISSION_STATUS_CHANGED``, and inherited history is exempt.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from specify_cli.consolidation.cross_mission_scope import (
    OTHER_MISSION_CHANGE_UNAUTHORIZED,
    AuthorizedScope,
    InheritedHistory,
    landing_carriers,
    refusal_text,
    unauthorized_changes,
)
from specify_cli.lanes.compute import lane_created_branch
from specify_cli.lanes.models import ExecutionLane, LanesManifest

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

OWN = "own-mission-01AAAAAA"
OTHER = "other-landed-01BBBBBB"
OTHER_SPEC = f"kitty-specs/{OTHER}/spec.md"
OTHER_PLAN = f"kitty-specs/{OTHER}/plan.md"
MISSION_BRANCH = f"kitty/mission-{OWN}"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def _commit(repo: Path, files: dict[str, str | None], message: str) -> str:
    for rel, text in files.items():
        if text is None:
            _git(repo, "rm", "-q", rel)
            continue
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
        _git(repo, "add", rel)
    _git(repo, "commit", "-qm", message)
    return _git(repo, "rev-parse", "HEAD")


def _lane(lane_id: str, wp: str, depends_on: tuple[str, ...] = ()) -> ExecutionLane:
    return ExecutionLane(lane_id=lane_id, wp_ids=(wp,), write_scope=("src/**",), predicted_surfaces=("code",), depends_on_lanes=depends_on, parallel_group=0)


def _manifest(*lanes: ExecutionLane) -> LanesManifest:
    return LanesManifest(
        version=1,
        mission_slug=OWN,
        mission_id="01AAAAAA" + "0" * 18,
        mission_branch=MISSION_BRANCH,
        target_branch="main",
        lanes=list(lanes),
        computed_at="2026-12-10T00:00:00+00:00",
        computed_from="test",
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    _commit(
        root,
        {OTHER_SPEC: "# other\n", OTHER_PLAN: "# plan\n", f"kitty-specs/{OTHER}/status.json": "{}\n", f"kitty-specs/{OWN}/spec.md": "# own\n"},
        "base",
    )
    _git(root, "branch", MISSION_BRANCH)
    return root


def _on(repo: Path, branch: str, start: str, files: dict[str, str | None]) -> str:
    _git(repo, "checkout", "-q", "-B", branch, start)
    sha = _commit(repo, files, f"work on {branch}")
    _git(repo, "checkout", "-q", "main")
    return sha


def _judge(
    repo: Path, manifest: LanesManifest, ownership: dict[str, tuple[str, ...]], lane_tips: dict[str, str], inherited: InheritedHistory | None = None
) -> list[tuple[str, str]]:
    carriers = landing_carriers(
        manifest,
        ownership,
        ownership,
        target_tip=_git(repo, "rev-parse", "main"),
        mission_tip=_git(repo, "rev-parse", MISSION_BRANCH),
        lane_tips=lane_tips,
    )
    return [(change.carrier.lane_id or "mission", change.path) for change in unauthorized_changes(repo, OWN, f"kitty-specs/{OWN}", carriers, inherited)]


def test_scope_is_the_one_predicate() -> None:
    scope = AuthorizedScope((f"kitty-specs/{OTHER}/*.md",))
    assert scope.authorizes(OTHER_SPEC)
    assert not scope.authorizes(f"kitty-specs/{OTHER}/meta.json")
    assert not AuthorizedScope().authorizes(OTHER_SPEC)


def test_a_declared_mission_branch_change_is_not_charged_to_a_lane_cut_after_it(repo: Path) -> None:
    """The planning work declared the spec on the Mission branch; lane-a forked after it and must not be charged."""
    manifest = _manifest(_lane("lane-a", "WP01"))
    _on(repo, MISSION_BRANCH, MISSION_BRANCH, {OTHER_SPEC: "# other, renamed\n"})
    lane_tip = _on(repo, lane_created_branch(manifest, "lane-a"), MISSION_BRANCH, {"src/a.py": "a\n"})
    ownership = {"WP01": ("src/**",), "WP02": (OTHER_SPEC,)}

    assert _judge(repo, manifest, ownership, {lane_created_branch(manifest, "lane-a"): lane_tip}) == []


def test_an_undeclared_lane_change_is_named_with_its_lane(repo: Path) -> None:
    manifest = _manifest(_lane("lane-a", "WP01"))
    lane_tip = _on(repo, lane_created_branch(manifest, "lane-a"), MISSION_BRANCH, {"src/a.py": "a\n", OTHER_PLAN: "# plan, rewritten\n"})

    assert _judge(repo, manifest, {"WP01": ("src/**",)}, {lane_created_branch(manifest, "lane-a"): lane_tip}) == [("lane-a", OTHER_PLAN)]


def test_a_lane_carries_the_declarations_of_the_lanes_it_depends_on(repo: Path) -> None:
    """lane-b is cut from lane-a, whose WP declared the spec: lane-a's change is not lane-b's to answer for."""
    manifest = _manifest(_lane("lane-a", "WP01"), _lane("lane-b", "WP02", ("lane-a",)))
    branch_a, branch_b = (lane_created_branch(manifest, lane) for lane in ("lane-a", "lane-b"))
    tip_a = _on(repo, branch_a, MISSION_BRANCH, {OTHER_SPEC: "# other, renamed\n"})
    tip_b = _on(repo, branch_b, branch_a, {"src/b.py": "b\n"})
    ownership = {"WP01": ("src/**", OTHER_SPEC), "WP02": ("src/**",)}

    assert _judge(repo, manifest, ownership, {branch_a: tip_a, branch_b: tip_b}) == []


def test_status_pair_and_own_files_are_not_judged_here(repo: Path) -> None:
    manifest = _manifest()
    _on(repo, MISSION_BRANCH, MISSION_BRANCH, {f"kitty-specs/{OTHER}/status.json": '{"x": 1}\n', f"kitty-specs/{OWN}/spec.md": "# own, edited\n"})

    assert _judge(repo, manifest, {}, {}) == []


def test_a_deletion_and_an_addition_in_another_mission_are_judged(repo: Path) -> None:
    manifest = _manifest()
    _on(repo, MISSION_BRANCH, MISSION_BRANCH, {OTHER_PLAN: None, f"kitty-specs/{OTHER}/notes.md": "new\n"})

    assert sorted(_judge(repo, manifest, {}, {})) == [("mission", f"kitty-specs/{OTHER}/notes.md"), ("mission", OTHER_PLAN)]


def test_inherited_history_is_exempt(repo: Path) -> None:
    manifest = _manifest()
    tip = _on(repo, MISSION_BRANCH, MISSION_BRANCH, {OTHER_SPEC: "# other, from the base Mission\n", OTHER_PLAN: None})
    inherited = InheritedHistory(blobs=frozenset({(OTHER_SPEC, _git(repo, "rev-parse", f"{tip}:{OTHER_SPEC}"))}), deletions=frozenset({OTHER_PLAN}))

    assert _judge(repo, manifest, {}, {}, inherited) == []


def test_another_mission_advancing_on_the_target_is_not_this_landings_change(repo: Path) -> None:
    manifest = _manifest()
    _on(repo, MISSION_BRANCH, MISSION_BRANCH, {"src/a.py": "a\n"})
    _commit(repo, {OTHER_SPEC: "# other, advanced on the target\n"}, "the other Mission advances")

    assert _judge(repo, manifest, {}, {}) == []


def test_printed_undo_restores_the_fork_point_content(repo: Path) -> None:
    """The printed ``git restore`` line, run as printed on the lane and committed, leaves nothing to judge (an edit and an addition)."""
    manifest = _manifest(_lane("lane-a", "WP01"))
    branch = lane_created_branch(manifest, "lane-a")
    tip = _on(repo, branch, MISSION_BRANCH, {OTHER_SPEC: "# rewritten\n", f"kitty-specs/{OTHER}/extra.md": "x\n"})
    carriers = landing_carriers(
        manifest,
        ["WP01"],
        {"WP01": ("src/**",)},
        target_tip=_git(repo, "rev-parse", "main"),
        mission_tip=_git(repo, "rev-parse", MISSION_BRANCH),
        lane_tips={branch: tip},
    )
    text = refusal_text(unauthorized_changes(repo, OWN, f"kitty-specs/{OWN}", carriers), OWN)
    assert text.startswith(OTHER_MISSION_CHANGE_UNAUTHORIZED)

    _git(repo, "checkout", "-q", branch)
    for line in text.splitlines():
        if line.startswith("git "):
            subprocess.run(["bash", "-c", line], cwd=str(repo), check=True, capture_output=True)
    # The printed commit is a ``spec-kitty safe-commit`` recipe (run as printed in the real-CLI scenario); commit plainly here.
    _git(repo, "commit", "-qm", "undo")
    _git(repo, "checkout", "-q", "main")

    assert _judge(repo, manifest, {"WP01": ("src/**",)}, {branch: _git(repo, "rev-parse", branch)}) == []


def test_a_declaration_never_reaches_another_missions_status_pair(repo: Path) -> None:
    """Declaring another Mission's status file lifts nothing: this check leaves it to OTHER_MISSION_STATUS_CHANGED,
    which reads no owned_files (``tests/consolidation/test_other_mission_status_guard.py``)."""
    manifest = _manifest()
    status = f"kitty-specs/{OTHER}/status.json"
    _on(repo, MISSION_BRANCH, MISSION_BRANCH, {status: '{"x": 1}\n'})
    assert _judge(repo, manifest, {"WP01": (status,)}, {}) == []


def test_route_b_goes_through_a_new_approval(repo: Path) -> None:
    """The printed alternative never reads as 'widen owned_files instead of a review' (operator check, 2026-12-10)."""
    manifest = _manifest(_lane("lane-a", "WP01"))
    branch = lane_created_branch(manifest, "lane-a")
    tip = _on(repo, branch, MISSION_BRANCH, {OTHER_SPEC: "# rewritten\n"})
    carriers = landing_carriers(
        manifest,
        ["WP01"],
        {"WP01": ("src/**",)},
        target_tip=_git(repo, "rev-parse", "main"),
        mission_tip=_git(repo, "rev-parse", MISSION_BRANCH),
        lane_tips={branch: tip},
    )
    text = refusal_text(unauthorized_changes(repo, OWN, f"kitty-specs/{OWN}", carriers), OWN)
    route_b = next(line for line in text.splitlines() if line.startswith("(b)"))
    assert "send WP01 back" in route_b and "approved again by an independent reviewer" in route_b
    assert "without a new approval is not a review" in route_b


def _incorporate(repo: Path, branch: str, sibling_branch: str, files: dict[str, str | None] | None = None) -> str:
    """What ``implement --incorporate <sibling>`` leaves: the sibling merged into *branch* (no ``depends_on_lanes`` entry)."""
    _git(repo, "checkout", "-q", branch)
    _git(repo, "merge", "-q", "--no-ff", "-m", "incorporate", sibling_branch)
    if files:
        _commit(repo, files, "work after the incorporation")
    sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", "main")
    return sha


def test_an_incorporated_sibling_lanes_declared_change_is_that_lanes_not_the_incorporating_lanes(repo: Path) -> None:
    """#7755 route: lane-b merges lane-a (``--incorporate``), whose WP declared the spec. The change is lane-a's, accepted there."""
    manifest = _manifest(_lane("lane-a", "WP01"), _lane("lane-b", "WP02"))
    branch_a, branch_b = (lane_created_branch(manifest, lane) for lane in ("lane-a", "lane-b"))
    tip_a = _on(repo, branch_a, MISSION_BRANCH, {OTHER_SPEC: "# other, renamed\n"})
    _on(repo, branch_b, MISSION_BRANCH, {"src/b.py": "b\n"})
    tip_b = _incorporate(repo, branch_b, branch_a)
    ownership = {"WP01": ("src/**", OTHER_SPEC), "WP02": ("src/**",)}

    assert _judge(repo, manifest, ownership, {branch_a: tip_a, branch_b: tip_b}) == []


def test_an_incorporating_lanes_own_different_edit_of_the_same_path_is_still_refused(repo: Path) -> None:
    """Attribution is by content: lane-b's edit on top of lane-a's declared change is lane-b's own and stays refused."""
    manifest = _manifest(_lane("lane-a", "WP01"), _lane("lane-b", "WP02"))
    branch_a, branch_b = (lane_created_branch(manifest, lane) for lane in ("lane-a", "lane-b"))
    tip_a = _on(repo, branch_a, MISSION_BRANCH, {OTHER_SPEC: "# other, renamed\n"})
    _on(repo, branch_b, MISSION_BRANCH, {"src/b.py": "b\n"})
    tip_b = _incorporate(repo, branch_b, branch_a, {OTHER_SPEC: "# other, renamed by lane-b\n"})
    ownership = {"WP01": ("src/**", OTHER_SPEC), "WP02": ("src/**",)}

    assert _judge(repo, manifest, ownership, {branch_a: tip_a, branch_b: tip_b}) == [("lane-b", OTHER_SPEC)]


def test_identical_content_is_not_attributed_to_a_lane_that_does_not_declare_the_path(repo: Path) -> None:
    """A sibling that does not authorise the path attributes nothing: lane-b copying it still answers for it."""
    manifest = _manifest(_lane("lane-a", "WP01"), _lane("lane-b", "WP02"))
    branch_a, branch_b = (lane_created_branch(manifest, lane) for lane in ("lane-a", "lane-b"))
    tip_a = _on(repo, branch_a, MISSION_BRANCH, {OTHER_SPEC: "# other, renamed\n"})
    tip_b = _on(repo, branch_b, MISSION_BRANCH, {OTHER_SPEC: "# other, renamed\n"})
    ownership = {"WP01": ("src/**",), "WP02": ("src/**",)}

    assert sorted(_judge(repo, manifest, ownership, {branch_a: tip_a, branch_b: tip_b})) == [("lane-a", OTHER_SPEC), ("lane-b", OTHER_SPEC)]
