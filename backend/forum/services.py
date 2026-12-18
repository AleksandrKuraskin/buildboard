"""Moderation and duplicate-detection services for user-created forum categories."""

from __future__ import annotations

import json
import logging
import re
from difflib import SequenceMatcher
from typing import Any

from django.utils.text import slugify
from google.genai import types

from agents.llm import AIConfigurationError, LLMClient, LLMRequestError, get_model_for_agent

from .models import ForumCategory

logger = logging.getLogger(__name__)

_PROFANITY_PATTERNS = re.compile(
    r"\b(fuck|shit|bitch|asshole|cunt|nigger|faggot|retard|porn|xxx|viagra|casino|crypto\s*scam)\b",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _find_local_similar_category(name: str, existing: list[ForumCategory]) -> ForumCategory | None:
    """Fast deterministic similarity check against existing forum categories."""
    norm = _normalize(name)
    slug = slugify(name)
    words = set(norm.split())

    for cat in existing:
        cat_norm = _normalize(cat.name)
        if cat_norm == norm or cat.slug == slug:
            return cat
        ratio = SequenceMatcher(None, norm, cat_norm).ratio()
        if ratio >= 0.78:
            return cat
        cat_words = set(cat_norm.split())
        if words and cat_words:
            overlap = len(words & cat_words) / min(len(words), len(cat_words))
            if overlap >= 0.8 and abs(len(words) - len(cat_words)) <= 1:
                return cat
    return None


def _basic_name_check(name: str) -> str | None:
    """Return an error message if the category name fails basic structural checks."""
    cleaned = name.strip()
    if len(cleaned) < 3:
        return "Category name must be at least 3 characters long."
    if len(cleaned) > 100:
        return "Category name must be at most 100 characters long."
    if not re.search(r"[A-Za-z]{2,}", cleaned):
        return "Category name must contain readable words."
    if re.search(r"(.)\1{4,}", cleaned):
        return "Category name appears to be spam or gibberish."
    if _PROFANITY_PATTERNS.search(cleaned):
        return "Category name contains inappropriate language."
    return None


def _ai_moderate_category(
    name: str,
    description: str,
    existing: list[ForumCategory],
) -> dict[str, Any] | None:
    """Ask Gemini to verify whether the category is proper, logical, and non-duplicate."""
    client = LLMClient(model=get_model_for_agent("moderation"))
    if not client.is_configured:
        return None

    existing_payload = [
        {"id": c.id, "name": c.name, "description": c.description}
        for c in existing
    ]
    prompt = (
        "You are moderating a new forum category proposal for BuildBoard, "
        "a PC building, computer hardware, peripherals, and tech troubleshooting community.\n\n"
        f"Proposed category name: {name!r}\n"
        f"Proposed description: {description!r}\n"
        f"Existing categories: {json.dumps(existing_payload)}\n\n"
        "Decide:\n"
        "1. Is the name proper (clean, readable, non-offensive, not gibberish/spam)?\n"
        "2. Is the topic logical and relevant for a PC building / hardware community?\n"
        "3. Does it substantially overlap in topic with any existing category?\n\n"
        "Respond ONLY with JSON matching this schema:\n"
        '{"approved": true|false, "similar_category_id": int|null, "reason": "short user-facing explanation"}'
    )
    try:
        response = client.generate(
            contents=[types.Content(role="user", parts=[types.Part.from_text(text=prompt)])],
            temperature=0.1,
            json_mode=True,
        )
        data = json.loads(response.text)
        if isinstance(data, dict) and "approved" in data:
            return data
    except (AIConfigurationError, LLMRequestError, json.JSONDecodeError, ValueError) as exc:
        logger.warning("AI category moderation skipped (falling back to local checks): %s", exc)
    return None


def validate_and_moderate_category(name: str, description: str = "") -> dict[str, Any]:
    """Validate and moderate a proposed forum category.

    Returns:
      - {"approved": True}
      - {"approved": False, "code": "similar", "similar_category": ForumCategory, "detail": str}
      - {"approved": False, "code": "rejected", "detail": str}
    """
    basic_err = _basic_name_check(name)
    if basic_err:
        return {"approved": False, "code": "rejected", "detail": basic_err}

    existing = list(ForumCategory.objects.all())
    local_similar = _find_local_similar_category(name, existing)
    if local_similar is not None:
        return {
            "approved": False,
            "code": "similar",
            "similar_category": local_similar,
            "detail": (
                f"Similar category found: {local_similar.name}, can't create new category. "
                f"Select {local_similar.name} or choose a different category."
            ),
        }

    ai_result = _ai_moderate_category(name.strip(), description.strip(), existing)
    if ai_result is not None and not ai_result.get("approved", False):
        sim_id = ai_result.get("similar_category_id")
        if sim_id is not None:
            matched = next((c for c in existing if c.id == sim_id), None)
            if matched is not None:
                return {
                    "approved": False,
                    "code": "similar",
                    "similar_category": matched,
                    "detail": (
                        f"Similar category found: {matched.name}, can't create new category. "
                        f"Select {matched.name} or choose a different category."
                    ),
                }
        reason = str(ai_result.get("reason") or "").strip()
        return {
            "approved": False,
            "code": "rejected",
            "detail": reason or "This category name is not appropriate or relevant for this community.",
        }

    return {"approved": True}
