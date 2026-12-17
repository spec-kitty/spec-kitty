"""Core's status reader refuses the scalars the Events contract does not type.

Core's reader (``store.read_event_stream`` / ``read_events``) is the conformance
oracle for the Events Java read service, so it must refuse the rows the Events
package reader refuses since spec-kitty-events #298 (operator rulings 2026-11-29
and 2026-12-01; read side spec-kitty-events #328, "Read side follows"):

* a JSON float in a transition's ``event_id``, ``wp_id`` or ``at``, or in an
  annotation's ``wp_id`` or ``at``;
* a ``wp_id`` that is not a string, on a transition or an annotation;
* a ``delta.release_runtime_claim`` that is neither a boolean nor ``null``.

A refused row fails the whole read with ``StoreError`` naming its line, the
reader's existing behaviour for any undecodable row.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from specify_cli.status.store import EVENTS_FILENAME, StoreError, read_event_stream, read_events

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_SLUG = "reader-contract-typed-scalars"


def _transition(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "actor": "claude",
        "at": "2026-12-01T10:00:00+00:00",
        "event_id": "01KXTRANS0000000000000000A",
        "evidence": None,
        "execution_mode": "worktree",
        "force": False,
        "from_lane": "planned",
        "mission_slug": _SLUG,
        "reason": None,
        "review_ref": None,
        "to_lane": "claimed",
        "wp_id": "WP01",
    }
    row.update(overrides)
    return row


def _annotation(delta: dict[str, Any] | None = None, /, **overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "actor": "claude",
        "at": "2026-12-01T10:01:00+00:00",
        "delta": delta if delta is not None else {"note": "x"},
        "event_id": "01KXANN0T0000000000000000A",
        "kind": "annotation",
        "wp_id": "WP01",
    }
    row.update(overrides)
    return row


def _write_log(feature_dir: Path, *rows: dict[str, Any]) -> None:
    feature_dir.joinpath(EVENTS_FILENAME).write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_well_formed_rows_still_read(tmp_path: Path) -> None:
    """Contract-typed rows decode unchanged, including both release-flag spellings that are not a release."""
    _write_log(
        tmp_path,
        _transition(),
        _annotation({"release_runtime_claim": True}),
        _annotation({"release_runtime_claim": False}, event_id="01KXANN0T0000000000000000B"),
        _annotation({"release_runtime_claim": None}, event_id="01KXANN0T0000000000000000C"),
    )

    stream = read_event_stream(tmp_path)

    assert [event.wp_id for event in stream.transitions] == ["WP01"]
    assert [event.wp_id for event in stream.annotations] == ["WP01", "WP01", "WP01"]
    assert [event.delta.release_runtime_claim for event in stream.annotations] == [True, False, False]


@pytest.mark.parametrize("field", ["event_id", "wp_id", "at"])
def test_float_scalar_in_a_transition_is_refused(tmp_path: Path, field: str) -> None:
    _write_log(tmp_path, _transition(), _transition(**{field: 1e16}))

    with pytest.raises(StoreError, match=rf"line 2: StatusEvent\.{field} must not be a JSON float"):
        read_events(tmp_path)


@pytest.mark.parametrize("field", ["wp_id", "at"])
def test_float_scalar_in_an_annotation_is_refused(tmp_path: Path, field: str) -> None:
    _write_log(tmp_path, _annotation(**{field: 1e-05}))

    with pytest.raises(StoreError, match=rf"line 1: InnerStateChanged\.{field} must not be a JSON float"):
        read_event_stream(tmp_path)


@pytest.mark.parametrize("wp_id", [1, True, None, ["WP01"], {"id": "WP01"}], ids=["int", "bool", "null", "list", "object"])
def test_non_string_wp_id_in_a_transition_is_refused(tmp_path: Path, wp_id: Any) -> None:
    _write_log(tmp_path, _transition(wp_id=wp_id))

    with pytest.raises(StoreError, match=r"line 1: StatusEvent\.wp_id must be a string"):
        read_events(tmp_path)


@pytest.mark.parametrize("wp_id", [1, True, None, ["WP01"]], ids=["int", "bool", "null", "list"])
def test_non_string_wp_id_in_an_annotation_is_refused(tmp_path: Path, wp_id: Any) -> None:
    """Before, an annotation's ``wp_id`` was ``str()``-coerced, so ``1`` keyed a work package ``'1'``."""
    _write_log(tmp_path, _annotation(wp_id=wp_id))

    with pytest.raises(StoreError, match=r"line 1: InnerStateChanged\.wp_id must be a string"):
        read_event_stream(tmp_path)


@pytest.mark.parametrize("flag", [1, "yes", 0, ""], ids=["one", "yes", "zero", "empty"])
def test_non_boolean_release_runtime_claim_is_refused(tmp_path: Path, flag: Any) -> None:
    """Before, the flag was read with ``bool()``: ``1``/``"yes"`` released the claim, ``0``/``""`` did not."""
    _write_log(tmp_path, _transition(), _annotation({"release_runtime_claim": flag}))

    with pytest.raises(StoreError, match=r"line 2: release_runtime_claim must be a boolean"):
        read_event_stream(tmp_path)
