"""Expected-artifact manifests for dossier completeness, read from a Mission's recorded definition.

A Mission's expected artifacts are what the definition recorded in it at create
declares (``kitty-specs/<mission>/mission-type/``, FR-003): the mission-level
``expected_output_artifacts`` and each step's ``expected_output_artifacts``.
No manifest is looked up by Mission Type name, and no pack, org or package tier
is consulted. A Mission that recorded no definition has no manifest, and the
dossier reports its completeness as ``unknown``.

Projection of a definition onto the manifest shape:

- a blocking mission-level output is ``required_always``; a non-blocking one is
  ``optional_always``;
- a blocking step output is ``required_by_step[<step id>]``; a non-blocking step
  output is ``optional_always``;
- an artifact without a declared ``artifact_class`` is an ``output``.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum, StrEnum
from pathlib import Path
from typing import Any

from runtime.next.mission_definition import ExpectedArtifact, MissionDefinition, frozen_definition

__all__ = [
    "ArtifactClassEnum",
    "ExpectedArtifactManifest",
    "ExpectedArtifactSpec",
    "ManifestRegistry",
    "manifest_from_definition",
]


class ArtifactClassEnum(StrEnum):
    """The six artifact classes a dossier sorts artifacts into."""

    INPUT = "input"
    WORKFLOW = "workflow"
    OUTPUT = "output"
    EVIDENCE = "evidence"
    POLICY = "policy"
    RUNTIME = "runtime"


@dataclass(frozen=True)
class ExpectedArtifactSpec:
    """One artifact a Mission's definition expects."""

    artifact_key: str
    artifact_class: ArtifactClassEnum
    path_pattern: str
    blocking: bool = False


@dataclass(frozen=True)
class ExpectedArtifactManifest:
    """The expected artifacts of one Mission, grouped for step-aware completeness checks."""

    mission_type: str
    required_always: list[ExpectedArtifactSpec] = field(default_factory=list)
    required_by_step: dict[str, list[ExpectedArtifactSpec]] = field(default_factory=dict)
    optional_always: list[ExpectedArtifactSpec] = field(default_factory=list)

    def model_dump(self) -> dict[str, Any]:
        """A plain-data copy (the dossier stores it as JSON)."""
        data = asdict(self)
        return _plain(data)


def _plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _artifact_class(raw: str | None) -> ArtifactClassEnum:
    try:
        return ArtifactClassEnum(raw) if raw else ArtifactClassEnum.OUTPUT
    except ValueError:
        return ArtifactClassEnum.OUTPUT


def _spec(artifact: ExpectedArtifact) -> ExpectedArtifactSpec:
    return ExpectedArtifactSpec(
        artifact_key=artifact.artifact_key,
        artifact_class=_artifact_class(artifact.artifact_class),
        path_pattern=artifact.path_pattern,
        blocking=artifact.blocking,
    )


def manifest_from_definition(definition: MissionDefinition) -> ExpectedArtifactManifest:
    """Project a recorded definition's expected outputs onto the manifest shape (see the module docstring)."""
    required_always: list[ExpectedArtifactSpec] = []
    optional_always: list[ExpectedArtifactSpec] = []
    required_by_step: dict[str, list[ExpectedArtifactSpec]] = {}
    for artifact in definition.expected_outputs:
        (required_always if artifact.blocking else optional_always).append(_spec(artifact))
    for step in (*definition.steps, *definition.on_demand_steps):
        for artifact in step.expected_outputs:
            if artifact.blocking:
                required_by_step.setdefault(step.id, []).append(_spec(artifact))
            else:
                optional_always.append(_spec(artifact))
    return ExpectedArtifactManifest(
        mission_type=definition.id,
        required_always=required_always,
        required_by_step=required_by_step,
        optional_always=optional_always,
    )


class ManifestRegistry:
    """Load a Mission's manifest from its recorded definition, and query it step by step."""

    @staticmethod
    def load_manifest(feature_dir: Path) -> ExpectedArtifactManifest | None:
        """The manifest of the Mission at ``feature_dir``, or ``None`` when it recorded no definition.

        Raises:
            runtime.next.mission_definition.MissionDefinitionError: the recorded
                definition exists but cannot be read.
        """
        definition = frozen_definition(feature_dir)
        return manifest_from_definition(definition) if definition is not None else None

    @staticmethod
    def get_required_artifacts(manifest: ExpectedArtifactManifest, step_id: str) -> list[ExpectedArtifactSpec]:
        """``required_always`` plus ``required_by_step[step_id]`` (empty for an unknown step)."""
        return manifest.required_always + manifest.required_by_step.get(step_id, [])

    @staticmethod
    def get_blocking_artifacts(specs: list[ExpectedArtifactSpec]) -> list[ExpectedArtifactSpec]:
        """The blocking specs of ``specs``."""
        return [spec for spec in specs if spec.blocking]

    @staticmethod
    def get_optional_artifacts(manifest: ExpectedArtifactManifest) -> list[ExpectedArtifactSpec]:
        """The optional specs of ``manifest``."""
        return manifest.optional_always
