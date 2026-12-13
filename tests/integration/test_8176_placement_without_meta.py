"""#8176: a missing PRIMARY ``meta.json`` never lets placement select the checked-out branch.

A default Mission writes its planning work on its Mission (topic) branch until it lands. When
the repository root checkout is switched away from that branch, the Mission directory there has
no ``meta.json``; placement used to fall back to whichever branch was checked out, so
``spec-commit`` committed planning files to the target (exit 0). Operator ruling 2026-12-13:
missing Mission metadata must never silently select a destination, and branch protection is not
a substitute. The seam now refuses with ``PLANNING_CHECKOUT_MISSING`` naming the Mission branch.

Driven through the real CLI (the source tree, via ``run_cli``) in real repositories.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.git_repo, pytest.mark.timeout(600)]

RunCli = Callable[..., subprocess.CompletedProcess[str]]

_SPEC = "# Spec: probe\n\n## Functional Requirements\n\n| ID | Requirement |\n|----|-------------|\n| FR-001 | The tool prints hello. |\n"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


def _ok(result: subprocess.CompletedProcess[str]) -> subprocess.CompletedProcess[str]:
    assert result.returncode == 0, f"{result.args}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    return result


@dataclass(frozen=True)
class DefaultMission:
    repo: Path
    slug: str
    mission_branch: str
    target: str

    @property
    def spec(self) -> str:
        return f"kitty-specs/{self.slug}/spec.md"


def _create(tmp_path: Path, run_cli: RunCli, *, target: str, topology: str | None = None) -> DefaultMission:
    """A kittified repo with a Mission created from *target* (default, or explicit *topology*); its spec written, uncommitted (as create leaves it)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    _ok(run_cli(repo, "init", "--ai", "claude", "--non-interactive"))
    if target != "main":
        _git(repo, "switch", "-q", "-c", target)
    explicit = ("--topology", topology) if topology else ()
    created = json.loads(_ok(run_cli(repo, "agent", "mission", "create", "probe", *explicit, "--json")).stdout)
    mission = DefaultMission(repo=repo, slug=str(created["mission_slug"]), mission_branch=str(created.get("mission_branch") or target), target=target)
    assert created["topology_source"] == ("explicit" if topology else "default")
    assert _git(repo, "branch", "--show-current") == mission.mission_branch
    (repo / mission.spec).write_text(_SPEC, encoding="utf-8")
    return mission


def _spec_commit(run_cli: RunCli, mission: DefaultMission, *, handle: str | None = None) -> subprocess.CompletedProcess[str]:
    return run_cli(mission.repo, "spec-commit", "--mission", handle or mission.slug, "-m", "Add spec", mission.spec, "--json")


def _assert_refused_naming_mission_branch(result: subprocess.CompletedProcess[str], mission: DefaultMission) -> None:
    out = " ".join((result.stdout + result.stderr).split())
    assert result.returncode != 0, out
    assert "PLANNING_CHECKOUT_MISSING" in out, out
    assert f"git switch {mission.mission_branch}" in out, out
    assert f"git switch {mission.target}`" not in out, out  # never route the operator to the target
    assert "SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS" not in out, out


def test_root_switched_to_unprotected_target_refuses_and_commits_nothing(tmp_path: Path, run_cli: RunCli) -> None:
    mission = _create(tmp_path, run_cli, target="develop")
    _git(mission.repo, "switch", "-q", mission.target)  # the untracked spec travels; meta.json does not
    assert not (mission.repo / f"kitty-specs/{mission.slug}/meta.json").exists()
    before = _git(mission.repo, "rev-parse", mission.target)

    _assert_refused_naming_mission_branch(_spec_commit(run_cli, mission), mission)

    assert _git(mission.repo, "rev-parse", mission.target) == before
    assert _git(mission.repo, "diff", "--cached", "--name-only") == ""


def test_root_on_an_unrelated_branch_names_the_mission_branch_not_the_target(tmp_path: Path, run_cli: RunCli) -> None:
    mission = _create(tmp_path, run_cli, target="develop")
    _git(mission.repo, "switch", "-q", "-c", "unrelated", mission.target)

    _assert_refused_naming_mission_branch(_spec_commit(run_cli, mission), mission)


def _cli_with_the_protection_override(isolated_env: dict[str, str]) -> RunCli:
    from tests.test_isolation_helpers import get_venv_python

    def run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
        env = {**isolated_env, "SPEC_KITTY_ALLOW_PROTECTED_BRANCH_COMMITS": "1"}
        return subprocess.run([str(get_venv_python()), "-m", "specify_cli.__init__", *args], cwd=project, capture_output=True, text=True, env=env, timeout=60)

    return run


def test_protected_target_with_the_override_still_refuses(tmp_path: Path, isolated_env: dict[str, str]) -> None:
    run = _cli_with_the_protection_override(isolated_env)
    mission = _create(tmp_path, run, target="main")
    _git(mission.repo, "switch", "-q", "main")
    before = _git(mission.repo, "rev-parse", "main")

    _assert_refused_naming_mission_branch(_spec_commit(run, mission), mission)

    assert _git(mission.repo, "rev-parse", "main") == before


def test_the_named_route_works(tmp_path: Path, run_cli: RunCli) -> None:
    mission = _create(tmp_path, run_cli, target="develop")
    _git(mission.repo, "switch", "-q", mission.target)
    _assert_refused_naming_mission_branch(_spec_commit(run_cli, mission), mission)
    target_tip = _git(mission.repo, "rev-parse", mission.target)

    _git(mission.repo, "switch", "-q", mission.mission_branch)
    payload = json.loads(_ok(_spec_commit(run_cli, mission)).stdout)

    assert payload["placement_ref"] == mission.mission_branch
    assert _git(mission.repo, "log", "-1", "--format=%s", mission.mission_branch) == "Add spec"
    assert _git(mission.repo, "rev-parse", mission.target) == target_tip


def test_a_folder_no_repository_holds_still_commits_nothing(tmp_path: Path, isolated_env: dict[str, str]) -> None:
    """The guard steps aside where no git repository holds the folder; the commit itself must still refuse there.

    No ref can claim the Mission, so placement is not refused, but nothing downstream may read
    that as leave to write: with the protection override set, the commit stops on the missing
    repository.
    """
    folder = tmp_path / "plain"
    (folder / ".kittify").mkdir(parents=True)
    spec = folder / "kitty-specs" / "probe-01M8CCCC" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(_SPEC, encoding="utf-8")

    result = _cli_with_the_protection_override(isolated_env)(
        folder, "spec-commit", "--mission", "probe-01M8CCCC", "-m", "Add spec", str(spec.relative_to(folder)), "--json"
    )

    assert result.returncode != 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["committed"] is False
    assert "not a git worktree" in payload["error"]
    assert not (folder / ".git").exists()


@pytest.mark.parametrize("handle_of", [lambda slug: slug.rsplit("-", 1)[1], lambda slug: slug.rsplit("-", 1)[0]], ids=["mid8", "human-slug"])
def test_a_short_handle_refuses_like_the_full_slug(tmp_path: Path, run_cli: RunCli, handle_of: Callable[[str], str]) -> None:
    """With no ``meta.json`` a short handle cannot be canonicalised; it must still find the Mission's directory."""
    mission = _create(tmp_path, run_cli, target="develop")
    _git(mission.repo, "switch", "-q", mission.target)
    before = _git(mission.repo, "rev-parse", mission.target)

    _assert_refused_naming_mission_branch(_spec_commit(run_cli, mission, handle=handle_of(mission.slug)), mission)

    assert _git(mission.repo, "rev-parse", mission.target) == before


def test_an_explicit_single_branch_mission_refuses_on_its_target(tmp_path: Path, run_cli: RunCli) -> None:
    """An explicit ``single_branch`` Mission with a minted Mission branch writes there, like a default one."""
    mission = _create(tmp_path, run_cli, target="main", topology="single_branch")
    assert mission.mission_branch != mission.target
    _git(mission.repo, "switch", "-q", mission.target)
    before = _git(mission.repo, "rev-parse", mission.target)

    _assert_refused_naming_mission_branch(_spec_commit(run_cli, mission), mission)

    assert _git(mission.repo, "rev-parse", mission.target) == before


def test_a_mission_planned_on_its_target_refuses_on_an_unrelated_branch(tmp_path: Path, run_cli: RunCli) -> None:
    """An explicit ``coord`` Mission plans on its target; an unrelated branch holding a stray copy is not its destination."""
    mission = _create(tmp_path, run_cli, target="develop", topology="coord")
    _git(mission.repo, "switch", "-q", "-c", "unrelated", "main")
    assert not (mission.repo / f"kitty-specs/{mission.slug}/meta.json").exists()
    (mission.repo / mission.spec).parent.mkdir(parents=True, exist_ok=True)
    (mission.repo / mission.spec).write_text(_SPEC, encoding="utf-8")
    before = _git(mission.repo, "rev-parse", "unrelated")

    result = _spec_commit(run_cli, mission)

    out = " ".join((result.stdout + result.stderr).split())
    assert result.returncode != 0, out
    assert "PLANNING_CHECKOUT_MISSING" in out, out
    assert f"git switch {mission.target}`" in out, out  # its planning branch is its target
    assert _git(mission.repo, "rev-parse", "unrelated") == before


def test_setup_plan_refuses_before_it_writes(tmp_path: Path, run_cli: RunCli) -> None:
    """Issue row 2: ``setup-plan`` scaffolded ``plan.md`` and a second event log on the target."""
    mission = _create(tmp_path, run_cli, target="develop")
    _git(mission.repo, "switch", "-q", mission.target)
    mission_dir = mission.repo / "kitty-specs" / mission.slug
    before = sorted(path.name for path in mission_dir.iterdir())

    result = run_cli(mission.repo, "agent", "mission", "setup-plan", "--mission", mission.slug, "--json")

    out = " ".join((result.stdout + result.stderr).split())
    assert result.returncode != 0, out
    assert "PLANNING_CHECKOUT_MISSING" in out, out
    assert "Traceback" not in out, out
    assert sorted(path.name for path in mission_dir.iterdir()) == before


def test_accept_renders_the_refusal(tmp_path: Path, run_cli: RunCli) -> None:
    """The origin gate asks the seam first; the refusal must reach the operator as text, not a traceback."""
    mission = _create(tmp_path, run_cli, target="develop")
    _git(mission.repo, "switch", "-q", mission.target)

    result = run_cli(mission.repo, "accept", "--mission", mission.slug)

    out = " ".join((result.stdout + result.stderr).split())
    assert result.returncode != 0, out
    assert "PLANNING_CHECKOUT_MISSING" in out, out
    assert "Traceback" not in out, out


def test_a_legacy_folder_no_branch_records_refuses_naming_the_identity_doctor(tmp_path: Path, isolated_env: dict[str, str]) -> None:
    """Operator ruling 2026-12-13: no ``meta.json`` anywhere must refuse, not place on the checked-out branch (override set or not)."""
    run = _cli_with_the_protection_override(isolated_env)
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    _ok(run(repo, "init", "--ai", "claude", "--non-interactive"))
    _git(repo, "switch", "-q", "-c", "develop")
    spec = repo / "kitty-specs" / "001-old" / "spec.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(_SPEC, encoding="utf-8")
    before = _git(repo, "rev-parse", "develop")

    result = run(repo, "spec-commit", "--mission", "001-old", "-m", "Add spec", "kitty-specs/001-old/spec.md", "--json")

    out = " ".join((result.stdout + result.stderr).split())
    assert result.returncode != 0, out
    assert "MISSION_METADATA_UNRECORDED" in out, out
    assert "spec-kitty doctor identity" in out, out
    assert "Traceback" not in out, out
    assert _git(repo, "rev-parse", "develop") == before


def test_create_is_not_refused_on_its_own_path(tmp_path: Path, run_cli: RunCli) -> None:
    """Create records ``meta.json`` before its first planning write, so the unrecorded refusal never meets it."""
    mission = _create(tmp_path, run_cli, target="develop")

    assert (mission.repo / f"kitty-specs/{mission.slug}/meta.json").is_file()
    assert _git(mission.repo, "ls-tree", "--name-only", mission.mission_branch, f"kitty-specs/{mission.slug}/meta.json")
    assert _git(mission.repo, "rev-parse", mission.target) == _git(mission.repo, "rev-parse", "main")  # nothing landed on the target
