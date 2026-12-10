"""Tests take their ``SPEC_KITTY_HOME`` from the ``canonical_home`` fixture (#3121).

Forty tests once each carried their own copy of the same pin,
``monkeypatch.setenv("SPEC_KITTY_HOME", str(tmp_path / "home"))``, and the copies drifted apart.
They were folded into one fixture, ``tests/conftest.py::canonical_home``. This gate keeps the
copies from coming back: across ``tests/``, the only definition with the fixture's shape is
that fixture.

The shape the scan sees is a definition that takes ``tmp_path`` and ``monkeypatch`` (its own
parameters or an enclosing definition's) and writes ``SPEC_KITTY_HOME`` with a value that
resolves to ``tmp_path / "home"``. It is a check against copying the idiom, not a ban on every
way of setting the variable: a write keyed through a constant, a ``monkeypatch`` parameter under
another name, ``patch.dict`` or a raw ``os.environ`` write in a definition without
``monkeypatch`` is not seen here. A test that needs a different home (another directory, a real
``HOME`` layout) is not a copy of the fixture and is not flagged.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tests.architectural import _home_pin_scan as scan

pytestmark = [pytest.mark.architectural]

TESTS_ROOT = Path(__file__).resolve().parents[1]

#: The one definition allowed to pin the variable to ``tmp_path / "home"``.
OWNER = ("conftest.py", "canonical_home")

#: Spellings of a hand-rolled copy that the scan must see.
HAND_ROLLED = {
    "setenv": """
def test_x(tmp_path, monkeypatch):
    monkeypatch.setenv("SPEC_KITTY_HOME", str(tmp_path / "home"))
""",
    "setenv through a local": """
def test_x(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("SPEC_KITTY_HOME", str(home))
""",
    "a private fixture": """
import pytest

@pytest.fixture
def my_home(tmp_path, monkeypatch):
    monkeypatch.setenv("SPEC_KITTY_HOME", str(tmp_path / "home"))
""",
    "environ assignment": """
import os

def test_x(tmp_path, monkeypatch):
    os.environ["SPEC_KITTY_HOME"] = str(tmp_path / "home")
""",
    "f-string": """
def test_x(tmp_path, monkeypatch):
    monkeypatch.setenv("SPEC_KITTY_HOME", f"{tmp_path}/home")
""",
    "os.path.join": """
import os

def test_x(tmp_path, monkeypatch):
    monkeypatch.setenv("SPEC_KITTY_HOME", os.path.join(tmp_path, "home"))
""",
    "beside the fixture": """
def test_x(canonical_home, tmp_path, monkeypatch):
    monkeypatch.setenv("SPEC_KITTY_HOME", str(tmp_path / "home"))
""",
}

#: Code that is not a copy of the fixture.
NOT_A_COPY = {
    "another directory": """
def test_x(tmp_path, monkeypatch):
    monkeypatch.setenv("SPEC_KITTY_HOME", str(tmp_path / "elsewhere"))
""",
    "uses the fixture": """
import os

def test_x(canonical_home, tmp_path):
    assert os.environ["SPEC_KITTY_HOME"]
""",
    "another variable": """
def test_x(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
""",
}


def _planted(tmp_path: Path, source: str) -> Path:
    package = tmp_path / "tree" / "pkg"
    package.mkdir(parents=True)
    (package / "test_planted.py").write_text(source, encoding="utf-8")
    return tmp_path / "tree"


def test_only_the_canonical_fixture_pins_the_home_to_tmp_path_home() -> None:
    found = {(member.relpath, member.key[1]): member.lineno for member in scan.discover(TESTS_ROOT)}
    extra = sorted(f"tests/{relpath}:{lineno} in {name}" for (relpath, name), lineno in found.items() if (relpath, name) != OWNER)
    assert not extra, (
        'These definitions pin SPEC_KITTY_HOME to tmp_path / "home" themselves. '
        "Request the `canonical_home` fixture instead and delete the pin:\n  " + "\n  ".join(extra)
    )
    assert OWNER in found, "tests/conftest.py::canonical_home no longer pins SPEC_KITTY_HOME; the scan or the fixture changed"


@pytest.mark.parametrize("spelling", sorted(HAND_ROLLED))
def test_the_scan_sees_a_hand_rolled_copy(tmp_path: Path, spelling: str) -> None:
    members = scan.discover(_planted(tmp_path, HAND_ROLLED[spelling]))
    assert [member.relpath for member in members] == ["pkg/test_planted.py"]


@pytest.mark.parametrize("case", sorted(NOT_A_COPY))
def test_the_scan_leaves_other_code_alone(tmp_path: Path, case: str) -> None:
    assert scan.discover(_planted(tmp_path, NOT_A_COPY[case])) == set()


def test_the_fixture_pins_the_variable_and_creates_the_directory(canonical_home: None, tmp_path: Path) -> None:
    """The expected path is computed here, not read back from the fixture."""
    expected = tmp_path / "home"
    assert os.environ[scan.NEEDLE] == str(expected)
    assert expected.is_dir()


def test_the_fixture_is_opt_in(tmp_path: Path) -> None:
    """A test that does not request the fixture keeps the home its suite gave it."""
    assert os.environ.get(scan.NEEDLE) != str(tmp_path / "home")
