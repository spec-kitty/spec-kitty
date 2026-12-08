# Design decisions — rollback-never-overwrites-foreign-commit-01M9AFY1

> Seeded late (2026-12-08, at close) from in-session notes.

- **[2026-12-08][plan] One proof predicate.** `rollback.intent_chain_proves(chain, base, live)`, shared by the phase recorder, `_effective_post` and the attestation step; no second authority.
- **[2026-12-08][plan] Proof judged at phase exit, taint kept (S1, S13).** The recorder requires both the FR-011 entry check and the intent chain proving the live tip against the record's expected tip at exit, so a nested recorder's proven tip keeps the outer chain provable.
- **[2026-12-08][plan] Heal is never an own move (S9).** Chosen over a plumbing (`commit-tree`) heal: `run_committing_op` refuses `--no-commit`, `revert --no-commit` leaves REVERT_HEAD and sweeps staged content, `commit-tree` drops signing and hooks. Consequence: a partial heal refuses; recover with `--abort --release-branch`.
- **[2026-12-08][implement] Recorder requires `expected_tips` with `entry_tips` (S7).** `ValueError` otherwise; an AST pin with an empty allowlist keeps every production call compliant.
- **[2026-12-08][implement] Attestation intents collected in memory, step-scoped.** Not persisted; a kill between attestations and claim refuses on resume (fail closed), recorded as a residual in ADR Amendment 2026-12-08.
- **[2026-12-08][implement] Fail closed over usability.** An intent-less move now reports NOT restored instead of being restored over; the in-span gate does not yet cover single_branch landings or planning-only Missions (residual).
