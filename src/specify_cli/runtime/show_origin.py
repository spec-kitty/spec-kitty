"""Where each template a Mission can use comes from (``spec-kitty config --show-origin``).

Core reads templates from two places only: the project's own override files
(``.kittify/overrides/...``) and the definition recorded in a Mission at create
(``kitty-specs/<mission>/mission-type/``). This module lists both, per template,
and says plainly when there is none. There are no tiers beyond those two.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from runtime.next.mission_definition import FROZEN_DEFINITION_DIRNAME
from specify_cli.runtime.resolver import (
    COMMAND_TEMPLATES_SUBDIR,
    TEMPLATES_SUBDIR,
    ResolutionTier,
    override_paths,
    recorded_paths,
)

__all__ = ["OriginEntry", "collect_origins"]

_KINDS = ((TEMPLATES_SUBDIR, "template"), (COMMAND_TEMPLATES_SUBDIR, "command"))


@dataclass(frozen=True)
class OriginEntry:
    """One template and the file it comes from, or why there is none."""

    asset_type: str  # "template" or "command"
    name: str
    resolved_path: Path | None
    tier: str | None  # "override", "recorded", or None when there is none
    error: str | None


def collect_origins(repo_root: Path, *, mission_dir: Path | None = None, mission_type: str | None = None) -> list[OriginEntry]:
    """Every template the project overrides and, given a Mission, every template its recorded definition carries.

    A project override shadows the recorded copy of the same name, so the
    recorded entry is reported only when no override has that name. When
    neither source holds anything, one entry per kind says so.
    """
    entries: list[OriginEntry] = []
    for subdir, kind in _KINDS:
        overrides = {path.name: path for path in reversed(override_paths(repo_root, subdir, mission_type))}
        recorded: dict[str, Path] = {}
        if mission_dir is not None:
            base = mission_dir / FROZEN_DEFINITION_DIRNAME / subdir
            recorded = {path.relative_to(base).as_posix(): path for path in recorded_paths(mission_dir, subdir)}
        for name in sorted(set(overrides) | set(recorded)):
            path, tier = (overrides[name], ResolutionTier.OVERRIDE) if name in overrides else (recorded[name], ResolutionTier.RECORDED)
            entries.append(OriginEntry(kind, name, path, tier.value, None))
        if not overrides and not recorded:
            reason = (
                f"no project override and no {subdir} in the recorded definition of {mission_dir.name}"
                if mission_dir
                else f"no project override; name a Mission with --mission to list its recorded {subdir}"
            )
            entries.append(OriginEntry(kind, "(none)", None, None, reason))
    return entries
