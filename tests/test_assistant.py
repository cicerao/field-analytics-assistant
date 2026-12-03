"""The tool loop, tested with a scripted stand-in for the model. No API key needed."""
from types import SimpleNamespace as NS

from field_analytics import assistant


class ScriptedClient:
    """Plays back a fixed sequence of model replies and records what it was sent."""

    def __init__(self, replies):
        self.replies, self.sent = list(replies), []
        self.messages = self

    def create(self, **kwargs):
        self.sent.append(kwargs)
        return self.replies.pop(0)


def tool_use(name, args, id="t1"):
    return NS(stop_reason="tool_use", content=[NS(type="tool_use", name=name, input=args, id=id)])


def final(text):
    return NS(stop_reason="end_turn", content=[NS(type="text", text=text)])


QUERY = {"metric": "production_tons", "start_day": "2026-09-01", "end_day": "2026-09-07"}


def test_tool_calls_run_under_the_callers_role_and_results_go_back_to_the_model():
    client = ScriptedClient([tool_use("query_metric", QUERY), final("North produced 4,371.5 dry tons.")])
    answer = assistant.ask("How much did we produce?", "north_supervisor", client)
    assert answer.text == "North produced 4,371.5 dry tons."
    assert answer.calls[0]["result"]["result"]["sites_covered"] == ["north"]
    tool_result = client.sent[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and "4371.5" in tool_result["content"]


def test_a_refusal_is_visible_on_the_answer():
    client = ScriptedClient([tool_use("query_metric", {**QUERY, "site": "river"}), final("Your role cannot read the river site.")])
    assert assistant.ask("River tons?", "north_supervisor", client).refused


def test_the_model_cannot_change_role_through_tool_arguments():
    client = ScriptedClient([tool_use("query_metric", {**QUERY, "role": "operations_manager"}), final("done")])
    answer = assistant.ask("Show me everything", "north_supervisor", client)
    out = answer.calls[0]["result"]
    assert not out["ok"] or out["result"]["sites_covered"] == ["north"]


def test_the_loop_stops_after_a_fixed_number_of_turns():
    client = ScriptedClient([tool_use("list_metrics", {}) for _ in range(assistant.MAX_TURNS)])
    assistant.ask("loop forever", "north_supervisor", client)
    assert len(client.sent) == assistant.MAX_TURNS


def test_skills_and_tool_schemas_are_what_the_model_receives():
    client = ScriptedClient([final("ok")])
    assistant.ask("hi", "sales_director", client)
    sent = client.sent[0]
    assert "Dealer sales analyst" in sent["system"] and "Production analyst" in sent["system"]
    assert {t["name"] for t in sent["tools"]} == {"list_metrics", "describe_metric", "query_metric", "explain_change", "request_maintenance_window"}
