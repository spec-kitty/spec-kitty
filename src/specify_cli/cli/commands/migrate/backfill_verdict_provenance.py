"""``spec-kitty migrate backfill-verdict-provenance``: the direct repair for a stranded verdict (#8098).

A *stranded* verdict is a work package whose terminal ``review-cycle-N.md`` carries a legacy
frontmatter ``verdict`` while the event log (``status.events.jsonl``, the sole verdict authority)
has no ``review_result`` slot for it. ``spec-kitty accept`` reports one as an advisory.

The upgrade migration that ran this backfill (``verdict_provenance_backfill``) was removed with
the migrations below the 3.2.7 upgrade floor, and the migration ledger settles it for any project
recorded at 3.2.7 or later, so ``spec-kitty upgrade`` no longer reaches it there. Mission-state
repair belongs to ``spec-kitty migrate`` (ADR 2026-10-07-1), so this command is the route
the ``accept`` advisory names. It is a thin layer over the one backfill spine,
:func:`specify_cli.migration.verdict_provenance_backfill.backfill_verdict_provenance`
(idempotent: a re-run appends nothing):

* resolve ``--mission`` to the directory ``accept`` scans (an unknown or ambiguous handle exits 2
  in human mode and 1 under ``--json``, nothing written); without it, walk the corpus with the
  same walk and residue rule as the sibling ``backfill-wp-status``, naming skipped residue;
* an owned checkout is not supported: run it from the repository whose ``kitty-specs/`` holds
  the Mission;
* refuse a Mission whose status log lives on a live coordination surface
  (``COORD_SURFACE_LIVE``, nothing written), as that sibling does;
* report what was (or, with ``--dry-run``, would be) backfilled. Nothing is committed: the
  appended events are left for the operator to commit, as with the sibling repairs.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.markup import escape

from specify_cli.cli.console import console

#: The ``--json`` ``error_code`` of a selector the walk refuses.
ERR_BAD_SELECTOR = "MISSION_SELECTOR_REJECTED"

_STATUS_BACKFILLED = "backfilled"
_STATUS_WOULD_BACKFILL = "would_backfill"
_STATUS_CONVERGED = "converged"
_STATUS_ERROR = "error"


@dataclass
class VerdictBackfillRow:
    """The outcome for one Mission directory."""

    mission: str
    status: str
    wp_ids: tuple[str, ...] = ()
    warnings: list[str] = field(default_factory=list)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"mission": self.mission, "status": self.status, "wp_ids": list(self.wp_ids), "warnings": self.warnings, "error": self.error}


def _repair_one(mission_dir: Path, *, dry_run: bool) -> VerdictBackfillRow:
    """Backfill one Mission, or report why not; never raises for a per-Mission fault."""
    from specify_cli.migration.verdict_provenance_backfill import backfill_verdict_provenance, stranded_verdict_findings
    from specify_cli.migration.wp_status_backfill import COORD_SURFACE_LIVE, coordination_surface_is_live

    name = mission_dir.name
    try:
        stranded = tuple(finding.wp_id for finding in stranded_verdict_findings(mission_dir))
        if not stranded:
            return VerdictBackfillRow(name, _STATUS_CONVERGED)
        if coordination_surface_is_live(mission_dir):
            return VerdictBackfillRow(name, COORD_SURFACE_LIVE, stranded)
        if dry_run:
            return VerdictBackfillRow(name, _STATUS_WOULD_BACKFILL, stranded)
        outcome = backfill_verdict_provenance(mission_dir)
    except Exception as exc:  # noqa: BLE001 -- one Mission's fault is reported and the walk goes on (exit 1)
        return VerdictBackfillRow(name, _STATUS_ERROR, error=f"{type(exc).__name__}: {exc}")
    warnings = [f"status.json was not refreshed: {outcome.refresh_error}"] if outcome.refresh_error is not None else []
    return VerdictBackfillRow(name, _STATUS_BACKFILLED, tuple(outcome.appended_wp_ids), warnings)


def _mission_dirs(repo_root: Path, mission: str | None, *, json_output: bool) -> tuple[list[Path], list[str]]:
    """``(Mission dirs to visit, residue folders skipped)``.

    The corpus walk visits ``kitty-specs/`` in the repository root checkout, like the sibling
    ``backfill-wp-status``. With ``--mission`` the directory is resolved exactly as ``accept``
    resolves the one its advisory scanned (:func:`~specify_cli.cli.selector_resolution.
    resolve_mission_dir_with_bare_modern_fold`, the placement seam's PRIMARY read dir), so the
    command the advisory names visits the same directory -- for a default Mission before its
    landing, the checkout holding its topic branch. A named residue folder is reported, never
    skipped silently.
    """
    from specify_cli.cli.selector_resolution import resolve_mission_dir_with_bare_modern_fold
    from specify_cli.migration.backfill_runtime_state import residue_mission_dirs, walked_mission_dirs

    if mission is None:
        return walked_mission_dirs(repo_root), [folder.name for folder in residue_mission_dirs(repo_root, None)]
    folder = resolve_mission_dir_with_bare_modern_fold(mission, repo_root, json_mode=json_output)
    if folder.name in {residue.name for residue in residue_mission_dirs(repo_root, None)}:
        return [], [folder.name]
    return [folder], []


def _render(rows: Sequence[VerdictBackfillRow], *, dry_run: bool) -> None:
    from specify_cli.migration.wp_status_backfill import COORD_SURFACE_LIVE, COORD_SURFACE_LIVE_MESSAGE

    for row in rows:
        wps = ", ".join(row.wp_ids)
        if row.status == _STATUS_BACKFILLED:
            console.print(f"  [green]backfilled[/green] {escape(row.mission)}: {escape(wps)}")
        elif row.status == _STATUS_WOULD_BACKFILL:
            console.print(f"  would backfill {escape(row.mission)}: {escape(wps)}")
        elif row.status == COORD_SURFACE_LIVE:
            console.print(f"  [yellow]refused[/yellow] {escape(row.mission)}: {COORD_SURFACE_LIVE} -- {escape(COORD_SURFACE_LIVE_MESSAGE)}")
        elif row.status == _STATUS_ERROR:
            console.print(f"  [red]error[/red] {escape(row.mission)}: {escape(row.error or '')}")
        for warning in row.warnings:
            console.print(f"  [yellow]warning[/yellow] {escape(row.mission)}: {escape(warning)}")
    changed = [row for row in rows if row.status == _STATUS_BACKFILLED]
    if not any(row.status != _STATUS_CONVERGED for row in rows):
        console.print("No stranded verdict provenance found; nothing to do.")
    elif changed and not dry_run:
        console.print("Commit the changed status.events.jsonl files (kitty-specs/<mission>/) to keep the backfill.")


def run_backfill_verdict_provenance(repo_root: Path, *, mission: str | None, dry_run: bool, json_output: bool) -> int:
    """Run the repair and render it; return the process exit code (0 ok, 1 any per-Mission error)."""
    from specify_cli.migration.backfill_runtime_state import MissionSelectorRejectedError

    try:
        missions, residue = _mission_dirs(repo_root, mission, json_output=json_output)
    except (MissionSelectorRejectedError, ValueError) as exc:
        if json_output:
            console.emit_json({"success": False, "error_code": ERR_BAD_SELECTOR, "error": str(exc)})
        else:
            console.print(f"[red]Error:[/red] {escape(str(exc))}")
        return 1
    rows = [_repair_one(folder, dry_run=dry_run) for folder in missions]
    failed = any(row.status == _STATUS_ERROR for row in rows)
    if json_output:
        payload = {"success": not failed, "dry_run": dry_run, "mission": mission, "missions": [row.to_dict() for row in rows], "residue_skipped": residue}
        console.emit_json(payload)
    else:
        _render(rows, dry_run=dry_run)
        for name in residue:
            console.print(f"  skipped {escape(name)}: not a Mission (kitty-specs residue, no meta.json)")
    return 1 if failed else 0
