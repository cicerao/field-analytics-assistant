"""The screen people use: ask a question, get the number, see how it is defined.

Run locally:   streamlit run app/app.py
On Databricks: deploy this repository as a Databricks App. app.yaml starts this file.

With ANTHROPIC_API_KEY set, people ask in plain language and Claude answers
through the tools. Without it, the same tools sit behind a few selectors, so
the screen works with no model at all.
"""
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
import yaml  # noqa: E402

from field_analytics import assistant, fleet, metrics, usage  # noqa: E402
from field_analytics.access import Access  # noqa: E402
from field_analytics.config import ROLES_FILE  # noqa: E402

st.set_page_config(page_title="Field analytics assistant", layout="wide")

EXAMPLES = {
    "site": ["What was output per hour by shift in September?", "Which machine had the most downtime in September?"],
    "region": ["What was net sales revenue by product line in September?", "Which dealer gave the highest discount on harvesters?"],
}


def show_result(call: dict) -> None:
    """Render one query_metric call: what it covers, the chart, the rows, the definition."""
    args, out = call["args"], call["result"]
    if not out["ok"]:
        st.warning(f"Refused: {out['error']}")
        return
    result = out["result"]
    info = metrics.describe_metric(args["metric"])
    covered = next(v for k, v in result.items() if k.endswith("_covered"))
    st.caption(f"{args['metric']} in {info['unit']}, {args['start_day']} to {args['end_day']}, covering {', '.join(covered)}")
    df = pd.DataFrame(result["rows"])
    dims = [c for c in df.columns if c != "value"]
    if df.empty:
        st.info("No rows for that period.")
    elif not dims:
        st.metric(args["metric"], f"{df['value'][0]:,.2f} {info['unit']}")
    else:
        day = next((d for d in dims if d.endswith("_day")), None)
        others = [d for d in dims if d != day]
        x = day or dims[0]
        color = others[0] if day and others else (dims[1] if not day and len(dims) > 1 else None)
        if day:
            st.line_chart(df, x=x, y="value", color=color)
        else:
            st.bar_chart(df, x=x, y="value", color=color, stack=False)  # side by side: rates must not be stacked
        st.dataframe(df, hide_index=True)
    with st.expander(f"How {args['metric']} is defined"):
        st.write(f"**Definition.** {info['definition']}")
        st.write(f"**Owner.** {info['owner']}")
        for name, rule in info["rules"].items():
            st.write(f"**Rule: {name}.** {rule}")


roles = yaml.safe_load(ROLES_FILE.read_text())["roles"]
with st.sidebar:
    st.header("Who is asking")
    role = st.selectbox("Role", list(roles), help="In production the role comes from the signed in user, not from a selector.")
    access = Access.for_role(role)
    st.caption(f"Sites: {', '.join(access.sites) or 'none'}")
    st.caption(f"Regions: {', '.join(access.regions) or 'none'}")

st.title("Field analytics assistant")
ask_tab, room_tab, signal_tab = st.tabs(["Ask", "Control room", "What people ask"])
has_model = bool(os.environ.get("ANTHROPIC_API_KEY"))

with ask_tab:
    if has_model:
        scope = "site" if access.sites else "region"
        st.caption("Examples: " + "  |  ".join(EXAMPLES[scope]))
        question = st.chat_input("Ask about production or dealer sales")
        if question:
            import anthropic

            usage.record("question", role, question=question)
            with st.spinner("Reading the definitions and querying"):
                answer = assistant.ask(question, role, anthropic.Anthropic())
            st.chat_message("user").write(question)
            st.chat_message("assistant").write(answer.text)
            for call in answer.calls:
                if call["tool"] == "query_metric":
                    show_result(call)
            with st.expander("Tool calls behind this answer"):
                st.json([{"tool": c["tool"], "args": c["args"], "ok": c["result"]["ok"]} for c in answer.calls])
    else:
        st.info("No ANTHROPIC_API_KEY is set, so this screen runs without a model. The selectors below call the same tools Claude would.")
        readable = [m for m in metrics.list_metrics() if getattr(access, m["scope"] + "s")]
        if not readable:
            st.warning("This role cannot read any metric.")
        else:
            left, right = st.columns(2)
            metric = left.selectbox("Metric", [m["name"] for m in readable])
            subject = metrics.subject_of(metric)
            group_by = right.multiselect("Group by", list(subject.dimensions), default=[subject.dimensions[0]])
            days = left.date_input("Days", (date(2026, 9, 1), date(2026, 9, 30)))
            choice = right.selectbox(subject.scope.capitalize(), ["all I can read", *access.allowed(subject.scope, None)])
            if len(days) == 2:
                args = {"metric": metric, "start_day": days[0].isoformat(), "end_day": days[1].isoformat(), "group_by": group_by}
                if choice != "all I can read":
                    args[subject.scope] = choice
                show_result({"args": args, "result": assistant.run_tool(role, "query_metric", args)})

with room_tab:
    st.caption("Machine telemetry in the shape of the John Deere Operations Center API. The data is synthetic.")
    if not access.sites:
        st.warning("This role cannot read machine data.")
    else:
        day = st.date_input("Production day (06:00 to 06:00)", date(2026, 9, 30), min_value=date(2026, 9, 1), max_value=date(2026, 9, 30))
        board = pd.DataFrame(fleet.control_room(access, day.isoformat()))
        if board.empty:
            st.info("No machine reported on that day.")
        else:
            on, reported = board["engine_on_hours"].sum(), board["reported_hours"].sum()
            tiles = st.columns(4)
            tiles[0].metric("Machines reporting", len(board))
            tiles[1].metric("Engine on hours", f"{on:,.1f}")
            tiles[2].metric("Engine utilization", f"{100 * on / reported:.1f}%")
            tiles[3].metric("High severity alerts", int(board["high_severity_alerts"].sum()))
            st.caption(f"Covering {', '.join(access.sites)}. Machines that need a look come first.")
            st.dataframe(board, hide_index=True)
            st.bar_chart(board, x="machine_id", y="engine_utilization_pct", color="site")
        with st.expander("How these numbers are defined"):
            for name, rule in metrics.describe_metric("engine_utilization_pct")["rules"].items():
                st.write(f"**Rule: {name}.** {rule}")

with signal_tab:
    st.caption("From the usage log. The role is recorded, never the person, and never the rows returned.")
    summary = usage.summarize(usage.read())
    if not summary["queries"]:
        st.info("Nothing logged yet.")
    else:
        st.subheader("Most requested views")
        st.dataframe(pd.DataFrame(summary["most_requested"]), hide_index=True)
        if summary["refusals"]:
            st.subheader("Refusals")
            st.dataframe(pd.DataFrame(summary["refusals"]), hide_index=True)
        if summary["repeated_questions"]:
            st.subheader("Questions asked more than once")
            st.dataframe(pd.DataFrame(summary["repeated_questions"]), hide_index=True)
