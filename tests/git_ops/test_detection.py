"""Tests for git availability detection."""

from collections.abc import Iterator
from unittest.mock import patch

import pytest

from specify_cli.core.vcs import is_git_available

pytestmark = pytest.mark.fast


@pytest.fixture(autouse=True)
def clear_cache() -> Iterator[None]:
    """``is_git_available`` is cached; clear it around each test."""
    is_git_available.cache_clear()
    yield
    is_git_available.cache_clear()


def test_is_git_available() -> None:
    """Git is installed in any development environment."""
    assert is_git_available() is True


def test_is_git_available_with_missing_binary() -> None:
    """A missing git binary reads as not available."""
    with patch("specify_cli.core.vcs.detection.shutil.which", return_value=None):
        assert is_git_available() is False
