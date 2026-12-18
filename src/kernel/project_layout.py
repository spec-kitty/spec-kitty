"""Names of the directories a Spec Kitty project keeps at its repository root.

``kernel`` owns these names because layers on both sides of ``specify_cli``
compose paths under them, and only ``kernel`` is importable from all of them.
``mission_runtime``, ``runtime`` and ``specify_cli`` take the name from here;
``specify_cli.core.constants`` re-exports :data:`KITTY_SPECS_DIR`, so existing
imports keep working.

The state directory name (``.kittify``) was owned by the deleted
``kernel.charter_pack_paths`` (Mission core-consumes-only-01MA3P9W); its callers
are repointed in WP02.
"""

from __future__ import annotations

__all__ = ["KITTY_SPECS_DIR"]

#: The directory, relative to a checkout root, that holds one directory per Mission.
KITTY_SPECS_DIR = "kitty-specs"
