# OpenRouter Integration

OpenRouter is the **primary and exclusive external AI gateway** for version 1 of the AI Health Companion backend. No direct OpenAI, Anthropic, or Gemini SDKs are integrated.

## Configuration

Set these environment variables in `.env`:

```env
OPENROUTER_API_KEY=your-openrouter-key
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_TEXT_MODEL=provider/text-model-id
OPENROUTER_VISION_MODEL=provider/vision-model-id
OPENROUTER_APP_URL=https://yourdomain.com
OPENROUTER_APP_TITLE=AI Health Companion
OPENROUTER_TIMEOUT_SECONDS=45
OPENROUTER_MAX_RETRIES=2
OPENROUTER_MODEL_PRICING_JSON={}
```

## Implementation

- Client: `app/ai/providers/openrouter.py` (`OpenRouterClient`)
- Interfaces: `app/ai/providers/base.py` (`LanguageProvider`, `VisionProvider`)
- Schemas: `app/ai/schemas.py` (`MealRecognitionOutput`, `MEAL_RECOGNITION_JSON_SCHEMA`)
- Endpoint used: `POST {OPENROUTER_BASE_URL}/chat/completions` via async `httpx`.
- Vision model capability verification helper: `OpenRouterClient.verify_vision_model_supports_images()` checks `GET /api/v1/models` and verifies `"image"` is in `architecture.input_modalities`.
- Structured outputs: uses `response_format: { type: "json_schema", json_schema: { ..., strict: true } }` and always validates the parsed JSON with Pydantic.

## Error & Safety Behavior

- Missing `OPENROUTER_API_KEY`, `OPENROUTER_TEXT_MODEL`, or `OPENROUTER_VISION_MODEL` does **not** prevent application startup; AI endpoints return HTTP `503` (`INTEGRATION_NOT_CONFIGURED`).
- Bounded retries with exponential backoff on HTTP `429`, HTTP `5xx`, and network/timeout errors.
- Empty responses, invalid JSON, and model refusals are treated as explicit failures (`EXTERNAL_PROVIDER_ERROR`).
- Token usage and estimated costs (explicitly marked `cost_is_estimate=True`) are logged to `ai_usage_logs`. Provider errors are logged to `ai_provider_logs`.
- Deterministic calorie and nutrient calculations **never** use the LLM; they run in `app/nutrition/calculator.py`.

## Live Verification Status

- Live OpenRouter calls are **NOT verified** in this environment because no `OPENROUTER_API_KEY` is configured.
- Unit/API tests validate request formatting, error handling, and Pydantic validation using explicit mock `httpx` transports.
