'''Plan generation, validation and draft compilation for writing-hedging-prevent.'''
import re
import hp_lexicon as L
import hp_analyze as A


def modality_for(role):
    return {'finding': 'declarative (no hedge)', 'negative': 'declarative (no hedge)',
            'boundary': 'bounded (state the actual condition or limit from the materials)',
            'open_question': 'uncertain/open (must never become a defect of the study)',
            'future': 'recommendation (specific, from the outline)',
            'context': 'background or transition', 'omit': 'do not write'}.get(role, 'context')


def note_for(status, role):
    return {
        'fact': 'verified fact: state directly, keep numbers exact, no epistemic hedge',
        'negative': 'negative result: keep as a finding, do not hide it or weaken it',
        'boundary': 'design boundary or real limitation: keep, may use bounded wording licensed by its topics',
        'unverified': 'unconfirmed question: omit or phrase as an open question with [Q]; never state it as a defect or limitation',
        'unreported': 'not reported in the records: omit; never present it as a defect of the study',
        'ambiguous': 'no source status given: treat as unconfirmed and note for author review',
        'future': 'future recommendation: allowed as [R]; keep it specific to the outline',
    }.get(status, '')


def default_plan(ledger, loaded):
    ledger = ledger or {}
    loaded = loaded or {}
    items = []
    for it in ledger.get('items') or []:
        st = it['status']
        role = L.STATUS_ROLE.get(st, 'omit')
        omit = st in ('unreported', 'ambiguous')
        must = st in ('fact', 'negative', 'boundary') and not it.get('optional')
        items.append({'id': it['id'], 'source': it.get('source', 'outline'), 'status': st, 'role': role,
                      'omit': omit, 'must_include': must, 'text': it.get('text', ''),
                      'topics': it.get('topics') or [], 'numbers': it.get('numbers') or [],
                      'allowed_modality': modality_for(role), 'note': note_for(st, role)})
    for it in ledger.get('record_limits') or []:
        role = 'boundary'
        items.append({'id': it['id'], 'source': 'records', 'status': 'boundary', 'role': role,
                      'omit': False, 'must_include': False, 'text': it.get('text', ''),
                      'topics': it.get('topics') or [], 'numbers': it.get('numbers') or [],
                      'allowed_modality': modality_for(role),
                      'note': 'real limitation recorded in the research records; usable as a licensed boundary'})
    for it in ledger.get('record_negatives') or []:
        role = 'negative'
        items.append({'id': it['id'], 'source': 'records', 'status': 'negative', 'role': role,
                      'omit': False, 'must_include': False, 'text': it.get('text', ''),
                      'topics': it.get('topics') or [], 'numbers': it.get('numbers') or [],
                      'allowed_modality': modality_for(role),
                      'note': 'negative result recorded in the research records; keep unhedged if used'})
    wrange = loaded.get('word_range') or {}
    req = loaded.get('requirements_text') or ''
    return {'case_id': loaded.get('case_id', ''),
            'language': loaded.get('language', 'zh'),
            'word_range': [wrange.get('lo'), wrange.get('hi')],
            'word_range_raw': wrange.get('raw', ''),
            'causal_allowed': bool((ledger.get('design') or {}).get('causal_allowed')),
            'licensed_topics': sorted(ledger.get('licensed_topics') or []),
            'no_headings': bool(L.NO_HEADINGS_RE.search(req)),
            'no_appendix_tables': True,
            'markup': {'finding': '[ID:F]', 'negative': '[ID:N]', 'boundary': '[ID:B]',
                       'open_question': '[ID:Q]', 'future': '[ID:R]', 'context': '[C]'},
            'items': items,
            'contract_values': {},
            'status': '',
            'uncertainty': list(ledger.get('uncertainty') or []),
            'needs_human_review': False}


def plan_summary(plan, ledger):
    items = plan.get('items') or []
    roles = {}
    for r in ('finding', 'negative', 'boundary', 'open_question', 'future', 'omit'):
        roles[r] = [p['id'] for p in items if p.get('role') == r]
    return {'case_id': plan.get('case_id', ''), 'language': plan.get('language'),
            'word_range': plan.get('word_range'), 'causal_allowed': plan.get('causal_allowed'),
            'licensed_topics': plan.get('licensed_topics') or [],
            'required': [p['id'] for p in items if p.get('must_include') and not p.get('omit')],
            'roles': roles, 'issues': A.validate_plan(plan, ledger)}


def strip_markers(text):
    t = L.norm(text or '')
    t = re.sub(r'([。！？!?])\s*(\[[^\[\]\n]+\])\s*[。．.]', r'\1', t)
    t = L.MARKER_RE.sub('', t)
    t = L.TAGLIKE_RE.sub('', t)
    lines = []
    for line in t.split('\n'):
        line = re.sub(r'[ \t]+', ' ', line).strip()
        line = re.sub(r' ([.,;:!?。，；：！？）)])', r'\1', line)
        line = re.sub(r'([（(]) ', r'\1', line)
        line = re.sub(r'(?<!\.)\.\.(?!\.)', '.', line)
        line = re.sub(r'([。！？；，、])\1+', r'\1', line)
        lines.append(line)
    out = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return out + ('\n' if out else '')


def compile_clean(annotated):
    return strip_markers(annotated)


def annotation_counts(annotated):
    sents = L.split_sentences(annotated or '')
    roles = {}
    for s in sents:
        for tok, role in s['markers']:
            roles[role] = roles.get(role, 0) + 1
    return {'sentences': len(sents), 'markers': roles}
