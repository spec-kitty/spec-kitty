"""The per-project migrate has no package target and says so (core-consumes-only WP02).

Core bundles no mission assets, so ``execute_migration`` compares shared
``.kittify/`` files with the global home only. The report carries a notice
naming that, instead of the package comparison silently disappearing; a file
is removed only when it is byte-identical to its global counterpart.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.runtime import migrate
from specify_cli.runtime.migrate import NO_PACKAGE_TARGET_NOTICE, execute_migration

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_TEMPLATE = Path("templates") / "spec-template.md"


def _project(tmp_path: Path, content: str) -> Path:
    project = tmp_path / "project"
    (project / ".kittify" / _TEMPLATE).parent.mkdir(parents=True)
    (project / ".kittify" / _TEMPLATE).write_text(content, encoding="utf-8")
    return project


def _global_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str | None) -> Path:
    home = tmp_path / "global-home"
    home.mkdir()
    if content is not None:
        (home / _TEMPLATE).parent.mkdir(parents=True)
        (home / _TEMPLATE).write_text(content, encoding="utf-8")
    monkeypatch.setattr(migrate, "get_kittify_home", lambda: home)
    return home


def test_report_states_there_is_no_package_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = _project(tmp_path, "# customised\n")
    _global_home(tmp_path, monkeypatch, content=None)

    report = execute_migration(project, dry_run=True)

    assert report.notice == NO_PACKAGE_TARGET_NOTICE
    assert "no longer bundles mission assets" in report.notice
    # With nothing to compare against, the file is moved to overrides, never removed.
    assert report.removed == []
    assert [source for source, _ in report.moved] == [project / ".kittify" / _TEMPLATE]


def test_identical_global_counterpart_is_still_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Positive control: the global-home comparison still proves byte-identical files."""
    project = _project(tmp_path, "# shipped default\n")
    _global_home(tmp_path, monkeypatch, content="# shipped default\n")

    report = execute_migration(project, dry_run=True)

    assert report.notice == NO_PACKAGE_TARGET_NOTICE
    assert report.removed == [project / ".kittify" / _TEMPLATE]
    assert report.moved == []
