"""Canonical per-checkout auto-commit for ``spec-kitty upgrade`` (#2392).

One routine, applied uniformly to every checkout an upgrade run touches —
the main checkout and each ``.worktrees/*`` checkout the run still visits —
so upgrade/migration churn always lands as a commit instead of dirtying the
tree and tripping the ``spec-kitty consolidate`` worktree-dirty guard
(#1826/NFR-002) later. Integrating worktrees (a ``kitty/mission-…`` mission,
lane or coordination branch, or an unreadable branch) are skipped entirely
since #5457: upgrade writes and commits project-global state once, in the
repository root checkout, and those branches receive it by integration.

The invariant (epic #2392): every path an upgrade run writes or migrates,
in every checkout it touches, must end in exactly one auto-commit — with
the commit-set derived from that checkout's real ``git status --porcelain``
diff against a pre-write baseline, never a hardcoded file list (#2105).
The baseline diff also guarantees pre-existing uncommitted work in a
checkout (e.g. in-flight edits in a visited worktree) is never swept into
an upgrade commit.

Callers:

* ``specify_cli.cli.commands.upgrade`` — the main checkout (both the
  no-migrations and the migrations paths).
* ``specify_cli.upgrade.runner.MigrationRunner._upgrade_worktrees`` — each
  sibling worktree it visits (never an integrating one, #5457), right after
  that worktree's migration/metadata writes (#2385).
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from collections import deque
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from kernel.git import GitCommandError, status_entries
from mission_runtime import CommitTarget

from specify_cli.core.agent_config import get_auto_commit_default
from specify_cli.core.commit_guard import GuardCapability
from specify_cli.git.commit_helpers import SafeCommitRecoveryFailed, safe_commit
from kernel.paths import to_posix
from specify_cli.skills.ownership import SKILLS_ROOT_PREFIX, is_projected_skills_path, manifest_owned_skills_paths

UPGRADE_COMMIT_SKIP_WARNING = "Could not auto-commit upgrade changes; please review and commit manually."

DETACHED_HEAD_WARNING = "Checkout is on a detached HEAD; skipped auto-committing upgrade changes — please review and commit manually."

BRANCH_DETECTION_FAILED_WARNING = "Could not determine the current branch; skipped auto-committing upgrade changes — please review and commit manually."

# One explicit reason per no-commit case (FR-023). The emission points are in
# ``cli.commands.upgrade`` (``_no_commit_reason``, the held-file warning) and in
# ``MigrationRunner._upgrade_worktrees``; ``commit_touched_checkout`` itself only
# returns METADATA_DIRTY_AT_BASELINE_WARNING (the baseline-unavailable reason is
# produced by the caller, never returned here).
FAILED_RUN_LEFT_UNCOMMITTED_WARNING = (
    "The upgrade failed, so its changes were left uncommitted — review them, then re-run `spec-kitty upgrade` or commit them yourself."
)

BASELINE_UNAVAILABLE_WARNING = "Could not read the git status before the upgrade; nothing was committed — review the changes and commit them yourself."

METADATA_DIRTY_AT_BASELINE_WARNING = (
    ".kittify/metadata.yaml had uncommitted changes before the upgrade; its new schema stamp was left uncommitted — commit it yourself."
)

REPAIR_ERRORS_LEFT_UNCOMMITTED_WARNING = (
    "Activation or repair preparation reported errors, so the upgrade changes were left uncommitted — review them and commit them yourself."
)

# Format strings: the first MUST start with ``Skipped auto-commit`` (a documented
# substring of the held-files-and-no-commit message).
HELD_FOR_REVIEW_SKIPPED_COMMIT_WARNING = "Skipped auto-commit of {count} file(s) held for manual review: {paths}"

HELD_FOR_REVIEW_NOT_COMMITTED_WARNING = "Held for manual review (not committed): {paths}"

#: #8191: a migration may write a file and still ask for it to be reviewed (``.gitignore``
#: by ``4.0.0rc8_narrow_agent_gitignore``); when the commit carries it, say so.
HELD_FOR_REVIEW_COMMITTED_WARNING = "Changed by this upgrade and included in its commit; review them: {paths}"

_METADATA_PATH = ".kittify/metadata.yaml"


class _GitStatusPaths(set[str]):
    """Porcelain paths plus rename/copy identity needed by commit selection."""

    def __init__(self) -> None:
        super().__init__()
        self.origins: dict[str, tuple[str, bool]] = {}
        self.mutation_sequence: int | None = None
        #: Paths git reported as ignored (``!!``) when the baseline was captured; a
        #: trailing ``/`` marks a collapsed directory. Never part of the set itself.
        self.ignored: frozenset[str] = frozenset()
        #: Paths whose porcelain index column is ``D`` (staged deletions).
        self.index_deletions: frozenset[str] = frozenset()

    def record_origin(self, destination: str, source: str, *, is_rename: bool) -> None:
        """Record *source* identity and whether staging must include its deletion."""
        self.origins[destination] = (source, is_rename)


@dataclass(frozen=True)
class _MutationEvent:
    sequence: int
    source: Path
    destination: Path
    is_move: bool


_MUTATION_EVENTS: deque[_MutationEvent] = deque(maxlen=100_000)
_MUTATION_LOCK = threading.Lock()
_MUTATION_SEQUENCE = 0
_MUTATION_DROPPED_THROUGH = 0


def _absolute_audit_path(value: object) -> Path | None:
    if not isinstance(value, (str, bytes, os.PathLike)):
        return None
    try:
        path_value = cast(str | bytes | os.PathLike[str] | os.PathLike[bytes], value)
        raw = os.fsdecode(os.fspath(path_value))
    except (TypeError, ValueError):
        return None
    path = Path(raw)
    return path.absolute() if not path.is_absolute() else path


def record_upgrade_mutation(source: Path, destination: Path, *, is_move: bool) -> None:
    """Record an explicit upgrade copy/move edge for commit ownership."""
    source_path = _absolute_audit_path(source)
    destination_path = _absolute_audit_path(destination)
    if source_path is None or destination_path is None:
        return
    global _MUTATION_DROPPED_THROUGH, _MUTATION_SEQUENCE
    with _MUTATION_LOCK:
        _MUTATION_SEQUENCE += 1
        if _MUTATION_EVENTS.maxlen is not None and len(_MUTATION_EVENTS) == _MUTATION_EVENTS.maxlen:
            _MUTATION_DROPPED_THROUGH = _MUTATION_EVENTS[0].sequence
        _MUTATION_EVENTS.append(_MutationEvent(_MUTATION_SEQUENCE, source_path, destination_path, is_move))


def _upgrade_mutation_audit_hook(event: str, args: tuple[object, ...]) -> None:
    """Capture standard-library copy/move operations without heuristic hashing."""
    try:
        if event in {"shutil.copyfile", "shutil.copytree"} and len(args) >= 2:
            source = _absolute_audit_path(args[0])
            destination = _absolute_audit_path(args[1])
            if source is not None and destination is not None:
                record_upgrade_mutation(source, destination, is_move=False)
        elif event in {"shutil.move", "os.rename"} and len(args) >= 2:
            source = _absolute_audit_path(args[0])
            destination = _absolute_audit_path(args[1])
            if source is not None and destination is not None:
                record_upgrade_mutation(source, destination, is_move=True)
    except (TypeError, ValueError, OSError):
        # Audit hooks must never interfere with the filesystem operation.
        return


sys.addaudithook(_upgrade_mutation_audit_hook)


def _mutation_sequence() -> int:
    with _MUTATION_LOCK:
        return _MUTATION_SEQUENCE


def _mutation_history_available(after_sequence: int | None) -> bool:
    """Return whether the journal still covers every event after a baseline."""
    if after_sequence is None:
        return True
    with _MUTATION_LOCK:
        return after_sequence >= _MUTATION_DROPPED_THROUGH


def _recorded_origin(
    checkout: Path,
    destination: str,
    after_sequence: int | None,
) -> tuple[str | None, bool]:
    """Resolve a run-local journal edge for *destination*, including trees."""
    if after_sequence is None:
        return None, False
    checkout_root = checkout.absolute()
    candidate = (checkout_root / destination).absolute()
    with _MUTATION_LOCK:
        events = tuple(event for event in _MUTATION_EVENTS if event.sequence > after_sequence)
    for event in reversed(events):
        try:
            remainder = candidate.relative_to(event.destination)
        except ValueError:
            continue
        source = (event.source / remainder).absolute()
        try:
            relative_source = source.relative_to(checkout_root)
        except ValueError:
            return None, event.is_move
        return to_posix(relative_source), event.is_move
    return None, False


def _checkout_relative(checkout: Path, path: str | Path) -> str:
    """*path* as the checkout-relative POSIX path a commit list holds (an absolute path under *checkout* is relativized)."""
    candidate = Path(path)
    if candidate.is_absolute():
        # Resolve the parent only: a held file that is itself a symlink keeps its own name, as git commits the link.
        with suppress(ValueError):
            candidate = (candidate.parent.resolve() / candidate.name).relative_to(checkout.resolve())
    return to_posix(candidate)


def held_for_review_warnings(
    checkout: Path,
    held_paths: Iterable[str | Path],
    *,
    committed: bool,
    committed_paths: Iterable[str],
) -> list[str]:
    """The warnings naming files a migration asked the operator to review, worded by what the commit did (#8191).

    The one rule for the main checkout and every upgraded worktree. Nothing committed:
    one "skipped auto-commit" line. A commit landed: held files it does not carry are
    "not committed", and held files it does carry (a migration wrote them and still asked
    for a review) are named as committed, never as held back.
    """
    held = sorted({_checkout_relative(checkout, path) for path in held_paths})
    if not held:
        return []
    if not committed:
        return [HELD_FOR_REVIEW_SKIPPED_COMMIT_WARNING.format(count=len(held), paths=", ".join(held))]
    in_commit = {to_posix(Path(path)) for path in committed_paths}
    kept_out = [path for path in held if path not in in_commit]
    carried = [path for path in held if path in in_commit]
    warnings = []
    if kept_out:
        warnings.append(HELD_FOR_REVIEW_NOT_COMMITTED_WARNING.format(paths=", ".join(kept_out)))
    if carried:
        warnings.append(HELD_FOR_REVIEW_COMMITTED_WARNING.format(paths=", ".join(carried)))
    return warnings


def _normalize_status_path(path: str) -> str:
    """Normalize a NUL-delimited porcelain path without trimming valid spaces."""
    normalized = to_posix(path)
    return normalized[2:] if normalized.startswith("./") else normalized


def should_auto_commit(repo_root: Path, *, dry_run: bool) -> bool:
    """Decide whether the **main** checkout should auto-commit upgrade churn.

    The sole gate consulted by the main-checkout commit path (C2, FR-003/
    FR-004): dry-run always suppresses the commit; otherwise the decision
    defers to the project's configured ``auto_commit`` default. Files held for
    manual review no longer suppress it (#5443): a held file is one the run did
    not write, so it is never a commit candidate. Deliberately does not read or
    duplicate the ``$HOME`` eligibility guard in
    :func:`is_upgrade_commit_eligible` (C-001, D-7) — that stays where it is.
    """
    if dry_run:
        return False
    return bool(get_auto_commit_default(repo_root))


def should_auto_commit_for_worktree(repo_root: Path, *, dry_run: bool) -> bool:
    """Decide whether the **worktree fan-out** should auto-commit upgrade churn.

    Identical in shape to :func:`should_auto_commit` (D-10): neither consults
    the main checkout's manual-review state. Held files are named per worktree
    by the runner and never suppress that worktree's commit (#5443).
    """
    if dry_run:
        return False
    return bool(get_auto_commit_default(repo_root))


def git_status_paths(repo_path: Path) -> set[str] | None:
    """Return git status paths for *repo_path* using porcelain -z output.

    Returns ``None`` when ``git status`` fails (e.g. not a git repo) so
    callers can distinguish "no dirty files" from "unable to determine".
    """
    try:
        entries = status_entries(repo_path, untracked="all")
    except GitCommandError:
        # The documented "unable to determine" contract: callers skip the
        # auto-commit rather than read a failed probe as a clean checkout.
        return None

    paths = _GitStatusPaths()
    index_deletions: set[str] = set()
    for entry in entries:
        # A rename/copy lists the *destination* (new name) as ``entry.path``.
        # The public path set keeps it because that is what exists now
        # (#2492), while the attached origin preserves ownership continuity
        # and lets the commit path stage a rename's source deletion as well.
        normalized = _normalize_status_path(str(entry.path))
        if not normalized:
            continue
        paths.add(normalized)
        if entry.xy[:1] == "D":
            index_deletions.add(normalized)
        if entry.orig_path is not None:
            source = _normalize_status_path(str(entry.orig_path))
            if source:
                paths.record_origin(normalized, source, is_rename="R" in entry.xy)

    paths.index_deletions = frozenset(index_deletions)
    return paths


def capture_upgrade_baseline(repo_path: Path) -> set[str] | None:
    """Capture dirty paths and the mutation-journal boundary for one checkout."""
    paths = git_status_paths(repo_path)
    if isinstance(paths, _GitStatusPaths):
        paths.mutation_sequence = _mutation_sequence()
        paths.ignored = _ignored_paths(repo_path)
    return paths


def _ignored_paths(repo_path: Path) -> frozenset[str]:
    """Paths git reports as ignored (``!!``) right now; directories stay collapsed.

    ``untracked="normal"`` (not ``"all"``) keeps an ignored ``node_modules/`` or ``.venv/``
    a single ``dir/`` entry. A failed probe yields an empty set: it must never turn a
    usable baseline into ``None``.
    """
    try:
        entries = status_entries(repo_path, untracked="normal", ignored=True)
    except GitCommandError:
        return frozenset()
    ignored: set[str] = set()
    for entry in entries:
        if entry.xy != "!!":
            continue
        normalized = _normalize_status_path(str(entry.path))
        if normalized:
            ignored.add(f"{normalized}/" if entry.is_directory else normalized)
    return frozenset(ignored)


def _under_ignored(path: str, ignored: frozenset[str]) -> bool:
    """True when *path* equals an ignored entry or sits under an ignored directory entry."""
    if not ignored:
        return False
    normalized = to_posix(path)
    if normalized in ignored or f"{normalized}/" in ignored:
        return True
    return any(entry.endswith("/") and normalized.startswith(entry) for entry in ignored)


def is_upgrade_commit_eligible(path: str, checkout: Path) -> bool:
    """Return True when a changed file should be included in upgrade auto-commit.

    Ownership of a path is decided by the pre-run **baseline** in
    :func:`prepare_upgrade_commit_files` — anything already dirty before the
    run is never swept — not by where the path sits in the tree. A file that
    was clean at baseline and is dirty after the run was written by the run,
    and the #2392 invariant says every such write must land in the one
    auto-commit. That includes root-level files: the gitignore-backfill
    migrations (``.gitignore``, #2385), the merge-driver/diff-attribute
    migrations (``.gitattributes``), ``m_3_2_8_provision_kitty_env``
    (``.claudeignore``) and the root-level session-presence surfaces
    (``AGENTS.md``/``GEMINI.md``, auto-created by surface repair before the
    churn commit, #2491) all write at the root. An earlier depth-based
    rule ("no ``/`` in the path → operator-owned, skip") plus a hand-kept
    allowlist of exceptions drifted four times in six months and left those
    files dirty after every upgrade — and, for ``.gitattributes`` in
    worktrees, tripped the ``spec-kitty consolidate`` dirty guard (#2492
    follow-up). The baseline is the only ownership signal that is not a
    hardcoded file list (#2105), so it is the one we rely on.

    Two guards stay, both about *where the checkout is*, not the path depth:

    * paths outside the checkout (``../``) are never committed;
    * when the checkout **is** ``$HOME`` (the #3652 hazard — a home
      directory that self-qualifies as a project), neither ``~/.kittify``
      nor any root-level file is committed: root files there are the
      operator's dotfiles, never ours.
    """
    normalized = to_posix(path)
    if not normalized:
        return False

    if normalized.startswith("../"):
        return False

    # Never auto-commit ~/.kittify or root-level dotfiles/files when users
    # run inside their home directory.
    if checkout.resolve() == Path.home().resolve():
        return not (normalized.startswith(".kittify/") or "/" not in normalized)

    return True


def expand_upgrade_commit_path(checkout: Path, relative_path: str) -> list[Path]:
    """Expand a changed path into the concrete file paths git will stage.

    ``git status --porcelain -z`` may report untracked directories as a single
    path (for example ``.agents/skills/new-skill``). ``git add <dir>`` stages
    the files inside that directory, but ``safe_commit``'s backstop compares the
    staged file paths against the requested path list. Expand directories here
    so the expected set matches what git will actually stage.
    """
    normalized = to_posix(relative_path)
    absolute_path = checkout / normalized

    if absolute_path.exists() and absolute_path.is_dir() and not absolute_path.is_symlink():
        return sorted(child.relative_to(checkout) for child in absolute_path.rglob("*") if not child.is_dir())

    return [Path(normalized)]


def _skip_candidate(
    checkout: Path,
    path: str,
    source: str | None,
    *,
    baseline_paths: set[str],
    ignored: frozenset[str],
    index_deletions: frozenset[str],
) -> bool:
    """True when a changed path must not be part of the upgrade commit.

    A path is skipped when it was dirty before the run (baseline), when it or the file
    it was copied/moved from was ignored before the run (FR-020: never commit what the
    operator ignored, directly or through a backup copy), when it is an index deletion
    of a still-present file (the migration's own ``git rm --cached``: committing it
    through ``safe_commit`` would ``git add --force`` the file back and revert the
    untrack), or when it is not eligible.
    """
    if path in baseline_paths or (source is not None and source in baseline_paths):
        return True
    if _under_ignored(path, ignored) or (source is not None and _under_ignored(source, ignored)):
        return True
    if path in index_deletions and os.path.lexists(checkout / path):
        return True
    if not is_upgrade_commit_eligible(path, checkout):
        return True
    return source is not None and not is_upgrade_commit_eligible(source, checkout)


def prepare_upgrade_commit_files(
    checkout: Path,
    baseline_paths: set[str] | None,
) -> list[Path]:
    """Collect newly changed checkout files after an upgrade run.

    Returns an empty list when *baseline_paths* is ``None`` (git status
    failed at baseline time) to avoid accidentally committing unrelated work.
    A plain ``set`` baseline carries no ignored information, so nothing is
    excluded as ignored for it.
    """
    if baseline_paths is None:
        return []

    current_paths = git_status_paths(checkout)
    if current_paths is None:
        return []

    origins = current_paths.origins if isinstance(current_paths, _GitStatusPaths) else {}
    index_deletions = current_paths.index_deletions if isinstance(current_paths, _GitStatusPaths) else frozenset()
    ignored = baseline_paths.ignored if isinstance(baseline_paths, _GitStatusPaths) else frozenset()
    mutation_sequence = baseline_paths.mutation_sequence if isinstance(baseline_paths, _GitStatusPaths) else None
    if not _mutation_history_available(mutation_sequence):
        return []
    new_paths: list[tuple[str, str | None, bool]] = []
    for path in sorted(current_paths):
        source, stage_source = origins.get(path, (None, False))
        if source is None:
            source, is_move = _recorded_origin(checkout, path, mutation_sequence)
            stage_source = is_move and source is not None and source in current_paths
        if _skip_candidate(checkout, path, source, baseline_paths=baseline_paths, ignored=ignored, index_deletions=index_deletions):
            continue
        new_paths.append((path, source, stage_source))

    files_to_commit: list[Path] = []
    seen_paths: set[str] = set()
    for path, source, stage_source in new_paths:
        paths_to_stage = [path]
        if source is not None and stage_source:
            paths_to_stage.append(source)
        for stage_path in paths_to_stage:
            for expanded_path in expand_upgrade_commit_path(checkout, stage_path):
                normalized = to_posix(expanded_path)
                if normalized in seen_paths or _under_ignored(normalized, ignored):
                    continue
                seen_paths.add(normalized)
                files_to_commit.append(Path(normalized))
    return files_to_commit


def migration_index_untracks(checkout: Path, baseline_paths: set[str] | None) -> list[Path]:
    """Paths a migration untracked on purpose: staged deletions of files that stay on disk, ignored.

    The migration's own ``git rm --cached`` (e.g. 3.2.0rc35's local-runtime untrack; the
    3.2.5 skills / manifest untrack, #3393, is superseded since #6589) is only a staged
    deletion until it is committed. A path qualifies when it was NOT already a
    staged deletion at baseline (an operator's own is never ours), its file still
    exists, git now ignores it, and it was not ignored before the run. An unreadable
    status yields no paths (FR-022: the probe must never turn a commit into a failure).
    """
    if baseline_paths is None:
        return []
    current = git_status_paths(checkout)
    if not isinstance(current, _GitStatusPaths):
        return []
    baseline_ignored = baseline_paths.ignored if isinstance(baseline_paths, _GitStatusPaths) else frozenset()
    candidates = sorted(
        path
        for path in current.index_deletions
        if path not in baseline_paths
        and not _under_ignored(path, baseline_ignored)
        and is_upgrade_commit_eligible(path, checkout)
        and os.path.lexists(checkout / path)
    )
    if not candidates:
        return []
    try:
        entries = status_entries(checkout, untracked="all", ignored=True, pathspecs=candidates)
    except GitCommandError:
        return []
    ignored_now = {_normalize_status_path(str(entry.path)) for entry in entries if entry.is_ignored}
    # Defense-in-depth for #5964: never carry a non-projected ``.agents/skills/``
    # deletion into the upgrade commit, even if some path reached the index some
    # other way. The migration that owns the untrack is already scoped, but the
    # commit builder refuses team-owned content as a second, independent gate.
    # The manifest paths are project-relative while ``path`` is checkout-relative, so a
    # project in a subdirectory of the checkout never matches and fails closed (preserves).
    manifest_owned = manifest_owned_skills_paths(checkout)
    return [
        Path(path) for path in candidates if path in ignored_now and (not path.startswith(SKILLS_ROOT_PREFIX) or is_projected_skills_path(path, manifest_owned))
    ]


def commit_touched_checkout(
    checkout: Path,
    baseline_paths: set[str] | None,
    from_version: str,
    to_version: str,
    *,
    message: str | None = None,
    allow_root_commit: bool = False,
    raise_commit_failure: bool = False,
) -> tuple[bool, list[str], str | None]:
    """Auto-commit the upgrade churn a run introduced in *checkout*.

    ``message`` replaces the default upgrade subject; ``spec-kitty init`` uses
    the same baseline-diff commit for the project files it writes (#7555).
    ``allow_root_commit`` lets that commit be the root commit of an unborn branch
    (#7612, see ``safe_commit``). ``raise_commit_failure`` re-raises ANY failure of
    ``safe_commit`` instead of flattening it to the generic skip warning, which
    changes this function's ``(committed, paths, warning)`` contract: pass it only
    with ``allow_root_commit``, from a caller that renders every exception itself
    (init's root commit). The skip returns before ``safe_commit`` (no mutation
    history, branch detection, detached HEAD) still return a warning.

    The commit-set is the porcelain diff against *baseline_paths* (captured
    before any upgrade write to this checkout), filtered through the
    eligibility rules — never a hardcoded list (#2105). Works identically for
    the main checkout and for coord/lane worktrees (#2385): the commit lands
    on whatever branch the checkout has checked out.

    Returns ``(committed, paths, warning)``.
    """
    mutation_sequence = baseline_paths.mutation_sequence if isinstance(baseline_paths, _GitStatusPaths) else None
    if not _mutation_history_available(mutation_sequence):
        return False, [], UPGRADE_COMMIT_SKIP_WARNING

    files_to_commit = prepare_upgrade_commit_files(checkout, baseline_paths)
    index_deletions = migration_index_untracks(checkout, baseline_paths)
    if not files_to_commit and not index_deletions:
        return False, [], None

    commit_message = message or f"chore: apply spec-kitty upgrade changes ({from_version} -> {to_version})"
    committed_paths = [to_posix(path) for path in (*files_to_commit, *index_deletions)]
    try:
        destination_ref = subprocess.check_output(
            ["git", "-C", str(checkout), "branch", "--show-current"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        # Branch detection genuinely failed (git error, missing binary, ...).
        # Never fabricate "main" here (FR-013/C7) — that risks landing upgrade
        # churn on a branch the checkout was never actually on. Skip with a
        # warning, same shape as the detached-HEAD path below.
        return False, committed_paths, BRANCH_DETECTION_FAILED_WARNING

    if not destination_ref:
        # Detached HEAD (or bare checkout): there is no branch to land the
        # bookkeeping commit on. Never guess a ref here — committing upgrade
        # churn onto the wrong branch is worse than leaving it for review.
        return False, committed_paths, DETACHED_HEAD_WARNING

    # The upgrade flow runs outside any mission, so there is no coordination
    # split to reconcile: the current branch is landing == coordination ==
    # target. Construct a ref-only CommitTarget (C-007) for it and assert the
    # upgrade bookkeeping capability explicitly (T009 / FR-008). The old reliance
    # on the "chore: apply spec-kitty upgrade changes" message-prefix exception is
    # now irrelevant — the message is just a message; the capability carries the
    # authorization to land on a protected branch (e.g. the operator's main).
    upgrade_target = CommitTarget(ref=destination_ref)
    # FR-022: the migration's own `git rm --cached` rides in the same commit, through
    # safe_commit's temp index, so the file never leaves the disk.
    index_deletion_kwargs: dict[str, Any] = {"index_deletions": tuple(index_deletions)} if index_deletions else {}
    # #7612: passed only when set, so a born-branch commit calls safe_commit exactly as before.
    root_commit_kwargs: dict[str, Any] = {"allow_root_commit": True} if allow_root_commit else {}

    try:
        safe_commit(
            repo_root=checkout,
            worktree_root=checkout,
            target=upgrade_target,
            message=commit_message,
            paths=tuple(files_to_commit),
            capability=GuardCapability.UPGRADE_BOOKKEEPING,
            **index_deletion_kwargs,
            **root_commit_kwargs,
        )
    except SafeCommitRecoveryFailed:
        # #4888/FR-012 (defense-in-depth): unlike every other exception below,
        # this one is NOT allowed to flatten to the generic
        # "please review and commit manually" skip warning. It carries
        # structured recovery state (``orphan_stash_ref``, ``commit_sha``)
        # that the caller needs verbatim to know whether the commit actually
        # landed and, if so, on top of what. Swallowing it here previously
        # meant `upgrade` exited 0 with a misleading "please commit manually"
        # even when the commit had already landed and the operator's own
        # staging was stranded in an orphaned stash. Let it propagate; the
        # CLI layer (``cli.commands.upgrade``) renders it honestly.
        raise
    except Exception:
        if raise_commit_failure:
            raise
        return (
            False,
            committed_paths,
            UPGRADE_COMMIT_SKIP_WARNING,
        )

    # The metadata stamp is left out when it was dirty at baseline (the baseline filter above),
    # so say so rather than letting teammates re-run the schema-3 migration silently.
    return True, committed_paths, METADATA_DIRTY_AT_BASELINE_WARNING if _METADATA_PATH in (baseline_paths or ()) else None
