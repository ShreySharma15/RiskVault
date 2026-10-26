"""Rules consume only extracted observations, never fixtures or golden labels."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .document_processing.extract import uid
from .schema import MONEY, Finding


def usable(item):
    return item['normalization_status'] == 'normalized' and item['normalized_value'] is not None


def grouped(items, attr):
    groups = defaultdict(list)
    for item in items: groups[item[attr]].append(item)
    return groups


def values(items):
    return {o['canonical_key']: o['normalized_value'] for o in items if usable(o)}


def reconcile(observations):
    findings, properties, claims = [], [], []

    def add(rule, kind, key, items, reason):
        finding = Finding(finding_id=uid('F'), rule_id=rule, finding_type=kind, field_key=key,
            record_ids=list(dict.fromkeys(o['record_uid'] for o in items)),
            observation_ids=[o['observation_id'] for o in items], reason=reason)
        findings.append(finding.model_dump())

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
        if not identity:
            add('PROPERTY_MATCH_AMBIGUOUS', 'ambiguous', 'property_address', items, 'Address and building ID do not establish a reliable property identity; this record is excluded from cross-document comparisons.')
        else:
            signature = (items[0]['document_id'], identity, items[0]['context'].get('value_period'), tuple(sorted((k, str(val)) for k, val in v.items())))
            if signature in seen_rows:
                other = seen_rows[signature]
                refs = [o for o in other + items if o['canonical_key'] == 'building_id']
                add('DUPLICATE_PROPERTY_ROW', 'duplicate', 'building_id', refs, 'Identical property rows in the same document and value period; original rows remain available.')
            else: seen_rows[signature] = items

    # Identical source IDs at differing addresses are candidate matches, never merged.
    for i, a in enumerate(properties):
        for b in properties[i + 1:]:
            if any(x['building_id'] and x['building_id'] == y['building_id'] and x['location_id'] == y['location_id'] and x['document_id'] != y['document_id'] for x in a['aliases'] for y in b['aliases']):
                refs = [o for o in observations if o['record_uid'] in {a['property_uid'], b['property_uid']} and o['canonical_key'] == 'property_address']
                add('PROPERTY_MATCH_AMBIGUOUS', 'ambiguous', 'property_address', refs, 'Source IDs agree but physical addresses differ; document-local IDs alone cannot link properties.')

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

    by_key = grouped(observations, 'canonical_key')
    names = [o for o in by_key.get('named_insured', []) if usable(o)]
    if len({o['normalized_value'] for o in names}) > 1:
        add('IDENTITY_MISMATCH', 'conflict', 'named_insured', names, 'Named insured differs after conservative punctuation and legal-suffix normalization.')
    effective = next((o for o in by_key.get('requested_effective_date', []) if usable(o)), None)
    expiration = next((o for o in by_key.get('requested_expiration_date', []) if usable(o)), None)
    if effective and expiration and effective['normalized_value'] >= expiration['normalized_value']:
        add('POLICY_DATE_INVALID', 'invalid', 'requested_expiration_date', [effective, expiration], 'Requested expiration must follow the effective date.')

    missing_groups = defaultdict(list)
    for o in observations:
        status, ctx = o['normalization_status'], o['context']
        if status == 'absent' and ctx.get('required'):
            missing_groups[(o['document_id'], o['record_uid'], o['canonical_key'])].append(o)
        elif status in {'invalid', 'unparseable', 'unreadable', 'ambiguous'}:
            add('INVALID_VALUE' if status == 'invalid' else 'NORMALIZATION_UNCERTAIN', 'invalid' if status == 'invalid' else 'ambiguous', o['canonical_key'], [o], f'Value is {status}; original text is retained and no replacement is inferred.')
    for (_, _, key), items in missing_groups.items():
        add('MISSING_REQUIRED', 'missing', key, items, 'Required value is absent in this source template, even if another source supplies it. Duplicate rows are grouped by property.')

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

    def different(a, b):
        key = a['canonical_key']
        if key == 'sprinkler_status':
            pa, pb = a['context'].get('presence'), b['context'].get('presence')
            if pa is not None and pb is not None and pa != pb: return True
            if 'unknown' in {a['normalized_value'], b['normalized_value']}: return False
        if a['normalized_value'] == 'unknown' or b['normalized_value'] == 'unknown': return False
        if key in MONEY | {'building_area_sqft'}:
            tolerance = Decimal('0.01') if key in MONEY else Decimal('1')
            return abs(Decimal(a['normalized_value']) - Decimal(b['normalized_value'])) > tolerance
        return a['normalized_value'] != b['normalized_value']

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

    # Only an explicit loss lookback, matching insured and a dated claim can contradict a declaration.
    for declaration in by_key.get('prior_losses_declared', []):
        if declaration['normalized_value'] is not False: continue
        app_names = {o['normalized_value'] for o in names if o['document_id'] == declaration['document_id']}
        loss_names = {o['document_id']: o['normalized_value'] for o in names if o['context']['document_type'] == 'LOSS_RUN'}
        years = declaration['context'].get('lookback_years')
        relevant = []
        for loss in by_key.get('date_of_loss', []):
            if not usable(loss) or loss_names.get(loss['document_id']) not in app_names: continue
            if not years or not effective:
                add('LOSS_DECLARATION_MISMATCH', 'ambiguous', 'prior_losses_declared', [declaration, loss], 'Claims exist but the declaration lookback or effective date is unknown.')
                continue
            end = date.fromisoformat(effective['normalized_value'])
            try: start = end.replace(year=end.year - years)
            except ValueError: start = end.replace(year=end.year - years, day=28)
            when = date.fromisoformat(loss['normalized_value'])
            period = loss['context'].get('reporting_period') or ''
            ranges = re.findall(r'\d{4}-\d{2}-\d{2}', period)
            if start <= when < end and len(ranges) == 2 and ranges[0] <= loss['normalized_value'] <= ranges[1]:
                relevant.append(loss)
        if relevant:
            claim_refs = [o for o in observations if o['record_uid'] in {x['record_uid'] for x in relevant} and o['canonical_key'] == 'claim_number']
            add('LOSS_DECLARATION_MISMATCH', 'conflict', 'prior_losses_declared', [declaration] + relevant + claim_refs, 'No losses declared in the explicit lookback, but the same insured loss report contains a claim within that period. Carrier/policy identity is not supplied; review the package context.')

    for o in by_key.get('inspection_date', []) + by_key.get('loss_run_valuation_date', []):
        if effective and usable(o):
            delta = (date.fromisoformat(effective['normalized_value']) - date.fromisoformat(o['normalized_value'])).days
            if delta > 365 or delta < 0:
                add('DATE_CONTEXT_WARNING', 'stale' if delta > 365 else 'ambiguous', o['canonical_key'], [o, effective], 'Report is more than 365 days before, or after, requested policy start. Date difference alone is not a contradiction.')
    for loss in by_key.get('date_of_loss', []):
        valuation = next((o for o in by_key.get('loss_run_valuation_date', []) if o['document_id'] == loss['document_id'] and usable(o)), None)
        if usable(loss) and valuation and loss['normalized_value'] > valuation['normalized_value']:
            add('INVALID_VALUE', 'invalid', 'date_of_loss', [loss, valuation], 'Claim event is after the loss-run valuation date.')

    arithmetic = {'tiv_checked': 0, 'claims_checked': 0, 'note': 'Arithmetic requires a printed definition; no formula is inferred.'}
    for _, items in grouped([o for o in observations if o['scope'] in {'P', 'C'}], 'record_uid').items():
        for _, source in grouped(items, 'document_id').items():
            v, ctx = values(source), source[0]['context']
            for definition, total, parts, rule, counter in [
                ('tiv_definition', 'total_insured_value', ['building_value', 'contents_value', 'business_income_value'], 'TIV_COMPONENT_MISMATCH', 'tiv_checked'),
                ('incurred_definition', 'total_incurred', ['paid_amount', 'outstanding_reserve'], 'CLAIM_INCURRED_MISMATCH', 'claims_checked')]:
                accepted = {'tiv_definition': 'building + contents + business income', 'incurred_definition': 'paid + reserve'}
                if str(ctx.get(definition, '')).strip().lower() != accepted[definition] or not all(k in v for k in [total] + parts): continue
                refs = [o for o in source if o['canonical_key'] in [total] + parts and usable(o)]
                currencies = {o['currency_or_unit'] for o in refs}
                if len(currencies) != 1 or None in currencies or any('unspecified' in str(x) for x in currencies): continue
                arithmetic[counter] += 1
                if abs(Decimal(v[total]) - sum((Decimal(v[k]) for k in parts), Decimal(0))) > Decimal('0.01'):
                    add(rule, 'invalid', total, refs, 'Total differs from the explicitly defined components in a single source and currency.')
    # Completeness denominator: required source-record-field slots; identical rows share one slot.
    slots = defaultdict(list)
    for o in observations:
        if o['context'].get('required'):
            if o['extraction_status'] != 'not_applicable': slots[(o['document_id'], o['record_uid'], o['canonical_key'])].append(o)
    present = sum(any(usable(o) for o in items) for items in slots.values())
    completeness = {'present': present, 'required': len(slots), 'percent': round(100 * present / len(slots), 1) if slots else None,
                    'definition': 'Normalized required source/record/field slots; duplicate rows grouped, N/A excluded. Not a risk score.'}
    return {'observations': observations, 'properties': properties, 'claims': claims, 'findings': findings,
            'completeness': completeness, 'arithmetic': arithmetic}
