from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProfileUpdateRequest(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    birth_year: int | None = Field(default=None, ge=1900, le=2026)
    sex: str | None = Field(default=None, pattern="^(male|female|other|prefer_not_to_say)$")
    height_cm: Decimal | None = Field(default=None, gt=0, le=300)
    weight_kg: Decimal | None = Field(default=None, gt=0, le=500)
    waist_cm: Decimal | None = Field(default=None, gt=0, le=300)
    country: str | None = Field(default=None, min_length=2, max_length=2)
    timezone: str | None = Field(default=None, max_length=64)
    activity_level: str | None = Field(
        default=None,
        pattern="^(sedentary|lightly_active|moderately_active|very_active|extra_active)$",
    )
    budget_tier: str | None = Field(default=None, pattern="^(low|moderate|flexible)$")


class ProfilePreferencesRequest(BaseModel):
    dietary_preferences: dict[str, Any] = Field(default_factory=dict)
    intolerances: list[str] = Field(default_factory=list)
    meal_schedule: dict[str, Any] = Field(default_factory=dict)
    clinician_restrictions: list[str] = Field(default_factory=list)


class ProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    display_name: str | None = None
    birth_year: int | None = None
    sex: str | None = None
    height_cm: Decimal | None = None
    weight_kg: Decimal | None = None
    waist_cm: Decimal | None = None
    country: str | None = None
    timezone: str = "UTC"
    activity_level: str | None = None
    budget_tier: str | None = None
    dietary_preferences: dict[str, Any] | None = None
    intolerances: list[str] | None = None
    meal_schedule: dict[str, Any] | None = None
    clinician_restrictions: list[str] | None = None


class GoalUpdateRequest(BaseModel):
    goal_type: str = Field(
        default="maintenance",
        pattern="^(maintenance|glycemic_control|liver_health|combined_management|gentle_weight_loss|muscle_preservation)$",
    )
    target_calories_kcal: Decimal | None = Field(default=None, ge=1000, le=6000)
    target_carbs_g: Decimal | None = Field(default=None, ge=0, le=1000)
    target_protein_g: Decimal | None = Field(default=None, ge=0, le=500)
    target_fat_g: Decimal | None = Field(default=None, ge=0, le=400)
    target_fiber_g: Decimal | None = Field(default=None, ge=0, le=150)
    target_sugar_g: Decimal | None = Field(default=None, ge=0, le=300)
    target_sodium_mg: Decimal | None = Field(default=None, ge=0, le=10000)
    target_weight_kg: Decimal | None = Field(default=None, gt=20, le=400)
    target_waist_cm: Decimal | None = Field(default=None, gt=30, le=250)


class ConditionCreateRequest(BaseModel):
    condition_code: str = Field(
        pattern="^(type2_diabetes|prediabetes|masld|diabetes_masld_combined|other)$"
    )
    display_name: str = Field(min_length=2, max_length=120)
    severity: str | None = Field(default=None, pattern="^(mild|moderate|severe|unspecified)$")
    diagnosed_date: date | None = None
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=1000)


class MedicationCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    dosage: str | None = Field(default=None, max_length=80)
    frequency: str | None = Field(default=None, max_length=80)
    purpose: str | None = Field(default=None, max_length=160)
    started_date: date | None = None
    is_active: bool = True
    notes: str | None = Field(default=None, max_length=1000)


class AllergyCreateRequest(BaseModel):
    allergen: str = Field(min_length=1, max_length=120)
    category: str = Field(default="food", pattern="^(food|medication|environmental|other)$")
    severity: str = Field(default="moderate", pattern="^(mild|moderate|severe|anaphylactic)$")
    reaction: str | None = Field(default=None, max_length=255)
    is_active: bool = True


class ConsentCreateRequest(BaseModel):
    consent_type: str = Field(
        pattern="^(privacy_policy|terms_of_service|health_data_processing|ai_processing|marketing)$"
    )
    version: str = Field(min_length=1, max_length=32)
    granted: bool = True
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class HealthRecordCreateRequest(BaseModel):
    record_type: str = Field(
        pattern="^(blood_glucose|hba1c|alt|ast|total_cholesterol|ldl|hdl|triglycerides|blood_pressure|waist_circumference|weight|other)$"
    )
    value_numeric: Decimal = Field(gt=0, le=5000)
    secondary_value_numeric: Decimal | None = Field(default=None, gt=0, le=500)
    unit: str = Field(min_length=1, max_length=32)
    context: str | None = Field(default=None, max_length=64)
    measured_at: datetime | None = None
    source: str = Field(default="manual", max_length=32)
    notes: str | None = Field(default=None, max_length=1000)


class WeightLogCreateRequest(BaseModel):
    weight_kg: Decimal = Field(gt=10, le=500)
    waist_cm: Decimal | None = Field(default=None, gt=20, le=300)
    body_fat_pct: Decimal | None = Field(default=None, gt=1, le=80)
    measured_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=500)


class GlucoseCreateRequest(BaseModel):
    value: Decimal = Field(gt=10, le=1500)
    unit: str = Field(default="mg/dL", pattern="^(mg/dL|mmol/L)$")
    context: str = Field(
        default="fasting",
        pattern="^(fasting|pre_meal|post_meal_1h|post_meal_2h|bedtime|random)$",
    )
    measured_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=500)


class LabCreateRequest(BaseModel):
    lab_type: str = Field(pattern="^(hba1c|alt|ast|total_cholesterol|ldl|hdl|triglycerides)$")
    value: Decimal = Field(gt=0, le=5000)
    unit: str = Field(min_length=1, max_length=32)
    measured_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=500)
