"""Single metadata writer API for all meta.json operations.

This module is the canonical entry point for reading, validating, and writing
mission metadata (``meta.json``).  All mutation helpers go through
:func:`write_meta`, which enforces validation, a standard serialization
format, and atomic writes.

Standard format::

    json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True) + "\\n"

Atomic writes use ``tempfile.mkstemp`` + ``os.replace`` so the file is
always either the old version or the new version, never a partial write.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

from kernel.clock import now_utc_iso
from kernel.git_anchor import AnchorKind, GitAnchor, find_git_anchor
from kernel.git import GitCommandError, blob_at, is_tracked, refuses_ownership, run_git
from kernel.meta_decode import MetaDecodeError, decode_meta
from mission_runtime import resolve_mid8
from specify_cli.core.atomic import atomic_write
from specify_cli.core.paths import safe_mission_slug
from specify_cli.meta_keys import (
    COORDINATION_BRANCH_KEY,
    FLATTENED_KEY,
    MISSION_BASE_SHA_KEY,
    TOPOLOGY_DECISION_KEY,
    TOPOLOGY_KEY,
    TOPOLOGY_SETTLED_KEY,
)

# Hoisted S1192 literals (campsite #1970) -- the meta.json filename and the two
# decode encodings appear across this module and the legacy contracts it absorbs.
META_FILENAME: str = "meta.json"
_UTF8: str = "utf-8"
_UTF8_SIG: str = "utf-8-sig"  # Default decode of the canonical readers -- BOM-tolerant (#7445).
_HEAD: str = "HEAD"

#: Why git could not answer what it holds for a Mission's ``meta.json`` (#7131). One cause per
#: refusal shape, so the one shared notice can name the repair class instead of guessing.
#: ``"anchor"`` and ``"git-not-run"`` come from the ``.git`` classifier (#7262): a ``.git`` that is
#: neither a repository nor harmless residue, and a git that could not be started at all while a
#: repository sits above the folder.
UnreadableReason = Literal["repository", "ownership", "objects", "anchor", "git-not-run"]


def baseline_slug_fields(slug: str) -> dict[str, str]:
    """The slug-derived ``meta.json`` fields of a baseline Mission (FR-012).

    The one owner of that shape: the upgrade baseline builder fills blanks from
    it and the audit's fabricated-identity classifier compares against it.
    ``mission_number`` is the numeric prefix as text or ``""``; ``friendly_name``
    is the slug tail with ``-`` replaced by spaces, or the slug itself.
    """
    number, _, tail = slug.partition("-")
    return {
        "mission_number": number if number.isdigit() else "",
        "slug": slug,
        "mission_slug": slug,
        "friendly_name": tail.replace("-", " ").strip() or slug,
    }


# Malformed-JSON policy for :func:`load_meta` (FR-006a). One of:
#   "raise" -- raise ValueError (canonical contract (a)).
#   "empty" -- swallow and return ``{}`` (silent contract (c)).
#   "none"  -- swallow and return ``None``.
OnMalformed = Literal["raise", "empty", "none"]


# ---------------------------------------------------------------------------
# TypedDict definitions (for static type checking / documentation only)
# ---------------------------------------------------------------------------


class MissionMetaRequired(TypedDict):
    """Required fields -- always present in a valid meta.json.

    Note: ``mission_number`` is stored as ``int | null`` in meta.json
    (per FR-044).  This TypedDict uses ``str`` for backward-compatibility
    documentation only; the actual runtime type is ``int | None``.
    """

    slug: str
    mission_slug: str
    friendly_name: str
    mission_type: str
    target_branch: str
    created_at: str


class MissionMetaOptional(TypedDict, total=False):
    """Optional fields -- present only after specific operations."""

    purpose_tldr: str
    purpose_context: str
    vcs: str
    vcs_locked_at: str
    accepted_at: str
    accepted_by: str
    acceptance_mode: str
    accepted_from_commit: str
    accept_commit: str
    acceptance_history: list[dict[str, Any]]
    merged_at: str
    merged_by: str
    merged_into: str
    merged_strategy: str
    merged_push: bool
    merged_commit: str
    merge_history: list[dict[str, Any]]
    documentation_state: dict[str, Any]
    origin_ticket: dict[str, Any]
    source_description: str
    mission_branch: str
    change_mode: str
    retain_branches: bool
    retain_worktrees: bool
    commit_to_target: bool
    # #5298 (ADR 2026-10-04-1): "none" waives the contracts/ deliverable path
    # convention in strict accept; read only by
    # ``core.paths.read_contracts_waiver_from_meta`` (fail-closed).
    contracts: str
    contracts_rationale: str
    # #7566 (Mission path-conventions-per-type-01M7VRQM): "waived" makes the
    # Mission's path-convention misses advisory on every accept path; read only
    # by ``core.paths.read_path_conventions_waiver_from_meta`` (fail-closed).
    path_conventions: str
    path_conventions_rationale: str
    # S7 #7282 (ADR 2026-11-06-3 Decision 4): topology provenance. Absent
    # ``topology_source`` means a legacy, settled Mission.
    topology_source: str
    topology_settled: bool
    topology_decision: dict[str, Any]
    create_return_branch: str
    # #7560: the commit the Mission branch was cut from, write-once at create/mint.
    mission_base_sha: str
    # #7692: ``consolidate --target <b> --retarget`` provenance, newest last, bounded by
    # ``HISTORY_CAP``: ``{"from", "to", "actor", "at", "reason"}``.
    retarget_history: list[dict[str, str]]


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REQUIRED_FIELDS: frozenset[str] = frozenset(MissionMetaRequired.__annotations__)
HISTORY_CAP: int = 20
VALID_CHANGE_MODES: frozenset[str] = frozenset({"bulk_edit"})
_MISSION_NUMBER_PATTERN = re.compile(r"^(?P<number>\d+)-")
_PURPOSE_FIELDS: tuple[str, str] = ("purpose_tldr", "purpose_context")


@dataclass(frozen=True, slots=True)
class MissionIdentity:
    """Canonical machine-facing mission identity fields.

    ``mission_number`` is ``int | None``:
    - ``None``  — pre-merge mission (no number assigned yet; FR-044)
    - ``int``   — post-merge mission (dense display number assigned at merge)

    Legacy missions stored as strings (``"042"``) are coerced to ``int`` by
    the reader (``resolve_mission_identity``).  The write path always emits
    ``null`` or an integer, never a string sentinel (FR-044, T008).
    """

    mission_slug: str
    mission_number: int | None
    mission_type: str
    mission_id: str | None = None  # Canonical identity per ADR b85116ed. None only for pre-3.1.1 missions.


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    """Current UTC time in ISO 8601."""
    return now_utc_iso()


def mission_number_from_slug(mission_slug: str) -> int | None:
    """Extract the numeric mission prefix from a mission slug when present.

    Returns the prefix as an ``int`` if the slug starts with ``NNN-``,
    or ``None`` if no numeric prefix is found.

    Examples:
        "083-foo-bar" -> 83
        "foo-bar"     -> None
    """
    match = _MISSION_NUMBER_PATTERN.match(str(mission_slug).strip())
    if match is None:
        return None
    raw = match.group("number")
    try:
        return int(raw.lstrip("0") or "0") or int(raw)
    except ValueError:
        return None


def _coerce_mission_number(raw: object) -> int | None:
    """Coerce a raw meta.json ``mission_number`` value to ``int | None``.

    Canonical coercion matrix (T008 / FR-044):

    - ``None``, ``""`` (missing or empty)   → ``None``
    - ``int``                                → pass through
    - ``str`` that parses as positive int    → ``int`` (leading zeros stripped)
    - ``str`` "pending", "unassigned", "TBD" → ``ValueError``
    - ``str`` not parseable as int           → ``ValueError``
    - ``float``, ``list``, etc.              → ``TypeError``
    """
    _SENTINEL_STRINGS = frozenset({"pending", "unassigned", "TBD"})

    if raw is None:
        return None
    if isinstance(raw, bool):
        # bool is a subclass of int, but a bool mission_number is a bug
        raise TypeError(f"meta.json mission_number must be int or null, got bool {raw!r}.")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        if not raw.strip():
            # empty or whitespace-only string → None
            return None
        if raw.strip() in _SENTINEL_STRINGS:
            raise ValueError(f"meta.json mission_number must be int or null, got {raw!r}. Run `spec-kitty migrate backfill-identity` to migrate.")
        try:
            stripped = raw.strip().lstrip("0")
            return int(stripped) if stripped else 0
        except ValueError:
            raise ValueError(f"meta.json mission_number must be int or null, got {raw!r}. Run `spec-kitty migrate backfill-identity` to migrate.") from None
    raise TypeError(f"meta.json mission_number must be int, str, or null, got {type(raw).__name__!r}.")


def mission_identity_fields(
    mission_slug: str,
    mission_number: int | str | None = None,
    mission_type: str | None = None,
) -> dict[str, str]:
    """Normalize canonical mission identity fields for machine-facing payloads.

    Converts ``mission_number`` to a display string at the payload boundary.
    ``None`` becomes ``""``; integers are formatted as their decimal string
    representation (no leading-zero padding — that is display-layer choice).
    """
    resolved_slug = str(mission_slug).strip()
    # Stringify mission_number at the display boundary
    if isinstance(mission_number, int):
        resolved_number: str = str(mission_number)
    else:
        resolved_number = str(mission_number or "").strip()
    # Fall back to slug-derived prefix if no number provided
    if not resolved_number:
        slug_number = mission_number_from_slug(resolved_slug)
        resolved_number = str(slug_number) if slug_number is not None else ""
    # rc3 M5 (FR-003/AC-3): the identity payload carries the mission's TRUE type
    # or neutral typeless ("") — it does NOT re-mask a typeless/legacy-only
    # mission back to "software-dev". This normalizer is on the machine-facing
    # read/serialize path (context/status/acceptance/merge/decision payloads);
    # re-defaulting here would silently defeat the reader convergence one layer
    # downstream (and regress a pre-backfill legacy-only mission from its real
    # type to software-dev). Callers degrade on typeless at their own boundary.
    resolved_type = str(mission_type or "").strip()
    return {
        "mission_slug": resolved_slug,
        "mission_number": resolved_number,
        "mission_type": resolved_type,
    }


def _recorded_mission_type(meta: Mapping[str, Any]) -> str | None:
    """The mission type as ``meta.json`` records it, or ``None`` when typeless.

    This is persisted Mission information, read by the module that owns Mission
    metadata: the canonical ``mission_type`` field, whitespace-stripped; absent,
    blank and non-string values are ``None``. It applies no default and does
    not consult the legacy ``mission`` field.

    ``charter.activation.mission_type_key.read_mission_type`` states the same
    rule for governance readers. This module does not import it: the only door
    to it is the activation seam, which loads the whole activation layer and
    reads the built-in pack, and ``specify_cli.status`` imports this module.
    ``tests/architectural/test_mission_type_reader_invariants.py`` holds the two
    readers to the same answer for every case.
    """
    raw = meta.get("mission_type")
    if not isinstance(raw, str):
        return None
    return raw.strip() or None


def resolve_mission_identity(feature_dir: Path) -> MissionIdentity:
    """Resolve canonical mission identity fields from a mission directory.

    Reads ``meta.json`` and coerces ``mission_number`` to ``int | None``
    using the legacy coercion rule (T008):

    - Stored as JSON null   → ``None``
    - Stored as JSON int    → ``int``
    - Stored as string "042" → ``42`` (leading zeros stripped)
    - Stored as "pending" / sentinel → raises ``ValueError``

    A missing meta.json degrades to an empty identity (legacy-tolerant,
    unchanged). A CORRUPT meta.json raises the typed ``MissionMetaReadError``
    (FR-007 route) instead of the raw ``ValueError`` that used to leak from
    this module's own ``load_meta`` call.
    """
    return mission_identity_from_meta(_load_meta_fail_closed(feature_dir) or {}, feature_dir.name)


def mission_identity_from_meta(meta: dict[str, Any], directory_name: str) -> MissionIdentity:
    """:func:`resolve_mission_identity` for a ``meta.json`` mapping already in hand (a blob read from a ref)."""
    raw_number = meta.get("mission_number")
    mission_number: int | None = _coerce_mission_number(raw_number)

    # FR-009 chokepoint (IC-05): meta.json's ``mission_slug`` is UNTRUSTED and is
    # consumed by ``status/views.py:_stale_check_slug`` and the ``status/lifecycle.py``
    # empty-event-slug fallback, both of which join it into ``derived/<slug>/`` and
    # ``mkdir``/write. A hostile ``"../../../../evil"`` slug would escape the derived
    # root via this live write-path (the #2036 reducer seam covers only the event
    # slug, not this meta read). Route through the canonical fail-closed seam (C-002):
    # a valid slug passes through unchanged (display preserved); an unsafe slug
    # downgrades to the trusted ``feature_dir.name``.
    raw_slug = meta.get("mission_slug") or meta.get("slug")
    raw_slug_str = str(raw_slug) if raw_slug is not None else None
    resolved_slug = safe_mission_slug(raw_slug_str, directory_name)
    # rc3 M5 (FR-002/FR-003): canonical field only via the one shared reader —
    # the legacy `mission` fallback and the silent `software-dev` default are
    # retired. A typeless mission resolves to "" (neutral); callers degrade at
    # their own boundary. The machine-facing `mission_identity_fields` normalizer
    # (above) no longer re-masks that neutral result to "software-dev" either.
    resolved_type = _recorded_mission_type(meta) or ""

    return MissionIdentity(
        mission_slug=resolved_slug,
        mission_number=mission_number,
        mission_type=resolved_type,
        mission_id=meta.get("mission_id"),  # None if not present (legacy mission)
    )


# ---------------------------------------------------------------------------
# Core read / validate / write
# ---------------------------------------------------------------------------


def _absorbed_missing(on_malformed: OnMalformed) -> dict[str, Any] | None:
    """Return value for an *allowed* missing file, matched to *on_malformed*.

    The silent contract (c) absorbs both missing and malformed to ``{}``; the
    canonical/none contracts absorb a missing file to ``None``.  Keeping the
    missing-return shape aligned with the malformed policy lets one
    ``allow_missing``/``on_malformed`` pair reproduce all three legacy contracts.
    """
    return {} if on_malformed == "empty" else None


def load_meta(
    feature_dir: Path,
    *,
    allow_missing: bool = True,
    on_malformed: OnMalformed = "raise",
    encoding: str = _UTF8_SIG,
) -> dict[str, Any] | None:
    """Load ``meta.json`` from *feature_dir* -- the ONE canonical reader (FR-006a).

    This polymorphic reader absorbs the three error contracts the codebase used
    to spell ad-hoc.  Pick the contract via the keyword-only parameters:

    - **Canonical (a)** ``allow_missing=True, on_malformed="raise"`` (defaults):
      ``None`` on a missing file; raises :class:`ValueError` on malformed JSON
      or a non-object top level.  This preserves the historical default.
    - **Strict (b)** ``allow_missing=False`` (see :func:`load_meta_strict`):
      raises :class:`FileNotFoundError` on a missing file.
    - **Silent (c)** ``on_malformed="empty"`` (see :func:`load_meta_or_empty`):
      returns ``{}`` on a missing file *and* on any malformed/non-object
      content -- never raises for content errors.

    Args:
        feature_dir: Directory containing ``meta.json``.
        allow_missing: When ``True`` (default), a missing file yields ``None``
            (or ``{}`` under ``on_malformed="empty"``).  When ``False``, a
            missing file raises :class:`FileNotFoundError`.
        on_malformed: Policy for malformed JSON / non-object top level --
            ``"raise"`` (default), ``"empty"`` (``{}``), or ``"none"``
            (``None``).
        encoding: Decode encoding (default ``utf-8-sig``: a UTF-8 BOM is
            tolerated).  Pass ``"utf-8"`` to reject a BOM.

    Returns:
        The parsed ``meta.json`` mapping, or the absorbed sentinel
        (``None`` / ``{}``) per the selected contract.

    Raises:
        FileNotFoundError: When the file is missing and ``allow_missing`` is
            ``False``.
        ValueError: When the file is malformed (or not a JSON object) and
            ``on_malformed`` is ``"raise"``.
    """
    meta_path = feature_dir / META_FILENAME
    if not meta_path.exists():
        if allow_missing:
            return _absorbed_missing(on_malformed)
        raise FileNotFoundError(f"No {META_FILENAME} in {feature_dir}")
    return _parse_meta_text(meta_path, on_malformed=on_malformed, encoding=encoding)


def _parse_meta_text(
    meta_path: Path,
    *,
    on_malformed: OnMalformed,
    encoding: str,
) -> dict[str, Any] | None:
    """Decode and parse an existing ``meta.json`` per *on_malformed*.

    L2 reads the file, then delegates the *malformed definition* to the L1
    kernel primitive :func:`kernel.meta_decode.decode_meta` (str/bytes → dict),
    while retaining L2's own responsibilities:

    - **File I/O**: an :class:`OSError` reading the file is "malformed" here (a
      read failure) and, under ``"raise"``, surfaces as the legacy path-named
      :class:`ValueError`.
    - **Legacy path-named message** (load-bearing regression pins:
      ``test_mission_metadata.py:95,101`` / ``test_feature_metadata.py:85,92``):
      L1 raises a path-less :class:`MetaDecodeError`; L2 re-raises a
      :class:`ValueError` carrying the exact historical text
      (``"Malformed JSON in {path}"`` / ``"Expected JSON object in {path}, got
      {type}"``). L1 owns the malformed *definition*; L2 owns the path-named
      *message*.

    A non-UTF-8 ``meta.json`` (``UnicodeDecodeError`` -- a :class:`ValueError`
    subclass, NOT an :class:`OSError`, #3163) is raised by ``Path.read_text``'s
    own decode, alongside a plain read failure (:class:`OSError`), in a single
    read step -- deliberately :meth:`Path.read_text`, not ``read_bytes`` +
    manual ``.decode()``: callers (audit classifiers, #4 regression) invoke
    ``meta_path.read_text`` as the read primitive to simulate an unreadable
    file, and the single-step read keeps the exception chain a single hop
    (the legacy ``ValueError`` raised below chains directly ``from`` the raw
    :class:`OSError`/:class:`UnicodeDecodeError`) so ``exc.cause.__cause__``
    at the ``MissionMetaReadError`` boundary is the real underlying error.
    Under ``"empty"``/``"none"`` any malformed input is absorbed to ``{}``/``None``.
    """
    try:
        text = meta_path.read_text(encoding=encoding)
    except (OSError, UnicodeDecodeError) as exc:
        if on_malformed == "raise":
            raise ValueError(f"Malformed JSON in {meta_path}: {exc}") from exc
        return {} if on_malformed == "empty" else None
    try:
        data = decode_meta(text, on_malformed="raise")
    except MetaDecodeError as exc:
        if on_malformed == "raise":
            raise _legacy_parse_error(meta_path, exc) from exc
        return {} if on_malformed == "empty" else None
    # decode_meta("raise") returns a dict on success (never None here).
    return data


# L1's non-object error message; L2 rewrites it to the path-named legacy form.
_L1_NON_OBJECT_PREFIX = "Expected JSON object, got "


def _legacy_parse_error(meta_path: Path, exc: MetaDecodeError) -> ValueError:
    """Restore L2's historical path-named message from L1's path-less error.

    L1 (``kernel.meta_decode``) owns the malformed *definition* and raises a
    path-less :class:`MetaDecodeError`; L2 owns the path-named *message* that the
    message-pinned regressions assert (``test_mission_metadata.py:95,101`` /
    ``test_feature_metadata.py:85,92``). Two arms, byte-identical to the legacy
    text: a non-object top level → ``"Expected JSON object in {path}, got
    {type}"``; any other decode failure → ``"Malformed JSON in {path}: {exc}"``.
    """
    message = str(exc)
    if message.startswith(_L1_NON_OBJECT_PREFIX):
        type_name = message[len(_L1_NON_OBJECT_PREFIX) :]
        return ValueError(f"Expected JSON object in {meta_path}, got {type_name}")
    return ValueError(f"Malformed JSON in {meta_path}: {message}")


def parse_meta_file(
    path: Path,
    *,
    on_malformed: OnMalformed = "raise",
    encoding: str = _UTF8_SIG,
) -> dict[str, Any] | None:
    """Public path-holding L2 reader over :func:`_parse_meta_text` (FR-002).

    Path-holding callers (e.g. the merge-driver blob reader, WP04) that already
    hold a concrete ``meta.json`` :class:`~pathlib.Path` — rather than a mission
    *directory* — route here instead of reaching into the private
    ``_parse_meta_text``. Semantics are identical to :func:`load_meta`'s parse
    stage: reads *path*, delegates the malformed definition to L1, and preserves
    L2's legacy path-named messages under ``on_malformed="raise"``.

    Args:
        path: The concrete ``meta.json`` file path to read and parse.
        on_malformed: ``"raise"`` (default) → path-named :class:`ValueError`;
            ``"empty"`` → ``{}``; ``"none"`` → ``None`` on malformed content.
        encoding: Decode encoding (default ``utf-8-sig``: a UTF-8 BOM is
            tolerated).  Pass ``"utf-8"`` to reject a BOM.

    Returns:
        The parsed mapping, or the absorbed sentinel per *on_malformed*.

    Raises:
        ValueError: When *path* is malformed and ``on_malformed="raise"``.
    """
    return _parse_meta_text(path, on_malformed=on_malformed, encoding=encoding)


@dataclass(frozen=True)
class TrackedMeta:
    """What git holds for a Mission's ``meta.json`` when the working tree has lost it (#6673).

    ``meta`` is the parsed tracked content (``None`` when git holds none, or when it
    could not be read); ``unavailable`` is True when git *knows* the path but its
    content cannot be used -- the refusal signal: a caller must never mint an identity
    over it. ``index_only`` marks the sub-case where the only copy is staged and never
    committed; ``corrupt`` marks a committed copy that is not a JSON object, whose
    content exists but cannot be parsed; ``staged_differs`` marks a committed copy whose
    index blob is different (a staged edit, or a staged deletion): restoring ``HEAD``'s
    bytes would silently discard it, and ``git checkout --`` would restore another copy.
    All three only shape the operator message.

    ``unreadable_reason`` is the fourth sub-case, and the one where git could not answer
    *at all* (#7131): ``"ownership"`` when git refuses this checkout's ownership trust,
    ``"repository"`` when it cannot identify a repository here (an unreadable or garbled
    ``.git``, a ``GIT_DIR``/``GIT_WORK_TREE`` naming elsewhere), and ``"objects"`` when
    the repository answered but the committed blob could not be read. Unlike the three
    flags, it means *whether the path is tracked is unknown*, so a notice carrying it must
    never claim a tracked copy is missing or offer ``git checkout --``; it is set only
    together with ``unavailable``. ``"anchor"`` means the ``.git`` itself could not be
    classified as a repository or as harmless residue (#7262), and ``"git-not-run"`` that git
    could not be started while a repository sits above the folder.

    ``anchor`` is the ``.git`` classifier's verdict behind such a refusal
    (:class:`kernel.git_anchor.GitAnchor`): which ``.git`` it is about and why, so the notice can
    name the path. ``None`` whenever git itself answered.
    """

    meta: dict[str, Any] | None
    unavailable: bool
    index_only: bool = False
    corrupt: bool = False
    staged_differs: bool = False
    unreadable_reason: UnreadableReason | None = None
    anchor: GitAnchor | None = None


def read_tracked_meta(feature_dir: Path) -> TrackedMeta:
    """Read the tracked ``meta.json`` of *feature_dir* -- the ONE answer to "what does git hold" (#6673).

    A Mission whose ``meta.json`` is tracked by git but absent from the working tree
    (an accidental ``rm``, a sparse/partial checkout) must never be given a fresh
    identity: git holds the identity its history uses, so the repair rebuilds the file
    from this content or refuses. Callers use :attr:`TrackedMeta.meta` as their
    metadata seed and :attr:`TrackedMeta.unavailable` as their refusal signal.

    The tracked content is ``HEAD``'s blob for the Mission's path -- exactly what
    ``git checkout -- <path>`` restores for a committed file. An index-only copy (a
    staged ``meta.json`` that was never committed) is *not* history's identity, so it
    is reported as ``unavailable`` with ``index_only=True`` rather than used. A committed
    copy whose index blob differs (a staged edit) is reported as ``unavailable`` with
    ``staged_differs=True``: writing ``HEAD``'s bytes would discard the staged edit.

    Returns:
        ``TrackedMeta(meta, unavailable=False)`` when git holds a parseable copy;
        ``TrackedMeta(None, unavailable=False)`` when git holds nothing for the path
        (a pre-identity Mission, a folder outside any work tree, or git unavailable);
        ``TrackedMeta(None, unavailable=True)`` when git knows the path but its content
        cannot be produced or parsed, and ``unavailable=True`` with
        :attr:`TrackedMeta.unreadable_reason` set when git could not answer for the
        repository or the object at all (#7131).

    Raises:
        GitCommandError: only when git timed out; a timeout is a real failure and is
            never degraded into "nothing tracked" (the
            :func:`~specify_cli.context.mission_resolver.probe_tracked_mission_paths`
            policy), because degrading it would re-enable the mint.
    """
    try:
        prefix = _meta_checkout_prefix(feature_dir)
    except _GitRefuses as exc:
        return TrackedMeta(None, unavailable=True, unreadable_reason=_refusal_reason(exc), anchor=exc.anchor)
    if prefix is None:
        return TrackedMeta(None, unavailable=False)
    try:
        tracked_bytes = _committed_meta_bytes(feature_dir, prefix)
    except GitCommandError as exc:
        if exc.timed_out:
            raise
        return TrackedMeta(None, unavailable=True, unreadable_reason=_unreadable_reason(exc.stderr, repository_identified=True))
    if tracked_bytes is not None:
        if _index_meta_bytes(feature_dir) != tracked_bytes:
            return TrackedMeta(None, unavailable=True, staged_differs=True)
        try:
            return TrackedMeta(decode_meta(tracked_bytes, on_malformed="raise"), unavailable=False)
        except MetaDecodeError:
            return TrackedMeta(None, unavailable=True, corrupt=True)
    if _index_tracks_meta(feature_dir):
        return TrackedMeta(None, unavailable=True, index_only=True)
    return TrackedMeta(None, unavailable=False)


def restore_tracked_meta(feature_dir: Path) -> bool:
    """Write the tracked ``meta.json`` git holds back into the working tree (#6673).

    The canonical repair for a Mission whose tracked ``meta.json`` the working tree has lost
    (an accidental ``rm``, a sparse/partial checkout): the file is recreated byte-for-value
    from the copy git holds, so the Mission keeps the identity its history uses. Idempotent
    and a no-op when the working-tree copy is present or git holds no usable copy.

    Every write goes through :func:`write_meta` under the Mission write lock, like every other
    ``meta.json`` mutation (C-002 of the mission spec).

    Returns:
        ``True`` when the file was written, ``False`` when it was not (present on disk, or
        git holds nothing usable).
    """
    if (feature_dir / META_FILENAME).exists():
        return False
    tracked = read_tracked_meta(feature_dir)
    if tracked.meta is None:
        return False
    from specify_cli.status import mission_write_lock  # deferred: status imports this module

    with mission_write_lock(feature_dir, fallback_to_dir_name=True):
        write_meta(feature_dir, tracked.meta, validate=False)
    return True


class _GitRefuses(Exception):
    """git did not answer "this is not a work tree", so the tracked copy is unknown (#6673).

    ``stderr`` is kept only so :func:`_unreadable_reason` can name the cause; no caller
    prints it, because git's own refusal text carries paths and, in a remote URL, possibly
    credentials (#7131). ``anchor`` is the classifier's verdict on the ``.git`` that made the
    answer untrustworthy (#7262), ``None`` when git failed to run for another reason and no
    ``.git`` names the cause; ``git_not_run`` marks a git that could not be started at all.
    """

    def __init__(self, stderr: str, anchor: GitAnchor | None, *, git_not_run: bool = False) -> None:
        super().__init__(stderr)
        self.stderr = stderr
        self.anchor = anchor
        self.git_not_run = git_not_run


def _unreadable_reason(stderr: str, *, repository_identified: bool) -> UnreadableReason:
    """Name the cause of a refusal git gave but could not explain to the caller (#7131).

    Recognize ownership's explicit diagnosis or exception hint first. Otherwise,
    distinguish repository discovery from committed-content access: a repository that
    answered does not by itself establish that a later read failed because of damage.
    """
    if refuses_ownership(stderr):
        return "ownership"
    return "objects" if repository_identified else "repository"


def _refusal_reason(exc: _GitRefuses) -> UnreadableReason:
    """The cause a :class:`_GitRefuses` names (#7262).

    Git's ownership diagnosis wins: it is positive evidence that git found a repository, and a
    nearer ``.git`` git walked past cannot be the cause. Otherwise a ``.git`` the classifier
    cannot rule out is named before git's generic answer.
    """
    if refuses_ownership(exc.stderr):
        return "ownership"
    if exc.anchor is not None and exc.anchor.kind is AnchorKind.UNKNOWN:
        return "anchor"
    if exc.git_not_run:
        return "git-not-run"
    return _unreadable_reason(exc.stderr, repository_identified=False)


def _meta_checkout_prefix(feature_dir: Path) -> str | None:
    """``rev-parse --show-prefix`` of *feature_dir* (``""`` at the checkout root), or ``None``.

    ``None`` means "nothing is tracked here": git answered (or could not be run) and every
    ``.git`` at or above *feature_dir*, up to ``GIT_CEILING_DIRECTORIES``, is absent or harmless
    residue (:func:`kernel.git_anchor.find_git_anchor`, #7262). A failed git query also needs
    a quiet configuration witness before it can establish that absence (#7056).

    The trailing newline git prints is removed -- and only that. ``strip()`` would also eat a
    leading space that is part of the first path component, silently missing the blob and
    refusing a Mission it could have restored.

    A git that *runs and refuses* (dubious ownership, an unreadable or garbled ``.git``, a
    misconfigured ``GIT_DIR``) exits non-zero too, with the same "not a git repository"
    message. Message text cannot separate those, so a ``.git`` above *feature_dir* that is a
    repository, or that the classifier cannot rule out (*unknown*), raises
    :class:`_GitRefuses`: the caller refuses instead of falling back to fabricating an
    identity over a copy git does hold (NFR-002). Git's own ownership diagnosis refuses even
    when the walk finds no such ``.git`` (#7061): it is git saying it found a repository it will
    not trust, so a walk that stopped short of it cannot prove absence. The same holds when git
    cannot be started at all (operator ruling on #7262): only an absent or residue ``.git`` lets that read as
    "nothing tracked".
    """
    try:
        result = run_git(feature_dir, "rev-parse", "--is-inside-work-tree", "--show-prefix", check=False)
    except GitCommandError as exc:
        if exc.timed_out:
            raise
        anchor = find_git_anchor(feature_dir)
        if exc.not_run and anchor is None:
            return None  # git cannot run and nothing above could hold a copy
        raise _GitRefuses(str(exc), anchor, git_not_run=exc.not_run) from exc
    lines = result.stdout.decode(_UTF8, "replace").split("\n")
    if result.returncode == 0 and len(lines) >= 2 and lines[0].strip() == "true":
        return lines[1].removesuffix("\n")
    stderr = result.stderr.decode(_UTF8, "replace")
    anchor = find_git_anchor(feature_dir)
    if anchor is None and not refuses_ownership(stderr):
        _require_readable_git_config(feature_dir)
        return None
    raise _GitRefuses(stderr, anchor)


def _require_readable_git_config(feature_dir: Path) -> None:
    """Require a quiet configuration witness before failed discovery can mean absence.

    This same-environment, same-directory lookup works outside a repository and discards
    the value of one standard key. Status 0 (set) or 1 (unset) is accepted only without
    diagnostics: even a non-fatal warning leaves this witness unproven. Other answers and
    not-run queries refuse; timeouts keep the existing GitCommandError contract. This is
    conservative evidence of readability, not ownership or the broader Git-context taxonomy.
    """
    try:
        probe = run_git(feature_dir, "config", "--get", "core.bare", check=False)
    except GitCommandError as exc:
        if exc.timed_out:
            raise
        raise _GitRefuses(str(exc), None) from exc
    if probe.returncode not in (0, 1) or probe.stderr:
        raise _GitRefuses(probe.stderr.decode(_UTF8, "replace"), None)


def _committed_meta_bytes(feature_dir: Path, prefix: str) -> bytes | None:
    """``HEAD``'s ``meta.json`` blob at *prefix* (checkout-relative), or ``None`` when HEAD does not track it.

    An unborn ``HEAD`` (a repository with no commit yet) holds no identity for any path
    and reads as ``None``; any other git failure propagates so the caller can refuse.
    """
    if run_git(feature_dir, "rev-parse", "--verify", "--quiet", _HEAD, check=False).returncode != 0:
        return None
    return blob_at(feature_dir, _HEAD, f"{prefix}{META_FILENAME}")


def _index_meta_bytes(feature_dir: Path) -> bytes | None:
    """The index's ``meta.json`` blob in *feature_dir*, or ``None`` when the index holds none (a staged deletion)."""
    result = run_git(feature_dir, "show", f":./{META_FILENAME}", check=False)
    return result.stdout if result.returncode == 0 else None


def _index_tracks_meta(feature_dir: Path) -> bool:
    """Whether the index tracks ``meta.json`` in *feature_dir* (an uncommitted or staged copy).

    Fail-closed: when the index cannot be read, the path is treated as tracked, so the
    caller refuses instead of falling back to minting.
    """
    try:
        return is_tracked(feature_dir, META_FILENAME)
    except GitCommandError as exc:
        if exc.timed_out:
            raise
        return True


def load_meta_strict(feature_dir: Path, *, bom_tolerant: bool = True) -> dict[str, Any]:
    """Raise-on-missing adapter (legacy contract (b)).

    Reproduces ``task_utils.support.load_meta`` / the old ``task_helpers``
    loader: raises :class:`FileNotFoundError` when ``meta.json`` is absent, and
    decodes BOM-tolerantly (``utf-8-sig``) by default.  A non-object top level
    is coerced to ``{}`` (matching the legacy ``isinstance`` guard), never
    raised.

    Returns the parsed mapping (never ``None``).
    """
    result = load_meta(
        feature_dir,
        allow_missing=False,
        on_malformed="empty",
        encoding=_UTF8_SIG if bom_tolerant else _UTF8,
    )
    # allow_missing=False raises before returning; on_malformed="empty" never
    # returns None -- so ``result`` is always a dict.  ``or {}`` narrows the
    # ``| None`` for the type checker without an assert that ``-O`` would strip.
    return result or {}


def load_meta_or_empty(feature_dir: Path) -> dict[str, Any]:
    """Silent empty-dict adapter (legacy contract (c)).

    Reproduces ``retrospective.generator._load_meta`` / ``review._load_meta``:
    returns ``{}`` when ``meta.json`` is missing *or* malformed -- never raises.
    """
    result = load_meta(feature_dir, allow_missing=True, on_malformed="empty")
    # on_malformed="empty" never yields None; ``or {}`` narrows ``| None`` for
    # the type checker (value-preserving: ``{} or {}`` is ``{}``).
    return result or {}


def record_mission_base_sha(meta: dict[str, Any], sha: str | None) -> None:
    """Record ``mission_base_sha`` in a ``meta.json`` dict, once: the commit the Mission branch was cut from (#7560).

    Called where the Mission branch is created (the topic/protected mint and the
    coordination-branch create). Write-once: an existing value is never overwritten. A
    ``None`` or empty *sha* (the tip read failed) records nothing and never raises;
    ``specify_cli.consolidation.mission_base.resolve_mission_base`` derives the base for a
    Mission without one. It lives here, beside the meta key, so ``specify_cli.core`` never
    imports ``specify_cli.consolidation``.
    """
    if not sha or MISSION_BASE_SHA_KEY in meta:
        return
    meta[MISSION_BASE_SHA_KEY] = sha


def recorded_mid8(meta: Mapping[str, object]) -> str:
    """The mid8 a Mission's ``meta.json`` records, or ``""``: ``mid8`` first, else ``mission_id``'s first eight characters.

    The ONE rule ``spec-kitty mission close`` applies to find the identity it composes names
    from, and the one the retrospective postcondition asks before it tells an operator that a
    re-run of ``mission close`` can commit anything (#5751). Whitespace is stripped; a
    ``mission_id`` shorter than eight characters records no mid8, and no slug is consulted.
    """
    mid8 = str(meta.get("mid8") or "").strip()
    if mid8:
        return mid8
    mission_id = str(meta.get("mission_id") or "").strip()
    return resolve_mid8("", mission_id=mission_id) if len(mission_id) >= 8 else ""


def validate_meta(meta: dict[str, Any]) -> list[str]:
    """Validate *meta* content.  Returns a list of error messages (empty = valid).

    Only required fields are checked.  Unknown fields are silently
    preserved for forward compatibility.
    """
    errors: list[str] = []
    for field in sorted(REQUIRED_FIELDS):
        if field not in meta or not meta[field]:
            errors.append(f"Missing or empty required field: {field}")
    for field in _PURPOSE_FIELDS:
        if field in meta:
            value = meta[field]
            if not isinstance(value, str):
                errors.append(f"Field {field} must be a string when present")
            elif not " ".join(value.split()):
                errors.append(f"Field {field} must not be empty when present")
    if "change_mode" in meta and meta["change_mode"] not in VALID_CHANGE_MODES:
        errors.append(f"Invalid change_mode {meta['change_mode']!r}; valid values: {sorted(VALID_CHANGE_MODES)}")
    return errors


def _normalize_change_mode(meta: dict[str, Any]) -> str | None:
    """Drop a non-canonical ``change_mode`` from *meta* in place.

    The only canonical ``change_mode`` is ``"bulk_edit"`` (:data:`VALID_CHANGE_MODES`);
    its *absence* denotes an ordinary mission (ADR 2026-04-14-1). A legacy or
    malformed value — the retired ``"regular"``, any unknown string, or a
    non-string — is therefore normalized to ABSENT rather than widened into the
    vocabulary. This is the deterministic-repair default of ADR 2026-05-10-1
    (invalid → deterministic default; run-twice yields no second diff), so it is
    safe to call before :func:`validate_meta` during canonicalization.

    :data:`VALID_CHANGE_MODES` is intentionally left untouched — this helper only heals already-persisted meta
    on the repair path, it does not relax what may be written going forward.

    Args:
        meta: A mutable meta dict; the ``change_mode`` key is removed in place
            when present and not exactly ``"bulk_edit"``.

    Returns:
        The stringified dropped value (via ``str()``, so e.g. ``42`` -> ``"42"``
        and ``None`` -> ``"None"``) when the field was present and removed --
        so callers can record fidelity detail about exactly what was healed
        (mirrors the ``removed_meta_key:{key}`` convention in
        ``migration/mission_state.py``'s ``_canonicalize_meta``); ``None`` when
        there was nothing to normalize.
    """
    if "change_mode" not in meta:
        return None
    if meta["change_mode"] == "bulk_edit":
        return None
    dropped = str(meta["change_mode"])
    del meta["change_mode"]
    return dropped


def validate_purpose_summary(
    purpose_tldr: str | None,
    purpose_context: str | None,
) -> list[str]:
    """Validate required mission-purpose summary fields for new missions."""
    errors: list[str] = []

    if not isinstance(purpose_tldr, str) or not " ".join(purpose_tldr.split()):
        errors.append("purpose_tldr is required and must be a non-empty string")
    elif "\n" in purpose_tldr.strip():
        errors.append("purpose_tldr must be a single line")

    if not isinstance(purpose_context, str) or not " ".join(purpose_context.split()):
        errors.append("purpose_context is required and must be a non-empty string")

    return errors


def format_meta_text(meta: dict[str, Any]) -> str:
    """Return the standard ``meta.json`` text: sorted keys, 2-space indent, Unicode kept, trailing newline.

    :func:`write_meta` writes exactly this text, and the analysis-freshness fingerprint
    hashes a lock-free projection in the same form, so an unclaimed ``meta.json`` keeps
    the hash a report recorded from its raw bytes (#7106).
    """
    return json.dumps(meta, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def write_meta(
    feature_dir: Path,
    meta: dict[str, Any],
    *,
    validate: bool = True,
) -> None:
    """Write ``meta.json`` with standard formatting and atomic write.

    Standard format: sorted keys, 2-space indent, Unicode preserved,
    trailing newline.

    Args:
        feature_dir: Directory containing meta.json.
        meta: Metadata dict to write.
        validate: If True (default), validate required fields before writing.
            Set to False for tolerant writes (e.g., doc_state writes to
            meta.json files that may lack required top-level fields).

    Raises :class:`ValueError` if *validate* is True and validation fails.
    """
    if validate:
        errors = validate_meta(meta)
        if errors:
            raise ValueError(f"Invalid meta.json for {feature_dir.name}: {'; '.join(errors)}")
    content = format_meta_text(meta)
    meta_path = feature_dir / "meta.json"
    atomic_write(meta_path, content)


def restore_meta_text(
    feature_dir: Path,
    original_text: str,
    *,
    expected_current: str | None = None,
    repo_root: Path | None = None,
) -> bool:
    """Restore ``meta.json`` to previously-captured, byte-exact text (rollback primitive).

    Unlike :func:`write_meta`, which re-serializes a ``dict`` through the
    canonical ``json.dumps(..., indent=2, sort_keys=True)`` format, this
    writes *original_text* verbatim -- no parsing, no re-serialization, no
    validation. It exists for revert/rollback call sites (SK3466-R-001) that
    captured meta.json's exact pre-mutation bytes (e.g. via ``Path.
    read_text``) before calling one of this module's mutation helpers, and
    must undo that write on a later failure by restoring PRECISELY the prior
    on-disk state -- key order, indentation, and trailing newline included.
    Routing such a revert through ``write_meta`` would re-serialize from a
    parsed dict and could silently change any of those, leaving a spurious
    formatting-only diff in the working tree even though the *value* was
    correctly restored.

    This keeps ``mission_metadata.py`` the sole physical writer of
    ``meta.json`` (DIRECTIVE_044): the raw file write for a revert happens
    here, through the same :func:`~specify_cli.core.atomic.atomic_write`
    primitive every other mutation helper in this module uses -- not as a
    direct ``Path.write_text`` at the caller's own call site.

    The write runs under the Mission write lock. With *expected_current* the
    restore is a compare-and-swap (plan A8): it acts only while the file's
    current text equals *expected_current* (what the caller wrote), so a
    later writer's change is never clobbered.

    Args:
        feature_dir: Directory containing meta.json.
        original_text: The exact text to restore, written as-is (including
            whatever trailing newline / formatting the caller captured).
        expected_current: When given, restore only if ``meta.json`` currently
            holds exactly this text.
        repo_root: Canonical repository root, when the caller knows it.

    Returns:
        ``True`` when the file was restored, ``False`` when it changed since
        *expected_current* and was left alone.
    """
    from specify_cli.status import mission_write_lock

    meta_path = feature_dir / META_FILENAME
    with mission_write_lock(feature_dir, repo_root=repo_root):
        if expected_current is not None:
            current = meta_path.read_text(encoding=_UTF8) if meta_path.exists() else None
            if current != expected_current:
                return False
        atomic_write(meta_path, original_text)
    return True


# ---------------------------------------------------------------------------
# Mutation helpers
# ---------------------------------------------------------------------------


def _load_meta_fail_closed(feature_dir: Path) -> dict[str, Any] | None:
    """Read meta.json via the one public fail-closed reader (FR-007).

    Deferred import (LOAD-BEARING -- do NOT hoist to module level): this
    module defines the canonical parser (:func:`load_meta`) that
    ``core.paths.load_meta_fail_closed`` itself calls back into via its OWN
    deferred import (see that function's docstring in ``core/paths.py``).
    This module already imports from ``core.paths`` at module level
    (``safe_mission_slug`` above), so a module-level import here would
    re-form the exact same ``core.paths <-> mission_metadata`` circular
    import that function documents and avoids. Keeping this import
    in-function mirrors that established, working pattern (the "authority"
    classification these mutation helpers used to carry in the NFR-003
    ledger claimed routing them was circular for this reason -- it is not,
    once the import is deferred the same way).

    Returns ``None`` when meta.json is absent; never raised for a missing
    file. Raises :class:`~specify_cli.core.paths.MissionMetaReadError` when
    meta.json exists but is corrupt, non-object, or unreadable.
    """
    from specify_cli.core.paths import load_meta_fail_closed  # noqa: PLC0415

    result: dict[str, Any] | None = load_meta_fail_closed(feature_dir)
    return result


def _require_meta(feature_dir: Path) -> dict[str, Any]:
    """Read meta.json fail-closed, or raise if missing (FR-007 route).

    Shared guard for the mutation helpers below: a MISSING meta.json is the
    ``None`` answer from :func:`_load_meta_fail_closed` (raised here as
    ``FileNotFoundError``, matching every one of these callers' historical
    contract unchanged); a CORRUPT one raises the typed
    ``MissionMetaReadError`` and propagates undisturbed -- previously a raw
    ``ValueError`` leaked out of this module's own ``load_meta(feature_dir)``
    call instead.
    """
    meta = _load_meta_fail_closed(feature_dir)
    if meta is None:
        raise FileNotFoundError(f"No meta.json in {feature_dir}")
    return meta


def locked_update_meta(
    feature_dir: Path,
    mutate: Callable[[dict[str, Any]], bool | None],
    *,
    repo_root: Path | None = None,
    timeout: float | None = None,
    validate: bool = True,
    fallback_to_dir_name: bool = False,
) -> dict[str, Any]:
    """Read-modify-write ``meta.json`` under the Mission write lock and return the meta written.

    The lock is :func:`~specify_cli.status.mission_write.mission_write_lock`, keyed on the
    Mission's canonical lock key, so every writer of one Mission converges on one lock file and
    nests re-entrantly on a thread that already holds it. ``meta.json`` is re-read fail-closed
    INSIDE the lock, *mutate* edits that fresh dict in place, and the result is written atomically
    through :func:`write_meta`. *mutate* is only called here (never stored); it returns ``False``
    to say nothing changed and skip the write, any other value writes.

    *timeout* is the lock wait in seconds; ``None`` is the bounded Mission write-lock wait
    (NFR-002), which fails with ``STATUS_LOCK_HELD`` once spent.

    *fallback_to_dir_name* is passed to :func:`~specify_cli.status.mission_write.mission_write_lock`;
    only the migration/upgrade writers listed in that docstring set it.

    Raises:
        FileNotFoundError: If ``meta.json`` does not exist in *feature_dir*.
    """
    from specify_cli.status import MISSION_WRITE_LOCK_TIMEOUT_SECONDS, mission_write_lock

    wait = MISSION_WRITE_LOCK_TIMEOUT_SECONDS if timeout is None else timeout
    with mission_write_lock(feature_dir, repo_root=repo_root, timeout=wait, fallback_to_dir_name=fallback_to_dir_name):
        meta = _require_meta(feature_dir)
        if mutate(meta) is not False:
            write_meta(feature_dir, meta, validate=validate)
        return meta


def record_acceptance(
    feature_dir: Path,
    *,
    accepted_by: str,
    mode: str,
    from_commit: str | None = None,
    accept_commit: str | None = None,
    lenient: bool = False,
    path_conventions_waiver_reason: str | None = None,
) -> dict[str, Any]:
    """Record acceptance metadata.  Appends to bounded history.

    ``lenient`` (#7356): records ``lenient: true`` on the history entry so a
    later reader can tell a lenient acceptance from a strict one; a strict
    acceptance keeps the existing entry shape (the key stays absent).

    ``path_conventions_waiver_reason`` (#7566): the reason given with
    ``accept --waive-path-conventions``; a non-blank one is recorded as
    ``path_conventions_waived: {"reason": ...}`` on the history entry, and
    without one the entry shape is unchanged.
    """
    now = _now_iso()

    def mutate(meta: dict[str, Any]) -> None:
        entry: dict[str, Any] = {
            "accepted_at": now,
            "accepted_by": accepted_by,
            "acceptance_mode": mode,
        }
        if from_commit is not None:
            entry["accepted_from_commit"] = from_commit
        if accept_commit is not None:
            entry["accept_commit"] = accept_commit
        if lenient:
            entry["lenient"] = True
        if path_conventions_waiver_reason is not None and path_conventions_waiver_reason.strip():
            entry["path_conventions_waived"] = {"reason": path_conventions_waiver_reason.strip()}

        # Set top-level fields — always clear stale commit fields first
        meta["accepted_at"] = now
        meta["accepted_by"] = accepted_by
        meta["acceptance_mode"] = mode
        meta.pop("accepted_from_commit", None)
        meta.pop("accept_commit", None)
        if from_commit is not None:
            meta["accepted_from_commit"] = from_commit
        if accept_commit is not None:
            meta["accept_commit"] = accept_commit

        _append_bounded(meta, "acceptance_history", entry)

    return locked_update_meta(feature_dir, mutate)


def _append_bounded(meta: dict[str, Any], key: str, entry: dict[str, Any], *, cap: int = HISTORY_CAP) -> None:
    """Append *entry* to ``meta[key]`` (created when absent), keeping only the newest *cap* entries.

    The one bounded-history rule for ``meta.json`` (``acceptance_history``, and the
    ``retarget_history`` a consolidate retarget writes, #7692).
    """
    history: list[dict[str, Any]] = meta.get(key, [])
    history.append(entry)
    if len(history) > cap:
        history = history[-cap:]
    meta[key] = history


def record_discard(feature_dir: Path) -> dict[str, Any]:
    """Stamp ``discarded_at`` so an abandoned mission has a surface state (#704).

    ``mission close --discard`` deletes the branches and worktrees but leaves
    ``kitty-specs/<slug>/`` in place on purpose: the discard leg persists a
    ``runtime_abandoned`` retrospective there first (persist-before-destroy,
    FR-005) and the mission's records are discovered from that directory
    (FR-013). The artifacts therefore have to stay, which is why the dashboard
    kept listing the mission as if it were live.

    Marking the mission instead of deleting it keeps the audit trail and gives
    the dashboard something to filter on. Idempotent: re-discarding an already
    discarded mission just refreshes the timestamp.

    Writes with ``validate=False``, like the sibling cleanup primitives
    (:func:`clear_merge_metadata`,
    :func:`flatten_coordination_metadata`). A mission being abandoned is exactly
    the one whose ``meta.json`` may be incomplete, and validating here would
    refuse the marker on those, leaving them on the dashboard forever -- the bug
    this marker exists to fix.

    Raises:
        FileNotFoundError: If ``meta.json`` does not exist in *feature_dir*.
    """
    return locked_update_meta(feature_dir, lambda meta: meta.update(discarded_at=_now_iso()), validate=False)


def set_vcs_lock(
    feature_dir: Path,
    *,
    vcs_type: str,
    locked_at: str | None = None,
) -> dict[str, Any]:
    """Set VCS type and lock timestamp."""

    def mutate(meta: dict[str, Any]) -> None:
        meta["vcs"] = vcs_type
        if locked_at is not None:
            meta["vcs_locked_at"] = locked_at

    return locked_update_meta(feature_dir, mutate)


def set_documentation_state(
    feature_dir: Path,
    state: dict[str, Any],
    *,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Set or replace ``documentation_state`` subtree.

    *repo_root* is the caller's write root; a create passes its own so the write re-enters the
    create's hold instead of resolving a second lock root.
    """
    return locked_update_meta(feature_dir, lambda meta: meta.update(documentation_state=state), repo_root=repo_root)


def set_origin_ticket(
    feature_dir: Path,
    origin_ticket: dict[str, Any],
) -> dict[str, Any]:
    """Set or replace ``origin_ticket`` subtree in meta.json.

    The *origin_ticket* dict must contain all required keys:
    ``provider``, ``resource_type``, ``resource_id``,
    ``external_issue_id``, ``external_issue_key``,
    ``external_issue_url``, ``title``.

    Raises:
        FileNotFoundError: If meta.json does not exist in *feature_dir*.
        ValueError: If any required key is missing from *origin_ticket*.
    """
    required_keys = {
        "provider",
        "resource_type",
        "resource_id",
        "external_issue_id",
        "external_issue_key",
        "external_issue_url",
        "title",
    }

    def mutate(meta: dict[str, Any]) -> None:
        missing = required_keys - set(origin_ticket.keys())
        if missing:
            raise ValueError(f"origin_ticket missing required keys: {sorted(missing)}")
        meta["origin_ticket"] = origin_ticket

    return locked_update_meta(feature_dir, mutate)


def set_target_branch(
    feature_dir: Path,
    branch: str,
) -> dict[str, Any]:
    """Set ``target_branch`` field."""
    return locked_update_meta(feature_dir, lambda meta: meta.update(target_branch=branch))


#: The canonical ``merged_*`` ``meta.json`` field set: the one writer-owned
#: membership authority for :func:`snapshot_merge_metadata`,
#: :func:`clear_merge_metadata` and the meta merge driver's coupled group.
MERGE_FIELDS: tuple[str, ...] = (
    "merged_at",
    "merged_by",
    "merged_into",
    "merged_strategy",
    "merged_push",
    "merged_commit",
)


def snapshot_merge_metadata(meta: Mapping[str, Any]) -> dict[str, Any]:
    """Return the canonical ``merged_*`` fields present in *meta*.

    This is the single field-membership authority shared by the re-open
    command's audit payload and :func:`clear_merge_metadata`, so the event
    cannot claim a different set of *fields* than the ones the mutation
    removes. This is a field-membership guarantee only: if the trailing
    ``clear_merge_metadata`` call itself fails (e.g. a concurrent delete),
    the values captured here may no longer match what is on disk at the
    moment of failure — the caller (``spec-kitty mission reopen``) surfaces
    that as a structured, retryable error rather than claiming the clear
    succeeded.
    """
    return {field: meta[field] for field in MERGE_FIELDS if field in meta}


def clear_merge_metadata(feature_dir: Path) -> dict[str, Any]:
    """Remove the ``merged_*`` fields from ``meta.json`` and return a snapshot.

    Used by ``spec-kitty mission reopen`` (WP02 / FR-002): a re-open clears the
    top-level merge markers so a later ``spec-kitty consolidate`` can re-stamp them.
    The returned dict is the snapshot of the cleared fields (empty when none were
    present), retained by the caller for audit / reversibility in the
    ``MissionReopened`` event's ``cleared_merge`` payload.

    ``merge_history`` is intentionally preserved — re-open is reversible and the
    bounded history remains a durable audit trail. The write is tolerant
    (``validate=False``) so it never fails on legacy missions whose ``meta.json``
    predates a required field; clearing optional merge markers must not be gated
    on full required-field validation.

    Raises:
        FileNotFoundError: If ``meta.json`` does not exist in *feature_dir*.
    """
    cleared: dict[str, Any] = {}

    def mutate(meta: dict[str, Any]) -> bool:
        cleared.update(snapshot_merge_metadata(meta))
        for field in cleared:
            meta.pop(field)
        return bool(cleared)

    locked_update_meta(feature_dir, mutate, validate=False)
    return cleared


def flatten_coordination_metadata(feature_dir: Path) -> dict[str, Any]:
    """Canonically flatten a mission's coordination metadata (#3219 / FR-015 / D-PLAN-17).

    The single, canonical primitive performing all THREE coordination-flatten
    mutations in one ``load -> mutate -> write_meta(validate=False)``: pop
    ``coordination_branch``, pop the now-stale ``topology``, and set
    ``flattened: True`` -- persisted via a SINGLE write. This closes the
    double-write / mid-flatten-crash window a caller invited by doing the
    mutations across two separate ``write_meta`` calls (e.g. one call to clear
    ``coordination_branch`` followed by a second call popping ``topology`` and
    setting ``flattened``): a crash between the two writes could leave a
    mission with ``coordination_branch`` gone but a stale ``topology`` still
    routing it through coordination.

    This is the fourth touch on this mutation set (#2069 -> #2120 -> #2614 ->
    #3086/#3218) -- every prior touch re-inlined a partial or two-write copy
    of these three mutations at its own call site instead of converging on one
    shared primitive.  Every canonical call site (``merge/executor.py``'s
    post-branch-delete flatten, ``doctor coordination --fix``, and
    ``mission close --discard``) MUST route through this function; a
    dedicated architectural guard
    (``tests/coordination/test_flatten_primitive_single_source.py``) fails
    the build if a future change re-inlines the three-mutation set anywhere
    else.

    A no-op (no write, empty snapshot) when ``coordination_branch`` is absent
    -- a non-coord Mission (``SINGLE_BRANCH``/``LANES``) or an
    already-flattened one carries no such key, so repeated calls are
    idempotent and never spuriously stamp ``flattened: True`` onto a mission
    that was never coordinated.

    Returns a snapshot of the cleared ``coordination_branch``/``topology``
    values (empty when there was nothing to flatten).

    Raises:
        FileNotFoundError: If ``meta.json`` does not exist in *feature_dir*.
    """
    from specify_cli.status import mission_write_lock

    # The three mutations stay in THIS function (the sole-owner ratchet pins it), so it takes the
    # Mission write lock itself rather than going through a ``locked_update_meta`` closure.
    with mission_write_lock(feature_dir, fallback_to_dir_name=True):
        meta = _require_meta(feature_dir)

        if COORDINATION_BRANCH_KEY not in meta:
            return {}

        cleared: dict[str, Any] = {COORDINATION_BRANCH_KEY: meta.pop(COORDINATION_BRANCH_KEY)}
        if TOPOLOGY_KEY in meta:
            cleared[TOPOLOGY_KEY] = meta.pop(TOPOLOGY_KEY)
        meta[FLATTENED_KEY] = True

        write_meta(feature_dir, meta, validate=False)
        return cleared


def restamp_topic_branch_as_coordination(feature_dir: Path, *, topology_decision: Mapping[str, Any]) -> dict[str, Any]:
    """Promote a default Mission's topic branch to its coordination branch (S7 #7282).

    The sibling of :func:`flatten_coordination_metadata`, in the opposite direction:
    settlement of a provisional Mission to ``lanes_with_coord`` (ADR 2026-11-06-3
    Decision 3, step 3). In ONE ``load -> mutate -> write_meta(validate=False)`` under
    the Mission write lock, it sets ``coordination_branch`` to the recorded
    ``mission_branch`` (the same ref name, A-1), keeps ``mission_branch`` (the PRIMARY
    partition of a default Mission, FR-061), sets ``topology: lanes_with_coord`` and
    ``topology_settled: true``, and writes *topology_decision*. One write, so a crash
    can never leave a ``coordination_branch`` beside a stale ``single_branch`` topology.

    Returns the prior values of every key it changed (``None`` for a key that was
    absent), the compensation snapshot. Raises ``ValueError`` when ``meta.json``
    records no ``mission_branch``, or a ``coordination_branch`` that is another ref,
    and when a ``topology_decision`` is already recorded (write-once).

    Raises:
        FileNotFoundError: If ``meta.json`` does not exist in *feature_dir*.
    """
    from specify_cli.status import mission_write_lock

    with mission_write_lock(feature_dir):
        meta = _require_meta(feature_dir)
        topic = meta.get("mission_branch")
        if not isinstance(topic, str) or not topic:
            raise ValueError(f"{feature_dir.name}: meta.json records no mission_branch to promote")
        existing = meta.get(COORDINATION_BRANCH_KEY)
        if existing is not None and existing != topic:
            raise ValueError(f"{feature_dir.name}: coordination_branch {existing!r} is not the topic branch {topic!r}")
        if TOPOLOGY_DECISION_KEY in meta:
            raise ValueError(f"{feature_dir.name}: topology_decision is already recorded (write-once)")

        # Explicit subscript writes: the shape-registry writer-parity ratchet reads them.
        prior = {key: meta.get(key) for key in (COORDINATION_BRANCH_KEY, TOPOLOGY_KEY, TOPOLOGY_SETTLED_KEY, TOPOLOGY_DECISION_KEY)}
        meta[COORDINATION_BRANCH_KEY] = topic
        meta[TOPOLOGY_KEY] = "lanes_with_coord"
        meta[TOPOLOGY_SETTLED_KEY] = True
        meta[TOPOLOGY_DECISION_KEY] = dict(topology_decision)
        write_meta(feature_dir, meta, validate=False)
        return prior


def get_change_mode(feature_dir: Path) -> str | None:
    """Read ``change_mode`` from meta.json.

    Returns ``None`` if meta.json is missing or the field is absent. A
    CORRUPT meta.json raises the typed ``MissionMetaReadError`` (FR-007
    route) rather than absorbing it -- corruption is a read failure, not a
    field-absent case, so it must not be reported the same way.
    """
    meta = _load_meta_fail_closed(feature_dir)
    if meta is None:
        return None
    return meta.get("change_mode")
