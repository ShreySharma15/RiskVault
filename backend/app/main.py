"""RiskVault V1: local, deterministic, persistent document processing."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import store
from .document_processing.extract import MAX_BYTES, extract_document, uid
from .reconcile import reconcile
from .schema import Action, Document, EvidenceRef, Finding, KEYS, Observation, Submission, normalize
from .v2.routes import router as v2_router

TYPES = {'APPLICATION', 'SOV', 'LOSS_RUN', 'INSPECTION'}
logger = logging.getLogger(__name__)


def now(): return datetime.now(timezone.utc).isoformat()


@asynccontextmanager
async def lifespan(app):
    # Single-process local deployment: interrupted in-process jobs can be retried.
    for submission in store.all_submissions():
        if submission['status'] in {'queued', 'processing'}:
            def interrupted(s):
                s['status'] = 'failed'
                s['processing'].update(status='failed', stage='Interrupted; retry processing', error='API restarted before processing completed')
            store.mutate(submission['id'], interrupted)
    yield


app = FastAPI(title='RiskVault Submission Intelligence API', version='1.0.0', lifespan=lifespan)
app.include_router(v2_router)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv('FRONTEND_ORIGINS', 'http://localhost:3000').split(','),
                   allow_methods=['GET', 'POST'], allow_headers=['Content-Type'], allow_credentials=False)


class CreateSubmission(BaseModel):
    insured_name: str = Field(min_length=1, max_length=180)
    industry: str = Field(default='Commercial Property', min_length=1, max_length=120)


class ReviewRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=100)
    action: Action
    note: str = Field(default='', max_length=4000)
    observation_id: str | None = None
    corrected_value: Any = None


def get_submission(submission_id):
    submission = store.get(submission_id)
    if not submission: raise HTTPException(404, 'Submission not found')
    return submission


@app.get('/api/health')
def health(): return {'status': 'ok', 'service': 'riskvault-api', 'mode': 'deterministic', 'business_fields': len(KEYS)}


@app.get('/api/schema')
def schema(): return {'business_fields': KEYS, 'document_types': sorted(TYPES)}


@app.post('/api/demo/load')
def demo_removed():
    raise HTTPException(410, 'Upload the four synthetic source documents to process a test submission. Simulated results are disabled.')


@app.post('/api/submissions', status_code=201, response_model=Submission, response_model_exclude_unset=True)
def create_submission(body: CreateSubmission):
    if not body.insured_name.strip() or not body.industry.strip(): raise HTTPException(422, 'Name and industry must contain text')
    timestamp = now()
    submission = {'id': uid('RV'), 'insured_name': body.insured_name.strip(), 'industry': body.industry.strip(),
        'status': 'draft', 'created_at': timestamp, 'updated_at': timestamp, 'documents': [], 'observations': [],
        'properties': [], 'claims': [], 'findings': [], 'reviews': [], 'events': [{'timestamp': timestamp, 'title': 'Submission created'}],
        'completeness': {'present': 0, 'required': 0, 'percent': None, 'definition': 'No processed fields yet'},
        'processing': {'status': 'idle', 'stage': 'Awaiting four categorized documents', 'progress': 0, 'error': None}}
    store.insert(submission)
    return submission


@app.get('/api/submissions', response_model=list[Submission], response_model_exclude_unset=True)
def list_submissions(): return store.all_submissions()


@app.get('/api/submissions/{submission_id}', response_model=Submission, response_model_exclude_unset=True)
def submission_detail(submission_id: str): return get_submission(submission_id)


def infer_type(filename):
    name = filename.lower()
    if name.endswith('.xlsx'): return 'SOV'
    if 'application' in name: return 'APPLICATION'
    if 'loss' in name: return 'LOSS_RUN'
    if 'inspection' in name: return 'INSPECTION'
    raise HTTPException(422, 'Supply document_types as a JSON array of APPLICATION, SOV, LOSS_RUN, INSPECTION in file order')


@app.post('/api/submissions/{submission_id}/documents', response_model=list[Document])
async def upload_documents(submission_id: str, files: list[UploadFile] = File(...), document_types: str | None = Form(None)):
    get_submission(submission_id)
    if not 1 <= len(files) <= 4: raise HTTPException(422, 'Upload between one and four documents')
    try:
        categories = json.loads(document_types) if document_types else [infer_type(f.filename or '') for f in files]
    except (json.JSONDecodeError, TypeError): raise HTTPException(422, 'document_types must be a JSON array')
    if not isinstance(categories, list) or len(categories) != len(files) or any(not isinstance(t, str) or t not in TYPES for t in categories) or len(set(categories)) != len(categories):
        raise HTTPException(422, 'Each file needs one unique supported document type')
    added, paths = [], []
    try:
        for file, kind in zip(files, categories):
            name = re.split(r'[/\\]', file.filename or 'document')[-1]
            name = re.sub(r'[\x00-\x1f\x7f]', '', name)[:180]
            suffix = '.xlsx' if kind == 'SOV' else '.pdf'
            if Path(name).suffix.lower() != suffix: raise HTTPException(415, f'{kind} requires {suffix}')
            chunks, size = [], 0
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_BYTES: raise HTTPException(413, 'Document exceeds 25 MB limit')
                chunks.append(chunk)
            data = b''.join(chunks)
            if not data: raise HTTPException(400, 'Empty documents cannot be processed')
            if not (data.startswith(b'PK') if kind == 'SOV' else data.startswith(b'%PDF-')): raise HTTPException(415, 'File signature does not match its category')
            document_id = uid('DOC')
            # Disk filenames never contain user input. No executable or public upload directory.
            path = store.root() / (document_id + suffix)
            path.write_bytes(data)
            paths.append(path)
            added.append({'document_id': document_id, 'submission_id': submission_id, 'id': document_id, 'filename': name, 'name': name,
                'document_type': kind, 'classification': kind, 'mime_type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' if kind == 'SOV' else 'application/pdf',
                'sha256': hashlib.sha256(data).hexdigest(), 'size': size, 'uploaded_at': now(), 'status': 'stored', 'error': None})
        def save(s):
            if s['status'] not in {'draft', 'failed'} or s['observations']: raise HTTPException(409, 'Processed documents are immutable; create another submission for a new package')
            if {d['document_type'] for d in s['documents']} & set(categories): raise HTTPException(409, 'A document with this category is already stored')
            s['documents'].extend(added)
            s['updated_at'] = now()
            s['events'].append({'timestamp': now(), 'title': f'{len(added)} documents stored', 'document_ids': [d['document_id'] for d in added]})
        store.mutate(submission_id, save)
        return added
    except Exception:
        for path in paths: path.unlink(missing_ok=True)
        raise
    finally:
        for file in files: await file.close()


def file_path(document):
    suffix = '.xlsx' if document['document_type'] == 'SOV' else '.pdf'
    return store.root() / (document['document_id'] + suffix)


def update_stage(submission_id, stage, progress):
    def update(s):
        s['status'] = 'processing'
        s['processing'].update(status='processing', stage=stage, progress=progress)
        s['events'].append({'timestamp': now(), 'title': stage})
        s['updated_at'] = now()
    store.mutate(submission_id, update)


def run_processing(submission_id):
    documents = get_submission(submission_id)['documents']
    observations, failed = [], False
    try:
        for i, document in enumerate(documents):
            update_stage(submission_id, f'Extracting {document["document_type"]}', 10 + i * 17)
            try:
                data = file_path(document).read_bytes()
                if hashlib.sha256(data).hexdigest() != document['sha256']: raise ValueError('Stored document hash does not match upload')
                observations.extend(extract_document(document, data))
                document.update(status='extracted', error=None)
            except Exception as exc:
                failed = True
                document.update(status='failed', error=str(exc) if isinstance(exc, ValueError) else 'Document parsing failed; check the source format')
                logger.warning('Extraction failed for %s: %s', document['document_id'], type(exc).__name__)
        update_stage(submission_id, 'Normalizing identities and reconciling source observations', 85)
        result = reconcile(observations)
        for record in result['properties'] + result['claims']: record['submission_id'] = submission_id
        def complete(s):
            s.update(result)
            s['documents'] = documents
            s['status'] = 'partial' if failed else 'ready'
            if failed: s['completeness']['definition'] += ' Only readable sources are assessed; document errors prevent whole-package completeness assessment.'
            s['processing'].update(status=s['status'], stage='Completed with document errors' if failed else 'Ready for review', progress=100,
                                   error='One or more documents failed; inspect Documents' if failed else None)
            s['updated_at'] = now()
            s['events'].append({'timestamp': now(), 'title': f'Processing {s["status"]}: {len(observations)} observations, {len(s["findings"])} findings'})
            insured = next((o['raw_value'] for o in observations if o['canonical_key'] == 'named_insured' and o['context']['document_type'] == 'APPLICATION'), None)
            if insured: s['insured_name'] = insured
        store.mutate(submission_id, complete)
    except Exception:
        logger.exception('Processing failed: %s', submission_id)
        def fail(s):
            s['documents'] = documents
            s['status'] = 'failed'
            s['processing'].update(status='failed', stage='Processing failed', error='Unexpected processing error; inspect API logs and retry')
            s['events'].append({'timestamp': now(), 'title': 'Processing failed'})
        store.mutate(submission_id, fail)


@app.post('/api/submissions/{submission_id}/process', status_code=202)
def process_submission(submission_id: str, background: BackgroundTasks):
    get_submission(submission_id)
    job_id = uid('JOB')
    def queue(s):
        if s['status'] not in {'draft', 'failed'} or s['observations']: raise HTTPException(409, 'Submission is already processing or processed')
        if {d['document_type'] for d in s['documents']} != TYPES: raise HTTPException(422, 'One document in each of the four categories is required')
        s['status'] = 'queued'
        s['processing'] = {'job_id': job_id, 'status': 'queued', 'stage': 'Queued for extraction', 'progress': 0, 'error': None}
    store.mutate(submission_id, queue)
    background.add_task(run_processing, submission_id)
    return {'job_id': job_id, 'status': 'queued'}


@app.get('/api/submissions/{submission_id}/processing-status')
def processing_status(submission_id: str): return get_submission(submission_id)['processing']


@app.get('/api/submissions/{submission_id}/fields', response_model=list[Observation])
def get_fields(submission_id: str): return get_submission(submission_id)['observations']


@app.get('/api/submissions/{submission_id}/findings', response_model=list[Finding], response_model_exclude_unset=True)
def get_findings(submission_id: str): return get_submission(submission_id)['findings']


@app.get('/api/submissions/{submission_id}/conflicts', response_model=list[Finding], response_model_exclude_unset=True)
def get_conflicts(submission_id: str): return [f for f in get_findings(submission_id) if f['finding_type'] == 'conflict']


@app.get('/api/submissions/{submission_id}/missing-information', response_model=list[Finding], response_model_exclude_unset=True)
def get_missing(submission_id: str): return [f for f in get_findings(submission_id) if f['finding_type'] == 'missing']


@app.get('/api/submissions/{submission_id}/evidence', response_model=list[EvidenceRef])
def get_evidence(submission_id: str): return [o['evidence_ref'] for o in get_fields(submission_id)]


@app.get('/api/submissions/{submission_id}/documents/{document_id}')
def download_document(submission_id: str, document_id: str, download: bool = False):
    doc = next((d for d in get_submission(submission_id)['documents'] if d['document_id'] == document_id), None)
    if not doc: raise HTTPException(404, 'Document not found in submission')
    path = file_path(doc)
    if not path.is_file(): raise HTTPException(404, 'Stored document unavailable')
    return FileResponse(path, filename=doc['filename'], media_type=doc['mime_type'], content_disposition_type='attachment' if download or doc['document_type'] == 'SOV' else 'inline', headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})


@app.post('/api/submissions/{submission_id}/findings/{finding_id}/reviews', response_model=Finding, response_model_exclude_unset=True)
def review_finding(submission_id: str, finding_id: str, body: ReviewRequest):
    get_submission(submission_id)
    if not body.actor.strip(): raise HTTPException(422, 'Reviewer name is required')
    def review(s):
        finding = next((f for f in s['findings'] if f['finding_id'] == finding_id), None)
        if not finding: raise HTTPException(404, 'Finding not found')
        action = {'review_id': uid('REV'), 'actor': body.actor.strip(), 'timestamp': now(), **body.model_dump(exclude={'actor'})}
        if body.action == 'correct':
            item = next((o for o in s['observations'] if o['observation_id'] == body.observation_id and o['observation_id'] in finding['observation_ids']), None)
            if not item: raise HTTPException(422, 'Correction must identify an observation belonging to this finding')
            if body.corrected_value is None or str(body.corrected_value).strip() == '': raise HTTPException(422, 'A corrected value is required')
            correction_context = {**item['context']}
            if item['value_type'] == 'decimal' and item['canonical_key'] != 'building_area_sqft':
                correction_context['currency'] = item['currency_or_unit']
            value, status, unit = normalize(item['canonical_key'], body.corrected_value, item['raw_label'], correction_context)
            if status != 'normalized': raise HTTPException(422, 'Corrected value is not valid for this field')
            action.update(normalized_corrected_value=value, currency_or_unit=unit)
        elif body.corrected_value is not None: raise HTTPException(422, 'corrected_value is allowed only for correct actions')
        finding['review_history'].append(action)
        finding['status'] = {'confirm': 'confirmed', 'dismiss': 'dismissed', 'correct': 'corrected', 'resolve': 'resolved', 'request_information': 'information_requested'}[body.action]
        s['reviews'].append({**action, 'finding_id': finding_id})
        s['events'].append({'timestamp': action['timestamp'], 'title': f'{body.action}: {finding["field_key"]}', 'actor': action['actor'], 'note': body.note})
        s['updated_at'] = now()
        return finding
    return store.mutate(submission_id, review)
