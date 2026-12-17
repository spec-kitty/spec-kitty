---
title: 'ADR: the tracker integration is retired'
description: 'The tracker command group and package, the mission-origin seam and the spec-kitty-tracker dependency are removed with no replacement; user data is left untouched.'
status: Proposed
doc_status: active
kind: ADR
date: '2026-12-17'
updated: '2026-12-17T00:00:00Z'
---

# The tracker integration is retired

**Status:** Proposed. The operator accepts it by merging this change.

**Date:** 2026-12-17

**Deciders:** Stijn Dejongh (operator), who authorised the retirement on 2026-12-17:
"Option B authorised in full … Retire the incumbent tracker integration and dependency.
Preserve useful intellectual capital, historical provenance and existing user data. Do not
introduce speculative compatibility machinery or implement a replacement integration."

## Context

The `spec-kitty tracker` command group began in February 2026 (PR #199) as the command-line half
of a hosted tracker feature. The hosted half was removed from open-core in #6164. What remained
drove two local command-line trackers, Beads (`bd`) and FP (`fp`), through the external
`spec-kitty-tracker` package (0.5.2, PyPI). Its upstream organisation is gone, and the PyPI
projects of that organisation are being lost (#8285).

The research record of Operation Loose Ends
([Wayfinder, `docs/research/operation-loose-ends-2026-12/`](https://github.com/open-kitty/wayfinder/tree/main/docs/research/operation-loose-ends-2026-12),
open-kitty/wayfinder#66) established, as evidence:

- no user outside the maintainers and an earlier agent programme was found;
- the Beads "program gateway" (TRK-M1-04) was built by that programme to protect its own Beads
  work graph;
- of the integration's guarantees, the egress consent gate, the Beads allow-list and credential
  file safety were realised and tested; field ownership, conflict handling and the sync engine
  were reached but never asserted by Core's tests;
- the mission-origin seam (`core/adapters.py`) had no producer and no consumer since #6164.

## Decision

1. **Removed, with no replacement.** The `spec-kitty tracker` command group
   (`cli/commands/tracker.py`), the `specify_cli.tracker` package and the `spec-kitty-tracker`
   dependency are removed. `spec-kitty tracker` is an unknown command. There is no alias,
   deprecation stub, compatibility shim or replacement integration.
2. **The mission-origin seam goes with it.** The pending-origin consumer registry and its
   refusal in `core/adapters.py`, the side-effect `import specify_cli.tracker` in
   `agent mission create`, and the post-create origin binding are removed. A leftover
   `.kittify/pending-origin.yaml` is no longer read at Mission creation; `intake --clear` still
   deletes it.
3. **Existing user data is left untouched.** Nothing reads, rewrites or deletes:
   - the `tracker:` block in a project's `.kittify/config.yaml` (the legacy charter-layout
     detector's read of `tracker.doctrine` stays);
   - the cache at `~/.spec-kitty/trackers/<scope>.db`;
   - the credentials file `~/.spec-kitty/credentials` (`tracker/credentials` on Windows).

   There is no migration. The state contract records the cache and credentials as tombstoned
   surfaces with no live writer. The changelog's upgrade note names each and says it may be
   deleted by hand. Shipped migrations are not edited.
4. **No guard is added.** The retirement is not fenced with retired-path lists, import bans
   or retired-package entries: nothing protects a guarantee by keeping the integration out, and
   the same day's #8325 removed such guards for another retired surface. The package is simply
   dropped from the dependency, the release drift check and the compatibility manifest.
5. **The knowledge is kept outside Core.** The capability and guarantee inventory, the history,
   interoperability scenarios, open questions and the preserved 0.5.2 artefact (wheel, sdist,
   MIT licence and sha256) are kept in the Wayfinder research record above. Core keeps no copy.

This record supersedes
[`2026-02-27-2` host-owned tracker persistence boundary](../2.x/2026-02-27-2-host-owned-tracker-persistence-boundary.md),
whose subject no longer exists.

## Consequences

- A project bound to Beads or FP loses `spec-kitty tracker sync`. Beads users keep `bd` itself.
- Any future interoperability with external work-management systems is a new design, not a
  restoration. The research record's scenarios and questions are its starting point; this record
  decides nothing about it.
- The binding charter's "External Contract Packages" section still names `spec-kitty-tracker`.
  Amending it is the operator's act and is left to a charter amendment.

## Not decided here

The shape of any future integration, where an external reference lives, and whether Spec Kitty
owns an adapter at all.
