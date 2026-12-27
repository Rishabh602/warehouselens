import streamlit as st
import sys
import os
from dotenv import load_dotenv
import plotly.express as px
import pandas as pd


# -----------------------------
# Project path setup
# -----------------------------

current_dir = os.path.dirname(__file__)

src_path = os.path.abspath(
    os.path.join(current_dir, "../src")
)

sys.path.insert(0, src_path)


# -----------------------------
# Import project engines
# -----------------------------

from copilot import ask_copilot
from llm_engine import PROVIDER
from data_loader import load_kpi_data
from tool_engine import higher_is_better

from kpi_engine import (
    get_top_performers,
    get_bottom_performers
)

from benchmark_engine import benchmark_kpi_summary


from visualization_engine import (
    create_top_performer_chart,
    create_bottom_performer_chart,
    create_benchmark_chart
)


# -----------------------------
# Environment setup
# -----------------------------

load_dotenv()


# -----------------------------
# Page config
# -----------------------------

st.set_page_config(
    page_title="WarehouseLens - A GenAI copilot",
    layout="wide"
)


# -----------------------------
# Header
# -----------------------------

st.title("WarehouseLens - A GenAI copilot")
st.caption("Demo only. All data and documents are synthetic. No company or personal data, and no live system connections.")


# -----------------------------
# App overview
# -----------------------------

st.markdown(
    """
    This GenAI-powered warehouse operations copilot helps leaders investigate KPI performance,
    identify anomalies, benchmark operations, retrieve SOP guidance, and generate recommended
    actions using natural language.
    """
)

st.info(
    "Business problem: Warehouse leaders often need fast answers across distribution centers, "
    "managers, teams, shifts, and employees. This copilot converts warehouse KPI data into "
    "business-ready operational insights."
)

st.caption(
    "In testing across 20 test cases, warehouse issue assessment time was about 50% lower than the "
    "manual workflow (timed manual and answer times, estimated checking time, synthetic data)."
)


# -----------------------------
# Demo explanation
# -----------------------------

with st.expander("Understanding the Demo Questions, KPIs, and Data"):

    st.markdown(
        """
        ### Warehouse Structure

        - **DC_ID** → Warehouse / distribution center
        - **DC_Manager** → Manager responsible for warehouse operations
        - **Team_Leader** → Supervises warehouse teams
        - **Team** → Operational team group
        - **Shift** → Morning / Evening / Night shift
        - **Employee_ID** → Individual warehouse employee

        ### KPI Definitions

        - **PickRate** → Picking productivity and speed
        - **CasePickRate** → Cases picked per productive hour
        - **ReplenishmentRate** → Replenishment productivity
        - **Overtime_pct** → Overtime percentage
        - **IdleTime_pct** → Non-productive idle time
        - **OnTaskTime_pct** → Productive working time
        - **InventoryAccuracy_pct** → Inventory accuracy
        - **PickingErrorRate_pct** → Picking errors
        - **OnTimeShipment_pct** → On-time shipment performance
        - **Absenteeism_pct** → Absenteeism rate
        - **SafetyIncidents** → Safety issue count
        - **EquipmentDowntime_Min** → Equipment downtime minutes
        - **CapacityUtilization_pct** → Warehouse capacity utilization

        ### Example Questions

        - Show top 5 employees by ReplenishmentRate
        - Show overtime trend across shifts
        - Tell 3 lowest performing warehouses by PickRate
        - Which team leader has the most anomalies?
        """
    )


# -----------------------------
# Load data
# -----------------------------

@st.cache_data
def load_data():
    return load_kpi_data()


with st.spinner("Loading WarehouseLens demo data..."):
    df = load_data()


# Detect available week column once
if "Week_Number" in df.columns:
    week_column = "Week_Number"
elif "Week" in df.columns:
    week_column = "Week"
else:
    week_column = None


# -----------------------------
# Sidebar filters
# -----------------------------

st.subheader("Analysis Controls")

control_col1, control_col2, control_col3 = st.columns(3)

with control_col1:
    group_by = st.selectbox(
        "Select analysis level",
        ["DC_ID", "DC_Manager", "Team_Leader", "Team", "Shift", "Employee_ID", "Country", "Region"]
    )

with control_col2:
    kpi = st.selectbox(
        "Select KPI",
        [
            "PickRate", "CasePickRate", "ReplenishmentRate",
            "IdleTime_pct", "OnTaskTime_pct", "Overtime_pct",
            "InventoryAccuracy_pct", "PickingErrorRate_pct",
            "OnTimeShipment_pct", "Absenteeism_pct", "SafetyIncidents",
            "EquipmentDowntime_Min", "CapacityUtilization_pct"
        ]
    )

with control_col3:
    n = st.slider(
        "Top/Bottom N",
        min_value=2,
        max_value=20,
        value=5
    )


# -----------------------------
# Executive dashboard
# -----------------------------

# -----------------------------
# Executive dashboard
# -----------------------------

st.subheader("Executive Dashboard")

st.caption(
    "Use the sidebar to change the KPI shown in the dashboard and visual overview."
)

m1, m2, m3, m4 = st.columns(4)

m1.metric("KPI Records", len(df))
m2.metric("Warehouses", df["DC_ID"].nunique())
m3.metric("Employees", df["Employee_ID"].nunique())
m4.metric(
    f"Average {kpi}",
    round(df[kpi].mean(), 2)
)


# -----------------------------
# KPI Visual Overview
# -----------------------------

st.subheader("KPI Visual Overview")

# "Top" means best: for KPIs where lower is better (e.g. overtime), that is the lowest values
if higher_is_better(kpi):
    rank_best, rank_worst = get_top_performers, get_bottom_performers
else:
    rank_best, rank_worst = get_bottom_performers, get_top_performers

top_df = rank_best(kpi=kpi, group_by=group_by, n=n)
bottom_df = rank_worst(kpi=kpi, group_by=group_by, n=n)

viz_tab1, viz_tab2, viz_tab3 = st.tabs(
    [
        "Top / Bottom Performance",
        "Weekly Trend",
        "Benchmark Snapshot"
    ]
)


with viz_tab1:

    st.caption(f"Top = best. For {kpi}, {'higher' if higher_is_better(kpi) else 'lower'} is better.")

    chart_col1, chart_col2 = st.columns(2)

    with chart_col1:
        fig_top = create_top_performer_chart(
            top_df=top_df,
            group_by=group_by,
            kpi=kpi,
            n=n
        )

        st.plotly_chart(
            fig_top,
            width="stretch",
            key="dashboard_top_chart"
        )

    with chart_col2:
        fig_bottom = create_bottom_performer_chart(
            bottom_df=bottom_df,
            group_by=group_by,
            kpi=kpi,
            n=n
        )

        st.plotly_chart(
            fig_bottom,
            width="stretch",
            key="dashboard_bottom_chart"
        )


with viz_tab2:

    if week_column is not None:

        dashboard_trend_df = (
            df
            .groupby(week_column)[kpi]
            .mean()
            .reset_index()
            .sort_values(week_column)
        )

        fig_dashboard_trend = px.line(
            dashboard_trend_df,
            x=week_column,
            y=kpi,
            markers=True,
            title=f"{kpi} Weekly Trend"
        )

        st.plotly_chart(
            fig_dashboard_trend,
            width="stretch",
            key="dashboard_weekly_trend_chart"
        )

    else:
        st.warning("Week column is not available in the dataset.")


with viz_tab3:

    benchmark_df_light = benchmark_kpi_summary(
        group_by=group_by,
        kpi=kpi
    )

    if "Benchmark_Status" in benchmark_df_light.columns:

        fig_benchmark = create_benchmark_chart(
            benchmark_df=benchmark_df_light,
            kpi=kpi
        )

        st.plotly_chart(
            fig_benchmark,
            width="stretch",
            key="dashboard_benchmark_chart"
        )

    else:
        st.warning("Benchmark_Status column not found.")


# -----------------------------
# Copilot section
# -----------------------------

st.subheader("Ask the Copilot")

st.markdown(
    """
    Ask questions about warehouse performance, productivity, anomalies,
    trends, managers, teams, shifts, and employees.

    **You can type your own question or click one of the example questions below.**
    """
)

st.info(
    """
    Examples:

    • Which 3 warehouses have the worst overtime?

    • Why is DC003 underperforming?

    • What is the acceptable idle time threshold?

    • Show overtime trend across shifts
    """
)


if "selected_question" not in st.session_state:
    st.session_state.selected_question = ""


col1, col2, col3 = st.columns(3)

with col1:
    if st.button("Worst Warehouses by Overtime"):
        st.session_state.selected_question = (
            "Which 3 warehouses have the worst overtime?"
        )

with col2:
    if st.button("Why is DC003 Underperforming?"):
        st.session_state.selected_question = (
            "Why is DC003 underperforming?"
        )

with col3:
    if st.button("Idle Time Threshold (SOP)"):
        st.session_state.selected_question = (
            "What is the acceptable idle time threshold?"
        )


question = st.text_input(
    "Ask your warehouse KPI question:",
    value=st.session_state.selected_question,
    placeholder="Example: Show overtime trend across shifts"
)


if "chat_history" not in st.session_state:
    st.session_state.chat_history = []


# -----------------------------
# Run copilot
# -----------------------------

# Recent turns sent to the LLM so follow-up questions ("compare that with...") work
if "llm_history" not in st.session_state:
    st.session_state.llm_history = []


# Draw a chart for a tool result when the result suits one
def show_chart(step):
    tool, args, result = step["tool"], step["args"], step["result"]
    data = pd.DataFrame(result) if isinstance(result, list) and result else None

    if data is not None and tool in ("best_performers", "worst_performers"):
        st.plotly_chart(create_top_performer_chart(data, args["group_by"], args["kpi"], len(data))
                        .update_layout(title=f"{args['kpi']} by {args['group_by']}"), width="stretch")
    elif data is not None and tool == "kpi_trend":
        st.plotly_chart(px.line(data, x="Week", y=args["kpi"], color=args.get("group_by"), markers=True,
                                title=f"{args['kpi']} weekly trend"), width="stretch")
    elif data is not None and tool == "anomaly_counts":
        st.plotly_chart(px.bar(data.head(10), x=args["group_by"], y="Anomaly_Count", text="Anomaly_Count",
                               title=f"Anomalies by {args['group_by']}"), width="stretch")


# List every tool the copilot ran, with its arguments and the data it returned
def show_data(steps):
    with st.expander(f"Data behind the answer ({len(steps)} tool calls)"):
        for step in steps:
            arguments = ", ".join(f"{key}={value}" for key, value in step["args"].items())
            st.markdown(f"**{step['tool']}**({arguments})")
            if isinstance(step["result"], list) and step["result"]:
                st.dataframe(pd.DataFrame(step["result"]), width="stretch")
            else:
                st.write(step["result"])


if st.button("Ask Copilot"):

    if question.strip() == "":
        st.warning("Please enter a question.")

    else:

        with st.spinner("The copilot is choosing the analysis and reading the data..."):
            try:
                reply = ask_copilot(question, history=st.session_state.llm_history[-6:])
            except Exception as error:
                # Error type + short code (e.g. insufficient_quota) only: provider error texts can contain account details
                code = getattr(error, "code", None)
                st.error(f"The AI model ({PROVIDER}) is not available right now "
                         f"({type(error).__name__}{': ' + str(code) if code else ''}). Please try again in a minute.")
                st.stop()

        st.subheader("AI Answer")
        st.markdown(reply["answer"])

        if reply["steps"]:
            st.subheader("How the copilot got this")
            for step in reply["steps"]:
                show_chart(step)
            show_data(reply["steps"])

        st.session_state.llm_history += [
            {"role": "user", "content": question},
            {"role": "assistant", "content": reply["answer"] or ""}
        ]
        st.session_state.chat_history.append(
            {
                "question": question,
                "answer": reply["answer"]
            }
        )


# -----------------------------
# Conversation history
# -----------------------------

if st.session_state.chat_history:

    with st.expander("Conversation History"):

        for chat in st.session_state.chat_history:
            st.markdown(f"**You:** {chat['question']}")
            st.markdown(f"**Copilot:** {chat['answer']}")
            st.markdown("---")



# -----------------------------
# DC briefing (multi-agent, CrewAI)
# -----------------------------

st.subheader("DC Briefing (multi-agent)")
st.write(
    "Three AI agents write a one-page briefing for one warehouse: a Performance Analyst checks every KPI "
    "against its benchmark, an SOP Advisor finds the recommended actions, and a Briefing Writer combines them. "
    "All numbers come from Python, not from the AI."
)

dc_choice = st.selectbox("Warehouse", sorted(df["DC_ID"].unique()), key="briefing_dc")

if st.button("Generate briefing"):
    with st.spinner("Three agents are working on the briefing (about 30-40 seconds)..."):
        try:
            # Imported here: loading CrewAI takes ~15 s and the dashboard should not wait for it
            from briefing_crew import run_briefing
            briefing = run_briefing(dc_choice)
        except Exception as error:
            # Error type + short code only: provider error texts can contain account details
            code = getattr(error, "code", None)
            st.error(f"The briefing could not be generated ({type(error).__name__}{': ' + str(code) if code else ''}). "
                     "Please try again in a minute.")
            st.stop()

    st.markdown(briefing["briefing"])
    with st.expander("How the agents built it"):
        for step in briefing["steps"]:
            st.markdown(f"**{step['agent']}**")
            st.markdown(step["output"])
            st.markdown("---")
        st.markdown("**KPI facts from Python (the only source of numbers)**")
        st.dataframe(pd.DataFrame(briefing["facts"]), width="stretch")


# -----------------------------
# Agent network (orchestrator)
# -----------------------------

st.subheader("Agent Network")
st.write(
    "An orchestrator sends each request to the right agent. For an action request it investigates, "
    "proposes one action from the business rules, and waits for your approval. Nothing is sent anywhere."
)

# Plain names for the KPI columns, used in the proposal
KPI_NAMES = {
    "PickRate": "Pick rate", "CasePickRate": "Case pick rate", "ReplenishmentRate": "Replenishment rate",
    "OnTaskTime_pct": "On-task time", "LaborHours": "Labor hours", "LaborCost_EUR": "Labor cost (EUR)",
    "OrdersProcessed": "Orders processed", "UnitsProcessed": "Units processed", "Overtime_pct": "Overtime (%)",
    "IdleTime_pct": "Idle time (%)", "InventoryAccuracy_pct": "Inventory accuracy (%)",
    "PickingErrorRate_pct": "Picking error rate (%)", "OnTimeShipment_pct": "On-time shipment (%)",
    "Absenteeism_pct": "Absenteeism (%)", "SafetyIncidents": "Safety incidents",
    "EquipmentDowntime_Min": "Equipment downtime (min)", "CapacityUtilization_pct": "Capacity utilization (%)",
}


def use_example(text):
    st.session_state.network_request = text
    st.session_state.network_go = True


st.caption("Try an example: what should we do about a warehouse?")
for column, dc in zip(st.columns(3), ["DC003", "DC006", "DC001"]):
    column.button(f"Fix {dc}", key=f"example_{dc}", width="stretch",
                  on_click=use_example, args=(f"What should we do about {dc}?",))

network_request = st.text_input("What do you need?", placeholder="Example: What should we do about DC003?",
                                key="network_request")

run_clicked = st.button("Run agent network")
if (st.session_state.pop("network_go", False) or run_clicked) and network_request.strip():
    st.session_state.pop("network_result", None)
    with st.spinner("The agents are working..."):
        try:
            from orchestrator import run_request
            st.session_state.network_result = run_request(network_request)
        except Exception as error:
            code = getattr(error, "code", None)
            st.error(f"The agent network is not available right now "
                     f"({type(error).__name__}{': ' + str(code) if code else ''}). Please try again in a minute.")

network_result = st.session_state.get("network_result")
if network_result:
    if network_result["waiting"]:
        proposal = network_result["proposal"]
        kpi = KPI_NAMES.get(proposal["kpi"], proposal["kpi"])
        value, target = proposal["value"], proposal["target"]
        side = "above" if value > target else "below"
        # Percentage KPIs are compared in points; "173% above" would be hard to read
        if proposal["kpi"].endswith("_pct"):
            gap = f" ({abs(value - target):.1f} points {side})"
        else:
            gap = f" (about {abs(value - target) / target:.0%} {side})" if target else ""
        st.markdown("**✅ Check → ✅ Route: Fix → ✅ Investigate → ✅ Propose → ⏳ Your approval**")
        with st.container(border=True):
            st.markdown(f"#### {proposal['dc']}: {kpi.split(' (')[0].lower()} is {side} target")
            st.markdown(f"**{value:g}** vs target **{target:g}**{gap} · ⚠️ {proposal['status']}")
            st.markdown(f"**Proposed action**  \n{proposal['action']}  \n**Owner:** {proposal['owner']}")
            if proposal.get("causes"):
                st.markdown("**Check these first** *(not confirmed by data)*\n\n"
                            + "\n".join(f"- {c[0].upper()}{c[1:]}" for c in proposal["causes"]))
            else:
                st.write(proposal["why"])
            source = proposal.get("cause_source", "").replace(".pdf", "").replace("_", " ")
            st.caption(f"Most serious problem with an action rule. Source: rule {proposal['rule_id']}"
                       + (f", {source}" if source else ""))
            if proposal["without_rule"]:
                skipped = ", ".join(KPI_NAMES.get(k, k) for k in proposal["without_rule"])
                st.caption(f"Ranked more severe but with no action rule: {skipped}")
        approve_col, reject_col = st.columns(2)
        choice = None
        if approve_col.button("Approve"):
            choice = True
        if reject_col.button("Reject"):
            choice = False
        if choice is not None:
            from orchestrator import decide
            try:
                st.session_state.network_result = decide(network_result["thread_id"], choice)
                st.rerun()
            except ValueError as error:
                st.warning(str(error))
    else:
        st.caption(" → ".join(network_result["trace"]))
        st.markdown(network_result["answer"])

log_file = os.path.join(current_dir, "../logs/decisions.csv")
if os.path.exists(log_file):
    with st.expander("Decision log"):
        st.dataframe(pd.read_csv(log_file), width="stretch")
