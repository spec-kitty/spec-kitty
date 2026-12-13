"""One rule for signing the commits spec-kitty makes on the user's behalf (#5197).

spec-kitty honours the user's own ``commit.gpgsign`` setting and never requires
signing (operator rulings 2026-11-24 and 2026-12-09). With the setting unset or
false, its commits are unsigned, as before. With it true, they are signed with
whatever signer the user configured (``gpg.format``, ``gpg.program``,
``user.signingkey``).

A headless run must never hang on a signing prompt. Before the first signed
commit in a repository, :func:`ensure_commit_signing_ready` makes one throwaway
signed commit object with a bounded wait and no standard input. If the signer
cannot finish (a locked key, a pinentry nobody can answer, a missing program),
the CLI refuses with :class:`CommitSigningUnavailableError` and makes no commit,
instead of stalling. A probe that succeeded is not repeated for the same signer
in the same process.

What the bound covers: the probe. The real commits that follow run git as before,
so a signer that worked for the probe and later starts to prompt (for example, a
gpg-agent passphrase cache that expires during a long run) can still wait on the
real commit. Callers that stage before committing check readiness first, so a
refusal leaves the index as the caller had it.

Porcelain commits build their argv through
:func:`commit_command`; the plumbing ``commit-tree`` path takes its ``-S`` from
:func:`commit_tree_signing_args`.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
from collections.abc import Mapping
from pathlib import Path

__all__ = [
    "SIGNING_PROBE_TIMEOUT_S",
    "CommitSigningUnavailableError",
    "commit_command",
    "commit_signing_enabled",
    "commit_tree_signing_args",
    "ensure_commit_signing_ready",
]

#: How long the readiness probe may wait for the signer before the run refuses.
SIGNING_PROBE_TIMEOUT_S = 20.0

_SIGNER_KEYS = r"^(gpg\..*|user\.signingkey)$"
_PROBE_MESSAGE = "spec-kitty commit signing probe (not referenced by any branch)"

_ready_signers: set[tuple[str, str]] = set()

Env = Mapping[str, str] | None


class CommitSigningUnavailableError(RuntimeError):
    """``commit.gpgsign`` is true but the configured signer cannot sign without a prompt."""

    def __init__(self, repo: Path, detail: str) -> None:
        self.repo = repo
        self.detail = detail
        super().__init__(
            f"Commit signing is enabled (commit.gpgsign=true) in {repo}, but the configured signer "
            f"could not sign a test commit within {SIGNING_PROBE_TIMEOUT_S:.0f}s without a prompt: {detail}\n"
            "spec-kitty made no commit. Make the signer usable non-interactively (for example, load the key "
            "into ssh-agent or unlock it in gpg-agent), or turn signing off for this repository with "
            "`git config commit.gpgsign false`, then retry."
        )


def _git(repo: Path, args: list[str], env: Env) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        stdin=subprocess.DEVNULL,
        env=None if env is None else dict(env),
    )


def commit_signing_enabled(repo: Path, *, env: Env = None) -> bool:
    """Whether the user's effective git config asks for signed commits in *repo*.

    Raises:
        RuntimeError: the setting could not be read (it is never guessed).
    """
    configured = _git(repo, ["config", "--bool", "--get", "commit.gpgsign"], env)
    if configured.returncode == 1:
        return False
    if configured.returncode != 0:
        detail = (configured.stderr or configured.stdout).strip()
        raise RuntimeError(f"could not read the commit signing configuration in {repo}: {detail or 'git config failed'}")
    return configured.stdout.strip().lower() == "true"


def _signer_identity(repo: Path, env: Env) -> tuple[str, str]:
    common = _git(repo, ["rev-parse", "--path-format=absolute", "--git-common-dir"], env).stdout.strip()
    signer = _git(repo, ["config", "--get-regexp", _SIGNER_KEYS], env).stdout
    return common or str(repo.resolve()), signer


def _stop_process_group(process: subprocess.Popen[str]) -> None:
    """Stop *process* and everything it started (POSIX); on Windows, the process alone."""
    killpg = getattr(os, "killpg", None)
    if killpg is not None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            killpg(process.pid, signal.SIGKILL)
    else:
        process.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.communicate(timeout=5)


def _probe(repo: Path, env: Env) -> None:
    empty_tree = _git(repo, ["mktree"], env)
    if empty_tree.returncode != 0:
        detail = (empty_tree.stderr or empty_tree.stdout).strip()
        raise CommitSigningUnavailableError(repo, f"could not prepare the probe: {detail or 'git mktree failed'}")
    # A new session: the signer gets no controlling terminal, so a prompt fails at once
    # instead of waiting, and a timeout can stop the signer's own children too.
    with subprocess.Popen(
        ["git", "commit-tree", "-S", empty_tree.stdout.strip(), "-m", _PROBE_MESSAGE],
        cwd=str(repo),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=None if env is None else dict(env),
        start_new_session=True,
    ) as probe:
        try:
            stdout, stderr = probe.communicate(timeout=SIGNING_PROBE_TIMEOUT_S)
        except subprocess.TimeoutExpired as exc:
            _stop_process_group(probe)
            raise CommitSigningUnavailableError(repo, "the signer did not finish (it is probably waiting for a passphrase)") from exc
    if probe.returncode != 0:
        detail = (stderr or stdout).strip()
        raise CommitSigningUnavailableError(repo, detail or f"git commit-tree -S exited {probe.returncode}")


def ensure_commit_signing_ready(repo: Path, *, env: Env = None) -> bool:
    """Return whether commits in *repo* will be signed; refuse fast when they cannot be.

    Returns ``False`` (and runs no probe) when signing is not configured.

    Raises:
        CommitSigningUnavailableError: signing is configured but the signer failed
            or did not finish within :data:`SIGNING_PROBE_TIMEOUT_S`.
    """
    if not commit_signing_enabled(repo, env=env):
        return False
    signer = _signer_identity(repo, env)
    if signer not in _ready_signers:
        _probe(repo, env)
        _ready_signers.add(signer)
    return True


def commit_command(repo: Path, *args: str, env: Env = None) -> list[str]:
    """The argv of a committing git porcelain command (``commit``, ``merge``, ``revert``).

    Signing is left to the user's own git config; the readiness check runs first.

    Raises:
        CommitSigningUnavailableError: see :func:`ensure_commit_signing_ready`.
    """
    ensure_commit_signing_ready(repo, env=env)
    return ["git", *args]


def commit_tree_signing_args(repo: Path, *, env: Env = None) -> list[str]:
    """``["-S"]`` for ``git commit-tree`` when the user signs commits, else ``[]``.

    ``commit-tree`` ignores ``commit.gpgsign``, so the setting is translated here.

    Raises:
        CommitSigningUnavailableError: see :func:`ensure_commit_signing_ready`.
    """
    return ["-S"] if ensure_commit_signing_ready(repo, env=env) else []
