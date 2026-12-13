"""Below the upgrade floor, mutating commands and ``init`` refuse; diagnostics still run (#8132).

Operator rulings of 2026-12-13. ``spec-kitty upgrade`` refuses a project that a release
older than the floor (3.2.7) last upgraded, because the migrations that would bring it
to the floor are no longer shipped. Two other routes went around that protection:

* every mutating command ran on such a project, because the compat gate judged only the
  schema version, and 3.2.x projects already carry the current schema;
* ``spec-kitty init`` on a project with ``.kittify/`` content but no ``config.yaml``
  stamped this release's version and seeded the migration ledger, after which
  ``upgrade`` passed the floor without running the missing transformations.

Each case drives the real CLI in a subprocess, on a project ``init`` created and then
recorded as last upgraded by 3.2.6 with no migration ledger (the shape a 3.2.6 project
has, since no release below the floor writes a ledger).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(600)]

_CLI = [sys.executable, "-m", "specify_cli"]
_BELOW_FLOOR = "3.2.6"
_AT_FLOOR = "3.2.7"
_GATE_TEXT = "this command cannot run"
_CREATE = (
    *("agent", "mission", "create", "demo", "--mission-type", "software-dev", "--target-branch", "main"),
    *("--friendly-name", "demo", "--purpose-tldr", "d", "--purpose-context", "QA fixture.", "--branch-strategy", "already-confirmed", "--json"),
)


def _env(root: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "SPEC_KITTY_TEST_MODE"}  # report the real release version
    for key in ("home", "xc", "xcache", "xd"):
        (root / key).mkdir(parents=True, exist_ok=True)
    env.update(
        HOME=str(root / "home"),
        XDG_CONFIG_HOME=str(root / "xc"),
        XDG_CACHE_HOME=str(root / "xcache"),
        XDG_DATA_HOME=str(root / "xd"),
        SPEC_KITTY_NO_UPGRADE_CHECK="1",
        SPEC_KITTY_NON_INTERACTIVE="1",
        COLUMNS="2000",
    )
    return env


def _sk(project: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([*_CLI, *args], cwd=project, env=env, capture_output=True, text=True, timeout=300)


def _git(project: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=project, capture_output=True, text=True, check=True).stdout


def _record_version(project: Path, version: str) -> None:
    """Record *version* as the last upgrader and drop the ledger a pre-floor release never wrote."""
    metadata = project / ".kittify" / "metadata.yaml"
    text = metadata.read_text(encoding="utf-8")
    current = next(line.split(":", 1)[1].strip() for line in text.splitlines() if line.strip().startswith("version:"))
    metadata.write_text(text.replace(f"version: {current}", f"version: {version}", 1), encoding="utf-8")
    for ledger in (project / ".kittify" / "migration-ledger.jsonl", project / ".kittify" / "migrations" / "clone-local.jsonl"):
        ledger.unlink(missing_ok=True)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", f"recorded at {version}")


@pytest.fixture(scope="module")
def _initialized(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("floor-template")
    project = root / "p"
    project.mkdir()
    _git(project, "init", "-q", "-b", "main")
    _git(project, "config", "user.name", "QA")
    _git(project, "config", "user.email", "qa@example.invalid")
    _git(project, "config", "commit.gpgsign", "false")
    done = _sk(project, _env(root), "init", ".", "--ai", "claude", "--non-interactive")
    assert done.returncode == 0, done.stdout + done.stderr
    return project


@pytest.fixture()
def project(_initialized: Path, tmp_path: Path) -> tuple[Path, dict[str, str]]:
    copy = tmp_path / "p"
    shutil.copytree(_initialized, copy, symlinks=True)
    return copy, _env(tmp_path)


def test_mutating_command_refuses_below_floor_and_writes_nothing(project: tuple[Path, dict[str, str]]) -> None:
    root, env = project
    _record_version(root, _BELOW_FLOOR)

    created = _sk(root, env, *_CREATE)

    out = created.stdout + created.stderr
    assert created.returncode == 1, out
    assert _GATE_TEXT in out and f"Spec Kitty {_BELOW_FLOOR}" in out and f"spec-kitty-cli=={_AT_FLOOR}" in out, out
    assert f"Upgrading a project older than {_AT_FLOOR}" in out, out
    assert not (root / "kitty-specs").exists(), "a refused command must not create a Mission"
    assert _git(root, "status", "--porcelain") == ""


def test_read_only_diagnostics_still_run_below_floor_but_a_doctor_repair_does_not(project: tuple[Path, dict[str, str]]) -> None:
    root, env = project
    _record_version(root, _BELOW_FLOOR)

    for args in (("doctor", "identity"), ("migrate", "ledger")):
        ran = _sk(root, env, *args)
        assert _GATE_TEXT not in ran.stdout + ran.stderr, (args, ran.stdout + ran.stderr)
        assert ran.returncode == 0, (args, ran.stdout + ran.stderr)
    repair = _sk(root, env, "doctor", "skills", "--fix")
    assert repair.returncode == 1 and _GATE_TEXT in repair.stdout + repair.stderr, repair.stdout + repair.stderr


def test_migrate_subcommands_refuse_below_floor_except_reports(project: tuple[Path, dict[str, str]]) -> None:
    """``migrate`` defers the root bootstrap, so it needs its own floor check (review of #8171)."""
    root, env = project
    _record_version(root, _BELOW_FLOOR)
    mission = root / "kitty-specs" / "001-old"
    mission.mkdir(parents=True)
    (mission / "meta.json").write_text('{"mission_slug": "001-old"}\n', encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "a pre-floor Mission without identity")

    repair = _sk(root, env, "migrate", "backfill-identity")

    assert repair.returncode == 1 and _GATE_TEXT in repair.stdout + repair.stderr, repair.stdout + repair.stderr
    assert _git(root, "status", "--porcelain") == "", "a refused repair must not write"
    preview = _sk(root, env, "migrate", "backfill-identity", "--dry-run")
    assert _GATE_TEXT not in preview.stdout + preview.stderr, preview.stdout + preview.stderr


def test_migrate_project_root_names_a_below_floor_project_from_outside(project: tuple[Path, dict[str, str]], tmp_path: Path) -> None:
    """``--project-root`` must be judged too, not only the project the current directory is in (second review of #8171)."""
    root, env = project
    _record_version(root, _BELOW_FLOOR)
    charter = root / ".kittify" / "charter" / "charter.md"
    charter.parent.mkdir(parents=True, exist_ok=True)
    charter.write_bytes("# Charter\n".encode("utf-16"))
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "a UTF-16 charter the encoding repair would rewrite")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    repair = _sk(elsewhere, env, "migrate", "charter-encoding", "--yes", "--project-root", str(root))

    assert repair.returncode == 1 and _GATE_TEXT in repair.stdout + repair.stderr, repair.stdout + repair.stderr
    assert _git(root, "status", "--porcelain", "--untracked-files=all") == "", "a refused repair must not write"


def test_doctor_close_stale_is_a_repair(project: tuple[Path, dict[str, str]]) -> None:
    root, env = project
    _record_version(root, _BELOW_FLOOR)

    closing = _sk(root, env, "doctor", "ops", "--close-stale")

    assert closing.returncode == 1 and _GATE_TEXT in closing.stdout + closing.stderr, closing.stdout + closing.stderr


def test_a_project_at_the_floor_is_not_gated(project: tuple[Path, dict[str, str]]) -> None:
    root, env = project
    _record_version(root, _AT_FLOOR)

    created = _sk(root, env, *_CREATE)

    assert created.returncode == 0, created.stdout + created.stderr
    assert _GATE_TEXT not in created.stdout + created.stderr


@pytest.mark.parametrize("recorded", [_BELOW_FLOOR, "3.2.6-legacy"], ids=["below-floor", "unparseable"])
def test_init_refuses_a_below_floor_project_and_writes_nothing(tmp_path: Path, recorded: str) -> None:
    """The laundering route: ``.kittify/`` content without ``config.yaml`` used to fall through to a fresh init.

    A recorded version that does not parse proves nothing about the floor either, and has no
    ledger that does (review of #8171).
    """
    env = _env(tmp_path)
    root = tmp_path / "p"
    (root / ".kittify" / "memory").mkdir(parents=True)
    metadata = f'spec_kitty:\n  version: {recorded}\n  initialized_at: "2026-01-01T00:00:00"\n  schema_version: 3\n'
    (root / ".kittify" / "metadata.yaml").write_text(metadata, encoding="utf-8")
    (root / ".kittify" / "memory" / "notes.md").write_text("operator notes\n", encoding="utf-8")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "-c", "commit.gpgsign=false", "add", "-A")
    _git(root, "-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "3.2.6 project")

    refused = _sk(root, env, "init", ".", "--ai", "claude", "--non-interactive")

    out = refused.stdout + refused.stderr
    assert refused.returncode == 1, out
    assert "UPGRADE_FLOOR_REFUSED" in out and f"recorded at version {recorded}" in out and f"Upgrading a project older than {_AT_FLOOR}" in out, out
    assert (root / ".kittify" / "metadata.yaml").read_text(encoding="utf-8") == metadata
    assert not (root / ".kittify" / "migration-ledger.jsonl").exists()
    assert _git(root, "status", "--porcelain", "--untracked-files=all") == ""
