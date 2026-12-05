"""Intent-named git path queries, NUL-safe (mission git-paths-are-data).

Every query here asks git for ``-z`` output and returns :class:`GitPath` values
or typed entries, so no caller ever reads git's display text. Display text is
lossy: ``git status`` quotes a path containing a space (``!! "src/local
data/"``) while ``ls-tree`` does not, and a file literally named ``p -> q``
reads like a rename. Comparing those spellings silently fails open (#5392).

Paths given to a query are literal by default: they are passed after ``--``
with ``--literal-pathspecs``, so a file named ``*`` or ``:(top)`` is never a
pattern. A caller that means a glob passes ``glob=True``.

Each query raises :class:`~kernel.git.runner.GitCommandError` when git fails;
none returns an empty result on failure. The raw-bytes parsers are separate
pure functions so they can be tested against captured git output.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import kernel.paths as _kernel_paths
from kernel.git.paths import GitPath
from kernel.git.runner import GitCommandError, decode_path, run_git

__all__ = [
    "LOCAL_REFS_PREFIX",
    "REMOTE_REFS_PREFIX",
    "IndexEntry",
    "MergeTreeResult",
    "NameStatusEntry",
    "NumstatEntry",
    "StatusEntry",
    "TreeEntry",
    "blob_at",
    "changed_entries",
    "changed_paths",
    "commit_paths",
    "ignored_entries",
    "index_entries",
    "is_tracked",
    "log_paths",
    "commit_tree",
    "merge_tree",
    "numstat_entries",
    "ref_exists",
    "ref_names",
    "parse_config_entries_z",
    "remerge_paths",
    "status_entries",
    "tracked_paths",
    "tree_entries",
    "tree_entry",
    "tree_paths",
]

_NUL: bytes = b"\0"
_UNTRACKED_MODES: frozenset[str] = frozenset({"no", "normal", "all"})
# ``--numstat`` prints ``-`` instead of line counts for a binary file.
_BINARY_COUNT: str = "-"
# Porcelain v1 unmerged codes (git-status(1), "Short Format").
_CONFLICT_CODES: frozenset[str] = frozenset({"DD", "AU", "UD", "UA", "DU", "AA", "UU"})
# The status code of an ignored path.
_IGNORED_XY: str = "!!"
# Status letters whose record is followed by a second (source) path.
_TWO_PATH_LETTERS: frozenset[str] = frozenset({"R", "C"})
# Keep diff/log/show paths repository-relative even under a user's
# ``diff.relative=true`` (git >= 2.28); ``--no-relative`` is newer than the
# git 2.25 floor, and an unknown ``-c`` key is ignored by older git.
_REPO_RELATIVE_DIFF: tuple[str, ...] = ("-c", "diff.relative=false")
#: ``git show`` / ``git log`` options that keep a name listing free of user display config: no signature
#: check (``log.showSignature`` prints it before the listing), no colour, no external diff.
_PLAIN_LISTING: tuple[str, ...] = ("--no-show-signature", "--no-color", "--no-ext-diff")
# ``git ls-files --error-unmatch`` exit code for "path is not tracked".
_NOT_TRACKED_EXIT: int = 1

Env = Mapping[str, str] | None


def _printable(path: GitPath) -> str:
    """*path* as safe display text: undecodable bytes as ``\\xNN``, control characters escaped, ``é`` kept."""
    raw = str(path).encode("utf-8", "surrogateescape")
    text = raw.decode("utf-8", "backslashreplace")
    return "".join(char.encode("unicode_escape").decode("ascii") if unicodedata.category(char) == "Cc" else char for char in text)


@dataclass(frozen=True)
class StatusEntry:
    """One ``git status --porcelain=v1 -z`` record."""

    xy: str
    path: GitPath
    orig_path: GitPath | None = None
    is_directory: bool = False

    @property
    def index(self) -> str:
        """Staged status letter (``X``)."""
        return self.xy[0]

    @property
    def worktree(self) -> str:
        """Unstaged status letter (``Y``)."""
        return self.xy[1]

    @property
    def is_untracked(self) -> bool:
        return self.xy == "??"

    @property
    def is_ignored(self) -> bool:
        return self.xy == _IGNORED_XY

    @property
    def is_conflicted(self) -> bool:
        return self.xy in _CONFLICT_CODES

    def display(self) -> str:
        """Human-readable ``XY path`` (``XY orig -> path`` for a rename), safe to print. Never parse it back."""
        shown = f"{_printable(self.path)}/" if self.is_directory else _printable(self.path)
        if self.orig_path is not None:
            return f"{self.xy} {_printable(self.orig_path)} -> {shown}"
        return f"{self.xy} {shown}"


@dataclass(frozen=True)
class NameStatusEntry:
    """One ``git diff --name-status -z`` record (``status`` like ``M``, ``A``, ``R100``)."""

    status: str
    path: GitPath
    orig_path: GitPath | None = None


@dataclass(frozen=True)
class IndexEntry:
    """One ``git ls-files --stage -z`` record."""

    mode: str
    oid: str
    stage: int
    path: GitPath
    tag: str | None = None
    """``ls-files -v`` tag (``H`` tracked, ``S`` skip-worktree, lowercase = assume-unchanged); ``None`` unless asked for."""


@dataclass(frozen=True)
class NumstatEntry:
    """One ``git diff --numstat -z`` record; counts are ``None`` for a binary file."""

    added: int | None
    deleted: int | None
    path: GitPath


@dataclass(frozen=True)
class TreeEntry:
    """One ``git ls-tree -z`` record (``type`` is ``blob``, ``tree`` or ``commit``)."""

    mode: str
    type: str
    oid: str
    path: GitPath


@dataclass(frozen=True)
class MergeTreeResult:
    """``git merge-tree --write-tree``: the merged ``tree`` and the paths that conflicted (empty for a clean merge).

    A conflicted path's entry in ``tree`` holds conflict markers, or one side's version where git
    cannot write markers (a binary file, a modify/delete), so a caller must read ``conflicted``
    rather than infer conflicts from a tree diff.
    """

    tree: str
    conflicted: tuple[GitPath, ...]


# ---------------------------------------------------------------------------
# Raw -z parsers (pure)
# ---------------------------------------------------------------------------


def _records(raw: bytes) -> Iterator[bytes]:
    """Yield NUL-terminated records, dropping the empty tail."""
    for record in raw.split(_NUL):
        if record:
            yield record


def _next_record(records: Iterator[bytes], after: bytes) -> bytes:
    """The record that must follow *after* (a rename/copy source); truncated output is an error."""
    try:
        return next(records)
    except StopIteration:
        raise ValueError(f"git output ended after {after!r}; expected a second path record") from None


def _path(record: bytes) -> tuple[GitPath, bool]:
    """Decode a path record; report whether git marked it as a directory."""
    text = decode_path(record)
    return GitPath.parse(text), text.endswith("/")


def parse_status_z(raw: bytes) -> tuple[StatusEntry, ...]:
    """Parse ``status --porcelain=v1 -z``: ``XY path\\0``, renames ``XY new\\0orig\\0``."""
    entries: list[StatusEntry] = []
    records = _records(raw)
    for record in records:
        xy = record[:2].decode("ascii")
        path, is_directory = _path(record[3:])
        orig: GitPath | None = None
        if _TWO_PATH_LETTERS & set(xy):
            orig = _path(_next_record(records, record))[0]
        entries.append(StatusEntry(xy=xy, path=path, orig_path=orig, is_directory=is_directory))
    return tuple(entries)


def parse_name_status_z(raw: bytes) -> tuple[NameStatusEntry, ...]:
    """Parse ``diff --name-status -z``: ``S\\0path\\0``, renames/copies ``R100\\0old\\0new\\0``."""
    entries: list[NameStatusEntry] = []
    records = _records(raw)
    for record in records:
        status = record.decode("ascii")
        first = _path(_next_record(records, record))[0]
        if status[:1] in _TWO_PATH_LETTERS:
            entries.append(NameStatusEntry(status=status, path=_path(_next_record(records, record))[0], orig_path=first))
        else:
            entries.append(NameStatusEntry(status=status, path=first))
    return tuple(entries)


def parse_config_entries_z(raw: str) -> tuple[tuple[str, str | None], ...]:
    """Parse ``git config -z --get-regexp`` / ``--list -z``: ``key\\nvalue\\0``, or ``key\\0`` for a key without ``=``.

    A key without ``=`` (git's implicit boolean true) has the value ``None``. NUL ends every entry,
    so a value that spans lines can never be read as another key. Entries keep git's order.
    """
    entries: list[tuple[str, str | None]] = []
    for record in raw.split("\0"):
        if not record:
            continue
        key, separator, value = record.partition("\n")
        entries.append((key, value if separator else None))
    return tuple(entries)


def parse_paths_z(raw: bytes) -> tuple[GitPath, ...]:
    """Parse a plain ``-z`` path list, in git's order."""
    return tuple(_path(record)[0] for record in _records(raw))


def parse_index_z(raw: bytes, *, tags: bool = False) -> tuple[IndexEntry, ...]:
    """Parse ``ls-files [-v] --stage -z``: ``[tag SP] mode SP oid SP stage TAB path\\0``."""
    entries: list[IndexEntry] = []
    for record in _records(raw):
        meta, _, path = record.partition(b"\t")
        fields = meta.decode("ascii").split(" ")
        tag = fields.pop(0) if tags else None
        mode, oid, stage = fields
        entries.append(IndexEntry(mode=mode, oid=oid, stage=int(stage), path=_path(path)[0], tag=tag))
    return tuple(entries)


def _count(text: str) -> int | None:
    return None if text == _BINARY_COUNT else int(text)


def parse_numstat_z(raw: bytes) -> tuple[NumstatEntry, ...]:
    """Parse ``diff --numstat -z --no-renames``: ``added TAB deleted TAB path\\0``."""
    entries: list[NumstatEntry] = []
    for record in _records(raw):
        added, deleted, path = record.split(b"\t", 2)
        entries.append(NumstatEntry(added=_count(added.decode("ascii")), deleted=_count(deleted.decode("ascii")), path=_path(path)[0]))
    return tuple(entries)


def parse_merge_tree_z(raw: bytes) -> MergeTreeResult:
    """Parse ``merge-tree --write-tree --name-only --no-messages -z``: ``tree-oid\\0`` then one ``path\\0`` per conflicted path."""
    tree, _, rest = raw.partition(_NUL)
    conflicted = tuple(dict.fromkeys(parse_paths_z(rest)))  # a path conflicted at several stages is named once
    return MergeTreeResult(tree=tree.decode("ascii").strip(), conflicted=conflicted)


def parse_tree_z(raw: bytes) -> tuple[TreeEntry, ...]:
    """Parse ``ls-tree -z``: ``mode SP type SP oid TAB path\\0``."""
    entries: list[TreeEntry] = []
    for record in _records(raw):
        meta, _, path = record.partition(b"\t")
        mode, kind, oid = meta.decode("ascii").split(" ")
        entries.append(TreeEntry(mode=mode, type=kind, oid=oid, path=_path(path)[0]))
    return tuple(entries)


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------


def _git(
    cwd: Path,
    args: Sequence[str],
    pathspecs: Sequence[str],
    *,
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> bytes:
    """Run a listing; literal pathspecs unless *glob*.

    ``--`` always ends the revisions, so a file named like a branch is never
    read as one (git would otherwise fail with "ambiguous argument").
    """
    prefix = ("--literal-pathspecs",) if pathspecs and not glob else ()
    return run_git(cwd, *prefix, *args, "--", *pathspecs, env=env, timeout=timeout).stdout


def status_entries(
    cwd: Path,
    *,
    pathspecs: Sequence[str] = (),
    untracked: str | None = "normal",
    ignored: bool = False,
    optional_locks: bool = True,
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[StatusEntry, ...]:
    """What is staged, modified, untracked (and optionally ignored) in the checkout at *cwd*.

    Args:
        untracked: ``"no"``, ``"normal"`` (a new directory is one collapsed
            ``?? dir/`` entry), ``"all"`` (every untracked file), or ``None``
            to pass no flag so the repository's ``status.showUntrackedFiles``
            decides.
        ignored: Include ignored entries (``!!``). With ``untracked`` other
            than ``"all"`` a wholly ignored directory is reported collapsed as
            ``!! dir/``; with ``"all"`` each ignored file is listed, and only
            content git does not descend into (a nested repository) stays a
            ``!! dir/`` entry.
        optional_locks: ``False`` passes ``--no-optional-locks`` so a
            read-only probe never refreshes (writes) the index.
    """
    if untracked is not None and untracked not in _UNTRACKED_MODES:
        raise ValueError(f"untracked must be None or one of {sorted(_UNTRACKED_MODES)}, got {untracked!r}")
    args = [] if optional_locks else ["--no-optional-locks"]
    args += ["status", "--porcelain=v1", "-z"]
    if untracked is not None:
        args.append(f"--untracked-files={untracked}")
    if ignored:
        args.append("--ignored")
    return parse_status_z(_git(cwd, args, pathspecs, glob=glob, env=env, timeout=timeout))


def tree_paths(
    cwd: Path,
    ref: str,
    *,
    pathspecs: Sequence[str] = (),
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> frozenset[GitPath]:
    """Every file path tracked in *ref*'s tree (recursive)."""
    raw = _git(cwd, ["ls-tree", "--full-tree", "-r", "--name-only", "-z", ref], pathspecs, glob=glob, env=env, timeout=timeout)
    return frozenset(parse_paths_z(raw))


def _tree_spelling(path: str) -> str:
    """*path* as git names a tree entry: ``/``-separated (#7849).

    On Windows a caller may pass the native ``\\`` spelling (``str(Path)``), which git
    accepts as a pathspec but never reports for a tree entry, so the exact match below
    would read an existing entry as absent. On POSIX ``\\`` is a filename character and
    is kept. The OS check goes through the module attribute so tests can patch it.
    The cost: on Windows a literal ``\\`` in a POSIX-authored filename cannot be named
    here, a file Windows cannot check out anyway.
    """
    return path.replace("\\", "/") if _kernel_paths.is_windows() else path


def tree_entry(cwd: Path, ref: str, path: str, *, env: Env = None, timeout: float | None = None) -> TreeEntry | None:
    """The entry for exactly *path* in *ref*'s tree, or ``None`` when *ref* has no such path.

    On Windows a native ``\\``-separated *path* names the same entry as ``/``.
    """
    wanted = GitPath.parse(_tree_spelling(path))
    entries = parse_tree_z(_git(cwd, ["ls-tree", "--full-tree", "-z", ref], (str(wanted),), env=env, timeout=timeout))
    return next((entry for entry in entries if entry.path == wanted), None)


def subtree_entries(cwd: Path, ref: str, prefix: str, *, env: Env = None, timeout: float | None = None) -> tuple[TreeEntry, ...]:
    """Every entry (blobs and the trees on the way) at or under *prefix* in *ref*'s tree, in one ``ls-tree -r -t`` call.

    *prefix* is a literal path relative to the checkout root; a *ref* without it yields ``()``.
    """
    return parse_tree_z(_git(cwd, ["ls-tree", "--full-tree", "-r", "-t", "-z", ref], (prefix,), env=env, timeout=timeout))


def blob_at(cwd: Path, ref: str, path: str, *, env: Env = None, timeout: float | None = None) -> bytes | None:
    """Bytes of ``<ref>:<path>``, or ``None`` when *ref* is readable and does not track *path*.

    *path* is relative to the checkout root (``ls-tree --full-tree``), like :func:`tree_entry`.

    Raises:
        GitCommandError: *ref* or the blob could not be read (also a timeout or a git that did not start).
    """
    entry = tree_entry(cwd, ref, path, env=env, timeout=timeout)
    if entry is None:
        return None
    # Read the blob the listing named, so both reads answer for the same commit.
    return run_git(cwd, "cat-file", "blob", entry.oid, env=env, timeout=timeout).stdout


def tree_entries(
    cwd: Path,
    ref: str,
    *,
    pathspecs: Sequence[str],
    env: Env = None,
    timeout: float | None = None,
) -> tuple[TreeEntry, ...]:
    """The entries of *ref*'s tree matching the literal *pathspecs*, in one ``ls-tree`` call.

    A pathspec *ref* has no entry for is simply absent from the result.
    """
    return parse_tree_z(_git(cwd, ["ls-tree", "--full-tree", "-z", ref], pathspecs, env=env, timeout=timeout))


def _rename_flag(*, renames: bool, copies: bool) -> str:
    """``-C`` (copies and renames), ``-M`` (renames) or ``--no-renames``."""
    if copies:
        return "-C"
    return "-M" if renames else "--no-renames"


def _diff_args(flag: str, revs: Sequence[str], *, cached: bool, renames: bool, diff_filter: str | None, copies: bool = False) -> list[str]:
    args = [*_REPO_RELATIVE_DIFF, "diff", flag, "-z", _rename_flag(renames=renames, copies=copies)]
    if cached:
        args.append("--cached")
    if diff_filter is not None:
        args.append(f"--diff-filter={diff_filter}")
    return [*args, *revs]


def changed_paths(
    cwd: Path,
    *revs: str,
    cached: bool = False,
    renames: bool = False,
    diff_filter: str | None = None,
    pathspecs: Sequence[str] = (),
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[GitPath, ...]:
    """Paths that differ between *revs* / the index / the worktree (``git diff`` semantics), in git's order.

    With *renames* git detects renames and lists only the new path of each;
    without it a rename is a delete plus an add, so both paths are listed.
    """
    args = _diff_args("--name-only", revs, cached=cached, renames=renames, diff_filter=diff_filter)
    return parse_paths_z(_git(cwd, args, pathspecs, glob=glob, env=env, timeout=timeout))


def changed_entries(
    cwd: Path,
    *revs: str,
    cached: bool = False,
    renames: bool = False,
    copies: bool = False,
    diff_filter: str | None = None,
    pathspecs: Sequence[str] = (),
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[NameStatusEntry, ...]:
    """Like :func:`changed_paths`, with each path's status (and source path when *renames* or *copies*).

    *copies* (``-C``) detects copies as well as renames: a ``C<score>`` entry names the copied
    path and its source, which this commit also modified (git's default copy detection).
    """
    args = _diff_args("--name-status", revs, cached=cached, renames=renames, diff_filter=diff_filter, copies=copies)
    return parse_name_status_z(_git(cwd, args, pathspecs, glob=glob, env=env, timeout=timeout))


def numstat_entries(
    cwd: Path,
    *revs: str,
    cached: bool = False,
    pathspecs: Sequence[str] = (),
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[NumstatEntry, ...]:
    """Added/deleted line counts per changed path (renames split into delete + add)."""
    args = _diff_args("--numstat", revs, cached=cached, renames=False, diff_filter=None)
    return parse_numstat_z(_git(cwd, args, pathspecs, glob=glob, env=env, timeout=timeout))


def commit_paths(
    cwd: Path,
    commit: str,
    *,
    first_parent: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[GitPath, ...]:
    """Paths *commit* changed (renames split into delete + add).

    A merge commit lists nothing by default (git shows a combined diff); pass
    *first_parent* to list what the merge brought in relative to its first parent.
    """
    args = [*_REPO_RELATIVE_DIFF, "show", *_PLAIN_LISTING, "--name-only", "--format=", "-z", "--no-renames"]
    if first_parent:
        args += ["--first-parent", "-m"]
    return parse_paths_z(_git(cwd, [*args, commit], (), env=env, timeout=timeout))


def merge_tree(cwd: Path, ours: str, theirs: str, *, env: Env = None, timeout: float | None = None) -> MergeTreeResult:
    """Merge *theirs* into *ours* in memory (``git merge-tree --write-tree``, git >= 2.38); nothing is checked out or committed.

    Exit 0 (clean) and exit 1 (conflicts) both return a result.

    Raises:
        GitCommandError: any other exit (an unreadable ref, a git older than 2.38), a timeout, or a git that did not start.
    """
    args = ("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", ours, theirs)
    result = run_git(cwd, *args, env=env, timeout=timeout, check=False)
    if result.returncode not in (0, 1):
        raise GitCommandError(argv=args, cwd=cwd, returncode=result.returncode, stderr=result.stderr.decode("utf-8", "replace"))
    return parse_merge_tree_z(result.stdout)


def commit_tree(cwd: Path, tree: str, parents: Sequence[str], *, message: str, env: Env = None, timeout: float | None = None) -> str:
    """Write a dangling commit of *tree* with *parents* (``git commit-tree``) and return its id.

    It writes objects: the commit lands in the object store only, no ref names it, so
    ``git gc`` prunes it. A fixed author and committer identity (and no signing) keeps
    it independent of the user's git config. Its id varies with the clock.

    Raises:
        GitCommandError: git refused (an unreadable tree or parent), timed out, or did not start.
    """
    config = ("-c", "user.name=spec-kitty", "-c", "user.email=spec-kitty@localhost", "-c", "commit.gpgsign=false")
    parent_args = [arg for parent in parents for arg in ("-p", parent)]
    result = run_git(cwd, *config, "commit-tree", tree, *parent_args, "-m", message, env=env, timeout=timeout)
    return result.stdout.decode("utf-8", "replace").strip()


def remerge_paths(cwd: Path, commit: str, *, env: Env = None, timeout: float | None = None) -> tuple[GitPath, ...]:
    """Paths where merge *commit* differs from git's automatic re-merge of its parents.

    ``git show --remerge-diff`` (git >= 2.36): a conflict resolution, or an edit
    folded into the merge. Empty for a clean merge.
    """
    args = [*_REPO_RELATIVE_DIFF, "show", *_PLAIN_LISTING, "--remerge-diff", "--name-only", "--format=", "-z", "--no-renames", commit]
    return parse_paths_z(_git(cwd, args, (), env=env, timeout=timeout))


def log_paths(
    cwd: Path,
    rev_range: str,
    *,
    pathspecs: Sequence[str] = (),
    glob: bool = False,
    remerge_merges: bool = False,
    first_parent: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[GitPath, ...]:
    """Every path touched by a commit in *rev_range* (renames split), first-seen order, no duplicates.

    With *remerge_merges* a two-parent merge contributes only what its own resolution
    introduced (``--diff-merges=remerge``: its diff against git's automatic re-merge);
    without it a merge lists nothing (git's default for ``log``). git skips an octopus
    merge (3 or more parents) under ``remerge``, so with *remerge_merges* each octopus
    merge contributes its full diff against its first parent instead: a superset of its
    own changes, never an under-count. With *first_parent* only the first-parent chain of
    *rev_range* is walked, so the commits a merge brought in are not listed (#7726).
    """
    merges = ["--diff-merges=remerge"] if remerge_merges else []
    walk = ["--first-parent"] if first_parent else []
    base = [*_REPO_RELATIVE_DIFF, "log", *_PLAIN_LISTING, "-z", "--name-only", "--format=", "--no-renames", *walk]
    raw = _git(cwd, [*base, *merges, rev_range], pathspecs, glob=glob, env=env, timeout=timeout)
    if remerge_merges:
        octopus = ["--min-parents=3", "--diff-merges=first-parent"]
        raw += _git(cwd, [*base, *octopus, rev_range], pathspecs, glob=glob, env=env, timeout=timeout)
    return tuple(dict.fromkeys(parse_paths_z(raw)))


def tracked_paths(
    cwd: Path,
    *,
    pathspecs: Sequence[str] = (),
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[GitPath, ...]:
    """Paths tracked in the index (under *cwd* when it is a subdirectory, as ``git ls-files`` scopes)."""
    return parse_paths_z(_git(cwd, ["ls-files", "--full-name", "-z"], pathspecs, glob=glob, env=env, timeout=timeout))


def untracked_paths(
    cwd: Path,
    *,
    exclude_from: Path,
    pathspecs: Sequence[str] = (),
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[GitPath, ...]:
    """Untracked paths (repository-root relative) that the patterns in *exclude_from* alone leave visible.

    ``ls-files --others --exclude-from=<file>`` reads no ``.gitignore`` and no
    ``info/exclude`` beyond *exclude_from*, so a caller can ask what one ignore
    file hides by itself.
    """
    args = ["ls-files", "--others", "--full-name", "-z", f"--exclude-from={exclude_from}"]
    return parse_paths_z(_git(cwd, args, pathspecs, glob=glob, env=env, timeout=timeout))


def index_entries(
    cwd: Path,
    *,
    pathspecs: Sequence[str] = (),
    tags: bool = False,
    glob: bool = False,
    env: Env = None,
    timeout: float | None = None,
) -> tuple[IndexEntry, ...]:
    """Index records (mode, object id, stage, path; plus the ``ls-files -v`` tag when *tags*)."""
    args = ["ls-files", "--full-name", "-v", "--stage", "-z"] if tags else ["ls-files", "--full-name", "--stage", "-z"]
    return parse_index_z(_git(cwd, args, pathspecs, glob=glob, env=env, timeout=timeout), tags=tags)


def ignored_entries(cwd: Path, *, env: Env = None, timeout: float | None = None) -> tuple[StatusEntry, ...]:
    """Ignored, untracked paths under *cwd*, each wholly ignored directory collapsed to one ``!!`` entry.

    Each entry reads like a ``status --ignored`` one (``xy == "!!"``,
    ``is_directory`` for a collapsed directory), but the listing comes from
    ``ls-files --others --ignored --exclude-standard --directory``: ``status``
    leaves out an ignored directory whose only content is a nested ``.git``.
    """
    args = ["ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"]
    entries: list[StatusEntry] = []
    for record in _records(_git(cwd, args, (), env=env, timeout=timeout)):
        path, is_directory = _path(record)
        entries.append(StatusEntry(xy=_IGNORED_XY, path=path, is_directory=is_directory))
    return tuple(entries)


def is_tracked(cwd: Path, path: str, *, env: Env = None, timeout: float | None = None) -> bool:
    """Whether *path* is tracked in the index (a directory counts when a file under it is).

    Raises:
        GitCommandError: git failed for a reason other than "not tracked".
    """
    args = ("--literal-pathspecs", "ls-files", "--error-unmatch", "--", path)
    result = run_git(cwd, *args, env=env, timeout=timeout, check=False)
    if result.returncode not in (0, _NOT_TRACKED_EXIT):
        raise GitCommandError(argv=args, cwd=cwd, returncode=result.returncode, stderr=result.stderr.decode("utf-8", "replace"))
    return result.returncode == 0


#: The namespace of local branches, and of remote-tracking refs (a remote name may contain ``/``).
LOCAL_REFS_PREFIX: str = "refs/heads/"
REMOTE_REFS_PREFIX: str = "refs/remotes/"
_REF_MISSING_EXIT: int = 1


def ref_exists(cwd: Path, ref: str, *, env: Env = None, timeout: float | None = None) -> bool:
    """Whether the fully-qualified *ref* resolves to an object (``rev-parse --verify --quiet``).

    Raises:
        GitCommandError: git failed for a reason other than "no such ref" (not a repository,
            a timeout, a git that did not start), so a failed probe never reads as a missing ref.
    """
    args = ("rev-parse", "--verify", "--quiet", "--end-of-options", ref)
    result = run_git(cwd, *args, env=env, timeout=timeout, check=False)
    if result.returncode not in (0, _REF_MISSING_EXIT):
        raise GitCommandError(argv=args, cwd=cwd, returncode=result.returncode, stderr=result.stderr.decode("utf-8", "replace"))
    return result.returncode == 0


def ref_names(cwd: Path, *patterns: str, env: Env = None, timeout: float | None = None) -> tuple[str, ...]:
    """Full ref names matching *patterns* (``for-each-ref``; a pattern ending in ``/`` is a prefix).

    Raises:
        GitCommandError: git failed; an empty tuple always means "no such refs".
    """
    listed = run_git(cwd, "for-each-ref", "--format=%(refname)", *patterns, env=env, timeout=timeout).stdout
    return tuple(decode_path(line) for line in listed.splitlines() if line)
