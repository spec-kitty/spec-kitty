"""Commits another writer landed on the coordination branch BEFORE the landing (#7300 containment, #7935).

A first run's late-teardown window starts at the landing tip (``run_state.unproven_coord_window_base``), so
a commit made between the claim checkpoint (``pre_mutation_coord_sha``) and the landing tip is carried only
by the integration. The integration may resolve such content away -- a planning file whose committer-date
tiebreak the target wins (``planning_recency.target_newer_primary_artifacts``) -- and the branch was then
deleted at exit 0. This module closes that gap without redesigning the integration:

* :func:`foreign_pre_landing_commits` lists the commits in ``pre_mutation_coord_sha..landing_tip`` that this
  run did not make. A commit is this run's own when one of the run's recorded branch advances on the
  coordination branch brought it in (``rev-list new ^old`` of every ``(old, new)`` advance: the lane-consolidation
  commit, the lane work it merged, a bake or retarget commit, a coordination-worktree ``safe_commit``).
* :func:`unlanded_pre_landing_changes` judges each Mission-directory path such a commit changed: its content
  at the coordination tip against the target's COMMITTED copy, and returns what is not there. Teardown refuses on a non-empty
  answer, keeping the branch (``phase_teardown._refuse_unlanded_pre_landing_commits``).

The rule is narrow on purpose: a foreign commit whose content the landing carried is not refused.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from kernel.git import blob_at, run_git
from kernel.git import changed_paths as git_changed_paths

_ZERO_OID = "0" * 40
#: git's well-known empty tree, the base a root commit is compared against.
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
_STATUS_EVENTS = "status.events.jsonl"
_STATUS_SNAPSHOT = "status.json"
_META = "meta.json"


@dataclass(frozen=True)
class UnlandedPreLandingChange:
    """One Mission-directory change a foreign pre-landing commit made that the target does not hold."""

    commit: str
    path: str
    detail: str

    def describe(self) -> str:
        return f"{self.path} ({self.detail}, commit {self.commit[:12]})"


def _rev_list(repo: Path, tip: str, *excluded: str) -> list[str]:
    """``git rev-list tip ^excluded...``; a git failure raises (never an empty, vacuous list)."""
    args = ["rev-list", tip, *(f"^{sha}" for sha in excluded if sha and sha != _ZERO_OID)]
    out = run_git(repo, *args).stdout.decode("ascii", "replace")
    return [line.strip() for line in out.splitlines() if line.strip()]


def _own_commits_of(repo: Path, advances: Iterable[tuple[str, str]], *, base: str) -> set[str]:
    """Every commit one of this run's advances ``(old, new)`` brought onto the branch (an unborn ``old`` counts from *base*)."""
    own: set[str] = set()
    for old, new in advances:
        own.update(_rev_list(repo, new, old if old and old != _ZERO_OID else base))
    return own


def _advances_chain(advances: Iterable[tuple[str, str]], *, base: str, landing_tip: str) -> bool:
    """Whether this run's advances, in order, move the branch from *base* to *landing_tip* with no gap (#7954).

    Each link starts where the previous one ended (an unborn ``old`` counts from *base*, as in
    :func:`_own_commits_of`). Then every commit in ``base..landing_tip`` is this run's own: walk the
    tips ``base = t0, t1, ..., tn = landing_tip``; a commit reachable from ``tn`` and not from ``t0``
    has a first ``ti`` that reaches it, so it is in ``t(i-1)..ti``, the range one advance made. No git
    read is needed to prove "nothing foreign" in that case, which is every run no other writer touched.
    """
    tip = base
    for old, new in advances:
        start = base if not old or old == _ZERO_OID else old
        if start == tip:
            tip = new
    return tip == landing_tip


def foreign_pre_landing_commits(repo: Path, *, base: str, landing_tip: str, own_advances: Sequence[tuple[str, str]]) -> list[str]:
    """Commits in ``base..landing_tip`` that none of this run's advances on the branch made, oldest first."""
    if not base or not landing_tip or base == landing_tip:
        return []
    if _advances_chain(own_advances, base=base, landing_tip=landing_tip):
        return []
    own = _own_commits_of(repo, own_advances, base=base)
    return [sha for sha in reversed(_rev_list(repo, landing_tip, base)) if sha not in own]


def _first_parent(repo: Path, commit: str) -> str | None:
    out = run_git(repo, "rev-list", "--parents", "-n", "1", commit).stdout.decode("ascii", "replace").split()
    return out[1] if len(out) > 1 else None


def _changed_paths(repo: Path, commit: str, parent: str | None) -> list[str]:
    """Paths *commit* changed against its first parent (against the empty tree for a root commit).

    Listed through the one owner of git path listing (``kernel.git.changed_paths``); renames off, so a
    rename is a delete plus an add and both paths are judged. The diff is first-parent only, so for a
    foreign merge commit it also lists what the second parent brought in: it can over-refuse, never under-refuse.
    """
    return [str(path) for path in git_changed_paths(repo, parent or _EMPTY_TREE, commit)]


def _event_ids(raw: bytes | None) -> set[str]:
    """Event ids a status log carries, read line by line (a line that does not parse adds none)."""
    ids: set[str] = set()
    for line in (raw or b"").decode("utf-8", "replace").splitlines():
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict) and isinstance(payload.get("event_id"), str):
            ids.add(payload["event_id"])
    return ids


def _json_object(raw: bytes | None) -> dict[str, object] | None:
    """The JSON object in *raw*; ``None`` when absent or not an object (judged by bytes then)."""
    if raw is None:
        return {}
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


_MISSING = object()


def _judge_meta(commit_raw: bytes | None, parent_raw: bytes | None, landing_raw: bytes | None, target_raw: bytes | None) -> str | None:
    """``meta.json``: every key the commit changed must hold, on the target, the value it holds at the coordination tip."""
    commit_doc, parent_doc = _json_object(commit_raw), _json_object(parent_raw)
    landing_doc, target_doc = _json_object(landing_raw), _json_object(target_raw)
    if commit_doc is None or parent_doc is None or landing_doc is None or target_doc is None:
        return None if landing_raw == target_raw else "not a readable JSON object, and not byte-identical on the target"
    changed = sorted(key for key in commit_doc.keys() | parent_doc.keys() if commit_doc.get(key, _MISSING) != parent_doc.get(key, _MISSING))
    # Carried (the target holds the coordination value) or undone (the coordination tip is back at the
    # value before the commit): either way nothing the commit made is lost.
    missing = [key for key in changed if landing_doc.get(key, _MISSING) not in (target_doc.get(key, _MISSING), parent_doc.get(key, _MISSING))]
    return f"key(s) {', '.join(missing)} not carried" if missing else None


def _judge_path(repo: Path, *, commit: str, parent: str | None, path: str, coord_tip: str, target_ref: str, target_path: str) -> str | None:
    """Why *path*'s change by *commit* is not on the target, or ``None`` when it is."""
    name = Path(path).name
    if name == _STATUS_SNAPSHOT:
        return None  # derived: rematerialized from the unioned event log, which is judged on its own
    target_raw = blob_at(repo, target_ref, target_path)
    if name == _STATUS_EVENTS:
        added = _event_ids(blob_at(repo, commit, path)) - _event_ids(blob_at(repo, parent, path) if parent else None)
        missing = sorted(added - _event_ids(target_raw))
        return f"event(s) {', '.join(missing[:20])} not on the target" if missing else None
    landing_raw = blob_at(repo, coord_tip, path)
    parent_raw = blob_at(repo, parent, path) if parent else None
    if name == _META:
        return _judge_meta(blob_at(repo, commit, path), parent_raw, landing_raw, target_raw)
    if landing_raw in (target_raw, parent_raw):
        return None  # carried by the target, or undone on the coordination branch
    if landing_raw is None:
        return "deleted on the coordination branch, still on the target"
    return "content not on the target"


def unlanded_pre_landing_changes(
    repo: Path,
    *,
    commits: Sequence[str],
    mission_dirs: Sequence[str],
    target_dir: str,
    coord_tip: str,
    target_ref: str,
) -> list[UnlandedPreLandingChange]:
    """Mission-directory changes the foreign *commits* made that the target's committed copy does not hold.

    *mission_dirs* are this Mission's directories on the coordination branch (``kitty-specs/<name>/``, the
    Mission's own name and any composed alias); *target_dir* is its directory on the target. Each path is
    judged at the LIVE coordination tip *coord_tip*, so the refusal clears either way the remedy names: the
    change landed on the target, or reverted on the coordination branch. Paths outside
    them are left to the reconciliation gate, which already refuses unattributable content. A git failure
    raises :class:`~kernel.git.GitCommandError`: the caller refuses rather than reading it as "landed".
    """
    unlanded: list[UnlandedPreLandingChange] = []
    for commit in commits:
        parent = _first_parent(repo, commit)
        for path in _changed_paths(repo, commit, parent):
            prefix = next((p for p in mission_dirs if path.startswith(p)), None)
            if prefix is None:
                continue
            target_path = f"{target_dir}{path[len(prefix) :]}"
            detail = _judge_path(repo, commit=commit, parent=parent, path=path, coord_tip=coord_tip, target_ref=target_ref, target_path=target_path)
            if detail is not None:
                unlanded.append(UnlandedPreLandingChange(commit=commit, path=path, detail=detail))
    return unlanded


__all__ = [
    "foreign_pre_landing_commits",
    "unlanded_pre_landing_changes",
]
