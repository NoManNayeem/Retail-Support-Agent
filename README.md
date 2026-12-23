# Retail support agent

Answers order messages in Bangla, English and Banglish for three brands, and handles cancellations, address changes, refunds and handover to a person. **The model reads the message. Code decides what happens. The database makes the dangerous mistakes impossible.**

**Live URL:** added at deployment. Staff sign-in details are in the submission email.

## Run it (about 5 minutes)
You need Docker.
```bash
cp .env.example .env          # add OPENAI_API_KEY; GROQ_API_KEY and ANTHROPIC_API_KEY are the fallbacks
docker compose up --build --wait
./scripts/send_samples.sh     # sends all 12 lines of events.jsonl and prints the replies
```
Open http://localhost:8000 and sign in as `ops` / `ops-local`. **Try it** is a customer chat, **Refunds** is the approval page. With no keys it still runs, in its safe "no model" mode.

```bash
curl -X POST localhost:8000/webhook -d '{"event_id":"r1","tenant":"greenleaf","from":"+8801711000001","seq":1,"sent_at":"2026-12-21T10:12:00+06:00","text":"আমার মধুর অর্ডারটা কবে আসবে?"}'
```

## Where to look
| Asked for | Where |
|---|---|
| Order cleaning and what we could not decide | [report](reports/data-quality.md), [code](ingest/clean.py) |
| Policy decisions | [app/policy.py](app/policy.py) |
| Message order, duplicates, actions | [app/process.py](app/process.py) |
| Refunds that never pay twice | [app/refunds.py](app/refunds.py) |
| Isolation between brands and customers | [migrations/001_init.sql](migrations/001_init.sql), [app/db.py](app/db.py) |
| Models, fallbacks, answer checks | [app/llm/chain.py](app/llm/chain.py) |
| Evaluation (65 cases, 3 runs each), red team, photo and voice checks, load test, crash drill | [evals](evals), [load](load/run.py), [crash drill](scripts/crash_drill.py), results in [reports](reports) |
| Video and screenshots | [media](media/README.md) |
| Infrastructure, CI, rollback | [render.yaml](render.yaml), [infra](infra/main.tf), [.github/workflows](.github/workflows) |
| Written parts | [architecture](docs/architecture.md), [code review](docs/code-review.md), [team plan](docs/team-plan.md), [client message](docs/client-message.md), [postmortem](docs/postmortem.md), [AI safety](docs/governance.md) |

## How a refund stays single
1. One refund per order, enforced by a database constraint. The amount comes from the order.
2. Above BDT 2,000 the database refuses to release money without a named approver. So do small refunds that add up past 2,000 in a day.
3. "About to pay" is saved **before** the provider is called, with one fixed key per order.
4. After a timeout or crash we ask the provider what happened. If it lists the refund, we mark it paid. If not, we retry only when it can still show a refund older than our attempt.
5. That last check exists because the provider keeps its records in memory: after a restart it would accept the same key and pay again. When it cannot prove its memory, we stop and a person decides.

## Test it
```bash
uv sync
docker compose up -d --wait db
./scripts/test.sh                     # all suites in parallel, about 10 seconds; includes kill -9 mid-refund
uv run python -m evals.run            # needs a model key
uv run python -m evals.redteam        # new attacks each time
uv run python -m evals.media          # damage photos and Bangla voice notes, on the real models
uv run python scripts/crash_drill.py  # ten refunds, the service killed twice while it pays them
uv run python -m load.run --user ops:ops-local --user rina:rina-local
```
**Kill it yourself:** approve a refund, run `docker compose kill app`, then `docker compose up -d`. The Refunds page shows it paid, or waiting for a person with the reason.

## Decisions you may question
- **A damaged saree gets a request for a photo, not a refund.** Aurora's policy requires one.
- **Many returns go to a person.** The export has no delivery dates, so the return period cannot be proven.
- **When a policy is silent, a person decides.** Aurora has no cancellation rule. GreenLeaf covers only cash on delivery.
- **If messages arrive out of order,** we wait 3 seconds for the missing one. If it comes later, it cannot undo a newer request.
- **`event_id` identifies a message, not `seq`.** The samples contain two different messages with the same customer and `seq`.
- **Policy is judged by when the customer sent the message,** not when we read it.

## Known limits
- **The demo webhook accepts unsigned messages** so you can post the samples. Anyone could pose as a phone number, and the data is invented. Set `WEBHOOK_SECRET` to require a signature.
- Free hosting has a tenth of a CPU and can pause. A monitor keeps it awake.
- Follow-up messages (such as "your refund was sent") are stored and shown in the demo chat. No real channel is connected.
- If a provider restarted in the milliseconds between our check and our payment, the check could not see it. The fixed key covers every other case.
- Old photos and messages are not deleted automatically yet.
- What the evaluation still gets wrong is listed in its report.

## Questions for the client
1. What are the real statuses of the 26 orders with none? They are in the data report.
2. Was ORD-1005 (Aurora, BDT -13,600) a sale or a reversal? What is the date of ORD-1010 (ByteKart, "31/11/2026")?
3. Can the export include delivery dates and addresses?
4. What are Aurora's rules for cancelling and changing an address, and GreenLeaf's for orders already paid?
5. How are cash-on-delivery customers refunded?

## AI tools
Built with Claude Code (Claude Opus 5.6), which wrote most of the code, tests and first drafts under my direction. Where it was wrong, and how we found out:
- **Its database rule for refunds over 2,000 did nothing.** With no approver recorded, SQL treats the check as "unknown" and lets it pass. A test that tried to break the rule caught it.
- **Its answer check accepted "15 days"** because 15 appeared in a policy's date, and accepted the replaced 7-day rule because of "5-7 working days". It now compares time limits, not loose numbers.
- **Two of its tests could not fail.** We broke the code on purpose in six places, and two breaks went unnoticed.
- **"Don't cancel" also threw away an earlier address change,** and messages cut off by a crash were never answered. Both were found in review.
- **A customer who sent a photo with "Ei je chobi" ("here is the photo") was told about privacy.** The prompt read it as asking for personal data. Recording the demo showed it; the prompt is fixed and three cases now cover it.
- **Its progress line showed a tick on "Confirmed" for a payment nobody could confirm.** Also seen while recording, and fixed.
- **Its health check said "ok" with an empty database,** which would have let a broken release go live.
