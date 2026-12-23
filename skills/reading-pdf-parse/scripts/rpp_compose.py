'''Compose the final result.json deliverable from a parsed document and optional case metadata.'''
import glob
import os
import re
import rpp_io
import rpp_verify
import rpp_struct

CONTRACT_ALIASES = {'title': ('metadata', 'title'), 'authors': ('metadata', 'authors'),
                    'affiliations': ('metadata', 'affiliations'), 'abstract': ('metadata', 'abstract'),
                    'keywords': ('metadata', 'keywords'), 'sections': ('sections',), 'tables': ('tables',),
                    'figures': ('figures',), 'equations': ('equations',), 'captions': ('captions',),
                    'references': ('references',), 'blocks': ('blocks',), 'full_text': ('full_text',),
                    'text': ('full_text',), 'metadata': ('metadata',), 'document': ('metadata',),
                    'uncertainty': ('uncertainties',), 'uncertainties': ('uncertainties',),
                    'evidence': ('evidence',), 'status': ('status',), 'diagnostics': ('diagnostics',),
                    'reading_order': ('blocks',), 'pages': ('pages',), 'verification': ('verification',),
                    'case_id': ('case_id',), 'source': ('source',), 'limits': ('limits',),
                    'headers_footers': ('headers_footers',), 'footnotes': ('footnotes',),
                    'handoff': ('handoff',), 'state_reason': ('state_reason',)}

HEURISTIC_RULES = [
    (('page_count', 'num_pages', 'pages_count'), 'page_count'),
    (('full_text', 'fulltext', 'plain_text', 'raw_text', 'text_content'), 'full_text'),
    (('headers_footers', 'header_footer', 'running_head'), 'headers_footers'),
    (('footnote',), 'footnotes'),
    (('reference', 'bibliograph', 'citation'), 'references'),
    (('section', 'heading', 'outline', 'structure'), 'sections'),
    (('table',), 'tables'),
    (('figure', 'fig'), 'figures'),
    (('equation', 'formula'), 'equations'),
    (('caption',), 'captions'),
    (('keyword',), 'keywords'),
    (('abstract', 'summary'), 'abstract'),
    (('affiliation', 'institution'), 'affiliations'),
    (('author',), 'authors'),
    (('title',), 'title'),
    (('evidence', 'provenance', 'locator', 'anchor', 'grounding', 'source_location'), 'evidence'),
    (('uncertain', 'limitation', 'caveat', 'unknown'), 'uncertainty'),
    (('verif',), 'verification'),
    (('diagnos', 'metric', 'statistic'), 'diagnostics'),
    (('metadata', 'front_matter', 'frontmatter'), 'metadata'),
    (('reading_order', 'layout', 'block'), 'blocks'),
    (('page',), 'pages'),
    (('handoff', 'manual', 'followup'), 'handoff'),
    (('change_log', 'changelog', 'audit_log'), 'change_log'),
    (('source', 'input'), 'source'),
    (('status', 'state', 'outcome'), 'status'),
]

CONTRACT_CONTAINER = ('output_contract', 'output_contracts', 'contract', 'required_output',
                      'required_outputs', 'output_fields', 'required_fields', 'result_fields',
                      'deliverable_fields', 'must_include')


def _norm_name(k):
    return re.sub(r'[^a-z0-9]+', '_', str(k).strip().lower()).strip('_')


CONTRACT_ALIASES_NORM = {_norm_name(k): v for k, v in CONTRACT_ALIASES.items()}


def _keys_from_contract_value(v):
    keys = []
    if isinstance(v, str):
        for part in re.split(r'[,\n;]+', v):
            part = part.strip().strip('-*` ')
            if part and len(part) <= 60 and re.fullmatch(r'[A-Za-z][A-Za-z0-9_ -]*', part):
                keys.append(part)
    elif isinstance(v, list):
        for item in v:
            if isinstance(item, str):
                keys.extend(_keys_from_contract_value(item))
            elif isinstance(item, dict):
                picked = False
                for kk in ('name', 'field', 'key', 'id', 'title'):
                    if isinstance(item.get(kk), str):
                        keys.append(item[kk])
                        picked = True
                        break
                if not picked and item and all(isinstance(x, str) for x in item.keys()):
                    keys.extend(item.keys())
    elif isinstance(v, dict):
        sub = [v[k] for k in ('fields', 'required', 'keys', 'required_fields', 'columns', 'items') if k in v]
        if sub:
            for s in sub:
                keys.extend(_keys_from_contract_value(s))
        else:
            keys.extend(str(k) for k in v.keys())
    out = []
    for k in keys:
        k = str(k).strip()
        if k and k not in out:
            out.append(k)
    return out


def contract_keys(case):
    keys = []
    seen = set()
    def walk(node, depth):
        if depth > 4:
            return
        if isinstance(node, dict):
            if id(node) in seen:
                return
            seen.add(id(node))
            for k, v in node.items():
                nk = _norm_name(k)
                if nk in CONTRACT_CONTAINER:
                    for x in _keys_from_contract_value(v):
                        if x not in keys:
                            keys.append(x)
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(node, list):
            if id(node) in seen:
                return
            seen.add(id(node))
            for v in node:
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
    walk(case, 0)
    return keys


def pick_case_id(case, explicit=None):
    if explicit:
        return str(explicit)
    if not isinstance(case, dict):
        return None
    for k in ('case_id', 'caseId', 'id', 'uid', 'task_id'):
        v = case.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v)
    for k in ('case', 'meta', 'input', 'task', 'context', 'instance'):
        v = case.get(k)
        if isinstance(v, dict):
            r = pick_case_id(v)
            if r:
                return r
    return None


PDF_KEYS = ('pdf', 'pdf_path', 'pdf_file', 'paper', 'paper_pdf', 'article', 'document_pdf',
            'input_pdf', 'file', 'path', 'document', 'input', 'source')


def _pdf_strings(node, out, depth=0):
    if depth > 6:
        return
    if isinstance(node, str):
        s = node.strip()
        if s.lower().endswith('.pdf') and s not in out:
            out.append(s)
    elif isinstance(node, dict):
        for k in PDF_KEYS:
            if k in node:
                _pdf_strings(node[k], out, depth + 1)
        for k, v in node.items():
            if k not in PDF_KEYS:
                _pdf_strings(v, out, depth + 1)
    elif isinstance(node, list):
        for v in node[:50]:
            _pdf_strings(v, out, depth + 1)


def discover_pdf(case, case_path=None, extra_dirs=None):
    '''Locate the input PDF from the case JSON (nested fields first) or the case directory.'''
    notes = []
    cands = []
    _pdf_strings(case if isinstance(case, dict) else {}, cands)
    base = os.path.dirname(os.path.abspath(case_path)) if case_path else None
    def resolve(c):
        if os.path.isabs(c):
            return c
        return os.path.join(base, c) if base else c
    ordered = [resolve(c) for c in cands]
    for c in ordered:
        if os.path.isfile(c):
            if c != ordered[0]:
                notes.append('pdf discovered from a nested case field')
            return c, notes
    dirs = []
    if base and os.path.isdir(base):
        dirs.append(base)
    for d in (extra_dirs or []):
        if d and os.path.isdir(d) and d not in dirs:
            dirs.append(d)
    for d in dirs:
        pdfs = sorted(p for p in glob.glob(os.path.join(d, '*.pdf')) if os.path.isfile(p))
        if len(pdfs) == 1:
            notes.append('pdf discovered as the only PDF in the case directory')
            return pdfs[0], notes
        if len(pdfs) > 1:
            pref = [p for p in pdfs if re.search(r'(paper|article|main|input|document|reading)', os.path.basename(p), re.I)]
            pick = (pref or pdfs)[0]
            notes.append('pdf discovered among %d PDFs in the case directory: %s' % (len(pdfs), os.path.basename(pick)))
            return pick, notes
    if ordered:
        return None, notes + ['PDF path from case not found: %s' % os.path.basename(ordered[0])]
    return None, notes


def _pages(parsed):
    diag = parsed.get('diagnostics') or {}
    sizes = diag.get('page_sizes') or []
    blocks = parsed.get('blocks') or []
    pages = []
    for i, sz in enumerate(sizes, 1):
        pb = [b for b in blocks if b.get('page') == i]
        pages.append({'page': i, 'width': sz[0], 'height': sz[1], 'blocks': len(pb),
                      'chars': sum(len(b.get('text') or '') for b in pb),
                      'roles': sorted({str(b.get('role')) for b in pb}),
                      'block_ids': [b.get('id') for b in pb]})
    return pages


def _evidence(parsed):
    ev = []
    by_id = {b.get('id'): b for b in parsed.get('blocks') or []}
    meta = parsed.get('metadata') or {}
    tb = by_id.get(meta.get('title_block'))
    if meta.get('title') and tb:
        ev.append({'kind': 'title', 'page': tb.get('page'), 'block_id': tb.get('id'),
                   'bbox': tb.get('bbox'), 'text': meta['title']})
    for s in parsed.get('sections') or []:
        hb = by_id.get(s.get('heading_block')) or {}
        ev.append({'kind': 'section', 'id': s.get('id'), 'page': s.get('page'),
                   'block_id': s.get('heading_block'), 'bbox': hb.get('bbox'),
                   'text': ('%s %s' % (s.get('number') or '', s.get('title') or '')).strip(),
                   'level': s.get('level'), 'blocks': len(s.get('blocks') or [])})
    for t in parsed.get('tables') or []:
        ev.append({'kind': 'table', 'id': t.get('id'), 'page': t.get('page'), 'block_id': t.get('block_id'),
                   'bbox': t.get('bbox'), 'caption_block': t.get('caption_block'),
                   'text': '%dx%d grid via %s' % (t.get('n_rows', 0), t.get('n_cols', 0), t.get('method'))})
    for e in parsed.get('equations') or []:
        ev.append({'kind': 'equation', 'id': e.get('id'), 'page': e.get('page'), 'block_id': e.get('block_id'),
                   'bbox': e.get('bbox'), 'text': e.get('text'), 'number': e.get('number')})
    for f in parsed.get('figures') or []:
        ev.append({'kind': 'figure', 'id': f.get('id'), 'page': f.get('page'), 'block_id': f.get('caption_block'),
                   'bbox': f.get('bbox'), 'text': f.get('caption'), 'source': f.get('source')})
    for c in parsed.get('captions') or []:
        ev.append({'kind': 'caption', 'id': c.get('id'), 'page': c.get('page'), 'block_id': c.get('block_id'),
                   'bbox': c.get('bbox'), 'text': c.get('text')})
    refs = parsed.get('references') or []
    if refs:
        ev.append({'kind': 'references', 'page': refs[0].get('page'), 'block_id': refs[0].get('block_id'),
                   'bbox': refs[0].get('bbox'),
                   'text': '%d reference entries; pages %s' % (len(refs), sorted({r.get('page') for r in refs}))})
    return ev


HANDOFF_ACTIONS = {
    'no_text_layer': 'check whether the page is a scan; run with OCR (tesseract) available or inspect the page image manually',
    'ocr_text': 'compare OCR text against the page image for recognition errors',
    'garbled_font': 'font/CMap decoding failed for some glyphs; open the affected page to verify the characters',
    'sparse_text_layer': 'page has very little extracted text plus images; inspect the page image for missed content',
    'title_missing': 'no page-1 block passed the title threshold; read the title from the page-1 header manually',
    'title_basis': 'title was inferred without font sizes; confirm it from page 1',
    'truncated': 'extraction stopped at the max_pages limit; rerun with a larger limit to cover the remaining pages',
    'no_pages': 'the PDF declares no pages; verify file integrity',
    'backend_warning': 'review the backend warning recorded in diagnostics/warnings',
    'extract_failed': 'extraction failed; verify the file exists, is a readable PDF and is not password protected, then retry with another backend',
    'contract_gap': 'requested contract field has no computed value; fill it from evidence with the attach command or report it as unavailable',
}


def _handoff(uncertainties, gaps=None):
    out = []
    for u in uncertainties or []:
        k = u.get('kind')
        out.append({'page': u.get('page'), 'kind': k, 'detail': u.get('detail'),
                    'action': HANDOFF_ACTIONS.get(k, 'review this item manually')})
    for g in (gaps or []):
        out.append({'page': None, 'kind': 'contract_gap', 'detail': 'requested field has no computed value: ' + str(g),
                    'action': HANDOFF_ACTIONS['contract_gap']})
    return out


def _state_reason(status, uncertainties, gaps):
    if status == 'success':
        return 'text extracted, structured and verified with no uncertainty'
    if status == 'failed':
        kinds = sorted({str(u.get('kind')) for u in (uncertainties or [])})
        return 'no structured text could be produced: ' + (', '.join(kinds) if kinds else 'no extractable content')
    parts = []
    if uncertainties:
        parts.append('uncertainties: ' + ', '.join('%s(page %s)' % (u.get('kind'), u.get('page')) for u in uncertainties[:6]))
    if gaps:
        parts.append('unfilled contract fields: ' + ', '.join(str(g) for g in gaps))
    return ('partial extraction: ' + '; '.join(parts)) if parts else 'partial extraction'


def _resolve_contract_value(k, meta, result):
    nk = _norm_name(k)
    al = CONTRACT_ALIASES.get(k) or CONTRACT_ALIASES_NORM.get(nk)
    if al:
        if al[0] == 'metadata':
            key = al[1] if len(al) > 1 else nk
            return meta.get(key), 'metadata.' + key
        if al[0] == 'uncertainties':
            return result.get('uncertainty'), 'uncertainty'
        return result.get(al[0]), al[0]
    for needles, target in HEURISTIC_RULES:
        if any(nd in nk for nd in needles):
            if target == 'page_count':
                return len(result.get('pages') or []), 'len(pages)'
            if target == 'metadata':
                return meta, 'metadata'
            if target == 'uncertainty':
                return result.get('uncertainty'), 'uncertainty'
            return result.get(target), target
    return None, None


def finalize(parsed, case=None, case_id=None, extra_contract_keys=None, notes=None):
    '''Build the contract-complete result dict (does not write files).'''
    if not isinstance(parsed, dict):
        parsed = {'schema': rpp_io.SCHEMA_PARSE, 'status': 'failed', 'blocks': [], 'metadata': {},
                  'uncertainties': [{'kind': 'no_parsed_document', 'page': None,
                                     'detail': 'parsing did not produce a parsed document'}],
                  'diagnostics': {}, 'full_text': ''}
    meta = parsed.get('metadata') or {}
    diag = parsed.get('diagnostics') or {}
    status = parsed.get('status') or 'failed'
    verification = rpp_verify.verify_parsed(parsed)
    evidence = _evidence(parsed)
    pages = _pages(parsed)
    cid = pick_case_id(case, case_id)
    if cid is None:
        cid = parsed.get('file') or 'unknown'
    attempts = diag.get('backend_attempts') or []
    change_log = [{'step': 'extract', 'detail': 'backend=%s attempts=%s chars=%s' % (diag.get('backend'), len(attempts), diag.get('extracted_chars'))},
                  {'step': 'layout', 'detail': 'pages=%s blocks=%s headers_footers=%s footnotes=%s' % (diag.get('pages'), diag.get('blocks'), diag.get('headers_footers'), diag.get('footnotes'))},
                  {'step': 'structure', 'detail': 'sections=%s tables=%s figures=%s equations=%s references=%s' % (diag.get('sections'), diag.get('tables'), diag.get('figures'), diag.get('equations'), diag.get('references'))},
                  {'step': 'verify', 'detail': 'ok=%s passed=%s/%s' % (verification['ok'], verification['summary']['passed'], verification['summary']['total'])}]
    for n in (notes or []):
        change_log.append({'step': 'note', 'detail': str(n)})
    limits = []
    for u in parsed.get('uncertainties') or []:
        limits.append('[%s] %s' % (u.get('kind'), u.get('detail')))
    result = {'schema': rpp_io.SCHEMA_RESULT, 'tool': rpp_io.TOOL, 'case_id': cid, 'status': status,
              'source': {'file': parsed.get('file'), 'sha256': parsed.get('sha256'), 'bytes': parsed.get('bytes'),
                         'backend': diag.get('backend'), 'pages': len(pages)},
              'title': meta.get('title'), 'authors': meta.get('authors') or [],
              'affiliations': meta.get('affiliations') or [], 'abstract': meta.get('abstract'),
              'keywords': meta.get('keywords') or [], 'sections': parsed.get('sections') or [],
              'tables': parsed.get('tables') or [], 'figures': parsed.get('figures') or [],
              'equations': parsed.get('equations') or [], 'captions': parsed.get('captions') or [],
              'references': parsed.get('references') or [], 'blocks': parsed.get('blocks') or [],
              'full_text': parsed.get('full_text') or '', 'pages': pages, 'evidence': evidence,
              'headers_footers': parsed.get('headers_footers') or [],
              'footnotes': parsed.get('footnotes') or [],
              'reading_order_basis': parsed.get('reading_order_basis') or [],
              'uncertainty': parsed.get('uncertainties') or [], 'limits': limits,
              'metadata': meta, 'diagnostics': diag, 'verification': verification,
              'change_log': change_log, 'parsed_document': parsed}
    keys = contract_keys(case)
    for k in (extra_contract_keys or []):
        if k not in keys:
            keys.append(k)
    gaps = []
    resolution = {}
    for k in keys:
        if k in result and result[k] is not None:
            resolution[k] = k
            continue
        val, src = _resolve_contract_value(k, meta, result)
        result[k] = val
        if val is None:
            gaps.append(k)
            resolution[k] = None
        else:
            resolution[k] = src or 'unresolved'
            if src and src != k:
                change_log.append({'step': 'contract', 'detail': 'field %s filled from %s' % (k, src)})
    if keys:
        result['contract_resolution'] = resolution
    if gaps:
        result['contract_gaps'] = gaps
        limits.append('[contract_gap] requested fields without a computed value: %s' % ', '.join(gaps))
        if status == 'success':
            status = 'partial'
            result['status'] = status
            change_log.append({'step': 'contract', 'detail': 'status downgraded to partial: gaps=%s' % gaps})
    unc = parsed.get('uncertainties') or []
    result['state_reason'] = _state_reason(status, unc, gaps)
    result['handoff'] = _handoff(unc, gaps)
    rv = rpp_verify.verify_result(result, contract_keys=keys, case=case)
    result['result_verification'] = rv
    result['reading_markdown'] = rpp_struct.render_markdown(parsed)
    return result


OWNED_FIELDS = ('schema', 'tool', 'parsed_document', 'verification', 'result_verification', 'source')


def attach(result, patch, case=None, require=None, force=False):
    '''Merge agent-supplied task-specific fields into an existing result and re-check the contract.'''
    if not isinstance(result, dict) or result.get('schema') != rpp_io.SCHEMA_RESULT:
        raise rpp_io.RppError('attach expects a result.json object (schema rpp.result.v1)')
    if not isinstance(patch, dict):
        raise rpp_io.RppError('patch must be a JSON object mapping field -> value')
    updated = []
    for k, v in patch.items():
        if k in OWNED_FIELDS:
            raise rpp_io.RppError('field is owned by the pipeline and cannot be attached: ' + str(k))
        if k in result and result[k] not in (None, [], '', {}) and result[k] != v and not force:
            raise rpp_io.RppError('refusing to overwrite existing field %s without --force' % k)
        result[k] = v
        updated.append(k)
    keys = contract_keys(case)
    for k in list(require or []) + list(result.get('contract_gaps') or []):
        if k not in keys:
            keys.append(k)
    for k in keys:
        if k not in result:
            result[k] = None
    gaps = [k for k in keys if result.get(k) is None]
    if gaps:
        result['contract_gaps'] = gaps
    else:
        result.pop('contract_gaps', None)
    lim = [x for x in (result.get('limits') or []) if not str(x).startswith('[contract_gap]')]
    if gaps:
        lim.append('[contract_gap] requested fields without a computed value: %s' % ', '.join(gaps))
    result['limits'] = lim
    unc = result.get('uncertainty') or []
    ver = result.get('verification') or {}
    if gaps and result.get('status') == 'success':
        result['status'] = 'partial'
    if result.get('status') == 'partial' and not unc and not gaps and ver.get('ok') is True:
        result['status'] = 'success'
    res_map = result.get('contract_resolution')
    if isinstance(res_map, dict):
        for k in updated:
            res_map[k] = 'attached'
    log = list(result.get('change_log') or [])
    for k in updated:
        log.append({'step': 'attach', 'detail': 'attached field %s from patch' % k})
    result['change_log'] = log
    result['state_reason'] = _state_reason(result.get('status'), unc, gaps)
    result['handoff'] = _handoff(unc, gaps)
    rv = rpp_verify.verify_result(result, contract_keys=keys, case=case)
    result['result_verification'] = rv
    return result


def overview(data):
    '''Compact, token-efficient summary of a result.json or parsed.json for an agent.'''
    if not isinstance(data, dict):
        raise rpp_io.RppError('overview expects a JSON object (result.json or parsed.json)')
    parsed = data.get('parsed_document') if isinstance(data.get('parsed_document'), dict) else data
    meta = parsed.get('metadata') or data.get('metadata') or {}
    blocks = parsed.get('blocks') or data.get('blocks') or []
    roles = {}
    for b in blocks:
        roles[b.get('role')] = roles.get(b.get('role'), 0) + 1
    ver = data.get('verification') or parsed.get('verification') or {}
    rver = data.get('result_verification') or {}
    unc = data['uncertainty'] if 'uncertainty' in data else (parsed.get('uncertainties') or [])
    page_list = data.get('pages') if isinstance(data.get('pages'), list) else []
    if not page_list:
        page_list = (parsed.get('diagnostics') or {}).get('page_sizes') or []
    out = {
        'schema': data.get('schema'), 'case_id': data.get('case_id'),
        'status': data.get('status') or parsed.get('status'), 'state_reason': data.get('state_reason'),
        'source': data.get('source') or {'file': parsed.get('file'), 'backend': (parsed.get('diagnostics') or {}).get('backend')},
        'title': meta.get('title'), 'authors': meta.get('authors') or [],
        'affiliations': meta.get('affiliations') or [],
        'abstract_chars': len(meta.get('abstract') or ''), 'keywords': meta.get('keywords') or [],
        'counts': {
            'pages': len(page_list),
            'sections': len(parsed.get('sections') or []), 'tables': len(parsed.get('tables') or []),
            'figures': len(parsed.get('figures') or []), 'equations': len(parsed.get('equations') or []),
            'captions': len(parsed.get('captions') or []), 'references': len(parsed.get('references') or []),
            'blocks': len(blocks), 'headers_footers': len(parsed.get('headers_footers') or []),
            'footnotes': len(parsed.get('footnotes') or []), 'uncertainty': len(unc or [])},
        'block_roles': dict(sorted(roles.items())),
        'sections': [{'id': s.get('id'), 'number': s.get('number'), 'title': s.get('title'),
                      'level': s.get('level'), 'page': s.get('page')} for s in parsed.get('sections') or []],
        'tables': [{'id': t.get('id'), 'page': t.get('page'), 'caption': (t.get('caption') or '')[:120],
                    'n_rows': t.get('n_rows'), 'n_cols': t.get('n_cols'),
                    'numeric_cols': t.get('numeric_cols') or []} for t in parsed.get('tables') or []],
        'figures': [{'id': f.get('id'), 'page': f.get('page'), 'label': f.get('label'),
                     'source': f.get('source')} for f in parsed.get('figures') or []],
        'equations': [{'id': e.get('id'), 'page': e.get('page'), 'number': e.get('number'),
                       'text': e.get('text')} for e in parsed.get('equations') or []],
        'references': [{'index': r.get('index'), 'label': r.get('label'), 'year': r.get('year'),
                        'doi': r.get('doi'), 'title': r.get('title')}
                       for r in (parsed.get('references') or [])[:80]],
        'uncertainty': unc or [],
        'contract_gaps': data.get('contract_gaps') or [],
        'verification': ver.get('summary') if isinstance(ver, dict) else None,
        'result_verification': rver.get('summary') if isinstance(rver, dict) else None,
        'handoff': data.get('handoff') or [],
    }
    return out
