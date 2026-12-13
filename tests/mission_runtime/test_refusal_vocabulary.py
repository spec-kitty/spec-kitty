"""The resolution refusals have one definition, whichever path names them.

``mission_runtime`` owns ``StatusReadPathNotFound`` and
``MissionSelectorAmbiguous``. The older import paths re-export them, so an
``except`` clause written against any path catches a refusal raised through
any other, including the two coordination subclasses.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import mission_runtime
from mission_runtime import refusals
from specify_cli.coordination import surface_resolver
from specify_cli.missions import _read_path_resolver

pytestmark = [pytest.mark.unit, pytest.mark.fast]


def test_every_import_path_names_the_same_classes() -> None:
    assert mission_runtime.StatusReadPathNotFound is refusals.StatusReadPathNotFound
    assert mission_runtime.MissionSelectorAmbiguous is refusals.MissionSelectorAmbiguous
    assert _read_path_resolver.StatusReadPathNotFound is mission_runtime.StatusReadPathNotFound
    assert surface_resolver.StatusReadPathNotFound is mission_runtime.StatusReadPathNotFound
    assert _read_path_resolver.MissionSelectorAmbiguous is mission_runtime.MissionSelectorAmbiguous


def test_error_codes_are_unchanged() -> None:
    assert mission_runtime.StatusReadPathNotFound.error_code == "STATUS_READ_PATH_NOT_FOUND"
    assert mission_runtime.MissionSelectorAmbiguous.error_code == "MISSION_AMBIGUOUS_SELECTOR"


def test_a_coordination_refusal_is_caught_through_the_package_root(tmp_path: Path) -> None:
    """A handler naming the root type catches the coordination subclass, with its own code."""
    with pytest.raises(mission_runtime.StatusReadPathNotFound) as caught:
        raise surface_resolver.CoordinationWorktreeUnmaterialized(
            repo_root=tmp_path,
            mission_slug="demo",
            mid8="01ABCDEF",
            coordination_branch="",
            coord_candidate=tmp_path / "coord",
            primary_candidate=tmp_path / "primary",
        )
    assert caught.value.error_code == "COORDINATION_WORKTREE_UNMATERIALIZED"
    assert caught.value.mission_slug == "demo"


def test_ambiguous_selector_message_names_the_candidates() -> None:
    refusal = mission_runtime.MissionSelectorAmbiguous(handle="07", candidates=["07-a", "07-b"])
    assert refusal.handle == "07"
    assert "07-a, 07-b" in str(refusal)
