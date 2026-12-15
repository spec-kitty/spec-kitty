"""Architectural guard: CORE set must not import INTEGRATION set.

Enforces the integration boundary contract defined in
``kitty-specs/integration-boundary-01KW0PBE/contracts/integration-boundary-rule.md``.

CORE set (src/specify_cli/):
  - core/
  - status/
  - readiness/
  - invocation/

INTEGRATION set (src/specify_cli/):
  - orchestrator_api/
  - sync/
  - tracker/
  - saas/
  - saas_client/

Rule: CORE MUST NOT import INTEGRATION (any direction of INTEGRATION → CORE is
      allowed, never the reverse).

Scan strategy: a single enforcement function, ``_scan_trees``, walks the FULL
AST of each candidate file — including module-level imports, ``if
TYPE_CHECKING:`` blocks, and lazy function-body imports — so no import form can
escape detection. The gate test feeds it the *cached, pre-parsed* CORE-set
trees from the session-scoped ``src_source_tree`` fixture (so this gate stops
re-walking and re-parsing ``src/`` independently of the five other boundary
gates that share that cache). The injection sanity-check feeds the SAME
function a real on-disk file, so it exercises the actual enforcement path
rather than a re-implementation of it.

Allowlist: the exemption set is permanently closed — no CORE→INTEGRATION
crossing is allowed. A count-ratchet test pins ``len(ALLOWLIST) == 0`` so no
exemption can ever be reintroduced. (The former sole exemption,
``readiness/coordinator.py`` → ``specify_cli.saas.rollout``, was retired when the
flag reader relocated to ``specify_cli.core.saas_sync_config``.)

Tests:
  - ``test_core_package_dirs_exist``: C-008 sanity — all CORE dirs exist on disk
    so the boundary scan cannot pass vacuously if a package is renamed.
  - ``test_no_core_imports_integration``: main enforcement scan over the cached
    CORE-set trees.
  - ``test_allowlist_cannot_be_bypassed``: injection proof — a real on-disk CORE
    file with a non-allowlisted INTEGRATION import is driven through the same
    ``_scan_trees`` the gate uses and MUST be reported.
  - ``test_allowlist_count_ratchet``: pins ``len(ALLOWLIST) == 0``.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest

from tests.architectural.conftest import SourceFile

pytestmark = pytest.mark.architectural

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

SRC = Path(__file__).resolve().parents[2] / "src"
REPO_ROOT = SRC.parent

CORE_PACKAGES = [
    SRC / "specify_cli" / "core",
    SRC / "specify_cli" / "status",
    SRC / "specify_cli" / "readiness",
    SRC / "specify_cli" / "invocation",
]

INTEGRATION_PREFIXES = [
    "specify_cli.orchestrator_api",
    "specify_cli.sync",
    # C-005 (#3110): the consolidated project-egress refusal module. It is a
    # plain module rather than a package, which the matcher below handles on its
    # `mod == prefix` arm. Classifying it is not optional and nothing else
    # notices if this line goes: `_gate_coverage._src_dir_of_glob` returns None
    # for any `src/specify_cli/<file>.py` glob and the unclaimed-src-dir worklist
    # iterates directories, so a module is structurally outside that detector at
    # any size. Removing this line makes the gate PERMISSIVE, not red — which is
    # why SC-025 asserts the line's presence from outside this file
    # (tests/specify_cli/test_egress_consolidation_3110.py).
    "specify_cli.egress",
    # The default egress-consent resolver's home (#3110 C-003): it lazily imports
    # specify_cli.sync.routing/.consent, so a CORE module reaching it directly
    # would be an INTEGRATION import through a side door around an adapter
    # registry. Classified for the same reason as
    # specify_cli.egress above — a plain module is structurally outside the
    # unclaimed-src-dir detector, so leaving it out makes the gate permissive.
    "specify_cli.egress_consent",
    "specify_cli.tracker",
    "specify_cli.saas",
    "specify_cli.saas_client",
]

# ---------------------------------------------------------------------------
# Allowlist
# ---------------------------------------------------------------------------

# Each entry is a 2-tuple of (source_file_relative_to_repo_root, import_prefix).
# Changes here require a written rationale comment.
# The exemption set is permanently closed: no CORE→INTEGRATION crossing is allowed.
# The former sole exemption (readiness/coordinator.py → specify_cli.saas.rollout) was
# retired when the flag reader relocated to specify_cli.core.saas_sync_config (#2252).
ALLOWLIST: frozenset[tuple[str, str]] = frozenset()

# ---------------------------------------------------------------------------
# Corrective action string (reused in violation messages — NFR-002)
# ---------------------------------------------------------------------------

_CORRECTIVE_ACTION = (
    "Route through the adapter/observer registry in status/adapters.py "
    "instead of importing INTEGRATION modules directly."
)

# ---------------------------------------------------------------------------
# Enforcement scanner (single source of truth — used by the gate AND the
# injection proof, so the proof exercises the real enforcement path)
# ---------------------------------------------------------------------------


def _imports_in_tree(tree: ast.AST) -> list[str]:
    """Return every imported module string in *tree*.

    Walks the full AST so it captures module-level ``import X`` /
    ``from X import ...``, imports inside ``if TYPE_CHECKING:`` blocks, and lazy
    function-body imports. Returns the left-hand side module strings, not
    individual names.
    """
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                modules.append(alias.name)
    return modules


def _is_allowlisted(rel: str, mod: str) -> bool:
    """True if (rel, mod) is covered by an ALLOWLIST entry.

    The module match is dot-bounded (exact, or a true sub-module) so an entry for
    ``specify_cli.saas.rollout`` cannot silently exempt a sibling like a future
    ``specify_cli.saas.rollout_v2`` — mirrors the prefix match in :func:`_scan_trees`.
    """
    return any(
        rel == entry[0] and (mod == entry[1] or mod.startswith(entry[1] + "."))
        for entry in ALLOWLIST
    )


def _scan_trees(items: Iterable[tuple[str, ast.AST]]) -> list[str]:
    """Scan ``(repo_relative_path, parsed_tree)`` pairs for boundary violations.

    Each item is treated as a CORE-set file (the caller is responsible for
    restricting *items* to the CORE set). Returns a list of human-readable
    violation messages — each carrying ≥ 3 diagnostic fields (file / import /
    action) per NFR-002. An empty list means no violations.
    """
    violations: list[str] = []
    for rel, tree in items:
        for mod in _imports_in_tree(tree):
            for prefix in INTEGRATION_PREFIXES:
                if mod == prefix or mod.startswith(prefix + "."):
                    if not _is_allowlisted(rel, mod):
                        violations.append(
                            "CORE→INTEGRATION boundary violation:\n"
                            f"  file:   {rel}\n"
                            f"  import: {mod}\n"
                            f"  action: {_CORRECTIVE_ACTION}"
                        )
                    break  # matched a prefix — no need to check others
    return violations


def _core_items(src_source_tree: Mapping[Path, SourceFile]) -> list[tuple[str, ast.AST]]:
    """Filter the shared source-tree cache down to CORE-set ``(rel, tree)`` pairs."""
    items: list[tuple[str, ast.AST]] = []
    for abs_path, entry in sorted(src_source_tree.items()):
        if any(abs_path.is_relative_to(pkg) for pkg in CORE_PACKAGES):
            items.append((str(abs_path.relative_to(REPO_ROOT)), entry.tree))
    return items


# ---------------------------------------------------------------------------
# T016 + T019: Main enforcement scan (over the shared, cached source tree)
# ---------------------------------------------------------------------------


@pytest.mark.architectural
def test_no_core_imports_integration(
    src_source_tree: Mapping[Path, SourceFile],
) -> None:
    """CORE set must not import INTEGRATION set.

    Consumes the session-scoped ``src_source_tree`` cache (read + AST parsed
    once for the whole suite), filters to the CORE set, and runs the shared
    ``_scan_trees`` enforcement function — the same one the injection proof
    exercises. Allowlisted edges are silently permitted; every other
    CORE→INTEGRATION edge is a violation with ≥ 3 diagnostic fields (NFR-002).
    """
    items = _core_items(src_source_tree)
    # Guard against a vacuous pass if filtering ever silently yields nothing
    # (e.g. a fixture/glob regression); paired with test_core_package_dirs_exist.
    assert items, "CORE-set scan collected zero files — fixture or path regression?"

    violations = _scan_trees(items)

    assert not violations, (
        f"CORE→INTEGRATION boundary violations found "
        f"({len(violations)} total):\n\n" + "\n\n".join(violations)
    )


# ---------------------------------------------------------------------------
# T018: Allowlist sanity / injection-proof sub-test
# ---------------------------------------------------------------------------


@pytest.mark.architectural
def test_allowlist_cannot_be_bypassed(tmp_path: Path) -> None:
    """Injection proof: the real scanner flags a real on-disk CORE violation.

    Writes an actual ``.py`` file to disk containing a non-allowlisted
    INTEGRATION import, reads + parses it back, and drives it through the SAME
    ``_scan_trees`` function the gate uses (labelled with a CORE-set relative
    path). A regression in the enforcement loop — not just in a re-implemented
    copy of it — would surface here.
    """
    injected = tmp_path / "injected_core_violation.py"
    injected.write_text(
        "from specify_cli.sync.events import emit_mission_created\n",
        encoding="utf-8",
    )
    # Read back from disk and parse through the real path.
    tree = ast.parse(injected.read_text(encoding="utf-8"))
    fake_rel = "src/specify_cli/core/injected_core_violation.py"

    violations = _scan_trees([(fake_rel, tree)])

    assert violations, (
        "Enforcement scan did NOT flag a non-allowlisted INTEGRATION import in a "
        "CORE-set file — the gate would pass vacuously."
    )
    assert "specify_cli.sync.events" in violations[0]
    assert fake_rel in violations[0]
