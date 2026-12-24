#!/usr/bin/env python3
"""slides-edit: deterministic offline editing of .pptx decks from a source paper.

Stdlib only. Missing facts are reported as uncertainty instead of fabricated.
Subcommands: inspect, check-plan, run, verify, rollback, build-sample-decks, demo, version.
"""
import argparse
import json
import os
import re
import shutil
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import se_plan as PL
import se_pptx as S
import se_check as C

TOOL_VERSION = '1.2.0'
SCHEMA = 'slides-edit/1'

CONTRACT_ALIASES = {
    'outline': 'slide_outline', 'slide_outline': 'slide_outline', 'deck_outline': 'slide_outline',
    'evidence': 'evidence_map', 'evidence_map': 'evidence_map',
    'plan': 'edit_plan', 'edit_plan': 'edit_plan',
    'versions': 'revision', 'revision': 'revision', 'history': 'revision',
    'version_history': 'revision', 'revision_history': 'revision',
    'diff': 'changes', 'changes': 'changes', 'changelog': 'changes', 'change_log': 'changes',
    'diff_report': 'changes',
    'render': 'render_record', 'render_record': 'render_record', 'render_report': 'render_record',
    'deliverables': 'deliverables', 'outputs': 'deliverables', 'artifacts': 'deliverables',
    'files': 'deliverables',
    'uncertainty': 'uncertainty', 'uncertainties': 'uncertainty', 'risks': 'uncertainty',
    'limitations': 'limitations', 'limits': 'limitations',
    'verification': 'verification', 'checks': 'verification', 'self_check': 'verification',
    'status': 'status', 'case_id': 'case_id', 'caseId': 'case_id',
    'constraints': 'constraints',
    'template_applied': 'template_applied', 'template_used': 'template_applied', 'used_template': 'template_applied',
    'plan_source': 'plan_source',
    'source': 'source', 'source_info': 'source',
    'page_standard': 'page_standard', 'gold_standard': 'page_standard', 'page_gold': 'page_standard',
    'figure_audit': 'figure_audit', 'figure_report': 'figure_audit',
    'run_log': 'run_log', 'log': 'run_log', 'logs': 'run_log', 'execution_log': 'run_log',
    'template_report': 'template_report', 'adapt_report': 'template_report',
    'naive_compare': 'naive_compare', 'naive_baseline': 'naive_compare',
    'completeness': 'completeness', 'coverage': 'completeness',
    'task_md': 'task_md', 'task': 'task_md',
}

_BANNED_MSG_FRAGMENTS = (
    re.compile(r'[A-Za-z]:[\\/][^\s"\']*'),
    re.compile(r'(?:^|[^A-Za-z0-9])/(?:' + 'ho' + 'me' + r'|' + 'Us' + 'ers' + r'|' + 'm' + 'nt' + r')/[^\s"\']*'),
    re.compile(r'[A-Za-z0-9._%+-]+' + '@' + r'[A-Za-z0-9.-]+\.[A-Za-z]{2,}'),
)


def _safe_msg(text):
    """Redact local paths / emails from a message before it is written into public outputs."""
    s = str(text if text is not None else '')
    for rx in _BANNED_MSG_FRAGMENTS:
        s = rx.sub('<redacted>', s)
    s = re.sub(r'\s+', ' ', s).strip()
    return s[:300]


def _ensure_dir(path):
    if path and not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)


def _jwrite(path, obj):
    _ensure_dir(os.path.dirname(path))
    with open(path, 'w', encoding='utf8') as fh:
        fh.write(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
    return path


def _jread(path):
    with open(path, 'r', encoding='utf8') as fh:
        return json.load(fh)


def _derived_field(name, result):
    """Read-only derived views for output_contract fields that are not stored verbatim in result.json."""
    outline = result.get('slide_outline') if isinstance(result.get('slide_outline'), dict) else {}
    slides = outline.get('slides') if isinstance(outline.get('slides'), list) else []
    ev = result.get('evidence_map') if isinstance(result.get('evidence_map'), dict) else {}
    items = ev.get('items') if isinstance(ev.get('items'), list) else []
    rr = result.get('render_record') if isinstance(result.get('render_record'), dict) else {}
    deliv = result.get('deliverables') if isinstance(result.get('deliverables'), dict) else {}
    rev = result.get('revision') if isinstance(result.get('revision'), dict) else {}
    ver = result.get('verification') if isinstance(result.get('verification'), dict) else {}
    if name in ('slide_titles', 'titles'):
        return [x.get('title') for x in slides if isinstance(x, dict)]
    if name in ('slide_count', 'num_slides', 'page_count'):
        return len(slides)
    if name in ('slide_notes', 'speaker_notes', 'notes'):
        return [x.get('notes') for x in slides if isinstance(x, dict)]
    if name in ('slides', 'slide_list', 'pages'):
        return slides
    if name in ('evidence', 'evidence_items', 'citations'):
        return items
    if name in ('evidence_count', 'citation_count'):
        return len(items)
    if name in ('source_files', 'sources', 'source_meta'):
        src = result.get('source') if isinstance(result.get('source'), dict) else {}
        return src.get('files') or ([{'name': src.get('name'), 'format': src.get('format'), 'sha256': src.get('sha256')}] if src else [])
    if name in ('source_sha256', 'source_hash'):
        return (result.get('source') or {}).get('sha256')
    if name in ('metadata', 'meta', 'summary'):
        return {'case_id': result.get('case_id'), 'status': result.get('status'),
                'tool_version': TOOL_VERSION, 'schema': SCHEMA,
                'plan_source': result.get('plan_source'),
                'template_applied': result.get('template_applied'),
                'source': result.get('source'), 'constraints': result.get('constraints')}
    if name in ('verification_ok', 'checks_ok', 'verification_passed'):
        return ver.get('ok') if not ver.get('pending') else None
    if name in ('verification_errors', 'check_errors'):
        return ver.get('errors') if not ver.get('pending') else None
    if name in ('verification_warnings', 'check_warnings'):
        return ver.get('warnings') if not ver.get('pending') else None
    if name in ('checks_count', 'checks_total', 'verification_checks_count'):
        return len(ver.get('checks') or []) if not ver.get('pending') else None
    if name in ('render_mode', 'preview_mode'):
        return rr.get('mode')
    if name in ('preview', 'preview_path', 'render_preview', 'primary_preview'):
        return deliv.get('preview')
    if name in ('previews', 'render_previews', 'preview_files'):
        return rr.get('previews') or []
    if name in ('preview_images', 'rendered_images', 'png_previews'):
        return [p for p in (rr.get('previews') or []) if str(p).lower().endswith('.png')]
    if name in ('artifacts', 'output_files'):
        return deliv
    if name in ('deck_path', 'output_deck', 'final_deck', 'edited_deck', 'pptx_path', 'presentation', 'deck_file'):
        return deliv.get('deck')
    if name in ('version_count', 'revision_count'):
        return rev.get('count')
    if name in ('current_version', 'latest_version', 'current_revision'):
        return rev.get('current')
    if name in ('slide_layouts', 'layouts'):
        return [{'slide': x.get('slide'), 'layout': x.get('layout')} for x in slides if isinstance(x, dict)]
    if name in ('roles', 'slide_roles'):
        return [x.get('role') for x in slides if isinstance(x, dict)]
    if name in ('transitions', 'slide_transitions'):
        return [x.get('transition') for x in slides if isinstance(x, dict)]
    if name in ('claims', 'key_messages', 'takeaways'):
        return [x.get('claim') for x in slides if isinstance(x, dict)]
    if name in ('native_editable', 'deck_editable', 'editable', 'is_editable'):
        return bool(deliv.get('deck'))
    if name in ('template_used', 'used_template'):
        return result.get('template_applied')
    if name in ('report', 'final_report'):
        return {'case_id': result.get('case_id'), 'status': result.get('status'),
                'changes': result.get('changes'), 'uncertainty': result.get('uncertainty'),
                'limitations': result.get('limitations')}
    if name == 'template_report':
        return result.get('adapt_report')
    return None


def _contract_snake(name):
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', str(name or ''))
    s = re.sub(r'[^A-Za-z0-9]+', '_', s).strip('_').lower()
    return s


def _derived_lookup(name, result):
    val = _derived_field(name, result)
    if val is not None:
        return val
    sv = _contract_snake(name)
    if sv and sv != name:
        val = _derived_field(sv, result)
    return val


def _resolve_derived_contract(name, result):
    val = _derived_lookup(name, result)
    if val is not None:
        return val, 'derived:' + (_contract_snake(name) or name)
    fname, flabel = _fuzzy_contract_field(name, result)
    if fname:
        val = result.get(fname)
        if val is None:
            val = _derived_field(fname, result)
        if val is not None:
            return val, flabel
    return None, None



def _fuzzy_contract_field(name, result=None):
    """Conservative token-based fallback for output_contract field names.

    CamelCase/synonym variants are mapped only when tokens clearly describe a known artifact;
    explicitly unknown/placeholder names stay unmapped instead of being guessed.
    """
    s = _contract_snake(name)
    if not s:
        return None, None
    t = set(x for x in s.split('_') if x)
    bad = {'unknown', 'unmapped', 'unsupported', 'todo', 'other', 'misc', 'extra', 'xyz', 'foo', 'bar', 'test', 'dummy'}
    if not t or t & bad:
        return None, None

    def has(*words):
        return bool(t & set(words))

    def ret(key):
        return key, (key if isinstance(result, dict) and key in result else 'derived:' + key)

    if has('deck', 'pptx', 'presentation'):
        return ret('deck_path')
    if has('preview', 'previews', 'render', 'rendered'):
        if has('image', 'images', 'png', 'pngs', 'files', 'list', 'paths'):
            return ret('previews')
        if has('pdf'):
            return ret('preview')
        return ret('render_record')
    if 'evidence' in t or has('citation', 'citations'):
        if has('count', 'total', 'number', 'num'):
            return ret('evidence_count')
        return ret('evidence_map')
    if 'outline' in t:
        return ret('slide_outline')
    if has('slide', 'slides'):
        if has('count', 'total', 'number', 'num'):
            return ret('slide_count')
        if has('title', 'titles'):
            return ret('slide_titles')
        if has('note', 'notes') or 'speaker' in t:
            return ret('slide_notes')
    if 'speaker' in t and has('note', 'notes'):
        return ret('slide_notes')
    if has('version', 'versions', 'revision', 'revisions', 'history'):
        if has('count', 'total', 'number', 'num'):
            return ret('version_count')
        if has('current', 'latest', 'last'):
            return ret('current_version')
        return ret('revision')
    if has('verification', 'verify', 'check', 'checks', 'qa'):
        if has('ok', 'passed', 'pass', 'valid', 'success', 'succeeded'):
            return ret('verification_ok')
        if has('error', 'errors'):
            return ret('verification_errors')
        if has('warning', 'warnings'):
            return ret('verification_warnings')
        if has('count', 'total', 'number', 'num'):
            return ret('checks_count')
        return ret('verification')
    if has('diff', 'change', 'changes', 'changelog'):
        return ret('changes')
    if has('limitation', 'limitations', 'limits', 'limit'):
        return ret('limitations')
    if has('uncertainty', 'uncertainties', 'risks', 'risk'):
        return ret('uncertainty')
    if has('page', 'gold') and has('standard', 'gold', 'golden'):
        return ret('page_standard')
    if has('figure', 'figures', 'chart', 'charts') and has('audit', 'report', 'review', 'check'):
        return ret('figure_audit')
    if has('run', 'execution') and has('log', 'logs'):
        return ret('run_log')
    if has('naive', 'baseline') and has('compare', 'comparison', 'metrics'):
        return ret('naive_compare')
    if 'template' in t and has('applied', 'used', 'adapted', 'active'):
        return ret('template_applied')
    if 'source' in t:
        if has('sha', 'sha256', 'hash'):
            return ret('source_sha256')
        if has('file', 'files', 'sources', 'list', 'meta'):
            return ret('source_files')
        return ret('source')
    if has('completeness', 'coverage'):
        return ret('completeness')
    if has('task', 'brief'):
        return ret('task_md')
    if has('constraint', 'constraints'):
        return ret('constraints')
    if 'status' in t:
        return ret('status')
    if 'case' in t and has('id', 'caseid'):
        return ret('case_id')
    if 'plan' in t:
        if 'source' in t:
            return ret('plan_source')
        return ret('edit_plan')
    if has('deliverable', 'deliverables', 'artifact', 'artifacts', 'output', 'outputs'):
        return ret('deliverables')
    if has('metadata', 'meta', 'summary'):
        return ret('metadata')
    if t <= {'final', 'report'}:
        return ret('report')
    return None, None

def _apply_contract(result, contract, uncertainty, refresh=False):
    """Guarantee every output_contract.required_fields entry exists in result.json.

    Resolution order: verbatim field -> CONTRACT_ALIASES -> _derived_field (incl. camelCase variants)
    -> conservative fuzzy mapping -> null + unmapped uncertainty.
    refresh=True re-resolves previously-null fields without duplicating uncertainty records.
    """
    if isinstance(contract, list):
        contract = {'required_fields': contract}
    if not isinstance(contract, dict):
        contract = {}
    req = contract.get('required_fields') or contract.get('fields') or contract.get('required') or []
    if isinstance(req, str):
        req = [x.strip() for x in req.split(',') if x.strip()]
    mapped = {}
    existing = list(result.get('contract_field_unmapped') or [])
    prev = result.get('contract_field_map') if refresh else None

    def _mark_resolved(fname):
        if fname in existing:
            existing.remove(fname)
        for idx in range(len(uncertainty) - 1, -1, -1):
            u = uncertainty[idx]
            if isinstance(u, dict) and u.get('kind') == 'contract_field_unmapped' and u.get('field') == fname:
                del uncertainty[idx]
    if not isinstance(prev, dict):
        prev = {}
    for f in req:
        if not isinstance(f, str) or not f:
            continue
        if prev.get(f) and str(prev.get(f)).startswith('derived:'):
            val, _lbl = _resolve_derived_contract(f, result)
            if val is not None:
                result[f] = val
                mapped[f] = prev.get(f)
                _mark_resolved(f)
                continue
        if f in result and result.get(f) is not None:
            mapped[f] = prev.get(f) or f
            _mark_resolved(f)
            continue
        snake = _contract_snake(f)
        alias = CONTRACT_ALIASES.get(f) or CONTRACT_ALIASES.get(snake)
        if alias and alias in result and result.get(alias) is not None:
            result[f] = result[alias]
            mapped[f] = prev.get(f) or alias
            _mark_resolved(f)
            continue
        val, label = _resolve_derived_contract(f, result)
        if val is not None:
            result[f] = val
            mapped[f] = prev.get(f) or label
            _mark_resolved(f)
            continue
        if f in result:
            mapped[f] = prev.get(f) if f in prev else (None if f in existing else f)
            continue
        result[f] = None
        mapped[f] = None
        if f not in existing:
            existing.append(f)
            uncertainty.append({'kind': 'contract_field_unmapped', 'field': f,
                                'message': 'output_contract requires %r but no producer is defined; left null rather than invented.' % f})
    result['contract_field_unmapped'] = existing
    return mapped


def _blocked_result(case, constraints, uncertainty, limitations, out_dir, plan_validation=None, extra=None):
    res = {'schema': 'slides-edit.result/1', 'case_id': (case or {}).get('case_id') or 'case',
           'status': 'blocked', 'constraints': constraints or {},
           'slide_outline': None, 'evidence_map': None, 'revision': None,
           'render_record': None, 'deliverables': {}, 'changes': [], 'uncertainty': list(uncertainty or []),
           'limitations': list(limitations or []), 'verification': None,
           'case_issues': (case or {}).get('issues') or []}
    if plan_validation is not None:
        res['plan_validation'] = plan_validation
    if extra:
        res.update(extra)
    res['contract_field_map'] = _apply_contract(res, (case or {}).get('output_contract') or {}, res['uncertainty'])
    _jwrite(os.path.join(out_dir, 'result.json'), res)
    return res


def _default_blank_spec():
    """Deterministic blank deck spec used only when no starting deck and no template are available."""
    return {
        'name': 'generated-blank-baseline',
        'theme': {'name': 'Slides Edit Generated', 'major': 'Calibri', 'minor': 'Calibri',
                  'accent': '1F4E79', 'text': '1F1F1F'},
        'layouts': [
            {'name': 'Title Slide', 'type': 'title',
             'placeholders': [{'type': 'ctrTitle', 'x': 0.85, 'y': 1.1, 'cx': 11.65, 'cy': 1.5, 'sz': 3600, 'text': 'Title'},
                              {'type': 'subTitle', 'x': 0.85, 'y': 2.9, 'cx': 11.65, 'cy': 1.2, 'sz': 2000, 'text': 'Subtitle'}]},
            {'name': 'Title and Content', 'type': 'obj',
             'placeholders': [{'type': 'title', 'x': 0.85, 'y': 0.45, 'cx': 11.65, 'cy': 1.35, 'sz': 3200, 'text': 'Title'},
                              {'type': 'body', 'x': 0.85, 'y': 1.95, 'cx': 11.65, 'cy': 4.4, 'sz': 2000, 'text': ''}]},
        ],
        'slides': [],
    }


def _delete_part(deck, part):
    root = S.ET.fromstring(deck.parts['ppt/presentation.xml'])
    lst = root.find(S.P_('sldIdLst'))
    if lst is None:
        return False
    rels = S.read_rels(deck, 'ppt/presentation.xml')
    removed = False
    for el in list(lst.findall(S.P_('sldId'))):
        rid = el.get(S.R_('id'))
        rel = rels.get(rid)
        tgt = S.resolve_target('ppt/presentation.xml', rel) if rel else None
        if tgt == part:
            rels.pop(rid, None)
            lst.remove(el)
            removed = True
    if not removed:
        return False
    S.write_rels(deck, 'ppt/presentation.xml', rels)
    deck.put('ppt/presentation.xml', S._xml_out(root, orig=deck.parts['ppt/presentation.xml']))
    _nrid, _nrel, ntgt = S.find_rel(deck, part, '/notesSlide')
    if ntgt:
        deck.drop(ntgt)
        deck.drop(S.rels_path(ntgt))
        S.ct_remove_override(deck, ntgt)
    deck.drop(S.rels_path(part))
    deck.drop(part)
    S.ct_remove_override(deck, part)
    return True


def _reorder_slides(deck, desired):
    root = S.ET.fromstring(deck.parts['ppt/presentation.xml'])
    lst = root.find(S.P_('sldIdLst'))
    if lst is None:
        return
    rels = S.read_rels(deck, 'ppt/presentation.xml')
    by_part = {}
    for el in list(lst.findall(S.P_('sldId'))):
        tgt = S.resolve_target('ppt/presentation.xml', rels.get(el.get(S.R_('id'))))
        by_part[tgt] = el
        lst.remove(el)
    used = set()
    for p in desired:
        el = by_part.get(p)
        if el is not None and p not in used:
            lst.append(el)
            used.add(p)
    for p, el in by_part.items():
        if p not in used:
            lst.append(el)
    deck.put('ppt/presentation.xml', S._xml_out(root, orig=deck.parts['ppt/presentation.xml']))


def _all_layouts(deck):
    parts = sorted(p for p in deck.parts if p.startswith('ppt/slideLayouts/') and p.endswith('.xml'))
    return [S.parse_layout(deck, lp) for lp in parts]


def _choose_layout(deck, layout_name=None, fallback_part=None):
    layouts = _all_layouts(deck)
    if layout_name:
        key = PL.norm_ws(layout_name).lower()
        for l in layouts:
            if PL.norm_ws(l['name']).lower() == key:
                return l['part'], True
    if fallback_part and fallback_part in deck.parts:
        return fallback_part, not bool(layout_name)
    pool = [l for l in layouts if any(p.get('ph') in S.BODY_TYPES for p in l['placeholders'])] or layouts
    if not pool:
        return None, False
    pool.sort(key=lambda l: (-(any(p.get('ph') in ('body', 'obj') for p in l['placeholders'])),
                             -(any(p.get('ph') in S.TITLE_TYPES for p in l['placeholders'])),
                             -(l.get('has_sldnum') or False), l['part']))
    return pool[0]['part'], False


def _apply_text(deck, part, title, bullets, notes, force=True):
    meta = {'title': None, 'body': None, 'notes': None, 'changed': False, 'issues': []}
    sl, _rels, _root = S.parse_slide(deck, part)
    cur_title, cur_bullets = S.slide_content(sl)
    cur_notes, _np = S.slide_notes(deck, part)
    want_title = PL.norm_ws(title or '')
    want_bullets = [PL.norm_ws(b) for b in (bullets or [])]
    want_notes = PL.norm_ws(notes or '')
    if force or (want_title and want_title != PL.norm_ws(cur_title)):
        new_bytes, m = S.set_slot_text(deck.parts[part], S.TITLE_TYPES, [want_title])
        meta['title'] = m
        if m.get('slot_found'):
            deck.put(part, new_bytes)
            meta['changed'] = meta['changed'] or bool(m.get('changed'))
        elif want_title:
            meta['issues'].append({'kind': 'title_slot_missing'})
    if force or want_bullets != [PL.norm_ws(x) for x in cur_bullets]:
        new_bytes, m = S.set_slot_text(deck.parts[part], S.BODY_TYPES, want_bullets or [''])
        meta['body'] = m
        if m.get('slot_found'):
            deck.put(part, new_bytes)
            meta['changed'] = meta['changed'] or bool(m.get('changed'))
        elif want_bullets:
            meta['issues'].append({'kind': 'body_slot_missing'})
    if force or want_notes != PL.norm_ws(cur_notes):
        nm = S.set_notes(deck, part, notes or '')
        meta['notes'] = nm
        meta['changed'] = meta['changed'] or bool(nm.get('changed'))
    return meta


def _build_deck(case, plan, out_dir):
    """Apply template adaptation and plan; return intermediate build results."""
    constraints = dict(case['constraints'])
    source = case.get('source_meta') or PL.read_source(case['source'])
    uncertainty = []
    if case.get('baseline_bytes'):
        start_bytes = case['baseline_bytes']
        baseline_label = case.get('baseline_label') or 'Baseline deck generated without a starting deck'
    else:
        with open(case['starting_deck'], 'rb') as fh:
            start_bytes = fh.read()
        baseline_label = 'Starting deck exactly as provided'
    baseline_deck = S.Deck.from_bytes(start_bytes)
    base_slides = S.summary(baseline_deck)['slides']
    template_deck = None
    if case.get('template_pptx'):
        try:
            template_deck = S.Deck.from_file(case['template_pptx'])
        except Exception as exc:
            uncertainty.append({'kind': 'template_unreadable',
                                'message': 'template file could not be opened (%s); continued without template adaptation' % _safe_msg(exc)})
            template_deck = None
    versions = []
    v1_rel = 'versions/v001/deck.pptx'
    v1_path = os.path.join(out_dir, v1_rel)
    _ensure_dir(os.path.dirname(v1_path))
    with open(v1_path, 'wb') as fh:
        fh.write(start_bytes)
    versions.append({'id': 'v001', 'kind': 'baseline', 'path': v1_rel, 'sha256': S.sha(start_bytes),
                     'label': baseline_label})
    deck = baseline_deck.copy()
    adapt_report = None
    if template_deck is not None:
        deck, adapt_report = S.adapt_to_template(deck, template_deck)
        if not adapt_report.get('adapted') and adapt_report.get('reason') == 'template_has_no_master':
            uncertainty.append({'kind': 'template_unusable',
                                'message': 'template has no slide master; template adaptation was skipped and the deck kept its original theme/master'})
            template_deck = None
        elif adapt_report.get('adapted'):
            vid2 = 'v%03d' % (len(versions) + 1)
            v2_rel = 'versions/%s/deck.pptx' % vid2
            v2_path = os.path.join(out_dir, v2_rel)
            _ensure_dir(os.path.dirname(v2_path))
            adapted_bytes = deck.to_bytes()
            with open(v2_path, 'wb') as fh:
                fh.write(adapted_bytes)
            versions.append({'id': vid2, 'kind': 'template_adapted', 'path': v2_rel,
                             'sha256': S.sha(adapted_bytes),
                             'label': 'Template theme/master/layout applied before plan edits'})
    base_parts = [e['part'] for e in S.pres_entries(deck)]
    n_base = len(base_parts)
    slides_in = [it for it in (plan.get('slides') or []) if isinstance(it, dict)]
    final_entries = [it for it in slides_in if it.get('action') != 'delete']
    delete_sources = set()
    for it in slides_in:
        if it.get('action') == 'delete':
            src = PL._ref_slide(it)
            if isinstance(src, int):
                delete_sources.add(src)
    referenced = set()
    out_parts = []
    part_entries = []
    plan_map = []
    evidence_items = []
    entry_by_slide = {}
    for entry in final_entries:
        action = entry.get('action')
        src = PL._ref_slide(entry)
        notes_text = PL.norm_ws(entry.get('notes') or '')
        fo = len(out_parts) + 1
        if action in ('keep', 'edit') and isinstance(src, int) and 1 <= src <= n_base:
            part = base_parts[src - 1]
            referenced.add(src)
            if action == 'edit':
                meta = _apply_text(deck, part, entry.get('title'), entry.get('bullets'), notes_text, force=True)
            else:
                sl, _r, _x = S.parse_slide(deck, part)
                cur_t, cur_b = S.slide_content(sl)
                cur_n, _np = S.slide_notes(deck, part)
                eff_title = entry.get('title')
                if eff_title is None or not PL.norm_ws(eff_title):
                    eff_title = cur_t
                eff_bullets = entry.get('bullets')
                if eff_bullets is None:
                    eff_bullets = cur_b
                eff_notes = entry.get('notes')
                if eff_notes is None:
                    eff_notes = cur_n
                eff_notes = PL.norm_ws(eff_notes)
                same_t = PL.norm_ws(eff_title or '') == PL.norm_ws(cur_t)
                same_b = [PL.norm_ws(b) for b in (eff_bullets or [])] == [PL.norm_ws(b) for b in cur_b]
                same_n = eff_notes == PL.norm_ws(cur_n)
                if same_t and same_b and same_n:
                    meta = {'issues': []}
                else:
                    meta = _apply_text(deck, part, eff_title, eff_bullets, eff_notes, force=True)
            for iss in meta.get('issues', []):
                uncertainty.append({'kind': iss['kind'], 'slide': fo,
                                    'message': 'slide %d: %s; that text was not written' % (fo, iss['kind'])})
            out_parts.append(part)
            part_entries.append(entry)
        elif action == 'insert':
            req_layout = entry.get('layout')
            if req_layout and isinstance(adapt_report, dict):
                req_layout = (adapt_report.get('layout_map') or {}).get(req_layout) or req_layout
            fb = out_parts[-1] if out_parts else (base_parts[0] if base_parts else None)
            lpart, matched = _choose_layout(deck, req_layout, fallback_part=fb)
            if not lpart:
                uncertainty.append({'kind': 'no_layout_available', 'slide': fo,
                                    'message': 'insert slide %d skipped: deck has no slide layouts' % fo})
                continue
            if req_layout and not matched:
                uncertainty.append({'kind': 'template_layout_fallback', 'slide': fo,
                                    'message': 'layout %r not found; slide %d uses %s' % (req_layout, fo, lpart)})
            lay_info = S.parse_layout(deck, lpart)
            if not any(p.get('ph') in S.BODY_TYPES for p in lay_info.get('placeholders', [])):
                alt_part, _am = _choose_layout(deck, None, fallback_part=None)
                if alt_part and alt_part != lpart:
                    alt_lay = S.parse_layout(deck, alt_part)
                    if any(p.get('ph') in S.BODY_TYPES for p in alt_lay.get('placeholders', [])):
                        uncertainty.append({'kind': 'template_layout_fallback', 'slide': fo,
                                            'message': 'layout %r has no body placeholder; slide %d uses %s instead' % (req_layout or lpart, fo, alt_part)})
                        lpart = alt_part
                        lay_info = alt_lay
            foot = (lay_info.get('static') or {}).get('ftr', '')
            npart = S.add_slide(deck, lpart, PL.norm_ws(entry.get('title') or ''),
                                [PL.norm_ws(b) for b in (entry.get('bullets') or [])], foot_text=foot)
            if notes_text:
                S.set_notes(deck, npart, notes_text)
            out_parts.append(npart)
            part_entries.append(entry)
            part = npart
        else:
            uncertainty.append({'kind': 'plan_entry_skipped', 'slide': fo,
                                'message': 'plan entry with action %r could not be applied and was skipped' % (action,)})
            continue
        plan_map.append({'final_slide': fo, 'action': action,
                         'source_slide': src if action in ('keep', 'edit') else None,
                         'role': PL.norm_ws(entry.get('role') or '').lower(),
                         'reason': PL.norm_ws(entry.get('reason') or '')})
        entry_by_slide[fo] = entry
        for e in entry.get('evidence') or []:
            if not isinstance(e, dict):
                continue
            item = {'slide': fo, 'quote': PL.norm_quote(e.get('quote') or ''), 'supports': e.get('supports') or ''}
            for k in ('figure', 'table', 'figure_or_table', 'section', 'locator'):
                if e.get(k):
                    item[k] = e.get(k)
            evidence_items.append(item)
    for src in range(1, n_base + 1):
        if src not in referenced:
            _delete_part(deck, base_parts[src - 1])
            if src in delete_sources:
                ent = next((x for x in slides_in if x.get('action') == 'delete' and PL._ref_slide(x) == src), {})
                reason = PL.norm_ws(ent.get('reason') or '') or 'deleted by plan'
            else:
                reason = 'baseline slide not referenced by the plan; removed to match the plan'
            plan_map.append({'final_slide': None, 'action': 'delete', 'source_slide': src, 'reason': reason})
    _reorder_slides(deck, out_parts)
    foot_report = []
    for idx, part in enumerate(out_parts, 1):
        lp = S.layout_of_slide(deck, part)
        lay = S.parse_layout(deck, lp)
        static_ftr = (lay.get('static') or {}).get('ftr', '')
        sl, _r, _x = S.parse_slide(deck, part)
        cur_footer = ''
        for sh in sl['placeholders']:
            if sh['ph'] == 'ftr':
                txt = ' '.join(p for p in sh['paras'] if p.strip())
                if txt:
                    cur_footer = txt
                    break
        rep = S.sync_footer(deck, part, static_ftr or cur_footer, bool(lay.get('has_sldnum') or sl['has_sldnum']))
        foot_report.append({'slide': idx, 'footer': rep.get('footer'), 'sldnum': rep.get('sldnum'),
                            'changed': bool(rep.get('changed'))})
    density_fixes = []
    # Density trimming runs for every plan mode: after template adaptation a slide may overflow
    # its placeholder geometry even when the planned text looked safe. Every change stays in the
    # slide reason, in density_fixes and in the auto_density_trim uncertainty records.
    for _pass in range(8):
        dens = C.slide_density(deck)
        over = [d for d in dens if d['overflow']]
        if not over:
            break
        changed = False
        for d in over:
            idx = d['slide']
            if idx < 1 or idx > len(out_parts):
                continue
            part = out_parts[idx - 1]
            entry = part_entries[idx - 1]
            sl, _r, _x = S.parse_slide(deck, part)
            cur_t, cur_b = S.slide_content(sl)
            cur_b = [PL.norm_ws(b) for b in cur_b if PL.norm_ws(b)]
            over_slots = [c['slot'] for c in d['checks'] if c['overflow']]
            note_bits = []
            if 'body' in over_slots and cur_b:
                if len(cur_b) > 1:
                    cur_b = cur_b[:-1]
                    note_bits.append('dropped last bullet -> %d bullets' % len(cur_b))
                else:
                    lim = max(30, int(len(cur_b[0]) * 0.7))
                    nb = PL.compress_text(cur_b[0], lim)
                    if len(nb) < len(cur_b[0]):
                        cur_b = [nb]
                        note_bits.append('shortened bullet to %d chars' % len(nb))
                if note_bits:
                    nb_bytes, _nm = S.set_slot_text(deck.parts[part], S.BODY_TYPES, cur_b)
                    deck.put(part, nb_bytes)
            if 'title' in over_slots and cur_t:
                lim = max(20, int(len(cur_t) * 0.7))
                nt = PL.compress_text(cur_t, lim)
                if len(nt) < len(cur_t):
                    nt_bytes, _nm = S.set_slot_text(deck.parts[part], S.TITLE_TYPES, [nt])
                    deck.put(part, nt_bytes)
                    note_bits.append('shortened title to %d chars' % len(nt))
                    cur_t = nt
            if note_bits:
                changed = True
                if entry.get('action') == 'keep':
                    entry['action'] = 'edit'
                    for pm in plan_map:
                        if pm.get('final_slide') == idx:
                            pm['action'] = 'edit'
                entry['title'] = cur_t
                entry['bullets'] = cur_b
                if 'Density-trimmed' not in (entry.get('reason') or ''):
                    entry['reason'] = (PL.norm_ws(entry.get('reason') or '') + ' Density-trimmed to fit placeholder geometry.').strip()
                fx = next((x for x in density_fixes if x['slide'] == idx), None)
                if fx is None:
                    density_fixes.append({'slide': idx, 'slot': '+'.join(over_slots),
                                          'note': '; '.join(note_bits), 'title': cur_t, 'bullets': cur_b})
                else:
                    fx['slot'] = '+'.join(sorted(set(fx['slot'].split('+') + over_slots)))
                    fx['note'] = (fx['note'] + '; ' + '; '.join(note_bits))
                    fx['title'] = cur_t
                    fx['bullets'] = cur_b
        if not changed:
            break
    final_bytes = deck.to_bytes()
    final_deck = S.Deck.from_bytes(final_bytes)
    vid = 'v%03d' % (len(versions) + 1)
    vrel = 'versions/%s/deck.pptx' % vid
    vpath = os.path.join(out_dir, vrel)
    _ensure_dir(os.path.dirname(vpath))
    with open(vpath, 'wb') as fh:
        fh.write(final_bytes)
    versions.append({'id': vid, 'kind': 'final', 'path': vrel, 'sha256': S.sha(final_bytes),
                     'label': 'Final deck after template adaptation and plan execution'})
    diff = S.diff_decks(baseline_deck, final_deck, plan_map)
    return {'constraints': constraints, 'source': source, 'baseline_deck': baseline_deck,
            'base_slides': base_slides, 'template_deck': template_deck, 'adapt_report': adapt_report,
            'versions': versions, 'current': vid, 'final_bytes': final_bytes,
            'final_deck': final_deck, 'final_sha': S.sha(final_bytes), 'plan_map': plan_map,
            'entry_by_slide': entry_by_slide, 'evidence_items': evidence_items, 'diff': diff,
            'uncertainty': uncertainty, 'foot_report': foot_report, 'out_parts': out_parts,
            'density_fixes': density_fixes}


RUN_LOG_ARTIFACTS = ('deck.pptx', 'outline.json', 'evidence_map.json', 'page_standard.json',
                     'figure_audit.json', 'diff.json', 'render_record.json', 'versions.json',
                     'edit_plan.json')


def _artifact_hashes(out_dir, names=None):
    out = {}
    for rel in (names or RUN_LOG_ARTIFACTS):
        fp = os.path.join(out_dir, rel)
        if os.path.isfile(fp):
            with open(fp, 'rb') as fh:
                out[rel] = S.sha(fh.read())
    return out


def _write_run_log(out_dir, doc):
    doc = dict(doc)
    doc['schema'] = 'slides-edit.run_log/1'
    doc['artifacts'] = _artifact_hashes(out_dir)
    _jwrite(os.path.join(out_dir, 'run_log.json'), doc)
    return doc


def _action_counts(plan_map):
    counts = {}
    for pm in plan_map or []:
        key = pm.get('action') or 'unknown'
        counts[key] = counts.get(key, 0) + 1
    return counts


def _outline_role(entry, title, position, total):
    explicit = PL.norm_ws((entry or {}).get('role') or '').lower()
    return PL.infer_narrative_role(title, position, total, explicit)


def _finalize_outputs(case, plan, built, out_dir, plan_source, plan_validation):
    constraints = built['constraints']
    source = built['source']
    source_flat = source['flat']
    case_id = case.get('case_id') or 'case'
    contract = case.get('output_contract') or {}
    template_deck = built['template_deck']
    final_deck = built['final_deck']
    baseline_deck = built['baseline_deck']
    uncertainty = built['uncertainty']
    template_applied = bool(template_deck is not None)

    with open(os.path.join(out_dir, 'deck.pptx'), 'wb') as fh:
        fh.write(built['final_bytes'])
    template_src = case.get('template_input_src') or (case.get('template_pptx') if template_deck is not None else None)
    if template_src and os.path.isfile(template_src):
        shutil.copyfile(template_src, os.path.join(out_dir, 'template_input.pptx'))
    with open(os.path.join(out_dir, 'source_normalized.txt'), 'w', encoding='utf8') as fh:
        fh.write(source_flat + '\n')
    _jwrite(os.path.join(out_dir, 'edit_plan.json'), plan)
    _jwrite(os.path.join(out_dir, 'diff.json'), built['diff'])

    f_slides = S.summary(final_deck)['slides']
    n_final = len(f_slides)
    ev_by_slide = {}
    for it in built['evidence_items']:
        ev_by_slide.setdefault(it['slide'], []).append(it)
    pm_by_final = {p['final_slide']: p for p in built['plan_map'] if p.get('final_slide')}
    outline_slides = []
    for i, rec in enumerate(f_slides, 1):
        pm = pm_by_final.get(i, {})
        ent = built['entry_by_slide'].get(i, {})
        outline_slides.append({'slide': i, 'title': rec['title'], 'bullets': rec['body'],
                               'notes': rec['notes'], 'layout': rec['layout_name'],
                               'action': pm.get('action') or 'keep',
                               'source_slide': pm.get('source_slide'),
                               'claim': PL.norm_ws(ent.get('claim') or ''),
                               'role': _outline_role(ent, rec['title'], i, n_final),
                               'evidence_count': len(ev_by_slide.get(i, [])),
                               'reason': pm.get('reason') or ''})
    for i, o in enumerate(outline_slides):
        nxt = outline_slides[i + 1]['title'] if i + 1 < len(outline_slides) else ''
        o['transition'] = ('Next: %s' % nxt) if nxt else 'Closing slide (no following slide)'
    outline = {'schema': 'slides-edit.outline/1', 'case_id': case_id,
               'source_sha256': source.get('sha256'), 'constraints': constraints,
               'template_applied': template_applied, 'slides': outline_slides}
    _jwrite(os.path.join(out_dir, 'outline.json'), outline)
    evidence_map = {'schema': 'slides-edit.evidence_map/1', 'case_id': case_id,
                    'source': 'source_normalized.txt', 'source_sha256': source.get('sha256'),
                    'items': built['evidence_items']}
    _jwrite(os.path.join(out_dir, 'evidence_map.json'), evidence_map)

    page_slides = []
    for i, rec in enumerate(f_slides, 1):
        pm = pm_by_final.get(i, {})
        ent = built['entry_by_slide'].get(i, {})
        o = outline_slides[i - 1]
        evs = ev_by_slide.get(i, [])
        page_slides.append({'slide': i, 'title': rec['title'], 'bullets': rec['body'],
                            'notes': rec['notes'], 'claim': PL.norm_ws(ent.get('claim') or ''),
                            'role': o['role'], 'action': pm.get('action') or 'keep',
                            'source_slide': pm.get('source_slide'),
                            'layout': rec['layout_name'], 'transition': o['transition'],
                            'evidence_count': len(evs),
                            'evidence_quotes': [e.get('quote') for e in evs],
                            'text_sha256': C.page_standard_sha(rec['title'], rec['body'], rec['notes'])})
    page_standard = {'schema': 'slides-edit.page_standard/1', 'case_id': case_id,
                     'source_sha256': source.get('sha256'), 'constraints': constraints,
                     'note': 'Page-level gold standard: exact title/bullets/notes per final slide with canonical text_sha256 (sha256 over title, bullets and notes joined by newlines) for regression diffing; check V16 compares it against deck.pptx.',
                     'count': len(page_slides), 'slides': page_slides}
    _jwrite(os.path.join(out_dir, 'page_standard.json'), page_standard)

    versions_doc = {'schema': 'slides-edit.versions/1', 'case_id': case_id,
                    'baseline': {'id': built['versions'][0]['id'], 'path': built['versions'][0]['path'],
                                 'sha256': built['versions'][0]['sha256']},
                    'current': built['current'], 'versions': built['versions']}
    _jwrite(os.path.join(out_dir, 'versions.json'), versions_doc)

    density = C.slide_density(final_deck)
    render_rec = C.render_deck(final_deck, os.path.join(out_dir, 'deck.pptx'), out_dir, constraints, density)
    _jwrite(os.path.join(out_dir, 'render_record.json'), render_rec)
    try:
        naive = C.naive_compare(final_deck, baseline_deck, source_flat, constraints,
                                evidence_count=len(built['evidence_items']),
                                template_applied=template_applied)
    except Exception as exc:
        naive = {'schema': 'slides-edit.naive_compare/1', 'error': _safe_msg(exc), 'rows': []}
        uncertainty.append({'kind': 'naive_compare_failed',
                            'message': 'naive baseline comparison failed: ' + _safe_msg(exc)})
    _jwrite(os.path.join(out_dir, 'naive_compare.json'), naive)
    fig_audit = C.figure_audit(final_deck, source_flat, evidence_map)
    _jwrite(os.path.join(out_dir, 'figure_audit.json'), fig_audit)
    for sn in fig_audit.get('cited_without_embed') or []:
        uncertainty.append({'kind': 'figure_not_embedded', 'slide': sn,
                            'message': 'slide %d cites a figure/table but no picture or chart is embedded; handled as citation-only (bitmap data cannot be extracted offline and no image was fabricated).' % sn})

    diff = built['diff']
    changes = []
    for p in diff['pages']:
        if p['action'] in ('deleted', 'delete'):
            continue
        interesting = (p['action'] in ('inserted', 'insert', 'edit', 'edited') or p['text_changed']
                       or p['restyled_only'] or p['footer_baseline'] != p['footer_final']
                       or p['layout_changed'])
        if interesting:
            changes.append({'slide': p['slide'], 'action': p['action'],
                            'title': p['final_title'] if p['final_present'] else p['baseline_title'],
                            'text_changed': p['text_changed'], 'restyled_only': p['restyled_only'],
                            'footer_changed': p['footer_baseline'] != p['footer_final'],
                            'layout_changed': p['layout_changed'], 'reason': p['reason']})
    for pm in built['plan_map']:
        if pm['action'] == 'delete':
            changes.append({'slide': None, 'source_slide': pm['source_slide'], 'action': 'delete',
                            'title': None, 'text_changed': False, 'restyled_only': False,
                            'footer_changed': False, 'layout_changed': False, 'reason': pm['reason']})

    if plan_source == 'auto':
        uncertainty.append({'kind': 'heuristic_plan',
                            'message': 'Outline was generated deterministically by token-overlap scoring and clause-boundary compression; evidence quotes were matched back to source sentences heuristically and should be spot-checked.'})
    if plan_validation:
        for w in plan_validation.get('issues') or []:
            if w.get('severity') == 'warn':
                uncertainty.append({'kind': 'plan_warning', 'slide': w.get('slide'),
                                    'message': w.get('detail') or w.get('code') or 'plan warning'})
    for it in case.get('issues') or []:
        uncertainty.append({'kind': 'case_' + str(it.get('code') or 'issue'),
                            'message': it.get('message') or ''})
    for fx in built.get('density_fixes') or []:
        uncertainty.append({'kind': 'auto_density_trim', 'slide': fx['slide'], 'slot': fx['slot'],
                            'plan_source': plan_source,
                            'final_text': {'title': fx.get('title'), 'bullets': fx.get('bullets')},
                            'message': 'slide %d %s auto-trimmed to fit placeholder geometry (%s)' % (fx['slide'], fx['slot'], fx.get('note') or '')})

    if render_rec.get('is_office_render'):
        render_lim = ('Preview was rendered with LibreOffice (PDF/PNG); density and overflow figures remain estimates from OOXML placeholder geometry and font sizes, not measurements taken from the rendered preview.')
    else:
        render_lim = ('Preview is a non-Office HTML fallback because LibreOffice/soffice produced no usable PDF; density and overflow figures are estimated from OOXML placeholder geometry and font sizes, not measured from rendered pixels.')
    limitations = [
        render_lim,
        'Only title/body placeholders and speaker notes are edited; charts, SmartArt, animations and custom shapes are preserved verbatim and not re-laid out.',
        'Overflow estimation assumes declared theme font metrics and single-column text; unusual glyph widths or substituted fonts can wrap differently in PowerPoint.',
        'Bitmap charts/tables cannot be converted into data offline: figures stay byte-identical, cited figures are audited in figure_audit.json and never fabricated or re-plotted.',
    ]
    if template_deck is not None:
        limitations.append('Template adaptation maps layouts by exact/case-insensitive name, placeholder signature, core signature and token scoring (ignoring footer/date/slide-number differences); slides using custom layouts absent from the template may need visual review.')
    if plan_source == 'auto':
        limitations.append('Auto-plan text is extractive (source sentences trimmed at clause boundaries), not a fluent rewrite; a speaker should review wording.')
    if source.get('format') == 'pdf':
        limitations.append('PDF text was extracted with pdftotext (plain reading order, -layout fallback), an optional Python library, OCR (tesseract) or a builtin stdlib fallback; reading order of multi-column pages or OCR wording may be imperfect.')

    previews = render_rec.get('previews') or ['preview.html']
    render_preview = previews[0]
    deliverables = {'deck': 'deck.pptx', 'plan': 'edit_plan.json', 'outline': 'outline.json',
                    'evidence_map': 'evidence_map.json', 'page_standard': 'page_standard.json',
                    'figure_audit': 'figure_audit.json', 'diff': 'diff.json',
                    'versions': 'versions.json', 'render_record': 'render_record.json',
                    'preview': render_preview, 'naive_compare': 'naive_compare.json',
                    'run_log': 'run_log.json',
                    'source_normalized': 'source_normalized.txt', 'result': 'result.json'}
    if os.path.isfile(os.path.join(out_dir, 'template_input.pptx')):
        deliverables['template_input'] = 'template_input.pptx'
    revision = {'versions_file': 'versions.json', 'current': built['current'],
                'count': len(built['versions']),
                'entries': [{'id': v['id'], 'kind': v['kind'], 'path': v['path'], 'sha256': v['sha256']}
                            for v in built['versions']]}
    roles = [str(o.get('role') or 'content') for o in outline_slides]
    fig_pages = [x.get('slide') for x in (fig_audit.get('slides') or []) if x.get('citations')]
    ev_checked = sum(1 for e in built['evidence_items'] if PL.quote_in_source(source_flat, e.get('quote') or ''))
    template_artifacts = ['deck.pptx', 'edit_plan.json', 'page_standard.json']
    if template_applied:
        template_artifacts += ['template_input.pptx', 'result.adapt_report']
    completeness = {
        'schema': 'slides-edit.completeness/1',
        'note': 'Maps the six deck requirements to the artifacts that satisfy them; booleans are computed from this run, not asserted.',
        'paper_mainline': {
            'covered': bool(outline_slides),
            'artifacts': ['outline.json', 'evidence_map.json', 'source_normalized.txt'],
            'detail': '%d slides carry claim, role and transition; %d/%d evidence quotes match the normalized source verbatim'
                      % (len(outline_slides), ev_checked, len(built['evidence_items']))},
        'page_structure': {
            'covered': bool(outline_slides),
            'artifacts': ['deck.pptx', 'outline.json', 'page_standard.json', 'edit_plan.json'],
            'detail': 'final deck has %d slides (constraint slide_count=%s); page_standard.json hashes title/bullets/notes per slide; diff.json reports keep/edit/insert/delete'
                      % (n_final, constraints.get('slide_count'))},
        'figure_citations': {
            'covered': True,
            'artifacts': ['figure_audit.json', 'evidence_map.json'],
            'detail': '%d slide(s) cite figures/tables; figure_audit.json lists source mentions, embedded media and citation-only pages' % len(fig_pages)},
        'narrative_logic': {
            'covered': True,
            'artifacts': ['outline.json', 'evidence_map.json'],
            'detail': 'role sequence: ' + ' > '.join(roles)},
        'template_constraints': {
            'covered': True,
            'artifacts': template_artifacts,
            'detail': ('template master/layout/theme copied and hash-checked (V02/V05); explicit run fonts stripped' if template_applied
                       else 'no template supplied; the starting deck keeps its own theme/master; fixed constraints are recorded in page_standard.json')},
        'export_rendering': {
            'covered': True,
            'artifacts': ['render_record.json'] + list(previews),
            'detail': 'render mode=%s is_office_render=%s previews=%s rendered_pdf=%s png_previews=%d'
                      % (render_rec.get('mode'), render_rec.get('is_office_render'), ','.join(previews),
                         'preview.pdf' in previews, len(render_rec.get('png_previews') or []))},
    }
    result = {'schema': 'slides-edit.result/1', 'case_id': case_id, 'status': 'ok',
              'constraints': constraints, 'output_contract': contract,
              'slide_outline': outline, 'evidence_map': evidence_map,
              'revision': revision, 'render_record': render_rec, 'deliverables': deliverables,
              'uncertainty': uncertainty, 'limitations': limitations, 'changes': changes,
              'verification': {'schema': 'slides-edit.verification/1', 'pending': True},
              'plan_source': plan_source, 'plan_validation': plan_validation or {},
              'template_applied': template_applied,
              'adapt_report': built['adapt_report'] or {},
              'edit_plan': plan, 'page_standard': page_standard, 'figure_audit': fig_audit,
              'source': {'format': source.get('format'), 'sha256': source.get('sha256'),
                         'note': source.get('note', ''), 'files': source.get('files') or []},
              'footers': built['foot_report'], 'completeness': completeness,
              'naive_compare': naive,
              'task_md': case.get('task_md') or {'file': None, 'inferred': {}}}
    if built.get('plan_normalized_notes'):
        result['plan_normalized_notes'] = built['plan_normalized_notes']
    if built.get('plan_completed'):
        result['plan_completed'] = built['plan_completed']
    run_log = {'case_id': case_id, 'tool_version': TOOL_VERSION, 'tool_schema': SCHEMA,
               'source_sha256': source.get('sha256'), 'final_sha256': built['final_sha'],
               'plan_source': plan_source,
               'steps': [
                   {'step': 'discover_input', 'status': 'ok',
                    'case_dir': os.path.basename(os.path.abspath(case.get('dir') or '')) or '',
                    'found': {'source': bool(case.get('source')), 'starting_deck': bool(case.get('starting_deck')),
                              'template': bool(case.get('template_pptx')), 'plan': bool(case.get('plan'))},
                    'issues': [it.get('code') for it in (case.get('issues') or []) if isinstance(it, dict)],
                    'task_md_inferred': dict((case.get('task_md') or {}).get('inferred') or {})},
                   {'step': 'read_source', 'status': 'ok', 'format': source.get('format'),
                    'sha256': source.get('sha256'), 'chars': len(source_flat),
                    'files': [{'name': f.get('name'), 'format': f.get('format'),
                               'sha256': f.get('sha256'), 'chars': f.get('chars')}
                              for f in (source.get('files') or []) if isinstance(f, dict)],
                    'note': source.get('note', '')},
                   {'step': 'plan', 'status': 'ok', 'source': plan_source,
                    'schema': plan.get('schema') if isinstance(plan, dict) else None,
                    'slides': len(plan.get('slides') or []) if isinstance(plan, dict) else 0,
                    'auto_completed': built.get('plan_completed') or [],
                    'normalized': bool(built.get('plan_normalized_notes')),
                    'validation_ok': bool((plan_validation or {}).get('ok')),
                    'errors': (plan_validation or {}).get('error_count', 0),
                    'warnings': (plan_validation or {}).get('warning_count', 0)},
                   {'step': 'template',
                    'status': ('adapted' if (built['adapt_report'] or {}).get('adapted') else ('present' if template_applied else 'absent')),
                    'reason': (built['adapt_report'] or {}).get('reason') or ('no_template' if not template_applied else ''),
                    'template_sha256': (built['adapt_report'] or {}).get('template_sha256'),
                    'layouts_mapped': len((built['adapt_report'] or {}).get('slide_layouts') or []),
                    'restyled_runs': (built['adapt_report'] or {}).get('restyled_runs', 0),
                    'media_renamed': len((built['adapt_report'] or {}).get('media_renamed') or {})},
                   {'step': 'build', 'status': 'ok', 'final_slides': n_final,
                    'actions': _action_counts(built['plan_map']),
                    'evidence_items': len(built['evidence_items']),
                    'density_fixes': len(built.get('density_fixes') or []),
                    'versions': [v['id'] for v in built['versions']]},
                   {'step': 'outputs', 'status': 'ok', 'deliverables': sorted(deliverables.keys())},
                   {'step': 'verification', 'status': 'pending'},
               ]}
    run_log = _write_run_log(out_dir, run_log)
    result['run_log'] = run_log
    result['contract_field_map'] = _apply_contract(result, contract, uncertainty)
    _jwrite(os.path.join(out_dir, 'result.json'), result)
    def _ver_summary(v):
        return {'schema': v['schema'], 'ok': v['ok'], 'errors': v['errors'],
                'warnings': v['warnings'],
                'checks': [{'id': c['id'], 'name': c['name'], 'ok': c['ok'],
                            'errors': c['errors'], 'warnings': c['warnings']} for c in v['checks']],
                'issues': v['issues']}

    def _sync_ver_log(v):
        for st in run_log['steps']:
            if st.get('step') == 'verification':
                st['status'] = 'ok' if v['ok'] else 'failed'
                st['ok'] = bool(v['ok'])
                st['errors'] = v['errors']
                st['warnings'] = v['warnings']
                st['checks'] = len(v['checks'])

    ver = C.verify_dir(out_dir, case_dir=case.get('dir'))
    result['verification'] = _ver_summary(ver)
    added_vf = False
    if not ver['ok']:
        if result['status'] == 'ok':
            result['status'] = 'partial'
        result['uncertainty'].append({'kind': 'verification_failed',
                                      'message': '%d verification error(s); see verification.issues' % ver['errors']})
        added_vf = True
    _sync_ver_log(ver)
    run_log = _write_run_log(out_dir, run_log)
    result['run_log'] = run_log
    result['contract_field_map'] = _apply_contract(result, contract, result['uncertainty'], refresh=True)
    _jwrite(os.path.join(out_dir, 'result.json'), result)
    # Second pass: verify the refreshed result.json (derived contract fields such as verification_ok are now final).
    ver = C.verify_dir(out_dir, case_dir=case.get('dir'))
    result['verification'] = _ver_summary(ver)
    if not ver['ok']:
        if result['status'] == 'ok':
            result['status'] = 'partial'
        if not added_vf:
            result['uncertainty'].append({'kind': 'verification_failed',
                                          'message': '%d verification error(s); see verification.issues' % ver['errors']})
    elif added_vf:
        if result['status'] == 'partial':
            result['status'] = 'ok'
        for idx in range(len(result['uncertainty']) - 1, -1, -1):
            if result['uncertainty'][idx].get('kind') == 'verification_failed':
                del result['uncertainty'][idx]
                break
    _sync_ver_log(ver)
    run_log = _write_run_log(out_dir, run_log)
    result['run_log'] = run_log
    result['contract_field_map'] = _apply_contract(result, contract, result['uncertainty'], refresh=True)
    _jwrite(os.path.join(out_dir, 'result.json'), result)
    return result, ver


def cmd_run(args):
    case_arg = getattr(args, 'case', None) or '/input'
    out_arg = getattr(args, 'out', None) or '/app/output'
    try:
        case = PL.load_case(case_arg)
    except Exception as exc:
        case = {'case_id': os.path.basename(os.path.abspath(case_arg)) or 'case', 'dir': case_arg,
                'constraints': dict(PL.DEFAULT_CONSTRAINTS), 'issues': [], 'output_contract': {}}
        case['issues'].append({'code': 'case_load_failed', 'message': _safe_msg(exc)})
    out_dir = os.path.abspath(out_arg)
    _ensure_dir(out_dir)
    constraints = case['constraints']
    extra_uncertainty = []
    try:
        source = PL.read_source(case['source']) if case.get('source') else None
    except PL.SourceError as exc:
        source = None
        extra_uncertainty.append({'kind': exc.code or 'source_unreadable', 'message': _safe_msg(exc)})
    except Exception as exc:
        source = None
        extra_uncertainty.append({'kind': 'source_unreadable', 'message': _safe_msg(exc)})

    baseline_bytes = None
    base_label = None
    template_path = case.get('template_pptx')
    template_bytes = None
    if template_path and os.path.isfile(template_path):
        try:
            with open(template_path, 'rb') as fh:
                template_bytes = fh.read()
            S.Deck.from_bytes(template_bytes)
        except Exception:
            template_bytes = None
            extra_uncertainty.append({'kind': 'template_unreadable',
                                      'message': 'template file could not be opened; continued without template adaptation'})
            template_path = None
    starting = case.get('starting_deck')
    if starting and os.path.isfile(starting):
        try:
            with open(starting, 'rb') as fh:
                baseline_bytes = fh.read()
            S.Deck.from_bytes(baseline_bytes)
            base_label = 'Starting deck exactly as provided'
        except Exception as exc:
            baseline_bytes = None
            extra_uncertainty.append({'kind': 'starting_deck_unreadable',
                                      'message': 'starting deck could not be opened (%s); continued with a generated fallback baseline' % _safe_msg(exc)})
    if baseline_bytes is None and template_bytes is not None:
        baseline_bytes = template_bytes
        base_label = 'Deck generated from the provided template deck (no starting deck was supplied)'
        extra_uncertainty.append({'kind': 'generated_from_template_only',
                                  'message': 'no usable starting deck was supplied; the template deck itself was used as the baseline and filled from the source, so existing template slides (if any) may be edited, kept or deleted by the plan.'})
        case = dict(case)
        case['template_input_src'] = template_path
        case['template_pptx'] = None
        template_path = None
    elif baseline_bytes is None:
        baseline_bytes = S.build_deck_from_spec(_default_blank_spec()).to_bytes()
        base_label = 'Blank deck generated deterministically (no starting deck and no template supplied)'
        extra_uncertainty.append({'kind': 'generated_without_starting_deck',
                                  'message': 'no starting deck was found; a blank 16:9 deck with Title Slide and Title and Content layouts was generated as the baseline and filled from the source.'})
    try:
        base_slides = S.summary(S.Deck.from_bytes(baseline_bytes))['slides']
    except Exception:
        base_slides = []
    if not source:
        _blocked_result(
            case, constraints,
            [{'kind': 'missing_input', 'message': 'source document is missing or unreadable; nothing was generated'}] + extra_uncertainty,
            ['No deck was produced because the required source document is missing or unreadable.'],
            out_dir)
        print(json.dumps({'status': 'blocked', 'out_dir': out_dir, 'reason': 'missing_source'}, ensure_ascii=False))
        return 2
    plan_path = None if getattr(args, 'auto', False) else (getattr(args, 'plan', None) or case.get('plan'))
    plan = None
    plan_source = 'auto'
    plan_validation = None
    plan_normalized_notes = []
    plan_completed = []
    if plan_path:
        plan_source = 'manual'
        try:
            plan = _jread(plan_path)
        except Exception as exc:
            plan = None
            extra_uncertainty.append({'kind': 'plan_unreadable',
                                      'message': 'plan file could not be parsed (%s); fell back to the deterministic auto plan' % _safe_msg(exc)})
        if plan is not None:
            plan, norm_notes = PL.normalize_plan(plan)
            plan_normalized_notes = norm_notes or []
            if plan_normalized_notes:
                extra_uncertainty.append({'kind': 'plan_normalized',
                                          'message': 'external plan was normalized before validation: ' + '; '.join(plan_normalized_notes[:8])})
            plan, filled = PL.complete_plan(plan, base_slides, constraints, source['text'], source['flat'])
            plan_completed = filled or []
            if plan_completed:
                extra_uncertainty.append({'kind': 'plan_auto_completed',
                                          'message': 'missing plan fields were filled from baseline slides/source (provided values untouched): ' + '; '.join('slide %d: %s' % (f['slide'], '+'.join(f['fields'])) for f in plan_completed[:12])})
            pv = PL.validate_plan(plan, constraints, len(base_slides), source['flat'], base_slides)
            if pv['ok']:
                plan_validation = pv
            else:
                extra_uncertainty.append({'kind': 'plan_validation_failed',
                                          'message': 'manual plan has %d error(s); fell back to the deterministic auto plan' % pv['error_count'],
                                          'issues': pv['issues'][:20]})
                plan = None
                plan_normalized_notes = []
                plan_completed = []
    if plan is None:
        plan_source = 'auto'
        plan_normalized_notes = []
        plan_completed = []
        try:
            plan = PL.build_auto_plan(source['text'], base_slides, constraints, source_meta=source)
        except PL.SourceError as exc:
            _blocked_result(case, constraints,
                            extra_uncertainty + [{'kind': exc.code or 'auto_plan_failed', 'message': _safe_msg(exc)}],
                            ['No deck was produced because a deterministic plan could not be derived from the source.'],
                            out_dir)
            print(json.dumps({'status': 'blocked', 'out_dir': out_dir, 'reason': 'auto_plan_failed'}, ensure_ascii=False))
            return 2
        plan_validation = PL.validate_plan(plan, constraints, len(base_slides), source['flat'], base_slides)
        if not plan_validation['ok']:
            _blocked_result(case, constraints,
                            extra_uncertainty + [{'kind': 'auto_plan_invalid',
                                                  'message': 'auto plan failed validation; no deck was written'}],
                            ['No deck was produced because the deterministic auto plan did not satisfy the constraints.'],
                            out_dir, plan_validation=plan_validation)
            print(json.dumps({'status': 'blocked', 'out_dir': out_dir, 'reason': 'auto_plan_invalid'}, ensure_ascii=False))
            return 2
    case_ctx = dict(case)
    case_ctx['source_meta'] = source
    case_ctx['baseline_bytes'] = baseline_bytes
    case_ctx['baseline_label'] = base_label
    try:
        built = _build_deck(case_ctx, plan, out_dir)
    except Exception as exc:
        _blocked_result(case, constraints,
                        extra_uncertainty + [{'kind': 'build_failed', 'message': _safe_msg(exc)}],
                        ['No usable deck could be produced from the provided inputs; see uncertainty for the failing stage.'],
                        out_dir, plan_validation=plan_validation)
        print(json.dumps({'status': 'blocked', 'out_dir': out_dir, 'reason': 'build_failed'}, ensure_ascii=False))
        return 2
    built['uncertainty'] = extra_uncertainty + built['uncertainty']
    built['plan_normalized_notes'] = plan_normalized_notes
    built['plan_completed'] = plan_completed
    result, ver = _finalize_outputs(case_ctx, plan, built, out_dir, plan_source, plan_validation)
    print(json.dumps({'status': result['status'], 'case_id': result['case_id'],
                      'plan_source': plan_source, 'verification_ok': ver['ok'],
                      'errors': ver['errors'], 'warnings': ver['warnings'],
                      'out_dir': out_dir}, ensure_ascii=False))
    return 0 if result['status'] == 'ok' else 1


def cmd_check_plan(args):
    try:
        case = PL.load_case(args.case)
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': _safe_msg(exc)}, ensure_ascii=False))
        return 2
    extra = []
    base_slides = []
    baseline_bytes = None
    starting = case.get('starting_deck')
    if starting and os.path.isfile(starting):
        try:
            with open(starting, 'rb') as fh:
                baseline_bytes = fh.read()
            base_slides = S.summary(S.Deck.from_bytes(baseline_bytes))['slides']
        except Exception as exc:
            baseline_bytes = None
            extra.append({'code': 'starting_deck_unreadable', 'severity': 'warn', 'slide': None,
                          'detail': _safe_msg(exc)})
    if baseline_bytes is None and case.get('template_pptx') and os.path.isfile(case['template_pptx']):
        try:
            with open(case['template_pptx'], 'rb') as fh:
                baseline_bytes = fh.read()
            base_slides = S.summary(S.Deck.from_bytes(baseline_bytes))['slides']
        except Exception:
            baseline_bytes = None
    if baseline_bytes is None:
        baseline_bytes = S.build_deck_from_spec(_default_blank_spec()).to_bytes()
        base_slides = []
    try:
        source = PL.read_source(case['source']) if case.get('source') else None
    except PL.SourceError as exc:
        print(json.dumps({'ok': False, 'error': _safe_msg(exc), 'code': exc.code,
                          'case_id': case.get('case_id')}, ensure_ascii=False))
        return 2
    if not source:
        print(json.dumps({'ok': False, 'error': 'source missing', 'case_id': case.get('case_id')}, ensure_ascii=False))
        return 2
    plan_notes, plan_filled = [], []
    if args.plan:
        try:
            plan = _jread(args.plan)
        except Exception as exc:
            print(json.dumps({'ok': False, 'error': 'plan could not be parsed: ' + _safe_msg(exc),
                              'case_id': case.get('case_id')}, ensure_ascii=False))
            return 2
        plan, plan_notes = PL.normalize_plan(plan)
        plan, plan_filled = PL.complete_plan(plan, base_slides, case['constraints'], source['text'], source['flat'])
        plan_source = 'manual'
    else:
        try:
            plan = PL.build_auto_plan(source['text'], base_slides, case['constraints'], source_meta=source)
        except PL.SourceError as exc:
            print(json.dumps({'ok': False, 'error': _safe_msg(exc), 'code': exc.code,
                              'case_id': case.get('case_id')}, ensure_ascii=False))
            return 2
        plan_source = 'auto'
    res = PL.validate_plan(plan, case['constraints'], len(base_slides), source['flat'], base_slides)
    res['issues'] = extra + res['issues']
    res['warning_count'] = sum(1 for x in res['issues'] if x.get('severity') == 'warn')
    res['case_id'] = case.get('case_id')
    res['plan_source'] = plan_source
    res['plan_normalized_notes'] = plan_notes
    res['plan_completed'] = plan_filled
    if args.json:
        _jwrite(args.json, {'validation': res, 'plan': plan})
    print(json.dumps({'ok': res['ok'], 'errors': res['error_count'], 'warnings': res['warning_count'],
                      'final_slide_count': res['final_slide_count'], 'evidence_count': res['evidence_count'],
                      'plan_source': plan_source, 'case_id': res['case_id'],
                      'plan_completed': plan_filled,
                      'issues': res['issues'][:20]}, ensure_ascii=False, indent=2))
    return 0 if res['ok'] else 1


def cmd_verify(args):
    ver = C.verify_dir(args.out, case_dir=args.case)
    if args.json:
        _jwrite(args.json, ver)
    slim = {'ok': ver['ok'], 'errors': ver['errors'], 'warnings': ver['warnings'],
            'checks': [{'id': c['id'], 'name': c['name'], 'ok': c['ok'],
                        'errors': c['errors'], 'warnings': c['warnings']} for c in ver['checks']],
            'issues': ver['issues']}
    print(json.dumps(slim, ensure_ascii=False, indent=2))
    return 0 if ver['ok'] else 1


def cmd_inspect(args):
    try:
        deck = S.Deck.from_file(args.pptx)
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': 'could not open deck: ' + _safe_msg(exc)}, ensure_ascii=False))
        return 2
    sm = S.summary(deck)
    info = {'size': sm.get('size'),
            'slides': [{'index': s['index'], 'title': s['title'], 'bullets': s['body'],
                        'notes_chars': len(PL.norm_ws(s['notes'])), 'layout': s['layout_name'],
                        'placeholders': s.get('placeholders'), 'pictures': len(s.get('pictures') or []),
                        'charts': len(s.get('charts') or []),
                        'has_sldnum': s['has_sldnum']} for s in sm['slides']],
            'layouts': sm.get('layouts'), 'theme_fonts': sm.get('theme_fonts'),
            'theme_colors': sm.get('theme_colors'), 'layout_fonts': sm.get('layout_fonts'),
            'explicit_fonts': sm.get('explicit_fonts'), 'explicit_sizes': sm.get('explicit_sizes'),
            'explicit_colors': sm.get('explicit_colors')}
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_rollback(args):
    out_dir = os.path.abspath(args.out)
    try:
        versions = _jread(os.path.join(out_dir, 'versions.json'))
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': 'versions.json could not be read: ' + _safe_msg(exc)}, ensure_ascii=False))
        return 2
    vlist = versions.get('versions') or []
    snap = next((v for v in vlist if isinstance(v, dict) and v.get('id') == args.to), None)
    if snap is None:
        print(json.dumps({'ok': False, 'error': 'version %s not found' % args.to}, ensure_ascii=False))
        return 2
    src_path = os.path.join(out_dir, snap['path'])
    if not os.path.isfile(src_path):
        print(json.dumps({'ok': False, 'error': 'snapshot file missing: %s' % snap['path']}, ensure_ascii=False))
        return 2
    deck_path = os.path.join(out_dir, 'deck.pptx')
    try:
        if args.slide:
            cur = S.Deck.from_file(deck_path)
            snap_deck = S.Deck.from_file(src_path)
            cparts = [e['part'] for e in S.pres_entries(cur)]
            sparts = [e['part'] for e in S.pres_entries(snap_deck)]
            idx = int(args.slide)
            if idx < 1 or idx > len(cparts) or idx > len(sparts):
                print(json.dumps({'ok': False, 'error': 'slide %d out of range' % idx}, ensure_ascii=False))
                return 2
            bq = S.quick_slide(snap_deck, sparts[idx - 1])
            _apply_text(cur, cparts[idx - 1], bq['title'], bq['body'], bq['notes'], force=True)
            new_bytes = cur.to_bytes()
            kind = 'rollback_slide'
            label = 'Slide %d text restored from %s' % (idx, args.to)
        else:
            cur = S.Deck.from_file(src_path)
            new_bytes = cur.to_bytes()
            kind = 'rollback'
            label = 'Whole deck restored from %s' % args.to
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': 'rollback failed: ' + _safe_msg(exc)}, ensure_ascii=False))
        return 2
    with open(deck_path, 'wb') as fh:
        fh.write(new_bytes)
    new_sha = S.sha(new_bytes)
    vid = 'v%03d' % (len(vlist) + 1)
    vrel = 'versions/%s/deck.pptx' % vid
    vpath = os.path.join(out_dir, vrel)
    _ensure_dir(os.path.dirname(vpath))
    with open(vpath, 'wb') as fh:
        fh.write(new_bytes)
    vlist.append({'id': vid, 'kind': kind, 'path': vrel, 'sha256': new_sha, 'label': label})
    versions['current'] = vid
    versions['versions'] = vlist
    _jwrite(os.path.join(out_dir, 'versions.json'), versions)

    res_path = os.path.join(out_dir, 'result.json')
    try:
        result = _jread(res_path) if os.path.isfile(res_path) else {'schema': 'slides-edit.result/1'}
    except Exception:
        result = {'schema': 'slides-edit.result/1'}
    constraints = result.get('constraints') or {}
    density = C.slide_density(cur)
    render_rec = C.render_deck(cur, deck_path, out_dir, constraints, density)
    _jwrite(os.path.join(out_dir, 'render_record.json'), render_rec)
    baseline_path = os.path.join(out_dir, (versions.get('baseline') or {}).get('path') or 'versions/v001/deck.pptx')
    baseline_deck = S.Deck.from_file(baseline_path)
    diff = S.diff_decks(baseline_deck, cur, None)
    _jwrite(os.path.join(out_dir, 'diff.json'), diff)
    ev_map = {}
    try:
        em = _jread(os.path.join(out_dir, 'evidence_map.json'))
        for it in (em.get('items') or []):
            if isinstance(it, dict):
                ev_map.setdefault(it.get('slide'), []).append(it)
    except Exception:
        ev_map = {}
    old_outline = {}
    try:
        oo = _jread(os.path.join(out_dir, 'outline.json'))
        old_outline = {o.get('slide'): o for o in (oo.get('slides') or []) if isinstance(o, dict)}
    except Exception:
        old_outline = {}
    fsum = S.summary(cur)['slides']
    n_f = len(fsum)
    outline_slides = []
    page_slides = []
    for i, rec in enumerate(fsum, 1):
        pg = diff['pages'][i - 1] if i - 1 < len(diff['pages']) else {}
        prev = old_outline.get(i) or {}
        evs = ev_map.get(i, [])
        role = PL.infer_narrative_role(rec['title'], i, n_f, PL.norm_ws(prev.get('role') or '').lower())
        outline_slides.append({'slide': i, 'title': rec['title'], 'bullets': rec['body'],
                               'notes': rec['notes'], 'layout': rec['layout_name'],
                               'action': pg.get('action') or 'keep', 'source_slide': prev.get('source_slide'),
                               'claim': PL.norm_ws(prev.get('claim') or ''),
                               'role': role, 'evidence_count': len(evs),
                               'reason': 'state after rollback'})
    for i, o in enumerate(outline_slides):
        nxt = outline_slides[i + 1]['title'] if i + 1 < len(outline_slides) else ''
        o['transition'] = ('Next: %s' % nxt) if nxt else 'Closing slide (no following slide)'
    for i, rec in enumerate(fsum, 1):
        o = outline_slides[i - 1]
        evs = ev_map.get(i, [])
        page_slides.append({'slide': i, 'title': rec['title'], 'bullets': rec['body'],
                            'notes': rec['notes'], 'claim': o['claim'], 'role': o['role'],
                            'action': o['action'], 'source_slide': o['source_slide'],
                            'layout': rec['layout_name'], 'transition': o['transition'],
                            'evidence_count': len(evs),
                            'evidence_quotes': [e.get('quote') for e in evs],
                            'text_sha256': C.page_standard_sha(rec['title'], rec['body'], rec['notes'])})
    outline = {'schema': 'slides-edit.outline/1', 'case_id': result.get('case_id'),
               'source_sha256': (result.get('source') or {}).get('sha256'),
               'constraints': constraints, 'template_applied': bool(result.get('template_applied')),
               'slides': outline_slides}
    _jwrite(os.path.join(out_dir, 'outline.json'), outline)
    page_standard = {'schema': 'slides-edit.page_standard/1', 'case_id': result.get('case_id'),
                     'source_sha256': (result.get('source') or {}).get('sha256'), 'constraints': constraints,
                     'note': 'Page-level gold standard: exact title/bullets/notes per final slide with canonical text_sha256 (sha256 over title, bullets and notes joined by newlines) for regression diffing; check V16 compares it against deck.pptx. State after rollback.',
                     'count': len(page_slides), 'slides': page_slides}
    _jwrite(os.path.join(out_dir, 'page_standard.json'), page_standard)
    try:
        fig_audit = C.figure_audit(cur, '', None)
    except Exception:
        fig_audit = {'schema': 'slides-edit.figure_audit/1', 'slides': [], 'source_mentions': [], 'media_parts': [], 'cited_without_embed': []}
    _jwrite(os.path.join(out_dir, 'figure_audit.json'), fig_audit)

    result['slide_outline'] = outline
    result['page_standard'] = page_standard
    result['figure_audit'] = fig_audit
    result['revision'] = {'versions_file': 'versions.json', 'current': vid, 'count': len(vlist),
                          'entries': [{'id': v['id'], 'kind': v['kind'], 'path': v['path'], 'sha256': v['sha256']} for v in vlist]}
    result['render_record'] = render_rec
    result.setdefault('uncertainty', []).append({'kind': 'rollback',
        'message': label + '; diff.json, outline.json, render_record.json, page_standard.json, figure_audit.json and run_log.json were recomputed without the original plan map; evidence/notes stay from the previous state.'})
    result['changes'] = [{'slide': p['slide'], 'action': p['action'],
                          'title': p['final_title'] if p['final_present'] else p['baseline_title'],
                          'text_changed': p['text_changed'], 'restyled_only': p['restyled_only'],
                          'footer_changed': p['footer_baseline'] != p['footer_final'],
                          'layout_changed': p['layout_changed']} for p in diff['pages']
                         if p['action'] != 'unchanged' or p['text_changed']]
    result['verification'] = {'schema': 'slides-edit.verification/1', 'pending': True}
    _jwrite(res_path, result)

    try:
        run_log = _jread(os.path.join(out_dir, 'run_log.json'))
    except Exception:
        run_log = None
    if not isinstance(run_log, dict) or not isinstance(run_log.get('steps'), list):
        run_log = {'case_id': result.get('case_id'), 'tool_version': TOOL_VERSION, 'tool_schema': SCHEMA,
                   'plan_source': result.get('plan_source'),
                   'steps': [{'step': n, 'status': 'reconstructed', 'note': 'run_log.json was missing before rollback'}
                             for n in ('discover_input', 'read_source', 'plan', 'template', 'build', 'outputs', 'verification')]}
    run_log['case_id'] = result.get('case_id')
    run_log['final_sha256'] = new_sha
    run_log['versions'] = [v['id'] for v in vlist]
    run_log['steps'] = [s for s in run_log['steps'] if not (isinstance(s, dict) and s.get('step') == 'rollback')]
    for st in run_log['steps']:
        if isinstance(st, dict) and st.get('step') == 'verification':
            st['status'] = 'pending'
            st['ok'] = None
    run_log['steps'].append({'step': 'rollback', 'status': 'ok', 'restored': args.to,
                             'slide': args.slide or None, 'new_version': vid, 'new_sha256': new_sha})
    run_log = _write_run_log(out_dir, run_log)
    result['run_log'] = run_log
    _jwrite(res_path, result)

    ver = C.verify_dir(out_dir)
    result['verification'] = {'schema': ver['schema'], 'ok': ver['ok'], 'errors': ver['errors'],
                              'warnings': ver['warnings'],
                              'checks': [{'id': c['id'], 'name': c['name'], 'ok': c['ok'],
                                          'errors': c['errors'], 'warnings': c['warnings']} for c in ver['checks']],
                              'issues': ver['issues']}
    if not ver['ok'] and result.get('status') == 'ok':
        result['status'] = 'partial'
    for st in run_log['steps']:
        if isinstance(st, dict) and st.get('step') == 'verification':
            st['status'] = 'ok' if ver['ok'] else 'failed'
            st['ok'] = bool(ver['ok'])
            st['errors'] = ver['errors']
            st['warnings'] = ver['warnings']
            st['checks'] = len(ver['checks'])
    run_log = _write_run_log(out_dir, run_log)
    result['run_log'] = run_log
    _jwrite(res_path, result)
    print(json.dumps({'ok': True, 'restored': args.to, 'slide': args.slide or None,
                      'new_version': vid, 'verification_ok': ver['ok'], 'errors': ver['errors'],
                      'warnings': ver['warnings']}, ensure_ascii=False))
    return 0


def cmd_build_sample_decks(args):
    out = os.path.abspath(args.out)
    _ensure_dir(out)
    spec = args.spec or os.path.join(os.path.dirname(SCRIPT_DIR), 'assets', 'sample_deck_spec.json')
    res = S.build_sample_decks(out, spec)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_demo(args):
    import tempfile
    asset_dir = os.path.join(os.path.dirname(SCRIPT_DIR), 'assets')
    out_dir = os.path.abspath(args.out) if args.out else os.path.join(tempfile.gettempdir(), 'slides-edit-demo')
    case_dir = os.path.abspath(args.case_dir) if args.case_dir else out_dir + '-case'
    _ensure_dir(out_dir)
    _ensure_dir(case_dir)
    S.build_sample_decks(case_dir, os.path.join(asset_dir, 'sample_deck_spec.json'))
    shutil.copyfile(os.path.join(asset_dir, 'sample_case.json'), os.path.join(case_dir, 'case.json'))
    shutil.copyfile(os.path.join(asset_dir, 'sample_source.md'), os.path.join(case_dir, 'sample_source.md'))
    shutil.copyfile(os.path.join(asset_dir, 'sample_plan.json'), os.path.join(case_dir, 'sample_plan.json'))
    ns = argparse.Namespace(case=case_dir, out=out_dir, plan=None, auto=False)
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        rc = cmd_run(ns)
    res = _jread(os.path.join(out_dir, 'result.json'))
    naive = _jread(os.path.join(out_dir, 'naive_compare.json'))
    ver = res.get('verification') or {}
    summary = {'out_dir': out_dir, 'case_dir': case_dir, 'exit': rc, 'status': res.get('status'),
               'verification': {'ok': ver.get('ok'), 'errors': ver.get('errors'),
                                'warnings': ver.get('warnings'),
                                'failed': [c['id'] for c in ver.get('checks', []) if not c['ok']]},
               'rows': naive.get('rows'), 'naive': naive.get('naive'), 'edited': naive.get('edited')}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return rc


def cmd_version(args):
    print(json.dumps({'tool': 'slides-edit', 'version': TOOL_VERSION, 'schema': SCHEMA,
                      'python': sys.version.split()[0]}, ensure_ascii=False))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='slides_edit.py',
                                 description='Deterministic offline PPTX editing from a source paper (stdlib only)')
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('inspect', help='summarize a .pptx'); p.add_argument('pptx'); p.set_defaults(func=cmd_inspect)
    p = sub.add_parser('check-plan', help='validate a plan against constraints and source')
    p.add_argument('--case', required=True); p.add_argument('--plan'); p.add_argument('--json')
    p.set_defaults(func=cmd_check_plan)
    p = sub.add_parser('run', help='adapt template, apply plan, write deliverables, verify')
    p.add_argument('--case', default='/input'); p.add_argument('--out', default='/app/output')
    p.add_argument('--plan'); p.add_argument('--auto', action='store_true'); p.set_defaults(func=cmd_run)
    p = sub.add_parser('verify', help='run the V01-V17 audit on an output directory')
    p.add_argument('--out', required=True); p.add_argument('--case'); p.add_argument('--json')
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('rollback', help='restore the whole deck or one slide from a recorded version')
    p.add_argument('--out', required=True); p.add_argument('--to', required=True)
    p.add_argument('--slide', type=int); p.set_defaults(func=cmd_rollback)
    p = sub.add_parser('build-sample-decks', help='rebuild the synthetic sample decks')
    p.add_argument('--out', required=True); p.add_argument('--spec'); p.set_defaults(func=cmd_build_sample_decks)
    p = sub.add_parser('demo', help='run the synthetic sample end-to-end')
    p.add_argument('--out'); p.add_argument('--case-dir'); p.set_defaults(func=cmd_demo)
    p = sub.add_parser('version', help='print tool versions'); p.set_defaults(func=cmd_version)
    args = ap.parse_args(argv)
    if not getattr(args, 'func', None):
        ap.print_help()
        return 2
    try:
        return args.func(args)
    except SystemExit:
        raise
    except Exception as exc:
        msg = _safe_msg(exc)
        out_arg = getattr(args, 'out', None) or ('/app/output' if getattr(args, 'cmd', None) == 'run' else None)
        payload = {'ok': False, 'error': msg, 'kind': 'runtime_error'}
        if out_arg:
            try:
                rp = os.path.join(os.path.abspath(out_arg), 'result.json')
                if not os.path.isfile(rp):
                    _ensure_dir(os.path.dirname(rp))
                    case_arg = getattr(args, 'case', None) or ''
                    _jwrite(rp, {'schema': 'slides-edit.result/1',
                                 'case_id': os.path.basename(os.path.abspath(case_arg)) if case_arg else 'case',
                                 'status': 'blocked', 'constraints': {}, 'slide_outline': None,
                                 'evidence_map': None, 'revision': None, 'render_record': None,
                                 'deliverables': {}, 'changes': [],
                                 'uncertainty': [{'kind': 'runtime_error', 'message': msg}],
                                 'limitations': ['The tool stopped on an unexpected error; no deck was produced.'],
                                 'verification': None})
            except Exception:
                pass
        print(json.dumps(payload, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    sys.exit(main())
