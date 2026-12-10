"""B6' (DL10): experimental orchestrator-api verbs are explicit and contained.

``consolidate-mission`` refuses ``UNSUPPORTED_CAPABILITY`` before any repository
read unless ``SPEC_KITTY_ORCHESTRATOR_EXPERIMENTAL`` is truthy; the delivery
profile and ``contract-version --require-capability`` tell the same story.
In-process ``CliRunner`` only, no git: ``fast``.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from specify_cli.orchestrator_api import _common
from specify_cli.orchestrator_api.commands import app
from specify_cli.orchestrator_api.experimental import OPT_IN_ENV

pytestmark = [pytest.mark.fast]

runner = CliRunner()

_MISSION = "some-mission"

#: Values that leave the caller NOT opted in; ``None`` means unset.
_NOT_OPTED_IN = [None, "0", ""]
#: Values that opt in (the canonical ``core.env.is_truthy`` grammar).
_OPTED_IN = ["1", "true", "yes"]

#: Every argument shape the gate covers: default, --push, each strategy, an unknown strategy.
_ARG_SHAPES = [
    [],
    ["--push"],
    ["--strategy", "merge"],
    ["--strategy", "squash"],
    ["--strategy", "rebase"],
    ["--strategy", "octopus"],
    ["--target", "main", "--origin-check", "off"],
]


class _RepositoryRead(Exception):
    """Raised by the patched repository-root lookup: the verb got past the gate."""


def _set_opt_in(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    if value is None:
        monkeypatch.delenv(OPT_IN_ENV, raising=False)
    else:
        monkeypatch.setenv(OPT_IN_ENV, value)


def _envelope(output: str) -> dict[str, object]:
    return json.loads(output.strip().split("\n")[0])


def _profile(monkeypatch: pytest.MonkeyPatch, value: str | None) -> dict[str, object]:
    _set_opt_in(monkeypatch, value)
    result = runner.invoke(app, ["contract-version"])
    assert result.exit_code == 0, result.output
    data = _envelope(result.output)["data"]
    assert isinstance(data, dict)
    return data["delivery_profile"]


@pytest.mark.parametrize("value", _NOT_OPTED_IN)
@pytest.mark.parametrize("extra", _ARG_SHAPES)
def test_consolidate_mission_refuses_before_any_repository_read(monkeypatch: pytest.MonkeyPatch, tmp_path, value: str | None, extra: list[str]) -> None:
    _set_opt_in(monkeypatch, value)
    monkeypatch.chdir(tmp_path)  # not a repository: any read would fail differently
    with patch.object(_common, "_get_main_repo_root", side_effect=_RepositoryRead) as repo_root:
        result = runner.invoke(app, ["consolidate-mission", "--mission", _MISSION, *extra])

    repo_root.assert_not_called()
    assert result.exit_code != 0
    envelope = _envelope(result.output)
    assert envelope["success"] is False
    assert envelope["error_code"] == "UNSUPPORTED_CAPABILITY"
    data = envelope["data"]
    assert isinstance(data, dict)
    assert data["capability"] == "consolidate-mission"
    assert data["opt_in_env"] == OPT_IN_ENV
    assert data["host_command"] == f"spec-kitty consolidate --mission {_MISSION}"


@pytest.mark.parametrize("value", _OPTED_IN)
def test_opt_in_reaches_the_verb(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    _set_opt_in(monkeypatch, value)
    with patch.object(_common, "_get_main_repo_root", side_effect=_RepositoryRead) as repo_root:
        result = runner.invoke(app, ["consolidate-mission", "--mission", _MISSION])

    repo_root.assert_called_once()
    assert isinstance(result.exception, _RepositoryRead)


@pytest.mark.parametrize("value", _NOT_OPTED_IN)
def test_profile_drops_gated_verbs_without_opt_in(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    profile = _profile(monkeypatch, value)
    assert "consolidate-mission" not in profile["supported"]
    assert "accept-mission" in profile["supported"]
    assert profile["experimental"] == {
        "opt_in_env": OPT_IN_ENV,
        "opted_in": False,
        "refused": ["consolidate-mission"],
        "labelled": ["accept-mission"],
    }


@pytest.mark.parametrize("value", _OPTED_IN)
def test_profile_lists_gated_verbs_as_labelled_once_opted_in(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    profile = _profile(monkeypatch, value)
    assert "consolidate-mission" in profile["supported"]
    assert profile["experimental"] == {
        "opt_in_env": OPT_IN_ENV,
        "opted_in": True,
        "refused": [],
        "labelled": ["accept-mission", "consolidate-mission"],
    }


@pytest.mark.parametrize("value", _NOT_OPTED_IN)
def test_require_capability_refuses_gated_verb_without_opt_in(monkeypatch: pytest.MonkeyPatch, value: str | None) -> None:
    _set_opt_in(monkeypatch, value)
    result = runner.invoke(app, ["contract-version", "--require-capability", "consolidate-mission"])
    assert result.exit_code != 0
    envelope = _envelope(result.output)
    assert envelope["error_code"] == "UNSUPPORTED_CAPABILITY"
    data = envelope["data"]
    assert isinstance(data, dict)
    assert data["capability"] == "consolidate-mission"


@pytest.mark.parametrize("value", _OPTED_IN)
def test_require_capability_accepts_gated_verb_once_opted_in(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    _set_opt_in(monkeypatch, value)
    result = runner.invoke(app, ["contract-version", "--require-capability", "consolidate-mission"])
    assert result.exit_code == 0, result.output
    assert _envelope(result.output)["success"] is True


def test_require_capability_accepts_labelled_verb_without_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_opt_in(monkeypatch, None)
    result = runner.invoke(app, ["contract-version", "--require-capability", "accept-mission"])
    assert result.exit_code == 0, result.output
