"""Deterministic self-verification and Markdown report rendering for the SLR skill."""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from slr_util import clean_text

SKILL = 'research-slr'
SKILL_VERSION = '1.2.0'
TOP_KEYS = ['case_id', 'skill', 'skill_version', 'status', 'status_detail', 'research_question', 'question_breakdown',
            'executive_summary',
            'protocol', 'search_strategy', 'deduplication', 'screening', 'prisma',
            'quality_appraisal', 'evidence_matrix', 'synthesis', 'confidence', 'conflicts', 'research_gaps',
            'constraints', 'bounded_proposal', 'uncertainty', 'sources', 'records', 'materials', 'report',
            'verification', 'contract', 'change_log']


_LOC_RE = re.compile(r'^(title|abstract|fulltext|keywords)#s(\d+)(?::L(\d+))?\[(\d+):(\d+)\]$')


def _verify_evidence_item(rec, locator, quote):
    """Return (status, detail); status is ok, mismatch, unverifiable or skip."""
    if not locator:
        return ('unverifiable', 'quote has no locator') if quote else ('skip', '')
    if quote is None or quote == '':
        return 'skip', ''
    loc = str(locator)
    if loc in ('fulltext:availability', 'record:metadata'):
        return 'skip', ''
    if loc.startswith('override:'):
        return 'unverifiable', 'override-supplied evidence is not grounded in record text'
    if loc.endswith(':provided'):
        return 'unverifiable', 'case-provided field value'
    m = re.match(r'^(year|language|type):value$', loc)
    if m:
        f = m.group(1)
        if f == 'year':
            actual = '' if rec.get('year') is None else str(rec.get('year'))
        elif f == 'language':
            actual = rec.get('language') or ''
        else:
            actual = rec.get('type_raw') or rec.get('_inferred_type') or ''
        ok = bool(actual) and str(quote).strip().lower() == str(actual).strip().lower()
        return ('ok', '') if ok else ('mismatch', loc + ' expected "' + str(actual)[:60] + '" got "' + str(quote)[:60] + '"')
    m = _LOC_RE.match(loc)
    if m:
        field, line_no, start, end = m.group(1), m.group(3), int(m.group(4)), int(m.group(5))
        texts = rec.get('_texts') or {}
        text = texts.get(field) or ''
        if not text:
            return 'mismatch', 'locator field "' + field + '" has no text in record: ' + loc
        if start < 0 or end < start or end > len(text):
            return 'mismatch', 'offset out of range: ' + loc
        if text[start:end] != quote:
            return 'mismatch', 'quote does not match text slice at ' + loc
        if line_no is not None and text.count('\n', 0, start) + 1 != int(line_no):
            return 'mismatch', 'line number in locator ' + loc + ' disagrees with record text'
        return 'ok', ''
    return 'unverifiable', 'unknown locator format: ' + loc[:80]


def verify_result(result, records=None):
    """Run deterministic structural and evidence-grounding checks on a result dictionary."""
    checks = []

    def chk(cid, ok, detail='', skipped=False):
        c = {'id': cid, 'ok': bool(ok), 'detail': detail}
        if skipped:
            c['skipped'] = True
        checks.append(c)

    missing = [k for k in TOP_KEYS if k not in result]
    chk('required_sections_present', not missing, ('missing: ' + ', '.join(missing)) if missing else 'all default sections present')
    chk('case_id_present', bool(clean_text(result.get('case_id'), False)), 'case_id=' + str(result.get('case_id')))

    pr = result.get('prisma') or {}
    counts = ('identified', 'duplicates_removed', 'screened', 'title_abstract_excluded', 'title_abstract_uncertain',
              'fulltext_assessed', 'fulltext_excluded', 'fulltext_uncertain', 'included')
    ident_ok = (pr.get('identified') == (pr.get('duplicates_removed') or 0) + (pr.get('screened') or 0)
                and pr.get('screened') == (pr.get('title_abstract_excluded') or 0) + (pr.get('title_abstract_uncertain') or 0) + (pr.get('fulltext_assessed') or 0)
                and pr.get('fulltext_assessed') == (pr.get('fulltext_excluded') or 0) + (pr.get('fulltext_uncertain') or 0) + (pr.get('included') or 0))
    chk('prisma_identities', ident_ok and bool(pr.get('consistent')),
        ', '.join(k + '=' + str(pr.get(k)) for k in counts))

    rounds = (result.get('screening') or {}).get('rounds') or {}
    ta = rounds.get('title_abstract') or []
    ft = rounds.get('fulltext') or []
    recomp = {'screened': len(ta),
              'title_abstract_excluded': sum(1 for d in ta if d.get('decision') == 'exclude'),
              'title_abstract_uncertain': sum(1 for d in ta if d.get('decision') == 'uncertain'),
              'fulltext_assessed': len(ft),
              'fulltext_excluded': sum(1 for d in ft if d.get('decision') == 'exclude'),
              'fulltext_uncertain': sum(1 for d in ft if d.get('decision') == 'uncertain'),
              'included': sum(1 for d in ft if d.get('decision') == 'include')}
    match_ok = all(pr.get(k) == v for k, v in recomp.items())
    chk('prisma_counts_match_rounds', match_ok, 'recomputed ' + json.dumps(recomp, ensure_ascii=False))

    flow = pr.get('flow') or []
    flow_by = {b.get('box'): b for b in flow if isinstance(b, dict)}
    expect = {'identification': pr.get('identified'), 'duplicates_removed': pr.get('duplicates_removed'),
              'screened': pr.get('screened'), 'title_abstract_excluded': pr.get('title_abstract_excluded'),
              'title_abstract_uncertain': pr.get('title_abstract_uncertain'),
              'fulltext_assessed': pr.get('fulltext_assessed'), 'fulltext_excluded': pr.get('fulltext_excluded'),
              'fulltext_uncertain': pr.get('fulltext_uncertain'), 'included': pr.get('included')}
    flow_ok = bool(flow) and all(flow_by.get(k, {}).get('n') == v for k, v in expect.items())
    ex_ids = pr.get('excluded_ids') or {}
    ta_exc_ids = sorted(d.get('record_id') for d in ta if d.get('decision') == 'exclude')
    ft_exc_ids = sorted(d.get('record_id') for d in ft if d.get('decision') == 'exclude')
    flow_ok = flow_ok and sorted(ex_ids.get('title_abstract') or []) == ta_exc_ids
    flow_ok = flow_ok and sorted(ex_ids.get('fulltext') or []) == ft_exc_ids
    flow_ok = flow_ok and sorted(flow_by.get('included', {}).get('ids') or []) == sorted(d.get('record_id') for d in ft if d.get('decision') == 'include')
    flow_ok = flow_ok and sorted(flow_by.get('title_abstract_excluded', {}).get('ids') or []) == ta_exc_ids
    flow_ok = flow_ok and sorted(flow_by.get('fulltext_excluded', {}).get('ids') or []) == ft_exc_ids
    chk('prisma_flow_consistent', flow_ok,
        'flow_boxes=' + str(len(flow)) + ', excluded_ids_ta=' + str(len(ex_ids.get('title_abstract') or [])) + ', excluded_ids_ft=' + str(len(ex_ids.get('fulltext') or [])))

    inc_ids = list(pr.get('included_ids') or [])
    ft_inc = [d.get('record_id') for d in ft if d.get('decision') == 'include']
    matrix_ids = [row.get('record_id') for row in (result.get('evidence_matrix') or [])]
    q_ids = [a.get('record_id') for a in ((result.get('quality_appraisal') or {}).get('assessments') or [])]
    src_ids = [s.get('record_id') for s in (result.get('sources') or []) if s.get('screening_decision') == 'include']
    inc_ok = (set(inc_ids) == set(ft_inc) == set(matrix_ids) == set(q_ids) == set(src_ids)
              and len(inc_ids) == len(set(inc_ids)) and len(matrix_ids) == len(inc_ids) and len(q_ids) == len(inc_ids))
    chk('included_consistency', inc_ok, 'included=' + ', '.join(inc_ids) if inc_ids else 'no included records')

    bad = []
    for stage, lst in (('title_abstract', ta), ('fulltext', ft)):
        for d in lst:
            dec = d.get('decision')
            if dec == 'exclude' and not (d.get('reason_code') and clean_text(d.get('reason'), False)):
                bad.append(str(d.get('record_id')) + '@' + stage)
            if dec == 'uncertain' and not d.get('reason_code'):
                bad.append(str(d.get('record_id')) + '@' + stage)
            if dec == 'include' and d.get('reason_code'):
                bad.append(str(d.get('record_id')) + '@' + stage)
    chk('decisions_have_reasons', not bad, ('bad: ' + ', '.join(bad)) if bad else 'every exclude/uncertain decision carries a reason code and text')

    bound_bad = []
    for stage, lst in (('title_abstract', ta), ('fulltext', ft)):
        for d in lst:
            if d.get('decision') == 'include' and d.get('reviewer') == 'rule_engine':
                if not d.get('evidence'):
                    bound_bad.append(str(d.get('record_id')) + '@' + stage + ':missing_evidence')
                if not d.get('matched_criteria'):
                    bound_bad.append(str(d.get('record_id')) + '@' + stage + ':missing_matched_criteria')
    chk('include_decisions_bound', not bound_bad, ('unbound: ' + ', '.join(bound_bad[:8])) if bound_bad else 'every rule-engine include decision carries matched criteria and a text-grounded evidence locator')

    ded = result.get('deduplication') or {}
    uniq_ids = (result.get('screening') or {}).get('deduplicated_input_ids') or []
    dup_ok = (ded.get('identified') == (ded.get('unique') or 0) + (ded.get('duplicates_removed') or 0)
              and ded.get('unique') == len(uniq_ids)
              and ded.get('duplicates_removed') == len(ded.get('duplicates') or []))
    chk('dedupe_accounting', dup_ok, 'identified=' + str(ded.get('identified')) + ', unique=' + str(ded.get('unique')) + ', duplicates=' + str(ded.get('duplicates_removed')))

    ta_ids = [d.get('record_id') for d in ta]
    ft_ids = [d.get('record_id') for d in ft]
    cov_ok = (sorted(ta_ids) == sorted(uniq_ids) and len(ta_ids) == len(set(ta_ids))
              and sorted(ft_ids) == sorted(d.get('record_id') for d in ta if d.get('decision') == 'include') and len(ft_ids) == len(set(ft_ids)))
    chk('screening_round_coverage', cov_ok, 'ta_entries=' + str(len(ta)) + ', ft_entries=' + str(len(ft)) + ', unique_inputs=' + str(len(uniq_ids)))

    qbad = []
    for a in ((result.get('quality_appraisal') or {}).get('assessments') or []):
        rid = a.get('record_id')
        dims = a.get('dimensions') or []
        sc = [d.get('score') for d in dims]
        if a.get('basis') in ('metadata_only', 'title'):
            if a.get('grade') != 'not_assessable' and a.get('source') != 'case_provided':
                qbad.append(str(rid))
            continue
        if a.get('grade') == 'not_assessable':
            if a.get('total') not in (None, 0):
                qbad.append(str(rid))
            continue
        if a.get('total') is None:
            qbad.append(str(rid))
            continue
        if any(s is None for s in sc):
            if not (a.get('source') == 'agent_override' and all(s is None for s in sc) and a.get('total') == 0):
                qbad.append(str(rid))
            continue
        if sum(sc) != a.get('total'):
            qbad.append(str(rid))
            continue
        expect = 'high' if a['total'] >= 8 else ('moderate' if a['total'] >= 5 else 'low')
        if a.get('provisional') and a.get('basis') != 'agent_override' and expect == 'high':
            expect = 'moderate'
        if expect != a.get('grade'):
            qbad.append(str(rid))
    chk('quality_totals_and_grades', not qbad, ('inconsistent: ' + ', '.join(qbad)) if qbad else 'all grade totals and bands recompute correctly')

    if records is None:
        chk('evidence_grounding', True, 'skipped: case records not supplied; pass the case file to verify quote offsets', skipped=True)
    else:
        rec_by = {r['id']: r for r in records}
        seen = set()
        stats = {'ok': 0, 'mismatch': [], 'unverifiable': []}

        def check_one(rid, locator, quote):
            if quote is None or quote == '':
                return
            key = (rid, str(locator), quote)
            if key in seen:
                return
            seen.add(key)
            rec = rec_by.get(rid)
            if rec is None:
                stats['mismatch'].append(str(rid) + ': record not found')
                return
            st, dt = _verify_evidence_item(rec, locator, quote)
            if st == 'ok':
                stats['ok'] += 1
            elif st == 'mismatch':
                stats['mismatch'].append(str(rid) + ': ' + dt)
            elif st == 'unverifiable':
                stats['unverifiable'].append(str(rid) + ': ' + dt)

        for s in result.get('sources') or []:
            rid = s.get('record_id')
            for loc in s.get('locators') or []:
                check_one(rid, loc.get('locator'), loc.get('quote'))
        for c in (result.get('synthesis') or {}).get('claims') or []:
            for ev in c.get('evidence') or []:
                check_one(ev.get('record_id'), ev.get('locator'), ev.get('quote'))
        for row in result.get('evidence_matrix') or []:
            for item in (row.get('fields') or {}).values():
                if isinstance(item, dict):
                    check_one(row.get('record_id'), item.get('locator'), item.get('quote'))
        mism = stats['mismatch']
        chk('evidence_grounding', not mism,
            'verified_quotes=' + str(stats['ok']) + ', mismatches=' + str(len(mism)) + ('; first: ' + mism[0][:140] if mism else ''))
        chk('evidence_unverifiable_declared', True,
            'unverifiable_quotes=' + str(len(stats['unverifiable'])) + ' (case-provided or agent override values not present in record text)' + ('; first: ' + stats['unverifiable'][0][:120] if stats['unverifiable'] else ''))

    con = result.get('contract') or {}
    cfields = con.get('fields') or []
    missing_c = [f.get('name') for f in cfields if not f.get('present') and f.get('required', True)]
    chk('contract_fields_present', not missing_c,
        ('missing contract fields: ' + ', '.join(str(x) for x in missing_c)) if missing_c else ('declared contract fields: ' + str(len(cfields))))

    chk('status_declared', result.get('status') in ('ok', 'partial', 'failed'), 'status=' + str(result.get('status')))
    failed = [c['id'] for c in checks if not c['ok']]
    passed = [c['id'] for c in checks if c['ok'] and not c.get('skipped')]
    return {'ok': not failed, 'checks_total': len(checks), 'checks_passed': len(passed), 'failed': failed,
            'skipped': [c['id'] for c in checks if c.get('skipped')], 'checks': checks,
            'method': 'Deterministic structural and grounding self-checks; quote grounding compares locator offsets with record title/abstract/fulltext text.'}


def _cell(v, limit=90):
    s = v if isinstance(v, str) else ('' if v is None else str(v))
    s = s.replace('\r', ' ').replace('\n', ' ').replace('|', '\\|')
    s = re.sub(r'\s+', ' ', s).strip()
    return s if len(s) <= limit else s[:limit - 3] + '...'


def build_report(result):
    """Render a compact human-readable Markdown report from the structured result."""
    zh = result.get('language') == 'zh'
    pr = result.get('prisma') or {}
    rq = (result.get('research_question') or {}).get('text') or ''
    proto = result.get('protocol') or {}
    scope = proto.get('scope') or {}
    search = result.get('search_strategy') or {}
    syn = result.get('synthesis') or {}
    lines = ['# ' + ('系统文献综述执行报告' if zh else 'Systematic Literature Review Report'), '']
    lines.append('- **Case ID**: ' + str(result.get('case_id')) + ' | **Skill**: ' + str(result.get('skill')) + ' v' + str(result.get('skill_version')) + ' | **Status**: ' + str(result.get('status')))
    if proto.get('title'):
        lines.append('- **Title**: ' + _cell(proto.get('title'), 200))
    lines.append(('- **研究问题**: ' if zh else '- **Research question**: ') + (_cell(rq, 400) if rq else ('未提供（见不确定性）' if zh else 'not provided (see uncertainty)')))
    lines.append('')
    if result.get('executive_summary'):
        lines.append('## 0. ' + ('执行摘要' if zh else 'Executive summary'))
        lines.append(_cell(result.get('executive_summary'), 1600))
        lines.append('')
    lines.append('## 1. ' + ('方案与标准' if zh else 'Protocol and criteria'))
    if zh:
        lines.append('- 显式标准 ' + str(proto.get('explicit_criteria_count')) + ' 条，派生标准 ' + str(proto.get('derived_criteria_count')) + ' 条；版本 ' + str(proto.get('criteria_version')))
    else:
        lines.append('- Explicit criteria: ' + str(proto.get('explicit_criteria_count')) + ', derived: ' + str(proto.get('derived_criteria_count')) + ', version ' + str(proto.get('criteria_version')))
    sc = []
    if scope.get('year_min') is not None or scope.get('year_max') is not None:
        sc.append(('年份 ' if zh else 'years ') + str(scope.get('year_min')) + '-' + str(scope.get('year_max')))
    if scope.get('language'):
        sc.append(('语言 ' if zh else 'languages ') + ','.join(scope.get('language')))
    if scope.get('study_types'):
        sc.append(('设计 ' if zh else 'designs ') + ','.join(scope.get('study_types')))
    if scope.get('fulltext_required') is not None:
        sc.append(('需全文 ' if zh else 'fulltext required ') + str(scope.get('fulltext_required')))
    lines.append(('- 范围: ' if zh else '- Scope: ') + ('; '.join(sc) if sc else ('未声明' if zh else 'not declared')))
    for c in proto.get('criteria') or []:
        if zh:
            tag = '排除' if c.get('type') == 'exclude' else '纳入'
        else:
            tag = 'exclude' if c.get('type') == 'exclude' else 'include'
        lines.append('- [' + str(c.get('id')) + '] ' + tag + ': ' + _cell(c.get('clause'), 160))
    lines.append('')
    lines.append('## 2. ' + ('检索策略' if zh else 'Search strategy'))
    pq = search.get('provided_queries') or []
    lines.append(('- 提供检索式 ' if zh else '- Provided queries: ') + str(len(pq)) + (' 条；执行状态: ' if zh else '; execution status: ') + str(search.get('execution_status')))
    for p in pq[:5]:
        lines.append('  - `' + _cell(p.get('query'), 180) + '` -> hits ' + str(len(p.get('hits') or [])) + (', included hits ' if not zh else '，命中纳入 ') + str(len(p.get('hits_included') or [])) + (', misses included ' if not zh else '，漏检纳入 ') + str(len(p.get('misses_included') or [])) + ('' if p.get('ok') else ' (parse error)'))
    if search.get('proposed_query'):
        lines.append(('- 建议检索式（未执行）: ' if zh else '- Proposed query (not executed): ') + '`' + _cell((search.get('proposed_query') or {}).get('query'), 180) + '`')
    lines.append('')
    lines.append('## 3. ' + ('去重、筛选与 PRISMA' if zh else 'Deduplication, screening and PRISMA'))
    if zh:
        lines.append('- 识别 ' + str(pr.get('identified')) + '，去重 ' + str(pr.get('duplicates_removed')) + '，初筛 ' + str(pr.get('screened')) + '，初筛排除 ' + str(pr.get('title_abstract_excluded')) + '，初筛存疑 ' + str(pr.get('title_abstract_uncertain')) + '，全文评估 ' + str(pr.get('fulltext_assessed')) + '，全文排除 ' + str(pr.get('fulltext_excluded')) + '，纳入 ' + str(pr.get('included')) + '；恒等式成立: ' + str(bool(pr.get('consistent'))))
    else:
        lines.append('- identified ' + str(pr.get('identified')) + ', duplicates ' + str(pr.get('duplicates_removed')) + ', screened ' + str(pr.get('screened')) + ', ta excluded ' + str(pr.get('title_abstract_excluded')) + ', ta uncertain ' + str(pr.get('title_abstract_uncertain')) + ', fulltext assessed ' + str(pr.get('fulltext_assessed')) + ', ft excluded ' + str(pr.get('fulltext_excluded')) + ', included ' + str(pr.get('included')) + '; identities hold: ' + str(bool(pr.get('consistent'))))
    er = pr.get('excluded_reasons') or {}
    if er.get('title_abstract'):
        lines.append(('- 初筛排除原因: ' if zh else '- Title/abstract exclusion reasons: ') + ', '.join(str(k) + '=' + str(v) for k, v in sorted(er.get('title_abstract', {}).items())))
    if er.get('fulltext'):
        lines.append(('- 全文排除原因: ' if zh else '- Full-text exclusion reasons: ') + ', '.join(str(k) + '=' + str(v) for k, v in sorted(er.get('fulltext', {}).items())))
    lines.append('')
    rows = result.get('evidence_matrix') or []
    lines.append('## 4. ' + ('纳入研究与证据矩阵' if zh else 'Included studies and evidence matrix'))
    if rows:
        if zh:
            lines.append('| 编号 | 年份 | 设计 | 质量 | 方向 | 关键发现 |')
        else:
            lines.append('| ID | Year | Type | Quality | Direction | Key finding |')
        lines.append('|---|---|---|---|---|---|')
        for row in rows:
            cit = row.get('citation') or {}
            q = row.get('quality') or {}
            f = row.get('fields') or {}
            kf = (f.get('key_finding') or {}).get('value') if isinstance(f.get('key_finding'), dict) else ''
            dr = (f.get('direction') or {}).get('value') if isinstance(f.get('direction'), dict) else ''
            lines.append('| ' + _cell(row.get('record_id'), 20) + ' | ' + str(cit.get('year')) + ' | ' + _cell(cit.get('type'), 24) + ' | ' + str(q.get('grade')) + ' (' + str(q.get('total')) + '/' + str(q.get('max')) + ') | ' + _cell(dr, 16) + ' | ' + _cell(kf or '', 100) + ' |')
    else:
        lines.append('无纳入研究。' if zh else 'No included studies.')
    lines.append('')
    lines.append('## 5. ' + ('证据综合、冲突与置信度' if zh else 'Synthesis, conflicts and confidence'))
    for c in syn.get('claims') or []:
        if c.get('type') == 'material_fact':
            tag = '事实' if zh else 'fact'
        elif c.get('type') == 'uncertain':
            tag = '不确定' if zh else 'uncertain'
        else:
            tag = '推断' if zh else 'inference'
        lines.append('- [' + str(c.get('id')) + '][' + tag + '][' + str(c.get('confidence')) + '] ' + _cell(c.get('statement'), 300))
    if not (syn.get('claims') or []):
        lines.append('未能生成综合结论。' if zh else 'No claims could be generated.')
    for cf in result.get('conflicts') or []:
        lines.append(('- 冲突 ' if zh else '- Conflict ') + str(cf.get('id')) + ' (' + str(cf.get('type')) + '): ' + _cell(cf.get('outcome'), 80) + ' [' + ', '.join(str(it.get('record_id', '')) for it in cf.get('records') or []) + ']')
    lines.append('')
    lines.append('## 6. ' + ('研究空白与不确定性' if zh else 'Research gaps and uncertainty'))
    for g in result.get('research_gaps') or []:
        lines.append('- ' + str(g.get('id')) + ' [' + str(g.get('type')) + '] ' + _cell(g.get('detail'), 220))
    unc = result.get('uncertainty') or []
    types = {}
    for u in unc:
        types[u.get('type')] = types.get(u.get('type'), 0) + 1
    if zh:
        lines.append('- 不确定性条目 ' + str(len(unc)) + ' 条: ' + ', '.join(str(k) + '=' + str(v) for k, v in sorted(types.items())))
    else:
        lines.append('- Uncertainty items: ' + str(len(unc)) + ' (' + ', '.join(str(k) + '=' + str(v) for k, v in sorted(types.items())) + ')')
    lines.append('')
    bp = result.get('bounded_proposal') or {}
    cons = result.get('constraints') or []
    if bp or cons:
        lines.append('## 7. ' + ('有界建议与约束（仅限所给语料）' if zh else 'Bounded proposal and constraints (supplied corpus only)'))
        for st in (bp.get('proposed_next_steps') or [])[:12]:
            lines.append('- [' + str(st.get('id')) + '][' + str(st.get('kind')) + '] ' + _cell(st.get('action'), 300) + ' -> ' + ', '.join(str(x) for x in (st.get('linked_to') or [])[:6]))
        for k in cons[:14]:
            lines.append('- (' + str(k.get('type')) + ') ' + _cell(k.get('constraint'), 220))
        lines.append('')
    ver = result.get('verification') or {}
    lines.append('## 8. ' + ('自检' if zh else 'Self-verification'))
    lines.append('- ' + ('检查通过 ' if zh else 'checks passed ') + str(ver.get('checks_passed')) + '/' + str(ver.get('checks_total')) + ('，失败: ' if zh else ', failed: ') + (', '.join(ver.get('failed') or []) or 'none'))
    return '\n'.join(lines) + '\n'


def failed_result(case_path, error, overrides=None):
    """Honest failed result with all default sections present (used when the case cannot be parsed)."""
    stem = Path(case_path).stem if case_path else 'unknown'
    empty_pr = {'identified': 0, 'duplicates_removed': 0, 'screened': 0, 'title_abstract_excluded': 0,
                'title_abstract_uncertain': 0, 'fulltext_assessed': 0, 'fulltext_excluded': 0,
                'fulltext_uncertain': 0, 'included': 0, 'excluded_reasons': {'title_abstract': {}, 'fulltext': {}},
                'excluded_reason_ids': {'title_abstract': {}, 'fulltext': {}},
                'excluded_ids': {'title_abstract': [], 'fulltext': []},
                'fulltext_missing': 0, 'fulltext_missing_ids': [], 'duplicate_ids': [], 'flow': [],
                'identities': [], 'consistent': False, 'included_ids': [], 'uncertain_ids': []}
    out = {
        'case_id': stem, 'skill': SKILL, 'skill_version': SKILL_VERSION, 'status': 'failed',
        'status_detail': 'Case could not be processed: ' + str(error)[:400], 'language': 'en',
        'research_question': {'text': '', 'language': 'en', 'source': 'missing', 'is_empty': True},
        'question_breakdown': {'question': '', 'framework': 'none', 'population': '', 'intervention': '', 'comparison': '',
                              'outcome': '', 'context': '', 'study_designs': [], 'timeframe': {'from': None, 'to': None},
                              'languages': [], 'concepts': [], 'method': '', 'decomposition_status': 'missing_question'},
        'executive_summary': 'No review was produced because the case could not be parsed: ' + str(error)[:300],
        'protocol': {'review_type': 'systematic_literature_review', 'criteria': [], 'unchecked_clauses': []},
        'search_strategy': {'provided_queries': [], 'proposed_query': None, 'execution_status': 'not_run', 'notes': ['Pipeline did not run.']},
        'deduplication': {'identified': 0, 'unique': 0, 'duplicates_removed': 0, 'duplicates': [], 'possible_duplicates': [], 'clusters': [], 'method_counts': {}},
        'screening': {'rounds': {'title_abstract': [], 'fulltext': []}, 'disagreements': [], 'override_issues': [], 'override_changes': [], 'reason_catalog': {}, 'excluded_reason_ids': {'title_abstract': {}, 'fulltext': {}}, 'deduplicated_input_ids': []},
        'prisma': empty_pr, 'quality_appraisal': {'assessments': [], 'summary': {'included_appraised': 0, 'grades': {}, 'basis_counts': {}, 'provisional_ids': []}},
        'evidence_matrix': [], 'synthesis': {'claims': [], 'summary': {'included': 0}},
        'confidence': {'level': 'uncertain', 'inference_claim_confidence': {}}, 'conflicts': [], 'research_gaps': [],
        'constraints': [], 'bounded_proposal': {'proposal_type': 'evidence_bounded_next_step_proposal', 'basis': 'supplied_corpus_only', 'proposed_next_steps': [], 'not_claimed': ['No review was produced.'], 'approval_gates': []},
        'uncertainty': [{'id': 'U01', 'type': 'pipeline_failed', 'detail': str(error)[:400], 'record_ids': [], 'effect_on_conclusion': 'No review was produced.'}],
        'sources': [], 'records': [],
        'materials': {'files_discovered': [], 'discovered_count': 0, 'fulltext_loaded_ids': [], 'extraction_methods': [], 'unreadable_fulltext_ids': []},
        'report': '# Systematic Literature Review Report\n\nStatus: failed. ' + str(error)[:300] + '\n',
        'verification': {'ok': False, 'checks_total': 1, 'checks_passed': 0, 'failed': ['case_parsed'], 'skipped': [], 'checks': [{'id': 'case_parsed', 'ok': False, 'detail': str(error)[:300]}]},
        'contract': {'declared': False, 'fields': [], 'unresolved_fields': []},
        'change_log': [{'id': 'CH01', 'type': 'failure', 'detail': str(error)[:400]}],
    }
    if isinstance(overrides, dict) and isinstance(overrides.get('contract_fields'), dict):
        for k, v in overrides['contract_fields'].items():
            out[k] = v
    return out
