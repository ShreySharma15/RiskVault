# RiskVault — Commercial Submission Intelligence

RiskVault is a demo-ready commercial submission consistency and risk data quality workspace. It turns source documents into traceable fields, surfaces discrepancies and missing information, and leaves all underwriting decisions with the human reviewer.

## Run locally

Requirements: Node.js 20+ and Python 3.11+.

```powershell
npm install
npm run dev
```

In another terminal, the FastAPI service is available with:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
uvicorn backend.app.main:app --reload --port 8000
```

The frontend demo works without the API, database, AI provider, or credentials. The API foundation exposes demo, submission, upload, processing-status, fields, conflicts, missing-information, and evidence endpoints. Configure `NEXT_PUBLIC_API_URL` for a non-default local API URL and `FRONTEND_ORIGINS` for allowed browser origins.

## Current integration boundary

Demo data is deterministic synthetic data. Uploaded files are type and size validated and indexed in the in-memory development service; durable Supabase storage/database and provider-backed extraction require environment-specific credentials and adapters. `backend/app/ai/provider.py` defines the replaceable structured-output boundary. Never pass API keys to frontend settings.

No accept/decline decision is generated. Submission Quality describes information completeness and consistency, not insurability.
