# fs_verify.py - verify result.json against deterministic recomputation and internal consistency
import json
from pathlib import Path

import fs_core


def _record_fingerprint(rec):
    f = rec.get('fields') or {}
    merge = rec.get('merge') or {}
    return {'merged_id': rec.get('merged_id'), 'rank': rec.get('rank'), 'decision': rec.get('decision'), 'title': f.get('title'), 'doi': f.get('doi'), 'year': f.get('year'), 'member_raw_ids': list(merge.get('member_raw_ids') or [])}


def verify(case_path, result_path, skip_recompute=False, config_path=None):
    errors = []
    warnings = []
    checks = 0

    def check(cond, msg):
        nonlocal checks
        checks += 1
        if not cond:
            errors.append(msg)
        return cond

    try:
        case = fs_core.load_case(case_path)
    except Exception as e:
        return {'ok': False, 'mode': 'full', 'checks': 1, 'errors': ['cannot load case: ' + type(e).__name__ + ': ' + str(e)[:200]], 'warnings': [], 'result_summary': {}}
    try:
        res = json.loads(Path(result_path).read_text(encoding='utf-8-sig'))
    except Exception as e:
        return {'ok': False, 'mode': 'full', 'checks': 1, 'errors': ['cannot load result json: ' + type(e).__name__ + ': ' + str(e)[:200]], 'warnings': [], 'result_summary': {}}
    check(isinstance(res, dict), 'result.json is not a JSON object')
    if not isinstance(res, dict):
        return {'ok': False, 'mode': 'full', 'checks': checks, 'errors': errors, 'warnings': warnings, 'result_summary': {}}
    cfg_in = None
    if config_path:
        try:
            cfg_in = json.loads(Path(config_path).read_text(encoding='utf-8'))
        except Exception as e:
            errors.append('cannot load config: ' + str(e)[:120])
    expected_cid = fs_core.resolve_case_id(case, case_path)
    check(res.get('case_id') == expected_cid, 'case_id mismatch: result=' + repr(res.get('case_id')) + ' expected=' + repr(expected_cid))
    check(res.get('status') in ('completed', 'partial', 'empty', 'failed'), 'invalid status: ' + repr(res.get('status')))
    required = fs_core.extract_contract_fields(case)
    missing_contract = [f for f in required if f not in res]
    check(not missing_contract, 'missing output_contract fields: ' + ','.join(missing_contract[:20]))
    recs = res.get('records')
    cands = res.get('candidates')
    check(isinstance(recs, list), 'records is not a list')
    check(isinstance(cands, list), 'candidates is not a list')
    if not isinstance(recs, list):
        recs = []
    if not isinstance(cands, list):
        cands = []
    sumry = res.get('summary') or {}
    tot_raw = sumry.get('total_raw_records')
    tot_parsed = sumry.get('total_parsed')
    tot_skip = sumry.get('total_skipped')
    tot_merged = sumry.get('total_merged')
    dup_removed = sumry.get('duplicate_records_removed')
    counts_ok = all(isinstance(x, int) for x in (tot_raw, tot_parsed, tot_skip, tot_merged, dup_removed))
    check(counts_ok, 'summary counts missing or not integers')
    if counts_ok:
        check(tot_raw == tot_parsed + tot_skip, 'reconciliation failed: total_raw_records != total_parsed + total_skipped')
        check(tot_parsed == tot_merged + dup_removed, 'reconciliation failed: total_parsed != total_merged + duplicate_records_removed')
        check(tot_merged == len(recs), 'summary.total_merged != len(records)')
    check(len(cands) == len(recs), 'len(candidates) != len(records)')
    ranks = [c.get('rank') for c in cands if isinstance(c, dict)]
    check(ranks == list(range(1, len(recs) + 1)), 'candidate ranks are not 1..N in order')
    rec_ids = [r.get('merged_id') for r in recs if isinstance(r, dict)]
    cand_ids = [c.get('merged_id') for c in cands if isinstance(c, dict)]
    check(len(rec_ids) == len(set(rec_ids)), 'duplicate merged_id in records')
    check(set(rec_ids) == set(cand_ids) and len(cand_ids) == len(recs), 'candidates and records ids differ')
    seen_raw = []
    for r in recs:
        if not isinstance(r, dict):
            errors.append('record is not an object')
            continue
        mid = r.get('merged_id')
        merge = r.get('merge') or {}
        mids = merge.get('member_raw_ids') or []
        fields = r.get('fields') or {}
        prov = r.get('provenance') or {}
        if not mids:
            errors.append(str(mid) + ': record has no member_raw_ids (fabricated record?)')
        seen_raw.extend(mids)
        for fld, p in prov.items():
            if not isinstance(p, dict) or p.get('raw_id') not in mids:
                errors.append(str(mid) + ': provenance for ' + str(fld) + ' points outside member_raw_ids')
            if fld not in fields:
                errors.append(str(mid) + ': provenance for unknown field ' + str(fld))
        for fld in fs_core.CORE_FIELDS:
            v = fields.get(fld)
            if v not in (None, '', []) and fld not in prov:
                errors.append(str(mid) + ': field ' + fld + ' is filled but has no provenance')
        if not isinstance(r.get('field_states'), dict):
            errors.append(str(mid) + ': field_states missing')
        if not isinstance(r.get('relevance'), (dict, type(None))):
            errors.append(str(mid) + ': relevance malformed')
        if merge.get('n_records') != len(mids):
            errors.append(str(mid) + ': merge.n_records != len(member_raw_ids)')
    check(len(seen_raw) == len(set(seen_raw)), 'some raw records are assigned to more than one merged record')
    for key in ('sources', 'gaps', 'uncertainty', 'limitations', 'queries', 'retracted_records', 'change_records'):
        check(key in res, 'missing core section: ' + key)
    check(isinstance(res.get('evidence'), dict), 'missing evidence object')
    check(isinstance(res.get('coverage'), dict), 'missing coverage object')
    check(isinstance(res.get('status_detail'), dict), 'missing status_detail object')
    mode = 'internal'
    result_summary = {'status': res.get('status'), 'total_raw': tot_raw, 'total_parsed': tot_parsed, 'total_skipped': tot_skip, 'total_merged': tot_merged, 'duplicate_records_removed': dup_removed, 'records_checked': len(recs), 'raw_members_seen': len(seen_raw)}
    if not skip_recompute:
        mode = 'full'
        try:
            fresh = fs_core.run_case(case, case_path, cfg_in, True)
        except Exception as e:
            errors.append('recompute failed: ' + type(e).__name__ + ': ' + str(e)[:200])
            fresh = None
        if isinstance(fresh, dict):
            for k in ('total_raw_records', 'total_parsed', 'total_skipped', 'total_merged', 'duplicate_records_removed', 'conflicts', 'arbitration_pairs', 'single_source_records', 'retracted_records'):
                check(sumry.get(k) == fresh['summary'].get(k), 'summary.' + k + ' differs from recomputation: result=' + repr(sumry.get(k)) + ' fresh=' + repr(fresh['summary'].get(k)))
            fp_res = [_record_fingerprint(r) for r in recs]
            fp_fresh = [_record_fingerprint(r) for r in fresh.get('records', [])]
            check(fp_res == fp_fresh, 'records differ from deterministic recomputation (records/ranking/provenance changed or stale result)')
            check([r.get('merged_id') for r in recs] == [r.get('merged_id') for r in fresh.get('records', [])], 'merged_id order differs from recomputation')
            fresh_raw_ids = set()
            for r in fresh.get('records', []):
                fresh_raw_ids.update((r.get('merge') or {}).get('member_raw_ids') or [])
            check(set(seen_raw) == fresh_raw_ids, 'raw member set differs from recomputation')
            check(res.get('status') == fresh.get('status'), 'status differs from recomputation: result=' + repr(res.get('status')) + ' fresh=' + repr(fresh.get('status')))
            check([f for f in required if f not in fresh] == [], 'recomputed result misses contract fields')
        result_summary['recomputed'] = fresh is not None
    report = {'ok': len(errors) == 0, 'mode': mode, 'checks': checks, 'errors': errors[:30], 'warnings': warnings[:20], 'result_summary': result_summary}
    return report
