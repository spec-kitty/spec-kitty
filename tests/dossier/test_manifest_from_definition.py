"""A Mission's dossier manifest is what its recorded definition declares (FR-003)."""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.dossier.indexer import Indexer
from specify_cli.dossier.manifest import ManifestRegistry
from tests._support.mission_definition import record_mission_type

pytestmark = [pytest.mark.unit, pytest.mark.fast]


def test_a_mission_without_a_recorded_definition_has_no_manifest(tmp_path: Path) -> None:
    assert ManifestRegistry.load_manifest(tmp_path) is None
    dossier = Indexer(ManifestRegistry()).index_feature(tmp_path, "software-dev")
    assert dossier.manifest is None


def test_blocking_step_outputs_are_required_at_their_step(tmp_path: Path) -> None:
    record_mission_type(tmp_path)

    manifest = ManifestRegistry.load_manifest(tmp_path)

    assert manifest is not None and manifest.mission_type == "software-dev"
    assert "spec.md" in {spec.path_pattern for spec in manifest.required_by_step.get("specify", [])}


def test_a_missing_required_artifact_is_reported_at_its_step(tmp_path: Path) -> None:
    record_mission_type(tmp_path)

    dossier = Indexer(ManifestRegistry()).index_feature(tmp_path, "software-dev", step_id="specify")

    missing = {a.relative_path for a in dossier.artifacts if not a.is_present}
    assert "spec.md" in missing
