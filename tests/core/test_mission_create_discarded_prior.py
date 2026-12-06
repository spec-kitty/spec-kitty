"""A mission stamped by ``mission close --discard`` is abandoned for the create guard (#7961)."""

from __future__ import annotations

from pathlib import Path

import pytest

from specify_cli.core.mission_creation import MissionAlreadyExistsError
from specify_cli.mission_metadata import record_discard
from tests.core.test_mission_create_idempotency_guard import (
    _commit_spec,
    _create,
    _create_later,
    _init_git_repo,
)

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]


def test_discarded_prior_auto_allows_recreate_with_no_flag(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    first = _create(tmp_path, "discarded-mission-guard")
    _commit_spec(tmp_path, first.feature_dir)
    record_discard(first.feature_dir)

    second = _create_later(tmp_path, "discarded-mission-guard", after=first)

    assert second.feature_dir != first.feature_dir


def test_undiscarded_committed_prior_is_still_refused(tmp_path: Path) -> None:
    _init_git_repo(tmp_path)
    first = _create(tmp_path, "live-mission-guard")
    _commit_spec(tmp_path, first.feature_dir)

    with pytest.raises(MissionAlreadyExistsError):
        _create_later(tmp_path, "live-mission-guard", after=first)
