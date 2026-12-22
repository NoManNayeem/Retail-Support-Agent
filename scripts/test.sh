#!/usr/bin/env bash
# Runs independent suites side by side; each gets its own database. Fails if any suite fails.
set -u
cd "$(dirname "$0")/.."
out=$(mktemp -d)
suites=(
  "tests/test_policy.py tests/test_ingest.py"
  "tests/test_messages.py"
  "tests/test_refunds.py"
  "tests/test_crash.py -k after_paying"
  "tests/test_crash.py -k before_paying-True"
  "tests/test_crash.py -k before_paying-False"
)
for f in tests/test_*.py; do [[ " ${suites[*]} " == *"$f"* ]] || suites+=("$f"); done
pids=()
for i in "${!suites[@]}"; do uv run --no-sync pytest -q --tb=short ${suites[$i]} >"$out/$i" 2>&1 & pids+=($!); done
bad=0
for i in "${!suites[@]}"; do
  if wait "${pids[$i]}"; then echo "PASS ${suites[$i]}: $(tail -1 "$out/$i")"
  else bad=1; echo "FAIL ${suites[$i]}"; tail -${LINES_ON_FAIL:-40} "$out/$i"; fi
done
exit $bad
