"""Unit tests for the Groq client factory, validation, and workflow injection."""

from __future__ import annotations

import unittest

from config import Settings
from graph.hr_workflow import build_hr_workflow
from llm.llm_provider import GroqClient, MissingAPIKeyError, create_groq_client
from tools.tool_registry import create_all_tools


class _FakeGroqClient(GroqClient):
    """Stub replacing live Groq network calls in unit tests."""

    def __init__(self, payload: str) -> None:
        self.model = "llama-3.1-8b-instant"
        self.temperature = 0.0
        self.max_tokens = 512
        self.timeout = 30
        self.max_retries = 0
        self._payload = payload

    def _call_json(self, system_prompt: str, user_prompt: str) -> str:
        return self._payload


def _settings(**overrides) -> Settings:
    defaults = dict(
        groq_api_key="your_groq_api_key_here",
        groq_model="llama-3.1-8b-instant",
        judge_model="openai/gpt-oss-120b",
        groq_temperature=0.0,
        groq_max_tokens=512,
        groq_timeout=30,
        prompt_version=2,
        langsmith_api_key=None,
        langsmith_project="assistant-rh-sujet9",
        database_path=":memory:",
        bind_host="127.0.0.1",
        port=8080,
        rh_employee_password="emp",
        rh_admin_password="adm",
        rh_api_key="key",
    )
    defaults.update(overrides)
    return Settings(**defaults)


class GroqClientTests(unittest.TestCase):
    def test_placeholder_key_rejected(self) -> None:
        cfg = _settings(groq_api_key="your_groq_api_key_here")
        self.assertFalse(cfg.groq_configured)
        with self.assertRaises(MissingAPIKeyError):
            create_groq_client(settings=cfg)

    def test_direct_mode_with_stubbed_groq(self) -> None:
        tools = create_all_tools()
        cfg = _settings(groq_api_key="gsk_valid_dummy_key")
        fake_json = (
            '{"reponse": "Le plafond des repas est de 22 euros par personne et par repas, '
            'boissons sans alcool comprises.", "section_citee": 3, "confiance": 0.95}'
        )
        workflow = build_hr_workflow(
            tools=tools,
            settings=cfg,
            llm_factory=lambda: _FakeGroqClient(fake_json),
        )
        result = workflow.invoke({"q": "Quel plafond repas ?", "use_llm": True, "version": 2, "rag": False})
        self.assertIn("22 euros", result["reponse"])
        self.assertEqual(result["section_citee"], 3)

    def test_rag_mode_with_stubbed_groq(self) -> None:
        tools = create_all_tools()
        cfg = _settings(groq_api_key="gsk_valid_dummy_key")
        workflow = build_hr_workflow(
            tools=tools,
            settings=cfg,
            llm_factory=lambda: _FakeGroqClient('{"choix": "A"}'),
        )
        result = workflow.invoke({"q": "Quel plafond repas ?", "use_llm": True, "version": 2, "rag": True})
        self.assertIn("22 euros", result["reponse"])
        self.assertTrue(result["rag"])

    def test_markdown_code_fence_json_parsed(self) -> None:
        client = _FakeGroqClient('```json\n{"choix": "YES"}\n```')
        self.assertEqual(client.choose_option("Check?", ["YES", "NO"]), "YES")


if __name__ == "__main__":
    unittest.main()
