"""The executor's input: reading a mission-type definition in the packs-contract layout.

What is verified is the contract the executor depends on: a readable definition
becomes an ordered set of steps with their prompts and declared artefacts, and a
definition the executor cannot run is refused with a named code rather than
partially read.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from runtime.next.mission_definition import (
    FROZEN_DEFINITION_DIRNAME,
    MissionDefinitionMalformedError,
    MissionDefinitionNotFoundError,
    MissionDefinitionReferenceError,
    MissionDefinitionSchemaUnsupportedError,
    freeze_definition,
    frozen_definition,
    load_mission_definition,
    present_patterns,
    render_step_prompt,
    supplied_definition,
)

pytestmark = pytest.mark.unit

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mission_definitions" / "checks"


@pytest.fixture
def checks(tmp_path: Path) -> Path:
    directory = tmp_path / "checks"
    shutil.copytree(FIXTURE, directory)
    return directory


def _edit(directory: Path, change) -> None:
    path = directory / "checks.mission-type.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def test_a_definition_becomes_ordered_steps_with_their_prompts(checks: Path) -> None:
    definition = load_mission_definition(checks)

    assert definition.id == "checks"
    assert [step.id for step in definition.steps] == ["specify", "plan", "tasks", "implement", "review", "accept"]
    assert "CHECKS-PROMPT-plan" in definition.step("plan").prompt
    assert definition.step("specify").guidelines.startswith("CHECKS-GUIDELINES-specify")
    assert definition.step("implement").role == "implementer"
    assert definition.requires_substantive_spec is True
    assert definition.spec_template() == checks.resolve() / "templates" / "spec-template.md"


def test_the_run_template_follows_the_declared_order(checks: Path) -> None:
    template = load_mission_definition(checks).to_template()

    assert template.mission.key == "checks"
    assert [(step.id, step.depends_on) for step in template.steps][:3] == [
        ("specify", []),
        ("plan", ["specify"]),
        ("tasks", ["plan"]),
    ]


def test_blocking_outputs_are_those_the_step_declares_blocking(checks: Path) -> None:
    definition = load_mission_definition(checks)

    assert definition.blocking_outputs("plan") == {"plan.md"}
    assert definition.blocking_outputs("tasks") == {"tasks.md", "tasks/WP*.md"}
    assert definition.blocking_outputs("implement") == frozenset()
    assert definition.blocking_outputs("no-such-step") == frozenset()


def test_presence_matches_literal_and_glob_patterns(tmp_path: Path) -> None:
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "WP01-a.md").write_text("x", encoding="utf-8")
    (tmp_path / "plan.md").mkdir()  # a directory is not the artefact

    assert present_patterns(frozenset({"tasks/WP*.md", "plan.md", "spec.md"}), tmp_path) == {"tasks/WP*.md"}


def test_the_rendered_prompt_names_the_definition_it_came_from(checks: Path) -> None:
    definition = load_mission_definition(checks)
    text = render_step_prompt(definition, definition.step("specify"))

    assert "CHECKS-PROMPT-specify" in text
    assert "CHECKS-GUIDELINES-specify" in text
    assert f"definition {definition.digest[:12]}" in text


def test_the_digest_follows_the_content_of_every_named_file(checks: Path) -> None:
    before = load_mission_definition(checks).digest
    (checks / "steps" / "review.prompt.md").write_text("changed\n", encoding="utf-8")

    assert load_mission_definition(checks).digest != before


def test_a_frozen_copy_reads_back_as_the_same_definition(checks: Path, tmp_path: Path) -> None:
    definition = load_mission_definition(checks)
    feature_dir = tmp_path / "kitty-specs" / "demo"

    written = freeze_definition(definition, feature_dir, {"source": "project", "location": ".kittify/mission-types/checks"})
    (checks / "steps" / "plan.prompt.md").write_text("the source moved on\n", encoding="utf-8")
    recorded = frozen_definition(feature_dir)

    assert all(path.is_relative_to(feature_dir / FROZEN_DEFINITION_DIRNAME) for path in written)
    assert recorded is not None
    assert recorded.digest == definition.digest
    assert "CHECKS-PROMPT-plan" in recorded.step("plan").prompt
    # Identity, content digest and where it came from are recorded with it.
    assert recorded.provenance == {"id": "checks", "sha256": definition.digest, "source": "project", "location": ".kittify/mission-types/checks"}


def test_a_mission_without_a_recorded_definition_has_none(tmp_path: Path) -> None:
    assert frozen_definition(tmp_path) is None


def test_a_project_supplies_a_definition_only_by_its_own_directory(checks: Path, tmp_path: Path) -> None:
    project = tmp_path / "project"
    assert supplied_definition(project, "checks") is None

    shutil.copytree(checks, project / ".kittify" / "mission-types" / "checks")
    assert supplied_definition(project, "checks").id == "checks"


def test_a_supplied_directory_that_defines_another_type_is_refused(checks: Path, tmp_path: Path) -> None:
    project = tmp_path / "project"
    shutil.copytree(checks, project / ".kittify" / "mission-types" / "other")

    with pytest.raises(MissionDefinitionMalformedError, match="defines 'checks', not 'other'"):
        supplied_definition(project, "other")


@pytest.mark.parametrize(
    ("change", "error", "message"),
    [
        (lambda d: d.update(schema_version="2.0"), MissionDefinitionSchemaUnsupportedError, "schema_version '2.0'"),
        (lambda d: d.update(id="other"), MissionDefinitionMalformedError, "does not match the file name"),
        (lambda d: d.update(steps=[]), MissionDefinitionMalformedError, "declares no steps"),
        (lambda d: d.update(steps="specify"), MissionDefinitionMalformedError, "'steps' must be a list"),
        (lambda d: d["steps"][0].pop("title"), MissionDefinitionMalformedError, "'title' must be a non-empty string"),
        (lambda d: d["steps"].append(dict(d["steps"][0])), MissionDefinitionMalformedError, "declared twice"),
        (
            lambda d: d["steps"][1]["expected_output_artifacts"][0].update(blocking="yes"),
            MissionDefinitionMalformedError,
            "'blocking' must be true or false",
        ),
        (lambda d: d["steps"][1].update(prompt_path="steps/missing.md"), MissionDefinitionReferenceError, "does not exist"),
        (lambda d: d["steps"][1].update(prompt_path="../outside.md"), MissionDefinitionReferenceError, "lies outside"),
        (
            lambda d: d["steps"][0]["expected_output_artifacts"][0].update(template_path="templates/none.md"),
            MissionDefinitionReferenceError,
            "does not exist",
        ),
    ],
)
def test_a_definition_the_executor_cannot_run_is_refused(checks: Path, change, error, message) -> None:
    (checks.parent / "outside.md").write_text("x", encoding="utf-8")
    _edit(checks, change)

    with pytest.raises(error, match=message) as caught:
        load_mission_definition(checks)
    assert caught.value.error_code.startswith("MISSION_DEFINITION_")


def test_a_directory_with_no_definition_is_not_found(tmp_path: Path) -> None:
    with pytest.raises(MissionDefinitionNotFoundError):
        load_mission_definition(tmp_path)


def test_two_definitions_in_one_directory_are_refused(checks: Path) -> None:
    shutil.copy2(checks / "checks.mission-type.yaml", checks / "other.mission-type.yaml")

    with pytest.raises(MissionDefinitionMalformedError, match="more than one definition"):
        load_mission_definition(checks)


def test_unreadable_yaml_is_refused(checks: Path) -> None:
    (checks / "checks.mission-type.yaml").write_text("steps: [unclosed\n", encoding="utf-8")

    with pytest.raises(MissionDefinitionMalformedError, match="cannot be read"):
        load_mission_definition(checks)
