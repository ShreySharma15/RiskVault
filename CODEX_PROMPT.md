# Codex implementation prompt — RiskVault V2

Implement RiskVault V2 in the CURRENT repository. First read `SCHEMA.md`, `V2_SPEC.md`, existing V1 source/tests, and any V1 evaluation reports. Treat `V2_SPEC.md` as the full V2 requirements; do not request its contents again or restate it in your output. Follow its implementation order.

Preserve verified V1 upload/extraction/reconciliation/evidence/persistence/reviewer behavior, 30-field schema, existing UI style, synthetic fixtures, golden labels and original files.

Build V2 as an additive extension:

- Configurable evidence-eligible minimum-reviewer-effort verification planning.
- Exact small-instance weighted-set-cover with deterministic greedy fallback.
- Persisted and auditable plan actions.
- Side-effect-free counterfactual simulation using the SAME reconciliation rules as V1.
- Concise, explainable APIs and dashboard UI.
- V2 evaluation fixtures and regression tests.

Do not treat planned actions as guaranteed fixes or hypothetical corrections as actual source truth. No external messages or automatic source modification.

## Before coding

Inspect the existing architecture, capture a concise implementation checklist, and run the V1 baseline if possible.

Then implement rather than stopping at planning.

## Token-efficient workflow

- Inspect relevant files only.
- Avoid large code dumps.
- Reuse existing modules.
- Report concise checkpoints.
- Do not repeat the full specification in responses.

## Verification

On completion, run:

1. Backend tests.
2. Frontend TypeScript typecheck.
3. Frontend production build.
4. Browser tests where available.
5. V1 golden dataset evaluation.
6. V2 evaluation.

## Final report

Output:

- Changed files.
- Actual evaluation metrics.
- Commands executed and test results.
- Remaining limitations.
- Any unresolved blockers.

Never fabricate test results.

If the repository lacks `SCHEMA.md`, use the existing canonical schema definitions as authority and explicitly report the absence.