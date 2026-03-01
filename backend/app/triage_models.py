"""Pydantic models for the Genomic Triage Pipeline."""

from __future__ import annotations

from pydantic import BaseModel, Field


class TriageRequest(BaseModel):
    """POST /triage body: list of variants and primary symptom keyword."""

    variants: list[str] = Field(
        ...,
        description="List of variants in chr-pos-ref-alt format (e.g. '1-12345-A-T')",
        min_length=1,
        max_length=1000,
    )
    symptom_keyword: str = Field(
        default="",
        description="Primary symptom for gene relevance scoring (e.g. 'Seizures')",
    )


class TriageResultItem(BaseModel):
    """Single ranked variant in the triage output. UniProt ID and position are strictly separate."""

    rank: int
    variant: str
    score: float
    reason: str
    triage_note: str | None = None
    structural_risk: str | None = None  # e.g. "High (Buried in core, SASA: 5.2)"
    recommended_assay: str | None = None  # OpenAI-synthesized lab assay recommendation
    uniprot_id: str | None = None  # Base UniProt ID only (no version), for 3D AlphaFold viewer
    amino_acid_position: int | None = None  # Mutated residue position (1-based), for SASA/display


class TriageResponse(BaseModel):
    """Full triage pipeline response."""

    triage_results: list[TriageResultItem]
    time_saved_estimate: str  # Dynamic: 5 min per variant, e.g. "8 Hours 20 Minutes"
