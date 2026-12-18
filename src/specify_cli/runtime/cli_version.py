"""The running CLI's version, and the unsupported ``runtime.pin_version`` warning.

These two helpers outlived the global runtime-asset bootstrap that used to own
them: Spec Kitty no longer copies mission assets into ``~/.kittify`` (a Mission
runs from the definition recorded in it at create, ADR-0007 I-2).
"""

from __future__ import annotations

import logging
import warnings
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

_FALLBACK_VERSION = "0.0.0-dev"


def get_cli_version() -> str:
    """Return the current CLI version string.

    Defensive: when the package's ``__version__`` is missing or ``None``
    (partial installs, broken editable layouts, import cycles), fall back to
    ``"0.0.0-dev"`` rather than crashing later string handling (issue #1070).
    """
    try:
        from specify_cli import __version__ as _version
    except Exception:  # noqa: BLE001 — any import failure degrades to the fallback version, logged below
        logger.warning("Could not import specify_cli.__version__; falling back to %s", _FALLBACK_VERSION)
        return _FALLBACK_VERSION
    if not isinstance(_version, str) or not _version:
        logger.warning("specify_cli.__version__ resolved to %r; falling back to %s", _version, _FALLBACK_VERSION)
        return _FALLBACK_VERSION
    return _version


def check_version_pin(project_dir: Path) -> None:
    """Warn when ``.kittify/config.yaml`` sets ``runtime.pin_version``.

    Version pinning is not supported. A pin is never silently honored: a
    ``logging.warning`` and a ``UserWarning`` both say so.
    """
    config_path = project_dir / ".kittify" / "config.yaml"
    if not config_path.exists():
        return
    try:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return  # an unreadable config is reported by the command that reads it
    runtime = config.get("runtime") if isinstance(config, dict) else None
    if not isinstance(runtime, dict) or "pin_version" not in runtime:
        return
    msg = f"runtime.pin_version={runtime['pin_version']} found in .kittify/config.yaml. Version pinning is not supported; the pin will NOT be honored."
    logger.warning(msg)
    warnings.warn(msg, UserWarning, stacklevel=2)
