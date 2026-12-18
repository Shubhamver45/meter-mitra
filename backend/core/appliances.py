"""Appliance cut recommendations and bilingual (EN/MR) alert message builder."""

from typing import Any, Dict, List


APPLIANCE_CATALOG = {
    "ac": {
        "id": "ac",
        "name": "Air Conditioner (1.5T)",
        "purposes": ["home"],
        "kwhPerHour": 1.2,
        "maxCutMinutesPerDay": 240,
        "actionTemplate": "Cut AC use by about {minutes} min/day (or raise temp 24°C to 26°C)",
        "mrShort": "AC रोज सुमारे {minutes} मिनिटे कमी वापरा",
    },
    "geyser": {
        "id": "geyser",
        "name": "Water Geyser (2 kW)",
        "purposes": ["home"],
        "kwhPerHour": 2.0,
        "maxCutMinutesPerDay": 60,
        "actionTemplate": "Cut geyser use by about {minutes} min/day",
        "mrShort": "गीझर रोज सुमारे {minutes} मिनिटे कमी चालवा",
    },
    "motor_pump": {
        "id": "motor_pump",
        "name": "Water Motor Pump",
        "purposes": ["home", "office"],
        "kwhPerHour": 0.6,
        "maxCutMinutesPerDay": 60,
        "actionTemplate": "Trim motor pump run by ~{minutes} min/day (avoid tank overflow)",
        "mrShort": "पाण्याची मोटर रोज ~{minutes} मिनिटे कमी चालवा",
    },
    "iron": {
        "id": "iron",
        "name": "Electric Iron (1 kW)",
        "purposes": ["home"],
        "kwhPerHour": 0.9,
        "maxCutMinutesPerDay": 45,
        "actionTemplate": "Batch ironing to save ~{minutes} min/day",
        "mrShort": "इस्त्री एकत्र करून रोज ~{minutes} मिनिटे वाचवा",
    },
    "fridge": {
        "id": "fridge",
        "name": "Refrigerator",
        "purposes": ["home", "office"],
        "kwhPerHour": 0.06,
        "maxCutMinutesPerDay": 0,
        "tipOnly": True,
        "actionTemplate": "Keep fridge on medium setting and avoid warm food inside (~0.25 units/day saved)",
        "mrShort": "फ्रीज मध्यम सेटिंगवर ठेवा",
    },
    "office_ac": {
        "id": "office_ac",
        "name": "Office AC (1.5–2T)",
        "purposes": ["office"],
        "kwhPerHour": 1.5,
        "maxCutMinutesPerDay": 240,
        "actionTemplate": "Cut Office AC by ~{minutes} min/day (shut off 30 min before closing)",
        "mrShort": "ऑफिस AC रोज सुमारे {minutes} मिनिटे कमी वापरा",
    },
    "workstations": {
        "id": "workstations",
        "name": "Desktops & Monitors",
        "purposes": ["office"],
        "kwhPerHour": 0.5,
        "maxCutMinutesPerDay": 180,
        "actionTemplate": "Put idle PCs/monitors to sleep ~{minutes} min earlier each day",
        "mrShort": "ऑफिसचे संगणक रोज ~{minutes} मिनिटे आधी बंद करा",
    },
    "kettle_dispenser": {
        "id": "kettle_dispenser",
        "name": "Water Dispenser / Kettle",
        "purposes": ["office"],
        "kwhPerHour": 1.2,
        "maxCutMinutesPerDay": 90,
        "actionTemplate": "Switch off hot-water dispenser overnight to save ~{minutes} min/day of heating",
        "mrShort": "रात्री वॉटर डिस्पेंसर बंद ठेवून रोज ~{minutes} मिनिटे वाचवा",
    },
    "office_lights": {
        "id": "office_lights",
        "name": "Shop / Office Lighting & Signage",
        "purposes": ["office"],
        "kwhPerHour": 0.4,
        "maxCutMinutesPerDay": 180,
        "actionTemplate": "Turn off unoccupied bay lights & signage ~{minutes} min earlier",
        "mrShort": "रिकाम्या भागातील दिवे रोज ~{minutes} मिनिटे आधी बंद करा",
    },
}


def get_appliance_catalog(purpose: str = "home") -> List[Dict[str, Any]]:
    """Return appliance options tailored for 'home' or 'office'."""
    norm = "office" if (purpose or "").lower() == "office" else "home"
    return [spec for spec in APPLIANCE_CATALOG.values() if norm in spec.get("purposes", ["home"])]


def build_what_to_cut(
    excess_units: float,
    days_remaining: int,
    selected_appliances: List[str],
    forecast_ready: bool = True,
) -> Dict[str, Any]:
    """Convert excess projected units into plain-language daily appliance actions."""
    if not forecast_ready:
        return {
            "needsCut": False,
            "forecastReady": False,
            "excessUnits": 0.0,
            "dailyUnitsToCut": 0.0,
            "headline": "Tick the appliances in your meter setup. Suggestions appear once your forecast is ready.",
            "recommendations": [],
        }

    if excess_units <= 0 or days_remaining <= 0:
        return {
            "needsCut": False,
            "forecastReady": True,
            "excessUnits": 0.0,
            "dailyUnitsToCut": 0.0,
            "headline": "On track — no appliance cuts needed right now.",
            "recommendations": [],
        }

    daily_units_to_cut = excess_units / max(1, days_remaining)
    chosen = [a for a in selected_appliances if a in APPLIANCE_CATALOG]
    if not chosen:
        return {
            "needsCut": True,
            "forecastReady": True,
            "excessUnits": round(excess_units, 2),
            "dailyUnitsToCut": round(daily_units_to_cut, 2),
            "headline": "Tick at least one appliance above to see daily cut suggestions.",
            "recommendations": [],
        }

    recommendations: List[Dict[str, Any]] = []
    remaining_daily_cut = daily_units_to_cut

    priority = [
        "ac",
        "office_ac",
        "geyser",
        "kettle_dispenser",
        "iron",
        "motor_pump",
        "workstations",
        "office_lights",
        "fridge",
    ]
    ordered_chosen = sorted(
        chosen,
        key=lambda k: priority.index(k) if k in priority else 99,
    )

    for app_id in ordered_chosen:
        spec = APPLIANCE_CATALOG[app_id]
        if spec.get("tipOnly"):
            recommendations.append(
                {
                    "applianceId": app_id,
                    "applianceName": spec["name"],
                    "minutesPerDay": 0,
                    "unitsSavedPerDay": 0.25,
                    "text": spec["actionTemplate"],
                    "marathiText": spec["mrShort"],
                }
            )
            continue

        kwh_per_min = spec["kwhPerHour"] / 60.0
        raw_minutes = int(round(daily_units_to_cut / kwh_per_min))
        rounded_minutes = max(5, min(spec["maxCutMinutesPerDay"], ((raw_minutes + 4) // 5) * 5))
        units_saved_day = round(rounded_minutes * kwh_per_min, 2)

        share_minutes = int(round(remaining_daily_cut / kwh_per_min))
        share_minutes = max(5, min(spec["maxCutMinutesPerDay"], ((share_minutes + 4) // 5) * 5))
        remaining_daily_cut = max(0.0, remaining_daily_cut - share_minutes * kwh_per_min)

        recommendations.append(
            {
                "applianceId": app_id,
                "applianceName": spec["name"],
                "minutesPerDay": rounded_minutes,
                "unitsSavedPerDay": units_saved_day,
                "text": spec["actionTemplate"].format(minutes=rounded_minutes),
                "marathiText": spec["mrShort"].format(minutes=rounded_minutes),
            }
        )

    primary = recommendations[0]["text"] if recommendations else "Reduce peak heavy appliance hours."
    return {
        "needsCut": True,
        "forecastReady": True,
        "excessUnits": round(excess_units, 2),
        "dailyUnitsToCut": round(daily_units_to_cut, 2),
        "headline": primary,
        "recommendations": recommendations,
    }


def compose_alert_messages(
    household_name: str,
    forecast: Dict[str, Any],
    slab_risk: Dict[str, Any],
    cuts: Dict[str, Any],
) -> Dict[str, str]:
    """Generate English + Marathi alert subject and body for SNS email / UI preview."""
    if not forecast.get("forecastReady"):
        return {
            "alertType": "SNAP_REMINDER",
            "subject": f"Meter Mitra: Time to snap today's meter reading ({household_name})",
            "englishBody": (
                f"Hi {household_name}, it has been {forecast.get('elapsedDays', 0)} days since your last check. "
                "Snap a quick kWh photo of your meter so Meter Mitra can forecast this month's slab."
            ),
            "marathiBody": (
                f"नमस्कार {household_name}, आज मीटरचा kWh फोटो काढा म्हणजे या महिन्याचे युनिट व बिल अंदाज कळेल."
            ),
        }

    if slab_risk.get("isCrossingSlab"):
        target = int(round(slab_risk["targetSlabLimit"]))
        projected = forecast["projectedUnits"]
        excess = slab_risk["excessUnits"]
        savings = slab_risk["potentialSavingsInr"]
        top_cut = cuts["recommendations"][0]["text"] if cuts["recommendations"] else cuts["headline"]
        top_cut_mr = (
            cuts["recommendations"][0]["marathiText"]
            if cuts["recommendations"]
            else "जड उपकरणांचा वापर थोडा कमी करा"
        )
        return {
            "alertType": "SLAB_WARNING",
            "subject": f"Meter Mitra Alert: Projected {projected:.0f} units (crossing {target}-unit MSEDCL slab)",
            "englishBody": (
                f"Alert for {household_name}: At {forecast['weightedDailyUnits']:.1f} units/day, "
                f"you are projected to reach {projected:.0f} units in {forecast['cycleDays']} days — "
                f"{excess:.0f} units over the {target}-unit slab. "
                f"Action: {top_cut}. Staying under {target} units can save about Rs {savings:.0f} (estimated)."
            ),
            "marathiBody": (
                f"सतर्कता ({household_name}): सध्याच्या वेगाने या महिन्यात सुमारे {projected:.0f} युनिट होतील "
                f"({target} युनिट टप्प्यापेक्षा {excess:.0f} जास्त). उपाय: {top_cut_mr}. "
                f"{target} युनिटच्या आत राहिल्यास अंदाजे ₹{savings:.0f} वाचू शकतात."
            ),
        }

    return {
        "alertType": "ON_TRACK",
        "subject": f"Meter Mitra Update: On track at {forecast['projectedUnits']:.0f} projected units",
        "englishBody": (
            f"{household_name} is on track for {forecast['projectedUnits']:.0f} units this cycle "
            f"(estimated bill Rs {slab_risk['projectedBill']['totalEstimatedBill']:.0f}). "
            f"Headroom left under {int(round(slab_risk['targetSlabLimit']))} units: "
            f"{slab_risk['unitsHeadroom']:.0f} units."
        ),
        "marathiBody": (
            f"{household_name}: सध्याच्या वापराप्रमाणे या महिन्यात अंदाजे {forecast['projectedUnits']:.0f} युनिट "
            f"आणि अंदाजे बिल ₹{slab_risk['projectedBill']['totalEstimatedBill']:.0f} येईल."
        ),
    }
