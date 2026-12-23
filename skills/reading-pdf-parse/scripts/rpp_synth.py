'''Synthetic PDF fixtures and naive-baseline demo for reading-pdf-parse (all content fictional).'''
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import rpp_io

PAGE_W, PAGE_H = 612.0, 792.0
GLYPH_CODES = {'α': 1, 'β': 2, 'γ': 3, '−': 4, 'ﬁ': 5, 'r': 6, 's': 7, 't': 8, '-': 9, 'o': 10, 'd': 11, 'e': 12}


def _lit(bs):
    out = bytearray(b'(')
    for c in bs:
        if c in (0x28, 0x29, 0x5c):
            out.append(0x5c)
            out.append(c)
        elif c < 32 or c > 126:
            out += ('\\%03o' % c).encode('ascii')
        else:
            out.append(c)
    out.append(0x29)
    return bytes(out)


def _pdf_str(font, text):
    if font == 'F2':
        return '<' + ''.join('%04X' % GLYPH_CODES.get(ch, 0) for ch in text) + '>'
    return _lit(text.encode('cp1252', 'replace')).decode('latin-1')


class Stream:
    '''Tiny PDF content-stream builder using top-origin baseline coordinates.'''

    def __init__(self, height=PAGE_H):
        self.h = height
        self.ops = []

    def text(self, x, yb, text, size=10.0, font='F1'):
        self.ops.append('BT /%s %.2f Tf 1 0 0 1 %.2f %.2f Tm %s Tj ET'
                        % (font, size, x, self.h - yb, _pdf_str(font, text)))

    def runs(self, yb, items, size=10.0):
        parts = ['BT']
        for it in items:
            x, font, text = it[0], it[1], it[2]
            sz = it[3] if len(it) > 3 and it[3] is not None else size
            rz = it[4] if len(it) > 4 and it[4] is not None else 0.0
            parts.append('/%s %.2f Tf %.2f Ts 1 0 0 1 %.2f %.2f Tm %s Tj'
                         % (font, sz, rz, x, self.h - yb, _pdf_str(font, text)))
        parts.append('ET')
        self.ops.append(' '.join(parts))

    def image(self, x, y_top, w, h, name='Im1'):
        self.ops.append('q %.2f 0 0 %.2f %.2f %.2f cm /%s Do Q'
                        % (w, h, x, self.h - y_top - h, name))

    def data(self):
        return ('\n'.join(self.ops) + '\n').encode('ascii')


def _lay_runs(yb, segs, size=10.0, x=54.0):
    '''Lay out text segments left to right; kw keys: gap, font, size, rise (gap applies before the segment).'''
    items = []
    cur = x
    for seg in segs:
        text = seg[0]
        kw = seg[1] if len(seg) > 1 else {}
        cur += kw.get('gap', 0.0)
        font = kw.get('font', 'F1')
        sz = kw.get('size', size)
        rz = kw.get('rise', 0.0)
        items.append((round(cur, 2), font, text, sz, rz))
        cur += len(text) * sz * (0.6 if font == 'F2' else 0.5)
    return items


def _stream_obj(d, data, compress=False):
    if compress:
        data = zlib.compress(data, 6)
        d = (d + ' /Filter /FlateDecode').strip()
    head = ('<< ' + d + ' /Length %d >>\nstream\n' % len(data)).encode('ascii')
    return head + data + b'\nendstream'


def build_pdf(objs, trailer_extra=''):
    out = bytearray()
    out += b'%PDF-1.4\n'
    out += bytes([0x25, 0xe2, 0xe3, 0xcf, 0xd3, 0x0a])
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += ('%d 0 obj\n' % i).encode('ascii') + body + b'\nendobj\n'
    xref = len(out)
    n = len(objs) + 1
    out += ('xref\n0 %d\n' % n).encode('ascii') + b'0000000000 65535 f \n'
    for off in offsets:
        out += ('%010d 00000 n \n' % off).encode('ascii')
    tr = '<< /Size %d /Root 1 0 R' % n
    if trailer_extra:
        tr += ' ' + trailer_extra
    tr += ' >>'
    out += ('trailer\n' + tr + '\nstartxref\n%d\n%%%%EOF\n' % xref).encode('ascii')
    return bytes(out)


WIDTHS_500 = '[' + ' '.join(['500'] * 95) + ']'


def _tounicode_cmap():
    lines = ['/CIDInit /ProcSet findresource begin', '12 dict begin', 'begincmap',
             '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
             '/CMapName /SynthSymbols-UCS def', '/CMapType 2 def',
             '1 begincodespacerange', '<0000> <FFFF>', 'endcodespacerange',
             '%d beginbfchar' % len(GLYPH_CODES)]
    for ch, code in sorted(GLYPH_CODES.items(), key=lambda kv: kv[1]):
        lines.append('<%04X> <%04X>' % (code, ord(ch)))
    lines += ['endbfchar', 'endcmap', 'CMapName currentdict /CMap defineresource pop', 'end', 'end']
    return ('\n'.join(lines) + '\n').encode('ascii')


def _cid_widths():
    return ('[' + ' '.join(['600'] * len(GLYPH_CODES)) + ']').encode('ascii')


def _shared_font_objs():
    f1 = ('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding '
          '/FirstChar 32 /LastChar 126 /Widths ' + WIDTHS_500 + ' >>').encode('ascii')
    f2 = (b'<< /Type /Font /Subtype /Type0 /BaseFont /SynthSymbols /Encoding /Identity-H '
          b'/DescendantFonts [10 0 R] /ToUnicode 9 0 R >>')
    tu = _stream_obj('', _tounicode_cmap(), compress=False)
    cid = (b'<< /Type /Font /Subtype /CIDFontType2 /BaseFont /SynthSymbols '
           b'/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> '
           b'/FontDescriptor 11 0 R /DW 600 /W [1 ' + _cid_widths() + b'] >>')
    desc = (b'<< /Type /FontDescriptor /FontName /SynthSymbols /Flags 4 '
            b'/FontBBox [0 -200 1000 800] /ItalicAngle 0 /Ascent 800 /Descent -200 '
            b'/CapHeight 700 /StemV 80 >>')
    return f1, f2, tu, cid, desc


def _image_obj():
    return _stream_obj('/Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8',
                       bytes([0x80]))


RUNHEAD = 'Synthetic Journal of Layered Materials  Vol. 12, 2026'
TITLE = 'Layered Oxide Electrodes: A Synthetic Two-Column Study'
AUTHORS = 'A. Rivera, B. Chen and C. Okafor'
AFFIL = 'Department of Fictional Materials, Example Polytechnic University, Sample City, Fictionaland'
ABSTRACT = ['This fictional article describes a layered oxide electrode model that is built',
            'only from synthetic text so that document parsing can be checked without',
            'any external data. All names, values and references are invented.']
KEYWORDS = 'Keywords: layered oxides; synthetic electrode; text parsing; fixture'
FOOTNOTE = '† Fictional footnote: all entities and values in this article are invented for testing.'
LEFT = [
    (280.0, 'H', '1. Introduction'),
    (296.0, 'B', 'Layered oxide electrodes store charge in'),
    (309.0, 'B', 'stacked sheets. We study a fictional model'),
    (322.0, 'B', 'where the voltage profile follows a simple'),
    (335.0, 'B', 'analytic form. Prior synthetic work set the'),
    (348.0, 'B', 'baseline for these compounds [1]. This'),
    (361.0, 'B', 'fixture tests reading order, headers, and'),
    (374.0, 'B', 'structure recovery without real data.'),
    (395.0, 'H', '2. Methods'),
    (411.0, 'B', 'We represent each electrode as an ordered'),
    (424.0, 'B', 'stack of layers and compute the potential'),
    (437.0, 'B', 'with a simple closed-form expression.'),
    (458.0, 'H', '2.1 Sample preparation'),
    (474.0, 'B', 'Each sample is described by a synthetic'),
    (487.0, 'B', 'thickness parameter and a fictional coupling'),
    (500.0, 'B', 'constant. Values are chosen so that the model'),
    (513.0, 'B', 'can be checked by hand.'),
    (534.0, 'H', '2.2 Measurement protocol'),
    (550.0, 'B', 'We sweep a control parameter and record the'),
    (563.0, 'B', 'response of the fictional electrode.'),
]
RIGHT = [
    (309.0, 'H', '3. Results'),
    (325.0, 'B', 'The model predicts a nearly linear relation'),
    (338.0, 'B', 'between the control parameter and the voltage.'),
    (351.0, 'B', 'The parameters used in this fixture appear'),
    (364.0, 'B', 'in Table 1 together with their meanings.'),
    (385.0, 'EQ', 'E = α h + β (1)'),
    (404.0, 'B', 'Here E is the fictional voltage, h is the layer'),
    (417.0, 'B', 'thickness, and the Greek symbols are invented'),
    (430.0, 'B', 'coupling constants. It is illustrative only.'),
    (447.0, 'B', 'A second synthetic check varies the coupling'),
    (460.0, 'B', 'constant at fixed thickness and records the'),
    (473.0, 'B', 'same monotone trend for every fictional'),
    (486.0, 'B', 'sample listed in Table 1. These numbers'),
    (499.0, 'B', 'carry no physical meaning and only confirm'),
    (512.0, 'B', 'that the parser keeps the column order'),
    (525.0, 'B', 'stable across the synthetic equation.'),
]
TABLE_CAPTION = 'Table 1. Synthetic parameter summary.'
TABLE_ROWS = [['Sample', 'Thickness (nm)', 'Coupling'], ['S1', '12', '0.40'], ['S2', '18', '0.55'], ['S3', '25', '0.70']]
TABLE_COLS_X = [54.0, 210.0, 370.0]
H_DISC = '4. Discussion'
DISC = ['The reported behaviour follows directly from the analytic form assumed in Section 2.',
        'Because the data are generated, no physical claim should be drawn from Table 1.',
        'The fixture exists only to exercise column order, table grids, and caption linking.']
H_CONCL = '5. Conclusion'
CONCL = ['Layered oxide electrodes can be described with a compact synthetic model that is',
         'easy to check by hand. The fixture shows that parsing recovers columns, tables,',
         'equations, captions, and references deterministically.']
FIG_CAPTION = ['Figure 1. Fictional response curve of the layered oxide model used in',
               'this synthetic fixture; the placeholder image carries no data.']
H_REFS = 'References'
REFS = ['[1] Rivera, A., and Chen, B. (2024). Fictional layered oxide models. J. Synth. Mat. 12, 1-9.',
        '[2] Okafor, C. (2025). Synthetic electrodes: a parser fixture. Imaginary Reviews 3, 45-52.',
        '[3] Sample, D., and Example, E. (2026). Text grids without real data. Fake Press, 7, 100-110.']


def _eq_runs(x):
    return [(x, 'F1', 'E = '), (x + 20.0, 'F2', 'α'), (x + 26.0, 'F1', ' h + '),
            (x + 51.0, 'F2', 'β'), (540.0, 'F1', '(1)')]


def _two_col_stream_p1():
    st = Stream()
    st.text(54.0, 40.0, RUNHEAD, 8.0)
    st.text(300.0, 756.0, '1', 8.0)
    st.text(54.0, 104.0, TITLE, 16.0)
    st.text(54.0, 128.0, AUTHORS, 10.5)
    st.text(54.0, 148.0, AFFIL, 9.0)
    st.text(54.0, 174.0, 'Abstract', 11.5)
    for yb, line in zip((191.0, 204.0, 217.0), ABSTRACT):
        st.text(54.0, yb, line, 10.0)
    st.text(54.0, 235.0, KEYWORDS, 10.0)
    rows = {}
    for yb, kind, text in LEFT:
        rows.setdefault(yb, []).append(('L', kind, text))
    for yb, kind, text in RIGHT:
        rows.setdefault(yb, []).append(('R', kind, text))
    for yb in sorted(rows):
        for side, kind, text in rows[yb]:
            x = 54.0 if side == 'L' else 318.0
            if kind == 'EQ':
                st.runs(yb, _eq_runs(x), 10.0)
            else:
                st.text(x, yb, text, 11.5 if kind == 'H' else 10.0)
    st.text(54.0, 722.0, FOOTNOTE, 8.5)
    return st


def _two_col_stream_p2():
    st = Stream()
    st.text(54.0, 40.0, RUNHEAD, 8.0)
    st.text(300.0, 756.0, '2', 8.0)
    st.text(54.0, 84.0, TABLE_CAPTION, 9.5)
    for i, row in enumerate(TABLE_ROWS):
        yb = 98.0 + 14.0 * i
        st.runs(yb, [(x, 'F1', cell) for x, cell in zip(TABLE_COLS_X, row)], 10.0)
    st.text(54.0, 176.0, H_DISC, 11.5)
    for yb, line in zip((192.0, 205.0, 218.0), DISC):
        st.text(54.0, yb, line, 10.0)
    st.text(54.0, 239.0, H_CONCL, 11.5)
    for yb, line in zip((255.0, 268.0, 281.0), CONCL):
        st.text(54.0, yb, line, 10.0)
    st.image(54.0, 300.0, 240.0, 120.0)
    for yb, line in zip((448.0, 461.0), FIG_CAPTION):
        st.text(54.0, yb, line, 9.5)
    st.text(54.0, 494.0, H_REFS, 11.5)
    for yb, line in zip((510.0, 523.0, 536.0), REFS):
        st.text(54.0, yb, line, 9.5)
    return st


def build_two_col(compress=True):
    '''Two-page fictional article: two-column body on page 1, table/figure/references on page 2.'''
    f1, f2, tu, cid, desc = _shared_font_objs()
    c1 = _stream_obj('', _two_col_stream_p1().data(), compress=compress)
    c2 = _stream_obj('', _two_col_stream_p2().data(), compress=compress)
    res = '/Resources << /Font << /F1 7 0 R /F2 8 0 R >> /XObject << /Im1 12 0 R >> >>'
    page1 = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    page2 = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 6 0 R >>').encode('ascii')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>',
            b'<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>',
            page1, c1, page2, c2, f1, f2, tu, cid, desc, _image_obj()]
    return build_pdf(objs)

def build_scanned():
    '''One-page PDF with a single large placeholder image and no text layer.'''
    st = Stream()
    st.image(100.0, 100.0, 400.0, 600.0)
    c = _stream_obj('', st.data(), compress=True)
    page = (b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            b'/Resources << /XObject << /Im1 5 0 R >> >> /Contents 4 0 R >>')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            page, c, _image_obj()]
    return build_pdf(objs)


def build_encrypted():
    '''One-page PDF whose trailer declares encryption (no password available offline).'''
    st = Stream()
    st.text(72.0, 100.0, 'Encrypted synthetic page that cannot be read offline.', 12.0)
    c = _stream_obj('', st.data(), compress=False)
    f1 = _shared_font_objs()[0]
    page = (b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] '
            b'/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>')
    enc = b'<< /Filter /Standard /V 1 /R 2 /O <' + b'00' * 32 + b'> /U <' + b'00' * 32 + b'> /P -1 >>'
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            page, c, f1, enc]
    return build_pdf(objs, trailer_extra='/Encrypt 6 0 R /ID [<00><00>]')


def truth_two_col():
    '''Ground truth for the fictional two_col fixture.'''
    headings = [{'number': '1', 'title': 'Introduction', 'level': 1},
                {'number': '2', 'title': 'Methods', 'level': 1},
                {'number': '2.1', 'title': 'Sample preparation', 'level': 2},
                {'number': '2.2', 'title': 'Measurement protocol', 'level': 2},
                {'number': '3', 'title': 'Results', 'level': 1},
                {'number': '4', 'title': 'Discussion', 'level': 1},
                {'number': '5', 'title': 'Conclusion', 'level': 1},
                {'number': None, 'title': 'References', 'level': 1}]
    order = [TITLE, AUTHORS, AFFIL, 'Abstract'] + list(ABSTRACT) + [KEYWORDS]
    order += [t for _yb, _k, t in LEFT] + [t for _yb, _k, t in RIGHT] + [FOOTNOTE]
    order += [TABLE_CAPTION] + [' '.join(r) for r in TABLE_ROWS]
    order += [H_DISC] + list(DISC) + [H_CONCL] + list(CONCL) + list(FIG_CAPTION) + [H_REFS] + list(REFS)
    return {'file': 'two_col.pdf', 'pages': 2, 'title': TITLE,
            'authors': ['A. Rivera', 'B. Chen', 'C. Okafor'], 'affiliations': [AFFIL],
            'abstract_contains': 'fictional article describes a layered oxide electrode model',
            'keywords': ['layered oxides', 'synthetic electrode', 'text parsing', 'fixture'],
            'headings': headings,
            'header_text': 'Synthetic Journal of Layered Materials Vol. 12, 2026',
            'footer_page_numbers': ['1', '2'], 'footnote_startswith': '†',
            'table': {'caption': TABLE_CAPTION, 'rows': TABLE_ROWS, 'n_rows': 4, 'n_cols': 3},
            'equation': {'number': '1', 'text': 'E = α h + β', 'symbols': ['α', 'β']},
            'captions': [{'kind': 'table', 'label': 'Table 1'}, {'kind': 'figure', 'label': 'Figure 1'}],
            'figures': [{'label': 'Figure 1', 'caption_startswith': 'Figure 1. Fictional response curve'}],
            'references': [{'label': '[1]', 'year': '2024'}, {'label': '[2]', 'year': '2025'},
                           {'label': '[3]', 'year': '2026'}],
            'reading_order_lines': order}


def _decode_naive(bs, font):
    type0 = bool(font.get('type0'))
    tounicode = font.get('tounicode')
    out = []
    if type0:
        codes = [int.from_bytes(bs[i:i + 2], 'big') for i in range(0, len(bs) - 1, 2)]
        for c in codes:
            ch = (tounicode or {}).get(c)
            out.append(ch if ch is not None else chr(0xfffd))
    else:
        for c in bytes(bs):
            ch = tounicode.get(c) if tounicode is not None else None
            if ch is None:
                try:
                    ch = bytes([c]).decode(font.get('base_enc', 'cp1252'))
                except Exception:
                    ch = '?'
            out.append(ch)
    return rpp_io.clean_text(''.join(out))


def naive_stream_text(pdf_path):
    '''Naive baseline: shown strings concatenated in raw content-stream order (no layout logic).'''
    import rpp_native
    with open(pdf_path, 'rb') as f:
        data = f.read()
    doc = rpp_native.NativePdf(data)
    pages_out = []
    for node, inh in doc.pages:
        fonts, _cnt = doc.page_fonts(inh.get('Resources'))
        content = doc.page_content(node)
        cur_font = ''
        ops = []
        shown = []
        for kind, val in rpp_native.content_tokens(content):
            if kind == 'val':
                ops.append(val)
                continue
            op = val
            if op == 'Tf' and len(ops) >= 2:
                cur_font = str(ops[-2])
            elif op in ('Tj', 'TJ', "'", '"') and ops:
                arg = ops[-1]
                parts = []
                if isinstance(arg, list):
                    parts = [x for x in arg if isinstance(x, bytes)]
                elif isinstance(arg, bytes):
                    parts = [arg]
                txt = ''.join(_decode_naive(p, fonts.get(cur_font) or {}) for p in parts)
                if txt.strip():
                    shown.append(txt)
            ops = []
        pages_out.append(' '.join(shown))
    return chr(10).join(pages_out)


def _evaluate_two_col(parsed, truth, naive_text):
    text = parsed.get('full_text') or ''
    meta = parsed.get('metadata') or {}
    tt = rpp_io.tokens(' '.join(truth['reading_order_lines']))
    st = rpp_io.tokens(text)
    nt = rpp_io.tokens(naive_text)
    secs = parsed.get('sections') or []
    tabs = parsed.get('tables') or []
    eqs = parsed.get('equations') or []
    refs = parsed.get('references') or []
    figs = parsed.get('figures') or []
    caps = parsed.get('captions') or []
    hf = parsed.get('headers_footers') or []
    sec_rows = [{'number': s.get('number'), 'title': s.get('title'), 'level': s.get('level')} for s in secs]
    sec_ok = sec_rows == truth['headings']
    table_ok = (bool(tabs) and tabs[0].get('rows') == truth['table']['rows']
                and tabs[0].get('n_rows') == 4 and tabs[0].get('n_cols') == 3
                and tabs[0].get('caption_block') is not None)
    eq_ok = (bool(eqs) and eqs[0].get('number') == '1'
             and eqs[0].get('text') == truth['equation']['text']
             and eqs[0].get('symbols') == ['α', 'β'])
    ref_ok = ([r.get('label') for r in refs] == ['[1]', '[2]', '[3]']
              and [r.get('year') for r in refs] == ['2024', '2025', '2026'])
    fig_ok = bool(figs) and figs[0].get('label') == 'Figure 1'
    cap_labels = [c.get('label') for c in caps]
    header_leaks_skill = text.count(truth['header_text']) + sum(1 for b in parsed.get('blocks') or []
                                                               if b.get('role') == 'page_number')
    header_leaks_naive = rpp_io.norm_ws(naive_text).count(truth['header_text'])
    skill = {'title_ok': meta.get('title') == truth['title'],
             'authors_ok': meta.get('authors') == truth['authors'],
             'affiliations_ok': meta.get('affiliations') == truth['affiliations'],
             'abstract_ok': truth['abstract_contains'] in (meta.get('abstract') or ''),
             'keywords_ok': meta.get('keywords') == truth['keywords'],
             'sections_found': len(secs), 'sections_match_truth': sec_ok,
             'tables_found': len(tabs), 'table_ok': table_ok,
             'equations_found': len(eqs), 'equation_ok': eq_ok,
             'references_found': len(refs), 'references_ok': ref_ok,
             'figures_found': len(figs), 'figure_ok': fig_ok,
             'captions_found': len(caps), 'captions_ok': cap_labels == ['Table 1', 'Figure 1'],
             'headers_footers_removed': len(hf), 'header_footer_leaks': header_leaks_skill}
    naive = {'title': None, 'sections_found': 0, 'tables_found': 0, 'equations_found': 0,
             'references_found': 0, 'figures_found': 0, 'captions_found': 0,
             'headers_footers_removed': 0, 'header_footer_leaks': header_leaks_naive,
             'order_lcs': rpp_io.r4(rpp_io.lcs_ratio(tt, nt)), 'tokens': len(nt)}
    return {'order_lcs_skill': rpp_io.r4(rpp_io.lcs_ratio(tt, st)), 'order_lcs_naive': naive['order_lcs'],
            'tokens_truth': len(tt), 'tokens_skill': len(st), 'tokens_naive': len(nt),
            'skill': skill, 'naive_baseline': naive}


def run_demo(out_dir, verbose=True):
    '''Build synthetic PDFs, run the skill and a naive baseline, write artifacts and a report.'''
    import rpp_backends
    import rpp_struct
    import rpp_compose
    import rpp_verify
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    blobs = {'two_col.pdf': build_two_col(compress=True), 'two_col_plain.pdf': build_two_col(compress=False),
             'scanned.pdf': build_scanned(), 'encrypted.pdf': build_encrypted(), 'bad.pdf': b'This is not a PDF.',
             'aligned_cols.pdf': build_aligned_two_col(), 'three_col.pdf': build_three_col(),
             'hard_features.pdf': build_hard(), 'form_xobject.pdf': build_form_xobject(),
             'ucs2_font.pdf': build_ucs2_font()}
    for name in sorted(blobs):
        p = os.path.join(out_dir, name)
        with open(p, 'wb') as f:
            f.write(blobs[name])
        paths[name] = p
    cfg = rpp_io.load_config(os.path.join(os.path.dirname(HERE), 'assets', 'config.json'))
    truth = truth_two_col()
    doc = rpp_backends.extract_document(paths['two_col.pdf'], backend='auto', ocr='off')
    parsed = rpp_struct.build_document(doc, cfg)
    ver = rpp_verify.verify_parsed(parsed)
    naive_text = naive_stream_text(paths['two_col.pdf'])
    ev = _evaluate_two_col(parsed, truth, naive_text)
    case = {'case_id': 'synthetic-two-col',
            'output_contract': {'fields': ['title', 'abstract', 'sections', 'tables', 'equations',
                                           'references', 'figures', 'full_text', 'evidence',
                                           'uncertainty', 'status']}}
    result = rpp_compose.finalize(parsed, case=case, notes=['synthetic demo fixture, not a real paper'])
    rpp_io.write_json(os.path.join(out_dir, 'parsed.json'), parsed)
    rpp_io.write_text(os.path.join(out_dir, 'reading.md'), rpp_struct.render_markdown(parsed))
    rpp_io.write_json(os.path.join(out_dir, 'result.json'), result)
    doc_s = rpp_backends.extract_document(paths['scanned.pdf'], backend='auto', ocr='off')
    parsed_s = rpp_struct.build_document(doc_s, cfg)
    scanned = {'status': parsed_s.get('status'), 'blocks': len(parsed_s.get('blocks') or []),
               'uncertainties': [u.get('kind') for u in parsed_s.get('uncertainties') or []]}
    try:
        rpp_backends.extract_document(paths['encrypted.pdf'], backend='auto', ocr='off')
        encrypted = {'raised': False, 'message': None}
    except rpp_io.RppError as e:
        encrypted = {'raised': True, 'message': str(e)}
    try:
        rpp_backends.extract_document(paths['bad.pdf'], backend='auto', ocr='off')
        bad = {'raised': False, 'message': None}
    except rpp_io.RppError as e:
        bad = {'raised': True, 'message': str(e)}
    report = {'fictional': True,
              'note': 'Self-test diagnostics from invented PDFs; not official scores.',
              'backend_used': doc.get('backend'), 'backend_attempts': doc.get('backend_attempts'),
              'two_col': ev, 'verification': ver['summary'],
              'result_verification': result.get('result_verification', {}).get('summary'),
              'scanned': scanned, 'encrypted': encrypted, 'bad_input': bad,
              'files': sorted(blobs)}
    report['fixtures'] = _demo_fixtures(paths, cfg, out_dir)
    rpp_io.write_json(os.path.join(out_dir, 'demo_report.json'), report)
    if verbose:
        sys.stdout.write(rpp_io.dumps_stable(report))
    return 0


BANNER_A = 'Synthetic Conference Preprints 2026'
TITLE_A = 'Aligned Two-Column Layout: A Fictional Fixture'
AUTHORS_A = 'A. Rivera, B. Chen and C. Okafor'
AFFIL_A = 'Fictional Institute of Technology, Sample City'
ALIGN_LEFT = [
    ('H', '1. Introduction'),
    ('B', 'This fictional page tests aligned columns.'),
    ('B', 'Every sentence is invented for parsing.'),
    ('B', 'Left and right rows share a baseline so a'),
    ('B', 'naive reader would interleave the text.'),
    ('B', 'The gutter between columns must win here.'),
    ('H', '2. Methods'),
    ('B', 'We place short sentences in two columns.'),
    ('B', 'Body lines are long enough for a gutter.'),
    ('B', 'The layout stays synthetic and controlled.'),
    ('B', 'No real measurement appears in this row.'),
    ('B', 'Only reading order is checked by this test.'),
]
ALIGN_RIGHT = [
    ('H', '3. Results'),
    ('B', 'The left column is read before this one.'),
    ('B', 'Rows line up across the central gutter.'),
    ('B', 'Each line ends with a simple full stop.'),
    ('B', 'The fixture keeps every word fictional.'),
    ('B', 'Alignment must not turn columns into rows.'),
    ('H', '4. Conclusion'),
    ('B', 'Aligned columns are ordered left to right.'),
    ('B', 'The synthetic check confirms the behaviour.'),
    ('B', 'No table should be detected on this page.'),
    ('B', 'Captions and figures are absent by design.'),
    ('B', 'Parsing stays deterministic for this fixture.'),
]


def _aligned_stream():
    st = Stream()
    st.text(54.0, 30.0, BANNER_A, 8.0)
    st.text(54.0, 54.0, TITLE_A, 16.0)
    st.text(54.0, 78.0, AUTHORS_A, 10.5)
    st.text(54.0, 94.0, AFFIL_A, 9.0)
    for i in range(len(ALIGN_LEFT)):
        yb = 120.0 + 13.0 * i
        for x, seq in ((54.0, ALIGN_LEFT), (318.0, ALIGN_RIGHT)):
            kind, text = seq[i]
            st.text(x, yb, text, 11.5 if kind == 'H' else 10.0)
    st.text(300.0, 770.0, '1', 8.0)
    return st


def build_aligned_two_col():
    '''One-page fictional article whose left and right rows share identical baselines.'''
    c = _stream_obj('', _aligned_stream().data(), compress=True)
    f1 = _shared_font_objs()[0]
    res = '/Resources << /Font << /F1 5 0 R >> >>'
    page = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            page, c, f1]
    return build_pdf(objs)


def truth_aligned_two_col():
    '''Ground truth for the fictional aligned two-column fixture.'''
    headings = [{'number': n, 'title': t, 'level': 1}
                for n, t in (('1', 'Introduction'), ('2', 'Methods'), ('3', 'Results'), ('4', 'Conclusion'))]
    order = [BANNER_A, TITLE_A, AUTHORS_A, AFFIL_A]
    order += [t for _k, t in ALIGN_LEFT] + [t for _k, t in ALIGN_RIGHT]
    return {'file': 'aligned_cols.pdf', 'pages': 1, 'title': TITLE_A,
            'authors': ['A. Rivera', 'B. Chen', 'C. Okafor'], 'affiliations': [AFFIL_A],
            'front_matter': [BANNER_A], 'header_texts': [],
            'headings': headings, 'reading_order_lines': order,
            'native_columns': 2, 'native_method': 'column_gutter_xy'}


def _order_metrics(parsed, truth, naive_text):
    '''Token-level LCS of full_text against ground-truth reading order, skill vs naive stream baseline.'''
    tt = rpp_io.tokens(' '.join(truth['reading_order_lines']))
    st = rpp_io.tokens(parsed.get('full_text') or '')
    nt = rpp_io.tokens(naive_text)
    return {'order_lcs_skill': rpp_io.r4(rpp_io.lcs_ratio(tt, st)),
            'order_lcs_naive': rpp_io.r4(rpp_io.lcs_ratio(tt, nt)),
            'tokens_truth': len(tt), 'tokens_skill': len(st), 'tokens_naive': len(nt)}


def _evaluate_columns(parsed, truth, naive_text):
    '''Evaluate a multi-column fixture: structure, column basis, front matter and reading-order LCS.'''
    meta = parsed.get('metadata') or {}
    secs = parsed.get('sections') or []
    basis = parsed.get('reading_order_basis') or []
    p1 = basis[0] if basis else {}
    sec_rows = [{'number': s.get('number'), 'title': s.get('title'), 'level': s.get('level')} for s in secs]
    hf = parsed.get('headers_footers') or []
    out = _order_metrics(parsed, truth, naive_text)
    out['skill'] = {'title_ok': meta.get('title') == truth['title'],
                    'authors_ok': meta.get('authors') == truth['authors'],
                    'affiliations_ok': meta.get('affiliations') == truth['affiliations'],
                    'front_matter_ok': (meta.get('front_matter') or []) == truth.get('front_matter', []),
                    'title_basis': meta.get('title_basis'),
                    'sections_found': len(secs), 'sections_match_truth': sec_rows == truth['headings'],
                    'columns_page1': p1.get('columns'), 'method_page1': p1.get('method'),
                    'gutters_page1': p1.get('gutters'),
                    'basis_pages': len(basis),
                    'tables_found': len(parsed.get('tables') or []),
                    'equations_found': len(parsed.get('equations') or []),
                    'references_found': len(parsed.get('references') or []),
                    'headers_footers_removed': len(hf),
                    'hf_roles': [h.get('role') for h in hf],
                    'status': parsed.get('status'),
                    'uncertainties': [u.get('kind') for u in parsed.get('uncertainties') or []]}
    naive_norm = rpp_io.norm_ws(naive_text)
    out['naive_baseline'] = {'header_leaks': sum(naive_norm.count(rpp_io.norm_ws(t)) for t in truth.get('header_texts', [])),
                             'title': None, 'sections_found': 0, 'tables_found': 0, 'equations_found': 0,
                             'references_found': 0, 'headers_footers_removed': 0,
                             'order_lcs': out['order_lcs_naive'], 'tokens': out['tokens_naive']}
    return out


RUNHEAD_3 = 'Synthetic Three-Column Letters  Vol. 3, 2026'
TITLE_3 = 'Three-Column Brief: A Fictional Layout Test'
AUTHORS_3 = 'A. Rivera, B. Chen, C. Okafor, D. Sample, E. Example and F. Fictional'
AFFIL_3 = 'Fictional Institute of Technology, Department of Synthetic Informatics, Sample City'
XS_3 = [48.0, 222.0, 404.0]
P1_3 = {
    'C1': ['1. Introduction', 'This brief is fictional only.', 'It checks three column order.', 'Every line is invented here.', 'No real data appears below.', 'Readers should see column one.', 'Then column two follows it.', '2. Methods', 'We place lines in columns.', 'Each line has a simple end.', 'Wide gaps separate columns.', 'A header repeats on page two.', 'Footers are only page numbers.', 'Layout is plain and synthetic.'],
    'C2': ['3. Results', 'Column two follows column one.', 'Each body line stays short.', 'No caption sits in this text.', 'This fixture checks the order.', 'Nothing here is a real result.', 'Only invented words are used.', '4. Discussion', 'Gutters come from geometry.', 'Three columns use two gutters.', 'Rows share a common baseline.', 'Reading order follows columns.', 'This paragraph is invented.', 'Checks end with a full stop.'],
    'C3': ['5. Conclusion', 'Column three is read last now.', 'Column three closes the page.', 'All content is synthetic text.', 'No real paper has this layout.', 'The test only checks ordering.', 'Parsing stays deterministic.', 'Appendix', 'Extra lines fill column three.', 'They are only in this fixture.', 'Every claim here is invented.', 'The text has no real values.', 'Nothing here should be cited.', 'The appendix ends with this.'],
}
P2_3 = {
    'C1': ['6. Robustness', 'Page two repeats the header.', 'Footers are removed again.', 'Columns keep the same order.', 'Robustness is fictional here.', 'No real test was performed.', '7. Limitations', 'Only invented limits appear.', 'Short lines fit each column.', 'Each column has its own gap.', 'Nothing here is measured.', 'The text is a parser fixture.'],
    'C2': ['8. Outlook', 'Outlook is a fictional label.', 'The synthetic text ends soon.', 'No figure or table is shown.', 'The middle column stays plain.', 'Every word is made up here.', 'Rows never merge across gaps.', 'The gutter is wide and clear.', 'Three columns appear again.', 'The parser reads left first.', 'Then it reads the middle one.', 'The right column comes last.'],
    'C3': ['The last column has no title.', 'It continues the same section.', 'Every line is short and plain.', 'The page ends with this block.', 'No tables hide in this text.', 'Citations are absent here.', 'Nothing here should be quoted.', 'This fixture is almost done.', 'Only the footer remains below.', 'It is removed as a number.', 'All three columns were read.', 'The synthetic check ends here.'],
}


def _is_head_3(t, pno):
    if t == 'Appendix':
        return True
    if pno == 1:
        return t[:1].isdigit() and t[1:3] == '. '
    return t[:2] in ('6.', '7.', '8.')


def _three_col_stream(pno):
    st = Stream()
    st.text(48.0, 32.0, RUNHEAD_3, 8.0)
    st.text(300.0, 760.0, str(pno), 8.0)
    if pno == 1:
        st.text(54.0, 60.0, TITLE_3, 16.0)
        st.text(54.0, 84.0, AUTHORS_3, 10.5)
        st.text(54.0, 100.0, AFFIL_3, 9.0)
        cols = [P1_3['C1'], P1_3['C2'], P1_3['C3']]
        y0 = 130.0
    else:
        cols = [P2_3['C1'], P2_3['C2'], P2_3['C3']]
        y0 = 82.0
    for i in range(max(len(c) for c in cols)):
        for ci, lines in enumerate(cols):
            if i < len(lines):
                t = lines[i]
                st.text(XS_3[ci], y0 + 12.5 * i, t, 11.5 if _is_head_3(t, pno) else 10.0)
    return st


def build_three_col(compress=True):
    '''Two-page fictional article in three columns; content rows are emitted interleaved across columns.'''
    f1 = _shared_font_objs()[0]
    c1 = _stream_obj('', _three_col_stream(1).data(), compress=compress)
    c2 = _stream_obj('', _three_col_stream(2).data(), compress=compress)
    res = '/Resources << /Font << /F1 7 0 R >> >>'
    page1 = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    page2 = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 6 0 R >>').encode('ascii')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>',
            page1, c1, page2, c2, f1]
    return build_pdf(objs)


def truth_three_col():
    '''Ground truth for the fictional three-column fixture.'''
    heads = [('1', 'Introduction'), ('2', 'Methods'), ('3', 'Results'), ('4', 'Discussion'),
             ('5', 'Conclusion'), (None, 'Appendix'), ('6', 'Robustness'), ('7', 'Limitations'), ('8', 'Outlook')]
    headings = [{'number': n, 'title': t, 'level': 1} for n, t in heads]
    order = [TITLE_3, AUTHORS_3, AFFIL_3]
    for pg in (P1_3, P2_3):
        for key in ('C1', 'C2', 'C3'):
            order += pg[key]
    return {'file': 'three_col.pdf', 'pages': 2, 'title': TITLE_3,
            'authors': ['A. Rivera', 'B. Chen', 'C. Okafor', 'D. Sample', 'E. Example', 'F. Fictional'],
            'affiliations': [AFFIL_3], 'front_matter': [], 'header_texts': [RUNHEAD_3],
            'headings': headings, 'reading_order_lines': order,
            'native_columns': 3, 'native_method': 'multi_column_gutter_xy'}


BANNER_H = 'Synthetic Preprints in Materials  DOI 10.9999/fict.2026.0001'
TITLE_H = 'Traceable Parsing of Scripts, Hyphenation and References'
AUTHORS_H = 'D. Sample, E. Example and F. Fictional'
AFFIL_H = 'Institute of Fictional Informatics, Example University, Sample City'
ABSTRACT_H = ['This fictional article collects text features that a parser must',
              'keep traceable: scripts, hyphenation, a ligature and a small',
              'table. Every value and reference below is entirely invented.']
KEYWORDS_H = 'Keywords: scripts; hyphenation; references; fixture'
EQ_H = 'P = α x + γ (2)'
M1_H = 'We model the fictional electrode with a simple'
M2_H = 'algebraic relation between power and flux.'
M3_SEGS = [('where ', {}), ('α', {'font': 'F2'}), (' and ', {}), ('γ', {'font': 'F2'}), (' are fictional constants and x', {})]
M3_H = 'where α and γ are fictional constants and x'
M4_H = 'is a synthetic control variable.'
M5_H = 'For every fictitious sample the power flux plot'
M6_H = 'is linear. The electrochemical response'
C1_H = 'continues across the page boundary in this fixture.'
R1_H = 'Synthetic electrical readings appear in Table 2.'
CAP_H = 'Table 2. Synthetic electrical readings.'
TABLE_ROWS_H = [['Sample', 'Voltage (V)', 'Current (mA)', 'Note'], ['S1', '1.20', '3.40', 'ok'],
                ['S2', '1.25', '3.55', 'ok'], ['S3', '1.30', '3.60', 'ok']]
TABLE_COLS_X_H = [54.0, 180.0, 300.0, 430.0]
D1_H = 'The readings are invented and serve only to test'
D2_H = 'table extraction in this fictional document.'
REF_H = ['1. Rivera, A., and Chen, B. (2023). Layered electrodes. J. Synth. Mat. 12, 1-9. doi:10.1234/jsm.2023.001',
         '2. Okafor, C. (2024). Synthetic response curves. Imaginary Reviews 3, 45-52. https://example.org/fict/okaf',
         '3. Sample, D. (2025). Text grids without real data. Fake Press, 7, 100-110. arXiv:2501.00003']


def _hard_stream_p1():
    st = Stream()
    st.text(54.0, 34.0, BANNER_H, 8.0)
    st.text(54.0, 58.0, TITLE_H, 16.0)
    st.text(54.0, 80.0, AUTHORS_H, 10.5)
    st.text(54.0, 96.0, AFFIL_H, 9.0)
    st.text(54.0, 118.0, 'Abstract', 11.5)
    for yb, t in zip((134.0, 147.0, 160.0), ABSTRACT_H):
        st.text(54.0, yb, t, 10.0)
    st.text(54.0, 180.0, KEYWORDS_H, 10.0)
    st.text(54.0, 204.0, '1. Introduction', 11.5)
    st.text(54.0, 220.0, 'The electro-', 10.0)
    st.runs(233.0, _lay_runs(233.0, [('chemical response of layered oxides', {}),
                                      ('2', {'size': 6.5, 'rise': 3.2, 'gap': 2.5}),
                                      (' has been studied', {'gap': 2.5}),
                                      ('3', {'size': 6.5, 'rise': 3.2, 'gap': 2.5}),
                                      ('.', {'gap': 0.5})], 10.0), 10.0)
    st.runs(246.0, _lay_runs(246.0, [('In this fixture the ', {}), ('ﬁrst-order', {'font': 'F2'}),
                                      (' trend is fully', {})], 10.0), 10.0)
    st.text(54.0, 259.0, 'synthetic and carries no physical meaning.', 10.0)
    st.text(54.0, 284.0, '2. Methods', 11.5)
    st.text(54.0, 300.0, M1_H, 10.0)
    st.text(54.0, 313.0, M2_H, 10.0)
    st.runs(341.0, [(54.0, 'F1', 'P = '), (74.0, 'F2', 'α'), (80.0, 'F1', ' x + '),
                    (105.0, 'F2', 'γ'), (540.0, 'F1', '(2)')], 10.0)
    st.runs(363.0, _lay_runs(363.0, M3_SEGS, 10.0), 10.0)
    st.text(54.0, 376.0, M4_H, 10.0)
    st.text(54.0, 398.0, M5_H, 10.0)
    st.text(54.0, 411.0, M6_H, 10.0)
    st.text(300.0, 764.0, '1', 8.0)
    return st


def _hard_stream_p2():
    st = Stream()
    st.text(54.0, 764.0, '2', 8.0)
    st.text(54.0, 84.0, C1_H, 10.0)
    st.text(54.0, 108.0, '3. Results', 11.5)
    st.text(54.0, 126.0, R1_H, 10.0)
    st.text(54.0, 150.0, CAP_H, 9.5)
    for i, row in enumerate(TABLE_ROWS_H):
        yb = 166.0 + 14.0 * i
        st.runs(yb, [(x, 'F1', cell) for x, cell in zip(TABLE_COLS_X_H, row)], 10.0)
    st.text(54.0, 236.0, '4. Discussion', 11.5)
    st.text(54.0, 254.0, D1_H, 10.0)
    st.text(54.0, 267.0, D2_H, 10.0)
    st.text(54.0, 292.0, 'References', 11.5)
    for yb, t in zip((310.0, 322.4, 334.8), REF_H):
        st.text(54.0, yb, t, 9.0)
    return st


def build_hard():
    '''Two-page fictional article with scripts, hyphenation, ligature, equation, table and 3 references.'''
    f1, f2, tu, cid, desc = _shared_font_objs()
    c1 = _stream_obj('', _hard_stream_p1().data(), compress=True)
    c2 = _stream_obj('', _hard_stream_p2().data(), compress=True)
    res = '/Resources << /Font << /F1 7 0 R /F2 8 0 R >> >>'
    page1 = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    page2 = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 6 0 R >>').encode('ascii')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>',
            page1, c1, page2, c2, f1, f2, tu, cid, desc]
    return build_pdf(objs)


def truth_hard():
    '''Ground truth for the fictional hard-features fixture.'''
    headings = [{'number': n, 'title': t, 'level': 1}
                for n, t in (('1', 'Introduction'), ('2', 'Methods'), ('3', 'Results'),
                             ('4', 'Discussion'), (None, 'References'))]
    order = [BANNER_H, TITLE_H, AUTHORS_H, AFFIL_H, 'Abstract'] + ABSTRACT_H + [KEYWORDS_H, '1. Introduction',
             'The electrochemical response of layered oxides 2 has been studied 3.',
             'In this fixture the first-order trend is fully synthetic and carries no physical meaning.',
             '2. Methods', M1_H + ' ' + M2_H, EQ_H, M3_H + ' ' + M4_H, M5_H + ' ' + M6_H,
             C1_H, '3. Results', R1_H, CAP_H] + [' '.join(r) for r in TABLE_ROWS_H]
    order += ['4. Discussion', D1_H + ' ' + D2_H, 'References'] + REF_H
    refs = [{'label': '1.', 'year': '2023', 'authors': 'Rivera, A., and Chen, B.', 'title': 'Layered electrodes',
             'venue': 'J. Synth. Mat. 12, 1-9', 'doi': '10.1234/jsm.2023.001', 'url': None, 'arxiv': None},
            {'label': '2.', 'year': '2024', 'authors': 'Okafor, C.', 'title': 'Synthetic response curves',
             'venue': 'Imaginary Reviews 3, 45-52', 'doi': None, 'url': 'https://example.org/fict/okaf', 'arxiv': None},
            {'label': '3.', 'year': '2025', 'authors': 'Sample, D.', 'title': 'Text grids without real data',
             'venue': 'Fake Press, 7, 100-110', 'doi': None, 'url': None, 'arxiv': '2501.00003'}]
    return {'file': 'hard_features.pdf', 'pages': 2, 'title': TITLE_H,
            'authors': ['D. Sample', 'E. Example', 'F. Fictional'], 'affiliations': [AFFIL_H],
            'abstract_contains': 'fictional article collects text features',
            'keywords': ['scripts', 'hyphenation', 'references', 'fixture'],
            'front_matter': [rpp_io.norm_ws(BANNER_H)], 'headings': headings, 'header_texts': [],
            'equation': {'number': '2', 'text': 'P = α x + γ', 'symbols': ['α', 'γ']},
            'table': {'caption': CAP_H, 'rows': TABLE_ROWS_H, 'n_rows': 4, 'n_cols': 4, 'numeric_cols': [1, 2]},
            'sup_scripts': ['2', '3'], 'dehyphenated': 'electrochemical', 'ligature': 'first-order',
            'references': refs,
            'continuation_pair': [M5_H + ' ' + M6_H, C1_H],
            'reading_order_lines': order}


def _evaluate_hard(parsed, truth, naive_text):
    '''Evaluate the hard-features fixture: scripts, hyphenation, equation, table, references and page links.'''
    meta = parsed.get('metadata') or {}
    secs = parsed.get('sections') or []
    eqs = parsed.get('equations') or []
    tabs = parsed.get('tables') or []
    refs = parsed.get('references') or []
    blocks = parsed.get('blocks') or []
    hf = parsed.get('headers_footers') or []
    sec_rows = [{'number': s.get('number'), 'title': s.get('title'), 'level': s.get('level')} for s in secs]
    eq_ok = (len(eqs) == 1 and eqs[0].get('number') == truth['equation']['number']
             and eqs[0].get('text') == truth['equation']['text']
             and eqs[0].get('symbols') == truth['equation']['symbols'])
    ts = truth['table']
    tab_ok = (len(tabs) == 1 and tabs[0].get('rows') == ts['rows']
              and tabs[0].get('n_rows') == ts['n_rows'] and tabs[0].get('n_cols') == ts['n_cols']
              and tabs[0].get('numeric_cols') == ts['numeric_cols'] and tabs[0].get('caption') == ts['caption'])
    ref_keys = ('label', 'year', 'authors', 'title', 'venue', 'doi', 'url', 'arxiv')
    ref_rows = [{k: r.get(k) for k in ref_keys} for r in refs]
    sup = []
    for b in blocks:
        for s in b.get('scripts') or []:
            if s.get('kind') == 'sup':
                sup.append(s.get('text'))
    first, second = truth['continuation_pair']
    link_ok = False
    for b in blocks:
        nxt = b.get('continued_to')
        if nxt and first[-30:] in (b.get('text') or ''):
            other = next((x for x in blocks if x.get('id') == nxt), None)
            if other is not None and other.get('continued_from') == b.get('id') and (other.get('text') or '').startswith(second):
                link_ok = True
    links = [(b.get('id'), b.get('continued_to'), b.get('continued_from')) for b in blocks
             if b.get('continued_to') or b.get('continued_from')]
    text = parsed.get('full_text') or ''
    out = _order_metrics(parsed, truth, naive_text)
    out['skill'] = {'title_ok': meta.get('title') == truth['title'],
                    'authors_ok': meta.get('authors') == truth['authors'],
                    'affiliations_ok': meta.get('affiliations') == truth['affiliations'],
                    'abstract_ok': truth['abstract_contains'] in (meta.get('abstract') or ''),
                    'keywords_ok': meta.get('keywords') == truth['keywords'],
                    'front_matter_ok': (meta.get('front_matter') or []) == truth['front_matter'],
                    'title_basis': meta.get('title_basis'),
                    'sections_found': len(secs), 'sections_match_truth': sec_rows == truth['headings'],
                    'equations_found': len(eqs), 'equation_ok': eq_ok,
                    'tables_found': len(tabs), 'table_ok': tab_ok,
                    'references_found': len(refs), 'references_ok': ref_rows == truth['references'],
                    'reference_rows': ref_rows,
                    'sup_scripts': sup, 'sup_scripts_ok': sup == truth['sup_scripts'],
                    'dehyphenated_ok': truth['dehyphenated'] in text,
                    'ligature_ok': truth['ligature'] in text,
                    'cross_page_link_ok': link_ok, 'cross_page_links': links,
                    'headers_footers_removed': len(hf),
                    'page_number_blocks_left': sum(1 for b in blocks if b.get('role') == 'page_number'),
                    'garbled_chars': (parsed.get('diagnostics') or {}).get('garbled_chars'),
                    'status': parsed.get('status'),
                    'uncertainties': [u.get('kind') for u in parsed.get('uncertainties') or []]}
    out['naive_baseline'] = {'order_lcs': out['order_lcs_naive'], 'tokens': out['tokens_naive'],
                             'title': None, 'sections_found': 0, 'tables_found': 0, 'equations_found': 0,
                             'references_found': 0, 'headers_footers_removed': 0, 'header_footer_leaks': 1}
    return out


FORM_TITLE = 'Form XObject Fixture'
FORM_BODY = 'Form XObject body text recovered by the native reader.'
UCS2_TITLE = 'UCS2 Font Fixture'
UCS2_BODY = 'UCS2 font text without a ToUnicode map.'


def build_form_xobject():
    '''One-page PDF whose body text lives inside a compressed Form XObject invoked by Do.'''
    f1 = _shared_font_objs()[0]
    st = Stream()
    st.text(54.0, 72.0, FORM_TITLE, 18.0)
    c = _stream_obj('', st.data() + b'q 1 0 0 1 0 0 cm /Fm1 Do Q\n', compress=True)
    fst = Stream()
    fst.text(72.0, 100.0, FORM_BODY, 12.0)
    form = _stream_obj('/Type /XObject /Subtype /Form /BBox [0 0 612 792] '
                       '/Resources << /Font << /F1 5 0 R >> >>', fst.data(), compress=True)
    res = '/Resources << /Font << /F1 5 0 R >> /XObject << /Fm1 6 0 R >> >>'
    page = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            page, c, f1, form]
    return build_pdf(objs)


def _ucs2_hex(text):
    return '<' + ''.join('%04X' % ord(ch) for ch in text) + '>'


def build_ucs2_font():
    '''One-page PDF using a Type0 font with /Encoding /UniGB-UCS2-H and no ToUnicode map.'''
    st = Stream()
    st.ops.append('BT /F3 18.00 Tf 1 0 0 1 54.00 %.2f Tm %s Tj ET' % (PAGE_H - 72.0, _ucs2_hex(UCS2_TITLE)))
    st.ops.append('BT /F3 12.00 Tf 1 0 0 1 54.00 %.2f Tm %s Tj ET' % (PAGE_H - 100.0, _ucs2_hex(UCS2_BODY)))
    c = _stream_obj('', st.data(), compress=True)
    type0 = (b'<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H '
             b'/DescendantFonts [6 0 R] >>')
    cid = (b'<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light '
           b'/CIDSystemInfo << /Registry (Adobe) /Ordering (GB1) /Supplement 2 >> '
           b'/FontDescriptor 7 0 R /DW 1000 >>')
    desc = (b'<< /Type /FontDescriptor /FontName /STSong-Light /Flags 4 /FontBBox [0 -200 1000 800] '
            b'/ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 >>')
    res = '/Resources << /Font << /F3 5 0 R >> >>'
    page = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] ' + res + ' /Contents 4 0 R >>').encode('ascii')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            page, c, type0, cid, desc]
    return build_pdf(objs)


def _demo_fixtures(paths, cfg, out_dir):
    '''Run native extraction on the extended fixtures and collect compact diagnostics for the demo report.'''
    import rpp_backends
    import rpp_struct
    import rpp_verify
    out = {}
    specs = [('aligned', 'aligned_cols.pdf', truth_aligned_two_col, _evaluate_columns),
             ('three_col', 'three_col.pdf', truth_three_col, _evaluate_columns),
             ('hard', 'hard_features.pdf', truth_hard, _evaluate_hard)]
    for key, name, truth_fn, ev_fn in specs:
        p = paths[name]
        doc = rpp_backends.extract_document(p, backend='native', ocr='off')
        parsed = rpp_struct.build_document(doc, cfg)
        ver = rpp_verify.verify_parsed(parsed)
        ev = ev_fn(parsed, truth_fn(), naive_stream_text(p))
        ev['verification'] = ver['summary']
        ev['blocks'] = len(parsed.get('blocks') or [])
        out[key] = ev
        if key == 'hard':
            rpp_io.write_json(os.path.join(out_dir, 'hard_parsed.json'), parsed)
            rpp_io.write_text(os.path.join(out_dir, 'hard_reading.md'), rpp_struct.render_markdown(parsed))
    for key, name, body, title in (('form_xobject', 'form_xobject.pdf', FORM_BODY, FORM_TITLE),
                                   ('ucs2_font', 'ucs2_font.pdf', UCS2_BODY, UCS2_TITLE)):
        p = paths[name]
        doc = rpp_backends.extract_document(p, backend='native', ocr='off')
        parsed = rpp_struct.build_document(doc, cfg)
        ver = rpp_verify.verify_parsed(parsed)
        meta = parsed.get('metadata') or {}
        out[key] = {'status': parsed.get('status'), 'title': meta.get('title'),
                    'title_ok': meta.get('title') == title,
                    'body_recovered': body in (parsed.get('full_text') or ''),
                    'garbled_chars': (parsed.get('diagnostics') or {}).get('garbled_chars'),
                    'backend': doc.get('backend'), 'verification': ver['summary']}
    return out
