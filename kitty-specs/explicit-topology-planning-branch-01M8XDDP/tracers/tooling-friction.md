# Tooling friction

- 2026-12-04: `spec-commit` refused `decisions/index.json.lock` when the decisions directory was passed file-by-file; the runtime lock is not excluded by the file enumeration a caller naturally does (`find decisions -type f`). Worked around with `! -name "*.lock"`.
- 2026-12-04: `spec-commit` takes no directory arguments, so the decisions ledger must be enumerated by hand.
