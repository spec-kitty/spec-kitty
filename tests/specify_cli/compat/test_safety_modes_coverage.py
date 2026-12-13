"""Every ``doctor`` subcommand and every ``orchestrator-api`` verb is classified on purpose (#8132).

The compat gate blocks UNSAFE commands on a project with a stale schema or below the upgrade
floor. An unregistered ``doctor`` subcommand used to fall through to UNSAFE, which blocked
read-only diagnostics there. The ``orchestrator-api`` mutating-verb list had gone stale: it
named ``merge-mission``, a verb that no longer exists, and missed a dozen mutating verbs
(``consolidate-mission``, ``specify``, ``artifact-submit``, ...), which therefore passed the
gate as SAFE. These checks read the live typer apps, so a new subcommand or verb fails here
until someone classifies it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import typer
import typer.main

from specify_cli.cli.commands import doctor as doctor_module
from specify_cli.compat.safety import Safety, classify
from specify_cli.compat.safety_modes import (
    _DOCTOR_REPORT_SUBCOMMANDS,
    _ORCHESTRATOR_API_READ_ONLY_SUBCOMMANDS,
    _ORCHESTRATOR_API_UNSAFE_SUBCOMMANDS,
)
from specify_cli.orchestrator_api import commands as orchestrator_commands

pytestmark = [pytest.mark.unit, pytest.mark.fast]

#: Doctor subcommands with their own mode predicate, not the shared report rule.
_OWN_PREDICATE = {"mission-state", "sparse-checkout"}


def _names(app: typer.Typer) -> set[str]:
    return set(typer.main.get_group(app).commands)


def _invocation(*argv: str) -> SimpleNamespace:
    path = tuple(arg for arg in argv if not arg.startswith("-"))
    return SimpleNamespace(command_path=path, raw_args=argv)


def test_every_doctor_subcommand_is_classified() -> None:
    assert _names(doctor_module.app) == _DOCTOR_REPORT_SUBCOMMANDS | _OWN_PREDICATE


def test_every_orchestrator_api_verb_is_classified_exactly_once() -> None:
    assert not _ORCHESTRATOR_API_READ_ONLY_SUBCOMMANDS & _ORCHESTRATOR_API_UNSAFE_SUBCOMMANDS
    assert _names(orchestrator_commands.app) == _ORCHESTRATOR_API_READ_ONLY_SUBCOMMANDS | _ORCHESTRATOR_API_UNSAFE_SUBCOMMANDS


@pytest.mark.parametrize("flag", ["--fix", "--apply", "--prune", "--repair", "--close-stale"])
def test_a_doctor_writing_flag_is_unsafe(flag: str) -> None:
    assert classify(_invocation("doctor", "ops", flag)) is Safety.UNSAFE
    assert classify(_invocation("doctor", "workspaces", flag)) is Safety.UNSAFE


def test_a_doctor_report_is_safe() -> None:
    assert classify(_invocation("doctor", "env-file")) is Safety.SAFE
    assert classify(_invocation("doctor", "ops", "--json")) is Safety.SAFE


@pytest.mark.parametrize("verb", ["consolidate-mission", "specify", "artifact-submit", "open-decision", "next"])
def test_mutating_orchestrator_api_verbs_are_unsafe(verb: str) -> None:
    invocation = SimpleNamespace(command_path=("orchestrator-api",), raw_args=("orchestrator-api", verb, "--mission", "m"))
    assert classify(invocation) is Safety.UNSAFE


def test_read_only_orchestrator_api_verbs_stay_safe() -> None:
    invocation = SimpleNamespace(command_path=("orchestrator-api",), raw_args=("orchestrator-api", "mission-state", "--mission", "m"))
    assert classify(invocation) is Safety.SAFE


_READ_ONLY_REPORTS = [("charter", "status"), ("agent", "config", "list"), ("agent", "config", "status"), ("verify-setup",), ("service", "status")]


@pytest.mark.parametrize("path", _READ_ONLY_REPORTS, ids=" ".join)
def test_a_read_only_report_is_safe_only_where_the_project_is_readable(path: tuple[str, ...]) -> None:
    """Below the floor on a supported schema it runs; under a schema mismatch it stays blocked, as before."""
    invocation = SimpleNamespace(command_path=path, raw_args=path)
    assert classify(invocation, project_readable=True) is Safety.SAFE
    assert classify(invocation, project_readable=False) is Safety.UNSAFE
    assert classify(invocation) is Safety.UNSAFE


def test_an_unregistered_command_stays_unsafe_on_a_readable_project() -> None:
    invocation = SimpleNamespace(command_path=("charter", "lint"), raw_args=("charter", "lint"))
    assert classify(invocation, project_readable=True) is Safety.UNSAFE
