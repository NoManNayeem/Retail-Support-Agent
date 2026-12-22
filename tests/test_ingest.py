from datetime import date

from ingest.clean import clean, normalise_phone
from ingest.load import CSV

ORDERS, ISSUES = clean(CSV.read_text())
BY = {(o.tenant, o.order_id): o for o in ORDERS}


def kinds(kind, field):
    return [i for i in ISSUES if (i.kind, i.field) == (kind, field)]


def test_counts():
    assert len(ORDERS) == 184
    assert len(kinds("rejected", "row")) == 1
    assert len(kinds("undecided", "status")) == 26  # 27 blank rows, one of them the duplicate
    assert [i.order_id for i in kinds("undecided", "order_date")] == ["ORD-1010"]
    assert [i.order_id for i in kinds("undecided", "total_bdt")] == ["ORD-1005"]


def test_values():
    assert BY["aurora", "ORD-1005"].total_bdt is None
    assert BY["bytekart", "ORD-1010"].order_date is None
    assert BY["aurora", "ORD-1001"].order_date == date(2026, 12, 7)
    assert BY["aurora", "ORD-2001"].item != BY["bytekart", "ORD-2001"].item


def test_phones():
    for raw in ("01711000001", "+8801711000001", "8801711000001", "01711-000001"):
        assert normalise_phone(raw) == "+8801711000001"
    for raw in ("", "12345", "0171100000", "01211000001"):
        assert normalise_phone(raw) is None


def test_conflicting_duplicate_is_blocked_not_guessed():
    head = "order_id,tenant,phone,item,qty,total_bdt,order_date,status,payment\n"
    orders, issues = clean(head + "ORD-1,aurora,01711000001,X,1,10,2026-12-01,placed,card\nORD-1,aurora,01711000001,X,1,10,2026-12-01,delivered,card\n")
    assert "conflicting_rows" in orders[0].flags and issues[-1].kind == "undecided"
