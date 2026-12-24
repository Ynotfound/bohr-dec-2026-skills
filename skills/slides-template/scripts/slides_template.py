#!/usr/bin/env python3
"""slides-template: academic presentation template and layout adaptation CLI (stdlib only)."""
import argparse, os, sys, json, re, shutil, subprocess, copy, tempfile
from pathlib import Path
import st_core as C
import st_fit as F
import st_build as B
import st_check as K

VERSION = '1.2.0'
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


_CONTRACT_META = {'required_fields', 'fields', 'required', 'required_outputs', 'output_fields', 'result_fields',
                  'keys', 'must_include', 'description', 'notes', 'note', 'format', 'path', 'file', 'filename',
                  'type', 'schema', 'result_file', 'version', 'schema_version', 'contract_version', 'title',
                  'task', 'deliverables', 'outputs', 'instructions', 'example', 'min_fields'}


def _contract_fields(val):
    out = []
    if isinstance(val, str):
        for part in re.split(r'[,\s]+', val.strip()):
            if part:
                out.append(part)
    elif isinstance(val, dict):
        for k in val:
            if isinstance(k, str) and k.strip():
                out.append(k.strip())
    elif isinstance(val, (list, tuple)):
        for x in val:
            if isinstance(x, dict):
                nm = x.get('name') or x.get('field') or x.get('key') or x.get('id') or x.get('path')
                if nm:
                    out.append(str(nm))
            elif isinstance(x, (str, int)):
                for part in re.split(r'[,\s]+', str(x).strip()):
                    if part:
                        out.append(part)
    seen, uniq = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    return uniq


def _norm_contract(oc):
    if isinstance(oc, dict):
        out = dict(oc)
        fields = None
        for k in ('required_fields', 'fields', 'required', 'required_outputs', 'output_fields', 'result_fields', 'keys', 'must_include'):
            if oc.get(k) not in (None, '', [], {}):
                fields = oc.get(k)
                break
        if fields is None:
            inferred = [k for k in oc
                        if isinstance(k, str) and k not in _CONTRACT_META and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', k)]
            if inferred:
                fields = inferred
        out['required_fields'] = _contract_fields(fields)
        return out
    if isinstance(oc, (list, str)):
        return {'required_fields': _contract_fields(oc)}
    return {}


def _short_val(v):
    if isinstance(v, dict):
        v = v.get('path') or v.get('file') or v
    return str(v)[:160]


_TASK_AT_MOST = [r'(?:at most|no more than|up to|max(?:imum)?(?:\s+of)?|within|not\s+exceed(?:ing)?)\s*(\d{1,2})\s*(?:[- ]?(?:(?:content|body|main|total)\s+)?(?:slides?|pages?)(?!\s*(?:layout|master|size|theme|templat|number|count))|\u9875)',
                 r'(\d{1,2})\s*(?:[- ]?(?:content\s+)?slides?|pages?)\s*(?:max(?:imum)?|or\s+fewer|or\s+less|at\s+most)',
                 r'(?:\u4e0d\u8d85\u8fc7|\u6700\u591a|\u81f3\u591a)\s*(\d{1,2})\s*(?:\u5f20|\u9875)']
_TASK_ADD_RE = r'\b(?:add|adding|added|insert|inserting|append|appending|remove|removing|delete|deleting|drop|dropping|cut|cutting)\b[^.;\n]{0,12}$'
_TASK_SRC_RE = r'\b(?:existing|old|original|starting|source|current|given|provided|input|draft|initial|previous|prior)\b[^.,;:\n]{0,20}$'
_NOUN = r'(?!\s*(?:layout|master|size|theme|templat|number|count))'
_TASK_FIXED = [(r'(?:exactly|precisely|fixed(?:\s+at)?|required)\s*(\d{1,2})\s*(?:[- ]?(?:(?:content|total)\s+)?slides?|pages?)' + _NOUN, False),
               (r'(?:\u6070\u597d|\u56fa\u5b9a|\u5171)\s*(\d{1,2})\s*(?:\u9875|\u5f20)', False),
               (r'(?:slide[_ ]?count|total\s+slides|number\s+of\s+slides|max[_ ]?slides|\u5e7b\u706f\u7247\u6570\u91cf|\u9875\u6570)\s*[:\uff1a=]?\s*(\d{1,2})', False),
               (r'(?:deck|presentation|talk|slideshow)\s+(?:of|with|should\s+have|must\s+have|needs?\s+to\s+have|has\s+to\s+have|will\s+have|should\s+contain|must\s+contain|should\s+include|must\s+include|should\s+be|must\s+be|will\s+be)\s+(?:exactly\s+|only\s+|just\s+|a\s+total\s+of\s+|total\s+of\s+)?(\d{1,2})[- ]?(?:(?:content|total)\s+)?(?:slides?|pages?)' + _NOUN, True),
               (r'(?:deck|presentation|talk|slideshow)\s+(?:should|must|will|needs?\s+to|has\s+to)\s+(?:have|contain|include|be|stay|remain)\s+(?:at\s+)?(?:exactly\s+|only\s+|just\s+)?(\d{1,2})\s+(?:(?:content|total)\s+)?slides?\b', True),
               (r'(?:keep|leave|limit|cap|fix|hold|set|trim|reduce|shorten|condense|fit|cut)\s+(?:the\s+|this\s+|it\s+)?(?:(?:final\s+|output\s+)?(?:deck|presentation|talk|slideshow|content|slides)\s+)?(?:down\s+)?(?:at|to)\s+(?:exactly\s+|only\s+|just\s+|a\s+total\s+of\s+)?(\d{1,2})\s+(?:(?:content|total)\s+)?slides?\b', False),
               (r'(?:reduce|trim|cut|condense|shorten|adapt|convert|merge|compress)\b[^.;\n]{0,40}?\b(?:down\s+)?to\s+(?:exactly\s+|only\s+|just\s+)?(\d{1,2})\s+(?:(?:content|total)\s+)?slides?\b', True),
               (r'(\d{1,2})[- ]slides?\s+(?:deck|presentation|talk|slideshow)\b', True),
               (r'(?:create|make|build|produce|prepare|deliver|generate|write|design|draft|output|render|return|submit|present)\s+(?:a\s+|an\s+|the\s+)?(?:(?:deck|presentation|talk|slideshow)\s+(?:of|with)\s+|total\s+of\s+)?(?:exactly\s+|only\s+|just\s+)?(\d{1,2})[- ]?(?:(?:content|total)\s+)?(?:slides?|pages?)' + _NOUN, False),
               (r'(\d{1,2})\s*(?:\u9875|\u5f20)\s*\u5e7b\u706f\u7247', False)]


def _task_constraints(text):
    c = {}
    if not text:
        return c
    def grab(pat, guard=None):
        for m in re.finditer(pat, text, re.I):
            if guard and guard(text, m):
                continue
            return m.group(1).strip()
        return None
    def add_guard(t, m):
        return bool(re.search(_TASK_ADD_RE, t[max(0, m.start() - 40):m.start()], re.I))
    def src_guard(t, m):
        return bool(re.search(_TASK_SRC_RE, t[max(0, m.start() - 60):m.start()], re.I))
    for pat in _TASK_AT_MOST:
        v = grab(pat, add_guard)
        if v and 2 <= int(v) <= 80:
            c['max_slides'] = int(v)
            break
    if 'max_slides' not in c:
        for pat, use_src in _TASK_FIXED:
            v = grab(pat, src_guard if use_src else None)
            if v and 2 <= int(v) <= 80:
                c['slide_count'] = int(v)
                break
    v = grab(r'(\d{1,3})[\s-]*(?:minutes?|mins?\b|\u5206\u949f)')
    if v and 1 <= int(v) <= 240:
        c['minutes'] = int(v)
    v = grab(r'audience\s*[:\uff1a=]\s*([^\n]{2,80})') or grab(r'audience\s+(?:is|will\s+be)\s+([^\n]{2,80})')
    if v:
        c['audience'] = v.strip(' .;')
    v = grab(r'footer(?:_text)?\s*[:\uff1a=]\s*([^\n]{2,80})')
    if v and v.strip().lower() not in ('none', 'off', 'no', 'n/a'):
        c['footer_text'] = v.strip()
    v = grab(r'language\s*[:\uff1a=]\s*([A-Za-z\u4e00-\u9fff-]{2,12})')
    if v:
        c['language'] = v.lower()
    return c


def _task_text(base):
    for p in (Path(base) / 'task.md', Path(base) / 'TASK.md', Path(base) / 'brief.md', Path('/input/task.md')):
        try:
            if p.is_file() and p.stat().st_size <= 200000:
                return p.read_text('utf8', errors='ignore')
        except Exception:
            continue
    return ''


def _discover_file(base, kind, taken):
    dirs = [Path(base)] + [Path(base) / n for n in ('assets', 'input', 'inputs')] + [Path('/input')]
    files = []
    for d in dirs:
        try:
            if not d.is_dir():
                continue
            for c in sorted(d.rglob('*')):
                try:
                    if c.is_file() and c.stat().st_size <= 40 * 1024 * 1024:
                        files.append(c)
                except Exception:
                    continue
        except Exception:
            continue
    def key(x):
        try:
            return str(x.resolve()).lower()
        except Exception:
            return str(x).lower()
    ex = {key(x) for x in taken if x}
    nm = lambda x: x.name.lower()
    def pick(pred):
        for f in files:
            if key(f) in ex:
                continue
            try:
                if pred(f):
                    return f
            except Exception:
                continue
        return None
    if kind == 'template':
        tpl_ext = ('.pptx', '.potx')
        f = pick(lambda q: q.suffix.lower() in tpl_ext and re.search(r'templ|tpl|master|theme|layout', nm(q)))
        if f is None:
            cands = [q for q in files if q.suffix.lower() in tpl_ext and key(q) not in ex]
            if len(cands) == 1 and not re.search(r'deck|slide|start|old|draft|source', nm(cands[0])):
                f = cands[0]
        return f
    if kind == 'deck':
        f = pick(lambda q: q.suffix.lower() == '.pptx' and re.search(r'deck|start|old|draft|origin|source|edit|adapt', nm(q))
                 and not re.search(r'templ|tpl|master', nm(q)))
        if f is None:
            cands = [q for q in files if q.suffix.lower() == '.pptx' and key(q) not in ex]
            if len(cands) == 1:
                f = cands[0]
        return f
    if kind == 'paper':
        rank = {'.pdf': 0, '.docx': 1, '.md': 2, '.txt': 3}
        cands = [q for q in files if q.suffix.lower() in rank and key(q) not in ex
                 and not re.search(r'^(task|readme|license|skill|submission|case|brief|rubric|instruction|guide|prompt|constraint|evaluation|checklist|environment|grader|manifest|requirements|changelog|notice)\b', nm(q))]
        named = [q for q in cands if re.search(r'paper|manuscript|article|material|source|report|study|abstract|research', nm(q))]
        pool = named or cands
        if pool:
            pool = sorted(pool, key=lambda q: (rank[q.suffix.lower()], nm(q)))
            return pool[0]
    return None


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
    pools = [case]
    for k in ('source', 'inputs', 'input', 'task', 'settings', 'config', 'options'):
        v = case.get(k)
        if isinstance(v, dict):
            pools.append(v)

    def pick(keys):
        for pl in pools:
            for k in keys:
                v = pl.get(k)
                if v not in (None, ''):
                    return v
        return None

    for k in ('audience', 'minutes', 'duration_minutes', 'duration', 'slide_count', 'max_slides', 'slide_limit',
              'footer_text', 'language', 'min_body', 'min_title', 'min_ppi', 'min_figure_height', 'renderer'):
        v = pick((k,))
        if v is None:
            continue
        kk = {'duration_minutes': 'minutes', 'duration': 'minutes', 'slide_limit': 'max_slides'}.get(k, k)
        if kk not in cons:
            cons[kk] = v
    tc = _task_constraints(_task_text(base))
    for k, v in tc.items():
        cons.setdefault(k, v)
    tpl_spec = pick(('template_pptx', 'template', 'layout_template', 'template_path', 'template_file', 'tpl', 'master_pptx',
                     'template_deck', 'slide_template', 'input_template', 'template_slide', 'template_pptx_path',
                     'master_template', 'template_source'))
    tpl_path, tpl_inline = None, None
    if isinstance(tpl_spec, dict):
        if tpl_spec.get('path') or tpl_spec.get('file'):
            tpl_path = _find_file(base, tpl_spec.get('path') or tpl_spec.get('file'))
        elif 'layouts' in tpl_spec or 'theme' in tpl_spec or 'slide_size' in tpl_spec or 'size' in tpl_spec:
            tpl_inline = tpl_spec
    elif tpl_spec:
        tpl_path = _find_file(base, tpl_spec)
    auto = {}
    if tpl_spec is None and tpl_path is None and tpl_inline is None:
        f = _discover_file(base, 'template', [])
        if f is not None:
            tpl_path = f
            auto['template'] = f.name
    deck_inline, deck_path, declared_deck = None, None, None
    dv = pick(('source_deck', 'starting_deck', 'deck_pptx', 'source_pptx', 'deck', 'source_file',
               'deck_file', 'old_deck', 'draft_deck', 'starting_deck_pptx', 'input_deck',
               'starting_deck_path', 'source_deck_path', 'existing_deck', 'starting_slides',
               'deck_source', 'draft_slides', 'input_slides'))
    if isinstance(dv, list):
        deck_inline = {'slides': dv}
    elif isinstance(dv, dict):
        if 'slides' in dv:
            deck_inline = dv
        elif dv.get('path') or dv.get('file'):
            declared_deck = dv
            deck_path = _find_file(base, dv.get('path') or dv.get('file'))
    elif isinstance(dv, str) and dv:
        declared_deck = dv
        deck_path = _find_file(base, dv)
    if deck_inline is None and deck_path is None and declared_deck is None:
        cs = case.get('slides')
        if isinstance(cs, list):
            deck_inline = {'slides': cs}
        elif isinstance(cs, dict) and isinstance(cs.get('slides'), list):
            deck_inline = cs
    if deck_inline is None and deck_path is None and declared_deck is None:
        if isinstance(case.get('source'), str) and case['source'].lower().endswith(('.pptx', '.json')):
            declared_deck = case['source']
            deck_path = _find_file(base, declared_deck)
    if deck_inline is None and deck_path is None and declared_deck is None:
        f = _discover_file(base, 'deck', [tpl_path])
        if f is not None:
            deck_path = f
            auto['deck'] = f.name
    paper_path, declared_paper = None, None
    pv = pick(('paper', 'material', 'paper_path', 'source_md', 'manuscript', 'paper_pdf', 'source_paper',
               'paper_file', 'article', 'source_material', 'research_paper', 'source_document', 'document',
               'paper_document', 'paper_source', 'input_paper', 'manuscript_file', 'material_file',
               'source_pdf', 'pdf_paper', 'input_material', 'reference_paper'))
    if isinstance(pv, str) and pv:
        declared_paper = pv
        paper_path = _find_file(base, pv)
    elif isinstance(pv, dict) and (pv.get('path') or pv.get('file')):
        declared_paper = pv
        paper_path = _find_file(base, pv.get('path') or pv.get('file'))
    if paper_path is None and declared_paper is None and isinstance(case.get('source'), str):
        sv = case['source']
        if not sv.lower().endswith(('.pptx', '.json')):
            declared_paper = sv
            paper_path = _find_file(base, sv)
    paper_text = case.get('paper_text') if isinstance(case.get('paper_text'), str) else None
    if paper_text is None:
        pt = pick(('paper_text',))
        paper_text = pt if isinstance(pt, str) and pt else None
    if paper_path is None and declared_paper is None and paper_text is None:
        f = _discover_file(base, 'paper', [tpl_path, deck_path])
        if f is not None:
            paper_path = f
            auto['paper'] = f.name
    missing = []
    if tpl_spec is not None and tpl_path is None and tpl_inline is None:
        missing.append({'field': 'template', 'value': _short_val(tpl_spec)})
    if deck_inline is None and deck_path is None and declared_deck is not None:
        missing.append({'field': 'deck', 'value': _short_val(declared_deck)})
    if declared_paper is not None and paper_path is None and paper_text is None:
        missing.append({'field': 'paper', 'value': _short_val(declared_paper)})
    oc_raw = case.get('output_contract')
    if oc_raw in (None, '', [], {}):
        for k in ('required_fields', 'output_fields', 'result_fields', 'output_contract_fields', 'result_contract', 'contract'):
            if case.get(k) not in (None, '', [], {}):
                oc_raw = case.get(k)
                break
    return {'case_id': case.get('case_id') or case.get('id') or 'unknown-case', 'case': case, 'base': base,
            'constraints': cons, 'output_contract': _norm_contract(oc_raw),
            'template_path': tpl_path, 'template_inline': tpl_inline, 'deck_path': deck_path,
            'deck_inline': deck_inline, 'paper_path': paper_path, 'paper_text': paper_text,
            'missing_inputs': missing, 'auto_discovered': auto, 'task_constraints': tc}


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
    parts = re.split(r'(?<=[.!?])\s+|(?<=[\u3002\uff01\uff1f])', (text or '').strip())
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


_SKIP_SEC_RE = re.compile(r'(?i)^(references|bibliography|acknowledg|\u53c2\u8003\u6587\u732e|\u81f4\u8c22|funding|conflict|appendix)')
_KEY_SEC_RE = re.compile(r'(?i)(abstract|summary|conclusion|result|discussion|finding|outlook|\u6458\u8981|\u7ed3\u8bba)')
_RESULT_SEC_RE = re.compile(r'(?i)(result|finding|evaluat|experiment|efficiency|performance|analysis|measure|effect|comparison|study|\u7ed3\u679c|\u5b9e\u9a8c|\u6027\u80fd)')


def _paper_sections(paper):
    secs = paper.get('sections') or []
    lv = [s for s in secs if (s.get('text') or '').strip() and (s.get('level') or 0) >= 2]
    if not lv:
        lv = [s for s in secs if (s.get('text') or '').strip()]
    out = []
    for s in lv:
        title = (s.get('title') or '').strip()
        if _SKIP_SEC_RE.match(title):
            continue
        out.append({'id': s.get('id') or 'sec-1', 'title': title or 'Section', 'level': s.get('level') or 2,
                    'text': s.get('text') or ''})
    return out


def _sanitize_refs(sent):
    out = K.REF_RE.sub('the study', sent)
    if out[:1].islower() and out[:1] != sent[:1]:
        out = out[:1].upper() + out[1:]
    return out


def _paper_ref_bad(sent, known_fig_nums, known_tab_nums=None):
    tabs = known_tab_nums or set()
    for m in K.REF_RE.finditer(sent):
        tok = m.group(0).lower()
        if 'fig' in tok or '\u56fe' in tok:
            if m.group(1) not in known_fig_nums:
                return True
        elif m.group(1) not in tabs:
            return True
    return False


def _paper_sentences(text, known_fig_nums, known_tab_nums=None):
    raw = _sentences(text, limit=40)
    kept, dropped = [], []
    for sent in raw:
        if _paper_ref_bad(sent, known_fig_nums, known_tab_nums):
            dropped.append(sent)
        else:
            kept.append(sent)
    if not kept and dropped:
        kept = [_sanitize_refs(x) for x in dropped]
        dropped = []
    return kept, dropped


def deck_from_paper(paper, caseinfo, media=None, max_slides=None):
    media = media if media is not None else {}
    pname = paper.get('name') or 'paper'
    cons = caseinfo.get('constraints') or {}
    try:
        target = int(max_slides or cons.get('slide_count') or cons.get('max_slides') or 0)
    except Exception:
        target = 0
    if target <= 1:
        target = 12
    secs = _paper_sections(paper)
    figs = []
    for k, f in enumerate(paper.get('figures') or []):
        ext = f.get('ext') or 'png'
        part = 'pdfimg%d.%s' % (k + 1, ext)
        media[part] = f.get('bytes') or b''
        figs.append({'label': f.get('label') or ('Fig. %d' % (k + 1)), 'caption': f.get('caption') or '',
                     'ext': ext, 'part': part, 'px_w': f.get('px_w') or 0, 'px_h': f.get('px_h') or 0})
    known_figs, fig_by_num = set(), {}
    for f in figs:
        m = re.search(r'(\d+)', f['label'])
        if m:
            known_figs.add(m.group(1))
            fig_by_num.setdefault(m.group(1), f)
    h1 = [x for x in paper.get('sections') or [] if x.get('level') == 1]
    title = (paper.get('title') or '').strip() or (h1[0]['title'] if h1 else '') or Path(pname).stem.replace('_', ' ').replace('-', ' ')
    first_id = (paper.get('sections') or [{}])[0].get('id') or 'sec-1'
    flat = paper.get('flat') or ''
    title_ev = {'locator': '%s#%s' % (pname, first_id), 'quote': title if title and title in flat else None}
    units, used_fig, used_fids = [], set(), set()
    for sect in secs:
        sents, _dropped = _paper_sentences(sect['text'], known_figs)
        if not sents:
            continue
        local_figs = []
        for m in K.REF_RE.finditer(sect['text']):
            tok = m.group(0).lower()
            num = m.group(1)
            if ('fig' in tok or '\u56fe' in tok) and num in fig_by_num and num not in used_fig:
                used_fig.add(num)
                local_figs.append(fig_by_num[num])
        units.append({'section': sect, 'sents': sents, 'figs': local_figs})
    for f in figs:
        m = re.search(r'(\d+)', f['label'])
        num = m.group(1) if m else ''
        if num and num not in used_fig:
            used_fig.add(num)
            units.append({'section': None, 'sents': [f['caption'] or ('Figure %s' % num)], 'figs': [f], 'kind': 'figure'})
    outline_on = len(secs) >= 2 and target >= 6
    fixed = 2 + (1 if outline_on else 0)
    budget = max(1, target - fixed)
    if len(units) > budget:
        def score(u):
            t = u['section']['title'] if u.get('section') else ''
            sc = 2 if _KEY_SEC_RE.search(t) else 1
            if t and _RESULT_SEC_RE.search(t):
                sc += 1
            if u.get('figs'):
                sc += 1
            return sc
        ranked = sorted(range(len(units)), key=lambda i: (-score(units[i]), i))
        keep = set(ranked[:budget])
        units = [u for i, u in enumerate(units) if i in keep]
    while fixed + len(units) < target:
        cand = sorted([i for i, u in enumerate(units) if len(u['sents']) >= 3], key=lambda i: (-len(units[i]['sents']), i))
        if not cand:
            break
        i = cand[0]
        sents = units[i]['sents']
        mid = (len(sents) + 1) // 2
        cont = units[i].get('_split')
        first = dict(units[i], sents=sents[:mid], figs=([] if cont else units[i].get('figs') or []))
        if cont and units[i].get('section'):
            first['section'] = dict(units[i]['section'])
        second = {'section': units[i].get('section'), 'sents': sents[mid:], 'figs': [], '_split': True,
                  'cont': True, 'kind': units[i].get('kind')}
        units[i:i + 1] = [first, second]
    slides = [{'role': 'title', 'title': title,
               'subtitle': paper.get('subtitle') or str(cons.get('audience') or ''),
               'bullets': [], 'claim': None, 'figures': [], 'table': None, 'notes': '', 'evidence': [title_ev]}]
    if outline_on:
        slides.append({'role': 'outline', 'title': 'Outline', 'subtitle': '',
                       'bullets': [x['title'] for x in secs][:8], 'claim': None, 'figures': [], 'table': None,
                       'notes': '', 'evidence': [{'locator': '%s#%s' % (pname, secs[0]['id']), 'quote': None}]})
    for u in units:
        sect = u.get('section')
        sents = [x for x in u['sents'] if x]
        if not sents:
            continue
        claim = sents[0]
        bullets = sents[1:] or sents[:1]
        loc = '%s#%s' % (pname, sect['id']) if sect else '%s#%s' % (pname, first_id)
        fds = [{'label': f['label'], 'caption': f['caption'], 'source': loc,
                'media_part': f['part'], 'px_w': f['px_w'], 'px_h': f['px_h']} for f in (u.get('figs') or [])]
        role = 'figure' if fds else 'content'
        if sect:
            stitle = sect['title'] + (' (cont.)' if u.get('cont') else '')
        else:
            stitle = (fds[0]['label'] + ': ' + claim)[:90] if fds else 'Figure overview'
        slides.append({'role': role, 'title': stitle, 'subtitle': '', 'claim': claim, 'bullets': bullets,
                       'figures': fds, 'table': None, 'notes': '',
                       'evidence': [{'locator': loc, 'quote': claim if claim in flat else None}]})
    used = ' '.join([x.get('title') or '' for x in slides] + [x.get('claim') or '' for x in slides] +
                    [b for x in slides for b in (x.get('bullets') or [])])
    extras, seen_e = [], set()
    for sect in secs:
        for sent in _sentences(sect['text'], limit=40):
            if _paper_ref_bad(sent, known_figs):
                sent = _sanitize_refs(sent)
            if sent in used or sent in seen_e or len(sent) < 20:
                continue
            seen_e.add(sent)
            extras.append(sent)
    bi = 0
    while fixed + len(units) + bi < target and bi * 4 < len(extras):
        chunk = extras[bi * 4:(bi + 1) * 4]
        bi += 1
        slides.append({'role': 'content', 'title': 'Backup: source details (%d)' % bi, 'subtitle': '',
                       'claim': None, 'bullets': chunk, 'figures': [], 'table': None, 'notes': '',
                       'evidence': [{'locator': '%s#%s' % (pname, secs[0]['id'] if secs else first_id), 'quote': None}]})
    last_id = secs[-1]['id'] if secs else first_id
    slides.append({'role': 'closing', 'title': 'Summary & Discussion', 'subtitle': title, 'bullets': [], 'claim': None,
                   'figures': [], 'table': None, 'notes': '',
                   'evidence': [{'locator': '%s#%s' % (pname, last_id), 'quote': None}]})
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
    if not slides and paper is not None:
        slides = deck_from_paper(paper, caseinfo, media)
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
        def toks(x):
            wt = set(w.lower() for w in re.findall(r'[A-Za-z][A-Za-z-]{2,}', x))
            wt |= set(re.findall(r'[\u4e00-\u9fff]', x))
            wt |= set(re.findall(r'\d{2,}', x))
            return wt
        words = toks(' '.join([slide.get('title') or ''] + (slide.get('bullets') or [])))
        best, best_score = None, 0
        for s in paper['sections']:
            sw = toks(s['title'] + ' ' + s['text'][:400])
            score = len(words & sw) + (2 if s['title'] and s['title'].lower() in (slide.get('title') or '').lower() else 0)
            if score > best_score:
                best, best_score = s, score
        if best is not None and best_score > 0:
            q = _first_sentence(best['text'])
            return [{'locator': '%s#%s' % (paper.get('name') or 'paper.md', best['id']), 'quote': q if q in paper['flat'] else None}]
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


def build_source_coverage(case_id, paper, source_meta, outline_slides, source_slides):
    sel = []
    for sl in outline_slides:
        tab = sl.get('table')
        on = ' '.join([sl.get('title') or '', sl.get('subtitle') or '', sl.get('claim') or ''] +
                      list(sl.get('bullets') or []) +
                      [f.get('caption') or '' for f in (sl.get('figures') or [])] +
                      ([str(c) for c in (tab.get('cells') or [])] if tab else []))
        sel.append((re.sub(r'\s+', ' ', on), re.sub(r'\s+', ' ', sl.get('notes') or '')))
    kind = source_meta.get('kind') or 'none'
    units = []
    if kind == 'paper' and paper is not None:
        pname = paper.get('name') or 'paper'
        for sec in paper.get('sections') or []:
            title = (sec.get('title') or '').strip()
            text = sec.get('text') or ''
            sents = [x.strip() for x in re.split(r'(?<=[.!?])\s+|(?<=[\u3002\uff01\uff1f])', text) if len(x.strip()) >= 8]
            loc = '%s#%s' % (pname, sec.get('id'))
            linked = [x['slide_index'] for x in outline_slides if any((e.get('locator') or '') == loc for e in (x.get('evidence') or []))]
            excluded = bool(_SKIP_SEC_RE.match(title)) or not text.strip()
            on_cnt = note_cnt = 0
            unc = []
            for sent in sents:
                key = re.sub(r'(?i)^\s*(?:figure|fig\.?)\s*\d{1,2}\s*[.:-]?\s*', '', sent)
                key = re.sub(r'\s+', ' ', key)[:60]
                hit_on = bool(key) and any(key in o for o, _ in sel)
                hit_all = hit_on or (bool(key) and any(key in n for _, n in sel))
                if hit_on:
                    on_cnt += 1
                if hit_all:
                    note_cnt += 1
                else:
                    unc.append(sent[:160])
            title_hit = bool(title) and any(title.lower() in (o + ' ' + n).lower() for o, n in sel)
            if excluded:
                status = 'excluded'
            elif sents:
                if on_cnt == len(sents):
                    status = 'covered'
                elif note_cnt > 0 or (linked and title_hit):
                    status = 'partial'
                else:
                    status = 'uncovered'
            else:
                status = 'covered' if title_hit else ('partial' if linked else 'uncovered')
            units.append({'id': sec.get('id'), 'title': title, 'level': sec.get('level'), 'chars': len(text),
                          'status': status, 'slides': linked, 'sentences_total': len(sents),
                          'on_slides': on_cnt, 'in_notes': note_cnt, 'uncovered': unc[:4]})
        unit_kind = 'paper_section'
    else:
        for sl in source_slides or []:
            sidx = sl.get('source_index')
            title = sl.get('title') or ''
            texts = [title, sl.get('claim') or ''] + list(sl.get('bullets') or []) + \
                    [f.get('caption') or '' for f in (sl.get('figures') or [])]
            texts = [re.sub(r'\s+', ' ', str(x)).strip() for x in texts if x and len(str(x).strip()) >= 4]
            mapped = [x['slide_index'] for x in outline_slides if x.get('source_index') == sidx]
            sents = [x for x in texts if len(x) >= 8]
            on_cnt = note_cnt = 0
            unc = []
            for sent in sents:
                key = sent[:60]
                hit_on = any(key in o for o, _ in sel)
                hit_all = hit_on or any(key in n for _, n in sel)
                if hit_on:
                    on_cnt += 1
                if hit_all:
                    note_cnt += 1
                else:
                    unc.append(sent[:160])
            if not sents:
                status = 'covered' if mapped else 'uncovered'
            elif on_cnt == len(sents):
                status = 'covered'
            elif on_cnt > 0 or note_cnt > 0 or mapped:
                status = 'partial'
            else:
                status = 'uncovered'
            if not mapped and status != 'covered':
                status = 'uncovered'
            units.append({'id': 'slide-%d' % sidx, 'title': title, 'level': 0, 'chars': len(' '.join(texts)),
                          'status': status, 'slides': mapped, 'sentences_total': len(sents),
                          'on_slides': on_cnt, 'in_notes': note_cnt, 'uncovered': unc[:4]})
        unit_kind = 'source_slide'
    tot = sum(u['sentences_total'] for u in units)
    on = sum(u['on_slides'] for u in units)
    nt = sum(u['in_notes'] for u in units)
    summary = {'units_total': len(units),
               'covered': sum(1 for u in units if u['status'] == 'covered'),
               'partial': sum(1 for u in units if u['status'] == 'partial'),
               'uncovered': sum(1 for u in units if u['status'] == 'uncovered'),
               'excluded': sum(1 for u in units if u['status'] == 'excluded'),
               'sentences_total': tot, 'sentences_on_slides': on, 'sentences_in_notes': nt,
               'sentences_uncovered': max(0, tot - nt),
               'sentence_coverage_ratio': round(on / tot, 3) if tot else None,
               'note_coverage_ratio': round(nt / tot, 3) if tot else None,
               'uncovered_units': [u['id'] for u in units if u['status'] == 'uncovered'],
               'partial_units': [u['id'] for u in units if u['status'] == 'partial']}
    return {'case_id': case_id, 'unit_kind': unit_kind, 'source': source_meta,
            'note': 'coverage maps source units to slide evidence locators and checks whether every source sentence appears on slides or in speaker notes',
            'summary': summary, 'units': units}


def _fuzzy_field(field, result, aliases):
    f = str(field).lower()
    table = [('cover', 'source_coverage'), ('evidence', 'evidence_map'), ('citation', 'evidence_map'),
             ('outline', 'outline'), ('plan', 'outline'), ('slide', 'slides'),
             ('main', 'outline'), ('summary', 'outline'), ('quote', 'evidence_map'), ('source_locator', 'evidence_map'),
             ('template', 'template_report'), ('layout', 'layout_report'), ('figure', 'figure_report'),
             ('render', 'render_record'), ('preview', 'preview'), ('pdf', 'preview'),
             ('deck', 'deck_pptx'), ('pptx', 'deck_pptx'), ('presentation', 'deck_pptx'),
             ('note', 'speaker_notes'), ('script', 'speaker_notes'), ('verif', 'verification'),
             ('metric', 'metrics'), ('uncert', 'uncertainty'), ('deliver', 'deliverables'),
             ('file', 'deliverables'), ('change', 'changes'), ('limit', 'limitations'),
             ('font', 'font_plan'), ('color', 'color_plan'), ('material', 'material'),
             ('constraint', 'constraints')]
    for key, alias in table:
        if key in f:
            return aliases.get(alias, result.get(alias))
    return None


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
        raw_mt = str(info['paper_text'])
        mt = C.redact_private(raw_mt)
        paper = C.ensure_paper_sections(C.parse_paper_text(mt, 'material.md'))
        material_info = {'format': 'inline_text', 'method': 'case.paper_text', 'chars': len(mt),
                         'sections': len(paper['sections']), 'synthetic_sections': bool(paper.get('synthetic')),
                         'headings_detected': bool(paper.get('headings_detected')), 'title': paper.get('title') or None,
                         'figures': 0, 'images_total': 0, 'redacted': mt != raw_mt}
    elif info['paper_path'] is not None:
        ppath = Path(info['paper_path'])
        ex = C.extract_paper_bytes(ppath.read_bytes(), ppath.name)
        if ex.get('chars', 0) >= 40:
            raw_txt = ex['text'].replace('\r\n', '\n').replace('\r', '\n')
            txt = C.redact_private(raw_txt)
            paper = C.ensure_paper_sections(C.parse_paper_text(txt, ppath.name))
            if ex.get('figures'):
                paper['figures'] = ex['figures']
            material_info = {'format': ex['format'], 'method': ex['method'], 'chars': len(txt),
                             'sections': len(paper['sections']), 'synthetic_sections': bool(paper.get('synthetic')),
                             'headings_detected': bool(paper.get('headings_detected')), 'title': paper.get('title') or None,
                             'figures': len(ex.get('figures') or []), 'images_total': int(ex.get('images_total') or 0),
                             'redacted': txt != raw_txt}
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
        outline['slides'].append({'slide_index': ps['index'], 'source_index': ps.get('source_index'), 'role': ps['role'], 'layout': ps['layout']['name'],
                                  'title': ps['title']['text'], 'title_full': ps['title']['full'],
                                  'subtitle': ps['subtitle']['text'] if ps.get('subtitle') else '',
                                  'claim': ps['claim']['text'] if ps.get('claim') else '',
                                  'bullets': bs, 'figures': figs, 'table': tab,
                                  'footer': (ps.get('footer') or {}).get('text', ''), 'notes': ps['notes'],
                                  'evidence': [{'locator': e['locator'], 'quote': e['quote'], 'quote_verified': e['quote_verified']} for e in ps.get('evidence') or []]})
    coverage = build_source_coverage(case_id, paper, plan['source'], outline['slides'], slides)
    C.save_json(out / 'source_coverage.json', coverage)
    cov_summary = {'file': 'source_coverage.json', 'unit_kind': coverage['unit_kind'], 'summary': coverage['summary']}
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
                     'headings_detected': bool(paper.get('headings_detected')),
                     'figures': len(paper.get('figures') or []),
                     'locator_scheme': '%s#<section-id>; ids are parsed headings or synthetic section anchors (sec-N)' % paper['name']}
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
    cov_sum = coverage['summary']
    cov_uncovered = cov_sum.get('uncovered_units') or []
    if cov_uncovered:
        unc.append({'kind': 'source_uncovered',
                    'detail': '%d of %d %s units are not represented on slides or notes: %s' % (
                        len(cov_uncovered), cov_sum.get('units_total'), coverage['unit_kind'],
                        ', '.join(str(x) for x in cov_uncovered[:8]))})
    elif cov_sum.get('sentences_uncovered'):
        unc.append({'kind': 'source_partial',
                    'detail': '%d source sentences are not represented on slides or notes; partial units: %s' % (
                        cov_sum.get('sentences_uncovered'), ', '.join(str(x) for x in (cov_sum.get('partial_units') or [])[:8]))})
    if not render_record.get('is_office_render'):
        unc.append({'kind': 'render_non_office', 'detail': 'soffice/libreoffice not available; preview.html and deterministic vector preview.pdf were generated for layout inspection, not pixel-accurate Office rendering'})
    limitations = ['preview.html and preview.pdf are deterministic layout approximations; preview.pdf is a vector preview rendered by this skill, not a PowerPoint/LibreOffice export (use --renderer soffice for an Office PDF when LibreOffice is installed)',
                   'text fit relies on deterministic character-width estimates, not real font metrics; check final line breaks in PowerPoint/WPS',
                   'pptx template placeholders without explicit layout/master xfrm fall back to explicit boxes recorded in placeholder_gaps',
                   'images are embedded unchanged; unsupported formats are skipped and reported in uncertainty',
                   'pdf/docx material extraction is heuristic (content streams + ToUnicode maps); scanned, encrypted or image-only PDFs are reported as material_unparsed',
                   'CJK runs use the theme East Asian font or a Microsoft YaHei fallback; preview.pdf draws CJK text with the STSong-Light CID font',
                   'plain-text/pdf/docx heading detection is heuristic (known section names, numbered headings, ALL-CAPS lines); undetected sections fall back to synthetic Section N anchors',
                   'PDF figure extraction decodes embedded JPEG and non-indexed Flate RGB/gray images with nearby Fig./Figure captions; vector figures and other encodings are reported in images_total only',
                   'source_coverage.json uses literal sentence containment on slide text and speaker notes; paraphrased or shortened text lowers sentence_coverage_ratio']
    status = 'complete'
    if plan['uncertainty'].get('missing_figures') or plan['uncertainty'].get('unverified_quotes'):
        status = 'partial'
    if info.get('missing_inputs') or (material_info and paper is None):
        status = 'partial'
    if not plan['slides']:
        status = 'needs_input'
    files = ['deck.pptx', 'naive_deck.pptx', 'preview.html', 'preview.pdf', 'outline.json', 'source_coverage.json', 'layout_report.json', 'template_report.json',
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
                   'source_coverage': cov_summary,
                   'deliverables': deliv, 'uncertainty': unc, 'changes': plan['changes'], 'limitations': limitations,
                   'output_contract': info['output_contract']})
    if info.get('auto_discovered'):
        result['auto_discovered'] = info['auto_discovered']
    if info.get('task_constraints'):
        result['parsed_task_constraints'] = info['task_constraints']
    notes_list = [{'slide_index': x['slide_index'], 'title': x['title'], 'notes': x['notes']} for x in outline['slides']]
    aliases = {'slides': outline['slides'], 'outline': outline, 'layout_report': layout_rep,
               'template_report': template_report, 'figure_report': figure_report, 'evidence_map': evidence_map,
               'render_record': render_record, 'naive_comparison_full': naive_cmp, 'template_layouts': tpl_entries,
               'material': material_info, 'font_plan': plan.get('font_plan'), 'color_plan': plan.get('palette'),
               'palette': plan.get('palette'), 'preview': 'preview.pdf', 'deck_pptx': 'deck.pptx',
               'presentation': 'deck.pptx', 'pptx': 'deck.pptx', 'html': 'preview.html',
               'pdf': (render_record.get('pdf') or {}).get('file'),
               'naive_comparison_file': 'naive_comparison.json',
               'source_coverage': cov_summary, 'coverage': cov_summary,
               'speaker_notes': notes_list, 'notes': notes_list,
               'constraints': plan['constraints'], 'footer': plan['footer'],
               'changes': plan['changes'], 'limitations': limitations,
               'template': result.get('template'), 'source': plan['source'],
               'main_result': outline, 'primary_result': outline, 'result_summary': outline,
               'evidence': evidence_map, 'citations': evidence_map, 'sources': evidence_map,
               'uncertainties': unc, 'naive': naive_cmp, 'preview_pdf': 'preview.pdf',
               'render_record_file': 'render_record.json', 'evidence_map_file': 'evidence_map.json',
               'source_coverage_file': 'source_coverage.json',
               'verification': None, 'error': None}
    for f in (info['output_contract'].get('required_fields') or []):
        if f not in result:
            result[f] = aliases.get(f) if f in aliases else _fuzzy_field(f, result, aliases)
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
            prof = None
            try:
                prof = Path(tempfile.gettempdir()) / ('st_lo_profile_%d' % os.getpid())
                prof.mkdir(parents=True, exist_ok=True)
                args = [tool, '-env:UserInstallation=' + prof.as_uri(), '--headless', '--norestore',
                        '--convert-to', 'pdf', '--outdir', str(out), str(deck_path)]
                proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=240)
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
            finally:
                if prof is not None:
                    shutil.rmtree(str(prof), ignore_errors=True)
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
