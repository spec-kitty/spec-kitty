"""Pydantic v2 payload models for retrospective runtime events.

The event-name registry is imported from ``spec_kitty_events`` when the 4.1+
surface is installed. A local fallback keeps the CLI importable if a downstream
test harness or package index temporarily supplies an older package; the
project lock pins the upstream 4.1+ registry for development and CI.

Source-of-truth: kitty-specs/mission-retrospective-learning-loop-01KQ6YEG/contracts/retrospective_events_v1.md
"""

from __future__ import annotations

import logging
from importlib import import_module
from pathlib import Path
from typing import Literal, cast

import ulid as _ulid_mod
from pydantic import BaseModel, ConfigDict

from kernel.clock import now_utc_iso
from specify_cli.retrospective.schema import ActorRef

logger = logging.getLogger(__name__)

try:
    _upstream_retrospective = import_module("spec_kitty_events.retrospective")
    _UPSTREAM_RETROSPECTIVE_EVENT_NAMES = cast(
        "frozenset[str] | None",
        getattr(_upstream_retrospective, "RETROSPECTIVE_EVENT_NAMES", None),
    )
except ImportError:  # pragma: no cover - exercised only with pre-4.1 package pins
    _UPSTREAM_RETROSPECTIVE_EVENT_NAMES = None

# ---------------------------------------------------------------------------
# Stable event name registry
# ---------------------------------------------------------------------------

_LOCAL_RETROSPECTIVE_EVENT_NAMES: frozenset[str] = frozenset(
    [
        "retrospective.requested",
        "retrospective.started",
        "retrospective.completed",
        "retrospective.skipped",
        "retrospective.failed",
        "retrospective.proposal.generated",
        "retrospective.proposal.applied",
        "retrospective.proposal.rejected",
    ]
)

RETROSPECTIVE_EVENT_NAMES: frozenset[str] = (
    _UPSTREAM_RETROSPECTIVE_EVENT_NAMES or _LOCAL_RETROSPECTIVE_EVENT_NAMES
)

# ---------------------------------------------------------------------------
# Payload models
# ---------------------------------------------------------------------------


class ProposalGeneratedPayload(BaseModel):
    """Payload for retrospective.proposal.generated event."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    kind: str
    record_path: str


class ProposalAppliedPayload(BaseModel):
    """Payload for retrospective.proposal.applied event."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    kind: str
    target_urn: str
    provenance_ref: str
    applied_by: ActorRef


class ProposalRejectedPayload(BaseModel):
    """Payload for retrospective.proposal.rejected event."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    kind: str
    reason: Literal["human_decline", "conflict", "stale_evidence", "invalid_payload"]
    detail: str
    rejected_by: ActorRef


# ---------------------------------------------------------------------------
# Emission helper
# ---------------------------------------------------------------------------


def _generate_ulid() -> str:
    """Generate a new ULID string."""
    return str(_ulid_mod.ULID())


def emit_retrospective_event(
    *,
    feature_dir: Path,
    mission_slug: str,
    mission_id: str,
    mid8: str,
    actor: ActorRef,
    event_name: str,
    payload: BaseModel,
) -> str:
    """Append a retrospective event to the mission's status.events.jsonl.

    Append-only. Sorted-key JSON. Returns the assigned event_id (ULID).

    Args:
        feature_dir: Path to the kitty-specs feature directory (contains
            status.events.jsonl).
        mission_slug: Human-readable mission slug.
        mission_id: Canonical ULID mission identity.
        mid8: First 8 chars of mission_id (convenience).
        actor: ActorRef identifying who emitted the event.
        event_name: One of RETROSPECTIVE_EVENT_NAMES.
        payload: Pydantic model instance for the event payload.

    Returns:
        The event_id (ULID string) assigned to the new event.

    Raises:
        ValueError: If event_name is not in RETROSPECTIVE_EVENT_NAMES.
    """
    if event_name not in RETROSPECTIVE_EVENT_NAMES:
        raise ValueError(
            f"Unknown retrospective event name {event_name!r}. "
            f"Must be one of: {sorted(RETROSPECTIVE_EVENT_NAMES)}"
        )

    event_id = _generate_ulid()
    at = now_utc_iso()

    envelope: dict[str, object] = {
        "actor": actor.model_dump(mode="json"),
        "at": at,
        "event_id": event_id,
        "event_name": event_name,
        "mid8": mid8,
        "mission_id": mission_id,
        "mission_slug": mission_slug,
        "payload": payload.model_dump(mode="json"),
    }

    events_path = feature_dir / "status.events.jsonl"
    events_path.parent.mkdir(parents=True, exist_ok=True)

    # fsm-write-path-integrity WP01 (FR-002, writer family 4): the append is
    # atomic (``append_raw_rows_atomic``) AND serialized under the mission
    # status lock keyed on ``feature_dir.name`` -- the same lock the transition
    # shells and ``BookkeepingTransaction`` hold -- so it can never land inside
    # a rollback-truncate window. The critical section is the append only; the
    # ``materialize`` below takes its own (re-entrant) lock and stays outside.
    # No ``nullcontext()`` degrade at this site (conscious choice): the lock
    # root resolver never fails, so there is no "no root" case to skip for.
    # It is hardened because a raw writer is still an unlocked writer (Q3).
    from specify_cli.retrospective.lifecycle_events import retro_status_lock
    from specify_cli.status._unsafe import append_raw_rows_atomic

    with retro_status_lock(feature_dir):
        append_raw_rows_atomic(events_path, [dict(envelope)])

    logger.debug("Appended retrospective event %s (%s) to %s", event_id, event_name, events_path)
    try:
        from specify_cli.status import materialize

        materialize(feature_dir)
    except Exception as exc:  # noqa: BLE001 - append succeeded; keep event durable
        logger.warning(
            "Retrospective event %s was appended, but status.json materialization failed: %s",
            event_id,
            exc,
        )

    return event_id
