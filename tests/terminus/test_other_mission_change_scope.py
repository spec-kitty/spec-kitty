"""A landing changes another Mission's files only inside its authorised scope (R-7, isolation option A).

Driven through the real CLI on a real repository: a code lane whose approved work package also
rewrites another Mission's ``spec.md`` (outside its ``owned_files``) is refused by
``spec-kitty consolidate`` before any branch moves, with ``OTHER_MISSION_CHANGE_UNAUTHORIZED``. Its
printed recovery (undo on the lane, re-review) is run as printed and the next ``consolidate`` exits
0 with the other Mission byte-identical. A work package that declares the path still lands it.

Before R-7 the gate judged only another Mission's status pair (#7930), so the rewrite landed at exit 0.
"""

from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from specify_cli.lanes.models import LanesManifest
from specify_cli.lanes.worktree_allocator import allocate_lane_worktree
from tests.terminus.approved_lane_route_support import (
    IMPLEMENTER,
    LANE_A,
    LANE_B,
    RouteMission,
    _bootstrap,
    _commit_file,
    _implement_and_approve,
    _record_analysis,
    approve_through_shell,
    assert_no_branch_moved,
    branch_reflog_lengths,
    cli,
    git,
    independent_approval,
    output,
    printed_commands,
    reopen_command,
    run_printed,
)
from tests.terminus.conftest import _cli_env
from tests.terminus.mixed_lane_support import collapse, transition

#: The refusal code, spelled out so this test also runs against sources that predate it (red-first).
OTHER_MISSION_CHANGE_UNAUTHORIZED = "OTHER_MISSION_CHANGE_UNAUTHORIZED"

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.slow]

OTHER = "other-landed-01BBBBBB"
OTHER_DIR = f"kitty-specs/{OTHER}"
OTHER_SPEC = f"{OTHER_DIR}/spec.md"
OTHER_FILES = {
    f"{OTHER_DIR}/meta.json": json.dumps({"mission_slug": OTHER, "mission_id": "01BBBBBB" + "0" * 18}) + "\n",
    OTHER_SPEC: "# Other Mission\n\nThe widget is a gadget.\n",
    f"{OTHER_DIR}/plan.md": "# Plan\n",
    f"{OTHER_DIR}/status.json": '{"mission_number": 1}\n',
}
OTHER_STATUS = f"{OTHER_DIR}/status.json"
REWRITTEN_SPEC = "# Other Mission\n\nThe widget is a doohickey.\n"
OWN_CODE = "src/pkg/widget.py"


def _seed_other_mission(mission_repo: Path, mission_branch: str, target: str) -> None:
    """Another Mission has landed on the target; the Mission branch is cut after it."""
    for rel, text in OTHER_FILES.items():
        (mission_repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (mission_repo / rel).write_text(text, encoding="utf-8")
    git(mission_repo, "add", OTHER_DIR)
    git(mission_repo, "commit", "-qm", f"chore: {OTHER} landed")
    git(mission_repo, "branch", "-f", mission_branch, target)


def _declare(feature_dir: Path, wp: str, extra: str) -> None:
    task = next((feature_dir / "tasks").glob(f"{wp}-*.md"))
    task.write_text(task.read_text(encoding="utf-8").replace("  - src/**\n", f"  - src/**\n  - {extra}\n"), encoding="utf-8")


def _implement_with_cross_mission_edit(
    route_mission: object, manifest: LanesManifest, edit_path: str = OTHER_SPEC, edit_text: str = REWRITTEN_SPEC
) -> tuple[Path, str]:
    """WP01: its own code, then a rewrite of another Mission's spec (an agent's repo-wide term rename)."""
    mission = route_mission
    for lane in ("planned", "claimed"):
        transition(mission, "WP01", lane, actor=IMPLEMENTER)  # type: ignore[arg-type]
    checkout, branch = allocate_lane_worktree(mission.repo, mission.slug, "WP01", manifest)  # type: ignore[attr-defined]
    transition(mission, "WP01", "in_progress", actor=IMPLEMENTER)  # type: ignore[arg-type]
    _commit_file(checkout, OWN_CODE, "WIDGET = 'doohickey'\n", "feat: WP01 renames the widget")
    _commit_file(checkout, edit_path, edit_text, "docs: rename the widget everywhere")
    approve_through_shell(mission, "WP01", reference="review-WP01")  # type: ignore[arg-type]
    mission.lane_branches["WP01"] = branch  # type: ignore[attr-defined]
    return checkout, branch


def build(tmp_path: Path, *, declare: bool, mid8: str, edit_path: str = OTHER_SPEC, edit_text: str = REWRITTEN_SPEC) -> RouteMission:
    mission, manifest = _bootstrap(tmp_path, "lanes", mid8)
    if declare:
        _declare(mission.feature_dir, "WP01", edit_path)
        git(mission.repo, "add", f"kitty-specs/{mission.slug}")
        git(mission.repo, "commit", "-qm", "chore: WP01 declares the other Mission's spec")
    _seed_other_mission(mission.repo, mission.coord_branch, mission.target_branch)
    checkout_a, branch_a = _implement_with_cross_mission_edit(mission, manifest, edit_path, edit_text)
    checkout_b, branch_b = _implement_and_approve(mission, manifest, "WP02", "src/pkg/two.py", "TWO = 2\n")
    _record_analysis(mission)
    route = RouteMission(
        mission=mission,
        topology="lanes",
        implementer=IMPLEMENTER,
        reviewer="claude::reviewer-renata",
        checkouts={LANE_A: checkout_a, LANE_B: checkout_b},
        lane_branches={LANE_A: branch_a, LANE_B: branch_b},
        wp_of_lane={LANE_A: "WP01", LANE_B: "WP02"},
    )
    changed = git(route.repo, "diff", "--name-only", f"{mission.coord_branch}...{branch_a}").split()
    assert edit_path in changed and OWN_CODE in changed, f"fixture: lane-a must change both paths: {changed}"
    return route


def _other_tree(route: RouteMission) -> str:
    return git(route.repo, "rev-parse", f"{route.mission.target_branch}:{OTHER_DIR}")


def _git_lines(text: str) -> list[list[str]]:
    return [shlex.split(line.strip()) for line in text.splitlines() if line.strip().startswith("git ")]


def test_unauthorised_cross_mission_edit_is_refused_and_its_recovery_lands(tmp_path: Path) -> None:
    route = build(tmp_path, declare=False, mid8="01R7AAAA")
    other_before = _other_tree(route)
    reflogs = branch_reflog_lengths(route)

    refused = cli(route, "consolidate", "--mission", route.slug, "--yes", "--strategy", "squash")
    raw = output(refused)
    text = collapse(raw)
    assert refused.returncode != 0, text
    assert OTHER_MISSION_CHANGE_UNAUTHORIZED in text, text
    assert f"lane {LANE_A}" in text and f"'{OTHER_SPEC}'" in text and "WP01" in text, text
    assert_no_branch_moved(route, reflogs)
    assert _other_tree(route) == other_before

    forecast = cli(route, "consolidate", "--mission", route.slug, "--dry-run")
    assert OTHER_MISSION_CHANGE_UNAUTHORIZED in collapse(output(forecast)), output(forecast)

    # The printed recovery, route (a), run as printed (only <file> and <agent> filled in).
    commands = printed_commands(raw)
    feedback = route.mission.home / "WP01-feedback.md"
    feedback.write_text(f"Undo the change to {OTHER_SPEC}: it is another Mission's file.\n", encoding="utf-8")
    sent_back = run_printed(route, reopen_command(raw, "WP01"), feedback=feedback)
    assert sent_back.returncode == 0, output(sent_back)
    implement = next(argv for argv in commands if argv[:3] == ["agent", "action", "implement"])
    reentered = run_printed(route, implement)
    assert reentered.returncode == 0, output(reentered)
    checkout = route.checkouts[LANE_A]
    assert str(checkout) in collapse(output(reentered)), "implement names the lane checkout the recovery runs in"
    # The undo lines run in that checkout: the ``git restore``, then the ``spec-kitty safe-commit`` recipe.
    safe_commit = next(argv for argv in commands if argv[:1] == ["safe-commit"])
    for argv in [*_git_lines(raw), [sys.executable, "-m", "specify_cli", *safe_commit]]:
        done = subprocess.run(argv, cwd=str(checkout), env=_cli_env(route.mission.home), capture_output=True, text=True, check=False)
        assert done.returncode == 0, f"{argv}: {done.stdout}{done.stderr}"
    assert git(checkout, "diff", "--name-only", f"{route.mission.coord_branch}...HEAD", "--", OTHER_DIR) == "", "the lane no longer changes the other Mission"
    handed_back = run_printed(route, next(argv for argv in commands if argv[:4] == ["agent", "tasks", "move-task", "WP01"] and "for_review" in argv))
    assert handed_back.returncode == 0, output(handed_back)
    review_output, approve = independent_approval(route, "WP01")
    assert approve.returncode == 0, f"{review_output}\n{output(approve)}"

    rerun = next(argv for argv in commands if argv[:1] == ["consolidate"])
    landed = cli(route, *rerun, "--yes")
    assert landed.returncode == 0, output(landed)
    assert _other_tree(route) == other_before, "the other Mission is byte-identical after the landing"
    assert git(route.repo, "show", f"{route.mission.target_branch}:{OWN_CODE}") == "WIDGET = 'doohickey'"


def test_declared_cross_mission_edit_lands(tmp_path: Path) -> None:
    route = build(tmp_path, declare=True, mid8="01R7BBBB")

    landed = cli(route, "consolidate", "--mission", route.slug, "--yes", "--strategy", "squash")

    assert landed.returncode == 0, output(landed)
    assert git(route.repo, "show", f"{route.mission.target_branch}:{OTHER_SPEC}") + "\n" == REWRITTEN_SPEC


@pytest.mark.usefixtures("orchestrator_experimental_opt_in")
def test_orchestrator_consolidate_mission_refuses_before_its_first_merge(tmp_path: Path) -> None:
    """``orchestrator-api consolidate-mission`` lands with no gate behind it, so it refuses before any merge."""
    route = build(tmp_path, declare=False, mid8="01R7CCCC")
    other_before = _other_tree(route)
    reflogs = branch_reflog_lengths(route)

    result = cli(route, "orchestrator-api", "consolidate-mission", "--mission", route.slug, "--strategy", "squash")

    lines = [line for line in (result.stdout or "").splitlines() if line.strip()]
    envelope = json.loads(lines[-1])
    assert envelope["success"] is False, envelope
    assert envelope["error_code"] == "PREFLIGHT_FAILED", envelope
    assert envelope["data"]["preflight_error_code"] == OTHER_MISSION_CHANGE_UNAUTHORIZED, envelope
    assert OTHER_SPEC in json.dumps(envelope["data"]), envelope
    assert_no_branch_moved(route, reflogs)
    assert _other_tree(route) == other_before


def test_a_declaration_does_not_lift_the_status_check(tmp_path: Path) -> None:
    """No bypass (operator check, 2026-12-10): declaring another Mission's status file in owned_files lands nothing.

    R-7 leaves the status pair to ``OTHER_MISSION_STATUS_CHANGED``, which reads no owned_files, so the
    landing still FAILs at the gate and rolls back, exactly as on main.
    """
    route = build(tmp_path, declare=True, mid8="01R7EEEE", edit_path=OTHER_STATUS, edit_text='{"mission_number": 263}\n')
    other_before = _other_tree(route)

    result = cli(route, "consolidate", "--mission", route.slug, "--yes", "--strategy", "squash")

    assert result.returncode != 0, output(result)
    assert "OTHER_MISSION_STATUS_CHANGED" in collapse(output(result)), output(result)
    assert _other_tree(route) == other_before
