"""Importing the status package loads no charter activation and reads no pack.

``specify_cli.status`` is the status domain: the event log, the reducer, the
transition rules. It reads Mission metadata and takes no governance decision.
Two edges used to load the whole activation layer and read the built-in pack
on import: ``mission_metadata`` importing the activation seam for a reader of
one ``meta.json`` field, and the ``retrospective`` package root importing its
generator, writer and policy resolver for a caller that wanted ``schema.Mode``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.fast, pytest.mark.unit]

_REPO_ROOT = Path(__file__).resolve().parents[2]

_PROBE = r"""
import json, sys

opened = []


def _audit(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        opened.append(args[0].decode() if isinstance(args[0], bytes) else args[0])


sys.addaudithook(_audit)
for name in sys.argv[2:]:
    __import__(name)
packs = sys.argv[1]
print(
    json.dumps(
        {
            "activation": sorted(m for m in sys.modules if m.startswith("charter.activation")),
            "pack_reads": sorted(p for p in opened if p.startswith(packs)),
        }
    )
)
"""


def _probe(*modules: str) -> dict[str, list[str]]:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE, str(_REPO_ROOT / "packs") + "/", *modules],
        cwd=_REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    loaded: dict[str, list[str]] = json.loads(result.stdout)
    return loaded


def test_importing_status_loads_no_activation_module_and_reads_no_pack() -> None:
    assert _probe("specify_cli.status") == {"activation": [], "pack_reads": []}


def test_the_probe_sees_an_activation_import_and_its_pack_reads() -> None:
    """The check above can fail: the activation seam does both things it looks for."""
    seen = _probe("charter.activation.api")
    assert "charter.activation.api" in seen["activation"]
    assert seen["pack_reads"]
