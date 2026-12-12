"""#6673 regression guard: lifecycle normalization never re-identifies a Mission git already holds.

A Mission's ``kitty-specs/<slug>/meta.json`` can be tracked by git but absent from the
working tree (an accidental ``rm``, a sparse/partial checkout), or tracked but unreadable.
The upgrade steps that once walked every Mission on ``spec-kitty upgrade`` (``2.0.6``,
``3.2.0a4``) were removed with the migrations below the 3.2.7 upgrade floor; the shared
lifecycle normalization they called remains, and for an unreadable tracked copy it must name
the restore command instead of a bare "skipped" (FR-003/FR-008).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_SPARSE = "sparse-mission-01REALMIS"
_SPARSE_ID = "01REALMISZZZZZZZZZZZZZZZZZ"
_LEGACY = "legacy-mission-01LEGACYM"
_CORRUPT = "corrupt-mission-01CORRUP"
_CORRUPT_META = b"{not json\n"
_WP_WITH_LANE = "---\nwork_package_id: WP01\ntitle: leftover\nlane: doing\n---\n# WP01\n"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def _meta(slug: str, mission_id: str) -> dict[str, object]:
    return {
        "mission_id": mission_id,
        "mission_slug": slug,
        "slug": slug,
        "friendly_name": slug.rsplit("-", 1)[0].replace("-", " "),
        "mission_type": "software-dev",
        "target_branch": "main",
        "created_at": "2026-01-01T00:00:00+00:00",
    }


def _commit_mission(root: Path, slug: str, meta: dict[str, object] | bytes) -> Path:
    mission_dir = root / "kitty-specs" / slug
    mission_dir.mkdir(parents=True)
    payload = meta if isinstance(meta, bytes) else (json.dumps(meta, sort_keys=True, indent=2) + "\n").encode("utf-8")
    (mission_dir / "meta.json").write_bytes(payload)
    (mission_dir / "spec.md").write_text("# spec\n", encoding="utf-8")
    return mission_dir


def _build_project(root: Path) -> dict[str, Path]:
    """Three committed Missions, one per shape; returns them by slug (meta.json deleted after the commit)."""
    root.mkdir(parents=True)
    (root / ".kittify").mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.com")
    _git(root, "config", "user.name", "Test")
    folders = {
        _SPARSE: _commit_mission(root, _SPARSE, _meta(_SPARSE, _SPARSE_ID)),
        _LEGACY: root / "kitty-specs" / _LEGACY,
        _CORRUPT: _commit_mission(root, _CORRUPT, _CORRUPT_META),
    }
    # The pre-identity control: a tracked spec.md and a legacy lane file, no meta.json anywhere in git.
    (folders[_LEGACY] / "tasks" / "doing").mkdir(parents=True)
    (folders[_LEGACY] / "spec.md").write_text("# legacy\n", encoding="utf-8")
    (folders[_LEGACY] / "tasks" / "doing" / "WP01-x.md").write_text(_WP_WITH_LANE, encoding="utf-8")
    # State a later step would rewrite, so the refusal has something to leave alone in the corrupt folder.
    (folders[_CORRUPT] / "status.json").write_text('{"work_packages": {}}\n', encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    (folders[_SPARSE] / "meta.json").unlink()
    (folders[_CORRUPT] / "meta.json").unlink()
    return folders


def test_the_lifecycle_normalization_reports_the_restore_command(tmp_path: Path) -> None:
    """FR-003/FR-005: the 3.2.0a4 walk names the file and the command instead of a bare "skipped"."""
    from specify_cli.migration.normalize_mission_lifecycle import normalize_repo

    project = tmp_path / "proj"
    _build_project(project)

    results = {result.slug: result for result in normalize_repo(project)}

    refused = results[_CORRUPT]
    notice = " ".join(refused.warnings)
    assert f"git checkout -- kitty-specs/{_CORRUPT}/meta.json" in notice
    assert "meta.json missing; mission skipped" not in notice
