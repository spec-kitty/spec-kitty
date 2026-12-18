"""Direct unit tests for ``asset_preparation.build_serialized`` and the
``_serialize_owner`` primitive it shares with ``recheck_assets`` (FR-003,
FR-007, FR-008, C-001, C-005, C-008, NFR-002/003; contracts/startup-asset-
escalation.md P1-P6).

Each test names the requirement it pins in its docstring.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from kernel.locks import SyncMachineFileLock
from kernel.locks import machine_file_lock as _REAL_MACHINE_FILE_LOCK

import specify_cli.runtime.agent_commands as agent_commands
import specify_cli.runtime.agent_skills as agent_skills
import specify_cli.runtime.asset_preparation as asset_preparation
from specify_cli.runtime.asset_preparation import (
    AssetPreparation,
    ObservationRole,
    TornReadError,
    _HELD_LOCKS,
    build_serialized,
    incomplete,
)
from specify_cli.skills.registry import SkillRegistry
from specify_cli.tool_surface.operations import ApplyConsent, OperationRoot

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_ANCHOR_LABEL = "test-owner"

#: The frozen true original, imported directly from ``kernel.locks`` (never
#: read back off ``asset_preparation.machine_file_lock``, which resolves to
#: ``Any`` under mypy's ``specify_cli.*`` ``follow_imports = "skip"`` override
#: -- same precedent as the ``protection_policy`` / ``asset_preservation.
#: backup`` entries in pyproject.toml). Every spy below wraps THIS reference,
#: never whatever is currently installed, so calling a spy helper more than
#: once in the same test (e.g. once for ``recheck_assets``, once for the
#: escalation) never chains through a stale wrapper.


@pytest.fixture(autouse=True)
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Sandbox EVERY test in this module (autouse): several primitive tests
    below drive a REAL ``_serialize_owner``/``machine_file_lock`` acquisition
    (the escalation path is exercised for real, not mocked), and
    ``_cold_install_sentinel`` resolves under ``get_runtime_state_root()``,
    which honors ``SPEC_KITTY_HOME`` -- without this, those calls would touch
    the operator's actual ``~/.spec-kitty*`` state. Also clears the per-agent
    config-root overrides (``tests/conftest.py``'s WP04 per-worker isolation
    always sets ``XDG_CONFIG_HOME`` to a worker-scoped fake home, not this
    test's own ``tmp_path``) so the commands owner's anchor computation
    never spans two unrelated fake homes -- mirrors
    ``tests/specify_cli/runtime/test_agent_commands.py``'s
    ``TestFreshnessPrecheck._isolated_project``.
    """
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("SPEC_KITTY_HOME", str(home / ".kittify"))
    monkeypatch.delenv("OPENCODE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("LLXPRT_CONFIG_HOME", raising=False)
    return home


@pytest.fixture()
def fake_package_assets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    pkg_root = tmp_path / "package"
    missions = pkg_root / "missions"
    (missions / "software-dev").mkdir(parents=True)
    (missions / "software-dev" / "mission.yaml").write_text("test-mission")
    (missions / "software-dev" / "templates").mkdir()
    (missions / "software-dev" / "templates" / "spec.md").write_text("test-template")
    scripts = pkg_root / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "validate.py").write_text("# validate")
    (pkg_root / "AGENTS.md").write_text("# Agents")
    monkeypatch.setenv("SPEC_KITTY_TEMPLATE_ROOT", str(missions))
    return missions


@pytest.fixture()
def fake_skill_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SkillRegistry:
    skills_root = tmp_path / "doctrine_skills"
    skill_dir = skills_root / "spec-kitty-test-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: spec-kitty-test-skill\ndescription: test\n---\n# test\n",
        encoding="utf-8",
    )
    registry = SkillRegistry(skills_root)
    monkeypatch.setattr(agent_skills, "_discover_registry", lambda: registry)
    return registry


@pytest.fixture()
def fake_command_templates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    from specify_cli.shims.registry import PROMPT_DRIVEN_COMMANDS

    templates_dir = tmp_path / "command-templates"
    for command in PROMPT_DRIVEN_COMMANDS:
        step_dir = templates_dir / command
        step_dir.mkdir(parents=True)
        (step_dir / "prompt.md").write_text(f"---\ndescription: {command}\n---\n# {command}\n", encoding="utf-8")
    monkeypatch.setattr(agent_commands, "_get_command_templates_dir", lambda: templates_dir)
    return templates_dir


def _torn(
    lock_paths: tuple[Path, ...] = (),
    anchor: Path | None = None,
    role: ObservationRole = "destination_probe",
) -> TornReadError:
    return TornReadError(
        path=Path("/srv/spec-kitty/owner-assets.json"),
        role=role,
        lock_paths=lock_paths or (Path("/srv/spec-kitty/owner.lock"),),
        anchor=anchor or Path("/srv/spec-kitty"),
    )


def _spy_lock(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Record each REAL lock-path argument ``machine_file_lock`` is called
    with, in order -- concrete evidence for C-008 identity assertions, not
    merely a call count. Always wraps the frozen true original, so calling
    this twice in one test never double-counts through a stale wrapper.
    """
    calls: list[Path] = []

    def fake_lock(
        path: Path,
        *,
        blocking: bool = False,
        timeout_s: float | None = None,
        reentrant: bool = False,
    ) -> SyncMachineFileLock:
        calls.append(path)
        return _REAL_MACHINE_FILE_LOCK(path, blocking=blocking, timeout_s=timeout_s, reentrant=reentrant)

    monkeypatch.setattr(asset_preparation, "machine_file_lock", fake_lock)
    return calls


def _spy_asset_preparation_init(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Count ``AssetPreparation.__init__`` calls, with the primitive's REAL
    signature (never ``*args``/``**kwargs`` forwarding, which mypy correctly
    refuses once the real ``src`` types are visible alongside these tests).
    """
    init_calls = {"n": 0}
    real_init = AssetPreparation.__init__

    def counting_init(
        self: AssetPreparation,
        owner: str,
        root: OperationRoot,
        cache: Path,
        lock_name: str,
        consent: ApplyConsent,
        *,
        known_roots: tuple[Path, ...] = (),
    ) -> None:
        init_calls["n"] += 1
        real_init(self, owner, root, cache, lock_name, consent, known_roots=known_roots)

    monkeypatch.setattr(AssetPreparation, "__init__", counting_init)
    return init_calls


class TestBuildSerializedPrimitive:
    """P1-P6 of contracts/startup-asset-escalation.md, plus FR-007's six cases."""

    def test_clean_first_pass_takes_no_lock(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """P1/C-002: a clean build returns after exactly one call, no lock."""
        lock_calls = _spy_lock(monkeypatch)
        calls = {"n": 0}

        def build() -> str:
            calls["n"] += 1
            return "ok"

        assert build_serialized(build) == "ok"
        assert calls["n"] == 1
        assert lock_calls == []

    def test_destination_tear_then_success_serializes_once(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """P2/FR-008/NFR-003: one destination tear escalates once and
        converges. The cold-home escalation locks EXACTLY the cold-install
        sentinel -- a concrete list, not merely "at least one call".
        """
        lock_path = tmp_path / "owner.lock"
        anchor = tmp_path / "anchor"
        lock_calls = _spy_lock(monkeypatch)
        calls = {"n": 0}

        def build() -> str:
            calls["n"] += 1
            if calls["n"] == 1:
                raise _torn(lock_paths=(lock_path,), anchor=anchor)
            return "converged"

        logger = logging.getLogger("test.build_serialized.destination_tear")
        with caplog.at_level("INFO", logger=logger.name):
            result = build_serialized(build, logger=logger)

        assert result == "converged"
        assert calls["n"] == 2
        info_records = [r for r in caplog.records if r.levelname == "INFO"]
        assert len(info_records) == 1, caplog.messages
        assert "Error" not in info_records[0].message
        assert lock_calls == [asset_preparation._cold_install_sentinel(anchor)], "the escalation must acquire exactly the cold-install sentinel"

    def test_tear_on_both_attempts_propagates_after_two_builds(self, tmp_path: Path) -> None:
        """FR-004: a torn read that recurs under the serialization point is terminal."""
        lock_path = tmp_path / "owner.lock"
        anchor = tmp_path / "anchor"
        calls = {"n": 0}

        def build() -> str:
            calls["n"] += 1
            raise _torn(lock_paths=(lock_path,), anchor=anchor)

        with pytest.raises(TornReadError):
            build_serialized(build)
        assert calls["n"] == 2

    def test_reentrant_held_lock_propagates_without_blocking(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """C-005/P4: a torn read while ANY serialization point is held is
        terminal after exactly one build, with zero lock calls -- never
        blocks on itself. Pinned with an UNRELATED held path (fold 1): C-005
        is non-empty-``_HELD_LOCKS``, not merely a subset check.
        """
        lock_calls = _spy_lock(monkeypatch)
        unrelated = tmp_path / "unrelated.lock"
        token = _HELD_LOCKS.set(frozenset({unrelated}))
        calls = {"n": 0}
        try:

            def build() -> str:
                calls["n"] += 1
                raise _torn(lock_paths=(tmp_path / "owner.lock",), anchor=tmp_path)

            with pytest.raises(TornReadError):
                build_serialized(build)
        finally:
            _HELD_LOCKS.reset(token)
        assert calls["n"] == 1
        assert lock_calls == []

    def test_source_role_tear_refused_without_locking(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """C-001/P3: a source-role torn read propagates after one build, 0 locks."""
        lock_calls = _spy_lock(monkeypatch)
        calls = {"n": 0}

        def build() -> str:
            calls["n"] += 1
            raise _torn(role="source_read")

        with pytest.raises(TornReadError):
            build_serialized(build)
        assert calls["n"] == 1
        assert lock_calls == []

    @pytest.mark.parametrize("error", [ValueError("x"), OSError("y")])
    def test_non_torn_errors_propagate_immediately(self, error: Exception) -> None:
        """P5: any non-``TornReadError`` exception propagates after one build."""
        calls = {"n": 0}

        def build() -> str:
            calls["n"] += 1
            raise error

        with pytest.raises(type(error)):
            build_serialized(build)
        assert calls["n"] == 1

    def test_held_locks_restored_after_return_and_raise(self, tmp_path: Path) -> None:
        """P6: ``_HELD_LOCKS`` equals its entry value after both outcomes."""
        before = _HELD_LOCKS.get()

        def ok_build() -> str:
            return "ok"

        build_serialized(ok_build)
        assert _HELD_LOCKS.get() == before

        torn_then_ok_calls = {"n": 0}

        def torn_then_ok() -> str:
            torn_then_ok_calls["n"] += 1
            if torn_then_ok_calls["n"] == 1:
                raise _torn(lock_paths=(tmp_path / "owner.lock",), anchor=tmp_path)
            return "ok"

        build_serialized(torn_then_ok)
        assert _HELD_LOCKS.get() == before

        def always_torn() -> str:
            raise _torn(lock_paths=(tmp_path / "owner2.lock",), anchor=tmp_path)

        with pytest.raises(TornReadError):
            build_serialized(always_torn)
        assert _HELD_LOCKS.get() == before


class TestAncestorDirectoryNotTornByPeerChildren:
    """spec Assumption / C-001 safety: directory identity excludes mtime."""

    def test_creating_a_child_does_not_tear_the_ancestor_observation(self, tmp_path: Path) -> None:
        ancestor = tmp_path / "ancestor"
        ancestor.mkdir()
        cache = tmp_path / "cache"
        cache.mkdir()
        root = OperationRoot(_ANCHOR_LABEL, "global", tmp_path)
        prepared = AssetPreparation(_ANCHOR_LABEL, root, cache, ".test.lock", ApplyConsent())
        prepared.observe(ancestor / "child", role="destination_probe")
        (ancestor / "new-sibling").mkdir()
        # Re-observing a descendant re-walks the ancestor; must not raise.
        prepared.observe(ancestor / "child", role="destination_probe")


class TestIncompleteDiagnosticCodes:
    """T007.12: incomplete() routes on exception type, never message text."""

    def test_destination_torn_read_gets_asset_torn_read(self) -> None:
        root = OperationRoot(_ANCHOR_LABEL, "global", Path("/tmp"))
        error = _torn(role="destination_probe")
        assessment = incomplete(_ANCHOR_LABEL, root, error)
        assert assessment.diagnostics[0].code == "asset_torn_read"

    def test_source_torn_read_gets_asset_source_drift(self) -> None:
        root = OperationRoot(_ANCHOR_LABEL, "global", Path("/tmp"))
        error = _torn(role="source_read")
        assessment = incomplete(_ANCHOR_LABEL, root, error)
        assert assessment.diagnostics[0].code == "asset_source_drift"

    def test_plain_value_error_gets_global_assets_unavailable(self) -> None:
        root = OperationRoot(_ANCHOR_LABEL, "global", Path("/tmp"))
        assessment = incomplete(_ANCHOR_LABEL, root, ValueError("boom"))
        assert assessment.diagnostics[0].code == "global_assets_unavailable"


class TestNoNestedSerializationPoint:
    """Fold 1 (C-005, stronger): ``_HELD_LOCKS`` holding an UNRELATED path
    makes any torn read terminal, with 0 lock calls -- never only a subset
    check."""

    def test_unrelated_held_path_makes_torn_read_terminal(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        lock_calls = _spy_lock(monkeypatch)
        unrelated = tmp_path / "some-other-owner.lock"
        token = _HELD_LOCKS.set(frozenset({unrelated}))
        try:

            def build() -> str:
                raise _torn(lock_paths=(tmp_path / "this-owner.lock",), anchor=tmp_path)

            with pytest.raises(TornReadError):
                build_serialized(build)
        finally:
            _HELD_LOCKS.reset(token)
        assert lock_calls == []
