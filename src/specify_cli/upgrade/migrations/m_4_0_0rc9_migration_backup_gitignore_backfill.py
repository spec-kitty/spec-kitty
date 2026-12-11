"""Migration: backfill ``.kittify/.migration-backup/`` gitignore coverage (R-3).

Spec Kitty writes local backups under ``.kittify/.migration-backup/`` (the
schema migration's copies of ``.kittify/``, ``kitty-specs/`` and
``.gitignore``; the agent-skills installer's replaced files). Only the legacy
schema-migration path ever added an ignore line for it, so most projects never
had one: the backups show as untracked dirt, and a commit of upgrade churn can
sweep them in.

Fresh ``init`` now emits the entry through the ``migration_backup``
state-contract surface (``get_runtime_gitignore_entries()``); this migration
heals existing projects. As in the earlier ``.worktrees/`` backfill (#3689), the
entry is hardcoded so the migration's behaviour stays frozen.

Unlike that backfill, backups an earlier run already committed do not fail the
migration: the line is still added (it protects every later backup) and a
warning names the ``git rm -r --cached`` command that untracks the rest.
"""

from __future__ import annotations

from pathlib import Path

from kernel.git import GitCommandError, tracked_paths
from specify_cli.gitignore_manager import (
    GitignoreManager,
    GitignorePathError,
    is_gitignore_root_effectively_ignored,
    read_ignore_file_text,
)

from ..registry import MigrationRegistry
from .base import BaseMigration, MigrationResult

_ROOT = ".kittify/.migration-backup"
_ENTRY = f"{_ROOT}/"
_PROBE = f"{_ROOT}/.spec-kitty-ignore-probe"
_EQUIVALENT_ENTRIES: frozenset[str] = frozenset({_ROOT, _ENTRY, f"/{_ROOT}", f"/{_ENTRY}"})


def _tracked_backups(project_path: Path) -> tuple[str, ...]:
    """Backup files already committed; empty outside a git work tree."""
    if not (project_path / ".git").exists():
        return ()
    try:
        return tuple(str(path) for path in tracked_paths(project_path, pathspecs=[_ROOT], timeout=5))
    except GitCommandError as exc:
        raise GitignorePathError(f"Git could not list tracked paths under {_ROOT}: {exc}") from exc


def _entry_listed(project_path: Path) -> bool:
    content = read_ignore_file_text(project_path / ".gitignore")
    entries = [entry for line in content.splitlines() if (entry := line.rstrip()) and not entry.startswith("#")]
    positions = [index for index, entry in enumerate(entries) if entry in _EQUIVALENT_ENTRIES]
    return bool(positions) and not any(entry.startswith("!") for entry in entries[positions[-1] + 1 :])


def _needs_backfill(project_path: Path) -> bool:
    if _tracked_backups(project_path):
        # Git cannot adjudicate a root that holds tracked files; the line is what we own.
        return not _entry_listed(project_path)
    return not is_gitignore_root_effectively_ignored(
        project_path,
        root_path=_ROOT,
        equivalent_entries=_EQUIVALENT_ENTRIES,
        probe_path=_PROBE,
    )


def _tracked_warning(project_path: Path) -> list[str]:
    if not _tracked_backups(project_path):
        return []
    return [f"Files under {_ENTRY} are committed; .gitignore does not untrack them. Review, then run: git rm -r --cached -- {_ROOT}"]


@MigrationRegistry.register
class MigrationBackupGitignoreBackfillMigration(BaseMigration):
    """Ensure ``.kittify/.migration-backup/`` is gitignored."""

    migration_id = "4.0.0rc9_migration_backup_gitignore_backfill"
    description = "Backfill .kittify/.migration-backup/ gitignore coverage"
    target_version = "4.0.0rc9"

    def detect(self, project_path: Path) -> bool:
        try:
            # Committed backups need the migration for its warning even when the line is present.
            return _needs_backfill(project_path) or bool(_tracked_backups(project_path))
        except (GitignorePathError, OSError, UnicodeError):
            # Route unreadable state through can_apply() so the runner records a loud failure.
            return True

    def can_apply(self, project_path: Path) -> tuple[bool, str]:
        if not project_path.exists():
            return False, f"Project path does not exist: {project_path}"
        try:
            _needs_backfill(project_path)
        except (GitignorePathError, OSError, UnicodeError) as exc:
            return False, str(exc)
        return True, ""

    def apply(self, project_path: Path, dry_run: bool = False) -> MigrationResult:
        try:
            missing = _needs_backfill(project_path)
            warnings = _tracked_warning(project_path)
        except (GitignorePathError, OSError, UnicodeError) as exc:
            return MigrationResult(success=False, errors=[str(exc)])

        if dry_run:
            changes = [f"Would add {_ENTRY} to .gitignore"] if missing else []
            return MigrationResult(success=True, changes_made=changes, warnings=warnings)
        if not missing:
            return MigrationResult(success=True, changes_made=["gitignore entry already present"], warnings=warnings)

        try:
            # Force-append: an earlier rule neutralised by a later negation is reasserted at EOF.
            GitignoreManager(project_path).ensure_entries([_ENTRY], force_append=True)
            if _needs_backfill(project_path):
                return MigrationResult(success=False, errors=[f"{_ENTRY} is still not effectively gitignored after backfill"])
        except (GitignorePathError, OSError, UnicodeError) as exc:
            return MigrationResult(success=False, errors=[str(exc)])
        return MigrationResult(success=True, changes_made=[f"Added gitignore entry: {_ENTRY}"], warnings=warnings)
