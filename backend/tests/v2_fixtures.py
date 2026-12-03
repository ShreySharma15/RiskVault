"""Materialize independent controlled sources; all citation coordinates are extracted.

These simplified generated sources support planning/simulation tests, not claims
about extraction accuracy or representative insurer documents.
"""
import hashlib
import io
from pathlib import Path

import fitz
from openpyxl import Workbook

from backend.app.document_processing.extract import extract_document
from backend.app.reconcile import reconcile
from backend.app.v2.common import digest
from backend.app.v2.simulation import semantic_findings

LABELS = {'location_id':'Location ID','building_id':'Building ID','property_address':'Property address','occupancy_type':'Occupancy type',
    'year_built':'Year built','building_value':'Building replacement cost','contents_value':'Business personal property','business_income_value':'Business income value',
    'valuation_basis':'Valuation basis','construction_type':'Construction type','building_area_sqft':'Building area','number_of_stories':'Number of stories',
    'roof_update_year':'Roof last updated','sprinkler_status':'Automatic sprinklers','fire_alarm_status':'Fire alarm','fire_protection_class':'Fire protection class'}
HEADERS=['Location ID','Building ID','Property Address','Occupancy','Year Built','Building Value ({currency})','Contents Value ({currency})','Business Income ({currency})','Total Insured Value ({currency})','Valuation Basis','Construction Type','Area (sq ft)','Stories','Sprinklers','Fire Alarm','Fire Protection Class']


def fixture_submission(scenario, folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    docs=[];observations=[]

    def add(kind,name,data):
        path=folder/name;path.write_bytes(data)
        did='DOC-'+digest([scenario['id'],name])[:20]
        d={'document_id':did,'id':did,'submission_id':scenario['id'],'filename':name,'name':name,'document_type':kind,'classification':kind,
           'mime_type':'application/pdf' if kind!='SOV' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
           'size':len(data),'sha256':hashlib.sha256(data).hexdigest(),'uploaded_at':'2026-10-01T00:00:00Z','status':'extracted','error':None}
        docs.append(d)
        parsed=extract_document(d,data)
        for i,o in enumerate(parsed):
            o['observation_id']=f'{did}:OBS:{i}'
            o['evidence_ref']['evidence_id']=f'{did}:EV:{i}'
        observations.extend(parsed)

    def pdf(kind,name,rows):
        with fitz.open() as doc:
            page=doc.new_page(width=760,height=840);y=30
            page.insert_text((35,y),'Independent V2 controlled scenario - not a real insurance document',fontsize=9);y+=24
            for k,v in rows:
                if y>800:page=doc.new_page(width=760,height=840);y=30
                page.insert_text((35,y),str(k),fontsize=9)
                if v is not None:page.insert_text((285,y),str(v),fontsize=9)
                y+=19
            add(kind,name,doc.tobytes())

    insured='V2 Controlled Example Private Limited'
    app=[('Named insured',insured),('Requested effective date','2026-11-01'),('Requested expiration date','2027-10-31'),('Prior losses in past 5 years declared','No')]
    if scenario.get('application_period'):app.append(('Value period',scenario['application_period']))
    inspection=[('Insured name',insured)]
    properties=[]
    conflicts=set(scenario.get('conflicts',[]))
    for i in range(scenario.get('properties',1)):
        currency=scenario.get('second_currency','INR') if i else 'INR'
        v={'location_id':f'L{i+1}','building_id':f'P{i+1}','property_address':f'{101+i} V2 Test Road, Example District 600000',
            'occupancy_type':'Warehousing','year_built':2000,'building_value':100000,'contents_value':20000,'business_income_value':10000,
            'valuation_basis':'Replacement cost','construction_type':'Non-combustible','building_area_sqft':1000,'number_of_stories':1,
            'roof_update_year':2015,'sprinkler_status':'Yes','fire_alarm_status':'Yes','fire_protection_class':'4'}
        for key,value in v.items():
            if key in {'building_value','contents_value','business_income_value'}:value=f'{currency} {value}'
            if key=='building_area_sqft':value=f'{value} sq ft'
            app.append((LABELS[key],value))
        properties.append((v,currency))
        inspection.append(('Inspection date',scenario.get('inspection_date','2026-09-01')))
        for key in ['location_id','building_id','property_address','occupancy_type','year_built','construction_type','building_area_sqft','number_of_stories','roof_update_year','sprinkler_status','fire_alarm_status','fire_protection_class']:
            if scenario.get('ambiguous_property') and key=='building_id':continue
            value=v[key]
            if key in conflicts:
                value={'construction_type':'Frame','sprinkler_status':'No','year_built':2001,'building_area_sqft':2000}.get(key,value)
            if key=='building_area_sqft':value=f'{value} sq ft'
            alias={'occupancy_type':'Observed occupancy','construction_type':'Observed construction','building_area_sqft':'Measured building area','number_of_stories':'Stories','roof_update_year':'Roof update year','sprinkler_status':'Automatic sprinklers observed','fire_alarm_status':'Fire alarm observed'}.get(key,LABELS[key])
            inspection.append((alias,value))
    pdf('APPLICATION','application.pdf',app)
    pdf('INSPECTION','inspection.pdf',inspection)
    # Separate schedules retain explicit currency identity instead of pretending
    # a currency code in one column header applies to unrelated amounts.
    for i,(v,currency) in enumerate(properties):
        currency=scenario.get('sov_currency',currency)
        book=Workbook();sheet=book.active;sheet.title='Locations'
        sheet.append([h.format(currency=currency) for h in HEADERS])
        b=150000 if 'building_value' in conflicts else v['building_value']
        c=30000 if 'contents_value' in conflicts else v['contents_value']
        bi=20000 if 'business_income_value' in conflicts else v['business_income_value']
        row=[v['location_id'],v['building_id'],v['property_address'],v['occupancy_type'],None if scenario.get('missing_year') else 2000,b,c,bi,b+c+bi,scenario.get('sov_basis',v['valuation_basis']),v['construction_type'],1000,1,'Yes','Yes','4']
        sheet.append(row)
        if scenario.get('duplicate'):sheet.append(row)
        meta=book.create_sheet('Read Me');meta.append(['Currency',currency])
        if scenario.get('sov_period'):meta.append(['Value Period',scenario['sov_period']])
        buffer=io.BytesIO();book.save(buffer);book.close();add('SOV',f'schedule-{i+1}.xlsx',buffer.getvalue())
    loss=[('Named insured',insured),('Loss run valued as of','2026-10-01'),('Reporting period','2021-11-01 through 2026-10-01'),('Currency','INR')]
    if scenario.get('loss'):
        if scenario['loss']=='known_context':loss.extend([('Carrier','Controlled Carrier'),('Policy number','TEST-POLICY-1')])
        loss.extend([('Claim number','TEST-CLAIM-1'),('Date of loss','2025-02-09'),('Cause of loss','Fire'),('Claim status','Open'),('Paid amount','INR 100'),('Outstanding reserve','INR 20'),('Total incurred','INR 120')])
    pdf('LOSS_RUN','loss.pdf',loss)
    result=reconcile(observations)
    stable_ids={}
    for p in result['properties']:
        stable_ids[p['property_uid']]='PROP-'+digest([scenario['id'],p['aliases']])[:16]
        p['property_uid']=stable_ids[p['property_uid']]
    for c in result['claims']:
        stable_ids[c['claim_uid']]='CLAIM-'+digest([scenario['id'],c['claim_number'],c['context']])[:16]
        c['claim_uid']=stable_ids[c['claim_uid']]
    for o in result['observations']:o['record_uid']=stable_ids.get(o['record_uid'],o['record_uid'])
    result['findings']=semantic_findings(result['findings'],result['observations'])
    for f in result['findings']:f['status']='open'
    for p in result['properties']+result['claims']:p['submission_id']=scenario['id']
    submission={'id':scenario['id'],'insured_name':insured,'industry':'Controlled property fixture','status':'ready',
        'created_at':'2026-10-01T00:00:00Z','updated_at':'2026-10-01T00:00:00Z','documents':docs,'reviews':[],'events':[],
        'processing':{'status':'ready','progress':100,'stage':'Controlled fixture','error':None},**result}
    # Intentional missing-provenance scenario: do not manufacture a substitute.
    if scenario.get('missing_evidence'):
        for o in submission['observations']:o['evidence_ref']['sha256']=''
    return submission
