"""Lightweight LLM call for Triage Note (top 3 variants)."""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


async def generate_triage_note(
    rank: int,
    variant: str,
    score: int,
    reason: str,
    gene_symbol: str | None,
    symptom_keyword: str,
) -> str | None:
    """
    Generate a one-sentence triage note using OpenAI GPT-3.5-turbo.
    Returns None if OPENAI_API_KEY is missing or request fails.
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        logger.debug("OPENAI_API_KEY not set; skipping LLM triage note")
        return None

    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key)
        prompt = (
            f"Write exactly one short triage sentence for a clinician. "
            f"Priority {rank}: variant {variant}, score {score}, reason: {reason}. "
            f"Gene: {gene_symbol or 'unknown'}. Symptom of interest: {symptom_keyword or 'unspecified'}. "
            "Format: 'Priority N: Variant X is ... [rare/conserved/linked to symptom].'"
        )
        resp = await client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=120,
            temperature=0.3,
        )
        choice = resp.choices[0] if resp.choices else None
        if choice and getattr(choice, "message", None):
            return (choice.message.content or "").strip() or None
        return None
    except Exception as e:
        logger.warning("LLM triage note failed: %s", e)
        return None


def format_triage_note_fallback(
    rank: int,
    variant: str,
    score: int,
    gene_symbol: str | None,
    symptom_keyword: str,
) -> str:
    """Fallback when LLM is not available."""
    gene = gene_symbol or "unknown gene"
    return (
        f"Priority {rank}: Variant {variant} (score {score}) in {gene}"
        + (f", relevant to '{symptom_keyword}'." if symptom_keyword else ".")
    )
