"""#8097 (c): a killed run's ``kitty-merge-*`` scratch worktree is handled without losing anything.

Real repositories, real ``git worktree``s. A scratch whose lock no live process holds is a killed
run's: a clean one goes (its commit kept on a ref first when no ref reaches it); one with any
uncommitted state stays, named with the commands that inspect and remove it; a live one (its lock
held) is never touched. Printed commands are run as printed.
"""

from __future__ import annotations

import re
import shlex
import subprocess
import tempfile
from pathlib import Path

import pytest

from specify_cli.consolidation.workspace import held_merge_scratch, prune_dead_merge_scratch

pytestmark = [pytest.mark.git_repo]


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "T"), ("commit.gpgsign", "false")):
        _git(root, "config", key, value)
    (root / "a.txt").write_text("a\n", encoding="utf-8")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-qm", "base")
    return root


def _dead_scratch(repo: Path) -> Path:
    """A scratch worktree like the one a killed run leaves: detached, registered, no live lock."""
    path = Path(tempfile.mkdtemp(prefix="kitty-merge-"))
    _git(repo, "worktree", "add", "-q", "--detach", str(path), "main")
    return path


def _registered(repo: Path, path: Path) -> bool:
    return str(path.resolve()) in _git(repo, "worktree", "list", "--porcelain")


def test_a_clean_scratch_whose_commit_a_branch_holds_is_removed(repo: Path) -> None:
    scratch = _dead_scratch(repo)
    lines = prune_dead_merge_scratch(repo)
    assert not _registered(repo, scratch) and not scratch.exists()
    assert not any("Kept commit" in line for line in lines), lines


def test_a_clean_scratch_holding_the_only_copy_of_a_commit_keeps_it_with_a_restore_that_runs(repo: Path) -> None:
    scratch = _dead_scratch(repo)
    (scratch / "a.txt").write_text("squashed\n", encoding="utf-8")
    _git(scratch, "commit", "-qam", "the killed run's squash")
    only_copy = _git(scratch, "rev-parse", "HEAD")

    lines = prune_dead_merge_scratch(repo)

    assert not _registered(repo, scratch)
    restore = next(re.search(r"restore it with `(git branch \S+ \S+)`", line) for line in lines if "restore it with" in line)
    assert restore is not None, lines
    subprocess.run(shlex.split(restore.group(1)), cwd=repo, check=True, capture_output=True)
    assert _git(repo, "rev-parse", shlex.split(restore.group(1))[2]) == only_copy


@pytest.mark.parametrize("kind", ["staged", "modified", "untracked"])
def test_a_scratch_with_uncommitted_state_is_kept_and_its_printed_remedy_runs(repo: Path, kind: str) -> None:
    scratch = _dead_scratch(repo)
    if kind == "untracked":
        (scratch / "new.txt").write_text("half-merged\n", encoding="utf-8")
    else:
        (scratch / "a.txt").write_text("half-merged\n", encoding="utf-8")
        if kind == "staged":
            _git(scratch, "add", "a.txt")

    lines = prune_dead_merge_scratch(repo)

    assert _registered(repo, scratch) and scratch.exists(), "uncommitted state is never removed for the operator"
    (line,) = [line for line in lines if str(scratch) in line]
    commands = re.findall(r"`([^`]+)`", line)
    assert commands == [f"git -C {scratch} status", f"git worktree remove --force {scratch}"], line
    for command in commands:
        subprocess.run(shlex.split(command), cwd=repo, check=True, capture_output=True)
    assert not _registered(repo, scratch)


def test_a_live_runs_scratch_is_never_touched(repo: Path) -> None:
    with held_merge_scratch() as live:
        _git(repo, "worktree", "add", "-q", "--detach", str(live), "main")
        lines = prune_dead_merge_scratch(repo)
        assert _registered(repo, live) and live.exists()
        assert lines == []
        _git(repo, "worktree", "remove", "--force", str(live))
