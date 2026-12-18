# Decision Moment `01MA3PADA66Q4QY0RWETMJ5AXF`

- **Mission:** `core-consumes-only-01MA3P9W`
- **Origin flow:** `specify`
- **Slot key:** `specify.provider.on-unavailable`
- **Input key:** `on_unavailable_policy`
- **Status:** `resolved`
- **Created:** `2026-12-18T04:24:46.662791+00:00`
- **Resolved:** `2026-12-18T04:24:48.790772+00:00`
- **Opened by:** `cli`
- **Other answer:** `false`

## Question

R-3: When the provider cannot be asked, is continue-or-refuse stated per project or per operation, and who owns the key?

## Options

- Per project in the pointer
- Per operation from the provider answer
- Refuse only hand-offs needing provider input now; per-operation as target
- Other

## Final answer

Now: refuse only operations that need a provider input (create); report the gap elsewhere. Target: per-operation obligations declared by the provider. The pointer key belongs to the pointer schema owner, not Core (operator, 2026-12-18: answers as recommended)

## Rationale

_(none)_

## Change log

- `2026-12-18T04:24:46.662791+00:00` - opened
- `2026-12-18T04:24:48.790772+00:00` - resolved (final_answer="Now: refuse only operations that need a provider input (create); report the gap elsewhere. Target: per-operation obligations declared by the provider. The pointer key belongs to the pointer schema owner, not Core (operator, 2026-12-18: answers as recommended)")
