"""Names of the directories a Spec Kitty project keeps at its repository root.

``kernel`` owns these names because every layer composes paths under them:
``charter``, ``mission_runtime``, ``runtime`` and ``specify_cli`` all address
Mission directories, and only ``kernel`` is importable from all four.
``specify_cli.core.constants`` re-exports :data:`KITTY_SPECS_DIR`, so existing
imports keep working.

The state directory name (``.kittify``) is owned by
:data:`kernel.charter_pack_paths.KITTIFY_DIRNAME`.
"""

from __future__ import annotations

__all__ = ["KITTY_SPECS_DIR"]

#: The directory, relative to a checkout root, that holds one directory per Mission.
KITTY_SPECS_DIR = "kitty-specs"
