"""Isolated effective-value copies rerun V1 rules; results are never written back."""
from __future__ import annotations

import copy
from collections import Counter

from ..reconcile import reconcile
from ..schema import MONEY, normalize, token
from .common import digest, source_snapshot


def semantic_findings(findings, originals):
    index = {o['observation_id']: o for o in originals}
    result = []
    for finding in findings:
        refs = [index[oid] for oid in finding['observation_ids'] if oid in index]
        anchors = sorted({o['record_uid'] for o in refs})
        if finding['rule_id'] in {'MISSING_REQUIRED', 'DUPLICATE_PROPERTY_ROW', 'DUPLICATE_CLAIM', 'PROPERTY_MATCH_AMBIGUOUS'}:
            anchors += sorted({o['document_id'] for o in refs})
        elif len(refs) == 1:
            anchors += [refs[0]['observation_id']]
        semantic_id = 'SF-' + digest([finding['rule_id'], finding['finding_type'], finding['field_key'], anchors])[:24]
        result.append({**finding, 'finding_id': semantic_id, 'semantic_id': semantic_id,
                       'record_ids': sorted({o['record_uid'] for o in refs}), 'review_history': [], 'status': 'hypothetical'})
    # Identity overlays can split a formerly matched record into several rule
    # instances. Distinguish their genuine source sets instead of losing rows
    # when the semantic diff is indexed by key.
    collisions=Counter(f['semantic_id'] for f in result)
    for finding in result:
        if collisions[finding['semantic_id']]>1:
            key='SF-'+digest([finding['semantic_id'],sorted(finding['observation_ids'])])[:24]
            finding['semantic_id']=finding['finding_id']=key
    return sorted(result, key=lambda f: (f['semantic_id'], f['observation_ids']))


def _set_value(item, value, unit=None, raw_correction=None):
    item['normalized_value'] = value
    item['normalization_status'] = 'normalized'
    item['extraction_status'] = 'present'
    if unit is not None: item['currency_or_unit'] = unit
    if item['canonical_key'] == 'sprinkler_status':
        item['context']['presence'] = False if value == 'none' else True if value in {'full', 'partial'} else None
        if value == 'unknown' and token(raw_correction) in {'yes', 'present'}:
            item['context']['presence'] = True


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
    inputs, seen = [], set()
    for overlay in request['overlays']:
        oid = overlay['observation_id']
        if oid in seen or oid not in index: raise ValueError('Each overlay must identify one unique observation in this submission')
        seen.add(oid)
        item = index[oid]
        proposed=overlay['proposed_normalized_value']
        if proposed is None or isinstance(proposed,(dict,list)) or (item['value_type'] in {'str','enum'} and not isinstance(proposed,str)):
            raise ValueError('Proposed normalized value has the wrong field type')
        if (overlay['scope'], overlay['record_uid'], overlay['canonical_key']) != (item['scope'], item['record_uid'], item['canonical_key']):
            raise ValueError('Overlay field, scope or entity does not match its source observation')
        review = latest_reviews.get(oid)
        if review and overlay.get('replaces_review_id') != review['review_id']:
            raise ValueError('Reference the current reviewer correction explicitly before replacing it hypothetically')
        if not review and overlay.get('replaces_review_id'):
            raise ValueError('Reviewer correction does not belong to the referenced observation')
        unit = overlay.get('currency_or_unit')
        if unit is not None and unit != item.get('currency_or_unit'): raise ValueError('Hypothetical unit/currency conversion is unsupported')
        for requested, actual in [('valuation_basis', 'valuation_basis'), ('period', 'value_period')]:
            if overlay.get(requested) is not None and overlay[requested] != item['context'].get(actual):
                raise ValueError('Overlay cannot silently change valuation basis or reporting period')
        ctx = {**item['context']}
        if item['canonical_key'] in MONEY:
            currency = item.get('currency_or_unit')
            if not currency or 'unspecified' in currency: raise ValueError('A known source currency is required for a monetary overlay')
            ctx['currency'] = currency
            if item['scope'] == 'P' and not ctx.get('valuation_basis'):
                raise ValueError('A known valuation basis is required for a property monetary overlay')
        label = item['raw_label']
        if item['canonical_key'] == 'building_area_sqft': label = 'Area (sq ft)'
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

    def signature(f):
        # Value changes are material even when the rule and source set remain.
        return (sorted(f['observation_ids']), [(oid, index[oid]['normalized_value']) for oid in sorted(f['observation_ids']) if oid in index])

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
