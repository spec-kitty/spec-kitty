"""The one rule for a git ref name read from a file (#8296).

A branch name or commit id stored in ``meta.json`` or ``lanes.json`` is file
content until it is checked. Unchecked, a value such as ``--upload-pack=x``
reaches a git argv and is parsed as an option, and ``a..b`` or ``a@{1}`` turns
a ref into a different expression. Both readers call
:func:`invalid_ref_field` before they hand such a value to anyone, so
no call site needs a check of its own.

The rule is ``git check-ref-format --allow-onelevel`` (see
``git help check-ref-format``), plus one refusal git leaves to its porcelain:
a leading ``-``. It is pure and runs no subprocess, so a read costs nothing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

__all__ = ["invalid_ref_field"]

#: Characters git refuses anywhere in a ref name (besides ASCII controls).
_FORBIDDEN_CHARACTERS = frozenset(" ~^:?*[\\")
_LOCK_SUFFIX = ".lock"


def _has_control_character(name: str) -> bool:
    return any(ord(char) < 0x20 or ord(char) == 0x7F for char in name)


def _whole_name_reason(name: str) -> str | None:
    checks: tuple[tuple[bool, str], ...] = (
        (name.startswith("-"), "it starts with '-', which git would read as an option"),
        (_has_control_character(name), "it contains a control character"),
        (any(char in _FORBIDDEN_CHARACTERS for char in name), "it contains a space or one of ~ ^ : ? * [ \\"),
        (".." in name, "it contains '..'"),
        ("@{" in name, "it contains '@{'"),
        (name == "@", "it is the single character '@'"),
        (name.endswith("."), "it ends with '.'"),
    )
    return next((reason for failed, reason in checks if failed), None)


def _component_reason(name: str) -> str | None:
    for component in name.split("/"):
        if not component:
            return "it starts or ends with '/', or contains '//'"
        if component.startswith("."):
            return "a path component starts with '.'"
        if component.endswith(_LOCK_SUFFIX):
            return "a path component ends with '.lock'"
    return None


def _invalid_ref_name_reason(name: str) -> str | None:
    """Why *name* is not a git ref name, or ``None`` when it is one.

    Accepts what ``git check-ref-format --allow-onelevel`` accepts (``main``,
    ``release/4.x``, ``refs/heads/x``, a hex commit id) except a name that
    starts with ``-``. The empty string is refused.
    """
    if not name:
        return "it is empty"
    return _whole_name_reason(name) or _component_reason(name)


def invalid_ref_field(data: Mapping[str, Any], fields: Iterable[str]) -> str | None:
    """The first of *fields* in *data* that holds an invalid ref name, as a message; else ``None``.

    Only a non-empty string is judged: an absent field, ``null`` and ``""`` mean
    "no ref recorded" to the readers, and a value of another type is each
    reader's own shape error.
    """
    for field in fields:
        value = data.get(field)
        if not isinstance(value, str) or not value:
            continue
        reason = _invalid_ref_name_reason(value)
        if reason is not None:
            return f"REF_NAME_INVALID: field {field!r} holds {value!r}, which is not a git ref name: {reason}. Correct the value in the file."
    return None
