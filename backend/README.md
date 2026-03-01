# Genomic Triage Pipeline — Backend

FastAPI backend for the **Genomic Triage Engine**: accepts a list of variants and a symptom keyword, runs annotation (VEP, PhyloP, MyGene), scores and ranks variants, and returns a ranked heatmap JSON. The **top 3** variants additionally get structural risk (AlphaFold), literature abstracts (Europe PMC), an LLM triage note, and an LLM assay recommendation.

## Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Optional: set `OPENAI_API_KEY` for LLM-generated triage notes on the top 3 variants.

## Run

```bash
uvicorn app.main:app --reload --port 8000
```

- Health: http://localhost:8000/api/health  
- Triage: `POST http://localhost:8000/api/triage`  
- VCF upload: `POST http://localhost:8000/api/upload_vcf` (multipart: file + optional `symptom_keyword`)  
- Legacy demo variant: http://localhost:8000/api/variant/VCV000055441  

## Triage endpoint

**POST /api/triage**

Request body:

```json
{
  "variants": ["1-12345-A-T", "X-98765-G-C"],
  "symptom_keyword": "Seizures"
}
```

Response (Ranked Heatmap JSON):

```json
{
  "triage_results": [
    {
      "rank": 1,
      "variant": "1-12345-A-T",
      "score": 117, 
      "reason": "rare or missing in gnomAD; SIFT deleterious & PolyPhen damaging; ...",
      "triage_note": "Priority 1: Variant 1-12345-A-T is extremely rare...",
      "structural_risk": "High (Buried in core, SASA: 5.2)",
      "recommended_assay": "Consider patch-clamp assay for ion channel function...",
      "uniprot_id": "P12345",
      "amino_acid_position": 123
    }
  ],
  "time_saved_estimate": "4.5 Hours"
}
```

- **Top 3 only:** `triage_note`, `structural_risk`, and `recommended_assay` are populated for the top 3 ranked variants; others are `null`.
- **Essential genes** list is loaded from `app/data/essential_genes.json` (optional heuristic data).

---

## Pipeline overview (full flow)

End-to-end flow for **POST /api/triage** and **POST /api/upload_vcf**. Used for fine-tuning and debugging.

| Step | What runs | Where |
|------|------------|--------|
| 1 | Normalize variants, load essential genes | `triage_router.run_triage_pipeline` |
| 2 | **VEP bulk annotation** — consequence, gnomAD AF, SIFT/PolyPhen, UniProt ID, protein position | `vep_client.fetch_vep_annotations_bulk` |
| 3 | **PhyloP** per variant (conservation) | `myvariant_client.fetch_phylop` (concurrent) |
| 4 | **MyGene.info** per unique gene — summary + symptom text | `mygene_client.fetch_gene_info` (semaphore-limited) |
| 5 | **Score & rank** — continuous score, reason string, sort by score desc | `triage_scoring.score_variant` |
| 6 | Build initial `TriageResultItem` list (all variants) | `triage_router` |
| 7 | **Top 3 only** — for each of top 3, run in parallel per variant: | `triage_router.process_one_top` |
| 7a | Structural risk (AlphaFold PDB → SASA at residue) | `structure_analyzer.get_structural_risk` |
| 7b | Gene assay abstracts (Europe PMC) | `literature_miner.fetch_gene_assay_abstracts` |
| 7c | Triage note (OpenAI) or fallback | `triage_llm.generate_triage_note` / `format_triage_note_fallback` |
| 7d | Assay recommendation (OpenAI, uses abstracts) | `assay_recommender.recommend_assay` |
| 8 | Write back into top 3 items: `triage_note`, `structural_risk`, `recommended_assay`, `score += structural_pts` | `triage_router` |
| 9 | Return `TriageResponse` with `time_saved_estimate` | `triage_router` |

**Concurrency:** Step 2 is one bulk VEP call; steps 3–4 use `asyncio.gather` (with optional semaphore for MyGene). Step 7 runs 3 coroutines in parallel (`process_one_top(0..2)`); inside each, structural risk + abstracts run in parallel, then triage note + assay run in parallel.

---

## Scoring system (how scores are decided)

Scores are **continuous** (floats) to avoid ties. Base components live in `app/triage_scoring.py`; structural bonus is applied in the router after top-3 processing.

### Base score components (all variants)

| Component | Max points | Logic | Tune in |
|-----------|------------|--------|---------|
| **Rarity** | 40 | Full 40 if gnomAD AF missing or &lt; 0.00001; else scaled down by AF | `PTS_RARITY`, `vep_client.GNOMAD_AF_RARE` |
| **Protein impact** | 30 | 15 pts if SIFT deleterious (or "deleterious" in prediction); 15 pts if PolyPhen damaging/probably/possibly | `PTS_PROTEIN_IMPACT`, `vep_client.SIFT_DELETERIOUS`, `vep_client.POLYPHEN_DAMAGING`; split 15+15 in `score_variant` |
| **Consequence** | 20 | 20 if any of stop_gained, frameshift_variant, splice_acceptor_variant; else 4 if missense | `PTS_CONSEQUENCE_HIGH`, `vep_client.HIGH_CONSEQUENCES` |
| **Gene relevance** | 15 | 15 if gene summary matches symptom keyword or gene–symptom in known list | `PTS_GENE_RELEVANCE`, `KNOWN_GENE_SYMPTOM_PAIRS`, `mygene_client.gene_matches_symptom` |
| **PhyloP** | raw | PhyloP value added as-is (typically −14 to +14) | MyVariant API; no local constant |
| **Phenotype multiplier** | 1.35× | If gene matches symptom, total so far × 1.35 | `PHENOTYPE_MULTIPLIER` |

**Rarity scaling:** If gnomAD AF is present and ≥ threshold, points = `PTS_RARITY * max(0, 1 - AF/(AF_threshold*10))` so higher AF gives fewer points.

**Known gene–symptom pairs** (always get gene-relevance boost): `SCN1A`↔seizures/epilepsy, `MYBPC3`↔cardiomyopathy, `KCNQ1`↔long qt. Edit `KNOWN_GENE_SYMPTOM_PAIRS` in `triage_scoring.py` to add/change.

### Structural bonus (top 3 only)

| Component | Points | Logic | Tune in |
|-----------|--------|--------|---------|
| **Structural risk** | +25 or 0 | +25 if residue SASA &lt; 20 Å² (buried in core); else 0 | `structure_analyzer.SASA_BURIED_THRESHOLD`, `PTS_STRUCTURAL_HIGH_RISK` |

Final score for top-3 items = base score + structural bonus. `structural_risk` string is set to a human-readable label (e.g. "High (Buried in core, SASA: 5.2)").

### Where to change what

- **Rarity threshold / points:** `vep_client.GNOMAD_AF_RARE`, `triage_scoring.PTS_RARITY`
- **Protein predictors / points:** `vep_client.SIFT_DELETERIOUS`, `POLYPHEN_DAMAGING`; in `score_variant`, the 15+15 split
- **High-impact consequences / points:** `vep_client.HIGH_CONSEQUENCES`, `triage_scoring.PTS_CONSEQUENCE_HIGH` (and the 4-pt missense bump)
- **Gene–symptom weight / multiplier:** `triage_scoring.PTS_GENE_RELEVANCE`, `PHENOTYPE_MULTIPLIER`, `KNOWN_GENE_SYMPTOM_PAIRS`
- **Structural risk threshold / bonus:** `structure_analyzer.SASA_BURIED_THRESHOLD`, `PTS_STRUCTURAL_HIGH_RISK`
- **Pipeline order / concurrency:** `triage_router.run_triage_pipeline` and `process_one_top`
- **Rate limiting (VEP/MyGene):** `triage_router.DEFAULT_API_SEMAPHORE`; **VCF cap:** `triage_router.UPLOAD_VCF_MAX_VARIANTS`

## Test

```bash
pytest -v
```

## Phase 1: ClinVar Time Machine validation (2020 vs current)

**1. Download the two ClinVar VCFs** (from repo root):

```bash
cd data
# Use direct file URL so you get the binary, not an HTML directory listing
curl -L -o clinvar_2020.vcf.gz "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/archive_2.0/2020/clinvar_20201219.vcf.gz"
curl -L -o clinvar_current.vcf.gz "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz"
cd ..
```

(Or leave as `clinvar_20201219.vcf.gz` / `clinvar.vcf.gz` — the script will use those names if the preferred ones are missing.)

**2. Run the validator** (no server or frontend needed):

```bash
cd backend
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt   # if you haven’t yet (needs cyvcf2)
python clinvar_validator.py
```

**What it does:** Loads the 2020 ClinVar VCF, keeps variants with `CLNSIG=Uncertain_significance`, takes the first 100, runs them through the triage pipeline (VEP + scoring), picks the **Top 5** by score, then looks up those 5 in the **current** ClinVar VCF. The report shows whether any of our Top 5 are now classified as **Pathogenic** in the current release — i.e. the “time machine” check.

## Phase 2: VCF upload (stress test)

**POST /api/upload_vcf** (multipart form)

- `file`: VCF or VCF.gz (e.g. 1000 Genomes exome).
- `symptom_keyword`: optional string for gene relevance.

Uses `cyvcf2` to extract variants and runs triage with a semaphore (default 10 concurrent API calls) to avoid rate limits. Returns the same ranked heatmap JSON as `/api/triage`. Capped at 1000 variants per upload.

## Execution constraints

- No heavy local databases; external APIs only (VEP, MyGene).
- Null/missing values from APIs are handled without crashing the pipeline.
- VCF parsing uses `cyvcf2` only (no custom string-splitting).
