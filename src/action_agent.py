# Action agent: proposes ONE action for the worst KPI problem of a warehouse.
# Python picks the problem, the action and owner come from recommendation_rules.csv and the possible
# causes come from the SOP documents. The LLM only chooses which of those causes to check first.

import json

from briefing_crew import dc_top_problems
from llm_engine import chat
from sop_causes import likely_causes, rule_for


def pick_action(dc_id):
    # The most severe KPI problem that has an action rule. Returns None if the warehouse has no problem.
    # Problems ranked higher but without a rule are listed, not hidden and not given an invented action.
    problems = dc_top_problems(dc_id, n=100)["top_problems_most_severe_first"]
    if not problems:
        return None
    without_rule = []
    for problem in problems:
        rule = rule_for(problem["KPI"], problem["Status"])
        if rule is None:
            without_rule.append(problem["KPI"])
            continue
        return {
            "dc": dc_id,
            "kpi": problem["KPI"],
            "value": problem["Value"],
            "target": round(problem["Value"] - problem["Gap_To_Target"], 2),
            "status": problem["Status"],
            "action": rule["Recommendation"],
            "owner": rule["Suggested_Owner"],
            "rule_id": rule["Rule_ID"],
            "without_rule": without_rule,
        }
    return {"dc": dc_id, "action": None, "without_rule": without_rule}


def explain_action(proposal, investigation):
    causes, source = likely_causes(proposal["kpi"])
    # Kept as a list too, so the app can show the causes as bullet points
    proposal["causes"], proposal["cause_source"] = [], source
    if not causes:
        return "The SOP documents name no likely cause for this KPI. Check it on site."
    # The AI can only choose from the SOP's list; it cannot write a cause of its own
    tool = [{"type": "function", "function": {
        "name": "pick_causes",
        "description": "Choose up to 3 causes to check first.",
        "parameters": {"type": "object", "properties": {"causes": {
            "type": "array", "items": {"type": "string", "enum": causes}}}, "required": ["causes"]}}}]
    message = chat([{"role": "user", "content":
                     "Call pick_causes with the causes a manager should check first.\n\n"
                     f"Problem: {proposal['kpi']} at {proposal['dc']}\nData findings: {investigation}"}], tools=tool)
    try:
        chosen = json.loads(message.tool_calls[0].function.arguments)["causes"]
        chosen = [c for c in dict.fromkeys(chosen) if c in causes][:3]
    except (TypeError, IndexError, KeyError, ValueError):
        chosen = []
    chosen = chosen or causes  # no usable answer: show the whole SOP list
    proposal["causes"] = chosen
    return (f"It might be because of: {'; '.join(c.lower() for c in chosen)}. "
            f"Source: {source}. Not confirmed by data, so check before acting.")
