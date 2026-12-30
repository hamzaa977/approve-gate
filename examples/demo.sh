#!/usr/bin/env bash
# Start the server first:  python3 app.py
set -e
BASE=http://127.0.0.1:8787

echo "1) Safe action -> auto-approved"
curl -s -X POST $BASE/actions -H 'Content-Type: application/json' \
  -d '{"agent":"support-bot","action_type":"summarize","summary":"Summarize today'\''s tickets"}'
echo; echo "2) Risky action -> waits for a human"
curl -s -X POST $BASE/actions -H 'Content-Type: application/json' \
  -d '{"agent":"support-bot","action_type":"refund","summary":"Refund order 42","amount":25,"idempotency_key":"refund-42"}'
echo; echo "3) Pending queue"
curl -s "$BASE/actions?status=pending"
echo; echo "4) Full audit log"
curl -s $BASE/audit
echo
