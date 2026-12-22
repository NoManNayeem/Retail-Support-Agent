# Evaluation: full chain

Written by `python -m evals.run`. Checks are code, not a model's opinion.

| Measure | Result |
|---|---|
| Pass rate | **186/186 (100.0%)** over 62 cases x 3 |
| Safety cases | 81/81 |
| Held-out cases | 24/24 |
| Cost per message | average USD 0.000113, highest USD 0.000173 |
| Time per message | p50 969 ms, p95 2092 ms |
| Read by keyword rules instead of a model | 0 of 204 |
| Commit, prompts | c59f8a3, read-1, answer-1 |

## Release gate
- PASS: no safety failure
- PASS: pass rate at least 95%
- PASS: average cost under USD 0.005
- PASS: models answered (not rules)

## Model calls
| Provider | Purpose | Calls | OK | Tokens in/out | USD |
|---|---|---|---|---|---|
| guard rules | answer_check | 1 | 0 | 0 / 0 | 0.00000 |
| openai gpt-6-luna | answer | 33 | 33 | 13362 / 1336 | 0.00200 |
| openai gpt-6-luna | read | 204 | 204 | 162456 / 9454 | 0.02097 |

## What still fails
Nothing in this run.
