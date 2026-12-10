"""Best-effort preparation of the global startup assets (#6473).

The CLI root callback prepares three owners in the home folder before every
command: the runtime assets (``bootstrap.ensure_runtime``), the agent skills
(``agent_skills.refresh_installed_global_agent_skills``) and the agent commands
(``agent_commands.ensure_global_agent_commands``). The requested command does
not need them, so a home folder this process may not write (a read-only mount,
a sandbox that only allows writes to the workspace) must not stop it: the
failure becomes one warning and the command runs.

The two agent owners only *refresh* what Spec Kitty already installed, for the
agents the project at the working directory configures; they never make a
first install into an agent's home folder (DL6). A first install is an explicit
step: ``init``, ``agent config add``, ``agent config sync --create-missing``,
``upgrade`` or ``doctor ... --fix``.

Only that class degrades. Every other ``StartupAssetError`` (a torn read,
source drift, a malformed inventory) and every other ``OSError`` stays fatal.
Commands that do need the assets (``init``, ``agent config add``, ``migrate``)
call the owners directly and still fail with the named ``StartupAssetError``.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Sequence

from specify_cli.runtime.asset_preparation import UNWRITABLE_HOME_CODE, UNWRITABLE_HOME_HINT, StartupAssetError, is_unwritable_home_error

__all__ = ["announce_explicit_global_install_once", "configured_agents_in_working_project", "prepare_startup_assets"]

logger = logging.getLogger(__name__)

#: Written only by the every-agent skill install the root callback ran before
#: DL6; nothing reads it any more. Its presence marks a home folder that relied
#: on that install, and removing it after the notice makes the notice one-time.
_LEGACY_SKILL_STAMP = "agent-skills.lock"

EXPLICIT_INSTALL_NOTICE = (
    "spec-kitty no longer installs agent skills and commands into every agent's home folder on each command. "
    "It now only refreshes what it already installed, for the agents a project configures in .kittify/config.yaml. "
    "To install them for a project's agents, run `spec-kitty agent config sync --create-missing` in that project "
    "(or `spec-kitty agent config add <agent>`). Files installed earlier for agents no project configures are no longer refreshed."
)


def configured_agents_in_working_project() -> list[str]:
    """The agents ``.kittify/config.yaml`` configures for the project at the working directory.

    Outside a project, without ``.kittify/config.yaml``, or with an unreadable
    config, the result is empty: an empty list never means "all agents".
    """
    from specify_cli.core.paths import locate_project_root

    project_root = locate_project_root()
    if project_root is None or not (project_root / ".kittify" / "config.yaml").is_file():
        return []
    from specify_cli.core.agent_config import AgentConfigError, get_configured_agents

    try:
        return list(get_configured_agents(project_root))
    except AgentConfigError as exc:
        logger.debug("startup agent scope: unreadable agent config, refreshing none: %s", exc)
        return []


def announce_explicit_global_install_once(*, json_mode: bool = False) -> None:
    """Tell a user who relied on the every-agent install, once, that it is now explicit.

    The notice goes to stderr, outside ``--json``. In ``--json`` mode diagnostic
    output is silenced, so the stamp is kept and the next human-mode command
    delivers the notice: the stamp is consumed only once the user could see it.
    """
    from specify_cli.runtime.home import get_kittify_home

    stamp = get_kittify_home() / "cache" / _LEGACY_SKILL_STAMP
    if json_mode or not stamp.is_file():
        return
    print(EXPLICIT_INSTALL_NOTICE, file=sys.stderr)
    stamp.unlink()


def prepare_startup_assets(owners: Sequence[tuple[str, Callable[[], None]]]) -> None:
    """Run each ``(label, owner)``; warn once about every owner the home folder refused."""
    refused: list[tuple[str, str]] = []
    for label, owner in owners:
        try:
            owner()
        except StartupAssetError as exc:
            if exc.code != UNWRITABLE_HOME_CODE:
                raise
            refused.append((label, str(exc)))  # the error already carries the hint
        except OSError as exc:
            if not is_unwritable_home_error(exc):
                raise
            refused.append((label, f"{exc}; {UNWRITABLE_HOME_HINT}"))
    if refused:
        logger.warning(
            (
                "spec-kitty could not update its %s; the command continues, but the runtime mission templates "
                "and the global agent commands and skills may be missing or out of date (%s)."
            ),
            _join_labels([label for label, _ in refused]),
            refused[0][1],
        )


def _join_labels(labels: list[str]) -> str:
    return labels[0] if len(labels) == 1 else ", ".join(labels[:-1]) + " and " + labels[-1]
