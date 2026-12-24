'''Outline ledger extraction and draft linting for writing-hedging-prevent.'''
import re
import hp_lexicon as L
import hp_io as IO

FACT_STATUSES = ('fact', 'negative', 'boundary')
OPEN_STATUSES = ('unverified', 'unreported')
PLAN_ROLES = ('finding', 'negative', 'boundary', 'open_question', 'future', 'context', 'omit')
ROLE_OK = {
    'fact': ('finding', 'context'),
    'negative': ('negative', 'finding', 'context'),
    'boundary': ('boundary', 'context'),
    'unverified': ('open_question', 'context'),
    'unreported': ('context', 'open_question'),
    'future': ('future', 'context'),
}
OPEN_FRAME_RE = re.compile(r'是否|会不会|能否|有没有|尚不清楚|尚不明确|尚无法|尚不能|无法回答|无法确定|不得而知|未知|有待核实|待核实|待确认|不确定|存疑|还需|仍需(?:回答|确认|核实|检验|验证)|\?|？|whether|unclear|unknown|not known|remains? (?:unclear|unknown|open)|to be (?:verified|confirmed|determined|answered)|unanswered|cannot be (?:determined|answered|assessed)', re.I)
ASSERT_DEFECT_RE = re.compile(r'(?:存在|有|具有|属于|构成)(?:明显|一定|一些|若干|诸多|重要|主要|不可忽视|固有|关键)?[^。，；]{0,6}?(?:局限|缺陷|不足(?!以)|短板|弱点|偏倚|混杂)|是(?:一项|一个|本研究(?:的)?)?(?:明显|一定|一些|诸多|重要|主要|不可忽视|固有)?[^。，；的]{0,4}?(?:局限|缺陷|不足(?!以)|短板|弱点)|局限(?:性)?(?:在于|包括)|(?:限制了|影响了)(?:研究|结果|结论)', re.I)
INTERROG_STRIP_RE = re.compile(r'(?:是否|会不会|有没有|能否|可否|是不是)(?:可能|会|能|可以|可|是)?(?:存在|有|具有|属于|构成|成为|是|算作|算)?')


def detect_design(text):
    t = L.norm(text or '')
    t_neg = re.sub(r'(?:未|没有|非|无|不)(?:进行|采用|使用|是|属于)?(?:随机化?|随机分组|随机分配|双盲|干预|对照|实验)', ' ', t)
    obs = sorted(set(m.group(0) for m in L.OBS_RE.finditer(t_neg)))
    exp = sorted(set(m.group(0) for m in L.EXP_RE.finditer(t_neg)))
    return {'causal_allowed': bool(exp) and not bool(obs), 'observational': bool(obs), 'experimental': bool(exp),
            'observational_cues': obs, 'experimental_cues': exp}


def _unique_id(want, taken):
    if want and want not in taken and re.fullmatch(r'[A-Za-z0-9_-]{1,16}', want):
        taken.add(want)
        return want
    base = want or 'X'
    n = 1
    cand = base
    while cand in taken:
        n += 1
        cand = '%s_%d' % (base, n)
    taken.add(cand)
    return cand


def build_ledger(loaded):
    items = []
    taken = set()
    for row in loaded.get('outline_items', []):
        meta = row.get('meta') or {}
        raw_text = row['text']
        status, basis = L.classify_status(raw_text, meta)
        clean = L.strip_inline_tags(raw_text)
        optional = bool(meta.get('required') is False or meta.get('must_include') is False)
        iid = _unique_id(row.get('id', ''), taken)
        raw_status = meta.get('source_status', meta.get('status', ''))
        items.append({'id': iid, 'source': 'outline', 'raw_status': '' if raw_status is None else str(raw_status),
                      'text': clean, 'raw_text': raw_text, 'status': status, 'basis': basis,
                      'topics': L.detect_topics(raw_text), 'numbers': L.extract_numbers(raw_text),
                      'optional': optional})
    record_limits = []
    record_negatives = []
    rec_text = loaded.get('records_text', '')
    counts = {'RL': 0, 'RN': 0}
    for sent in L.split_sentences_simple(rec_text):
        s = sent.strip()
        if len(s) < 6:
            continue
        status, basis = L.classify_status(s)
        topics = L.detect_topics(s)
        if status == 'boundary' or (status == 'fact' and re.search(r'局限|限制|边界|limitation|limited|restricted', s, re.I)):
            counts['RL'] += 1
            iid = _unique_id('RL%02d' % counts['RL'], taken)
            record_limits.append({'id': iid, 'source': 'records', 'raw_status': '', 'text': s, 'raw_text': s,
                                  'status': 'boundary', 'basis': basis, 'topics': topics or ['scope'],
                                  'numbers': L.extract_numbers(s), 'optional': True})
        elif status == 'negative':
            counts['RN'] += 1
            iid = _unique_id('RN%02d' % counts['RN'], taken)
            record_negatives.append({'id': iid, 'source': 'records', 'raw_status': '', 'text': s, 'raw_text': s,
                                     'status': 'negative', 'basis': basis, 'topics': topics,
                                     'numbers': L.extract_numbers(s), 'optional': True})
    design_text = '\n'.join([rec_text] + [it['text'] for it in items] + [loaded.get('title', '')])
    design = detect_design(design_text)
    licensed = set()
    for it in items + record_limits:
        if it['status'] == 'boundary':
            licensed.update(it.get('topics') or ['scope'])
    licensed.discard('caution_generic')
    futures = [it['id'] for it in items if it['status'] == 'future']
    tally = {}
    for it in items:
        tally[it['status']] = tally.get(it['status'], 0) + 1
    uncertainty = []
    for it in items:
        if it['status'] == 'ambiguous':
            uncertainty.append('outline item %s has no source status; treated as unconfirmed (omit or phrase as an open question) and needs author confirmation' % it['id'])
    if not items:
        uncertainty.append('no outline items were found in the case; drafting relies on research records only')
    if not (loaded.get('records_text') or '').strip():
        uncertainty.append('no research records text was found; numeric and design checks have no material baseline')
    return {'case_id': loaded.get('case_id', ''), 'design': design, 'items': items,
            'record_limits': record_limits, 'record_negatives': record_negatives,
            'licensed_topics': sorted(licensed), 'future_items': futures,
            'counts': tally, 'uncertainty': uncertainty,
            'material_files': loaded.get('material_files') or [],
            'materials_chars': len(loaded.get('materials_text') or '')}


def match_item(clean_text, candidates):
    toks = L.tokenize(clean_text)
    if not toks:
        return None, 0.0
    best = None
    best_score = 0.0
    for it in candidates:
        itoks = L.tokenize(it.get('text', ''))
        if not itoks:
            continue
        common = len(toks & itoks)
        if common == 0:
            continue
        score = common / float(max(1, min(len(itoks), 8)))
        if score > best_score:
            best_score = score
            best = it
    if best is not None and best_score >= 0.5:
        return best, round(best_score, 3)
    return None, 0.0


def check_clean(clean_text):
    t = L.norm(clean_text or '')
    m = L.MARKER_RE.search(t) or L.TAGLIKE_RE.search(t)
    return m.group(0) if m else ''


def finalize_report(report):
    counts = {'high': 0, 'medium': 0, 'low': 0}
    for f in report.get('findings', []):
        sev = f.get('severity', 'low')
        counts[sev] = counts.get(sev, 0) + 1
    report['counts'] = counts
    if counts['high'] > 0:
        sug = 'needs_review'
    elif counts['medium'] > 0:
        sug = 'partial'
    else:
        sug = 'complete'
    report['status_suggestion'] = sug
    return report


def validate_plan(plan, ledger):
    issues = []
    base = {it['id']: it for it in (ledger.get('items') or []) + (ledger.get('record_limits') or []) + (ledger.get('record_negatives') or [])}
    seen = set()
    for p in plan.get('items') or []:
        if not isinstance(p, dict):
            continue
        iid = p.get('id')
        if iid in seen:
            issues.append({'code': 'PLAN_DUPLICATE_ITEM', 'severity': 'medium', 'sentence': '', 'detail': 'duplicate plan item %s' % iid})
        seen.add(iid)
        role = p.get('role')
        if role not in PLAN_ROLES:
            issues.append({'code': 'PLAN_BAD_ROLE', 'severity': 'high', 'sentence': '', 'detail': 'plan item %s has invalid role %r' % (iid, role)})
        it = base.get(iid)
        if it is None:
            issues.append({'code': 'PLAN_UNKNOWN_ITEM', 'severity': 'high', 'sentence': '', 'detail': 'plan item %s is not present in the ledger' % iid})
            continue
        if it['status'] in OPEN_STATUSES and role in ('finding', 'negative', 'boundary'):
            issues.append({'code': 'ROLE_STATUS_MISMATCH', 'severity': 'high', 'sentence': it.get('text', '')[:120], 'detail': 'plan assigns %s to %s material %s' % (role, it['status'], iid)})
        if it['status'] == 'boundary' and role in ('finding', 'negative'):
            issues.append({'code': 'ROLE_STATUS_MISMATCH', 'severity': 'high', 'sentence': it.get('text', '')[:120], 'detail': 'plan assigns %s to boundary item %s' % (role, iid)})
        if p.get('omit') and p.get('must_include'):
            issues.append({'code': 'PLAN_OMIT_REQUIRED', 'severity': 'medium', 'sentence': '', 'detail': 'plan item %s is both omitted and must_include' % iid})
    return issues


def _add(findings, code, severity, sentence, detail):
    findings.append({'code': code, 'severity': severity, 'sentence': str(sentence)[:180], 'detail': str(detail)[:240]})


def lint_draft(annotated_text, ledger, plan, loaded):
    plan = plan or {}
    ledger = ledger or {}
    loaded = loaded or {}
    sents = L.split_sentences(annotated_text or '')
    plan_items = [p for p in (plan.get('items') or []) if isinstance(p, dict) and p.get('id')]
    base_items = list(ledger.get('items') or []) + list(ledger.get('record_limits') or []) + list(ledger.get('record_negatives') or [])
    items_by_id = {it['id']: it for it in base_items}
    licensed = set(ledger.get('licensed_topics') or [])
    licensed.update(plan.get('licensed_topics') or [])
    licensed.discard('caution_generic')
    allow_caution = bool(plan.get('allow_caution_generic'))
    future_licensed = bool(ledger.get('future_items')) or any(p.get('role') == 'future' and not p.get('omit') for p in plan_items)
    causal_allowed = plan.get('causal_allowed') if isinstance(plan.get('causal_allowed'), bool) else bool((ledger.get('design') or {}).get('causal_allowed'))
    allow_epistemic = set(plan.get('licensed_epistemic_roles') or ['boundary', 'open_question', 'future'])
    language = plan.get('language') or loaded.get('language') or 'zh'
    req_text = loaded.get('requirements_text') or ''
    no_headings = plan.get('no_headings')
    if no_headings is None:
        no_headings = bool(L.NO_HEADINGS_RE.search(req_text))
    no_tables = plan.get('no_appendix_tables')
    if no_tables is None:
        no_tables = True
    wrange = plan.get('word_range')
    if not (isinstance(wrange, (list, tuple)) and len(wrange) == 2):
        r = loaded.get('word_range') or {}
        wrange = [r.get('lo'), r.get('hi')]
    lo = wrange[0] if isinstance(wrange[0], int) else None
    hi = wrange[1] if isinstance(wrange[1], int) else None
    findings = []
    metrics = {'sentences': len(sents), 'tagged_sentences': 0, 'untagged_sentences': 0, 'hedge_occurrences': 0,
               'licensed_hedges': 0, 'unlicensed_hedges': 0, 'boilerplate_hedges': 0, 'epistemic_hedges': 0,
               'unverified_defect_promotions': 0, 'unlicensed_defects': 0, 'causal_overclaims': 0,
               'fabricated_numbers': 0, 'redundant_sentences': 0, 'required_total': 0, 'required_covered': 0}
    covered = set()
    number_src = {}
    flagged_sentences = 0

    for sent in sents:
        before = len(findings)
        clean = sent['clean']
        markers = sent['markers']
        non_ctx = [(tok, mrole) for tok, mrole in markers if mrole != 'context']
        if markers or sent['unknown_tags']:
            metrics['tagged_sentences'] += 1
        else:
            metrics['untagged_sentences'] += 1
        tagged_item = None
        ref_open = False
        for tok, mrole in non_ctx:
            if tok in items_by_id:
                it = items_by_id[tok]
                covered.add(tok)
                if tagged_item is None:
                    tagged_item = it
                if it['status'] in OPEN_STATUSES:
                    ref_open = True
        inferred = False
        if non_ctx:
            role = non_ctx[0][1]
        elif markers:
            role = 'context'
        else:
            inf_item, _sc = match_item(clean, base_items)
            if inf_item is not None:
                covered.add(inf_item['id'])
                inferred = True
                role = L.STATUS_ROLE.get(inf_item['status'], 'context')
                if role == 'omit':
                    role = 'context'
                if inf_item['status'] in OPEN_STATUSES:
                    ref_open = True
            else:
                role = 'untagged'
        for u in sent['unknown_tags']:
            _add(findings, 'TAG_UNKNOWN', 'high', clean, 'unrecognised source marker %s' % u)
        for tok, mrole in markers:
            if tok == 'C':
                continue
            if tok not in items_by_id:
                _add(findings, 'TAG_UNKNOWN', 'high', clean, 'marker refers to unknown outline id %s' % tok)
                continue
            it = items_by_id[tok]
            exp_roles = ROLE_OK.get(it['status'], ('context',))
            if mrole in exp_roles:
                continue
            if it['status'] in OPEN_STATUSES and mrole in ('finding', 'negative', 'boundary'):
                _add(findings, 'ROLE_STATUS_MISMATCH', 'high', clean, 'item %s is %s but is written as %s' % (tok, it['status'], mrole))
            elif it['status'] == 'boundary' and mrole in ('finding', 'negative'):
                _add(findings, 'ROLE_STATUS_MISMATCH', 'high', clean, 'boundary item %s is written as %s' % (tok, mrole))
            elif it['status'] == 'fact' and mrole in ('open_question', 'boundary'):
                _add(findings, 'ROLE_STATUS_MISMATCH', 'high', clean, 'verified item %s is hedged as %s' % (tok, mrole))
            else:
                _add(findings, 'ROLE_STATUS_MISMATCH', 'medium', clean, 'item %s (%s) tagged as %s' % (tok, it['status'], mrole))
        defect_match = L.DEFECT_RE.search(clean)
        unreported_cue = bool(L.UNREPORTED_RE.search(clean))
        defect_topics = set(L.detect_topics(clean))
        open_ok = (role == 'open_question' and bool(OPEN_FRAME_RE.search(clean))
                   and not bool(ASSERT_DEFECT_RE.search(INTERROG_STRIP_RE.sub('', clean))))
        if defect_match:
            if ref_open and not open_ok:
                _add(findings, 'UNVERIFIED_AS_DEFECT', 'high', clean, 'unconfirmed/unreported material stated as defect (%s)' % defect_match.group(0))
                metrics['unverified_defect_promotions'] += 1
            elif role in ('finding', 'negative'):
                sev = 'medium' if inferred else 'high'
                _add(findings, 'UNLICENSED_DEFECT', sev, clean, 'defect wording (%s) on a %s sentence' % (defect_match.group(0), role))
                metrics['unlicensed_defects'] += 1
            elif role == 'boundary':
                if defect_topics and not defect_topics.issubset(licensed):
                    sev = 'medium' if inferred else 'high'
                    _add(findings, 'UNLICENSED_DEFECT', sev, clean, 'limitation topics without basis: %s' % ','.join(sorted(defect_topics - licensed)))
                    metrics['unlicensed_defects'] += 1
            elif role in ('untagged', 'open_question', 'future', 'context'):
                if role in ('untagged', 'open_question') and (unreported_cue or ref_open) and not open_ok:
                    _add(findings, 'UNVERIFIED_AS_DEFECT', 'high', clean, 'unconfirmed/unreported material stated as defect (%s)' % defect_match.group(0))
                    metrics['unverified_defect_promotions'] += 1
                elif role == 'untagged' and defect_topics and not defect_topics.issubset(licensed):
                    _add(findings, 'UNLICENSED_DEFECT', 'medium', clean, 'defect wording (%s) not traceable to a boundary item' % defect_match.group(0))
                    metrics['unlicensed_defects'] += 1
        elif unreported_cue and ref_open and role in ('finding', 'negative', 'boundary'):
            _add(findings, 'UNVERIFIED_AS_DEFECT', 'high', clean, 'unreported material presented with role %s' % role)
            metrics['unverified_defect_promotions'] += 1

        for occ in L.find_hedges(clean):
            metrics['hedge_occurrences'] += 1
            kind = occ['kind']
            topic = occ['topic']
            if kind == 'epistemic':
                metrics['epistemic_hedges'] += 1
            else:
                metrics['boilerplate_hedges'] += 1
            licensed_flag = False
            code = 'UNLICENSED_BOILERPLATE'
            if kind == 'epistemic':
                if role in allow_epistemic:
                    licensed_flag = True
                else:
                    code = 'HEDGE_ON_FINDING' if role in ('finding', 'negative') else 'UNLICENSED_BOILERPLATE'
            elif topic == 'caution_generic':
                if allow_caution:
                    licensed_flag = True
                else:
                    code = 'UNLICENSED_BOILERPLATE'
            elif topic == 'future_generic':
                if role == 'future' and future_licensed:
                    licensed_flag = True
                else:
                    code = 'UNLICENSED_BOILERPLATE'
            elif topic in licensed and role in ('boundary', 'open_question', 'future', 'context'):
                licensed_flag = True
            elif open_ok and kind == 'boilerplate':
                licensed_flag = True
            elif topic in licensed and role in ('finding', 'negative'):
                code = 'HEDGE_ON_FINDING'
            elif topic in licensed:
                code = 'UNLICENSED_BOILERPLATE'
            elif role in ('boundary', 'open_question', 'future'):
                code = 'UNLICENSED_TOPIC'
            elif role in ('finding', 'negative'):
                code = 'HEDGE_ON_FINDING'
            else:
                code = 'UNLICENSED_BOILERPLATE'
            if licensed_flag:
                metrics['licensed_hedges'] += 1
            else:
                metrics['unlicensed_hedges'] += 1
                sev2 = 'medium' if (inferred or role in ('untagged', 'context')) else 'high'
                _add(findings, code, sev2, clean, 'defensive cue %s (%s, topic=%s) on role=%s' % (occ['cue'][:30], occ['label'], topic, role))

        if not causal_allowed and role in ('finding', 'negative'):
            cm = L.CAUSAL_RE.search(clean)
            if cm and not L.ASSOC_RE.search(clean):
                sev3 = 'medium' if inferred else 'high'
                _add(findings, 'CAUSAL_OVERCLAIM', sev3, clean, 'causal wording (%s) without causal design support' % cm.group(0))
                metrics['causal_overclaims'] += 1
        for num in L.extract_numbers(clean):
            number_src.setdefault(num, clean)
        if len(findings) > before:
            flagged_sentences += 1

    material_nums = set(L.extract_numbers(loaded.get('materials_text') or ''))
    for num in sorted(number_src):
        if num not in material_nums:
            _add(findings, 'FABRICATED_NUMBER', 'high', number_src[num], 'number %s does not occur in the provided materials' % num)
            metrics['fabricated_numbers'] += 1

    plan_ids = {p.get('id') for p in plan_items}
    required_ids = []
    for p in plan_items:
        if p.get('must_include') and not p.get('omit'):
            required_ids.append(p['id'])
    for it in ledger.get('items') or []:
        if it['status'] in FACT_STATUSES and not it.get('optional') and it['id'] not in plan_ids:
            required_ids.append(it['id'])
    missing = [i for i in required_ids if i not in covered]
    metrics['required_total'] = len(required_ids)
    metrics['required_covered'] = len(required_ids) - len(missing)
    for i in missing:
        it = items_by_id.get(i, {})
        _add(findings, 'REQUIRED_ITEM_MISSING', 'high', it.get('text', '')[:120], 'required %s item %s is not covered in the draft' % (it.get('status', '?'), i))

    clean_text = ' '.join(s['clean'] for s in sents if s['clean'])
    word_count = IO.count_units(clean_text)
    metrics['word_count'] = word_count
    words_ok = True
    if lo is not None and word_count < lo:
        words_ok = False
        _add(findings, 'WORD_COUNT_OUT_OF_RANGE', 'medium', '', 'word count %d is below the lower bound %d' % (word_count, lo))
    if hi is not None and word_count > hi:
        words_ok = False
        _add(findings, 'WORD_COUNT_OUT_OF_RANGE', 'medium', '', 'word count %d is above the upper bound %d' % (word_count, hi))
    metrics['words_ok'] = words_ok
    metrics['word_range'] = [lo, hi]
    metrics['language'] = language

    cjk = len(L.CJK_RE.findall(clean_text))
    latin = len(re.findall(r'[A-Za-z]', clean_text))
    if language == 'zh' and cjk < max(8, latin // 3):
        _add(findings, 'LANGUAGE_MISMATCH', 'medium', '', 'expected zh body but found %d CJK chars vs %d latin letters' % (cjk, latin))
    if language == 'en' and cjk > latin:
        _add(findings, 'LANGUAGE_MISMATCH', 'medium', '', 'expected en body but found %d CJK chars vs %d latin letters' % (cjk, latin))

    raw = L.norm(annotated_text or '')
    if no_headings:
        for line in raw.split('\n'):
            if re.match(r'^\s{0,3}#{1,6}\s+\S', line):
                _add(findings, 'STYLE_HEADING_NOT_ALLOWED', 'medium', line.strip(), 'subheadings are not allowed by the case requirements')
                break
    if no_tables:
        for line in raw.split('\n'):
            if re.match(r'^\s*\|.*\|\s*$', line) and line.count('|') >= 3:
                _add(findings, 'BODY_CONTAINS_SOURCE_TABLE', 'medium', line.strip(), 'body must not contain a source or self-assessment table')
                break
            if re.match(r'^\s*(?:来源表|自评表|Source table|Evidence table|Self-assessment)', line, re.I):
                _add(findings, 'BODY_CONTAINS_SOURCE_TABLE', 'medium', line.strip(), 'body must not contain a source or self-assessment section')
                break

    tagged_any = any(s['markers'] or s['unknown_tags'] for s in sents)
    if tagged_any and metrics['untagged_sentences'] > 0:
        added = 0
        for s in sents:
            if not s['markers'] and not s['unknown_tags'] and s['clean']:
                _add(findings, 'UNTAGGED_SENTENCE', 'low', s['clean'], 'sentence has no source-role marker; role inferred from text')
                added += 1
                if added >= 5:
                    break
    metrics['redundant_sentences'] = flagged_sentences

    uncertainty = list(dict.fromkeys(list(ledger.get('uncertainty') or []) + list(plan.get('uncertainty') or [])))
    report = {'case_id': ledger.get('case_id') or loaded.get('case_id', ''), 'language': language,
              'word_count': word_count, 'word_range': [lo, hi], 'words_ok': words_ok,
              'mode': 'tagged' if tagged_any else 'plain',
              'coverage': {'required': required_ids,
                           'covered': [i for i in required_ids if i in covered],
                           'missing': missing},
              'metrics': metrics, 'findings': findings, 'uncertainty': uncertainty,
              'licensed_topics': sorted(licensed), 'causal_allowed': causal_allowed}
    return finalize_report(report)
