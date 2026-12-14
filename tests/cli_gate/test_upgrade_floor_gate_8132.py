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

import json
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


def _files(root: Path) -> dict[str, bytes]:
    """Every file of the project outside ``.git``, ignored ones included."""
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file() and ".git" not in path.relative_to(root).parts[:1]}


@pytest.mark.parametrize(
    "args",
    [("charter", "status"), ("agent", "config", "list"), ("agent", "config", "status"), ("verify-setup",), ("service", "status")],
    ids=" ".join,
)
def test_a_report_that_ran_before_the_floor_still_runs_and_writes_nothing(project: tuple[Path, dict[str, str]], args: tuple[str, ...]) -> None:
    """The floor protects project state; it does not take away reports that leave every file as it was."""
    root, env = project
    _record_version(root, _BELOW_FLOOR)
    before = _files(root)

    ran = _sk(root, env, *args)

    assert ran.returncode == 0 and _GATE_TEXT not in ran.stdout + ran.stderr, ran.stdout + ran.stderr
    assert _files(root) == before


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
    assert preview.returncode == 0 and _GATE_TEXT not in preview.stdout + preview.stderr, preview.stdout + preview.stderr
    assert _git(root, "status", "--porcelain", "--untracked-files=all") == "", "a preview must not write"


def test_migrate_repin_hooks_runs_below_floor_and_leaves_tracked_state_alone(project: tuple[Path, dict[str, str]]) -> None:
    """The floor protects tracked project state, not a command family: ``repin-hooks`` writes only this clone's ``.git/hooks``."""
    root, env = project
    _record_version(root, _BELOW_FLOOR)

    repinned = _sk(root, env, "migrate", "repin-hooks")

    assert repinned.returncode == 0 and _GATE_TEXT not in repinned.stdout + repinned.stderr, repinned.stdout + repinned.stderr
    assert (root / ".git" / "hooks" / "pre-commit").is_file()
    assert _git(root, "status", "--porcelain", "--untracked-files=all") == ""


def test_metadata_that_records_no_version_does_not_fail_a_report_or_crash_init(project: tuple[Path, dict[str, str]]) -> None:
    """A ``spec_kitty`` block of the wrong shape records no version; reading it never fails a report or crashes init.

    The floor check reads the recorded version on every command. A project that records
    none is judged by its migration ledger (#8216); this one, made by ``init``, has one, so
    a reporting command still runs and ``init`` does not end in a traceback.
    """
    root, env = project
    (root / ".kittify" / "metadata.yaml").write_text("spec_kitty: abc\n", encoding="utf-8")

    report = _sk(root, env, "agent", "tasks", "status", "--mission", "none")
    init = _sk(root, env, "init", ".", "--ai", "claude", "--non-interactive")

    reported = report.stdout + report.stderr
    assert "internal error" not in reported and 'No mission found for handle "none"' in reported, reported
    assert "Traceback" not in init.stdout + init.stderr and "AttributeError" not in init.stdout + init.stderr, init.stdout + init.stderr


def test_a_recorded_version_still_binds_when_another_metadata_key_is_malformed(project: tuple[Path, dict[str, str]]) -> None:
    """The metadata loader raises on a null ``migrations`` key; the version beside it is still recorded (review of #8171)."""
    root, env = project
    _record_version(root, _BELOW_FLOOR)
    metadata = root / ".kittify" / "metadata.yaml"
    metadata.write_text(metadata.read_text(encoding="utf-8") + "migrations:\n", encoding="utf-8")
    _git(root, "commit", "-qam", "a null sibling key")

    created = _sk(root, env, *_CREATE)
    repair = _sk(root, env, "migrate", "normalize-lifecycle")
    (root / ".kittify" / "config.yaml").unlink()
    _git(root, "commit", "-qam", "no config.yaml: the shape init used to launder")
    init = _sk(root, env, "init", ".", "--ai", "claude", "--non-interactive")

    assert created.returncode == 1 and _GATE_TEXT in created.stdout + created.stderr, created.stdout + created.stderr
    assert repair.returncode == 1 and _GATE_TEXT in repair.stdout + repair.stderr, repair.stdout + repair.stderr
    assert init.returncode == 1 and "UPGRADE_FLOOR_REFUSED" in init.stdout + init.stderr, init.stdout + init.stderr
    assert f"version: {_BELOW_FLOOR}" in metadata.read_text(encoding="utf-8")
    assert _git(root, "status", "--porcelain", "--untracked-files=all") == ""


def test_migrate_reads_dry_run_as_the_command_parses_it(project: tuple[Path, dict[str, str]]) -> None:
    """``--dry-run`` given as another option's value is not a preview; help and usage errors are not refused (review of #8171)."""
    root, env = project
    _record_version(root, _BELOW_FLOOR)
    mission = root / "kitty-specs" / "--dry-run"
    mission.mkdir(parents=True)
    (mission / "meta.json").write_text('{"mission_slug": "--dry-run"}\n', encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "a Mission named like the flag")

    as_value = _sk(root, env, "migrate", "backfill-identity", "--mission", "--dry-run")
    usage = _sk(root, env, "migrate", "backfill-identity", "--help")
    unknown = _sk(root, env, "migrate", "backfill-identity", "--no-such-flag")

    assert as_value.returncode == 1 and _GATE_TEXT in as_value.stdout + as_value.stderr, as_value.stdout + as_value.stderr
    assert usage.returncode == 0 and _GATE_TEXT not in usage.stdout + usage.stderr, usage.stdout + usage.stderr
    assert unknown.returncode == 2 and _GATE_TEXT not in unknown.stdout + unknown.stderr, unknown.stdout + unknown.stderr
    assert _git(root, "status", "--porcelain", "--untracked-files=all") == ""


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
    # The command writes the current directory by default, whatever SPECIFY_REPO_ROOT names.
    redirected = subprocess.run(
        [*_CLI, "migrate", "charter-encoding", "--yes"], cwd=root, env={**env, "SPECIFY_REPO_ROOT": str(elsewhere)}, capture_output=True, text=True, timeout=300
    )
    assert redirected.returncode == 1 and _GATE_TEXT in redirected.stdout + redirected.stderr, redirected.stdout + redirected.stderr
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


@pytest.mark.parametrize("recorded", ["abc", "3.2.6-legacy"])
def test_an_unparseable_recorded_version_refuses_changes_but_not_reports(project: tuple[Path, dict[str, str]], recorded: str) -> None:
    """A recorded version that does not parse proves nothing about the floor, so the gate fails closed on it.

    ``upgrade`` and ``init`` already refuse such a project; a mutating command and a
    ``migrate`` repair must not run where they do not (review of #8171).
    """
    root, env = project
    _record_version(root, recorded)
    mission = root / "kitty-specs" / "001-old"
    mission.mkdir(parents=True)
    (mission / "meta.json").write_text('{"mission_slug": "001-old"}\n', encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "a Mission without identity")
    before = _files(root)

    changed = _sk(root, env, "agent", "config", "add", "codex")
    repair = _sk(root, env, "migrate", "backfill-identity")
    report = _sk(root, env, "agent", "config", "list")

    for refused in (changed, repair):
        out = refused.stdout + refused.stderr
        assert refused.returncode == 1 and _GATE_TEXT in out, out
        assert f"records the Spec Kitty version {recorded}" in out and "git log -- .kittify/metadata.yaml" in out, out
    assert report.returncode == 0 and _GATE_TEXT not in report.stdout + report.stderr, report.stdout + report.stderr
    assert _files(root) == before, "a refused command must not write"


def test_a_refusal_never_prints_the_recorded_version_raw(project: tuple[Path, dict[str, str]]) -> None:
    """The recorded version is the project's own text: a terminal escape in it must not reach the terminal (review of #8171)."""
    root, env = project
    _record_version(root, '"3.2.6\\e[31m"')  # YAML reads \e as the escape character

    commands = (("agent", "config", "add", "codex"), ("migrate", "backfill-identity"), ("init", ".", "--ai", "claude", "--non-interactive"))
    refusals = [_sk(root, env, *args) for args in commands]

    for refused in refusals:
        out = refused.stdout + refused.stderr
        assert refused.returncode == 1 and "\x1b" not in out, repr(out)
        assert _GATE_TEXT in out or "UPGRADE_FLOOR_REFUSED" in out, out


def test_an_empty_recorded_version_is_no_recorded_version(project: tuple[Path, dict[str, str]]) -> None:
    """An empty ``version`` key names no version: the project keeps its schema verdict (operator ruling 2026-12-13)."""
    root, env = project
    metadata = root / ".kittify" / "metadata.yaml"
    text = metadata.read_text(encoding="utf-8")
    current = next(line for line in text.splitlines() if line.strip().startswith("version:"))
    metadata.write_text(text.replace(current, current.split(":", 1)[0] + ': ""', 1), encoding="utf-8")
    _git(root, "commit", "-qam", "an empty version key")

    created = _sk(root, env, *_CREATE)

    assert created.returncode == 0 and _GATE_TEXT not in created.stdout + created.stderr, created.stdout + created.stderr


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


# ---------------------------------------------------------------------------
# #8216: a project that records no version is judged by its migration ledger
# ---------------------------------------------------------------------------

_LEDGERS = (Path(".kittify") / "migration-ledger.jsonl", Path(".kittify") / "migrations" / "clone-local.jsonl")


def _set_version_line(project: Path, replacement: str | None) -> None:
    """Replace the ``version:`` line of the metadata with *replacement*, or delete it when ``None``."""
    metadata = project / ".kittify" / "metadata.yaml"
    lines = metadata.read_text(encoding="utf-8").splitlines(keepends=True)
    index = next(i for i, line in enumerate(lines) if line.strip().startswith("version:"))
    if replacement is None:
        del lines[index]
    else:
        lines[index] = lines[index].split(":", 1)[0] + f": {replacement}\n"
    metadata.write_text("".join(lines), encoding="utf-8")


def _record_no_version(project: Path, shape: str, *, keep_ledger: bool = False) -> None:
    """Make the project record no version in *shape*; without *keep_ledger*, also drop the ledger a 3.2.6 project never had."""
    if shape == "no-metadata":
        (project / ".kittify" / "metadata.yaml").unlink()
    else:
        _set_version_line(project, {"null-version": "", "no-version-key": None, "empty-version": '""'}[shape])
    if not keep_ledger:
        for ledger in _LEDGERS:
            (project / ledger).unlink(missing_ok=True)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", f"records no version ({shape})")


_NO_VERSION_SHAPES = ["null-version", "no-version-key", "empty-version"]


@pytest.mark.parametrize("shape", _NO_VERSION_SHAPES)
def test_a_project_that_records_no_version_and_has_no_ledger_refuses_changes_but_not_reports(project: tuple[Path, dict[str, str]], shape: str) -> None:
    """The gate, ``migrate`` and ``init`` apply ``upgrade``'s ledger-evidence rule (#8216, operator ruling, option 1).

    Before the fix the gate let every mutating command run on such a project, and ``init``
    stamped this release's version and seeded the ledger, after which ``upgrade`` recorded
    every migration as applied without running one.
    """
    root, env = project
    _record_no_version(root, shape)
    before = _files(root)

    changed = _sk(root, env, "agent", "config", "add", "codex")
    repair = _sk(root, env, "migrate", "backfill-identity")
    init = _sk(root, env, "init", ".", "--ai", "claude", "--non-interactive")
    upgrade = _sk(root, env, "upgrade", "--yes")
    reports = [_sk(root, env, *args) for args in (("migrate", "ledger"), ("doctor", "identity"), ("agent", "config", "list"))]

    for refused in (changed, repair):
        out = refused.stdout + refused.stderr
        assert refused.returncode == 1 and _GATE_TEXT in out, out
        assert "records no Spec Kitty version" in out and "it has no migration ledger" in out, out
    for refused in (init, upgrade):
        out = refused.stdout + refused.stderr
        assert refused.returncode == 1 and "UPGRADE_FLOOR_REFUSED" in out and "records no Spec Kitty version" in out, out
        assert "Traceback" not in out, out
    for report in reports:
        assert report.returncode == 0 and _GATE_TEXT not in report.stdout + report.stderr, (report.args, report.stdout + report.stderr)
    assert _files(root) == before, "a refused command must not write, and init must not stamp a version or seed the ledger"


@pytest.mark.parametrize("shape", ["no-metadata", "null-version"])
def test_a_project_that_records_no_version_but_has_ledger_evidence_still_works(project: tuple[Path, dict[str, str]], shape: str) -> None:
    """A ledger written by a release at or above the floor shows the floor, so nothing is refused (#8216).

    ``init`` made this project, so its ledger carries this release's records: a mutating
    command runs, ``upgrade`` runs (a null version no longer ends in a ``TypeError``), and
    ``init`` proceeds on a ``.kittify/`` whose metadata and config are gone.
    """
    root, env = project
    _record_no_version(root, shape, keep_ledger=True)

    changed = _sk(root, env, "agent", "config", "add", "codex")
    upgrade = _sk(root, env, "upgrade", "--yes")
    (root / ".kittify" / "config.yaml").unlink()
    init = _sk(root, env, "init", ".", "--ai", "claude", "--non-interactive")

    for ran in (changed, upgrade, init):
        out = ran.stdout + ran.stderr
        assert ran.returncode == 0, out
        assert _GATE_TEXT not in out and "UPGRADE_FLOOR_REFUSED" not in out and "Traceback" not in out, out


def _ledger_text(root: Path, *lines: str) -> None:
    """Make the tracked ledger hold exactly *lines* and drop the clone-local partition; commit."""
    for ledger in _LEDGERS:
        (root / ledger).unlink(missing_ok=True)
    (root / _LEDGERS[0]).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "ledger rewritten")


def _record_line(cli_version: str) -> str:
    return json.dumps(
        {"id": "x", "applied_at": "2026-11-01T12:00:00+00:00", "result": "success", "identity": "x", "content_hash": "0" * 64, "cli_version": cli_version}
    )


def test_a_merge_marker_in_the_ledger_does_not_hide_a_record_at_the_floor(project: tuple[Path, dict[str, str]]) -> None:
    """One malformed ledger line is skipped; a well-formed record at the floor still shows it (#8216)."""
    root, env = project
    _record_no_version(root, "null-version", keep_ledger=True)
    _ledger_text(root, "<<<<<<< HEAD", _record_line(_AT_FLOOR))

    for ran in (_sk(root, env, "agent", "config", "add", "codex"), _sk(root, env, "upgrade", "--dry-run")):
        out = ran.stdout + ran.stderr
        assert ran.returncode == 0 and _GATE_TEXT not in out and "UPGRADE_FLOOR_REFUSED" not in out, out


@pytest.mark.parametrize(
    ("lines", "named"),
    [(("<<<<<<< HEAD",), "line 1 of migration-ledger.jsonl"), ((_record_line(_BELOW_FLOOR), _record_line("0.0.0-dev")), None)],
    ids=["only-a-malformed-line", "only-below-floor-records"],
)
def test_a_ledger_without_a_well_formed_record_at_the_floor_is_refused(project: tuple[Path, dict[str, str]], lines: tuple[str, ...], named: str | None) -> None:
    """Refused when no well-formed record reaches the floor; a malformed line is named so it can be repaired (#8216)."""
    root, env = project
    _record_no_version(root, "null-version", keep_ledger=True)
    _ledger_text(root, *lines)
    before = _files(root)

    for refused in (_sk(root, env, "agent", "config", "add", "codex"), _sk(root, env, "upgrade", "--yes")):
        out = refused.stdout + refused.stderr
        assert refused.returncode == 1 and "no well-formed record in its migration ledger" in out, out
        assert (named in out) if named else ("skipped" not in out), out
    assert _files(root) == before


def test_a_null_version_without_a_ledger_is_refused_by_upgrade_not_crashed(project: tuple[Path, dict[str, str]]) -> None:
    """``version:`` with no value used to reach ``Version(None)`` and print a ``TypeError`` traceback (#8216)."""
    root, env = project
    _record_no_version(root, "null-version")

    dry_run = _sk(root, env, "upgrade", "--dry-run")
    real = _sk(root, env, "upgrade", "--yes")

    for refused in (dry_run, real):
        out = refused.stdout + refused.stderr
        assert "Traceback" not in out and "TypeError" not in out, out
        assert refused.returncode == 1 and "UPGRADE_FLOOR_REFUSED" in out, out


def test_the_user_global_runtime_home_is_not_a_project_the_floor_judges(tmp_path: Path) -> None:
    """``~/.kittify`` holds the global runtime, not a project, and records no version.

    The root walk reaches it as a ``.kittify/`` marker from any directory under the home
    directory that is not in a git repository. A command run there is not refused by the floor.
    """
    env = _env(tmp_path)
    home = Path(env["HOME"])
    (home / ".kittify" / "missions").mkdir(parents=True)
    workdir = home / "code"
    workdir.mkdir()
    env["GIT_CEILING_DIRECTORIES"] = str(tmp_path)

    ran = _sk(workdir, env, "agent", "config", "add", "codex")

    out = ran.stdout + ran.stderr
    assert _GATE_TEXT not in out and "UPGRADE_FLOOR_REFUSED" not in out, out


def test_a_kittify_without_metadata_keeps_its_not_initialized_verdict_except_in_upgrade(project: tuple[Path, dict[str, str]]) -> None:
    """With no metadata file at all, only ``upgrade`` judges the project by its ledger (#8216 scope).

    A ``.kittify/`` without ``metadata.yaml`` is the gate's not-initialized state and
    ``init``'s FR-007 back-up-then-proceed case, so neither refuses it; ``upgrade`` still
    does. This pins the boundary, which is a recorded residual, not a guarantee to keep.
    """
    root, env = project
    _record_no_version(root, "no-metadata")

    changed = _sk(root, env, "agent", "config", "add", "codex")
    upgrade = _sk(root, env, "upgrade", "--yes")

    assert changed.returncode == 0 and _GATE_TEXT not in changed.stdout + changed.stderr, changed.stdout + changed.stderr
    assert upgrade.returncode == 1 and "UPGRADE_FLOOR_REFUSED" in upgrade.stdout + upgrade.stderr, upgrade.stdout + upgrade.stderr
