"""Unit tests for agent feature CLI commands."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from typer.testing import CliRunner


from tests._support.mission_definition import record_mission_type, supply_mission_types, write_definition
from specify_cli.cli.commands.agent.mission import CommitToBranchResult, app
from specify_cli.coordination.commit_router import CommitRouterResult
from specify_cli.core.checkout_identity import CheckoutIdentity

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]


runner = CliRunner()
_ULID_RE = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


def _sole_mission_identity(repo: Path) -> tuple[str, str]:
    """``(mission_id, mid8)`` of the one mission the create minted (the real mint).

    The mission directory is the only entry under ``kitty-specs/``; its ``meta.json``
    carries the ULID ``mission_id`` whose first 8 characters name the directory.
    """
    [feature_dir] = list((repo / "kitty-specs").iterdir())
    mission_id = str(json.loads((feature_dir / "meta.json").read_text(encoding="utf-8"))["mission_id"])
    assert _ULID_RE.match(mission_id), mission_id
    return mission_id, mission_id[:8]
SUBSTANTIVE_SPEC = """# Test Spec

## Functional Requirements

| ID | Requirement | Acceptance Criteria | Status |
| --- | --- | --- | --- |
| FR-001 | Setup-plan creates the implementation plan. | The configured template is copied into plan.md. | proposed |
"""
SUBSTANTIVE_PLAN_TEMPLATE = """# Implementation Plan Template

## Technical Context

**Language/Version**: Python 3.12
**Primary Dependencies**: Typer
"""


def _git_stdout(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _init_repo_on(repo: Path, branch: str) -> None:
    """A real repository with one empty commit, checked out on ``branch``."""
    subprocess.run(["git", "init", "-q", "-b", branch], cwd=repo, check=True)
    for key, value in (("user.email", "t@t"), ("user.name", "T"), ("commit.gpgsign", "false")):
        subprocess.run(["git", "config", key, value], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "init"], cwd=repo, check=True)


def _init_owned_checkout_pair(tmp_path: Path) -> tuple[Path, Path]:
    """Create a configured primary repository and real generic linked worktree."""
    primary = tmp_path / "primary"
    linked = tmp_path / "linked-checkout"
    (primary / ".kittify" / "templates").mkdir(parents=True)
    (primary / ".kittify" / "templates" / "spec-template.md").write_text(
        "# Spec Template\n",
        encoding="utf-8",
    )
    (primary / ".kittify" / "config.yaml").write_text(
        "mission_type_activations:\n  - software-dev\n",
        encoding="utf-8",
    )
    (primary / "kitty-specs").mkdir()
    (primary / "kitty-specs" / ".gitkeep").touch()
    supply_mission_types(primary)  # a Mission is created only from a supplied definition (FR-003)
    subprocess.run(
        ["git", "init", "--initial-branch=main"],
        cwd=primary,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Spec Kitty Tests"],
        cwd=primary,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "spec-kitty-tests@example.invalid"],
        cwd=primary,
        check=True,
    )
    subprocess.run(["git", "add", "."], cwd=primary, check=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial project"],
        cwd=primary,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "worktree", "add", "-b", "owned-mission", str(linked)],
        cwd=primary,
        check=True,
        capture_output=True,
    )
    return primary, linked


def _write_committed_substantive_spec(repo_root: Path, feature_dir: Path) -> None:
    """Create a committed spec.md that satisfies setup-plan's entry gate."""
    subprocess.run(
        ["git", "init", "--initial-branch=main"],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )
    spec_file = feature_dir / "spec.md"
    spec_file.write_text(SUBSTANTIVE_SPEC, encoding="utf-8")
    # Recorded: placement refuses a planning write for a Mission folder nothing records (#8176).
    meta = {"mission_slug": feature_dir.name, "mission_id": "01KXFXTR000000000000000000", "mission_type": "software-dev", "target_branch": "main"}
    meta["topology"] = "single_branch"
    (repo_root / ".kittify").mkdir(exist_ok=True)
    (repo_root / ".kittify" / "config.yaml").write_text("mission_type_activations:\n  - software-dev\n", encoding="utf-8")
    (feature_dir / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    subprocess.run(
        ["git", "add", str(feature_dir.relative_to(repo_root))],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Spec Kitty Tests",
            "-c",
            "user.email=spec-kitty-tests@example.invalid",
            "commit",
            "-m",
            "Add substantive spec",
        ],
        cwd=repo_root,
        check=True,
        capture_output=True,
    )


class TestBranchContextCommand:
    """Tests for branch-context command."""

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission.is_git_repo")
    @patch("specify_cli.cli.commands.agent.mission.get_current_branch")
    def test_branch_context_json_output(
        self,
        mock_branch: Mock,
        mock_is_git: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ) -> None:
        """Should resolve deterministic branch contract in JSON."""
        mock_locate.return_value = tmp_path
        mock_is_git.return_value = True
        mock_branch.return_value = "2.x"

        result = runner.invoke(
            app,
            ["branch-context", "--json", "--target-branch", "release/2.x"],
        )

        assert result.exit_code == 0
        output = json.loads(result.stdout)
        assert output["result"] == "success"
        assert output["repo_root"] == str(tmp_path.resolve())
        assert output["current_branch"] == "2.x"
        assert output["target_branch"] == "release/2.x"
        assert output["planning_base_branch"] == "release/2.x"
        assert output["merge_target_branch"] == "release/2.x"
        assert output["branch_matches_target"] is False
        assert output["target_branch_source"] == "cli_arg"

    @patch("specify_cli.cli.commands.agent.mission._resolve_primary_branch_for_recommendation")
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission.is_git_repo")
    @patch("specify_cli.cli.commands.agent.mission.get_current_branch")
    def test_branch_context_recommends_feature_branch_on_primary(
        self,
        mock_branch: Mock,
        mock_is_git: Mock,
        mock_locate: Mock,
        mock_primary: Mock,
        tmp_path: Path,
    ) -> None:
        """On the primary branch, recommend starting a feature branch (issue #765)."""
        mock_locate.return_value = tmp_path
        mock_is_git.return_value = True
        mock_branch.return_value = "main"
        mock_primary.return_value = "main"

        result = runner.invoke(app, ["branch-context", "--json"])

        assert result.exit_code == 0
        output = json.loads(result.stdout)
        assert output["primary_branch"] == "main"
        assert output["current_is_primary"] is True
        assert output["recommended_strategy"] == "feature-branch"
        assert "primary branch 'main'" in output["branch_recommendation_reason"]
        # Mirrored into the structured branch_context payload the prompt reads.
        assert output["branch_context"]["current_is_primary"] is True
        assert output["branch_context"]["recommended_strategy"] == "feature-branch"
        assert output["branch_context"]["primary_branch"] == "main"
        assert "reason" in output["branch_context"]

    @patch("specify_cli.cli.commands.agent.mission._resolve_primary_branch_for_recommendation")
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission.is_git_repo")
    @patch("specify_cli.cli.commands.agent.mission.get_current_branch")
    def test_branch_context_recommends_stay_off_primary(
        self,
        mock_branch: Mock,
        mock_is_git: Mock,
        mock_locate: Mock,
        mock_primary: Mock,
        tmp_path: Path,
    ) -> None:
        """Off the primary branch, no switch is recommended (issue #765)."""
        mock_locate.return_value = tmp_path
        mock_is_git.return_value = True
        mock_branch.return_value = "feat/checkout-upsell"
        mock_primary.return_value = "main"

        result = runner.invoke(app, ["branch-context", "--json"])

        assert result.exit_code == 0
        output = json.loads(result.stdout)
        assert output["primary_branch"] == "main"
        assert output["current_is_primary"] is False
        assert output["recommended_strategy"] == "stay"
        assert "feat/checkout-upsell" in output["branch_recommendation_reason"]

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_branch_context_uses_main_when_feature_branch_has_no_origin_head(
        self,
        mock_locate: Mock,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Do not treat a feature branch as primary just because origin/HEAD is absent."""
        mock_locate.return_value = tmp_path
        subprocess.run(
            ["git", "init", "--initial-branch=main"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        subprocess.run(["git", "config", "user.email", "spec-kitty-tests@example.invalid"], cwd=tmp_path, check=True)
        subprocess.run(["git", "config", "user.name", "Spec Kitty Tests"], cwd=tmp_path, check=True)
        (tmp_path / "README.md").write_text("init\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
        subprocess.run(["git", "commit", "-m", "Initial"], cwd=tmp_path, check=True, capture_output=True)
        subprocess.run(["git", "switch", "-c", "feat/checkout-upsell"], cwd=tmp_path, check=True, capture_output=True)

        # ``branch-context`` resolves branch identity from the invoking checkout
        # (``resolve_checkout_identity(Path.cwd(), ...)``), NOT from the mocked
        # ``locate_project_root`` (which re-anchors linked worktrees to the
        # primary checkout for shared metadata reads). The test must therefore
        # run *inside* the repo it built, or the command reads the ambient
        # checkout's branch instead of ``feat/checkout-upsell``.
        monkeypatch.chdir(tmp_path)

        result = runner.invoke(app, ["branch-context", "--json"])

        assert result.exit_code == 0, result.output
        output = json.loads(result.stdout)
        assert output["primary_branch"] == "main"
        assert output["current_branch"] == "feat/checkout-upsell"
        assert output["current_is_primary"] is False
        assert output["recommended_strategy"] == "stay"


class TestInjectBranchContractRecommendation:
    """The recommendation payload is opt-in (issue #765)."""

    def test_legacy_contract_unchanged_without_primary_branch(self) -> None:
        """Callers that omit primary_branch get the byte-identical legacy contract."""
        from specify_cli.cli.commands.agent.mission import _inject_branch_contract

        enriched = _inject_branch_contract(
            {"result": "success"},
            target_branch="main",
            current_branch="main",
        )

        # No #765 recommendation keys leak into the legacy payload.
        for key in (
            "primary_branch",
            "current_is_primary",
            "recommended_strategy",
            "branch_recommendation_reason",
        ):
            assert key not in enriched
        assert "primary_branch" not in enriched["branch_context"]
        assert "recommended_strategy" not in enriched["runtime_vars"]


class TestCreateFeatureCommand:
    """Tests for create command."""

    @pytest.fixture(autouse=True)
    def _cwd_outside_any_worktree(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """The worktree guard reads the real process cwd, and pytest may run from
        inside a lane worktree: start every create from ``tmp_path`` (no patch).
        Tests that exercise the guard ``chdir`` into a real worktree themselves."""
        monkeypatch.delenv("SPECIFY_REPO_ROOT", raising=False)
        monkeypatch.chdir(tmp_path)

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_creates_feature_with_json_output(
        self,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should create feature and output JSON format."""
        # Setup
        mock_locate.return_value = tmp_path
        _init_repo_on(tmp_path, "main")

        # Create necessary directories
        (tmp_path / ".kittify" / "templates").mkdir(parents=True)
        (tmp_path / ".kittify" / "templates" / "spec-template.md").write_text("# Spec Template")
        supply_mission_types(tmp_path)  # a Mission is created only from a supplied definition
        (tmp_path / "kitty-specs").mkdir(exist_ok=True)

        # Execute
        # The real repository, real preflight and real commit (on protected
        # ``main`` the scaffold commit is the disclosed bootstrap skip); the
        # identity is the real mint, read back from the output below.
        result = runner.invoke(app, ["create", "test-feature", "--json"])

        # Verify
        assert result.exit_code == 0, f"Command failed: {result.output}"
        output = json.loads(result.stdout)
        assert output["result"] == "success"
        mission_id, mid8 = _sole_mission_identity(tmp_path)
        assert output["mission_slug"] == f"test-feature-{mid8}"
        assert "feature_dir" in output
        # #7276/#7282 (ADR 2026-11-06-3): a default create mints the Mission topic
        # branch and checks it out in the write checkout; the target stays main.
        assert output["current_branch"] == f"kitty/mission-test-feature-{mid8}"
        assert output["mission_branch"] == f"kitty/mission-test-feature-{mid8}"
        assert output["topology"] == "single_branch"
        assert output["topology_source"] == "default"
        assert output["target_branch"] == "main"
        assert output["base_branch"] == "main"
        assert output["planning_base_branch"] == "main"
        assert output["merge_target_branch"] == "main"
        assert output["branch_matches_target"] is True
        assert "Completed changes must merge into main." in output["branch_strategy_summary"]
        assert output["TARGET_BRANCH"] == "main"
        assert output["BASE_BRANCH"] == "main"
        assert output["origin_binding"] == {
            "attempted": False,
            "succeeded": False,
            "error": None,
        }

        # Verify feature directory was created
        feature_dir = tmp_path / "kitty-specs" / f"test-feature-{mid8}"
        assert feature_dir.exists()
        assert (feature_dir / "spec.md").exists()

        # meta.json should exist for all missions (not only documentation)
        meta_path = feature_dir / "meta.json"
        assert meta_path.exists()
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert meta["mission_id"] == mission_id
        assert meta["mid8"] == mid8
        assert meta["mission_number"] is None
        assert meta["slug"] == f"test-feature-{mid8}"
        assert meta["mission_slug"] == f"test-feature-{mid8}"
        assert meta["mission_type"] == "software-dev"
        assert meta["target_branch"] == "main"
        assert meta["friendly_name"] == "test feature"
        assert meta["purpose_tldr"] == "test feature"
        assert meta["purpose_context"] == (
            "This mission advances test feature on main so stakeholders can "
            "track the work from mission creation onward."
        )

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_creates_feature_with_human_output(
        self,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should create feature and output human-readable format."""
        # Setup
        mock_locate.return_value = tmp_path
        _init_repo_on(tmp_path, "main")

        # Create necessary directories
        (tmp_path / ".kittify" / "templates").mkdir(parents=True)
        (tmp_path / ".kittify" / "templates" / "spec-template.md").write_text("# Spec Template")
        supply_mission_types(tmp_path)  # a Mission is created only from a supplied definition
        (tmp_path / "kitty-specs").mkdir(exist_ok=True)

        # Execute
        # The real repository, real preflight and real commit (on protected
        # ``main`` the scaffold commit is the disclosed bootstrap skip); the
        # identity is the real mint, read back from the output below.
        result = runner.invoke(app, ["create", "test-feature"])

        # Verify
        assert result.exit_code == 0, f"Command failed: {result.output}"
        _mission_id, mid8 = _sole_mission_identity(tmp_path)
        assert f"Mission created: test-feature-{mid8}" in result.stdout
        assert "Directory:" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_errors_when_project_root_not_found_json(
        self, mock_cli_locate: Mock,
    ):
        """Should return JSON error when project root not found."""
        # Setup: the CLI lookup returns None, and the core's real lookup finds
        # nothing either: the class fixture runs from a bare ``tmp_path``.
        mock_cli_locate.return_value = None

        # Execute
        result = runner.invoke(app, ["create", "test-feature", "--json"])

        # Verify
        assert result.exit_code == 1
        # Parse only the first line (JSON output)
        first_line = result.stdout.strip().split('\n')[0]
        output = json.loads(first_line)
        assert "error" in output
        assert "Could not locate project root" in output["error"]

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_errors_when_project_root_not_found_human(
        self, mock_cli_locate: Mock,
    ):
        """Should return human error when project root not found."""
        # Setup: the CLI lookup returns None, and the core's real lookup finds
        # nothing either: the class fixture runs from a bare ``tmp_path``.
        mock_cli_locate.return_value = None

        # Execute
        result = runner.invoke(app, ["create", "test-feature"])

        # Verify
        assert result.exit_code == 1
        assert "Error:" in result.stdout
        assert "Could not locate project root" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_blocks_create_feature_from_worktree_with_main_repo_hint(
        self,
        mock_locate: Mock,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Should print main repo hint when run from a real external linked worktree."""
        main_repo = tmp_path / "main-repo"
        main_repo.mkdir()
        for args in (
            ["init", "-q", "--initial-branch=main"],
            ["-c", "user.email=t@t", "-c", "user.name=T", "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", "init"],
            ["worktree", "add", "-q", "--detach", str(tmp_path / "external-worktree")],
        ):
            subprocess.run(["git", *args], cwd=main_repo, check=True)
        monkeypatch.chdir(tmp_path / "external-worktree")
        mock_locate.return_value = main_repo

        result = runner.invoke(app, ["create", "test-feature"])

        assert result.exit_code == 1
        assert "Cannot create missions from inside a worktree" in result.stdout
        assert "Run from the main repository instead:" in result.stdout
        assert "cd " in result.stdout
        assert "/main-repo" in result.stdout
        assert "spec-kitty agent mission create test-feature" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_blocks_create_feature_from_worktree_with_worktrees_fallback_hint(
        self,
        mock_locate: Mock,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Should fall back to .worktrees path slicing when main repo lookup fails."""
        lane_checkout = tmp_path / "main-repo" / ".worktrees" / "feature-001"
        lane_checkout.mkdir(parents=True)
        monkeypatch.chdir(lane_checkout)
        mock_locate.return_value = None

        result = runner.invoke(app, ["create", "test-feature"])

        assert result.exit_code == 1
        assert "Cannot create missions from inside a worktree" in result.stdout
        assert "Run from the main repository instead:" in result.stdout
        assert "cd " in result.stdout
        assert "/main-repo" in result.stdout
        assert "spec-kitty agent mission create test-feature" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_handles_git_errors(
        self, mock_locate: Mock, tmp_path: Path
    ):
        """Should handle errors when not in git repo or wrong branch."""
        # Setup: tmp_path is a real directory that is not a git repository
        mock_locate.return_value = tmp_path

        # Execute
        result = runner.invoke(app, ["create", "test-feature", "--json"])

        # Verify
        assert result.exit_code == 1
        # Parse only the first line (JSON output)
        first_line = result.stdout.strip().split('\n')[0]
        output = json.loads(first_line)
        assert "error" in output
        assert "git" in output["error"].lower()

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_allows_feature_creation_from_any_branch(
        self,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should allow feature creation on any branch (records it as target)."""
        # Setup: On non-main branch — should succeed (not block)
        mock_locate.return_value = tmp_path
        _init_repo_on(tmp_path, "develop")

        # Create necessary directories
        (tmp_path / ".kittify" / "templates").mkdir(parents=True)
        (tmp_path / ".kittify" / "templates" / "spec-template.md").write_text("# Spec Template")
        supply_mission_types(tmp_path)  # a Mission is created only from a supplied definition
        (tmp_path / "kitty-specs").mkdir(exist_ok=True)

        # Execute
        # The real repository, real preflight and real commit (on protected
        # ``main`` the scaffold commit is the disclosed bootstrap skip); the
        # identity is the real mint, read back from the output below.
        result = runner.invoke(app, ["create", "test-feature", "--json"])

        # Verify — should succeed, recording "develop" as target_branch
        assert result.exit_code == 0, f"Command failed: {result.output}"
        first_line = result.stdout.strip().split('\n')[0]
        output = json.loads(first_line)
        assert output["result"] == "success"

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_creates_feature_on_primary_branch(
        self,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should allow feature creation on the primary branch."""
        # Setup: On primary branch
        mock_locate.return_value = tmp_path
        _init_repo_on(tmp_path, "main")

        # Create necessary directories
        (tmp_path / ".kittify" / "templates").mkdir(parents=True)
        (tmp_path / ".kittify" / "templates" / "spec-template.md").write_text("# Spec Template")
        supply_mission_types(tmp_path)  # a Mission is created only from a supplied definition
        (tmp_path / "kitty-specs").mkdir(exist_ok=True)

        # Execute
        # The real repository, real preflight and real commit (on protected
        # ``main`` the scaffold commit is the disclosed bootstrap skip); the
        # identity is the real mint, read back from the output below.
        result = runner.invoke(app, ["create", "test-feature", "--json"])

        # Verify
        assert result.exit_code == 0, f"Command failed: {result.output}"
        first_line = result.stdout.strip().split('\n')[0]
        output = json.loads(first_line)
        assert output["result"] == "success"

    def test_owned_checkout_creates_mission_in_real_linked_worktree(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An explicit validated checkout owns mission scaffolding and commit routing.

        Runs from inside the real linked worktree with nothing patched: the
        scaffold commit must land on the checkout's own branch, never on the
        primary's ``main``, and the primary checkout stays clean.
        """
        primary, linked = _init_owned_checkout_pair(tmp_path)
        main_before = _git_stdout(primary, "rev-parse", "main")
        monkeypatch.chdir(linked)

        result = runner.invoke(
            app,
            [
                "create",
                "owned-feature",
                "--owned-checkout",
                str(linked),
                "--topology",
                "single_branch",
                "--json",
            ],
        )

        assert result.exit_code == 0, result.output
        payload = json.loads(result.stdout)
        mission_slug = payload["mission_slug"]
        mission_dir = linked / "kitty-specs" / mission_slug
        assert mission_slug.startswith("owned-feature-")
        assert payload["owned_checkout"] == str(linked.resolve())
        assert payload["canonical_repo_root"] == str(primary.resolve())
        assert Path(payload["feature_dir"]).resolve() == mission_dir.resolve()
        assert (mission_dir / "meta.json").is_file()
        assert not (primary / "kitty-specs" / mission_slug).exists()
        assert _git_stdout(primary, "status", "--short") == ""
        assert _git_stdout(primary, "rev-parse", "main") == main_before
        assert mission_slug in _git_stdout(linked, "log", "-1", "--format=%s", "owned-mission")
        assert f"kitty-specs/{mission_slug}/meta.json" in _git_stdout(
            linked, "show", "--name-only", "--format=", "owned-mission"
        ).splitlines()

    def test_owned_checkout_with_no_topology_flag_still_defaults_to_single_branch(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A real ``--owned-checkout`` create with no ``--topology`` resolves to ``single_branch``.

        ``linked`` has no ``origin`` remote, so ``resolve_primary_branch``
        falls back to the checkout's own current branch (``owned-mission``).
        Without the explicit owned-checkout short-circuit that fallback makes
        the current branch look primary and the create would mint ``coord``
        (ADR 2026-09-03-1), so this is pinned end to end at the CLI.
        """
        primary, linked = _init_owned_checkout_pair(tmp_path)
        monkeypatch.chdir(linked)

        result = runner.invoke(
            app,
            [
                "create",
                "owned-feature-default-topology",
                "--owned-checkout",
                str(linked),
                "--json",
            ],
        )

        assert result.exit_code == 0, result.output
        payload = json.loads(result.stdout)
        assert payload["topology"] == "single_branch", payload
        meta = json.loads(
            (linked / "kitty-specs" / payload["mission_slug"] / "meta.json").read_text(encoding="utf-8")
        )
        assert meta["topology"] == "single_branch", meta

    def test_owned_checkout_foreign_refusal_is_structured_json(
        self,
        tmp_path: Path,
    ) -> None:
        """A foreign explicit checkout fails before scaffolding with stable code."""
        primary, _linked = _init_owned_checkout_pair(tmp_path)
        foreign = tmp_path / "foreign"
        foreign.mkdir()
        subprocess.run(
            ["git", "init", "--initial-branch=foreign"],
            cwd=foreign,
            check=True,
            capture_output=True,
        )

        with patch(
            "specify_cli.cli.commands.agent.mission.locate_project_root",
            return_value=primary,
        ):
            result = runner.invoke(
                app,
                [
                    "create",
                    "foreign-feature",
                    "--owned-checkout",
                    str(foreign),
                    "--json",
                ],
            )

        assert result.exit_code == 1
        payload = json.loads(result.stdout.strip().splitlines()[0])
        # #6353 / ADR 2026-10-27-2: the owned refusal is the C2 owned refusal
        # built by ``owned_refusal_payload``; ``_emit_json`` adds only the
        # version stamp (``_with_mission_aliases`` adds nothing).
        assert set(payload) == {"ok", "error", "spec_kitty_version"}
        assert payload["ok"] is False
        assert set(payload["error"]) == {"code", "message"}
        assert payload["error"]["code"] == "OWNERSHIP_FOREIGN"
        assert str(foreign.resolve()) in payload["error"]["message"]
        assert str(primary.resolve()) in payload["error"]["message"]
        assert not any((primary / "kitty-specs").glob("foreign-feature-*"))

    def test_owned_checkout_subdirectory_refusal_is_structured_json(
        self,
        tmp_path: Path,
    ) -> None:
        """A subdirectory cannot masquerade as a linked checkout root."""
        primary, linked = _init_owned_checkout_pair(tmp_path)
        nested = linked / "nested"
        nested.mkdir()

        with patch(
            "specify_cli.cli.commands.agent.mission.locate_project_root",
            return_value=primary,
        ):
            result = runner.invoke(
                app,
                [
                    "create",
                    "nested-feature",
                    "--owned-checkout",
                    str(nested),
                    "--json",
                ],
            )

        assert result.exit_code == 1
        payload = json.loads(result.stdout.strip().splitlines()[0])
        assert payload["ok"] is False
        assert payload["error"]["code"] == "OWNERSHIP_NESTED"
        assert "error_code" not in payload
        assert str(nested.resolve()) in payload["error"]["message"]
        assert str(linked.resolve()) in payload["error"]["message"]
        assert not any((linked / "kitty-specs").glob("nested-feature-*"))


class TestCheckPrerequisitesCommand:
    """Tests for check-prerequisites command."""

    @patch(
        "specify_cli.cli.commands.agent.mission.get_current_branch",
        return_value="main",
    )
    @patch(
        "specify_cli.cli.commands.agent.mission_check_prerequisites._resolve_feature_target_branch",
        return_value="main",
    )
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission.validate_feature_structure")
    def test_validates_prerequisites_json_output(
        self,
        mock_validate: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        mock_get_current_branch: Mock,
        mock_resolve_target_branch: Mock,
        tmp_path: Path,
    ):
        """Should validate prerequisites and output JSON format."""
        # Setup
        mock_locate.return_value = tmp_path
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        mock_find.return_value = feature_dir
        mock_validate.return_value = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "paths": {"spec_file": str(feature_dir / "spec.md")},
        }

        # Execute
        result = runner.invoke(app, ["check-prerequisites", "--json"])

        # Verify
        assert result.exit_code == 0
        output = json.loads(result.stdout)
        assert output["valid"] is True
        assert "errors" in output
        assert "warnings" in output
        assert "paths" in output
        assert output["current_branch"] == "main"
        assert output["target_branch"] == "main"
        assert output["branch_matches_target"] is True

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission.validate_feature_structure")
    def test_validates_prerequisites_human_output(
        self, mock_validate: Mock, mock_find: Mock, mock_locate: Mock, tmp_path: Path
    ):
        """Should validate prerequisites and output human-readable format."""
        # Setup
        mock_locate.return_value = tmp_path
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        mock_find.return_value = feature_dir
        mock_validate.return_value = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "paths": {},
        }

        # Execute
        result = runner.invoke(app, ["check-prerequisites"])

        # Verify
        assert result.exit_code == 0
        assert "Prerequisites check passed" in result.stdout
        assert "Mission: 001-test" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission.validate_feature_structure")
    def test_shows_validation_errors(
        self, mock_validate: Mock, mock_find: Mock, mock_locate: Mock, tmp_path: Path
    ):
        """Should show validation errors in output."""
        # Setup
        mock_locate.return_value = tmp_path
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        mock_find.return_value = feature_dir
        mock_validate.return_value = {
            "valid": False,
            "errors": ["Missing required file: spec.md"],
            "warnings": [],
            "paths": {},
        }

        # Execute
        result = runner.invoke(app, ["check-prerequisites"])

        # Verify
        assert result.exit_code == 0
        assert "Prerequisites check failed" in result.stdout
        assert "Missing required file: spec.md" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission.validate_feature_structure")
    def test_shows_validation_warnings(
        self, mock_validate: Mock, mock_find: Mock, mock_locate: Mock, tmp_path: Path
    ):
        """Should show validation warnings in output."""
        # Setup
        mock_locate.return_value = tmp_path
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        mock_find.return_value = feature_dir
        mock_validate.return_value = {
            "valid": True,
            "errors": [],
            "warnings": ["Missing recommended directory: checklists/"],
            "paths": {},
        }

        # Execute
        result = runner.invoke(app, ["check-prerequisites"])

        # Verify
        assert result.exit_code == 0
        assert "Warnings:" in result.stdout
        assert "Missing recommended directory: checklists/" in result.stdout

    @patch(
        "specify_cli.cli.commands.agent.mission.get_current_branch",
        return_value="main",
    )
    @patch(
        "specify_cli.cli.commands.agent.mission_check_prerequisites._resolve_feature_target_branch",
        return_value="main",
    )
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission.validate_feature_structure")
    def test_paths_only_flag_json(
        self,
        mock_validate: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        mock_get_current_branch: Mock,
        mock_resolve_target_branch: Mock,
        tmp_path: Path,
    ):
        """Should output only paths when --paths-only flag is used."""
        # Setup
        mock_locate.return_value = tmp_path
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        mock_find.return_value = feature_dir
        paths = {"spec_file": str(feature_dir / "spec.md")}
        mock_validate.return_value = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "paths": paths,
        }

        # Execute
        result = runner.invoke(app, ["check-prerequisites", "--json", "--paths-only"])

        # Verify
        assert result.exit_code == 0
        output = json.loads(result.stdout)
        assert output["spec_file"] == paths["spec_file"]
        assert output["current_branch"] == "main"
        assert output["target_branch"] == "main"
        assert output["base_branch"] == "main"
        assert output["branch_matches_target"] is True
        assert output["TARGET_BRANCH"] == "main"
        assert output["BASE_BRANCH"] == "main"
        assert "runtime_vars" in output
        assert "now_utc_iso" in output["runtime_vars"]
        assert output["FEATURE_SPEC"] == paths["spec_file"]
        assert "SPECS_DIR" in output
        assert "spec_kitty_version" in output

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission.validate_feature_structure")
    def test_include_tasks_flag(
        self, mock_validate: Mock, mock_find: Mock, mock_locate: Mock, tmp_path: Path
    ):
        """Should validate tasks.md when --include-tasks flag is used."""
        # Setup
        mock_locate.return_value = tmp_path
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        mock_find.return_value = feature_dir
        mock_validate.return_value = {
            "valid": False,
            "errors": ["Missing required file: tasks.md"],
            "warnings": [],
            "paths": {},
        }

        # Execute
        result = runner.invoke(app, ["check-prerequisites", "--include-tasks", "--json"])

        # Verify
        assert result.exit_code == 0
        mock_validate.assert_called_once_with(feature_dir, check_tasks=True)
        output = json.loads(result.stdout)
        assert "Missing required file: tasks.md" in output["errors"]

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission.validate_feature_structure")
    def test_passes_explicit_feature_to_detection(
        self, mock_validate: Mock, mock_find: Mock, mock_locate: Mock, tmp_path: Path
    ):
        """Should pass --mission to detection with strict context fallback disabled."""
        mock_locate.return_value = tmp_path
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        mock_find.return_value = feature_dir
        mock_validate.return_value = {
            "valid": True,
            "errors": [],
            "warnings": [],
            "paths": {"feature_dir": str(feature_dir)},
        }

        result = runner.invoke(
            app,
            [
                "check-prerequisites",
                "--mission",
                "001-test",
                "--json",
                "--paths-only",
                "--include-tasks",
            ],
        )

        assert result.exit_code == 0
        mock_find.assert_called_once()
        args, kwargs = mock_find.call_args
        assert args[0] == tmp_path
        assert isinstance(args[1], Path)
        assert kwargs["explicit_feature"] == "001-test"

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    def test_returns_context_remediation_payload_when_ambiguous(
        self, mock_find: Mock, mock_locate: Mock, tmp_path: Path
    ):
        """Should return deterministic remediation payload on ambiguous context."""
        mock_locate.return_value = tmp_path
        mock_find.side_effect = ValueError("Multiple features found")

        feature_a = tmp_path / "kitty-specs" / "001-alpha"
        feature_b = tmp_path / "kitty-specs" / "002-beta"
        feature_a.mkdir(parents=True)
        feature_b.mkdir(parents=True)
        (feature_a / "spec.md").write_text("# Alpha", encoding="utf-8")
        (feature_b / "spec.md").write_text("# Beta", encoding="utf-8")
        # Real Missions carry a meta.json with a mission_id; a spec.md alone is residue (#5875).
        (feature_a / "meta.json").write_text(json.dumps({"mission_id": "01J8ALPHA000000000000000AA"}), encoding="utf-8")
        (feature_b / "meta.json").write_text(json.dumps({"mission_id": "01J8BETA000000000000000BBB"}), encoding="utf-8")

        result = runner.invoke(
            app,
            ["check-prerequisites", "--json", "--paths-only", "--include-tasks"],
        )

        assert result.exit_code == 1
        payload = json.loads(result.stdout.strip().split("\n")[0])
        assert payload["error_code"] == "MISSION_CONTEXT_UNRESOLVED"
        assert payload["available_missions"] == ["001-alpha", "002-beta"]
        assert "check-prerequisites --mission" in payload["example_command"]
        assert payload["remediation"] == "Re-run with --mission <slug>"

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_errors_when_project_root_not_found(self, mock_locate: Mock):
        """Should return error when project root not found."""
        # Setup
        mock_locate.return_value = None

        # Execute
        result = runner.invoke(app, ["check-prerequisites", "--json"])

        # Verify
        assert result.exit_code == 1
        # Parse only the first line (JSON output)
        first_line = result.stdout.strip().split('\n')[0]
        output = json.loads(first_line)
        assert "error" in output

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    def test_emits_single_json_object_on_detection_error(
        self,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Regression guard: detection errors should not emit duplicate JSON payloads."""
        mock_locate.return_value = tmp_path
        mock_find.side_effect = ValueError("Multiple features found")

        result = runner.invoke(app, ["check-prerequisites", "--json"])

        assert result.exit_code == 1
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        assert len(lines) == 1
        payload = json.loads(lines[0])
        assert payload["error_code"] == "MISSION_CONTEXT_UNRESOLVED"


class TestGitPreflightEnforcement:
    """Tests for _enforce_git_preflight integration in feature commands."""

    @patch("specify_cli.cli.commands.agent.mission.run_git_preflight")
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_check_prerequisites_exits_on_preflight_failure_json(
        self, mock_locate: Mock, mock_preflight: Mock, tmp_path: Path
    ):
        """check-prerequisites should emit JSON remediation payload on preflight failure."""
        from specify_cli.core.git_preflight import GitPreflightIssue, GitPreflightResult

        (tmp_path / ".git").mkdir()
        mock_locate.return_value = tmp_path

        failed_result = GitPreflightResult(repo_root=tmp_path)
        failed_result.errors.append(
            GitPreflightIssue(
                code="UNTRUSTED_REPOSITORY",
                check="repository_trust",
                message="Git rejected repository ownership trust (safe.directory).",
                remediation="Mark the repository as trusted.",
                command=f"git config --global --add safe.directory '{tmp_path}'",
            )
        )
        mock_preflight.return_value = failed_result

        result = runner.invoke(app, ["check-prerequisites", "--json"])

        assert result.exit_code == 1
        payload = json.loads(result.stdout.strip().split("\n")[0])
        assert payload["error_code"] == "GIT_PREFLIGHT_FAILED"
        assert isinstance(payload["remediation"], list)
        assert len(payload["remediation"]) >= 1

    @patch("specify_cli.cli.commands.agent.mission.run_git_preflight")
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_check_prerequisites_exits_on_preflight_failure_human(
        self, mock_locate: Mock, mock_preflight: Mock, tmp_path: Path
    ):
        """check-prerequisites should print human-readable error on preflight failure."""
        from specify_cli.core.git_preflight import GitPreflightIssue, GitPreflightResult

        (tmp_path / ".git").mkdir()
        mock_locate.return_value = tmp_path

        failed_result = GitPreflightResult(repo_root=tmp_path)
        failed_result.errors.append(
            GitPreflightIssue(
                code="UNTRUSTED_REPOSITORY",
                check="repository_trust",
                message="Git rejected repository ownership trust (safe.directory).",
                remediation="Mark the repository as trusted.",
                command="git config --global --add safe.directory /repo",
            )
        )
        mock_preflight.return_value = failed_result

        result = runner.invoke(app, ["check-prerequisites"])

        assert result.exit_code == 1
        assert "Git rejected repository ownership trust" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.run_git_preflight")
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_setup_plan_exits_on_preflight_failure_json(
        self, mock_locate: Mock, mock_preflight: Mock, tmp_path: Path
    ):
        """setup-plan should emit JSON remediation payload on preflight failure."""
        from specify_cli.core.git_preflight import GitPreflightIssue, GitPreflightResult

        (tmp_path / ".git").mkdir()
        mock_locate.return_value = tmp_path

        failed_result = GitPreflightResult(repo_root=tmp_path)
        failed_result.errors.append(
            GitPreflightIssue(
                code="UNTRUSTED_REPOSITORY",
                check="repository_trust",
                message="Git rejected repository ownership trust (safe.directory).",
                remediation="Mark the repository as trusted.",
                command="git config --global --add safe.directory /repo",
            )
        )
        mock_preflight.return_value = failed_result

        result = runner.invoke(app, ["setup-plan", "--json"])

        assert result.exit_code == 1
        payload = json.loads(result.stdout.strip().split("\n")[0])
        assert payload["error_code"] == "GIT_PREFLIGHT_FAILED"


class TestFinalizeTasksCommand:
    """Tests for finalize-tasks command."""

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission._show_branch_context")
    def test_passes_explicit_feature_to_detection(
        self,
        mock_show_branch: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should pass --mission to detection with strict context fallback disabled."""
        mock_locate.return_value = tmp_path
        mock_show_branch.return_value = (tmp_path, "main")
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        mock_find.return_value = feature_dir

        result = runner.invoke(app, ["finalize-tasks", "--mission", "001-test", "--json"])

        # Command exits because tasks/ is missing, but detection should be explicit and strict.
        assert result.exit_code == 1
        mock_find.assert_called_once()
        args, kwargs = mock_find.call_args
        assert args[0] == tmp_path
        assert isinstance(args[1], Path)
        assert kwargs["explicit_feature"] == "001-test"

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    def test_returns_context_remediation_payload_when_ambiguous(
        self, mock_find: Mock, mock_locate: Mock, tmp_path: Path
    ):
        """Should return deterministic remediation payload on ambiguous context."""
        mock_locate.return_value = tmp_path
        mock_find.side_effect = ValueError("Multiple features found")

        feature_a = tmp_path / "kitty-specs" / "001-alpha"
        feature_b = tmp_path / "kitty-specs" / "002-beta"
        feature_a.mkdir(parents=True)
        feature_b.mkdir(parents=True)
        (feature_a / "spec.md").write_text("# Alpha", encoding="utf-8")
        (feature_b / "spec.md").write_text("# Beta", encoding="utf-8")
        # Real Missions carry a meta.json with a mission_id; a spec.md alone is residue (#5875).
        (feature_a / "meta.json").write_text(json.dumps({"mission_id": "01J8ALPHA000000000000000AA"}), encoding="utf-8")
        (feature_b / "meta.json").write_text(json.dumps({"mission_id": "01J8BETA000000000000000BBB"}), encoding="utf-8")

        result = runner.invoke(app, ["finalize-tasks", "--json"])

        assert result.exit_code == 1
        payload = json.loads(result.stdout.strip().split("\n")[0])
        assert payload["error_code"] == "MISSION_CONTEXT_UNRESOLVED"
        assert payload["available_missions"] == ["001-alpha", "002-beta"]
        assert "finalize-tasks --mission" in payload["example_command"]
        assert payload["remediation"] == "Re-run with --mission <slug>"

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission._show_branch_context", return_value=(None, "main"))
    def test_fails_when_requirement_refs_missing(
        self,
        mock_show_branch: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should fail with explicit payload when a WP has no requirement refs."""
        mock_locate.return_value = tmp_path

        feature_dir = tmp_path / "kitty-specs" / "001-test"
        tasks_dir = feature_dir / "tasks"
        tasks_dir.mkdir(parents=True)
        mock_find.return_value = feature_dir

        (feature_dir / "spec.md").write_text(
            """# Spec
## Functional Requirements
| ID | Requirement | Acceptance Criteria | Status |
| --- | --- | --- | --- |
| FR-001 | Test requirement | Covered by WP01. | proposed |
""",
            encoding="utf-8",
        )
        (feature_dir / "tasks.md").write_text(
            "## Work Package WP01\n**Dependencies**: None\n",
            encoding="utf-8",
        )
        (tasks_dir / "WP01-test.md").write_text(
            """---
work_package_id: "WP01"
title: "WP01"
---

# WP01
""",
            encoding="utf-8",
        )

        result = runner.invoke(app, ["finalize-tasks", "--json", "--target-branch", "main"])
        assert result.exit_code == 1

        payload = json.loads(result.stdout.strip().split("\n")[0])
        assert payload["error"] == "Requirement mapping validation failed"
        assert payload["missing_requirement_refs_wps"] == ["WP01"]

    def test_uses_wp_frontmatter_requirement_refs_when_tasks_md_missing_refs(self, tmp_path: Path):
        """Fallback should parse requirement_refs from WP frontmatter when tasks.md lacks them."""
        # finalize-tasks' dirty-planning-file probe fails closed outside a repository.
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        tasks_dir = feature_dir / "tasks"
        tasks_dir.mkdir(parents=True)
        # Recorded: placement refuses a write for a Mission folder nothing records (#8176).
        recorded = {"mission_slug": "001-test", "mission_id": "01KXFXTR000000000000000000", "target_branch": "main"}
        (feature_dir / "meta.json").write_text(json.dumps(recorded), encoding="utf-8")

        (feature_dir / "spec.md").write_text(
            """# Spec
## Functional Requirements
| ID | Requirement | Acceptance Criteria | Status |
| --- | --- | --- | --- |
| FR-001 | First requirement | Covered by WP01. | proposed |
""",
            encoding="utf-8",
        )
        (feature_dir / "tasks.md").write_text(
            "## Work Package WP01\n**Dependencies**: None\n",
            encoding="utf-8",
        )
        (tasks_dir / "WP01-test.md").write_text(
            """---
work_package_id: "WP01"
title: "WP01"
requirement_refs:
  - FR-001
---

# WP01
""",
            encoding="utf-8",
        )

        with (
            patch(
                "specify_cli.cli.commands.agent.mission.locate_project_root",
                return_value=tmp_path,
            ),
            patch(
                "specify_cli.cli.commands.agent.mission._find_feature_directory",
                return_value=feature_dir,
            ),
            patch(
                "specify_cli.cli.commands.agent.mission._show_branch_context",
                return_value=(None, "main"),
            ),
            # #3786: ``finalize-tasks`` resolves its invoking-checkout identity
            # ONCE at the entrypoint — the command's single identity seam. Inject
            # a self-owned ``CheckoutIdentity`` value object rooted at ``tmp_path``
            # through it, so the write-ownership guard sees a deterministic
            # ambient checkout — no ``chdir`` into a real repo (the #3778
            # technique this replaces).
            patch(
                "specify_cli.cli.commands.agent.mission_finalize.resolve_checkout_identity",
                side_effect=lambda _cwd, intent: CheckoutIdentity(
                    invoking_root=tmp_path,
                    canonical_target=tmp_path,
                    is_owner=True,
                    intent=intent,
                ),
            ),
            patch(
                "specify_cli.coordination.commit_router.commit_for_mission",
                return_value=CommitRouterResult(
                    status="committed", placement_ref="main", commit_hash="a" * 40
                ),
            ),
            patch(
                "specify_cli.cli.commands.agent.mission.run_command",
                return_value=(0, "a" * 40, ""),
            ),
        ):
            result = runner.invoke(app, ["finalize-tasks", "--json", "--target-branch", "main"])

        assert result.exit_code == 0
        json_lines = [line for line in result.stdout.splitlines() if line.strip().startswith("{")]
        assert json_lines, f"Expected JSON output, got: {result.stdout!r}"
        payload = json.loads(json_lines[-1])
        assert payload["result"] == "success"
        assert payload["requirement_refs_parsed"]["WP01"] == ["FR-001"]
        updated = (tasks_dir / "WP01-test.md").read_text(encoding="utf-8")
        assert 'planning_base_branch: main' in updated
        assert 'merge_target_branch: main' in updated
        assert 'branch_strategy: Planning artifacts for this mission were generated on main.' in updated


def _record_plan_template(feature_dir: Path, text: str) -> None:
    """Record the software-dev definition in ``feature_dir`` with ``text`` as its plan template."""
    from runtime.next.mission_definition import frozen_definition

    record_mission_type(feature_dir)
    definition = frozen_definition(feature_dir)
    assert definition is not None
    template = definition.output_template("plan.md")
    assert template is not None
    template.write_text(text, encoding="utf-8")

class TestSetupPlanCommand:
    """Tests for setup-plan command."""

    @pytest.fixture(autouse=True)
    def _stub_git_preflight(self, monkeypatch, tmp_path):
        """Bypass ``run_git_preflight`` for setup-plan tests.

        The git preflight runs against the repo root before any setup-plan
        logic. In CI the patched ``locate_project_root`` returns a tmp_path
        with no git repo, so the real preflight fails and raises
        ``typer.Exit(2)`` before the inner error paths under test can run.
        Tests that specifically assert preflight failures patch
        ``run_git_preflight`` themselves and override this stub.
        """
        from specify_cli.core.git_preflight import GitPreflightResult

        monkeypatch.setattr(
            "specify_cli.cli.commands.agent.mission.run_git_preflight",
            lambda *args, **kwargs: GitPreflightResult(repo_root=tmp_path),
        )

    # ``setup-plan`` resolves the invoking checkout's identity ONCE at its
    # entrypoint (#3786) — ``resolve_checkout_identity(Path.cwd(), WRITE)`` on
    # the ``mission_setup_plan`` module — and injects it downstream, so that is
    # the command's ONE identity seam. Inject a self-owned
    # ``CheckoutIdentity`` value object rooted at ``tmp_path`` (a real repo on
    # ``main``) through it: the real, unpatched ``get_current_branch`` then
    # reads ``main`` off the injected root — deterministic from any checkout
    # running the suite, with no ``chdir`` and no internal-symbol patch (the
    # #3778 techniques this replaces).
    #
    # This is a scaffold-shape test: ``current_branch == "main"`` here is a
    # tautology, NOT the branch-honesty guard. The real invoking-vs-primary
    # derivation contract (FR-006/#3124) is verified separately by
    # ``tests/specify_cli/cli/commands/agent/test_setup_plan_branch_match.py``,
    # which uses real ``git worktree add`` lanes with ``get_current_branch``
    # deliberately UNPATCHED.
    @patch("specify_cli.cli.commands.agent.mission_setup_plan.resolve_checkout_identity")
    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission._show_branch_context", return_value=(None, "main"))
    @patch("specify_cli.cli.commands.agent.mission._commit_to_branch")
    def test_scaffolds_plan_template_json(
        self,
        mock_commit: Mock,
        mock_show_branch: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        mock_resolve_identity: Mock,
        tmp_path: Path,
    ) -> None:
        """Should scaffold plan template and output JSON format."""
        # Setup
        mock_locate.return_value = tmp_path
        mock_show_branch.return_value = (tmp_path, "main")
        # #3786 identity-seam injection: a self-owned value object rooted at
        # ``tmp_path`` (a real repo on ``main``), so the real ``get_current_branch``
        # reads ``main`` off the injected root regardless of the checkout running
        # the suite.
        mock_resolve_identity.side_effect = lambda _cwd, intent: CheckoutIdentity(
            invoking_root=tmp_path,
            canonical_target=tmp_path,
            is_owner=True,
            intent=intent,
        )
        # A SUBSTANTIVE plan template means setup-plan DOES commit plan.md, so
        # ``_commit_to_branch`` is invoked and its typed result is serialized into
        # the --json payload. A bare ``Mock`` return leaks an un-serializable
        # MagicMock into the JSON ("Object of type MagicMock is not JSON
        # serializable") → setup-plan exits 1. Return a real, JSON-clean
        # ``CommitToBranchResult`` so the JSON emit succeeds.
        mock_commit.return_value = CommitToBranchResult(
            status="committed",
            placement_ref="main",
            commit_hash="0123456789abcdef0123456789abcdef01234567",
        )
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        _write_committed_substantive_spec(tmp_path, feature_dir)
        mock_find.return_value = feature_dir

        # The plan template is the one the Mission's recorded definition names.
        _record_plan_template(feature_dir, SUBSTANTIVE_PLAN_TEMPLATE)

        # Execute
        result = runner.invoke(app, ["setup-plan", "--json"])

        # Verify
        assert result.exit_code == 0
        output = json.loads(result.stdout)
        assert output["result"] == "success"
        assert output["mission_slug"] == "001-test"
        assert "plan_file" in output
        assert "feature_dir" in output
        assert output["spec_file"] == str(feature_dir / "spec.md")
        assert output["current_branch"] == "main"
        assert output["target_branch"] == "main"
        assert output["base_branch"] == "main"
        assert output["planning_base_branch"] == "main"
        assert output["merge_target_branch"] == "main"
        assert output["branch_matches_target"] is True
        assert output["TARGET_BRANCH"] == "main"
        assert output["BASE_BRANCH"] == "main"

        # Verify plan file was created
        plan_file = feature_dir / "plan.md"
        assert plan_file.exists()
        assert plan_file.read_text(encoding="utf-8") == SUBSTANTIVE_PLAN_TEMPLATE

        # Verify commit was called
        mock_commit.assert_called_once()

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission._show_branch_context", return_value=(None, "main"))
    @patch("specify_cli.cli.commands.agent.mission._commit_to_branch")
    def test_scaffolds_default_mission_plan_template_with_ic_map(
        self,
        mock_commit: Mock,
        mock_show_branch: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """The plan template is the one the recorded software-dev definition names."""
        mock_locate.return_value = tmp_path
        mock_show_branch.return_value = (tmp_path, "main")
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        _write_committed_substantive_spec(tmp_path, feature_dir)
        record_mission_type(feature_dir)
        mock_find.return_value = feature_dir

        result = runner.invoke(app, ["setup-plan", "--json"])

        assert result.exit_code == 0
        plan_text = (feature_dir / "plan.md").read_text(encoding="utf-8")
        assert "## Implementation Concern Map" in plan_text
        assert "### IC-01" in plan_text
        mock_commit.assert_not_called()

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission._show_branch_context", return_value=(None, "main"))
    @patch("specify_cli.cli.commands.agent.mission._commit_to_branch")
    def test_scaffolds_plan_template_human(
        self,
        mock_commit: Mock,
        mock_show_branch: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should scaffold plan template and output human-readable format."""
        # Setup
        mock_locate.return_value = tmp_path
        mock_show_branch.return_value = (tmp_path, "main")
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        _write_committed_substantive_spec(tmp_path, feature_dir)
        mock_find.return_value = feature_dir

        # The plan template is the one the Mission's recorded definition names.
        _record_plan_template(feature_dir, SUBSTANTIVE_PLAN_TEMPLATE)

        # Execute
        result = runner.invoke(app, ["setup-plan"])

        # Verify
        assert result.exit_code == 0
        assert "Plan scaffolded:" in result.stdout

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission._show_branch_context", return_value=(None, "main"))
    def test_scaffolds_nothing_when_the_recorded_definition_names_no_plan_template(
        self,
        mock_show_branch: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """No plan template is looked up anywhere but the recorded definition (FR-003)."""
        mock_locate.return_value = tmp_path
        mock_show_branch.return_value = (tmp_path, "main")
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        _write_committed_substantive_spec(tmp_path, feature_dir)
        record_mission_type(feature_dir, source=write_definition(tmp_path / "def", "software-dev", ["plan"]))
        # A project-local template is not a source of the plan scaffold.
        (tmp_path / ".kittify" / "templates").mkdir(parents=True)
        (tmp_path / ".kittify" / "templates" / "plan-template.md").write_text(SUBSTANTIVE_PLAN_TEMPLATE, encoding="utf-8")
        mock_find.return_value = feature_dir

        result = runner.invoke(app, ["setup-plan", "--json"])

        assert not (feature_dir / "plan.md").exists(), result.output

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    @patch("specify_cli.cli.commands.agent.mission._show_branch_context", return_value=(None, "main"))
    def test_errors_when_spec_missing(
        self,
        mock_show_branch: Mock,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Should return structured error when feature spec.md is missing."""
        # Setup
        mock_locate.return_value = tmp_path
        mock_show_branch.return_value = (tmp_path, "main")
        feature_dir = tmp_path / "kitty-specs" / "001-test"
        feature_dir.mkdir(parents=True)
        mock_find.return_value = feature_dir

        # Execute
        result = runner.invoke(app, ["setup-plan", "--mission", "001-test", "--json"])

        # Verify
        assert result.exit_code == 1
        first_line = result.stdout.strip().split('\n')[0]
        output = json.loads(first_line)
        assert output["error_code"] == "SPEC_FILE_MISSING"
        assert output["mission_slug"] == "001-test"
        assert output["spec_file"] == str((feature_dir / "spec.md").resolve())
        assert "Restore the missing spec file" in "\n".join(output["remediation"])

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    def test_errors_when_project_root_not_found(self, mock_locate: Mock):
        """Should return error when project root not found."""
        # Setup
        mock_locate.return_value = None

        # Execute
        result = runner.invoke(app, ["setup-plan", "--json"])

        # Verify
        assert result.exit_code == 1
        # Parse only the first line (JSON output)
        first_line = result.stdout.strip().split('\n')[0]
        output = json.loads(first_line)
        assert "error" in output

    @patch("specify_cli.cli.commands.agent.mission.locate_project_root")
    @patch("specify_cli.cli.commands.agent.mission._find_feature_directory")
    def test_setup_plan_emits_single_json_object_on_detection_error(
        self,
        mock_find: Mock,
        mock_locate: Mock,
        tmp_path: Path,
    ):
        """Regression guard: setup-plan detection errors should not emit duplicate JSON payloads."""
        mock_locate.return_value = tmp_path
        mock_find.side_effect = ValueError("Multiple features found")

        result = runner.invoke(app, ["setup-plan", "--json"])

        assert result.exit_code == 1
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        assert len(lines) == 1
        payload = json.loads(lines[0])
        assert payload["error_code"] == "PLAN_CONTEXT_UNRESOLVED"


class TestFindFeatureDirectory:
    """Tests for _find_feature_directory helper function."""

    def test_finds_feature_with_explicit_slug(self, tmp_path: Path):
        """Should find feature directory when explicit slug is provided."""
        from specify_cli.cli.commands.agent.mission import _find_feature_directory

        # Create feature directory
        kitty_specs = tmp_path / "kitty-specs"
        kitty_specs.mkdir()
        (kitty_specs / "001-test-feature").mkdir()

        # Execute with explicit feature slug
        result = _find_feature_directory(tmp_path, tmp_path, explicit_feature="001-test-feature")

        # Verify
        assert result == kitty_specs / "001-test-feature"

    def test_strips_explicit_mission_slug(self, tmp_path: Path):
        """Whitespace around the mission selector should not change resolution."""
        from specify_cli.cli.commands.agent.mission import _find_feature_directory

        kitty_specs = tmp_path / "kitty-specs"
        kitty_specs.mkdir()
        (kitty_specs / "001-test-feature").mkdir()

        result = _find_feature_directory(
            tmp_path,
            tmp_path,
            explicit_feature="  001-test-feature  ",
        )

        assert result == kitty_specs / "001-test-feature"

    def test_raises_error_when_no_explicit_slug(self, tmp_path: Path):
        """WP06 / C-CTX-4: a missing handle raises a structured ActionContextError
        (was ValueError before the read-primitive consolidation)."""
        from mission_runtime import ActionContextError
        from specify_cli.cli.commands.agent.mission import _find_feature_directory

        kitty_specs = tmp_path / "kitty-specs"
        kitty_specs.mkdir()
        (kitty_specs / "001-test-feature").mkdir()

        with pytest.raises(ActionContextError) as excinfo:
            _find_feature_directory(tmp_path, tmp_path, explicit_feature=None)
        assert excinfo.value.code == "MISSION_CONTEXT_UNRESOLVED"

    def test_raises_error_when_feature_dir_not_found(self, tmp_path: Path):
        """WP06 / C-CTX-4: an unresolvable handle raises a structured
        ActionContextError, NOT a silent fallback to a wrong-but-plausible dir."""
        from mission_runtime import ActionContextError
        from specify_cli.cli.commands.agent.mission import _find_feature_directory

        kitty_specs = tmp_path / "kitty-specs"
        kitty_specs.mkdir()

        with pytest.raises(ActionContextError) as excinfo:
            _find_feature_directory(tmp_path, tmp_path, explicit_feature="001-nonexistent")
        assert excinfo.value.code == "MISSION_CONTEXT_UNRESOLVED"

    def test_raises_error_when_no_explicit_slug_with_multiple_features(self, tmp_path: Path):
        """WP06 / C-CTX-4: a missing handle raises a structured ActionContextError
        even with multiple missions present (no auto-detection / no silent pick)."""
        from mission_runtime import ActionContextError
        from specify_cli.cli.commands.agent.mission import _find_feature_directory

        kitty_specs = tmp_path / "kitty-specs"
        kitty_specs.mkdir()
        for slug in ("001-feature", "002-feature", "003-feature"):
            (kitty_specs / slug).mkdir()

        with pytest.raises(ActionContextError) as excinfo:
            _find_feature_directory(tmp_path, tmp_path, explicit_feature=None)
        assert excinfo.value.code == "MISSION_CONTEXT_UNRESOLVED"

    def test_finds_correct_feature_among_multiple(self, tmp_path: Path):
        """Should return the exact matching directory when explicit slug is given."""
        from specify_cli.cli.commands.agent.mission import _find_feature_directory

        kitty_specs = tmp_path / "kitty-specs"
        kitty_specs.mkdir()
        (kitty_specs / "001-first-feature").mkdir()
        (kitty_specs / "002-second-feature").mkdir()
        (kitty_specs / "003-third-feature").mkdir()

        result = _find_feature_directory(tmp_path, tmp_path, explicit_feature="002-second-feature")

        assert result == kitty_specs / "002-second-feature"
