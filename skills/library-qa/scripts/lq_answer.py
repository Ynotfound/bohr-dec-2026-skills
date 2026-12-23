'''Deterministic retrieval, evidence selection, conflict and gap diagnosis.'''
import fnmatch
import math
import re

CJK_RE = re.compile(r'[\u3400-\u9fff\uf900-\ufaff]')
TOKEN_RE = re.compile(r'[a-z0-9]+|[\u3400-\u9fff\uf900-\ufaff]+')
STOP = set('a an the and or of to in on at for from by with without is are was were be been being am do does did done what which who whom whose when where why how that this these those it its as into about than then there here per within under over between among not no but if while during give tell show list state describe explain according based please find mention mentioned say says said also any all each some more most such can could should would will shall may might must have has had having i we you they he she them his her their our your my me us'.split())
GENERIC_QUESTION_TERMS = {'record', 'report', 'measur', 'obtain', 'found', 'given', 'state', 'mention', 'describ', 'show', 'provid', 'avail', 'accord', 'base', 'tell', 'valu', 'number', 'specif', 'exact', 'known', 'current', 'latest', 'active', 'newest', 'existing', 'present', 'first', 'oldest'}
GENERIC_GAP_TERMS = {'file', 'files', 'document', 'documents', 'doc', 'docs', 'data', 'dataset', 'datasets', 'table', 'tables', 'note', 'notes', 'version', 'versions', 'report', 'reports', 'paper', 'papers', 'scan', 'scans', 'raw', 'supplement', 'supplementary', 'appendix', 'archive', 'archived', 'source', 'sources', 'material', 'materials', 'library', 'workbook', 'field', 'fields', 'final', 'copy', 'copies', 'text', 'pdf', 'csv', 'json'}
SKIP_KEY_WORDS = {'wa', 'wer', 'is', 'ar', 'be', 'been', 'averag', 'total', 'reach', 'measur', 'record', 'report', 'increas', 'decreas', 'chang', 'rang', 'approx', 'about', 'around', 'near', 'valu', 'level', 'result', 'amount', 'number', 'not', 'at', 'across', 'during', 'per', 'from', 'by', 'with', 'for', 'in', 'on', 'to', 'of', 'and', 'or', 'the', 'all', 'each', 'sampl', 'plot', 'was', 'were', 'has', 'had', 'gave', 'showed', 'reached', 'equaled', 'equal', 'stood', 'sit', 'measured'}
HISTORY_RE = re.compile(r'(?i)\b(previous|prior|earlier|old|older|original|first\s+version|superseded|archived|deprecated|historical|former|initially|old\s+version|earlier\s+version|first\s+report)\b|\u65e7\u7248|\u5386\u53f2|\u4e4b\u524d|\u4e0a\u4e00\u7248|\u65e9\u671f|\u539f\u59cb\u7248\u672c|\u5148\u524d|\u65e7\u7248\u672c|\u88ab\u53d6\u4ee3')
EXPLICIT_VER_RE = re.compile(r'(?i)\b(v|ver|version|rev)\s*\.?\s*(\d+(?:\.\d+)*)\b')
NUMBER_RE = re.compile(r'(?<![\w.])(-?\d+(?:[.,]\d+)?)(?:\s*([%\u00b0\u00b5a-zA-Z/]{1,10}))?')
NEG_RE = re.compile(r'(?i)\b(no|not|never|cannot|without|none|neither|nor|isn\'t|wasn\'t|aren\'t|weren\'t|doesn\'t|didn\'t|don\'t)\b|[\u6ca1\u6709\u672a\u4e0d\u65e0]')
TAU_INSUFFICIENT = 0.5
TAU_ANSWERED = 0.75
SUPPORT_RATIO = 0.5


def stem(w):
    if len(w) <= 2:
        return w
    if w.endswith('ies') and len(w) > 4:
        w = w[:-3] + 'y'
    elif w.endswith('ing') and len(w) > 5:
        w = w[:-3]
    elif w.endswith('ed') and len(w) > 4:
        w = w[:-2]
    elif w.endswith('s') and not w.endswith('ss') and len(w) > 3:
        w = w[:-1]
    if w.endswith('e') and len(w) > 4:
        w = w[:-1]
    return w


def tokenize(text):
    out = []
    low = str(text).lower()
    for m in TOKEN_RE.finditer(low):
        tok = m.group(0)
        if CJK_RE.match(tok):
            if len(tok) == 1:
                out.append(tok)
            else:
                for i in range(len(tok) - 1):
                    out.append(tok[i:i + 2])
        else:
            if len(tok) < 2 or tok in STOP:
                continue
            out.append(stem(tok))
    return out


def idf_of(index, tok):
    n = index['n']
    df = index['df'].get(tok, 0)
    return math.log(1.0 + (n - df + 0.5) / (df + 0.5))


def analyze_query(qtext):
    phrases = []
    for m in re.finditer(r'[\"\u201c]([^\"\u201d]{2,120})[\"\u201d]', qtext):
        s = m.group(1).strip().lower()
        if s:
            phrases.append(s)
    history = bool(HISTORY_RE.search(qtext))
    versions = []
    for m in EXPLICIT_VER_RE.finditer(qtext):
        v = m.group(2)
        if v not in versions:
            versions.append(v)
    toks = tokenize(qtext)
    counts = {}
    for t in toks:
        counts[t] = counts.get(t, 0) + 1
    return {'text': qtext, 'tokens': list(counts.keys()), 'counts': counts, 'phrases': phrases, 'history': history, 'versions': versions, 'zh': bool(CJK_RE.search(qtext))}


def build_index(scan):
    paras = []
    df = {}
    total_len = 0
    for rec in scan['files']:
        if not rec['searchable'] or rec['authority'] not in ('active', 'superseded', 'draft'):
            continue
        tags = rec['metadata'].get('tags')
        if isinstance(tags, list):
            tag_text = ' '.join(str(x) for x in tags)
        else:
            tag_text = str(tags or '')
        meta_text = ' '.join([str(rec['title']), rec['path'], tag_text])
        extra = set(tokenize(meta_text))
        for p in scan['paras'].get(rec['path'], []):
            text = p.get('text', '')
            heading = p.get('heading', '') or ''
            toks = tokenize(text)
            head_toks = tokenize(heading)
            tf = {}
            for t in toks + head_toks:
                tf[t] = tf.get(t, 0) + 1
            for t in tf:
                df[t] = df.get(t, 0) + 1
            length = len(toks) + len(head_toks)
            total_len += length
            paras.append({'file': rec['path'], 'para': p, 'tf': tf, 'head_set': set(head_toks), 'extra': extra, 'len': max(1, length), 'text_low': text.lower(), 'authority': rec['authority'], 'version_state': rec['version_state'], 'doc_group': rec['doc_group'], 'is_active': rec['is_active'], 'title': rec['title']})
    n = max(1, len(paras))
    return {'paras': paras, 'df': df, 'n': n, 'avg_len': (total_len / n) if paras else 1.0, 'files': {r['path']: r for r in scan['files']}}


def search(index, qinfo, allow_inactive=False, explicit_versions=None, top_k=8, allowed_files=None, authority_subset=None):
    toks = qinfo['tokens']
    counts = qinfo['counts']
    phrases = qinfo['phrases']
    qlow = qinfo['text'].strip().lower()
    scored = []
    scanned = 0
    skipped_inactive = 0
    for p in index['paras']:
        scanned += 1
        if allowed_files is not None and p['file'] not in allowed_files:
            continue
        if authority_subset is not None and p['authority'] not in authority_subset:
            continue
        is_hist = p['authority'] in ('superseded', 'draft')
        if is_hist and not allow_inactive:
            skipped_inactive += 1
            continue
        if explicit_versions:
            rec = index['files'][p['file']]
            vk = rec.get('version_key') or []
            vlabel = str(rec.get('version_label') or '').lower()
            fname = rec['name'].lower()
            ok = False
            for v in explicit_versions:
                parts = [int(x) for x in v.split('.') if x.isdigit()]
                if vk == parts or vlabel in ('v' + v, v) or ('v' + v) in fname or ('version-' + v) in fname or ('rev' + v) in fname:
                    ok = True
                    break
            if not ok:
                continue
        score = 0.0
        matched = []
        for t in toks:
            tf = p['tf'].get(t, 0)
            extra_hit = t in p['extra']
            if tf == 0 and not extra_hit:
                continue
            idf = idf_of(index, t)
            w = counts.get(t, 1)
            if tf > 0:
                denom = tf + 1.2 * (1 - 0.75 + 0.75 * p['len'] / index['avg_len'])
                base = idf * (tf * 2.2) / denom
                boost = 1.5 if t in p['head_set'] else 1.0
            else:
                base = idf * 0.35
                boost = 0.7
            score += w * base * boost
            matched.append(t)
        if not matched:
            continue
        for ph in phrases:
            if ph in p['text_low']:
                score += 3.0
        if len(qlow) >= 6 and qlow in p['text_low']:
            score += 4.0
        scored.append({'score': round(score, 6), 'file': p['file'], 'i': p['para']['i'], 'matched': sorted(set(matched)), 'p': p})
    scored.sort(key=lambda x: (-x['score'], x['file'], x['i']))
    return {'candidates': scored[:top_k], 'all_count': len(scored), 'scanned': scanned, 'skipped_inactive': skipped_inactive}


def resolve_scope(patterns, scan):
    out = set()
    for pat in patterns:
        p = str(pat).strip().replace('\\', '/')
        if not p:
            continue
        for rec in scan['files']:
            path = rec['path']
            hit = fnmatch.fnmatch(path, p) or path == p or path.startswith(p.rstrip('/') + '/')
            hit = hit or rec['name'] == p or rec['doc_group'] == p
            hit = hit or (rec['version_label'] is not None and str(rec['version_label']).lower() == p.lower())
            if hit:
                out.add(path)
    return out


def split_sentences(text):
    parts = []
    start = 0
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in '.!?' and i + 1 < n and text[i + 1].isalnum():
            i += 1
            continue
        if ch in '.!?\u3002\uff01\uff1f':
            j = i + 1
            while j < n and text[j] in '.!?\u3002\uff01\uff1f':
                j += 1
            while j < n and text[j] in '\"\u201d)\uff09]':
                j += 1
            seg = text[start:j]
            if seg.strip():
                parts.append((start, j, seg))
            start = j
            i = j
            continue
        if ch == '\n':
            seg = text[start:i + 1]
            if seg.strip():
                parts.append((start, i + 1, seg))
            start = i + 1
        i += 1
    if start < n:
        seg = text[start:n]
        if seg.strip():
            parts.append((start, n, seg))
    return parts


def best_sentence(text, qi, index):
    qset = set(qi['tokens'])
    sents = split_sentences(text)
    if not sents:
        s = text.strip()
        lead = len(text) - len(text.lstrip())
        return s, lead, lead + len(s)
    best = None
    best_score = -1.0
    for s0, s1, seg in sents:
        toks = set(tokenize(seg))
        score = sum(idf_of(index, t) for t in (toks & qset))
        score += len(NUMBER_RE.findall(seg)) * 0.2
        if score > best_score + 1e-9:
            best_score = score
            best = (s0, s1, seg)
    s0, s1, seg = best
    lead = len(seg) - len(seg.lstrip())
    trail = len(seg) - len(seg.rstrip())
    q0 = s0 + lead
    q1 = s1 - trail
    return text[q0:q1], q0, q1


def extract_assertions(sentence, q_tokens):
    low = sentence.lower()
    qset = set(q_tokens)
    out = {}
    for m in NUMBER_RE.finditer(sentence):
        start = m.start()
        prefix = low[max(0, start - 48):start]
        words = re.findall(r'[a-z]+', prefix)
        key = None
        for w in reversed(words):
            sw = stem(w)
            if len(sw) >= 2 and sw in qset:
                key = sw
                break
        if key is None:
            for w in reversed(words):
                sw = stem(w)
                if len(sw) < 2 or sw in SKIP_KEY_WORDS:
                    continue
                key = sw
                break
        if key is None:
            continue
        val = m.group(1).replace(',', '')
        unit = (m.group(2) or '').strip().lower()
        out.setdefault(key, []).append({'value': val, 'unit': unit, 'raw': m.group(0)})
    return out


def numbers_differ(a, b):
    try:
        return abs(float(a) - float(b)) > 1e-9
    except (TypeError, ValueError):
        return str(a).strip().lower() != str(b).strip().lower()


def coverage_report(index, qinfo, candidates):
    matched = set()
    support = []
    if candidates:
        best = candidates[0]['score']
        support = [c for c in candidates if c['score'] >= SUPPORT_RATIO * best]
        for c in support:
            matched.update(c['matched'])
    total = 0.0
    got = 0.0
    missing = []
    matched_terms = []
    base_unknown = math.log(2.0 + index['n'])
    for t in qinfo['tokens']:
        df = index['df'].get(t, 0)
        if t in GENERIC_QUESTION_TERMS:
            w = 0.35 * (idf_of(index, t) if df > 0 else base_unknown)
        elif df == 0:
            w = (0.25 if CJK_RE.search(t) else 1.0) * base_unknown
        else:
            w = idf_of(index, t)
        total += w
        if t in matched:
            got += w
            matched_terms.append(t)
        else:
            missing.append(t)
    cov = (got / total) if total > 0 else 0.0
    strong = [t for t in matched_terms if index['df'].get(t, 0) > 0 and t not in GENERIC_QUESTION_TERMS and (idf_of(index, t) >= 0.8 or index['df'].get(t, 0) <= 2)]
    return {'coverage': round(cov, 4), 'matched_terms': matched_terms, 'missing_terms': missing, 'core_matched': bool(strong), 'support': support}


def detect_conflict(index, qi, support):
    per_group = {}
    for c in support:
        if c['p']['authority'] != 'active':
            continue
        g = c['p']['doc_group']
        if g not in per_group:
            per_group[g] = c
    if len(per_group) < 2:
        return None
    entries = []
    for g in sorted(per_group):
        c = per_group[g]
        quote, s0, s1 = best_sentence(c['p']['para']['text'], qi, index)
        entries.append({'group': g, 'candidate': c, 'quote': quote, 's0': s0, 's1': s1, 'assertions': extract_assertions(quote, qi['tokens']), 'neg': bool(NEG_RE.search(quote)), 'tokens': set(tokenize(quote))})
    conflicts = []
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a, b = entries[i], entries[j]
            for k in sorted(set(a['assertions']) & set(b['assertions'])):
                va = a['assertions'][k][0]
                vb = b['assertions'][k][0]
                if numbers_differ(va['value'], vb['value']):
                    conflicts.append({'key': k, 'kind': 'numeric_mismatch', 'left': {'file': a['candidate']['file'], 'paragraph': a['candidate']['i'], 'group': a['group'], 'value': va['value'], 'unit': va['unit'], 'quote': a['quote']}, 'right': {'file': b['candidate']['file'], 'paragraph': b['candidate']['i'], 'group': b['group'], 'value': vb['value'], 'unit': vb['unit'], 'quote': b['quote']}})
            if a['neg'] != b['neg'] and a['tokens'] and b['tokens']:
                inter = a['tokens'] & b['tokens']
                union = a['tokens'] | b['tokens']
                if union and len(inter) / float(len(union)) >= 0.65:
                    conflicts.append({'key': 'polarity', 'kind': 'polarity_conflict', 'left': {'file': a['candidate']['file'], 'paragraph': a['candidate']['i'], 'group': a['group'], 'quote': a['quote']}, 'right': {'file': b['candidate']['file'], 'paragraph': b['candidate']['i'], 'group': b['group'], 'quote': b['quote']}})
    if not conflicts:
        return None
    involved = set()
    for cf in conflicts:
        involved.add(cf['left']['group'])
        involved.add(cf['right']['group'])
    sides = [e for e in entries if e['group'] in involved]
    return {'entries': sides, 'conflicts': conflicts}


def gap_code(code):
    mapping = {'permission_restricted': 'permission_restricted', 'scanned_no_text': 'scanned_no_text', 'encrypted_pdf': 'encrypted_pdf', 'missing_file': 'missing_file', 'unreadable_file': 'unreadable_file', 'unsupported_format': 'unreadable_file', 'empty_file': 'empty_file'}
    return mapping.get(code, 'unavailable_source')


def gap_message(code):
    return {'permission_restricted': 'source is listed and access is restricted; its content was never read and cannot support an answer', 'scanned_no_text': 'PDF has no extractable text layer (possibly a scan); OCR or the provided pdf-text tool is required', 'encrypted_pdf': 'PDF is encrypted; text was not extracted', 'missing_file': 'file is listed in the input but missing on disk', 'empty_file': 'file contains no extractable text', 'unreadable_file': 'file could not be read or parsed'}.get(code, 'source is not searchable')


def gap_uncertainty(g, overlap=None, code_override=None, level=None, message=None):
    code = code_override or gap_code(g['code'])
    lvl = level or ('high' if code in ('permission_restricted', 'missing_file') else 'medium')
    out = {'code': code, 'level': lvl, 'file': g['path'], 'message': message or gap_message(code)}
    if overlap:
        out['overlap_terms'] = list(overlap)
    return out


def match_gaps(qi, scan, index=None):
    qset = set(qi['tokens'])
    out = []
    for g in scan.get('gaps') or []:
        rec = None
        for r in scan['files']:
            if r['path'] == g['path']:
                rec = r
                break
        text = ''
        if rec is not None:
            meta = rec['metadata']
            tags = meta.get('tags')
            tag_text = ' '.join(str(x) for x in tags) if isinstance(tags, list) else str(tags or '')
            text = ' '.join([rec['name'], str(rec['title']), tag_text, str(meta.get('notes') or ''), str(meta.get('type') or '')])
        gtoks = set(tokenize(text))
        overlap = sorted((qset & gtoks) - GENERIC_QUESTION_TERMS)
        if not overlap:
            continue
        if len(overlap) == 1:
            t = overlap[0]
            if t in GENERIC_GAP_TERMS or t.isdigit():
                continue
            # A single shared word is a strong link only when it is rare in the indexed corpus.
            strong = index is None or index['df'].get(t, 0) == 0 or idf_of(index, t) >= 3.0
        else:
            strong = True
        out.append({'gap': g, 'overlap': overlap, 'strong': strong})
    return out


def short_answer_from(claims, qi):
    qset = set(qi['tokens'])
    first_num = None
    for cl in claims:
        text = cl['text']
        for m in NUMBER_RE.finditer(text):
            val = m.group(1)
            unit = (m.group(2) or '').strip()
            shown = (val + (' ' + unit if unit and unit != '%' else unit)).strip()
            if first_num is None:
                first_num = shown
            words = re.findall(r'[a-z]+', text[:m.start()].lower())[-8:]
            ctx = set(stem(w) for w in words if w not in STOP)
            if ctx & qset:
                return shown
    if qi.get('zh') and first_num is not None:
        return first_num
    return None


def confidence_for(status, coverage, historical_used, n_files):
    if status == 'insufficient':
        return 0.0
    if status == 'conflict':
        return 0.25
    c = 0.5 + 0.4 * coverage
    if n_files > 1:
        c = min(0.95, c + 0.05)
    if historical_used:
        c = min(c, 0.6)
    if status == 'partial':
        c = min(c, 0.45)
    return round(min(0.95, max(0.0, c)), 2)


def make_citation(cite_state, qid, claim_id, index, cand, qi, quote_tuple=None):
    p = cand['p']
    para = p['para']
    rec = index['files'][p['file']]
    if quote_tuple is None:
        quote, s0, s1 = best_sentence(para['text'], qi, index)
    else:
        quote, s0, s1 = quote_tuple
    cid = 'c%03d' % (cite_state['n'] + 1)
    cite_state['n'] += 1
    loc = {'paragraph': para['i']}
    for key in ('line_start', 'line_end', 'page', 'pointer', 'row', 'sheet'):
        if key in para and para[key] is not None:
            loc[key] = para[key]
    return {'id': cid, 'question_id': qid, 'claim_id': claim_id, 'file': p['file'], 'sha256': rec['sha256'], 'version': rec.get('version_label'), 'version_state': rec.get('version_state'), 'doc_group': rec.get('doc_group'), 'historical': p['authority'] in ('superseded', 'draft'), 'locator': loc, 'quote': quote, 'char_start': s0, 'char_end': s1, 'match': 'exact_substring', 'score': cand['score']}


def _dedupe_uncertainties(items):
    seen = set()
    out = []
    for u in items:
        k = (u.get('code'), u.get('file'), u.get('message'))
        if k in seen:
            continue
        seen.add(k)
        out.append(u)
    return out


def select_evidence(support, qi, index, max_items=3):
    if not support:
        return []
    selected = [support[0]]
    covered = set(support[0]['matched'])
    remaining = list(support[1:])
    while remaining and len(selected) < max_items:
        best = None
        best_gain = 0.0
        for c in remaining:
            gain = sum(idf_of(index, t) for t in c['matched'] if t not in covered and index['df'].get(t, 0) > 0)
            if gain > best_gain + 1e-9:
                best = c
                best_gain = gain
        if best is None or best['score'] < 0.5 * support[0]['score']:
            break
        selected.append(best)
        covered |= set(best['matched'])
        remaining.remove(best)
    return selected


def route_search(qtext, scope, top_k, scan, index):
    # Shared routing so question answers, search requests and index summaries follow one deterministic policy.
    qi = analyze_query(qtext)
    if not str(qtext or '').strip():
        return {'qi': qi, 'allowed_files': None, 'explicit': [], 'hist_mode': False, 'mode': 'empty_query', 'candidates': [], 'searched': 0, 'skipped_inactive': 0, 'all_count': 0, 'historical_used': False, 'uncertainties': [{'code': 'empty_query', 'level': 'high', 'message': 'the question or search text is empty; nothing was retrieved'}]}
    uncertainties = []
    allowed_files = None
    if scope:
        allowed_files = resolve_scope(scope, scan)
        if not allowed_files:
            uncertainties.append({'code': 'scope_not_found', 'level': 'high', 'message': 'scope matched no listed files: ' + ', '.join(str(s) for s in scope)})
    explicit = qi['versions']
    hist_mode = qi['history'] and not explicit
    top_k = int(top_k or 8)
    out = {'qi': qi, 'allowed_files': allowed_files, 'explicit': explicit, 'hist_mode': hist_mode, 'mode': 'authoritative', 'candidates': [], 'searched': 0, 'skipped_inactive': 0, 'all_count': 0, 'historical_used': False, 'uncertainties': uncertainties}
    if explicit:
        out['mode'] = 'explicit_version'
        res = search(index, qi, allow_inactive=True, explicit_versions=explicit, top_k=top_k, allowed_files=allowed_files)
        out.update({'candidates': res['candidates'], 'searched': res['scanned'], 'skipped_inactive': res['skipped_inactive'], 'all_count': res['all_count']})
        if not res['candidates']:
            uncertainties.append({'code': 'version_not_found', 'level': 'high', 'message': 'no indexed document with an explicit version matching ' + ', '.join(explicit) + ' contained the query terms'})
    elif hist_mode:
        out['mode'] = 'historical'
        res = search(index, qi, allow_inactive=True, top_k=top_k, allowed_files=allowed_files, authority_subset={'superseded', 'draft'})
        out.update({'searched': res['scanned'], 'all_count': res['all_count'], 'candidates': res['candidates']})
        if res['candidates']:
            out['historical_used'] = True
            uncertainties.append({'code': 'historical_version_used', 'level': 'medium', 'message': 'the question asks about an earlier or superseded version; evidence is drawn from a non-current document on purpose'})
        else:
            res = search(index, qi, allow_inactive=False, top_k=top_k, allowed_files=allowed_files)
            out.update({'candidates': res['candidates'], 'all_count': res['all_count']})
            uncertainties.append({'code': 'no_historical_version_found', 'level': 'medium', 'message': 'history intent was detected but no superseded or draft document matched; current authoritative evidence is used instead'})
    else:
        res = search(index, qi, allow_inactive=False, top_k=top_k, allowed_files=allowed_files)
        out.update({'candidates': res['candidates'], 'searched': res['scanned'], 'skipped_inactive': res['skipped_inactive'], 'all_count': res['all_count']})
    return out


def render_answer(claims):
    # Every answer sentence carries inline [citation_id] markers bound to verifiable extracted quotes.
    parts = []
    for cl in claims or []:
        cids = cl.get('citations') or []
        text = str(cl.get('text') or '').strip()
        if not text:
            continue
        parts.append(text + (' [' + ', '.join(cids) + ']' if cids else ''))
    return ' '.join(parts)


def evidence_summary(cites):
    groups = {}
    order = []
    for c in cites or []:
        key = c.get('file')
        if key not in groups:
            groups[key] = {'file': key, 'version': c.get('version'), 'version_state': c.get('version_state'), 'doc_group': c.get('doc_group'), 'historical': bool(c.get('historical')), 'paragraphs': [], 'citation_ids': []}
            order.append(key)
        g = groups[key]
        pg = (c.get('locator') or {}).get('paragraph')
        if pg not in g['paragraphs']:
            g['paragraphs'].append(pg)
        if c.get('id') not in g['citation_ids']:
            g['citation_ids'].append(c['id'])
    return [groups[k] for k in order]


def _locator_of(para):
    loc = {'paragraph': para['i']}
    for key in ('line_start', 'line_end', 'page', 'pointer', 'row', 'sheet'):
        if key in para and para[key] is not None:
            loc[key] = para[key]
    return loc


def _empty_question_result(qid, qtext, scan, ctx):
    zh = bool(CJK_RE.search(str(qtext or '')))
    msg = 'The question is empty, so no answer can be derived; nothing was retrieved from the library.' if not zh else '问题为空，无法从知识库检索证据；请提供包含关键词或文档指代的问题。'
    unc = [{'code': 'empty_question', 'level': 'high', 'message': 'the question text is empty; no retrieval was attempted'}, {'code': 'insufficient_evidence', 'level': 'high', 'message': 'insufficient evidence in searchable documents: coverage 0.00 (empty question)', 'coverage': 0.0, 'missing_terms': []}]
    if not scan.get('files'):
        unc.append({'code': 'empty_library', 'level': 'high', 'message': 'no files were found under the library root'})
    suggested = [{'file': g['path'], 'code': gap_code(g['code']), 'action_hint': 'inspect or recover this listed source; it was not searchable (' + gap_code(g['code']) + ')'} for g in sorted(scan.get('gaps') or [], key=lambda x: x['path'])[:5]]
    return {'id': qid, 'question': qtext, 'status': 'insufficient', 'answer': msg, 'short_answer': None, 'claims': [], 'citations': [], 'confidence': 0.0, 'coverage': 0.0, 'matched_terms': [], 'missing_terms': [], 'historical': False, 'uncertainties': _dedupe_uncertainties(unc), 'search_log': {'mode': 'empty_question', 'explicit_versions': [], 'history_intent': False, 'scope_files': None, 'searched_paragraphs': 0, 'skipped_inactive_paragraphs': 0, 'suppressed_duplicate_paragraphs': (ctx or {}).get('dup_para', 0), 'eligible_candidates': 0, 'top_candidates': []}, 'evidence_summary': [], 'missing_evidence': {'coverage': 0.0, 'threshold': TAU_INSUFFICIENT, 'query_terms': [], 'missing_terms': [], 'related_gaps': [], 'suggested_documents': suggested, 'candidate_documents_below_threshold': [], 'searched_documents': []}}, []


def build_index_summary(scan, index):
    indexed = []
    excluded = []
    for rec in scan['files']:
        if rec.get('searchable') and rec.get('authority') in ('active', 'superseded', 'draft'):
            indexed.append({'file': rec['path'], 'file_id': rec.get('id'), 'sha256': rec.get('sha256'), 'authority': rec.get('authority'), 'version_state': rec.get('version_state'), 'version': rec.get('version_label'), 'doc_group': rec.get('doc_group'), 'paragraphs': len(scan['paras'].get(rec['path'], [])), 'text_status': rec.get('text_status')})
            continue
        reason = 'not_searchable'
        if rec.get('duplicate_of'):
            reason = 'duplicate'
        elif rec.get('alias_only'):
            reason = 'alias'
        elif rec['permission'] == 'restricted':
            reason = 'restricted'
        elif rec.get('text_status') not in (None, 'ok', 'pending'):
            reason = str(rec.get('text_status'))
        excluded.append({'file': rec['path'], 'reason': reason, 'text_status': rec.get('text_status'), 'permission': rec.get('permission'), 'duplicate_of': rec.get('duplicate_of'), 'alias_of': rec.get('alias_of')})
    return {'query_mode': 'bm25_tf_heading_boost', 'indexed_files': indexed, 'excluded_files': excluded, 'indexed_files_count': len(indexed), 'indexed_paragraphs': len(index['paras']), 'vocabulary_terms': len(index['df']), 'fields': ['title', 'path', 'tags', 'paragraph_text', 'heading'], 'thresholds': {'tau_insufficient': TAU_INSUFFICIENT, 'tau_answered': TAU_ANSWERED, 'support_ratio': SUPPORT_RATIO}, 'excluded_duplicates': [r['path'] for r in scan['files'] if r.get('duplicate_of')], 'excluded_aliases': [r['path'] for r in scan['files'] if r.get('alias_only')], 'excluded_restricted': [r['path'] for r in scan['files'] if r['permission'] == 'restricted']}


def build_search_results(scan, questions, qresults, search_requests, all_cites):
    # Explicit search requests (or one derived search per question) are executed with the same routing as answers.
    index = build_index(scan)
    questions = questions or []
    q_by_id = {}
    q_by_text = {}
    for q in questions:
        q_by_id[q.get('id')] = q
        q_by_text.setdefault(q.get('question'), q.get('id'))
    reqs = []
    hit_cap = 5 if search_requests else 3
    if search_requests:
        for i, sr in enumerate(search_requests, 1):
            reqs.append({'id': str(sr.get('id') or ('s%d' % i)), 'query': sr.get('question') or '', 'scope': sr.get('scope'), 'top_k': sr.get('top_k'), 'source': 'search_request', 'question_id': None})
    else:
        for i, q in enumerate(questions, 1):
            reqs.append({'id': 's-' + str(q.get('id') or i), 'query': q.get('question') or '', 'scope': q.get('scope'), 'top_k': q.get('top_k'), 'source': 'question', 'question_id': q.get('id')})
    used_qids = set()
    seen_ids = set()
    entries = []
    for req in reqs:
        rid = req['id']
        if rid in seen_ids:
            k = 2
            while (rid + '-' + str(k)) in seen_ids:
                k += 1
            rid = rid + '-' + str(k)
        seen_ids.add(rid)
        qid = None
        cand_qid = req.get('question_id')
        if cand_qid is None:
            if req['id'] in q_by_id:
                cand_qid = req['id']
            elif req['query'] in q_by_text:
                cand_qid = q_by_text[req['query']]
        if cand_qid is not None and cand_qid in q_by_id and cand_qid not in used_qids:
            qid = cand_qid
            used_qids.add(qid)
        qtext = req['query']
        scope = req['scope']
        top_k = req['top_k']
        if qid is not None:
            qrec = q_by_id[qid]
            qtext = qrec.get('question') or ''
            scope = qrec.get('scope')
            top_k = qrec.get('top_k')
        try:
            top_k = int(top_k) if top_k else hit_cap
        except (TypeError, ValueError):
            top_k = hit_cap
        top_k = max(1, min(top_k, hit_cap))
        routed = route_search(qtext, scope, top_k, scan, index)
        qi = routed['qi']
        cov = coverage_report(index, qi, routed['candidates'])
        hits = []
        for rank, c in enumerate(routed['candidates'], 1):
            p = c['p']
            para = p['para']
            rec = index['files'][p['file']]
            quote, s0, s1 = best_sentence(para['text'], qi, index)
            hits.append({'rank': rank, 'file': p['file'], 'paragraph': para['i'], 'locator': _locator_of(para), 'version': rec.get('version_label'), 'version_state': rec.get('version_state'), 'doc_group': rec.get('doc_group'), 'authoritative': bool(rec.get('is_active')), 'historical': p['authority'] in ('superseded', 'draft'), 'sha256': rec.get('sha256'), 'quote': quote, 'char_start': s0, 'char_end': s1, 'match': 'exact_substring', 'score': c['score'], 'matched_terms': c['matched']})
        unc = list(routed['uncertainties'])
        if str(qtext or '').strip():
            for mg in match_gaps(qi, scan, index):
                g = mg['gap']
                code = gap_code(g['code'])
                lvl = 'high' if code in ('permission_restricted', 'scanned_no_text', 'encrypted_pdf') else 'medium'
                unc.append(gap_uncertainty(g, mg['overlap'], level=lvl))
            if not hits:
                unc.append({'code': 'no_search_hits', 'level': 'medium', 'message': 'no indexed passage matched the retrieval terms'})
        entries.append({'id': rid, 'query': qtext, 'question_id': qid, 'status': 'hits' if hits else 'no_match', 'mode': routed['mode'], 'explicit_versions': routed['explicit'], 'history_intent': bool(qi['history']), 'scope_files': sorted(routed['allowed_files']) if routed['allowed_files'] is not None else None, 'searched_paragraphs': routed['searched'], 'skipped_inactive_paragraphs': routed['skipped_inactive'], 'eligible_candidates': routed['all_count'], 'coverage': cov['coverage'], 'matched_terms': cov['matched_terms'], 'missing_terms': cov['missing_terms'], 'hit_count': len(hits), 'hits': hits, 'uncertainties': _dedupe_uncertainties(unc)})
    return {'source': 'search_requests' if search_requests else 'questions', 'requested': len(entries), 'entries': entries, 'counts': {'requests': len(entries), 'with_hits': sum(1 for e in entries if e['status'] == 'hits'), 'no_match': sum(1 for e in entries if e['status'] == 'no_match'), 'total_hits': sum(len(e['hits']) for e in entries)}}


def answer_question(qrec, index, scan, ctx, cite_state):
    qid = qrec['id']
    qtext = qrec['question']
    qi = analyze_query(qtext)
    zh = qi['zh']
    if not str(qtext or '').strip():
        return _empty_question_result(qid, qtext, scan, ctx)
    routed = route_search(qtext, qrec.get('scope'), qrec.get('top_k'), scan, index)
    uncertainties = list(routed['uncertainties'])
    allowed_files = routed['allowed_files']
    explicit = routed['explicit']
    mode = routed['mode']
    candidates = routed['candidates']
    searched = routed['searched']
    skipped_inactive = routed['skipped_inactive']
    all_count = routed['all_count']
    historical_used = routed['historical_used']
    cov = coverage_report(index, qi, candidates)
    coverage = cov['coverage']
    matched_terms = cov['matched_terms']
    missing_terms = cov['missing_terms']
    support = cov['support']
    matched_gaps = match_gaps(qi, scan, index)
    conflict = None
    if not candidates or coverage < TAU_INSUFFICIENT or not cov['core_matched']:
        status = 'insufficient'
    elif coverage < TAU_ANSWERED:
        status = 'partial'
    else:
        status = 'answered'
    if status in ('answered', 'partial'):
        conflict = detect_conflict(index, qi, support)
        if conflict is not None:
            status = 'conflict'
    claims = []
    cites = []
    short_answer = None
    answer = ''
    missing_evidence = None
    if status == 'insufficient':
        msg = 'No supporting evidence was found in the searched library for this question.'
        if zh:
            msg = '\u5728\u5df2\u68c0\u7d22\u7684\u77e5\u8bc6\u5e93\u8303\u56f4\u5185\u6ca1\u6709\u627e\u5230\u652f\u6301\u8be5\u95ee\u9898\u7684\u8bc1\u636e\u3002'
        if missing_terms:
            msg += (' Missing query terms: ' + ', '.join(missing_terms) + '.') if not zh else (' \u672a\u5339\u914d\u5230\u7684\u5173\u952e\u8bcd\uff1a' + ', '.join(missing_terms) + '\u3002')
        if coverage < TAU_INSUFFICIENT and candidates:
            msg += (' Best candidates only cover %.0f%% of the weighted query terms, below the sufficiency threshold.' % (coverage * 100)) if not zh else (' \u6700\u4f73\u5019\u9009\u6bb5\u843d\u4ec5\u8986\u76d6\u7ea6 %.0f%% \u7684\u52a0\u6743\u67e5\u8be2\u8bcd\uff0c\u4f4e\u4e8e\u5145\u5206\u6027\u9608\u503c\u3002' % (coverage * 100))
        related = []
        seen_gap = set()
        for mg in matched_gaps:
            g = mg['gap']
            related.append({'file': g['path'], 'code': gap_code(g['code']), 'overlap_terms': mg['overlap']})
            seen_gap.add(g['path'])
        suggested = [{'file': g['path'], 'code': gap_code(g['code']), 'action_hint': 'inspect or recover this listed source; it was not searchable (' + gap_code(g['code']) + ')'} for g in sorted([x for x in (scan.get('gaps') or []) if x['path'] not in seen_gap], key=lambda x: x['path'])[:5]]
        cand_docs = []
        seen_cand = set()
        for c in candidates[:3]:
            if c['file'] in seen_cand:
                continue
            seen_cand.add(c['file'])
            cand_docs.append({'file': c['file'], 'paragraph': c['i'], 'score': c['score'], 'matched_terms': c['matched'][:12]})
        if suggested:
            if zh:
                msg += ' 仍需核查的文档（已登记但无法检索内容）：' + '、'.join(x['file'] for x in suggested) + '。'
            else:
                msg += ' Documents that still need checking (listed but not searchable): ' + ', '.join(x['file'] for x in suggested) + '.'
        if cand_docs:
            if zh:
                msg += ' 低于阈值的候选段落：' + '、'.join(x['file'] + ' 第' + str(x['paragraph']) + '段' for x in cand_docs) + '。'
            else:
                msg += ' Weak candidate passages below threshold: ' + ', '.join(x['file'] + ' paragraph ' + str(x['paragraph']) for x in cand_docs) + '.'
        uncertainties.append({'code': 'insufficient_evidence', 'level': 'high', 'message': 'insufficient evidence in searchable documents: coverage %.2f' % coverage + ('; missing: ' + ', '.join(missing_terms) if missing_terms else ''), 'coverage': coverage, 'missing_terms': missing_terms})
        answer = msg
        searched_documents = sorted(p for p, r in index['files'].items() if r.get('searchable') and r.get('authority') in ('active', 'superseded', 'draft'))[:30]
        missing_evidence = {'coverage': coverage, 'threshold': TAU_INSUFFICIENT, 'query_terms': sorted(qi['tokens']), 'missing_terms': missing_terms, 'related_gaps': related, 'suggested_documents': suggested, 'candidate_documents_below_threshold': cand_docs, 'searched_documents': searched_documents}
    elif status == 'conflict':
        for e in conflict['entries']:
            claim_id = '%s-k%d' % (qid, len(claims) + 1)
            c = e['candidate']
            cite = make_citation(cite_state, qid, claim_id, index, c, qi, (e['quote'], e['s0'], e['s1']))
            cites.append(cite)
            claims.append({'claim_id': claim_id, 'text': e['quote'], 'basis': 'extract', 'stance': 'conflicting', 'file': c['file'], 'paragraph': c['i'], 'citations': [cite['id']]})
        parts = []
        for cf in conflict['conflicts']:
            if cf['kind'] == 'numeric_mismatch':
                s = '%s vs %s for "%s": %s = %s%s (p%s) vs %s = %s%s (p%s)' % (cf['left']['file'], cf['right']['file'], cf['key'], cf['left']['file'], cf['left']['value'], (' ' + cf['left']['unit']) if cf['left']['unit'] else '', cf['left']['paragraph'], cf['right']['file'], cf['right']['value'], (' ' + cf['right']['unit']) if cf['right']['unit'] else '', cf['right']['paragraph'])
            else:
                s = '%s vs %s: statements have opposite polarity' % (cf['left']['file'], cf['right']['file'])
            parts.append(s)
        summary = '; '.join(parts)
        if zh:
            answer = '\u68c0\u7d22\u5230\u7684\u6743\u5a01\u8d44\u6599\u4e92\u76f8\u77db\u76fe\uff0c\u672a\u4f5c\u88c1\u51b3\uff1a' + summary + '\u3002\u8bf7\u6838\u5bf9\u7248\u672c\u6216\u5b9e\u9a8c\u6761\u4ef6\u3002'
        else:
            answer = 'Authoritative sources disagree; no single value is asserted: ' + summary + '. Check version or experimental conditions.'
        answer = answer + ' ' + render_answer(claims)
        uncertainties.append({'code': 'evidence_conflict', 'level': 'high', 'message': 'conflicting statements across distinct documents: ' + summary, 'conflicts': conflict['conflicts']})
    else:
        evidence = select_evidence(support, qi, index)
        for c in evidence:
            claim_id = '%s-k%d' % (qid, len(claims) + 1)
            quote, s0, s1 = best_sentence(c['p']['para']['text'], qi, index)
            cite = make_citation(cite_state, qid, claim_id, index, c, qi, (quote, s0, s1))
            cites.append(cite)
            claims.append({'claim_id': claim_id, 'text': quote, 'basis': 'extract', 'file': c['file'], 'paragraph': c['i'], 'citations': [cite['id']]})
        short_answer = short_answer_from(claims, qi)
        if short_answer is None and claims:
            short_answer = claims[0]['text'][:200]
        answer = render_answer(claims)
        if status == 'partial':
            uncertainties.append({'code': 'partial_coverage', 'level': 'medium', 'message': 'only partial query coverage (%.2f); some query terms were not found in the supporting evidence: %s' % (coverage, ', '.join(missing_terms) if missing_terms else 'none'), 'coverage': coverage, 'missing_terms': missing_terms})
        if historical_used and claims:
            f = claims[0]['file']
            rec = index['files'].get(f)
            if rec and rec.get('superseded_by'):
                uncertainties.append({'code': 'newer_version_exists', 'level': 'medium', 'message': 'a newer version exists: %s supersedes the cited document' % rec['superseded_by'], 'file': f, 'superseded_by': rec['superseded_by']})
    for mg in matched_gaps:
        g = mg['gap']
        if status != 'insufficient' and not mg.get('strong'):
            continue
        code = gap_code(g['code'])
        if status == 'insufficient':
            lvl = 'high' if code in ('permission_restricted', 'scanned_no_text', 'encrypted_pdf') else 'medium'
        else:
            lvl = 'medium' if code in ('permission_restricted', 'scanned_no_text', 'encrypted_pdf', 'missing_file') else 'low'
        uncertainties.append(gap_uncertainty(g, mg['overlap'], level=lvl))
    if status == 'insufficient':
        matched_paths = set(mg['gap']['path'] for mg in matched_gaps)
        extra = [g for g in (scan.get('gaps') or []) if g['path'] not in matched_paths]
        for g in extra[:10]:
            code = gap_code(g['code'])
            u = gap_uncertainty(g, None, code_override=code, level='low')
            u['message'] = 'uninspected listed source (' + code + '); it could not be searched'
            uncertainties.append(u)
    if not scan.get('files'):
        uncertainties.append({'code': 'empty_library', 'level': 'high', 'message': 'no files were found under the library root'})
    uncertainties = _dedupe_uncertainties(uncertainties)
    confidence = confidence_for(status, coverage, historical_used, len(set(c['file'] for c in claims)))
    qres = {'id': qid, 'question': qtext, 'status': status, 'answer': answer, 'short_answer': short_answer, 'claims': claims, 'citations': [c['id'] for c in cites], 'confidence': confidence, 'coverage': coverage, 'matched_terms': matched_terms, 'missing_terms': missing_terms, 'historical': bool(historical_used or any(c['historical'] for c in cites)), 'evidence_summary': evidence_summary(cites), 'missing_evidence': missing_evidence, 'uncertainties': uncertainties, 'search_log': {'mode': mode, 'explicit_versions': explicit, 'history_intent': bool(qi['history']), 'scope_files': sorted(allowed_files) if allowed_files is not None else None, 'searched_paragraphs': searched, 'skipped_inactive_paragraphs': skipped_inactive, 'suppressed_duplicate_paragraphs': ctx.get('dup_para', 0), 'eligible_candidates': all_count, 'top_candidates': [{'file': c['file'], 'paragraph': c['i'], 'score': c['score'], 'matched_terms': c['matched'][:8], 'authority': c['p']['authority']} for c in candidates[:3]]}}
    return qres, cites


def answer_questions(scan, questions, ctx=None):
    ctx = dict(ctx or {})
    dup_para = 0
    for rec in scan['files']:
        if rec.get('duplicate_of') or rec.get('alias_of'):
            dup_para += len(scan['paras'].get(rec['path'], []))
    ctx['dup_para'] = dup_para
    index = build_index(scan)
    cite_state = {'n': 0}
    qresults = []
    all_cites = []
    for qrec in questions:
        try:
            qres, cites = answer_question(qrec, index, scan, ctx, cite_state)
        except Exception as exc:
            qres = {'id': qrec.get('id'), 'question': qrec.get('question'), 'status': 'insufficient', 'answer': 'question failed to process: %s: %s' % (type(exc).__name__, exc), 'short_answer': None, 'claims': [], 'citations': [], 'confidence': 0.0, 'coverage': 0.0, 'matched_terms': [], 'missing_terms': [], 'historical': False, 'evidence_summary': [], 'missing_evidence': None, 'uncertainties': [{'code': 'question_processing_error', 'level': 'high', 'message': '%s: %s' % (type(exc).__name__, exc)}], 'search_log': {}}
            cites = []
        qresults.append(qres)
        all_cites.extend(cites)
    return {'index': index, 'questions': qresults, 'citations': all_cites}
