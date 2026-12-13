"""The upgrade floor: the oldest project version this CLI upgrades from or works on (#8132).

Migrations for projects older than :data:`UPGRADE_FLOOR_VERSION` were removed, so such a
project must be upgraded through that release first. This module is the one authority for
that rule. ``spec-kitty upgrade`` refuses through :func:`upgrade_target_refusal`; the compat
planner (every mutating command) and ``spec-kitty init`` refuse through
:func:`recorded_version_below_floor`. It lives outside ``runner.py`` so a caller does not load the
migration runner's own dependencies; importing it still runs ``specify_cli.upgrade/__init__``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from packaging.version import InvalidVersion, Version

from specify_cli.core.constants import KITTIFY_DIR

from .ledger import LedgerEvidenceError, recorded_cli_versions


def _display_version(value: str) -> str:
    """Bound untrusted version text without emitting terminal control characters."""
    escaped = value.encode("unicode_escape").decode("ascii")
    return escaped if len(escaped) <= 256 else escaped[:253] + "..."


#: The oldest project version this CLI upgrades from. Migrations for older
#: projects were removed; such a project upgrades through this release first.
UPGRADE_FLOOR_VERSION = "3.2.7"

#: Error code that starts the refusal for a project below the upgrade floor.
UPGRADE_FLOOR_REFUSED = "UPGRADE_FLOOR_REFUSED"


@dataclass(frozen=True)
class UpgradeTargetRefusal:
    """Why an upgrade from one version to a target is refused.

    *code* is the stable machine code of the refusal, ``UPGRADE_FLOOR_REFUSED`` for
    a project below the upgrade floor, and ``None`` for a version that does not parse
    or a downgrade. *message* is the operator-facing text; a coded refusal's message
    starts with its code. Callers branch on *code*, never on the message (#8143).
    """

    message: str
    code: str | None = None


def _below_floor_refusal(from_version: str) -> str:
    floor = UPGRADE_FLOOR_VERSION
    return (
        f"{UPGRADE_FLOOR_REFUSED}: this project was last upgraded by spec-kitty {_display_version(from_version)}, "
        f"older than {floor}, the oldest version this release upgrades from. Upgrade through {floor} first: "
        f"install spec-kitty-cli=={floor} (for example `pipx install --force spec-kitty-cli=={floor}`), "
        "run `spec-kitty upgrade` in this project and commit the result, then reinstall this release and run "
        "`spec-kitty upgrade` again. See docs/migrations/upgrade-floor.md."
    )


def _ledger_floor_shortfall(project_path: Path) -> str | None:
    """Why the migration ledger does not show this project at the floor, or ``None`` when it does.

    No release at or below the floor writes the ledger, and every record carries the
    version of the CLI that wrote it. So a ledger proves the floor only when it reads
    cleanly, holds at least one record, and some record names a release at or above
    the floor. Mere presence of the file proves nothing.
    """
    try:
        versions = recorded_cli_versions(project_path)
    except LedgerEvidenceError as exc:
        return f"its migration ledger is malformed ({exc})"
    if versions is None:
        return "it has no migration ledger"
    if not versions:
        return "its migration ledger is empty"
    floor = Version(UPGRADE_FLOOR_VERSION)
    for recorded in versions:
        try:
            if Version(recorded) >= floor:
                return None
        except InvalidVersion:
            continue
    return f"no record in its migration ledger was written by spec-kitty {UPGRADE_FLOOR_VERSION} or later"


def _unknown_version_refusal(project_path: Path | None) -> str | None:
    """Refuse a project with no readable version unless its migration ledger proves it is at the floor.

    A project with ``.kittify/`` but neither a readable version nor ledger evidence
    cannot be shown to be at the floor, so its missing migrations would be skipped
    silently.
    """
    if project_path is None or not (project_path / KITTIFY_DIR).is_dir():
        return None
    shortfall = _ledger_floor_shortfall(project_path)
    if shortfall is None:
        return None
    floor = UPGRADE_FLOOR_VERSION
    return (
        f"{UPGRADE_FLOOR_REFUSED}: this project records no Spec Kitty version (.kittify/metadata.yaml is "
        f"missing or unreadable) and {shortfall}, so it cannot be shown to be at {floor} or later. "
        f"If Spec Kitty {floor} or later last upgraded it, restore .kittify/metadata.yaml from the project's "
        f"history. Otherwise upgrade through {floor} first: install spec-kitty-cli=={floor}, run "
        "`spec-kitty upgrade` and commit the result, then reinstall this release and run `spec-kitty upgrade` "
        "again. See docs/migrations/upgrade-floor.md."
    )


def upgrade_target_refusal(from_version: str, target_version: str, project_path: Path | None = None) -> UpgradeTargetRefusal | None:
    """Validate PEP 440 before selection; equal and future targets remain eligible.

    A project whose recorded version is below :data:`UPGRADE_FLOOR_VERSION` is
    refused: the migrations that would bring it to the floor are not shipped. With
    *project_path*, a project whose version is unknown is refused too unless its
    migration ledger shows a release at or above the floor wrote to it.

    The floor binds a target at or above it, which every release is. A development
    or test build that reports a version below the floor (``0.0.0-dev``, or the
    ``SPEC_KITTY_TEST_MODE`` default) is not a release the floor governs, so it
    keeps upgrading the projects it stamps itself.
    """
    try:
        requested = Version(target_version)
    except InvalidVersion:
        return UpgradeTargetRefusal(f"Invalid upgrade target version: {_display_version(target_version)}")
    floor_applies = requested >= Version(UPGRADE_FLOOR_VERSION)
    if from_version == "unknown":
        unknown = _unknown_version_refusal(project_path) if floor_applies else None
        return UpgradeTargetRefusal(unknown, UPGRADE_FLOOR_REFUSED) if unknown else None
    try:
        current = Version(from_version)
    except InvalidVersion:
        return UpgradeTargetRefusal(f"Invalid project metadata version: {_display_version(from_version)}")
    if floor_applies and current < Version(UPGRADE_FLOOR_VERSION):
        return UpgradeTargetRefusal(_below_floor_refusal(from_version), UPGRADE_FLOOR_REFUSED)
    if requested < current:
        return UpgradeTargetRefusal(f"Refusing to downgrade project metadata from {_display_version(from_version)} to {_display_version(target_version)}")
    return None


def validate_upgrade_target(from_version: str, target_version: str, project_path: Path | None = None) -> str | None:
    """The message of :func:`upgrade_target_refusal`, or ``None`` when the upgrade is allowed."""
    refusal = upgrade_target_refusal(from_version, target_version, project_path)
    return refusal.message if refusal is not None else None


def recorded_project_version(project_path: Path) -> str | None:
    """The Spec Kitty version ``.kittify/metadata.yaml`` records, or ``None`` when it records none.

    Reads ``spec_kitty.version`` alone and tolerates everything else in the file: the
    metadata loader raises on a sibling key of the wrong shape, and a project whose version
    is plainly recorded must not escape the floor because another key is malformed.
    ``None`` covers an absent or unparseable file and a file that names no version. Such a
    project keeps the verdict it had before the floor existed; reading it never fails a
    command that only reports.
    """
    try:
        data = yaml.safe_load((project_path / KITTIFY_DIR / "metadata.yaml").read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return None
    block = data.get("spec_kitty") if isinstance(data, dict) else None
    version = block.get("version") if isinstance(block, dict) else None
    if isinstance(version, (int, float)) and not isinstance(version, bool):
        version = str(version)  # YAML reads an unquoted ``4.0`` as a number
    return version if isinstance(version, str) and version != "unknown" else None


def recorded_version_below_floor(project_path: Path, cli_version: str) -> str | None:
    """The project's recorded version when the floor refuses it under a CLI at *cli_version*, else ``None``.

    The same rule ``spec-kitty upgrade`` applies (:func:`upgrade_target_refusal`), read from
    the project's own recorded version. Any other target problem (no recorded version, a
    version that does not parse, a downgrade) is not a floor refusal here: ``upgrade``
    reports those itself, and ``init`` refuses an unparseable one on its own.
    """
    recorded = recorded_project_version(project_path)
    if recorded is None:
        return None
    refusal = upgrade_target_refusal(recorded, cli_version, project_path)
    return recorded if refusal is not None and refusal.code == UPGRADE_FLOOR_REFUSED else None


__all__ = [
    "UPGRADE_FLOOR_REFUSED",
    "UPGRADE_FLOOR_VERSION",
    "UpgradeTargetRefusal",
    "recorded_project_version",
    "recorded_version_below_floor",
    "upgrade_target_refusal",
    "validate_upgrade_target",
]
