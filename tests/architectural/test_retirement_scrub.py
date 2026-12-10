"""Retirement scrub gate for the CI test-selection basis (FR-013).

The re-derived basis (``tests/release/ci_retirement_scrub.json``) is what the
router groups and the module registry derive from. This gate checks it against
the live tree: every dorny filter-group root and every ``--cov`` target names a
path that exists under ``src/``, so no group or target points at a moved or
retired package, and ``--cov`` targets keep the dotted form.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest

pytestmark = [pytest.mark.architectural, pytest.mark.fast]

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_ROOT = _REPO_ROOT / "src"
_SCRUB_PATH = _REPO_ROOT / "tests" / "release" / "ci_retirement_scrub.json"
_PYPROJECT_PATH = _REPO_ROOT / "pyproject.toml"


# ---------------------------------------------------------------------------
# Loading / shape helpers
# ---------------------------------------------------------------------------
def _load_scrub() -> dict[str, Any]:
    if not _SCRUB_PATH.exists():
        pytest.fail(f"retirement-scrub artefact missing: {_SCRUB_PATH.relative_to(_REPO_ROOT)} (WP05 T026 not yet delivered)")
    payload: dict[str, Any] = json.loads(_SCRUB_PATH.read_text(encoding="utf-8"))
    return payload


def _groups(scrub: dict[str, Any]) -> list[dict[str, Any]]:
    return list(scrub.get("groups", []))


def _cov_targets(group: dict[str, Any]) -> list[str]:
    return list(group.get("cov_targets", []))


def _all_cov_targets(scrub: dict[str, Any]) -> list[str]:
    seen: dict[str, None] = {}
    for group in _groups(scrub):
        for target in _cov_targets(group):
            seen.setdefault(target, None)
    return list(seen)


def _strip_glob(root: str) -> str:
    anchor = root
    for suffix in ("/**", "/*"):
        if anchor.endswith(suffix):
            anchor = anchor[: -len(suffix)]
    return anchor


def _root_disk_base(root: str) -> Path:
    """The concrete on-disk path a root glob anchors on (glob stars stripped)."""
    return _REPO_ROOT / _strip_glob(root)


def _dotted_resolves_in_src(dotted: str) -> bool:
    """True iff *dotted* names an existing package dir or module file under ``src/``.

    Cheap liveness proxy: a stale target (a moved or deleted package such as the
    former ``specify_cli.render``) resolves to no path and fails.
    """
    rel = dotted.replace(".", "/")
    return (_SRC_ROOT / rel).is_dir() or (_SRC_ROOT / f"{rel}.py").is_file()


# ---------------------------------------------------------------------------
# DoD: non-vacuity floor
# ---------------------------------------------------------------------------
def test_scrub_artefact_present_and_non_vacuous() -> None:
    """Non-vacuity floor: the artefact exists and neither list is empty."""
    scrub = _load_scrub()
    assert _groups(scrub), "scrub artefact declares no kept filter groups (vacuous)"
    assert _all_cov_targets(scrub), "scrub artefact declares no --cov targets (vacuous)"


def test_cov_targets_resolve_to_live_src() -> None:
    """Every ``--cov`` target resolves to an existing path under ``src/``.

    Guards against a stale target left behind by a move/deletion (e.g. the former
    ``specify_cli.render``), proving the basis was re-derived against LIVE ``src/**``.
    """
    scrub = _load_scrub()
    unresolved = [t for t in _all_cov_targets(scrub) if not _dotted_resolves_in_src(t)]
    assert not unresolved, f"--cov targets do not resolve to live src paths: {unresolved}"


def test_group_roots_are_live_on_disk() -> None:
    """Every src root was re-derived against LIVE ``src/**`` — it exists on disk.

    Guards against carrying a stale root (a moved package like the former
    ``src/doctrine/**`` or a deleted one like ``src/specify_cli/render``).
    """
    scrub = _load_scrub()
    missing: list[str] = []
    for group in _groups(scrub):
        name = group.get("group", "<unnamed>")
        for root in group.get("roots", []):
            if not root.startswith("src/"):
                continue
            if not _root_disk_base(root).exists():
                missing.append(f"group {name!r} root {root!r} does not exist on disk")
    assert not missing, "kept groups reference stale src roots:\n" + "\n".join(missing)


# ---------------------------------------------------------------------------
# C-005: dotted --cov form + relative_files preserved
# ---------------------------------------------------------------------------
def test_cov_targets_are_dotted_and_relative_files_preserved() -> None:
    """``--cov`` targets keep dotted (never path) form and ``relative_files=true``.

    Path-form cov args or a dropped ``relative_files`` break multi-``<source>``
    coverage resolution for the downstream aggregators (C-005).
    """
    scrub = _load_scrub()
    bad_form = [t for t in _all_cov_targets(scrub) if "/" in t or t.startswith("src")]
    assert not bad_form, f"--cov targets must be dotted, not path form: {bad_form}"

    pyproject = tomllib.loads(_PYPROJECT_PATH.read_text(encoding="utf-8"))
    relative_files = pyproject.get("tool", {}).get("coverage", {}).get("run", {}).get("relative_files")
    assert relative_files is True, "pyproject [tool.coverage.run].relative_files must remain true (C-005)"
