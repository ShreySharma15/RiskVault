# RiskVault V1

Commercial-property document processing with a Next.js interface, FastAPI, and SQLite. Uploads produce source observations, normalized values, rule findings, evidence, and persistent review history. `SCHEMA.md` is the authoritative business contract.

## Local setup (Windows PowerShell)

Requires Python 3.11+, Node.js 20+, and npm. From this repository root:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
npm.cmd ci
Copy-Item .env.example .env.local
```

Start the API in one terminal:

```powershell
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --env-file .env.local --host 127.0.0.1 --port 8000 --reload
```

Start the frontend in another:

```powershell
npm.cmd run dev
```

Open **http://localhost:3000**. API documentation and typed response schemas are at **http://localhost:8000/docs**. For a production frontend build, use `npm.cmd run build`, then `npm.cmd run start`. Run one API worker; processing jobs run in that process.

The runtime Python dependency set is `backend/requirements.txt`; `requirements-dev.txt` adds pytest and httpx. No provider account or API key is needed. Next.js reads `.env.local`; the API reads it through `--env-file`. Restart services after changing configuration.

## Process and review

Choose **New submission**, then select one Application PDF, SOV XLSX, Loss Runs PDF, and Inspection PDF. The optional intake label is replaced with the application insured name after extraction. The UI polls real job state and displays document errors. Each file is limited to 25 MB; PDFs to 250 pages; SOVs to 10,000 data rows/100 columns and 100 MB expanded ZIP content.

Use the files under `RiskVault_Synthetic_Dataset/data/synthetic/submissions/RV-001`, `RV-002`, or `RV-003` to exercise the supplied cases. Upload only the four source documents from one folder. Leave the golden files in the test dataset.

Open observations or finding sources to inspect real PDF pages/bounds or XLSX sheet/cell locators. PDF previews use the original file. XLSX sources download for opening in a spreadsheet application. Review actions record a reviewer name, timestamp, action, note, and optional typed correction. Corrections remain separate from original observations. **Request information** records a local follow-up; it does not send a message.

Submissions, source metadata, observations, findings, evidence and review actions persist in `backend/storage/riskvault.sqlite3`; original files have generated disk filenames in the same directory. Set `RISKVAULT_DATA_DIR` to choose another local directory. Processed packages are immutable; create a new submission for replacement documents. Interrupted jobs are marked failed at API startup and can be retried. Partial extractions retain readable evidence and document errors; completeness describes assessed source slots only.

## Verification

```powershell
.venv\Scripts\python.exe -m pytest backend/tests -q
.venv\Scripts\python.exe -m backend.tests.evaluate
npm.cmd run typecheck
npm.cmd run build
```

With both services running at the default URLs and Google Chrome installed:

```powershell
npm.cmd run test:e2e
```

Browser tests create actual synthetic submissions and review actions in the local workspace. They cover uploads, processing, evidence, review, workbook download, reopening records, and mobile intake. `E2E_FRONTEND_URL` can select a different frontend address. Playwright uses installed Chrome, so no browser download is needed.

The test-only evaluator first audits all 12 manifest hashes and all 11 golden source references, checks CSV/JSON agreement, then uploads through FastAPI, validates every observation citation, compares findings, and records review actions without modifying observations. It writes `reports/evaluation.json`. See `reports/verification.md` for results and matching policy.

## Implementation boundaries

- PDF extraction supports the supplied labeled tables and explicit label:value text layouts. It is not a general ACORD form parser. Image-only/password-protected PDFs and unsupported layouts produce visible errors; V1 has no OCR.
- SOV business observations come from `Locations`; supported `Read Me` definition/currency/period cells supply technical context only. Formula cells remain unreadable rather than receiving invented or stale calculated values.
- Matching requires normalized address and building ID. Document-local IDs alone do not link differing addresses. Explicit insured mismatches isolate property comparisons. Unknown matches remain reviewable.
- Attached schedules use the submission's proposed policy context unless a different period is printed. Money comparisons require known equal currency and valuation basis. No currency conversion occurs. Inspection differences may reflect changed conditions; the configured stale boundary is 365 days before policy start.
- Sprinkler **Yes** means present with unspecified coverage; it is not normalized to full coverage. Missing, unreadable, unknown and N/A remain distinct. Completeness counts normalized required source/record/field slots, groups duplicate rows, and excludes N/A; it is not a risk score.
- Arithmetic runs only for an explicit supported definition: `building + contents + business income` for TIV or `paid + reserve` for incurred. Neither formula is printed in the supplied dataset, so those checks are skipped there.
- Loss-run carrier/policy identifiers are absent in these fixtures. Declaration review uses matching insured, explicit application lookback and report period. Claim-number deduplication stays within a source unless carrier/policy context is available.
- This is a local review tool: no authentication, verified reviewer identity, encryption at rest, OCR, external worker, confidence model, or underwriting decision engine. Three simplified submissions do not establish accuracy on arbitrary documents. Full field extraction accuracy is N/A because field-value gold is not provided.

Core code: `backend/app/schema.py`, `document_processing/extract.py`, `reconcile.py`, `store.py`, `main.py`, `src/lib/api.ts`, and `src/app/page.tsx`. Original UI styling and the landing illustration are retained; simulated operational records, scores, previews and analytics were removed. The former demo-load route returns HTTP 410; existing submission/field/conflict/missing/evidence route paths remain, with canonical V1 payloads.
