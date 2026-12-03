# Appendix A — RiskVault Implementation Code

Source excerpts are copied verbatim from the current repository; line ranges are inclusive and refer to physical source lines. Extracts retain their existing indentation and formatting and may depend on surrounding code.


### A.1 — Backend API


**Document upload endpoint**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/main.py`\
**Lines:** `112–135`
```python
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
```

**Purpose:** Accepts multipart documents, validates unique categories and file extensions, enforces upload size limits, and checks PDF/XLSX signatures.


**Processing and findings endpoints**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/main.py`\
**Lines:** `213–236`
```python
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
```

**Purpose:** Queues the four-document package for background processing and exposes processing status, extracted fields, and stored reconciliation findings.


**Actual extraction-to-reconciliation workflow**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/main.py`\
**Lines:** `173–192`
```python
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
```

**Purpose:** Reads stored documents, verifies upload hashes, extracts observations, retains individual parsing errors, and reconciles the resulting source data.


### A.2 — Extraction and Normalization


**PDF text and source-location extraction**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/document_processing/extract.py`\
**Lines:** `87–106`
```python
def parse_pdf(document, data):
    kind = document['document_type']
    result, pairs, all_text = [], [], ''
    try:
        with fitz.open(stream=data, filetype='pdf') as pdf:
            if pdf.needs_pass: raise ValueError('Password-protected PDF is unsupported')
            if len(pdf) > 250: raise ValueError('PDF exceeds 250-page processing limit')
            for n, page in enumerate(pdf, 1):
                all_text += page.get_text() + '\n'
                for group in pdf_rows(page):
                    label, box = group[0]
                    raw = ' '.join(item[0] for item in group[1:]) or None
                    if ':' in label and canonical(label.split(':', 1)[0], kind):
                        label, raw = label.split(':', 1)
                        raw = raw.strip()
                    if canonical(label, kind) or token(label) in {'reporting period', 'currency', 'carrier', 'policy number', 'value period', 'incurred definition', 'tiv definition'}:
                        union = [min(x[1][0] for x in group), min(x[1][1] for x in group), max(x[1][2] for x in group), max(x[1][3] for x in group)]
                        pairs.append((label, raw, evidence(document, ' | '.join(x[0] for x in group), page_number=n, bounding_box=union)))
    except (fitz.FileDataError, RuntimeError) as exc:
        raise ValueError('PDF cannot be read as a text document') from exc
```

**Purpose:** Extracts recognized PDF label/value rows with their real page numbers, bounding boxes, and source snippets.


**XLSX cell extraction**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/document_processing/extract.py`\
**Lines:** `164–183`
```python
        headers = next(sheet.iter_rows(min_row=1, max_row=1))
        columns = [(i, str(c.value), canonical(str(c.value), 'SOV')) for i, c in enumerate(headers) if c.value]
        columns = [col for col in columns if col[2]]
        if not {'property_address', 'building_id'}.issubset({c[2] for c in columns}): raise ValueError('Unsupported SOV headers: property address and building ID are required')
        result = []
        for row_number, row in enumerate(sheet.iter_rows(min_row=2, max_col=len(headers)), 2):
            if row_number > 10001 or len(row) > 100: raise ValueError('SOV exceeds processing limits')
            if not any(cell.value is not None for cell in row): continue
            for i, label, key in columns:
                cell, raw = row[i], row[i].value
                ref = evidence(document, f'{label} | {raw if raw is not None else "[blank]"}', sheet_name=sheet.title, cell_reference=f'{headers[i].column_letter}{row_number}')
                ctx = {**metadata, 'document_type': 'SOV', 'template': 'locations_v1', 'required': True, 'source_row': row_number}
                record = f"{document['document_id']}:P:{row_number}" if key in PROPERTY_KEYS else 'submission'
                item = observation(document, key, label, raw, record, ref, ctx)
                if cell.data_type == 'f':
                    item.update(normalized_value=None, normalization_status='unparseable', extraction_status='unreadable')
                    item['context']['formula_not_evaluated'] = True
                result.append(item)
        if not result: raise ValueError('SOV contains no property records')
        return result
```

**Purpose:** Maps recognized worksheet headers to canonical fields, retains cell evidence and blanks, and marks formulas unreadable instead of inventing calculated values.


**Document-specific canonical aliases**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/document_processing/extract.py`\
**Lines:** `17–36`
```python
COMMON = {'named insured': 'named_insured', 'insured name': 'named_insured',
    'location id': 'location_id', 'building id': 'building_id', 'property address': 'property_address',
    'year built': 'year_built', 'valuation basis': 'valuation_basis', 'construction type': 'construction_type', 'fire protection class': 'fire_protection_class'}
ALIASES = {
    'APPLICATION': {**COMMON, 'requested effective date': 'requested_effective_date', 'requested expiration date': 'requested_expiration_date',
        'prior losses in past 5 years declared': 'prior_losses_declared', 'prior losses declared': 'prior_losses_declared',
        'occupancy type': 'occupancy_type', 'building replacement cost': 'building_value', 'building value': 'building_value',
        'business personal property': 'contents_value', 'contents value': 'contents_value', 'business income value': 'business_income_value',
        'total insured value': 'total_insured_value', 'building area': 'building_area_sqft', 'number of stories': 'number_of_stories',
        'roof last updated': 'roof_update_year', 'automatic sprinklers': 'sprinkler_status', 'fire alarm': 'fire_alarm_status'},
    'SOV': {**COMMON, 'occupancy': 'occupancy_type', 'building value': 'building_value', 'contents value': 'contents_value',
        'business income': 'business_income_value', 'total insured value': 'total_insured_value', 'area': 'building_area_sqft',
        'stories': 'number_of_stories', 'sprinklers': 'sprinkler_status', 'fire alarm': 'fire_alarm_status', 'roof update year': 'roof_update_year'},
    'LOSS_RUN': {'named insured': 'named_insured', 'loss run valued as of': 'loss_run_valuation_date', 'valuation date': 'loss_run_valuation_date',
        'claim number': 'claim_number', 'date of loss': 'date_of_loss', 'cause of loss': 'cause_of_loss', 'claim status': 'claim_status',
        'paid amount': 'paid_amount', 'outstanding reserve': 'outstanding_reserve', 'total incurred': 'total_incurred'},
    'INSPECTION': {**COMMON, 'inspection date': 'inspection_date', 'observed occupancy': 'occupancy_type', 'occupancy type': 'occupancy_type',
        'observed construction': 'construction_type', 'measured building area': 'building_area_sqft', 'stories': 'number_of_stories',
        'roof update year': 'roof_update_year', 'automatic sprinklers observed': 'sprinkler_status', 'fire alarm observed': 'fire_alarm_status'},
}
```

**Purpose:** Maps supported application, SOV, loss-run, and inspection labels onto the shared canonical business field names.


**Canonical lookup and normalized observation construction**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/document_processing/extract.py`\
**Lines:** `47–70`
```python
def canonical(label, kind):
    return ALIASES[kind].get(token(re.sub(r'\([^)]*\)', '', label)))


def evidence(document, snippet, **locator):
    return EvidenceRef(evidence_id=uid('EV'), document_id=document['document_id'], filename=document['filename'],
                       sha256=document['sha256'], snippet=snippet, **locator)


def observation(document, key, label, raw, record, ref, context):
    ctx = dict(context)
    if key == 'sprinkler_status':
        ctx['presence'] = True if token(raw) in {'yes', 'present', 'partial', 'full', '100'} else False if token(raw) in {'no', 'none'} else None
    if key == 'building_value': ctx['value_semantics'] = 'replacement_cost' if 'replacement cost' in token(label) else 'insured_value'
    if key == 'prior_losses_declared':
        match = re.search(r'past (\d+) years', label, re.I)
        if match: ctx['lookback_years'] = int(match[1])
    val, status, unit = normalize(key, raw, label, ctx)
    return Observation(observation_id=uid('OBS'), document_id=document['document_id'],
        scope='P' if key in PROPERTY_KEYS else 'C' if key in CLAIM_KEYS else 'S', record_uid=record,
        canonical_key=key, raw_label=label, raw_value=raw.isoformat() if hasattr(raw, 'isoformat') else raw,
        normalized_value=val, value_type=value_type(key), currency_or_unit=unit,
        extraction_status=status if status in {'absent', 'unreadable', 'not_applicable'} else 'present',
        normalization_status=status, evidence_ref=ref, context=ctx).model_dump(mode='json')
```

**Purpose:** Resolves canonical labels and constructs observations that retain raw values, normalized values, status, context, and evidence.


**Numeric, currency, and area normalization**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/schema.py`\
**Lines:** `180–200`
```python
    if key in MONEY | INTS | {'building_area_sqft'}:
        currencies = {c for c in ['INR', 'USD', 'EUR', 'GBP', 'CAD', 'AUD'] if re.search(r'\b'+c+r'\b', text+' '+label, re.I)}
        if len(currencies) > 1: return None, 'ambiguous', None
        currency = next(iter(currencies), ctx.get('currency'))
        if '₹' in text: currency = 'INR'
        if '€' in text: currency = 'EUR'
        if '£' in text: currency = 'GBP'
        if '$' in text and not currency: currency = '$ (unspecified)'
        cleaned = re.sub(r'(?i)\b(INR|USD|EUR|GBP|CAD|AUD)\b|[₹$€£]', '', text).strip()
        unit = currency if key in MONEY else None
        if key == 'building_area_sqft':
            area_text = (text+' '+label).lower()
            if re.search(r'sq\s*(ft|feet)|sqft|ft²', area_text): unit = 'sqft'
            elif re.search(r'sq\s*m\b|m²|sqm', area_text): unit = 'sqm'
            else: unit = ctx.get('area_unit')
            cleaned = re.sub(r'(?i)\s*(sq\s*(ft|feet|m)|sqft|sqm|ft²|m²)\s*', '', cleaned).strip()
        match = re.fullmatch(r'(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*([KMB])?', cleaned, re.I)
        if not match: return None, 'unparseable', unit
        try:
            number = Decimal(match[1].replace(',', '')) * {'': Decimal(1), 'K': Decimal(1000), 'M': Decimal(1000000), 'B': Decimal(1000000000)}[(match[2] or '').upper()]
            if number < 0: return str(number), 'invalid', unit
```

**Purpose:** Identifies currency and area units and uses Decimal arithmetic to parse numeric values and K/M/B multipliers while retaining invalid or ambiguous outcomes.


### A.3 — Reconciliation Rules


**Property identity matching**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/reconcile.py`\
**Lines:** `36–58`
```python
    named_sources = {o['document_id']: o['normalized_value'] for o in observations if o['canonical_key'] == 'named_insured' and usable(o)}
    applicant = next((o['normalized_value'] for o in observations if o['canonical_key'] == 'named_insured' and o['context'].get('document_type') == 'APPLICATION' and usable(o)), None)
    source_properties = grouped([o for o in observations if o['scope'] == 'P'], 'record_uid')
    identities, seen_rows = {}, {}
    for source_uid, items in source_properties.items():
        v = values(items)
        address, building = v.get('property_address'), v.get('building_id')
        insured = named_sources.get(items[0]['document_id'], applicant)
        identity = (insured, address, building) if address and building else None
        if identity and identity in identities:
            prop = identities[identity]
        else:
            prop = {'property_uid': uid('P'), 'aliases': [], 'observation_ids': [], 'match_status': 'matched' if identity else 'ambiguous'}
            properties.append(prop)
            if identity: identities[identity] = prop
        prop['aliases'].append({'document_id': items[0]['document_id'], 'source_record_uid': source_uid,
                                'location_id': v.get('location_id'), 'building_id': building, 'property_address': address})
        for item in items:
            item['context']['source_record_uid'] = source_uid
            item['record_uid'] = prop['property_uid']
            prop['observation_ids'].append(item['observation_id'])
            item['context']['valuation_basis'] = v.get('valuation_basis')
            item['effective_or_observation_date'] = v.get('inspection_date') or item.get('effective_or_observation_date')
```

**Purpose:** Matches property observations using normalized insured, physical address, and building ID while retaining source aliases and record provenance.


**Claim identity and duplicate detection**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/reconcile.py`\
**Lines:** `76–92`
```python
    source_claims = grouped([o for o in observations if o['scope'] == 'C'], 'record_uid')
    claim_ids = {}
    for source_uid, items in source_claims.items():
        v, ctx = values(items), items[0]['context']
        carrier, policy = ctx.get('carrier'), ctx.get('policy_number')
        namespace = (carrier, policy) if carrier and policy else (items[0]['document_id'],)
        identity = (*namespace, v.get('claim_number'))
        claim = {'claim_uid': uid('CL'), 'claim_number': v.get('claim_number'), 'property_uid': None,
                 'context': {'carrier': carrier, 'policy_number': policy, 'identity_scope': 'carrier_policy' if carrier and policy else 'source_document'}, 'observation_ids': []}
        claims.append(claim)
        for o in items:
            o['context']['source_record_uid'] = source_uid
            o['record_uid'] = claim['claim_uid']
            claim['observation_ids'].append(o['observation_id'])
        if v.get('claim_number') and identity in claim_ids:
            add('DUPLICATE_CLAIM', 'duplicate', 'claim_number', [o for o in claim_ids[identity] + items if o['canonical_key'] == 'claim_number'], 'Repeated claim number within the same carrier/policy or single source-document context.')
        claim_ids[identity] = items
```

**Purpose:** Namespaces claim numbers by carrier/policy when available or by source document otherwise, and flags repeated claims without inventing a property association.


**Context-aware comparison guards**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/reconcile.py`\
**Lines:** `113–129`
```python
    def comparable(a, b):
        key = a['canonical_key']
        if key in MONEY:
            ca, cb = a['currency_or_unit'], b['currency_or_unit']
            if not ca or ca != cb or 'unspecified' in ca: return False
            ba, bb = a['context'].get('valuation_basis'), b['context'].get('valuation_basis')
            if not ba or ba != bb: return False
        if key == 'building_area_sqft' and a['currency_or_unit'] != b['currency_or_unit']: return False
        pa, pb = a['context'].get('value_period'), b['context'].get('value_period')
        if pa and pb and pa != pb: return False
        # Physical observations may change. A year is the configured stale boundary.
        dates = [x['effective_or_observation_date'] or (effective['normalized_value'] if effective else None) for x in (a, b)]
        if key not in {'year_built', 'location_id', 'building_id', 'property_address'} and all(dates):
            if abs((date.fromisoformat(dates[0]) - date.fromisoformat(dates[1])).days) > 365: return False
        if key == 'fire_protection_class':
            if a['context'].get('protection_scheme') != b['context'].get('protection_scheme'): return False
        return True
```

**Purpose:** Allows comparisons only when monetary currency/basis, area units, explicit periods, relevant observation dates, and protection schemes are compatible.


**Conflict finding generation**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/reconcile.py`\
**Lines:** `143–155`
```python
    for prop in properties:
        items = [o for o in observations if o['record_uid'] == prop['property_uid'] and usable(o)]
        if prop['match_status'] == 'ambiguous': continue
        for key, entries in grouped(items, 'canonical_key').items():
            if key in {'location_id', 'building_id', 'inspection_date'}: continue
            differing = []
            for i, a in enumerate(entries):
                for b in entries[i + 1:]:
                    if comparable(a, b) and different(a, b):
                        for item in (a, b):
                            if item not in differing: differing.append(item)
            if differing:
                add('PROPERTY_FIELD_CONFLICT', 'conflict', key, differing, 'Comparable observations differ for the matched address and building. Attached schedules use the submission policy context unless a distinct period is stated. Inspection differences require review and may reflect changed conditions.')
```

**Purpose:** Evaluates comparable observations for each reliably matched property and emits evidence-linked PROPERTY_FIELD_CONFLICT findings when values differ.


### A.4 — Verification Planner


**Versioned verification action catalog and effort assumptions**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/action_catalog.json`\
**Lines:** `1–18`
```json
{
  "version": "2.0.0",
  "objective_unit": "estimated active reviewer-minutes",
  "assumptions": [
    "Efforts are configurable illustrative assumptions, not measured durations, prices, waiting times or SLAs.",
    "Coverage is an opportunity to acquire verification evidence, never guaranteed factual resolution.",
    "Manual review covers triage only and is excluded unless explicitly enabled.",
    "Requests record local intent only; no external communication is sent."
  ],
  "actions": [
    {"key":"confirm_application_field","minutes":3,"description":"Obtain applicant confirmation of a low-complexity application declaration.","dependency_templates":[]},
    {"key":"request_corrected_sov","minutes":8,"description":"Prepare and review a corrected schedule for the identified building and context.","dependency_templates":[]},
    {"key":"request_updated_inspection","minutes":15,"description":"Prepare and review a current independent inspection for the identified building.","dependency_templates":[]},
    {"key":"request_loss_run_clarification","minutes":10,"description":"Obtain clarification within established carrier, policy, claim and lookback context.","dependency_templates":[]},
    {"key":"request_supporting_document","minutes":7,"description":"Obtain the explicitly specified credible evidence package for this field and entity.","dependency_templates":[]},
    {"key":"manual_underwriter_review","minutes":12,"description":"Human triage of unresolved context; does not establish factual verification.","dependency_templates":[]}
  ]
}
```

**Purpose:** Defines the six supported verification/triage templates and their illustrative estimated active reviewer-minute costs, rather than financial prices or measured durations.


**Provenance and property-scope eligibility checks**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/planning.py`\
**Lines:** `79–101`
```python
    for fid in finding_ids:
        if fid not in findings: raise ValueError('Selected finding does not belong to this submission')
        finding = findings[fid]
        if not unresolved(finding): raise ValueError('Select unresolved findings only')
        refs = [observations[oid] for oid in finding['observation_ids'] if oid in observations]
        reason = []
        if not refs or len(refs) != len(finding['observation_ids']) or not all(has_evidence(o) for o in refs): reason.append('Source provenance is missing or does not match stored document metadata')
        key, rule = finding['field_key'], finding['rule_id']
        record_ids = sorted({o['record_uid'] for o in refs})
        scope = {'submission_id': submission['id'], 'record_ids': record_ids, 'insured': insureds,
                 'policy_period': policy_period, 'kind': 'finding', 'finding_id': fid}
        related = refs
        property_ids = sorted({o['record_uid'] for o in refs if o['scope'] == 'P'})
        property_context = refs and len(property_ids) == 1 and not any(o['scope'] == 'C' for o in refs) and (all(o['scope'] == 'P' for o in refs) or rule == 'DATE_CONTEXT_WARNING')
        if property_context:
            record = properties.get(property_ids[0])
            related = [o for o in observations.values() if o['record_uid'] == property_ids[0]]
            if not record or record.get('match_status') != 'matched': reason.append('Property identity is not reliably matched')
            identity = {o['canonical_key']: o['normalized_value'] for o in related if o['canonical_key'] in {'property_address', 'building_id'} and o['normalization_status'] == 'normalized'}
            if not identity.get('property_address') or not identity.get('building_id'): reason.append('Physical address and building identity are required')
            if len(insureds) != 1: reason.append('Insured identity is missing or inconsistent')
            periods = sorted({str(o['context']['value_period']) for o in refs if o['context'].get('value_period')})
            if len(periods) > 1: reason.append('Different source periods cannot share a verification action')
```

**Purpose:** Restricts candidate actions to unresolved findings with valid source provenance, reliably matched property identity, consistent insured identity, and compatible explicit periods.


**Monetary eligibility guards**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/planning.py`\
**Lines:** `113–122`
```python
            if not periods and not all(policy_period):
                # Scope remains per finding if the package's reporting context is unknown.
                scope['context_limited_finding_id'] = fid
            if key in MONEY:
                ref_currencies = {o.get('currency_or_unit') for o in refs if o['canonical_key'] in MONEY}
                ref_bases = {o['context'].get('valuation_basis') for o in refs if o['canonical_key'] in MONEY}
                if len(ref_currencies) != 1 or None in ref_currencies or any('unspecified' in str(c) for c in ref_currencies): reason.append('Known equal currency is required for monetary verification')
                if len(ref_bases) != 1 or None in ref_bases: reason.append('Known equal valuation basis is required for monetary verification')
        elif rule not in {'LOSS_DECLARATION_MISMATCH', 'DUPLICATE_CLAIM', 'CLAIM_INCURRED_MISMATCH', 'POLICY_DATE_INVALID', 'IDENTITY_MISMATCH'} and any(o['scope'] == 'P' for o in refs):
            reason.append('Multiple or unrelated entities require human identity verification')
```

**Purpose:** Blocks monetary verification actions when the referenced observations do not establish a known equal currency and valuation basis.


**Effort objective, tie-breaking, and exact-solver threshold**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/solver.py`\
**Lines:** `28–41`
```python
    def rank(selected):
        return (sum((Decimal(str(catalog[key]['estimated_effort_minutes'])) for key in selected), Decimal(0)), len(selected), tuple(sorted(selected)))

    def mask_of(selected):
        result = 0
        for key in selected: result |= masks[key]
        return result

    exact = len(available) <= 20 and len(targets) <= 30
    selected = frozenset()
    visited = 0
    if exact and goal:
        best = None
        seen = set()
```

**Purpose:** Ranks action sets by Decimal total reviewer effort, then action count and stable IDs, and selects exact search only for at most 20 admissible actions and 30 targets.


**Minimum-effort branch-and-bound search**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/solver.py`\
**Lines:** `43–59`
```python
        def search(current, mask):
            nonlocal best, visited
            if current in seen: return
            seen.add(current); visited += 1
            current_rank = rank(current)
            if mask == goal:
                if best is None or current_rank < rank(best): best = current
                return
            if best is not None and current_rank[:2] >= rank(best)[:2]: return
            remaining = [f for f in sorted(reachable) if not mask & bits[f]]
            target = min(remaining, key=lambda f: (sum(f in cover[k] for k in available), f))
            for key in available:
                if target in cover[key]:
                    new = current | closures[key]
                    search(new, mask | mask_of(new))
        search(frozenset(), 0)
        selected = best or frozenset()
```

**Purpose:** Searches prerequisite-inclusive action sets covering reachable findings, prunes inferior branches, and selects the minimum ranked exact solution within the configured threshold.


For larger instances, this solver uses a greedy fallback with no optimality guarantee; uncovered findings remain explicit.


### A.5 — What-if Simulation


**Isolated effective observations and re-running V1 rules**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/simulation.py`\
**Lines:** `47–68`
```python
def _reconcile_effective(observations):
    effective = copy.deepcopy(observations)
    for o in effective:
        if o['scope'] in {'P', 'C'}:
            # Reconciliation originally consumed source-local groups. Persisted
            # observations have matched IDs and must be split back by source.
            o['record_uid'] = o['context'].get('source_record_uid', f'{o["document_id"]}:{o["record_uid"]}')
    return reconcile(effective)['findings']


def simulate(submission, request):
    snapshot = source_snapshot(submission)
    if request.get('source_snapshot') and request['source_snapshot'] != snapshot: raise ValueError('Snapshot changed; reload before simulating')
    originals = submission['observations']
    effective = copy.deepcopy(originals)
    index = {o['observation_id']: o for o in effective}
    latest_reviews = {}
    for review in submission.get('reviews', []):
        if review['action'] == 'correct' and review.get('observation_id') in index:
            latest_reviews[review['observation_id']] = review
            _set_value(index[review['observation_id']], review['normalized_corrected_value'], review.get('currency_or_unit'), review.get('corrected_value'))
    before = semantic_findings(_reconcile_effective(effective), originals)
```

**Purpose:** Deep-copies observations, restores source-local grouping before reconciliation, and constructs the before state using existing explicit reviewer corrections.


**Validated temporary hypothetical overlay**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/simulation.py`\
**Lines:** `99–114`
```python
        value, status, parsed_unit = normalize(item['canonical_key'], overlay['proposed_normalized_value'], label, ctx)
        if status != 'normalized' or value is None: raise ValueError('Proposed value is ambiguous, invalid or unsupported for this field')
        if parsed_unit and item.get('currency_or_unit') and parsed_unit != item['currency_or_unit']:
            raise ValueError('Proposed value changes the source unit or currency')
        if item['canonical_key'] == 'sprinkler_status':
            if overlay['proposed_normalized_value'] not in {'none', 'partial', 'full', 'unknown'}:
                raise ValueError('Use a canonical sprinkler coverage value; Yes does not establish full coverage')
        # Reject implausible enum text, even though V1 preserves unknown raw states.
        if item['canonical_key'] in {'claim_status', 'fire_alarm_status'} and value == 'unknown' and token(overlay['proposed_normalized_value']) != 'unknown':
            raise ValueError('Unknown enum interpretation is not a validated correction')
        inputs.append({**overlay, 'original_observed_value': next(o['normalized_value'] for o in originals if o['observation_id'] == oid),
                       'current_effective_value': item['normalized_value'], 'hypothetical_value': value,
                       'evidence_ref': copy.deepcopy(item['evidence_ref']), 'value_origin': 'hypothetical_overlay'})
        _set_value(item, value, parsed_unit)
    after = semantic_findings(_reconcile_effective(effective), originals)
    old, new = ({f['semantic_id']: f for f in findings} for findings in (before, after))
```

**Purpose:** Validates each proposed normalized value, records its original/effective/hypothetical values with evidence, updates only the copied observation, and re-runs reconciliation.


**Before/after semantic comparison without persistence**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/app/v2/simulation.py`\
**Lines:** `120–137`
```python
    before_values = {o['observation_id']: o['normalized_value'] for o in originals}
    for oid, review in latest_reviews.items(): before_values[oid] = review['normalized_corrected_value']
    changed, unchanged = [], []
    for key in sorted(old.keys() & new.keys()):
        old_signature = (sorted(old[key]['observation_ids']), [(oid, before_values.get(oid)) for oid in sorted(old[key]['observation_ids'])])
        if old_signature != signature(new[key]): changed.append({'semantic_id': key, 'before': old[key], 'after': new[key]})
        else: unchanged.append(new[key])
    warnings = ['Hypothetical preview only. No source, stored finding, plan, reviewer decision or original document was changed.',
                'Coverage and apparent disappearance of a finding do not establish factual truth or causality. Dependent facts are not automatically changed.',
                'Apply any real correction separately through the validated Review finding workflow with explicit confirmation.']
    if after: warnings.append('Source conflicts or other findings remain in this hypothetical reconciliation.')
    if latest_reviews: warnings.append('The before state includes explicit existing reviewer corrections; persisted V1 findings remain unchanged.')
    if any(o['canonical_key'] in {'valuation_basis', 'inspection_date', 'property_address', 'building_id'} for o in inputs):
        warnings.append('Identity, basis or date changes may suppress comparisons through a V1 context guard; disappearance is not agreement or factual resolution.')
    return {'simulation_id': 'SIM-' + digest([snapshot, request])[:24], 'hypothetical': True, 'persisted': False, 'base_snapshot': snapshot,
            'overlays': inputs, 'before': before, 'after': after,
            'resolved_in_simulation': [old[key] for key in sorted(old.keys() - new.keys())], 'unchanged': unchanged,
            'newly_introduced': [new[key] for key in sorted(new.keys() - old.keys())], 'changed': changed, 'warnings': warnings}
```

**Purpose:** Classifies semantic findings as changed, unchanged, no longer detected, or newly introduced and returns a hypothetical result explicitly marked persisted=false.


### A.6 — Frontend Components


The existing page component uses compact physical lines; the short handler excerpts below preserve that source formatting without rewriting JSX or TypeScript.


**React document-intake handler**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/src/app/page.tsx`\
**Lines:** `85–87`
```tsx
function NewSubmission({onCreated,onBack}:{onCreated:(s:Submission)=>void;onBack:()=>void}){
  const [name,setName]=useState(''),[files,setFiles]=useState<Partial<Record<DocumentType,File>>>({}),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const analyze=async(e:React.FormEvent)=>{e.preventDefault();setBusy(true);setError('');try{const s=await riskVaultApi.createSubmission(name.trim()||'New property submission');await riskVaultApi.upload(s.id,categories.map(type=>({type,file:files[type]!})));await riskVaultApi.process(s.id);onCreated(await riskVaultApi.submission(s.id))}catch(err){setError(errorMessage(err))}finally{setBusy(false)}};
```

**Purpose:** Maintains intake state and sequentially creates a submission, uploads its selected documents, starts processing, and opens the returned submission.


**Typed upload, processing, and review API integration**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/src/lib/api.ts`\
**Lines:** `35–47`
```typescript
  health:()=>api<{status:string}>('/api/health'),
  submissions:()=>api<Submission[]>('/api/submissions'),
  submission:(id:string)=>api<Submission>(path(id)),
  createSubmission:(insured_name:string,industry='Commercial Property')=>api<Submission>('/api/submissions',{method:'POST',body:JSON.stringify({insured_name,industry})}),
  upload:(id:string,files:{file:File; type:DocumentType}[])=>{
    const body=new FormData(); files.forEach(({file})=>body.append('files',file)); body.append('document_types',JSON.stringify(files.map(f=>f.type)));
    return api<DocumentRecord[]>(`${path(id)}/documents`,{method:'POST',body});
  },
  process:(id:string)=>api<{job_id:string;status:string}>(`${path(id)}/process`,{method:'POST'}),
  processingStatus:(id:string)=>api<Processing>(`${path(id)}/processing-status`),
  review:(id:string,finding:string,body:ReviewInput)=>api<Finding>(`${path(id)}/findings/${encodeURIComponent(finding)}/reviews`,{method:'POST',body:JSON.stringify(body)}),
  source:(id:string,evidence:Pick<Evidence,'document_id'|'page_number'>,download=false)=>`${API_BASE}${path(id)}/documents/${encodeURIComponent(evidence.document_id)}${download?'?download=true':''}${!download&&evidence.page_number?`#page=${evidence.page_number}`:''}`,
};
```

**Purpose:** Builds the multipart upload with parallel document-type metadata and connects the frontend to processing, reviewer actions, and original source retrieval.


**React conflict-review dialog handler**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/src/app/page.tsx`\
**Lines:** `124–129`
```tsx
function ReviewDialog({submission:s,finding:f,onClose,onSaved}:{submission:Submission;finding:Finding;onClose:()=>void;onSaved:()=>Promise<void>}){
  const items=s.observations.filter(o=>f.observation_ids.includes(o.observation_id));
  const [actor,setActor]=useState(''),[action,setAction]=useState<ReviewInput['action']>('confirm'),[note,setNote]=useState(''),[observation,setObservation]=useState(items[0]?.observation_id||''),[correction,setCorrection]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const dialogRef=useDialogFocus(()=>{if(!busy)onClose()});
  useEffect(()=>{try{setActor(localStorage.getItem('riskvault-reviewer')||'')}catch{/* Browser storage is optional. */}},[]);
  const save=async(e:React.FormEvent)=>{e.preventDefault();setBusy(true);setError('');try{await riskVaultApi.review(s.id,f.finding_id,{actor,action,note,...(action==='correct'?{observation_id:observation,corrected_value:correction}:{})});try{localStorage.setItem('riskvault-reviewer',actor)}catch{/* Review is already persisted by the API. */}await onSaved()}catch(err){setError(errorMessage(err))}finally{setBusy(false)}};
```

**Purpose:** Maintains reviewer, action, note, and correction state and saves the selected finding review through the backend before refreshing the displayed submission.


**Resolution-plan generation and action transitions**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/src/app/resolution-panel.tsx`\
**Lines:** `22–34`
```tsx
  const generate=async()=>{
    setBusy(true);setError('');
    try{
      const changes:EffortOverride[]=Object.entries(overrides).filter(([,v])=>v.minutes!=='').map(([action_id,v])=>({action_id,estimated_effort_minutes:Number(v.minutes),actor,reason:v.reason}));
      if(changes.some(x=>!Number.isFinite(x.estimated_effort_minutes)||x.estimated_effort_minutes<0||!x.reason.trim()))throw new Error('Each effort override needs nonnegative minutes and a reason.');
      updatePlan(await riskVaultApi.generatePlan(s.id,{finding_ids:selected,actor,allow_manual_review_only:manual,overrides:changes,source_snapshot:catalog?.source_snapshot}));setOverrides({});
    }catch(e){setError(message(e))}finally{setBusy(false)}
  };
  const transition=async(action:VerificationAction,status:string)=>{
    if(!current)return;setBusy(true);setError('');
    try{updatePlan(await riskVaultApi.actionEvent(current.id,action.id,{status,actor,reason:`Local reviewer ${label(status)} verification action. This records workflow intent, not finding resolution.`}))}catch(e){setError(message(e))}finally{setBusy(false)}
  };
  const openEvidence=(action:VerificationAction)=>{const ref=action.source_evidence[0];const o=s.observations.find(item=>item.evidence_ref.evidence_id===ref?.evidence_id);if(o)onEvidence(o)};
```

**Purpose:** Validates effort overrides, submits selected findings and the source snapshot for planning, and records selected-action workflow transitions.


**React what-if scenario construction, simulation, and discard**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/src/app/resolution-panel.tsx`\
**Lines:** `56–67`
```tsx
function WhatIf({submission:s,keys,snapshot,onEvidence,onReview}:{submission:Submission;keys:string[];snapshot?:string;onEvidence:(o:Observation)=>void;onReview:(f:Finding)=>void}){
  const [field,setField]=useState('building_value'),[oid,setOid]=useState(''),[value,setValue]=useState(''),[rationale,setRationale]=useState(''),[drafts,setDrafts]=useState<HypotheticalOverlay[]>([]),[result,setResult]=useState<Simulation|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const observations=s.observations.filter(o=>o.canonical_key===field),observation=observations.find(o=>o.observation_id===oid)||observations[0];
  const latest=s.reviews.filter(r=>r.action==='correct'&&r.observation_id===observation?.observation_id).at(-1);
  const input=():HypotheticalOverlay=>{
    if(!observation||!value.trim()||!rationale.trim())throw new Error('Choose a source observation, a proposed value and a rationale.');
    return {observation_id:observation.observation_id,scope:observation.scope,record_uid:observation.record_uid,canonical_key:observation.canonical_key,proposed_normalized_value:value,rationale,
      ...(observation.currency_or_unit?{currency_or_unit:observation.currency_or_unit}:{}),...(latest?{replaces_review_id:latest.review_id}:{})};
  };
  const add=()=>{try{const next=input();if(drafts.some(o=>o.observation_id===next.observation_id))throw new Error('This source observation is already in the scenario.');setDrafts(old=>[...old,next]);setValue('');setError('');setResult(null)}catch(e){setError(message(e))}};
  const run=async()=>{setBusy(true);setError('');setResult(null);try{setResult(await riskVaultApi.simulate(s.id,drafts.length?drafts:[input()],snapshot))}catch(e){setError(message(e))}finally{setBusy(false)}};
  const discard=()=>{setResult(null);setDrafts([]);setValue('');setError('')};
```

**Purpose:** Builds observation-specific hypothetical overlays, queues a multi-overlay scenario, requests simulation, and discards client-side drafts and results.


### A.7 — Test Evidence


**Repository frontend commands**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/package.json`\
**Lines:** `5–12`
```json
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "next lint",
    "typecheck": "tsc --noEmit",
    "test:e2e": "playwright test"
  },
```

**Purpose:** Declares the actual frontend development, production build, typecheck, and Playwright test commands.


**Backend real-upload integration assertions**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/tests/test_v1.py`\
**Lines:** `71–88`
```python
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
```

**Purpose:** Checks real synthetic uploads, processing completion, property/claim counts, findings, every evidence reference, source hashes, and immutable processed submissions.


**Backend simulation isolation and deterministic-result assertions**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/backend/tests/test_v2.py`\
**Lines:** `108–118`
```python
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
```

**Purpose:** Confirms the expected simulated building-value resolution, deterministic repeated responses, and unchanged persisted submission data.


**Browser simulation, discard, and persistence assertions**

**File:** `E:/Projects/GudiewireProject/RiskVault/RiskVault/tests/e2e/v2.spec.ts`\
**Lines:** `43–62`
```typescript
  const choices=page.getByLabel('Source observation');
  const options=await choices.locator('option').allTextContents();
  for(const cell of ['E2','E3']){
    const option=options.find(t=>t.includes(`Locations ${cell}`));expect(option).toBeTruthy();
    await choices.selectOption({label:option!});
    await page.getByLabel('Proposed normalized value').fill('2018');
    await page.getByLabel('Hypothesis rationale').fill('Explore independently correcting this original source slot');
    await page.getByRole('button',{name:'Add to scenario',exact:true}).click();
  }
  await page.getByRole('button',{name:'Simulate what-if',exact:true}).click();
  await expect(page.locator('.v2-preview')).toBeVisible();
  await expect(page.locator('.v2-preview .v2-summary b').first()).toHaveText('1');
  await expect(page.locator('.v2-preview .v2-summary b').nth(1)).toHaveText('1');
  const unchanged=await (await request.get(`${api}/api/submissions/${s.id}`)).json();expect(unchanged.observations).toEqual(s.observations);expect(unchanged.findings).toEqual(s.findings);
  await page.screenshot({path:`${artifacts}/v2-plan-simulation.png`,fullPage:true});
  await page.getByRole('button',{name:'Discard scenario',exact:true}).click();await expect(page.locator('.v2-preview')).toHaveCount(0);
  await page.getByLabel('Proposed normalized value').fill('impossible');await page.getByRole('button',{name:'Simulate what-if',exact:true}).click();await expect(page.locator('.v2-whatif .live-error')).toContainText('invalid');
  await request.post(`${api}/api/submissions/${s.id}/findings/${s.findings[0].finding_id}/reviews`,{data:{actor:'Separate reviewer',action:'confirm',note:'Trigger freshness invalidation'}});
  await page.getByRole('button',{name:'Refresh plans',exact:true}).click();await expect(page.getByText('Stale — regenerate',{exact:true})).toBeVisible();
  expect(errors).toEqual([]);
```

**Purpose:** Exercises two workbook-cell overlays in the actual UI, checks hypothetical results and unchanged stored observations/findings, and verifies discard, invalid-input handling, and stale-plan display.

**Execution date:** 30 October 2026 (Asia/Calcutta).

**Executed results**

| Check | Passed | Failed | Skipped | Process exit |
| --- | ---: | ---: | ---: | ---: |
| Backend pytest suite, including V1 and V2 | 74 tests | 0 | 0 | 0 |
| Frontend Chrome Playwright suite | 6 tests | 0 | 0 | 0 |
| Current-repository TypeScript check | 1 check | 0 | N/A | 0 |
| Final production build of an identical frontend source copy | 1 check | 0 | N/A | 0 |

The two test suites executed **80 tests: 80 passed, 0 failed, 0 skipped**. Playwright reported **0 flaky tests**. Typechecking and building are separate checks, not additional test cases. These results were executed for this appendix, rather than inferred from existing saved reports.

Backend fixtures use temporary storage. Browser tests ran against an isolated API on `http://localhost:8100` and a freshly built production frontend on `http://localhost:3100`; their submissions, reviews, screenshots, and reports were kept outside the project root. The source/configuration files copied for the successful frontend build matched the repository byte-for-byte. The normal services at ports 3000/8000 were left running.

**Backend command** — executed from `E:/Projects/GudiewireProject/RiskVault/RiskVault`:

```powershell
.venv/Scripts/python.exe -B -m pytest backend/tests -q -p no:cacheprovider
```

**Actual terminal output excerpt:**

```text
........................................................................ [ 97%]
..                                                                       [100%]
74 passed, 6 warnings in 24.22s
```

**Result:** Exit 0; 74 passed, no failed or skipped tests. The six reported warnings concern PyMuPDF SWIG types and a deprecated AnyIO portal alias in Starlette's test client.

**Frontend typecheck command** — executed from the project root, with incremental output disabled to avoid updating the existing build-information file:

```powershell
npm.cmd run typecheck -- --incremental false
```

**Actual terminal output:**

```text
> riskvault@1.0.0 typecheck
> tsc --noEmit --incremental false
```

**Result:** Exit 0; no TypeScript errors were emitted.

**Final production-build command** — executed in the identical temporary frontend copy at `E:/RiskVault-Appendix-Temp-20261030-114113`:

```powershell
$env:NEXT_PUBLIC_API_URL='http://localhost:8100'; npm.cmd run build
```

**Actual terminal output excerpts:**

```text
> riskvault@1.0.0 build
> next build

  ▲ Next.js 14.2.35

   Creating an optimized production build ...
```

```text
 ✓ Compiled successfully
   Linting and checking validity of types ...
   Collecting page data ...
   Generating static pages (0/4) ...
   Generating static pages (1/4)
   Generating static pages (2/4)
   Generating static pages (3/4)
 ✓ Generating static pages (4/4)
   Finalizing page optimization ...
   Collecting build traces ...
```

**Result:** Exit 0; the current frontend sources compiled, passed the build's type/lint stage, and generated all four static pages. Webpack also emitted non-fatal cache warnings about the linked Next.js/PostCSS dependency directory.

**Earlier isolated build attempt:** An initial copy on the C: drive failed with exit 1 when its linked dependencies resided on E:. This was an executed build failure, not a failing test case, and is not included among the successful checks above. Its actual terminal excerpt was:

```text
Failed to compile.

Module not found: Error: Can't resolve './E:/Projects/GudiewireProject/RiskVault/RiskVault/node_modules/next/dist/client/next.js' in 'C:\Users\dscom\AppData\Local\Temp\riskvault-appendix-20261030-114113\frontend'

Module not found: Error: Can't resolve './E:/Projects/GudiewireProject/RiskVault/RiskVault/node_modules/next/dist/client/app-next.js' in 'C:\Users\dscom\AppData\Local\Temp\riskvault-appendix-20261030-114113\frontend'


> Build failed because of webpack errors
```

Moving the identical temporary source copy to E: allowed the final build above to complete without changing application source or repository configuration.

**Browser-test service commands** — the API used temporary storage and the frontend used the freshly built copy:

```powershell
$env:RISKVAULT_DATA_DIR='C:\Users\dscom\AppData\Local\Temp\riskvault-appendix-20261030-114113\storage'; $env:FRONTEND_ORIGINS='http://localhost:3100'; .venv/Scripts/python.exe -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8100
```

```powershell
npm.cmd run start -- --port 3100
```

The API command ran from the repository root; the frontend command ran from `E:/RiskVault-Appendix-Temp-20261030-114113`.

**Browser-test command** — executed from the project root:

```powershell
$env:E2E_FRONTEND_URL='http://localhost:3100'; $env:E2E_API_URL='http://localhost:8100'; $env:E2E_REPORT_PATH='C:\Users\dscom\AppData\Local\Temp\riskvault-appendix-20261030-114113\browser-tests.json'; $env:E2E_ARTIFACT_DIR='C:\Users\dscom\AppData\Local\Temp\riskvault-appendix-20261030-114113\browser-artifacts'; npm.cmd run test:e2e -- --output='C:\Users\dscom\AppData\Local\Temp\riskvault-appendix-20261030-114113\playwright-results'
```

**Actual terminal output excerpt:**

```text
Running 6 tests using 1 worker

  ok 1 [chrome] › tests\e2e\v2.spec.ts:27:5 › V2 plan persistence, source evidence, transitions, simulate/discard and stale state (10.7s)
  ok 2 [chrome] › tests\e2e\v2.spec.ts:65:5 › V2 mobile explicitly separates infeasible coverage from enabled manual triage (3.8s)
  ok 3 [chrome] › tests\e2e\workflow.spec.ts:10:7 › RV-001: upload, process, evidence, review, download and persistence (3.9s)
  ok 4 [chrome] › tests\e2e\workflow.spec.ts:10:7 › RV-002: upload, process, evidence, review, download and persistence (4.7s)
  ok 5 [chrome] › tests\e2e\workflow.spec.ts:10:7 › RV-003: upload, process, evidence, review, download and persistence (4.9s)
  ok 6 [chrome] › tests\e2e\workflow.spec.ts:61:5 › mobile intake remains usable (955ms)

  6 passed (32.2s)
```

**Result:** Exit 0; 6 passed, 0 failed, 0 skipped, 0 flaky. The fresh JSON receipt records start time `2026-10-30T06:16:09.655Z` and duration `32224.44 ms`.

**Coverage exercised:** Three real synthetic upload/extraction/evidence/review/download/reopen workflows; mobile intake; persistent V2 plans and action transitions; linked source evidence; multi-cell hypothetical simulation and discard; unchanged stored observations/findings; invalid simulation rejection; stale plans after a reviewer action; and explicit separation of infeasible evidence coverage from enabled manual triage.

**Evidence files from this execution:**

- Terminal output: the excerpts above are from the actual command runs.
- Fresh machine-readable browser receipt: `C:/Users/dscom/AppData/Local/Temp/riskvault-appendix-20261030-114113/browser-tests.json`.
- Browser screenshots: `C:/Users/dscom/AppData/Local/Temp/riskvault-appendix-20261030-114113/browser-artifacts/`.
- Playwright run metadata/artifacts: `C:/Users/dscom/AppData/Local/Temp/riskvault-appendix-20261030-114113/playwright-results/`.

These tests establish the behavior covered by their assertions on the supplied synthetic documents and controlled V2 cases; they do not establish extraction accuracy on arbitrary insurance documents or measured real-world reviewer time savings.
