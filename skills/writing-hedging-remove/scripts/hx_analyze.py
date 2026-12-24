# Decision engine for writing-hedging-remove: protections, hedges, minimal edits.
# Standard library only; offline; deterministic.
import re
import hx_lexicon as LX
import hx_text as TX
from hx_case import parse_records, parse_editorial

PROTECT_TAGS = ('negative_result', 'limitation_design', 'recommendation')


def find_hits(text, rules):
    hits = []
    for rid, pat in rules:
        for m in re.finditer(pat, text, LX.I):
            hits.append((rid, m.start(), m.end(), m.group(0)))
    hits.sort(key=lambda x: (x[1], x[2], x[0]))
    return hits


def find_trim_candidates(text):
    quoted = TX.extract_quoted_spans(text)
    out = []
    for rid, pat, rep in LX.TRIM_RULES:
        for m in re.finditer(pat, text, LX.I):
            a, b = m.start(), m.end()
            if any(qa <= a < qb for qa, qb, _ in quoted):
                continue
            rep_val = m.expand(rep) if '\\' in rep else rep
            out.append({'rule': rid, 'start': a, 'end': b, 'removed': m.group(0), 'rep': rep_val})
    out.sort(key=lambda x: (x['start'], x['end'], x['rule']))
    kept = []
    last_end = -1
    for c in out:
        if c['start'] < last_end:
            continue
        kept.append(c)
        last_end = c['end']
    return kept


def _cleanup_spacing(s):
    s = re.sub(r'[ \t]{2,}', ' ', s)
    s = re.sub(r'[ \t]+([,.;:!?，。；：！？])', r'\1', s)
    return s


def apply_trims(text, candidates):
    if not candidates:
        return text
    out = text
    for c in sorted(candidates, key=lambda x: x['start'], reverse=True):
        a, b = c['start'], c['end']
        new = out[:a] + c['rep'] + out[b:]
        prefix = out[:a]
        if not c['rep'].strip() and re.fullmatch(r'\s*(?:[-*\u2022]\s*)?', prefix):
            j = a
            while j < len(new) and new[j].isspace():
                j += 1
            if j < len(new) and new[j].islower():
                new = new[:j] + new[j].upper() + new[j + 1:]
        out = new
    if any(c['start'] == 0 for c in candidates):
        out = re.sub(r'^\s*[,;:]\s*', '', out)
    return _cleanup_spacing(out).strip()


def _factual_after(text, end):
    tail = text[end:end + 80]
    if re.match(LX.FACTUAL_ACTIVE, tail, LX.I):
        return True
    return bool(re.search(LX.FACTUAL_PROCEDURE, tail, LX.I))


def detect_overclaim(text):
    has_ret = bool(re.search(LX.RETRACTION, text, LX.I))
    has_denial = bool(re.search(LX.DENIAL, text, LX.I))
    strong = bool(re.search(LX.ABSOLUTE_STRONG, text, LX.I))
    scope_hits = list(re.finditer(LX.ABSOLUTE_SCOPE, text, LX.I))
    subject_hits = list(re.finditer(LX.ABSOLUTE_SUBJECT, text, LX.I))
    scope = bool(scope_hits)
    subject = bool(subject_hits)
    pred_any = bool(re.search(LX.CLAIM_PRED, text, LX.I))
    scope_claim = False
    for m in scope_hits:
        if pred_any and not _factual_after(text, m.end()):
            scope_claim = True
            break
    subject_claim = False
    for m in subject_hits:
        if _factual_after(text, m.end()):
            continue
        if re.search(LX.CLAIM_PRED, text[m.end():], LX.I):
            subject_claim = True
            break
    same_sentence = has_ret and has_denial and (strong or scope or subject)
    absolute = strong or scope_claim or subject_claim or same_sentence
    return {'same_sentence': same_sentence, 'absolute': absolute, 'strong': strong,
            'scope_phrase': scope or subject, 'predicate': pred_any or subject_claim}


def resolve_overclaim(text):
    new = text
    steps = []
    m_lead = re.match(r'^(?:although|though|while|whereas)\b[^,]{0,140},\s*', new, LX.I)
    if m_lead and re.search(LX.DENIAL, m_lead.group(0), LX.I) and re.search(LX.RETRACT_CLAUSE_HINT, m_lead.group(0), LX.I):
        rest = new[m_lead.end():]
        new = rest[:1].upper() + rest[1:]
        steps.append('leading retraction clause removed')
    m = re.search(r'(?:;\s*|,\s*)(?:however|but|yet|although|though|nevertheless|nonetheless)\b[^;]*$', new, LX.I)
    if m and re.search(LX.DENIAL, m.group(0), LX.I) and re.search(LX.RETRACT_CLAUSE_HINT, m.group(0), LX.I):
        new = new[:m.start()].rstrip(' ,;') + '.'
        steps.append('retraction clause removed')
    for pat, rep in LX.SOFTEN_MAP:
        def repl(mm, rep=rep):
            original = mm.group(0)
            if '\\1' in rep:
                s = mm.expand(rep)
            else:
                s = rep
            if original[:1].isupper() and s[:1].islower():
                s = s[:1].upper() + s[1:]
            return s
        nxt = re.sub(pat, repl, new, flags=LX.I)
        if nxt != new:
            new = nxt
            steps.append('softened ' + pat)
    new = _cleanup_spacing(new).strip()
    new = re.sub(r'\s+\.', '.', new)
    new = re.sub(r'\.\.+', '.', new)
    unresolved = bool(re.search(LX.SOFTEN_UNSAFE, new, LX.I))
    ok = (new != text) and (not unresolved)
    return {'text': new, 'steps': steps, 'resolved': ok, 'unresolved': unresolved}


def best_record_match(text, records):
    toks = TX.content_tokens(text)
    nums = set(TX.extract_numbers(text))
    if not toks and not nums:
        return None
    best = None
    for rec in records:
        inter = len(toks & rec['tokens'])
        num_inter = len(nums & rec['numbers'])
        if inter < 2 and num_inter == 0:
            continue
        score = inter / float(max(1, len(toks)))
        if nums:
            score += 0.15 * (num_inter / float(len(nums)))
        if len(toks) < 4:
            score *= 0.85
        if best is None or score > best['score']:
            best = {'record': rec, 'score': round(score, 4), 'tag': rec['tag'], 'shared': inter, 'shared_numbers': num_inter}
    return best


def _para_index(draft, sentences):
    paras = []
    last_end = 0
    cur = 1
    for s in sentences:
        gap = draft[last_end:s['start']]
        if re.search(r'\n\s*\n', gap):
            cur += 1
        paras.append(cur)
        last_end = s['end']
    return paras


def analyze_case(case):
    draft = case['draft']
    records = parse_records(case.get('records', []))
    sentences = TX.split_sentences_with_offsets(draft)
    sections = TX.find_sections(draft, sentences)
    ed = parse_editorial(case.get('editorial', []), draft, sections)
    sec_map = {s['key']: s for s in sections}
    uncertainties = list(case.get('notes', []))
    for m in ed['missing_sections']:
        msg = 'section named in requirements not found in draft: ' + m
        if msg not in uncertainties:
            uncertainties.append(msg)
    lock_refs = ed.get('locked_refs', {})
    quote_refs = {}
    for qtext, ref in lock_refs.get('quoted_texts', []):
        bucket = quote_refs.setdefault(qtext, [])
        if ref not in bucket:
            bucket.append(ref)
    locked_ranges = []
    for key in ed['locked_sections']:
        sec = sec_map.get(key)
        if sec:
            locked_ranges.append((sec['start'], sec['end'], 'section:' + key, lock_refs.get('locked_sections', {}).get(key, [])))
    quoted_ranges = []
    if ed['quote_lock_sections']:
        keys = ed['quote_lock_sections']
        local = [(k, sec_map[k]) for k in keys if k in sec_map]
        quote_sec_refs = lock_refs.get('quote_lock_sections', {})
        if not local or '__all__' in keys:
            spans = [(0, len(draft), quote_sec_refs.get('__all__', []))]
        else:
            spans = [(sec['start'], sec['end'], quote_sec_refs.get(k, [])) for k, sec in local]
        for a, b, span_refs in spans:
            for qs, qe, q in TX.extract_quoted_spans(draft[a:b]):
                quoted_ranges.append((a + qs, a + qe, q, span_refs))
    effective_locked_texts = []
    effective_quote_refs = {}
    for q in ed['locked_texts'] + [x[2] for x in quoted_ranges]:
        if q and q not in effective_locked_texts:
            effective_locked_texts.append(q)
            qrefs = list(quote_refs.get(q, []))
            for a, b, qq, span_refs in quoted_ranges:
                if qq == q:
                    for r in span_refs:
                        if r not in qrefs:
                            qrefs.append(r)
            effective_quote_refs[q] = qrefs
    authorized = ed['authorized_sections']
    auth_keys = set(authorized)
    scope_resolved = bool(auth_keys) and any(k in sec_map for k in auth_keys)
    if auth_keys and not scope_resolved and sections:
        uncertainties.append('authorized section(s) not found; treating whole draft as editable except locked parts: ' + ', '.join(authorized))
    paras = _para_index(draft, sentences)

    def lock_match(sent):
        for q in effective_locked_texts:
            if q in sent['text']:
                return 'locked_text', list(effective_quote_refs.get(q, []))
        for a, b, label, refs in locked_ranges:
            if a <= sent['start'] < b and sent['end'] <= b:
                return label, list(refs)
        return None, []

    items = []
    for idx, sent in enumerate(sentences):
        text = sent['text']
        sec = TX.section_of(sections, sent['start'])
        item = {
            'index': idx, 'paragraph': paras[idx], 'section': sec['key'] if sec else None,
            'start': sent['start'], 'end': sent['end'], 'text': text,
            'action': 'keep_clean', 'tags': [], 'rules': [], 'evidence_refs': [],
            'notes': [], 'edits': [], 'proposed_text': None, 'uncertainty': None,
        }
        if sent.get('heading'):
            item['action'] = 'keep_structural'
            items.append(item)
            continue
        lock_label, lock_ev = lock_match(sent)
        if lock_label:
            item['action'] = 'keep_locked'
            item['tags'] = ['locked']
            item['notes'].append(lock_label)
            item['evidence_refs'] = lock_ev
            items.append(item)
            continue
        if scope_resolved and (sec is None or sec['key'] not in auth_keys):
            item['action'] = 'keep_out_of_scope'
            item['tags'] = ['out_of_scope']
            oos_refs = []
            for k in authorized:
                for r in lock_refs.get('authorized_sections', {}).get(k, []):
                    if r not in oos_refs:
                        oos_refs.append(r)
            item['evidence_refs'] = oos_refs
            items.append(item)
            continue
        prot = []
        refs = []
        if any(re.search(p, text, LX.I) for p in LX.NEGATIVE):
            prot.append('negative_result')
        if any(re.search(p, text, LX.I) for p in LX.LIMITATION):
            prot.append('limitation_design')
        if any(re.search(p, text, LX.I) for p in LX.RECOMMEND):
            prot.append('recommendation')
        rec = best_record_match(text, records)
        if rec and rec['score'] >= 0.45:
            rid = rec['record']['id']
            if rid not in refs:
                refs.append(rid)
            tag = rec['tag']
            if tag in ('negative', 'limitation', 'recommendation'):
                label = {'negative': 'negative_result', 'limitation': 'limitation_design', 'recommendation': 'recommendation'}[tag]
                if label not in prot:
                    prot.append(label)
            else:
                prot.append('record_fact')
        nums = TX.extract_numbers(text)
        cits = TX.extract_citations(text)
        if nums:
            prot.append('fact_bearing')
        if cits:
            prot.append('citation_bearing')
        item['tags'] = list(prot)
        item['evidence_refs'] = list(refs)
        trims = find_trim_candidates(text)
        trimmed = apply_trims(text, trims)
        trims_desc = [{'rule': c['rule'], 'removed': c['removed']} for c in trims]
        is_protected = any(t in PROTECT_TAGS for t in prot)
        content_bound = bool(nums or cits or 'record_fact' in prot)
        soft_hits = find_hits(text, LX.SOFT_HEDGE)
        soft_ids = sorted({h[0] for h in soft_hits})
        vague_hits = find_hits(text, LX.VAGUE_RETREAT)
        vague_ids = sorted({h[0] for h in vague_hits})
        oc = detect_overclaim(text)
        if is_protected:
            over_note = None
            if oc['same_sentence'] or oc['strong']:
                over_note = 'sentence ' + str(idx) + ': protected sentence also carries an absolute/overstated claim; narrow the absolute wording manually while keeping the protected content'
            if trims and trimmed and trimmed != text:
                item.update({'action': 'trim', 'proposed_text': trimmed, 'edits': trims_desc,
                             'rules': sorted({c['rule'] for c in trims}),
                             'notes': item['notes'] + ['protected sentence: only redundant filler removed']})
            else:
                item['action'] = 'keep_protected'
            if over_note:
                item['uncertainty'] = over_note
                item['notes'].append('absolute wording inside a protected sentence needs manual narrowing')
            items.append(item)
            continue
        sent_initial_retraction = bool(re.match(r'^(?:however|although|though|yet|nevertheless|nonetheless|but|in\s+contrast)\b', text, LX.I))
        if oc['same_sentence'] and sent_initial_retraction and re.search(LX.DENIAL, text, LX.I) and not re.search(LX.SOFTEN_UNSAFE, text, LX.I):
            item['tags'] = prot + ['retraction_tail']
            if not content_bound:
                item.update({'action': 'delete', 'proposed_text': '', 'rules': ['OC3'],
                             'notes': item['notes'] + ['retraction sentence with no factual content; redundant defensive denial']})
            else:
                item.update({'action': 'review', 'rules': ['OC3'],
                             'notes': item['notes'] + ['retraction sentence carries facts or records and needs manual review'],
                             'uncertainty': 'sentence ' + str(idx) + ': retraction sentence carries factual content; decide what remains to be said'})
            items.append(item)
            continue
        if oc['same_sentence']:
            res = resolve_overclaim(text)
            item['tags'] = prot + ['overclaim_retreat']
            facts_kept = set(nums) <= set(TX.extract_numbers(res['text'])) and set(cits) <= set(TX.extract_citations(res['text']))
            if res['resolved'] and res['text'] != text and facts_kept and 'record_fact' not in prot:
                item.update({'action': 'rewrite', 'proposed_text': res['text'], 'rules': ['OC1'],
                             'notes': item['notes'] + res['steps']})
            else:
                item.update({'action': 'review', 'rules': ['OC1'],
                             'notes': item['notes'] + ['overclaim plus retraction needs manual rewriting'],
                             'uncertainty': 'sentence ' + str(idx) + ': absolute claim plus retraction must be narrowed to the studied scope and checked against records'})
            items.append(item)
            continue
        if oc['absolute'] and not vague_hits:
            res = resolve_overclaim(text)
            item['tags'] = prot + ['absolute_claim']
            facts_kept = set(nums) <= set(TX.extract_numbers(res['text'])) and set(cits) <= set(TX.extract_citations(res['text']))
            if res['resolved'] and res['text'] != text and facts_kept and 'record_fact' not in prot:
                item.update({'action': 'rewrite', 'proposed_text': res['text'], 'rules': ['OC2'],
                             'notes': item['notes'] + res['steps']})
            else:
                item.update({'action': 'review', 'rules': ['OC2'],
                             'notes': item['notes'] + ['absolute claim needs manual narrowing'],
                             'uncertainty': 'sentence ' + str(idx) + ': absolute claim should be narrowed to what the research record supports'})
            items.append(item)
            continue
        if vague_hits:
            item['tags'] = prot + ['vague_retreat']
            if content_bound:
                if trims and trimmed and trimmed != text:
                    item.update({'action': 'trim', 'proposed_text': trimmed, 'edits': trims_desc,
                                 'rules': sorted(set(vague_ids + [c['rule'] for c in trims])),
                                 'notes': item['notes'] + ['defensive phrase kept because sentence carries facts or records'],
                                 'uncertainty': 'sentence ' + str(idx) + ': defensive wording in a fact-bearing sentence needs manual review'})
                else:
                    item.update({'action': 'review', 'rules': vague_ids,
                                 'notes': item['notes'] + ['defensive phrase in a fact-bearing sentence needs manual review'],
                                 'uncertainty': 'sentence ' + str(idx) + ': defensive wording in a fact-bearing sentence needs manual review'})
            else:
                item.update({'action': 'delete', 'proposed_text': '',
                             'rules': sorted(set(vague_ids + [c['rule'] for c in trims])),
                             'notes': item['notes'] + ['unfounded defensive boilerplate with no protected content']})
            items.append(item)
            continue
        trimmed_soft_hits = find_hits(trimmed, LX.SOFT_HEDGE) if (trims and trimmed != text) else soft_hits
        trimmed_soft_ids = sorted({h[0] for h in trimmed_soft_hits})
        if len(trimmed_soft_ids) >= 2 or len(trimmed_soft_hits) >= 2:
            item['tags'] = prot + ['stacked_hedge', 'repeated_weakening']
            if trims and trimmed and trimmed != text:
                item.update({'action': 'trim', 'proposed_text': trimmed, 'edits': trims_desc,
                             'rules': sorted({c['rule'] for c in trims}),
                             'notes': item['notes'] + ['stacked soft hedges remain: ' + ','.join(trimmed_soft_ids)],
                             'uncertainty': 'sentence ' + str(idx) + ': stacked hedging remains after filler trimming and needs manual tightening'})
            else:
                item.update({'action': 'review', 'rules': soft_ids,
                             'notes': item['notes'] + ['stacked soft hedges: ' + ','.join(soft_ids)],
                             'uncertainty': 'sentence ' + str(idx) + ': stacked hedging needs manual tightening against the research record'})
            items.append(item)
            continue
        if trims and trimmed and trimmed != text:
            item.update({'action': 'trim', 'proposed_text': trimmed, 'edits': trims_desc,
                         'rules': sorted({c['rule'] for c in trims}),
                         'notes': item['notes'] + ['removed safe filler or empty framing only']})
            items.append(item)
            continue
        if soft_ids:
            item['tags'] = prot + ['soft_hedge']
            item['action'] = 'keep_observe'
            item['rules'] = soft_ids
            item['notes'].append('single calibrated hedge kept for optional review: ' + ','.join(soft_ids))
            items.append(item)
            continue
        items.append(item)
    soft_rule_ids = {rid for rid, _ in LX.SOFT_HEDGE}
    anchor = None
    for cur in items:
        if cur['action'] in ('rewrite', 'review') and any(t in cur['tags'] for t in ('overclaim_retreat', 'absolute_claim')):
            anchor = cur
            continue
        if anchor is not None and cur['action'] == 'delete' and 'retraction_tail' in cur['tags']:
            continue
        if anchor is not None and cur['action'] in ('keep_observe', 'keep_clean', 'review'):
            if re.match(r'^(?:However|Although|Though|Yet|Nevertheless|Nonetheless|But)\b', cur['text'], LX.I) and re.search(LX.DENIAL, cur['text'], LX.I):
                if not any(t in PROTECT_TAGS for t in cur['tags']) and not any(t in ('fact_bearing', 'citation_bearing', 'record_fact') for t in cur['tags']):
                    cur['action'] = 'delete'
                    cur['proposed_text'] = ''
                    cur['tags'] = list(dict.fromkeys(cur['tags'] + ['retraction_tail']))
                    cur['rules'] = list(dict.fromkeys(cur['rules'] + ['OC3']))
                    cur['notes'].append('retraction sentence after an overstated claim; removed because the claim was narrowed')
                    cur['uncertainty'] = None
                    continue
        anchor = None
    for i in range(len(items) - 1):
        a, b = items[i], items[i + 1]
        if a['action'] in ('keep_structural', 'keep_locked', 'keep_out_of_scope'):
            continue
        if b['action'] in ('keep_structural', 'keep_locked', 'keep_out_of_scope', 'delete'):
            continue
        if a['paragraph'] != b['paragraph']:
            continue
        overlap = TX.containment(TX.content_tokens(a['text']), TX.content_tokens(b['text']))
        if overlap < 0.4:
            continue
        a_soft = [r for r in a['rules'] if r in soft_rule_ids]
        b_soft = [r for r in b['rules'] if r in soft_rule_ids]
        if a_soft and b_soft and a['action'] == 'keep_observe' and b['action'] == 'keep_observe':
            for it, ids in ((a, a_soft), (b, b_soft)):
                it['action'] = 'review'
                it['tags'] = list(dict.fromkeys(it['tags'] + ['repeated_weakening']))
                it['notes'].append('same proposition hedged in adjacent sentences: ' + ','.join(ids))
                it['uncertainty'] = 'sentence ' + str(it['index']) + ': repeated weakening across adjacent sentences needs manual consolidation'
    for it in items:
        if it.get('uncertainty') and it['uncertainty'] not in uncertainties:
            uncertainties.append(it['uncertainty'])
    counts = {}
    for it in items:
        counts[it['action']] = counts.get(it['action'], 0) + 1
    plan = {
        'case_id': case['case_id'],
        'summary': {
            'draft_chars': len(draft), 'sentences': len(sentences), 'sections': [s['key'] for s in sections],
            'records': len(records), 'record_ids': [r['id'] for r in records],
        },
        'permissions': {
            'locked_sections': ed['locked_sections'], 'locked_texts': effective_locked_texts,
            'authorized_sections': ed['authorized_sections'], 'language': ed['language'],
            'scope_resolved': scope_resolved,
        },
        'editorial_refs': ed['refs'],
        'editorial_notes': ed['notes'],
        'items': items,
        'counts': counts,
        'uncertainties': uncertainties,
        'records_index': {r['id']: {'text': r['text'], 'tag': r['tag']} for r in records},
    }
    return plan


def apply_plan_to_draft(draft, plan):
    edits = []
    for it in plan['items']:
        if it['action'] in ('trim', 'rewrite') and it.get('proposed_text') is not None and it['proposed_text'] != it['text']:
            edits.append((it['start'], it['end'], it['proposed_text']))
        elif it['action'] == 'delete':
            s, e = it['start'], it['end']
            if e < len(draft) and draft[e] == ' ':
                e += 1
            elif s > 0 and draft[s - 1] == ' ':
                s -= 1
            edits.append((s, e, ''))
    if not edits:
        return draft
    out = draft
    for s, e, rep in sorted(edits, key=lambda x: x[0], reverse=True):
        out = out[:s] + rep + out[e:]
    if any(it['action'] == 'delete' for it in plan['items']):
        out = re.sub(r'[ \t]+\n', '\n', out)
        out = re.sub(r'\n{3,}', '\n\n', out)
    out = re.sub(r'[ \t]{2,}', ' ', out)
    return out


def _change_reason(item):
    rule_s = ','.join(item['rules']) or '-'
    action = item['action']
    if action == 'delete':
        if 'retraction_tail' in item['tags']:
            return 'Removed the retraction sentence that followed an overstated claim and became redundant once the claim was narrowed to the studied scope (rules ' + rule_s + ').'
        return 'Removed unfounded defensive boilerplate (rules ' + rule_s + '); the sentence carries no numbers, citations, negative result, limitation or record-backed claim, so the reported findings are unchanged.'
    if action == 'rewrite':
        return 'Rewrote an absolute claim and dropped its retraction into a study-scoped statement (rules ' + rule_s + '); compare the softened wording with the linked research record.'
    if action == 'trim':
        extra = '; protected scientific content kept intact' if any(t in PROTECT_TAGS for t in item['tags']) else ''
        return 'Removed only redundant discourse filler or empty framing (rules ' + rule_s + '); proposition, numbers, comparisons and scope are unchanged' + extra + '.'
    return 'Edited.'


def _kept_reason(item):
    action = item['action']
    if action == 'keep_locked':
        return 'Locked or verbatim-protected text kept unchanged.'
    if action == 'keep_out_of_scope':
        return 'Outside the authorized edit scope; kept unchanged.'
    if action == 'keep_observe':
        return 'Single calibrated hedge kept as normal academic wording (rules ' + (','.join(item['rules']) or '-') + '); no change needed.'
    if action == 'keep_protected':
        labels = [t for t in item['tags'] if t in PROTECT_TAGS]
        return 'Protected scientific content kept: ' + (', '.join(labels) or 'scientific boundary') + '.'
    return 'No redundant filler or defensive expression detected; kept unchanged.'


def build_result(case, plan, revised_text):
    changes = []
    kept = []
    evidence = {}
    order = []

    def ensure(ref, source, quote):
        if ref not in evidence:
            evidence[ref] = {'ref': ref, 'source': source, 'quote': quote, 'used_for': []}
            order.append(ref)
        return ref

    def use(ref, idx):
        if ref in evidence and idx not in evidence[ref]['used_for']:
            evidence[ref]['used_for'].append(idx)

    editorial_map = {e['ref']: e['text'] for e in plan.get('editorial_refs', [])}
    records_index = plan.get('records_index', {})
    absence_n = [0]
    change_n = [0]
    for it in plan['items']:
        idx = it['index']
        refs = []
        for r in it.get('evidence_refs', []):
            if r in records_index:
                refs.append(ensure(r, 'research_record', records_index[r]['text']))
            elif r in editorial_map:
                refs.append(ensure(r, 'editorial_requirement', editorial_map[r]))
        action = it['action']
        tags = it['tags']
        base_kept = {'sentence': idx, 'section': it['section'], 'tags': [t for t in tags if t not in ('fact_bearing', 'citation_bearing')], 'quote': it['text'], 'evidence': refs, 'rules': list(it.get('rules', [])), 'reason': _kept_reason(it)}
        if action == 'keep_structural':
            continue
        if action in ('keep_locked', 'keep_out_of_scope'):
            for r in refs:
                use(r, idx)
            entry = dict(base_kept)
            entry['action'] = action
            kept.append(entry)
            continue
        if action in ('keep_protected', 'keep_observe', 'keep_clean') or (action == 'trim' and any(t in PROTECT_TAGS for t in tags)):
            for r in refs:
                use(r, idx)
            entry = dict(base_kept)
            if action == 'trim':
                entry['action'] = 'keep_protected'
                entry['reason'] = 'Protected scientific content kept: ' + ', '.join(t for t in tags if t in PROTECT_TAGS) + '.'
            else:
                entry['action'] = action
            kept.append(entry)
        if action in ('trim', 'delete', 'rewrite'):
            change_n[0] += 1
            change_refs = []
            for r in refs:
                use(r, idx)
                change_refs.append(r)
            for rule in it['rules']:
                rref = 'RULE-' + rule
                if rule.startswith(('F', 'C')):
                    desc = 'removes a redundant discourse filler or empty framing without changing the proposition'
                elif rule.startswith('V'):
                    desc = 'flags sentence-level defensive boilerplate that has no record or editorial support'
                else:
                    desc = 'flags an absolute claim or retraction construct and proposes a study-scoped phrasing'
                ensure(rref, 'rule', 'Rule ' + rule + ' (scripts/hx_lexicon.py): ' + desc + '.')
                use(rref, idx)
                change_refs.append(rref)
            if not any((not r.startswith('RULE-')) and r.startswith(('R', 'E', 'A')) for r in change_refs) and action in ('delete', 'rewrite'):
                absence_n[0] += 1
                aref = 'A' + str(absence_n[0])
                ensure(aref, 'absence_check', 'No matching entry among ' + str(len(records_index)) + ' research records and no editorial keep requirement for sentence ' + str(idx) + ' (checked by content tokens and numbers).')
                use(aref, idx)
                change_refs.append(aref)
            changes.append({
                'id': 'C' + str(change_n[0]),
                'sentence': idx,
                'section': it['section'],
                'action': action,
                'original': it['text'],
                'revised': it['proposed_text'] if action != 'delete' else '',
                'reason': _change_reason(it),
                'rules': list(it['rules']),
                'evidence': change_refs,
            })
        if action == 'review':
            for r in refs:
                use(r, idx)
            for rule in it['rules']:
                rref = 'RULE-' + rule
                if rref not in evidence:
                    ensure(rref, 'rule', 'Rule ' + rule + ' (scripts/hx_lexicon.py): review item awaiting manual resolution.')
                use(rref, idx)
            entry = dict(base_kept)
            entry['action'] = 'keep_review'
            entry['reason'] = 'Flagged for manual review; text kept unchanged in this draft.'
            kept.append(entry)
    if not order:
        aref = 'A' + str(absence_n[0] + 1)
        ensure(aref, 'absence_check', 'No actionable filler or defensive expression was detected; no matching research-record entry was needed for the unchanged sentences.')
        for it in plan['items']:
            if not it.get('heading') and it['action'] in ('keep_clean', 'keep_observe', 'keep_protected'):
                use(aref, it['index'])
    uncertainties = list(plan.get('uncertainties', []))
    result = {
        'case_id': case['case_id'],
        'result': {'text': revised_text, 'changes': changes, 'kept': kept},
        'evidence': [evidence[r] for r in order],
        'status': 'complete' if not uncertainties else 'partial',
        'uncertainties': uncertainties,
    }
    contract = case.get('contract', {}) or {}
    template = contract.get('template') or {}
    for k in sorted(template):
        if k not in result:
            result[k] = template[k]
    aliases = {
        'text': revised_text, 'revised_text': revised_text, 'revised_draft': revised_text,
        'changes': changes, 'change_log': changes, 'major_changes': changes,
        'evidence': result['evidence'], 'status': result['status'], 'kept': kept,
        'kept_sentences': kept, 'edited_text': revised_text, 'final_text': revised_text,
        'uncertainty': result['uncertainties'],
        'uncertainties': result['uncertainties'], 'case_id': case['case_id'],
    }
    for f in contract.get('required_fields', []):
        if '.' in f:
            parts = f.split('.')
            cur = result
            ok = True
            for part in parts:
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            if ok:
                continue
        if f not in result:
            if f in aliases:
                result[f] = aliases[f]
            else:
                result[f] = None
                note = 'contract field has no automatic value; fill manually: ' + f
                if note not in uncertainties:
                    uncertainties.append(note)
                    result['uncertainties'] = uncertainties
                    result['status'] = 'partial'
    return result


def plan_markdown(plan):
    lines = ['# Hedging audit plan: ' + str(plan['case_id']), '']
    s = plan['summary']
    lines.append('- sentences: ' + str(s['sentences']) + '; records: ' + str(s['records']) + '; sections: ' + (', '.join(s['sections']) or '(none)'))
    p = plan['permissions']
    lines.append('- authorized sections: ' + (', '.join(p['authorized_sections']) or '(whole draft)'))
    lines.append('- locked sections: ' + (', '.join(p['locked_sections']) or '(none)'))
    lines.append('- locked texts: ' + str(len(p['locked_texts'])))
    lines.append('- actions: ' + ', '.join(k + '=' + str(v) for k, v in sorted(plan['counts'].items())))
    lines.append('')
    lines.append('| # | section | action | tags | original | proposed |')
    lines.append('| --- | --- | --- | --- | --- | --- |')
    for it in plan['items']:
        if it['action'] in ('keep_structural', 'keep_clean'):
            continue
        orig = it['text'].replace('|', '/').replace('\n', ' ')[:180]
        prop = (it.get('proposed_text') or '').replace('|', '/').replace('\n', ' ')[:180]
        lines.append('| ' + str(it['index']) + ' | ' + str(it['section'] or '-') + ' | ' + it['action'] + ' | ' + ','.join(it['tags']) + ' | ' + orig + ' | ' + prop + ' |')
    if plan.get('uncertainties'):
        lines.append('')
        lines.append('## Uncertainties')
        for u in plan['uncertainties']:
            lines.append('- ' + u)
    return '\n'.join(lines) + '\n'
