"""#7876: the ``for_review`` auto-commit stages owned files only, and nothing when ownership is unknown.

These drive the REAL ``_mt_commit_lane_deliverables`` on a real git lane checkout, with the
workspace resolution stubbed, and then the REAL uncommitted-changes guard on what it left:

* when every dirty file is owned, all of them are committed;
* when any dirty file is outside ``owned_files``, NOTHING is committed (the guard will refuse, and
  a refused move leaves HEAD, index and working tree unchanged), and every such file is named;
* nothing is ever deleted, a file the pre-review test run created included;
* a work package whose ownership cannot be read, or is empty, commits nothing (fail-safe,
  dispatcher decision on #7876) and names every dirty path with the reason;
* the guard refuses on what was left, with the three ways out, and keeps the generic
  "commit your work" recipe only for dirt the auto-commit did not judge.

The CLI-level journey is ``test_for_review_autocommit_owned_only_7876.py``.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from specify_cli.cli.commands.agent.tasks_move_task import _MoveTaskState
from specify_cli.cli.commands.agent.tasks_parsing_validation import LaneFilesLeftUncommitted
from specify_cli.task_utils.support import WorkPackage
from tests._support.wp_ownership import work_package_owning

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_MISSION_SLUG = "mt-7876-01M9T000"
_LANE_BRANCH = "kitty/mission-mt-7876-lane-a"
_OWNED = "src/owned/real.py"
_SCRATCH = ".wp-scratch/notes.txt"
_SHARED = "src/shared.py"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _lane(tmp_path: Path) -> Path:
    """A lane checkout with a committed shared file, then an owned new file, a scratch file and a shared edit."""
    repo = tmp_path / "lane"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", _LANE_BRANCH)
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "commit.gpgsign", "false")
    _git(repo, "config", "core.hooksPath", str(tmp_path / "no-hooks"))
    (repo / "src").mkdir()
    (repo / _SHARED).write_text("A = 1\n", encoding="utf-8")
    _git(repo, "add", _SHARED)
    _git(repo, "commit", "-q", "-m", "seed")
    (repo / "src" / "owned").mkdir()
    (repo / _OWNED).write_text("X = 1\n", encoding="utf-8")
    (repo / ".wp-scratch").mkdir()
    (repo / _SCRATCH).write_text("scratch\n", encoding="utf-8")
    (repo / _SHARED).write_text("A = 2\n", encoding="utf-8")
    return repo


def _collect(repo: Path, monkeypatch: pytest.MonkeyPatch, wp: WorkPackage | None, *, gate_dirtied: tuple[str, ...] = ()) -> _MoveTaskState:
    """Run the real collector for a work package *wp*; return the move state."""
    from specify_cli.cli.commands.agent import tasks as _tasks
    from specify_cli.cli.commands.agent.tasks_move_task import _mt_commit_lane_deliverables
    from specify_cli.workspace.context import ResolvedWorkspace

    resolved = ResolvedWorkspace(
        mission_slug=_MISSION_SLUG,
        wp_id="WP01",
        execution_mode="worktree",
        mode_source="test",
        resolution_kind="lane_workspace",
        workspace_name=f"{_MISSION_SLUG}-lane-a",
        worktree_path=repo,
        branch_name=_LANE_BRANCH,
        lane_id="lane-a",
        lane_wp_ids=["WP01"],
    )
    monkeypatch.setattr(_tasks, "resolve_workspace_for_wp", lambda *a, **k: resolved)
    st = _MoveTaskState(
        task_id="WP01",
        to="for_review",
        mission=_MISSION_SLUG,
        agent=None,
        assignee=None,
        shell_pid=None,
        note=None,
        review_feedback_file=None,
        approval_ref=None,
        reviewer=None,
        self_review_fallback=False,
        intended_reviewer=None,
        reviewer_failure_reason=None,
        done_override_reason=None,
        force=False,
        tracker_ref=None,
        skip_review_artifact_check=False,
        auto_commit=True,
        json_output=False,
    )
    st.main_repo_root = repo
    st.mission_slug = _MISSION_SLUG
    st.wp = wp
    # What the pre-review gate records: the paths that became dirty while its test run ran.
    st.gate_byproducts = {rel: repo / rel for rel in gate_dirtied}
    _mt_commit_lane_deliverables(st)
    return st


def _guard(repo: Path, left_out: LaneFilesLeftUncommitted | None) -> list[str] | None:
    from specify_cli.cli.commands.agent.tasks_parsing_validation import _check_uncommitted_worktree_changes
    from specify_cli.cli.commands.agent.tasks_shared import _filter_runtime_state_paths

    return _check_uncommitted_worktree_changes(
        worktree_path=repo, wp_id="WP01", target_lane="for_review", filter_runtime_state_paths=_filter_runtime_state_paths, left_out=left_out
    )


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD").strip()


def _index(repo: Path) -> str:
    return _git(repo, "ls-files", "--stage")


def test_everything_owned_is_committed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _lane(tmp_path)
    (repo / _SCRATCH).unlink()

    st = _collect(repo, monkeypatch, work_package_owning(tmp_path / "tasks", "WP01", "src/**"))

    assert set(_git(repo, "show", "--name-only", "--pretty=format:", "HEAD").split()) == {_OWNED, _SHARED}
    assert _OWNED in capsys.readouterr().out
    assert st.lane_files_left is None
    assert _guard(repo, st.lane_files_left) is None


def test_an_unowned_file_commits_nothing_and_refuses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _lane(tmp_path)
    head_before, index_before = _head(repo), _index(repo)

    wp = work_package_owning(tmp_path / "tasks", "WP01", "src/owned/**")
    st = _collect(repo, monkeypatch, wp)
    note = capsys.readouterr().out

    assert _head(repo) == head_before and _index(repo) == index_before, "a move that will be refused commits nothing"
    assert "committed nothing" in note, note
    assert (repo / _OWNED).exists() and (repo / _SCRATCH).read_text(encoding="utf-8") == "scratch\n" and (repo / _SHARED).read_text(encoding="utf-8") == "A = 2\n"
    assert st.lane_files_left is not None and st.lane_files_left.paths == (_SCRATCH, _SHARED)
    assert "src/owned/**" in st.lane_files_left.reason

    guidance = "\n".join(_guard(repo, st.lane_files_left) or [])
    assert _SCRATCH in guidance and _SHARED in guidance, guidance
    assert "git checkout -- <path>" in guidance and "spec-kitty safe-commit" in guidance, guidance
    assert f"--to-branch {_LANE_BRANCH}" in guidance, guidance
    assert f"`owned_files` frontmatter list of {wp.path}" in guidance, guidance
    ignore_line = next(line for line in guidance.splitlines() if "safe-commit .gitignore" in line)
    assert _SCRATCH not in ignore_line and _SHARED not in ignore_line, "the .gitignore recipe commits .gitignore alone, never the ignored file"
    assert "Commit your work first" in guidance, "the owned file is still dirty, so the generic recipe stays"


def test_rename_of_an_owned_file_to_an_unowned_path_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Committing only the owned (old) side would land a bare deletion on a refused move."""
    repo = _lane(tmp_path)
    (repo / _SCRATCH).unlink()
    _git(repo, "checkout", "--", _SHARED)
    _git(repo, "add", _OWNED)
    _git(repo, "commit", "-q", "-m", "owned file")
    _git(repo, "mv", _OWNED, "src/moved.py")
    head_before, index_before = _head(repo), _index(repo)

    st = _collect(repo, monkeypatch, work_package_owning(tmp_path / "tasks", "WP01", "src/owned/**"))

    assert _head(repo) == head_before, "the lane HEAD did not move"
    assert _index(repo) == index_before, "the index is unchanged"
    assert (repo / "src/moved.py").read_text(encoding="utf-8") == "X = 1\n" and not (repo / _OWNED).exists()
    assert st.lane_files_left is not None and "src/moved.py" in st.lane_files_left.paths
    assert _guard(repo, st.lane_files_left) is not None, "the move is refused"


def test_dirt_the_auto_commit_never_judged_keeps_the_generic_recipe(tmp_path: Path) -> None:
    repo = _lane(tmp_path)
    left_out = LaneFilesLeftUncommitted(wp_id="WP01", paths=(_SCRATCH,), reason="Outside owned_files.")

    guidance = "\n".join(_guard(repo, left_out) or [])

    assert _SCRATCH in guidance and "Commit your work first" in guidance, guidance


def _no_task_file(tmp_path: Path) -> WorkPackage | None:
    return None


def _empty_ownership(tmp_path: Path) -> WorkPackage:
    return work_package_owning(tmp_path / "tasks", "WP01")


def _unreadable(tmp_path: Path) -> WorkPackage:
    wp = work_package_owning(tmp_path / "tasks", "WP01", "src/owned/**")
    wp.path.write_text("---\nowned_files: [unterminated\n---\n", encoding="utf-8")
    return wp


@pytest.mark.parametrize(
    ("make_wp", "reason_part"),
    [
        (_no_task_file, "has no work package file"),
        (_empty_ownership, "declares no owned_files"),
        (_unreadable, "could not be read"),
    ],
    ids=["no-task-file", "empty-owned-files", "unreadable-task-file"],
)
def test_unknown_ownership_commits_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    make_wp: Callable[[Path], WorkPackage | None],
    reason_part: str,
) -> None:
    repo = _lane(tmp_path)
    head_before = _head(repo)

    st = _collect(repo, monkeypatch, make_wp(tmp_path))
    note = capsys.readouterr().out

    assert _head(repo) == head_before, "with ownership unknown, the auto-commit stages nothing"
    assert st.lane_files_left is not None and set(st.lane_files_left.paths) == {_OWNED, _SCRATCH, _SHARED}
    assert reason_part in st.lane_files_left.reason and reason_part in note, (st.lane_files_left.reason, note)
    assert (repo / _OWNED).exists() and (repo / _SCRATCH).exists(), "nothing is deleted"
    assert _guard(repo, st.lane_files_left) is not None, "the move is refused"


_OTHER_SPECS = "kitty-specs/other-01M9AAAA/research/evidence-log.csv"


def test_another_missions_specs_file_is_named_with_its_real_way_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Another Mission's ``kitty-specs/`` edit is not this Mission's to commit anywhere.

    The remedy used to send it to this Mission's coordination branch and print a ``safe-commit``
    onto the lane, which the commit guard refuses for ``kitty-specs/``. The refusal now says to
    undo it here or commit it in that Mission, and following that unblocks the move.
    """
    repo = _lane(tmp_path)
    (repo / _OTHER_SPECS).parent.mkdir(parents=True)
    (repo / _OTHER_SPECS).write_text("a,b\n", encoding="utf-8")
    _git(repo, "add", _OTHER_SPECS)
    _git(repo, "commit", "-q", "-m", "another Mission's file")
    (repo / _OTHER_SPECS).write_text("a,b\r\n", encoding="utf-8")  # a line-ending-only touch, as in the report
    (repo / _SCRATCH).unlink()
    _git(repo, "checkout", "--", _SHARED)
    _git(repo, "add", _OWNED)
    _git(repo, "commit", "-q", "-m", "owned work")
    (repo / _OWNED).write_text("X = 2\n", encoding="utf-8")
    index_before = _index(repo)

    st = _collect(repo, monkeypatch, work_package_owning(tmp_path / "tasks", "WP01", "src/owned/**"))
    note = capsys.readouterr().out

    assert _git(repo, "log", "-1", "--pretty=%s").strip() == "owned work", "nothing is committed, not even the owned edit"
    assert _index(repo) == index_before
    _git(repo, "checkout", "--", _OWNED)
    assert st.lane_files_left is not None and st.lane_files_left.other_mission_specs == (_OTHER_SPECS,)
    assert "another Mission" in note and "safe-commit" not in note, note
    guidance = "\n".join(_guard(repo, st.lane_files_left) or [])
    assert _OTHER_SPECS in guidance and "another Mission" in guidance and "git checkout -- <path>" in guidance, guidance
    assert "safe-commit" not in guidance, f"no commit of another Mission's file from this lane can succeed; got:\n{guidance}"

    _git(repo, "checkout", "--", _OTHER_SPECS)

    assert _guard(repo, st.lane_files_left) is None, "following the remedy unblocks the move"


def test_a_file_created_during_the_gate_run_survives_the_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """A file that appeared while the gate ran may be the implementer's own: it is set aside, never deleted.

    A tracked file the run modified is left in place and named; it still refuses the move.
    """
    repo = _lane(tmp_path)
    (repo / _SCRATCH).unlink()
    created = "notes/written-during-gate.md"
    (repo / created).parent.mkdir(parents=True)
    (repo / created).write_text("mine\n", encoding="utf-8")
    head_before = _head(repo)

    st = _collect(repo, monkeypatch, work_package_owning(tmp_path / "tasks", "WP01", "src/owned/**"), gate_dirtied=(created, _SHARED))
    note = capsys.readouterr().out

    backups = list((repo / ".git" / "spec-kitty").rglob("written-during-gate.md"))
    assert [b.read_text(encoding="utf-8") for b in backups] == ["mine\n"], "the file survives, set aside outside the working tree"
    assert "pre-review test run created" in note and created in note, note
    assert (repo / _SHARED).read_text(encoding="utf-8") == "A = 2\n", "a tracked file the run modified keeps its content"
    assert _head(repo) == head_before, "the modified tracked file is unowned, so nothing is committed"
    assert " D " not in _git(repo, "status", "--porcelain"), "nothing is turned into a deletion"
    assert st.lane_files_left is not None and st.lane_files_left.paths == (_SHARED,), "the modified tracked file is named"
