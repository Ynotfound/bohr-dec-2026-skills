'''IO, case loading and output-contract helpers for writing-hedging-prevent (stdlib only).'''
import json
import re
import unicodedata
from pathlib import Path

CJK_RE = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
CONTRACT_KEYS = ('output_contract', 'outputContract', 'output_requirements')
OUTLINE_KEYS = ('outline', 'discussion_outline', 'outline_items', '讨论提纲', '提纲')
RECORD_KEYS = ('research_records', 'records', 'research_notes', 'materials', 'evidence', 'study_records', '研究记录')
REQ_KEYS = ('style_requirements', 'style', 'requirements', 'scope', 'writing_requirements', 'constraints', 'format', '文体要求', '写作要求', '范围要求')
TEXT_KEYS = ('text', 'content', 'item', 'statement', 'claim', 'point', 'description', 'summary', 'sentence', 'body')
ID_KEYS = ('id', 'key', 'item_id', 'ref', 'no')


def norm(text):
    if text is None:
        return ''
    s = unicodedata.normalize('NFC', str(text))
    return s.replace('\ufeff', '').replace('\r\n', '\n').replace('\r', '\n')


def read_json(path):
    p = Path(path)
    try:
        raw = p.read_text(encoding='utf-8-sig')
    except OSError as e:
        raise ValueError('cannot read %s: %s' % (p.name, e.strerror or e))
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError('cannot parse JSON in %s line %d col %d: %s' % (p.name, e.lineno, e.colno, e.msg))


def read_text(path):
    p = Path(path)
    try:
        return norm(p.read_text(encoding='utf-8-sig'))
    except UnicodeDecodeError as e:
        raise ValueError('file is not valid UTF-8: %s (%s)' % (p.name, str(e)[:80]))
    except OSError as e:
        raise ValueError('cannot read %s: %s' % (p.name, e.strerror or e))


def dump_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def flatten_strings(obj, skip_keys=()):
    out = []
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, str):
            out.append(cur)
        elif isinstance(cur, dict):
            for k, v in cur.items():
                if str(k) in skip_keys:
                    continue
                stack.append(v)
        elif isinstance(cur, (list, tuple)):
            for v in cur:
                stack.append(v)
    return out


def _search(obj, keys):
    if not isinstance(obj, dict):
        return None
    for k in keys:
        if k in obj and obj[k] not in (None, '', [], {}):
            return obj[k]
    queue = [v for v in obj.values() if isinstance(v, (dict, list))]
    while queue:
        cur = queue.pop(0)
        if isinstance(cur, list):
            for v in cur:
                if isinstance(v, (dict, list)):
                    queue.append(v)
            continue
        for k in keys:
            if k in cur and cur[k] not in (None, '', [], {}):
                return cur[k]
        for v in cur.values():
            if isinstance(v, (dict, list)):
                queue.append(v)
    return None


def find_case_id(case):
    if isinstance(case, dict):
        for key in ('case_id', 'caseId', 'id'):
            v = case.get(key)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v).strip()
        for sub in ('meta', 'metadata', 'case'):
            if isinstance(case.get(sub), dict):
                v = find_case_id(case[sub])
                if v:
                    return v
    return ''


def parse_contract_spec(spec):
    fields = []
    seen = set()

    def add(name, typ='string', required=True, desc=''):
        name = str(name).strip()
        if not name or name in seen:
            return
        seen.add(name)
        fields.append({'field': name, 'type': typ or 'string', 'required': bool(required), 'desc': str(desc or '')})

    if spec is None:
        return fields
    if isinstance(spec, str):
        add(spec)
        return fields
    if isinstance(spec, list):
        for item in spec:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                name = None
                for k in ('name', 'field', 'key', 'id'):
                    if isinstance(item.get(k), str):
                        name = item[k]
                        break
                if name is None:
                    continue
                add(name, item.get('type', 'string'), item.get('required', True), item.get('description', item.get('desc', '')))
        return fields
    if isinstance(spec, dict):
        if isinstance(spec.get('properties'), dict):
            reqs = spec.get('required') or []
            for name, sub in spec['properties'].items():
                if isinstance(sub, dict):
                    add(name, sub.get('type', 'string'), name in reqs if isinstance(reqs, list) else True, sub.get('description', ''))
                else:
                    add(name, 'string', True, str(sub))
            return fields
        if isinstance(spec.get('fields'), (list, dict)):
            return parse_contract_spec(spec['fields'])
        reserved = {'type', 'required', 'properties', 'title', 'description', 'additionalProperties', '$schema'}
        for name, sub in spec.items():
            if name in reserved:
                continue
            if isinstance(sub, str):
                add(name, 'string', True, sub)
            elif isinstance(sub, dict):
                add(name, sub.get('type', 'string'), sub.get('required', True), sub.get('description', sub.get('desc', '')))
            elif isinstance(sub, list):
                add(name, 'array', True, '')
            else:
                add(name, 'string', True, '')
        return fields
    return fields


def contract_fields(case):
    spec = _search(case, CONTRACT_KEYS) if isinstance(case, dict) else None
    return parse_contract_spec(spec)


def extract_outline_items(outline_raw):
    raw_items = []
    if isinstance(outline_raw, list):
        raw_items = outline_raw
    elif isinstance(outline_raw, dict):
        for key in ('items', 'points', 'entries', 'outline', 'claims', 'sections'):
            if isinstance(outline_raw.get(key), list):
                raw_items = outline_raw[key]
                break
        else:
            if all(not isinstance(v, (dict, list)) for v in outline_raw.values()):
                raw_items = [{'id': k, 'text': v} for k, v in outline_raw.items()]
            else:
                for k, v in outline_raw.items():
                    if isinstance(v, str):
                        raw_items.append({'id': k, 'text': v})
                    elif isinstance(v, dict):
                        row = dict(v)
                        row.setdefault('id', k)
                        raw_items.append(row)
    elif isinstance(outline_raw, str):
        for line in norm(outline_raw).split('\n'):
            line = re.sub(r'^\s*(?:[-*]|\d+[.)、])\s*', '', line).strip()
            if line:
                raw_items.append({'text': line})
    items = []
    used = set()
    for idx, raw in enumerate(raw_items, 1):
        if isinstance(raw, str):
            row = {'text': raw, 'meta': {}}
        elif isinstance(raw, dict):
            text = ''
            for k in TEXT_KEYS:
                if isinstance(raw.get(k), str) and raw[k].strip():
                    text = raw[k]
                    break
            if not text:
                text = ' '.join(v for v in raw.values() if isinstance(v, str) and v.strip())
            meta = {str(k): v for k, v in raw.items() if k not in TEXT_KEYS}
            row = {'text': text, 'meta': meta}
        else:
            continue
        row['text'] = norm(row['text']).strip()
        if not row['text']:
            continue
        want = ''
        for k in ID_KEYS:
            v = row['meta'].get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                want = str(v).strip()
                break
        if not want or want in used or not re.fullmatch(r'[A-Za-z0-9_-]{1,16}', want):
            want = 'O%02d' % idx
        base = want
        n = 1
        while want in used:
            n += 1
            want = '%s_%d' % (base, n)
        used.add(want)
        row['id'] = want
        items.append(row)
    return items


def extract_requirements_text(case):
    chunks = []
    if isinstance(case, dict):
        for k, v in case.items():
            kl = str(k).lower()
            hit = k in REQ_KEYS or any(t in kl for t in ('style', 'require', 'constraint', 'scope', 'format', 'audience', 'tone', 'genre', '文体', '要求', '范围'))
            if hit and k not in CONTRACT_KEYS and k not in OUTLINE_KEYS:
                if isinstance(v, str):
                    chunks.append(v)
                else:
                    chunks.extend(flatten_strings(v))
    return '\n'.join(norm(c) for c in chunks if isinstance(c, str) and c.strip())


def _explicit_language(case):
    queue = [case]
    while queue:
        cur = queue.pop(0)
        if isinstance(cur, dict):
            for k, v in cur.items():
                if str(k).lower() in ('language', 'lang', '语言') and isinstance(v, str):
                    s = v.strip().lower()
                    if s in ('zh', 'zh-cn', 'zh_cn', 'chinese', '中文', '汉语'):
                        return 'zh'
                    if s in ('en', 'en-us', 'en_us', 'english', '英文', '英语'):
                        return 'en'
                if isinstance(v, (dict, list)):
                    queue.append(v)
        elif isinstance(cur, list):
            queue.extend(v for v in cur if isinstance(v, (dict, list)))
    return ''


WORD_RANGE_PATTERNS = [
    ('range', re.compile(r'(\d{2,5})\s*(?:-|–|—|~|～|到|至|to)\s*(\d{2,5})\s*(?:words?|词|字|characters?|字符)', re.I)),
    ('between', re.compile(r'between\s+(\d{2,5})\s+and\s+(\d{2,5})\s*(?:words?|词|字|characters?)?', re.I)),
    ('about', re.compile(r'(?:about|around|approximately|roughly|约|大约|左右|~)\s*(\d{2,5})\s*(?:words?|词|字|characters?)', re.I)),
    ('at_least', re.compile(r'(?:at least|no fewer than|no less than|不少于|至少|不低于)\s*(\d{2,5})', re.I)),
    ('at_most', re.compile(r'(?:at most|no more than|不超过|不多于|最多|≤|<=)\s*(\d{2,5})', re.I)),
    ('exact', re.compile(r'(\d{2,5})\s*(?:words?|词|字|characters?)', re.I)),
]


def parse_word_range(text):
    t = norm(text)
    for kind, rx in WORD_RANGE_PATTERNS:
        m = rx.search(t)
        if not m:
            continue
        if kind in ('range', 'between'):
            lo, hi = sorted([int(m.group(1)), int(m.group(2))])
            return {'lo': lo, 'hi': hi, 'raw': m.group(0), 'kind': 'range'}
        n = int(m.group(1))
        if kind == 'about':
            return {'lo': int(n * 0.8), 'hi': int(n * 1.2), 'raw': m.group(0), 'kind': 'about'}
        if kind == 'at_least':
            return {'lo': n, 'hi': None, 'raw': m.group(0), 'kind': 'at_least'}
        if kind == 'at_most':
            return {'lo': None, 'hi': n, 'raw': m.group(0), 'kind': 'at_most'}
        return {'lo': int(n * 0.9), 'hi': int(n * 1.1), 'raw': m.group(0), 'kind': 'exact'}
    return {'lo': None, 'hi': None, 'raw': '', 'kind': 'unknown'}


def detect_language(req_text, sample_text=''):
    r = norm(req_text).lower()
    zh_hint = bool(re.search(r'中文|汉语|简体|chinese|\bzh(?:-cn)?\b', r))
    en_hint = bool(re.search(r'英文|英语|\benglish\b|\ben(?:-us)?\b', r))
    if zh_hint and not en_hint:
        return 'zh'
    if en_hint and not zh_hint:
        return 'en'
    cjk = len(CJK_RE.findall(sample_text or req_text))
    latin = len(re.findall(r'[A-Za-z]', sample_text or req_text))
    return 'zh' if cjk > 0 and cjk * 3 >= latin else ('en' if latin else 'zh')


def count_units(text):
    t = norm(text)
    cjk = len(CJK_RE.findall(t))
    rest = CJK_RE.sub(' ', t)
    tokens = re.findall(r'[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*', rest)
    return cjk + len(tokens)


def material_text(case, input_dir=None):
    chunks = flatten_strings(case, skip_keys=CONTRACT_KEYS)
    files = []
    if input_dir:
        root = Path(input_dir)
        if root.is_dir():
            for p in sorted(root.rglob('*')):
                if not p.is_file():
                    continue
                low = p.name.lower()
                if low in ('task.md', 'case.json') or p.suffix.lower() not in ('.md', '.txt', '.csv', '.tsv', '.json'):
                    continue
                if 'require' in low or 'instruction' in low or 'task' in low:
                    continue
                try:
                    raw = p.read_bytes()[:200000]
                    txt = raw.decode('utf-8-sig')
                except (OSError, UnicodeDecodeError):
                    continue
                chunks.append(txt)
                files.append(p.name)
    return '\n'.join(norm(c) for c in chunks if isinstance(c, str) and c.strip()), files


def auto_contract_value(name, info):
    key = str(name).strip().lower().replace('-', '_').replace(' ', '_')
    if re.search(r'case_?id', key):
        return info.get('case_id')
    if re.search(r'human|review', key):
        return info.get('needs_human_review')
    if re.search(r'status|state', key):
        return info.get('status')
    if re.search(r'uncertain|open_question|limitation|risk|note', key):
        return info.get('uncertainty')
    if re.search(r'word_?count|num_?words|length|char_?count|字数', key):
        return info.get('word_count')
    if re.search(r'lang', key):
        return info.get('language')
    if re.search(r'title|heading', key):
        return info.get('title') or None
    if re.search(r'discussion|正文|讨论|text|body|content|manuscript|draft|answer|output|response|full_?text', key):
        return info.get('discussion')
    return None


def default_for_type(typ):
    typ = (typ or 'string').lower()
    if typ in ('array', 'list'):
        return []
    if typ in ('object', 'dict'):
        return {}
    if typ in ('boolean', 'bool'):
        return False
    if typ in ('integer', 'int', 'number', 'float'):
        return None
    return None


def build_result(fields, info, contract_values=None):
    contract_values = dict(contract_values or {})
    uncertainty = list(info.get('uncertainty') or [])
    values = {}
    fill = []
    for f in fields:
        name = f['field']
        if name in contract_values:
            values[name] = contract_values[name]
            fill.append({'field': name, 'source': 'contract_values'})
            continue
        if name == 'case_id' and info.get('case_id'):
            values[name] = info['case_id']
            fill.append({'field': name, 'source': 'case_id'})
            continue
        val = auto_contract_value(name, info)
        if val is not None or name == 'discussion':
            values[name] = val
            fill.append({'field': name, 'source': 'auto'})
            continue
        values[name] = default_for_type(f.get('type'))
        fill.append({'field': name, 'source': 'missing'})
        msg = 'contract field not mapped: %s' % name
        if msg not in uncertainty:
            uncertainty.append(msg)
    if not fields:
        values['discussion'] = info.get('discussion')
        values['status'] = info.get('status')
        fill.append({'field': 'discussion', 'source': 'default_contract'})
        fill.append({'field': 'status', 'source': 'default_contract'})
    result = {}
    result['case_id'] = info.get('case_id') or values.pop('case_id', '')
    for k, v in values.items():
        if k != 'case_id':
            result[k] = v
    if 'status' not in result:
        result['status'] = info.get('status')
        fill.append({'field': 'status', 'source': 'meta'})
    if 'uncertainty' not in result:
        result['uncertainty'] = uncertainty
        fill.append({'field': 'uncertainty', 'source': 'meta'})
    elif not isinstance(result['uncertainty'], list):
        result['uncertainty'] = uncertainty if result['uncertainty'] in (None, '') else result['uncertainty']
    if 'needs_human_review' not in result:
        result['needs_human_review'] = bool(info.get('needs_human_review'))
        fill.append({'field': 'needs_human_review', 'source': 'meta'})
    return result, {'fill': fill, 'uncertainty': uncertainty}


def load_case(case_path, input_dir=None):
    case = read_json(case_path)
    if not isinstance(case, dict):
        raise ValueError('case JSON must be an object at top level, got %s' % type(case).__name__)
    case_id = find_case_id(case)
    fields = contract_fields(case)
    req_text = extract_requirements_text(case)
    outline_raw = _search(case, OUTLINE_KEYS)
    records_raw = _search(case, RECORD_KEYS)
    outline_items = extract_outline_items(outline_raw)
    records_text = '\n'.join(norm(s) for s in flatten_strings(records_raw) if isinstance(s, str)) if records_raw is not None else ''
    if not records_text.strip():
        rest = {k: v for k, v in case.items() if k not in CONTRACT_KEYS and k not in OUTLINE_KEYS and k not in REQ_KEYS}
        records_text = '\n'.join(norm(s) for s in flatten_strings(rest) if isinstance(s, str))
    lang = _explicit_language(case) or detect_language(req_text, '\n'.join(i['text'] for i in outline_items) + '\n' + records_text[:3000])
    wrange = parse_word_range(req_text)
    mat_text, mat_files = material_text(case, input_dir)
    return {'case': case, 'case_id': case_id, 'fields': fields, 'requirements_text': req_text,
            'outline_items': outline_items, 'records_raw': records_raw, 'records_text': records_text,
            'language': lang, 'word_range': wrange, 'materials_text': mat_text,
            'material_files': mat_files, 'title': str(case.get('title') or case.get('name') or '')}
