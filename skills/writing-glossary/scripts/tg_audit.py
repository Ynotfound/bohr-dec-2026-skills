"""Audit an existing library against source glosses, validate old evidence and build term/pending drafts."""
from __future__ import annotations
import re
import tg_util as U
import tg_terms as T
import tg_ops as O

DEFAULT_BOUNDARY = '所读材料未给出显式使用边界，需结合上下文判断'
BLOCKED_ACCESS = {'access_failed', 'missing', 'unread', 'metadata_only'}
RANK = {'supported': 0, 'supported_abstract': 1, 'mismatch_zh': 2, 'mismatch_en': 2, 'unverified': 3, 'incomplete': 4}


def build_maps(glosses, srcinfo):
    full, full_rev, anym, any_rev = {}, {}, {}, {}
    for g in glosses:
        src = srcinfo['by_id'].get(g['source_id'])
        if not src:
            continue
        zk, ek = U.norm_zh(g['zh']), U.norm_en(g['en'])
        anym.setdefault(zk, {})[ek] = g['en']
        any_rev.setdefault(ek, {})[zk] = g['zh']
        if g['access'] == 'full_text' and g['academic']:
            full.setdefault(zk, {})[ek] = g['en']
            full_rev.setdefault(ek, {})[zk] = g['zh']
    return {'full': full, 'full_rev': full_rev, 'any': anym, 'any_rev': any_rev}


def mapping_status(zh, en, maps):
    zk, ek = U.norm_zh(zh), U.norm_en(en)
    if not zk or not ek:
        return 'incomplete'
    if zk in maps['full'] and ek in maps['full'][zk]:
        return 'supported'
    if ek in maps['full_rev'] and zk in maps['full_rev'][ek]:
        return 'supported'
    if zk in maps['full'] and maps['full'][zk] and ek not in maps['full'][zk]:
        return 'mismatch_zh'
    if ek in maps['full_rev'] and maps['full_rev'][ek] and zk not in maps['full_rev'][ek]:
        return 'mismatch_en'
    if zk in maps['any'] and ek in maps['any'][zk]:
        return 'supported_abstract'
    if ek in maps['any_rev'] and zk in maps['any_rev'][ek]:
        return 'supported_abstract'
    return 'unverified'


def _quote_is_gloss(quote, zk, ek):
    for m in U.GLOSS_ZH_EN.finditer(quote or ''):
        z = U.norm_zh(U.trim_zh(m.group(1)))
        e = U.norm_en(U.clean_en(m.group(2)))
        if (z == zk or not zk) and (e == ek or not ek):
            return True
    for m in U.GLOSS_EN_ZH.finditer(quote or ''):
        z = U.norm_zh(U.trim_zh(m.group(2)))
        e = U.norm_en(U.clean_en(m.group(1)))
        if (z == zk or not zk) and (e == ek or not ek):
            return True
    return False


def _ev_dedupe(recs):
    out = []
    seen = set()
    for r in recs:
        if r is None:
            continue
        k = (r.get('source_id', ''), U.norm_quote(r.get('quote', '')))
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def concept_evidence(c, old_recs, extracted):
    zk = U.norm_zh(c.get('zh', ''))
    ek = U.norm_en(c.get('en', ''))
    out = []
    seen = set()
    for raw in list(old_recs) + list(extracted):
        if raw is None:
            continue
        rec = dict(raw)
        rec['is_gloss'] = bool(rec.get('is_gloss')) or _quote_is_gloss(rec.get('quote', ''), zk, ek)
        if not rec.get('def_hit'):
            rec['def_hit'] = U.cue_hit(rec.get('quote', ''), U.DEF_CUES)
        if not rec.get('bound_hit'):
            rec['bound_hit'] = U.cue_hit(rec.get('quote', ''), U.BOUNDARY_CUES)
        k = (rec.get('source_id', ''), U.norm_quote(rec.get('quote', '')))
        if k in seen:
            continue
        seen.add(k)
        out.append(rec)
    return out


def select_evidence(combined, def_ev, bound_ev, limit=8):
    picked = []
    for r in (def_ev, bound_ev):
        if r is not None:
            picked.append(r)
    for r in combined:
        if r.get('origin') == 'existing':
            picked.append(r)
    picked = _ev_dedupe(picked)
    rest = sorted([r for r in _ev_dedupe(combined) if r not in picked],
                  key=lambda x: (not x.get('is_gloss'), x['source_id'], x['locator']))
    for r in rest:
        if len(picked) >= limit:
            break
        picked.append(r)
    return picked


def build_aliases(c, row, zh, en, drop=None):
    zk, ek = U.norm_zh(zh), U.norm_en(en)
    cands = list(c.get('aliases', [])) + list(c.get('acronyms', []))
    if row is not None:
        cands = list(row.get('aliases', [])) + cands + [row.get('zh', ''), row.get('en', '')]
    drop_zh, drop_en = (drop or ((), ()))
    out = []
    for a in cands:
        a = (a or '').strip()
        if not a or a == zh or a == en:
            continue
        if U.has_han(a):
            ka = U.norm_zh(a)
            if ka == zk or ka in drop_zh:
                continue
        else:
            ka = U.norm_en(a)
            if ka == ek or ka in drop_en:
                continue
        if a not in out:
            out.append(a)
    return out


def _term_eligible(r):
    if r is None:
        return False
    if r.get('access') != 'full_text' or r.get('academic') is not True:
        return False
    if r.get('read_scope') != 'full_text':
        return False
    if r.get('quote_status') not in (None, '', 'verified'):
        return False
    return True


def make_term(c, zh, en, row, decision, combined, row_issues, subfield, origin, drop=None):
    pool_ev = [r for r in _ev_dedupe(combined) if _term_eligible(r)]
    def_ev = decision.get('definition_ev')
    def_text = ''
    def_basis = decision.get('basis') or 'explicit_definition'
    def_source = 'clause_extracted_from_quote'
    if not _term_eligible(def_ev):
        def_ev = None
        cands = sorted([r for r in pool_ev if r.get('def_hit')], key=lambda x: (x['source_id'], x['locator']))
        if cands:
            def_ev = cands[0]
            def_basis = 'explicit_definition'
    if def_ev is not None:
        if def_basis == 'explicit_definition':
            def_text = U.definition_clause(def_ev['quote'], def_ev.get('def_hit'))
        else:
            def_text = U.norm_ws(def_ev['quote'])[:100]
    if not def_text and row is not None and row.get('definition'):
        def_text = row['definition']
        def_source = 'inherited_from_existing_table'
    bound_ev = decision.get('boundary_ev')
    boundary, boundary_source, boundary_unspecified = '', 'none', True
    if not _term_eligible(bound_ev):
        bound_ev = None
        bcands = sorted([r for r in pool_ev if r.get('bound_hit')], key=lambda x: (x['source_id'], x['locator']))
        bound_ev = bcands[0] if bcands else None
    if bound_ev is not None:
        boundary = U.boundary_clause(bound_ev['quote'], bound_ev.get('bound_hit'))
        if boundary:
            boundary_source, boundary_unspecified = 'quote', False
    if not boundary and row is not None and row.get('boundary'):
        boundary, boundary_source, boundary_unspecified = row['boundary'], 'existing_table', False
    if not boundary:
        boundary = DEFAULT_BOUNDARY
    picked = select_evidence(pool_ev, def_ev, bound_ev, limit=8)
    ev_refs = _ev_dedupe(picked + [def_ev, bound_ev])
    return {
        'concept': c, 'id': row['id'] if row is not None else '',
        'original_id': row['id'] if row is not None else '',
        'zh': zh, 'en': en, 'zh_key': U.norm_zh(zh), 'en_key': U.norm_en(en),
        'subfield': subfield or (row.get('subfield', '') if row else ''),
        'definition': def_text or '原文未给出可摘录的定义句',
        'definition_basis': def_basis, 'definition_source': def_source,
        'definition_inherited': def_source == 'inherited_from_existing_table',
        'definition_evidence_ref': def_ev,
        'boundary': boundary, 'boundary_source': boundary_source, 'boundary_unspecified': boundary_unspecified,
        'boundary_evidence_ref': bound_ev,
        'aliases': build_aliases(c, row, zh, en, drop), 'acronyms': sorted(set(c.get('acronyms', []))),
        'evidence_refs': ev_refs, 'status': 'collected', 'review_status': 'pending_review',
        'origin': origin, 'audit_issues': row_issues,
        'source_note': (row.get('provenance', '') if row else ''),
    }


def make_pending(c, zh, en, row, decision, combined, row_issues, subfield, source_refs, drop=None):
    evs = select_evidence(combined, None, None, limit=6) if combined else []
    return {
        'concept': c, 'original_id': row['id'] if row is not None else '',
        'zh': zh, 'en': en, 'zh_key': U.norm_zh(zh), 'en_key': U.norm_en(en),
        'subfield': subfield or (row.get('subfield', '') if row else ''),
        'aliases': build_aliases(c, row, zh, en, drop),
        'reason': decision.get('reason') or 'not_in_materials',
        'reason_detail': decision.get('reason_detail') or '',
        'suggested_action': decision.get('suggested_action') or '',
        'evidence_refs': evs, 'source_refs': source_refs or [],
        'status': 'pending', 'review_status': 'pending_review', 'audit_issues': row_issues,
        'source_note': (row.get('provenance', '') if row else ''),
    }


def _find_gloss_ref(c, zh, en):
    zk, ek = U.norm_zh(zh), U.norm_en(en)
    for rec in c.get('evidence', []):
        if _quote_is_gloss(rec.get('quote', ''), zk, ek):
            rec = dict(rec)
            rec['is_gloss'] = True
            rec['def_hit'] = rec.get('def_hit') or U.cue_hit(rec.get('quote', ''), U.DEF_CUES)
            rec['bound_hit'] = rec.get('bound_hit') or U.cue_hit(rec.get('quote', ''), U.BOUNDARY_CUES)
            return rec
    return None


def _row_fix(row, maps):
    """Effective mapping for an old row plus concept_mismatch metadata when sources contradict it."""
    zh, en = row['zh'], row['en']
    status = mapping_status(zh, en, maps)
    if status not in ('mismatch_zh', 'mismatch_en'):
        return {'zh': zh, 'en': en, 'fix': None, 'ambiguous': None}
    zk, ek = U.norm_zh(zh), U.norm_en(en)
    if status == 'mismatch_zh':
        cands = sorted(maps['full'].get(zk, {}).values()) if zk else []
        zh_c = zh
        en_c = cands[0] if len(cands) == 1 else en
    else:
        cands = sorted(maps['full_rev'].get(ek, {}).values()) if ek else []
        zh_c = cands[0] if len(cands) == 1 else zh
        en_c = en
    if len(cands) == 1:
        fix = {'resolved': True, 'before': {'zh': zh, 'en': en}, 'after': {'zh': zh_c, 'en': en_c},
               'detail': 'existing mapping %s / %s unsupported; full-text gloss indicates %s / %s' % (zh, en, zh_c, en_c)}
        return {'zh': zh_c, 'en': en_c, 'fix': fix, 'ambiguous': None}
    ambiguous = list(cands)
    fix = {'resolved': False, 'before': {'zh': zh, 'en': en}, 'after': None,
           'detail': 'existing mapping %s / %s conflicts with several source glosses: %s' % (zh, en, ', '.join(ambiguous))}
    return {'zh': zh, 'en': en, 'fix': fix, 'ambiguous': ambiguous}


def audit_and_decide(concepts, rows, old_ev_records, srcinfo, maps, subfield):
    issues = []
    changes = []
    terms = []
    pendings = []
    for c in concepts:
        c.setdefault('old_rows', [])
        c.setdefault('blocked', [])
        c.setdefault('aliases', [])
    row_eff = {r['id']: _row_fix(r, maps) for r in rows}
    for row in rows:
        ef = row_eff[row['id']]
        zk, ek = U.norm_zh(ef['zh']), U.norm_en(ef['en'])
        if not zk and not ek:
            issues.append({'row_id': row['id'], 'code': 'empty_row', 'detail': 'existing row has neither zh nor en'})
            continue
        both, zh_hits, en_hits = [], [], []
        for c in concepts:
            zmatch = bool(zk and zk == c.get('zh_key'))
            ematch = bool(ek and ek == c.get('en_key'))
            if zmatch and ematch:
                both.append(c)
            elif zmatch:
                zh_hits.append(c)
            elif ematch:
                en_hits.append(c)
        cand = (both or zh_hits or en_hits or [None])[0]
        if cand is None:
            cand = {'zh': ef['zh'], 'en': ef['en'], 'zh_key': zk, 'en_key': ek, 'aliases': [], 'acronyms': [],
                    'gloss_edges': [], 'seeds': [], 'seed_only': True, 'refs': [], 'blocked': [], 'old_rows': []}
            cand['blocked'] = T.blocked_from_titles([ef['zh'], ef['en']], srcinfo)
            cand['_units'] = []
            cand['evidence'] = []
            concepts.append(cand)
        cand['old_rows'].append(row)
    for c in concepts:
        rows_c = c.get('old_rows', [])
        if not rows_c:
            continue
        parent = {r['id']: r['id'] for r in rows_c}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for i in range(len(rows_c)):
            for j in range(i + 1, len(rows_c)):
                a, b = rows_c[i], rows_c[j]
                za, zb = U.norm_zh(row_eff[a['id']]['zh']), U.norm_zh(row_eff[b['id']]['zh'])
                ea, eb = U.norm_en(row_eff[a['id']]['en']), U.norm_en(row_eff[b['id']]['en'])
                if (za and za == zb) or (ea and ea == eb):
                    ra, rb = find(a['id']), find(b['id'])
                    if ra != rb:
                        parent[rb] = ra
        comps = {}
        for r in rows_c:
            comps.setdefault(find(r['id']), []).append(r)
        drop_zh, drop_en = set(), set()
        for oc in concepts:
            if oc is c:
                continue
            if oc.get('zh_key'):
                drop_zh.add(oc['zh_key'])
            if oc.get('en_key'):
                drop_en.add(oc['en_key'])
        drop = (drop_zh, drop_en)

        def rank_key(r):
            ef = row_eff[r['id']]
            fx = ef['fix']
            penalty = 1 if (fx is not None and fx['resolved']) else 0
            return (penalty, RANK.get(mapping_status(ef['zh'], ef['en'], maps), 4), r['id'])

        for key in sorted(comps, key=lambda k: min(r['id'] for r in comps[k])):
            grp = sorted(comps[key], key=rank_key)
            surv, others = grp[0], grp[1:]
            row_issues = []
            comp_ev_ids = []
            for r in grp:
                for eid in r['evidence_ids']:
                    if eid not in comp_ev_ids:
                        comp_ev_ids.append(eid)
            surv_ef = row_eff[surv['id']]
            fs = surv_ef['fix']
            old_zh, old_en = surv['zh'], surv['en']
            zh, en = surv_ef['zh'], surv_ef['en']
            if fs is not None and fs['resolved']:
                zh = c['zh'] if U.norm_zh(zh) == c.get('zh_key') else zh
                en = c['en'] if U.norm_en(en) == c.get('en_key') else en
            ambiguous = surv_ef['ambiguous'] if (fs is not None and not fs['resolved']) else None
            if fs is not None:
                if fs['resolved']:
                    row_issues.append({'row_id': surv['id'], 'code': 'concept_mismatch',
                                       'detail': 'existing mapping %s / %s unsupported; full-text gloss indicates %s / %s' % (old_zh, old_en, zh, en),
                                       'before': {'zh': old_zh, 'en': old_en},
                                       'after': {'zh': zh, 'en': en}, 'resolved': True})
                    gref = _find_gloss_ref(c, zh, en)
                    changes.append({'action': 'correct_mapping', 'target_type': 'term', 'target_id': surv['id'],
                                    'before': {'zh': old_zh, 'en': old_en}, 'after': {'zh': zh, 'en': en},
                                    'reason': 'full-text gloss pairs %s with %s; old mapping contradicted by evidence' % (zh, en),
                                    'result': 'corrected', 'issue_code': 'concept_mismatch', 'request_id': '',
                                    'evidence_refs': [gref] if gref else []})
                else:
                    row_issues.append({'row_id': surv['id'], 'code': 'concept_mismatch',
                                       'detail': fs['detail'], 'resolved': False})
            status = mapping_status(zh, en, maps)
            if others:
                for other in others:
                    oef = row_eff[other['id']]
                    ofix = oef['fix']
                    ofixed = bool(ofix is not None and ofix['resolved'])
                    if ofixed:
                        ozh, oen = oef['zh'], oef['en']
                        ozh = c['zh'] if U.norm_zh(ozh) == c.get('zh_key') else ozh
                        oen = c['en'] if U.norm_en(oen) == c.get('en_key') else oen
                        row_issues.append({'row_id': other['id'], 'code': 'concept_mismatch',
                                           'detail': 'existing mapping %s / %s unsupported; full-text gloss indicates %s / %s' % (other['zh'], other['en'], ozh, oen),
                                           'before': {'zh': other['zh'], 'en': other['en']},
                                           'after': {'zh': ozh, 'en': oen},
                                           'resolved': True, 'merged_into': surv['id']})
                        ogref = _find_gloss_ref(c, ozh, oen)
                        changes.append({'action': 'correct_mapping', 'target_type': 'term', 'target_id': other['id'],
                                        'before': {'zh': other['zh'], 'en': other['en']},
                                        'after': {'zh': ozh, 'en': oen},
                                        'reason': 'full-text gloss pairs %s with %s; old mapping contradicted by evidence' % (ozh, oen),
                                        'result': 'corrected', 'issue_code': 'concept_mismatch', 'request_id': '',
                                        'evidence_refs': [ogref] if ogref else []})
                    iss = {'row_id': other['id'], 'code': 'duplicate_word_form',
                           'detail': 'duplicate word form of %s; merged into %s' % (surv['id'], surv['id']), 'merged_into': surv['id']}
                    row_issues.append(iss)
                    alias_src = [ozh, oen] if ofixed else [other['zh'], other['en']]
                    for a in alias_src + list(other.get('aliases', [])):
                        if a and a not in c['aliases']:
                            c['aliases'].append(a)
                    changes.append({'action': 'merge_duplicate', 'target_type': 'term', 'target_id': surv['id'],
                                    'merged_ids': [other['id']],
                                    'before': {'survivor_id': surv['id'], 'merged_id': other['id'], 'merged_zh': other['zh'], 'merged_en': other['en']},
                                    'after': {'merged_into': surv['id'], 'aliases_added': [a for a in alias_src if a and a not in (surv['zh'], surv['en'])]},
                                    'reason': 'duplicate word form after mapping correction (same normalized zh or en key)' if ofixed else 'duplicate word form (same normalized zh or en key)',
                                    'result': 'merged', 'issue_code': 'duplicate_word_form', 'request_id': '', 'evidence_refs': []})
            valid_old, dropped, missing_refs = [], [], []
            for eid in comp_ev_ids:
                rec = old_ev_records.get(eid)
                if rec is None:
                    missing_refs.append(eid)
                elif rec.get('quote_status') == 'verified':
                    valid_old.append(rec)
                else:
                    dropped.append(rec)
            for eid in missing_refs:
                row_issues.append({'row_id': surv['id'], 'code': 'evidence_ref_missing', 'detail': 'evidence id %s not found in existing evidence' % eid})
            repl = []
            if dropped or missing_refs:
                fb = O.fallback_quotes([zh, en] + list(c.get('aliases', [])) + list(surv.get('aliases', [])), srcinfo)
                fb_acad = [r for r in fb if r['academic'] and r['access'] == 'full_text']
                pick = fb_acad[0] if fb_acad else None
                for rec in dropped:
                    qcode = 'quote_not_found' if rec.get('quote_status') == 'not_found' else ('source_missing' if rec.get('quote_status') == 'source_missing' else 'quote_unverified')
                    row_issues.append({'row_id': surv['id'], 'code': qcode, 'detail': 'existing quote %s could not be verified in source %s (%s)' % (rec.get('old_id', ''), rec.get('source_id', ''), rec.get('quote_status'))})
                    changes.append({'action': 'replace_evidence', 'target_type': 'term', 'target_id': surv['id'],
                                    'before': {'evidence_id': rec.get('old_id', ''), 'quote': rec.get('quote', ''), 'quote_status': rec.get('quote_status', '')},
                                    'after': ({'source_id': pick['source_id'], 'locator': pick['locator'], 'quote': pick['quote']} if pick else {'evidence_id': ''}),
                                    'reason': 'existing quote failed verbatim check; replaced with verbatim academic sentence' if pick else 'existing quote failed verbatim check and no replacement was found',
                                    'result': 'replaced' if pick else 'dropped', 'issue_code': qcode, 'request_id': '',
                                    'evidence_refs': [pick] if pick else []})
                if pick:
                    rep = dict(pick)
                    rep['origin'] = 'extracted'
                    repl.append(rep)
                for eid in missing_refs:
                    if pick:
                        changes.append({'action': 'replace_evidence', 'target_type': 'term', 'target_id': surv['id'],
                                        'before': {'evidence_id': eid, 'quote': '', 'quote_status': 'missing_reference'},
                                        'after': {'source_id': pick['source_id'], 'locator': pick['locator'], 'quote': pick['quote']},
                                        'reason': 'referenced evidence id missing; attached verbatim academic sentence',
                                        'result': 'replaced', 'issue_code': 'evidence_ref_missing', 'request_id': '',
                                        'evidence_refs': [pick]})
                        rep = dict(pick); rep['origin'] = 'extracted'
                        if all(U.norm_quote(r['quote']) != U.norm_quote(rep['quote']) for r in repl):
                            repl.append(rep)
            combined = concept_evidence(c, valid_old + repl, list(c.get('evidence', [])))
            if not combined:
                for eid in comp_ev_ids:
                    rec = old_ev_records.get(eid)
                    if rec and rec.get('access') in BLOCKED_ACCESS:
                        b = {'id': rec['source_id'], 'access': rec['access']}
                        if b not in c['blocked']:
                            c['blocked'].append(b)
            decision = T.decide(c, combined)
            if ambiguous is not None:
                decision = {'outcome': 'pending', 'reason': 'concept_mismatch',
                            'reason_detail': 'existing mapping conflicts with several full-text source glosses: ' + ', '.join(ambiguous),
                            'suggested_action': 'choose the intended mapping and confirm against the quoted gloss sentences',
                            'basis': '', 'definition_ev': None, 'boundary_ev': None}
            elif status == 'unverified' and decision['outcome'] == 'collected':
                decision = {'outcome': 'pending', 'reason': 'mapping_unverified',
                            'reason_detail': 'no full-text bilingual gloss pairs %s with %s in readable sources' % (zh, en),
                            'suggested_action': 'locate a source that explicitly pairs the Chinese and English expressions',
                            'basis': '', 'definition_ev': None, 'boundary_ev': None}
            elif status == 'incomplete':
                decision = {'outcome': 'pending', 'reason': 'unpaired_concept',
                            'reason_detail': 'existing row lacks a Chinese or English expression',
                            'suggested_action': 'supply the missing-language form with a source',
                            'basis': '', 'definition_ev': None, 'boundary_ev': None}
            if decision['outcome'] == 'collected':
                terms.append(make_term(c, zh, en, surv, decision, combined, row_issues, subfield, 'existing', drop))
            else:
                pendings.append(make_pending(c, zh, en, surv, decision, combined, row_issues, subfield, list(c.get('blocked', [])), drop))
                if surv.get('status') == 'collected':
                    changes.append({'action': 'move_to_pending', 'target_type': 'pending', 'target_id': surv['id'], 'original_id': surv['id'],
                                    'before': {'status': 'collected'}, 'after': {'status': 'pending', 'reason': decision['reason']},
                                    'reason': decision.get('reason_detail', ''), 'result': 'pending',
                                    'issue_code': decision['reason'], 'request_id': '', 'evidence_refs': []})
            issues.extend(row_issues)
    return {'terms': terms, 'pendings': pendings, 'issues': issues, 'changes': changes}
