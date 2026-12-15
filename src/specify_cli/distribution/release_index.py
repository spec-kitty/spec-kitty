"""The Spec Kitty release index: where stock installs look for new versions.

Spec Kitty is distributed through GitHub Releases. A PEP 503 simple index,
derived from those releases and served on the project's GitHub Pages site,
lists every released file by its release-asset download URL with a
``#sha256=`` fragment (ADR ``2026-12-15-1``). Existing PyPI releases (up to
4.0.0rc8) stay on PyPI; nothing new is published there.

:data:`RELEASE_INDEX_URL` is the one place the index location is defined. The
release workflow and the install docs carry copies that
``tests/ci/test_release_github_distribution.py`` keeps equal to it.
"""

from __future__ import annotations

from kernel.site_urls import DOCS_BASE_URL
from specify_cli.distribution.simple_index import SimpleIndexProvider

__all__ = [
    "RELEASE_INDEX_URL",
    "release_index_provider",
]

RELEASE_INDEX_URL = f"{DOCS_BASE_URL}/simple/"
"""The PEP 503 simple index on the docs site's custom domain.

The same tree is reachable at the repository's default GitHub Pages address only once the
custom domain is removed (GitHub redirects that address to the custom domain while one is set,
and the providers never follow redirects); see the ADR for that fallback.
"""


def release_index_provider(*, timeout_s: float = 2.0) -> SimpleIndexProvider:
    """Return the stock latest-version provider, backed by the release index."""
    return SimpleIndexProvider(RELEASE_INDEX_URL, timeout_s=timeout_s)
