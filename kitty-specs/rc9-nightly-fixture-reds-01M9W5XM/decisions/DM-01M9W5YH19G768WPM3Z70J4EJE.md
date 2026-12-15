# Decision Moment `01M9W5YH19G768WPM3Z70J4EJE`

- **Mission:** `rc9-nightly-fixture-reds-01M9W5XM`
- **Origin flow:** `specify`
- **Slot key:** `specify.approach.fixtures`
- **Input key:** `fixture_approach`
- **Status:** `resolved`
- **Created:** `2026-12-15T06:23:59.017579+00:00`
- **Resolved:** `2026-12-15T06:24:01.936207+00:00`
- **Opened by:** `cli`
- **Other answer:** `false`

## Question

How should fixtures be repaired?

## Options

_(none)_

## Final answer

Prefer the shared helpers in tests/_meta_write_support.py (record_fixture_acceptance pattern from #8267); record acceptance before a test's pre-run snapshot; preserve each test's assertion meaning; no coverage-only tests; no gate or production changes (dispatcher brief).

## Rationale

_(none)_

## Change log

- `2026-12-15T06:23:59.017579+00:00` - opened
- `2026-12-15T06:24:01.936207+00:00` - resolved (final_answer="Prefer the shared helpers in tests/_meta_write_support.py (record_fixture_acceptance pattern from #8267); record acceptance before a test's pre-run snapshot; preserve each test's assertion meaning; no coverage-only tests; no gate or production changes (dispatcher brief).")
