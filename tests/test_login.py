"""Unit tests for portal login, cookies, logout invalidation, and role-based access control."""

from __future__ import annotations

import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import requests

from server import web_portal as portal
from tests import test_portail as portal_tests


class PortalAuthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = portal_tests.PortalWorkflowTests()
        self.fixture.setUp()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), portal.PortalHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.session = requests.Session()
        self.session.headers.update({"Origin": self.url, "X-Lumen": "demo"})

    def tearDown(self) -> None:
        self.session.close()
        self.server.shutdown()
        self.server.server_close()
        self.fixture.tearDown()

    def post(self, path: str, **data):
        return self.session.post(f"{self.url}/{path}", json=data, timeout=5)

    def test_anonymous_rejected(self) -> None:
        self.assertEqual(self.post("state").status_code, 401)
        self.assertEqual(self.post("login", login="admin", password="").status_code, 401)

    def test_login_on_railway_public_domain(self) -> None:
        self.session.headers.update({"Host": "lumen.example", "Origin": "https://lumen.example"})
        credentials = {"login": "admin", "password": portal.admin_password}
        with patch.dict(os.environ, {"RAILWAY_PUBLIC_DOMAIN": "lumen.example"}):
            self.assertEqual(self.post("login", **credentials).status_code, 200)
            self.session.headers["Origin"] = "https://evil.example"
            self.assertEqual(self.post("login", **credentials).status_code, 403)

    def test_employee_access_control(self) -> None:
        self.assertEqual(self.post("login", login="E01", password=portal.employee_password).status_code, 200)
        state = self.post("state").json()
        self.assertEqual(state["user"]["id"], "E01")
        self.assertFalse({"bench", "scores"} & set(state))
        self.assertEqual(self.post("admin", role="admin").status_code, 403)
        self.assertEqual(self.session.get(f"{self.url}/admin.js", timeout=5).status_code, 403)

    def test_admin_access_control(self) -> None:
        self.assertEqual(self.post("login", login="admin", password=portal.admin_password).status_code, 200)
        self.assertEqual(self.post("admin").status_code, 200)
        self.assertIn("bench", self.post("state").json())
        self.assertEqual(self.post("question", question="Solde ?").status_code, 403)
        self.assertEqual(self.session.get(f"{self.url}/admin.js", timeout=5).status_code, 200)

    def test_logout_invalidates_cookie(self) -> None:
        self.post("login", login="admin", password=portal.admin_password)
        old_cookie = self.session.cookies.get("lumen")
        self.post("logout")
        self.session.cookies.set("lumen", old_cookie)
        self.assertEqual(self.post("admin").status_code, 401)


if __name__ == "__main__":
    unittest.main()
