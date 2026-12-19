"""Acceptance tells an unreadable recorded definition apart from an absent one.

A Mission that recorded no definition is accepted with a notice that path
conventions were not checked. A Mission whose recorded definition cannot be
read is refused with the runtime's own code, never reported as unrecorded
(ADR-0007 D-1a: no silent fallback).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from runtime.next.mission_definition import FROZEN_DEFINITION_DIRNAME, MissionDefinitionError
from specify_cli.acceptance import AcceptanceError, _recorded_mission_or_refuse
from specify_cli.acceptance.recorded_conventions import recorded_mission
from tests._support.mission_definition import record_mission_type

pytestmark = [pytest.mark.unit, pytest.mark.fast]


def _mission_dir(tmp_path: Path) -> Path:
    mission_dir = tmp_path / "kitty-specs" / "accept-me"
    mission_dir.mkdir(parents=True)
    return mission_dir


def _break_recorded_definition(mission_dir: Path) -> None:
    definition = mission_dir / FROZEN_DEFINITION_DIRNAME / "software-dev.mission-type.yaml"
    assert definition.is_file(), "fixture setup: the recorded definition file was not written"
    definition.write_text("id: [unterminated\n", encoding="utf-8")


def test_recorded_definition_is_read(tmp_path: Path) -> None:
    """Positive control: the recorded definition is what acceptance reads."""
    mission_dir = _mission_dir(tmp_path)
    record_mission_type(mission_dir, "software-dev")

    mission = _recorded_mission_or_refuse(mission_dir)

    assert mission is not None
    assert mission.domain == "software-dev"


def test_no_recorded_definition_reads_as_none(tmp_path: Path) -> None:
    """An unrecorded Mission is absent, which acceptance reports with a notice."""
    assert _recorded_mission_or_refuse(_mission_dir(tmp_path)) is None


def test_unreadable_recorded_definition_refuses_with_the_runtime_code(tmp_path: Path) -> None:
    mission_dir = _mission_dir(tmp_path)
    record_mission_type(mission_dir, "software-dev")
    _break_recorded_definition(mission_dir)

    with pytest.raises(MissionDefinitionError) as runtime_refusal:
        recorded_mission(mission_dir)
    with pytest.raises(AcceptanceError) as refusal:
        _recorded_mission_or_refuse(mission_dir)

    message = str(refusal.value)
    assert message.startswith(f"{runtime_refusal.value.error_code}:")
    assert runtime_refusal.value.error_code.startswith("MISSION_DEFINITION_")
    assert "recorded no mission-type definition" not in message
