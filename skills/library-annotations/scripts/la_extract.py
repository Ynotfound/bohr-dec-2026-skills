'''Case adapter: load case.json, documents, pages, metadata, legend and raw annotations.'''
import json
import zlib
from pathlib import Path
from la_common import *


class CaseError(Exception):
    pass


TEXT_EXT = {'.md', '.markdown', '.txt', '.text', '.html', '.htm', '.json', '.csv', '.tsv', '.yaml', '.yml', '.log', '.rst', '.tex'}
DOC_KEYS = ['documents', 'docs', 'files', 'papers', 'materials', 'library', 'corpus', 'items', 'sources']
META_FIELDS = {
    'title': ['title'], 'author': ['author', 'authors', 'creator'], 'year': ['year'],
    'date': ['date', 'created', 'updated', 'published'], 'doc_type': ['doc_type', 'type', 'kind', 'format'],
    'project': ['project', 'program', 'grant'], 'access': ['access', 'permission', 'visibility', 'classification', 'sensitivity'],
    'tags': ['tags', 'keywords', 'labels'], 'version': ['version', 'edition', 'version_label'],
    'doc_group': ['doc_group', 'group', 'series', 'work_id', 'document_group'], 'doi': ['doi'],
    'venue': ['venue', 'journal', 'conference'], 'language': ['language', 'lang'],
}


def load_case(path):
    obj, err = read_json_file(path)
    if err:
        raise CaseError(err)
    if not isinstance(obj, dict):
        raise CaseError('case root must be a JSON object, got ' + type(obj).__name__)
    return obj


def norm_type(raw):
    if raw is None or clean_ws(raw) == '':
        return None, 'missing'
    key = clean_ws(str(raw)).lower().replace('-', '_').replace(' ', '_')
    if key in TYPE_MAP:
        return TYPE_MAP[key], 'mapped'
    return 'other:' + key, 'unknown'


def split_tags(v):
    if v is None:
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            t = clean_ws(x)
            if t and t not in out:
                out.append(t)
        return out
    if isinstance(v, str):
        parts = v.replace('；', ';').replace('，', ',').split(';')
        out = []
        for chunk in parts:
            for t in chunk.split(','):
                t = clean_ws(t)
                if t and t not in out:
                    out.append(t)
        return out
    return [clean_ws(v)]


def read_frontmatter(text):
    if not text.startswith('---'):
        return {}, text
    lines = text.split(NEWLINE)
    end = None
    for i in range(1, min(len(lines), 80)):
        if lines[i].strip() in ('---', '...'):
            end = i
            break
    if end is None:
        return {}, text
    meta = {}
    for ln in lines[1:end]:
        if ':' in ln:
            k, v = ln.split(':', 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in (chr(34), chr(39)):
                v = v[1:-1]
            meta[norm_key(k)] = v
    return meta, NEWLINE.join(lines[end + 1:])


def strip_bullet(s):
    t = clean_ws(s)
    while t:
        if t[0] in '-*+ ':
            t = t[1:].lstrip()
            continue
        if t[0].isdigit():
            j = 0
            while j < len(t) and t[j].isdigit():
                j += 1
            if j + 1 < len(t) and t[j] in '.)' and t[j + 1] == ' ':
                t = t[j + 2:].lstrip()
                continue
        break
    return t.strip().strip('。;；')


def order_blocks(blocks, page_width):
    clean = []
    for idx, b in enumerate(blocks):
        if isinstance(b, str):
            clean.append({'text': b, 'bbox': None, 'column': None, 'col_name': 'unknown', 'order': idx, 'block_id': None})
            continue
        if not isinstance(b, dict):
            clean.append({'text': str(b), 'bbox': None, 'column': None, 'col_name': 'unknown', 'order': idx, 'block_id': None})
            continue
        text = pick(b, ['text', 'content', 'body', 'line', 'lines'], '')
        if isinstance(text, list):
            text = NEWLINE.join(str(x) for x in text)
        bb = parse_bbox(pick(b, ['bbox', 'rect', 'box', 'bounds', 'coords', 'region', 'position']))
        clean.append({'text': str(text), 'bbox': bb, 'column': None, 'col_name': 'unknown', 'order': idx, 'block_id': pick(b, ['id', 'block_id', 'key', 'name'])})
    with_bb = [b for b in clean if b['bbox']]
    if not with_bb:
        return clean
    w = page_width
    if not w:
        w = max(max(b['bbox'][2] for b in with_bb), 1.0)
    half = w / 2.0
    full = []
    rest = []
    for b in clean:
        bb = b['bbox']
        if not bb:
            b['column'] = 0
            b['col_name'] = 'full'
            full.append(b)
            continue
        x0, y0, x1, y1 = bb
        if x0 < half and x1 > half:
            b['column'] = 0
            b['col_name'] = 'full'
            full.append(b)
        elif (x0 + x1) / 2.0 < half:
            b['column'] = 1
            b['col_name'] = 'left'
            rest.append(b)
        else:
            b['column'] = 2
            b['col_name'] = 'right'
            rest.append(b)
    full.sort(key=lambda b: (b['bbox'][1] if b['bbox'] else 0.0, b['order']))
    bands = [[] for _ in range(len(full) + 1)]
    for b in rest:
        idx = 0
        for k, fb in enumerate(full):
            if b['bbox'][1] >= fb['bbox'][1]:
                idx = k + 1
        bands[idx].append(b)
    ordered = []
    for k in range(len(full) + 1):
        band = sorted(bands[k], key=lambda b: (b['column'], b['bbox'][1], b['bbox'][0], b['order']))
        ordered.extend(band)
        if k < len(full):
            ordered.append(full[k])
    return ordered


def build_page(page_no, text, blocks, width, height):
    page = {'page': int(page_no), 'width': width, 'height': height, 'blocks': [], 'text': ''}
    if blocks:
        ordered = order_blocks(blocks, width)
        parts = []
        pos = 0
        for i, b in enumerate(ordered):
            bt = str(b.get('text') or '')
            if i > 0:
                parts.append(NEWLINE + NEWLINE)
                pos += 2
            start = pos
            parts.append(bt)
            pos += len(bt)
            page['blocks'].append({'index': i, 'block_id': b.get('block_id'), 'column': b.get('col_name'), 'bbox': b.get('bbox'), 'start': start, 'end': pos})
        page['text'] = ''.join(parts)
    else:
        page['text'] = str(text or '')
    return page


def parse_doc_pages(obj, content_text):
    pages_raw = pick(obj, ['pages', 'page_texts', 'page_contents'])
    width = pick(obj, ['width', 'page_width'])
    height = pick(obj, ['height', 'page_height'])
    out = []
    if isinstance(pages_raw, dict):
        items = []
        for k, v in pages_raw.items():
            try:
                pn = int(k)
            except Exception:
                pn = len(items) + 1
            items.append((pn, v))
        items.sort(key=lambda t: t[0])
        for pn, v in items:
            if isinstance(v, str):
                out.append(build_page(pn, v, None, width, height))
            elif isinstance(v, dict):
                out.append(build_page(pick(v, ['page', 'page_number', 'page_num', 'number'], pn), pick(v, ['text', 'content', 'body'], ''), pick(v, ['blocks', 'regions', 'segments', 'layout']), pick(v, ['width', 'page_width'], width), pick(v, ['height', 'page_height'], height)))
    elif isinstance(pages_raw, list):
        for i, v in enumerate(pages_raw):
            if isinstance(v, str):
                out.append(build_page(i + 1, v, None, width, height))
            elif isinstance(v, dict):
                pn = pick(v, ['page', 'page_number', 'page_num', 'number', 'index'], i + 1)
                if isinstance(pn, int) and pn == 0:
                    pn = 1
                out.append(build_page(pn, pick(v, ['text', 'content', 'body'], ''), pick(v, ['blocks', 'regions', 'segments', 'layout']), pick(v, ['width', 'page_width'], width), pick(v, ['height', 'page_height'], height)))
    elif content_text is not None:
        for pn, txt in split_pages(content_text):
            out.append(build_page(pn, txt, None, width, height))
    return out


def looks_text(raw):
    if bytes(1) in raw[:4096]:
        return False
    try:
        raw.decode('utf8')
        return True
    except UnicodeDecodeError:
        return False


def pdf_literal_strings(stream):
    out = []
    cur = []
    i = 0
    n = len(stream)
    while i < n:
        c = stream[i]
        if c == 40:
            i += 1
            buf = []
            depth = 1
            while i < n and depth > 0:
                c2 = stream[i]
                if c2 == 92 and i + 1 < n:
                    nxt = stream[i + 1]
                    if nxt in (110, 114, 116):
                        buf.append(32)
                    elif nxt in (40, 41, 92):
                        buf.append(nxt)
                    else:
                        buf.append(nxt)
                    i += 2
                    continue
                if c2 == 40:
                    depth += 1
                elif c2 == 41:
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                buf.append(c2)
                i += 1
            cur.append(bytes(buf).decode('latin-1'))
        elif c == 84 and i + 1 < n and stream[i + 1] in (106, 74, 100, 68, 42, 109):
            if cur:
                out.append(''.join(cur))
                cur = []
            if stream[i + 1] in (100, 68, 42):
                out.append(NEWLINE)
            i += 2
        else:
            i += 1
    if cur:
        out.append(''.join(cur))
    return ''.join(out)


def pdf_text_fallback(raw):
    texts = []
    parts = raw.split(b'stream')
    for part in parts[1:]:
        if b'endstream' not in part:
            continue
        data = part.split(b'endstream', 1)[0]
        if data.startswith(bytes([13, 10])):
            data = data[2:]
        elif data.startswith(bytes([10])):
            data = data[1:]
        if data.endswith(bytes([13, 10])):
            data = data[:-2]
        elif data.endswith(bytes([10])):
            data = data[:-1]
        body = None
        if b'Tj' in data or b'TJ' in data:
            body = data
        if body is None:
            try:
                dec = zlib.decompress(data)
                if b'Tj' in dec or b'TJ' in dec:
                    body = dec
            except Exception:
                body = None
        if body is None:
            continue
        piece = pdf_literal_strings(body)
        if piece.strip():
            texts.append(clean_ws(piece))
    return NEWLINE.join(texts)


def ext_of(path):
    p = str(path or '')
    k = p.rfind('.')
    return p[k:].lower() if k >= 0 else ''


def doc_type_from_ext(path):
    e = ext_of(path)
    return {'.md': 'markdown', '.markdown': 'markdown', '.txt': 'text', '.text': 'text', '.html': 'html', '.htm': 'html', '.pdf': 'pdf', '.json': 'json', '.csv': 'csv', '.docx': 'docx', '.doc': 'doc'}.get(e, e.lstrip('.') or 'unknown')


META_RANK = {'inferred_heading': 0, 'inferred_ext': 0, 'frontmatter': 1, 'doc_metadata': 1, 'doc_fields': 2, 'metadata_table': 3}
REF_KEYS = {'file', 'file_id', 'doc', 'doc_id', 'document', 'id', 'path', 'name', 'filename'}


def parse_legend(case):
    raw = pick(case, ['legend', 'color_legend', 'colour_legend', 'colors', 'color_meanings', 'palette'])
    colors = {}
    types = {}
    if isinstance(raw, dict):
        inner = pick(raw, ['colors', 'colours', 'color', 'palette'])
        src = inner if isinstance(inner, dict) else raw
        for k, v in src.items():
            kk = norm_key(k)
            if kk in ('types', 'type_legend', 'type_meanings'):
                continue
            name = COLOR_SYNONYMS.get(kk, kk)
            meaning = v
            if isinstance(v, dict):
                meaning = pick(v, ['meaning', 'description', 'label', 'note', 'text', 'semantics'])
            if meaning is not None and name in COLOR_HEX:
                colors[name] = clean_ws(meaning)
        tmap = pick(raw, ['types', 'type_legend', 'type_meanings'])
        if isinstance(tmap, dict):
            for k, v in tmap.items():
                meaning = v if not isinstance(v, dict) else pick(v, ['meaning', 'description', 'label', 'note', 'semantics'])
                if meaning is not None:
                    types[norm_key(k)] = clean_ws(meaning)
    t2 = pick(case, ['type_legend', 'type_meanings'])
    if isinstance(t2, dict):
        for k, v in t2.items():
            meaning = v if not isinstance(v, dict) else pick(v, ['meaning', 'description', 'label', 'note', 'semantics'])
            if meaning is not None:
                types[norm_key(k)] = clean_ws(meaning)
    return colors, types


def parse_entities(case):
    raw = pick(case, ['entities', 'entity_lexicon', 'glossary', 'entity_dictionary'])
    out = []
    seen = set()
    if isinstance(raw, dict):
        for k, v in raw.items():
            name = str(k).strip()
            aliases = [name] + split_tags(v)
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                out.append({'canonical': name, 'aliases': aliases})
    elif isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                name = item.strip()
                aliases = [name]
            elif isinstance(item, dict):
                nm = pick(item, ['canonical', 'name', 'term', 'label'])
                if not nm:
                    continue
                name = str(nm).strip()
                aliases = [name] + [str(a).strip() for a in as_list(pick(item, ['aliases', 'variants', 'synonyms'])) if str(a).strip()]
            else:
                continue
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                out.append({'canonical': name, 'aliases': aliases})
    return out


def build_doc_lookup(docs):
    idx = {}
    for d in docs:
        for k in [d['id'], d['path'], d['name'], d['stem']]:
            if k:
                idx.setdefault(str(k).lower(), []).append(d['id'])
    return idx


def resolve_doc_ref(docs, lookup, ref):
    if ref is None:
        return None, 'empty'
    s = clean_ws(str(ref))
    s = s.strip('.,;:。；：')
    cands = [s]
    if chr(92) in s:
        cands.append(s.replace(chr(92), '/'))
    for c in cands:
        ids = lookup.get(c.lower())
        if ids:
            uniq = sorted(set(ids))
            if len(uniq) == 1:
                return uniq[0], 'exact'
            return uniq[0], 'ambiguous:' + ','.join(uniq)
    for c in cands:
        low = c.lower()
        base = low.replace(chr(92), '/').split('/')[-1]
        hits = sorted({d['id'] for d in docs if d['path'].lower().endswith(low) or d['name'].lower() == base})
        if len(hits) == 1:
            return hits[0], 'suffix'
        if len(hits) > 1:
            return hits[0], 'ambiguous:' + ','.join(hits)
    return None, 'not_found'


def extract_docs(case, case_dir):
    raw_items = None
    for key in DOC_KEYS:
        v = pick(case, [key])
        if v:
            raw_items = v
            break
    if raw_items is None:
        return [], []
    items = []
    if isinstance(raw_items, dict):
        if any(pick(raw_items, [k]) is not None for k in ['path', 'file', 'content', 'pages', 'text']):
            items = [(None, raw_items)]
        else:
            for k, v in raw_items.items():
                if isinstance(v, dict):
                    items.append((k, v))
                elif isinstance(v, str):
                    items.append((k, {'content': v}))
    elif isinstance(raw_items, list):
        for it in raw_items:
            if isinstance(it, str):
                items.append((None, {'path': it}))
            elif isinstance(it, dict):
                items.append((None, it))
    warnings = []
    docs = []
    used_ids = set()
    for idx, (key_id, obj) in enumerate(items):
        gen_flag = False
        did = pick(obj, ['id', 'doc_id', 'file_id', 'key', 'doc'], key_id)
        if did is None:
            did = 'D%02d' % (idx + 1)
            gen_flag = True
        did = str(did)
        base_did = did
        k = 2
        while did in used_ids:
            did = base_did + '_' + str(k)
            k += 1
        used_ids.add(did)
        path = pick(obj, ['path', 'file', 'filename', 'name', 'location', 'relpath', 'filepath'], '')
        path = str(path) if path else ''
        name = path.replace(chr(92), '/').split('/')[-1] if path else did
        stem = name.rsplit('.', 1)[0] if '.' in name else name
        flags = []
        if gen_flag:
            flags.append('generated_doc_id')
        if did != base_did:
            flags.append('duplicate_doc_id_renamed')
            warnings.append({'code': 'duplicate_doc_id', 'doc_id': did, 'detail': 'duplicate document id renamed from ' + base_did})
        content_inline = pick(obj, ['content', 'text', 'body', 'markdown', 'raw_text', 'html'])
        pages_raw = pick(obj, ['pages', 'page_texts', 'page_contents'])
        fm = {}
        pages = []
        raw_sha = None
        origin = 'missing'
        content_available = False
        body_text = None
        dtype_hint = str(pick(obj, ['doc_type', 'type', 'format', 'kind'], '') or '').lower()
        is_html = dtype_hint in ('html', 'web', 'webpage', 'clip', 'web_clip') or ext_of(path) in ('.html', '.htm')
        if pages_raw is not None:
            pages = parse_doc_pages(obj, None)
            body_text = NEWLINE.join(p['text'] for p in pages)
            origin = 'inline_pages'
            content_available = len(pages) > 0
            raw_sha = sha256_text(json.dumps(pages_raw, ensure_ascii=False, sort_keys=True))
        elif isinstance(content_inline, str):
            body_text = content_inline
            origin = 'inline'
            raw_sha = sha256_text(content_inline)
            content_available = True
        elif path:
            disk = Path(case_dir) / path
            if disk.is_file():
                raw = disk.read_bytes()
                raw_sha = sha256_bytes(raw)
                e = ext_of(path)
                if e in TEXT_EXT or looks_text(raw):
                    try:
                        body_text = raw.decode('utf-8-sig')
                    except UnicodeDecodeError:
                        body_text = raw.decode('utf-8', errors='replace')
                    origin = 'disk'
                    content_available = True
                elif e == '.pdf':
                    txt2 = pdf_text_fallback(raw)
                    if txt2.strip():
                        body_text = txt2
                        origin = 'disk_pdf_best_effort'
                        content_available = True
                        flags.append('pdf_best_effort_text')
                    else:
                        origin = 'disk_binary'
                        flags.append('pdf_text_unavailable')
                else:
                    origin = 'disk_binary'
                    flags.append('binary_content_unsupported')
            else:
                origin = 'missing'
                flags.append('missing_file')
        else:
            flags.append('no_content_no_path')
        if body_text is not None:
            if body_text.lstrip().lower().startswith(('<!doctype', '<html', '<body')):
                is_html = True
            if is_html:
                body_text = html_to_text(body_text)
            fm, body2 = read_frontmatter(body_text)
            if pages_raw is None:
                pages = parse_doc_pages(obj, body2)
        meta = {}
        msrc = {}

        def putm(kk, vv, src):
            if vv is None or vv == '' or vv == []:
                return
            r = META_RANK.get(src, 1)
            if kk not in meta or r >= META_RANK.get(msrc.get(kk), 0):
                meta[kk] = vv
                msrc[kk] = src

        if dtype_hint:
            putm('doc_type', clean_ws(dtype_hint), 'doc_fields')
        elif path:
            putm('doc_type', doc_type_from_ext(path), 'inferred_ext')
        title_inf = None
        for p in pages:
            for ln in p['text'].split(NEWLINE):
                s = ln.strip()
                if s:
                    title_inf = s.lstrip('#').strip()
                    break
            if title_inf:
                break
        if title_inf:
            putm('title', truncate(title_inf, 160), 'inferred_heading')
        for kk, vv in fm.items():
            nk = norm_key(kk)
            if nk in ('tags', 'keywords', 'labels'):
                putm('tags', split_tags(vv), 'frontmatter')
            else:
                putm(nk, vv, 'frontmatter')
        for canon, aliases in META_FIELDS.items():
            if canon == 'doc_type':
                continue
            vv = pick(obj, aliases)
            if vv is not None:
                if canon == 'tags':
                    vv = split_tags(vv)
                putm(canon, vv, 'doc_fields')
        mm = pick(obj, ['metadata', 'meta'])
        if isinstance(mm, dict):
            for kk, vv in mm.items():
                nk = norm_key(kk)
                if nk in ('keywords', 'labels'):
                    nk = 'tags'
                if nk == 'tags':
                    vv = split_tags(vv)
                putm(nk, vv, 'doc_metadata')
        declared = pick(obj, ['declared_sha256', 'sha256', 'content_sha256', 'expected_sha256'])
        hash_status = 'not_declared'
        if declared:
            if raw_sha is None:
                hash_status = 'unverifiable'
                flags.append('hash_unverifiable')
            elif str(declared).lower() == raw_sha.lower():
                hash_status = 'ok'
            else:
                hash_status = 'mismatch'
                flags.append('hash_mismatch')
        emb = []
        for ek in ['annotations', 'highlights', 'marks']:
            ev = pick(obj, [ek])
            if isinstance(ev, list):
                for j, it in enumerate(ev):
                    if isinstance(it, dict):
                        emb.append((ek + '[' + str(j) + ']', it, did))
                    elif isinstance(it, str):
                        emb.append((ek + '[' + str(j) + ']', {'text': it}, did))
        docs.append({
            'id': did, 'path': path, 'name': name, 'stem': stem, 'doc_type': meta.get('doc_type', doc_type_from_ext(path)),
            'sha256': raw_sha, 'declared_sha256': str(declared) if declared else None, 'hash_status': hash_status,
            'content_origin': origin, 'content_available': content_available, 'page_count': len(pages), 'pages': pages, 'flags': flags,
            'meta': meta, 'meta_sources': msrc, 'access': str(meta.get('access') or 'unspecified'),
            'version': meta.get('version') or pick(obj, ['version', 'edition', 'version_label', 'revision']),
            'group_hint': meta.get('doc_group') or pick(obj, ['doc_group', 'group', 'series', 'work_id']),
            'supersedes_field': as_list(pick(obj, ['supersedes', 'replaces', 'previous', 'prev', 'previous_version'])),
            'alias_of_field': pick(obj, ['alias_of', 'copy_of', 'duplicate_of']),
            'embedded_annotations': emb,
        })
    lookup = build_doc_lookup(docs)
    by_id = {d['id']: d for d in docs}
    meta_rows = pick(case, ['metadata', 'metadata_table', 'doc_metadata'], []) or []
    for row in as_list(meta_rows):
        if not isinstance(row, dict):
            continue
        ref = pick(row, ['file', 'file_id', 'doc', 'doc_id', 'document', 'id', 'path', 'name', 'filename'])
        if ref is None:
            continue
        target, status = resolve_doc_ref(docs, lookup, ref)
        if target is None:
            warnings.append({'code': 'metadata_orphan', 'detail': 'metadata row references unknown document: ' + str(ref)})
            continue
        d = by_id[target]
        if status.startswith('ambiguous'):
            warnings.append({'code': 'metadata_ref_ambiguous', 'detail': 'metadata reference ' + str(ref) + ' resolved to ' + target})
        for kk, vv in row.items():
            nk = norm_key(kk)
            if nk in REF_KEYS and str(vv) == str(ref):
                continue
            canon = None
            for c, aliases in META_FIELDS.items():
                if nk == c or nk in aliases:
                    canon = c
                    break
            key = canon or nk
            val = vv
            if key == 'tags':
                val = split_tags(vv)
            if val is None or val == '' or val == []:
                continue
            d['meta'][key] = val
            d['meta_sources'][key] = 'metadata_table'
        d['access'] = str(d['meta'].get('access') or d['access'])
    return docs, warnings


ANN_KEYS = ['annotations', 'highlights', 'marks', 'markup', 'reading_annotations', 'clippings', 'clips', 'excerpts', 'margin_notes', 'handwritten', 'reader_marks', 'comments']


def normalize_color(raw):
    if raw is None or clean_ws(raw) == '':
        return None, None, True
    s = clean_ws(str(raw)).lower()
    if s in COLOR_SYNONYMS:
        n = COLOR_SYNONYMS[s]
        return n, COLOR_HEX[n], True
    k = s.replace(' ', '_').replace('-', '_')
    if k in COLOR_SYNONYMS:
        n = COLOR_SYNONYMS[k]
        return n, COLOR_HEX[n], True
    hexv = None
    if s.startswith('#'):
        hexv = s
    elif len(s) in (3, 6) and all(c in '0123456789abcdef' for c in s):
        hexv = '#' + s
    if hexv and len(hexv) in (4, 7) and all(c in '0123456789abcdef' for c in hexv[1:]):
        if len(hexv) == 4:
            hexv = '#' + hexv[1] * 2 + hexv[2] * 2 + hexv[3] * 2
        r = int(hexv[1:3], 16)
        g = int(hexv[3:5], 16)
        b = int(hexv[5:7], 16)
        best = None
        bd = None
        for n, h in COLOR_HEX.items():
            rr = int(h[1:3], 16)
            gg = int(h[3:5], 16)
            bb = int(h[5:7], 16)
            dist = ((r - rr) ** 2 + (g - gg) ** 2 + (b - bb) ** 2) ** 0.5
            if bd is None or dist < bd:
                bd = dist
                best = n
        if bd is not None and bd <= 70.0:
            return best, hexv, True
        return hexv, hexv, False
    return s, None, False


def normalize_date(raw):
    if raw is None:
        return None
    s = clean_ws(str(raw))
    if len(s) >= 10 and s[4] == '-' and s[7] == '-' and s[:4].isdigit() and s[5:7].isdigit() and s[8:10].isdigit():
        return s[:10]
    return s


def normalize_annotation(raw, origin, default_doc, idx, docs, lookup, legend_colors, legend_types):
    flags = []
    aid = pick(raw, ['id', 'annotation_id', 'aid', 'key', 'uid', 'mark_id'])
    if aid is None:
        aid = 'A%03d' % (idx + 1)
        flags.append('generated_annotation_id')
    aid = str(aid)
    doc_ref = pick(raw, ['doc', 'document', 'doc_id', 'document_id', 'file', 'file_id', 'source_document', 'paper', 'paper_id', 'file_path'])
    doc_id = default_doc
    doc_status = 'embedded' if default_doc else 'missing'
    if doc_ref is not None:
        doc_id, doc_status = resolve_doc_ref(docs, lookup, doc_ref)
        if doc_id is None:
            flags.append('unknown_doc')
    elif doc_id is None:
        if len(docs) == 1:
            doc_id = docs[0]['id']
            doc_status = 'inferred_single_doc'
            flags.append('doc_inferred')
        else:
            flags.append('missing_doc_ref')
    raw_type = pick(raw, ['type', 'kind', 'annotation_type', 'mark_type', 'mode'])
    canon_type, type_status = norm_type(raw_type)
    if type_status == 'missing':
        if pick(raw, ['ocr_confidence', 'confidence', 'ocr_score', 'ink', 'stroke', 'handwriting']) is not None:
            canon_type = 'handwritten'
        elif pick(raw, ['url', 'source_url', 'href', 'selector', 'site']) is not None:
            canon_type = 'web_clip'
        else:
            q0 = pick(raw, ['quote', 'selected_text', 'excerpt', 'selected', 'snippet', 'span_text', 'anchor_quote', 'anchored_text', 'anchored_quote', 'source_text'])
            c0 = pick(raw, ['comment', 'note', 'remark', 'memo', 'comment_text', 'annotation', 'body', 'message'])
            if q0 is not None:
                canon_type = 'highlight' if pick(raw, ['color', 'colour', 'color_hex', 'colour_hex', 'hex', 'highlight_color']) is not None else 'margin_note'
            elif c0 is not None:
                canon_type = 'margin_note'
            else:
                canon_type = 'other:unspecified'
        type_status = 'inferred'
        flags.append('type_inferred')
    elif type_status == 'unknown':
        flags.append('unknown_annotation_type')
    raw_color = pick(raw, ['color', 'colour', 'color_hex', 'colour_hex', 'hex', 'highlight_color', 'color_name'])
    color_name, color_hex, color_known = normalize_color(raw_color)
    if raw_color is not None and not color_known:
        flags.append('unknown_color')
    meaning = None
    meaning_source = 'none'
    ann_meaning = pick(raw, ['meaning', 'color_meaning', 'legend_label', 'semantic'])
    if isinstance(ann_meaning, str) and clean_ws(ann_meaning):
        meaning = clean_ws(ann_meaning)
        meaning_source = 'annotation'
    elif color_name and color_name in legend_colors:
        meaning = legend_colors[color_name]
        meaning_source = 'legend_color'
    elif color_known and color_name and color_name in DEFAULT_COLOR_MEANINGS:
        meaning = DEFAULT_COLOR_MEANINGS[color_name]
        meaning_source = 'default_color'
    q_field = pick(raw, ['quote', 'selected_text', 'excerpt', 'selected', 'snippet', 'span_text', 'anchor_quote', 'anchored_text', 'anchored_quote', 'source_text'])
    body_field = pick(raw, ['comment', 'note', 'remark', 'memo', 'comment_text', 'annotation', 'body', 'message'])
    text_field = pick(raw, ['text', 'content', 'value', 'quote_text'])
    if canon_type == 'margin_note':
        quote_v = q_field
        comment_v = body_field if body_field is not None else text_field
        if quote_v is not None and comment_v is not None and clean_ws(str(quote_v)) == clean_ws(str(comment_v)):
            comment_v = ''
    elif canon_type == 'handwritten':
        quote_v = q_field if q_field is not None else text_field
        comment_v = body_field
    else:
        quote_v = q_field if q_field is not None else text_field
        comment_v = body_field
        if comment_v is None and canon_type == 'web_clip':
            comment_v = pick(raw, ['caption', 'title', 'summary'])
    quote_raw = html.unescape(str(quote_v)).strip() if quote_v is not None else None
    if quote_raw == '':
        quote_raw = None
    comment = clean_ws(html.unescape(str(comment_v))) if comment_v is not None else ''
    pg_raw = pick(raw, ['page', 'page_number', 'page_num', 'pageno', 'page_no'])
    pg_idx = pick(raw, ['page_index', 'page_idx', 'page0', 'zero_based_page'])
    page_basis = 'declared'
    page_claim = None
    if isinstance(pg_raw, bool):
        pg_raw = None
    if isinstance(pg_raw, (int, float)):
        page_claim = int(pg_raw)
        if page_claim == 0:
            page_claim = 1
            page_basis = 'zero_based_detected'
            flags.append('page_zero_shifted')
    elif isinstance(pg_raw, str) and pg_raw.strip().isdigit():
        page_claim = int(pg_raw.strip())
        if page_claim == 0:
            page_claim = 1
            page_basis = 'zero_based_detected'
            flags.append('page_zero_shifted')
    if page_claim is None and pg_idx is not None and not isinstance(pg_idx, bool):
        try:
            page_claim = int(pg_idx) + 1
            page_basis = 'zero_indexed'
        except Exception:
            page_claim = None
    offset_claim = pick(raw, ['char_start', 'start', 'offset', 'char_offset', 'start_offset'])
    try:
        offset_claim = int(offset_claim) if offset_claim is not None and not isinstance(offset_claim, (bool, str)) else None
    except Exception:
        offset_claim = None
    bbox = parse_bbox(pick(raw, ['bbox', 'rect', 'rects', 'position', 'coords', 'bounds', 'box', 'area']))
    ocr_conf = pick(raw, ['ocr_confidence', 'confidence', 'ocr_score'])
    try:
        ocr_conf = float(ocr_conf)
        if ocr_conf > 1.0:
            ocr_conf = ocr_conf / 100.0
        ocr_conf = max(0.0, min(1.0, ocr_conf))
    except Exception:
        ocr_conf = None
    if ocr_conf is not None and ocr_conf < 0.5:
        flags.append('low_ocr_confidence')
    tags = split_tags(pick(raw, ['tags', 'labels', 'keywords']))
    declared_entities = split_tags(pick(raw, ['entities', 'entity', 'terms']))
    ver = pick(raw, ['version', 'edition', 'version_label', 'doc_version'])
    return {
        'id': aid, 'doc_id': doc_id, 'doc_ref': str(doc_ref) if doc_ref is not None else None, 'doc_status': doc_status,
        'type_raw': str(raw_type) if raw_type is not None else None, 'type': canon_type, 'type_status': type_status,
        'color_raw': str(raw_color) if raw_color is not None else None, 'color_name': color_name, 'color_hex': color_hex, 'color_known': color_known,
        'meaning': meaning, 'meaning_source': meaning_source, 'quote_raw': quote_raw, 'comment': comment,
        'page_claim': page_claim, 'page_basis': page_basis, 'offset_claim': offset_claim, 'bbox': bbox,
        'tags': tags, 'declared_entities': declared_entities,
        'author': pick(raw, ['author', 'annotator', 'by', 'user', 'creator']),
        'date': normalize_date(pick(raw, ['date', 'created', 'created_at', 'modified', 'timestamp', 'added'])),
        'ocr_confidence': ocr_conf, 'version_label': str(ver) if ver is not None else None,
        'source_url': pick(raw, ['url', 'source_url', 'href', 'link']),
        'origin': origin, 'index': idx, 'flags': flags,
    }


def is_annotation_like(d):
    if not isinstance(d, dict):
        return False
    if pick(d, ['claim', 'statement', 'evidence_quote', 'evidence']) is not None and pick(d, ['quote', 'selected_text', 'excerpt']) is None:
        return False
    return pick(d, ['doc', 'document', 'doc_id', 'file', 'file_id', 'source_document', 'page', 'page_number', 'type', 'kind', 'annotation_type', 'color', 'quote', 'selected_text', 'comment']) is not None


def extract_annotations(case, docs, lookup, legend_colors, legend_types):
    raw_list = []
    for key in ANN_KEYS:
        v = pick(case, [key])
        if isinstance(v, list):
            for j, it in enumerate(v):
                if isinstance(it, dict):
                    raw_list.append((key + '[' + str(j) + ']', it, None))
                elif isinstance(it, str) and it.strip():
                    raw_list.append((key + '[' + str(j) + ']', {'text': it, 'type': key}, None))
        elif isinstance(v, dict):
            for k2, it in v.items():
                if isinstance(it, dict):
                    raw_list.append((key + '.' + str(k2), it, None))
    for kw in ['notes', 'reading_notes', 'reader_notes']:
        v = pick(case, [kw])
        if isinstance(v, list):
            for j, it in enumerate(v):
                if is_annotation_like(it) and pick(it, ['claim', 'statement', 'evidence_quote']) is None:
                    raw_list.append((kw + '[' + str(j) + ']', it, None))
    for d in docs:
        for origin, it, did in d.get('embedded_annotations', []):
            raw_list.append(('doc:' + d['id'] + '.' + origin, it, did))
    out = []
    used = set()
    warnings = []
    for idx, (origin, raw, default_doc) in enumerate(raw_list):
        ann = normalize_annotation(raw, origin, default_doc, idx, docs, lookup, legend_colors, legend_types)
        base = ann['id']
        k = 2
        while ann['id'] in used:
            ann['id'] = base + '_dup' + str(k)
            k += 1
        if ann['id'] != base:
            ann['flags'].append('duplicate_annotation_id_renamed')
            warnings.append({'code': 'duplicate_annotation_id', 'annotation_id': ann['id'], 'detail': 'duplicate annotation id renamed from ' + base})
        used.add(ann['id'])
        out.append(ann)
    return out, warnings


REL_PATTERNS = [
    ('replaces', re.compile('^(.+?) (?:replaces|supersedes|obsoletes) (.+)$', re.I)),
    ('replaces', re.compile('^(.+?) is (?:a |the )?(?:new|updated|revised|latest) version of (.+)$', re.I)),
    ('replaces', re.compile('^(.+?) updates (.+)$', re.I)),
    ('replaced_by', re.compile('^(.+?) is (?:replaced|superseded|obsoleted) by (.+)$', re.I)),
    ('alias', re.compile('^(.+?) (?:is )?(?:a )?(?:copy|duplicate|alias|backup) (?:of )?(.+)$', re.I)),
    ('replaces_cn', re.compile('^(.+?)(?:替代|取代|替换|更新了)(.+)$')),
    ('replaces_cn', re.compile('^(.+?)是(.+?)的(?:新版本|修订版|更新版本|新版|终版|最终版)$')),
    ('replaced_by_cn', re.compile('^(.+?)被(.+?)(?:替代|取代|替换)$')),
    ('alias_cn', re.compile('^(.+?)是(.+?)的(?:副本|拷贝|复制件|备份)$')),
]


def clean_ref_name(s):
    t = clean_ws(str(s or ''))
    t = t.strip().strip('。;；,.')
    for q in (chr(96), chr(34), chr(39), '「', '」'):
        if len(t) >= 2 and t[0] == q and t[-1] == q:
            t = t[1:-1].strip()
    return t


def parse_version_note_text(text):
    out = []
    raw = str(text or '')
    chunks = []
    for line in raw.split(NEWLINE):
        for part in line.replace('；', ';').split(';'):
            s = strip_bullet(part)
            if s:
                chunks.append(s)
    for s in chunks:
        matched = False
        for rel, rx in REL_PATTERNS:
            m = rx.match(s)
            if not m:
                continue
            a = clean_ref_name(m.group(1))
            b = clean_ref_name(m.group(2))
            if not a or not b:
                continue
            if rel in ('replaces', 'replaces_cn'):
                out.append({'relation': 'replaces', 'new': a, 'old': b, 'text': s})
            elif rel in ('replaced_by', 'replaced_by_cn'):
                out.append({'relation': 'replaces', 'new': b, 'old': a, 'text': s})
            elif rel in ('alias', 'alias_cn'):
                out.append({'relation': 'alias', 'alias': a, 'target': b, 'text': s})
            matched = True
            break
        if not matched:
            out.append({'relation': 'unparsed', 'text': s})
    return out


def parse_version_note_dict(d):
    rel = str(pick(d, ['relation', 'type', 'kind'], '') or '').lower()
    new = pick(d, ['new', 'newer', 'a', 'source', 'new_file'])
    old = pick(d, ['old', 'older', 'b', 'previous', 'old_file', 'replaces', 'supersedes'])
    alias = pick(d, ['alias', 'copy', 'duplicate'])
    target = pick(d, ['target', 'canonical', 'of', 'original', 'primary'])
    out = []
    if rel in ('alias', 'copy', 'duplicate') and alias and target:
        out.append({'relation': 'alias', 'alias': str(alias), 'target': str(target), 'text': None})
    if alias and target and rel not in ('alias', 'copy', 'duplicate') and not new:
        out.append({'relation': 'alias', 'alias': str(alias), 'target': str(target), 'text': None})
    if new and old:
        out.append({'relation': 'replaces', 'new': str(new), 'old': str(old), 'text': None})
    elif old and pick(d, ['file', 'new_file_id', 'doc']) is not None and pick(d, ['replaces', 'supersedes']) is not None:
        out.append({'relation': 'replaces', 'new': str(pick(d, ['file', 'new_file_id', 'doc'])), 'old': str(old), 'text': None})
    txt = pick(d, ['text', 'note', 'message', 'description'])
    if not out and isinstance(txt, str):
        out.extend(parse_version_note_text(txt))
    return out


def collect_version_notes(case):
    out = []
    for key in ['version_notes', 'admin_notes', 'revision_notes', 'provenance_notes', 'document_notes', 'catalog_notes', 'version_history']:
        v = pick(case, [key])
        for it in as_list(v):
            if isinstance(it, str) and it.strip():
                out.append({'kind': 'text', 'text': it, 'origin': key})
            elif isinstance(it, dict):
                out.append({'kind': 'dict', 'data': it, 'origin': key})
    v = pick(case, ['notes'])
    for it in as_list(v):
        if isinstance(it, str) and it.strip():
            out.append({'kind': 'text', 'text': it, 'origin': 'notes'})
        elif isinstance(it, dict) and pick(it, ['replaces', 'supersedes', 'new', 'old', 'alias', 'target', 'relation']) is not None:
            out.append({'kind': 'dict', 'data': it, 'origin': 'notes'})
    return out


def collect_aliases(case):
    raw = pick(case, ['aliases', 'file_aliases', 'duplicate_files'])
    out = []
    if isinstance(raw, dict):
        for a, t in raw.items():
            out.append({'alias': str(a), 'target': str(t), 'origin': 'aliases'})
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                a = pick(it, ['alias', 'file', 'name', 'copy', 'duplicate'])
                t = pick(it, ['target', 'canonical', 'of', 'original', 'primary'])
                if a and t:
                    out.append({'alias': str(a), 'target': str(t), 'origin': 'aliases'})
    return out


def extract_prior_state(case):
    raw = pick(case, ['prior_state', 'prior_progress', 'previous_state', 'progress', 'state'])
    out = []
    for it in as_list(raw):
        if isinstance(it, dict):
            ann_ref = pick(it, ['annotation', 'annotation_id'])
            doc_ref = pick(it, ['doc', 'document', 'file', 'file_id', 'doc_id'])
            ref = ann_ref if ann_ref is not None else doc_ref
            if ref is None:
                ref = pick(it, ['item', 'target', 'id', 'name'])
            status = pick(it, ['status', 'state', 'stage'], 'unknown')
            kind = 'annotation' if ann_ref is not None else ('doc' if doc_ref is not None else 'item')
            out.append({'kind': kind, 'ref': str(ref) if ref is not None else None, 'status': str(status), 'note': pick(it, ['note', 'detail', 'comment'])})
        elif isinstance(it, str):
            out.append({'kind': 'item', 'ref': it, 'status': 'unknown', 'note': None})
    return out


def extract_operations(case):
    raw = pick(case, ['operations', 'ops', 'actions', 'tasks'])
    out = []
    for i, it in enumerate(as_list(raw)):
        if isinstance(it, str):
            out.append({'op': it.strip(), 'args': {}, 'index': i})
        elif isinstance(it, dict):
            op = pick(it, ['op', 'operation', 'action', 'name', 'type'], 'unknown')
            args = pick(it, ['args', 'arguments', 'params', 'parameters', 'input'], {})
            out.append({'op': str(op), 'args': args if isinstance(args, dict) else {'value': args}, 'index': i})
    return out


def extract_queries(case):
    raw = None
    for key in ['queries', 'questions', 'searches', 'search_queries', 'information_needs', 'asks']:
        v = pick(case, [key])
        if v:
            raw = v
            break
    out = []
    for i, it in enumerate(as_list(raw)):
        if isinstance(it, str):
            out.append({'id': 'Q%02d' % (i + 1), 'query': it, 'kind': None, 'filters': {}})
        elif isinstance(it, dict):
            qid = pick(it, ['id', 'qid', 'query_id', 'key'], 'Q%02d' % (i + 1))
            qtext = pick(it, ['query', 'text', 'question', 'q', 'prompt', 'ask', 'statement'], '')
            kind = pick(it, ['kind', 'type', 'intent', 'category'])
            filters = pick(it, ['filters', 'filter', 'criteria'], {})
            f2 = dict(filters) if isinstance(filters, dict) else {}
            for fk in ['tags', 'tag', 'entity', 'entities', 'type', 'annotation_type', 'doc', 'doc_id', 'document', 'category', 'date_from', 'date_to', 'limit', 'author', 'year']:
                vv = pick(it, [fk])
                if vv is not None and fk not in f2:
                    f2[fk] = vv
            out.append({'id': str(qid), 'query': str(qtext), 'kind': str(kind) if kind else None, 'filters': f2})
    return out


def parse_contract(case):
    oc = pick(case, ['output_contract', 'contract', 'output_requirements', 'deliverable_contract', 'result_contract'])
    field_keys = ('fields', 'required_fields', 'keys', 'result_fields', 'top_level_fields', 'required', 'required_sections', 'sections', 'must_include', 'must_have', 'include_fields', 'output_fields', 'expected_fields', 'top_level_keys', 'components')
    fields = None
    extras = {}
    if isinstance(oc, dict):
        for fk in field_keys:
            v = pick(oc, [fk])
            if v is not None:
                fields = v
                break
        for k, v in oc.items():
            if norm_key(k) not in field_keys:
                extras[k] = v
    elif isinstance(oc, list):
        fields = oc
    elif isinstance(oc, str):
        fields = [oc]
    declared = fields is not None
    if isinstance(fields, dict):
        fields = list(fields.keys())
    out = []
    for f in as_list(fields):
        if isinstance(f, str) and f.strip():
            out.append(f.strip())
        elif isinstance(f, dict):
            nm = pick(f, ['name', 'field', 'key', 'id', 'section'])
            if nm:
                out.append(str(nm).strip())
    seen = set()
    uniq = []
    for f in out:
        if f not in seen:
            seen.add(f)
            uniq.append(f)
    return {'fields': uniq, 'declared': declared, 'extras': extras}


def extract_case(case, case_dir):
    docs, doc_warnings = extract_docs(case, case_dir)
    lookup = build_doc_lookup(docs)
    legend_colors, legend_types = parse_legend(case)
    entities = parse_entities(case)
    annotations, ann_warnings = extract_annotations(case, docs, lookup, legend_colors, legend_types)
    contract = parse_contract(case)
    case_id = pick(case, ['case_id', 'id', 'challenge_case_id'], 'unknown-case')
    rules = pick(case, ['rules', 'options', 'config', 'settings'], {})
    return {
        'case_id': str(case_id), 'title': pick(case, ['title', 'name']), 'as_of': pick(case, ['as_of', 'now', 'today']),
        'docs': docs, 'annotations': annotations, 'legend_colors': legend_colors, 'legend_types': legend_types, 'entities': entities,
        'contract': contract, 'queries': extract_queries(case), 'operations': extract_operations(case), 'prior_state': extract_prior_state(case),
        'rules': rules if isinstance(rules, dict) else {}, 'version_notes': collect_version_notes(case), 'aliases': collect_aliases(case),
        'warnings': doc_warnings + ann_warnings, 'case_keys': sorted(str(k) for k in case.keys()),
    }
