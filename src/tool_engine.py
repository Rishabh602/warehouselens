# Import KPI Engine functions
from kpi_engine import (
    get_top_performers,
    get_bottom_performers,
    compare_performance,
    get_kpi_trend
)

# Import Anomaly Engine function and the list of KPIs it checks
from anomaly_engine import get_anomaly_counts, ANOMALY_KPIS

# Import SOP search (RAG retrieval)
from rag_engine import retrieve_context

# Import Benchmark Engine functions
from benchmark_engine import (
    build_benchmark_rules,
    benchmark_kpi_summary,
    get_at_risk_entities
)

# Import Recommendation Engine functions
from recommendation_engine import (
    get_priority_recommendations
)


# Is a high value good for this KPI? Read from the benchmark file, not left to the LLM
# (gpt-4o-mini answered "worst overtime" with the lowest overtime when it had to work this out itself)
def higher_is_better(kpi):
    return build_benchmark_rules().get(kpi, {}).get("comparison") != "lower"


# Tool: the N BEST entities for a KPI (highest values, or lowest for lower-is-better KPIs)
def best_performers_tool(kpi, group_by, n):
    rank = get_top_performers if higher_is_better(kpi) else get_bottom_performers
    return rank(kpi=kpi, group_by=group_by, n=n).to_dict(orient="records")


# Tool: the N WORST entities for a KPI (lowest values, or highest for lower-is-better KPIs)
def worst_performers_tool(kpi, group_by, n):
    rank = get_bottom_performers if higher_is_better(kpi) else get_top_performers
    return rank(kpi=kpi, group_by=group_by, n=n).to_dict(orient="records")


# Tool: compare selected entities across selected KPIs
def compare_performance_tool(group_by, selected_values, kpis):
    # Call KPI Engine and convert result to JSON-friendly records
    result = compare_performance(
        group_by=group_by,
        selected_values=selected_values,
        kpis=kpis
    )
    return result.to_dict(orient="records")


# Tool: classify selected KPI against benchmark thresholds
def benchmark_summary_tool(group_by, kpi):
    # Call Benchmark Engine and convert result to JSON-friendly records
    result = benchmark_kpi_summary(group_by=group_by, kpi=kpi)
    return result.to_dict(orient="records")


# Tool: return Warning/Critical entities for selected KPI
def at_risk_entities_tool(group_by, kpi):
    # Call Benchmark Engine and convert result to JSON-friendly records
    result = get_at_risk_entities(group_by=group_by, kpi=kpi)
    return result.to_dict(orient="records")


# Tool: return highest-priority recommendations
def priority_recommendations_tool(group_by, kpis):
    # Call Recommendation Engine and convert result to JSON-friendly records
    result = get_priority_recommendations(group_by=group_by, kpis=kpis)
    return result.to_dict(orient="records")


# Tool: weekly trend of a KPI, optionally one line per hierarchy value
def kpi_trend_tool(kpi, group_by=None, value=None):
    trend = get_kpi_trend(kpi=kpi, group_by=group_by)
    if group_by and value:
        trend = trend[trend[group_by] == value]
    return trend.to_dict(orient="records")


# Tool: the top problems of one warehouse
def investigate_dc_tool(dc_id):
    from briefing_crew import dc_top_problems  # imported here: briefing_crew imports this module
    return dc_top_problems(dc_id)["top_problems_most_severe_first"]


# Tool: number of benchmark breaches (anomalies) per entity across all monitored KPIs
def anomaly_counts_tool(group_by):
    return get_anomaly_counts(group_by=group_by, kpis=ANOMALY_KPIS).to_dict(orient="records")


# Tool: search the SOP / KPI handbook PDFs and return the most relevant passages
def search_sop_tool(query):
    # 5, not 3: the Benchmark Guide repeats the same rule text per KPI and can fill the first places
    return retrieve_context(question=query, k=5)


# Central registry of all callable tools
TOOL_REGISTRY = {
    "kpi_trend": kpi_trend_tool,
    "investigate_dc": investigate_dc_tool,
    "anomaly_counts": anomaly_counts_tool,
    "search_sop": search_sop_tool,
    "best_performers": best_performers_tool,
    "worst_performers": worst_performers_tool,
    "compare_performance": compare_performance_tool,
    "benchmark_summary": benchmark_summary_tool,
    "at_risk_entities": at_risk_entities_tool,
    "priority_recommendations": priority_recommendations_tool
}


# Execute a tool by name with provided parameters
def run_tool(tool_name, **kwargs):
    # Validate that requested tool exists
    if tool_name not in TOOL_REGISTRY:
        raise ValueError(f"Unknown tool: {tool_name}")

    # Get the selected tool function
    tool_function = TOOL_REGISTRY[tool_name]

    # Run the selected tool with user/LLM-provided parameters
    return tool_function(**kwargs)


# Run quick tests only when this file is executed directly
if __name__ == "__main__":
    # Test direction-aware ranking: worst overtime must be the HIGHEST Overtime_pct
    worst = run_tool("worst_performers", kpi="Overtime_pct", group_by="DC_ID", n=3)
    best = run_tool("best_performers", kpi="Overtime_pct", group_by="DC_ID", n=3)
    assert worst[0]["Overtime_pct"] > best[0]["Overtime_pct"], "worst overtime should be the highest"
    print("Worst 3 DCs by overtime:", [(r["DC_ID"], round(r["Overtime_pct"], 1)) for r in worst])

    # Higher-is-better KPI: best PickRate must be the HIGHEST
    best_pick = run_tool("best_performers", kpi="PickRate", group_by="DC_ID", n=3)
    worst_pick = run_tool("worst_performers", kpi="PickRate", group_by="DC_ID", n=3)
    assert best_pick[0]["PickRate"] > worst_pick[0]["PickRate"], "best PickRate should be the highest"
    print("Best 3 DCs by PickRate:", [(r["DC_ID"], round(r["PickRate"], 1)) for r in best_pick])

    # Test benchmark tool
    print("\nWarehouse PickRate benchmark:")
    print(run_tool(
        "benchmark_summary",
        group_by="DC_ID",
        kpi="PickRate"
    ))

    # Test recommendation tool
    print("\nPriority recommendations by manager:")
    print(run_tool(
        "priority_recommendations",
        group_by="DC_Manager",
        kpis=["PickRate", "Overtime_pct"]
    ))
