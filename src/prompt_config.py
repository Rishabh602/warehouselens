# KPI names the copilot may pass to tools (used as "enum" in the tool schemas)
VALID_KPIS = [
    "CasePickRate",
    "PickRate",
    "ReplenishmentRate",
    "IdleTime_pct",
    "OnTaskTime_pct",
    "Overtime_pct",
    "LaborHours",
    "LaborCost_EUR",
    "OrdersProcessed",
    "UnitsProcessed",
    "ForecastVolume",
    "ActualVolume",
    "CapacityUtilization_pct",
    "EquipmentDowntime_Min",
    "InventoryAccuracy_pct",
    "PickingErrorRate_pct",
    "OnTimeShipment_pct",
    "Absenteeism_pct",
    "SafetyIncidents"
]


# Hierarchy levels the copilot may group by
VALID_GROUP_BY_FIELDS = [
    "DC_ID",
    "DC_Manager",
    "Team_Leader",
    "Team",
    "Shift",
    "Employee_ID",
    "Country",
    "Region"
]
