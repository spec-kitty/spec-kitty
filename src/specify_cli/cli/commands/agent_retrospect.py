"""Agent retrospect commands.

Command surface: ``spec-kitty agent retrospect summary``, a back-compat alias of
``spec-kitty retrospect summary``. ``agent retrospect synthesize`` was removed with
its only backend, the deleted governance package's pack synthesizer.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from typing_extensions import Annotated

app = typer.Typer(
    name="retrospect",
    help="Retrospective commands for AI agents",
    no_args_is_help=True,
)


@app.callback()
def _retrospect_group() -> None:
    """Keep ``agent retrospect`` a group: with one subcommand Typer would otherwise collapse it."""


# ---------------------------------------------------------------------------
# summary subcommand — back-compat alias for `spec-kitty agent retrospect summary`
# T027: delegates to the canonical implementation in retrospect.py which
#        surfaces the 4-state output. READ-ONLY invariant is enforced there.
# ---------------------------------------------------------------------------


@app.command(
    "summary",
    help=(
        "Cross-mission retrospective summary.\n\n"
        "Back-compat alias: equivalent to `spec-kitty retrospect summary`.\n\n"
        "Distinguishes four record states: has_findings / ran_no_findings / missing / failed.\n\n"
        "No mutation is performed."
    ),
    hidden=False,
)
def summary_cmd(
    project: Annotated[Optional[Path], typer.Option("--project", help="Project root (default: cwd)")] = None,
    json_only: Annotated[bool, typer.Option("--json", help="Emit JSON to stdout")] = False,
    json_out: Annotated[Optional[Path], typer.Option("--json-out", help="Also write JSON to this file")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=100, help="Top-N for ranked sections")] = 20,
    since: Annotated[Optional[str], typer.Option("--since", help="ISO-8601 date filter")] = None,
    include_malformed: Annotated[bool, typer.Option("--include-malformed", help="Include malformed record detail")] = False,
    filter_state: Annotated[Optional[str], typer.Option("--filter", help="Filter by record state (has_findings|ran_no_findings|missing|failed)")] = None,
) -> None:
    """Cross-mission retrospective summary (back-compat alias). READ-ONLY."""
    from specify_cli.cli.commands.retrospect import summary_cmd as _canonical_summary

    _canonical_summary(
        project=project,
        json_only=json_only,
        json_out=json_out,
        limit=limit,
        since=since,
        include_malformed=include_malformed,
        filter_state=filter_state,
    )
