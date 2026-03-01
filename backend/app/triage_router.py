"""Triage pipeline: POST /triage with concurrent VEP, scoring, ranking, and LLM notes."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .assay_recommender import recommend_assay
from .literature_miner import fetch_gene_assay_abstracts
from .mygene_client import fetch_gene_info
from .myvariant_client import fetch_phylop
from .structure_analyzer import get_structural_risk
from .triage_llm import format_triage_note_fallback, generate_triage_note
from .triage_models import TriageRequest, TriageResponse, TriageResultItem
from .triage_scoring import score_variant
from .vep_client import fetch_vep_annotations_bulk
try:
    import cyvcf2
except ImportError:
    cyvcf2 = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["triage"])


def _amino_acid_position(ann: dict, key: str = "protein_position") -> Optional[int]:
    """Coerce annotation protein position to int or None for amino_acid_position."""
    val = ann.get(key)
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None

# Default concurrency for VEP/MyGene (Ensembl allows ~15 req/s; lower = fewer 429s)
DEFAULT_API_SEMAPHORE = 3
# Max variants to process from an uploaded VCF (stress-test cap)
UPLOAD_VCF_MAX_VARIANTS = 1000

# Load essential genes (optional heuristic; scoring uses symptom match)
_ESSENTIAL_GENES: set[str] = set()


def _load_essential_genes() -> set[str]:
    global _ESSENTIAL_GENES
    if _ESSENTIAL_GENES:
        return _ESSENTIAL_GENES
    for path in (
        Path(__file__).parent / "data" / "essential_genes.json",
        Path(__file__).parent / "data" / "essential_genes.csv",
    ):
        if path.exists():
            try:
                if path.suffix == ".json":
                    data = json.loads(path.read_text())
                    genes = data.get("genes") if isinstance(data, dict) else data
                    if isinstance(genes, list):
                        _ESSENTIAL_GENES = {str(g).strip().upper() for g in genes if g}
                        break
                else:
                    text = path.read_text()
                    for line in text.splitlines():
                        line = line.strip()
                        if line and not line.startswith("#"):
                            _ESSENTIAL_GENES.add(line.split(",")[0].strip().upper())
                    break
            except Exception as e:
                logger.warning("Could not load essential genes from %s: %s", path, e)
    return _ESSENTIAL_GENES


def _estimate_time_saved(num_variants: int) -> str:
    """Dynamic estimate: manual interpretation 5 min per variant; clean string format."""
    total_minutes = max(0, num_variants * 5)
    if total_minutes == 0:
        return "0 Minutes"
    if total_minutes < 60:
        return f"{total_minutes} Minutes"
    hours = total_minutes // 60
    mins = total_minutes % 60
    if mins == 0:
        return f"{hours} Hour{'s' if hours != 1 else ''}"
    return f"{hours} Hour{'s' if hours != 1 else ''} {mins} Minutes"


def _parse_vcf_to_variants(vcf_path: Path, max_variants: int = UPLOAD_VCF_MAX_VARIANTS) -> list[str]:
    """
    Use cyvcf2 to extract CHROM, POS, REF, ALT from a VCF; return list of
    'chr-pos-ref-alt' strings. Multi-allelic: first ALT only.
    """
    if cyvcf2 is None:
        raise RuntimeError("cyvcf2 is required for VCF upload; pip install cyvcf2")
    variants: list[str] = []
    reader = cyvcf2.VCF(str(vcf_path))
    for record in reader:
        if len(variants) >= max_variants:
            break
        alt = record.ALT
        if not alt:
            continue
        a = alt[0] if isinstance(alt, (list, tuple)) else alt
        var_str = f"{record.CHROM}-{record.POS}-{record.REF}-{a}"
        variants.append(var_str)
    reader.close()
    return variants


async def run_triage_pipeline(
    variants: list[str],
    symptom_keyword: str = "",
    *,
    semaphore: Optional[asyncio.Semaphore] = None,
    max_variants: Optional[int] = None,
) -> TriageResponse:
    """
    Run the full triage pipeline in-process (VEP, MyGene, score, rank, LLM notes).
    Used by POST /triage and by clinvar_validator / upload_vcf.
    semaphore: if set, limits concurrent VEP/MyGene calls to avoid rate limits.
    max_variants: if set, only process the first N variants (e.g. for upload cap).
    """
    _load_essential_genes()
    symptom_keyword = (symptom_keyword or "").strip()
    variants = [v.strip() for v in variants if v and v.strip()]
    if max_variants is not None and len(variants) > max_variants:
        variants = variants[:max_variants]
    if not variants:
        raise ValueError("At least one variant required")

    limited_gene = fetch_gene_info
    if semaphore is not None:

        async def limited_gene(client: httpx.AsyncClient, g: str) -> dict:
            async with semaphore:
                return await fetch_gene_info(client, g)

    async with httpx.AsyncClient() as client:
        annotations = await fetch_vep_annotations_bulk(client, variants)
        phylop_tasks = [fetch_phylop(client, ann.get("variant", "")) for ann in annotations]
        phylop_values = await _gather_safe(phylop_tasks)
        for ann, pval in zip(annotations, phylop_values):
            ann["phylop"] = float(pval) if isinstance(pval, (int, float)) else 0.0

        gene_symbols = list({a.get("gene_symbol") for a in annotations if a.get("gene_symbol")})
        mygene_tasks = [limited_gene(client, g) for g in gene_symbols]
        gene_infos_list = await _gather_safe(mygene_tasks)
        gene_info_by_symbol = {
            (g.get("gene_symbol") or ""): g for g in gene_infos_list if g.get("gene_symbol")
        }

        scored: list[tuple[str, float, str, dict, dict, bool]] = []
        for ann in annotations:
            variant = ann.get("variant", "")
            gene_symbol = ann.get("gene_symbol")
            gene_info = gene_info_by_symbol.get(gene_symbol or "") or {
                "gene_symbol": gene_symbol,
                "summary": None,
                "text_for_symptom": gene_symbol or "",
            }
            score, reason, gene_linked = score_variant(ann, gene_info, symptom_keyword)
            scored.append((variant, score, reason, ann, gene_info, gene_linked))

        scored.sort(key=lambda x: (-x[1], x[0]))

        triage_results: list[TriageResultItem] = []
        for rank, (variant, score, reason, ann, gene_info, gene_linked) in enumerate(scored, start=1):
            triage_results.append(
                TriageResultItem(
                    rank=rank,
                    variant=variant,
                    score=score,
                    reason=reason,
                    triage_note=None,
                    structural_risk=None,
                    recommended_assay=None,
                    uniprot_id=ann.get("uniprot_id"),
                    amino_acid_position=_amino_acid_position(ann),
                )
            )

        # Top 3: one concurrent block per variant — structural risk, literature, triage note, assay recommendation
        top_n_phase3 = min(3, len(triage_results))

        async def process_one_top(i: int):
            item = triage_results[i]
            ann = scored[i][3]
            gene_linked = scored[i][5]
            # 1. Structural risk (AlphaFold) and 2. Europe PMC abstracts in parallel
            risk, abstracts_list = await asyncio.gather(
                get_structural_risk(
                    client,
                    ann.get("uniprot_id"),
                    _amino_acid_position(ann),
                ),
                fetch_gene_assay_abstracts(client, (ann.get("gene_symbol") or "").strip()),
            )
            # 3. Triage note (OpenAI) and 4. Assay recommendation (OpenAI, uses abstracts) in parallel
            note, assay = await asyncio.gather(
                generate_triage_note(
                    rank=item.rank,
                    variant=item.variant,
                    score=item.score,
                    reason=item.reason,
                    gene_symbol=ann.get("gene_symbol"),
                    symptom_keyword=symptom_keyword,
                    gene_linked_to_symptom=gene_linked,
                ),
                recommend_assay(
                    (ann.get("gene_symbol") or "").strip(),
                    (ann.get("variant") or "").strip(),
                    abstracts_list,
                ),
            )
            if not note:
                note = format_triage_note_fallback(
                    item.rank,
                    item.variant,
                    item.score,
                    ann.get("gene_symbol"),
                    symptom_keyword,
                    gene_linked,
                )
            structural_label, structural_pts = risk
            return (i, note, structural_label, structural_pts, assay, ann, item)

        if top_n_phase3 > 0:
            top_results = await asyncio.gather(
                *[process_one_top(i) for i in range(top_n_phase3)]
            )
            for (i, note, structural_label, structural_pts, assay, ann, item) in top_results:
                triage_results[i] = TriageResultItem(
                    rank=item.rank,
                    variant=item.variant,
                    score=item.score + structural_pts,
                    reason=item.reason,
                    triage_note=note,
                    structural_risk=structural_label,
                    recommended_assay=assay,
                    uniprot_id=ann.get("uniprot_id"),
                    amino_acid_position=_amino_acid_position(ann),
                )

    time_saved = _estimate_time_saved(len(variants))
    return TriageResponse(
        triage_results=triage_results,
        time_saved_estimate=time_saved,
    )


@router.post("/triage", response_model=TriageResponse)
async def triage(request: TriageRequest) -> TriageResponse:
    """
    Run the genomic triage pipeline: annotate variants via VEP, score, rank,
    and add optional LLM triage notes for top 3.
    """
    variants = [v.strip() for v in request.variants if v and v.strip()]
    if not variants:
        raise HTTPException(status_code=400, detail="At least one variant required")
    return await run_triage_pipeline(
        variants,
        request.symptom_keyword or "",
        semaphore=asyncio.Semaphore(DEFAULT_API_SEMAPHORE),
    )


@router.post("/upload_vcf", response_model=TriageResponse)
async def upload_vcf(
    file: UploadFile = File(..., description="VCF or VCF.gz file"),
    symptom_keyword: str = Form(default="", description="Primary symptom for gene relevance"),
) -> TriageResponse:
    """
    Upload a VCF file; extract variants with cyvcf2 and run triage pipeline with
    rate limiting (semaphore) to avoid API bans. Returns standard heatmap JSON.
    """
    if cyvcf2 is None:
        raise HTTPException(
            status_code=501,
            detail="VCF upload requires cyvcf2; pip install cyvcf2",
        )
    fname = (file.filename or "").lower()
    if fname.endswith(".vcf.gz"):
        suffix = ".vcf.gz"
    elif fname.endswith(".vcf"):
        suffix = ".vcf"
    else:
        suffix = ".vcf"
    try:
        content = await file.read()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to read uploaded file: {e}") from e
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    fd = None
    path = None
    try:
        fd, path = tempfile.mkstemp(suffix=suffix)
        os.write(fd, content)
        os.close(fd)
        fd = None
        variants = _parse_vcf_to_variants(Path(path), max_variants=UPLOAD_VCF_MAX_VARIANTS)
    except Exception as e:
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
        raise HTTPException(status_code=400, detail=f"VCF parse error: {e}") from e
    finally:
        if path and os.path.exists(path):
            try:
                os.unlink(path)
            except Exception:
                pass
    if not variants:
        raise HTTPException(status_code=400, detail="No variants found in VCF")
    sem = asyncio.Semaphore(DEFAULT_API_SEMAPHORE)
    return await run_triage_pipeline(
        variants,
        symptom_keyword.strip(),
        semaphore=sem,
        max_variants=UPLOAD_VCF_MAX_VARIANTS,
    )


async def _gather_safe(tasks):
    """Run asyncio.gather; on exception run sequentially to get partial results."""
    try:
        return await asyncio.gather(*tasks, return_exceptions=False)
    except Exception:
        out = []
        for t in tasks:
            try:
                out.append(await t)
            except Exception as e:
                out.append({"error": str(e)})
        return out