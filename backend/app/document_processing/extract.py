"""Deterministic PDF rows and XLSX cells with original provenance; no OCR."""
from __future__ import annotations

import io
import re
import uuid
import zipfile
from pathlib import Path

import fitz
from openpyxl import load_workbook

from ..schema import CLAIM_KEYS, KEYS, PROPERTY_KEYS, EvidenceRef, Observation, normalize, token, value_type

MAX_BYTES = 25 * 1024 * 1024
MAX_EXPANDED_BYTES = 100 * 1024 * 1024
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
REQUIRED = {
    'APPLICATION': set(KEYS[:4] + PROPERTY_KEYS) - {'total_insured_value', 'inspection_date'},
    'INSPECTION': set(PROPERTY_KEYS) - {'building_value', 'contents_value', 'business_income_value', 'total_insured_value', 'valuation_basis'},
    'LOSS_RUN': {'named_insured', 'loss_run_valuation_date'},
}


def uid(prefix): return prefix + '-' + uuid.uuid4().hex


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


def pdf_rows(page):
    rows = []
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines', []):
            if line['spans']:
                rows.append((' '.join(s['text'] for s in line['spans']).strip(), list(line['bbox'])))
    rows.sort(key=lambda row: (round(row[1][1], 1), row[1][0]))
    groups = []
    for text, box in rows:
        if groups and abs(groups[-1][0][1][1] - box[1]) < 2: groups[-1].append((text, box))
        else: groups.append([(text, box)])
    return groups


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
    if not all_text.strip(): raise ValueError('No readable PDF text; image-only PDFs require OCR, which V1 does not provide')
    titles = {'APPLICATION': 'Commercial Property Application', 'LOSS_RUN': 'Commercial Property Loss Run', 'INSPECTION': 'Property Inspection Report'}
    if 'SYNTHETIC UNDERWRITING RECORD' in all_text and titles[kind] not in all_text:
        raise ValueError('Document content does not match the assigned category')
    ctx = {'document_type': kind, 'template': 'synthetic_labeled_v1' if 'SYNTHETIC UNDERWRITING RECORD' in all_text else 'labeled_pdf'}
    for label, raw, _ in pairs:
        if token(label) in {'reporting period', 'currency', 'carrier', 'policy number', 'value period', 'incurred definition', 'tiv definition'}:
            ctx[token(label).replace(' ', '_')] = raw
    p_index, c_index, seen = 1, 0, set()
    for label, raw, ref in pairs:
        key = canonical(label, kind)
        if not key: continue
        if key in PROPERTY_KEYS:
            if (key == 'location_id' and key in seen) or (key == 'building_id' and key in seen):
                p_index += 1
                seen = set()
            seen.add(key)
            record = f"{document['document_id']}:P:{p_index}"
        elif key in CLAIM_KEYS:
            if key == 'claim_number': c_index += 1
            record = f"{document['document_id']}:C:{c_index or 1}"
        else: record = 'submission'
        required = ctx['template'] == 'synthetic_labeled_v1' and (key in REQUIRED[kind] or key in CLAIM_KEYS)
        result.append(observation(document, key, label, raw, record, ref, {**ctx, 'required': required}))
    if not result: raise ValueError('Unsupported PDF layout: no recognized labeled fields')
    if ctx['template'] == 'synthetic_labeled_v1':
        keys = {o['canonical_key'] for o in result}
        for key in sorted((REQUIRED[kind] | (set(CLAIM_KEYS) if c_index else set())) - keys):
            record = f"{document['document_id']}:P:1" if key in PROPERTY_KEYS else f"{document['document_id']}:C:1" if key in CLAIM_KEYS else 'submission'
            result.append(observation(document, key, key, None, record,
                evidence(document, 'RISKVAULT | SYNTHETIC UNDERWRITING RECORD', page_number=1), {**ctx, 'required': True, 'label_absent': True}))
    document_values = {o['canonical_key']: o['normalized_value'] for o in result if o['scope'] == 'S' and o['normalization_status'] == 'normalized'}
    for item in result:
        if item['scope'] == 'C': item['effective_or_observation_date'] = document_values.get('loss_run_valuation_date')
        if item['scope'] == 'P' and kind == 'APPLICATION': item['effective_or_observation_date'] = document_values.get('requested_effective_date')
    return result


def parse_xlsx(document, data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(info.file_size for info in archive.infolist()) > MAX_EXPANDED_BYTES: raise ValueError('Workbook expanded size exceeds 100 MB')
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=False, keep_links=False)
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        raise ValueError('Workbook cannot be read') from exc
    try:
        if 'Locations' not in book.sheetnames: raise ValueError('Unsupported SOV template: Locations sheet is required')
        sheet = book['Locations']
        metadata = {}
        if 'Read Me' in book.sheetnames:
            # Definition/currency/period are context, not canonical business rows.
            for number, cells in enumerate(book['Read Me'].iter_rows(max_row=100, max_col=2), 1):
                key = token(cells[0].value).replace(' ', '_')
                if key in {'currency', 'value_period', 'tiv_definition'} and cells[1].value is not None:
                    metadata[key] = str(cells[1].value)
                    metadata.setdefault('definition_evidence', {})[key] = evidence(document, f'{cells[0].value} | {cells[1].value}', sheet_name='Read Me', cell_reference=f'B{number}').model_dump(mode='json')
        if (sheet.max_row or 0) > 10001 or (sheet.max_column or 0) > 100: raise ValueError('SOV exceeds 10,000 rows or 100 columns')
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
    finally: book.close()


def extract_document(document, data):
    return parse_xlsx(document, data) if document['document_type'] == 'SOV' else parse_pdf(document, data)


def extract_text(filename, stream):
    """Retained legacy text-only adapter; the V1 path uses extract_document."""
    data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES: raise ValueError('Document exceeds 25 MB limit')
    if Path(filename).suffix.lower() == '.pdf':
        with fitz.open(stream=data, filetype='pdf') as pdf: return '\n'.join(page.get_text() for page in pdf)
    if Path(filename).suffix.lower() == '.docx':
        from docx import Document
        return '\n'.join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    if Path(filename).suffix.lower() == '.txt': return data.decode('utf-8', errors='replace')
    if Path(filename).suffix.lower() == '.xlsx':
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        try: return '\n'.join(' | '.join(str(c or '') for c in row) for sheet in book for row in sheet.iter_rows(values_only=True))
        finally: book.close()
    raise ValueError('Unsupported document type')
