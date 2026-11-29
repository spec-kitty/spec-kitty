"""Low-level git probes / primitives for the merge seam.

Mission #2057 (decompose ``cli/commands/merge.py``) — IC-03 / WP03.

Branch/tree/porcelain git primitives moved byte-for-byte out of the command
shim. Includes the PUBLIC :func:`path_is_under_worktrees` predicate consumed by
``doctor.py`` and ``agent/mission.py``; the shim re-exports it so those importers
need zero edits (FR-006). One-way imports (C-006/INV-2): this module never
imports the command shim.
"""

from __future__ import annotations

import contextlib
import re
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from rich.console import Console

from kernel.git import (
    GitCommandError,
    StatusEntry,
    changed_entries,
    changed_paths,
    commit_paths,
    commit_tree,
    merge_tree,
    status_entries,
    tree_entry,
)
from kernel.git.read_cache import cached_object_read
from specify_cli.cli.console import console
from specify_cli.coordination.coherence import CheckoutRole, ResidueContext
from specify_cli.coordination.surface_resolver import is_under_worktrees_segment
from specify_cli.core.constants import KITTIFY_DIR
from specify_cli.core.git_ops import run_command
from specify_cli.git.destructive_guard import (
    DestructiveOpRefused,
    assert_checkout_on_target,
    guarded_reset_hard,
)
from specify_cli.git.ref_advance import ResidueClassifier
from specify_cli.git.merge_tree_probe import merge_tree_write_tree_available, remerge_diff_available
from specify_cli.consolidation._constants import LINEAR_HISTORY_REJECTION_TOKENS, logger


def _lane_already_integrated(repo_root: Path, lane_branch: str, mission_branch: str) -> bool:
    """Return True when ``lane_branch`` carries no commits absent from ``mission_branch``.

    FR-037 (#1772 Bug 3): the lane-skip decision must gate on the ACTUAL lane
    tree state vs. the mission branch — never on a per-WP ``done`` status, which
    a prior aborted merge may have recorded before any code was integrated.
    Uses ``git rev-list <lane> ^<mission>``: an empty result means every lane
    commit is already reachable from the mission branch, so re-merging would be
    a genuine no-op. A non-empty result means real, un-integrated lane work
    remains and the lane MUST be merged.
    """
    ret, out, _err = run_command(
        ["git", "rev-list", "--count", lane_branch, f"^{mission_branch}"],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    if ret != 0:
        # Unknown ref / git error — be conservative and do NOT treat as
        # integrated, so the lane merge runs and any real error surfaces there.
        return False
    return bool(out.strip() == "0")


def _branch_trees_equal(repo_root: Path, source_branch: str, target_branch: str) -> bool:
    """Return True when two refs currently expose identical trees.

    Squash merges do not preserve ancestry, so reachability is the wrong
    idempotency predicate for "the squash payload already landed". For that
    recovery path we need the content-level question: would merging source into
    target produce any tree changes?
    """
    ret, _out, _err = run_command(
        ["git", "diff", "--quiet", source_branch, target_branch],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    return bool(ret == 0)


def path_is_under_worktrees(path: Path) -> bool:
    """Return True when ``path`` lies under the ``.worktrees/`` directory.

    FR-035 / #1772 Bug 0: nested-worktree paths (``.worktrees/<m>-coord/…``)
    must never be staged via ``git add`` from finalize/recovery/merge flows,
    and ``spec-kitty doctor`` flags such content when it is already tracked.
    This is the single reusable predicate for that decision (Randy Reducer:
    one guard, not per-call-site copies). It is path-shape based — it does not
    touch the filesystem — so it works for both real paths and committed-tree
    relative paths.

    Delegates to the blessed seam primitive
    :func:`coordination.surface_resolver.is_under_worktrees_segment` (C-SEAM-1):
    one shape-proposal predicate, not a per-module copy. The constants
    ``WORKTREES_DIR`` and the seam's ``_WORKTREES_SEGMENT`` are both
    ``".worktrees"``, so the membership check is identical.
    """
    return bool(is_under_worktrees_segment(path))


def _raw_porcelain_status(repo_root: Path) -> tuple[int, tuple[StatusEntry, ...]]:
    """Return ``(returncode, entries)`` for ``git status --porcelain`` in *repo_root*.

    The entries are typed :class:`~kernel.git.StatusEntry` records read from
    NUL-delimited output, so a path git would quote (a space, non-ASCII) and the
    leading status column of a modified-but-not-staged file (``" M path"``) are
    carried as data rather than re-parsed from a rendered line. The post-merge
    working-tree invariant MUST see every divergent entry, including the first.

    A failed ``git status`` is reported as ``(git's exit code, ())`` so the one
    caller that reads it (the post-merge invariant) refuses the merge through its
    own restore-and-exit path (fail closed) instead of crashing with a traceback.
    """
    try:
        return 0, status_entries(repo_root, untracked=None)
    except GitCommandError as exc:
        return exc.returncode, ()


def _classify_porcelain_lines(
    entries: Sequence[StatusEntry],
    expected_paths: set[str],
    *,
    residue_predicate: Callable[[str], bool] | None = None,
) -> tuple[list[StatusEntry], int]:
    """Classify ``git status --porcelain`` entries into offending vs ignored.

    Returns a 2-tuple ``(offending_entries, skipped_untracked_count)`` where:

    * ``offending_entries`` — entries that represent unexpected divergence from HEAD
      (tracked modifications, deletions, renames, …).
    * ``skipped_untracked_count`` — number of ``??`` (untracked) entries that were
      silently dropped because untracked files cannot diverge from HEAD.

    Entries whose path is in *expected_paths* are dropped because the
    immediately-following safe_commit will persist those files and they are
    therefore expected to be dirty at this point in the flow.

    Lines whose path is recognized by *residue_predicate* are also dropped:
    these are coordination-owned planning/status artifacts whose stale primary
    copies are legitimate residue after a coordination-topology merge (FR-012 /
    #1878).  The predicate is the single residue authority
    (:func:`specify_cli.coordination.coherence.is_coord_residue_churn` — WP12
    retired the former ``mission_runtime`` predicate onto this owner leg) — no
    second residue literal is carried here.

    Lines whose path is recognized by
    :func:`specify_cli.coordination.coherence.is_self_bookkeeping_churn` are also
    dropped: these are spec-kitty's own bookkeeping files (``meta.json``,
    encoding-provenance JSONL, ``kitty-ops/<ULID>.jsonl`` Op-record orphans) that
    must not block dirty-tree gates (#2251 / FR-001 / G-5 invariant).  The
    delegation mirrors the ``residue_predicate`` pattern — no second literal here.
    (WP11 retired the former ``mission_runtime`` self-bookkeeping predicate onto
    this owner-module leg; only the self-bookkeeping check moved, not the residue
    leg — callers still supply their own topology-aware ``residue_predicate``.)

    Paths are compared as data (``str(entry.path)`` and, for a rename or copy,
    ``str(entry.orig_path)``), never re-parsed from a rendered line, so a path
    git would quote is matched exactly like any other. A rename is exempt only
    when both its new and its source path are exempt; otherwise the source
    deletion would be hidden behind an expected destination.
    """
    from specify_cli.coordination.coherence import is_self_bookkeeping_churn

    def _is_exempt(path_part: str) -> bool:
        if path_part in expected_paths:
            return True
        if residue_predicate is not None and residue_predicate(path_part):
            return True
        return bool(is_self_bookkeeping_churn(path_part))

    offending: list[StatusEntry] = []
    skipped_untracked = 0
    for entry in entries:
        if entry.is_untracked:
            skipped_untracked += 1
            continue  # untracked files cannot diverge from HEAD
        # A rename/copy is exempt only when BOTH sides are: exempting on the
        # new path alone would hide the deletion of the source path.
        sides = [str(entry.path)]
        if entry.orig_path is not None:
            sides.append(str(entry.orig_path))
        if all(_is_exempt(side) for side in sides):
            continue
        offending.append(entry)
    return offending, skipped_untracked


def _is_linear_history_rejection(stderr: str) -> bool:
    """Return True if git push stderr indicates a linear-history rejection.

    Case-insensitive substring match against the locked token list.
    Fail-open: returns False for unrecognised rejection messages.
    """
    haystack = stderr.lower()
    return any(token.lower() in haystack for token in LINEAR_HISTORY_REJECTION_TOKENS)


def _emit_remediation_hint(hint_console: Console) -> None:
    """Print a remediation hint for linear-history push rejections."""
    hint_console.print(
        "\n[yellow]Push rejected by linear-history protection.[/yellow]\n"
        "Try [cyan]spec-kitty consolidate --strategy squash[/cyan], or set "
        f"[cyan]merge.strategy: squash[/cyan] in [cyan]{KITTIFY_DIR}/config.yaml[/cyan].\n"
    )


@dataclass(frozen=True)
class LagResidueContext:
    """What a ``reset --hard HEAD`` of a checkout that merely LAGS its own HEAD may discard (#5965 / #5966).

    ``lag_paths`` are the paths HEAD changed since the checkout was last in step with it
    (``base_sha``) while the checkout itself still matches ``base_sha``: the reset only
    regenerates them from HEAD, so they are not an only copy. ``inner`` (a Mission
    :class:`~specify_cli.coordination.coherence.ResidueContext`, when one is readable) adds
    the Mission's own regenerable residue. Anything else dirty is the operator's.
    """

    lag_paths: frozenset[str]
    inner: ResidueClassifier | None = None

    def is_disposable(self, path: str) -> bool:
        return path in self.lag_paths or (self.inner is not None and self.inner.is_disposable(path))

    def for_checkout(self, repo_root: Path, worktree: Path) -> ResidueClassifier:
        inner = self.inner.for_checkout(repo_root, worktree) if self.inner is not None else None
        return LagResidueContext(self.lag_paths, inner)


def lag_residue_context(checkout: Path, base_sha: str | None, inner: ResidueClassifier | None = None) -> LagResidueContext:
    """The :class:`LagResidueContext` for ``checkout`` relative to the tip ``base_sha`` it was last in step with.

    A path counts as lag only when HEAD changed it since ``base_sha`` AND neither the working
    tree nor the index differs from ``base_sha`` there: an edit on top of the stale copy is
    not regenerable. A missing ``base_sha`` or a git error yields no lag paths (strictest).
    """
    if base_sha is None:
        return LagResidueContext(frozenset(), inner)
    try:
        head_moved = {path.as_posix() for path in changed_paths(checkout, base_sha, "HEAD")}
        edited = {path.as_posix() for path in (*changed_paths(checkout, base_sha), *changed_paths(checkout, base_sha, cached=True))}
    except GitCommandError:
        return LagResidueContext(frozenset(), inner)
    return LagResidueContext(frozenset(head_moved - edited), inner)


def mission_residue_context(repo_root: Path, mission_slug: str | None) -> ResidueContext | None:
    """The repository-root :class:`ResidueContext` of ``mission_slug``; ``None`` when it cannot be built (strictest)."""
    if mission_slug is None:
        return None
    from specify_cli.core.paths import MissionMetaReadError

    try:
        return ResidueContext.for_mission(repo_root, mission_slug, CheckoutRole.REPOSITORY_ROOT)
    except (FileNotFoundError, MissionMetaReadError):
        return None


def _refresh_primary_checkout_after_merge(
    repo_root: Path,
    expected_branch: str | None = None,
    *,
    mission_slug: str | None = None,
    lag_base_sha: str | None = None,
) -> None:
    """Force the primary checkout's tracked files to match HEAD.

    The target ref is advanced from a detached merge worktree, so the primary
    checkout's index/worktree can lag behind the new HEAD. A path checkout does
    not remove rename sources in sparse-checkout repos; hard reset does.
    Merge preflight requires a clean tracked worktree before this point, so this
    must only discard stale tracked state created by the ref update.

    ``expected_branch`` (WP03/T011, #4752 defense-in-depth): when supplied,
    this refuses to run ``reset --hard`` unless ``repo_root`` is currently
    checked out on ``expected_branch``. The merge preflight
    (``_pre_mutation_safety_preflight``) already asserts this before any
    mutation runs, so on the normal path this check always passes and behavior
    is unchanged; it exists so that even a bypassed/skipped preflight cannot
    reach this ``reset --hard`` against an off-target checkout. ``None`` (the
    default — used by call sites that exercise this helper directly, e.g.
    targeted unit tests) preserves the pre-guard behavior exactly.

    The reset is routed through :func:`guarded_reset_hard` (#5965 / #5966): it discards the
    stale lag the ref update left (``lag_base_sha``, the target tip this run started from) and
    the Mission's own regenerable residue (``mission_slug``), and REFUSES, with a warning and
    nothing reset, when anything else is dirty. Without either argument the context is the
    strictest: only a clean checkout is reset.
    """
    if expected_branch is not None:
        try:
            assert_checkout_on_target(repo_root, expected_branch)
        except DestructiveOpRefused:
            console.print(f"[yellow]Warning:[/yellow] skipping post-merge working-tree refresh: {repo_root} is not checked out on {expected_branch!r}.")
            return

    context = lag_residue_context(repo_root, lag_base_sha, mission_residue_context(repo_root, mission_slug))
    try:
        guarded_reset_hard(repo_root, "HEAD", context=context)
    except DestructiveOpRefused as refusal:
        console.print(f"[yellow]Warning:[/yellow] skipping post-merge working-tree refresh: it would discard local changes in {repo_root}.\n{refusal}")
        return
    except RuntimeError as failure:
        console.print(f"[yellow]Warning:[/yellow] post-merge working-tree refresh failed: {failure}")
        return

    ret_refresh, out_refresh, err_refresh = run_command(
        ["git", "update-index", "--refresh"],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    if ret_refresh != 0:
        # Non-zero is expected when files truly differ from HEAD. The invariant
        # check below is the contract; this refresh is just stat reconciliation.
        logger.debug(
            "post-merge index refresh reported divergence (this is informational): %s",
            (out_refresh or err_refresh or "").strip(),
        )


def _paths_have_status_changes(repo_root: Path, paths: list[Path]) -> bool:
    """Return True when any requested path differs from HEAD or is untracked."""
    normalized: list[str] = []
    for path in paths:
        candidate = path
        if candidate.is_absolute():
            with contextlib.suppress(ValueError):
                candidate = candidate.relative_to(repo_root)
        normalized.append(str(candidate))

    try:
        return bool(status_entries(repo_root, pathspecs=normalized, untracked=None))
    except GitCommandError as exc:
        # Guard: an unreadable status counts as "changed" (fail closed) so the
        # bookkeeping commit is attempted rather than skipped.
        logger.warning(
            "Could not inspect post-merge bookkeeping paths before commit: %s",
            exc.stderr.strip(),
        )
        return True


def _is_git_repo(path: Path) -> bool:
    """Return True when *path* is inside a git working tree."""
    import subprocess as _subprocess

    probe = _subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=str(path),
        capture_output=True,
        text=True,
    )
    return probe.returncode == 0 and probe.stdout.strip() == "true"


def _has_branch_ref(repo_root: Path, ref_name: str) -> bool:
    """Return True when a local branch/ref resolves to a commit."""
    retcode, _stdout, _stderr = run_command(
        ["git", "rev-parse", "--verify", f"{ref_name}^{{commit}}"],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    return bool(retcode == 0)


# ---------------------------------------------------------------------------
# Reconciliation-gate probes (S-D / #5001) — reachability + patch-id equivalence.
#
# These are the ONLY git authority the Terminus Reconciliation Gate
# (:mod:`specify_cli.consolidation.reconciliation`) consults: the tree at the target ref
# cannot be faked by the bookkeeping that is itself wrong (D3). Every probe here
# is bounded — a single ``merge-base --is-ancestor`` per commit, or a
# ``rev-list``/``patch-id`` over the small ``base..tip`` post-merge window — so
# the verifier is O(#approved-WP-commits), never O(repo history) (NFR-003).
# ---------------------------------------------------------------------------


class GitProbeError(RuntimeError):
    """A window probe could NOT be evaluated because the underlying git command errored.

    #5001 pre-merge FOLD-3: the window probes (:func:`commits_in_range`,
    :func:`patch_ids_in_range`) must distinguish a *genuinely empty* range from a
    *git error* (an unresolvable ref, a corrupt object store, a transient
    failure). Collapsing an error to ``[]`` reads to the verifier as "no
    excluded/unattributable content" and passes vacuously (fail-OPEN). Raising
    this instead lets the caller REFUSE (fail-closed), matching the
    :func:`sha_reachable_from` discipline where an error counts against the tree,
    never for it.
    """


class MergeDriverNotRegisteredError(GitProbeError):
    """:func:`driver_replay_expected_bytes` found no registered merge driver for the path (#5867).

    Raised when ``git check-attr`` succeeded and named no ``merge=<key>`` value, and when the
    named key has no registry entry or a command shape the replay cannot parse (no driver it can
    run); a failed ``git check-attr`` raises a plain :class:`GitProbeError`. A subclass, so every caller that
    refuses on :class:`GitProbeError` still does; the squash projection refusal reads it to tell
    a deterministic cause (no driver) from a probe failure.
    """


class MergeDriverFailedError(GitProbeError):
    """The registered merge driver could not reconcile the path (#5867).

    Raised for a driver that refused the content (e.g. malformed rows) and for a registered
    command with no driver body. Deterministic: a
    re-run repeats it. A :class:`GitProbeError` subclass, so existing catchers are unchanged.
    """


def _probe_key(name: str) -> tuple[str, str]:
    """The read cache key of one commit-id probe (#7848); the ids themselves are its ``revs``."""
    return ("git_probes", name)


def sha_reachable_from(repo_root: Path, sha: str, ref: str) -> bool:
    """Return True iff *sha* is an ancestor of (reachable from) *ref*.

    Uses ``git merge-base --is-ancestor`` (exit 0 ⇒ reachable, exit 1 ⇒ not).
    An empty *sha*, a git error, or an unknown ref is treated as NOT reachable
    (fail-closed for the approved-reachability check: a commit we cannot prove
    reachable is treated as missing, never as present).
    """
    if not sha:
        return False

    def read() -> int:
        ret, _out, _err = run_command(
            ["git", "merge-base", "--is-ancestor", sha, ref],
            capture=True,
            check_return=False,
            cwd=repo_root,
        )
        return int(ret)

    # Inside a consolidate run a definite answer about two commit ids is read once (#7848);
    # an error (neither 0 nor 1) is asked again.
    return cached_object_read(repo_root, (sha, ref), _probe_key("is-ancestor"), read, store_if=lambda code: code in (0, 1)) == 0


def commit_in_clone(repo_root: Path, sha: str) -> bool:
    """True iff *sha* names a commit in this clone; False when it does not.

    ``git rev-parse --verify --quiet <sha>^{commit}`` exits 1 when the object is absent (another
    clone's SHA, a garbage-collected object). Any other failure raises :class:`GitProbeError`, so
    a broken git read is never mistaken for "not in this clone".
    """
    ret, _out, err = run_command(
        ["git", "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    if ret in (0, 1):
        return ret == 0
    raise GitProbeError(f"git rev-parse --verify {sha} exited {ret}: {err.strip()}")


def commit_id_in_clone(repo_root: Path, sha: str) -> str | None:
    """The commit id ``rev-parse --verify --quiet <sha>^{commit}`` prints, ``None`` when absent from the clone.

    A full id that names a tag object prints the tagged commit's id, which differs from *sha*, so
    a caller that needs the id to be the commit itself compares the result. Any failure other than
    "absent" (exit 1) raises :class:`GitProbeError`.
    """
    ret, out, err = run_command(["git", "rev-parse", "--verify", "--quiet", f"{sha}^{{commit}}"], capture=True, check_return=False, cwd=repo_root)
    if ret == 1:
        return None
    if ret != 0:
        raise GitProbeError(f"git rev-parse --verify {sha[:12]} exited {ret}: {(err or '').strip()}")
    return (out or "").strip()


def last_commit_touching(repo_root: Path, rev: str, pathspec: str) -> str | None:
    """The newest commit reachable from *rev* that touched *pathspec* (``git log -1 --full-history``), else ``None``.

    ``--full-history`` keeps a side branch a merge made TREESAME from being pruned, so any commit
    that ever touched the path counts. A ``git log`` failure raises :class:`GitProbeError`.
    """
    argv = ["git", "log", "-1", "--no-show-signature", "--full-history", "--format=%H", rev, "--", pathspec]
    ret, out, err = run_command(argv, capture=True, check_return=False, cwd=repo_root)
    if ret != 0:
        raise GitProbeError(f"git log -1 {rev[:12]} -- {pathspec} failed (exit {ret}): {(err or '').strip()}")
    return (out or "").strip() or None


def earliest_first_parent_adding(repo_root: Path, branch: str, pathspec: str) -> str | None:
    """The oldest first-parent commit of *branch* that adds a file under *pathspec*, else ``None``.

    A merge commit is diffed against its first parent (``--diff-merges=first-parent``). A ``git log``
    failure raises :class:`GitProbeError`.
    """
    argv = [
        "git",
        "log",
        "--no-show-signature",
        "--first-parent",
        "--diff-merges=first-parent",
        "--no-patch",
        "--reverse",
        "--diff-filter=A",
        "--format=%H",
        branch,
        "--",
        pathspec,
    ]
    ret, out, err = run_command(argv, capture=True, check_return=False, cwd=repo_root)
    if ret != 0:
        raise GitProbeError(f"git log --first-parent {branch} failed (exit {ret}): {(err or '').strip()}")
    for line in (out or "").splitlines():
        if line.strip():
            return line.strip()
    return None


def is_ancestor_strict(repo_root: Path, ancestor: str, descendant: str) -> bool:
    """True iff *ancestor* is an ancestor of (or equal to) *descendant*; raises on a git failure.

    ``git merge-base --is-ancestor`` exits 0 (ancestor) or 1 (not); any other exit raises
    :class:`GitProbeError`. Unlike :func:`sha_reachable_from`, which reads every failure as
    "not reachable", this lets a caller tell a real answer from a probe it could not run. Both
    commits must be in the clone (:func:`commit_in_clone`); an absent one is a git failure here.
    """
    ret, _out, err = run_command(
        ["git", "merge-base", "--is-ancestor", ancestor, descendant],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    if ret in (0, 1):
        return ret == 0
    raise GitProbeError(f"git merge-base --is-ancestor {ancestor} {descendant} exited {ret}: {err.strip()}")


def resolve_commit(repo_root: Path, ref: str) -> str:
    """Return the commit SHA *ref* names now (``git rev-parse --verify <ref>^{commit}``).

    Raises :class:`GitProbeError` when *ref* does not resolve to a commit. A caller that
    needs a reference frozen before a run mutates anything (the approved-bound anchors)
    resolves it here once; a branch name would move with the run.
    """

    def read() -> str:
        ret, out, err = run_command(
            ["git", "rev-parse", "--verify", f"{ref}^{{commit}}"],
            capture=True,
            check_return=False,
            cwd=repo_root,
        )
        sha = (out or "").strip()
        if ret != 0 or not sha:
            raise GitProbeError(f"git rev-parse --verify {ref}^{{commit}} failed (exit {ret}): {(err or '').strip()}")
        return sha

    # Only a commit id is read once per run (#7848); a branch name is resolved every time.
    return cached_object_read(repo_root, (ref,), _probe_key("resolve-commit"), read)


def commits_in_range(repo_root: Path, base: str, tip: str) -> list[str]:
    """Return the SHAs reachable from *tip* but not *base* (``git rev-list base..tip``).

    The bounded window the reconciliation claim + excluded-check operate over.
    A successful ``rev-list`` with no output is a *genuinely empty* range and
    returns ``[]``. A git ERROR (an unresolvable ref, corrupt store, …) is NOT an
    empty range — it means the window could not be evaluated — so it raises
    :class:`GitProbeError` (fail-closed; #5001 FOLD-3). Callers that build the
    claim translate that into a REFUSE-shaped claim; the verifier translates it
    into a REFUSE result — never a vacuous PASS.
    """

    def read() -> tuple[str, ...]:
        ret, out, err = run_command(
            ["git", "rev-list", f"{base}..{tip}"],
            capture=True,
            check_return=False,
            cwd=repo_root,
        )
        if ret != 0:
            raise GitProbeError(f"git rev-list {base}..{tip} failed (exit {ret}): {(err or '').strip()}")
        return tuple(line for line in out.splitlines() if line.strip())

    return list(cached_object_read(repo_root, (base, tip), _probe_key("range"), read))


def commits_on_ancestry_path(repo_root: Path, base: str, tip: str, *, no_merges: bool = False) -> list[str]:
    """Return the SHAs of ``base..tip`` that descend from *base* (``git rev-list --ancestry-path base..tip``).

    ``base..tip`` (:func:`commits_in_range`) also holds every commit a merge brought in beside
    *base*, which *base* cannot reach but which never came after it. The ancestry path keeps only
    the commits made on top of *base* (#7860 review 5: a planning work package's window starts at
    its claim commit). *no_merges* also drops every merge commit (``--no-merges``, #7860 review 6:
    a merge that resolved a conflict can carry a change made before *base*). An empty result is a
    genuinely empty path; a git error raises :class:`GitProbeError` (fail closed), as
    :func:`commits_in_range` does.
    """
    args = ["git", "rev-list", "--ancestry-path", *(["--no-merges"] if no_merges else []), f"{base}..{tip}"]
    ret, out, err = run_command(args, capture=True, check_return=False, cwd=repo_root)
    if ret != 0:
        raise GitProbeError(f"{' '.join(args)} failed (exit {ret}): {(err or '').strip()}")
    return [line for line in out.splitlines() if line.strip()]


def patch_id_of(repo_root: Path, sha: str) -> str:
    """Return the stable patch-id of *sha* — the identity of the CHANGE, not the commit.

    Patch-id equivalence lets the excluded-commit check catch cherry-picked,
    rebased, or re-lettered copies of canceled code: the same diff under a new
    SHA maps to the same patch-id (#4945 / #4977 / contract postcondition 1).
    Returns ``""`` when the commit has a genuinely empty diff (e.g. a merge
    commit) — a successful ``git show`` with nothing for ``git patch-id`` to
    hash — so an empty patch-id is never matched and a merge commit can never
    be mistaken for excluded content.

    Raises :class:`GitProbeError` when ``git show`` itself ERRORS (non-zero
    exit — an unresolvable sha, a corrupt object store, …). #5001 FOLD-3-lite:
    a git error is NOT a legitimate empty patch-id — collapsing it to ``""``
    reads to callers (``patch_ids_in_range``, the closed-world content scan,
    the excluded/authored claim collectors) as "no content" and lets an
    un-attributable content commit whose probe transiently errored ship
    undetected (fail-OPEN). Raising here lets those callers REFUSE/propagate
    instead, matching the :func:`commits_in_range` discipline.

    ``git show <sha> | git patch-id --stable`` needs stdin piping, which
    :func:`run_command` does not expose, so this uses ``subprocess`` directly
    (mirrors :func:`_raw_porcelain_status`).
    """
    import subprocess as _subprocess

    if not sha:
        return ""
    show = _subprocess.run(
        # #5604 review fold R1: no signature check, colour or external diff in the patch that is hashed.
        ["git", "show", "--no-show-signature", "--no-color", "--no-ext-diff", sha],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if show.returncode != 0:
        raise GitProbeError(f"git show {sha} failed (exit {show.returncode}): {(show.stderr or '').strip()}")
    pid = _subprocess.run(
        ["git", "patch-id", "--stable"],
        input=show.stdout,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    fields = pid.stdout.split()
    return fields[0] if fields else ""


def patch_ids_in_range(repo_root: Path, base: str, tip: str) -> set[str]:
    """Patch-ids of every non-empty-diff commit in ``base..tip`` (bounded window).

    O(#commits in the window), never O(repo history) (NFR-003). Merge commits
    (empty patch-id) are dropped so they never masquerade as excluded content.
    Propagates :class:`GitProbeError` from :func:`commits_in_range` when the
    window cannot be evaluated (fail-closed; #5001 FOLD-3) — never a silent empty
    set on a git error.
    """
    ids: set[str] = set()
    for sha in commits_in_range(repo_root, base, tip):
        pid = patch_id_of(repo_root, sha)
        if pid:
            ids.add(pid)
    return ids


def first_parent_commits_in_range(repo_root: Path, base: str, tip: str) -> list[str]:
    """Return the FIRST-PARENT SHAs reachable from *tip* but not *base* (newest-first).

    ``git rev-list --first-parent base..tip`` — the lane's OWN authorship spine.
    A commit that a lane *merged in* from another branch (a second parent of a
    merge commit) is NOT on the first-parent spine, so it is excluded. This is the
    structural signal the closed-world excluded check (S-D / #4945/#4977/#4981)
    relies on to distinguish a lane's genuinely-authored work from a removed WP's
    commit smuggled into a carrier lane's history via a merge: the smuggled commit
    rides a second-parent branch and is never counted as approved authorship.

    A successful ``rev-list`` with no output is a *genuinely empty* range and
    returns ``[]``. A git ERROR (an unresolvable ref, corrupt store, …) is NOT an
    empty range — it means the spine could not be evaluated — so it raises
    :class:`GitProbeError` (fail-closed; #5013 F7). This mirrors
    :func:`commits_in_range`: collapsing an error to ``[]`` reads as "no authored
    content" and lets an unattributable blob PASS vacuously (fail-OPEN). Callers
    that build the claim tolerate the raise (an unresolvable lane yields no
    authorship, never a spurious refusal); the verifier's window scan translates it
    into a REFUSE.
    """
    ret, out, err = run_command(
        ["git", "rev-list", "--first-parent", f"{base}..{tip}"],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    if ret != 0:
        raise GitProbeError(f"git rev-list --first-parent {base}..{tip} failed (exit {ret}): {(err or '').strip()}")
    return [line for line in out.splitlines() if line.strip()]


def blob_id_at(repo_root: Path, ref: str, path: str) -> str:
    """Return the blob object id of *path* in the tree at *ref* (``git rev-parse ref:path``).

    The CONTENT identity of a file — squash-sound, since a squash merge preserves
    tree/blob content while destroying lane-tip SHAs and per-commit patch-ids
    (#5013). Raises :class:`GitProbeError` on any git error, INCLUDING an absent
    path: the squash content axis only ever calls this for an Added/Modified path
    (a Deleted path is skipped before the call), so an "unexpected empty" blob for
    an A/M path is a genuine probe failure that must REFUSE, never be inferred as a
    deletion (#5013 F1). The caller therefore distinguishes "A/M path but the probe
    errored" (→ REFUSE) from "D path" (skipped) purely by which paths it feeds here.
    """
    ret, out, err = run_command(
        ["git", "rev-parse", f"{ref}:{path}"],
        capture=True,
        check_return=False,
        cwd=repo_root,
    )
    if ret != 0:
        raise GitProbeError(f"git rev-parse {ref}:{path} failed (exit {ret}): {(err or '').strip()}")
    blob: str = (out or "").strip()
    if not blob:
        raise GitProbeError(f"git rev-parse {ref}:{path} returned no blob id")
    return blob


def changed_paths_in_range(repo_root: Path, base: str, tip: str) -> list[tuple[str, str]]:
    """Return ``(status, path)`` pairs for the aggregate diff ``base..tip``.

    ``git diff --name-status --no-renames base..tip`` — the paths whose content
    differs between the two trees, each tagged with its status letter (``A`` added,
    ``M`` modified, ``D`` deleted, ``T`` type-changed, …). Net-unchanged paths never
    appear, so the caller needs no separate base-blob comparison. ``--no-renames``
    matches :func:`changed_paths_of`'s own flag (#5013 F6): a rename surfaces as a
    delete + an add, so the added side is attributed by content like any other new
    blob rather than hidden behind an ``R`` status. Raises :class:`GitProbeError` on
    any git error (fail-closed; mirrors :func:`commits_in_range`), so the squash
    content axis REFUSEs on an unevaluable window rather than passing vacuously.
    """
    return changed_paths_between(repo_root, f"{base}..{tip}")


def changed_paths_between(repo_root: Path, *revs: str) -> list[tuple[str, str]]:
    """``(status, path)`` pairs of ``git diff --name-status --no-renames <revs>`` (#7930).

    :func:`changed_paths_in_range` for any diff form: ``base..tip``, a three-dot
    ``base...ref`` (the changes on *ref* since it forked) or ``base tree`` (a tree that is no
    commit). Raises :class:`GitProbeError` on any git error.
    """
    try:
        entries = changed_entries(repo_root, *revs)
    except GitCommandError as exc:
        raise GitProbeError(f"git diff --name-status {' '.join(revs)} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc
    return [(entry.status, str(entry.path)) for entry in entries]


def changed_paths_of(repo_root: Path, sha: str) -> list[str]:
    """Return the repo-relative paths a single (non-merge) commit changed.

    ``git show --name-only --format= --no-renames <sha>`` — the files whose
    content the commit authored. Used by the closed-world content check to decide
    whether a window commit is real content (touches a path outside the mission's
    bookkeeping surface) or pure spec-kitty housekeeping (status/meta/matrix/
    retrospective projections). Returns ``[]`` for a commit that genuinely
    changed no files (a successful, empty ``git show``).

    Raises :class:`GitProbeError` when ``git show`` itself ERRORS (non-zero
    exit). #5001 FOLD-3-lite: a git error is NOT the same as "this commit
    touched nothing" — collapsing it to ``[]`` lets the closed-world scan
    (:meth:`MergeOutcomeVerifier._commit_is_content`) read an errored probe as
    pure housekeeping and SKIP an un-attributable content commit undetected
    (fail-OPEN). Raising here routes the caller into the existing
    ``GitProbeError`` REFUSE path instead.
    """
    if not sha:
        return []
    try:
        return [str(path) for path in commit_paths(repo_root, sha)]
    except GitCommandError as exc:
        raise GitProbeError(f"git show --name-only {sha} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc


def merge_own_changed_paths(repo_root: Path, sha: str, *, attributes_source: str | None = None) -> list[str]:
    """Paths a merge commit changed BEYOND what its parents' automatic merge produced (#7307).

    ``git show --remerge-diff --name-only --format= <sha>`` re-runs the merge of the
    parents and lists the paths where the recorded merge differs from that re-merge:
    a conflict resolution, or any edit folded into the merge. ``[]`` means the merge
    adds nothing of its own (a clean merge), so it carries no content to attribute.
    The ``--cc`` diff ``git show`` emits by default is no such signal: it is non-empty
    for a clean merge whose parents both touched one region, and empty for a
    resolution that kept one side.

    Fail-closed like every probe here: git older than 2.36 (no ``--remerge-diff``),
    an unreadable git version, or a ``git show`` error raises :class:`GitProbeError`,
    so the caller REFUSEs instead of reading the merge as empty. An octopus merge (3 or
    more parents) also raises: ``--remerge-diff`` skips it ("Skipping remerge-diff for
    octopus merges", empty stdout, exit 0), which would read as "adds nothing of its own".

    FR-010: the re-merge honours clone-local and unreviewed merge settings, which can make a
    hand resolution re-merge to itself and read as "no own content". Every path the merge
    changed against EITHER parent (a forged path differs from at least one) goes through
    :func:`~specify_cli.consolidation.merge_attribute_guard.assert_registered_merge_behaviour`
    first, which raises :class:`GitProbeError` unless git's built-in merge or a registered
    spec-kitty driver merges it. *attributes_source* (the claim's pre-run target tip) lets a
    committed ``merge=union`` stand; ``None`` refuses it.
    """
    from specify_cli.consolidation.merge_attribute_guard import assert_registered_merge_behaviour, pinned_merge_env

    parents = commit_parents(repo_root, sha)
    if len(parents) > 2:
        raise GitProbeError(f"merge commit {sha} is an octopus merge (3+ parents); git show --remerge-diff skips it, so its own content cannot be judged")
    if not remerge_diff_available(repo_root):
        raise GitProbeError(f"judging merge commit {sha} needs git >= 2.36 (git show --remerge-diff); upgrade git")
    assert_registered_merge_behaviour(repo_root, paths_changed_against_parents(repo_root, sha, parents), attributes_source=attributes_source)
    from kernel.git import GitCommandError, remerge_paths

    try:
        return [str(path) for path in remerge_paths(repo_root, sha, env=pinned_merge_env())]
    except GitCommandError as exc:
        raise GitProbeError(f"git show --remerge-diff {sha} failed: {exc}") from exc


def paths_changed_against_parents(repo_root: Path, sha: str, parents: Sequence[str]) -> list[str]:
    """Every path whose content *sha* differs in from any of *parents* (``git diff --name-only --no-renames``), first seen first.

    Raises :class:`GitProbeError` on any git error; an unreadable parent is never read as "no change".
    """
    seen: dict[str, None] = {}
    for parent in parents:
        try:
            listed = changed_paths(repo_root, parent, sha)
        except GitCommandError as exc:
            raise GitProbeError(f"git diff --name-only {parent} {sha} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc
        seen.update(dict.fromkeys(str(path) for path in listed))
    return list(seen)


def path_state_at(repo_root: Path, ref: str, path: str) -> str | None:
    """Return the blob object id of *path* at *ref*, or ``None`` when it is ABSENT.

    Mixed-lane-authorship-soundness / WP04 (#5046): :func:`blob_id_at` raises
    :class:`GitProbeError` for BOTH an absent path and a genuine probe failure —
    a caller that needs to tell "the canceled WP's change deleted this path" (a
    legitimate ``None`` state) apart from "the ref could not be read" would have
    to catch-and-guess which one it got. This probe makes the distinction
    explicit instead: ``git ls-tree <ref> -- <path>`` succeeds (exit 0) whether
    or not *path* exists in the tree at *ref* — an absent path prints nothing,
    a present one prints its ``<mode> <type> <sha>\\t<path>`` entry — so exit
    code alone tells "ref unreadable" (raise) apart from "path absent" (``None``).
    Only a genuinely BAD ref (unresolvable, corrupt object store, …) raises;
    never for a merely-missing path.

    Used by :mod:`specify_cli.consolidation.wp_attribution` (canceled/pre-state
    resolution, R1) where "the canceled WP deleted this path" and "the state
    could not be read" must never be conflated — the former is legitimate
    content the verifier may need to FAIL on, the latter must REFUSE.
    """
    try:
        entry = tree_entry(repo_root, ref, path)
    except GitCommandError as exc:
        raise GitProbeError(f"git ls-tree {ref} -- {path} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc
    except ValueError as exc:
        # A path that is not repository-relative can never be recorded in a tree.
        raise GitProbeError(f"git ls-tree {ref} -- {path} refused: {exc}") from exc
    # A present path yields its entry; an absent one is a genuine ``None`` state.
    return None if entry is None else entry.oid


def commit_parents(repo_root: Path, sha: str) -> list[str]:
    """Return the parent SHAs of *sha*, first parent first (``git rev-list --parents -n1``).

    The line is ``<sha> [<parent> ...]``: a root commit has no parents, an ordinary commit
    one, a merge two or more. Raises :class:`GitProbeError` on any git error (an unresolvable
    *sha*, a corrupt object store, ...); an error is never read as "no parents".
    """

    def read() -> tuple[str, ...]:
        ret, out, err = run_command(
            ["git", "rev-list", "--parents", "-n1", sha],
            capture=True,
            check_return=False,
            cwd=repo_root,
        )
        if ret != 0:
            raise GitProbeError(f"git rev-list --parents -n1 {sha} failed (exit {ret}): {(err or '').strip()}")
        tokens = (out or "").split()
        if not tokens:
            raise GitProbeError(f"git rev-list --parents -n1 {sha} produced no output")
        return tuple(tokens[1:])

    return list(cached_object_read(repo_root, (sha,), _probe_key("parents"), read))


def is_merge_commit(repo_root: Path, sha: str) -> bool:
    """Return True when *sha* has 2 or more parents (a merge commit).

    Mixed-lane-authorship-soundness / WP04 (#5046, R3/B4): a merge commit
    (lane-sync with the coord branch, a coord auto-rebase merge, …) never
    attributes to — or is superseded by — a WP's own authored work; the
    window/spine walks in :mod:`wp_attribution` use this to filter merge
    commits out before recording a "toucher" for a path. ``git rev-list
    --parents -n1 <sha>`` prints ``<sha> [<parent> ...]`` on one line; a root
    commit prints just ``<sha>`` (0 parents), an ordinary commit ``<sha>
    <parent>`` (1 parent), and a merge ``<sha> <parent1> <parent2> ...``
    (>=2 parents) — so >=3 whitespace-separated tokens on that line means
    >=2 parents. Raises :class:`GitProbeError` on any git error (an
    unresolvable *sha*, a corrupt object store, …); never silently reads an
    error as "not a merge" (fail-closed, mirrors every other probe here).
    """
    return len(commit_parents(repo_root, sha)) >= 2


# ---------------------------------------------------------------------------
# Merge-resolution-aware Seam A attribution probes (terminus-merge-resolution-
# attribution / #5051-adjacent, N-way since #7626). ``git merge-tree --write-tree``
# (git>=2.38) derives the common ancestor of the lane commits itself (never a caller-
# supplied guess) and honors ``.gitattributes``, faithfully modeling the
# resolution a real squash of those two lanes would have produced (Seam A
# Decision 1, ``research.md``).
# ---------------------------------------------------------------------------


def first_parent_changed_paths(repo_root: Path, sha: str) -> list[str]:
    """Paths whose content *sha* changed against its FIRST parent (#7626).

    ``kernel.git.changed_paths(<sha>^1, <sha>)`` (``git diff --name-only --no-renames``):
    for a merge commit, every path the merge brought into its first parent's line, its
    own resolution included. :func:`changed_paths_of` reads a merge through ``git show``'s
    combined diff, which omits a path whose result equals one parent (a merge that took
    the second parent's blob verbatim), so it cannot tell what a merge brought in. Raises
    :class:`GitProbeError` on any git error (a root commit has no ``^1``), never ``[]``.
    """
    try:
        return [str(path) for path in changed_paths(repo_root, f"{sha}^1", sha)]
    except GitCommandError as exc:
        raise GitProbeError(f"git diff --name-only {sha}^1 {sha} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc


@dataclass(frozen=True)
class LineageChange:
    """One path *sha* changed against its first parent, with the path its content came from (#7860, review 8).

    ``source`` is the path a rename or copy took the content from (``None`` for any other
    change); ``renamed`` is True for a rename, whose source the same commit removed.
    """

    path: str
    source: str | None = None
    renamed: bool = False


def first_parent_lineage_changes(repo_root: Path, sha: str) -> list[LineageChange]:
    """The paths *sha* changed against its FIRST parent, with renames and copies detected (#7860, review 8).

    ``kernel.git.changed_entries(<sha>^1, <sha>, copies=True)`` (``git diff -C --name-status``,
    which detects renames as well): a renamed or copied path names the path its content came from,
    so a caller can carry what it knows of that source across the move. A rename lists only its new
    path; the source it removed is :attr:`LineageChange.source`. Raises :class:`GitProbeError` on
    any git error (a root commit has no ``^1``), never ``[]``.
    """
    try:
        entries = changed_entries(repo_root, f"{sha}^1", sha, copies=True)
    except GitCommandError as exc:
        raise GitProbeError(f"git diff -C --name-status {sha}^1 {sha} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc
    return [LineageChange(str(entry.path), str(entry.orig_path) if entry.orig_path is not None else None, entry.status.startswith("R")) for entry in entries]


def _merge_tree_step(repo_root: Path, ours: str, theirs: str) -> tuple[str, frozenset[str]]:
    """``git merge-tree --write-tree`` of *ours* + *theirs* (``kernel.git.merge_tree``): the written tree and the conflicted paths.

    A path that did not conflict has its clean, deterministic merge in the written tree
    even when another path conflicted. Any exit code other than 0 (clean) or 1 (some
    conflict) raises :class:`GitProbeError`.
    """
    from specify_cli.consolidation.merge_attribute_guard import pinned_merge_env

    try:
        result = merge_tree(repo_root, ours, theirs, env=pinned_merge_env())
    except GitCommandError as exc:
        raise GitProbeError(f"git merge-tree --write-tree {ours} {theirs} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc
    if not result.tree:
        raise GitProbeError(f"git merge-tree --write-tree {ours} {theirs} printed no tree id")
    return result.tree, frozenset(str(path) for path in result.conflicted)


#: One verification's folds, keyed on the input commits (immutable SHAs): lives as long as its owner (one ``verify`` call).
MergeFoldCache = dict[tuple[str, ...], tuple[str, frozenset[str]]]

_MERGE_DERIVATION_MESSAGE = "spec-kitty: merge derivation (#7626)"


def _n_way_merge_fold(repo_root: Path, commits: tuple[str, ...], cache: MergeFoldCache | None = None) -> tuple[str, frozenset[str]]:
    """The tree a ``git merge-tree --write-tree`` fold over *commits* writes, and every path that conflicted on any step.

    With a *cache* one fold serves every path of a claim with the same inputs. A probe error is
    raised, never cached.
    """
    if cache is not None and commits in cache:
        return cache[commits]
    current = commits[0]
    tree = ""
    conflicted: set[str] = set()
    for step, nxt in enumerate(commits[1:], start=1):
        tree, step_conflicts = _merge_tree_step(repo_root, current, nxt)
        conflicted |= step_conflicts
        if step < len(commits) - 1:
            current = _synthetic_merge_commit(repo_root, tree, (current, nxt))
    folded = (tree, frozenset(conflicted))
    if cache is not None:
        cache[commits] = folded
    return folded


def _synthetic_merge_commit(repo_root: Path, tree: str, parents: Sequence[str]) -> str:
    """A dangling commit of *tree* with *parents* (``kernel.git.commit_tree``), so the next fold step can find merge bases.

    The next step reads only its tree and parents, so the commit's clock-dependent id does not matter.
    """
    try:
        commit = commit_tree(repo_root, tree, parents, message=_MERGE_DERIVATION_MESSAGE)
    except GitCommandError as exc:
        raise GitProbeError(f"git commit-tree {tree} failed (exit {exc.returncode}): {exc.stderr.strip()}") from exc
    if not commit:
        raise GitProbeError(f"git commit-tree {tree} printed no commit id")
    return commit


def n_way_merge_blob(
    repo_root: Path,
    commits: Sequence[str],
    path: str,
    *,
    fold_cache: MergeFoldCache | None = None,
    attributes_source: str | None = None,
) -> str | None:
    """Fold ``git merge-tree --write-tree`` over *commits* in order; return *path*'s resulting blob (#7626).

    The N-way generalization of #5051's two-lane ``git merge-tree`` simulation. Each step merges the
    previous result (a dangling commit, :func:`_synthetic_merge_commit`) with the next
    input; git derives every merge base itself. ``None`` when *path* conflicted on any
    step, or is absent from the result: a conflicted path has no deterministic
    resolution, so the caller must not attribute it. A conflict on ANOTHER path does
    not matter: *path*'s entry is still its own clean merge.

    Soundness does not depend on the fold order. With git's built-in merge a clean three-way
    merge takes every line of its result from one of its two sides (the base never adds a
    line), so the result is built only from the inputs' content at *path*; any order that reproduces
    a blob proves that blob is made of the inputs. A merge driver other than git's built-in
    merge may write any bytes on a clean exit, so before folding (FR-010)
    :func:`~specify_cli.consolidation.merge_attribute_guard.assert_registered_merge_behaviour`
    raises :class:`GitProbeError` unless *path* merges with git's built-in merge or a registered
    spec-kitty driver with its registered command on its registered pattern (``union``, any other
    driver name, ``merge.default`` and a user ``merge.text.driver`` / ``merge.binary.driver``
    all refuse; *attributes_source*, the claim's pre-run target tip, lets a committed
    ``merge=union`` stand). A refusal is raised before the fold, so it never reaches
    *fold_cache*. A different order may conflict where this one does not, which only attributes
    less. Gate with :func:`merge_tree_write_tree_available` first (git >= 2.38). A *fold_cache*
    shares one fold across the paths of one verification.
    """
    if not commits:
        return None
    if len(commits) == 1:
        return path_state_at(repo_root, commits[0], path)
    from specify_cli.consolidation.merge_attribute_guard import assert_registered_merge_behaviour

    assert_registered_merge_behaviour(repo_root, [path], attributes_source=attributes_source)
    tree, conflicted = _n_way_merge_fold(repo_root, tuple(commits), fold_cache)
    if path in conflicted:
        return None
    return path_state_at(repo_root, tree, path)


def lane_integrated_by_tree_or_ancestry(repo_root: Path, lane_branch: str, mission_branch: str) -> bool:
    """Return True when ``lane_branch``'s payload has already landed on ``mission_branch``.

    Upgrades the ancestry-only :func:`_lane_already_integrated` with the
    content/identity axis the reconciliation gate needs (DEBRIEF #4982/#4997): a
    squash merge does not preserve ancestry, so ``rev-list`` alone reports a
    squashed-but-already-landed lane as un-integrated. This probe answers the
    integration question on EITHER axis:

    * ancestry — the lane carries no commits absent from the mission branch
      (:func:`_lane_already_integrated`), OR
    * tree equality — merging the lane into the mission branch would produce no
      tree change (:func:`_branch_trees_equal`), i.e. the squash payload is
      already present byte-for-byte.

    Either being true means re-integrating the lane is a genuine no-op; both
    being false means real, un-integrated lane work remains.
    """
    if _lane_already_integrated(repo_root, lane_branch, mission_branch):
        return True
    return _branch_trees_equal(repo_root, lane_branch, mission_branch)


_DRIVER_COMMAND_PATTERN = re.compile(r"^spec-kitty (merge-driver-[a-z0-9-]+) %O %A %B$")


def _read_git_blob_bytes(repo_root: Path, ref: str, repo_rel_path: str) -> bytes | None:
    """Return the exact bytes of ``ref:repo_rel_path``, or ``None`` when absent.

    Byte-exact (``subprocess`` directly, not :func:`~specify_cli.core.git_ops.run_command`,
    which decodes to text) -- this is now the SINGLE reader for a bookkeeping
    blob's raw bytes; ``bookkeeping_projection`` reuses this function rather
    than keeping its own copy of the same pattern (WP02, #5119 hand-off). A
    JSONL/YAML/Markdown bookkeeping blob must be compared byte-for-byte,
    never re-encoded through a text decode/encode round trip.
    """
    result = subprocess.run(
        ["git", "show", f"{ref}:{repo_rel_path}"],
        cwd=str(repo_root),
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout


def _resolve_merge_driver_config_key(repo_root: Path, ref: str, repo_rel_path: str) -> str | None:
    """Resolve the ``merge=<config_key>`` ``.gitattributes`` mapping for *repo_rel_path* at *ref*.

    ``git check-attr --source=<ref>`` reads the tree's own committed ``.gitattributes``
    files AND the repo-global ``$GIT_COMMON_DIR/info/attributes`` (the ephemeral seeding
    ``lanes.consolidation._ensure_info_attributes`` writes for a repo with no committed mapping),
    so the caller MUST activate the driver registry first -- see
    :func:`driver_replay_expected_bytes`, which wraps this call in
    ``lanes.consolidation._ephemeral_merge_driver_activation`` because, by the time the squash
    projection proof runs, ``_merge_branch_into``'s own ephemeral activation has already
    been torn down. Returns ``None`` for the three non-value attribute states
    (``unspecified``/``unset``/``set``) -- i.e. no registered driver. Raises
    :class:`GitProbeError` on a probe failure (non-zero ``git check-attr`` exit), so a failed
    probe is never read as "no driver" (#5867).
    """
    result = subprocess.run(
        ["git", "check-attr", "--source", ref, "merge", "--", repo_rel_path],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise GitProbeError(f"git check-attr merge for {repo_rel_path!r} at {ref} exited {result.returncode}: {(result.stderr or '').strip()}")
    line = (result.stdout or "").strip()
    if not line:
        return None
    _prefix, _sep, value = line.rpartition(": ")
    value = value.strip()
    if value in {"", "unspecified", "unset", "set"}:
        return None
    return value


# TYPE_CHECKING-only import (#5119): the module-level ``from typing import
# TYPE_CHECKING`` now at the top of this file replaced the unused
# ``from typing import cast`` it displaced -- a same-line, same-line-count
# substitution (verified: every following line, including the census-pinned
# L236 ``reset_hard`` call test_destructive_op_routing.py:172 keys on, is
# unshifted) so ``MergeDriverBody`` can be imported for type-checking only,
# at zero runtime import cost, without following ``consolidation.drivers`` at
# module-import time.
if TYPE_CHECKING:
    from specify_cli.consolidation.drivers import MergeDriverBody


def _resolve_registered_driver_callable(config_key: str) -> MergeDriverBody:
    """Map a resolved ``config_key`` to its ``consolidation.drivers`` body (#5119).

    Reuses the canonical registry (``lanes.consolidation._MERGE_DRIVERS``) instead of a second,
    hand-maintained table: a driver's ``command`` field (e.g. ``"spec-kitty
    merge-driver-traces %O %A %B"``) names the exact ``MERGE_DRIVER_BODIES`` key this
    derives and looks up, so the two can never silently drift apart (C-006). Function-local
    import: avoids paying the ``consolidation.drivers`` module's own dependency import cost (and any
    load-order risk) unless a caller actually needs to replay a driver. Resolving from
    ``MERGE_DRIVER_BODIES`` (rather than the pre-#5119 ``cli.commands.merge_driver`` module)
    means this replay executes the same body a real subprocess invocation would
    (FR-004), with one exception: ``merge-driver-meta`` runs two-way in the real
    mission→target squash (``SPEC_KITTY_META_MERGE_TWO_WAY``, #5460) but base-aware here,
    so a replayed ``meta.json`` is not byte-comparable with the squash result — and this module no longer imports the CLI command layer at all
    (:class:`~tests.architectural.test_layer_rules.TestMergeCliBoundary`).
    """
    from specify_cli.lanes.consolidation import _MERGE_DRIVERS
    from specify_cli.consolidation.drivers import MERGE_DRIVER_BODIES

    spec = next((candidate for candidate in _MERGE_DRIVERS if candidate.config_key == config_key), None)
    if spec is None:
        raise MergeDriverNotRegisteredError(f"no merge-driver registry entry for config key {config_key!r}")
    match = _DRIVER_COMMAND_PATTERN.match(spec.command)
    if match is None:
        raise MergeDriverNotRegisteredError(f"unrecognized merge-driver command shape: {spec.command!r}")
    driver = MERGE_DRIVER_BODIES.get(match.group(1))
    if driver is None:
        raise MergeDriverFailedError(f"no merge-driver implementation for config key {config_key!r}")
    return driver


def driver_replay_expected_bytes(
    repo_root: Path,
    repo_rel_path: str,
    *,
    base_ref: str,
    ours_ref: str,
    theirs_ref: str,
) -> bytes:
    """Replay *repo_rel_path*'s registered merge driver on ``(base, ours, theirs)``.

    The squash-projection driver-replay attribution proof (#5038): a diverged
    coord-partition bookkeeping path is legitimately reconciled by git invoking its
    registered custom driver DURING the real squash. This replays the SAME driver,
    in-process, on the three blobs git would have passed it as ``%O``/``%A``/``%B``,
    so the caller can prove the landed target blob equals the driver's own
    deterministic output rather than demanding raw byte equality with either
    parent (which false-REFUSEs a legitimate union).

    Raises :class:`GitProbeError` (fail-closed; never silently fabricates a result)
    when: the attribute probe fails, or the ``ours`` or ``theirs`` blob cannot be read
    (a diverged path's two live sides must exist). Raises its subclass
    :class:`MergeDriverNotRegisteredError` when the path has no registered merge driver at
    *ours_ref* (:func:`_resolve_merge_driver_config_key`), and
    :class:`MergeDriverFailedError` when the registered command has no driver body or the driver
    itself errors while reconciling the materialized blobs (#5867). ``base`` may
    legitimately be absent (a path newly added on both sides) -- materialized as
    an empty file, mirroring git's own ``%O`` behavior for a brand-new path.
    """
    from specify_cli.lanes.consolidation import _ephemeral_merge_driver_activation

    with _ephemeral_merge_driver_activation(repo_root, restore_config=True):
        config_key = _resolve_merge_driver_config_key(repo_root, ours_ref, repo_rel_path)
    if config_key is None:
        raise MergeDriverNotRegisteredError(f"driver replay for {repo_rel_path!r}: no registered merge driver at {ours_ref}")
    driver = _resolve_registered_driver_callable(config_key)

    ours_bytes = _read_git_blob_bytes(repo_root, ours_ref, repo_rel_path)
    theirs_bytes = _read_git_blob_bytes(repo_root, theirs_ref, repo_rel_path)
    if ours_bytes is None or theirs_bytes is None:
        raise GitProbeError(f"driver replay for {repo_rel_path!r}: missing ours ({ours_ref}) or theirs ({theirs_ref}) blob")
    base_bytes = _read_git_blob_bytes(repo_root, base_ref, repo_rel_path) or b""

    with tempfile.TemporaryDirectory(prefix="kitty-driver-replay-") as tmp_dir_name:
        tmp_dir = Path(tmp_dir_name)
        base_path = tmp_dir / "O"
        ours_path = tmp_dir / "A"
        theirs_path = tmp_dir / "B"
        base_path.write_bytes(base_bytes)
        ours_path.write_bytes(ours_bytes)
        theirs_path.write_bytes(theirs_bytes)
        try:
            # The returned MergeDriverOutcome is discarded (#5119): this replay
            # only needs the bytes the body wrote to `ours_path`. Benign side
            # effect vs. the pre-#5119 CLI-module call: a review-cycle
            # collision's stdout notice is no longer printed during replay --
            # only the real CLI shell (`cli/commands/merge_driver.py`) echoes it.
            driver(str(base_path), str(ours_path), str(theirs_path))
        except Exception as exc:
            # Any driver failure (MergeDriverError, RowMatrixMergeError, ...)
            # REFUSEs fail-closed (FR-003) rather than escaping as an
            # unhandled crash.
            raise MergeDriverFailedError(f"driver replay for {repo_rel_path!r} ({config_key}) failed: {exc}") from exc
        return ours_path.read_bytes()


__all__ = [
    "_lane_already_integrated",
    "_branch_trees_equal",
    "path_is_under_worktrees",
    "_raw_porcelain_status",
    "_classify_porcelain_lines",
    "_is_linear_history_rejection",
    "_emit_remediation_hint",
    "_refresh_primary_checkout_after_merge",
    "LagResidueContext",
    "lag_residue_context",
    "mission_residue_context",
    "_paths_have_status_changes",
    "_is_git_repo",
    "_has_branch_ref",
    "GitProbeError",
    "MergeDriverNotRegisteredError",
    "MergeDriverFailedError",
    "sha_reachable_from",
    "commit_in_clone",
    "commit_id_in_clone",
    "last_commit_touching",
    "earliest_first_parent_adding",
    "is_ancestor_strict",
    "resolve_commit",
    "commits_in_range",
    "commits_on_ancestry_path",
    "merge_own_changed_paths",
    "paths_changed_against_parents",
    "patch_id_of",
    "patch_ids_in_range",
    "first_parent_commits_in_range",
    "blob_id_at",
    "path_state_at",
    "is_merge_commit",
    "changed_paths_in_range",
    "changed_paths_of",
    "lane_integrated_by_tree_or_ancestry",
    "driver_replay_expected_bytes",
    "merge_tree_write_tree_available",
    "MergeFoldCache",
    "n_way_merge_blob",
    "first_parent_changed_paths",
    "LineageChange",
    "first_parent_lineage_changes",
]
