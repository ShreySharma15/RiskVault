# RiskVault Synthetic Commercial Property Dataset — v1.0

**Fictional educational fixtures only.** These are not ACORD forms, real policies, carrier loss runs, or actual insured records. The document structures are simplified but resemble the four selected underwriting document categories. All amounts are **INR**.

## Import into project

Copy the `data/` directory into your repository root (or copy `data/synthetic/submissions/` into your configured test-fixture location). Each submission directory contains exactly four files:

1. `01_commercial_property_application.pdf`
2. `02_statement_of_values.xlsx` (data on `Locations` worksheet, header row 1)
3. `03_loss_runs.pdf`
4. `04_property_inspection_report.pdf`

`data/golden/expected_findings.json` is **ground truth**; do not upload it as a source document. `expected_findings.csv` is a human-readable export, and `file_manifest.json` includes relative paths and SHA-256 checksums.

## Scenarios

| Submission | Scenario | Expected findings |
| --- | --- | --- |
| RV-001 | Consistent control; one historical claim declared | 0 |
| RV-002 | Building value, construction, sprinkler and loss declaration conflicts | 4 |
| RV-003 | Missing SOV year-built cell and duplicated SOV property row | 2 |

The control case checks that the engine does not invent discrepancies. The conflicts case tests multiple field-specific rules. The missing/duplicate case tests document-level missingness and row deduplication. These three cases are a **starter smoke-test set**, not a statistically meaningful benchmark. Expand to 20–30+ diverse submissions for a final evaluation.

## Canonical schema

`data/golden/expected_findings.json` contains the exact 30 canonical business field names. Five submission-level, 18 property-level, seven claim-level. Not all fields are expected in every source document. Technical provenance metadata is separate.

## Evidence guidance

PDF `source_hint` points to a printed field label; your extractor should produce its own **actual PDF page and coordinates**. Excel evidence has deterministic sheet/cell coordinates. Do not treat `source_hint` as a verified page reference. Source evidence is not a ground-truth resolution: the underwriter decides which conflicting value is correct.

## Test procedure

1. Upload only the four files from one submission directory.
2. Run extraction → normalization → reconciliation.
3. Compare the generated findings against `data/golden/expected_findings.json`.
4. Verify the referenced source locations in the original files.
5. Test RV-001 for zero false positives and RV-002/RV-003 for the six seeded findings.

## Notes

- `RV-002` has an open fire claim within the declared five-year period, although its application states no prior losses.
- `RV-003` has a missing value **in the SOV**; the value exists in its other documents. That is a source-level missing-field test, not a claim that the value is unknown everywhere.
- The SOV workbook has a secondary `Read Me` sheet. Extract business values only from `Locations`.
- `total_insured_value` in this fixture is building + contents + business income, based on the fixture's stated convention; do not assume that formula applies to every carrier template.
- All names and addresses are fabricated; any resemblance is coincidental.
