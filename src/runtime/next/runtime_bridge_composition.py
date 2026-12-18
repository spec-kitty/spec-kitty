"""Guard-fact readers of the research and documentation Missions.

:func:`_count_source_documented_events`, :func:`_publication_approved` and
:func:`_has_generated_docs` read facts from a Mission directory for the guard
evaluation ``runtime_bridge_io.gather_artifact_presence`` assembles. The former
composition dispatch (step contracts run through a profile-routing executor)
was removed with the deleted governance package: a Mission runs only from its
recorded definition (FR-003).
"""

from __future__ import annotations

import json
from pathlib import Path


def _count_source_documented_events(feature_dir: Path) -> int:
    """Return the number of ``source_documented`` events in the mission event log.

    Mirrors the v1 ``event_count`` guard primitive (see
    ``src/specify_cli/mission_v1/guards.py``): reads
    ``feature_dir / "mission-events.jsonl"``, treats each line as a JSON
    record, and counts those whose ``type`` equals ``"source_documented"``.

    Missing or unreadable logs return ``0`` so the guard fails closed at the
    research ``gathering`` branch.
    """
    log_path = feature_dir / "mission-events.jsonl"
    if not log_path.is_file():
        return 0
    count = 0
    try:
        for raw_line in log_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and entry.get("type") == "source_documented":
                count += 1
    except OSError:
        return 0
    return count


def _publication_approved(feature_dir: Path) -> bool:
    """Return True iff the mission event log carries a ``publication_approved`` gate event.

    Mirrors the v1 ``gate_passed`` guard primitive: a gate event is recorded
    as ``{"type": "gate_passed", "name": "<gate_name>"}`` in
    ``feature_dir / "mission-events.jsonl"``. Missing or unreadable logs
    return ``False`` so the research ``output`` guard fails closed.

    This signal was chosen because the research mission's existing v1
    ``mission.yaml`` declares the same surface
    (``gate_passed("publication_approved")``) for both the source-side gate
    check and the publication-approval gate. Keeping the runtime bridge's
    guard reading from the same JSONL the v1 guard primitives consume
    avoids forking the gate-event surface during the v2 composition
    rewrite.
    """
    log_path = feature_dir / "mission-events.jsonl"
    if not log_path.is_file():
        return False
    try:
        for raw_line in log_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict) and entry.get("type") == "gate_passed" and entry.get("name") == "publication_approved":
                return True
    except OSError:
        return False
    return False


def _has_generated_docs(feature_dir: Path) -> bool:
    """Return True iff at least one *.md file exists under feature_dir / 'docs'.

    Used by the documentation `generate` guard branch (D6 of plan.md).
    ``runtime_bridge_io.gather_artifact_presence`` reaches it directly from
    this seam.
    """
    docs_root = feature_dir / "docs"
    if not docs_root.is_dir():
        return False
    return next(docs_root.rglob("*.md"), None) is not None
