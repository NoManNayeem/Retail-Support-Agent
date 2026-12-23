# Crash drill: service and provider both killed

Written by `scripts/crash_drill.py`, against the unmodified `mock_payments.py`.

```
  0.1 s  10 refunds approved
  0.3 s  kill -9 number 1: {'paid': 1, 'sending': 1, 'approved': 8}
  0.5 s  provider restarted: it had 2 refunds and now remembers none
  4.7 s  service started again
  4.9 s  kill -9 number 2: {'paid': 1, 'sending': 2, 'approved': 7}
  9.1 s  service started again
 29.3 s  settled: {'paid': 9, 'needs_human': 1}
```

Our records: {'paid': 9, 'needs_human': 1}. The provider paid 10 orders.

- PASS: no order was refunded twice
- PASS: everything we call paid was paid
- PASS: everything that was paid is marked paid, or flagged for a person
- PASS: nothing is left unfinished
