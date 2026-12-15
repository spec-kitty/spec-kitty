"""Release-index upgrade probe with no-upgrade classification.

This module is the network-touching half of the "no-upgrade available" UX
introduced for FR-007 / WP09. It performs a single, timeout-bounded GET against
the ``spec-kitty-cli`` project page of the release index (a PEP 503 simple
index derived from GitHub Releases, ADR ``2026-12-15-1``) and classifies the
installed CLI version.

Names that say "PyPI" (``probe_pypi``, ``latest_pypi_version``,
``ahead_of_pypi``) predate the move off PyPI. They are kept because the
notifier cache persists them; they now mean "the release index".

The probe applies the **secure-design-checklist** tactic
(`packs/built-in/tactics/secure-design-checklist.tactic.yaml`) to the new
external surface. Specifically:

- **Least Privilege**: a single GET against a public endpoint, no auth, no PII.
- **Bounded input**: redirects are not followed and the body is streamed
  and abandoned once it passes 1 MiB; every version is regex-validated before use.
- **Fail-Safe Defaults**: every exception is caught and resolves to
  ``UpgradeChannel.UNKNOWN`` with the error captured. No exception escapes
  into the CLI hot path.
- **Complete Mediation**: the timeout is enforced via ``httpx.Client(timeout=...)``
  and applied to the request.
- **Economy of Mechanism**: pure functions, frozen dataclasses, no I/O outside
  the GET. The cache is a sibling module's concern.

The probe **never** raises. Callers can rely on the returned
``UpgradeProbeResult`` being well-formed even on total network failure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import httpx

from kernel.clock import datetime, now_utc
from kernel.site_urls import PROJECT_URL

from specify_cli.core.version_compare import is_version_newer, try_parse_version
from specify_cli.distribution.release_index import RELEASE_INDEX_URL

RELEASE_INDEX_PROJECT_URL = f"{RELEASE_INDEX_URL}spec-kitty-cli/"
"""The release index's PEP 503 project page for ``spec-kitty-cli``."""

PYPI_JSON_URL = "https://pypi.org/pypi/spec-kitty-cli/json"
"""PyPI's JSON metadata endpoint, which the probe queried before the move to the release index.

Kept for the public contract (#798); nothing in Spec Kitty queries it any more.
"""

_MAX_RESPONSE_BYTES = 1_048_576

DEFAULT_TIMEOUT_S = 2.0
"""Hard ceiling on the probe wall-clock budget. Any timeout resolves to UNKNOWN."""


def _read_capped(client: httpx.Client, url: str) -> bytes | None:
    """GET *url* and return its body, or ``None`` once it exceeds the cap.

    The body is streamed and the read stops at the first chunk past
    ``_MAX_RESPONSE_BYTES``, so an oversized response is never buffered whole.
    """
    with client.stream("GET", url) as response:
        response.raise_for_status()
        declared = response.headers.get("Content-Length", "")
        if declared.isdigit() and int(declared) > _MAX_RESPONSE_BYTES:
            return None
        chunks: list[bytes] = []
        size = 0
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > _MAX_RESPONSE_BYTES:
                return None
            chunks.append(chunk)
        return b"".join(chunks)


class UpgradeChannel(StrEnum):
    """Classification of installed CLI version relative to release-index metadata.

    The four values correspond to the channel-classification rules in
    ``contracts/upgrade-probe-and-notifier.md``.
    """

    ALREADY_CURRENT = "already_current"
    """Installed version equals the latest stable version on the release index (you're on the latest)."""

    AHEAD_OF_PYPI = "ahead_of_pypi"
    """Installed version > the latest stable version on the release index (RC/dev build ahead of release)."""

    NO_UPGRADE_PATH = "no_upgrade_path"
    """Installed version not present in the release index (a build it does not list)."""

    UPGRADE_AVAILABLE = "upgrade_available"
    """Installed version is older than the latest stable version on the release index; existing nag owns it."""

    UNKNOWN = "unknown"
    """Probe failed: timeout, HTTP error, parse error, or malformed response."""


@dataclass(frozen=True)
class UpgradeProbeResult:
    """Outcome of a single release-index probe.

    Frozen dataclass — caller cannot mutate. Serialized to JSON for the
    sibling notifier's cache; see ``upgrade_notifier`` for the cache schema.
    """

    installed_version: str
    """The value ``get_cli_version()`` returned at probe time."""

    latest_pypi_version: str | None
    """The latest stable version on the release index, or ``None`` when the probe failed.

    Channel-aware (T022, C-CHN-2): when the rc channel is opted into (see
    ``prerelease`` on :func:`probe_pypi`), this is instead the highest
    version across ``releases`` (pre-releases included). Default-off (the
    common case) this is the latest stable version.
    """

    channel: UpgradeChannel
    """Classification of ``installed_version`` relative to release-index metadata."""

    probed_at: datetime
    """UTC timestamp of the probe. ISO-8601 when serialized to the cache."""

    error: str | None = None
    """Populated when ``channel == UNKNOWN``; otherwise ``None``."""

    releases: tuple[str, ...] = field(default=())
    """All versions the release index lists. Empty tuple on probe failure.

    Kept in the result so the notifier's cache layer can re-classify if the
    installed version changes mid-cache-window without re-probing.
    """


def probe_pypi(
    cli_version: str,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    transport: httpx.BaseTransport | None = None,
    prerelease: bool | None = None,
) -> UpgradeProbeResult:
    """Query the release index and classify the installed CLI version.

    Args:
        cli_version: The installed CLI version (from ``get_cli_version()``).
        timeout_s: Hard timeout on the network call. Defaults to 2 s.
        transport: Optional httpx transport for tests (``MockTransport`` etc.).
            Production callers should leave this unset.
        prerelease: Channel override for tests. ``None`` (the production
            default) resolves the single read via
            ``core.channel.prerelease_enabled()`` — this function is the top
            of its own call graph (the notifier caller doesn't thread the
            channel through), so it is the one place the flag is read rather
            than accepted as a required argument. When True (T022, C-CHN-2),
            classification uses the highest version across all published
            releases (pre-releases included) instead of the latest stable
            version, so an installed rc build is classified against
            its own channel instead of always reading ``AHEAD_OF_PYPI``.

    Returns:
        A well-formed ``UpgradeProbeResult``. Never raises.

    Notes:
        - The User-Agent identifies the CLI per the secure-design-checklist
          "Open Design" principle (auditable client identity).
        - The function swallows ``Exception`` deliberately. Index / network
          failures must not break the user's command invocation. The error
          message is captured in ``UpgradeProbeResult.error`` for debugging.
    """
    if prerelease is None:
        from specify_cli.core.channel import prerelease_enabled

        prerelease = prerelease_enabled()

    user_agent = f"spec-kitty-cli/{cli_version} ({PROJECT_URL})"
    probed_at = now_utc()

    try:
        client_kwargs: dict[str, Any] = {
            "timeout": httpx.Timeout(timeout_s),
            "headers": {"User-Agent": user_agent},
        }
        if transport is not None:
            client_kwargs["transport"] = transport

        with httpx.Client(follow_redirects=False, **client_kwargs) as client:
            raw = _read_capped(client, RELEASE_INDEX_PROJECT_URL)
        if raw is None:
            return _unknown(cli_version, probed_at, "release index response is oversized")

        from specify_cli.distribution.simple_index import _highest_version, _versions_from_html

        # Yanked files are already left out (PEP 592); a version is "released"
        # when at least one of its files is installable.
        releases = tuple(dict.fromkeys(_versions_from_html(raw.decode("utf-8", errors="replace"), None)))
        latest = _highest_version(list(releases), include_prerelease=False)
        if latest is None:
            return _unknown(cli_version, probed_at, "release index lists no spec-kitty-cli version")

        channel_latest = _channel_latest(latest, releases, prerelease=prerelease)
        channel = _classify(cli_version, channel_latest, releases)
        return UpgradeProbeResult(
            installed_version=cli_version,
            latest_pypi_version=channel_latest,
            channel=channel,
            probed_at=probed_at,
            error=None,
            releases=releases,
        )

    except Exception as exc:  # noqa: BLE001 — fail-safe-default per secure-design-checklist
        return _unknown(cli_version, probed_at, f"{type(exc).__name__}: {exc}")


def _channel_latest(stable_latest: str, releases: tuple[str, ...], *, prerelease: bool) -> str:
    """Return the "latest" version to classify against, per the active channel.

    Default (``prerelease=False``, C-CHN-1): *stable_latest* — the highest
    stable version on the index — unchanged. Opted in
    (``prerelease=True``, C-CHN-2): the highest version across installable *releases*
    (pre-releases included), reusing ``simple_index._highest_version`` as the
    single source of truth so this module and ``compat.provider`` never
    drift on "highest version, rc's included" semantics.
    """
    if not prerelease:
        return stable_latest

    from specify_cli.distribution.simple_index import _highest_version

    highest = _highest_version([stable_latest, *releases], include_prerelease=True)
    return highest if highest is not None else stable_latest


def _unknown(cli_version: str, probed_at: datetime, error: str) -> UpgradeProbeResult:
    """Build an UNKNOWN-channel result with a debug-friendly error string."""
    return UpgradeProbeResult(
        installed_version=cli_version,
        latest_pypi_version=None,
        channel=UpgradeChannel.UNKNOWN,
        probed_at=probed_at,
        error=error,
        releases=(),
    )


def _classify(
    installed: str,
    latest: str,
    releases: tuple[str, ...],
) -> UpgradeChannel:
    """Classify the installed version against release-index metadata per the contract.

    Returns ``UNKNOWN`` only when the installed version cannot be parsed as a
    PEP 440 version. Network/parse failures are handled upstream in
    :func:`probe_pypi`.
    """
    installed_ver = try_parse_version(installed)
    if installed_ver is None:
        return UpgradeChannel.UNKNOWN

    # ``latest`` may be malformed — try_parse_version falls through to the
    # releases-membership check below (via is_version_newer returning False)
    # rather than raising.
    latest_ver = try_parse_version(latest)

    if latest_ver is not None and installed_ver == latest_ver:
        return UpgradeChannel.ALREADY_CURRENT
    if is_version_newer(installed, latest):
        return UpgradeChannel.AHEAD_OF_PYPI

    # installed != latest (or latest unparseable). Check releases membership.
    if installed not in releases:
        return UpgradeChannel.NO_UPGRADE_PATH

    # Installed version is in releases but is older than latest. There IS an
    # upgrade path, so the no-upgrade notifier must stay silent and let the
    # existing upgrade nag render the actionable prompt.
    return UpgradeChannel.UPGRADE_AVAILABLE


__all__ = [
    "PYPI_JSON_URL",
    "DEFAULT_TIMEOUT_S",
    "UpgradeChannel",
    "UpgradeProbeResult",
    "probe_pypi",
]
