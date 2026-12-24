# Verification, naive baseline, synthetic demo and CLI (writing-hedging-remove).
# Standard library only; offline; deterministic.
import json
import re
import sys
from pathlib import Path
import hx_lexicon as LX
import hx_text as TX
from hx_case import CaseError, load_case, read_json, parse_records
from hx_analyze import analyze_case, apply_plan_to_draft, build_result, plan_markdown, PROTECT_TAGS

STATUS_OK = ('complete', 'partial', 'needs_review', 'incomplete')
DELETED_MARKERS = ('', '-', 'deleted', '[deleted]', 'removed', '删除', '（删除）', '(删除)', '无')
HEDGE_RESIDUAL_TAGS = ('vague_retreat', 'overclaim_retreat', 'absolute_claim', 'stacked_hedge', 'repeated_weakening')


def write_json(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf8', newline='\n')


TEXT_ALIASES = ('revised_text', 'text', 'revised_draft')


def _has_contract_field(result, name):
    cur = result
    found = True
    for part in str(name).split('.'):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            found = False
            break
    if found:
        return True
    if str(name) in ('result', 'result.text'):
        if isinstance(result.get('result'), str):
            return str(name) == 'result'
        return any(isinstance(result.get(k), str) for k in TEXT_ALIASES)
    return False


def extract_result_fields(result):
    if not isinstance(result, dict):
        raise CaseError('result JSON must be an object at the top level')
    res = result.get('result')
    text = None
    changes = None
    if isinstance(res, dict):
        for k in ('text', 'revised_text', 'revised_draft', 'content'):
            if isinstance(res.get(k), str):
                text = res[k]
                break
        for k in ('changes', 'major_changes', 'change_log'):
            if isinstance(res.get(k), list):
                changes = res[k]
                break
    elif isinstance(res, str):
        text = res
    if text is None:
        for k in ('revised_text', 'text', 'revised_draft'):
            if isinstance(result.get(k), str):
                text = result[k]
                break
    if changes is None:
        for k in ('changes', 'major_changes', 'change_log'):
            if isinstance(result.get(k), list):
                changes = result[k]
                break
    return {'case_id': result.get('case_id'), 'text': text, 'changes': changes, 'evidence': result.get('evidence'), 'status': result.get('status'), 'uncertainties': result.get('uncertainties'), 'raw': result}


def _change_field(change, keys):
    for k in keys:
        if k in change and change[k] not in (None, ''):
            return change[k]
    return None


def _change_refs(change):
    ev = change.get('evidence')
    if ev is None:
        ev = change.get('basis', change.get('refs', change.get('support')))
    refs = []
    if isinstance(ev, str):
        refs = [x.strip() for x in re.split(r'[,;]', ev) if x.strip()]
    elif isinstance(ev, list):
        for item in ev:
            if isinstance(item, str):
                refs.append(item)
            elif isinstance(item, dict):
                r = item.get('ref') or item.get('id') or item.get('rule')
                refs.append(str(r) if r else '__inline__')
    elif isinstance(ev, dict):
        r = ev.get('ref') or ev.get('id')
        if r:
            refs.append(str(r))
    return refs


def verify_result(case, result):
    checks = []
    errors = []
    warnings = []

    def check(name, ok, detail, severity='error'):
        checks.append({'name': name, 'ok': bool(ok), 'level': 'ok' if ok else severity, 'detail': detail})
        if not ok:
            if severity == 'error':
                errors.append(name + ': ' + detail)
            else:
                warnings.append(name + ': ' + detail)
        return ok

    plan = analyze_case(case)
    original = case['draft']
    f = extract_result_fields(result)
    check('case_id', f['case_id'] is not None and str(f['case_id']) == str(case['case_id']), 'expected ' + str(case['case_id']) + ', got ' + str(f['case_id']))
    text = f['text'] if isinstance(f['text'], str) else ''
    check('result_text_present', len(text.strip()) > 0, 'revised draft text is missing or empty')
    status = f['status']
    check('status_valid', status in STATUS_OK, 'status must be one of ' + ', '.join(STATUS_OK) + '; got ' + str(status))
    unc = f['uncertainties']
    unc_list = unc if isinstance(unc, list) else []
    check('uncertainties_list', isinstance(unc, list), 'uncertainties must be a list')
    if status in ('partial', 'needs_review', 'incomplete'):
        check('uncertainties_nonempty_for_partial', len(unc_list) > 0, 'partial/review status needs at least one uncertainty item')
    if status == 'complete' and len(unc_list) > 0:
        check('status_matches_uncertainties', False, 'status is complete but uncertainties is not empty', 'warning')
    ev = f['evidence']
    ev_list = ev if isinstance(ev, list) else []
    check('evidence_list', isinstance(ev, list) and len(ev_list) > 0, 'evidence must be a non-empty list of traceable entries')
    refs_index = {}
    for i, item in enumerate(ev_list):
        if isinstance(item, dict):
            r = item.get('ref') or item.get('id') or ('EVID-' + str(i + 1))
            refs_index[str(r)] = item
            if not (item.get('source') or item.get('type')):
                warnings.append('evidence entry ' + str(r) + ' lacks a source label')
        else:
            refs_index[str(item)] = {'ref': str(item)}
    orig_nums = set(TX.extract_numbers(original))
    rev_nums = set(TX.extract_numbers(text))
    records = parse_records(case.get('records', []))
    rec_nums = set()
    for r in records:
        rec_nums |= r['numbers']
    missing_nums = sorted(orig_nums - rev_nums)
    check('facts_preserved', not missing_nums, 'original numbers missing from revised text: ' + ', '.join(missing_nums))
    added_nums = sorted(rev_nums - orig_nums)
    invented = [n for n in added_nums if n not in rec_nums]
    check('no_invented_numbers', not invented, 'numbers not present in the draft or records: ' + ', '.join(invented))
    from_records = [n for n in added_nums if n in rec_nums]
    if from_records:
        warnings.append('numbers added from records only: ' + ', '.join(from_records))
    orig_cits = set(TX.extract_citations(original))
    rev_cits = set(TX.extract_citations(text))
    rec_cits = set()
    for r in records:
        rec_cits |= set(TX.extract_citations(r['text']))
    missing_cits = sorted(orig_cits - rev_cits)
    check('citations_preserved', not missing_cits, 'original citations missing: ' + ', '.join(missing_cits))
    new_cits = sorted(rev_cits - orig_cits - rec_cits)
    check('no_invented_citations', not new_cits, 'citations not present in the draft or records: ' + ', '.join(new_cits))
    norm_text = TX.normalize_ws(text)
    norm_orig = TX.normalize_ws(original)
    locked = plan['permissions'].get('locked_texts', [])
    missing_locked = [q for q in locked if TX.normalize_ws(q) not in norm_text]
    check('locked_texts_preserved', not missing_locked, 'locked/verbatim text missing or altered: ' + '; '.join(x[:60] for x in missing_locked))
    sections_orig = TX.find_sections(original)
    sec_map = {s['key']: s for s in sections_orig}
    for key in plan['permissions'].get('locked_sections', []):
        sec = sec_map.get(key)
        if sec:
            body = original[sec['start']:sec['end']]
            check('locked_section_' + key, TX.normalize_ws(body) in norm_text, 'locked section changed: ' + key)
    oos = [it for it in plan['items'] if it['action'] == 'keep_out_of_scope']
    lost_oos = [it for it in oos if TX.normalize_ws(it['text']) not in norm_text]
    check('out_of_scope_preserved', not lost_oos, 'out-of-scope sentences changed or removed: ' + '; '.join('#' + str(it['index']) for it in lost_oos[:6]))
    rev_sentences = [s for s in TX.split_sentences_with_offsets(text) if not s.get('heading')]
    rev_tokens = [TX.content_tokens(s['text']) for s in rev_sentences]
    lost_prot = []
    checked_prot = 0
    for it in plan['items']:
        if it['action'] in ('keep_protected', 'trim') and any(t in PROTECT_TAGS for t in it['tags']):
            checked_prot += 1
            pt = TX.content_tokens(it['proposed_text'] if it['action'] == 'trim' and it.get('proposed_text') else it['text'])
            best = 0.0
            for rt in rev_tokens:
                c = TX.containment(pt, rt)
                if c > best:
                    best = c
            if best < 0.7:
                lost_prot.append('#' + str(it['index']) + ' (' + ','.join(t for t in it['tags'] if t in PROTECT_TAGS) + ')')
    check('protected_statements_preserved', not lost_prot, 'protected limitations/negative results/recommendations altered or removed: ' + '; '.join(lost_prot))
    changes = f['changes'] if isinstance(f['changes'], list) else None
    changed = norm_text != norm_orig
    if changes is None:
        changes = []
    if changed and not changes:
        check('changes_present', False, 'revised text differs from the draft but result.changes is missing or empty')
    elif changes and not changed:
        check('changes_present', False, 'changes are listed but the revised text is identical to the draft', 'warning')
    elif changes:
        check('changes_present', True, str(len(changes)) + ' change entries')
    bad_changes = []
    for k, ch in enumerate(changes):
        label = '#' + str(k + 1)
        if not isinstance(ch, dict):
            bad_changes.append(label + ' not an object')
            continue
        oq = _change_field(ch, ('original', 'before', 'old', 'original_text', 'from', 'quote'))
        rq = _change_field(ch, ('revised', 'after', 'new', 'revised_text', 'to'))
        reason = _change_field(ch, ('reason', 'rationale', 'why', 'explanation'))
        refs = _change_refs(ch)
        if not isinstance(oq, str) or not TX.normalize_ws(oq):
            bad_changes.append(label + ' missing original quote')
            continue
        if TX.normalize_ws(oq) not in norm_orig:
            bad_changes.append(label + ' original quote not found in draft')
        if rq is not None and isinstance(rq, str) and rq.strip().lower() not in DELETED_MARKERS:
            if TX.normalize_ws(rq) not in norm_text:
                bad_changes.append(label + ' revised quote not found in revised text')
        if not reason or not TX.normalize_ws(str(reason)):
            bad_changes.append(label + ' missing reason')
        if not refs:
            bad_changes.append(label + ' missing evidence references')
        else:
            for r in refs:
                if r != '__inline__' and r not in refs_index:
                    bad_changes.append(label + ' unknown evidence ref ' + str(r))
    check('changes_traceable', not bad_changes, '; '.join(bad_changes[:8]))
    case2 = dict(case)
    case2['draft'] = text
    plan2 = analyze_case(case2)

    def actionable(pl):
        return [it for it in pl['items'] if it['action'] in ('delete', 'rewrite', 'trim') or (it['action'] == 'review' and any(t in HEDGE_RESIDUAL_TAGS for t in it['tags']))]

    orig_actionable = actionable(plan)
    residual = actionable(plan2)
    residual_ids = ['#' + str(it['index']) + ':' + it['action'] for it in residual]
    if residual:
        check('residual_hedging_candidates', False, 'revised draft still has hedging/filler candidates: ' + ', '.join(residual_ids[:8]), 'warning')
    else:
        check('residual_hedging_candidates', True, 'no actionable hedging candidates remain')
    if orig_actionable and len(residual) >= len(orig_actionable):
        check('hedging_reduced', False, 'hedging candidates were not reduced (' + str(len(orig_actionable)) + ' before, ' + str(len(residual)) + ' after)', 'warning')
    else:
        check('hedging_reduced', True, str(len(orig_actionable)) + ' actionable sentences before, ' + str(len(residual)) + ' after')
    if not orig_actionable and changed:
        check('clean_draft_untouched', False, 'no actionable hedging was found in the draft, yet the text was modified', 'warning')
    else:
        check('clean_draft_untouched', True, 'edit level matches detected hedging')
    ow = TX.word_count(original)
    rw = TX.word_count(text)
    ratio = (rw / float(ow)) if ow else 0.0
    if rw == 0:
        check('length_sanity', False, 'revised text has no words')
    elif ratio < 0.4 and ow >= 50:
        check('length_sanity', False, 'revised text lost too much content (word ratio ' + format(ratio, '.2f') + ')')
    elif ratio < 0.65 or ratio > 1.25:
        check('length_sanity', False, 'word ratio ' + format(ratio, '.2f') + ' is unusual; check for over-deletion or padding', 'warning')
    else:
        check('length_sanity', True, 'word ratio ' + format(ratio, '.2f'))
    contract = case.get('contract', {}) or {}
    missing_fields = [k for k in contract.get('required_fields', []) if not _has_contract_field(result, k)]
    check('contract_fields', not missing_fields, 'required output fields missing: ' + ', '.join(missing_fields))
    r_orig = TX.cjk_ratio(original)
    r_rev = TX.cjk_ratio(text)
    if r_orig < 0.05 and r_rev > 0.2:
        check('language_preserved', False, 'draft looks English but revised text is largely Chinese', 'warning')
    elif r_orig > 0.3 and r_rev < 0.05:
        check('language_preserved', False, 'draft looks Chinese but revised text is largely English', 'warning')
    else:
        check('language_preserved', True, 'script ratio similar to draft')
    report = {
        'ok': not errors,
        'errors': errors,
        'warnings': warnings,
        'checks': checks,
        'stats': {
            'original_numbers': len(orig_nums), 'revised_numbers': len(rev_nums),
            'protected_statements': checked_prot, 'changes': len(changes),
            'actionable_before': len(orig_actionable), 'actionable_after': len(residual),
            'word_ratio': round(ratio, 3), 'text_changed': changed,
        },
    }
    return report


NAIVE_MARKERS = [
    r'\b(?:may|might|could|possibly|perhaps|likely|seems?|appears?|suggests?|tends?|limitations?|limited|cannot|caution|unclear|further|unknown|unmeasured|confound\w*|generally|somewhat|rather|significant|non[- ]?random\w*)\b',
    r'非随机|观察性|局限性?|样本量|谨慎|可能|或许|似乎|进一步|不能排除|混杂',
]
NAIVE_TRIM = re.compile(r'\b(?:it is important to note that|it should be noted that|it is worth noting that|somewhat|fairly|rather|quite|arguably|to some extent)\b[,]?\s*', re.I)


def naive_revise(draft):
    edits = []
    for s in TX.split_sentences_with_offsets(draft):
        if s.get('heading'):
            continue
        t = s['text']
        if any(re.search(p, t, LX.I) for p in NAIVE_MARKERS):
            a, b = s['start'], s['end']
            if b < len(draft) and draft[b] == ' ':
                b += 1
            edits.append((a, b, ''))
        else:
            nt = NAIVE_TRIM.sub('', t).strip()
            if nt and nt != t:
                if nt[:1].islower():
                    nt = nt[:1].upper() + nt[1:]
                edits.append((s['start'], s['end'], nt))
    out = draft
    for a, b, rep in sorted(edits, key=lambda x: x[0], reverse=True):
        out = out[:a] + rep + out[b:]
    out = re.sub(r'[ \t]{2,}', ' ', out)
    out = re.sub(r'[ \t]+\n', '\n', out)
    out = re.sub(r'\n{3,}', '\n\n', out)
    return out


def baseline_report(case, naive_text):
    plan = analyze_case(case)
    orig = case['draft']
    norm = TX.normalize_ws(naive_text)
    rev_sentences = [s for s in TX.split_sentences_with_offsets(naive_text) if not s.get('heading')]
    rev_tokens = [TX.content_tokens(s['text']) for s in rev_sentences]
    protected = [it for it in plan['items'] if it['action'] in ('keep_protected', 'trim') and any(t in PROTECT_TAGS for t in it['tags'])]
    kept = 0
    for it in protected:
        pt = TX.content_tokens(it['text'])
        if any(TX.containment(pt, rt) >= 0.7 for rt in rev_tokens):
            kept += 1
    nums = set(TX.extract_numbers(orig))
    rnums = set(TX.extract_numbers(naive_text))
    deletions = 0
    for s in TX.split_sentences_with_offsets(orig):
        if not s.get('heading') and TX.normalize_ws(s['text']) not in norm:
            deletions += 1
    naive_result = {'case_id': case['case_id'], 'result': {'text': naive_text, 'changes': []}, 'evidence': [], 'status': 'complete', 'uncertainties': []}
    rep = verify_result(case, naive_result)
    return {
        'protected_total': len(protected), 'protected_kept': kept,
        'numbers_total': len(nums), 'numbers_kept': len(nums & rnums),
        'sentences_deleted': deletions, 'verify_ok': rep['ok'], 'verify_errors': len(rep['errors']),
        'word_count': TX.word_count(naive_text),
    }


def run_demo(out_dir, assets_dir):
    out = Path(out_dir)
    assets = Path(assets_dir)
    results = {}
    for name in ('demo_case.json', 'demo_case_clean.json'):
        fp = assets / name
        if not fp.is_file():
            raise CaseError('demo asset missing: ' + str(fp))
        case = load_case(fp)
        plan = analyze_case(case)
        revised = apply_plan_to_draft(case['draft'], plan)
        result = build_result(case, plan, revised)
        report = verify_result(case, result)
        cdir = out / case['case_id']
        cdir.mkdir(parents=True, exist_ok=True)
        write_json(cdir / 'plan.json', plan)
        (cdir / 'plan.md').write_text(plan_markdown(plan), encoding='utf8', newline='\n')
        (cdir / 'draft_trimmed.txt').write_text(revised, encoding='utf8', newline='\n')
        write_json(cdir / 'result.json', result)
        write_json(cdir / 'verify.json', report)
        naive_text = naive_revise(case['draft'])
        base = baseline_report(case, naive_text)
        (cdir / 'naive_draft.txt').write_text(naive_text, encoding='utf8', newline='\n')
        results[case['case_id']] = {
            'method': {
                'verify_ok': report['ok'], 'errors': report['errors'], 'warnings': report['warnings'],
                'stats': report['stats'], 'changes': len(result['result']['changes']),
                'kept': len(result['result']['kept']), 'evidence': len(result['evidence']),
                'status': result['status'],
            },
            'naive': base,
        }
    write_json(out / 'demo_report.json', results)
    return results


def _parse_opt(args, opt):
    rest = []
    val = None
    i = 0
    while i < len(args):
        if args[i] == opt:
            if i + 1 >= len(args):
                raise CaseError('missing value for ' + opt)
            val = args[i + 1]
            i += 2
        elif args[i].startswith('--'):
            raise CaseError('unknown option: ' + args[i])
        else:
            rest.append(args[i])
            i += 1
    return rest, val


def cmd_inspect(args):
    if not args:
        raise CaseError('usage: inspect CASE')
    case = load_case(args[0])
    plan = analyze_case(case)
    info = {
        'case_id': case['case_id'], 'title': case['title'],
        'draft': {'chars': len(case['draft']), 'sentences': plan['summary']['sentences'], 'sections': plan['summary']['sections']},
        'records': plan['summary']['records'],
        'permissions': plan['permissions'],
        'editorial_refs': plan['editorial_refs'],
        'editorial_notes': plan['editorial_notes'],
        'counts': plan['counts'],
        'uncertainties': plan['uncertainties'],
        'contract': case.get('contract', {}),
    }
    print(json.dumps(info, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def cmd_audit(args):
    pos, out_dir = _parse_opt(args, '--out')
    if not pos:
        raise CaseError('usage: audit CASE --out DIR')
    if not out_dir:
        raise CaseError('audit requires --out DIR')
    case = load_case(pos[0])
    plan = analyze_case(case)
    revised = apply_plan_to_draft(case['draft'], plan)
    result = build_result(case, plan, revised)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / 'plan.json', plan)
    (out / 'plan.md').write_text(plan_markdown(plan), encoding='utf8', newline='\n')
    (out / 'draft_trimmed.txt').write_text(revised, encoding='utf8', newline='\n')
    write_json(out / 'result.draft.json', result)
    summary = {
        'case_id': case['case_id'], 'out': str(out),
        'files': ['plan.json', 'plan.md', 'draft_trimmed.txt', 'result.draft.json'],
        'counts': plan['counts'], 'changes': len(result['result']['changes']),
        'status': result['status'], 'uncertainties': len(result['uncertainties']),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def cmd_verify(args):
    pos, report_path = _parse_opt(args, '--report')
    if len(pos) < 2:
        raise CaseError('usage: verify CASE RESULT [--report FILE]')
    case = load_case(pos[0])
    result = read_json(pos[1])
    report = verify_result(case, result)
    if report_path:
        write_json(Path(report_path), report)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report['ok'] else 1


def cmd_run(args):
    strict = False
    rest = []
    for a in args:
        if a == '--strict':
            strict = True
        else:
            rest.append(a)
    pos, out_dir = _parse_opt(rest, '--out')
    if not pos:
        raise CaseError('usage: run CASE [--out DIR] [--strict]')
    if not out_dir:
        out_dir = '/app/output'
    case = load_case(pos[0])
    plan = analyze_case(case)
    revised = apply_plan_to_draft(case['draft'], plan)
    result = build_result(case, plan, revised)
    report = verify_result(case, result)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    result_path = out / 'result.json'
    write_json(result_path, result)
    (out / 'revised.txt').write_text(revised, encoding='utf8', newline='\n')
    write_json(out / 'verify.json', report)
    (out / 'plan.md').write_text(plan_markdown(plan), encoding='utf8', newline='\n')
    files = ['result.json', 'revised.txt', 'verify.json', 'plan.md']
    contract_out = (case.get('contract', {}) or {}).get('output_path') or ''
    contract_written = None
    if contract_out:
        try:
            cp = Path(contract_out)
            if cp.resolve() != result_path.resolve():
                write_json(cp, result)
                contract_written = str(cp)
        except OSError:
            contract_written = None
    summary = {
        'case_id': case['case_id'], 'out': str(out), 'files': files,
        'status': result['status'], 'changes': len(result['result']['changes']),
        'kept': len(result['result']['kept']), 'evidence': len(result['evidence']),
        'verify_ok': report['ok'], 'verify_errors': report['errors'],
        'verify_warnings': report['warnings'], 'uncertainties': result['uncertainties'],
        'contract_output_written': contract_written,
        'next_step': 'If status is partial or verify_ok is false, resolve each uncertainty item in result.json (see references/workflow.md), then rerun verify; otherwise report revised.txt verbatim with the changes and their evidence.',
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
    if strict and not report['ok']:
        return 1
    return 0


def cmd_demo(args):
    pos, assets = _parse_opt(args, '--assets')
    if not pos:
        raise CaseError('usage: demo OUTDIR [--assets DIR]')
    assets_dir = Path(assets) if assets else (Path(__file__).resolve().parent.parent / 'assets')
    results = run_demo(pos[0], assets_dir)
    print('demo (fictional synthetic cases, not official scores)')
    for cid in sorted(results):
        m = results[cid]['method']
        n = results[cid]['naive']
        print(cid + ': method verify_ok=' + str(m['verify_ok']) + ' changes=' + str(m['changes']) + ' kept=' + str(m['kept']) + ' status=' + m['status'])
        print(cid + ': naive  protected ' + str(n['protected_kept']) + '/' + str(n['protected_total']) + ' numbers ' + str(n['numbers_kept']) + '/' + str(n['numbers_total']) + ' deleted=' + str(n['sentences_deleted']) + ' verify_ok=' + str(n['verify_ok']) + ' errors=' + str(n['verify_errors']))
    return 0


def main(argv):
    if not argv:
        print('usage: hedge_scan.py {inspect|audit|run|verify|demo} ...', file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    handlers = {'inspect': cmd_inspect, 'audit': cmd_audit, 'run': cmd_run, 'verify': cmd_verify, 'demo': cmd_demo}
    if cmd not in handlers:
        print('error: unknown command: ' + cmd, file=sys.stderr)
        return 2
    try:
        return handlers[cmd](rest)
    except CaseError as exc:
        print('error: ' + str(exc), file=sys.stderr)
        return 2
    except OSError as exc:
        print('error: file operation failed: ' + type(exc).__name__, file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
