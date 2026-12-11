"""SIGKILL a real ``spec-kitty consolidate`` at a named ref move (#8097, #5334).

The kill point is a git ``reference-transaction`` hook in the fixture repository: when the run's
own git updates the named ref (the committed phase), the hook kills its whole process group with
``SIGKILL``, the same as a crash or OOM. The consolidate process runs in a session of its own, so
only it and its children die. No production code knows about the hook.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from tests.terminus.conftest import CoordMission, _cli_env

KILL_ON_REF = "SPEC_KITTY_TEST_KILL_ON_REF"
KILL_ON_NTH = "SPEC_KITTY_TEST_KILL_ON_NTH"
KILL_COUNTER = "SPEC_KITTY_TEST_KILL_COUNTER"

_HOOK = f"""#!/bin/sh
[ "$1" = committed ] || exit 0
[ -n "${KILL_ON_REF}" ] || exit 0
while read -r _old new ref; do
  if [ "$ref" = "${KILL_ON_REF}" ] && [ "$new" != "0000000000000000000000000000000000000000" ]; then
    echo x >> "${KILL_COUNTER}"
    if [ "$(wc -l < "${KILL_COUNTER}")" -ge "${{{KILL_ON_NTH}:-1}}" ]; then
      kill -9 0
    fi
  fi
done
exit 0
"""


def install_kill_hook(repo: Path) -> None:
    """Write the ``reference-transaction`` hook into the repository's own hooks directory."""
    hooks = Path(subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-path", "hooks"], capture_output=True, text=True, check=True).stdout.strip())
    hooks = hooks if hooks.is_absolute() else repo / hooks
    hooks.mkdir(parents=True, exist_ok=True)
    hook = hooks / "reference-transaction"
    hook.write_text(_HOOK, encoding="utf-8")
    hook.chmod(0o755)


def run_killed_at(mission: CoordMission, args: Sequence[str], ref: str, *, nth: int = 1) -> subprocess.CompletedProcess[str]:
    """Run the real CLI; SIGKILL its process group at the *nth* update of *ref* (``refs/heads/...``)."""
    env = _cli_env(mission.home)
    env[KILL_ON_REF] = ref
    env[KILL_ON_NTH] = str(nth)
    env[KILL_COUNTER] = str(mission.home / f"kill-counter-{os.getpid()}-{id(env)}")
    process = subprocess.Popen(
        [sys.executable, "-m", "specify_cli", *args],
        cwd=str(mission.repo),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=600)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
    return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)
