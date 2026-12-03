"""Ask Claude a question through the same tools the MCP server exposes.

The app and the evaluation set both use this loop, so what gets graded is
what people use. The role is fixed by the caller before the model sees
anything, and every tool call runs under that role.
"""
import asyncio
import json
import os
from dataclasses import dataclass, field

from . import server
from .config import ROOT

DEFAULT_MODEL = os.environ.get("FIELD_ANALYTICS_MODEL", "claude-sonnet-5-5")
MAX_TURNS = 8


def skills_prompt() -> str:
    """The skills, joined, as the system prompt."""
    return "\n\n".join(p.read_text() for p in sorted((ROOT / "skills").glob("*/SKILL.md")))


def tool_specs() -> list[dict]:
    tools = asyncio.run(server.mcp.list_tools())
    return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema} for t in tools]


def run_tool(role: str, name: str, args: dict) -> dict:
    """Call one MCP tool as the given role and return its JSON result."""
    token = server.current_role.set(role)
    try:
        result = asyncio.run(server.mcp.call_tool(name, args))
    finally:
        server.current_role.reset(token)
    return json.loads(result.content[0].text)


@dataclass
class Answer:
    text: str
    calls: list[dict] = field(default_factory=list)  # each: {"tool", "args", "result"}

    @property
    def refused(self) -> bool:
        return any(c["tool"] == "query_metric" and not c["result"]["ok"] for c in self.calls)


def ask(question: str, role: str, client, model: str = DEFAULT_MODEL) -> Answer:
    """Run the tool loop until Claude gives a final answer."""
    tools, messages, calls = tool_specs(), [{"role": "user", "content": question}], []
    for _ in range(MAX_TURNS):
        reply = client.messages.create(model=model, max_tokens=1024, system=skills_prompt(), tools=tools, messages=messages)
        if reply.stop_reason != "tool_use":
            break
        messages.append({"role": "assistant", "content": reply.content})
        results = []
        for block in reply.content:
            if block.type == "tool_use":
                out = run_tool(role, block.name, dict(block.input))
                calls.append({"tool": block.name, "args": dict(block.input), "result": out})
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out)})
        messages.append({"role": "user", "content": results})
    text = " ".join(b.text for b in reply.content if b.type == "text")
    return Answer(text, calls)
