# Research: RC9 nightly fixture reds

Research for this Mission is the code-grounding squad's work (four parallel investigations, 2026-12-15), summarised in the spec's grounding table. Key findings:

- Culprits: 167fcb57 (acceptance refusal, #8241), b220ca2d (shared CLI wrappers record acceptance before `consolidate`, #8241), a551fefb / 7c9c1ab6 (acceptance checked before the origin gate and the sparse-checkout preflight, stated as intended), 04a0e10d (absent `meta.json` defers to the placement refusal), b0fca0e2 (#8176, `MISSION_METADATA_UNRECORDED`; bisected: green at its parent, red at it).
- Production behaviour checked and intended: `executor.py` rematerializes the coordination surface before the acceptance check; `preflight_acceptance.acceptance_not_recorded_refusal` returns `None` on an absent `meta.json`.
- Fixes verified by the squad in throwaway worktrees / monkeypatched probes: all pytest reds pass with acceptance recorded before snapshots and the absent-meta guard; the map-requirements and analysis-report tests pass with a `meta.json` written.
- Not a production finding, noted only: the `record-analysis` refusal JSON has no `error_code` field.
- Related tickets: #8270, #8271, #8276, #8277, #8278 (nightly reds); #8241 / PR #8267; #8176 / PR #8188; precedent fixture repairs PR #8269, PR #8259; #4941 (guarded behaviour of the rejected-after-approval scenario).
