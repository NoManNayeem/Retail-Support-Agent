# Team plan: two junior engineers, two weeks

**Goal:** status answers live for all three brands by the end of week 1. Refunds live for one brand, with every refund approved by a person, by the end of week 2.

**How I split it:** each engineer owns something they can finish and demo. I keep the parts where a mistake costs money or leaks data: refund payment, brand isolation and the approval rule. They learn those by reviewing my changes and writing tests against them.

| | Engineer A: messages and answers | Engineer B: data and operations | Me |
|---|---|---|---|
| **Days 1-2** | Run everything locally, break it, fix one small bug | Same | Pair with each. Client: missing statuses, delivery dates, policy gaps |
| **Days 3-5** | Connect one real channel, with signed requests and retries | Daily order import in place of the CSV, with the same data report | Refund and isolation review. Go or no-go for status answers |
| **Days 6-8** | 100 real, anonymised messages as test cases, half in Bangla or Banglish | Daily match of our refunds against the provider statement | Approver training. Real payment provider in test mode |
| **Days 9-10** | Fix the worst three reading errors | Alerts to the support team's chat, and a one-page guide for each | Launch refunds for one brand. Practise a rollback with both |

## What we will not build
- **Fully automatic refunds.** Every real refund has a person until we have two clean weeks of matching.
- **Our own model, or a chatbot that chooses its own actions.** Fixed actions are easier to prove safe.
- **Exchanges, voice calls, marketing messages, a customer app.** Not the problem we were hired for.
- **Self-service setup for new brands.** Three brands do not need it.

## How I check their work
- **Small changes, one purpose, reviewed the same day.** I review for wrong money, wrong brand and "what if this runs twice?" first, and style last.
- **The pipeline decides, not me.** Tests and the evaluation must pass. One safety failure blocks the release for all of us.
- **A test that fails first.** Each fix starts with a test that shows the problem. I sometimes break the code on purpose to see whether their tests notice.
- **They explain it.** Fifteen minutes daily, and a Friday demo using real messages. If they cannot explain code an AI wrote, it does not merge.
- **Two people for money.** Changes to refunds or isolation need my approval, and one of theirs.

**If we fall behind,** we drop the second channel, then alerts to chat. We do not drop the refund matching or the tests. **Biggest risk:** the client cannot supply delivery dates. Then return requests stay with people, and I tell the client by day 3.
