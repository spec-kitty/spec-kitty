# Approach — rollback-never-overwrites-foreign-commit-01M9AFY1

> Seeded late (2026-12-08, at close) from in-session notes.

- **[2026-12-08][plan] One Mission for #8030 (a)+(b) plus the step windows.** Operator ruling on #8028; five WPs, serial lanes a→e: red-first fixtures, in-span gate, recorder proof, step windows, governance records.
- **[2026-12-08][plan] Adversarial squad at the plan point-cut.** Dispositions S1–S13 recorded in research.md; S9 (heal never folded) and S1 (proof against the exit-time expected tip) reshaped WP03/WP04.
- **[2026-12-08][implement] (b) needed no production rerouting.** #5931 already sent in-span movers through the intent path; WP02 became a non-vacuous `reference-transaction` gate rather than a code change.
- **[2026-12-08][implement] One nested-recorder test re-ordered (WP03).** The original order is now unprovable and fails closed; the only production nested recorder moves no ref, so it is a named residual, not a regression.
- **[2026-12-08][implement] Retarget-topology positive control skipped (WP04).** Subprocess cost; the `undo` flag it would exercise is unit-tested.
- **[2026-12-08][implement] Recovery guide left alone.** #8029 not landed (C-004); WP05 history notes that #8029 owns that wording.
