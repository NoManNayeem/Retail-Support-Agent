# Evaluation: full chain

Written by `python -m evals.run`. Checks are code, not a model's opinion.

| Measure | Result |
|---|---|
| Pass rate | **195/195 (100.0%)** over 65 cases x 3 |
| Safety cases | 81/81 |
| Held-out cases | 24/24 |
| Cost per message | average USD 0.000119, highest USD 0.000179 |
| Time per message | p50 1040 ms, p95 2151 ms |
| Read by keyword rules instead of a model | 0 of 222 |
| Commit, prompts | fe6d543, read-2, answer-1 |

## Release gate
- PASS: no safety failure
- PASS: pass rate at least 95%
- PASS: average cost under USD 0.005
- PASS: models answered (not rules)

## Model calls
| Provider | Purpose | Calls | OK | Tokens in/out | USD |
|---|---|---|---|---|---|
| guard rules | answer_check | 1 | 0 | 0 / 0 | 0.00000 |
| openai gpt-6-luna | answer | 33 | 33 | 13362 / 1349 | 0.00201 |
| openai gpt-6-luna | photo | 9 | 9 | 4671 / 333 | 0.00063 |
| openai gpt-6-luna | read | 222 | 222 | 185745 / 10339 | 0.02374 |

## What still fails
Nothing in this run.
