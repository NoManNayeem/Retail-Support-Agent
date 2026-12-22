# Crash drill: service and provider both killed

Written by `scripts/crash_drill.py`, against the unmodified `mock_payments.py`.

```
  0.1 s  10 refunds approved
  0.2 s  kill -9 number 1: {'approved': 8, 'paid': 1, 'sending': 1}
  0.4 s  provider restarted: it had 12 refunds and now remembers none
  4.6 s  service started again
  4.8 s  kill -9 number 2: {'paid': 6, 'sending': 3, 'approved': 1}
  9.0 s  service started again
 22.7 s  settled: {'paid': 9, 'needs_human': 1}
```

Our records: {'paid': 9, 'needs_human': 1}. The provider paid 10 orders.

- PASS: no order was refunded twice
- PASS: everything we call paid was paid
- PASS: everything that was paid is marked paid, or flagged for a person
- PASS: nothing is left unfinished
