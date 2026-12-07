# Repeat-run stability

The model is not deterministic, so a single evaluation run can hide intermittent failures.
`eval/stability.py` runs questions through the real pipeline (no server) several times and tallies
`answered` and the cited `doc_id#section` values.

Model: `gpt-6-luna`, embeddings: `text-embedding-3-small`, k = 8. Measured 7 December 2026.

## All 15 questions, 5 runs each (`python eval/stability.py 5 all`)

Every question gave the same `answered` value and the same cited sections in 5 of 5 runs:

| ids | answered | cited sections (every run) |
|---|---|---|
| 1–10 | true | the single expected section for each question |
| 11 | true | `04_business_travel_policy#4;05_expense_reimbursement_policy#3` |
| 12 | true | `07_learning_and_development_policy#4;01_annual_leave_policy#6` |
| 13–15 | false | none |

## Question 11, focused runs

| Run | Result |
|---|---|
| Task 5 manual check | correct, both policies cited |
| First full evaluation | **partial**: hotel limit right, but "the policy excerpt does not specify who approves the hotel claim"; cited only `04#4` although `05#3` was retrieved at rank 4 |
| Second full evaluation | correct |
| `python eval/stability.py 10 11` | 10/10 correct, both policies cited |
| 5-run sweep above | 5/5 correct |
| Final (frozen) evaluation | correct |

Overall: 1 failure in 18 runs of question 11. Likely cause: `04_business_travel_policy#6` says travel costs
*not* booked by the Travel Desk are claimed under the expense policy, which the model once read as meaning the
expense approval rules don't apply to hotels. No prompt change was made for it: at roughly 1 failure in 18,
telling a fix apart from chance would need far more runs than the deadline allowed.
