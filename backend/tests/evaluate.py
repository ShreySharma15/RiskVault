"""Test-only benchmark: audits gold against sources, then uploads through the API.

Run: python -m backend.tests.evaluate
"""
import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.schema import MONEY, normalize
from backend.tests.test_v1 import BASE, SOURCE, source_observations, upload_case, validate_evidence


def matches_source(source, observation, field):
    ref = observation['evidence_ref']
    if ref['filename'] != source['document']: return False
    if 'cell' in source and (ref['cell_reference'] != source['cell'] or ref['sheet_name'] != source['sheet']): return False
    if source.get('source_hint', '').lower() not in observation['raw_label'].lower(): return False
    if field in MONEY:
        expected = normalize(field, source['value'], observation['raw_label'], observation['context'])[0]
        from decimal import Decimal
        return expected is not None and observation['normalized_value'] is not None and Decimal(expected) == Decimal(observation['normalized_value'])
    return source['value'] == observation['raw_value']


def source_field(expected, source):
    # Declaration evidence may cite a claim identity instead of another declaration.
    return 'claim_number' if expected['field']=='prior_losses_declared' and source['document'].endswith('loss_runs.pdf') else expected['field']


def evaluate():
    gold = json.loads((BASE/'data/golden/expected_findings.json').read_text())
    manifest = json.loads((BASE/'data/golden/file_manifest.json').read_text())
    audit = {'manifest_files':0, 'gold_source_references':0, 'discrepancies':[],
             'notes':['RV-003 E2 and E3 are both blank. Gold groups source-level missingness as one finding; all observations are retained.',
                      'Yes for sprinklers establishes presence only, not full coverage.',
                      'No printed TIV/incurred formula occurs in the supplied documents; arithmetic checks are skipped.',
                      'Gold has no complete field-value reference set, so extraction accuracy is N/A.']}
    for entry in manifest:
        path=BASE/entry['relative_path']
        if hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']: audit['discrepancies'].append(f'Hash mismatch: {entry["relative_path"]}')
        audit['manifest_files']+=1
    with (BASE/'data/golden/expected_findings.csv').open(newline='',encoding='utf-8') as f:
        csv_rows=list(csv.DictReader(f))
    flat=[(s['submission_id'],g) for s in gold['submissions'] for g in s['expected_findings']]
    if len(csv_rows)!=len(flat): audit['discrepancies'].append('CSV/JSON finding count differs')
    for row,(sid,g) in zip(csv_rows,flat):
        if (row['submission_id'],row['finding_type'],row['canonical_field'],json.loads(row['evidence_sources']))!=(sid,g['type'],g['field'],g['sources']):
            audit['discrepancies'].append(f'CSV/JSON reference differs: {sid}/{g["field"]}')
    for case in gold['submissions']:
        raw=source_observations(case['submission_id'])
        for expected in case['expected_findings']:
            for source in expected['sources']:
                field=source_field(expected,source)
                matches=[o for o in raw if o['canonical_key']==field and matches_source(source,o,field)]
                if not matches: audit['discrepancies'].append(f'Unsupported gold reference: {case["submission_id"]}/{source}')
                for o in matches: validate_evidence(case['submission_id'],o)
                audit['gold_source_references']+=1
    reports=[]
    env_before=os.environ.get('RISKVAULT_DATA_DIR')
    try:
        with tempfile.TemporaryDirectory(prefix='riskvault-eval-') as temp:
            os.environ['RISKVAULT_DATA_DIR']=temp
            with TestClient(app) as client:
                for case in gold['submissions']:
                    s=upload_case(client,case['submission_id'])
                    used=set(); false_negatives=[]
                    for expected in case['expected_findings']:
                        found=False
                        for finding in s['findings']:
                            if finding['finding_id'] in used or (finding['finding_type'],finding['field_key'])!=(expected['type'],expected['field']): continue
                            entries=[o for o in s['observations'] if o['observation_id'] in finding['observation_ids']]
                            if all(any(o['canonical_key']==source_field(expected,source) and matches_source(source,o,source_field(expected,source)) for o in entries) for source in expected['sources']):
                                used.add(finding['finding_id']); found=True; break
                        if not found: false_negatives.append({'type':expected['type'],'field':expected['field']})
                    false_positives=[{'type':f['finding_type'],'field':f['field_key'],'rule':f['rule_id']} for f in s['findings'] if f['finding_id'] not in used]
                    valid=0
                    for observation in s['observations']:
                        validate_evidence(case['submission_id'],observation); valid+=1
                    original=s['observations']
                    reviews=0
                    for finding in s['findings']:
                        result=client.post(f'/api/submissions/{s["id"]}/findings/{finding["finding_id"]}/reviews',json={'actor':'Benchmark reviewer','action':'confirm','note':'Evidence checked against original source'})
                        assert result.status_code==200; reviews+=1
                    assert client.get(f'/api/submissions/{s["id"]}').json()['observations']==original
                    reports.append({'submission':case['submission_id'],'observations':len(original),'properties':len(s['properties']),'claims':len(s['claims']),
                        'expected':len(case['expected_findings']),'predicted':len(s['findings']),'tp':len(used),'fp':len(false_positives),'fn':len(false_negatives),
                        'false_positives':false_positives,'false_negatives':false_negatives,'valid_evidence':valid,'reviews_verified':reviews,'completeness':s['completeness'],'arithmetic':s['arithmetic']})
    finally:
        if env_before is None: os.environ.pop('RISKVAULT_DATA_DIR',None)
        else: os.environ['RISKVAULT_DATA_DIR']=env_before
    tp,fp,fn=(sum(r[k] for r in reports) for k in ('tp','fp','fn'))
    precision=tp/(tp+fp) if tp+fp else None; recall=tp/(tp+fn) if tp+fn else None
    return {'audit':audit,'matching_policy':'One-to-one exact finding type + canonical field + every expected source filename, value, XLSX sheet/cell or PDF label hint. Extra sources allowed. Missing repeated rows grouped by document/property/field. Additional findings count as FP pending manual assessment.',
        'submissions':reports,'metrics':{'tp':tp,'fp':fp,'fn':fn,'precision':precision,'recall':recall,'f1':2*precision*recall/(precision+recall) if precision and recall else 0,
            'evidence_valid':sum(r['valid_evidence'] for r in reports),'evidence_total':sum(r['observations'] for r in reports),
            'field_extraction_exact_accuracy':'N/A: no full field-value gold','field_extraction_normalized_accuracy':'N/A: no full field-value gold'},
        'limitations':['Three simplified synthetic submissions only; not an out-of-template benchmark.','Policy/carrier identity is absent in loss runs. Package-insured and reporting-period context support a review finding, not a coverage determination.','Attached SOV is evaluated in proposed submission policy context unless an explicit different period is present.','No OCR, formula evaluation, authentication, encryption at rest, or durable external job worker.']}


if __name__=='__main__':
    result=evaluate()
    target=Path(__file__).resolve().parents[2]/'reports'
    target.mkdir(exist_ok=True)
    (target/'evaluation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'audit':result['audit'],'metrics':result['metrics']},indent=2))
    assert not result['audit']['discrepancies']
    assert result['metrics']['fp']==result['metrics']['fn']==0
