"""#8152: the upgrade previews and the real run agree on invalid project metadata.

Operator ruling 2026-12-13 ("upgrade repairs, reported"): ``spec-kitty upgrade`` is the
repair route for a ``schema_version`` that is not a valid stamp. The real run migrates
and records the schema it supports, and says so. The previews report that upgrade, not a
corrupt-metadata refusal. A ``metadata.yaml`` that is not valid YAML is refused with
exit 6 before any migration, and the previews report that refusal.

Before the fix, for ``schema_version: -5`` both JSON previews reported
``BLOCK_PROJECT_CORRUPT``/exit 6 while the real run migrated (exit 0) and overwrote the
value without a word. For unparseable YAML on a project with a migration ledger, both
previews reported the upgrade as ready, while the real run applied a migration and then
failed with a traceback.

Drives the real ``spec-kitty`` CLI by subprocess.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml

from specify_cli.migration.schema_version import REQUIRED_SCHEMA_VERSION

pytestmark = [pytest.mark.e2e, pytest.mark.git_repo]


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


def _project(root: Path, metadata_text: str, *, ledger: bool = False) -> Path:
    root.mkdir()
    _git(root, "init", "-q", "--initial-branch=main")
    _git(root, "config", "user.email", "e2e@example.com")
    _git(root, "config", "user.name", "E2E Test")
    kittify = root / ".kittify"
    kittify.mkdir()
    (kittify / "metadata.yaml").write_text(metadata_text, encoding="utf-8")
    if ledger:
        # A project a 4.x release upgraded records its migrations here; with no readable
        # version, the ledger is what lets it past the 3.2.7 floor.
        record = {"id": "4.0.0rc8_backfill_migration_ledger", "applied_at": "2026-12-01T00:00:00+00:00", "result": "success", "cli_version": "4.0.0rc8"}
        (kittify / "migration-ledger.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "project")
    return root


def _preview(run_cli, project: Path) -> dict[str, object]:
    result = run_cli(project, "upgrade", "--dry-run", "--json", "--no-nag")
    payload: dict[str, object] = json.loads(result.stdout)
    return payload


def test_an_invalid_schema_stamp_is_repaired_and_reported_and_the_previews_say_so(tmp_path: Path, run_cli) -> None:
    project = _project(tmp_path / "p", 'spec_kitty:\n  version: "3.2.7"\n  schema_version: -5\n')

    preview = _preview(run_cli, project)
    assert preview["decision"] != "BLOCK_PROJECT_CORRUPT", preview
    assert preview["exit_code"] != 6
    assert preview["pending_migrations"], "the preview must list what the real run applies"
    plan = run_cli(project, "upgrade", "--plan-json", "--no-nag")
    assert plan.returncode == 0, plan.stdout + plan.stderr
    assert json.loads(plan.stdout)["decision"] == "ready"

    real = run_cli(project, "upgrade", "--yes")

    assert real.returncode == 0, real.stdout + real.stderr
    assert "schema_version -5" in real.stdout and "replaced with" in real.stdout, real.stdout
    stamped = yaml.safe_load((project / ".kittify" / "metadata.yaml").read_text(encoding="utf-8"))
    assert stamped["spec_kitty"]["schema_version"] == REQUIRED_SCHEMA_VERSION


@pytest.mark.parametrize(
    "metadata_text",
    [
        'spec_kitty:\n  version: "4.0.0rc8"\n  schema_version: [unclosed\n',
        "- a\n- b\n",
        "spec_kitty: 5\n",
    ],
    ids=["invalid-yaml", "not-a-mapping", "spec-kitty-not-a-mapping"],
)
def test_unreadable_metadata_is_refused_before_any_migration_and_the_previews_say_so(tmp_path: Path, run_cli, metadata_text: str) -> None:
    project = _project(tmp_path / "p", metadata_text, ledger=True)
    exclude = project / ".git" / "info" / "exclude"
    exclude_before = exclude.read_bytes() if exclude.exists() else b""

    preview = _preview(run_cli, project)
    assert (preview["decision"], preview["exit_code"]) == ("BLOCK_PROJECT_CORRUPT", 6), preview
    plan = run_cli(project, "upgrade", "--plan-json", "--no-nag")
    assert plan.returncode == 6, plan.stdout + plan.stderr

    real = run_cli(project, "upgrade", "--yes")

    assert real.returncode == 6, real.stdout + real.stderr
    assert "BLOCK_PROJECT_CORRUPT" in real.stdout
    assert "Traceback" not in real.stdout + real.stderr
    assert _git(project, "status", "--porcelain", "--ignored") == "", "the refused run changed the checkout"
    assert (exclude.read_bytes() if exclude.exists() else b"") == exclude_before, "a clone-local migration ran"
