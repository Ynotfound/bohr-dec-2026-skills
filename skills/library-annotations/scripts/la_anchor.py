'''Anchor resolution: page/block/span anchoring with page correction, OCR folding and fuzzy windows.'''
from difflib import SequenceMatcher
from la_common import *


def prepare_doc(doc):
    prep = {'doc_id': doc['id'], 'available': bool(doc.get('pages')), 'pages': [], 'by_page': {}}
    for p in doc.get('pages') or []:
        text = p.get('text') or ''
        entry = {
            'page': p['page'], 'text': text, 'raw_len': len(text), 'width': p.get('width'), 'height': p.get('height'),
            'blocks': p.get('blocks') or [], 'pidx': make_page_index(text),
        }
        prep['pages'].append(entry)
        prep['by_page'].setdefault(p['page'], entry)
    return prep


def prepare_docs(docs):
    return {d['id']: prepare_doc(d) for d in docs}


def line_col(text, off):
    line = text.count(NEWLINE, 0, off) + 1
    nl = text.rfind(NEWLINE, 0, off)
    col = off - nl
    return line, col


def block_at(page, raw_off):
    for b in page.get('blocks') or []:
        if b['start'] <= raw_off < b['end']:
            return b
    if page.get('blocks') and raw_off >= page.get('raw_len', 0):
        return page['blocks'][-1]
    return None


def blocks_in_bbox(page, bb, pad=14.0):
    if not bb or not page.get('blocks'):
        return []
    exp = [bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad]
    hits = []
    for b in page['blocks']:
        if not b.get('bbox'):
            continue
        if bbox_overlap(exp, b['bbox']) > 0:
            hits.append(b)
    return hits


def page_candidates(prep, claimed):
    out = []
    if claimed is not None and claimed in prep['by_page']:
        out.append(prep['by_page'][claimed])
    for p in prep['pages']:
        if p['page'] != claimed:
            out.append(p)
    return out


def choose_occurrence(occs, page, ann, key='norm'):
    if len(occs) == 1:
        return occs[0], 'single'
    off = ann.get('offset_claim')
    if off is not None:
        best = None
        bd = None
        for o in occs:
            rs = raw_span(page['pidx'], o[0], o[1], key)
            if not rs:
                continue
            d = abs(rs[0] - off)
            if bd is None or d < bd:
                bd = d
                best = o
        if best is not None and bd is not None and bd <= 2:
            return best, 'offset_match'
    bb = ann.get('bbox')
    blocks = page.get('blocks') or []
    active = occs
    if bb and blocks:
        inside = {b['index'] for b in blocks_in_bbox(page, bb)}
        sub = []
        for o in occs:
            rs = raw_span(page['pidx'], o[0], o[1], key)
            if not rs:
                continue
            blk = block_at(page, rs[0])
            if blk is not None and blk['index'] in inside:
                sub.append(o)
        if len(sub) == 1:
            return sub[0], 'bbox_block'
        if len(sub) > 1:
            active = sub
            return active[0], 'bbox_block_multi'
    if bb and page.get('height'):
        nlines = page['text'].count(NEWLINE) + 1
        cy = (bb[1] + bb[3]) / 2.0
        target = cy / float(page['height']) * nlines
        best = None
        bd = None
        for o in active:
            rs = raw_span(page['pidx'], o[0], o[1], key)
            if not rs:
                continue
            ln = page['text'].count(NEWLINE, 0, rs[0]) + 1
            d = abs(ln - target)
            if bd is None or d < bd:
                bd = d
                best = o
        if best is not None and bd is not None and bd <= max(1.0, nlines * 0.08):
            return best, 'bbox_line'
    if off is not None:
        best = None
        bd = None
        for o in active:
            rs = raw_span(page['pidx'], o[0], o[1], key)
            if not rs:
                continue
            d = abs(rs[0] - off)
            if bd is None or d < bd:
                bd = d
                best = o
        if best is not None:
            return best, 'offset_nearest'
    return active[0], 'first_ambiguous'


def fold_seed(s):
    out = []
    i = 0
    while i < len(s):
        two = s[i:i + 2]
        if two == 'rn':
            out.append('m')
            i += 2
            continue
        if two == 'cl':
            out.append('d')
            i += 2
            continue
        out.append(FOLD_MAP.get(s[i], s[i]))
        i += 1
    return ''.join(out)


def fuzzy_best(page, q_norm, q_fold):
    pidx = page['pidx']
    norm = pidx['norm']
    fold = pidx['fold']
    if not norm or not q_norm:
        return None
    seeds = []
    i = 0
    n = len(q_norm)
    while i < n:
        ch = q_norm[i]
        if ch.isascii() and ch.isalnum():
            j = i
            while j < n and q_norm[j].isascii() and q_norm[j].isalnum():
                j += 1
            tok = q_norm[i:j]
            if len(tok) >= 3:
                seeds.append(tok)
            i = j
        elif is_cjk(ch):
            j = i
            while j < n and is_cjk(q_norm[j]):
                j += 1
            run = q_norm[i:j]
            if len(run) >= 2:
                seeds.append(run[:2])
                if len(run) >= 4:
                    seeds.append(run[len(run) // 2 - 1: len(run) // 2 + 1])
            i = j
        else:
            i += 1
    if not seeds and len(q_norm) >= 4:
        seeds.append(q_norm[:4])
    uniq = []
    for s in seeds:
        if s not in uniq:
            uniq.append(s)
    scored = sorted((norm.count(s) + fold.count(s), -len(s), s) for s in uniq)
    seeds = [s for _, _, s in scored[:4]]
    L = len(q_norm)
    margin = max(3, L // 8)
    best = None
    tried = set()
    for s in seeds:
        for key in ('norm', 'fold'):
            hay = norm if key == 'norm' else fold
            qcmp = q_norm if key == 'norm' else q_fold
            needle = s if key == 'norm' else fold_seed(s)
            if not needle:
                continue
            rel = qcmp.find(needle)
            if rel < 0:
                rel = 0
            pos = 0
            hits = 0
            while True:
                k = hay.find(needle, pos)
                if k < 0:
                    break
                pos = k + 1
                hits += 1
                if hits > 10:
                    break
                starts = {max(0, k - rel), max(0, k - len(needle) // 2), max(0, k - rel - margin)}
                for st in starts:
                    en = min(len(hay), st + len(qcmp) + margin)
                    sig = (key, st, en)
                    if sig in tried:
                        continue
                    tried.add(sig)
                    win = hay[st:en]
                    sm = SequenceMatcher(None, win, qcmp)
                    ratio = sm.ratio()
                    if best is None or ratio > best['ratio']:
                        bs, be = st, en
                        ops = sm.get_opcodes()
                        if ops:
                            first = ops[0]
                            last = ops[-1]
                            if first[0] in ('delete', 'replace'):
                                bs = st + first[2]
                            if last[0] in ('delete', 'replace'):
                                be = st + last[1]
                            if be <= bs:
                                bs, be = st, en
                        best = {'ratio': ratio, 'start': bs, 'end': be, 'key': key, 'page': page['page'], 'window_start': st, 'window_end': en}
    return best


def unanchored_anchor(ann, reason):
    return {
        'page': None, 'page_claimed': ann.get('page_claim'), 'page_basis': ann.get('page_basis', 'declared'), 'page_corrected': False,
        'block': None, 'block_id': None, 'block_column': None, 'char_start': None, 'char_end': None, 'line': None, 'column': None,
        'resolved_quote': None, 'match_mode': 'unanchored', 'confidence': 0.0, 'verified': False, 'anchor_reason': reason,
        'anchor_sha256': sha256_text('unanchored|' + str(ann.get('id')))[:16],
    }


def make_anchor(ann, page, span, mode, confidence, verified, extra=None):
    rs, re_ = span
    text = page['text']
    line, col = line_col(text, rs)
    blk = block_at(page, rs)
    anchor = {
        'page': page['page'], 'page_claimed': ann.get('page_claim'), 'page_basis': ann.get('page_basis', 'declared'),
        'page_corrected': ann.get('page_claim') is not None and ann.get('page_claim') != page['page'],
        'block': blk['index'] if blk else None, 'block_id': blk.get('block_id') if blk else None,
        'block_column': blk.get('column') if blk else None,
        'char_start': rs, 'char_end': re_, 'line': line, 'column': col,
        'resolved_quote': text[rs:re_], 'match_mode': mode, 'confidence': round6(confidence), 'verified': bool(verified),
    }
    if extra:
        anchor.update(extra)
    anchor['anchor_sha256'] = sha256_text(str(page['page']) + '|' + str(rs) + '|' + str(re_) + '|' + anchor['resolved_quote'])[:16]
    return anchor


import html


def finish_match(res, ann, pg, occs, q_norm, claimed, kind, flags, unc, key='norm'):
    pidx = pg['pidx']
    if key == 'fold':
        norm_occs = []
        for a, b in occs:
            if a >= len(pidx['fmap']) or b - 1 >= len(pidx['fmap']):
                continue
            ns = pidx['fmap'][a][0]
            ne = pidx['fmap'][b - 1][1]
            norm_occs.append((ns, ne))
        occs2 = norm_occs
    else:
        occs2 = occs
    if not occs2:
        return None
    occ, method = choose_occurrence(occs2, pg, ann)
    rs = raw_span(pidx, occ[0], occ[1], 'norm')
    if not rs:
        return None
    raw_q = pg['text'][rs[0]:rs[1]]
    corrected = claimed is not None and pg['page'] != claimed
    if key == 'norm':
        mode = 'exact' if kind == 'claimed' else 'page_corrected'
        conf = 0.99
        sim = 1.0
    else:
        mode = 'ocr_corrected' if kind == 'claimed' else 'page_corrected_ocr'
        sim = SequenceMatcher(None, make_page_index(raw_q)['norm'], q_norm).ratio()
        conf = min(0.95, 0.7 + 0.25 * sim)
    if method == 'bbox_block':
        mode = mode + '_bbox' if key == 'norm' else mode
        conf = min(0.97, conf)
    elif method == 'bbox_block_multi':
        mode = mode + '_bbox_multi'
        conf = min(0.85, conf)
        flags.append('ambiguous_anchor')
        unc.append({'code': 'ambiguous_anchor', 'annotation_id': ann.get('id'), 'detail': 'multiple occurrences inside the bbox block; first chosen', 'page': pg['page']})
    elif method == 'offset_match':
        mode = mode + '_offset' if key == 'norm' else mode
        conf = min(0.97, conf)
    elif method == 'bbox_line':
        mode = mode + '_bbox_line'
        conf = min(0.92, conf)
    elif method == 'offset_nearest':
        mode = mode + '_offset_nearest'
        conf = min(0.85, conf)
        flags.append('ambiguous_anchor')
        unc.append({'code': 'ambiguous_anchor', 'annotation_id': ann.get('id'), 'detail': 'multiple occurrences on page; nearest declared offset chosen', 'page': pg['page']})
    elif method == 'first_ambiguous':
        mode = 'ambiguous_multiple'
        conf = 0.65
        flags.append('ambiguous_anchor')
        unc.append({'code': 'ambiguous_anchor', 'annotation_id': ann.get('id'), 'detail': 'several identical occurrences on page without a position hint', 'page': pg['page'], 'occurrences': len(occs2)})
    if corrected:
        if 'page_corrected' not in flags:
            flags.append('page_corrected')
        unc.append({'code': 'page_corrected', 'annotation_id': ann.get('id'), 'detail': 'claimed page ' + str(claimed) + ' corrected to ' + str(pg['page']), 'claimed_page': claimed, 'resolved_page': pg['page']})
        if key == 'norm':
            conf = min(conf, 0.8)
    if key == 'fold':
        flags.append('ocr_corrected')
        unc.append({'code': 'ocr_normalized_match', 'annotation_id': ann.get('id'), 'detail': 'matched after OCR confusable folding', 'page': pg['page'], 'similarity': round6(sim)})
    bb = ann.get('bbox')
    if bb and pg.get('blocks'):
        inside = {b['index'] for b in blocks_in_bbox(pg, bb)}
        blk = block_at(pg, rs[0])
        if not inside:
            flags.append('bbox_mismatch')
            unc.append({'code': 'bbox_mismatch', 'annotation_id': ann.get('id'), 'detail': 'annotation bbox does not overlap any text block', 'page': pg['page']})
        elif blk is not None and blk['index'] not in inside:
            flags.append('bbox_mismatch')
            unc.append({'code': 'bbox_mismatch', 'annotation_id': ann.get('id'), 'detail': 'annotation bbox overlaps a different block than the anchored text', 'page': pg['page']})
    off = ann.get('offset_claim')
    if off is not None and method != 'offset_match' and abs(rs[0] - off) > 2:
        flags.append('offset_claim_mismatch')
        unc.append({'code': 'offset_claim_mismatch', 'annotation_id': ann.get('id'), 'detail': 'text match differs from declared char offset', 'claimed_offset': off, 'resolved_offset': rs[0]})
    extra = {'selection': method, 'occurrences': len(occs2)}
    if key == 'fold':
        extra['similarity'] = round6(sim)
    if raw_q != (ann.get('quote_raw') or ''):
        extra['quote_raw'] = ann.get('quote_raw')
    res['anchor'] = make_anchor(ann, pg, rs, mode, conf, True, extra)
    return res


def resolve_anchor(ann, prep, rules=None):
    rules = rules or {}
    thr = 0.82
    floor = 0.55
    try:
        thr = float(rules.get('anchor_fuzzy_threshold', 0.82))
    except Exception:
        thr = 0.82
    try:
        floor = float(rules.get('anchor_uncertain_floor', 0.55))
    except Exception:
        floor = 0.55
    flags = []
    unc = []
    res = {'anchor': None, 'flags': flags, 'uncertainty': unc}
    claimed = ann.get('page_claim')
    if prep is None or not prep.get('available'):
        reason = 'no_source_text' if ann.get('doc_id') else 'no_document'
        if not ann.get('doc_id'):
            flags.append('unknown_doc')
        else:
            flags.append('doc_content_unavailable')
        unc.append({'code': 'anchor_no_source_text', 'annotation_id': ann.get('id'), 'detail': 'no readable source text (' + reason + ') for annotation', 'doc_id': ann.get('doc_id')})
        res['anchor'] = unanchored_anchor(ann, reason)
        return res
    quote = ann.get('quote_raw')
    if not quote:
        pg = prep['by_page'].get(claimed) if claimed is not None else (prep['pages'][0] if prep['pages'] else None)
        if pg is None and prep['pages']:
            pg = prep['pages'][0]
        if pg is not None:
            blk = None
            bb = ann.get('bbox')
            if bb and pg.get('blocks'):
                hits = blocks_in_bbox(pg, bb)
                if hits:
                    blk = hits[0]
            a = {
                'page': pg['page'], 'page_claimed': claimed, 'page_basis': ann.get('page_basis', 'declared'),
                'page_corrected': claimed is not None and claimed != pg['page'], 'block': blk['index'] if blk else None,
                'block_id': blk.get('block_id') if blk else None, 'block_column': blk.get('column') if blk else None,
                'char_start': None, 'char_end': None, 'line': None, 'column': None, 'resolved_quote': None,
                'match_mode': 'page_level', 'confidence': 0.4, 'verified': False, 'anchor_reason': 'page_only',
                'anchor_sha256': sha256_text('pagelevel|' + str(pg['page']) + '|' + str(ann.get('id')))[:16],
            }
            flags.append('page_level_anchor')
            unc.append({'code': 'page_level_anchor', 'annotation_id': ann.get('id'), 'detail': 'annotation has no quoted text; anchored to page only', 'page': pg['page']})
            res['anchor'] = a
        else:
            flags.append('anchor_not_found')
            unc.append({'code': 'anchor_not_found', 'annotation_id': ann.get('id'), 'detail': 'document has no pages and annotation has no quoted text', 'claimed_page': claimed})
            res['anchor'] = unanchored_anchor(ann, 'empty_page')
        return res
    qidx = make_page_index(html.unescape(quote))
    q_norm = qidx['norm'].strip()
    q_fold = qidx['fold'].strip()
    if not q_norm:
        flags.append('anchor_not_found')
        unc.append({'code': 'anchor_not_found', 'annotation_id': ann.get('id'), 'detail': 'quote is empty after normalization', 'claimed_page': claimed})
        res['anchor'] = unanchored_anchor(ann, 'empty_quote')
        return res
    cands = page_candidates(prep, claimed)
    claimed_page = prep['by_page'].get(claimed) if claimed is not None else None
    if claimed_page is not None:
        occs = [(p, p + len(q_norm)) for p in find_all(claimed_page['pidx']['norm'], q_norm)]
        if occs:
            r = finish_match(res, ann, claimed_page, occs, q_norm, claimed, 'claimed', flags, unc, 'norm')
            if r is not None or res['anchor'] is not None:
                return res
    for pg in cands:
        if pg['page'] == claimed:
            continue
        occs = [(p, p + len(q_norm)) for p in find_all(pg['pidx']['norm'], q_norm)]
        if occs:
            kind = 'claimed' if claimed is None else 'other'
            r = finish_match(res, ann, pg, occs, q_norm, claimed, kind, flags, unc, 'norm')
            if r is not None or res['anchor'] is not None:
                return res
    for pg in cands:
        occs_f = [(p, p + len(q_fold)) for p in find_all(pg['pidx']['fold'], q_fold)]
        if occs_f:
            kind = 'claimed' if (claimed is None or pg['page'] == claimed) else 'other'
            r = finish_match(res, ann, pg, occs_f, q_norm, claimed, kind, flags, unc, 'fold')
            if r is not None or res['anchor'] is not None:
                return res
    best = None
    for pg in cands:
        b = fuzzy_best(pg, q_norm, q_fold)
        if b is None:
            continue
        if best is None or b['ratio'] > best['ratio'] + 1e-9:
            best = b
        if best is not None and best['ratio'] >= 0.995:
            break
    if best is not None and best['ratio'] >= thr:
        pg = prep['by_page'].get(best['page'])
        rs = raw_span(pg['pidx'], best['start'], best['end'], best['key']) if pg else None
        if rs:
            sim = best['ratio']
            corrected = claimed is not None and pg['page'] != claimed
            if corrected:
                mode = 'fuzzy_page_corrected'
                conf = min(0.92, 0.55 + 0.35 * sim)
            elif best['key'] == 'fold':
                mode = 'fuzzy_ocr_corrected'
                conf = min(0.94, 0.58 + 0.36 * sim)
            else:
                mode = 'fuzzy'
                conf = min(0.95, 0.6 + 0.35 * sim)
            raw_q = pg['text'][rs[0]:rs[1]]
            a = make_anchor(ann, pg, rs, mode, conf, True, {'similarity': round6(sim), 'resolved_by_key': best['key']})
            if raw_q != (ann.get('quote_raw') or ''):
                a['quote_raw'] = ann.get('quote_raw')
            flags.append('fuzzy_anchor')
            if corrected:
                flags.append('page_corrected')
                unc.append({'code': 'page_corrected', 'annotation_id': ann.get('id'), 'detail': 'claimed page ' + str(claimed) + ' corrected to ' + str(pg['page']) + ' by approximate match', 'claimed_page': claimed, 'resolved_page': pg['page']})
            unc.append({'code': 'fuzzy_anchor', 'annotation_id': ann.get('id'), 'detail': 'quote matched approximately; verify against source', 'similarity': round6(sim), 'page': pg['page'], 'threshold': thr})
            res['anchor'] = a
            return res
    if best is not None and best['ratio'] >= floor:
        pg = prep['by_page'].get(best['page'])
        rs = raw_span(pg['pidx'], best['start'], best['end'], best['key']) if pg else None
        if rs:
            a = make_anchor(ann, pg, rs, 'uncertain_candidate', best['ratio'] * 0.8, False, {'similarity': round6(best['ratio']), 'resolved_by_key': best['key']})
            flags.append('low_confidence_anchor')
            if claimed is not None and pg['page'] != claimed:
                flags.append('page_corrected')
                a['page_corrected'] = True
            unc.append({'code': 'low_confidence_anchor', 'annotation_id': ann.get('id'), 'detail': 'best fuzzy candidate is below acceptance threshold', 'similarity': round6(best['ratio']), 'threshold': thr, 'page': pg['page']})
            res['anchor'] = a
            return res
    flags.append('anchor_not_found')
    unc.append({'code': 'anchor_not_found', 'annotation_id': ann.get('id'), 'detail': 'quote not found in any page of the source document', 'claimed_page': claimed, 'doc_id': ann.get('doc_id'), 'best_similarity': round6(best['ratio']) if best else 0.0})
    res['anchor'] = unanchored_anchor(ann, 'not_found')
    return res


def resolve_all(annotations, doc_preps, rules=None):
    out = []
    unc_all = []
    for ann in annotations:
        prep = doc_preps.get(ann.get('doc_id')) if ann.get('doc_id') else None
        r = resolve_anchor(ann, prep, rules)
        a2 = dict(ann)
        a2['anchor'] = r['anchor']
        fl = list(ann.get('flags') or [])
        for f in r['flags']:
            if f not in fl:
                fl.append(f)
        a2['flags'] = fl
        out.append(a2)
        unc_all.extend(r['uncertainty'])
    return out, unc_all
