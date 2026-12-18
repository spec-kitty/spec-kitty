"""Conservative declarative dependency closure for report-only analysis.

What ``analyze`` reads (Mission core-consumes-only-01MA3P9W, T007): the Mission's
recorded definition (``kitty-specs/<mission>/mission-type/``) and the project's
own files. There is no charter, pack, global or package tier to pin.

Runtime/status/cache outputs are deliberately not inputs. Explicit inputs are
included even when absent; directory membership is represented by the set of
entries, so adding a file to an input directory also invalidates a report.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast


from runtime.next.mission_definition import FROZEN_DEFINITION_DIRNAME
from specify_cli.mission_metadata import META_FILENAME, format_meta_text, parse_meta_file


class MaterialInputError(ValueError):
    """The declared dependency closure cannot be safely represented."""


def _safe_path(root: Path, path: Path) -> Path:
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise MaterialInputError("External mutable analysis authority is unsupported") from exc
    cursor = root
    for part in relative.parts:
        if part == "..":
            raise MaterialInputError("Analysis authority escapes repository")
        cursor /= part
        if cursor.is_symlink():
            raise MaterialInputError("Analysis authority contains a symlink")
    return path


def _entry(path: Path, root: Path, feature_dir: Path) -> dict[str, str | None]:
    from specify_cli.analysis_report import _artifact_hash_entry

    relative = path.relative_to(root).as_posix()
    if path.is_dir():
        return {"path": relative, "sha256": "directory"}
    if not path.exists():
        return {"path": relative, "sha256": None}
    if path.parent == feature_dir / "tasks" and path.suffix == ".md" and path.name.startswith("WP"):
        return _wp_prompt_fingerprint(path, relative)
    if path == feature_dir / META_FILENAME:
        return _meta_fingerprint(path, relative)
    return cast(dict[str, str | None], _artifact_hash_entry(path, root))


def _wp_prompt_fingerprint(path: Path, relative: str) -> dict[str, str | None]:
    """Fingerprint a work-package prompt's planning content, never its runtime churn.

    ``MUTABLE_FIELDS`` covers the lane/review state older spines wrote; the claim's
    own workspace provenance (:data:`~specify_cli.frontmatter.WP_CLAIM_PROVENANCE_FIELDS`)
    is what ``agent action implement`` stamps into a freshly allocated lane's prompt.
    Neither is planning input, so neither may stale a recorded analysis (#7106).
    Everything else -- every authored planning field, unknown legacy keys included,
    and the body -- still gates freshness.

    A prompt the old code hashed is never rejected here: the read stays the tolerant
    ``FrontmatterManager`` read, and the exclusion is a key filter over the raw
    mapping (never a strict ``WPMetadata`` re-parse, whose ``extra="forbid"`` would
    turn retired keys into a new refusal).
    """
    from specify_cli.analysis_report import _sha256_text
    from specify_cli.frontmatter import WP_CLAIM_PROVENANCE_FIELDS, FrontmatterError, FrontmatterManager
    from specify_cli.migration.strip_frontmatter import MUTABLE_FIELDS

    try:
        metadata, body = FrontmatterManager().read(path)
    except FrontmatterError as exc:
        raise MaterialInputError(f"Invalid WP definition: {path.name}") from exc
    excluded = MUTABLE_FIELDS | set(WP_CLAIM_PROVENANCE_FIELDS)
    static = {key: value for key, value in metadata.items() if key not in excluded}
    return {"path": relative, "sha256": _sha256_text(json.dumps(static, sort_keys=True, default=str) + "\n" + body)}


def _meta_mapping(path: Path) -> dict[str, Any]:
    """Read ``meta.json`` through the canonical decoder, failing closed as material input.

    ``mission_metadata.parse_meta_file`` is the path-holding L2 reader over the kernel
    L1 decoder, and the tree runs exactly one meta decoder
    (``tests/architectural/test_inline_meta_read_gate.py``), so this module never
    hand-rolls one. Its ``ValueError`` (malformed JSON, non-object top level, an empty
    document) becomes a :class:`MaterialInputError`: metadata that cannot be read
    cannot be certified as unchanged planning input. The missing-file sentinel is
    decided before this call, so an absent ``meta.json`` is never an error.
    """
    try:
        # ``on_malformed="raise"`` (the default) never returns the ``None`` sentinel.
        metadata = cast(dict[str, Any], parse_meta_file(path))
    except (OSError, ValueError) as exc:
        raise MaterialInputError(f"Invalid mission metadata: {path.name}") from exc
    return metadata


def _meta_fingerprint(path: Path, relative: str) -> dict[str, str | None]:
    """Fingerprint a mission's ``meta.json`` with its runtime VCS lock normalised away.

    A mission's first claim locks the VCS backend in ``meta.json``
    (``implement_support.ensure_vcs_locked``). That lock is runtime bookkeeping, not
    planning input, so it must not stale a recorded analysis (#7106). The lock's
    names and its normalisation stay in their single home: this module calls
    :func:`kernel.vcs_lock.project_metadata_without_vcs_lock` rather than reading the
    field set, because the tree-wide singleton gate forbids a second inspector.

    Every key the projection keeps -- ``target_branch``, ``topology``, ``mission_id``,
    ``status_phase``, and any lock value a claim would never write -- still gates
    freshness. The projection is hashed in :func:`~specify_cli.mission_metadata.format_meta_text`
    form, the text ``write_meta`` writes, so an unclaimed ``meta.json`` keeps the hash
    a report recorded from its raw bytes before this projection existed.
    """
    from kernel.vcs_lock import project_metadata_without_vcs_lock

    from specify_cli.analysis_report import _sha256_text

    planning = project_metadata_without_vcs_lock(_meta_mapping(path))
    return {"path": relative, "sha256": _sha256_text(format_meta_text(planning))}


def _include(root: Path, paths: set[Path], path: Path, *, recurse: bool = True) -> None:
    """Add *path* (recursively by default) to a material closure, refusing escapes."""
    path = _safe_path(root, path)
    if path.is_dir():
        paths.add(path)
        if not recurse:
            return
        for child in sorted(path.iterdir()):
            _include(root, paths, child)
        return
    if path.exists() and not path.is_file():
        raise MaterialInputError("Non-regular analysis authority is unsupported")
    paths.add(path)


def _include_work_package_tasks(root: Path, paths: set[Path], feature_dir: Path) -> None:
    """Include the flat ``tasks/`` planning surface, never its per-WP runtime dirs.

    Planning content under ``tasks/`` is flat (one ``WP##-*.md`` prompt per work
    package; sub-directories there are explicitly not the planning layout).
    ``tasks/<wp>/`` instead holds generated runtime artifacts a review cycle rewrites --
    ``review-cycle-N.md``, ``review-feedback-N.md``, ``baseline-tests.json`` -- and those
    must not stale a recorded analysis when a rejected work package is re-claimed
    (#7106). The directory sentinel plus every non-directory entry stay in, so an
    added, removed or renamed prompt still counts.
    """
    tasks_dir = feature_dir / "tasks"
    _include(root, paths, tasks_dir, recurse=False)
    if not tasks_dir.is_dir():
        return
    for child in sorted(tasks_dir.iterdir()):
        if not child.is_dir():
            _include(root, paths, child)


def collect_material_inputs(feature_dir: Path, repo_root: Path) -> dict[str, dict[str, str | None]]:
    """Collect the analysis inputs: the project's planning files and the recorded definition."""
    from specify_cli.analysis_report import _hash_inputs

    root = repo_root.absolute()
    paths: set[Path] = set()

    def include(path: Path) -> None:
        _include(root, paths, path)

    include(root / ".kittify/config.yaml")
    for name in (*_hash_inputs(), META_FILENAME, "wps.yaml"):
        include(feature_dir / name)
    _include_work_package_tasks(root, paths, feature_dir)
    include(feature_dir / FROZEN_DEFINITION_DIRNAME)

    result: dict[str, dict[str, str | None]] = {}
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix()
        # Directory sentinels and missing-file sentinels are distinct. The
        # complete key set detects additions/removals without hashing outputs.
        result[f"material:{relative}"] = _entry(path, root, feature_dir)
    return result
