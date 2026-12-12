"""Where ``spec-kitty upgrade`` may commit (R-3; operator decision 2026-12-11 on #8041).

An upgrade commits its migration churn onto the branch it runs on. The
guarantee is contribution integrity and approval evidence: the commit must not
land where no review covers it. #5457 already keeps upgrade out of the Mission
worktrees it visits; this pins the rule for the checkout upgrade runs in.

Scenario: a project a real ``init`` wrote, turned into one the previous release
(4.0.0rc8) left behind (rc9 migrations unrecorded, metadata stamped rc8), then
upgraded:

* on a branch no Mission in the checkout records: refused, nothing written;
* from a worktree under ``.worktrees/`` (a lane branch, or any other branch):
  refused, nothing written;
* on the primary branch in the repository root checkout: applies the rc9
  migrations, and a second run is a no-op;
* on a ``single_branch`` Mission branch: runs inside an open work-package
  window, else refused with the reason and a recovery consolidation accepts
  (the section below);
* on a detached HEAD: a writing run is refused, a preview runs.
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


# ---------------------------------------------------------------------------
# single_branch Missions (operator decision 2026-12-11 on #8041)
#
# A single_branch Mission runs its work packages in the repository root
# checkout, on its Mission branch. When the CLI needs a project migration, the
# compat gate blocks Mission commands there ("Run: spec-kitty upgrade"); an
# upgrade on the primary branch does not reach the Mission branch, whose
# metadata is its own. Refusing the upgrade on that branch outright therefore
# deadlocks the Mission. The guarantee is contribution integrity and approval
# evidence (ADR 2026-10-04-5, consolidation/write_branch_bound.py): an upgrade
# commit is reviewed with the work package whose window is open, so it is
# allowed then; in every other state it is refused with the actual reason and a
# recovery consolidation accepts (upgrade on the primary branch, then merge it).
# ---------------------------------------------------------------------------

_STALE_SCHEMA = 2


def _root_cli(cwd: Path, *args: str) -> Any:
    from specify_cli import app as cli_app

    with contextlib.chdir(cwd):
        return CliRunner().invoke(cli_app, list(args), catch_exceptions=False)


def _create_mission(root: Path) -> tuple[str, str]:
    """A default (single_branch) Mission: its minted branch is checked out in the root checkout."""
    created = _root_cli(
        root,
        *("agent", "mission", "create", "demo", "--mission-type", "software-dev", "--friendly-name", "Demo"),
        *("--purpose-tldr", "demo", "--purpose-context", "demo mission", "--json"),
    )
    assert created.exit_code == 0, created.output
    payload = json.loads(created.output.strip().splitlines()[-1])
    assert payload["topology"] == "single_branch"
    assert _git(root, "branch", "--show-current") == payload["mission_branch"]
    return payload["mission_slug"], payload["mission_branch"]


def _set_lanes(root: Path, slug: str, *lanes: tuple[str, str]) -> None:
    """Record each work package's lane history (``planned`` up to the named lane) and commit it."""
    from specify_cli.status.models import Lane, StatusEvent
    from specify_cli.status.store import append_events_atomic

    chain = ["planned", "claimed", "in_progress", "for_review", "in_review", "approved"]
    events: list[StatusEvent] = []
    clock = 0
    for wp_id, lane in lanes:
        previous = "genesis"
        for step in chain[: chain.index(lane) + 1]:
            clock += 1
            events.append(
                StatusEvent(
                    event_id=f"01KZ{clock:022d}",
                    mission_slug=slug,
                    wp_id=wp_id,
                    from_lane=Lane(previous),
                    to_lane=Lane(step),
                    at=f"2026-12-01T00:{clock // 60:02d}:{clock % 60:02d}+00:00",
                    actor="test",
                    force=False,
                    execution_mode="direct_repo",
                )
            )
            previous = step
    append_events_atomic(root / "kitty-specs" / slug, events)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "work package status")


def _stale_schema(root: Path) -> None:
    metadata_path = root / ".kittify" / "metadata.yaml"
    metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))
    metadata["spec_kitty"]["schema_version"] = _STALE_SCHEMA
    metadata_path.write_text(yaml.safe_dump(metadata, sort_keys=False), encoding="utf-8")
    _git(root, "commit", "-q", "-am", "schema as an older release left it")


@pytest.fixture()
def mission(project: Path) -> tuple[Path, str, str]:
    """``project`` with a single_branch Mission whose branch is checked out in the root checkout."""
    slug, branch = _create_mission(project)
    _git(project, "add", "-A")
    _git(project, "commit", "-q", "-m", "mission scaffold")
    return project, slug, branch


def _gate_blocks(root: Path, slug: str) -> bool:
    """Whether the compat gate stops a state-changing Mission command (exit 4, the upgrade advice)."""
    result = _root_cli(root, "agent", "mission", "setup-plan", "--mission", slug, "--json")
    return result.exit_code == 4 and "spec-kitty upgrade" in result.output


def test_the_single_branch_upgrade_deadlock_is_broken(mission: tuple[Path, str, str]) -> None:
    """Reproduces the deadlock: the gate asks for an upgrade the Mission branch could not run."""
    root, slug, branch = mission
    _git(root, "switch", "-q", "main")
    _stale_schema(root)
    _git(root, "switch", "-q", branch)
    _git(root, "merge", "-q", "--no-edit", "main")
    _set_lanes(root, slug, ("WP01", "in_progress"))
    assert _gate_blocks(root, slug), "precondition: the compat gate asks for spec-kitty upgrade"

    result = _upgrade(root)

    assert result.exit_code == 0, result.output
    assert _git(root, "branch", "--show-current") == branch, "the upgrade ran on the Mission branch"
    assert not _git(root, "status", "--porcelain", "--untracked-files=no"), "its changes are committed"
    assert not _gate_blocks(root, slug), "the Mission's commands run again"


def test_upgrade_runs_while_a_work_package_window_is_open(mission: tuple[Path, str, str]) -> None:
    root, slug, branch = mission
    _set_lanes(root, slug, ("WP01", "approved"), ("WP02", "claimed"))
    head = _git(root, "rev-parse", "HEAD")

    result = _upgrade(root)

    assert result.exit_code == 0, result.output
    assert _git(root, "branch", "--show-current") == branch
    assert _git(root, "rev-parse", "HEAD") != head, "the upgrade commit lands in WP02's window"
    assert _recorded_version(root) != _PREVIOUS


@pytest.mark.parametrize(
    ("lanes", "named", "reason"),
    [
        ((("WP01", "for_review"),), "WP01", "under review"),
        ((("WP01", "approved"), ("WP02", "in_review")), "WP02", "under review"),
        ((("WP01", "approved"), ("WP02", "planned")), "WP01", "LANE_MOVED_AFTER_APPROVAL"),
        ((("WP01", "planned"),), None, "no work package"),
        ((), None, "no work package"),
    ],
)
def test_upgrade_is_refused_where_no_review_window_would_cover_it(
    mission: tuple[Path, str, str], lanes: tuple[tuple[str, str], ...], named: str | None, reason: str
) -> None:
    root, slug, branch = mission
    if lanes:
        _set_lanes(root, slug, *lanes)
    before = _snapshot(root)

    result = _upgrade(root)

    output = " ".join(result.output.split())
    assert result.exit_code == 1, result.output
    assert "UPGRADE_ON_MISSION_BRANCH" in output
    assert reason in output
    if named:
        assert named in output
    if reason != "LANE_MOVED_AFTER_APPROVAL":
        assert "LANE_MOVED_AFTER_APPROVAL" not in output, "no approval applies, so the reason does not name it"
    # The recovery consolidation accepts: upgrade on the primary branch, then merge it in.
    for step in ("git switch main", "spec-kitty upgrade", f"git switch {branch}", "git merge main"):
        assert step in output
    assert _snapshot(root) == before, "a refused upgrade writes and commits nothing"


def test_the_printed_recovery_unblocks_the_mission(mission: tuple[Path, str, str]) -> None:
    """Following the refusal's commands brings the upgrade onto the Mission branch (post-upgrade journey)."""
    root, slug, branch = mission
    _git(root, "switch", "-q", "main")
    _stale_schema(root)
    _git(root, "switch", "-q", branch)
    _git(root, "merge", "-q", "--no-edit", "main")
    _set_lanes(root, slug, ("WP01", "approved"))
    assert _gate_blocks(root, slug)
    assert _upgrade(root).exit_code == 1

    _git(root, "switch", "-q", "main")
    assert _upgrade(root).exit_code == 0
    _git(root, "switch", "-q", branch)
    _git(root, "merge", "-q", "--no-edit", "main")

    assert not _gate_blocks(root, slug)
    assert _recorded_version(root) != _PREVIOUS


def test_a_coordination_branch_is_refused_without_naming_an_approval(project: Path) -> None:
    root = project
    slug, branch = _create_mission(root)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "mission scaffold")
    meta_path = root / "kitty-specs" / slug / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta.update({"topology": "lanes_with_coord", "coordination_branch": branch})
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    _git(root, "commit", "-q", "-am", "settled to lanes_with_coord")
    before = _snapshot(root)

    result = _upgrade(root)

    output = " ".join(result.output.split())
    assert result.exit_code == 1, result.output
    assert "UPGRADE_ON_MISSION_BRANCH" in output
    assert "LANE_MOVED_AFTER_APPROVAL" not in output
    assert "git switch main" in output
    assert _snapshot(root) == before


def test_a_mutating_upgrade_on_a_detached_head_is_refused(project: Path) -> None:
    _git(project, "switch", "-q", "--detach")
    before = _snapshot(project)

    refused = _upgrade(project)

    output = " ".join(refused.output.split())
    assert refused.exit_code == 1, refused.output
    assert "UPGRADE_ON_DETACHED_HEAD" in output
    assert "git switch main" in output
    assert _snapshot(project) == before

    app = typer.Typer(add_completion=False)
    app.command()(upgrade)
    with contextlib.chdir(project):
        preview = CliRunner().invoke(app, ["--dry-run"], catch_exceptions=False)
    assert preview.exit_code == 0, preview.output
    assert _snapshot(project) == before


def test_committed_migration_backups_warn_and_do_not_block_the_upgrade(project: Path) -> None:
    """Backups an earlier commit swept in are advice (untrack them), not a reason to refuse.

    The warning comes from the backfill migration, which only runs when the ``.gitignore`` line is
    missing: a project from before the entry existed, as built here.
    """
    backup = project / ".kittify" / ".migration-backup" / "kittify" / "config.yaml"
    backup.parent.mkdir(parents=True)
    backup.write_text("old: true\n", encoding="utf-8")
    gitignore = project / ".gitignore"
    gitignore.write_text(
        "".join(line for line in gitignore.read_text(encoding="utf-8").splitlines(keepends=True) if ".migration-backup" not in line),
        encoding="utf-8",
    )
    _git(project, "add", "-f", ".gitignore", ".kittify/.migration-backup")
    _git(project, "commit", "-q", "-m", "an earlier run swept the backup in")

    result = _upgrade(project)

    assert result.exit_code == 0, result.output
    assert _recorded_version(project) != _PREVIOUS
    assert "git rm -r --cached -- .kittify/.migration-backup" in " ".join(result.output.split()), result.output
    assert ".kittify/.migration-backup/" in (project / ".gitignore").read_text(encoding="utf-8")


def test_committed_migration_backups_warn_even_when_the_gitignore_line_is_present(project: Path) -> None:
    """The line is there (``init`` writes it) but an earlier commit swept backups in: still the untrack advice."""
    backup = project / ".kittify" / ".migration-backup" / "kittify" / "config.yaml"
    backup.parent.mkdir(parents=True)
    backup.write_text("old: true\n", encoding="utf-8")
    assert ".kittify/.migration-backup/" in (project / ".gitignore").read_text(encoding="utf-8")
    _git(project, "add", "-f", ".kittify/.migration-backup")
    _git(project, "commit", "-q", "-m", "an earlier run swept the backup in")

    result = _upgrade(project)

    assert result.exit_code == 0, result.output
    assert "git rm -r --cached -- .kittify/.migration-backup" in " ".join(result.output.split()), result.output


@pytest.mark.parametrize(
    ("damage", "says"),
    [
        ("corrupt", "meta.json of Mission"),
        ("missing", "no meta.json"),
    ],
)
def test_a_mission_branch_whose_meta_json_cannot_be_read_is_refused_fail_closed(project: Path, damage: str, says: str) -> None:
    """With no readable ``meta.json`` the Mission's topology and review state are unknown: refuse, naming which it is."""
    root = project
    slug, _branch = _create_mission(root)
    meta_path = root / "kitty-specs" / slug / "meta.json"
    if damage == "corrupt":
        meta_path.write_text("{ this is not json", encoding="utf-8")
    else:
        meta_path.unlink()
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", f"mission scaffold with {damage} meta.json")
    before = _snapshot(root)

    result = _upgrade(root)

    output = " ".join(result.output.split())
    assert result.exit_code == 1, result.output
    assert "UPGRADE_ON_MISSION_BRANCH" in output
    assert says in output
    assert "git switch main" in output
    if damage == "corrupt":
        assert "unreadable" in output
    assert _snapshot(root) == before, "a refused upgrade writes and commits nothing"
