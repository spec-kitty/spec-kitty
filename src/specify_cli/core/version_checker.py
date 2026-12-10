"""Version compatibility checking for spec-kitty CLI and projects."""

from __future__ import annotations


def get_cli_version() -> str:
    """Get the installed spec-kitty-cli version.

    Returns:
        Version string (e.g., "0.9.0" or "0.5.0-dev")

    Raises:
        RuntimeError: If test mode is enabled but no version override is set
    """
    import os

    # Test mode: MUST use override, never fall back to installed version
    # This ensures tests always use source code version, not pip-installed package
    if os.environ.get("SPEC_KITTY_TEST_MODE") == "1":
        override = os.environ.get("SPEC_KITTY_CLI_VERSION")
        if not override:
            raise RuntimeError(
                "SPEC_KITTY_TEST_MODE=1 requires SPEC_KITTY_CLI_VERSION to be set. "
                "This is a bug in the test fixtures. Tests must use the isolated_env "
                "fixture to ensure proper version isolation."
            )
        return override

    # Production mode: allow override, then try installed, then module __version__
    override_version = os.environ.get("SPEC_KITTY_CLI_VERSION")
    if override_version:
        return override_version

    # Resolve the installed version through the active DistributionProfile so a
    # renamed / private-index fork reports its own distribution (and aliases),
    # not the hardcoded upstream name (#2857). Falls back to __version__ when no
    # matching distribution metadata is installed (e.g. editable checkout).
    try:
        from specify_cli.distribution import resolve_distribution_profile
        from specify_cli.distribution.installed_version import (
            resolve_installed_distribution_version,
        )

        profile = resolve_distribution_profile()
        resolved = resolve_installed_distribution_version(profile.package_name, profile.package_aliases, default="")
        if resolved:
            return resolved
    except Exception:
        pass

    # Fall back to __version__ from __init__.py
    try:
        from specify_cli import __version__

        return __version__
    except (ImportError, AttributeError):
        return "unknown"


def should_check_version(command_name: str) -> bool:
    """Determine if version check is required for a command.

    Args:
        command_name: Name of the command being executed

    Returns:
        True if version check required, False if should skip
    """
    # Commands that skip version check (they create or fix version issues)
    skip_commands = {
        "init",
        "upgrade",
        "version",  # --version flag
        "help",  # --help flag
    }

    return command_name not in skip_commands


def maybe_emit_no_upgrade_notice(command_name: str) -> bool:
    """Reuse ``should_check_version`` to gate the WP09 no-upgrade notifier.

    This helper is the only sanctioned bridge between the existing version-check
    gate and the new no-upgrade UX. It deliberately reuses ``should_check_version``
    so that there is **no parallel gate** to maintain.

    Args:
        command_name: Name of the command being executed (same input as
            :func:`should_check_version`).

    Returns:
        ``True`` if a notice was emitted, ``False`` otherwise. The return value
        is informational; callers do not need to act on it.

    Notes:
        - This function never raises. The notifier itself swallows all
          exceptions, and the call below is additionally guarded by
          ``try/except`` for defence-in-depth.
        - Uses the existing ``should_check_version`` gate; does not introduce
          a parallel decision point.
    """
    try:
        if not should_check_version(command_name):
            return False

        from specify_cli.distribution import resolve_distribution_profile

        if resolve_distribution_profile().disable_public_pypi_notifier:
            return False

        # Deferred import to keep this module light and to avoid pulling httpx
        # into hot import paths for commands that skip the check.
        from specify_cli.core.upgrade_notifier import (
            maybe_emit_upgrade_notice,
        )

        cli_version = get_cli_version()
        return maybe_emit_upgrade_notice(cli_version)
    except Exception:  # noqa: BLE001 — notifier must never block the CLI
        return False
