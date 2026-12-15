"""Single authority for the web addresses Spec Kitty owns (#6468).

Every first-party URL the CLI prints is built here, so a link can never again
point at a domain nobody holds. The project lives in the ``open-kitty`` GitHub
organization, and its one first-party web host is that organization's GitHub
Pages host (:data:`PAGES_HOST`). User-facing documentation links start at
:data:`DOCS_BASE_URL`; project links at :data:`PROJECT_URL`.

A docs page is named by its path under ``docs/`` in this repository, without
the ``.md`` suffix; ``tests/kernel/test_site_urls.py`` resolves every page named
here against the ``docs/`` tree, so a moved guide reds there instead of printing
a dead link. ``tests/architectural/test_first_party_hosts_are_owned.py`` fails
on any Spec Kitty-branded host under ``src/``, ``scripts/`` or ``packs/``: since
the project moved to ``open-kitty`` (2026-12-15) no branded domain is
first-party.

Layer rule: ``kernel`` imports nothing upward, so every layer can read these.
"""

from __future__ import annotations

__all__ = ["INSTALL_AND_UPGRADE_URL"]

#: The GitHub organization the project lives in.
OWNER_ORG = "open-kitty"

#: The organization's GitHub Pages host: the one first-party web host.
PAGES_HOST = f"{OWNER_ORG}.github.io"

#: The project's repository, its home page.
PROJECT_URL = f"https://github.com/{OWNER_ORG}/spec-kitty"

#: The published documentation site (``site/astro.config.mjs``: ``site`` plus ``base``).
DOCS_BASE_URL = f"https://{PAGES_HOST}/spec-kitty"

#: Install and upgrade guide: ``docs/guides/how-to/installation/install-and-upgrade.md``.
INSTALL_AND_UPGRADE_PAGE = "guides/how-to/installation/install-and-upgrade"


def docs_url(page: str) -> str:
    """Return the published URL of the docs page at ``docs/<page>.md``."""
    return f"{DOCS_BASE_URL}/{page.strip('/')}"


INSTALL_AND_UPGRADE_URL = docs_url(INSTALL_AND_UPGRADE_PAGE)
