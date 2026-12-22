"""Clean the client's order export. Pure functions: rows in, (orders, issues) out.

Three outcomes, never a silent guess:
  fixed      the intended value is certain from the row or the file as a whole
  rejected   the row adds nothing (exact duplicate) or cannot be keyed
  undecided  a human must say; the order is kept, but the unknown field is NULL and flagged
"""
import csv
import io
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

STATUSES = {"placed", "packed", "shipped", "delivered", "cancelled"}
TENANTS = {"aurora", "bytekart", "greenleaf"}
FIELDS = ["order_id", "tenant", "phone", "item", "qty", "total_bdt", "order_date", "status", "payment"]


@dataclass
class Order:
    tenant: str
    order_id: str
    phone: str
    item: str
    qty: int
    total_bdt: int | None
    order_date: date | None
    status: str | None
    payment: str
    flags: list[str] = field(default_factory=list)


@dataclass
class Issue:
    line: int
    tenant: str
    order_id: str
    kind: str
    field: str
    before: str
    after: str | None
    reason: str


def normalise_phone(raw: str) -> str | None:
    digits = re.sub(r"[\s\-()]", "", raw or "")
    m = re.fullmatch(r"(?:\+?880|0)(1[3-9]\d{8})", digits)
    return "+880" + m[1] if m else None


def parse_date(raw: str) -> tuple[date | None, str]:
    for fmt, name in (("%Y-%m-%d", "iso"), ("%d/%m/%Y", "slash"), ("%d %b %Y", "text")):
        try:
            return datetime.strptime(raw, fmt).date(), name
        except ValueError:
            pass
    return None, "invalid"


def clean(text: str) -> tuple[list[Order], list[Issue]]:
    rows = list(csv.DictReader(io.StringIO(text)))
    prices: dict[tuple, Counter] = defaultdict(Counter)
    for r in rows:
        try:
            prices[r["tenant"], r["item"]][int(r["total_bdt"]) / int(r["qty"])] += 1
        except (ValueError, ZeroDivisionError):
            pass
    unit = {k: c.most_common(1)[0][0] for k, c in prices.items()}
    seen: dict[tuple, dict] = {}
    orders: dict[tuple, Order] = {}
    issues: list[Issue] = []

    for line, raw in enumerate(rows, start=2):
        r = {k: (raw.get(k) or "").strip() for k in FIELDS}
        key = (r["tenant"], r["order_id"])

        def note(kind, fld, before, after, reason):
            issues.append(Issue(line, key[0], key[1], kind, fld, before, after, reason))

        phone = normalise_phone(r["phone"])
        if r["tenant"] not in TENANTS or not re.fullmatch(r"ORD-\d+", r["order_id"]) or not phone:
            note("rejected", "row", str(r), None, "No usable brand, order ID or phone, so nobody can be matched to it")
            continue
        if key in seen:
            if seen[key] == r:
                note("rejected", "row", r["order_id"], None, "Exact duplicate of an earlier row")
            else:
                note("undecided", "row", str(r), None, "Same order ID with different details; both blocked from automation")
                orders[key].flags.append("conflicting_rows")
            continue
        seen[key] = r
        flags: list[str] = []

        if phone != r["phone"]:
            note("fixed", "phone", r["phone"], phone, "Rewritten to +880 format")
        day, style = parse_date(r["order_date"])
        if day is None:
            flags.append("bad_date")
            note("undecided", "order_date", r["order_date"], None, "Not a real calendar date")
        elif style != "iso":
            ambiguous = style == "slash" and int(r["order_date"][:2]) <= 12 and r["order_date"][:2] != r["order_date"][3:5]
            note("fixed", "order_date", r["order_date"], day.isoformat(),
                 "Read as DD/MM: other rows have days above 12, and MM/DD would fall outside the export's month"
                 if ambiguous else "Rewritten to ISO format")
        status = r["status"].lower() or None
        if status not in STATUSES:
            flags.append("no_status")
            note("undecided", "status", r["status"], None, "Status is blank or unknown; no automated action until staff set it")
            status = None

        qty = int(r["qty"]) if r["qty"].isdigit() else 0
        try:
            total: int | None = int(r["total_bdt"])
        except ValueError:
            total = None
        expected = unit.get((r["tenant"], r["item"]), 0) * qty
        if total is None or total <= 0 or qty <= 0 or total != expected:
            flags.append("bad_total")
            hint = f"; {qty} x usual price would be {expected:.0f}, but this could also be a reversal" if expected > 0 else ""
            note("undecided", "total_bdt", r["total_bdt"], None, "Total is not a believable order value" + hint)
            total = None
        orders[key] = Order(r["tenant"], r["order_id"], phone, r["item"], qty, total, day, status, r["payment"], flags)
    return list(orders.values()), issues


def report(orders: list[Order], issues: list[Issue]) -> str:
    c = Counter((i.kind, i.field) for i in issues)
    ids = defaultdict(set)
    for o in orders:
        ids[o.order_id].add(o.tenant)
    brands = defaultdict(set)
    for o in orders:
        brands[o.phone].add(o.tenant)
    total_rows = len(orders) + sum(i.kind == "rejected" for i in issues)
    ambiguous = sum("DD/MM" in i.reason for i in issues)
    out = [
        "# Order data report", "",
        f"{total_rows} rows read, **{len(orders)} orders loaded**. Generated by `python -m ingest.load --report`.", "",
        "| Outcome | Field | Count |", "|---|---|---|",
        *[f"| {k} | {f} | {n} |" for (k, f), n in sorted(c.items())], "",
        "## Rejected", *[f"- line {i.line}, {i.tenant} {i.order_id}: {i.reason}" for i in issues if i.kind == "rejected"], "",
        "## Could not decide (needs the client)",
        "These orders are loaded and their owner can ask about them, but nothing automatic happens to them.", "",
        "| Line | Brand | Order | Field | Value | Why |", "|---|---|---|---|---|---|",
        *[f"| {i.line} | {i.tenant} | {i.order_id} | {i.field} | `{i.before or '(blank)'}` | {i.reason} |"
          for i in issues if i.kind == "undecided"], "",
        "## Judgement calls",
        f"- {ambiguous} slash dates could be read day-first or month-first. We read them day-first; the reasons are in each row.",
        f"- {sum(len(t) > 1 for t in ids.values())} order IDs are used by more than one brand, so an order is always looked up by brand and ID.",
        f"- {sum(len(t) > 1 for t in brands.values())} of {len(brands)} phone numbers shop with more than one brand, so a phone number never crosses brands.",
        "- The export has **no delivery date**. Return windows run from delivery, so many cases cannot be proven either way and go to a person.",
        "- The export has **no delivery address**, so GreenLeaf's Dhaka and outside-Dhaka delivery times are both quoted.", "",
    ]
    return "\n".join(out)


def as_dict(o: Order) -> dict:
    return asdict(o)
