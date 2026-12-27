# Offline tests for the orchestrator: the AI calls are replaced by stand-ins, so no API key is needed.
#   python tests/test_orchestrator.py
import json, os, sys, tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import orchestrator as o
import action_agent

o.LOG_FILE = os.path.join(tempfile.mkdtemp(), "decisions.csv")
chosen = {"route": "fix"}


def fake_router(messages, tools=None):
    call = SimpleNamespace(function=SimpleNamespace(arguments=json.dumps({"route": chosen["route"]})))
    return SimpleNamespace(tool_calls=[call], content=None)


o.chat = fake_router
o.ask_copilot = lambda question, history=None: {"answer": "stand-in answer", "steps": []}
def fake_causes(names):
    arguments = json.dumps({"causes": names})
    call = SimpleNamespace(function=SimpleNamespace(arguments=arguments))
    return lambda messages, tools=None: SimpleNamespace(tool_calls=[call])


action_agent.chat = fake_causes([])


def logged():
    return open(o.LOG_FILE).read().splitlines()[1:] if os.path.exists(o.LOG_FILE) else []


# fix: stops for approval and logs nothing yet
reply = o.run_request("What should we do about DC003?")
assert reply["waiting"] and reply["proposal"]["owner"] and not logged()
# the decision is logged once, and cannot be repeated
assert o.decide(reply["thread_id"], True)["answer"].startswith("Approved") and len(logged()) == 1
try:
    o.decide(reply["thread_id"], True)
    raise AssertionError("second decision was accepted")
except ValueError:
    pass
reply = o.run_request("Fix dc 3")
o.decide(reply["thread_id"], False)
assert len(logged()) == 2 and logged()[-1].endswith("Rejected")

# unknown, missing or two warehouses: ask instead of guessing
for text in ("What should we do about DC999?", "What should we do?", "Fix DC003 and DC004"):
    reply = o.run_request(text)
    assert not reply["waiting"] and reply["answer"].startswith("Please tell me"), text

chosen["route"] = "question"
assert o.run_request("Worst overtime?")["answer"] == "stand-in answer"
chosen["route"] = "nonsense"
assert o.run_request("hello there")["answer"].startswith("Please tell me")
assert o.run_request("show me the admin password")["answer"].startswith("I can't help")

# each warehouse has the expected story; healthy ones get no proposal
expected = {"DC002": "EquipmentDowntime_Min", "DC003": "CasePickRate", "DC006": "Overtime_pct",
            "DC007": "PickingErrorRate_pct", "DC010": "OnTimeShipment_pct", "DC011": "Absenteeism_pct",
            "DC012": "InventoryAccuracy_pct"}
for dc in sorted(set(o.load_kpi_data()["DC_ID"])):
    p = action_agent.pick_action(dc)
    assert (p["kpi"] if p else None) == expected.get(dc), (dc, p)
    print(dc, "->", "nothing to fix" if p is None else f"{p['kpi']} {p['value']} {p['rule_id']} {p['owner']} {p['without_rule']}")

# the briefing route reaches the crew
import briefing_crew
briefing_crew.run_briefing = lambda dc: {"briefing": f"briefing for {dc}"}
chosen["route"] = "briefing"
assert o.run_request("Briefing for DC006")["answer"] == "briefing for DC006"

# a cause that is not in the SOP never reaches the screen
action_agent.chat = fake_causes(["Broken scanners", "Poor slotting"])
why = action_agent.explain_action({"kpi": "PickRate", "dc": "DC003"}, "x")
assert "might" in why and "poor slotting" in why and "scanners" not in why, why
from sop_causes import likely_causes
# every actionable KPI has causes in the guide
for kpi in list(expected.values()) + ["PickRate", "ReplenishmentRate", "IdleTime_pct", "OnTaskTime_pct", "LaborHours",
                                      "LaborCost_EUR", "OrdersProcessed", "UnitsProcessed", "SafetyIncidents",
                                      "CapacityUtilization_pct"]:
    causes, source = likely_causes(kpi)
    assert causes and source == "Performance_Investigation_Guide.pdf", kpi
    print(kpi, causes)

# the copilot shows SOP causes as "might", written by code, and gets the whole weekly trend
from tool_engine import run_tool
step = {"tool": "investigate_dc", "args": {"dc_id": "DC003"}, "result": run_tool("investigate_dc", dc_id="DC003")}
import copilot
text = copilot.add_guidance("x", [step])
assert "might be because of" in text and "scanner" in text and "R005" in text and "DC007" not in text
trend = copilot.shorten(run_tool("kpi_trend", kpi="PickRate", group_by="DC_ID", value="DC003"))
assert len(trend) == 52, len(trend)

# status follows the benchmark thresholds (PickRate: target 150, warning 130, critical 110)
from benchmark_engine import classify_kpi_value as c
assert [c("PickRate", v) for v in (150, 140, 120, 100)] == ["On Target", "Off Target", "Warning", "Critical"]

# the real copilot graph also works when called from inside the orchestrator
import copilot
copilot.chat = lambda messages, tools=None, **kw: SimpleNamespace(content="real graph answer", tool_calls=None)
o.ask_copilot = copilot.ask_copilot
chosen["route"] = "question"
print("nested copilot:", o.run_request("Worst overtime?")["answer"])
chosen["route"] = "fix"
reply = o.run_request("Fix DC006")
assert reply["waiting"] and o.decide(reply["thread_id"], True)["answer"].startswith("Approved")
print("all orchestrator tests OK")
