"""Shared fixtures for ``tests/agent`` integration tests.

The narrower ``tests/agent/cli/commands/conftest.py`` still stubs
additional things (the M7 teamspace gate). Both layers apply via
pytest's nested-conftest autouse-fixture composition.
"""

from __future__ import annotations
