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
                    'handoff': ('handoff',), 'state_reason': ('state_reason',),
                    'answers': ('answers',), 'required_answers': ('answers',), 'question_answers': ('answers',),
                    'answer_list': ('answers',), 'qa_answers': ('answers',), 'questions': ('questions',),
                    'question_list': ('questions',), 'open_questions': ('open_questions',),
                    'year': ('metadata', 'year'), 'publication_year': ('metadata', 'year'),
                    'doi': ('metadata', 'doi'), 'venue': ('metadata', 'venue'), 'journal': ('metadata', 'venue'),
                    'arxiv': ('metadata', 'arxiv'),
                    'reading_markdown': ('reading_markdown',), 'markdown': ('reading_markdown',),
                    'markdown_report': ('reading_markdown',), 'reading_report': ('reading_markdown',),
                    'parsed_document': ('parsed_document',),
                    'input_id': ('case_id',), 'task_id': ('case_id',), 'source_id': ('case_id',),
                    'page_furniture': ('headers_footers',), 'running_headers': ('headers_footers',),
                    'running_footers': ('headers_footers',), 'language': ('metadata', 'language')}

HEURISTIC_RULES = [
    (('page_count', 'num_pages', 'pages_count'), 'page_count'),
    (('full_text', 'fulltext', 'plain_text', 'raw_text', 'text_content'), 'full_text'),
    (('headers_footers', 'header_footer', 'running_head', 'running_footer', 'page_furniture', 'furniture'), 'headers_footers'),
    (('input_id', 'task_id', 'source_id'), 'case_id'),
    (('footnote',), 'footnotes'),
    (('reference', 'bibliograph', 'citation'), 'references'),
    (('answer',), 'answers'),
    (('question',), 'questions'),
    (('open_question', 'unanswered'), 'open_questions'),
    (('word_count', 'num_words'), 'word_count'),
    (('char_count', 'character_count', 'text_length'), 'char_count'),
    (('doi', 'digital_object'), 'doi'),
    (('venue', 'journal', 'conference', 'proceedings'), 'venue'),
    (('publication_year', 'pub_year', 'year'), 'year'),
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
    (('reading_markdown', 'markdown', 'reading_report', 'markdown_report'), 'reading_markdown'),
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
        pdfs = []
        for root, subs, names in os.walk(d):
            rel = os.path.relpath(root, d)
            depth = 0 if rel == '.' else rel.count(os.sep) + 1
            if rel == '..' or depth > 2 or os.path.basename(root).startswith('.'):
                subs[:] = []
                continue
            subs[:] = sorted(x for x in subs if not x.startswith('.'))
            for nm in sorted(names):
                if nm.lower().endswith('.pdf') and not nm.startswith('.'):
                    fp = os.path.join(root, nm)
                    if os.path.isfile(fp):
                        pdfs.append(fp)
        pdfs.sort(key=lambda p: (os.path.relpath(p, d).count(os.sep), p.lower()))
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
    for key, kind in (('abstract_blocks', 'abstract'), ('author_blocks', 'authors'),
                      ('affiliation_blocks', 'affiliation'), ('keyword_blocks', 'keywords')):
        for bid in meta.get(key) or []:
            fb = by_id.get(bid)
            if fb:
                ev.append({'kind': kind, 'page': fb.get('page'), 'block_id': bid, 'bbox': fb.get('bbox'),
                           'text': rpp_io.norm_ws(str(fb.get('text') or ''))[:240]})
    for key, kind in (('doi_block', 'doi'), ('year_block', 'year'), ('venue_block', 'venue'),
                      ('arxiv_block', 'arxiv')):
        fb = by_id.get(meta.get(key))
        if fb:
            ev.append({'kind': kind, 'page': fb.get('page'), 'block_id': fb.get('id'), 'bbox': fb.get('bbox'),
                       'text': rpp_io.norm_ws(str(fb.get('text') or ''))[:240]})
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
    for b in parsed.get('blocks') or []:
        if b.get('role') == 'footnote':
            ev.append({'kind': 'footnote', 'page': b.get('page'), 'block_id': b.get('id'), 'bbox': b.get('bbox'),
                       'text': rpp_io.norm_ws(str(b.get('text') or ''))[:240]})
    for h in parsed.get('headers_footers') or []:
        if isinstance(h, dict):
            ev.append({'kind': 'header_footer', 'page': h.get('page'), 'role': h.get('role'),
                       'bbox': h.get('bbox'), 'text': rpp_io.norm_ws(str(h.get('text') or ''))[:160]})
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
    'open_question': 'locate evidence with the locate command, then attach an answer quoting a block verbatim, or mark it undetermined with a reason',
}


def _handoff(uncertainties, gaps=None, open_questions=None):
    out = []
    for u in uncertainties or []:
        k = u.get('kind')
        out.append({'page': u.get('page'), 'kind': k, 'detail': u.get('detail'),
                    'action': HANDOFF_ACTIONS.get(k, 'review this item manually')})
    for g in (gaps or []):
        out.append({'page': None, 'kind': 'contract_gap', 'detail': 'requested field has no computed value: ' + str(g),
                    'action': HANDOFF_ACTIONS['contract_gap']})
    for q in (open_questions or []):
        out.append({'page': None, 'kind': 'open_question', 'detail': 'question has no grounded answer yet: ' + str(q),
                    'action': HANDOFF_ACTIONS['open_question']})
    return out


def _state_reason(status, uncertainties, gaps, open_questions=None):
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
    if open_questions:
        parts.append('open questions: ' + ', '.join(str(q) for q in open_questions[:8]))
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
            if target in ('doi', 'year', 'venue', 'arxiv'):
                return meta.get(target), 'metadata.' + target
            if target == 'word_count':
                return len((result.get('full_text') or '').split()), 'len(full_text.split())'
            if target == 'char_count':
                return len(result.get('full_text') or ''), 'len(full_text)'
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
    questions = discover_questions(case) if case is not None else []
    answers = build_answers(questions, parsed) if questions else []
    open_ids = open_question_ids(questions, answers)
    change_log.append({'step': 'qa', 'detail': 'questions=%s answered=%s open=%s' % (len(questions), sum(1 for a in answers if a.get('status') == 'answered'), len(open_ids))})
    for n in (notes or []):
        change_log.append({'step': 'note', 'detail': str(n)})
    limits = []
    for u in parsed.get('uncertainties') or []:
        limits.append('[%s] %s' % (u.get('kind'), u.get('detail')))
    reading_markdown = rpp_struct.render_markdown(parsed)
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
              'questions': questions, 'answers': answers, 'open_questions': open_ids,
              'uncertainty': parsed.get('uncertainties') or [], 'limits': limits,
              'metadata': meta, 'diagnostics': diag, 'verification': verification,
              'change_log': change_log, 'parsed_document': parsed, 'reading_markdown': reading_markdown}
    keys = contract_keys(case)
    for k in (extra_contract_keys or []):
        if k not in keys:
            keys.append(k)
    gaps = []
    resolution = {}
    for k in keys:
        if k in result and result[k] is not None:
            if _is_answers_key(k) and isinstance(result[k], list) and not result[k]:
                gaps.append(k)
                resolution[k] = None
            else:
                resolution[k] = k
            continue
        val, src = _resolve_contract_value(k, meta, result)
        result[k] = val
        if val is None or (_is_answers_key(k) and isinstance(val, list) and not val):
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
    if open_ids and status == 'success':
        status = 'partial'
        result['status'] = status
        change_log.append({'step': 'qa', 'detail': 'status downgraded to partial: open questions=%s' % open_ids})
    unc = parsed.get('uncertainties') or []
    result['state_reason'] = _state_reason(status, unc, gaps, open_ids)
    result['handoff'] = _handoff(unc, gaps, open_ids)
    rv = rpp_verify.verify_result(result, contract_keys=keys, case=case)
    result['result_verification'] = rv
    return result


OWNED_FIELDS = ('schema', 'tool', 'parsed_document', 'verification', 'result_verification', 'source')


def attach(result, patch, case=None, require=None, force=False):
    '''Merge agent-supplied task-specific fields into an existing result and re-check the contract.'''
    if not isinstance(result, dict) or result.get('schema') != rpp_io.SCHEMA_RESULT:
        raise rpp_io.RppError('attach expects a result.json object (schema rpp.result.v1)')
    if not isinstance(patch, dict):
        raise rpp_io.RppError('patch must be a JSON object mapping field -> value')
    updated = []
    parsed = result.get('parsed_document') if isinstance(result.get('parsed_document'), dict) else {}
    if 'answers' in patch:
        if not result.get('questions') and case is not None:
            qs = discover_questions(case)
            if qs:
                result['questions'] = qs
                if not result.get('answers'):
                    result['answers'] = build_answers(qs, parsed)
                updated.append('questions')
        result['answers'] = merge_answers(result, patch['answers'], parsed)
        updated.append('answers')
    for k, v in patch.items():
        if k in ('answers', 'questions'):
            if k == 'questions' and 'answers' not in patch:
                if k in OWNED_FIELDS:
                    raise rpp_io.RppError('field is owned by the pipeline and cannot be attached: ' + str(k))
                if k in result and result[k] not in (None, [], '', {}) and result[k] != v and not force:
                    raise rpp_io.RppError('refusing to overwrite existing field %s without --force' % k)
                result['questions'] = v
                updated.append('questions')
            continue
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
    if isinstance(result.get('answers'), list):
        for k in keys:
            if k != 'answers' and _is_answers_key(k) and result.get(k) is not result['answers']:
                was = k in result
                result[k] = result['answers']
                if was and k not in updated:
                    updated.append(k)
    gaps = [k for k in keys if result.get(k) is None or (_is_answers_key(k) and isinstance(result.get(k), list) and not result.get(k))]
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
    qs_now = result.get('questions') if isinstance(result.get('questions'), list) else []
    ans_now = result.get('answers') if isinstance(result.get('answers'), list) else []
    open_ids = open_question_ids(qs_now, ans_now)
    if 'answers' in result or 'questions' in result or 'open_questions' in result:
        result['open_questions'] = open_ids
    if gaps and result.get('status') == 'success':
        result['status'] = 'partial'
    if open_ids and result.get('status') == 'success':
        result['status'] = 'partial'
    if result.get('status') == 'partial' and not unc and not gaps and not open_ids and ver.get('ok') is True:
        result['status'] = 'success'
    res_map = result.get('contract_resolution')
    if isinstance(res_map, dict):
        for k in updated:
            res_map[k] = 'attached'
    log = list(result.get('change_log') or [])
    for k in updated:
        if k == 'answers':
            log.append({'step': 'attach', 'detail': 'merged answers=%s open=%s' % (len(ans_now), len(open_ids))})
        else:
            log.append({'step': 'attach', 'detail': 'attached field %s from patch' % k})
    result['change_log'] = log
    result['state_reason'] = _state_reason(result.get('status'), unc, gaps, open_ids)
    result['handoff'] = _handoff(unc, gaps, open_ids)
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
        'doi': meta.get('doi'), 'year': meta.get('year'), 'venue': meta.get('venue'), 'arxiv': meta.get('arxiv'),
        'counts': {
            'pages': len(page_list),
            'sections': len(parsed.get('sections') or []), 'tables': len(parsed.get('tables') or []),
            'figures': len(parsed.get('figures') or []), 'equations': len(parsed.get('equations') or []),
            'captions': len(parsed.get('captions') or []), 'references': len(parsed.get('references') or []),
            'blocks': len(blocks), 'headers_footers': len(parsed.get('headers_footers') or []),
            'footnotes': len(parsed.get('footnotes') or []), 'uncertainty': len(unc or []),
            'questions': len(data.get('questions') or []), 'answers': len(data.get('answers') or []),
            'open_questions': len(data.get('open_questions') or []) if isinstance(data.get('open_questions'), list) else 0},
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
        'questions': [{'id': q.get('id'), 'question': q.get('question'), 'required': bool(q.get('required'))}
                      for q in (data.get('questions') or []) if isinstance(q, dict)][:60],
        'answers': [_ans_brief(a) for a in (data.get('answers') or []) if isinstance(a, dict)][:60],
        'open_questions': data.get('open_questions') or [],
        'uncertainty': unc or [],
        'contract_gaps': data.get('contract_gaps') or [],
        'verification': ver.get('summary') if isinstance(ver, dict) else None,
        'result_verification': rver.get('summary') if isinstance(rver, dict) else None,
        'handoff': data.get('handoff') or [],
    }
    return out


QUESTION_KEYS = ('questions', 'question_list', 'question_items', 'qa', 'qa_list', 'queries', 'asks',
                'reading_questions', 'answer_questions', 'question_set', 'research_questions')
REQUIRED_ANSWER_KEYS = ('required_answers', 'required_answer_ids', 'must_answer')
ANSWER_TEXT_KEYS = ('question', 'ask', 'text', 'prompt', 'query', 'title', 'content', 'description', 'q')
ANSWER_ID_KEYS = ('id', 'qid', 'question_id', 'key', 'name', 'label', 'code')
ANSWER_VALUE_KEYS = ('answer', 'value', 'response', 'reply', 'text', 'content', 'result')
ANSWER_CLASS_ALIASES = {'direct': 'direct', 'quote': 'direct', 'verbatim': 'direct', 'exact': 'direct',
                        'inferred': 'inferred', 'indirect': 'inferred', 'derived': 'inferred',
                        'undetermined': 'undetermined', 'unknown': 'undetermined', 'insufficient': 'undetermined',
                        'unanswerable': 'undetermined', 'none': 'undetermined'}


def _nk(k):
    return _norm_name(k)


def _is_answers_key(k):
    nk = _nk(k)
    return nk in ('answers', 'required_answers', 'question_answers', 'answer_list', 'qa_answers', 'answer_map')


def _quote(text, n=240):
    t = rpp_io.norm_ws(text or '')
    if len(t) <= n:
        return t
    return t[:n].rstrip()


def _block_evidence(parsed, bid, n=240):
    by_id = {b.get('id'): b for b in (parsed.get('blocks') or [])}
    b = by_id.get(bid)
    if not b:
        return None
    return {'page': b.get('page'), 'block_id': b.get('id'), 'bbox': b.get('bbox'), 'quote': _quote(b.get('text'), n)}


def locate_quote(parsed, quote, page=None, block_id=None):
    '''Find a verbatim quote in parsed blocks; returns a grounded evidence dict or None.'''
    nq = rpp_io.norm_ws(quote or '')
    if not nq:
        return None
    blocks = parsed.get('blocks') or []
    if block_id:
        by_id = {b.get('id'): b for b in blocks}
        b = by_id.get(block_id)
        if not b:
            return None
        if page is not None and b.get('page') != page:
            return None
        if nq not in rpp_io.norm_ws(b.get('text') or ''):
            return None
        return {'page': b.get('page'), 'block_id': b.get('id'), 'bbox': b.get('bbox'), 'quote': nq}
    best = None
    best_len = None
    for b in blocks:
        if page is not None and b.get('page') != page:
            continue
        bt = rpp_io.norm_ws(b.get('text') or '')
        if nq in bt and (best is None or len(bt) < best_len):
            best, best_len = b, len(bt)
    if best is not None:
        return {'page': best.get('page'), 'block_id': best.get('id'), 'bbox': best.get('bbox'), 'quote': nq}
    full = rpp_io.norm_ws(parsed.get('full_text') or '')
    if nq in full:
        return {'page': page, 'block_id': None, 'locator': 'full_text', 'quote': nq}
    return None


def locate_blocks(parsed, query, page=None, exact=None, top=5):
    '''Rank parsed blocks for a keyword query or an exact phrase; each match carries a verbatim quote.'''
    blocks = [b for b in (parsed.get('blocks') or []) if (b.get('text') or '').strip()]
    if page is not None:
        blocks = [b for b in blocks if b.get('page') == page]
    sec_by = {s.get('id'): s for s in (parsed.get('sections') or [])}
    matches = []
    if exact:
        nq = rpp_io.norm_ws(exact)
        if not nq:
            return []
        for b in blocks:
            bt = rpp_io.norm_ws(b.get('text') or '')
            idx = bt.find(nq)
            if idx < 0:
                continue
            matches.append({'block_id': b.get('id'), 'page': b.get('page'), 'role': b.get('role'),
                            'section_id': b.get('section_id'), 'bbox': b.get('bbox'), 'score': 1.0,
                            'quote': bt[idx:idx + len(nq)]})
        return matches[:max(1, int(top))]
    q = rpp_io.norm_ws(query or '').lower()
    terms = [t for t in re.findall(r'[a-z0-9]+', q) if len(t) >= 2]
    cjk = ''.join(ch for ch in q if rpp_io.is_cjk(ch))
    if len(cjk) >= 2:
        terms.extend(cjk[i:i + 2] for i in range(len(cjk) - 1))
    if not terms:
        terms = [t for t in re.split(r'\W+', q) if t]
    terms = sorted(set(terms))
    if not terms:
        return []
    for b in blocks:
        orig = rpp_io.norm_ws(b.get('text') or '')
        bt = orig.lower()
        phrase_hit = q in bt
        hit = [t for t in terms if t in bt]
        if not hit and not phrase_hit:
            continue
        cov = len(hit) / float(max(1, len(terms)))
        score = 3.0 * cov
        if phrase_hit:
            score += 4.0 + (1.0 if len(bt) <= 2.5 * max(1, len(q)) else 0.0)
        if hit and len(hit) == len(terms):
            score += 1.5
        for t in hit:
            score += 0.35 * min(3, bt.count(t))
        if len(bt) <= 300:
            score += 0.3
        pos = bt.find(q) if phrase_hit else -1
        if pos < 0:
            pos = min(bt.find(t) for t in hit if bt.find(t) >= 0)
        a = max(0, pos - 60)
        z = min(len(orig), pos + 200)
        if a > 0:
            sp = orig.find(' ', a, pos)
            if sp != -1:
                a = sp + 1
        if z < len(orig):
            sp = orig.rfind(' ', z - 30, min(len(orig), z + 1))
            if sp > pos:
                z = sp
        quote = orig[a:z].strip()
        sec = sec_by.get(b.get('section_id')) or {}
        matches.append({'block_id': b.get('id'), 'page': b.get('page'), 'role': b.get('role'),
                        'section_id': b.get('section_id'), 'section_title': sec.get('title'),
                        'bbox': b.get('bbox'), 'score': rpp_io.r4(score), 'matched_terms': hit,
                        'quote': quote, 'block_chars': len(orig)})
    matches.sort(key=lambda m: (-m['score'], m.get('page') or 0, m.get('block_id') or ''))
    return matches[:max(1, int(top))]


def extract_questions(case):
    '''Collect reading questions from the case JSON (strings, dicts, id->text maps; nested structures allowed).'''
    qs = []
    if not isinstance(case, dict):
        return qs
    seen = set()

    def add(qid, qtext, required, source):
        qid = str(qid).strip() if isinstance(qid, (str, int)) and not isinstance(qid, bool) and str(qid).strip() else ''
        if not qid:
            qid = 'Q%d' % (len(qs) + 1)
        if qid in seen:
            k = 2
            while '%s-%d' % (qid, k) in seen:
                k += 1
            qid = '%s-%d' % (qid, k)
        seen.add(qid)
        txt = rpp_io.norm_ws(str(qtext)) if qtext is not None else None
        qs.append({'id': qid, 'question': txt or None, 'required': bool(required), 'source': source})

    def take(v, source):
        if isinstance(v, dict):
            for k, t in v.items():
                if isinstance(t, str) and len(t.strip()) >= 3:
                    req = True
                elif isinstance(t, dict):
                    t = t.get('question') or t.get('text') or t.get('ask')
                    req = True
                    if not isinstance(t, str) or len(t.strip()) < 3:
                        continue
                else:
                    continue
                add(k, t, req, source)
        elif isinstance(v, str):
            for line in re.split(r'[\n]+', v):
                line = line.strip(' -*\t')
                if len(line) >= 8:
                    add(None, line, True, source)
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, str) and item.strip():
                    add(None, item, True, source)
                elif isinstance(item, dict):
                    qid = None
                    for kk in ANSWER_ID_KEYS:
                        if isinstance(item.get(kk), (str, int)) and not isinstance(item.get(kk), bool) and str(item.get(kk)).strip():
                            qid = item[kk]
                            break
                    qtext = None
                    for kk in ANSWER_TEXT_KEYS:
                        if isinstance(item.get(kk), str) and item.get(kk).strip():
                            qtext = item[kk]
                            break
                    if qtext is None and qid is None:
                        continue
                    req = item.get('required')
                    add(qid, qtext, True if req is None else bool(req), source)

    def walk(node, depth):
        if depth > 4:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                nk = _nk(k)
                if nk in QUESTION_KEYS:
                    take(v, 'case.' + nk)
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(node, list):
            for v in node:
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)

    walk(case, 0)
    return qs[:60]


def required_answer_ids(case):
    ids = []
    if not isinstance(case, dict):
        return ids

    def push(v):
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            s = str(v).strip()
            if s not in ids:
                ids.append(s)
        elif isinstance(v, list):
            for x in v:
                push(x)

    def walk(node, depth):
        if depth > 4:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                nk = _nk(k)
                if nk in REQUIRED_ANSWER_KEYS:
                    push(v)
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(node, list):
            for v in node:
                if isinstance(v, (dict, list)):
                    walk(v, depth + 1)

    walk(case, 0)
    return ids


def discover_questions(case):
    '''Merge case questions with required_answers ids; returns [{id, question, required, source}].'''
    qs = extract_questions(case)
    req = required_answer_ids(case)
    by_id = {q['id']: q for q in qs}
    by_low = {q['id'].lower(): q for q in qs}
    for rid in req:
        if _is_answers_key(rid) or _nk(rid) in ('answers', 'questions', 'open_questions', 'answer', 'question'):
            continue
        if rid in by_id or rid.lower() in by_low:
            continue
        qtext = None
        for q in qs:
            if q.get('question') and q['id'].lower() == rid.lower():
                qtext = q['question']
                break
        q = {'id': rid, 'question': qtext, 'required': True, 'source': 'required_answers'}
        qs.append(q)
        by_id[rid] = q
    if req:
        low = {r.lower() for r in req}
        for q in qs:
            q['required'] = q['id'].lower() in low
    return qs[:60]


def _obj_evidence(parsed, obj, kind, cap_key=None):
    bid = obj.get(cap_key) if cap_key else None
    if bid:
        e = _block_evidence(parsed, bid)
        if e:
            return e
    if obj.get('block_id'):
        e = _block_evidence(parsed, obj.get('block_id'))
        if e:
            return e
    return {'page': obj.get('page'), 'locator': '%s[%s]' % (kind, obj.get('id')), 'block_id': None, 'quote': None}


def _auto_answer_objects(qtext, parsed):
    '''Rules for structural objects (pages, sections, tables, figures, equations, references).'''
    q = rpp_io.norm_ws(qtext or '').lower()
    if not q:
        return None
    blocks = parsed.get('blocks') or []

    def res(name, text, evidence, value=None):
        text = rpp_io.norm_ws(str(text)) if text is not None else ''
        if not text:
            return None
        return {'answer': text, 'value': value if value is not None else text, 'evidence': evidence or [],
                'evidence_class': 'direct', 'method': 'rule:' + name, 'reason': None}

    def block_ev(ids, n=8, ln=160):
        out = []
        for bid in (ids or [])[:n]:
            e = _block_evidence(parsed, bid, ln)
            if e:
                out.append(e)
        return out

    if re.search(r'(how many|number of|count|total).{0,25}\bpages?\b|\bpage count\b|总页数|页数|多少页|几页', q):
        n = len((parsed.get('diagnostics') or {}).get('page_sizes') or [])
        if n > 0:
            first = next((b for b in blocks if b.get('page') == 1), None)
            if first:
                ev = [{'page': 1, 'block_id': first.get('id'), 'bbox': first.get('bbox'),
                       'quote': _quote(first.get('text'), 120), 'locator': 'pages 1..%d' % n}]
            else:
                ev = [{'page': 1, 'locator': 'pages 1..%d' % n}]
            return res('page_count', str(n), ev, value=n)
    if re.search(r'\b(sections?|headings?|outline)\b|章节|小节|目录', q) and not re.search(r'\b(tables?|figures?|equations?|references?)\b|表|图|公式|参考文献', q):
        secs = [s for s in (parsed.get('sections') or []) if s.get('title')]
        if secs:
            def sfmt(s):
                return ('%s %s' % (s.get('number') or '', s.get('title') or '')).strip()
            listing = '; '.join(sfmt(s) for s in secs[:40])
            ev = block_ev([s.get('heading_block') for s in secs], 12)
            if re.search(r'(how many|number of|count|total|数量|几个|多少)', q):
                return res('section_count', '%d: %s' % (len(secs), listing), ev, value=len(secs))
            if re.search(r'\b(list|outline|structure|what are|which are|give|show)\b|列出|大纲|结构', q):
                return res('section_list', listing, ev, value=[sfmt(s) for s in secs[:40]])
    if re.search(r'\btables?\b|表格', q) and not re.search(r'\btable of contents\b', q):
        tabs = parsed.get('tables') or []
        if tabs:
            def tfmt(t):
                cap = rpp_io.norm_ws(t.get('caption') or '')
                return '%s (page %s, %sx%s%s)' % (t.get('id'), t.get('page'), t.get('n_rows'), t.get('n_cols'), (': ' + _quote(cap, 120)) if cap else '')
            ev = [_obj_evidence(parsed, t, 'table', 'caption_block') for t in tabs[:12]]
            if re.search(r'(how many|number of|count|total|数量|几个|多少)', q):
                return res('table_count', '%d: %s' % (len(tabs), '; '.join(tfmt(t) for t in tabs[:20])), ev, value=len(tabs))
            if re.search(r'\b(list|enumerate|what are|which are|give|show|name)\b|列出|哪些|所有', q):
                return res('table_list', '; '.join(tfmt(t) for t in tabs[:20]), ev, value=[t.get('id') for t in tabs[:20]])
    if re.search(r'\bfigures?\b|\bfigs?\b|插图', q):
        figs = parsed.get('figures') or []
        if figs:
            def ffmt(f):
                cap = rpp_io.norm_ws(f.get('caption') or '')
                return '%s (page %s, %s%s)' % (f.get('label') or f.get('id'), f.get('page'), f.get('source'), (': ' + _quote(cap, 120)) if cap else '')
            ev = [_obj_evidence(parsed, f, 'figure', 'caption_block') for f in figs[:12]]
            if re.search(r'(how many|number of|count|total|数量|几个|多少)', q):
                return res('figure_count', '%d: %s' % (len(figs), '; '.join(ffmt(f) for f in figs[:20])), ev, value=len(figs))
            if re.search(r'\b(list|enumerate|what are|which are|give|show|name)\b|列出|哪些|所有', q):
                return res('figure_list', '; '.join(ffmt(f) for f in figs[:20]), ev, value=[f.get('label') or f.get('id') for f in figs[:20]])
    if re.search(r'\bequations?\b|\bformulas?\b|公式|方程', q):
        eqs = parsed.get('equations') or []
        if eqs:
            def efmt(e):
                return '%s%s: %s' % (e.get('id'), (' (%s)' % e.get('number')) if e.get('number') else '', _quote(e.get('text'), 120))
            ev = [_obj_evidence(parsed, e, 'equation') for e in eqs[:12]]
            if re.search(r'(how many|number of|count|total|数量|几个|多少)', q):
                return res('equation_count', '%d: %s' % (len(eqs), '; '.join(efmt(e) for e in eqs[:20])), ev, value=len(eqs))
            if re.search(r'\b(list|enumerate|what are|which are|give|show)\b|列出|哪些|所有', q):
                return res('equation_list', '; '.join(efmt(e) for e in eqs[:20]), ev, value=[e.get('id') for e in eqs[:20]])
    if re.search(r'\b(references?|citations?|bibliograph\w*)\b|参考文献', q):
        refs = parsed.get('references') or []
        if refs:
            def rlab(r):
                return r.get('label') or ('%s.' % r.get('index'))
            def rfmt(r):
                return '%s %s' % (rlab(r), _quote(r.get('text'), 140))
            ev = []
            for r in refs[:4]:
                e = _block_evidence(parsed, r.get('block_id'), 140)
                if e and e not in ev:
                    ev.append(e)
            if not ev:
                ev = [_obj_evidence(parsed, refs[0], 'references')]
            if re.search(r'(how many|number of|count|total|数量|几篇|多少篇|几条|多少个)', q):
                return res('reference_count', '%d: %s' % (len(refs), '; '.join(rfmt(r) for r in refs[:20])), ev, value=len(refs))
            if re.search(r'\b(list|enumerate|what are|which are|give|show)\b|列出|哪些|所有', q):
                return res('reference_list', '; '.join(rfmt(r) for r in refs[:30]), ev, value=[rlab(r) for r in refs[:30]])
    return None


def auto_answer(qtext, parsed):
    '''Deterministic answers for common factoid questions; None when no safe rule applies.'''
    q = rpp_io.norm_ws(qtext or '').lower()
    if not q:
        return None
    obj = _auto_answer_objects(qtext, parsed)
    if obj is not None:
        return obj
    meta = parsed.get('metadata') or {}

    def res(name, text, evidence, value=None, cls='direct', reason=None):
        text = rpp_io.norm_ws(str(text)) if text is not None else ''
        if not text:
            return None
        return {'answer': text, 'value': value if value is not None else text, 'evidence': evidence or [],
                'evidence_class': cls, 'method': 'rule:' + name, 'reason': reason}

    def block_ev(ids, n=8, ln=160):
        out = []
        for bid in (ids or [])[:n]:
            e = _block_evidence(parsed, bid, ln)
            if e:
                out.append(e)
        return out

    def meta_ev(key, ln=160):
        bid = meta.get(key)
        if bid:
            e = _block_evidence(parsed, bid, ln)
            if e:
                return [e]
        return []

    authors = meta.get('authors') or []
    if re.search(r'\bcorresponding author\b|通讯作者', q):
        return None
    if re.search(r'\bfirst author\b|\blead author\b|第一作者', q):
        if authors:
            return res('first_author', authors[0], block_ev(meta.get('author_blocks'), 3))
    if re.search(r'(how many|number of)\s+authors|作者(数量|人数|几位)|几位作者', q):
        if authors:
            return res('author_count', '%d: %s' % (len(authors), '; '.join(authors[:20])), block_ev(meta.get('author_blocks'), 4), value=len(authors))
    if re.search(r'\baffiliations?\b|\binstitutions?\b|\baddress(es)?\b|作者单位|所属单位|机构', q):
        aff = meta.get('affiliations') or []
        if aff:
            return res('affiliations', '; '.join(aff[:10]), block_ev(meta.get('affiliation_blocks'), 4))
    if re.search(r'\bauthors?\b|作者|谁写|谁著', q) and not re.search(r'\b(conclude|conclusion|argue|claim|find|found|report|show|say|state|suggest|propose|discuss|mean|study|studied|do|did|does)\b|认为|指出|结论|发现|观点', q):
        if authors:
            return res('authors', '; '.join(authors[:20]), block_ev(meta.get('author_blocks'), 4), value=authors[:20])
    if re.search(r'\babstract\b|摘要', q) and not re.search(r'\b(keywords?|index terms)\b|关键词', q):
        ab = meta.get('abstract')
        if ab:
            return res('abstract', ab[:1500], block_ev(meta.get('abstract_blocks'), 4), value=ab[:1500])
    if re.search(r'\bkey\s?words?\b|\bindex terms\b|关键词', q):
        kw = meta.get('keywords') or []
        if kw:
            if re.search(r'(how many|number of|count|数量|几个|多少)', q):
                return res('keyword_count', '%d: %s' % (len(kw), '; '.join(kw[:30])), block_ev(meta.get('keyword_blocks'), 4), value=len(kw))
            return res('keywords', '; '.join(kw[:30]), block_ev(meta.get('keyword_blocks'), 4), value=kw[:30])
    if re.search(r'(publication|publish\w*|issued?|appearing)\s+(year|date)|\byear\b|年份|哪一年|发表年|出版年', q) and not re.search(r'(how many|number of)\s+years|years? of', q):
        if meta.get('year') is not None:
            ev = meta_ev('year_block', 120) or [{'page': 1, 'locator': 'metadata.year'}]
            cls = 'inferred' if (meta.get('year_basis') or '') == 'arXiv identifier' else 'direct'
            return res('year', str(meta.get('year')), ev, value=meta.get('year'), cls=cls, reason='year parsed from: %s' % (meta.get('year_basis') or 'front matter pattern'))
    if re.search(r'\bdoi\b|digital object identifier', q):
        if meta.get('doi'):
            return res('doi', meta['doi'], meta_ev('doi_block') or [{'page': 1, 'locator': 'metadata.doi'}], value=meta['doi'])
    if re.search(r'\barxiv\b', q):
        if meta.get('arxiv'):
            return res('arxiv', meta['arxiv'], meta_ev('arxiv_block') or [{'page': 1, 'locator': 'metadata.arxiv'}], value=meta['arxiv'])
    if re.search(r'\bvenue\b|\bjournal\b|\bconference\b|\bproceedings\b|期刊|会议|发表在哪|发表在', q):
        if meta.get('venue'):
            return res('venue', meta['venue'], meta_ev('venue_block') or [{'page': 1, 'locator': 'metadata.venue'}], value=meta['venue'])
    if re.search(r'\btitles?\b|标题|题目|篇名|叫什么', q) and not re.search(r'\b(table|figure|section|column|running|page|journal|venue|conference)\b|表|图|章节|期刊', q):
        if meta.get('title'):
            ev = block_ev([meta.get('title_block')], 1)
            if ev:
                return res('title', meta['title'], ev, value=meta['title'])
    return None


def build_answers(questions, parsed):
    answers = []
    for q in (questions or []):
        qid = q.get('id')
        aa = auto_answer(q.get('question') or '', parsed) if q.get('question') else None
        if aa:
            answers.append({'id': qid, 'question': q.get('question'), 'status': 'answered', 'answer': aa['answer'],
                            'value': aa.get('value'), 'evidence_class': aa.get('evidence_class') or 'direct',
                            'evidence': aa.get('evidence') or [], 'method': aa.get('method'), 'reason': aa.get('reason')})
        else:
            answers.append({'id': qid, 'question': q.get('question'), 'status': 'open', 'answer': None, 'value': None,
                            'evidence_class': None, 'evidence': [], 'method': None,
                            'reason': 'no automatic rule matched; locate evidence and attach an answer or mark undetermined'})
    return answers


def _norm_evidence_item(parsed, raw, page=None):
    if isinstance(raw, str):
        raw = {'quote': raw}
    if not isinstance(raw, dict):
        return None
    bid = raw.get('block_id')
    if isinstance(bid, int) and not isinstance(bid, bool):
        bid = str(bid)
    p = raw.get('page', page)
    if isinstance(p, bool) or not isinstance(p, int):
        p = None
    quote = raw.get('quote')
    if quote is None:
        for k in ('text', 'snippet', 'excerpt'):
            if raw.get(k) is not None:
                quote = raw.get(k)
                break
    loc = raw.get('locator')
    if bid and (quote is None or not str(quote).strip()):
        e = _block_evidence(parsed, bid)
        if e:
            if p is not None:
                if e.get('page') == p:
                    e['page'] = p
                else:
                    return {'page': p, 'block_id': bid, 'quote': e['quote']}
            if loc:
                e['locator'] = loc
            return e
    if quote is not None and str(quote).strip():
        found = locate_quote(parsed, str(quote), page=p, block_id=bid) if bid else locate_quote(parsed, str(quote), page=p)
        if found is None and bid:
            found = locate_quote(parsed, str(quote), page=p)
        if found is not None:
            if loc:
                found['locator'] = loc
            return found
        item = {'page': p, 'block_id': bid, 'quote': rpp_io.norm_ws(str(quote))}
        if loc:
            item['locator'] = loc
        return item
    item = {'page': p, 'block_id': bid}
    if loc:
        item['locator'] = loc
    return item


def _norm_answer_entry(raw, qid, qtext, parsed, method='attached'):
    if isinstance(raw, (str, int, float)) and not isinstance(raw, bool):
        raw = {'answer': str(raw)}
    if not isinstance(raw, dict):
        return None
    ans = None
    ans_found = False
    for k in ANSWER_VALUE_KEYS:
        if k in raw and raw[k] is not None and not isinstance(raw[k], (dict, bool)):
            v = raw[k]
            ans = '; '.join(str(x) for x in v) if isinstance(v, list) else v
            ans_found = True
            break
    cls_raw = raw.get('evidence_class', raw.get('class'))
    cls = None
    if cls_raw is not None:
        key = str(cls_raw).strip().lower()
        cls = ANSWER_CLASS_ALIASES.get(key) or ANSWER_CLASS_ALIASES.get(key.split(':')[0].strip())
        if cls is None and key in ('direct', 'inferred', 'undetermined'):
            cls = key
    status = raw.get('status')
    status = str(status).strip().lower() if status is not None else None
    has_txt = ans_found and ans is not None and str(ans).strip() != ''
    if status in ('undetermined', 'unanswerable', 'not_determined', 'cannot_determine') or cls == 'undetermined':
        status, cls, ans, has_txt = 'undetermined', 'undetermined', None, False
    elif has_txt:
        status = 'answered'
        if cls is None:
            cls = 'direct' if raw.get('evidence') else 'inferred'
    else:
        status = 'open'
    ev_raw = raw.get('evidence')
    ev = []
    if ev_raw is not None:
        if isinstance(ev_raw, (str, dict)):
            ev_raw = [ev_raw]
        if isinstance(ev_raw, list):
            for it in ev_raw[:12]:
                ne = _norm_evidence_item(parsed, it, page=raw.get('page'))
                if ne:
                    ev.append(ne)
    value = raw.get('value', ans) if has_txt else None
    if has_txt and value is None:
        value = ans
    reason = raw.get('reason')
    if reason is not None:
        reason = str(reason).strip() or None
    return {'id': qid, 'question': qtext, 'status': status, 'answer': (str(ans) if has_txt else None),
            'value': value, 'evidence_class': cls, 'evidence': ev, 'method': method, 'reason': reason}


def _answer_id_hints(raw):
    if not isinstance(raw, dict):
        return None, None
    aid = None
    for k in ('id', 'qid', 'question_id', 'key', 'name', 'code'):
        v = raw.get(k)
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            aid = str(v).strip()
            break
    if aid is None:
        v = raw.get('label')
        if isinstance(v, str) and re.match(r'^[A-Za-z]{0,3}[0-9]{1,3}$', v.strip()):
            aid = v.strip()
    qt = None
    for k in ('question', 'ask', 'prompt', 'query'):
        v = raw.get(k)
        if isinstance(v, str) and v.strip():
            qt = rpp_io.norm_ws(v)
            break
    return aid, qt


def merge_answers(result, incoming, parsed=None):
    '''Normalise an answers patch (list, id->answer map or scalar) and merge it into result['answers'] by question id.'''
    if parsed is None:
        parsed = result.get('parsed_document') if isinstance(result.get('parsed_document'), dict) else {}
    questions = result.get('questions') if isinstance(result.get('questions'), list) else []
    q_list = [q for q in questions if isinstance(q, dict) and q.get('id')]
    q_by_id = {q['id']: q for q in q_list}
    q_by_text = {}
    for q in q_list:
        if q.get('question'):
            q_by_text[rpp_io.norm_ws(q['question']).lower()] = q['id']
    existing = result.get('answers') if isinstance(result.get('answers'), list) else []
    by_id = {}
    order = []
    for a in existing:
        if isinstance(a, dict) and a.get('id') and a['id'] not in by_id:
            by_id[a['id']] = a
            order.append(a['id'])
    items = None
    if isinstance(incoming, dict):
        items = []
        for k, v in incoming.items():
            if isinstance(v, dict):
                vv = dict(v)
                vv.setdefault('id', k)
                items.append(vv)
            else:
                items.append({'id': k, 'answer': v})
    elif isinstance(incoming, list):
        items = incoming
    elif isinstance(incoming, (str, int, float)) and not isinstance(incoming, bool):
        items = [{'answer': incoming}]
    if items is None:
        raise rpp_io.RppError('answers patch must be a list, an object or a scalar answer')
    for raw in items:
        aid, qtext_hint = _answer_id_hints(raw)
        raw_lower = rpp_io.norm_ws(qtext_hint).lower() if qtext_hint else None
        if aid is None and raw_lower and raw_lower in q_by_text:
            aid = q_by_text[raw_lower]
        if aid is None and len(q_list) == 1 and not (isinstance(raw, dict) and any(k in raw for k in ('id', 'qid', 'question_id', 'key', 'label'))):
            aid = q_list[0]['id']
        if aid is None:
            n = len(order) + 1
            while ('A%d' % n) in by_id:
                n += 1
            aid = 'A%d' % n
        q = q_by_id.get(aid) or {}
        qt = q.get('question') if q.get('question') is not None else qtext_hint
        entry = _norm_answer_entry(raw, aid, qt, parsed, method='attached')
        if entry is None:
            raise rpp_io.RppError('answer entry for %s is not an object or scalar' % aid)
        by_id[aid] = entry
        if aid not in order:
            order.append(aid)
    return [by_id[i] for i in order]


def open_question_ids(questions, answers):
    ans_by = {a.get('id'): a for a in (answers or []) if isinstance(a, dict) and a.get('id')}
    q_ids = []
    out = []
    for q in (questions or []):
        if not isinstance(q, dict) or not q.get('id'):
            continue
        qid = q['id']
        q_ids.append(qid)
        a = ans_by.get(qid)
        if a is None or a.get('status') == 'open':
            out.append(qid)
        elif a.get('status') != 'undetermined' and a.get('answer') in (None, '') and a.get('value') in (None, ''):
            out.append(qid)
    for a in (answers or []):
        if isinstance(a, dict) and a.get('status') == 'open' and a.get('id') and a['id'] not in q_ids:
            out.append(a['id'])
    return out


def _ans_brief(a):
    txt = a.get('answer')
    if txt is None and a.get('value') is not None:
        txt = a.get('value')
    return {'id': a.get('id'), 'status': a.get('status'),
            'answer': (rpp_io.truncate(str(txt), 160) if txt is not None else None),
            'evidence_class': a.get('evidence_class'),
            'evidence': [{'page': e.get('page'), 'block_id': e.get('block_id')} for e in (a.get('evidence') or []) if isinstance(e, dict)][:4]}
