"""Tests for the standalone git helpers in ``specify_cli.core.vcs.git``."""

import subprocess
from pathlib import Path

import pytest

from specify_cli.core.vcs.git import git_get_reflog

pytestmark = [pytest.mark.git_repo]


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    """Create a minimal git repository for testing."""
    subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=tmp_path, capture_output=True)

    (tmp_path / "README.md").write_text("# Test Repo\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=tmp_path, capture_output=True)

    return tmp_path


def test_git_get_reflog(git_repo: Path) -> None:
    """git_get_reflog should return reflog entries."""
    for i in range(3):
        (git_repo / f"ref{i}.txt").write_text(f"content {i}")
        subprocess.run(["git", "add", "."], cwd=git_repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", f"Reflog commit {i}"], cwd=git_repo, capture_output=True)

    operations = git_get_reflog(git_repo, limit=10)

    assert len(operations) >= 3
    assert any("commit" in op.description.lower() for op in operations)
