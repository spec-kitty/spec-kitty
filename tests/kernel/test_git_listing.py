"""Fast unit tests for :mod:`kernel.git.listing`.

The parser fixtures below are bytes captured from real git 2.43 (``core.quotePath
= true``) on a repository holding ``a b/f``, ``é/g``, a file literally named
``p -> q`` renamed to ``r s``, an untracked file named ``?? odd``, a new
directory, an ignored ``.venv/`` and an ignored ``src/store/local.txt``. They
are not hand-written: rename record order differs between ``status`` (new
first) and ``diff --name-status`` (old first), and only real output pins that.
Query tests mock :func:`kernel.git.listing.run_git` to pin the argv; the
real-git round trip lives in ``tests/git/test_kernel_git_real.py``.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from kernel.git import listing
from kernel.git.listing import (
    IndexEntry,
    NameStatusEntry,
    NumstatEntry,
    StatusEntry,
    TreeEntry,
    parse_index_z,
    parse_name_status_z,
    parse_numstat_z,
    parse_paths_z,
    parse_status_z,
    parse_tree_z,
)
from kernel.git.paths import GitPath
from kernel.git.runner import GitCommandError, GitResult

pytestmark = pytest.mark.fast

P = GitPath.parse

STATUS_IGNORED = b" M a b/f\x00R  r s\x00p -> q\x00?? ?? odd\x00?? newdir/\x00!! .venv/\x00!! src/store/local.txt\x00"
STATUS_ALL = b" M a b/f\x00R  r s\x00p -> q\x00?? ?? odd\x00?? newdir/n\x00"
LS_TREE = b".gitignore\x00a b/f\x00p -> q\x00src/store/default.txt\x00\xc3\xa9/g\x00"
NAME_STATUS_RENAMES = b"R100\x00p -> q\x00r s\x00"
NAME_STATUS_NO_RENAMES = b"D\x00p -> q\x00A\x00r s\x00"
STAGE = (
    b"100644 23e023c63f96eaf89ce256bca8eeac4c6b323161 0\t.gitignore\x00"
    b"100644 587be6b4c3f93f93c489c0111bba5596147a26cb 0\ta b/f\x00"
    b"100644 975fbec8256d3e8a3797e7a3611380f27c49f4ac 0\t\xc3\xa9/g\x00"
)


def test_parse_status_with_renames_ignored_and_collapsed_directories() -> None:
    entries = parse_status_z(STATUS_IGNORED)
    assert entries == (
        StatusEntry(xy=" M", path=P("a b/f")),
        StatusEntry(xy="R ", path=P("r s"), orig_path=P("p -> q")),
        StatusEntry(xy="??", path=P("?? odd")),
        StatusEntry(xy="??", path=P("newdir"), is_directory=True),
        StatusEntry(xy="!!", path=P(".venv"), is_directory=True),
        StatusEntry(xy="!!", path=P("src/store/local.txt")),
    )
    rename = entries[1]
    assert (rename.index, rename.worktree) == ("R", " ")
    assert entries[2].is_untracked and not entries[2].is_ignored
    assert entries[4].is_ignored


def test_parse_status_untracked_all_lists_files() -> None:
    assert parse_status_z(STATUS_ALL)[-1] == StatusEntry(xy="??", path=P("newdir/n"))


def test_truncated_rename_record_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="second path record"):
        parse_status_z(b"R  r s\x00")
    with pytest.raises(ValueError, match="second path record"):
        parse_name_status_z(b"R100\x00p -> q\x00")


def test_parse_status_empty() -> None:
    assert parse_status_z(b"") == ()


def test_parse_status_non_utf8_is_lossless() -> None:
    (entry,) = parse_status_z(b"?? bad\xff\x00")
    assert str(entry.path).encode("utf-8", "surrogateescape") == b"bad\xff"


@pytest.mark.parametrize("xy", ["UU", "AA", "DD", "AU", "UA", "DU", "UD"])
def test_conflict_codes(xy: str) -> None:
    assert StatusEntry(xy=xy, path=P("f")).is_conflicted
    assert not StatusEntry(xy="M ", path=P("f")).is_conflicted


def test_display_is_for_humans() -> None:
    assert StatusEntry(xy="!!", path=P(".venv"), is_directory=True).display() == "!! .venv/"
    assert StatusEntry(xy="R ", path=P("r s"), orig_path=P("p -> q")).display() == "R  p -> q -> r s"
    assert StatusEntry(xy="??", path=P("src/local data/notes.txt")).display() == "?? src/local data/notes.txt"


def test_display_keeps_ordinary_non_ascii() -> None:
    assert StatusEntry(xy="??", path=P("src/café.txt")).display() == "?? src/café.txt"


def test_display_escapes_undecodable_bytes() -> None:
    [entry] = parse_status_z(b"?? src/bad\xff.txt\0")
    # Would pass wrongly if the surrogate escape leaked into the message as a lone surrogate.
    assert entry.display() == "?? src/bad\\xff.txt"
    entry.display().encode("utf-8")


def test_display_escapes_control_characters() -> None:
    entry = StatusEntry(xy="??", path=P("a\nb\x1b[31m"), orig_path=P("o\tp"))
    # Would pass wrongly if a raw newline or ESC reached the terminal.
    assert entry.display() == "?? o\\tp -> a\\nb\\x1b[31m"


def test_parse_paths_keeps_spaces_non_ascii_and_arrows() -> None:
    assert parse_paths_z(LS_TREE) == (P(".gitignore"), P("a b/f"), P("p -> q"), P("src/store/default.txt"), P("é/g"))


def test_parse_name_status_rename_order_is_old_then_new() -> None:
    assert parse_name_status_z(NAME_STATUS_RENAMES) == (NameStatusEntry(status="R100", path=P("r s"), orig_path=P("p -> q")),)
    assert parse_name_status_z(NAME_STATUS_NO_RENAMES) == (
        NameStatusEntry(status="D", path=P("p -> q")),
        NameStatusEntry(status="A", path=P("r s")),
    )


def test_parse_index() -> None:
    entries = parse_index_z(STAGE)
    assert entries[1] == IndexEntry(mode="100644", oid="587be6b4c3f93f93c489c0111bba5596147a26cb", stage=0, path=P("a b/f"))
    assert entries[2].path == P("é/g")


def test_parse_index_with_tags() -> None:
    raw = b"S 100644 587be6b4c3f93f93c489c0111bba5596147a26cb 0\ta b/f\x00"
    (entry,) = parse_index_z(raw, tags=True)
    assert (entry.tag, entry.mode, entry.path) == ("S", "100644", P("a b/f"))
    assert parse_index_z(STAGE)[0].tag is None


def test_parse_numstat_counts_and_binary() -> None:
    assert parse_numstat_z(b"3\t1\ta b/f\x00-\t-\tlogo.png\x00") == (
        NumstatEntry(added=3, deleted=1, path=P("a b/f")),
        NumstatEntry(added=None, deleted=None, path=P("logo.png")),
    )


def test_parse_tree_entries() -> None:
    raw = b"040000 tree 1f2e3d4c5b6a79881f2e3d4c5b6a79881f2e3d4c\ta b\x00"
    assert parse_tree_z(raw) == (TreeEntry(mode="040000", type="tree", oid="1f2e3d4c5b6a79881f2e3d4c5b6a79881f2e3d4c", path=P("a b")),)


# ---------------------------------------------------------------------------
# Query argv (run_git mocked)
# ---------------------------------------------------------------------------


def _stub(stdout: bytes = b"") -> AbstractContextManager[MagicMock]:
    return patch.object(listing, "run_git", return_value=GitResult(returncode=0, stdout=stdout, stderr=b""))


def _argv(run: MagicMock) -> tuple[str, ...]:
    return tuple(run.call_args.args[1:])


def test_status_entries_argv_and_env(tmp_path: Path) -> None:
    with _stub(STATUS_IGNORED) as run:
        entries = listing.status_entries(tmp_path, ignored=True, env={"E": "1"})
    assert _argv(run) == ("status", "--porcelain=v1", "-z", "--untracked-files=normal", "--ignored", "--")
    assert run.call_args.kwargs["env"] == {"E": "1"}
    assert len(entries) == 6


def test_status_entries_literal_pathspecs_and_no_optional_locks(tmp_path: Path) -> None:
    with _stub() as run:
        listing.status_entries(tmp_path, pathspecs=("a b", "*"), untracked="all", optional_locks=False)
    assert _argv(run) == (
        "--literal-pathspecs",
        "--no-optional-locks",
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--",
        "a b",
        "*",
    )


def test_status_entries_glob_pathspecs(tmp_path: Path) -> None:
    with _stub() as run:
        listing.status_entries(tmp_path, pathspecs=("*.py",), glob=True)
    assert _argv(run)[0] == "status"
    assert _argv(run)[-2:] == ("--", "*.py")


def test_status_entries_rejects_unknown_untracked_mode(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="untracked"):
        listing.status_entries(tmp_path, untracked="yes")


def test_tree_paths(tmp_path: Path) -> None:
    with _stub(LS_TREE) as run:
        paths = listing.tree_paths(tmp_path, "HEAD", pathspecs=("src",))
    assert _argv(run) == ("--literal-pathspecs", "ls-tree", "--full-tree", "-r", "--name-only", "-z", "HEAD", "--", "src")
    assert P("a b/f") in paths and isinstance(paths, frozenset)


def test_untracked_paths_reads_only_the_given_exclude_file(tmp_path: Path) -> None:
    exclude = tmp_path / "exclude"
    with _stub(b"svc/.codex/config.toml\x00") as run:
        paths = listing.untracked_paths(tmp_path, exclude_from=exclude, pathspecs=("svc/.codex/",))
    assert _argv(run) == ("--literal-pathspecs", "ls-files", "--others", "--full-name", "-z", f"--exclude-from={exclude}", "--", "svc/.codex/")
    assert paths == (P("svc/.codex/config.toml"),)


def test_changed_paths(tmp_path: Path) -> None:
    with _stub(b"a b/f\x00") as run:
        assert listing.changed_paths(tmp_path, "A", "B", cached=True, diff_filter="U") == (P("a b/f"),)
    assert _argv(run) == ("-c", "diff.relative=false", "diff", "--name-only", "-z", "--no-renames", "--cached", "--diff-filter=U", "A", "B", "--")


def test_changed_entries_with_renames(tmp_path: Path) -> None:
    with _stub(NAME_STATUS_RENAMES) as run:
        (entry,) = listing.changed_entries(tmp_path, "HEAD", renames=True)
    assert _argv(run) == ("-c", "diff.relative=false", "diff", "--name-status", "-z", "-M", "HEAD", "--")
    assert entry.orig_path == P("p -> q")


def test_changed_entries_with_copies(tmp_path: Path) -> None:
    """``copies`` detects copies as well as renames (``-C``); a copy entry names its source."""
    with _stub(b"C090\x00src.py\x00copy.py\x00") as run:
        (entry,) = listing.changed_entries(tmp_path, "A", "B", copies=True)
    assert _argv(run) == ("-c", "diff.relative=false", "diff", "--name-status", "-z", "-C", "A", "B", "--")
    assert (entry.status, entry.orig_path, entry.path) == ("C090", P("src.py"), P("copy.py"))


def test_commit_paths(tmp_path: Path) -> None:
    with _stub(b"x\x00") as run:
        assert listing.commit_paths(tmp_path, "abc") == (P("x"),)
    assert _argv(run) == (
        "-c",
        "diff.relative=false",
        "show",
        "--no-show-signature",
        "--no-color",
        "--no-ext-diff",
        "--name-only",
        "--format=",
        "-z",
        "--no-renames",
        "abc",
        "--",
    )


def test_log_paths_dedups_in_first_seen_order(tmp_path: Path) -> None:
    with _stub(b"b\x00a\x00\x00b\x00") as run:
        assert listing.log_paths(tmp_path, "main..HEAD") == (P("b"), P("a"))
    assert _argv(run) == (
        "-c",
        "diff.relative=false",
        "log",
        "--no-show-signature",
        "--no-color",
        "--no-ext-diff",
        "-z",
        "--name-only",
        "--format=",
        "--no-renames",
        "main..HEAD",
        "--",
    )


def test_log_paths_first_parent_walks_only_the_first_parent_chain(tmp_path: Path) -> None:
    """#7726: ``first_parent`` adds ``--first-parent``, so commits a merge brought in are not listed."""
    with _stub(b"a\x00") as run:
        assert listing.log_paths(tmp_path, "main..HEAD", first_parent=True) == (P("a"),)
    assert _argv(run) == (
        "-c",
        "diff.relative=false",
        "log",
        "--no-show-signature",
        "--no-color",
        "--no-ext-diff",
        "-z",
        "--name-only",
        "--format=",
        "--no-renames",
        "--first-parent",
        "main..HEAD",
        "--",
    )


def test_tracked_paths_and_index_entries(tmp_path: Path) -> None:
    with _stub(b"a b/f\x00") as run:
        assert listing.tracked_paths(tmp_path, pathspecs=("a b",)) == (P("a b/f"),)
    assert _argv(run) == ("--literal-pathspecs", "ls-files", "--full-name", "-z", "--", "a b")
    with _stub(STAGE) as run:
        assert len(listing.index_entries(tmp_path)) == 3
    assert _argv(run) == ("ls-files", "--full-name", "--stage", "-z", "--")


@pytest.mark.parametrize(("returncode", "expected"), [(0, True), (1, False)])
def test_is_tracked(tmp_path: Path, returncode: int, expected: bool) -> None:
    with patch.object(listing, "run_git", return_value=GitResult(returncode=returncode, stdout=b"", stderr=b"")) as run:
        assert listing.is_tracked(tmp_path, "a b") is expected
    assert _argv(run) == ("--literal-pathspecs", "ls-files", "--error-unmatch", "--", "a b")
    assert run.call_args.kwargs["check"] is False


def test_is_tracked_raises_on_real_failure(tmp_path: Path) -> None:
    failed = GitResult(returncode=128, stdout=b"", stderr=b"fatal: bad")
    with patch.object(listing, "run_git", return_value=failed), pytest.raises(GitCommandError, match="fatal: bad"):
        listing.is_tracked(tmp_path, "x")


def test_ref_queries_fail_closed_and_list_full_names(tmp_path: Path) -> None:
    for returncode, expected in ((0, True), (1, False)):
        with patch.object(listing, "run_git", return_value=GitResult(returncode=returncode, stdout=b"", stderr=b"")):
            assert listing.ref_exists(tmp_path, "refs/heads/x") is expected
    failed = GitResult(returncode=128, stdout=b"", stderr=b"fatal: not a git repository")
    with patch.object(listing, "run_git", return_value=failed), pytest.raises(GitCommandError, match="not a git repository"):
        listing.ref_exists(tmp_path, "refs/heads/x")
    with patch.object(listing, "run_git", return_value=GitResult(returncode=0, stdout=b"refs/heads/a\nrefs/heads/b/c\n", stderr=b"")) as run:
        assert listing.ref_names(tmp_path, "refs/heads/") == ("refs/heads/a", "refs/heads/b/c")
    assert _argv(run) == ("for-each-ref", "--format=%(refname)", "refs/heads/")


def test_query_failure_propagates(tmp_path: Path) -> None:
    error = GitCommandError(argv=("status",), cwd=tmp_path, returncode=128, stderr="fatal")
    with patch.object(listing, "run_git", side_effect=error), pytest.raises(GitCommandError):
        listing.status_entries(tmp_path)


def test_status_entries_untracked_none_omits_flag(tmp_path: Path) -> None:
    with _stub() as run:
        listing.status_entries(tmp_path, untracked=None)
    assert _argv(run) == ("status", "--porcelain=v1", "-z", "--")


def test_timeout_is_passed_through(tmp_path: Path) -> None:
    with _stub() as run:
        listing.tracked_paths(tmp_path, timeout=2.5)
    assert run.call_args.kwargs["timeout"] == 2.5


def test_changed_paths_with_renames(tmp_path: Path) -> None:
    with _stub() as run:
        listing.changed_paths(tmp_path, "HEAD", renames=True)
    assert _argv(run) == ("-c", "diff.relative=false", "diff", "--name-only", "-z", "-M", "HEAD", "--")


def test_numstat_entries_argv(tmp_path: Path) -> None:
    with _stub(b"1\t0\tx\x00") as run:
        (entry,) = listing.numstat_entries(tmp_path, cached=True)
    assert _argv(run) == ("-c", "diff.relative=false", "diff", "--numstat", "-z", "--no-renames", "--cached", "--")
    assert entry.added == 1


def test_tree_entry_matches_exact_path_only(tmp_path: Path) -> None:
    raw = b"100644 blob 587be6b4c3f93f93c489c0111bba5596147a26cb\tsrc/a\x00"
    with _stub(raw) as run:
        assert listing.tree_entry(tmp_path, "HEAD", "src/a") == TreeEntry(
            mode="100644", type="blob", oid="587be6b4c3f93f93c489c0111bba5596147a26cb", path=P("src/a")
        )
    assert _argv(run) == ("--literal-pathspecs", "ls-tree", "--full-tree", "-z", "HEAD", "--", "src/a")
    with _stub(b"") as run:
        assert listing.tree_entry(tmp_path, "HEAD", "missing") is None
    with _stub(b"") as run:
        listing.tree_entry(tmp_path, "HEAD", "dir/")
    assert _argv(run)[-1] == "dir"


def test_tree_entry_accepts_a_windows_spelled_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#7849: on Windows a caller's native ``\\`` spelling names the same tree entry as ``/``."""
    monkeypatch.setattr("kernel.paths.is_windows", lambda: True)
    raw = b"100644 blob 587be6b4c3f93f93c489c0111bba5596147a26cb\tkitty-specs/m/status.events.jsonl\x00"
    with _stub(raw) as run:
        entry = listing.tree_entry(tmp_path, "HEAD", "kitty-specs\\m\\status.events.jsonl")
    assert entry is not None and entry.path == P("kitty-specs/m/status.events.jsonl")
    assert _argv(run)[-1] == "kitty-specs/m/status.events.jsonl"


def test_blob_at_accepts_a_windows_spelled_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("kernel.paths.is_windows", lambda: True)
    listed = GitResult(stdout=b"100644 blob 587be6b4c3f93f93c489c0111bba5596147a26cb\tsrc/a\x00", stderr=b"", returncode=0)
    blob = GitResult(stdout=b"payload", stderr=b"", returncode=0)
    with patch.object(listing, "run_git", MagicMock(side_effect=[listed, blob])):
        assert listing.blob_at(tmp_path, "HEAD", "src\\a") == b"payload"


def test_tree_entry_keeps_a_posix_backslash_as_a_filename_character(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("kernel.paths.is_windows", lambda: False)
    raw = b"100644 blob 587be6b4c3f93f93c489c0111bba5596147a26cb\todd\\name\x00"
    with _stub(raw) as run:
        entry = listing.tree_entry(tmp_path, "HEAD", "odd\\name")
    assert entry is not None and entry.path == P("odd\\name")
    assert _argv(run)[-1] == "odd\\name"


def test_tree_entries_batches_literal_pathspecs(tmp_path: Path) -> None:
    raw = b"100644 blob 587be6b4c3f93f93c489c0111bba5596147a26cb\tsrc/a\x00100755 blob 0000000000000000000000000000000000000001\tsrc/b\x00"
    with _stub(raw) as run:
        entries = listing.tree_entries(tmp_path, "HEAD", pathspecs=("src/a", "src/b", "src/missing"))
    assert [(str(e.path), e.mode) for e in entries] == [("src/a", "100644"), ("src/b", "100755")]
    assert _argv(run) == ("--literal-pathspecs", "ls-tree", "--full-tree", "-z", "HEAD", "--", "src/a", "src/b", "src/missing")
    with _stub(b"") as run:
        assert listing.tree_entries(tmp_path, "HEAD", pathspecs=("nope",)) == ()


def test_subtree_entries_lists_every_blob_and_tree_under_one_prefix(tmp_path: Path) -> None:
    raw = b"040000 tree 1f2e3d4c5b6a79881f2e3d4c5b6a79881f2e3d4c\tsrc\x00100644 blob 587be6b4c3f93f93c489c0111bba5596147a26cb\tsrc/a\x00"
    with _stub(raw) as run:
        entries = listing.subtree_entries(tmp_path, "HEAD", "src")
    assert [(str(e.path), e.type) for e in entries] == [("src", "tree"), ("src/a", "blob")]
    assert _argv(run) == ("--literal-pathspecs", "ls-tree", "--full-tree", "-r", "-t", "-z", "HEAD", "--", "src")


def test_ignored_entries_argv_and_directory_marker(tmp_path: Path) -> None:
    with _stub(b".venv/\x00a b.log\x00") as run:
        entries = listing.ignored_entries(tmp_path, env={"E": "1"}, timeout=3.0)
    assert _argv(run) == ("ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z", "--")
    assert run.call_args.kwargs == {"env": {"E": "1"}, "timeout": 3.0}
    assert entries == (
        StatusEntry(xy="!!", path=P(".venv"), is_directory=True),
        StatusEntry(xy="!!", path=P("a b.log")),
    )
    assert all(entry.is_ignored for entry in entries)


def test_index_entries_with_tags_argv(tmp_path: Path) -> None:
    with _stub(b"H 100644 587be6b4c3f93f93c489c0111bba5596147a26cb 0\tx\x00") as run:
        (entry,) = listing.index_entries(tmp_path, tags=True)
    assert _argv(run) == ("ls-files", "--full-name", "-v", "--stage", "-z", "--")
    assert entry.tag == "H"


def test_commit_paths_first_parent(tmp_path: Path) -> None:
    with _stub() as run:
        listing.commit_paths(tmp_path, "abc", first_parent=True)
    assert _argv(run) == (
        "-c",
        "diff.relative=false",
        "show",
        "--no-show-signature",
        "--no-color",
        "--no-ext-diff",
        "--name-only",
        "--format=",
        "-z",
        "--no-renames",
        "--first-parent",
        "-m",
        "abc",
        "--",
    )


def test_blob_at_reads_the_blob_the_listing_named(tmp_path: Path) -> None:
    oid = "587be6b4c3f93f93c489c0111bba5596147a26cb"
    raw = f"100644 blob {oid}\tsrc/a\x00".encode()
    results = [GitResult(returncode=0, stdout=raw, stderr=b""), GitResult(returncode=0, stdout=b"payload", stderr=b"")]
    with patch.object(listing, "run_git", side_effect=results) as run:
        assert listing.blob_at(tmp_path, "HEAD", "src/a") == b"payload"
    assert run.call_args.args[1:] == ("cat-file", "blob", oid)


def test_blob_at_is_none_when_the_ref_does_not_track_the_path(tmp_path: Path) -> None:
    with _stub(b"") as run:
        assert listing.blob_at(tmp_path, "HEAD", "missing") is None
    assert run.call_count == 1


def test_blob_at_propagates_git_failure(tmp_path: Path) -> None:
    failure = GitCommandError(argv=("ls-tree",), cwd=tmp_path, returncode=128, stderr="fatal: bad ref")
    with patch.object(listing, "run_git", side_effect=failure), pytest.raises(GitCommandError):
        listing.blob_at(tmp_path, "HEAD", "src/a")


# --- merge_tree -------------------------------------------------------------------------------

_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def test_parse_merge_tree_z_clean() -> None:
    assert listing.parse_merge_tree_z(f"{_TREE}\0".encode()) == listing.MergeTreeResult(tree=_TREE, conflicted=())


def test_parse_merge_tree_z_names_each_conflicted_path_once() -> None:
    raw = f"{_TREE}\0a b/f\0é/g\0a b/f\0".encode()
    assert listing.parse_merge_tree_z(raw) == listing.MergeTreeResult(tree=_TREE, conflicted=(P("a b/f"), P("é/g")))


@pytest.mark.parametrize("returncode", [0, 1])
def test_merge_tree_returns_a_result_for_a_clean_or_conflicted_merge(tmp_path: Path, returncode: int) -> None:
    stdout = f"{_TREE}\0x\0".encode()
    with patch.object(listing, "run_git", return_value=GitResult(returncode=returncode, stdout=stdout, stderr=b"")) as run:
        result = listing.merge_tree(tmp_path, "main", "lane")
    assert result == listing.MergeTreeResult(tree=_TREE, conflicted=(P("x"),))
    assert run.call_args.args[1:] == ("merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", "main", "lane")
    assert run.call_args.kwargs["check"] is False


def test_merge_tree_raises_on_any_other_exit(tmp_path: Path) -> None:
    with patch.object(listing, "run_git", return_value=GitResult(returncode=128, stdout=b"", stderr=b"fatal: bad")), pytest.raises(GitCommandError):
        listing.merge_tree(tmp_path, "main", "nope")


def test_parse_config_entries_z_keeps_order_multiline_values_and_valueless_keys() -> None:
    from kernel.git.listing import parse_config_entries_z

    raw = "merge.a.driver\ncmd %A\0merge.renormalize\0merge.a.name\nline one\nmerge.fake.driver x\0merge.a.driver\nlast\0"
    assert parse_config_entries_z(raw) == (
        ("merge.a.driver", "cmd %A"),
        ("merge.renormalize", None),
        ("merge.a.name", "line one\nmerge.fake.driver x"),
        ("merge.a.driver", "last"),
    )
    assert parse_config_entries_z("") == ()
    assert parse_config_entries_z("merge.x.name\n\0") == (("merge.x.name", ""),)
