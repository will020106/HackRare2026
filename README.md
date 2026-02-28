# Conflict Radar — Single Variant Demo

End-to-end demo that computes and displays conflict-analysis features for
ClinVar variant **VCV000055441**. All inputs are manually hardcoded so the
pipeline can be validated before real ClinVar ingestion is built.

## Repo structure

```
/backend    FastAPI — computes features from manual data
/frontend   Next.js — renders the analysis page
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

Health check: http://localhost:8000/api/health
Variant API: http://localhost:8000/api/variant/VCV000055441

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000 and click "Open Demo Variant".

### 3. Tests

```bash
cd backend
pytest -v
```

## Command sequence to run backend and frontend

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

**Every time you want to run the app (use two terminals):**

**Terminal 1 — Backend:**
```bash
cd backend
source .venv/bin/activate   # Windows: .venv\Scripts\activate
uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — Frontend:**
```bash
cd frontend
npm run dev
```

Then open http://localhost:3000 (frontend) and use http://localhost:8000/api/health to confirm the backend.

## Editing manual inputs

All hardcoded values live in **`backend/app/manual_data.py`** in the
`MANUAL_VARIANT` dict. Change the counts, AF, review status, or review weight,
restart the backend, and the page will reflect the new computed features.
