"""ApproveGate — a human-approval layer for AI agents.

Agents are productive, but one wrong refund, email, or delete can undo
a week of saved time. ApproveGate sits between an agent and the real
world: safe actions pass instantly, risky ones wait for a human, and
every decision lands in an audit log.

Zero dependencies. Python 3.10+ standard library only.

Run:
    python3 app.py            # http://127.0.0.1:8787
    APPROVE_GATE_API_KEY=secret python3 app.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

DB_PATH = os.environ.get("APPROVE_GATE_DB", "approve_gate.db")
API_KEY = os.environ.get("APPROVE_GATE_API_KEY", "")
AMOUNT_LIMIT = float(os.environ.get("APPROVE_GATE_AMOUNT_LIMIT", "50"))

# Actions an agent may do without asking. Everything else waits.
SAFE_ACTIONS = {"read", "search", "summarize", "draft", "classify", "fetch"}
# Actions that are never allowed through, approval or not.
BLOCKED_ACTIONS = {"delete_database", "export_credentials", "disable_audit"}
# Known risky actions: always need a human.
RISKY_ACTIONS = {
    "send_email", "send_message", "publish_post", "refund", "payment",
    "delete_record", "update_record", "book", "cancel_booking",
}


def init_db(path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS actions (
            id TEXT PRIMARY KEY,
            idempotency_key TEXT UNIQUE,
            agent TEXT NOT NULL,
            action_type TEXT NOT NULL,
            summary TEXT NOT NULL,
            amount REAL,
            payload TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL,          -- approved | pending | rejected | blocked
            reason TEXT NOT NULL,
            decided_by TEXT,
            decision_note TEXT,
            created_at REAL NOT NULL,
            decided_at REAL
        )
        """
    )
    conn.commit()
    return conn


def decide(action_type: str, amount: float | None) -> tuple[str, str]:
    """Return (status, reason) for a freshly submitted action."""
    kind = action_type.strip().lower()
    if kind in BLOCKED_ACTIONS:
        return "blocked", f"'{kind}' is never allowed"
    if amount is not None and amount > AMOUNT_LIMIT:
        return "pending", f"amount {amount} is over the {AMOUNT_LIMIT} auto-limit"
    if kind in SAFE_ACTIONS:
        return "approved", "read-only action, auto-approved"
    if kind in RISKY_ACTIONS:
        return "pending", f"'{kind}' changes the real world, needs a human"
    # Unknown action types fail closed, not open.
    return "pending", f"unknown action type '{kind}', needs a human"


class Store:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def submit(self, data: dict) -> tuple[dict, bool]:
        """Insert an action. Returns (row, created). Idempotent on key."""
        key = data.get("idempotency_key")
        if key:
            existing = self.conn.execute(
                "SELECT * FROM actions WHERE idempotency_key = ?", (key,)
            ).fetchone()
            if existing:
                return dict(existing), False

        action_type = str(data["action_type"])
        amount = data.get("amount")
        amount = float(amount) if amount is not None else None
        status, reason = decide(action_type, amount)
        now = time.time()
        row = {
            "id": uuid.uuid4().hex[:12],
            "idempotency_key": key,
            "agent": str(data.get("agent", "unknown-agent")),
            "action_type": action_type,
            "summary": str(data["summary"]),
            "amount": amount,
            "payload": json.dumps(data.get("payload", {})),
            "status": status,
            "reason": reason,
            "decided_by": "policy" if status in ("approved", "blocked") else None,
            "decision_note": None,
            "created_at": now,
            "decided_at": now if status in ("approved", "blocked") else None,
        }
        self.conn.execute(
            "INSERT INTO actions VALUES (:id,:idempotency_key,:agent,:action_type,"
            ":summary,:amount,:payload,:status,:reason,:decided_by,:decision_note,"
            ":created_at,:decided_at)",
            row,
        )
        self.conn.commit()
        return row, True

    def list_actions(self, status: str | None = None) -> list[dict]:
        if status:
            rows = self.conn.execute(
                "SELECT * FROM actions WHERE status = ? ORDER BY created_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM actions ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def decide_action(self, action_id: str, approve: bool,
                      by: str, note: str = "") -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone()
        if row is None:
            return None
        if row["status"] != "pending":
            raise ValueError(f"action already {row['status']}")
        self.conn.execute(
            "UPDATE actions SET status = ?, decided_by = ?, decision_note = ?,"
            " decided_at = ? WHERE id = ?",
            ("approved" if approve else "rejected", by, note, time.time(), action_id),
        )
        self.conn.commit()
        return dict(self.conn.execute(
            "SELECT * FROM actions WHERE id = ?", (action_id,)
        ).fetchone())


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep stdout clean
            pass

        def _send(self, code: int, body: dict):
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _authed(self) -> bool:
            return not API_KEY or self.headers.get("X-API-Key") == API_KEY

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(length) or b"{}")

        def do_GET(self):
            if not self._authed():
                return self._send(401, {"error": "bad api key"})
            parsed = urlparse(self.path)
            if parsed.path == "/health":
                return self._send(200, {"ok": True, "service": "approve-gate"})
            if parsed.path in ("/actions", "/audit"):
                status = parse_qs(parsed.query).get("status", [None])[0]
                return self._send(200, {"actions": store.list_actions(status)})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._authed():
                return self._send(401, {"error": "bad api key"})
            parsed = urlparse(self.path)
            try:
                data = self._body()
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": "invalid json"})

            if parsed.path == "/actions":
                if not data.get("action_type") or not data.get("summary"):
                    return self._send(400, {"error": "action_type and summary required"})
                row, created = store.submit(data)
                return self._send(201 if created else 200, row)

            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "actions" and parts[2] in ("approve", "reject"):
                try:
                    row = store.decide_action(
                        parts[1], parts[2] == "approve",
                        str(data.get("by", "human")), str(data.get("note", "")),
                    )
                except ValueError as exc:
                    return self._send(409, {"error": str(exc)})
                if row is None:
                    return self._send(404, {"error": "action not found"})
                return self._send(200, row)

            return self._send(404, {"error": "not found"})

    return Handler


def main():
    port = int(os.environ.get("PORT", "8787"))
    store = Store(init_db())
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store))
    print(f"ApproveGate listening on http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
