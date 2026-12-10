"""Experimental Mission type notice at the point of use (operator ruling R3).

The ``research`` and ``documentation`` Mission types are experimental
(#4221, #4034, #4906). A doc label alone does not reach the operator, so the
CLI prints one notice -- one constant, one experimental list
(``specify_cli.core.experimental_mission_types``) -- where a type is chosen or
inspected: ``agent mission create``, ``mission list`` (= ``charter
mission-type list``), ``mission info`` and ``mission show``.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import typer

from specify_cli.cli.commands import mission_type
from specify_cli.cli.commands.agent import mission_create
from specify_cli.cli.commands.charter import mission_type as charter_mission_type
from specify_cli.cli.console import console
from specify_cli.core.constants import MISSION_TYPE_DOCUMENTATION, MISSION_TYPE_RESEARCH, MISSION_TYPE_SOFTWARE_DEV
from specify_cli.core import experimental_mission_types
from specify_cli.core.experimental_mission_types import experimental_notice

# The module keeps its one list and one text constant private: production code
# reads them only through ``experimental_notice`` (dead-symbol gate).
EXPERIMENTAL_MISSION_TYPES = experimental_mission_types._EXPERIMENTAL_MISSION_TYPES
EXPERIMENTAL_MISSION_TYPE_NOTICE = experimental_mission_types._EXPERIMENTAL_MISSION_TYPE_NOTICE

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_ISSUES = ("#4221", "#4034", "#4906")
_MARKER = "Experimental Mission type"


@pytest.fixture(autouse=True)
def _plain_narrow_console() -> Any:
    console.set_plain(True)
    previous_width = console.width
    console.width = 80  # the notice soft-wraps: it must stay one greppable line at 80 columns
    yield
    console.width = previous_width


# ---------------------------------------------------------------------------
# The one list and the one constant
# ---------------------------------------------------------------------------


def test_experimental_set_is_research_and_documentation_only() -> None:
    assert set(EXPERIMENTAL_MISSION_TYPES) == {MISSION_TYPE_RESEARCH, MISSION_TYPE_DOCUMENTATION}
    assert experimental_notice([MISSION_TYPE_SOFTWARE_DEV, None]) is None


def test_notice_constant_names_every_tracking_issue() -> None:
    for issue in _ISSUES:
        assert issue in EXPERIMENTAL_MISSION_TYPE_NOTICE


def test_notice_names_only_the_experimental_types_present() -> None:
    assert experimental_notice([MISSION_TYPE_SOFTWARE_DEV]) is None
    assert experimental_notice([]) is None
    single = experimental_notice([MISSION_TYPE_SOFTWARE_DEV, MISSION_TYPE_DOCUMENTATION])
    assert single == EXPERIMENTAL_MISSION_TYPE_NOTICE.format(mission_types=MISSION_TYPE_DOCUMENTATION)
    both = experimental_notice([MISSION_TYPE_DOCUMENTATION, MISSION_TYPE_RESEARCH])
    assert both is not None
    assert f"({MISSION_TYPE_RESEARCH}, {MISSION_TYPE_DOCUMENTATION})" in both


# ---------------------------------------------------------------------------
# agent mission create
# ---------------------------------------------------------------------------


def _mk_create_result(tmp_path: Path, mission_type: str = MISSION_TYPE_SOFTWARE_DEV) -> Any:
    from specify_cli.core.mission_creation import MissionCreationResult

    feature_dir = tmp_path / "kitty-specs" / "001-demo"
    feature_dir.mkdir(parents=True, exist_ok=True)
    return MissionCreationResult(
        feature_dir=feature_dir,
        mission_slug="001-demo",
        mission_number=None,
        meta={"mission_id": "01ABC", "friendly_name": "Demo", "mission_type": mission_type},
        target_branch="main",
        current_branch="main",
    )


@pytest.mark.parametrize("chosen", [MISSION_TYPE_RESEARCH, MISSION_TYPE_DOCUMENTATION])
def test_create_prints_notice_for_experimental_type(tmp_path: Path, capsys: pytest.CaptureFixture[str], chosen: str) -> None:
    mission_create._emit_create_result_phase(_mk_create_result(tmp_path, chosen), resolved_mission_type=chosen, json_output=False)
    out = capsys.readouterr().out
    assert experimental_notice([chosen]) in out
    assert "Mission created: 001-demo" in out


@pytest.mark.parametrize("chosen", [MISSION_TYPE_RESEARCH, MISSION_TYPE_DOCUMENTATION])
def test_create_json_carries_notice_in_payload_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], chosen: str) -> None:
    emitted: dict[str, Any] = {}
    monkeypatch.setattr(mission_create, "_emit_json", lambda payload: emitted.update(payload))
    mission_create._emit_create_result_phase(_mk_create_result(tmp_path, chosen), resolved_mission_type=chosen, json_output=True)
    captured = capsys.readouterr()
    assert emitted["experimental_notice"] == experimental_notice([chosen])
    assert _MARKER not in captured.out + captured.err  # merged streams stay one JSON document


def test_create_json_payload_has_no_notice_key_for_software_dev(tmp_path: Path) -> None:
    payload = mission_create._build_create_payload(_mk_create_result(tmp_path, MISSION_TYPE_SOFTWARE_DEV))
    assert "experimental_notice" not in payload


def test_create_prints_no_notice_for_software_dev(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    mission_create._emit_create_result_phase(_mk_create_result(tmp_path), resolved_mission_type=MISSION_TYPE_SOFTWARE_DEV, json_output=False)
    assert _MARKER not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# mission list (charter mission-type list)
# ---------------------------------------------------------------------------


def _patch_list_rows(monkeypatch: pytest.MonkeyPatch, ids: list[str]) -> None:
    rows = [{"id": i, "source_layer": "built-in", "display_name": i.title(), "action_sequence": ["specify"], "activated": True} for i in ids]
    monkeypatch.setattr(charter_mission_type, "existing_mission_types", lambda _root: ids)
    monkeypatch.setattr(charter_mission_type, "resolve_layered_roster", lambda _root: {})
    monkeypatch.setattr(charter_mission_type, "_mission_type_rows", lambda *_a, **_k: rows)


def _run_list(**kwargs: Any) -> None:
    with pytest.raises(typer.Exit):
        charter_mission_type.charter_mission_type_list(**{"json_output": False, "include_inactive": False, **kwargs})


def test_list_prints_notice_when_an_experimental_type_is_listed(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    ids = [MISSION_TYPE_SOFTWARE_DEV, MISSION_TYPE_RESEARCH, MISSION_TYPE_DOCUMENTATION]
    _patch_list_rows(monkeypatch, ids)
    _run_list()
    out = capsys.readouterr().out
    assert out.count(_MARKER) == 1
    assert experimental_notice(ids) in out


def test_mission_list_alias_prints_the_same_notice(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    ids = [MISSION_TYPE_RESEARCH]
    _patch_list_rows(monkeypatch, ids)
    with pytest.raises(typer.Exit):
        mission_type.list_mission_types(json_output=False)
    assert experimental_notice(ids) in capsys.readouterr().out


def test_list_prints_no_notice_without_experimental_types(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _patch_list_rows(monkeypatch, [MISSION_TYPE_SOFTWARE_DEV])
    _run_list()
    assert _MARKER not in capsys.readouterr().out


def test_list_json_output_is_unchanged_and_carries_no_notice(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import json

    _patch_list_rows(monkeypatch, [MISSION_TYPE_RESEARCH])
    _run_list(json_output=True)
    captured = capsys.readouterr()
    assert _MARKER not in captured.out + captured.err
    assert [row["id"] for row in json.loads(captured.out + captured.err)] == [MISSION_TYPE_RESEARCH]


# ---------------------------------------------------------------------------
# mission info / mission show
# ---------------------------------------------------------------------------


def _fake_legacy_mission(name: str) -> Any:
    empty = SimpleNamespace(required=[], optional=[])
    config = SimpleNamespace(
        workflow=SimpleNamespace(phases=[]),
        artifacts=empty,
        validation=SimpleNamespace(checks=[]),
        paths={},
        mcp_tools=None,
    )
    return SimpleNamespace(name=f"{name.title()} Kitty", domain=name, version="1", path=Path("/nonexistent") / name, description="", config=config)


@pytest.mark.parametrize(
    ("name", "expect_notice"),
    [(MISSION_TYPE_RESEARCH, True), (MISSION_TYPE_DOCUMENTATION, True), (MISSION_TYPE_SOFTWARE_DEV, False)],
)
def test_info_notice_follows_the_experimental_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, expect_notice: bool
) -> None:
    monkeypatch.setattr(mission_type, "get_project_root_or_exit", lambda: tmp_path)
    monkeypatch.setattr(mission_type, "get_mission_by_name", lambda n, _k: _fake_legacy_mission(n))
    mission_type.info_cmd(mission_name=name)
    out = capsys.readouterr().out
    assert (_MARKER in out) is expect_notice
    if expect_notice:
        assert experimental_notice([name]) in out


def test_show_prints_notice_for_experimental_type(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import charter.activation.mission_type_profiles as profiles

    fake_mt = SimpleNamespace(id=MISSION_TYPE_RESEARCH, display_name="Research", extends=None, action_sequence=["specify"])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(profiles, "existing_mission_types", lambda _root: [MISSION_TYPE_RESEARCH])
    monkeypatch.setattr(profiles, "resolve_mission_type_context", lambda _root, mission_type: SimpleNamespace(action_sequence=["specify"], template_set={}))
    monkeypatch.setattr(charter_mission_type, "resolve_layered_roster", lambda _root: {MISSION_TYPE_RESEARCH: fake_mt})
    monkeypatch.setattr(charter_mission_type, "resolve_mission_type_source_layer", lambda _id, _root: "built-in")
    with pytest.raises(typer.Exit):
        mission_type.show_mission_type(mission_type_id=MISSION_TYPE_RESEARCH, json_output=False)
    assert experimental_notice([MISSION_TYPE_RESEARCH]) in capsys.readouterr().out
    with pytest.raises(typer.Exit):
        mission_type.show_mission_type(mission_type_id=MISSION_TYPE_RESEARCH, json_output=True)
    captured = capsys.readouterr()
    assert _MARKER not in captured.out + captured.err


# ---------------------------------------------------------------------------
# spec-kitty next (B8)
# ---------------------------------------------------------------------------


def _mission_dir(tmp_path: Path, mission_type: str) -> Path:
    mission_dir = tmp_path / "kitty-specs" / "m"
    mission_dir.mkdir(parents=True)
    (mission_dir / "meta.json").write_text(f'{{"mission_type": "{mission_type}"}}', encoding="utf-8")
    return mission_dir


@pytest.mark.parametrize("chosen", [MISSION_TYPE_RESEARCH, MISSION_TYPE_DOCUMENTATION])
def test_next_prints_notice_for_experimental_mission(tmp_path: Path, capsys: pytest.CaptureFixture[str], chosen: str) -> None:
    from specify_cli.cli.commands import next_cmd

    owned: Any = SimpleNamespace(mission_dir=_mission_dir(tmp_path, chosen))
    next_cmd._maybe_emit_experimental_notice("m", tmp_path, False, owned=owned)
    out = capsys.readouterr().out
    assert _MARKER in out
    assert chosen in out


def test_next_prints_no_notice_for_software_dev(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from specify_cli.cli.commands import next_cmd

    owned: Any = SimpleNamespace(mission_dir=_mission_dir(tmp_path, MISSION_TYPE_SOFTWARE_DEV))
    next_cmd._maybe_emit_experimental_notice("m", tmp_path, False, owned=owned)
    assert _MARKER not in capsys.readouterr().out


def test_next_json_prints_no_notice(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from specify_cli.cli.commands import next_cmd

    owned: Any = SimpleNamespace(mission_dir=_mission_dir(tmp_path, MISSION_TYPE_RESEARCH))
    next_cmd._maybe_emit_experimental_notice("m", tmp_path, True, owned=owned)
    captured = capsys.readouterr()
    assert _MARKER not in captured.out + captured.err
