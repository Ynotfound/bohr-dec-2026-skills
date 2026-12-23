'''Verification for reading-pdf-parse: structural self-checks of parsed documents and final results.'''
import math
import re
import rpp_io

ALLOWED_ROLES = {'title', 'authors', 'affiliation', 'abstract', 'keywords', 'heading', 'body', 'caption',
                 'equation', 'reference', 'table', 'footnote', 'front', 'empty'}


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def _check(name, passed, detail):
    return {'name': name, 'passed': bool(passed), 'detail': detail}


def _summary(checks):
    passed = sum(1 for c in checks if c['passed'])
    return {'total': len(checks), 'passed': passed, 'failed': len(checks) - passed}


def verify_parsed(parsed):
    '''Check internal consistency of a parsed document (rpp.parsed.v1).'''
    if not isinstance(parsed, dict):
        checks = [_check('schema', False, 'parsed document is not an object')]
        return {'ok': False, 'scope': 'parsed', 'checks': checks, 'summary': _summary(checks)}
    checks = []
    checks.append(_check('schema', parsed.get('schema') == rpp_io.SCHEMA_PARSE, 'schema=%r' % (parsed.get('schema'),)))
    blocks = parsed.get('blocks') or []
    meta = parsed.get('metadata') or {}
    diag = parsed.get('diagnostics') or {}
    page_sizes = diag.get('page_sizes') or []
    npages = len(page_sizes)
    ids = [b.get('id') for b in blocks]
    dup = sorted({str(i) for i in ids if ids.count(i) > 1})
    checks.append(_check('unique_block_ids', not dup and all(isinstance(i, str) and i for i in ids),
                         'blocks=%d duplicates=%s' % (len(blocks), dup[:5])))
    orders = [b.get('order') for b in blocks]
    ok_order = orders == list(range(1, len(blocks) + 1))
    bad_roles = sorted({str(b.get('role')) for b in blocks if b.get('role') not in ALLOWED_ROLES})
    checks.append(_check('reading_order', ok_order and not bad_roles,
                         'orders=1..%d contiguous=%s bad_roles=%s' % (len(blocks), ok_order, bad_roles)))
    pages = [b.get('page') for b in blocks]
    if not blocks:
        ok_pages = True
    else:
        ok_pages = npages > 0 and all(isinstance(p, int) and 1 <= p <= npages for p in pages)
    checks.append(_check('page_references', ok_pages,
                         'pages=%d block_pages=%s' % (npages, sorted({str(p) for p in pages}))))
    bad_bbox = []
    for b in blocks:
        bb = b.get('bbox')
        if bb is None:
            continue
        if not (isinstance(bb, list) and len(bb) == 4 and all(_num(v) for v in bb)):
            bad_bbox.append('%s:not_box' % b.get('id'))
            continue
        x0, y0, x1, y1 = [float(v) for v in bb]
        if x0 > x1 + 0.01 or y0 > y1 + 0.01:
            bad_bbox.append('%s:inverted' % b.get('id'))
            continue
        p = b.get('page')
        if isinstance(p, int) and 1 <= p <= npages:
            W, H = page_sizes[p - 1]
            if x0 < -2 or y0 < -2 or x1 > W + 2 or y1 > H + 2:
                bad_bbox.append('%s:outside_page' % b.get('id'))
    checks.append(_check('bbox_geometry', not bad_bbox, 'bad=%s' % bad_bbox[:8]))
    ext = int(diag.get('extracted_chars') or 0)
    excl = int(diag.get('excluded_table_chars') or 0)
    bchars = sum(len(b.get('text') or '') for b in blocks)
    if ext <= 0:
        cov_ok, cov_ratio = True, None
    else:
        cov_ratio = bchars / float(max(1, ext - excl))
        cov_ok = 0.75 <= cov_ratio <= 1.5
    checks.append(_check('char_coverage', cov_ok, 'block_chars=%d extracted=%d excluded_table=%d ratio=%s'
                         % (bchars, ext, excl, rpp_io.r4(cov_ratio) if cov_ratio is not None else 'n/a')))
    sections = parsed.get('sections') or []
    block_by_id = {b.get('id'): b for b in blocks}
    sec_ids = [s.get('id') for s in sections]
    sec_by = {s.get('id'): s for s in sections}
    bad_sec = []
    if len(set(sec_ids)) != len(sec_ids):
        bad_sec.append('duplicate_section_ids')
    for s in sections:
        hb = block_by_id.get(s.get('heading_block'))
        if hb is None or hb.get('role') != 'heading':
            bad_sec.append('%s:heading_block' % s.get('id'))
        par = s.get('parent')
        if par is not None:
            ps = sec_by.get(par)
            if ps is None or ps.get('level', 0) >= s.get('level', 0):
                bad_sec.append('%s:parent_level' % s.get('id'))
        for bid in s.get('blocks') or []:
            if bid not in block_by_id:
                bad_sec.append('%s:block_missing' % s.get('id'))
                break
        for cid in s.get('children') or []:
            if cid not in sec_by:
                bad_sec.append('%s:child_missing' % s.get('id'))
                break
    checks.append(_check('sections', not bad_sec, 'sections=%d bad=%s' % (len(sections), bad_sec[:8])))
    refs = parsed.get('references') or []
    ref_secs = [s for s in sections if s.get('kind') == 'references']
    labels = [str(r.get('label')) for r in refs if r.get('label') not in (None, '')]
    idxs = [r.get('index') for r in refs if r.get('index') is not None]
    dup_labels = sorted({x for x in labels if labels.count(x) > 1})
    dup_index = len(set(idxs)) != len(idxs)
    ref_ok = (not dup_labels) and (not dup_index)
    detail = 'entries=%d labeled=%d dup_labels=%s dup_index=%s' % (len(refs), len(labels), dup_labels[:5], dup_index)
    if ref_secs:
        empty_secs = [s.get('id') for s in ref_secs if not s.get('blocks')]
        if empty_secs or not refs:
            ref_ok = False
        detail += ' reference_sections=%d empty=%s' % (len(ref_secs), empty_secs)
    checks.append(_check('references', ref_ok, detail))
    tables = parsed.get('tables') or []
    tids = [t.get('id') for t in tables]
    bad_tab = []
    if len(set(tids)) != len(tids):
        bad_tab.append('duplicate_table_ids')
    for t in tables:
        rows = t.get('rows') or []
        if not rows:
            bad_tab.append('%s:no_rows' % t.get('id'))
            continue
        if t.get('n_rows') != len(rows):
            bad_tab.append('%s:n_rows' % t.get('id'))
        w = max(len(r) for r in rows)
        if t.get('n_cols') != w or any(len(r) != w for r in rows):
            bad_tab.append('%s:n_cols' % t.get('id'))
        if t.get('block_id') and t['block_id'] not in block_by_id:
            bad_tab.append('%s:block_missing' % t.get('id'))
        cb = t.get('caption_block')
        if cb is not None and cb not in block_by_id:
            bad_tab.append('%s:caption_missing' % t.get('id'))
    checks.append(_check('tables', not bad_tab, 'tables=%d bad=%s' % (len(tables), bad_tab[:8])))
    eqs = parsed.get('equations') or []
    nums = [str(e.get('number')) for e in eqs if e.get('number') not in (None, '')]
    bad_eq = []
    if len(set(nums)) != len(nums):
        bad_eq.append('duplicate_numbers')
    for e in eqs:
        if not (e.get('text') or e.get('raw')):
            bad_eq.append('%s:empty' % e.get('id'))
        if e.get('block_id') and e['block_id'] not in block_by_id:
            bad_eq.append('%s:block_missing' % e.get('id'))
    checks.append(_check('equations', not bad_eq, 'equations=%d numbered=%d bad=%s' % (len(eqs), len(nums), bad_eq[:8])))
    caps = parsed.get('captions') or []
    figs = parsed.get('figures') or []
    tab_ids = set(tids)
    fig_ids = {f.get('id') for f in figs}
    bad_cap = []
    for c in caps:
        if c.get('block_id') not in block_by_id:
            bad_cap.append('%s:block_missing' % c.get('id'))
        tg = c.get('target')
        if isinstance(tg, dict):
            if tg.get('kind') == 'table' and tg.get('id') not in tab_ids:
                bad_cap.append('%s:target_table' % c.get('id'))
            if tg.get('kind') == 'figure' and tg.get('id') not in fig_ids:
                bad_cap.append('%s:target_figure' % c.get('id'))
    for f in figs:
        if f.get('caption_block') not in block_by_id:
            bad_cap.append('%s:caption_missing' % f.get('id'))
    checks.append(_check('captions_figures', not bad_cap,
                         'captions=%d figures=%d bad=%s' % (len(caps), len(figs), bad_cap[:8])))
    bad_txt = []
    for b in blocks:
        t = b.get('text') or ''
        if chr(0xfffd) in t and 'garbled' not in (b.get('flags') or []):
            bad_txt.append('%s:garbled_without_flag' % b.get('id'))
    checks.append(_check('text_decoding_flags', not bad_txt, 'bad=%s' % bad_txt[:8]))
    hf = parsed.get('headers_footers') or []
    hf_norm = set()
    for h in hf:
        ht = rpp_io.norm_ws(h.get('text') or '').lower()
        if ht and len(ht) >= 2:
            hf_norm.add(ht)
    leaks = []
    for b in blocks:
        bt = rpp_io.norm_ws(b.get('text') or '').lower()
        if bt and bt in hf_norm and b.get('role') not in ('caption', 'table'):
            leaks.append(b.get('id'))
    checks.append(_check('header_footer_excluded', not leaks,
                         'repeated_bands=%d leaked_blocks=%s' % (len(hf), leaks[:8])))
    status = parsed.get('status')
    n_unc = len(parsed.get('uncertainties') or [])
    st_ok = status in ('success', 'partial', 'failed')
    if status == 'success' and n_unc:
        st_ok = False
    if status == 'failed' and blocks:
        st_ok = False
    if status == 'partial' and not n_unc:
        st_ok = False
    checks.append(_check('status_consistency', st_ok,
                         'status=%s blocks=%d uncertainties=%d' % (status, len(blocks), n_unc)))
    title = meta.get('title')
    tb = meta.get('title_block')
    t_ok = True
    if title is not None:
        t_ok = tb in block_by_id and block_by_id[tb].get('role') == 'title'
    checks.append(_check('metadata_title', t_ok, 'title_present=%s block=%r' % (bool(title), tb)))
    bad_link = []
    for b in blocks:
        ct = b.get('continued_to')
        cf = b.get('continued_from')
        if ct is not None:
            tgt = block_by_id.get(ct)
            if tgt is None or tgt.get('continued_from') != b.get('id') or tgt.get('page') != b.get('page', 0) + 1:
                bad_link.append('%s:continued_to' % b.get('id'))
        if cf is not None:
            src = block_by_id.get(cf)
            if src is None or src.get('continued_to') != b.get('id') or src.get('page') != b.get('page', 0) - 1:
                bad_link.append('%s:continued_from' % b.get('id'))
    checks.append(_check('cross_page_links', not bad_link, 'bad=%s' % bad_link[:8]))
    bad_sc = []
    for b in blocks:
        sc = b.get('scripts')
        if sc is None:
            continue
        if not isinstance(sc, list):
            bad_sc.append('%s:not_list' % b.get('id'))
            continue
        btxt = b.get('text') or ''
        bb = b.get('bbox')
        for s in sc:
            if not isinstance(s, dict) or s.get('kind') not in ('sup', 'sub') or not str(s.get('text') or '').strip():
                bad_sc.append('%s:shape' % b.get('id'))
                continue
            if str(s.get('text')) not in btxt:
                bad_sc.append('%s:not_in_text' % b.get('id'))
            sb = s.get('bbox')
            if sb is not None:
                if not (isinstance(sb, list) and len(sb) == 4 and all(_num(v) for v in sb)):
                    bad_sc.append('%s:bbox' % b.get('id'))
                elif bb and (sb[0] < bb[0] - 2 or sb[1] < bb[1] - 2 or sb[2] > bb[2] + 2 or sb[3] > bb[3] + 2):
                    bad_sc.append('%s:bbox_outside_block' % b.get('id'))
    for e in parsed.get('equations') or []:
        raw = e.get('raw') or ''
        for key in ('superscripts', 'subscripts'):
            v = e.get(key)
            if v is None:
                continue
            if not isinstance(v, list) or any(not isinstance(x, str) or x not in raw for x in v):
                bad_sc.append('%s:%s' % (e.get('id'), key))
    checks.append(_check('scripts_traceable', not bad_sc, 'bad=%s' % bad_sc[:8]))
    summ = _summary(checks)
    return {'ok': summ['failed'] == 0, 'scope': 'parsed', 'checks': checks, 'summary': summ}


ANSWER_FIELD_NAMES = {'answers', 'required_answers', 'question_answers', 'answer_list', 'qa_answers', 'answer_map'}
QUESTION_FIELD_NAMES = {'questions', 'question_list', 'question_items', 'qa', 'qa_list', 'queries', 'asks', 'reading_questions', 'answer_questions', 'question_set', 'research_questions'}


def _vnorm(k):
    return re.sub(r'[^a-z0-9]+', '_', str(k).strip().lower()).strip('_')


def answers_check_needed(result, contract_keys=None, case=None):
    if result.get('answers') or result.get('questions') or result.get('open_questions'):
        return True
    for k in (contract_keys or []):
        if _vnorm(k) in ANSWER_FIELD_NAMES:
            return True
    if isinstance(case, dict):
        stack = [(case, 0)]
        seen = set()
        while stack:
            node, depth = stack.pop()
            if depth > 4 or not isinstance(node, (dict, list)) or id(node) in seen:
                continue
            seen.add(id(node))
            items = list(node.items()) if isinstance(node, dict) else [(None, v) for v in node]
            for k, v in items:
                if k is not None and _vnorm(k) in QUESTION_FIELD_NAMES and v:
                    return True
                if isinstance(v, (dict, list)):
                    stack.append((v, depth + 1))
    return False


def verify_answers(result, contract_keys=None):
    '''Check that answers are grounded: verbatim quotes inside existing blocks, valid pages, honest undetermined.'''
    ans = result.get('answers')
    if ans is None:
        ans = []
    if not isinstance(ans, list) or any(not isinstance(a, dict) for a in ans):
        return _check('answers', False, 'answers must be a list of objects')
    qs = result.get('questions') if isinstance(result.get('questions'), list) else []
    qids = [q.get('id') for q in qs if isinstance(q, dict) and q.get('id')]
    pd = result.get('parsed_document') if isinstance(result.get('parsed_document'), dict) else {}
    pblocks = {b.get('id'): b for b in (pd.get('blocks') or []) if isinstance(b, dict)}
    pages = result.get('pages') if isinstance(result.get('pages'), list) else []
    npages = len(pages)
    norm_full = rpp_io.norm_ws(result.get('full_text') or pd.get('full_text') or '')
    bad = []
    seen = []
    grounded = 0
    open_ids = []
    for i, a in enumerate(ans):
        tag = 'answers[%d]' % i
        aid = a.get('id')
        if not isinstance(aid, str) or not aid.strip():
            bad.append(tag + ':id')
            continue
        if aid in seen:
            bad.append(tag + ':duplicate_id:' + aid)
        seen.append(aid)
        cls = a.get('evidence_class')
        status = a.get('status')
        txt = a.get('answer')
        if txt is None:
            txt = a.get('value')
        has_txt = txt is not None and str(txt).strip() != ''
        if cls == 'undetermined' or status == 'undetermined':
            if has_txt:
                bad.append(tag + ':undetermined_with_answer')
            if not str(a.get('reason') or '').strip():
                bad.append(tag + ':undetermined_reason_missing')
            continue
        if cls not in (None, 'direct', 'inferred'):
            bad.append(tag + ':evidence_class')
        if status == 'open' or not has_txt:
            bad.append(tag + ':open')
            open_ids.append(aid)
            continue
        if cls is None and not str(a.get('reason') or '').strip():
            bad.append(tag + ':evidence_class_missing')
        ev = a.get('evidence')
        if not isinstance(ev, list) or not ev:
            bad.append(tag + ':evidence_missing')
            continue
        item_ok = False
        for j, item in enumerate(ev):
            et = tag + ':evidence[%d]' % j
            if isinstance(item, str):
                item = {'quote': item}
            if not isinstance(item, dict):
                bad.append(et + ':shape')
                continue
            bid = item.get('block_id')
            p = item.get('page')
            quote = item.get('quote')
            if quote is None:
                quote = item.get('text')
            loc = item.get('locator')
            if bid is not None and pblocks and bid not in pblocks:
                bad.append(et + ':block_missing')
                continue
            if p is not None and (not isinstance(p, int) or isinstance(p, bool) or p < 1 or (npages and p > npages)):
                bad.append(et + ':page')
                continue
            if bid is not None and p is not None and bid in pblocks and pblocks[bid].get('page') != p:
                bad.append(et + ':page_mismatch')
                continue
            if quote is not None and str(quote).strip():
                nq = rpp_io.norm_ws(str(quote))
                ref = rpp_io.norm_ws(pblocks[bid].get('text') or '') if (bid is not None and bid in pblocks) else norm_full
                if nq and nq in ref:
                    item_ok = True
                else:
                    bad.append(et + ':quote_not_found')
            elif loc and (bid is not None or p is not None):
                item_ok = True
            else:
                bad.append(et + ':no_quote_or_locator')
        if item_ok:
            grounded += 1
        else:
            bad.append(tag + ':ungrounded')
    missing = [q for q in qids if q not in seen]
    if missing:
        bad.append('missing_answers:' + ','.join(str(x) for x in missing[:8]))
    open_ids.extend([q for q in qids if q not in seen and q not in open_ids])
    if result.get('status') == 'success' and open_ids:
        bad.append('status_success_with_open_questions')
    st_open = result.get('open_questions')
    if isinstance(st_open, list) and st_open and result.get('status') == 'success':
        bad.append('open_questions_with_success')
    for k in (contract_keys or []):
        if _vnorm(k) in ANSWER_FIELD_NAMES:
            v = result.get(k)
            if v is None or (isinstance(v, (list, dict)) and len(v) == 0):
                bad.append('contract_field_empty:' + str(k))
    return _check('answers', not bad, 'answers=%d grounded=%d open=%d bad=%s' % (len(ans), grounded, len(open_ids), bad[:10]))


def verify_result(result, contract_keys=None, case=None):
    '''Check a finalized result.json against the contract and embedded verification.'''
    if not isinstance(result, dict):
        checks = [_check('result_object', False, 'result is not an object')]
        return {'ok': False, 'scope': 'result', 'checks': checks, 'summary': _summary(checks)}
    checks = []
    checks.append(_check('status', result.get('status') in ('success', 'partial', 'failed'),
                         'status=%r' % (result.get('status'),)))
    cid = result.get('case_id')
    if isinstance(case, dict) and case.get('case_id') is not None:
        checks.append(_check('case_id', cid == case.get('case_id'), 'result=%r case=%r' % (cid, case.get('case_id'))))
    else:
        checks.append(_check('case_id', cid is not None, 'case_id=%r' % (cid,)))
    miss = []
    for k in (contract_keys or []):
        if k not in result:
            miss.append(k)
    checks.append(_check('contract_fields', not miss, 'missing=%s' % miss[:12]))
    ver = result.get('verification')
    checks.append(_check('embedded_verification', isinstance(ver, dict) and 'ok' in ver,
                         'ok=%r' % (ver.get('ok') if isinstance(ver, dict) else None)))
    pd = result.get('parsed_document')
    if result.get('status') in ('success', 'partial'):
        p_ok = isinstance(pd, dict) and pd.get('schema') == rpp_io.SCHEMA_PARSE
    else:
        p_ok = pd is None or isinstance(pd, dict)
    checks.append(_check('parsed_document_present', p_ok, 'parsed=%s' % type(pd).__name__))
    ev_bad = []
    ev = result.get('evidence')
    if ev is not None:
        if not isinstance(ev, list):
            ev_bad.append('evidence:not_list')
        else:
            pblocks = {}
            if isinstance(pd, dict):
                pblocks = {b.get('id'): b for b in pd.get('blocks') or []}
            pages = result.get('pages')
            npages = len(pages) if isinstance(pages, list) else 0
            for i, item in enumerate(ev):
                if not isinstance(item, dict) or not item.get('kind'):
                    ev_bad.append('evidence[%d]:shape' % i)
                    continue
                bid = item.get('block_id')
                if bid is not None and pblocks and bid not in pblocks:
                    ev_bad.append('evidence[%d]:block_missing' % i)
                p = item.get('page')
                if p is not None and (not isinstance(p, int) or isinstance(p, bool) or p < 1 or (npages and p > npages)):
                    ev_bad.append('evidence[%d]:page' % i)
                bb = item.get('bbox')
                if bb is not None and not (isinstance(bb, list) and len(bb) == 4 and all(_num(v) for v in bb)):
                    ev_bad.append('evidence[%d]:bbox' % i)
    checks.append(_check('evidence_links', not ev_bad, 'items=%s bad=%s' % (len(ev) if isinstance(ev, list) else None, ev_bad[:8])))
    if answers_check_needed(result, contract_keys, case):
        checks.append(verify_answers(result, contract_keys))
    summ = _summary(checks)
    return {'ok': summ['failed'] == 0, 'scope': 'result', 'checks': checks, 'summary': summ}
