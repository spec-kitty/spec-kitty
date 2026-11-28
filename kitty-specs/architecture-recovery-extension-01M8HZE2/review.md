# Review: Architecture recovery assessment, extension

The review is held in `docs/reports/architecture-recovery-assessment/2026-11-28/challenge/extension-challenge.md` and `extension-checks.csv`. This file is its index. The plan is a proposal for the human architect; this review does not approve it.

## Summary

- Of 30 sampled tests classified as obsolete, removable or implementation-coupled, 27 classifications hold, 2 hold but hide a guarantee nobody had named, 1 is too harsh, none is wrong.
- Of 15 sampled tests classified as retain, 5 survive the proposed changes unchanged, 6 with an edit, 4 not at all. Every "stays" figure is an upper bound.
- Three experiments were re-run and gave the recorded counts.
- The event-sourced design does not yet leave one authority when work is merged on a forge or comes from a fork. Deliverable 13 carries this as open.
- A single transition operation breaks the one external client unless the identity model comes first.

## Decisions

No decision is taken here. `14-revisions.md` section 6 gives the status of every decision.

## Limits

The design objections were argued on paper, not built. The charter repository was not opened in the extension. Test and gate classifications outside the samples rest on names, docstrings and statistics.
