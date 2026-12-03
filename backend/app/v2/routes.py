from fastapi import APIRouter, HTTPException
from .. import store
from . import persistence
from .common import digest, source_snapshot
from .models import ActionEventRequest, PlanRequest, ResolutionPlan, SimulationRequest, SimulationResult
from .planning import load_catalog, candidates
from .simulation import simulate

router = APIRouter(prefix='/api', tags=['V2 verification planning and simulation'])


def submission(sid):
    value = store.get(sid)
    if value is None: raise HTTPException(404, 'Submission not found')
    return value


@router.get('/submissions/{sid}/resolution-actions/catalog')
def catalog(sid: str):
    value = submission(sid)
    config = load_catalog()
    return {**config, 'digest': digest(config), 'source_snapshot': source_snapshot(value)}


@router.post('/submissions/{sid}/resolution-plans', response_model=ResolutionPlan, status_code=201)
def generate(sid: str, body: PlanRequest): return persistence.create(submission(sid), body)


@router.get('/submissions/{sid}/resolution-plans', response_model=list[ResolutionPlan])
def plans(sid: str): return persistence.list_plans(sid)


@router.get('/resolution-plans/{plan_id}', response_model=ResolutionPlan)
def get_plan(plan_id: str): return persistence.get(plan_id)


@router.post('/resolution-plans/{plan_id}/actions/{action_id}/events', response_model=ResolutionPlan)
def transition(plan_id: str, action_id: str, body: ActionEventRequest): return persistence.action_event(plan_id, action_id, body)


@router.post('/submissions/{sid}/simulate', response_model=SimulationResult)
def preview(sid: str, body: SimulationRequest):
    value = submission(sid)
    if value['status'] not in {'ready', 'partial'}: raise HTTPException(409, 'Process the source package before simulation')
    try: return simulate(value, body.model_dump())
    except ValueError as exc: raise HTTPException(422, str(exc)) from exc
