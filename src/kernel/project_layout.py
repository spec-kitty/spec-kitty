"""Names of the directories a Spec Kitty project keeps at its repository root.

``kernel`` owns these names because layers on both sides of ``specify_cli``
compose paths under them, and only ``kernel`` is importable from all of them.
``mission_runtime``, ``runtime`` and ``specify_cli`` take the name from here;
``charter`` may, and today still spells its own literal.
``specify_cli.core.constants`` re-exports :data:`KITTY_SPECS_DIR`, so existing
imports keep working.

The state directory name (``.kittify``) is owned by
:data:`kernel.charter_pack_paths.KITTIFY_DIRNAME`.
"""

from __future__ import annotations

__all__ = ["KITTY_SPECS_DIR"]

#: The directory, relative to a checkout root, that holds one directory per Mission.
KITTY_SPECS_DIR = "kitty-specs"
