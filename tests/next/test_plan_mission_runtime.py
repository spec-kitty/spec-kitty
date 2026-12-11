"""
Tests for the plan mission's runtime definition (Feature 041).

They read the built-in plan mission's ``mission-runtime.yaml`` and check its
step chain, and that the software-dev and research definitions stay intact.
The runtime behaviour itself is covered by ``test_plan_composition_cli.py``.
"""

import pytest
from pathlib import Path

pytestmark = pytest.mark.fast


class TestPlanMissionRegressions:
    """Regression tests ensuring no impacts to other missions."""

    def test_plan_mission_isolated_from_software_dev(self):
        """Verify plan mission doesn't interfere with software-dev."""
        import yaml

        # Verify software-dev mission exists and is intact
        sd_runtime = Path("packs/built-in/missions/software-dev/mission-runtime.yaml")
        assert sd_runtime.exists(), "software-dev mission-runtime.yaml must exist"

        # Load and parse
        data = yaml.safe_load(sd_runtime.read_text())
        assert "mission" in data, "software-dev must have 'mission' key at top level"
        assert data["mission"]["key"] == "software-dev", "Mission key must be software-dev"

        # Verify steps exist (software-dev has steps at top level)
        assert "steps" in data, "software-dev must have steps at top level"
        steps = data["steps"]
        assert len(steps) > 0, "software-dev must have at least one step"
        step_ids = [step["id"] for step in steps]
        assert "tasks" in step_ids, "software-dev must expose the single public tasks step"
        assert "tasks_outline" not in step_ids, "legacy tasks_outline must stay internal to composition"
        assert "tasks_packages" not in step_ids, "legacy tasks_packages must stay internal to composition"
        assert "tasks_finalize" not in step_ids, "legacy tasks_finalize must stay internal to composition"

        # Software-dev content templates are canonical in doctrine.
        templates_dir = Path("packs/built-in/missions/software-dev/templates")
        assert templates_dir.exists(), "software-dev doctrine templates directory must exist"
        assert len(list(templates_dir.glob("*.md"))) > 0, "software-dev must have at least one template"

    def test_plan_mission_isolated_from_research(self):
        """Verify plan mission doesn't interfere with research."""
        import yaml

        # Verify research mission exists and is intact
        r_mission = Path("packs/built-in/missions/research/mission.yaml")
        assert r_mission.exists(), "research mission.yaml must exist"

        # Load and parse
        data = yaml.safe_load(r_mission.read_text())

        # The mission-DSL v1 blocks were removed from the built-in mission
        # catalogs (mission dead-port-disposition-01M1TZVN removed the
        # `states:`/`transitions:` blocks; its DRIFT-1 follow-up #3961 removed
        # the remaining `mission:`/`initial:`/`guards:`/`inputs:`/`outputs:`
        # residue). The research catalog now ships configuration only and is
        # verified via its stable content rather than the retired state machine.
        retired_dsl_keys = {"mission", "initial", "states", "transitions", "guards", "inputs", "outputs"}
        assert not (retired_dsl_keys & set(data)), (
            f"research mission.yaml must not carry retired mission-DSL v1 keys: "
            f"{sorted(retired_dsl_keys & set(data))}"
        )
        assert data.get("name"), "research must declare a mission name"
        assert data.get("commands"), "research must declare its commands"

        # Verify templates directory exists for research
        templates_dir = Path("packs/built-in/missions/research/templates")
        assert templates_dir.exists(), "research templates directory must exist"
        assert len(list(templates_dir.glob("*.md"))) > 0, "research must have at least one template"

    def test_mission_runtime_yaml_validation(self):
        """Verify mission-runtime.yaml is valid YAML and structure is correct."""
        import yaml

        # Load plan mission-runtime.yaml
        plan_runtime = Path("packs/built-in/missions/plan/mission-runtime.yaml")
        assert plan_runtime.exists(), "plan mission-runtime.yaml must exist"

        content = plan_runtime.read_text()
        mission = yaml.safe_load(content)

        # Verify top-level structure
        assert "mission" in mission, "Must have 'mission' key"

        # Verify mission fields
        mission_obj = mission["mission"]
        assert mission_obj["key"] == "plan", "Mission key must be 'plan'"
        assert "title" in mission_obj, "Mission must have title"
        assert "description" in mission_obj, "Mission must have description"

        # Verify steps structure
        assert "steps" in mission_obj, "Mission must have steps"
        steps = mission_obj["steps"]
        assert len(steps) == 4, "Plan mission must have exactly 4 steps"

        # Verify each step has required fields
        for i, step in enumerate(steps, 1):
            assert "id" in step, f"Step {i} must have id"
            assert "name" in step, f"Step {i} must have name"
            assert "description" in step, f"Step {i} must have description"
            assert "order" in step, f"Step {i} must have order"
            assert step["order"] == i, f"Step {i} order must be {i}"

        # Verify dependency chain
        assert steps[0].get("depends_on", []) == [], "First step must not depend on others"
        assert steps[1].get("depends_on") == ["specify"], "Research must depend on specify"
        assert steps[2].get("depends_on") == ["research"], "Plan must depend on research"
        assert steps[3].get("depends_on") == ["plan"], "Review must depend on plan"

        # Verify runtime configuration
        assert "runtime" in mission_obj, "Mission must have runtime config"
        runtime = mission_obj["runtime"]
        assert runtime["loop_type"] == "sequential", "Loop type must be sequential"
        assert runtime["step_transition"] == "manual", "Step transition must be manual"
        assert runtime["prompt_template_dir"] == "command-templates", "Prompt dir must be command-templates"
        assert runtime["terminal_step"] == "review", "Terminal step must be review"


class TestPlanMissionWorkflow:
    """Tests for plan mission workflow progression."""

    def test_step_transitions_valid(self):
        """Verify valid transitions between steps follow dependency chain."""
        import yaml


        # Load mission definition
        mission_yaml = Path("packs/built-in/missions/plan/mission-runtime.yaml")
        mission = yaml.safe_load(mission_yaml.read_text())
        steps = mission["mission"]["steps"]

        # Build a map of step_id -> step for quick lookup
        step_map = {step["id"]: step for step in steps}

        # Verify each step can transition to its dependents only
        step_ids = [s["id"] for s in steps]

        # Verify linear chain: each step depends only on the previous one
        for i, step_id in enumerate(step_ids):
            step = step_map[step_id]
            depends_on = step.get("depends_on", [])

            if i == 0:
                # First step has no dependencies
                assert depends_on == [], f"Step {step_id} should not depend on anything"
            else:
                # Each step depends only on the previous one
                expected_dep = step_ids[i - 1]
                assert depends_on == [expected_dep], \
                    f"Step {step_id} should depend only on {expected_dep}, got {depends_on}"

        # Verify no cycles (linear chain is acyclic by definition)
        assert len(step_ids) == len(set(step_ids)), "Step IDs must be unique"

        # Verify terminal step is correct
        assert mission["mission"]["runtime"]["terminal_step"] == "review", \
            "Terminal step must be review (last step)"
