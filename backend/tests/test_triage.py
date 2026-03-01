"""Tests for triage scoring and pipeline (with mocked APIs)."""

import pytest
from unittest.mock import AsyncMock, patch

from app.triage_scoring import score_variant
from app.vep_client import variant_to_vep_region, parse_vep_response, GNOMAD_AF_RARE


class TestVepClient:
    def test_variant_to_vep_region(self):
        assert variant_to_vep_region("1-12345-A-T") == "1  12345  .  A  T  .  .  ."
        assert variant_to_vep_region("X-98765-G-C") == "X  98765  .  G  C  .  .  ."

    def test_variant_to_vep_region_invalid(self):
        assert variant_to_vep_region("") is None
        assert variant_to_vep_region("1-2-3") is None

    def test_parse_vep_response_handles_null(self):
        out = parse_vep_response("1-1-A-T", {})
        assert out["variant"] == "1-1-A-T"
        assert out.get("gnomad_af") is None
        assert out.get("consequence_terms") == []
        assert "error" not in out

    def test_parse_vep_response_list_wrapper(self):
        out = parse_vep_response("1-1-A-T", [{"gene_symbol": "BRCA1", "transcript_consequences": []}])
        assert out["gene_symbol"] == "BRCA1"

    def test_parse_vep_response_uniprot_and_position(self):
        vep = {
            "gene_symbol": "SCN1A",
            "transcript_consequences": [
                {
                    "swissprot": "P35498",
                    "protein_start": 123,
                    "canonical": 1,
                },
            ],
        }
        out = parse_vep_response("1-12345-A-T", vep)
        assert out["uniprot_id"] == "P35498"
        assert out["protein_position"] == 123


class TestTriageScoring:
    def test_score_max_rarity_impact_consequence_symptom(self):
        ann = {
            "gnomad_af": None,
            "consequence_terms": ["stop_gained"],
            "sift_prediction": "deleterious",
            "polyphen_prediction": "probably_damaging",
            "gene_symbol": "SCN1A",
        }
        gene_info = {"text_for_symptom": "SCN1A sodium channel Seizures epilepsy"}
        score, reason, gene_linked = score_variant(ann, gene_info, "Seizures")
        assert score >= 100
        assert gene_linked is True
        assert "rare" in reason.lower()
        assert "Seizures" in reason or "symptom" in reason.lower()

    def test_score_handles_missing_annotation_gracefully(self):
        ann = {"variant": "x", "error": "VEP HTTP 500"}
        gene_info = {"text_for_symptom": ""}
        score, reason, _ = score_variant(ann, gene_info, "")
        assert score == 0
        assert "error" in reason.lower()

    def test_score_no_rarity_when_gnomad_high(self):
        ann = {
            "gnomad_af": 0.01,
            "consequence_terms": ["missense_variant"],
            "sift_prediction": "tolerated",
            "polyphen_prediction": "benign",
            "gene_symbol": "BRCA1",
        }
        gene_info = {"text_for_symptom": "BRCA1 breast cancer"}
        score, _, _ = score_variant(ann, gene_info, "cancer")
        assert score <= 60  # no rarity, no protein impact, no high consequence; only maybe gene relevance


@pytest.mark.asyncio
async def test_triage_endpoint_mocked():
    """POST /api/triage returns 200 and ranked results when VEP/MyGene/PhyloP are mocked."""
    from fastapi.testclient import TestClient
    from app.main import app

    def _annotation(variant: str, gene: str = "SCN1A"):
        return {
            "variant": variant,
            "gnomad_af": None,
            "consequence_terms": ["missense_variant"],
            "sift_prediction": "deleterious",
            "polyphen_prediction": "probably_damaging",
            "gene_symbol": gene,
        }

    async def mock_vep_bulk(client, variants):
        return [_annotation(v) for v in variants]

    async def mock_mygene(client, gene_symbol):
        return {
            "gene_symbol": gene_symbol,
            "summary": "Sodium channel",
            "text_for_symptom": f"{gene_symbol} Seizures epilepsy",
        }

    with (
        patch("app.triage_router.fetch_vep_annotations_bulk", side_effect=mock_vep_bulk),
        patch("app.triage_router.fetch_phylop", AsyncMock(return_value=0.0)),
        patch("app.triage_router.fetch_gene_info", side_effect=mock_mygene),
        patch("app.triage_router.generate_triage_note", AsyncMock(return_value=None)),
    ):
        client = TestClient(app)
        resp = client.post(
            "/api/triage",
            json={"variants": ["1-12345-A-T", "2-99999-G-C"], "symptom_keyword": "Seizures"},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert "triage_results" in data
    assert len(data["triage_results"]) == 2
    assert "time_saved_estimate" in data
    assert data["triage_results"][0]["rank"] == 1
    assert data["triage_results"][0]["score"] >= 0
    assert "reason" in data["triage_results"][0]
