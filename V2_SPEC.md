# RiskVault V2 — Evidence-Aware Resolution Planning and Counterfactual Simulation

Status: implementation specification. Existing V1 code, SCHEMA.md, golden labels, and verified behavior are authoritative; inspect actual repository before coding. V2 must be additive, deterministic, reversible, and audit-friendly.

## 1. Objective and scope

Extend the V1 workflow (upload -> PDF/XLSX extraction -> canonical observations -> matching -> reconciliation -> persistent evidence/findings -> human review) with:
1. An evidence-aware **Minimum-Effort Verification Planner** that recommends the lowest-cost admissible *verification actions* covering a selected set of unresolved findings.
2. A **Counterfactual Correction Simulator** that recomputes affected findings under hypothetical field-value overlays without changing source observations, persisted findings, golden labels, or actual reviewer decisions.
3. Explainable plan coverage, dependencies, alternatives, uncertainty, and provenance.
4. Independent V2 scenarios and reproducible comparisons with simpler baselines.

Do not claim actions automatically resolve findings. Coverage means an action can acquire the evidence needed to assess a finding. Actual resolution requires new evidence or reviewer-approved correction and reconciliation.

## 2. Minimum cost — precise definition

Primary objective: minimize estimated **active reviewer effort in minutes** to obtain sufficient verification evidence for all targeted, eligible findings. This is NOT money, elapsed waiting time, business risk, or a prediction of real task duration. Default efforts are configurable assumptions and must be labeled as estimates. No arbitrary unexplained points.

Suggested initial action catalog (override via versioned config; all values illustrative, not empirical):
- `confirm_application_field`: 3 reviewer-minutes. Eligible for low-complexity application declarations where applicant confirmation is an adequate verification method.
- `request_corrected_sov`: 8 reviewer-minutes. Eligible for SOV valuation, location, building, and schedule discrepancies when an updated schedule is appropriate.
- `request_updated_inspection`: 15 reviewer-minutes. Eligible for physical property/COPE discrepancies where current independent evidence is needed.
- `request_loss_run_clarification`: 10 reviewer-minutes. Eligible for loss-history periods, claim status, or carrier/policy-context clarification.
- `request_supporting_document`: 7 reviewer-minutes. Eligible only when the requested evidence type is explicitly specified and sufficient for the field.
- `manual_underwriter_review`: 12 reviewer-minutes. Fallback for unresolved ambiguity; coverage represents triage/review, not factual verification or automatic resolution. Exclude from evidence-complete plans unless a manual-review-only outcome is explicitly allowed and displayed separately.

Catalog costs represent the human effort of preparing/reviewing the action, NOT external vendor costs or elapsed response time. Allow per-action overrides with reason and actor in audit history. Do not invent observed times or insurer SLAs.

Optimization rules:
- Candidate action `a` has cost `c(a) >= 0`, eligible coverage set `C(a)`, rationale, evidence requirements, dependencies, and source links.
- Each target finding must be covered by at least one **admissible** verification action. Coverage must be derived from rule-specific evidence requirements, field scope, building/claim identity, source recency/context, and available document type; do NOT assign all findings to one generic request.
- Find minimum total `sum(c(a)*x(a))` subject to `sum(x(a) for a where f in C(a)) >= 1` for every target `f` and eligibility constraints. This is weighted set cover over verification opportunities, not a claim of guaranteed resolution.
- Prefer an exact deterministic branch-and-bound/bitmask solver for small instances (e.g., <= 20 actions, <= 30 findings), with deterministic greedy cost-per-newly-covered-finding fallback for larger instances. No extra optimization dependency required unless justified. Exact and heuristic status must be disclosed. Deterministic tie breaks: lower total cost, fewer actions, lexicographically sorted stable action IDs.
- Return infeasible/uncovered findings explicitly; NEVER claim a complete plan if coverage is insufficient. Treat blockers as blockers, not zero-cost actions.
- Do not combine actions across unrelated insureds, policies, properties, claims, periods, currencies, or valuation bases unless explicitly justified by verified linkage. A shared action can cover multiple findings only when one requested evidence package genuinely addresses them.
- Preserve action eligibility, candidate generation rationale, solver method, objective value, uncovered findings, assumptions, and config version in each persisted plan.
- Prioritize *hard constraints* (evidence sufficiency, scope, permission) before cost. Do not bury risk as an arbitrary penalty in a cost score. Optional materiality tier may affect ordering/presentation but must not make an insufficient action eligible.

## 3. Action generation and evidence policy

Use typed action templates and explicit mapping from finding types/canonical fields to required evidence. Generate candidates from existing finding metadata, observation sources, evidence references, and matching context. Require stable IDs and a machine-readable `coverage_reason` per (action, finding) edge.

Examples:
- Building value conflict: corrected/current SOV or verified valuation evidence, not an unsupported quick confirmation if valuation basis differs.
- Construction-type conflict: updated/verified inspection or documented construction evidence, not an automatic preference for newest document.
- Year-built discrepancy: official/credible property evidence or documented correction; same property identity required.
- Loss declaration conflict: loss-run clarification only when policy/carrier and lookback period context is adequate, otherwise mark context-limited and require human verification.
- Missing year-built in SOV: request corrected SOV field; identical duplicate rows share source slot but duplicate-row finding remains independent.
- Duplicate property: request de-duplicated schedule or review record identity; do not treat all duplicates as the same building.

Temporal and semantic guards from V1 remain: dates/periods, currency, valuation basis, definition of TIV/incurred, sprinkler presence vs full coverage, source uncertainty, missing/ambiguous/unparseable/N/A. No unsupported arithmetic or formula evaluation. Use only actual evidence; no invented page/cell, document contents, or confidence scores.

## 4. Plan model and persistence

Adapt to existing V1 SQLAlchemy/SQLite/Pydantic patterns after inspection. Suggested logical entities (actual naming may differ):
- `ResolutionPlan`: id, submission_id, finding_ids, status, solver_method, objective_effort_minutes, catalog_version, created_at, source_snapshot/version, assumptions, uncovered_findings, created_by_local_label (unverified identity).
- `VerificationAction`: id, plan_id, template_key, target_scope, estimated_effort_minutes, evidence_requirement, explanation, status (`proposed`, `accepted`, `requested`, `completed`, `cancelled`), linked source evidence.
- `ActionFindingCoverage`: action_id, finding_id, reason, eligibility_basis.
- `ResolutionPlanEvent`: immutable timestamped event with old/new state, local actor label, reason.
- `SimulationRun`: id, submission_id, base snapshot, overlay inputs, before/after finding IDs and semantic diff, timestamp, ephemeral or persisted preview flag; never overwrite actual findings.

Version/snapshot invalidation: if observations, matching, findings, or reviewer corrections change, mark existing plans stale; allow regeneration. Use migrations compatible with existing SQLite. Preserve V1 history and reopen behavior.

## 5. Counterfactual correction simulator

Accept a structured set of hypothetical overlays: submission/property/claim identity, canonical field, proposed normalized value, unit/currency/valuation basis/period where applicable, rationale, and explicit reference to the observation or reviewer overlay being hypothetically replaced. Validate type, scope, entity identity, and applicable comparability constraints. Reject ambiguous, invalid, unrelated, or unauthorized-in-app corrections according to existing V1 rules.

Simulation algorithm:
1. Load immutable source observations and current reconciliation snapshot.
2. Create an isolated in-memory or transactional temporary overlay; do not mutate source observations or stored findings.
3. Re-run the same V1 reconciliation engine against the hypothetical effective values, using existing rule definitions and provenance; do not create a second, inconsistent rule engine.
4. Return before/after findings, `resolved_in_simulation`, `unchanged`, `newly_introduced`, and `changed` with stable semantic matching (not unstable database IDs).
5. Mark all outcomes as hypothetical; display warnings when assumptions are insufficient or source conflicts remain. No simulation result counts as real resolution or reviewer confirmation.
6. Support discard; only a separate existing validated reviewer correction workflow may apply a correction, with explicit user confirmation and immutable audit trail. Never automatically write back to original PDF/XLSX.

Reject unsupported claims of causality. Simulated correction to one field must not imply all dependent source facts changed. Preserve all source evidence links and clearly distinguish hypothetical value from document-observed value.

## 6. API and UI

Follow existing endpoint conventions and avoid breaking V1 routes. Proposed endpoints (adapt names to repo):
- `GET /submissions/{id}/resolution-actions/catalog` — catalog and assumptions.
- `POST /submissions/{id}/resolution-plans` — generate persisted plan from selected unresolved findings, optional overrides.
- `GET /submissions/{id}/resolution-plans` and `GET /resolution-plans/{plan_id}` — reopen plan, explanation, solver status, evidence links, stale state.
- `POST /resolution-plans/{plan_id}/actions/{action_id}/events` — validated action transitions and local audit event; `requested` records intent only, sends no email.
- `POST /submissions/{id}/simulate` — validated, side-effect-free what-if results; return before/after and provenance.

Add a "Resolution Plan" section/tab to existing dark dashboard without redesigning the existing layout. Show selected findings, recommended actions, total *estimated reviewer-minutes*, which findings each action may help verify, rationale, source citations, alternatives/uncovered cases, plan freshness, and reviewer actions. Add "What-if" panel with canonical field selector, current value, proposed value, simulate, before/after diff, discard, and clear hypothetical labeling. Mobile responsive; accessible labels; no horizontal overflow. Never show a suggested correction as authoritative.

## 7. Evaluation design

Preserve all existing 3 synthetic submissions, 12 source files, manifest hashes, six gold findings, and reports; V1 must continue reporting RV-001/002/003 findings 0/4/2 and 186/186 valid evidence references. Never modify V1 gold.

Add an independent V2 evaluation fixture set, separate from V1 gold, with at least 20 scenario definitions (can be JSON plus generated controlled observations, or genuine documents if supported by existing infrastructure). Include multiple buildings, linked findings sharing one valid action, distinct required actions, outdated vs current inspections, valuation-basis/currency guards, unrelated property identities, duplicate rows, loss-run context ambiguity, missing source evidence, infeasible plans, cost overrides, ties, plan staleness, and invalid overlays.

Record for each scenario: targeted findings, admissible action-to-finding coverage edges with explicit rationale, expected feasible/infeasible outcome, expected optimal cost for small exact-solvable cases, and expected simulation finding diff where applicable. Never label a scenario as an extraction benchmark if it uses structured observations.

Baselines:
- B0: V1 detection only (no resolution plan).
- B1: one admissible action per finding, no grouping; deterministic cheapest eligible action.
- V2: grouped weighted-set-cover planner.

Metrics: coverage %, estimated effort minutes, relative effort reduction vs B1 on identical target coverage, number of actions, optimality gap on exact cases, infeasible cases correctly flagged, action eligibility violations (target zero), simulation semantic-diff correctness, and V1 regression counts. Do not fabricate empirical time savings or general population accuracy. If a baseline cannot cover all targets, compare only like-for-like feasible cases and report exclusions.

## 8. Tests and acceptance

- Preserve existing 42 backend tests and 4 browser flows (or report actual changed counts) and production build/typecheck.
- Unit tests: eligibility mapping, scope isolation, temporal/valuation/currency guards, deterministic ties, cost overrides, exact solver vs brute-force oracle, greedy fallback, infeasibility, no global claim-number identity, no false shared coverage, stale plans, audit transitions.
- Integration tests: plan persistence/reopen, API validation, no source mutation, no gold mutation, invalid simulations, before/after reconciliation, simulation idempotence and side-effect freedom.
- Browser tests: create/reopen plan, evidence drill-down, simulate/discard, responsive layout, errors, original V1 upload/review flows.
- Machine-readable `v2_evaluation.json` with method, scenarios, baselines, metrics, test results, and limitations; include run command and any screenshots.
- Do not claim success unless tests were actually run. Report what was verified and what remains unsupported.

## 9. Explicit non-goals and security boundaries

No OCR, general ACORD coverage, handwritten parsing, automatic workbook formula evaluation, LLM-required reasoning, automatic external communications, automatic policy approval, verified user identity, or production security hardening unless independently requested. Existing local single-worker/SQLite limitations remain. Do not suggest production readiness. Preserve existing UI and V1 architecture; avoid rewriting working components.

## 10. Implementation order

1. Inspect V1 repository and tests; document architecture/reuse points; establish baseline.
2. Add versioned action catalog and eligibility rules with tests.
3. Add exact + fallback planner and explainability with tests.
4. Add persistence/migrations and API with tests.
5. Add isolated counterfactual simulation reusing V1 reconciliation with tests.
6. Add UI to existing design and browser tests.
7. Add independent evaluation fixtures and compare B1 vs V2.
8. Run full V1/V2 checks; document commands, measured results, assumptions and limitations.

Do not stop after a plan or scaffold. Implement end-to-end where repository permits. If blocked, identify concrete blocker and completed work rather than inventing results.
