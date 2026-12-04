# Week 2: Student Enrollment and Concessions

Owner: Ashwin Varghese (2462318), Team AI-092. Rules: BR-02, BR-03, BR-12 (steps 1-3).

## Usage

```python
profile = concession_profile(registry, student_id, as_of_date)
fee = calculate_fee(profile, tuition, development, lab, activity, exam)
```

- `StudentConcessionProfile` carries `tuition_discount_pct` and `other_heads_discount_pct` (Contract 1 in module-ownership.md).
- `CalculatedFee` carries the breakdown. `plan_discount` and `annual_total` are left to the installment module.
- Percentages are Decimal whole numbers (10 means 10%). The shared contract says `*_rate`; this module uses `*_pct`. Team to confirm.

## Example: category, sibling, cap

Staff ward, third sibling, tuition Rs 100000, other heads Rs 20000:

1. Category: 50%
2. Sibling: +20% = 70%
3. Cap: 60%, so net tuition is Rs 40000 and other heads stay Rs 20000

## Assumptions needing mentor / team review

1. **EWS + sibling:** BR-03 allows stacking but also gives EWS a standalone 100%. EWS is treated as 100% tuition and 50% other heads, with no sibling addition and no cap.
2. **Seniority:** date of birth is used only if every enrolled sibling has one, otherwise admission date; ties go to student ID. `date_of_birth` is an added optional field.
3. **Merit:** applied automatically when the previous-year score is at least 90. Declaring MERIT without that score gives nothing.
4. **Multiple categories:** `categories` is a set (the shared contract lists a single `category`) so the highest can be selected.
5. **Rounding:** none is applied here. Team to agree the money rounding rule.
6. **Withdrawal date:** a student withdrawing on a due date is not counted for that installment.

## Current limitations

- No CSV loader: the sample student CSV has not been provided.
- Mid-year admission pro-ration (BR-08) is not implemented.
- Re-ranking works through `as_of_date`; the withdrawal event hook (`re_rank_group`, Contract 3) is not built. Records are immutable and the full flow is Week 3.
- File names follow the Week 2 plan (`students.py`, `concessions.py`), not the module names in module-ownership.md.

## Test evidence

`python -m pytest -q` from the repository root (Python 3.13):

```
..........................                                               [100%]
26 passed in 0.02s
```
