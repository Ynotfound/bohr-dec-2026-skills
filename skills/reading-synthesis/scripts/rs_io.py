"""reading-synthesis: load workorder and corpus documents (stdlib only)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

TEXT_SUFFIXES = {'.json', '.jsonl', '.txt', '.md', '.markdown', '.tex'}
SCAN_SKIP = re.compile(r'(gold|annot|answer|expected|workorder|readme|^task(s)?$|^task[-_]|^problem|^instruction|^prompt|^rubric|^case$|^manifest$|^metadata$|^index$|^environment|^resources$|^output[_-]?contract|^submission)', re.I)
GENERIC_CASE_STEMS = {'case', 'workorder', 'comparison-workorder', 'comparison_workorder', 'input', 'task'}
META_CONTRACT_KEYS = {'format', 'type', 'description', 'notes', 'note', 'schema_version', 'version', 'required', 'optional', 'encoding', 'language'}
LISTISH_CONTRACT_KEYS = ('fields', 'required_fields', 'sections', 'keys', 'outputs', 'items', 'columns', 'required_keys', 'must_include')

DOCID_KEYS = ('source_document_id', 'sourceDocumentId', 'document_id', 'documentId',
              'doc_id', 'docId', 'paper_id', 'paperId', 'id')
PARA_ID_KEYS = ('paragraph_id', 'paragraphId', 'pid', 'para_id', 'paraId', 'label', 'id', 'index')
PAGE_KEYS = ('page', 'page_number', 'page_no', 'pageNum', 'pageNumber', 'page_id', 'pageId', '页码')
TEXT_KEYS = ('text', 'content', 'sentence', 'body', 'passage', 'paragraph_text', 'text_en', 'abstract')
TITLE_KEYS = ('title', 'title_en', 'title_zh', 'name', 'heading')
PATH_KEYS = ('path', 'file', 'filename', 'file_path', 'filePath', 'source_path')
PARA_LIST_KEYS = ('paragraphs', 'passages', 'sentences', 'sections', 'content_blocks')
LIST_KEYS = ('documents', 'corpus', 'papers', 'sources', 'articles', 'studies', 'docs',
             'files', 'inputs', 'corpus_files', 'corpus_documents', 'document_files', 'document_paths',
             'materials', 'pdfs')
DIR_KEYS = ('corpus_dir', 'corpus_path', 'corpus_directory', 'materials_dir', 'material_dir',
            'input_dir', 'documents_dir', 'papers_dir', 'corpus_root', 'docs_dir', 'document_dir',
            'documents_path', 'corpus_location')
FIELD_LIST_KEYS = ('required_fields', 'fields', 'comparison_fields', 'matrix_fields',
                   'columns', 'dimensions', 'attributes', 'field_groups', 'requested_fields', 'must_include')
CASE_KEYS = ('case_id', 'caseId', 'task_id', 'taskId', 'case', 'case_key', 'example_id')
TASK_KEYS = ('task', 'question', 'research_question', 'comparison_task', 'prompt',
             'objective', 'instructions', 'instruction', 'description', 'brief', 'user_task')
CONTRACT_KEYS = ('output_contract', 'outputContract', 'contract', 'required_output',
                 'expected_output', 'output_schema', 'result_contract', 'outputs_required')


def read_json(path):
    try:
        return json.loads(Path(path).read_text('utf-8-sig'))
    except Exception as exc:
        raise ValueError(f'cannot parse JSON {Path(path).name}: {exc}')


def _pick(obj, keys):
    for k in keys:
        v = obj.get(k)
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            return str(v).strip()
    return None


def _para_text(d):
    if not isinstance(d, dict):
        return None
    for k in TEXT_KEYS:
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            return v
        if isinstance(v, list):
            parts = []
            for x in v:
                if isinstance(x, str):
                    parts.append(x)
                elif isinstance(x, dict):
                    t = _para_text(x)
                    if t:
                        parts.append(t)
            s = ' '.join(p.strip() for p in parts if p.strip())
            if s:
                return s
    return None


def _page_val(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v > 0 else None
    if isinstance(v, float) and v.is_integer():
        return int(v) if v > 0 else None
    m = re.search(r'\d+', str(v))
    if m and int(m.group(0)) > 0:
        return int(m.group(0))
    return None


def _text_quality(text):
    if not text:
        return None
    n = len(text)
    bad = text.count('\ufffd')
    ctrl = sum(1 for ch in text if ord(ch) < 32 and ch not in '\n\r\t\f')
    ratio = (bad + ctrl) / n
    if ratio > 0.05:
        return {'code': 'garbled_text',
                'message': f'{round(ratio * 100, 1)}% of characters are replacement or control characters; '
                           'the text may be garbled or wrongly decoded'}
    return None


def _paragraphs(raw, doc_id):
    out, used = [], {}

    def add(pid, text, page=None):
        text = (text or '').strip()
        if not text:
            return
        base = pid or f'p{len(out) + 1:03d}'
        if base in used:
            used[base] += 1
            pid = f'{base}-{used[base]}'
        else:
            used[base] = 1
            pid = base
        pg = _page_val(page)
        if pg is None:
            m = re.match(r'^(?:page|pg)[-_ ]?(\d+)(?:[-_ ]|\b)', str(pid), re.I)
            if m:
                pg = int(m.group(1)) if int(m.group(1)) > 0 else None
        rec = {'paragraph_id': str(pid), 'text': text}
        if pg is not None:
            rec['page'] = pg
        out.append(rec)

    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                add(None, item)
            elif isinstance(item, dict):
                page = None
                for pk in PAGE_KEYS:
                    if pk in item:
                        page = item.get(pk)
                        break
                add(_pick(item, PARA_ID_KEYS), _para_text(item), page)
    elif isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, str):
                add(str(k), v)
            elif isinstance(v, dict):
                page = None
                for pk in PAGE_KEYS:
                    if pk in v:
                        page = v.get(pk)
                        break
                add(str(k), _para_text(v), page)
    return out


def _doc_from_obj(obj, default_id):
    doc_id = _pick(obj, DOCID_KEYS) or default_id
    title = _pick(obj, TITLE_KEYS) or ''
    meta = {}
    for mk in ('metadata', 'meta'):
        if isinstance(obj.get(mk), dict):
            meta.update(obj[mk])
    for k in ('study_id', 'studyId', 'doi', 'DOI', 'version', 'year', 'authors', 'venue', 'role'):
        if k in obj and isinstance(obj[k], (str, int)) and not isinstance(obj[k], bool):
            meta.setdefault(k.lower(), obj[k])
    paras_raw = None
    for pk in PARA_LIST_KEYS:
        v = obj.get(pk)
        if isinstance(v, (list, dict)) and v:
            paras_raw = v
            break
    if paras_raw is None:
        t = _para_text(obj)
        if t:
            paras_raw = [{'paragraph_id': _pick(obj, PARA_ID_KEYS), 'text': t}]
    paras = _paragraphs(paras_raw, doc_id) if paras_raw is not None else []
    notes, garbled = [], False
    for p in paras:
        q = _text_quality(p['text'])
        if q:
            notes.append(q)
            garbled = True
            break
    return {
        'source_document_id': str(doc_id), 'title': str(title),
        'study_id': str(meta.get('study_id') or meta.get('doi') or title or doc_id),
        'version': str(meta.get('version') or ''),
        'meta': meta, 'paragraphs': paras, 'notes': notes, 'needs_text': False, 'garbled': garbled,
    }


def docs_from_data(data, default_id):
    if isinstance(data, list):
        if data and all(isinstance(x, dict) and any(isinstance(x.get(pk), list) for pk in PARA_LIST_KEYS) for x in data):
            return [_doc_from_obj(x, f'{default_id}-{i + 1}') for i, x in enumerate(data)]
        if data and all(isinstance(x, str) for x in data):
            return [_doc_from_obj({'text': '\n\n'.join(data)}, default_id)]
        if data and any(isinstance(x, dict) and _pick(x, DOCID_KEYS) for x in data):
            groups, order = {}, []
            for item in data:
                if isinstance(item, str):
                    key, item = default_id, {'text': item}
                elif isinstance(item, dict):
                    key = _pick(item, DOCID_KEYS) or default_id
                else:
                    continue
                if key not in groups:
                    groups[key] = []
                    order.append(key)
                groups[key].append(item)
            docs = []
            for key in order:
                head = dict(groups[key][0])
                head['paragraphs'] = groups[key]
                docs.append(_doc_from_obj(head, key))
            return docs
        if data and all(isinstance(x, dict) for x in data):
            return [_doc_from_obj({'paragraphs': data}, default_id)]
        return []
    if isinstance(data, dict):
        if any(k in data for k in PARA_LIST_KEYS) or any(k in data for k in TEXT_KEYS):
            return [_doc_from_obj(data, default_id)]
        if data and all(isinstance(v, str) for v in data.values()) and not any(
                k in data for k in LIST_KEYS + CONTRACT_KEYS + CASE_KEYS):
            return [_doc_from_obj({'paragraphs': data}, default_id)]
        docs = []
        for k in LIST_KEYS:
            v = data.get(k)
            if isinstance(v, list):
                for i, item in enumerate(v):
                    if isinstance(item, dict):
                        docs.extend(docs_from_data(item, f'{default_id}-{k}-{i + 1}'))
                    elif isinstance(item, str) and item.strip():
                        docs.extend(docs_from_data({'text': item}, f'{default_id}-{k}-{i + 1}'))
            elif isinstance(v, dict):
                for kk, vv in v.items():
                    if isinstance(vv, dict):
                        sub = dict(vv)
                        sub.setdefault('source_document_id', kk)
                        docs.extend(docs_from_data(sub, str(kk)))
                    elif isinstance(vv, str):
                        docs.extend(docs_from_data({'source_document_id': kk, 'text': vv}, str(kk)))
        return docs
    if isinstance(data, str) and data.strip():
        return [_doc_from_obj({'text': data}, default_id)]
    return []


def parse_contract_field_names(oc):
    """Extract requested contract field names from dict/list/string output_contract variants."""
    fields = []

    def add(x):
        x = str(x).strip()
        if 1 <= len(x) <= 80 and x not in fields:
            fields.append(x)

    if isinstance(oc, dict):
        if isinstance(oc.get('output_contract'), (dict, list)) and all(
                str(k).lower() in META_CONTRACT_KEYS or str(k).lower() in ('output_contract', 'case_id', 'task', 'title')
                for k in oc):
            return parse_contract_field_names(oc['output_contract'])
        listish = [k for k in LISTISH_CONTRACT_KEYS if k in oc and isinstance(oc[k], (list, dict))]
        if listish and all(str(k).lower() in META_CONTRACT_KEYS or k in LISTISH_CONTRACT_KEYS for k in oc):
            for k in listish:
                for f in parse_contract_field_names(oc[k]):
                    add(f)
            return fields
        if isinstance(oc.get('required'), (list, dict)) and all(
                str(k).lower() in META_CONTRACT_KEYS or k == 'required' for k in oc):
            for f in parse_contract_field_names(oc['required']):
                add(f)
            return fields
        for k in oc.keys():
            if str(k).lower() in ('format', 'type', 'description', 'notes', 'schema_version', 'version'):
                continue
            add(k)
    elif isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                nm = item.get('name') or item.get('field') or item.get('key') or item.get('id')
                if nm:
                    add(nm)
    elif isinstance(oc, str):
        m = re.search(r'\{[^{}]*\}|\[[^\[\]]*\]', oc)
        if m:
            try:
                return parse_contract_field_names(json.loads(m.group(0)))
            except Exception:
                pass
        for tok in re.findall(r'[A-Za-z_][A-Za-z0-9_]{1,48}', oc):
            if tok.lower() not in META_CONTRACT_KEYS:
                add(tok)
    return fields


CASE_ID_RX = re.compile(r'(?i)case[_\s-]?id\s*[:=：]\s*["\'`]?([A-Za-z0-9][\w.-]{1,60})')
CASE_ID_ZH_RX = re.compile(r'案例(?:编号|ID|标识)\s*[:：]\s*["\'`]?([A-Za-z0-9][\w.-]{1,60})')
OUTPUT_HEADING_RX = re.compile(r'(?i)^\s{0,3}#{1,6}\s*.*(?:输出契约|输出要求|输出字段|output\s+contract|required\s+output|deliverable|交付格式|返回\s*JSON)')
FIELD_BULLET_RX = re.compile(r'^\s*(?:[-*+]|\d+[.)])\s*[*`]{0,2}([A-Za-z_][A-Za-z0-9_.-]{1,48})[*`]{0,2}\s*(?:[:：\-–—]|$)')


def _balanced_block(text, start, open_ch, close_ch):
    depth, i, in_str, esc, quote = 0, start, False, False, ''
    while i < len(text):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == quote:
                in_str = False
        elif ch in ('"', "'"):
            in_str, quote = True, ch
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


def extract_task_md_contract(text):
    """Conservatively extract output_contract fields and case_id from a task.md brief."""
    fields, case_id = [], None
    if not text:
        return {'fields': fields, 'case_id': None}
    m = CASE_ID_RX.search(text) or CASE_ID_ZH_RX.search(text)
    if m:
        case_id = m.group(1).strip('`"\'')
    idx = 0
    while True:
        pos = text.find('output_contract', idx)
        if pos < 0:
            break
        idx = pos + 15
        fence = text.rfind('```', 0, pos)
        fence_end = text.find('```', idx)
        if fence >= 0 and fence_end > pos:
            block = text[fence:fence_end]
            nl = block.find('\n')
            body = block[nl + 1:] if nl >= 0 else block
            try:
                obj = json.loads(body.strip())
            except Exception:
                obj = None
            if isinstance(obj, dict):
                for f in parse_contract_field_names(obj.get('output_contract', obj)):
                    if f not in fields:
                        fields.append(f)
                if not case_id and isinstance(obj.get('case_id'), str) and obj['case_id'].strip():
                    case_id = obj['case_id'].strip()
            if fields:
                return {'fields': fields, 'case_id': case_id}
        m2 = re.match(r'\s*[:：=]\s*', text[idx:])
        if m2:
            s = idx + m2.end()
            if s < len(text) and text[s] in '{[':
                blk = _balanced_block(text, s, text[s], '}' if text[s] == '{' else ']')
                obj = None
                if blk:
                    try:
                        obj = json.loads(blk)
                    except Exception:
                        obj = None
                for f in parse_contract_field_names(obj):
                    if f not in fields:
                        fields.append(f)
        if fields:
            return {'fields': fields, 'case_id': case_id}
    lines = text.splitlines()
    in_sec = False
    in_fence = False
    fbuf = []

    def _add_obj(obj):
        if isinstance(obj, dict):
            names = parse_contract_field_names(obj.get('output_contract', obj))
        elif isinstance(obj, list):
            names = parse_contract_field_names(obj)
        else:
            names = []
        for f in names:
            if f not in fields:
                fields.append(f)

    for ln in lines:
        stripped = ln.strip()
        if in_fence:
            if stripped.startswith('```'):
                in_fence = False
                try:
                    _add_obj(json.loads('\n'.join(fbuf).strip()))
                except Exception:  # noqa: BLE001
                    pass
                fbuf = []
            else:
                fbuf.append(ln)
            continue
        if re.match(r'^\s{0,3}#{1,6}\s', ln):
            in_sec = bool(OUTPUT_HEADING_RX.match(ln))
            continue
        if in_sec and stripped.startswith('```'):
            in_fence = True
            fbuf = []
            continue
        if in_sec:
            bm = FIELD_BULLET_RX.match(ln)
            if bm:
                name = bm.group(1).strip('`*').strip()
                if name.lower() in ('output_contract', 'outputcontract', 'outputs'):
                    pos = ln.find('{')
                    if pos >= 0:
                        blk = _balanced_block(ln, pos, '{', '}')
                        try:
                            _add_obj(json.loads(blk)) if blk else None
                        except Exception:  # noqa: BLE001
                            pass
                    continue
                if name.lower() not in ('case', 'note', 'notes', 'format', 'json', 'type', 'description') and name not in fields:
                    fields.append(name)
            elif '{' in ln:
                blk = _balanced_block(ln, ln.find('{'), '{', '}')
                if blk:
                    try:
                        _add_obj(json.loads(blk))
                    except Exception:  # noqa: BLE001
                        pass
    return {'fields': fields, 'case_id': case_id}


def apply_task_md(wo, task_text, task_file):
    info = extract_task_md_contract(task_text)
    wo['task_md_file'] = task_file
    wo['task_md_excerpt'] = (task_text or '')[:1500]
    if not wo.get('task_text') and (task_text or '').strip():
        wo['task_text'] = task_text.strip()[:4000]
    fields = info['fields']
    wo['task_md_contract_fields'] = fields
    oc = wo.get('output_contract')
    if fields:
        if isinstance(oc, dict):
            oc = dict(oc)
            for f in fields:
                if f not in oc:
                    oc[f] = 'required by task.md'
            wo['output_contract'] = oc
        elif isinstance(oc, list):
            oc = list(oc)
            existing = parse_contract_field_names(oc)
            for f in fields:
                if f not in existing:
                    oc.append(f)
            wo['output_contract'] = oc
        elif oc is None:
            wo['output_contract'] = {f: 'required by task.md' for f in fields}
    if info.get('case_id') and wo.get('case_id_source') != 'explicit':
        wo['case_id'] = info['case_id']
        wo['case_id_source'] = 'task_md'
    return wo


def _text_doc(path, raw_text, forced_id=None):
    stem = Path(path).stem
    pages = raw_text.split('\f')
    multi_page = len(pages) > 1
    title = ''
    items = []
    for pno, page_text in enumerate(pages, 1):
        body = []
        for ln in page_text.splitlines():
            s = ln.strip()
            if s.startswith('#') and not title:
                title = s.lstrip('#').strip()
                continue
            body.append(ln)
        blocks = []
        for block in re.split(r'\n\s*\n', '\n'.join(body)):
            t = ' '.join(x.strip() for x in block.splitlines() if x.strip())
            if t:
                blocks.append(t)
        if not blocks:
            blocks = [x.strip() for x in body if x.strip()]
        for t in blocks:
            items.append({'text': t, 'page': pno if multi_page else None})
    paras = _paragraphs(items, forced_id or stem)
    notes, garbled = [], False
    if not paras and not raw_text.strip():
        notes.append({'code': 'empty_document', 'message': 'file is empty or contains only whitespace'})
    for p in paras:
        q = _text_quality(p['text'])
        if q:
            notes.append(q)
            garbled = True
            break
    return {'source_document_id': forced_id or stem, 'title': title, 'study_id': title or stem,
            'version': '', 'meta': {}, 'paragraphs': paras, 'notes': notes, 'needs_text': False,
            'garbled': garbled}


def _pdf_text(path):
    """Best-effort offline PDF text extraction using tools that may exist in the runtime."""
    exe = os.environ.get('RS_PDFTOTEXT') or shutil.which('pdftotext')
    if exe:
        try:
            cp = subprocess.run([exe, '-layout', str(path), '-'], capture_output=True, timeout=90)
            if cp.returncode == 0:
                txt = cp.stdout.decode('utf8', 'replace')
                if len(re.sub(r'\s+', '', txt)) >= 40:
                    return txt, 'pdftotext'
        except Exception:
            pass
    for mod in ('pypdf', 'PyPDF2'):
        try:
            m = __import__(mod)
            reader = m.PdfReader(str(path))
            txt = '\f'.join((pg.extract_text() or '') for pg in reader.pages)
            if len(re.sub(r'\s+', '', txt)) >= 40:
                return txt, mod
        except Exception:
            pass
    try:
        from pdfminer.high_level import extract_text as _pm_extract
        txt = _pm_extract(str(path)) or ''
        if len(re.sub(r'\s+', '', txt)) >= 40:
            return txt, 'pdfminer'
    except Exception:
        pass
    return None, None


def load_file(path, forced_id=None):
    path = Path(path)
    suffix = path.suffix.lower()
    stem = path.stem
    if suffix == '.pdf':
        txt, tool = _pdf_text(path)
        if txt:
            doc = _text_doc(path, txt, forced_id)
            if doc['paragraphs']:
                doc['notes'].append({'code': 'pdf_text_extracted',
                                     'message': f'text extracted from PDF with {tool}; verify layout-dependent values'})
                doc['extraction_tool'] = tool
                return [doc]
        return [{'source_document_id': forced_id or stem, 'title': '', 'study_id': stem,
                 'version': '', 'meta': {}, 'paragraphs': [], 'file': path.name,
                 'notes': [{'code': 'pdf_not_extracted',
                            'message': 'PDF text could not be extracted with available tools; supply a UTF-8 text/JSON version'}],
                 'needs_text': True, 'garbled': False}]
    docs = []
    if suffix == '.json':
        docs = docs_from_data(read_json(path), forced_id or stem)
    elif suffix == '.jsonl':
        items = []
        for n, line in enumerate(path.read_text('utf-8-sig').splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except Exception as exc:
                raise ValueError(f'bad JSONL line {n} in {path.name}: {exc}')
        docs = docs_from_data(items, forced_id or stem)
    else:
        docs = [_text_doc(path, path.read_text('utf-8-sig', errors='replace'), forced_id)]
    for d in docs:
        d['file'] = path.name
        if forced_id:
            d['source_document_id'] = forced_id
        if not d.get('title'):
            d['title'] = d.get('source_document_id', '')
    return docs


def parse_workorder(data, filename='workorder.json'):
    if isinstance(data, dict):
        for k in ('workorder', 'case', 'input'):
            v = data.get(k)
            if isinstance(v, dict) and any(x in v for x in CONTRACT_KEYS + LIST_KEYS + CASE_KEYS + ('task', 'question')):
                merged = dict(data)
                merged.update(v)
                data = merged
                break
    if not isinstance(data, dict):
        raise ValueError('workorder must be a JSON object')
    wo = {'file': filename, 'case_id': Path(filename).stem, 'task_text': '', 'output_contract': None,
          'requested_fields': [], 'doc_refs': [], 'dirs': [], 'exchange_rates': {}, 'tolerances': {},
          'task_md_file': None, 'task_md_excerpt': '', 'task_md_contract_fields': [], 'case_id_source': 'filename'}
    meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}
    explicit_cid = _pick(data, CASE_KEYS) or _pick(meta, CASE_KEYS)
    wo['case_id'] = explicit_cid or Path(filename).stem
    wo['case_id_source'] = 'explicit' if explicit_cid else 'filename'
    for k in TASK_KEYS:
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            wo['task_text'] = v.strip()
            break
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            wo['task_text'] = ' '.join(x.strip() for x in v)
            break
    for k in CONTRACT_KEYS:
        if k in data and data[k] is not None:
            wo['output_contract'] = data[k]
            break
    fields = []

    def add_field(s):
        s = str(s).strip()
        if 1 < len(s) <= 60 and s not in fields:
            fields.append(s)

    for k in FIELD_LIST_KEYS:
        v = data.get(k)
        if isinstance(v, list):
            for it in v:
                if isinstance(it, str):
                    add_field(it)
                elif isinstance(it, dict):
                    for kk in ('field', 'name', 'key', 'column', 'id', 'label'):
                        if isinstance(it.get(kk), str):
                            add_field(it[kk])
                            break
        elif isinstance(v, dict):
            for kk in v:
                add_field(kk)
    wo['requested_fields'] = fields
    for k in DIR_KEYS:
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            wo['dirs'].append(v.strip())
    for k in LIST_KEYS:
        v = data.get(k)
        if isinstance(v, list):
            for item in v:
                if isinstance(item, str) and item.strip():
                    wo['doc_refs'].append({'kind': 'path', 'path': item.strip()})
                elif isinstance(item, dict):
                    p = _pick(item, PATH_KEYS)
                    if p:
                        wo['doc_refs'].append({'kind': 'path', 'path': p, 'doc_id': _pick(item, DOCID_KEYS)})
                    elif any(isinstance(item.get(tk), (str, list, dict)) and item.get(tk)
                             for tk in TEXT_KEYS + PARA_LIST_KEYS):
                        wo['doc_refs'].append({'kind': 'inline', 'data': item})
                    elif _pick(item, DOCID_KEYS):
                        did = _pick(item, DOCID_KEYS)
                        wo['doc_refs'].append({'kind': 'path', 'path': did, 'doc_id': did})
        elif isinstance(v, dict):
            if v and all(kk in ('dir', 'path', 'directory') for kk in v) and isinstance(v.get('dir') or v.get('path') or v.get('directory'), str):
                wo['dirs'].append(v.get('dir') or v.get('path') or v.get('directory'))
            else:
                for kk, vv in v.items():
                    if isinstance(vv, dict):
                        sub = dict(vv)
                        sub.setdefault('source_document_id', kk)
                        wo['doc_refs'].append({'kind': 'inline', 'data': sub})
                    elif isinstance(vv, str):
                        wo['doc_refs'].append({'kind': 'path', 'path': vv, 'doc_id': kk})
        elif isinstance(v, str) and v.strip():
            s = v.strip()
            if Path(s).suffix.lower() in ('.json', '.jsonl', '.txt', '.md', '.markdown', '.tex', '.pdf'):
                wo['doc_refs'].append({'kind': 'path', 'path': s})
            else:
                wo['dirs'].append(s)
    for k in ('exchange_rates', 'fx_rates', 'currency_rates'):
        v = data.get(k)
        if isinstance(v, dict):
            for ck, cv in v.items():
                try:
                    wo['exchange_rates'][str(ck).upper()] = float(cv)
                except (TypeError, ValueError):
                    pass
    for k in ('tolerances', 'comparability_tolerances', 'comparability'):
        v = data.get(k)
        if isinstance(v, dict):
            wo['tolerances'].update(v)
    return wo


def _hash(doc):
    h = hashlib.sha1()
    for p in doc.get('paragraphs', []):
        h.update((p['paragraph_id'] + '\n' + p['text'] + '\n').encode('utf8'))
    return h.hexdigest()


def load_corpus(workorder_path, wo, corpus_dir=None, extra_dir=None):
    wpath = Path(workorder_path)
    base = wpath.resolve().parent
    docs, warnings, missing, files = [], [], [], []
    seen = {}

    def add(doc, source):
        doc.setdefault('file', '')
        doc.setdefault('notes', [])
        doc.setdefault('garbled', False)
        if not doc.get('paragraphs') and not doc.get('needs_text'):
            warnings.append(f"document {doc['source_document_id']} has no paragraphs ({source})")
            if not any(isinstance(n, dict) and n.get('code') == 'empty_document' for n in doc['notes']):
                doc['notes'].append({'code': 'empty_document', 'message': 'no paragraphs loaded from this file'})
        if doc.get('garbled'):
            warnings.append(f"document {doc['source_document_id']} contains garbled or replacement characters ({source})")
        did = doc['source_document_id']
        if did in seen:
            prev = seen[did]
            if _hash(prev) == _hash(doc):
                warnings.append(f'duplicate document id {did} with identical content skipped ({source})')
                return
            n = 2
            while f'{did}-{n}' in seen:
                n += 1
            warnings.append(f'duplicate document id {did} with different content renamed to {did}-{n}')
            doc['source_document_id'] = f'{did}-{n}'
            doc['notes'].append('renamed_duplicate_id')
            did = doc['source_document_id']
        h_full = _hash(doc)
        if doc.get('paragraphs'):
            for other in docs:
                if other.get('paragraphs') and other.get('_full_hash') == h_full:
                    warnings.append(f"document {did} has identical text to {other['source_document_id']}; "
                                    'linked to the same study so it is handled as a duplicate copy')
                    note = {'code': 'identical_content',
                            'message': f"identical text content to {other['source_document_id']}"}
                    if note not in doc['notes']:
                        doc['notes'].append(note)
                    if doc.get('study_id') != other.get('study_id'):
                        doc['study_id'] = other.get('study_id')
                    break
        doc['_full_hash'] = h_full
        doc['content_sha1'] = h_full[:16]
        seen[did] = doc
        docs.append(doc)
        if source:
            files.append(str(source))

    def add_path(path, forced_id=None):
        path = Path(path)
        try:
            for d in load_file(path, forced_id):
                add(d, path.name)
        except Exception as exc:
            warnings.append(f'failed to load {path.name}: {exc}')

    def resolve(ref):
        p = Path(ref)
        if p.is_absolute() and p.exists():
            return p
        cand = base / ref
        if cand.exists():
            return cand
        name = Path(ref).name
        search_dirs = [base] + [base / x for x in wo['dirs']]
        if corpus_dir:
            search_dirs.append(Path(corpus_dir).resolve())
        for d in search_dirs:
            if not d.is_dir():
                continue
            for cand_name in (name, name + '.json', name + '.txt'):
                hit = d / cand_name
                if hit.is_file():
                    return hit
            for f in sorted(d.rglob(name)):
                if f.is_file():
                    return f
        return None

    for ref in wo['doc_refs']:
        if ref['kind'] == 'inline':
            for d in docs_from_data(ref['data'], 'doc-inline'):
                add(d, 'inline')
        else:
            hit = resolve(ref['path'])
            if hit is not None:
                add_path(hit, forced_id=ref.get('doc_id'))
            else:
                missing.append(ref['path'])
                warnings.append(f"missing document reference: {ref['path']}")
    scan = []
    for ds in wo['dirs']:
        p = Path(ds)
        if not p.is_absolute():
            p = base / p
        if p.is_dir():
            scan.append(p)
        else:
            warnings.append(f'directory not found: {ds}')
    if corpus_dir:
        p = Path(corpus_dir).resolve()
        if p.is_dir():
            scan.append(p)
        else:
            warnings.append('corpus_dir not found')
    if not wo['doc_refs'] and not scan:
        scan.append(base)
    seen_paths = set()

    def scan_dir(d):
        root = d.resolve()
        excluded_dirs = set()
        try:
            for dp in [root] + sorted(x for x in root.rglob('*') if x.is_dir()):
                try:
                    rp = dp.resolve()
                except OSError:
                    continue
                if rp == root:
                    continue
                nm = rp.name.lower()
                if (nm in ('out', 'output', 'work', 'tmp', 'node_modules', '__pycache__', 'ver')
                        or re.fullmatch(r'(?:out|output|run|ver|verify)[-_]?\d+', nm)
                        or nm.startswith(('out-', 'output-', 'out_', 'output_'))):
                    excluded_dirs.add(rp)
                elif (rp / 'result.json').is_file() or (rp / 'verification.json').is_file():
                    excluded_dirs.add(rp)
            cands = sorted((x for x in root.rglob('*') if x.is_file()), key=lambda x: str(x.relative_to(root)).lower())
        except Exception:
            return
        for f in cands:
            try:
                rp = f.resolve()
                rel = rp.relative_to(root)
            except (ValueError, OSError):
                continue
            if f.name.lower() in ('result.json', 'verification.json', 'spotcheck.json'):
                continue
            if any(p in excluded_dirs for p in rp.parents):
                continue
            parts = rel.parts[:-1]
            if any(part.startswith('.') or part.lower() in ('__pycache__', 'node_modules', 'output', 'work', 'tmp') for part in parts):
                continue
            if any(re.match(r'(?i)^(gold|answer|answers|expected|solution|solutions|rubric|hidden)', part) for part in parts):
                continue
            if f.suffix.lower() not in TEXT_SUFFIXES and f.suffix.lower() != '.pdf':
                continue
            if f.resolve() == wpath.resolve():
                continue
            if SCAN_SKIP.search(f.stem):
                continue
            key = str(f.resolve()).lower()
            if key in seen_paths:
                continue
            seen_paths.add(key)
            add_path(f)

    for d in scan:
        if d.is_dir():
            scan_dir(d)
    if extra_dir:
        p = Path(extra_dir).resolve()
        if p.is_dir():
            for f in sorted(x for x in p.rglob('*') if x.is_file()):
                if f.suffix.lower() in TEXT_SUFFIXES and f.resolve() != wpath.resolve():
                    add_path(f, forced_id=f.stem)
        else:
            warnings.append('extra_dir not found')
    return docs, {'warnings': warnings, 'missing': missing, 'files': files, 'base': base.name}


def load_all(workorder_path, corpus_dir=None, extra_dir=None, task_md_path=None):
    wpath = Path(workorder_path)
    if not wpath.is_file():
        raise ValueError('workorder not found: ' + wpath.name)
    data = read_json(wpath)
    wo = parse_workorder(data, wpath.name)
    tmd = None
    if task_md_path:
        cand = Path(task_md_path)
        if cand.is_file():
            tmd = cand
    else:
        for name in ('task.md', 'TASK.md'):
            cand = wpath.parent / name
            if cand.is_file():
                tmd = cand
                break
    if tmd is not None and tmd.resolve() != wpath.resolve():
        try:
            apply_task_md(wo, tmd.read_text('utf-8-sig', errors='replace'), tmd.name)
        except Exception as exc:
            wo['task_md_file'] = tmd.name
            wo['task_md_excerpt'] = ''
            wo['task_md_contract_fields'] = []
            wo['task_md_error'] = str(exc)
    docs, meta = load_corpus(wpath, wo, corpus_dir=corpus_dir, extra_dir=extra_dir)
    return wo, docs, meta
