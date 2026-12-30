# ApproveGate

A human-approval layer for AI agents.

Agents save hours — until one sends the wrong email, refunds the wrong
order, or deletes the wrong record. ApproveGate is a small backend that
sits between an agent and the real world:

- **Safe actions** (read, search, summarize, draft) pass instantly.
- **Risky actions** (send email, refund, publish, delete) wait in a
  queue for a human to approve or reject.
- **Blocked actions** (export credentials, delete database) never pass.
- **Unknown actions fail closed** — they wait, they don't slip through.
- Every decision is written to an **audit log**: who decided, when, why.
- **Idempotency keys** stop a retrying agent from refunding twice.
- Amounts over a configurable limit always need a human.

Zero dependencies — Python 3.10+ standard library and SQLite.

## Run

```bash
python3 app.py                 # http://127.0.0.1:8787
bash examples/demo.sh          # in a second terminal
python3 -m unittest discover tests
```

Optional config via environment: `PORT`, `APPROVE_GATE_DB`,
`APPROVE_GATE_API_KEY` (sent as `X-API-Key`),
`APPROVE_GATE_AMOUNT_LIMIT` (default 50).

## API

| Method | Path | What it does |
|---|---|---|
| POST | `/actions` | Agent submits an action; policy decides approved / pending / blocked |
| GET | `/actions?status=pending` | The human approval queue |
| POST | `/actions/{id}/approve` | Approve, with `{"by": "hamza", "note": "..."}` |
| POST | `/actions/{id}/reject` | Reject, same body |
| GET | `/audit` | Every action and decision, newest first |
| GET | `/health` | Liveness check |

```bash
curl -X POST localhost:8787/actions -H 'Content-Type: application/json' -d '{
  "agent": "support-bot",
  "action_type": "refund",
  "summary": "Refund order 42",
  "amount": 25,
  "idempotency_key": "refund-42"
}'
# -> {"status": "pending", "reason": "'refund' changes the real world, needs a human", ...}
```

## Why

The productivity win from agents is real, but trust is the bottleneck.
Teams don't slow down because agents are slow — they slow down because
nobody wants to be responsible for what an agent did unsupervised.
A thin approval gate keeps the speed for safe work and puts a human
exactly where the risk is.

## Roadmap

- Webhook / Slack / WhatsApp approval buttons
- Per-agent policies and daily spend caps
- Expiring approvals (auto-reject after N hours)
- Postgres + Docker deployment
