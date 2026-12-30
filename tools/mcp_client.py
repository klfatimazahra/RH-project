"""Sync and async access to the local MCP server over stdio."""

import asyncio
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from config import BASE_DIR, DATABASE, DB_EXPORT_DIR, HOLIDAYS_PATH, POLICY_PATH, RAG_INDEX_PATH


class MCPClient:
    def __init__(self, database=None, export_dir=None):
        self.params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "tools.mcp_server"],
            cwd=str(BASE_DIR),
            env={**os.environ, "DATABASE": str(database or DATABASE),
                 "RAG_INDEX_PATH": str(RAG_INDEX_PATH), "DB_EXPORT_DIR": str(export_dir or DB_EXPORT_DIR),
                 "POLICY_PATH": str(POLICY_PATH), "HOLIDAYS_PATH": str(HOLIDAYS_PATH)},
        )

    @asynccontextmanager
    async def _session(self):
        async with stdio_client(self.params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                yield session

    async def alist_tools(self):
        async with self._session() as session:
            return (await session.list_tools()).tools

    async def acall_tool(self, name, args):
        async with self._session() as session:
            result = await session.call_tool(name, arguments=args)
        if result.isError:
            return {"error": "\n".join(item.text for item in result.content if item.type == "text")}
        if result.structuredContent is not None:
            structured = result.structuredContent
            return structured["result"] if set(structured) == {"result"} else structured
        items = [json.loads(item.text) for item in result.content if item.type == "text"]
        return items[0] if len(items) == 1 else items

    @staticmethod
    def _sync(method, *args):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(method(*args))
        with ThreadPoolExecutor(max_workers=1) as worker:
            return worker.submit(lambda: asyncio.run(method(*args))).result()

    def list_tools(self):
        return self._sync(self.alist_tools)

    def call_tool(self, name, args):
        return self._sync(self.acall_tool, name, args)

