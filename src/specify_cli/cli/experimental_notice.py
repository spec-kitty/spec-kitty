"""Print the experimental Mission type notice (operator ruling R3).

The experimental set and the notice text live in
:mod:`specify_cli.core.experimental_mission_types`; this is the one CLI
renderer for human output. Machine (``--json``) output never gets a notice
line on stdout or stderr: a caller that merges the streams (``2>&1``, or
click's ``CliRunner.output``) must still read exactly one JSON document.
``agent mission create --json`` carries the text in its payload instead
(``experimental_notice``).
"""

from __future__ import annotations

from collections.abc import Iterable

from specify_cli.cli.console import console
from specify_cli.core.experimental_mission_types import experimental_notice


def print_experimental_notice(mission_types: Iterable[str | None]) -> bool:
    """Print the notice when *mission_types* include an experimental type; return whether it printed."""
    notice = experimental_notice(mission_types)
    if notice is None:
        return False
    console.print(notice, style="yellow", markup=False, highlight=False, soft_wrap=True)
    return True


__all__ = ["print_experimental_notice"]
