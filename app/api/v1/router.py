from fastapi import APIRouter

from app.api.v1 import (
    admin,
    allergies,
    assistant,
    auth,
    conditions,
    consents,
    data_export,
    diet_plans,
    foods,
    health_records,
    meal_scanner,
    meals,
    medications,
    nutrition,
    profiles,
    recipes,
    reports,
    subscriptions,
    uploads,
    usage,
)

api_router = APIRouter()

api_router.include_router(auth.router)
api_router.include_router(profiles.router)
api_router.include_router(conditions.router)
api_router.include_router(medications.router)
api_router.include_router(allergies.router)
api_router.include_router(consents.router)
api_router.include_router(foods.router)
api_router.include_router(recipes.router)
api_router.include_router(nutrition.router)
api_router.include_router(uploads.router)
api_router.include_router(meal_scanner.router)
api_router.include_router(meals.router)
api_router.include_router(diet_plans.router)
api_router.include_router(assistant.router)
api_router.include_router(health_records.router)
api_router.include_router(reports.router)
api_router.include_router(subscriptions.router)
api_router.include_router(usage.router)
api_router.include_router(data_export.router)
api_router.include_router(admin.router)
