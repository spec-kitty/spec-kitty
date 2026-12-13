"""#5443 / FR-022 -- the upgrade commit carries the migration's own ``git rm --cached``.

The collector (``migration_index_untracks``) and the commit it feeds must record a
migration's own untrack of a committed, now-ignored file, or the file stays tracked
and ignored at once. The end-to-end tests that drove this through ``spec-kitty
upgrade --yes`` rode ``3.2.0rc35_kittify_runtime_git_hygiene``, removed with the
migrations below the 3.2.7 upgrade floor; no migration a supported project still
runs untracks a committed file. The collector and the commit path are pinned
in-process below.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.upgrade._legacy_upgrade_fixture import (
    MARKED_COMMAND_FILE,
    build_legacy,
    git,
)

pytestmark = [pytest.mark.git_repo, pytest.mark.non_sandbox, pytest.mark.regression]

_SKILL = ".agents/skills/spec-kitty.plan/SKILL.md"
_SKILL_BYTES = "demo skill\n"
#: A committed local-runtime file, as a project carries it.
_RUNTIME = ".kittify/encoding-provenance/global.jsonl"
_RUNTIME_BYTES = '{"path": "src/app.py"}\n'
_EXTRA = {_SKILL: _SKILL_BYTES, _RUNTIME: _RUNTIME_BYTES, ".claude/commands/spec-kitty.implement.md": MARKED_COMMAND_FILE}


def _legacy(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    return build_legacy(tmp_path, agents=["claude"], gitignore=".kittify/workspaces/\n", home="warm", extra_files=_EXTRA)


def test_only_ignored_present_non_baseline_deletions_are_the_migrations_untracks(tmp_path: Path) -> None:
    """The collector keeps a staged deletion only when the file is on disk, now ignored, and was clean at baseline."""
    from specify_cli.upgrade.autocommit import capture_upgrade_baseline, migration_index_untracks

    project, env = _legacy(tmp_path)
    git(project, env, "rm", "--cached", "-q", "--", "docs/old.md")  # operator's, before the run
    baseline = capture_upgrade_baseline(project)
    assert baseline is not None
    # what a migration then does: untrack one ignored file, one not-ignored file, one file that is gone
    (project / ".gitignore").write_text(".kittify/workspaces/\n.agents/skills/\n", encoding="utf-8")
    git(project, env, "rm", "--cached", "-q", "--", _SKILL, "src/app.py")
    git(project, env, "rm", "-q", "--", "kitty-specs/001-demo/meta.json")
    assert migration_index_untracks(project, baseline) == [Path(_SKILL)]
    assert migration_index_untracks(project, None) == []


def test_index_residue_after_the_commit_landed_is_reported_as_landed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A residue check that fails AFTER the temp-index commit landed must say "DID land".

    ``SafeCommitIndexResidue`` is raised once HEAD has moved. If it were a plain
    ``SafeCommitError``, ``commit_touched_checkout`` would flatten it into the generic
    "Could not auto-commit" skip warning and the upgrade would report the commit as not made.
    Fault injection: ``changed_paths`` fails only once HEAD has moved past the baseline commit.
    """
    import os
    import subprocess

    from kernel.git import GitCommandError
    from specify_cli.cli.commands import upgrade as upgrade_cmd
    from specify_cli.git import commit_helpers
    from specify_cli.upgrade.autocommit import UPGRADE_COMMIT_SKIP_WARNING, capture_upgrade_baseline
    from specify_cli.upgrade.outcome import UpgradeOutcome
    from specify_cli.upgrade.runner import UpgradeResult

    for key in list(os.environ):
        if key.startswith(("GIT_", "SPEC_KITTY_")):
            monkeypatch.delenv(key)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))

    repo = tmp_path / "repo"
    repo.mkdir()

    def _git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

    _git("init", "--template=", "-b", "work")
    _git("config", "user.email", "t@example.com")
    _git("config", "user.name", "T")
    _git("config", "commit.gpgsign", "false")
    (repo / _SKILL).parent.mkdir(parents=True)
    (repo / _SKILL).write_text(_SKILL_BYTES, encoding="utf-8")
    (repo / ".gitignore").write_text(".kittify/workspaces/\n", encoding="utf-8")
    _git("add", "-A")
    _git("commit", "-q", "-m", "init")
    head0 = _git("rev-parse", "HEAD")

    baseline = capture_upgrade_baseline(repo)
    assert baseline is not None
    # what the 3.2.5 backfill does: ignore the skills dir and untrack what was committed there
    (repo / ".gitignore").write_text(".kittify/workspaces/\n.agents/skills/\n", encoding="utf-8")
    _git("rm", "--cached", "-q", "--", _SKILL)

    real_changed_paths = commit_helpers.changed_paths

    def _fails_after_landing(*args: object, **kwargs: object) -> object:
        if _git("rev-parse", "HEAD") != head0:
            raise GitCommandError(argv=("diff", "--cached"), cwd=repo, returncode=128, stderr="fatal: index file corrupt (injected)")
        return real_changed_paths(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(commit_helpers, "changed_paths", _fails_after_landing)

    outcome = UpgradeOutcome(result=UpgradeResult(success=True, from_version="3.2.4", to_version="3.2.5"))
    ctx = upgrade_cmd._FinalizerRenderContext()
    committed = upgrade_cmd._finalizer_step_commit_churn(outcome, ctx, project_path=repo, baseline_changed_paths=baseline)

    landed = _git("rev-parse", "HEAD")
    assert landed != head0, "the temp-index commit must have landed before the injected failure"
    assert committed is True, "HEAD moved, so the outcome must report the commit as made"
    assert ctx.commit_warning != UPGRADE_COMMIT_SKIP_WARNING
    assert outcome.commit_recovery_failed is True
    assert [reason.value for reason in outcome.reasons] == ["commit_recovery_failed"]
    rendered = " ".join(outcome.result.errors)
    assert f"Commit {landed} DID land." in rendered
    assert "Could not auto-commit" not in rendered
    assert "No commit landed" not in rendered
