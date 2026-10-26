"""The 30 business fields in SCHEMA.md; technical metadata lives separately."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, Field

SUBMISSION_KEYS = 'named_insured requested_effective_date requested_expiration_date prior_losses_declared loss_run_valuation_date'.split()
PROPERTY_KEYS = 'location_id property_address building_id occupancy_type year_built building_value contents_value business_income_value total_insured_value valuation_basis construction_type building_area_sqft number_of_stories roof_update_year sprinkler_status fire_alarm_status fire_protection_class inspection_date'.split()
CLAIM_KEYS = 'claim_number date_of_loss cause_of_loss claim_status paid_amount outstanding_reserve total_incurred'.split()
KEYS = SUBMISSION_KEYS + PROPERTY_KEYS + CLAIM_KEYS
CanonicalKey = Literal[tuple(KEYS)]
MONEY = set('building_value contents_value business_income_value total_insured_value paid_amount outstanding_reserve total_incurred'.split())
DATES = set('requested_effective_date requested_expiration_date loss_run_valuation_date inspection_date date_of_loss'.split())
INTS = {'year_built', 'roof_update_year', 'number_of_stories'}
DocumentType = Literal['APPLICATION', 'SOV', 'LOSS_RUN', 'INSPECTION']
Action = Literal['confirm', 'dismiss', 'correct', 'resolve', 'request_information']


class EvidenceRef(BaseModel):
    evidence_id: str
    document_id: str
    filename: str
    sha256: str
    page_number: int | None = Field(default=None, ge=1)
    bounding_box: list[float] | None = Field(default=None, min_length=4, max_length=4)
    sheet_name: str | None = None
    cell_reference: str | None = None
    snippet: str


class Observation(BaseModel):
    observation_id: str
    document_id: str
    scope: Literal['S', 'P', 'C']
    record_uid: str
    canonical_key: CanonicalKey
    raw_label: str
    raw_value: Any = None
    normalized_value: Any = None
    value_type: str
    currency_or_unit: str | None = None
    extraction_status: Literal['present', 'absent', 'unreadable', 'not_applicable']
    normalization_status: str
    effective_or_observation_date: str | None = None
    evidence_ref: EvidenceRef
    context: dict[str, Any] = Field(default_factory=dict)


class ReviewAction(BaseModel):
    review_id: str
    actor: str
    timestamp: str
    action: Action
    note: str
    observation_id: str | None = None
    corrected_value: Any = None
    normalized_corrected_value: Any = None
    currency_or_unit: str | None = None


class Finding(BaseModel):
    finding_id: str
    rule_id: str
    finding_type: Literal['conflict', 'missing', 'duplicate', 'invalid', 'stale', 'ambiguous']
    field_key: CanonicalKey
    record_ids: list[str]
    observation_ids: list[str]
    reason: str
    severity: str = 'Medium'
    status: str = 'open'
    review_history: list[ReviewAction] = Field(default_factory=list)


class Document(BaseModel):
    document_id: str
    submission_id: str
    id: str
    filename: str
    name: str
    document_type: DocumentType
    classification: str
    mime_type: str
    sha256: str
    size: int
    uploaded_at: str
    status: str
    error: str | None = None


class Property(BaseModel):
    property_uid: str
    submission_id: str
    aliases: list[dict[str, Any]]
    observation_ids: list[str]
    match_status: str


class Claim(BaseModel):
    claim_uid: str
    submission_id: str
    claim_number: str | None
    property_uid: str | None
    context: dict[str, Any]
    observation_ids: list[str]


class Submission(BaseModel):
    id: str
    insured_name: str
    industry: str
    status: str
    created_at: str
    updated_at: str
    documents: list[Document]
    observations: list[Observation]
    properties: list[Property]
    claims: list[Claim]
    findings: list[Finding]
    reviews: list[dict[str, Any]]
    events: list[dict[str, Any]]
    completeness: dict[str, Any]
    processing: dict[str, Any]
    arithmetic: dict[str, Any] | None = None


def token(value: Any) -> str:
    return re.sub(r'[^a-z0-9]+', ' ', str(value).lower()).strip()


def normalized_name(value: Any) -> str:
    value = token(value)
    for source, target in [('private limited', 'pvt ltd'), ('private ltd', 'pvt ltd'), ('limited', 'ltd')]:
        value = re.sub(r'\b' + source + r'$', target, value)
    return value


def normalized_address(value: Any) -> str:
    aliases = {'road': 'rd', 'street': 'st', 'avenue': 'ave', 'industrial': 'ind', 'estate': 'est'}
    return ' '.join(aliases.get(x, x) for x in token(value).split())


def value_type(key: str) -> str:
    return 'decimal' if key in MONEY | {'building_area_sqft'} else 'date' if key in DATES else 'int' if key in INTS else 'bool?' if key == 'prior_losses_declared' else 'enum' if key in {'sprinkler_status', 'fire_alarm_status', 'claim_status', 'valuation_basis'} else 'str'


def normalize(key: str, raw: Any, label: str = '', context: dict | None = None) -> tuple[Any, str, str | None]:
    """Return value, status, unit. Decimals serialize losslessly as strings."""
    ctx = context or {}
    if raw is None or str(raw).strip() == '':
        return None, 'absent', None
    text = str(raw).strip()
    t = token(text)
    if t in {'n a', 'not applicable'}:
        return None, 'not_applicable', None
    if t in {'unknown', 'not known', 'unreadable', 'not provided'}:
        return None, 'unreadable' if t == 'unreadable' else 'unknown', None
    if key in DATES:
        if isinstance(raw, (date, datetime)):
            return raw.date().isoformat() if isinstance(raw, datetime) else raw.isoformat(), 'normalized', None
        try:
            if re.fullmatch(r'\d{4}-\d{2}-\d{2}', text):
                return date.fromisoformat(text).isoformat(), 'normalized', None
            if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}', text):
                if not ctx.get('date_locale'):
                    return None, 'ambiguous', None
                fmt = '%m/%d/%Y' if ctx['date_locale'] == 'US' else '%d/%m/%Y'
                return datetime.strptime(text, fmt).date().isoformat(), 'normalized', None
            for fmt in ('%d %b %Y', '%d %B %Y', '%B %d, %Y'):
                try:
                    return datetime.strptime(text, fmt).date().isoformat(), 'normalized', None
                except ValueError:
                    pass
        except ValueError:
            return None, 'invalid', None
        return None, 'unparseable', None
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
            if key in INTS:
                if number != number.to_integral_value(): return None, 'invalid', unit
                n = int(number)
                valid = 1600 <= n <= date.today().year + 1 if key.endswith('year') or key == 'year_built' else 1 <= n <= 250
                return n, 'normalized' if valid else 'invalid', unit
            if key == 'building_area_sqft':
                if unit == 'sqm': number, unit = number * Decimal('10.76391041671'), 'sqft'
                if not unit: return str(number), 'ambiguous', None
                if number <= 0: return str(number), 'invalid', unit
            return format(number, 'f'), 'normalized', unit
        except InvalidOperation:
            return None, 'invalid', unit
    if key == 'prior_losses_declared':
        if t in {'yes', 'true', '1'}: return True, 'normalized', None
        if t in {'no', 'false', '0'}: return False, 'normalized', None
        return None, 'ambiguous', None
    if key == 'sprinkler_status':
        # A yes/no template does not establish full coverage.
        if t in {'yes', 'present'}: return 'unknown', 'normalized', None
        return {'no': 'none', 'none': 'none', 'partial': 'partial', 'full': 'full', '100': 'full'}.get(t, 'unknown'), 'normalized', None
    if key == 'fire_alarm_status':
        return {'yes': 'present', 'no': 'absent', 'present': 'present', 'absent': 'absent', 'central station': 'present'}.get(t, 'unknown'), 'normalized', None
    if key == 'claim_status':
        return t if t in {'open', 'closed', 'reopened'} else 'unknown', 'normalized', None
    if key == 'named_insured': return normalized_name(text), 'normalized', None
    if key == 'property_address': return normalized_address(text), 'normalized', None
    aliases = {'valuation_basis': {'rcv': 'replacement cost', 'acv': 'actual cash value'},
               'construction_type': {'mnc': 'masonry non combustible'},
               'cause_of_loss': {'water': 'water damage'}}.get(key, {})
    if key in {'location_id', 'building_id', 'claim_number'}: return text.upper(), 'normalized', None
    return aliases.get(t, t), 'normalized', None
