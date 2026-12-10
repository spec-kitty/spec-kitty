"""The single gate-selection authority (FR-016 / #2476) — consistency, singularity, floor.

``scripts/ci/gate_selection.py`` is the ONE importable authority that answers
"which shards/gates does a diff select". These guards prove:

* **Consistency** — its answers agree with the two hand-authored routing sources
  (the dorny filter block + the job ``if:`` gates) for representative diffs.
* **Singularity / parses-not-re-encodes** — it reads the *real on-disk* router
  YAML; mutating a temp copy of that YAML changes its answer, proving it PARSES
  rather than carrying a second hand-maintained routing map (the #2476 hazard).
  WP17 (completeness oracle) and WP18 (local pre-PR parity) import this same
  module — there is no second parser.
* **Fail-closed (FR-004 / T039)** — an unmapped ``src/**`` change forces run-all;
  ``docs``/``corpus`` are non-src and excluded from the unmatched loop.
* **Non-vacuity floor** — the parsed model is not empty.
"""

from __future__ import annotations

import re

from pathlib import Path

import pytest

from scripts.ci.gate_selection import (
    ACTIVATION_STORE_MODULE_FANOUT,
    ASSET_SURFACE_MODULE_FANOUT,
    BATTERY_SCOPE_GROUP,
    CLI_COMMAND_MODULE_FANOUT,
    DEFAULT_ROUTER_PATH,
    DEPENDENCY_MODULE_FANOUT,
    GROUP_MODULE_FANOUT,
    HEAVY_BATTERY_JOB,
    PACK_PIN_GLOB,
    GateSelection,
    Router,
    _registry_module_names,
    load_router,
    pack_content_groups,
    select_battery_gates,
    select_gates,
    select_modules,
)

pytestmark = pytest.mark.architectural

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _pack_edit_selects(router: Router, path: str) -> frozenset[str]:
    """The modules a change to built-in pack content ``path`` selects (#6480).

    packs/built-in is untracked since #6451, so a content change reaches a PR only as a
    pin-lockfile bump. The path's content groups (gate_selection.PACK_CONTENT_SCOPES)
    must all be triggered by the pin; the answer is the pin's module selection narrowed
    to those groups' fan-out, so a guard still reds when the path's OWN group loses a
    module that another pack group happens to carry.
    """
    assert (_REPO_ROOT / path).is_file(), f"{path} is not on disk (run `make sync-packs`): the pin would be vacuous"
    groups = pack_content_groups(path)
    assert groups, f"{path} is in no PACK_CONTENT_SCOPES group"
    assert groups <= select_gates([PACK_PIN_GLOB], router=router).matched_groups, f"the pin does not trigger {sorted(groups)}"
    return select_modules([PACK_PIN_GLOB], router=router) & frozenset().union(*(GROUP_MODULE_FANOUT[g] for g in groups))


@pytest.fixture(scope="module")
def router() -> Router:
    return load_router()


def _scoped_only(selection: GateSelection, router: Router, paths: list[str]) -> None:
    """The only code shard a non-code diff selects is the heavy battery, as a scoped run (#6994)."""
    assert selection.selected_code_shards <= {HEAVY_BATTERY_JOB}
    if selection.selected_code_shards:
        assert BATTERY_SCOPE_GROUP in selection.matched_groups
        gates = select_battery_gates(paths, router=router)
        assert gates is not None, "a non-code diff must never run the whole battery"


def test_docs_only_diff_selects_zero_code_shards(router: Router) -> None:
    """NFR-002: a docs-only diff selects no code shard beyond a scoped battery run of the gates that read docs (#6994)."""
    paths = ["docs/architecture/status-model.md"]
    selection = select_gates(paths, router=router)
    _scoped_only(selection, router, paths)
    assert not selection.unmatched_src


@pytest.mark.parametrize(
    "path",
    [
        "tests/architectural/test_scanner_parse_fail_closed.py",
        "tests/architectural/_ast_scan.py",
        "tests/architectural/inline_meta_read_allowlist.yaml",
    ],
)
def test_architectural_only_diff_selects_the_heavy_battery(router: Router, path: str) -> None:
    """#5168: a diff confined to ``tests/architectural/**`` runs the battery that owns it.

    The registry gives ``tests/architectural`` no module row -- its only per-PR
    home is ``architectural-heavy`` -- so a src-scoped battery skipped every
    gate/allowlist/helper change there, and a new gate first ran after merge.
    """
    selection = select_gates([path], router=router)
    assert "architectural-heavy" in selection.selected_jobs
    assert selection.selected_code_shards == frozenset({"architectural-heavy"})
    assert not selection.unmatched_src


def test_corpus_only_diff_selects_zero_code_shards(router: Router) -> None:
    """Non-src corpus data selects no code shards and does not trip unmatched."""
    selection = select_gates(["packs/built-in/missions/foo.md"], router=router)
    _scoped_only(selection, router, ["packs/built-in/missions/foo.md"])
    assert not selection.unmatched_src
    # File-specific manifest routing (#6125) must not broaden to the whole missions tree.
    assert select_modules(["packs/built-in/missions/foo.md"], router=router) == frozenset()


def test_src_group_diff_selects_its_group_and_heavy_arch(router: Router) -> None:
    """A change confined to one src group matches that one src-backed group and selects the heavy battery.

    Narrow non-src lanes over the same path (the consolidate git-spawn budget, #8003) may match too.
    """
    selection = select_gates(["src/specify_cli/consolidation/executor.py"], router=router)
    assert selection.matched_groups & router.src_backed_groups == frozenset({"consolidation"})
    assert "architectural-heavy" in selection.selected_code_shards


def test_unmapped_src_change_forces_run_all_fail_closed(router: Router) -> None:
    """FR-004 / T039: a src/** change matched by no group forces run-all, never a silent skip."""
    selection = select_gates(["src/specify_cli/__unmapped_probe__/thing.py"], router=router)
    assert selection.unmatched_src is True
    # run-all: every code shard is selected, not a quiet zero.
    assert selection.selected_code_shards == router.code_shard_jobs
    assert selection.selected_code_shards


def test_docs_and_corpus_are_excluded_from_the_unmatched_loop(router: Router) -> None:
    """T039: data groups can never trip the fail-closed src catch-all."""
    for data_path in ("docs/x.md", "packs/y.md", "kitty-specs/m/spec.md"):
        assert select_gates([data_path], router=router).unmatched_src is False


def test_full_mode_runs_everything(router: Router) -> None:
    """FR-018/FR-019: full mode forces run-all even for a docs-only path set."""
    selection = select_gates(["docs/x.md"], router=router, mode="full")
    assert selection.selected_code_shards == router.code_shard_jobs


def test_fast_arch_gates_are_always_on_and_selected_even_for_docs(router: Router) -> None:
    """The fast always-on arch gates carry no filter group and always run."""
    assert {"terminology", "layer-rules", "architectural-fast"} <= router.always_on_jobs
    selection = select_gates(["docs/x.md"], router=router)
    assert {"terminology", "layer-rules", "architectural-fast"} <= selection.selected_jobs


@pytest.mark.parametrize(
    "path",
    ["docs/x.md", ".github/workflows/ci-router.yml", "src/specify_cli/consolidation/executor.py"],
)
def test_fast_battery_job_is_always_on_and_never_a_code_shard(router: Router, path: str) -> None:
    """FR-003 (#5510): ``architectural-fast`` carries no filter group, so it runs on every PR shape.

    It must never join the code-scoped cone: that would let a docs-only PR skip it, and the
    ratchet/census gates it holds exist to run on exactly that shape.
    """
    assert "architectural-fast" in router.always_on_jobs
    assert "architectural-fast" not in router.code_shard_jobs

    selection = select_gates([path], router=router)

    assert "architectural-fast" in selection.selected_jobs
    assert "architectural-fast" not in selection.selected_code_shards


def test_authority_is_consistent_with_the_two_hand_sources(router: Router) -> None:
    """Every selected code shard's gate references a matched (or run-all) src group.

    This ties the authority's answer back to the two hand-authored sources: a job
    is selected only because its ``if:`` (authority 2) references a group its
    globs (authority 1) matched — never from a private side-table.
    """
    selection = select_gates(["src/specify_cli/status/store.py"], router=router)
    for job in selection.selected_code_shards:
        gate_groups = router.job_gates[job]
        assert gate_groups & (selection.matched_groups | router.src_backed_groups)


def test_authority_parses_the_yaml_not_a_hardcoded_map(tmp_path: Path) -> None:
    """Singularity/anti-#2476: mutating the on-disk router changes the answer.

    If the authority re-encoded a second hand-maintained routing map instead of
    parsing, deleting a group from the YAML would not change its answer. Proving
    the answer tracks the file proves there is one authority: the file, parsed.
    """
    baseline = select_gates(["src/specify_cli/consolidation/x.py"])
    assert "consolidation" in baseline.matched_groups and not baseline.unmatched_src

    # Remove the whole `consolidation` filter block from a temp copy → `consolidation` no longer matches.
    text = DEFAULT_ROUTER_PATH.read_text(encoding="utf-8")
    # Drop the header and every glob line of the block (#7775 gave it more than one glob).
    mutated = re.sub(r"            consolidation:\n(?:              - '[^']*'\n)+", "", text, count=1)
    assert mutated != text, "mutation fixture no longer matches the router — update it"
    router_copy = tmp_path / "ci-router.yml"
    router_copy.write_text(mutated, encoding="utf-8")

    mutated_router = load_router(router_copy)
    after = select_gates(["src/specify_cli/consolidation/x.py"], router=mutated_router)
    # consolidation/** now matches only the `any_src` probe → unmatched → run-all,
    # but crucially the `consolidation` group is no longer among matched groups.
    assert "consolidation" not in after.matched_groups
    assert after.unmatched_src is True


def test_non_vacuity_floor(router: Router) -> None:
    """The parsed model must be non-empty: real groups, code shards, and data groups.

    A content floor (not a cardinality count): the well-known code groups and the
    non-src data groups must be present, so the authority can never pass vacuously
    against an empty or truncated parse.
    """
    # Representative code groups must be present (content check, not a count).
    assert {"consolidation", "status", "cli", "charter", "kernel"} <= router.src_backed_groups
    # The non-src data groups must be present and classified as non-code.
    assert {"docs", "corpus"} <= (router.routing_groups - router.src_backed_groups)
    assert router.code_shard_jobs  # at least one code shard is wired


def test_gate_selection_returns_typed_result(router: Router) -> None:
    """The public API returns the documented dataclass shape for WP17/WP18."""
    selection = select_gates(["docs/x.md"], router=router)
    assert isinstance(selection, GateSelection)
    assert isinstance(selection.selected_jobs, frozenset)
    assert isinstance(selection.selected_code_shards, frozenset)


# ---------------------------------------------------------------------------
# select_modules (mission ci-modules-diff-scoping) — the module-matrix twin
# of select_gates, reusing it rather than re-deriving a second map.
# ---------------------------------------------------------------------------
def _registry_modules() -> frozenset[str]:
    from scripts.ci.gate_selection import _registry_module_names

    return _registry_module_names()


def test_select_modules_full_mode_selects_all_registry_modules(router: Router) -> None:
    """FR-018/FR-019: mode="full" selects every module — run-all, never a
    quiet narrowing of the matrix, even for a docs-only diff. The universe is
    the registry inventory (which includes the non-src ``ci`` module,
    spec-kitty#4386), NOT ``src_backed_groups``."""
    selected = select_modules(["docs/x.md"], router=router, mode="full")
    assert selected == _registry_modules()
    assert selected >= router.src_backed_groups  # every src-backed group is a module


def test_select_modules_unmatched_src_forces_all_registry_modules(router: Router) -> None:
    """FR-004 fail-closed: an unmapped src/** change selects every module."""
    selected = select_modules(["src/specify_cli/__unmapped_probe__/thing.py"], router=router)
    assert selected == _registry_modules()


def test_select_modules_selects_the_ci_module_on_ci_infra_change(router: Router) -> None:
    """spec-kitty#4386 regression guard: the ``ci`` module is a registry row
    whose routing group is non-src (``scripts/ci/**`` + ``.github/workflows/**``).
    A CI-infra change must still select it — intersecting against
    ``src_backed_groups`` would silently drop it and skip ``tests/ci``."""
    assert "ci" not in router.src_backed_groups  # it is genuinely non-src
    assert "ci" in select_modules(["scripts/ci/gate_selection.py"], router=router)
    assert "ci" in select_modules([".github/workflows/ci-modules.yml"], router=router)


PINS_ONLY_PATH = "pins/read-service.source.yaml"


def test_a_pins_only_diff_selects_the_ci_module_and_the_contract_tests(router: Router) -> None:
    """#6915: the contract bundle, tools and conformance fixtures the contract, corpus and glossary suites read are the
    spec-kitty-events extras named by ``pins/*.source.yaml``. A pin bump changes what those suites read, so a diff confined
    to the pin must select the ``ci`` module (the pin gate and the sync tests), the glossary module (the torn-tail goldens)
    and both router jobs that run tests/contract; it is not src, so it never reaches the fail-closed catch-all."""
    assert (_REPO_ROOT / PINS_ONLY_PATH).is_file(), "control: the read-service pin is committed"
    contract_jobs = frozenset(job for job, groups in router.job_gates.items() if "contract_tools" in groups)
    assert "tests-contract-tools" in contract_jobs, "non-vacuity: the contract-tools router job gates on the group"

    selection = select_gates([PINS_ONLY_PATH], router=router)

    assert {"ci", "contract_tools", "corpus", "glossary"} <= selection.matched_groups
    assert contract_jobs | {"tests-corpus-blocking"} <= selection.selected_jobs
    assert {"ci", "glossary"} <= select_modules([PINS_ONLY_PATH], router=router)
    assert not selection.unmatched_src
    unrelated = select_gates(["docs/README.md"], router=router)
    assert not contract_jobs & unrelated.selected_jobs, "control: a docs-only diff does not run the contract tests"


def test_manifest_edit_cannot_mask_an_unmapped_src_change(router: Router) -> None:
    """#6125 fail-closed: a pack pin bump never masks unmapped ``src/**``.

    The pin glob rides NON-src groups, so it stays out of the ``unmatched`` union:
    pin + a ``src/**`` path no named group owns is still run-all, not the pack
    groups' narrow module set.
    """
    unmapped = "src/specify_cli/__unmapped_probe__/thing.py"
    manifest = PACK_PIN_GLOB
    assert select_gates([unmapped, manifest], router=router).unmatched_src is True
    assert select_modules([unmapped, manifest], router=router) == select_modules([], router=router, mode="full")


_MANIFESTS = sorted((_REPO_ROOT / "packs/built-in/missions").glob("*/expected-artifacts.yaml"))


@pytest.mark.parametrize("manifest", [m.relative_to(_REPO_ROOT).as_posix() for m in _MANIFESTS])
def test_manifest_edit_selects_charter_dossier_and_runtime(router: Router, manifest: str) -> None:
    """#6125: a mission-manifest diff selects the modules whose tests read it, per-PR.

    Before, it matched only the non-module ``corpus`` group and selected zero modules.
    """
    assert "mission_manifest" in pack_content_groups(manifest)
    assert frozenset({"charter", "dossier", "specify_cli_runtime"}) <= _pack_edit_selects(router, manifest)


def test_group_module_fanout_is_wired(router: Router) -> None:
    """The fan-out is non-vacuous and points at real groups and registry modules.

    Kept out of the parametrized test above: an empty manifest glob would turn that
    test into a single skip, so this is where an empty glob must fail.
    """
    assert len(_MANIFESTS) >= 4, "the manifest glob matched too little: the selection gate would be vacuous"
    assert GROUP_MODULE_FANOUT["mission_manifest"] == frozenset({"charter", "dossier", "specify_cli_runtime"})
    # #6166: the chosen target sets, pinned so a future routing change cannot silently shrink them
    # (DIRECTIVE_003 -- the PR records the set + the per-module reason in gate_selection.py).
    assert GROUP_MODULE_FANOUT["mission_pack_content"] == frozenset(
        {"charter", "next", "missions", "execution_context", "dossier", "specify_cli_runtime", "review", "upgrade", "cli"}
    )
    assert GROUP_MODULE_FANOUT["cli_lifecycle"] == frozenset({"agent", "core_misc"})
    assert GROUP_MODULE_FANOUT["mission_type_definitions"] == frozenset({"charter", "core_misc", "upgrade"})
    # #6336: the activation store + internal-pack pin fan out to the charter module only
    # (the non-census table, like CLI_COMMAND_MODULE_FANOUT above).
    assert {"charter_activation": frozenset({"charter"})} == ACTIVATION_STORE_MODULE_FANOUT
    # #6238 / #6605: the dependency fan-out is census-derived; its floor and drift gate live in
    # tests/ci/test_reducer_lock_census.py::test_live_fanout_keys_and_floor.
    # #6221: the non-census cli/commands fan-out is non-empty and generalises cli_lifecycle.
    assert CLI_COMMAND_MODULE_FANOUT, "the cli/commands fan-out must not be empty"
    for group, targets in (
        *GROUP_MODULE_FANOUT.items(),
        *DEPENDENCY_MODULE_FANOUT.items(),
        *CLI_COMMAND_MODULE_FANOUT.items(),
        *ACTIVATION_STORE_MODULE_FANOUT.items(),
        *ASSET_SURFACE_MODULE_FANOUT.items(),
    ):
        assert group in router.filters, f"fan-out group {group!r} is not a router filter group"
        assert targets <= _registry_module_names(), f"fan-out targets of {group!r} are not all registry modules"


# ---------------------------------------------------------------------------
# #6166 — consumer fanout for mission-pack content and cli/commands/lifecycle.py.
# Each pin fixes a historical path (the #6166 Problem table) to the module whose
# test broke because the router selected zero / too-few modules for it. One
# failed shard cancels the matrix, so each regression cost several CI cycles and
# reached `main`. Red-first (charter C-011): the prompt.md and lifecycle.py pins
# are RED on current `main` (recorded before the task-A/B fix); the
# expected-artifacts.yaml pin is already green and is kept as a regression guard.
# ---------------------------------------------------------------------------
def test_manifest_edit_still_selects_dossier_regression_guard(router: Router) -> None:
    """#6166 T0 (green guard): an ``expected-artifacts.yaml`` edit selects ``dossier``.

    Closed by #6131 (issue #6125) via the ``mission_manifest`` fan-out; the #6153
    symptom was a ``dossier`` manifest assertion reaching ``main`` unrun. Pinned to
    the exact historical path so a future routing change cannot silently drop it.
    """
    manifest = "packs/built-in/missions/software-dev/expected-artifacts.yaml"
    assert "dossier" in _pack_edit_selects(router, manifest)


def test_mission_step_prompt_edit_selects_next(router: Router) -> None:
    """#6166 T0 (red-first): a mission-step ``prompt.md`` edit selects the ``next`` module.

    ``tests/next/test_discovery_step_contract.py`` executes the software-dev research
    prompt through runtime resolution (it never names the pack path). #6114 edited the
    prompt and #6156 broke on ``main`` because the router selected zero modules for
    ``packs/built-in/missions/mission-steps/**`` (only the non-module ``corpus`` group
    matched). RED on ``main`` (``select_modules`` == ``frozenset()``); green after task A.
    """
    prompt = "packs/built-in/missions/mission-steps/software-dev/research/prompt.md"
    assert "next" in _pack_edit_selects(router, prompt)


def test_lifecycle_command_edit_selects_agent(router: Router) -> None:
    """#6166 T0 (red-first): a ``cli/commands/lifecycle.py`` edit selects the ``agent`` module.

    ``tests/agent/test_commands.py`` imports ``specify_cli.cli.commands.lifecycle``;
    #6114 changed ``plan``'s signature and #6161 broke on ``main`` because the router
    selected only ``cli`` (``lifecycle.py`` matches the ``cli`` group alone, and the
    ``agent`` row's roots are ``src/specify_cli/agent_utils/**``). RED on ``main``
    (``select_modules`` == ``{'cli'}``); green after task B.
    """
    lifecycle = "src/specify_cli/cli/commands/lifecycle.py"
    selected = select_modules([lifecycle], router=router)
    assert "agent" in selected
    # The fan-out ADDS consumers; it must never displace the owning `cli` module.
    assert "cli" in selected


# #6166 landing review: the first cut of task A routed only mission-steps/**, the
# per-type templates/** and mission.yaml, leaving 59 of the 177 tracked files under
# packs/built-in/missions selecting zero modules -- consumed sub-trees among them.
# One representative path per consumed sub-tree, pinned to a module whose test dirs
# (.github/ci-module-registry.yml) read that sub-tree from the real built-in pack.
_CONSUMED_PACK_SUBTREE_CASES = [
    # runtime/next/runtime_bridge_io.py reads it; tests/next/test_plan_mission_runtime.py
    # opens the real plan/software-dev mission-runtime.yaml.
    ("packs/built-in/missions/plan/mission-runtime.yaml", "next"),
    # tests/runtime/test_bridge_io.py + test_pack_runtime_template_parity.py (execution_context).
    ("packs/built-in/missions/software-dev/mission-runtime.yaml", "execution_context"),
    # tests/charter_offering/missions/test_repository.py asserts the real
    # built-in/software-dev/actions/implement/index.yaml origin.
    ("packs/built-in/missions/software-dev/actions/implement/index.yaml", "charter"),
    # tests/charter_offering/mission_step_contracts + test_* load the shipped step contracts.
    ("packs/built-in/missions/built_in_step_contracts/implement.step-contract.yaml", "charter"),
    # tests/missions/test_mission_type_profile_resolution.py loads the shipped profiles.
    ("packs/built-in/missions/software-dev/governance-profile.yaml", "missions"),
    ("packs/built-in/missions/research/governance-profile.yaml", "charter"),
    # tests/charter* (MissionTypeRepository.default), tests/core/test_mission_creation_identity.py
    # (core_misc; default_missions_root()/"mission_types"), and
    # tests/upgrade/test_activate_builtin_types_migration.py (copies the shipped *.yaml).
    ("packs/built-in/missions/mission_types/software-dev.yaml", "charter"),
    ("packs/built-in/missions/mission_types/software-dev.yaml", "core_misc"),
    ("packs/built-in/missions/mission_types/plan.yaml", "upgrade"),
    # #6637: tests/upgrade/migrations/test_m_4_0_0rc8_retire_stale_mission_template_forks.py
    # asserts the migration leaves the real pack template bytes in place.
    ("packs/built-in/missions/research/templates/task-prompt-template.md", "upgrade"),
]


@pytest.mark.parametrize(("path", "module"), _CONSUMED_PACK_SUBTREE_CASES)
def test_consumed_pack_subtree_edit_selects_its_consumer(router: Router, path: str, module: str) -> None:
    """#6166 landing review (red-first): each consumed pack sub-tree selects its consumer module."""
    assert module in _pack_edit_selects(router, path)


def test_non_consumed_pack_readme_still_selects_zero_modules(router: Router) -> None:
    """A pack README no module test reads keeps selecting zero modules (no blanket glob).

    ``packs/built-in/missions/README.md`` is named only in a docstring of an
    architectural sweep (the always-on battery, not a module); no module test reads it.
    """
    readme = "packs/built-in/missions/README.md"
    assert (_REPO_ROOT / readme).is_file()
    assert pack_content_groups(readme) == frozenset()
    assert select_modules([readme], router=router) == frozenset()


def test_select_modules_single_src_group_selects_only_that_module(router: Router) -> None:
    """A change confined to one src group selects exactly that module."""
    selected = select_modules(["src/specify_cli/consolidation/executor.py"], router=router)
    assert selected == frozenset({"consolidation"})


def test_select_modules_docs_only_selects_zero_modules(router: Router) -> None:
    """NFR-002 twin: a docs-only diff selects no module-registry rows."""
    selected = select_modules(["docs/architecture/status-model.md"], router=router)
    assert selected == frozenset()


def test_select_modules_multi_group_diff_selects_each_matched_module(router: Router) -> None:
    """A status/** change also selects every OTHER module whose registry roots
    overlap it (core_misc/unit/execution_context all own
    src/specify_cli/status/** too) — select_modules preserves the router's
    real overlapping ownership, never narrows to a single "owning" module."""
    selected = select_modules(
        ["src/specify_cli/consolidation/executor.py", "src/specify_cli/status/store.py"],
        router=router,
    )
    assert selected == frozenset({"consolidation", "status", "core_misc", "unit", "execution_context"})


def test_select_modules_returns_frozenset(router: Router) -> None:
    selected = select_modules(["docs/x.md"], router=router)
    assert isinstance(selected, frozenset)


# ---------------------------------------------------------------------------
# spec-kitty#4454 — a tests-only diff must select the SAME module set the
# corresponding src change selects (mirror, never narrow). Before the fix,
# select_modules matched only src/ globs, so a tests/<dir>-only diff selected
# frozenset() and its tests ran in no per-PR shard (a false green). The mapping
# is derived from the registry inventory (test_dirs + canonical root mirror),
# not a hand-authored second map (the #2476 hazard stays closed).
# ---------------------------------------------------------------------------
def test_select_modules_tests_only_change_mirrors_the_src_selection(router: Router) -> None:
    """T006: a diff confined to ``tests/status/**`` selects the status module's
    full group set — identical to the ``src/specify_cli/status/**`` selection,
    not narrowed to a single owning module."""
    tests_only = select_modules(["tests/status/test_store.py"], router=router)
    src_twin = select_modules(["src/specify_cli/status/store.py"], router=router)
    assert tests_only == src_twin
    assert tests_only == frozenset({"status", "core_misc", "execution_context", "unit"})


def test_select_modules_tests_ci_change_selects_the_ci_module(router: Router) -> None:
    """T006: a ``tests/ci/**``-only diff selects the ``ci`` module (previously
    frozenset()), matching the ``scripts/ci/**`` src change — so the tests/ci
    guard suite is actually selected per PR."""
    tests_only = select_modules(["tests/ci/test_ci_module_wiring.py"], router=router)
    assert tests_only == frozenset({"ci"})
    assert tests_only == select_modules(["scripts/ci/gate_selection.py"], router=router)


def test_select_modules_tests_only_diff_is_never_narrower_than_its_src_twin(router: Router) -> None:
    """The mirror property across several representative test trees: a
    tests-only change is never a strict subset of (narrower than) the module
    set its corresponding src change selects."""
    cases = {
        "tests/consolidation/test_x.py": "src/specify_cli/consolidation/executor.py",
        "tests/coordination/test_x.py": "src/specify_cli/coordination/x.py",
        "tests/core/test_x.py": "src/specify_cli/core/x.py",
    }
    for test_path, src_path in cases.items():
        src_twin = select_modules([src_path], router=router)
        tests_only = select_modules([test_path], router=router)
        assert src_twin <= tests_only, f"{test_path}: {sorted(tests_only)} narrows the src twin {sorted(src_twin)}"


# ---------------------------------------------------------------------------
# spec-kitty#4454 reachability + FR-003 / D8 phantom-mirror fix — every registry
# module that owns a tests/ tree must be rooted at a real on-disk directory
# (INV-2) and route SOMEWHERE (never ``frozenset()`` — the #4454 false green).
#
# The pre-fix derivation defaulted a row without explicit ``test_dirs`` to
# ``_canonical_test_mirror(root)`` — the SAME transform ``select_modules`` uses
# internally, so both sides agreed on the PHANTOM ``tests/agent_utils`` for the
# ``agent`` row (whose leaf is ``agent_utils`` but whose real tree is
# ``tests/agent``). The check passed while validating a directory that does not
# exist. FR-003 defaults instead to the real ``tests/{module}`` and asserts every
# derived dir EXISTS on disk, breaking the self-reference without reddening this
# authority gate (C-002 — the RED lands on the NEW coverage guards, never here).
# ---------------------------------------------------------------------------
def _module_test_dirs(row: dict[str, object]) -> list[str]:
    """The tests/ directories a registry module owns, derived from the registry.

    Explicit ``test_dirs`` when the row declares them (the registry's own
    authority); otherwise the real per-module default ``tests/{module}`` — NOT
    ``_canonical_test_mirror`` (which yields the phantom ``tests/agent_utils`` for
    the ``agent`` row and self-references the mirror ``select_modules`` uses, so
    the reachability check validated nothing — FR-003 / D8).
    """
    explicit = row.get("test_dirs")
    if isinstance(explicit, list) and explicit:
        return [str(test_dir) for test_dir in explicit]
    return [f"tests/{row['module']}"]


def _row_has_explicit_test_dirs(row: dict[str, object]) -> bool:
    explicit = row.get("test_dirs")
    return isinstance(explicit, list) and bool(explicit)


def test_every_registry_module_test_tree_is_reachable(router: Router) -> None:
    """T-reach + INV-2 (FR-003 / #4454): every registry module's derived test tree

    (a) is rooted at a directory that EXISTS on disk (INV-2 — no phantom mirror),
    (b) routes to at least one owning module (never ``frozenset()`` — the #4454
        false green where a tests-only change ran in no per-PR shard),
    (c) for rows that DECLARE explicit ``test_dirs``, routes back to that very
        module (strict self-reachability).

    (a) and (b) apply to EVERY row. Strict self-reachability (c) is scoped to
    explicit-``test_dirs`` rows: a row without them defaults to ``tests/{module}``
    which may legitimately route its tree to OTHER modules — the ``agent`` row's
    ``tests/agent`` routes to ``[cli, execution_context]`` (its own-root coverage
    debt, tracked by the foreign-coverage guard), not a phantom. INV-2 + non-empty
    routing still fail closed for any future phantom mirror or route-nowhere tree.
    """
    from scripts.ci.gate_selection import _registry_rows

    problems: list[str] = []
    for row in _registry_rows():
        module = str(row["module"])
        explicit = _row_has_explicit_test_dirs(row)
        for test_dir in _module_test_dirs(row):
            if not (_REPO_ROOT / test_dir).is_dir():
                problems.append(f"{module}: derived test dir {test_dir!r} does not exist on disk (INV-2 — phantom mirror)")
                continue
            probe = f"{test_dir}/test_ci_reachability_probe.py"
            selected = select_modules([probe], router=router)
            if not selected:
                problems.append(f"{module}: a tests-only diff in {test_dir!r} routed to no module (spec-kitty#4454 false green)")
            elif explicit and module not in selected:
                problems.append(f"{module}: explicit test_dir {test_dir!r} routed to {sorted(selected)}, not back to {module}")
    assert not problems, "registry module test-tree reachability violations (FR-003 / #4454):\n" + "\n".join(problems)
