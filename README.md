![RiskVault original project banner](docs/assets/banner.svg)

# RiskVault

A local document-review workbench that turns commercial-property source files into evidence-linked observations, deterministic findings and reviewable verification plans.

![Python](docs/assets/badges/python.svg) ![FastAPI](docs/assets/badges/fastapi.svg) ![Next.js](docs/assets/badges/nextjs.svg) ![SQLite](docs/assets/badges/sqlite.svg)

![RiskVault synthetic resolution plan and what-if simulator](reports/v2-browser/v2-plan-simulation.png)

*Existing synthetic browser evidence; no real insured data. This is a local workbench with no authentication or encryption at rest.*

## Why the implementation matters

- Evidence locators connect PDF page bounds and workbook cells to normalized observations.
- Deterministic reconciliation keeps source facts separate from reviewer corrections and unknown values.
- Verification planning selects evidence-acquisition actions under explicit eligibility and dependency rules.
- What-if overlays reuse reconciliation without modifying source observations or saved findings.

![RiskVault source-based architecture](docs/assets/architecture.svg)

*Diagram reflects the current source, not proposed production infrastructure.*

## Detailed engineering guide

Commercial-property document processing with a Next.js interface, FastAPI, and SQLite. Uploads produce source observations, normalized values, rule findings, evidence, and persistent review history. `SCHEMA.md` is the authoritative business contract.

V2 adds verification planning and hypothetical correction previews. `V2_SPEC.md` governs this additive extension; the 30-field schema and V1 workflow remain intact.

## V2 verification planning and what-if previews

Open a processed submission's **Resolution Plan** tab. Select unresolved findings and enter a local reviewer label. Generate and reopen a plan to inspect recommended actions, candidate alternatives, eligibility reasons, linked evidence, dependencies, uncovered findings, and the audit history. Effort is **estimated active reviewer-minutes**, using illustrative assumptions rather than observed times, vendor prices, waiting times or SLAs. Coverage means an opportunity to acquire verification evidence; it does not resolve a finding.

The versioned defaults live in `backend/app/v2/action_catalog.json`. Set `RISKVAULT_ACTION_CATALOG` to another compatible versioned local file to configure estimates or prerequisite templates. Dependencies require compatible verified scope. Per-action effort overrides require a reason and actor and are recorded with old/new effort. Exact branch-and-bound is used for up to 20 admissible actions and 30 targets; larger problems use deterministic greedy cost per newly covered finding, with no optimality guarantee. Ties use effort, action count, then stable action IDs. Unknown or insufficient context remains uncovered; manual triage is excluded unless explicitly enabled and is displayed separately from evidence coverage.

Actions move through proposed → accepted → requested → completed, with cancellation available before completion. Requested records local intent only. Completing an action never changes actual findings. Cancelling a selected action, changing source/review state, or changing the catalog makes the plan stale; regenerate before acting further. Staleness is checked and persisted when plans are reopened, listed or acted on. The additive SQLite migration creates plan/event tables without replacing V1 snapshots or history.

The **What-if correction simulator** accepts one or more source-observation overlays. Choose a canonical field and source slot, enter a proposed value and rationale, optionally add more slots, then simulate. The same V1 reconciliation engine runs against isolated effective-value copies. The panel compares before/after findings by stable semantic identity, distinguishes original/reviewed/hypothetical values, and supports discard. It never writes source documents, observations, stored findings, reviewer actions or plans. Explicit references are required to hypothetically replace existing reviewer corrections. Real corrections require the separate existing reviewer workflow and its Save review action. Unit/currency conversion and silent basis/period changes are rejected; unsupported or ambiguous V1 corrections are not accepted.

V2 endpoints retain the `/api` convention: submission catalog, plan generation/listing, simulation, plan reopen, and action events are documented at `/docs`. API request/response models are in `backend/app/v2/models.py`.

Run the additional checks:

```powershell
.venv\Scripts\python.exe -m pytest backend/tests -q --junitxml=reports/v2-backend-tests.xml
.venv\Scripts\python.exe -m backend.tests.evaluate_v1_regression
.venv\Scripts\python.exe -m backend.tests.verify_frontend_v2
.venv\Scripts\python.exe -m backend.tests.evaluate_v2
npm.cmd run test:e2e
```

`verify_frontend_v2` performs the typecheck and an isolated `.next-v2-test` production build targeting an API at port 8100; it saves actual command exits/logs. Normal development keeps `.next` and the default 3000/8000 ports. The verification run used an isolated production frontend/API on 3100/8100 and a separate SQLite directory; `E2E_FRONTEND_URL`, `E2E_API_URL`, `E2E_REPORT_PATH`, and `E2E_ARTIFACT_DIR` select these test locations. Default browser testing works against the ordinary local services. V1 baseline reports are preserved; the new V1 regression report is `reports/v1_regression_v2.json`.

Independent definitions in `data/v2/scenarios.json` drive generated controlled PDF/XLSX observations plus solver graphs. This is a planning/simulation benchmark, not an extraction-accuracy benchmark. `reports/v2_evaluation.json` contains scenarios, expected/actual coverage edges, rationale, B0/B1/V2 comparisons, exclusions, exact-oracle gaps, semantic simulation checks and test receipts. See `reports/v2_verification.md` for the measured results and limitations.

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

Use the files under `RiskVault_Synthetic_Dataset/data/synthetic/submissions/RV-001`, `RV-002`, or `RV-003` to exercise the golden test cases. Upload only the four source documents from one folder. Leave the golden files in the test dataset. The additional RV-004 and RV-005 folders are exploratory source packages and are not part of the three-case golden evaluation. Their layouts and expected findings are not covered by the automated regression results.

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


## Attribution and verification

Application source, dependencies, existing assets and licensing are preserved. No new build, model training, dependency installation or provider/database test is claimed by this documentation refresh. [Technology icon notices](docs/assets/badges/THIRD_PARTY_NOTICES.md). No project software licence was added.
