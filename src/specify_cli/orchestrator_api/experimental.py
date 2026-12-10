"""Experimental orchestrator-api operations (DL10, B6').

Experimental API operations are outside the supported Legacy release envelope,
so using one must be explicit and contained. This module is the one authority
for which verbs are experimental and whether the caller opted in:

* a **gated** verb refuses ``UNSUPPORTED_CAPABILITY`` before it reads the
  repository, unless :data:`OPT_IN_ENV` is truthy (``core.env.is_truthy``);
* a **labelled** verb runs, and the delivery profile names it experimental.

``consolidate-mission`` is gated: it moves branches, and the host command
``spec-kitty consolidate`` is the supported route. ``accept-mission`` is
labelled only: it moves no branch.
"""

from __future__ import annotations

import os

from specify_cli.core.env import is_truthy

#: The process-wide opt-in for gated experimental verbs.
OPT_IN_ENV = "SPEC_KITTY_ORCHESTRATOR_EXPERIMENTAL"

#: Verb -> the supported host command, with ``{mission}`` for the Mission handle.
GATED: dict[str, str] = {
    "consolidate-mission": "spec-kitty consolidate --mission {mission}",
}

#: Verbs that always run but are outside the supported envelope.
LABELLED: tuple[str, ...] = ("accept-mission",)


def opted_in() -> bool:
    """Return whether the caller opted in to gated experimental verbs."""
    return bool(is_truthy(os.environ.get(OPT_IN_ENV)))


def refused() -> list[str]:
    """Gated verbs this process refuses (empty once opted in)."""
    return [] if opted_in() else sorted(GATED)


def profile() -> dict[str, object]:
    """The delivery profile's ``experimental`` object."""
    on = opted_in()
    return {
        "opt_in_env": OPT_IN_ENV,
        "opted_in": on,
        "refused": refused(),
        "labelled": sorted({*LABELLED, *(GATED if on else ())}),
    }


def refusal(command: str, mission: str) -> tuple[str, dict[str, object]] | None:
    """Return ``(message, data)`` when *command* is gated and not opted in, else ``None``.

    Reads only the environment, never the repository.
    """
    if command not in GATED or opted_in():
        return None
    host_command = GATED[command].format(mission=mission)
    message = f"{command} is experimental and outside the supported envelope; use `{host_command}`, or set {OPT_IN_ENV}=1 to opt in"
    return message, {
        "capability": command,
        "experimental": True,
        "opt_in_env": OPT_IN_ENV,
        "host_command": host_command,
    }


__all__ = ["GATED", "LABELLED", "OPT_IN_ENV", "opted_in", "profile", "refusal", "refused"]
