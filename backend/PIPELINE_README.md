# Genomic Triage Pipeline — Backend Overview

**One-line summary:** The backend accepts a list of genetic variants plus a symptom (e.g. “Seizures”), annotates them via external APIs, scores and ranks them by clinical relevance, and returns a prioritized list with optional AI triage notes for the top variants.

---

## What the pipeline does (high level)

1. **Input:** List of variants (e.g. `1-12345-A-T`) + symptom keyword (e.g. `Seizures`).
2. **Annotate:** Each variant is sent to **Ensembl VEP** for consequence, gnomAD frequency, SIFT/PolyPhen, PhyloP.
3. **Gene context:** For each unique gene, **MyGene.info** is called to get summary/phenotype text.
4. **Score:** Each variant gets a **continuous score** from rarity, protein impact, consequence, gene–symptom match, PhyloP, and a phenotype multiplier.
5. **Rank:** Variants are sorted by score (highest first).
6. **Output:** Ranked list with score and reason; top 3 get optional **LLM triage notes** (OpenAI).

---

## Pipeline flow (slide-friendly)

```
┌─────────────────────────────────────────────────────────────────────────┐
│  INPUT                                                                   │
│  • variants: ["1-12345-A-T", "2-166009753-C-A", ...]                    │
│  • symptom_keyword: "Seizures"                                           │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STEP 1 — Variant annotation (VEP)                                       │
│  • One request per variant to Ensembl VEP REST API                      │
│  • Concurrency limited (e.g. 3) + retry on 429 rate limit               │
│  • Out: gnomAD AF, consequence terms, SIFT, PolyPhen, PhyloP, gene       │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STEP 2 — Gene info (MyGene.info)                                       │
│  • One request per unique gene symbol from VEP                           │
│  • Fetches summary, name, alias for phenotype/symptom matching           │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STEP 3 — Scoring (per variant)                                         │
│  • Rarity (gnomAD) + Protein impact (SIFT/PolyPhen) + Consequence        │
│  • + Gene–symptom match + PhyloP + phenotype multiplier if match        │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  STEP 4 — Rank + optional LLM notes                                      │
│  • Sort by score descending                                              │
│  • Top 3: optional GPT-3.5 triage note (if OPENAI_API_KEY set)           │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  OUTPUT                                                                  │
│  • triage_results: [{ rank, variant, score, reason, triage_note }, ...]  │
│  • time_saved_estimate: e.g. "4.5 Hours"                                │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Scoring breakdown (what drives the rank)

| Component              | Max contribution | What it uses |
|------------------------|------------------|--------------|
| **Rarity**             | 40 pts           | gnomAD AF &lt; 1e-5 or missing → full; else continuous scale |
| **Protein impact**     | 30 pts           | SIFT deleterious (15) + PolyPhen damaging (15) |
| **Consequence**        | 20 pts           | stop_gained / frameshift / splice_acceptor → 20; missense → 4 |
| **Gene relevance**     | 15 pts           | Gene linked to symptom (MyGene text or known pairs, e.g. SCN1A–Seizures) |
| **PhyloP**             | raw added        | Conservation score from VEP (continuous, breaks ties) |
| **Phenotype multiplier** | 1.35×          | Applied when gene matches symptom (e.g. SCN1A + “Seizures”) |

Scores are **continuous** (no integer bins) to avoid ties. Known gene–symptom pairs (SCN1A–Seizures, MYBPC3–Cardiomyopathy, KCNQ1–Long QT) and **symptom synonyms** (e.g. “Seizures” ↔ “epilepsy”, “seizure”) ensure key genes get the boost even when the API text wording differs.

---

## Data sources (no local variant DB)

| Source            | Role |
|-------------------|------|
| **Ensembl VEP**   | Consequence, gnomAD AF, SIFT, PolyPhen, PhyloP, gene symbol. REST API, rate-limited; we retry on 429. |
| **MyGene.info**   | Gene summary/name/alias for symptom matching (e.g. “epilepsy” in SCN1A summary). |
| **OpenAI (optional)** | One-sentence triage note for top 3 variants when `OPENAI_API_KEY` is set. |

---

## API endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/health` | GET | Liveness check. |
| `/api/triage` | POST | **Main pipeline:** body = `{ "variants": [...], "symptom_keyword": "Seizures" }`. Returns ranked list + time estimate. |
| `/api/upload_vcf` | POST | Upload VCF/VCF.gz; extract variants with cyvcf2; run same triage pipeline (max 1000 variants). |
| `/api/variant/{vcv}` | GET | Legacy single-variant Conflict Radar demo (hardcoded variant). |

---

## Validation & tests

- **Spike-and-Recover (`spike_test.py`):** 3 known Pathogenic spikes (e.g. SCN1A for Seizures) + 997 random VUS from ClinVar 2020 → shuffle → run triage with symptom “Seizures”. **Success:** SCN1A in top 3.
- **ClinVar Time Machine (`clinvar_validator.py`):** Score 2020 ClinVar VUS with the pipeline; check whether our Top 5 are now Pathogenic in current ClinVar (retrospective validation).

---

## Key files (for slides / architecture)

| File | Role |
|------|------|
| `app/main.py` | FastAPI app, CORS, health, legacy variant demo; mounts triage router. |
| `app/triage_router.py` | `/api/triage`, `/api/upload_vcf`; orchestrates pipeline (VEP → MyGene → score → rank → LLM). |
| `app/vep_client.py` | VEP REST client: format variant, call API, parse response, retry on 429, extract gnomAD/SIFT/PolyPhen/PhyloP. |
| `app/mygene_client.py` | MyGene.info client; symptom synonyms + `gene_matches_symptom()`. |
| `app/triage_scoring.py` | `score_variant()`: continuous scoring + known gene–symptom pairs + phenotype multiplier. |
| `app/triage_llm.py` | Optional GPT-3.5 triage note for top 3. |
| `app/triage_models.py` | Pydantic: `TriageRequest`, `TriageResponse`, `TriageResultItem`. |
| `spike_test.py` | Spike-and-recover validation (3 spikes + 997 VUS → triage → Top 10 report). |
| `clinvar_validator.py` | ClinVar 2020 vs current: Top 5 upgrade check. |

---

## Run & setup (short)

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Optional: export OPENAI_API_KEY=... for LLM notes
uvicorn app.main:app --reload --port 8000
```

- Health: http://localhost:8000/api/health  
- Triage: `POST http://localhost:8000/api/triage` with JSON body above.

---

*This document describes the full backend pipeline for slideshow or onboarding.*
