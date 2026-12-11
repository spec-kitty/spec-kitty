"""Payload shapes of the retrospective lifecycle rows found in older event logs.

Nothing in the CLI writes ``retrospective.requested`` / ``started`` / ``completed`` /
``skipped`` / ``failed`` rows any more, but the status reducer still folds them.
These models let a test seed such rows.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from specify_cli.retrospective.schema import ActorRef, Mode


class RequestedPayload(BaseModel):
    """Payload for retrospective.requested event."""

    model_config = ConfigDict(extra="forbid")

    mode: Mode
    terminus_step_id: str
    requested_by: ActorRef


class StartedPayload(BaseModel):
    """Payload for retrospective.started event."""

    model_config = ConfigDict(extra="forbid")

    facilitator_profile_id: str
    action_id: str


class CompletedPayload(BaseModel):
    """Payload for retrospective.completed event.

    findings_summary is keyed by helped/not_helpful/gaps mapping to int counts.
    """

    model_config = ConfigDict(extra="forbid")

    record_path: str
    record_hash: str
    findings_summary: dict[str, int]
    proposals_count: int


class SkippedPayload(BaseModel):
    """Payload for retrospective.skipped event (HiC-only)."""

    model_config = ConfigDict(extra="forbid")

    record_path: str
    skip_reason: str
    skipped_by: ActorRef


class FailedPayload(BaseModel):
    """Payload for retrospective.failed event."""

    model_config = ConfigDict(extra="forbid")

    failure_code: str
    message: str
    record_path: str | None = None
