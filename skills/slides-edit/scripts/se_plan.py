"""se_plan.py - source text model, evidence/numeric checks, plan validation and deterministic auto planning."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

SCHEMA = 'slides-edit.plan/1'
DEFAULT_CONSTRAINTS = {
    'audience': '', 'minutes': 8, 'slide_count': None, 'max_bullets': 5,
    'max_bullet_chars': 110, 'max_title_chars': 70, 'notes_min_chars': 60,
    'language': 'auto'}

EN_STOP = set((
    'the a an and or of to in on for with by from as at is are was were be been being '
    'this that these those it its we our they their he she his her can could may might '
    'will would should shall do does did done not no but if then than so such also into '
    'over under between among within using used use based via per each more most less '
    'least very high low new novel here there which who whom whose what when where why '
    'how all any both few many some own same other').split())


class SourceError(Exception):
    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code


def norm_ws(text):
    return re.sub(r'\s+', ' ', str(text if text is not None else '')).strip()


def detect_lang(text):
    cjk = len(re.findall(r'[\u4e00-\u9fff]', text or ''))
    lat = len(re.findall(r'[A-Za-z]', text or ''))
    if cjk >= 10 and cjk >= lat * 0.25:
        return 'zh'
    return 'en'


_QUOTE_EDGE = '"\u201c\u201d\u2018\u2019\'\u300c\u300d\u300e\u300f'


def norm_quote(quote):
    return norm_ws(quote).strip(_QUOTE_EDGE).strip()


def quote_in_source(source_flat, quote):
    q = norm_quote(quote)
    return bool(q) and q in source_flat


NUM_RE = re.compile(r'(?<![A-Za-z0-9_.\-\u2212])((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)')


def extract_numbers(text):
    out = []
    s = str(text if text is not None else '')
    for m in NUM_RE.finditer(s):
        raw = m.group(1)
        num = raw.replace(',', '')
        try:
            val = float(num)
        except ValueError:
            continue
        out.append({'raw': raw, 'num': num, 'value': val, 'start': m.start(1), 'end': m.end(1)})
    return out


def _round_matches(slide_num, source_nums):
    dec = len(slide_num.split('.')[1]) if '.' in slide_num else 0
    sv = float(slide_num)
    for src in source_nums:
        try:
            fv = float(src)
        except ValueError:
            continue
        if dec == 0:
            if '.' in src and abs(round(fv) - sv) < 1e-9:
                return src, dec
        else:
            if abs(round(fv, dec) - sv) < 1e-9 and fv != sv:
                return src, dec
    return None


def trace_numbers(text, source_flat, baseline_flat=''):
    src_nums = [n['num'] for n in extract_numbers(source_flat)]
    src_set = set(src_nums)
    base_set = set(n['num'] for n in extract_numbers(baseline_flat))
    traced, issues = [], []
    for tok in extract_numbers(text):
        num = tok['num']
        if num in src_set:
            traced.append({'raw': tok['raw'], 'value': num, 'trace': 'source'})
        elif num in base_set:
            traced.append({'raw': tok['raw'], 'value': num, 'trace': 'baseline'})
        else:
            rnd = _round_matches(num, src_nums)
            if rnd:
                issues.append({'kind': 'rounding_from_source', 'raw': tok['raw'], 'value': num,
                               'source_value': rnd[0], 'decimals': rnd[1],
                               'message': 'slide value %s is a rounded form of source value %s' % (tok['raw'], rnd[0])})
            else:
                issues.append({'kind': 'unsupported_number', 'raw': tok['raw'], 'value': num,
                               'message': 'number %s is not traceable to the source or unchanged baseline text' % tok['raw']})
    return {'traced': traced, 'issues': issues}


def _read_docx(path):
    w = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read('word/document.xml'))
    paras = []
    for p in root.iter(w + 'p'):
        txt = ''.join(t.text or '' for t in p.iter(w + 't')).strip()
        if txt:
            paras.append(txt)
    return '\n'.join(paras)


def _read_pdf(path):
    tool = shutil.which('pdftotext')
    if not tool:
        raise SourceError('pdf_text_tool_missing',
                          'PDF source needs pdftotext (poppler-utils); convert it to .md/.txt or install poppler-utils')
    try:
        r = subprocess.run([tool, '-layout', path, '-'], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    except Exception as exc:
        raise SourceError('pdf_text_extract_failed', 'pdftotext could not run: %s' % exc)
    if r.returncode != 0:
        raise SourceError('pdf_text_extract_failed', 'pdftotext exited with code %d' % r.returncode)
    return r.stdout.decode('utf8', 'replace')


def read_source(path):
    if not path or not os.path.isfile(path):
        raise SourceError('source_missing', 'source file not found: %s' % (path or '(none)'))
    ext = os.path.splitext(path)[1].lower()
    note = ''
    if ext == '.docx':
        text = _read_docx(path)
        fmt = 'docx'
    elif ext == '.pdf':
        text = _read_pdf(path)
        fmt = 'pdf'
        note = 'text extracted with pdftotext -layout'
    else:
        with open(path, 'rb') as fh:
            raw = fh.read()
        if b'\x00' in raw[:2048]:
            raise SourceError('source_binary', 'source file looks binary; provide .md/.txt/.pdf/.docx')
        text = raw.decode('utf8', 'replace').lstrip('\ufeff')
        fmt = ext.lstrip('.') or 'txt'
    flat = norm_ws(text)
    if not flat:
        raise SourceError('source_empty', 'source has no readable text')
    return {'text': text, 'flat': flat, 'format': fmt, 'path': path, 'note': note,
            'sha256': hashlib.sha256(text.encode('utf8')).hexdigest()}


def _find_input(base, case, key, exts, patterns, exclude):
    val = case.get(key)
    if val:
        p = val if os.path.isabs(val) else os.path.join(base, val)
        if os.path.isfile(p):
            return p, None
        return None, {'code': 'declared_file_missing', 'key': key, 'path': str(val),
                      'message': 'declared %s was not found in the case directory' % key}
    cands = []
    for fn in sorted(os.listdir(base)):
        low = fn.lower()
        if low == 'case.json':
            continue
        if os.path.splitext(low)[1] not in exts:
            continue
        p = os.path.join(base, fn)
        if p in exclude:
            continue
        for pat in patterns:
            if pat in low:
                cands.append(p)
                break
    if cands:
        return cands[0], None
    return None, {'code': 'input_not_found', 'key': key, 'message': 'no %s file found in the case directory' % key}


def load_case(input_dir):
    base = os.path.abspath(input_dir)
    issues = []
    case = {}
    cpath = os.path.join(base, 'case.json')
    if os.path.isfile(cpath):
        try:
            with open(cpath, 'r', encoding='utf8') as fh:
                case = json.load(fh)
            if not isinstance(case, dict):
                raise ValueError('case.json is not an object')
        except Exception as exc:
            issues.append({'code': 'case_json_invalid', 'message': 'case.json could not be parsed: %s' % exc})
            case = {}
    else:
        issues.append({'code': 'case_json_missing', 'message': 'case.json not found; inputs were discovered by file name'})
    for nested in ('inputs', 'files', 'resources'):
        if isinstance(case.get(nested), dict):
            for k, v in case[nested].items():
                if isinstance(v, str):
                    case.setdefault(k, v)
    src, e = _find_input(base, case, 'source', ('.md', '.txt', '.pdf', '.docx'),
                         ('source', 'paper', 'abstract', 'manuscript', 'draft', 'brief'), set())
    if e:
        issues.append(e)
    deck, e = _find_input(base, case, 'starting_deck', ('.pptx',), ('starting', 'deck', 'draft', 'input'),
                          set(p for p in [src] if p))
    if e:
        issues.append(e)
    tpl, e = _find_input(base, case, 'template_pptx', ('.pptx',), ('template', 'master', 'theme', 'brand'),
                         set(p for p in [src, deck] if p))
    if e and not case.get('template_pptx'):
        issues.append(e)
    plan_path = None
    if case.get('plan'):
        plan_path, e = _find_input(base, case, 'plan', ('.json',), ('plan',), set(p for p in [src, deck, tpl] if p))
        if e:
            issues.append(e)
    else:
        cand = os.path.join(base, 'edit_plan.json')
        if os.path.isfile(cand):
            plan_path = cand
    constraints = dict(DEFAULT_CONSTRAINTS)
    if isinstance(case.get('constraints'), dict):
        constraints.update(case['constraints'])
    for k in ('slide_count', 'max_bullets', 'max_bullet_chars', 'max_title_chars', 'notes_min_chars', 'minutes'):
        v = constraints.get(k)
        if v is not None:
            try:
                constraints[k] = int(v)
            except (TypeError, ValueError):
                constraints[k] = DEFAULT_CONSTRAINTS.get(k)
    lang = str(constraints.get('language') or 'auto').lower()
    constraints['language'] = lang
    case_id = case.get('case_id') or os.path.basename(base.rstrip('/\\')) or 'case'
    return {'dir': base, 'case': case, 'case_id': str(case_id), 'source': src,
            'starting_deck': deck, 'template_pptx': tpl, 'plan': plan_path,
            'constraints': constraints, 'output_contract': case.get('output_contract') or {},
            'issues': issues}


HEADING_RE = re.compile(r'^(#{1,6})\s+(.*)$')
NUM_HEAD_RE = re.compile(r'^(\d+(?:\.\d+)*)[.)]?\s+[A-Z\u4e00-\u9fff]')


def split_sentences(text):
    flat = norm_ws(text)
    res = []
    n = len(flat)
    start = 0
    i = 0
    while i < n:
        ch = flat[i]
        if ch in '.!?\u3002\uff01\uff1f':
            j = i + 1
            while j < n and flat[j] in '"\'\u201d\u2019)]}':
                j += 1
            prev = flat[start:i]
            abbr = False
            if ch == '.':
                m = re.search(r'([A-Za-z]+)$', prev)
                if m and m.group(1).lower() in ('fig', 'figs', 'table', 'no', 'vs', 'eq', 'al', 'dr', 'mr', 'ms', 'approx', 'cf'):
                    abbr = True
                if re.search(r'(?:Fig\.?|Figure|Table|Eq\.?|Ref\.?|No\.?)\s+\d+$', prev):
                    abbr = True
            end_ok = (j >= n) or (flat[j] == ' ') or ch in '\u3002\uff01\uff1f'
            if end_ok and not abbr:
                seg = flat[start:j].strip()
                if seg:
                    res.append(seg)
                start = j
                i = j
                continue
        i += 1
    tail = flat[start:].strip()
    if tail:
        res.append(tail)
    return res


def parse_source_sections(text):
    sections = []
    cur = {'heading': '', 'level': 0, 'lines': []}

    def flush():
        if cur['heading'] or any(norm_ws(x) for x in cur['lines']):
            sections.append({'heading': cur['heading'], 'level': cur['level'], 'lines': list(cur['lines'])})

    for raw in str(text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        m = HEADING_RE.match(line)
        if m:
            flush()
            cur = {'heading': norm_ws(m.group(2)), 'level': len(m.group(1)), 'lines': []}
            continue
        if (len(line) <= 80 and not line.startswith('|') and not line.startswith('-')
                and not line.startswith('*') and not re.search(r'[.!?\u3002\uff01\uff1f;\uff1b:,\uff0c]$', line)
                and NUM_HEAD_RE.match(line)):
            flush()
            cur = {'heading': norm_ws(line), 'level': 2, 'lines': []}
            continue
        cur['lines'].append(line)
    flush()
    out = []
    for sec in sections:
        sents = split_sentences(' '.join(sec['lines']))
        out.append({'heading': sec['heading'], 'level': sec['level'], 'sentences': sents})
    return out


def _stem(w):
    if len(w) <= 3 or not w.isalpha():
        return w
    for suf in ('ing', 'ied', 'ies', 'ed', 'es', 's'):
        if w.endswith(suf):
            base = w[:-len(suf)]
            if len(base) >= 3:
                if suf in ('ied', 'ies'):
                    return base + 'y'
                return base
    return w


def tokens(s):
    s = str(s if s is not None else '')
    low = s.lower()
    out = set()
    for w in re.findall(r'[a-z0-9]+', low):
        if len(w) >= 2 and w not in EN_STOP:
            out.add(_stem(w))
    for run in re.findall(r'[\u4e00-\u9fff]+', s):
        for k in range(len(run) - 1):
            out.add('zh:' + run[k:k + 2])
    return out


def compress_text(s, limit, ellipsis='\u2026'):
    s = norm_ws(s)
    limit = int(limit)
    if len(s) <= limit:
        return s
    if limit <= 1:
        return s[:limit]
    budget = limit - len(ellipsis)
    cut = s[:budget]
    best = -1
    for m in re.finditer(r'[,;:\uff0c\uff1b\uff1a\u3001]\s*|\s+(?:and|while|whereas|but)\s+', cut):
        if m.start() >= int(budget * 0.45):
            best = m.start()
    if best > 0:
        out = cut[:best].rstrip(' ,;:\uff0c\uff1b\uff1a\u3001')
    else:
        sp = cut.rfind(' ')
        if sp >= int(budget * 0.45):
            out = cut[:sp].rstrip()
        else:
            out = cut.rstrip()
    return (out + ellipsis)[:limit]


def extract_fig_table(text):
    fig, tab = '', ''
    m = re.search(r'(?:Fig\.?|Figure|\u56fe)\s*(\d+[a-z]?)', text or '')
    if m:
        fig = ('\u56fe ' if '\u56fe' in m.group(0) else 'Fig. ') + m.group(1)
    m = re.search(r'(?:Table|\u8868)\s*(\d+)', text or '')
    if m:
        tab = ('\u8868 ' if '\u8868' in m.group(0) else 'Table ') + m.group(1)
    return fig, tab


def make_notes(lang, claim, bullets, notes_min):
    claim = norm_ws(claim)
    if len(claim) > 180:
        claim = compress_text(claim, 180)
    n = len(bullets)
    if lang == 'zh':
        text = ('\u672c\u9875\u5148\u8bf4\u660e\uff1a%s \u968f\u540e\u6309\u8981\u70b9\u4f9d\u6b21\u5c55\u5f00\uff0c\u7ed3\u5408\u9875\u9762\u4e0a\u7684\u8bc1\u636e\u6807\u8bb0\u8bb2\u89e3\uff0c\u6700\u540e\u7528\u4e00\u53e5\u8bdd\u6536\u675f\u5e76\u8fc7\u6e21\u5230\u4e0b\u4e00\u9875\u3002'
                % (claim,))
        pads = ['\u5fc5\u8981\u65f6\u56de\u6307\u6765\u6e90\u4e2d\u7684\u56fe\u8868\u7f16\u53f7\u3002',
                '\u7559\u7ed9\u542c\u4f17\u7247\u523b\u6d88\u5316\u5173\u952e\u6570\u5b57\u3002',
                '\u786e\u8ba4\u7ed3\u8bba\u4e0e\u7814\u7a76\u95ee\u9898\u76f4\u63a5\u547c\u5e94\u3002']
    else:
        text = ('Open this slide with the core claim: %s Then walk through the supporting points in order and '
                'point to the figure or table markers on screen. Close with one sentence that links the takeaway to the next slide.'
                % (claim,))
        pads = ['Pause briefly so the key number can be absorbed.',
                'Invite one clarifying question before moving on.',
                'Tie the takeaway back to the audience question stated at the start.']
    k = 0
    while len(norm_ws(text)) < notes_min and k < 10:
        pad = pads[k % len(pads)]
        text = (text + pad) if lang == 'zh' else (text + ' ' + pad)
        k += 1
    return norm_ws(text)


def _ref_slide(item):
    v = item.get('source_slide', item.get('slide'))
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.isdigit():
        return int(v)
    return None


def validate_plan(plan, constraints, baseline_count, source_flat, baseline_slides=None):
    issues = []

    def err(code, slide, detail):
        issues.append({'severity': 'error', 'code': code, 'slide': slide, 'detail': detail})

    def warn(code, slide, detail):
        issues.append({'severity': 'warn', 'code': code, 'slide': slide, 'detail': detail})

    if not isinstance(plan, dict):
        err('plan_not_object', None, 'plan must be a JSON object')
        return {'ok': False, 'issues': issues, 'error_count': len(issues), 'warning_count': 0, 'final_slide_count': 0, 'evidence_count': 0}
    if plan.get('schema') != SCHEMA:
        err('plan_schema', None, 'expected schema %s' % SCHEMA)
    slides = plan.get('slides')
    if not isinstance(slides, list) or not slides:
        err('plan_empty', None, 'slides must be a non-empty list')
        return {'ok': False, 'issues': issues, 'error_count': len(issues), 'warning_count': 0, 'final_slide_count': 0, 'evidence_count': 0}
    sc = constraints or {}
    max_bullets = int(sc.get('max_bullets') or 5)
    max_bullet_chars = int(sc.get('max_bullet_chars') or 110)
    max_title_chars = int(sc.get('max_title_chars') or 70)
    notes_min = int(sc.get('notes_min_chars') if sc.get('notes_min_chars') is not None else 60)
    want_count = sc.get('slide_count')
    seen_src = {}
    final = []
    evidence_total = 0
    for i, item in enumerate(slides, 1):
        if not isinstance(item, dict):
            err('slide_not_object', i, 'slide entry must be an object')
            continue
        action = item.get('action')
        label = i
        if action not in ('keep', 'edit', 'insert', 'delete'):
            err('bad_action', label, 'action must be keep/edit/insert/delete, got %r' % (action,))
            continue
        if action == 'delete':
            src_i = _ref_slide(item)
            if not isinstance(src_i, int) or not (1 <= src_i <= baseline_count):
                err('delete_bad_source_slide', label, 'delete must reference baseline slide 1..%d' % baseline_count)
            elif src_i in seen_src:
                err('duplicate_source_slide', label, 'baseline slide %d referenced twice' % src_i)
            else:
                seen_src[src_i] = action
            if not norm_ws(item.get('reason') or ''):
                warn('delete_without_reason', label, 'delete entry has no reason')
            continue
        src_i = _ref_slide(item)
        if action in ('keep', 'edit'):
            if not isinstance(src_i, int) or not (1 <= src_i <= baseline_count):
                err('bad_source_slide', label, 'action %s must reference baseline slide 1..%d' % (action, baseline_count))
            elif src_i in seen_src:
                err('duplicate_source_slide', label, 'baseline slide %d referenced twice' % src_i)
            else:
                seen_src[src_i] = action
        elif action == 'insert':
            if src_i not in (None, 0):
                err('insert_has_source_slide', label, 'insert entry must not reuse a baseline slide')
        final.append((label, action, item))
        bs = None
        if action == 'keep' and baseline_slides and isinstance(src_i, int) and 1 <= src_i <= len(baseline_slides):
            bs = baseline_slides[src_i - 1]
        raw_title = item.get('title')
        if action == 'keep' and (raw_title is None or not norm_ws(raw_title)) and bs:
            raw_title = bs.get('title') or ''
        raw_bullets = item.get('bullets')
        if action == 'keep' and raw_bullets is None and bs:
            raw_bullets = bs.get('body') or []
        raw_notes = item.get('notes')
        if action == 'keep' and raw_notes is None and bs:
            raw_notes = bs.get('notes') or ''
        title = norm_ws(raw_title or '')
        if not title:
            err('missing_title', label, 'title is empty')
        elif len(title) > max_title_chars:
            err('title_too_long', label, 'title is %d chars > max_title_chars %d' % (len(title), max_title_chars))
        bullets_raw = raw_bullets
        if not isinstance(bullets_raw, list) or not bullets_raw:
            err('missing_bullets', label, 'bullets must be a non-empty list')
            bullets_raw = []
        if len(bullets_raw) > max_bullets:
            err('too_many_bullets', label, '%d bullets > max_bullets %d' % (len(bullets_raw), max_bullets))
        bullets = []
        for bi, b in enumerate(bullets_raw, 1):
            bt = norm_ws(b if isinstance(b, str) else '')
            bullets.append(bt)
            if not bt:
                err('empty_bullet', label, 'bullet %d is empty' % bi)
            elif len(bt) > max_bullet_chars:
                err('bullet_too_long', label, 'bullet %d is %d chars > max_bullet_chars %d' % (bi, len(bt), max_bullet_chars))
        notes = norm_ws(raw_notes or '')
        if notes_min > 0 and len(notes) < notes_min:
            err('notes_too_short', label, 'notes are %d chars < notes_min_chars %d' % (len(notes), notes_min))
        ev = item.get('evidence')
        if not isinstance(ev, list) or not ev:
            err('missing_evidence', label, 'evidence must be a non-empty list')
            ev = []
        evidence_total += len(ev)
        for ei, e in enumerate(ev, 1):
            if not isinstance(e, dict):
                err('bad_evidence', label, 'evidence %d must be an object' % ei)
                continue
            quote = norm_quote(e.get('quote') or '')
            if not quote:
                err('empty_quote', label, 'evidence %d has no quote' % ei)
            elif quote not in source_flat:
                err('quote_not_in_source', label, 'evidence %d quote is not an exact substring of the source: %r' % (ei, quote[:70]))
        base_flat = ''
        if bs is not None:
            base_flat = norm_ws(' '.join([bs.get('title', '')] + list(bs.get('body', [])) + [bs.get('notes', '')]))
        text = ' '.join([title] + bullets + [notes])
        tr = trace_numbers(text, source_flat, base_flat)
        for iss in tr['issues']:
            err(iss['kind'], label, iss['message'])
    if want_count is not None and len(final) != int(want_count):
        err('slide_count_mismatch', None, '%d output slides != fixed slide_count %s' % (len(final), want_count))
    ok = not any(x['severity'] == 'error' for x in issues)
    return {'ok': ok, 'issues': issues,
            'error_count': sum(1 for x in issues if x['severity'] == 'error'),
            'warning_count': sum(1 for x in issues if x['severity'] == 'warn'),
            'final_slide_count': len(final), 'evidence_count': evidence_total}


_LOW_VALUE_RE = re.compile(r'(?i)(not embedded|placeholder|lorem ipsum|\bTODO\b|\bTBD\b|^https?://|\||^>|fictional synthetic sample|self-test only|not a real paper|official case|demo and self-test)')
_BOILER_RE = re.compile(r'(?i)\b(backup|appendix|spare|thank|questions|q\s*&\s*a|agenda|outline|references)\b|\u9644\u5f55|\u5907\u4efd|\u8c22\u8c22|\u81f4\u8c22|\u5907\u7528|\u76ee\u5f55|\u53c2\u8003\u6587\u732e')


def _is_low_value(s):
    return bool(_LOW_VALUE_RE.search(s)) or len(norm_ws(s)) < 25


def _pool_from_source(source_text):
    sections = parse_source_sections(source_text)
    pool = []
    for si, sec in enumerate(sections):
        for s in sec['sentences']:
            if _is_low_value(s):
                continue
            if len(tokens(s)) < 2:
                continue
            pool.append({'idx': len(pool), 'text': s, 'section': sec['heading'], 'si': si})
    return pool


def _coverage(part, whole):
    if not part:
        return 0.0
    return len(part & whole) / float(len(part))


def _match_quote(bullet, pool):
    bt = tokens(bullet)
    best = None
    best_cov = 0.0
    for p in pool:
        cov = _coverage(bt, tokens(p['text']))
        if cov > best_cov + 1e-9:
            best_cov = cov
            best = p
    if best is None or best_cov < 0.45:
        return None, best_cov
    return best, best_cov


def _evidence_from_quotes(pairs, slide_no):
    ev = []
    by_key = {}
    for bi, p in pairs:
        if not p:
            continue
        key = p['text']
        if key in by_key:
            by_key[key]['supports'] = by_key[key]['supports'] + '; bullet %d' % bi
            continue
        fig, tab = extract_fig_table(key)
        item = {'slide': slide_no, 'quote': key, 'supports': 'bullet %d' % bi}
        if fig:
            item['figure'] = fig
        if tab:
            item['table'] = tab
        by_key[key] = item
        ev.append(item)
    return ev


def _keep_allowed(bs, pool, constraints, source_flat):
    title = norm_ws(bs.get('title') or '')
    body = [norm_ws(x) for x in (bs.get('body') or []) if norm_ws(x)]
    notes = norm_ws(bs.get('notes') or '')
    max_bullets = int(constraints.get('max_bullets') or 5)
    max_bullet_chars = int(constraints.get('max_bullet_chars') or 110)
    max_title_chars = int(constraints.get('max_title_chars') or 70)
    notes_min = int(constraints.get('notes_min_chars') if constraints.get('notes_min_chars') is not None else 60)
    if not title or len(title) > max_title_chars:
        return False, []
    if not body or len(body) > max_bullets:
        return False, []
    if any(len(b) > max_bullet_chars for b in body):
        return False, []
    if notes_min > 0 and len(notes) < notes_min:
        return False, []
    if trace_numbers(' '.join([title] + body + [notes]), source_flat, '')['issues']:
        return False, []
    quotes = []
    for b in body:
        if not tokens(b):
            return False, []
        m, _cov = _match_quote(b, pool)
        if m is None:
            return False, []
        quotes.append(m)
    return True, quotes


def build_auto_plan(source_text, baseline_slides, constraints, source_meta=None):
    sc = dict(DEFAULT_CONSTRAINTS)
    sc.update(constraints or {})
    lang = str(sc.get('language') or 'auto').lower()
    source_flat = norm_ws(source_text)
    if lang == 'auto':
        lang = detect_lang(source_text)
    lang = 'zh' if lang.startswith('zh') else 'en'
    max_bullets = int(sc.get('max_bullets') or 5)
    max_bullet_chars = int(sc.get('max_bullet_chars') or 110)
    max_title_chars = int(sc.get('max_title_chars') or 70)
    notes_min = int(sc.get('notes_min_chars') if sc.get('notes_min_chars') is not None else 60)
    want = sc.get('slide_count')
    want = int(want) if want is not None else None
    pool = _pool_from_source(source_text)
    if not pool:
        raise SourceError('source_no_sentences', 'source contains no usable sentences for slide content')
    all_src_tokens = set()
    for p in pool:
        all_src_tokens |= tokens(p['text'])
    base = []
    for i, bs in enumerate(baseline_slides or []):
        title = norm_ws(bs.get('title') or '')
        body = [norm_ws(x) for x in (bs.get('body') or []) if norm_ws(x)]
        notes = norm_ws(bs.get('notes') or '')
        bt = tokens(' '.join([title] + body + [notes]))
        overlap = _coverage(bt, all_src_tokens) if bt else 0.0
        boiler = bool(_BOILER_RE.search(title)) or bool(body and _BOILER_RE.search(body[0]))
        base.append({'index': i + 1, 'title': title, 'body': body, 'notes': notes,
                     'layout': bs.get('layout_name') or '', 'bt': bt, 'title_tokens': tokens(title),
                     'overlap': overlap, 'boiler': boiler, 'empty': not title and not body,
                     'notes_short': notes_min > 0 and len(notes) < notes_min})
    n_base = len(base)
    deleted = set()
    if n_base == 0:
        inserts_needed = want if want is not None else min(5, max(1, len(pool) // 2))
    elif want is None:
        for b in base:
            if b['empty'] or (b['boiler'] and b['overlap'] < 0.15):
                deleted.add(b['index'])
        inserts_needed = 0
    elif want < n_base:
        order = sorted(base, key=lambda b: (0 if b['boiler'] else 1, 0 if b['empty'] else 1, b['overlap'], -b['index']))
        for b in order[:n_base - want]:
            deleted.add(b['index'])
        inserts_needed = 0
    else:
        inserts_needed = want - n_base
    kept = [b for b in base if b['index'] not in deleted]
    result_slides = []
    used = set()
    final_no = 0
    last_src = None
    layout_default = ''
    for b in kept:
        final_no += 1
        keep_ok, keep_quotes = _keep_allowed(b, pool, sc, source_flat)
        if keep_ok:
            result_slides.append({'action': 'keep', 'source_slide': b['index'],
                                  'title': b['title'], 'bullets': b['body'],
                                  'claim': b['body'][0] if b['body'] else b['title'],
                                  'notes': b['notes'],
                                  'evidence': _evidence_from_quotes(list(enumerate(keep_quotes, 1)), final_no),
                                  'reason': 'Baseline slide already fits the constraints and matches source evidence; kept verbatim.',
                                  'layout': b['layout']})
            last_src = b['index']
            if b['layout']:
                layout_default = b['layout']
            continue
        scored = []
        for p in pool:
            if p['idx'] in used:
                continue
            pt = tokens(p['text'])
            ov = len(pt & b['bt'])
            sec_bonus = 0.5 if (p['section'] and (tokens(p['section']) & b['title_tokens'])) else 0.0
            num_bonus = 0.25 if extract_numbers(p['text']) else 0.0
            score = ov + sec_bonus + num_bonus - 0.001 * (len(p['text']) / 100.0)
            if score > 0:
                scored.append((score, -p['idx'], p))
        chosen = []
        if scored:
            scored.sort(key=lambda x: (-x[0], -x[1]))
            chosen = [x[2] for x in scored[:max_bullets]]
        if not chosen:
            cands = [p for p in pool if p['idx'] not in used] or pool
            chosen = cands[:min(max_bullets, max(1, len(cands)))]
        chosen.sort(key=lambda p: p['idx'])
        for p in chosen:
            used.add(p['idx'])
        bullets = [compress_text(p['text'], max_bullet_chars) for p in chosen]
        top = max(chosen, key=lambda p: (len(tokens(p['text']) & b['bt']), -p['idx']))
        claim = compress_text(top['text'], 200)
        title = b['title']
        if not title or len(title) > max_title_chars or _coverage(tokens(title), all_src_tokens) < 0.34:
            title = compress_text(top['text'], max_title_chars)
        evidence = _evidence_from_quotes([(i + 1, p) for i, p in enumerate(chosen)], final_no)
        notes = make_notes(lang, claim, bullets, notes_min)
        bits = []
        if len(b['body']) > max_bullets:
            bits.append('bullet count %d > %d' % (len(b['body']), max_bullets))
        if any(len(x) > max_bullet_chars for x in b['body']):
            bits.append('bullet text exceeds %d chars' % max_bullet_chars)
        if b['notes_short']:
            bits.append('speaker notes shorter than %d chars' % notes_min)
        if not bits:
            bits.append('rewritten from source evidence')
        result_slides.append({'action': 'edit', 'source_slide': b['index'],
                              'title': title, 'bullets': bullets, 'claim': claim, 'notes': notes,
                              'evidence': evidence,
                              'reason': 'Edited in place: ' + '; '.join(bits) + '.',
                              'layout': b['layout']})
        last_src = b['index']
        if b['layout']:
            layout_default = b['layout']
    for _ in range(inserts_needed):
        final_no += 1
        cands = [p for p in pool if p['idx'] not in used] or pool
        chosen = cands[:max_bullets]
        for p in chosen:
            used.add(p['idx'])
        bullets = [compress_text(p['text'], max_bullet_chars) for p in chosen]
        top = chosen[0]
        title = compress_text(top['text'], max_title_chars)
        claim = compress_text(top['text'], 200)
        evidence = _evidence_from_quotes([(i + 1, p) for i, p in enumerate(chosen)], final_no)
        notes = make_notes(lang, claim, bullets, notes_min)
        result_slides.append({'action': 'insert', 'source_slide': None, 'after': last_src,
                              'title': title, 'bullets': bullets, 'claim': claim, 'notes': notes,
                              'evidence': evidence,
                              'reason': 'Inserted to reach the fixed slide count using uncovered source content.',
                              'layout': layout_default})
    delete_entries = []
    for b in base:
        if b['index'] in deleted:
            why = ('Removed to meet fixed slide_count %s.' % want) if want is not None else 'Removed non-essential or empty slide.'
            if b['boiler']:
                why = 'Backup/appendix-style slide outside the fixed slide budget; ' + why
            delete_entries.append({'action': 'delete', 'source_slide': b['index'], 'reason': why})
    return {'schema': SCHEMA, 'mode': 'auto', 'language': lang,
            'source_sha256': (source_meta or {}).get('sha256') or hashlib.sha256(str(source_text).encode('utf8')).hexdigest(),
            'slides': result_slides + delete_entries}
