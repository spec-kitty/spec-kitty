"""Unit tests for ``runtime.invocation_context``."""

from __future__ import annotations


import pytest

from runtime.invocation_context import (
    ContextPreconditionError,
    OperationalContext,
    build_operational_context,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# ContextPreconditionError
# ---------------------------------------------------------------------------


class TestContextPreconditionError:
    def test_field_and_context_type_set(self) -> None:
        err = ContextPreconditionError(field="active_model", context_type="OperationalContext")
        assert err.field == "active_model"
        assert err.context_type == "OperationalContext"

    def test_str_message_format(self) -> None:
        err = ContextPreconditionError(field="active_role", context_type="OperationalContext")
        msg = str(err)
        assert "active_role" in msg
        assert "OperationalContext" in msg

    def test_is_runtime_error(self) -> None:
        err = ContextPreconditionError(field="x", context_type="Y")
        assert isinstance(err, RuntimeError)


# ---------------------------------------------------------------------------
# OperationalContext
# ---------------------------------------------------------------------------


class TestOperationalContext:
    def test_all_none_defaults(self) -> None:
        ctx = OperationalContext()
        assert ctx.active_model is None
        assert ctx.active_profile is None
        assert ctx.active_role is None
        assert ctx.current_activity is None
        assert ctx.tech_stack == frozenset()

    def test_require_active_role_raises_when_none(self) -> None:
        ctx = OperationalContext()
        with pytest.raises(ContextPreconditionError) as exc_info:
            ctx.require_active_role()
        assert exc_info.value.field == "active_role"
        assert exc_info.value.context_type == "OperationalContext"

    def test_require_active_role_returns_value(self) -> None:
        ctx = OperationalContext(active_role="implementer")
        assert ctx.require_active_role() == "implementer"


class TestBuildOperationalContext:
    def test_all_fields_none(self) -> None:
        ctx = build_operational_context()
        assert ctx.active_profile is None
        assert ctx.active_role is None
        assert ctx.tech_stack == frozenset()
