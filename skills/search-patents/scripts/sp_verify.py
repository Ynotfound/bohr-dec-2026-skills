"""Self-verification: C1-C10 checks, digest sealing and tamper detection."""
import copy
import re

import sp_legal
import sp_numbers
import sp_pipeline

NUM_BASE_RE = re.compile(r'^[A-Z?]{2}:[0-9]{4,}$')
LOC_KEYS = ('source_locator', 'locator', 'location', 'source_ref')


def _raw_text(value):
    if isinstance(value, list):
        return ' '.join(str(x).strip() for x in value if str(x).strip())
    return '' if value is None else str(value)


def _allowed_locators(rec):
    rid = rec.get('record_id')
    allowed = {'records[%s]' % rid}
    fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
    for v in (rec.get('source_locator'), fields.get('source_locator')):
        if isinstance(v, str) and v.strip():
            allowed.add(v.strip())
    for src in (rec.get('locators'), fields.get('locators'),
                rec.get('status_locator'), fields.get('status_locator')):
        for v in sp_pipeline.as_list(src):
            if isinstance(v, str) and v.strip():
                allowed.add(v.strip())
    for cv in rec.get('claim_versions') or []:
        if isinstance(cv, dict):
            for k in LOC_KEYS:
                if isinstance(cv.get(k), str) and cv[k].strip():
                    allowed.add(cv[k].strip())
    for ob in rec.get('legal_status_observations') or []:
        if isinstance(ob, dict):
            for k in LOC_KEYS:
                if isinstance(ob.get(k), str) and ob[k].strip():
                    allowed.add(ob[k].strip())
    for lk in rec.get('family_links') or []:
        if isinstance(lk, dict):
            for k in LOC_KEYS:
                if isinstance(lk.get(k), str) and lk[k].strip():
                    allowed.add(lk[k].strip())
    return allowed


def _expected_level(rec, source_levels):
    fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
    sid = str(rec.get('source_id') or fields.get('source_id') or 'unregistered')
    base = source_levels.get(sid, 'yellow')
    rec_lvl = None
    if isinstance(rec.get('restrictions'), dict):
        rec_lvl = sp_legal.normalize_level(rec['restrictions'].get('license_level'))
    if rec_lvl is None:
        rec_lvl = sp_legal.normalize_level(rec.get('license_level'))
    return sp_legal.stricter_level(rec_lvl, base) if rec_lvl else base


def _check_legal(la, tag, bad):
    if not isinstance(la, dict):
        bad.append('%s 缺少法律状态评估对象' % tag)
        return
    obs_list = la.get('observations') or []
    official_fresh = any(o.get('is_official_register') and not o.get('stale') for o in obs_list)
    if bool(la.get('official_register_checked')) != official_fresh:
        bad.append('%s official_register_checked 与观察事实不符' % tag)
    if not la.get('official_register_checked'):
        if la.get('current_official_status') != 'unknown':
            bad.append('%s 未核验官方登记却给出 current_official_status=%r' % (tag, la.get('current_official_status')))
        headline = str(la.get('headline') or '')
        if headline.startswith('官方登记观察状态：'):
            bad.append('%s 未核验官方登记却在 headline 中声称官方观察状态' % tag)
    conflicting = la.get('conflicting_statuses') or []
    if bool(conflicting) != bool(la.get('conflict')):
        bad.append('%s conflict 标记与 conflicting_statuses 不一致' % tag)
    if la.get('conflict'):
        if la.get('assessment') not in ('conflict_unresolved', 'official_observed_but_conflict'):
            bad.append('%s 冲突状态 assessment 不正确: %r' % (tag, la.get('assessment')))
        if not la.get('needs_human_review'):
            bad.append('%s 存在冲突却未标记 needs_human_review' % tag)
        if len(conflicting) < 2:
            bad.append('%s conflict=True 但冲突状态不足两个' % tag)
    if not la.get('official_register_checked') and not la.get('needs_human_review'):
        bad.append('%s 未核验官方登记却未标记 needs_human_review' % tag)
    tr = la.get('tracking')
    if not isinstance(tr, dict):
        bad.append('%s 缺少 tracking 法律状态追踪对象' % tag)
        return
    timeline = tr.get('timeline') or []
    changes = tr.get('status_changes') or []
    if tr.get('observations_shown') != len(obs_list):
        bad.append('%s tracking.observations_shown 与 observations 数量不一致' % tag)
    if tr.get('observations_restricted') != la.get('restricted_observations'):
        bad.append('%s tracking.observations_restricted 与 restricted_observations 不一致' % tag)
    if tr.get('observations_total') != len(obs_list) + int(la.get('restricted_observations') or 0):
        bad.append('%s tracking.observations_total 与观察总数不一致' % tag)
    if len(timeline) != len(obs_list):
        bad.append('%s tracking.timeline 条目数与 observations 不一致' % tag)
    if [e.get('as_of') or '' for e in timeline] != sorted(e.get('as_of') or '' for e in timeline):
        bad.append('%s tracking.timeline 未按观察日期排序' % tag)
    exp_changes = []
    prev = None
    for e in timeline:
        st = e.get('canonical_status')
        if st != 'unknown':
            if prev is not None and prev != st:
                exp_changes.append({'from': prev, 'to': st, 'as_of': e.get('as_of')})
            prev = st
    if changes != exp_changes:
        bad.append('%s tracking.status_changes 与 timeline 推导的变化不一致' % tag)
    if tr.get('change_count') != len(changes) or bool(tr.get('change_detected')) != bool(changes):
        bad.append('%s tracking.change_count/change_detected 与 status_changes 不一致' % tag)
    if tr.get('latest_observed_status') != (prev if prev is not None else 'unknown'):
        bad.append('%s tracking.latest_observed_status 与时间线最新状态不一致' % tag)
    if bool(tr.get('conflict')) != bool(la.get('conflict')):
        bad.append('%s tracking.conflict 与 conflict 不一致' % tag)


def verify_core(core, bundle):
    k = 0
    limit = 60
    checks = []

    def chk(cid, ok, detail=''):
        checks.append({'id': cid, 'ok': bool(ok), 'detail': str(detail)[:limit]})
        return bool(ok)

    records_in = bundle.get('records') if isinstance(bundle.get('records'), list) else []
    rec_by_id = {}
    for r in records_in:
        if isinstance(r, dict) and isinstance(r.get('record_id'), str):
            rec_by_id.setdefault(r['record_id'].strip(), r)
    queries = core.get('query_results') if isinstance(core.get('query_results'), list) else []
    sources = core.get('sources') if isinstance(core.get('sources'), list) else []
    source_ids = {s.get('source_id') for s in sources if isinstance(s, dict)}
    source_levels = {}
    raw_sources = bundle.get('sources')
    if isinstance(raw_sources, dict):
        src_items = []
        for k in raw_sources:
            v = raw_sources[k]
            item = dict(v) if isinstance(v, dict) else {}
            item.setdefault('source_id', str(k))
            src_items.append(item)
    elif isinstance(raw_sources, list):
        src_items = raw_sources
    else:
        src_items = []
    for s in src_items:
        if not isinstance(s, dict) or not s.get('source_id'):
            continue
        lvl = sp_legal.normalize_level(s.get('license_level'))
        if lvl is None:
            for lk in ('license', 'access_level', 'level', 'tier'):
                cand = sp_legal.normalize_level(s.get(lk))
                if cand:
                    lvl = cand
                    break
        source_levels[str(s['source_id']).strip()] = lvl or 'yellow'

    contract = bundle.get('output_contract')
    if contract is None:
        chk('C1-CONTRACT-PRESERVED', True, 'bundle 无 output_contract，跳过契约键检查')
    else:
        if isinstance(contract, dict):
            keys = list(contract.keys())
        elif isinstance(contract, list):
            keys = [str(x) for x in contract]
        else:
            keys = [str(contract)]
        missing = [str(x) for x in keys if x not in core]
        chk('C1-CONTRACT-PRESERVED', not missing, 'output_contract 键未出现在结果顶层: %s' % ', '.join(missing))

    bad = []
    for qr in queries:
        for h in qr.get('hits') or []:
            rid = h.get('record_id')
            if rid not in rec_by_id:
                bad.append('命中记录不在 bundle: %s' % rid)
                continue
            if not h.get('locators'):
                bad.append('%s 缺少 locators' % rid)
            allowed = _allowed_locators(rec_by_id[rid])
            for loc in h.get('locators') or []:
                if loc not in allowed:
                    bad.append('%s 定位不属于来源记录: %s' % (rid, loc))
            mb = h.get('match_basis')
            if not isinstance(mb, dict) or not mb.get('match_kind'):
                bad.append('%s 缺少 match_basis' % rid)
            if (h.get('source') or {}).get('source_id') not in source_ids:
                bad.append('%s 来源未登记于 sources: %r' % (rid, (h.get('source') or {}).get('source_id')))
        for item in qr.get('restricted_items') or []:
            if item.get('record_id') not in rec_by_id:
                bad.append('受限条目记录不在 bundle: %s' % item.get('record_id'))
    for c in core.get('candidates') or []:
        if c.get('record_id') not in rec_by_id:
            bad.append('候选记录不在 bundle: %s' % c.get('record_id'))
    chk('C2-NO-FABRICATION-EVIDENCE', not bad, '; '.join(bad[:5]))

    fam = core.get('families') if isinstance(core.get('families'), dict) else {}
    fam_bad = []
    if fam.get('scope') != 'observed_links_only' or fam.get('exhaustive') is not False:
        fam_bad.append('families 顶层 scope/exhaustive 声明不符合 observed-only')
    fam_members = {}
    for it in fam.get('items') or []:
        fid = it.get('observed_family_id')
        if (it.get('scope') != 'observed_links_only' or it.get('exhaustive') is not False
                or it.get('claim_scope_equal') != 'unknown'):
            fam_bad.append('族 %s 声明必须为 observed_links_only/exhaustive=false/claim_scope_equal=unknown' % fid)
        mem = it.get('members') or []
        fam_members[fid] = set(mem)
        for mid in mem:
            if mid not in rec_by_id:
                fam_bad.append('族 %s 成员不在 bundle: %s' % (fid, mid))
        for e in it.get('edges') or []:
            basis = str(e.get('basis') or '')
            if basis not in ('shared_number', 'shared_priority', 'observed_family_id') and not basis.startswith('explicit_'):
                fam_bad.append('族 %s 含非观察类链接依据: %s' % (fid, basis))
    for qr in queries:
        for h in qr.get('hits') or []:
            if h.get('kind') != 'patent':
                continue
            f = h.get('family')
            if not isinstance(f, dict) or not f.get('observed_family_id'):
                fam_bad.append('专利命中 %s 缺少 observed family 信息' % h.get('record_id'))
                continue
            mem = fam_members.get(f.get('observed_family_id'))
            if mem is None or h.get('record_id') not in mem or set(f.get('members') or []) != mem:
                fam_bad.append('命中 %s 的 family 成员与 families.items 不一致' % h.get('record_id'))
            if f.get('claim_scope_equal') != 'unknown' or f.get('exhaustive') is not False:
                fam_bad.append('命中 %s 的 family 声明过度' % h.get('record_id'))
    chk('C3-FAMILY-OBSERVED-ONLY', not fam_bad, '; '.join(fam_bad[:5]))

    legal_bad = []
    for rid, la in sorted((core.get('legal_status') or {}).items()):
        _check_legal(la, 'legal_status[%s]' % rid, legal_bad)
    for qr in queries:
        for h in qr.get('hits') or []:
            if h.get('kind') != 'patent':
                continue
            la = h.get('legal_status')
            _check_legal(la, 'hit[%s]' % h.get('record_id'), legal_bad)
            if isinstance(la, dict):
                missing_codes = [c for c in (la.get('uncertainty_codes') or []) if c not in (h.get('flags') or [])]
                if missing_codes:
                    legal_bad.append('命中 %s 缺少法律不确定性标记: %s' % (h.get('record_id'), ', '.join(missing_codes)))
    chk('C4-LEGAL-STATUS-HONESTY', not legal_bad, '; '.join(legal_bad[:5]))

    lic_bad = []
    for qr in queries:
        for h in qr.get('hits') or []:
            rid = h.get('record_id')
            lic = h.get('license') or {}
            lvl = lic.get('level')
            if lvl not in ('green', 'yellow'):
                lic_bad.append('%s 命中许可级别不允许展示: %r' % (rid, lvl))
            if rid in rec_by_id:
                exp = _expected_level(rec_by_id[rid], source_levels)
                if exp == 'red':
                    lic_bad.append('%s 属于红级许可记录却出现在命中中' % rid)
                elif lvl != exp:
                    lic_bad.append('%s 命中许可级别 %r 与应有级别 %r 不一致' % (rid, lvl, exp))
            src_lic = (h.get('source') or {}).get('license_level')
            if src_lic == 'red':
                lic_bad.append('%s 来源为红级但命中未被拦截' % rid)
            if lvl == 'yellow':
                if (len(h.get('title') or '') > sp_legal.YELLOW_TITLE_LIMIT
                        or len(h.get('abstract') or '') > sp_legal.YELLOW_QUOTE_LIMIT
                        or len(h.get('claims_excerpt') or '') > sp_legal.YELLOW_QUOTE_LIMIT):
                    lic_bad.append('%s 黄级展示超过长度上限' % rid)
                if 'U-LICENSE-YELLOW' not in (h.get('flags') or []):
                    lic_bad.append('%s 黄级命中缺少 U-LICENSE-YELLOW 标记' % rid)
                if not lic.get('fields_withheld'):
                    lic_bad.append('%s 黄级命中未声明 fields_withheld' % rid)
                for cv in h.get('claim_versions') or []:
                    if len(cv.get('text_excerpt') or '') > sp_legal.YELLOW_QUOTE_LIMIT:
                        lic_bad.append('%s 黄级权利要求短引超长' % rid)
            elif lvl == 'green':
                raw_rec = rec_by_id.get(rid) or {}
                raw_fields = raw_rec.get('fields') if isinstance(raw_rec.get('fields'), dict) else {}
                if (len(h.get('abstract') or '') > sp_legal.GREEN_ABSTRACT_LIMIT
                        or len(h.get('claims_excerpt') or '') > sp_legal.GREEN_CLAIMS_LIMIT):
                    lic_bad.append('%s 绿级展示超过长度上限' % rid)
                if h.get('abstract') is not None and len(_raw_text(raw_fields.get('abstract')).strip()) > sp_legal.GREEN_ABSTRACT_LIMIT and 'abstract' not in (h.get('truncated') or {}):
                    lic_bad.append('%s 绿级摘要截断未标记 truncated' % rid)
                if (h.get('claims_excerpt') is not None
                        and len(_raw_text(raw_fields.get('claims_text')).strip()) > sp_legal.GREEN_CLAIMS_LIMIT
                        and 'claims_excerpt' not in (h.get('truncated') or {})):
                    lic_bad.append('%s 绿级权利要求摘录截断未标记 truncated' % rid)
                raw_cvs = raw_rec.get('claim_versions') if isinstance(raw_rec.get('claim_versions'), list) else []
                cv_raw_by_id = {}
                cv_raw_by_idx = []
                for rv in raw_cvs:
                    if isinstance(rv, dict):
                        cv_raw_by_idx.append(_raw_text(rv.get('text')))
                        if rv.get('version_id') not in (None, ''):
                            cv_raw_by_id[str(rv.get('version_id'))] = _raw_text(rv.get('text'))
                for i, cv in enumerate(h.get('claim_versions') or []):
                    if not isinstance(cv, dict):
                        continue
                    if len(cv.get('text_excerpt') or '') > sp_legal.GREEN_CLAIM_VERSION_LIMIT:
                        lic_bad.append('%s 绿级权项版本摘录超长' % rid)
                    raw_text = None
                    vid = cv.get('version_id')
                    if vid not in (None, '') and str(vid) in cv_raw_by_id:
                        raw_text = cv_raw_by_id[str(vid)]
                    elif i < len(cv_raw_by_idx):
                        raw_text = cv_raw_by_idx[i]
                    if (raw_text is not None and cv.get('text_excerpt') is not None
                            and len(raw_text.strip()) > sp_legal.GREEN_CLAIM_VERSION_LIMIT
                            and not cv.get('text_truncated')):
                        lic_bad.append('%s 绿级权项版本截断未标记 text_truncated' % rid)
        for item in qr.get('restricted_items') or []:
            if item.get('license_level') != 'red':
                lic_bad.append('restricted_items 含非红级条目: %s' % item.get('record_id'))
            for forbidden in ('title', 'abstract', 'claims_excerpt', 'raw_text', 'text_excerpt'):
                if forbidden in item:
                    lic_bad.append('红级受限条目泄漏字段 %s: %s' % (forbidden, item.get('record_id')))
    for rid, la in sorted((core.get('legal_status') or {}).items()):
        if rid not in rec_by_id or not isinstance(la, dict):
            continue
        exp_lvl = _expected_level(rec_by_id[rid], source_levels)
        raw_rec = rec_by_id[rid]
        raw_obs = raw_rec.get('legal_status_observations')
        n_obs = len(raw_obs) if isinstance(raw_obs, list) else 0
        if raw_obs is None and any(raw_rec.get(k) not in (None, '')
                                   for k in ('legal_status', 'status_text', 'status', 'legal_status_text')):
            n_obs = 1
        if exp_lvl == 'red':
            if la.get('observations'):
                lic_bad.append('%s 属于红级许可记录却在 legal_status 展示观察原文' % rid)
            if n_obs and int(la.get('restricted_observations') or 0) != n_obs:
                lic_bad.append('%s 红级法律观察未全部计入 restricted_observations' % rid)
        for ob in la.get('observations') or []:
            sid = ob.get('source_id')
            olvl = source_levels.get(sid) or exp_lvl
            if olvl == 'yellow' and len(str(ob.get('raw_text') or '')) > sp_legal.YELLOW_QUOTE_LIMIT:
                lic_bad.append('%s 黄级法律观察短引超长' % rid)
    for c in core.get('candidates') or []:
        if c.get('license_level') == 'red':
            lic_bad.append('红级记录出现在候选汇总: %s' % c.get('record_id'))
    for item in core.get('restricted_items') or []:
        if item.get('license_level') != 'red':
            lic_bad.append('顶层 restricted_items 含非红级条目: %s' % item.get('record_id'))
    chk('C5-LICENSE-GATING', not lic_bad, '; '.join(lic_bad[:5]))

    num_bad = []
    for qr in queries:
        n = qr.get('normalized') or {}
        if qr.get('type') == 'number':
            canon = n.get('canonical')
            if canon is not None and not sp_numbers.is_valid_canonical(canon):
                num_bad.append('%s 查询规范号码无效: %r' % (qr.get('query_id'), canon))
            bk = n.get('base_key')
            if bk and not NUM_BASE_RE.match(str(bk)):
                num_bad.append('%s base_key 格式异常: %r' % (qr.get('query_id'), bk))
        for h in qr.get('hits') or []:
            for nn in h.get('numbers_normalized') or []:
                canon = nn.get('canonical')
                if canon is not None and not sp_numbers.is_valid_canonical(canon):
                    num_bad.append('%s 规范号码格式无效: %r' % (h.get('record_id'), canon))
                bk = nn.get('base_key')
                if bk and not NUM_BASE_RE.match(str(bk)):
                    num_bad.append('%s base_key 格式异常: %r' % (h.get('record_id'), bk))
    chk('C6-NUMBER-FORMAT', not num_bad, '; '.join(num_bad[:5]))

    order_bad = []
    exp_qids = []
    seen = set()
    for i, q in enumerate(bundle.get('queries') or []):
        if not isinstance(q, dict):
            continue
        qid = str(q.get('query_id') or 'Q%d' % (i + 1)).strip()
        if qid in seen:
            qid = '%s-%d' % (qid, i + 1)
        seen.add(qid)
        exp_qids.append(qid)
    if [qr.get('query_id') for qr in queries] != exp_qids:
        order_bad.append('查询顺序或编号与 bundle 不一致')
    for qr in queries:
        hits = qr.get('hits') or []
        qid = qr.get('query_id')
        if qr.get('hit_count') != len(hits):
            order_bad.append('%s hit_count 与 hits 数量不一致' % qid)
        if [h.get('rank') for h in hits] != list(range(1, len(hits) + 1)):
            order_bad.append('%s rank 不是 1..n 连续编号' % qid)
        rids = [h.get('record_id') for h in hits]
        if len(set(rids)) != len(rids):
            order_bad.append('%s 命中记录重复' % qid)
        keys = [(-float(h.get('score', 0)), str(h.get('record_id'))) for h in hits]
        if keys != sorted(keys):
            order_bad.append('%s 未按 (-score, record_id) 稳定排序' % qid)
    chk('C7-ORDER-AND-COUNTS', not order_bad, '; '.join(order_bad[:5]))

    ocr_bad = []
    for qr in queries:
        for h in qr.get('hits') or []:
            rec = rec_by_id.get(h.get('record_id')) or {}
            fields = rec.get('fields') if isinstance(rec.get('fields'), dict) else {}
            if bool(rec.get('ocr_boundary') or fields.get('ocr_boundary')):
                if not h.get('ocr_boundary') or 'U-OCR-BOUNDARY' not in (h.get('flags') or []):
                    ocr_bad.append('%s 含 OCR 边界但未标注' % h.get('record_id'))
                for cv in h.get('claim_versions') or []:
                    if not cv.get('ocr_boundary'):
                        ocr_bad.append('%s 权利要求版本未继承 OCR 边界标记' % h.get('record_id'))
    chk('C8-OCR-BOUNDARY', not ocr_bad, '; '.join(ocr_bad[:5]))

    raw_case = bundle.get('case_id')
    if isinstance(raw_case, str) and raw_case.strip():
        exp_case = raw_case.strip()
    elif raw_case not in (None, ''):
        exp_case = str(raw_case).strip()
    else:
        exp_case = 'unspecified-case'
    chk('C9-CASE-ID', core.get('case_id') == exp_case, '结果 case_id 与 bundle 不一致')

    try:
        recompute = sp_pipeline.build_core(bundle)
        recompute.pop('verification', None)
        same = sp_pipeline.canonical_json(recompute) == sp_pipeline.canonical_json(core)
        detail = '' if same else '按 bundle 重算的结果与当前结果不一致（结果可能被手工修改）'
    except Exception as e:
        same = False
        detail = '按 bundle 重算失败: %s' % e
    chk('C10-DETERMINISM-REBUILD', same, detail)

    failed = [c for c in checks if not c['ok']]
    digest = sp_pipeline.sha256_hex(sp_pipeline.canonical_json(core))
    return {'verified': not failed, 'core_sha256': digest,
            'checks_passed': len(checks) - len(failed), 'checks_total': len(checks),
            'checks': checks, 'failures': failed}


def seal(bundle):
    core = sp_pipeline.build_core(bundle)
    core.pop('verification', None)
    core['verification'] = verify_core(core, bundle)
    return core


def verify_result(result, bundle):
    body = copy.deepcopy(result) if isinstance(result, dict) else {}
    ver = body.pop('verification', None)
    report = verify_core(body, bundle)
    digest = sp_pipeline.sha256_hex(sp_pipeline.canonical_json(body))
    claimed = ver.get('core_sha256') if isinstance(ver, dict) else None
    ok = claimed == digest
    check = {'id': 'RESULT-DIGEST', 'ok': ok,
             'detail': '' if ok else 'verification.core_sha256 与结果内容不一致（结果被修改或缺少 verification）'}
    report['checks'].append(check)
    report['checks_total'] += 1
    if ok:
        report['checks_passed'] += 1
    else:
        report['failures'].append(check)
    report['verified'] = not report['failures']
    report['core_sha256'] = digest
    return report
