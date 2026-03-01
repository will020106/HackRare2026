"""Triage algorithm: continuous scoring (no ties), PhyloP, phenotype multiplier, and reason string."""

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

# Known gene–symptom pairs (symptom lowercase) so key genes always get phenotype boost
KNOWN_GENE_SYMPTOM_PAIRS: set[tuple[str, str]] = {
    ("SCN1A", "seizures"), ("SCN1A", "epilepsy"),
    ("MYBPC3", "cardiomyopathy"),
    ("KCNQ1", "long qt"), ("KCNQ1", "long qt syndrome"),
}

# Base weights for continuous components (no integer-only bins)
PTS_RARITY = 40.0
PTS_PROTEIN_IMPACT = 30.0
PTS_CONSEQUENCE_HIGH = 20.0
PTS_GENE_RELEVANCE = 15.0   # increased so phenotype match has more impact
PHENOTYPE_MULTIPLIER = 1.35  # stronger boost when gene matches symptom (was 1.2)


def score_variant(
    annotation: dict,
    gene_info: dict,
    symptom_keyword: str,
) -> tuple[float, str, bool]:
    """
    Compute triage score (continuous float), a short reason string, and gene_linked_to_symptom.
    Uses continuous components to avoid ties; adds raw PhyloP; applies
    1.2x multiplier when gene matches the searched phenotype (e.g. Cardiomyopathy).
    annotation: from parse_vep_response / fetch_vep_annotation
    gene_info: from fetch_gene_info (must have "text_for_symptom")
    Returns: (score, reason_str, gene_linked_to_symptom)
    """
    score = 0.0
    reasons: list[str] = []

    if annotation.get("error"):
        raw_error = annotation["error"]
        reason_str = f"Annotation error: {raw_error}"
        logger.error(
            "Triage score 0 for variant %s — raw API error: %s",
            annotation.get("variant", "?"),
            raw_error,
        )
        logger.warning("Triage score 0 — variant: %s; raw API error: %s", annotation.get("variant", "?"), raw_error)
        return 0.0, reason_str, False

    # Rarity: continuous — full pts if rare/missing, else scale down by AF
    gnomad_af = annotation.get("gnomad_af")
    if gnomad_af is None:
        score += PTS_RARITY
        reasons.append("rare or missing in gnomAD")
    elif isinstance(gnomad_af, (int, float)) and gnomad_af < GNOMAD_AF_RARE:
        score += PTS_RARITY
        reasons.append("rare or missing in gnomAD")
    else:
        af = float(gnomad_af) if gnomad_af is not None else 1.0
        # Continuous: fewer points as AF increases
        rarity_frac = max(0.0, 1.0 - (af / max(af, GNOMAD_AF_RARE * 10)))
        score += PTS_RARITY * rarity_frac
        reasons.append("present in gnomAD (not rare)")

    # Protein impact: continuous — partial credit per predictor
    sift = (annotation.get("sift_prediction") or "").lower()
    polyphen = (annotation.get("polyphen_prediction") or "").lower()
    sift_ok = sift in SIFT_DELETERIOUS or "deleterious" in sift
    poly_ok = polyphen in POLYPHEN_DAMAGING or "damaging" in polyphen or "probably" in polyphen
    pts_protein = (15.0 if sift_ok else 0.0) + (15.0 if poly_ok else 0.0)
    score += pts_protein
    if sift_ok and poly_ok:
        reasons.append("SIFT deleterious & PolyPhen damaging")
    else:
        reasons.append("protein impact not both deleterious/damaging")

    # Consequence: continuous — full pts for high-impact, small bonus for missense
    terms = [c.lower() for c in (annotation.get("consequence_terms") or [])]
    has_high = any(t in HIGH_CONSEQUENCES for t in terms)
    if has_high:
        score += PTS_CONSEQUENCE_HIGH
        reasons.append("high-impact consequence (stop/frameshift/splice)")
    else:
        # Minor continuous bump for missense to break ties
        is_missense = any("missense" in t for t in terms)
        score += 4.0 if is_missense else 0.0
        reasons.append("no high-impact consequence")

    # Gene relevance: dynamic summary search first, hardcoded known pairs as fallback only
    text = gene_info.get("text_for_symptom") or ""
    gene_symbol = (annotation.get("gene_symbol") or "").strip().upper()
    symptom_norm = (symptom_keyword or "").strip()
    symptom_lower = symptom_norm.lower()
    gene_matches = gene_matches_symptom(text, symptom_keyword) or (
        (gene_symbol, symptom_lower) in KNOWN_GENE_SYMPTOM_PAIRS
    )
    if gene_matches:
        score += PTS_GENE_RELEVANCE
        reasons.append(f"gene linked to symptom '{symptom_keyword}'")
    else:
        reasons.append("gene not linked to given symptom")

    # Add raw PhyloP score (continuous, breaks ties; typically in [-14, 14])
    phylop = float(annotation.get("phylop") or 0.0)
    score += phylop
    if phylop != 0.0:
        reasons.append(f"PhyloP={phylop:.2f}")

    # Phenotype multiplier: if user searched for e.g. Cardiomyopathy and gene matches that HPO term
    if gene_matches:
        score *= PHENOTYPE_MULTIPLIER
        reasons.append(f"phenotype multiplier {PHENOTYPE_MULTIPLIER}x")

    reason_str = "; ".join(reasons)
    return score, reason_str, gene_matches
