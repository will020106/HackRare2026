"""Triage pipeline: POST /triage with concurrent VEP, scoring, ranking, and LLM notes."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException

from .mygene_client import fetch_gene_info
from .triage_llm import format_triage_note_fallback, generate_triage_note
from .triage_models import TriageRequest, TriageResponse, TriageResultItem
from .triage_scoring import score_variant
from .vep_client import fetch_vep_annotation

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["triage"])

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
    """Rough estimate: manual review ~15 min per variant."""
    minutes = max(0, num_variants * 15)
    if minutes >= 60:
        return f"{minutes / 60:.1f} Hours"
    return f"{minutes} Minutes"


@router.post("/triage", response_model=TriageResponse)
async def triage(request: TriageRequest) -> TriageResponse:
    """
    Run the genomic triage pipeline: annotate variants via VEP, score, rank,
    and add optional LLM triage notes for top 3.
    """
    _load_essential_genes()
    symptom_keyword = (request.symptom_keyword or "").strip()
    variants = [v.strip() for v in request.variants if v and v.strip()]
    if not variants:
        raise HTTPException(status_code=400, detail="At least one variant required")

    started = time.perf_counter()

    async with httpx.AsyncClient() as client:
        # 1. Concurrent VEP for all variants
        vep_tasks = [fetch_vep_annotation(client, v) for v in variants]
        annotations = await _gather_safe(vep_tasks)

        # 2. Unique genes and fetch MyGene in parallel
        gene_symbols = list({a.get("gene_symbol") for a in annotations if a.get("gene_symbol")})
        mygene_tasks = [fetch_gene_info(client, g) for g in gene_symbols]
        gene_infos_list = await _gather_safe(mygene_tasks)
        gene_info_by_symbol = {
            (g.get("gene_symbol") or ""): g for g in gene_infos_list if g.get("gene_symbol")
        }

        # 3. Score each variant
        scored: list[tuple[str, int, str, dict, dict]] = []
        for ann in annotations:
            variant = ann.get("variant", "")
            gene_symbol = ann.get("gene_symbol")
            gene_info = gene_info_by_symbol.get(gene_symbol or "") or {
                "gene_symbol": gene_symbol,
                "summary": None,
                "text_for_symptom": gene_symbol or "",
            }
            score, reason = score_variant(ann, gene_info, symptom_keyword)
            scored.append((variant, score, reason, ann, gene_info))

        # 4. Sort by score descending
        scored.sort(key=lambda x: (-x[1], x[0]))

        # 5. Build triage_results with rank
        triage_results: list[TriageResultItem] = []
        for rank, (variant, score, reason, ann, gene_info) in enumerate(scored, start=1):
            triage_results.append(
                TriageResultItem(
                    rank=rank,
                    variant=variant,
                    score=score,
                    reason=reason,
                    triage_note=None,
                )
            )

        # 6. Top 3: LLM triage note (optional)
        for i in range(min(3, len(triage_results))):
            item = triage_results[i]
            ann = scored[i][3]
            note = await generate_triage_note(
                rank=item.rank,
                variant=item.variant,
                score=item.score,
                reason=item.reason,
                gene_symbol=ann.get("gene_symbol"),
                symptom_keyword=symptom_keyword,
            )
            if not note:
                note = format_triage_note_fallback(
                    item.rank,
                    item.variant,
                    item.score,
                    ann.get("gene_symbol"),
                    symptom_keyword,
                )
            triage_results[i] = TriageResultItem(
                rank=item.rank,
                variant=item.variant,
                score=item.score,
                reason=item.reason,
                triage_note=note,
            )

    elapsed = time.perf_counter() - started
    time_saved = _estimate_time_saved(len(variants))

    return TriageResponse(
        triage_results=triage_results,
        time_saved_estimate=time_saved,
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
