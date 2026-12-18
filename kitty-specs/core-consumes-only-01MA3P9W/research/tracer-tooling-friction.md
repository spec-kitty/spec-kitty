# Tracer: tooling-friction

Mission `core-consumes-only-01MA3P9W`. Seeded at planning (charter Standing Order 3); appended during implementation; assessed at close.

## Entries

- 2026-12-18: seeded after the pre-implement squads.
- 2026-12-18 (WP01 review): the bulk-edit diff-compliance gate measures a lane against the WP's base, not against the Mission branch the lane merged on reclaim, so a planning-artifact fix made after the base (here `occurrence_map.yaml`) shows as WP work and hits the map's own `kitty-specs/** : do_not_change` exception. Worked around with a first-match exception for this Mission's map. Also: the map's `serialized_keys` category matched by file extension and blocked the cut's own YAML/TOML build files; and appending exceptions at file end silently placed them under `moves:` (my error; the gate then refused the parse). Candidate rc9 instrument issue: gate base should exclude merged Mission-branch planning commits.
- 2026-12-18 (WP01 approval): move-task --to approved refuses until every #NNN in the Mission's documents (including research notes and PR/other-repo references) has an issue-matrix verdict, and reports them one batch at a time. Pre-fill all of them before the first approval.
