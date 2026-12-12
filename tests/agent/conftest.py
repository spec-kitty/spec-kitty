"""Shared fixtures for ``tests/agent`` integration tests.

The narrower ``tests/agent/cli/commands/conftest.py`` still stubs
additional things (the M7 teamspace gate). Both layers apply via
pytest's nested-conftest autouse-fixture composition.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests._support.charter_warning import rearmed_charter_warning


@pytest.fixture(autouse=True)
def _rearm_charter_ambient_warning() -> Iterator[None]:
    """Re-arm the once-per-process charter warning around each test (#5714; see tests/_support/charter_warning.py)."""
    with rearmed_charter_warning():
        yield
