"""Pydantic response models."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class SubmitterCounts(BaseModel):
    pathogenic: int
    likely_pathogenic: int
    uncertain_significance: int
    likely_benign: int
    benign: int
    total: int


class ReviewStatus(BaseModel):
    stars: Optional[int] = None
    text: str


class AFSanity(BaseModel):
    max_af: Optional[float]
    popmax_population: Optional[str]
    threshold: float
    af_redflag: Optional[bool]
    af_note: str


class DerivedFeatures(BaseModel):
    has_PLP: bool
    has_VUS: bool
    has_BLB: bool
    severity_class: str
    severity_value: float
    max_vote_share: float
    dispersion: float
    review_status: ReviewStatus
    af_sanity: AFSanity


class ConflictScore(BaseModel):
    score: float
    breakdown: list[str]


class VariantAnalysis(BaseModel):
    vcv: str
    gene: Optional[str]
    rsid: Optional[str]
    submitter_counts: SubmitterCounts
    manual_inputs: dict
    derived: DerivedFeatures
    conflict_score: ConflictScore
    reasons: list[str]
