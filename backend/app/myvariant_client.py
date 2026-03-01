"""
MyVariant.info client for PhyloP conservation (VEP REST does not return it without plugins).
"""

from __future__ import annotations

import logging
from typing import Any
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

MYVARIANT_QUERY = "https://myvariant.info/v1/query"
PHYLOP_FIELD = "dbnsfp.phylop100way_vertebrate"


def _variant_to_myvariant_query(variant: str) -> str | None:
    """Convert chr-pos-ref-alt to MyVariant HGVS (GRCh38): e.g. chrX:g.149490386G>A."""
    try:
        parts = variant.strip().replace(" ", "").split("-")
        if len(parts) < 4:
            return None
        chrom, pos, ref, alt = parts[0], parts[1], parts[2], parts[3]
        if not pos.isdigit():
            return None
        # Normalize chrom: 1 -> chr1, X -> chrX; avoid chrchr
        chrom_upper = chrom.upper()
        if not chrom_upper.startswith("CHR"):
            chrom = f"chr{chrom}"
        # HGVS g. format for GRCh38: chr:g.{pos}{ref}>{alt}
        return f"{chrom}:g.{pos}{ref}>{alt}"
    except Exception:
        return None


def _extract_phylop_from_response(data: dict[str, Any]) -> float:
    """
    Get PhyloP from MyVariant response; 0.0 if missing.
    Handles dbnsfp.phylop100way_vertebrate as: float, list of numbers, or dict with 'val'.
    """
    dbnsfp = data.get("dbnsfp") or {}
    if not isinstance(dbnsfp, dict):
        return 0.0
    raw = dbnsfp.get("phylop100way_vertebrate")
    if raw is None:
        return 0.0
    # Nested .val (some MyVariant responses use { "val": 1.23 })
    if isinstance(raw, dict) and "val" in raw:
        raw = raw["val"]
    # List (multi-allele or multiple values): use first numeric or max
    if isinstance(raw, (list, tuple)):
        nums = []
        for x in raw:
            if isinstance(x, dict) and "val" in x:
                try:
                    nums.append(float(x["val"]))
                except (TypeError, ValueError):
                    pass
            else:
                try:
                    nums.append(float(x))
                except (TypeError, ValueError):
                    pass
        if not nums:
            return 0.0
        return float(max(nums, key=abs))  # prefer most impactful conservation score
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


async def fetch_phylop(client: httpx.AsyncClient, variant: str) -> float:
    """
    Fetch PhyloP conservation score from MyVariant.info for one variant.
    Uses query endpoint with assembly=hg38 (variant endpoint defaults to hg19).
    Returns 0.0 on missing or error.
    """
    query = _variant_to_myvariant_query(variant)
    if not query:
        logger.warning("MyVariant: invalid variant format (need chr-pos-ref-alt): %s", variant)
        return 0.0
    try:
        # Query endpoint: ?q=hgvs&assembly=hg38&fields=... (avoids hg19 default)
        encoded = quote(query, safe=":.")
        url = f"{MYVARIANT_QUERY}?q={encoded}&assembly=hg38&fields={PHYLOP_FIELD}"
        r = await client.get(url, timeout=15.0)
        if r.status_code != 200:
            logger.warning(
                "MyVariant Fetch Error: %s %s for variant %s -> %s; body: %s",
                r.status_code,
                r.reason_phrase or "non-200",
                variant,
                query,
                r.text[:500] if r.text else "",
            )
            return 0.0
        data = r.json()
        if not isinstance(data, dict):
            logger.warning("MyVariant: response not a dict for %s", variant)
            return 0.0
        hits = data.get("hits", [])
        if not hits:
            return 0.0
        return _extract_phylop_from_response(hits[0])
    except Exception as e:
        logger.warning("MyVariant Fetch Error: %s", e)
        return 0.0
