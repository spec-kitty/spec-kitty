---
title: 'ADR: distribution moves from PyPI to GitHub Releases and a Pages simple index'
description: 'Spec Kitty is published as GitHub Releases and installed through a PEP 503 simple index derived from them and served on the docs Pages site; nothing new is published to PyPI.'
status: Proposed
doc_status: active
kind: ADR
date: '2026-12-15'
updated: '2026-12-19T00:00:00Z'
---

# Distribution moves from PyPI to GitHub Releases and a Pages simple index

**Status:** Proposed. The operator accepts it by merging this change.

**Date:** 2026-12-15

**Deciders:** Stijn Dejongh (operator).

## Context

The company that owns the PyPI projects `spec-kitty-cli` and `spec-kitty-services` is shutting
down. Nobody can add a trusted publisher for `spec-kitty-services`, so the v4.0.0rc9 release run
failed with HTTP 403 at "Publish companion to PyPI" and nothing reached PyPI. Releases up to
4.0.0rc8 stay on PyPI as they are. The operator decided on 2026-12-15 to stop publishing there.

## Decision

1. **GitHub Releases are the one place a version is published.** `release.yml` creates the
   release only after `build-release` and `build-companion-wheels` both succeeded. It carries the
   CLI wheel and sdist, the companion wheels, `SHA256SUMS.txt`, `SHA256SUMS-services.txt` and the
   SBOM. The files are re-verified against those checksums and attested with GitHub artifact
   attestations (`actions/attest-build-provenance`) before the release is created; the
   attestation replaces PyPI's trusted-publishing provenance (`gh attestation verify`).
2. **Installers use a PEP 503 simple index derived from the releases.** The releases stay the
   single authority. The index lists each file by its release-asset download URL with a
   `#sha256=` fragment from the release's own checksum file, so pip and uv verify every
   download. A file whose GitHub asset digest disagrees with its checksum file is left out, so the
   index never lists a file whose digest differs from `SHA256SUMS`.
3. **One Pages deployer.** The index is served at `/simple/` of the existing docs site, which
   `docs-pages.yml` deploys. Its `release-index` job generates the tree with the read-only token
   (`scripts/release/build_simple_index.py build`); the shared, credential-free docs build adds it
   to the Pages artifact after every built-site gate. A failed generation fails the deploy rather
   than publish a site without the index. `release.yml` dispatches `docs-pages.yml` on `main`
   after the release, then waits until the index lists the new files with their checksums and
   installs `spec-kitty-cli==X` through it (PyPI never held that version, so the install proves the
   index served it) and resolves `spec-kitty-cli[services]==X`.
4. **The index URL has one definition.** `specify_cli.distribution.release_index.RELEASE_INDEX_URL`
   (`https://open-kitty.github.io/spec-kitty/simple/`). The stock upgrade check (`SimpleIndexProvider`, the
   upgrade probe) reads it, the stock profile adds it to upgrade commands as an extra index, and
   `tests/ci/test_release_github_distribution.py` keeps the workflow and install-doc copies equal
   to it.
5. **Install commands add the index; dependencies stay on PyPI.** `uv tool install --index <url>`
   (uv's first-index rule takes `spec-kitty-cli` from the release index only),
   `pip install --extra-index-url <url>`, and pipx through `--pip-args`. A plain `--index-url`
   would hide PyPI, where the CLI's dependencies (`spec-kitty-events`, `spec-kitty-tracker` and
   third-party packages) are published.

## Consequences

- Publication needs no PyPI credential, environment or trusted publisher. The `skip_companion`
  waiver and the PyPI staging and verification script (`scripts/release/pypi_publication.py`)
  are retired: the release carries both distributions or is not created.
- The index is served at the repository's default GitHub Pages address,
  `https://open-kitty.github.io/spec-kitty/simple/`, with no custom domain: a custom domain
  would make GitHub redirect that address, and the CLI's upgrade check never follows redirects.
  Moving the index would mean changing `RELEASE_INDEX_URL`, releasing a CLI, and updating the
  install docs; installs made with the old URL keep working only as long as it resolves.
- A new version reaches the index only after the docs site redeploys (minutes). `release.yml`
  waits for it; an index generation failure blocks docs deploys until fixed.
- `pip --extra-index-url` merges candidates from both indexes. That is safe while the PyPI
  project names stay under maintainer control, which is outside our control once the owning
  company is gone; uv's `--index` (first-index rule) does not have this exposure and is the
  recommended install route.
- JSON and cache contracts that say "PyPI" are kept for now (`latest_pypi_version`,
  `ahead_of_pypi`, `source: "pypi"`, `probe_pypi`, `PyPIProvider`); they now describe the release
  index. Renaming them is follow-up work.
- Shared packages (`spec-kitty-events`, `spec-kitty-tracker`) are still consumed from PyPI; their
  publication is not covered here.

## Amendment 2026-12-17: the index also serves spec-kitty-events

`spec-kitty-events` 12.0.0 and later are released on GitHub only (spec-kitty-events#334), and the
Architect ruled on 2026-12-17 that a shared package is consumed as an officially released version
from its distribution channel, here GitHub (that ruling is recorded in the charter and in ADR
`2026-04-25-1` by #8319). The index now also lists `spec-kitty-events`:

- `build_simple_index.py` reads the releases of `open-kitty/spec-kitty-events`
  (`EXTERNAL_SOURCES`) besides this repository's own. The rules of Decision 2 apply unchanged: each
  link is the original release-asset URL (nothing is copied), with the `#sha256=` fragment from
  that release's `SHA256SUMS`. An asset whose GitHub digest disagrees is left out.
- An external repository supplies only the projects named for it: the Events releases can never
  place a `spec-kitty-cli` or `spec-kitty-services` file on the index. The build refuses to write an
  index that lists no Events file, as it does for the CLI.
- An Events release reaches the index at the next docs deploy. That deploy runs on a push to
  `main` touching the docs inputs, on a manual dispatch, and after a Core release. Nothing runs
  when an Events release is published, but no Core release is needed either: a manual dispatch
  of `docs-pages.yml` lists it. This is an accepted limitation (Captain, 2026-12-17: "Accept and
  proceed"); nothing is built around it.
- Decision 5's "dependencies stay on PyPI" now excludes `spec-kitty-events`, which the CLI resolves
  from this index once it declares `spec-kitty-events>=12.0.0,<13` (a separate change).
- **Correction to Decision 2.** "pip and uv verify every download" is only half true. pip verifies
  an index link's `#sha256=` fragment and refuses other bytes. uv (observed on 0.11.32) does not
  verify the fragment on a direct install (`uv tool install`, `uv pip install --index`). It does
  verify a hash given in a lockfile or requirements file (`uv.lock`, `--hash=`). On the documented
  `uv tool install` route, integrity therefore rests on the index build's digest check (a file
  whose GitHub digest disagrees with `SHA256SUMS` is never listed) and on HTTPS to GitHub. This
  holds for `spec-kitty-cli` as much as for `spec-kitty-events`. Accepted as is (Captain,
  2026-12-17).
- **PyPI shadowing, accepted.** uv's `--index` (first-index rule) takes `spec-kitty-cli` and
  `spec-kitty-events` from this index only, even if PyPI ever lists a higher version. pip with
  `--extra-index-url` merges both indexes and would pick a higher version from PyPI. The
  Consequences bullet on that exposure now covers `spec-kitty-events` as well as `spec-kitty-cli`;
  uv stays the recommended route. Accepted as is (Captain, 2026-12-17).

## Amendment 2026-12-17 (b): the index also serves the Charter client

The Captain decided on 2026-12-17 that Charter's generated Python client is distributed through
this index, following the Events arrangement, for the CLI's optional `charter` extra
(`spec-kitty-cli[charter]`; ungoverned Core needs no part of it). No internal package goes to
PyPI and nothing installs packages at run time.

- `build_simple_index.py` reads the releases of `open-kitty/spec-kitty-charter`
  (`EXTERNAL_SOURCES`), which may supply only `openkitty-charter-client`. The client is published
  on Charter's contract releases (`contract-charter-v*`), the version of the client being the
  contract's (PEP 440 form, for example `0.2.0rc5`).
- Charter records each file's checksum in a `<file>.sha256` beside it, not in a `SHA256SUMS`
  file. The index reads such a per-file checksum only for a wheel or sdist of a project its
  repository may supply, so the jars' and the bundle's checksums are never fetched. Decision 2's
  rules apply otherwise unchanged: the link is the original release asset with the `#sha256=`
  fragment from that checksum, and an asset whose GitHub digest disagrees is left out.
- The build refuses to write an index that lists no Charter client file, as it does for the CLI
  and Events.
- The rebuild stays manual, as for Events: a contract release reaches the index at the next docs
  deploy or a manual dispatch of `docs-pages.yml`. The integrity and shadowing notes of the
  amendment above apply to the client as they do to Events.

## Amendment 2026-12-19: a release carries no companion wheel

The `spec-kitty-services` companion is retired ([ADR 2026-10-29-1](2026-10-29-1-the-events-domain-and-its-java-services-live-in-spec-kitty-events.md), Amendment 2026-12-19). From the next release on, a GitHub Release carries the CLI wheel and sdist, `SHA256SUMS.txt` and the SBOM, and the release workflow builds, uploads and checks no companion file. The index keeps serving the companion wheels already published (4.0.0rc9), so `scripts/release/build_simple_index.py` still lists `spec-kitty-services` among this repository's projects. How service artefacts should reach consumers is tracked as a release blocker in #8363. The rest of this record is unchanged.
