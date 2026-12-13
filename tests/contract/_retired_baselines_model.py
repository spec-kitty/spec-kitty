"""The model of the retired ``tests/architectural/_baselines.yaml``, kept for one archived contract.

The file and its meta-test were retired with the charter's Allowlist Policy
(2026-12-13). The archived contract
``kitty-specs/slice-f-multi-context-extensibility-01KRX5C8/contracts/ratchet-baseline-format.md``
is immutable and still names ``tests.architectural.test_ratchet_baselines.BaselinesFile``
in two example blocks, which the round-trip gate executes. ``_module_relocations``
points that historical path here. Nothing else uses this module.
"""

from __future__ import annotations

from pydantic import BaseModel

__all__ = ["BaselinesFile"]


class BaselinesFile(BaseModel):
    """Pydantic model for ``tests/architectural/_baselines.yaml``.

    Each top-level key names a gated test module.  Values are either a
    single integer (for tests with one allowlist) or a mapping of
    per-category integer baselines (for tests with categorised allowlists).

    The schema is permissive (``extra="allow"``) to tolerate future gated
    test additions without requiring changes here.

    Slice F FR-141 / ratchet-baseline-format.md.
    """

    model_config = {"extra": "allow"}

    test_no_dead_modules: dict[str, int]
    test_migration_chain_integrity: dict[str, int]
    test_example_round_trip: dict[str, int]
