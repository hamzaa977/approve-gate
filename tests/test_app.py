import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app import Store, decide, init_db  # noqa: E402


class PolicyTests(unittest.TestCase):
    def test_read_only_auto_approves(self):
        self.assertEqual(decide("summarize", None)[0], "approved")

    def test_risky_action_waits_for_human(self):
        self.assertEqual(decide("send_email", None)[0], "pending")
        self.assertEqual(decide("refund", 10)[0], "pending")

    def test_big_amount_waits_even_if_small_type(self):
        self.assertEqual(decide("payment", 5000)[0], "pending")

    def test_blocked_never_passes(self):
        self.assertEqual(decide("export_credentials", None)[0], "blocked")

    def test_unknown_action_fails_closed(self):
        self.assertEqual(decide("launch_missiles", None)[0], "pending")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(init_db(":memory:"))

    def test_submit_and_approve_flow(self):
        row, created = self.store.submit(
            {"agent": "support-bot", "action_type": "refund",
             "summary": "Refund order 42", "amount": 25}
        )
        self.assertTrue(created)
        self.assertEqual(row["status"], "pending")
        done = self.store.decide_action(row["id"], True, "hamza", "verified")
        self.assertEqual(done["status"], "approved")
        self.assertEqual(done["decided_by"], "hamza")

    def test_double_decision_rejected(self):
        row, _ = self.store.submit(
            {"action_type": "send_email", "summary": "Email the client"})
        self.store.decide_action(row["id"], False, "hamza")
        with self.assertRaises(ValueError):
            self.store.decide_action(row["id"], True, "hamza")

    def test_idempotency_key_prevents_duplicates(self):
        data = {"action_type": "refund", "summary": "Refund order 7",
                "amount": 10, "idempotency_key": "refund-7"}
        first, created_first = self.store.submit(data)
        second, created_second = self.store.submit(data)
        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.store.list_actions()), 1)

    def test_audit_lists_everything(self):
        self.store.submit({"action_type": "read", "summary": "Read inbox"})
        self.store.submit({"action_type": "delete_database", "summary": "oops"})
        statuses = {a["status"] for a in self.store.list_actions()}
        self.assertEqual(statuses, {"approved", "blocked"})


if __name__ == "__main__":
    unittest.main()
