"""Acceptance-not-recorded refusal for every consolidate (#8241).

``consolidate`` lands a Mission onto its target. Before this check it never read the acceptance
record, so a Mission whose ``accept`` never ran (``meta.json`` with no ``accepted_at``) landed with
exit 0 and "Reconciliation verified". One verdict, read by the entry preflight, the ``--dry-run``
forecast and ``orchestrator-api consolidate-mission``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from specify_cli.coordination.types import Refused

#: The Mission has no recorded acceptance (``meta.json`` ``accepted_at`` is absent or empty).
ACCEPTANCE_NOT_RECORDED = "ACCEPTANCE_NOT_RECORDED"


def acceptance_not_recorded_refusal(main_repo: Path, mission_slug: str, *, target_branch: str | None = None) -> Refused | None:
    """``ACCEPTANCE_NOT_RECORDED`` when the Mission's acceptance was never recorded, else ``None``.

    Read from the ``meta.json`` ``accept`` writes into (:func:`specify_cli.acceptance.accept_record_dir`),
    through the fail-closed reader (:func:`specify_cli.core.paths.load_meta_fail_closed`). Every recorder sets
    a non-empty ``accepted_at`` there: ``spec-kitty accept`` in ``local`` and ``pr`` mode (lenient and
    strict alike) and ``orchestrator-api accept-mission``. ``accept --mode checklist`` records
    nothing, so it does not count.

    Refused when no merge record exists and ``meta.json`` there:

    - has no non-empty ``accepted_at`` and no non-empty ``merged_at``;
    - cannot be read or decoded (corrupt, not an object): fail closed, no acceptance can be read.

    Not refused (``None``):

    - an ``accepted_at`` that is a non-empty string;
    - a non-empty ``merged_at``: the Mission's landing is already recorded, and a Mission
      consolidated before this check is not disturbed;
    - a merge record for the Mission exists (a ``--resume``, or a re-run after an interrupted or
      failed attempt): that run passed or predates this check, and the record's own recovery
      (``--resume`` / ``--abort``) owns it, so nothing in flight is stranded. Found by the
      executor's own lookup (every candidate key, then the stored slug), and a record that cannot
      be read counts as present;
    - the Mission's placement cannot be resolved (``ActionContextError`` / ``StatusReadPathNotFound``,
      such as a deleted coordination branch), or ``meta.json`` is **absent** from the directory it
      resolves to (the checkout does not hold the Mission's metadata, such as ``main`` checked out
      while it lives on the Mission branch). An absent file is not a record that acceptance is
      missing: the Mission may be accepted on the branch that holds it. The placement seam refuses
      that case with its own code (``PLANNING_CHECKOUT_MISSING`` / ``MISSION_METADATA_*``, since #8176),
      which names the branch to check out.

    *target_branch* names the destination in the message; when ``None`` it is read from ``meta.json``.
    Acceptance recorded before later work-package transitions still counts; freshness is not judged
    here. Read-only.
    """
    from mission_runtime import ActionContextError, StatusReadPathNotFound
    from specify_cli.acceptance import accept_record_dir
    from specify_cli.coordination.types import Refused
    from specify_cli.core.paths import MissionMetaReadError, load_meta_fail_closed

    try:
        record_dir = accept_record_dir(main_repo, mission_slug)
    except (ActionContextError, StatusReadPathNotFound):
        return None
    meta: dict[str, object] = {}
    try:
        loaded = load_meta_fail_closed(record_dir)
        if loaded is None:
            return None
        reason = "meta.json has no accepted_at"
        meta = loaded
    except (MissionMetaReadError, OSError, ValueError) as exc:
        reason = f"its meta.json cannot be read: {exc}"
    if _non_empty(meta.get("accepted_at")) or _non_empty(meta.get("merged_at")):
        return None
    if _merge_record_exists(main_repo, mission_slug):
        return None
    recorded_target = meta.get("target_branch")
    destination = target_branch or (recorded_target if isinstance(recorded_target, str) and recorded_target else "its target branch")
    return Refused(
        error_code=ACCEPTANCE_NOT_RECORDED,
        message=f"Mission '{mission_slug}' has no recorded acceptance ({reason}), so it is not consolidated onto '{destination}'.",
        destination_ref=destination,
        next_step=(
            f"Run `spec-kitty accept --mission {mission_slug}`, then re-run consolidate. A Mission already landed through a "
            f"pull request merge commit is accepted with `spec-kitty accept --mission {mission_slug} --mode pr --merge-commit <sha>`."
        ),
    )


def _non_empty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _merge_record_exists(main_repo: Path, mission_slug: str) -> bool:
    """Whether the executor would find a merge record for the Mission (its own lookup, ``resolve``)."""
    from specify_cli.consolidation.resolve import _load_merge_state_entry_for_mission
    from specify_cli.consolidation.state import ConsolidationStateReadError

    try:
        return _load_merge_state_entry_for_mission(main_repo, mission_slug) is not None
    except (ConsolidationStateReadError, OSError, ValueError):
        return True
