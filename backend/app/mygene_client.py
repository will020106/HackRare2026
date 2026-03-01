"""MyGene.info API client for gene summary and phenotype/disease context."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

MYGENE_BASE = "https://mygene.info/v3"
MYGENE_QUERY = f"{MYGENE_BASE}/query"
MYGENE_GENE = f"{MYGENE_BASE}/gene"


def _flatten_text(obj: Any) -> str:
    """Recursively collect string values for keyword matching."""
    if obj is None:
        return ""
    if isinstance(obj, str):
        return obj
    if isinstance(obj, (list, tuple)):
        return " ".join(_flatten_text(x) for x in obj)
    if isinstance(obj, dict):
        return " ".join(_flatten_text(v) for v in obj.values())
    return str(obj)


async def fetch_gene_info(client: httpx.AsyncClient, gene_symbol: str | None) -> dict[str, Any]:
    """
    Fetch gene summary and HPO/phenotype-related fields from MyGene.info.
    Returns dict with summary, name, and raw text for symptom matching.
    """
    if not gene_symbol or not str(gene_symbol).strip():
        return {"gene_symbol": None, "summary": None, "text_for_symptom": ""}

    try:
        # Query by symbol to get entrez id, then get full gene
        q = await client.get(
            MYGENE_QUERY,
            params={
                "q": f"symbol:{gene_symbol}",
                "species": "human",
                "fields": "symbol,name,summary,entrezgene",
                "size": 1,
            },
            timeout=15.0,
        )
        q.raise_for_status()
        res = q.json()
        hits = res.get("hits") or []
        if not hits:
            return {"gene_symbol": gene_symbol, "summary": None, "text_for_symptom": gene_symbol}

        hit = hits[0]
        entrez = hit.get("entrezgene")
        summary = hit.get("summary")
        name = hit.get("name") or hit.get("symbol") or ""

        # Optional: fetch full gene for HPO/phenotype if available
        text_for_symptom = f"{name} {summary or ''}".strip()
        if entrez:
            try:
                g = await client.get(
                    f"{MYGENE_GENE}/{entrez}",
                    params={"fields": "symbol,name,summary,alias,MIM"},
                    timeout=15.0,
                )
                if g.ok:
                    data = g.json()
                    text_for_symptom = _flatten_text(
                        {
                            "symbol": data.get("symbol"),
                            "name": data.get("name"),
                            "summary": data.get("summary"),
                            "alias": data.get("alias"),
                            "MIM": data.get("MIM"),
                        }
                    )
            except Exception:
                pass

        return {
            "gene_symbol": gene_symbol,
            "summary": summary,
            "text_for_symptom": text_for_symptom or gene_symbol,
        }
    except httpx.HTTPStatusError as e:
        logger.warning("MyGene HTTP error for %s: %s", gene_symbol, e.response.status_code)
        return {"gene_symbol": gene_symbol, "summary": None, "text_for_symptom": gene_symbol or ""}
    except Exception as e:
        logger.warning("MyGene error for %s: %s", gene_symbol, e)
        return {"gene_symbol": gene_symbol, "summary": None, "text_for_symptom": gene_symbol or ""}


# Synonyms for symptom matching (e.g. gene text may say "epilepsy" when user searches "Seizures")
SYMPTOM_SYNONYMS: dict[str, list[str]] = {
    "seizures": ["seizure", "epilepsy", "epileptic"],
    "epilepsy": ["seizure", "seizures", "epileptic"],
    "cardiomyopathy": ["cardiac", "heart", "myopathy"],
    "long qt": ["long qt", "qt syndrome", "lqts", "kcnq1", "kcnh2"],
}

def gene_matches_symptom(text_for_symptom: str, symptom_keyword: str) -> bool:
    """True if symptom keyword or synonyms appear in gene text (case-insensitive substring).
    text_for_symptom includes the returned summary string from MyGene for dynamic matching."""
    if not (symptom_keyword or (text_for_symptom and text_for_symptom.strip())):
        return False
    text = (text_for_symptom or "").lower()
    key = symptom_keyword.strip().lower()
    if key in text:
        return True
    for synonym in SYMPTOM_SYNONYMS.get(key, []):
        if synonym in text:
            return True
    # Stem-style: "seizures" matches "seizure" and vice versa
    if key.endswith("s") and key[:-1] in text:
        return True
    if key + "s" in text:
        return True
    return False
