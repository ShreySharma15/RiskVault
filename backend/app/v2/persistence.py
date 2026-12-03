"""Idempotent additive SQLite migration and append-only V2 audit ledger."""
import copy
import json
from datetime import datetime, timezone

from fastapi import HTTPException
from .. import store
from ..document_processing.extract import uid
from .common import digest, source_snapshot
from .planning import load_catalog, plan


def now(): return datetime.now(timezone.utc).isoformat()


def migrate(db):
    db.execute('CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS resolution_plans (id TEXT PRIMARY KEY, submission_id TEXT NOT NULL, payload TEXT NOT NULL)')
    db.execute('CREATE INDEX IF NOT EXISTS resolution_plans_submission ON resolution_plans(submission_id)')
    db.execute('CREATE TABLE IF NOT EXISTS resolution_plan_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, plan_id TEXT NOT NULL, payload TEXT NOT NULL)')
    db.execute('INSERT OR IGNORE INTO schema_migrations VALUES (?,?)', ('riskvault_v2_resolution_plans', now()))
    db.commit()


def event(db, plan_id, kind, actor, reason, old, new, action_id=None):
    value = {'id': uid('PE'), 'timestamp': now(), 'kind': kind, 'actor': actor, 'actor_identity_verified': False,
             'reason': reason, 'old_state': old, 'new_state': new, 'action_id': action_id}
    db.execute('INSERT INTO resolution_plan_events (plan_id,payload) VALUES (?,?)', (plan_id, json.dumps(value)))


def _submission(db, sid):
    row = db.execute('SELECT payload FROM submissions WHERE id=?', (sid,)).fetchone()
    if not row: raise HTTPException(404, 'Submission not found')
    return store.decode(row[0])


def create(submission, request):
    snapshot = source_snapshot(submission)
    if request.source_snapshot and request.source_snapshot != snapshot: raise HTTPException(409, 'Source snapshot changed; reload and regenerate')
    if submission['status'] not in {'ready', 'partial'}: raise HTTPException(409, 'Process the source package before planning')
    overrides = [o.model_dump() for o in request.overrides]
    try: result = plan(submission, request.finding_ids, overrides, request.allow_manual_review_only)
    except ValueError as exc: raise HTTPException(422, str(exc)) from exc
    payload = {**result, 'id': uid('PLAN'), 'submission_id': submission['id'], 'finding_ids': request.finding_ids,
               'created_at': now(), 'created_by_local_label': request.actor, 'source_snapshot': snapshot, 'stale': False,
               'overrides': overrides, 'solver_details': result['details']}
    with store.connection() as db:
        migrate(db); db.execute('BEGIN IMMEDIATE')
        if source_snapshot(_submission(db, submission['id'])) != snapshot: raise HTTPException(409, 'Source changed during generation; regenerate plan')
        db.execute('INSERT INTO resolution_plans VALUES (?,?,?)', (payload['id'], submission['id'], json.dumps(payload)))
        event(db, payload['id'], 'plan_generated', request.actor, 'Estimated reviewer-effort verification plan generated', None, payload['status'])
        for override in overrides:
            previous_effort = next(a['base_estimated_effort_minutes'] for a in payload['actions'] if a['id'] == override['action_id'])
            event(db, payload['id'], 'effort_override', override['actor'], override['reason'], previous_effort, override['estimated_effort_minutes'], override['action_id'])
    return get(payload['id'])


def _load(db, plan_id, catalog):
    row = db.execute('SELECT payload FROM resolution_plans WHERE id=?', (plan_id,)).fetchone()
    if not row: raise HTTPException(404, 'Resolution plan not found')
    value = json.loads(row[0])
    current = source_snapshot(_submission(db, value['submission_id']))
    if not value['stale'] and (current != value['source_snapshot'] or digest(catalog) != value['catalog_digest']):
        old = value['status']
        value['stale'], value['status'] = True, 'stale'
        value['stale_reason'] = 'Observations, matching, findings/reviews or catalog configuration changed'
        db.execute('UPDATE resolution_plans SET payload=? WHERE id=?', (json.dumps(value), plan_id))
        event(db, plan_id, 'plan_stale', 'system (local)', value['stale_reason'], old, 'stale')
    value['events'] = [json.loads(row[0]) for row in db.execute('SELECT payload FROM resolution_plan_events WHERE plan_id=? ORDER BY seq', (plan_id,))]
    return value


def get(plan_id):
    catalog = load_catalog()
    with store.connection() as db:
        migrate(db); db.execute('BEGIN IMMEDIATE')
        return _load(db, plan_id, catalog)


def list_plans(submission_id):
    with store.connection() as db:
        migrate(db)
        _submission(db, submission_id)
        ids = [row[0] for row in db.execute('SELECT id FROM resolution_plans WHERE submission_id=? ORDER BY rowid DESC', (submission_id,))]
    return [get(pid) for pid in ids]


TRANSITIONS = {'proposed': {'accepted', 'cancelled'}, 'accepted': {'requested', 'cancelled'}, 'requested': {'completed', 'cancelled'}, 'completed': set(), 'cancelled': set()}


def action_event(plan_id, action_id, request):
    catalog = load_catalog()
    with store.connection() as db:
        migrate(db); db.execute('BEGIN IMMEDIATE')
        value = _load(db, plan_id, catalog)
        if value['stale']: raise HTTPException(409, 'Plan is stale; regenerate before changing actions')
        action = next((a for a in value['actions'] if a['id'] == action_id), None)
        if not action or action_id not in value['selected_action_ids']: raise HTTPException(404, 'Selected plan action not found')
        if request.status not in TRANSITIONS[action['status']]: raise HTTPException(409, 'Invalid or terminal action transition')
        old = action['status']; action['status'] = request.status
        previous_status=value['status']
        if request.status=='cancelled':
            value['stale']=True;value['status']='stale'
            value['stale_reason']='A selected verification action was cancelled; regenerate coverage before proceeding'
        value.pop('events', None)
        db.execute('UPDATE resolution_plans SET payload=? WHERE id=?', (json.dumps(value), plan_id))
        event(db, plan_id, 'action_transition', request.actor, request.reason, old, request.status, action_id)
        if request.status=='cancelled':event(db,plan_id,'plan_stale',request.actor,value['stale_reason'],previous_status,'stale',action_id)
    return get(plan_id)
