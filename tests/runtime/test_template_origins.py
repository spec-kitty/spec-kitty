"""Where Core reads a template from: a project override or the Mission's recorded definition (no tiers).

Backs ``spec-kitty config --show-origin`` and the remaining resolver callers.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.runtime.resolver import ResolutionTier, resolve_template
from specify_cli.runtime.show_origin import collect_origins
from tests._support.mission_definition import record_mission_type

pytestmark = [pytest.mark.unit, pytest.mark.fast]


def _mission(project: Path) -> Path:
    mission_dir = project / "kitty-specs" / "m1"
    mission_dir.mkdir(parents=True)
    record_mission_type(mission_dir)
    return mission_dir


def test_the_recorded_definition_supplies_a_template_no_override_shadows(tmp_path: Path) -> None:
    mission_dir = _mission(tmp_path)

    result = resolve_template("plan-template.md", tmp_path, "software-dev", mission_dir=mission_dir)

    assert result.tier is ResolutionTier.RECORDED
    assert result.path == mission_dir / "mission-type" / "templates" / "plan-template.md"


def test_a_project_override_shadows_the_recorded_copy(tmp_path: Path) -> None:
    mission_dir = _mission(tmp_path)
    override = tmp_path / ".kittify" / "overrides" / "missions" / "software-dev" / "templates" / "plan-template.md"
    override.parent.mkdir(parents=True)
    override.write_text("# mine\n", encoding="utf-8")

    result = resolve_template("plan-template.md", tmp_path, "software-dev", mission_dir=mission_dir)

    assert (result.tier, result.path) == (ResolutionTier.OVERRIDE, override)


def test_no_package_or_global_tier_is_consulted(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="neither the project overrides"):
        resolve_template("spec-template.md", tmp_path, "software-dev")


def test_origins_name_each_source_and_say_plainly_when_there_is_none(tmp_path: Path) -> None:
    mission_dir = _mission(tmp_path)
    override = tmp_path / ".kittify" / "overrides" / "templates" / "spec-template.md"
    override.parent.mkdir(parents=True)
    override.write_text("# mine\n", encoding="utf-8")

    entries = {(entry.asset_type, entry.name): entry for entry in collect_origins(tmp_path, mission_dir=mission_dir, mission_type="software-dev")}

    assert entries[("template", "spec-template.md")].tier == "override"
    assert entries[("template", "plan-template.md")].tier == "recorded"
    none = entries[("command", "(none)")]
    assert none.resolved_path is None and "recorded definition of m1" in str(none.error)


def test_origins_without_a_mission_list_only_project_files(tmp_path: Path) -> None:
    entries = collect_origins(tmp_path)

    assert [(entry.asset_type, entry.name, entry.tier) for entry in entries] == [("template", "(none)", None), ("command", "(none)", None)]
    assert all("--mission" in str(entry.error) for entry in entries)
