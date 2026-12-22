"""Shop names in one place. BRAND_LABELS (JSON) renames them for a neutral demo without touching any data."""
import json
import os

NAMES = {"aurora": "Aurora", "bytekart": "ByteKart", "greenleaf": "GreenLeaf"}
NAMES.update({k: v for k, v in json.loads(os.environ.get("BRAND_LABELS") or "{}").items() if k in NAMES})
ICONS = {"aurora": "shirt", "bytekart": "monitor", "greenleaf": "shopping-basket"}
