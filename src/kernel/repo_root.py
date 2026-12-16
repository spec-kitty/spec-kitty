"""Canonical repository root: the main working tree that owns a path.

This is the one answer to "which repository's main checkout does this path
belong to?" for every caller above ``kernel``: the upgrade runner and its
``requires_git_repository`` skip, the migration base, command entry points and
the charter layer. The rule and its probes live in
:func:`kernel.git_topology.git_main_worktree`; this module keeps the repo-root
return shape, the ``cache_clear`` hook and the two error types callers catch
and render (:class:`NotInsideRepositoryError`,
:class:`GitCommonDirUnavailableError`).

It answers a git question and never reads ``.kittify/``. Callers that read a
Spec Kitty project under the returned root must pass a path that is already
inside the project's own repository: for a git submodule without ``.kittify/``
inside a project this returns the submodule (#5411 is the open decision on
which directory such a submodule should use).

Key invariant: ``git rev-parse --git-common-dir`` stdout is CWD-relative in the
common case (``.git`` or ``../../.git``) and absolute only for linked
worktrees; :mod:`kernel.git_topology` resolves it against the probe directory
exactly once. Failures raise; there is no fallback (C-001).

This module moved here from ``charter.resolution``: the resolver is an
operational primitive the CLI needs whether or not any governance is in force,
and it lived in ``charter`` only because the layer rule forbade the reverse
import.
"""

from __future__ import annotations

from pathlib import Path

from kernel.git_topology import (
    GitTopologyUnavailableError,
    NotAGitRepositoryError,
    clear_caches as _clear_topology_caches,
    git_main_worktree,
)

__all__ = [
    "GitCommonDirUnavailableError",
    "NotInsideRepositoryError",
    "resolve_canonical_repo_root",
]


class NotInsideRepositoryError(RuntimeError):
    """Raised when ``resolve_canonical_repo_root`` is called outside any git repo.

    Also raised when the input path resolves to a location inside a ``.git/``
    directory itself, which the resolver treats as "not a valid project root".
    """

    def __init__(self, path: Path):
        self.path = path
        super().__init__(f"Path {path!r} is not inside a git repository. Spec Kitty requires a git-tracked project root.")


class GitCommonDirUnavailableError(RuntimeError):
    """Raised when ``git rev-parse --git-common-dir`` cannot be invoked.

    Covers binary-missing (``FileNotFoundError`` from ``subprocess.run``) and
    non-"not a git repository" failures (corrupt ``.git``, permission denied,
    etc.). Per C-001, neither failure has a fallback handler.
    """

    def __init__(self, path: Path, detail: str):
        self.path = path
        self.detail = detail
        super().__init__(f"git rev-parse --git-common-dir failed for {path!r}: {detail}. Install a supported git binary and retry.")


def resolve_canonical_repo_root(path: Path) -> Path:
    """Resolve ``path`` to the main working tree of the git repository that owns it.

    The function performs at most one ``git rev-parse --git-common-dir``
    invocation per cold call and zero on warm (cached) calls. A common dir that
    is not named ``.git`` (a submodule's absorbed ``<super>/.git/modules/<name>``)
    costs one extra cold ``git config --get core.worktree`` probe, also cached.
    See :func:`kernel.git_topology.git_main_worktree` for how the main working
    tree is derived from the common dir, including the submodule row (#2011,
    #5353) and the no-``core.worktree`` fallback.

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
