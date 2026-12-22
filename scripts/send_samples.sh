#!/usr/bin/env bash
# Sends every line of the supplied events.jsonl, in file order, and prints what came back.
base="${1:-http://localhost:8000}"
while IFS= read -r line; do
  [ -z "$line" ] && continue
  echo "> $line"
  curl -sS -X POST "$base/webhook" -H 'content-type: application/json' --data-binary "$line" | python3 -m json.tool --no-ensure-ascii
done < "$(dirname "$0")/../data/pack/events.jsonl"
