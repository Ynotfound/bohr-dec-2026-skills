'''Case adapter: load case.json, documents, pages, metadata, legend and raw annotations.'''
import json
import zlib
from pathlib import Path
from la_common import *


class CaseError(Exception):
    pass


TEXT_EXT = {'.md', '.markdown', '.txt', '.text', '.html', '.htm', '.json', '.csv', '.tsv', '.yaml', '.yml', '.log', '.rst', '.tex'}
OFFICE_EXT = {'.docx', '.xlsx', '.pptx'}
DOC_KEYS = ['documents', 'docs', 'files', 'papers', 'materials', 'library', 'corpus', 'items', 'sources', 'document_inventory', 'document_set', 'materials_list']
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
    s = clean_ws(str(raw))
    key = s.lower().replace('-', '_').replace(' ', '_')
    if key in TYPE_MAP:
        return TYPE_MAP[key], 'mapped'
    trimmed = re.sub(r'[（(].*?[)）]', '', key).strip('_/')
    if trimmed in TYPE_MAP:
        return TYPE_MAP[trimmed], 'mapped'
    for tok in [t for t in re.split(r'[_/]+', trimmed) if t]:
        if tok in TYPE_MAP:
            return TYPE_MAP[tok], 'mapped'
    for zh, canon in (('高亮', 'highlight'), ('下划', 'underline'), ('删除线', 'strikethrough'), ('页边', 'margin_note'), ('旁注', 'margin_note'), ('手写', 'handwritten'), ('剪藏', 'web_clip')):
        if zh in s:
            return canon, 'mapped'
    for sub, canon in (('highlight', 'highlight'), ('underlin', 'underline'), ('strike', 'strikethrough'), ('handwrit', 'handwritten'), ('webclip', 'web_clip'), ('web_clip', 'web_clip'), ('marginnote', 'margin_note'), ('margin_note', 'margin_note'), ('sidenote', 'margin_note'), ('sticky', 'margin_note')):
        if sub in trimmed:
            return canon, 'mapped'
    return 'other:' + key, 'unknown'


def _clean_tag_item(x):
    t = clean_ws(x).strip()
    while len(t) >= 2 and t[0] == t[-1] and t[0] in (chr(34), chr(39)):
        t = t[1:-1].strip()
    t = t.lstrip('#').strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in (chr(34), chr(39)):
        t = t[1:-1].strip()
    return t


def split_tags(v):
    if v is None:
        return []
    if isinstance(v, list):
        out = []
        for x in v:
            items = split_tags(x) if isinstance(x, str) else [_clean_tag_item(x)]
            for t in items:
                if t and t not in out:
                    out.append(t)
        return out
    if isinstance(v, str):
        s = v.strip()
        if len(s) >= 2 and ((s[0] == '[' and s[-1] == ']') or (s[0] == '{' and s[-1] == '}')):
            s = s[1:-1]
        s = s.replace('；', ';').replace('，', ',').replace('、', ',').replace('|', ',').replace(NEWLINE, ',')
        out = []
        for chunk in s.split(';'):
            for t in chunk.split(','):
                t = _clean_tag_item(t)
                if t and t not in out:
                    out.append(t)
        return out
    t = _clean_tag_item(v)
    return [t] if t else []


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
    cur = None
    for ln in lines[1:end]:
        s = ln.strip()
        if not s or s.startswith('#'):
            continue
        if s.startswith('- ') and cur is not None:
            item = s[2:].strip()
            if len(item) >= 2 and item[0] == item[-1] and item[0] in (chr(34), chr(39)):
                item = item[1:-1]
            prev = str(meta.get(cur) or '').strip()
            if item:
                meta[cur] = (prev + ', ' + item) if prev else item
            continue
        if ':' in ln:
            k, v = ln.split(':', 1)
            k = norm_key(k)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in (chr(34), chr(39)):
                v = v[1:-1]
            elif ' #' in v:
                v = v.split(' #', 1)[0].strip()
            if v.startswith('[') and v.endswith(']') and not v[1:-1].strip():
                v = ''
            meta[k] = v
            cur = k
        else:
            cur = None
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
        inner = pick(raw, ['colors', 'colours', 'color', 'palette', 'color_meanings', 'colour_meanings', 'color_legend'])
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
        tmap = pick(raw, ['types', 'type_legend', 'type_meanings', 'annotation_types'])
        if isinstance(tmap, dict):
            for k, v in tmap.items():
                meaning = v if not isinstance(v, dict) else pick(v, ['meaning', 'description', 'label', 'note', 'semantics'])
                if meaning is not None:
                    types[norm_key(k)] = clean_ws(meaning)
    elif isinstance(raw, list):
        for it in raw:
            if not isinstance(it, dict):
                continue
            nm = pick(it, ['color', 'colour', 'name', 'key', 'label'])
            is_type = False
            if nm is None:
                nm = pick(it, ['type', 'annotation_type'])
                is_type = True
            elif pick(it, ['type', 'annotation_type']) is not None and pick(it, ['color', 'colour']) is None:
                is_type = True
            meaning = pick(it, ['meaning', 'description', 'label', 'note', 'text', 'semantics'])
            if nm is None or meaning is None:
                continue
            kk = norm_key(nm)
            if is_type:
                types[kk] = clean_ws(meaning)
            else:
                name = COLOR_SYNONYMS.get(kk, kk)
                if name in COLOR_HEX:
                    colors[name] = clean_ws(meaning)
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
            if isinstance(v, dict):
                extra = []
                for key in ['aliases', 'synonyms', 'variants', 'alt', 'zh', 'name', 'label']:
                    vv = v.get(key)
                    if isinstance(vv, str):
                        extra.append(vv)
                    elif isinstance(vv, (list, tuple)):
                        extra.extend(str(x) for x in vv)
                aliases = [name] + [clean_ws(x) for x in extra if clean_ws(x)]
            else:
                aliases = [name] + split_tags(v)
            aliases = list(dict.fromkeys(aliases))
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
        keys = [d['id'], d['path'], d['name'], d['stem']]
        title = (d.get('meta') or {}).get('title')
        if title:
            keys.append(str(title))
        for k in keys:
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


def _decode_text(raw):
    flags = []
    if raw.startswith(bytes([255, 254])) or raw.startswith(bytes([254, 255])):
        try:
            return raw.decode('utf-16'), ['utf16_decoded']
        except Exception:
            pass
    if len(raw) % 2 == 0 and raw[:512].count(0) > 8:
        try:
            txt = raw.decode('utf-16')
            if txt.strip():
                return txt, ['utf16_decoded']
        except Exception:
            pass
    try:
        return raw.decode('utf-8-sig'), flags
    except UnicodeDecodeError:
        return raw.decode('utf-8', errors='replace'), ['non_utf8_replaced']


def docx_text(raw):
    import io
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        return None
    names = set(zf.namelist())
    parts = ['word/document.xml']
    for nm in sorted(names):
        if re.match(r'^word/(header\d*|footer\d*)\.xml$', nm):
            parts.append(nm)
    chunks = []
    for nm in parts:
        if nm not in names:
            continue
        try:
            root = ET.fromstring(zf.read(nm))
        except Exception:
            continue
        for el in root.iter():
            tag = el.tag.split('}')[-1]
            if tag == 'p':
                txt = ''.join(t.text or '' for t in el.iter() if t.tag.split('}')[-1] == 't')
                if txt.strip():
                    chunks.append(txt.strip())
    return NEWLINE.join(chunks)


def xlsx_text(raw):
    import io
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        return None
    names = set(zf.namelist())
    shared = []
    if 'xl/sharedStrings.xml' in names:
        try:
            root = ET.fromstring(zf.read('xl/sharedStrings.xml'))
            for si in root:
                if si.tag.split('}')[-1] != 'si':
                    continue
                shared.append(''.join(t.text or '' for t in si.iter() if t.tag.split('}')[-1] == 't'))
        except Exception:
            pass
    sheets = sorted(n for n in names if re.match(r'^xl/worksheets/sheet\d*\.xml$', n))
    rows_out = []
    for sn in sheets:
        try:
            root = ET.fromstring(zf.read(sn))
        except Exception:
            continue
        for row in root.iter():
            if row.tag.split('}')[-1] != 'row':
                continue
            cells = []
            for c in row:
                if c.tag.split('}')[-1] != 'c':
                    continue
                t = c.attrib.get('t', '')
                val = None
                for ch in c:
                    tg = ch.tag.split('}')[-1]
                    if tg == 'v' and ch.text is not None:
                        val = ch.text
                    elif tg == 'is':
                        val = ''.join(x.text or '' for x in ch.iter() if x.tag.split('}')[-1] == 't')
                if val is None:
                    continue
                if t == 's':
                    try:
                        val = shared[int(val)]
                    except Exception:
                        val = ''
                cells.append(str(val).strip())
            line = '\t'.join(x for x in cells if x != '')
            if line.strip():
                rows_out.append(line)
    return NEWLINE.join(rows_out) if rows_out else None


def pptx_text(raw):
    import io
    import zipfile
    import xml.etree.ElementTree as ET
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except Exception:
        return None
    slides = []
    for n in zf.namelist():
        m = re.match(r'^ppt/slides/slide(\d+)\.xml$', n)
        if m:
            slides.append((int(m.group(1)), n))
    chunks = []
    for num, sn in sorted(slides):
        try:
            root = ET.fromstring(zf.read(sn))
        except Exception:
            continue
        texts = [t.text or '' for t in root.iter() if t.tag.split('}')[-1] == 't']
        joined = ' '.join(x.strip() for x in texts if x.strip())
        if joined:
            chunks.append(joined)
    return NEWLINE.join(chunks) if chunks else None


def office_text(raw, ext, name=''):
    low = str(name or '').lower()
    e = str(ext or '').lower()
    if e == '.xlsx' or low.endswith('.xlsx'):
        return xlsx_text(raw), 'xlsx', 'xlsx_text_extracted', 'xlsx_text_unavailable'
    if e == '.pptx' or low.endswith('.pptx'):
        return pptx_text(raw), 'pptx', 'pptx_text_extracted', 'pptx_text_unavailable'
    return docx_text(raw), 'docx', 'docx_text_extracted', 'docx_text_unavailable'


def _pdf_streams(raw):
    out = []
    for m in re.finditer(rb'(?<!end)stream\r?\n', raw):
        start = m.end()
        end = raw.find(b'endstream', start)
        if end < 0:
            continue
        data = raw[start:end]
        if data.endswith(bytes([13, 10])):
            data = data[:-2]
        elif data.endswith(bytes([10])):
            data = data[:-1]
        dec = None
        if len(data) < 8000000:
            try:
                dec = zlib.decompress(data)
            except Exception:
                dec = None
        out.append(dec if dec is not None else data)
    return out


def _pdf_cmap(streams):
    cmap = {}
    for body in streams:
        if b'beginbfchar' not in body and b'beginbfrange' not in body:
            continue
        txt = body.decode('latin-1', errors='ignore')
        for m in re.finditer(r'beginbfchar(.*?)endbfchar', txt, re.S):
            for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', m.group(1)):
                try:
                    hx = b if len(b) % 2 == 0 else '0' + b
                    cmap[a.lower()] = bytes.fromhex(hx).decode('utf-16-be', errors='ignore')
                except Exception:
                    pass
        for m in re.finditer(r'beginbfrange(.*?)endbfrange', txt, re.S):
            for lo, hi, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', m.group(1)):
                try:
                    l0, h0, d0, w = int(lo, 16), int(hi, 16), int(dst, 16), len(lo)
                    for k in range(min(h0 - l0 + 1, 256)):
                        cmap[('%0*x' % (w, l0 + k)).lower()] = chr(d0 + k)
                except Exception:
                    pass
    return cmap


def pdf_literal_strings(stream, cmap=None):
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
        elif c == 60 and i + 1 < n and stream[i + 1] != 60:
            j = i + 1
            hx = []
            while j < n and stream[j] != 62:
                ch = chr(stream[j])
                if ch in '0123456789abcdefABCDEF':
                    hx.append(ch)
                j += 1
            i = j + 1
            hs = ''.join(hx).lower()
            txt = ''
            if cmap and hs:
                width = 4 if any(len(k) == 4 for k in cmap) else 2
                for k in range(0, len(hs) - width + 1, width):
                    txt += cmap.get(hs[k:k + width], '')
            if not txt and hs:
                try:
                    rawb = bytes.fromhex(hs if len(hs) % 2 == 0 else '0' + hs)
                    enc = 'utf-16-be' if len(rawb) >= 2 and rawb[0] in (0, 254, 255) else 'latin-1'
                    txt = rawb.decode(enc, errors='ignore')
                except Exception:
                    txt = ''
            cur.append(txt)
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
    streams = _pdf_streams(raw)
    cmap = _pdf_cmap(streams)
    texts = []
    for body in streams:
        if b'Tj' not in body and b'TJ' not in body:
            continue
        piece = pdf_literal_strings(body, cmap)
        if piece.strip():
            texts.append(clean_ws(piece))
    return NEWLINE.join(texts)


MAX_PDF_PAGES = 500


def _pdf_join_pages(pages, max_pages=MAX_PDF_PAGES):
    chunks = []
    for i, t in enumerate(pages):
        if i >= max_pages:
            break
        s = str(t or '')
        chunks.append('--- page ' + str(i + 1) + ' ---' + NEWLINE + s)
    return NEWLINE.join(chunks)


def _pdf_text_pypdf(raw, modname):
    import io
    mod = __import__(modname)
    reader_cls = getattr(mod, 'PdfReader', None)
    if reader_cls is None:
        return None
    reader = reader_cls(io.BytesIO(raw))
    try:
        if getattr(reader, 'is_encrypted', False):
            try:
                reader.decrypt('')
            except Exception:
                return None
    except Exception:
        pass
    pages = []
    try:
        for pg in reader.pages:
            try:
                pages.append(pg.extract_text() or '')
            except Exception:
                pages.append('')
    except Exception:
        if not pages:
            return None
    return _pdf_join_pages(pages)


def _pdf_text_pdfplumber(raw):
    import io
    import pdfplumber
    pages = []
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        for pg in pdf.pages:
            try:
                pages.append(pg.extract_text() or '')
            except Exception:
                pages.append('')
    return _pdf_join_pages(pages)


def _pdf_text_fitz(raw):
    import fitz
    pages = []
    doc = fitz.open(stream=raw, filetype='pdf')
    try:
        for pg in doc:
            if len(pages) >= MAX_PDF_PAGES:
                break
            try:
                pages.append(pg.get_text('text') or '')
            except Exception:
                pages.append('')
    finally:
        try:
            doc.close()
        except Exception:
            pass
    return _pdf_join_pages(pages)


def _pdf_text_pdfminer(raw):
    import io
    from pdfminer.high_level import extract_text
    txt = extract_text(io.BytesIO(raw))
    return txt or ''


def _pdf_text_cli(raw):
    import os as _os
    import shutil as _sh
    import subprocess as _sp
    import tempfile as _tf
    exe = _sh.which('pdftotext')
    if not exe:
        return None
    tmpdir = _tf.mkdtemp(prefix='la_pdf_')
    try:
        src = _os.path.join(tmpdir, 'in.pdf')
        dst = _os.path.join(tmpdir, 'out.txt')
        with open(src, 'wb') as fh:
            fh.write(raw)
        cp = _sp.run([exe, '-q', '-enc', 'UTF-8', src, dst], stdout=_sp.PIPE, stderr=_sp.PIPE, timeout=30)
        if cp.returncode != 0 or not _os.path.isfile(dst):
            return None
        with open(dst, 'rb') as fh:
            return fh.read().decode('utf-8', errors='ignore')
    finally:
        try:
            _sh.rmtree(tmpdir, ignore_errors=True)
        except Exception:
            pass


def pdf_text_best(raw):
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return '', None
    raw = bytes(raw)
    backends = (
        ('pypdf', lambda r: _pdf_text_pypdf(r, 'pypdf')),
        ('PyPDF2', lambda r: _pdf_text_pypdf(r, 'PyPDF2')),
        ('pdfplumber', _pdf_text_pdfplumber),
        ('fitz', _pdf_text_fitz),
        ('pdfminer', _pdf_text_pdfminer),
        ('pdftotext', _pdf_text_cli),
    )
    for bname, fn in backends:
        try:
            t = fn(raw)
        except Exception:
            continue
        if t and t.strip():
            return t, bname
    try:
        t2 = pdf_text_fallback(raw)
    except Exception:
        t2 = ''
    return t2, ('stdlib_streams' if t2.strip() else None)


def _pdf_string(body, key):
    m = re.search(r'/' + key + r'\s*\(((?:\\.|[^\\()])*)\)', body)
    if m:
        s = m.group(1)
        s = re.sub(r'\\([()\\])', r'\1', s)
        s = s.replace('\\n', ' ').replace('\\r', ' ').replace('\\t', ' ')
        try:
            b = s.encode('latin-1', errors='ignore')
            if b.startswith(bytes([254, 255])):
                return b[2:].decode('utf-16-be', errors='ignore')
            return s
        except Exception:
            return s
    mh = re.search(r'/' + key + r'\s*<([0-9A-Fa-f]+)>', body)
    if mh:
        try:
            hx = mh.group(1)
            if len(hx) % 2:
                hx += '0'
            b = bytes.fromhex(hx)
            if b.startswith(bytes([254, 255])):
                return b[2:].decode('utf-16-be', errors='ignore')
            return b.decode('latin-1', errors='ignore')
        except Exception:
            return None
    return None


_PDF_NATIVE_TYPE_MAP = {'Highlight': 'highlight', 'Underline': 'underline', 'StrikeOut': 'strikethrough', 'Squiggly': 'underline', 'Text': 'margin_note', 'FreeText': 'margin_note', 'Popup': 'margin_note', 'Ink': 'handwritten', 'Square': 'highlight', 'Line': 'highlight', 'Circle': 'highlight', 'Polygon': 'highlight', 'PolyLine': 'highlight'}


def _pdf_color_rgb(c):
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        try:
            return [int(max(0.0, min(1.0, float(x))) * 255) for x in c[:3]]
        except Exception:
            return None
    return None


def pdf_native_annotations_fitz(raw):
    try:
        import fitz
    except Exception:
        return []
    out = []
    try:
        doc = fitz.open(stream=raw, filetype='pdf')
    except Exception:
        return []
    try:
        for pidx in range(len(doc)):
            if len(out) >= 200:
                break
            try:
                page = doc[pidx]
                annots = list(page.annots() or [])
            except Exception:
                continue
            for an in annots:
                if len(out) >= 200:
                    break
                try:
                    tname = None
                    try:
                        tinfo = an.type
                        tname = tinfo[1] if isinstance(tinfo, (list, tuple)) and len(tinfo) > 1 else None
                    except Exception:
                        tname = None
                    if tname not in _PDF_NATIVE_TYPE_MAP:
                        continue
                    info = {}
                    try:
                        info = an.info or {}
                    except Exception:
                        info = {}
                    comment = info.get('content')
                    author = info.get('title') or info.get('author') or info.get('creator')
                    date = info.get('modDate') or info.get('creationDate')
                    subject = info.get('subject')
                    colors = {}
                    try:
                        colors = an.colors or {}
                    except Exception:
                        colors = {}
                    color = _pdf_color_rgb(colors.get('stroke') or colors.get('fill'))
                    rect = None
                    try:
                        r = an.rect
                        rect = [round(float(r.x0), 2), round(float(r.y0), 2), round(float(r.x1), 2), round(float(r.y1), 2)]
                    except Exception:
                        rect = None
                    quote = None
                    if tname in ('Highlight', 'Underline', 'StrikeOut', 'Squiggly', 'Square', 'Circle'):
                        try:
                            quads = an.vertices or []
                            pieces = []
                            for qi in range(0, len(quads) - 3, 4):
                                qr = fitz.Rect(quads[qi], quads[qi + 1], quads[qi + 2], quads[qi + 3])
                                t = page.get_textbox(qr)
                                if t and t.strip():
                                    pieces.append(t.strip())
                            if pieces:
                                quote = clean_ws(' '.join(pieces))
                        except Exception:
                            quote = None
                        if not quote and rect:
                            try:
                                t = page.get_textbox(fitz.Rect(rect))
                                if t and t.strip():
                                    quote = clean_ws(t)
                            except Exception:
                                quote = None
                    item = {'type': _PDF_NATIVE_TYPE_MAP[tname], 'page': pidx + 1, 'author': author, 'date': date, 'color': color, 'bbox': rect, 'tags': [subject] if subject else [], 'comment': None}
                    if quote:
                        item['quote'] = quote
                    if comment and str(comment).strip():
                        item['comment'] = str(comment).strip()
                    elif quote:
                        item['comment'] = None
                    else:
                        item['comment'] = '[' + tname + ' annotation]'
                    out.append(item)
                except Exception:
                    continue
    finally:
        try:
            doc.close()
        except Exception:
            pass
    return out


def pdf_native_annotations(raw):
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return []
    raw = bytes(raw)
    try:
        fitz_out = pdf_native_annotations_fitz(raw)
    except Exception:
        fitz_out = []
    if fitz_out:
        return fitz_out
    try:
        return _pdf_native_annotations_regex(raw)
    except Exception:
        return []


def _pdf_native_annotations_regex(raw):
    txt = raw.decode('latin-1', errors='ignore')
    objs = {}
    for m in re.finditer(r'(\d+)\s+(\d+)\s+obj\b(.*?)endobj', txt, re.S):
        objs[m.group(1)] = m.group(3)
    pages = []
    for num, body in objs.items():
        if re.search(r'/Type\s*/Page\b', body) and not re.search(r'/Type\s*/Pages\b', body):
            pages.append((int(num), body))
    pages.sort(key=lambda t: t[0])
    tmap = {'Highlight': 'highlight', 'Underline': 'underline', 'StrikeOut': 'strikethrough', 'Squiggly': 'underline', 'Text': 'margin_note', 'FreeText': 'margin_note', 'Popup': 'margin_note', 'Ink': 'handwritten', 'Square': 'highlight', 'Line': 'highlight'}
    out = []
    for pidx, (num, body) in enumerate(pages):
        am = re.search(r'/Annots\s*\[(.*?)\]', body, re.S)
        if not am:
            continue
        for ref in re.findall(r'(\d+)\s+0\s+R', am.group(1)):
            ab = objs.get(ref)
            if not ab:
                continue
            sm = re.search(r'/Subtype\s*/(\w+)', ab)
            if not sm or sm.group(1) not in tmap:
                continue
            sub = sm.group(1)
            contents = _pdf_string(ab, 'Contents')
            author = _pdf_string(ab, 'T')
            date = _pdf_string(ab, 'M')
            subj = _pdf_string(ab, 'Subj')
            color = None
            cm = re.search(r'/C\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]', ab)
            if cm:
                try:
                    color = [int(max(0.0, min(1.0, float(cm.group(k)))) * 255) for k in (1, 2, 3)]
                except Exception:
                    color = None
            rect = None
            rm = re.search(r'/Rect\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]', ab)
            if rm:
                try:
                    rect = [float(rm.group(k)) for k in (1, 2, 3, 4)]
                except Exception:
                    rect = None
            item = {'type': tmap[sub], 'page': pidx + 1, 'author': author, 'date': date, 'color': color, 'bbox': rect, 'tags': [subj] if subj else []}
            if contents:
                item['comment'] = contents
            elif subj:
                item['comment'] = subj
            else:
                item['comment'] = '[' + sub + ' annotation]'
            out.append(item)
            if len(out) >= 200:
                return out
    return out


def find_sidecar_text(case_dir, text_dir, did, name, stem):
    dirs = []
    if text_dir:
        dirs.append(Path(text_dir))
        dirs.append(Path(case_dir) / str(text_dir))
    dirs.extend([Path(case_dir) / 'texts', Path(case_dir) / 'ocr', Path(case_dir)])
    cands = []
    for base in (did, stem, name):
        if not base:
            continue
        b = str(base).replace(chr(92), '/').split('/')[-1]
        for suf in ('.txt', '.ocr.txt', '.text', '.md'):
            cands.append(b + suf)
    seen = set()
    for d in dirs:
        ds = str(d)
        if ds in seen:
            continue
        seen.add(ds)
        for c in cands:
            p = d / c
            if p.is_file():
                try:
                    raw = p.read_bytes()
                except OSError:
                    continue
                txt, fl = _decode_text(raw)
                if txt.strip():
                    return txt, fl
    return None, []


def find_resources_file(case_dir):
    base = Path(case_dir)
    cands = [base / 'environment' / 'resources.yaml', base / 'environment' / 'resources.yml', base / 'resources.yaml', base / 'resources.yml', base.parent / 'environment' / 'resources.yaml', base.parent / 'environment' / 'resources.yml']
    seen = set()
    for c in cands:
        cs = str(c)
        if cs in seen:
            continue
        seen.add(cs)
        try:
            if c.is_file():
                return c
        except OSError:
            pass
    return None


def _yaml_scalars(text):
    vals = []

    def _clean_val(raw):
        v = str(raw or '').strip()
        if v.startswith('[') and v.endswith(']'):
            return v
        mq = re.match(r'^(["\'])(.*?)\1\s*(?:#.*)?$', v)
        if mq:
            v = mq.group(2).strip()
        elif '#' in v:
            v = v.split('#', 1)[0].strip()
        v = v.strip(',').strip()
        return v.replace(chr(92), '/')

    path_keys = ('path', 'file', 'filename', 'name', 'source', 'src', 'entry', 'entrypoint', 'doc', 'document', 'resource', 'directory', 'dir', 'input', 'filepath', 'location', 'relpath')
    group_keys = ('documents', 'docs', 'files', 'materials', 'resources', 'inputs', 'corpus', 'library')
    rk = re.compile(r'^\s*(?:-\s*)?([A-Za-z_][\w-]*)\s*:\s*(.+?)\s*$')
    for line in str(text or '').split(NEWLINE):
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        m = rk.match(line)
        if m:
            k = norm_key(m.group(1))
            rawv = m.group(2).strip()
            if k in path_keys or k in group_keys:
                if rawv.startswith('['):
                    for x in rawv.strip('[]').split(','):
                        x = _clean_val(x)
                        if x:
                            vals.append(x)
                else:
                    v = _clean_val(rawv)
                    if v:
                        vals.append(v)
        elif s.startswith('- '):
            v = _clean_val(s[2:])
            if v and ('/' in v or '.' in v) and not v.startswith('#'):
                vals.append(v)
    for m in re.finditer(r'(?:path|file|filename|name|doc|document)\s*:\s*([^\s,\]\}]+)', str(text or '')):
        v = _clean_val(m.group(1))
        if v and v not in vals:
            vals.append(v)
    return vals


def _rel_display(fp, case_dir):
    try:
        return Path(fp).resolve().relative_to(Path(case_dir).resolve()).as_posix()
    except Exception:
        return str(fp).replace(chr(92), '/').split('/')[-1]


NON_MATERIAL_NAMES = {'case.json', 'task.md', 'task.txt', 'readme.md', 'readme.txt', 'resources.yaml', 'resources.yml', 'gold.json', 'expected.json', 'answer.json', 'answers.json', 'rubric.json', 'rubric.yaml', 'manifest.json', 'submission.md', 'skill.md', 'license.txt', 'license', 'dockerfile', 'environment.yaml', 'environment.yml', 'requirements.txt', 'pyproject.toml', 'package.json'}
NON_MATERIAL_PREFIXES = ('gold', 'golden', 'expected', 'answer', 'rubric', 'grading', 'oracle', 'solution')
RESOURCE_SKIP_DIRS = {'environment', 'tools', 'tool', 'bin', 'scripts', 'script', '.git', '__pycache__', 'node_modules', 'skills', '.venv', 'venv', 'site-packages', 'gold', 'answers', 'expected', 'rubric', 'grading', 'oracle'}
NON_MATERIAL_SUFFIXES = {'.py', '.pyc', '.pyo', '.sh', '.bat', '.cmd', '.ps1', '.js', '.mjs', '.ts', '.css', '.exe', '.dll', '.so', '.bin', '.whl', '.tar', '.gz', '.zip'}


def _material_rel(fp, case_dir=None):
    p = Path(fp)
    if case_dir is not None:
        try:
            return p.resolve().relative_to(Path(case_dir).resolve()).as_posix().lower()
        except Exception:
            pass
        try:
            return p.absolute().relative_to(Path(case_dir).absolute()).as_posix().lower()
        except Exception:
            pass
    return p.name.lower()


def is_material_file(fp, case_dir=None):
    try:
        p = Path(fp)
        name = p.name.lower()
        suffix = p.suffix.lower()
    except Exception:
        return False
    if not name or name.startswith('.') or name in NON_MATERIAL_NAMES:
        return False
    if suffix in NON_MATERIAL_SUFFIXES or suffix not in (TEXT_EXT | OFFICE_EXT | {'.pdf'}):
        return False
    if suffix in ('.json', '.yaml', '.yml') and name.startswith(NON_MATERIAL_PREFIXES):
        return False
    rel = _material_rel(p, case_dir)
    segs = [x for x in rel.replace(chr(92), '/').split('/') if x]
    for seg in segs[:-1]:
        if seg in RESOURCE_SKIP_DIRS:
            return False
    if segs and segs[-1] in NON_MATERIAL_NAMES:
        return False
    return True


def load_resources(case_dir):
    info = {'path': None, 'base_dir': None, 'files': [], 'declared': False}
    rf = find_resources_file(case_dir)
    if rf is None:
        return info
    try:
        tf = rf.read_text(encoding='utf-8-sig')
    except Exception:
        try:
            tf = _decode_text(rf.read_bytes())[0]
        except Exception:
            tf = ''
    vals = _yaml_scalars(tf)
    base = rf.parent
    files = []
    for v in vals:
        if not v or v.startswith('http://') or v.startswith('https://'):
            continue
        cand = []
        if '*' in v or '?' in v:
            for bb in (base, Path(case_dir)):
                try:
                    for fp in sorted(bb.glob(v)):
                        if fp.is_file() and is_material_file(fp, case_dir):
                            cand.append(fp)
                except Exception:
                    pass
        cand.extend([base / v, Path(case_dir) / v])
        for fp in cand:
            try:
                isf = fp.is_file()
                isd = fp.is_dir()
            except (OSError, ValueError):
                continue
            if isf:
                if is_material_file(fp, case_dir):
                    files.append(fp)
                    break
                continue
            if isd:
                dsegs = [x for x in _material_rel(fp, case_dir).replace(chr(92), '/').split('/') if x]
                if any(x in RESOURCE_SKIP_DIRS for x in dsegs):
                    continue
                try:
                    walked = 0
                    for sub in sorted(fp.rglob('*')):
                        walked += 1
                        if walked > 600:
                            break
                        if sub.is_file() and is_material_file(sub, case_dir):
                            files.append(sub)
                except OSError:
                    pass
                break
    uniq = []
    seen = set()
    filtered_out = 0
    for fp in files:
        if not is_material_file(fp, case_dir):
            filtered_out += 1
            continue
        try:
            key = str(fp.resolve())
        except Exception:
            key = str(fp)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(fp)
    info['path'] = _rel_display(rf, case_dir)
    info['base_dir'] = str(base)
    info['files'] = uniq
    info['declared'] = bool(vals)
    info['candidate_count'] = len(vals)
    info['filtered_non_material'] = filtered_out
    return info


def _resolve_disk_path(case_dir, path, res_info=None):
    p = str(path or '')
    if not p:
        return None, None
    dirs = [Path(case_dir)]
    if res_info and res_info.get('base_dir'):
        dirs.append(Path(res_info['base_dir']))
    dirs.append(Path(case_dir) / 'environment')
    for d in dirs:
        try:
            fp = d / p
            if fp.is_file():
                return fp, None
        except (OSError, ValueError):
            pass
    base = p.replace(chr(92), '/').split('/')[-1]
    if base:
        for d in dirs:
            try:
                fp = d / base
                if fp.is_file():
                    return fp, 'path_resolved_by_basename'
            except (OSError, ValueError):
                pass
    return None, None


def _expand_items(items, case_dir):
    out = []
    for key_id, obj in items:
        if not isinstance(obj, dict) or pick(obj, ['content', 'text', 'body', 'markdown', 'raw_text', 'html', 'pages', 'page_texts', 'page_contents']) is not None:
            out.append((key_id, obj))
            continue
        p = pick(obj, ['path', 'file', 'filename', 'name', 'location', 'relpath', 'filepath'])
        if not isinstance(p, str) or not p.strip():
            out.append((key_id, obj))
            continue
        disk = Path(case_dir) / p
        if not disk.is_dir():
            out.append((key_id, obj))
            continue
        k = 0
        for fp in sorted(disk.rglob('*')):
            if not fp.is_file() or fp.suffix.lower() not in (TEXT_EXT | OFFICE_EXT | {'.pdf'}):
                continue
            k += 1
            rel = fp.relative_to(Path(case_dir)).as_posix()
            nid = (str(key_id) + '_' + str(k)) if key_id else None
            d2 = dict(obj)
            for kk in ['content', 'text', 'body', 'pages', 'page_texts', 'page_contents']:
                d2.pop(kk, None)
            d2['path'] = rel
            if nid:
                d2['id'] = nid
            d2['from_directory'] = p
            out.append((nid, d2))
    return out


def scan_input_inventory(case_dir, docs):
    base = Path(case_dir)
    if not base.is_dir():
        return []
    doc_names = set()
    for d in docs:
        p0 = str(d.get('path') or '').replace(chr(92), '/')
        if p0:
            doc_names.add(p0)
            doc_names.add(p0.split('/')[-1])
    out = []
    try:
        files = sorted(p for p in base.rglob('*') if p.is_file())
    except OSError:
        files = []
    count = 0
    for fp in files:
        if count >= 300:
            break
        rel = fp.relative_to(base).as_posix()
        if rel.startswith('.') or '/.' in rel or '__pycache__' in rel or '.git/' in rel:
            continue
        count += 1
        try:
            size = fp.stat().st_size
            digest = sha256_file(str(fp))
        except Exception:
            out.append({'path': rel, 'bytes': None, 'sha256': None, 'role': 'unreadable', 'referenced': False})
            continue
        low = rel.lower()
        base_name = rel.split('/')[-1]
        if low == 'case.json':
            role = 'case_file'
        elif low == 'task.md':
            role = 'task_brief'
        elif low in ('resources.yaml', 'resources.yml') or low.endswith('/resources.yaml') or low.endswith('/resources.yml'):
            role = 'resource_manifest'
        elif rel in doc_names or base_name in doc_names:
            role = 'document'
        else:
            role = 'other'
        out.append({'path': rel, 'bytes': size, 'sha256': digest, 'role': role, 'referenced': role in ('document', 'case_file', 'task_brief', 'resource_manifest')})
    return out


def extract_docs(case, case_dir, text_dir=None):
    res_info = load_resources(case_dir)
    raw_items = None
    for key in DOC_KEYS:
        v = pick(case, [key])
        if v:
            raw_items = v
            break
    extra_warnings = []
    if raw_items is None:
        mdir = pick(case, ['documents_dir', 'materials_dir', 'input_dir', 'files_dir', 'library_dir'])
        if isinstance(mdir, str) and mdir.strip():
            base = Path(case_dir) / mdir
            if base.is_dir():
                raw_items = []
                for fp in sorted(base.rglob('*')):
                    if fp.is_file() and is_material_file(fp, case_dir):
                        raw_items.append({'path': fp.relative_to(Path(case_dir)).as_posix()})
        if raw_items is None and res_info.get('files'):
            raw_items = [{'path': _rel_display(fp, case_dir), 'from_resources': True} for fp in res_info['files']]
            extra_warnings.append({'code': 'documents_from_resources_yaml', 'detail': 'case declared no documents; %d bundled file(s) were loaded from the resources manifest' % len(raw_items)})
        if raw_items is None:
            base = Path(case_dir)
            cand = []
            for fp in sorted(base.rglob('*')):
                if not fp.is_file():
                    continue
                rel = fp.relative_to(base).as_posix()
                if '/' in rel or rel.startswith('.'):
                    continue
                if is_material_file(fp, case_dir):
                    cand.append({'path': rel})
            if cand:
                raw_items = cand
                extra_warnings.append({'code': 'documents_inferred_from_directory', 'detail': 'case declared no documents; %d readable file(s) in the case directory were inventoried' % len(cand)})
        if raw_items is None:
            return [], extra_warnings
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
    items = _expand_items(items, case_dir)
    if res_info.get('files'):
        known_names = set()
        for key_id, obj in items:
            p0 = pick(obj, ['path', 'file', 'filename', 'name', 'location', 'relpath', 'filepath'])
            if isinstance(p0, str) and p0:
                known_names.add(p0.replace(chr(92), '/').split('/')[-1].lower())
        added = 0
        for fp in res_info['files']:
            if fp.name.lower() in known_names:
                continue
            if not is_material_file(fp, case_dir):
                continue
            items.append((None, {'path': _rel_display(fp, case_dir), 'from_resources': True}))
            known_names.add(fp.name.lower())
            added += 1
        if added:
            extra_warnings.append({'code': 'resources_yaml_supplement', 'detail': '%d bundled file(s) from resources manifest added to the document inventory' % added})
    warnings = list(extra_warnings)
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
        if obj.get('from_directory'):
            flags.append('expanded_from_directory')
        if obj.get('from_resources'):
            flags.append('from_resources_yaml')
        if gen_flag:
            flags.append('generated_doc_id')
        if did != base_did:
            flags.append('duplicate_doc_id_renamed')
            warnings.append({'code': 'duplicate_doc_id', 'doc_id': did, 'detail': 'duplicate document id renamed from ' + base_did})
        native_ann = []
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
            disk, rflag = _resolve_disk_path(case_dir, path, res_info)
            if rflag:
                flags.append(rflag)
            if disk is not None and disk.is_file():
                try:
                    raw = disk.read_bytes()
                except OSError:
                    raw = None
                    origin = 'unreadable'
                    flags.append('file_read_error')
                if raw is not None:
                    raw_sha = sha256_bytes(raw)
                    e = ext_of(path)
                    if e in OFFICE_EXT or raw[:4] == bytes([80, 75, 3, 4]):
                        try:
                            txt2, kind2, okflag, failflag = office_text(raw, e, name)
                        except Exception:
                            txt2, kind2, okflag, failflag = None, 'docx', 'docx_text_extracted', 'docx_text_unavailable'
                        if txt2 and txt2.strip():
                            body_text = txt2
                            origin = 'disk_' + kind2
                            content_available = True
                            flags.append(okflag)
                        else:
                            origin = 'disk_binary'
                            flags.append(failflag)
                    elif e == '.pdf':
                        try:
                            txt2, backend = pdf_text_best(raw)
                        except Exception:
                            txt2, backend = '', None
                        try:
                            native_ann = pdf_native_annotations(raw)
                        except Exception:
                            native_ann = []
                        if txt2.strip():
                            body_text = txt2
                            origin = 'disk_pdf_best_effort'
                            content_available = True
                            flags.append('pdf_best_effort_text')
                            if backend:
                                flags.append('pdf_backend_' + backend)
                        else:
                            origin = 'disk_binary'
                            flags.append('pdf_text_unavailable')
                    elif e in TEXT_EXT or looks_text(raw):
                        body_text, dflags = _decode_text(raw)
                        flags.extend(dflags)
                        origin = 'disk'
                        content_available = True
                    else:
                        origin = 'disk_binary'
                        flags.append('binary_content_unsupported')
            elif 'file_read_error' not in flags:
                origin = 'missing'
                flags.append('missing_file')
        else:
            flags.append('no_content_no_path')
        if body_text is None and pages_raw is None:
            ocr_inline = pick(obj, ['ocr_text', 'ocr_content', 'text_layer'])
            if isinstance(ocr_inline, str) and ocr_inline.strip():
                body_text = ocr_inline
                origin = 'inline_ocr'
                content_available = True
                flags.append('inline_ocr_text')
            else:
                stxt, sflags = find_sidecar_text(case_dir, text_dir, did, name, stem)
                if stxt is not None:
                    body_text = stxt
                    flags.extend(sflags)
                    origin = 'ocr_sidecar'
                    content_available = True
                    flags.append('ocr_sidecar_text')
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
            ck = nk
            for c_name, c_aliases in META_FIELDS.items():
                if nk == c_name or nk in c_aliases:
                    ck = c_name
                    break
            if ck == 'tags':
                tv = split_tags(vv)
                if tv:
                    putm('tags', tv, 'frontmatter')
            elif ck == 'year' and isinstance(vv, str) and vv.strip().isdigit():
                putm('year', int(vv.strip()), 'frontmatter')
            elif vv not in (None, '', []):
                putm(ck, vv, 'frontmatter')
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
                hash_status = 'match'
            else:
                hash_status = 'mismatch'
                flags.append('hash_mismatch')
        emb = []
        if native_ann:
            for j, it in enumerate(native_ann):
                emb.append(('pdf_native[' + str(j) + ']', it, did))
            flags.append('pdf_native_annotations_extracted')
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
            'superseded_by_field': pick(obj, ['superseded_by', 'replaced_by', 'next_version', 'next']),
            'alias_of_field': pick(obj, ['alias_of', 'copy_of', 'duplicate_of']),
            'embedded_annotations': emb,
        })
    lookup = build_doc_lookup(docs)
    by_id = {d['id']: d for d in docs}
    meta_rows = pick(case, ['metadata', 'metadata_table', 'doc_metadata'], []) or []
    row_list = []
    if isinstance(meta_rows, dict):
        if any(norm_key(k) in REF_KEYS for k in meta_rows):
            row_list = [meta_rows]
        else:
            for k, v in meta_rows.items():
                if isinstance(v, dict):
                    r2 = dict(v)
                    r2.setdefault('file', k)
                    row_list.append(r2)
    else:
        for row in as_list(meta_rows):
            if not isinstance(row, dict):
                continue
            fld = pick(row, ['field', 'key', 'property'])
            if fld is not None and pick(row, ['value']) is not None:
                base_row = {kk: vv for kk, vv in row.items() if norm_key(kk) not in ('field', 'key', 'property', 'value')}
                base_row[norm_key(fld)] = pick(row, ['value'])
                row_list.append(base_row)
            else:
                row_list.append(row)
    rel_field_map = {'supersedes': 'supersedes_field', 'replaces': 'supersedes_field', 'previous_version': 'supersedes_field', 'superseded_by': 'superseded_by_field', 'replaced_by': 'superseded_by_field', 'next_version': 'superseded_by_field', 'alias_of': 'alias_of_field', 'copy_of': 'alias_of_field', 'duplicate_of': 'alias_of_field'}
    for row in row_list:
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
            if nk in rel_field_map:
                fld = rel_field_map[nk]
                if fld == 'supersedes_field':
                    d[fld] = list(d.get(fld) or []) + [val]
                elif d.get(fld) is None:
                    d[fld] = val
        d['access'] = str(d['meta'].get('access') or d['access'])
    return docs, warnings


ANN_KEYS = ['annotations', 'highlights', 'marks', 'markup', 'reading_annotations', 'clippings', 'clips', 'excerpts', 'margin_notes', 'handwritten', 'reader_marks', 'comments']


def normalize_color(raw):
    if raw is None or clean_ws(raw) == '':
        return None, None, True
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        try:
            vals = [float(x) for x in raw[:3]]
            if all(0 <= x <= 255 for x in vals):
                raw = '#%02x%02x%02x' % (int(vals[0]), int(vals[1]), int(vals[2]))
            else:
                return None, None, False
        except Exception:
            return None, None, False
    s = clean_ws(str(raw)).lower()
    m = re.match(r'^rgba?\(([^)]+)\)$', s)
    if m:
        try:
            vals = [float(x.strip()) for x in m.group(1).split(',')[:3]]
            s = '#%02x%02x%02x' % (int(vals[0]), int(vals[1]), int(vals[2]))
        except Exception:
            pass
    if s in COLOR_SYNONYMS:
        n = COLOR_SYNONYMS[s]
        return n, COLOR_HEX[n], True
    k = s.replace(' ', '_').replace('-', '_')
    if k in COLOR_SYNONYMS:
        n = COLOR_SYNONYMS[k]
        return n, COLOR_HEX[n], True
    cands = [k]
    if k.endswith('色'):
        cands.append(k[:-1])
    for c0 in list(cands):
        for prefix in ('light', 'dark', 'bright', 'pale', '浅', '淡', '深', '亮', '暗', '鲜'):
            if c0.startswith(prefix) and len(c0) > len(prefix):
                cands.append(c0[len(prefix):].lstrip('_'))
    for c0 in cands:
        if c0 in COLOR_SYNONYMS:
            n = COLOR_SYNONYMS[c0]
            return n, COLOR_HEX[n], True
    hexv = None
    if s.startswith('#'):
        hexv = s
    elif len(s) in (3, 6) and all(c in '0123456789abcdef' for c in s):
        hexv = '#' + s
    if hexv and len(hexv) in (4, 7) and all(c in '0123456789abcdef' for c in hexv[1:]):
        if len(hexv) == 4:
            hexv = '#' + hexv[1] * 2 + hexv[2] * 2 + hexv[3] * 2
        basics = {'#ff0000': 'red', '#00ff00': 'green', '#0000ff': 'blue', '#ffff00': 'yellow', '#00ffff': 'cyan', '#ff00ff': 'purple', '#ffa500': 'orange', '#ffc0cb': 'pink', '#808080': 'gray', '#000000': 'black', '#ffffff': 'white'}
        if hexv in basics and basics[hexv] in COLOR_HEX:
            return basics[hexv], COLOR_HEX[basics[hexv]], True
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


MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12}


def normalize_date(raw):
    if raw is None:
        return None
    s = clean_ws(str(raw))
    if not s:
        return None
    m = re.match(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return '%04d-%02d-%02d' % (y, mo, d)
    m = re.match(r'^(?:D:)?(\d{4})(\d{2})(\d{2})', s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return '%04d-%02d-%02d' % (y, mo, d)
    m = re.match(r'^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?', s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return '%04d-%02d-%02d' % (y, mo, d)
    m = re.match(r'^(\d{1,2})[ /-]([A-Za-z]{3,9})\.?,?[ /-](\d{4})$', s)
    if m:
        mon = MONTHS.get(m.group(2)[:3].lower())
        if mon:
            return '%04d-%02d-%02d' % (int(m.group(3)), mon, int(m.group(1)))
    m = re.match(r'^([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})$', s)
    if m:
        mon = MONTHS.get(m.group(1)[:3].lower())
        if mon:
            return '%04d-%02d-%02d' % (int(m.group(3)), mon, int(m.group(2)))
    if re.match(r'^\d{4}(-\d{2})?$', s):
        return s
    return s


def normalize_annotation(raw, origin, default_doc, idx, docs, lookup, legend_colors, legend_types):
    flags = []
    aid = pick(raw, ['id', 'annotation_id', 'aid', 'key', 'uid', 'mark_id'])
    if aid is None:
        aid = 'A%03d' % (idx + 1)
        flags.append('generated_annotation_id')
    aid = str(aid)
    doc_ref = pick(raw, ['doc', 'document', 'doc_id', 'document_id', 'file', 'file_id', 'source_document', 'paper', 'paper_id', 'file_path'])
    if doc_ref is None:
        doc_ref = pick(raw, ['document_title', 'doc_title', 'file_name', 'filename', 'document_name', 'doc_name', 'path'])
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
    if raw_type is None:
        raw_type = pick(raw, ['markup_type', 'highlight_type', 'annotation_kind', 'subtype'])
    canon_type, type_status = norm_type(raw_type)
    if type_status == 'missing':
        if pick(raw, ['ocr_confidence', 'confidence', 'ocr_score', 'ink', 'stroke', 'handwriting']) is not None:
            canon_type = 'handwritten'
        elif pick(raw, ['url', 'source_url', 'href', 'selector', 'site']) is not None:
            canon_type = 'web_clip'
        else:
            q0 = pick(raw, ['quote', 'selected_text', 'excerpt', 'selected', 'snippet', 'span_text', 'anchor_quote', 'anchored_text', 'anchored_quote', 'source_text'])
            c0 = pick(raw, ['comment', 'note', 'remark', 'memo', 'comment_text', 'annotation', 'body', 'message'])
            if q0 is None:
                q0 = pick(raw, ['quote_text', 'selected_quote', 'snippet_text', 'passage', 'passage_text', 'highlight_text', 'marked_text', 'selection_text'])
            if c0 is None:
                c0 = pick(raw, ['notes', 'remarks', 'comment_body', 'annotation_text', 'user_note', 'my_note', 'interpretation'])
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
    if raw_color is None:
        raw_color = pick(raw, ['colour_name', 'color_rgb', 'rgb', 'stroke_color', 'fill_color'])
    color_name, color_hex, color_known = normalize_color(raw_color)
    if raw_color is not None and not color_known:
        flags.append('unknown_color')
    meaning = None
    meaning_source = 'none'
    ann_meaning = pick(raw, ['meaning', 'color_meaning', 'legend_label', 'semantic'])
    if ann_meaning is None:
        ann_meaning = pick(raw, ['color_semantics', 'semantic_label', 'legend'])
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
    if q_field is None:
        q_field = pick(raw, ['quote_text', 'selected_quote', 'snippet_text', 'passage', 'passage_text', 'highlight_text', 'marked_text', 'selection_text'])
    if body_field is None:
        body_field = pick(raw, ['notes', 'remarks', 'comment_body', 'annotation_text', 'user_note', 'my_note', 'interpretation'])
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
    if pg_raw is None:
        pg_raw = pick(raw, ['page_label', 'page_ref', 'pg'])
    pg_idx = pick(raw, ['page_index', 'page_idx', 'page0', 'zero_based_page'])
    if pg_idx is None:
        pg_idx = pick(raw, ['page_index_zero'])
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
    elif isinstance(pg_raw, str) and pg_raw.strip():
        ms = re.search(r'\d+', pg_raw)
        if ms:
            page_claim = int(ms.group(0))
            if page_claim == 0:
                page_claim = 1
                page_basis = 'zero_based_detected'
                flags.append('page_zero_shifted')
            elif not pg_raw.strip().isdigit():
                page_basis = 'declared_text'
    if page_claim is None and pg_idx is not None and not isinstance(pg_idx, bool):
        try:
            page_claim = int(pg_idx) + 1
            page_basis = 'zero_indexed'
        except Exception:
            page_claim = None
    offset_claim = pick(raw, ['char_start', 'start', 'offset', 'char_offset', 'start_offset'])
    try:
        offset_claim = int(offset_claim) if offset_claim is not None and not isinstance(offset_claim, bool) else None
    except Exception:
        offset_claim = None
    bbox = parse_bbox(pick(raw, ['bbox', 'rect', 'rects', 'position', 'coords', 'bounds', 'box', 'area']))
    ocr_conf = pick(raw, ['ocr_confidence', 'confidence', 'ocr_score'])
    if ocr_conf is None:
        ocr_conf = pick(raw, ['ocr_prob', 'recognition_confidence'])
    try:
        ocr_conf = float(ocr_conf)
        if ocr_conf > 1.0:
            ocr_conf = ocr_conf / 100.0
        ocr_conf = max(0.0, min(1.0, ocr_conf))
    except Exception:
        ocr_conf = None
    if ocr_conf is not None and ocr_conf < 0.5:
        flags.append('low_ocr_confidence')
    tags = split_tags(pick(raw, ['tags', 'tag', 'labels', 'keywords']))
    declared_entities = split_tags(pick(raw, ['entities', 'entity', 'terms', 'named_entities']))
    dc_raw = pick(raw, ['category', 'note_category', 'note_type', 'topic_category'])
    if isinstance(dc_raw, (list, tuple)):
        dc_raw = dc_raw[0] if dc_raw else None
    declared_category = clean_ws(dc_raw).lower() if dc_raw is not None and clean_ws(dc_raw) else None
    ver = pick(raw, ['version', 'edition', 'version_label', 'doc_version', 'version_tag'])
    return {
        'id': aid, 'doc_id': doc_id, 'doc_ref': str(doc_ref) if doc_ref is not None else None, 'doc_status': doc_status,
        'type_raw': str(raw_type) if raw_type is not None else None, 'type': canon_type, 'type_status': type_status,
        'color_raw': str(raw_color) if raw_color is not None else None, 'color_name': color_name, 'color_hex': color_hex, 'color_known': color_known,
        'meaning': meaning, 'meaning_source': meaning_source, 'quote_raw': quote_raw, 'comment': comment,
        'page_claim': page_claim, 'page_basis': page_basis, 'offset_claim': offset_claim, 'bbox': bbox,
        'tags': tags, 'declared_entities': declared_entities, 'declared_category': declared_category,
        'author': pick(raw, ['author', 'annotator', 'annotator_name', 'added_by', 'created_by', 'by', 'user', 'creator', 'owner', 'reviewer']),
        'date': normalize_date(pick(raw, ['date', 'created', 'created_at', 'created_on', 'added', 'added_at', 'modified', 'modified_at', 'updated_at', 'timestamp', 'time'])),
        'ocr_confidence': ocr_conf, 'version_label': str(ver) if ver is not None else None,
        'source_url': pick(raw, ['url', 'source_url', 'source_link', 'href', 'link', 'page_url', 'link_url']),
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
                elif isinstance(it, list):
                    for j, sub in enumerate(it):
                        if isinstance(sub, dict):
                            raw_list.append((key + '.' + str(k2) + '[' + str(j) + ']', sub, None))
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
    ('replaced_by', re.compile('^(.+?) (?:was|has been|is) (?:replaced|superseded|obsoleted) by (.+)$', re.I)),
    ('replaced_by', re.compile('^(.+?) is (?:a |an |the )?(?:older|previous|earlier|old) version of (.+)$', re.I)),
    ('replaces', re.compile('^(.+?) (?:replaces|supersedes|obsoletes) (.+)$', re.I)),
    ('replaces', re.compile('^(.+?) (?:is )?(?:a |the )?(?:new|updated|revised|latest|newer) version of (.+)$', re.I)),
    ('replaces', re.compile('^(.+?) updates (.+)$', re.I)),
    ('alias', re.compile('^(.+?) is (?:a |an |the )?(?:backup |duplicate |exact |identical )?(?:copy|duplicate|alias|backup) (?:of )?(.+)$', re.I)),
    ('alias', re.compile('^(.+?) (?:is )?(?:a )?(?:copy|duplicate|alias|backup) (?:of )?(.+)$', re.I)),
    ('replaces_cn', re.compile('^(.+?)是(.+?)的(?:新版本|修订版|更新版本|新版|终版|最终版|后续版本)$')),
    ('alias_cn', re.compile('^(.+?)是(.+?)的(?:副本|拷贝|复制件|备份|复制品|重复文件)$')),
    ('replaced_by_cn', re.compile('^(.+?)(?:已经?)?被(.+?)(?:所)?(?:替代|取代|替换)$')),
    ('replaces_cn', re.compile('^(.+?)(?:已经?)?(?:替代|取代|替换|更新)了?(.+)$')),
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
    new = pick(d, ['new', 'newer', 'a', 'source', 'new_file', 'newer_version', 'successor', 'new_doc', 'new_file_id'])
    old = pick(d, ['old', 'older', 'b', 'previous', 'old_file', 'replaces', 'supersedes', 'previous_version', 'predecessor', 'old_doc', 'old_file_id'])
    alias = pick(d, ['alias', 'copy', 'duplicate', 'duplicate_file', 'alias_file'])
    target = pick(d, ['target', 'canonical', 'of', 'original', 'primary', 'original_file'])
    out = []
    if isinstance(alias, (list, tuple)):
        alias = alias[0] if alias else None
    if isinstance(target, (list, tuple)):
        target = target[0] if target else None
    by = pick(d, ['superseded_by', 'replaced_by', 'next', 'next_file', 'next_version'])
    if isinstance(by, (list, tuple)):
        by = by[0] if by else None
    if by:
        here = pick(d, ['file', 'doc', 'doc_id', 'new_file', 'new_file_id', 'id'])
        if here:
            out.append({'relation': 'replaces', 'new': str(by), 'old': str(here), 'text': None})
    if rel in ('alias', 'copy', 'duplicate') and alias and target:
        out.append({'relation': 'alias', 'alias': str(alias), 'target': str(target), 'text': None})
    if alias and target and rel not in ('alias', 'copy', 'duplicate') and not new:
        out.append({'relation': 'alias', 'alias': str(alias), 'target': str(target), 'text': None})
    if new and old:
        out.append({'relation': 'replaces', 'new': str(new), 'old': str(old), 'text': None})
    elif old and pick(d, ['file', 'new_file_id', 'doc']) is not None and pick(d, ['replaces', 'supersedes']) is not None:
        out.append({'relation': 'replaces', 'new': str(pick(d, ['file', 'new_file_id', 'doc'])), 'old': str(old), 'text': None})
    txt = pick(d, ['text', 'note', 'message', 'description', 'claim', 'statement'])
    if not out and isinstance(txt, str):
        out.extend(parse_version_note_text(txt))
    return out


def collect_version_notes(case):
    out = []
    rel_keys = {'new', 'old', 'alias', 'target', 'relation', 'replaces', 'supersedes', 'superseded_by', 'replaced_by', 'file', 'doc', 'doc_id', 'text', 'note', 'message', 'description', 'claim', 'statement'}
    for key in ['version_notes', 'version_note', 'admin_notes', 'admin_version_notes', 'administrative_notes', 'revision_notes', 'provenance_notes', 'document_notes', 'catalog_notes', 'version_history', 'version_metadata', 'versions_notes', 'version_notes_table', 'history_notes', 'file_history', 'document_history']:
        v = pick(case, [key])
        if isinstance(v, dict):
            if any(norm_key(k) in rel_keys for k in v):
                out.append({'kind': 'dict', 'data': v, 'origin': key})
            else:
                for k2, vv in v.items():
                    ks = str(k2)
                    if isinstance(vv, str) and vv.strip():
                        txt = vv.strip()
                        if not re.search(r'[;；,，]', ks):
                            txt = ks + ' ' + txt
                        out.append({'kind': 'text', 'text': txt, 'origin': key})
                    elif isinstance(vv, dict):
                        d2 = dict(vv)
                        d2.setdefault('file', k2)
                        out.append({'kind': 'dict', 'data': d2, 'origin': key})
                    elif isinstance(vv, (list, tuple)):
                        for item in vv:
                            if isinstance(item, str) and item.strip():
                                out.append({'kind': 'text', 'text': item, 'origin': key})
                            elif isinstance(item, dict):
                                out.append({'kind': 'dict', 'data': item, 'origin': key})
            continue
        for it in as_list(v):
            if isinstance(it, str) and it.strip():
                out.append({'kind': 'text', 'text': it, 'origin': key})
            elif isinstance(it, dict):
                out.append({'kind': 'dict', 'data': it, 'origin': key})
    v = pick(case, ['notes'])
    for it in as_list(v):
        if isinstance(it, str) and it.strip():
            out.append({'kind': 'text', 'text': it, 'origin': 'notes'})
        elif isinstance(it, dict) and pick(it, ['replaces', 'supersedes', 'superseded_by', 'replaced_by', 'alias_of', 'copy_of', 'duplicate_of', 'new', 'old', 'alias', 'target', 'relation']) is not None:
            out.append({'kind': 'dict', 'data': it, 'origin': 'notes'})
    return out


def collect_aliases(case):
    raw = pick(case, ['aliases', 'file_aliases', 'duplicate_files', 'aliases_map', 'document_aliases', 'alias_map', 'duplicate_map', 'file_alias_map'])
    out = []
    if isinstance(raw, dict):
        for a, t in raw.items():
            if isinstance(t, (list, tuple)):
                for x in t:
                    out.append({'alias': str(x), 'target': str(a), 'origin': 'aliases'})
            else:
                out.append({'alias': str(a), 'target': str(t), 'origin': 'aliases'})
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                a = pick(it, ['alias', 'file', 'name', 'copy', 'duplicate', 'duplicate_file'])
                t = pick(it, ['target', 'canonical', 'of', 'original', 'primary', 'original_file'])
                if a and t:
                    out.append({'alias': str(a), 'target': str(t), 'origin': 'aliases'})
            elif isinstance(it, str) and '=' in it:
                a, t = it.split('=', 1)
                if a.strip() and t.strip():
                    out.append({'alias': a.strip(), 'target': t.strip(), 'origin': 'aliases'})
    return out


def extract_prior_state(case):
    raw = pick(case, ['prior_state', 'prior_progress', 'previous_state', 'progress', 'state', 'resume_state', 'progress_state', 'interrupted_state', 'checkpoint'])
    items = []
    if isinstance(raw, dict):
        if any(norm_key(k) in ('status', 'state', 'stage', 'ref', 'doc', 'annotation', 'annotation_id', 'note_id') for k in raw):
            items = [raw]
        else:
            for k, v in raw.items():
                if isinstance(v, dict):
                    d2 = dict(v)
                    d2.setdefault('ref', k)
                    items.append(d2)
                elif isinstance(v, str):
                    items.append({'ref': k, 'status': v})
    else:
        items = as_list(raw)
    out = []
    for it in items:
        if isinstance(it, dict):
            ann_ref = pick(it, ['annotation', 'annotation_id', 'ann'])
            note_ref = pick(it, ['note_id'])
            doc_ref = pick(it, ['doc', 'document', 'file', 'file_id', 'doc_id', 'filename', 'path'])
            ref = ann_ref if ann_ref is not None else (note_ref if note_ref is not None else doc_ref)
            if ref is None:
                ref = pick(it, ['item', 'target', 'id', 'name', 'ref'])
            status = pick(it, ['status', 'state', 'stage'], 'unknown')
            kind = 'annotation' if ann_ref is not None else ('note' if note_ref is not None else ('doc' if doc_ref is not None else 'item'))
            out.append({'kind': kind, 'ref': str(ref) if ref is not None else None, 'status': str(status), 'note': pick(it, ['note', 'detail', 'comment'])})
        elif isinstance(it, str):
            out.append({'kind': 'item', 'ref': it, 'status': 'unknown', 'note': None})
    return out


def extract_operations(case):
    raw = pick(case, ['operations', 'ops', 'actions', 'tasks', 'requested_operations', 'operation_requests', 'commands'])
    out = []
    for i, it in enumerate(as_list(raw)):
        if isinstance(it, str):
            out.append({'op': it.strip(), 'args': {}, 'index': i})
        elif isinstance(it, dict):
            op = pick(it, ['op', 'operation', 'action', 'operation_type', 'name', 'type'], 'unknown')
            args = pick(it, ['args', 'arguments', 'params', 'parameters', 'input'], {})
            if not args and pick(it, ['query', 'query_text']) is not None:
                args = {'query': pick(it, ['query', 'query_text'])}
            if isinstance(args, dict) and 'filters' not in args and isinstance(pick(it, ['filters']), dict):
                args = dict(args)
                args['filters'] = pick(it, ['filters'])
            out.append({'op': str(op), 'args': args if isinstance(args, dict) else {'value': args}, 'index': i})
    return out


def extract_queries(case):
    raw = None
    for key in ['queries', 'questions', 'searches', 'search_queries', 'information_needs', 'asks', 'search_questions', 'retrieval_questions', 'user_questions']:
        v = pick(case, [key])
        if v:
            raw = v
            break
    items = []
    if isinstance(raw, dict):
        if any(pick(raw, [k]) is not None for k in ['id', 'query', 'text', 'question', 'q', 'prompt', 'kind', 'intent', 'filters']):
            items = [raw]
        else:
            for k, v in raw.items():
                if isinstance(v, str):
                    items.append({'id': k, 'query': v})
                elif isinstance(v, dict):
                    d2 = dict(v)
                    d2.setdefault('id', k)
                    items.append(d2)
    else:
        items = as_list(raw)
    out = []
    for i, it in enumerate(items):
        if isinstance(it, str):
            out.append({'id': 'Q%02d' % (i + 1), 'query': it, 'kind': None, 'filters': {}})
        elif isinstance(it, dict):
            qid = pick(it, ['id', 'qid', 'query_id', 'key'], 'Q%02d' % (i + 1))
            qtext = pick(it, ['query', 'text', 'question', 'q', 'prompt', 'ask', 'statement', 'search', 'search_text', 'query_text', 'request'], '')
            kind = pick(it, ['kind', 'type', 'intent', 'category', 'query_type'])
            filters = pick(it, ['filters', 'filter', 'criteria'], {})
            f2 = dict(filters) if isinstance(filters, dict) else {}
            for fk in ['tags', 'tag', 'entity', 'entities', 'type', 'annotation_type', 'doc', 'doc_id', 'document', 'category', 'categories', 'color', 'colors', 'date_from', 'date_to', 'date', 'after', 'before', 'since', 'until', 'limit', 'top_k', 'author', 'authors', 'year', 'years', 'page', 'page_from', 'page_to', 'page_min', 'page_max', 'doc_group', 'group', 'sort', 'order']:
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


def _step_call(warnings, label, fn, default):
    try:
        return fn()
    except Exception as e:
        warnings.append({'code': label + '_failed', 'detail': truncate(type(e).__name__ + ': ' + str(e), 200)})
        return default


def extract_case(case, case_dir, text_dir=None):
    steps = []
    res_summary = {'path': None, 'declared': False, 'file_count': 0}
    try:
        ri = load_resources(case_dir)
        res_summary = {'path': ri.get('path'), 'declared': bool(ri.get('declared')), 'file_count': len(ri.get('files') or [])}
    except Exception:
        pass
    docs, doc_warnings = _step_call(steps, 'extract_docs', lambda: extract_docs(case, case_dir, text_dir), ([], []))
    if not isinstance(docs, list):
        docs = []
    if not isinstance(doc_warnings, list):
        doc_warnings = []
    lookup = _step_call(steps, 'build_doc_lookup', lambda: build_doc_lookup(docs), {})
    legend_colors, legend_types = _step_call(steps, 'parse_legend', lambda: parse_legend(case), ({}, {}))
    entities = _step_call(steps, 'parse_entities', lambda: parse_entities(case), [])
    annotations, ann_warnings = _step_call(steps, 'extract_annotations', lambda: extract_annotations(case, docs, lookup, legend_colors, legend_types), ([], []))
    contract = _step_call(steps, 'parse_contract', lambda: parse_contract(case), {'fields': [], 'declared': False, 'extras': {}})
    case_id = _step_call(steps, 'case_id', lambda: pick(case, ['case_id', 'id', 'caseid', 'challenge_case_id'], 'unknown-case'), 'unknown-case')
    rules = _step_call(steps, 'rules', lambda: pick(case, ['rules', 'options', 'config', 'settings'], {}), {})
    queries = _step_call(steps, 'extract_queries', lambda: extract_queries(case), [])
    operations = _step_call(steps, 'extract_operations', lambda: extract_operations(case), [])
    prior_state = _step_call(steps, 'extract_prior_state', lambda: extract_prior_state(case), [])
    version_notes = _step_call(steps, 'collect_version_notes', lambda: collect_version_notes(case), [])
    aliases = _step_call(steps, 'collect_aliases', lambda: collect_aliases(case), [])
    input_files = _step_call(steps, 'scan_input_inventory', lambda: scan_input_inventory(case_dir, docs), [])
    if not isinstance(annotations, list):
        annotations = []
    return {
        'case_id': str(case_id) if case_id not in (None, '') else 'unknown-case',
        'title': _step_call(steps, 'title', lambda: pick(case, ['title', 'name']), None),
        'as_of': _step_call(steps, 'as_of', lambda: pick(case, ['as_of', 'now', 'today']), None),
        'docs': docs, 'annotations': annotations,
        'legend_colors': legend_colors if isinstance(legend_colors, dict) else {},
        'legend_types': legend_types if isinstance(legend_types, dict) else {},
        'entities': entities if isinstance(entities, list) else [],
        'contract': contract if isinstance(contract, dict) else {'fields': [], 'declared': False, 'extras': {}},
        'queries': queries if isinstance(queries, list) else [],
        'operations': operations if isinstance(operations, list) else [],
        'prior_state': prior_state if isinstance(prior_state, list) else [],
        'rules': rules if isinstance(rules, dict) else {},
        'version_notes': version_notes if isinstance(version_notes, list) else [],
        'aliases': aliases if isinstance(aliases, list) else [],
        'warnings': list(doc_warnings) + list(ann_warnings if isinstance(ann_warnings, list) else []) + steps,
        'case_keys': sorted(str(k) for k in case.keys()) if isinstance(case, dict) else [],
        'input_files': input_files if isinstance(input_files, list) else [],
        'resources': res_summary,
    }
