"""Run the Groq HR agent for questions and actions."""

from llm.llm_provider import GroqAPIError
from nodes.response_schema import HRContent, format_answer
from prompts.prompt_templates import agent_prompt


def respond_to_question(state, client, mcp):
    emp = state.get("emp", "E01")
    route = state["route"]
    draft = None
    retrieved_sections = set()
    allowed = [tool for tool in mcp.list_tools()
               if tool.name != "resolve_request_draft"
               and (route == "action" or tool.name not in ("create_request_draft", "cancel_request"))]
    allowed_names = {tool.name for tool in allowed}

    def call_tool(name, args):
        nonlocal draft
        if name not in allowed_names:
            return {"error": "Cet outil n'est pas autorisé pour ce message."}
        if name in {"get_leave_balance", "list_employee_requests", "validate_request_rules",
                    "create_request_draft", "cancel_request"}:
            args = {**args, "emp_id": emp}
        if name == "create_request_draft" and draft is not None:
            return {key: value for key, value in draft.items() if key != "token"}
        if name in {"create_request_draft", "validate_request_rules"} and type(args.get("kind")) is not int:
            return {"valid": False, "error": "Le type doit être un entier égal à 1 ou 2."}
        result = mcp.call_tool(name, args)
        if name == "search_policy" and isinstance(result, list):
            retrieved_sections.update(item["section_num"] for item in result)
        if name == "create_request_draft" and isinstance(result, dict) and result.get("token"):
            draft = result
            return {key: value for key, value in result.items() if key != "token"}
        return result

    messages = [
        {"role": "system", "content": agent_prompt(emp, route, state["n"], state.get("version", 2))},
        *state.get("history", []),
        {"role": "user", "content": state["text"]},
    ]
    answer = client.run_agent_with_tools(messages, allowed, call_tool)
    if not isinstance(answer, HRContent):
        raise GroqAPIError("Format de réponse Groq invalide.")
    section = answer.section_citee if answer.section_citee in retrieved_sections else None
    result = format_answer(state, answer.reponse, section, answer.confiance,
                                      mode=f"Groq · {client.model}")
    if draft:
        result.update(draft=draft, token=draft["token"])
    return result

