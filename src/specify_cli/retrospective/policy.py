"""RetrospectivePolicy: the retrospective policy Core applies.

Public API:
    RetrospectivePermissions — granular boolean permission flags
    RetrospectivePolicy      — top-level policy dataclass (schema_version=1 contract)
    PolicyResolutionError    — structured error for a policy that cannot be resolved
    default_policy()         — factory returning built-in defaults
    resolve_policy()         — Core's default plus env observation, returns (policy, source_map)

Source-of-truth spec: kitty-specs/retrospective-default-policy-01KS049J/data-model.md
Contract:             kitty-specs/retrospective-default-policy-01KS049J/contracts/retrospective-policy.schema.json

The policy is Core's default with no override (Mission core-consumes-only-01MA3P9W,
research R-11): the incumbent governance files that carried a ``retrospective``
block are not read, until a governance provider answers the policy.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


from specify_cli.retrospective.deprecation import (
    _DOCS_URL,
    REPLACEMENT_KEYS,
    warn_env_var_deprecated,
)

_log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# PolicyResolutionError (T004)
# ---------------------------------------------------------------------------


class PolicyResolutionError(Exception):
    """Structured error for malformed policy input.

    Attributes:
        source:  Where the malformed data was found (e.g. ".kittify/config.yaml").
        reason:  Machine-readable failure code (see data-model.md § FR-024).
        detail:  Human-readable elaboration — parser message, bad key list, etc.
    """

    def __init__(self, source: str, reason: str, detail: str) -> None:
        self.source = source
        self.reason = reason
        self.detail = detail
        super().__init__(f"[{reason}] in {source}: {detail}")


# ---------------------------------------------------------------------------
# Permission + policy dataclasses (T001)
# ---------------------------------------------------------------------------


@dataclass
class RetrospectivePermissions:
    """Granular per-capability permission flags for the retrospective generator.

    All flags default to safe, conservative values.  ``apply_structural_changes``
    MUST remain ``False`` in the built-in default (C-005 invariant).  Operators
    may explicitly opt in via ``.kittify/config.yaml``; the default factory never
    sets it ``True``.
    """

    write_record: bool = True
    inspect_mission_artifacts: bool = True
    propose_glossary_changes: bool = True
    propose_drg_changes: bool = True
    propose_doctrine_changes: bool = True
    apply_low_risk_changes: bool = False
    apply_structural_changes: bool = False


@dataclass
class RetrospectivePolicy:
    """Resolved, runtime-effective retrospective policy.

    Constructed by :func:`resolve_policy` or :func:`default_policy`.  Consumers
    should treat the ``precedence`` field as metadata about *how* the policy was
    resolved, not as a runtime directive (precedence logic lives in the resolver).

    Fields match ``contracts/retrospective-policy.schema.json`` field-for-field.
    """

    enabled: bool = True
    timing: Literal["post_completion", "before_completion"] = "post_completion"
    failure_policy: Literal["warn", "block"] = "warn"
    write_record: bool = True
    generate_proposals: bool = True
    apply_proposals: Literal["require_human", "low_risk_auto"] = "require_human"
    permissions: RetrospectivePermissions = field(
        default_factory=RetrospectivePermissions
    )
    precedence: Literal["charter", "config"] | None = None
    generator: Literal["python"] = "python"


# ---------------------------------------------------------------------------
# default_policy factory (T001)
# ---------------------------------------------------------------------------


def default_policy() -> RetrospectivePolicy:
    """Return a fresh :class:`RetrospectivePolicy` pre-loaded with built-in defaults.

    The built-in defaults are defined by FR-002:
    - ``enabled=True`` (opt-out must be explicit)
    - ``timing="post_completion"``
    - ``failure_policy="warn"`` (never blocks by default)
    - ``write_record=True``
    - ``generate_proposals=True``
    - ``apply_proposals="require_human"``
    - ``permissions.apply_structural_changes=False`` (C-005 invariant)
    """
    return RetrospectivePolicy(
        enabled=True,
        timing="post_completion",
        failure_policy="warn",
        write_record=True,
        generate_proposals=True,
        apply_proposals="require_human",
        permissions=RetrospectivePermissions(
            write_record=True,
            inspect_mission_artifacts=True,
            propose_glossary_changes=True,
            propose_drg_changes=True,
            propose_doctrine_changes=True,
            apply_low_risk_changes=False,
            apply_structural_changes=False,
        ),
    )


def _default_source_map() -> dict[str, str]:
    """Return a source_map with every leaf key pointing to ``"<default>"``."""
    return {
        "enabled": "<default>",
        "timing": "<default>",
        "failure_policy": "<default>",
        "write_record": "<default>",
        "generate_proposals": "<default>",
        "apply_proposals": "<default>",
        "permissions.write_record": "<default>",
        "permissions.inspect_mission_artifacts": "<default>",
        "permissions.propose_glossary_changes": "<default>",
        "permissions.propose_drg_changes": "<default>",
        "permissions.propose_doctrine_changes": "<default>",
        "permissions.apply_low_risk_changes": "<default>",
        "permissions.apply_structural_changes": "<default>",
        "precedence": "<default>",
        "generator": "<default>",
    }


# ---------------------------------------------------------------------------
# resolve_policy
# ---------------------------------------------------------------------------


def resolve_policy(
    repo_root: Path,
    *,
    env: Mapping[str, str] | None = None,
) -> tuple[RetrospectivePolicy, dict[str, str]]:
    """Resolve the effective :class:`RetrospectivePolicy` for the given project.

    The policy is Core's built-in default (research R-11): the incumbent
    governance files that used to carry a ``retrospective`` block are no longer
    read, and nothing overrides the default until a governance provider answers
    it. ``repo_root`` names the project the policy is resolved for.

    Env-var observation (T005 / FR-015): ``SPEC_KITTY_RETROSPECTIVE`` and
    ``SPEC_KITTY_MODE`` are *observed* but NEVER override the policy; when
    present the source map records the variable, and a deprecation warning is
    emitted once per process.

    Returns:
        ``(policy, source_map)`` where ``source_map`` maps every leaf policy
        field to its source (``<default>`` or the observed variable).
    """
    del repo_root  # no project file overrides Core's default (R-11)
    effective_env: Mapping[str, str] = env if env is not None else os.environ
    policy = default_policy()
    source_map = _default_source_map()

    retro_env = effective_env.get("SPEC_KITTY_RETROSPECTIVE", "").strip()
    if retro_env:
        source_map["enabled"] = "<env:SPEC_KITTY_RETROSPECTIVE>"
        warn_env_var_deprecated("SPEC_KITTY_RETROSPECTIVE", REPLACEMENT_KEYS["SPEC_KITTY_RETROSPECTIVE"], _DOCS_URL)

    mode_env = effective_env.get("SPEC_KITTY_MODE", "").strip()
    if mode_env:
        source_map["timing"] = "<env:SPEC_KITTY_MODE>"
        source_map["failure_policy"] = "<env:SPEC_KITTY_MODE>"
        warn_env_var_deprecated("SPEC_KITTY_MODE", REPLACEMENT_KEYS["SPEC_KITTY_MODE"], _DOCS_URL)

    return policy, source_map
