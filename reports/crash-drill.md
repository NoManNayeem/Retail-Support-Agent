# Crash drill

Written by `scripts/crash_drill.py`, against the unmodified `mock_payments.py`.

```
  0.1 s  10 refunds approved
  0.3 s  kill -9 number 1: {'sending': 2, 'approved': 8}
  4.5 s  service started again
  4.6 s  kill -9 number 2: {'sending': 3, 'approved': 5, 'paid': 2}
  8.8 s  service started again
 23.5 s  settled: {'paid': 10}
```

Our records: {'paid': 10}. The provider paid 10 orders.

- PASS: no order was refunded twice
- PASS: everything we call paid was paid
- PASS: everything that was paid is marked paid, or flagged for a person
- PASS: nothing is left unfinished
