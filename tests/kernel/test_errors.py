"""The contract of ``kernel.errors.KittyInternalConsistencyError``.

It is the base for every subsystem exception that wants uniform CLI rendering.
Consumers depend on its constructor signature, the ``code`` and ``body``
attributes, ``str()`` being the code, and a subclass being catchable as the base.
"""

from __future__ import annotations

import pytest

from kernel.errors import KittyInternalConsistencyError


pytestmark = [pytest.mark.unit, pytest.mark.fast]

def test_carries_code_and_body() -> None:
    """Constructor accepts ``code`` (required) and ``body`` (defaulted)
    and exposes both as attributes."""
    err = KittyInternalConsistencyError("MY_CODE", "structured remediation text")
    assert err.code == "MY_CODE"
    assert err.body == "structured remediation text"


def test_body_defaults_to_empty_string() -> None:
    """``body`` is optional — when omitted, defaults to ``""`` (not
    ``None``), so consumers can render it without a None-check."""
    err = KittyInternalConsistencyError("BARE_CODE")
    assert err.code == "BARE_CODE"
    assert err.body == ""


def test_str_is_the_code() -> None:
    """str(exc) returns the code (passed up to Exception.__init__), so
    short-form logging surfaces the JSON-stable diagnostic without the
    full body."""
    err = KittyInternalConsistencyError("CODE_ONLY", "long detail")
    assert str(err) == "CODE_ONLY"


def test_caught_as_base_exception() -> None:
    """A subsystem-specific subclass must be catchable as the base — this
    is the central UX contract that lets CLI/TUI/UI render any
    KittyInternalConsistencyError uniformly without knowing the subclass."""

    class _MyDomainError(KittyInternalConsistencyError):
        pass

    with pytest.raises(KittyInternalConsistencyError):
        raise _MyDomainError("SUBCLASSED_CODE", "subclass body")
