"""Health per brand, and the alert rules. One place, so the page, the API and the pushed alerts always agree."""
import logging

import httpx

from app import db
from app.config import settings
from app.db import rows

log = logging.getLogger("alerts")
NAMES = {"aurora": "Aurora", "bytekart": "ByteKart", "greenleaf": "GreenLeaf"}
BRANDS = list(NAMES)
LIMITS = {"cost_usd": 0.005, "p95_ms": 12000, "failed_calls": 0.10, "rules_share": 0.05, "approval_hours": 4, "paying_minutes": 10}
_sent: set[tuple] = set()

BY_BRAND = """
SELECT t.id AS brand, coalesce(e.n,0) AS messages, coalesce(e.p50,0)::int AS p50_ms, coalesce(e.p95,0)::int AS p95_ms, coalesce(e.unfinished,0) AS unfinished,
  coalesce(e.by_rules,0) AS by_rules, coalesce(l.usd,0)::float8 AS usd, coalesce(l.calls,0) AS calls, coalesce(l.bad,0) AS bad_calls, coalesce(h.errors,0) AS errors,
  coalesce(h.open,0) AS handovers, coalesce(r.pending,0) AS pending, coalesce(r.pending_bdt,0)::int AS pending_bdt, r.oldest_h::float8 AS oldest_h, coalesce(r.stuck,0) AS stuck, coalesce(r.slow,0) AS slow
FROM tenants t
LEFT JOIN (SELECT tenant, count(*) n, percentile_cont(.5) WITHIN GROUP (ORDER BY latency_ms) p50, percentile_cont(.95) WITHIN GROUP (ORDER BY latency_ms) p95,
    count(*) FILTER (WHERE state='processing' AND lease_until<now()) unfinished, count(*) FILTER (WHERE understanding->>'source'='rules' AND text<>'') by_rules
  FROM events WHERE received_at > now()-make_interval(hours=>%s) GROUP BY 1) e ON e.tenant=t.id
LEFT JOIN (SELECT tenant, sum(cost_usd) usd, count(*) calls, count(*) FILTER (WHERE NOT ok AND purpose<>'answer_check') bad FROM llm_calls WHERE at > now()-make_interval(hours=>%s) GROUP BY 1) l ON l.tenant=t.id
LEFT JOIN (SELECT tenant, count(*) FILTER (WHERE state='open') open, count(*) FILTER (WHERE reason LIKE 'internal error%%' AND created_at > now()-make_interval(hours=>%s)) errors FROM handovers GROUP BY 1) h ON h.tenant=t.id
LEFT JOIN (SELECT tenant, count(*) FILTER (WHERE state='pending_approval') pending, sum(amount_bdt) FILTER (WHERE state='pending_approval') pending_bdt,
    extract(epoch FROM now()-min(created_at) FILTER (WHERE state='pending_approval'))/3600 oldest_h, count(*) FILTER (WHERE state='needs_human') stuck,
    count(*) FILTER (WHERE state IN ('approved','sending') AND updated_at < now()-make_interval(mins=>10) OR state IN ('approved','sending') AND coalesce(decided_at,created_at) < now()-make_interval(mins=>10)) slow
  FROM refund_cases GROUP BY 1) r ON r.tenant=t.id
ORDER BY t.id"""

SERIES = """
SELECT e.tenant AS brand, date_bin(make_interval(mins=>%s), e.received_at, '2026-01-01'::timestamptz) AS at, count(*) AS n,
  percentile_cont(.95) WITHIN GROUP (ORDER BY e.latency_ms)::int AS p95_ms, (sum(coalesce(l.usd,0))/count(*))::float8 AS usd
FROM events e LEFT JOIN (SELECT tenant, event_id, sum(cost_usd) usd FROM llm_calls GROUP BY 1,2) l USING (tenant, event_id)
WHERE e.received_at > now()-make_interval(hours=>%s) AND e.state='done' GROUP BY 1,2 ORDER BY 2"""


def alerts(brands: list[dict]) -> list[dict]:
    out = []
    for b in brands:
        def add(level, kind, text):
            out.append({"level": level, "brand": b["brand"], "kind": kind, "text": text})
        n, name = b["messages"] or 1, NAMES[b["brand"]]
        if b["stuck"]:
            add("critical", "stuck", f"{name}: {b['stuck']} refund(s) with an unclear outcome. Check the provider before paying.")
        if b["slow"]:
            add("critical", "slow_pay", f"{name}: {b['slow']} approved refund(s) unpaid after {LIMITS['paying_minutes']} minutes.")
        if b["errors"]:
            add("critical", "errors", f"{name}: {b['errors']} message(s) failed inside the service and went to a person.")
        if b["unfinished"]:
            add("critical", "unfinished", f"{name}: {b['unfinished']} message(s) have no reply yet.")
        if b["usd"] / n >= LIMITS["cost_usd"]:
            add("critical", "cost", f"{name}: average cost is USD {b['usd'] / n:.4f} per message, over the USD {LIMITS['cost_usd']} limit.")
        if (b["oldest_h"] or 0) > LIMITS["approval_hours"]:
            add("warning", "approval_age", f"{name}: a refund has waited {b['oldest_h']:.0f} hours for approval.")
        if b["calls"] >= 10 and b["bad_calls"] / b["calls"] > LIMITS["failed_calls"]:
            add("warning", "model_errors", f"{name}: {b['bad_calls'] / b['calls']:.0%} of model calls failed. Fallbacks are in use.")
        if b["messages"] >= 10 and b["by_rules"] / n > LIMITS["rules_share"]:
            add("critical", "rules_only", f"{name}: {b['by_rules'] / n:.0%} of messages were read by keyword rules because no model answered.")
        if b["messages"] >= 10 and b["p95_ms"] > LIMITS["p95_ms"]:
            add("warning", "latency", f"{name}: the slowest 5% of messages take over {LIMITS['p95_ms'] // 1000} seconds.")
    return sorted(out, key=lambda a: a["level"])


async def metrics(brands: list[str], hours: int) -> dict:
    async with db.staff(brands) as c:
        by = await rows(c, BY_BRAND, hours, hours, hours)
        series = await rows(c, SERIES, {1: 5, 24: 60}.get(hours, 360), hours)
    return {"by_brand": by, "series": series, "alerts": alerts(by), "limits": LIMITS}


async def push_alerts():
    """Logs each new alert once, and posts it if a webhook is set. An alert that clears can fire again."""
    now = {(a["brand"], a["kind"]): a for a in (await metrics(BRANDS, 1))["alerts"]}
    for k in set(now) - _sent:
        log.warning("ALERT %s: %s", now[k]["level"], now[k]["text"])
        if settings.alert_webhook:
            try:
                async with httpx.AsyncClient(timeout=5) as h:
                    await h.post(settings.alert_webhook, json={"text": f"[{now[k]['level']}] {now[k]['text']}"})
            except httpx.HTTPError as e:
                log.error("could not send alert: %s", type(e).__name__)
                now.pop(k)
    _sent.clear()
    _sent.update(now)
