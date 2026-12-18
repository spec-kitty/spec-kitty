"""Functional core for ``spec-kitty mission run``: start (or attach to) a Mission's run.

A Mission runs from the definition recorded in it at create
(``kitty-specs/<mission>/mission-type/``, FR-003). ``mission run <key> --mission
<slug>`` therefore starts the run of that recorded definition, after checking
that the Mission was created with ``<key>``. It discovers no custom-mission file
in any project, user or pack tier: those discovery tiers are gone, and a project
supplies a Mission Type in ``.kittify/mission-types/<id>/`` before ``agent mission
create`` records it.

The core never raises on operator-fixable errors and never exits; the Typer
wrapper in :mod:`specify_cli.cli.commands.mission_type` turns
:class:`RunCustomMissionResult` into a process exit code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kernel.mission_type_key import read_mission_type
from mission_runtime import MissionArtifactKind, placement_seam
from runtime.next import runtime_bridge
from runtime.next.mission_definition import MissionDefinitionError, frozen_definition
from specify_cli.mission_metadata import load_meta_or_empty

__all__ = ["RunCustomMissionResult", "run_custom_mission"]

#: ``get_or_start_run`` raised: an infrastructure failure, not an operator-fixable one.
_RUN_START_FAILED_CODE = "RUN_START_FAILED"
#: The Mission recorded a Mission Type other than the requested key (#4965).
_MISSION_TYPE_CONFLICT_CODE = "MISSION_TYPE_CONFLICT"
#: The Mission recorded no definition, or its recorded definition cannot be read.
_DEFINITION_NOT_FOUND_CODE = "MISSION_DEFINITION_NOT_FOUND"


@dataclass(frozen=True)
class RunCustomMissionResult:
    """Outcome of :func:`run_custom_mission`.

    Attributes:
        exit_code: 0 success, 1 infrastructure failure, 2 operator-fixable refusal.
        envelope: the JSON-serializable result (``result`` is ``success`` or ``error``).
    """

    exit_code: int
    envelope: dict[str, Any] = field(default_factory=dict)


def _refusal(code: str, message: str, details: dict[str, Any], exit_code: int = 2) -> RunCustomMissionResult:
    return RunCustomMissionResult(
        exit_code=exit_code,
        envelope={"result": "error", "error_code": code, "message": message, "details": details, "warnings": []},
    )


def run_custom_mission(mission_key: str, mission_slug: str, repo_root: Path) -> RunCustomMissionResult:
    """Start (or attach to) the run of ``mission_slug``'s recorded definition, which must be ``mission_key``."""
    feature_dir = placement_seam(repo_root, mission_slug).read_dir(MissionArtifactKind.PRIMARY_METADATA)
    details: dict[str, Any] = {"mission_key": mission_key, "mission_slug": mission_slug, "feature_dir": str(feature_dir)}

    existing = read_mission_type(load_meta_or_empty(feature_dir))
    if existing is not None and existing != mission_key:
        return _refusal(
            _MISSION_TYPE_CONFLICT_CODE,
            f"Mission {mission_slug!r} already has mission type {existing!r}; refusing to start a {mission_key!r} run on it. "
            f"Create a separate Mission of type {mission_key!r} with `spec-kitty agent mission create`.",
            {**details, "existing_mission_type": existing},
        )
    try:
        definition = frozen_definition(feature_dir)
    except MissionDefinitionError as exc:
        return _refusal(_DEFINITION_NOT_FOUND_CODE, f"Mission {mission_slug!r} has an unreadable recorded definition: {exc}", details)
    if definition is None:
        return _refusal(
            _DEFINITION_NOT_FOUND_CODE,
            f"Mission {mission_slug!r} records no mission-type definition; it cannot be run. "
            f"Supply {mission_key!r} in .kittify/mission-types/{mission_key}/ and create the Mission with `spec-kitty agent mission create`.",
            details,
        )
    if definition.id != mission_key:
        return _refusal(
            _MISSION_TYPE_CONFLICT_CODE,
            f"Mission {mission_slug!r} was created from {definition.id!r}, not {mission_key!r}.",
            {**details, "existing_mission_type": definition.id},
        )

    try:
        run_ref = runtime_bridge.get_or_start_run(mission_slug=mission_slug, repo_root=repo_root, mission_type=mission_key)
    except Exception as exc:  # noqa: BLE001 -- infrastructure boundary: reported as RUN_START_FAILED, exit 1
        return _refusal(_RUN_START_FAILED_CODE, str(exc), {"mission_key": mission_key, "mission_slug": mission_slug}, exit_code=1)

    mission_id = load_meta_or_empty(feature_dir).get("mission_id")
    return RunCustomMissionResult(
        exit_code=0,
        envelope={
            "result": "success",
            "mission_key": mission_key,
            "mission_slug": mission_slug,
            "mission_id": mission_id if isinstance(mission_id, str) and mission_id else None,
            "feature_dir": str(feature_dir),
            "run_dir": str(run_ref.run_dir),
            "warnings": [],
        },
    )
