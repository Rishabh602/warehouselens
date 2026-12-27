# Orchestrator: decides which agent handles a request (a LangGraph state graph).
#
#   guardrail -> route -+-> question  (copilot agent)
#                       +-> briefing  (CrewAI crew)
#                       +-> investigate -> propose -> approval (waits for a human)
#                       +-> clarify   (unsure, or no warehouse named)

import csv
import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt

from llm_engine import chat
from quality_engine import validate_question
from copilot import ask_copilot
from action_agent import pick_action, explain_action
from data_loader import load_kpi_data

LOG_FILE = os.path.join(os.path.dirname(__file__), "..", "logs", "decisions.csv")
ROUTES = ["question", "briefing", "fix", "unclear"]

ROUTE_TOOL = [{"type": "function", "function": {
    "name": "route",
    "description": "Choose who handles the request.",
    "parameters": {"type": "object", "properties": {"route": {"type": "string", "enum": ROUTES}},
                   "required": ["route"]}}}]

ROUTER_PROMPT = """You route requests in a warehouse operations app. Call route with exactly one value:
- question: wants information (numbers, rankings, trends, comparisons, reasons, SOP rules)
- briefing: wants a briefing, summary or report for one warehouse
- fix: wants an action, a fix or a decision on what to do about one warehouse
- unclear: none of these, or you are not sure"""


class State(TypedDict, total=False):
    request: str
    route: str
    dc: str
    trace: list        # which steps ran, shown in the app
    answer: str
    proposal: dict
    investigation: str
    decision: str


def trace(state, text):
    return state.get("trace", []) + [text]


def guardrail_node(state):
    check = validate_question(state["request"])
    if not check["is_valid"]:
        return {"answer": f"I can't help with that request. ({check['reason']})",
                "trace": trace(state, "Guardrail blocked the request")}
    return {"trace": trace(state, "Guardrail passed")}


def route_node(state):
    message = chat([{"role": "system", "content": ROUTER_PROMPT},
                    {"role": "user", "content": state["request"]}], tools=ROUTE_TOOL)
    try:
        route = json.loads(message.tool_calls[0].function.arguments)["route"]
    except (TypeError, IndexError, KeyError, ValueError):
        route = "unclear"
    if route not in ROUTES:
        route = "unclear"

    # The warehouse is read by code, not by the LLM, and must exist in the data
    named = sorted({f"DC{int(n):03d}" for n in re.findall(r"\bDC[\s-]?(\d{1,3})\b", state["request"], re.I)})
    known = set(load_kpi_data()["DC_ID"])
    dc = named[0] if len(named) == 1 and named[0] in known else ""
    if route in ("briefing", "fix") and not dc:
        route = "unclear"
    return {"route": route, "dc": dc, "trace": trace(state, f"Orchestrator chose: {route} {dc}".strip())}


def clarify_node(state):
    return {"answer": "Please tell me what you need: a question about the data, a briefing for one "
                      "warehouse, or an action for one warehouse (for example 'What should we do about DC003?')."}


def question_node(state):
    return {"answer": ask_copilot(state["request"])["answer"], "trace": trace(state, "Copilot agent answered")}


def briefing_node(state):
    from briefing_crew import run_briefing
    return {"answer": run_briefing(state["dc"])["briefing"],
            "trace": trace(state, "Briefing crew (3 agents) wrote the briefing")}


def investigate_node(state):
    proposal = pick_action(state["dc"])
    if proposal is None:
        return {"answer": f"{state['dc']} has no KPI past its warning threshold, so there is nothing to fix.",
                "trace": trace(state, "Investigation found no problem")}
    if proposal["action"] is None:
        return {"answer": f"{state['dc']} has problems ({', '.join(proposal['without_rule'])}) but no action "
                          "rule covers them, so no action is proposed.",
                "trace": trace(state, "No action rule found")}
    finding = ask_copilot(f"Why is {proposal['dc']} underperforming on {proposal['kpi']}? "
                          "Use the data and the SOP documents.")["answer"]
    return {"proposal": proposal, "investigation": finding,
            "trace": trace(state, f"Investigator agent checked {proposal['kpi']}")}


def propose_node(state):
    proposal = dict(state["proposal"])
    proposal["why"] = explain_action(state["proposal"], state["investigation"])
    return {"proposal": proposal, "trace": trace(state, "Action agent proposed an action")}


def approval_node(state):
    # The graph pauses here until a person decides. Nothing is logged before that.
    approved = interrupt(state["proposal"])
    decision = "Approved" if approved is True else "Rejected"
    log_decision(state["proposal"], decision)
    return {"decision": decision, "answer": f"{decision}. Logged. No message or task was sent.",
            "trace": trace(state, f"Manager decision: {decision}")}


def log_decision(proposal, decision):
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    fields = ["time_utc", "dc", "kpi", "value", "status", "action", "owner", "rule_id", "decision"]
    new = not os.path.exists(LOG_FILE)
    with open(LOG_FILE, "a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        if new:
            writer.writeheader()
        writer.writerow({**proposal, "decision": decision,
                         "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")})


def build_graph():
    graph = StateGraph(State)
    for name, node in [("guardrail", guardrail_node), ("route", route_node), ("clarify", clarify_node),
                       ("question", question_node), ("briefing", briefing_node),
                       ("investigate", investigate_node), ("propose", propose_node), ("approval", approval_node)]:
        graph.add_node(name, node)
    graph.add_edge(START, "guardrail")
    graph.add_conditional_edges("guardrail", lambda s: END if s.get("answer") else "route", ["route", END])
    graph.add_conditional_edges("route", lambda s: {"unclear": "clarify", "fix": "investigate"}.get(s["route"], s["route"]),
                                ["clarify", "question", "briefing", "investigate"])
    graph.add_conditional_edges("investigate", lambda s: "propose" if s.get("proposal") else END, ["propose", END])
    graph.add_edge("propose", "approval")
    for name in ("clarify", "question", "briefing", "approval"):
        graph.add_edge(name, END)
    # The checkpointer keeps the paused state between the proposal and the click
    return graph.compile(checkpointer=InMemorySaver())


GRAPH = build_graph()


def _result(state, thread_id):
    waiting = bool(state.get("__interrupt__"))
    return {"thread_id": thread_id, "waiting": waiting, "answer": state.get("answer", ""),
            "proposal": state.get("proposal"), "trace": state.get("trace", [])}


def run_request(request):
    thread_id = str(uuid.uuid4())
    state = GRAPH.invoke({"request": request}, {"configurable": {"thread_id": thread_id}})
    return _result(state, thread_id)


def decide(thread_id, approved):
    config = {"configurable": {"thread_id": thread_id}}
    if not GRAPH.get_state(config).next:
        raise ValueError("This proposal is no longer waiting for a decision.")
    return _result(GRAPH.invoke(Command(resume=bool(approved)), config), thread_id)
