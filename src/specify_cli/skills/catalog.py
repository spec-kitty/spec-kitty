"""The one skill-catalog seam: the skills Core ships.

Every install/assess/verify/repair caller obtains its skill catalog here. The
catalog is Core's own shipped skills (``SkillRegistry.from_package()``, with the
local-checkout fallback). Pack-skill projection ended with the deleted governance
package (research R-11): no skill is rendered from a pack.
"""

from __future__ import annotations

import logging
from pathlib import Path

from specify_cli.skills.registry import SkillRegistry

logger = logging.getLogger(__name__)

__all__ = [
    "resolve_builtin_skill_catalog",
    "resolve_project_skill_catalog",
]


def resolve_builtin_skill_catalog(*, local_repo: Path | None = None, prefer_local: bool = False) -> SkillRegistry | None:
    """Return the shipped doctrine skill registry, or ``None`` when none is found.

    The installed package wins; a local checkout is the development fallback.
    ``prefer_local`` (with *local_repo*) reverses the order -- ``init`` from a
    local checkout installs that checkout's skills.
    """
    if prefer_local and local_repo is not None:
        return SkillRegistry.from_local_repo(local_repo)
    try:
        registry = SkillRegistry.from_package()
        if registry.discover_skills():
            return registry
    except Exception:
        logger.debug("Package skill registry unavailable", exc_info=True)
    return _local_checkout_catalog(local_repo)


def builtin_skill_names() -> tuple[str, ...]:
    """Names of the shipped built-in skills, sorted; empty when no catalog is found.

    Names only, never a registry: a read-only caller (the ``.gitignore``
    agent-files block, #6474) cannot hand it to ``assess_project_skills`` and
    retire pack skills (#5193).
    """
    catalog = resolve_builtin_skill_catalog()
    if catalog is None:
        return ()
    return tuple(sorted(skill.name for skill in catalog.discover_skills()))


def _local_checkout_catalog(local_repo: Path | None) -> SkillRegistry | None:
    from specify_cli.template import get_local_repo_root

    repo = local_repo if local_repo is not None else get_local_repo_root()
    if repo is None:
        return None
    registry = SkillRegistry.from_local_repo(repo)
    return registry if registry.discover_skills() else None


def resolve_project_skill_catalog(
    project_root: Path,
    *,
    builtin: SkillRegistry | None = None,
    local_repo: Path | None = None,
    prefer_local: bool = False,
) -> SkillRegistry:
    """Return the skill catalog for *project_root*: the skills Core ships.

    When no shipped skills can be found the package registry is returned as-is
    (empty or missing); use ``discover_skills()`` to test for emptiness. *builtin*
    injects the shipped registry (tests, callers that already resolved one).
    *project_root* names the project the catalog is for; nothing in it adds skills.
    """
    del project_root  # the catalog is Core's own; a project contributes no skill to it
    return builtin or resolve_builtin_skill_catalog(local_repo=local_repo, prefer_local=prefer_local) or SkillRegistry.from_package()
