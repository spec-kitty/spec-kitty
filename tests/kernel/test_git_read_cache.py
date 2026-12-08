"""Tests for :mod:`kernel.git.read_cache` (#7689) against real git repositories.

Every test answers one question: after a given git mutation, does a cached read
still return what git itself returns? Each mutation class consolidate performs
(ref update, branch create and delete, checkout, worktree add and remove,
config write, ``pack-refs``, a write by another process) is driven through real
git, and the cached answer is compared with a fresh, uncached git call.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tests._support.git_env import remove_inherited_git_config_env

from kernel.git.read_cache import (
    Depends,
    cached_git_read,
    cached_object_read,
    cached_ref_read,
    git_read_cache_active,
    git_read_cache_scope,
    is_object_id,
)

pytestmark = [pytest.mark.git_repo, pytest.mark.non_sandbox]


@pytest.fixture(autouse=True)
def _no_inherited_git_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    remove_inherited_git_config_env(monkeypatch)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@e", "-c", "commit.gpgsign=false", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_NAMESPACE", "GIT_OBJECT_DIRECTORY", "GIT_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    (root / "a.txt").write_text("a\n")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-qm", "one")
    _git(root, "branch", "side")
    return root


class _Counter:
    """A read that counts how often it really ran git."""

    def __init__(self, cwd: Path, *argv: str) -> None:
        self.cwd = cwd
        self.argv = argv
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        result = subprocess.run(["git", *self.argv], cwd=self.cwd, capture_output=True, text=True, check=False)
        return f"{result.returncode}:{result.stdout.strip()}"


def _tip(cwd: Path, ref: str) -> _Counter:
    return _Counter(cwd, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")


def _read_tip(repo: Path, read: _Counter, ref: str) -> str:
    return cached_ref_read(repo, ref, "tip", read)


# --------------------------------------------------------------------------- scope


def test_outside_a_scope_every_read_runs_git(repo: Path) -> None:
    read = _tip(repo, "refs/heads/main")
    _read_tip(repo, read, "refs/heads/main")
    _read_tip(repo, read, "refs/heads/main")
    assert read.calls == 2


def test_a_repeat_inside_a_scope_spawns_nothing(repo: Path) -> None:
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope() as stats:
        first = _read_tip(repo, read, "refs/heads/main")
        second = _read_tip(repo, read, "refs/heads/main")
    assert first == second
    assert read.calls == 1
    assert (stats.hits, stats.misses) == (1, 1)


def test_a_nested_scope_shares_the_outer_entries(repo: Path) -> None:
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope() as outer:
        _read_tip(repo, read, "refs/heads/main")
        with git_read_cache_scope() as inner:
            _read_tip(repo, read, "refs/heads/main")
        assert inner is outer
    assert read.calls == 1


def test_the_scope_ends_with_its_block(repo: Path) -> None:
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope():
        _read_tip(repo, read, "refs/heads/main")
    _read_tip(repo, read, "refs/heads/main")
    assert read.calls == 2


def test_a_read_that_raises_is_not_cached(repo: Path) -> None:
    calls = 0

    def boom() -> str:
        nonlocal calls
        calls += 1
        raise subprocess.TimeoutExpired(["git"], 1)

    with git_read_cache_scope():
        for _ in range(2):
            with pytest.raises(subprocess.TimeoutExpired):
                cached_ref_read(repo, "refs/heads/main", "boom", boom)
    assert calls == 2


# --------------------------------------------------------------------------- invalidation by mutation


def test_a_ref_update_invalidates_that_ref(repo: Path) -> None:
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope():
        before = _read_tip(repo, read, "refs/heads/main")
        (repo / "a.txt").write_text("b\n")
        _git(repo, "commit", "-qam", "two")
        after = _read_tip(repo, read, "refs/heads/main")
    assert before != after
    assert after == f"0:{_git(repo, 'rev-parse', 'main')}"
    assert read.calls == 2


def test_a_compare_and_swap_update_ref_invalidates_that_ref(repo: Path) -> None:
    old = _git(repo, "rev-parse", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "two")
    new = _git(repo, "rev-parse", "main")
    _git(repo, "update-ref", "refs/heads/main", old, new)
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope():
        assert _read_tip(repo, read, "refs/heads/main") == f"0:{old}"
        _git(repo, "update-ref", "refs/heads/main", new, old)
        assert _read_tip(repo, read, "refs/heads/main") == f"0:{new}"


def test_an_unrelated_ref_update_keeps_a_per_ref_entry(repo: Path) -> None:
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope():
        _read_tip(repo, read, "refs/heads/main")
        _git(repo, "update-ref", "refs/heads/other", "HEAD")
        _read_tip(repo, read, "refs/heads/main")
    assert read.calls == 1


def test_branch_create_and_delete_invalidate_an_existence_read(repo: Path) -> None:
    read = _tip(repo, "refs/heads/fresh")
    with git_read_cache_scope():
        assert _read_tip(repo, read, "refs/heads/fresh").startswith("1:")
        _git(repo, "branch", "fresh")
        assert _read_tip(repo, read, "refs/heads/fresh").startswith("0:")
        _git(repo, "branch", "-D", "fresh")
        assert _read_tip(repo, read, "refs/heads/fresh").startswith("1:")
    assert read.calls == 3


def test_pack_refs_keeps_answers_right(repo: Path) -> None:
    read = _tip(repo, "refs/heads/side")
    with git_read_cache_scope():
        before = _read_tip(repo, read, "refs/heads/side")
        _git(repo, "pack-refs", "--all")
        assert _read_tip(repo, read, "refs/heads/side") == before
        _git(repo, "commit", "-q", "--allow-empty", "-m", "two")
        _git(repo, "update-ref", "refs/heads/side", "HEAD")
        assert _read_tip(repo, read, "refs/heads/side") == f"0:{_git(repo, 'rev-parse', 'HEAD')}"


def test_a_checkout_invalidates_a_head_read(repo: Path) -> None:
    read = _Counter(repo, "branch", "--show-current")
    with git_read_cache_scope():
        assert cached_git_read(repo, "branch", read, depends=Depends(head=True)) == "0:main"
        _git(repo, "checkout", "-q", "side")
        assert cached_git_read(repo, "branch", read, depends=Depends(head=True)) == "0:side"
        _git(repo, "checkout", "-q", "--detach")
        assert cached_git_read(repo, "branch", read, depends=Depends(head=True)) == "0:"


def test_a_head_read_is_per_checkout(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    with git_read_cache_scope():
        main_read = _Counter(repo, "branch", "--show-current")
        linked_read = _Counter(linked, "branch", "--show-current")
        assert cached_git_read(repo, "branch", main_read, depends=Depends(head=True)) == "0:main"
        assert cached_git_read(linked, "branch", linked_read, depends=Depends(head=True)) == "0:side"
        _git(linked, "checkout", "-q", "--detach")
        assert cached_git_read(linked, "branch", linked_read, depends=Depends(head=True)) == "0:"
        assert cached_git_read(repo, "branch", main_read, depends=Depends(head=True)) == "0:main"
    assert main_read.calls == 1


def test_worktree_add_lock_and_remove_invalidate_the_registry(repo: Path, tmp_path: Path) -> None:
    read = _Counter(repo, "worktree", "list", "--porcelain")
    linked = tmp_path / "wt"
    with git_read_cache_scope():
        before = cached_git_read(repo, "worktrees", read)
        _git(repo, "worktree", "add", "-q", str(linked), "side")
        added = cached_git_read(repo, "worktrees", read)
        assert added != before and str(linked) in added
        _git(repo, "worktree", "lock", str(linked))
        assert "locked" in cached_git_read(repo, "worktrees", read)
        _git(repo, "worktree", "unlock", str(linked))
        _git(repo, "worktree", "remove", "--force", str(linked))
        assert cached_git_read(repo, "worktrees", read) == before
    assert read.calls == 4


def test_a_deleted_linked_checkout_shows_as_prunable(repo: Path, tmp_path: Path) -> None:
    import shutil

    linked = tmp_path / "gone"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    read = _Counter(repo, "worktree", "list", "--porcelain")
    with git_read_cache_scope():
        assert "prunable" not in cached_git_read(repo, "worktrees", read)
        shutil.rmtree(linked)
        assert "prunable" in cached_git_read(repo, "worktrees", read)


def test_a_config_write_invalidates_a_config_read(repo: Path) -> None:
    read = _Counter(repo, "config", "--local", "--get", "spec.key")
    with git_read_cache_scope():
        assert cached_git_read(repo, "cfg", read, depends=Depends(config=True)) == "1:"
        _git(repo, "config", "--local", "spec.key", "v1")
        assert cached_git_read(repo, "cfg", read, depends=Depends(config=True)) == "0:v1"
        assert cached_git_read(repo, "cfg", read, depends=Depends(config=True)) == "0:v1"
    assert read.calls == 2


def test_a_symbolic_ref_dependency_follows_its_target(repo: Path) -> None:
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    read = _tip(repo, "refs/remotes/origin/HEAD")
    with git_read_cache_scope():
        before = _read_tip(repo, read, "refs/remotes/origin/HEAD")
        _git(repo, "commit", "-q", "--allow-empty", "-m", "two")
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
        assert _read_tip(repo, read, "refs/remotes/origin/HEAD") != before
        _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/side")
        assert _read_tip(repo, read, "refs/remotes/origin/HEAD") == f"0:{_git(repo, 'rev-parse', 'side')}"


def test_a_write_while_the_read_runs_is_not_stored(repo: Path) -> None:
    calls = 0

    def racing_read() -> str:
        nonlocal calls
        calls += 1
        answer = _git(repo, "rev-parse", "main")
        _git(repo, "commit", "-q", "--allow-empty", "-m", f"race {calls}")
        return answer

    with git_read_cache_scope() as stats:
        cached_ref_read(repo, "refs/heads/main", "racing", racing_read)
        cached_ref_read(repo, "refs/heads/main", "racing", racing_read)
    assert calls == 2
    assert stats.hits == 0


def test_a_short_ref_name_depends_on_everything(repo: Path) -> None:
    read = _tip(repo, "main")
    with git_read_cache_scope():
        _read_tip(repo, read, "main")
        _git(repo, "update-ref", "refs/heads/other", "HEAD")
        _read_tip(repo, read, "main")
    assert read.calls == 2


# --------------------------------------------------------------------------- bypass


@pytest.mark.parametrize("variable", ["GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_OBJECT_DIRECTORY"])
def test_a_redirecting_process_variable_bypasses_the_cache(repo: Path, monkeypatch: pytest.MonkeyPatch, variable: str) -> None:
    monkeypatch.setenv(variable, str(repo / ".git" if variable != "GIT_WORK_TREE" else repo))
    if variable == "GIT_OBJECT_DIRECTORY":
        monkeypatch.setenv(variable, str(repo / ".git" / "objects"))
    calls = 0

    def read() -> str:
        nonlocal calls
        calls += 1
        return "x"

    with git_read_cache_scope() as stats:
        cached_ref_read(repo, "refs/heads/main", "k", read)
        cached_ref_read(repo, "refs/heads/main", "k", read)
    assert calls == 2
    assert stats.bypassed == 2


def test_a_redirecting_variable_in_the_passed_env_bypasses_the_cache(repo: Path) -> None:
    calls = 0

    def read() -> str:
        nonlocal calls
        calls += 1
        return "x"

    env = {"GIT_DIR": str(repo / ".git")}
    with git_read_cache_scope() as stats:
        cached_ref_read(repo, "refs/heads/main", "k", read, env=env)
        cached_ref_read(repo, "refs/heads/main", "k", read, env=env)
    assert calls == 2
    assert stats.bypassed == 2


def test_injected_config_does_not_bypass_the_cache(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.pager")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "cat")
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope():
        _read_tip(repo, read, "refs/heads/main")
        _read_tip(repo, read, "refs/heads/main")
    assert read.calls == 1


def test_a_directory_outside_any_repository_bypasses_the_cache(tmp_path: Path) -> None:
    outside = tmp_path / "plain"
    outside.mkdir()
    calls = 0

    def read() -> str:
        nonlocal calls
        calls += 1
        return "x"

    with git_read_cache_scope() as stats:
        cached_git_read(outside, "k", read)
        cached_git_read(outside, "k", read)
    assert calls == 2
    assert stats.bypassed == 2


def test_a_linked_checkout_shares_ref_entries_with_its_repository(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope():
        _read_tip(repo, read, "refs/heads/main")
        cached_ref_read(linked, "refs/heads/main", "tip", read)
    assert read.calls == 1


# --------------------------------------------------------------------------- landing folds (#7689)


def test_a_reftable_repository_runs_every_read_uncached(repo: Path) -> None:
    """The fingerprint models the files ref backend only; a reftable repository bypasses the cache."""
    config = repo / ".git" / "config"
    config.write_text(config.read_text(encoding="utf-8") + "[extensions]\n\trefStorage = reftable\n", encoding="utf-8")
    calls = 0

    def compute() -> str:
        nonlocal calls
        calls += 1
        return "answer"

    with git_read_cache_scope() as stats:
        assert cached_git_read(repo, "q", compute, depends=Depends(head=True)) == "answer"
        assert cached_git_read(repo, "q", compute, depends=Depends(head=True)) == "answer"
    assert calls == 2, "a reftable repository must never answer from the cache"
    assert stats.bypassed == 2


def test_store_if_keeps_a_rejected_answer_out_of_the_cache(repo: Path) -> None:
    answers = iter([None, None, "main", "never"])
    calls = 0

    def compute() -> str | None:
        nonlocal calls
        calls += 1
        return next(answers)

    def read() -> str | None:
        return cached_git_read(repo, "remote-default", compute, depends=Depends(config=True), store_if=lambda value: value is not None)

    with git_read_cache_scope():
        assert read() is None
        assert read() is None
        assert read() == "main"
        assert read() == "main"
    assert calls == 3, "None is asked again each time; the first real answer is then reused"


# --------------------------------------------------------------------------- immutable-object reads (#7848)


def _log_of(repo: Path, rev: str) -> _Counter:
    return _Counter(repo, "rev-list", rev)


def test_an_object_read_repeat_inside_a_scope_spawns_nothing(repo: Path) -> None:
    sha = _git(repo, "rev-parse", "main")
    read = _log_of(repo, sha)
    with git_read_cache_scope():
        first = cached_object_read(repo, (sha,), "log", read)
        (repo / "a.txt").write_text("b\n")
        _git(repo, "commit", "-qam", "two")  # a ref move does not change what a commit id names
        _git(repo, "checkout", "-q", "side")
        second = cached_object_read(repo, (sha,), "log", read)
    assert first == second == f"0:{sha}"
    assert read.calls == 1


def test_an_object_read_of_a_ref_name_is_never_cached(repo: Path) -> None:
    read = _log_of(repo, "main")
    with git_read_cache_scope() as stats:
        cached_object_read(repo, ("main",), "log", read)
        cached_object_read(repo, ("main",), "log", read)
    assert read.calls == 2
    assert stats.hits == 0


def test_a_replace_ref_invalidates_an_object_read(repo: Path) -> None:
    one = _git(repo, "rev-parse", "main")
    (repo / "a.txt").write_text("b\n")
    _git(repo, "commit", "-qam", "two")
    two = _git(repo, "rev-parse", "main")
    read = _Counter(repo, "rev-list", two)
    with git_read_cache_scope():
        before = cached_object_read(repo, (two,), "log", read)
        _git(repo, "replace", two, _git(repo, "commit-tree", "-m", "root", f"{two}^{{tree}}"))  # cuts the history
        after = cached_object_read(repo, (two,), "log", read)
    assert before == f"0:{two}\n{one}"
    assert after == f"0:{_git(repo, 'rev-list', two)}" == f"0:{two}"
    assert read.calls == 2


def _write_shallow(repo: Path, sha: str) -> None:
    (repo / ".git" / "shallow").write_text(f"{sha}\n")


def _write_grafts(repo: Path, sha: str) -> None:
    (repo / ".git" / "info").mkdir(exist_ok=True)
    (repo / ".git" / "info" / "grafts").write_text(f"{sha}\n")


def _set_replace_setting(repo: Path, _sha: str) -> None:
    _git(repo, "config", "core.useReplaceRefs", "false")


def _write_reftable_stack(repo: Path, _sha: str) -> None:
    (repo / ".git" / "reftable").mkdir()
    (repo / ".git" / "reftable" / "tables.list").write_text("x\n")


@pytest.mark.parametrize("invalidate", [_write_shallow, _write_grafts, _set_replace_setting, _write_reftable_stack])
def test_a_history_rewriting_write_invalidates_an_object_read(repo: Path, invalidate: Callable[[Path, str], None]) -> None:
    sha = _git(repo, "rev-parse", "main")
    read = _log_of(repo, sha)
    with git_read_cache_scope():
        cached_object_read(repo, (sha,), "log", read)
        invalidate(repo, sha)
        cached_object_read(repo, (sha,), "log", read)
    assert read.calls == 2


def test_an_object_read_takes_store_if(repo: Path) -> None:
    sha = _git(repo, "rev-parse", "main")
    calls = 0

    def compute() -> int:
        nonlocal calls
        calls += 1
        return 128

    with git_read_cache_scope():
        cached_object_read(repo, (sha,), "status", compute, store_if=lambda code: code in (0, 1))
        cached_object_read(repo, (sha,), "status", compute, store_if=lambda code: code in (0, 1))
    assert calls == 2


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0" * 40, True),
        ("a" * 64, True),
        ("A" * 40, False),
        ("0" * 41, False),
        ("^" + "0" * 40, False),
        ("main", False),
        ("", False),
    ],
)
def test_is_object_id_accepts_only_full_lowercase_ids(text: str, expected: bool) -> None:
    assert is_object_id(text) is expected


def test_git_read_cache_active_reports_the_scope() -> None:
    assert not git_read_cache_active()
    with git_read_cache_scope():
        assert git_read_cache_active()
    assert not git_read_cache_active()


@pytest.mark.parametrize("through_env_argument", [False, True], ids=["process-environment", "passed-env"])
@pytest.mark.parametrize(
    "variable", ["GIT_REPLACE_REF_BASE", "GIT_NO_REPLACE_OBJECTS", "GIT_GRAFT_FILE", "GIT_SHALLOW_FILE", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT"]
)
def test_a_history_variable_bypasses_an_object_read(repo: Path, monkeypatch: pytest.MonkeyPatch, variable: str, through_env_argument: bool) -> None:
    sha = _git(repo, "rev-parse", "main")
    read = _log_of(repo, sha)
    env = {variable: "1"} if through_env_argument else None
    if not through_env_argument:
        monkeypatch.setenv(variable, "1")
    with git_read_cache_scope() as stats:
        cached_object_read(repo, (sha,), "log", read, env=env)
        cached_object_read(repo, (sha,), "log", read, env=env)
    assert read.calls == 2
    assert stats.bypassed == 2


def test_a_history_variable_does_not_bypass_a_ref_read(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_NO_REPLACE_OBJECTS", "1")
    read = _tip(repo, "refs/heads/main")
    with git_read_cache_scope():
        _read_tip(repo, read, "refs/heads/main")
        _read_tip(repo, read, "refs/heads/main")
    assert read.calls == 1


# ---------------------------------------------------------------------------
# Depends(checkouts=True): which checkout holds which branch (#8003)
# ---------------------------------------------------------------------------


def _holders(cwd: Path) -> tuple[tuple[str, str], ...]:
    """``(path, branch line)`` per checkout, as ``git worktree list --porcelain`` reports them."""
    rows: list[tuple[str, str]] = []
    for line in _git(cwd, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            rows.append((line[len("worktree ") :], "detached"))
        elif line.startswith("branch ") and rows:
            rows[-1] = (rows[-1][0], line[len("branch ") :])
    return tuple(rows)


class _HolderRead:
    """The checkout projection, counting how often it really ran git."""

    def __init__(self, repo: Path) -> None:
        self.repo = repo
        self.calls = 0

    def __call__(self) -> tuple[tuple[str, str], ...]:
        self.calls += 1
        return _holders(self.repo)


def _read_holders(repo: Path, read: _HolderRead) -> tuple[tuple[str, str], ...]:
    return cached_git_read(repo, ("holders",), read, depends=Depends(checkouts=True))


def test_a_checkouts_entry_survives_ref_moves_and_pack_refs(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    read = _HolderRead(repo)
    with git_read_cache_scope():
        first = _read_holders(repo, read)
        _git(linked, "commit", "-q", "--allow-empty", "-m", "advance side")
        _git(repo, "commit", "-q", "--allow-empty", "-m", "advance main")
        _git(repo, "branch", "fresh")
        _git(repo, "branch", "-D", "fresh")
        _git(repo, "pack-refs", "--all")
        assert _read_holders(repo, read) == first == _holders(repo)
    assert read.calls == 1


@pytest.mark.parametrize(
    "mutate",
    [
        lambda repo, linked: _git(linked, "switch", "-q", "-c", "elsewhere"),
        lambda repo, linked: _git(linked, "switch", "-q", "--detach"),
        lambda repo, linked: _git(repo, "symbolic-ref", "HEAD", "refs/heads/unborn"),
        lambda repo, linked: _git(linked, "branch", "-m", "side", "renamed"),
        lambda repo, linked: _git(repo, "worktree", "lock", str(linked)),
        lambda repo, linked: _git(repo, "worktree", "move", str(linked), str(linked) + "-moved"),
        lambda repo, linked: _git(repo, "worktree", "remove", "--force", str(linked)),
        lambda repo, linked: _git(repo, "config", "extensions.worktreeConfig", "true"),
    ],
    ids=["switch", "detach", "root-head-retargeted", "rename", "lock", "move", "remove", "config"],
)
def test_a_checkouts_entry_is_invalidated_by_every_checkout_change(repo: Path, tmp_path: Path, mutate: Callable[[Path, Path], object]) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    read = _HolderRead(repo)
    with git_read_cache_scope():
        _read_holders(repo, read)
        mutate(repo, linked)
        assert _read_holders(repo, read) == _holders(repo)
    assert read.calls == 2


def test_a_checkouts_entry_follows_a_retargeted_symbolic_branch(repo: Path, tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", "--detach", str(linked))
    _git(repo, "symbolic-ref", "refs/heads/alias", "refs/heads/side")
    _git(linked, "symbolic-ref", "HEAD", "refs/heads/alias")
    read = _HolderRead(repo)
    with git_read_cache_scope():
        _read_holders(repo, read)
        _git(repo, "symbolic-ref", "refs/heads/alias", "refs/heads/main")
        assert _read_holders(repo, read) == _holders(repo)
    assert read.calls == 2


def test_a_checkouts_entry_follows_a_symlinked_head(repo: Path, tmp_path: Path) -> None:
    """``core.preferSymlinkRefs``: a linked checkout's ``HEAD`` is the link ``refs/heads/side``, which does not resolve from ``worktrees/<id>/``."""
    _git(repo, "config", "core.preferSymlinkRefs", "true")
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    read = _HolderRead(repo)
    with git_read_cache_scope():
        _read_holders(repo, read)
        _git(linked, "switch", "-q", "-c", "elsewhere")
        assert _read_holders(repo, read) == _holders(repo)
    assert read.calls == 2


def test_a_checkouts_entry_follows_a_symref_behind_a_symlinked_head(repo: Path) -> None:
    _git(repo, "config", "core.preferSymlinkRefs", "true")
    _git(repo, "symbolic-ref", "refs/heads/alias", "refs/heads/side")
    _git(repo, "symbolic-ref", "HEAD", "refs/heads/alias")
    read = _HolderRead(repo)
    with git_read_cache_scope():
        _read_holders(repo, read)
        _git(repo, "symbolic-ref", "refs/heads/alias", "refs/heads/main")
        assert _read_holders(repo, read) == _holders(repo)
    assert read.calls == 2


@pytest.mark.parametrize("where", ["common", "linked-worktree"])
def test_a_checkouts_entry_is_never_reused_under_an_included_config(repo: Path, tmp_path: Path, where: str) -> None:
    """Config the fingerprint does not read (an ``include``) makes the entry unreusable, in the common or a linked checkout's config."""
    if where == "common":
        included = repo / ".git" / "extra.cfg"
        _git(repo, "config", "include.path", "extra.cfg")
        first, second = "[core]\n\tbare = false\n", "[core]\n\tbare = true\n"  # ``core.bare`` moves a checkout unseen
    else:
        linked = tmp_path / "linked"
        _git(repo, "worktree", "add", "-q", str(linked), "side")
        admin = repo / ".git" / "worktrees" / linked.name
        included = admin / "extra.cfg"
        (admin / "config.worktree").write_text("[include]\n\tpath = extra.cfg\n", encoding="utf-8")
        first, second = "[core]\n\tbare = false\n", "[core]\n\tbare = false\n\tignorecase = true\n"
    included.write_text(first, encoding="utf-8")
    read = _HolderRead(repo)
    with git_read_cache_scope():
        _read_holders(repo, read)
        included.write_text(second, encoding="utf-8")
        assert _read_holders(repo, read) == _holders(repo)
    assert read.calls == 2


def _linked_admin(repo: Path, tmp_path: Path) -> Path:
    """Add a linked checkout on ``side`` and return its admin directory (``.git/worktrees/<id>``)."""
    linked = tmp_path / "linked"
    _git(repo, "worktree", "add", "-q", str(linked), "side")
    return repo / ".git" / "worktrees" / linked.name


def test_a_checkouts_entry_follows_the_file_behind_a_non_ref_symlinked_head(repo: Path, tmp_path: Path) -> None:
    """A ``HEAD`` link whose text is no ref name is read through: the file it reaches names the branch."""
    admin = _linked_admin(repo, tmp_path)
    target = tmp_path / "head-target"
    target.write_text("ref: refs/heads/side\n", encoding="utf-8")
    (admin / "HEAD").unlink()
    (admin / "HEAD").symlink_to(target)
    read = _HolderRead(repo)
    with git_read_cache_scope():
        _read_holders(repo, read)
        _read_holders(repo, read)
        assert read.calls == 1  # unchanged: reused
        _git(repo, "branch", "-q", "elsewhere", "side")
        target.write_text("ref: refs/heads/elsewhere\n", encoding="utf-8")
        assert _read_holders(repo, read) == _holders(repo)
    assert read.calls == 2


class _Count:
    """A compute that never runs git, for checkouts git itself may refuse to list."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> int:
        self.calls += 1
        return self.calls


def test_a_checkouts_entry_is_never_reused_while_a_head_is_unreadable(repo: Path, tmp_path: Path) -> None:
    """A ``HEAD`` that cannot be read (here a symlink loop) proves nothing, so nothing is reused."""
    admin = _linked_admin(repo, tmp_path)
    (admin / "HEAD").unlink()
    (admin / "HEAD").symlink_to(admin / "HEAD-loop")
    (admin / "HEAD-loop").symlink_to(admin / "HEAD")
    count = _Count()
    with git_read_cache_scope():
        cached_git_read(repo, ("count",), count, depends=Depends(checkouts=True))
        cached_git_read(repo, ("count",), count, depends=Depends(checkouts=True))
    assert count.calls == 2


def test_a_checkouts_entry_is_never_reused_past_the_symref_depth(repo: Path, tmp_path: Path) -> None:
    """A symbolic chain deeper than git follows is not a branch name the fingerprint can vouch for."""
    admin = _linked_admin(repo, tmp_path)
    heads = repo / ".git" / "refs" / "heads"
    chain = [f"deep{i}" for i in range(8)]
    for here, there in zip(chain, chain[1:], strict=False):
        (heads / here).write_text(f"ref: refs/heads/{there}\n", encoding="utf-8")
    (admin / "HEAD").write_text(f"ref: refs/heads/{chain[0]}\n", encoding="utf-8")
    count = _Count()
    with git_read_cache_scope():
        cached_git_read(repo, ("count",), count, depends=Depends(checkouts=True))
        cached_git_read(repo, ("count",), count, depends=Depends(checkouts=True))
    assert count.calls == 2
