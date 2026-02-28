# Genomic Triage Pipeline — Backend

FastAPI backend for the **Genomic Triage Engine**: accepts a list of variants and a symptom keyword, calls Ensembl VEP and MyGene.info, scores and ranks variants, and returns a ranked heatmap JSON with optional LLM triage notes for the top 3.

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
      "score": 92,
      "reason": "rare or missing in gnomAD; SIFT deleterious & PolyPhen damaging; ...",
      "triage_note": "Priority 1: Variant 1-12345-A-T is extremely rare..."
    }
  ],
  "time_saved_estimate": "4.5 Hours"
}
```

- **Data sources:** Ensembl VEP (consequence, gnomAD AF, SIFT/PolyPhen), MyGene.info (gene summary for symptom matching).
- **Scoring (max 100):** Population rarity (+40), Protein impact (+30), High consequence (+20), Gene relevance to symptom (+10).
- **Top 3** get an optional `triage_note` from GPT-3.5-turbo when `OPENAI_API_KEY` is set; otherwise a short fallback note is returned.
- **Essential genes** list is loaded from `app/data/essential_genes.json` (optional heuristic data).

## Test

```bash
pytest -v
```

## Execution constraints

- No heavy local databases; external APIs only (VEP, MyGene).
- Null/missing values from APIs are handled without crashing the pipeline.
