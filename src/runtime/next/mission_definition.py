"""The executor's input: a Mission Type definition as Core requires it.

Core does not own Mission Type definitions (they are authored material, Open
Packs' to author and Charter's to offer and establish). Core owns what its
executor *requires* of a definition it is asked to run: an ordered set of steps,
what each expects and produces, who performs it, and the text the performer
receives. :class:`MissionDefinition` states that requirement.

The authored form is the packs contract's mission-type layout, one directory::

    <id>.mission-type.yaml
    steps/<step>.prompt.md, steps/<step>.guidelines.md
    templates/...

:func:`load_mission_definition` reads exactly one such directory. It does no
discovery, no layering, no selection and no activation: what it is given is what
runs. Anything it cannot execute is refused with a named
:class:`MissionDefinitionError` code rather than skipped.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from kernel.mission_runtime_shape import step_ids_declare_wp_iteration

from runtime.next._internal_runtime.schema import (
    MissionMeta,
    MissionRuntimeError,
    MissionTemplate,
    PromptStep,
)

DEFINITION_SUFFIX = ".mission-type.yaml"
SUPPORTED_SCHEMA_MAJOR = "1"
#: Where a project supplies a definition explicitly: ``.kittify/mission-types/<id>/``.
SUPPLIED_DEFINITIONS_DIR = Path(".kittify") / "mission-types"
#: The copy a Mission runs from, frozen into its directory at create.
FROZEN_DEFINITION_DIRNAME = "mission-type"


class MissionDefinitionError(MissionRuntimeError):
    """A mission-type definition the executor cannot run."""

    error_code = "MISSION_DEFINITION_INVALID"


class MissionDefinitionNotFoundError(MissionDefinitionError):
    error_code = "MISSION_DEFINITION_NOT_FOUND"


class MissionDefinitionMalformedError(MissionDefinitionError):
    error_code = "MISSION_DEFINITION_MALFORMED"


class MissionDefinitionSchemaUnsupportedError(MissionDefinitionError):
    error_code = "MISSION_DEFINITION_SCHEMA_UNSUPPORTED"


class MissionDefinitionReferenceError(MissionDefinitionError):
    """A file the definition names is absent or lies outside its directory."""

    error_code = "MISSION_DEFINITION_REFERENCE_INVALID"


@dataclass(frozen=True)
class ExpectedArtifact:
    artifact_key: str
    path_pattern: str
    blocking: bool = False
    artifact_class: str | None = None
    template_path: str | None = None


@dataclass(frozen=True)
class DefinitionStep:
    id: str
    title: str
    description: str
    prompt: str
    role: str | None = None
    guidelines: str | None = None
    expected_inputs: tuple[ExpectedArtifact, ...] = ()
    expected_outputs: tuple[ExpectedArtifact, ...] = ()
    #: Authored substeps, kept as written. The executor does not interpret them.
    substeps: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class MissionDefinition:
    id: str
    title: str
    description: str
    schema_version: str
    steps: tuple[DefinitionStep, ...]
    on_demand_steps: tuple[DefinitionStep, ...] = ()
    content: str = ""
    requires_substantive_spec: bool = False
    path_conventions: Mapping[str, str] = field(default_factory=dict)
    expected_outputs: tuple[ExpectedArtifact, ...] = ()
    #: The directory read, the files the definition names (relative, sorted),
    #: and the sha256 over them.
    root: Path | None = None
    files: tuple[str, ...] = ()
    digest: str = ""

    def step(self, step_id: str) -> DefinitionStep | None:
        for candidate in (*self.steps, *self.on_demand_steps):
            if candidate.id == step_id:
                return candidate
        return None

    def artifact_patterns(self) -> frozenset[str]:
        """Every path pattern the definition expects, mission-level and per step."""
        patterns = {artifact.path_pattern for artifact in self.expected_outputs}
        for step in (*self.steps, *self.on_demand_steps):
            patterns.update(artifact.path_pattern for artifact in (*step.expected_inputs, *step.expected_outputs))
        return frozenset(patterns)

    def code_producing(self) -> bool:
        """True when the definition declares the steps that iterate work packages (research R-10)."""
        return step_ids_declare_wp_iteration(step.id for step in (*self.steps, *self.on_demand_steps))

    def artifact_name(self, artifact_key: str) -> str | None:
        """The path pattern the definition declares for ``artifact_key``, if it declares one."""
        declared = [*self.expected_outputs]
        for step in (*self.steps, *self.on_demand_steps):
            declared.extend((*step.expected_inputs, *step.expected_outputs))
        return next((artifact.path_pattern for artifact in declared if artifact.artifact_key == artifact_key), None)

    def blocking_outputs(self, step_id: str) -> frozenset[str]:
        """The path patterns ``step_id`` must have produced before the Mission moves on."""
        step = self.step(step_id)
        if step is None:
            return frozenset()
        return frozenset(artifact.path_pattern for artifact in step.expected_outputs if artifact.blocking)

    def output_template(self, path_pattern: str) -> Path | None:
        """The template the definition names for the output ``path_pattern``, if it names one."""
        for step in self.steps:
            for artifact in step.expected_outputs:
                if artifact.path_pattern == path_pattern and artifact.template_path and self.root is not None:
                    return self.root / artifact.template_path
        return None

    def spec_template(self) -> Path | None:
        """The template the definition names for ``spec.md``, if it names one."""
        return self.output_template("spec.md")

    def to_template(self) -> MissionTemplate:
        """Project onto the engine's run template: the ordered steps, each after the last."""
        steps: list[PromptStep] = []
        previous: str | None = None
        for step in self.steps:
            steps.append(
                PromptStep(
                    id=step.id,
                    title=step.title,
                    description=step.description,
                    prompt=step.prompt,
                    depends_on=[previous] if previous else [],
                )
            )
            previous = step.id
        return MissionTemplate(
            mission=MissionMeta(
                key=self.id,
                name=self.title,
                version=self.schema_version,
                description=self.description,
            ),
            steps=steps,
        )


def definition_file(directory: Path) -> Path:
    """The single ``*.mission-type.yaml`` of ``directory``; refuses none or several."""
    if not directory.is_dir():
        raise MissionDefinitionNotFoundError(f"No mission-type directory at {directory}")
    found = sorted(directory.glob(f"*{DEFINITION_SUFFIX}"))
    if not found:
        raise MissionDefinitionNotFoundError(f"{directory} holds no *{DEFINITION_SUFFIX} file")
    if len(found) > 1:
        names = ", ".join(path.name for path in found)
        raise MissionDefinitionMalformedError(f"{directory} holds more than one definition: {names}")
    return found[0]


def load_mission_definition(directory: Path) -> MissionDefinition:
    """Read and validate the one mission-type definition in ``directory``."""
    root = directory.resolve()
    path = definition_file(root)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise MissionDefinitionMalformedError(f"{path} cannot be read: {exc}") from exc
    reader = _Reader(root, path)
    return reader.definition(reader.mapping(raw, "the definition"))


class _Reader:
    def __init__(self, root: Path, path: Path) -> None:
        self.root = root
        self.path = path
        self.named: set[Path] = {path}

    def fail(self, where: str, problem: str) -> MissionDefinitionMalformedError:
        return MissionDefinitionMalformedError(f"{self.path.name}: {where}: {problem}")

    def mapping(self, value: object, where: str) -> Mapping[str, Any]:
        if not isinstance(value, Mapping):
            raise self.fail(where, "must be a mapping")
        return value

    def text(self, data: Mapping[str, Any], key: str, where: str, *, required: bool = True) -> str:
        value = data.get(key)
        if value is None and not required:
            return ""
        if not isinstance(value, str) or (required and not value.strip()):
            raise self.fail(where, f"'{key}' must be a non-empty string")
        return value

    def items(self, data: Mapping[str, Any], key: str, where: str) -> list[Mapping[str, Any]]:
        value = data.get(key, [])
        if not isinstance(value, list):
            raise self.fail(where, f"'{key}' must be a list")
        return [self.mapping(item, f"{where}, {key}[{index}]") for index, item in enumerate(value)]

    def boolean(self, data: Mapping[str, Any], key: str, where: str) -> bool:
        value = data.get(key, False)
        if not isinstance(value, bool):
            raise self.fail(where, f"'{key}' must be true or false")
        return value

    def file(self, relative: str, where: str) -> Path:
        candidate = (self.root / relative).resolve()
        if not candidate.is_relative_to(self.root):
            raise MissionDefinitionReferenceError(f"{self.path.name}: {where}: {relative!r} lies outside {self.root}")
        if not candidate.is_file():
            raise MissionDefinitionReferenceError(f"{self.path.name}: {where}: {relative!r} does not exist")
        self.named.add(candidate)
        return candidate

    def read(self, relative: str, where: str) -> str:
        return self.file(relative, where).read_text(encoding="utf-8")

    def artifacts(self, data: Mapping[str, Any], key: str, where: str) -> tuple[ExpectedArtifact, ...]:
        result: list[ExpectedArtifact] = []
        for index, item in enumerate(self.items(data, key, where)):
            at = f"{where}, {key}[{index}]"
            template = item.get("template_path")
            if template is not None:
                self.file(self.text(item, "template_path", at), at)
            result.append(
                ExpectedArtifact(
                    artifact_key=self.text(item, "artifact_key", at),
                    path_pattern=self.text(item, "path_pattern", at),
                    blocking=self.boolean(item, "blocking", at),
                    artifact_class=item.get("artifact_class"),
                    template_path=template,
                )
            )
        return tuple(result)

    def step(self, data: Mapping[str, Any], where: str) -> DefinitionStep:
        step_id = self.text(data, "id", where)
        at = f"step {step_id!r}"
        guidelines = data.get("guidelines_path")
        return DefinitionStep(
            id=step_id,
            title=self.text(data, "title", at),
            description=self.text(data, "description", at, required=False),
            prompt=self.read(self.text(data, "prompt_path", at), at),
            role=data.get("role"),
            guidelines=self.read(self.text(data, "guidelines_path", at), at) if guidelines is not None else None,
            expected_inputs=self.artifacts(data, "expected_input_artifacts", at),
            expected_outputs=self.artifacts(data, "expected_output_artifacts", at),
            substeps=tuple(self.items(data, "substeps", at)),
        )

    def definition(self, data: Mapping[str, Any]) -> MissionDefinition:
        schema = str(data.get("schema_version", ""))
        if schema.split(".")[0] != SUPPORTED_SCHEMA_MAJOR:
            raise MissionDefinitionSchemaUnsupportedError(
                f"{self.path.name}: schema_version {schema!r} is not supported (this Core reads {SUPPORTED_SCHEMA_MAJOR}.x)"
            )
        mission_id = self.text(data, "id", "the definition")
        if self.path.name != f"{mission_id}{DEFINITION_SUFFIX}":
            raise self.fail("the definition", f"id {mission_id!r} does not match the file name")
        steps = tuple(self.step(item, f"steps[{i}]") for i, item in enumerate(self.items(data, "steps", "the definition")))
        if not steps:
            raise self.fail("the definition", "declares no steps")
        on_demand = tuple(self.step(item, f"on_demand_steps[{i}]") for i, item in enumerate(self.items(data, "on_demand_steps", "the definition")))
        seen: set[str] = set()
        for step in (*steps, *on_demand):
            if step.id in seen:
                raise self.fail("the definition", f"step id {step.id!r} is declared twice")
            seen.add(step.id)
        conventions = self.mapping(data.get("path_conventions", {}), "path_conventions")
        return MissionDefinition(
            id=mission_id,
            title=self.text(data, "title", "the definition"),
            description=self.text(data, "description", "the definition", required=False),
            schema_version=schema,
            steps=steps,
            on_demand_steps=on_demand,
            content=self.text(data, "content", "the definition", required=False),
            requires_substantive_spec=self.boolean(data, "requires_substantive_spec", "the definition"),
            path_conventions={str(k): str(v) for k, v in conventions.items()},
            expected_outputs=self.artifacts(data, "expected_output_artifacts", "the definition"),
            root=self.root,
            files=tuple(sorted(named.relative_to(self.root).as_posix() for named in self.named)),
            digest=self._digest(),
        )

    def _digest(self) -> str:
        hasher = hashlib.sha256()  # noqa: TID251 - content identity of the files the definition names
        for named in sorted(self.named):
            hasher.update(named.relative_to(self.root).as_posix().encode("utf-8") + b"\0")
            hasher.update(named.read_bytes() + b"\0")
        return hasher.hexdigest()


def supplied_definition(project_root: Path, mission_type: str) -> MissionDefinition | None:
    """The definition the project supplies for ``mission_type``, or ``None`` when it supplies none.

    A directory that is present but cannot be run is refused, never treated as absent.
    """
    directory = project_root / SUPPLIED_DEFINITIONS_DIR / mission_type
    if not directory.exists():
        return None
    definition = load_mission_definition(directory)
    if definition.id != mission_type:
        raise MissionDefinitionMalformedError(f"{directory} defines {definition.id!r}, not {mission_type!r}")
    return definition


def freeze_definition(definition: MissionDefinition, feature_dir: Path) -> tuple[Path, ...]:
    """Copy the files ``definition`` names into ``feature_dir``; return the paths written."""
    if definition.root is None:
        raise MissionDefinitionError("A definition with no directory cannot be frozen")
    target = feature_dir / FROZEN_DEFINITION_DIRNAME
    written: list[Path] = []
    for relative in definition.files:
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes((definition.root / relative).read_bytes())
        written.append(destination)
    return tuple(written)


def frozen_paths(definition: MissionDefinition, feature_dir: Path) -> tuple[Path, ...]:
    """The paths :func:`freeze_definition` would write, without writing them."""
    return tuple(feature_dir / FROZEN_DEFINITION_DIRNAME / relative for relative in definition.files)


def frozen_definition(feature_dir: Path) -> MissionDefinition | None:
    """The definition a Mission was created with, or ``None`` for a Mission created without one."""
    directory = feature_dir / FROZEN_DEFINITION_DIRNAME
    if not directory.exists():
        return None
    return load_mission_definition(directory)


def present_patterns(patterns: frozenset[str], directory: Path) -> frozenset[str]:
    """The patterns of ``patterns`` that match at least one file under ``directory``."""
    return frozenset(pattern for pattern in patterns if any(match.is_file() for match in directory.glob(pattern)))


def render_step_prompt(definition: MissionDefinition, step: DefinitionStep) -> str:
    """The text a performer receives for ``step``, naming the definition it came from."""
    parts = [
        f"Mission type: {definition.title} ({definition.id}), definition {definition.digest[:12]}",
        f"Step: {step.title} ({step.id})",
    ]
    if step.description:
        parts.append(step.description)
    parts.append(step.prompt.strip())
    if step.guidelines:
        parts.append("## Guidelines\n\n" + step.guidelines.strip())
    return "\n\n".join(parts) + "\n"
