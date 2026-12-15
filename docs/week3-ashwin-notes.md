# Week 3: Student, Concession and Validation Work

Owner: Ashwin Varghese (2462318), Team AI-092. Rules: BR-02, BR-03, BR-12 (steps 1-3). Edge cases: E01, E04.

Baseline before this branch: 71 passing tests on `main` (PR #4). After: see "Test evidence".

## What changed

| Task | Files | Summary |
| --- | --- | --- |
| 1. Enrollment validation | `src/validation.py`, `src/students.py`, `data/students_synthetic_demo.csv` | Strict row and CSV validation, all-or-nothing loader, adapter from the shared `models.Student` |
| 2. Concession calculation | `src/concessions.py` | Cap and per-head reduction fields, single percent-to-fraction conversion (`concession_result`) |
| 3. Effective-dated re-ranking | `src/students.py`, `src/concessions.py` | `registry.withdraw()`, `status_on()`, `concession_timeline()` |
| 4. Command validation, integration evidence | `src/validation.py`, `tests/test_concessions.py` | `validate_concession_command()`, end-to-end BR-12 test |

Existing APIs (`concession_profile`, `calculate_fee`, `StudentRegistry`) keep their signatures; new fields have defaults.

## Handoffs

- **Aveepsa:** use `concession_result(registry, student_id, due_date)` per installment, or `concession_timeline(registry, student_id, due_dates)`. Rates are Decimal fractions (0.60 = 60%). Annual 3% discount is applied only downstream.
- **Known gap (needs Aveepsa):** `integration.enrolled_schedule` assesses concessions on one date for the whole year, so a mid-year withdrawal does not yet change later installment amounts. It should call the timeline per installment.
- **Axilia:** `registry.withdraw(student_id, date)` records the event; `registry.status_on(student_id, date)` returns ACTIVE, WITHDRAWN or NOT_ENROLLED. The withdrawal module should call `withdraw()` (Contract 3).

## Decision log

| Decision | Reason | Test |
| --- | --- | --- |
| Withdrawal on a due date still counts for that installment; re-rank starts at the next one. | BR-02 says "from the next installment"; earlier charges stay as billed. Changes Week 2 note 6. | `test_withdrawal_on_a_due_date_...` |
| Eldest order: date of birth if every sibling has one, else admission date, then student_id. | Matches Week 1 clarification 4. Not confirmed by mentor. | `test_rank_ties_break_on_student_id` |
| EWS: 100% tuition + 50% other heads, outside the cap, sibling adds nothing. | BR-03 is ambiguous. Isolated in `_combine()`. **Mentor to confirm.** | `test_a07_...` |
| Merit applies automatically at score >= 90, never from a declared flag alone. | BR-03 eligibility rule. | `test_a05_merit_boundary` |
| Percent-to-fraction conversion only in `pct_to_rate`. | Prevents double conversion (0.006). | `test_rates_are_converted_...` |
| Loaders are all-or-nothing and report every bad row with its line number. | Task 1 "no partial mutation". | `test_val_rejected_file_returns_no_registry` |
| Withdrawal repeat with same date is a no-op; different date is an error. | Idempotent events. | `test_repeat_withdrawal_event_...` |

## Validation matrix

| Input | Rule | Result |
| --- | --- | --- |
| Duplicate student_id | unique | rejected, both line numbers named |
| Missing required field | required | rejected |
| Grade not in fee cards | known grade | rejected |
| Date not YYYY-MM-DD or not a real date | ISO date | rejected |
| Score outside 0-100, NaN, text | merit range | rejected |
| Unknown category or status | enum | rejected |
| Sibling group not in supplied set | known group | rejected (only when a set is supplied) |
| Withdrawal before admission | dates | rejected |
| Unknown student or date before admission in a command | enrolled | rejected, no state change |

## Limitations and blockers

- **No official student CSV.** Columns follow the proposed shared contract. Re-check the header and counts (60 students, 8 sibling groups) when the official file arrives. `data/students_synthetic_demo.csv` is synthetic.
- **Section is only checked as non-blank**; no list of valid sections exists.
- **Singleton sibling groups** are reported by `singleton_groups()` but not rejected, since a group can legitimately shrink.
- **Command parser:** the shared command-file syntax is not defined yet. `validate_concession_command` takes already-split fields and should be wired in once Axilia's parser exists.
- **Open mentor questions:** EWS with siblings; eldest ties.

## Test evidence

Command: `python -m pytest -q` from the repository root.
```
........................................................................ [ 57%]
.....................................................                    [100%]
125 passed in 0.16s
```
