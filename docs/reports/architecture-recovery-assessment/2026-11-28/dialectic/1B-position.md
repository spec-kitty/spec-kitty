---
doc_status: draft
updated: '2026-11-29'
---

# Topic 1, side 1B: do not release the present `main` as a 3.x version

Profile `reviewer-renata`: I assess and recommend; the product owner decides. The intent (a deliberate stopping point, a stable release if viable and functional, then the 4.x cycle) is not in question; I argue about how to carry it out.

## Position in five lines

1. Releasing the present `main` as 3.3.0 (or any 3.x) breaks four mechanisms that compare versions against 4.0.0: migration selection, the downgrade guard, the release gate and the CLI's own upgrade notice.
2. It also puts a minor-version label on a release that removes `spec-kitty~ merge`, the dashboard and the hosted commands, and moves every 3.2.7 user forward by 12,346 commits the next time they upgrade.
3. The latest 3.x release already exists: v3.2.7, stable, on its own line `release/3.2.6.x`. Declaring it the final 3.x meets the words of the response without changing any code.
4. My choice: v3.2.7 is declared the final 3.x. The stop on `main` is a named tag that is not published, and the first 4.x release is the Charter-integrated pre-release.
5. If the product owner wants the remediated code released as stable, and it meets a checkable bar, release it as 4.0.0 and number the new cycle 5.x. Never as 3.x.

Tags: [ran] read-only command; [read] file at `main` `be8eec3c`; [live] `gh api` or PyPI read today.

## 1. Verified starting facts

| Fact | Evidence |
|---|---|
| `main` is 4.0.0rc9; tags v4.0.0rc1 to rc8 exist | `pyproject.toml:3`; `git tag -l 'v4*'` [ran] |
| v3.2.7 (2026-09-10) is **not** an ancestor of `main`. It is the tip of `origin/release/3.2.6.x`, 12,346 commits behind `main` | `git merge-base --is-ancestor` → not-ancestor; `git rev-list --count v3.2.7..HEAD` [ran] |
| On PyPI: latest stable 3.2.7; rc1 to rc8 published and not yanked; **4.1.5 and 4.2.0a1 published and yanked** ("wrong version number", "misnumbered") | `pypi.org/pypi/spec-kitty-cli/json` [live] |
| The nightly is red three nights running (runs 114 to 116) | `gh api …/ci-nightly.yml/runs` [live] |
| #7300 and #7887 (P1, consolidation can delete a commit or rewrite other Missions' status) and #4221 and #4034 (research and documentation Missions) are open | `gh api …/issues/N` [live] |

## 2. What breaks if `main` is released as 3.x

### 2.1 Migration selection drops the release's own migrations

`spec-kitty upgrade` targets the CLI's own version (`cli/commands/upgrade.py:1923-1928`, `_resolve_upgrade_target` returns `__version__`). The registry keeps a migration only when `Version(migration.target_version) <= Version(to_version)` (`upgrade/registry.py:317-326`; the docstring at 115-119 calls the target "an UPPER bound (#6431)"). At least 28 migrations declare a 4.0.0rcN target: 1 at rc1, 7 at rc5, 1 at rc6, 3 at rc7, 13 at rc8 and 3 at rc9 [ran: grep over `upgrade/migrations/`]. With `__version__ = 3.3.0`, a 3.2.7 project upgrading to 3.3.0 gets none of them except the one `ledger_adoption` migration, which is never capped. That leaves out the activation ledger move, the command-skill renames and the agent-gitignore narrowing (`cli/commands/upgrade.py:130-131`, `migrate_cmd.py:1941`). The code it then runs expects their results.

There are two ways to repair this, and both are costly:
- **Edit `target_version` in each shipped migration.** Every migration's `content_hash` is computed from its own module bytes (`migrations/base.py:294-300`). Drift is flagged on every project that recorded the old hash. The project's own rule says a shipped migration is not edited (DIRECTIVE_044, cited in CLAUDE.md "Migration Ledger Model"). The order-manifest gate also requires target versions to be monotonic (`tests/architectural/test_migration_order_manifest.py:60-71`).
- **Change the selection rule.** That alters the upgrade engine, which is general remediation inside the freeze (A/18 A.4, "may not: refactors").

### 2.2 Projects stamped 4.0.0rcN refuse the upgrade

`validate_upgrade_target` returns "Refusing to downgrade project metadata from {from} to {target}" whenever the target is lower than the project's recorded version (`upgrade/runner.py:156-171`, called at `cli/commands/upgrade.py:2507-2513`). Six of the nine ecosystem repositories in this workspace are stamped 4.0.0rc8 or rc9: core, doc-kitty, spec-kitty-events, spec-kitty-charter, spec-kitty-qa and spec-kitty-container (`.kittify/metadata.yaml` [ran]). The same holds for every outside user who installed a candidate. A 3.3.0 CLI cannot upgrade any of them.

### 2.3 Candidate users never see the "final" release

`pip install -U`, `pipx upgrade` and `uv tool upgrade` do not move a 4.0.0rc8 install to 3.3.0, because 3.3.0 sorts lower (PEP 440). The CLI's own notice agrees: `is_outdated` is true only when `Version(latest) > Version(installed)` (`compat/planner.py:528-538`). The rc channel picks the highest installable version, release candidates included (`compat/provider.py:132-149`). Candidate users therefore stay on rc8, without the roughly 1,200 commits and 98 "fixed" fragments since then (`docs/changelog/unreleased/` [ran]). If one of them pins `==3.3.0` by hand, they hit 2.2.

### 2.4 The release gate refuses the tag

`release.yml` runs `validate_release.py --mode tag`. That script lists **every** `v*.*.*` tag in the repository and refuses any version that is not higher than the highest one (`scripts/release/validate_release.py:547-552, 609-618, 835-842`). Since v4.0.0rc8 exists, `v3.3.0` fails. The same check exists on `release/3.2.6.x` [ran: `git show origin/release/3.2.6.x:scripts/release/validate_release.py`], so no new 3.x tag of any kind can pass without a change to release tooling. The maintainer waiver skips only the nightly gate (`release.yml:13-14, 62`).

### 2.5 The pins say 4

`packs/built-in.source.yaml` carries `requires_core: '>=4.0.0rc7,<5'` and `pins/read-service.source.yaml` carries `'>=4.0.0rc8,<5'` [read]. `spec-kitty charter pack vendor` and `spec-kitty service vendor` both refuse a core version outside that range (`cli/commands/charter/pack_vendor.py:120-131`; `services/vendor.py:189-191`, code `VENDOR_REQUIRES_CORE`). Both pins live in core: cheap to fix, but the next pin bump fails until they are.

### 2.6 The label would misstate the content

The changelog says it follows Semantic Versioning (`CHANGELOG.md:3`). Since v3.2.7, `main` has renamed `spec-kitty~ merge` to `consolidate`, removed `auth`, `sync` and the dashboard, and changed JSON error contracts. Compare `git ls-tree v3.2.7 src/specify_cli/cli/commands/` (which has `auth.py`, `merge.py`, `sync.py`) with `main` [ran], and see the "Breaking" sections of rc5, rc7 and rc8 (`CHANGELOG.md:38, 437, 700`). A 3.3.0 that removes commands is a major change under a minor number. Everyone on 3.2.7 gets it on their next unpinned upgrade, and so does any dependency constraint written `<4`. The stable channel is what protects those users today.

### 2.7 A stable label on what is known to be broken

The response itself sets the bar: "non-RC release if viable and functional". Today the nightly is red, two of the four built-in mission types cannot be completed, and two open P1 consolidation defects can lose or rewrite recorded work (§1). Whatever the number, a stable release of this commit tells users to rely on it. Concession: #4034 predates v3.2.7 (opened 2026-09-08), so 3.2.7 is not clean either. The data-loss defects #7300 and #7887 were found on the 4.0.0 line.

### 2.8 Neither yanking nor superseding helps

Yanking rc1 to rc8 does not remove them for anyone who pinned an exact version (PEP 592), and it would take away the only installable build of the remediated code. Leaving them in place means they keep outranking 3.3.0 (2.3).

## 3. The alternatives

| Option | Meets the words | Code changed | Users on 3.2.7 | Users on rc | New cycle number |
|---|---|---|---|---|---|
| A. `main` released as 3.3.0 (side 1A) | yes | migrations or registry, release gate, two pins, docs | jump 12,346 commits under a minor label | stranded (2.3) or refused (2.2) | 4.1.0a1. 4.1.5 is burned, so the 4.1 line has five free patch numbers |
| B. 3.2.8 cut from `release/3.2.6.x` | yes | release gate on that branch | nothing new | unaffected | free |
| **C. v3.2.7 declared final; `main` stop as a tag that is not published** | "latest 3.X release" yes; "cut" becomes a declaration | none | unaffected | stay on rc8 until the pre-release | 4.x pre-release (4.1.0a1 per A/18 C.4) |
| D. `main` released as 4.0.0 stable; new cycle is 5.x | stable yes; "not the first 4.X" no | `<5` in both pins at the first 5.x bump | normal major upgrade with breaking notes | normal upgrade | 5.0.0a1 |

**I would choose C.** It changes no code, satisfies the response literally (the latest 3.x release is the stopping point of the 3.x line), leaves the stable channel where it is, and does not need a viability programme. Making `main` meet a stable bar now (green nightly, two mission types repaired, two P1 defects fixed) is exactly the expanding corrective work the steer rules out (steer §1). The tag can carry no version number, for example `stop/2026-11`, which avoids naming anything 4.0.0. The 4.x cycle's first public release is then the Charter-integrated pre-release, as the steer's sequence already says (steer §1, item 4).

**If the product owner wants the remediated code published as stable**, D is the honest number. Every comparison in the code, the release gate and the pins already assumes 4. The breaking changes justify a major version. Candidate users upgrade normally. The cost is that the Charter-integrated cycle is called 5.x instead of 4.x. That changes the product owner's label and nothing else. I would accept D only against a written bar: a green nightly on the exact SHA (performance included), every built-in mission type completable or removed from `init`, no open P1 of the data-loss class, and upgrades from 3.2.7 and from rc8 each run once.

B ships nothing new and still needs a release-gate change. A costs most.

## 4. The freeze and a maintenance obligation

A/18 A.4 forbids fixes for P1 to P3 defects on `main` "however small". A stable release of `main` (A or D) creates users who reasonably expect fixes, and A.4 would refuse every one. That opens a second line to keep green. The release gate needs a green nightly for the exact SHA it publishes (`release.yml:60-85`), so a maintenance branch needs nightlies of its own.

If the product owner takes A or D, the freeze has to say:
- the maintenance branch's name;
- that it takes only security and data-loss fixes, each by a recorded product-owner exception;
- that fixes go to the branch only and are not ported forward;
- when it ends (for example, at the first stable release of the new cycle).

Under C the obligation is close to nothing. `release/3.2.6.x` already exists, and a 3.2.8 would be cut only for a security fix, by exception, with a release-gate change local to that branch. The freeze of A.4 then reads exactly as written.

## What I concede

- C ships no stable release of the remediated code. Candidate users keep rc8's defects until the pre-release, and "non-RC release" becomes a declaration instead of a cut.
- D keeps the steer's sequence but renames the product owner's "4.x cycle" to 5.x. That is a real departure from the wording of the response.
- The pin fixes in 2.5 are cheap. My strongest points are 2.1 to 2.4 and 2.6.
- I did not measure outside candidate use; my evidence is the ecosystem's own repositories.

## What would change my mind

- A selection rule that already handles a lower-numbered successor, for example a test showing that a 3.3.0 build applies the 4.0.0rcN migrations to a 3.2.7 project. I found none.
- Evidence that almost no user outside the ecosystem's own repositories runs a 4.0.0 candidate (PyPI download statistics by version).
- A statement from the product owner that "3.x" must name the remediated code itself, and is not a label for the old generation. Even then I would ask for D's bar to be met first.

## Questions for the product owner

1. Does "the latest 3.X release" have to be a new release, or may v3.2.7 be declared final, with the stop on `main` as a tag that is not published (C)?
2. If a new stable release of `main` is wanted, may it be numbered 4.0.0, with the Charter-integrated cycle numbered 5.x (D)?
3. Whatever the number, is the stable bar of §3 the meaning of "viable and functional", and does a red bar mean no stable release rather than more work?
4. If a stable release is cut from `main`, which maintenance line exists, what does it accept, and when does it end?
