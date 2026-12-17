---
title: How to enable the internal charter and skills (retired)
description: 'Retired: Spec Kitty core no longer pins or loads the internal org pack, so it can no longer be enabled from this repository; this page remains so that old links resolve.'
doc_status: deprecated
kind: How-To
updated: '2026-12-17T00:00:00Z'
audience:
- profile: internal/maintainer
  guidance_text: Written for the Maintainer reader.
related:
- development/how-to/sync-packs
- adr/3.x/2026-08-16-3-spec-kitty-internal-is-a-public-org-pack-not-force-shipped
---
# How to enable the internal charter and skills (retired)

Spec Kitty core no longer pins or loads the `internal` org pack (operator decision
2026-12-17). This repository holds no `packs/internal.source.yaml`, `make sync-packs` does
not fetch the pack, and `.kittify/config.yaml` registers no org pack, so the steps this page
described no longer apply. Its in-house governance, including the `kitty-*` maintainer
skills, is no longer put in force for agents working in this repository.

The pack's source stays in `spec-kitty-open-packs`: see its
[`packs/internal/README.md`](https://github.com/spec-kitty/spec-kitty-open-packs/blob/main/packs/internal/README.md).
To fetch the built-in pack, see [How to sync and bump the built-in pack](sync-packs.md).
