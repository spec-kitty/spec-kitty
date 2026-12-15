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

from specify_cli.distribution.simple_index import SimpleIndexProvider

__all__ = [
    "RELEASE_INDEX_URL",
    "release_index_provider",
]

RELEASE_INDEX_URL = "https://spec-kitty.github.io/spec-kitty/simple/"
"""The PEP 503 simple index on the repository's default GitHub Pages address.

Deliberately a literal, not built from :mod:`kernel.site_urls`: the index lives on GitHub Pages
with no custom domain (GitHub would redirect a custom-domain site's ``github.io`` address, and
the providers never follow redirects), so it does not depend on the owned docs domain.
"""


def release_index_provider(*, timeout_s: float = 2.0) -> SimpleIndexProvider:
    """Return the stock latest-version provider, backed by the release index."""
    return SimpleIndexProvider(RELEASE_INDEX_URL, timeout_s=timeout_s)
