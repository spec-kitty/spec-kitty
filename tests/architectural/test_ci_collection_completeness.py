"""Activation-model checks for the CI-selection evaluator.

One live check (a push to ``main`` runs the Windows suite when no filter group
matches) and pure-unit coverage of
:func:`tests.architectural._gate_coverage.job_runs_under`, ``split_top_level``
and ``normalize_condition`` against literal ``if:`` strings. Those helpers are
what ``test_no_duplicate_suite_execution.py`` evaluates the live workflows with.
"""

from __future__ import annotations

import pytest

from tests.architectural import _gate_coverage as gc

pytestmark = [pytest.mark.architectural, pytest.mark.fast]


def test_restored_windows_suite_runs_on_push_without_filter_match_live() -> None:
    """A push to main runs the Windows suite even when no filter group matches."""
    active = gc.active_job_keys(
        gc.load_workflow_models(),
        event_name=gc.PUSH_EVENT,
        active_groups=frozenset(),
    )

    assert ("ci-windows.yml", "windows-critical") in active


# ---------------------------------------------------------------------------
# The activation model itself (pure units — no collection, no subprocess).
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        (None, True),
        (True, True),
        (False, False),
        ("always()", True),
        ("always() && needs.changes.outputs.cli == 'true'", False),
        ("always() && needs.changes.outputs.core_misc == 'true'", False),
        (
            "always() && (needs.changes.outputs.cli == 'true' "
            "|| github.event_name == 'push')",
            True,
        ),
        ("always() && github.event_name == 'push'", True),
        ("always() && github.event_name == 'pull_request'", False),
        ("always() && github.event_name != 'pull_request'", True),
        ("needs.tests-e2e.result == 'success'", True),
        ("needs.kernel-tests.result != 'failure'", True),
        (
            "${{ (always()) && "
            "!contains(github.event.pull_request.labels.*.name, 'pr:deferred') }}",
            True,
        ),
        (
            "(github.event.label.name == 'pr:pause-ci' || "
            "(github.event.action != 'labeled' && github.event.action != 'unlabeled')) && always()",
            True,
        ),
        ("github.event.action == 'labeled'", False),
        ("github.event.label.name == 'pr:pause-ci'", False),
        ("some.unmodelled.expression == 'true'", False),
    ],
)
def test_job_runs_under_push_with_no_group_active(
    condition: str | bool | None,
    expected: bool,
) -> None:
    """The activation truth table, including the fail-closed unknown-term case."""
    assert (
        gc.job_runs_under(
            condition, event_name=gc.PUSH_EVENT, active_groups=frozenset(),
        )
        is expected
    )


def test_job_runs_under_honours_an_active_group() -> None:
    """A group-gated job runs once its group is active — the monotonicity premise."""
    condition = "always() && needs.changes.outputs.cli == 'true'"
    assert not gc.job_runs_under(
        condition, event_name=gc.PUSH_EVENT, active_groups=frozenset(),
    )
    assert gc.job_runs_under(
        condition, event_name=gc.PUSH_EVENT, active_groups=frozenset({"cli"}),
    )


def test_fork_guard_holds_on_the_core_repository() -> None:
    """The fork guard is modelled for upstream ``main``: a push still runs the job."""
    guard = (
        "(github.repository == 'spec-kitty/spec-kitty' || github.event_name == 'pull_request'"
        " || github.event_name == 'workflow_dispatch') && needs.changes.outputs.cli == 'true'"
    )
    assert gc.job_runs_under(guard, event_name=gc.PUSH_EVENT, active_groups=frozenset({"cli"}))
    assert not gc.job_runs_under(guard, event_name=gc.PUSH_EVENT, active_groups=frozenset())
    assert not gc.job_runs_under(
        "github.repository == 'someone/spec-kitty'", event_name=gc.PUSH_EVENT, active_groups=frozenset(),
    )


def test_label_guard_blocks_only_pull_requests() -> None:
    """``!contains(labels...)`` is vacuously true when there is no pull request."""
    guard = "!contains(github.event.pull_request.labels.*.name, 'pr:skip-ci')"
    assert gc.job_runs_under(guard, event_name=gc.PUSH_EVENT, active_groups=frozenset())
    assert not gc.job_runs_under(
        guard, event_name=gc.PULL_REQUEST_EVENT, active_groups=frozenset(),
    )


@pytest.mark.parametrize(
    ("expr", "operator", "expected"),
    [
        ("a && b", "&&", ["a", "b"]),
        ("a && (b && c)", "&&", ["a", "(b && c)"]),
        ("a || b || c", "||", ["a", "b", "c"]),
        ("(a || b) && c", "||", ["(a || b) && c"]),
        ("", "&&", []),
    ],
)
def test_split_top_level_respects_parentheses(
    expr: str, operator: str, expected: list[str],
) -> None:
    assert gc.split_top_level(expr, operator) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("${{ always() }}", "always()"),
        ("((always()))", "always()"),
        ("always()\n  && github.event_name == 'push'", "always() && github.event_name == 'push'"),
        ("(a) && (b)", "(a) && (b)"),
    ],
)
def test_normalize_condition(raw: str, expected: str) -> None:
    assert gc.normalize_condition(raw) == expected
