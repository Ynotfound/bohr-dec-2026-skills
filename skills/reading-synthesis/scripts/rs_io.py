"""reading-synthesis: load workorder and corpus documents (stdlib only)."""
import hashlib
import json
import re
from pathlib import Path

TEXT_SUFFIXES = {'.json', '.jsonl', '.txt', '.md', '.markdown'}
SCAN_SKIP = re.compile(r'(gold|annot|answer|expected|workorder|readme|^task(s)?$|^task[-_]|^problem|^instruction|^prompt|^rubric|^case$)', re.I)

DOCID_KEYS = ('source_document_id', 'sourceDocumentId', 'document_id', 'documentId',
              'doc_id', 'docId', 'paper_id', 'paperId', 'id')
PARA_ID_KEYS = ('paragraph_id', 'paragraphId', 'pid', 'para_id', 'paraId', 'label', 'id', 'index')
PAGE_KEYS = ('page', 'page_number', 'page_no', 'pageNum', 'pageNumber', 'page_id', 'pageId', '页码')
TEXT_KEYS = ('text', 'content', 'sentence', 'body', 'passage', 'paragraph_text', 'text_en', 'abstract')
TITLE_KEYS = ('title', 'title_en', 'title_zh', 'name', 'heading')
PATH_KEYS = ('path', 'file', 'filename', 'file_path', 'filePath', 'source_path')
PARA_LIST_KEYS = ('paragraphs', 'passages', 'sentences', 'sections', 'content_blocks')
LIST_KEYS = ('documents', 'corpus', 'papers', 'sources', 'articles', 'studies', 'docs',
             'files', 'inputs', 'corpus_files')
DIR_KEYS = ('corpus_dir', 'corpus_path', 'corpus_directory', 'materials_dir', 'material_dir',
            'input_dir', 'documents_dir', 'papers_dir')
FIELD_LIST_KEYS = ('required_fields', 'fields', 'comparison_fields', 'matrix_fields',
                   'columns', 'dimensions', 'attributes', 'field_groups')
CASE_KEYS = ('case_id', 'caseId', 'task_id', 'taskId', 'case')
TASK_KEYS = ('task', 'question', 'research_question', 'comparison_task', 'prompt',
             'objective', 'instructions', 'instruction', 'description')
CONTRACT_KEYS = ('output_contract', 'outputContract', 'contract', 'required_output',
                 'expected_output', 'output_schema')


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


def load_file(path, forced_id=None):
    path = Path(path)
    suffix = path.suffix.lower()
    stem = path.stem
    if suffix == '.pdf':
        return [{'source_document_id': forced_id or stem, 'title': '', 'study_id': stem,
                 'version': '', 'meta': {}, 'paragraphs': [], 'file': path.name,
                 'notes': [{'code': 'pdf_not_extracted',
                            'message': 'PDF needs text extraction with the environment PDF tool before ingest'}],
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
        raw_text = path.read_text('utf-8-sig', errors='replace')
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
        docs = [{'source_document_id': forced_id or stem, 'title': title, 'study_id': title or stem,
                 'version': '', 'meta': {},
                 'paragraphs': paras, 'notes': notes, 'needs_text': False, 'garbled': garbled}]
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
          'requested_fields': [], 'doc_refs': [], 'dirs': [], 'exchange_rates': {}, 'tolerances': {}}
    meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}
    wo['case_id'] = _pick(data, CASE_KEYS) or _pick(meta, CASE_KEYS) or Path(filename).stem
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
    for d in scan:
        for f in sorted(x for x in d.iterdir() if x.is_file()):
            if f.resolve() == wpath.resolve():
                continue
            if f.suffix.lower() not in TEXT_SUFFIXES and f.suffix.lower() != '.pdf':
                continue
            if d.resolve() == base.resolve() and SCAN_SKIP.search(f.stem):
                continue
            if f.name in files:
                continue
            add_path(f)
    if extra_dir:
        p = Path(extra_dir).resolve()
        if p.is_dir():
            for f in sorted(x for x in p.iterdir() if x.is_file()):
                if f.suffix.lower() in TEXT_SUFFIXES:
                    add_path(f, forced_id=f.stem)
        else:
            warnings.append('extra_dir not found')
    return docs, {'warnings': warnings, 'missing': missing, 'files': files, 'base': base.name}


def load_all(workorder_path, corpus_dir=None, extra_dir=None):
    wpath = Path(workorder_path)
    if not wpath.is_file():
        raise ValueError('workorder not found: ' + wpath.name)
    data = read_json(wpath)
    wo = parse_workorder(data, wpath.name)
    docs, meta = load_corpus(wpath, wo, corpus_dir=corpus_dir, extra_dir=extra_dir)
    return wo, docs, meta
