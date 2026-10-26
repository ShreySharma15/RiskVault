# RiskVault V1 — Canonical Schema Contract

Status: frozen proposed V1 schema | Domain: Commercial Property Insurance | Canonical **business** fields: exactly 30.

## Scope and source documents
- `APPLICATION`: Commercial Property Application (PDF)
- `SOV`: Statement of Values / Property Schedule (XLSX)
- `LOSS_RUN`: Loss Runs (PDF)
- `INSPECTION`: Property Inspection Report (PDF)

The 30 fields are grouped by record scope, not one flat table: 5 submission-level, 18 property/building-level, 7 claim-level. One submission has many properties and many claims. A document can contain many observations of the same field. Do not merge observations prematurely.

## Field contract

Types: `str`, `date` (ISO YYYY-MM-DD), `int`, `decimal` (Decimal; retain currency), `bool?` (true/false/unknown), `enum`. `?` means nullable; absent, unreadable, and not-applicable are **different** statuses. `S` = submission; `P` = property/building; `C` = claim. Source abbreviations A/SOV/L/I correspond to document types above. Primary sources are expectations, not guarantees.

| # | Canonical key | Scope | Type | Expected source(s) | Reason / interpretation |
|---|---|---|---|---|---|
| 1 | `named_insured` | S | str | A,L; optional SOV,I | Identifies submission entity; normalize legal suffix and punctuation conservatively. |
| 2 | `requested_effective_date` | S | date | A | Proposed policy start; do not infer from report date. |
| 3 | `requested_expiration_date` | S | date | A | Proposed policy end; must follow effective date. |
| 4 | `prior_losses_declared` | S | bool? | A | Applicant's loss declaration; compare only within explicit lookback and policy context. |
| 5 | `loss_run_valuation_date` | S | date | L | As-of date for claims amounts; distinguish from loss date and issue date. |
| 6 | `location_id` | P | str | A,SOV; optional L,I | Location identifier; may be document-local, not universal. |
| 7 | `property_address` | P | str | A,SOV,I; optional L | Match physical property; retain original and normalized components. |
| 8 | `building_id` | P | str | A,SOV; optional I | Disambiguates buildings at same location; may be document-local. |
| 9 | `occupancy_type` | P | str | A,SOV,I | Occupancy/use; use controlled aliases without losing specificity. |
| 10 | `year_built` | P | int | A,SOV,I | Construction year; validate plausible range. |
| 11 | `building_value` | P | decimal | A,SOV; optional I | Building insured value; compare only matching valuation basis, currency, and period. |
| 12 | `contents_value` | P | decimal | A,SOV | Business personal property/contents value. |
| 13 | `business_income_value` | P | decimal | A,SOV | Business income value; clarify coverage and reporting period. |
| 14 | `total_insured_value` | P | decimal | SOV; optional A | TIV; arithmetic check only when included components and definition are known. |
| 15 | `valuation_basis` | P | enum/string | A,SOV; optional I | Replacement cost, actual cash value, etc.; must not conflate bases. |
| 16 | `construction_type` | P | str | A,SOV,I | COPE construction; normalize aliases cautiously. |
| 17 | `building_area_sqft` | P | decimal | A,SOV,I | Gross building area in square feet; convert units explicitly. |
| 18 | `number_of_stories` | P | int | A,SOV,I | Physical building height; compare per building. |
| 19 | `roof_update_year` | P | int | A,I; optional SOV | Year of last material roof update; don't equate roof age with update year. |
| 20 | `sprinkler_status` | P | enum | A,I; optional SOV | None/partial/full/unknown; preserve coverage detail. |
| 21 | `fire_alarm_status` | P | enum | A,I; optional SOV | Present/absent/unknown; distinguish central-station monitoring if supplied. |
| 22 | `fire_protection_class` | P | str | A,I; optional SOV | Fire protection classification; preserve scheme/jurisdiction context. |
| 23 | `inspection_date` | P | date | I | Observation date; differences may reflect changed conditions. |
| 24 | `claim_number` | C | str | L; optional A | Claim identity within carrier/policy context; not globally unique. |
| 25 | `date_of_loss` | C | date | L; optional A | Claim event date; supports temporal validation. |
| 26 | `cause_of_loss` | C | str | L; optional A | Loss cause/category; controlled aliases. |
| 27 | `claim_status` | C | enum | L | Open/closed/reopened/unknown; preserve reported state. |
| 28 | `paid_amount` | C | decimal | L | Cumulative paid at valuation date; retain currency and accounting basis. |
| 29 | `outstanding_reserve` | C | decimal | L | Outstanding reserve at valuation date; retain currency and basis. |
| 30 | `total_incurred` | C | decimal | L | Incurred loss; paid+reserve rule only if report basis allows it. |

## Canonical data model (technical fields do NOT count toward 30)
- `Submission`: `id`, business field observations for keys 1–5, `properties[]`, `claims[]`, `documents[]`, `findings[]`.
- `Property`: internal `property_uid`, `submission_id`, zero/more aliases for source location/building IDs, observations for keys 6–23.
- `Claim`: internal `claim_uid`, `submission_id`, optional associated property, observations for keys 24–30.
- `Document`: `document_id`, `submission_id`, `document_type`, filename, MIME, hash, size, upload time, processing status.
- `Observation`: `observation_id`, `document_id`, `scope`, `record_uid`, `canonical_key`, `raw_label`, `raw_value`, `normalized_value`, `value_type`, `currency_or_unit`, `extraction_status`, `normalization_status`, `effective_or_observation_date` when available, `evidence_ref`.
- `EvidenceRef`: for PDF `page_number` (1-based) and optional text span/bounding box; for XLSX `sheet_name` and `cell_reference` or range; include snippet and original file identity. **Never invent** page/cell coordinates.
- `Finding`: `finding_id`, `rule_id`, `finding_type` (`conflict|missing|duplicate|invalid|stale|ambiguous`), `field_key`, record IDs, observation IDs, human-readable reason, severity if justified, status, reviewer action history.
- `ReviewAction`: actor, timestamp, action (`confirm|dismiss|correct|resolve|request_information`), note, corrected value if applicable. Keep originals immutable.

## Mapping and normalization requirements
- Build **document-specific field-label aliases** mapped to canonical keys; retain raw labels and values. E.g. `Building Value` / `Replacement Cost` / `Building Limit` are **candidates**, not unconditional synonyms: distinguish limit from valuation and require context.
- Currency: Decimal, preserve currency symbol/code; do not convert currencies without documented exchange rate and date.
- Numeric formats: commas, decimals, `$5.1M`, percentages and units; reject uncertain interpretations rather than fabricate.
- Dates: parse known template formats; ambiguous `05/06/2026` needs template locale or ambiguity flag.
- Address/name normalization: whitespace, casing, punctuation, common abbreviations; fuzzy matching only as candidate with ambiguity state.
- Missing vs unparseable vs N/A vs not required are distinct.
- Requiredness is **conditional by document type and submission context**, not all 30 fields mandatory in every file.

## Deterministic reconciliation rules (minimum)
1. `IDENTITY_MISMATCH`: compare named insured across documents with conservative normalization.
2. `POLICY_DATE_INVALID`: effective date >= expiration date.
3. `PROPERTY_MATCH_AMBIGUOUS`: no reliable match across location/building/address; don't compare unlinked buildings.
4. `PROPERTY_FIELD_CONFLICT`: same property + equivalent semantics + comparable dates, currencies, valuation basis; apply field-specific normalization and tolerances.
5. `MISSING_REQUIRED`: only when template-specific requiredness rule applies.
6. `DUPLICATE_PROPERTY_ROW`: same source/period and reliable property identity; avoid duplicate alerts for legitimate multiple buildings.
7. `LOSS_DECLARATION_MISMATCH`: declared no losses but loss run contains relevant claim within the declared lookback; unknown lookback => ambiguous, not automatic conflict.
8. `DUPLICATE_CLAIM`: same carrier/policy context + claim number; don't assume claim number globally unique.
9. `TIV_COMPONENT_MISMATCH`: sum only known included categories with consistent definitions and currency.
10. `CLAIM_INCURRED_MISMATCH`: only if report explicitly defines incurred as paid + reserve, adjusted for applicable expenses/recoveries.
11. `DATE_CONTEXT_WARNING`: inspection and report dates indicate potentially stale evidence; don't label every date difference as contradiction.
12. `INVALID_VALUE`: impossible dates, negative values where invalid, implausible year/area; distinguish invalid from missing.

## Golden dataset evaluation
- Inputs: `data/synthetic/submissions/RV-*/` with four files per submission.
- Expected labels: `data/golden/expected_findings.json` and `.csv`; manifest in `data/golden/file_manifest.json`.
- Treat expected labels as **ground truth for tests only**, NEVER as extraction results, UI findings, or production input.
- Audit each expected finding against actual PDF/XLSX contents and evidence references before treating it as verified. Report mismatch; do not silently change gold labels.
- Measure field extraction exact/normalized accuracy, finding precision/recall/F1, false positives/negatives, and evidence citation validity; define matching criteria and denominator; mark unsupported metrics N/A.
- Include clean cases and legitimate differences to test false positives.

## Reference basis (selection rationale, not a claim of exact standardization)
- ACORD 125 commercial application and ACORD 140 property section: insured, policy, property, COPE, and loss-history categories.
- Commercial property SOV conventions: location/building identity, values and TIV.
- Loss-run reporting conventions: claim ID/date/status/paid/reserve/incurred/as-of date.
- Verisk building underwriting / COPE practices: construction, occupancy, protection and inspection.
- Sources for verification: https://formsportal.acord.org/ ; https://nifgroup.com/resources/Acord/Acord-140-Instructions.pdf ; https://www.verisk.com/siteassets/media/cp-v/resources/building-underwriting-report.pdf
- This 30-field subset is a **RiskVault V1 design decision**, not an official ACORD schema.

## Engineering constraints
- One commercial property line, four document types, 30 canonical business fields.
- V1 is deterministic; no paid APIs, LLM requirement, invented OCR capabilities, or autonomous underwriting decisions.
- Preserve existing UI and working API where feasible; remove or label simulated analytics.
- Actual document processing and evidence must be end-to-end verified, not inferred from a processing animation.
