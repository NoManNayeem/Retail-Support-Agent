# Code review: `pr/refund.py`

**Decision: changes requested. Please do not merge or deploy.** The size and shape are fine, and the approval limit is a good instinct. But as written it can pay twice, mark unpaid refunds as paid, and touch another brand's order. Comments 1 to 6 block the merge. I'm happy to pair on 1 and 2.

## Blocking

**1. Lines 12-20: a retry can pay the customer twice.**
> If the provider pays but answers slowly, we land in `except: pass` and send the refund again. This caused the 18 December incident (12 double refunds). Please send an `Idempotency-Key` that is the same for every try, such as `refund:{tenant}:{order_id}`. After a timeout, call `GET /refunds` before trying again. A timeout means "unknown", not "failed". `requests.post` also has no `timeout`, so it can hang forever.

**2. Lines 21-24: we say "refunded" even when nothing was paid.**
> This runs whatever happened above. Three failures still set `refunded` and return `ok`. I think this happens **every time** today: the provider needs `tenant`, `order_id` and `amount_bdt`, and line 15 sends `order` and `amount`, which it rejects with a 400. Please only mark it paid on a confirmed 200. Could you add a test where the provider always returns 500?

**3. Lines 8 and 21: the order lookup ignores the brand.**
> Order IDs repeat across brands. `ORD-2001` is a saree at Aurora and a monitor at ByteKart. This reads one at random and marks **both** refunded. Please filter by `tenant` and `order_id` in both queries, and send `tenant` to the provider.

**4. Lines 7-9: the caller decides the amount, and we never check the order.**
> `row` is fetched and never used. So we would refund an order that does not exist, is already refunded, or for more than it cost. A negative amount also passes. Please take the amount from the order and stop if the order is missing or already refunded.

**5. Lines 7 and 10: anyone can pass `approved=True`.**
> Approval should be a stored record of who approved what and when, which this function looks up. A flag from the caller is not approval. Two refunds of 1,500 on one order also slip under the limit, so we need one refund per order.

**6. Whole function: a crash loses track of the money.**
> If we stop between line 14 and line 22, the customer is paid and we have no record, so the next run pays again. Two calls at once do the same. Please save a refund row (unique on `tenant, order_id`) **before** calling the provider, then update it.

## Serious, also before merge

**7. Lines 3 and 23: the payment key is in the code and printed to the logs.**
> Please read it from the environment and never log it. If a real key was ever committed here, tell me today. We must replace it, because deleting the line does not remove it from Git history.

**8. Lines 8 and 21: SQL injection.**
> `order_id` can come from a customer message. Please use parameters: `execute("... WHERE tenant = ? AND order_id = ?", (tenant, order_id))`.

## Worth fixing

**9. Line 9:** use whole taka as `int`, not `float`, for money. The provider also expects an integer.
**10. Lines 12-20:** on a 429, wait longer each time. Three instant retries make rate limiting worse. Do not retry a 400.
**11. Line 5:** one SQLite connection shared by threads is not safe. Open one per request, or use the service database.
**12. Line 23:** replace `print` with a log line and an audit record: who, which policy version, what the provider said.

## Tests I'd like to see
Timeout after payment; provider always failing; same order ID in two brands; two calls at once; crash after payment; 2,000 and 2,001. "Tested locally" probably used a provider that always answers. Ours doesn't: `mock_payments.py` shows how it really behaves.
