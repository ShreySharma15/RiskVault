Implement RiskVault V1 in this existing repository. **Read `SCHEMA.md` first; it is the authoritative 30-field schema, data model, normalization, reconciliation and evaluation contract.** Read `data/golden/` and `data/synthetic/submissions/`. Do not ask me to restate these specs.

TOKEN-EFFICIENT WORKFLOW:
- Inspect repository once (tree, package manifests, existing API/extraction/UI); avoid dumping large files. Use targeted searches and diffs.
- First give a compact audit (existing/reusable/missing) and 5–8-step plan; then implement without waiting for approval unless blocked.
- Minimize narration and repeated explanations. Work in coherent stages; report only changed files, tests, failures, next steps. Never truncate implementation for brevity.

GOAL: Replace simulated RiskVault results with real processing of the four commercial-property documents: Application PDF, SOV XLSX, Loss Runs PDF, Inspection PDF. Preserve existing Next.js/React/TypeScript/Tailwind UI, FastAPI/Pydantic backend, existing working routes and visual design. Reuse extraction adapters (PyMuPDF/pdfplumber/openpyxl); python-docx may remain for legacy support but is not required for V1. No LLM, paid API, fabricated extraction or OCR claims.

BACKEND:
1. Accept and validate four categorized uploads; create submission; safely store documents and metadata; provide processing status and errors.
2. Extract actual PDF text/tables and XLSX sheet/cell values with truthful source provenance; handle missing/unreadable/ambiguous data.
3. Map to `SCHEMA.md` canonical fields, preserve raw observations, normalize typed values, and match insured/property/building/claim identities conservatively.
4. Implement deterministic rules from `SCHEMA.md` for conflicts, missing fields, duplicates, date/context checks, conditional TIV/claims arithmetic; avoid false conflicts across different buildings, periods, valuation bases or currencies.
5. Return real extracted records, findings, evidence and review history; implement reviewer confirm/dismiss/correct/resolve/request-information actions without overwriting originals.
6. Persist submissions, observations, findings, evidence and reviews using a lightweight local solution (SQLite acceptable); use safe file paths and upload limits; no unnecessary services. Design clear API schemas and endpoints, retaining compatible routes where possible.

FRONTEND:
- Wire New Submission, processing status, Submissions, Overview, Extracted Data, Conflicts, Missing Information, Evidence, Documents, Timeline and reviewer actions to actual backend responses.
- Source preview/jump-to-page or sheet/cell where feasible; otherwise provide truthful source locator and download.
- Derive counts/completeness only from real data and explicitly defined denominators. Hide or label synthetic analytics, confidence scores and demo metrics. Preserve layout and responsive styling.

VALIDATION:
- Treat `data/golden/expected_findings.*` as **test-only**. Never read gold labels to generate production findings. First audit golden references against actual documents; report discrepancies, do not alter gold to pass tests.
- Add unit/integration tests for parser, schema, normalization, matching, reconciliation, API, review and evidence.
- Run real upload→extract→normalize→reconcile→review using RV-001/002/003; compare findings to gold with documented matching policy, precision/recall/F1, FP/FN and evidence validity. Mark unsupported metrics N/A, never invent results.
- Provide working local setup/run commands, environment example, updated README and concise final report with exact verified results and remaining limitations.

DEFINITION OF DONE: Four documents can be uploaded and processed; findings arise from file contents (not fixtures); source locations are genuine; user can review them; tests run; UI shows real state. If blocked, state precise blocker and leave a tested partial implementation rather than pretending completion.

Start by inspecting the repository and `SCHEMA.md`, then execute the plan.