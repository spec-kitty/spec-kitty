"""#7979: an explicit-topology create whose target is not the checked-out branch.

Operator ruling 2026-12-03 (widened to every explicit topology 2026-12-04), ADR
2026-11-06-3 Amendment 2026-12-03: create switches the write checkout to the target
before any Mission write and commits the scaffold there, reporting the switch; when
it cannot switch it refuses with a named code and writes nothing.

Driven through the pre-existing entry point (``agent mission create``) against a real
scratch repository.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from specify_cli.cli.commands.agent.mission import app as mission_app

pytestmark = [pytest.mark.integration, pytest.mark.git_repo]

_TARGET = "mission/example"


@pytest.fixture(autouse=True)
def _cwd_outside_any_worktree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check)


def _init_repo(repo: Path) -> Path:
    """A committed, provisioned project on ``main`` with an existing, unchecked-out target."""
    repo.mkdir(parents=True, exist_ok=True)
    (repo / ".kittify").mkdir()
    (repo / ".kittify" / "config.yaml").write_text("mission_type_activations:\n  - software-dev\n", encoding="utf-8")
    (repo / ".gitignore").write_text(".worktrees/\n", encoding="utf-8")  # as `spec-kitty init` writes it
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, capture_output=True, check=True)
    _git(repo, "config", "user.email", "test@test.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init")
    # A clone whose default branch is main (so main is the primary, protected target).
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    _git(repo, "branch", _TARGET)
    return repo


def _create(repo: Path, topology: str, *, target: str = _TARGET, json_output: bool = True) -> tuple[int, str]:
    args = [
        "create",
        "example",
        "--mission-type",
        "software-dev",
        "--topology",
        topology,
        "--target-branch",
        target,
        "--friendly-name",
        "Example",
        "--purpose-tldr",
        "Deliver the example cleanly for the team.",
        "--purpose-context",
        "This mission delivers the example so the team can move forward with a clear outcome.",
    ]
    if json_output:
        args.append("--json")
    with patch("specify_cli.cli.commands.agent.mission.locate_project_root", return_value=repo):
        result = CliRunner().invoke(mission_app, args, input="")
    return result.exit_code, result.output


def _payload(output: str) -> dict[str, object]:
    start = output.index("{")
    return json.loads(output[start:])  # type: ignore[no-any-return]


def _snapshot(repo: Path, *, raw_index: bool = True) -> tuple[str, ...]:
    """Branches (with tips), HEAD, index, working tree and worktrees: the state a refusal must not touch.

    *raw_index* compares the index file byte for byte (NFR-003, the four refusals this
    change adds); ``False`` compares its tree only, for a pre-existing refusal that git's own
    stat refresh may touch.
    """
    index = (repo / ".git" / "index").read_bytes().hex() if raw_index else _git(repo, "write-tree").stdout
    return (
        _git(repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/heads").stdout,
        _git(repo, "symbolic-ref", "-q", "HEAD", check=False).stdout,
        index,
        _git(repo, "status", "--porcelain", "--untracked-files=all").stdout,
        _git(repo, "worktree", "list", "--porcelain").stdout,
    )


def _mission_dir_rel(payload: dict[str, object], repo: Path) -> str:
    return Path(str(payload["meta_file"])).parent.relative_to(repo).as_posix()


@pytest.mark.parametrize("topology", ["lanes_with_coord", "coord", "lanes", "single_branch"])
def test_explicit_create_switches_to_target_and_commits_scaffold_there(tmp_path: Path, topology: str) -> None:
    repo = _init_repo(tmp_path / "repo")

    code, output = _create(repo, topology)

    assert code == 0, output
    payload = _payload(output)
    assert payload["result"] == "success"
    assert _git(repo, "branch", "--show-current").stdout.strip() == _TARGET
    assert payload["checkout_switched"] == {"from": "main", "to": _TARGET}
    assert payload["current_branch"] == _TARGET
    rel = _mission_dir_rel(payload, repo)
    for name in ("meta.json", "tasks/README.md"):
        assert _git(repo, "cat-file", "-e", f"{_TARGET}:{rel}/{name}", check=False).returncode == 0, name
        assert _git(repo, "cat-file", "-e", f"main:{rel}/{name}", check=False).returncode != 0, name
    # Only the deliberately untracked spec.md is left uncommitted (#846).
    uncommitted = [Path(str(item["path"])).name for item in payload["uncommitted_artifacts"]]  # type: ignore[union-attr]
    assert uncommitted == ["spec.md"], payload["uncommitted_artifacts"]
    leftovers = _git(repo, "status", "--porcelain", "--untracked-files=all").stdout.splitlines()
    assert leftovers == [f"?? {rel}/spec.md"], leftovers


def test_explicit_create_on_the_target_does_not_switch(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _git(repo, "checkout", "-q", _TARGET)

    code, output = _create(repo, "lanes_with_coord")

    assert code == 0, output
    payload = _payload(output)
    assert "checkout_switched" not in payload
    assert _git(repo, "branch", "--show-current").stdout.strip() == _TARGET


def test_human_output_names_the_switch(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")

    code, output = _create(repo, "lanes_with_coord", json_output=False)

    assert code == 0, output
    assert f"Switched checkout to {_TARGET} (was main)" in " ".join(output.split())


def test_missing_target_is_refused_before_any_write(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    before = _snapshot(repo)

    code, output = _create(repo, "lanes_with_coord", target="mission/typo")

    assert code == 1, output
    payload = _payload(output)
    assert payload["error_code"] == "TARGET_BRANCH_MISSING"
    assert "mission/typo" in str(payload["error"])
    assert _snapshot(repo) == before


def test_missing_target_with_a_remote_copy_names_the_branch_command(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _git(repo, "remote", "add", "origin", "https://example.invalid/origin.git")
    _git(repo, "update-ref", "refs/remotes/origin/mission/remote-only", "HEAD")
    before = _snapshot(repo)

    code, output = _create(repo, "lanes_with_coord", target="mission/remote-only")

    assert code == 1, output
    payload = _payload(output)
    assert payload["error_code"] == "TARGET_BRANCH_MISSING"
    assert "git branch mission/remote-only origin/mission/remote-only" in str(payload["error"])
    assert _snapshot(repo) == before


def test_dirty_checkout_is_refused_before_any_write(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    (repo / "notes.txt").write_text("operator work\n", encoding="utf-8")
    _git(repo, "add", "notes.txt")
    before = _snapshot(repo)

    code, output = _create(repo, "lanes_with_coord")

    assert code == 1, output
    assert _payload(output)["error_code"] == "WRITE_CHECKOUT_DIRTY"
    assert _snapshot(repo) == before


def test_target_checked_out_elsewhere_is_refused_before_any_write(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    elsewhere = tmp_path / "elsewhere"
    _git(repo, "worktree", "add", "-q", str(elsewhere), _TARGET)
    before = _snapshot(repo)

    code, output = _create(repo, "lanes_with_coord")

    assert code == 1, output
    payload = _payload(output)
    assert payload["error_code"] == "TARGET_CHECKED_OUT_ELSEWHERE"
    assert str(elsewhere.resolve()) in str(payload["error"]) or str(elsewhere) in str(payload["error"])
    assert _snapshot(repo) == before


def test_protected_single_branch_create_keeps_its_mint(tmp_path: Path) -> None:
    """A protected-target single_branch create mints its own Mission branch: no implied switch."""
    repo = _init_repo(tmp_path / "repo")
    _git(repo, "checkout", "-q", "-b", "elsewhere")

    code, output = _create(repo, "single_branch", target="main")

    assert code == 0, output
    payload = _payload(output)
    assert "checkout_switched" not in payload
    assert str(payload["mission_branch"]).startswith("kitty/mission-example-")


def test_protected_lanes_create_is_still_refused_by_its_own_code(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path / "repo")
    _git(repo, "checkout", "-q", "-b", "elsewhere")
    before = _snapshot(repo, raw_index=False)

    code, output = _create(repo, "lanes", target="main")

    assert code == 1, output
    assert _payload(output)["error_code"] == "LANES_PROTECTED_TARGET_REFUSED"
    assert _snapshot(repo, raw_index=False) == before


def test_pr_bound_json_create_is_confirmed_by_the_implied_switch(tmp_path: Path) -> None:
    """The branch-strategy gate sees the implied switch as it sees --start-branch (B6)."""
    repo = _init_repo(tmp_path / "repo")

    with patch("specify_cli.cli.commands.agent.mission.locate_project_root", return_value=repo):
        result = CliRunner().invoke(
            mission_app,
            [
                "create",
                "example",
                "--mission-type",
                "software-dev",
                "--topology",
                "lanes_with_coord",
                "--target-branch",
                _TARGET,
                "--pr-bound",
                "--json",
                "--friendly-name",
                "Example",
                "--purpose-tldr",
                "Deliver the example cleanly for the team.",
                "--purpose-context",
                "This mission delivers the example so the team can move forward with a clear outcome.",
            ],
            input="",
        )

    assert result.exit_code == 0, result.output
    payload = _payload(result.output)
    assert payload["checkout_switched"] == {"from": "main", "to": _TARGET}
    assert payload["branch_matches_target"] is True


def test_retry_over_a_leftover_untracked_scaffold_is_refused_dirty(tmp_path: Path) -> None:
    """A #7979 victim's leftover untracked scaffold is operator-visible dirt, named in the refusal (B5)."""
    repo = _init_repo(tmp_path / "repo")
    leftover = repo / "kitty-specs" / "example-01M8XDAN"
    leftover.mkdir(parents=True)
    (leftover / "meta.json").write_text("{}\n", encoding="utf-8")
    before = _snapshot(repo)

    code, output = _create(repo, "lanes_with_coord")

    assert code == 1, output
    payload = _payload(output)
    assert payload["error_code"] == "WRITE_CHECKOUT_DIRTY"
    assert "kitty-specs" in str(payload["error"])
    assert _snapshot(repo) == before


def test_occupied_checkout_is_refused_before_any_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.setattr(
        "specify_cli.lanes.checkout_occupancy.in_progress_wps_in_write_checkout",
        lambda repository_root, write_root: [("other-mission", "WP01")],
    )
    before = _snapshot(repo)

    code, output = _create(repo, "lanes_with_coord")

    assert code == 1, output
    assert _payload(output)["error_code"] == "WRITE_CHECKOUT_OCCUPIED"
    assert _snapshot(repo) == before


@pytest.mark.parametrize("extra", [["--topology", "lanes_with_coord"], ["--topology", "single_branch", "--commit-to-target"]])
def test_switch_onto_a_protected_target_keeps_protected_handling(tmp_path: Path, extra: list[str]) -> None:
    """From a topic branch to protected main: the checkout moves to main and today's protected handling applies (A14)."""
    repo = _init_repo(tmp_path / "repo")
    _git(repo, "checkout", "-q", "-b", "topic")

    with patch("specify_cli.cli.commands.agent.mission.locate_project_root", return_value=repo):
        result = CliRunner().invoke(
            mission_app,
            [
                "create",
                "example",
                "--mission-type",
                "software-dev",
                *extra,
                "--target-branch",
                "main",
                "--json",
                "--friendly-name",
                "Example",
                "--purpose-tldr",
                "Deliver the example cleanly for the team.",
                "--purpose-context",
                "This mission delivers the example so the team can move forward with a clear outcome.",
            ],
            input="",
        )

    assert result.exit_code == 0, result.output
    payload = _payload(result.output)
    assert payload["checkout_switched"] == {"from": "topic", "to": "main"}
    assert _git(repo, "branch", "--show-current").stdout.strip() == "main"
    assert payload["branch_matches_target"] is True


def test_a_late_create_failure_switches_back_and_restores_the_target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ADR 2026-11-06-3 Amendment 2026-12-03: a failed create switches back, as ``--start-branch`` does."""
    repo = _init_repo(tmp_path / "repo")
    target_tip = _git(repo, "rev-parse", _TARGET).stdout.strip()

    def _boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("injected late failure")

    monkeypatch.setattr("specify_cli.core.mission_creation._emit_create_events", _boom)

    code, output = _create(repo, "lanes_with_coord")

    assert code == 1, output
    assert _git(repo, "branch", "--show-current").stdout.strip() == "main"
    assert _git(repo, "rev-parse", _TARGET).stdout.strip() == target_tip
