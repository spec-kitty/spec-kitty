"""CLI commands for runtime migration and identity backfill.

Subcommands:

- ``spec-kitty migrate`` — Migrate project .kittify/ to centralized model.
- ``spec-kitty migrate backfill-identity`` — Write ULID ``mission_id`` into
  any ``meta.json`` that lacks one.  Idempotent and non-destructive.
- ``spec-kitty migrate backfill-merge-commit`` — Record a GitHub PR's real
  merge commit as a mission's post-merge review baseline (#4231). Verifies
  the commit against git before writing; idempotent.
- ``spec-kitty migrate charter-encoding`` — Scan charter content for non-UTF-8
  encodings; normalize-or-fail-loud. Implements FR-026, FR-027, NFR-006.
- ``spec-kitty migrate backfill-provenance`` — Stamp the ``legacy_unrecorded``
  provenance sentinel onto non-``pending`` negative invariants recorded before
  the provenance schema existed. Implements FR-014.
- ``spec-kitty migrate rewrite-opposed-by`` — Rewrite a downstream/org pack's
  legacy ``opposed_by`` entries into ``in_tension_with``/``rejects`` DRG
  edges. Implements FR-015.
- ``spec-kitty migrate backfill-mission-type`` — Mint a profile-resolving
  ``mission_type`` into any legacy ``meta.json`` whose only type signal is
  the deprecated ``mission`` field. Idempotent; never overwrites an existing
  ``mission_type``. Implements FR-006, FR-007, FR-008.
- ``spec-kitty migrate backfill-wp-status`` — Seed the ``planned`` (or, for a
  finished Mission, forced ``done``) lane events a Mission's ``tasks/WP*.md``
  files lack, so the reduced status snapshot counts every WP (#5579).
  Idempotent; supports ``--mission``, ``--dry-run``, ``--evidence-manifest``
  and ``--json``.
- ``spec-kitty migrate repin-hooks`` — Re-pin this repo's pre-commit hook to
  the CURRENT interpreter. One-time repair for issue #254: an install-method
  migration (e.g. pipx -> uv) moves the interpreter the hook pinned at its
  original install time. Idempotent.

Usage examples::

    spec-kitty migrate --dry-run
    spec-kitty migrate backfill-identity --dry-run --json
    spec-kitty migrate backfill-identity --mission 083-foo-bar
    spec-kitty migrate charter-encoding --dry-run
    spec-kitty migrate charter-encoding --yes --json
    spec-kitty migrate charter-encoding --mission 083-foo-bar --yes
    spec-kitty migrate backfill-provenance --dry-run --json
    spec-kitty migrate backfill-provenance --mission 083-foo-bar
    spec-kitty migrate rebaseline-dossier-hashes --mission 083-foo-bar
    spec-kitty migrate rewrite-opposed-by --pack ./org-packs/acme --dry-run
    spec-kitty migrate backfill-mission-type --dry-run --json
    spec-kitty migrate repin-hooks --json
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, NoReturn

import click
import typer
from typer.core import TyperCommand
from rich.console import Console
from specify_cli.cli.console import console
from specify_cli.cli.helpers import ROOT_COMMAND_ARGS_META_KEY, _with_ignored_mission_option, parameter_source_name
from specify_cli.cli.console import err_console

from kernel.activation_ledger_store import ACTIVATION_LEDGER
from kernel.paths import is_windows
from specify_cli.core.paths import locate_project_root
from specify_cli.paths import get_runtime_root, render_runtime_path
from specify_cli.paths.windows_migrate import MigrationOutcome
from specify_cli.runtime.bootstrap import ensure_runtime
from specify_cli.runtime.migrate import ConflictReason, MigrationReport, execute_migration

if TYPE_CHECKING:
    from charter.activation.api import LedgerMove

app = typer.Typer(
    name="migrate",
    help=("Migration commands: update .kittify/ layout and backfill identity fields in legacy missions."),
    no_args_is_help=False,
    invoke_without_command=True,
)

# Hoisted flag/help/label literals for the backfill-runtime-state command (S1192):
# option strings, help text, and summary labels would otherwise repeat across the
# command signature, the JSON payload, and the rich summary printer.
_RUNTIME_STATE_CMD = "backfill-runtime-state"

# Hoisted literals for the backfill-wp-status command (#5579).
_WP_STATUS_CMD = "backfill-wp-status"
_EVIDENCE_MANIFEST_FLAG = "--evidence-manifest"
_WP_STATUS_DRY_RUN_HELP = "Report per-Mission would-seed plans; write nothing."
_WP_STATUS_MANIFEST_HELP = (
    "YAML file marking Missions finished: missions: {<slug>: {reason: <text>}}. "
    "Applies only to WPs seeded in the same run, so it must be complete on the first live run."
)
_WP_STATUS_JSON_HELP = "Emit the per-Mission repair result and summary as structured JSON."
_VERDICT_PROVENANCE_CMD = "backfill-verdict-provenance"
_DRY_RUN_FLAG = "--dry-run"
_MISSION_FLAG = "--mission"
_MISSION_METAVAR = "HANDLE"
_JSON_FLAG = "--json"
_DRY_RUN_HELP = "Seed nothing and flip nothing; report per-mission would-seed counts and would-flip."
_MISSION_HELP = "Scope to a single mission (mission_id / mid8 / slug). Omit to process the whole corpus."
_JSON_HELP = "Emit the per-mission cutover result list as structured JSON."
_RUNTIME_STATE_SUMMARY_TITLE = "backfill-runtime-state summary"
_LABEL_FLIPPED = "Flipped"
_LABEL_WOULD_FLIP = "Would flip"
_LABEL_WOULD_SEED = "Would seed (verify pending)"
_LABEL_SKIPPED = "Skipped (already migrated)"
_LABEL_FAILED = "Failed"

#: Header for the FR-010 boundary consumer of WP05's process-level capture-failure
#: flag (``specify_cli.sync.emitter.captured_failures``). Surfaced at the cutover
#: epilogue when the emitter swallowed an unrecoverable capture failure during the
#: run — observable (report + non-zero), non-fatal to the command's own success
#: computation (it never crashes the command or rewrites the cutover verdict).
_CAPTURE_FAILURE_HEADER = "Unrecoverable capture failure(s) recorded during this run:"

#: WP02 (rc3 mission-type backfill, campsite M1 — S1192 fold): the "could not
#: locate project root" message was previously re-spelled at 5 call sites
#: across this module. Every ``locate_project_root() is None`` guard (existing
#: and this WP's new ``backfill-mission-type`` command) now shares this one
#: constant.
_NO_PROJECT_ROOT = "Could not locate project root. No .kittify/ directory found in any parent directory."
_NO_PROJECT_ROOT_CODE = "NO_PROJECT_ROOT"

#: WP02 (campsite M2): ``backfill-mission-type`` reuses the hoisted
#: ``_DRY_RUN_FLAG``/``_MISSION_FLAG``/``_MISSION_METAVAR``/``_JSON_FLAG``
#: option strings above rather than re-spelling them. ``_DRY_RUN_HELP`` above
#: is worded for the runtime-state cutover ("seed"/"flip") and does not
#: describe writing a ``mission_type`` key, so this is the one new
#: command-specific help constant the fold allows; ``_MISSION_HELP`` /
#: ``_JSON_HELP`` are reused as-is.
_MISSION_TYPE_DRY_RUN_HELP = "Report what would change without writing any files. The JSON shape is identical to a live run."
_MISSION_TYPE_SUMMARY_TITLE = "backfill-mission-type summary"
#: ``backfill_mission_type_repo`` scopes ``--mission`` by directory-name slug only
#: (``kitty-specs/<slug>``), so this command must NOT reuse ``_MISSION_HELP`` /
#: ``_MISSION_METAVAR`` ("HANDLE"), which advertise mid8 / mission_id selector
#: resolution the backend does not honour (a mid8 would raise MissionNotFoundError).
_MISSION_TYPE_MISSION_HELP = "Scope to a single mission slug (e.g. 083-foo). Omit to process all missions."
_MISSION_TYPE_MISSION_METAVAR = "SLUG"
_MISSION_TYPE_JSON_HELP = "Emit the per-mission backfill result list as structured JSON."
_MISSION_TYPE_MANUAL_DIAGNOSTIC = (
    "Fix: assign a mission type whose governance profile resolves at some layer (built-in / org / project), or author/activate that type. Not necessarily a typo."
)

#: #4964: the group's own forwardable flags, by their typer/click
#: parameter name. Order is the order they are checked in
#: ``_forward_or_refuse_group_flags``; it has no other significance.
_GROUP_FORWARDABLE_PARAMS: tuple[str, ...] = ("dry_run", "verbose", "force")

#: Group-flag forward-or-refuse help suffix, shared by ``--dry-run``,
#: ``--verbose``/``-v`` and ``--force`` below so the policy is spelled once.
_GROUP_FLAG_FORWARDING_HELP = "Before a subcommand, forwarded if the subcommand declares it, else rejected (exit 2) — place it after the subcommand when unsure."


#: The ``ParameterSource`` member name for a value typed on the command line.
#: Compared by ``.name`` rather than against ``click.core.ParameterSource``:
#: typer 0.26+ vendors its own click (``typer._click``) whose enum shares no
#: identity with the real ``click`` package's (#4964).
_COMMANDLINE_SOURCE = "COMMANDLINE"


def _usage_error_class(ctx: Any) -> Callable[..., Exception]:
    """Return the ``UsageError`` of the click universe that built ``ctx``.

    ``typer>=0.24.1,<0.28`` spans two click eras: typer <=0.25 runs on the
    real ``click`` package, typer 0.26+ on its vendored ``typer._click``. A
    real-click ``UsageError`` raised inside a vendored-click dispatch is not
    caught by typer's standalone handler (it escapes as a traceback instead
    of a clean exit 2), so the class is resolved from the context's own
    ``<click>.core.Context`` base: its sibling ``<click>.exceptions`` module
    is already imported by ``core``. Falls back to the real ``click`` when
    no such base is found.
    """
    for klass in type(ctx).__mro__:
        module_name = klass.__module__
        if klass.__name__ != "Context" or not module_name.endswith(".core"):
            continue
        exceptions_module = sys.modules.get(f"{module_name.rsplit('.', 1)[0]}.exceptions")
        candidate = getattr(exceptions_module, "UsageError", None)
        if isinstance(candidate, type) and issubclass(candidate, Exception):
            return candidate
    return click.UsageError  # noqa: TID251 — documented last-resort fallback when ctx carries no click base (#4964)


def _given_on_command_line(ctx: Any, name: str) -> bool:
    """True when ``name`` was typed on the command line (click-era agnostic)."""
    source_name: str | None = parameter_source_name(ctx, name)
    return source_name == _COMMANDLINE_SOURCE


#: #5294: scope-neutral on purpose -- accurate for corpus-walk, pack-scoped
#: (``rewrite-opposed-by``) and repo-repair (``repin-hooks``) commands alike.
_NOT_MISSION_SCOPED_MSG = "`--mission` is not supported by this command: it is not mission-scoped. Drop `--mission` and re-run."


def _scoped_mission_slug(mission: str | None, repo_root: Path, *, json_output: bool) -> str | None:
    """Resolve ``--mission`` to a canonical Mission slug, or ``None`` when absent (#6347).

    Delegates to the shared :func:`~specify_cli.cli.commands.migrate.backfill_wp_status.resolve_mission_scope`
    which includes the legacy-Mission short-circuit (exact ``kitty-specs/``
    directory name) that the canonical resolver cannot serve.
    """
    from specify_cli.cli.commands.migrate.backfill_wp_status import (  # noqa: PLC0415
        resolve_mission_scope,
    )

    # Typed local: the function-level import is opaque to mypy (follow_imports
    # is skipped for specify_cli.* so narrow file checks stay narrow), so the
    # call's Any would otherwise leak through this `str | None` return.
    resolved: str | None = resolve_mission_scope(mission, repo_root, json_output=json_output)
    return resolved


class CorpusWideCommand(TyperCommand):
    """Leaf command class for non-mission-scoped ``migrate`` commands (#5294).

    Keeps the hidden ``--mission`` option declared (so it parses and
    ``--help`` is unchanged) but rejects it with a usage error (exit 2)
    instead of silently accepting and ignoring it. Being a ``TyperCommand``
    subclass, it is left alone by ``make_leaf_commands_mission_agnostic``.
    """

    def get_params(self, ctx: Any) -> Any:
        return _with_ignored_mission_option(super().get_params(ctx))

    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        remaining = super().parse_args(ctx, args)
        if _given_on_command_line(ctx, "mission"):
            raise _usage_error_class(ctx)(_NOT_MISSION_SCOPED_MSG, ctx=ctx)
        return remaining


def _flag_display(opts: list[str]) -> str:
    """Every spelling of a flag, short form first (``-v/--verbose``).

    Click does not record which spelling the user typed, so naming them all
    guarantees the token the user actually gave appears in the message.
    """
    return "/".join(sorted(opts, key=len))


def _forward_or_refuse_group_flags(ctx: typer.Context) -> None:
    """Forward group-level flags to the invoked subcommand, or refuse them.

    #4964: a group flag
    (``--dry-run`` / ``--verbose``/``-v`` / ``--force``) given on the command
    line before a subcommand is silently dropped by Click's own dispatch —
    the group callback returns before the subcommand ever sees it. This
    closes that gap: for each group flag actually typed on the command line
    (its parameter source is ``COMMANDLINE``) with a truthy value, look up
    the invoked subcommand's own declared params
    (``ctx.command.get_command(ctx, sub).params``). If the subcommand
    declares the same flag name, forward the value via ``ctx.default_map``
    — Click builds the subcommand's own context AFTER this callback
    returns, so a flag given directly after the subcommand still wins over
    a forwarded one. If the subcommand does not declare it, refuse
    with a usage error (exit 2) *before* the subcommand runs, so nothing is
    ever silently dropped — the message names the flag, the subcommand,
    and the next action.

    Every click touchpoint is duck-typed (``get_command``, the parameter
    source's ``.name``, :func:`_usage_error_class`) so the helper works in
    both the real-click and the vendored ``typer._click`` eras.
    """
    sub_name = ctx.invoked_subcommand
    if sub_name is None:
        return
    get_command = getattr(ctx.command, "get_command", None)
    if get_command is None:
        return
    sub_command = get_command(ctx, sub_name)
    if sub_command is None:
        return
    sub_param_names = {param.name for param in sub_command.params}

    forwarded: dict[str, Any] = {}
    for name in _GROUP_FORWARDABLE_PARAMS:
        if not _given_on_command_line(ctx, name):
            continue
        value = ctx.params.get(name)
        if not value:
            continue
        if name in sub_param_names:
            forwarded[name] = value
            continue
        group_param = next(p for p in ctx.command.params if p.name == name)
        flag = _flag_display(list(group_param.opts))
        raise _usage_error_class(ctx)(
            f"'{flag}' is not supported by 'migrate {sub_name}': that subcommand declares no such option, "
            f"so it cannot be forwarded. Drop the flag, or run 'spec-kitty migrate {sub_name} --help' "
            "to see the options it supports.",
            ctx=ctx,
        )

    if forwarded:
        default_map = ctx.default_map or {}
        sub_defaults = {**default_map.get(sub_name, {}), **forwarded}
        ctx.default_map = {**default_map, sub_name: sub_defaults}


#: Operator wording per conflict reason (#5450); keyed by the stable enum.
_CONFLICT_REASON_TEXT: dict[ConflictReason, str] = {
    ConflictReason.DESTINATION_EXISTS: "override already exists",
    ConflictReason.DESTINATION_PARENT_BLOCKED: "a non-folder blocks the overrides path",
    ConflictReason.SOURCE_IS_SYMLINK: "legacy file is a symbolic link",
}

_MIGRATION_COMPLETE_CLEAN = "\n[green]Migration complete.[/green] Zero legacy warnings expected. Run `spec-kitty config --show-origin` to verify resolution tiers."


def _render_conflict_summary(report: MigrationReport, *, dry_run: bool) -> None:
    """Print the always-visible count of legacy files that were NOT moved (#5450)."""
    if not report.conflicts:
        return
    count = len(report.conflicts)
    if dry_run:
        console.print(f"  [yellow]{count} files would NOT be moved to overrides/ -- would be kept in place (review the legacy copies)[/yellow]")
    else:
        console.print(f"  [yellow]{count} files NOT moved to overrides/ -- kept in place (review the legacy copies)[/yellow]")


def _render_conflict_details(report: MigrationReport) -> None:
    """Print one verbose line per conflict, naming the reason (#5450)."""
    for conflict in report.conflicts:
        reason = _CONFLICT_REASON_TEXT[conflict.reason]
        console.print(f"    [yellow]not moved ({reason}): {conflict.source} -> {conflict.destination}[/yellow]")


def _render_completion(report: MigrationReport) -> None:
    """Print the closing message of a real run, honest about conflicts (#5450)."""
    if not report.conflicts:
        console.print(_MIGRATION_COMPLETE_CLEAN)
        return
    console.print(
        f"\n[yellow]Migration complete with {len(report.conflicts)} file(s) not moved.[/yellow] "
        "The legacy copies were left in place because an override already exists, a non-folder blocks "
        "the overrides path, or the file is a symbolic link; run `spec-kitty migrate --dry-run --verbose` "
        "to list them, then delete the ones you no longer need. "
        "Run `spec-kitty config --show-origin` to verify resolution tiers."
    )


def _parsed_subcommand_params(ctx: typer.Context) -> dict[str, Any] | None:
    """The invoked subcommand's parameters as Click will parse them, or ``None`` when it will not run.

    The group callback runs before the subcommand's own parse. Parsing its arguments here,
    with the subcommand's own parser, reads ``--dry-run`` and ``--project-root`` as the
    command will (a token test would take ``--mission --dry-run`` for a preview). A parse
    that ends in help or a usage error returns ``None``: the real parse reports it.

    It fails closed. When the subcommand's arguments cannot be told from the command line
    (its name is not on it, or it is there more than once and the first reading does not
    parse), the result is the empty mapping: no ``--dry-run`` and no ``--project-root``, so
    the caller judges the current directory's project as a real run.
    """
    group: Any = ctx.command
    name = ctx.invoked_subcommand
    command = group.get_command(ctx, name) if name else None
    if command is None or name is None:
        return None
    # Click has already taken the subcommand's arguments off ``ctx``; the root group keeps
    # the whole command line (``sys.argv`` is not the command line under an in-process runner).
    line = list(ctx.meta.get(ROOT_COMMAND_ARGS_META_KEY, sys.argv[1:]))
    positions = [index for index, token in enumerate(line) if token == name]
    for position in positions:
        try:
            sub_ctx = command.make_context(name, line[position + 1 :], parent=ctx)
        except Exception as exc:  # noqa: BLE001 - help exit or usage error, in either click era; the real parse raises it again
            if getattr(exc, "exit_code", None) == 0:
                return None  # help: an eager exit, whichever token is the subcommand
            continue
        return dict(sub_ctx.params)
    # One occurrence that does not parse is the command's own usage error. Anything else
    # leaves the arguments unknown.
    return None if len(positions) == 1 else {}


def _refuse_below_upgrade_floor(ctx: typer.Context, *, dry_run: bool) -> None:
    """The upgrade floor for ``migrate`` (#8132): the root gate never runs for this group."""
    from specify_cli.migration.gate import check_upgrade_floor_for_migrate  # noqa: PLC0415

    if ctx.invoked_subcommand is None:
        check_upgrade_floor_for_migrate(None, dry_run=dry_run, project_root=None)
        return
    params = _parsed_subcommand_params(ctx)
    if params is None:
        return
    project_root = params.get("project_root")
    check_upgrade_floor_for_migrate(
        ctx.invoked_subcommand,
        dry_run=dry_run or params.get("dry_run") is True,
        project_root=Path(project_root) if isinstance(project_root, (str, Path)) else None,  # Click hands a path option over as text
    )


@app.callback(invoke_without_command=True)
def migrate(  # noqa: C901
    ctx: typer.Context,
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help=f"Show what would change without modifying the filesystem. {_GROUP_FLAG_FORWARDING_HELP}",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help=f"Show file-by-file detail. {_GROUP_FLAG_FORWARDING_HELP}",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        help=f"Skip confirmation prompt. {_GROUP_FLAG_FORWARDING_HELP}",
    ),
) -> None:
    """Migrate project .kittify/ to centralized model.

    First ensures the global runtime is up to date, then classifies
    per-project files as identical (removed), customized (moved to
    overrides/), or project-specific (kept). Use --dry-run to preview
    changes before applying.

    Running this command multiple times is safe (idempotent). After the
    first successful run, subsequent invocations are a near-instant no-op.

    Examples:
        spec-kitty migrate --dry-run    # Preview
        spec-kitty migrate --force      # Apply without confirmation
    """
    # If a subcommand was invoked, forward-or-refuse group flags for it
    # (#4964), then don't run the migrate callback body.
    if ctx.invoked_subcommand is not None:
        _forward_or_refuse_group_flags(ctx)
        _refuse_below_upgrade_floor(ctx, dry_run=dry_run)
        return

    # Windows-only: run legacy state migration BEFORE any tracker/sync/daemon reads.
    # This ensures post-upgrade invocations pick up state from the correct root.
    # --dry-run is plumbed through: in preview mode the function computes outcomes
    # without performing any filesystem moves (FR-006, contracts/cli-migrate.md).
    if is_windows():
        from specify_cli.paths.windows_migrate import migrate_windows_state  # noqa: PLC0415

        try:
            outcomes = migrate_windows_state(dry_run=dry_run)
        except TimeoutError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(69) from exc
        _render_windows_migration_summary(console, outcomes, dry_run=dry_run)

    project_dir = locate_project_root()
    if project_dir is None:
        console.print("[red]Could not locate project root. No .kittify/ directory found in any parent directory.[/red]")
        raise typer.Exit(1)

    if not (project_dir / ".kittify").exists():
        console.print("[red]No .kittify/ directory found in current project.[/red]")
        raise typer.Exit(1)
    _refuse_below_upgrade_floor(ctx, dry_run=dry_run)

    if not dry_run and not force:
        confirmed = typer.confirm("Migrate .kittify/ to centralized model?")
        if not confirmed:
            raise typer.Abort()

    # Step 1: Ensure global runtime is installed and current.
    # This is idempotent -- fast-path returns immediately if version matches.
    if dry_run:
        console.print("[bold]Step 1:[/bold] Global runtime check (no changes in dry-run)")
    else:
        runtime_root = get_runtime_root()
        runtime_path_display = render_runtime_path(runtime_root.base)
        console.print(f"[bold]Step 1:[/bold] Ensuring global runtime ({runtime_path_display}/) is up to date...")
        ensure_runtime()
        console.print("  [green]Global runtime is current.[/green]")

    # Step 2: Per-project migration.
    console.print("[bold]Step 2:[/bold] Per-project .kittify/ cleanup...")
    report = execute_migration(project_dir, dry_run=dry_run, verbose=verbose)

    # Display results
    if dry_run:
        console.print("[bold]Dry run -- no changes made[/bold]")

    action_removed = "would remove" if dry_run else "removed"
    action_moved = "would move" if dry_run else "moved"
    # #4961: a file that differs from its shipped counterpart is PRESERVED in
    # place (customisation or outdated default alike), never removed. The label
    # must not claim "superseded (outdated defaults) -- removed" for content the
    # migration keeps (NFR-002 honest messaging).
    action_preserved = "would preserve" if dry_run else "preserved"

    console.print(f"  {len(report.removed)} files identical to global -- {action_removed}")
    if report.superseded:
        console.print(f"  {len(report.superseded)} files differ from package defaults (customised or outdated) -- {action_preserved} in place")
    console.print(f"  {len(report.moved)} files customized -- {action_moved} to overrides/")
    console.print(f"  {len(report.kept)} files project-specific -- kept")
    _render_conflict_summary(report, dry_run=dry_run)

    if report.unknown:
        console.print(f"  [yellow]{len(report.unknown)} files unknown -- kept with warning[/yellow]")

    if verbose:
        for path in report.removed:
            console.print(f"    [dim]removed: {path}[/dim]")
        for path in report.superseded:
            console.print(f"    [dim]preserved (differs from package default): {path}[/dim]")
        for src, dst in report.moved:
            console.print(f"    [blue]moved: {src} -> {dst}[/blue]")
        _render_conflict_details(report)
        for path in report.kept:
            console.print(f"    [green]kept: {path}[/green]")
        for path in report.unknown:
            console.print(f"    [yellow]unknown: {path}[/yellow]")

    if not dry_run:
        _render_completion(report)

    # Credential path decision: auth credentials stay in the runtime auth/ subdir.
    # This is a security boundary decision -- credentials have a different
    # lifecycle and permission model from runtime assets.  Documented here
    # per WP08 acceptance criteria.


@app.command(name="backfill-identity")
def backfill_identity(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit per-mission result list as structured JSON"),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help=("Report what would change without writing any files. The JSON shape is identical to a live run."),
        ),
    ] = False,
    mission: Annotated[
        str | None,
        typer.Option(
            "--mission",
            help="Scope to a single mission slug (e.g. 083-foo-bar). Omit to process all.",
            metavar="SLUG",
        ),
    ] = None,
) -> None:
    """Write a ULID mission_id into any meta.json that lacks one.

    This command is **idempotent** — running it twice produces identical
    state.  Existing ``mission_id`` values are never overwritten.  The
    command also coerces legacy string-typed ``mission_number`` values
    (e.g. ``"042"`` → ``42``) while walking each mission.

    After writing, the dossier parity hash is recomputed for every mission
    that was modified.  Individual dossier failures are logged as warnings
    and do not abort the run.

    **When to run:**

    - After upgrading from a spec-kitty version that predates ``mission_id``
    - After pulling a clone that has legacy missions (no ``mission_id``)
    - As part of CI checks on legacy repositories

    Exit codes:

    - ``0`` — all results are ``wrote`` or ``skip``
    - ``1`` — one or more ``error`` results (corrupt JSON, sentinel strings, …)

    Examples:

        spec-kitty migrate backfill-identity --dry-run --json

        spec-kitty migrate backfill-identity --mission 083-foo-bar

        spec-kitty migrate backfill-identity
    """
    from specify_cli.migration.backfill_identity import backfill_repo

    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    results = backfill_repo(repo_root, dry_run=dry_run, mission_slug=mission)

    wrote = [r for r in results if r.action == "wrote"]
    skipped = [r for r in results if r.action == "skip"]
    errored = [r for r in results if r.action == "error"]
    coerced = [r for r in results if r.number_coerced]

    if json_output:
        payload = {
            "dry_run": dry_run,
            "summary": {
                "total": len(results),
                "wrote": len(wrote),
                "skip": len(skipped),
                "error": len(errored),
                "number_coerced": len(coerced),
            },
            "results": [
                {
                    "slug": r.slug,
                    "action": r.action,
                    "mission_id": r.mission_id,
                    "number_coerced": r.number_coerced,
                    "reason": r.reason,
                }
                for r in results
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        prefix = "[dim](dry-run)[/dim] " if dry_run else ""
        console.print(f"\n{prefix}[bold]backfill-identity summary[/bold]")
        console.print(f"  Total missions scanned : {len(results)}")
        console.print(f"  Written (mission_id)   : {len(wrote)}")
        console.print(f"  Skipped (already set)  : {len(skipped)}")
        console.print(f"  Errors                 : {len(errored)}")
        console.print(f"  Number coerced         : {len(coerced)}")

        if errored:
            console.print("\n[red]Errors:[/red]")
            for r in errored:
                console.print(f"  [red]{r.slug}:[/red] {r.reason}")

        if dry_run:
            console.print("\n[dim]Dry run — no files were modified.[/dim]")
        elif wrote:
            console.print(f"\n[green]Done.[/green] {len(wrote)} mission(s) received a ``mission_id``.")
        else:
            console.print("\n[green]Done.[/green] All missions already have a ``mission_id``.")

    if errored:
        raise typer.Exit(1)


_MERGE_COMMIT_METAVAR = "SHA"

_MERGE_COMMIT_HELP = (
    "The PR merge commit that landed the mission on its target branch. "
    "Read it off the merged PR, then supply it here; the migration verifies "
    "it against git before writing anything — it must carry the mission's "
    "kitty-specs/<slug>/meta.json, its first parent must not, and it must "
    "have landed on the target branch. Every landing shape additionally "
    "needs --attest-first-landing-commit."
)

_MERGE_COMMIT_TARGET_HELP = (
    "The branch the PR merged into (the PR's base branch), for the landing "
    "check. Defaults to the mission's declared target_branch, else the "
    "repository's primary branch."
)

_MERGE_COMMIT_ATTEST_HELP = (
    "Attest that the supplied --merge-commit's first parent is the "
    "pre-landing target tip. Required for every landing shape: for a "
    "two-parent merge commit, attest the merge was performed ON the target "
    "branch (a merge performed on a mission or sibling branch and then "
    "fast-forwarded onto the target is graph-identical, and its first "
    "parent is an implementation commit, not the tip); for a single-parent "
    "landing (squash or corpus-first stack), attest the supplied commit was "
    "the FIRST commit of the landing. Git cannot prove either — and a wrong "
    "anchor silently under-scans the dead-code gate. The attestation is "
    "recorded in pr_merge_evidence, never presented as a git proof."
)

_MERGE_COMMIT_DRY_RUN_HELP = "Verify the merge evidence and report what would be written without writing any files. The JSON shape is identical to a live run."

#: Command-specific --json help (``_JSON_HELP`` is worded for the runtime-state
#: cutover's "seed/flip" results and does not describe this single-mission row).
_MERGE_COMMIT_JSON_HELP = "Emit the per-mission backfill result row as structured JSON."


@app.command(name="backfill-merge-commit")
def backfill_merge_commit_cmd(
    mission: Annotated[
        str,
        typer.Option(
            _MISSION_FLAG,
            help="Mission to repair (mission_id / mid8 / slug).",
            metavar=_MISSION_METAVAR,
        ),
    ],
    merge_commit: Annotated[
        str,
        typer.Option(
            "--merge-commit",
            help=_MERGE_COMMIT_HELP,
            metavar=_MERGE_COMMIT_METAVAR,
        ),
    ],
    target_branch: Annotated[
        str | None,
        typer.Option(
            "--target-branch",
            help=_MERGE_COMMIT_TARGET_HELP,
        ),
    ] = None,
    attest_first_landing: Annotated[
        bool,
        typer.Option(
            "--attest-first-landing-commit",
            help=_MERGE_COMMIT_ATTEST_HELP,
        ),
    ] = False,
    dry_run: Annotated[bool, typer.Option(_DRY_RUN_FLAG, help=_MERGE_COMMIT_DRY_RUN_HELP)] = False,
    json_output: Annotated[bool, typer.Option(_JSON_FLAG, help=_MERGE_COMMIT_JSON_HELP)] = False,
) -> None:
    """Record a GitHub PR's real merge commit as a mission's review baseline (#4231).

    A Mission that lands through its pull-request merge
    (``acceptance_mode: pr``) never passes through ``spec-kitty consolidate``,
    so its ``meta.json`` never carried
    ``baseline_merge_commit`` — leaving ``spec-kitty review --mode post-merge``
    unreachable (``MISSION_REVIEW_MODE_MISMATCH``) and the lightweight
    dead-code gate failing a cleanly merged mission. This command repairs
    that state from REAL evidence: the merge commit you supply is verified
    against git (it must resolve in this repository, carry the mission's
    ``kitty-specs/<slug>/meta.json``, its first parent must not — proving it
    is the commit that introduced the mission corpus — and it must have
    landed on the target branch, so an unmerged mission-branch commit is
    refused) before ``baseline_merge_commit`` (the first parent) and the
    provenance pair ``pr_merge_commit`` (the landing commit itself) /
    ``pr_merge_evidence`` (what the anchor's completeness rests on) are
    written through the same canonical seam ``spec-kitty consolidate`` and
    ``accept --mode pr --merge-commit`` use.

    **What the anchor proves depends on the landing shape — and on your
    attestation, never on git.** Checks 1–6 prove the commit landed on the
    target branch and introduced the mission corpus; they cannot prove its
    first parent is the PRE-LANDING TARGET TIP for any shape. A two-parent
    merge commit's first parent is the tip only if the merge was performed
    on the target branch — an internal merge (the corpus branch merged into
    the implementation branch, the target then fast-forwarded to the
    result) is graph-identical and its first parent is an implementation
    commit. A single-parent landing commit (squash, or a corpus-first stack)
    has the tip as its parent only if it was the first commit of the
    landing. Both shapes therefore require ``--attest-first-landing-commit``
    — your explicit attestation — and record it as the anchor's evidence
    class (``pr_merge_evidence: merge-commit-parent-attested`` /
    ``corpus-parent-attested``), so the anchor's completeness rests on a
    recorded operator attestation, never on a claim git did not make.
    Anchoring at the wrong tip would silently under-scan the dead-code
    gate. Full forge commit-list evidence, which would prove the tip
    outright, is tracked in #4277.

    **Idempotent**: a mission whose ``meta.json`` already carries a
    ``baseline_merge_commit`` is skipped and never overwritten.

    Exit codes:

    - ``0`` — recorded, skipped (already recorded), or ``--dry-run``
    - ``1`` — the merge evidence could not be verified, or the mission handle
      is unknown

    Examples:

        spec-kitty migrate backfill-merge-commit --mission 321-mission --merge-commit <sha> --dry-run

        spec-kitty migrate backfill-merge-commit --mission 321-mission --merge-commit <sha>
    """
    from specify_cli.cli.selector_resolution import resolve_mission_handle
    from specify_cli.core.paths import MissionMetaReadError, load_meta_fail_closed
    from specify_cli.consolidation.baseline import (
        ANCHOR_EVIDENCE_MERGE_COMMIT_PARENT_ATTESTED,
        BaselineMergeCommitError,
        PrMergeEvidenceError,
        record_pr_merge_baseline_for_mission,
        resolve_primary_meta_dir,
        verify_pr_merge_evidence,
    )

    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    # Route --mission through the canonical handle resolver so mission_id /
    # mid8 / slug all resolve. resolve_mission_handle prints + exits on an
    # unknown/ambiguous handle.
    resolved = resolve_mission_handle(mission, repo_root, json_mode=json_output)

    # The skip-check reads the SAME primary leg the write targets (not the
    # kind-blind handle dir, which can be the coordination surface).
    primary_meta_dir = resolve_primary_meta_dir(repo_root, resolved.mission_slug)

    result = {
        "slug": resolved.mission_slug,
        "action": "error",
        "reason": "",
        "pr_merge_commit": None,
        "baseline_merge_commit": None,
        "pr_merge_evidence": None,
    }
    try:
        try:
            working_meta = load_meta_fail_closed(primary_meta_dir) or {}
        except MissionMetaReadError as exc:
            raise PrMergeEvidenceError(f"meta.json is unreadable ({exc})") from exc
        if str(working_meta.get("baseline_merge_commit") or "").strip():
            result["action"] = "skip"
            result["reason"] = "baseline_merge_commit already recorded"
        else:
            evidence = verify_pr_merge_evidence(
                repo_root,
                resolved.mission_slug,
                merge_commit,
                target_ref=target_branch,
                attest_first_landing=attest_first_landing,
            )
            result["pr_merge_commit"] = evidence.pr_merge_commit
            result["baseline_merge_commit"] = evidence.baseline_merge_commit
            result["pr_merge_evidence"] = evidence.anchor_evidence
            if not dry_run:
                record_pr_merge_baseline_for_mission(
                    repo_root,
                    resolved.mission_slug,
                    merge_commit,
                    target_ref=target_branch,
                    attest_first_landing=attest_first_landing,
                )
            result["action"] = "would_write" if dry_run else "wrote"
            if evidence.anchor_evidence == ANCHOR_EVIDENCE_MERGE_COMMIT_PARENT_ATTESTED:
                result["reason"] = (
                    "verified against git: the commit landed on the target "
                    "branch and introduced the mission corpus; its first "
                    "parent is the pre-landing target tip by your "
                    "--attest-first-landing-commit attestation that the "
                    "merge was performed on the target branch — git cannot "
                    "prove this for a two-parent landing (an internal merge "
                    "is graph-identical)"
                )
            else:
                result["reason"] = (
                    "verified against git: the commit landed on the target "
                    "branch and introduced the mission corpus; its first "
                    "parent is the pre-landing target tip by your "
                    "--attest-first-landing-commit attestation — git cannot "
                    "prove this for a single-parent landing"
                )
    except (PrMergeEvidenceError, BaselineMergeCommitError, OSError) as exc:
        # The verify leg raises PrMergeEvidenceError; the delegated write leg
        # (record_pr_merge_baseline_for_mission -> record_baseline_merge_commit)
        # can raise the sibling BaselineMergeCommitError (not a
        # PrMergeEvidenceError subclass), and write_meta can raise OSError.
        # Both must land on this same structured error lane + Exit(1) instead
        # of an uncaught traceback — mirrors the broad catch the accept
        # `--merge-commit` handler already applies to the same write call.
        result["reason"] = str(exc)

    if json_output:
        print(json.dumps({"dry_run": dry_run, "results": [result]}, indent=2))
    else:
        prefix = "[dim](dry-run)[/dim] " if dry_run else ""
        console.print(f"\n{prefix}[bold]backfill-merge-commit summary[/bold]")
        console.print(f"  Mission               : {result['slug']}")
        console.print(f"  Action                : {result['action']}")
        if result["pr_merge_commit"]:
            console.print(f"  PR merge commit       : {result['pr_merge_commit']}")
            console.print(f"  baseline_merge_commit : {result['baseline_merge_commit']}")
            console.print(f"  pr_merge_evidence     : {result['pr_merge_evidence']}")
        console.print(f"  Reason                : {result['reason']}")
        if dry_run:
            console.print("\n[dim]Dry run — no files were modified.[/dim]")

    if result["action"] == "error":
        raise typer.Exit(1)


def _run_restamp_single_branch(repo_root: Path, *, dry_run: bool, json_output: bool, mission: str | None) -> None:
    """``--restamp-single-branch`` arm of ``backfill-topology`` (#5100 IC-02).

    Calls the same :func:`~specify_cli.migration.backfill_topology.restamp_single_branch_with_code_lanes`
    the forward migration ``m_4_0_0rc5_single_branch_code_lanes_restamp`` drives
    -- re-stamps every ``single_branch`` mission whose ``lanes.json`` has a
    code lane (Invariant T-1 violation) to ``topology: lanes``. Kept as its
    own function so the command entry point stays simple (Sonar complexity).
    Honours ``--mission`` (review cycle-1 nit 4: it must never be silently
    ignored).
    """
    from specify_cli.migration.backfill_topology import restamp_single_branch_with_code_lanes

    results = restamp_single_branch_with_code_lanes(repo_root, dry_run=dry_run, mission_slug=mission)
    restamped = [r for r in results if r.action == "restamped"]
    skipped = [r for r in results if r.action == "skip"]
    errored = [r for r in results if r.action == "error"]

    if json_output:
        payload = {
            "dry_run": dry_run,
            "summary": {
                "total": len(results),
                "restamped": len(restamped),
                "skip": len(skipped),
                "error": len(errored),
            },
            "results": [{"slug": r.slug, "action": r.action, "reason": r.reason} for r in results],
        }
        print(json.dumps(payload, indent=2))
    else:
        prefix = "[dim](dry-run)[/dim] " if dry_run else ""
        console.print(f"\n{prefix}[bold]backfill-topology --restamp-single-branch summary[/bold]")
        console.print(f"  Total missions scanned      : {len(results)}")
        console.print(f"  Re-stamped (single_branch -> lanes) : {len(restamped)}")
        console.print(f"  Skipped (no violation)      : {len(skipped)}")
        console.print(f"  Errors                      : {len(errored)}")
        if errored:
            console.print("\n[red]Errors:[/red]")
            for r in errored:
                console.print(f"  [red]{r.slug}:[/red] {r.reason}")
        if dry_run:
            console.print("\n[dim]Dry run — no files were modified.[/dim]")
        elif restamped:
            console.print(f"\n[green]Done.[/green] {len(restamped)} mission(s) re-stamped to ``lanes``.")
        else:
            console.print("\n[green]Done.[/green] No un-migrated single_branch mission found.")

    if errored:
        raise typer.Exit(1)


@app.command(name="backfill-topology")
def backfill_topology(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit per-mission result list as structured JSON"),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help=("Report what would change without writing any files. The JSON shape is identical to a live run."),
        ),
    ] = False,
    mission: Annotated[
        str | None,
        typer.Option(
            "--mission",
            help="Scope to a single mission slug (e.g. 083-foo-bar). Omit to process all.",
            metavar="SLUG",
        ),
    ] = None,
    restamp_single_branch: Annotated[
        bool,
        typer.Option(
            "--restamp-single-branch",
            help=(
                "Re-stamp every single_branch mission whose lanes.json has a code lane "
                "to topology: lanes (Invariant T-1 repair, #5100). Mutually exclusive "
                "with the ordinary backfill this command otherwise runs; combine with "
                "--dry-run to preview."
            ),
        ),
    ] = False,
) -> None:
    """Persist each legacy mission's MissionTopology into its meta.json.

    Computes every mission's topology (the coordination × lanes grid cell) from
    its current on-disk signals via the single WP01 classifier and writes it to
    ``meta.json`` as the authoritative ``topology`` value. This command is
    **idempotent** — a mission that already has a valid ``topology`` is skipped
    and its value is never overwritten.

    Exit codes:

    - ``0`` — all results are ``wrote`` or ``skip``
    - ``1`` — one or more ``error`` results (corrupt / unreadable meta.json)

    Examples:

        spec-kitty migrate backfill-topology --dry-run --json

        spec-kitty migrate backfill-topology --mission 083-foo-bar

        spec-kitty migrate backfill-topology

        spec-kitty migrate backfill-topology --restamp-single-branch --dry-run
    """
    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    if restamp_single_branch:
        _run_restamp_single_branch(repo_root, dry_run=dry_run, json_output=json_output, mission=mission)
        return

    from specify_cli.migration.backfill_topology import backfill_topology_repo

    results = backfill_topology_repo(repo_root, dry_run=dry_run, mission_slug=mission)

    wrote = [r for r in results if r.action == "wrote"]
    skipped = [r for r in results if r.action == "skip"]
    errored = [r for r in results if r.action == "error"]

    if json_output:
        payload = {
            "dry_run": dry_run,
            "summary": {
                "total": len(results),
                "wrote": len(wrote),
                "skip": len(skipped),
                "error": len(errored),
            },
            "results": [
                {
                    "slug": r.slug,
                    "action": r.action,
                    "topology": r.topology,
                    "reason": r.reason,
                }
                for r in results
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        prefix = "[dim](dry-run)[/dim] " if dry_run else ""
        console.print(f"\n{prefix}[bold]backfill-topology summary[/bold]")
        console.print(f"  Total missions scanned : {len(results)}")
        console.print(f"  Written (topology)     : {len(wrote)}")
        console.print(f"  Skipped (already set)  : {len(skipped)}")
        console.print(f"  Errors                 : {len(errored)}")

        if errored:
            console.print("\n[red]Errors:[/red]")
            for r in errored:
                console.print(f"  [red]{r.slug}:[/red] {r.reason}")

        if dry_run:
            console.print("\n[dim]Dry run — no files were modified.[/dim]")
        elif wrote:
            console.print(f"\n[green]Done.[/green] {len(wrote)} mission(s) received a ``topology``.")
        else:
            console.print("\n[green]Done.[/green] All missions already have a ``topology``.")

    if errored:
        raise typer.Exit(1)


@app.command(name="backfill-mission-type")
def backfill_mission_type_cmd(
    json_output: Annotated[bool, typer.Option(_JSON_FLAG, help=_MISSION_TYPE_JSON_HELP)] = False,
    dry_run: Annotated[bool, typer.Option(_DRY_RUN_FLAG, help=_MISSION_TYPE_DRY_RUN_HELP)] = False,
    mission: Annotated[
        str | None,
        typer.Option(
            _MISSION_FLAG,
            help=_MISSION_TYPE_MISSION_HELP,
            metavar=_MISSION_TYPE_MISSION_METAVAR,
        ),
    ] = None,
) -> None:
    """Mint a profile-resolving ``mission_type`` into legacy ``meta.json`` (rc3 M0).

    Legacy missions store their type only in the deprecated ``mission`` field.
    This command writes a canonical ``mission_type`` for every candidate whose
    legacy value resolves a governance profile at *any* layer (built-in / org
    / project) — activation-independent, per the M3 tolerance authority.  A
    mission that already has a ``mission_type`` key is always skipped and
    left byte-for-byte unchanged.

    This command is **idempotent** — running it twice reports ``wrote=0`` on
    the second pass.

    A candidate whose legacy value resolves **no** governance profile is
    never written; it is reported ``needs_manual_resolution`` instead. This
    does **not** by itself fail the command — see the exit codes below — but
    a distinct, actionable diagnostic is printed naming the affected
    mission(s): the fix is to assign a valid mission type whose governance
    profile resolves at some layer, or to author/activate that type. It is
    not necessarily a typo.

    Exit codes:

    - ``0`` — ``--dry-run`` (always, regardless of findings), or a live run
      with zero ``error`` results (``needs_manual_resolution`` alone does not
      fail the command)
    - ``1`` — a live run with one or more ``error`` results (corrupt /
      unreadable ``meta.json``), or ``--mission`` naming a slug that has no
      matching directory under ``kitty-specs/``

    Examples:

        spec-kitty migrate backfill-mission-type --dry-run --json

        spec-kitty migrate backfill-mission-type --mission 083-foo-bar

        spec-kitty migrate backfill-mission-type
    """
    from specify_cli.migration.backfill_mission_type import backfill_mission_type_repo
    from specify_cli.mission import MissionNotFoundError

    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    try:
        results = backfill_mission_type_repo(repo_root, dry_run=dry_run, mission_slug=mission)
    except MissionNotFoundError as exc:
        # FR-008/AC-9: a structured, non-zero-exit error — never the sibling
        # backfills' silent warn-and-return-empty path.
        _error(str(exc))
        raise typer.Exit(1) from exc

    if json_output:
        print(json.dumps(_mission_type_payload(results, dry_run=dry_run), indent=2))
    else:
        _print_mission_type_summary(results, dry_run=dry_run)

    # FR-007/AC-8: a live run fails iff error > 0. --dry-run always exits 0
    # (even over an error mission — the run made no changes to judge).
    # needs_manual_resolution alone never fails the command.
    errored = [r for r in results if r.action == "error"]
    if not dry_run and errored:
        raise typer.Exit(1)


@app.command(name="charter-encoding")
def charter_encoding(
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help=("Show what would change without writing any files.  Returns exit 0 unless ambiguous files are found."),
        ),
    ] = False,
    yes: Annotated[
        bool,
        typer.Option(
            "--yes",
            "-y",
            help=(
                "Apply normalizations without prompting.  "
                "Exits non-zero if any file is ambiguous (CI-safe).  "
                "Do NOT pass --yes to silently bypass ambiguous files — "
                "manual repair is required for those."
            ),
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit a JSON-stable summary report on stdout."),
    ] = False,
    mission: Annotated[
        str | None,
        typer.Option(
            _MISSION_FLAG,
            help=_MISSION_HELP,
            metavar=_MISSION_METAVAR,
        ),
    ] = None,
    project_root: Annotated[
        Path,
        typer.Option(
            "--project-root",
            help="Root of the Spec Kitty project (default: current working directory).",
            metavar="DIR",
        ),
    ] = Path("."),
) -> None:
    """Scan charter content for non-UTF-8 encodings; normalize-or-fail-loud.

    Walks every existing mission's charter content
    (``kitty-specs/*/charter/*.{yaml,md,txt}``) and the global charter store
    (``.kittify/charter/*.{yaml,md,txt}``), detects the encoding of each file
    via the WP06 chokepoint, and either:

    \\b
    * **skips** the file (already pure UTF-8; idempotency pre-check passes)
    * **normalizes** the file to UTF-8 in-place with a provenance record
    * **surfaces** the file as ambiguous (exits non-zero; manual repair required)

    This migration is **idempotent** (NFR-006): running it twice on an
    already-normalized corpus is a near-instant no-op — no new provenance
    records are written for already-UTF-8 files.

    Implements FR-026, FR-027, NFR-006.

    ``--mission`` (#6347) narrows the walk to one Mission's charter content and
    **excludes the global charter store**, which is reported in both the human
    summary and the ``--json`` payload (``global_store_excluded``) and left
    byte-for-byte untouched. Omitting ``--mission`` keeps the corpus-wide walk,
    global store included, exactly as before.

    Exit codes:

    - ``0`` — the walked corpus (the scoped Mission, or the whole corpus when
      ``--mission`` is omitted) is fully UTF-8 compliant (all files
      already-UTF-8 or successfully normalized)
    - ``1`` — one or more walked files are ambiguous (manual repair required)
    - ``2`` — the ``--mission`` handle does not resolve (human mode)
    - ``1`` — the ``--mission`` handle does not resolve (``--json`` mode)

    Examples:

        spec-kitty migrate charter-encoding --dry-run

        spec-kitty migrate charter-encoding --yes --json

        spec-kitty migrate charter-encoding --mission 042-my-mission --yes

        spec-kitty migrate charter-encoding
    """
    from specify_cli.cli.commands.migrate.charter_encoding import (  # noqa: PLC0415
        run_charter_encoding_migration,
    )

    resolved_root = project_root.resolve()
    mission_slug = _scoped_mission_slug(mission, resolved_root, json_output=json_output)
    exit_code = run_charter_encoding_migration(
        project_root=resolved_root,
        dry_run=dry_run,
        yes=yes,
        json_output=json_output,
        mission_slug=mission_slug,
    )
    if exit_code != 0:
        raise typer.Exit(exit_code)


@app.command(name="backfill-provenance")
def backfill_provenance(
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help=("Report what would be stamped without writing any files. The JSON shape is identical to a live run."),
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit a JSON-stable summary report on stdout."),
    ] = False,
    mission: Annotated[
        str | None,
        typer.Option(
            _MISSION_FLAG,
            help=_MISSION_HELP,
            metavar=_MISSION_METAVAR,
        ),
    ] = None,
    project_root: Annotated[
        Path,
        typer.Option(
            "--project-root",
            help="Root of the Spec Kitty project (default: current working directory).",
            metavar="DIR",
        ),
    ] = Path("."),
) -> None:
    """FR-014: backfill provenance onto legacy acceptance-matrix.json invariants.

    Walks every ``kitty-specs/*/acceptance-matrix.json`` and, for each negative
    invariant whose ``result`` is not ``pending`` and lacks ``provenance_origin``,
    stamps the ``legacy_unrecorded`` sentinel (data-model.md NI-1 / contract
    ``negative-invariant-provenance.md`` C1). ``verified_ref`` and
    ``verified_surface_kind`` are left null for those rows — the sentinel means
    the surface a pre-schema judgement was established against is genuinely
    unknowable, not empty by omission.

    This migration is **idempotent** (NI-2 / C3): re-running it on an
    already-migrated corpus is a no-op — a row already carrying
    ``provenance_origin`` (``recorded`` or ``legacy_unrecorded``) is never
    re-stamped.

    The whole-corpus write is enrolled in a commit-or-revert transaction: on
    any failure partway through, every file already written in that run is
    restored to its pre-migration bytes — no partial migration state is left
    on disk.

    AM-4: this migration never auto-archives. A matrix it cannot parse is
    reported as an error and skipped; it never routes into an archive
    operation.

    ``--mission`` (#6347) narrows the walk to that one Mission's acceptance
    matrix; omitting it keeps the whole-corpus walk exactly as before.

    Exit codes:

    - ``0`` — every matrix migrated cleanly (or needed no change)
    - ``1`` — one or more matrices could not be parsed (see the reported errors)
    - ``2`` — the ``--mission`` handle does not resolve (human mode)
    - ``1`` — the ``--mission`` handle does not resolve (``--json`` mode)

    Examples:

        spec-kitty migrate backfill-provenance --dry-run

        spec-kitty migrate backfill-provenance --json

        spec-kitty migrate backfill-provenance --mission 042-my-mission --dry-run

        spec-kitty migrate backfill-provenance
    """
    from specify_cli.cli.commands.migrate.backfill_provenance import (  # noqa: PLC0415
        run_backfill_provenance_migration,
    )

    resolved_root = project_root.resolve()
    mission_slug = _scoped_mission_slug(mission, resolved_root, json_output=json_output)
    summary = run_backfill_provenance_migration(resolved_root, dry_run=dry_run, mission_slug=mission_slug)

    if json_output:
        payload = {
            "dry_run": summary.dry_run,
            "result": summary.result,
            "mission": summary.mission_slug,
            "summary": {
                "files_inspected": summary.files_inspected,
                "migrated": len(summary.migrated),
                "unchanged": len(summary.unchanged),
                "errors": len(summary.errors),
                "invariants_stamped": summary.stamped_total,
            },
            "migrated": [{"path": str(record.path), "invariants_stamped": record.invariants_stamped} for record in summary.migrated],
            "errors": [{"path": str(error.path), "message": error.message} for error in summary.errors],
        }
        print(json.dumps(payload, indent=2))
    else:
        prefix = "[dim](dry-run)[/dim] " if dry_run else ""
        console.print(f"\n{prefix}[bold]backfill-provenance summary[/bold]")
        console.print(f"  Scope              : {summary.mission_slug or 'whole corpus'}")
        console.print(f"  Matrices scanned   : {summary.files_inspected}")
        console.print(f"  Migrated (files)   : {len(summary.migrated)}")
        console.print(f"  Invariants stamped : {summary.stamped_total}")
        console.print(f"  Unchanged          : {len(summary.unchanged)}")
        console.print(f"  Errors             : {len(summary.errors)}")

        if summary.errors:
            console.print("\n[red]Errors:[/red]")
            for error in summary.errors:
                console.print(f"  [red]{error.path}:[/red] {error.message}")

        if dry_run:
            console.print("\n[dim]Dry run — no files were modified.[/dim]")
        elif summary.migrated:
            console.print(f"\n[green]Done.[/green] {len(summary.migrated)} matrix file(s) received the legacy_unrecorded sentinel.")
        elif summary.mission_slug is not None and summary.files_inspected == 0:
            # #6347 review r2 (F4): "corpus"/"already carries" both lie about a
            # scoped run that found no matrix at all -- say exactly that instead.
            console.print(f"\n[yellow]No acceptance matrix found for Mission {summary.mission_slug}.[/yellow] Nothing to migrate.")
        else:
            # A scoped no-op must not claim "the corpus" was inspected (#6347 review F1).
            target = f"Mission {summary.mission_slug}" if summary.mission_slug else "Corpus"
            console.print(f"\n[green]Done.[/green] {target} already carries provenance.")

    if summary.errors:
        raise typer.Exit(1)


@app.command(name="normalize-lifecycle")
def normalize_lifecycle(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit a structured per-mission normalization report"),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Preview lifecycle normalization without modifying the filesystem",
        ),
    ] = False,
    mission: Annotated[
        str | None,
        typer.Option(
            "--mission",
            help="Scope to a single mission slug (e.g. 083-foo-bar). Omit to process all.",
            metavar="SLUG",
        ),
    ] = None,
) -> None:
    """Normalize legacy ``kitty-specs`` missions for the MVP lifecycle model.

    This command repairs enough historical mission state to make the canonical
    lifecycle model reliable across old repositories. It backfills identity
    where needed, rebuilds missing event logs from legacy state, and regenerates
    status/progress/lifecycle projections used by the CLI and Teamspace.

    Exit codes:

    - ``0`` — all targeted missions normalized or skipped cleanly
    - ``1`` — one or more missions hit an unrecoverable error
    """
    from specify_cli.migration.normalize_mission_lifecycle import normalize_repo

    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    results = normalize_repo(repo_root, dry_run=dry_run, mission_slug=mission)
    payload = _normalize_lifecycle_payload(results, dry_run=dry_run)

    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        _print_normalize_lifecycle_summary(results, dry_run=dry_run)

    if payload["summary"]["error"]:
        raise typer.Exit(1)


@app.command(name="rewrite-opposed-by", cls=CorpusWideCommand)
def rewrite_opposed_by(
    pack: Annotated[
        Path,
        typer.Option(
            "--pack",
            help="Root directory of the target pack to migrate (org pack or any directory shaped like the built-in charter pack tree).",
            metavar="PATH",
        ),
    ] = Path("."),
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help=("Report planned rewrites without writing any files. The JSON shape is identical to a live run."),
        ),
    ] = False,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit a structured JSON report on stdout."),
    ] = False,
) -> None:
    """Rewrite a pack's legacy ``opposed_by`` entries into DRG edges.

    Scans every ``*.directive.yaml``/``*.tactic.yaml``/``*.paradigm.yaml``
    file under ``--pack`` for ``opposed_by`` entries, classifies each as
    tension-style (rewritten to an ``in_tension_with`` edge) or
    anti-pattern-rejection-style (rewritten to a ``rejects`` edge, creating
    the target ``anti_pattern`` node if absent), writes the new edges into
    the pack's ``<kind>.graph.yaml`` fragments, and removes the migrated
    ``opposed_by`` key from the source YAML.

    This command is **idempotent** — once a pack has no remaining
    ``opposed_by`` entries, running it again is a no-op.

    **When to run:**

    - Before upgrading to a spec-kitty release that drops ``opposed_by``
      from the ``directive``/``tactic``/``paradigm`` schemas
    - As part of CI checks on an org pack that still authors ``opposed_by``

    Exit codes:

    - ``0`` — every entry was rewritten (or, in ``--dry-run``, would be)
    - ``1`` — one or more entries could not be unambiguously classified

    Examples:

        spec-kitty migrate rewrite-opposed-by --pack ./org-packs/acme --dry-run

        spec-kitty migrate rewrite-opposed-by --pack ./org-packs/acme --json

        spec-kitty migrate rewrite-opposed-by --pack ./org-packs/acme
    """
    from specify_cli.migration.rewrite_opposed_by import rewrite_opposed_by_pack

    pack_root = pack.resolve()
    if not pack_root.is_dir():
        _error(f"Pack root not found: {pack_root}")
        raise typer.Exit(1)

    result = rewrite_opposed_by_pack(pack_root, dry_run=dry_run)

    if json_output:
        payload = {
            "dry_run": dry_run,
            "pack_root": str(pack_root),
            "summary": {
                "rewritten": len(result.rewritten),
                "unclassifiable": len(result.unclassifiable),
            },
            "rewritten": [
                {
                    "source_file": str(r.source_file),
                    "source": f"{r.source_type}:{r.source_id}",
                    "target": f"{r.target_type}:{r.target_id}",
                    "relation": r.relation,
                    "reason": r.reason,
                    "created_anti_pattern_node": r.created_anti_pattern_node,
                }
                for r in result.rewritten
            ],
            "unclassifiable": [
                {
                    "source_file": str(u.source_file),
                    "source": f"{u.source_type}:{u.source_id}",
                    "target": f"{u.target_type}:{u.target_id}",
                    "message": u.message,
                }
                for u in result.unclassifiable
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        prefix = "[dim](dry-run)[/dim] " if dry_run else ""
        console.print(f"\n{prefix}[bold]rewrite-opposed-by summary[/bold]")
        console.print(f"  Pack root      : {pack_root}")
        console.print(f"  Rewritten      : {len(result.rewritten)}")
        console.print(f"  Unclassifiable : {len(result.unclassifiable)}")

        for r in result.rewritten:
            verb = "would rewrite" if dry_run else "rewrote"
            node_note = " (creates anti_pattern node)" if r.created_anti_pattern_node else ""
            console.print(f"  [green]{verb}[/green] {r.source_type}:{r.source_id} --{r.relation}--> {r.target_type}:{r.target_id}{node_note}")

        if result.unclassifiable:
            console.print("\n[red]Unclassifiable entries (manual review required):[/red]")
            for u in result.unclassifiable:
                console.print(f"  [red]{u.source_file}:[/red] {u.message}")

        if dry_run:
            console.print("\n[dim]Dry run — no files were modified.[/dim]")
        elif result.rewritten:
            console.print(f"\n[green]Done.[/green] {len(result.rewritten)} opposed_by entry(ies) rewritten to DRG edges.")
        else:
            console.print("\n[green]Done.[/green] No opposed_by entries found.")

    if result.unclassifiable:
        raise typer.Exit(1)


@app.command(name=_RUNTIME_STATE_CMD)
def backfill_runtime_state_cmd(
    dry_run: Annotated[bool, typer.Option(_DRY_RUN_FLAG, help=_DRY_RUN_HELP)] = False,
    mission: Annotated[
        str | None,
        typer.Option(_MISSION_FLAG, help=_MISSION_HELP, metavar=_MISSION_METAVAR),
    ] = None,
    json_output: Annotated[bool, typer.Option(_JSON_FLAG, help=_JSON_HELP)] = False,
) -> None:
    """Seed legacy runtime state as events, verify fail-closed, and flip status_phase.

    Drives the shared :func:`~specify_cli.migration.runtime_state_cutover.cutover_mission`
    helper over the corpus (or a single ``--mission``). For every mission it seeds
    the frontmatter/checkbox runtime state into the event log, verifies the reduced
    snapshot equals the OLD reader by **count + value**, and flips ``meta.json``
    ``status_phase`` to snapshot-authority **only** for missions that verify.

    Per-mission best-effort (research D-03): a mission whose verify fails is left
    un-flipped (``status_phase`` untouched) and named in the summary; other missions
    still flip. Use ``--dry-run`` to preview would-seed and would-flip counts
    without writing. The summary's ``Flipped`` counter names the missions this
    run actually flipped — a mission with event-log evidence but no legacy
    frontmatter state to seed still flips and is counted there, never as
    "Skipped (already migrated)" (#3212).

    Exit codes:

    - ``0`` — every visited mission flipped or is already migrated (verify ok, no error)
    - ``1`` — one or more missions failed verify / errored, or ``--mission`` named an
      unknown handle

    Examples:

        spec-kitty migrate backfill-runtime-state --dry-run

        spec-kitty migrate backfill-runtime-state --mission my-mission-01ABCD

        spec-kitty migrate backfill-runtime-state --json
    """
    from specify_cli.cli.selector_resolution import resolve_mission_handle
    from specify_cli.migration.runtime_state_cutover import (
        CutoverResult,
        cutover_mission,
        cutover_repo,
    )

    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    if mission is not None:
        # Route --mission through the canonical handle resolver so mission_id /
        # mid8 / slug all resolve (a raw kitty-specs/<slug> join matches the
        # literal slug only). resolve_mission_handle prints + sys.exit(2)s on an
        # unknown/ambiguous handle.
        resolved = resolve_mission_handle(mission, repo_root, json_mode=json_output)
        results: list[CutoverResult] = [cutover_mission(resolved.feature_dir, dry_run=dry_run)]
    else:
        results = cutover_repo(repo_root, dry_run=dry_run)

    if json_output:
        print(json.dumps(_cutover_payload(results, dry_run=dry_run), indent=2))
    else:
        _print_cutover_summary(results, dry_run=dry_run)

    # Per-mission best-effort (D-03): a live run exits non-zero if any mission
    # failed verify / errored (that mission's status_phase is left untouched).
    # --dry-run is a non-mutating preview: an unseeded corpus verifies "not ok"
    # only because the seeds are not yet written, so a preview never fails the
    # command — the counts + any mismatch are reported for the operator.
    if not dry_run and any(_cutover_failed(r, dry_run=dry_run) for r in results):
        raise typer.Exit(1)


@app.command(name=_WP_STATUS_CMD)
def backfill_wp_status_cmd(
    dry_run: Annotated[bool, typer.Option(_DRY_RUN_FLAG, help=_WP_STATUS_DRY_RUN_HELP)] = False,
    mission: Annotated[
        str | None,
        typer.Option(_MISSION_FLAG, help=_MISSION_HELP, metavar=_MISSION_METAVAR),
    ] = None,
    evidence_manifest: Annotated[
        Path | None,
        typer.Option(_EVIDENCE_MANIFEST_FLAG, help=_WP_STATUS_MANIFEST_HELP, metavar="FILE"),
    ] = None,
    json_output: Annotated[bool, typer.Option(_JSON_FLAG, help=_WP_STATUS_JSON_HELP)] = False,
) -> None:
    """Seed the lane events a Mission's WP files lack, so the status snapshot counts every WP (#5579).

    The reduced status snapshot omits any WP with no lane event, so a Mission
    whose event log never seeded some ``tasks/WP*.md`` file under-counts on
    every read surface that lists WPs from the files. This command appends one
    deterministic ``planned`` seed per missing WP (actor ``migration:backfill_wp_status``)
    through the existing migration writer, on the Mission's resolved
    PRIMARY-partition status surface. It is idempotent: a re-run appends
    nothing. WPs the snapshot carries without a WP file are reported, never
    repaired. A Mission whose status log lives on a live coordination surface
    is refused (``COORD_SURFACE_LIVE``, counted as refused rather than skipped, nothing written):
    consolidate it first and rerun once the coordination branch is gone.

    A Mission with terminal evidence (``meta.json`` ``merged_at`` /
    ``accepted_at``, or an entry in ``--evidence-manifest``) has its freshly
    seeded WPs driven on to ``done`` with a forced, evidence-citing event, so
    its progress reads 100%. Nothing else counts as evidence.

    The evidence manifest must be complete on the first live run. Terminal
    evidence applies only to WPs seeded in that same run: a WP an earlier run
    already seeded ``planned`` is no longer a gap, so evidence supplied later
    is a silent no-op (the summary warns for every manifest entry that had
    nothing to seed). Run ``--dry-run`` with the full manifest first.

    The manifest is YAML, keyed by exact ``kitty-specs/`` directory name:

        missions:
          my-mission-01ABCDEF:
            reason: "PR #1234 merged 2026-09-01; dossier landed on main"

    A missing/empty reason or a slug that does not resolve is refused up front
    (exit 1, nothing written).

    Exit codes:

    - ``0`` — every visited Mission was repaired, needed nothing, or was refused
      as ``COORD_SURFACE_LIVE``
    - ``1`` — a per-Mission error, an invalid evidence manifest, or (with
      ``--json``) an unknown or ambiguous ``--mission`` handle
    - ``2`` — an unknown or ambiguous ``--mission`` handle (human output)

    Examples:

        spec-kitty migrate backfill-wp-status --dry-run

        spec-kitty migrate backfill-wp-status --mission my-mission-01ABCDEF --json

        spec-kitty migrate backfill-wp-status --evidence-manifest evidence.yaml
    """
    from specify_cli.cli.commands.migrate.backfill_wp_status import run_backfill_wp_status

    repo_root = locate_project_root()
    if repo_root is None:
        if json_output:
            # Keep the --json stream parseable on failure (JSON-contract inventory).
            console.emit_json({"success": False, "error_code": _NO_PROJECT_ROOT_CODE, "error": _NO_PROJECT_ROOT})
        else:
            _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    exit_code = run_backfill_wp_status(
        repo_root,
        mission=mission,
        dry_run=dry_run,
        evidence_manifest=evidence_manifest,
        json_output=json_output,
    )
    if exit_code != 0:
        raise typer.Exit(exit_code)


@app.command(name=_VERDICT_PROVENANCE_CMD)
def backfill_verdict_provenance_cmd(
    dry_run: Annotated[bool, typer.Option(_DRY_RUN_FLAG, help="Report the work packages that would be backfilled; write nothing.")] = False,
    mission: Annotated[
        str | None,
        typer.Option(_MISSION_FLAG, help=_MISSION_HELP, metavar=_MISSION_METAVAR),
    ] = None,
    json_output: Annotated[bool, typer.Option(_JSON_FLAG, help="Emit the per-Mission result as structured JSON.")] = False,
) -> None:
    """Backfill stranded review verdicts into the event log (#8098).

    A work package whose terminal ``review-cycle-N.md`` carries a legacy
    frontmatter verdict, while ``status.events.jsonl`` has no ``review_result``
    for it, is *stranded*: the event log is the only verdict authority, so the
    verdict is invisible. ``spec-kitty accept`` reports it. This command appends
    the historical ``review_result`` event (timestamped with the artifact's own
    ``reviewed_at``) to the Mission's event log. It is idempotent: a re-run
    appends nothing. Nothing is committed; commit the changed event logs.

    A Mission whose status log lives on a live coordination surface is refused
    (``COORD_SURFACE_LIVE``, nothing written): consolidate it first.

    Exit codes: ``0`` when every visited Mission was repaired, needed nothing or
    was refused as ``COORD_SURFACE_LIVE``; ``1`` on a per-Mission error or a
    refused selector; ``2`` for an unknown or ambiguous ``--mission`` handle
    (human output; ``1`` under ``--json``).

    Examples:

        spec-kitty migrate backfill-verdict-provenance --dry-run

        spec-kitty migrate backfill-verdict-provenance --mission my-mission
    """
    from specify_cli.cli.commands.migrate.backfill_verdict_provenance import run_backfill_verdict_provenance

    repo_root = locate_project_root()
    if repo_root is None:
        if json_output:
            console.emit_json({"success": False, "error_code": _NO_PROJECT_ROOT_CODE, "error": _NO_PROJECT_ROOT})
        else:
            _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    exit_code = run_backfill_verdict_provenance(repo_root, mission=mission, dry_run=dry_run, json_output=json_output)
    if exit_code != 0:
        raise typer.Exit(exit_code)


@app.command(name="rebaseline-dossier-hashes")
def rebaseline_dossier_hashes(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit a structured per-mission re-baseline report"),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option(
            "--dry-run",
            help="Preview which recorded snapshot hashes would be re-baselined, without writing",
        ),
    ] = False,
    mission: Annotated[
        str | None,
        typer.Option(
            _MISSION_FLAG,
            help=_MISSION_HELP,
            metavar=_MISSION_METAVAR,
        ),
    ] = None,
) -> None:
    """One-time re-baseline of recorded dossier snapshot hashes (FR-009, WP05).

    Recomputes every recorded ``.kittify/dossiers/<slug>/snapshot-latest.json``
    hash under the canonical definition (WP01/WP02) so content that did not
    change is not flagged divergent after the cutover. Idempotent (snapshots
    already in canonical ``sha256:`` form are skipped) and read-only over source
    artifacts — only the recorded snapshot cache files are written (#2263).

    ``--mission`` (#6347) narrows the sweep to that one Mission's recorded
    snapshot(s); omitting it keeps the whole-backlog sweep exactly as before.

    Exit codes:

    - ``0`` — completed (some snapshots may be reported as errors and skipped)
    - ``1`` — project root could not be located
    - ``2`` — the ``--mission`` handle does not resolve (human mode)
    - ``1`` — the ``--mission`` handle does not resolve (``--json`` mode)

    Examples:

        spec-kitty migrate rebaseline-dossier-hashes --dry-run

        spec-kitty migrate rebaseline-dossier-hashes --mission 042-my-mission
    """
    from specify_cli.dossier.rebaseline import rebaseline_recorded_snapshots

    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    from specify_cli.cli.commands.migrate._project_admission import admit_migration_project_root

    try:
        repo_root = admit_migration_project_root(repo_root)
    except (RuntimeError, OSError) as exc:
        _error(str(exc))
        raise typer.Exit(1) from exc
    mission_slug = _scoped_mission_slug(mission, repo_root, json_output=json_output)
    outcomes = rebaseline_recorded_snapshots(repo_root, dry_run=dry_run, mission_slug=mission_slug)
    changed = [o for o in outcomes if o.changed]
    errored = [o for o in outcomes if o.error]

    if json_output:
        payload = {
            "dry_run": dry_run,
            "mission": mission_slug,
            "summary": {
                "total": len(outcomes),
                "rebaselined": len(changed),
                "skipped": len(outcomes) - len(changed) - len(errored),
                "error": len(errored),
            },
            "results": [
                {
                    "mission_slug": o.mission_slug,
                    "snapshot_path": str(o.snapshot_path),
                    "old_hash": o.old_hash,
                    "new_hash": o.new_hash,
                    "changed": o.changed,
                    "error": o.error,
                }
                for o in outcomes
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        prefix = "(dry-run) " if dry_run else ""
        scope = f"mission {mission_slug}" if mission_slug else "whole backlog"
        console.print(f"{prefix}Re-baselined {len(changed)} / {len(outcomes)} recorded snapshot(s) in scope ({scope}); {len(errored)} error(s).")
        for o in errored:
            err_console.print(f"[yellow]skip[/yellow] {o.mission_slug}: {o.error}")


@app.command(name="repin-hooks", cls=CorpusWideCommand)
def repin_hooks(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit a JSON-stable summary report on stdout."),
    ] = False,
) -> None:
    """Re-pin this repository's pre-commit hook to the current interpreter (#254).

    ``policy/hook_installer.py`` pins the absolute Python interpreter path
    into the pre-commit hook at install time. An install-method migration
    (e.g. pipx -> uv) moves that interpreter, and the OLD hook keeps pointing
    at a path that no longer exists. This command re-runs the same install
    the ``implement`` lane calls internally, but without requiring a mission
    or workspace — the repair does not depend on the very thing it is
    repairing (the ability to commit).

    Idempotent: safe to re-run; a hook already pinned to the current
    interpreter is re-written to the same effective hook (only the
    ``# Installed:`` timestamp comment differs).

    Exit codes:

    - ``0`` — the hook was (re-)installed
    - ``1`` — project root could not be located, or the current
      ``sys.executable`` does not refer to an existing file

    Examples:

        spec-kitty migrate repin-hooks

        spec-kitty migrate repin-hooks --json
    """
    from specify_cli.cli.commands.migrate.repin_hooks import run_repin_hooks_migration

    repo_root = locate_project_root()
    if repo_root is None:
        _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    try:
        result = run_repin_hooks_migration(repo_root)
    except (RuntimeError, OSError) as exc:
        _error(str(exc))
        raise typer.Exit(1) from exc

    if json_output:
        payload = {
            "result": "repinned",
            "hook_path": str(result.hook_path),
            "interpreter": str(result.interpreter),
        }
        print(json.dumps(payload, indent=2))
    else:
        console.print("\n[bold]repin-hooks summary[/bold]")
        console.print(f"  Hook        : {result.hook_path}")
        console.print(f"  Interpreter : {result.interpreter}")
        console.print("\n[green]Done.[/green] Pre-commit hook re-pinned to the current interpreter.")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


#: WP03 (IC-05): the read-only ``migrate ledger`` visibility surface. Consumer
#: language is deliberate — the operator reads "setup steps", not "migrations" —
#: and these labels/help strings are shared by the ``--json`` payload assembler
#: and the rich summary printer, so each is hoisted (S1192).
_LEDGER_JSON_HELP = "Emit the recorded setup steps and summary as structured JSON (the same shape the human summary renders)."
_LEDGER_SUMMARY_TITLE = "migration ledger"

#: Canonical per-step state tokens (the stable ``--json`` values) ...
_STATE_IN_PLACE = "in-place"
_STATE_RECORDED_ELSEWHERE = "recorded-elsewhere"
_STATE_PENDING = "pending"

#: ... and their consumer-language rendering for the human summary.
_STATE_HUMAN = {
    _STATE_IN_PLACE: "already in place",
    _STATE_RECORDED_ELSEWHERE: "recorded elsewhere but not here",
    _STATE_PENDING: "not yet applied",
}
_DRIFT_HUMAN = "content changed since it ran"
_RETIRED_HUMAN = "Recorded steps this release no longer ships (history kept)"


def _ledger_step_state(row: Any) -> str:
    """Classify one assembled report row into a stable state token.

    A clone-local step the ledger records but whose effect is absent on this
    checkout (``in_place_here is False``) is *recorded elsewhere but not here*;
    any other recorded step is *already in place*; an unrecorded step is
    *not yet applied*.
    """
    if not row.applied:
        return _STATE_PENDING
    if row.in_place_here is False:
        return _STATE_RECORDED_ELSEWHERE
    return _STATE_IN_PLACE


def _ledger_payload(rows: list[Any], pending_ids: set[str], retired: list[Any] | None = None) -> dict[str, Any]:
    """The single structured shape the ``migrate ledger`` surface emits (FR-011).

    Built from WP01's ``assemble_report`` rows (declared/applied/partition/
    in-place-here/drift) plus ``pending`` sourced from
    ``detector.applicable_migrations`` — neither selection nor drift is
    recomputed here.
    """
    steps = [
        {
            "id": row.id,
            "identity": row.identity,
            "partition": row.partition,
            "applied": row.applied,
            "pending": row.id in pending_ids,
            "in_place_here": row.in_place_here,
            "drift": bool(row.drift),
            "result": row.result,
            "state": _ledger_step_state(row),
        }
        for row in rows
    ]
    retired_steps = [{"id": row.id, "partition": row.partition, "result": row.result, "cli_version": row.cli_version} for row in retired or []]
    return {
        "summary": {
            "total": len(steps),
            "applied": sum(1 for step in steps if step["applied"]),
            "pending": sum(1 for step in steps if step["pending"]),
            "recorded_elsewhere": sum(1 for step in steps if step["state"] == _STATE_RECORDED_ELSEWHERE),
            "drift": sum(1 for step in steps if step["drift"]),
            "retired": len(retired_steps),
        },
        "steps": steps,
        "retired": retired_steps,
    }


def _print_ledger_summary(payload: dict[str, Any]) -> None:
    """Render the ``migrate ledger`` payload as a rich human summary (house pattern)."""
    summary = payload["summary"]
    console.print(f"\n[bold]{_LEDGER_SUMMARY_TITLE}[/bold]")
    console.print(f"  Setup steps recorded            : {summary['applied']} of {summary['total']}")
    console.print(f"  Not yet applied                 : {summary['pending']}")
    console.print(f"  Recorded elsewhere but not here : {summary['recorded_elsewhere']}")
    console.print(f"  Content changed since it ran    : {summary['drift']}")
    for step in payload["steps"]:
        label = _STATE_HUMAN[step["state"]]
        drift_note = f" [yellow]({_DRIFT_HUMAN})[/yellow]" if step["drift"] else ""
        console.print(f"    {step['id']} [dim]({step['partition']})[/dim]: {label}{drift_note}")
    if payload["retired"]:
        console.print(f"  {_RETIRED_HUMAN}: {summary['retired']}")
        for step in payload["retired"]:
            console.print(f"    {step['id']} [dim]({step['partition']})[/dim]: {step['result']} with spec-kitty {step['cli_version']}")


@app.command(name="ledger")
def ledger(
    json_output: Annotated[bool, typer.Option(_JSON_FLAG, help=_LEDGER_JSON_HELP)] = False,
) -> None:
    """Report the migration ledger: which setup steps have run, and their state.

    A **read-only** view of the two-partition migration ledger. It lists every
    declared setup step in declared (manifest) order and, for each, shows:

    \\b
    * whether it is **already in place** (recorded, effect present here),
    * **recorded elsewhere but not here** (a per-clone step the ledger records
      but whose effect is absent on this checkout — e.g. a freshly pulled clone),
    * **not yet applied**, and
    * whether its source **content changed since it ran** (drift).

    Records of steps this release no longer ships (migrations removed below the
    upgrade floor) are listed separately as retired; their history is kept.

    Drift is **audit-only**: it is reported, never re-applied. This command never
    commits and never writes a file.

    ``--json`` emits the one structured shape the human summary renders from.

    Examples:

        spec-kitty migrate ledger

        spec-kitty migrate ledger --json
    """
    from specify_cli import __version__
    from specify_cli.upgrade.detector import VersionDetector
    from specify_cli.upgrade.ledger import assemble_report, retired_records
    from specify_cli.upgrade.migrations import auto_discover_migrations
    from specify_cli.upgrade.registry import MigrationRegistry

    repo_root = locate_project_root()
    if repo_root is None:
        # --json must still emit a parseable JSON envelope on the error path
        # (the JSON-contract census asserts every --json command parses, even on
        # a non-zero exit); the human path keeps the plain stderr error.
        if json_output:
            print(json.dumps({"ok": False, "error": {"code": _NO_PROJECT_ROOT_CODE, "message": _NO_PROJECT_ROOT}}, indent=2))
        else:
            _error(_NO_PROJECT_ROOT)
        raise typer.Exit(1)

    from specify_cli.upgrade.migrations.base import legacy_upgrade_scope

    auto_discover_migrations()
    declared = MigrationRegistry.get_all()
    # The report runs migrations' detect() and the selection: both read the
    # legacy activation surface the shipped migrations expect (FR-017).
    with legacy_upgrade_scope(repo_root):
        rows = assemble_report(declared, repo_root)
        pending_ids = {m.migration_id for m in VersionDetector(repo_root).applicable_migrations(__version__)}
    payload = _ledger_payload(rows, pending_ids, retired_records(declared, repo_root))

    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        _print_ledger_summary(payload)


# --------------------------------------------------------------------------- #
# migrate activation-ledger (FR-021, ADR 2026-10-19-1)
# --------------------------------------------------------------------------- #

_ACTIVATION_LEDGER_MIGRATION_ID = "4.0.0rc8_activation_ledger"
_RECORD_WRITTEN = "written"
_RECORD_NOT_RECORDED = "not_recorded"
_ACTIVATION_LEDGER_DRY_RUN_HELP = "List the moves (key, from-file, to-file) and write nothing."
_ACTIVATION_LEDGER_JSON_HELP = "Emit the result, the moves, any refusal and the migration-ledger record as JSON."
_ACTIVATION_LEDGER_REL = ACTIVATION_LEDGER.as_posix()


def _project_relative(repo_root: Path, path: Path) -> str:
    try:
        return path.relative_to(repo_root).as_posix()
    except ValueError:
        return str(path)


def _activation_moves(repo_root: Path, moves: Iterable[LedgerMove]) -> list[dict[str, str]]:
    return [{"key": move.key, "from": _project_relative(repo_root, move.source), "to": _project_relative(repo_root, move.target)} for move in moves]


def _activation_refusal(repo_root: Path, refusal: Any) -> dict[str, Any]:
    return {"key": refusal.key, "files": [_project_relative(repo_root, path) for path in refusal.files], "reason": refusal.reason}


def _record_activation_ledger_success(repo_root: Path) -> str:
    """Record ``4.0.0rc8_activation_ledger`` as applied, only in a ledger-adopted project (T051.2).

    Creating ``.kittify/migration-ledger.jsonl`` would mark the project
    ledger-adopted, and the next ``metadata.yaml`` save would drop its
    ``migrations:`` history before the backfill reads it. So with no migration
    ledger nothing is recorded; a later ``spec-kitty upgrade`` then selects the
    migration, finds nothing to move and records it skipped.
    """
    from specify_cli.upgrade.ledger import SETTLED_RESULT, TRACKED_LEDGER_RELPATH, MigrationLedger, build_record
    from specify_cli.upgrade.migrations import auto_discover_migrations
    from specify_cli.upgrade.registry import MigrationRegistry, migration_settled

    if not (repo_root / TRACKED_LEDGER_RELPATH).is_file():
        return _RECORD_NOT_RECORDED
    auto_discover_migrations()
    migration = MigrationRegistry.get_by_id(_ACTIVATION_LEDGER_MIGRATION_ID)
    if migration is None:
        raise RuntimeError(f"migration {_ACTIVATION_LEDGER_MIGRATION_ID} is not registered")
    ledger = MigrationLedger(repo_root)
    if not migration_settled(ledger, migration):
        ledger.append(build_record(migration, SETTLED_RESULT))
    return _RECORD_WRITTEN


def _activation_ledger_payload(repo_root: Path, *, dry_run: bool) -> tuple[dict[str, Any], str | None]:
    """Plan, and unless refused or a dry run, apply the move.

    Returns the one JSON shape (data-model.md §11) and, for a refusal, its
    operator-facing message.
    """
    from charter.activation.api import apply_ledger_migration, plan_ledger_migration

    plan = plan_ledger_migration(repo_root)
    payload: dict[str, Any] = {"result": "noop", "moves": [], "refusal": None, "ledger_record": _RECORD_NOT_RECORDED}
    if plan.refusal is not None:
        payload.update(result="refused", refusal=_activation_refusal(repo_root, plan.refusal))
        return payload, plan.refusal.message
    payload["moves"] = _activation_moves(repo_root, plan.moves)
    if dry_run:
        payload["result"] = "noop" if plan.noop else "dry_run"
        return payload, None
    if not plan.noop:
        apply_ledger_migration(repo_root, plan)
        payload["result"] = "moved"
    payload["ledger_record"] = _record_activation_ledger_success(repo_root)
    return payload, None


def _print_activation_ledger(payload: dict[str, Any], refusal_message: str | None) -> None:
    if refusal_message is not None:
        console.print(f"[red]Refused:[/red] {refusal_message}")
        return
    verb = {"dry_run": "Would move", "moved": "Moved"}.get(payload["result"])
    if verb is None or not payload["moves"]:
        console.print(f"Nothing to do: no activation key is left outside {_ACTIVATION_LEDGER_REL}.")
        return
    for move in payload["moves"]:
        console.print(f"  {verb} {move['key']}: {move['from']} -> {move['to']}")
    if payload["result"] == "moved":
        console.print(f"[green]Moved the activation keys into {_ACTIVATION_LEDGER_REL}.[/green] Migration-ledger record: {payload['ledger_record']}.")


@app.command(name="activation-ledger")
def activation_ledger(
    dry_run: Annotated[bool, typer.Option(_DRY_RUN_FLAG, help=_ACTIVATION_LEDGER_DRY_RUN_HELP)] = False,
    json_output: Annotated[bool, typer.Option(_JSON_FLAG, help=_ACTIVATION_LEDGER_JSON_HELP)] = False,
) -> None:
    """Move charter activation keys into the activation ledger, and nothing else.

    Runs exactly the move of the ``4.0.0rc8_activation_ledger`` upgrade
    migration: the ``activated_<kind>``, ``activated_kinds`` and
    ``mission_type_activations`` keys leave the ``charter.yaml`` that
    ``.kittify/config.yaml`` points to (or ``config.yaml`` itself, and any
    leftover copy there) for ``.kittify/charter/activation.yaml``, verbatim,
    and the synthesis manifest is re-stamped. Use it on a project that an
    older CLI wrote activation keys into again, without a full upgrade.

    \b
    * It refuses, writing nothing (exit 1), when the files disagree about a
      key, or when a legacy file holds a ``deactivated_<kind>`` key.
    * It is idempotent: a re-run reports nothing to do and writes nothing.
    * When ``.kittify/migration-ledger.jsonl`` exists it records the
      migration as applied (``ledger_record: written``); otherwise it records
      nothing (``not_recorded``) and a later upgrade finds nothing to move.

    Exit codes: 0 moved or nothing to do, 1 refused (nothing written), 2 usage error.

    Examples:

        spec-kitty migrate activation-ledger --dry-run

        spec-kitty migrate activation-ledger

        spec-kitty migrate activation-ledger --json
    """
    from charter.activation.api import ActiveCharterConfigError
    from specify_cli.upgrade.ledger import MigrationLedgerLockTimeoutError
    from specify_cli.upgrade.migrations.base import legacy_upgrade_scope

    repo_root = locate_project_root()
    if repo_root is None:
        _activation_ledger_error(_NO_PROJECT_ROOT_CODE, _NO_PROJECT_ROOT, json_output=json_output)
    try:
        with legacy_upgrade_scope(repo_root):
            payload, refusal_message = _activation_ledger_payload(repo_root, dry_run=dry_run)
    except MigrationLedgerLockTimeoutError as exc:
        _activation_ledger_error("MIGRATION_LEDGER_LOCK_TIMEOUT", str(exc), json_output=json_output)
    except (ActiveCharterConfigError, ValueError) as exc:
        message = exc.body if isinstance(exc, ActiveCharterConfigError) else str(exc)
        _activation_ledger_error("ACTIVATION_LEDGER_MIGRATION_FAILED", message, json_output=json_output)
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        _print_activation_ledger(payload, refusal_message)
    if refusal_message is not None:
        raise typer.Exit(1)


def _activation_ledger_error(code: str, message: str, *, json_output: bool) -> NoReturn:
    """Report a failure (no project, unreadable surface, files changed meanwhile) and exit 1."""
    if json_output:
        print(json.dumps({"ok": False, "error": {"code": code, "message": message}}, indent=2))
    else:
        _error(message)
    raise typer.Exit(1)


def _error(message: str) -> None:
    """Print an error message to stderr via Rich console."""
    err_console.print(f"[red]Error:[/red] {message}")


def _cutover_failed(result: Any, *, dry_run: bool) -> bool:
    """True iff a cutover result is a genuine failure.

    A hard abort (``MigrationOrderingError`` / backfill error -> ``error`` set) is
    ALWAYS a failure. A not-ok verify is a failure only on a **live** run: under
    ``--dry-run`` the seeds are not written, so the reduced snapshot is expectedly
    empty and ``verify`` is "not ok" pre-seed — a "would seed (verify pending)"
    preview state, NOT a failure (a healthy legacy corpus must report 0 failed).
    """
    if result.error is not None:
        return True
    if dry_run:
        return False
    return result.verify is not None and not result.verify.ok


def _cutover_detail(result: Any) -> str:
    """Human-readable failure detail for a failed cutover result."""
    if result.error is not None:
        return str(result.error)
    if result.verify is not None:
        return "; ".join(result.verify.mismatches)
    return "unknown failure"


def _cutover_payload(results: list[Any], *, dry_run: bool) -> dict[str, Any]:
    """Build the ``--json`` payload for the backfill-runtime-state command.

    ``failed`` / per-mission ``mismatches`` are dry-run-aware: under ``--dry-run`` a
    healthy legacy mission (verify not-ok only because seeds are unwritten) is NOT
    failed and emits no mismatch wall. ``verify_ok`` stays the raw verify value.

    The ``flipped`` / ``would_flip`` counts and per-mission fields are the
    RUN's truth, not the raw :class:`CutoverResult` field values (#3212):
    ``flipped`` counts missions whose ``status_phase`` this run actually wrote
    (``flipped and not already_migrated`` — the flip short-circuits with zero
    bytes on an already-migrated mission), ``would_flip`` counts missions a
    live run would write, and the missions that wrote/would write nothing are
    reported explicitly as ``already_migrated``. The raw signals they replace
    are derivable from what stays in the payload: ``verify_ok`` carries the
    verify verdict, ``seeded_count`` the seed outcome.
    """
    return {
        "dry_run": dry_run,
        "summary": {
            "total": len(results),
            "flipped": len([r for r in results if r.flipped and not r.already_migrated]),
            "already_migrated": len([r for r in results if r.already_migrated]),
            "would_seed": len([r for r in results if r.seeded_count > 0]),
            "would_flip": len([r for r in results if r.would_flip and not r.already_migrated]),
            "seeded": sum(r.seeded_count for r in results),
            "failed": len([r for r in results if _cutover_failed(r, dry_run=dry_run)]),
        },
        "results": [
            {
                "slug": r.slug,
                "flipped": r.flipped and not r.already_migrated,
                "already_migrated": r.already_migrated,
                "would_flip": r.would_flip and not r.already_migrated,
                "would_seed": r.seeded_count > 0,
                "seeded_count": r.seeded_count,
                "verify_ok": None if r.verify is None else r.verify.ok,
                "failed": _cutover_failed(r, dry_run=dry_run),
                "residue": r.residue,
                "mismatches": (list(r.verify.mismatches) if (r.verify is not None and _cutover_failed(r, dry_run=dry_run)) else []),
                "error": r.error,
            }
            for r in results
        ],
    }


def _print_cutover_summary(results: list[Any], *, dry_run: bool) -> None:
    """Render the rich summary for the backfill-runtime-state command.

    The Flipped / Skipped (already migrated) counters key on the flip outcome,
    never on ``seeded_count`` (#3212): seeding and flipping are independent —
    a mission with event-log evidence but no legacy frontmatter state to seed
    still flips — so ``seeded_count == 0`` cannot tell "flipped with no seeds"
    from "nothing to do". ``CutoverResult.already_migrated`` is the bit that
    does: flipped-this-run is ``flipped and not already_migrated`` on a live
    run, and its dry-run equivalent is ``would_flip and not
    already_migrated`` (``would_flip`` alone would promise a write the live
    run's flip short-circuit would never make on an already-migrated mission).

    Dry-run reframes the primary count as "would seed (verify pending)" and never
    prints a Failed wall for verify-pending-pre-seed missions — only genuine hard
    aborts (``error`` set) count as failed under ``--dry-run``. Its Skipped
    bucket counts ONLY ``already_migrated`` missions (#4044): a dry-run mission
    that would neither flip nor seed but is not already migrated — e.g. one
    whose fail-closed verify refuses (a live run FAILS it) — must not be
    laundered into "Skipped (already migrated)"; it is reported in no bucket
    rather than under a label that lies.
    """
    failed = [r for r in results if _cutover_failed(r, dry_run=dry_run)]
    active = [r for r in results if not _cutover_failed(r, dry_run=dry_run)]
    seeded = sum(r.seeded_count for r in results)

    prefix = "[dim](dry-run)[/dim] " if dry_run else ""
    console.print(f"\n{prefix}[bold]{_RUNTIME_STATE_SUMMARY_TITLE}[/bold]")
    console.print(f"  Total missions scanned : {len(results)}")
    if dry_run:
        would_flip = [r for r in active if r.would_flip and not r.already_migrated]
        would_seed = [r for r in active if r.seeded_count > 0]
        # #4044: only an actually-already-migrated mission is "Skipped (already
        # migrated)". The previous "not would-flip and nothing to seed" bucket
        # mislabeled a verify-refused mission (a live-run FAILED one) as benignly
        # skipped — the label must be truthful, so such a mission lands in no
        # bucket rather than this one.
        skipped = [r for r in active if r.already_migrated]
        console.print(f"  {_LABEL_WOULD_FLIP:<27} : {len(would_flip)}")
        console.print(f"  {_LABEL_WOULD_SEED:<27} : {len(would_seed)}")
    else:
        migrated = [r for r in active if r.flipped and not r.already_migrated]
        skipped = [r for r in active if not (r.flipped and not r.already_migrated)]
        console.print(f"  {_LABEL_FLIPPED:<27} : {len(migrated)}")
    console.print(f"  {_LABEL_SKIPPED:<27} : {len(skipped)}")
    console.print(f"  Seed events                 : {seeded}")
    console.print(f"  {_LABEL_FAILED:<27} : {len(failed)}")

    if failed:
        console.print("\n[red]Failed (status_phase left untouched):[/red]")
        for r in failed:
            console.print(f"  [red]{r.slug}:[/red] {_cutover_detail(r)}")

    if dry_run:
        console.print("\n[dim]Dry run — no seeds or flips written; verify runs post-seed on a live run.[/dim]")


def _normalize_lifecycle_payload(results: list[Any], *, dry_run: bool) -> dict[str, Any]:
    normalized = [r for r in results if r.status == "normalized"]
    skipped = [r for r in results if r.status == "skipped"]
    errored = [r for r in results if r.status == "error"]
    warned = [r for r in results if r.warnings]
    return {
        "dry_run": dry_run,
        "summary": {
            "total": len(results),
            "normalized": len(normalized),
            "skipped": len(skipped),
            "error": len(errored),
            "warnings": len(warned),
        },
        "results": [
            {
                "slug": r.slug,
                "status": r.status,
                "lifecycle_state": r.lifecycle_state,
                "actions": r.actions,
                "warnings": r.warnings,
                "error": r.error,
            }
            for r in results
        ],
    }


def _mission_type_payload(results: list[Any], *, dry_run: bool) -> dict[str, Any]:
    """Build the stable ``--json`` payload for ``backfill-mission-type`` (AC-7).

    Key set is identical between ``--dry-run`` and a live run — only count
    and per-mission values differ.
    """
    wrote = [r for r in results if r.action == "wrote"]
    skipped = [r for r in results if r.action == "skip"]
    needs_manual = [r for r in results if r.action == "needs_manual_resolution"]
    errored = [r for r in results if r.action == "error"]
    return {
        "dry_run": dry_run,
        "summary": {
            "total": len(results),
            "wrote": len(wrote),
            "skip": len(skipped),
            "needs_manual_resolution": len(needs_manual),
            "error": len(errored),
        },
        "results": [
            {
                "slug": r.slug,
                "action": r.action,
                "mission_type": r.mission_type,
                "legacy_value": r.legacy_value,
                "reason": r.reason,
            }
            for r in results
        ],
    }


def _print_mission_type_summary(results: list[Any], *, dry_run: bool) -> None:
    """Render the rich summary for ``backfill-mission-type``.

    Lists ``error`` slugs+reasons. When ``needs_manual_resolution > 0``,
    prints the actionable FR-007 diagnostic naming the affected slugs.
    """
    wrote = [r for r in results if r.action == "wrote"]
    skipped = [r for r in results if r.action == "skip"]
    needs_manual = [r for r in results if r.action == "needs_manual_resolution"]
    errored = [r for r in results if r.action == "error"]

    prefix = "[dim](dry-run)[/dim] " if dry_run else ""
    console.print(f"\n{prefix}[bold]{_MISSION_TYPE_SUMMARY_TITLE}[/bold]")
    console.print(f"  Total missions scanned  : {len(results)}")
    console.print(f"  Written (mission_type)  : {len(wrote)}")
    console.print(f"  Skipped (already set)   : {len(skipped)}")
    console.print(f"  Needs manual resolution : {len(needs_manual)}")
    console.print(f"  Errors                  : {len(errored)}")

    if errored:
        console.print("\n[red]Errors:[/red]")
        for r in errored:
            console.print(f"  [red]{r.slug}:[/red] {r.reason}")

    if needs_manual:
        console.print("\n[yellow]Needs manual resolution:[/yellow]")
        for r in needs_manual:
            console.print(f"  [yellow]{r.slug}:[/yellow] {r.reason}")
        console.print(f"[dim]{_MISSION_TYPE_MANUAL_DIAGNOSTIC}[/dim]")

    if dry_run:
        console.print("\n[dim]Dry run — no files were modified.[/dim]")
    elif wrote:
        console.print(f"\n[green]Done.[/green] {len(wrote)} mission(s) received a ``mission_type``.")
    else:
        console.print("\n[green]Done.[/green] All missions already have a ``mission_type``.")


def _print_normalize_lifecycle_summary(results: list[Any], *, dry_run: bool) -> None:
    normalized = [r for r in results if r.status == "normalized"]
    skipped = [r for r in results if r.status == "skipped"]
    errored = [r for r in results if r.status == "error"]
    warned = [r for r in results if r.warnings]

    prefix = "[dim](dry-run)[/dim] " if dry_run else ""
    console.print(f"\n{prefix}[bold]normalize-lifecycle summary[/bold]")
    console.print(f"  Total missions scanned : {len(results)}")
    console.print(f"  Normalized             : {len(normalized)}")
    console.print(f"  Skipped                : {len(skipped)}")
    console.print(f"  Errors                 : {len(errored)}")
    if warned:
        console.print(f"  [yellow]Warnings               : {len(warned)}[/yellow]")

    for entry in normalized:
        lifecycle = f" ({entry.lifecycle_state})" if entry.lifecycle_state else ""
        console.print(f"  [green]{entry.slug}[/green]{lifecycle}")
        for action in entry.actions:
            console.print(f"    - {action}")
        for warning in entry.warnings:
            console.print(f"    [yellow]- {warning}[/yellow]")

    if skipped:
        console.print("\n[dim]Skipped:[/dim]")
        for entry in skipped:
            console.print(f"  {entry.slug}")
            for warning in entry.warnings:
                console.print(f"    [yellow]- {warning}[/yellow]")

    if errored:
        console.print("\n[red]Errors:[/red]")
        for entry in errored:
            console.print(f"  [red]{entry.slug}:[/red] {entry.error}")
            for warning in entry.warnings:
                console.print(f"    [yellow]- {warning}[/yellow]")

    if dry_run:
        console.print("\n[dim]Dry run — no files were modified.[/dim]")
    elif not errored:
        console.print("\n[green]Done.[/green] Lifecycle normalization is current.")


def _render_windows_migration_summary(
    con: Console,
    outcomes: list[MigrationOutcome],
    *,
    dry_run: bool = False,
) -> None:
    """Render the Windows runtime state migration summary per contracts/cli-migrate.md.

    Uses ``render_runtime_path`` for every path shown to the user.
    Exits with code 78 if ``%LOCALAPPDATA%`` is unresolvable.
    (Lock-contention exit-69 is handled at the call site before this function.)

    When ``dry_run`` is True, the header labels each reported move as a preview
    so users understand that no filesystem changes have occurred.
    """
    if not outcomes:
        return

    # Check for unresolvable %LOCALAPPDATA% error
    localappdata_errors = [o for o in outcomes if o.status == "error" and o.dest_path is None]
    if localappdata_errors:
        con.print(
            "[red]Could not resolve %LOCALAPPDATA% on this machine. "
            "Spec Kitty needs a writable Windows app-data directory to store runtime state.\n"
            "Diagnose with: echo %LOCALAPPDATA% (cmd.exe) or $env:LOCALAPPDATA (PowerShell).[/red]"
        )
        raise typer.Exit(78)

    moved = [o for o in outcomes if o.status == "moved"]
    quarantined = [o for o in outcomes if o.status == "quarantined"]
    errors = [o for o in outcomes if o.status == "error"]

    if not moved and not quarantined and not errors:
        # All absent — idempotent no-op, nothing to show
        return

    # Determine canonical destination from any non-absent outcome
    canonical_dest: str | None = None
    for o in outcomes:
        if o.dest_path is not None:
            canonical_dest = render_runtime_path(Path(o.dest_path))
            break

    header = "\n[DRY-RUN] Would migrate Spec Kitty runtime state on Windows." if dry_run else "\nMigrated Spec Kitty runtime state on Windows."
    con.print(header)
    if canonical_dest:
        con.print(f"  Canonical location: {canonical_dest}")

    move_verb = "Would move" if dry_run else "Moved"
    for o in moved:
        legacy_display = render_runtime_path(Path(o.legacy_path))
        dest_display = render_runtime_path(Path(o.dest_path)) if o.dest_path else canonical_dest or ""
        con.print(f"  {move_verb}: {legacy_display} -> {dest_display}")

    if quarantined:
        quarantine_header = (
            "  Destination already contains state; legacy trees would be preserved as backups:"
            if dry_run
            else "  Destination already contained state; legacy trees preserved as backups:"
        )
        con.print(quarantine_header)
        for o in quarantined:
            legacy_display = render_runtime_path(Path(o.legacy_path))
            bak_display = render_runtime_path(Path(o.quarantine_path)) if o.quarantine_path else "?"
            con.print(f"    {legacy_display} -> {bak_display}")
        if not dry_run:
            con.print("  Review the canonical location and delete the backup directories when safe.")

    for o in errors:
        legacy_display = render_runtime_path(Path(o.legacy_path))
        con.print(f"  [yellow]Warning:[/yellow] Could not migrate {legacy_display}: {o.error}")
