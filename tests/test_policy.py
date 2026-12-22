from datetime import date, datetime

import pytest

from app import policy
from app.replies import T, say
from ingest.policies import seed

P = {(p["tenant"], p["version"]): p["rules"] for p in seed()}
AT = datetime.fromisoformat("2026-12-21T10:00:00+06:00")


def order(**kw):
    return {"order_id": "ORD-1", "item": "Cotton kurti", "qty": 1, "total_bdt": 1450, "order_date": date(2026, 12, 14), "status": "delivered", "payment": "card", "flags": [], **kw}


def refund(o, rules, reason="damaged", **kw):
    return policy.refund(o, rules, reason, AT, **{"photo": True, "photo_ok": True, "recent_auto_bdt": 0, "auto_enabled": True, "limit": 2000, **kw})


@pytest.mark.parametrize("total,outcome", [(1999, "approve"), (2000, "approve"), (2001, "review")])
def test_limit(total, outcome):
    assert refund(order(total_bdt=total), P["aurora", 2]).outcome == outcome


def test_splitting_is_caught():
    assert refund(order(total_bdt=1450), P["aurora", 2], recent_auto_bdt=1450).outcome == "review"


def test_photo_rules():
    assert refund(order(), P["aurora", 2], photo=False).code == "refund_photo"
    assert refund(order(), P["aurora", 2], photo_ok=False).outcome == "review"


@pytest.mark.parametrize("kw", [{"total_bdt": None}, {"status": None}, {"flags": ["conflicting_rows"]}])
def test_unknown_facts_go_to_a_person(kw):
    assert refund(order(**kw), P["aurora", 2]).outcome == "human"


def test_cod_and_kill_switch_need_review():
    assert refund(order(payment="COD"), P["aurora", 2]).outcome == "review"
    assert refund(order(), P["aurora", 2], auto_enabled=False).outcome == "review"


def test_return_windows_by_version_and_item():
    saree = order(item="Jamdani saree")
    v1, v2 = P["aurora", 1]["returns"], P["aurora", 2]["returns"]
    assert policy.return_days(saree, v2, AT) == 3
    assert policy.return_days(order(), v2, AT) == 10
    assert policy.return_days(saree, v1, AT) == 7
    assert policy.return_days(saree, v2, datetime.fromisoformat("2027-01-01T00:30:00+06:00")) == 10  # December ends in Dhaka time


def test_greenleaf_food():
    g = P["greenleaf", 1]
    assert refund(order(item="Honey 500g"), g, "changed_mind").outcome == "refuse"
    d = refund(order(item="Honey 500g"), g, "expired")
    assert d.outcome == "review" and "24-hour" in d.why[0]


def test_cancel_matrix():
    b, g, a = P["bytekart", 1], P["greenleaf", 1], P["aurora", 2]
    got = lambda o, r: policy.cancel(o, r).outcome  # noqa: E731
    assert [got(order(status=s), b) for s in ("placed", "packed", "shipped", "delivered", "cancelled", None)] == ["do", "do", "refuse", "refuse", "refuse", "human"]
    assert got(order(status="shipped", payment="COD"), g) == "do"
    assert got(order(status="placed", payment="card"), g) == "human"
    assert got(order(status="placed"), a) == "human"
    assert policy.address(order(status="placed"), g).outcome == "human"


def test_every_reply_exists_in_three_languages_with_the_same_blanks():
    import re
    for code, texts in T.items():
        assert len(texts) == 3 and len({frozenset(re.findall(r"{(\w+)}", t)) for t in texts}) == 1, code
    assert "৳" not in say("refund_paid", "bn", order_id="ORD-1", amount="10")
