"""#5744: the move-task lane gate's remedy must lose nothing.

The gate refuses ``kitty-specs/`` content committed on a lane branch. Its remedy
used to restore every named file from the lane's merge-base with the planning
branch, which deleted a file the lane created (the reporter's per-WP
``implementation-notes.md`` evidence) and reverted a lane edit.

Operator ruling 2026-12-13: a lane's ``kitty-specs/`` writes belong on the
Mission's lane artifact home, the coordination branch when there is one, else
the topic branch / primary checkout. The remedy now carries each file there; only
a file the lane deleted is restored, which brings it back.

The test builds the scenario in a real repository, runs every printed command
verbatim, and checks that each byte the lane wrote survives and that the gate
then passes.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from specify_cli.cli.commands.agent import tasks_parsing_validation as tpv
from specify_cli.cli.commands.agent.tasks_shared import _list_wp_branch_mission_specs_changes
from specify_cli.lanes.lane_specs_hygiene import LaneArtifactHome

pytestmark = [pytest.mark.git_repo, pytest.mark.integration]

NOTES = "kitty-specs/demo/tasks/WP04-impl/implementation-notes.md"
PLAN = "kitty-specs/demo/plan.md"
GONE = "kitty-specs/demo/research.md"


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return result.stdout.strip()


def _write(repo: Path, rel: str, content: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def scenario(tmp_path: Path) -> tuple[Path, Path]:
    """A lane that created a notes file, edited the plan and deleted a research file."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "planning")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "commit.gpgsign", "false")
    _write(repo, PLAN, "# plan\n\nintro\n\n\n\n\nend\n")
    _write(repo, GONE, "# research\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "kitty/mission-demo-lane-a")
    _write(repo, NOTES, "validation results and reviewer findings\n")
    _write(repo, PLAN, "# plan\n\nintro\n\n\n\n\nend\nlane edit\n")
    (repo / GONE).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "lane work with evidence")
    home_checkout = tmp_path / "planning-checkout"
    _git(repo, "worktree", "add", "-q", str(home_checkout), "planning")
    return repo, home_checkout


def _gate(repo: Path, home_checkout: Path, monkeypatch: pytest.MonkeyPatch) -> list[str] | None:
    monkeypatch.setattr(
        tpv,
        "resolve_lane_artifact_home",
        lambda _root, _slug: LaneArtifactHome(branch="planning", checkout=home_checkout, is_coordination=False, planning="planning"),
    )
    monkeypatch.setattr(tpv, "_resolve_planning_branch_for_lane_guard", lambda *_a, **_k: "planning")
    return tpv._check_kitty_specs_contamination(
        worktree_path=repo,
        check_branch="planning",
        feature_dir=repo / "kitty-specs/demo",
        wp_id="WP04",
        target_lane="for_review",
        list_wp_branch_specs_changes_for_guard=lambda **kw: _list_wp_branch_mission_specs_changes(**kw),
        repo_root=repo,
        mission_slug="demo",
    )


def _run_printed_commands(guidance: list[str], start: Path) -> None:
    """Paste every command line of the refusal into a shell, in order, as an operator would."""
    env = {**os.environ, "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"}
    cwd = start
    for line in (raw.strip() for raw in guidance):
        if line.startswith("cd "):
            cwd = Path(shlex.split(line)[1])
        elif line.startswith(("mkdir ", "git ", "spec-kitty ")):
            subprocess.run(line, cwd=cwd, shell=True, check=True, capture_output=True, text=True, env=env)


def test_following_the_remedy_keeps_every_lane_byte_and_then_passes(scenario: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    repo, home_checkout = scenario
    guidance = _gate(repo, home_checkout, monkeypatch)
    assert guidance is not None
    assert {NOTES, PLAN, GONE} <= {line.strip() for line in guidance}

    _run_printed_commands(guidance, repo)

    # The lane's own writes are on the artifact home, byte for byte (nothing lost).
    assert _git(repo, "show", f"planning:{NOTES}") == "validation results and reviewer findings"
    assert _git(repo, "show", f"planning:{PLAN}") == "# plan\n\nintro\n\n\n\n\nend\nlane edit"
    # The lane copies were not deleted; the file the lane deleted is back.
    assert (repo / NOTES).read_text(encoding="utf-8") == "validation results and reviewer findings\n"
    assert (repo / GONE).read_text(encoding="utf-8") == "# research\n"
    # The unchanged move-task now passes.
    assert _gate(repo, home_checkout, monkeypatch) is None


def test_a_copy_already_on_the_artifact_home_is_not_counted(scenario: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    repo, home_checkout = scenario
    _write(home_checkout, NOTES, "validation results and reviewer findings\n")
    _git(home_checkout, "add", "-A")
    _git(home_checkout, "commit", "-q", "-m", "carry notes")

    guidance = _gate(repo, home_checkout, monkeypatch)

    assert guidance is not None
    named = {line.strip() for line in guidance}
    assert NOTES not in named, "a file already carried to the home is preserved and not refused"
    assert {PLAN, GONE} <= named


def test_the_remedy_never_restores_a_file_the_lane_holds(scenario: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """The former remedy restored the notes file from the merge-base, which deleted it."""
    repo, home_checkout = scenario
    guidance = _gate(repo, home_checkout, monkeypatch)
    assert guidance is not None
    restores = [line for line in guidance if line.strip().startswith("git restore")]
    assert restores, "the lane's deletion is brought back by a restore"
    assert all(NOTES not in line and PLAN not in line for line in restores)


def test_a_newer_edit_on_the_home_survives_carrying_the_lane_change(scenario: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """The carry is a three-way apply: the home's own later edit to the file is kept."""
    repo, home_checkout = scenario
    _write(home_checkout, PLAN, "# plan\n\nintro amended on the home\n\n\n\n\nend\n")
    _git(home_checkout, "commit", "-qam", "home amends the plan")

    guidance = _gate(repo, home_checkout, monkeypatch)
    assert guidance is not None
    _run_printed_commands(guidance, repo)

    assert _git(repo, "show", f"planning:{PLAN}") == "# plan\n\nintro amended on the home\n\n\n\n\nend\nlane edit"
    assert _git(repo, "show", f"planning:{NOTES}") == "validation results and reviewer findings"
