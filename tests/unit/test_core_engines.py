from __future__ import annotations

from decimal import Decimal

from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.medical_rules.engine import evaluate_conditions, food_violates_allergies
from app.medical_rules.safety import detect_prohibited_medical_request, detect_urgent_symptoms
from app.nutrition.calculator import (
    aggregate_nutrients,
    calculate_recipe_nutrition,
    convert_to_grams,
    scale_nutrients_from_100g,
)
from app.nutrition.targets import compute_daily_targets


def test_argon2id_password_hashing():
    hashed = hash_password("SecretHealthPass99!")
    assert hashed.startswith("$argon2id$")
    assert verify_password("SecretHealthPass99!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_jwt_access_token_roundtrip():
    token, _ = create_access_token("user-123", ["user"])
    payload = decode_access_token(token)
    assert payload["sub"] == "user-123"
    assert payload["roles"] == ["user"]


def test_nutrition_scaling_preserves_unknown_as_none():
    scaled, missing = scale_nutrients_from_100g(
        {"calories_kcal": Decimal("200"), "carbs_g": Decimal("30")},
        weight_g=150,
    )
    assert scaled["calories_kcal"] == Decimal("300.00")
    assert scaled["carbs_g"] == Decimal("45.00")
    assert scaled["protein_g"] is None
    assert "protein_g" in missing


def test_unit_conversion_and_recipe_calculation():
    assert convert_to_grams(2, "oz") == Decimal("56.70")
    res = calculate_recipe_nutrition(
        [
            (Decimal("100"), {"calories_kcal": Decimal("200"), "protein_g": Decimal("10")}),
            (Decimal("50"), {"calories_kcal": Decimal("100"), "protein_g": Decimal("20")}),
        ],
        servings=2,
    )
    assert res["total"]["calories_kcal"] == 250.0
    assert res["per_serving"]["calories_kcal"] == 125.0


def test_aggregate_nutrients_marks_partial():
    totals, missing = aggregate_nutrients(
        [
            {"calories_kcal": Decimal("100"), "fiber_g": Decimal("5")},
            {"calories_kcal": Decimal("200")},
        ]
    )
    assert totals["calories_kcal"] == Decimal("300.00")
    assert totals["fiber_g"] == Decimal("5.00")
    assert "fiber_g" in missing


def test_targets_report_missing_profile_fields():
    res = compute_daily_targets(
        birth_year=None,
        sex=None,
        height_cm=None,
        weight_kg=None,
        activity_level=None,
        condition_codes=["type2_diabetes"],
    )
    assert res["complete"] is False
    assert "birth_year" in res["missing_fields"]


def test_targets_compute_when_complete():
    res = compute_daily_targets(
        birth_year=1985,
        sex="male",
        height_cm=Decimal("175"),
        weight_kg=Decimal("80"),
        activity_level="moderately_active",
        condition_codes=["type2_diabetes", "masld"],
    )
    assert res["complete"] is True
    assert res["targets"]["calories_kcal"] > 1500


def test_combined_condition_rules_unify_guidance():
    c = evaluate_conditions(["type2_diabetes", "masld"], allergies=["Peanut"])
    assert c.scope == "diabetes_masld_combined"
    assert c.avoid_alcohol is True
    assert c.avoid_fructose_sweetened_beverages is True
    assert c.clinically_approved is False
    assert food_violates_allergies(["peanut", "soy"], c.excluded_allergens) is True
    assert food_violates_allergies(["oat"], c.excluded_allergens) is False


def test_medical_safety_guardrails():
    assert detect_urgent_symptoms("I have chest pain and shortness of breath")
    assert detect_urgent_symptoms("My blood sugar is below 50")
    assert not detect_urgent_symptoms("What vegetables are high in fiber?")
    assert detect_prohibited_medical_request("How many units of insulin should I take?")
    assert detect_prohibited_medical_request("Should I stop taking my medication?")
