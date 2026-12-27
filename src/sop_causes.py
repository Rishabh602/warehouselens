# Likely causes of a KPI problem, read from the SOP PDFs. Nothing here is written by an AI.

import os
import re
from functools import lru_cache

from pypdf import PdfReader

from data_loader import load_recommendation_rules

FOLDER = os.path.join(os.path.dirname(__file__), "..", "datasets", "knowledge_base")

SCENARIOS = {
    "PickRate": "Low PickRate",
    "CasePickRate": "Low CasePickRate",
    "ReplenishmentRate": "Low ReplenishmentRate",
    "OnTaskTime_pct": "Low On-Task Time",
    "LaborHours": "High Labor Hours",
    "LaborCost_EUR": "High Labor Cost",
    "OrdersProcessed": "Low Orders Processed",
    "UnitsProcessed": "Low Units Processed",
    "Overtime_pct": "High Overtime",
    "IdleTime_pct": "High Idle Time",
    "InventoryAccuracy_pct": "Low Inventory Accuracy",
    "PickingErrorRate_pct": "High Picking Errors",
    "OnTimeShipment_pct": "Low On-Time Shipment",
    "Absenteeism_pct": "High Absenteeism",
    "SafetyIncidents": "Safety Incident Increase",
    "EquipmentDowntime_Min": "Equipment Downtime",
    "CapacityUtilization_pct": "Capacity Constraint",
}


@lru_cache(maxsize=None)
def pdf_text(name):
    return "\n".join(page.extract_text() for page in PdfReader(os.path.join(FOLDER, name)).pages)


def likely_causes(kpi):
    # Returns (causes, source document). An empty list means the documents name none.
    if kpi in SCENARIOS:
        pattern = rf"Scenario: {re.escape(SCENARIOS[kpi])}\n.*?Likely Causes:\n(.*?)\s*Investigation Steps:"
        match = re.search(pattern, pdf_text("Performance_Investigation_Guide.pdf"), re.S)
        if match:
            return [line.strip(" -•") for line in match.group(1).splitlines() if line.strip(" -•")], \
                "Performance_Investigation_Guide.pdf"
    # No scenario for this KPI: use the handbook sentence "... may indicate a, b, or c."
    pattern = rf"KPI: {re.escape(kpi)}\n.*?(?:may indicate|can indicate|suggests)\s+(.*?)\."
    match = re.search(pattern, pdf_text("KPI_Handbook.pdf"), re.S)
    if match:
        text = " ".join(match.group(1).split())
        return [part.strip() for part in re.split(r",\s*(?:or\s+)?|\s+or\s+", text) if part.strip()], \
            "KPI_Handbook.pdf"
    return [], ""


def rule_for(kpi, status):
    # The business rule for this KPI and severity, or None. Rules that compare two KPIs are skipped.
    rules = load_recommendation_rules()
    rules = rules[rules["Condition"].astype(str).str.match(r"[<>0-9]")]
    match = rules[(rules["KPI"] == kpi) & (rules["Severity"] == status)]
    return None if match.empty else match.iloc[0]


def guidance_text(problems):
    # Markdown lines written by code: action and owner from the rules, causes from the SOPs
    lines = []
    for problem in problems:
        rule = rule_for(problem["KPI"], problem["Status"])
        causes, source = likely_causes(problem["KPI"])
        action = f"{rule['Recommendation']} Owner: {rule['Suggested_Owner']} (rule {rule['Rule_ID']})." \
            if rule is not None else "No action rule covers this KPI."
        might = f" It might be because of: {'; '.join(c.lower() for c in causes)} ({source})." if causes else ""
        lines.append(f"- **{problem['KPI']}**: {action}{might}")
    return "\n".join(lines)
