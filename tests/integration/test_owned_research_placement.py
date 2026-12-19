"""Red-first regression: ``spec-kitty research`` must honour the owned checkout.

Issue #5882 (owned-single-branch analog of the coord-topology #2683): the
``research`` command has **no owned selector** and resolves its project/mission
root through ``find_repo_root`` / ``get_project_root_or_exit``, both of which
follow a linked owned checkout's ``.git`` pointer back to the PRIMARY repo root.
Run from an owned single-branch checkout, ``research`` therefore either

* scaffolds its four assets (``research.md``, ``data-model.md``, the two research
  CSV stubs) into the PRIMARY ``kitty-specs/<slug>/`` when the primary holds a
  (stale) same-slug copy -- silently redirecting authoring into an unowned,
  dirty primary; or
* refuses ``Mission not found`` when the primary has no copy -- the owned mission
  is simply unreachable by ``research``.

Every sibling owned-single-branch lifecycle/authoring command (``setup-plan``,
``record-analysis``, ``check-prerequisites``, ``decision``, ``map-requirements``,
``finalize-tasks``, ``charter generate``) already threads a validated
``OwnedCheckout`` through to its writes (PR #6002, #5277). ``research`` was never
wired. These tests reproduce the gap through the REAL ``research`` entry point
and pin the target behaviour:

1. ``research --mission <handle> --owned-checkout <P>`` is accepted and scaffolds
   into ``P/kitty-specs/<slug>/`` -- never into R (pre-fix: ``No such option:
   --owned-checkout``, exit 2).
2. ``research --mission <handle>`` run from inside an owned checkout auto-adopts
   that checkout (mirroring ``record-analysis`` / ``setup-plan``) and leaves R
   byte-for-byte unchanged even when R holds a stale same-slug copy (pre-fix: the
   four assets land in R).

Discipline: driven through the pre-existing ``research`` command with REAL root
resolution (``find_repo_root`` is NOT patched), so the production worktree->
primary walk is exercised. The shipped research templates are seeded under
``<root>/.kittify/templates/`` (the canonical resolver's LEGACY tier) in both R
and P so the scaffold actually writes -- #4926 otherwise suppresses a 0-byte
fabrication when no template resolves, which would mask placement. (Since
core-consumes-only the templates come only from the Mission's recorded
definition, so the fixture records the pinned research definition instead.)
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import pytest
import typer
from typer.testing import CliRunner

from runtime.next.mission_definition import FROZEN_DEFINITION_DIRNAME
from specify_cli.cli.commands import research as research_mod
from tests._support.mission_definition import PINNED_DEFINITIONS, record_mission_type
from tests.integration.conftest import OwnedCheckouts

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.regression]

_RESEARCH_ASSETS = (
    Path("research.md"),
    Path("data-model.md"),
    Path("research") / "evidence-log.csv",
    Path("research") / "source-register.csv",
)


def _record_research_definition(mission_dir: Path, *, commit: bool) -> None:
    """Make ``mission_dir`` a research Mission whose recorded definition carries the research templates.

    ``research`` scaffolds only from the Mission's recorded definition (FR-003), so
    a recorded research definition is what lets the scaffold actually write --
    #4926 otherwise suppresses a 0-byte fabrication when no template resolves,
    which would mask placement.
    """
    shutil.rmtree(mission_dir / FROZEN_DEFINITION_DIRNAME, ignore_errors=True)
    record_mission_type(mission_dir, "research")
    if commit:
        root = mission_dir.parents[1]
        subprocess.run(["git", "add", "-A", str(mission_dir)], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "record the research definition"], cwd=root, check=True)


_PINNED_RESEARCH_TEMPLATE = PINNED_DEFINITIONS / "research" / "templates" / "research-template.md"


def _invoke_research(args: list[str], *, cwd: Path, home: Path) -> object:
    """Run the REAL ``research`` command with real root resolution from ``cwd``."""
    app = typer.Typer()
    app.command(name="research")(research_mod.research)
    runner = CliRunner()
    with (
        contextlib.chdir(cwd),
        mock.patch.dict(
            os.environ,
            {"SPEC_KITTY_HOME": str(home), "HOME": str(home)},
        ),
    ):
        return runner.invoke(app, args, catch_exceptions=False)


def test_research_accepts_owned_checkout_and_scaffolds_into_owned(
    owned_checkouts: OwnedCheckouts,
    r_snapshot,  # type: ignore[no-untyped-def]
    tmp_path: Path,
) -> None:
    """``research --owned-checkout P`` scaffolds into P and never touches R."""
    r_root = owned_checkouts.repository_root
    p_root = owned_checkouts.owned_root
    _record_research_definition(owned_checkouts.mission_dir, commit=True)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)

    before = r_snapshot.take()
    result = _invoke_research(
        ["--mission", owned_checkouts.mission_slug, "--owned-checkout", str(p_root)],
        cwd=r_root,
        home=home,
    )

    assert result.exit_code == 0, result.output
    owned_mission_dir = p_root / "kitty-specs" / owned_checkouts.mission_slug
    for rel in _RESEARCH_ASSETS:
        assert (owned_mission_dir / rel).exists(), f"{rel} not scaffolded into the owned checkout"
    assert (owned_mission_dir / "research.md").read_bytes() == _PINNED_RESEARCH_TEMPLATE.read_bytes()
    # R must be byte-for-byte unchanged: no research artifacts, no stray mission dir.
    r_snapshot.assert_unchanged(before, r_snapshot.take())


def test_research_from_owned_cwd_does_not_redirect_into_dirty_primary(
    owned_checkouts: OwnedCheckouts,
    stale_root_copy: Callable[..., Path],
    r_snapshot,  # type: ignore[no-untyped-def]
    tmp_path: Path,
) -> None:
    """Flagless ``research`` run from inside P auto-adopts P; R's stale copy is untouched."""
    p_root = owned_checkouts.owned_root
    # R now holds a same-slug, filled-plan research copy the scaffold could redirect into.
    _record_research_definition(stale_root_copy(), commit=False)
    _record_research_definition(owned_checkouts.mission_dir, commit=True)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)

    before = r_snapshot.take()
    result = _invoke_research(
        ["--mission", owned_checkouts.mission_slug],
        cwd=p_root,
        home=home,
    )

    assert result.exit_code == 0, result.output
    # The owned checkout received the artifacts...
    owned_mission_dir = p_root / "kitty-specs" / owned_checkouts.mission_slug
    assert (owned_mission_dir / "research.md").exists()
    # ...the operator is told R's copy is stale, like every sibling owned command...
    assert "holds a stale copy of mission" in " ".join(result.output.split()), result.output
    # ...and the dirty primary was never written into.
    r_snapshot.assert_unchanged(before, r_snapshot.take())


def test_research_owned_checkout_without_mission_reports_missing_mission(
    owned_checkouts: OwnedCheckouts,
    r_snapshot,  # type: ignore[no-untyped-def]
    tmp_path: Path,
) -> None:
    """``--owned-checkout P`` with no ``--mission`` refuses naming ``--mission`` and writes nothing."""
    p_root = owned_checkouts.owned_root
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)

    before = r_snapshot.take()
    result = _invoke_research(
        ["--owned-checkout", str(p_root)],
        cwd=owned_checkouts.repository_root,
        home=home,
    )

    assert result.exit_code == 1
    assert "requires an explicit --mission" in result.output, result.output
    for rel in _RESEARCH_ASSETS:
        assert not (p_root / "kitty-specs" / owned_checkouts.mission_slug / rel).exists()
    r_snapshot.assert_unchanged(before, r_snapshot.take())


def test_research_explicit_owned_checkout_wins_over_stale_root_copy(
    owned_checkouts: OwnedCheckouts,
    stale_root_copy: Callable[..., Path],
    r_snapshot,  # type: ignore[no-untyped-def]
    tmp_path: Path,
) -> None:
    """Run from R with ``--owned-checkout P`` while R holds a stale copy: only P is written."""
    r_root = owned_checkouts.repository_root
    p_root = owned_checkouts.owned_root
    _record_research_definition(stale_root_copy(), commit=False)
    _record_research_definition(owned_checkouts.mission_dir, commit=True)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)

    before = r_snapshot.take()
    result = _invoke_research(
        ["--mission", owned_checkouts.mission_slug, "--owned-checkout", str(p_root)],
        cwd=r_root,
        home=home,
    )

    assert result.exit_code == 0, result.output
    owned_mission_dir = p_root / "kitty-specs" / owned_checkouts.mission_slug
    for rel in _RESEARCH_ASSETS:
        assert (owned_mission_dir / rel).exists(), f"{rel} not scaffolded into the owned checkout"
    r_snapshot.assert_unchanged(before, r_snapshot.take())


def test_research_refuses_repository_root_as_owned_checkout_without_writing(
    owned_checkouts: OwnedCheckouts,
    r_snapshot,  # type: ignore[no-untyped-def]
    tmp_path: Path,
) -> None:
    """``--owned-checkout R`` is refused before any write in R or P."""
    r_root = owned_checkouts.repository_root
    p_root = owned_checkouts.owned_root
    _record_research_definition(owned_checkouts.mission_dir, commit=True)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    p_files_before = sorted(path.relative_to(p_root).as_posix() for path in p_root.rglob("*") if ".git" not in path.parts)

    before = r_snapshot.take()
    result = _invoke_research(
        ["--mission", owned_checkouts.mission_slug, "--owned-checkout", str(r_root)],
        cwd=r_root,
        home=home,
    )

    assert result.exit_code != 0
    for rel in _RESEARCH_ASSETS:
        assert not (r_root / "kitty-specs" / owned_checkouts.mission_slug / rel).exists()
    r_snapshot.assert_unchanged(before, r_snapshot.take())
    assert sorted(path.relative_to(p_root).as_posix() for path in p_root.rglob("*") if ".git" not in path.parts) == p_files_before
