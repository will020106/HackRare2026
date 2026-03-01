"""
NLP assay recommendation: OpenAI synthesizes Europe PMC abstracts into a lab assay suggestion.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

ASSAY_MODEL = "gpt-3.5-turbo"  # or "gpt-4o-mini" for speed


async def recommend_assay(
    gene: str,
    mutation: str,
    abstracts_list: list[str],
) -> str:
    """
    Ask GPT to recommend a specific in vitro functional assay based on gene, mutation, and abstracts.
    Falls back to standard assay by gene class if abstracts are unhelpful.
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return "Set OPENAI_API_KEY to enable assay recommendation."

    abstracts_text = "\n\n---\n\n".join(
        (a.strip() for a in abstracts_list if (a and a.strip()))
    )
    if not abstracts_text.strip():
        abstracts_text = "(No abstracts retrieved for this gene.)"

    prompt = (
        f"You are a clinical geneticist. Based on the following PubMed/Europe PMC abstracts "
        f"for the gene {gene}, what specific in vitro functional assay should a lab run to prove "
        f"if the mutation {mutation} is pathogenic? Provide a 2-sentence recommendation. "
        f"If the abstracts are unhelpful, fallback to the standard assay for this gene class "
        f"(e.g., patch-clamp for ion channels, kinase assay for kinases).\n\n"
        f"Abstracts:\n{abstracts_text}"
    )

    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key)
        resp = await client.chat.completions.create(
            model=ASSAY_MODEL,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=200,
            temperature=0.3,
        )
        choice = resp.choices[0] if resp.choices else None
        if choice and getattr(choice, "message", None):
            return (choice.message.content or "").strip() or "No recommendation generated."
        return "No recommendation generated."
    except Exception as e:
        logger.warning("Assay recommendation failed: %s", e)
        return f"Assay recommendation unavailable: {e!s}"
