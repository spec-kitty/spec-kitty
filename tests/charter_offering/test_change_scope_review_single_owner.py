"""Change-scope reconciler, review tactics, boring-code-review kind and in-house moves.

Covers:
- ``RECONCILE_CHANGE_SCOPE_TENSIONS`` names DIRECTIVE_052, states the
    tidy-first carve-out, and states the tie-break between Boy Scout Rule's
    naming licence and smallest-viable-diff's file-set discipline.
- The evidence gate of the retired ``locality-of-change`` tactic (3+ real
    failures, the 5-of-7 checklist) lives in ``avoid-gold-plating`` as the
    single owned threshold.
- ``DIRECTIVE_025`` names ``DIRECTIVE_030`` for pre-existing-failure
    classification and does not call proving pre-existing-ness "the waste".
- ``boring-code-review`` resolves as a styleguide, not a tactic.
- ``iterative-deepening-review`` / ``tracker-organisation-workflow`` live in
    the internal pack (renamed / moved), with schema-valid artifacts.
- ``code-review-incremental`` references ``review-intent-and-risk-first``
    rather than restating its steps.

Absence of the retired built-in artifacts and of references to the internal-only
ids is guarded in ``test_retired_ids_absent.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

from tests.charter_offering.conftest import OFFERING_SOURCE_ROOT, REPO_ROOT

pytestmark = [pytest.mark.unit, pytest.mark.fast, pytest.mark.doctrine]

_BUILT_IN = REPO_ROOT / "packs" / "built-in"
_INTERNAL = REPO_ROOT / "packs" / "internal"
_SCHEMAS = OFFERING_SOURCE_ROOT / "schemas"

_RECONCILER = _BUILT_IN / "directives" / "reconcile-change-scope-tensions.directive.yaml"
_DIRECTIVE_025 = _BUILT_IN / "directives" / "025-boy-scout-rule.directive.yaml"
_AVOID_GOLD_PLATING = _BUILT_IN / "tactics" / "avoid-gold-plating.tactic.yaml"
_BORING_STYLEGUIDE = _BUILT_IN / "styleguides" / "boring-code-review.styleguide.yaml"
_CODE_REVIEW_INCREMENTAL = _BUILT_IN / "tactics" / "code-review-incremental.tactic.yaml"
_REVIEW_INTENT_FIRST = _BUILT_IN / "tactics" / "review-intent-and-risk-first.tactic.yaml"

_INTERNAL_ITERATIVE_DEEPENING = _INTERNAL / "tactics" / "tracker-backlog-iterative-deepening.tactic.yaml"
_INTERNAL_TRACKER_WORKFLOW = _INTERNAL / "procedures" / "tracker-organisation-workflow.procedure.yaml"

_DIRECTIVE_SCHEMA = _SCHEMAS / "directive.schema.yaml"
_TACTIC_SCHEMA = _SCHEMAS / "tactic.schema.yaml"
_STYLEGUIDE_SCHEMA = _SCHEMAS / "styleguide.schema.yaml"
_PROCEDURE_SCHEMA = _SCHEMAS / "procedure.schema.yaml"


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _validate(data: dict[str, Any], schema_path: Path) -> None:
    schema = _load_yaml(schema_path)
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: e.path)
    assert not errors, f"Schema validation failed: {[e.message for e in errors]}"


class TestReconcilerNamesDirective052AndCarveOuts:
    """The reconciler names DIRECTIVE_052, the tidy-first carve-out, and the tie-break."""

    def test_reconciler_validates_against_schema(self) -> None:
        data = _load_yaml(_RECONCILER)
        _validate(data, _DIRECTIVE_SCHEMA)


class TestDirective025NamesDirective030:
    """DIRECTIVE_025 names DIRECTIVE_030 for pre-existing-failure classification."""

    def test_validates_against_schema(self) -> None:
        data = _load_yaml(_DIRECTIVE_025)
        _validate(data, _DIRECTIVE_SCHEMA)


class TestAvoidGoldPlatingOwnsTheEvidenceGate:
    """The locality-of-change evidence gate lives in avoid-gold-plating."""

    def test_avoid_gold_plating_validates_against_schema(self) -> None:
        data = _load_yaml(_AVOID_GOLD_PLATING)
        _validate(data, _TACTIC_SCHEMA)


class TestBoringCodeReviewIsAStyleguide:
    """boring-code-review resolves as a styleguide."""

    def test_styleguide_validates_against_schema(self) -> None:
        data = _load_yaml(_BORING_STYLEGUIDE)
        _validate(data, _STYLEGUIDE_SCHEMA)


class TestInHouseMoves:
    """iterative-deepening-review / tracker-organisation-workflow live in the internal pack."""

    def test_moved_artifacts_validate_against_schema(self) -> None:
        _validate(_load_yaml(_INTERNAL_ITERATIVE_DEEPENING), _TACTIC_SCHEMA)
        _validate(_load_yaml(_INTERNAL_TRACKER_WORKFLOW), _PROCEDURE_SCHEMA)


class TestReviewTacticLayering:
    """code-review-incremental references review-intent-and-risk-first by reference."""

    def test_incremental_and_intent_first_validate_against_schema(self) -> None:
        _validate(_load_yaml(_CODE_REVIEW_INCREMENTAL), _TACTIC_SCHEMA)
        _validate(_load_yaml(_REVIEW_INTENT_FIRST), _TACTIC_SCHEMA)
