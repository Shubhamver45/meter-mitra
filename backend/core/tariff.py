"""MSEDCL residential (LT-I) & commercial/office (LT-II) tariff calculator."""

from typing import Any, Dict, List, Optional


DEFAULT_TARIFF_SCHEDULES = {
    "SINGLE_PHASE": {
        "tariffId": "MSEDCL_LT_I_B_SINGLE_PHASE",
        "effectiveFrom": "2026-04-01",
        "connectionType": "SINGLE_PHASE",
        "category": "LT-I(B) Residential (Single Phase)",
        "orderRef": "MERC Case No. 75 of 2025 (Redetermined Order, 25 Mar 2026)",
        "sourceUrl": "https://www.mahadiscom.in/consumer/en/tariff-details/",
        "fixedChargeMonthly": 130.0,
        "wheelingChargePerUnit": 1.60,
        "facPerUnit": 0.0,
        "electricityDutyPct": 16.0,
        "dutyOn": "all",
        "taxOnSalePerUnit": 0.0,
        "slabs": [
            {"min": 0.0, "max": 100.0, "energyRate": 3.96, "label": "0-100 units"},
            {"min": 100.0, "max": 300.0, "energyRate": 10.80, "label": "101-300 units"},
            {"min": 300.0, "max": 500.0, "energyRate": 15.03, "label": "301-500 units"},
            {"min": 500.0, "max": None, "energyRate": 17.53, "label": "Above 500 units"},
        ],
    },
    "THREE_PHASE": {
        "tariffId": "MSEDCL_LT_I_B_THREE_PHASE",
        "effectiveFrom": "2026-04-01",
        "connectionType": "THREE_PHASE",
        "category": "LT-I(B) Residential (Three Phase)",
        "orderRef": "MERC Case No. 75 of 2025 (Redetermined Order, 25 Mar 2026)",
        "sourceUrl": "https://www.mahadiscom.in/consumer/en/tariff-details/",
        "fixedChargeMonthly": 435.0,
        "wheelingChargePerUnit": 1.60,
        "facPerUnit": 0.0,
        "electricityDutyPct": 16.0,
        "dutyOn": "all",
        "taxOnSalePerUnit": 0.0,
        "slabs": [
            {"min": 0.0, "max": 100.0, "energyRate": 3.96, "label": "0-100 units"},
            {"min": 100.0, "max": 300.0, "energyRate": 10.80, "label": "101-300 units"},
            {"min": 300.0, "max": 500.0, "energyRate": 15.03, "label": "301-500 units"},
            {"min": 500.0, "max": None, "energyRate": 17.53, "label": "Above 500 units"},
        ],
    },
    "COMMERCIAL_LT_II": {
        "tariffId": "MSEDCL_LT_II_A_COMMERCIAL",
        "effectiveFrom": "2026-04-01",
        "connectionType": "COMMERCIAL_LT_II",
        "category": "LT-II(A) Office / Commercial (0-20 kW)",
        "orderRef": "MERC Case No. 75 of 2025 (Redetermined Order, 25 Mar 2026)",
        "sourceUrl": "https://www.mahadiscom.in/consumer/en/tariff-details/",
        "fixedChargeMonthly": 520.0,
        "wheelingChargePerUnit": 1.60,
        "facPerUnit": 0.0,
        "electricityDutyPct": 21.0,
        "dutyOn": "energy",
        "taxOnSalePerUnit": 0.0,
        "slabs": [
            {"min": 0.0, "max": 200.0, "energyRate": 8.90, "label": "0-200 units"},
            {"min": 200.0, "max": 500.0, "energyRate": 12.10, "label": "201-500 units"},
            {"min": 500.0, "max": None, "energyRate": 14.50, "label": "Above 500 units"},
        ],
    },
}


def get_default_tariff(connection_type: str = "SINGLE_PHASE") -> Dict[str, Any]:
    """Return a copy of the default MSEDCL tariff schedule for a connection type."""
    key = (connection_type or "SINGLE_PHASE").upper()
    if key not in DEFAULT_TARIFF_SCHEDULES:
        key = "SINGLE_PHASE"
    schedule = DEFAULT_TARIFF_SCHEDULES[key]
    return {
        **schedule,
        "slabs": [dict(s) for s in schedule["slabs"]],
    }


def calculate_bill(
    units: float,
    tariff: Optional[Dict[str, Any]] = None,
    cycle_days: int = 30,
    connection_type: str = "SINGLE_PHASE",
) -> Dict[str, Any]:
    """Calculate estimated MSEDCL bill with telescopic prorated slabs."""
    units_val = max(0.0, float(units))
    days = max(1, min(60, int(cycle_days)))
    scale = days / 30.0
    schedule = tariff or get_default_tariff(connection_type)

    wheeling_rate = float(schedule.get("wheelingChargePerUnit", 1.60))
    fac_rate = float(schedule.get("facPerUnit", 0.0))
    duty_pct = float(schedule.get("electricityDutyPct", 16.0))
    duty_on = str(schedule.get("dutyOn", "all")).lower()
    tose_rate = float(schedule.get("taxOnSalePerUnit", 0.0))
    fixed_monthly = float(schedule.get("fixedChargeMonthly", 130.0))
    fixed_charge = round(fixed_monthly * scale, 2)

    slab_breakdown: List[Dict[str, Any]] = []
    energy_charge = 0.0
    active_slab = schedule["slabs"][0]

    for slab in schedule["slabs"]:
        s_min = float(slab["min"]) * scale
        s_max = float(slab["max"]) * scale if slab.get("max") is not None else None
        rate = float(slab["energyRate"])

        if units_val <= s_min:
            slab_units = 0.0
        elif s_max is None:
            slab_units = units_val - s_min
        else:
            slab_units = max(0.0, min(units_val, s_max) - s_min)

        slab_cost = slab_units * rate
        energy_charge += slab_cost
        if slab_units > 0 or (units_val == 0 and s_min == 0):
            active_slab = slab

        slab_breakdown.append(
            {
                "label": slab["label"],
                "scaledMin": round(s_min, 2),
                "scaledMax": round(s_max, 2) if s_max is not None else None,
                "units": round(slab_units, 2),
                "energyRate": rate,
                "energyAmount": round(slab_cost, 2),
            }
        )

    wheeling_charge = units_val * wheeling_rate
    fac_charge = units_val * fac_rate
    subtotal = fixed_charge + energy_charge + wheeling_charge + fac_charge
    duty_base = energy_charge if duty_on == "energy" else subtotal
    electricity_duty = duty_base * (duty_pct / 100.0)
    tax_on_sale = units_val * tose_rate
    total_bill = subtotal + electricity_duty + tax_on_sale

    next_rate = float(active_slab["energyRate"])
    if duty_on == "energy":
        marginal_unit_cost = next_rate * (1.0 + duty_pct / 100.0) + wheeling_rate + fac_rate + tose_rate
    else:
        marginal_unit_cost = (next_rate + wheeling_rate + fac_rate) * (1.0 + duty_pct / 100.0) + tose_rate

    return {
        "estimated": True,
        "units": round(units_val, 2),
        "cycleDays": days,
        "prorataScale": round(scale, 4),
        "tariffId": schedule.get("tariffId"),
        "orderRef": schedule.get("orderRef"),
        "activeSlab": active_slab["label"],
        "fixedCharge": round(fixed_charge, 2),
        "energyCharge": round(energy_charge, 2),
        "wheelingCharge": round(wheeling_charge, 2),
        "facCharge": round(fac_charge, 2),
        "electricityDutyPct": duty_pct,
        "electricityDuty": round(electricity_duty, 2),
        "taxOnSale": round(tax_on_sale, 2),
        "totalEstimatedBill": round(total_bill, 2),
        "marginalUnitCostWithDuty": round(marginal_unit_cost, 2),
        "slabBreakdown": slab_breakdown,
    }


def evaluate_slab_risk(
    projected_units: float,
    units_used_so_far: float,
    days_remaining: int,
    tariff: Optional[Dict[str, Any]] = None,
    cycle_days: int = 30,
    connection_type: str = "SINGLE_PHASE",
) -> Dict[str, Any]:
    """Identify the critical slab boundary being crossed or approached."""
    schedule = tariff or get_default_tariff(connection_type)
    scale = max(1, min(60, int(cycle_days))) / 30.0
    boundaries = [
        round(float(s["max"]) * scale, 2)
        for s in schedule["slabs"]
        if s.get("max") is not None
    ]

    crossed_boundary: Optional[float] = None
    next_boundary: Optional[float] = None
    for b in boundaries:
        if projected_units > b and units_used_so_far <= b:
            crossed_boundary = b
            break
    if crossed_boundary is None:
        for b in boundaries:
            if projected_units > b:
                crossed_boundary = b
            elif next_boundary is None:
                next_boundary = b

    target_boundary = crossed_boundary if crossed_boundary is not None else next_boundary
    if target_boundary is None:
        target_boundary = boundaries[-1]

    excess_units = round(max(0.0, projected_units - target_boundary), 2)
    is_crossing = projected_units > target_boundary

    projected_bill = calculate_bill(projected_units, schedule, cycle_days, connection_type)
    safe_bill = calculate_bill(target_boundary, schedule, cycle_days, connection_type)
    potential_savings = round(
        max(0.0, projected_bill["totalEstimatedBill"] - safe_bill["totalEstimatedBill"]),
        2,
    )

    remaining_budget_units = max(0.0, target_boundary - units_used_so_far)
    safe_daily_budget = (
        round(remaining_budget_units / days_remaining, 2)
        if days_remaining > 0
        else 0.0
    )

    if is_crossing:
        severity = "high"
    elif target_boundary - projected_units <= 15.0:
        severity = "medium"
    else:
        severity = "low"

    return {
        "severity": severity,
        "isCrossingSlab": is_crossing,
        "targetSlabLimit": round(target_boundary, 2),
        "excessUnits": excess_units,
        "unitsHeadroom": round(max(0.0, target_boundary - projected_units), 2),
        "safeDailyBudgetUnits": safe_daily_budget,
        "potentialSavingsInr": potential_savings,
        "projectedBill": projected_bill,
        "safeSlabBill": safe_bill,
    }
