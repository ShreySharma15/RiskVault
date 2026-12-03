# RiskVault V2 verification

V2 extends the existing V1 pipeline with evidence-eligible verification planning, an append-only plan/action ledger, and isolated hypothetical overlays passed through the same V1 reconciliation engine. Original observations, actual findings, review decisions and source files are preserved.

## Verified results

- Backend: 74 tests, 0 failures, 0 errors; 42 preserved V1 tests.
- Browser: 6 passed, 0 failed, 0 flaky. Includes the four original V1 flows and two V2 desktop/mobile flows.
- Independent V2 evaluation: 31/31 scenarios passed; 0 eligibility violations.
- Infeasibility: 4/4 correctly flagged; simulation semantic diff/rejection, idempotence and source-isolation checks: 7/7.
- Maximum exact-case gap against an independent brute-force oracle: 0.0 reviewer-minutes. The large-instance fallback is explicitly heuristic.
- On 21 like-for-like feasible, non-empty target sets, B1 estimated 357 reviewer-minutes and V2 estimated 241: 32.49% relative reduction. 10 empty/infeasible cases are excluded. Manual triage is compared only where explicitly enabled for both methods.
- These efforts are illustrative catalog assumptions, not empirical task durations, waiting times, financial savings or population accuracy.

- Frontend typecheck: actual command exit 0; log `reports\v2-frontend-typecheck.log`.
- Frontend production_build: actual command exit 0; log `reports\v2-frontend-production_build.log`.

V1 regression: findings 0/4/2; TP 6, FP 0, FN 0, precision/recall/F1 1.0/1.0/1.0; evidence 186/186. All 12 manifest hashes and 11 gold source references audit without discrepancies. No V1 gold or baseline report was replaced. Full field extraction accuracy remains N/A because complete field-value gold is unavailable.

## Scenario results

| Scenario | Targets | B1 minutes | V2 minutes | Opportunity coverage | Actions | Solver | Outcome |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| V2-01 | 0 | 0 | 0 | N/A | 0 | exact | feasible |
| V2-02 | 1 | 7 | 7 | 100.0 | 1 | exact | feasible |
| V2-03 | 2 | 14 | 8 | 100.0 | 1 | exact | feasible |
| V2-04 | 3 | 21 | 8 | 100.0 | 1 | exact | feasible |
| V2-05 | 3 | 29 | 15 | 100.0 | 1 | exact | feasible |
| V2-06 | 2 | 14 | 14 | 100.0 | 2 | exact | feasible |
| V2-07 | 4 | 28 | 16 | 100.0 | 2 | exact | feasible |
| V2-08 | 1 | 15 | 15 | 100.0 | 1 | exact | feasible |
| V2-09 | 0 | 0 | 0 | N/A | 0 | exact | feasible |
| V2-10 | 0 | 0 | 0 | N/A | 0 | exact | feasible |
| V2-11 | 0 | 0 | 0 | N/A | 0 | exact | feasible |
| V2-12 | 0 | 0 | 0 | N/A | 0 | exact | feasible |
| V2-13 | 2 | 16 | 8 | 100.0 | 1 | exact | feasible |
| V2-14 | 1 | 0 | 0 | 0.0 | 0 | exact | infeasible |
| V2-15 | 1 | 0 | 0 | 0.0 | 0 | exact | infeasible |
| V2-16 | 1 | 12 | 12 | 100.0 | 1 | exact | feasible |
| V2-17 | 1 | 10 | 10 | 100.0 | 1 | exact | feasible |
| V2-18 | 1 | 0 | 0 | 0.0 | 0 | exact | infeasible |
| V2-19 | 1 | 1 | 1 | 100.0 | 1 | exact | feasible |
| V2-20 | 1 | 7 | 7 | 100.0 | 1 | exact | feasible |
| V2-21 | 1 | 7 | 7 | 100.0 | 1 | exact | feasible |
| V2-22 | 1 | 7 | 7 | 100.0 | 1 | exact | feasible |
| V2-23 | 1 | 7 | 7 | 100.0 | 1 | exact | feasible |
| V2-24 | 0 | 0 | 0 | N/A | 0 | exact | feasible |
| V2-25 | 2 | 14 | 8 | 100.0 | 1 | exact | feasible |
| V2-26 | 1 | 7 | 7 | 100.0 | 1 | exact | feasible |
| V2-27 | 14 | 98 | 56 | 100.0 | 7 | greedy | feasible |
| V2-28 | 4 | 28 | 16 | 100.0 | 2 | exact | feasible |
| V2-29 | 1 | 7 | 7 | 100.0 | 1 | exact | feasible |
| V2-30 | 2 | 8 | 5 | 100 | 2 | exact | feasible |
| V2-31 | 1 | 0 | 0 | 0 | 0 | exact | infeasible |

The JSON report records explicit expected/actual edges, per-edge rationale, evidence-policy context, B0 detection-only behavior, B1/V2 action counts, exclusions, semantic diffs and command receipts. V2-16 is manual-only triage and is not evidence-complete. V2-10 targets monetary comparison only; the separate valuation-basis difference may still require V1 review. Generated controlled files and two declared solver graphs form a planning/simulation benchmark, not an extraction benchmark.

## Implementation and changed files

- `backend/app/v2/`: versioned catalog, typed requests/responses, evidence eligibility, exact/greedy solver, semantic simulation, SQLite migration/ledger, and additive API routes. `backend/app/main.py` includes that router.
- `src/app/resolution-panel.tsx`, `src/app/v2.css`, `src/lib/api.ts`, `src/app/page.tsx`, `src/app/layout.tsx`: additive Resolution Plan/What-if UI in the existing dashboard, typed API wiring and source drill-down.
- `data/v2/scenarios.json`, `backend/tests/test_v2.py`, `v2_fixtures.py`, `evaluate_v2.py`, `evaluate_v1_regression.py`, `verify_frontend_v2.py`: independent cases, unit/integration tests, preserved-baseline evaluation and actual frontend command receipts.
- `tests/e2e/v2.spec.ts`, the original browser flow artifact-path options, `playwright.config.ts`, `next.config.mjs`, `tsconfig.json`, `.gitignore`: browser coverage and isolated test build/storage support.
- `README.md`, `.env.example`, and the new `reports/v2*`/`v1_regression_v2.json` artifacts: setup, assumptions, results and limitations. User-provided specification files are inputs.

## Reproduction

```powershell
.venv\Scripts\python.exe -m pytest backend/tests -q --junitxml=reports/v2-backend-tests.xml
.venv\Scripts\python.exe -m backend.tests.evaluate_v1_regression
.venv\Scripts\python.exe -m backend.tests.verify_frontend_v2
$env:E2E_FRONTEND_URL="http://localhost:3100"
$env:E2E_API_URL="http://localhost:8100"
$env:E2E_REPORT_PATH="reports/v2-browser-tests.json"
$env:E2E_ARTIFACT_DIR="reports/v2-browser"
npm.cmd run test:e2e
.venv\Scripts\python.exe -m backend.tests.evaluate_v2
```

Browser verification uses running isolated services on 3100/8100, `.next-v2-test`, and `tmp/v2-browser-store`. Normal runtime defaults remain 3000/8000. See README for ordinary local startup. The frontend receipt includes exact Node/TypeScript/Next command arguments and exits.

## Failures encountered and limits

The first V2 browser run failed on a selector that also matched Next.js's route announcer and a mobile-hidden landing navigation button. Scoped/visible selectors fixed both; the final complete six-flow rerun passed. A captured rebuild inside the Windows sandbox failed with EPERM writing the build directory; it was retried outside the sandbox after stopping the temporary frontend. The final frontend receipt records the actual result. Backend tests emit dependency deprecation warnings.

Catalog effort is illustrative and mutable only through versioned config or audited overrides. Coverage is evidence acquisition opportunity; completed requests do not establish factual truth or resolve findings. Unknown identity/policy context remains uncovered or explicit manual-only triage. Cancelled actions and changed source/review/catalog state require regeneration; freshness is checked on plan access and action attempts.

Simulations support validated scalar overlays on explicitly referenced observations/reviewer corrections, without unit conversion or silent basis/period changes. Unknown/ambiguous corrections unsupported by V1 are rejected. Identity/date/basis edits may suppress a comparison through a V1 guard; that is not agreement. Preview runs are ephemeral; real corrections remain a separate reviewer action.

V1 limits remain: labeled text PDF/Locations XLSX support, no OCR or formula evaluation, local single-worker SQLite/files, unverified actor labels, no authentication/encryption-at-rest/production hardening, external messaging or policy decisions. The controlled cases and three V1 submissions cannot establish general extraction accuracy or empirical reviewer time savings.

Screenshots are in `reports/v2-browser/`, including desktop plan/simulation and mobile explicit-triage views. Machine receipts: `v2-backend-tests.xml`, `v2-browser-tests.json`, `v2-frontend-checks.json`, `v1_regression_v2.json`, `v2_evaluation.json`.
