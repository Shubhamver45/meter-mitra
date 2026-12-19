"""MSEDCL (LT-I/LT-II) & Goa Electricity Department (LTDS-II) tariff calculator."""

from typing import Any, Dict, List, Optional, Sequence, Tuple


DEFAULT_TARIFF_SCHEDULES = {
    "SINGLE_PHASE": {
        "tariffId": "MSEDCL_LT_I_B_SINGLE_PHASE",
        "utility": "MSEDCL",
        "billingModel": "msedcl",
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
        "utility": "MSEDCL",
        "billingModel": "msedcl",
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
        "utility": "MSEDCL",
        "billingModel": "msedcl",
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
    "GOA_LTDS_II": {
        "tariffId": "GOA_LTDS_II_DOMESTIC",
        "utility": "GOA_ED",
        "billingModel": "demand_flat_duty",
        "effectiveFrom": "2026-04-01",
        "connectionType": "GOA_LTDS_II",
        "category": "Goa Electricity Department (LTDS-II Domestic)",
        "orderRef": "JERC / Goa Electricity Department LTDS-II Domestic",
        "sourceUrl": "https://www.goaelectricity.gov.in/",
        "sanctionedLoadKwDefault": 4.46,
        "billingDemandFactor": 0.85,
        "fixedChargePerKw": 25.0,
        "electricityDutyPerUnit": 0.20,
        "publicLightingDutyPerUnit": 0.05,
        "slabs": [
            {"min": 0.0, "max": 23.0, "energyRate": 1.95, "label": "0-23 units"},
            {"min": 23.0, "max": 100.0, "energyRate": 2.10, "label": "24-100 units"},
            {"min": 100.0, "max": 200.0, "energyRate": 2.80, "label": "101-200 units"},
            {"min": 200.0, "max": None, "energyRate": 3.50, "label": "Above 200 units"},
        ],
    },
}


def get_default_tariff(connection_type: str = "SINGLE_PHASE") -> Dict[str, Any]:
    """Return a copy of the default tariff schedule for a connection type."""
    key = (connection_type or "SINGLE_PHASE").upper()
    if key not in DEFAULT_TARIFF_SCHEDULES:
        key = "SINGLE_PHASE"
    schedule = DEFAULT_TARIFF_SCHEDULES[key]
    return {
        **schedule,
        "slabs": [dict(s) for s in schedule["slabs"]],
    }


def _calculate_goa_bill(
    units_val: float,
    schedule: Dict[str, Any],
    days: int,
    sanctioned_load_kw: Optional[float] = None,
    fuel_adjustment: float = 0.0,
    prompt_payment_rebate: float = 0.0,
    energy_pairs: Optional[Sequence[Tuple[float, float]]] = None,
) -> Dict[str, Any]:
    """Calculate Goa Electricity Department LTDS-II domestic bill."""
    load_kw = float(
        sanctioned_load_kw
        if sanctioned_load_kw is not None
        else schedule.get("sanctionedLoadKwDefault", 4.46)
    )
    demand_factor = float(schedule.get("billingDemandFactor", 0.85))
    billing_demand_kw = round(load_kw * demand_factor, 2)
    fixed_per_kw = float(schedule.get("fixedChargePerKw", 25.0))
    fixed_charge = round(billing_demand_kw * fixed_per_kw, 2)

    slab_breakdown: List[Dict[str, Any]] = []
    energy_charge = 0.0
    active_slab = schedule["slabs"][0]

    if energy_pairs is not None:
        total_pair_units = 0.0
        for idx, (pair_units, pair_rate) in enumerate(energy_pairs, start=1):
            u = max(0.0, float(pair_units))
            r = float(pair_rate)
            cost = round(u * r, 2)
            energy_charge += cost
            total_pair_units += u
            slab_breakdown.append(
                {
                    "label": f"Block {idx}",
                    "scaledMin": 0.0,
                    "scaledMax": None,
                    "units": round(u, 2),
                    "energyRate": r,
                    "energyAmount": cost,
                }
            )
        effective_units = total_pair_units if units_val <= 0 else units_val
        active_rate = float(energy_pairs[-1][1]) if energy_pairs else float(active_slab["energyRate"])
    else:
        effective_units = units_val
        for slab in schedule["slabs"]:
            s_min = float(slab["min"])
            s_max = float(slab["max"]) if slab.get("max") is not None else None
            rate = float(slab["energyRate"])

            if effective_units <= s_min:
                slab_units = 0.0
            elif s_max is None:
                slab_units = effective_units - s_min
            else:
                slab_units = max(0.0, min(effective_units, s_max) - s_min)

            slab_cost = slab_units * rate
            energy_charge += slab_cost
            if slab_units > 0 or (effective_units == 0 and s_min == 0):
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
        active_rate = float(active_slab["energyRate"])

    energy_charge = round(energy_charge, 2)
    duty_rate = float(schedule.get("electricityDutyPerUnit", 0.20))
    lighting_rate = float(schedule.get("publicLightingDutyPerUnit", 0.05))
    electricity_duty = round(effective_units * duty_rate, 2)
    public_lighting_duty = round(effective_units * lighting_rate, 2)
    fuel_adj = round(float(fuel_adjustment), 2)
    rebate = round(float(prompt_payment_rebate), 2)

    total_bill = round(
        fixed_charge
        + energy_charge
        + fuel_adj
        + rebate
        + electricity_duty
        + public_lighting_duty,
        2,
    )
    payable_bill = float(round(total_bill))
    marginal_unit_cost = round(active_rate + duty_rate + lighting_rate, 2)

    return {
        "estimated": True,
        "utility": "GOA_ED",
        "billingModel": "demand_flat_duty",
        "units": round(effective_units, 2),
        "cycleDays": days,
        "prorataScale": 1.0,
        "tariffId": schedule.get("tariffId"),
        "orderRef": schedule.get("orderRef"),
        "activeSlab": active_slab["label"],
        "sanctionedLoadKw": round(load_kw, 2),
        "billingDemandKw": billing_demand_kw,
        "fixedChargePerKw": fixed_per_kw,
        "fixedCharge": fixed_charge,
        "energyCharge": energy_charge,
        "wheelingCharge": 0.0,
        "facCharge": fuel_adj,
        "fuelAdjustment": fuel_adj,
        "promptPaymentRebate": rebate,
        "electricityDutyPct": 0.0,
        "electricityDutyPerUnit": duty_rate,
        "electricityDuty": electricity_duty,
        "publicLightingDutyPerUnit": lighting_rate,
        "publicLightingDuty": public_lighting_duty,
        "taxOnSale": 0.0,
        "totalEstimatedBill": total_bill,
        "payableBill": payable_bill,
        "marginalUnitCostWithDuty": marginal_unit_cost,
        "slabBreakdown": slab_breakdown,
    }


def calculate_bill(
    units: float,
    tariff: Optional[Dict[str, Any]] = None,
    cycle_days: int = 30,
    connection_type: str = "SINGLE_PHASE",
    sanctioned_load_kw: Optional[float] = None,
    fuel_adjustment: float = 0.0,
    prompt_payment_rebate: float = 0.0,
    energy_pairs: Optional[Sequence[Tuple[float, float]]] = None,
) -> Dict[str, Any]:
    """Calculate estimated MSEDCL or Goa LTDS-II bill from tariff schedule."""
    units_val = max(0.0, float(units))
    days = max(1, min(60, int(cycle_days)))
    schedule = tariff or get_default_tariff(connection_type)

    if schedule.get("billingModel") == "demand_flat_duty" or connection_type.upper() == "GOA_LTDS_II":
        return _calculate_goa_bill(
            units_val=units_val,
            schedule=schedule,
            days=days,
            sanctioned_load_kw=sanctioned_load_kw,
            fuel_adjustment=fuel_adjustment,
            prompt_payment_rebate=prompt_payment_rebate,
            energy_pairs=energy_pairs,
        )

    scale = days / 30.0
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
        "utility": "MSEDCL",
        "billingModel": "msedcl",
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
    sanctioned_load_kw: Optional[float] = None,
    fuel_adjustment: float = 0.0,
    prompt_payment_rebate: float = 0.0,
) -> Dict[str, Any]:
    """Identify the critical slab boundary being crossed or approached."""
    schedule = tariff or get_default_tariff(connection_type)
    is_goa = schedule.get("billingModel") == "demand_flat_duty" or connection_type.upper() == "GOA_LTDS_II"
    scale = 1.0 if is_goa else max(1, min(60, int(cycle_days))) / 30.0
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

    projected_bill = calculate_bill(
        projected_units,
        schedule,
        cycle_days,
        connection_type,
        sanctioned_load_kw=sanctioned_load_kw,
        fuel_adjustment=fuel_adjustment,
        prompt_payment_rebate=prompt_payment_rebate,
    )
    safe_bill = calculate_bill(
        target_boundary,
        schedule,
        cycle_days,
        connection_type,
        sanctioned_load_kw=sanctioned_load_kw,
        fuel_adjustment=fuel_adjustment,
        prompt_payment_rebate=prompt_payment_rebate,
    )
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
