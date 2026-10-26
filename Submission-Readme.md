# RiskVault — Commercial Submission Intelligence

> Historical concept brief. For implemented V1 behavior, setup, and verified results, see [README.md](README.md) and [verification report](reports/verification.md). AI/provider plans and prototype metrics below are not V1 runtime behavior.

RiskVault is a competition-oriented InsurTech application concept for turning fragmented commercial insurance submissions into a structured, evidence-backed risk record. It helps reviewers see what information is present, where it came from, and where documents disagree or leave gaps.

RiskVault is an intelligence layer around commercial underwriting. It supports the human underwriter and does not accept, decline, price, or determine the insurability of a policy.

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [Problem Statement](#problem-statement)
3. [Product Principles](#product-principles)
4. [Current Implementation Status](#current-implementation-status)
5. [Core Workflow](#core-workflow)
6. [Architecture](#architecture)
7. [Technology Stack](#technology-stack)
8. [Frontend](#frontend)
9. [Backend API](#backend-api)
10. [Demo Scenario](#demo-scenario)
11. [Data Quality and Validation](#data-quality-and-validation)
12. [Evidence and Explainability](#evidence-and-explainability)
13. [Project Structure](#project-structure)
14. [Installation](#installation)
15. [Running the Application](#running-the-application)
16. [API Reference](#api-reference)
17. [Environment Configuration](#environment-configuration)
18. [Security Notes](#security-notes)
19. [Limitations](#limitations)
20. [Roadmap](#roadmap)
21. [Demo Walkthrough](#demo-walkthrough)
22. [License](#license)

---

## Project Overview

Commercial submissions arrive as collections of applications, property schedules, loss runs, inspection reports, financial summaries, prior policies, and broker notes. The same fact can be represented differently across files; other details may be missing, stale, or hard to trace back to their source.

RiskVault is designed to help an underwriter answer:

1. What documents and information were received?
2. Which fields were extracted, and where is the evidence?
3. Where do values disagree across documents?
4. What information appears to be missing or potentially stale?
5. What should a human reviewer inspect next?

The product focuses on data quality and explainability. It does not make underwriting decisions.

## Problem Statement

A submission might contain:

```text
Commercial Application.pdf
Building value: $4,500,000

Property Schedule.xlsx
Building value: $5,100,000

Inspection Report.pdf
Fire protection system requires improvement

Broker Notes.docx
Fire protection upgraded in 2025
```

A reviewer must find the differences, understand which locations and periods the values describe, open the original evidence, and decide whether follow-up is needed. RiskVault’s intended role is to organize that review—not decide which source is correct.

## Product Principles

- **Human decision remains final.** RiskVault does not accept or reject policies.
- **Evidence over black boxes.** Important extracted values and findings should point to their source.
- **Data quality is not risk scoring.** Submission Quality describes the completeness and consistency of submitted information, not insurability.
- **Deterministic checks where practical.** Numeric comparisons and missing-field checks should use rules rather than depend entirely on an LLM.
- **Synthetic demo data.** The included demonstration uses fictional company and submission data.
- **Be clear about what is implemented.** Planned integrations are identified as planned.

## Current Implementation Status

### Implemented

- Next.js and TypeScript frontend with a responsive dark enterprise interface.
- Landing page, workspace shell, overview, submissions, intake, submission review, analytics, and settings screens.
- Search and status filtering for the synthetic submissions list.
- Deterministic ABC Manufacturing demo with 7 documents, 126 generated field records, 6 conflicts, and 4 missing-information items.
- Simulated processing sequence for the demo, with a skip action.
- Conflict comparison, evidence drawer, synthetic spreadsheet/document previews, extracted-field filtering, and local “mark requested” interaction.
- FastAPI service with typed Pydantic response models and in-memory development data.
- Health, demo, submission, document upload validation, processing-job, fields, conflicts, missing-information, and evidence endpoints.
- Safe text extraction adapters for PDF, DOCX, XLSX, and TXT in `backend/app/document_processing/extract.py`.
- Replaceable structured-extraction provider interface.

### Verified in this workspace

- TypeScript check: `npx tsc --noEmit` passes.
- FastAPI starts under Uvicorn.
- `GET /api/health` returns `ok`.
- `POST /api/demo/load` returns 126 fields, 6 conflicts, and 4 missing items.

### Not yet implemented

- The production Next.js build could not be verified in this Windows environment because the installed Next.js SWC native compiler failed to load.
- The frontend’s file intake is a local UI flow; it does not yet send selected files through the FastAPI upload endpoint.
- The backend upload route validates and indexes files in memory, but does not persist file contents or run the extraction adapters as a processing job.
- Supabase database, Supabase Storage, authentication, durable job queue, real LLM provider, OCR, and Guidewire integration are not connected.
- The demo simulation uses its deterministic synthetic result; it does not analyze uploaded document contents.

These boundaries are stated so the demo is not mistaken for a production underwriting workflow.

## Core Workflow

The intended product workflow is:

```text
Create submission → receive documents → classify and extract
       → normalize fields → compare sources → identify gaps
       → assemble evidence → underwriter reviews findings
```

The current interactive demo walkthrough is:

```text
Landing page → Explore demo → processing sequence
       → ABC Manufacturing submission → conflicts/evidence review
```

## Architecture

The repository keeps the browser application and Python API logically separated:

```text
Browser
  └── Next.js + TypeScript
      ├── src/app/       pages and visual system
      ├── src/data/      deterministic demo fixtures
      └── src/lib/api.ts API client boundary

FastAPI
  └── backend/app/
      ├── main.py                    endpoints, models, demo data, rules
      ├── ai/provider.py             replaceable extraction interface
      └── document_processing/       format-specific text extraction
```

The FastAPI foundation is currently in-memory. A future persistence layer can replace the in-memory store without coupling database concerns to the UI.

## Technology Stack

| Area | Technology | Purpose |
|---|---|---|
| Frontend | Next.js, React, TypeScript | Application shell, routing, interactive views |
| Styling | Tailwind CSS configuration and project CSS | Layout and design system |
| UI | Lucide React | Interface icons |
| Motion | Framer Motion | Drawer and interface transitions |
| Charts | Recharts | Submission quality and analytics charts |
| Backend | FastAPI, Uvicorn | REST API foundation |
| Validation | Pydantic | Typed request and response models |
| Documents | PyMuPDF, python-docx, openpyxl, pdfplumber | Parsing dependencies and extraction adapters |
| Data layer | In-memory development store | Demo and API foundation; not durable |

## Frontend

The frontend includes:

- **Landing page:** product positioning, workflow overview, and demo entry.
- **Overview:** portfolio metrics, recent submissions, attention items, and quality trend.
- **Submissions:** searchable, status-filterable synthetic list.
- **New submission:** drag-and-drop/file-picker interface, accepted file labels, and demo entry.
- **Submission intelligence:** risk overview, fields, conflicts, missing information, evidence, documents, and activity timeline.
- **Evidence drawer:** source locations, evidence snippets, confidence labels, and synthetic previews.
- **Analytics:** completeness and conflict-category visualizations.
- **Settings:** illustrative demo configuration; no provider secrets are exposed.

The interface responds to smaller viewports and respects `prefers-reduced-motion`. Some visible portfolio values are presentation fixtures and should not be interpreted as operational metrics.

## Backend API

The service is defined in `backend/app/main.py`. It currently provides:

- Typed submission, document, field, conflict, missing-information, and evidence models.
- A deterministic demo record.
- File name, extension, size, and empty-file validation at the upload endpoint.
- An in-memory processing-job placeholder.
- A deterministic cross-document comparison helper.

The processing endpoint currently creates a queued job record only. It does not execute extraction or update job progress. Uploaded files are read for validation and then discarded; they are not stored.

### Document extraction adapters

`backend/app/document_processing/extract.py` has format-specific text extraction for PDF, DOCX, XLSX, and TXT. The adapters are not yet called by an end-to-end processing worker. OCR for image-only files is not implemented.

### AI provider boundary

`backend/app/ai/provider.py` defines an asynchronous provider interface and a no-key demo provider. There is no live model integration. Any future provider should return schema-constrained data, preserve provenance, and use `null` when source evidence does not support a value.

## Demo Scenario

The demo uses the fictional insured **ABC Manufacturing Ltd.**, categorized as Industrial Manufacturing, with locations in Chennai, Pune, and Bengaluru.

Documents represented in the demo:

1. Commercial Application.pdf
2. Property Schedule.xlsx
3. Loss Runs.pdf
4. Inspection Report.pdf
5. Broker Notes.docx
6. Previous Policy.pdf
7. Financial Summary.xlsx

Examples of seeded discrepancies include a $4.5M versus $5.1M building value, differing fire-protection statements, different revenue totals, a construction-year mismatch, a repeated address, and a claim-count difference. Missing items include construction type, updated inspection information, fire-protection documentation, and occupancy details.

The dataset is deterministic and fictional. The displayed 82% Submission Quality is an illustrative data-quality score, not an insurance risk score.

## Data Quality and Validation

The intended quality dimensions are:

- **Completeness:** presence of requested fields or documents.
- **Consistency:** agreement of comparable values across sources.
- **Freshness:** whether information may be dated and worth reviewing.
- **Evidence coverage:** whether extracted values have traceable source references.
- **Extraction confidence:** how strongly source evidence supports an extraction; not insurance risk.

The current API helper compares exact normalized values grouped by field name. It is a starter rule, not a complete reconciliation engine. Production comparison needs field-specific normalization, units, location/entity matching, date context, and reviewer feedback.

## Evidence and Explainability

An evidence reference is intended to include:

```text
Field: Building value
Value: $5,100,000
Source: Property Schedule.xlsx
Location: Location 1 · Cell G14
Confidence: 95% extraction confidence
```

Conflict findings display both sources. RiskVault intentionally does not choose which source is correct. Confidence is about extraction support, not the quality or insurability of the business.

## Project Structure

```text
riskvault-project/
├── backend/
│   ├── requirements.txt
│   └── app/
│       ├── main.py
│       ├── ai/provider.py
│       └── document_processing/extract.py
├── src/
│   ├── app/
│   │   ├── page.tsx
│   │   ├── layout.tsx
│   │   └── globals.css
│   ├── data/demo.ts
│   └── lib/api.ts
├── .env.example
├── package.json
├── package-lock.json
└── README.md
```

Generated directories such as `node_modules`, `.next`, `.venv`, and `__pycache__` are environment or build artifacts and are excluded from source control.

## Installation

### Prerequisites

- Node.js 20 or later
- npm
- Python 3.11 or later

### Frontend dependencies

From the project root:

```powershell
npm install
```

### Backend dependencies

From the project root:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

If PowerShell blocks the `npm.ps1` shim, use `npm.cmd` in place of `npm`.

## Running the Application

Open two terminals from the project root.

Terminal 1 — frontend:

```powershell
npm run dev
```

Open `http://localhost:3000` in a browser.

Terminal 2 — backend:

```powershell
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --port 8000
```

The API health endpoint is `http://127.0.0.1:8000/api/health`; interactive API documentation is at `http://127.0.0.1:8000/docs`.

The landing page and deterministic demo do not require the backend or any AI credentials. When the API is available, the frontend API client can call the demo endpoint; current demo presentation remains driven by local deterministic fixtures.

## API Reference

| Method | Endpoint | Current behavior |
|---|---|---|
| `GET` | `/api/health` | Service health |
| `POST` | `/api/demo/load` | Deterministic synthetic submission |
| `POST` | `/api/submissions` | Create in-memory draft submission |
| `GET` | `/api/submissions` | List in-memory submissions |
| `GET` | `/api/submissions/{id}` | Get a submission |
| `POST` | `/api/submissions/{id}/documents` | Validate and index multipart files in memory |
| `POST` | `/api/submissions/{id}/process` | Create queued placeholder job |
| `GET` | `/api/submissions/{id}/processing-status` | Return placeholder processing state |
| `GET` | `/api/submissions/{id}/fields` | Return extracted field records |
| `GET` | `/api/submissions/{id}/conflicts` | Return conflict records |
| `GET` | `/api/submissions/{id}/missing-information` | Return missing-information records |
| `GET` | `/api/submissions/{id}/evidence` | Return field evidence references |

All records are in memory and reset when the service restarts. Route availability can be inspected in FastAPI Swagger at `/docs`.

## Environment Configuration

Copy `.env.example` to `.env.local` for the frontend if you need to override the API URL. The default API URL is `http://localhost:8000`.

Backend CORS configuration uses `FRONTEND_ORIGINS`, defaulting to `http://localhost:3000`.

No AI provider key is required or used by the current demo. If a live provider is added, store its key only in the backend environment. Never use a `NEXT_PUBLIC_*` variable for secrets.

## Security Notes

- Upload endpoint uses an allowlist of supported file extensions and enforces a 25 MB limit.
- File names are reduced to their basename before being included in API records.
- Uploaded content is not executed.
- The current in-memory demo API is not an authenticated production service.
- Do not use real insurance or personal information with this development build.
- Durable storage, malware scanning, retention controls, access control, audit logging, and production secrets management are future work.

## Limitations

- The UI demo is not connected to a durable database or Supabase.
- The upload UI does not yet send file contents to the backend.
- The API upload route discards content after validation.
- The processing endpoint queues a placeholder and does not run the extraction adapters.
- No live AI, OCR, classification model, or semantic contradiction service is configured.
- There is no user authentication, review audit trail, or persistent “mark requested” state.
- No production Guidewire integration is present.
- The optimized Next.js build was not verified here because the host rejected the Next.js Windows SWC binary as an invalid Win32 application. TypeScript checking passed.

## Roadmap

### Phase 1 — Connect the vertical slice

- Wire frontend document selection to submission creation and backend upload.
- Persist documents and submission records.
- Run the document parsing adapters in a real processing job.
- Return actual extracted fields and source locations to the UI.

### Phase 2 — Quality and evidence

- Add canonical field schemas and normalization by units, currencies, dates, and locations.
- Improve deterministic duplicate and conflict detection.
- Add stale-information rules and robust evidence previews.
- Add API and document-processing integration checks.

### Phase 3 — AI and workflow

- Implement structured-output provider adapters with server-side credentials.
- Add semantic contradiction review with human confirmation.
- Persist review status, notes, and audit events.
- Add OCR for supported scanned documents.

### Phase 4 — Enterprise integrations

- Add Supabase persistence/storage and authentication.
- Add role-based access and retention controls.
- Define an integration adapter for an insurer system such as Guidewire, subject to authorized API access.
- Evaluate extraction quality and conflict precision/recall against labeled synthetic data.

## Demo Walkthrough

1. Open the landing page and choose **Explore demo**.
2. Watch the short synthetic processing sequence or skip it.
3. Review ABC Manufacturing’s submission overview and quality indicators.
4. Open **Conflicts** and compare the application and property schedule values.
5. Open source evidence to see the referenced sheet/cell or document location.
6. Review missing information and use **Mark requested** to change its local demo state.
7. Explore extracted fields, document previews, analytics, and settings.

The demo is synthetic and makes no underwriting recommendation. Its purpose is to show how RiskVault can help organize a human review.

## License

No license has been selected. Add the license required by the competition, institution, or project team before redistribution.
