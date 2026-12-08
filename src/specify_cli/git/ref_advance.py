"""Branch ref advance with checked-out-worktree resync (#1826).

The merge pipeline advances ``refs/heads/<branch>`` via ``git update-ref``
from detached temporary worktrees. ``update-ref`` is plumbing: it bypasses
git's checked-out-branch protection and updates nothing in any worktree that
has the branch checked out. That worktree is left with an index/working tree
*behind its own HEAD* — the next safe-commit through it sees phantom staged
deletions, and a plain ``git commit`` from its stale index would silently
delete the advanced commits' files from the branch (#1826).

:func:`advance_branch_ref` is the sanctioned way for the merge pipeline to
advance a branch ref. Safe commits use the narrower
:func:`advance_branch_ref_for_commit`, which CAS-advances only when the target
branch is checked out exactly in the worktree whose requested index paths the
caller reconciles. **Invariant: no sibling worktree may be left checked out
behind a ref either function advanced.** An architectural ratchet
(``tests/architectural/test_merge_pipeline_ratchets.py``) enforces that no
raw ``update-ref`` subprocess invocation exists in ``src/specify_cli``
outside this module (AC-B3).

Atomicity: :func:`advance_branch_ref` moves the ref with a compare-and-swap
``git update-ref <ref> <new> <expected_old>`` (3-arg), mirroring the
rollback path :func:`restore_branch_ref`. Correctness rests on that CAS, not
on any external lock: if the ref changed between the value the caller read at
the start of its merge transaction and the write, ``update-ref`` returns
non-zero and this function raises :class:`RefAdvanceError` rather than
clobbering the concurrent writer's commit (FR-003). It never falls back to a
2-arg write and never retries. The merge pipeline may still serialize its own
call sites, but that serialization is no longer what makes the advance safe —
the ``__global_merge__`` lock is unlinkable by ``merge --abort`` (#4996), so
resting correctness on it was the latent hazard this CAS closes.

Advance intents (FR-006, C-006): inside a :func:`reporting_advance_intents`
block, :func:`advance_branch_ref` and :func:`advance_branch_ref_for_commit`
report ``(branch, old_sha, new_sha)`` to the installed sink after every
precondition check and strictly BEFORE the compare-and-swap write. ``old_sha``
is the CAS old value handed to git. A raising sink fails the advance closed (the
ref does not move). A reported intent is not proof of a move: git may still
refuse the CAS. :func:`restore_branch_ref` never reports. The sink is injected,
so this module never imports the consolidation layer that persists it.
"""

from __future__ import annotations

import enum
import subprocess
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

# Downward-only imports into the zero-dependency kernel root. ``ref_advance`` is
# git plumbing and must NOT import ``specify_cli`` (C-003, enforced by the
# NFR-004 ratchet in ``tests/architectural/test_layer_rules.py``); the kernel is
# the one layer reachable from both plumbing and application, so the malformed
# *definition* (``decode_meta``/``MetaDecodeError``) and the VCS-lock comparator
# (absent != present-but-null, C-005) live there and are consumed here.
from kernel.git import GitCommandError, GitPath, StatusEntry, status_entries, tree_paths
from kernel.git.read_cache import cached_git_read
from kernel.meta_decode import MetaDecodeError, decode_meta
from kernel.vcs_lock import is_vcs_lock_only_change

# Basename of the mission metadata file whose VCS-lock-only changes are tolerated.
_META_FILENAME: str = "meta.json"

# Text appended to an untracked/ignored entry flagged as a reset-hard obstruction.
# The verdict itself is typed (:class:`_DirtyReason`); this is display only.
_RESET_OBSTRUCTION_NOTE: str = "would be overwritten by reset --hard to "
_REMOVAL_NOTE: str = "untracked local file would be discarded by worktree removal"

# Sentinel for the short OID displayed when a ref has no current value yet.
_UNBORN: str = "<unborn>"

# The all-zero OID: ``git update-ref <ref> <new> <zero>`` asserts the ref does
# not already exist, the CAS form of creating an unborn ref.
_ZERO_OID: str = "0" * 40

#: Receives ``(branch, old_sha, new_sha)`` for an advance about to be written.
AdvanceIntentSink = Callable[[str, str, str], None]

_ADVANCE_INTENT_SINK: ContextVar[AdvanceIntentSink | None] = ContextVar("_advance_intent_sink", default=None)


@contextmanager
def reporting_advance_intents(sink: AdvanceIntentSink) -> Iterator[None]:
    """Install *sink* to receive every branch advance this context is about to write.

    :func:`advance_branch_ref` and :func:`advance_branch_ref_for_commit` call
    ``sink(branch, old_sha, new_sha)`` after their precondition checks and
    immediately before the compare-and-swap ``update-ref``; ``old_sha`` is the
    CAS old value passed to git (the zero OID for an unborn ref). If the sink
    raises, the exception propagates and the ref is not moved. The previous
    sink (or none) is reinstated on exit, including when the block raises.
    """
    token = _ADVANCE_INTENT_SINK.set(sink)
    try:
        yield
    finally:
        _ADVANCE_INTENT_SINK.reset(token)


def advance_intents_reported() -> bool:
    """True while a :func:`reporting_advance_intents` sink is installed in this context.

    A writer that would otherwise move a branch without this module (``safe_commit``'s
    porcelain ``git commit``) reads it to route its move through
    :func:`advance_branch_ref_for_commit` instead, so the sink sees that move too.
    """
    return _ADVANCE_INTENT_SINK.get() is not None


def _report_advance_intent(branch: str, old_sha: str, new_sha: str) -> None:
    """Hand an imminent advance to the installed sink, if any (a raise fails the advance closed)."""
    sink = _ADVANCE_INTENT_SINK.get()
    if sink is not None:
        sink(branch, old_sha, new_sha)


def _cas_expected_old(expected_old_sha: str | None, observed_old_sha: str) -> str:
    """Resolve the compare-and-swap *old value* token for ``git update-ref``.

    ``expected_old_sha`` is the value the caller read at the start of its merge
    transaction (WP06 threads it). When absent — the interim default until that
    wiring lands — fall back to the value :func:`advance_branch_ref` observed at
    entry, so the write is still an atomic CAS rather than an unconditional
    2-arg overwrite. An ``<unborn>`` observed value maps to the zero OID, which
    ``git update-ref`` reads as "the ref must not already exist".
    """
    candidate = expected_old_sha if expected_old_sha is not None else observed_old_sha
    return _ZERO_OID if candidate == _UNBORN else candidate


def _update_branch_ref_cas(
    repo_root: Path,
    ref: str,
    new_sha: str,
    expected_old_sha: str,
    *,
    env: dict[str, str] | None = None,
    message: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Perform the single canonical compare-and-swap ref write."""
    args = ["update-ref"]
    if message is not None:
        args.extend(["-m", message])
    args.extend([ref, new_sha, expected_old_sha])
    return _run_git(repo_root, args, env=env)


class RefAdvanceError(RuntimeError):
    """A branch-ref advance failed at the git level (non-dirty cause)."""

    error_code = "REF_ADVANCE_FAILED"


class RefResyncError(RefAdvanceError):
    """The compare-and-swap ref write SUCCEEDED but a checkout resync failed.

    Unlike a plain :class:`RefAdvanceError` (e.g. a CAS refusal: ANOTHER actor
    moved the ref), the ref now holds the value THIS caller wrote. Callers that
    attribute ref moves (the consolidation rollback recorder) must treat it as
    their own move. The worktree named in the message is behind its own HEAD.
    """

    error_code = "REF_RESYNC_FAILED"


class RefRestoreError(RuntimeError):
    """A compare-and-swap branch rollback failed at the git level."""

    error_code = "REF_RESTORE_FAILED"


class RefDeleteError(RuntimeError):
    """A compare-and-swap branch delete was refused or failed at the git level.

    Nothing was deleted: the branch ref is exactly as it was before the call.
    """

    error_code = "REF_DELETE_FAILED"


class RefDeleteMismatchError(RefDeleteError):
    """The branch is no longer at the tip the caller approved for deletion.

    ``actual_sha`` is the tip the branch holds now, or ``None`` when the
    branch no longer exists. The commits past ``expected_sha`` are intact.
    """

    error_code = "REF_DELETE_TIP_MOVED"

    def __init__(self, *, branch: str, expected_sha: str, actual_sha: str | None) -> None:
        self.branch = branch
        self.expected_sha = expected_sha
        self.actual_sha = actual_sha
        found = "the branch no longer exists" if actual_sha is None else f"the branch is now at {actual_sha[:12]}"
        super().__init__(f"Refusing to delete branch {branch!r}: it was approved for deletion at {expected_sha[:12]} but {found}. The branch was not deleted.")


class RefDeleteCheckedOutError(RefDeleteError):
    """The branch is checked out in a worktree; deleting its ref would orphan that checkout."""

    error_code = "REF_DELETE_CHECKED_OUT"

    def __init__(self, *, branch: str, worktree_path: Path) -> None:
        self.branch = branch
        self.worktree_path = worktree_path
        super().__init__(f"Refusing to delete branch {branch!r}: it is checked out in the worktree at {worktree_path}.")


class RefAdvanceNonFastForwardError(RefAdvanceError):
    """The requested ref advance would move a branch backwards or sideways."""

    error_code = "REF_ADVANCE_NON_FAST_FORWARD"

    def __init__(self, *, branch: str, old_sha: str, new_sha: str) -> None:
        self.branch = branch
        self.old_sha = old_sha
        self.new_sha = new_sha
        super().__init__(
            f"Refusing to advance branch {branch!r} ({old_sha[:12]} -> {new_sha[:12]}): target is not a fast-forward descendant of the current branch tip."
        )


@dataclass
class _WorktreeEntry:
    """One ``git worktree list --porcelain`` block."""

    path: Path
    branch: str | None = None
    detached: bool = False
    lines: list[str] = field(default_factory=list)


class ResidueClassifier(Protocol):
    """What a destructive git operation needs to know to decide disposability (#5965 / #5966).

    Structural so this module stays git plumbing (zero ``specify_cli`` imports,
    C-003): the concrete implementation is
    :class:`specify_cli.coordination.coherence.ResidueContext`. A caller passes
    CONTEXT (which checkout, which Mission, which stored topology) instead of a
    context-free predicate, so the wrong predicate cannot be written.
    """

    def is_disposable(self, path: str) -> bool:
        """True when ``path`` (repo-relative) is regenerable residue a destroy may discard."""
        ...

    def for_checkout(self, repo_root: Path, worktree: Path) -> ResidueClassifier:
        """The classifier for ``worktree`` itself (its role derives from where it lives)."""
        ...


def resolve_residue_predicate(
    context: ResidueClassifier | None,
    *,
    repo_root: Path | None = None,
    worktree: Path | None = None,
) -> Callable[[str], bool] | None:
    """Turn ``context`` into the one disposability predicate the dirty scan consults.

    ``None`` is the strictest answer (no path is disposable). When ``repo_root``
    and ``worktree`` are given, the context is re-targeted at that checkout so
    each checkout is judged by its OWN role.
    """
    if context is None:
        return None
    if repo_root is not None and worktree is not None:
        context = context.for_checkout(repo_root, worktree)
    return context.is_disposable


MAX_LISTED_ENTRIES = 20
"""Refusal messages list at most this many entries, then a count (NFR-002)."""


def format_entry_lines(entries: list[str], *, indent: str = "    ") -> str:
    """Render ``entries`` one per line, truncated at :data:`MAX_LISTED_ENTRIES` plus a count."""
    shown = [f"{indent}{entry}" for entry in entries[:MAX_LISTED_ENTRIES]]
    hidden = len(entries) - MAX_LISTED_ENTRIES
    if hidden > 0:
        shown.append(f"{indent}... and {hidden} more")
    return "\n".join(shown)


class RefAdvanceDirtyWorktreeError(RuntimeError):
    """A worktree with the advanced branch checked out holds local state.

    Raised BEFORE the ref is advanced and BEFORE any ``reset --hard`` runs
    (NFR-002: no silent data discard). Carries the full divergence context
    (NFR-003) so operators can resolve without forensic git archaeology.
    """

    error_code = "REF_ADVANCE_DIRTY_WORKTREE"

    def __init__(
        self,
        *,
        worktree_path: Path,
        branch: str,
        old_sha: str,
        new_sha: str,
        dirty_entries: list[str],
    ) -> None:
        self.worktree_path = worktree_path
        self.branch = branch
        self.old_sha = old_sha
        self.new_sha = new_sha
        self.dirty_entries = dirty_entries
        entries = format_entry_lines(dirty_entries)
        super().__init__(
            f"Refusing to advance branch {branch!r} "
            f"({old_sha[:12]} -> {new_sha[:12]}): the worktree at "
            f"{worktree_path} has it checked out and holds uncommitted local "
            f"changes that a resync (`git reset --hard`) would destroy "
            f"(#1826 / NFR-002).\n"
            f"  Dirty entries:\n{entries}\n"
            f"  Commit, stash, or revert these changes in {worktree_path}."
        )


def _run_git(
    cwd: Path,
    args: list[str],
    *,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def _list_worktrees(repo_root: Path, env: dict[str, str] | None) -> list[_WorktreeEntry]:
    """Parse ``git worktree list --porcelain`` into entries.

    #7689: inside the run's git read cache scope a repeat costs no process
    while the worktree administrative files and refs are unchanged; any
    worktree add/remove/prune, checkout or ref move invalidates it.
    """
    result = cached_git_read(
        repo_root,
        ("worktree-list-porcelain", str(repo_root)),
        lambda: _run_git(repo_root, ["worktree", "list", "--porcelain"], env=env),
        env=env,
        store_if=lambda listing: listing.returncode == 0,  # a failed listing is never replayed to another reader of the key
    )
    if result.returncode != 0:
        raise RefAdvanceError(f"Could not enumerate worktrees of {repo_root}: {result.stderr.strip() or result.stdout.strip()}")
    entries: list[_WorktreeEntry] = []
    current: _WorktreeEntry | None = None
    for line in result.stdout.splitlines():
        if line.startswith("worktree "):
            current = _WorktreeEntry(path=Path(line.removeprefix("worktree ")))
            entries.append(current)
        elif current is not None and line.startswith("branch "):
            current.branch = line.removeprefix("branch ")
        elif current is not None and line == "detached":
            current.detached = True
    return entries


def _target_tree_paths(repo_root: Path, new_sha: str, env: dict[str, str] | None) -> frozenset[GitPath]:
    """Return tracked paths present at ``new_sha``."""
    try:
        return tree_paths(repo_root, new_sha, env=env)
    except GitCommandError as exc:
        raise RefAdvanceError(f"Could not inspect target tree {new_sha}: {exc}") from exc


def _path_obstructs_target_tree(path: GitPath, target_paths: Collection[GitPath]) -> bool:
    """Return True when an untracked/ignored path may be clobbered by reset.

    A reset clobbers *path* when the target tree has that exact path, a path
    inside it (#5392: ignored directory ``src/local data/`` and incoming
    ``src/local data/notes.txt``), or one of its ancestors (#5400: ignored
    ``src/store/local.txt`` and incoming file ``src/store``). Paths compare by
    component (:meth:`GitPath.overlaps`), never as text, so ``store`` does not
    obstruct ``storehouse`` and a path git would print quoted still matches.
    The repository root never obstructs.
    """
    if isinstance(target_paths, _TargetOverlapIndex):
        return target_paths.overlaps(path)
    return any(path.overlaps(target) for target in target_paths)


class _TargetOverlapIndex(Collection[GitPath]):
    """The target tree's paths, indexed so one overlap test costs ``O(depth)`` (#7746).

    :meth:`GitPath.overlaps` against every target path costs ``O(target
    paths)`` per local path, so judging many local files was ``O(files x
    target paths)``. The index answers the same relation from two sets: the
    target paths themselves (exact match, or a target that is an ancestor of
    the local path) and every proper ancestor of a target path (a local path
    that contains a target). It iterates, sizes and tests membership as the
    plain path collection it wraps.
    """

    def __init__(self, target_paths: Collection[GitPath]) -> None:
        self._paths = frozenset(target_paths)
        self._parts = frozenset(path.parts for path in self._paths)
        self._ancestor_parts = frozenset(path.parts[:depth] for path in self._paths for depth in range(1, len(path.parts)))

    def overlaps(self, path: GitPath) -> bool:
        """Whether *path* overlaps any target path, exactly as :meth:`GitPath.overlaps` would; the root never does."""
        parts = path.parts
        if not parts:
            return False
        if parts in self._parts or parts in self._ancestor_parts:
            return True
        return any(parts[:depth] in self._parts for depth in range(1, len(parts)))

    def __contains__(self, item: object) -> bool:
        return item in self._paths

    def __iter__(self) -> Iterator[GitPath]:
        return iter(self._paths)

    def __len__(self) -> int:
        return len(self._paths)


def _decode_meta_named(raw: str, *, source: str) -> dict[str, object]:
    """Decode ``meta.json`` *raw* content via the kernel L1, naming *source* on failure.

    :func:`kernel.meta_decode.decode_meta` owns the single malformed *definition*;
    its bare message does not name which file was unparseable. This plumbing
    caller owns the source-named message (mirroring L2's path-named contract) so
    a corrupt read fails loud identifying the ``meta.json`` blob (``HEAD:<path>``
    for a committed read, the filesystem path for a worktree read) instead of
    being silently absorbed (FR-003..FR-007).
    """
    try:
        parsed = decode_meta(raw, on_malformed="raise")
    except MetaDecodeError as exc:
        raise MetaDecodeError(f"Malformed meta.json at {source}: {exc}") from exc
    # ``on_malformed="raise"`` returns a mapping or raises; the ``None`` arm is
    # unreachable but keeps the return type total for mypy.
    return parsed if parsed is not None else {}


def _committed_meta_object(
    worktree: Path,
    path: str,
    env: dict[str, str] | None,
) -> dict[str, object]:
    """Return the ``meta.json`` object committed at ``HEAD:<path>``.

    Absent at HEAD (``git show`` returncode != 0, e.g. a newly added
    ``meta.json``) returns an empty dict -- so every working-copy key is treated
    as changed and a real file exceeds the lock set. A **present-but-unparseable**
    committed blob raises :class:`MetaDecodeError` naming ``HEAD:<path>`` (fail
    loud, FR-004/FR-006) instead of being silently absorbed.
    """
    result = _run_git(worktree, ["show", f"HEAD:{path}"], env=env)
    if result.returncode != 0:
        return {}
    return _decode_meta_named(result.stdout, source=f"HEAD:{path}")


def _meta_change_is_vcs_lock_only(
    worktree: Path,
    path: str,
    env: dict[str, str] | None,
) -> bool:
    """Whether the tracked-modified ``meta.json`` at ``path`` is a lock stamp.

    Decodes the working-copy object and the committed object through the kernel
    L1 and compares them with :func:`kernel.vcs_lock.is_vcs_lock_only_change`
    (sentinel comparator: absent != present-but-null, C-005). A missing working
    copy (or a deletion, ``OSError``) is genuine dirt (``False``) so it still
    blocks the advance; a **present-but-unparseable** working copy raises
    :class:`MetaDecodeError` naming the file (fail loud, FR-003/FR-005).
    """
    meta_path = worktree / path
    try:
        worktree_text = meta_path.read_text(encoding="utf-8")
    except OSError:
        return False
    worktree_meta = _decode_meta_named(worktree_text, source=str(meta_path))
    committed_meta = _committed_meta_object(worktree, path, env)
    return is_vcs_lock_only_change(committed_meta, worktree_meta)


class _DirtyReason(enum.Enum):
    """Why :func:`_dirty_entries` reports an entry; callers decide on this, never on message text."""

    TRACKED = "tracked"
    """A staged/unstaged change against a tracked path."""
    OBSTRUCTION = "obstruction"
    """An untracked/ignored path a ``reset --hard`` to the target tree would overwrite."""
    REMOVAL = "removal"
    """An untracked file a ``worktree remove --force`` would discard."""


def _status_for_dirty_check(worktree: Path, env: dict[str, str] | None) -> list[StatusEntry]:
    """Tracked changes and every untracked *file* (``status.showUntrackedFiles`` ignored), plus collapsed ignored entries.

    Untracked files are listed individually so a residue classifier sees
    ``newdir/status.json`` rather than ``newdir/``. Ignored entries stay
    collapsed (``!! .venv/``): expanding them would list every file of a build
    tree and they need only a path-overlap test.
    """
    entries = list(status_entries(worktree, untracked="all", env=env))
    entries += [entry for entry in status_entries(worktree, ignored=True, untracked="normal", env=env) if entry.is_ignored]
    return entries


def _dirty_entries(
    worktree: Path,
    env: dict[str, str] | None,
    *,
    new_sha: str,
    target_paths: Collection[GitPath],
    is_disposable: Callable[[str], bool] | None = None,
    treat_untracked_as_dirty: bool = False,
) -> list[str]:
    """The display lines of :func:`_dirty_verdicts` (for messages; never decide on them)."""
    verdicts = _dirty_verdicts(
        worktree,
        env,
        new_sha=new_sha,
        target_paths=target_paths,
        is_disposable=is_disposable,
        treat_untracked_as_dirty=treat_untracked_as_dirty,
    )
    return [line for _, line in verdicts]


def _dirty_verdicts(
    worktree: Path,
    env: dict[str, str] | None,
    *,
    new_sha: str,
    target_paths: Collection[GitPath],
    is_disposable: Callable[[str], bool] | None = None,
    treat_untracked_as_dirty: bool = False,
) -> list[tuple[_DirtyReason, str]]:
    """Return typed ``(reason, display line)`` pairs for the entries that a ``reset --hard`` would destroy.

    Most untracked/ignored files survive ``git reset --hard``, but an
    untracked or ignored path that obstructs a tracked path in ``new_sha`` is
    overwritten by git during the reset. Treat those obstructions as local
    state and refuse before moving the ref (NFR-002).

    ``treat_untracked_as_dirty`` (#4753 Finding A): the obstruction-only rule
    above is correct for ``advance_branch_ref``'s ``reset --hard`` semantics
    (an untracked file that does NOT obstruct the target tree survives the
    reset unharmed), but it is WRONG for a ``git worktree remove --force``
    caller — that command deletes the entire worktree directory tree,
    obstruction or not, so an untracked-only operator file is destroyed even
    though this predicate's default reading called it safe. When True, every
    untracked (``??``) entry not exempted by ``is_disposable`` counts as dirty,
    regardless of obstruction. Ignored (``!!``) entries are unaffected — they
    remain obstruction-gated, since an ignored path (build output, ``.venv``,
    caches) is expected disposable debris in either a reset or a removal.
    Defaults to ``False`` so every existing caller (``advance_branch_ref``) is
    byte-unchanged.

    Everything staged or unstaged against tracked paths is also unique local
    state and blocks the resync -- UNLESS ``is_disposable`` recognizes it (see
    below), closing the #2795 / FR-012 cross-gate disagreement: a tracked
    entry used to have only the narrow ``_META_FILENAME`` vcs-lock escape, so
    a general toolchain-generated churn path (coordination-branch status
    residue, spec-kitty's own bookkeeping) was fatal here while every other
    churn-classifying gate (``merge/git_probes.py``,
    ``review/dirty_classifier.py``) already exempted it -- same file, opposite
    verdict. Consulting ``is_disposable`` first, for BOTH tracked and untracked
    entries, makes this gate agree with the others (WP13 / IC-07c).

    Args:
        is_disposable: Predicate returning True for a repo-relative path that is
            toolchain-generated churn (coordination-branch status/matrix
            residue, spec-kitty's own bookkeeping such as ``meta.json``) a
            caller wants excluded from the dirty check, for both untracked and
            tracked entries (#1878 / #2795 / FR-012). Pass
            :func:`specify_cli.coordination.coherence.is_toolchain_generated_churn`
            (this module stays git-plumbing and does not import it itself --
            the caller injects the classifier). ``None`` disables the
            exemption entirely (git-plumbing default: nothing is toolchain
            churn without an injected classifier).
    """
    try:
        entries = _status_for_dirty_check(worktree, env)
    except GitCommandError as exc:
        raise RefAdvanceError(f"Could not inspect worktree state at {worktree}: {exc}") from exc
    if not isinstance(target_paths, _TargetOverlapIndex):
        target_paths = _TargetOverlapIndex(target_paths)
    dirty: list[tuple[_DirtyReason, str]] = []
    for entry in entries:
        reason = _dirty_reason(
            worktree,
            env,
            entry,
            new_sha=new_sha,
            target_paths=target_paths,
            is_disposable=is_disposable,
            treat_untracked_as_dirty=treat_untracked_as_dirty,
        )
        if reason is None:
            continue
        if _is_collapsed_ignored_obstruction(entry, reason) and not _collapsed_ignored_directory_obstructs(
            worktree, env, entry, new_sha=new_sha, target_paths=target_paths, is_disposable=is_disposable
        ):
            continue
        dirty.append(reason)
    return dirty


def _is_collapsed_ignored_obstruction(entry: StatusEntry, reason: tuple[_DirtyReason, str]) -> bool:
    """Whether *entry* is a collapsed ``!! dir/`` that overlaps the target tree only as a directory."""
    return reason[0] is _DirtyReason.OBSTRUCTION and entry.is_ignored and entry.is_directory


def _collapsed_ignored_directory_obstructs(
    worktree: Path,
    env: dict[str, str] | None,
    entry: StatusEntry,
    *,
    new_sha: str,
    target_paths: Collection[GitPath],
    is_disposable: Callable[[str], bool] | None,
) -> bool:
    """Re-judge a collapsed ignored directory that overlaps the target tree, file by file (#7746).

    :func:`_status_for_dirty_check` keeps ignored directories collapsed so a
    build tree is not listed file by file. A collapsed directory overlaps the
    target tree as soon as the target tracks *any* path under it, though the
    reset only overwrites the ignored files that themselves collide. The
    repository-root ``kitty-specs/<mission>/`` holding nothing but the
    decisions runtime lock is that shape: the directory overlaps the incoming
    ``spec.md`` while the lock collides with nothing, and the depth-exact
    ``is_disposable`` exemption (#6628) never saw the lock's own path.

    Only this entry is expanded, so trees that do not overlap the target
    (``.venv/``, caches) stay collapsed. Each ignored file under it gets the
    ordinary :func:`_dirty_reason` verdict; the directory still blocks when any
    of them would be overwritten, and it is still reported as the one
    collapsed entry the operator sees in ``git status``. Fail-closed: an
    expansion that lists nothing (a race, or content git will not list)
    keeps the directory-level verdict, a nested repository git reports as a
    directory is judged at that granularity, and a git error refuses.
    """
    try:
        children = [child for child in status_entries(worktree, pathspecs=(str(entry.path),), untracked="all", ignored=True, env=env) if child.is_ignored]
    except GitCommandError as exc:
        raise RefAdvanceError(f"Could not inspect ignored directory {entry.display()} at {worktree}: {exc}") from exc
    if not children:
        return True
    return any(
        _dirty_reason(
            worktree,
            env,
            child,
            new_sha=new_sha,
            target_paths=target_paths,
            is_disposable=is_disposable,
            treat_untracked_as_dirty=False,
        )
        is not None
        for child in children
    )


def _dirty_reason(
    worktree: Path,
    env: dict[str, str] | None,
    entry: StatusEntry,
    *,
    new_sha: str,
    target_paths: Collection[GitPath],
    is_disposable: Callable[[str], bool] | None,
    treat_untracked_as_dirty: bool,
) -> tuple[_DirtyReason, str] | None:
    """The typed verdict and display line for *entry*, or ``None`` when a reset leaves it alone (see :func:`_dirty_verdicts`)."""
    path = str(entry.path)
    if is_disposable is not None and is_disposable(path):
        return None
    if entry.is_untracked and treat_untracked_as_dirty:
        return _DirtyReason.REMOVAL, f"{entry.display()} ({_REMOVAL_NOTE})"
    if entry.is_untracked or entry.is_ignored:
        if _path_obstructs_target_tree(entry.path, target_paths):
            # #7540 item 5: also say what the file is in words. The ``XY path`` prefix
            # stays (callers and tests read it), but a bare ``!!`` was read as
            # "spec-kitty ignores this" when only a broad rule such as ``*.lock`` matched.
            state = "ignored by a .gitignore or exclude rule" if entry.is_ignored else "untracked"
            return _DirtyReason.OBSTRUCTION, f"{entry.display()} ({_RESET_OBSTRUCTION_NOTE}{new_sha[:12]}; {state})"
        return None
    # A tracked ``meta.json`` whose only diff against HEAD is the claim-time
    # VCS lock is a regenerable stamp, not destructive local state: the
    # resync discards it and the next claim rewrites it (#2795 / C-010). A
    # genuine meta edit still falls through and blocks (no false-open).
    if entry.path.name == _META_FILENAME and _meta_change_is_vcs_lock_only(worktree, path, env):
        return None
    return _DirtyReason.TRACKED, entry.display()


def reset_would_obstruct_untracked(
    repo_root: Path,
    ref: str = "HEAD",
    *,
    env: dict[str, str] | None = None,
) -> bool:
    """True when ``git reset --hard <ref>`` would clobber an untracked-or-ignored file.

    #4997 (follow-up, data-loss). ``git reset --hard`` overwrites any UNTRACKED
    **or IGNORED** path that collides with a path tracked in ``ref``'s tree --
    ``git diff`` is blind to both, and scanning only untracked files (e.g. ``git
    ls-files --others --exclude-standard``) hides gitignored paths, reopening the
    hole for a path a mission force-added (``git add -f``) despite a
    ``.gitignore`` entry: the operator's genuine gitignored file at that same
    path would be silently clobbered by the reset.

    This is the PUBLIC seam for a caller outside this module (the ``merge/``
    layer, INV-3) to ask that obstruction question without reaching into this
    module's private helpers. It delegates entirely to :func:`_dirty_verdicts` --
    the single obstruction authority this module already reuses for
    :func:`advance_branch_ref` -- and simply asks whether any of the entries it
    returns are one it tagged as a reset-hard obstruction (``??``/``!!``
    entries whose typed reason is :attr:`_DirtyReason.OBSTRUCTION`), ignoring tracked-change
    entries: this seam answers only "would the reset clobber untracked/ignored
    local state", not "is the worktree dirty" in general -- callers that also
    need the tracked-change question (e.g. :func:`specify_cli.consolidation.preflight
    .is_pure_behind_head_lag`) answer it separately (``git diff --quiet``
    against their own base). It reads status through ``kernel.git``; no
    porcelain parsing lives outside ``src/kernel/git/``
    (``tests/architectural/test_git_path_listing_owner.py``).

    Fail-closed: any git error (non-zero exit) or unexpected exception returns
    True -- a reset whose safety could not be proven is never treated as safe.
    """
    try:
        target_paths = _target_tree_paths(repo_root, ref, env)
        verdicts = _dirty_verdicts(repo_root, env, new_sha=ref, target_paths=target_paths)
    except Exception:
        return True
    return any(reason is _DirtyReason.OBSTRUCTION for reason, _ in verdicts)


def worktrees_with_branch_checked_out(repo_root: Path, branch: str, *, env: dict[str, str] | None = None) -> list[Path]:
    """Paths of every worktree that has ``refs/heads/<branch>`` checked out (detached checkouts excluded).

    The checkouts :func:`advance_branch_ref` resyncs when it moves ``branch``. Public so the
    consolidation preflight can inspect, before any mutation, the same set this module would
    refuse or reset mid-run (#5613).

    Raises:
        RefAdvanceError: the worktrees could not be enumerated.
    """
    ref = f"refs/heads/{branch}"
    return [entry.path for entry in _list_worktrees(repo_root, env) if not entry.detached and entry.branch == ref]


def _checkout_content_equals(worktree: Path, sha: str, env: dict[str, str] | None) -> bool:
    """True when the index AND the tracked working tree of *worktree* both equal the tree of *sha*.

    ``git diff --quiet`` exits 0 only on no difference; a difference (1) or any
    git error answers ``False`` (never proven equal).
    """
    unstaged = _run_git(worktree, ["diff", "--quiet", sha, "--"], env=env)
    if unstaged.returncode != 0:
        return False
    staged = _run_git(worktree, ["diff", "--cached", "--quiet", sha, "--"], env=env)
    return staged.returncode == 0


def _checkouts_ready_for(
    repo_root: Path,
    branch: str,
    new_sha: str,
    env: dict[str, str] | None,
    *,
    old_sha: str,
    accept_at_target: bool = False,
    context: ResidueClassifier | None = None,
) -> list[Path]:
    """List worktrees with ``branch`` checked out, refusing if any is dirty.

    Runs strictly BEFORE the ref moves so a refusal is atomic (nothing
    advanced, nothing reset). Shared by :func:`advance_branch_ref` and
    :func:`restore_branch_ref` (``resync_checkouts=True``).

    ``accept_at_target`` (restore only, FR-012): a checkout whose index and
    tracked working tree already equal ``new_sha`` is the state a kill leaves
    between ``update-ref`` and the resync (HEAD moved, content did not). Its
    tracked verdicts are differences against the moved HEAD, not local work, so
    they are skipped; untracked/ignored obstructions still refuse.
    """
    checkouts = worktrees_with_branch_checked_out(repo_root, branch, env=env)
    target_paths = _target_tree_paths(repo_root, new_sha, env)
    for worktree in checkouts:
        verdicts = _dirty_verdicts(
            worktree,
            env,
            new_sha=new_sha,
            target_paths=target_paths,
            is_disposable=resolve_residue_predicate(context, repo_root=repo_root, worktree=worktree),
        )
        if accept_at_target and verdicts and _checkout_content_equals(worktree, new_sha, env):
            verdicts = [verdict for verdict in verdicts if verdict[0] is not _DirtyReason.TRACKED]
        dirty = [line for _, line in verdicts]
        if dirty:
            raise RefAdvanceDirtyWorktreeError(
                worktree_path=worktree.resolve(),
                branch=branch,
                old_sha=old_sha,
                new_sha=new_sha,
                dirty_entries=dirty,
            )
    return checkouts


def _resync_checkouts(
    checkouts: list[Path],
    branch: str,
    env: dict[str, str] | None,
    *,
    context: str,
) -> None:
    """Hard-reset each checkout to the (already moved) ``branch`` ref (#1826).

    Raises :class:`RefResyncError` (the ref already moved) when a reset fails.
    """
    for worktree in checkouts:
        reset = _run_git(worktree, ["reset", "--hard", branch], env=env)
        if reset.returncode != 0:
            raise RefResyncError(
                f"{context} but "
                f"failed to resync the checked-out worktree at {worktree}: "
                f"{reset.stderr.strip() or reset.stdout.strip()}. "
                f"The worktree is behind its own HEAD (#1826); repair with "
                f"`git -C {worktree} reset --hard` once the cause is fixed."
            )


def advance_branch_ref(
    repo_root: Path,
    branch: str,
    new_sha: str,
    *,
    expected_old_sha: str | None = None,
    env: dict[str, str] | None = None,
    context: ResidueClassifier | None = None,
) -> None:
    """Advance ``refs/heads/<branch>`` to ``new_sha`` and resync checkouts.

    Invariant (#1826): **no worktree may be left checked out behind a ref
    this function advanced.** After a successful return, every worktree with
    ``branch`` checked out has HEAD == index == working tree == ``new_sha``
    (CONSISTENT). With no such checkout, behavior is identical to a raw
    compare-and-swap ``git update-ref`` plus the worktree scan.

    Order of operations (atomic refusal): all checked-out worktrees are
    dirty-checked BEFORE the ref moves, so a refusal leaves the ref, every
    worktree, and the merge state exactly as found. The ref itself moves under
    a compare-and-swap ``git update-ref <ref> <new_sha> <expected_old>`` — a
    concurrent move fails the write closed (FR-003), mirroring
    :func:`restore_branch_ref`; there is no 2-arg fallback and no retry.

    Args:
        repo_root: Primary repository root (where the ref lives).
        branch: Short branch name (no ``refs/heads/`` prefix).
        new_sha: Commit SHA the branch ref advances to.
        expected_old_sha: The ref value the caller read at the start of its
            merge transaction, used as the compare-and-swap *old value* so a
            concurrent move between that read and this write fails closed
            (FR-003). Keyword-only. **Interim default** ``None`` falls back to
            the value observed at entry, keeping existing merge call sites
            atomic until WP06 threads the transaction-start value; WP06 must
            pass it explicitly at every call site (``lanes/merge.py``,
            ``merge/ordering.py``, ``coordination/commit_router.py``).
        env: Optional subprocess environment (merge pipeline passes its
            ``make_merge_env()`` result through).
        context: A :class:`ResidueClassifier` (``ResidueContext``); ``None`` exempts
            nothing. Every checked-out
            worktree is judged by its OWN role, so a coordination worktree's
            review cycle is never discarded as residue (#5965).

    Raises:
        RefAdvanceDirtyWorktreeError: a worktree with ``branch`` checked out
            holds uncommitted tracked changes (NFR-002/NFR-003); nothing was
            mutated.
        RefAdvanceError: the worktree scan failed at the git level, or the
            compare-and-swap ``update-ref`` failed because the ref changed
            since it was read (fail-closed; never a 2-arg fallback or a retry).
        RefResyncError: the ``RefAdvanceError`` subclass raised when the ref
            WAS advanced but a checked-out worktree could not be resynced.
    """
    ref = f"refs/heads/{branch}"

    old_sha_result = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", ref], env=env)
    old_sha = old_sha_result.stdout.strip() if old_sha_result.returncode == 0 else _UNBORN

    if old_sha != _UNBORN:
        ff_check = _run_git(
            repo_root,
            ["merge-base", "--is-ancestor", old_sha, new_sha],
            env=env,
        )
        if ff_check.returncode == 1:
            raise RefAdvanceNonFastForwardError(
                branch=branch,
                old_sha=old_sha,
                new_sha=new_sha,
            )
        if ff_check.returncode != 0:
            raise RefAdvanceError(f"Could not verify fast-forward ancestry for {branch}: {ff_check.stderr.strip() or ff_check.stdout.strip()}")

    checkouts = _checkouts_ready_for(repo_root, branch, new_sha, env, old_sha=old_sha, context=context)

    expected_old = _cas_expected_old(expected_old_sha, old_sha)
    _report_advance_intent(branch, expected_old, new_sha)
    result = _update_branch_ref_cas(repo_root, ref, new_sha, expected_old, env=env)
    if result.returncode != 0:
        raise RefAdvanceError(
            f"Compare-and-swap advance of {branch!r} "
            f"({old_sha[:12]} -> {new_sha[:12]}) failed: the ref no longer "
            f"matches the expected value {expected_old[:12]} — it changed "
            f"since it was read. Refusing to clobber the concurrent update "
            f"(no 2-arg fallback, no retry). "
            f"git: {result.stderr.strip() or result.stdout.strip()}"
        )

    _resync_checkouts(
        checkouts,
        branch,
        env,
        context=f"Advanced {branch} ({old_sha[:12]} -> {new_sha[:12]})",
    )


def restore_branch_ref(
    repo_root: Path,
    branch: str,
    restored_sha: str,
    *,
    expected_current_sha: str,
    resync_checkouts: bool = False,
    env: dict[str, str] | None = None,
    context: ResidueClassifier | None = None,
) -> None:
    """Restore a branch ref with compare-and-swap semantics after failure.

    This is the rollback-only counterpart to :func:`advance_branch_ref`.
    It deliberately permits a non-fast-forward move, but only when the ref is
    still at ``expected_current_sha``.

    By DEFAULT (``resync_checkouts=False``) callers own restoration of the
    affected checkout's index and intentionally retain worktree files for
    diagnosis. With ``resync_checkouts=True`` every worktree that has
    ``branch`` checked out is dirty-checked BEFORE the ref moves (a dirty
    checkout raises :class:`RefAdvanceDirtyWorktreeError` and nothing is
    mutated; ``context`` excludes toolchain churn exactly as in
    :func:`advance_branch_ref`), the ref then moves under the same
    compare-and-swap, and each checkout is hard-reset to the restored ref via
    the shared :func:`_resync_checkouts` (HEAD == index == worktree). A
    checkout whose index and worktree already equal ``restored_sha`` (a kill
    between ``update-ref`` and the resync left it behind its HEAD) is accepted
    rather than refused; untracked obstructions still refuse (FR-012). Such a
    checkout is not reset: once the CAS moves the ref its HEAD == index ==
    worktree already, so a live ``index.lock`` there never fails the restore.

    Never reports an advance intent: a restore is not an advance.
    """
    ref = f"refs/heads/{branch}"
    checkouts: list[Path] = []
    if resync_checkouts:
        checkouts = _checkouts_ready_for(
            repo_root,
            branch,
            restored_sha,
            env,
            old_sha=expected_current_sha,
            accept_at_target=True,
            context=context,
        )
    # A checkout whose index and worktree already equal the restore target needs no
    # reset: its HEAD is a symref to the branch, so the CAS alone makes it consistent
    # (and a reset could only fail, e.g. on a live ``index.lock``, #5571 lock arm).
    needs_reset = [worktree for worktree in checkouts if not _checkout_content_equals(worktree, restored_sha, env)]
    result = _update_branch_ref_cas(repo_root, ref, restored_sha, expected_current_sha, env=env)
    if result.returncode != 0:
        raise RefRestoreError(
            f"Failed to restore {branch!r} from {expected_current_sha[:12]} to {restored_sha[:12]}: {result.stderr.strip() or result.stdout.strip()}"
        )
    _resync_checkouts(
        needs_reset,
        branch,
        env,
        context=f"Restored {branch} ({expected_current_sha[:12]} -> {restored_sha[:12]})",
    )


def resync_checkouts_to_tip(
    repo_root: Path,
    branch: str,
    *,
    env: dict[str, str] | None = None,
    context: ResidueClassifier | None = None,
) -> list[Path]:
    """Bring every checkout of ``branch`` back to the branch's CURRENT tip; the ref never moves (#5638).

    For a branch a rollback left where it is: a checkout whose tracked files
    differ from the tip only in toolchain residue (per ``context``) is reset to
    the tip through the shared :func:`_resync_checkouts`. Every checkout is
    dirty-checked first exactly as :func:`advance_branch_ref` does, so any
    non-residue change refuses before anything is reset.

    Returns:
        The checkouts that were reset (already-consistent ones are left alone).

    Raises:
        RefAdvanceDirtyWorktreeError: a checkout holds a non-residue change; nothing was reset.
        RefAdvanceError: the branch or its checkouts could not be read.
        RefResyncError: a reset failed.
    """
    tip_result = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], env=env)
    if tip_result.returncode != 0:
        raise RefAdvanceError(f"Could not resolve {branch!r} to resync its checkouts: {tip_result.stderr.strip() or 'no such branch'}")
    tip = tip_result.stdout.strip()
    checkouts = _checkouts_ready_for(repo_root, branch, tip, env, old_sha=tip, context=context)
    needs_reset = [worktree for worktree in checkouts if not _checkout_content_equals(worktree, tip, env)]
    _resync_checkouts(needs_reset, branch, env, context=f"Kept {branch} at {tip[:12]}")
    return needs_reset


def delete_branch_ref(
    repo_root: Path,
    branch: str,
    expected_sha: str,
    *,
    env: dict[str, str] | None = None,
) -> None:
    """Delete ``refs/heads/<branch>`` only while it still points at ``expected_sha``.

    The delete-side counterpart of :func:`advance_branch_ref`: one
    compare-and-swap ``git update-ref --no-deref -d <ref> <expected_sha>``, so a
    commit that landed after the caller approved ``expected_sha`` is never made
    unreachable (#5570). It never falls back to an unconditional delete, never
    retries, and never restores the ref -- a refusal leaves the branch exactly as
    found and the caller decides what to tell the operator.

    ``--no-deref`` deletes the ref THIS call names, never the ref a symbolic ref
    points at (``refs/heads/<branch>`` may itself be a symref, e.g.
    ``git symbolic-ref refs/heads/x refs/heads/main``). Without it ``update-ref
    -d`` resolves the symref and deletes its target -- possibly a checked-out
    primary branch -- while the checked-out probe below looked at the branch
    name. ``git branch -D`` has always deleted only the named ref (#7212).

    ``update-ref -d`` bypasses git's checked-out-branch protection, so the
    protection ``git branch -D`` gave (#3926) is kept explicitly: a branch that
    any worktree has checked out is refused before the delete is attempted.

    This keeps its own ``update-ref -d`` invocation rather than going through
    :func:`_update_branch_ref_cas`: that helper builds the SET form
    (``update-ref [-m] <ref> <new> <old>``), and a delete has no new value, so sharing it
    would mean a ``new_sha=None`` special case in every advance caller's path.

    Raises:
        RefDeleteCheckedOutError: a worktree has ``branch`` checked out.
        RefDeleteMismatchError: ``branch`` is at a different tip, or absent
            (``actual_sha is None``: the probe after the failed delete found no ref,
            i.e. the branch is already gone and this call destroyed nothing).
        RefDeleteError: git refused the delete for another reason.
    """
    ref = f"refs/heads/{branch}"
    for entry in _list_worktrees(repo_root, env):
        if entry.branch == ref:
            raise RefDeleteCheckedOutError(branch=branch, worktree_path=entry.path)
    result = _run_git(repo_root, ["update-ref", "--no-deref", "-d", ref, expected_sha], env=env)
    if result.returncode == 0:
        return
    probe = _run_git(repo_root, ["rev-parse", "--verify", "--quiet", ref], env=env)
    actual_sha = probe.stdout.strip() if probe.returncode == 0 and probe.stdout.strip() else None
    if actual_sha != expected_sha:
        raise RefDeleteMismatchError(branch=branch, expected_sha=expected_sha, actual_sha=actual_sha)
    raise RefDeleteError(f"Failed to delete branch {branch!r} at {expected_sha[:12]}: {result.stderr.strip() or result.stdout.strip()}")


def advance_branch_ref_for_commit(
    repo_root: Path,
    worktree_root: Path,
    branch: str,
    new_sha: str,
    *,
    expected_old_sha: str,
    message: str,
    env: dict[str, str] | None = None,
) -> None:
    """CAS-advance a safe-commit target without resyncing unrelated paths.

    This narrow seam is only for ``safe_commit``'s path-scoped index
    transaction: after this returns, that caller reconciles the requested
    paths itself. Unlike :func:`advance_branch_ref`, it must not hard-reset a
    worktree, because doing so would discard unrelated staged or working-tree
    state. Before writing, it verifies that the target ref is checked out
    exactly in ``worktree_root``; otherwise a raw ref move could leave a
    sibling checkout stale (#1826), or leave the caller without a checkout to
    reconcile.
    """
    ref = f"refs/heads/{branch}"
    resolved_worktree = worktree_root.resolve()
    checkouts = [entry for entry in _list_worktrees(repo_root, env) if not entry.detached and entry.branch == ref]
    if len(checkouts) > 1:
        raise RefAdvanceError(f"Refusing safe-commit advance of {branch!r}: it is checked out in another worktree too (more than one worktree total).")
    if not checkouts:
        raise RefAdvanceError(f"Refusing safe-commit advance of {branch!r}: it is not checked out in the worktree safe_commit reconciles at {resolved_worktree}.")
    if checkouts[0].path.resolve() != resolved_worktree:
        raise RefAdvanceError(
            f"Refusing safe-commit advance of {branch!r}: it is checked out in other worktree "
            f"{checkouts[0].path.resolve()}, not the worktree safe_commit reconciles at {resolved_worktree}."
        )

    _report_advance_intent(branch, expected_old_sha, new_sha)
    updated = _update_branch_ref_cas(
        repo_root,
        ref,
        new_sha,
        expected_old_sha,
        env=env,
        message=message,
    )
    if updated.returncode != 0:
        detail = (updated.stderr or updated.stdout).strip()
        raise RefAdvanceError(
            f"Compare-and-swap safe-commit advance of {branch!r} failed: expected "
            f"{expected_old_sha[:12]}; refusing to clobber a concurrent ref update. "
            f"git: {detail or 'git update-ref failed'}"
        )


# ---------------------------------------------------------------------------
# Spec Kitty bookkeeping refs (``refs/spec-kitty/**``)
# ---------------------------------------------------------------------------

#: Namespace of the bookkeeping refs spec-kitty records for itself (lane work
#: tips, repo-root claim bases). They are never branches and never checked
#: out, so the #1826 worktree-resync hazard :func:`advance_branch_ref` guards
#: against cannot arise; they still go through this module so the AC-B3
#: ratchet keeps every raw ``update-ref`` in one place.
BOOKKEEPING_REF_PREFIX: str = "refs/spec-kitty/"


class BookkeepingRefError(ValueError):
    """A bookkeeping-ref write named a ref outside ``refs/spec-kitty/``."""

    error_code = "BOOKKEEPING_REF_OUT_OF_NAMESPACE"


def _require_bookkeeping_ref(ref: str) -> None:
    if not ref.startswith(BOOKKEEPING_REF_PREFIX) or ref == BOOKKEEPING_REF_PREFIX:
        raise BookkeepingRefError(
            f"Refusing to write {ref!r}: only {BOOKKEEPING_REF_PREFIX}** bookkeeping refs are written here; branch refs go through advance_branch_ref()."
        )


def bookkeeping_ref_write_args(ref: str, sha: str, *, create_only: bool = False, expected_old: str | None = None) -> list[str]:
    """The git arguments :func:`write_bookkeeping_ref` runs (after ``git``).

    Also what a caller prints when it hands the same write to the operator, so
    the printed command and the one run here never drift apart.

    Raises:
        BookkeepingRefError: *ref* is not under ``refs/spec-kitty/``.
        ValueError: both ``create_only`` and ``expected_old`` were given.
    """
    _require_bookkeeping_ref(ref)
    if create_only and expected_old is not None:
        raise ValueError("create_only and expected_old are exclusive: a created ref has no old value")
    if create_only:
        return ["update-ref", ref, sha, ""]
    if expected_old is not None:
        return ["update-ref", ref, sha, expected_old]
    return ["update-ref", ref, sha]


def write_bookkeeping_ref(repo_root: Path, ref: str, sha: str, *, create_only: bool = False, expected_old: str | None = None) -> bool:
    """Point the bookkeeping ref *ref* at *sha*; return ``True`` on success.

    A plain (2-arg) ``git update-ref``: bookkeeping refs are single-writer
    records owned by their caller, which decides whether a failure matters
    (a best-effort recorder ignores ``False``; a mandatory one raises).
    With ``create_only`` the write fails (``False``) rather than move a ref
    that already exists, so a record of an earlier tip is never overwritten.
    With ``expected_old`` the write is a compare-and-swap: it fails (``False``)
    unless the ref still holds that value.

    Raises:
        BookkeepingRefError: *ref* is not under ``refs/spec-kitty/`` -- a
            branch or any other namespace must never be moved through here.
    """
    return _run_git(repo_root, bookkeeping_ref_write_args(ref, sha, create_only=create_only, expected_old=expected_old)).returncode == 0


def delete_bookkeeping_ref(repo_root: Path, ref: str) -> bool:
    """Delete the bookkeeping ref *ref*; return ``True`` on success.

    Deleting an already-absent ref succeeds (``git update-ref -d`` is a
    no-op for a missing ref), so callers may treat this as idempotent.

    Raises:
        BookkeepingRefError: *ref* is not under ``refs/spec-kitty/``.
    """
    _require_bookkeeping_ref(ref)
    return _run_git(repo_root, ["update-ref", "-d", ref]).returncode == 0


def delete_bookkeeping_refs(repo_root: Path, refs: Collection[str]) -> tuple[str, ...]:
    """Delete every bookkeeping ref in *refs* in one ``git update-ref --stdin`` transaction; return the refs not deleted.

    Already-absent refs count as deleted, as with :func:`delete_bookkeeping_ref`. When the one
    transaction fails, each ref is deleted on its own, so the result names exactly the refs that
    could not be deleted (#5604: one git process per lane cleanup, the #7689 spawn ceiling).

    Raises:
        BookkeepingRefError: a ref is not under ``refs/spec-kitty/``.
    """
    ordered = list(dict.fromkeys(refs))
    for ref in ordered:
        _require_bookkeeping_ref(ref)
    if not ordered:
        return ()
    batch = subprocess.run(
        ["git", "update-ref", "--stdin"],
        cwd=str(repo_root),
        input="".join(f"delete {ref}\n" for ref in ordered),
        capture_output=True,
        text=True,
        check=False,
    )
    if batch.returncode == 0:
        return ()
    return tuple(ref for ref in ordered if not delete_bookkeeping_ref(repo_root, ref))
