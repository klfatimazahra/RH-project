"""Unit tests for working-day calendar, BM25 policy retrieval, and notice rules."""

from __future__ import annotations

import unittest
from contextlib import closing
from datetime import date, datetime

from server import web_portal as portal
from server.database import connect_db
from tests import test_portail as portal_tests


class CalendarAndRetrieverTests(unittest.TestCase):
    def test_working_days_excludes_holidays_and_weekends(self) -> None:
        self.assertEqual(len(portal.tools.working_days(date(2027, 12, 23), date(2027, 12, 26))), 1)

    def test_bm25_retriever_finds_meal_cap(self) -> None:
        docs = portal.tools.retrieve_passages("Quel plafond pour le repas ?", 2)
        self.assertTrue(any("22 euros" in sentence and section == 3 for section, sentence in docs))

    def test_notice_and_weekly_quota_rules(self) -> None:
        fixture = portal_tests.PortalWorkflowTests()
        fixture.setUp()
        try:
            with closing(connect_db(portal.db_path)) as conn:
                for kind, start, end in (
                    (1, "2027-01-05", "2027-01-05"),
                    (2, "2027-01-05", "2027-01-05"),
                    (2, "2027-02-01", "2027-02-03"),
                ):
                    self.assertRaises(
                        ValueError,
                        portal.tools.validate_request_rules,
                        conn,
                        "E01",
                        kind,
                        start,
                        end,
                        datetime(2027, 1, 4, 12),
                    )
        finally:
            fixture.tearDown()


if __name__ == "__main__":
    unittest.main()
