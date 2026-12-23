'''Deterministic text and paragraph extraction for library-qa.

Every paragraph carries enough locator data to recompute its exact text from
the source bytes. Restricted files are never passed to this module.
'''
import csv
import io
import json
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

KIND_BY_EXT = {
    '.md': 'markdown', '.markdown': 'markdown', '.txt': 'text', '.text': 'text', '.log': 'text',
    '.rst': 'text', '.tex': 'text', '.bib': 'text', '.yaml': 'text', '.yml': 'text', '.ini': 'text',
    '.csv': 'csv', '.tsv': 'csv', '.json': 'json', '.jsonl': 'json', '.ndjson': 'json',
    '.html': 'html', '.htm': 'html', '.xml': 'xml', '.svg': 'xml',
    '.docx': 'docx', '.xlsx': 'xlsx', '.pptx': 'pptx', '.pdf': 'pdf',
    '.doc': 'legacy_office', '.xls': 'legacy_office', '.ppt': 'legacy_office',
}

def classify(name):
    return KIND_BY_EXT.get(Path(str(name)).suffix.lower(), 'binary')

def decode_bytes(data):
    if data.startswith(b'\xef\xbb\xbf'):
        return data[3:].decode('utf-8', errors='replace'), 'utf-8-sig', []
    if data.startswith(b'\xff\xfe') or data.startswith(b'\xfe\xff'):
        try:
            return data.decode('utf-16'), 'utf-16', []
        except UnicodeDecodeError:
            pass
    try:
        return data.decode('utf-8'), 'utf-8', []
    except UnicodeDecodeError:
        pass
    probe = data[:4096]
    if b'\x00' in probe:
        return None, 'binary', ['nul_bytes_detected']
    ctrl = sum(1 for b in probe if b < 9 or (13 < b < 32))
    if probe and ctrl / len(probe) > 0.05:
        return None, 'binary', ['control_bytes_detected']
    return data.decode('latin-1'), 'latin-1', ['non_utf8_fallback_latin1']

def _parse_scalar(v):
    s = v.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1]
    if s.startswith('[') and s.endswith(']'):
        out = []
        for x in s[1:-1].split(','):
            x = x.strip()
            if len(x) >= 2 and x[0] == x[-1] and x[0] in ('"', "'"):
                x = x[1:-1]
            if x:
                out.append(x)
        return out
    low = s.lower()
    if low in ('true', 'yes'):
        return True
    if low in ('false', 'no'):
        return False
    return s

def _front_matter(lines):
    if lines and lines[0].strip() == '---':
        for j in range(1, min(len(lines), 60)):
            if lines[j].strip() in ('---', '...'):
                meta = {}
                for ln in lines[1:j]:
                    if ':' in ln and not ln.lstrip().startswith('#'):
                        k, v = ln.split(':', 1)
                        k = k.strip().lower()
                        v = v.strip()
                        if k and v:
                            meta[k] = _parse_scalar(v)
                return meta, j + 1
    return {}, 0

HINT_RE = re.compile(r'^\s*(version|status|state|supersedes|replaces|superseded_by|replaced_by|alias_of|duplicate_of|doc_id|document_id|title|date|permission|access)\s*:\s*(.+?)\s*$', re.I)

def _header_hints(lines, start):
    hints = {}
    for ln in lines[start:start + 30]:
        m = HINT_RE.match(ln)
        if m:
            k = m.group(1).lower()
            if k not in hints:
                hints[k] = m.group(2).strip()[:200]
    return hints

def _markdown_paragraphs(lines, first_idx):
    paras = []
    stack = []
    i = first_idx
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith('```') or s.startswith('~~~'):
            fence = s[:3]
            j = i + 1
            buf = [lines[i]]
            while j < n:
                buf.append(lines[j])
                if lines[j].strip().startswith(fence):
                    break
                j += 1
            if j >= n:
                j = n - 1
            paras.append({'kind': 'code', 'text': '\n'.join(buf), 'line_start': i + 1, 'line_end': j + 1, 'heading': ' > '.join(stack)})
            i = j + 1
            continue
        if s.startswith('#'):
            m = re.match(r'^(#{1,6})\s+(.*)$', s)
            if m:
                level = len(m.group(1))
                title = m.group(2).strip().rstrip('#').strip()
                while len(stack) >= level:
                    stack.pop()
                stack.append(title)
                paras.append({'kind': 'heading', 'text': s, 'line_start': i + 1, 'line_end': i + 1, 'heading': ' > '.join(stack)})
                i += 1
                continue
        j = i + 1
        while j < n and lines[j].strip():
            j += 1
        text = '\n'.join(lines[i:j]).strip()
        all_list = all(re.match(r'^\s*([-*+]|\d+[.)])\s+', lines[k]) for k in range(i, j))
        all_table = (j - i) >= 2 and all(lines[k].strip().startswith('|') for k in range(i, j))
        kind = 'list' if all_list else ('table' if all_table else 'para')
        paras.append({'kind': kind, 'text': text, 'line_start': i + 1, 'line_end': j, 'heading': ' > '.join(stack)})
        i = j
    return paras

def _plain_paragraphs(lines, first_idx):
    paras = []
    i = first_idx
    n = len(lines)
    while i < n:
        if not lines[i].strip():
            i += 1
            continue
        j = i + 1
        while j < n and lines[j].strip():
            j += 1
        text = '\n'.join(lines[i:j]).strip()
        paras.append({'kind': 'para', 'text': text, 'line_start': i + 1, 'line_end': j})
        i = j
    return paras

def _csv_extract(text):
    lines = text.splitlines()
    sample = '\n'.join(lines[:10])
    delim = ','
    for cand in (',', ';', '\t', '|'):
        if sample.count(cand) > sample.count(delim):
            delim = cand
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    paras = []
    header = None
    row_no = 0
    for idx, row in enumerate(rows, 1):
        if not row or not any(c.strip() for c in row):
            continue
        if header is None:
            header = [c.strip() or ('col%d' % (k + 1)) for k, c in enumerate(row)]
            continue
        row_no += 1
        parts = []
        for k, val in enumerate(row):
            name = header[k] if k < len(header) else ('col%d' % (k + 1))
            v = val.strip()
            if v:
                parts.append(name + '=' + v)
        if parts:
            paras.append({'kind': 'csv_row', 'text': '; '.join(parts), 'line_start': idx, 'line_end': idx, 'row': row_no})
    return paras, {'delimiter': delim, 'header': header or []}

def _fmt_scalar(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if v is None:
        return 'null'
    return str(v)

def _json_paragraphs(obj):
    paras = []
    def walk(node, pointer, key):
        if isinstance(node, dict):
            if node and all(not isinstance(v, (dict, list)) for v in node.values()):
                text = '; '.join(str(k) + '=' + _fmt_scalar(v) for k, v in node.items())
                paras.append({'kind': 'json_object', 'text': text, 'pointer': pointer or '/'})
                return
            for k, v in node.items():
                esc = str(k).replace('~', '~0').replace('/', '~1')
                walk(v, pointer + '/' + esc, str(k))
        elif isinstance(node, list):
            if node and all(not isinstance(v, (dict, list)) for v in node):
                name = key or 'item'
                for idx, v in enumerate(node):
                    paras.append({'kind': 'json_value', 'text': '%s[%d]=%s' % (name, idx, _fmt_scalar(v)), 'pointer': pointer + '/' + str(idx)})
                return
            for idx, v in enumerate(node):
                walk(v, pointer + '/' + str(idx), key)
        else:
            name = key or 'value'
            paras.append({'kind': 'json_value', 'text': '%s=%s' % (name, _fmt_scalar(node)), 'pointer': pointer or '/'})
    walk(obj, '', '')
    return paras

def _jsonl_paragraphs(text):
    paras = []
    for ln_no, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            return None
        for p in _json_paragraphs(obj):
            q = dict(p)
            q['pointer'] = 'L%d%s' % (ln_no, q.get('pointer', ''))
            q['line_start'] = ln_no
            q['line_end'] = ln_no
            paras.append(q)
    return paras

class _BlockText(HTMLParser):
    BLOCK = {'p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'tr', 'td', 'th', 'title', 'br', 'section', 'article', 'blockquote', 'pre', 'table', 'dt', 'dd'}
    SKIP = {'script', 'style', 'noscript'}
    HEAD = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'title'}
    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.blocks = []
        self.buf = []
        self.cur = ''
        self.skip_depth = 0
    def flush(self):
        text = re.sub(r'\s+', ' ', ''.join(self.buf)).strip()
        if text:
            self.blocks.append((self.cur, text))
        self.buf = []
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK:
            self.flush()
            if tag in self.HEAD:
                self.cur = tag
    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK:
            self.flush()
            if tag in self.HEAD:
                self.cur = ''
    def handle_data(self, data):
        if not self.skip_depth:
            self.buf.append(data)

def _html_paragraphs(text):
    parser = _BlockText()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        pass
    parser.flush()
    paras = []
    for tag, block in parser.blocks:
        paras.append({'kind': 'html_heading' if tag in _BlockText.HEAD else 'html_block', 'text': block})
    return paras

def _xml_paragraphs(text):
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    paras = []
    def walk(el, path):
        tag = el.tag.split('}')[-1] if isinstance(el.tag, str) else 'node'
        kids = list(el)
        here = path + '/' + tag
        if not kids:
            t = (el.text or '').strip()
            if t:
                paras.append({'kind': 'xml_leaf', 'text': tag + ': ' + t, 'pointer': here})
            return
        for idx, ch in enumerate(kids, 1):
            walk(ch, here + '[%d]' % idx)
    walk(root, '')
    return paras

def _zip_read(zf, name):
    try:
        return zf.read(name)
    except KeyError:
        return None

def _extract_docx(data, res):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        res['text_status'] = 'unreadable'
        res['extractor'] = 'docx_zip'
        res['warnings'].append('bad_zip_container')
        return res
    with zf:
        xml = _zip_read(zf, 'word/document.xml')
        if xml is None:
            res['text_status'] = 'unreadable'
            res['extractor'] = 'docx_xml'
            res['warnings'].append('missing_word_document_xml')
            return res
        try:
            root = ET.fromstring(xml)
        except ET.ParseError:
            res['text_status'] = 'parse_error'
            res['extractor'] = 'docx_xml'
            res['warnings'].append('docx_xml_parse_failed')
            return res
        wns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        wt = '{%s}t' % wns
        wval = '{%s}val' % wns
        ns = {'w': wns}
        paras = []
        body = root.find('w:body', ns)
        for el in list(body) if body is not None else []:
            tag = el.tag.split('}')[-1]
            if tag == 'p':
                text = ''.join(t.text or '' for t in el.iter(wt)).strip()
                if not text:
                    continue
                style = ''
                ppr = el.find('w:pPr/w:pStyle', ns)
                if ppr is not None:
                    style = ppr.get(wval, '')
                low = style.lower()
                kind = 'heading' if low.startswith('heading') or low == 'title' else 'docx_para'
                paras.append({'kind': kind, 'text': text, 'style': style})
            elif tag == 'tbl':
                for row in el.findall('w:tr', ns):
                    cells = []
                    for tc in row.findall('w:tc', ns):
                        ct = ''.join(t.text or '' for t in tc.iter(wt)).strip()
                        cells.append(ct)
                    if any(cells):
                        paras.append({'kind': 'table_row', 'text': ' | '.join(cells)})
        res['paragraphs'] = paras
        res['extractor'] = 'docx_xml'
        return res

def _col_index(ref):
    m = re.match(r'([A-Z]+)', ref or '')
    if not m:
        return 0
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n

def _extract_xlsx(data, res):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        res['text_status'] = 'unreadable'
        res['extractor'] = 'xlsx_zip'
        res['warnings'].append('bad_zip_container')
        return res
    with zf:
        shared = []
        ss = _zip_read(zf, 'xl/sharedStrings.xml')
        if ss:
            try:
                for si in ET.fromstring(ss):
                    if si.tag.split('}')[-1] != 'si':
                        continue
                    shared.append(''.join(t.text or '' for t in si.iter() if t.tag.split('}')[-1] == 't'))
            except ET.ParseError:
                res['warnings'].append('shared_strings_parse_failed')
        rels = {}
        rel_xml = _zip_read(zf, 'xl/_rels/workbook.xml.rels')
        if rel_xml:
            try:
                for rel in ET.fromstring(rel_xml):
                    rid = rel.get('Id')
                    tgt = (rel.get('Target') or '').lstrip('/')
                    if rid and tgt:
                        if not tgt.startswith('xl/'):
                            tgt = 'xl/' + tgt
                        rels[rid] = tgt
            except ET.ParseError:
                pass
        sheets = []
        wb = _zip_read(zf, 'xl/workbook.xml')
        if wb:
            try:
                for el in ET.fromstring(wb).iter():
                    if el.tag.split('}')[-1] != 'sheet':
                        continue
                    rid = None
                    for k, v in el.attrib.items():
                        if k.split('}')[-1] == 'id':
                            rid = v
                    sheets.append((el.get('name', 'Sheet'), rels.get(rid, '')))
            except ET.ParseError:
                res['warnings'].append('workbook_xml_parse_failed')
        names = sorted(n for n in zf.namelist() if n.startswith('xl/worksheets/') and n.endswith('.xml'))
        if not sheets:
            sheets = [(Path(n).stem, n) for n in names]
        paras = []
        for sname, target in sheets:
            if not target or target not in zf.namelist():
                continue
            try:
                root = ET.fromstring(zf.read(target))
            except ET.ParseError:
                res['warnings'].append('sheet_parse_failed: ' + target)
                continue
            for row in root.iter():
                if row.tag.split('}')[-1] != 'row':
                    continue
                cells = []
                for c in row:
                    if c.tag.split('}')[-1] != 'c':
                        continue
                    ref = c.get('r', '')
                    ctype = c.get('t', '')
                    val = None
                    for ch in c:
                        ctag = ch.tag.split('}')[-1]
                        if ctag == 'v':
                            val = ch.text
                        elif ctag == 'is':
                            val = ''.join(t.text or '' for t in ch.iter() if t.tag.split('}')[-1] == 't')
                    if val is None:
                        continue
                    if ctype == 's':
                        try:
                            val = shared[int(val)]
                        except (ValueError, IndexError):
                            val = ''
                    sv = str(val).strip()
                    if not sv:
                        continue
                    cells.append((_col_index(ref), ref or ('col%d' % (len(cells) + 1)), sv))
                if cells:
                    cells.sort(key=lambda x: (x[0], x[1]))
                    rno = row.get('r', '?')
                    body = '; '.join(c[1] + '=' + c[2] for c in cells)
                    paras.append({'kind': 'sheet_row', 'text': '%s!row%s: %s' % (sname, rno, body), 'sheet': sname, 'pointer': '%s!row%s' % (sname, rno)})
        res['paragraphs'] = paras
        res['extractor'] = 'xlsx_xml'
        return res

def _extract_pptx(data, res):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        res['text_status'] = 'unreadable'
        res['extractor'] = 'pptx_zip'
        res['warnings'].append('bad_zip_container')
        return res
    with zf:
        slides = []
        for n in zf.namelist():
            m = re.match(r'^ppt/slides/slide(\d+)\.xml$', n)
            if m:
                slides.append((int(m.group(1)), n))
        slides.sort()
        paras = []
        for num, n in slides:
            try:
                root = ET.fromstring(zf.read(n))
            except ET.ParseError:
                res['warnings'].append('slide_parse_failed: slide%d' % num)
                continue
            for sp in root.iter():
                if sp.tag.split('}')[-1] != 'p':
                    continue
                txt = ''.join(t.text or '' for t in sp.iter() if t.tag.split('}')[-1] == 't').strip()
                if txt:
                    paras.append({'kind': 'slide_text', 'text': txt, 'page': num})
        res['paragraphs'] = paras
        res['extractor'] = 'pptx_xml'
        return res

def _pdf_decode_string(raw):
    if raw.startswith(b'\xfe\xff'):
        try:
            return raw[2:].decode('utf-16-be')
        except UnicodeDecodeError:
            return ''
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode('cp1252')
    except UnicodeDecodeError:
        return raw.decode('latin-1', errors='replace')

def _pdf_read_literal(content, i):
    depth = 0
    out = bytearray()
    n = len(content)
    while i < n:
        b = content[i]
        if b == 0x5c:
            i += 1
            if i >= n:
                break
            e = content[i]
            simple = {0x6e: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12, 0x28: 40, 0x29: 41, 0x5c: 92}
            if e in simple:
                out.append(simple[e])
                i += 1
            elif 0x30 <= e <= 0x37:
                digits = bytes([e])
                i += 1
                for _ in range(2):
                    if i < n and 0x30 <= content[i] <= 0x37:
                        digits += bytes([content[i]])
                        i += 1
                    else:
                        break
                out.append(int(digits, 8) & 0xFF)
            elif e == 13:
                i += 1
                if i < n and content[i] == 10:
                    i += 1
            elif e == 10:
                i += 1
            else:
                out.append(e)
                i += 1
            continue
        if b == 0x28:
            depth += 1
            if depth > 1:
                out.append(b)
            i += 1
            continue
        if b == 0x29:
            depth -= 1
            if depth == 0:
                return bytes(out), i + 1
            out.append(b)
            i += 1
            continue
        out.append(b)
        i += 1
    return bytes(out), i

def _pdf_content_text(content):
    lines = []
    cur = []
    pending = []
    i = 0
    n = len(content)
    def flush():
        if cur:
            line = ''.join(cur).strip()
            if line:
                lines.append(line)
            del cur[:]
    while i < n:
        b = content[i]
        if b == 0x28:
            raw, i = _pdf_read_literal(content, i)
            pending.append(_pdf_decode_string(raw))
            continue
        if b == 0x3c and i + 1 < n and content[i + 1] != 0x3c:
            j = content.find(b'>', i + 1)
            if j < 0:
                break
            hx = re.sub(rb'\s+', b'', content[i + 1:j])
            try:
                raw = bytes.fromhex(hx.decode('ascii'))
            except (ValueError, UnicodeDecodeError):
                raw = b''
            pending.append(_pdf_decode_string(raw))
            i = j + 1
            continue
        if b == 0x3c and i + 1 < n and content[i + 1] == 0x3c:
            i += 2
            continue
        if (65 <= b <= 90) or (97 <= b <= 122) or b in (0x2a, 0x27, 0x22):
            j = i
            while j < n and ((65 <= content[j] <= 90) or (97 <= content[j] <= 122) or content[j] in (0x2a, 0x27, 0x22)):
                j += 1
            tok = content[i:j].decode('latin-1')
            i = j
            if tok in ('Tj', 'TJ', "'", '"'):
                cur.append(''.join(pending))
                pending = []
            elif tok in ('Td', 'TD', 'T*', 'Tm', 'ET'):
                flush()
                pending = []
            else:
                pending = []
            continue
        i += 1
    flush()
    return '\n'.join(lines)

def _pdf_builtin_text(data):
    chunks = []
    for m in re.finditer(rb'stream\r?\n', data):
        start = m.end()
        end = data.find(b'endstream', start)
        if end < 0:
            continue
        raw = data[start:end]
        hdr_start = data.rfind(b'obj', 0, m.start())
        hdr = data[max(0, hdr_start):m.start()] if hdr_start >= 0 else b''
        if b'/Image' in hdr or b'/FontFile' in hdr or b'/XRef' in hdr or b'/Metadata' in hdr:
            continue
        if b'FlateDecode' in hdr:
            try:
                dec = zlib.decompress(raw.rstrip(b'\r\n'))
            except zlib.error:
                try:
                    dec = zlib.decompressobj().decompress(raw)
                except zlib.error:
                    continue
        else:
            dec = raw
        if b'BT' not in dec and b'Tj' not in dec and b'TJ' not in dec:
            continue
        txt = _pdf_content_text(dec)
        if txt.strip():
            chunks.append(txt)
    return '\n'.join(chunks).strip()

def _printable_ok(text):
    s = text.strip()
    if len(s) < 2:
        return False
    good = sum(1 for ch in s if ch.isprintable() or ch in '\n\t')
    return (good / len(s)) >= 0.75

def _pdf_paras_from_text(text):
    paras = []
    for pidx, ptxt in enumerate(text.split('\f'), 1):
        lines = ptxt.splitlines()
        i = 0
        n = len(lines)
        while i < n:
            if not lines[i].strip():
                i += 1
                continue
            j = i + 1
            while j < n and lines[j].strip():
                j += 1
            paras.append({'kind': 'pdf_para', 'text': '\n'.join(lines[i:j]).strip(), 'page': pidx})
            i = j
    return paras

def _extract_pdf(name, data, res, full_path=None):
    import shutil
    import subprocess
    res['extractor'] = 'pdf_none'
    if b'/Encrypt' in data[:20000]:
        res['text_status'] = 'encrypted'
        res['warnings'].append('pdf_encrypted: text extraction skipped')
        return res
    text = None
    tool = None
    try:
        tool = shutil.which('pdftotext')
    except Exception:
        tool = None
    if tool and full_path:
        try:
            cp = subprocess.run([tool, '-layout', '-enc', 'UTF-8', str(full_path), '-'], capture_output=True, timeout=30)
            if cp.returncode == 0:
                out = cp.stdout.decode('utf-8', errors='replace')
                if out.strip():
                    text = out
                    res['extractor'] = 'pdftotext'
        except (OSError, subprocess.SubprocessError, ValueError):
            text = None
    if not text and full_path:
        p = Path(full_path)
        for cand in (p.with_suffix('.txt'), p.with_suffix('.ocr.txt'), Path(str(p) + '.txt')):
            try:
                if cand.is_file() and cand.resolve() != p.resolve():
                    dec, _, _ = decode_bytes(cand.read_bytes())
                    if dec and dec.strip():
                        text = dec
                        res['extractor'] = 'sibling_text: ' + cand.name
                        res['warnings'].append('pdf_text_from_sibling_file: derived text, confirm against the PDF')
                        break
            except OSError:
                continue
    if not text:
        bt = _pdf_builtin_text(data)
        if bt and _printable_ok(bt):
            paras = []
            for p in _plain_paragraphs(bt.splitlines(), 0):
                paras.append({'kind': 'pdf_para', 'text': p['text'], 'page': None, 'page_recovered': False})
            res['paragraphs'] = paras
            res['extractor'] = 'builtin_pdf_streams'
            res['warnings'].append('pdf_text_best_effort: glyph mapping and page numbers not recovered; confirm against rendered pages')
            return res
    if text:
        res['paragraphs'] = _pdf_paras_from_text(text)
        return res
    res['text_status'] = 'no_text_layer'
    res['warnings'].append('pdf_no_text_layer: no extractable text (likely scanned image); use OCR or a pdf-text tool')
    return res

def _finalize(res):
    for i, p in enumerate(res.get('paragraphs') or [], 1):
        p['i'] = i
    if res.get('text_status') == 'ok' and not res.get('paragraphs'):
        res['text_status'] = 'empty'
    return res

def _extract_office(kind, data, res):
    if kind == 'docx':
        return _extract_docx(data, res)
    if kind == 'xlsx':
        return _extract_xlsx(data, res)
    return _extract_pptx(data, res)

def extract_bytes(name, data, full_path=None):
    suffix = Path(str(name)).suffix.lower()
    kind = classify(name)
    res = {'kind': kind, 'text_status': 'ok', 'encoding': None, 'extractor': None, 'paragraphs': [], 'embedded_meta': {}, 'hints': {}, 'warnings': [], 'details': {}}
    if len(data) == 0:
        res['text_status'] = 'empty'
        res['extractor'] = 'none'
        return res
    if kind in ('markdown', 'text', 'csv', 'json', 'html', 'xml'):
        text, enc, warns = decode_bytes(data)
        if text is None:
            res['text_status'] = 'unsupported'
            res['extractor'] = 'binary_probe'
            res['warnings'] = warns
            return res
        res['encoding'] = enc
        res['warnings'].extend(warns)
        lines = text.splitlines()
        if kind == 'markdown':
            fm, start = _front_matter(lines)
            res['embedded_meta'] = fm
            res['hints'] = _header_hints(lines, start)
            res['paragraphs'] = _markdown_paragraphs(lines, start)
            res['extractor'] = 'markdown_blocks'
        elif kind == 'text':
            res['hints'] = _header_hints(lines, 0)
            res['paragraphs'] = _plain_paragraphs(lines, 0)
            res['extractor'] = 'text_paragraphs'
        elif kind == 'csv':
            paras, det = _csv_extract(text)
            res['paragraphs'] = paras
            res['details'] = det
            res['extractor'] = 'csv_rows'
        elif kind == 'json':
            if suffix in ('.jsonl', '.ndjson'):
                paras = _jsonl_paragraphs(text)
                if paras is None:
                    res['text_status'] = 'parse_error'
                    res['warnings'].append('jsonl_parse_failed: falling back to raw lines')
                    res['paragraphs'] = _plain_paragraphs(lines, 0)
                    res['extractor'] = 'text_fallback'
                else:
                    res['paragraphs'] = paras
                    res['extractor'] = 'jsonl_structure'
            else:
                try:
                    obj = json.loads(text)
                except json.JSONDecodeError as exc:
                    res['text_status'] = 'parse_error'
                    res['warnings'].append('json_parse_failed at line %d: %s' % (exc.lineno, exc.msg))
                    res['paragraphs'] = _plain_paragraphs(lines, 0)
                    res['extractor'] = 'text_fallback'
                else:
                    res['paragraphs'] = _json_paragraphs(obj)
                    res['extractor'] = 'json_structure'
        elif kind == 'html':
            res['paragraphs'] = _html_paragraphs(text)
            res['extractor'] = 'html_blocks'
        else:
            paras = _xml_paragraphs(text)
            if paras is None:
                res['warnings'].append('xml_parse_failed: falling back to tag strip')
                res['paragraphs'] = _html_paragraphs(text)
                res['extractor'] = 'xml_tag_strip'
            else:
                res['paragraphs'] = paras
                res['extractor'] = 'xml_leaves'
        return _finalize(res)
    if kind in ('docx', 'xlsx', 'pptx'):
        return _finalize(_extract_office(kind, data, res))
    if kind == 'pdf':
        return _finalize(_extract_pdf(name, data, res, full_path))
    if kind == 'legacy_office':
        res['text_status'] = 'unsupported'
        res['extractor'] = 'none'
        res['warnings'].append('legacy_binary_office_not_supported: convert to a modern format or export text')
        return res
    text, enc, warns = decode_bytes(data)
    if text is None:
        res['text_status'] = 'unsupported'
        res['extractor'] = 'binary_probe'
        res['warnings'] = warns
        return res
    res['kind'] = 'text'
    res['extractor'] = 'text_fallback'
    res['encoding'] = enc
    res['warnings'] = warns
    res['paragraphs'] = _plain_paragraphs(text.splitlines(), 0)
    return _finalize(res)

def extract_path(path):
    p = Path(path)
    kind = classify(p.name)
    try:
        data = p.read_bytes()
    except OSError as exc:
        return {'kind': kind, 'text_status': 'unreadable', 'encoding': None, 'extractor': 'none', 'paragraphs': [], 'embedded_meta': {}, 'hints': {}, 'warnings': ['read_error: ' + exc.__class__.__name__], 'details': {}}
    return extract_bytes(p.name, data, str(p))
