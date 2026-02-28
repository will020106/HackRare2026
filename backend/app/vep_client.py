"""Ensembl VEP REST API client for variant annotation."""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

VEP_BASE = "https://rest.ensembl.org"
VEP_REGION = f"{VEP_BASE}/vep/homo_sapiens/region"
VEP_HGVS = f"{VEP_BASE}/vep/homo_sapiens/hgvs"
VEP_ID_BASE = f"{VEP_BASE}/vep/homo_sapiens/id"

# Rarity threshold: AF < 1e-5 or missing
GNOMAD_AF_RARE = 0.00001

HIGH_CONSEQUENCES = frozenset(
    {"stop_gained", "frameshift_variant", "splice_acceptor_variant"}
)

SIFT_DELETERIOUS = ("deleterious", "deleterious_low_confidence")
POLYPHEN_DAMAGING = ("probably_damaging", "possibly_damaging")


def variant_to_vep_region(variant: str) -> str | None:
    """
    Convert 'chr-pos-ref-alt' (e.g. '1-12345-A-T') to VEP region format.
    VEP expects: "chr  pos  id  ref  alt  qual  filter  info" (space-separated).
    """
    try:
        parts = variant.strip().replace(" ", "").split("-")
        if len(parts) < 4:
            return None
        chrom, pos, ref, alt = parts[0], parts[1], parts[2], parts[3]
        return f"{chrom}  {pos}  .  {ref}  {alt}  .  .  ."
    except Exception:
        return None


def format_variant_for_vep(variant: str) -> tuple[str, str] | None:
    """
    Normalize user input for Ensembl VEP. Returns (endpoint_type, vep_input) or None.
    - "region": chr-pos-ref-alt (e.g. 1-12345-A-T) -> region string for POST /vep/.../region
    - "hgvs": chr:pos:ref:alt (e.g. 2:165996515:G:A) -> HGVS g. (e.g. 2:g.165996515G>A) for POST /vep/.../hgvs
    - "id": rs IDs (e.g. rs121912888) -> use GET /vep/.../id/:id
    """
    raw = variant.strip().replace(" ", "")
    if not raw:
        return None

    # rs ID: use VEP id endpoint
    if raw.lower().startswith("rs") and raw[2:].replace("_", "").isdigit():
        return ("id", raw)

    # chr:pos:ref:alt -> HGVS g. (e.g. 2:165996515:G:A -> 2:g.165996515G>A)
    if ":" in raw and raw.count(":") >= 3:
        try:
            parts = raw.split(":")
            if len(parts) >= 4:
                chrom, pos, ref, alt = parts[0], parts[1], parts[2], parts[3]
                if pos.isdigit() and ref and alt:
                    hgvs = f"{chrom}:g.{pos}{ref}>{alt}"
                    return ("hgvs", hgvs)
        except Exception:
            pass

    # chr-pos-ref-alt -> region format (existing behavior)
    region = variant_to_vep_region(variant)
    if region:
        return ("region", region)

    return None


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _extract_gnomad_af(vep_result: dict[str, Any]) -> float | None:
    """Extract gnomAD allele frequency from VEP response (colocated_variants or transcript)."""
    # colocated_variants often have gnomad_* or gnomadg_*
    for col in vep_result.get("colocated_variants") or []:
        for key in ("gnomad_af", "gnomadg_af", "gnomad_genomes_af", "gnomad_exomes_af"):
            af = col.get(key)
            if af is not None:
                f = _safe_float(af)
                if f is not None:
                    return f
    # Some responses put frequency in transcript_consequences
    for tc in vep_result.get("transcript_consequences") or []:
        for key in ("gnomad_af", "gnomadg_af"):
            af = tc.get(key)
            if af is not None:
                f = _safe_float(af)
                if f is not None:
                    return f
    return None


def _extract_consequence_and_predictions(vep_result: dict[str, Any]) -> tuple[list[str], str | None, str | None]:
    """Get consequence terms and SIFT/PolyPhen from most severe transcript."""
    consequences: list[str] = []
    sift_pred: str | None = None
    polyphen_pred: str | None = None

    for tc in vep_result.get("transcript_consequences") or []:
        for term in tc.get("consequence_terms") or []:
            if term not in consequences:
                consequences.append(term)
        # SIFT / PolyPhen often in transcript_consequences or in transcript_consequence
        s = tc.get("sift_prediction") or tc.get("sift") or tc.get("SIFT_pred")
        if s and sift_pred is None:
            sift_pred = str(s).lower() if s else None
        p = tc.get("polyphen_prediction") or tc.get("polyphen") or tc.get("PolyPhen_pred")
        if p and polyphen_pred is None:
            polyphen_pred = str(p).lower() if p else None

    # Fallback: check top-level
    if not consequences and vep_result.get("most_severe_consequence"):
        consequences = [vep_result["most_severe_consequence"]]

    return consequences, sift_pred, polyphen_pred


def parse_vep_response(variant: str, vep_result: dict[str, Any] | list) -> dict[str, Any]:
    """
    Parse a single VEP JSON response into a flat dict for scoring.
    Handles nulls and list-wrapped responses.
    """
    if isinstance(vep_result, list):
        vep_result = vep_result[0] if vep_result else {}
    if not isinstance(vep_result, dict):
        return {"variant": variant, "error": "invalid response"}

    gnomad_af = _extract_gnomad_af(vep_result)
    consequences, sift_pred, polyphen_pred = _extract_consequence_and_predictions(vep_result)
    gene_symbol = None
    for tc in vep_result.get("transcript_consequences") or []:
        if tc.get("gene_symbol"):
            gene_symbol = tc["gene_symbol"]
            break
    if not gene_symbol and vep_result.get("gene_symbol"):
        gene_symbol = vep_result["gene_symbol"]

    return {
        "variant": variant,
        "gnomad_af": gnomad_af,
        "consequence_terms": consequences,
        "sift_prediction": sift_pred,
        "polyphen_prediction": polyphen_pred,
        "gene_symbol": gene_symbol,
    }


async def fetch_vep_annotation(client: httpx.AsyncClient, variant: str) -> dict[str, Any]:
    """
    Call Ensembl VEP for one variant. Uses format_variant_for_vep to support
    region (chr-pos-ref-alt), HGVS (chr:pos:ref:alt -> g.), and rs ID (id endpoint).
    Returns parsed annotation dict; on failure returns dict with variant and error.
    """
    formatted = format_variant_for_vep(variant)
    if not formatted:
        return {"variant": variant, "error": "invalid variant format"}

    endpoint_type, vep_input = formatted
    headers = {"Content-Type": "application/json", "Accept": "application/json"}

    try:
        if endpoint_type == "id":
            # GET /vep/homo_sapiens/id/:id for rs IDs
            url = f"{VEP_ID_BASE}/{vep_input}"
            r = await client.get(url, headers=headers, timeout=30.0)
        else:
            # POST for region or HGVS
            payload = {"variants": [vep_input]}
            url = VEP_HGVS if endpoint_type == "hgvs" else VEP_REGION
            r = await client.post(url, json=payload, headers=headers, timeout=30.0)

        r.raise_for_status()
        data = r.json()
        # ID endpoint returns a single object; region/hgvs can return a list
        if isinstance(data, list) and len(data) > 0:
            return parse_vep_response(variant, data[0])
        if isinstance(data, dict):
            return parse_vep_response(variant, data)
        return parse_vep_response(variant, {})
    except httpx.HTTPStatusError as e:
        logger.warning("VEP HTTP error for %s: %s", variant, e.response.status_code)
        return {"variant": variant, "error": f"VEP HTTP {e.response.status_code}"}
    except Exception as e:
        logger.warning("VEP error for %s: %s", variant, e)
        return {"variant": variant, "error": str(e)}
