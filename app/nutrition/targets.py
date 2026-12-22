from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.nutrition.calculator import round_nutrient

ACTIVITY_MULTIPLIERS: dict[str, Decimal] = {
    "sedentary": Decimal("1.2"),
    "lightly_active": Decimal("1.375"),
    "moderately_active": Decimal("1.55"),
    "very_active": Decimal("1.725"),
    "extra_active": Decimal("1.9"),
}


def compute_daily_targets(
    *,
    birth_year: int | None,
    sex: str | None,
    height_cm: Decimal | None,
    weight_kg: Decimal | None,
    activity_level: str | None,
    condition_codes: list[str],
    goal_type: str = "maintenance",
) -> dict[str, Any]:
    """Compute baseline deterministic nutrition targets (Mifflin-St Jeor when profile complete).

    Returns explicit missing_fields if required anthropometric data is absent rather
    than inventing clinical assumptions.
    """
    missing_fields: list[str] = []
    if birth_year is None:
        missing_fields.append("birth_year")
    if height_cm is None:
        missing_fields.append("height_cm")
    if weight_kg is None:
        missing_fields.append("weight_kg")
    if sex not in ("male", "female"):
        missing_fields.append("sex")

    if missing_fields:
        return {
            "complete": False,
            "missing_fields": missing_fields,
            "message": (
                "Complete your profile (birth_year, sex, height_cm, weight_kg) "
                "to calculate personalized calorie and macro targets."
            ),
            "targets": None,
        }

    age = max(18, datetime.now(UTC).year - int(birth_year))  # type: ignore[arg-type]
    # Mifflin-St Jeor equation
    bmr = (
        Decimal("10") * Decimal(str(weight_kg))
        + Decimal("6.25") * Decimal(str(height_cm))
        - Decimal("5") * Decimal(age)
        + (Decimal("5") if sex == "male" else Decimal("-161"))
    )
    multiplier = ACTIVITY_MULTIPLIERS.get(activity_level or "sedentary", Decimal("1.2"))
    tdee = bmr * multiplier

    # Safe energy adjustment: never go below conservative clinical safety floor (1200 kcal F / 1500 kcal M)
    floor = Decimal("1500") if sex == "male" else Decimal("1200")
    target_kcal = tdee
    if goal_type == "gentle_weight_loss":
        target_kcal = max(floor, tdee - Decimal("350"))
    target_kcal = round_nutrient(target_kcal, "1")

    has_diabetes = any(
        c in ("type2_diabetes", "prediabetes", "diabetes_masld_combined") for c in condition_codes
    )
    has_masld = any(c in ("masld", "diabetes_masld_combined") for c in condition_codes)

    if has_diabetes or has_masld:
        # Moderate carbohydrate, higher fiber, controlled saturated fat & sodium
        carb_pct = Decimal("0.40")
        protein_pct = Decimal("0.25")
        fat_pct = Decimal("0.35")
        fiber_g = Decimal("30")
        sodium_mg = Decimal("2000")
        saturated_fat_g = round_nutrient((target_kcal * Decimal("0.08")) / Decimal("9"), "1")
    else:
        carb_pct = Decimal("0.45")
        protein_pct = Decimal("0.25")
        fat_pct = Decimal("0.30")
        fiber_g = Decimal("28")
        sodium_mg = Decimal("2300")
        saturated_fat_g = round_nutrient((target_kcal * Decimal("0.10")) / Decimal("9"), "1")

    return {
        "complete": True,
        "missing_fields": [],
        "formula": "Mifflin-St Jeor (educational baseline; confirm with clinician/dietitian)",
        "targets": {
            "calories_kcal": float(target_kcal),
            "carbs_g": float(round_nutrient((target_kcal * carb_pct) / Decimal("4"), "1")),
            "protein_g": float(round_nutrient((target_kcal * protein_pct) / Decimal("4"), "1")),
            "fat_g": float(round_nutrient((target_kcal * fat_pct) / Decimal("9"), "1")),
            "saturated_fat_g": float(saturated_fat_g),
            "fiber_g": float(fiber_g),
            "sodium_mg": float(sodium_mg),
        },
        "condition_scope": condition_codes,
        "disclaimer": (
            "Targets are informational estimates, not individualized medical prescriptions."
        ),
    }
