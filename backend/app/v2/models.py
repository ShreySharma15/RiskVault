from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from ..schema import CanonicalKey


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class EffortOverride(StrictModel):
    action_id: str
    estimated_effort_minutes: float = Field(ge=0, le=10000, allow_inf_nan=False)
    actor: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=2000)


class PlanRequest(StrictModel):
    finding_ids: list[str] = Field(max_length=200)
    actor: str = Field(min_length=1, max_length=100)
    allow_manual_review_only: bool = False
    overrides: list[EffortOverride] = Field(default_factory=list, max_length=100)
    source_snapshot: str | None = None

    @field_validator('finding_ids')
    @classmethod
    def unique_findings(cls, values):
        if len(set(values)) != len(values): raise ValueError('Finding IDs must be unique')
        return values


class ActionEventRequest(StrictModel):
    status: Literal['accepted', 'requested', 'completed', 'cancelled']
    actor: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=2000)


class Overlay(StrictModel):
    observation_id: str
    scope: Literal['S', 'P', 'C']
    record_uid: str
    canonical_key: CanonicalKey
    proposed_normalized_value: Any
    currency_or_unit: str | None = None
    valuation_basis: str | None = None
    period: str | None = None
    rationale: str = Field(min_length=1, max_length=2000)
    replaces_review_id: str | None = None


class SimulationRequest(StrictModel):
    overlays: list[Overlay] = Field(min_length=1, max_length=100)
    source_snapshot: str | None = None


class ResolutionPlan(BaseModel):
    id: str
    submission_id: str
    finding_ids: list[str]
    status: str
    solver_method: str
    objective_effort_minutes: float
    catalog_version: str
    catalog_digest: str
    source_snapshot: str
    created_at: str
    created_by_local_label: str
    stale: bool
    stale_reason: str | None = None
    evidence_complete: bool
    coverage_percent: float | None
    evidence_coverage_percent: float | None
    selected_action_ids: list[str]
    uncovered_findings: list[dict[str, Any]]
    actions: list[dict[str, Any]]
    assumptions: list[str]
    events: list[dict[str, Any]]
    overrides: list[dict[str, Any]]
    solver_details: dict[str, Any]


class SimulationResult(BaseModel):
    simulation_id: str
    hypothetical: bool
    persisted: bool
    base_snapshot: str
    overlays: list[dict[str, Any]]
    before: list[dict[str, Any]]
    after: list[dict[str, Any]]
    resolved_in_simulation: list[dict[str, Any]]
    unchanged: list[dict[str, Any]]
    newly_introduced: list[dict[str, Any]]
    changed: list[dict[str, Any]]
    warnings: list[str]
