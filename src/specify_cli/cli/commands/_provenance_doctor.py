"""Leak-check doctor sibling for committed provenance (T015, C-PRV-5).

Self-registering ``doctor provenance`` subcommand: scans the current
project's committed ``.kittify/charter/charter.yaml`` catalog and
``.kittify/agent_profiles_manifest.json`` for an absolute built-in-pack
``source_path`` and reports each leak with a heal hint. Reuses the exact same
classification the heal migration
(``specify_cli.upgrade.migrations.m_3_2_7_heal_provenance_paths.describe_leaks``)
uses to decide what is healable, so "flagged by doctor" and "fixed by heal"
never drift apart.

**Auto-discovery seam (T015, the load-bearing fix for the WP03/WP04/WP05
three-lane collision).** ``doctor.py`` no longer hand-imports each sibling
and hand-writes its ``@app.command`` shell; it instead imports every
``cli/commands/_*_doctor.py`` module and calls ``register(app)`` when the
module exposes one (mirrors the migration auto-discovery at
``upgrade/migrations/__init__.py``). This module is the first to use the new
seam: it never requires an edit to ``doctor.py``, and neither will a future
sibling (e.g. WP04/WP05's own doctor checks).

Import discipline (mirrors the existing sibling convention, e.g.
``_cutover_doctor.py``): shared console/output infra comes from
``._doctor_shared``; this module never imports ``doctor.py`` itself.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from ruamel.yaml.error import YAMLError

from specify_cli.core.paths import locate_project_root
from specify_cli.upgrade.migrations.base import MigrationStateUnreadableError
from specify_cli.upgrade.migrations.m_3_2_7_heal_provenance_paths import describe_leaks
from specify_cli.upgrade.migrations.m_4_0_0rc5_heal_template_set_provenance import (
    describe_template_set_ambiguities,
    describe_template_set_leaks,
)

from . import _doctor_shared
from ._doctor_shared import console

__all__ = ["register"]

#: Regenerating each carrier writes portable tokens (the fixed emit path). ``spec-kitty migrate``
#: does not run the heal migrations, and ``spec-kitty upgrade`` does not re-run them once the
#: migration ledger settled them, so neither reaches a charter.yaml leak.
_HEAL_HINT = (
    "run `spec-kitty charter generate --force` for a charter.yaml leak and `spec-kitty upgrade` for an agent_profiles_manifest.json leak; each regenerates its file"
)


def _collect_findings(repo_root: Path) -> tuple[list[str], list[str]]:
    """Return ``(leaks, unresolved)``; an unreadable charter is an unresolved finding.

    A charter the audit cannot parse was never evaluated, so reporting "no
    leaks" for it would be a false clean. It surfaces as one unresolved
    finding (exit 1) with no heal hint, and nothing is changed.
    """
    try:
        leaks = [*describe_leaks(repo_root), *describe_template_set_leaks(repo_root)]
        unresolved = describe_template_set_ambiguities(repo_root)
    except MigrationStateUnreadableError as exc:
        return [], [f"unreadable charter.yaml: {exc}; nothing was changed"]
    except (YAMLError, OSError, UnicodeDecodeError) as exc:
        return [], [f"unreadable charter.yaml ({type(exc).__name__}): provenance was not evaluated; nothing was changed"]
    return leaks, unresolved


def _run_provenance_audit(repo_root: Path, *, json_output: bool) -> None:
    """Entry point for ``doctor provenance``.

    Advisory (matches ``doctor cutover``'s informational shape): exits 1 when
    a leak or unverified legacy source is found so CI can gate on it if desired,
    but this command never mutates anything -- healing is a separate, explicit
    regeneration of the affected file (:data:`_HEAL_HINT`).
    """
    leaks, unresolved = _collect_findings(repo_root)
    findings = [*leaks, *unresolved]

    if json_output:
        payload = {
            "leaks": leaks,
            "leak_count": len(leaks),
            "unresolved": unresolved,
            "unresolved_count": len(unresolved),
            "finding_count": len(findings),
            "heal_hint": _HEAL_HINT if leaks else None,
        }
        console.print_json(json.dumps(payload, indent=2))
        raise typer.Exit(1 if findings else 0)

    if not findings:
        console.print("[green]Provenance[/green]: no absolute built-in-pack source_path leaks found.")
        raise typer.Exit(0)

    console.print(f"\n[bold yellow]Provenance finding(s)[/bold yellow] -- {len(findings)} source_path issue(s)\n")
    for leak in leaks:
        console.print(f"  • [yellow]{leak}[/yellow]")
    for finding in unresolved:
        console.print(f"  • [yellow]{finding}[/yellow]")
    if leaks:
        console.print(f"\n  [dim]Heal verified built-in paths with:[/dim] {_HEAL_HINT}")
    if unresolved:
        console.print("\n  [dim]Unverified paths are left unchanged; resolve them manually or restore checkout evidence.[/dim]")
    console.print()
    raise typer.Exit(1)


def register(app: typer.Typer) -> None:
    """Register the ``provenance`` subcommand onto *app* (doctor.py auto-discovery seam)."""

    @app.command(name="provenance")
    def provenance(
        json_output: Annotated[
            bool,
            typer.Option("--json", help="Machine-readable JSON output"),
        ] = False,
    ) -> None:
        """Flag committed absolute built-in-pack leaks and ambiguous template sources (C-PRV-5).

        Scans .kittify/charter/charter.yaml's catalog and
        .kittify/agent_profiles_manifest.json for source_path values that
        should be portable pack tokens. Read-only -- never mutates state;
        ambiguous former-checkout paths are reported without a heal hint.

        Examples:
            spec-kitty doctor provenance
            spec-kitty doctor provenance --json
        """
        repo_root = _doctor_shared.resolve_project_root_or_exit(locate_project_root, json_output)
        _run_provenance_audit(repo_root, json_output=json_output)
