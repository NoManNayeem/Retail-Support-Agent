# Crash drill

Written by `scripts/crash_drill.py`, against the unmodified `mock_payments.py`.

```
  0.1 s  10 refunds approved
  0.3 s  kill -9 number 1: {'paid': 8, 'sending': 2}
  4.5 s  service started again
  4.8 s  kill -9 number 2: {'paid': 9, 'sending': 1}
 12.8 s  service started again
 19.9 s  settled: {'paid': 10}
```

Our records: {'paid': 10}. The provider paid 10 orders.

- PASS: no order was refunded twice
- PASS: everything we call paid was paid
- PASS: everything that was paid is marked paid, or flagged for a person
- PASS: nothing is left unfinished
