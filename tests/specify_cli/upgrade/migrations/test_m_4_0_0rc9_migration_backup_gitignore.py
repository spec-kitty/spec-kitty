"""``.kittify/.migration-backup/`` is gitignored by init and by upgrade (R-3)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from specify_cli.state.contract import get_runtime_gitignore_entries
from specify_cli.upgrade.migrations.m_4_0_0rc9_migration_backup_gitignore_backfill import (
    MigrationBackupGitignoreBackfillMigration,
)

pytestmark = [pytest.mark.git_repo]

_ENTRY = ".kittify/.migration-backup/"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "T")
    (tmp_path / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")
    backup = tmp_path / ".kittify" / ".migration-backup" / "agent-skills"
    backup.mkdir(parents=True)
    (backup / "SKILL.md").write_text("old\n", encoding="utf-8")
    return tmp_path


def _ignored(repo: Path) -> bool:
    return subprocess.run(["git", "check-ignore", "-q", ".kittify/.migration-backup/agent-skills/SKILL.md"], cwd=repo, check=False).returncode == 0


def test_init_emits_the_entry() -> None:
    assert _ENTRY in get_runtime_gitignore_entries()


def test_backfill_ignores_the_backup_root_and_reruns_as_no_op(repo: Path) -> None:
    migration = MigrationBackupGitignoreBackfillMigration()
    assert not _ignored(repo)
    assert migration.detect(repo)

    result = migration.apply(repo)

    assert result.success, result.errors
    assert _ignored(repo)
    assert not migration.detect(repo)
    text = (repo / ".gitignore").read_text(encoding="utf-8")
    assert migration.apply(repo).success
    assert (repo / ".gitignore").read_text(encoding="utf-8") == text, "a second run writes nothing"


def test_dry_run_writes_nothing(repo: Path) -> None:
    before = (repo / ".gitignore").read_bytes()

    result = MigrationBackupGitignoreBackfillMigration().apply(repo, dry_run=True)

    assert result.success and result.changes_made == [f"Would add {_ENTRY} to .gitignore"]
    assert (repo / ".gitignore").read_bytes() == before


def test_a_later_negation_is_overridden(repo: Path) -> None:
    (repo / ".gitignore").write_text(f"{_ENTRY}\n!.kittify/.migration-backup/agent-skills/\n", encoding="utf-8")
    migration = MigrationBackupGitignoreBackfillMigration()
    assert migration.detect(repo)

    assert migration.apply(repo).success

    assert _ignored(repo)


def test_committed_backups_get_the_line_and_an_untrack_warning(repo: Path) -> None:
    """An earlier commit swept backups in: the line still lands, and the warning names the remedy."""
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "backup swept in")
    migration = MigrationBackupGitignoreBackfillMigration()
    assert migration.can_apply(repo) == (True, "")

    result = migration.apply(repo)

    assert result.success, result.errors
    assert _ENTRY in (repo / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert any("git rm -r --cached -- .kittify/.migration-backup" in warning for warning in result.warnings)
    assert migration.detect(repo), "tracked backups keep the migration (and its warning) pending until they are untracked"
    _git(repo, "rm", "-r", "-q", "--cached", "--", ".kittify/.migration-backup")
    assert not migration.detect(repo)


def test_outside_a_git_repository_the_line_is_written(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("", encoding="utf-8")
    migration = MigrationBackupGitignoreBackfillMigration()

    assert migration.apply(tmp_path).success

    assert _ENTRY in (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert not migration.detect(tmp_path)
