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


MATERIAL_SUFFIXES = ('.md', '.markdown', '.txt', '.json', '.yaml', '.yml', '.tex', '.csv')
DRAFT_NAME_CUES = ('draft', 'manuscript', 'paper', 'discussion', 'original', '原稿', '稿件', '草稿', '论文', '手稿', '正文')
EDITORIAL_NAME_CUES = ('editor', 'instruction', 'requirement', 'brief', 'rule', '编辑', '要求', '指令', '准则', '说明')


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
        try:
            candidates = sorted((fp for fp in d.rglob('*') if fp.is_file()),
                                key=lambda fp: fp.relative_to(d).as_posix().lower())
        except OSError:
            continue
        for fp in candidates:
            suffix = fp.suffix.lower()
            if suffix not in MATERIAL_SUFFIXES:
                continue
            if not allow_json and suffix == '.json':
                continue
            rel = fp.relative_to(d)
            if any(part.startswith('.') for part in rel.parts):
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
            if any(w in low for w in DRAFT_NAME_CUES):
                found['draft'].append(item)
            elif any(w in low for w in EDITORIAL_NAME_CUES):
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
    output_path = ''
    sources = []
    if isinstance(raw, dict):
        sources.append(raw)
    sources.append(data)
    for src in sources:
        for k in ('output_path', 'result_path', 'output_file', 'result_file'):
            v = src.get(k)
            if isinstance(v, str) and v.strip() and len(v) < 260 and '\n' not in v and ('/' in v or v.strip().lower().endswith('.json')):
                output_path = v.strip()
                break
        if output_path:
            break
    return {'required_fields': seen, 'template': template, 'output_path': output_path}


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
    if isinstance(data.get('materials'), list):
        dr_parts, ed_parts, rec_parts = [], [], []
        for m in data['materials']:
            if isinstance(m, dict):
                nlow = str(m.get('name') or m.get('title') or m.get('id') or m.get('path') or '').lower()
                path_val = m.get('path') or m.get('file') or m.get('source')
                txt = extract_text(m) if any(m.get(k) for k in ('text', 'content', 'body', 'markdown')) else ''
                if not txt.strip() and isinstance(path_val, str):
                    cand = base / path_val
                    if cand.is_file():
                        try:
                            txt = cand.read_text('utf8')
                        except (OSError, UnicodeDecodeError):
                            txt = ''
                if not txt.strip() and not isinstance(path_val, str):
                    txt = extract_text(m)
            elif isinstance(m, str):
                cand = base / m
                if '\n' not in m and len(m) < 260 and cand.is_file():
                    nlow = Path(m).name.lower()
                    try:
                        txt = cand.read_text('utf8')
                    except (OSError, UnicodeDecodeError):
                        txt = ''
                else:
                    nlow = ''
                    txt = extract_text(m)
            else:
                nlow = ''
                txt = extract_text(m)
            if not txt.strip():
                continue
            if any(w in nlow for w in DRAFT_NAME_CUES):
                dr_parts.append(txt)
            elif any(w in nlow for w in EDITORIAL_NAME_CUES):
                ed_parts.append(txt)
            else:
                rec_parts.append(txt)
        merged = dict(data)
        if dr_parts and not any(extract_text(data.get(k)).strip() for k in DRAFT_KEYS if data.get(k)):
            merged['draft'] = '\n\n'.join(dr_parts)
        if ed_parts:
            prev = merged.get('editorial_requirements')
            merged['editorial_requirements'] = ([prev] if prev else []) + ed_parts
        if rec_parts:
            prev = merged.get('research_notes')
            merged['research_notes'] = ([prev] if prev else []) + rec_parts
        data = merged
    if 'draft' not in data:
        for wrap in ('case', 'input', 'payload', 'data', 'task_case', 'example'):
            inner = data.get(wrap)
            if isinstance(inner, dict) and any(k in inner for k in DRAFT_KEYS):
                merged = dict(inner)
                for k, v in data.items():
                    if k != wrap and k not in merged:
                        merged[k] = v
                data = merged
                break
    case_id = None
    for k in ('case_id', 'caseId', 'case-id', 'id', 'challenge_case_id', 'case_no', 'case_number'):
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
    if not draft.strip() and len(scanned['records']) == 1 and not scanned['editorial'] and len(scanned['records'][0]['text'].strip()) >= 40:
        draft = scanned['records'][0]['text']
        notes.append('draft taken from the only material file: ' + scanned['records'][0]['name'])
        scanned['records'] = []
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
        parts = []
        cur_hint = hint
        for s in sents:
            if s.get('heading'):
                cur_hint = TX.heading_title(s['text']) or hint
                continue
            parts.append((s['text'], cur_hint))
        if not parts:
            parts = [(TX.normalize_ws(text), hint)]
        k = 0
        for part, part_hint in parts:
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
            out.append({'id': rid, 'text': part, 'tag': classify_record(part, part_hint), 'tokens': TX.content_tokens(part), 'numbers': set(TX.extract_numbers(part))})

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
PLAIN_SECTIONS = ('method', 'methods', 'results', 'discussion', 'introduction', 'conclusion', 'conclusions', 'references', 'funding', 'limitations', 'abstract', 'background', 'appendix')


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
        'missing_sections': [], 'lock_rest': False,
        'locked_refs': {'locked_sections': {}, 'authorized_sections': {}, 'quote_lock_sections': {}, 'quoted_texts': []},
    }
    sec_keys = {s['key'] for s in sections}
    ref_n = [0]

    def add_ref(text):
        ref_n[0] += 1
        ref = 'E' + str(ref_n[0])
        ed['refs'].append({'ref': ref, 'text': TX.normalize_ws(text)})
        return ref

    def bind(kind, val, ref):
        lr = ed['locked_refs']
        if kind == 'quoted_texts':
            lr['quoted_texts'].append((val, ref))
            return
        bucket = lr[kind].setdefault(val, [])
        if ref not in bucket:
            bucket.append(ref)

    def add_unique(key, val):
        if val and val not in ed[key]:
            ed[key].append(val)

    def add_sec(sec, key):
        targets = [sec] if sec in sec_keys else [v for v in LX.SECTION_ALIASES.get(sec, ()) if v in sec_keys]
        if not targets:
            targets = [canon for canon, alts in sorted(LX.SECTION_ALIASES.items()) if sec in alts and canon in sec_keys]
        if targets:
            for t in targets:
                add_unique(key, t)
            return targets
        if sec not in ed['missing_sections']:
            ed['missing_sections'].append(sec)
        ed['notes'].append('section named in requirements not found in draft: ' + sec)
        return []

    DIRECTIVE_START = re.compile(r"^(?:keep|leave|do\s+not|don'?t|never|avoid|preserve|retain|maintain|revise|edit|modify|change|rewrite|only|outside|except|but|while|and\s+(?:keep|leave|do|preserve|retain|revise|edit)|保持|保留|不要|不得|不能|不可|请勿|其余|其他|除|仅|只|但|而|修改|编辑|改动|润色|修订|锁定)", LX.I)
    REST_MARK = re.compile(r"\b(?:the\s+rest|rest\s+of|remaining|the\s+other|other\s+(?:sections?|parts?|paragraphs?|text|content|material)|all\s+other|everything\s+else|elsewhere)\b|其余|其他(?:章节|部分|内容|段落|文本|地方)|别的", LX.I)
    EDIT_ACTION = r'(?:\b(?:revise|edit|modify|change|rewrite|update|polish|tighten)\b|修改|修订|润色|编辑|改动|改写|调整)'
    NEG_EDIT = r"\b(?:not|never|without|avoid|avoiding|excluding|except|instead\s+of)\b|n't|不要|不得|不能|不可|不应|不许|不准|请勿|勿|禁止|无需|不必|无须|不用|而非|而不是|(?:不|未)(?:修改|改动|编辑|润色|改写|修订|改变|调整)"
    GLOBAL_EDIT = r'(?:\b(?:revise|revising|edit|editing|modify|modifying|change|changing|rewrite|rewriting|update|updating|polish|polishing|tighten|tightening)\b\s+(?:the\s+|this\s+|your\s+|our\s+)?(?:(?:entire|whole|full)\s+)?(?:manuscript|paper|article|text|draft|document)\b|throughout\b|everywhere\b|all\s+sections|all\s+parts|across\s+(?:the\s+)?(?:paper|manuscript|text|draft)\b|(?:修改|修订|润色|编辑|改动|改写|调整)\s*(?:整篇(?:论文|文章)?|全文|论文|文章|稿件|文稿|文本)|全文|整篇(?:论文|文章)?|整篇文章)'
    DIR_VERB = r'(?:only\s+)?(?:(?:must|should|may|can|will|could|please|then|also)\s+)?(?:revise|revising|edit|editing|modify|modifying|change|changing|rewrite|rewriting|update|updating|polish|polishing|keep|keeping|leave|leaving|do\s+not|don\'?t|never)\b'

    def split_commas(seg):
        parts = []
        buf = []
        open_q = None
        for ch in seg:
            if open_q is None and ch in '"\u201c\u300c':
                open_q = 'straight' if ch == '"' else ch
            elif open_q == 'straight' and ch == '"':
                open_q = None
            elif open_q is not None and ((open_q == '\u201c' and ch == '\u201d') or (open_q == '\u300c' and ch == '\u300d')):
                open_q = None
            elif ch in ',，' and open_q is None:
                parts.append(''.join(buf))
                buf = []
                continue
            buf.append(ch)
        parts.append(''.join(buf))
        return [x.strip() for x in parts if x.strip()]

    def split_editorial_clauses(line):
        line = re.sub(r"(?<=[.!?])\s+(?=(?:keep|leave|do\s+not|don'?t|never|avoid|preserve|retain|maintain|revise|edit|change|modify|rewrite|update|polish|only|the\s+rest|all\s+other|everything\s+else|the\s+other)\b)", '; ', line, flags=LX.I)
        line = re.sub(r',?\s+\band\s+(?=' + DIR_VERB + r')', '; ', line, flags=LX.I)
        line = re.sub(r',?\s+\b(?:while|whilst|but|whereas)\s+(?=' + DIR_VERB + r')', '; ', line, flags=LX.I)
        line = re.sub(r'。\s*(?=(?:保持|保留|不要|不得|不能|不可|请勿|其余|其他|仅|只|修改|编辑|改动|润色|锁定))', '；', line)
        line = re.sub(r'\s*(?:并且|并|且|同时)\s*(?=(?:仅|只)?(?:需|须)?(?:要)?(?:修改|修订|润色|编辑|改动|改写|保持|保留|不要|不得|不能|不可|请勿|锁定|逐字))', '；', line)
        out = []
        for seg in re.split(r'[;；]', line):
            seg = seg.strip()
            if not seg:
                continue
            subs = split_commas(seg)
            if len(subs) > 1:
                has_scope = bool(re.search(LX.SCOPE_HINT, seg, LX.I)) or (bool(re.search(EDIT_ACTION, seg, LX.I)) and not re.search(NEG_EDIT, seg, LX.I))
                has_lock = bool(re.search(LX.LOCK_HINT, seg, LX.I) or re.search(LX.OUTSIDE_HINT, seg, LX.I) or re.search(LX.OUTSIDE_ZH, seg))
                if has_scope and has_lock:
                    out.extend(subs)
                    continue
                chunks = [subs[0]]
                for s in subs[1:]:
                    if DIRECTIVE_START.match(s):
                        chunks.append(s)
                    else:
                        chunks[-1] = chunks[-1] + ', ' + s
                out.extend(chunks)
                continue
            out.append(seg)
        return out

    def colon_tail(clause):
        m = re.search(r'[:：]\s*(.+)$', clause)
        if not m:
            return None
        tail = m.group(1).strip().strip('"\'\u201c\u201d\u300c\u300d')
        if len(tail) >= 15 and '\n' not in tail and tail in draft and not _match_section_names(tail):
            return tail
        return None

    def parse_text(text, owner_hint=None):
        text = (text or '').strip()
        if not text:
            return
        for raw_line in text.splitlines():
            line = re.sub(r'^[-*\u2022]\s+', '', raw_line.strip()).strip()
            if not line or line.startswith('#'):
                continue
            matched = False
            bindings = []
            for clause in split_editorial_clauses(line):
                quotes = TX.extract_quoted_spans(clause)
                secs = [_norm_section(x) for x in _match_section_names(clause)]
                is_quote = bool(re.search(LX.QUOTE_HINT, clause, LX.I))
                lock_hit = bool(re.search(LX.LOCK_HINT, clause, LX.I))
                keep_hit = bool(re.search(LX.KEEP_HINT, clause, LX.I))
                scope_hit = bool(re.search(LX.SCOPE_HINT, clause, LX.I))
                plain_edit = bool(re.search(EDIT_ACTION, clause, LX.I)) and not re.search(NEG_EDIT, clause, LX.I) and not re.search(GLOBAL_EDIT, clause, LX.I)
                if is_quote and not quotes:
                    local = [s for s in secs if s in sec_keys]
                    if local:
                        for s in local:
                            add_unique('quote_lock_sections', s)
                            bindings.append(('quote_lock_sections', s))
                    else:
                        add_unique('quote_lock_sections', '__all__')
                        bindings.append(('quote_lock_sections', '__all__'))
                    matched = True
                handled_outside = False
                targets = []
                m_out = re.search(LX.OUTSIDE_HINT, clause, LX.I)
                if m_out:
                    tail = [_norm_section(x) for x in _match_section_names(clause[m_out.end():])]
                    if tail:
                        targets = tail
                        handled_outside = True
                m_zh = re.search(LX.OUTSIDE_ZH, clause)
                if m_zh and not targets:
                    mid = [_norm_section(x) for x in _match_section_names(m_zh.group(1))]
                    if mid:
                        targets = mid
                        handled_outside = True
                if not targets:
                    m_tail = re.search(LX.OUTSIDE_ZH_TAIL, clause)
                    if m_tail:
                        mid = [_norm_section(x) for x in _match_section_names(m_tail.group(1))]
                        if mid:
                            targets = mid
                            handled_outside = True
                if handled_outside:
                    for s in targets:
                        for actual in add_sec(s, 'authorized_sections'):
                            bindings.append(('authorized_sections', actual))
                    matched = True
                else:
                    rest_hit = bool(REST_MARK.search(clause))
                    if lock_hit:
                        for _, _, q in quotes:
                            add_unique('locked_texts', q)
                            bindings.append(('quoted_texts', q))
                        if not quotes:
                            tail_text = colon_tail(clause)
                            if tail_text:
                                add_unique('locked_texts', tail_text)
                                bindings.append(('quoted_texts', tail_text))
                        if rest_hit:
                            ed['lock_rest'] = True
                        elif not is_quote:
                            for s in secs:
                                for actual in add_sec(s, 'locked_sections'):
                                    bindings.append(('locked_sections', actual))
                        matched = True
                    elif keep_hit:
                        for _, _, q in quotes:
                            add_unique('locked_texts', q)
                            bindings.append(('quoted_texts', q))
                        if not quotes:
                            tail_text = colon_tail(clause)
                            if tail_text:
                                add_unique('locked_texts', tail_text)
                                bindings.append(('quoted_texts', tail_text))
                            else:
                                ed['notes'].append(TX.normalize_ws(clause))
                        matched = True
                if secs and (scope_hit or (plain_edit and not lock_hit and not keep_hit)):
                    for s in secs:
                        for actual in add_sec(s, 'authorized_sections'):
                            bindings.append(('authorized_sections', actual))
                    matched = True
                if re.search(r'keep[^.]*\benglish\b|use\s+english|write\s+in\s+english|保持英文|用英文|保持中文|用中文|不要翻译|不翻译', clause, LX.I):
                    ed['language'] = 'zh' if re.search(r'chinese|中文', clause, LX.I) else 'en'
            if matched:
                ref = add_ref(line)
                for kind, val in bindings:
                    bind(kind, val, ref)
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
                            ref = add_ref(s)
                            bind('quoted_texts', s, ref)
                            continue
                        qs = TX.extract_quoted_spans(s)
                        secs = [_norm_section(x) for x in _match_section_names(s)]
                        if qs:
                            ref = add_ref(s)
                            for _, _, q in qs:
                                add_unique('locked_texts', q)
                                bind('quoted_texts', q, ref)
                        elif secs and len(s) < 80:
                            ref = add_ref(s)
                            for key_sec in secs:
                                for actual in add_sec(key_sec, 'locked_sections'):
                                    bind('locked_sections', actual, ref)
                        else:
                            parse_text(s, None)
                    continue
                if any(c in kl for c in KEEP_KEY_CUES):
                    for item in (v if isinstance(v, list) else [v]):
                        s = extract_text(item).strip()
                        if not s:
                            continue
                        qs = TX.extract_quoted_spans(s)
                        ref = add_ref(s)
                        if s in draft and len(s) >= 12:
                            add_unique('locked_texts', s)
                            bind('quoted_texts', s, ref)
                        for _, _, q in qs:
                            add_unique('locked_texts', q)
                            bind('quoted_texts', q, ref)
                        if not qs and s not in draft:
                            ed['notes'].append(TX.normalize_ws(s))
                    continue
                if any(c in kl for c in SCOPE_KEY_CUES):
                    for item in (v if isinstance(v, list) else [v]):
                        s = extract_text(item).strip()
                        if not s:
                            continue
                        ref = add_ref(s)
                        for key_sec in [_norm_section(x) for x in _match_section_names(s)]:
                            for actual in add_sec(key_sec, 'authorized_sections'):
                                bind('authorized_sections', actual, ref)
                    continue
                if any(c in kl for c in LANG_KEY_CUES) and isinstance(v, str):
                    ed['language'] = 'zh' if re.search(r'chinese|zh|中文', v, LX.I) else ('en' if re.search(r'english|\ben\b', v, LX.I) else None)
                    continue
                if kl in ('title', 'name', 'note', 'notes', 'description', 'version', 'summary'):
                    continue
                walk(v, str(k))

    for item in raw_list:
        walk(item)
    if ed.get('lock_rest') and not ed['authorized_sections'] and sections:
        ed['notes'].append('requirement keeps other sections unchanged but names no editable section; treating whole draft as locked')
        for s in sections:
            add_unique('locked_sections', s['key'])
    return ed
