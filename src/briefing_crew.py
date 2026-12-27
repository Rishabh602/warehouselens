# DC briefing: three CrewAI agents work in sequence to write a one-page briefing for one warehouse.
#
#   Performance Analyst --(KPI findings)--> SOP Advisor --(actions + owners)--> Briefing Writer
#
# Same rule as the copilot: Python calculates every number (dc_kpi_status tool), the agents only
# select, look up and write. CrewAI is imported inside run_briefing() because the import takes
# ~15 s and the dashboard should not wait for it.

import os

# CrewAI sends anonymous usage telemetry by default, and on a first run it waits 20 s for a
# "View trace? [y/N]" answer nobody can give in a web app: switch both off before it is imported
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")

# Same provider settings as the copilot (OpenAI if OPENAI_API_KEY is set, otherwise OpenRouter)
from llm_engine import USE_OPENAI, API_KEY, BASE_URL, DEFAULT_MODEL

# Exact KPI averages and benchmark classification
from kpi_engine import get_kpi_summary
from sop_causes import guidance_text
from benchmark_engine import build_benchmark_rules, classify_kpi_value, calculate_gap_to_target

# SOP search (RAG), same as the copilot's search_sop tool
from tool_engine import search_sop_tool


def dc_kpi_status(dc_id):
    # Every benchmarked KPI of one DC: average, status and gap to target, worst problems first
    kpis = list(build_benchmark_rules())
    summary = get_kpi_summary(group_by="DC_ID", kpis=kpis)
    row = summary[summary["DC_ID"] == dc_id]
    if row.empty:
        raise ValueError(f"Unknown DC_ID: {dc_id}")
    rules = build_benchmark_rules()
    order = {"Critical": 0, "Warning": 1, "Off Target": 2, "On Target": 3, "World Class": 4}
    result = []
    for kpi in kpis:
        value = float(row.iloc[0][kpi])
        gap = calculate_gap_to_target(kpi, value)
        # Severity = how far from target towards critical (0 = on target, 1 = at critical), comparable across KPIs
        span = abs(rules[kpi]["critical"] - rules[kpi]["target"]) or 1
        result.append({"KPI": kpi, "Value": round(value, 2), "Status": classify_kpi_value(kpi, value),
                       "Gap_To_Target": None if gap is None else round(gap, 2),
                       "Severity": None if gap is None else round(abs(gap) / span, 2)})
    # Worst status first; within a status, the biggest severity first
    return sorted(result, key=lambda r: (order.get(r["Status"], 5), -(r["Severity"] or 0)))


def dc_top_problems(dc_id, n=3):
    # What the agents get: the n most severe problems, chosen here in Python, plus counts.
    # (When the analyst agent received all KPIs it re-ranked them by raw gap size and picked the wrong ones.)
    facts = dc_kpi_status(dc_id)
    problems = [f for f in facts if f["Status"] in ("Critical", "Warning")]
    # Say in words which side of target the value is on: the AI once called high labor hours "insufficient"
    top = [{**f, "Position": "above target" if f["Gap_To_Target"] > 0 else "below target"} for f in problems[:n]]
    return {"dc": dc_id, "top_problems_most_severe_first": top,
            "other_kpis_in_warning_or_critical": len(problems[n:]),
            "kpis_on_target_or_better": sum(f["Status"] in ("On Target", "World Class") for f in facts)}


def crew_llm():
    from crewai import LLM
    if USE_OPENAI:
        return LLM(model=DEFAULT_MODEL, api_key=API_KEY, temperature=0)
    # CrewAI talks to models through LiteLLM, which addresses OpenRouter models as "openrouter/<model id>"
    return LLM(model=f"openrouter/{DEFAULT_MODEL}", api_key=API_KEY, base_url=BASE_URL, temperature=0)


def run_briefing(dc_id):
    from crewai import Agent, Crew, Process, Task
    from crewai.tools import tool

    # Fail fast on a wrong DC before any LLM call
    dc_kpi_status(dc_id)

    @tool("DC KPI status")
    def kpi_status_tool(dc: str) -> dict:
        """The most severe KPI problems of one distribution centre (e.g. DC003), already ranked
        most severe first, with value, benchmark status and gap to target, plus counts of the other KPIs."""
        return dc_top_problems(dc)

    @tool("Search SOPs")
    def sop_tool(query: str) -> str:
        """Search the Operations SOP, KPI Handbook, Benchmark Guide and Performance Investigation
        Guide. Returns passages, each starting with 'Source: <file>.pdf'."""
        return search_sop_tool(query)

    llm = crew_llm()

    analyst = Agent(
        role="Warehouse Performance Analyst",
        goal=f"Find the KPI problems of {dc_id} using only the DC KPI status tool",
        backstory="You report numbers exactly as the tool returns them and never estimate.",
        tools=[kpi_status_tool], llm=llm, verbose=False, allow_delegation=False)

    advisor = Agent(
        role="Operations SOP Advisor",
        goal="Find the SOP actions and owners for the KPI problems",
        backstory="You only use what the SOP documents say and always name the source file. "
                  "You never invent an owner or action that the passages do not state.",
        tools=[sop_tool], llm=llm, verbose=False, allow_delegation=False)

    writer = Agent(
        role="Briefing Writer",
        goal="Write a short, clear briefing a DC manager can act on today",
        backstory="You write for busy operations managers. You never add numbers, owners or actions "
                  "that are not in your inputs.",
        llm=llm, verbose=False, allow_delegation=False)

    analyse = Task(
        description=f"Call the DC KPI status tool for {dc_id}. Report its top problems in exactly the order "
                    "given (it is already ranked by severity), with value, status, position and gap to target, and the counts. "
                    "Do not re-rank and do not add other KPIs.",
        expected_output="The top problems in the given order with value, status and gap, plus the counts.",
        agent=analyst)

    advise = Task(
        description="For each of the top problems from the analysis, search the SOPs for the recommended "
                    "actions and who owns them (also search the escalation matrix for owners). Name the source "
                    "PDF for each. If the passages name no owner, write 'owner not specified in SOP'.",
        expected_output="For each top problem: recommended actions, owner (or 'owner not specified in SOP'), source PDF.",
        agent=advisor, context=[analyse])

    write = Task(
        description=f"Write the briefing for {dc_id}: a 2-sentence summary, the top problems with their numbers "
                    "in the order the analyst gave them, "
                    "and nothing else. Describe each problem as above or below target exactly as its Position says; "
                    "never call a value insufficient, poor or elevated on your own. Do not write actions, owners or causes: the app adds them from the business "
                    "rules. Under 150 words. Use the exact KPI names and numbers.",
        expected_output="A markdown summary and problem list under 150 words.",
        agent=writer, context=[analyse, advise])

    crew = Crew(agents=[analyst, advisor, writer], tasks=[analyse, advise, write],
                process=Process.sequential, verbose=False)
    result = crew.kickoff()

    # Each agent's output, so the app can show how the briefing was built
    steps = [{"agent": task.agent.role, "output": task.output.raw} for task in (analyse, advise, write)]
    top = dc_top_problems(dc_id)["top_problems_most_severe_first"]
    briefing = result.raw
    if top:
        briefing += ("\n\n**Actions (from business rules; causes from SOPs, not confirmed by data)**\n\n"
                     + guidance_text(top))
    return {"briefing": briefing, "steps": steps, "facts": dc_kpi_status(dc_id)}


# Self-check when run directly: python src/briefing_crew.py
if __name__ == "__main__":
    facts = dc_kpi_status("DC003")
    assert facts[0]["Status"] in ("Critical", "Warning"), "problems must come first"
    print("DC003 problems:", [(f["KPI"], f["Value"], f["Status"]) for f in facts if f["Status"] in ("Critical", "Warning")])

    reply = run_briefing("DC003")
    print("\n" + reply["briefing"])
    worst = dc_top_problems("DC003")["top_problems_most_severe_first"][0]
    assert "DC003" in reply["briefing"], "briefing must name the DC"
    assert f"{worst['Value']:.1f}" in reply["briefing"] or str(worst["Value"]) in reply["briefing"], \
        f"briefing must report the worst KPI value {worst['Value']}"
    print("\nbriefing self-check OK")
