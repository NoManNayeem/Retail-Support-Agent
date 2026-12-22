# Growing to 200 brands and 1 million messages a day

One million a day is about 12 messages a second on average. I plan for 120 at peak. That is not much computing. The hard parts are keeping 200 brands apart, keeping each customer's messages in order, and never paying twice. **What works today stays: the model reads, code decides, and the database enforces one refund per order.** What changes is what sits around it.

![Architecture](architecture.svg)

## Data isolation
Brands are grouped into **cells** of about 20. Each cell has its own database, queue and workers. A fault or bad release touches 10% of brands, not all. Inside a cell, every row carries its brand, and Postgres row security refuses a query for the wrong brand even if our code forgets to ask. A brand with special legal or size needs gets its own cell, with no code change. The gateway takes the brand from the signed channel, never from the message. Each cell has its own encryption key and payment credentials.

## Queues and ordering
Today messages wait for each other in Postgres. At this size I would use a managed first-in-first-out queue (SQS FIFO), grouped by brand and customer: one customer's messages stay in order while others run in parallel. The queue can still deliver twice, so the unique event ID and stored reply remain the real protection. The webhook replies "received" at once, and the answer goes out through the channel.

**Refunds have their own workers.** A slow model must never hold a refund. That is half of what went wrong in the December incident. A message that fails five times goes to a person, not into a loop.

## Models and monthly cost
A small, cheap model does all reading and most answers. A stronger one is called only when the small one is unsure or its answer fails our checks. If the main company is down, traffic moves to a second, then a third, then to keyword rules that only look up orders and call a person. We must reserve capacity with the second in advance: falling back at 120 a second onto a small quota is a second outage.

| Monthly, 30 million messages | Estimate, USD |
|---|---|
| Small model, 862 tokens in and 53 out per message | 3,400 |
| Stronger model on 5% of messages (about USD 0.004 each) | 6,000 |
| Ten cells: database with a standby, workers, queue | 9,000 |
| Logs, monitoring, backups, network | 3,000 |
| **Total** | **21,400, about USD 0.0007 per message** |

The model line uses token counts measured in our evaluation. The rest are my planning estimates and need a quote. Channel fees (such as WhatsApp) are extra and may exceed all of this.

## Monitoring
Each brand has targets, and an alert goes to a named person:
- **Safety:** any refund mismatch with the provider's daily statement; any reply naming an order the customer does not own. Either one pauses that brand automatically.
- **Service:** age of the oldest waiting message, slowest 5% of replies, share answered by fallback models or rules.
- **Quality:** people grade 1% of conversations each week, more for Bangla and Banglish. Handover rate and repeat contact show problems before complaints do.
- **Cost:** per message and per brand, with a daily cap. A brand over its cap drops to rules and people, not to an unlimited bill.

## Release and rollback
Code, prompts, model names and policies are all versioned. A release must pass the evaluation, then goes to one test cell, then one real cell for an hour, then the rest. If safety or error alerts fire, that cell returns to the previous version by itself. Database changes only add things, so the old version always still runs. Prompts and models roll back separately from code, in seconds. **A rollback never undoes a refund:** the ledger is only ever added to.

## The two choices I am least sure about
1. **Shared cells instead of one database per brand.** 200 databases would be the strongest separation and an easy promise to a client who has already had a leak. But 200 upgrades and backups need a bigger team. I would change my mind if a few brands asked for it in contracts, or if one brand's load kept hurting its neighbours.
2. **Trusting one small model to read Bangla and Banglish.** It does well on our tests, but we wrote them, and real customers will spell and mix languages in ways we did not think of. I would test it on 1,000 real, anonymised messages per brand before growing. If it missed more than about 3%, I would send Banglish to a stronger model or train our own reader, which changes the cost table.
