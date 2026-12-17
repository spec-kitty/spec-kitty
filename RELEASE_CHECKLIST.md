# Release Checklist

Use this checklist for releases from `main`.

> `main` is the primary release line. A release is published as a GitHub Release (the CLI and the
> `spec-kitty-services` companion), and users install it through the release index `https://open-kitty.github.io/spec-kitty/simple/`, a PEP 503
> simple index derived from the releases (ADR `docs/adr/4.x/2026-12-15-1`). Nothing new is published to
> PyPI; releases up to 4.0.0rc8 stay there.
> `1.x-maintenance` is deprecated overall and reserved for critical maintenance only.
> Historical 2.x release notes remain in Git tags and changelog history; the 4.x release-candidate line ships from `main`; 3.x remains the previously published stable line.

## Pre-Release Preparation

### Version Planning

- [ ] Choose the version with [Semantic Versioning](https://semver.org/):
  - Patch (`X.Y.Z`): bug fixes and small improvements
  - Minor (`X.Y.0`): new features, backward-compatible platform changes
  - Major (`X.0.0`): breaking changes
- [ ] If cutting a prerelease, use a Python-compatible prerelease suffix (`X.Y.ZaN`, `X.Y.ZbN`, or `X.Y.ZrcN`) and plan to publish the final stable cut later as `X.Y.Z`.
- [ ] Confirm the release is intended for `main`, not `1.x-maintenance`.
- [ ] If the release also changes branch policy, docs, or distribution channels, include that in `CHANGELOG.md`.

### Release-Line Sanity

- **Release nightly-gate prerequisite (#5034):** `.github/workflows/release.yml`
  (`Publish Release`) gates `build-release` / `publish-github-release` on a **green
  `ci-nightly` for the exact release SHA** — it dispatches the nightly by the
  release tag and blocks publishing until that run is green (fail-closed on a
  missing, stale, red, or in-progress nightly). Because the `performance` job
  runs weekly (#7704), the gate also requires a `ci-nightly` run from the
  **last 7 days in which the `performance` job executed and passed** (the
  performance job alone decides; other jobs of that run do not; skipped does not
  count; the newest such run is the verdict, so a newer red outvotes an older
  green), on the release SHA or a `main` ancestor of it; without one it
  dispatches the nightly by the tag, which always runs that job. To have the
  verdict before tagging, dispatch it yourself:
  `gh workflow run ci-nightly.yml --ref main`. That dispatch requires repo
  secret **`RELEASE_NIGHTLY_DISPATCH_TOKEN`** (a PAT or GitHub App token); the
  default `GITHUB_TOKEN` cannot trigger a nested `workflow_dispatch`, so
  **without this secret the release gate fails closed and nothing publishes**
  (intentional). Confirm the secret is present before tagging a release.
  - [ ] Confirm the `RELEASE_NIGHTLY_DISPATCH_TOKEN` repo secret exists and is valid.
  - [ ] Confirm it can **write** to Actions, not only read (#5043). The gate
    reads runs with any token, then dispatches with `POST
    .../actions/workflows/ci-nightly.yml/dispatches`; a read-only token passes
    the reads and gets HTTP 403 there. That is why no 4.0 tag push ever passed
    the gate. What the token needs:
    - fine-grained PAT: resource owner `spec-kitty`, repository access limited to
      `spec-kitty/spec-kitty`, repository permission **Actions: Read and write**
      (Metadata: Read is implied), approved by the organization if it requires
      approval of fine-grained tokens (a pending token gets the same 403);
    - or a classic PAT: `repo` scope, issued by an account with write access to
      the repository, and SSO-authorized for the organization if SSO is enforced.

    Verify it with the token itself (this starts one real `ci-nightly` run on
    `main`, which also refreshes the weekly performance verdict; expect HTTP 204):
    ```bash
    GH_TOKEN=<the token> gh api -X POST \
      repos/spec-kitty/spec-kitty/actions/workflows/ci-nightly.yml/dispatches \
      -f ref=main -f 'inputs[mode]=full' -i | head -1
    ```
    A 403 here prints GitHub's reason; the gate now prints it too.
- **No `skip_nightly` waiver.** A release publishes only through a passing
  nightly gate. `skip_nightly` stays in the workflow as an emergency control,
  but using it is not a release route: if the gate fails, fix the cause (the
  token, a red nightly) and re-run. Every 4.0 release candidate up to rc8 was
  published with the waiver because of the token defect above; that ends here.
- [ ] Confirm the default branch is `main`.
- [ ] Confirm `1.x-maintenance` exists and is marked maintenance-only.
- [ ] Confirm open PRs are targeted intentionally:
  - New product work should target `main`.
  - Maintenance-only fixes should target `1.x-maintenance`.
- [ ] Confirm GitHub Pages is enabled with no custom domain (the site is served at
  `https://open-kitty.github.io/spec-kitty/`), and that the `github-pages` environment lets
  `main` deploy: `docs-pages.yml` is the one Pages deployer and serves the release index at
  `/simple/`. A custom domain would make GitHub redirect the index URL every install command
  names, and the CLI's upgrade check never follows redirects.
- [ ] Confirm `publish-index` can dispatch `docs-pages.yml` (Actions write; it uses
  `RELEASE_NIGHTLY_DISPATCH_TOKEN` when set, else the workflow token).

### Code Quality

- [ ] Run the full test suite:
  ```bash
  pytest tests/ -v
  ```
- [ ] Verify migration registry completeness:
  ```bash
  pytest tests/upgrade/test_migration_robustness.py::TestMigrationRegistryCompleteness -v
  ```
- [ ] Run release validation in branch mode:
  ```bash
  python scripts/release/validate_release.py --mode branch --tag-pattern "v*.*.*"
  ```
- [ ] Run linting and formatting checks appropriate for changed files:
  ```bash
  ruff check .
  ruff format --check .
  ```
- [ ] Verify the vendored `packs/built-in/` tree still matches its pin (run BEFORE building; fails on drift):
  ```bash
  spec-kitty charter pack vendor --check
  ```
- [ ] Verify the frozen historical skill-render list is current (run in a full-history clone; exit 1 means
  a shipped skill changed without regenerating, #7700). Regenerate without `--check`, review the
  additions and commit them; the list is append-only.
  ```bash
  uv run --frozen python -m scripts.skills.build_historical_skill_digests --check
  ```
- [ ] Verify the service pins (run BEFORE building; fails on drift). The first command checks
  `pins/read-service.source.yaml` online against the release's `SHA256SUMS`; the other two fetch and
  digest-verify this host's pinned assets, then check the cache. The CLI wheel ships the pins only,
  never a service binary (ADR `2026-10-29-1` D-4); the release workflow asserts that on the built wheel.
  ```bash
  spec-kitty service vendor --service read-service --check
  make sync-services
  make sync-services ARGS=--check
  ```
- [ ] Build the package and verify metadata:
  ```bash
  python -m build
  twine check dist/*
  ```
- [ ] Build and verify the companion wheels from the pins (one platform wheel per pinned target plus the
  binary-free fallback; fails above 95 MB per wheel, warns above 60 MB):
  ```bash
  PYTHONPATH=src python scripts/build_services_wheel.py --out dist-services
  PYTHONPATH=src python scripts/build_services_wheel.py --verify dist-services
  twine check dist-services/*
  ```
- [ ] Verify shared package drift against the release manifest:
  ```bash
  python scripts/release/check_shared_package_drift.py \
    --runtime-pyproject /path/to/spec-kitty-runtime/pyproject.toml
  ```
- [ ] Confirm `.kittify/release/shared-package-compatibility.json` is the
  authoritative 4.0.0 shared-package set and matches `pyproject.toml` plus
  `uv.lock`.
- [ ] Verify the built wheel installs cleanly with plain `pip`:
  ```bash
  python scripts/release/check_exact_install.py --package spec-kitty-cli
  ```

### Release-Candidate Hygiene

Run the full CLI suite locally from a trusted runner before tagging.

- [ ] Record the full CLI test-suite result from `pytest tests/ -v`.

The cross-repo end-to-end suite and the live deployed-dev canary are no longer
part of the release process: both were retired as unused. Cross-repository
behavior checks are planned to return as a dedicated pipeline (#7468).

### Documentation and Metadata

- [ ] Bump `version` in `pyproject.toml`, and bump the same version in the two companion places: the `services`
  extra pin (`spec-kitty-services==X.Y.Z`) and `packages/spec-kitty-services/pyproject.toml`. Then run `uv lock`.
  `validate_release.py` refuses a release where the three differ.
- [ ] Assemble the per-PR changelog fragments: `python -m scripts.release.changelog_fragments assemble --write`
  folds every `docs/changelog/unreleased/<id>.<section>.md` into `## [Unreleased]` and deletes it (run it without
  `--write` first to preview). `validate_release.py --mode tag` refuses while any fragment remains.
- [ ] Add a populated `## [X.Y.Z] - YYYY-MM-DD` section to `CHANGELOG.md`.
- [ ] For prereleases, use the exact prerelease heading (`## [X.Y.ZaN] - YYYY-MM-DD`, etc.).
- [ ] **Keep a populated `## [Unreleased]` heading above the dated section.** A
  release cut renames `## [Unreleased] - X.Y.Z` to the dated heading *and* leaves
  a fresh `## [Unreleased]` (with the next version and the one-line candidate
  placeholder) above it. The docs release-cut fixture (`tests/docs/conftest.py`
  `release_cut_changelog`) reconstructs a post-cut changelog from the live
  `## [Unreleased]` heading and fails closed with `StopIteration` if none exists,
  and branch-mode validation needs that section *populated* — so an empty or
  absent `## [Unreleased]` reds `test_the_guard_still_passes_right_after_a_release_cut`
  and `test_unreleased_us_pass_still_clean_right_after_a_release_cut`. Step 8
  (open the next cycle) carries this heading forward.
- [ ] Remove any `tool.uv.override-dependencies` entries for `spec-kitty-*` packages before tagging.
- [ ] Review `README.md` release-track messaging:
  - `main` should be described as the `4.x` release-candidate line until stable acceptance.
  - `1.x-maintenance` should be described as deprecated maintenance-only.
- [ ] Review installation docs if distribution channels changed.
- [ ] If new ADRs were added, verify they are filed under the correct versioned architecture path.

### Upgrade and Migration Checks

- [ ] Test upgrade on a representative existing project:
  ```bash
  spec-kitty upgrade --dry-run
  spec-kitty upgrade
  ```
- [ ] Verify idempotency:
  ```bash
  spec-kitty upgrade
  ```
- [ ] If migrations changed agent assets or templates, smoke-test at least two agent integrations.

## Release Process

### 1. Create the Release Branch

```bash
git checkout main
git pull origin main
git checkout -b release/X.Y.Z
```

### 2. Commit Release Metadata

```bash
git add pyproject.toml CHANGELOG.md README.md RELEASE_CHECKLIST.md
git commit -m "chore(release): prepare X.Y.Z"
```

### 3. Push and Open the Release PR

```bash
git push origin release/X.Y.Z
gh pr create --base main --title "Release X.Y.Z" --fill
```

### 4. Wait for CI and Review

- [ ] `Release Readiness Check` passes for release metadata.
- [ ] `CI Quality` passes for tests, wheel build, lockfile, and exact install,
  or has explicitly accepted non-blocking failures with issue links.
- [ ] `Check Shared Package Drift` passes: `pyproject.toml`, `uv.lock` and the
  release manifest agree on the shared-package ranges and locks.
- [ ] The PR satisfies the active repository policy; do not rely on GitHub
  workflow enforcement — the workflow files run and post check results, but
  nothing requires them to pass before merge.
- [ ] Maintainer approval is recorded.
- [ ] Any release-note or install-doc feedback is resolved.

### 5. Merge the Release PR

- [ ] Use a merge strategy that leaves a PR marker in the main-branch commit
      message so the `Protect Main Branch` workflow can verify provenance.
      Today that means squash-merge for release PRs; do not use `--rebase`
      unless the protection workflow has been updated to recognize rebased PR
      commits.

```bash
gh pr merge --squash --delete-branch
```

### 6. Tag the Release from `main`

```bash
git checkout main
git pull origin main
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

For prereleases, use the exact prerelease tag instead:

```bash
git tag -a vX.Y.ZaN -m "Release vX.Y.ZaN"
git push origin vX.Y.ZaN
```

If this release depends on a newly pinned shared package, release that upstream
package first, verify it is installable from the distribution channel `uv.lock` resolves it
from (today `spec-kitty-events` and `spec-kitty-tracker` still resolve from PyPI), and only then
tag the CLI.

The tag push starts `Publish Release`. If that run never started, or its nightly
gate failed and you have fixed the cause (see Release-Line Sanity), start it
**from the tag**, so the workflow definition is the one at the release commit:

```bash
gh workflow run release.yml --ref vX.Y.Z -f tag=vX.Y.Z
```

Do not pass `-f skip_nightly=true` (see "No `skip_nightly` waiver" above). Do not
dispatch with `--ref main`, as rc5 to rc7 were: that runs `main`'s workflow file
against the tag. Only
one run per tag executes at a time (the workflow's concurrency group); a second
one waits. Before dispatching, confirm no earlier run for this tag published
anything (`gh run list --workflow release.yml`); if one did, follow the
partial-failure runbook below instead.

> **Reruns of older tags.** A tag cut before the move to GitHub Releases (rc8 or
> earlier) carries the PyPI publication jobs in its own `release.yml`; do not re-run
> those. The rc9 tag, and every later tag, must contain the GitHub Releases workflow.

### 7. Monitor Automated Publishing

- [ ] Watch `.github/workflows/release.yml`:
  ```bash
  gh run watch
  ```
- [ ] Verify the workflow:
  - passes the nightly gate (not waived)
  - runs tests
  - validates release metadata
  - checks shared-package drift
  - proves exact wheel installability with plain `pip`
  - fetches and digest-verifies the pinned services (`sync_services.py --service all`, then `--check`)
  - builds distributions
  - builds and verifies the companion wheels (`build-companion-wheels`)
  - re-verifies the downloaded files against `SHA256SUMS.txt` and `SHA256SUMS-services.txt`
  - attests build provenance of every released file (`actions/attest-build-provenance`)
  - creates the GitHub Release (`publish-github-release`) only after both builds passed, with
    the CLI wheel and sdist, the companion wheels, both checksum files and the SBOM
  - dispatches the Pages deploy (`publish-index`), which regenerates the release index
  - waits until the index lists every file with its checksum, then verifies exact
    installability through the index with no local wheel, and that
    `spec-kitty-cli[services]==X.Y.Z` resolves the companion of that version
- [ ] Confirm the full CLI test-suite result was recorded before the tag.
- [ ] If this is a prerelease, confirm GitHub marks the release as `Pre-release`.
- [ ] Verify the publishing workflow result separately from branch health.
  A successful GitHub release proves publication only; it does not prove
  that `main` is green.
- [ ] Verify CI Quality, Check Shared Package Drift, and other release evidence
  checks on the released commit are green, or record every failing check with an
  issue link before using the release as launch-gate evidence:
  ```bash
  gh run list --commit "$(git rev-parse HEAD)" --limit 20
  ```
- [ ] Verify the GitHub release payload:
  ```bash
  gh release view vX.Y.Z
  gh release download vX.Y.Z --dir /tmp/spec-kitty-release-check
  ```

### Partial-failure runbook

A publication is partial when the GitHub Release exists but a later job failed: the Pages
deploy did not run or failed, or the index check or the install check failed.

1. **Re-run the failed jobs of the same run; never re-dispatch first.**
   ```bash
   gh run rerun <run-id> --failed
   ```
   A re-run reuses the artifacts this run built, so the release assets keep their bytes.
2. **A failed Pages deploy** is fixed in `docs-pages.yml`'s run (its `release-index` job
   reads the Releases API); re-run it, or dispatch it on `main`:
   ```bash
   gh workflow run docs-pages.yml --ref main
   ```
3. **Check the hashes by hand**: the index must list each file with the digest of the
   release's checksum file.
   ```bash
   gh release download vX.Y.Z -p 'SHA256SUMS*.txt' -D /tmp/rel
   python3 scripts/release/build_simple_index.py check --index-url https://open-kitty.github.io/spec-kitty/simple/ \
     --project spec-kitty-cli --sums /tmp/rel/SHA256SUMS.txt \
     --project spec-kitty-services --sums /tmp/rel/SHA256SUMS-services.txt --timeout 0
   ```
   The index leaves out (with a warning in the deploy log) any file whose GitHub digest
   differs from its checksum file. If the release's own files differ, stop and hand the
   decision to the operator (usually: delete the broken assets, cut the next version).

### Listing a new spec-kitty-events release on the index

The release index also serves `spec-kitty-events` from its own GitHub Releases (ADR
`2026-12-15-1`, Amendment 2026-12-17). Nothing rebuilds the index when Events publishes a
release: it is rebuilt by the next docs deploy (a docs push to `main`, a Core release, or a manual
dispatch). To list a new Events release right away:

1. Dispatch the Pages deploy on `main` and wait for it to finish green:
   ```bash
   gh workflow run docs-pages.yml --ref main
   ```
2. Check that the live index lists every Events file with the digest from that release's
   `SHA256SUMS` (Events names the file without `.txt`):
   ```bash
   gh release download vX.Y.Z --repo open-kitty/spec-kitty-events -p SHA256SUMS -D /tmp/events
   python3 scripts/release/build_simple_index.py check --index-url https://open-kitty.github.io/spec-kitty/simple/ \
     --project spec-kitty-events --sums /tmp/events/SHA256SUMS --timeout 0
   ```
   A file whose GitHub digest differs from `SHA256SUMS` is left off the index, with a warning in
   the deploy log; hand that to the operator.

A Core release that should require the new Events version still needs its own change: the range in
`pyproject.toml`, the compatibility manifest and `uv lock`.

### Listing a new Charter client release on the index

The index also serves `openkitty-charter-client`, Charter's generated Python client, from the
`contract-charter-v*` releases of `open-kitty/spec-kitty-charter` (ADR `2026-12-15-1`, Amendment
2026-12-17 (b)). As for Events, nothing rebuilds the index when Charter publishes a contract release.

1. Dispatch the Pages deploy on `main` and wait for it to finish green:
   ```bash
   gh workflow run docs-pages.yml --ref main
   ```
2. Check that the live index lists the client with the digest of its `.sha256` file (Charter
   puts one beside each file, in `sha256sum` format):
   ```bash
   gh release download contract-charter-vX.Y.Z --repo open-kitty/spec-kitty-charter -p 'openkitty_charter_client-*.whl.sha256' -D /tmp/charter
   python3 scripts/release/build_simple_index.py check --index-url https://open-kitty.github.io/spec-kitty/simple/ \
     --project openkitty-charter-client --sums /tmp/charter/openkitty_charter_client-*.whl.sha256 --timeout 0
   ```

Moving the CLI's `charter` extra to a new client version is its own change: the pin in
`pyproject.toml` and `uv lock`.

### 8. Open the Next Development Cycle

Do this as soon as the tag is pushed, ahead of routine merges. Branch-mode release
validation (`scripts/release/validate_release.py --mode branch`) requires `main`'s
version to advance beyond the latest tag. It runs in the scheduled Release Readiness
Check on `main` and on every pull request that changes `pyproject.toml`. Right after
tagging, `main` still carries the tagged version, so that check fails with "Version
does not advance beyond latest tag" until this step lands (#4290).

- [ ] Open a pull request to `main` that moves the working version to the next
  development or candidate version (for example `4.0.0rc2` → `4.0.0rc3` on a
  release-candidate line), with no product changes:
  - `version` in `pyproject.toml`
  - the project's own entry in `uv.lock`
  - `.kittify/metadata.yaml`
  - a new `## [Unreleased] - <next version>` heading at the top of `CHANGELOG.md`
    (do not refresh the docs retrieval index in this pull request: the
    `ci/regen-docs-index` bot pull request regenerates it after merge)
- [ ] Give that pull request priority so it merges ahead of routine work. Changes
  that merge after the tag belong to the next version, not the published one.
- [ ] After it merges, confirm the Release Readiness Check on `main` is green.

## Post-Release Verification

### Package Availability

- [ ] Verify the release index lists the new version and the extra resolves the companion:
  ```bash
  python -m pip index versions --pre --index-url https://open-kitty.github.io/spec-kitty/simple/ spec-kitty-cli
  python -m pip install --dry-run --pre --extra-index-url https://open-kitty.github.io/spec-kitty/simple/ "spec-kitty-cli[services]==X.Y.Z"
  ```
- [ ] Verify the GitHub release is public and includes the wheel, sdist, companion wheels,
  checksums and SBOM, and that a file's provenance verifies:
  ```bash
  gh attestation verify spec_kitty_cli-X.Y.Z-py3-none-any.whl --repo open-kitty/spec-kitty
  ```

### Installation and Upgrade

- [ ] Test a fresh install:
  ```bash
  python -m pip install --force-reinstall --extra-index-url https://open-kitty.github.io/spec-kitty/simple/ spec-kitty-cli==X.Y.Z
  spec-kitty --version
  ```
- [ ] Test an exact prerelease install path in a clean virtualenv:
  ```bash
  python -m venv /tmp/spec-kitty-release-check
  /tmp/spec-kitty-release-check/bin/python -m pip install --upgrade pip
  /tmp/spec-kitty-release-check/bin/python -m pip install --extra-index-url https://open-kitty.github.io/spec-kitty/simple/ "spec-kitty-cli==X.Y.ZaN"
  /tmp/spec-kitty-release-check/bin/spec-kitty --version
  ```
- [ ] Test upgrade from the previous stable release on a sample project.

### Communication

- [ ] If this is a minor or major release, publish release notes and migration guidance.
- [ ] If release-track policy changed, call it out explicitly:
  - `main` is the `4.x` release-candidate line until stable acceptance
  - `1.x-maintenance` is deprecated maintenance-only
  - no new `1.x` releases are planned

## Maintenance-Line Policy

- [ ] Only cut `1.x-maintenance` releases for critical fixes.
- [ ] Do not publish new `1.x` releases.
- [ ] If a `1.x-maintenance` release is needed, use GitHub tags/releases only and state clearly that the line is deprecated.

## Rollback Procedure

If a critical issue is discovered after release:

1. Cut a hotfix from `vX.Y.Z` and release `X.Y.(Z+1)` as soon as practical.
2. If a released artifact is broken and no hotfix is ready yet, mark the GitHub release as a pre-release or delete its broken assets (the next Pages deploy drops them from the index), and update the release notes with the replacement plan. A version still on PyPI (4.0.0rc8 or earlier) is yanked there.
3. Prefer forward fixes over deleting published tags.

## Common Gotchas

### The three version sources must agree (check-readiness gate)

The `check-readiness` CI job (`scripts/release/validate_release.py`, via
`.github/workflows/release-readiness.yml`) fires on **any PR that touches a version
source** (`pyproject.toml` / `uv.lock`) and reds a bump unless all of these agree:

1. **Three version sources in lockstep** — `pyproject.toml` `[project].version`, the
   `uv.lock` `spec-kitty-cli` editable entry (update via `uv lock`, never a hand-edit),
   and `.kittify/metadata.yaml` `spec_kitty.version`. The metadata.yaml one is the easy
   miss — it does not look like a "version file".
2. **A populated CHANGELOG section whose version matches** `pyproject`. In `docs/changelog/CHANGELOG.md`
   the first populated section must match; branch mode tolerates a version-carrying
   `## [Unreleased] - X.Y.Z` heading, tag mode requires a finalized `## [X] - DATE`
   section. A bare `## [Unreleased]` with the version only in prose FAILS.
3. **The bumped version advances beyond the latest git tag** (e.g. `rc2` > tag `v…rc1`).

Changing the `[Unreleased]` heading text changes its anchor slug in the docs retrieval
index. Do not regenerate the index in the pull request: the `ci/regen-docs-index` bot pull
request does it after merge, and `DOCS-INDEX-DRIFT` is only a warning until then. To open a
dev cycle, follow the canonical precedent (`#4017`): bump all three sources and put the
version on the `## [Unreleased] - X.Y.Z` heading. Verify
before pushing:

```bash
PYTHONPATH=. uv run --frozen python scripts/release/validate_release.py --mode branch --tag-pattern "v*.*.*"
```

README install pins and historical version strings in comments/tests are **not** version
sources — leave them.


- **Validation fails with "Version does not advance beyond latest tag"**:
  bump `pyproject.toml` to a higher semantic version. On `main` right after a tag
  this is expected until the next cycle is open; see step 8 of the Release Process.
- **Validation fails with "CHANGELOG.md lacks a populated section"**:
  add `## [X.Y.Z]` with real release notes before tagging.
- **The index check times out**:
  check the `docs-pages.yml` run `publish-index` started (its `release-index` job and the deploy).
- **Fresh install still shows the old version**:
  wait a few minutes for package indexes to refresh, then retry with `pip cache purge` if needed.
- **Prerelease install does not resolve**:
  stop and inspect the published dependency metadata, starting with the built
  wheel's `Requires-Dist` and any newly pinned shared packages.

---

**Last Updated**: 2026-12-10
