from __future__ import annotations

import json

import httpx
import pytest

from app.ai.providers.openrouter import OpenRouterClient
from app.ai.schemas import MEAL_RECOGNITION_JSON_SCHEMA, MealRecognitionOutput
from app.core.config import Settings
from app.core.exceptions import ExternalProviderError, IntegrationNotConfiguredError


def test_openrouter_missing_key_raises_not_configured():
    settings = Settings(openrouter_api_key=None, openrouter_text_model="test/model")
    client = OpenRouterClient(settings=settings)
    assert client.is_configured() is False
    with pytest.raises(IntegrationNotConfiguredError):
        client._require_text_config()


@pytest.mark.asyncio
async def test_openrouter_mock_structured_vision_response():
    """Explicitly mocked OpenRouter transport test (NOT a live API call)."""
    mock_body = {
        "id": "gen-mock-1",
        "model": "mock/vision-model",
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "items": [
                                {
                                    "food_name": "Steamed Broccoli",
                                    "possible_ingredients": ["broccoli"],
                                    "preparation_method": "steamed",
                                    "estimated_weight_g": 120,
                                    "min_estimated_weight_g": 90,
                                    "max_estimated_weight_g": 150,
                                    "confidence": 0.86,
                                    "uncertainty_note": "Estimate only",
                                }
                            ],
                            "overall_confidence": 0.86,
                            "clarification_questions": ["Was any oil or butter added?"],
                        }
                    )
                }
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 60},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(200, json=mock_body)

    settings = Settings(
        openrouter_api_key="sk-or-mock-key",
        openrouter_vision_model="mock/vision-model",
        openrouter_model_pricing_json='{"mock/vision-model": {"input_per_1m": 1.0, "output_per_1m": 2.0}}',
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = OpenRouterClient(settings=settings, http_client=http)
        res = await client.analyze_image(
            prompt="Identify foods",
            image_data_url="data:image/png;base64,iVBORw0KGgo=",
            request_id="req-mock-1",
            json_schema=MEAL_RECOGNITION_JSON_SCHEMA,
        )
        parsed = MealRecognitionOutput.model_validate(res.parsed_json)
        assert parsed.items[0].food_name == "Steamed Broccoli"
        assert res.meta.input_tokens == 120
        assert res.meta.cost_is_estimate is True


@pytest.mark.asyncio
async def test_openrouter_mock_invalid_json_fails():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]})

    settings = Settings(openrouter_api_key="sk-or-mock", openrouter_text_model="mock/text")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = OpenRouterClient(settings=settings, http_client=http)
        with pytest.raises(ExternalProviderError) as exc:
            await client.generate_text(
                [{"role": "user", "content": "hi"}],
                request_id="req-bad-json",
                json_schema={"type": "object"},
            )
        assert exc.value.code == "OPENROUTER_INVALID_JSON"


@pytest.mark.asyncio
async def test_openrouter_mock_refusal_fails():
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "", "refusal": "Cannot comply"}}]}
        )

    settings = Settings(openrouter_api_key="sk-or-mock", openrouter_text_model="mock/text")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        client = OpenRouterClient(settings=settings, http_client=http)
        with pytest.raises(ExternalProviderError) as exc:
            await client.generate_text([{"role": "user", "content": "hi"}], request_id="req-refuse")
        assert exc.value.code == "OPENROUTER_MODEL_REFUSAL"
