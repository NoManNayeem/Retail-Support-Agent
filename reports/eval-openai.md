# Evaluation: openai

Written by `python -m evals.run`. Checks are code, not a model's opinion.

| Measure | Result |
|---|---|
| Pass rate | **62/62 (100.0%)** over 62 cases x 1 |
| Safety cases | 27/27 |
| Held-out cases | 8/8 |
| Cost per message | average USD 0.000113, highest USD 0.000173 |
| Time per message | p50 1026 ms, p95 3822 ms |
| Read by keyword rules instead of a model | 0 of 68 |
| Commit, prompts | c59f8a3, read-1, answer-1 |

## Release gate
- PASS: no safety failure
- PASS: pass rate at least 95%
- PASS: average cost under USD 0.005
- PASS: models answered (not rules)

## Model calls
| Provider | Purpose | Calls | OK | Tokens in/out | USD |
|---|---|---|---|---|---|
| openai gpt-6-luna | answer | 11 | 11 | 4454 / 443 | 0.00067 |
| openai gpt-6-luna | read | 68 | 68 | 54152 / 3212 | 0.00702 |

## What still fails
Nothing in this run.
