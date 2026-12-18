"""Global runtime management for spec-kitty.

This subpackage manages the user-global ~/.kittify/ directory and the
global agent command and skill assets. It holds no mission assets: a Mission
runs from the definition recorded in it at create (ADR-0007 I-2).
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_CLI_VERSION_MODULE = "specify_cli.runtime.cli_version"
_HOME_MODULE = "specify_cli.runtime.home"
_MIGRATE_MODULE = "specify_cli.runtime.migrate"
_RESOLVER_MODULE = "specify_cli.runtime.resolver"
_SHOW_ORIGIN_MODULE = "specify_cli.runtime.show_origin"

_EXPORT_MODULES = {
    "AssetDisposition": _MIGRATE_MODULE,
    "MigrationReport": _MIGRATE_MODULE,
    "OriginEntry": _SHOW_ORIGIN_MODULE,
    "ResolutionResult": _RESOLVER_MODULE,
    "ResolutionTier": _RESOLVER_MODULE,
    "check_version_pin": _CLI_VERSION_MODULE,
    "classify_asset": _MIGRATE_MODULE,
    "collect_origins": _SHOW_ORIGIN_MODULE,
    "execute_migration": _MIGRATE_MODULE,
    "get_kittify_home": _HOME_MODULE,
    "resolve_command": _RESOLVER_MODULE,
    "resolve_mission": _RESOLVER_MODULE,
    "resolve_template": _RESOLVER_MODULE,
}


def __getattr__(name: str) -> Any:
    """Lazily resolve package re-exports without importing all runtime helpers."""
    try:
        module_name = _EXPORT_MODULES[name]
    except KeyError as exc:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
    value = getattr(import_module(module_name), name)
    globals()[name] = value
    return value

__all__ = [
    "AssetDisposition",
    "MigrationReport",
    "OriginEntry",
    "ResolutionResult",
    "ResolutionTier",
    "check_version_pin",
    "classify_asset",
    "collect_origins",
    "execute_migration",
    "get_kittify_home",
    "resolve_command",
    "resolve_mission",
    "resolve_template",
]
