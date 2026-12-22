# AI safety and governance

**Principle:** the model may read and phrase. It may not identify customers, choose brands, set amounts, approve, or act. If an attacker fully controlled the model, they could make it misunderstand *their own* message. They still could not see another customer's order or release money.

## Risks and controls
Based on the OWASP 2026 lists for LLM applications (LLM) and agents (ASI).

| Risk | What stops it here | How we know |
|---|---|---|
| Prompt injection, goal hijack (LLM01, ASI01) | The model returns a fixed form. Brand and phone come from the channel. | Attack cases; red team |
| Data leaks (LLM02, ASI03) | Lookups need brand and phone. Database row security repeats the check. Phone numbers are masked before any model call. | A test runs a query with no filter; every evaluation reply is scanned |
| Too much power, tool misuse (LLM03, ASI02) | Five fixed actions, each checked by policy code. Database rule: no refund over BDT 2,000 without a named person. | Boundary tests at 2,000 and 2,001; a direct database attempt |
| Supply chain (LLM04, ASI04) | Locked package versions, few packages, no agent framework or plug-ins. | Lock file in CI |
| Poisoned data or memory (LLM05, ASI06) | Only admins publish policies. The model sees at most three earlier messages, all from the same customer. | Fake-policy attack case |
| Runaway cost (LLM06) | Limits per customer, per message and per brand per day. | Dashboard and alert |
| Wrong answers (LLM07) | Answers use only the brand's policy. Numbers, time limits, warranty lengths and claims of action are checked by code. | Answer-check tests |
| Hidden instructions exposed (LLM08) | Nothing secret is in the prompt. | Prompt-leak cases |
| Unsafe output (LLM10) | Pages escape all text; replies with links are blocked. | Browser security policy |
| One failure spreading (ASI08) | Time limits, skipping failing providers, three companies, then rules. | Outage tests |
| People trusting the AI too much (ASI09) | The approver sees the reasons and the photo. The photo check is labelled "advice only". | Approval page |

Not relevant yet: searchable document stores (LLM09), generated code (ASI05), agents talking to agents (ASI07).

## Who decides
| Decision | Who |
|---|---|
| Refund up to BDT 2,000, clearly within policy, photo confirmed if required | Rule, recorded |
| Any other refund | Named approver for that brand |
| Refund with an unclear payment result | Person, after checking the provider's records |
| Publishing a policy; switching off a brand or action | Admin |

## Records and change
Every reply and refund keeps its inputs, policy version, model, prompt version, decision maker and time. The service cannot edit or delete audit records. Models and prompts change only through a release that passes the evaluation. An admin can switch any action off for a brand without a release.

## Before real customers
- Signed webhooks on (off in the demo so reviewers can post samples).
- Company sign-in for staff in place of the demo passwords.
- Agreements with the three model companies on data use, and a check of Bangladesh's data rules by a lawyer.
- Agreed deletion dates. Suggested: photos after 90 days, messages after 12 months, refund records as long as Finance requires. **Automatic deletion is not built yet.**
- Tell customers they are talking to an assistant and how to reach a person.
