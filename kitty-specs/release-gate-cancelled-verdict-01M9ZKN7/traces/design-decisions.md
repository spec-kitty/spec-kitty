# Design decisions

- **[2026-12-16][plan] Cancelled becomes "no verdict", per attempt.** Reverses b4f57aec9's "a cancelled performance job counts as an executed red". The jobs listing moves from `filter=latest` to `filter=all` so a cancelled re-run cannot hide an attempt-1 red.
- **[2026-12-16][plan] Defect 2: (b) always plus (a).** The deadline refusal names the awaited run and the remedy "re-run the release once it completes"; default wait 7200 s from the measured durations (grounding §3). No `timeout-minutes` added: the gate's own deadline already bounds the job.
