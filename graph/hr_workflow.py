"""LangGraph state-graph assembly connecting the HR assistant nodes."""

from __future__ import annotations

from typing import Callable

from langgraph.graph import END, START, StateGraph

from config import Settings, load_settings
from llm.llm_provider import GroqClient
from nodes.node_builder import build_nodes
from tools.tool_registry import ToolBundle, create_all_tools


def build_hr_workflow(
    tools: ToolBundle | None = None,
    settings: Settings | None = None,
    llm_factory: Callable[[], GroqClient] | None = None,
):
    """Compile and return the LangGraph workflow for the Lumen HR assistant."""
    cfg = settings or load_settings()
    bundle = tools or create_all_tools()
    nodes = build_nodes(tools=bundle, settings=cfg, llm_factory=llm_factory)

    graph = StateGraph(dict)
    graph.add_node("classer", nodes["classer"])
    graph.add_edge(START, "classer")

    for node_name in ("question", "action", "hors"):
        graph.add_node(node_name, nodes[node_name])
        graph.add_edge(node_name, END)

    graph.add_conditional_edges(
        "classer",
        lambda state: state["route"],
        {"question": "question", "action": "action", "hors": "hors"},
    )
    return graph.compile()
