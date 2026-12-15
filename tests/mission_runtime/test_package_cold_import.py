"""``import mission_runtime`` loads nothing from ``specify_cli``.

The package's submodules reach ``specify_cli`` only inside functions. Its one
module-level upward import, the Mission base-location constant, moved to
``kernel.project_layout``. This test pins the result in a fresh interpreter,
so a new module-level upward import fails here by name.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]

_PROBE = "import json, sys\nimport mission_runtime\nprint(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] == 'specify_cli')))\n"


def test_importing_the_package_loads_no_specify_cli_module() -> None:
    # No tier marker on purpose: it starts an interpreter, and ``fast`` and ``unit`` exclude subprocesses.
    # PYTHONPATH names this checkout's ``src``: without it the child resolves the
    # editable install, which in a lane worktree is a different checkout.
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(_REPO_ROOT / "src"), os.environ.get("PYTHONPATH")]))}
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=_REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == []


@pytest.mark.fast
def test_core_constants_reexports_the_kernel_owned_name() -> None:
    from kernel import project_layout
    from specify_cli.core import constants

    assert constants.KITTY_SPECS_DIR is project_layout.KITTY_SPECS_DIR
    assert "KITTY_SPECS_DIR" in constants.__all__
