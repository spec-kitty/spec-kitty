"""The upgrade floor: the oldest project version this CLI upgrades from or works on (#8132).

Migrations for projects older than :data:`UPGRADE_FLOOR_VERSION` were removed, so such a
project must be upgraded through that release first. This module is the one authority for
that rule. ``spec-kitty upgrade`` refuses through :func:`upgrade_target_refusal`; the compat
planner (every mutating command), ``spec-kitty migrate`` and ``spec-kitty init`` refuse through
:func:`recorded_version_shortfall`. A project that records no version is judged by one
rule for all of them, :func:`unrecorded_version_shortfall` (#8216); only ``upgrade`` applies it
to a ``.kittify/`` with no metadata file at all. It lives outside ``runner.py`` so a caller does not load the
migration runner's own dependencies; importing it still runs ``specify_cli.upgrade/__init__``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml
from packaging.version import InvalidVersion, Version

from specify_cli.core.constants import KITTIFY_DIR
from specify_cli.migration.schema_version import METADATA_READ_ERRORS

from .ledger import recorded_cli_versions


def _display_version(value: str) -> str:
    """Bound untrusted version text without emitting terminal control characters."""
    escaped = value.encode("unicode_escape").decode("ascii")
    return escaped if len(escaped) <= 256 else escaped[:253] + "..."


#: The oldest project version this CLI upgrades from. Migrations for older
#: projects were removed; such a project upgrades through this release first.
UPGRADE_FLOOR_VERSION = "3.2.7"

#: Error code that starts the refusal for a project below the upgrade floor.
UPGRADE_FLOOR_REFUSED = "UPGRADE_FLOOR_REFUSED"

#: Code of the refusal for a project whose schema is newer than this CLI supports.
PROJECT_TOO_NEW = "PROJECT_TOO_NEW"

#: Code of the refusal for a recorded project version that is not PEP 440.
INVALID_PROJECT_VERSION = "INVALID_PROJECT_VERSION"


@dataclass(frozen=True)
class UpgradeTargetRefusal:
    """Why an upgrade from one version to a target is refused.

    *code* is the stable machine code of the refusal: ``PROJECT_TOO_NEW`` for a
    project newer than this CLI, ``UPGRADE_FLOOR_REFUSED`` for a project below the
    upgrade floor, ``INVALID_PROJECT_VERSION`` for a recorded project version that
    does not parse, and ``None`` for a target that does not parse or a downgrade.
    *message* is the operator-facing text; the too-new and floor messages start with
    their code. Callers branch on *code*, never on the message (#8143).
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
    version of the CLI that wrote it. So the ledger proves the floor when any well-formed
    record names a release at or above the floor; a malformed line (a leftover merge
    marker, say) is skipped and does not hide that record. Mere presence of the file
    proves nothing. When the floor is not shown, the malformed lines are named so the
    operator can repair them.
    """
    found = recorded_cli_versions(project_path)
    if found is None:
        return "it has no migration ledger"
    floor = Version(UPGRADE_FLOOR_VERSION)
    for recorded in found.versions:
        try:
            if Version(recorded) >= floor:
                return None
        except (InvalidVersion, TypeError):  # a non-string cli_version proves nothing
            continue
    if not found.versions and not found.unreadable:
        return "its migration ledger is empty"
    reason = f"no well-formed record in its migration ledger was written by spec-kitty {UPGRADE_FLOOR_VERSION} or later"
    if found.unreadable:
        named = " and ".join(found.unreadable[:3]) + (f" and {len(found.unreadable) - 3} more" if len(found.unreadable) > 3 else "")
        reason += f" and it skipped {named} as not ledger records - repair them"
    return reason


def unrecorded_version_shortfall(project_path: Path | None) -> str | None:
    """Why a project that records no version cannot be shown to be at the floor, or ``None``.

    The one rule for a project whose ``.kittify/metadata.yaml`` names no version (missing,
    unreadable, no ``version`` key, or a null, empty or ``unknown`` value), shared by
    ``spec-kitty upgrade`` (:func:`upgrade_target_refusal`), the compat gate, ``migrate``
    and ``init`` (:func:`recorded_version_shortfall`, #8216). Without ``.kittify/`` there is
    no project to judge. Otherwise only the migration ledger can show the floor
    (:func:`_ledger_floor_shortfall`); without that evidence the project's missing
    migrations would be skipped silently, so the reason is returned.
    """
    if project_path is None or not (project_path / KITTIFY_DIR).is_dir():
        return None
    return _ledger_floor_shortfall(project_path)


def _unknown_version_refusal(project_path: Path | None) -> str | None:
    """``upgrade``'s message for a project that records no version and has no ledger evidence."""
    shortfall = unrecorded_version_shortfall(project_path)
    if shortfall is None:
        return None
    floor = UPGRADE_FLOOR_VERSION
    return (
        f"{UPGRADE_FLOOR_REFUSED}: this project records no Spec Kitty version (.kittify/metadata.yaml is "
        f"missing or names none) and {shortfall}, so it cannot be shown to be at {floor} or later. "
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
        return UpgradeTargetRefusal(f"Invalid project metadata version: {_display_version(from_version)}", INVALID_PROJECT_VERSION)
    if floor_applies and current < Version(UPGRADE_FLOOR_VERSION):
        return UpgradeTargetRefusal(_below_floor_refusal(from_version), UPGRADE_FLOOR_REFUSED)
    if requested < current:
        return UpgradeTargetRefusal(f"Refusing to downgrade project metadata from {_display_version(from_version)} to {_display_version(target_version)}")
    return None


def project_schema_too_new(project_path: Path) -> int | None:
    """The project's ``schema_version`` when it is newer than this CLI supports, else ``None``.

    A missing or non-integer schema is not "too new": the schema-state checks own it.
    """
    from specify_cli.migration.schema_version import MAX_SUPPORTED_SCHEMA, get_project_schema_version

    schema = get_project_schema_version(project_path)
    return schema if isinstance(schema, int) and schema > MAX_SUPPORTED_SCHEMA else None


def upgrade_eligibility_refusal(project_path: Path, from_version: str, target_version: str) -> UpgradeTargetRefusal | None:
    """The one upgrade-eligibility verdict, in the order the real ``upgrade`` applies it.

    A project too new for this CLI is refused first (``PROJECT_TOO_NEW``; ``--yes``
    never bypasses it), then :func:`upgrade_target_refusal` decides the floor, the
    version parse and a downgrade. Both previews consume this verdict, so neither
    orders the refusals itself (#8152). The real run applies the same two legs in
    the same order but not through this function: its early check reads
    :func:`project_schema_too_new`, and :func:`validate_upgrade_target` runs later.
    """
    from specify_cli.migration.schema_version import MAX_SUPPORTED_SCHEMA

    schema = project_schema_too_new(project_path)
    if schema is not None:
        return UpgradeTargetRefusal(
            f"{PROJECT_TOO_NEW}: this project uses Spec Kitty project schema {schema}, but this CLI supports up to schema {MAX_SUPPORTED_SCHEMA}.",
            PROJECT_TOO_NEW,
        )
    return upgrade_target_refusal(from_version, target_version, project_path)


def validate_upgrade_target(from_version: str, target_version: str, project_path: Path | None = None) -> str | None:
    """The message of :func:`upgrade_target_refusal`, or ``None`` when the upgrade is allowed."""
    refusal = upgrade_target_refusal(from_version, target_version, project_path)
    return refusal.message if refusal is not None else None


def recorded_project_version(project_path: Path) -> str | None:
    """The Spec Kitty version ``.kittify/metadata.yaml`` records, or ``None`` when it records none.

    Reads ``spec_kitty.version`` alone and tolerates everything else in the file: the
    metadata loader raises on a sibling key of the wrong shape, and a project whose version
    is plainly recorded must not escape the floor because another key is malformed.
    ``None`` covers an absent or unparseable file and a file that names no version (no
    ``spec_kitty`` mapping, no ``version`` key, or a null, empty or ``unknown`` value). Such
    a project is judged by its migration ledger (:func:`unrecorded_version_shortfall`);
    reading it never fails a command that only reports. Any other value is a recorded version and is returned as
    text, whether or not it parses: YAML reads an unquoted ``4.0`` as a number.
    """
    try:
        data = yaml.safe_load((project_path / KITTIFY_DIR / "metadata.yaml").read_text(encoding="utf-8-sig"))
    except METADATA_READ_ERRORS:
        return None
    block = data.get("spec_kitty") if isinstance(data, dict) else None
    version = block.get("version") if isinstance(block, dict) else None
    if version is None:
        return None
    text = str(version).strip()
    return text if text and text != "unknown" else None


@dataclass(frozen=True)
class RecordedVersionShortfall:
    """What keeps a project from being shown at the upgrade floor.

    *recorded* is the version as the project records it (untrusted text), or ``None`` when
    it records none. *parseable* is ``False`` when it is not a PEP 440 version: it then
    proves nothing about the floor. For a project that records no version, *ledger_shortfall*
    says why its migration ledger does not show the floor either
    (:func:`unrecorded_version_shortfall`) and *parseable* is ``False``.
    """

    recorded: str | None
    parseable: bool
    ledger_shortfall: str | None = None

    @property
    def display(self) -> str:
        """*recorded* bounded and free of terminal control characters, for a message."""
        return _display_version(self.recorded) if self.recorded is not None else ""


def recorded_version_shortfall(project_path: Path, cli_version: str) -> RecordedVersionShortfall | None:
    """Why the project's version keeps a CLI at *cli_version* from changing it, or ``None``.

    The one rule for every command but ``upgrade`` (the compat planner, ``migrate`` and
    ``init``). It fails closed on a recorded version: one below the floor is a shortfall,
    and so is one that does not parse, which ``spec-kitty upgrade`` refuses too
    (:func:`upgrade_target_refusal`). A project that records no version
    (:func:`recorded_project_version`) while it has a ``.kittify/metadata.yaml`` is judged as
    ``upgrade`` judges it, by its migration ledger (:func:`unrecorded_version_shortfall`,
    #8216). A ``.kittify/`` with no metadata file is not judged here: it is the
    not-initialized state (the gate's ``UNINITIALIZED``, ``init``'s FR-007
    back-up-then-proceed case), and the root walk these callers use also reaches the
    user-global runtime home ``~/.kittify`` that way. As in
    :func:`upgrade_target_refusal`, a build that reports a version below the floor is not a
    release the floor governs.
    """
    floor = Version(UPGRADE_FLOOR_VERSION)
    try:
        if Version(cli_version) < floor:
            return None
    except InvalidVersion:
        return None
    recorded = recorded_project_version(project_path)
    if recorded is None:
        if not (project_path / KITTIFY_DIR / "metadata.yaml").is_file():
            return None
        reason = unrecorded_version_shortfall(project_path)
        return RecordedVersionShortfall(None, parseable=False, ledger_shortfall=reason) if reason is not None else None
    try:
        below = Version(recorded) < floor
    except InvalidVersion:
        return RecordedVersionShortfall(recorded, parseable=False)
    return RecordedVersionShortfall(recorded, parseable=True) if below else None


__all__ = [
    "INVALID_PROJECT_VERSION",
    "PROJECT_TOO_NEW",
    "UPGRADE_FLOOR_REFUSED",
    "UPGRADE_FLOOR_VERSION",
    "UpgradeTargetRefusal",
    "project_schema_too_new",
    "recorded_project_version",
    "recorded_version_shortfall",
    "upgrade_eligibility_refusal",
    "upgrade_target_refusal",
    "validate_upgrade_target",
]
