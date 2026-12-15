"""CLI-made commits honour the user's ``commit.gpgsign`` and never require it (#5197).

Operator rulings 2026-11-24 and 2026-12-09: unsigned unless the user configured
signing; signed with the user's own signer when they did; and a signer that
cannot finish without a prompt refuses fast instead of hanging a headless run.

A stand-in for ``ssh-keygen -Y sign`` (``gpg.format=ssh`` + ``gpg.ssh.program``)
writes a fixed signature, so the tests need no real key or agent.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

import specify_cli.git.commit_signing as commit_signing
from mission_runtime import CommitTarget
from specify_cli.git.merge_conclusion import MergeConclusionRefused, conclude_in_progress_op, run_committing_op
from specify_cli.git.commit_helpers import SafeCommitError, safe_commit

pytestmark = [pytest.mark.git_repo, pytest.mark.non_sandbox]

BRANCH = "work"

_SIGNER = """#!/bin/sh
# Stand-in for `ssh-keygen -Y sign -n git -f <key> <buffer>`: git reads <buffer>.sig.
for last; do :; done
printf -- '-----BEGIN SSH SIGNATURE-----\\nZmFrZQ==\\n-----END SSH SIGNATURE-----\\n' > "$last.sig"
"""
_HANGING_SIGNER = "#!/bin/sh\n# Waits like a pinentry nobody answers; the child keeps the pipes open.\nsleep 60\necho done\n"
_BROKEN_SIGNER = "#!/bin/sh\necho 'agent refused operation' >&2\nexit 1\n"


def _git(repo: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)
    if check and result.returncode != 0:
        raise AssertionError(f"git {args} failed: {result.stderr}")
    return result.stdout


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key in list(os.environ):
        if key.startswith(("GIT_", "SPEC_KITTY_")):
            monkeypatch.delenv(key)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    _git(r, "init", "--template=", "-b", BRANCH)
    _git(r, "config", "user.email", "t@example.com")
    _git(r, "config", "user.name", "T")
    (r / "a.txt").write_text("base\n")
    _git(r, "add", "-A")
    _git(r, "commit", "-m", "init")
    return r


def _use_signer(repo: Path, tmp_path: Path, script: str) -> None:
    program = tmp_path / f"signer-{len(list(tmp_path.glob('signer-*')))}"
    program.write_text(script)
    program.chmod(0o755)
    _git(repo, "config", "commit.gpgsign", "true")
    _git(repo, "config", "gpg.format", "ssh")
    _git(repo, "config", "gpg.ssh.program", str(program))
    _git(repo, "config", "user.signingkey", "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIStandIn")


def _signed(repo: Path, rev: str = "HEAD") -> bool:
    return any(line.startswith("gpgsig ") for line in _git(repo, "cat-file", "-p", rev).splitlines())


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD").strip()


def _safe_commit(repo: Path, text: str, **kwargs: object) -> object:
    (repo / "a.txt").write_text(text)
    return safe_commit(
        repo_root=repo,
        worktree_root=repo,
        target=CommitTarget(ref=BRANCH),
        message=f"edit {text.strip()}",
        paths=(repo / "a.txt",),
        **kwargs,  # type: ignore[arg-type]
    )


def _side_merge_in_progress(repo: Path) -> None:
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "side.txt").write_text("side\n")
    _git(repo, "add", "side.txt")
    _git(repo, "-c", "commit.gpgsign=false", "commit", "-m", "side")
    _git(repo, "checkout", "-q", BRANCH)
    _git(repo, "merge", "--no-commit", "--no-ff", "side")


def test_without_signing_configured_cli_commits_stay_unsigned(repo: Path) -> None:
    _safe_commit(repo, "one\n")
    assert not _signed(repo)
    _safe_commit(repo, "two\n", expected_parent_sha=_head(repo))
    assert not _signed(repo)


def test_with_signing_configured_every_cli_commit_path_is_signed(repo: Path, tmp_path: Path) -> None:
    _use_signer(repo, tmp_path, _SIGNER)

    _safe_commit(repo, "porcelain\n")
    assert _signed(repo), "the safe_commit porcelain path must honour commit.gpgsign"

    _safe_commit(repo, "plumbing\n", expected_parent_sha=_head(repo))
    assert _signed(repo), "the expected-parent (commit-tree) path must honour commit.gpgsign"

    _side_merge_in_progress(repo)
    assert conclude_in_progress_op(repo, env=None).returncode == 0
    assert _signed(repo), "a concluded merge must honour commit.gpgsign"

    revert = run_committing_op(repo, "revert", ["--no-edit", "HEAD~1"], env=None)
    assert revert.returncode == 0, revert.stderr
    assert _signed(repo), "a committing revert must honour commit.gpgsign"


def test_a_signer_waiting_for_a_prompt_is_refused_fast_and_commits_nothing(repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(commit_signing, "_SIGNING_PROBE_TIMEOUT_S", 1.0)
    _use_signer(repo, tmp_path, _HANGING_SIGNER)
    before = _head(repo)

    started = time.monotonic()
    with pytest.raises(SafeCommitError, match=r"commit\.gpgsign"):
        _safe_commit(repo, "blocked\n")
    assert time.monotonic() - started < 15, "a hanging signer must not stall the run"
    assert _head(repo) == before

    _side_merge_in_progress(repo)
    with pytest.raises(MergeConclusionRefused, match="did not finish"):
        conclude_in_progress_op(repo, env=None)
    assert _head(repo) == before
    assert _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).strip(), "the merge stays in progress"


def test_a_broken_signer_is_refused_with_its_own_error_and_commits_nothing(repo: Path, tmp_path: Path) -> None:
    _use_signer(repo, tmp_path, _BROKEN_SIGNER)
    before = _head(repo)

    with pytest.raises(SafeCommitError, match="agent refused operation"):
        _safe_commit(repo, "blocked\n", expected_parent_sha=before)
    assert _head(repo) == before


def test_a_refused_signer_is_a_structured_safe_commit_refusal_that_leaves_the_index_alone(repo: Path, tmp_path: Path) -> None:
    """Callers that treat a failed commit as non-fatal catch ``SafeCommitError`` only.

    The porcelain path stages before committing; a refusal must not leave that staging behind.
    """
    _use_signer(repo, tmp_path, _BROKEN_SIGNER)
    (repo / "a.txt").write_text("partly staged\n")
    _git(repo, "add", "a.txt")
    (repo / "a.txt").write_text("partly staged\nand an unstaged line\n")
    staged_before = _git(repo, "diff", "--cached")
    unstaged_before = _git(repo, "diff")

    with pytest.raises(SafeCommitError, match="agent refused operation") as refused:
        safe_commit(
            repo_root=repo,
            worktree_root=repo,
            target=CommitTarget(ref=BRANCH),
            message="blocked",
            paths=(repo / "a.txt",),
        )

    assert refused.value.error_code == "COMMIT_SIGNING_UNAVAILABLE"
    assert refused.value.to_dict()["destination_ref"] == BRANCH

    assert _git(repo, "diff", "--cached") == staged_before
    assert _git(repo, "diff") == unstaged_before


def test_turning_signing_off_in_the_repository_unblocks_the_commit(repo: Path, tmp_path: Path) -> None:
    """The remedy the refusal names (`git config commit.gpgsign false`) works."""
    _use_signer(repo, tmp_path, _BROKEN_SIGNER)
    with pytest.raises(SafeCommitError):
        _safe_commit(repo, "blocked\n")
    _git(repo, "config", "commit.gpgsign", "false")
    _safe_commit(repo, "unblocked\n")
    assert not _signed(repo)
