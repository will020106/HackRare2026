"""Lightweight LLM call for Triage Note (top 3 variants)."""

from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


async def generate_triage_note(
    rank: int,
    variant: str,
    score: float,
    reason: str,
    gene_symbol: str | None,
    symptom_keyword: str,
    gene_linked_to_symptom: bool = True,
) -> str | None:
    """
    Generate a one-sentence triage note using OpenAI GPT-3.5-turbo.
    Returns None if OPENAI_API_KEY is missing or request fails.
    gene_linked_to_symptom: from scoring; if False, LLM must state gene is NOT associated with symptom.
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        logger.debug("OPENAI_API_KEY not set; skipping LLM triage note")
        return None

    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        system_instruction = (
            "You write exactly one short triage sentence for a clinician. "
            "If the variant's provided data explicitly says the gene is NOT linked to the symptom "
            "(gene_linked_to_symptom is False), you MUST state that in the note "
            "(e.g. 'Gene X is not known to be associated with [Symptom]'). "
            "Do not assume relevance just because the symptom keyword was provided."
        )
        user_content = (
            f"Priority {rank}: variant {variant}, score {score}, reason: {reason}. "
            f"Gene: {gene_symbol or 'unknown'}. Symptom of interest: {symptom_keyword or 'unspecified'}. "
            f"gene_linked_to_symptom: {gene_linked_to_symptom}. "
            "Format: 'Priority N: Variant X is ... [rare/conserved/linked to symptom or not associated with symptom].'"
        )
        resp = await client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content},
            ],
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
async def generate_assay_recommendation(gene_symbol: str | None, variant_id: str) -> str:
    """
    Generate a 1-sentence recommendation for a functional lab assay using OpenAI.
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return "Set OPENAI_API_KEY to enable assay recommendation."
        
    if not gene_symbol:
        return "Assay recommendation unavailable (missing gene symbol)."

    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=api_key)
        
        system_instruction = (
            f"You are a clinical geneticist. Recommend a specific, real-world in vitro functional assay "
            f"(e.g., patch-clamp, kinase assay, minigene splicing assay) to validate the pathogenicity "
            f"of a mutation in the {gene_symbol} gene. Keep it to 1 concise sentence. Do not use markdown."
        )
        
        user_content = f"Recommend an assay for variant {variant_id} in the {gene_symbol} gene."

        resp = await client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content},
            ],
            max_tokens=60,
            temperature=0.2, # Lower temperature for more factual, deterministic answers
        )
        
        choice = resp.choices[0] if resp.choices else None
        if choice and getattr(choice, "message", None):
            return (choice.message.content or "").strip()
            
        return "Assay recommendation unavailable."
    except Exception as e:
        logger.warning("LLM assay recommendation failed: %s", e)
        return "Assay recommendation unavailable."

def format_triage_note_fallback(
    rank: int,
    variant: str,
    score: float,
    gene_symbol: str | None,
    symptom_keyword: str,
    gene_linked_to_symptom: bool = True,
) -> str:
    """Fallback when LLM is not available."""
    gene = gene_symbol or "unknown gene"
    if symptom_keyword:
        if gene_linked_to_symptom:
            suffix = f", relevant to '{symptom_keyword}'."
        else:
            suffix = f"; {gene} is not known to be associated with '{symptom_keyword}'."
    else:
        suffix = "."
    return f"Priority {rank}: Variant {variant} (score {score}) in {gene}{suffix}"
