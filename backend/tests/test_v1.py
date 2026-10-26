"""Unit and real-upload integration tests. Golden data is imported here only."""
import copy
import hashlib
import io
import json
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from backend.app import store
from backend.app.document_processing.extract import canonical, extract_document, observation, evidence
from backend.app.main import app
from backend.app.reconcile import reconcile
from backend.app.schema import KEYS, normalize

BASE = Path(__file__).resolve().parents[2] / 'RiskVault_Synthetic_Dataset'
SOURCE = BASE / 'data/synthetic/submissions'
KINDS = ['APPLICATION', 'SOV', 'LOSS_RUN', 'INSPECTION']


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('RISKVAULT_DATA_DIR', str(tmp_path / 'store'))
    with TestClient(app) as client:
        yield client


def upload_case(client, case):
    result = client.post('/api/submissions', json={'insured_name': 'Source package'})
    assert result.status_code == 201, result.text
    sid = result.json()['id']
    paths = sorted((SOURCE / case).iterdir())
    response = client.post(f'/api/submissions/{sid}/documents',
        files=[('files', (p.name, p.read_bytes())) for p in paths], data={'document_types': json.dumps(KINDS)})
    assert response.status_code == 200, response.text
    assert client.post(f'/api/submissions/{sid}/process').status_code == 202
    return client.get(f'/api/submissions/{sid}').json()


def source_observations(case):
    observations = []
    for p, kind in zip(sorted((SOURCE / case).iterdir()), KINDS):
        data = p.read_bytes()
        document = {'document_id': p.stem, 'filename': p.name, 'sha256': hashlib.sha256(data).hexdigest(), 'document_type': kind}
        observations.extend(extract_document(document, data))
    return observations


def validate_evidence(case, observation):
    ref = observation['evidence_ref']
    path = SOURCE / case / ref['filename']
    assert hashlib.sha256(path.read_bytes()).hexdigest() == ref['sha256']
    if ref['page_number']:
        with fitz.open(path) as doc:
            assert 1 <= ref['page_number'] <= len(doc)
            page = doc[ref['page_number'] - 1]
            text = page.get_textbox(fitz.Rect(ref['bounding_box'])) if ref['bounding_box'] else page.get_text()
            assert observation['raw_label'] in text or observation['context'].get('label_absent')
            if observation['raw_value'] is not None: assert str(observation['raw_value']) in text
    else:
        book = load_workbook(path, data_only=False)
        try:
            cell = book[ref['sheet_name']][ref['cell_reference']]
            assert cell.value == observation['raw_value']
        finally: book.close()


@pytest.mark.parametrize('case,count,claims', [('RV-001',0,1),('RV-002',4,1),('RV-003',2,0)])
def test_real_upload_pipeline(client, case, count, claims):
    s = upload_case(client, case)
    assert s['status'] == 'ready'
    assert s['processing']['progress'] == 100
    assert len(s['properties']) == 1 and len(s['claims']) == claims
    assert len(s['findings']) == count
    assert all(o['canonical_key'] in KEYS for o in s['observations'])
    for o in s['observations']: validate_evidence(case, o)
    sid = s['id']
    assert client.get(f'/api/submissions/{sid}/fields').json() == s['observations']
    assert len(client.get(f'/api/submissions/{sid}/evidence').json()) == len(s['observations'])
    assert client.get(f'/api/submissions/{sid}/processing-status').json()['status'] == 'ready'
    for d in s['documents']:
        result = client.get(f'/api/submissions/{sid}/documents/{d["document_id"]}')
        assert hashlib.sha256(result.content).hexdigest() == d['sha256']
    assert client.post(f'/api/submissions/{sid}/process').status_code == 409
    assert store.get(sid) == s


@pytest.mark.parametrize('key,raw,label,expected,status,unit', [
    ('building_value','$5.1M','', '5100000.0','normalized','$ (unspecified)'),
    ('building_value','INR 1,200,000','', '1200000','normalized','INR'),
    ('building_value','EUR 10','', '10','normalized','EUR'),
    ('building_value','5,10,000','',None,'unparseable',None),
    ('building_value','12%','',None,'unparseable',None),
    ('requested_effective_date','05/06/2026','',None,'ambiguous',None),
    ('requested_effective_date','2026-02-30','',None,'invalid',None),
    ('year_built','17000','',17000,'invalid',None),
    ('year_built','1999.5','',None,'invalid',None),
    ('building_area_sqft','100 sq m','', '1076.39104167100','normalized','sqft'),
    ('building_area_sqft','100','', '100','ambiguous',None),
    ('prior_losses_declared','No','',False,'normalized',None),
    ('sprinkler_status','Yes','', 'unknown','normalized',None),
    ('fire_alarm_status','Yes','', 'present','normalized',None),
    ('year_built',None,'',None,'absent',None),
    ('year_built','N/A','',None,'not_applicable',None),
    ('year_built','unreadable','',None,'unreadable',None),
])
def test_normalization(key,raw,label,expected,status,unit):
    assert normalize(key,raw,label) == (expected,status,unit)


def test_schema_and_aliases():
    assert len(KEYS) == len(set(KEYS)) == 30
    assert canonical('Building Value (INR)','SOV') == 'building_value'
    assert canonical('Building Limit','APPLICATION') is None
    assert normalize('named_insured','Aster Private Limited')[0] == normalize('named_insured','ASTER PVT. LTD.')[0]
    assert normalize('property_address','12 Estate Road')[0] == normalize('property_address','12 est. rd.')[0]
    assert normalize('requested_effective_date','05/06/2026',context={'date_locale':'US'})[0] == '2026-05-06'


@pytest.mark.parametrize('mutation', ['currency','basis','period','building','stale'])
def test_no_false_property_conflict(mutation):
    obs = source_observations('RV-002')
    for o in obs:
        if o['context']['document_type'] == 'SOV':
            if mutation == 'currency' and o['canonical_key'] == 'building_value': o['currency_or_unit'] = 'USD'
            if mutation == 'basis' and o['canonical_key'] == 'valuation_basis': o['normalized_value'] = 'actual cash value'
            if mutation == 'period': o['context']['value_period'] = '2025'
            if mutation == 'building' and o['canonical_key'] == 'building_id': o['normalized_value'] = 'OTHER-BUILDING'
        if mutation == 'period' and o['context']['document_type'] == 'APPLICATION': o['context']['value_period'] = '2026'
        if mutation == 'stale' and o['canonical_key'] == 'inspection_date': o['normalized_value'] = '2022-01-01'
    findings = reconcile(obs)['findings']
    key = 'sprinkler_status' if mutation=='stale' else 'building_value'
    assert not any(f['field_key']==key and f['finding_type']=='conflict' for f in findings)


def test_missing_lookback_is_ambiguous():
    obs = source_observations('RV-002')
    for o in obs:
        if o['canonical_key'] == 'prior_losses_declared': o['context'].pop('lookback_years')
    assert any(f['finding_type']=='ambiguous' and f['field_key']=='prior_losses_declared' for f in reconcile(obs)['findings'])


def test_claim_identity_context():
    obs = [o for o in source_observations('RV-001') if o['scope']=='C']
    extra = copy.deepcopy(obs)
    for o in extra:
        o['record_uid'] += ':other'
        o['document_id'] = 'other-document'
        o['observation_id'] += ':other'
    assert not any(f['rule_id']=='DUPLICATE_CLAIM' for f in reconcile(obs+extra)['findings'])
    obs = [o for o in source_observations('RV-001') if o['scope']=='C']
    extra = copy.deepcopy(obs)
    for o in extra: o['record_uid'] += ':other'; o['observation_id'] += ':other'
    assert any(f['rule_id']=='DUPLICATE_CLAIM' for f in reconcile(obs+extra)['findings'])


def test_arithmetic_requires_definition():
    obs = source_observations('RV-001')
    for o in obs:
        if o['canonical_key']=='total_incurred': o['normalized_value']='1'
    assert not any(f['rule_id']=='CLAIM_INCURRED_MISMATCH' for f in reconcile(copy.deepcopy(obs))['findings'])
    for o in obs:
        if o['scope']=='C': o['context']['incurred_definition']='paid + reserve'
    assert any(f['rule_id']=='CLAIM_INCURRED_MISMATCH' for f in reconcile(obs)['findings'])


def test_review_actions_preserve_originals(client):
    s = upload_case(client,'RV-002')
    finding = next(f for f in s['findings'] if f['field_key']=='building_value')
    url=f'/api/submissions/{s["id"]}/findings/{finding["finding_id"]}/reviews'
    for action in ['confirm','dismiss','correct','resolve','request_information']:
        body={'actor':'Test reviewer','action':action,'note':f'Test {action}'}
        if action=='correct': body.update(observation_id=finding['observation_ids'][0], corrected_value='INR 51000000')
        assert client.post(url,json=body).status_code==200
    updated=client.get(f'/api/submissions/{s["id"]}').json()
    assert updated['observations']==s['observations']
    assert len(updated['reviews'])==5
    assert updated['findings'][0]['status']=='information_requested'
    assert updated['reviews'][2]['normalized_corrected_value']=='51000000'
    assert client.post(url,json={'actor':'R','action':'correct','corrected_value':'bad','observation_id':finding['observation_ids'][0]}).status_code==422
    assert client.post(url,json={'actor':'R','action':'correct','corrected_value':'1','observation_id':'unrelated'}).status_code==422


def test_validation_and_safe_paths(client):
    assert client.post('/api/submissions',json={'insured_name':' '}).status_code==422
    sid=client.post('/api/submissions',json={'insured_name':'Test'}).json()['id']
    url=f'/api/submissions/{sid}/documents'
    assert client.post(f'/api/submissions/{sid}/process').status_code==422
    assert client.post(url,files=[('files',('evil.exe',b'abc'))],data={'document_types':'["APPLICATION"]'}).status_code==415
    assert client.post(url,files=[('files',('fake.pdf',b'abc'))],data={'document_types':'["APPLICATION"]'}).status_code==415
    assert client.post(url,files=[('files',('empty.pdf',b''))],data={'document_types':'["APPLICATION"]'}).status_code==400
    assert client.post(url,files=[('files',('a.pdf',b'%PDF-abc'))],data={'document_types':'not-json'}).status_code==422
    data=next((SOURCE/'RV-001').glob('*application.pdf')).read_bytes()
    assert client.post(url,files=[('files',('../../outside.pdf',data))],data={'document_types':'["APPLICATION"]'}).status_code==200
    s=client.get(f'/api/submissions/{sid}').json()
    assert s['documents'][0]['filename']=='outside.pdf'
    assert all(p.name.startswith(('DOC-','riskvault')) for p in store.root().iterdir())
    assert client.post(url,files=[('files',('a.pdf',data))],data={'document_types':'["APPLICATION"]'}).status_code==409
    assert client.get(f'/api/submissions/{sid}/documents/not-owned').status_code==404
    assert client.get('/api/submissions/missing').status_code==404
    assert client.post('/api/demo/load').status_code==410


def test_pdf_unreadable_and_workbook_formula():
    doc={'document_id':'D','filename':'scan.pdf','document_type':'APPLICATION','sha256':'abc'}
    with fitz.open() as pdf:
        pdf.new_page(); data=pdf.tobytes()
    with pytest.raises(ValueError,match='No readable PDF text'): extract_document(doc,data)
    book=Workbook(); sheet=book.active; sheet.title='Locations'
    sheet.append(['Property Address','Building ID','Year Built']);sheet.append(['1 Test Road','A','=2000+1'])
    buffer=io.BytesIO();book.save(buffer);book.close()
    doc.update(document_type='SOV',filename='sov.xlsx')
    obs=extract_document(doc,buffer.getvalue())
    year=next(o for o in obs if o['canonical_key']=='year_built')
    assert year['raw_value']=='=2000+1' and year['extraction_status']=='unreadable'


def test_failed_document_is_visible(client):
    sid=client.post('/api/submissions',json={'insured_name':'Partial'}).json()['id']
    paths=sorted((SOURCE/'RV-001').iterdir())
    files=[('files',(p.name,b'%PDF-broken' if k=='INSPECTION' else p.read_bytes())) for p,k in zip(paths,KINDS)]
    assert client.post(f'/api/submissions/{sid}/documents',files=files,data={'document_types':json.dumps(KINDS)}).status_code==200
    client.post(f'/api/submissions/{sid}/process')
    s=client.get(f'/api/submissions/{sid}').json()
    assert s['status']=='partial' and s['processing']['error']
    assert s['documents'][-1]['status']=='failed' and s['documents'][-1]['error']


def test_persistence_across_clients(client):
    s=upload_case(client,'RV-001')
    with TestClient(app) as other: assert other.get(f'/api/submissions/{s["id"]}').json()==s


def test_production_does_not_read_gold():
    for path in (Path(__file__).resolve().parents[1]/'app').rglob('*.py'):
        text=path.read_text()
        assert 'expected_findings' not in text and 'data/golden' not in text


def test_identity_and_policy_date_rules():
    obs=source_observations('RV-001')
    for o in obs:
        if o['canonical_key']=='named_insured' and o['context']['document_type']=='INSPECTION': o['normalized_value']='another legal entity'
        if o['canonical_key']=='requested_expiration_date': o['normalized_value']='2026-01-01'
        if o['canonical_key']=='year_built' and o['context']['document_type']=='INSPECTION': o['normalized_value']=2000
    result=reconcile(obs)
    assert {'IDENTITY_MISMATCH','POLICY_DATE_INVALID'}.issubset({f['rule_id'] for f in result['findings']})
    assert not any(f['rule_id']=='PROPERTY_FIELD_CONFLICT' for f in result['findings'])


def test_tiv_arithmetic_and_currency_guard():
    obs=source_observations('RV-001')
    for o in obs:
        if o['context']['document_type']=='SOV':
            o['context']['tiv_definition']='building + contents + business income'
            if o['canonical_key']=='total_insured_value': o['normalized_value']='1'
    result=reconcile(copy.deepcopy(obs))
    assert result['arithmetic']['tiv_checked']==1
    assert any(f['rule_id']=='TIV_COMPONENT_MISMATCH' for f in result['findings'])
    for o in obs:
        if o['canonical_key']=='total_insured_value': o['currency_or_unit']='USD'
    assert reconcile(obs)['arithmetic']['tiv_checked']==0


def test_category_mismatch_and_upload_atomicity(client):
    doc={'document_id':'D','filename':'a.pdf','document_type':'INSPECTION','sha256':'abc'}
    with pytest.raises(ValueError,match='assigned category'):
        extract_document(doc,next((SOURCE/'RV-001').glob('*application.pdf')).read_bytes())
    sid=client.post('/api/submissions',json={'insured_name':'Atomic upload'}).json()['id']
    good=next((SOURCE/'RV-001').glob('*application.pdf')).read_bytes()
    response=client.post(f'/api/submissions/{sid}/documents',files=[('files',('app.pdf',good)),('files',('sov.xlsx',b'invalid'))],data={'document_types':'["APPLICATION","SOV"]'})
    assert response.status_code==415
    assert client.get(f'/api/submissions/{sid}').json()['documents']==[]
    assert not list(store.root().glob('DOC-*'))


def test_upload_size_limit(client,monkeypatch):
    from backend.app import main
    monkeypatch.setattr(main,'MAX_BYTES',10)
    sid=client.post('/api/submissions',json={'insured_name':'Size limit'}).json()['id']
    result=client.post(f'/api/submissions/{sid}/documents',files=[('files',('app.pdf',b'%PDF-'+b'x'*20))],data={'document_types':'["APPLICATION"]'})
    assert result.status_code==413


def test_workbook_printed_definition_is_read_with_provenance():
    book=Workbook();sheet=book.active;sheet.title='Locations'
    sheet.append(['Property Address','Building ID','Building Value (INR)','Contents Value (INR)','Business Income (INR)','Total Insured Value (INR)'])
    sheet.append(['1 Test Road','A',100,20,30,999])
    definitions=book.create_sheet('Read Me');definitions.append(['TIV Definition','building + contents + business income'])
    buffer=io.BytesIO();book.save(buffer);book.close()
    doc={'document_id':'D','filename':'sov.xlsx','document_type':'SOV','sha256':'abc'}
    observations=extract_document(doc,buffer.getvalue())
    assert observations[0]['context']['definition_evidence']['tiv_definition']['cell_reference']=='B1'
    assert reconcile(observations)['arithmetic']['tiv_checked']==1


def test_optional_inspection_insured_is_not_required():
    observations=source_observations('RV-001')
    optional=next(o for o in observations if o['canonical_key']=='named_insured' and o['context']['document_type']=='INSPECTION')
    optional.update(raw_value=None,normalized_value=None,extraction_status='absent',normalization_status='absent')
    result=reconcile(observations)
    assert not any(f['finding_type']=='missing' for f in result['findings'])
    assert result['completeness']['present']==result['completeness']['required']==58


def test_money_correction_retains_source_currency(client):
    s=upload_case(client,'RV-002')
    finding=next(f for f in s['findings'] if f['field_key']=='building_value')
    obs=next(o for o in s['observations'] if o['observation_id'] in finding['observation_ids'] and o['context']['document_type']=='APPLICATION')
    response=client.post(f'/api/submissions/{s["id"]}/findings/{finding["finding_id"]}/reviews',json={'actor':'R','action':'correct','note':'Typed amount retains source currency','observation_id':obs['observation_id'],'corrected_value':'51000000'})
    assert response.status_code==200
    assert response.json()['review_history'][-1]['currency_or_unit']=='INR'
