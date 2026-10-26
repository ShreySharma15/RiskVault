# RiskVault V1 verification

The verified story is: categorized browser uploads → FastAPI storage → actual PDF/XLSX extraction → normalization and matching → reconciliation → persistent findings/evidence → reviewer action → reopening the saved record.

## Dataset audit and evaluation

Inputs are the supplied `RiskVault_Synthetic_Dataset/data/` files. No gold labels were modified. All 12 manifest SHA-256 values match. All 11 expected source references are supported by actual file values/labels/cells. CSV and JSON findings agree.

RV-003 has blank year-built values in both E2 and E3; gold identifies E2 and represents this as one missing finding. The implementation retains both observations, groups missingness by document/property/field, and reports the duplicate property row separately. Sprinkler Yes establishes presence, not full coverage. The fixtures do not print a TIV or incurred formula.

| Input | Observations | Properties | Claim records | Gold findings | Actual findings | TP | FP | FN | Valid evidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| RV-001 | 59 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 59/59 |
| RV-002 | 59 | 1 | 1 | 4 | 4 | 4 | 0 | 0 | 59/59 |
| RV-003 | 68 | 1 | 0 | 2 | 2 | 2 | 0 | 0 | 68/68 |
| Total | 186 | 3 | 2 | 6 | 6 | 6 | 0 | 0 | 186/186 |

Micro precision = 6/(6+0) = **1.0**, recall = 6/(6+0) = **1.0**, F1 = **1.0**. Per-case precision/recall for the control with no positives is N/A. This is a three-case smoke benchmark, not a population accuracy estimate.

Matching is one-to-one, requiring exact finding type and canonical field plus every expected source filename and value, XLSX sheet/cell, or PDF label hint. Additional source observations are allowed. Additional unmatched findings count as false positives pending manual assessment. FP and FN lists are empty. PDF evidence validation checks file hash, actual page, label and raw value inside the extracted bounding box; XLSX evidence checks hash and the actual cell value. Absent labels use the real template-page reference and are explicitly marked as such.

Field exact and normalized extraction accuracy are **N/A**: no complete field-value reference set was supplied. Evidence validity is **186/186**, a provenance check rather than an extraction-accuracy claim. Confidence scores and OCR metrics are N/A. TIV and claim arithmetic checks executed against the supplied files: **0**, because printed definitions are absent. Separate regression cases verify explicit-definition arithmetic and currency guards.

Source completeness: RV-001 58/58 = 100%; RV-002 58/58 = 100%; RV-003 50/51 = 98.0%. Denominators are recognized required source/record/field slots; the optional inspection insured-name observation is excluded, identical duplicate rows share a slot, and N/A is excluded. Source completeness does not measure consistency or insurability.

## Checks

- Backend unit/integration suite: **42 tests passed**, covering schema, aliases, numeric/date normalization, actual uploads, source citations/downloads, persistence, reviewer actions and invalid corrections, category mismatch, atomic upload rollback, size limits, image-only/corrupt PDFs, formula cells, insured/policy context, conditional requiredness, duplicate claims, stale observations, currencies, periods, buildings and arithmetic definitions.
- Browser suite: RV-001/002/003 each upload all four documents, wait for actual ready state, inspect source evidence, download the original workbook, and reopen the persisted submission after reload. RV-002/003 also persist and reopen a reviewer confirmation. A fourth case checks mobile intake without horizontal overflow. Runtime page errors and API failures are checked.
- TypeScript typecheck and Next.js production build pass. Browser tests run against that production frontend and the real local API. The app retains the existing dark layout and responsive styling.
- Initial browser control-case assertion timed out at five seconds during cold start; a 15-second assertion wait allowed processing to complete. The complete four-test suite then passed. Build invocation uses `npm.cmd` because this host blocks `npm.ps1`. Backend tests emit third-party PyMuPDF/Starlette deprecation warnings without test failures.

Generated machine-readable reports: `evaluation.json` and `browser-tests.json`. Screenshots: `browser-RV-001.png`, `browser-RV-002.png`, `browser-RV-003.png`, `browser-mobile.png`.

## Remaining limitations

PDF parsing targets labeled text/table layouts; no OCR, general ACORD mapping, handwritten interpretation, or workbook formula evaluation is provided. Unknown layouts or unreadable sources require manual follow-up. Source periods, currency, valuation basis, carrier/policy context and arithmetic definitions must support the comparison; inferred attached-schedule policy context is disclosed in findings. The supplied loss reports lack carrier/policy IDs, so loss-declaration findings require package-context review and duplicate claim numbers are not assumed global identities.

SQLite and files are local. Background jobs are in-process and require one API worker; interrupted jobs become failed/retryable on restart. There is no login, verified actor identity, encryption at rest, external job queue or multi-user deployment hardening. Request-information actions record local review events and send no messages. Reviewer corrections remain overlays in history, preserving source observations. A larger, independent field-level benchmark is needed before making broader accuracy claims.
