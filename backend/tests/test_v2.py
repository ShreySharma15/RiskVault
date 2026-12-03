import copy
import itertools
import json
import random
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from backend.app import store
from backend.app.main import app
from backend.app.v2.common import source_snapshot
from backend.app.v2.models import SimulationRequest
from backend.app.v2.planning import candidates, plan, load_catalog
from backend.app.v2.simulation import simulate
from backend.app.v2.solver import solve
from backend.tests.test_v1 import client, upload_case, source_observations


def overlay(s, key='building_value', kind='APPLICATION', value='51000000'):
    o = next(o for o in s['observations'] if o['canonical_key']==key and o['context']['document_type']==kind)
    return {'observation_id':o['observation_id'], 'scope':o['scope'], 'record_uid':o['record_uid'], 'canonical_key':key,
            'proposed_normalized_value':value, 'rationale':'Controlled hypothetical correction'}


def api_plan(client,s,**kwargs):
    return client.post(f'/api/submissions/{s["id"]}/resolution-plans',json={'actor':'Test local reviewer','finding_ids':[f['finding_id'] for f in s['findings']],**kwargs})


def test_catalog_and_policy(client):
    s=upload_case(client,'RV-002')
    config=client.get(f'/api/submissions/{s["id"]}/resolution-actions/catalog').json()
    assert config['version']=='2.0.0' and config['objective_unit']=='estimated active reviewer-minutes'
    actions, blockers=candidates(s,[f['finding_id'] for f in s['findings']])
    loss=next(f for f in s['findings'] if f['field_key']=='prior_losses_declared')
    assert loss['finding_id'] in blockers
    assert not any(loss['finding_id'] in a['finding_ids'] and a['outcome']=='verification' for a in actions)
    for a in actions:
        if a['template_key']=='confirm_application_field': assert not set(a['finding_ids']) & {f['finding_id'] for f in s['findings'] if f['field_key'] in {'building_value','construction_type','sprinkler_status'}}
        assert all(edge['coverage_reason'] and edge['eligibility_basis'] for edge in a['coverage'])


def test_shared_schedule_and_persistence(client):
    s=upload_case(client,'RV-003'); original=copy.deepcopy(s)
    response=api_plan(client,s)
    assert response.status_code==201,response.text
    p=response.json()
    assert p['evidence_complete'] and p['objective_effort_minutes']==8
    assert len(p['selected_action_ids'])==1
    selected=next(a for a in p['actions'] if a['id'] in p['selected_action_ids'])
    assert len(selected['finding_ids'])==2 and selected['template_key']=='request_corrected_sov'
    assert client.get(f'/api/resolution-plans/{p["id"]}').json()==p
    assert client.get(f'/api/submissions/{s["id"]}/resolution-plans').json()==[p]
    assert store.get(s['id'])==original
    with TestClient(app) as reopened: assert reopened.get(f'/api/resolution-plans/{p["id"]}').json()==p


def test_manual_outcomes_and_unknown_scope(client):
    s=upload_case(client,'RV-002')
    p=api_plan(client,s).json()
    assert p['status']=='infeasible' and len(p['uncovered_findings'])==1
    assert not p['evidence_complete'] and p['evidence_coverage_percent']==75
    q=api_plan(client,s,allow_manual_review_only=True).json()
    assert q['coverage_percent']==100 and not q['evidence_complete'] and q['status']=='mixed_evidence_and_triage'


def test_overrides_and_audit_transitions(client):
    s=upload_case(client,'RV-003'); p=api_plan(client,s).json()
    aid=p['selected_action_ids'][0]
    q=api_plan(client,s,overrides=[{'action_id':aid,'estimated_effort_minutes':1.5,'actor':'Cost editor','reason':'Local preparation estimate'}]).json()
    assert q['objective_effort_minutes']==1.5 and q['events'][-1]['kind']=='effort_override'
    url=f'/api/resolution-plans/{q["id"]}/actions/{aid}/events'
    assert client.post(url,json={'actor':'R','status':'completed','reason':'Skip steps'}).status_code==409
    for status in ['accepted','requested','completed']:
        result=client.post(url,json={'actor':'R','status':status,'reason':'Local workflow intent'});assert result.status_code==200,result.text
    current=result.json()
    assert [e['new_state'] for e in current['events'] if e['kind']=='action_transition']==['accepted','requested','completed']
    assert client.post(url,json={'actor':'R','status':'accepted','reason':'Terminal'}).status_code==409
    assert store.get(s['id'])==s


def test_stale_plan_on_review_and_catalog(client,monkeypatch,tmp_path):
    s=upload_case(client,'RV-003'); p=api_plan(client,s).json()
    fid=s['findings'][0]['finding_id']
    client.post(f'/api/submissions/{s["id"]}/findings/{fid}/reviews',json={'actor':'R','action':'confirm','note':'Original V1 action'})
    stale=client.get(f'/api/resolution-plans/{p["id"]}').json()
    assert stale['stale'] and stale['status']=='stale' and stale['events'][-1]['kind']=='plan_stale'
    assert len(client.get(f'/api/resolution-plans/{p["id"]}').json()['events'])==2
    assert client.post(f'/api/resolution-plans/{p["id"]}/actions/{p["selected_action_ids"][0]}/events',json={'actor':'R','status':'accepted','reason':'Stale'}).status_code==409
    s=store.get(s['id']); fresh=api_plan(client,s).json();assert not fresh['stale']
    config=load_catalog();config['actions'][0]['minutes']=4
    path=tmp_path/'catalog.json';path.write_text(json.dumps(config));monkeypatch.setenv('RISKVAULT_ACTION_CATALOG',str(path))
    assert client.get(f'/api/resolution-plans/{fresh["id"]}').json()['stale']


def test_plan_validation(client):
    s=upload_case(client,'RV-003')
    assert api_plan(client,s,finding_ids=['not-owned']).status_code==422
    assert api_plan(client,s,actor=' ').status_code==422
    assert api_plan(client,s,source_snapshot='stale').status_code==409
    assert api_plan(client,s,overrides=[{'action_id':'missing','estimated_effort_minutes':0,'actor':'R','reason':'No zero-cost blockers'}]).status_code==422
    assert api_plan(client,s,overrides=[{'action_id':'missing','estimated_effort_minutes':-1,'actor':'R','reason':'Invalid'}]).status_code==422
    assert client.get('/api/resolution-plans/not-owned').status_code==404
    fid=s['findings'][0]['finding_id'];client.post(f'/api/submissions/{s["id"]}/findings/{fid}/reviews',json={'actor':'R','action':'resolve'})
    assert api_plan(client,store.get(s['id'])).status_code==422


def test_simulation_stable_diff_and_side_effect_freedom(client):
    s=upload_case(client,'RV-002');original=copy.deepcopy(s)
    payload={'overlays':[overlay(s)]};url=f'/api/submissions/{s["id"]}/simulate'
    result=client.post(url,json=payload);assert result.status_code==200,result.text
    r=result.json()
    assert [f['field_key'] for f in r['resolved_in_simulation']]==['building_value']
    assert len(r['unchanged'])==3 and not r['newly_introduced'] and not r['changed']
    assert r['hypothetical'] and not r['persisted']
    assert r==client.post(url,json=payload).json()
    assert store.get(s['id'])==original
    assert r['overlays'][0]['original_observed_value']=='45000000'


def test_simulation_one_field_does_not_correct_duplicate_row(client):
    s=upload_case(client,'RV-003');year=overlay(s,'year_built','SOV',2018)
    r=client.post(f'/api/submissions/{s["id"]}/simulate',json={'overlays':[year]}).json()
    # One of the two original blank source cells remains; no global correction.
    assert not any(f['field_key']=='year_built' for f in r['resolved_in_simulation'])
    assert any(f['field_key']=='year_built' for f in r['after'])


@pytest.mark.parametrize('change',[{'scope':'C'},{'record_uid':'another-building'},{'canonical_key':'contents_value'},{'observation_id':'unrelated'},{'currency_or_unit':'USD'},{'valuation_basis':'actual cash value'},{'period':'2020'},{'proposed_normalized_value':'bad'},{'proposed_normalized_value':-1},{'replaces_review_id':'unrelated'}])
def test_invalid_simulations(client,change):
    s=upload_case(client,'RV-002');body=overlay(s);body.update(change)
    assert client.post(f'/api/submissions/{s["id"]}/simulate',json={'overlays':[body]}).status_code==422
    assert store.get(s['id'])==s


def test_current_reviewer_overlay_must_be_explicit(client):
    s=upload_case(client,'RV-002');o=overlay(s);fid=next(f['finding_id'] for f in s['findings'] if f['field_key']=='building_value')
    r=client.post(f'/api/submissions/{s["id"]}/findings/{fid}/reviews',json={'actor':'R','action':'correct','note':'Approved overlay','observation_id':o['observation_id'],'corrected_value':'INR 51000000'}).json()
    assert client.post(f'/api/submissions/{s["id"]}/simulate',json={'overlays':[o]}).status_code==422
    o['replaces_review_id']=r['review_history'][-1]['review_id'];o['proposed_normalized_value']='46000000'
    preview=client.post(f'/api/submissions/{s["id"]}/simulate',json={'overlays':[o]}).json()
    assert any(f['field_key']=='building_value' for f in preview['newly_introduced'])


def action(aid, cost, covers, deps=None):
    return {'id':aid,'estimated_effort_minutes':cost,'finding_ids':covers,'dependencies':deps or [],'eligible':True,'outcome':'verification'}


def oracle(targets,actions):
    best=None
    for count in range(len(actions)+1):
        for subset in itertools.combinations(actions,count):
            ids={a['id'] for a in subset}
            if not all(set(a['dependencies'])<=ids for a in subset): continue
            covered=set().union(*(set(a['finding_ids']) for a in subset)) if subset else set()
            if not set(targets)<=covered:continue
            rank=(sum((Decimal(str(a['estimated_effort_minutes'])) for a in subset),Decimal(0)),len(ids),tuple(sorted(ids)))
            if best is None or rank<best:best=rank
    return best


def test_exact_solver_against_independent_bruteforce():
    rng=random.Random(2710)
    for _ in range(50):
        targets=list('abcd')
        actions=[action(f'a{i}',rng.randrange(0,10),[f for f in targets if rng.random()<.5]) for i in range(7)]
        expected=oracle(targets,actions);actual=solve(targets,actions)
        if expected:
            assert (Decimal(str(actual['objective_effort_minutes'])),len(actual['selected_action_ids']),tuple(actual['selected_action_ids']))==expected
        else: assert not actual['feasible']


def test_dependencies_ties_and_greedy():
    a=[action('a',1,['x'],['b']),action('b',4,[]),action('c',5,['x'])]
    assert solve(['x'],a)['selected_action_ids']==['c'] # equal cost, fewer actions
    assert solve(['x'],[action('a',2,['x']),action('b',2,['x'])])['selected_action_ids']==['a']
    assert not solve(['x'],[action('a',0,['x'],['missing'])])['feasible']
    assert not solve(['x'],[action('a',0,['x'],['b']),action('b',0,[],['a'])])['feasible']
    many=[action(f'a{i:02}',1,[str(i)]) for i in range(21)]
    actual=solve([str(i) for i in range(21)],many)
    assert actual['solver_method'].startswith('greedy') and actual['objective_effort_minutes']==21


def test_missing_evidence_is_not_a_free_blocker(client):
    s=upload_case(client,'RV-003')
    for o in s['observations']:o['evidence_ref']['sha256']='mismatch'
    r=plan(s,[f['finding_id'] for f in s['findings']])
    assert r['status']=='infeasible' and r['objective_effort_minutes']==0 and not r['selected_action_ids']


def test_no_global_claim_identity_or_scope_sharing(client):
    s=upload_case(client,'RV-003');copies=copy.deepcopy(s)
    # An unresolved matcher explicitly remains outside factual verification.
    copies['properties'][0]['match_status']='ambiguous'
    r=plan(copies,[f['finding_id'] for f in copies['findings']])
    assert not r['evidence_complete']


def test_independent_v2_scenarios():
    from backend.tests.evaluate_v2 import evaluate
    result=evaluate()
    assert result['scenario_count']>=20
    assert result['metrics']['failed']==0
    assert result['metrics']['action_eligibility_violations']==0
    assert result['metrics']['maximum_exact_optimality_gap_minutes']==0


@pytest.mark.parametrize('context,first,second',[('policy_number','POLICY-A','POLICY-B'),('currency','INR','USD'),('valuation_basis','replacement cost','actual cash value'),('value_period','2025','2026')])
def test_no_false_shared_schedule_across_contexts(client,context,first,second):
    s=upload_case(client,'RV-003')
    for o in s['observations']:
        if o['canonical_key']=='year_built':o['context'][context]=first
        if o['canonical_key']=='building_id':o['context'][context]=second
    r=plan(s,[f['finding_id'] for f in s['findings']])
    # Each genuine source/context request is distinct even for the same address.
    assert r['feasible'] and r['objective_effort_minutes']==16
    assert len(r['selected_action_ids'])==2


def test_catalog_dependencies_link_only_the_verified_scope(client):
    s=upload_case(client,'RV-002');config=load_catalog()
    for template in config['actions']:
        if template['key']=='request_corrected_sov':template['dependency_templates']=['request_supporting_document']
    targets=[f['finding_id'] for f in s['findings'] if f['field_key']=='building_value']
    actions,_=candidates(s,targets,config)
    schedule=next(a for a in actions if a['template_key']=='request_corrected_sov')
    assert schedule['eligible'] and len(schedule['dependencies'])==1
    assert next(a for a in actions if a['id']==schedule['dependencies'][0])['requirement_key']=='building_valuation_report'


def test_wrong_typed_value_and_reviewed_sprinkler_presence(client):
    s=upload_case(client,'RV-002')
    spr=next(o for o in s['observations'] if o['canonical_key']=='sprinkler_status' and o['context']['document_type']=='APPLICATION')
    fid=next(f['finding_id'] for f in s['findings'] if f['field_key']=='sprinkler_status')
    client.post(f'/api/submissions/{s["id"]}/findings/{fid}/reviews',json={'actor':'R','action':'correct','observation_id':spr['observation_id'],'corrected_value':'Yes'})
    preview=client.post(f'/api/submissions/{s["id"]}/simulate',json={'overlays':[overlay(s)]}).json()
    assert spr['observation_id'] in next(f for f in preview['before'] if f['field_key']=='sprinkler_status')['observation_ids']
    body=overlay(s,'named_insured','APPLICATION',{})
    assert client.post(f'/api/submissions/{s["id"]}/simulate',json={'overlays':[body]}).status_code==422


def test_cancelled_action_requires_regeneration(client):
    s=upload_case(client,'RV-003');p=api_plan(client,s).json();aid=p['selected_action_ids'][0]
    r=client.post(f'/api/resolution-plans/{p["id"]}/actions/{aid}/events',json={'actor':'R','status':'cancelled','reason':'Change verification approach'})
    assert r.status_code==200 and r.json()['stale']
    assert 'cancelled' in r.json()['stale_reason']
    assert store.get(s['id'])==s


def test_identity_split_does_not_collapse_semantic_findings(client):
    s=upload_case(client,'RV-002')
    addresses=[o for o in s['observations'] if o['canonical_key']=='property_address']
    overlays=[{'observation_id':o['observation_id'],'scope':o['scope'],'record_uid':o['record_uid'],'canonical_key':'property_address',
               'proposed_normalized_value':f'{i+1} Separate Hypothetical Road','rationale':'Explore separate source identities only'} for i,o in enumerate(addresses)]
    result=client.post(f'/api/submissions/{s["id"]}/simulate',json={'overlays':overlays})
    assert result.status_code==200,result.text
    ambiguous=[f for f in result.json()['newly_introduced'] if f['rule_id']=='PROPERTY_MATCH_AMBIGUOUS']
    assert len(ambiguous)==3 and len({f['semantic_id'] for f in ambiguous})==3
    assert store.get(s['id'])==s
