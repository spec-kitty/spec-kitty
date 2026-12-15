"""Schema version gate for the Spec Kitty CLI.

``check_schema_version`` is called as a typer callback before every command
dispatch.  It delegates to ``compat.planner.plan()`` which decides whether the
project is compatible with this CLI build.

Exempted commands that always pass through:
  - ``upgrade``  (fixes the problem)
  - ``init``     (creates the project, no existing metadata yet)
  - ``--version`` / ``--help``  (handled by typer's eager options before our callback)
"""

from __future__ import annotations

import sys
from pathlib import Path

import typer


def _build_command_path(invoked_subcommand: str | None = None) -> tuple[str, ...]:
    """Build the full command path from sys.argv, e.g. ('agent', 'mission', 'branch-context').

    Uses ``sys.argv[1:]`` to construct the full path by collecting positional
    tokens until the first flag (``--something`` or ``-x``).  When
    ``invoked_subcommand`` is given and *does not match* the first positional
    token in ``sys.argv`` (e.g. tests invoke the gate directly without setting
    ``sys.argv``), the function falls back to ``(invoked_subcommand,)`` so that
    the safety registry can still classify single-level commands correctly.

    This two-phase approach guarantees that:
    - Real CLI runs with nested subcommands (``spec-kitty agent mission
      branch-context``) produce the full tuple ``("agent", "mission",
      "branch-context")``, which the registry can match.
    - Direct gate-function calls in tests (or typer callbacks that only know
      the top-level ``invoked_subcommand``) still work without requiring every
      caller to monkeypatch ``sys.argv``.

    Args:
        invoked_subcommand: The top-level subcommand name reported by typer's
            ``ctx.invoked_subcommand``, or ``None`` when no subcommand was
            given (e.g. bare ``spec-kitty`` invocation).

    Returns:
        A tuple of positional command-path segments, e.g.
        ``("agent", "mission", "branch-context")``.  Empty when no subcommand
        is present.

    Examples::

        sys.argv = ["spec-kitty", "agent", "mission", "branch-context", "--json"]
        _build_command_path("agent") -> ("agent", "mission", "branch-context")

        sys.argv = ["spec-kitty", "--help"]
        _build_command_path("doctor") -> ("doctor",)  # fallback to invoked_subcommand

        _build_command_path(None) -> ()
    """
    argv_path: list[str] = []
    for arg in sys.argv[1:]:
        if arg.startswith("-"):
            break
        argv_path.append(arg)

    # If sys.argv agrees with the invoked_subcommand (first token matches),
    # trust the full argv path — it has the complete nested structure.
    if invoked_subcommand is not None and argv_path and argv_path[0] == invoked_subcommand:
        if invoked_subcommand == "orchestrator-api":
            # The orchestrator API owns JSON error formatting for parse and
            # usage failures. Keep the top-level command path so its
            # mode-aware safety predicate can inspect raw_args and decide.
            return (invoked_subcommand,)
        return tuple(argv_path)

    # Otherwise, fall back: use invoked_subcommand as a single-element tuple.
    if invoked_subcommand is not None:
        return (invoked_subcommand,)

    # No subcommand at all.
    return ()


# Commands that are allowed to run even when the schema version is incompatible.
# Kept for backward compatibility (some tests may import _EXEMPT_COMMANDS).
# The compat.safety registry is the authoritative source for exemption logic.
_EXEMPT_COMMANDS: frozenset[str] = frozenset({"upgrade", "init"})


def check_schema_version(
    repo_root: Path,
    invoked_subcommand: str | None = None,
) -> None:
    """Verify the project schema version before executing any CLI command.

    Behaviour:
    - If ``.kittify/`` does not exist: skip (uninitialized project, let ``init``
      handle it).
    - If the invoked subcommand is in ``_EXEMPT_COMMANDS``: skip (defense-in-depth;
      these are also SAFE in the compat.safety registry).
    - Otherwise: build an Invocation and delegate to ``compat.planner.plan()``.
      Block if the decision is BLOCK_PROJECT_MIGRATION, BLOCK_CLI_UPGRADE,
      BLOCK_PROJECT_CORRUPT or BLOCK_UPGRADE_FLOOR.

    Args:
        repo_root: Root of the project (parent of ``.kittify/``).
        invoked_subcommand: The subcommand name typer will dispatch to, or
            ``None`` when running without a subcommand (shows help).

    Raises:
        SystemExit: When the planner returns a blocking decision.
    """
    # Uninitialized project — no .kittify/ yet.  Let `init` run freely.
    kittify_dir = repo_root / ".kittify"
    if not kittify_dir.exists():
        return

    # Exempt upgrade / init so users can always fix or bootstrap the project.
    # Defense-in-depth: the compat.safety registry also marks these as SAFE.
    if invoked_subcommand in _EXEMPT_COMMANDS:
        return

    # Deferred import to avoid circular imports at module load time.
    # compat.planner imports from migration.schema_version (not from gate),
    # so the cycle only occurs if we import at the top level.
    from specify_cli.compat import Decision  # noqa: PLC0415
    from specify_cli.compat import Invocation  # noqa: PLC0415
    from specify_cli.compat import is_ci_env  # noqa: PLC0415
    from specify_cli.compat import plan as compat_plan  # noqa: PLC0415

    inv = Invocation(
        command_path=_build_command_path(invoked_subcommand),
        raw_args=tuple(sys.argv[1:]),
        is_help="--help" in sys.argv or "-h" in sys.argv,
        is_version=bool(sys.argv[1:2]) and sys.argv[1] in {"--version", "-v"},
        flag_no_nag="--no-nag" in sys.argv,
        env_ci=is_ci_env(),
        stdout_is_tty=sys.stdout.isatty(),
    )

    # Provide the known repo_root directly so the planner does not walk from cwd.
    _root = repo_root

    def _resolver(_cwd: Path) -> Path | None:
        return _root

    result = compat_plan(inv, project_root_resolver=_resolver)

    if result.decision in {
        Decision.BLOCK_PROJECT_MIGRATION,
        Decision.BLOCK_CLI_UPGRADE,
        Decision.BLOCK_PROJECT_CORRUPT,
        Decision.BLOCK_UPGRADE_FLOOR,
    }:
        typer.echo(result.rendered_human, err=True)
        raise SystemExit(int(result.exit_code))


#: ``migrate`` subcommands that write no tracked project state and no event log in any form.
#: ``ledger`` only reports. ``repin-hooks`` rewrites this clone's ``.git/hooks`` alone: it is the
#: repair for a moved interpreter, which reinstalling the CLI on the route through the floor
#: causes. Judge a new subcommand by that condition, not by its name.
_MIGRATE_NO_PROJECT_WRITE: frozenset[str] = frozenset({"ledger", "repin-hooks"})


def check_upgrade_floor_for_migrate(subcommand: str | None, *, dry_run: bool, project_root: Path | None) -> None:
    """Block a ``migrate`` command that would change a project below the upgrade floor (#8132).

    ``migrate`` defers the root bootstrap, so :func:`check_schema_version` and the safety
    registry never run for it (its subcommands repair schema-stale state by design); this is
    the group's one floor rule. The floor still binds it: this release no longer ships the
    steps that bring such a project to the floor, so a repair here would work on files no
    supported upgrade produced. What writes no tracked project state and no event log stays
    reachable: :data:`_MIGRATE_NO_PROJECT_WRITE` and a ``--dry-run`` form. *dry_run* and
    *project_root* are the parsed values of the command, never tokens of the command line.
    The projects judged are the one the command resolves from the current directory and the
    one *project_root* names. The floor rule and the message are the compat gate's
    (:func:`specify_cli.upgrade.floor.recorded_version_shortfall`,
    :func:`specify_cli.compat.messages.render_floor_refusal`).
    """
    if subcommand in _MIGRATE_NO_PROJECT_WRITE or dry_run:
        return
    from specify_cli.core.paths import locate_project_root  # noqa: PLC0415 - read-only root walk

    roots = {root.resolve() for root in (locate_project_root(), project_root) if root is not None}
    for repo_root in sorted(roots):
        _refuse_root_below_floor(repo_root)
        _refuse_root_with_unreadable_metadata(repo_root)


def _refuse_root_with_unreadable_metadata(repo_root: Path) -> None:
    """Refuse, exit 6, a ``migrate`` command that would change a project whose metadata cannot be read.

    Operator ruling 2026-12-14: on unreadable project metadata a read-only report still
    runs and a mutating command is refused. The compat gate applies that to every other
    command; ``migrate`` defers the root bootstrap, so it applies the rule here, to the
    forms the floor check above already judges as writing project state. The reading and
    the message are the compat gate's
    (:func:`specify_cli.migration.schema_version.metadata_parse_error`,
    :func:`specify_cli.compat.messages.render_unreadable_metadata`).
    """
    if not (repo_root / ".kittify").is_dir():
        return
    from specify_cli.compat.messages import render_unreadable_metadata
    from specify_cli.migration.schema_version import metadata_parse_error

    reason = metadata_parse_error(repo_root)
    if reason is None:
        return
    typer.echo(render_unreadable_metadata(reason), err=True)
    raise SystemExit(6)


def _refuse_root_below_floor(repo_root: Path) -> None:
    if not (repo_root / ".kittify").is_dir():
        return
    from specify_cli import __version__  # noqa: PLC0415
    from specify_cli.compat.messages import render_floor_refusal  # noqa: PLC0415
    from specify_cli.upgrade.floor import recorded_version_shortfall  # noqa: PLC0415

    shortfall = recorded_version_shortfall(repo_root, __version__)
    if shortfall is None:
        return
    # The recorded version is untrusted project text: the renderer sanitises it.
    typer.echo(render_floor_refusal(shortfall.recorded, parseable=shortfall.parseable, ledger_shortfall=shortfall.ledger_shortfall), err=True)
    raise SystemExit(1)
