"""Unit tests for the LangGraph workflow, confirmation drafts, and standalone HTTP API."""

from __future__ import annotations

import threading
import unittest
from http.server import HTTPServer

import requests

from evaluation.eval_cases import load_eval_cases, score_output
from nodes.response_schema import UNKNOWN_MESSAGE
from server.api_server import APIHandler, handle_api_payload, tools


class WorkflowAndAPITests(unittest.TestCase):
    def setUp(self) -> None:
        self.cases = load_eval_cases()

    def test_all_eval_cases_rules_mode(self) -> None:
        for case in self.cases:
            with self.subTest(case=case["question"]):
                output = handle_api_payload(case)
                self.assertTrue(all(score_output(output, case)))

    def test_confirm_draft(self) -> None:
        token = handle_api_payload(self.cases[15])["token"]
        initial_count = len(tools.request_store.tickets)
        confirm_payload = {"token": token, "confirmer": True}
        handle_api_payload(confirm_payload)
        self.assertEqual(len(tools.request_store.tickets), initial_count + 1)
        self.assertRaises(ValueError, handle_api_payload, confirm_payload)

    def test_cancel_draft(self) -> None:
        token = handle_api_payload(self.cases[16])["token"]
        initial_count = len(tools.request_store.tickets)
        handle_api_payload({"token": token, "confirmer": False})
        self.assertEqual(len(tools.request_store.tickets), initial_count)

    def test_invalid_dates_rejected(self) -> None:
        result = handle_api_payload({"question": "Pose congé 2027-02-30"})
        self.assertNotIn("token", result)
        self.assertIsNone(result["section_citee"])

    def test_flexible_french_dates(self) -> None:
        valid_cases = [
            "cree une ticket a rh pour un conge de 12 fevrier a 16 fevrier",
            "je veux poser du 12 au 16/02",
            "congé 12-02-2027 au 16-02-2027",
            "demande de congé du 2027-02-12 au 2027-02-16",
            "congé demain",
            "congé du 28 décembre au 3 janvier",
        ]
        for query in valid_cases:
            with self.subTest(query=query):
                res = handle_api_payload({"question": query})
                self.assertIn("token", res)
                self.assertIn("Confirmer", res["reponse"])

        for bad_query in ("congé le 32 février", "je veux poser un congé", "pose congé du 2027-05-10 au 2027-05-05"):
            with self.subTest(query=bad_query):
                res = handle_api_payload({"question": bad_query})
                self.assertNotIn("token", res)
                self.assertNotIn("AAAA-MM-JJ", res["reponse"])
                self.assertIsNone(res["section_citee"])

    def test_unknown_question(self) -> None:
        result = handle_api_payload({"question": "Télétravail avec mon chat ?"})
        self.assertEqual(result["reponse"], UNKNOWN_MESSAGE)

    def test_api_key_enforcement(self) -> None:
        with HTTPServer(("127.0.0.1", 0), APIHandler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/question"
                self.assertEqual(requests.post(url, json=self.cases[0], timeout=5).status_code, 401)
                self.assertEqual(
                    requests.post(
                        url,
                        json=self.cases[0],
                        headers={"X-API-Key": APIHandler.api_key},
                        timeout=5,
                    ).status_code,
                    200,
                )
            finally:
                server.shutdown()


if __name__ == "__main__":
    unittest.main()
