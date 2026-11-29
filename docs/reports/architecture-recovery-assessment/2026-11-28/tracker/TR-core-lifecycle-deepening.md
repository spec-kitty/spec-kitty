---
doc_status: draft
updated: '2026-11-28'
---

# TR-core-lifecycle: deepening pass

File: `TR-core-lifecycle-deepening.csv` (113 rows). The first triager's files are untouched.

## 1. Reading and changes

I read 113 further bodies (first 2,500 characters for P1 issues and epics, 1,500 for the rest): all 21 `priority:P1` issues (including #5099, #5456, #5327, #5764, #5471), all epics, and every row with a relation other than "independent and still valid". With the 13 read before, 126 of 148 bodies are now read.

**16 rows changed, 97 confirmed.** Direction:

| Change | n | Issues |
|---|---|---|
| Less hold: not superseded by what the first row named | 4 | #4885, #5134 (asset staging, not the run cursor), #5112, #7730 |
| More hold or supersession | 2 | #5014 (repair audit root: T14), #5855 (not a duplicate of #5853) |
| Conflict softened | 3 | #6529, #6530, #6531 (mapping rules of the T12b layer, or a decision on D39) |
| New conflict | 1 | #5210 (builds the action-packet compiler in the Python charter) |
| Reclassified to defect the plan remediates | 2 | #3550, #5817 |
| Away from a plan step or defect | 3 | #2720, #5238 (a duplicate glossary store, not unclear), #5319 (first retitle was wrong) |
| Plan ids only | 1 | #6518 (adds D42) |

## 2. Matter most for the plan after reading

1. #6518 and its children (T12b, D39, D42).
2. #5456, #7587, #3932, #5797 (T10a, TA-9: board versus run cursor).
3. #5327, #5764, #7821, #7730 (status histories diverge: D1, R25).
4. #5735, #7563, #7310 (T5c; one read door).
5. #5838 (D43).

## 3. Evidence the assessment did not have

- #6518: operator ruling 2026-10-20: the activation switch is a 4.0 deliverable and "a delay of 4.0 GA is preferred over shipping a half-finished activation surface". **Contradicts** the plan's reading that T12c follows general availability (section 2.2, D42). Core keeps four activation homes; the service is authoritative only after the remote cutover (informs D39).
- #5838: the per-pull-request corpus job reached its 10-minute cap at 877 tests. **Weakens** the assumption that T18's 20 to 60 serial minutes fit a tier (D43).
- #5528: the Read API ADR moves readers "to the Lamport reducer" and the Java service "ports the same Lamport reduction"; #6609 records that the CLI folds by wall clock. **Weakens** the premise that the two folds agree; P13 and EG-12 must name the fold the read service ports.
- #5532: operator decision 2026-10-03: the CLI read path stays native Python; the Java service is a later swap. **Confirms** TA-10.
- #5456: "next already plans from the copy of the template frozen when the run started", yet it blocks on a template edit, also a teammate's typo fix by `git pull`. **Confirms** T10a and TA-9: a frozen copy exists; the lock must make edits harmless.
- #5327: Mission d05 on rc5: primary holds 23 status events, 21 absent from the coordination ref (60) and lane (62); no recovery command. **Confirms** R25 and GP-22 with first-hand data.
- #7730: a fresh clone or cloud agent session without the local Mission branch refuses status writes (`DESTINATION_REF_NOT_FOUND`). **Confirms** D1 and P11c/P17 matter.
- #7732: `implementer_identities` scans events in append order, the reducer by wall clock. **Weakens** T19b unless the verdict uses the reducer's order.
- #7310: about 53 legacy status read sites remain, against the 12 T1b counts. **Weakens** the sizing of T1b and T2.
- #5099: concurrent agents in one working tree overwrite each other (8 Missions). T9 must keep one writer per checkout.
- #7587: a never-rewind gate applies to software-dev only and answers from the board, not the run. **Confirms** a hardcoded type conditional (T4b) and two authorities (T10a).
- #6411: pin to 11.x already delivered. T6b is a new major (EG-8) and needs its own umbrella.

## 4. Still unread

22 rows: the "independent and still valid" rows that carry no P1 or epic label and were not opened before (title, labels and milestone only). No linked pull request or comment thread was read, so a changed body since 2026-11-28 or a later decision in comments is not seen. I did not read past 2,500 characters of the long P1 bodies.
