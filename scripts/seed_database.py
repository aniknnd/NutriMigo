"""Idempotent database seeding script for nutrient definitions, sources, sample foods, and subscription products."""
from __future__ import annotations

import asyncio
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database.session import get_session_factory
from app.models.food import Food, FoodNutrient, FoodSource, NutrientDefinition
from app.models.subscription import SubscriptionProduct

CORE_NUTRIENT_DEFS = [
    ("calories_kcal", "Energy", "kcal", 1008, "macro", 1),
    ("carbs_g", "Carbohydrate, by difference", "g", 1005, "macro", 2),
    ("protein_g", "Protein", "g", 1003, "macro", 3),
    ("fat_g", "Total lipid (fat)", "g", 1004, "macro", 4),
    ("saturated_fat_g", "Fatty acids, total saturated", "g", 1258, "lipid", 5),
    ("fiber_g", "Fiber, total dietary", "g", 1079, "carb", 6),
    ("sugar_g", "Total Sugars", "g", 2000, "carb", 7),
    ("added_sugar_g", "Sugars, added", "g", 1235, "carb", 8),
    ("sodium_mg", "Sodium, Na", "mg", 1093, "mineral", 9),
]

SUBSCRIPTION_PRODUCTS = [
    {
        "product_id": "premium_monthly",
        "base_plan_id": "monthly",
        "name": "AI Health Companion Premium (Monthly)",
        "description": "Higher AI food scan quotas, personalized 7-day diet plans, and AI assistant.",
        "tier": "premium",
        "billing_period": "P1M",
        "price_usd": Decimal("9.99"),
        "entitlements": ["ai_meal_scan", "ai_assistant", "diet_planner_7day", "advanced_reports"],
    },
    {
        "product_id": "premium_annual",
        "base_plan_id": "annual",
        "name": "AI Health Companion Premium (Annual)",
        "description": "Annual subscription with all Premium features.",
        "tier": "premium",
        "billing_period": "P1Y",
        "price_usd": Decimal("79.99"),
        "entitlements": ["ai_meal_scan", "ai_assistant", "diet_planner_7day", "advanced_reports"],
    },
]

# Placeholder seed foods marked explicitly as unverified starter entries
STARTER_FOODS = [
    {
        "name": "Rolled Oats, dry (starter)",
        "category": "grains",
        "default_serving_name": "half cup",
        "default_serving_g": Decimal("40.00"),
        "allergens": [],
        "dietary_tags": ["vegetarian", "high_fiber"],
        "nutrients": {
            "calories_kcal": Decimal("389"),
            "carbs_g": Decimal("66.3"),
            "protein_g": Decimal("16.9"),
            "fat_g": Decimal("6.9"),
            "saturated_fat_g": Decimal("1.2"),
            "fiber_g": Decimal("10.6"),
            "sugar_g": Decimal("0"),
            "sodium_mg": Decimal("2"),
        },
    },
    {
        "name": "Chicken Breast, grilled (starter)",
        "category": "protein",
        "default_serving_name": "1 fillet",
        "default_serving_g": Decimal("120.00"),
        "allergens": [],
        "dietary_tags": ["high_protein", "low_carb"],
        "nutrients": {
            "calories_kcal": Decimal("165"),
            "carbs_g": Decimal("0"),
            "protein_g": Decimal("31"),
            "fat_g": Decimal("3.6"),
            "saturated_fat_g": Decimal("1.0"),
            "fiber_g": Decimal("0"),
            "sugar_g": Decimal("0"),
            "sodium_mg": Decimal("74"),
        },
    },
    {
        "name": "Broccoli, steamed (starter)",
        "category": "vegetables",
        "default_serving_name": "1 cup",
        "default_serving_g": Decimal("150.00"),
        "allergens": [],
        "dietary_tags": ["vegetarian", "vegan", "non_starchy"],
        "nutrients": {
            "calories_kcal": Decimal("35"),
            "carbs_g": Decimal("7.2"),
            "protein_g": Decimal("2.4"),
            "fat_g": Decimal("0.4"),
            "saturated_fat_g": Decimal("0.1"),
            "fiber_g": Decimal("3.3"),
            "sugar_g": Decimal("1.4"),
            "sodium_mg": Decimal("41"),
        },
    },
]


async def seed() -> None:
    factory = get_session_factory()
    async with factory() as db:
        # Food sources
        src = (
            await db.execute(select(FoodSource).where(FoodSource.code == "starter_seed"))
        ).scalar_one_or_none()
        if src is None:
            src = FoodSource(
                code="starter_seed",
                name="Starter Seed Reference (verify against USDA FDC before production)",
                is_verified=False,
            )
            db.add(src)
            await db.flush()

        # Nutrient definitions
        nd_map: dict[str, NutrientDefinition] = {}
        for code, name, unit, usda_id, cat, order in CORE_NUTRIENT_DEFS:
            nd = (
                await db.execute(select(NutrientDefinition).where(NutrientDefinition.code == code))
            ).scalar_one_or_none()
            if nd is None:
                nd = NutrientDefinition(
                    code=code,
                    name=name,
                    unit=unit,
                    usda_nutrient_id=usda_id,
                    category=cat,
                    display_order=order,
                )
                db.add(nd)
                await db.flush()
            nd_map[code] = nd

        # Starter foods
        for f_data in STARTER_FOODS:
            existing = (
                await db.execute(select(Food).where(Food.name == f_data["name"]))
            ).scalar_one_or_none()
            if existing is None:
                food = Food(
                    source_id=src.id,
                    name=f_data["name"],
                    category=f_data["category"],
                    default_serving_name=f_data["default_serving_name"],
                    default_serving_g=f_data["default_serving_g"],
                    allergens=f_data["allergens"],
                    dietary_tags=f_data["dietary_tags"],
                    data_quality="starter_seed",
                    is_verified=False,
                )
                db.add(food)
                await db.flush()
                for n_code, amount in f_data["nutrients"].items():
                    nd = nd_map[n_code]
                    db.add(
                        FoodNutrient(
                            food_id=food.id,
                            nutrient_id=nd.id,
                            amount_per_100g=amount,
                            unit=nd.unit,
                            provenance="starter_seed",
                        )
                    )

        # Subscription products
        for p in SUBSCRIPTION_PRODUCTS:
            existing_p = (
                await db.execute(
                    select(SubscriptionProduct).where(
                        SubscriptionProduct.product_id == p["product_id"]
                    )
                )
            ).scalar_one_or_none()
            if existing_p is None:
                db.add(SubscriptionProduct(**p))

        await db.commit()
    print("Database seed completed.")


if __name__ == "__main__":
    asyncio.run(seed())
