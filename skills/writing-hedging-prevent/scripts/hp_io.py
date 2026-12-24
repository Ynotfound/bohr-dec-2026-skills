'''IO, case loading and output-contract helpers for writing-hedging-prevent (stdlib only).'''
import json
import re
import unicodedata
from pathlib import Path

CJK_RE = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')
CONTRACT_KEYS = ('output_contract', 'outputContract', 'output_requirements')
OUTLINE_KEYS = ('outline', 'discussion_outline', 'outline_items', '讨论提纲', '提纲')
RECORD_KEYS = ('research_records', 'records', 'research_notes', 'materials', 'evidence', 'study_records', '研究记录')
REQ_KEYS = ('style_requirements', 'style', 'requirements', 'scope', 'writing_requirements', 'constraints', 'format', '文体要求', '写作要求', '范围要求', 'style_and_scope', 'writing_brief', 'brief', 'description', 'notes', 'note', '说明', '任务说明')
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
        s = spec.strip()
        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.\-]{0,40}', s):
            add(s)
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
                if key == 'sections' and any(isinstance(x, dict) and isinstance(x.get('items') or x.get('points') or x.get('entries'), list) for x in raw_items):
                    flat = []
                    for sec in raw_items:
                        sub = None
                        if isinstance(sec, dict):
                            sub = sec.get('items') or sec.get('points') or sec.get('entries')
                        if isinstance(sub, list):
                            for x in sub:
                                if isinstance(x, dict):
                                    row = dict(x)
                                    row.setdefault('section', sec.get('title') or sec.get('name') or '')
                                    flat.append(row)
                                else:
                                    flat.append(x)
                        else:
                            flat.append(sec)
                    raw_items = flat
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
                    elif isinstance(v, list):
                        for x in v:
                            if isinstance(x, str):
                                raw_items.append({'text': x, 'section': k})
                            elif isinstance(x, dict):
                                row = dict(x)
                                row.setdefault('section', k)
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
            hit = k in REQ_KEYS or any(t in kl for t in ('style', 'require', 'constraint', 'scope', 'format', 'audience', 'tone', 'genre', 'brief', 'description', 'note', '文体', '要求', '范围', '说明'))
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


WORD_UNIT = r'(?:个)?(?:words?|词|字|汉字|中文字|characters?|字符)'
WORD_RANGE_PATTERNS = [
    ('range', re.compile(r'(\d{2,5})\s*(?:-|–|—|~|～|到|至|to)\s*(\d{2,5})\s*' + WORD_UNIT, re.I)),
    ('zh_range', re.compile(r'字数[^\d]{0,6}(\d{2,5})\s*(?:-|–|—|~|～|到|至|to)\s*(\d{2,5})')),
    ('between', re.compile(r'between\s+(\d{2,5})\s+and\s+(\d{2,5})\s*' + WORD_UNIT + '?', re.I)),
    ('about', re.compile(r'(?:about|around|approximately|roughly|约|大约|左右|~)\s*(\d{2,5})\s*' + WORD_UNIT, re.I)),
    ('about_after', re.compile(r'(\d{2,5})\s*' + WORD_UNIT + r'\s*(?:左右|上下)')),
    ('at_least', re.compile(r'(?:at least|no fewer than|no less than|不少于|至少|不低于)\s*(\d{2,5})\s*' + WORD_UNIT, re.I)),
    ('at_least_after', re.compile(r'(\d{2,5})\s*' + WORD_UNIT + r'\s*(?:以上|起|及以上)')),
    ('at_most', re.compile(r'(?:at most|no more than|不超过|不多于|最多|≤|<=)\s*(\d{2,5})\s*' + WORD_UNIT, re.I)),
    ('at_most_after', re.compile(r'(\d{2,5})\s*' + WORD_UNIT + r'\s*(?:以下|以内|及以下)')),
    ('zh_label', re.compile(r'字数[^\d]{0,6}约?\s*(\d{2,5})')),
    ('exact', re.compile(r'(\d{2,5})\s*' + WORD_UNIT, re.I)),
]


def parse_word_range(text):
    t = norm(text)
    for kind, rx in WORD_RANGE_PATTERNS:
        if kind not in ('range', 'between', 'zh_range'):
            continue
        m = rx.search(t)
        if not m:
            continue
        lo, hi = sorted([int(m.group(1)), int(m.group(2))])
        return {'lo': lo, 'hi': hi, 'raw': m.group(0), 'kind': 'range'}
    lo = None
    hi = None
    raws = []
    for kind, rx in WORD_RANGE_PATTERNS:
        if kind not in ('at_least', 'at_least_after', 'at_most', 'at_most_after'):
            continue
        m = rx.search(t)
        if not m:
            continue
        n = int(m.group(1))
        if kind.startswith('at_least') and lo is None:
            lo = n
            raws.append(m.group(0))
        elif kind.startswith('at_most') and hi is None:
            hi = n
            raws.append(m.group(0))
    if lo is not None or hi is not None:
        return {'lo': lo, 'hi': hi, 'raw': ' / '.join(raws), 'kind': 'bounds'}
    for kind, rx in WORD_RANGE_PATTERNS:
        if kind not in ('about', 'about_after', 'zh_label', 'exact'):
            continue
        m = rx.search(t)
        if not m:
            continue
        n = int(m.group(1))
        if kind in ('about', 'about_after'):
            return {'lo': int(n * 0.8), 'hi': int(n * 1.2), 'raw': m.group(0), 'kind': 'about'}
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


def scan_material_dir(input_dir):
    chunks = []
    files = []
    root = Path(input_dir)
    if not root.is_dir():
        return '', []
    for p in sorted(root.rglob('*')):
        if not p.is_file():
            continue
        low = p.name.lower()
        if low in SKIP_MATERIAL_NAMES or p.suffix.lower() not in ('.md', '.txt', '.csv', '.tsv', '.json'):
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


def material_text(case, input_dir=None):
    chunks = flatten_strings(case, skip_keys=CONTRACT_KEYS)
    files = []
    if input_dir:
        txt, fl = scan_material_dir(input_dir)
        if txt.strip():
            chunks.append(txt)
        files.extend(fl)
    return '\n'.join(norm(c) for c in chunks if isinstance(c, str) and c.strip()), files


def auto_contract_value(name, info):
    key = str(name).strip().lower().replace('-', '_').replace(' ', '_')
    if re.search(r'case_?id', key):
        return info.get('case_id')
    if re.search(r'status|state', key) and not re.search(r'review_status|human', key):
        return info.get('status')
    if re.search(r'human|review', key):
        return info.get('needs_human_review')
    if re.search(r'uncertain|open_question|limitation|risk|note', key):
        return info.get('uncertainty')
    if re.search(r'word_?count|num_?words|length|char_?count|字数', key):
        return info.get('word_count')
    if re.search(r'lang', key):
        return info.get('language')
    if re.search(r'title|heading', key):
        return info.get('title') or None
    if re.search(r'evidence|provenance|checks?', key):
        return info.get('evidence')
    if key == 'result':
        if info.get('result') is not None:
            return info.get('result')
        return info.get('discussion')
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
        if f.get('children'):
            sub = {}
            mapped = 0
            for child in f['children']:
                ck = '%s.%s' % (name, child)
                if ck in contract_values:
                    sub[child] = contract_values[ck]
                    mapped += 1
                    continue
                cv = auto_contract_value(child, info)
                if cv is not None:
                    sub[child] = cv
                    mapped += 1
                else:
                    sub[child] = default_for_type('string')
            values[name] = sub
            fill.append({'field': name, 'source': 'auto_nested' if mapped else 'missing_nested'})
            if not mapped:
                msg = 'contract field not mapped: %s' % name
                if msg not in uncertainty:
                    uncertainty.append(msg)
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
    if 'uncertainty' not in result and 'uncertainties' not in result:
        result['uncertainty'] = uncertainty
        fill.append({'field': 'uncertainty', 'source': 'meta'})
    elif 'uncertainty' in result and not isinstance(result['uncertainty'], list):
        result['uncertainty'] = uncertainty if result['uncertainty'] in (None, '') else result['uncertainty']
    if 'needs_human_review' not in result:
        result['needs_human_review'] = bool(info.get('needs_human_review'))
        fill.append({'field': 'needs_human_review', 'source': 'meta'})
    return result, {'fill': fill, 'uncertainty': uncertainty}


CASE_NAMES = ('case.json', 'input.json', 'case_input.json', 'task_input.json')
SKIP_MATERIAL_NAMES = ('task.md', 'case.json', 'input.json', 'output-requirements.md',
                       'output_requirements.md', 'readme.md', 'submission.md', 'skill.md')


def resolve_case_path(path):
    p = Path(path)
    if p.is_file():
        return p
    if p.is_dir():
        for nm in CASE_NAMES:
            c = p / nm
            if c.is_file():
                return c
        patterns = ('cases/*/input.json', 'cases/*/case.json', 'environment/cases/*/input.json',
                    'environment/cases/*/case.json')
        cands = []
        for pat in patterns:
            cands.extend(c for c in p.glob(pat) if c.is_file())
        cands = sorted(set(cands))
        if len(cands) == 1:
            return cands[0]
        if len(cands) > 1:
            raise ValueError('multiple case files found: %s' % ', '.join(c.relative_to(p).as_posix() for c in cands))
        deep = []
        skip_dirs = ('common', 'output', 'outputs', 'work', 'materials', 'node_modules', '__pycache__', '.git', 'skills')
        for c in sorted(p.glob('**/*.json')):
            try:
                rel = c.relative_to(p).parts
            except ValueError:
                continue
            if len(rel) > 5 or not c.is_file():
                continue
            if c.name.lower() in SKIP_MATERIAL_NAMES or any(part.lower() in skip_dirs for part in rel[:-1]):
                continue
            deep.append(c)
        if len(deep) == 1:
            return deep[0]
        if len(deep) > 1:
            named = [c for c in deep if c.name.lower() in CASE_NAMES]
            if len(named) == 1:
                return named[0]
            raise ValueError('multiple case files found: %s' % ', '.join(c.relative_to(p).as_posix() for c in (named or deep)[:8]))
        raise ValueError('no case json found in directory: %s' % p.name)
    raise ValueError('cannot read %s: no such file or directory' % p.name)


def _read_ref_value(value, base_dir):
    if not isinstance(value, str):
        return value
    s = value.strip()
    if not s or '\n' in s or len(s) > 260:
        return value
    if not re.fullmatch(r'[\w./ -]+\.(?:json|md|txt|csv|tsv)', s, re.I):
        return value
    base = Path(base_dir)
    for root in (base, base / 'materials'):
        c = root / s
        if c.is_file():
            try:
                raw = c.read_text(encoding='utf-8-sig')
                return json.loads(raw) if c.suffix.lower() == '.json' else norm(raw)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                return value
    return value


def find_requirements_doc(case_dir):
    d = Path(case_dir)
    for _ in range(4):
        for rel in ('common/output-requirements.md', 'output-requirements.md', 'output_requirements.md',
                    'environment/common/output-requirements.md'):
            c = d / rel
            if c.is_file():
                return c
        if d.parent == d:
            break
        d = d.parent
    return None


CONTRACT_TOKEN_BLOCK = {'json', 'true', 'false', 'null', 'string', 'number', 'integer', 'boolean', 'object',
                        'array', 'required', 'optional', 'description', 'type', 'properties', 'schema',
                        'example', 'note', 'notes', 'field', 'fields', 'key', 'name', 'value', 'label', 'desc',
                        'case.json', 'input.json', 'result.json', 'discussion.md',
                        'task.md', 'readme', 'markdown', 'python3', 'python', 'utf8', 'skill', 'skills',
                        'output', 'app', 'work', 'utf-8', 'jsonc',
                        'md', 'txt', 'jsonl', 'py', 'sh', 'yaml', 'yml', 'toml', 'csv', 'tsv', 'html',
                        'css', 'svg', 'log', 'xml', 'rst', 'pdf', 'docx', 'pptx', 'png', 'jpg', 'jpeg', 'zip'}


def _ident_ok(tok):
    tok = str(tok or '').strip()
    return bool(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{1,30}', tok)) and tok.lower() not in CONTRACT_TOKEN_BLOCK


def _dotted_ok(tok):
    tok = str(tok or '').strip()
    if '.' in tok:
        parts = [p for p in tok.split('.') if p]
        return len(parts) == 2 and all(_ident_ok(p) for p in parts)
    return _ident_ok(tok)


def _fields_from_json_sample(obj):
    out = []
    for k, v in obj.items():
        if not _ident_ok(k):
            continue
        if isinstance(v, dict):
            kids = [str(c) for c in v.keys() if _ident_ok(c)]
            out.append({'field': str(k), 'type': 'object', 'children': kids})
        elif isinstance(v, list):
            out.append({'field': str(k), 'type': 'array'})
        elif isinstance(v, bool):
            out.append({'field': str(k), 'type': 'boolean'})
        elif isinstance(v, (int, float)):
            out.append({'field': str(k), 'type': 'number'})
        else:
            out.append({'field': str(k), 'type': 'string'})
    return out


def contract_from_text(text):
    t = norm(text or '')
    fields = []
    seen = set()

    def add(name, typ='string', children=None):
        name = str(name).strip()
        if '.' in name:
            parts = [p.strip() for p in name.split('.') if p.strip()]
            if len(parts) == 2 and all(_ident_ok(p) for p in parts):
                parent, child = parts
                for f in fields:
                    if f['field'] == parent:
                        if f.get('type') == 'object':
                            kids = f.setdefault('children', [])
                            if child not in kids and len(kids) < 8:
                                kids.append(child)
                        return
                seen.add(parent)
                fields.append({'field': parent, 'type': 'object', 'required': True, 'desc': '', 'children': [child]})
            return
        if not _ident_ok(name) or name in seen:
            return
        seen.add(name)
        f = {'field': name, 'type': typ or 'string', 'required': True, 'desc': ''}
        kids = [str(c) for c in (children or []) if _ident_ok(c) and str(c) != name]
        if kids:
            f['children'] = kids[:8]
        fields.append(f)

    for m in re.finditer(r'```[a-zA-Z]*[ \t]*\n?[ \t]*(\{.*?\})[ \t]*\n?```', t, re.S):
        try:
            obj = json.loads(m.group(1))
        except (ValueError, TypeError):
            continue
        if not isinstance(obj, dict):
            continue
        if isinstance(obj.get('properties'), dict):
            for f in parse_contract_spec(obj):
                add(f['field'], f['type'])
        else:
            for f in _fields_from_json_sample(obj):
                add(f['field'], f['type'], f.get('children'))
    if not fields:
        for line in t.split('\n'):
            s = line.strip()
            mt = re.match(r'^\|\s*`?([A-Za-z_][A-Za-z0-9_.]{1,40})`?\s*\|\s*([^|]*)\|?', s)
            if mt and _dotted_ok(mt.group(1)):
                name = mt.group(1)
                typ = 'string'
                if re.search(r'object|dict|对象|嵌套', s, re.I):
                    typ = 'object'
                elif re.search(r'array|list|数组|列表', s, re.I):
                    typ = 'array'
                kids = [k for k in re.findall(r'`([A-Za-z_][A-Za-z0-9_]{1,30})`', s) if _ident_ok(k) and k != name]
                if kids:
                    typ = 'object'
                add(name, typ, kids or None)
                continue
            mb = re.match(r'^[-*+]\s*`?([A-Za-z_][A-Za-z0-9_.]{1,40})`?\s*[:：]', s)
            if mb and _dotted_ok(mb.group(1)):
                kids = [k for k in re.findall(r'`([A-Za-z_][A-Za-z0-9_]{1,30})`', s) if _ident_ok(k) and k != mb.group(1)]
                add(mb.group(1), 'object' if kids else 'string', kids or None)
    if not fields:
        for line in t.split('\n'):
            if re.search(r'字段|field|必须包含|须包含|包含以下|应包含|result\.json', line, re.I):
                for k in re.findall(r'`([A-Za-z_][A-Za-z0-9_.]{1,40})`', line):
                    if _dotted_ok(k):
                        add(k, 'string')
    return fields[:12]


def detect_status_vocab(text):
    t = norm(text or '')
    if re.search(r'部分完成', t) and re.search(r'成功|失败|无法判断', t) and re.search(r'status|状态', t, re.I):
        return 'zh'
    return 'en'


def load_case(case_path, input_dir=None):
    resolved = resolve_case_path(case_path)
    base_dir = resolved.parent
    raw_case = read_json(resolved)
    if not isinstance(raw_case, dict):
        raise ValueError('case JSON must be an object at top level, got %s' % type(raw_case).__name__)
    case = dict(raw_case)
    for k, v in list(case.items()):
        if isinstance(v, str) and k not in ('case_id', 'caseId', 'id', 'title', 'name', 'language', 'lang'):
            resolved_v = _read_ref_value(v, base_dir)
            if resolved_v is not v:
                case[k] = resolved_v
    case_id = find_case_id(case)
    fields = contract_fields(case)
    contract_source = 'case' if fields else 'none'
    req_text = extract_requirements_text(case)
    doc_text = ''
    doc = find_requirements_doc(base_dir)
    if doc is not None:
        try:
            doc_text = norm(doc.read_text(encoding='utf-8-sig'))
        except (OSError, UnicodeDecodeError):
            doc_text = ''
        if doc_text.strip():
            req_text = (req_text + '\n' + doc_text).strip()
    if not fields and doc_text.strip():
        fields = contract_from_text(doc_text)
        if fields:
            contract_source = 'requirements_doc'
    vocab = detect_status_vocab(doc_text) if doc_text else 'en'
    outline_raw = _search(case, OUTLINE_KEYS)
    records_raw = _search(case, RECORD_KEYS)
    outline_items = extract_outline_items(outline_raw)
    records_text = '\n'.join(norm(s) for s in flatten_strings(records_raw) if isinstance(s, str)) if records_raw is not None else ''
    if not records_text.strip():
        rest = {k: v for k, v in case.items() if k not in CONTRACT_KEYS and k not in OUTLINE_KEYS and k not in REQ_KEYS}
        records_text = '\n'.join(norm(s) for s in flatten_strings(rest) if isinstance(s, str))
    lang = _explicit_language(case) or detect_language(req_text, '\n'.join(i['text'] for i in outline_items) + '\n' + records_text[:3000])
    wrange = parse_word_range(req_text)
    if input_dir is not None:
        mat_text, mat_files = material_text(case, input_dir)
    else:
        mat_text, mat_files = material_text(case, None)
        dirs = []
        for cand in (base_dir / 'materials', base_dir.parent / 'materials', base_dir.parent.parent / 'materials'):
            try:
                if cand.is_dir() and all(cand.resolve() != d.resolve() for d in dirs):
                    dirs.append(cand)
            except OSError:
                continue
        for d in dirs:
            txt, fl = scan_material_dir(d)
            if txt.strip():
                mat_text = (mat_text + '\n' + txt).strip()
            mat_files.extend(fl)
        mat_files = list(dict.fromkeys(mat_files))
    return {'case': case, 'case_id': case_id, 'fields': fields, 'requirements_text': req_text,
            'outline_items': outline_items, 'records_raw': records_raw, 'records_text': records_text,
            'language': lang, 'word_range': wrange, 'materials_text': mat_text,
            'material_files': mat_files, 'contract_source': contract_source, 'status_vocab': vocab,
            'title': str(case.get('title') or case.get('name') or '')}
