"""Every shipped first-party address is built from the one owned domain (#6468)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit

import pytest

from kernel import site_urls
from kernel.site_urls import DOCS_BASE_URL, OWNED_DOMAIN

pytestmark = [pytest.mark.unit, pytest.mark.fast]

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_docs_base_is_on_the_owned_domain() -> None:
    host = urlsplit(DOCS_BASE_URL).hostname or ""
    assert urlsplit(DOCS_BASE_URL).scheme == "https"
    assert host.endswith("." + OWNED_DOMAIN)


def test_install_and_upgrade_page_exists() -> None:
    assert (_REPO_ROOT / "docs" / f"{site_urls.INSTALL_AND_UPGRADE_PAGE}.md").is_file()


def test_docs_url_joins_one_slash() -> None:
    assert site_urls.docs_url("/guides/x/") == f"{DOCS_BASE_URL}/guides/x"
