"""The placement seam's one "has this Mission landed" reader (ADR 2026-11-06-2, ADR 2026-11-06-3).

A Mission has *landed* once ``consolidate`` recorded its landing on the target branch. Two
consumers read that one signal and must never disagree:

* the status read door (``specify_cli.status.read_surface``), whose ``CONSOLIDATED_TARGET``
  source is checked before any coordination probe, so a coordination branch torn down by
  consolidation never reads as ``CoordinationBranchDeleted``;
* the PRIMARY placement of a ``topology_source: default`` Mission (FR-061), which stays on the
  Mission topic branch until this reader answers ``True``.

Today the record is the live merge marker (``merged_at`` in the PRIMARY ``meta.json``,
reopen-aware), the same marker the status surface resolver has used for its merged arm. It is
written by ``consolidation.baseline.record_baseline_merge_commit`` beside
``baseline_merge_commit``. Mission WP14 fixes the record consolidate writes for the landing; it
changes only the body of :func:`mission_has_landed`, never its callers, so no second "landed"
signal can appear.

It also owns where consolidate keeps its open transaction record
(:func:`consolidation_runtime_dir`, ``.kittify/runtime/merge/<mission_id>/state.json``), so the
lifecycle-phase probe can tell consolidate's own late-bookkeeping window apart from a
consolidation that has closed (#8149) without importing the consolidation package, which sits
above this layer. ``specify_cli.consolidation.workspace`` delegates its runtime-dir layout here.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import ParamSpec, TypeVar

__all__ = [
    "CONSOLIDATION_RECORD_FILENAME",
    "consolidation_run",
    "consolidation_run_in_progress",
    "consolidation_record_open",
    "consolidation_runtime_dir",
    "mission_has_landed",
]

_P = ParamSpec("_P")
_R = TypeVar("_R")

#: #8149: set while a ``consolidate`` run executes in this process (:func:`consolidation_run`).
_CONSOLIDATION_RUN_ACTIVE: ContextVar[bool] = ContextVar("spec_kitty_consolidation_run_active", default=False)


def consolidation_run(func: Callable[_P, _R]) -> Callable[_P, _R]:
    """Mark a consolidate entry point's whole run as consolidation's open window (#8149).

    The transaction record opens only at the claim, but a run's earlier steps (preflight, the
    coord-strand heal, a re-run that finishes a refused teardown) still integrate the
    coordination branch, so the lifecycle-phase probe reads CONSOLIDATING for the run's whole
    duration. Applied to the CLI executor and the orchestrator-api consolidation entry point.
    """

    @functools.wraps(func)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        token = _CONSOLIDATION_RUN_ACTIVE.set(True)
        try:
            return func(*args, **kwargs)
        finally:
            _CONSOLIDATION_RUN_ACTIVE.reset(token)

    return wrapper


def consolidation_run_in_progress() -> bool:
    """True while a :func:`consolidation_run`-marked entry point executes in this process."""
    return _CONSOLIDATION_RUN_ACTIVE.get()


#: The file name of consolidate's transaction record inside :func:`consolidation_runtime_dir`.
CONSOLIDATION_RECORD_FILENAME = "state.json"


def consolidation_runtime_dir(mission_id: str, repo_root: Path) -> Path:
    """The per-Mission consolidate runtime directory: ``<repo_root>/.kittify/runtime/merge/<mission_id>``.

    The one home of this layout; ``specify_cli.consolidation.workspace.get_merge_runtime_dir``
    delegates to it.
    """
    return repo_root / ".kittify" / "runtime" / "merge" / mission_id


def consolidation_record_open(mission_id: str, repo_root: Path) -> bool:
    """True while consolidate's transaction record for *mission_id* exists.

    consolidate writes the record at its claim and clears it as its last step, after cleanup.
    While it exists, the run (or a ``consolidate --resume`` of an interrupted run) still
    projects the coordination branch onto the target. Presence is the signal: an unreadable
    record still names an unfinished consolidation (the same rule as
    ``issue_verdict._resume_pending``).
    """
    return (consolidation_runtime_dir(mission_id, repo_root) / CONSOLIDATION_RECORD_FILENAME).is_file()


def mission_has_landed(primary_dir: Path) -> bool:
    """True when the Mission whose PRIMARY ``meta.json`` lives in *primary_dir* has landed.

    Non-raising: a missing or corrupt ``meta.json`` (or an unreadable post-merge event log)
    answers ``False``, so the caller falls through to its ordinary source decision and the
    fail-closed meta readers keep the corruption verdict.
    """
    from specify_cli.core.paths import MissionMetaReadError
    from specify_cli.status import StoreError, is_mission_merged

    if not (primary_dir / "meta.json").is_file():
        return False
    try:
        return bool(is_mission_merged(primary_dir))
    except (StoreError, MissionMetaReadError):
        return False
