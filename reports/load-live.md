# Load test: live (free plan: a tenth of a CPU)

50 different messages, each sent twice at the same moment (100 requests), while two approvers each double-click the same refunds.

| Measure | Result |
|---|---|
| Requests | 100 in 14.8 s |
| Status codes | {'200': 100} |
| Time per request | p50 13601 ms, p95 14690 ms, slowest 14800 ms |
| Read by | {'gpt-6-luna': 100} |
| Approval clicks | 20 on 5 refunds: {200: 5, 409: 15} |
| Refunds needing a check afterwards | 0 |

## Checks
- PASS: every request answered 200
- PASS: each message acted on exactly once
- PASS: both copies got the same reply
- PASS: each refund approved exactly once
