"""The one transition-gate binding Core keeps: an interim constant (research R-06).

Before the deleted governance package went, a gate binding was declared on a
mission step contract and joined against the activated contracts. The only
binding any shipped contract declared was ``in_progress->for_review`` ->
``spec-kitty-pre-review`` on the code-producing Mission's review contract.

Core keeps exactly that binding as a constant, fail-open as before (every
handler is dispatched under the move-task fail-open wrapper), for code-producing
Missions only: a Mission whose recorded definition declares the steps that
iterate work packages (research R-10). No type id is named and no lifecycle rule
is added. This retention is interim: the lifecycle transfer (R-1) removes it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from kernel.mission_runtime_shape import step_ids_declare_wp_iteration

__all__ = [
    "GateBinding",
    "GateBindingResolution",
    "GateCoverage",
    "PRE_REVIEW_GATE_BINDING",
    "resolve_gate_bindings_for_transition",
]

_NO_COVERAGE = "NO_COVERAGE"


@dataclass(frozen=True)
class GateBinding:
    """A lane edge (``"<from_lane>-><to_lane>"``) bound to a named gate handler."""

    on_transition: str
    handler: str


#: The interim binding (R-06): submitting a work package for review runs the
#: pre-review regression gate, fail-open.
PRE_REVIEW_GATE_BINDING = GateBinding(on_transition="in_progress->for_review", handler="spec-kitty-pre-review")


class GateCoverage(StrEnum):
    """Whether a lane edge is gated."""

    ACTIVE = "active"
    NO_BINDING = "no_binding"


@dataclass(frozen=True)
class GateBindingResolution:
    """Outcome of resolving the gate bindings for one lane edge."""

    coverage: GateCoverage
    edge_key: str
    reason: str
    active: tuple[GateBinding, ...] = field(default_factory=tuple)


def _code_producing(mission_dir: Path) -> bool:
    """True when the Mission's recorded definition declares the work-package steps (R-10)."""
    from runtime.next.mission_definition import frozen_definition  # noqa: PLC0415

    definition = frozen_definition(mission_dir)
    if definition is None:
        return False
    return step_ids_declare_wp_iteration(step.id for step in (*definition.steps, *definition.on_demand_steps))


def resolve_gate_bindings_for_transition(mission_dir: Path, edge_key: str) -> GateBindingResolution:
    """Resolve the gate bindings for ``edge_key`` of the Mission recorded in ``mission_dir``.

    ``ACTIVE`` with the interim binding when the edge is the bound one and the
    Mission is code-producing; otherwise a ``NO_COVERAGE`` outcome naming why.
    """
    if edge_key != PRE_REVIEW_GATE_BINDING.on_transition:
        return GateBindingResolution(GateCoverage.NO_BINDING, edge_key, f"{_NO_COVERAGE}: no gate is bound to edge {edge_key}")
    if not _code_producing(mission_dir):
        return GateBindingResolution(
            GateCoverage.NO_BINDING,
            edge_key,
            f"{_NO_COVERAGE}: edge {edge_key} is gated only for a code-producing Mission, and this Mission's recorded definition declares no work-package steps",
        )
    return GateBindingResolution(
        GateCoverage.ACTIVE,
        edge_key,
        f"1 active gate binding for edge {edge_key}",
        active=(PRE_REVIEW_GATE_BINDING,),
    )
