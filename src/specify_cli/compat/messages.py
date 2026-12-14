"""Human and JSON message rendering for the compat planner.

Public surface
--------------
MESSAGES       -- dict[Fr023Case, str] — format strings per case.
render_human   -- render the human-readable message for a Plan.
render_floor_refusal -- the upgrade-floor gate's message for a recorded version.
render_json    -- render the JSON-contract dict for a Plan.

Security properties
-------------------
CHK016  All interpolated values are sanitised against
        ``^[A-Za-z0-9.\\-+_ /=:]{1,256}$`` before insertion.
        Values that do not pass the regex are replaced with
        ``<unavailable>``.
NFR-007 Rendered human message is at most 4 lines.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from specify_cli.compat.planner import Plan

# ---------------------------------------------------------------------------
# Safe-value regex for all interpolated fields (CHK016)
# ---------------------------------------------------------------------------

_SAFE_VALUE_RE = re.compile(r"^[A-Za-z0-9.\-+_ /=:]{1,256}$")
_UNAVAILABLE = "<unavailable>"


#: The contract's bounds on ``project.schema_version`` (``compat-planner.json``).
_CONTRACT_SCHEMA_RANGE = range(0, 1001)


def _contract_schema_version(value: int | None) -> int | None:
    """``project.schema_version`` as the contract bounds it; ``null`` for a recorded value outside them (#8152).

    The planner keeps a too-new recorded integer (``1001``) for its decision and its
    human message, and ranks a recorded value that is not a stamp below every schema
    (``planner._NOT_A_STAMP``); the frozen contract field carries only values in
    ``[0, 1000]``.
    """
    return value if value is None or value in _CONTRACT_SCHEMA_RANGE else None


def _safe(value: object) -> str:
    """Sanitise *value* for interpolation into user-visible strings.

    Returns the string representation if it matches the safe-value regex, or
    ``"<unavailable>"`` otherwise.

    Args:
        value: Any value to sanitise.

    Returns:
        A safe string.
    """
    if value is None:
        return _UNAVAILABLE
    s = str(value)
    if _SAFE_VALUE_RE.match(s):
        return s
    return _UNAVAILABLE


# ---------------------------------------------------------------------------
# Message catalog (T022)
# ---------------------------------------------------------------------------

from specify_cli.compat.planner import COMPAT_PLANNER_SCHEMA_VERSION, Fr023Case  # noqa: E402

MESSAGES: dict[Fr023Case, str] = {
    Fr023Case.NONE: "",
    Fr023Case.CLI_UPDATE_AVAILABLE: ("Spec Kitty {latest} is available; you have {installed}.\n{hint_command_or_note}"),
    Fr023Case.PROJECT_MIGRATION_NEEDED: (
        "This project needs Spec Kitty project migrations before this command can run.\nRun: spec-kitty upgrade\nPreview first: spec-kitty upgrade --dry-run"
    ),
    Fr023Case.PROJECT_TOO_NEW_FOR_CLI: (
        "This project uses Spec Kitty project schema {schema_version}, "
        "but this CLI supports up to schema {max_supported}.\n"
        "Upgrade your CLI: {hint_command_or_note}"
    ),
    Fr023Case.PROJECT_NOT_INITIALIZED: "This directory is not a Spec Kitty project. Run: spec-kitty init",
    # The gate blocks every mutating command in this state and ``upgrade`` refuses it too,
    # so the remedy is not a spec-kitty command. Read-only reports still run.
    Fr023Case.PROJECT_METADATA_CORRUPT: (
        "This project's .kittify/metadata.yaml is unreadable: {metadata_error}.\n"
        "Restore the file from the project's history: git log -- .kittify/metadata.yaml shows its earlier versions."
    ),
    Fr023Case.INSTALL_METHOD_UNKNOWN: ("Spec Kitty {latest} is available; you have {installed}.\n{hint_command_or_note}"),
    # Every mutating command on a project below the upgrade floor (#8132 operator ruling
    # 2026-12-13). ``upgrade`` renders the floor refusal's own text instead (#8143).
    Fr023Case.PROJECT_BELOW_UPGRADE_FLOOR: (
        "This project was last upgraded by Spec Kitty {recorded_version}; this CLI works only on projects at {floor} or later, so this command cannot run.\n"
        "Upgrade it through Spec Kitty {floor} first: install spec-kitty-cli=={floor}, run spec-kitty upgrade and commit, then return to this release.\n"
        'See "Upgrading a project older than {floor}" in the Spec Kitty upgrade guide.'
    ),
}


# ---------------------------------------------------------------------------
# render_human (T022)
# ---------------------------------------------------------------------------


#: The gate's text for a recorded version that does not parse. It is not a catalog case:
#: the decision, state and case are the floor's, only the wording differs. The remedy is
#: not a spec-kitty command, because ``upgrade`` and ``init`` refuse such a project too.
_UNPARSEABLE_RECORDED_VERSION = (
    "This project's .kittify/metadata.yaml records the Spec Kitty version {recorded_version}, which is not a valid version, "
    "so the project cannot be shown to be at {floor} or later and this command cannot run.\n"
    "Correct spec_kitty.version in that file to the release that last upgraded the project: "
    "git log -- .kittify/metadata.yaml shows its earlier versions.\n"
    'If that release is older than {floor}, see "Upgrading a project older than {floor}" in the Spec Kitty upgrade guide.'
)


#: The gate's text for a project that records no version and whose migration ledger does
#: not show the floor (#8216). Like the unparseable text it is the floor's case, worded
#: for this reason; ``upgrade`` and ``init`` refuse such a project too.
_UNRECORDED_VERSION = (
    "This project records no Spec Kitty version (.kittify/metadata.yaml is missing or names none) and {ledger_shortfall}, "
    "so it cannot be shown to be at {floor} or later and this command cannot run.\n"
    "If Spec Kitty {floor} or later last upgraded it, restore .kittify/metadata.yaml: git log -- .kittify/metadata.yaml shows its earlier versions.\n"
    'Otherwise see "Upgrading a project older than {floor}" in the Spec Kitty upgrade guide.'
)


def render_floor_refusal(recorded_version: object, *, parseable: bool = True, ledger_shortfall: object = None) -> str:
    """The upgrade-floor gate's message for a project that records *recorded_version* (#8132).

    One text for the compat gate and ``migrate``. *recorded_version* is untrusted project
    text and is sanitised like every interpolated value (CHK016). *parseable* is ``False``
    for a recorded version that is not a version at all. A *recorded_version* of ``None``
    is a project that records no version; *ledger_shortfall* then says why its migration
    ledger does not show the floor (#8216).
    """
    from specify_cli.upgrade.floor import UPGRADE_FLOOR_VERSION  # noqa: PLC0415 - keep the catalog import-light

    if recorded_version is None:
        return _UNRECORDED_VERSION.format(ledger_shortfall=_safe(ledger_shortfall), floor=UPGRADE_FLOOR_VERSION)
    template = MESSAGES[Fr023Case.PROJECT_BELOW_UPGRADE_FLOOR] if parseable else _UNPARSEABLE_RECORDED_VERSION
    return template.format(recorded_version=_safe(recorded_version), floor=UPGRADE_FLOOR_VERSION)


def render_unreadable_metadata(reason: object) -> str:
    """The gate's message for a project whose ``.kittify/metadata.yaml`` cannot be read (#8152).

    One text for the compat gate and ``migrate``; *reason* is sanitised like every
    interpolated value (CHK016).
    """
    return MESSAGES[Fr023Case.PROJECT_METADATA_CORRUPT].format(metadata_error=_safe(reason))


def render_human(plan: Plan) -> str:
    """Render the human-readable message for *plan*.

    All interpolated values are sanitised; the result is at most 4 lines
    (NFR-007).  Trailing whitespace is stripped from each line.

    Args:
        plan: The :class:`Plan` to render.

    Returns:
        A string suitable for printing directly to stdout.  May be empty.
    """
    if plan.fr023_case == Fr023Case.PROJECT_BELOW_UPGRADE_FLOOR:
        status = plan.project_status
        return render_floor_refusal(status.recorded_version, parseable=status.recorded_version_parseable, ledger_shortfall=status.floor_ledger_shortfall)
    template = MESSAGES.get(plan.fr023_case, "")
    if not template:
        return ""

    hint_command_or_note = _safe(plan.upgrade_hint.command if plan.upgrade_hint.command is not None else plan.upgrade_hint.note)

    replacements: dict[str, str] = {
        "latest": _safe(plan.cli_status.latest_version),
        "installed": _safe(plan.cli_status.installed_version),
        "hint_command_or_note": hint_command_or_note,
        "schema_version": _safe(plan.project_status.schema_version),
        "max_supported": _safe(plan.project_status.max_supported),
        "metadata_error": _safe(plan.project_status.metadata_error),
    }

    try:
        text = template.format(**replacements)
    except (KeyError, ValueError):
        text = template

    # Trim trailing whitespace from each line and enforce ≤4 lines (NFR-007)
    lines = [line.rstrip() for line in text.splitlines()]
    lines = lines[:4]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# render_json (T022)
# ---------------------------------------------------------------------------


def render_json(plan: Plan) -> dict[str, Any]:
    """Render the JSON-contract dict for *plan*.

    The returned dict matches ``compat/compat-planner.json`` (schema_version 2).

    Args:
        plan: The :class:`Plan` to render.

    Returns:
        A JSON-serialisable dict.
    """
    cli = plan.cli_status
    proj = plan.project_status
    hint = plan.upgrade_hint

    fetched_at_iso: str | None = None
    if cli.fetched_at is not None:
        try:
            fetched_at_iso = cli.fetched_at.isoformat()
        except Exception:  # noqa: BLE001
            fetched_at_iso = None

    pending: list[dict[str, Any]] = []
    for step in plan.pending_migrations:
        files_modified: list[str] | None = None
        if step.files_modified is not None:
            files_modified = [str(f) for f in step.files_modified]
        pending.append(
            {
                "migration_id": str(step.migration_id),
                "target_schema_version": int(step.target_schema_version),
                "description": str(step.description),
                "files_modified": files_modified,
            }
        )

    # Safety value as string
    safety_str = str(plan.safety)
    if hasattr(plan.safety, "value"):
        safety_str = plan.safety.value

    # Install method as string
    install_method_str = str(plan.install_method)
    if hasattr(plan.install_method, "value"):
        install_method_str = plan.install_method.value

    hint_install_method_str = str(hint.install_method)
    if hasattr(hint.install_method, "value"):
        hint_install_method_str = hint.install_method.value

    # Project root as str or null
    project_root_str: str | None = None
    if proj.project_root is not None:
        project_root_str = str(proj.project_root)

    rendered_human_str = ""
    if hasattr(plan, "rendered_human") and isinstance(plan.rendered_human, str):
        rendered_human_str = plan.rendered_human

    return {
        "schema_version": COMPAT_PLANNER_SCHEMA_VERSION,
        "case": str(plan.fr023_case),
        "decision": str(plan.decision),
        "exit_code": int(plan.exit_code),
        "cli": {
            "installed_version": str(cli.installed_version),
            "latest_version": cli.latest_version,
            "latest_source": str(cli.latest_source),
            "is_outdated": bool(cli.is_outdated),
            "fetched_at": fetched_at_iso,
        },
        "project": {
            "state": str(proj.state),
            "project_root": project_root_str,
            "schema_version": _contract_schema_version(proj.schema_version),
            "min_supported": int(proj.min_supported),
            "max_supported": int(proj.max_supported),
            "metadata_error": proj.metadata_error,
        },
        "safety": safety_str,
        "install_method": install_method_str,
        "upgrade_hint": {
            "install_method": hint_install_method_str,
            "command": hint.command,
            "note": hint.note,
        },
        "pending_migrations": pending,
        # A refusal the planner itself decides carries no code; the upgrade
        # floor refusal is set by ``upgrade`` (#8143).
        "refusal_code": None,
        "rendered_human": rendered_human_str,
    }


# MESSAGES: demoted — consumed only within this module; no cross-module
# src/ from-import callers (WP01 harden-dead-symbol-gate-01KW0RJR).
__all__ = ["render_floor_refusal", "render_human", "render_json"]
