"""Evidence policy precedes optimization. No gold or evaluation inputs are read."""
from __future__ import annotations

import copy
import json
import math
import os
from pathlib import Path

from .common import digest
from .solver import solve
from ..schema import MONEY, token

PHYSICAL = {'construction_type', 'occupancy_type', 'year_built', 'building_area_sqft', 'number_of_stories', 'roof_update_year', 'sprinkler_status', 'fire_alarm_status', 'fire_protection_class', 'inspection_date'}
SUPPORT = {
    'building_value': ('building_valuation_report', 'Current credible building valuation stating currency, policy period and valuation basis'),
    'contents_value': ('contents_inventory_valuation', 'Current contents inventory and valuation with matching currency, period and basis'),
    'business_income_value': ('business_income_worksheet', 'Documented business income calculation for the same coverage and reporting period'),
    'construction_type': ('construction_certificate', 'Verified construction plans/materials certificate for this building'),
    'year_built': ('official_building_record', 'Official or credible building record establishing original construction year'),
    'sprinkler_status': ('fire_protection_certificate', 'Current independent fire protection report stating sprinkler presence and coverage extent and alarm status'),
    'fire_alarm_status': ('fire_protection_certificate', 'Current independent fire protection report stating sprinkler presence and coverage extent and alarm status'),
}


def load_catalog():
    path = Path(os.getenv('RISKVAULT_ACTION_CATALOG', str(Path(__file__).with_name('action_catalog.json'))))
    catalog = json.loads(path.read_text(encoding='utf-8'))
    required = {'confirm_application_field', 'request_corrected_sov', 'request_updated_inspection', 'request_loss_run_clarification', 'request_supporting_document', 'manual_underwriter_review'}
    keys = [item['key'] for item in catalog['actions']]
    if set(keys) != required or len(keys) != len(required) or not catalog.get('version'):
        raise ValueError('Catalog must have a version and exactly the supported typed templates')
    for item in catalog['actions']:
        if not isinstance(item['minutes'], (int, float)) or not math.isfinite(item['minutes']) or item['minutes'] < 0:
            raise ValueError('Catalog effort must be a finite nonnegative number of reviewer-minutes')
        if not set(item.get('dependency_templates', [])) <= required: raise ValueError('Unknown catalog dependency template')
    return catalog


def unresolved(finding): return finding.get('status', 'open') not in {'resolved', 'dismissed'}


def candidates(submission, finding_ids, catalog=None):
    catalog = load_catalog() if catalog is None else copy.deepcopy(catalog)
    templates = {item['key']: item for item in catalog['actions']}
    observations = {o['observation_id']: o for o in submission['observations']}
    documents = {d['document_id']: d for d in submission['documents']}
    findings = {f['finding_id']: f for f in submission['findings']}
    properties = {p['property_uid']: p for p in submission['properties']}
    actions, blockers = {}, {}
    submission_values = {o['canonical_key']: o['normalized_value'] for o in observations.values() if o['scope'] == 'S' and o['normalization_status'] == 'normalized'}
    policy_period = [submission_values.get('requested_effective_date'), submission_values.get('requested_expiration_date')]
    insureds = sorted({o['normalized_value'] for o in observations.values() if o['canonical_key'] == 'named_insured' and o['normalization_status'] == 'normalized'})

    def has_evidence(o):
        ref = o.get('evidence_ref') or {}
        document = documents.get(o['document_id']) or {}
        locator = (isinstance(ref.get('page_number'), int) and ref['page_number'] >= 1) or (ref.get('sheet_name') and ref.get('cell_reference'))
        return bool(document and document.get('sha256') and document['sha256'] == ref.get('sha256') and ref.get('document_id') == o['document_id'] and ref.get('filename') == document.get('filename') and locator and ref.get('snippet'))

    def add(template, scope, requirement, requirement_key, finding, refs, basis, outcome='verification'):
        action_id = 'VA-' + digest([catalog['version'], template, scope, requirement_key])[:20]
        if action_id not in actions:
            actions[action_id] = {'id': action_id, 'template_key': template, 'target_scope': scope,
                'estimated_effort_minutes': templates[template]['minutes'], 'base_estimated_effort_minutes': templates[template]['minutes'], 'evidence_requirement': requirement,
                'requirement_key': requirement_key, 'explanation': templates[template]['description'],
                'status': 'proposed', 'eligible': True, 'outcome': outcome, 'dependencies': [],
                'finding_ids': [], 'coverage': [], 'source_evidence': [], 'uncertainty': []}
        action = actions[action_id]
        fid = finding['finding_id']
        if fid not in action['finding_ids']:
            action['finding_ids'].append(fid)
            action['coverage'].append({'finding_id': fid, 'coverage_reason': f'{requirement}; applicable to {finding["rule_id"]}/{finding["field_key"]} in this isolated context.',
                                      'eligibility_basis': basis})
        for o in refs:
            ref = o.get('evidence_ref')
            if ref and ref not in action['source_evidence']: action['source_evidence'].append(ref)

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
            currencies = sorted({o['currency_or_unit'] for o in related if o['canonical_key'] in MONEY and o.get('currency_or_unit')})
            bases = sorted({o['normalized_value'] for o in related if o['canonical_key'] == 'valuation_basis' and o['normalization_status'] == 'normalized'})
            reference_currencies = sorted({o.get('currency_or_unit') if o['canonical_key'] in MONEY else o['context'].get('currency') for o in refs} - {None})
            reference_bases = sorted({o['context'].get('valuation_basis') for o in refs} - {None})
            policy_context = sorted({(o['context'].get('carrier') or '', o['context'].get('policy_number') or '') for o in refs if o['context'].get('carrier') or o['context'].get('policy_number')})
            if len(policy_context) > 1: reason.append('Different explicit carrier/policy contexts require separate human verification')
            scope = {'submission_id': submission['id'], 'kind': 'property', 'record_ids': property_ids, **identity,
                     'insured': insureds, 'policy_period': periods or policy_period,
                     'carrier_policy_context': policy_context,
                     'currencies': reference_currencies or (currencies if len(currencies)==1 else ['unknown']),
                     'valuation_bases': reference_bases or (bases if len(bases)==1 else ['unknown'])}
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

        basis = {'record_ids': record_ids, 'rule_id': rule, 'field_key': key, 'source_observation_ids': [o['observation_id'] for o in refs],
                 'context': scope, 'evidence_sufficiency': 'specified source package must address the stated field and context'}
        # The fallback is deliberately per finding, never a global catch-all request.
        add('manual_underwriter_review', {**scope, 'triage_finding_id': fid}, 'Human triage of source identity/context; factual verification is not established', 'manual_triage', finding, refs, {**basis, 'limitations': reason}, 'manual_review_only')
        loss_report_date = key == 'loss_run_valuation_date' and any(o['context'].get('document_type')=='LOSS_RUN' for o in refs)
        if rule in {'LOSS_DECLARATION_MISMATCH', 'DUPLICATE_CLAIM', 'CLAIM_INCURRED_MISMATCH'} or any(o['scope'] == 'C' for o in refs) or loss_report_date:
            claim_refs = [o for o in refs if o['scope'] == 'C']
            context_refs=claim_refs or [o for o in refs if o['context'].get('document_type')=='LOSS_RUN']
            carriers = {o['context'].get('carrier') for o in context_refs}
            policies = {o['context'].get('policy_number') for o in context_refs}
            periods = {o['context'].get('reporting_period') for o in context_refs}
            if len(insureds)!=1:reason.append('Insured identity is missing or inconsistent')
            if not context_refs or len(carriers) != 1 or None in carriers or len(policies) != 1 or None in policies or len(periods) != 1 or None in periods:
                reason.append('Carrier, policy and reporting period are not adequately established; human context verification is required')
            if rule == 'LOSS_DECLARATION_MISMATCH' and not any(o['context'].get('lookback_years') for o in refs if o['canonical_key'] == 'prior_losses_declared'):
                reason.append('Declaration lookback is unknown')
            if not reason:
                claim_records=sorted({o['record_uid'] for o in claim_refs})
                all_claim_context=[o for o in observations.values() if o['record_uid'] in claim_records]
                loss_scope = {'submission_id':submission['id'],'kind':'claim','insured':insureds,'policy_period':policy_period,
                              'carrier': sorted(carriers), 'policy': sorted(policies), 'reporting_period': sorted(periods), 'record_ids':claim_records or sorted({o['document_id'] for o in context_refs}),
                              'currency': sorted({o['currency_or_unit'] or o['context'].get('currency') or 'unknown' for o in all_claim_context if o['canonical_key'] in MONEY})}
                add('request_loss_run_clarification', loss_scope, 'Carrier/policy-specific clarification of the claim, accounting/reporting basis and declared lookback', 'loss_context', finding, refs, basis)
        elif not reason:
            has_sov = any(o['context'].get('document_type') == 'SOV' for o in related)
            if scope['kind'] == 'property':
                sov_only_missing = rule == 'MISSING_REQUIRED' and any(o['context'].get('document_type') == 'SOV' for o in refs)
                if has_sov and (key in MONEY | {'location_id', 'property_address', 'building_id', 'year_built', 'valuation_basis'} or sov_only_missing or rule == 'DUPLICATE_PROPERTY_ROW'):
                    sov_docs = sorted({o['document_id'] for o in refs if o['context'].get('document_type') == 'SOV'})
                    if not sov_docs:
                        available_docs=sorted({o['document_id'] for o in related if o['context'].get('document_type')=='SOV'})
                        if len(available_docs)==1:sov_docs=available_docs
                    if sov_docs:
                        add('request_corrected_sov', {**scope, 'schedule_document_ids': sov_docs}, 'Corrected, current, de-duplicated schedule identifying this building, affected fields, currency, period and basis', 'corrected_schedule', finding, refs, basis)
                if key in PHYSICAL and not sov_only_missing and rule != 'DUPLICATE_PROPERTY_ROW':
                    add('request_updated_inspection', scope, 'Current independent building inspection documenting the affected physical facts, observation date, and any intervening changes', 'current_inspection', finding, refs, basis)
                if key in SUPPORT and not sov_only_missing and rule not in {'DATE_CONTEXT_WARNING', 'DUPLICATE_PROPERTY_ROW'}:
                    requirement_key, requirement = SUPPORT[key]
                    add('request_supporting_document', scope, requirement, requirement_key, finding, refs, basis)
            elif rule == 'POLICY_DATE_INVALID' or (key in {'requested_effective_date', 'requested_expiration_date'} and all(o['context'].get('document_type') == 'APPLICATION' for o in refs)):
                add('confirm_application_field', scope, 'Applicant confirmation of intended effective and expiration dates; expiration must follow effective date', 'application_dates', finding, refs, basis)
            else:
                reason.append('No typed evidence-sufficient action is defined for this rule/context')
        if reason: blockers[fid] = sorted(set(reason))

    # Dependencies must already be admissible actions for the identical scope.
    def dependency_scope(action):
        return {k:v for k,v in action['target_scope'].items() if k not in {'schedule_document_ids'}}
    for action in actions.values():
        for template in templates[action['template_key']].get('dependency_templates', []):
            linked = [a['id'] for a in actions.values() if a['template_key'] == template and dependency_scope(a) == dependency_scope(action)]
            if linked: action['dependencies'].extend(sorted(linked))
            else:
                action['eligible'] = False
                action['uncertainty'].append(f'Required prerequisite {template} is unavailable in this exact scope')
    return sorted(actions.values(), key=lambda a: a['id']), blockers


def plan(submission, finding_ids, overrides=None, allow_manual=False, catalog=None):
    catalog = load_catalog() if catalog is None else copy.deepcopy(catalog)
    actions, blockers = candidates(submission, finding_ids, catalog)
    ids = {a['id']: a for a in actions}
    seen = set()
    for override in overrides or []:
        action_id = override['action_id']
        if action_id not in ids or action_id in seen: raise ValueError('Override must identify one unique generated action')
        effort = override['estimated_effort_minutes']
        if not isinstance(effort, (int, float)) or not math.isfinite(effort) or effort < 0: raise ValueError('Override effort must be finite and nonnegative')
        if not override.get('actor', '').strip() or not override.get('reason', '').strip(): raise ValueError('Override needs a local actor label and reason')
        seen.add(action_id)
        ids[action_id]['estimated_effort_minutes'] = effort
        ids[action_id]['effort_override'] = copy.deepcopy(override)
    result = solve(finding_ids, actions, allow_manual)
    chosen = [ids[key] for key in result['selected_action_ids']]
    verified = set().union(*(set(a['finding_ids']) for a in chosen if a['outcome'] == 'verification')) if chosen else set()
    covered = set().union(*(set(a['finding_ids']) for a in chosen)) if chosen else set()
    denominator = len(finding_ids)
    return {**result, 'actions': actions, 'catalog_version': catalog['version'], 'catalog_digest': digest(catalog),
            'assumptions': catalog['assumptions'], 'evidence_complete': not (set(finding_ids) - verified),
            'coverage_percent': round(100 * len(covered) / denominator, 2) if denominator else None,
            'evidence_coverage_percent': round(100 * len(verified) / denominator, 2) if denominator else None,
            'status': 'infeasible' if not result['feasible'] else 'evidence_complete' if not (set(finding_ids) - verified) else 'manual_review_only' if not verified else 'mixed_evidence_and_triage',
            'uncovered_findings': [{'finding_id': fid, 'reasons': blockers.get(fid, ['No admissible evidence-sufficient action or prerequisite is available'])} for fid in result['uncovered_ids']]}
