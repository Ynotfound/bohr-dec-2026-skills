#!/usr/bin/env python3
"""slides-template: academic presentation template and layout adaptation CLI (stdlib only)."""
import argparse, sys, json, re, shutil, subprocess, copy
from pathlib import Path
import st_core as C
import st_fit as F
import st_build as B
import st_check as K

VERSION = '1.1.0'
TASK_TITLE = 'Academic Presentation Template and Layout Adaptation'
ROLES = ('title', 'outline', 'section', 'content', 'figure', 'table', 'two-col', 'summary', 'closing')


def _read_text(p):
    data = Path(p).read_bytes()
    for enc in ('utf8-sig', 'utf8', 'gb18030', 'latin-1'):
        try:
            return data.decode(enc).replace('\r\n', '\n').replace('\r', '\n')
        except Exception:
            continue
    return ''


def _find_file(base, rel):
    if not rel:
        return None
    try:
        p = Path(str(rel))
    except Exception:
        return None
    b = Path(base)
    cands = [p] if p.is_absolute() else [b / p, b / 'assets' / p, b / 'input' / p, Path('/input') / p]
    for c in cands:
        if c.is_file():
            return c
    if not p.is_absolute():
        want = p.name.lower()
        for d in (b, b / 'assets', b / 'input', Path('/input')):
            if not d.is_dir():
                continue
            try:
                for c in sorted(d.rglob('*')):
                    if c.is_file() and c.name.lower() == want:
                        return c
            except Exception:
                continue
    return None


def _rel(base, path):
    try:
        return str(Path(path).resolve().relative_to(Path(base).resolve())).replace('\\', '/')
    except Exception:
        return Path(path).name


def _norm_contract(oc):
    if isinstance(oc, dict):
        out = dict(oc)
        fields = oc.get('required_fields')
        if fields is None:
            fields = oc.get('fields') if oc.get('fields') is not None else oc.get('required')
        if isinstance(fields, str):
            fields = [fields]
        out['required_fields'] = [str(x) for x in (fields or []) if isinstance(x, (str, int))]
        return out
    if isinstance(oc, list):
        return {'required_fields': [str(x) for x in oc if isinstance(x, (str, int))]}
    return {}


def _short_val(v):
    if isinstance(v, dict):
        v = v.get('path') or v.get('file') or v
    return str(v)[:160]


def load_case(case_path):
    case_path = Path(case_path)
    if not case_path.is_file():
        raise FileNotFoundError('case file not found: %s' % case_path.name)
    case = C.load_json(case_path)
    if not isinstance(case, dict):
        raise ValueError('case.json must be a JSON object')
    base = case_path.parent
    raw_cons = case.get('constraints')
    cons = dict(raw_cons) if isinstance(raw_cons, dict) else {}
    for k in ('audience', 'minutes', 'slide_count', 'max_slides', 'footer_text', 'language',
              'min_body', 'min_title', 'min_ppi', 'min_figure_height', 'renderer'):
        if k in case and k not in cons:
            cons[k] = case[k]
    missing = []
    tpl_spec = case.get('template_pptx') or case.get('template') or case.get('layout_template') or case.get('template_path')
    tpl_path, tpl_inline = None, None
    if isinstance(tpl_spec, dict):
        if tpl_spec.get('path') or tpl_spec.get('file'):
            tpl_path = _find_file(base, tpl_spec.get('path') or tpl_spec.get('file'))
        elif 'layouts' in tpl_spec or 'theme' in tpl_spec or 'slide_size' in tpl_spec or 'size' in tpl_spec:
            tpl_inline = tpl_spec
    elif tpl_spec:
        tpl_path = _find_file(base, tpl_spec)
    if tpl_spec is not None and tpl_path is None and tpl_inline is None:
        missing.append({'field': 'template', 'value': _short_val(tpl_spec)})
    deck_inline = None
    deck_path = None
    declared_deck = None
    for k in ('source_deck', 'starting_deck', 'deck_pptx', 'source_pptx', 'deck', 'source_file'):
        v = case.get(k)
        if isinstance(v, list):
            deck_inline = {'slides': v}
            break
        if isinstance(v, dict):
            if 'slides' in v:
                deck_inline = v
                break
            if v.get('path') or v.get('file'):
                declared_deck = declared_deck or v
                deck_path = _find_file(base, v.get('path') or v.get('file'))
                if deck_path:
                    break
        if isinstance(v, str) and v:
            declared_deck = declared_deck or v
            deck_path = _find_file(base, v)
            if deck_path:
                break
    if deck_inline is None and deck_path is None:
        v = case.get('slides')
        if isinstance(v, list):
            deck_inline = {'slides': v}
        elif declared_deck is not None:
            missing.append({'field': 'deck', 'value': _short_val(declared_deck)})
    paper_path = None
    declared_paper = None
    for k in ('paper', 'material', 'paper_path', 'source_md', 'manuscript'):
        v = case.get(k)
        if isinstance(v, str) and v:
            declared_paper = declared_paper or v
            paper_path = _find_file(base, v)
            if paper_path:
                break
        elif isinstance(v, dict) and (v.get('path') or v.get('file')):
            declared_paper = declared_paper or v
            paper_path = _find_file(base, v.get('path') or v.get('file'))
            if paper_path:
                break
    paper_text = case.get('paper_text') if isinstance(case.get('paper_text'), str) else None
    if declared_paper is not None and paper_path is None and paper_text is None:
        missing.append({'field': 'paper', 'value': _short_val(declared_paper)})
    return {'case_id': case.get('case_id') or case.get('id') or 'unknown-case', 'case': case, 'base': base,
            'constraints': cons, 'output_contract': _norm_contract(case.get('output_contract')),
            'template_path': tpl_path, 'template_inline': tpl_inline, 'deck_path': deck_path,
            'deck_inline': deck_inline, 'paper_path': paper_path, 'paper_text': paper_text,
            'missing_inputs': missing}


def _bullets(v):
    if v is None:
        return []
    if isinstance(v, str):
        parts = [x.strip(' -\u2022*\t') for x in re.split(r'\n+', v)]
        return [x for x in parts if x]
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [str(v)]


def _norm_table(t):
    if not isinstance(t, dict):
        return None
    rows = t.get('rows') or []
    if isinstance(rows, dict):
        rows = []
    headers = t.get('headers') if t.get('headers') is not None else t.get('header')
    if isinstance(headers, str):
        headers = [headers]
    if headers is None and rows:
        headers, rows = rows[0], rows[1:]
    headers = [str(x) for x in (headers or [])]
    rows = [[str(x) for x in r] for r in (rows or []) if isinstance(r, (list, tuple))]
    if not headers and not rows:
        return None
    if not headers:
        headers, rows = rows[0], rows[1:]
    return {'label': t.get('label') or t.get('id') or '', 'headers': headers, 'rows': rows,
            'source': t.get('source') or t.get('locator') or '', 'name': t.get('name') or ''}


def _norm_slide(s, idx, base, extra_dirs=()):
    if not isinstance(s, dict):
        s = {}
    role = str(s.get('role') or s.get('type') or 'content').lower()
    if role in ('cover', 'opening'):
        role = 'title'
    if role in ('end', 'thanks', 'conclusion'):
        role = 'closing' if role != 'conclusion' else 'summary'
    if role not in ROLES:
        role = 'content'
    figs = []
    raw_figs = s.get('figures') if s.get('figures') is not None else s.get('images')
    if isinstance(raw_figs, (str, dict)):
        raw_figs = [raw_figs]
    for f in (raw_figs or []):
        if isinstance(f, str):
            f = {'path': f}
        if not isinstance(f, dict):
            continue
        d = dict(f)
        for key in ('path', 'file', 'media', 'src'):
            if d.get(key) and not d.get('media_part'):
                fp = _find_file(base, d[key])
                if fp is None:
                    for ed in extra_dirs:
                        fp = _find_file(ed, d[key])
                        if fp:
                            break
                d['_resolved'] = str(fp) if fp else None
                break
        figs.append(d)
    ev = []
    raw_ev = s.get('evidence') if s.get('evidence') is not None else s.get('sources')
    if isinstance(raw_ev, (str, dict)):
        raw_ev = [raw_ev]
    for e in (raw_ev or []):
        if isinstance(e, str):
            ev.append({'locator': e, 'quote': None})
        elif isinstance(e, dict):
            ev.append({'locator': str(e.get('locator') or e.get('source') or e.get('ref') or ''), 'quote': e.get('quote')})
    title = str(s.get('title') or s.get('heading') or '').strip()
    return {'source_index': idx, 'role': role, 'title': title, 'title_full': title,
            'subtitle': str(s.get('subtitle') or '').strip(), 'claim': (str(s.get('claim')).strip() if s.get('claim') else None),
            'bullets': _bullets(s.get('bullets') if s.get('bullets') is not None else s.get('points') or s.get('content')),
            'figures': figs, 'table': _norm_table(s.get('table')), 'notes': str(s.get('notes') or s.get('speaker_notes') or '').strip(),
            'evidence': ev}


_ABBR_RE = re.compile(r'(?i)(?:\bfig|\bfigs|\btab|\btable|\beq|\beqs|\bet al|\be\.g|\bi\.e|\bvs|\bno|\bdr|\bmr|\bms|\bprof)\.$')


def _sentences(text, limit=8):
    parts = re.split(r'(?<=[.!?\u3002\uff01\uff1f])\s+', (text or '').strip())
    out, buf = [], ''
    for p in parts:
        p = p.strip()
        if not p:
            continue
        buf = (buf + ' ' + p) if buf else p
        if _ABBR_RE.search(buf):
            continue
        if len(buf) >= 8:
            out.append(buf)
        buf = ''
    if buf and len(buf) >= 8:
        out.append(buf)
    return out[:limit]


def deck_from_paper(paper, caseinfo, max_slides=12):
    secs = paper['sections']
    h1 = [s for s in secs if s['level'] == 1]
    h2 = [s for s in secs if s['level'] == 2]
    title = h1[0]['title'] if h1 else Path(paper['name']).stem
    first_loc = 'paper.md#' + (h1[0]['id'] if h1 else 'sec-1')
    slides = [{'role': 'title', 'title': title, 'subtitle': str(caseinfo['constraints'].get('audience') or ''),
               'bullets': [], 'claim': None, 'figures': [], 'table': None, 'notes': '',
               'evidence': [{'locator': first_loc, 'quote': None}]}]
    if h2:
        slides.append({'role': 'outline', 'title': 'Outline', 'subtitle': '', 'bullets': [s['title'] for s in h2][:8],
                       'claim': None, 'figures': [], 'table': None, 'notes': '',
                       'evidence': [{'locator': 'paper.md#' + h2[0]['id'], 'quote': None}]})
    for s in h2:
        if re.search(r'(?i)reference|acknowledg|\u53c2\u8003\u6587\u732e|\u81f4\u8c22', s['title']):
            continue
        raw_sents = _sentences(s['text'])
        sents = [x for x in raw_sents if not K.REF_RE.search(x)]
        if not sents and raw_sents:
            sents = [K.REF_RE.sub('the figure', x) for x in raw_sents]
        if not sents:
            continue
        claim = sents[0] if sents[0] in paper['flat'] else None
        slides.append({'role': 'content', 'title': s['title'], 'subtitle': '', 'claim': claim,
                       'bullets': sents[1:5] or sents[:3], 'figures': [], 'table': None, 'notes': '',
                       'evidence': [{'locator': 'paper.md#' + s['id'], 'quote': claim}]})
        if len(slides) >= max_slides - 1:
            break
    slides.append({'role': 'closing', 'title': 'Summary & Discussion', 'subtitle': title, 'bullets': [], 'claim': None,
                   'figures': [], 'table': None, 'notes': '',
                   'evidence': [{'locator': 'paper.md#' + (h2[-1]['id'] if h2 else 'sec-1'), 'quote': None}]})
    return [_norm_slide({'role': s['role'], 'title': s['title'], 'subtitle': s.get('subtitle', ''), 'claim': s.get('claim'),
                         'bullets': s['bullets'], 'figures': s['figures'], 'table': s['table'], 'notes': s['notes'],
                         'evidence': s['evidence']}, i, Path('.')) for i, s in enumerate(slides, 1)]


def load_source(caseinfo, paper):
    base = caseinfo['base']
    media = {}
    slides = []
    src_meta = {'kind': 'none', 'name': None, 'sha256': None}
    if caseinfo['deck_inline'] is not None:
        raw = caseinfo['deck_inline'].get('slides', [])
        slides = [_norm_slide(s, i, base) for i, s in enumerate(raw, 1)]
        src_meta = {'kind': 'json_inline', 'name': 'case.json#slides', 'sha256': None}
    elif caseinfo['deck_path'] is not None:
        dp = Path(caseinfo['deck_path'])
        src_meta = {'kind': dp.suffix.lower().lstrip('.'), 'name': dp.name, 'sha256': C.sha_file(dp)}
        if dp.suffix.lower() == '.pptx':
            dk = C.parse_pptx_deck(dp)
            media.update(dk['media'])
            for i, s in enumerate(dk['slides'], 1):
                slides.append(_norm_slide({'role': s['role'], 'title': s['title'], 'subtitle': s['subtitle'],
                                           'claim': s.get('claim'), 'bullets': s['bullets'], 'figures': s['figures'],
                                           'table': s['table'], 'notes': s['notes']}, i, dp.parent))
        else:
            dk = C.load_json(dp)
            raw = dk.get('slides') if isinstance(dk, dict) else dk
            slides = [_norm_slide(s, i, dp.parent, extra_dirs=(base, dp.parent)) for i, s in enumerate(raw or [], 1)]
    elif paper is not None:
        slides = deck_from_paper(paper, caseinfo)
        src_meta = {'kind': 'paper', 'name': paper['name'], 'sha256': paper['sha256']}
    return slides, media, src_meta


def _first_sentence(text):
    m = re.match(r'(.{8,240}?[.!?\u3002\uff01\uff1f])(?:\s|$)', (text or '').strip())
    return m.group(1).strip() if m else (text or '').strip()[:160]


def auto_evidence(slide, paper, slide_index):
    ev = list(slide.get('evidence') or [])
    if ev:
        return ev
    if paper is not None:
        words = set(w.lower() for w in re.findall(r'[A-Za-z][A-Za-z-]{2,}', ' '.join([slide.get('title') or ''] + (slide.get('bullets') or []))))
        best, best_score = None, 0
        for s in paper['sections']:
            sw = set(w.lower() for w in re.findall(r'[A-Za-z][A-Za-z-]{2,}', s['title'] + ' ' + s['text'][:400]))
            score = len(words & sw) + (2 if s['title'] and s['title'].lower() in (slide.get('title') or '').lower() else 0)
            if score > best_score:
                best, best_score = s, score
        if best is not None and best_score > 0:
            q = _first_sentence(best['text'])
            return [{'locator': 'paper.md#' + best['id'], 'quote': q if q in paper['flat'] else None}]
    return [{'locator': 'source_deck#slide-%d' % slide_index, 'quote': None}]


def _layout_entries(template):
    entries = []
    for l in template['layouts']:
        if template.get('kind') == 'pptx' and l.get('sha256'):
            sha = l['sha256']
        else:
            sha = C.sha_bytes(B.layout_xml(l, template['theme']).encode('utf8'))
        entries.append({'part': l['part'], 'name': l['name'], 'type': l['type'], 'sha256': sha,
                        'placeholders': [{'type': p['type'], 'idx': p['idx'], 'geo': p.get('geo')} for p in l['placeholders']]})
    return entries


def _dangling_refs(plan):
    known_f, known_t = set(), set()
    for f in plan['figures']:
        m = re.search(r'(\d+)', f.get('label') or '')
        if m:
            known_f.add(m.group(1))
    for t in plan['tables']:
        m = re.search(r'(\d+)', t.get('label') or '')
        if m:
            known_t.add(m.group(1))
    txts = []
    for ps in plan['slides']:
        txts.append(ps['title']['text'])
        if ps.get('subtitle'):
            txts.append(ps['subtitle']['text'])
        if ps.get('claim'):
            txts.append(ps['claim']['text'])
        if ps.get('body'):
            for part in ps['body']['parts']:
                txts.extend(it['text'] for it in part['items'])
        for f in ps.get('figures') or []:
            txts.append(f['caption'])
    res = []
    for tx in txts:
        for m in K.REF_RE.finditer(tx):
            tok = m.group(0).lower()
            num = m.group(1)
            if 'fig' in tok or '\u56fe' in tok:
                if num not in known_f:
                    res.append(m.group(0).strip())
            elif num not in known_t:
                res.append(m.group(0).strip())
    return sorted(set(res))


def _inh_count(ps):
    n = 0
    refs = []
    t = ps.get('title') or {}
    if t.get('inherited'):
        n += 1
        refs.append('%s:%s' % (t.get('ph_type') or 'title', t.get('ph_idx') or '0'))
    sub = ps.get('subtitle')
    if sub and sub.get('inherited'):
        n += 1
        refs.append('%s:%s' % (sub.get('ph_type') or 'subTitle', sub.get('ph_idx') or '0'))
    body = ps.get('body') or {}
    if body.get('mode') in ('ph', 'two-col-ph'):
        for part in body.get('parts') or []:
            if part.get('ph_idx') is not None:
                n += 1
                refs.append('body:%s' % part.get('ph_idx'))
    ftr = ps.get('footer') or {}
    if ftr.get('inherited'):
        n += 1
        refs.append('%s:%s' % (ftr.get('ph_type') or 'ftr', ftr.get('ph_idx') or '0'))
    sn = ps.get('slidenum') or {}
    if sn.get('inherited'):
        n += 1
        refs.append('%s:%s' % (sn.get('ph_type') or 'sldNum', sn.get('ph_idx') or '0'))
    return n, refs


def _layout_entry(ps):
    n_inh, refs = _inh_count(ps)
    return {'slide_index': ps['index'], 'role': ps['role'], 'layout_name': ps['layout']['name'],
            'layout_type': ps['layout']['type'], 'layout_score': ps['layout']['match_score'],
            'layout_fallback': ps['layout']['fallback_used'],
            'body_mode': (ps.get('body') or {}).get('mode'),
            'title_pt': ps['title']['pt'], 'title_lines': ps['title']['lines'],
            'title_shortened': ps['title']['shortened'],
            'title_inherited': bool(ps['title'].get('inherited')),
            'subtitle_inherited': bool((ps.get('subtitle') or {}).get('inherited')),
            'body_pt': [p['pt'] for p in (ps['body']['parts'] if ps.get('body') else [])],
            'claim_pt': ps['claim']['pt'] if ps.get('claim') else None,
            'figure_count': len(ps.get('figures') or []),
            'table_cells': len((ps.get('table') or {}).get('cells') or []),
            'footer_inherited': bool((ps.get('footer') or {}).get('inherited')),
            'slidenum_inherited': bool(ps['slidenum'].get('inherited')),
            'inherited_placeholders': n_inh, 'inherited_refs': refs}


def execute(case_path, outdir, renderer='auto'):
    import st_plan as P
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    info = load_case(case_path)
    case = info['case']
    case_id = info['case_id']
    cons = dict(info['constraints'])
    result = {'case_id': case_id, 'task': TASK_TITLE, 'skill': 'slides-template', 'version': VERSION,
              'status': 'partial', 'output_contract': info['output_contract']}
    C.save_json(out / 'result.json', result)
    paper = None
    material_info = None
    if info['paper_text'] is not None:
        mt = str(info['paper_text'])
        paper = C.ensure_paper_sections(C.parse_paper_text(mt, 'material.md'))
        material_info = {'format': 'inline_text', 'method': 'case.paper_text', 'chars': len(mt),
                         'sections': len(paper['sections']), 'synthetic_sections': bool(paper.get('synthetic'))}
    elif info['paper_path'] is not None:
        ppath = Path(info['paper_path'])
        ex = C.extract_paper_bytes(ppath.read_bytes(), ppath.name)
        if ex.get('chars', 0) >= 40:
            txt = ex['text'].replace('\r\n', '\n').replace('\r', '\n')
            paper = C.ensure_paper_sections(C.parse_paper_text(txt, ppath.name))
            material_info = {'format': ex['format'], 'method': ex['method'], 'chars': ex['chars'],
                             'sections': len(paper['sections']), 'synthetic_sections': bool(paper.get('synthetic'))}
        else:
            material_info = {'format': ex.get('format'), 'method': ex.get('method'), 'chars': ex.get('chars', 0),
                             'sections': 0, 'error': 'material_unparsed'}
    tpl_spec = info['template_inline']
    tpl_path = info['template_path']
    if tpl_path is not None:
        template = C.load_template(tpl_path, tpl_spec)
    elif tpl_spec is not None:
        template = C.attach_ladder(C.normalize_template(tpl_spec, 'template'), tpl_spec)
    else:
        template = C.attach_ladder(C.normalize_template({'name': 'Builtin Default 16:9'}, 'builtin'))
    slides, media_src, src_meta = load_source(info, paper)
    if not slides:
        title0 = case.get('title') or case.get('topic') or 'Untitled'
        slides = [_norm_slide({'role': 'title', 'title': title0}, 1, info['base'])]
        src_meta = {'kind': 'fallback_title', 'name': None, 'sha256': None}
    footer = case.get('footer_text') or cons.get('footer_text') or ''
    plan = P.plan_deck(template, slides, cons, footer, paper, src_meta, media_src)
    plan['title'] = case.get('title') or (plan['slides'][0]['title_full'] if plan['slides'] else 'deck')
    plan['deck_title'] = plan['title']
    if paper is not None:
        (out / 'material.txt').write_text(paper['flat'], encoding='utf8', newline='\n')
    built = B.build_pptx(template, plan, out / 'deck.pptx', plan['media'], template_path=tpl_path, naive=False)
    nplan = P.naive_plan(plan)
    nplan['title'] = plan['title']
    B.build_pptx(template, nplan, out / 'naive_deck.pptx', plan['media'], template_path=tpl_path, naive=True)
    roles = [s['role'] for s in plan['slides']]
    an = K.analyze_pptx(out / 'deck.pptx', {'ladder': plan['ladder']}, plan['constraints'], roles=roles, footer_text=plan['footer'])
    nan = K.analyze_pptx(out / 'naive_deck.pptx', {'ladder': plan['ladder']}, plan['constraints'], roles=roles, footer_text=plan['footer'])
    sm, nsm = an['summary'], nan['summary']
    outline = {'case_id': case_id, 'task': TASK_TITLE, 'template': template.get('name'), 'footer': plan['footer'],
               'source': plan['source'], 'slides': []}
    for ps in plan['slides']:
        bs = []
        if ps.get('body'):
            for part in ps['body']['parts']:
                bs.extend([it['text'] for it in part['items']])
        figs = [{'label': f['label'], 'caption': f['caption'], 'source': f.get('source', '')} for f in ps.get('figures') or []]
        tab = {'label': ps['table']['label'], 'rows': ps['table']['rows'], 'cols': ps['table']['cols']} if ps.get('table') else None
        outline['slides'].append({'slide_index': ps['index'], 'role': ps['role'], 'layout': ps['layout']['name'],
                                  'title': ps['title']['text'], 'title_full': ps['title']['full'],
                                  'subtitle': ps['subtitle']['text'] if ps.get('subtitle') else '',
                                  'claim': ps['claim']['text'] if ps.get('claim') else '',
                                  'bullets': bs, 'figures': figs, 'table': tab,
                                  'footer': (ps.get('footer') or {}).get('text', ''), 'notes': ps['notes'],
                                  'evidence': [{'locator': e['locator'], 'quote': e['quote'], 'quote_verified': e['quote_verified']} for e in ps.get('evidence') or []]})
    layout_rep = {'case_id': case_id, 'template': template.get('name'), 'ladder': plan['ladder'],
                  'constraints': plan['constraints'], 'footer': plan['footer'], 'slide_count': len(plan['slides']),
                  'slides': [_layout_entry(ps) for ps in plan['slides']],
                  'placeholder_gaps': plan['gaps'], 'shortened_texts': plan['shortened'],
                  'moved_to_notes': plan['moved_to_notes'], 'changes': plan['changes'],
                  'dropped_slides': plan['dropped_slides'], 'split_slides': plan.get('split_slides') or [],
                  'uncertainty': plan['uncertainty']}
    tpl_entries = _layout_entries(template)
    dp = C.parse_pptx_template(out / 'deck.pptx')
    deck_sha = {l['part']: l['sha256'] for l in dp['layouts']}
    tpl_sha = {e['part']: e['sha256'] for e in tpl_entries}
    inherit = {'template_layouts': len(tpl_entries), 'deck_layouts': len(dp['layouts']),
               'byte_identical': bool(deck_sha) and set(deck_sha) <= set(tpl_sha) and all(tpl_sha.get(p) == s for p, s in deck_sha.items()),
               'changed_parts': sorted(p for p, s in deck_sha.items() if tpl_sha.get(p) != s)}
    template_report = {'case_id': case_id, 'name': template.get('name'), 'kind': template.get('kind'),
                       'size': template['size'],
                       'theme': {'major_font': template['theme'].get('major_font'),
                                 'minor_font': template['theme'].get('minor_font'),
                                 'major_ea': template['theme'].get('major_ea'),
                                 'minor_ea': template['theme'].get('minor_ea'),
                                 'colors': template['theme'].get('colors')},
                       'font_plan': plan.get('font_plan'), 'color_plan': plan.get('palette'),
                       'layout_count': len(tpl_entries), 'layouts': tpl_entries, 'ladder': plan['ladder'],
                       'inheritance': inherit, 'placeholder_gaps': plan['gaps'],
                       'layout_assignment': [{'slide_index': ps['index'], 'role': ps['role'],
                                              'layout': ps['layout']['name'], 'match_score': ps['layout']['match_score'],
                                              'fallback_used': ps['layout']['fallback_used']} for ps in plan['slides']]}
    figure_report = {'case_id': case_id, 'figures': plan['figures'], 'tables': plan['tables'],
                     'missing': plan['uncertainty']['missing_figures'],
                     'dangling_refs': _dangling_refs(plan),
                     'min_ppi': float(plan['constraints'].get('min_ppi', plan['ladder'].get('min_ppi', 120))),
                     'min_figure_height': float(plan['constraints'].get('min_figure_height', plan['ladder'].get('min_figure_height', 2.0)))}
    if paper is not None:
        mat_entry = {'file': 'material.txt', 'name': paper['name'], 'sha256': C.sha_file(out / 'material.txt'),
                     'format': material_info.get('format'), 'method': material_info.get('method'),
                     'chars': material_info.get('chars'), 'sections': material_info.get('sections'),
                     'synthetic_sections': bool(material_info.get('synthetic_sections')),
                     'locator_scheme': 'paper.md#<section-id>; ids are parsed headings or synthetic section anchors (sec-N)'}
    elif material_info is not None:
        mat_entry = {'file': None, 'format': material_info.get('format'), 'method': material_info.get('method'),
                     'chars': material_info.get('chars', 0), 'sections': 0, 'error': 'material_unparsed'}
    else:
        mat_entry = None
    evidence_map = {'case_id': case_id, 'material': mat_entry,
                    'slides': [{'slide_index': ps['index'], 'title': ps['title']['text'], 'role': ps['role'],
                                'evidence': ps.get('evidence') or [],
                                'elements': ps.get('elements') or []} for ps in plan['slides']]}
    (out / 'media').mkdir(parents=True, exist_ok=True)
    for f in plan['figures']:
        (out / 'media' / f['out_name']).write_bytes(plan['media'][f['part_name']])
    B.preview_html(plan, plan['media'], out / 'preview.html', template)
    import st_render as R
    preview_meta = R.render_preview_pdf(plan, template, plan['media'], out / 'preview.pdf')
    render_record = _make_render(out, out / 'deck.pptx', out / 'preview.html', renderer, preview=preview_meta)
    C.save_json(out / 'outline.json', outline)
    C.save_json(out / 'layout_report.json', layout_rep)
    C.save_json(out / 'template_report.json', template_report)
    C.save_json(out / 'figure_report.json', figure_report)
    C.save_json(out / 'evidence_map.json', evidence_map)
    C.save_json(out / 'render_record.json', render_record)
    keys = ('slides', 'shapes', 'inherited_placeholders', 'explicit_placeholders', 'missing_placeholders',
            'missing_layouts', 'overflow_boxes', 'below_floor', 'distorted_images', 'low_ppi_images', 'small_images',
            'images', 'image_missing', 'footer_missing', 'footer_missing_slides', 'slidenum_missing', 'notes_missing',
            'out_of_bounds', 'contrast_violations', 'font_mismatch', 'title_geometry_variants',
            'footer_geometry_variants', 'text_chars', 'notes_chars', 'error_count')
    naive_cmp = {'note': 'naive baseline = same template and content with fixed 28pt title, 18pt full bullets, stretched images, no placeholder inheritance, footer/slide number only on first 3 slides, Calibri runs; measured by the same analyzer',
                 'naive': {'file': 'naive_deck.pptx', 'deck_sha256': C.sha_file(out / 'naive_deck.pptx'),
                           'metrics': {k: nsm[k] for k in keys}},
                 'adapted': {'file': 'deck.pptx', 'deck_sha256': built['sha256'],
                             'metrics': {k: sm[k] for k in keys}},
                 'deltas': {k: round(sm[k] - nsm[k], 4) for k in ('inherited_placeholders', 'explicit_placeholders',
                                                                  'overflow_boxes', 'below_floor', 'distorted_images',
                                                                  'footer_missing', 'notes_missing', 'font_mismatch')}}
    C.save_json(out / 'naive_comparison.json', naive_cmp)
    all_text = ' '.join(' '.join([s.get('title') or ''] + [b if isinstance(b, str) else '' for b in (s.get('bullets') or [])]
                                  + [f.get('caption') or '' for f in (s.get('figures') or [])]) for s in outline['slides'])
    nums = K.extract_numbers(all_text)
    if paper is not None:
        mat_nc = paper['flat'].replace(',', '')
        traced, untraced = 0, []
        for n in nums:
            core = n.split()[0].replace(',', '')
            if re.search(r'(?<![0-9.])' + re.escape(core) + r'(?![0-9])', mat_nc):
                traced += 1
            else:
                untraced.append(n)
        numbers = {'total': len(nums), 'traced': traced, 'untraced': sorted(untraced)}
    else:
        numbers = {'total': len(nums), 'traced': None, 'untraced': []}
    metrics = {k: sm[k] for k in keys}
    metrics.update({'numbers': numbers, 'shortened_texts': len(plan['shortened']),
                    'moved_to_notes': len(plan['moved_to_notes']), 'placeholder_fallbacks': len(plan['gaps']),
                    'figures': len(plan['figures']), 'tables': len(plan['tables'])})
    unc = []
    for m in plan['uncertainty'].get('missing_figures') or []:
        unc.append({'kind': 'missing_figure', 'slide': m.get('slide'), 'label': m.get('label'), 'detail': m.get('reason')})
    for q in plan['uncertainty'].get('unverified_quotes') or []:
        unc.append({'kind': 'unverified_quote', 'slide': q.get('slide'), 'locator': q.get('locator'),
                    'detail': 'quote not found verbatim in material; omitted from evidence map'})
    for r in plan['uncertainty'].get('overflow_risks') or []:
        unc.append({'kind': 'overflow_risk', 'slide': r.get('slide'), 'detail': r.get('kind')})
    for d in plan['uncertainty'].get('dropped_slides') or []:
        unc.append({'kind': 'slide_dropped_by_budget', 'slide': d.get('index'), 'detail': d.get('title')})
    if plan['uncertainty'].get('layout_fallbacks'):
        unc.append({'kind': 'layout_fallback',
                    'detail': '%d slides used a non-optimal layout (see placeholder_gaps)' % len(plan['uncertainty']['layout_fallbacks'])})
    for mi in info.get('missing_inputs') or []:
        unc.append({'kind': 'input_missing', 'field': mi.get('field'),
                    'detail': 'declared %s path was not found: %s' % (mi.get('field'), mi.get('value'))})
    if material_info and paper is None:
        unc.append({'kind': 'material_unparsed',
                    'detail': '%s material could not be parsed into text (%s, %s chars); no material.txt written and citations fall back to the source deck' % (
                        material_info.get('format'), material_info.get('method'), material_info.get('chars'))})
    if not render_record.get('is_office_render'):
        unc.append({'kind': 'render_non_office', 'detail': 'soffice/libreoffice not available; preview.html and deterministic vector preview.pdf were generated for layout inspection, not pixel-accurate Office rendering'})
    limitations = ['preview.html and preview.pdf are deterministic layout approximations; preview.pdf is a vector preview rendered by this skill, not a PowerPoint/LibreOffice export (use --renderer soffice for an Office PDF when LibreOffice is installed)',
                   'text fit relies on deterministic character-width estimates, not real font metrics; check final line breaks in PowerPoint/WPS',
                   'pptx template placeholders without explicit layout/master xfrm fall back to explicit boxes recorded in placeholder_gaps',
                   'images are embedded unchanged; unsupported formats are skipped and reported in uncertainty',
                   'pdf/docx material extraction is heuristic (content streams + ToUnicode maps); scanned, encrypted or image-only PDFs are reported as material_unparsed',
                   'CJK runs use the theme East Asian font or a Microsoft YaHei fallback; preview.pdf draws CJK text with the STSong-Light CID font']
    status = 'complete'
    if plan['uncertainty'].get('missing_figures') or plan['uncertainty'].get('unverified_quotes'):
        status = 'partial'
    if info.get('missing_inputs') or (material_info and paper is None):
        status = 'partial'
    if not plan['slides']:
        status = 'needs_input'
    files = ['deck.pptx', 'naive_deck.pptx', 'preview.html', 'preview.pdf', 'outline.json', 'layout_report.json', 'template_report.json',
             'figure_report.json', 'evidence_map.json', 'render_record.json', 'naive_comparison.json']
    if paper is not None:
        files.append('material.txt')
    deliv = {}
    for fn in files:
        p = out / fn
        if p.is_file():
            deliv[fn] = {'file': fn, 'bytes': p.stat().st_size, 'sha256': C.sha_file(p)}
    mdir = out / 'media'
    if mdir.is_dir():
        mfs = sorted(m for m in mdir.iterdir() if m.is_file())
        deliv['media'] = {'dir': 'media', 'files': [m.name for m in mfs],
                          'bytes': sum(m.stat().st_size for m in mfs)}
    deliv['result.json'] = {'file': 'result.json'}
    result.update({'case_id': case_id, 'task': TASK_TITLE, 'skill': 'slides-template', 'version': VERSION, 'status': status,
                   'template': {'name': template.get('name'), 'kind': template.get('kind'), 'size': template['size'],
                                'theme': {'major_font': template['theme'].get('major_font'),
                                          'minor_font': template['theme'].get('minor_font'),
                                          'major_ea': template['theme'].get('major_ea'),
                                          'minor_ea': template['theme'].get('minor_ea')}},
                   'source': plan['source'], 'deck': built, 'slide_count': len(outline['slides']),
                   'figures': len(plan['figures']), 'tables': len(plan['tables']),
                   'material': material_info,
                   'font_plan': plan.get('font_plan'), 'color_plan': plan.get('palette'),
                   'render': {'mode': render_record.get('mode'), 'is_office_render': render_record.get('is_office_render'),
                              'html': 'preview.html', 'pdf': (render_record.get('pdf') or {}).get('file'),
                              'pdf_office_render': bool((render_record.get('pdf') or {}).get('office_render')),
                              'preview_pdf': 'preview.pdf'},
                   'metrics': metrics,
                   'naive_comparison': {'file': 'naive_comparison.json', 'naive': naive_cmp['naive']['metrics'],
                                        'adapted': {k: naive_cmp['adapted']['metrics'][k] for k in ('overflow_boxes', 'below_floor', 'distorted_images', 'footer_missing')},
                                        'deltas': naive_cmp['deltas']},
                   'deliverables': deliv, 'uncertainty': unc, 'changes': plan['changes'], 'limitations': limitations,
                   'output_contract': info['output_contract']})
    aliases = {'slides': outline['slides'], 'outline': outline, 'layout_report': layout_rep,
               'template_report': template_report, 'figure_report': figure_report, 'evidence_map': evidence_map,
               'render_record': render_record, 'naive_comparison_full': naive_cmp, 'template_layouts': tpl_entries,
               'material': material_info, 'font_plan': plan.get('font_plan'), 'color_plan': plan.get('palette'),
               'preview': 'preview.pdf', 'deck_pptx': 'deck.pptx', 'naive_comparison_file': 'naive_comparison.json'}
    for f in (info['output_contract'].get('required_fields') or []):
        if f not in result:
            result[f] = aliases.get(f)
    C.save_json(out / 'result.json', result)
    ver = K.verify(out)
    result['verification'] = {'passed': ver['passed'], 'failed': ver['failed'], 'all_pass': ver['all_pass'],
                              'checks': ver['checks']}
    if not ver['all_pass'] and result['status'] == 'complete':
        result['status'] = 'partial'
        result['uncertainty'] = result['uncertainty'] + [{'kind': 'verification_failed',
                                                           'detail': 'V-checks failed: ' + ','.join(c['id'] for c in ver['checks'] if not c['pass'])}]
    C.save_json(out / 'result.json', result)
    return result


def _make_render(out, deck_path, html_path, renderer='auto', preview=None):
    out = Path(out)
    html_name = Path(html_path).name
    rec = {'deck': Path(deck_path).name, 'pptx_sha256': C.sha_file(deck_path),
           'renderer': renderer, 'mode': 'html_fallback', 'is_office_render': False, 'office_tool': None,
           'pdf': None, 'html': {'file': html_name, 'sha256': C.sha_file(html_path)},
           'note': 'preview.html approximates layout only; it is not a pixel-accurate PowerPoint/LibreOffice render'}
    if preview:
        rec['mode'] = 'preview_pdf'
        rec['pdf'] = {'file': preview.get('file'), 'sha256': preview.get('sha256'), 'bytes': preview.get('bytes'),
                      'pages': preview.get('pages'), 'kind': preview.get('kind', 'deterministic_vector_preview'),
                      'office_render': False, 'marker': preview.get('marker')}
        rec['note'] = ('preview.html and the deterministic vector preview.pdf are layout approximations for inspection; '
                       'they are not a pixel-accurate PowerPoint/LibreOffice render')
    if renderer in ('auto', 'soffice', 'libreoffice', 'office'):
        tool = shutil.which('soffice') or shutil.which('libreoffice')
        if tool:
            try:
                proc = subprocess.run([tool, '--headless', '--convert-to', 'pdf', '--outdir', str(out), str(deck_path)],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240)
                pdf = out / (Path(deck_path).stem + '.pdf')
                if proc.returncode == 0 and pdf.is_file() and pdf.stat().st_size > 200:
                    if preview and rec.get('pdf') and pdf.name != rec['pdf'].get('file'):
                        rec['fallback_preview'] = dict(rec['pdf'])
                    rec.update({'mode': 'office_pdf', 'is_office_render': True, 'office_tool': Path(tool).name,
                                'pdf': {'file': pdf.name, 'sha256': C.sha_file(pdf), 'bytes': pdf.stat().st_size,
                                        'office_render': True, 'renderer': Path(tool).name},
                                'note': 'pdf is a LibreOffice/PowerPoint export of deck.pptx; preview.html is a lightweight layout preview'})
                else:
                    rec['office_error'] = 'soffice conversion failed (exit %s)' % proc.returncode
            except Exception as exc:
                rec['office_error'] = '%s: %s' % (type(exc).__name__, str(exc)[:160])
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(prog='slides_template.py',
                                 description='Academic presentation template and layout adaptation (stdlib only)')
    sub = ap.add_subparsers(dest='cmd')
    p_i = sub.add_parser('inspect', help='inspect a case, template or deck')
    p_i.add_argument('--case')
    p_i.add_argument('--template')
    p_i.add_argument('--deck')
    p_r = sub.add_parser('run', help='adapt the deck to the template and write the output directory')
    p_r.add_argument('--case', required=True)
    p_r.add_argument('--out', required=True)
    p_r.add_argument('--renderer', default='auto', choices=['auto', 'html', 'soffice', 'libreoffice'])
    p_v = sub.add_parser('verify', help='verify an output directory')
    p_v.add_argument('--dir', required=True)
    p_d = sub.add_parser('demo', help='build the fictional sample assets and run end-to-end')
    p_d.add_argument('--out', required=True)
    sub.add_parser('version')
    args = ap.parse_args(argv)
    if args.cmd == 'version':
        print(json.dumps({'version': VERSION, 'task': TASK_TITLE}))
        return 0
    if args.cmd == 'inspect':
        res = {}
        if args.case:
            i = load_case(args.case)
            res['case'] = {'case_id': i['case_id'], 'constraints': i['constraints'],
                           'template': ('inline' if i['template_inline'] else (_rel(i['base'], i['template_path']) if i['template_path'] else None)),
                           'deck': ('inline' if i['deck_inline'] else (_rel(i['base'], i['deck_path']) if i['deck_path'] else None)),
                           'paper': ('inline' if i['paper_text'] is not None else (_rel(i['base'], i['paper_path']) if i['paper_path'] else None)),
                           'missing_inputs': i.get('missing_inputs', [])}
        if args.template:
            t = C.load_template(Path(args.template), None)
            res['template'] = {'name': t['name'], 'kind': t['kind'], 'size': t['size'], 'theme': t['theme'],
                               'layouts': [{'part': l['part'], 'name': l['name'], 'type': l['type'],
                                            'placeholders': [{'type': p['type'], 'idx': p['idx'], 'geo': p.get('geo')} for p in l['placeholders']]} for l in t['layouts']]}
        if args.deck:
            dk = C.parse_pptx_deck(Path(args.deck))
            res['deck'] = {'name': dk['name'], 'sha256': dk['sha256'],
                           'slides': [{'index': s['source_index'], 'role': s['role'], 'title': s['title'],
                                       'bullets': len(s['bullets']), 'figures': len(s['figures']),
                                       'table': bool(s['table']), 'notes': bool(s['notes'])} for s in dk['slides']]}
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if args.cmd == 'run':
        try:
            res = execute(args.case, args.out, args.renderer)
        except Exception as exc:
            outp = Path(args.out)
            outp.mkdir(parents=True, exist_ok=True)
            rp = outp / 'result.json'
            r = C.load_json(rp, default={}) if rp.is_file() else {}
            r.update({'status': 'needs_input', 'error': '%s: %s' % (type(exc).__name__, str(exc)[:300])})
            C.save_json(rp, r)
            print(json.dumps({'ok': False, 'error': r['error']}, ensure_ascii=False))
            return 1
        v = res.get('verification') or {}
        print(json.dumps({'ok': True, 'case_id': res.get('case_id'), 'status': res.get('status'),
                          'slides': (res.get('metrics') or {}).get('slides'),
                          'verification': {'passed': v.get('passed'), 'failed': v.get('failed'), 'all_pass': v.get('all_pass')}},
                         ensure_ascii=False))
        return 0
    if args.cmd == 'verify':
        v = K.verify(args.dir)
        print(json.dumps(v, ensure_ascii=False, indent=1))
        return 0 if v['all_pass'] else 2
    if args.cmd == 'demo':
        from st_demo import run_demo
        summary = run_demo(Path(args.out))
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        return 0
    ap.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
