"""Schema version detection and compatibility checking for Spec Kitty projects.

This module replaces heuristic version detection with a single integer comparison.
Every project carries a ``spec_kitty.schema_version`` integer in
``.kittify/metadata.yaml``.  The CLI refuses to operate on projects whose schema
version does not match ``REQUIRED_SCHEMA_VERSION``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import yaml


# Inclusive range of project schema versions this CLI build supports.
# Both endpoints set to the same value during the no-op activation phase
# (no project is currently blocked by the gate). A later release will bump
# MIN after the migration that retires schemas <MIN ships.
MIN_SUPPORTED_SCHEMA: int = 3
MAX_SUPPORTED_SCHEMA: int = 3

# DEPRECATED: kept for backward-compatible imports. New code should read
# MIN_SUPPORTED_SCHEMA / MAX_SUPPORTED_SCHEMA directly.
REQUIRED_SCHEMA_VERSION: int | None = MIN_SUPPORTED_SCHEMA

# Capabilities introduced by each schema version.
SCHEMA_CAPABILITIES: dict[int, list[str]] = {
    3: ["canonical_context", "event_log_authority", "ownership_manifest", "thin_shims"],
}

# ---------------------------------------------------------------------------
# Canonical "current" stamp targets (issue #840)
# ---------------------------------------------------------------------------
#
# These constants are the single source of truth that ``spec-kitty init``
# stamps into a fresh project's ``.kittify/metadata.yaml``. They MUST agree
# with the schema version and capability set the migration runner targets
# after a clean run (see ``specify_cli.migration.runner``). Keeping both
# code paths bound to the same constants prevents drift between fresh-init
# projects and migrated projects.

#: Schema version a fresh project gets stamped with by ``init``.
CURRENT_SCHEMA_VERSION: int = MAX_SUPPORTED_SCHEMA

#: Capability flags a fresh project gets stamped with by ``init``.
#:
#: This is an additive map of capability-name -> True. The runtime treats a
#: missing key as "off" and a present-True key as "on". It is intentionally
#: a ``dict[str, bool]`` (rather than a list) so operators may extend the
#: map with their own keys without colliding on list ordering. ``init``
#: never overwrites or removes keys an operator has authored.
CURRENT_SCHEMA_CAPABILITIES: dict[str, bool] = {
    name: True for name in SCHEMA_CAPABILITIES[MAX_SUPPORTED_SCHEMA]
}

#: Largest ``.kittify/metadata.yaml`` read as project metadata (CHK020). The one size
#: limit: the compat planner, ``upgrade`` and ``migrate`` all ask
#: :func:`metadata_parse_error`.
MAX_METADATA_BYTES: int = 262_144  # 256 KiB

#: What reading ``metadata.yaml`` raises for a file that is not readable metadata. Besides
#: the I/O and YAML errors, PyYAML raises ``ValueError`` for a timestamp that is no date
#: (``2001-99-99``; ``UnicodeDecodeError`` is one too) and deep nesting exhausts the
#: interpreter's recursion limit.
METADATA_READ_ERRORS: tuple[type[BaseException], ...] = (OSError, yaml.YAMLError, ValueError, RecursionError)

__all__ = [
    "MAX_METADATA_BYTES",
    "METADATA_READ_ERRORS",
    "MIN_SUPPORTED_SCHEMA",
    "MAX_SUPPORTED_SCHEMA",
    "REQUIRED_SCHEMA_VERSION",
    "SCHEMA_CAPABILITIES",
    "CURRENT_SCHEMA_VERSION",
    "CURRENT_SCHEMA_CAPABILITIES",
    "CompatibilityStatus",
    "CompatibilityResult",
    "get_project_schema_version",
    "SchemaStampChange",
    "invalid_schema_stamp",
    "metadata_parse_error",
    "pending_schema_stamp_change",
    "check_compatibility",
]


class CompatibilityStatus(StrEnum):
    """Outcome of a schema-version compatibility check."""

    COMPATIBLE = "compatible"
    UNMIGRATED = "unmigrated"      # schema_version field absent (legacy project)
    OUTDATED = "outdated"          # project < CLI (must upgrade project)
    CLI_OUTDATED = "cli_outdated"  # project > CLI (must upgrade CLI)


@dataclass
class CompatibilityResult:
    """Structured result returned by ``check_compatibility``."""

    status: CompatibilityStatus
    project_version: int | None
    cli_version: int
    message: str
    exit_code: int

    @property
    def is_compatible(self) -> bool:
        """Return True only when the project and CLI versions match."""
        return self.status == CompatibilityStatus.COMPATIBLE


def get_project_schema_version(repo_root: Path) -> int | None:
    """Read the ``spec_kitty.schema_version`` integer from ``.kittify/metadata.yaml``.

    Args:
        repo_root: Root directory of the project (parent of ``.kittify/``).

    Returns:
        The schema version integer, or ``None`` if the field is absent (legacy
        project that has never been migrated to the schema-version model).
    """
    metadata_path = repo_root / ".kittify" / "metadata.yaml"
    if not metadata_path.exists():
        return None

    try:
        with open(metadata_path, encoding="utf-8-sig") as fh:
            data = yaml.safe_load(fh)
    except METADATA_READ_ERRORS:
        return None

    if not isinstance(data, dict):
        return None

    spec_kitty = data.get("spec_kitty", {})
    if not isinstance(spec_kitty, dict):
        return None

    raw = spec_kitty.get("schema_version")
    if raw is None:
        return None

    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _plain(detail: str) -> str:
    """*detail* reduced to the characters the gate's message sanitiser keeps (``compat.messages._safe``).

    A reason with any other character (a parenthesis, a quote) is shown by the gate
    as ``<unavailable>``, which hides why the file is unreadable.
    """
    return re.sub(r"[^A-Za-z0-9.\-+_ /=:]", "", detail)[:160].strip()


def metadata_parse_error(repo_root: Path) -> str | None:
    """Why ``.kittify/metadata.yaml`` cannot be read as metadata, or ``None`` (#8152).

    :func:`get_project_schema_version` answers ``None`` both for an absent field and
    for a file that is not valid YAML, so a reader that needs the difference asks
    this. ``None`` when the file is absent or parses to a mapping (an empty file
    included); a description when it cannot be read or parsed, is larger than
    :data:`MAX_METADATA_BYTES`, or parses to something other than a mapping. This is
    the one definition of "cannot be read": the compat planner, ``upgrade`` and
    ``migrate`` all ask it.
    """
    metadata_path = repo_root / ".kittify" / "metadata.yaml"
    if not metadata_path.exists():
        return None
    try:
        if metadata_path.stat().st_size > MAX_METADATA_BYTES:
            return f"metadata.yaml is larger than {MAX_METADATA_BYTES // 1024} KiB"
        with open(metadata_path, encoding="utf-8-sig") as fh:
            data = yaml.safe_load(fh)
    except OSError as exc:
        return f"metadata.yaml could not be read: {_plain(exc.strerror or type(exc).__name__)}"
    except yaml.YAMLError as exc:
        first_line = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        return f"metadata.yaml is not valid YAML: {_plain(first_line)}"
    except UnicodeDecodeError:
        return "metadata.yaml is not UTF-8 text"
    except (ValueError, RecursionError) as exc:  # see METADATA_READ_ERRORS
        return f"metadata.yaml is not valid YAML: {_plain(str(exc).splitlines()[0] if str(exc) else type(exc).__name__)}"
    if data is not None and not isinstance(data, dict):
        return "metadata.yaml is not a mapping"
    if isinstance(data, dict) and "spec_kitty" in data and not isinstance(data["spec_kitty"], dict):
        return "metadata.yaml has a spec_kitty value that is not a mapping"
    return None


#: Sentinel for "the field is not recorded", distinct from every recorded value.
_ABSENT: object = object()

#: Stable codes of the two stamp changes ``spec-kitty upgrade`` reports (#8152).
_SCHEMA_STAMP_ESTABLISHED = "SCHEMA_STAMP_ESTABLISHED"
_SCHEMA_STAMP_REPLACED = "SCHEMA_STAMP_REPLACED"

_METADATA_FILE = ".kittify/metadata.yaml"


def _recorded_schema_stamp(repo_root: Path) -> object:
    """The raw recorded ``spec_kitty.schema_version``, or ``_ABSENT``; ``None`` when no stamp can be written.

    ``_ABSENT`` includes a project whose ``metadata.yaml`` is missing or empty: an
    upgrade that runs writes the file, and the stamp with it. ``None`` is a directory
    with no ``.kittify/``, and a file that cannot be read
    (:func:`metadata_parse_error` answers that).
    """
    kittify_dir = repo_root / ".kittify"
    if not kittify_dir.is_dir():
        return None
    metadata_path = kittify_dir / "metadata.yaml"
    if not metadata_path.exists():
        return _ABSENT
    try:
        with open(metadata_path, encoding="utf-8-sig") as fh:
            data = yaml.safe_load(fh)
    except METADATA_READ_ERRORS:
        return None
    if data is None:
        return _ABSENT
    if not isinstance(data, dict):
        return None
    spec_kitty = data.get("spec_kitty", {})
    if not isinstance(spec_kitty, dict):
        return None
    raw: object = spec_kitty.get("schema_version")
    return _ABSENT if raw is None else raw


def _is_schema_stamp(raw: object) -> bool:
    """A stamp is a non-negative integer (``True`` and ``False`` are not stamps)."""
    return isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0


def invalid_schema_stamp(repo_root: Path) -> object | None:
    """The recorded ``spec_kitty.schema_version`` when it is present but not a schema stamp (#8152).

    ``None`` when the field is absent, valid, or the file cannot be read
    (:func:`metadata_parse_error` answers that).
    """
    raw = _recorded_schema_stamp(repo_root)
    if raw is None or raw is _ABSENT or _is_schema_stamp(raw):
        return None
    return raw


@dataclass(frozen=True)
class SchemaStampChange:
    """A stamp write of ``spec-kitty upgrade`` that is more than advancing a valid stamp (#8152).

    Two cases, reported apart (operator ruling 2026-12-13): the project records no
    ``schema_version`` and the upgrade establishes one (``SCHEMA_STAMP_ESTABLISHED``,
    an expected state of an older project, not damage), or it records a value that
    is not a stamp and the upgrade replaces it (``SCHEMA_STAMP_REPLACED``). Every
    surface that reports the change (the real run, the text preview and both JSON
    previews) renders it from here, so they cannot word it differently.
    """

    code: str
    recorded: object | None
    stamp: int

    @property
    def _recorded_text(self) -> str:
        text = repr(self.recorded)
        return text if len(text) <= 64 else text[:61] + "..."

    @property
    def severity(self) -> str:
        """``info`` for an established stamp (nothing was wrong), ``warning`` for a replaced one."""
        return "info" if self.code == _SCHEMA_STAMP_ESTABLISHED else "warning"

    def preview_line(self) -> str:
        """What a preview says the upgrade would do."""
        if self.code == _SCHEMA_STAMP_ESTABLISHED:
            return f"No schema_version is recorded in {_METADATA_FILE}; the upgrade would record {self.stamp}."
        return f"schema_version {self._recorded_text} in {_METADATA_FILE} is not a valid schema stamp; the upgrade would replace it with {self.stamp}."

    def applied_line(self) -> str:
        """What the real run says it did."""
        if self.code == _SCHEMA_STAMP_ESTABLISHED:
            return f"No schema_version was recorded in {_METADATA_FILE}; recorded {self.stamp}."
        return f"schema_version {self._recorded_text} in {_METADATA_FILE} was not a valid schema stamp; replaced with {self.stamp}."


def pending_schema_stamp_change(repo_root: Path) -> SchemaStampChange | None:
    """The stamp a successful ``spec-kitty upgrade`` would establish or replace, or ``None`` (#8152).

    ``None`` when the recorded value is a valid stamp (advancing it is the ordinary
    upgrade), and when the upgrade writes no stamp at all: there is no ``.kittify/``,
    the file is unreadable, or this CLI is not schema-aware. It does not decide whether
    the upgrade runs; a caller asks only for a run that is not refused.
    """
    if REQUIRED_SCHEMA_VERSION is None:
        return None
    raw = _recorded_schema_stamp(repo_root)
    if raw is None or _is_schema_stamp(raw):
        return None
    if raw is _ABSENT:
        return SchemaStampChange(code=_SCHEMA_STAMP_ESTABLISHED, recorded=None, stamp=REQUIRED_SCHEMA_VERSION)
    return SchemaStampChange(code=_SCHEMA_STAMP_REPLACED, recorded=raw, stamp=REQUIRED_SCHEMA_VERSION)


def check_compatibility(
    project_version: int | None,
    cli_version: int,
) -> CompatibilityResult:
    """Compare project schema version against the CLI's required version.

    Args:
        project_version: Value returned by ``get_project_schema_version``, or
            ``None`` for legacy projects that have no schema_version field.
        cli_version: The CLI's required schema version (``REQUIRED_SCHEMA_VERSION``).

    Returns:
        A ``CompatibilityResult`` describing whether the project can be used
        with this CLI build, with an actionable message and appropriate exit code.
    """
    if project_version is None:
        return CompatibilityResult(
            status=CompatibilityStatus.UNMIGRATED,
            project_version=None,
            cli_version=cli_version,
            message=(
                "Project requires migration. "
                "Run `spec-kitty upgrade` to continue."
            ),
            exit_code=1,
        )

    if project_version < cli_version:
        return CompatibilityResult(
            status=CompatibilityStatus.OUTDATED,
            project_version=project_version,
            cli_version=cli_version,
            message=(
                f"Spec Kitty project schema {project_version} is outdated. "
                f"Run `spec-kitty upgrade` to update to version {cli_version}."
            ),
            exit_code=1,
        )

    if project_version > cli_version:
        # FR-021: route upgrade command through the single domain planner.
        from specify_cli.compat.upgrade_hint import current_upgrade_command

        _upgrade_cmd = current_upgrade_command()

        return CompatibilityResult(
            status=CompatibilityStatus.CLI_OUTDATED,
            project_version=project_version,
            cli_version=cli_version,
            message=(
                f"Spec Kitty project schema {project_version} is newer than this CLI "
                f"supports ({cli_version}). "
                f"Upgrade your CLI: `{_upgrade_cmd}` or use the "
                "upgrade command for your installer. For virtualenv installs, "
                "run `pip install --upgrade spec-kitty-cli`."
            ),
            exit_code=1,
        )

    # project_version == cli_version
    return CompatibilityResult(
        status=CompatibilityStatus.COMPATIBLE,
        project_version=project_version,
        cli_version=cli_version,
        message="",
        exit_code=0,
    )
