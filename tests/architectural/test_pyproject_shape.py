"""Consumed packaging invariants for the published CLI distribution."""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from packaging.requirements import Requirement

pytestmark = pytest.mark.architectural

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PYPROJECT = _REPO_ROOT / "pyproject.toml"
_UV_LOCK = _REPO_ROOT / "uv.lock"
_SRC = _REPO_ROOT / "src"
_SHARED_PACKAGES = ("spec-kitty-events",)
_RETIRED_PACKAGE = "spec-kitty-runtime"
_RETIRED_CONFIG_PACKAGES = ("spec-kitty-runtime", "websockets", "transitions")
_DOTTED = chr(46)
_SHIPPED_TREES = ("specify_cli", "runtime")
_RETIRED_MYPY_PREFIX = _DOTTED.join(("specify_cli", "sync"))
_DEP_NAME_TERMINATORS = "[=<>!~;@ "
_EXPECTED_SHARED_RANGES = {
    "spec-kitty-events": "spec-kitty-events>=12.0.0,<13",
}


def _load_pyproject() -> dict[str, Any]:
    return tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))


def _load_uv_lock() -> dict[str, Any]:
    return tomllib.loads(_UV_LOCK.read_text(encoding="utf-8"))


# The one sanctioned local source: the optional companion wheel (#6904), resolved from the workspace.
_ALLOWED_UV_SOURCES: dict[str, dict[str, Any]] = {"spec-kitty-services": {"workspace": True}}
_ALLOWED_WORKSPACE_MEMBERS = ["packages/spec-kitty-services"]
_PYPI = "https://pypi.org/simple"
_COMPATIBILITY_MANIFEST = _REPO_ROOT / ".kittify" / "release" / "shared-package-compatibility.json"
_SIMPLE_INDEX_SCRIPT = _REPO_ROOT / "scripts" / "release" / "build_simple_index.py"


def _dep_name(entry: str) -> str:
    for index, char in enumerate(entry):
        if char in _DEP_NAME_TERMINATORS:
            return entry[:index].strip()
    return entry.strip()


def _is_direct_reference(entry: str) -> bool:
    return " @ " in entry


def _metadata_violations(data: dict[str, Any]) -> list[str]:
    dependencies = data.get("project", {}).get("dependencies", [])
    by_name = {_dep_name(entry): entry for entry in dependencies}
    failures: list[str] = []
    for package in _SHARED_PACKAGES:
        entry = by_name.get(package)
        if entry is None:
            failures.append(f"missing consumed dependency {package}")
        elif "==" in entry:
            failures.append(f"exact runtime pin for {package}: {entry}")
        elif _is_direct_reference(entry):
            failures.append(f"unsanctioned direct reference for {package}: {entry}")
    if _RETIRED_PACKAGE in by_name:
        failures.append(f"retired dependency present: {by_name[_RETIRED_PACKAGE]}")

    sources = data.get("tool", {}).get("uv", {}).get("sources", {})
    for package in (*_SHARED_PACKAGES, _RETIRED_PACKAGE):
        if package in sources:
            failures.append(f"committed local source for {package}: {sources[package]!r}")
    if sources != _ALLOWED_UV_SOURCES:
        failures.append(f"[tool.uv.sources] must be exactly {_ALLOWED_UV_SOURCES!r}, found {sources!r}")
    members = data.get("tool", {}).get("uv", {}).get("workspace", {}).get("members")
    if members != _ALLOWED_WORKSPACE_MEMBERS:
        failures.append(f"[tool.uv.workspace].members must be exactly {_ALLOWED_WORKSPACE_MEMBERS!r}, found {members!r}")
    return failures


def _release_index_urls() -> set[str]:
    """The release index URLs the compatibility manifest records (one today)."""
    manifest = json.loads(_COMPATIBILITY_MANIFEST.read_text(encoding="utf-8"))
    return {entry["release_index"].rstrip("/") for entry in manifest["packages"] if "release_index" in entry}


def _release_index_projects() -> set[str]:
    """The projects the release index serves: build_simple_index.PROJECTS, its single authority."""
    spec = importlib.util.spec_from_file_location("build_simple_index", _SIMPLE_INDEX_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered only while it runs, for the dataclasses the script defines.
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
    return set(module.PROJECTS)


def _lock_source_violations(lock: dict[str, Any], release_indexes: set[str], release_projects: set[str]) -> list[str]:
    """Every locked package resolves from PyPI, from this workspace, or from the release index.

    It resolves from the release index only when that index serves it. uv takes a package from
    the first index that lists it, so this is what keeps an added index from moving any locked
    package off PyPI (dependency confusion), however the index is configured.
    """
    failures: list[str] = []
    for package in lock.get("package", []):
        name, source = package.get("name"), package.get("source", {})
        if "editable" in source or "virtual" in source or "workspace" in source:
            continue
        registry = str(source.get("registry", "")).rstrip("/")
        if registry == _PYPI:
            continue
        if registry in release_indexes and name in release_projects:
            continue
        failures.append(f"{name} locks from {source!r}: only PyPI, this workspace, or the release index for a project it serves")
    return failures


def _imported_first_party_packages(src_root: Path) -> set[str]:
    first_party = {child.name for child in src_root.iterdir() if child.is_dir() and any(child.rglob("*.py"))}
    imported: set[str] = set()
    for shipped_tree in _SHIPPED_TREES:
        for path in (src_root / shipped_tree).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module]
                else:
                    continue
                imported.update(name.split(".", 1)[0] for name in names if name.split(".", 1)[0] in first_party)
    return imported


def _missing_wheel_packages(data: dict[str, Any], src_root: Path) -> set[str]:
    configured = {Path(path).name for path in data["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]}
    return _imported_first_party_packages(src_root) - configured


def test_published_metadata_uses_consumable_shared_dependencies() -> None:
    """Published metadata must remain installable outside the checkout."""
    data = _load_pyproject()
    assert data["project"]["dependencies"]
    assert _metadata_violations(data) == []

    exact_pin = copy.deepcopy(data)
    exact_pin["project"]["dependencies"] = [
        "spec-kitty-events==6.1.0" if _dep_name(entry) == "spec-kitty-events" else entry for entry in exact_pin["project"]["dependencies"]
    ]
    assert _metadata_violations(exact_pin)

    local_source = copy.deepcopy(data)
    local_source.setdefault("tool", {}).setdefault("uv", {}).setdefault("sources", {})["spec-kitty-events"] = {"path": "../spec-kitty-events", "editable": True}
    assert _metadata_violations(local_source)


def test_shared_dependencies_use_public_pypi_ranges() -> None:
    """Published metadata consumes each shared package as a bounded release range.

    spec-kitty-events (GitHub-released only since 12.0.0) resolves from the release
    index; test_locked_packages_resolve_only_from_pypi_or_the_release_index checks where every locked package resolves.
    """
    data = _load_pyproject()
    dependencies = data["project"]["dependencies"]
    by_name = {_dep_name(entry): entry for entry in dependencies}
    assert {package: by_name[package] for package in _SHARED_PACKAGES} == _EXPECTED_SHARED_RANGES
    assert _metadata_violations(data) == []

    for package in _SHARED_PACKAGES:
        direct_reference = f"{package} @ git+https://github.com/Priivacy-ai/{package}@{'0' * 40}"
        mutated = copy.deepcopy(data)
        mutated["project"]["dependencies"] = [direct_reference if _dep_name(entry) == package else entry for entry in dependencies]
        assert _metadata_violations(mutated)


def test_locked_packages_resolve_only_from_pypi_or_the_release_index() -> None:
    """No locked package resolves from an index other than PyPI or, for a project it serves, the release index."""
    lock = _load_uv_lock()
    release_indexes, release_projects = _release_index_urls(), _release_index_projects()
    assert release_indexes, "the compatibility manifest names no release index"
    assert _lock_source_violations(lock, release_indexes, release_projects) == []

    release_index = next(iter(release_indexes))
    mirrored = copy.deepcopy(lock)
    pypi_package = next(p for p in mirrored["package"] if p.get("source", {}).get("registry") == _PYPI)
    pypi_package["source"] = {"registry": "https://example.com/simple/"}
    assert [f for f in _lock_source_violations(mirrored, release_indexes, release_projects) if pypi_package["name"] in f]

    shadowed = copy.deepcopy(lock)
    pypi_package = next(p for p in shadowed["package"] if p.get("source", {}).get("registry") == _PYPI)
    pypi_package["source"] = {"registry": release_index}
    assert [f for f in _lock_source_violations(shadowed, release_indexes, release_projects) if pypi_package["name"] in f]


def test_events_dependency_floor_rejects_pre_v10_contract() -> None:
    """The events 10 floor rejects the retired pre-10 ranges (incl. the
    former ``>=9,<10`` launch-train pin) so the CLI cannot regress off the
    10.x reducer-precedence contract (#4990)."""
    data = _load_pyproject()
    dependencies = data["project"]["dependencies"]
    data["project"]["dependencies"] = ["spec-kitty-events>=9,<10" if _dep_name(entry) == "spec-kitty-events" else entry for entry in dependencies]

    failures = _dependency_config_violations(data, {"package": []}, "", "")
    assert "retired spec-kitty-events range in project.dependencies: spec-kitty-events>=9,<10" in failures


def test_wheel_contains_every_first_party_runtime_import() -> None:
    """A clean wheel must contain every first-party package shipped code imports."""
    data = _load_pyproject()
    imported = _imported_first_party_packages(_SRC)
    assert imported
    assert _missing_wheel_packages(data, _SRC) == set()

    omitted = copy.deepcopy(data)
    victim = sorted(imported)[0]
    packages = omitted["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]
    omitted["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] = [path for path in packages if Path(path).name != victim]
    assert _missing_wheel_packages(omitted, _SRC) == {victim}


def _dependency_line(name: str) -> str:
    """Return the raw ``pyproject.toml`` line declaring dependency ``name``.

    ``tomllib`` discards comments, so the inline justification comment (e.g.
    ``# HTTP client for batch sync``) can only be checked against the raw text.
    """
    for line in _PYPROJECT.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith(f'"{name}') or stripped.startswith(f"'{name}"):
            return line
    raise AssertionError(f"no pyproject.toml dependency line found for {name!r}")


def test_requests_dependency_comment_names_its_real_retained_consumer() -> None:
    """R3-T1 (m1-contract-drafts/R3.md §2.7): ``requests`` is kept because
    ``charter_packs/sources/{https_source,api_source}.py`` import it — a
    consumer unrelated to the retired batch-sync/dossier transport
    (``delivery/receivers.py``, R2's physical-deletion scope). The stale
    "batch sync" justification comment must not survive the transport
    module's eventual removal and mislead a future reader into deleting a
    dependency the charter pack fetchers still need (§2.7 false-positive
    guard, D1). The fetchers moved from ``specify_cli/doctrine/sources`` to
    ``specify_cli/charter_packs/sources`` (mission charter-pack-cutover-01M491G6, FR-010).
    """
    line = _dependency_line("requests")
    assert "batch sync" not in line.lower(), f"requests' pyproject.toml comment still cites the retired batch-sync transport as its reason to exist: {line!r}"

    # The dependency itself must stay declared — charter pack HTTP/API
    # sources are retained, non-transport consumers (§2.7).
    pack_sources = _SRC / "specify_cli" / "charter_packs" / "sources"
    consumers = [path for path in ("https_source.py", "api_source.py") if "import requests" in (pack_sources / path).read_text(encoding="utf-8")]
    assert consumers == ["https_source.py", "api_source.py"], f"expected both charter pack source fetchers to import requests directly; found: {consumers}"


def _dependency_table_entries(data: dict[str, Any]) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    build_system = data.get("build-system", {})
    entries.extend(("build-system.requires", entry) for entry in build_system.get("requires", []))
    project = data.get("project", {})
    entries.extend(("project.dependencies", entry) for entry in project.get("dependencies", []))
    for group, group_entries in project.get("optional-dependencies", {}).items():
        entries.extend((f"project.optional-dependencies.{group}", entry) for entry in group_entries)
    for group, group_entries in data.get("dependency-groups", {}).items():
        entries.extend((f"dependency-groups.{group}", entry) for entry in group_entries)
    return entries


def _dependency_config_violations(
    data: dict[str, Any],
    lock: dict[str, Any],
    pyproject_text: str,
    makefile_text: str,
) -> list[str]:
    failures: list[str] = []
    for table, entry in _dependency_table_entries(data):
        package = _dep_name(entry)
        if package in _RETIRED_CONFIG_PACKAGES:
            failures.append(f"retired dependency in {table}: {entry}")
        if package == "spec-kitty-events" and not Requirement(entry).specifier.contains("12.0.0"):
            failures.append(f"retired spec-kitty-events range in {table}: {entry}")

    sources = data.get("tool", {}).get("uv", {}).get("sources", {})
    failures.extend(f"retired dependency source: {package}" for package in _RETIRED_CONFIG_PACKAGES if package in sources)
    locked_names = {item.get("name") for item in lock.get("package", [])}
    failures.extend(f"retired dependency in uv.lock: {package}" for package in _RETIRED_CONFIG_PACKAGES if package in locked_names)

    for override in data.get("tool", {}).get("mypy", {}).get("overrides", []):
        modules = override.get("module", [])
        modules = [modules] if isinstance(modules, str) else modules
        failures.extend(f"retired mypy override: {module}" for module in modules if module.startswith(_RETIRED_MYPY_PREFIX))

    also_copy = data.get("tool", {}).get("mutmut", {}).get("also_copy", [])
    also_copy = [also_copy] if isinstance(also_copy, str) else also_copy
    failures.extend(f"retired mutmut copy: {path}" for path in also_copy if path.startswith("src/specify_cli/sync"))

    if "_real_port_suites" in makefile_text:
        failures.append("Makefile still names _real_port_suites")
    if "http client for batch sync" in pyproject_text.lower():
        failures.append("pyproject.toml still cites the retired batch-sync HTTP client")
    return sorted(failures)


def test_dependency_and_config_shape_has_no_retired_subsystems() -> None:
    data = _load_pyproject()
    lock = _load_uv_lock()
    pyproject_text = _PYPROJECT.read_text(encoding="utf-8")
    makefile_text = (_REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert _dependency_config_violations(data, lock, pyproject_text, makefile_text) == []


def test_dependency_config_guard_rejects_planted_fixture(tmp_path: Path) -> None:
    pyproject_path = tmp_path / "pyproject.toml"
    lock_path = tmp_path / "uv.lock"
    makefile_path = tmp_path / "Makefile"
    pyproject_path.write_text(
        "\n".join(
            [
                "[build-system]",
                'requires = ["spec-kitty-runtime>=1"]',
                "[project]",
                'dependencies = ["websockets", "spec-kitty-events<8"]',
                "[project.optional-dependencies]",
                'bad = ["spec-kitty-runtime"]',
                "[dependency-groups]",
                'bad = ["websockets"]',
                "[tool.uv.sources]",
                'spec-kitty-runtime = { path = "../runtime" }',
                "[tool.mutmut]",
                'also_copy = "src/specify_cli/sync/"',
                "[[tool.mypy.overrides]]",
                f'module = "{_RETIRED_MYPY_PREFIX}*"',
                "# HTTP client for batch sync",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    lock_path.write_text(
        "\n".join(
            [
                "[[package]]",
                'name = "spec-kitty-runtime"',
                "[[package]]",
                'name = "websockets"',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    makefile_path.write_text("test-fast:\n\tuv run pytest tests/_real_port_suites.py\n", encoding="utf-8")
    failures = _dependency_config_violations(
        tomllib.loads(pyproject_path.read_text(encoding="utf-8")),
        tomllib.loads(lock_path.read_text(encoding="utf-8")),
        pyproject_path.read_text(encoding="utf-8"),
        makefile_path.read_text(encoding="utf-8"),
    )
    assert "retired dependency in build-system.requires: spec-kitty-runtime>=1" in failures
    assert "retired dependency in project.dependencies: websockets" in failures
    assert "retired spec-kitty-events range in project.dependencies: spec-kitty-events<8" in failures
    assert "retired dependency source: spec-kitty-runtime" in failures
    assert "retired dependency in uv.lock: websockets" in failures
    assert f"retired mypy override: {_RETIRED_MYPY_PREFIX}*" in failures
    assert "retired mutmut copy: src/specify_cli/sync/" in failures
    assert "Makefile still names _real_port_suites" in failures
    assert "pyproject.toml still cites the retired batch-sync HTTP client" in failures


# Plugins the `make test-fast` / `make test-full` targets require at import time
# but which are declared in the `test` OPTIONAL extra (installed only with
# `--extra test`). Because the targets run `uv run --frozen pytest`, a fresh lane
# worktree provisions only the DEFAULT groups (the dev group), so each of these
# MUST also be mirrored into `[dependency-groups].dev` or an architectural-style
# test run from inside a lane false-reds with `ModuleNotFoundError` (#5160
# friction 2; pytest-xdist/pytest-timeout are prior instances of the same class).
_DEV_GROUP_REQUIRED_TEST_PLUGINS: frozenset[str] = frozenset({"pytest-xdist", "pytest-timeout", "pytestarch"})


def _dev_group_plugin_violations(data: dict[str, Any]) -> list[str]:
    dev_entries = data.get("dependency-groups", {}).get("dev", [])
    dev_by_name = {_dep_name(entry): entry for entry in dev_entries}
    test_extra = data.get("project", {}).get("optional-dependencies", {}).get("test", [])
    test_by_name = {_dep_name(entry): entry for entry in test_extra}
    failures: list[str] = []
    for plugin in sorted(_DEV_GROUP_REQUIRED_TEST_PLUGINS):
        if plugin not in dev_by_name:
            failures.append(
                f"{plugin} is required by make test-fast/test-full without --all-extras but is missing from [dependency-groups].dev (lane venvs would false-red)"
            )
            continue
        # Keep the dev-group pin equal to the `test` extra pin so a plain
        # `uv sync` and `uv sync --extra test` resolve the same version (no
        # uv.lock drift).
        if plugin in test_by_name and dev_by_name[plugin] != test_by_name[plugin]:
            failures.append(f"{plugin} pin drifts between dev group ({dev_by_name[plugin]}) and test extra ({test_by_name[plugin]})")
    return failures


def test_dev_group_mirrors_test_plugins_needed_without_extras() -> None:
    """#5160 friction 2: every pytest plugin the make targets need at import time
    must live in the dev group, so a lane worktree's `uv run --frozen` venv can
    run the architectural suite without `--all-extras`."""
    assert _dev_group_plugin_violations(_load_pyproject()) == []


def test_dev_group_plugin_guard_rejects_missing_mirror() -> None:
    """The guard fails closed when a required plugin is absent from the dev group."""
    planted = {
        "project": {"optional-dependencies": {"test": ["pytestarch>=4.0.0"]}},
        "dependency-groups": {"dev": ["pytest-xdist>=3.8.0", "pytest-timeout>=2.2.0"]},
    }
    failures = _dev_group_plugin_violations(planted)
    assert any("pytestarch" in failure and "missing" in failure for failure in failures)


# Lint tools the test suite and the WP validation gates shell out to as
# ``python -m ruff`` / ``python -m mypy``. They are declared in the `lint`
# OPTIONAL extra, which a plain `uv sync` (the default groups: the dev group)
# does not install — so a lane worktree false-reds with
# ``ModuleNotFoundError: No module named 'mypy'`` (#5064). Mirror them here.
_DEV_GROUP_REQUIRED_LINT_TOOLS: frozenset[str] = frozenset({"ruff", "mypy"})


def _dev_group_lint_tool_violations(data: dict[str, Any]) -> list[str]:
    dev_entries = data.get("dependency-groups", {}).get("dev", [])
    dev_by_name = {_dep_name(entry): entry for entry in dev_entries}
    lint_extra = data.get("project", {}).get("optional-dependencies", {}).get("lint", [])
    lint_by_name = {_dep_name(entry): entry for entry in lint_extra}
    failures: list[str] = []
    for tool in sorted(_DEV_GROUP_REQUIRED_LINT_TOOLS):
        if tool not in dev_by_name:
            failures.append(
                f"{tool} is invoked as `python -m {tool}` by the test suite/gates but is missing from [dependency-groups].dev (a plain `uv sync` would false-red)"
            )
            continue
        # Keep the dev-group pin equal to the `lint` extra pin so a plain `uv sync`
        # and `uv sync --extra lint` resolve the same version (no uv.lock drift).
        if tool in lint_by_name and dev_by_name[tool] != lint_by_name[tool]:
            failures.append(f"{tool} pin drifts between dev group ({dev_by_name[tool]}) and lint extra ({lint_by_name[tool]})")
    return failures


def test_dev_group_mirrors_lint_tools_needed_without_extras() -> None:
    """#5064: ruff and mypy must be installed by a plain `uv sync`, because the
    test suite and WP gates run them through the same interpreter."""
    assert _dev_group_lint_tool_violations(_load_pyproject()) == []


def test_dev_group_lint_tool_guard_rejects_missing_mirror() -> None:
    """The guard fails closed when a lint tool is absent from the dev group."""
    planted = {
        "project": {"optional-dependencies": {"lint": ["ruff>=0.4.0", "mypy>=1.10.0"]}},
        "dependency-groups": {"dev": ["ruff>=0.4.0"]},
    }
    failures = _dev_group_lint_tool_violations(planted)
    assert any("mypy" in failure and "missing" in failure for failure in failures)


def test_dev_group_lint_tool_guard_rejects_pin_drift() -> None:
    """The guard fails closed when a mirrored pin drifts from the `lint` extra."""
    planted = {
        "project": {"optional-dependencies": {"lint": ["ruff>=0.4.0", "mypy>=1.10.0"]}},
        "dependency-groups": {"dev": ["ruff>=0.4.0", "mypy>=1.9.0"]},
    }
    failures = _dev_group_lint_tool_violations(planted)
    assert any("mypy" in failure and "drifts" in failure for failure in failures)
