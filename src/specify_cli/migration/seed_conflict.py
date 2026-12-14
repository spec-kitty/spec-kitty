"""Which row to keep when reconstruction-seed rows share one ``event_id`` over different content.

A seed's ``event_id`` is derived from its Mission, work package and field, not from
its content, so two clones (or two releases) can write different rows under one id,
and a merge can keep both. ``doctor mission-state --fix`` leaves one row per id.

The rule has two requirements:

* the repair never changes what the Mission reduces to (the lane and every other
  reduced slot);
* every clone keeps the same row, whatever the order of the rows in its log.

The rule does not restate how the reducer orders or folds rows. It asks the reducer:
a row may be kept only when the log holding that row alone for the id reduces to
exactly what the log reduces to now. Where the present result depends on the order
of the rows, or no single row reproduces it, nothing is dropped and the id is
reported; a person has to decide.

The printed manual steps for a log this command cannot reach
(``coordination.status_surface_guard``) describe this same rule.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import permutations
from typing import Any

__all__ = ["LogNotReducible", "SeedConflictPlan", "SeedRow", "plan_seed_conflicts"]

#: Every order of the rows is reduced, so the group size is bounded (5 rows: 120 orders).
_MAX_ROWS_PER_SEED_ID = 5


class LogNotReducible(Exception):
    """The reducer refused the log; the message says why."""


@dataclass(frozen=True)
class SeedRow:
    """One log row that carries an ``event_id``."""

    position: int  # index of the row's line in the log handed to the planner
    event_id: str
    payload: Mapping[str, Any]  # the row as decoded from the log
    text: str  # the row's line in the log, without its newline
    is_seed: bool  # written by a migration


@dataclass(frozen=True)
class SeedConflictPlan:
    """What the repair does for each seed ``event_id`` whose rows differ."""

    keep: dict[str, int] = field(default_factory=dict)  # event_id -> position of the row kept
    refused: dict[str, str] = field(default_factory=dict)  # event_id -> why nothing is dropped


def _conflicting_seed_groups(rows: Sequence[SeedRow]) -> dict[str, list[SeedRow]]:
    """Rows by ``event_id``, for the ids whose rows differ and were all written by a migration."""
    groups: dict[str, list[SeedRow]] = {}
    for row in rows:
        groups.setdefault(row.event_id, []).append(row)
    return {event_id: group for event_id, group in groups.items() if all(row.is_seed for row in group) and any(row.payload != group[0].payload for row in group)}


def _without(lines: Sequence[str], dropped: set[int]) -> list[str]:
    return [line for position, line in enumerate(lines) if position not in dropped]


def _reorderings(lines: Sequence[str], group: Sequence[SeedRow]) -> Iterator[list[str]]:
    """The log with the group's rows in every other order, each in one of the group's positions."""
    positions = [row.position for row in group]
    for order in permutations(group):
        if list(order) == list(group):
            continue
        reordered = list(lines)
        for position, row in zip(positions, order, strict=True):
            reordered[position] = lines[row.position]
        yield reordered


def _reduces_to(reduce_log: Callable[[Sequence[str]], str], lines: Sequence[str], expected: str) -> bool:
    try:
        return reduce_log(lines) == expected
    except LogNotReducible:
        return False


def _remembering(reduce_log: Callable[[Sequence[str]], str]) -> Callable[[Sequence[str]], str]:
    """*reduce_log* that reduces one list of lines once (rows that are exact copies repeat lists)."""
    seen: dict[tuple[str, ...], str | LogNotReducible] = {}

    def reduce_once(lines: Sequence[str]) -> str:
        key = tuple(lines)
        if key not in seen:
            try:
                seen[key] = reduce_log(lines)
            except LogNotReducible as exc:
                seen[key] = exc
        result = seen[key]
        if isinstance(result, LogNotReducible):
            raise result
        return result

    return reduce_once


def _survivor(
    lines: Sequence[str],
    group: Sequence[SeedRow],
    baseline: str,
    reduce_log: Callable[[Sequence[str]], str],
) -> SeedRow | str:
    """The row to keep for one id, or the reason no row is dropped."""
    if len(group) > _MAX_ROWS_PER_SEED_ID:
        return f"{len(group)} rows share the id; this repair checks at most {_MAX_ROWS_PER_SEED_ID}"
    if not all(_reduces_to(reduce_log, reordered, baseline) for reordered in _reorderings(lines, group)):
        return "what the Mission reduces to depends on the order of these rows, so no row is the right one in every clone"
    positions = {row.position for row in group}
    preserving = [row for row in group if _reduces_to(reduce_log, _without(lines, positions - {row.position}), baseline)]
    if not preserving:
        return "no single row, kept alone, leaves what the Mission reduces to unchanged (the reducer uses more than one of them)"
    # Several rows can preserve the state (they differ only in content the reducer does
    # not read, or are copies). The smallest line as plain text is the same in every clone.
    return min(preserving, key=lambda row: (row.text, row.position))


def plan_seed_conflicts(
    lines: Sequence[str],
    rows: Sequence[SeedRow],
    reduce_log: Callable[[Sequence[str]], str],
    *,
    on_conflict: Callable[[str, int], None] | None = None,
) -> SeedConflictPlan:
    """Decide, per seed ``event_id`` whose rows differ, which row stays.

    *lines* is the whole log in file order; *rows* are its rows that carry an id.
    *reduce_log* returns a comparable rendering of what a list of log lines reduces
    to and raises :class:`LogNotReducible` when the reducer refuses them.

    A row is kept only when the log with that row alone for the id reduces to what
    *lines* reduces to, and that result is the same in every order of the id's rows.
    Among several such rows the one whose line sorts first as plain text is kept.
    An id with no such row is in ``refused`` with the reason, and so is every id
    when the log does not reduce or the drops together would change the result.

    Each check reduces the whole log, once per order of an id's rows, so a long log
    takes seconds per id: *on_conflict* is called with the id and its row count before
    the id is checked. A list of lines already reduced in this call is not reduced again.
    """
    groups = _conflicting_seed_groups(rows)
    if not groups:
        return SeedConflictPlan()
    reduce_log = _remembering(reduce_log)
    try:
        baseline = reduce_log(lines)
    except LogNotReducible as exc:
        return SeedConflictPlan(refused=dict.fromkeys(groups, f"the log does not reduce ({exc})"))
    plan = SeedConflictPlan()
    dropped: set[int] = set()
    for event_id, group in groups.items():
        if on_conflict is not None:
            on_conflict(event_id, len(group))
        choice = _survivor(lines, group, baseline, reduce_log)
        if isinstance(choice, str):
            plan.refused[event_id] = choice
            continue
        plan.keep[event_id] = choice.position
        dropped |= {row.position for row in group} - {choice.position}
    if len(plan.keep) > 1 and not _reduces_to(reduce_log, _without(lines, dropped), baseline):
        together = "each id has a row that could be kept, but dropping the others for all ids together changes what the Mission reduces to"
        return SeedConflictPlan(refused={**plan.refused, **dict.fromkeys(plan.keep, together)})
    return plan
