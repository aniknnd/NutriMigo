from __future__ import annotations

import asyncio
import json
import time
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.providers.base import (
    AIResponseMeta,
    LanguageProvider,
    TextCompletionResult,
    VisionProvider,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ExternalProviderError,
    IntegrationNotConfiguredError,
    RateLimitError,
)
from app.core.logging import get_logger
from app.models.ai import AIProviderLog, AIUsageLog

logger = get_logger("openrouter")


def estimate_cost_usd(
    settings: Settings, model: str, input_tokens: int, output_tokens: int
) -> Decimal:
    pricing = settings.model_pricing.get(model)
    if not pricing:
        return Decimal("0")
    in_price = Decimal(str(pricing.get("input_per_1m", 0)))
    out_price = Decimal(str(pricing.get("output_per_1m", 0)))
    cost = (Decimal(input_tokens) * in_price + Decimal(output_tokens) * out_price) / Decimal(
        "1000000"
    )
    return cost.quantize(Decimal("0.000001"))


class OpenRouterClient(LanguageProvider, VisionProvider):
    """Exclusive v1 AI gateway using OpenRouter's /chat/completions API via async httpx."""

    def __init__(
        self,
        settings: Settings | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._http_client = http_client

    def is_configured(self) -> bool:
        return self.settings.openrouter_configured

    def is_text_configured(self) -> bool:
        return self.settings.openrouter_text_configured

    def is_vision_configured(self) -> bool:
        return self.settings.openrouter_vision_configured

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self.settings.openrouter_app_url,
            "X-Title": self.settings.openrouter_app_title,
        }

    def _require_text_config(self) -> str:
        if not self.settings.openrouter_configured:
            raise IntegrationNotConfiguredError(
                "OpenRouter API",
                message="OPENROUTER_API_KEY is not configured. AI features are unavailable.",
            )
        if not self.settings.openrouter_text_model:
            raise IntegrationNotConfiguredError(
                "OpenRouter Text Model",
                message="OPENROUTER_TEXT_MODEL is not configured.",
            )
        return self.settings.openrouter_text_model

    def _require_vision_config(self) -> str:
        if not self.settings.openrouter_configured:
            raise IntegrationNotConfiguredError(
                "OpenRouter API",
                message="OPENROUTER_API_KEY is not configured. Vision AI features are unavailable.",
            )
        if not self.settings.openrouter_vision_model:
            raise IntegrationNotConfiguredError(
                "OpenRouter Vision Model",
                message="OPENROUTER_VISION_MODEL is not configured.",
            )
        return self.settings.openrouter_vision_model

    async def verify_vision_model_supports_images(self, model_id: str | None = None) -> dict[str, Any]:
        """Query OpenRouter /models to verify architecture.input_modalities includes 'image'."""
        target = model_id or self._require_vision_config()
        url = f"{self.settings.openrouter_base_url}/models"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                models = resp.json().get("data", [])
        except httpx.HTTPError as exc:
            raise ExternalProviderError(
                f"Failed to query OpenRouter model catalog: {exc}",
                code="OPENROUTER_CATALOG_ERROR",
            ) from exc

        for m in models:
            if m.get("id") == target:
                input_modalities = (m.get("architecture") or {}).get("input_modalities") or []
                return {
                    "model": target,
                    "found": True,
                    "input_modalities": input_modalities,
                    "supports_image": "image" in input_modalities,
                }
        return {
            "model": target,
            "found": False,
            "input_modalities": [],
            "supports_image": False,
        }

    async def _post_chat_completions(
        self,
        payload: dict[str, Any],
        *,
        request_id: str,
        image_count: int = 0,
    ) -> TextCompletionResult:
        url = f"{self.settings.openrouter_base_url}/chat/completions"
        model = str(payload.get("model", ""))
        max_retries = max(0, self.settings.openrouter_max_retries)
        last_error: str | None = None
        start = time.monotonic()

        for attempt in range(max_retries + 1):
            try:
                if self._http_client is not None:
                    resp = await self._http_client.post(
                        url,
                        headers=self._headers(),
                        json=payload,
                        timeout=self.settings.openrouter_timeout_seconds,
                    )
                else:
                    async with httpx.AsyncClient(
                        timeout=self.settings.openrouter_timeout_seconds
                    ) as client:
                        resp = await client.post(url, headers=self._headers(), json=payload)

                if resp.status_code == 429:
                    last_error = "OpenRouter rate limit exceeded (HTTP 429)"
                    if attempt < max_retries:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    raise RateLimitError(last_error, code="OPENROUTER_RATE_LIMITED")

                if resp.status_code >= 500:
                    last_error = f"OpenRouter upstream error (HTTP {resp.status_code})"
                    if attempt < max_retries:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    raise ExternalProviderError(last_error, code="OPENROUTER_UPSTREAM_ERROR")

                if resp.status_code >= 400:
                    raise ExternalProviderError(
                        f"OpenRouter rejected request (HTTP {resp.status_code}).",
                        code="OPENROUTER_REQUEST_ERROR",
                    )

                body = resp.json()
                choices = body.get("choices") or []
                if not choices:
                    raise ExternalProviderError(
                        "OpenRouter returned no choices.",
                        code="OPENROUTER_EMPTY_RESPONSE",
                    )
                message = choices[0].get("message") or {}
                if message.get("refusal"):
                    raise ExternalProviderError(
                        "Model refused the request.",
                        code="OPENROUTER_MODEL_REFUSAL",
                    )
                content = message.get("content") or ""
                if not isinstance(content, str) or not content.strip():
                    raise ExternalProviderError(
                        "OpenRouter returned empty content.",
                        code="OPENROUTER_EMPTY_RESPONSE",
                    )

                usage = body.get("usage") or {}
                input_tokens = int(usage.get("prompt_tokens") or 0)
                output_tokens = int(usage.get("completion_tokens") or 0)
                latency_ms = int((time.monotonic() - start) * 1000)
                est_cost = estimate_cost_usd(self.settings, model, input_tokens, output_tokens)

                parsed_json: dict[str, Any] | None = None
                if "response_format" in payload:
                    try:
                        parsed = json.loads(content)
                        if isinstance(parsed, dict):
                            parsed_json = parsed
                    except json.JSONDecodeError as exc:
                        raise ExternalProviderError(
                            "OpenRouter returned invalid JSON for structured output.",
                            code="OPENROUTER_INVALID_JSON",
                        ) from exc

                return TextCompletionResult(
                    content=content,
                    parsed_json=parsed_json,
                    meta=AIResponseMeta(
                        provider="openrouter",
                        model=body.get("model") or model,
                        request_id=request_id,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        image_count=image_count,
                        estimated_cost_usd=float(est_cost),
                        cost_is_estimate=True,
                        retry_count=attempt,
                        latency_ms=latency_ms,
                    ),
                )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = f"OpenRouter network/timeout error: {type(exc).__name__}"
                logger.warning("openrouter_retry", attempt=attempt, error=last_error)
                if attempt < max_retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                raise ExternalProviderError(last_error, code="OPENROUTER_TIMEOUT") from exc

        raise ExternalProviderError(last_error or "OpenRouter request failed.")

    async def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        request_id: str,
        json_schema: dict[str, Any] | None = None,
        schema_name: str = "response",
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> TextCompletionResult:
        model = self._require_text_config()
        effective_max_tokens = min(
            max_tokens or self.settings.openrouter_text_max_tokens,
            self.settings.openrouter_text_max_tokens,
        )
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
        }
        if json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": json_schema,
                },
            }
        return await self._post_chat_completions(payload, request_id=request_id, image_count=0)

    async def analyze_image(
        self,
        prompt: str,
        image_data_url: str,
        *,
        request_id: str,
        json_schema: dict[str, Any] | None = None,
        schema_name: str = "meal_recognition",
        system_prompt: str | None = None,
        max_tokens: int | None = None,
    ) -> TextCompletionResult:
        model = self._require_vision_config()
        effective_max_tokens = min(
            max_tokens or self.settings.openrouter_vision_max_tokens,
            self.settings.openrouter_vision_max_tokens,
        )
        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": image_data_url}},
                ],
            }
        )
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": effective_max_tokens,
        }
        if json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": json_schema,
                },
            }
        return await self._post_chat_completions(payload, request_id=request_id, image_count=1)


async def log_ai_usage(
    db: AsyncSession,
    *,
    user_id,
    feature: str,
    meta: AIResponseMeta,
    status: str = "success",
) -> None:
    db.add(
        AIUsageLog(
            user_id=user_id,
            provider=meta.provider,
            model=meta.model,
            feature=feature,
            request_id=meta.request_id,
            input_tokens=meta.input_tokens,
            output_tokens=meta.output_tokens,
            image_count=meta.image_count,
            estimated_cost_usd=Decimal(str(meta.estimated_cost_usd)),
            currency="USD",
            cost_is_estimate=True,
            status=status,
            retry_count=meta.retry_count,
            latency_ms=meta.latency_ms,
        )
    )


async def log_provider_error(
    db: AsyncSession,
    *,
    request_id: str,
    model: str | None,
    endpoint: str,
    error_type: str,
    error_message: str,
    http_status: int | None = None,
    retry_attempt: int = 0,
) -> None:
    db.add(
        AIProviderLog(
            request_id=request_id,
            provider="openrouter",
            model=model,
            endpoint=endpoint,
            http_status=http_status,
            error_type=error_type,
            error_message=error_message[:1000],
            retry_attempt=retry_attempt,
        )
    )
