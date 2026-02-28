"""Feature computation for variant conflict analysis."""

from __future__ import annotations

from typing import Optional


def compute_presence_flags(counts: dict[str, int]) -> dict[str, bool]:
    p = counts["pathogenic"]
    lp = counts["likely_pathogenic"]
    vus = counts["uncertain_significance"]
    lb = counts["likely_benign"]
    b = counts["benign"]
    return {
        "has_PLP": (p + lp) > 0,
        "has_VUS": vus > 0,
        "has_BLB": (b + lb) > 0,
    }


def compute_severity(flags: dict[str, bool]) -> tuple[str, float]:
    """Return (severity_class, severity_value)."""
    if flags["has_PLP"] and flags["has_BLB"]:
        return "P/LP vs B/LB", 1.0
    if flags["has_PLP"] and flags["has_VUS"]:
        return "P/LP vs VUS", 0.7
    if flags["has_VUS"] and flags["has_BLB"]:
        return "VUS vs B/LB", 0.5
    return "No meaningful conflict", 0.0


def compute_dispersion(counts: dict[str, int]) -> tuple[float, float]:
    """Return (max_vote_share, dispersion). Safe when total=0."""
    values = list(counts.values())
    total = sum(values)
    if total == 0:
        return 0.0, 0.0
    max_vote_share = max(values) / total
    return max_vote_share, 1.0 - max_vote_share


def compute_af_sanity(
    max_af: Optional[float],
    threshold: float,
) -> tuple[Optional[bool], str]:
    """Return (af_redflag, af_note)."""
    if max_af is None:
        return None, "AF not available"
    if max_af >= threshold:
        return True, (
            f"max AF {max_af} >= threshold {threshold} — "
            "variant may be too common to be pathogenic"
        )
    return False, (
        f"max AF {max_af} < threshold {threshold} — "
        "consistent with rare pathogenic variant"
    )


def compute_conflict_score(
    severity_value: float,
    dispersion: float,
    review_weight: float,
    af_redflag: Optional[bool],
) -> tuple[float, list[str]]:
    """
    score = 100 * (0.45*severity + 0.30*dispersion + 0.15*review_weight + 0.10*af_val)
    Returns (score, breakdown list).
    """
    af_val = 0.0 if af_redflag is None else (1.0 if af_redflag else 0.0)

    severity_contrib = 0.45 * severity_value
    dispersion_contrib = 0.30 * dispersion
    review_contrib = 0.15 * review_weight
    af_contrib = 0.10 * af_val

    score = 100.0 * (severity_contrib + dispersion_contrib + review_contrib + af_contrib)

    breakdown = [
        f"Severity component: 0.45 × {severity_value:.2f} = {severity_contrib:.3f}",
        f"Dispersion component: 0.30 × {dispersion:.2f} = {dispersion_contrib:.3f}",
        f"Review-weight component: 0.15 × {review_weight:.2f} = {review_contrib:.3f}",
        f"AF-redflag component: 0.10 × {af_val:.1f} = {af_contrib:.3f}",
        f"Raw sum = {severity_contrib + dispersion_contrib + review_contrib + af_contrib:.3f}",
        f"Score = 100 × raw = {score:.1f}",
    ]
    return round(score, 2), breakdown


def build_reasons(
    severity_class: str,
    severity_value: float,
    dispersion: float,
    af_redflag: Optional[bool],
    af_note: str,
    review_text: str,
) -> list[str]:
    reasons: list[str] = []
    if severity_value > 0:
        reasons.append(
            f"Conflict type: {severity_class} (severity {severity_value})"
        )
    else:
        reasons.append("No meaningful conflict detected among submissions.")

    if dispersion >= 0.5:
        reasons.append(
            f"High dispersion ({dispersion:.2f}) — votes are spread across categories."
        )
    elif dispersion > 0:
        reasons.append(
            f"Moderate dispersion ({dispersion:.2f}) — one category dominates."
        )

    reasons.append(f"Review status: {review_text}")
    reasons.append(f"AF check: {af_note}")
    return reasons
