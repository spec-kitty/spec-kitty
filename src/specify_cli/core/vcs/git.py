"""
Git helpers
===========

Standalone helpers over the git CLI: reflog history, merge-base and changed-file
probes, and local branch-tip capture.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from kernel.clock import now_utc, parse_iso
from kernel.git import GitCommandError, changed_paths, tree_paths

from .types import OperationInfo


# =============================================================================
# Git-Specific Standalone Functions
# =============================================================================


def git_get_reflog(repo_path: Path, limit: int = 20) -> list[OperationInfo]:
    """
    Get git reflog as operation history.

    git-specific: Less powerful than jj operation log, but provides
    some visibility into repository history.

    Args:
        repo_path: Repository path
        limit: Maximum number of entries to return

    Returns:
        List of OperationInfo from reflog
    """
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(repo_path),
                "reflog",
                f"-{limit}",
                "--format=%H|%gD|%gs|%ci",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )

        if result.returncode != 0:
            return []

        operations = []
        for i, line in enumerate(result.stdout.strip().split("\n")):
            if not line:
                continue
            try:
                parts = line.split("|", 3)
                if len(parts) < 4:
                    continue

                commit_id = parts[0]
                description = parts[2]
                timestamp_str = parts[3]

                # Parse timestamp
                try:
                    timestamp = parse_iso(timestamp_str.replace(" ", "T").replace(" ", ""))
                except ValueError:
                    timestamp = now_utc()

                operations.append(
                    OperationInfo(
                        operation_id=f"reflog-{i}",
                        timestamp=timestamp,
                        description=description,
                        heads=[commit_id],
                        working_copy_commit=commit_id,
                        is_undoable=False,  # Git reflog entries aren't truly undoable
                        parent_operation=f"reflog-{i + 1}" if i < limit - 1 else None,
                    )
                )
            except (ValueError, IndexError):
                continue

        return operations

    except (subprocess.TimeoutExpired, OSError):
        return []


# =============================================================================
# Canonical merge-base / diff surface
# =============================================================================
#
# Single source of truth for the "git merge-base -> git diff --name-only"
# idiom (mission merge-base-diff-ssot-01KX44SD). Do NOT add another inline
# copy of this idiom elsewhere — consume these primitives instead.


def git_merge_base(repo: Path, ref_a: str, ref_b: str) -> str | None:
    """
    Return the merge-base commit SHA between two refs, or None.

    Runs ``git merge-base <ref_a> <ref_b>`` in ``repo``. Never raises for a
    git non-zero exit; degrades to None instead.

    Args:
        repo: Repository/worktree path to run the command in.
        ref_a: First ref (commit-ish).
        ref_b: Second ref (commit-ish).

    Returns:
        The stripped merge-base SHA, or None on non-zero exit or empty stdout.
    """
    result = subprocess.run(
        ["git", "merge-base", ref_a, ref_b],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        return None
    merge_base = result.stdout.strip()
    return merge_base or None


def _raise_if_timed_out(exc: GitCommandError, timeout: float | None) -> None:
    """Keep the helpers' documented contract: a timeout propagates as ``TimeoutExpired``."""
    if exc.timed_out:
        raise subprocess.TimeoutExpired(list(exc.argv), timeout if timeout is not None else 0) from exc


def git_diff_names(
    repo: Path,
    base: str,
    head: str,
    *,
    pathspec: str | None = None,
    diff_filter: str | None = None,
    timeout: float | None = None,
) -> tuple[str, ...]:
    """
    Return the ``--name-only`` changed-file set between two refs.

    Runs ``git diff --name-only [--diff-filter=<diff_filter>] <base> <head>
    [-- <pathspec>]`` in ``repo``, using the two-arg ``<base> <head>`` form
    (equivalent to ``<base>..<head>`` for ``--name-only``). ``base``/``head``
    are explicit refs — this does not assume ``head`` is ``HEAD``, so callers
    that need to diff a non-HEAD branch target (e.g. an upstream-only
    planning check) can do so directly.

    Args:
        repo: Repository/worktree path to run the command in.
        base: Base ref (commit-ish), typically a merge-base SHA.
        head: Head ref (commit-ish) to diff against ``base``.
        pathspec: Optional pathspec restricting the diff (``-- <pathspec>``).
        diff_filter: Optional ``--diff-filter`` value (e.g. ``"AMR"``).
        timeout: Optional subprocess timeout (seconds). When set and the diff
            exceeds it, ``subprocess.TimeoutExpired`` propagates — callers that
            want empty-on-timeout must wrap the call (mirrors ``subprocess``
            semantics; the surface never silently swallows a timeout).

    Returns:
        Tuple of exact repo-relative paths (NUL-safe, never stripped); empty tuple on
        non-zero exit.
    """
    result = git_diff_names_checked(repo, base, head, pathspec=pathspec, diff_filter=diff_filter, timeout=timeout)
    return () if result is None else result


def git_diff_names_checked(
    repo: Path,
    base: str,
    head: str,
    *,
    pathspec: str | None = None,
    diff_filter: str | None = None,
    timeout: float | None = None,
) -> tuple[str, ...] | None:
    """Fail-distinguishing variant of :func:`git_diff_names`.

    Identical command and output to :func:`git_diff_names`, except the failure
    mode is *distinguishable*: returns ``None`` when the ``git diff`` command
    exits non-zero, versus an empty tuple when the diff genuinely reports no
    changed files. Use this from **fail-closed** callers that must treat an
    undetermined diff differently from an empty one (e.g. the dependency-graph
    upstream-only-planning check, where a failed diff must block rather than be
    read as "no changes"). Callers that want empty-on-failure should use
    :func:`git_diff_names`, which is a thin wrapper mapping ``None`` → ``()``.

    Args:
        repo: Repository/worktree path to run the command in.
        base: Base ref (commit-ish), typically a merge-base SHA.
        head: Head ref (commit-ish) to diff against ``base``.
        pathspec: Optional pathspec restricting the diff (``-- <pathspec>``).
        diff_filter: Optional ``--diff-filter`` value (e.g. ``"AMR"``).
        timeout: Optional subprocess timeout (seconds); ``TimeoutExpired``
            propagates (not swallowed).

    Returns:
        Tuple of exact repo-relative paths on success (possibly
        empty); ``None`` on non-zero exit.
    """
    try:
        # renames=True: the old argv relied on git's default rename detection.
        paths = changed_paths(
            repo,
            base,
            head,
            renames=True,
            diff_filter=diff_filter,
            pathspecs=(pathspec,) if pathspec else (),
            timeout=timeout,
        )
    except GitCommandError as exc:
        # The documented contract: a failed diff is ``None`` (fail-closed
        # callers tell it from an empty diff); only a timeout propagates.
        _raise_if_timed_out(exc, timeout)
        return None
    return tuple(str(path) for path in paths)


def git_ls_tree_names_checked(
    repo: Path,
    rev: str,
    path: str,
    *,
    timeout: float | None = None,
) -> tuple[str, ...] | None:
    """Fail-distinguishing ``git ls-tree -r --name-only <rev> <path>``.

    Lists every blob recorded at *rev* under *path*, recursively (a
    directory path with a trailing ``/`` lists all files below it; a file
    path names the entry itself). The failure mode is *distinguishable*:
    returns ``None`` when ``git ls-tree`` exits non-zero (unknown *rev*,
    not a repository), versus an empty tuple when *rev* simply records
    nothing at *path*. Use it from fail-closed callers that must not read an
    unreadable base tree as "nothing there".

    Args:
        repo: Repository/worktree path to run the command in.
        rev: Tree-ish to inspect (commit-ish or tree SHA).
        path: Repo-relative path to list. Passed verbatim; callers own the
            safety of the segments they compose into it.
        timeout: Optional subprocess timeout (seconds); ``TimeoutExpired``
            propagates (not swallowed).

    Returns:
        Tuple of exact repo-relative entry names on success
        (possibly empty); ``None`` on non-zero exit.
    """
    try:
        entries = tree_paths(repo, rev, pathspecs=(path,), timeout=timeout)
    except GitCommandError as exc:
        # The documented contract: an unreadable tree is ``None``, not "nothing there".
        _raise_if_timed_out(exc, timeout)
        return None
    return tuple(sorted(str(entry) for entry in entries))


def git_rev_list_count(
    repo: Path,
    rev_range: str,
    *,
    pathspecs: tuple[str, ...] | None = None,
    timeout: float | None = None,
    full_history: bool = False,
) -> int | None:
    """Fail-closed ``git rev-list --count <rev_range> [-- <pathspecs>]``.

    Counts commits in a revision range, optionally restricted by pathspecs
    (a commit counts when its changed-path set intersects the pathspec
    match — exclude pathspecs such as ``":(exclude)kitty-specs"`` subtract
    a subtree from that match). Returns ``None`` when the command exits
    non-zero or its stdout is not a bare non-negative integer, so callers
    can fail closed instead of reading an undetermined count as zero
    (mirrors the ``*_checked`` fail-distinguishing primitives).

    Args:
        repo: Repository/worktree path to run the command in.
        rev_range: Revision range or rev-set argument, e.g. ``"HEAD..main"``.
        pathspecs: Optional pathspecs passed after ``--``; when given, only
            commits touching at least one matching path are counted.
        timeout: Optional subprocess timeout (seconds); ``TimeoutExpired``
            propagates (not swallowed).
        full_history: When ``True``, inserts ``--full-history`` immediately
            after ``--count`` (#4593 item1). This disables git's default
            history simplification, so a source commit that reaches the
            range only through a TREESAME merge (a merge whose diff against
            its followed parent is empty for the pathspec) is no longer
            pruned from the count. Without ``--simplify-merges``, this also
            means source-relevant merge commits themselves get counted, so
            the result is a conservative upper bound on the number of
            source commits, not an exact count — acceptable for message-only
            consumers (blocking decisions still derive from the full
            merge-base diff, not this count).

    Returns:
        The commit count on success; ``None`` on non-zero exit or
        non-numeric stdout.
    """
    cmd = ["git", "rev-list", "--count"]
    if full_history:
        cmd.append("--full-history")
    cmd.append(rev_range)
    if pathspecs:
        cmd.extend(["--", *pathspecs])
    result = subprocess.run(
        cmd,
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=timeout,
    )
    if result.returncode != 0:
        return None
    stdout = result.stdout.strip()
    if not stdout.isdigit():
        return None
    return int(stdout)


def capture_branch_tip(
    repo: Path,
    branch: str,
    *,
    env: dict[str, str] | None = None,
) -> str | None:
    """Resolve a local branch's tip SHA via ``git rev-parse --verify refs/heads/{branch}``.

    This is the canonical target-branch tip-capture authority for every
    classifier-tip caller (issue #4857): resolving the bare ``branch`` name
    (as the pre-consolidation call sites did) is ambiguous when a tag shares
    the branch's name — ``git rev-parse``/``git rev-parse --verify`` both
    resolve a branch+tag name collision to the **tag** SHA, not the branch
    tip (verified identical on git 2.43.0). Qualifying the ref as
    ``refs/heads/{branch}`` forces git to resolve the **branch** tip
    deterministically, matching the pattern ``merge/preflight.py`` and
    ``_coordination_doctor.py`` already use for the same target-branch-tip
    question. ``--verify`` keeps the single-object guarantee and the clean
    non-zero-exit-on-missing behaviour.

    ``env`` is accepted for merge-env pass-through parity with sibling
    helpers, but is inert here: ``rev-parse`` resolves refs from the local
    repository's ref store and does not consult the merge-identity
    environment variables (author/committer name/email) those siblings
    exist to control.

    Args:
        repo: Repository/worktree path to run the command in.
        branch: A plain local branch name (never a SHA, a qualified ref, or
            a remote-tracking ref — out of contract for this helper's
            ``refs/heads/`` domain).
        env: Optional environment mapping passed through to the subprocess
            call (inert for this specific git invocation; see above).

    Returns:
        The branch tip SHA on success; ``None`` when the branch does not
        exist or the command otherwise fails. Never raises on a git
        failure.
    """
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"refs/heads/{branch}"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        return None
    sha = result.stdout.strip()
    return sha or None


def merge_base_changed_files_checked(
    worktree: Path,
    base_ref: str,
    *,
    pathspec: str | None = None,
    diff_filter: str | None = None,
) -> tuple[str, ...] | None:
    """Fail-distinguishing variant of :func:`merge_base_changed_files`.

    Composes ``git_merge_base(worktree, "HEAD", base_ref)`` then
    :func:`git_diff_names_checked`. Returns ``None`` when the changed set could
    not be determined, versus an empty tuple when the diff genuinely reports no
    changes. ``git_merge_base`` cannot tell "no common ancestor" (exit 1) from a
    git failure such as an unresolvable ref (exit 128) — both are ``None`` — so
    the checked variant treats both as undetermined (fail closed). Use this from
    guards; advisory callers use :func:`merge_base_changed_files`.

    Returns:
        Exact repo-relative paths (possibly empty); ``None`` on merge-base or
        diff failure.
    """
    merge_base = git_merge_base(worktree, "HEAD", base_ref)
    if merge_base is None:
        return None
    return git_diff_names_checked(worktree, merge_base, "HEAD", pathspec=pathspec, diff_filter=diff_filter)


def merge_base_changed_files(
    worktree: Path,
    base_ref: str,
    *,
    pathspec: str | None = None,
    diff_filter: str | None = None,
) -> tuple[str, ...]:
    """
    HEAD-relative convenience: changed files since the merge-base with ``base_ref``.

    Composes ``git_merge_base(worktree, "HEAD", base_ref)`` then
    ``git_diff_names(worktree, merge_base, "HEAD", ...)``. Not for diff
    targets other than HEAD — callers that need to diff a non-HEAD branch
    target (e.g. an upstream-only planning check) must call
    ``git_merge_base``/``git_diff_names`` directly instead.

    Args:
        worktree: Repository/worktree path to run the commands in.
        base_ref: Ref to compute the merge-base against HEAD.
        pathspec: Optional pathspec restricting the diff (``-- <pathspec>``).
        diff_filter: Optional ``--diff-filter`` value (e.g. ``"AMR"``).

    Returns:
        Changed-file tuple; empty tuple on any failure (no merge-base, or
        diff failure).
    """
    checked = merge_base_changed_files_checked(worktree, base_ref, pathspec=pathspec, diff_filter=diff_filter)
    return checked if checked is not None else ()
