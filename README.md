# RankGen

**RankGen** is a genomic variant triage engine that accepts a list of variants and a symptom keyword, annotates them (VEP, PhyloP, MyGene), scores and ranks them, and returns a ranked result set. The **top 3** variants additionally receive structural risk (AlphaFold), literature abstracts (Europe PMC), an LLM triage note, and an LLM assay recommendation. You can submit variants via the triage API or by uploading a VCF file.

## What RankGen Does

- **Annotate** variants using VEP (consequence, gnomAD AF, SIFT/PolyPhen, UniProt, protein position), PhyloP (conservation), and MyGene.info (gene summary, symptom text).
- **Score & rank** variants with a continuous scoring system so the most clinically relevant candidates rise to the top.
- **Enrich top 3** with structural risk (buried vs surface residue from AlphaFold), gene–assay literature, an LLM-generated triage note, and an assay recommendation.
- **VCF upload** — upload a VCF (or VCF.gz) with an optional symptom keyword; variants are extracted and run through the same pipeline (capped at 1000 per upload).

## Scoring System

Scores are **continuous** (floats) to avoid ties. The base score is computed for every variant; the top 3 then get an optional structural bonus.

### Base score (all variants)

| Component            | Max points | Logic |
|----------------------|------------|--------|
| **Rarity**           | 40         | Full 40 if gnomAD AF missing or &lt; 0.00001; otherwise scaled down by allele frequency. |
| **Protein impact**   | 30         | 15 pts if SIFT deleterious; 15 pts if PolyPhen damaging/probably/possibly. |
| **Consequence**      | 20         | 20 pts for stop_gained, frameshift_variant, or splice_acceptor_variant; 4 pts for missense. |
| **Gene relevance**   | 15         | 15 pts if gene summary matches symptom keyword or gene–symptom is in the known list (e.g. SCN1A↔seizures, MYBPC3↔cardiomyopathy, KCNQ1↔long qt). |
| **PhyloP**           | raw        | PhyloP value added as-is (typically −14 to +14). |
| **Phenotype multiplier** | 1.35×  | If the gene matches the symptom, total so far is multiplied by 1.35. |

### Structural bonus (top 3 only)

| Component         | Points | Logic |
|-------------------|--------|--------|
| **Structural risk** | +25 or 0 | +25 if residue SASA &lt; 20 Å² (buried in core); else 0. |

Final score for top-3 items = base score + structural bonus. Tuning (thresholds, point values, known gene–symptom pairs) is documented in the backend README and in `backend/app/triage_scoring.py`.

---

## Repo structure

```
/backend   FastAPI — annotation (VEP, PhyloP, MyGene), scoring, ranking, top-3 enrichment (structure, literature, LLM)
/frontend  Next.js — UI for triage and VCF upload
```

## Quick start

### 1. Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

- Health: http://localhost:8000/api/health  
- Triage: `POST http://localhost:8000/api/triage` (JSON: `variants`, `symptom_keyword`)  
- VCF upload: `POST http://localhost:8000/api/upload_vcf` (multipart: file + optional `symptom_keyword`)  
- Legacy demo variant: http://localhost:8000/api/variant/VCV000055441  

Optional: set `OPENAI_API_KEY` in `.env` at repo root for LLM triage notes and assay recommendations on the top 3.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

### 3. Tests

```bash
cd backend
pytest -v
```

## Run backend and frontend (two terminals)

**One-time setup (from repo root):**

```bash
# Backend
cd backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cd ..

# Frontend
cd frontend
npm install
cd ..
```

**Each run:**

- **Terminal 1 — Backend:** `cd backend && source .venv/bin/activate && uvicorn app.main:app --reload --port 8000`
- **Terminal 2 — Frontend:** `cd frontend && npm run dev`

Then open http://localhost:3000 and use http://localhost:8000/api/health to confirm the backend.

---

For pipeline details, concurrency, rate limits, and where to tune scoring, see **`backend/README.md`**.
