# Open Packs proposal: the baseline tactic is a growth cap

Custodian Laboratory, Operation Paw and Claw ("Retire the Scaffolding"),
13 December 2026. A proposal for `spec-kitty/spec-kitty-open-packs`; not
applied there by this session, whose push to that repository was refused.

`0001-growth-cap-tactic.patch` applies with `git am` to
`spec-kitty-open-packs` at `66495ea`.

## What it changes

- **`packs/foundation/tactics/frozen-baseline-shrink-only-ratchet.tactic.yaml`**
  (consumer-facing).
  - The identifier is unchanged, so references, graph edges and selections
    keep resolving. The title and the graph label become "Frozen-Baseline
    Growth Cap"; the notes record the former title.
  - A new first step separates an adjustable budget (raised with a reason when
    a list legitimately grows) from a deliberate monotonic restriction (the
    list must not grow, on a recorded decision).
  - Raising the baseline with a reason is described as the ordinary response
    to legitimate growth; an offsetting cut made only to stay under the number
    is named as a failure mode.
  - The burn-down step is replaced. Removed: "MUST shrink by a minimum number
    of entries per major release", "target of zero by a stated version" and
    "verify compliance at each release cut". In its place: a debt list names an
    owner and the condition under which it ends; a date only if someone will
    act when it passes.
  - No replacement compliance mechanism is added.
- **`packs/internal/tactics/spec-kitty-ratchet-cost.tactic.yaml`** (core team).
  Scoped to debt lists, not every baseline; a passed exit date is a finding
  for the owner, not a gate failure; lowering a cap to the live count is not
  the "re-pin instead of drain" failure; the offsetting cut is named.
- Refreshed: both `pack-manifest.yaml` files (content and manifest hashes),
  both `*.source.yaml` digests, the two generated `docs/packs/` pages, and one
  changelog entry.

## Verified and not verified

- Ran: `scripts/ci/pack_digest.py --update`; `scripts/ci/check_vocabulary.py`
  (0 findings); `tests/ci/test_pack_digest.py`, `test_graph_edge_identity.py`,
  `tests/vocabulary` and the parts of `test_validate_pack_schemas.py` that
  need no network (112 passed).
- Not run: `scripts/ci/validate-packs.sh` and five schema tests. They fetch
  the charter's pack schemas from a repository this session cannot read, and
  fail closed with HTTP 404. The charter service checks were not run either.
- The manifest hashes were recomputed by hand from the documented rule
  (`docs/contracts/index.md`: SHA-256 of the canonical JSON without
  `manifest_hash`), which reproduces the existing value on the unmodified
  file. `pack-doctor` did not confirm them.

## Left alone, for a decision

- `DIRECTIVE_043`, the `defect-class-construction-gate` procedure, the
  `architectural-gate-non-vacuity` tactic, one agent profile and two graph
  reasons also say "shrink-only allowlist". They describe a gate's own
  allowlist of grandfathered sites, which is closer to a deliberate monotonic
  restriction, and a directive is consumer governance. Not edited.
- Core ADR `2026-09-30-1` (Accepted) asks a transient allowlist for an exit
  date. The internal tactic keeps the exit date and only says what a passed
  date means. Dropping the date would need that ADR amended.
- Core fetches packs at a pin. Nothing changes in Core until the pin is
  bumped.
