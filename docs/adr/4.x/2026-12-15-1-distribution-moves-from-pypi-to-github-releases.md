---
title: 'ADR: distribution moves from PyPI to GitHub Releases and a Pages simple index'
description: 'Spec Kitty is published as GitHub Releases and installed through a PEP 503 simple index derived from them and served on the docs Pages site; nothing new is published to PyPI.'
status: Proposed
doc_status: active
kind: ADR
date: '2026-12-15'
updated: '2026-12-15T00:00:00Z'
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
   (`https://docs.spec-kitty.ai/simple/`). The stock upgrade check (`SimpleIndexProvider`, the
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
- The index URL depends on the custom domain `docs.spec-kitty.ai`. If the domain lapses, the same
  tree is served at `https://spec-kitty.github.io/spec-kitty/simple/` once the custom domain is
  removed from the Pages settings (while one is set, GitHub redirects that address to it, and
  the CLI's upgrade check never follows redirects). Moving would mean changing
  `RELEASE_INDEX_URL`, releasing a CLI, and updating the install docs; installs made with the old
  URL keep working only as long as it resolves.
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
