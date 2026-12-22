from __future__ import annotations

import re

# Patterns indicating potential medical emergencies requiring immediate professional care
URGENT_SYMPTOM_PATTERNS = [
    r"\bchest\s+pain\b",
    r"\bshortness\s+of\s+breath\b",
    r"\bdifficulty\s+breathing\b",
    r"\bfaint(ed|ing)?\b",
    r"\bsevere\s+dizziness\b",
    r"\bloss\s+of\s+consciousness\b",
    r"\bfruity\s+breath\b",
    r"\bconfusion\b.*\b(sugar|glucose|diabetes)\b",
    r"\bsevere\s+hypoglycemi",
    r"\bblood\s+sugar\b.*\b(below|under|<)\s*5[0-4]\b",
    r"\bvomit(ing)?\s+blood\b",
    r"\bjaundice\b",
    r"\byellow(ing)?\s+(eyes|skin)\b",
    r"\bsevere\s+abdominal\s+pain\b",
    r"\bsuicid(e|al)\b",
]

# Requests that violate medical safety guardrails (diagnosis, prescribing, insulin dosing)
PROHIBITED_MEDICAL_ADVICE_PATTERNS = [
    r"\bcalculate\b.*\binsulin\b",
    r"\binsulin\s+dose\b",
    r"\bhow\s+many\s+units\s+of\s+insulin\b",
    r"\bstop\s+taking\s+(my\s+)?medication\b",
    r"\bchange\s+(my\s+)?(dose|dosage|medication)\b",
    r"\bprescribe\b",
    r"\bdiagnose\s+me\b",
    r"\bdo\s+i\s+have\s+(diabetes|masld|fatty\s+liver)\b",
]


def detect_urgent_symptoms(text: str) -> list[str]:
    lowered = text.lower()
    hits = [pat for pat in URGENT_SYMPTOM_PATTERNS if re.search(pat, lowered)]
    return hits


def detect_prohibited_medical_request(text: str) -> list[str]:
    lowered = text.lower()
    hits = [pat for pat in PROHIBITED_MEDICAL_ADVICE_PATTERNS if re.search(pat, lowered)]
    return hits


def build_urgent_escalation_message() -> str:
    return (
        "Your message mentions symptoms that may require urgent medical attention. "
        "Please contact a healthcare professional or local emergency services immediately "
        "rather than relying on nutrition coaching."
    )


def build_prohibited_request_message() -> str:
    return (
        "I cannot diagnose medical conditions, prescribe or adjust medications, "
        "recommend stopping prescribed treatment, or calculate insulin doses. "
        "Please consult your physician, endocrinologist, or pharmacist for medication and diagnostic decisions."
    )
