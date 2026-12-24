"""se_plan.py - source text model, evidence/numeric checks, plan validation and deterministic auto planning."""
import glob
import hashlib
import html as _html
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib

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


def _pdf_external(path):
    tool = shutil.which('pdftotext')
    if not tool:
        return None, None
    last_err = None
    for args in ([tool, '-enc', 'UTF-8', path, '-'],
                 [tool, '-layout', '-enc', 'UTF-8', path, '-']):
        try:
            r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        except Exception as exc:
            last_err = 'pdftotext could not run: %s' % str(exc)[:100]
            continue
        if r.returncode != 0:
            last_err = 'pdftotext exited with code %d' % r.returncode
            continue
        txt = r.stdout.decode('utf8', 'replace')
        if txt.strip():
            return txt, None
    return None, last_err


def _pdf_ocr(path, max_pages=4):
    """Optional OCR fallback for scanned/image-only PDFs using poppler rasterizer + tesseract."""
    tesseract = shutil.which('tesseract')
    raster = shutil.which('pdftoppm') or shutil.which('pdftocairo')
    if not tesseract or not raster:
        return None, None
    tmpdir = tempfile.mkdtemp(prefix='se_ocr_')
    try:
        prefix = os.path.join(tmpdir, 'page')
        cmd = [raster, '-png', '-r', '200', '-f', '1', '-l', str(max_pages), path, prefix]
        try:
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        except Exception as exc:
            return None, 'OCR rasterization failed: %s' % str(exc)[:80]
        images = sorted(glob.glob(prefix + '*.png'))
        if not images:
            return None, None
        texts, used_lang = [], 'eng'
        for img in images[:max_pages]:
            got = ''
            for lang in (None, 'chi_sim+eng'):
                cmd = [tesseract, img, 'stdout']
                if lang:
                    cmd += ['-l', lang]
                try:
                    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=40)
                except Exception:
                    continue
                if r.returncode == 0:
                    cand = r.stdout.decode('utf8', 'replace').strip()
                    if cand:
                        got = cand
                        used_lang = lang or 'eng'
                        break
            if got:
                texts.append(got)
        text = '\n\n'.join(texts).strip()
        if text:
            return text, 'text recognised with tesseract OCR (%s, %d page(s); verify wording manually)' % (used_lang, len(texts))
        return None, None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _pdf_lib_extract(path):
    """Optional fallback: use pypdf/PyPDF2/pdfminer/fitz only if the runtime already provides them."""
    for mod in ('pypdf', 'PyPDF2'):
        try:
            m = __import__(mod)
            reader = m.PdfReader(path)
            parts = []
            for pg in reader.pages:
                try:
                    parts.append(pg.extract_text() or '')
                except Exception:
                    parts.append('')
            text = '\n'.join(parts)
            if text.strip():
                return text
        except Exception:
            continue
    try:
        from pdfminer.high_level import extract_text
        text = extract_text(path) or ''
        if text.strip():
            return text
    except Exception:
        pass
    try:
        import fitz
        doc = fitz.open(path)
        text = '\n'.join(pg.get_text() for pg in doc)
        if text.strip():
            return text
    except Exception:
        pass
    return None


def _pdf_stream_bytes(body):
    m = re.search(rb'stream\r?\n', body)
    if not m:
        return None
    head = body[:m.start()]
    raw = body[m.end():]
    e = raw.rfind(b'endstream')
    if e != -1:
        raw = raw[:e]
    raw = raw.rstrip(b'\r\n')
    if b'FlateDecode' in head:
        for fn in (zlib.decompress, lambda b: zlib.decompressobj().decompress(b)):
            try:
                return fn(raw)
            except Exception:
                continue
        return None
    if b'ASCIIHexDecode' in head:
        hx = re.sub(rb'[^0-9A-Fa-f]', b'', raw.split(b'>')[0])
        try:
            return bytes.fromhex(hx.decode('ascii'))
        except Exception:
            return None
    return raw


def _parse_cmap(text):
    cmap = {}
    for m in re.finditer(r'beginbfchar(.*?)endbfchar', text, re.S):
        for a, b in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', m.group(1)):
            try:
                bs = bytes.fromhex(b if len(b) % 2 == 0 else '0' + b)
                cmap[int(a, 16)] = bs.decode('utf-16-be', 'replace')
            except Exception:
                pass
    for m in re.finditer(r'beginbfrange(.*?)endbfrange', text, re.S):
        body = m.group(1)
        for a, b, c in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', body):
            try:
                lo, hi, st = int(a, 16), int(b, 16), int(c, 16)
                for i in range(min(hi - lo + 1, 4096)):
                    cmap[lo + i] = chr(st + i) if st + i <= 0x10FFFF else ''
            except Exception:
                pass
        for a, b, arr in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]', body, re.S):
            try:
                lo = int(a, 16)
                for i, v in enumerate(re.findall(r'<([0-9A-Fa-f]+)>', arr)):
                    bs = bytes.fromhex(v if len(v) % 2 == 0 else '0' + v)
                    cmap[lo + i] = bs.decode('utf-16-be', 'replace')
            except Exception:
                pass
    return cmap


def _decode_pdf_literal(raw):
    out = bytearray()
    esc = {110: 10, 114: 13, 116: 9, 98: 8, 102: 12, 40: 40, 41: 41, 92: 92}
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 92 and i + 1 < len(raw):
            nx = raw[i + 1]
            if nx in esc:
                out.append(esc[nx]); i += 2; continue
            if 48 <= nx <= 55:
                j = i + 1; digs = b''
                while j < len(raw) and len(digs) < 3 and 48 <= raw[j] <= 55:
                    digs += bytes([raw[j]]); j += 1
                out.append(int(digs, 8) & 0xff); i = j; continue
            if nx in (10, 13):
                i += 2; continue
            out.append(nx); i += 2; continue
        out.append(c); i += 1
    return bytes(out)


def _pdf_decode_codes(data, cmap):
    if not data:
        return ''
    if cmap:
        two = any(k > 255 for k in cmap)
        out = []
        if two:
            for i in range(0, len(data) - 1, 2):
                code = (data[i] << 8) | data[i + 1]
                out.append(cmap.get(code, ''))
        else:
            for b in data:
                out.append(cmap.get(b, chr(b) if 32 <= b < 127 else ' '))
        return ''.join(out)
    if data.startswith(b'\xfe\xff'):
        return data[2:].decode('utf-16-be', 'replace')
    try:
        return data.decode('cp1252')
    except Exception:
        return data.decode('latin-1', 'replace')


def _pdf_decode_string(tok, cmap):
    if tok.startswith(b'(') and tok.endswith(b')'):
        data = _decode_pdf_literal(tok[1:-1])
    elif tok.startswith(b'<') and not tok.startswith(b'<<'):
        hx = re.sub(rb'[^0-9A-Fa-f]', b'', tok[1:-1])
        try:
            data = bytes.fromhex(hx.decode('ascii'))
        except Exception:
            return ''
    else:
        return ''
    return _pdf_decode_codes(data, cmap)


_PDF_TOK = re.compile(rb'\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>|<<|>>|\[|\]|/[^\s/\[\]<>()]+|[A-Za-z\'"*]+|-?\d+(?:\.\d+)?')


def _pdf_stream_text(data, font_map, cmaps):
    tokens = []
    arr = None
    for m in _PDF_TOK.finditer(data or b''):
        tok = m.group(0)
        if tok == b'[':
            arr = []
            continue
        if tok == b']':
            tokens.append(('arr', arr or []))
            arr = None
            continue
        if arr is not None:
            arr.append(tok)
            continue
        tokens.append(('tok', tok))
    res = []
    cur_cmap = None
    last_font = None
    i = 0
    n = len(tokens)
    while i < n:
        kind, tok = tokens[i]
        if kind == 'arr':
            op = tokens[i + 1][1] if i + 1 < n and tokens[i + 1][0] == 'tok' else b''
            if op in (b'TJ', b"'"):
                if op == b"'":
                    res.append('\n')
                for el in tok:
                    res.append(_pdf_decode_string(el, cur_cmap))
            i += 2
            continue
        if tok.startswith(b'/'):
            last_font = tok[1:].decode('latin-1')
            i += 1
            continue
        if tok == b'Tf':
            if last_font:
                cur_cmap = cmaps.get(font_map.get(last_font))
            i += 1
            continue
        if tok in (b'Tj', b"'", b'"'):
            j = i - 1
            while j >= 0 and tokens[j][0] == 'tok' and tokens[j][1].startswith(b'/'):
                j -= 1
            if j >= 0 and tokens[j][0] == 'tok':
                if tok != b'Tj':
                    res.append('\n')
                res.append(_pdf_decode_string(tokens[j][1], cur_cmap))
            i += 1
            continue
        if tok in (b'T*', b'Td', b'TD', b'ET'):
            res.append('\n')
            i += 1
            continue
        i += 1
    text = ''.join(res)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n[ ]*\n+', '\n', text)
    return text.strip()


def _pdf_objects(data):
    objs = {}
    for m in re.finditer(rb'(?m)(\d+)\s+\d+\s+obj\b(.*?)endobj', data, re.S):
        try:
            objs[int(m.group(1))] = m.group(2)
        except ValueError:
            pass
    return objs


def _pdf_builtin_extract(data):
    """Best-effort stdlib PDF text extraction for simple PDFs (Flate streams, literal/hex strings, ToUnicode CMaps)."""
    objs = _pdf_objects(data or b'')
    streams = {}
    cmaps = {}
    for num, body in objs.items():
        if b'stream' not in body:
            continue
        raw = _pdf_stream_bytes(body)
        if not raw:
            continue
        streams[num] = raw
        if b'begincmap' in raw:
            cmaps[num] = _parse_cmap(raw.decode('latin-1', 'replace'))
    font_cmap = {}
    font_map = {}
    for num, body in objs.items():
        m = re.search(rb'/ToUnicode\s+(\d+)\s+\d+\s+R', body)
        if m and int(m.group(1)) in cmaps:
            font_cmap[num] = cmaps[int(m.group(1))]
    for num, body in objs.items():
        for fm in re.finditer(rb'/Font\s*<<(.*?)>>', body, re.S):
            for name, ref in re.findall(rb'/([A-Za-z0-9_.+-]+)\s+(\d+)\s+\d+\s+R', fm.group(1)):
                font_map[name.decode('latin-1')] = int(ref)
    for name, ref in re.findall(rb'/([A-Za-z0-9_.+-]+)\s+(\d+)\s+\d+\s+R', data or b''):
        r = int(ref)
        if r in font_cmap and name.decode('latin-1') not in font_map:
            font_map[name.decode('latin-1')] = r
    pages_text = []
    for num in sorted(streams):
        raw = streams[num]
        if b'begincmap' in raw or b'BT' not in raw:
            continue
        if b'Tj' not in raw and b'TJ' not in raw:
            continue
        txt = _pdf_stream_text(raw, font_map, font_cmap)
        if txt.strip():
            pages_text.append(txt.strip())
    return '\n\n'.join(pages_text)


def _read_pdf(path):
    text, err = _pdf_external(path)
    if text is not None and text.strip():
        return text, 'text extracted with pdftotext (plain UTF-8 reading order, -layout fallback)'
    lib = _pdf_lib_extract(path)
    if lib and lib.strip():
        return lib, 'text extracted with an optional Python PDF library'
    try:
        with open(path, 'rb') as fh:
            data = fh.read()
    except OSError as exc:
        raise SourceError('pdf_read_failed', 'PDF file could not be read: %s' % str(exc)[:80])
    built = _pdf_builtin_extract(data)
    if built.strip() and len(built.strip()) >= 40:
        return built, 'text extracted with the builtin stdlib PDF fallback (heuristic reading order; verify against the PDF)'
    ocr, ocr_note = _pdf_ocr(path)
    if ocr and ocr.strip():
        return ocr, ocr_note
    if built.strip():
        return built, 'text extracted with the builtin stdlib PDF fallback (heuristic reading order; verify against the PDF)'
    code = 'pdf_text_tool_missing' if err is None else 'pdf_text_extract_failed'
    hint = ('; ' + err) if err else ''
    raise SourceError(code, 'no PDF text could be extracted (pdftotext absent or failed%s); install poppler-utils/tesseract or convert the PDF to .md/.txt' % hint)


def read_source(path):
    if isinstance(path, (list, tuple)):
        items, texts = [], []
        for p in path:
            d = read_source(p)
            texts.append(d['text'])
            items.append({'name': os.path.basename(str(d.get('path') or '')), 'format': d['format'],
                          'sha256': d['sha256'], 'chars': len(d['flat'])})
        text = '\n\n'.join(texts)
        flat = norm_ws(text)
        if not flat:
            raise SourceError('source_empty', 'sources have no readable text')
        return {'text': text, 'flat': flat, 'format': '+'.join(sorted(set(x['format'] for x in items))) or 'txt',
                'path': [os.path.basename(str(p)) for p in path],
                'note': 'concatenated %d source files in declared order' % len(items),
                'sha256': hashlib.sha256(text.encode('utf8')).hexdigest(), 'files': items}
    if not path or not os.path.isfile(path):
        raise SourceError('source_missing', 'source file not found: %s' % (os.path.basename(str(path)) if path else '(none)'))
    ext = os.path.splitext(path)[1].lower()
    note = ''
    if ext == '.docx':
        text = _read_docx(path)
        fmt = 'docx'
    elif ext == '.pdf':
        text, note = _read_pdf(path)
        fmt = 'pdf'
    else:
        with open(path, 'rb') as fh:
            raw = fh.read()
        if b'\x00' in raw[:2048]:
            raise SourceError('source_binary', 'source file looks binary; provide .md/.txt/.pdf/.docx')
        text = raw.decode('utf8', 'replace').lstrip('\ufeff')
        if ext in ('.html', '.htm'):
            text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', text)
            text = re.sub(r'(?s)<[^>]+>', ' ', text)
            text = _html.unescape(text)
            fmt = 'html'
        elif ext == '.markdown':
            fmt = 'md'
        else:
            fmt = ext.lstrip('.') or 'txt'
    flat = norm_ws(text)
    if not flat:
        raise SourceError('source_empty', 'source has no readable text')
    digest = hashlib.sha256(text.encode('utf8')).hexdigest()
    return {'text': text, 'flat': flat, 'format': fmt, 'path': path, 'note': note,
            'sha256': digest,
            'files': [{'name': os.path.basename(path), 'format': fmt, 'sha256': digest, 'chars': len(flat)}]}


CONSTRAINT_ALIASES = {
    'slide_count': ('slide_count', 'slides', 'num_slides', 'target_slides', 'max_slides', 'slides_total', 'page_count', 'slide_budget'),
    'max_bullets': ('max_bullets', 'bullets_max', 'max_bullet_count', 'bullets_per_slide', 'max_bullets_per_slide', 'max_points'),
    'max_bullet_chars': ('max_bullet_chars', 'bullet_max_chars', 'max_chars_per_bullet', 'bullet_char_limit', 'max_point_chars'),
    'max_title_chars': ('max_title_chars', 'title_max_chars', 'max_chars_per_title', 'title_char_limit'),
    'notes_min_chars': ('notes_min_chars', 'min_notes_chars', 'notes_min_length', 'min_speaker_notes_chars', 'speaker_notes_min_chars'),
    'minutes': ('minutes', 'duration_minutes', 'time_minutes', 'duration', 'talk_minutes', 'time_limit_minutes'),
    'audience': ('audience', 'target_audience', 'listeners', 'occasion'),
    'language': ('language', 'lang', 'locale', 'output_language'),
}
SOURCE_KEYS = ('source', 'sources', 'source_file', 'source_path', 'paper', 'paper_file', 'manuscript', 'material',
               'materials', 'input_text', 'document')
DECK_KEYS = ('starting_deck', 'starting_pptx', 'starting_deck_pptx', 'starting_slides', 'deck', 'deck_pptx',
             'deck_file', 'initial_deck', 'draft_deck', 'input_deck', 'slides_pptx')
TPL_KEYS = ('template_pptx', 'template', 'template_file', 'template_path', 'master_pptx', 'master',
            'pptx_template', 'brand_template', 'style_template')
PLAN_KEYS = ('plan', 'edit_plan', 'plan_file', 'edit_plan_file')


def _pick(mapping, names):
    if not isinstance(mapping, dict):
        return None
    for n in names:
        v = mapping.get(n)
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue
        if isinstance(v, (list, tuple)) and not v:
            continue
        return v
    return None


def _flatten_case(case):
    out = dict(case)
    for nested in ('inputs', 'files', 'resources', 'materials', 'assets', 'artifacts', 'attachments'):
        node = case.get(nested)
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, str):
                    out.setdefault(k, v)
                elif isinstance(v, dict):
                    for pk in ('path', 'file', 'filename', 'value'):
                        if isinstance(v.get(pk), str):
                            out.setdefault(k, v[pk])
                            break
        elif isinstance(node, list):
            for it in node:
                if not isinstance(it, dict):
                    continue
                role = str(it.get('role') or it.get('kind') or it.get('type') or it.get('key') or '').lower()
                pv = it.get('path') or it.get('file') or it.get('filename')
                if role and isinstance(pv, str):
                    out.setdefault(role, pv)
    return out


def _resolve_paths(base, val):
    vals = val if isinstance(val, (list, tuple)) else [val]
    found, missing = [], []
    for v in vals:
        if not isinstance(v, str) or not v.strip():
            continue
        p = v if os.path.isabs(v) else os.path.join(base, v)
        if os.path.isfile(p):
            found.append(p)
        else:
            missing.append(v)
    return found, missing


def _find_input(base, case, keys, exts, patterns, exclude, avoid=(), rescue=()):
    val = _pick(case, keys)
    if val:
        found, missing = _resolve_paths(base, val)
        issues = [{'code': 'declared_file_missing', 'key': keys[0], 'path': str(m)[:120],
                   'message': 'declared %s was not found in the case directory' % keys[0]} for m in missing]
        if found:
            if isinstance(val, (list, tuple)) or len(found) > 1:
                return found, issues
            return found[0], issues
        return None, issues
    cands = []
    if os.path.isdir(base):
        for fn in sorted(os.listdir(base)):
            low = fn.lower()
            if low == 'case.json':
                continue
            if os.path.splitext(low)[1] not in exts:
                continue
            if avoid and any(a in low for a in avoid) and not any(r in low for r in rescue):
                continue
            p = os.path.join(base, fn)
            if p in exclude:
                continue
            for pat in patterns:
                if pat in low:
                    cands.append(p)
                    break
    if cands:
        return cands[0], []
    return None, [{'code': 'input_not_found', 'key': keys[0], 'message': 'no %s file found in the case directory' % keys[0]}]


def sanitize_constraints(raw):
    raw = raw if isinstance(raw, dict) else {}
    c = dict(DEFAULT_CONSTRAINTS)
    notes = []
    provided = set()
    for k in ('constraints', 'requirements', 'limits', 'settings', 'rules'):
        node = raw.get(k)
        if not isinstance(node, dict):
            continue
        for canon, names in CONSTRAINT_ALIASES.items():
            v = _pick(node, names)
            if v is not None:
                c[canon] = v
                provided.add(canon)
        for k2, v2 in node.items():
            if k2 not in c and not isinstance(v2, (dict, list)):
                c[k2] = v2
    for canon, names in CONSTRAINT_ALIASES.items():
        if canon in provided:
            continue
        v = _pick(raw, names)
        if v is not None:
            c[canon] = v
            provided.add(canon)
    limits = {'slide_count': (1, 60, None), 'max_bullets': (1, 20, 5), 'max_bullet_chars': (20, 1000, 110),
              'max_title_chars': (10, 300, 70), 'notes_min_chars': (0, 5000, 60), 'minutes': (1, 600, 8)}
    for k, (lo, hi, default) in limits.items():
        v = c.get(k)
        if v is None:
            if k == 'slide_count':
                c[k] = None
            continue
        try:
            iv = int(float(str(v).strip()))
        except (TypeError, ValueError):
            c[k] = None if k == 'slide_count' else default
            notes.append({'code': 'constraint_invalid', 'key': k, 'value': str(v)[:40],
                          'message': 'constraint %s=%r is not numeric; default used' % (k, str(v)[:40])})
            continue
        if k == 'slide_count' and iv <= 0:
            notes.append({'code': 'constraint_invalid', 'key': k, 'value': iv,
                          'message': 'constraint slide_count=%d is not positive; ignored' % iv})
            c[k] = None
            continue
        if iv < lo or iv > hi:
            notes.append({'code': 'constraint_clamped', 'key': k, 'value': iv,
                          'message': 'constraint %s=%d outside %d..%d; clamped' % (k, iv, lo, hi)})
            iv = max(lo, min(hi, iv))
        c[k] = iv
    lang = str(c.get('language') or 'auto').strip().lower()
    if lang.startswith('zh') or lang in ('chinese', '\u4e2d\u6587', 'chinese (simplified)'):
        lang = 'zh'
    elif lang.startswith('en') or lang == 'english':
        lang = 'en'
    else:
        lang = 'auto'
    c['language'] = lang
    c['audience'] = norm_ws(c.get('audience') or '')
    return c, notes


TASK_INFER_KEYS = ('slide_count', 'minutes', 'audience', 'language')


def parse_task_constraints(text):
    r'''Conservatively read fixed constraints stated only in task.md prose.

    Called only when case.json did not provide the key; ambiguous sentences are left out so a
    misread line can never override structured case input. Returns a dict of canonical keys.
    '''
    t = str(text or '')
    out = {}

    def first_int(patterns):
        for rx in patterns:
            m = re.search(rx, t, re.I)
            if m:
                try:
                    return int(m.group(1))
                except (TypeError, ValueError):
                    continue
        return None

    sc = first_int([
        r'slide[_\s-]?count\s*["\x60]?\s*[:=：]\s*(\d{1,2})\b',
        r'(?:页数|总页数|幻灯片数|页数限制|页数要求)\s*(?:[:=：]|为|是|固定为?|限制为?)\s*(\d{1,2})\b',
        r'(?:固定|共|总共|总计|合计|恰好|正好|不超过|最多|限制为?|限定为?)\s*(\d{1,2})\s*(?:页|张)(?:幻灯片|PPT|slides?)?',
        r'(?:包含|包括|需要有?|要有|一共|共计)\s*(\d{1,2})\s*(?:页|张)',
        r'(?:fixed|exactly|total(?:\s+of)?|no\s+more\s+than|at\s+most|limited\s+to)\s+(\d{1,2})[\s-]*(?:slides?|pages?)\b',
        r'(?:must\s+have|should\s+have|needs?\s+to\s+have|have|has|with|contains?|containing)\s+(\d{1,2})\s+slides?\b',
        r'(\d{1,2})[\s-]*slides?\s+(?:deck|presentation)',
        r'(\d{1,2})\s*(?:页|张)\s*(?:幻灯片|slides?|PPT)',
    ])
    if sc is not None and 2 <= sc <= 40:
        out['slide_count'] = sc
    mins = first_int([
        r'(?:时长|演讲时间|汇报时间|讲解时间|限时|时间限制)\s*(?:[:=：]|为|是|约)?\s*(\d{1,3})\s*(?:分钟|min)',
        r'(?:duration|time\s*limit|talk\s*length|time\s*budget)\s*[:=：]?\s*(\d{1,3})\s*(?:min|minute)',
    ])
    if mins is not None and 1 <= mins <= 600:
        out['minutes'] = mins
    m = re.search(r'(?:听众|受众|面向对象|面向|audience)\s*(?:[:=：]|为|是)\s*([^\n。.;；:：，,]{2,40})', t, re.I)
    if m:
        aud = re.sub(r'\s+', ' ', m.group(1)).strip(' 。.;；')
        if aud:
            out['audience'] = aud[:60]
    m = re.search(r'(?:输出语言|讲解语言|汇报语言|语言|language)\s*(?:[:=：]|为|是)\s*(中文|汉语|简体中文|英文|英语|zh|en|chinese|english)', t, re.I)
    if m:
        lv = m.group(1).lower()
        out['language'] = 'zh' if lv.startswith(('zh', '中', '汉', '简')) else 'en'
    return out


def _provided_constraint_keys(raw):
    r'''Canonical constraint keys explicitly given in case.json (top level or nested nodes).'''
    provided = set()
    if not isinstance(raw, dict):
        return provided
    nodes = [raw]
    for k in ('constraints', 'requirements', 'limits', 'settings', 'rules'):
        node = raw.get(k)
        if isinstance(node, dict):
            nodes.append(node)
    for canon, names in CONSTRAINT_ALIASES.items():
        for node in nodes:
            if _pick(node, names) is not None:
                provided.add(canon)
                break
    return provided


def normalize_output_contract(oc):
    """Normalize output_contract (list/string/dict aliases or field map) to {required_fields: [...]}."""
    if isinstance(oc, list):
        return {'required_fields': [str(x).strip() for x in oc if str(x).strip()]}
    if isinstance(oc, str):
        return {'required_fields': [x.strip() for x in re.split(r'[,\n;]+', oc) if x.strip()]}
    if not isinstance(oc, dict):
        return {}
    out = dict(oc)
    fields = None
    for k in ('required_fields', 'requiredFields', 'required_keys', 'requiredKeys', 'fields',
              'output_fields', 'outputFields', 'required_outputs', 'requiredOutputs', 'required',
              'must_include', 'mustInclude', 'must_output', 'include', 'outputs', 'keys'):
        if k not in oc:
            continue
        v = oc[k]
        if isinstance(v, str):
            fields = [x.strip() for x in re.split(r'[,\n;]+', v) if x.strip()]
        elif isinstance(v, (list, tuple)):
            fields = [str(x).strip() for x in v if str(x).strip()]
        elif isinstance(v, dict):
            fields = [str(x).strip() for x, spec in v.items()
                      if not (isinstance(spec, dict) and spec.get('required') is False)]
        if fields is not None:
            break
    if fields is None:
        meta = ('schema', 'description', 'note', 'notes', 'version', 'type', 'title', 'name', 'comment')
        fields = []
        for k, v in oc.items():
            if k in meta or isinstance(v, bool):
                continue
            if isinstance(v, dict) and v.get('required') is False:
                continue
            if isinstance(k, str) and k.strip():
                fields.append(k.strip())
    out['required_fields'] = fields
    return out


def load_case(input_dir):
    raw_dir = os.path.abspath(str(input_dir or '/input'))
    issues = []
    if os.path.isfile(raw_dir):
        cpath = raw_dir
        base = os.path.dirname(raw_dir)
    else:
        base = raw_dir
        cpath = os.path.join(base, 'case.json')
        if not os.path.isdir(base):
            issues.append({'code': 'input_dir_missing', 'message': 'input directory was not found; nothing could be discovered'})
    case = {}
    if os.path.isfile(cpath):
        try:
            with open(cpath, 'r', encoding='utf8') as fh:
                case = json.load(fh)
            if not isinstance(case, dict):
                raise ValueError('case.json is not an object')
        except Exception as exc:
            issues.append({'code': 'case_json_invalid', 'message': 'case.json could not be parsed: %s' % str(exc)[:120]})
            case = {}
    elif os.path.isdir(base):
        issues.append({'code': 'case_json_missing', 'message': 'case.json not found; inputs were discovered by file name'})
    case = _flatten_case(case)
    src = deck = tpl = plan_path = None
    if os.path.isdir(base):
        src, e = _find_input(base, case, SOURCE_KEYS, ('.md', '.txt', '.pdf', '.docx', '.markdown', '.html', '.htm'),
                             ('source', 'paper', 'abstract', 'manuscript', 'draft', 'brief', 'material', 'article'), set())
        issues.extend(e)
        src_list = src if isinstance(src, list) else [src]
        deck, e = _find_input(base, case, DECK_KEYS, ('.pptx',),
                              ('starting', 'deck', 'draft', 'input', 'original', 'current', 'slides', 'presentation'),
                              set(p for p in src_list if p),
                              avoid=('template', 'brand', 'theme', 'master'),
                              rescue=('starting', 'deck', 'draft', 'input', 'original', 'current'))
        issues.extend(e)
        deck_list = deck if isinstance(deck, list) else [deck]
        tpl, e = _find_input(base, case, TPL_KEYS, ('.pptx',), ('template', 'master', 'theme', 'brand'),
                             set(p for p in (src_list + deck_list) if p))
        if e and not _pick(case, TPL_KEYS):
            e = []
        issues.extend(e)
        tpl_list = tpl if isinstance(tpl, list) else [tpl]
        declared_plan = _pick(case, PLAN_KEYS)
        if declared_plan:
            plan_path, e = _find_input(base, case, PLAN_KEYS, ('.json',), ('plan',),
                                       set(p for p in (src_list + deck_list + tpl_list) if p))
            issues.extend(e)
        else:
            cand = os.path.join(base, 'edit_plan.json')
            if os.path.isfile(cand):
                plan_path = cand
    constraints, cnotes = sanitize_constraints(case)
    task_md = {'file': None, 'inferred': {}}
    if os.path.isdir(base):
        for tn in ('task.md', 'task.txt', 'task.markdown'):
            tp = os.path.join(base, tn)
            if not os.path.isfile(tp):
                continue
            task_md['file'] = tn
            try:
                with open(tp, 'r', encoding='utf8', errors='replace') as fh:
                    inferred = parse_task_constraints(fh.read())
            except Exception:
                inferred = {}
            provided = _provided_constraint_keys(case)
            for k in TASK_INFER_KEYS:
                if k not in inferred or k in provided:
                    continue
                v = inferred[k]
                if k == 'language' and v not in ('zh', 'en'):
                    continue
                if k == 'slide_count' and not (isinstance(v, int) and 2 <= v <= 40):
                    continue
                if k == 'minutes' and not (isinstance(v, int) and 1 <= v <= 600):
                    continue
                constraints[k] = v
                task_md['inferred'][k] = v
                cnotes.append({'code': 'task_md_constraint_inferred', 'key': k, 'value': str(v)[:60],
                               'message': 'constraint %s was inferred from %s because case.json did not state it' % (k, tn)})
            break
    issues = cnotes + issues
    case_id = _pick(case, ('case_id', 'caseId', 'case-id', 'id')) or os.path.basename(base.rstrip('/\\')) or 'case'
    oc = normalize_output_contract(case.get('output_contract'))
    if isinstance(src, list):
        src = src if len(src) > 1 else src[0]
    if isinstance(deck, list):
        deck = deck[0] if deck else None
    if isinstance(tpl, list):
        tpl = tpl[0] if tpl else None
    if isinstance(plan_path, list):
        plan_path = plan_path[0] if plan_path else None
    return {'dir': base, 'case': case, 'case_id': str(case_id), 'source': src,
            'starting_deck': deck, 'template_pptx': tpl, 'plan': plan_path,
            'constraints': constraints, 'output_contract': oc, 'issues': issues,
            'task_md': task_md}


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


def _safe_cut_index(s, end):
    """Return a cut index <= end that never lands inside a number token."""
    end = max(0, min(int(end), len(s)))
    if end <= 0 or end >= len(s):
        return end
    for m in NUM_RE.finditer(s, max(0, end - 48)):
        if m.start() >= end:
            break
        if m.start() < end < m.end():
            return m.start() if m.start() > 0 else end
    return end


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
    out = ''
    if best > 0:
        idx = _safe_cut_index(s, best)
        if idx > 0:
            out = s[:idx].rstrip(' ,;:\uff0c\uff1b\uff1a\u3001')
    if not out:
        sp = cut.rfind(' ')
        if sp >= int(budget * 0.45):
            idx = _safe_cut_index(s, sp)
            if idx > 0:
                out = s[:idx].rstrip()
    if not out:
        idx = _safe_cut_index(s, budget)
        out = s[:idx].rstrip() if idx > 0 else ''
    if not out:
        out = s[:budget].rstrip()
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


def fig_keys(text):
    """Figure/table citation keys such as 'Fig. 2', 'Table 1', '\u56fe 3'; shared with se_check V08."""
    keys = set()
    for m in re.finditer(r'(?i)\b(Fig\.?|Figure|Table)\s*(\d+[a-z]?)\b', text or ''):
        kind = 'Table' if m.group(1).lower() == 'table' else 'Fig.'
        keys.add(kind + ' ' + m.group(2).lower())
    for m in re.finditer(r'(\u56fe|\u8868)\s*(\d+)', text or ''):
        keys.add(('\u56fe ' if m.group(1) == '\u56fe' else '\u8868 ') + m.group(2))
    return keys


def make_notes(lang, claim, bullets, notes_min, context=None):
    claim = norm_ws(claim)
    if len(claim) > 180:
        claim = compress_text(claim, 180)
    context = compress_text(norm_ws(context or ''), 150) if norm_ws(context or '') else ''
    n = len(bullets)
    if lang == 'zh':
        text = ('本页先说明：%s 随后按要点依次展开，结合页面上的证据标记讲解，最后用一句话收束并过渡到下一页。'
                % (claim,))
        if context:
            text += ' 讲解时补充这条来源细节：%s' % (context,)
        pads = ['必要时回指来源中的图表编号。',
                '留给听众片刻消化关键数字。',
                '确认结论与研究问题直接呼应。']
    else:
        text = ('Open this slide with the core claim: %s Then walk through the supporting points in order and '
                'point to the figure or table markers on screen. Close with one sentence that links the takeaway to the next slide.'
                % (claim,))
        if context:
            text += ' Add this source context: %s' % (context,)
        pads = ['Pause briefly so the key number can be absorbed.',
                'Invite one clarifying question before moving on.',
                'Tie the takeaway back to the audience question stated at the start.']
    k = 0
    while len(norm_ws(text)) < notes_min and k < 60:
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


_PLAN_TOP_ALIASES = ('pages', 'plan', 'entries', 'slide_plan', 'deck', 'items')


def normalize_plan(plan):
    """Coerce common external plan shapes into slides-edit.plan/1 without inventing content.

    Returns (normalized_plan, notes): notes records each structural coercion applied.
    """
    notes = []
    if isinstance(plan, list):
        plan = {'schema': SCHEMA, 'slides': plan}
        notes.append('bare list wrapped as {schema, slides}')
    if not isinstance(plan, dict):
        return plan, notes
    out = dict(plan)
    if 'slides' not in out or not isinstance(out.get('slides'), list):
        for k in _PLAN_TOP_ALIASES:
            v = out.get(k)
            if isinstance(v, list) and v:
                out['slides'] = v
                notes.append('slides read from top-level key %r' % k)
                break
    if 'schema' not in out:
        out['schema'] = SCHEMA
        notes.append('schema defaulted to %s' % SCHEMA)
    slides = out.get('slides')
    if not isinstance(slides, list):
        return out, notes
    norm_slides = []
    for i, item in enumerate(slides):
        if not isinstance(item, dict):
            norm_slides.append(item)
            continue
        it = dict(item)
        if 'action' not in it:
            ref = _ref_slide(it)
            it['action'] = 'edit' if (isinstance(ref, int) and ref > 0) else 'insert'
            notes.append('slide %d action defaulted to %s' % (i + 1, it['action']))
        if not norm_ws(it.get('title') or ''):
            for k in ('heading', 'headline', 'name', 'slide_title'):
                if isinstance(it.get(k), str) and norm_ws(it[k]):
                    it['title'] = it[k]
                    break
        if 'bullets' not in it or it.get('bullets') in (None, ''):
            for k in ('points', 'body', 'content', 'lines', 'bullet_points', 'text'):
                v = it.get(k)
                if isinstance(v, list) and v:
                    it['bullets'] = v
                    break
                if isinstance(v, str) and v.strip():
                    it['bullets'] = [x.strip(' -\u2022\t') for x in v.splitlines() if x.strip(' -\u2022\t')]
                    break
        for dst, src in (('notes', ('speaker_notes', 'note', 'script', 'talk_track', 'narration')),
                         ('claim', ('key_message', 'message', 'takeaway', 'main_point'))):
            if not norm_ws(it.get(dst) or ''):
                for k in src:
                    if isinstance(it.get(k), str) and norm_ws(it[k]):
                        it[dst] = it[k]
                        break
        if 'evidence' not in it or it.get('evidence') in (None, '', []):
            for k in ('citations', 'sources', 'references', 'evidence_quotes', 'quotes', 'supporting_evidence'):
                v = it.get(k)
                if isinstance(v, list) and v:
                    it['evidence'] = v
                    break
                if isinstance(v, dict) and v:
                    it['evidence'] = [v]
                    break
        ev = it.get('evidence')
        if isinstance(ev, list):
            nev = []
            for e in ev:
                if isinstance(e, str) and norm_quote(e):
                    nev.append({'slide': i + 1, 'quote': e, 'supports': 'slide %d' % (i + 1)})
                elif isinstance(e, dict):
                    ee = dict(e)
                    if not norm_quote(ee.get('quote') or ''):
                        for k in ('text', 'sentence', 'excerpt', 'source_quote', 'passage'):
                            if isinstance(ee.get(k), str) and norm_quote(ee[k]):
                                ee['quote'] = ee[k]
                                break
                    if not norm_ws(ee.get('supports') or ''):
                        ee['supports'] = ee.get('claim') or ee.get('key_message') or ('slide %d' % (i + 1))
                    nev.append(ee)
                else:
                    nev.append(e)
            it['evidence'] = nev
        if not norm_ws(it.get('reason') or '') and it.get('action') in ('keep', 'edit', 'insert', 'delete'):
            it['reason'] = 'Normalized external plan entry (%s).' % it['action']
        norm_slides.append(it)
    out['slides'] = norm_slides
    return out, notes


def complete_plan(plan, baseline_slides, constraints, source_text, source_flat=None):
    """Fill missing/empty fields in a manual plan from the baseline slides or source.

    Never overwrites provided values. Returns (plan_copy, filled) where filled is a list of
    {'slide': i, 'fields': [...]} records describing what was auto-filled.
    """
    if not isinstance(plan, dict):
        return plan, []
    sc = dict(DEFAULT_CONSTRAINTS)
    sc.update(constraints or {})
    lang = str(sc.get('language') or 'auto').lower()
    if lang == 'auto':
        lang = detect_lang(source_text) if source_text else 'en'
    lang = 'zh' if lang.startswith('zh') else 'en'
    max_bullets = int(sc.get('max_bullets') or 5)
    max_bullet_chars = int(sc.get('max_bullet_chars') or 110)
    max_title_chars = int(sc.get('max_title_chars') or 70)
    notes_min = int(sc.get('notes_min_chars') if sc.get('notes_min_chars') is not None else 60)
    flat = source_flat if source_flat is not None else norm_ws(source_text or '')
    pool = _pool_from_source(source_text or '')
    slides = plan.get('slides')
    if not isinstance(slides, list):
        return plan, []
    base = baseline_slides or []
    out = dict(plan)
    new_slides = []
    filled = []
    used_pool = set()
    for i, item in enumerate(slides, 1):
        if not isinstance(item, dict):
            new_slides.append(item)
            continue
        it = dict(item)
        action = it.get('action')
        src_i = _ref_slide(it)
        bs = base[src_i - 1] if (action in ('keep', 'edit') and isinstance(src_i, int) and 1 <= src_i <= len(base)) else None
        fields = []
        title = norm_ws(it.get('title') or '')
        if action != 'delete' and not title:
            cand = norm_ws(bs.get('title') or '') if bs else ''
            if not cand and pool:
                cand = pool[0]['text']
            if cand:
                it['title'] = compress_text(cand, max_title_chars) if len(cand) > max_title_chars else cand
                fields.append('title')
        bullets = it.get('bullets')
        clean_bullets = [norm_ws(x) for x in bullets if isinstance(x, str) and norm_ws(x)] if isinstance(bullets, list) else []
        if action != 'delete' and not clean_bullets and bs and bs.get('body'):
            nb = [compress_text(x, max_bullet_chars) for x in bs['body'][:max_bullets] if norm_ws(x)]
            if nb:
                it['bullets'] = nb
                clean_bullets = nb
                fields.append('bullets')
        if action != 'delete':
            notes = norm_ws(it.get('notes') or '')
            claim = norm_ws(it.get('claim') or '')
            if not notes and notes_min > 0:
                seed = claim or (clean_bullets[0] if clean_bullets else norm_ws(it.get('title') or ''))
                if seed:
                    it['notes'] = make_notes(lang, seed, clean_bullets, notes_min)
                    fields.append('notes')
            if not claim and clean_bullets:
                it['claim'] = compress_text(clean_bullets[0], 200)
                fields.append('claim')
            ev = it.get('evidence')
            ev_missing = ev is None or (isinstance(ev, str) and not norm_ws(ev)) or (isinstance(ev, list) and not ev)
            if ev_missing and pool:
                picks = []
                for bi, b in enumerate(clean_bullets, 1):
                    m, cov = _match_quote(b, pool)
                    if m is not None:
                        picks.append((bi, m))
                if not picks:
                    cands = [p for p in pool if p['idx'] not in used_pool] or pool
                    picks = [(bi, p) for bi, p in enumerate(cands[:max(1, min(len(cands), max_bullets))], 1)]
                if picks:
                    for _bi, p in picks:
                        used_pool.add(p['idx'])
                    it['evidence'] = _evidence_from_quotes(picks, i)
                    fields.append('evidence')
        if fields:
            filled.append({'slide': i, 'fields': fields})
        new_slides.append(it)
    out['slides'] = new_slides
    return out, filled


TITLE_PH = ('title', 'ctrTitle')
BODY_PH = ('body', 'subTitle', 'obj')


def _has_slot(bs, types):
    if not isinstance(bs, dict):
        return True
    phs = set(sh.get('ph') for sh in (bs.get('placeholders') or []) if isinstance(sh, dict))
    return bool(phs & set(types))


def validate_plan(plan, constraints, baseline_count, source_flat, baseline_slides=None):
    issues = []

    def err(code, slide, detail):
        issues.append({'severity': 'error', 'code': code, 'slide': slide, 'detail': detail})

    def warn(code, slide, detail):
        issues.append({'severity': 'warn', 'code': code, 'slide': slide, 'detail': detail})

    if isinstance(plan, list):
        plan = {'schema': SCHEMA, 'slides': plan}
    if not isinstance(plan, dict):
        err('plan_not_object', None, 'plan must be a JSON object')
        return {'ok': False, 'issues': issues, 'error_count': len(issues), 'warning_count': 0, 'final_slide_count': 0, 'evidence_count': 0}
    schema_val = plan.get('schema')
    if schema_val is None:
        warn('plan_schema_missing', None, 'plan has no schema field; treated as %s' % SCHEMA)
    elif schema_val != SCHEMA:
        if isinstance(schema_val, str) and schema_val.strip():
            warn('plan_schema_unknown', None, 'schema %r differs from %s; continuing with best-effort validation' % (schema_val[:40], SCHEMA))
        else:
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
        bs_ref = None
        if baseline_slides and isinstance(src_i, int) and 1 <= src_i <= len(baseline_slides):
            bs_ref = baseline_slides[src_i - 1]
        if action == 'keep' and bs_ref is not None:
            bs = bs_ref
        title_absent = action in ('keep', 'edit') and bs_ref is not None and not _has_slot(bs_ref, TITLE_PH)
        body_absent = action in ('keep', 'edit') and bs_ref is not None and not _has_slot(bs_ref, BODY_PH)
        content_body_absent = action in ('keep', 'edit') and bs_ref is not None and not _has_slot(bs_ref, ('body', 'obj'))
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
            if title_absent:
                warn('title_slot_absent', label, 'title is empty because baseline slide %s has no title placeholder' % src_i)
            else:
                err('missing_title', label, 'title is empty')
        elif len(title) > max_title_chars:
            err('title_too_long', label, 'title is %d chars > max_title_chars %d' % (len(title), max_title_chars))
        bullets_raw = raw_bullets
        if not isinstance(bullets_raw, list) or not bullets_raw:
            if body_absent:
                warn('body_slot_absent', label, 'bullets are empty because baseline slide %s has no body placeholder' % src_i)
            elif content_body_absent:
                warn('content_body_slot_absent', label, 'bullets are empty because baseline slide %s only has a subtitle-style slot' % src_i)
            else:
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
    if _LOW_VALUE_RE.search(s):
        return True
    text = norm_ws(s)
    cjk = len(re.findall(r'[\u4e00-\u9fff]', text))
    return len(text) < 25 and cjk < 12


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
        label = ('bullet %d' % bi) if isinstance(bi, int) else str(bi)
        if key in by_key:
            by_key[key]['supports'] = by_key[key]['supports'] + '; ' + label
            continue
        fig, tab = extract_fig_table(key)
        item = {'slide': slide_no, 'quote': key, 'supports': label}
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
    need = fig_keys(' '.join([title] + body + [notes]))
    if need - fig_keys(source_flat):
        return False, []
    have = set()
    for q in quotes:
        have |= fig_keys(q['text'])
    for key in sorted(need - have):
        extra = next((p for p in pool if key in fig_keys(p['text'])), None)
        if extra is None:
            return False, []
        if extra not in quotes:
            quotes.append(extra)
        have |= fig_keys(extra['text'])
    return True, quotes


def _dedup_notes(notes, lang, final_no, title, seen):
    """Avoid identical speaker notes across slides when a tiny source pool forces reuse.

    Variants use the slide title and a letter suffix only: page numbers would be digits absent
    from the source and would be flagged as unsupported numbers by the numeric-fidelity check.
    """
    if notes not in seen:
        seen.add(notes)
        return notes
    if lang == 'zh':
        alt = '%s\uff08\u672c\u9875\u4e3b\u9898\uff1a%s\uff09' % (notes, title)
    else:
        alt = '%s (focus: %s)' % (notes, title)
    k = 0
    while alt in seen and k < 26:
        letter = chr(ord('a') + k)
        if lang == 'zh':
            alt = '%s\uff08\u672c\u9875\u4e3b\u9898\uff1a%s\uff1b\u5907\u6ce8 %s\uff09' % (notes, title, letter)
        else:
            alt = '%s (focus: %s; note %s)' % (notes, title, letter)
        k += 1
    seen.add(alt)
    return alt


ROLE_PATTERNS = (
    ('conclusion', r'\b(conclusions?|summary|summari[sz]e|wrap[- ]?up|in summary|outlook|takeaways?|concluding)\b|\u603b\u7ed3|\u7ed3\u8bba|\u5c55\u671b|\u6536\u675f'),
    ('limitation', r'\b(limitations?|future work|open problems?|challenges?)\b|\u5c40\u9650|\u4e0d\u8db3|\u672a\u6765\u5de5\u4f5c|\u5f85\u89e3\u51b3'),
    ('result', r'\b(results?|evaluations?|experiments?|performance|benchmarks?|ablation|comparisons?|findings?|accuracy|metrics?)\b|\u7ed3\u679c|\u5b9e\u9a8c|\u8bc4\u4f30|\u6027\u80fd|\u6d88\u878d|\u51c6\u786e\u7387|\u53d1\u73b0'),
    ('method', r'\b(methods?|approach(es)?|framework|architecture|algorithms?|models?|design|implementation|pipeline|training|synthesis|materials?)\b|\u65b9\u6cd5|\u6846\u67b6|\u67b6\u6784|\u7b97\u6cd5|\u6a21\u578b|\u8bbe\u8ba1|\u5b9e\u73b0|\u6d41\u7a0b|\u5408\u6210'),
    ('background', r'\b(background|introduction|motivations?|related work|problem statements?|literature|overview|survey)\b|\u80cc\u666f|\u5f15\u8a00|\u7eea\u8bba|\u52a8\u673a|\u76f8\u5173\u5de5\u4f5c|\u95ee\u9898|\u6982\u8ff0'),
)
ROLE_ORDER = ('opening', 'background', 'method', 'result', 'limitation', 'conclusion', 'content')


def infer_narrative_role(title, position=1, total=1, explicit=''):
    """Assign a deterministic narrative role (opening/background/method/result/limitation/conclusion/content)."""
    explicit = norm_ws(explicit or '').lower()
    if explicit:
        return explicit
    if total <= 1:
        return 'content'
    if position == 1:
        return 'opening'
    t = ' %s ' % norm_ws(title or '').lower()
    for role, pat in ROLE_PATTERNS:
        if re.search(pat, t):
            return role
    if position == total:
        return 'conclusion'
    if position == 2 and total >= 4:
        return 'background'
    return 'content'


def _slide_context(slide_tokens, pool, used):
    best, best_score = None, 0
    for p in pool:
        if p['idx'] in used:
            continue
        pt = tokens(p['text'])
        if not pt:
            continue
        score = len(pt & slide_tokens)
        if score > best_score:
            best, best_score = p, score
    if best is None:
        return None, ''
    return best, best['text']


def _with_context_evidence(evidence, ctx_p, slide_no):
    """Attach the notes source-context sentence to the slide evidence.

    Notes quote the context sentence verbatim, so any Fig./Table mention it
    carries must also be covered by an evidence quote for that slide (V08).
    """
    if ctx_p is None:
        return evidence
    have = set(e.get('quote') for e in evidence if isinstance(e, dict))
    for item in _evidence_from_quotes([('speaker note context', ctx_p)], slide_no):
        if item.get('quote') not in have:
            evidence.append(item)
            have.add(item.get('quote'))
    return evidence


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
        phs = set(sh.get('ph') for sh in (bs.get('placeholders') or []) if isinstance(sh, dict))
        base.append({'index': i + 1, 'title': title, 'body': body, 'notes': notes,
                     'layout': bs.get('layout_name') or '', 'bt': bt, 'title_tokens': tokens(title),
                     'overlap': overlap, 'boiler': boiler, 'empty': not title and not body,
                     'has_title_slot': bool(phs & set(TITLE_PH)), 'has_body_slot': bool(phs & set(BODY_PH)),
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
    seen_notes = set()
    final_no = 0
    last_src = None
    layout_default = ''
    for b in kept:
        final_no += 1
        if not b.get('has_title_slot', True) or not b.get('has_body_slot', True):
            avail = [p for p in pool if p['idx'] not in used]
            chosen_p = None
            if b.get('has_title_slot', True):
                best_ov = 0
                for p in avail:
                    ov = len(tokens(p['text']) & b['title_tokens'])
                    if ov > best_ov:
                        best_ov = ov
                        chosen_p = p
            if chosen_p is None:
                chosen_p = avail[0] if avail else pool[(final_no - 1) % len(pool)]
            used.add(chosen_p['idx'])
            title = b['title'] if b.get('has_title_slot', True) else ''
            if b.get('has_title_slot', True) and (not title or len(title) > max_title_chars
                                                  or _coverage(tokens(title), all_src_tokens) < 0.34):
                title = compress_text(chosen_p['text'], max_title_chars)
            claim = compress_text(chosen_p['text'], 200)
            ctx_p, ctx_text = _slide_context(tokens(' '.join([title, claim])), pool, used)
            if ctx_p is not None:
                used.add(ctx_p['idx'])
            notes = _dedup_notes(make_notes(lang, claim, [], notes_min, ctx_text or None), lang, final_no, title or b['title'], seen_notes)
            bits = []
            if not b.get('has_title_slot', True):
                bits.append('layout has no title placeholder, title left empty')
            if not b.get('has_body_slot', True):
                bits.append('layout has no body placeholder, bullets left empty')
            result_slides.append({'action': 'edit', 'source_slide': b['index'],
                                  'title': title, 'bullets': [], 'claim': claim, 'notes': notes,
                                  'evidence': _with_context_evidence(_evidence_from_quotes([('speaker note', chosen_p)], final_no), ctx_p, final_no),
                                  'reason': 'Kept as a structural slide (%s); speaker note and evidence still point to the source.' % '; '.join(bits),
                                  'layout': b['layout']})
            last_src = b['index']
            if b['layout']:
                layout_default = b['layout']
            continue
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
            avail = [p for p in pool if p['idx'] not in used]
            if avail:
                chosen = avail[:min(max_bullets, max(1, len(avail)))]
            else:
                start = (final_no - 1) % len(pool)
                ordered = pool[start:] + pool[:start]
                chosen = ordered[:min(max_bullets, max(1, len(ordered)))]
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
        ctx_p, ctx_text = _slide_context(tokens(' '.join([title, claim] + bullets)), pool, used)
        if ctx_p is not None:
            used.add(ctx_p['idx'])
        evidence = _with_context_evidence(evidence, ctx_p, final_no)
        notes = _dedup_notes(make_notes(lang, claim, bullets, notes_min, ctx_text or None), lang, final_no, title, seen_notes)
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
        avail = [p for p in pool if p['idx'] not in used]
        if avail:
            chosen = avail[:max_bullets]
        else:
            start = (final_no - 1) % len(pool)
            ordered = pool[start:] + pool[:start]
            chosen = ordered[:min(max_bullets, max(1, len(ordered)))]
        for p in chosen:
            used.add(p['idx'])
        bullets = [compress_text(p['text'], max_bullet_chars) for p in chosen]
        top = chosen[0]
        title = compress_text(top['text'], max_title_chars)
        claim = compress_text(top['text'], 200)
        evidence = _evidence_from_quotes([(i + 1, p) for i, p in enumerate(chosen)], final_no)
        ctx_p, ctx_text = _slide_context(tokens(' '.join([title, claim] + bullets)), pool, used)
        if ctx_p is not None:
            used.add(ctx_p['idx'])
        evidence = _with_context_evidence(evidence, ctx_p, final_no)
        notes = _dedup_notes(make_notes(lang, claim, bullets, notes_min, ctx_text or None), lang, final_no, title, seen_notes)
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
    total_final = len(result_slides)
    for i, sl in enumerate(result_slides):
        sl['role'] = infer_narrative_role(sl.get('title') or '', i + 1, total_final, sl.get('role') or '')
    return {'schema': SCHEMA, 'mode': 'auto', 'language': lang,
            'source_sha256': (source_meta or {}).get('sha256') or hashlib.sha256(str(source_text).encode('utf8')).hexdigest(),
            'slides': result_slides + delete_entries}
