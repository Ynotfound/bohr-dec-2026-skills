"""Source-material loading for the SLR skill: text, HTML, JSON/CSV and best-effort offline PDF extraction.

All extraction is local (subprocess pdftotext, optional installed PDF libraries, then a stdlib zlib fallback).
No network access is used. Unreadable or binary material degrades to an empty string plus an explicit error tag.
"""
import csv
import html
import importlib
import io
import json
import os
import re
import shutil
import subprocess
import zlib
from pathlib import Path

TEXT_SUFFIXES = {'.txt', '.md', '.markdown', '.text', '.rst', '.tex', '.json', '.jsonl', '.csv', '.tsv', '.html', '.htm'}
DOC_SUFFIXES = TEXT_SUFFIXES | {'.pdf'}
SKIP_NAMES = {'task.md', 'skill.md', 'readme.md', 'license.txt', 'license', 'submission.md', 'github_url.txt',
              'resources.yaml', 'environment.yaml', 'case.json', 'result.json', 'overrides.json', 'protocol.json',
              'demo_case.json', 'demo_expected.json', 'openai.yaml'}
COMMON_SUBDIRS = ('sources', 'source', 'fulltexts', 'full_texts', 'fulltext', 'files', 'materials', 'docs',
                  'documents', 'papers', 'pdfs', 'input')
INPUT_DIRS = ('/input/sources', '/input/source', '/input/fulltexts', '/input/files', '/input/materials',
              '/input/docs', '/input/papers', '/input/pdfs', '/app/work/fulltexts')
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TEXT_CHARS = 200000


def decode_bytes(data):
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        try:
            return data.decode('utf-16')
        except (UnicodeDecodeError, UnicodeError):
            pass
    for enc in ('utf-8-sig', 'gb18030'):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode('latin-1', 'replace')


def strip_html(text):
    text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', text or '')
    text = re.sub(r'(?s)<[^>]+>', ' ', text)
    return html.unescape(text)


def _decode_text(data):
    return decode_bytes(data)


def _decode_pdf_literal(raw):
    out = bytearray()
    i = 0
    n = len(raw)
    mapping = {b'n': 10, b'r': 13, b't': 9, b'b': 8, b'f': 12, b'(': 40, b')': 41, b'\\': 92}
    while i < n:
        ch = raw[i:i + 1]
        if ch == b'\\':
            i += 1
            if i >= n:
                break
            c = raw[i:i + 1]
            if c.isdigit():
                j = i
                while j < n and j < i + 3 and raw[j:j + 1].isdigit():
                    j += 1
                try:
                    out.append(int(raw[i:j], 8) & 0xFF)
                except ValueError:
                    pass
                i = j
                continue
            if c in mapping:
                out.append(mapping[c])
            elif c in (b'\r', b'\n'):
                if c == b'\r' and raw[i + 1:i + 2] == b'\n':
                    i += 1
            else:
                out.extend(c)
            i += 1
        else:
            out.extend(ch)
            i += 1
    return bytes(out)


def _pdf_stream_text(seg):
    dec = None
    try:
        dec = zlib.decompress(seg)
    except zlib.error:
        try:
            dec = zlib.decompressobj().decompress(seg)
        except zlib.error:
            dec = seg if (b'Tj' in seg or b'TJ' in seg) else None
    if not dec:
        return ''
    chunks = []
    pat = rb'\((?:\\.|[^\\()])*\)\s*Tj|\[(.*?)\]\s*TJ'
    for m in re.finditer(pat, dec, re.S):
        blob = m.group(0)
        if blob.rstrip().endswith(b'TJ'):
            parts = re.findall(rb'\((?:\\.|[^\\()])*\)', blob, re.S)
            chunks.append(b''.join(_decode_pdf_literal(p[1:-1]) for p in parts))
        else:
            pm = re.match(rb'\((.*)\)\s*Tj', blob, re.S)
            if pm:
                chunks.append(_decode_pdf_literal(pm.group(1)))
    return _decode_text(b'\n'.join(chunks))


def _pdf_text_stdlib(path):
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return ''
    texts = []
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', raw, re.S):
        t = _pdf_stream_text(m.group(1))
        if t.strip():
            texts.append(t)
    return '\n'.join(texts)


def _pypdf_text(mod, path):
    reader = mod.PdfReader(str(path))
    return '\n'.join((pg.extract_text() or '') for pg in reader.pages)


def _fitz_text(mod, path):
    doc = mod.open(str(path))
    try:
        return '\n'.join((pg.get_text() or '') for pg in doc)
    finally:
        try:
            doc.close()
        except Exception:
            pass


def _pdfminer_text(mod, path):
    return mod.extract_text(str(path)) or ''


def pdf_text(path):
    """Return (text, method) for a PDF using the first available local extractor."""
    p = Path(path)
    exe = shutil.which('pdftotext')
    if exe:
        for args in ([exe, '-layout', str(p), '-'], [exe, str(p), '-']):
            try:
                cp = subprocess.run(args, capture_output=True, timeout=30)
                if cp.returncode == 0 and cp.stdout.strip():
                    return decode_bytes(cp.stdout), 'pdftotext'
            except (OSError, subprocess.SubprocessError):
                break
    for mod_name, fn in (('pypdf', _pypdf_text), ('PyPDF2', _pypdf_text), ('fitz', _fitz_text), ('pdfminer.high_level', _pdfminer_text)):
        try:
            mod = importlib.import_module(mod_name)
        except Exception:
            continue
        try:
            t = fn(mod, p)
            if t and t.strip():
                return t, mod_name.split('.')[0]
        except Exception:
            continue
    t = _pdf_text_stdlib(p)
    if t.strip():
        return t, 'stdlib_zlib'
    return '', 'unavailable'


def _clean_text_out(txt):
    if not txt:
        return ''
    txt = txt.replace('\r\n', '\n').replace('\r', '\n').replace('\x00', '')
    txt = ''.join(('\n' if ch == '\x0c' else ch) if (ch >= ' ' or ch in '\n\t') else ' ' for ch in txt)
    txt = re.sub(r'[ \t]+\n', '\n', txt)
    txt = re.sub(r'\n{3,}', '\n\n', txt)
    return txt.strip()[:MAX_TEXT_CHARS]


def read_document(path):
    """Read a material file and return (text, method); never raises for unreadable files."""
    p = Path(path)
    try:
        data = p.read_bytes()
    except OSError as e:
        return '', 'error:' + type(e).__name__
    if len(data) > MAX_FILE_BYTES:
        return '', 'error:too_large'
    suf = p.suffix.lower()
    if suf == '.pdf' or data[:5] == b'%PDF-':
        txt, method = pdf_text(p)
        out = _clean_text_out(txt)
        if out:
            return out, method
        return '', ('empty' if method != 'unavailable' else 'unavailable')
    txt = decode_bytes(data)
    if suf in ('.html', '.htm'):
        txt = strip_html(txt)
    elif suf in ('.json', '.jsonl'):
        try:
            obj = json.loads(txt)
            if isinstance(obj, dict):
                for k in ('fulltext', 'full_text', 'text', 'content', 'body', 'article', 'abstract'):
                    v = obj.get(k)
                    if isinstance(v, str) and v.strip():
                        txt = v
                        break
        except ValueError:
            pass
    elif suf in ('.csv', '.tsv'):
        try:
            rows = list(csv.reader(io.StringIO(txt), delimiter='\t' if suf == '.tsv' else ','))
            txt = '\n'.join(' | '.join(c.strip() for c in r if c and c.strip()) for r in rows if any(c and c.strip() for c in r))
        except csv.Error:
            pass
    out = _clean_text_out(txt)
    return (out, 'text') if out else ('', 'empty')


def default_search_dirs(case_dir, extra=None):
    """Directories searched for material files: case dir, common subdirs, /input material dirs and explicit extras."""
    dirs = []
    case_dir = Path(case_dir)
    bases = [case_dir] + [case_dir / s for s in COMMON_SUBDIRS]
    bases += [Path(p) for p in INPUT_DIRS]
    for p in (extra or []):
        if p:
            bases.append(Path(p))
    seen = set()
    for b in bases:
        try:
            key = str(b.resolve()).lower()
        except OSError:
            continue
        if key in seen:
            continue
        seen.add(key)
        try:
            if b.is_dir():
                dirs.append(b)
        except OSError:
            continue
    return dirs


def discover_material_files(case_dir, search_dirs=None, limit=80):
    """List candidate source-material files in deterministic path order (bounded)."""
    roots = [Path(d) for d in (search_dirs if search_dirs is not None else default_search_dirs(case_dir))]
    found = []
    seen = set()
    try:
        case_key = str(Path(case_dir).resolve()).lower()
    except OSError:
        case_key = ''
    for root in roots:
        try:
            if not root.is_dir():
                continue
            entries = sorted(root.rglob('*')) if str(root.resolve()).lower() == case_key else sorted(root.iterdir())
        except OSError:
            continue
        for p in entries:
            if len(found) >= limit:
                return found
            try:
                if not p.is_file():
                    continue
            except OSError:
                continue
            name = p.name.lower()
            if p.suffix.lower() not in DOC_SUFFIXES or name in SKIP_NAMES or name.startswith('.') or name.startswith('~$'):
                continue
            parts_low = [x.lower() for x in p.parts]
            if 'scripts' in parts_low or '__pycache__' in parts_low or '.git' in parts_low:
                continue
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            if sz <= 0 or sz > MAX_FILE_BYTES:
                continue
            key = str(p.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            found.append(p)
    return found


_STOP = set('with from that this these those study studies review systematic effect effects impact impacts influence association between among using used into over under after before during about evidence research literature what which whether does their there where when'.split())


def _id_tokens(rec):
    toks = []
    for k in ('id', 'source_id', 'record_id', 'ref', 'ref_key', 'key', 'uid', 'doc_id', 'document_id', 'label', 'code'):
        v = rec.get(k)
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            s = re.sub(r'[^a-z0-9]+', '', str(v).lower())
            if len(s) >= 2 and s not in toks:
                toks.append(s)
    return toks


def _stem_tokens(stem):
    return set(re.findall(r'[a-z0-9]+', stem.lower()))


def match_material_file(rec, files):
    """Match a record to a discovered material file by id token, DOI or title words in the file name."""
    if not files:
        return None
    toks = _id_tokens(rec)
    doi = re.sub(r'[^a-z0-9]+', '', str(rec.get('doi') or '').lower())
    title = str(rec.get('title') or '')
    words = [w for w in re.findall(r'[a-z0-9]{4,}', title.lower()) if w not in _STOP]
    cjk = re.findall(r'[\u4e00-\u9fff]{4,}', title)
    best = None
    for p in files:
        stem = p.stem
        low = stem.lower()
        stoks = _stem_tokens(stem)
        flat = re.sub(r'[^a-z0-9]+', '', low)
        score = 0
        for t in toks:
            if t in stoks:
                score += 6
            elif len(t) >= 3 and t in flat:
                score += 3
        if doi and len(doi) >= 6 and (doi in flat or doi[-8:] in flat):
            score += 5
        if words:
            head = words[:8]
            hit = sum(1 for w in head if w in stoks or w in low)
            if hit >= 3 and hit * 2 >= len(head):
                score += 4
        elif cjk and any(t[:4] in stem for t in cjk):
            score += 4
        if score >= 4 and (best is None or score > best[0]):
            best = (score, p)
    return best[1] if best else None


def materials_summary(files, records_all):
    """Compact deterministic summary of discovered material files and full-text loading outcomes."""
    methods = set()
    for r in records_all:
        for f in r.get('_flags', []):
            for pre in ('fulltext_loaded_from_file:', 'fulltext_auto_matched:'):
                if f.startswith(pre):
                    bits = f.split(':')
                    if len(bits) >= 3 and bits[-1]:
                        methods.add(bits[-1])
    return {'files_discovered': [p.name for p in files],
            'discovered_count': len(files),
            'fulltext_loaded_ids': [r['id'] for r in records_all if r.get('has_fulltext')],
            'extraction_methods': sorted(m for m in methods if m),
            'unreadable_fulltext_ids': [r['id'] for r in records_all if any(f.startswith('fulltext_path_unreadable') for f in r.get('_flags', []))],
            'note': 'Material files are read offline from the case directory, common source subdirectories and /input material folders; no download is attempted.'}
