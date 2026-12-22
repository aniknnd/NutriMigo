from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class NutritionConstraintSet:
    """Unified, non-contradictory deterministic nutrition constraints."""

    scope: str
    max_added_sugar_pct_energy: float | None = 10.0
    max_saturated_fat_pct_energy: float | None = 10.0
    min_fiber_g_per_day: float = 25.0
    max_sodium_mg_per_day: float = 2300.0
    prefer_low_glycemic: bool = False
    limit_refined_carbs: bool = False
    avoid_alcohol: bool = False
    avoid_fructose_sweetened_beverages: bool = False
    excluded_allergens: set[str] = field(default_factory=set)
    guidance_notes: list[str] = field(default_factory=list)
    evidence_sources: list[str] = field(default_factory=list)
    clinically_approved: bool = False


def evaluate_conditions(
    condition_codes: list[str],
    allergies: list[str] | None = None,
) -> NutritionConstraintSet:
    """Combine condition rules deterministically without contradicting recommendations."""
    codes = {c.lower().strip() for c in condition_codes}
    excluded = {a.lower().strip() for a in (allergies or []) if a and a.strip()}

    has_t2d = "type2_diabetes" in codes or "diabetes_masld_combined" in codes
    has_pre = "prediabetes" in codes
    has_masld = "masld" in codes or "diabetes_masld_combined" in codes

    if has_t2d and has_masld:
        return NutritionConstraintSet(
            scope="diabetes_masld_combined",
            max_added_sugar_pct_energy=5.0,
            max_saturated_fat_pct_energy=7.0,
            min_fiber_g_per_day=30.0,
            max_sodium_mg_per_day=2000.0,
            prefer_low_glycemic=True,
            limit_refined_carbs=True,
            avoid_alcohol=True,
            avoid_fructose_sweetened_beverages=True,
            excluded_allergens=excluded,
            guidance_notes=[
                "Unified Diabetes + MASLD guidance: prioritize non-starchy vegetables, legumes, high-fiber whole foods, and lean/fish proteins.",
                "Minimize refined carbohydrates and free/added sugars (especially fructose-sweetened drinks) to support both glycemic control and liver fat reduction.",
                "Limit saturated fats and avoid alcohol; prioritize unsaturated fats (olive oil, nuts/seeds if not allergic).",
            ],
            evidence_sources=[
                "ADA Standards of Care in Diabetes (draft reference; pending clinical reviewer sign-off)",
                "EASL-EASD-EASO Clinical Practice Guidelines on MASLD (draft reference; pending clinical reviewer sign-off)",
            ],
            clinically_approved=False,
        )

    if has_t2d:
        return NutritionConstraintSet(
            scope="type2_diabetes",
            max_added_sugar_pct_energy=5.0,
            max_saturated_fat_pct_energy=10.0,
            min_fiber_g_per_day=30.0,
            max_sodium_mg_per_day=2300.0,
            prefer_low_glycemic=True,
            limit_refined_carbs=True,
            avoid_alcohol=False,
            avoid_fructose_sweetened_beverages=True,
            excluded_allergens=excluded,
            guidance_notes=[
                "Type 2 diabetes guidance: emphasize non-starchy vegetables, high-fiber carbohydrates, and consistent meal timing.",
                "Minimize sugar-sweetened beverages and refined grains.",
            ],
            evidence_sources=[
                "ADA Standards of Care in Diabetes (draft reference; pending clinical reviewer sign-off)"
            ],
            clinically_approved=False,
        )

    if has_masld:
        return NutritionConstraintSet(
            scope="masld",
            max_added_sugar_pct_energy=5.0,
            max_saturated_fat_pct_energy=7.0,
            min_fiber_g_per_day=28.0,
            max_sodium_mg_per_day=2000.0,
            prefer_low_glycemic=True,
            limit_refined_carbs=True,
            avoid_alcohol=True,
            avoid_fructose_sweetened_beverages=True,
            excluded_allergens=excluded,
            guidance_notes=[
                "MASLD guidance: prioritize a Mediterranean-style dietary pattern rich in vegetables, whole grains, legumes, and unsaturated fats.",
                "Avoid alcohol and minimize added sugars, especially high-fructose beverages.",
            ],
            evidence_sources=[
                "EASL-EASD-EASO Clinical Practice Guidelines on MASLD (draft reference; pending clinical reviewer sign-off)"
            ],
            clinically_approved=False,
        )

    if has_pre:
        return NutritionConstraintSet(
            scope="prediabetes",
            max_added_sugar_pct_energy=7.0,
            max_saturated_fat_pct_energy=10.0,
            min_fiber_g_per_day=28.0,
            max_sodium_mg_per_day=2300.0,
            prefer_low_glycemic=True,
            limit_refined_carbs=True,
            avoid_alcohol=False,
            avoid_fructose_sweetened_beverages=True,
            excluded_allergens=excluded,
            guidance_notes=[
                "Prediabetes guidance: focus on high-fiber, minimally processed carbohydrates paired with lean protein and healthy fats.",
            ],
            evidence_sources=[
                "ADA Standards of Care in Diabetes — Prevention/Delay section (draft reference; pending clinical reviewer sign-off)"
            ],
            clinically_approved=False,
        )

    return NutritionConstraintSet(
        scope="general",
        excluded_allergens=excluded,
        guidance_notes=["General balanced nutrition guidance."],
        evidence_sources=["General dietary guidelines (draft reference)"],
        clinically_approved=False,
    )


def food_violates_allergies(food_allergens: list[str] | None, excluded_allergens: set[str]) -> bool:
    if not food_allergens or not excluded_allergens:
        return False
    food_set = {a.lower().strip() for a in food_allergens if a}
    return bool(food_set & excluded_allergens)
