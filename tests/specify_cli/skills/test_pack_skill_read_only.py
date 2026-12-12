"""Read-only catalog resolution (WP04 review cycle 2).

Resolution with ``stage=False`` and skill-installation assessment never write
(no staging, no rmtree).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from specify_cli.skills.catalog import resolve_project_skill_catalog
from specify_cli.skills.installer import assess_skill_installation
from specify_cli.tool_surface.operations import ApplyConsent, AssessmentInputs, OperationRoot
from tests.charter import skill_pack_support as support

pytestmark = [pytest.mark.integration]

STAGING = Path(".kittify/runtime/pack-skills")
CONFIG = "agents:\n  available:\n    - claude\n    - codex\n"
DEPLOY_HELPER_IN_FORCE: dict[str, list[str]] = {"activated_skills": ["deploy-helper"]}


def _tree(root: Path) -> dict[str, object]:
    return {
        p.relative_to(root).as_posix(): ("link", os.readlink(p)) if p.is_symlink() else ("dir" if p.is_dir() else p.read_bytes()) for p in sorted(root.rglob("*"))
    }


@pytest.fixture(autouse=True)
def _home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


def _project(tmp_path: Path, *, namespace: str | None = "acme") -> Path:
    pack = tmp_path / "pack"
    pack.mkdir()
    support.write_skill(pack, "deploy-helper")
    support.write_org_charter(pack, namespace=namespace)
    root = tmp_path / "project"
    root.mkdir()
    support.write_config(root, pack, extra=CONFIG, ledger=DEPLOY_HELPER_IN_FORCE)
    return root


def test_read_only_resolution_never_writes_but_still_lists_the_pack_skill(tmp_path: Path) -> None:
    project = _project(tmp_path)
    before = _tree(project)

    registry = resolve_project_skill_catalog(project, stage=False)

    skill = registry.get_skill("acme-deploy-helper")
    assert skill is not None and skill.origin == "pack"
    assert project not in skill.skill_md.parents
    assert _tree(project) == before and not (project / STAGING).exists()


def test_read_only_resolution_leaves_an_existing_staging_root_untouched(tmp_path: Path) -> None:
    project = _project(tmp_path)
    stale = project / STAGING / "stale" / "SKILL.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("old", encoding="utf-8")
    before = _tree(project)
    resolve_project_skill_catalog(project, stage=False)
    assert _tree(project) == before


def test_an_unused_empty_staging_root_is_not_removed(tmp_path: Path) -> None:
    project = tmp_path / "plain"
    (project / STAGING).mkdir(parents=True)
    support.write_config(project, None, ledger={"activated_skills": []})
    resolve_project_skill_catalog(project)
    assert (project / STAGING).is_dir()


def test_assessment_writes_nothing(tmp_path: Path) -> None:
    project = _project(tmp_path)
    before = _tree(project)

    registry = resolve_project_skill_catalog(project, stage=False)
    inputs = AssessmentInputs(OperationRoot("project", "project", project.absolute()), consent=ApplyConsent(automatic=True))
    assess_skill_installation(inputs, registry, ("claude", "codex"))

    assert _tree(project) == before
