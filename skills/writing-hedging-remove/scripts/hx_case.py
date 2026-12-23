# Case loading and material parsing for writing-hedging-remove.
# Standard library only; offline; deterministic; readable diagnostics on bad input.
import json
import re
from pathlib import Path
import hx_lexicon as LX
import hx_text as TX


class CaseError(ValueError):
    pass


DRAFT_KEYS = ('draft', 'manuscript', 'original_text', 'original_draft', 'draft_text', 'text', 'document', 'paper', 'discussion', 'discussion_text', 'source_text')
RECORD_KEYS = ('records', 'research_notes', 'research_record', 'study_record', 'notes', 'evidence_records', 'facts', 'findings', 'experiment_log', 'log', 'study_notes')
EDITORIAL_KEYS = ('editorial_requirements', 'editorial', 'requirements', 'instructions', 'edit_instructions', 'editor_rules', 'editor_note', 'task', 'request', 'brief')
CONTRACT_KEYS = ('output_contract', 'contract', 'result_schema', 'output_schema')


def read_json(path):
    try:
        raw = Path(path).read_text('utf8')
    except OSError as exc:
        raise CaseError('cannot read file: ' + str(path) + ' (' + type(exc).__name__ + ')')
    except UnicodeDecodeError:
        raise CaseError('file is not valid UTF-8: ' + str(path))
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CaseError('invalid JSON in ' + Path(path).name + ' at line ' + str(exc.lineno) + ' column ' + str(exc.colno))


def extract_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for k in ('text', 'content', 'body', 'markdown', 'value', 'original', 'draft', 'manuscript'):
            if k in value and value[k]:
                t = extract_text(value[k])
                if t and t.strip():
                    return t
        parts = []
        for k in sorted(value, key=str):
            t = extract_text(value[k])
            if t:
                parts.append(t)
        return '\n'.join(parts)
    if isinstance(value, list):
        parts = []
        for item in value:
            t = extract_text(item)
            if t:
                parts.append(t)
        return '\n'.join(parts)
    return ''


def _looks_like_path(s):
    return isinstance(s, str) and len(s) < 260 and s.lower().endswith(('.md', '.txt', '.json')) and '\n' not in s


def _find_first(data, keys):
    for k in keys:
        if k in data and data[k] not in (None, '', [], {}):
            return k, data[k]
    low = {str(k).lower(): k for k in data}
    for k in keys:
        if k in low and data[low[k]] not in (None, '', [], {}):
            return low[k], data[low[k]]
    return None, None


def _scan_material_files(base, exclude=None, include_base=False):
    found = {'draft': [], 'records': [], 'editorial': []}
    dirs = []
    for name in ('materials', 'case_materials', 'input_materials'):
        d = base / name
        if d.is_dir():
            dirs.append((d, True))
    if not dirs and include_base:
        dirs = [(base, False)]
    ex = None
    if exclude is not None:
        try:
            ex = Path(exclude).resolve()
        except OSError:
            ex = None
    for d, allow_json in dirs:
        for fp in sorted(d.iterdir()):
            if not fp.is_file() or fp.suffix.lower() not in ('.md', '.txt', '.json'):
                continue
            if not allow_json and fp.suffix.lower() == '.json':
                continue
            try:
                if ex is not None and fp.resolve() == ex:
                    continue
            except OSError:
                pass
            if fp.name.lower() in ('case.json', 'task.json', 'input.json'):
                continue
            low = fp.name.lower()
            try:
                text = fp.read_text('utf8')
            except (OSError, UnicodeDecodeError):
                continue
            item = {'name': fp.name, 'text': text}
            if any(w in low for w in ('draft', 'manuscript', 'paper', 'discussion', 'original')):
                found['draft'].append(item)
            elif any(w in low for w in ('editor', 'instruction', 'requirement', 'brief', 'rule')):
                found['editorial'].append(item)
            else:
                found['records'].append(item)
    return found


def parse_contract(data):
    required = []
    template = {}
    raw = None
    for k in CONTRACT_KEYS:
        if isinstance(data.get(k), (dict, list)):
            raw = data[k]
            break
    if isinstance(raw, dict):
        for k in ('required_fields', 'fields', 'keys', 'output_fields'):
            v = raw.get(k)
            if isinstance(v, list):
                required.extend(str(x) for x in v)
            elif isinstance(v, dict):
                required.extend(str(x) for x in v.keys())
        for k in ('template', 'example', 'defaults'):
            if isinstance(raw.get(k), dict):
                template.update(raw[k])
    elif isinstance(raw, list):
        required.extend(str(x) for x in raw)
    if isinstance(data.get('required_fields'), list):
        required.extend(str(x) for x in data['required_fields'])
    seen = []
    for r in required:
        if r not in seen:
            seen.append(r)
    return {'required_fields': seen, 'template': template}


def load_case(path):
    p = Path(path)
    if not p.exists():
        raise CaseError('input path not found: ' + str(p))
    base = p if p.is_dir() else p.parent
    if p.is_dir():
        data = {}
        for name in ('case.json', 'task.json', 'input.json'):
            cand = p / name
            if cand.is_file():
                data = read_json(cand)
                break
    else:
        data = read_json(p)
    if not isinstance(data, dict):
        raise CaseError('case JSON must be an object at the top level')
    if isinstance(data.get('cases'), list) and len(data['cases']) == 1 and isinstance(data['cases'][0], dict) and 'draft' not in data:
        data = data['cases'][0]
    if isinstance(data.get('materials'), dict):
        merged = dict(data)
        for mk, mv in data['materials'].items():
            merged.setdefault(mk, mv)
        data = merged
    case_id = None
    for k in ('case_id', 'caseId', 'id', 'challenge_case_id'):
        if data.get(k):
            case_id = str(data[k])
            break
    if not case_id:
        case_id = 'unknown-case'
    notes = []
    draft = ''
    _, dv = _find_first(data, DRAFT_KEYS)
    if dv is not None:
        draft = extract_text(dv)
    scanned = _scan_material_files(base, exclude=(p if p.is_file() else None))
    if not any(scanned.values()):
        scanned = _scan_material_files(base, exclude=(p if p.is_file() else None), include_base=True)
    if not draft.strip():
        for k in ('draft_path', 'draft_file', 'manuscript_path', 'manuscript_file', 'original_file'):
            v = data.get(k)
            if _looks_like_path(v):
                fp = base / v
                if fp.is_file():
                    draft = fp.read_text('utf8')
                    break
    if not draft.strip() and scanned['draft']:
        draft = '\n\n'.join(x['text'] for x in scanned['draft'])
    if not draft.strip():
        raise CaseError('draft not found: provide a draft/manuscript field or a draft file under materials/')
    _, rv = _find_first(data, RECORD_KEYS)
    records_raw = []
    if rv is not None:
        records_raw.append(rv)
    for item in scanned['records']:
        records_raw.append(item['text'])
    _, ev = _find_first(data, EDITORIAL_KEYS)
    editorial_raw = []
    if ev is not None:
        editorial_raw.append(ev)
    for item in scanned['editorial']:
        editorial_raw.append(item['text'])
    contract = parse_contract(data)
    case = {
        'case_id': case_id,
        'draft': draft,
        'records': records_raw,
        'editorial': editorial_raw,
        'contract': contract,
        'title': data.get('title') or data.get('name') or '',
        'notes': notes,
    }
    if not records_raw:
        notes.append('no research records supplied; protection relies on draft cues only')
    return case


HINT_MAP = (
    ('limit', 'limitation'), ('caveat', 'limitation'), ('weakness', 'limitation'),
    ('negative', 'negative'), ('null', 'negative'), ('non_significant', 'negative'),
    ('recommend', 'recommendation'), ('future', 'recommendation'), ('next_step', 'recommendation'),
    ('suggest', 'recommendation'),
    ('finding', 'fact'), ('result', 'fact'), ('outcome', 'fact'), ('fact', 'fact'),
    ('primary', 'fact'), ('participant', 'fact'), ('sample', 'fact'), ('data', 'fact'),
    ('design', 'limitation'), ('protocol', 'note'), ('method', 'note'),
)


def hint_tag(hint):
    h = (hint or '').lower()
    for key, tag in HINT_MAP:
        if key in h:
            return tag
    return None


def classify_record(text, hint=None):
    if any(re.search(p, text, LX.I) for p in LX.NEGATIVE):
        return 'negative'
    if any(re.search(p, text, LX.I) for p in LX.LIMITATION):
        return 'limitation'
    if any(re.search(p, text, LX.I) for p in LX.RECOMMEND):
        return 'recommendation'
    tag = hint_tag(hint)
    if tag in ('negative', 'limitation', 'recommendation'):
        return tag
    if TX.extract_numbers(text):
        return 'fact'
    return tag or 'note'


def parse_records(raw_list):
    out = []
    seq = [0]

    def add_text(text, explicit_id=None, hint=None):
        text = (text or '').strip()
        if not text:
            return
        sents = TX.split_sentences_with_offsets(text)
        parts = [s['text'] for s in sents if not s.get('heading')] or [TX.normalize_ws(text)]
        k = 0
        for part in parts:
            if not part.strip():
                continue
            seq[0] += 1
            if explicit_id and len(parts) == 1:
                rid = str(explicit_id)
            elif explicit_id:
                k += 1
                rid = str(explicit_id) + '.' + str(k)
            else:
                rid = 'R' + str(seq[0])
            out.append({'id': rid, 'text': part, 'tag': classify_record(part, hint), 'tokens': TX.content_tokens(part), 'numbers': set(TX.extract_numbers(part))})

    def walk(val, hint=None, parent_id=None):
        if val is None:
            return
        if isinstance(val, str):
            add_text(val, parent_id, hint)
        elif isinstance(val, list):
            for item in val:
                walk(item, hint, parent_id)
        elif isinstance(val, dict):
            own = val.get('id') or val.get('ref') or val.get('key')
            txt = None
            for k in ('text', 'content', 'claim', 'statement'):
                if val.get(k):
                    txt = val.get(k)
                    break
            if txt is not None:
                add_text(extract_text(txt), own or parent_id, hint)
            for k in sorted(val, key=str):
                if k in ('id', 'ref', 'key', 'text', 'content', 'claim', 'statement'):
                    continue
                walk(val[k], str(k), own or parent_id)

    for item in raw_list:
        walk(item)
    return out


LOCK_KEY_CUES = ('lock', 'verbatim', 'unchanged', 'do_not_edit', 'do_not_change', 'out_of_scope', 'unauthorized', 'protected', 'fixed', 'forbidden')
KEEP_KEY_CUES = ('must_keep', 'preserve', 'must_preserve', 'retain', 'keep_text', 'required_text')
SCOPE_KEY_CUES = ('scope', 'authorized', 'allowed_section', 'target_section', 'editable', 'sections')
QUOTE_KEY_CUES = ('quotation', 'quote')
LANG_KEY_CUES = ('language', 'locale', 'lang')
PLAIN_SECTIONS = ('methods', 'results', 'discussion', 'introduction', 'conclusion', 'conclusions', 'references', 'funding', 'limitations', 'abstract', 'background')


def _match_section_names(text):
    low = text.lower()
    hits = []
    for name in LX.SECTION_NAMES:
        if name in PLAIN_SECTIONS:
            if re.search(r'(?<![a-z])' + re.escape(name) + r'(?![a-z])', low):
                hits.append(name)
        elif name in low:
            hits.append(name)
    if 'conclusions' in hits and 'conclusion' in hits:
        hits = [h for h in hits if h != 'conclusion']
    return hits


def _norm_section(name):
    n = TX.section_key(name)
    if n.endswith(' section'):
        n = n[:-8].strip()
    if n == 'conclusion':
        n = 'conclusions'
    if n == 'acknowledgments':
        n = 'acknowledgements'
    return n


def parse_editorial(raw_list, draft, sections):
    ed = {
        'locked_sections': [], 'locked_texts': [], 'authorized_sections': [],
        'quote_lock_sections': [], 'language': None, 'notes': [], 'refs': [],
        'missing_sections': [],
    }
    sec_keys = {s['key'] for s in sections}
    ref_n = [0]

    def add_ref(text):
        ref_n[0] += 1
        ed['refs'].append({'ref': 'E' + str(ref_n[0]), 'text': TX.normalize_ws(text)})

    def add_unique(key, val):
        if val and val not in ed[key]:
            ed[key].append(val)

    def add_sec(sec, key):
        if sec in sec_keys:
            add_unique(key, sec)
        else:
            if sec not in ed['missing_sections']:
                ed['missing_sections'].append(sec)
            ed['notes'].append('section named in requirements not found in draft: ' + sec)

    def parse_text(text, owner_hint=None):
        text = (text or '').strip()
        if not text:
            return
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith('#'):
                continue
            matched = False
            for clause in [c.strip() for c in re.split(r'[;；]', line) if c.strip()]:
                quotes = TX.extract_quoted_spans(clause)
                secs = [_norm_section(x) for x in _match_section_names(clause)]
                is_quote = bool(re.search(LX.QUOTE_HINT, clause, LX.I))
                if is_quote and not quotes:
                    local = [s for s in secs if s in sec_keys]
                    if local:
                        for s in local:
                            add_unique('quote_lock_sections', s)
                    else:
                        add_unique('quote_lock_sections', '__all__')
                    matched = True
                if re.search(LX.LOCK_HINT, clause, LX.I):
                    for _, _, q in quotes:
                        add_unique('locked_texts', q)
                    if not is_quote:
                        for s in secs:
                            add_sec(s, 'locked_sections')
                    matched = True
                elif re.search(LX.KEEP_HINT, clause, LX.I):
                    for _, _, q in quotes:
                        add_unique('locked_texts', q)
                    if not quotes:
                        ed['notes'].append(TX.normalize_ws(clause))
                    matched = True
                if re.search(LX.SCOPE_HINT, clause, LX.I) and secs:
                    for s in secs:
                        add_sec(s, 'authorized_sections')
                    matched = True
                if re.search(r'keep[^.]*\benglish\b|use\s+english|write\s+in\s+english|保持英文|用英文|保持中文|用中文|不要翻译|不翻译', clause, LX.I):
                    ed['language'] = 'zh' if re.search(r'chinese|中文', clause, LX.I) else 'en'
            if matched:
                add_ref(line)
            else:
                ed['notes'].append(TX.normalize_ws(line))
        if owner_hint:
            ed['notes'].append(owner_hint)

    def walk(val, hint=None):
        if val is None:
            return
        if isinstance(val, str):
            parse_text(val, hint)
        elif isinstance(val, list):
            for item in val:
                walk(item, hint)
        elif isinstance(val, dict):
            for k in sorted(val, key=str):
                v = val[k]
                kl = str(k).lower()
                if any(c in kl for c in QUOTE_KEY_CUES):
                    parse_text('do not alter quotations: ' + extract_text(v), None)
                    continue
                if any(c in kl for c in LOCK_KEY_CUES):
                    for item in (v if isinstance(v, list) else [v]):
                        s = extract_text(item).strip()
                        if not s:
                            continue
                        if s in draft and len(s) >= 12:
                            add_unique('locked_texts', s)
                            add_ref(s)
                            continue
                        qs = TX.extract_quoted_spans(s)
                        secs = [_norm_section(x) for x in _match_section_names(s)]
                        if qs:
                            for _, _, q in qs:
                                add_unique('locked_texts', q)
                            add_ref(s)
                        elif secs and len(s) < 80:
                            for key_sec in secs:
                                add_sec(key_sec, 'locked_sections')
                            add_ref(s)
                        else:
                            parse_text(s, None)
                    continue
                if any(c in kl for c in KEEP_KEY_CUES):
                    for item in (v if isinstance(v, list) else [v]):
                        s = extract_text(item).strip()
                        if not s:
                            continue
                        qs = TX.extract_quoted_spans(s)
                        if s in draft and len(s) >= 12:
                            add_unique('locked_texts', s)
                        for _, _, q in qs:
                            add_unique('locked_texts', q)
                        if not qs and s not in draft:
                            ed['notes'].append(TX.normalize_ws(s))
                        add_ref(s)
                    continue
                if any(c in kl for c in SCOPE_KEY_CUES):
                    for item in (v if isinstance(v, list) else [v]):
                        s = extract_text(item).strip()
                        if not s:
                            continue
                        for key_sec in [_norm_section(x) for x in _match_section_names(s)]:
                            add_sec(key_sec, 'authorized_sections')
                        add_ref(s)
                    continue
                if any(c in kl for c in LANG_KEY_CUES) and isinstance(v, str):
                    ed['language'] = 'zh' if re.search(r'chinese|zh|中文', v, LX.I) else ('en' if re.search(r'english|\ben\b', v, LX.I) else None)
                    continue
                if kl in ('title', 'name', 'note', 'notes', 'description', 'version', 'summary'):
                    continue
                walk(v, str(k))

    for item in raw_list:
        walk(item)
    return ed
