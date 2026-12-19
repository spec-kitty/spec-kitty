"""What acceptance reads from a Mission's recorded definition: path conventions and artifacts.

Acceptance used to load the Mission Type's ``mission.yaml`` by name. A Mission
now carries the definition recorded in it at create
(``kitty-specs/<mission>/mission-type/``, FR-003), so its path conventions and
declared artifacts come from there:

- ``config.paths`` is the definition's ``path_conventions``;
- ``config.artifacts.required`` / ``optional`` are the path patterns of its
  blocking / non-blocking mission-level ``expected_output_artifacts``;
- ``domain`` is the definition id (the research-deliverables prefix keys on it).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from runtime.next.mission_definition import MissionDefinition, frozen_definition

__all__ = ["RecordedMission", "recorded_mission"]


@dataclass(frozen=True)
class RecordedArtifacts:
    """The mission-level artifacts a recorded definition declares."""

    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()


@dataclass(frozen=True)
class RecordedConfig:
    """The recorded definition's path conventions and declared artifacts."""

    paths: dict[str, str] = field(default_factory=dict)
    artifacts: RecordedArtifacts = field(default_factory=RecordedArtifacts)


@dataclass(frozen=True)
class RecordedMission:
    """The parts of a Mission's recorded definition the acceptance checks read."""

    name: str
    domain: str
    config: RecordedConfig

    def get_optional_artifacts(self) -> list[str]:
        """The optional artifacts the definition declares."""
        return list(self.config.artifacts.optional)


def _from_definition(definition: MissionDefinition) -> RecordedMission:
    outputs = definition.expected_outputs
    return RecordedMission(
        name=definition.id,
        domain=definition.id,
        config=RecordedConfig(
            paths=dict(definition.path_conventions),
            artifacts=RecordedArtifacts(
                required=tuple(artifact.path_pattern for artifact in outputs if artifact.blocking),
                optional=tuple(artifact.path_pattern for artifact in outputs if not artifact.blocking),
            ),
        ),
    )


def recorded_mission(planning_dir: Path) -> RecordedMission | None:
    """The Mission's recorded definition as acceptance reads it, or ``None`` when it recorded none.

    A recorded definition that cannot be read is not an absent one: the
    runtime's :class:`~runtime.next.mission_definition.MissionDefinitionError`
    propagates (with its ``error_code``), and the acceptance caller refuses on
    it rather than skipping the path-convention check as if nothing were
    recorded.
    """
    definition = frozen_definition(planning_dir)
    return _from_definition(definition) if definition is not None else None
