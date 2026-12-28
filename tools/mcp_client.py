"""Thin async-safe MCP stdio client facade."""
from __future__ import annotations
import asyncio, json, subprocess, sys

class MCPClient:
    def __init__(self): self.command = [sys.executable, "-m", "tools.mcp_server"]
    async def _call(self, name, args):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        async with stdio_client(StdioServerParameters(command=self.command[0], args=self.command[1:])) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize(); result = await session.call_tool(name, arguments=args)
                return json.loads(result.content[0].text) if result.content and getattr(result.content[0], "text", None) else {}
    def call_tool(self, name, args): return asyncio.run(self._call(name, args))
    def list_tools(self): return asyncio.run(self._list_tools())
    async def _list_tools(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        async with stdio_client(StdioServerParameters(command=self.command[0], args=self.command[1:])) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize(); return [t.model_dump() for t in (await session.list_tools()).tools]


# Robust implementation kept below the legacy facade so imports remain compatible.
import os, threading, traceback
from pathlib import Path

def unwrap_exception_group(exc: BaseException) -> list[dict[str, str]]:
    children = getattr(exc, "exceptions", None)
    if children:
        leaves = []
        for child in children: leaves.extend(unwrap_exception_group(child))
        return leaves
    return [{"type": type(exc).__name__, "message": str(exc), "traceback": "".join(traceback.format_exception(exc))}]

class MCPClientError(RuntimeError):
    def __init__(self, operation: str, exc: BaseException):
        self.leaves = unwrap_exception_group(exc)
        detail = "; ".join(f"{item['type']}: {item['message']}" for item in self.leaves)
        super().__init__(f"MCP {operation} failed: {detail or str(exc)}")

class MCPClient:
    def __init__(self):
        self.project_root = Path(__file__).resolve().parents[1]
        self.command = [sys.executable, "-m", "tools.mcp_server"]
        self._tool_cache = None

    def _parameters(self):
        from mcp import StdioServerParameters
        from config import DATABASE, DB_EXPORT_DIR, HOLIDAYS_PATH, POLICY_PATH, RAG_INDEX_PATH
        keys = ("DATABASE", "RAG_INDEX_PATH", "DB_EXPORT_DIR", "POLICY_PATH", "HOLIDAYS_PATH")
        defaults = {"DATABASE": str(DATABASE), "RAG_INDEX_PATH": str(RAG_INDEX_PATH), "DB_EXPORT_DIR": str(DB_EXPORT_DIR), "POLICY_PATH": str(POLICY_PATH), "HOLIDAYS_PATH": str(HOLIDAYS_PATH)}
        env = {key: os.getenv(key) or defaults[key] for key in keys}
        env.update({"PYTHONUNBUFFERED": "1", "PYTHONPATH": str(self.project_root)})
        return StdioServerParameters(command=self.command[0], args=self.command[1:], cwd=str(self.project_root), env=env)

    async def _session_call(self, operation, callback):
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client
        try:
            async with stdio_client(self._parameters()) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return await callback(session)
        except BaseException as exc:
            raise MCPClientError(operation, exc) from exc

    @staticmethod
    def _sync(coro):
        try: asyncio.get_running_loop()
        except RuntimeError: return asyncio.run(coro)
        result, errors = [], []
        def worker():
            try: result.append(asyncio.run(coro))
            except BaseException as exc: errors.append(exc)
        thread = threading.Thread(target=worker, daemon=True); thread.start(); thread.join()
        if errors: raise errors[0]
        return result[0]

    @staticmethod
    def _text(result):
        structured = getattr(result, "structuredContent", None)
        if structured is not None: return json.dumps(structured, ensure_ascii=False, default=str)
        return " ".join(str(getattr(item, "text", item)) for item in (getattr(result, "content", None) or []))

    @classmethod
    def _decode(cls, result):
        structured = getattr(result, "structuredContent", None)
        if structured is not None: return structured
        text = cls._text(result).strip()
        if not text: return {}
        try: return json.loads(text)
        except json.JSONDecodeError: return {"result": text}

    async def _call(self, name, args):
        async def invoke(session): return await session.call_tool(name, arguments=args or {})
        result = await self._session_call(f"call_tool({name})", invoke)
        if getattr(result, "isError", False): return {"error": self._text(result)}
        return self._decode(result)

    def call_tool(self, name, args):
        return self._sync(self._call(str(name), args if isinstance(args, dict) else {}))

    async def _list_tools(self):
        async def invoke(session): return await session.list_tools()
        result = await self._session_call("list_tools", invoke)
        return [tool.model_dump() if hasattr(tool, "model_dump") else dict(tool) for tool in result.tools]

    def list_tools(self):
        if self._tool_cache is None:
            self._tool_cache = self._sync(self._list_tools())
        return self._tool_cache
