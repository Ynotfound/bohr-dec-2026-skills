'''Backend selection and normalization: PyMuPDF, pdfplumber, poppler CLI, stdlib native, optional OCR.'''
from __future__ import annotations
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
import rpp_io
import rpp_native
from rpp_io import RppError, r4

def which(name):
    return shutil.which(name)

def available_backends():
    info = {}
    for mod in ('fitz', 'pdfplumber', 'pypdf'):
        try:
            __import__(mod)
            info[mod] = True
        except Exception:
            info[mod] = False
    for exe in ('pdftotext', 'pdftoppm', 'tesseract'):
        info[exe] = which(exe)
    info['native'] = 'builtin'
    return info

def _norm_line(bbox, text, size, font, bold=False, runs=None, flags=None, scripts=None):
    text = rpp_io.norm_ws(text)
    if not text:
        return None
    item = {'bbox': [r4(v) for v in bbox] if bbox else None, 'text': text,
            'size': r4(size) if size else None, 'font': font or '', 'bold': bool(bold),
            'runs': runs or [], 'flags': flags or []}
    if scripts:
        item['scripts'] = scripts
    return item

def _is_eq_tag(t):
    t = (t or '').strip()
    if len(t) < 3 or t[0] != '(' or t[-1] != ')':
        return False
    body = t[1:-1]
    if '.' in body:
        a, b = body.split('.', 1)
        return a.isdigit() and b.isdigit()
    return body.isdigit()

def _merge_eq_tags(lines):
    '''Merge a trailing standalone equation tag line such as "(1)" into the line on its left.'''
    key = lambda l: ((l['bbox'] or [0, 0])[1], (l['bbox'] or [0, 0])[0])
    out = []
    for ln in sorted(lines, key=key):
        if out and ln.get('bbox') and out[-1].get('bbox') and _is_eq_tag(ln.get('text', '')):
            pb = out[-1]['bbox']
            b = ln['bbox']
            cy1 = 0.5 * (pb[1] + pb[3])
            cy2 = 0.5 * (b[1] + b[3])
            sz = max(float(out[-1].get('size') or 10.0), float(ln.get('size') or 10.0))
            if abs(cy1 - cy2) <= max(1.5, 0.4 * sz) and b[0] >= pb[2] - 0.5:
                out[-1]['text'] = rpp_io.norm_ws(out[-1]['text'] + ' ' + ln['text'])
                out[-1]['bbox'] = [min(pb[0], b[0]), min(pb[1], b[1]), max(pb[2], b[2]), max(pb[3], b[3])]
                out[-1]['runs'] = list(out[-1].get('runs') or []) + list(ln.get('runs') or [])
                continue
        out.append(ln)
    return out

def _fitz_tables(page):
    out = []
    if not hasattr(page, 'find_tables'):
        return out
    try:
        tabs = getattr(page.find_tables(), 'tables', []) or []
    except Exception:
        return out
    for t in tabs:
        try:
            grid = t.extract() or []
            rows = [[rpp_io.norm_ws(str(c)) if c is not None else '' for c in row] for row in grid]
            rows = [r for r in rows if any(cell for cell in r)]
            out.append({'bbox': [r4(v) for v in t.bbox], 'rows': rows, 'n_rows': len(rows),
                        'n_cols': max((len(r) for r in rows), default=0), 'method': 'fitz.find_tables',
                        'confidence': 'medium'})
        except Exception:
            continue
    return out

def extract_fitz(path):
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        return _extract_fitz(path)

def _extract_fitz(path):
    import fitz
    doc = fitz.open(path)
    try:
        if getattr(doc, 'needs_pass', False):
            raise RppError('encrypted PDF: password required')
        pages = []
        for i, page in enumerate(doc):
            W = float(page.rect.width)
            H = float(page.rect.height)
            d = page.get_text('dict')
            lines = []
            images = []
            for b in d.get('blocks', []):
                if b.get('type') == 0:
                    for ln in b.get('lines', []):
                        spans = [sp for sp in ln.get('spans', []) if sp.get('text')]
                        if not spans:
                            continue
                        text = ''.join(sp['text'] for sp in spans)
                        x0 = min(sp['bbox'][0] for sp in spans)
                        y0 = min(sp['bbox'][1] for sp in spans)
                        x1 = max(sp['bbox'][2] for sp in spans)
                        y1 = max(sp['bbox'][3] for sp in spans)
                        size = max(float(sp.get('size', 10.0)) for sp in spans)
                        font = str(spans[0].get('font', ''))
                        bold = any(('bold' in str(sp.get('font', '')).lower() or (int(sp.get('flags', 0)) & 16)) for sp in spans)
                        runs = [[r4(sp['bbox'][0]), r4(sp['bbox'][2]), rpp_io.clean_text(sp['text'])] for sp in spans]
                        base_size = max(float(sp.get('size', 10.0)) for sp in spans)
                        big = [sp for sp in spans if float(sp.get('size', 10.0)) >= 0.85 * base_size]
                        base_y = rpp_io.median([float((sp.get('origin') or (0, sp['bbox'][1]))[1]) for sp in big])
                        scripts = []
                        for sp in spans:
                            stxt = rpp_io.norm_ws(sp.get('text', ''))
                            ssz = float(sp.get('size', 10.0))
                            if not stxt or ssz > 0.8 * base_size or len(stxt) > 16 or base_y is None:
                                continue
                            oy = float((sp.get('origin') or (0, sp['bbox'][1]))[1])
                            dy = oy - base_y
                            kind = 'sup' if dy <= -0.18 * base_size else ('sub' if dy >= 0.14 * base_size else None)
                            if kind:
                                scripts.append({'kind': kind, 'text': stxt, 'bbox': [r4(v) for v in sp['bbox']]})
                        item = _norm_line([x0, y0, x1, y1], text, size, font, bold, runs, scripts=scripts)
                        if item:
                            lines.append(item)
                elif b.get('type') == 1:
                    bb = b.get('bbox')
                    images.append({'bbox': [r4(v) for v in bb] if bb else None, 'index': len(images)})
            tables = _fitz_tables(page)
            lines.sort(key=lambda l: (l['bbox'][1], l['bbox'][0]))
            lines = _merge_eq_tags(lines)
            pages.append({'page': i + 1, 'width': round(W, 2), 'height': round(H, 2),
                          'rotation': int(page.rotation or 0), 'lines': lines, 'images': images,
                          'image_count': len(images), 'drawings': 0, 'tables': tables,
                          'char_count': sum(len(l['text']) for l in lines)})
        return {'schema': rpp_io.SCHEMA_EXTRACT, 'backend': 'fitz', 'pdf_version': None, 'pages': pages,
                'warnings': [], 'stats': {'pages': len(pages), 'garbled_chars': 0}}
    finally:
        try:
            doc.close()
        except Exception:
            pass

def extract_pdfplumber(path):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        pages = []
        warnings = []
        for i, page in enumerate(pdf.pages):
            W = float(page.width)
            H = float(page.height)
            words = page.extract_words(use_text_flow=False, keep_blank_chars=False, extra_attrs=['fontname', 'size']) or []
            ws_sorted = sorted(words, key=lambda w: (float(w['top']), float(w['x0'])))
            rows = []
            for wd in ws_sorted:
                t = float(wd['top'])
                if rows and abs(t - rows[-1]['t']) <= max(2.0, 0.35 * float(wd.get('size') or 10.0)):
                    rows[-1]['ws'].append(wd)
                else:
                    rows.append({'t': t, 'ws': [wd]})
            lines = []
            for g in rows:
                ws = sorted(g['ws'], key=lambda w: float(w['x0']))
                segs = []
                for wd in ws:
                    if segs:
                        prev = segs[-1][-1]
                        gap = float(wd['x0']) - float(prev['x1'])
                        lim = max(2.5 * float(wd.get('size') or prev.get('size') or 10.0), 18.0)
                        if gap > lim:
                            has_math = any(('=' in str(x['text']) or any(ch in rpp_io.MATH_CHARS for ch in str(x['text']))) for x in segs[-1])
                            if not (has_math and _is_eq_tag(str(wd['text']))):
                                segs.append([])
                    if not segs:
                        segs.append([])
                    segs[-1].append(wd)
                for seg in segs:
                    if not seg:
                        continue
                    text = ' '.join(str(w['text']) for w in seg)
                    x0 = min(float(w['x0']) for w in seg)
                    x1 = max(float(w['x1']) for w in seg)
                    y0 = min(float(w['top']) for w in seg)
                    y1 = max(float(w['bottom']) for w in seg)
                    size = rpp_io.median([float(w.get('size') or 0) for w in seg]) or None
                    font = str(seg[0].get('fontname') or '')
                    runs = [[r4(w['x0']), r4(w['x1']), rpp_io.clean_text(str(w['text']))] for w in seg]
                    base_size = max(float(w.get('size') or 0) for w in seg)
                    scripts = []
                    if base_size > 0:
                        big = [w for w in seg if float(w.get('size') or 0) >= 0.85 * base_size]
                        base_bottom = rpp_io.median([float(w['bottom']) for w in big])
                        for w in seg:
                            wt = rpp_io.norm_ws(str(w['text']))
                            wsz = float(w.get('size') or 0)
                            if not wt or wsz > 0.8 * base_size or len(wt) > 16 or base_bottom is None:
                                continue
                            dy = float(w['bottom']) - base_bottom
                            kind = 'sup' if dy <= -0.18 * base_size else ('sub' if dy >= 0.14 * base_size else None)
                            if kind:
                                scripts.append({'kind': kind, 'text': wt, 'bbox': [r4(w['x0']), r4(w['top']), r4(w['x1']), r4(w['bottom'])]})
                    item = _norm_line([x0, y0, x1, y1], text, size, font, 'bold' in font.lower(), runs, scripts=scripts)
                    if item:
                        lines.append(item)
            tables = []
            try:
                for t in (page.find_tables() or []):
                    grid = t.extract() or []
                    rows = [[rpp_io.norm_ws(str(c)) if c is not None else '' for c in row] for row in grid]
                    rows = [r for r in rows if any(cell for cell in r)]
                    tables.append({'bbox': [r4(v) for v in t.bbox], 'rows': rows, 'n_rows': len(rows),
                                   'n_cols': max((len(r) for r in rows), default=0),
                                   'method': 'pdfplumber.find_tables', 'confidence': 'high'})
            except Exception as e:
                warnings.append('table extraction failed on page %d: %s' % (i + 1, e))
            images = []
            for j, im in enumerate(page.images or []):
                images.append({'bbox': [r4(im.get('x0')), r4(im.get('top')), r4(im.get('x1')), r4(im.get('bottom'))], 'index': j})
            drawings = len(page.curves or []) + len(page.lines or []) + len(page.rects or [])
            lines.sort(key=lambda l: (l['bbox'][1], l['bbox'][0]))
            lines = _merge_eq_tags(lines)
            pages.append({'page': i + 1, 'width': round(W, 2), 'height': round(H, 2),
                          'rotation': int(page.rotation or 0), 'lines': lines, 'images': images,
                          'image_count': len(images), 'drawings': drawings, 'tables': tables,
                          'char_count': sum(len(l['text']) for l in lines)})
        return {'schema': rpp_io.SCHEMA_EXTRACT, 'backend': 'pdfplumber', 'pdf_version': None, 'pages': pages,
                'warnings': warnings, 'stats': {'pages': len(pages), 'garbled_chars': 0}}

def _local(tag):
    return tag.split('}')[-1]

def extract_poppler(path):
    exe = which('pdftotext')
    if not exe:
        raise RppError('pdftotext not found on PATH')
    cp = subprocess.run([exe, '-bbox-layout', '-enc', 'UTF-8', str(path), '-'], capture_output=True, timeout=150)
    if cp.returncode != 0:
        raise RppError('pdftotext failed: ' + cp.stderr.decode('utf8', 'replace')[:180])
    try:
        root = ET.fromstring(cp.stdout.decode('utf8', 'replace'))
    except ET.ParseError as e:
        raise RppError('cannot parse pdftotext XML output: ' + str(e))
    pages = []
    for pi, pg in enumerate([e for e in root.iter() if _local(e.tag) == 'page']):
        W = float(pg.attrib.get('width', 612))
        H = float(pg.attrib.get('height', 792))
        lines = []
        for ln in [e for e in pg.iter() if _local(e.tag) == 'line']:
            words = [w for w in ln if _local(w.tag) == 'word' and (w.text or '').strip()]
            if not words:
                continue
            xs0 = [float(w.attrib.get('xMin', 0)) for w in words]
            xs1 = [float(w.attrib.get('xMax', 0)) for w in words]
            ys0 = [float(w.attrib.get('yMin', 0)) for w in words]
            ys1 = [float(w.attrib.get('yMax', 0)) for w in words]
            text_ln = ' '.join(w.text.strip() for w in words)
            size = (max(ys1) - min(ys0)) * 0.8 or 10.0
            runs = [[r4(float(w.attrib.get('xMin', 0))), r4(float(w.attrib.get('xMax', 0))), rpp_io.clean_text(w.text.strip())] for w in words]
            hs = [max(0.5, ys1[k] - ys0[k]) for k in range(len(words))]
            base_h = max(hs)
            scripts = []
            big_idx = [k for k in range(len(hs)) if hs[k] >= 0.85 * base_h]
            base_bottom = rpp_io.median([ys1[k] for k in big_idx]) if big_idx else None
            for k, w in enumerate(words):
                wt = rpp_io.norm_ws(w.text.strip())
                if not wt or len(wt) > 16 or hs[k] > 0.8 * base_h or base_bottom is None:
                    continue
                dy = ys1[k] - base_bottom
                kind = 'sup' if dy <= -0.15 * base_h else ('sub' if dy >= 0.115 * base_h else None)
                if kind:
                    scripts.append({'kind': kind, 'text': wt,
                                    'bbox': [r4(xs0[k]), r4(ys0[k]), r4(xs1[k]), r4(ys1[k])]})
            item = _norm_line([min(xs0), min(ys0), max(xs1), max(ys1)], text_ln, size, '',
                              'bold' in str(ln.attrib.get('font', '')).lower(), runs, scripts=scripts)
            if item:
                lines.append(item)
        lines.sort(key=lambda l: (l['bbox'][1], l['bbox'][0]))
        lines = _merge_eq_tags(lines)
        pages.append({'page': pi + 1, 'width': round(W, 2), 'height': round(H, 2), 'rotation': 0, 'lines': lines,
                      'images': [], 'image_count': 0, 'drawings': 0, 'tables': [],
                      'char_count': sum(len(l['text']) for l in lines)})
    return {'schema': rpp_io.SCHEMA_EXTRACT, 'backend': 'poppler', 'pdf_version': None, 'pages': pages,
            'warnings': [], 'stats': {'pages': len(pages), 'garbled_chars': 0}}

def _can_render():
    if which('pdftoppm'):
        return True
    try:
        import fitz
        return True
    except Exception:
        return False

def ocr_engine():
    try:
        import pytesseract
        from PIL import Image
        if which('tesseract'):
            return 'pytesseract'
    except Exception:
        pass
    if which('tesseract') and _can_render():
        return 'tesseract-cli'
    return None

def _render_page_png(pdf_path, page_no, td):
    if which('pdftoppm'):
        prefix = os.path.join(td, 'pg')
        cp = subprocess.run([which('pdftoppm'), '-f', str(page_no), '-l', str(page_no), '-r', '200',
                             '-png', '-singlefile', str(pdf_path), prefix], capture_output=True, timeout=180)
        out = prefix + '.png'
        if cp.returncode == 0 and os.path.isfile(out):
            return out
    try:
        import fitz
        d = fitz.open(pdf_path)
        try:
            pix = d[page_no - 1].get_pixmap(dpi=200)
            out = os.path.join(td, 'pg_%d.png' % page_no)
            pix.save(out)
            return out
        finally:
            d.close()
    except Exception as e:
        raise RppError('cannot render page for OCR: ' + str(e)[:140])

def _ocr_lines(txt):
    out = []
    for raw in txt.splitlines():
        s = rpp_io.norm_ws(raw)
        if len(s) < 2:
            continue
        out.append({'bbox': None, 'text': s, 'size': None, 'font': '', 'bold': False,
                    'runs': [], 'flags': ['ocr']})
    return out

def _ocr_one(pdf_path, page_no, td, engine):
    if engine == 'pytesseract':
        try:
            import pytesseract
            from PIL import Image
            img = Image.open(_render_page_png(pdf_path, page_no, td))
            return _ocr_lines(pytesseract.image_to_string(img))
        except Exception:
            if not which('tesseract'):
                raise
            engine = 'tesseract-cli'
    img = _render_page_png(pdf_path, page_no, td)
    cp = subprocess.run([which('tesseract'), img, 'stdout', '--psm', '6'], capture_output=True, timeout=180)
    if cp.returncode != 0:
        raise RppError('tesseract failed: ' + cp.stderr.decode('utf8', 'replace')[:140])
    return _ocr_lines(cp.stdout.decode('utf8', 'replace'))

def _flag_pages(doc):
    for pg in doc['pages']:
        pg['no_text_layer'] = int(pg.get('char_count', 0)) < 10
        pg.setdefault('ocr', None)
        pg.setdefault('flags', [])
        if pg['no_text_layer']:
            pg['flags'].append('no_text_layer')

def _apply_ocr(doc, pdf_path):
    todo = [pg for pg in doc['pages'] if pg.get('no_text_layer')]
    if not todo:
        return
    engine = ocr_engine()
    if engine is None:
        for pg in todo:
            pg['ocr'] = {'attempted': False, 'reason': 'no OCR engine available (tesseract/pytesseract not installed)'}
            doc['warnings'].append('page %d has no text layer and no OCR engine is available' % pg['page'])
        return
    with tempfile.TemporaryDirectory() as td:
        for pg in todo:
            try:
                lines = _ocr_one(str(pdf_path), pg['page'], td, engine)
                pg['ocr'] = {'attempted': True, 'engine': engine, 'lines': len(lines)}
                if lines:
                    pg['lines'] = lines
                    pg['char_count'] = sum(len(l['text']) for l in lines)
                    pg['no_text_layer'] = False
                    pg.setdefault('flags', []).append('ocr_text')
            except Exception as e:
                pg['ocr'] = {'attempted': True, 'engine': engine, 'error': str(e)[:160]}
                doc['warnings'].append('OCR failed on page %d: %s' % (pg['page'], str(e)[:120]))

def extract_document(path, backend='auto', ocr='off', max_pages=None):
    '''Extract normalized layout from a PDF; backend auto order: fitz, pdfplumber, poppler, native.'''
    p = Path(path)
    if not p.is_file():
        raise RppError('PDF not found: ' + str(path))
    if p.stat().st_size == 0:
        raise RppError('PDF is empty (0 bytes): ' + str(path))
    with open(p, 'rb') as f:
        head = f.read(1024)
    if b'%PDF-' not in head:
        raise RppError('not a PDF (missing %PDF- header): ' + str(path))
    avail = available_backends()
    if backend == 'auto':
        order = []
        if avail.get('fitz'):
            order.append('fitz')
        if avail.get('pdfplumber'):
            order.append('pdfplumber')
        if avail.get('pdftotext'):
            order.append('poppler')
        order.append('native')
    else:
        order = [backend]
    errors = []
    best = None
    best_chars = -1
    for name in order:
        try:
            if name == 'fitz':
                doc = extract_fitz(p)
            elif name == 'pdfplumber':
                doc = extract_pdfplumber(p)
            elif name == 'poppler':
                doc = extract_poppler(p)
            elif name == 'native':
                doc = rpp_native.native_extract(p)
            else:
                raise RppError('unknown backend: ' + str(name))
        except RppError as e:
            if 'encrypted' in str(e).lower():
                raise
            errors.append(name + ': ' + str(e))
            continue
        except Exception as e:
            errors.append(name + ': ' + type(e).__name__ + ': ' + str(e)[:160])
            continue
        doc['sha256'], doc['bytes'] = rpp_io.sha256_file(p)
        doc['file'] = p.name
        chars = sum(pg.get('char_count', 0) for pg in doc['pages'])
        doc['stats'] = dict(doc.get('stats') or {})
        doc['stats']['pages'] = len(doc['pages'])
        doc['stats']['text_chars'] = chars
        if chars > best_chars:
            best = doc
            best_chars = chars
        if chars > 0:
            break
    if best is None:
        raise RppError('no backend could parse the PDF: ' + ' | '.join(errors))
    best['backend_attempts'] = errors + [best['backend'] + ': ok']
    total_pages = len(best['pages'])
    limit = int(max_pages) if max_pages not in (None, '', 0, '0') else 0
    if limit > 0 and total_pages > limit:
        best['pages'] = best['pages'][:limit]
        best['truncated'] = True
        best['total_pages'] = total_pages
        best.setdefault('warnings', []).append('only the first %d of %d pages were extracted (max_pages=%d)' % (limit, total_pages, limit))
    else:
        best['truncated'] = False
        best['total_pages'] = total_pages
    best['stats']['pages'] = len(best['pages'])
    _flag_pages(best)
    if ocr in ('auto', 'force'):
        _apply_ocr(best, p)
    best['stats']['text_chars'] = sum(pg.get('char_count', 0) for pg in best['pages'])
    best['stats']['no_text_pages'] = sum(1 for pg in best['pages'] if pg.get('no_text_layer'))
    return best

def probe(path, backend='auto', ocr='off', max_pages=None):
    doc = extract_document(path, backend=backend, ocr=ocr, max_pages=max_pages)
    return {'file': doc.get('file'), 'bytes': doc.get('bytes'), 'sha256': doc.get('sha256'),
            'backend': doc.get('backend'), 'backend_attempts': doc.get('backend_attempts', []),
            'truncated': bool(doc.get('truncated')), 'total_pages': doc.get('total_pages'),
            'pdf_version': doc.get('pdf_version'),
            'pages': [{'page': pg['page'], 'width': pg['width'], 'height': pg['height'],
                       'lines': len(pg.get('lines', [])), 'chars': pg.get('char_count', 0),
                       'images': pg.get('image_count', 0), 'drawings': pg.get('drawings', 0),
                       'tables': len(pg.get('tables', [])), 'no_text_layer': bool(pg.get('no_text_layer')),
                       'ocr': pg.get('ocr')} for pg in doc['pages']],
            'warnings': doc.get('warnings', []),
            'stats': doc.get('stats', {}),
            'available': available_backends()}
