"""Shared MCP and policy services for LangGraph and evaluation."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from server.database import init_db
from tools.mcp_client import MCPClient
from tools.policy_retriever import load_policy, retrieve_passages
from tools.work_calendar import load_holidays, validate_request_rules, working_days


class ToolBundle:
    def __init__(self, mcp=None):
        self.mcp = mcp or MCPClient()

    @property
    def policy_sections(self):
        return load_policy()[1]

    @property
    def holidays(self):
        return load_holidays()

    def retrieve_passages(self, query, top_k=2):
        return retrieve_passages(query, top_k=top_k)

    def working_days(self, start, end):
        return working_days(start, end, self.holidays)

    def validate_request_rules(self, conn, employee_id, kind, start, end):
        return validate_request_rules(conn, employee_id, kind, start, end, self.holidays)


def create_all_tools():
    return ToolBundle()


@contextmanager
def evaluation_tools():
    """Give each evaluation an independent seeded database."""
    with TemporaryDirectory(prefix="lumen-eval-") as directory:
        folder = Path(directory)
        database, exports = folder / "lumen.db", folder / "exports"
        init_db(str(database), export_dir=exports)
        yield ToolBundle(MCPClient(database, exports))

