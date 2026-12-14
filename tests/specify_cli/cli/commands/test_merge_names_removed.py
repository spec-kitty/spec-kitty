"""The two retired ``merge`` command names are not registered any more.

``spec-kitty merge`` and ``spec-kitty agent mission merge`` were renamed to
``consolidate``. Neither old name may come back as a working alias or a stub:
both must be unknown to the real CLI.
"""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from specify_cli import app

pytestmark = [pytest.mark.fast]


@pytest.mark.parametrize(
    "argv",
    [
        ["merge", "--dry-run"],
        ["agent", "mission", "merge", "--mission", "x"],
    ],
    ids=["top-level", "agent-mission"],
)
def test_old_merge_name_is_an_unknown_command(argv: list[str]) -> None:
    result = CliRunner().invoke(app, argv)

    assert result.exit_code == 2, result.output
    assert "No such command 'merge'" in result.output


@pytest.mark.parametrize(
    "argv",
    [["consolidate", "--help"], ["agent", "mission", "consolidate", "--help"]],
    ids=["top-level", "agent-mission"],
)
def test_consolidate_name_is_registered(argv: list[str]) -> None:
    """Non-vacuity pair: the same app does resolve the new names."""
    result = CliRunner().invoke(app, argv)

    assert result.exit_code == 0, result.output
