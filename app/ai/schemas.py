from __future__ import annotations

from pydantic import BaseModel, Field


class RecognizedFoodItem(BaseModel):
    food_name: str = Field(min_length=1, max_length=200)
    possible_ingredients: list[str] = Field(default_factory=list)
    preparation_method: str | None = None
    estimated_weight_g: float = Field(gt=0, le=5000)
    min_estimated_weight_g: float = Field(gt=0, le=5000)
    max_estimated_weight_g: float = Field(gt=0, le=5000)
    confidence: float = Field(ge=0.0, le=1.0)
    uncertainty_note: str | None = None


class MealRecognitionOutput(BaseModel):
    items: list[RecognizedFoodItem] = Field(default_factory=list)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    clarification_questions: list[str] = Field(default_factory=list)
    photo_measurement_disclaimer: str = (
        "Portion weights from photographs are visual estimates, not exact measurements."
    )


MEAL_RECOGNITION_JSON_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "food_name": {"type": "string"},
                    "possible_ingredients": {"type": "array", "items": {"type": "string"}},
                    "preparation_method": {"type": ["string", "null"]},
                    "estimated_weight_g": {"type": "number"},
                    "min_estimated_weight_g": {"type": "number"},
                    "max_estimated_weight_g": {"type": "number"},
                    "confidence": {"type": "number"},
                    "uncertainty_note": {"type": ["string", "null"]},
                },
                "required": [
                    "food_name",
                    "possible_ingredients",
                    "estimated_weight_g",
                    "min_estimated_weight_g",
                    "max_estimated_weight_g",
                    "confidence",
                ],
                "additionalProperties": False,
            },
        },
        "overall_confidence": {"type": "number"},
        "clarification_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["items", "overall_confidence", "clarification_questions"],
    "additionalProperties": False,
}


class AssistantStructuredOutput(BaseModel):
    reply: str
    follow_up_questions: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    safety_escalation: bool = False
