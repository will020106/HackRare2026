"""Ensembl VEP REST API client for variant annotation."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Rate limit: retry 429 with backoff; Ensembl allows ~15 req/s
VEP_MAX_RETRIES = 4
VEP_RETRY_BASE_DELAY = 2.0  # seconds

VEP_BASE = "https://rest.ensembl.org"
VEP_REGION = f"{VEP_BASE}/vep/homo_sapiens/region"
VEP_BULK_REGION = "https://rest.ensembl.org/vep/human/region"  # bulk POST, max 200 per request
VEP_BULK_CHUNK_SIZE = 200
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
    VEP expects: "chr pos id ref alt qual filter info" (space-separated; standard VCF spacing).
    """
    try:
        parts = variant.strip().replace(" ", "").split("-")
        if len(parts) < 4:
            return None
        chrom, pos, ref, alt = parts[0], parts[1], parts[2], parts[3]
        return f"{chrom}  {pos}  .  {ref}  {alt}  .  .  ."
    except Exception:
        return None


def variant_to_vep_region_bulk(variant: str) -> str | None:
    """Same as variant_to_vep_region but single-space separated for bulk POST payload."""
    r = variant_to_vep_region(variant)
    if r is None:
        return None
    return " ".join(r.split())  # normalize to single spaces


def chunk_list(items: list[str], size: int) -> list[list[str]]:
    """Split list into chunks of at most `size` (API maximum)."""
    return [items[i : i + size] for i in range(0, len(items), size)]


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


def _get_uniprot_from_tc(tc: dict[str, Any]) -> str | None:
    """Get UniProt ID from a transcript_consequence dict. Checks known keys and any key containing uniprot/swissprot/trembl."""
    # Known VEP REST keys (various casings)
    for key in (
        "swissprot",
        "trembl",
        "uniprotswissprot",
        "uniprot_swissprot",
        "uniprotsptrembl",
        "uniprot_sptrembl",
        "UniProt_SwissProt",
        "UniProt_SWISSPROT",
        "UniProt_TREMBL",
    ):
        val = tc.get(key)
        if val is not None and (isinstance(val, str) or (isinstance(val, (list, tuple)) and len(val) > 0)):
            out = val[0] if isinstance(val, (list, tuple)) else val
            if out and str(out).strip():
                return str(out).strip()
    # Fallback: any key containing uniprot, swissprot, or trembl
    for key, val in tc.items():
        if val is None:
            continue
        k = key.lower()
        if "uniprot" in k or "swissprot" in k or "trembl" in k:
            out = val[0] if isinstance(val, (list, tuple)) and val else val
            if out and str(out).strip():
                return str(out).strip()
    return None


def _get_position_from_tc(tc: dict[str, Any]) -> int | None:
    """Get 1-based protein position from transcript_consequence (protein_start, protein_end, or hgvsp)."""
    for key in ("protein_start", "protein_end", "Protein_start", "Protein_end"):
        pos = tc.get(key)
        if pos is not None:
            if isinstance(pos, (list, tuple)) and len(pos) > 0:
                pos = pos[0]
            try:
                return int(pos)
            except (TypeError, ValueError):
                pass
    hgvsp = tc.get("hgvsp") or tc.get("Hgvsp")
    if hgvsp and isinstance(hgvsp, str):
        m = re.search(r"\.([A-Za-z]*)?(\d+)([A-Za-z]*)?", hgvsp)
        if m:
            try:
                return int(m.group(2))
            except (TypeError, ValueError):
                pass
    return None


def _extract_uniprot_and_position(vep_result: dict[str, Any]) -> tuple[str | None, str | None, int | None]:
    """Extract UniProt ID and protein position from VEP for structure/assay pipeline.
    Returns (raw_uniprot, clean_uniprot, position). Prefers canonical transcript when present.
    """
    tcs = vep_result.get("transcript_consequences") or []
    # Prefer canonical transcript first, then any with UniProt + position
    candidates: list[tuple[bool, dict[str, Any]]] = []
    for tc in tcs:
        uniprot = _get_uniprot_from_tc(tc)
        if not uniprot:
            continue
        raw = uniprot.strip()
        clean = raw.split(".")[0].strip() if raw else ""
        if not clean:
            continue
        pos = _get_position_from_tc(tc)
        canonical = tc.get("canonical") == 1 or (isinstance(tc.get("canonical"), str) and tc.get("canonical").lower() == "yes")
        candidates.append((canonical, {"raw": raw, "clean": clean, "pos": pos}))
    # Sort: canonical first, then with position
    candidates.sort(key=lambda x: (not x[0], x[1]["pos"] is None))
    for _canon, c in candidates:
        if c["pos"] is not None:
            return c["raw"], c["clean"], c["pos"]
    if candidates:
        c = candidates[0][1]
        return c["raw"], c["clean"], c["pos"]  # UniProt without position still useful for AlphaFold
    if tcs:
        first = tcs[0]
        uniprot_like = {k: v for k, v in first.items() if "uniprot" in k.lower() or "swiss" in k.lower() or "trembl" in k.lower()}
        pos_like = {k: v for k, v in first.items() if k.lower() in ("protein_start", "protein_end", "hgvsp") or ("protein" in k.lower() and ("start" in k.lower() or "end" in k.lower()))}
        logger.warning(
            "VEP no UniProt/position; first tc uniprot-like keys: %s; position-like: %s",
            uniprot_like, pos_like,
        )
    return None, None, None


def _extract_phylop(vep_result: dict[str, Any]) -> float:
    """Extract PhyloP conservation score from VEP response; 0.0 if missing."""
    for tc in vep_result.get("transcript_consequences") or []:
        for key in ("phylop", "phylop_score", "phylop100way_vertebrate"):
            val = tc.get(key)
            if val is not None:
                f = _safe_float(val)
                if f is not None:
                    return f
    # Some VEP configs put it at top level
    for key in ("phylop", "phylop_score"):
        val = vep_result.get(key)
        if val is not None:
            f = _safe_float(val)
            if f is not None:
                return f
    return 0.0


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

    phylop = _extract_phylop(vep_result)
    raw_uniprot, clean_uniprot, protein_position = _extract_uniprot_and_position(vep_result)
    uniprot_id = clean_uniprot
    logger.info(
        "[VEP] variant=%s raw_uniprot=%s clean_uniprot=%s protein_position_1based=%s",
        variant, raw_uniprot, clean_uniprot, protein_position,
    )
    return {
        "variant": variant,
        "gnomad_af": gnomad_af,
        "consequence_terms": consequences,
        "sift_prediction": sift_pred,
        "polyphen_prediction": polyphen_pred,
        "gene_symbol": gene_symbol,
        "phylop": phylop,
        "uniprot_id": uniprot_id,
        "protein_position": protein_position,
    }


async def fetch_vep_annotation(client: httpx.AsyncClient, variant: str) -> dict[str, Any]:
    """
    Call Ensembl VEP for one variant. Uses format_variant_for_vep to support
    region (chr-pos-ref-alt), HGVS (chr:pos:ref:alt -> g.), and rs ID (id endpoint).
    Retries on 429 (rate limit) with exponential backoff. Returns parsed annotation
    dict; on failure returns dict with variant and error.
    """
    formatted = format_variant_for_vep(variant)
    if not formatted:
        return {"variant": variant, "error": "invalid variant format"}

    endpoint_type, vep_input = formatted
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    vep_params = {"uniprot": 1, "protein": 1, "canonical": 1}
    last_error: str | None = None

    for attempt in range(VEP_MAX_RETRIES):
        try:
            if endpoint_type == "id":
                url = f"{VEP_ID_BASE}/{vep_input}"
                r = await client.get(url, params=vep_params, headers=headers, timeout=30.0)
            else:
                payload = {"variants": [vep_input]}
                url = VEP_HGVS if endpoint_type == "hgvs" else VEP_REGION
                r = await client.post(url, json=payload, params=vep_params, headers=headers, timeout=30.0)

            if r.status_code == 429:
                # Rate limited: wait then retry
                retry_after = r.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    wait = float(retry_after)
                else:
                    wait = VEP_RETRY_BASE_DELAY * (2**attempt)
                logger.warning(
                    "VEP 429 for %s (attempt %s/%s), waiting %.1fs",
                    variant, attempt + 1, VEP_MAX_RETRIES, wait,
                )
                await asyncio.sleep(wait)
                continue

            r.raise_for_status()
            data = r.json()
            if isinstance(data, list) and len(data) > 0:
                return parse_vep_response(variant, data[0])
            if isinstance(data, dict):
                return parse_vep_response(variant, data)
            return parse_vep_response(variant, {})
        except httpx.HTTPStatusError as e:
            last_error = f"VEP HTTP {e.response.status_code}"
            if e.response.status_code == 429:
                wait = VEP_RETRY_BASE_DELAY * (2**attempt)
                logger.warning(
                    "VEP 429 for %s (attempt %s/%s), waiting %.1fs",
                    variant, attempt + 1, VEP_MAX_RETRIES, wait,
                )
                await asyncio.sleep(wait)
                continue
            logger.warning("VEP HTTP error for %s: %s", variant, e.response.status_code)
            return {"variant": variant, "error": last_error}
        except Exception as e:
            logger.warning("VEP error for %s: %s", variant, e)
            return {"variant": variant, "error": str(e)}

    return {"variant": variant, "error": last_error or "VEP rate limit (429) after retries"}


async def fetch_vep_annotations_bulk(
    client: httpx.AsyncClient,
    variants: list[str],
) -> list[dict[str, Any]]:
    """
    Bulk annotate variants via VEP POST /vep/human/region.
    Chunks into batches of 200 (API max). Variants must be chr-pos-ref-alt;
    invalid or non-region format get an error dict. Response order matches input order.
    """
    # (index, original_variant, region_string) for variants that convert to region format
    valid: list[tuple[int, str, str]] = []
    for i, v in enumerate(variants):
        region = variant_to_vep_region_bulk(v)
        if region is not None:
            valid.append((i, v, region))

    result_by_index: dict[int, dict[str, Any]] = {}
    if not valid:
        return [
            {"variant": v, "error": "invalid variant format (use chr-pos-ref-alt for bulk)"}
            for v in variants
        ]

    chunks = chunk_list(valid, VEP_BULK_CHUNK_SIZE)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}

    for chunk in chunks:
        region_strings = [r for _, _, r in chunk]
        payload = {"variants": region_strings}
        # Request UniProt, protein coords, and canonical flag so we prefer canonical transcript for UniProt
        params = {"uniprot": 1, "protein": 1, "canonical": 1}
        for attempt in range(VEP_MAX_RETRIES):
            try:
                r = await client.post(
                    VEP_BULK_REGION,
                    json=payload,
                    params=params,
                    headers=headers,
                    timeout=120.0,
                )
                if r.status_code == 429:
                    wait = VEP_RETRY_BASE_DELAY * (2**attempt)
                    logger.warning("VEP bulk 429, waiting %.1fs", wait)
                    await asyncio.sleep(wait)
                    continue
                r.raise_for_status()
                data = r.json()
                if not isinstance(data, list) or len(data) != len(chunk):
                    for idx, v, _ in chunk:
                        result_by_index[idx] = {"variant": v, "error": "invalid bulk response"}
                else:
                    for (idx, orig_var, _), raw in zip(chunk, data):
                        result_by_index[idx] = parse_vep_response(orig_var, raw)
                break
            except Exception as e:
                if attempt == VEP_MAX_RETRIES - 1:
                    for idx, v, _ in chunk:
                        result_by_index[idx] = {"variant": v, "error": str(e)}
                else:
                    await asyncio.sleep(VEP_RETRY_BASE_DELAY * (2**attempt))

    return [
        result_by_index.get(i, {"variant": v, "error": "invalid variant format (use chr-pos-ref-alt for bulk)"})
        for i, v in enumerate(variants)
    ]
