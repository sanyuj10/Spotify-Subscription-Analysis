"""Streamlit entry point for the subscription analytics workspace."""
import os

import pandas as pd

from openai import OpenAI, OpenAIError
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from analytics import CHARTS, QUESTIONS, SCENARIO_INPUTS, execute, what_if
from assistant import ask, demo, inr
from dashboard import ASSETS, BLUE, GREEN, chart, heading, show_dashboard
from generate import DB, build

st.set_page_config(page_title="Subscription Analytics", page_icon="◉", layout="wide")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEMO_GROUPS = {
    "Revenue": {"overview": "March revenue drop", "bridge": "Cash bridge", "plans": "Plan performance",
                "arppu": "Cash per subscriber"},
    "Payments": {"failures": "Failed renewals", "promotions": "Promotional discounts"},
    "Audience": {"trials": "Trial conversions", "switches": "Plan changes", "activity": "Listener activity",
                 "cancellations": "Cancellations"},
}
NAVIGATION = {
    "Dashboard": ":material/dashboard:",
    "Ask a question": ":material/forum:",
    "What-if": ":material/tune:",
}
SCENARIOS = {
    "Recover renewals": "Recover failed renewals",
    "Reduce discounts": "Reduce discounts on paid bills",
}


@st.cache_resource
def ensure_data():
    if not DB.exists():
        build()


@st.cache_data
def monthly_data():
    return execute("overview", "2025-01", "2025-06").table


def setting(name, default=None):
    value = os.getenv(name)
    if value:
        return value
    try:
        return st.secrets.get(name, default)
    except FileNotFoundError:
        return default


def run_question(question):
    for metric, example in QUESTIONS.items():
        if question.casefold().rstrip("?") == example.casefold().rstrip("?"):
            return demo(metric)

    gemini_key = setting("GEMINI_API_KEY")
    if gemini_key:
        model = setting("GEMINI_MODEL", "gemini-3.1-flash-lite")
        with OpenAI(api_key=gemini_key, base_url=GEMINI_URL, timeout=30.0, max_retries=2) as client:
            return ask(question, model=model, client=client)
    return ask(question, api_key=setting("OPENAI_API_KEY"), model=setting("OPENAI_MODEL", "gpt-4.1-mini"))


def show_evidence(item, turn):
    label = next(group[item.metric] for group in DEMO_GROUPS.values() if item.metric in group)
    st.caption(f"{label} · {item.start} to {item.end} · India")
    x, y, kind = CHARTS[item.metric]
    frame = item.table
    if item.metric == "bridge":
        frame = frame[frame.component != "Net cash change"]
    if not frame.empty:
        plot = px.line if kind == "line" else px.bar
        figure = plot(frame, x=x, y=y, color_discrete_sequence=[GREEN])
        if kind == "line":
            figure.update_traces(mode="lines+markers")
        chart(f"{label} · {item.start} to {item.end}", figure,
              chart_key=f"chat-{turn}-{item.metric}-{item.start}-{item.end}",
              currency=y.endswith("_inr"), y_axis=y.replace("_", " ").removesuffix(" inr").capitalize())
    with st.expander("Result table and SQL"):
        st.dataframe(item.table, hide_index=True, width="stretch")
        st.code(item.sql, language="sql")


def show_navigation():
    st.html(ASSETS / "dashboard.css")
    with st.container(key="workspace-dock"):
        heading()
        return st.segmented_control(
            "Workspace navigation", list(NAVIGATION),
            default="Dashboard", label_visibility="collapsed", key="workspace-nav",
            format_func=lambda label: f"{NAVIGATION[label]} {label}",
        )


def show_assistant():
    st.subheader("Ask a question")
    st.caption("Ask a standalone question about revenue, billing or audience activity. Demo questions work offline.")
    history = st.session_state.setdefault("chat_turns", [])
    submitted_question = None
    demo_metric = None
    main, library = st.columns([8, 4], gap="medium")
    with main:
        with st.container(border=True):
            submitted_question = st.chat_input(
                "Ask about subscriptions, payments or listeners…",
                max_chars=2000, key="analytics-chat-input",
            )
        transcript = st.container(key="analytics-transcript", border=True)
    with library:
        with st.container(border=True):
            st.markdown("### Example questions")
            group = st.segmented_control("Demo category", list(DEMO_GROUPS), default="Revenue",
                                         key="demo-category")
            for metric, label in DEMO_GROUPS[group or "Revenue"].items():
                if st.button(label, key=f"demo-{metric}", width="stretch",
                             icon=":material/arrow_outward:", help=QUESTIONS[metric]):
                    submitted_question = QUESTIONS[metric]
                    demo_metric = metric
        if history and st.button("Clear chat", icon=":material/delete_sweep:", width="stretch"):
            history.clear()

    with transcript:
        if submitted_question and submitted_question.strip():
            question = submitted_question.strip()
            with st.spinner("Checking the subscription data…"):
                try:
                    answer = demo(demo_metric) if demo_metric else run_question(question)
                    history.append((question, answer, None))
                except OpenAIError as exc:
                    status = getattr(exc, "status_code", None)
                    error = f"AI request failed ({status or type(exc).__name__}). Retry or select an offline example."
                    history.append((question, None, error))
            del history[:-12]

        if not history:
            with st.chat_message("assistant", avatar=":material/graphic_eq:"):
                st.markdown(
                    "**Subscription analyst**  \n"
                    "Compare monthly revenue, find failed payment amounts, or explore listener activity "
                    "between January and June 2025. Select an example to see the answer and the data behind it."
                )

        for turn in range(len(history) - 1, -1, -1):
            question, answer, error = history[turn]
            with st.chat_message("user"):
                st.text(question)
            with st.chat_message("assistant", avatar=":material/graphic_eq:"):
                if error:
                    st.error(error)
                    continue
                st.markdown(answer.text)
                if answer.evidence:
                    with st.expander("Inspect query evidence", expanded=turn == len(history) - 1):
                        seen = set()
                        for item in answer.evidence:
                            key = (item.metric, item.start, item.end)
                            if key not in seen:
                                show_evidence(item, turn)
                                seen.add(key)


def show_scenarios(monthly):
    st.subheader("What-if simulator")
    st.caption("Estimate how one billing improvement changes collected cash.")
    scenario_layout = st.container(key="scenario-layout")
    controls, results = scenario_layout.columns([5, 7], gap="medium")
    labels = monthly.month.dt.strftime("%b").tolist()

    with controls:
        with st.container(border=True, key="scenario-manager"):
            st.markdown("### Scenario manager")
            choice = st.segmented_control(
                "Scenario", list(SCENARIOS), default="Recover renewals", key="scenario-choice",
                help="Recover renewals adds a share of unpaid renewal value. Reduce discounts adds back a share of discounts on paid bills.",
            )
            scenario = SCENARIOS[choice or "Recover renewals"]
            month = st.segmented_control(
                "Base month", labels, default=labels[2], key="scenario-month",
                help="Choose the 2025 month used for the baseline and projected cash KPIs.",
            )
            index = labels.index(month or labels[2])
            preset = st.segmented_control(
                "Adjustment", ["10%", "25%", "50%", "75%", "Custom"], default="25%", key="scenario-adjustment",
                help="Apply this percentage to the eligible unpaid amount or paid discounts. Custom enables any value from 0% to 100%.",
            )
            adjustment = (st.slider("Custom adjustment (%)", 0, 100, 25)
                          if preset == "Custom" else int((preset or "25%").rstrip("%")))
            if scenario == "Recover failed renewals":
                assumption = ("Assumes renewals are recovered in the selected month at their discounted due amount. "
                              "Billing mix, pricing, demand and first-charge failures stay fixed.")
            else:
                assumption = ("Assumes discounts on paid bills are reduced without changing demand, billing mix "
                              "or payment success. Failed bills stay fixed.")
            st.caption(assumption)

    row = monthly.iloc[index]
    uplift, projected = what_if(row, adjustment, scenario)
    base = row[SCENARIO_INPUTS[scenario]]
    with results:
        with st.container(border=True, key="scenario-projection"):
            st.markdown(f"### {row.month:%B %Y} projection")
            first, second, third = st.columns(3)
            first.metric("Baseline cash", inr(row.collected_inr))
            second.metric("Added cash", inr(uplift))
            third.metric("Projected cash", inr(projected))
            st.caption(f"{adjustment}% of {inr(base)} eligible value adds {inr(uplift)} to baseline collections.")

    comparison = pd.DataFrame(
        [(item.month, item.collected_inr, *what_if(item, adjustment, scenario))
         for _, item in monthly.iterrows()],
        columns=["Month", "Baseline cash", "Added cash", "Projected cash"],
    )
    fig = go.Figure()
    for key, color, dash, symbol in (
        ("Baseline cash", BLUE, "dash", "square"),
        ("Projected cash", GREEN, "solid", "circle"),
    ):
        fig.add_scatter(
            name=key, x=comparison["Month"], y=comparison[key], mode="lines+markers",
            line=dict(color=color, dash=dash, width=2.5), marker=dict(symbol=symbol, size=8),
            hovertemplate="%{x|%B %Y}<br>₹%{y:,.2f}<extra>%{fullData.name}</extra>",
        )
    fig.add_vline(x=row.month.timestamp() * 1000, line_dash="dot", line_color="#888895")
    fig.update_xaxes(tickvals=comparison["Month"], tickformat="%b")
    if adjustment == 0 or (comparison["Added cash"] == 0).all():
        fig.data[1].visible = "legendonly"
    with results:
        chart(
            "Scenario comparison by month", fig, currency=True, data=comparison,
            caption=f"The same {adjustment}% adjustment is applied independently to each month. "
                    f"The dotted marker identifies {row.month:%B %Y}.",
            y_axis="Cash collected (INR)",
        )
    with st.expander("SQL for selected month"):
        month_key = row.month.strftime("%Y-%m")
        st.code(execute("overview", month_key, month_key).sql, language="sql")


ensure_data()
page = show_navigation()
with st.container(key="workspace-body"):
    if page == "Ask a question":
        show_assistant()
    elif page == "What-if":
        show_scenarios(monthly_data())
    else:
        show_dashboard(monthly_data())
