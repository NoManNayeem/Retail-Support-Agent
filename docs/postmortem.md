# Postmortem: 12 orders refunded twice, 18 December 2026

**For Finance.** Between 02:02 and 02:28 (Dhaka), the old refund worker paid 12 of 60 orders twice. **BDT 16,510 was overpaid.** Yes, it can happen again until automatic refunds in the old system are paused.

| Cause | Orders (BDT overpaid) | Total |
|---|---|---|
| A. Paid again after a timeout | ORD-3004 (820), 3013 (1,600), 3022 (1,450), 3031 (1,900), 3040 (820), 3049 (820), 3058 (1,450) | 7 orders, 8,860 |
| B. Two workers handled the same message | ORD-3007 (1,900), 3020 (1,600), 3033 (1,900), 3046 (1,600), 3059 (650) | 5 orders, 7,650 |

The log proves the second payment in every case. For group A the first payment is inferred: the log shows only a timeout, and the provider told us it completes slow requests. Finance should confirm those seven on the provider statement before recovering money.

## What happened
**A. The worker stopped listening too early.** It waited 5 seconds. The provider answers slow requests after about 8 seconds, and by then has paid. The worker read silence as failure and sent the refund again one second later.

**B. The model was slower than the queue's patience.** A message left unfinished for 30 seconds is handed to another worker. Five times the model took 41 seconds, so a second worker picked up the message and paid. The first worker then woke up and paid too.

## Root causes
1. **Refund requests carried no unique key**, so the provider could not tell a repeat from a new refund. This is common to all 12.
2. **There was no record of "refund started" to check before paying**, and no rule in the database allowing one refund per order.
3. A timeout was treated as "not paid" instead of "unknown".
4. The slow model call ran while the queue message was held, with a 30-second limit and no extension.
5. A worker that had lost its message could still pay.
6. **Nobody was watching.** Finance found this from complaints. Every refund was under BDT 2,000, so no person saw one either.

Fixing only the timeout would have left five of the 12.

## Immediate fix (today)
- Pause automatic refunds in the old worker. Pay by hand from a list.
- Match every refund since launch against the provider statement, not only this night.
- Finance and support agree whether and how to recover the money. Customers did nothing wrong.

## The change that stops it
In the new service, **the database allows one refund per order**, and each carries a fixed key. "About to pay" is saved before the request. After any unclear answer the service asks the provider what happened; if it cannot be sure, it stops and a person decides. The model never runs while a refund is held. Tests kill the service mid-refund and replay both failures above. An alert fires for any refund that is unclear, or unpaid after 10 minutes.

| Follow-up | Owner | When |
|---|---|---|
| Pause old worker, confirm the 12 on the statement | On-site engineer, Finance | Today |
| Move refunds to the new service | On-site engineer | Before automatic refunds restart |
| Daily automatic match of our refunds against the provider | Junior engineer B | Week 2 |
