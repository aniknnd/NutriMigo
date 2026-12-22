from __future__ import annotations

from decimal import Decimal
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.exceptions import ExternalProviderError, IntegrationNotConfiguredError
from app.nutrition.calculator import USDA_NUTRIENT_MAP


class USDAFoodDataClient:
    """Client for USDA FoodData Central REST API (https://api.nal.usda.gov/fdc/v1)."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def is_configured(self) -> bool:
        return self.settings.usda_configured

    def _require_key(self) -> str:
        if not self.settings.usda_api_key:
            raise IntegrationNotConfiguredError(
                "USDA FoodData Central API",
                message="USDA_API_KEY is not configured.",
            )
        return self.settings.usda_api_key

    async def search_foods(
        self, query: str, page_size: int = 10, page_number: int = 1
    ) -> dict[str, Any]:
        api_key = self._require_key()
        url = f"{self.settings.usda_base_url}/foods/search"
        params = {
            "api_key": api_key,
            "query": query,
            "pageSize": page_size,
            "pageNumber": page_number,
        }
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            raise ExternalProviderError(
                f"USDA FoodData Central request failed: {exc}",
                code="USDA_API_ERROR",
            ) from exc

    async def get_food(self, fdc_id: int) -> dict[str, Any]:
        api_key = self._require_key()
        url = f"{self.settings.usda_base_url}/food/{fdc_id}"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params={"api_key": api_key})
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            raise ExternalProviderError(
                f"USDA FoodData Central request failed: {exc}",
                code="USDA_API_ERROR",
            ) from exc

    @staticmethod
    def extract_nutrients_per_100g(usda_food: dict[str, Any]) -> dict[str, tuple[Decimal, str]]:
        extracted: dict[str, tuple[Decimal, str]] = {}
        for item in usda_food.get("foodNutrients", []):
            n_info = item.get("nutrient") or {}
            nid = n_info.get("id") or item.get("nutrientId")
            value = item.get("amount") if "amount" in item else item.get("value")
            if nid in USDA_NUTRIENT_MAP and value is not None:
                code, unit = USDA_NUTRIENT_MAP[nid]
                extracted[code] = (Decimal(str(value)), unit)
        return extracted
