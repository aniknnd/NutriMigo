from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

# Standard nutrient keys tracked across calculations & snapshots
CORE_NUTRIENTS = (
    "calories_kcal",
    "carbs_g",
    "protein_g",
    "fat_g",
    "saturated_fat_g",
    "fiber_g",
    "sugar_g",
    "added_sugar_g",
    "sodium_mg",
)

# Standard USDA FoodData Central nutrient IDs -> internal nutrient codes
USDA_NUTRIENT_MAP: dict[int, tuple[str, str]] = {
    1008: ("calories_kcal", "kcal"),
    1005: ("carbs_g", "g"),
    1003: ("protein_g", "g"),
    1004: ("fat_g", "g"),
    1258: ("saturated_fat_g", "g"),
    1079: ("fiber_g", "g"),
    2000: ("sugar_g", "g"),
    1235: ("added_sugar_g", "g"),
    1093: ("sodium_mg", "mg"),
}

# Unit conversion factors to grams (for mass)
MASS_TO_GRAMS: dict[str, Decimal] = {
    "g": Decimal("1"),
    "gram": Decimal("1"),
    "grams": Decimal("1"),
    "kg": Decimal("1000"),
    "oz": Decimal("28.3495"),
    "lb": Decimal("453.592"),
    "mg": Decimal("0.001"),
}


def round_nutrient(value: Decimal, places: str = "0.01") -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def convert_to_grams(quantity: Decimal | float | int, unit: str) -> Decimal:
    q = Decimal(str(quantity))
    factor = MASS_TO_GRAMS.get(unit.lower().strip())
    if factor is None:
        raise ValueError(f"Unsupported mass unit: '{unit}'")
    return round_nutrient(q * factor)


def scale_nutrients_from_100g(
    nutrients_per_100g: dict[str, Decimal | None],
    weight_g: Decimal | float | int,
    tracked_keys: tuple[str, ...] = CORE_NUTRIENTS,
) -> tuple[dict[str, Decimal | None], list[str]]:
    """Deterministic formula: nutrient = weight_g * amount_per_100g / 100.

    Unknown values remain None and are reported in missing_nutrients rather
    than silently converted to zero.
    """
    w = Decimal(str(weight_g))
    if w < 0:
        raise ValueError("Ingredient weight cannot be negative.")
    factor = w / Decimal("100")
    result: dict[str, Decimal | None] = {}
    missing: list[str] = []

    for key in tracked_keys:
        base = nutrients_per_100g.get(key)
        if base is None:
            result[key] = None
            missing.append(key)
        else:
            result[key] = round_nutrient(Decimal(str(base)) * factor)

    return result, missing


def aggregate_nutrients(
    items: list[dict[str, Decimal | None]],
    tracked_keys: tuple[str, ...] = CORE_NUTRIENTS,
) -> tuple[dict[str, Decimal | None], list[str]]:
    """Aggregate nutrient dicts across multiple items without treating None as 0."""
    totals: dict[str, Decimal | None] = {}
    missing: list[str] = []

    for key in tracked_keys:
        known_values = [
            Decimal(str(item[key])) for item in items if item.get(key) is not None
        ]
        if not known_values:
            totals[key] = None
            missing.append(key)
        else:
            totals[key] = round_nutrient(sum(known_values, Decimal("0")))
            if len(known_values) < len(items):
                missing.append(key)

    return totals, missing


def serialize_nutrient_dict(data: dict[str, Decimal | None]) -> dict[str, float | None]:
    return {k: float(v) if v is not None else None for k, v in data.items()}


def calculate_recipe_nutrition(
    ingredient_entries: list[tuple[Decimal, dict[str, Decimal | None]]],
    servings: int = 1,
) -> dict[str, Any]:
    """Calculate total and per-serving recipe nutrition deterministically."""
    if servings < 1:
        raise ValueError("Servings must be at least 1.")
    item_results: list[dict[str, Decimal | None]] = []
    for weight_g, per_100g in ingredient_entries:
        scaled, _ = scale_nutrients_from_100g(per_100g, weight_g)
        item_results.append(scaled)

    totals, missing = aggregate_nutrients(item_results)
    per_serving: dict[str, Decimal | None] = {
        k: round_nutrient(v / Decimal(servings)) if v is not None else None
        for k, v in totals.items()
    }
    return {
        "total": serialize_nutrient_dict(totals),
        "per_serving": serialize_nutrient_dict(per_serving),
        "missing_or_partial_nutrients": missing,
        "servings": servings,
    }
