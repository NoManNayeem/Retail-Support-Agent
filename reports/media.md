# Photos and voice

Damage photos and Bangla voice notes against the real models. Run: python -m evals.media

All media is synthetic: the photos are generated and the voice is a computer voice. Real customers' photos and
accents are harder, so this shows the path works; it does not measure accuracy in the field.

| File | Result | What the model returned | USD |
|---|---|---|---|
| saree-torn.jpg | PASS | damage_visible=True, item_matches=True, looks_edited_or_not_a_photo=False, confidence=high, damage_kind=tear | 0.00007 |
| saree-fine.jpg | PASS | damage_visible=False, item_matches=True, looks_edited_or_not_a_photo=False, confidence=medium, damage_kind=none | 0.00007 |
| mug-broken.jpg | PASS | damage_visible=True, item_matches=False, looks_edited_or_not_a_photo=False, confidence=high, damage_kind=broken_part | 0.00007 |
| voice-status-bn.mp3 | PASS | ভাই, আমার শাড়ির অর্ডারটা কোথায়, কবে পাবো? → ['order_status'] | 0.00066 |
| voice-refund-bn.mp3 | PASS | আমার শাড়িটা ছেঁড়া এসেছে, আমি টাকা ফেরত চাই। → ['refund_request'] | 0.00068 |
