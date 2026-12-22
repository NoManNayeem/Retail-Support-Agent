"""The supplied policy files as dated versions. Rules are the machine-readable reading of the text.

`None` means the policy does not say. The engine sends those cases to a person; it never fills the gap.
Each file gives an 'Updated' date; Aurora's November notice becomes its own later version.
"""
from pathlib import Path

PACK = Path(__file__).resolve().parent.parent / "data" / "pack" / "policies"
BASE = {"cancel": None, "address_change": None, "returns": None, "damaged": None, "dead_on_arrival": None,
        "warranty_duration_may_be_stated": True, "delivery_days": None}


def seed() -> list[dict]:
    aurora, bytekart, greenleaf = ((PACK / f"{b}.md").read_text() for b in ("aurora", "bytekart", "greenleaf"))
    damaged = {"refund": True, "photo_required": True, "report_within_hours": None}
    old = {**BASE, "returns": {"accepted": True, "days": 7, "sale_days": None, "sale_items": [], "condition": "unworn, with tags"},
           "damaged": damaged}
    new = {**old, "returns": {"accepted": True, "days": 10, "sale_days": 3, "sale_items": [{"match": "saree", "months": [12]}],
                              "condition": "unworn, with tags"}}
    before_ship = {"statuses": ["placed", "packed"], "payments": None}
    merged = aurora.replace("- Returns: within 7 days of delivery, unworn, with tags.",
                            "- Returns: unworn, with tags. (The 7-day period was replaced by the notice below.)")
    return [
        dict(tenant="aurora", version=1, effective_from="2026-03-01T00:00:00+06:00", body=aurora.split("## Notice")[0].strip(), rules=old),
        dict(tenant="aurora", version=2, effective_from="2026-11-15T00:00:00+06:00", body=merged.strip(), rules=new),
        dict(tenant="bytekart", version=1, effective_from="2026-10-10T00:00:00+06:00", body=bytekart.strip(), rules={
            **BASE, "cancel": before_ship, "address_change": before_ship, "warranty_duration_may_be_stated": False,
            "returns": {"accepted": True, "days": 7, "sale_days": None, "sale_items": [], "condition": "sealed box"},
            "dead_on_arrival": {"refund": True, "photo_required": False, "report_within_hours": 168}}),
        dict(tenant="greenleaf", version=1, effective_from="2026-09-01T00:00:00+06:00", body=greenleaf.strip(), rules={
            **BASE, "cancel": {"statuses": ["placed", "packed", "shipped"], "payments": ["COD"]},
            "returns": {"accepted": False, "days": None, "sale_days": None, "sale_items": [], "condition": ""},
            "damaged": {"refund": True, "photo_required": False, "report_within_hours": 24},
            "delivery_days": {"dhaka": [2, 3], "outside": [4, 6]}}),
    ]
