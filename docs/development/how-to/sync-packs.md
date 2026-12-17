---
title: How to sync and bump the built-in pack
description: Fetch the pinned built-in pack tree into a checkout, work offline from the cache, and bump the pin after changing pack content upstream.
doc_status: active
kind: How-To
updated: '2026-12-17T00:00:00Z'
audience:
- profile: internal/maintainer
  guidance_text: Written for the Maintainer reader.
related:
- adr/3.x/2026-08-16-2-open-packs-is-source-of-truth-for-built-in-doctrine
- adr/3.x/2026-08-16-3-spec-kitty-internal-is-a-public-org-pack-not-force-shipped
---
# How to sync and bump the built-in pack

`packs/built-in/` is not committed to this repository. Its source is
`spec-kitty-open-packs`; core holds the pin lockfile `packs/built-in.source.yaml`. This page
covers fetching the tree and bumping the pin. Core no longer pins or loads the `internal`
pack; an old `packs/internal/` directory or `packs/internal.source.yaml` left in a checkout
is ignored and can be deleted.

## Fetch the tree

Run this once in every checkout, including each lane and coordination worktree:

```bash
make sync-packs
```

The command fetches the pinned commit, verifies the clean-tree digest and places the tree.
`make dev-setup` runs it for you. `make test-fast` does not, so a fresh worktree needs it
before tests that read pack content.

## Work offline

Fetched trees are cached under the per-user cache directory plus `open-packs/<sha>/<subtree>`,
and shared by all worktrees. That directory is `${XDG_CACHE_HOME:-~/.cache}/spec-kitty` on
Linux, `~/Library/Caches/spec-kitty` on macOS and `%LOCALAPPDATA%\spec-kitty\Cache` on
Windows (one authority since #6488: `kernel.user_dirs.user_cache_dir()`). To use only the cache:

```bash
uv run --frozen python scripts/sync_packs.py --pack all --offline
```

To verify the placed tree against the pin without changing anything, add `--check`.

## Change pack content

1. Author the change in `spec-kitty-open-packs` (`packs/built-in`) and
   merge it there.
2. Bump the pin in core:

   ```bash
   spec-kitty charter pack vendor --pack built-in --ref <sha>
   ```

   `--ref` accepts a commit SHA or a branch; only the resolved SHA is written. The command
   enforces the pin's `requires_core` range and rewrites only the lockfile.
3. Run `make sync-packs` to place the new tree, then commit the lockfile.
4. Verify offline with `spec-kitty charter pack vendor --pack built-in --check`.

Never edit files under `packs/built-in/` in core: the next sync
overwrites them. Command templates under `.claude/` and the other agent directories are
generated copies and are not edited either.

## Error codes

| Code | Meaning | Fix |
|------|---------|-----|
| `PACK_PIN_INVALID` | Lockfile missing, malformed, or still the all-zero placeholder commit | Bump the pin to a real open-packs commit |
| `PACK_COMMIT_UNRESOLVABLE` | The commit or ref cannot be found upstream, or the pinned commit lacks the pack subtree | Check the SHA exists in `spec-kitty-open-packs` and contains `packs/<pack>` |
| `PACK_SYNC_UNAVAILABLE` | No network and no cache entry | Run once online, then `--offline` works |
| `PACK_DIGEST_MISMATCH` | Fetched tree does not match the pinned digest, a cached tree was tampered with, or the fetched tree contains a symlink | Clear that cache entry (`<cache dir>/open-packs/<sha>`, where `<cache dir>` is the per-user cache directory named above) and re-run `make sync-packs`; re-bump the pin only if the upstream content changed. Do not edit the digest by hand |
| `PACK_TREE_STALE` | Placed tree differs from the pin | Run `make sync-packs` |

A source checkout whose built-in tree was never fetched raises `BuiltInPackMissing`, which
points to `make sync-packs`. An installed wheel is never affected.

## What does not change

Nothing under `packs/internal/` ships in the wheel or sdist, and built-in content ships
unchanged to every consumer. See ADR `2026-08-16-3`.
