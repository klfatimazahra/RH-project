"""Unit tests for SQLite-backed web portal workflows (validation, cancel, profiles, history)."""

from __future__ import annotations

import gc
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from server import web_portal as portal


class PortalWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_db = portal.db_path
        portal.db_path = str(Path(self.temp_dir.name) / "test.db")
        portal.init_portal_db()
        self.target_date = date.today() + timedelta(days=40)
        while self.target_date.weekday() > 4 or self.target_date in portal.tools.holidays:
            self.target_date += timedelta(days=1)

    def tearDown(self) -> None:
        gc.collect()
        portal.db_path = self.previous_db
        self.temp_dir.cleanup()

    def prepare_draft(self, kind: str = "congé") -> str:
        question = f"Je demande un {kind} du {self.target_date} au {self.target_date}"
        return portal.dispatch("/question", {"question": question})["token"]

    def create_request(self, kind: str = "congé") -> int:
        token = self.prepare_draft(kind)
        portal.dispatch("/question", {"token": token, "confirmer": True})
        return portal.dispatch("/state", {})["requests"][0]["id"]

    def test_leave_validation_deducts_balance(self) -> None:
        req_id = self.create_request()
        decision = {"id": req_id, "decision": "Acceptée"}
        self.assertRaises(portal.AuthForbiddenError, portal.dispatch, "/admin", decision)
        portal.dispatch("/admin", decision, True)
        self.assertRaises(ValueError, portal.dispatch, "/admin", decision, True)
        portal.init_portal_db()
        self.assertEqual(portal.dispatch("/state", {})["user"]["balance"], 11)
        self.assertIn("11 jours", portal.dispatch("/question", {"question": "Mon solde ?"})["reponse"])

    def test_cancel_draft_and_request(self) -> None:
        token = self.prepare_draft()
        portal.dispatch("/question", {"token": token, "confirmer": False})
        self.assertRaises(ValueError, portal.dispatch, "/question", {"token": token, "confirmer": True})
        req_id = self.create_request()
        self.assertRaises(ValueError, self.create_request)
        portal.dispatch("/cancel", {"id": req_id})
        self.assertEqual(portal.dispatch("/state", {})["requests"][0]["status"], "Annulée")

    def test_remote_work_does_not_deduct_leave_balance(self) -> None:
        req_id = self.create_request("télétravail")
        portal.dispatch("/admin", {"id": req_id, "decision": "Acceptée"}, True)
        self.assertEqual(portal.dispatch("/state", {})["user"]["balance"], 12)

    def test_create_employee_profile(self) -> None:
        data = portal.dispatch(
            "/admin",
            {"employee": {"name": "Test", "id": "", "balance": 15, "role": "Support", "active": True}},
            True,
        )
        self.assertEqual(len(data["employees"]), 4)

    def test_chat_history_persistence(self) -> None:
        portal.dispatch("/question", {"thread": "test", "question": "Quel plafond repas ?"})
        self.assertIn("22 euros", portal.dispatch("/state", {})["history"][0]["reply"])


if __name__ == "__main__":
    unittest.main()
