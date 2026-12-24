"""Self-check (verify) for writing-glossary artifacts.

Pure stdlib, deterministic. verify_result() checks an in-memory result dict;
verify_output() checks an output directory (result.json plus side files) and,
when given the case file, re-checks quotes against the source text.
Check ids V01..V15 are documented in references/contract.md.
"""
from pathlib import Path

import tg_util as U
import tg_sources as S
import tg_ops as O
import tg_terms as T
import tg_engine as E

REQUIRED_KEYS = ['skill', 'case_id', 'mode', 'status', 'domain', 'scope', 'terms', 'pending', 'sources',
                 'evidence', 'changes', 'audit_issues', 'run_log', 'summary_md', 'baseline', 'uncertainty']
SIDE_JSON = [('terms', 'terms.json'), ('pending', 'pending.json'), ('sources', 'sources.json'),
             ('evidence', 'evidence.json'), ('changes', 'changes.json'), ('run_log', 'run-log.json')]
QUOTE_STATUS = ('verified', 'not_found', 'source_missing', 'unverified_no_text')
MATCH_TYPES = ('gloss', 'definition', 'usage', 'existing_record')
MODES = ('audit', 'build', 'maintain')
STATUSES = ('ok', 'partial')
ORIGINS = ('new', 'existing', 'request')
EV_ORIGINS = ('existing', 'extracted')
BLOCKED_PENDING = ('access_failed', 'missing_source', 'unread_source', 'metadata_only')
TIME_KEYS = ('timestamp', 'generated_at', 'created_at', 'updated_at', 'started_at', 'finished_at', 'date')


class _Rep(object):
    def __init__(self):
        self.items = {}
        self.errors = []
        self.warnings = []

    def start(self, cid, name):
        if cid not in self.items:
            self.items[cid] = {'id': cid, 'name': name, 'status': 'pass', 'errors': 0, 'note': ''}
        return cid

    def err(self, cid, path, msg):
        it = self.items[cid]
        it['status'] = 'fail'
        it['errors'] += 1
        if len(self.errors) < 200:
            self.errors.append({'check': cid, 'path': path, 'message': msg})

    def warn(self, cid, path, msg):
        if len(self.warnings) < 100:
            self.warnings.append({'check': cid, 'path': path, 'message': msg})

    def note(self, cid, text):
        it = self.items[cid]
        it['note'] = (it['note'] + '; ' + text) if it['note'] else text

    def skip(self, cid, text):
        it = self.items[cid]
        if it['status'] == 'pass':
            it['status'] = 'skip'
        self.note(cid, text)

    def done(self):
        checks = [self.items[c] for c in sorted(self.items.keys())]
        return {'ok': not self.errors, 'skill': U.SKILL_NAME, 'checks_run': len(checks),
                'passed': sum(1 for c in checks if c['status'] in ('pass', 'skip')),
                'failed': sum(1 for c in checks if c['status'] == 'fail'),
                'errors': self.errors, 'warnings': self.warnings, 'checks': checks}


def _index(lst, label, rep, cid, idkey='id'):
    out = {}
    for i, x in enumerate(lst):
        if not isinstance(x, dict):
            rep.err(cid, '%s[%d]' % (label, i), 'entry is not an object')
            continue
        k = x.get(idkey)
        if not isinstance(k, str) or not k.strip():
            rep.err(cid, '%s[%d]' % (label, i), 'missing or empty ' + idkey)
            continue
        if k in out:
            rep.err(cid, '%s[%s]' % (label, k), 'duplicate ' + idkey)
            continue
        out[k] = x
    return out


def _need_text(rep, cid, obj, path, field):
    v = obj.get(field)
    if not isinstance(v, str) or not v.strip():
        rep.err(cid, path + '.' + field, 'required text field missing or empty')
        return False
    return True


def _v01(rep, result, raw):
    cid = rep.start('V01', 'case_fields_preserved')
    if raw is None:
        rep.skip(cid, 'no raw case supplied')
        return
    cp = result.get('contract_preserved') if isinstance(result.get('contract_preserved'), dict) else {}
    n = 0
    for k in raw:
        n += 1
        if k not in result:
            rep.err(cid, 'result.' + str(k), 'original top-level field missing from result')
        elif result[k] != raw[k] and not (k in cp and cp[k] == raw[k]):
            rep.err(cid, 'result.' + str(k), 'original field value changed and not kept in contract_preserved')
    rep.note(cid, '%d raw fields checked' % n)


def _v02(rep, result, raw):
    cid = rep.start('V02', 'case_id_present')
    v = result.get('case_id')
    if not isinstance(v, str) or not v.strip():
        rep.err(cid, 'result.case_id', 'case_id missing or empty')
        return
    if raw is not None:
        rk = U.first(raw, ['case_id', 'caseId', 'case-id'])
        if rk is not None and str(rk) != v:
            rep.err(cid, 'result.case_id', 'case_id %r does not match raw case id %r' % (v, str(rk)))
    rep.note(cid, 'case_id=' + v)


def _v03(rep, result):
    cid = rep.start('V03', 'required_sections')
    for k in REQUIRED_KEYS:
        if k not in result:
            rep.err(cid, 'result.' + k, 'required key missing')
    for k in ('terms', 'pending', 'sources', 'evidence', 'changes', 'audit_issues'):
        if k in result and not isinstance(result[k], list):
            rep.err(cid, 'result.' + k, 'must be a list')
    for k in ('scope', 'run_log', 'baseline', 'uncertainty', 'skill'):
        if k in result and not isinstance(result[k], dict):
            rep.err(cid, 'result.' + k, 'must be an object')
    if isinstance(result.get('skill'), dict) and result['skill'].get('name') != U.SKILL_NAME:
        rep.err(cid, 'result.skill.name', 'skill name must be ' + U.SKILL_NAME)
    if result.get('mode') not in MODES:
        rep.err(cid, 'result.mode', 'mode must be one of ' + '/'.join(MODES))
    if result.get('status') not in STATUSES:
        rep.err(cid, 'result.status', 'status must be one of ' + '/'.join(STATUSES))
    sm = result.get('summary_md')
    if not isinstance(sm, str) or not sm.strip():
        rep.err(cid, 'result.summary_md', 'summary_md missing or empty')
    if not isinstance(result.get('domain'), str) or not result['domain'].strip():
        rep.err(cid, 'result.domain', 'domain missing or empty')


def _v04(rep, result, idx):
    cid = 'V04'
    cross = {}
    for kind, label in (('terms', 'term'), ('pending', 'pending')):
        for k in idx[kind]:
            if k in cross:
                rep.err(cid, '%s[%s]' % (label, k), 'id also used by ' + cross[k])
            else:
                cross[k] = label
    rep.note(cid, ' terms=%d pending=%d evidence=%d sources=%d changes=%d' % (
        len(idx['terms']), len(idx['pending']), len(idx['evidence']), len(idx['sources']), len(idx['changes'])))


def _v05(rep, result, idx):
    cid = rep.start('V05', 'term_fields_and_evidence')
    ev = idx['evidence']
    for tid, t in idx['terms'].items():
        p = 'terms[%s]' % tid
        if t.get('status') != 'collected':
            rep.err(cid, p + '.status', 'term status must be collected')
        for f in ('zh', 'en', 'definition', 'definition_basis', 'review_status'):
            _need_text(rep, cid, t, p, f)
        if t.get('origin') not in ORIGINS:
            rep.err(cid, p + '.origin', 'origin must be one of ' + '/'.join(ORIGINS))
        for f in ('aliases', 'acronyms', 'audit_issues'):
            if not isinstance(t.get(f), list):
                rep.err(cid, p + '.' + f, 'must be a list')
        for f in ('definition_inherited', 'boundary_unspecified'):
            if not isinstance(t.get(f), bool):
                rep.err(cid, p + '.' + f, 'must be a boolean')
        _need_text(rep, cid, t, p, 'boundary')
        ids = t.get('evidence_ids')
        if not isinstance(ids, list) or not ids:
            rep.err(cid, p + '.evidence_ids', 'collected term needs at least one evidence reference')
            ids = []
        for eid in ids:
            if eid not in ev:
                rep.err(cid, p + '.evidence_ids', 'references unknown evidence ' + str(eid))
        de = t.get('definition_evidence_id', '')
        if not t.get('definition_inherited') and t.get('definition_basis') == 'explicit_definition' and not de:
            rep.err(cid, p + '.definition_evidence_id', 'explicit definition needs an evidence id')
        if de:
            if de not in ev:
                rep.err(cid, p + '.definition_evidence_id', 'unknown evidence ' + str(de))
            elif not t.get('definition_inherited') and de not in ids:
                rep.err(cid, p + '.definition_evidence_id', 'definition evidence must be listed in evidence_ids')
        be = t.get('boundary_evidence_id', '')
        if be and be not in ids:
            rep.err(cid, p + '.boundary_evidence_id', 'boundary evidence must be listed in evidence_ids')
    rep.note(cid, '%d terms checked' % len(idx['terms']))


def _v06(rep, result, idx, srcinfo):
    cid = rep.start('V06', 'evidence_records')
    src = idx['sources']
    for eid, e in idx['evidence'].items():
        p = 'evidence[%s]' % eid
        if e.get('source_id') not in src:
            if e.get('quote_status') != 'source_missing':
                rep.err(cid, p + '.source_id', 'unknown source ' + str(e.get('source_id')))
        for f in ('quote', 'locator', 'read_scope', 'language'):
            _need_text(rep, cid, e, p, f)
        if e.get('match_type') not in MATCH_TYPES:
            rep.err(cid, p + '.match_type', 'unknown match_type ' + str(e.get('match_type')))
        if e.get('quote_status') not in QUOTE_STATUS:
            rep.err(cid, p + '.quote_status', 'unknown quote_status ' + str(e.get('quote_status')))
        if e.get('origin') not in EV_ORIGINS:
            rep.err(cid, p + '.origin', 'unknown origin ' + str(e.get('origin')))
        if not isinstance(e.get('academic'), bool):
            rep.err(cid, p + '.academic', 'must be a boolean')
        for f in ('term_ids', 'pending_ids'):
            if not isinstance(e.get(f), list):
                rep.err(cid, p + '.' + f, 'must be a list')
        for t in e.get('term_ids', []) or []:
            if t not in idx['terms']:
                rep.err(cid, p + '.term_ids', 'unknown term ' + str(t))
        for t in e.get('pending_ids', []) or []:
            if t not in idx['pending']:
                rep.err(cid, p + '.pending_ids', 'unknown pending ' + str(t))
    if srcinfo is None:
        rep.skip(cid, 'verbatim check skipped: no raw case supplied')
        return
    for eid, e in idx['evidence'].items():
        p = 'evidence[%s]' % eid
        s = srcinfo['by_id'].get(e.get('source_id', ''))
        if s is None:
            continue
        if e.get('quote_status') == 'verified':
            if not s['sections']:
                rep.err(cid, p + '.quote_status', 'marked verified but source has no readable text')
            elif not O.quote_in_source(e.get('quote', ''), s['text_all']):
                rep.err(cid, p + '.quote', 'quote not found verbatim in source ' + s['id'])
        elif e.get('quote_status') == 'not_found':
            rep.warn(cid, p + '.quote_status', 'stored quote still not found in source ' + s['id'])
    rep.note(cid, '%d evidence records, verbatim checked' % len(idx['evidence']))


def _v07(rep, result, idx):
    cid = rep.start('V07', 'citations_are_grounded')
    ev = idx['evidence']
    for tid, t in idx['terms'].items():
        p = 'terms[%s].evidence_ids' % tid
        for eid in t.get('evidence_ids', []):
            e = ev.get(eid)
            if e is None:
                continue
            if e.get('quote_status') != 'verified':
                rep.err(cid, p, 'collected term cites %s with quote_status=%s' % (eid, e.get('quote_status')))
            if e.get('read_scope') != 'full_text':
                rep.err(cid, p, 'collected term cites %s with read_scope=%s; full_text required' % (eid, e.get('read_scope')))
            if e.get('academic') is not True:
                rep.err(cid, p, 'collected term cites non-academic evidence ' + str(eid))
    for pid, pn in idx['pending'].items():
        for eid in pn.get('evidence_ids', []):
            e = ev.get(eid)
            if e is not None and e.get('quote_status') == 'not_found' and e.get('origin') == 'extracted':
                rep.err(cid, 'pending[%s].evidence_ids' % pid, 'extracted evidence %s not found in source' % eid)
    rep.note(cid, 'checked citations of %d terms' % len(idx['terms']))


def _v08(rep, result, idx):
    cid = rep.start('V08', 'pending_records')
    ev = idx['evidence']
    src = idx['sources']
    for pid, pn in idx['pending'].items():
        p = 'pending[%s]' % pid
        if pn.get('status') != 'pending':
            rep.err(cid, p + '.status', 'pending status must be pending')
        if not (str(pn.get('zh', '')).strip() or str(pn.get('en', '')).strip()):
            rep.err(cid, p, 'pending item needs zh or en')
        if pn.get('reason') not in T.PENDING_REASONS:
            rep.err(cid, p + '.reason', 'unknown pending reason ' + str(pn.get('reason')))
        for f in ('reason_detail', 'suggested_action', 'review_status'):
            _need_text(rep, cid, pn, p, f)
        if not isinstance(pn.get('evidence_ids'), list):
            rep.err(cid, p + '.evidence_ids', 'must be a list')
        for eid in pn.get('evidence_ids', []) or []:
            if eid not in ev:
                rep.err(cid, p + '.evidence_ids', 'unknown evidence ' + str(eid))
        refs = pn.get('source_refs')
        if not isinstance(refs, list):
            rep.err(cid, p + '.source_refs', 'source_refs must be a list')
            refs = []
        for r in refs:
            if not isinstance(r, dict):
                rep.err(cid, p + '.source_refs', 'source_refs entry must reference an existing source id')
            elif r.get('id') not in src:
                if r.get('access') != 'missing':
                    rep.err(cid, p + '.source_refs', 'source_refs entry must reference an existing source id')
            elif r.get('access') not in S.ACCESS_ENUM:
                rep.err(cid, p + '.source_refs', 'source_refs entry has unknown access ' + str(r.get('access')))
        if pn.get('reason') in BLOCKED_PENDING and not refs:
            rep.err(cid, p + '.source_refs', 'blocked reason %s needs the blocking source in source_refs' % pn.get('reason'))
    rep.note(cid, '%d pending items checked' % len(idx['pending']))


def _v09(rep, result, idx):
    cid = rep.start('V09', 'terms_pending_disjoint')
    tz = {U.norm_zh(t.get('zh', '')) for t in idx['terms'].values() if t.get('zh')}
    te = {U.norm_en(t.get('en', '')) for t in idx['terms'].values() if t.get('en')}
    for pid, p in idx['pending'].items():
        if p.get('zh') and U.norm_zh(p['zh']) in tz:
            rep.err(cid, 'pending[%s].zh' % pid, 'same zh surface as a collected term: ' + str(p['zh']))
        if p.get('en') and U.norm_en(p['en']) in te:
            rep.err(cid, 'pending[%s].en' % pid, 'same en surface as a collected term: ' + str(p['en']))
    rep.note(cid, 'checked %d terms vs %d pending' % (len(idx['terms']), len(idx['pending'])))


def _v10(rep, result, idx):
    cid = rep.start('V10', 'changes_well_formed')
    term_ids = set(idx['terms'].keys())
    pend_ids = set(idx['pending'].keys())
    orig_ids = {p.get('original_id') for p in idx['pending'].values() if p.get('original_id')}
    ev = idx['evidence']
    changes = result.get('changes', []) if isinstance(result.get('changes'), list) else []
    merged_all = set()
    for c in changes:
        if isinstance(c, dict) and isinstance(c.get('merged_ids'), list):
            merged_all.update(m for m in c.get('merged_ids') if isinstance(m, str))
    for i, c in enumerate(changes):
        p = 'changes[%d]' % i
        if not isinstance(c, dict):
            rep.err(cid, p, 'change entry is not an object')
            continue
        if c.get('id') != 'CH-%03d' % (i + 1):
            rep.err(cid, p + '.id', 'expected CH-%03d got %r' % (i + 1, c.get('id')))
        for f in ('action', 'result', 'reason'):
            _need_text(rep, cid, c, p, f)
        if not isinstance(c.get('request_id'), str):
            rep.err(cid, p + '.request_id', 'request_id must be a string')
        if not isinstance(c.get('before'), dict) or not isinstance(c.get('after'), dict):
            rep.err(cid, p, 'before and after must be objects')
        if not isinstance(c.get('merged_ids'), list):
            rep.err(cid, p + '.merged_ids', 'merged_ids must be a list')
        if not isinstance(c.get('evidence_ids'), list):
            rep.err(cid, p + '.evidence_ids', 'evidence_ids must be a list')
        for eid in c.get('evidence_ids', []) or []:
            if eid not in ev:
                rep.err(cid, p + '.evidence_ids', 'unknown evidence ' + str(eid))
        tt, tid = c.get('target_type'), c.get('target_id')
        if tt == 'term':
            if tid and tid not in term_ids and tid not in orig_ids and tid not in merged_all:
                rep.err(cid, p + '.target_id', 'term target %r matches no term id, pending original_id or merged_id (result=%r)' % (tid, c.get('result')))
        elif tt == 'pending':
            if tid and tid not in pend_ids and tid not in orig_ids and tid not in merged_all:
                rep.err(cid, p + '.target_id', 'pending target %r matches no pending id, original_id or merged_id' % tid)
        elif tt == 'sources':
            if tid != 'sources':
                rep.err(cid, p + '.target_id', 'sources target must be "sources"')
        elif tt != '':
            rep.err(cid, p + '.target_type', 'unknown target_type ' + str(tt))
    rep.note(cid, '%d changes checked' % len(changes))


def _v11(rep, result, idx, old_rows):
    cid = rep.start('V11', 'old_rows_accounted')
    if old_rows is None:
        rep.skip(cid, 'no raw case supplied')
        return
    accounted = set(idx['terms'].keys()) | {p.get('original_id') for p in idx['pending'].values() if p.get('original_id')}
    for c in result.get('changes', []) or []:
        if not isinstance(c, dict):
            continue
        for m in c.get('merged_ids', []) or []:
            accounted.add(m)
        if c.get('target_id'):
            accounted.add(c['target_id'])
        b = c.get('before') if isinstance(c.get('before'), dict) else {}
        for k in ('merged_id', 'survivor_id', 'evidence_id', 'id'):
            if b.get(k):
                accounted.add(b[k])
        a = c.get('after') if isinstance(c.get('after'), dict) else {}
        for k in ('id', 'merged_into', 'pending_id'):
            if a.get(k):
                accounted.add(a[k])
    missing = [r['id'] for r in old_rows if r['id'] not in accounted]
    for rid in missing:
        rep.err(cid, 'old_row[%s]' % rid, 'old row id not found in terms, pending original_id, merged_ids or change targets')
    rep.note(cid, '%d of %d old rows accounted' % (len(old_rows) - len(missing), len(old_rows)))


def _v12(rep, result, idx):
    cid = rep.start('V12', 'sources_and_routes')
    seen_work = {}
    seen_raw = {}
    route_ids = {}
    for sid, s in idx['sources'].items():
        p = 'sources[%s]' % sid
        wk = s.get('work_key')
        if not isinstance(wk, str) or not wk.strip():
            rep.err(cid, p + '.work_key', 'work_key missing or empty')
        elif wk in seen_work:
            rep.err(cid, p + '.work_key', 'work_key shared with ' + seen_work[wk])
        else:
            seen_work[wk] = sid
        if s.get('access') not in S.ACCESS_ENUM:
            rep.err(cid, p + '.access', 'unknown access ' + str(s.get('access')))
        for f in ('title', 'kind', 'language'):
            _need_text(rep, cid, s, p, f)
        if not isinstance(s.get('academic'), bool):
            rep.err(cid, p + '.academic', 'must be a boolean')
        routes = s.get('routes')
        if not isinstance(routes, list):
            rep.err(cid, p + '.routes', 'routes must be a list')
            routes = []
        for r in routes:
            if not isinstance(r, dict) or not r.get('id') or r.get('access') not in S.ACCESS_ENUM:
                rep.err(cid, p + '.routes', 'route entry needs id and valid access')
                continue
            if r['id'] != sid:
                if r['id'] in route_ids:
                    rep.err(cid, p + '.routes', 'route %s already owned by %s' % (r['id'], route_ids[r['id']]))
                route_ids[r['id']] = sid
        raw_ids = s.get('raw_ids')
        if not isinstance(raw_ids, list) or not raw_ids:
            rep.err(cid, p + '.raw_ids', 'raw_ids must be a non-empty list')
        else:
            for rid in raw_ids:
                if rid in seen_raw:
                    rep.err(cid, p + '.raw_ids', 'raw id %s claimed by %s and %s' % (rid, seen_raw[rid], sid))
                seen_raw[rid] = sid
    for eid, e in idx['evidence'].items():
        sid = e.get('source_id')
        if sid in route_ids and sid not in idx['sources']:
            rep.err(cid, 'evidence[%s].source_id' % eid, 'cites merged route %s instead of primary %s' % (sid, route_ids[sid]))
    rep.note(cid, '%d unique sources, %d merged routes' % (len(idx['sources']), len(route_ids)))


def _v13(rep, result, idx):
    cid = rep.start('V13', 'run_log_and_counts')
    rl = result.get('run_log')
    if not isinstance(rl, dict):
        rep.err(cid, 'result.run_log', 'run_log missing')
        return
    for k in ('skill', 'version', 'case_id', 'mode', 'inputs', 'steps', 'counts', 'tools_used', 'unfinished'):
        if k not in rl:
            rep.err(cid, 'run_log.' + k, 'required key missing')
    for k in TIME_KEYS:
        if k in rl:
            rep.err(cid, 'run_log.' + k, 'timestamp-like key breaks determinism')
    if rl.get('deterministic') is not True or rl.get('offline') is not True:
        rep.err(cid, 'run_log', 'deterministic and offline must both be true')
    if rl.get('case_id') != result.get('case_id'):
        rep.err(cid, 'run_log.case_id', 'does not match result.case_id')
    if rl.get('mode') != result.get('mode'):
        rep.err(cid, 'run_log.mode', 'does not match result.mode')
    steps = rl.get('steps')
    if not isinstance(steps, list) or len(steps) < 5:
        rep.err(cid, 'run_log.steps', 'expected at least 5 recorded steps')
    else:
        for i, st in enumerate(steps):
            if not isinstance(st, dict) or not st.get('action'):
                rep.err(cid, 'run_log.steps[%d]' % i, 'step needs step/action/detail')
                continue
            if not isinstance(st.get('detail'), str) or not st['detail'].strip():
                rep.err(cid, 'run_log.steps[%d].detail' % i, 'step detail must be a non-empty string')
            if not isinstance(st.get('step'), int):
                rep.err(cid, 'run_log.steps[%d].step' % i, 'step number must be an integer')
    cnt = rl.get('counts')
    if not isinstance(cnt, dict):
        rep.err(cid, 'run_log.counts', 'counts missing')
        return
    pairs = (('terms', len(idx['terms'])), ('pending', len(idx['pending'])), ('sources', len(idx['sources'])),
             ('evidence', len(idx['evidence'])), ('changes', len(idx['changes'])),
             ('audit_issues', len(result.get('audit_issues', []) if isinstance(result.get('audit_issues'), list) else [])))
    for k, v in pairs:
        if cnt.get(k) != v:
            rep.err(cid, 'run_log.counts.' + k, 'counts.%s=%r but actual is %d' % (k, cnt.get(k), v))
    tc = cnt.get('target_count')
    expect_met = tc is None or len(idx['terms']) >= tc
    if bool(cnt.get('target_met')) is not expect_met:
        rep.err(cid, 'run_log.counts.target_met', 'target_met inconsistent with target_count and terms')
    rep.note(cid, 'steps=%d counts verified' % (len(steps) if isinstance(steps, list) else 0))


def _v14(rep, result, idx):
    cid = rep.start('V14', 'summary_baseline_uncertainty')
    sm = result.get('summary_md', '')
    if isinstance(sm, str):
        for piece in ('## 术语表', '## 待补证表', '## 来源卡', '## 变更记录', str(result.get('case_id', ''))):
            if piece and piece not in sm:
                rep.err(cid, 'summary_md', 'missing section or id: ' + piece)
        for tid in idx['terms']:
            if ('| ' + tid + ' |') not in sm:
                rep.err(cid, 'summary_md', 'collected term %s not listed in summary table' % tid)
        for pid in idx['pending']:
            if ('| ' + pid + ' |') not in sm:
                rep.err(cid, 'summary_md', 'pending item %s not listed in summary table' % pid)
    else:
        rep.err(cid, 'result.summary_md', 'summary_md must be a string')
    b = result.get('baseline')
    if not isinstance(b, dict) or not isinstance(b.get('naive'), dict) or not isinstance(b.get('skill'), dict):
        rep.err(cid, 'result.baseline', 'baseline must contain naive and skill objects')
    else:
        if b['skill'].get('collected') != len(idx['terms']):
            rep.err(cid, 'baseline.skill.collected', 'does not match number of terms')
        if b['skill'].get('pending') != len(idx['pending']):
            rep.err(cid, 'baseline.skill.pending', 'does not match number of pending items')
        if b['skill'].get('grounded', 0) > b['skill'].get('collected', 0):
            rep.err(cid, 'baseline.skill.grounded', 'grounded cannot exceed collected')
        if b['skill'].get('pending_items_wrongly_collected') != 0:
            rep.err(cid, 'baseline.skill.pending_items_wrongly_collected', 'collected terms must not contain pending-designated items')
        if b['skill'].get('changes_recorded') is not None and b['skill'].get('changes_recorded') != len(idx['changes']):
            rep.err(cid, 'baseline.skill.changes_recorded', 'does not match number of changes')
    u = result.get('uncertainty')
    if not isinstance(u, dict):
        rep.err(cid, 'result.uncertainty', 'uncertainty missing')
    else:
        for k in ('unfinished', 'human_review', 'notes'):
            if not isinstance(u.get(k), list):
                rep.err(cid, 'uncertainty.' + k, 'must be a list')
    if not isinstance(result.get('scope'), dict):
        rep.err(cid, 'result.scope', 'scope must be an object')
    if not isinstance(result.get('audit_issues'), list):
        rep.err(cid, 'result.audit_issues', 'audit_issues must be a list')


def _v15(rep, result, side_dir):
    cid = rep.start('V15', 'side_files_match_result')
    if side_dir is None:
        rep.skip(cid, 'no output directory supplied')
        return
    d = Path(side_dir)
    for key, fn in SIDE_JSON:
        p = d / fn
        if not p.is_file():
            rep.err(cid, fn, 'side file missing from output directory')
            continue
        try:
            val = U.read_json(p, fn)
        except U.GlossaryError as e:
            rep.err(cid, fn, 'unreadable side file: ' + U.err_text(e))
            continue
        if val != result.get(key):
            rep.err(cid, fn, 'side file content differs from result.' + key)
    sp = d / 'summary.md'
    if not sp.is_file():
        rep.err(cid, 'summary.md', 'side file missing from output directory')
    else:
        try:
            txt = sp.read_text(encoding='utf-8-sig')
        except UnicodeDecodeError as e:
            rep.err(cid, 'summary.md', 'not valid UTF-8: ' + str(e.reason))
        else:
            if txt != result.get('summary_md'):
                rep.err(cid, 'summary.md', 'side file content differs from result.summary_md')
    if not (d / 'result.json').is_file():
        rep.err(cid, 'result.json', 'result.json missing from output directory')
    rep.note(cid, 'compared %d json side files plus summary.md' % len(SIDE_JSON))


def verify_result(result, raw=None, srcinfo=None, old_rows=None, side_dir=None):
    """Check an in-memory result dict; raw/srcinfo/old_rows come from the parsed case when available."""
    rep = _Rep()
    rep.start('V04', 'unique_ids')
    if not isinstance(result, dict):
        rep.err('V04', 'result', 'result must be a JSON object')
        return rep.done()

    def _lst(k):
        v = result.get(k)
        if not isinstance(v, list):
            rep.err('V03', 'result.' + k, 'required list missing or not a list')
            return []
        return v

    idx = {'terms': _index(_lst('terms'), 'terms', rep, 'V04'),
           'pending': _index(_lst('pending'), 'pending', rep, 'V04'),
           'evidence': _index(_lst('evidence'), 'evidence', rep, 'V04'),
           'changes': _index(_lst('changes'), 'changes', rep, 'V04'),
           'sources': _index(_lst('sources'), 'sources', rep, 'V04')}
    _v01(rep, result, raw)
    _v02(rep, result, raw)
    _v03(rep, result)
    _v04(rep, result, idx)
    _v05(rep, result, idx)
    _v06(rep, result, idx, srcinfo)
    _v07(rep, result, idx)
    _v08(rep, result, idx)
    _v09(rep, result, idx)
    _v10(rep, result, idx)
    _v11(rep, result, idx, old_rows)
    _v12(rep, result, idx)
    _v13(rep, result, idx)
    _v14(rep, result, idx)
    _v15(rep, result, side_dir)
    return rep.done()


def verify_output(out_dir, case_path=None):
    """Verify result.json plus side files in out_dir; optionally re-check against the raw case."""
    out = Path(out_dir)
    res_path = out / 'result.json'
    if not res_path.is_file():
        raise U.GlossaryError('verify_input', 'result.json not found in output directory')
    result = U.read_json(res_path, 'result')
    if not isinstance(result, dict):
        raise U.GlossaryError('verify_input', 'result.json must contain a JSON object')
    raw, srcinfo, old_rows = None, None, None
    if case_path is not None:
        cp = Path(case_path)
        raw = U.read_json(cp, 'case')
        if not isinstance(raw, dict):
            raise U.GlossaryError('verify_input', 'case file must contain a JSON object')
        base = cp.parent
        diag = []
        lib, _, _, _ = E._resolve_existing(raw, base, diag)
        old_rows = O.normalize_existing(lib)
        srcinfo = S.normalize_sources(raw, base, diag)
    return verify_result(result, raw=raw, srcinfo=srcinfo, old_rows=old_rows, side_dir=out)
