"""
Literature mining via Europe PMC: fetch abstracts for gene + functional assay terms.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

EUROPE_PMC_SEARCH = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
DEFAULT_TOP_N = 3


def _strip_html(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"<[^>]+>", " ", text).replace("&nbsp;", " ").strip()


async def fetch_gene_assay_abstracts(
    client: httpx.AsyncClient,
    gene_symbol: str,
    top_n: int = DEFAULT_TOP_N,
) -> list[str]:
    """
    Query Europe PMC for papers on gene + in vitro/functional assay terms.
    Returns list of abstract texts (top_n); missing abstracts become empty strings.
    """
    if not (gene_symbol or "").strip():
        return []

    query = (
        f'("{gene_symbol}") AND (in vitro OR functional assay OR patch-clamp OR mutagenesis)'
    )
    try:
        r = await client.get(
            EUROPE_PMC_SEARCH,
            params={
                "query": query,
                "format": "json",
                "pageSize": top_n,
                "resultType": "core",
            },
            timeout=20.0,
        )
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        logger.warning("Europe PMC search for %s: %s", gene_symbol, e)
        return []

    results = data.get("resultList", {}).get("result") or []
    if not isinstance(results, list):
        results = []

    abstracts: list[str] = []
    for hit in results[:top_n]:
        if not isinstance(hit, dict):
            abstracts.append("")
            continue
        raw = hit.get("abstractText") or hit.get("abstract") or ""
        text = _strip_html(raw) if raw else ""
        abstracts.append(text[:5000] if text else "")  # cap length for LLM
    return abstracts
