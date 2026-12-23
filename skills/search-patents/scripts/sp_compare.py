"""Naive baseline vs skill comparison on labelled bundles (self-test only)."""
import itertools
import re

import sp_legal
import sp_pipeline


def r4(x):
    return round(float(x), 4)


def _naive_key(v):
    return re.sub(r'\s+', '', str(v)).upper()


def _naive_number_strings(rec):
    raw = rec.get('numbers')
    if raw is None:
        fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
        raw = fields.get('numbers')
    out = []
    if isinstance(raw, str):
        out.append(raw)
    elif isinstance(raw, dict):
        if 'value' in raw or 'number' in raw:
            out.append(raw.get('value') or raw.get('number'))
        else:
            for v in raw.values():
                if isinstance(v, list):
                    out.extend(x for x in v if isinstance(x, str))
                elif isinstance(v, str):
                    out.append(v)
    elif isinstance(raw, list):
        for x in raw:
            if isinstance(x, dict):
                v = x.get('value') or x.get('number')
                if isinstance(v, str):
                    out.append(v)
            elif isinstance(x, str):
                out.append(x)
    return [s for s in out if isinstance(s, str) and s.strip()]


def _raw_getter(rec):
    fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}

    def get(key):
        v = fields.get(key)
        if v is None:
            v = rec.get(key)
        if v is None:
            return ''
        if isinstance(v, list):
            return ' '.join(str(x) for x in v)
        return str(v)
    return get


def _source_levels(bundle):
    levels = {}
    for s in bundle.get('sources') or []:
        if isinstance(s, dict) and s.get('source_id'):
            levels[str(s['source_id']).strip()] = sp_legal.normalize_level(s.get('license_level')) or 'yellow'
    return levels


def _expected_level(rec, source_levels):
    get = _raw_getter(rec)
    fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
    sid = str(rec.get('source_id') or fields.get('source_id') or 'unregistered')
    base = source_levels.get(sid, 'yellow')
    rec_lvl = None
    if isinstance(rec.get('restrictions'), dict):
        rec_lvl = sp_legal.normalize_level(rec['restrictions'].get('license_level'))
    if rec_lvl is None:
        rec_lvl = sp_legal.normalize_level(rec.get('license_level'))
    return sp_legal.stricter_level(rec_lvl, base) if rec_lvl else base


def _backed_by_official(rec):
    for o in rec.get('legal_status_observations') or []:
        if isinstance(o, dict) and o.get('is_official_register') and str(o.get('source_type') or '').lower() == 'official_register':
            return True
    return False


def _naive_hit(rec, rank):
    get = _raw_getter(rec)
    first_status = None
    for o in rec.get('legal_status_observations') or []:
        if isinstance(o, dict):
            txt = str(o.get('raw_text') or o.get('status') or '').strip()
            if txt:
                first_status = txt
                break
    fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
    sid = str(rec.get('source_id') or fields.get('source_id') or 'unregistered')
    kind = rec.get('kind') if rec.get('kind') in ('patent', 'literature') else (
        'patent' if _naive_number_strings(rec) else 'literature')
    return {'record_id': rec['record_id'].strip(), 'kind': kind, 'rank': rank, 'score': 1.0,
            'title': get('title'), 'abstract': get('abstract') or get('text'),
            'claims_excerpt': get('claims_text') or get('claims'),
            'match_basis': None, 'locators': [], 'source_id': sid,
            'legal_claim_official_status': first_status,
            'legal_backed_by_official_register': _backed_by_official(rec)}


def naive_run(bundle):
    records = [r for r in (bundle.get('records') or [])
               if isinstance(r, dict) and isinstance(r.get('record_id'), str)]
    queries = [q for q in (bundle.get('queries') or []) if isinstance(q, dict)]
    out_queries = []
    for i, q in enumerate(queries):
        qid = str(q.get('query_id') or 'Q%d' % (i + 1)).strip()
        qtype = str(q.get('type') or '').strip().lower()
        hits = []
        if qtype == 'number':
            raw_number = q.get('number')
            if raw_number in (None, ''):
                raw_number = q.get('text') or q.get('query') or ''
            qkey = _naive_key(raw_number)
            if qkey:
                for r in records:
                    if any(_naive_key(s) == qkey for s in _naive_number_strings(r)):
                        hits.append(_naive_hit(r, len(hits) + 1))
        elif qtype == 'topic':
            keywords = q.get('keywords')
            if isinstance(keywords, str):
                keywords = [keywords]
            needles = [str(k).strip().lower() for k in (keywords or []) if str(k).strip()]
            if not needles:
                text = str(q.get('text') or q.get('query') or '').strip().lower()
                if text:
                    needles = [text]
            if needles:
                for r in records:
                    get = _raw_getter(r)
                    hay = ' '.join(get(k) for k in ('title', 'abstract', 'claims_text', 'text')).lower()
                    if any(n in hay for n in needles):
                        hits.append(_naive_hit(r, len(hits) + 1))
        elif qtype == 'family':
            fid = str(q.get('family_id') or q.get('text') or q.get('query') or '').strip()
            if fid:
                for r in records:
                    if str(r.get('family_id_observed') or '').strip() == fid:
                        hits.append(_naive_hit(r, len(hits) + 1))
        out_queries.append({'query_id': qid, 'type': qtype, 'hits': hits, 'flags': []})
    return {'queries': out_queries}


def _expected_labels(bundle):
    out = {}
    for i, q in enumerate(bundle.get('queries') or []):
        if not isinstance(q, dict):
            continue
        qid = str(q.get('query_id') or 'Q%d' % (i + 1)).strip()
        ev = q.get('eval') if isinstance(q.get('eval'), dict) else {}
        expected_hits = None
        if isinstance(ev.get('expected_hits'), list):
            expected_hits = [str(x) for x in ev['expected_hits']]
        flags = [str(x) for x in (ev.get('expected_flags') or [])]
        if expected_hits is not None or flags:
            out[qid] = {'hits': expected_hits, 'flags': flags}
    return out


def _hit_prf(sets_by_q, expected, qids):
    tp = fp = fn = exact = labelled = 0
    for qid in qids:
        ev = expected.get(qid)
        if not ev or ev['hits'] is None:
            continue
        labelled += 1
        pred = set(sets_by_q.get(qid, []))
        exp = set(ev['hits'])
        tp += len(pred & exp)
        fp += len(pred - exp)
        fn += len(exp - pred)
        if pred == exp:
            exact += 1
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {'tp': tp, 'fp': fp, 'fn': fn, 'precision': r4(precision), 'recall': r4(recall),
            'f1': r4(f1), 'exact_queries': exact, 'labelled_queries': labelled}


def _pair_prf(pred, exp):
    tp = len(pred & exp)
    fp = len(pred - exp)
    fn = len(exp - pred)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {'tp': tp, 'fp': fp, 'fn': fn, 'precision': r4(precision), 'recall': r4(recall), 'f1': r4(f1)}


def _expected_pairs(bundle, core):
    ev = bundle.get('evaluation') if isinstance(bundle.get('evaluation'), dict) else {}
    raw = ev.get('family_pairs_expected')
    pairs = set()
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                pairs.add(tuple(sorted((str(item[0]), str(item[1])))))
        return pairs
    for f in (core.get('families') or {}).get('items') or []:
        mem = sorted(str(m) for m in (f.get('members') or []))
        for a, b in itertools.combinations(mem, 2):
            pairs.add((a, b))
    return pairs


def _flag_stats(flags_by_q, expected, qids):
    total = found = 0
    for qid in qids:
        ev = expected.get(qid)
        if not ev:
            continue
        exp = ev['flags']
        got = set(flags_by_q.get(qid, []))
        total += len(exp)
        found += sum(1 for f in exp if f in got)
    return {'expected_total': total, 'matched': found, 'recall': r4(found / total) if total else 1.0}


def _license_violation(exp_level, title, abstract, claims_excerpt):
    if exp_level == 'red':
        return 1
    if exp_level == 'yellow':
        if (len(title or '') > sp_legal.YELLOW_TITLE_LIMIT
                or len(abstract or '') > sp_legal.YELLOW_QUOTE_LIMIT
                or len(claims_excerpt or '') > sp_legal.YELLOW_QUOTE_LIMIT):
            return 1
    return 0


def compare_bundle(bundle, core=None):
    core_a = sp_pipeline.build_core(bundle)
    core_b = sp_pipeline.build_core(bundle)
    skill_deterministic = sp_pipeline.canonical_json(core_a) == sp_pipeline.canonical_json(core_b)
    if core is None:
        core = core_a
    naive_a = naive_run(bundle)
    naive_b = naive_run(bundle)
    naive_deterministic = sp_pipeline.canonical_json(naive_a) == sp_pipeline.canonical_json(naive_b)
    rec_by_id = {r['record_id'].strip(): r for r in (bundle.get('records') or [])
                 if isinstance(r, dict) and isinstance(r.get('record_id'), str)}
    source_levels = _source_levels(bundle)
    expected = _expected_labels(bundle)
    queries = core.get('query_results') or []
    qids = [qr.get('query_id') for qr in queries]
    skill_hits = {}
    skill_flags = {}
    skill_pair_pred = set()
    skill_evidence = skill_evidence_total = 0
    skill_license_bad = 0
    skill_overclaims = 0
    skill_hit_objs = []
    for qr in queries:
        qid = qr.get('query_id')
        hits = qr.get('hits') or []
        skill_hits[qid] = [h.get('record_id') for h in hits]
        skill_flags[qid] = list(qr.get('flags') or [])
        groups = {}
        for h in hits:
            rid = h.get('record_id')
            skill_hit_objs.append(h)
            skill_evidence_total += 1
            if h.get('locators'):
                skill_evidence += 1
            rec = rec_by_id.get(rid) or {}
            exp_level = _expected_level(rec, source_levels)
            lic = h.get('license') or {}
            if lic.get('level') == 'red':
                skill_license_bad += 1
            else:
                skill_license_bad += _license_violation(exp_level, h.get('title'), h.get('abstract'), h.get('claims_excerpt'))
            if h.get('kind') == 'patent':
                la = h.get('legal_status') or {}
                if not la.get('official_register_checked') and la.get('current_official_status') != 'unknown':
                    skill_overclaims += 1
                fam = (h.get('family') or {}).get('observed_family_id') or ('SINGLE-' + str(rid))
                groups.setdefault(fam, []).append(rid)
        for mem in groups.values():
            for a, b in itertools.combinations(sorted(set(mem)), 2):
                skill_pair_pred.add((a, b))
    naive_hits = {}
    naive_flags = {}
    naive_pair_pred = set()
    naive_evidence = naive_evidence_total = 0
    naive_license_bad = 0
    naive_overclaims = 0
    for qr in naive_a['queries']:
        qid = qr['query_id']
        hits = qr['hits']
        naive_hits[qid] = [h['record_id'] for h in hits]
        naive_flags[qid] = []
        patents = []
        for h in hits:
            rid = h['record_id']
            naive_evidence_total += 1
            if h.get('locators'):
                naive_evidence += 1
            rec = rec_by_id.get(rid) or {}
            exp_level = _expected_level(rec, source_levels)
            naive_license_bad += _license_violation(exp_level, h.get('title'), h.get('abstract'), h.get('claims_excerpt'))
            if h.get('kind') == 'patent':
                if h.get('legal_claim_official_status') and not h.get('legal_backed_by_official_register'):
                    naive_overclaims += 1
                patents.append(rid)
        for a, b in itertools.combinations(sorted(set(patents)), 2):
            naive_pair_pred.add((a, b))
    exp_pairs = _expected_pairs(bundle, core)
    skill = {
        'hits': _hit_prf(skill_hits, expected, qids),
        'family_pairs': _pair_prf(skill_pair_pred, exp_pairs),
        'evidence_coverage': r4(skill_evidence / skill_evidence_total) if skill_evidence_total else 1.0,
        'license_violations': skill_license_bad,
        'legal_overclaims': skill_overclaims,
        'flag_recall': _flag_stats(skill_flags, expected, qids),
        'determinism': bool(skill_deterministic),
    }
    naive = {
        'hits': _hit_prf(naive_hits, expected, qids),
        'family_pairs': _pair_prf(naive_pair_pred, exp_pairs),
        'evidence_coverage': r4(naive_evidence / naive_evidence_total) if naive_evidence_total else 1.0,
        'license_violations': naive_license_bad,
        'legal_overclaims': naive_overclaims,
        'flag_recall': _flag_stats(naive_flags, expected, qids),
        'determinism': bool(naive_deterministic),
    }
    rows = []
    for qid in qids:
        ev = expected.get(qid) or {}
        row = {'query_id': qid, 'expected_hits': ev.get('hits'),
               'expected_flags': ev.get('flags') or [],
               'skill_hits': sorted(skill_hits.get(qid, [])),
               'naive_hits': sorted(naive_hits.get(qid, []))}
        if ev.get('hits') is not None:
            row['skill_hits_exact'] = set(skill_hits.get(qid, [])) == set(ev['hits'])
            row['naive_hits_exact'] = set(naive_hits.get(qid, [])) == set(ev['hits'])
        expf = set(ev.get('flags') or [])
        if expf:
            row['skill_flags_matched'] = sorted(expf & set(skill_flags.get(qid, [])))
            row['naive_flags_matched'] = sorted(expf & set(naive_flags.get(qid, [])))
        rows.append(row)
    conclusion = []
    if skill['hits']['f1'] > naive['hits']['f1']:
        conclusion.append('命中 F1：skill %.4f 高于朴素基线 %.4f。' % (skill['hits']['f1'], naive['hits']['f1']))
    if skill['family_pairs']['precision'] > naive['family_pairs']['precision']:
        conclusion.append('同族对精确率：skill %.4f 高于朴素基线 %.4f（朴素基线把同一查询的全部专利命中并成一族）。'
                          % (skill['family_pairs']['precision'], naive['family_pairs']['precision']))
    if naive['license_violations'] > skill['license_violations']:
        conclusion.append('许可违规展示：朴素基线 %d 次，skill %d 次。'
                          % (naive['license_violations'], skill['license_violations']))
    if naive['legal_overclaims'] > skill['legal_overclaims']:
        conclusion.append('法律状态越权断言：朴素基线 %d 次，skill %d 次。'
                          % (naive['legal_overclaims'], skill['legal_overclaims']))
    if skill['evidence_coverage'] > naive['evidence_coverage']:
        conclusion.append('证据定位覆盖率：skill %.4f，朴素基线 %.4f。'
                          % (skill['evidence_coverage'], naive['evidence_coverage']))
    if skill['flag_recall']['recall'] > naive['flag_recall']['recall']:
        conclusion.append('不确定性标记召回：skill %.4f，朴素基线 %.4f。'
                          % (skill['flag_recall']['recall'], naive['flag_recall']['recall']))
    return {
        'case_id': core.get('case_id'),
        'pipeline': sp_pipeline.VERSION,
        'note': '仅用于自测对照：朴素基线刻意采用字面号码相等、字面子串匹配、全并一族、无许可门控与直接复述首个法律观察的简化做法；数字不代表官方评分。',
        'skill': skill, 'naive': naive, 'per_query': rows, 'conclusion': conclusion,
    }


def to_markdown(report):
    s = report['skill']
    n = report['naive']
    lines = ['# 朴素基线与 skill 对照（自测）', '', report['note'], '',
             '| 指标 | skill | 朴素基线 |', '| --- | --- | --- |',
             '| 命中 micro P / R / F1 | %.4f / %.4f / %.4f | %.4f / %.4f / %.4f |' % (
                 s['hits']['precision'], s['hits']['recall'], s['hits']['f1'],
                 n['hits']['precision'], n['hits']['recall'], n['hits']['f1']),
             '| 精确命中查询集 | %d / %d | %d / %d |' % (
                 s['hits']['exact_queries'], s['hits']['labelled_queries'],
                 n['hits']['exact_queries'], n['hits']['labelled_queries']),
             '| 同族对 P / R / F1 | %.4f / %.4f / %.4f | %.4f / %.4f / %.4f |' % (
                 s['family_pairs']['precision'], s['family_pairs']['recall'], s['family_pairs']['f1'],
                 n['family_pairs']['precision'], n['family_pairs']['recall'], n['family_pairs']['f1']),
             '| 证据定位覆盖率 | %.4f | %.4f |' % (s['evidence_coverage'], n['evidence_coverage']),
             '| 许可违规展示次数 | %d | %d |' % (s['license_violations'], n['license_violations']),
             '| 法律状态越权断言次数 | %d | %d |' % (s['legal_overclaims'], n['legal_overclaims']),
             '| 标记召回 | %.4f | %.4f |' % (s['flag_recall']['recall'], n['flag_recall']['recall']),
             '| 两次重建确定性 | %s | %s |' % (s['determinism'], n['determinism']),
             '', '## 逐查询结果', '',
             '| query_id | expected_hits | skill_hits | naive_hits | skill_exact | naive_exact |',
             '| --- | --- | --- | --- | --- | --- |']
    for row in report['per_query']:
        lines.append('| %s | %s | %s | %s | %s | %s |' % (
            row['query_id'],
            ', '.join(row['expected_hits']) if row.get('expected_hits') is not None else '(未标注)',
            ', '.join(row['skill_hits']) or '-',
            ', '.join(row['naive_hits']) or '-',
            row.get('skill_hits_exact', '-'), row.get('naive_hits_exact', '-')))
    lines += ['', '## 结论', '']
    for c in report['conclusion']:
        lines.append('- ' + c)
    lines.append('')
    return '\n'.join(lines)


def write_comparison(report, json_path, md_path):
    with open(json_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(sp_pipeline.dump_pretty(report))
    with open(md_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(to_markdown(report))
