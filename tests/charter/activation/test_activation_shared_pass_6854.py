"""Activations that share one read pass give the same result as activations that do not (#6854).

A cascade walk hands one ``ResolutionPass`` to every activation so each kind's catalog is
parsed once for the whole walk. The pass is a read cache only: what gets activated, what is
written and what is reported must not depend on it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from charter.activation.invocation_context import ProjectContext
from charter.activation.kind_vocabulary import ResolutionPass
from charter.activation.pack_manager import ActiveCharterManager
from kernel.activation_ledger_store import activation_ledger_path

pytestmark = [pytest.mark.fast]


def _project(root: Path) -> ProjectContext:
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / ".kittify").mkdir()
    return ProjectContext(repo_root=root)


def _walk(ctx: ProjectContext, targets: list[tuple[str, str]], resolution_pass: ResolutionPass | None) -> list[tuple[list[str], list[str]]]:
    manager = ActiveCharterManager()
    outcomes = []
    for kind, artifact_id in targets:
        result = manager.activate(ctx, kind, artifact_id, only=True, resolution_pass=resolution_pass)
        outcomes.append((sorted(result.activated), sorted(result.deactivated)))
    return outcomes


def test_a_shared_pass_changes_neither_the_ledger_nor_the_results(tmp_path: Path) -> None:
    manager = ActiveCharterManager()
    probe = _project(tmp_path / "probe")
    targets = [(kind, artifact_id) for kind in ("tactic", "directive") for artifact_id in sorted(manager.list_available(probe, kind))[:3]]
    assert len(targets) == 6, "fixture invalid: the built-in pack ships fewer artifacts than this test walks"

    separate = _project(tmp_path / "separate")
    shared = _project(tmp_path / "shared")

    separate_outcomes = _walk(separate, targets, None)
    shared_outcomes = _walk(shared, targets, ResolutionPass())

    assert shared_outcomes == separate_outcomes
    ledger = activation_ledger_path(shared.require_repo_root())
    assert ledger.read_bytes() == activation_ledger_path(separate.require_repo_root()).read_bytes()
    assert b"activated_tactics" in ledger.read_bytes(), "fixture invalid: --only wrote no list to compare"


def test_an_unknown_id_is_refused_with_a_shared_pass_too(tmp_path: Path) -> None:
    ctx = _project(tmp_path / "project")
    shared = ResolutionPass()
    known = sorted(ActiveCharterManager().list_available(ctx, "tactic", resolution_pass=shared))[0]
    ActiveCharterManager().activate(ctx, "tactic", known, resolution_pass=shared)

    with pytest.raises(ValueError, match="no-such-tactic"):
        ActiveCharterManager().activate(ctx, "tactic", "no-such-tactic", resolution_pass=shared)
