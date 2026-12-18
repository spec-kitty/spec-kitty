# Decision Moment `01MA3PAHHAT4H8Q4N50TCV6F53`

- **Mission:** `core-consumes-only-01MA3P9W`
- **Origin flow:** `specify`
- **Slot key:** `specify.migrations.retirement`
- **Input key:** `migration_retirement`
- **Status:** `resolved`
- **Created:** `2026-12-18T04:24:50.986098+00:00`
- **Resolved:** `2026-12-18T04:24:53.247813+00:00`
- **Opened by:** `cli`
- **Other answer:** `false`

## Question

R-4: How do shipped migrations that import charter retire?

## Options

- Import-free tombstone
- Version floor
- Both: tombstone for ledger-era, floor below the ledger
- Other

## Final answer

Both: an import-free tombstone (id, partition, recorded content_hash) for ledger-era migrations, and a version floor below the ledger (operator, 2026-12-18: answers as recommended)

## Rationale

_(none)_

## Change log

- `2026-12-18T04:24:50.986098+00:00` - opened
- `2026-12-18T04:24:53.247813+00:00` - resolved (final_answer="Both: an import-free tombstone (id, partition, recorded content_hash) for ledger-era migrations, and a version floor below the ledger (operator, 2026-12-18: answers as recommended)")
