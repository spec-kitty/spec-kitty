"""Unit tests for spec-kitty next query mode (FR-012, FR-013)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
import typer
from typer.testing import CliRunner

from specify_cli import app as cli_app

pytestmark = pytest.mark.fast
runner = CliRunner()


@pytest.fixture(autouse=True)
def _skip_root_project_schema_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep command-unit tests isolated from the checkout's project metadata."""
    monkeypatch.setattr("specify_cli.locate_project_root", lambda: None)
    # These unit tests do not stage a charter; patch the hook boundary so the
    # argument-validation / dispatch paths remain isolated.
    from specify_cli.charter_runtime.preflight.result import CharterPreflightResult

    result = CharterPreflightResult(passed=True, checks=[])
    monkeypatch.setattr(
        "specify_cli.charter_runtime.preflight.hook.run_preflight_or_abort",
        lambda *_args, **_kwargs: result,
    )
    monkeypatch.setattr(
        "specify_cli.charter_runtime.preflight.hook.run_preflight_warn_only",
        lambda *_args, **_kwargs: result,
    )


def _make_mock_decision(
    is_query: bool = False,
    mission_state: str = "specify",
    *,
    agent: str | None = "claude",
    preview_step: str | None = None,
    **overrides,
):
    from runtime.next.decision import Decision, DecisionKind

    return Decision(
        kind=DecisionKind.query if is_query else DecisionKind.step,
        agent=agent,
        mission_slug="069-test",
        mission="software-dev",
        mission_state=mission_state,
        timestamp="2026-04-07T00:00:00+00:00",
        is_query=is_query,
        mission_type="software-dev",
        preview_step=preview_step,
        **overrides,
    )


class TestQueryModeDoesNotAdvance:
    def test_bare_call_invokes_query_not_decide(self, tmp_path: Path) -> None:
        """When --result is omitted, query_current_state() is called, not decide_next()."""
        mock_decision = _make_mock_decision(is_query=True, mission_state="specify")

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision) as mock_query,
            patch("specify_cli.cli.commands.next_cmd.decide_next") as mock_decide,
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--agent", "claude", "--mission", "069-test", "--json"],
            )

        mock_query.assert_called_once()
        mock_decide.assert_not_called()

    def test_query_mode_allows_missing_agent(self, tmp_path: Path) -> None:
        mock_decision = _make_mock_decision(is_query=True, mission_state="not_started", preview_step="discovery", agent=None)

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision) as mock_query,
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test", "--json"],
            )

        assert result.exit_code == 0
        mock_query.assert_called_once()
        args, kwargs = mock_query.call_args
        assert args == (None, "069-test", tmp_path)
        assert callable(kwargs["analysis_currency"])  # WP07: query mode previews analyze while the report is not current

    def test_result_success_still_requires_agent(self, tmp_path: Path) -> None:
        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test", "--result", "success", "--json"],
            )

        assert result.exit_code == 1
        assert "--agent is required when --result is provided" in result.output

    def test_result_json_preflight_failure_returns_error_document(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def fail_preflight(*_args, **_kwargs):
            print("Error: charter_source missing; run `spec-kitty charter sync`", file=__import__("sys").stderr)
            raise typer.Exit(1)

        monkeypatch.setattr(
            "specify_cli.charter_runtime.preflight.hook.run_preflight_or_abort",
            fail_preflight,
        )
        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
        ):
            result = runner.invoke(
                cli_app,
                [
                    "next",
                    "--mission",
                    "069-test",
                    "--agent",
                    "codex",
                    "--result",
                    "success",
                    "--json",
                ],
            )

        assert result.exit_code == 1
        payload = json.loads(result.stdout)
        assert payload["error_code"] == "CHARTER_PREFLIGHT_FAILED"
        assert "charter_source missing" in payload["blocked_reason"]

    def test_answer_requires_result_when_used_without_result(self, tmp_path: Path) -> None:
        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test", "--answer", "yes", "--json"],
            )

        assert result.exit_code == 1
        data = json.loads(result.output)
        assert "--answer requires --result because query mode is read-only" in data["error"]

    def test_answer_without_result_does_not_invoke_query_or_answer_handling(self, tmp_path: Path) -> None:
        mock_decision = _make_mock_decision(is_query=True, mission_state="not_started", preview_step="discovery")

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("specify_cli.cli.commands.next_cmd._handle_answer", return_value="input:approval") as mock_answer,
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision) as mock_query,
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test", "--agent", "claude", "--answer", "yes", "--json"],
            )

        assert result.exit_code == 1
        mock_answer.assert_not_called()
        mock_query.assert_not_called()
        data = json.loads(result.output)
        assert "--answer requires --result because query mode is read-only" in data["error"]

    def test_answer_without_result_human_output_is_error_not_query(self, tmp_path: Path) -> None:
        mock_decision = _make_mock_decision(is_query=True, mission_state="not_started", preview_step="discovery")

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("specify_cli.cli.commands.next_cmd._handle_answer", return_value="input:approval"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test", "--agent", "claude", "--answer", "yes"],
            )

        assert result.exit_code == 1
        assert "--answer requires --result because query mode is read-only" in result.output


class TestQueryModeOutput:
    def test_human_output_begins_with_query_label(self, tmp_path: Path) -> None:
        """SC-003: first line of stdout is the verbatim query label."""
        mock_decision = _make_mock_decision(is_query=True, mission_state="specify")

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--agent", "claude", "--mission", "069-test"],
            )

        lines = result.output.strip().split("\n")
        assert lines[0] == "[QUERY \u2014 no result provided, state not advanced]"
        assert lines[1] == "  Mission: 069-test @ specify"
        assert lines[2] == "  Mission Type: software-dev"

    # Removed: test_hosted_readiness_does_not_prepend_query_output. It asserted
    # that the hosted auth-readiness guidance (readiness.auth.probe_auth_status +
    # the SPEC_KITTY_ENABLE_SAAS_SYNC path) never polluted the `next` query
    # protocol response. That hosted surface was removed from open-core (#6164):
    # the coordinator no longer probes auth or prepends guidance, so the premise
    # no longer exists. Clean query output is still asserted by the sibling tests
    # above and below (lines asserting `lines[0] == "[QUERY ...]"`).

    def test_json_output_includes_is_query_true(self, tmp_path: Path) -> None:
        """JSON output includes is_query: true."""
        mock_decision = _make_mock_decision(is_query=True)

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--agent", "claude", "--mission", "069-test", "--json"],
            )

        data = json.loads(result.output)
        assert data.get("is_query") is True

    def test_json_stdout_is_single_json_value_when_preflight_emits_human_text(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Preflight advisory text belongs on stderr, never in ``next --json`` stdout."""
        from specify_cli.charter_runtime.preflight.result import CharterPreflightResult

        mock_decision = _make_mock_decision(is_query=True)

        def noisy_preflight(*_args, **_kwargs):
            print("human charter advisory")
            return CharterPreflightResult(passed=True, checks=[], warnings=["structured advisory"])

        monkeypatch.setattr(
            "specify_cli.charter_runtime.preflight.hook.run_preflight_warn_only",
            noisy_preflight,
        )

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--agent", "claude", "--mission", "069-test", "--json"],
            )

        assert result.exit_code == 0
        payload = json.loads(result.stdout)
        assert payload.get("is_query") is True
        assert result.stdout.strip().startswith("{")
        assert result.stdout.strip().endswith("}")
        assert "human charter advisory" not in result.stdout

    def test_human_output_shows_not_started_preview_step(self, tmp_path: Path) -> None:
        mock_decision = _make_mock_decision(is_query=True, mission_state="not_started", preview_step="discovery")

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test"],
            )

        assert "Mission: 069-test @ not_started" in result.output
        assert "Next step: discovery" in result.output

    def test_human_output_shows_pending_decision_details(self, tmp_path: Path) -> None:
        mock_decision = _make_mock_decision(
            is_query=True,
            mission_state="collect_input",
            question="Approve?",
            options=["yes", "no"],
            decision_id="input:approval",
        )

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test"],
            )

        assert "Question: Approve?" in result.output
        assert "Options: yes, no" in result.output
        assert "Decision ID: input:approval" in result.output

    def test_json_kind_is_query(self, tmp_path: Path) -> None:
        """JSON output kind field is 'query'."""
        mock_decision = _make_mock_decision(is_query=True)

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("runtime.next.runtime_bridge.query_current_state", return_value=mock_decision),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--agent", "claude", "--mission", "069-test", "--json"],
            )

        data = json.loads(result.output)
        assert data.get("kind") == "query"
        assert data.get("is_query") is True


class TestBuildPromptSafe:
    def test_build_prompt_safe_suppresses_stdout_noise(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        from runtime.next.decision import _build_prompt_safe

        prompt_path = tmp_path / "prompt.md"
        prompt_path.write_text("# prompt\n", encoding="utf-8")

        def noisy_build_prompt(**_kwargs):
            print("noisy stdout")
            return None, prompt_path

        with patch("runtime.next.prompt_builder.build_prompt", side_effect=noisy_build_prompt):
            result = _build_prompt_safe(
                action="implement",
                feature_dir=tmp_path,
                mission_slug="069-test",
                wp_id="WP01",
                agent="claude",
                repo_root=tmp_path,
                mission_type="software-dev",
            )

        assert result == str(prompt_path)
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == ""


class TestQueryModeErrorOutput:
    def test_json_query_validation_failure_returns_error_document(self, tmp_path: Path) -> None:
        from runtime.next.runtime_bridge import QueryModeValidationError

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch(
                "runtime.next.runtime_bridge.query_current_state",
                side_effect=QueryModeValidationError("Mission 'software-dev' has no issuable first step for run '069-test'"),
            ),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test", "--json"],
            )

        assert result.exit_code == 1
        data = json.loads(result.output)
        assert "has no issuable first step" in data["error"]

    def test_json_answer_failure_returns_single_error_document(self, tmp_path: Path) -> None:
        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("specify_cli.cli.commands.next_cmd._handle_answer", side_effect=typer.Exit("No pending decisions to answer")),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-test", "--agent", "claude", "--answer", "yes", "--result", "success", "--json"],
            )

        assert result.exit_code == 1
        data = json.loads(result.output)
        assert "No pending decisions to answer" in data["error"]


class TestResultSuccessStillAdvances:
    def test_result_success_calls_decide_not_query(self, tmp_path: Path) -> None:
        """C-005: --result success retains its advancing behavior."""
        from runtime.next.decision import Decision, DecisionKind

        # WP02 / #844: kind=step now requires a non-null, on-disk-resolvable
        # prompt_file at construction time (C1/C2). Materialize a real prompt
        # under tmp_path so the validator passes.
        prompt = tmp_path / "step.md"
        prompt.write_text("# step", encoding="utf-8")

        mock_decision = Decision(
            kind=DecisionKind.step,
            agent="claude",
            mission_slug="069-test",
            mission="069-test",
            mission_state="plan",
            timestamp="2026-04-07T00:00:00+00:00",
            prompt_file=str(prompt),
        )

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-test"),
            patch("specify_cli.cli.commands.next_cmd.decide_next", return_value=mock_decision) as mock_decide,
            patch("runtime.next.runtime_bridge.query_current_state") as mock_query,
            patch("specify_cli.mission_v1.events.emit_event"),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--agent", "claude", "--mission", "069-test", "--result", "success", "--json"],
            )

        mock_decide.assert_called_once()
        mock_query.assert_not_called()


class TestMissionNotFoundNextStep:
    """MissionNotFoundError carries + surfaces an actionable next_step (#1911)."""

    def test_error_populates_next_step(self) -> None:
        """The exception exposes a concrete operator remediation by default."""
        from runtime.next.runtime_bridge import MissionNotFoundError

        err = MissionNotFoundError("069-missing")

        # Affordance restored: actionable, mentions how to list missions and
        # echoes the bad handle so the operator can self-correct.
        # #4723: 'mission list' enumerates mission TYPES, never real mission
        # handles, so it cannot reveal a colliding pair of missions — the
        # hint now points at 'doctor topology', which enumerates every
        # mission's real handle.
        assert err.next_step
        assert "doctor topology" in err.next_step
        assert "069-missing" in err.next_step
        # #1910 contract preserved exactly.
        assert err.handle == "069-missing"
        assert err.error_code == "MISSION_NOT_FOUND"

    def test_query_mode_json_payload_surfaces_next_step(self, tmp_path: Path) -> None:
        """The query-mode JSON envelope includes next_step beside error_code."""
        from runtime.next.runtime_bridge import MissionNotFoundError

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-missing"),
            patch(
                "runtime.next.runtime_bridge.query_current_state",
                side_effect=MissionNotFoundError("069-missing"),
            ),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-missing", "--json"],
            )

        assert result.exit_code == 1
        payload = json.loads(result.stdout)
        assert payload["error_code"] == "MISSION_NOT_FOUND"
        assert payload["handle"] == "069-missing"
        assert "next_step" in payload
        # #4723: see test_error_populates_next_step for why this points at
        # 'doctor topology' now rather than 'mission list'.
        assert "doctor topology" in payload["next_step"]

    def test_query_mode_human_prints_next_line(self, tmp_path: Path) -> None:
        """The human-readable query-mode path prints a 'Next:' remediation line."""
        from runtime.next.runtime_bridge import MissionNotFoundError

        with (
            patch("specify_cli.cli.commands.next_cmd.locate_project_root", return_value=tmp_path),
            patch("specify_cli.cli.commands.next_cmd._resolve_mission_slug", return_value="069-missing"),
            patch(
                "runtime.next.runtime_bridge.query_current_state",
                side_effect=MissionNotFoundError("069-missing"),
            ),
        ):
            result = runner.invoke(
                cli_app,
                ["next", "--mission", "069-missing"],
            )

        assert result.exit_code == 1
        assert "Next:" in result.output
        # #4723: see test_error_populates_next_step for why this points at
        # 'doctor topology' now rather than 'mission list'.
        assert "doctor topology" in result.output
