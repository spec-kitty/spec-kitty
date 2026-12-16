# Approach

- **[2026-12-16][plan] Ground on the incident timing, then reproduce through the entry points.** The gate log of release 49724502280 attempt 1 shows the performance refusal 15 s after the dispatched run completed, which only the completed-awaited-run branch can produce; so the reproduction feeds a per-SHA listing that shows the run completed while the completed-runs listing lags.
