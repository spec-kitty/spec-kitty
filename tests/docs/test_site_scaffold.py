"""Acceptance tests for the doc-kitty site scaffold (#6930; ADR 2026-10-31-1 D-1, D-2, D-8).

The ``site/`` project builds ``../docs`` with doc-kitty. These tests pin what the
committed files must say, without running Node:

* the site's folder exclusion and index basenames come from the single authority
  ``scripts/docs/_dockitty_contract.py`` through the generated
  ``site/dockitty-contract.json`` (one authority, checked for parity);
* doc-kitty is pinned by a 40-character commit and fetched over HTTPS;
* ``docs/_meta/sections.yaml`` registers every published top-level section.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from scripts.docs import _dockitty_contract as contract
from scripts.docs import site_contract

pytestmark = pytest.mark.fast

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
DOCS = ROOT / "docs"
CONTRACT_JSON = SITE / "dockitty-contract.json"
ASTRO_CONFIG = SITE / "astro.config.mjs"
SECTIONS = DOCS / "_meta" / "sections.yaml"

_PIN = re.compile(r"^github:open-kitty/doc-kitty#(?P<sha>[0-9a-f]{40})&path:/src$")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- single exclusion authority (FR-003) -------------------------------------------------------


def test_contract_json_equals_the_python_authority() -> None:
    data = json.loads(_read(CONTRACT_JSON))

    assert data["exclude"] == list(contract.EXCLUDED_FOLDERS)
    assert data["indexBasename"] == list(contract.INDEX_BASENAMES)
    assert data["llmsStance"] == contract.LLMS_STANCE
    assert site_contract.check(CONTRACT_JSON) == []


def test_a_drifted_contract_copy_is_refused(tmp_path: Path) -> None:
    """Negative control: the parity check is not vacuous."""
    drifted = tmp_path / "dockitty-contract.json"
    data = json.loads(site_contract.render())
    data["exclude"] = data["exclude"][:-1]
    drifted.write_text(json.dumps(data), encoding="utf-8")

    problems = site_contract.check(drifted)

    assert problems, "a contract copy missing an excluded folder must be refused"
    assert any("exclude" in problem for problem in problems)


def test_a_missing_contract_copy_is_refused(tmp_path: Path) -> None:
    assert site_contract.check(tmp_path / "absent.json")


def test_write_produces_a_copy_that_checks_clean(tmp_path: Path) -> None:
    target = tmp_path / "dockitty-contract.json"

    site_contract.write(target)

    assert site_contract.check(target) == []
    assert _read(target) == site_contract.render()


def test_astro_config_reads_the_contract_and_restates_no_folder() -> None:
    config = _read(ASTRO_CONFIG)

    for folder in contract.EXCLUDED_FOLDERS:
        assert f"'{folder}'" not in config and f'"{folder}"' not in config, f"{folder} restated in astro.config.mjs"


def test_doc_kitty_is_pinned_by_commit_in_manifest_and_lockfile() -> None:
    manifest = json.loads(_read(SITE / "package.json"))
    match = _PIN.match(manifest["dependencies"]["@open-kitty/doc-toolkit"])

    assert match, "doc-kitty must be a git dependency pinned by a 40-character commit (ADR D-2)"
    assert match["sha"] in _read(SITE / "pnpm-lock.yaml")


_HTTPS_REPO = "https://github.com/open-kitty/doc-kitty.git"
#: pnpm records a public GitHub dependency as a codeload tarball once its public-repository probe
#: succeeds (doc-kitty is public, ADR D-2). The commit is in the URL, but unlike the git form no
#: hash checks the downloaded bytes: the install trusts codeload over TLS for content.
_HTTPS_TARBALL = "https://codeload.github.com/open-kitty/doc-kitty/tar.gz/"


def _toolkit_lock_lines() -> list[str]:
    return [line for line in _read(SITE / "pnpm-lock.yaml").splitlines() if "doc-kitty" in line]


def test_the_lockfile_fetches_doc_kitty_over_https_with_no_ssh_key() -> None:
    """pnpm clones whatever ``resolution.repo`` names; a runner has no SSH key (ADR D-2, review cycle 1).

    pnpm writes the SSH form when its public-repository probe fails (as behind a proxy), and a
    local ``url.insteadOf`` rewrite then hides it. The lockfile must fetch over HTTPS: the git
    repository, or the codeload tarball pnpm writes when the probe succeeds.
    """
    lines = _toolkit_lock_lines()

    assert lines, "the lockfile records the toolkit"
    assert _ssh_lock_lines("\n".join(lines)) == []
    assert any(f"repo: {_HTTPS_REPO}" in line or f"tarball: {_HTTPS_TARBALL}" in line for line in lines)


def _ssh_lock_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if re.search(r"git@github\.com|ssh://|git\+ssh", line)]


def test_an_ssh_lockfile_repo_is_caught() -> None:
    """Negative control: the SSH form pnpm writes behind a proxy is refused."""
    mutant = "    resolution: {commit: abc, path: /src, repo: git@github.com:open-kitty/doc-kitty.git, type: git}\n"

    assert _ssh_lock_lines(mutant) == [mutant.strip()]


# --- section registry (FR-004) -----------------------------------------------------------------


def _published_top_level_folders() -> set[str]:
    """Top-level folders holding at least one published page; a drafts-only folder is not a section (#7681)."""
    return {page.split("/", 1)[0] for page in contract.published_pages(DOCS) if "/" in page and not page.startswith("_")}


def test_every_published_section_is_registered() -> None:
    registry = yaml.safe_load(_read(SECTIONS))
    ids = [section["id"] for section in registry["sections"]]

    assert len(ids) == len(set(ids)), "section ids are unique"
    assert set(ids) == _published_top_level_folders()
    for section in registry["sections"]:
        assert isinstance(section["label"], str) and section["label"]
        assert isinstance(section["order"], int)


def test_plans_has_restricted_feeds() -> None:
    sections = {section["id"]: section for section in yaml.safe_load(_read(SECTIONS))["sections"]}

    assert sections["plans"]["feeds"] == ["sitemap"], "plans: no llms, agent or rss feed (ADR D-8)"


#: Maintainer sections kept out of llms.txt and the agent feed (#7681, ADR D-8).
_RESTRICTED_FEEDS = {
    "plans": ["sitemap"],
    "adr": ["sitemap"],
    "development": ["sitemap"],
    "contracts": ["sitemap"],
    "changelog": ["sitemap", "rss"],
}


@pytest.mark.parametrize(("section_id", "feeds"), sorted(_RESTRICTED_FEEDS.items()))
def test_maintainer_sections_leave_llms_and_agent_feeds(section_id: str, feeds: list[str]) -> None:
    sections = {section["id"]: section for section in yaml.safe_load(_read(SECTIONS))["sections"]}

    assert sections[section_id]["feeds"] == feeds
    assert not {"llms", "agent"} & set(sections[section_id]["feeds"])


#: Pages the site no longer publishes (#7681): the ADR template, the moved-stub at the docs
#: root and the hubs of the drafts-only placeholder and asset folders.
_UNPUBLISHED = (
    "architecture/adr-template.md",
    "retrospective-learning-loop.md",
    "security/README.md",
    "integrations/README.md",
    "assets/README.md",
)


def test_template_stub_and_placeholder_pages_are_not_published() -> None:
    published = contract.published_pages(DOCS)

    for page in _UNPUBLISHED:
        assert (DOCS / page).is_file(), f"{page} stays in the tree"
        assert page not in published, f"{page} must not be published"


def test_drafts_only_folders_are_not_registered_sections() -> None:
    ids = {section["id"] for section in yaml.safe_load(_read(SECTIONS))["sections"]}

    assert not {"assets", "security", "integrations"} & ids


def test_previously_published_routes_still_redirect() -> None:
    redirects = json.loads(_read(SITE / "legacy-redirects.json"))

    assert redirects["/architecture/adr-template.html"] == "/architecture/"
    assert redirects["/security/index.html"] == "/"
    assert redirects["/integrations/index.html"] == "/"
    assert redirects["/retrospective-learning-loop.html"] == "/architecture/retrospective-learning-loop/"


_ASTRO_REDIRECTS_RE = re.compile(r"^\s*redirects:\s*\{(?P<body>.*?)^\s*\},", re.MULTILINE | re.DOTALL)
_ASTRO_REDIRECT_ENTRY_RE = re.compile(r"'(?P<source>/[^']*)':\s*'(?P<target>/[^']*)'")


def _astro_redirects() -> dict[str, str]:
    match = _ASTRO_REDIRECTS_RE.search(_read(SITE / "astro.config.mjs"))
    assert match, "astro.config.mjs declares Astro `redirects` for the unpublished pages' directory URLs"
    return {entry["source"]: entry["target"] for entry in _ASTRO_REDIRECT_ENTRY_RE.finditer(match["body"])}


def test_unpublished_directory_urls_redirect() -> None:
    """The doc-kitty site served these pages at trailing-slash URLs until #7681 made them drafts.

    Astro prefixes the site base onto a redirect's source but not its destination, so each
    destination carries the GitHub Pages base (`/spec-kitty/`) itself.
    """
    assert _astro_redirects() == {
        "/architecture/adr-template/": "/spec-kitty/architecture/",
        "/retrospective-learning-loop/": "/spec-kitty/architecture/retrospective-learning-loop/",
        "/assets/": "/spec-kitty/",
    }


def test_astro_redirects_do_not_duplicate_a_legacy_index_stub() -> None:
    """A `dir/index.html` legacy stub already serves `dir/`; an Astro key for `dir/` fails the build."""
    legacy = json.loads(_read(SITE / "legacy-redirects.json"))

    assert not {f"{source}index.html" for source in _astro_redirects()} & set(legacy)


# --- working-note folders are drafts (#6932, FR-001) --------------------------------------------


def _frontmatter(path: Path) -> dict[str, object]:
    parts = contract.split_frontmatter(_read(path))
    data = yaml.safe_load(parts[0].strip().strip("-")) if parts else None
    return data if isinstance(data, dict) else {}


def _not_draft_in_draft_folders(docs: Path) -> list[str]:
    """Pages under a draft-only folder whose frontmatter doc-kitty would publish."""
    pages = ((path.relative_to(docs).as_posix(), path) for path in docs.rglob("*.md"))
    return sorted(rel for rel, path in pages if contract.is_in_draft_folder(rel) and contract.is_published(rel, _frontmatter(path)))


def test_every_page_in_a_draft_folder_is_a_draft() -> None:
    """doc-kitty decides by frontmatter: a working note that is not a draft would be built and published."""
    assert _not_draft_in_draft_folders(DOCS) == []


def test_a_published_working_note_is_caught(tmp_path: Path) -> None:
    (tmp_path / "plans" / "research").mkdir(parents=True)
    (tmp_path / "plans" / "research" / "note.md").write_text("---\ntitle: t\ndoc_status: active\n---\n", encoding="utf-8")
    (tmp_path / "plans" / "research" / "wip.md").write_text("---\ntitle: t\ndoc_status: draft\n---\n", encoding="utf-8")

    assert _not_draft_in_draft_folders(tmp_path) == ["plans/research/note.md"]
