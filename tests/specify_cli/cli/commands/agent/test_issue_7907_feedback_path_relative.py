"""#7907: a review rejection commits a repository-relative ``feedback_path``, never this machine's path.

``review_result.feedback_path`` lands in the committed ``status.events.jsonl`` and
``status.json``. It used to be the absolute path of the review-cycle artifact in the
coordination worktree (``<home>/.../.worktrees/<mission>-coord/kitty-specs/...``), which
means nothing on another clone. This test drives a real rejection and a later approval
through the CLI and reads what was committed on the coordination branch.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from specify_cli import app as root_app
from tests.specify_cli.cli.commands.agent.test_issue_4905_coord_staging import (
    _build_two_lane_coord_mission,
    _commit_wp01_implementation,
    _run_implement,
    runner,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

REVIEWER = "reviewer-renata"


def _cli(*args: str) -> str:
    result = runner.invoke(root_app, list(args))
    assert result.exit_code == 0, result.output
    return result.output


def _committed(repo_root: Path, ref: str, path: str) -> str:
    return subprocess.run(["git", "show", f"{ref}:{path}"], cwd=repo_root, check=True, capture_output=True, text=True).stdout


def _review(mission: str) -> Path:
    output = _cli("agent", "action", "review", "WP01", "--mission", mission, "--agent", REVIEWER)
    match = re.search(r"--review-feedback-file (\S+)", output)
    assert match is not None, output
    return Path(match.group(1))


def test_rejection_commits_a_repository_relative_feedback_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo_root, mission, coord_branch = _build_two_lane_coord_mission(tmp_path, monkeypatch, mission_slug="feedback-path-7907")
    assert _run_implement(mission, "WP01").exit_code == 0
    _commit_wp01_implementation(repo_root, mission)
    _cli("agent", "tasks", "move-task", "WP01", "--to", "for_review", "--mission", mission)

    feedback = _review(mission)
    feedback.write_text("**Issue**: rework the value.\n", encoding="utf-8")
    _cli("agent", "tasks", "move-task", "WP01", "--to", "planned", "--review-feedback-file", str(feedback), "--mission", mission, "--agent", REVIEWER)

    events_path = f"kitty-specs/{mission}/status.events.jsonl"
    events = _committed(repo_root, coord_branch, events_path)
    recorded = [json.loads(line)["review_result"]["feedback_path"] for line in events.splitlines() if '"feedback_path"' in line]
    assert recorded == [f"kitty-specs/{mission}/tasks/WP01/review-cycle-1.md"], events
    # The recorded path names the artifact the rejection committed.
    assert "rework the value" in _committed(repo_root, coord_branch, recorded[0])
    assert str(tmp_path) not in events

    # The approval that follows reads the recorded verdict back and still works.
    assert _run_implement(mission, "WP01").exit_code == 0
    _cli("agent", "tasks", "move-task", "WP01", "--to", "for_review", "--mission", mission)
    _review(mission)
    _cli(
        "agent",
        "issue-verdict",
        "--mission",
        mission,
        "--issue",
        "#4905",
        "--verdict",
        "in-mission",
        "--actor",
        REVIEWER,
        "--wp",
        "WP01",
        "--evidence-ref",
        "tests/test_value.py",
    )
    _cli("agent", "tasks", "move-task", "WP01", "--to", "approved", "--mission", mission, "--agent", REVIEWER)

    for committed in (events_path, f"kitty-specs/{mission}/status.json"):
        assert str(tmp_path) not in _committed(repo_root, coord_branch, committed), committed
