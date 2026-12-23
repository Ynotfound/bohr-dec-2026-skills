"""Explainable topic scoring and date filters for patents and literature."""
import re
import unicodedata

from sp_numbers import normalize_number
from sp_legal import parse_date

STOPWORDS = set('''
a an the of and or for in on with to by from is are was were be been being as at
that this these those it its into than then such via using used use can may also
not no but if while when where which who whom whose have has had do does did so
more most other others per among between within without over under about across
during before after above below up down out off again further once here there all
any both each few some only own same too very just should now
'''.split())

CJK_RUN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]+')
WORD_RE = re.compile(r'[a-z0-9]+')

FIELD_WEIGHTS_PATENT = [('title', 3.0), ('keywords', 2.5), ('abstract', 2.0), ('claims', 1.2), ('text', 1.0)]
FIELD_WEIGHTS_LITERATURE = [('title', 3.0), ('keywords', 2.5), ('abstract', 2.0), ('text', 1.0)]
LEGAL_SUFFIXES = {'inc', 'incorporated', 'ltd', 'limited', 'llc', 'co', 'corp', 'corporation',
                  'company', 'gmbh', 'ag', 'kg', 'kk', 'sa', 'sas', 'bv', 'nv', 'plc', 'pte', 'lp', 'llp'}
CN_SUFFIXES = ('股份有限公司', '有限责任公司', '有限公司', '公司')


def normalize_text(text):
    s = unicodedata.normalize('NFKC', str(text or '')).casefold()
    s = re.sub(r'[\-_/.,;:!?()\[\]{}<>"\'`~@#$%^&*+=|\\]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def stem(token):
    t = token
    if len(t) > 4 and t.endswith('ies'):
        return t[:-3] + 'y'
    if len(t) > 4 and t.endswith(('ses', 'xes', 'zes', 'ches', 'shes')):
        return t[:-2]
    if len(t) > 3 and t.endswith('s') and not t.endswith('ss'):
        t = t[:-1]
    if len(t) > 5 and t.endswith('ing'):
        return t[:-3]
    if len(t) > 4 and t.endswith('ed'):
        return t[:-2]
    return t


def tokens_of(text):
    norm = normalize_text(text)
    out = set()
    for tok in WORD_RE.findall(norm):
        out.add(stem(tok))
    for run in CJK_RUN.findall(norm):
        if len(run) == 1:
            out.add(run)
        else:
            for i in range(len(run) - 1):
                out.add(run[i:i + 2])
    return out, norm


def parse_terms(terms):
    parsed = []
    for term in terms or []:
        if not isinstance(term, str):
            term = str(term)
        norm = normalize_text(term)
        if not norm:
            continue
        toks = []
        for tok in WORD_RE.findall(norm):
            if tok in STOPWORDS:
                continue
            st = stem(tok)
            if st not in toks:
                toks.append(st)
        for run in CJK_RUN.findall(norm):
            grams = [run] if len(run) == 1 else [run[i:i + 2] for i in range(len(run) - 1)]
            for g in grams:
                if g not in toks:
                    toks.append(g)
        if toks:
            parsed.append({'raw': term, 'norm': norm, 'tokens': toks})
    return parsed


def derive_terms(text):
    norm = normalize_text(text)
    terms = []
    seen = set()
    for tok in WORD_RE.findall(norm):
        if tok in STOPWORDS or len(tok) < 2:
            continue
        if tok not in seen:
            seen.add(tok)
            terms.append(tok)
        if len(terms) >= 16:
            return terms
    for run in CJK_RUN.findall(norm):
        grams = [run] if len(run) <= 4 else [run[i:i + 2] for i in range(len(run) - 1)]
        for g in grams:
            if g not in seen:
                seen.add(g)
                terms.append(g)
            if len(terms) >= 16:
                return terms
    return terms


def build_fields(record):
    fields = record.get('fields') if isinstance(record.get('fields'), dict) else {}

    def as_text(v):
        if v is None:
            return ''
        if isinstance(v, (list, tuple)):
            return ' '.join(str(x) for x in v if x is not None)
        return str(v)

    claims_parts = []
    if fields.get('claims_text'):
        claims_parts.append(as_text(fields.get('claims_text')))
    for cv in record.get('claim_versions') or []:
        if isinstance(cv, dict) and cv.get('text'):
            claims_parts.append(str(cv.get('text')))
    raw_fields = {
        'title': as_text(fields.get('title')),
        'keywords': as_text(fields.get('keywords')),
        'abstract': as_text(fields.get('abstract')),
        'claims': ' '.join(claims_parts),
        'text': as_text(fields.get('text')) or as_text(fields.get('description')),
    }
    weights = FIELD_WEIGHTS_PATENT if record.get('kind') == 'patent' else FIELD_WEIGHTS_LITERATURE
    order = [name for name, _ in weights]
    out = {}
    for name in order:
        toks, norm = tokens_of(raw_fields.get(name, ''))
        out[name] = {'tokens': toks, 'norm': norm, 'present': bool(raw_fields.get(name, '').strip())}
    return out, dict(weights), order


def term_field_match(term, f):
    if not f or not f['norm']:
        return 0.0, False
    toks = term['tokens']
    if not toks:
        return 0.0, False
    matched = sum(1 for t in toks if t in f['tokens'])
    coverage = matched / len(toks)
    norm = term['norm']
    if len(toks) == 1 and ' ' not in norm and not CJK_RUN.search(norm):
        phrase = coverage >= 1.0
    else:
        phrase = norm in f['norm']
    return coverage, phrase


def normalize_class(code):
    s = unicodedata.normalize('NFKC', str(code or '')).upper()
    return re.sub(r'[^A-Z0-9/]', '', s)


def class_match(q, r):
    if not q or not r:
        return 0.0, None
    if q == r:
        return 2.0, 'exact'
    q_sec, r_sec = q.split('/')[0], r.split('/')[0]
    if q_sec == r_sec:
        if '/' in q and '/' in r and (r.startswith(q) or q.startswith(r)):
            return 0.8, 'subgroup_prefix'
        return 0.5, 'same_group'
    if q_sec and r_sec and (r_sec.startswith(q_sec) or q_sec.startswith(r_sec)):
        return 0.4, 'subclass_prefix'
    if len(q) >= 4 and len(r) >= 4 and q[:4] == r[:4]:
        return 0.25, 'same_subclass'
    return 0.0, None


def normalize_name(text):
    s = unicodedata.normalize('NFKC', str(text or '')).casefold()
    s = re.sub(r'[^0-9a-z\u3400-\u4dbf\u4e00-\u9fff]+', ' ', s)
    parts = []
    for p in s.split():
        for suf in CN_SUFFIXES:
            if p.endswith(suf) and len(p) > len(suf):
                p = p[:-len(suf)]
        if p and p not in LEGAL_SUFFIXES:
            parts.append(p)
    return ' '.join(parts)


def name_match(q, r):
    qn, rn = normalize_name(q), normalize_name(r)
    if not qn or not rn:
        return 0.0, None
    if qn == rn:
        return 1.5, 'exact'
    qt, rt = set(qn.split()), set(rn.split())
    if qt and rt and (qt <= rt or rt <= qt):
        return 0.75, 'token_subset'
    return 0.0, None


def citation_keys(values):
    keys = set()
    for v in values or []:
        if isinstance(v, dict):
            v = v.get('value') or v.get('number') or ''
        n = normalize_number(v)
        if n.get('base_key'):
            keys.add(n['base_key'])
    return keys


def score_topic(record, query, terms, seed_keys):
    fields, weights, order = build_fields(record)
    detail = []
    total_kw = 0.0
    for term in terms:
        best = (0.0, None, 0.0, False)
        for name in order:
            cov, phrase = term_field_match(term, fields.get(name))
            if cov <= 0 and not phrase:
                continue
            val = weights[name] * cov + (0.5 if phrase else 0.0)
            if val > best[0]:
                best = (val, name, cov, phrase)
        if best[0] > 0:
            total_kw += best[0]
            detail.append({'term': term['raw'], 'field': best[1], 'coverage': round(best[2], 3),
                           'phrase': bool(best[3]), 'points': round(best[0], 3)})
    kw_score = round(total_kw / max(1, len(terms)), 3) if terms else 0.0
    rec_fields = record.get('fields') if isinstance(record.get('fields'), dict) else {}
    rec_classes = []
    for c in (rec_fields.get('ipc_cpc') or record.get('ipc_cpc') or []):
        nc = normalize_class(c)
        if nc:
            rec_classes.append((str(c), nc))
    cls_details = []
    cls_total = 0.0
    for qc_raw in query.get('ipc_cpc') or []:
        qc = normalize_class(qc_raw)
        if not qc:
            continue
        best = (0.0, None, None)
        for rc_raw, rc in rec_classes:
            pts, lvl = class_match(qc, rc)
            if pts > best[0]:
                best = (pts, lvl, rc_raw)
        if best[0] > 0:
            cls_total += best[0]
            cls_details.append({'query_code': str(qc_raw), 'record_code': best[2],
                                'level': best[1], 'points': best[0]})
    cls_score = round(min(3.0, cls_total), 3)
    rec_apps = [str(a) for a in (rec_fields.get('applicants') or record.get('applicants') or [])]
    app_details = []
    app_total = 0.0
    for qa in query.get('applicants') or []:
        best = (0.0, None, None)
        for ra in rec_apps:
            pts, lvl = name_match(qa, ra)
            if pts > best[0]:
                best = (pts, lvl, ra)
        if best[0] > 0:
            app_total += best[0]
            app_details.append({'query_applicant': str(qa), 'record_applicant': best[2],
                                'level': best[1], 'points': best[0]})
    app_score = round(min(2.0, app_total), 3)
    rec_cit = citation_keys(rec_fields.get('citations') or record.get('citations'))
    cit_details = []
    cit_total = 0.0
    for sk in sorted(seed_keys):
        if sk in rec_cit:
            cit_total += 1.0
            cit_details.append({'seed_base_key': sk, 'points': 1.0})
    cit_score = round(min(2.0, cit_total), 3)
    total = round(kw_score + cls_score + app_score + cit_score, 3)
    flags = []
    if not fields.get('title', {}).get('present') or not fields.get('abstract', {}).get('present'):
        flags.append('U-METADATA-MISSING')
    basis = {'keyword_score': kw_score, 'classification_score': cls_score,
             'applicant_score': app_score, 'citation_score': cit_score,
             'keyword_matches': detail, 'classification_matches': cls_details,
             'applicant_matches': app_details, 'citation_matches': cit_details}
    return {'score': total, 'basis': basis, 'flags': flags, 'terms_used': [t['raw'] for t in terms]}


def record_date(record, query):
    fields = record.get('fields') if isinstance(record.get('fields'), dict) else {}
    if record.get('kind') == 'literature':
        y = fields.get('year')
        if y not in (None, ''):
            iso, partial = parse_date(str(y)[:4])
            if iso:
                return iso, 'year', partial
        for k in ('publication_date', 'date'):
            if fields.get(k) not in (None, ''):
                iso, partial = parse_date(fields.get(k))
                if iso:
                    return iso, k, partial
        return None, None, False
    preferred = query.get('date_field') or 'priority_date'
    order = [preferred] + [k for k in ('priority_date', 'filing_date', 'publication_date', 'grant_date')
                           if k != preferred]
    for k in order:
        if fields.get(k) not in (None, ''):
            iso, partial = parse_date(fields.get(k))
            if iso:
                return iso, k, partial
    return None, None, False


def check_date_range(record, query):
    dfrom = query.get('date_from')
    dto = query.get('date_to')
    if not dfrom and not dto:
        return 'no_filter', None
    iso_from, _ = parse_date(dfrom) if dfrom else (None, False)
    iso_to, _ = parse_date(dto) if dto else (None, False)
    iso, fieldname, partial = record_date(record, query)
    info = {'date_used': iso, 'date_field': fieldname, 'date_from': iso_from,
            'date_to': iso_to, 'partial_date': partial}
    if iso is None:
        return 'missing', info
    if iso_from and iso < iso_from:
        return 'out', info
    if iso_to and iso > iso_to:
        return 'out', info
    return 'in', info
