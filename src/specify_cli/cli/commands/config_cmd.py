"""Top-level ``spec-kitty config`` command.

``--show-origin`` lists, per template, the file Core reads it from: a project
override (``.kittify/overrides/...``) or the definition recorded in a Mission
(``kitty-specs/<mission>/mission-type/...``), and says plainly when there is none.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.table import Table

from specify_cli.cli.console import console
from specify_cli.task_utils import find_repo_root


def config(
    show_origin: bool = typer.Option(
        False,
        "--show-origin",
        help="Show where each template comes from: a project override or the Mission's recorded definition",
    ),
    mission: str | None = typer.Option(
        None,
        "--mission",
        "-m",
        help="Mission handle whose recorded definition to list (its templates come from kitty-specs/<mission>/mission-type/)",
    ),
) -> None:
    """Display project configuration and asset resolution information."""
    if not show_origin:
        console.print("[yellow]Use --show-origin to display asset resolution details.[/yellow]")
        raise typer.Exit(0)

    try:
        repo_root = find_repo_root()
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from e

    from specify_cli.runtime.show_origin import collect_origins

    mission_dir, mission_type = _mission_home(repo_root, mission) if mission else (None, None)
    entries = collect_origins(repo_root, mission_dir=mission_dir, mission_type=mission_type)

    table = Table(title="Template Origins", show_lines=True)
    table.add_column("Type", style="cyan", width=10)
    table.add_column("Name", style="bold")
    table.add_column("Source", style="magenta")
    table.add_column("Path")
    for entry in entries:
        if entry.resolved_path is None:
            table.add_row(entry.asset_type.title(), entry.name, "[red]none[/red]", f"[dim]{entry.error}[/dim]")
            continue
        try:
            path_display = str(entry.resolved_path.relative_to(repo_root))
        except ValueError:
            path_display = str(entry.resolved_path)
        table.add_row(entry.asset_type.title(), entry.name, _format_tier(entry.tier), path_display)
    console.print(table)

    # Check for version pin
    from specify_cli.runtime.cli_version import check_version_pin

    check_version_pin(repo_root)


def _mission_home(repo_root: Path, mission: str) -> tuple[Path, str | None]:
    """The planning directory of ``mission`` (where its definition is recorded) and its Mission Type."""
    from mission_runtime import MissionArtifactKind, placement_seam
    from specify_cli.mission import get_mission_type

    try:
        mission_dir = placement_seam(repo_root, mission).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    except Exception as exc:  # noqa: BLE001 — any selector or seam failure is reported to the operator, then exits 1
        console.print(f"[red]Error:[/red] cannot resolve Mission {mission!r}: {exc}")
        raise typer.Exit(1) from exc
    if not (mission_dir / "meta.json").is_file():
        console.print(f"[red]Error:[/red] Mission not found: {mission}")
        raise typer.Exit(1)
    return mission_dir, get_mission_type(mission_dir) or None


def _format_tier(tier: str | None) -> str:
    """Colour a source label for display."""
    if tier is None:
        return "[red]none[/red]"
    colors = {"override": "green", "recorded": "bright_cyan"}
    color = colors.get(tier, "white")
    return f"[{color}]{tier}[/{color}]"
