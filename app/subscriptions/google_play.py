from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalProviderError, IntegrationNotConfiguredError

GOOGLE_PLAY_API_BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3"

# Map official Google Play SubscriptionPurchaseV2 states to internal statuses
GOOGLE_STATE_MAP: dict[str, tuple[str, bool]] = {
    "SUBSCRIPTION_STATE_ACTIVE": ("active", True),
    "SUBSCRIPTION_STATE_IN_GRACE_PERIOD": ("grace_period", True),
    "SUBSCRIPTION_STATE_CANCELED": ("canceled", False),
    "SUBSCRIPTION_STATE_ON_HOLD": ("account_hold", False),
    "SUBSCRIPTION_STATE_PAUSED": ("paused", False),
    "SUBSCRIPTION_STATE_EXPIRED": ("expired", False),
    "SUBSCRIPTION_STATE_PENDING": ("pending", False),
    "SUBSCRIPTION_STATE_UNSPECIFIED": ("unknown", False),
}


class GooglePlayClient:
    """Adapter for Google Play Developer API (purchases.subscriptionsv2.get & acknowledge)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def is_configured(self) -> bool:
        return self.settings.google_play_configured

    def _require_configured(self) -> str:
        if not self.is_configured or not self.settings.google_play_package_name:
            raise IntegrationNotConfiguredError(
                "Google Play Developer API",
                message=(
                    "GOOGLE_PLAY_PACKAGE_NAME and GOOGLE_PLAY_SERVICE_ACCOUNT_JSON "
                    "are not configured. Live purchase verification is unavailable."
                ),
            )
        return self.settings.google_play_package_name

    async def get_subscription_v2(self, purchase_token: str, access_token: str | None = None) -> dict[str, Any]:
        """Call GET /applications/{packageName}/purchases/subscriptionsv2/tokens/{token}."""
        package_name = self._require_configured()
        if not access_token:
            raise IntegrationNotConfiguredError(
                "Google Play OAuth2",
                message="Service account OAuth2 token exchange is required for live Google Play API calls.",
            )
        url = (
            f"{GOOGLE_PLAY_API_BASE}/applications/{package_name}"
            f"/purchases/subscriptionsv2/tokens/{purchase_token}"
        )
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers={"Authorization": f"Bearer {access_token}"})
                resp.raise_for_status()
                return resp.json()
        except httpx.HTTPError as exc:
            raise ExternalProviderError(
                f"Google Play verification request failed: {exc}",
                code="GOOGLE_PLAY_API_ERROR",
            ) from exc

    async def acknowledge_subscription(
        self, subscription_id: str, purchase_token: str, access_token: str | None = None
    ) -> None:
        package_name = self._require_configured()
        if not access_token:
            raise IntegrationNotConfiguredError("Google Play OAuth2")
        url = (
            f"{GOOGLE_PLAY_API_BASE}/applications/{package_name}"
            f"/purchases/subscriptions/{subscription_id}/tokens/{purchase_token}:acknowledge"
        )
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {access_token}"},
                    json={},
                )
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise ExternalProviderError(
                f"Google Play acknowledge failed: {exc}",
                code="GOOGLE_PLAY_API_ERROR",
            ) from exc

    @staticmethod
    def map_google_state(subscription_state: str) -> tuple[str, bool]:
        return GOOGLE_STATE_MAP.get(subscription_state, ("unknown", False))

    @staticmethod
    def parse_expiry(raw_v2: dict[str, Any]) -> datetime | None:
        line_items = raw_v2.get("lineItems") or []
        if not line_items:
            return None
        exp = line_items[0].get("expiryTime")
        if not exp:
            return None
        try:
            return datetime.fromisoformat(exp.replace("Z", "+00:00")).astimezone(UTC)
        except ValueError:
            return None
