# Data Model: Rollback never overwrites a foreign commit

No schema change. The record (`ConsolidationState`, `.kittify/runtime/merge/<mission_id>/state.json`) keeps its fields; this Mission changes only who may write `post_mutation_refs`.

| Entity | Shape | Invariant after this Mission |
|--------|-------|------------------------------|
| Intent chain (`advance_intents[branch]`) | `[base, new1, new2, ...]`, persisted before each compare-and-swap | Unchanged writer. It is the only evidence that a run-movable tip is this run's own. |
| Post tip (`post_mutation_refs[branch]`) | SHA | Written by a phase recorder only when the branch moved in the phase, the phase entered at the expected tip, AND the chain proves the live tip (`chain[0] == expected`, `live in chain[1:]`). |
| Own move (`OwnMove`, in memory) | `before`, `after`, `undo` | Created for a pre-claim step only when that step's in-memory chain proves `after` from `before`. |

## Proof predicate

`proves(chain, expected, live) := chain is non-empty and chain[0] == expected and live in chain[1:]`

## State transitions of one run-movable branch at a phase exit

```mermaid
stateDiagram-v2
    [*] --> Unmoved: live == entry
    [*] --> Tainted: live != entry, entry != expected
    [*] --> Proven: live != entry, entry == expected, proves(chain)
    [*] --> Unproven: live != entry, entry == expected, not proves(chain)
    Proven --> Recorded: post tip := live
    Tainted --> NotRecorded
    Unproven --> NotRecorded: new (was Recorded before #8030)
    NotRecorded --> NOT_RESTORED: at any rollback door
```
