"""Always-on freshness gate: committed completion manifest vs the live CLI.

The shell-completion fast path serves command/subcommand metadata from a
pre-generated data file (``src/specify_cli/_completion_manifest.json``) instead
of importing the whole CLI, so the manifest MUST stay byte-equivalent to the
live Typer tree — command paths *and* help text.

The fast-path integration suite (``tests/specify_cli/cli/commands/test_completion_fast_path.py``)
is ``out_of_matrix`` in ``.github/ci-module-registry.yml``: no per-PR lane selects it. A copy of
this assertion used to live there, so a stale manifest went red only in the nightly and stayed red
on ``main`` unnoticed (#4479). The sibling CLI-reference gate
(``test_docs_cli_reference_parity.py``) guards command-path *presence* but not help *text*.

This gate is the one home of the freshness check (#4374): it runs in the always-on
``tests/architectural`` battery on every PR, so the manifest cannot drift on ``main``
unnoticed. Regenerate with
``python -m specify_cli.completion --regenerate`` when it reddens.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from specify_cli import completion

pytestmark = [pytest.mark.architectural]


@pytest.fixture(autouse=True)
def _pin_no_upgrade_check(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the upgrade-check opt-out set for every test (was a module-level ``setdefault``)."""
    monkeypatch.setenv("SPEC_KITTY_NO_UPGRADE_CHECK", os.environ.get("SPEC_KITTY_NO_UPGRADE_CHECK", "1"))


def _committed_manifest() -> dict[str, Any]:
    """Read the committed manifest straight from disk (bypass the module cache)."""
    path = Path(completion.__file__).with_name("_completion_manifest.json")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_committed_completion_manifest_matches_live_cli() -> None:
    live = completion.generate_manifest()
    committed = _committed_manifest()

    assert live == committed, "completion manifest is stale; regenerate with `python -m specify_cli.completion --regenerate`"
