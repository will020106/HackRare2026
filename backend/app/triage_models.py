"""Pydantic models for the Genomic Triage Pipeline."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TriageRequest(BaseModel):
    """POST /triage body: list of variants and primary symptom keyword."""

    variants: list[str] = Field(
        ...,
        description="List of variants in chr-pos-ref-alt format (e.g. '1-12345-A-T')",
        min_length=1,
        max_length=500,
    )
    symptom_keyword: str = Field(
        default="",
        description="Primary symptom for gene relevance scoring (e.g. 'Seizures')",
    )


class TriageResultItem(BaseModel):
    """Single ranked variant in the triage output."""

    rank: int
    variant: str
    score: int
    reason: str
    triage_note: str | None = None


class TriageResponse(BaseModel):
    """Full triage pipeline response."""

    triage_results: list[TriageResultItem]
    time_saved_estimate: str
