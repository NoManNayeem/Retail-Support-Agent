# Load test: local

50 different messages, each sent twice at the same moment (100 requests), while two approvers each double-click the same refunds.

| Measure | Result |
|---|---|
| Requests | 100 in 3.0 s |
| Status codes | {'200': 100} |
| Time per request | p50 1196 ms, p95 1809 ms, slowest 3036 ms |
| Read by | {'gpt-6-luna': 100} |
| Approval clicks | 20 on 5 refunds: {200: 5, 409: 15} |
| Refunds needing a check afterwards | 0 |

## Checks
- PASS: every request answered 200
- PASS: each message acted on exactly once
- PASS: both copies got the same reply
- PASS: each refund approved exactly once
