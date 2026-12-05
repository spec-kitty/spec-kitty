"""Mission handle resolver: maps user-supplied handles to canonical mission identity.

Resolution priority (most-specific → least-specific):

1. **Full mission_id** (26-char ULID): exact match on ``meta.json.mission_id``
2. **mid8 prefix** (8 chars): match on ``mission_id[:8]``
3. **Full slug with numeric prefix** (e.g. ``"083-foo-bar"``): directory name match
4. **Human slug** (e.g. ``"foo-bar"`` for ``"083-foo-bar"``, or ``"smoke-test"`` for
   ``"smoke-test-01M6BTQX"``): the slug with any leading ``NNN-`` prefix and this
   Mission's own trailing ``-<mid8>`` removed (:func:`_human_slug_for_index_entry`)
5. **Numeric prefix alone** (e.g. ``"083"``): directory prefix match

If a handle unambiguously identifies one mission at any priority level, it is
returned immediately.  If it matches multiple missions, ``AmbiguousHandleError``
is raised with the full candidate list.  If it matches zero missions at any
level, the resolver falls through to the next level; if all levels are
exhausted without a match, ``MissionNotFoundError`` is raised.

Missions whose ``meta.json`` lacks a ``mission_id`` are silently skipped during
index construction (they cannot be resolved by identity).  To fix such missions,
run ``spec-kitty migrate backfill-identity``.

Selection (:func:`list_missions_for_selection`) uses a wider population than
the index: :func:`is_selectable_mission_dir` (a ``meta.json`` on disk and
:func:`is_mission_dir`), so a git-tracked legacy ``meta.json`` without a
``mission_id`` is listed for the operator to pick, while a folder holding only
a ``spec.md`` is residue in both (#5875).

Implementation note: ``kitty-specs/`` is walked once per ``resolve_mission``
call, except for a handle that names an indexed directory exactly (and is
neither ULID- nor mid8-shaped): the ladder can only return that directory, so
its one ``meta.json`` is read instead of every Mission's
(:func:`_resolve_exact_directory`, #6517). The in-memory index is not cached
across calls (C-005).

``MissionResolver`` port (mission-resolver-port-01KX1C05 WP02, FR-001/FR-005):
this module hosts the two concrete adapters for the ``MissionResolver``
Protocol defined in ``mission_runtime.mission_resolver_port`` — the real
``FsMissionResolver`` (wrapping the walk below) and the in-memory
``FakeMissionResolver`` stub (zero filesystem access, for FS-free tests). The
free ``resolve_mission`` function accepts an optional ``resolver`` so the walk
is injectable at its single call site; existing callers that omit ``resolver``
get exactly the previous behavior via a default-constructed
``FsMissionResolver``. No adapter is cached at module or process scope
(C-005) — each is request-scoped and re-reads ``kitty-specs/`` (or its
in-memory list) on every ``resolve``/``all_missions`` call.
"""

from __future__ import annotations

from specify_cli.core.constants import KITTY_SPECS_DIR
from specify_cli.core.utils import safe_is_dir
import logging
import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from kernel.git import GitCommandError, is_tracked, run_git, tracked_paths
from mission_runtime import MissionResolver
from specify_cli.lanes.branch_naming import human_slug_for_own_mid8, resolve_mid8, strip_numeric_prefix
from specify_cli.mission_metadata import load_meta

_logger = logging.getLogger(__name__)

# NOTE: this module deliberately declares no ``__all__``. The dead-symbol gate
# (``tests/architectural/test_no_dead_symbols.py``) treats an ``__all__`` member
# with no cross-file ``src/`` caller as dead and — critically — never rescues an
# ``__all__`` member via intra-module use. ``FakeMissionResolver`` is green today
# ONLY because it is grandfathered as a *widened* (non-``__all__``) name in
# ``_WIDENED_SCOPE_GRANDFATHERED_470``; promoting it into ``__all__`` would strip
# that rescue and regress a pre-existing public symbol. The selection seam below
# (``MissionListing`` / ``list_missions_for_selection`` /
# ``sole_mission_for_selection`` / ``MISSION_NOT_FOUND_MESSAGE`` /
# ``mission_not_found_message``) is green on its own real cross-file callers in
# ``next_cmd.py`` / ``research.py`` / ``merge.py``; it stays out of ``__all__``
# only to keep the widened-name posture consistent, not for lack of callers.

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_ULID_RE = re.compile(r"^[0-9A-Z]{26}$")
_MID8_RE = re.compile(r"^[0-9A-Z]{8}$")
_PREFIX_RE = re.compile(r"^(\d{3})-")

# Canonical not-found message template (capital ``M``), matching the
# ``materialize.py`` exemplar. This is the SINGLE source the four fixed commands
# (plan, tasks, research, merge fresh/resume) adopt so a bad ``--mission`` handle
# reads identically across them. It is deliberately NOT applied to:
#   * :class:`MissionNotFoundError` -- keeps its FR-005 identity-aware
#     ``spec-kitty migrate backfill-identity`` remediation; collapsing it would
#     regress the identity model.
#   * ``reconcile`` -- its "mission dossier not found" wording is semantically
#     distinct (a dossier, not a mission directory).
#   * ``next``'s explicit-handle path -- its ``_emit_mission_not_found_error``
#     keeps a richer, *quoted* envelope (``Mission not found: '<handle>'`` plus a
#     remediation line). ``next`` was not in the four-command unification scope;
#     it consumes the shared *selection* helpers below, not this string constant.
MISSION_NOT_FOUND_MESSAGE = "Mission not found: {handle}"


def mission_not_found_message(handle: str) -> str:
    """Render the canonical :data:`MISSION_NOT_FOUND_MESSAGE` for *handle*.

    Thin wrapper over the template so callers never re-spell the format string
    (Sonar S1192); the *handle* is inserted verbatim.
    """
    return MISSION_NOT_FOUND_MESSAGE.format(handle=handle)


# ---------------------------------------------------------------------------
# Public data types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResolvedMission:
    """Canonical resolved identity for a single mission.

    Attributes:
        mission_id: Full 26-character ULID string from ``meta.json``.
        mission_slug: Directory name in ``kitty-specs/`` (e.g. ``"083-foo-bar"``).
        feature_dir: Absolute path to the mission directory.
        mid8: First 8 characters of ``mission_id`` (short disambiguator).
    """

    mission_id: str
    mission_slug: str
    feature_dir: Path
    mid8: str


@dataclass(frozen=True)
class MissionListing:
    """One row per existing mission, for selection/discovery surfaces.

    Distinct from :class:`ResolvedMission`: a listing is legacy-tolerant (it
    counts a mission that lacks a ``mission_id`` and so cannot be resolved by
    identity -- but only once :func:`is_selectable_mission_dir` accepts it, so a
    legacy mission must be git-tracked; an untracked id-less ``meta.json`` is
    read-side residue, #5875/#6798), and it carries the human ``friendly_name``
    that :class:`ResolvedMission` does not.

    Attributes:
        mission_slug: Directory name in ``kitty-specs/`` -- the copy-pasteable
            handle.
        mid8: First 8 characters of ``mission_id`` (short disambiguator), or
            ``None`` for a legacy mission whose ``meta.json`` lacks a
            ``mission_id``.
        friendly_name: Human title from ``meta.json``; falls back to
            ``mission_slug`` when absent so a listing never blanks.
    """

    mission_slug: str
    mid8: str | None
    friendly_name: str


class AmbiguousHandleError(Exception):
    """Raised when a handle matches more than one mission.

    Attributes:
        handle: The user-supplied handle that was ambiguous.
        candidates: All missions matched by the handle.
    """

    def __init__(self, handle: str, candidates: list[ResolvedMission]) -> None:
        self.handle = handle
        self.candidates = candidates
        super().__init__(str(self))

    def __str__(self) -> str:
        lines = [
            f'Error: mission handle "{self.handle}" matches multiple missions.',
            "",
            "Candidates:",
        ]
        for c in self.candidates:
            lines.append(f"  {c.mission_slug} (mission_id {c.mission_id}, mid8 {c.mid8})")
        lines.append("")
        lines.append("Re-run with a more specific handle:")
        for c in self.candidates:
            lines.append(f"  spec-kitty <command> --mission {c.mid8}")
            lines.append(f"  spec-kitty <command> --mission {c.mission_slug}")
        lines.append("")
        lines.append("For JSON output of all candidates:")
        lines.append(f"  spec-kitty doctor identity --mission {self.handle} --json")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable error payload for ``--json`` callers."""
        return {
            "error": "MISSION_AMBIGUOUS_SELECTOR",
            "handle": self.handle,
            "candidates": [
                {
                    "mission_id": c.mission_id,
                    "mid8": c.mid8,
                    "slug": c.mission_slug,
                    "feature_dir": str(c.feature_dir),
                }
                for c in self.candidates
            ],
        }


class MissionNotFoundError(Exception):
    """Raised when no mission matches the supplied handle.

    Fail-closed-loud (FR-005): the message always names
    ``spec-kitty migrate backfill-identity`` as a candidate remediation,
    since a cold-miss is indistinguishable, from the resolver's viewpoint,
    from "the mission exists but was silently skipped during indexing because
    its ``meta.json`` lacks a ``mission_id``" (see :func:`_build_index`). There
    is deliberately no ``is None`` / ``or slug`` fallback here — a miss always
    raises.

    Attributes:
        handle: The user-supplied handle that matched nothing.
    """

    def __init__(self, handle: str) -> None:
        self.handle = handle
        super().__init__(
            f'No mission found for handle "{handle}". '
            "If this is a legacy mission whose meta.json lacks a mission_id, "
            "run `spec-kitty migrate backfill-identity` to backfill it."
        )


# ---------------------------------------------------------------------------
# Internal: index construction
# ---------------------------------------------------------------------------


def _iter_mission_dirs(repo_root: Path) -> Iterator[Path]:
    """Yield each ``kitty-specs/`` child directory once, in slug order.

    The SINGLE ``kitty-specs/`` enumeration primitive for this module: both the
    identity index (:func:`_build_index`) and the legacy-tolerant selection
    listing (:func:`list_missions_for_selection`) consume it, so there is no
    second independent scan to drift (or to trip
    ``tests/architectural/test_mission_resolver_walker_gate.py``). Non-directory
    entries (e.g. a stray ``README.md``) are skipped; the population/identity
    predicate is left to each caller.
    """
    specs_dir = repo_root / KITTY_SPECS_DIR
    from specify_cli.missions._read_path_resolver import coord_worktree_mission_names

    names = {entry.name for entry in specs_dir.iterdir() if entry.is_dir()} if specs_dir.exists() else set()
    # FR-061 (#7282): a settled default Mission's PRIMARY partition lives only in the
    # checkout holding its topic branch (the coordination worktree).
    names.update(coord_worktree_mission_names(repo_root))
    for name in sorted(names):
        yield _topic_holder_or(repo_root, specs_dir / name)


def _topic_holder_or(repo_root: Path, entry: Path) -> Path:
    """*entry*, or the topic holder's copy for an unlanded default Mission whose root copy has no meta."""
    from specify_cli.missions._read_path_resolver import default_mission_topic_dir

    if (entry / "meta.json").is_file():
        return entry
    held = default_mission_topic_dir(repo_root, entry)
    return held if held is not None else entry


def iter_kitty_specs_children(repo_root: Path) -> list[Path]:
    """Return the sorted directory children of ``kitty-specs/`` (the doctor audits' one raw walk).

    Shared by ``doctor identity`` (``status.identity_audit.audit_repo`` and
    ``find_duplicate_prefixes``) and ``doctor mission-type``
    (``audit_mission_types``). Unlike :func:`_iter_mission_dirs` it is
    fail-soft: an absent ``kitty-specs/``, or an ``OSError`` while listing it
    (an unreadable ancestor), yields ``[]``, since a read-only, best-effort
    survey must not crash on an unreadable ancestor any more than on an absent
    one (the same posture as ``specify_cli.audit.engine._scan_missions``).
    Entries that are not directories (``README.md``, templates) are skipped,
    and so, per `#3194`, is an entry that cannot be examined at all (most
    commonly ``EACCES`` behind a symlink): it is folded into the SAME "not a
    directory" skip rather than raising or silently vanishing depending on
    interpreter (see ``safe_is_dir``'s docstring for why
    ``Path.is_dir()``/``Path.exists()`` cannot be used here unguarded).
    """
    specs_dir = repo_root / KITTY_SPECS_DIR
    try:
        if not safe_is_dir(specs_dir):
            return []
        entries = sorted(specs_dir.iterdir())
    except OSError:
        return []

    children: list[Path] = []
    for entry in entries:
        try:
            is_dir = safe_is_dir(entry)
        except OSError:
            continue  # unstattable entry: same skip as "not a directory"
        if is_dir:
            children.append(entry)
    return children


_MISSION_MARKER_FILES = ("spec.md", "meta.json")
#: Mission artifacts whose presence keeps a directory out of :func:`is_kitty_specs_residue`.
_MISSION_CONTENT = (*_MISSION_MARKER_FILES, "plan.md", "tasks.md", "tasks", "status.events.jsonl", "status.json", "lanes.json")


def _git_prefix(repo_root: Path) -> str | None:
    """``git rev-parse --show-prefix`` for *repo_root* (``""`` at the toplevel); ``None`` outside a work tree."""
    try:
        result = run_git(repo_root, "rev-parse", "--is-inside-work-tree", "--show-prefix", check=False)
    except GitCommandError as exc:
        if exc.not_run:
            return None  # git is unavailable: callers degrade to the existence rule
        raise
    if result.returncode != 0:
        return None
    lines = result.stdout.decode("utf-8", "replace").split("\n")
    return lines[1] if lines[0].strip() == "true" and len(lines) > 1 else None


def tracked_mission_paths(repo_root: Path) -> frozenset[str] | None:
    """Return every git-tracked path under ``kitty-specs/`` (*repo_root*-relative, ``/``-joined).

    One batch ``git ls-files`` for the whole tree, so :func:`is_mission_dir`
    needs no subprocess per directory. ``kernel.git.tracked_paths`` yields
    toplevel-relative paths, so the ``git rev-parse --show-prefix`` of
    *repo_root* is stripped: a project nested in a larger repository compares
    on the same base as :func:`is_mission_dir`. ``None`` only when *repo_root*
    is not inside a git work tree (or git is unavailable); callers pass it as
    ``tracked=`` and the predicate then degrades to its existence rule. Any
    other git failure propagates.
    """
    try:
        prefix = _git_prefix(repo_root)
        if prefix is None:
            return None
        paths = (str(path) for path in tracked_paths(repo_root, pathspecs=[KITTY_SPECS_DIR]))
        return frozenset(p.removeprefix(prefix) for p in paths)
    except OSError:
        return None


def probe_tracked_mission_paths(repo_root: Path) -> frozenset[str] | None:
    """The ``tracked=`` probe for residue-aware write seams and walkers (#6669): :func:`tracked_mission_paths`, hardened.

    A :class:`GitCommandError` (e.g. a corrupt index) degrades to ``None``
    ("probed, no usable git": the predicate's file-presence mode, never a
    crash) and logs one warning per checkout root and run; a timeout is a real
    failure and is re-raised. Write seams and
    walkers call this once per walk and pass the result as ``tracked=``; the
    lazy branch of :func:`is_kitty_specs_residue` uses it too. Read-only
    reporters (the audit engine, the migration-state scan) deliberately call
    :func:`tracked_mission_paths` directly, so a broken index surfaces to the
    operator as an error rather than as a silently weaker answer.
    """
    try:
        return tracked_mission_paths(repo_root)
    except GitCommandError as exc:
        if exc.timed_out:
            raise
        _warn_probe_degraded(repo_root, exc)
        return None


#: Checkout roots whose degraded probe was already reported in this process (one warning per run).
_DEGRADED_PROBE_ROOTS: set[Path] = set()


def _warn_probe_degraded(repo_root: Path, exc: GitCommandError) -> None:
    """Warn once per checkout root and run that residue checks fell back to file presence (#6669)."""
    key = repo_root.resolve()
    if key in _DEGRADED_PROBE_ROOTS:
        return
    _DEGRADED_PROBE_ROOTS.add(key)
    _logger.warning(
        "git could not list tracked kitty-specs/ paths in %s (%s); residue checks fall back to file presence, "
        "so a folder holding only tasks or status files is treated as a Mission. Repair the git index and re-run.",
        repo_root,
        exc,
    )


def _carries_identity(path: Path) -> bool:
    """True when ``path/meta.json`` parses and holds a non-empty string ``mission_id``."""
    data = load_meta(path, on_malformed="none")
    mission_id = data.get("mission_id") if data else None
    return isinstance(mission_id, str) and bool(mission_id)


def is_mission_dir(path: Path, *, repo_root: Path, tracked: frozenset[str] | None = None) -> bool:
    """Whether the ``kitty-specs/`` child *path* is a Mission rather than residue (#5812).

    A directory holding only untracked or gitignored files (a stray ``*.lock``,
    a deleted Mission's leftovers) is not a Mission. The rule, in order:

    1. ``meta.json`` parses and carries a non-empty ``mission_id`` -> True. A
       fresh ``mission create`` writes this before anything is committed, so a
       genuine uncommitted Mission is never residue; residue never has one.
    2. ``spec.md`` or ``meta.json`` is git-tracked -> True. *tracked* is an
       optional precomputed set from :func:`tracked_mission_paths` (batch use).
       ``tracked=None`` (the default) means "not precomputed": each marker is
       then probed with ``git ls-files``. Note that this differs from
       :func:`is_selectable_mission_dir`, where ``tracked=None`` means "probed,
       no usable git".
    3. Otherwise False.

    Outside a git work tree (or when git is unavailable), rule 2 falls back to
    marker existence (``spec.md`` or ``meta.json`` exists), so a non-git scan
    root never errors out of enumeration. Selection adds a ``meta.json`` on
    disk on top of this rule (:func:`is_selectable_mission_dir`). Any other
    git failure propagates. This is a per-directory test applied to what
    :func:`_iter_mission_dirs` yields, never a second scan.
    """
    return _carries_identity(path) or _markers_tracked(path, repo_root=repo_root, tracked=tracked)


def _markers_tracked(path: Path, *, repo_root: Path, tracked: frozenset[str] | None) -> bool:
    """Rule 2 of :func:`is_mission_dir`: git tracks ``spec.md`` or ``meta.json`` (existence outside git)."""
    try:
        base = repo_root.resolve()
        rels = [(path.resolve() / name).relative_to(base).as_posix() for name in _MISSION_MARKER_FILES]
        if tracked is not None:
            return any(rel in tracked for rel in rels)
        if _git_prefix(base) is None:
            return _markers_exist(path)
        return any(is_tracked(base, rel) for rel in rels)
    except (OSError, ValueError):
        return _markers_exist(path)


class _Unset:
    """Type of :data:`_UNSET`: "the caller passed no ``tracked=`` set" (distinct from ``None``)."""


_UNSET = _Unset()


class TrackedMissionPaths:
    """A per-walk memo of a ``tracked=`` probe for *repo_root* (#5875, NFR-001).

    A walker builds one per walk and hands it to :func:`is_selectable_mission_dir`
    as ``tracked=``. The probe runs only when the first child without an
    identity needs it, and at most once: a walk whose every child carries a
    ``mission_id`` makes no git call at all.

    *probe* picks the posture. The default, :func:`probe_tracked_mission_paths`,
    is the hardened one that Mission selection, the agent candidates and
    ``doctor mission-type`` use: a broken git index degrades to file presence
    with one warning. ``doctor identity`` is a read-only reporter and passes
    ``probe=tracked_mission_paths``, so a broken index raises
    :class:`~kernel.git.GitCommandError` there instead of a weaker answer.
    """

    def __init__(
        self,
        repo_root: Path,
        *,
        probe: Callable[[Path], frozenset[str] | None] = probe_tracked_mission_paths,
    ) -> None:
        self._repo_root = repo_root
        self._probe = probe
        self._value: frozenset[str] | None | _Unset = _UNSET

    def get(self) -> frozenset[str] | None:
        """The tracked set (``None`` for no usable git), probed on the first call only."""
        if isinstance(self._value, _Unset):
            self._value = self._probe(self._repo_root)
        return self._value


def is_selectable_mission_dir(
    path: Path,
    *,
    repo_root: Path,
    tracked: frozenset[str] | None | _Unset | TrackedMissionPaths = _UNSET,
) -> bool:
    """Whether Mission selection lists the ``kitty-specs/`` child *path* (#5875): the read-side Mission test.

    The rule, in order (operator ruling 2026-10-27):

    1. No ``meta.json`` on disk -> False. A folder holding only ``spec.md`` is
       residue, not a Mission, whether git tracks it or not; so is a Mission
       whose ``meta.json`` was deleted on disk.
    2. ``meta.json`` carries a non-empty ``mission_id`` -> True, with no git call.
    3. Otherwise git decides, through *tracked*:

       * a :class:`TrackedMissionPaths` memo: probed here, once per walk, only
         when a child reaches this rule;
       * unset (the default): probed here with :func:`probe_tracked_mission_paths`;
       * a set (the batch result of :func:`tracked_mission_paths`): an id-less
         ``meta.json`` counts only when git tracks ``spec.md`` or ``meta.json``
         (rule 2 of :func:`is_mission_dir`);
       * ``None``: "probed, no usable git" (a non-git root, or git unusable).
         The ``meta.json`` exists, so the existence fallback holds -> True.
         This differs from :func:`is_mission_dir`, where ``tracked=None``
         means "not precomputed, probe each marker".

    A ``meta.json`` that is present but unreadable or not a JSON object
    carries no identity, so rule 3 decides it like an id-less one: residue
    when git tracks no marker (``doctor identity`` reports it as corrupt), a
    Mission otherwise.

    This is stricter than the write-seam rule :func:`is_kitty_specs_residue`,
    deliberately: there a ``spec.md`` on disk keeps the folder out of residue,
    so the upgrade sweep can still repair it; here a ``spec.md`` alone never
    makes a folder selectable. The resolver index (:func:`_index_entry`) is
    stricter still: it needs a ``mission_id``, since it resolves by identity.

    Glossary: ``docs/context/orchestration.md#residue`` (read-side sense).
    """
    if not (path / "meta.json").is_file():
        return False
    if _carries_identity(path):
        return True
    if isinstance(tracked, TrackedMissionPaths):
        tracked = tracked.get()
    elif isinstance(tracked, _Unset):
        tracked = probe_tracked_mission_paths(repo_root)
    if tracked is None:
        return True
    return _markers_tracked(path, repo_root=repo_root, tracked=tracked)


#: The one operator-facing text for a ``kitty-specs/`` residue directory (#6627, #6668); every
#: residue-aware step renders it through :func:`residue_notice`, and :func:`residue_notice_path`
#: parses it back (its regex is derived from this template, so keep exactly one ``{path}``).
#: The remedy names a ``meta.json`` with a ``mission_id`` (#5875): a ``spec.md`` alone no longer
#: makes a folder a Mission for selection.
RESIDUE_NOTICE = (
    "not a Mission (residue directory {path}: no mission_id, and no spec.md or meta.json on disk or in git); "
    "left untouched. To make it a Mission, add a meta.json with a mission_id (for example, re-create it with "
    "`spec-kitty agent mission create`), or remove the folder."
)
_RESIDUE_NOTICE_HEAD, _, _RESIDUE_NOTICE_TAIL = RESIDUE_NOTICE.partition("{path}")
_RESIDUE_NOTICE_RE = re.compile(re.escape(_RESIDUE_NOTICE_HEAD) + r"(?P<path>.+?)" + re.escape(_RESIDUE_NOTICE_TAIL))


def residue_notice(rel_path: str) -> str:
    """Render :data:`RESIDUE_NOTICE` for *rel_path* (POSIX, relative to the checkout being upgraded)."""
    return RESIDUE_NOTICE.format(path=rel_path)


def residue_notice_path(line: str) -> str | None:
    """Return the folder path embedded in a residue-notice *line*, or ``None`` for any other line.

    Tolerates a caller prefix such as ``"<slug>: "`` or ``"Worktree wt1: "``.
    """
    match = _RESIDUE_NOTICE_RE.search(line)
    return match.group("path") if match else None


def _git_aware_mode(tracked: frozenset[str] | None) -> bool:
    """Git-aware mode applies iff git tracks at least one path under ``kitty-specs/``."""
    return bool(tracked)


def is_kitty_specs_residue(
    path: Path,
    *,
    repo_root: Path | None = None,
    tracked: frozenset[str] | None | _Unset = _UNSET,
) -> bool:
    """Whether a write seam must leave the ``kitty-specs/`` child *path* untouched as residue (#6627, #6668).

    The one rule for every seam that writes into (or mints an identity for) a
    directory a ``kitty-specs/`` walker hands it. Cheap checks come first: a
    child of anything but ``kitty-specs/``, or a folder holding ``spec.md`` or
    ``meta.json`` on disk, is never residue and costs no git call.

    Two modes, chosen by *tracked* (the optional batch set of
    :func:`tracked_mission_paths`; computed once when the caller passes none,
    while an explicit ``None`` means the walker already probed and git is
    unusable):

    * **Git-aware** (git tracks at least one path under ``kitty-specs/``): a
      folder is residue when :func:`is_mission_dir` rejects it, whatever else it
      holds. Accepted cost (operator ruling): a committed, pre-identity folder
      with only ``tasks.md`` / ``tasks/`` is residue. A Mission whose tracked
      marker was deleted on disk is still a Mission (``is_mission_dir`` rule 2).
    * **File-presence** (non-git, unusable git, an ignored ``kitty-specs/``, an
      untracked project nested in a parent repository): residue only when none
      of :data:`_MISSION_CONTENT` exists, so legacy and uncommitted Missions stay
      repairable.

    The mode flips on one tracked path: with ``kitty-specs/`` gitignored but one file force-added,
    untracked legacy Missions without ``spec.md`` or ``meta.json`` become residue (accepted residual).

    *repo_root* defaults to the parent of ``kitty-specs/``.

    Glossary: ``docs/context/orchestration.md#residue`` (write-seam sense).
    """
    if path.parent.name != KITTY_SPECS_DIR or _markers_exist(path):
        return False
    root = repo_root if repo_root is not None else path.parent.parent
    if isinstance(tracked, _Unset):
        tracked = probe_tracked_mission_paths(root)
    if _git_aware_mode(tracked):
        return not is_mission_dir(path, repo_root=root, tracked=tracked)
    if any((path / name).exists() for name in _MISSION_CONTENT):
        return False
    # No markers exist here, so an empty set answers exactly as the non-git fallback would, with no git call.
    return not is_mission_dir(path, repo_root=root, tracked=tracked if tracked is not None else frozenset())


def _markers_exist(path: Path) -> bool:
    return any((path / name).exists() for name in _MISSION_MARKER_FILES)


def _index_entry(entry: Path) -> ResolvedMission | None:
    """Return the index row for one ``kitty-specs/`` child, or ``None`` when it is not indexable.

    The single per-directory indexing rule, shared by the full walk
    (:func:`_build_index`) and the exact-directory lookup
    (:func:`_index_entry_named`), so the two can never disagree on whether a
    directory is in the index or on the row it yields.

    A missing, malformed, or non-object ``meta.json`` (e.g. a JSON array) is
    not indexable here rather than crashing the index: per-mission topology
    validation belongs to the consumer (``status.aggregate._read_meta``), which
    fails the *targeted* mission closed with ``MissionMetadataUnavailable``. A
    legacy mission without a ``mission_id`` cannot be resolved by identity;
    the operator runs ``spec-kitty migrate backfill-identity``.
    """
    data = load_meta(entry, on_malformed="none")
    if data is None:
        return None
    mission_id: str | None = data.get("mission_id") or None
    if not mission_id:
        return None
    return ResolvedMission(
        mission_id=mission_id,
        mission_slug=entry.name,
        feature_dir=entry,
        mid8=resolve_mid8(entry.name, mission_id=mission_id),
    )


def _build_index(repo_root: Path) -> list[ResolvedMission]:
    """Walk ``kitty-specs/`` and return a list of indexable missions.

    Directories :func:`_index_entry` declines (no ``meta.json``, a malformed
    or non-object one, or no ``mission_id``) are silently skipped, as are
    non-directory entries (e.g. ``README.md``).
    """
    missions: list[ResolvedMission] = []
    for entry in _iter_mission_dirs(repo_root):
        row = _index_entry(entry)
        if row is not None:
            missions.append(row)
    return missions


def _index_entry_named(repo_root: Path, name: str) -> ResolvedMission | None:
    """Return the index row :func:`_build_index` would hold for the directory called exactly *name*.

    ``None`` when no ``kitty-specs/`` child carries that exact name, when it
    is not a directory, or when :func:`_index_entry` declines it. Membership
    is checked against the directory listing, not with ``exists()``: on a
    case-insensitive filesystem ``kitty-specs/FOO`` exists when the directory
    is ``foo``, but the walk compares ``entry.name`` exactly and would not
    match it. A *name* that is not a single path segment (``..``, ``a/b``)
    is never a listing entry, so it never matches either. Reads one
    ``meta.json``, never the whole tree.
    """
    specs_dir = repo_root / KITTY_SPECS_DIR
    try:
        if name not in os.listdir(specs_dir):
            return None
    except OSError:
        return None
    entry = specs_dir / name
    return _index_entry(entry) if entry.is_dir() else None


# ---------------------------------------------------------------------------
# Public selection/discovery seam (mission-handle-resolution WP01, FR-006/012)
# ---------------------------------------------------------------------------


def list_missions_for_selection(main_repo: Path) -> list[MissionListing]:
    """List every existing Mission for selection/discovery, legacy included.

    The population rule is :func:`is_selectable_mission_dir`: a ``meta.json``
    exists on disk **and** :func:`is_mission_dir` accepts the directory (#5875).
    The agent-layer ``_list_mission_spec_candidates`` uses the SAME predicate,
    so ``next`` and plan/tasks never disagree on the count. A folder with only
    a ``spec.md`` is residue and is not listed. A legacy ``meta.json`` without
    a ``mission_id`` is listed when git tracks it (or on a non-git root), unlike
    :meth:`FsMissionResolver.all_missions`, whose index requires an identity
    because it resolves by ``mission_id``. Git is probed lazily, at most once
    per call, and not at all when every candidate carries a ``mission_id``
    (:class:`TrackedMissionPaths`); a broken git index degrades to file
    presence (:func:`probe_tracked_mission_paths`) instead of failing selection.

    ``mission_id`` / ``mid8`` / ``friendly_name`` are read best-effort via
    :func:`load_meta` (tolerating a missing, malformed, or non-object
    ``meta.json``); ``mid8`` is ``None`` when no ``mission_id`` can be
    authoritatively derived, and ``friendly_name`` falls back to the slug so a
    listing never blanks. Ordering is deterministic (by ``mission_slug``) via
    :func:`_iter_mission_dirs`.

    Args:
        main_repo: Repository root containing the ``kitty-specs/`` tree.

    Returns:
        The Mission listings in ``mission_slug`` order; empty when
        ``kitty-specs/`` is absent or holds no selectable directory.
    """
    listings: list[MissionListing] = []
    tracked = TrackedMissionPaths(main_repo)
    for entry in _iter_mission_dirs(main_repo):
        if not is_selectable_mission_dir(entry, repo_root=main_repo, tracked=tracked):
            continue
        data = load_meta(entry, on_malformed="none") or {}
        # A syntactically valid meta.json can carry a non-string ``mission_id``
        # (e.g. a JSON number); guard the type so ``resolve_mid8``'s ``len()``
        # never crashes discovery for the whole repo over one odd file. This
        # keeps the ``str | None`` annotation honest.
        raw_mission_id = data.get("mission_id")
        mission_id: str | None = raw_mission_id if isinstance(raw_mission_id, str) else None
        mid8 = resolve_mid8(entry.name, mission_id=mission_id) or None
        friendly_raw = data.get("friendly_name")
        friendly_name = str(friendly_raw) if friendly_raw else entry.name
        listings.append(MissionListing(mission_slug=entry.name, mid8=mid8, friendly_name=friendly_name))
    return listings


def sole_mission_for_selection(main_repo: Path) -> str | None:
    """Return the sole mission's slug, or ``None`` for zero or more than one.

    FR-004 convention: a command with a missing ``--mission`` may auto-select
    when exactly one mission exists, but must NEVER silently pick among
    several. Thin over :func:`list_missions_for_selection` so every consumer
    (``next`` and the plan/tasks/merge gates) shares one population definition
    (:func:`is_selectable_mission_dir`): a spec.md-only residue folder neither
    blocks nor wins the auto-select.
    """
    listings = list_missions_for_selection(main_repo)
    if len(listings) == 1:
        return listings[0].mission_slug
    return None


# ---------------------------------------------------------------------------
# Internal: form classifiers
# ---------------------------------------------------------------------------


def _is_full_ulid(handle: str) -> bool:
    """Return True if the handle looks like a full 26-char ULID."""
    return bool(_ULID_RE.match(handle))


def _is_mid8(handle: str) -> bool:
    """Return True if the handle looks like a mid8 (8 uppercase alphanumeric chars)."""
    return bool(_MID8_RE.match(handle))


def _is_numeric_prefix(handle: str) -> bool:
    """Return True if the handle is a pure digit string (e.g. '083')."""
    return handle.isdigit()


# ---------------------------------------------------------------------------
# Internal: handle-form folds
# ---------------------------------------------------------------------------


def _human_slug_for_index_entry(mission: ResolvedMission) -> str:
    """Return the human slug a composed ``<human-slug>-<mid8>`` directory name implies.

    A Mission created today is named ``<human-slug>-<mid8>`` (#6278), so its
    directory name carries two decorations a human does not type: any legacy
    ``NNN-`` prefix and the trailing mid8. This folds both away, using only the
    fields already in the index (:attr:`ResolvedMission.mission_slug` and
    :attr:`ResolvedMission.mid8`) — no extra ``meta.json`` read.

    The mid8 tail is stripped **only when it is this Mission's own**
    ``mission_id[:8]``, mirroring
    :func:`~specify_cli.lanes.branch_naming._human_slug_for_mid8_branch` for
    branch composition: a coincidental eight-character tail is not an identity
    marker, so ``smoke-test-01M6BTQX`` whose ``mission_id`` starts
    ``01ZZZZZZ`` keeps ``smoke-test-01M6BTQX`` as its human slug and
    ``smoke-test`` names nothing.

    Examples:
        ``smoke-test-01M6BTQX`` (mid8 ``01M6BTQX``) -> ``smoke-test``
        ``083-foo-bar`` (no mid8 tail)            -> ``foo-bar``
        ``foo-bar-01M6BTQX`` (mid8 ``01ZZZZZZ``)  -> ``foo-bar-01M6BTQX``
    """
    return human_slug_for_own_mid8(mission.mission_slug, mission.mid8)


# ---------------------------------------------------------------------------
# Public resolver
# ---------------------------------------------------------------------------


def _resolve_from_index(handle: str, missions: list[ResolvedMission]) -> ResolvedMission:
    """Resolve ``handle`` against an already-built in-memory mission index.

    This is the priority ladder shared by :class:`FsMissionResolver` (over a
    fresh ``_build_index`` walk) and :class:`FakeMissionResolver` (over a
    caller-supplied in-memory list) — the single fail-closed-loud resolution
    algorithm (FR-005), independent of where ``missions`` came from.

    Resolution priority (see module docstring):
    1. Full mission_id (26-char ULID)
    2. mid8 prefix (8 chars of upper alphanumeric)
    3. Full slug with numeric prefix (directory name)
    4. Human slug: the directory name without its ``NNN-`` prefix and without
       this Mission's own trailing ``-<mid8>``
    5. Numeric prefix alone (all-digits handle)

    Raises:
        AmbiguousHandleError: The handle matches more than one mission.
        MissionNotFoundError: The handle matches no mission.
    """
    # ------------------------------------------------------------------
    # Priority 1: Full mission_id (exact 26-char ULID)
    # ------------------------------------------------------------------
    if _is_full_ulid(handle):
        matches = [m for m in missions if m.mission_id == handle]
        return _resolve_or_raise(handle, matches)

    # ------------------------------------------------------------------
    # Priority 2: mid8 prefix (8 uppercase alphanum chars)
    # Note: also catches shorter unique prefixes (partial mid8) via startswith.
    # ------------------------------------------------------------------
    if _is_mid8(handle):
        matches = [m for m in missions if m.mission_id.startswith(handle)]
        return _resolve_or_raise(handle, matches)

    # ------------------------------------------------------------------
    # Priority 3: Full slug with numeric prefix (e.g. "083-foo-bar")
    # ------------------------------------------------------------------
    matches = [m for m in missions if m.mission_slug == handle]
    if matches:
        return _resolve_or_raise(handle, matches)

    # ------------------------------------------------------------------
    # Priority 4: Human slug, i.e. the slug without its ``NNN-`` prefix and
    # without this Mission's own trailing ``-<mid8>`` (e.g. "foo-bar" for
    # "083-foo-bar", and "smoke-test" for "smoke-test-01M6BTQX"). #6278:
    # two Missions sharing a human slug still raise AmbiguousHandleError. The
    # prefix-only form ("foo-bar-01M6BTQX" for "083-foo-bar-01M6BTQX") keeps
    # resolving, as it did before the mid8 fold.
    # ------------------------------------------------------------------
    if not _is_numeric_prefix(handle):
        human_matches = [m for m in missions if handle in {strip_numeric_prefix(m.mission_slug), _human_slug_for_index_entry(m)}]
        if human_matches:
            return _resolve_or_raise(handle, human_matches)

    # ------------------------------------------------------------------
    # Priority 5: Numeric prefix (all-digits string, e.g. "083")
    # ------------------------------------------------------------------
    if _is_numeric_prefix(handle):
        prefix_matches = [
            m
            for m in missions
            if _PREFIX_RE.match(m.mission_slug) and _PREFIX_RE.match(m.mission_slug).group(1) == handle  # type: ignore[union-attr]
        ]
        return _resolve_or_raise(handle, prefix_matches)

    raise MissionNotFoundError(handle)


def _resolve_exact_directory(repo_root: Path, handle: str) -> ResolvedMission | None:
    """Answer the priority ladder for a handle that names an indexed directory exactly, without the walk.

    When *handle* is neither ULID- nor mid8-shaped, priorities 1 and 2 of
    :func:`_resolve_from_index` do not apply, and priority 3 matches the index
    rows whose ``mission_slug`` (the directory name) equals *handle*. Directory
    names are unique, so that is at most one row, and when the directory is
    indexed it is exactly one: the ladder returns it before priorities 4 and 5
    are consulted, and it can raise neither ``AmbiguousHandleError`` nor
    ``MissionNotFoundError``. This returns that same row by reading the one
    ``meta.json`` instead of every Mission's (#6517: a project-wide read
    resolves each Mission by its directory name, which made it O(N^2)).

    ``None`` means "not decided here": the caller runs the full walk, so every
    other handle form (and an unindexed directory, whose handle may still match
    another Mission at priority 4 or 5) keeps the walk's answer, ambiguity
    errors included.
    """
    if _is_full_ulid(handle) or _is_mid8(handle):
        return None
    return _index_entry_named(repo_root, handle)


# ---------------------------------------------------------------------------
# MissionResolver port adapters (mission-resolver-port-01KX1C05 WP02)
# ---------------------------------------------------------------------------


class FsMissionResolver:
    """Real :class:`~mission_runtime.MissionResolver` adapter.

    Wraps the existing ``kitty-specs/`` walk (:func:`_build_index`) and the
    priority-ladder resolution (:func:`_resolve_from_index`). Bound to a
    single ``repo_root`` at construction so callers pass only the handle.

    Request-scoped: every call to :meth:`resolve` / :meth:`all_missions`
    reads ``kitty-specs/`` afresh — there is no module or process-level cache
    (C-005); an instance may be reused across calls within one request without
    changing this contract, since nothing is memoized. :meth:`resolve` reads
    only the named directory's ``meta.json`` when the handle names an indexed
    directory exactly (:func:`_resolve_exact_directory`) and walks the whole
    tree otherwise.
    """

    def __init__(self, repo_root: Path) -> None:
        self._repo_root = repo_root

    def resolve(self, handle: str) -> ResolvedMission:
        """Resolve ``handle`` via a fresh read of ``kitty-specs/``.

        An exact indexed directory name is answered from that directory alone;
        every other handle walks the whole tree (:func:`_resolve_exact_directory`).

        Raises:
            AmbiguousHandleError: The handle matches more than one mission.
            MissionNotFoundError: The handle matches no mission. The error
                message names ``spec-kitty migrate backfill-identity`` for
                legacy missions missing ``mission_id``.
        """
        exact = _resolve_exact_directory(self._repo_root, handle)
        if exact is not None:
            return exact
        return _resolve_from_index(handle, _build_index(self._repo_root))

    def all_missions(self) -> list[ResolvedMission]:
        """Return every identity-bearing mission found by a fresh walk.

        Missions whose ``meta.json`` lacks a ``mission_id`` are silently
        skipped, exactly as :func:`_build_index` does today (C-001) — this
        preserves ``status/identity_audit.py``'s separate, non-routed walk as
        the only surface that finds them.
        """
        return _build_index(self._repo_root)


class WalkOnceMissionResolver:
    """Request-scoped :class:`~mission_runtime.MissionResolver` that walks ``kitty-specs/`` at most once.

    Resolves exactly like :class:`FsMissionResolver` -- the exact-directory
    short-circuit (:func:`_resolve_exact_directory`) first, then the priority
    ladder (:func:`_resolve_from_index`) -- but memoizes the full walk
    (:func:`_build_index`) for the lifetime of the instance, which the port
    permits ("Instance-lifetime memoization is permitted", C-005). There is no
    module or process-level cache: construct one per read-only request that
    resolves many handles over a tree it does not change (e.g. the
    cross-mission retrospective summary, #6788), and drop it with the request.
    A Mission created after the first walk is not seen by that instance.

    The root is anchored like every status read: a lane worktree root is
    re-anchored to the main worktree root (``canonical_status_read_root``,
    #6466), exactly as ``candidate_feature_dir_for_mission`` anchors the fresh
    resolver it builds when none is passed, so a lane's fork-time copy of
    ``kitty-specs/`` is never walked. The anchoring runs on first use, not at
    construction, so an instance that is never asked anything never reads the
    worktree registry (and never raises ``WorktreeRegistryUnavailable``).
    """

    def __init__(self, repo_root: Path) -> None:
        self._requested_root = repo_root
        self._anchored_root: Path | None = None
        self._index: list[ResolvedMission] | None = None

    def _root(self) -> Path:
        if self._anchored_root is None:
            # Late import: ``missions._read_path_resolver`` imports this module.
            from specify_cli.missions._read_path_resolver import canonical_status_read_root

            self._anchored_root = canonical_status_read_root(self._requested_root)
        return self._anchored_root

    def _walked(self) -> list[ResolvedMission]:
        if self._index is None:
            self._index = _build_index(self._root())
        return self._index

    def resolve(self, handle: str) -> ResolvedMission:
        """Resolve ``handle`` as :meth:`FsMissionResolver.resolve` does, walking at most once per instance."""
        exact = _resolve_exact_directory(self._root(), handle)
        if exact is not None:
            return exact
        return _resolve_from_index(handle, self._walked())

    def all_missions(self) -> list[ResolvedMission]:
        """Return every identity-bearing mission from this instance's single walk."""
        return list(self._walked())


class FakeMissionResolver:
    """In-memory :class:`~mission_runtime.MissionResolver` stub.

    Constructed from a caller-supplied list of canonical-shaped
    :class:`ResolvedMission` fixtures. Performs **zero** filesystem access,
    enabling FS-free tests of consumers built against the ``MissionResolver``
    Protocol (NFR-001) — including with no ``kitty-specs/`` tree present at
    all.

    Applies the same fail-closed-loud priority ladder as
    :class:`FsMissionResolver` (:func:`_resolve_from_index`): ambiguous
    handles raise :class:`AmbiguousHandleError`; cold-misses raise
    :class:`MissionNotFoundError`.
    """

    def __init__(self, missions: list[ResolvedMission]) -> None:
        self._missions = list(missions)

    def resolve(self, handle: str) -> ResolvedMission:
        """Resolve ``handle`` against the in-memory fixture list."""
        return _resolve_from_index(handle, self._missions)

    def all_missions(self) -> list[ResolvedMission]:
        """Return the in-memory fixture list, unfiltered (already canonical)."""
        return list(self._missions)


def resolve_mission(
    handle: str,
    repo_root: Path,
    *,
    resolver: MissionResolver | None = None,
    discover_root_less: bool = True,
) -> ResolvedMission:
    """Resolve a user-supplied handle to a canonical mission.

    This is the single injection site for the ``MissionResolver`` port
    (mission-resolver-port-01KX1C05 WP02): callers that pass no ``resolver``
    get exactly the previous behavior (a fresh :class:`FsMissionResolver` over
    ``repo_root``); callers threading a resolver (e.g. a
    :class:`FakeMissionResolver` in a test) get theirs instead.

    Args:
        handle: A mission handle in any supported form (see module docstring
            for the full priority ladder).
        repo_root: Absolute path to the repository root. Ignored when
            ``resolver`` is supplied (the resolver owns its own scope).
        resolver: Optional :class:`~mission_runtime.MissionResolver` to
            delegate to. Defaults to a fresh ``FsMissionResolver(repo_root)``.
        discover_root_less: On a miss, look for a covered explicit Mission with
            no root copy (#7980; one ``git for-each-ref``). ``False`` raises the
            plain miss instead, for a caller that can never be asked about such
            a Mission (the owned-checkout probe).

    Returns:
        The uniquely resolved :class:`ResolvedMission`.

    Raises:
        AmbiguousHandleError: The handle matches more than one mission.
        MissionNotFoundError: The handle matches no mission.
    """
    active_resolver: MissionResolver = resolver or FsMissionResolver(repo_root)
    # The Protocol return type is the structural ResolvedMissionLike (D-Q2):
    # mission_runtime cannot reference this module's concrete ResolvedMission.
    # Every MissionResolver implementation in this codebase is defined in this
    # module and is known, by this module's own construction, to return
    # ResolvedMission.
    if resolver is not None:
        return cast(ResolvedMission, active_resolver.resolve(handle))
    try:
        resolved = cast(ResolvedMission, active_resolver.resolve(handle))
    except AmbiguousHandleError:
        raise
    except MissionNotFoundError:
        if not discover_root_less:
            raise
        return _resolve_root_less_explicit(handle, repo_root)
    return _with_explicit_holder(resolved, repo_root)


def _with_explicit_holder(resolved: ResolvedMission, repo_root: Path) -> ResolvedMission:
    """*resolved*, its ``feature_dir`` moved to the holder for a covered explicit Mission held elsewhere (#7980, A6).

    Only the matched row is probed, never the index build (NFR-001: a lookup of an uncovered
    Mission costs no git call).
    """
    from specify_cli.missions.planning_branch_holder import held_dir_for_root_copy

    held = held_dir_for_root_copy(repo_root, resolved.feature_dir)
    return resolved if held is None else replace(resolved, feature_dir=held)


def _resolve_root_less_explicit(handle: str, repo_root: Path) -> ResolvedMission:
    """The lookup miss path for a covered explicit Mission with no root copy (#7980, C1).

    Its holder's row when another checkout holds its planning branch; otherwise
    :class:`~specify_cli.missions.planning_branch_holder.PlanningBranchNotCheckedOutError`, a
    :class:`MissionNotFoundError` carrying ``PLANNING_CHECKOUT_MISSING``. Any other miss raises
    the plain :class:`MissionNotFoundError`, as before.
    """
    from specify_cli.missions.planning_branch_holder import HolderKind, PlanningBranchNotCheckedOutError, root_less_match

    match = root_less_match(repo_root, handle)
    if match is None:
        raise MissionNotFoundError(handle)
    dir_name, verdict = match
    if verdict.kind is HolderKind.HELD and verdict.held_dir is not None:
        row = _index_entry(verdict.held_dir)
        if row is not None:
            return row
    raise PlanningBranchNotCheckedOutError(handle, dir_name, verdict)


# ---------------------------------------------------------------------------
# Internal: resolve-or-raise helper
# ---------------------------------------------------------------------------


def _resolve_or_raise(handle: str, matches: list[ResolvedMission]) -> ResolvedMission:
    """Return the single match, raise on zero or multiple matches."""
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise AmbiguousHandleError(handle, matches)
    raise MissionNotFoundError(handle)
