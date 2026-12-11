"""Opt-in to the gated experimental orchestrator-api verbs (B6', DL10).

``orchestrator-api consolidate-mission`` refuses before any repository read
unless ``SPEC_KITTY_ORCHESTRATOR_EXPERIMENTAL`` is truthy. A suite that tests
the verb's own behaviour declares :func:`orchestrator_experimental_opt_in`
(``pytest.mark.usefixtures("orchestrator_experimental_opt_in")``); the set
variable reaches subprocesses too. The gate itself is tested without it
(``tests/specify_cli/orchestrator_api/test_experimental_gate.py``).

This module is a pytest plugin, registered by the root ``tests/conftest.py``
through ``pytest_plugins``.
"""

from __future__ import annotations

import pytest

#: The opt-in's name is part of the contract (contract 1.36.0), so it is spelled here, not imported.
OPT_IN_ENV = "SPEC_KITTY_ORCHESTRATOR_EXPERIMENTAL"


@pytest.fixture
def orchestrator_experimental_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """Set the experimental opt-in for this test."""
    monkeypatch.setenv(OPT_IN_ENV, "1")
