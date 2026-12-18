"""Template resolution from the two sources Core reads: project-local files and the recorded definition.

A Mission runs from the definition recorded in it at create
(``kitty-specs/<mission>/mission-type/``, FR-003). Besides that copy, the only
templates Core reads are the project's own override files:

1. ``OVERRIDE`` -- ``.kittify/overrides/missions/<type>/<subdir>/<name>`` (mission-scoped),
   then ``.kittify/overrides/<subdir>/<name>``.
2. ``RECORDED`` -- ``<mission_dir>/mission-type/<subdir>/<name>``, only when the
   caller names the Mission.

There is no charter, org-pack, user-global or package tier: those sources no
longer exist (ADR-0007 I-2). WP07 adds closed-world reading on top of this.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from runtime.next.mission_definition import FROZEN_DEFINITION_DIRNAME
from specify_cli.core.paths import assert_safe_path_segment

__all__ = [
    "COMMAND_TEMPLATES_SUBDIR",
    "TEMPLATES_SUBDIR",
    "ResolutionResult",
    "ResolutionTier",
    "override_paths",
    "recorded_paths",
    "resolve_command",
    "resolve_template",
]

TEMPLATES_SUBDIR = "templates"
COMMAND_TEMPLATES_SUBDIR = "command-templates"
_OVERRIDES = Path(".kittify") / "overrides"


class ResolutionTier(Enum):
    """Where a template was found."""

    OVERRIDE = "override"
    RECORDED = "recorded"


@dataclass(frozen=True)
class ResolutionResult:
    """A resolved template: its path, the tier it came from and the Mission Type asked for."""

    path: Path
    tier: ResolutionTier
    mission: str | None


def _override_dirs(project_dir: Path, subdir: str, mission: str | None) -> list[Path]:
    dirs = []
    if mission:
        assert_safe_path_segment(mission)
        dirs.append(project_dir / _OVERRIDES / "missions" / mission / subdir)
    dirs.append(project_dir / _OVERRIDES / subdir)
    return dirs


def override_paths(project_dir: Path, subdir: str, mission: str | None = None) -> list[Path]:
    """Every project-local override file under ``subdir``, mission-scoped first."""
    found: list[Path] = []
    for directory in _override_dirs(project_dir, subdir, mission):
        if directory.is_dir():
            found.extend(sorted(path for path in directory.iterdir() if path.is_file()))
    return found


def recorded_paths(mission_dir: Path, subdir: str) -> list[Path]:
    """Every file under ``subdir`` of the Mission's recorded definition."""
    directory = mission_dir / FROZEN_DEFINITION_DIRNAME / subdir
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.rglob("*") if path.is_file())


def _resolve(name: str, subdir: str, project_dir: Path, mission: str | None, mission_dir: Path | None) -> ResolutionResult:
    for directory in _override_dirs(project_dir, subdir, mission):
        if (directory / name).is_file():
            return ResolutionResult(path=directory / name, tier=ResolutionTier.OVERRIDE, mission=mission)
    if mission_dir is not None:
        candidate = mission_dir / FROZEN_DEFINITION_DIRNAME / subdir / name
        if candidate.is_file():
            return ResolutionResult(path=candidate, tier=ResolutionTier.RECORDED, mission=mission)
    where = f"the project overrides or the recorded definition of {mission_dir.name}" if mission_dir else "the project overrides"
    raise FileNotFoundError(f"{subdir}/{name} is in neither {where} (project={project_dir})")


def resolve_template(name: str, project_dir: Path, mission: str | None = None, *, mission_dir: Path | None = None) -> ResolutionResult:
    """Resolve a template: a project override, else the Mission's recorded copy.

    Raises:
        FileNotFoundError: neither source has it.
    """
    return _resolve(name, TEMPLATES_SUBDIR, project_dir, mission, mission_dir)


def resolve_command(name: str, project_dir: Path, mission: str | None = None, *, mission_dir: Path | None = None) -> ResolutionResult:
    """Resolve a command template: a project override, else the Mission's recorded copy.

    Raises:
        FileNotFoundError: neither source has it.
    """
    return _resolve(name, COMMAND_TEMPLATES_SUBDIR, project_dir, mission, mission_dir)
