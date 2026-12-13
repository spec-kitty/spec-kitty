"""Destructive git remedy text for the CLI (#3931).

The renderers live in :mod:`specify_cli.core.git_remedies` so non-CLI layers can
share them (#8118, following the #7510 ``commit_recipe`` move); this module
re-exports them for CLI callers. It holds no command text of its own.
"""

from __future__ import annotations

from specify_cli.core.git_remedies import GIT_UNDO_ALTERNATIVES, checkout_file_recipe, restore_recipe

__all__ = ["GIT_UNDO_ALTERNATIVES", "checkout_file_recipe", "restore_recipe"]
