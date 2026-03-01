"""FastAPI app — Conflict Radar single-variant demo."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

# Load .env from repo root so OPENAI_API_KEY is available when running from backend/
load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .manual_data import MANUAL_VARIANT
from .features import (
    compute_presence_flags,
    compute_severity,
    compute_dispersion,
    compute_af_sanity,
    compute_conflict_score,
    build_reasons,
)
from .models import (
    AFSanity,
    ConflictScore,
    DerivedFeatures,
    ReviewStatus,
    SubmitterCounts,
    VariantAnalysis,
)
from .triage_router import router as triage_router

app = FastAPI(title="Genomic Triage Pipeline — Conflict Radar")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(triage_router)


def _build_analysis() -> VariantAnalysis:
    mv = MANUAL_VARIANT
    counts = mv["submitter_counts"]
    total = sum(counts.values())

    flags = compute_presence_flags(counts)
    severity_class, severity_value = compute_severity(flags)
    max_vote_share, dispersion = compute_dispersion(counts)

    af_data = mv["af"]
    af_redflag, af_note = compute_af_sanity(af_data["max_af"], af_data["threshold"])

    score, breakdown = compute_conflict_score(
        severity_value, dispersion, mv["review_weight"], af_redflag,
    )

    reasons = build_reasons(
        severity_class, severity_value, dispersion,
        af_redflag, af_note, mv["review_status"]["text"],
    )

    return VariantAnalysis(
        vcv=mv["vcv"],
        gene=mv["gene"],
        rsid=mv["rsid"],
        submitter_counts=SubmitterCounts(**counts, total=total),
        manual_inputs={
            "submitter_counts": counts,
            "review_status": mv["review_status"],
            "af": af_data,
            "review_weight": mv["review_weight"],
        },
        derived=DerivedFeatures(
            **flags,
            severity_class=severity_class,
            severity_value=severity_value,
            max_vote_share=round(max_vote_share, 4),
            dispersion=round(dispersion, 4),
            review_status=ReviewStatus(**mv["review_status"]),
            af_sanity=AFSanity(
                max_af=af_data["max_af"],
                popmax_population=af_data["popmax_population"],
                threshold=af_data["threshold"],
                af_redflag=af_redflag,
                af_note=af_note,
            ),
        ),
        conflict_score=ConflictScore(score=score, breakdown=breakdown),
        reasons=reasons,
    )


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/variant/{vcv}", response_model=VariantAnalysis)
def get_variant(vcv: str):
    if vcv != MANUAL_VARIANT["vcv"]:
        raise HTTPException(404, detail=f"Variant {vcv} not found. Demo only supports {MANUAL_VARIANT['vcv']}.")
    return _build_analysis()
