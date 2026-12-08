# Tooling friction — rollback-never-overwrites-foreign-commit-01M9AFY1

> Seeded late (2026-12-08, at close) from in-session scratch notes; entries kept to what was recorded at the time.

- **[2026-12-08][implement] `implement` refused from the coordination worktree.** The workspace is not owned there; running `spec-kitty agent action implement` from the repository root checkout worked. Disposition: workaround (documented behaviour, minor).
- **[2026-12-08][review] `move-task --to approved` read a stale issue matrix.** Run from the repository root checkout it read the lane-a checkout's planning-time issue-matrix rows (`unknown`) instead of the coordination surface where `issue-verdict` wrote, and refused. Run from the coordination worktree it passed. Disposition: candidate upstream gap (to file).
- **[2026-12-08][review] Issue-matrix rows discovered late.** #5686 and #5931 were cited only in WP prompts, so the approval gate surfaced them at WP01 approval; recorded as not-applicable. Disposition: workaround.
- **[2026-12-08][implement] Spec-kitty bookkeeping commits are unsigned.** Status/merge commits the CLI makes are not signed, while the operator brief requires every commit signed; re-signing deferred to the PR branch compaction. Disposition: candidate gap.
- **[2026-12-08][implement] Nightly-only integration files are slow and load-sensitive.** Three default-mission consolidate tests errored under `-n 8` load and passed alone; a whole-file run hit a 900 s timeout. Disposition: re-run at PR time.
- **[2026-12-08][implement] Git-spawn ceiling red on the base (834 > 500).** Unrelated to this Mission; #8024 (merged) brings it to 497. Disposition: resolved by rebase onto origin/main.
