"""Supply a test project with Mission Type definitions, explicitly (FR-003, T008).

Core defines no Mission Type: a project runs a Mission only from a definition it
supplies in ``.kittify/mission-types/<id>/`` (or that its provider supplies), and
the Mission records that definition at create. Shared test fixtures that create
Missions therefore place definitions first, the way an operator would.

The definitions are a pinned copy of Open Packs' ``packs/foundation/missions``
(research R-07): the revision is :data:`OPEN_PACKS_SHA`, committed under
``tests/_support/fixtures/open_packs/<sha>/missions/``. Pinning is a test-fixture
fact, not a Core runtime pin: Core fetches nothing.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterable
from pathlib import Path

#: The Open Packs revision the vendored definitions were copied from.
OPEN_PACKS_SHA = "138e91730d117bc327e4c5480bdf7327c2125193"
#: The vendored definitions, one directory per Mission Type id.
PINNED_DEFINITIONS = Path(__file__).resolve().parent / "fixtures" / "open_packs" / OPEN_PACKS_SHA / "missions"
#: The Mission Types the pinned revision carries.
PINNED_MISSION_TYPES: tuple[str, ...] = ("software-dev", "research", "plan")
#: Where a project supplies its definitions (``runtime.next.mission_definition.SUPPLIED_DEFINITIONS_DIR``).
_SUPPLIED = Path(".kittify") / "mission-types"

__all__ = [
    "OPEN_PACKS_SHA",
    "PINNED_DEFINITIONS",
    "PINNED_MISSION_TYPES",
    "record_mission_type",
    "supply_mission_types",
    "write_definition",
]


def supply_mission_types(project: Path, mission_types: Iterable[str] = ("software-dev",)) -> tuple[Path, ...]:
    """Copy the pinned definitions of ``mission_types`` into ``project``'s supplied definitions.

    Idempotent: a definition already supplied is left as it is. Returns the
    supplied directories. An id the pinned revision does not carry is a test bug.
    """
    supplied: list[Path] = []
    for mission_type in mission_types:
        source = PINNED_DEFINITIONS / mission_type
        if not source.is_dir():
            raise ValueError(f"Open Packs {OPEN_PACKS_SHA[:12]} carries no {mission_type!r} definition")
        target = project / _SUPPLIED / mission_type
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, target)
        supplied.append(target)
    return tuple(supplied)


def write_definition(directory: Path, mission_type: str, step_ids: Iterable[str]) -> Path:
    """Write a minimal definition of ``mission_type`` whose steps run in ``step_ids`` order.

    Each step carries a one-line prompt and nothing else; returns ``directory``.
    """
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "steps").mkdir(exist_ok=True)
    lines = ["schema_version: '1.0'", f"id: {mission_type}", f"title: {mission_type}", "steps:"]
    for step_id in step_ids:
        (directory / "steps" / f"{step_id}.md").write_text(f"# {step_id}\n\nDo the {step_id} step.\n", encoding="utf-8")
        lines += [f"  - id: {step_id}", f"    title: {step_id}", f"    prompt_path: steps/{step_id}.md"]
    (directory / f"{mission_type}.mission-type.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return directory


def record_mission_type(feature_dir: Path, mission_type: str = "software-dev", *, source: Path | None = None) -> None:
    """Record a definition in ``feature_dir`` the way ``agent mission create`` does.

    ``source`` is a definition directory; by default the pinned copy of ``mission_type``.
    """
    from runtime.next.mission_definition import freeze_definition, load_mission_definition

    freeze_definition(load_mission_definition(source or PINNED_DEFINITIONS / mission_type), feature_dir)
