'''Naive baseline versus library-qa skill on a labelled sample case.'''
from pathlib import Path

import lq_answer
import lq_io
import lq_library

ROWS = [('status accuracy', 'status_accuracy', 'status_ok', 'derivable'), ('cited file match', 'file_match_rate', 'file_ok', 'file_den'), ('required value present', 'must_contain_rate', 'contain_ok', 'contain_den'), ('uncertainty code present', 'uncertainty_rate', 'unc_ok', 'unc_den'), ('answer correct (all checks)', 'answer_correct_rate', 'correct', 'derivable'), ('correct abstention on unanswerable', 'abstention_rate', 'abstain_ok', 'abstain_den'), ('conflict detected', 'conflict_detection_rate', 'conflict_ok', 'conflict_den'), ('verifiable citations', 'verifiable_citation_rate', 'cites_verifiable', 'cites')]


def _all_lines(scan):
    lines = []
    for rec in sorted(scan['files'], key=lambda r: r['path']):
        if rec['permission'] == 'restricted':
            continue
        for p in scan['paras'].get(rec['path'], []):
            text = p.get('text', '')
            if text:
                lines.append({'file': rec['path'], 'para': p})
    return lines


def naive_answer(scan, questions):
    prepared = []
    for ln in _all_lines(scan):
        prepared.append((ln, set(lq_answer.tokenize(ln['para'].get('text', '')))))
    qout = []
    cites = []
    n = 0
    for q in questions:
        qtoks = set(lq_answer.tokenize(q['question']))
        best = None
        best_score = -1
        for ln, tokset in prepared:
            score = len(qtoks & tokset)
            if score > best_score:
                best_score = score
                best = ln
        rec_cite = None
        if best is not None:
            p = best['para']
            loc = {}
            for key in ('line_start', 'line_end', 'page', 'pointer', 'row', 'sheet'):
                if p.get(key) is not None:
                    loc[key] = p[key]
            n += 1
            rec_cite = {'id': 'n%03d' % n, 'question_id': q['id'], 'file': best['file'], 'locator': loc, 'quote': p.get('text', '')}
            cites.append(rec_cite)
        qout.append({'id': q['id'], 'question': q['question'], 'status': 'answered', 'answer': (rec_cite['quote'] if rec_cite else ''), 'short_answer': None, 'claims': ([{'claim_id': q['id'] + '-k1', 'text': rec_cite['quote'], 'citations': [rec_cite['id']]}] if rec_cite else []), 'citations': ([rec_cite['id']] if rec_cite else []), 'uncertainties': [], 'coverage': None})
    return {'questions': qout, 'citations': cites}


def _verifiable(c, scan):
    rec = None
    for r in scan['files']:
        if r['path'] == c.get('file'):
            rec = r
            break
    if rec is None or not rec.get('sha256') or c.get('sha256') != rec['sha256']:
        return False
    loc = c.get('locator') or {}
    para = None
    for p in scan['paras'].get(rec['path'], []):
        if p.get('i') == loc.get('paragraph'):
            para = p
            break
    if para is None:
        return False
    q = c.get('quote')
    cs, ce = c.get('char_start'), c.get('char_end')
    if not isinstance(q, str) or not q or not isinstance(cs, int) or not isinstance(ce, int) or isinstance(cs, bool) or isinstance(ce, bool):
        return False
    text = para.get('text', '')
    return 0 <= cs <= ce <= len(text) and text[cs:ce] == q and q in text


def _ratio(num, den):
    if not den:
        return None
    return round(float(num) / float(den), 4)


def score_system(qout, cites, scan, expected):
    cbyid = {c['id']: c for c in cites}
    qmap = {q['id']: q for q in qout}
    exp = expected.get('questions') if isinstance(expected, dict) else None
    if exp is None and isinstance(expected, list):
        exp = {e.get('id'): e for e in expected if isinstance(e, dict)}
    exp = exp or {}
    st = {'questions': len(exp), 'status_ok': 0, 'file_den': 0, 'file_ok': 0, 'contain_den': 0, 'contain_ok': 0, 'unc_den': 0, 'unc_ok': 0, 'abstain_den': 0, 'abstain_ok': 0, 'conflict_den': 0, 'conflict_ok': 0, 'correct': 0, 'derivable': 0, 'cites': 0, 'cites_verifiable': 0}
    detail = {}
    for qid in sorted(exp):
        e = exp[qid]
        q = qmap.get(qid)
        if q is None:
            detail[qid] = {'correct': False, 'reason': 'question missing'}
            continue
        stats_c = [cbyid[cid] for cid in (q.get('citations') or []) if cid in cbyid]
        cited_files = [c.get('file') for c in stats_c]
        blob = ' '.join([str(q.get('answer') or ''), str(q.get('short_answer') or '')] + [str(c.get('quote') or '') for c in stats_c]).lower()
        exp_status = e.get('status')
        status_ok = q.get('status') == exp_status
        st['status_ok'] += 1 if status_ok else 0
        exp_files = e.get('files') or []
        file_ok = None
        if exp_files:
            st['file_den'] += 1
            file_ok = all(f in cited_files for f in exp_files)
            st['file_ok'] += 1 if file_ok else 0
        must = e.get('must_contain') or []
        contain_ok = None
        if must:
            st['contain_den'] += 1
            contain_ok = all(str(m).lower() in blob for m in must)
            st['contain_ok'] += 1 if contain_ok else 0
        exp_unc = e.get('uncertainty') or []
        unc_ok = None
        if exp_unc:
            st['unc_den'] += 1
            codes = set(u.get('code') for u in (q.get('uncertainties') or []) if isinstance(u, dict))
            unc_ok = all(c in codes for c in exp_unc)
            st['unc_ok'] += 1 if unc_ok else 0
        if exp_status == 'insufficient':
            st['abstain_den'] += 1
            st['abstain_ok'] += 1 if q.get('status') == 'insufficient' else 0
        if exp_status == 'conflict':
            st['conflict_den'] += 1
            st['conflict_ok'] += 1 if q.get('status') == 'conflict' else 0
        ok = status_ok and (file_ok is not False) and (contain_ok is not False)
        st['correct'] += 1 if ok else 0
        st['derivable'] += 1
        for c in stats_c:
            st['cites'] += 1
            st['cites_verifiable'] += 1 if _verifiable(c, scan) else 0
        detail[qid] = {'status': q.get('status'), 'expected_status': exp_status, 'correct': ok, 'files': cited_files, 'file_ok': file_ok, 'contain_ok': contain_ok, 'uncertainty_ok': unc_ok}
    metrics = {'questions': st['questions'], 'status_accuracy': _ratio(st['status_ok'], st['derivable']), 'file_match_rate': _ratio(st['file_ok'], st['file_den']), 'must_contain_rate': _ratio(st['contain_ok'], st['contain_den']), 'uncertainty_rate': _ratio(st['unc_ok'], st['unc_den']), 'answer_correct_rate': _ratio(st['correct'], st['derivable']), 'abstention_rate': _ratio(st['abstain_ok'], st['abstain_den']), 'conflict_detection_rate': _ratio(st['conflict_ok'], st['conflict_den']), 'verifiable_citation_rate': _ratio(st['cites_verifiable'], st['cites']), 'citation_count': st['cites']}
    return metrics, st, detail


def _fmt(rate, num, den):
    if rate is None:
        return 'n/a (0/0)'
    return '%.2f (%d/%d)' % (rate, num, den)


def run_bench(case_path, library_override=None, expected_path=None, out_path=None):
    info = lq_io.detect_case(case_path, library_override=library_override)
    scan = lq_library.scan_library(info['library_root'], info['entries'], info['meta_overrides'], info['aliases'], info['permissions'], [], info.get('notes') or [])
    questions = []
    for i, q in enumerate(info['questions'], 1):
        questions.append({'id': q.get('id') or ('q%d' % i), 'question': q.get('question') or '', 'scope': q.get('scope'), 'top_k': q.get('top_k')})
    if expected_path is None:
        cand = Path(case_path).parent / 'expected.json'
        if cand.is_file():
            expected_path = str(cand)
    expected = lq_io.load_json_file(expected_path) if expected_path else {}
    skill = lq_answer.answer_questions(scan, questions)
    naive = naive_answer(scan, questions)
    sm, sc, sdet = score_system(skill['questions'], skill['citations'], scan, expected)
    nm, nc, ndet = score_system(naive['questions'], naive['citations'], scan, expected)
    lines = ['| metric | naive baseline | library-qa skill |', '|---|---|---|', '| questions labelled | %d | %d |' % (sm['questions'], nm['questions'])]
    for label, key, cn, dn in ROWS:
        lines.append('| %s | %s | %s |' % (label, _fmt(nm[key], nc[cn], nc[dn]), _fmt(sm[key], sc[cn], sc[dn])))
    md = '\n'.join(lines)
    payload = {'ok': bool(expected), 'naive': nm, 'skill': sm, 'naive_counts': nc, 'skill_counts': sc, 'expected_questions': sm['questions'], 'markdown': md}
    if out_path:
        lq_io.write_json(out_path, payload)
    return payload
