"""``mission run <key> --mission <slug>`` starts the run of the Mission's recorded definition, or refuses.

The custom-mission discovery tiers are gone (FR-003): the key must name the
definition recorded in the Mission at create.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from specify_cli.mission_loader import run_custom_mission
from tests._support.mission_definition import record_mission_type, write_definition

pytestmark = [pytest.mark.unit]


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    return repo


def _mission(repo: Path, slug: str, mission_type: str | None) -> Path:
    mission_dir = repo / "kitty-specs" / slug
    mission_dir.mkdir(parents=True)
    meta = {"mission_slug": slug} | ({"mission_type": mission_type} if mission_type else {})
    (mission_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return mission_dir


def test_a_mission_with_no_recorded_definition_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _mission(repo, "m1", "acme")

    result = run_custom_mission("acme", "m1", repo)

    assert result.exit_code == 2
    assert result.envelope["error_code"] == "MISSION_DEFINITION_NOT_FOUND"
    assert not (repo / ".kittify" / "runtime").exists(), "a refusal starts no run"


def test_a_key_other_than_the_recorded_type_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _mission(repo, "m1", "software-dev")

    result = run_custom_mission("acme", "m1", repo)

    assert (result.exit_code, result.envelope["error_code"]) == (2, "MISSION_TYPE_CONFLICT")
    assert result.envelope["details"]["existing_mission_type"] == "software-dev"


def test_a_key_other_than_the_recorded_definition_id_is_refused(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    mission_dir = _mission(repo, "m1", None)
    record_mission_type(mission_dir, "acme", source=write_definition(tmp_path / "acme", "acme", ("draft",)))

    result = run_custom_mission("other", "m1", repo)

    assert (result.exit_code, result.envelope["error_code"]) == (2, "MISSION_TYPE_CONFLICT")


def test_the_recorded_definition_starts_the_run(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    mission_dir = _mission(repo, "m1", "acme")
    record_mission_type(mission_dir, "acme", source=write_definition(tmp_path / "acme", "acme", ("draft", "review")))

    result = run_custom_mission("acme", "m1", repo)

    assert result.exit_code == 0, result.envelope
    assert result.envelope["result"] == "success"
    run_dir = Path(result.envelope["run_dir"])
    frozen = (run_dir / "mission_template_frozen.yaml").read_text(encoding="utf-8")
    assert "draft" in frozen and "review" in frozen
