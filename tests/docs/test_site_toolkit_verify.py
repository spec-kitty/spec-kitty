"""The installed doc-kitty toolkit is checked against its pinned commit (ADR 2026-10-31-1, Amendment 2026-12-13).

A local git repository stands in for doc-kitty and a copied directory for pnpm's install,
so the tests need no network; the real fetch is exercised by the docs-site CI job.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.docs import site_toolkit_verify as verify_mod

pytestmark = [pytest.mark.git_repo]

TOOLKIT = "@open-kitty/doc-toolkit"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, str, Path]:
    """``(site_dir, repo_url, installed_package_dir)`` with a faithful install of ``src/``'s published files."""
    upstream = tmp_path / "doc-kitty"
    (upstream / "src" / "lib").mkdir(parents=True)
    (upstream / "src" / "package.json").write_text('{"name": "@open-kitty/doc-toolkit", "files": ["index.ts", "lib"]}\n')
    (upstream / "src" / "index.ts").write_text("export const x = 1;\n")
    (upstream / "src" / "lib" / "a.mjs").write_text("export default 2;\n")
    (upstream / "src" / "tests.test.ts").write_text("// not published\n")
    _git(upstream, "init", "-q", "-b", "main")
    _git(upstream, "-c", "user.name=t", "-c", "user.email=t@e", "-c", "commit.gpgsign=false", "add", "-A")
    _git(upstream, "-c", "user.name=t", "-c", "user.email=t@e", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "toolkit")
    _git(upstream, "config", "uploadpack.allowAnySHA1InWant", "true")
    commit = _git(upstream, "rev-parse", "HEAD")

    site = tmp_path / "site"
    site.mkdir()
    (site / "package.json").write_text(json.dumps({"dependencies": {TOOLKIT: f"github:open-kitty/doc-kitty#{commit}&path:/src"}}))
    installed = site / "node_modules" / "@open-kitty" / "doc-toolkit"
    installed.mkdir(parents=True)
    for name in ("package.json", "index.ts", "lib/a.mjs"):
        (installed / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(upstream / "src" / name, installed / name)
    (installed / "node_modules" / ".bin").mkdir(parents=True)  # pnpm's bin links, not part of the package
    (installed / "node_modules" / ".bin" / "tool").write_text("#!/bin/sh\n")
    return site, f"file://{upstream}", installed


def test_a_faithful_install_passes_and_counts_only_the_package_files(setup: tuple[Path, str, Path]) -> None:
    site, url, _ = setup
    assert verify_mod.verify(site, repo_url=url) == 3


def test_a_changed_file_fails_and_is_named(setup: tuple[Path, str, Path]) -> None:
    site, url, installed = setup
    (installed / "lib" / "a.mjs").write_text("export default 'swapped';\n")
    with pytest.raises(verify_mod.VerifyError, match=r"content differs:\s+lib/a\.mjs"):
        verify_mod.verify(site, repo_url=url)


def test_a_file_the_commit_does_not_hold_fails_and_is_named(setup: tuple[Path, str, Path]) -> None:
    site, url, installed = setup
    (installed / "postinstall.js").write_text("// injected\n")
    with pytest.raises(verify_mod.VerifyError, match=r"not in the commit: postinstall\.js"):
        verify_mod.verify(site, repo_url=url)


def test_a_commit_that_cannot_be_fetched_fails_closed(setup: tuple[Path, str, Path]) -> None:
    site, url, _ = setup
    manifest = json.loads((site / "package.json").read_text())
    manifest["dependencies"][TOOLKIT] = "github:open-kitty/doc-kitty#" + "0" * 40 + "&path:/src"
    (site / "package.json").write_text(json.dumps(manifest))
    with pytest.raises(verify_mod.VerifyError, match="git fetch"):
        verify_mod.verify(site, repo_url=url)


def test_a_missing_install_or_unpinned_spec_fails_closed(setup: tuple[Path, str, Path], tmp_path: Path) -> None:
    site, url, installed = setup
    shutil.rmtree(installed)
    with pytest.raises(verify_mod.VerifyError, match="not installed"):
        verify_mod.verify(site, repo_url=url)
    (site / "package.json").write_text(json.dumps({"dependencies": {TOOLKIT: "github:open-kitty/doc-kitty#main&path:/src"}}))
    with pytest.raises(verify_mod.VerifyError, match="not a 40-character commit pin"):
        verify_mod.verify(site, repo_url=url)


def test_the_cli_reports_and_exits_nonzero_on_a_mismatch(setup: tuple[Path, str, Path], capsys: pytest.CaptureFixture[str]) -> None:
    site, url, installed = setup
    assert verify_mod.main(["--site-dir", str(site), "--repo-url", url]) == 0
    (installed / "index.ts").write_text("tampered\n")
    assert verify_mod.main(["--site-dir", str(site), "--repo-url", url]) == 1
    assert "content differs:   index.ts" in capsys.readouterr().err


def test_a_module_planted_in_the_package_node_modules_fails(setup: tuple[Path, str, Path]) -> None:
    """Only pnpm's ``node_modules/.bin`` links are skipped; Node resolves bare imports from the rest first."""
    site, url, installed = setup
    (installed / "node_modules" / "astro").mkdir(parents=True)
    (installed / "node_modules" / "astro" / "index.js").write_text("// shadows the real astro\n")
    with pytest.raises(verify_mod.VerifyError, match=r"not in the commit: node_modules/astro/index\.js"):
        verify_mod.verify(site, repo_url=url)
