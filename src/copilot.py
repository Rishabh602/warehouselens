# WarehouseLens copilot: the LLM decides which analysis tools to run, we run them,
# and the LLM writes the answer using only the tool results ("function calling" / tool use).
# The loop is a LangGraph state graph: guardrail -> agent <-> tools -> answer.

# json converts tool arguments/results between Python and text for the LLM
import json

# TypedDict describes the state that flows through the graph
from typing import TypedDict

# LangGraph: nodes (steps) + edges (what runs next) + shared state
from langgraph.graph import StateGraph, START, END

# LLM call (OpenAI or OpenRouter)
from llm_engine import chat

# The analysis functions the LLM is allowed to call, by name
from tool_engine import run_tool

# Allowed KPI and hierarchy names (shared with the prompt configuration)
from prompt_config import VALID_KPIS, VALID_GROUP_BY_FIELDS

# Guardrail that blocks sensitive questions before they reach the LLM
from quality_engine import validate_question

# Benchmarks tell us, per KPI, whether higher or lower is better
from data_loader import load_benchmarks
from sop_causes import guidance_text


# Stop after this many tool rounds so a confused model cannot loop forever
MAX_ROUNDS = 4

# Send at most this many rows of a table to the LLM (keeps prompts small and cheap)
MAX_ROWS = 25


# ---------- Tool descriptions the LLM reads to decide what to call ----------

KPI = {"type": "string", "enum": VALID_KPIS}
LEVEL = {"type": "string", "enum": VALID_GROUP_BY_FIELDS}
COUNT = {"type": "integer", "description": "How many rows to return, default 5"}


def tool(name, description, properties, required):
    # OpenAI/OpenRouter tool format: name + description + JSON schema of the arguments
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOLS = [
    tool("best_performers", "The best entities for a KPI. KPI direction is already handled "
         "(e.g. best overtime = lowest Overtime_pct). Use for best / top / highest-performing questions.",
         {"kpi": KPI, "group_by": LEVEL, "n": COUNT}, ["kpi", "group_by", "n"]),
    tool("worst_performers", "The worst entities for a KPI. KPI direction is already handled "
         "(e.g. worst overtime = highest Overtime_pct). Use for worst / bottom / underperforming questions.",
         {"kpi": KPI, "group_by": LEVEL, "n": COUNT}, ["kpi", "group_by", "n"]),
    tool("compare_performance", "Average KPI values for specific named entities, e.g. DC003 and DC006.",
         {"group_by": LEVEL, "selected_values": {"type": "array", "items": {"type": "string"}},
          "kpis": {"type": "array", "items": KPI}}, ["group_by", "selected_values", "kpis"]),
    tool("benchmark_summary", "Each entity's KPI average with benchmark status "
         "(World Class / On Target / Off Target / Warning / Critical) and gap to target.",
         {"group_by": LEVEL, "kpi": KPI}, ["group_by", "kpi"]),
    tool("at_risk_entities", "Only the entities in Warning or Critical status for a KPI.",
         {"group_by": LEVEL, "kpi": KPI}, ["group_by", "kpi"]),
    tool("anomaly_counts", "How many KPI benchmark breaches (anomalies) each entity has across all monitored KPIs. "
         "Use for 'most anomalies / issues / risks / needs attention'.",
         {"group_by": LEVEL}, ["group_by"]),
    tool("priority_recommendations", "Recommended actions and owners for the most severe KPI breaches.",
         {"group_by": LEVEL, "kpis": {"type": "array", "items": KPI}}, ["group_by", "kpis"]),
    tool("kpi_trend", "Weekly average of a KPI over 2025, optionally one series per value of group_by. "
         "Use for trend / over time / weekly questions.",
         {"kpi": KPI, "group_by": LEVEL,
          "value": {"type": "string", "description": "Only this entity, e.g. DC003 (needs group_by)"}}, ["kpi"]),
    tool("investigate_dc", "The most severe KPI problems of ONE warehouse. ALWAYS use it for why / underperforming / "
         "slow / problem / what to do questions about one warehouse.", {"dc_id": {"type": "string"}}, ["dc_id"]),
    tool("search_sop", "Search the Operations SOP, KPI Handbook, Benchmark Guide and Performance Investigation Guide. "
         "ALWAYS call this for what a KPI means or measures, targets and thresholds, escalation, owners, "
         "policies and procedures. Never answer those from general knowledge.",
         {"query": {"type": "string"}}, ["query"]),
]


# ---------- Instructions for the LLM ----------

def build_system_prompt():
    # Tell the model which direction is "good" for each KPI, straight from the benchmark file
    benchmarks = load_benchmarks()
    higher = ", ".join(benchmarks.loc[benchmarks["Direction"] == "Higher is better", "KPI"])
    lower = ", ".join(benchmarks.loc[benchmarks["Direction"] == "Lower is better", "KPI"])

    return f"""You are WarehouseLens, an analytics copilot for warehouse operations leaders.

Rules:
- Get every number from a tool. Never invent or estimate figures. If a tool returns nothing, say so.
- Hierarchy levels: warehouses/DCs = DC_ID, managers = DC_Manager, team leaders = Team_Leader,
  teams = Team, shifts = Shift, employees = Employee_ID, plus Country and Region.
- KPI direction - higher is better: {higher}. Lower is better: {lower}.
  For rankings use best_performers / worst_performers: they already apply the direction.
  "Highest" and "lowest" mean the value. For a lower-is-better KPI, lowest = best_performers and
  highest = worst_performers. For a higher-is-better KPI it is the other way round.
- For why / problem questions about one warehouse call investigate_dc. Report its problems for that warehouse
  only. Do not state causes, actions or owners yourself: the app adds them below your answer.
- For "what actions" questions call priority_recommendations by DC_ID and name the affected warehouses.
- For definitions, thresholds, escalation, owners, policies or procedures ALWAYS call search_sop first,
  answer from its passages and name the source file. Do not answer these from general knowledge and
  do not ask the user whether to search - just search.
- Only answer questions about warehouse operations and this data; politely decline anything else.

Answer format: a direct 1-2 sentence answer, then the key numbers (1 decimal), then recommended
next steps if relevant. Under 150 words. Use the exact entity IDs from the data."""


SYSTEM_PROMPT = build_system_prompt()


# ---------- The tool-calling loop ----------

def shorten(result):
    # Round numbers and cap rows before sending a table to the LLM
    if not isinstance(result, list):
        return result
    # A weekly trend needs all 52 weeks, or the model says later weeks do not exist
    limit = 700 if result and "Week" in result[0] else MAX_ROWS
    rows = [{k: round(v, 2) if isinstance(v, float) else v for k, v in row.items()} for row in result[:limit]]
    if len(result) > limit:
        return {"rows": rows, "note": f"showing first {limit} of {len(result)} rows"}
    return rows


def add_guidance(answer, steps):
    # Causes, actions and owners for an investigated warehouse are written by code, not by the LLM
    for step in steps:
        if step["tool"] == "investigate_dc" and isinstance(step["result"], list) and step["result"]:
            return (f"{answer}\n\n**What to check (actions from business rules; causes from SOPs, "
                    f"not confirmed by data)**\n\n{guidance_text(step['result'])}")
    return answer


def add_sources(answer, steps):
    # The prompt asks the LLM to name the SOP file, but it sometimes forgets: if it named none, list them in code
    files = sorted({line[len("Source: "):].strip() for step in steps if step["tool"] == "search_sop"
                    for line in str(step["result"]).splitlines() if line.startswith("Source: ")})
    if not files or ".pdf" in answer:
        return answer
    return f"{answer}\n\nSources searched: {', '.join(files)}"


# ---------- The loop as a LangGraph graph ----------
# guardrail ──blocked──> END
#     └──> agent ──text answer──> END
#            ├──tool calls──> tools ──> agent        (repeat, at most MAX_ROUNDS LLM calls)
#            ├──empty reply──> agent (asked again)
#            └──too many rounds──> give_up ──> END

class CopilotState(TypedDict):
    question: str
    messages: list  # what the LLM sees: system prompt, recent chat, question, tool calls and results
    steps: list     # each tool call with its full result: shown in the app and scored by the evaluation
    rounds: int     # LLM calls so far
    answer: str     # set by the node that finishes


def guardrail_node(state):
    # Blocked questions never reach the LLM
    check = validate_question(state["question"])
    if not check["is_valid"]:
        return {"answer": f"I can't help with that request. ({check['reason']})"}
    return {}


def agent_node(state):
    # Ask the LLM: it either answers in text or asks us to run tools
    message = chat(state["messages"], tools=TOOLS)
    rounds = state["rounds"] + 1
    if message.tool_calls:
        return {"messages": state["messages"] + [message.model_dump(exclude_none=True)], "rounds": rounds}
    if (message.content or "").strip():
        return {"answer": add_guidance(add_sources(message.content, state["steps"]), state["steps"]), "rounds": rounds}
    # Free models occasionally reply with nothing: ask once more for the written answer
    nudge = {"role": "user", "content": "Please write the final answer now, using the tool results above."}
    return {"messages": state["messages"] + [nudge], "rounds": rounds}


def tools_node(state):
    # Run each tool the LLM asked for and give the results back to it
    messages, steps = list(state["messages"]), list(state["steps"])
    for call in messages[-1]["tool_calls"]:
        name, args = call["function"]["name"], {}
        try:
            args = json.loads(call["function"]["arguments"] or "{}")
            result = run_tool(name, **args)
        except Exception as error:
            # Tell the model what went wrong so it can correct its arguments next round
            result = {"error": str(error)}
        steps.append({"tool": name, "args": args, "result": result})
        messages.append({"role": "tool", "tool_call_id": call["id"],
                         "content": json.dumps(shorten(result), default=str)})
    return {"messages": messages, "steps": steps}


def give_up_node(state):
    return {"answer": "I could not complete the analysis in a few steps. Please rephrase the question."}


def after_guardrail(state):
    return END if state["answer"] else "agent"


def after_agent(state):
    if state["answer"]:
        return END
    if state["rounds"] >= MAX_ROUNDS:
        return "give_up"
    return "tools" if state["messages"][-1].get("tool_calls") else "agent"


def build_graph():
    graph = StateGraph(CopilotState)
    graph.add_node("guardrail", guardrail_node)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("give_up", give_up_node)
    graph.add_edge(START, "guardrail")
    graph.add_conditional_edges("guardrail", after_guardrail, ["agent", END])
    graph.add_conditional_edges("agent", after_agent, ["tools", "agent", "give_up", END])
    graph.add_edge("tools", "agent")
    graph.add_edge("give_up", END)
    return graph.compile()


COPILOT_GRAPH = build_graph()


def ask_copilot(question, history=None):
    # Conversation = instructions + recent chat (for follow-ups like "compare that with…") + question
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, *(history or []), {"role": "user", "content": question}]
    state = COPILOT_GRAPH.invoke({"question": question, "messages": messages, "steps": [], "rounds": 0, "answer": ""})
    return {"answer": state["answer"], "steps": state["steps"]}


# Run quick test only when this file is executed directly
if __name__ == "__main__":
    reply = ask_copilot("Which 3 warehouses have the worst overtime?")
    for step in reply["steps"]:
        print("TOOL:", step["tool"], step["args"])
    print("\nANSWER:\n", reply["answer"])
