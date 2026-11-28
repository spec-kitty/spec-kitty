# Research: Architecture recovery assessment, extension

The research is held in `docs/reports/architecture-recovery-assessment/2026-11-28/`. This file is its index.

## Findings

| Question from the specification | Where it is answered |
|---|---|
| How does the suite reach the code, and how is it coupled? | `tests/TA-anatomy.md`, `TA-families.csv` |
| What happens to the suite under the proposed simplifications? | `tests/TB-impact-workspaces-landing.md`, `tests/TC-impact-lifecycle-types-charter-upgrade.md`, with experiments in disposable clones |
| Which architectural gates protect invariants and which pin the present structure? | `tests/TD-architectural-gates.md`, `TD-gates.csv` |
| Which interfaces perform the same operation with different guarantees? | `surfaces/control-surfaces.md`, `operations-matrix.csv`, `interfaces.csv` |
| Where does operational state live today, and can it be rebuilt from the ledger? | `state/E1-state-inventory.md`, `E1-state-fields.csv`, `E1-event-vocabulary.csv` |
| What is the event-sourced target, and how does the Mission ref relate to the ledger? | `state/E2-event-sourced-design.md` |
| Do these inputs survive a check against the code and the tests? | `challenge/extension-challenge.md`, `extension-checks.csv` |

## Method

Four assessors on the test suite (two with experiments in disposable clones), one on control surfaces, two on event-sourced state, one challenger who re-read seeded samples and re-ran three experiments. Rulings R21 to R27 in `00-mandate-and-rulings.md` bind the work.

## Sources

Core at head with its test suite; the events repository's contracts and decision records; the first edition of this assessment.
