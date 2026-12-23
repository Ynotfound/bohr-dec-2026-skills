'''Compose the final result.json deliverable from a parsed document and optional case metadata.'''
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
                    'reading_order': ('blocks',), 'pages': ('pages',), 'verification': ('verification',)}


def pick_case_id(case, explicit=None):
    if explicit:
        return str(explicit)
    if not isinstance(case, dict):
        return None
    for k in ('case_id', 'id', 'caseId', 'uid'):
        v = case.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v)
    for k in ('case', 'meta', 'input'):
        v = case.get(k)
        if isinstance(v, dict):
            for kk in ('case_id', 'id', 'caseId'):
                vv = v.get(kk)
                if isinstance(vv, (str, int)) and str(vv).strip():
                    return str(vv)
    return None


def contract_keys(case):
    keys = []
    if isinstance(case, dict):
        oc = case.get('output_contract')
        if isinstance(oc, dict):
            for k in ('fields', 'required', 'keys', 'required_fields'):
                v = oc.get(k)
                if isinstance(v, list):
                    keys.extend(str(x) for x in v)
            if not keys:
                keys.extend(str(k) for k in oc.keys())
        elif isinstance(oc, list):
            keys.extend(str(x) for x in oc)
        for k in ('required_fields', 'result_fields'):
            v = case.get(k)
            if isinstance(v, list):
                keys.extend(str(x) for x in v)
    out = []
    for k in keys:
        if k not in out:
            out.append(k)
    return out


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
              'uncertainty': parsed.get('uncertainties') or [], 'limits': limits,
              'metadata': meta, 'diagnostics': diag, 'verification': verification,
              'change_log': change_log, 'parsed_document': parsed}
    keys = contract_keys(case)
    for k in (extra_contract_keys or []):
        if k not in keys:
            keys.append(k)
    gaps = []
    for k in keys:
        if k in result:
            continue
        al = CONTRACT_ALIASES.get(k)
        if al and al[0] == 'metadata':
            val = meta.get(al[1] if len(al) > 1 else k)
        elif al and al[0] == 'uncertainties':
            val = result.get('uncertainty')
        elif al and al[0] in result:
            val = result.get(al[0])
        else:
            val = None
        result[k] = val
        if val is None:
            gaps.append(k)
    if gaps:
        result['contract_gaps'] = gaps
        limits.append('[contract_gap] requested fields without a computed value: %s' % ', '.join(gaps))
        if status == 'success':
            result['status'] = 'partial'
            change_log.append({'step': 'contract', 'detail': 'status downgraded to partial: gaps=%s' % gaps})
    rv = rpp_verify.verify_result(result, contract_keys=keys, case=case)
    result['result_verification'] = rv
    result['reading_markdown'] = rpp_struct.render_markdown(parsed)
    return result
