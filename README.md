# AI Release Timeline (Open Weights + APIs)

This is a lightweight, timeline UI (single-page app) + a small FastAPI backend.

## Why a backend?
This app uses **lazy monthly refresh**:
- On the **first request** in a new month, the backend checks `last_refresh_month`.
- If it changed, it pulls new open-weight releases from Hugging Face (tracked orgs), merges them into `data/events.json`, and serves the updated timeline.

## What updates automatically?
✅ Open-weight models on Hugging Face (via `huggingface_hub.HfApi().list_models(...)`)

⚠️ "API-only" releases (OpenAI, Anthropic, Google hosted models, etc.) are **not reliably discoverable via Hugging Face**.


## Run locally
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open: http://127.0.0.1:8000

## Configure tracked orgs
Edit `data/events.json` → `tracked_orgs`.

## Optional: private Hub access
Set `HF_TOKEN` if you want to query private repos or higher rate limits.

## Endpoints
- `GET /` → timeline UI
- `GET /api/events?category=open-weights|api|all&q=...`

