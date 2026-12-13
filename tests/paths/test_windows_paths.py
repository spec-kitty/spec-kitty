"""Tests for RuntimeRoot and get_runtime_root() platform dispatch."""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from specify_cli.paths import RuntimeRoot, get_runtime_config_toml_path, get_runtime_root


pytestmark = [pytest.mark.unit, pytest.mark.fast]


def test_get_runtime_root_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("kernel.paths.is_windows", lambda: True)
    fake_localappdata = tmp_path / "LocalAppData"
    with patch(
        "platformdirs.user_data_dir",
        return_value=str(fake_localappdata / "spec-kitty"),
    ):
        root = get_runtime_root()
    assert root.platform == "win32"
    assert root.base == fake_localappdata / "spec-kitty"
    assert root.auth_dir == root.base / "auth"
    assert root.tracker_dir == root.base / "tracker"
    assert root.cache_dir == root.base / "cache"


def test_get_runtime_root_on_windows_falls_back_when_platformdirs_breaks(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("kernel.paths.is_windows", lambda: True)
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: tmp_path / "home"))
    with patch(
        "platformdirs.user_data_dir",
        side_effect=ImportError("ctypes HRESULT unavailable"),
    ):
        root = get_runtime_root()
    assert root.platform == "win32"
    assert root.base == tmp_path / "home" / ".spec-kitty"


def test_get_runtime_root_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    root = get_runtime_root()
    assert root.platform == "linux"
    assert root.base == Path.home() / ".spec-kitty"


def test_get_runtime_root_on_darwin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    root = get_runtime_root()
    assert root.platform == "darwin"
    assert root.base == Path.home() / ".spec-kitty"


def test_runtime_root_is_frozen() -> None:
    root = get_runtime_root()
    assert dataclasses.is_dataclass(root)
    # Attempting mutation must raise FrozenInstanceError
    with pytest.raises(dataclasses.FrozenInstanceError):
        root.base = Path("/nonexistent/other")  # type: ignore[misc]


def test_get_runtime_config_toml_path_is_the_one_canonical_derivation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """DIRECTIVE_044: every "config.toml path" consumer derives from this one
    helper instead of re-deriving ``get_runtime_root().base / "config.toml"``
    independently. (The hosted consumers this once enumerated --
    ``hosted_posture``/``auth`` and the retired-target migration -- were removed
    with the hosted surfaces by #6164.)"""
    monkeypatch.setenv("SPEC_KITTY_HOME", str(tmp_path))
    assert get_runtime_config_toml_path() == tmp_path / "config.toml"
    assert get_runtime_config_toml_path() == get_runtime_root().base / "config.toml"
