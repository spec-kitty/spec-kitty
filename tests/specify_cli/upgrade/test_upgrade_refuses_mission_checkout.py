"""``spec-kitty upgrade`` runs only in the repository root checkout, off Mission branches (R-3).

An upgrade commits its migration churn onto the branch it runs on. On a
Mission, lane or coordination branch that commit is Mission content nobody
reviewed: ``consolidate`` then refuses the lane (``LANE_MOVED_AFTER_APPROVAL``)
or the work package needs a re-review. #5457 already keeps upgrade out of the
Mission worktrees it visits; this pins the same rule for the checkout upgrade
runs in.

Scenario: a project a real ``init`` wrote, turned into one the previous release
(4.0.0rc8) left behind (rc9 migrations unrecorded, metadata stamped rc8), then
upgraded:

* on a Mission branch in the repository root checkout: refused, nothing written;
* from a worktree under ``.worktrees/`` (a lane branch, or any other branch):
  refused, nothing written;
* on the primary branch in the repository root checkout: applies the rc9
  migrations, and a second run is a no-op.
"""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import typer
import yaml
from rich.console import Console
from typer import Typer
from typer.testing import CliRunner

from specify_cli.cli.commands import init as init_module
from specify_cli.cli.commands.init import register_init_command
from specify_cli.cli.commands.upgrade import upgrade
from specify_cli.template.manager import TemplateCopyResult

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_BUILT_IN = Path(__file__).resolve().parents[3] / "packs" / "built-in"
_PREVIOUS = "4.0.0rc8"
_MISSION_BRANCH = "kitty/mission-demo-01KZZZZZ"
_LANE_BRANCH = f"{_MISSION_BRANCH}-lane-a"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _fake_copy_package(project_path: Path) -> TemplateCopyResult:
    kittify = project_path / ".kittify"
    kittify.mkdir(parents=True, exist_ok=True)
    return TemplateCopyResult(kittify / "templates" / "command-templates", templates_created=True)


@pytest.fixture()
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A committed project as the previous release left it, on ``main``."""
    packs_root = tmp_path / "packs-root"
    shutil.copytree(_BUILT_IN, packs_root / "built-in")
    monkeypatch.setenv("SPEC_KITTY_PACKS_ROOT", str(packs_root))
    monkeypatch.setattr(init_module, "get_local_repo_root", lambda override_path=None: None)
    monkeypatch.setattr(init_module, "copy_specify_base_from_package", _fake_copy_package)
    app = Typer()
    register_init_command(
        app,
        console=Console(file=io.StringIO(), force_terminal=False),
        show_banner=lambda: None,
        activate_mission=lambda proj, mtype, mdisplay, _con: mdisplay,
        ensure_executable_scripts=lambda path, tracker=None: None,
    )
    with contextlib.chdir(tmp_path):
        result = CliRunner().invoke(app, ["init", "proj", "--ai", "claude", "--non-interactive"], catch_exceptions=True)
    assert result.exit_code == 0, result.output
    root = tmp_path / "proj"
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "T")
    _rewind_to_previous_release(root)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "project as 4.0.0rc8 left it")
    return root


def _rewind_to_previous_release(root: Path) -> None:
    """Unrecord the rc9 migrations and stamp the previous release."""
    tracked = root / ".kittify" / "migration-ledger.jsonl"
    kept = [line for line in tracked.read_text(encoding="utf-8").splitlines() if not json.loads(line)["id"].startswith("4.0.0rc9")]
    tracked.write_text("\n".join(kept) + "\n", encoding="utf-8")
    metadata_path = root / ".kittify" / "metadata.yaml"
    metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))
    metadata["spec_kitty"]["version"] = _PREVIOUS
    metadata_path.write_text(yaml.safe_dump(metadata, sort_keys=False), encoding="utf-8")


def _upgrade(cwd: Path) -> Any:
    app = typer.Typer(add_completion=False)
    app.command()(upgrade)
    with contextlib.chdir(cwd):
        return CliRunner().invoke(app, ["--yes"], catch_exceptions=False)


def _snapshot(checkout: Path) -> tuple[str, str]:
    """HEAD and the working-tree status, ignored files included."""
    return _git(checkout, "rev-parse", "HEAD"), _git(checkout, "status", "--porcelain", "--ignored", "--untracked-files=all")


def _recorded_version(checkout: Path) -> str:
    return str(yaml.safe_load((checkout / ".kittify" / "metadata.yaml").read_text(encoding="utf-8"))["spec_kitty"]["version"])


def _assert_refused(result: Any, *, primary: str = "main") -> None:
    assert result.exit_code == 1, result.output
    output = " ".join(result.output.split())
    assert f"git switch {primary}" in output
    assert "repository root checkout" in output


def test_upgrade_on_a_mission_branch_in_the_root_checkout_is_refused(project: Path) -> None:
    _git(project, "switch", "-q", "-c", _MISSION_BRANCH)
    before = _snapshot(project)

    result = _upgrade(project)

    _assert_refused(result)
    assert _MISSION_BRANCH in " ".join(result.output.split())
    assert _snapshot(project) == before, "a refused upgrade writes and commits nothing"
    assert _recorded_version(project) == _PREVIOUS


@pytest.mark.parametrize("branch", [_LANE_BRANCH, "wip/operator-scratch"])
def test_upgrade_from_inside_dot_worktrees_is_refused(project: Path, branch: str) -> None:
    worktree = project / ".worktrees" / "demo-lane-a"
    _git(project, "worktree", "add", "-q", "-b", branch, str(worktree))
    root_before = _snapshot(project)
    worktree_before = _snapshot(worktree)

    result = _upgrade(worktree)

    _assert_refused(result)
    assert _snapshot(worktree) == worktree_before
    assert _snapshot(project) == root_before
    assert _recorded_version(worktree) == _PREVIOUS


def test_upgrade_on_the_primary_branch_applies_then_is_a_no_op(project: Path) -> None:
    head = _git(project, "rev-parse", "HEAD")

    first = _upgrade(project)

    assert first.exit_code == 0, first.output
    assert _git(project, "branch", "--show-current") == "main"
    assert _recorded_version(project) != _PREVIOUS
    rc9_ids = {json.loads(line)["id"] for line in (project / ".kittify" / "migration-ledger.jsonl").read_text(encoding="utf-8").splitlines()}
    assert any(migration_id.startswith("4.0.0rc9") for migration_id in rc9_ids), "the rc9 migrations ran"
    assert _git(project, "rev-parse", "HEAD") != head or _git(project, "status", "--porcelain"), "the first run changed something"
    after_first = _snapshot(project)

    second = _upgrade(project)

    assert second.exit_code == 0, second.output
    assert _snapshot(project) == after_first, "a second upgrade writes and commits nothing"


def test_upgrade_on_the_primary_branch_ignores_a_mission_worktree_beside_it(project: Path) -> None:
    """The root-checkout rule does not widen: a Mission worktree beside it is still only skipped (#5457)."""
    worktree = project / ".worktrees" / "demo-lane-a"
    _git(project, "worktree", "add", "-q", "-b", _LANE_BRANCH, str(worktree))
    lane_before = _snapshot(worktree)

    result = _upgrade(project)

    assert result.exit_code == 0, result.output
    assert _snapshot(worktree) == lane_before
