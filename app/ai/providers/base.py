from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel


class AIResponseMeta(BaseModel):
    provider: str = "openrouter"
    model: str
    request_id: str
    input_tokens: int = 0
    output_tokens: int = 0
    image_count: int = 0
    estimated_cost_usd: float = 0.0
    cost_is_estimate: bool = True
    retry_count: int = 0
    latency_ms: int = 0


class TextCompletionResult(BaseModel):
    content: str
    parsed_json: dict[str, Any] | None = None
    meta: AIResponseMeta


class LanguageProvider(ABC):
    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    async def generate_text(
        self,
        messages: list[dict[str, Any]],
        *,
        request_id: str,
        json_schema: dict[str, Any] | None = None,
        schema_name: str = "response",
        temperature: float = 0.2,
    ) -> TextCompletionResult: ...


class VisionProvider(ABC):
    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    async def analyze_image(
        self,
        prompt: str,
        image_data_url: str,
        *,
        request_id: str,
        json_schema: dict[str, Any] | None = None,
        schema_name: str = "meal_recognition",
        system_prompt: str | None = None,
    ) -> TextCompletionResult: ...
