# packs/

The built-in pack for Spec Kitty doctrine. Its content is authored in the
`spec-kitty-open-packs` repository; this directory holds its pin and the fetched tree.
Core no longer pins or loads the maintainer-only `internal` pack.

| Path | Tracked in core | Ships in the wheel |
|------|-----------------|--------------------|
| `built-in.source.yaml` | yes (pin lockfile) | n/a |
| `built-in/` | no (fetched) | yes, for every consumer |

Do not edit `built-in/`: `make sync-packs` regenerates it from the pin.

To change pack content, author it upstream in `spec-kitty-open-packs`, then bump the pin:

```bash
spec-kitty charter pack vendor --pack built-in --ref <sha>
make sync-packs
```

See [`docs/development/how-to/sync-packs.md`](../docs/development/how-to/sync-packs.md) and
ADR `2026-08-16-2` (Amendment 2026-10-19). The packaging invariant of ADR `2026-08-16-3` is
unchanged.
