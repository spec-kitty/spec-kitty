"""Command-surface health cluster for ``doctor`` (WP05, #2059).

Extracts Cluster A — the tool-surface + command-skill + slash-command checks —
out of ``doctor.py``. The ``skills`` command fuses command-skills + slash-commands
into one payload, so they live together here (research OQ1).

The ``skills`` command body and ``_repair_command_skill_state`` are decomposed
into <=15-CC helpers (I-4). The ``@app.command`` shells stay anchored in
``doctor.py`` and delegate to :func:`run_command_files`, :func:`run_skills_audit`,
and :func:`run_tool_surfaces_audit`.

Import discipline (one-way, I-2): this module imports shared infra from
:mod:`._doctor_shared`; it never imports ``doctor.py``. The frozen subcommand
names (``skills``, ``command-files``, ``tool-surfaces``) are owned by the shells
in ``doctor.py``; the safety predicates + argv fast-paths key on those names
(I-7) and are unaffected by this internal move.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, cast

import typer
from rich.table import Table

from specify_cli.core.checkout_identity import (
    CheckoutIdentity,
    FailClosedRefusal,
    Intent,
    resolve_checkout_identity,
)
from specify_cli.core.paths import locate_project_root
from specify_cli.skills.pack_skill_drift import KIND_MISSING, PackSkillFinding, find_pack_skill_findings

from . import _doctor_shared
from ._doctor_shared import (
    _emit_not_in_project,
    _json_error,
    _json_output_guard,
    console,
)

if TYPE_CHECKING:
    from specify_cli.core.agent_config import AgentConfig
    from specify_cli.skills.command_installer import VerifyReport
    from specify_cli.runtime.doctor import LeftoverFile
    from specify_cli.skills.manifest_store import SkillsManifest

# ``__all__`` lists this sibling's cross-module public contract only: the
# command entrypoints ``doctor.py`` delegates to plus the FR-006 test-facing
# symbols re-exported through the ``doctor`` shim. The remaining helpers are
# intra-module (exercised by this module + its own unit tests) and are
# deliberately NOT exported — listing them would make them orphan public
# symbols under the dead-symbol gate (tests/architectural/test_no_dead_symbols).
__all__ = [
    "SlashCommandGap",
    "run_command_files",
    "run_skills_audit",
    "run_tool_surfaces_audit",
    "_load_slash_command_state",
    "_repair_slash_command_state",
]


def _get_slash_command_agents(project_path: Path) -> list[str]:
    """Return configured slash-command agents (excludes Agent-Skills agents).

    An unreadable config raises ``AgentConfigError`` (reported as a failed
    audit by the caller) instead of auditing and repairing every agent (#6494).
    """
    from specify_cli.core.agent_config import load_agent_config
    from specify_cli.core.config import configured_slash_agents

    available: list[str] = list(load_agent_config(project_path).available)
    # One filter (#6470): an agent without an AGENT_COMMAND_CONFIG row (every
    # command-skill agent, antigravity included) is never a slash-command agent.
    return sorted(configured_slash_agents(available))


@dataclass
class SlashCommandGap:
    agent_key: str
    command: str
    expected_path: Path
    status: str  # "missing" | "stale"


def _slash_gap_for_path(
    agent_key: str,
    command: str,
    path: Path,
    current_version: str,
) -> SlashCommandGap | None:
    """Classify a single slash-command file as missing/stale, or None if healthy."""
    from specify_cli.runtime.agent_commands import (
        _VERSION_MARKER_HEAD_LINES,
        _VERSION_MARKER_PREFIX,
    )

    if not path.exists():
        return SlashCommandGap(agent_key, command, path, "missing")
    try:
        head = "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            .splitlines()[:_VERSION_MARKER_HEAD_LINES]
        )
    except OSError:
        return SlashCommandGap(agent_key, command, path, "missing")
    if f"{_VERSION_MARKER_PREFIX} {current_version}" not in head:
        return SlashCommandGap(agent_key, command, path, "stale")
    return None


def _load_slash_command_state(
    project_path: Path,
) -> tuple[list[str], list[SlashCommandGap]]:
    """Return (configured_agents, gaps) for the slash-command pipeline."""
    from specify_cli.core.config import AGENT_COMMAND_CONFIG
    from specify_cli.runtime.agent_commands import (
        _compute_output_filename,
        get_global_command_dir,
    )
    from specify_cli.runtime.cli_version import get_cli_version as _get_cli_version
    from specify_cli.shims.registry import CLI_DRIVEN_COMMANDS, PROMPT_DRIVEN_COMMANDS

    current_version = _get_cli_version()
    configured = _get_slash_command_agents(project_path)
    gaps: list[SlashCommandGap] = []
    for agent_key in configured:
        cfg = AGENT_COMMAND_CONFIG.get(agent_key)
        if cfg is None:
            continue
        cmd_dir = get_global_command_dir(agent_key)
        for command in sorted(PROMPT_DRIVEN_COMMANDS | CLI_DRIVEN_COMMANDS):
            filename = _compute_output_filename(command, agent_key)
            gap = _slash_gap_for_path(
                agent_key, command, cmd_dir / filename, current_version
            )
            if gap is not None:
                gaps.append(gap)
    return configured, gaps


def _print_slash_command_report(
    configured_slash: list[str],
    slash_gaps: list[SlashCommandGap],
    fix: bool,
) -> bool:
    """Render slash-command audit section and return True if healthy."""
    # Single return (S3516): the health boolean is computed once; the branches
    # below only drive console output. Fall through to one trailing return.
    slash_healthy = not slash_gaps
    if configured_slash:
        console.print()
        if not slash_gaps:
            console.print(
                f"[green]✓ Slash Commands[/green]: all configured agents healthy"
                f" ({len(configured_slash)} agent(s))"
            )
        else:
            console.print("[bold]Slash Commands[/bold] — gap(s) found\n")
            for agent_key in configured_slash:
                agent_gaps = [g for g in slash_gaps if g.agent_key == agent_key]
                if agent_gaps:
                    console.print(f"  [red]✗[/red] {agent_key}: {len(agent_gaps)} gap(s)")
                    for gap in agent_gaps[:5]:
                        console.print(f"      {gap.status}: {gap.expected_path.name}")
                    if len(agent_gaps) > 5:
                        console.print(f"      ... and {len(agent_gaps) - 5} more")
                else:
                    console.print(f"  [green]✓[/green] {agent_key}: all commands present")
            if not fix:
                console.print(
                    "\nRun [cyan]spec-kitty doctor skills --fix[/cyan] to reinstall."
                )
    return slash_healthy


def _repair_slash_command_state(
    project_path: Path,
    configured_agents: list[str],
    gaps: list[SlashCommandGap],
) -> list[str]:
    """Reinstall missing/stale slash-command files. Returns list of repaired paths."""
    del project_path
    if not gaps:
        return []
    from specify_cli.runtime.agent_commands import ensure_global_agent_commands

    ensure_global_agent_commands(agent_keys=configured_agents)
    return [str(g.expected_path) for g in gaps]


def _slash_command_payload(
    configured_agents: list[str],
    gaps: list[SlashCommandGap],
    repaired: list[str],
    errors: list[str],
) -> dict[str, object]:
    """Build the JSON/human report payload for slash-command audit."""
    return {
        "configured_agents": configured_agents,
        "gaps": [
            {
                "agent_key": gap.agent_key,
                "command": gap.command,
                "expected_path": str(gap.expected_path),
                "status": gap.status,
            }
            for gap in gaps
        ],
        "repaired": repaired,
        "errors": errors,
        "ok": not gaps and not errors,
    }


def _load_and_optionally_repair_slash_commands(
    project_path: Path,
    fix: bool,
) -> dict[str, object]:
    """Load slash-command audit state and optionally repair detected gaps."""
    slash_repaired: list[str] = []
    slash_errors: list[str] = []
    try:
        configured_slash, slash_gaps = _load_slash_command_state(project_path)
        if fix and slash_gaps:
            slash_repaired = _repair_slash_command_state(
                project_path,
                configured_slash,
                slash_gaps,
            )
            configured_slash, slash_gaps = _load_slash_command_state(project_path)
    except Exception as exc:
        configured_slash = []
        slash_gaps = []
        slash_errors = [str(exc)]

    return _slash_command_payload(
        configured_slash,
        slash_gaps,
        slash_repaired,
        slash_errors,
    )


def _print_slash_command_payload(
    slash_payload: dict[str, object],
    fix: bool,
) -> None:
    """Render human output for slash-command audit payload."""
    if slash_payload.get("errors"):
        console.print("\n[bold red]Slash-command audit failed[/bold red]")
        for error in cast(list[object], slash_payload["errors"]):
            console.print(f"  [red]![/red] {error}")
        return

    configured_slash = cast(list[str], slash_payload["configured_agents"])
    slash_gaps = [
        SlashCommandGap(
            str(gap["agent_key"]),
            str(gap["command"]),
            Path(str(gap["expected_path"])),
            str(gap["status"]),
        )
        for gap in cast(list[dict[str, object]], slash_payload["gaps"])
        if isinstance(gap, dict)
    ]
    _print_slash_command_report(configured_slash, slash_gaps, fix)
    if fix and slash_payload["repaired"]:
        console.print(
            f"\n[green]Repaired:[/green] {len(cast(list[object], slash_payload['repaired']))} slash command file(s)"
        )


def _load_command_skill_state(
    project_path: Path,
) -> tuple[SkillsManifest, VerifyReport, list[str], list[str], list[str], bool, AgentConfig]:
    """Load command-skill manifest state, the configured agents and the config they came from.

    The loaded ``AgentConfig`` rides along because the summary needs to know whether
    the project *states* an agent list at all: a config with no ``agents.available``
    states no agent list (#6501), and an audit over that shape must not
    claim health over the surfaces it never examined (#6891). Carrying it here adds
    no YAML read of its own.
    The same config names the stated-empty shape (#6493).
    """
    from specify_cli.core.agent_config import load_agent_config
    from specify_cli.skills import command_installer, manifest_store
    from specify_cli.skills.vibe_config import skill_path_configured

    config = load_agent_config(project_path)
    supported = set(command_installer.SUPPORTED_AGENTS)
    configured_agents = sorted(set(config.available) & supported)
    manifest = manifest_store.load(project_path)
    report = command_installer.verify(project_path)
    manifest_agents = sorted({agent for entry in manifest.entries for agent in entry.agents})
    uninstalled_agents = [
        agent for agent in configured_agents if agent not in set(manifest_agents)
    ]
    vibe_config_missing = "vibe" in configured_agents and not skill_path_configured(project_path)
    return (
        manifest,
        report,
        configured_agents,
        manifest_agents,
        uninstalled_agents,
        vibe_config_missing,
        config,
    )


def _manifest_has_legacy_entries(manifest: SkillsManifest) -> bool:
    """Whether the manifest still records a legacy dotted command skill (pre-#6475)."""
    return bool(_recorded_legacy_paths(manifest))


def _legacy_still_managed(manifest: SkillsManifest, report: VerifyReport) -> bool:
    """Whether a legacy dotted skill awaits retirement: still recorded, or an unrecorded exact legacy render."""
    return _manifest_has_legacy_entries(manifest) or bool(report.legacy_owned)


def _repair_refusal(report: VerifyReport) -> str | None:
    """Return a refusal reason if the repair must be blocked, else None.

    Legacy dotted leftovers and canonical-path collisions never refuse ``--fix``
    (R-m5 / FR-019): they are reported read-only, the installer's own legacy rule
    retires a still-managed legacy entry, and a collision path is skipped.
    """
    if report.drift:
        return "Refusing --fix while managed skill files have edited-file drift."
    if report.unsafe:
        return "Refusing --fix while managed skill paths resolve outside the project."
    if report.orphans:
        return "Refusing --fix while unmanaged spec-kitty skill files exist."
    return None


def _install_command_skill_agents(
    project_path: Path,
    agents: list[str],
) -> tuple[list[str], bool, list[str]]:
    """Install command skills for *agents*; return (repaired, vibe_repaired, errors)."""
    from specify_cli.skills import command_installer
    from specify_cli.skills.vibe_config import ensure_project_skill_path

    repaired: list[str] = []
    repaired_vibe_config = False
    errors: list[str] = []
    for agent in sorted(set(agents)):
        try:
            # Collisions and kept legacy skills surface through the post-fix verify report
            # (``collisions`` / ``legacy``), so nothing is printed here and --json stays clean.
            command_installer.install(project_path, agent)
            if agent == "vibe":
                ensure_project_skill_path(project_path)
                repaired_vibe_config = True
            repaired.append(agent)
        except Exception as exc:  # pragma: no cover - exercised by CLI smoke paths
            errors.append(f"{agent}: {exc}")
    return repaired, repaired_vibe_config, errors


def _repair_command_skill_state(
    project_path: Path,
    manifest_agents: list[str],
    uninstalled_agents: list[str],
    report: VerifyReport,
    vibe_config_missing: bool,
    *,
    legacy_managed: bool = False,
) -> tuple[list[str], list[str], list[str], bool]:
    """Repair missing command-skill files unless edited-file drift is present.

    *legacy_managed* (the manifest still records legacy dotted entries, or an unrecorded
    dotted skill is exactly the legacy rendering) is a repair
    trigger of its own: the install pass retires those entries by the legacy rule
    (FR-020) and installs the canonical names.
    """
    from specify_cli.skills import command_installer
    from specify_cli.skills.vibe_config import ensure_project_skill_path

    # #5281: an outdated file (manifest-matching, but not today's render) is repaired by the install pass.
    if not (report.gaps or report.stale or report.outdated or uninstalled_agents or vibe_config_missing or legacy_managed):
        return [], [], [], False
    refusal = _repair_refusal(report)
    if refusal is not None:
        return [], [], [refusal], False

    pruned: list[str] = []
    errors: list[str] = []
    repaired_vibe_config = False
    agents = set(manifest_agents) | set(uninstalled_agents)
    if report.stale:
        try:
            pruned = command_installer.prune_stale(project_path)
        except Exception as exc:  # pragma: no cover - exercised by CLI smoke paths
            errors.append(f"stale: {exc}")

    if vibe_config_missing and "vibe" in agents:
        try:
            ensure_project_skill_path(project_path)
            repaired_vibe_config = True
        except Exception as exc:  # pragma: no cover - exercised by CLI smoke paths
            errors.append(f"vibe-config: {exc}")

    repaired, install_vibe_repaired, install_errors = _install_command_skill_agents(
        project_path, sorted(agents)
    )
    repaired_vibe_config = repaired_vibe_config or install_vibe_repaired
    errors.extend(install_errors)
    return repaired, pruned, errors, repaired_vibe_config


def _command_skill_payload(
    manifest: SkillsManifest,
    report: VerifyReport,
    configured_agents: list[str],
    manifest_agents: list[str],
    uninstalled_agents: list[str],
    vibe_config_missing: bool,
    repaired: list[str],
    pruned: list[str],
    repaired_vibe_config: bool,
    repair_errors: list[str],
    config: AgentConfig,
) -> dict[str, object]:
    """Build the JSON/human report payload for ``doctor skills``."""
    from specify_cli.skills import command_installer

    has_issues = bool(
        report.drift
        or report.gaps
        or report.outdated
        or report.orphans
        or report.stale
        or report.unsafe
        or _legacy_still_managed(manifest, report)
        or report.collisions
        or uninstalled_agents
        or vibe_config_missing
        or repair_errors
    )
    return {
        "configured_agents": configured_agents,
        "manifest_agents": manifest_agents,
        "entries": len(manifest.entries),
        "canonical_commands": len(command_installer.CANONICAL_COMMANDS),
        "drift": sorted(report.drift),
        "gaps": sorted(report.gaps),
        "outdated": sorted(report.outdated),
        "orphans": sorted(report.orphans),
        "stale": sorted(report.stale),
        "unsafe": sorted(report.unsafe),
        "legacy": sorted(report.legacy),
        _LEGACY_OWNED_KEY: sorted(report.legacy_owned),
        _LEGACY_RECORDED_KEY: _recorded_legacy_paths(manifest),
        _EMPTY_AGENT_LIST_KEY: _empty_agent_list_report(config),
        "collisions": sorted(report.collisions),
        "uninstalled_agents": uninstalled_agents,
        "vibe_config_missing": vibe_config_missing,
        "repaired_agents": repaired,
        "repaired_paths": [],
        "pruned": pruned,
        "repaired_vibe_config": repaired_vibe_config,
        "repair_errors": repair_errors,
        "ok": not has_issues,
    }


def _print_command_skill_paths(title: str, paths: list[str]) -> None:
    if not paths:
        return
    console.print(f"\n[bold yellow]{title}[/bold yellow]")
    for path in paths:
        console.print(f"  [yellow]![/yellow] {path}")


_LEGACY_LEFTOVER_PREFIX = "Legacy dotted command skills (no longer managed): "
_LEGACY_OWNED_PREFIX = "Legacy dotted command skill (Spec Kitty's unmodified rendering): "
_LEGACY_RECORDED_PREFIX = "Legacy dotted command skill (still recorded by Spec Kitty): "
_LEGACY_FIX_REMEDY = " — run `spec-kitty doctor skills --fix` to retire it"
#: Human-render-only payload keys: the frozen ``doctor skills --json`` envelope (#1965) never carries them.
_LEGACY_OWNED_KEY = "_legacy_owned"
_LEGACY_RECORDED_KEY = "_legacy_recorded"
_NO_STATED_AGENT_LIST_KEY = "_no_stated_agent_list"
#: The honest human summary line for a project with no CLI-managed agents (#6493).
_EMPTY_AGENT_LIST_KEY = "_empty_agent_list"
#: The proven skill leftovers under a moved agent root, for the human report (#7723).
_LEFTOVER_FILES_KEY = "_old_root_leftover_files"
_HUMAN_ONLY_KEYS = frozenset(
    {_LEGACY_OWNED_KEY, _LEGACY_RECORDED_KEY, _NO_STATED_AGENT_LIST_KEY, _EMPTY_AGENT_LIST_KEY, _LEFTOVER_FILES_KEY}
)

#: The truthful summary clause for an audit that examined nothing in a legacy project
#: (``.kittify/config.yaml`` with no ``agents.available`` list, the #6501 legacy shape).
_NO_STATED_AGENT_LIST = "no stated agent list — nothing to check"
_NO_STATED_AGENT_LIST_DETAIL = (
    ".kittify/config.yaml does not state an agents.available list, so no agent surfaces "
    "were collected to verify"
)


def _examined_nothing_in_legacy_project(stated_agent_list: bool, examined: int) -> bool:
    """Whether this report is a clean legacy audit over an empty examined set (#6891).

    ``examined`` is the number of surfaces the audit actually compared (manifest
    entries for ``doctor skills``, collected surfaces for ``doctor tool-surfaces``).
    Zero of them with no stated agent list means the summary can only say that
    nothing was checked: claiming ``all ... healthy`` would assert health over a set
    the command never looked at. A stated list — including the stated-empty shape
    ``available: []`` (#6494, #6493) — is not this predicate's business.
    """
    return not stated_agent_list and examined == 0


def _print_nothing_to_check(subject: str, examined: str) -> None:
    """Render the legacy no-stated-list summary: name the state and the gap, prescribe nothing.

    No install advice: for a project whose surfaces a plugin supplies, telling the
    operator to install the CLI's copies is the duplicate-surface harm #6493 removed.
    """
    console.print(f"[yellow]{subject}[/yellow]: {_NO_STATED_AGENT_LIST} ({examined})")
    console.print(f"  ! {_NO_STATED_AGENT_LIST_DETAIL}", markup=False)


def _empty_agent_list_report(config: AgentConfig) -> str | None:
    """Return the honest "nothing to check" summary for an empty agent list, else ``None``.

    #6493: a stated-empty list means the CLI manages no agent surfaces (#6494), so
    the audit examined nothing and may not print "all ... healthy (0 ...)". A
    config with no list at all is the legacy every-agent fallback (#6501) and is
    deliberately out of this branch: its own findings already report it.
    """
    from specify_cli.core.agent_config import no_cli_managed_agents

    if no_cli_managed_agents(config):
        return "no CLI-managed agents (the project states an explicitly empty agent list) — nothing to check"
    return None


def _empty_agent_list_report_best_effort(project_path: Path) -> str | None:
    """The honest line for *project_path*, or ``None`` when its config cannot be read.

    Defensive only: this call site never resolved a config error before #6493 (a
    corrupt config already fails earlier, in ``check_command_file_health``), so the
    guard keeps the new line from becoming a *new* failure path.
    """
    from specify_cli.core.agent_config import AgentConfigError, load_agent_config

    try:
        return _empty_agent_list_report(load_agent_config(project_path))
    except AgentConfigError:
        return None


def _recorded_legacy_paths(manifest: SkillsManifest) -> list[str]:
    """Legacy dotted paths the manifest still records: ``--fix`` (or ``upgrade``) retires them."""
    from specify_cli.skills import command_installer

    return sorted(entry.path for entry in manifest.entries if command_installer.is_legacy_rel_path(entry.path))


def _print_command_skill_guidance(payload: dict[str, object]) -> None:
    """Name each legacy leftover and collision with the action to take (read-only, R-m5)."""
    owned = set(cast(list[str], payload.get(_LEGACY_OWNED_KEY, [])))
    recorded = set(cast(list[str], payload.get(_LEGACY_RECORDED_KEY, [])))
    for path in cast(list[str], payload["legacy"]):
        if path in recorded:
            # Still in the manifest: the installer's legacy rule retires it (an edited copy is kept).
            console.print(f"\n  [yellow]![/yellow] {_LEGACY_RECORDED_PREFIX}{path}{_LEGACY_FIX_REMEDY}", highlight=False)
            continue
        if path in owned:
            console.print(f"\n  [yellow]![/yellow] {_LEGACY_OWNED_PREFIX}{path}{_LEGACY_FIX_REMEDY}", highlight=False)
            continue
        console.print(f"\n  [yellow]![/yellow] {_LEGACY_LEFTOVER_PREFIX}{path} — remove it when you no longer need your edits", highlight=False)
    for path in cast(list[str], payload["collisions"]):
        console.print(f"\n  [yellow]![/yellow] {_collision_line(path)}", highlight=False)


def _collision_line(path: str) -> str:
    """The installer's one collision wording (escaped for Rich markup)."""
    from rich.markup import escape

    from specify_cli.skills import command_installer

    message: str = command_installer.collision_warning(path)
    return escape(message)


def _print_command_skill_summary_table(payload: dict[str, object]) -> None:
    """Render the per-check count table for ``doctor skills`` (extracted helper)."""
    console.print("\n[bold]Command Skills[/bold] - issue(s) found\n")
    summary = Table(box=None, padding=(0, 2), show_edge=False)
    summary.add_column("Check", style="cyan", min_width=20)
    summary.add_column("Count", justify="right", min_width=6)
    summary.add_row("manifest entries", str(payload["entries"]))
    summary.add_row("drift", str(len(cast(list[str], payload["drift"]))))
    summary.add_row("gaps", str(len(cast(list[str], payload["gaps"]))))
    summary.add_row("orphans", str(len(cast(list[str], payload["orphans"]))))
    summary.add_row("stale", str(len(cast(list[str], payload["stale"]))))
    summary.add_row("unsafe", str(len(cast(list[str], payload["unsafe"]))))
    summary.add_row("legacy", str(len(cast(list[str], payload["legacy"]))))
    summary.add_row("collisions", str(len(cast(list[str], payload["collisions"]))))
    summary.add_row(
        "uninstalled agents",
        str(len(cast(list[str], payload["uninstalled_agents"]))),
    )
    console.print(summary)


def _print_command_skill_repairs(payload: dict[str, object]) -> None:
    """Render the repair-result lines for ``doctor skills`` (extracted helper)."""
    repaired = cast(list[str], payload["repaired_agents"])
    repair_errors = cast(list[str], payload["repair_errors"])
    if repaired:
        console.print(f"\n[green]Repaired:[/green] {', '.join(repaired)}")
    if payload["pruned"]:
        console.print(
            f"\n[green]Pruned stale entries:[/green] "
            f"{len(cast(list[object], payload['pruned']))}"
        )
    if payload["repaired_vibe_config"]:
        console.print("\n[green]Repaired:[/green] Vibe skill path config")
    if repair_errors:
        console.print("\n[bold red]Repair errors[/bold red]")
        for error in repair_errors:
            console.print(f"  [red]![/red] {error}")


def _print_command_skill_report(payload: dict[str, object], fix: bool) -> None:
    """Render human output for ``doctor skills``."""
    if payload["ok"]:
        if payload.get(_NO_STATED_AGENT_LIST_KEY):
            # #6891: no managed entry was examined, so there is no health to report. A kept,
            # edited leftover is only a warning (never a failure), so it does not clear ``ok``:
            # keep naming it after the truthful line instead of dropping it.
            _print_nothing_to_check("Command Skills", "0 manifest entries were examined")
            _print_command_skill_guidance(payload)
            return
        empty_line = payload.get(_EMPTY_AGENT_LIST_KEY)
        if isinstance(empty_line, str):
            console.print(f"[green]Command Skills[/green]: {empty_line}")
        else:
            console.print(
                "[green]Command Skills[/green]: all manifest entries healthy "
                f"({payload['entries']} file(s))"
            )
        # A kept, edited legacy skill is a warning (the user's choice), never a failure.
        _print_command_skill_guidance(payload)
        return

    _print_command_skill_summary_table(payload)

    _print_command_skill_paths(
        "Edited managed files (manual review required)",
        cast(list[str], payload["drift"]),
    )
    _print_command_skill_paths("Missing managed files", cast(list[str], payload["gaps"]))
    _print_command_skill_paths("Outdated managed files (not today's render)", cast(list[str], payload["outdated"]))
    _print_command_skill_paths(
        "Unmanaged spec-kitty skill files", cast(list[str], payload["orphans"])
    )
    _print_command_skill_paths("Stale managed files", cast(list[str], payload["stale"]))
    _print_command_skill_paths("Unsafe managed paths", cast(list[str], payload["unsafe"]))
    _print_command_skill_guidance(payload)

    uninstalled_agents = cast(list[str], payload["uninstalled_agents"])
    if uninstalled_agents:
        console.print("\n[bold yellow]Configured agents without command skills[/bold yellow]")
        for agent in uninstalled_agents:
            console.print(f"  [yellow]![/yellow] {agent}")

    _print_command_skill_repairs(payload)

    gaps = cast(list[str], payload["gaps"])
    stale = cast(list[str], payload["stale"])
    if not fix and (gaps or uninstalled_agents or stale or payload["vibe_config_missing"]):
        console.print(
            "\nRun [cyan]spec-kitty doctor skills --fix[/cyan] "
            "to reinstall missing command skills."
        )


# --- command-files -----------------------------------------------------------


def _print_command_files_table(issues: list[dict[str, str]]) -> None:
    """Render the command-files issue table (extracted helper)."""
    console.print(f"\n[bold]Command Files[/bold] — {len(issues)} issue(s) found\n")
    table = Table(box=None, padding=(0, 2), show_edge=False)
    table.add_column("Agent", style="cyan", min_width=12)
    table.add_column("Command", min_width=16)
    table.add_column("File", min_width=40)
    table.add_column("Severity", min_width=8)
    table.add_column("Issue")
    for issue in issues:
        severity = issue["severity"]
        severity_display = (
            f"[red]{severity}[/red]"
            if severity == "error"
            else f"[yellow]{severity}[/yellow]"
        )
        table.add_row(
            issue["agent"],
            issue["command"],
            issue["file"],
            severity_display,
            issue["issue"],
        )
    console.print(table)
    console.print()


def _resolve_or_exit(exit_code: int, json_output: bool) -> Path:
    """Resolve the project root or exit with *exit_code*, honoring ``--json`` (#4242)."""
    return _doctor_shared.resolve_project_root_or_exit(locate_project_root, json_output, exit_code=exit_code)


_LEFTOVER_ISSUE = "leftover copy under the previous user-global root"
_INFO = "info"


def _command_leftover_rows(project_path: Path) -> tuple[list[dict[str, str]], list[LeftoverFile]]:
    """Info rows for proven command files left under a moved agent root (#7723), report only."""
    from specify_cli.runtime.doctor import find_old_root_leftovers, resolve_command_file_dirs

    leftovers = find_old_root_leftovers(list(resolve_command_file_dirs(project_path)), kinds=("command",))
    rows = [{"agent": item.agent, "command": item.path.name, "file": str(item.path), "issue": _LEFTOVER_ISSUE, "severity": _INFO} for item in leftovers]
    return rows, leftovers


def _print_leftovers(leftovers: list[LeftoverFile]) -> None:
    """Name each moved root's proven leftovers and the ``rm`` line; nothing is removed (#7723)."""
    from specify_cli.runtime.doctor import leftover_removal_hint

    for old_root in sorted({item.old_root for item in leftovers}):
        group = [item for item in leftovers if item.old_root == old_root]
        console.print(f"\n[yellow]Leftover copies under {old_root}[/yellow] (Spec Kitty no longer reads them for this config):", highlight=False, soft_wrap=True)
        for item in group:
            console.print(f"  {item.path}", highlight=False, soft_wrap=True, markup=False)
        console.print(f"  To remove them: {leftover_removal_hint(group)}", highlight=False, soft_wrap=True, markup=False)


def run_command_files(json_output: bool) -> None:
    """Entry point for ``doctor command-files`` (0 healthy / 1 issues; ``info`` rows never fail it)."""
    from specify_cli.runtime.doctor import check_command_file_health

    project_path = _resolve_or_exit(1, json_output)
    issues = check_command_file_health(project_path)
    leftover_rows, leftovers = _command_leftover_rows(project_path)

    if json_output:
        console.print_json(json.dumps(issues + leftover_rows, indent=2))
        raise typer.Exit(1 if issues else 0)

    _print_leftovers(leftovers)
    if not issues:
        empty_line = _empty_agent_list_report_best_effort(project_path)
        if empty_line is not None:
            # #6493: no command file was examined, so "all files healthy" would be
            # a vacuous green.
            console.print(f"[green]Command Files[/green]: {empty_line}")
            raise typer.Exit(0)
        console.print("[green]Command Files[/green]: all files healthy")
        _print_command_file_dirs(project_path)
        raise typer.Exit(0)

    _print_command_files_table(issues)
    _print_command_file_dirs(project_path)
    raise typer.Exit(1)


def _print_command_file_dirs(project_path: Path) -> None:
    """Name the directory each configured agent's command files were checked in (#7701)."""
    from specify_cli.runtime.doctor import resolve_command_file_dirs

    for agent_key, directory in resolve_command_file_dirs(project_path).items():
        console.print(f"  {agent_key}: {directory}", highlight=False, soft_wrap=True)


# --- skills ------------------------------------------------------------------


def _skills_not_in_project(json_output: bool, exc: BaseException | None) -> NoReturn:
    """Emit the not-in-project response for ``doctor skills`` and exit(2)."""
    _emit_not_in_project(json_output)
    if exc is not None:
        raise typer.Exit(2) from exc
    raise typer.Exit(2)


_SkillState = tuple[
    "SkillsManifest", "VerifyReport", list[str], list[str], list[str], bool, "AgentConfig"
]


def _load_skills_state_or_exit(project_path: Path, json_output: bool) -> _SkillState:
    """Load command-skill state, translating failures to the exit-2 contract."""
    from specify_cli.core.agent_config import AgentConfigError

    try:
        return _load_command_skill_state(project_path)
    except AgentConfigError as exc:
        if json_output:
            console.print_json(json.dumps(_json_error("config_error", str(exc)), indent=2))
            raise typer.Exit(2) from exc
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(2) from exc
    except Exception as exc:
        if json_output:
            console.print_json(json.dumps(_json_error("manifest_error", str(exc)), indent=2))
            raise typer.Exit(2) from exc
        console.print(f"[red]Error:[/red] Could not read command-skill manifest: {exc}")
        raise typer.Exit(2) from exc


def run_skills_audit(
    fix: bool, json_output: bool, project_path: Path | None
) -> None:
    """Entry point for ``doctor skills`` (0 ok / 1 gaps / 2 not-in-project|config).

    *project_path* is resolved by the ``doctor.py`` command shell (which owns the
    patchable ``locate_project_root`` seam); ``None`` triggers the not-in-project
    exit-2 contract here.
    """
    if project_path is None:
        _skills_not_in_project(json_output, None)

    with _json_output_guard(json_output):
        # State load + repair must run under the guard to keep --json clean.
        state = _load_skills_state_or_exit(project_path, json_output)
        payload = _assemble_skills_payload(project_path, fix, state)

    if json_output:
        console.print_json(json.dumps({key: value for key, value in payload.items() if key not in _HUMAN_ONLY_KEYS}, indent=2))
        raise typer.Exit(0 if payload["ok"] else 1)

    _print_command_skill_report(payload, fix)

    slash_payload_raw = payload["slash_commands"]
    slash_payload_for_print: dict[str, object] = (
        {"ok": False, "errors": ["invalid slash-command payload"]}
        if not isinstance(slash_payload_raw, dict)
        else slash_payload_raw
    )
    _print_slash_command_payload(slash_payload_for_print, fix)
    _print_pack_skill_findings(cast(list[dict[str, str]], payload["pack_skills"]))
    for folder in cast(list[dict[str, object]], payload["tool_folders"]):
        console.print(f"\n  ! [{folder['kind']}] {folder['message']}", markup=False)
    _print_leftovers(cast("list[LeftoverFile]", payload[_LEFTOVER_FILES_KEY]))

    raise typer.Exit(0 if payload["ok"] else 1)


def _print_pack_skill_findings(findings: list[dict[str, str]]) -> None:
    """Render pack-skill drift/staleness findings (each names its ``source_ref``)."""
    if not findings:
        return
    console.print("\n[bold yellow]Pack skills[/bold yellow]")
    for finding in findings:
        console.print(f"  ! [{finding['kind']}] {finding['message']}", markup=False)


def _assemble_skills_payload(
    project_path: Path, fix: bool, state: _SkillState
) -> dict[str, object]:
    """Build the fused command-skill + slash-command payload from loaded *state*."""
    from specify_cli.runtime.doctor import find_old_root_leftovers

    (
        manifest,
        report,
        configured_agents,
        manifest_agents,
        uninstalled_agents,
        vibe_config_missing,
        agent_config,
    ) = state

    repaired: list[str] = []
    pruned: list[str] = []
    repair_errors: list[str] = []
    repaired_vibe_config = False
    if fix:
        repaired, pruned, repair_errors, repaired_vibe_config = _repair_command_skill_state(
            project_path,
            manifest_agents,
            uninstalled_agents,
            report,
            vibe_config_missing,
            legacy_managed=_legacy_still_managed(manifest, report),
        )
        if (repaired or pruned or repaired_vibe_config) and not repair_errors:
            try:
                (
                    manifest,
                    report,
                    configured_agents,
                    manifest_agents,
                    uninstalled_agents,
                    vibe_config_missing,
                    agent_config,
                ) = _load_command_skill_state(project_path)
            except Exception as exc:
                repair_errors.append(f"post-fix verify failed: {exc}")

    payload = _command_skill_payload(
        manifest,
        report,
        configured_agents,
        manifest_agents,
        uninstalled_agents,
        vibe_config_missing,
        repaired,
        pruned,
        repaired_vibe_config,
        repair_errors,
        agent_config,
    )

    slash_payload = _load_and_optionally_repair_slash_commands(project_path, fix)
    payload["slash_commands"] = slash_payload
    pack_findings = find_pack_skill_findings(project_path)
    if fix:
        pack_findings = _repair_pack_skills(project_path, pack_findings, cast(list[str], payload["repaired_paths"]), cast(list[str], payload["repair_errors"]))
    payload["pack_skills"] = [finding.to_dict() for finding in pack_findings]
    tool_folders = _tool_folder_findings(project_path)
    payload["tool_folders"] = tool_folders
    # #7723: report only; never flips ``ok`` and never writes.
    leftovers = find_old_root_leftovers(kinds=("skill",))
    payload["old_root_leftovers"] = [str(item.path) for item in leftovers]
    payload[_LEFTOVER_FILES_KEY] = leftovers
    payload["ok"] = bool(payload["ok"]) and bool(slash_payload["ok"]) and not pack_findings and not tool_folders
    # #6891: only after the FINAL ``ok`` — a real slash-command, pack-skill or tool-folder
    # finding must keep its own report rather than be replaced by "nothing to check".
    payload[_NO_STATED_AGENT_LIST_KEY] = bool(payload["ok"]) and _examined_nothing_in_legacy_project(
        agent_config.explicit_agent_list, cast(int, payload.get("entries", 0))
    )
    return payload


def _repair_pack_skills(
    project_path: Path,
    findings: tuple[PackSkillFinding, ...],
    repaired: list[str],
    repair_errors: list[str],
) -> tuple[PackSkillFinding, ...]:
    """Project missing pack skills (``--fix``); ``drift`` is never repaired. Returns the recomputed findings.

    Projection can also retire orphaned copies the catalog no longer provides; those paths are
    listed in *repaired*, the payload's ``repaired_paths`` (``repaired_agents`` keeps agent keys only).
    """
    if not any(finding.kind == KIND_MISSING for finding in findings):
        return findings
    from specify_cli.skills.catalog import PackSkillCatalogError
    from specify_cli.skills.installer import project_pack_skills

    try:
        projection = project_pack_skills(project_path)
    except (OSError, PackSkillCatalogError) as exc:
        # A partial projection may have written some copies: recompute so the
        # payload reports what is on disk now, not the pre-fix findings.
        repair_errors.append(f"pack skill projection failed: {exc}")
    else:
        repaired.extend(projection.changed)
    recomputed: tuple[PackSkillFinding, ...] = find_pack_skill_findings(project_path)
    return recomputed


def _tool_folder_findings(project_path: Path) -> list[dict[str, object]]:
    """One ``no_tool_folder`` finding when none of the configured agents' root folders exists (FR-006)."""
    from specify_cli.agent_utils.directories import get_agent_dirs_for_project

    roots = {agent_root for agent_root, _subdir in get_agent_dirs_for_project(project_path)}
    if not roots or any((project_path / root).is_dir() for root in roots):
        return []
    agents = _configured_tool_keys(project_path)
    return [
        {
            "kind": "no_tool_folder",
            "configured_agents": agents,
            "message": (
                f"none of the configured tool folders exists ({', '.join(sorted(roots))}) for agents {', '.join(agents)}; "
                "run `spec-kitty upgrade` to recreate configured folders, or `spec-kitty agent config remove <agent>` to drop a tool"
            ),
        }
    ]


# --- tool-surfaces -----------------------------------------------------------


def _configured_tool_keys(project_path: Path) -> list[str]:
    """Return configured tool keys from ``.kittify/config.yaml`` (sorted)."""
    from specify_cli.core.agent_config import load_agent_config

    return sorted(set(load_agent_config(project_path).available))


def _tool_config_or_exit(project_path: Path, json_output: bool) -> AgentConfig:
    """Load the agent config for ``doctor tool-surfaces``, translating a load failure to exit 2.

    Returns the whole :class:`AgentConfig`, not just its keys, because the human
    summary needs ``explicit_agent_list``: an audit over a legacy config that states
    no agent list (#6501) has no surfaces to check and must say so instead of
    claiming health (#6891). Loading it here adds no YAML read
    beyond the one the command already made.

    Mirrors :func:`_load_skills_state_or_exit`'s ``AgentConfigError`` handling
    (the sibling ``doctor skills`` command) so a non-mapping
    ``.kittify/config.yaml`` produces the documented ``config_error`` JSON
    envelope instead of an uncaught traceback (OP-FRESH-001).
    """
    from specify_cli.core.agent_config import AgentConfigError, load_agent_config

    try:
        return load_agent_config(project_path)
    except AgentConfigError as exc:
        if json_output:
            console.print_json(json.dumps(_json_error("config_error", str(exc)), indent=2))
            raise typer.Exit(2) from exc
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(2) from exc


def _print_tool_surface_human(outcome: object, *, stated_agent_list: bool) -> None:
    """Render a compact human summary of a tool-surface outcome.

    *stated_agent_list* is ``False`` for a legacy config with no ``agents.available``
    list; with zero collected surfaces that is an audit of nothing, so the summary
    names the state instead of claiming health (#6891).
    """
    from specify_cli.tool_surface.service import ToolSurfaceOutcome

    assert isinstance(outcome, ToolSurfaceOutcome)
    report = outcome.report
    repair_failed = outcome.repair is not None and bool(outcome.repair.failed)
    if report.ok and not report.findings and not repair_failed:
        if _examined_nothing_in_legacy_project(stated_agent_list, report.summary.surfaces):
            _print_nothing_to_check("Tool Surfaces", "0 surfaces were examined")
            return
        console.print(
            "[green]Tool Surfaces[/green]: all surfaces healthy "
            f"({report.summary.surfaces} checked)"
        )
        return
    console.print("\n[bold]Tool Surfaces[/bold] - issue(s) found\n")
    # A shared path (e.g. a kept dotted skill of every command-skill agent) is one line, not one per agent.
    for finding in {(f.code, f.message): f for f in report.findings}.values():
        colour = "red" if finding.severity == "error" else "yellow"
        console.print(f"  [{colour}]![/{colour}] [{finding.code}] {finding.message}")
    if outcome.repair is None:
        return
    if outcome.repair.repaired:
        console.print(
            f"\n[green]Repaired:[/green] {len(outcome.repair.repaired)} surface(s)"
        )
    if outcome.repair.failed:
        # A repair that could not complete is an operator-visible failure, not
        # routine residue: name the surfaces and the cause (#6273).
        console.print(
            f"\n[red]Failed to repair:[/red] {len(outcome.repair.failed)} surface(s)"
        )
        for surface_id in outcome.repair.failed:
            console.print(f"  [red]x[/red] {surface_id}")
        seen: set[str] = set()
        for finding in outcome.repair.findings_after:
            if finding.message in seen:
                continue
            seen.add(finding.message)
            console.print(f"    {finding.message}")


_FIX_REFUSED_CODE = "foreign_checkout_write_refused"


class ToolSurfaceFixRefused(typer.Exit):
    """Fail-closed refusal of a foreign-checkout ``--fix`` (FR-003, #2613).

    Tool surfaces are per-checkout tracked agent files (``.claude/commands/*``
    etc.), NOT status — there is no deliberate-centralization defense here.
    ``doctor tool-surfaces --fix`` invoked from a linked lane worktree would
    otherwise silently repair the PRIMARY's manifest, because
    :func:`_resolve_tool_surfaces_project` re-anchors the worktree to the
    primary via :func:`locate_project_root`. This exception is raised instead:
    it REFUSES (it does not redirect the repair into the lane — the
    C-003/#3128-forbidden fake).

    It carries the single-channel :class:`FailClosedRefusal` value object
    (NFR-003) so the refusal names the primary checkout it declined to mutate,
    and subclasses :class:`typer.Exit` (code 2) so the CLI surfaces a clean
    non-zero exit rather than a traceback.
    """

    def __init__(self, refusal: FailClosedRefusal) -> None:
        self.refusal = refusal
        super().__init__(code=2)


def _guard_tool_surfaces_fix(json_output: bool) -> None:
    """Refuse a ``--fix`` mutation invoked from a foreign (non-owner) checkout.

    Consumes the WP01 seam: an invocation whose ``cwd`` is a linked lane
    worktree does not own its ``canonical_target`` (the primary the worktree
    pointer names), so a ``WRITE`` fails closed. Owner invocations (primary or
    a standalone clone) return no refusal and proceed unchanged; the read-only
    ``--audit`` path never calls this guard (FR-003 risk: over-refusing audit).
    """
    identity: CheckoutIdentity = resolve_checkout_identity(Path.cwd(), Intent.WRITE)
    refusal = identity.write_refusal()
    if refusal is None:
        return
    if json_output:
        console.print_json(
            json.dumps(_json_error(_FIX_REFUSED_CODE, refusal.message()), indent=2)
        )
    else:
        console.print(f"[red]Error:[/red] {refusal.message()}")
    raise ToolSurfaceFixRefused(refusal)


def _resolve_tool_surfaces_project(json_output: bool) -> Path:
    """Resolve project root for ``doctor tool-surfaces`` (exit 2 when not in project)."""
    return _doctor_shared.resolve_project_root_or_exit(locate_project_root, json_output, exit_code=2)


def run_tool_surfaces_audit(
    kind: list[str] | None,
    tool: str | None,
    fix: bool,
    json_output: bool,
) -> None:
    """Entry point for ``doctor tool-surfaces`` (0 ok / 1 issues / 2 not-in-project|kind)."""
    from specify_cli.tool_surface.service import (
        UnknownSurfaceKind,
        run_tool_surfaces,
        surface_kind_from_token,
    )

    project_path = _resolve_tool_surfaces_project(json_output)

    # FR-003 (#2613): fail closed BEFORE any mutation when ``--fix`` is invoked
    # from a checkout that does not own the (re-anchored primary) target. The
    # read-only audit path is never gated.
    if fix:
        _guard_tool_surfaces_fix(json_output)

    try:
        kinds = [surface_kind_from_token(token) for token in (kind or [])]
    except UnknownSurfaceKind as exc:
        if json_output:
            console.print_json(json.dumps(_json_error("unknown_kind", str(exc)), indent=2))
        else:
            console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(2) from exc

    agent_config = _tool_config_or_exit(project_path, json_output)
    outcome = run_tool_surfaces(
        project_path,
        sorted(set(agent_config.available)),
        tool_filter=tool,
        kinds=kinds or None,
        fix=fix,
    )

    exit_code = 0 if outcome.report.ok else 1
    if outcome.repair is not None and outcome.repair.failed:
        # A failed repair is a non-zero outcome even when the remaining
        # OPTIONAL missing surfaces leave the report itself ``ok`` (#6273).
        exit_code = 1
    if json_output:
        console.print_json(json.dumps(outcome.to_json(), indent=2))
        raise typer.Exit(exit_code)
    empty_line = _empty_agent_list_report(agent_config)
    if empty_line is not None and outcome.report.ok and not outcome.report.findings:
        # #6493: "all surfaces healthy (0 checked)" claims health over a surface
        # set the audit never examined.
        console.print(f"[green]Tool Surfaces[/green]: {empty_line}")
        raise typer.Exit(exit_code)
    _print_tool_surface_human(outcome, stated_agent_list=agent_config.explicit_agent_list)
    raise typer.Exit(exit_code)
