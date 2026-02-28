"""Triage algorithm: weighted scoring (max 100 pts) and reason string."""

from __future__ import annotations

import logging

from .vep_client import (
    GNOMAD_AF_RARE,
    HIGH_CONSEQUENCES,
    POLYPHEN_DAMAGING,
    SIFT_DELETERIOUS,
)
from .mygene_client import gene_matches_symptom

logger = logging.getLogger(__name__)

# Weights (max 100)
PTS_RARITY = 40
PTS_PROTEIN_IMPACT = 30
PTS_CONSEQUENCE_HIGH = 20
PTS_GENE_RELEVANCE = 10


def score_variant(
    annotation: dict,
    gene_info: dict,
    symptom_keyword: str,
) -> tuple[int, str]:
    """
    Compute triage score (0–100) and a short reason string.
    annotation: from parse_vep_response / fetch_vep_annotation
    gene_info: from fetch_gene_info (must have "text_for_symptom")
    """
    score = 0
    reasons: list[str] = []

    if annotation.get("error"):
        raw_error = annotation["error"]
        reason_str = f"Annotation error: {raw_error}"
        # Log raw API error to console when score is 0 (helps diagnose 404 vs 400 etc.)
        logger.error(
            "Triage score 0 for variant %s — raw API error: %s",
            annotation.get("variant", "?"),
            raw_error,
        )
        print(f"[TRIAGE] Score 0 — variant: {annotation.get('variant', '?')}; raw API error: {raw_error}")
        return 0, reason_str

    # Population Rarity (+40): gnomAD AF < 0.00001 or missing
    gnomad_af = annotation.get("gnomad_af")
    if gnomad_af is None or (isinstance(gnomad_af, (int, float)) and gnomad_af < GNOMAD_AF_RARE):
        score += PTS_RARITY
        reasons.append("rare or missing in gnomAD")
    else:
        reasons.append("present in gnomAD (not rare)")

    # Protein Impact (+30): SIFT deleterious AND PolyPhen probably_damaging
    sift = (annotation.get("sift_prediction") or "").lower()
    polyphen = (annotation.get("polyphen_prediction") or "").lower()
    sift_ok = sift in SIFT_DELETERIOUS or "deleterious" in sift
    poly_ok = polyphen in POLYPHEN_DAMAGING or "damaging" in polyphen or "probably" in polyphen
    if sift_ok and poly_ok:
        score += PTS_PROTEIN_IMPACT
        reasons.append("SIFT deleterious & PolyPhen damaging")
    else:
        reasons.append("protein impact not both deleterious/damaging")

    # Consequence High (+20): stop_gained, frameshift, splice_acceptor
    terms = [c.lower() for c in (annotation.get("consequence_terms") or [])]
    has_high = any(t in HIGH_CONSEQUENCES for t in terms)
    if has_high:
        score += PTS_CONSEQUENCE_HIGH
        reasons.append("high-impact consequence (stop/frameshift/splice)")
    else:
        reasons.append("no high-impact consequence")

    # Gene Relevance (+10): gene associated with primary symptom
    text = gene_info.get("text_for_symptom") or ""
    if gene_matches_symptom(text, symptom_keyword):
        score += PTS_GENE_RELEVANCE
        reasons.append(f"gene linked to symptom '{symptom_keyword}'")
    else:
        reasons.append("gene not linked to given symptom")

    reason_str = "; ".join(reasons)
    return min(100, score), reason_str
