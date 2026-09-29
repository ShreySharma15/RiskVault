"""RiskVault API foundation. Demo responses are deterministic and need no provider credentials."""
from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="RiskVault Submission Intelligence API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(","),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


class Severity(str, Enum):
    high = "High"
    medium = "Medium"
    low = "Low"


class Evidence(BaseModel):
    document: str
    location: str
    snippet: str | None = None
    confidence: float = Field(ge=0, le=1)


class ExtractedField(BaseModel):
    name: str
    value: Any | None = None
    normalized_value: Any | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)
    status: str = "Verified"


class Conflict(BaseModel):
    id: str
    field: str
    severity: Severity
    value_a: str
    source_a: Evidence
    value_b: str
    source_b: Evidence
    difference: str | None = None
    explanation: str
    status: str = "Underwriter review"


class MissingInformation(BaseModel):
    field: str
    importance: Severity
    reason: str
    suggested_source: str
    status: str = "Open"


class DocumentRecord(BaseModel):
    id: str
    name: str
    classification: str
    size: int = 0
    status: str = "Ready"


class Submission(BaseModel):
    id: str
    insured_name: str
    industry: str
    status: str = "Underwriter review"
    completeness_score: int = 82
    quality_score: int = 82
    created_at: str
    updated_at: str
    documents: list[DocumentRecord] = Field(default_factory=list)
    fields: list[ExtractedField] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    missing_information: list[MissingInformation] = Field(default_factory=list)


class CreateSubmission(BaseModel):
    insured_name: str = Field(min_length=1, max_length=180)
    industry: str = Field(min_length=1, max_length=120)


class ProviderSettings(BaseModel):
    """No secrets belong in browser requests or persisted demo settings."""
    provider: str
    model: str
    structured_output: bool = True
    confidence_threshold: float = Field(default=0.8, ge=0, le=1)


DEMO_DOCS = [
    ("Commercial Application.pdf", "Application"),
    ("Property Schedule.xlsx", "Property Schedule"),
    ("Loss Runs.pdf", "Loss Runs"),
    ("Inspection Report.pdf", "Inspection Report"),
    ("Broker Notes.docx", "Broker Notes"),
    ("Previous Policy.pdf", "Previous Policy"),
    ("Financial Summary.xlsx", "Financial Summary"),
]


def ev(document: str, location: str, snippet: str, confidence: float) -> Evidence:
    return Evidence(document=document, location=location, snippet=snippet, confidence=confidence)


def make_demo() -> Submission:
    """Explicit synthetic fixture: stable IDs and values for repeatable judging."""
    created = "2026-09-29T09:36:00Z"
    documents = [DocumentRecord(id=f"DOC-{i+1:02}", name=name, classification=kind, size=size)
                 for i, (name, kind, size) in enumerate([
                     ("Commercial Application.pdf", "Application", 2400000),
                     ("Property Schedule.xlsx", "Property Schedule", 640000),
                     ("Loss Runs.pdf", "Loss Runs", 1800000),
                     ("Inspection Report.pdf", "Inspection Report", 3200000),
                     ("Broker Notes.docx", "Broker Notes", 180000),
                     ("Previous Policy.pdf", "Previous Policy", 1100000),
                     ("Financial Summary.xlsx", "Financial Summary", 720000),
                 ])]
    field_specs = [
        ("Insured name", "ABC Manufacturing Ltd.", "Commercial Application.pdf", "Page 1 · Insured", .99),
        ("Industry", "Industrial Manufacturing", "Commercial Application.pdf", "Page 2 · Business description", .98),
        ("Chennai building value", "$4,500,000", "Commercial Application.pdf", "Page 4 · Building schedule", .96),
        ("Chennai building value", "$5,100,000", "Property Schedule.xlsx", "Location 1 · Cell G14", .95),
        ("Fire protection", "Upgraded in 2025", "Broker Notes.docx", "Page 1 · Property notes", .89),
        ("Fire protection", "System requires improvement", "Inspection Report.pdf", "Page 6 · Recommendations", .93),
        ("Annual revenue", "$12,400,000", "Commercial Application.pdf", "Page 7 · Financials", .94),
        ("Annual revenue", "$13,050,000", "Financial Summary.xlsx", "FY 2025 · Cell D8", .92),
        ("Construction type", None, "", "", None),
        ("Inspection date", "October 2022", "Inspection Report.pdf", "Page 1 · Date", .93),
        ("Claims history", "4 claims · 2023–2025", "Loss Runs.pdf", "Page 1 · Summary", .97),
        ("Locations", "Chennai, Pune, Bengaluru", "Property Schedule.xlsx", "Locations 1–3", .96),
    ]
    fields: list[ExtractedField] = []
    for idx in range(126):
        name, value, document, location, confidence = field_specs[idx % len(field_specs)]
        evidence = [] if not document else [ev(document, location, f"{name}: {value}", float(confidence))]
        status = "Missing" if value is None else "Conflict" if name in {"Chennai building value", "Fire protection", "Annual revenue"} else "Stale" if name == "Inspection date" else "Verified"
        fields.append(ExtractedField(name=f"{name}" if idx < len(field_specs) else f"{name} · {idx+1:03}", value=value,
            normalized_value=value, evidence=evidence, confidence=confidence, status=status))
    conflict_specs = [
        ("C-014", "Building value", Severity.high, "$4,500,000", "Commercial Application.pdf", "Page 4 · Building schedule", "$5,100,000", "Property Schedule.xlsx", "Location 1 · Cell G14", "$600,000", "Conflicting values detected across submission documents. The reported difference is $600,000."),
        ("C-018", "Fire protection", Severity.high, "Upgraded in 2025", "Broker Notes.docx", "Page 1 · Property notes", "System requires improvement", "Inspection Report.pdf", "Page 6 · Recommendations", None, "The broker notes describe an upgrade while the inspection report identifies an improvement need. Updated supporting documentation may help clarify."),
        ("C-021", "Construction year", Severity.high, "1998", "Previous Policy.pdf", "Page 8 · Location 2", "2001", "Property Schedule.xlsx", "Location 2 · Cell C22", None, "Two construction years are recorded for the Pune location."),
        ("C-025", "Annual revenue", Severity.medium, "$12,400,000", "Commercial Application.pdf", "Page 7 · Financials", "$13,050,000", "Financial Summary.xlsx", "FY 2025 · Cell D8", "$650,000", "Revenue totals vary between the application and financial summary."),
        ("C-029", "Location address", Severity.low, "14 Industrial Estate, Chennai", "Property Schedule.xlsx", "Location 1 · Cell B4", "14 Industrial Estate, Chennai", "Commercial Application.pdf", "Page 3 · Location 1", None, "The Chennai address is repeated in the package. Confirm whether these entries refer to the same insured location."),
        ("C-033", "Claims count", Severity.medium, "3 claims", "Commercial Application.pdf", "Page 9 · Claims history", "4 claims", "Loss Runs.pdf", "Page 1 · Summary", None, "The stated claim count differs between the application and loss runs."),
    ]
    conflicts = [Conflict(id=c[0], field=c[1], severity=c[2], value_a=c[3], source_a=ev(c[4], c[5], f"{c[1]}: {c[3]}", .96), value_b=c[6], source_b=ev(c[7], c[8], f"{c[1]}: {c[6]}", .94), difference=c[9], explanation=c[10]) for c in conflict_specs]
    missing = [MissingInformation(field=n, importance=sev, reason=why, suggested_source=suggest) for n, sev, why, suggest in [
        ("Construction type", Severity.high, "Construction details were not found in the submitted documents.", "Property Schedule or application"),
        ("Updated inspection report", Severity.high, "Available report is dated October 2022 and may not reflect current conditions.", "Request updated inspection report"),
        ("Fire protection documentation", Severity.high, "Supporting documents for the reported 2025 upgrade were not found.", "Broker or inspection documentation"),
        ("Building occupancy by location", Severity.medium, "Occupancy details are incomplete for one insured location.", "Commercial Application"),
    ]]
    return Submission(id="RV-2026-0842", insured_name="ABC Manufacturing Ltd.", industry="Industrial Manufacturing", created_at=created,
        updated_at=created, documents=documents, fields=fields, conflicts=conflicts, missing_information=missing)


_demo = make_demo()
_submissions: dict[str, Submission] = {_demo.id: _demo}
_jobs: dict[str, dict[str, Any]] = {}
MAX_BYTES = 25 * 1024 * 1024
ALLOWED_SUFFIXES = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".png", ".jpg", ".jpeg"}


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "riskvault-api"}


@app.post("/api/demo/load", response_model=Submission)
def load_demo() -> Submission:
    return _demo.model_copy(deep=True)


@app.post("/api/submissions", response_model=Submission)
def create_submission(body: CreateSubmission) -> Submission:
    now = datetime.now(timezone.utc).isoformat()
    submission = Submission(id=f"RV-{uuid.uuid4().hex[:8].upper()}", insured_name=body.insured_name.strip(), industry=body.industry.strip(),
        status="Draft", completeness_score=0, quality_score=0, created_at=now, updated_at=now)
    _submissions[submission.id] = submission
    return submission


@app.get("/api/submissions", response_model=list[Submission])
def list_submissions() -> list[Submission]:
    return list(_submissions.values())


@app.get("/api/submissions/{submission_id}", response_model=Submission)
def get_submission(submission_id: str) -> Submission:
    if submission_id not in _submissions:
        raise HTTPException(status_code=404, detail="Submission not found")
    return _submissions[submission_id]


@app.post("/api/submissions/{submission_id}/documents", response_model=list[DocumentRecord])
async def upload_documents(submission_id: str, files: list[UploadFile] = File(...)) -> list[DocumentRecord]:
    submission = _submissions.get(submission_id)
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")
    added: list[DocumentRecord] = []
    for file in files:
        safe_name = Path(file.filename or "document").name
        suffix = Path(safe_name).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise HTTPException(status_code=415, detail=f"Unsupported document type: {suffix or 'unknown'}")
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="Document exceeds 25 MB limit")
        if not data:
            raise HTTPException(status_code=400, detail="Empty documents cannot be processed")
        # The foundation validates and indexes only. Storage adapters are configured separately.
        classification = {".pdf": "PDF document", ".docx": "Word document", ".xlsx": "Spreadsheet", ".csv": "CSV data", ".txt": "Text document", ".png": "Image", ".jpg": "Image", ".jpeg": "Image"}[suffix]
        record = DocumentRecord(id=f"DOC-{uuid.uuid4().hex[:8]}", name=safe_name, classification=classification, size=len(data), status="Ready")
        added.append(record)
    submission.documents.extend(added)
    return added


@app.post("/api/submissions/{submission_id}/process")
def process_submission(submission_id: str) -> dict[str, str]:
    if submission_id not in _submissions:
        raise HTTPException(status_code=404, detail="Submission not found")
    job_id = f"JOB-{uuid.uuid4().hex[:10]}"
    _jobs[job_id] = {"submission_id": submission_id, "status": "queued", "stage": "Receiving documents", "progress": 0}
    return {"job_id": job_id, "status": "queued"}


@app.get("/api/submissions/{submission_id}/processing-status")
def processing_status(submission_id: str) -> dict[str, Any]:
    if submission_id not in _submissions:
        raise HTTPException(status_code=404, detail="Submission not found")
    job = next((j for j in _jobs.values() if j["submission_id"] == submission_id), None)
    return job or {"submission_id": submission_id, "status": "idle", "stage": None, "progress": 0}


@app.get("/api/submissions/{submission_id}/fields", response_model=list[ExtractedField])
def get_fields(submission_id: str) -> list[ExtractedField]:
    return get_submission(submission_id).fields


@app.get("/api/submissions/{submission_id}/conflicts", response_model=list[Conflict])
def get_conflicts(submission_id: str) -> list[Conflict]:
    return get_submission(submission_id).conflicts


@app.get("/api/submissions/{submission_id}/missing-information", response_model=list[MissingInformation])
def get_missing(submission_id: str) -> list[MissingInformation]:
    return get_submission(submission_id).missing_information


@app.get("/api/submissions/{submission_id}/evidence", response_model=list[Evidence])
def get_evidence(submission_id: str) -> list[Evidence]:
    return [e for field in get_submission(submission_id).fields for e in field.evidence]


def deterministic_conflicts(fields: list[ExtractedField]) -> list[Conflict]:
    """Numeric conflicts are rule-based; semantic comparison belongs in the provider adapter."""
    by_name: dict[str, list[ExtractedField]] = {}
    for item in fields:
        if item.value is not None:
            by_name.setdefault(item.name, []).append(item)
    findings = []
    for name, values in by_name.items():
        normalized = {str(x.normalized_value if x.normalized_value is not None else x.value) for x in values}
        if len(normalized) < 2:
            continue
        a = values[0]
        b = next((x for x in values[1:] if x.value != a.value), values[1])
        # Never choose a source. Surface the discrepancy for human review.
        findings.append(Conflict(id=f"RULE-{len(findings)+1:03}", field=name, severity=Severity.medium,
            value_a=str(a.value), source_a=a.evidence[0] if a.evidence else ev("Unknown source", "", "", a.confidence or 0),
            value_b=str(b.value), source_b=b.evidence[0] if b.evidence else ev("Unknown source", "", "", b.confidence or 0),
            explanation="Conflicting values detected across submission documents."))
    return findings
