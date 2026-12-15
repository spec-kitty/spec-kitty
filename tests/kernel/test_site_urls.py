"""Every shipped first-party address is built from the one first-party host (#6468)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from kernel import site_urls
from kernel.site_urls import DOCS_BASE_URL, OWNER_ORG, PAGES_HOST, PROJECT_URL

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_docs_base_is_the_pages_project_site() -> None:
    parts = urlsplit(DOCS_BASE_URL)
    assert parts.scheme == "https"
    assert parts.hostname == PAGES_HOST == f"{OWNER_ORG}.github.io"
    # site/astro.config.mjs serves every route under base /spec-kitty/.
    assert parts.path == "/spec-kitty"


def test_project_url_is_the_repository() -> None:
    assert f"https://github.com/{OWNER_ORG}/spec-kitty" == PROJECT_URL


def test_install_and_upgrade_page_exists() -> None:
    assert (_REPO_ROOT / "docs" / f"{site_urls.INSTALL_AND_UPGRADE_PAGE}.md").is_file()


def test_docs_url_joins_one_slash() -> None:
    assert site_urls.docs_url("/guides/x/") == f"{DOCS_BASE_URL}/guides/x"
