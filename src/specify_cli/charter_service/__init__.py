"""Core's consumption of governance through the Charter service (First Contact, spec-kitty-charter#768).

``generated/`` holds the client generated from the pinned contract (``client.lock.yaml``); it is not committed and
is made by ``scripts/charter_service/generate_client.py``. ``adapter`` is the one place Core turns its calls into
answers or named refusals.
"""

from __future__ import annotations

from specify_cli.charter_service.adapter import (
    CharterEndpoint,
    CharterRefusal,
    CharterRefusalCode,
    CharterSession,
    pinned_contract_version,
)

__all__ = [
    "CharterEndpoint",
    "CharterRefusal",
    "CharterRefusalCode",
    "CharterSession",
    "pinned_contract_version",
]
