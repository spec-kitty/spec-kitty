"""Canonical repo root resolution via ``git rev-parse --git-common-dir``.

Contract: ``kitty-specs/unified-charter-bundle-chokepoint-01KP5Q2G/contracts/canonical-root-resolver.contract.md``

Key invariant: ``git rev-parse --git-common-dir`` stdout is CWD-relative in
the common case (e.g. ``.git`` or ``../../.git``). It is absolute only for
linked worktrees. Callers MUST resolve the returned path against ``cwd``.

This module is the sole canonical-root authority for the unified charter
bundle chokepoint (FR-003, FR-006, NFR-003). It raises loudly per C-001 — no
fallback handlers, no silent degradation.

In addition, this module is the charter-layer facade for resolution-tier
types from ``charter.offering.resolver`` (``ResolutionResult``, ``ResolutionTier``).
The runtime → charter → charter.offering boundary (ADR 2026-03-27-1, tightened by
mission ``charter-mediated-doctrine-selection-01KRTZCA``) requires runtime
modules under ``src/specify_cli/`` to reach charter offering artifacts only through
charter facades. ``ResolutionResult`` and ``ResolutionTier`` are re-exported
here as **pure re-exports** (object identity preserved). No behaviour, no
wrappers, no type aliases.
"""
from __future__ import annotations

from pathlib import Path

# Charter facade re-exports for charter.offering.resolver — see mission
# charter-mediated-doctrine-selection-01KRTZCA, contract
# contracts/charter-facade-modules.md.
from charter.offering.resolver import (
    ResolutionResult,
    ResolutionTier,
    asset_tier_candidates,
    mission_config_tier_candidates,
)

# The single git-topology probe (mission write-path-integrity-01KZZD69 WP01,
# #3373). This resolver is the richest historical copy — cached, classifying
# not-a-repo, ``.git``-interior detecting — and now consumes the unified
# primitive so the whole write path shares ONE canonicalization contract.
from kernel.git_topology import (
    GitTopologyUnavailableError,
    NotAGitRepositoryError,
    clear_caches as _clear_topology_caches,
    git_main_worktree,
)


class NotInsideRepositoryError(RuntimeError):
    """Raised when ``resolve_canonical_repo_root`` is called outside any git repo.

    Also raised when the input path resolves to a location inside a ``.git/``
    directory itself, which the resolver treats as "not a valid project root".
    """

    def __init__(self, path: Path):
        self.path = path
        super().__init__(
            f"Path {path!r} is not inside a git repository. "
            f"Charter resolution requires a git-tracked project root."
        )


class GitCommonDirUnavailableError(RuntimeError):
    """Raised when ``git rev-parse --git-common-dir`` cannot be invoked.

    Covers binary-missing (``FileNotFoundError`` from ``subprocess.run``) and
    non-"not a git repository" failures (corrupt ``.git``, permission denied,
    etc.). Per C-001, neither failure has a fallback handler.
    """

    def __init__(self, path: Path, detail: str):
        self.path = path
        self.detail = detail
        super().__init__(
            f"git rev-parse --git-common-dir failed for {path!r}: {detail}. "
            f"Install a supported git binary and retry."
        )


def resolve_canonical_repo_root(path: Path) -> Path:
    """Resolve ``path`` to the main working tree of the git repository that owns it.

    This answers a git question (which repository, which main checkout). It does
    not locate a Spec Kitty project: it never reads ``.kittify/``. Charter callers
    read ``.kittify/charter`` under the returned root, so they must pass a path
    that is already inside the project's own repository. For a git submodule
    without ``.kittify/`` inside a project, this returns the submodule, where no
    charter exists; which directory such a submodule's charter reads should use
    is an open decision (#5411). The rule itself lives in
    :func:`kernel.git_topology.git_main_worktree`; this facade keeps the charter
    error types.

    See ``contracts/canonical-root-resolver.contract.md`` for the full
    behavioral matrix and error surface. That contract is a frozen archived
    mission dossier (immutable under the archive-freeze gate), so #5353's
    changes are recorded here in live code rather than by editing it: both its
    submodule row (``<repo>/.git/modules``) and its "not parsing ``.git/config``
    for ``core.worktree``" non-goal are superseded by the submodule rule below
    (#5353) — this facade now reads a non-``.git`` common dir's own
    ``core.worktree`` to map a submodule back to its working tree. The function performs at most one
    ``git rev-parse --git-common-dir`` invocation per cold call and zero on
    warm (LRU-cached) calls. A common dir that is not named ``.git`` (a
    submodule's absorbed ``<super>/.git/modules/<name>``) costs one extra cold
    ``git config --get core.worktree`` probe, also cached.

    The rule and its probes live in :mod:`kernel.git_topology` (mission
    write-path-integrity-01KZZD69 WP01, #3373); see
    :func:`kernel.git_topology.git_main_worktree` for how the main working tree
    is derived from the common dir, including the submodule row (#2011, #5353)
    and the no-``core.worktree`` fallback. This facade preserves the
    repo-**root** return shape, the cache hook, and the historical error
    surface by mapping the kernel's typed errors onto
    :class:`NotInsideRepositoryError` / :class:`GitCommonDirUnavailableError`.

    Args:
        path: Any path (file or directory). May be absolute or relative. File
            inputs are normalized to their parent directory before invocation.

    Returns:
        Absolute path to the main working tree of the owning git repository
        (the parent of the common dir in the no-``core.worktree`` fallback).

    Raises:
        NotInsideRepositoryError: ``path`` is not inside any git repo, or is
            inside a ``.git/`` directory.
        GitCommonDirUnavailableError: ``git`` binary missing or
            ``git rev-parse --git-common-dir`` failed for any other reason.
    """
    try:
        return git_main_worktree(path)
    except NotAGitRepositoryError as exc:
        raise NotInsideRepositoryError(exc.path) from exc
    except GitTopologyUnavailableError as exc:
        raise GitCommonDirUnavailableError(exc.path, exc.detail) from exc


# Expose ``cache_clear`` on the public surface so tests that mutate the
# filesystem layout mid-run can reset the shared topology cache without
# reaching into the primitive. The attribute-assignment pattern is a
# deliberate, pre-existing shape mypy cannot model on a plain function.
resolve_canonical_repo_root.cache_clear = _clear_topology_caches  # type: ignore[attr-defined]


__all__ = [
    "GitCommonDirUnavailableError",
    "NotInsideRepositoryError",
    "ResolutionResult",
    "ResolutionTier",
    "asset_tier_candidates",
    "mission_config_tier_candidates",
    "resolve_canonical_repo_root",
]
