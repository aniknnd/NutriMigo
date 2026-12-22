from __future__ import annotations

import os
from pathlib import Path

import pytest_asyncio
from httpx import ASGITransport, AsyncClient

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_nutrimigo.db"
os.environ["EMAIL_PROVIDER"] = "dev_capture"
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["OPENROUTER_TEXT_MODEL"] = ""
os.environ["OPENROUTER_VISION_MODEL"] = ""
os.environ["GOOGLE_PLAY_PACKAGE_NAME"] = ""
os.environ["GOOGLE_PLAY_SERVICE_ACCOUNT_JSON"] = ""
os.environ["GOOGLE_PLAY_RTDN_VERIFICATION_TOKEN"] = "test-rtdn-secret"
os.environ["STORAGE_PATH"] = "./test_storage"

from app.core.config import get_settings
from app.core.rate_limiter import reset_in_memory_limiter
from app.database.base import Base
from app.database.session import dispose_engine, get_engine, get_session_factory
from app.main import app
from app.models.auth import User, UserRole
from app.models.food import Food, FoodNutrient, FoodSource, NutrientDefinition
from app.services.email import clear_dev_outbox


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_test_db():
    get_settings.cache_clear()
    await dispose_engine()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    # Seed minimal core nutrient defs and one food
    factory = get_session_factory()
    async with factory() as db:
        src = FoodSource(code="test_src", name="Test Source", is_verified=True)
        db.add(src)
        await db.flush()
        nd_cal = NutrientDefinition(code="calories_kcal", name="Energy", unit="kcal", usda_nutrient_id=1008)
        nd_carb = NutrientDefinition(code="carbs_g", name="Carbs", unit="g", usda_nutrient_id=1005)
        nd_prot = NutrientDefinition(code="protein_g", name="Protein", unit="g", usda_nutrient_id=1003)
        nd_fat = NutrientDefinition(code="fat_g", name="Fat", unit="g", usda_nutrient_id=1004)
        nd_fib = NutrientDefinition(code="fiber_g", name="Fiber", unit="g", usda_nutrient_id=1079)
        db.add_all([nd_cal, nd_carb, nd_prot, nd_fat, nd_fib])
        await db.flush()

        oats = Food(
            source_id=src.id,
            name="Test Oats",
            category="grains",
            default_serving_g=50,
            allergens=[],
            is_verified=True,
        )
        peanut = Food(
            source_id=src.id,
            name="Test Peanut Butter",
            category="nuts",
            default_serving_g=32,
            allergens=["peanut"],
            is_verified=True,
        )
        db.add_all([oats, peanut])
        await db.flush()
        db.add_all([
            FoodNutrient(food_id=oats.id, nutrient_id=nd_cal.id, amount_per_100g=389, unit="kcal"),
            FoodNutrient(food_id=oats.id, nutrient_id=nd_carb.id, amount_per_100g=66, unit="g"),
            FoodNutrient(food_id=oats.id, nutrient_id=nd_prot.id, amount_per_100g=17, unit="g"),
            FoodNutrient(food_id=oats.id, nutrient_id=nd_fat.id, amount_per_100g=7, unit="g"),
            FoodNutrient(food_id=oats.id, nutrient_id=nd_fib.id, amount_per_100g=10, unit="g"),
            FoodNutrient(food_id=peanut.id, nutrient_id=nd_cal.id, amount_per_100g=588, unit="kcal"),
        ])
        await db.commit()

    yield

    await dispose_engine()
    for p in (Path("test_nutrimigo.db"), Path("test_storage")):
        if p.is_file():
            p.unlink(missing_ok=True)
        elif p.is_dir():
            import shutil
            shutil.rmtree(p, ignore_errors=True)


@pytest_asyncio.fixture(autouse=True)
async def reset_state():
    reset_in_memory_limiter()
    clear_dev_outbox()


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def register_and_login(client: AsyncClient, email: str, password: str = "StrongPass123!") -> dict:
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    assert r.status_code in (201, 409)
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200
    return login.json()["data"]


async def grant_role(email: str, role: str) -> None:
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one()
        db.add(UserRole(user_id=user.id, role=role))
        await db.commit()
