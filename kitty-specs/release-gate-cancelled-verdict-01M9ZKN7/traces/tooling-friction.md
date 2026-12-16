# Tooling friction

- **[2026-12-16][plan] Shallow clone hides the history the brief cites.** The cloud checkout is shallow, so `git log` could not resolve a6dafe7 and friends until `git fetch --shallow-since`. Workaround; not a Spec Kitty gap.
- **[2026-12-16][implement] `implement` refused before an analysis report.** `analysis_report_required` stopped the first `implement`; the analyze step and `record-analysis` cleared it. Working as designed; noted because the brief's loop (specify → plan → tasks → implement) does not name analyze.
- **[2026-12-16][implement] US spelling vs the GitHub API value.** The spelling gate requires "canceled" in prose while the Actions API conclusion is `cancelled`; prose uses the US form, the value stays in backticks. Not a gap.
