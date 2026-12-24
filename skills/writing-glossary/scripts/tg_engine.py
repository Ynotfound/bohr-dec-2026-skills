"""Pipeline orchestration for writing-glossary: inputs, evidence pool, requests, baseline and outputs."""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path
import tg_util as U
import tg_sources as S
import tg_terms as T
import tg_ops as O
import tg_audit as A


BRIEF_ALIASES = {
    'domain': ['domain', 'field', 'discipline', 'area', 'subject', '领域', '学科'],
    'subfield': ['subfield', 'sub_field', 'subdirection', 'sub_direction', 'direction', 'focus', 'branch', 'specialty',
                 'subdiscipline', '子方向', '细分领域', '方向'],
    'scope': ['scope', 'scope_note', 'scopeNote', 'scope_description', 'scopeDescription', 'coverage', '范围'],
    'target_count': ['target_count', 'targetCount', 'target', 'quantity', 'count', 'expected_count', 'expectedCount',
                     'target_size', 'targetSize', '目标数量'],
    'language': ['language', 'lang', '语言'],
    'concepts': ['concepts', 'concept_list', 'conceptList', 'topics', 'topic_list', 'topicList', 'keywords',
                 'concept_names', 'conceptNames', '候选概念', '概念'],
}
BRIEF_KEYS = ['brief', 'task_brief', 'taskBrief', 'brief_path', 'briefPath', 'task_brief_path', 'taskBriefPath',
              'brief_file', 'briefFile', 'task_brief_file', 'taskBriefFile', 'task_file', 'taskFile', 'task']


def _load_brief_file(base, rel, diagnostics):
    p = base / rel
    if p.is_file():
        try:
            obj = U.read_json(p, 'brief')
            return (obj if isinstance(obj, dict) else {}), p.name
        except U.GlossaryError as e:
            diagnostics.append('brief: ' + e.message)
            return {}, p.name
    diagnostics.append('brief: referenced file not found: %s' % Path(rel).name)
    return None, None


def _resolve_brief(case, base, diagnostics):
    v = U.lookup(case, BRIEF_KEYS)
    brief, name = None, None
    if isinstance(v, dict):
        ref = U.unwrap_ref(v)
        if ref is not None:
            brief, name = _load_brief_file(base, ref, diagnostics)
        else:
            brief, name = dict(v), 'inline'
    elif isinstance(v, str) and v.strip():
        ref = v.strip()
        if ref.lower().endswith('.json') or (base / ref).is_file():
            brief, name = _load_brief_file(base, ref, diagnostics)
        else:
            # treated as an absent brief reference; fall back to default files
            brief = None
    if brief is None:
        for fn in ('brief.json', 'brief', 'task-brief.json', 'task_brief.json'):
            p = base / fn
            if p.is_file():
                try:
                    obj = U.read_json(p, 'brief')
                    brief, name = (obj if isinstance(obj, dict) else {}), fn
                except U.GlossaryError as e:
                    diagnostics.append('brief: ' + e.message)
                    brief = {}
                break
    if brief is None:
        brief = {}
    for canon, aliases in BRIEF_ALIASES.items():
        cur = U.first(brief, aliases)
        if cur is None:
            cur = U.lookup(case, aliases)
        if cur is not None:
            brief[canon] = cur
    if not brief.get('domain'):
        brief['domain'] = '未声明领域'
        diagnostics.append('brief: domain not provided; recorded as 未声明领域')
    if 'concepts' in brief and not isinstance(brief['concepts'], list):
        brief['concepts'] = U.as_list(brief['concepts'])
    tc = U.first(brief, ['target_count', 'target', 'quantity', 'count'])
    try:
        brief['target_count'] = int(tc) if tc is not None and str(tc).strip() != '' else None
    except (TypeError, ValueError):
        brief['target_count'] = None
        diagnostics.append('brief: target_count is not an integer; ignored')
    return brief, name


def _load_ref_json(case, base, keys, filenames, label, diagnostics):
    v = U.lookup(case, keys)
    if isinstance(v, str) and v.strip():
        rel = v.strip()
        p = base / rel
        if p.is_file():
            return U.read_json(p, label), p.name
        diagnostics.append('%s: referenced file not found: %s' % (label, Path(rel).name))
        return None, None
    if isinstance(v, dict):
        ref = U.unwrap_ref(v)
        if ref is not None:
            p = base / ref
            if p.is_file():
                return U.read_json(p, label), p.name
            diagnostics.append('%s: referenced file not found: %s' % (label, Path(ref).name))
            return None, None
        return v, 'inline'
    if isinstance(v, list):
        return v, 'inline'
    for fn in filenames:
        p = base / fn
        if p.is_file():
            return U.read_json(p, label), fn
    return None, None


def _resolve_existing(case, base, diagnostics):
    lib, name = _load_ref_json(case, base,
                               ['existing_library', 'existing-library', 'existingLibrary', 'library', 'old_table',
                                'oldTable', 'existing_terms', 'existingTerms', 'terms_library', 'old-library'],
                               ['existing-library.json', 'existing_library.json', 'existingLibrary.json',
                                'old-table.json', 'old_table.json', 'library.json', 'existing-library', 'old-table',
                                'library'],
                               'existing_library', diagnostics)
    evd, ev_name = None, None
    if isinstance(lib, dict):
        for ek in ('evidence', 'existing_evidence', 'existingEvidence', 'old_evidence'):
            if isinstance(lib.get(ek), list):
                evd = lib[ek]
                break
    evd2, ev_name2 = _load_ref_json(case, base,
                                    ['existing_evidence', 'existing-evidence', 'existingEvidence', 'old_evidence',
                                     'oldEvidence', 'evidence_records', 'evidenceRecords'],
                                    ['existing-evidence.json', 'existing_evidence.json', 'existingEvidence.json',
                                     'old-evidence.json', 'old_evidence.json', 'evidence.json', 'existing-evidence'],
                                    'existing_evidence', diagnostics)
    if evd is None and evd2 is not None:
        evd, ev_name = evd2, ev_name2
    return lib, name, evd, ev_name


def _resolve_requests(case, base, diagnostics):
    raw, name = _load_ref_json(case, base,
                               ['change_requests', 'change-requests', 'changeRequests', 'requests',
                                'maintenance_requests', 'maintenanceRequests', 'request_list', 'requestList',
                                'changes_requested', 'changesRequested', 'requests_file'],
                               ['change-requests.json', 'change_requests.json', 'changeRequests.json', 'requests.json',
                                'maintenance-requests.json', 'change-requests'],
                               'change_requests', diagnostics)
    if isinstance(raw, dict):
        inner = U.first(raw, ['requests', 'change_requests', 'changeRequests', 'request_list', 'requestList',
                              'items', 'list', 'entries', 'changes', 'tasks', 'data'])
        if isinstance(inner, list):
            raw = inner
        elif U.first(raw, ['text', 'request', 'type', 'action']) is not None:
            raw = [raw]
        else:
            raw = []
    return (U.as_list(raw) if raw is not None else []), name


PROVENANCE_KEYS = ['provenance', 'library_provenance', 'libraryProvenance', 'provenance_file', 'provenanceFile',
                   'provenance_path', 'provenancePath', 'library-provenance', 'library_meta', 'libraryMeta']
VERSION_ALIASES = ['version', 'library_version', 'libraryVersion', 'edition', 'release', '版本', '词库版本']
SOURCE_ALIASES = ['source', 'origin', 'provider', 'author', 'creator', 'created_by', '来源']
USAGE_ALIASES = ['usage', 'how_to_use', 'howToUse', 'usage_note', 'usageNote', 'purpose', 'usage_text', '使用方式',
                 '用途', '使用说明']
DESC_ALIASES = ['description', 'about', 'summary', 'note', 'notes', '说明', '描述']
ROW_ID_KEYS = ['id', 'row_id', 'rowId', 'term_id', 'termId', 'old_id', 'oldId', 'term']
ROW_META_KEYS = ['origin', 'source', 'source_note', 'sourceNote', 'note', 'notes', 'provenance', 'status',
                 'remark', '备注', '来源', '说明']
LIBRARY_USAGE_NOTE = ('原表行按所读来源复核：证据充分者保留原 ID 并标注 origin=existing；证据不足者移入待补证表并保留 original_id；'
                      '新增与请求新增分别标注 origin=new/request；原表内容完整保存在 original_rows，修改前后值见 changes。')


def _resolve_provenance(case, base, diagnostics):
    return _load_ref_json(case, base, PROVENANCE_KEYS,
                          ['provenance.json', 'library-provenance.json', 'existing-library-provenance.json',
                           'library_provenance.json', 'provenance'],
                          'provenance', diagnostics)


def _meta_from(src, aliases):
    if not isinstance(src, dict):
        return ''
    candidates = [src, src.get('library'), src.get('meta'), src.get('metadata'), src.get('info')]
    for container in candidates:
        if not isinstance(container, dict):
            continue
        v = U.first(container, aliases)
        if isinstance(v, (str, int, float)) and str(v).strip():
            return str(v).strip()
    return ''


def _row_prov_map(prov):
    out = {}
    if not isinstance(prov, dict):
        return out
    cand = U.first(prov, ['rows', 'entries', 'terms', 'items', 'records', 'row_provenance', 'rowProvenance'])
    if isinstance(cand, list):
        for it in cand:
            if not isinstance(it, dict):
                continue
            rid = str(U.first(it, ROW_ID_KEYS) or '').strip()
            if not rid:
                continue
            parts = []
            for k in ROW_META_KEYS:
                v = it.get(k)
                if isinstance(v, (str, int, float)) and str(v).strip() and str(v).strip() not in parts:
                    parts.append(str(v).strip())
            if parts:
                out[rid] = '; '.join(parts)
    elif isinstance(cand, dict):
        for rid in sorted(cand, key=lambda x: str(x)):
            v = cand[rid]
            if isinstance(v, str) and v.strip():
                out[str(rid)] = v.strip()
            elif isinstance(v, dict):
                parts = []
                for k in ROW_META_KEYS:
                    x = v.get(k)
                    if isinstance(x, (str, int, float)) and str(x).strip() and str(x).strip() not in parts:
                        parts.append(str(x).strip())
                if parts:
                    out[str(rid)] = '; '.join(parts)
    return out


def apply_row_provenance(rows, prov):
    rm = _row_prov_map(prov)
    n = 0
    for r in rows:
        extra = rm.get(r['id'], '')
        if not extra:
            continue
        cur = (r.get('provenance') or '').strip()
        if not cur:
            r['provenance'] = extra
            n += 1
        elif extra not in cur:
            r['provenance'] = cur + '; ' + extra
            n += 1
    return n


def build_library_info(rows, lib_raw, prov, lib_name, prov_name, terms, pendings, changes):
    version = _meta_from(prov, VERSION_ALIASES) or _meta_from(lib_raw, VERSION_ALIASES)
    source = _meta_from(prov, SOURCE_ALIASES) or _meta_from(lib_raw, SOURCE_ALIASES)
    usage = _meta_from(prov, USAGE_ALIASES) or _meta_from(lib_raw, USAGE_ALIASES)
    description = _meta_from(prov, DESC_ALIASES) or _meta_from(lib_raw, DESC_ALIASES)
    original_rows = []
    for r in rows:
        original_rows.append({
            'id': r['id'], 'zh': r['zh'], 'en': r['en'], 'subfield': r.get('subfield', ''),
            'definition': r.get('definition', ''), 'boundary': r.get('boundary', ''),
            'aliases': list(r.get('aliases', [])), 'evidence_ids': list(r.get('evidence_ids', [])),
            'status': r.get('status', ''), 'provenance': r.get('provenance', ''),
        })
    digest = ''
    if original_rows:
        digest = 'sha256:' + hashlib.sha256(
            json.dumps(original_rows, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:16]
    old_ids = {r['id'] for r in rows}
    merged = []
    for c in changes:
        for m in c.get('merged_ids', []):
            if m in old_ids and m not in merged:
                merged.append(m)
    return {
        'present': bool(rows or lib_raw is not None or prov is not None),
        'library_file': lib_name or '',
        'provenance_file': prov_name or '',
        'version': version,
        'source': source,
        'usage': usage,
        'description': description,
        'rows_total': len(rows),
        'rows_digest': digest,
        'original_rows': original_rows,
        'row_provenance_records': len(_row_prov_map(prov)),
        'kept_existing_terms': sum(1 for t in terms if t.get('origin') == 'existing'),
        'pending_from_existing': sum(1 for p in pendings if p.get('original_id')),
        'merged_existing_ids': sorted(merged, key=lambda x: str(x)),
        'new_terms': sum(1 for t in terms if t.get('origin') == 'new'),
        'request_terms': sum(1 for t in terms if t.get('origin') == 'request'),
        'pending_new': sum(1 for p in pendings if not p.get('original_id')),
        'usage_note': LIBRARY_USAGE_NOTE,
    }


def _mode(raw, rows, req_raw):
    vraw = U.first(raw, ['mode', 'case_type', 'caseType', 'task_type', 'taskType', 'case', 'stage', 'scene', 'case_name'])
    if isinstance(vraw, dict):
        vraw = U.first(vraw, ['type', 'value', 'name', 'mode'])
    v = str(vraw or '').strip().lower()
    m = {'c01': 'audit', 'c02': 'build', 'c03': 'maintain', 'c1': 'audit', 'c2': 'build', 'c3': 'maintain',
         'audit': 'audit', 'build': 'build', 'maintain': 'maintain', 'maintenance': 'maintain', 'update': 'maintain',
         'curate': 'audit', 'curation': 'audit', 'library_audit': 'audit', 'build_library': 'build',
         '审查': 'audit', '审计': 'audit', '核查': 'audit', '建设': 'build', '建库': 'build', '术语库建设': 'build',
         '维护': 'maintain', '更新': 'maintain', '变更': 'maintain'}
    if v in m:
        return m[v], 'declared'
    key = v.replace('-', '_').replace(' ', '_')
    if key in m:
        return m[key], 'declared'
    for tok, mode in (('c01', 'audit'), ('c02', 'build'), ('c03', 'maintain'),
                      ('c1', 'audit'), ('c2', 'build'), ('c3', 'maintain')):
        if tok in key:
            return mode, 'declared'
    for word in ('maintain', 'maintenance', 'update', '维护', '更新', '变更'):
        if key.startswith(word) or word in key:
            return 'maintain', 'declared'
    for word in ('audit', 'review', 'curate', 'check', '审查', '审计', '核查'):
        if key.startswith(word) or word in key:
            return 'audit', 'declared'
    for word in ('build', 'construct', 'create', 'construct', '建设', '建库'):
        if key.startswith(word) or word in key:
            return 'build', 'declared'
    if req_raw:
        return 'maintain', 'inferred'
    if rows:
        return 'audit', 'inferred'
    return 'build', 'inferred'


class Ids:
    def __init__(self, existing_ids, default_prefix, default_width):
        found = []
        for s in existing_ids:
            m = re.fullmatch(r'([A-Za-z]+)([-_]?)(\d+)', str(s))
            if m:
                found.append((m.group(1) + m.group(2), len(m.group(3)), int(m.group(3))))
        if found:
            self.prefix, self.width = found[0][0], found[0][1]
            self.next = max(f[2] for f in found) + 1
        else:
            self.prefix, self.width = default_prefix, default_width
            self.next = 1
        self.used = set(str(x) for x in existing_ids)

    def take(self, reserved=None):
        while True:
            cand = '%s%0*d' % (self.prefix, self.width, self.next)
            self.next += 1
            if cand in self.used or (reserved and cand in reserved):
                continue
            self.used.add(cand)
            return cand


def _id_sort_key(s):
    m = re.fullmatch(r'([A-Za-z_]+?)([-_]?)(\d+)', str(s))
    if m:
        return (m.group(1), int(m.group(3)), str(s))
    return (str(s), 0, str(s))


def _ev_key(rec):
    if rec.get('origin') == 'existing' and rec.get('old_id'):
        return 'old:' + str(rec['old_id'])
    return 'new:%s|%s' % (rec.get('source_id', ''), U.norm_quote(rec.get('quote', '')))


def build_old_ev_records(old_evs, srcinfo):
    records, order = {}, []
    for ev in old_evs:
        eid = ev['id']
        if eid in records:
            continue
        primary_id, src = S.canonical_source(ev['source_id'], srcinfo)
        quote_status = 'source_missing'
        access, academic, kind = 'missing', False, 'unknown'
        read_scope = ev.get('read_scope') or ''
        if src:
            access, academic, kind = src['access'], src['academic'], src['kind']
            if not read_scope:
                read_scope = 'full_text' if access == 'full_text' else ('abstract' if access == 'abstract_only' else access)
            if src['sections']:
                quote_status = 'verified' if O.quote_in_source(ev['quote'], src['text_all']) else 'not_found'
            else:
                quote_status = 'unverified_no_text'
        else:
            read_scope = read_scope or 'unknown'
        rec = {
            'old_id': eid, 'origin': 'existing', 'source_id': primary_id or ev['source_id'],
            'original_source_id': ev['source_id'] if primary_id and primary_id != ev['source_id'] else '',
            'locator': ev.get('locator', ''), 'quote': ev.get('quote', ''), 'read_scope': read_scope,
            'access': access, 'academic': academic, 'kind': kind, 'quote_status': quote_status,
            'is_gloss': False, 'def_hit': U.cue_hit(ev.get('quote', ''), U.DEF_CUES),
            'bound_hit': U.cue_hit(ev.get('quote', ''), U.BOUNDARY_CUES), 'matched': [], 'term_ids': list(ev.get('term_ids', [])),
        }
        records[eid] = rec
        order.append(eid)
    return records, order


class EvPool:
    def __init__(self, old_records, old_order, srcinfo):
        self.srcinfo = srcinfo
        self.ids = Ids(list(old_records.keys()), 'EV-', 3)
        self.entries = {}
        self.key_to_id = {}
        for eid in old_order:
            rec = old_records[eid]
            self.key_to_id[_ev_key(rec)] = eid
            self.entries[eid] = {'rec': rec, 'id': eid, 'term_ids': [], 'pending_ids': []}

    def ensure(self, rec):
        k = _ev_key(rec)
        if k in self.key_to_id:
            eid = self.key_to_id[k]
            if rec.get('origin') != 'existing':
                ent = self.entries[eid]['rec']
                if not ent.get('def_hit') and rec.get('def_hit'):
                    ent['def_hit'] = rec.get('def_hit')
                if not ent.get('bound_hit') and rec.get('bound_hit'):
                    ent['bound_hit'] = rec.get('bound_hit')
                if rec.get('is_gloss'):
                    ent['is_gloss'] = True
            return eid
        eid = self.ids.take()
        self.key_to_id[k] = eid
        self.entries[eid] = {'rec': dict(rec), 'id': eid, 'term_ids': [], 'pending_ids': []}
        return eid

    def resolve(self, refs):
        out = []
        for rec in refs or []:
            if rec is None:
                continue
            eid = self.ensure(rec)
            if eid not in out:
                out.append(eid)
        return out

    def output(self, terms, pendings):
        for t in terms:
            for eid in t.get('evidence_ids', []):
                if eid in self.entries and t['id'] not in self.entries[eid]['term_ids']:
                    self.entries[eid]['term_ids'].append(t['id'])
        for p in pendings:
            for eid in p.get('evidence_ids', []):
                if eid in self.entries and p['id'] not in self.entries[eid]['pending_ids']:
                    self.entries[eid]['pending_ids'].append(p['id'])
        out = []
        for eid, ent in sorted(self.entries.items(), key=lambda kv: _id_sort_key(kv[0])):
            r = ent['rec']
            src = self.srcinfo['by_id'].get(r.get('source_id', ''))
            cue_d = (r.get('def_hit') or ['', 0, 0])[0] if r.get('def_hit') else ''
            cue_b = (r.get('bound_hit') or ['', 0, 0])[0] if r.get('bound_hit') else ''
            if r.get('origin') == 'existing':
                out.append({
                    'id': eid, 'source_id': r.get('source_id', ''), 'locator': r.get('locator', ''),
                    'quote': r.get('quote', ''), 'read_scope': r.get('read_scope', ''),
                    'academic': bool(r.get('academic')), 'kind': r.get('kind', ''),
                    'language': src['language'] if src else 'unknown',
                    'match_type': 'existing_record', 'is_gloss': bool(r.get('is_gloss')),
                    'definition_cue': cue_d, 'boundary_cue': cue_b,
                    'quote_status': r.get('quote_status', ''), 'origin': 'existing',
                    'original_source_id': r.get('original_source_id', ''),
                    'term_ids': sorted(ent['term_ids']), 'pending_ids': sorted(ent['pending_ids']),
                })
            else:
                out.append({
                    'id': eid, 'source_id': r.get('source_id', ''), 'locator': r.get('locator', ''),
                    'quote': r.get('quote', ''), 'read_scope': r.get('read_scope', ''),
                    'academic': bool(r.get('academic')), 'kind': r.get('kind', ''),
                    'language': src['language'] if src else 'unknown',
                    'match_type': 'gloss' if r.get('is_gloss') else ('definition' if r.get('def_hit') else 'usage'),
                    'is_gloss': bool(r.get('is_gloss')), 'definition_cue': cue_d, 'boundary_cue': cue_b,
                    'quote_status': 'verified', 'origin': 'extracted', 'original_source_id': '',
                    'term_ids': sorted(ent['term_ids']), 'pending_ids': sorted(ent['pending_ids']),
                })
        return out


def _serialize_term(d, tid, pool):
    ev_ids = pool.resolve(d.get('evidence_refs', []))
    def_ev = d.get('definition_evidence_ref')
    b_ev = d.get('boundary_evidence_ref')
    return {
        'id': tid, 'zh': d['zh'], 'en': d['en'], 'subfield': d.get('subfield', ''),
        'definition': d.get('definition', ''), 'definition_basis': d.get('definition_basis', ''),
        'definition_source': d.get('definition_source', ''), 'definition_inherited': bool(d.get('definition_inherited', False)),
        'definition_evidence_id': pool.ensure(def_ev) if def_ev is not None else '',
        'boundary': d.get('boundary', ''), 'boundary_source': d.get('boundary_source', ''),
        'boundary_unspecified': bool(d.get('boundary_unspecified', False)),
        'boundary_evidence_id': pool.ensure(b_ev) if b_ev is not None else '',
        'aliases': list(d.get('aliases', [])), 'acronyms': list(d.get('acronyms', [])),
        'evidence_ids': ev_ids, 'status': 'collected', 'review_status': d.get('review_status', 'pending_review'),
        'origin': d.get('origin', 'new'), 'original_id': d.get('original_id', ''),
        'audit_issues': list(d.get('audit_issues', [])), 'source_note': d.get('source_note', ''),
    }


def _serialize_pending(d, pid, pool):
    ev_ids = pool.resolve(d.get('evidence_refs', []))
    return {
        'id': pid, 'zh': d.get('zh', ''), 'en': d.get('en', ''), 'subfield': d.get('subfield', ''),
        'aliases': list(d.get('aliases', [])), 'reason': d.get('reason', ''),
        'reason_detail': d.get('reason_detail', ''), 'suggested_action': d.get('suggested_action', ''),
        'evidence_ids': ev_ids, 'source_refs': list(d.get('source_refs', [])),
        'status': 'pending', 'review_status': d.get('review_status', 'pending_review'),
        'original_id': d.get('original_id', ''), 'audit_issues': list(d.get('audit_issues', [])),
        'source_note': d.get('source_note', ''),
    }


def _match_terms(rq, terms, pendings):
    t_hits, p_hits = [], []
    for tok in rq.get('id_candidates', []):
        for t in terms:
            if t['id'] == tok and t not in t_hits:
                t_hits.append(t)
        for p in pendings:
            if (p.get('original_id') == tok or p['id'] == tok) and p not in p_hits:
                p_hits.append(p)
    return t_hits, p_hits


def _match_by_names(rq, terms, pendings):
    pairs = list(rq.get('pairs', []))
    if rq.get('zh') or rq.get('en'):
        pairs.append((rq.get('zh', ''), rq.get('en', '')))
    t_hits, p_hits = [], []
    text = rq.get('text', '')
    low = text.lower()
    for t in terms:
        tz, te = U.norm_zh(t.get('zh', '')), U.norm_en(t.get('en', ''))
        if any((z and tz and U.norm_zh(z) == tz) or (e and te and U.norm_en(e) == te) for z, e in pairs):
            t_hits.append(t)
        elif not pairs and ((t.get('zh') and t['zh'] in text) or (t.get('en') and t['en'].lower() in low)):
            t_hits.append(t)
    for p in pendings:
        pz, pe = U.norm_zh(p.get('zh', '')), U.norm_en(p.get('en', ''))
        if any((z and pz and U.norm_zh(z) == pz) or (e and pe and U.norm_en(e) == pe) for z, e in pairs):
            p_hits.append(p)
        elif not pairs and ((p.get('zh') and p['zh'] in text) or (p.get('en') and p['en'].lower() in low)):
            p_hits.append(p)
    return t_hits, p_hits


def _gloss_ids(t, pool):
    out = []
    for eid in t.get('evidence_ids', []):
        ent = pool.entries.get(eid)
        if ent and ent['rec'].get('is_gloss'):
            out.append(eid)
    return out


BARE_VERB_ZH = r'(?:新增|补充|添加|补录|加入|纳入|增加|收录|提取)'
BARE_VERB_EN = r'(?:add|insert|include|append)'


def _bare_request_term(text):
    """Extract a single bare term (no zh-en pair) from an add_term request text."""
    s = str(text or '')
    for m in re.finditer(r'[「『“"]([^」』”"]{2,40})[」』”"]', s):
        seg = m.group(1).strip()
        if U.has_han(seg):
            z = U.trim_zh(seg)
            if 2 <= len(z) <= 12:
                return z, ''
        elif re.fullmatch(r"[A-Za-z][A-Za-z0-9\- ]{2,40}", seg):
            w = U.clean_en(seg)
            if w:
                return '', w
    m = re.search(BARE_VERB_ZH + r'\s*(?:术语|词条|概念|词)?\s*[：:]?\s*([A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff·\-]{1,15})', s)
    if m:
        cand = m.group(1).strip('，。；：、,.;:')
        han = U.trim_zh(cand) if U.has_han(cand) else ''
        if 2 <= len(han) <= 12:
            return han, ''
        if not U.has_han(cand):
            w = U.clean_en(cand)
            if w:
                return '', w
    m = re.search(BARE_VERB_EN + r'\s*(?:term|entry|concept)?\s*[：:]?\s*([A-Za-z][A-Za-z\- ]{2,40})', s, re.I)
    if m:
        words = m.group(1).strip(' ,.;:').split()
        while words and words[-1].lower() in ('term', 'terms', 'please', 'into', 'to', 'the', 'library', 'glossary'):
            words.pop()
        if 1 <= len(words) <= 6:
            w = U.clean_en(' '.join(words))
            if w:
                return '', w
    return '', ''


def _process_requests(rq_list, terms, pendings, srcinfo, pool, maps, term_ids, pending_ids, changes, diagnostics):
    for rq in rq_list:
        rtype = rq['type']
        rqid = rq['id']
        th, ph = _match_terms(rq, terms, pendings)
        if not th and not ph:
            th, ph = _match_by_names(rq, terms, pendings)
        if rtype == 'verify_mapping':
            if th:
                for t in th:
                    st = A.mapping_status(t['zh'], t['en'], maps)
                    ok = st == 'supported'
                    changes.append({'request_id': rqid, 'action': 'verify_mapping', 'target_type': 'term', 'target_id': t['id'], 'merged_ids': [],
                                    'before': {'zh': t['zh'], 'en': t['en'], 'mapping_status': st},
                                    'after': {'zh': t['zh'], 'en': t['en'], 'verified': ok},
                                    'reason': 'mapping confirmed by full-text bilingual gloss' if ok else ('abstract-level gloss only' if st == 'supported_abstract' else 'mapping not supported by full-text gloss'),
                                    'result': 'confirmed' if ok else 'needs_review', 'issue_code': '', 'evidence_ids': _gloss_ids(t, pool)[:2]})
            elif ph:
                for p in ph:
                    changes.append({'request_id': rqid, 'action': 'verify_mapping', 'target_type': 'pending', 'target_id': p['id'], 'merged_ids': [],
                                    'before': {'zh': p['zh'], 'en': p['en'], 'reason': p['reason']},
                                    'after': {'status': 'pending', 'reason': p['reason']},
                                    'reason': 'target is still pending: ' + p['reason'], 'result': 'still_pending', 'issue_code': p['reason'], 'evidence_ids': []})
            else:
                changes.append({'request_id': rqid, 'action': 'verify_mapping', 'target_type': 'term', 'target_id': '', 'merged_ids': [],
                                'before': {'request': rq['text']}, 'after': {'result': 'unresolved'},
                                'reason': 'target term not found for request ' + rqid, 'result': 'unresolved', 'issue_code': 'target_not_found', 'evidence_ids': []})
                diagnostics.append('request %s: target not found' % rqid)
        elif rtype == 'merge_duplicates':
            if len(th) >= 2:
                th_sorted = sorted(th, key=lambda t: _id_sort_key(t['id']))
                surv = th_sorted[0]
                for other in th_sorted[1:]:
                    added = []
                    for a in [other['zh'], other['en']] + list(other.get('aliases', [])):
                        if a and a != surv['zh'] and a != surv['en'] and a not in surv['aliases']:
                            surv['aliases'].append(a)
                            added.append(a)
                    for eid in other.get('evidence_ids', []):
                        if eid not in surv['evidence_ids']:
                            surv['evidence_ids'].append(eid)
                    if other.get('audit_issues'):
                        surv.setdefault('audit_issues', []).extend(other['audit_issues'])
                    terms.remove(other)
                    changes.append({'request_id': rqid, 'action': 'merge_duplicate', 'target_type': 'term', 'target_id': surv['id'], 'merged_ids': [other['id']],
                                    'before': {'survivor_id': surv['id'], 'merged_id': other['id'], 'merged_zh': other['zh'], 'merged_en': other['en']},
                                    'after': {'merged_into': surv['id'], 'aliases_added': [a for a in [other['zh'], other['en']] if a and a not in (surv['zh'], surv['en'])]},
                                    'reason': 'merged by change request', 'result': 'merged', 'issue_code': '', 'evidence_ids': []})
            else:
                merged_ids = [tok for tok in rq.get('id_candidates', [])]
                prior = [c for c in changes if c.get('action') == 'merge_duplicate' and set(c.get('merged_ids', [])) & set(merged_ids)]
                if not merged_ids:
                    prior = [c for c in changes if c.get('action') == 'merge_duplicate' and c.get('merged_ids') and c.get('result') in ('merged', 'already_merged')]
                if prior:
                    c0 = prior[0]
                    extra = [m for m in merged_ids if m != c0['target_id'] and m not in c0.get('merged_ids', [])]
                    if not merged_ids:
                        all_merged = []
                        for c in prior:
                            for m in c.get('merged_ids', []):
                                if m not in all_merged:
                                    all_merged.append(m)
                        changes.append({'request_id': rqid, 'action': 'merge_duplicate', 'target_type': 'term', 'target_id': c0['target_id'],
                                        'merged_ids': all_merged,
                                        'before': {'requested_ids': [], 'request_text': rq.get('text', '')},
                                        'after': {'merged_into': c0['target_id'], 'status': 'already merged during audit',
                                                  'audit_merges': [{'target_id': c['target_id'], 'merged_ids': list(c.get('merged_ids', []))} for c in prior]},
                                        'reason': 'duplicate word forms already merged by audit; request named no explicit IDs',
                                        'result': 'already_merged', 'issue_code': 'duplicate_word_form', 'evidence_ids': []})
                    else:
                        changes.append({'request_id': rqid, 'action': 'merge_duplicate', 'target_type': 'term', 'target_id': c0['target_id'],
                                        'merged_ids': list(c0.get('merged_ids', [])) + extra,
                                        'before': {'requested_ids': merged_ids}, 'after': {'merged_into': c0['target_id'], 'status': 'already merged during audit'},
                                        'reason': 'duplicate already merged by audit; survivor kept stable', 'result': 'already_merged', 'issue_code': 'duplicate_word_form', 'evidence_ids': []})
                else:
                    hits = [t for t in terms if t['id'] in merged_ids] + [p for p in pendings if p.get('original_id') in merged_ids or p['id'] in merged_ids]
                    if len(hits) == 1:
                        changes.append({'request_id': rqid, 'action': 'merge_duplicate', 'target_type': 'term', 'target_id': hits[0].get('id', hits[0].get('original_id', '')), 'merged_ids': [],
                                        'before': {'requested_ids': merged_ids}, 'after': {'status': 'single entry; nothing to merge'},
                                        'reason': 'only one matching entry; no duplicate to merge', 'result': 'no_duplicate', 'issue_code': '', 'evidence_ids': []})
                    else:
                        changes.append({'request_id': rqid, 'action': 'merge_duplicate', 'target_type': 'term', 'target_id': '', 'merged_ids': [],
                                        'before': {'requested_ids': merged_ids}, 'after': {'status': 'unresolved'},
                                        'reason': 'targets not found or ambiguous for merge request ' + rqid, 'result': 'unresolved', 'issue_code': 'target_not_found', 'evidence_ids': []})
                        diagnostics.append('request %s: merge targets not found' % rqid)
        elif rtype == 'dedupe_sources':
            merged = []
            for s in srcinfo['sources']:
                for r in s.get('routes', []):
                    merged.append({'id': r['id'], 'merged_into': s['id'], 'access': r['access']})
            changes.append({'request_id': rqid, 'action': 'dedupe_sources', 'target_type': 'sources', 'target_id': 'sources',
                            'merged_ids': [m['id'] for m in merged],
                            'before': {'raw_source_entries': srcinfo['raw_count']}, 'after': {'unique_works': len(srcinfo['sources']), 'merged_routes': merged},
                            'reason': 'entries sharing DOI or normalized title are one work; citations keep the readable route',
                            'result': 'merged' if merged else 'no_duplicate_routes', 'issue_code': '', 'evidence_ids': []})
        elif rtype == 'check_boundary':
            if th:
                for t in th:
                    ok = not t.get('boundary_unspecified', False)
                    b_ev = [eid for eid in t.get('evidence_ids', []) if pool.entries.get(eid) and pool.entries[eid]['rec'].get('bound_hit')]
                    changes.append({'request_id': rqid, 'action': 'check_boundary', 'target_type': 'term', 'target_id': t['id'], 'merged_ids': [],
                                    'before': {'boundary': t.get('boundary', ''), 'boundary_source': t.get('boundary_source', '')},
                                    'after': {'boundary': t.get('boundary', ''), 'boundary_unspecified': t.get('boundary_unspecified', False)},
                                    'reason': 'boundary confirmed against quoted sentence' if ok else 'materials give no explicit boundary; default statement kept',
                                    'result': 'confirmed' if ok else 'unspecified', 'issue_code': '' if ok else 'boundary_unspecified', 'evidence_ids': b_ev[:2]})
            elif ph:
                for p in ph:
                    changes.append({'request_id': rqid, 'action': 'check_boundary', 'target_type': 'pending', 'target_id': p['id'], 'merged_ids': [],
                                    'before': {'status': 'pending'}, 'after': {'status': 'pending', 'reason': p['reason']},
                                    'reason': 'target stays pending; boundary cannot be confirmed without full-text evidence',
                                    'result': 'still_pending', 'issue_code': p['reason'], 'evidence_ids': []})
            else:
                changes.append({'request_id': rqid, 'action': 'check_boundary', 'target_type': 'term', 'target_id': '', 'merged_ids': [],
                                'before': {'request': rq['text']}, 'after': {'result': 'unresolved'},
                                'reason': 'target term not found for request ' + rqid, 'result': 'unresolved', 'issue_code': 'target_not_found', 'evidence_ids': []})
                diagnostics.append('request %s: target not found' % rqid)
        elif rtype == 'add_term':
            pairs = list(rq.get('pairs', []))
            if not pairs and (rq.get('zh') or rq.get('en')):
                pairs = [(rq.get('zh', ''), rq.get('en', ''))]
            if not pairs:
                zh0, en0 = _bare_request_term(rq.get('text', ''))
                if zh0 or en0:
                    pairs = [(zh0, en0)]
            if not pairs:
                changes.append({'request_id': rqid, 'action': 'add_term', 'target_type': 'pending', 'target_id': '', 'merged_ids': [],
                                'before': {'request': rq['text']}, 'after': {'result': 'unresolved'},
                                'reason': 'no term pair could be parsed from request ' + rqid, 'result': 'unresolved', 'issue_code': 'unparsed_term', 'evidence_ids': []})
                diagnostics.append('request %s: could not parse term pair' % rqid)
            for zh, en in pairs:
                zk, ek = U.norm_zh(zh), U.norm_en(en)
                hit_t = [t for t in terms if (zk and U.norm_zh(t.get('zh', '')) == zk) or (ek and U.norm_en(t.get('en', '')) == ek)]
                hit_p = [p for p in pendings if (zk and U.norm_zh(p.get('zh', '')) == zk) or (ek and U.norm_en(p.get('en', '')) == ek)]
                if hit_t:
                    changes.append({'request_id': rqid, 'action': 'add_term', 'target_type': 'term', 'target_id': hit_t[0]['id'], 'merged_ids': [],
                                    'before': {'zh': zh, 'en': en}, 'after': {'status': 'already_collected', 'id': hit_t[0]['id']},
                                    'reason': 'term already present in the collected table', 'result': 'already_exists', 'issue_code': '', 'evidence_ids': list(hit_t[0].get('evidence_ids', []))[:2]})
                elif hit_p:
                    p = hit_p[0]
                    changes.append({'request_id': rqid, 'action': 'add_term', 'target_type': 'pending', 'target_id': p['id'], 'merged_ids': [],
                                    'before': {'zh': zh, 'en': en}, 'after': {'status': 'pending', 'pending_id': p['id'], 'reason': p['reason']},
                                    'reason': 'not added to terms: ' + p['reason_detail'], 'result': 'pending_only', 'issue_code': p['reason'], 'evidence_ids': list(p.get('evidence_ids', []))[:2]})
                else:
                    units = T.readable_units(srcinfo)
                    c = T.seed_concept({'zh': zh, 'en': en, 'refs': []}, units)
                    blocked = T.blocked_from_titles([zh, en], srcinfo)
                    for tok in rq.get('id_candidates', []):
                        pid, src = S.canonical_source(tok, srcinfo)
                        if src and src['access'] in A.BLOCKED_ACCESS:
                            b = {'id': src['id'], 'access': src['access']}
                            if b not in blocked:
                                blocked.append(b)
                    c['blocked'] = blocked
                    combined = A.concept_evidence(c, [], c.get('evidence', []))
                    decision = T.decide(c, combined)
                    if decision['outcome'] == 'collected':
                        draft = A.make_term(c, zh, en, None, decision, combined, [], '', 'request')
                        t = _serialize_term(draft, term_ids.take(), pool)
                        terms.append(t)
                        changes.append({'request_id': rqid, 'action': 'add_term', 'target_type': 'term', 'target_id': t['id'], 'merged_ids': [],
                                        'before': {'zh': zh, 'en': en}, 'after': {'status': 'collected', 'id': t['id']},
                                        'reason': 'new term collected with ' + decision['basis'], 'result': 'added', 'issue_code': '', 'evidence_ids': list(t.get('evidence_ids', []))[:2]})
                    else:
                        draft = A.make_pending(c, zh, en, None, decision, combined, [], '', blocked)
                        p = _serialize_pending(draft, pending_ids.take(), pool)
                        pendings.append(p)
                        changes.append({'request_id': rqid, 'action': 'add_term', 'target_type': 'pending', 'target_id': p['id'], 'merged_ids': [],
                                        'before': {'zh': zh, 'en': en}, 'after': {'status': 'pending', 'id': p['id'], 'reason': p['reason']},
                                        'reason': 'new term not collected: ' + p['reason_detail'], 'result': 'pending_only', 'issue_code': p['reason'], 'evidence_ids': list(p.get('evidence_ids', []))[:2]})
        elif rtype == 'access_impact':
            blocked_sources = []
            for s in srcinfo['sources']:
                if s['access'] in A.BLOCKED_ACCESS:
                    blocked_sources.append({'id': s['id'], 'access': s['access'], 'title': s.get('title', '')})
            blocked_ids = {b['id'] for b in blocked_sources}
            affected_pending = []
            for p in pendings:
                hit = any(sr.get('id') in blocked_ids for sr in p.get('source_refs', []))
                if not hit:
                    for eid in p.get('evidence_ids', []):
                        ent = pool.entries.get(eid)
                        if ent and ent['rec'].get('source_id') in blocked_ids and ent['rec'].get('quote_status') != 'verified':
                            hit = True
                            break
                if hit:
                    affected_pending.append(p['id'])
            affected_terms = []
            for t in terms:
                for eid in t.get('evidence_ids', []):
                    ent = pool.entries.get(eid)
                    if ent and ent['rec'].get('source_id') in blocked_ids and ent['rec'].get('quote_status') not in ('verified', None):
                        affected_terms.append(t['id'])
                        break
            changes.append({'request_id': rqid, 'action': 'access_impact', 'target_type': 'sources', 'target_id': 'sources', 'merged_ids': [],
                            'before': {'blocked_sources': blocked_sources},
                            'after': {'affected_pending': affected_pending, 'affected_terms': affected_terms},
                            'reason': 'no quotes are fabricated for inaccessible sources; items relying on them stay pending and collected terms are unaffected',
                            'result': 'reported', 'issue_code': '', 'evidence_ids': []})
        else:
            changes.append({'request_id': rqid, 'action': 'unrecorded_request', 'target_type': '', 'target_id': '', 'merged_ids': [],
                            'before': {'request': rq['text'], 'explicit_type': rq['explicit_type']}, 'after': {'result': 'unresolved'},
                            'reason': 'request type not recognized; recorded for human review', 'result': 'unresolved', 'issue_code': 'unknown_request', 'evidence_ids': []})
            diagnostics.append('request %s: unrecognized request type' % rqid)


def _naive_terms(srcinfo, rows, requests, glosses):
    naive = {}
    def put(zh, en, origin):
        key = U.norm_zh(zh) if zh else ('en:' + U.norm_en(en))
        naive[key] = {'zh': zh, 'en': en, 'origin': origin, 'old_id': origin.split(':', 1)[1] if origin.startswith('existing:') else ''}
    for g in glosses:
        put(g['zh'], g['en'], 'gloss:' + g['source_id'])
    for row in rows:
        put(row['zh'], row['en'], 'existing:' + row['id'])
    for rq in requests:
        pairs = list(rq.get('pairs', []))
        if pairs:
            for zh, en in pairs:
                put(zh, en, 'request:' + rq['id'])
        elif rq.get('zh') or rq.get('en'):
            put(rq.get('zh', ''), rq.get('en', ''), 'request:' + rq['id'])
    return list(naive.values())


def _full_def_def(zh, en, units):
    names = [n for n in (zh, en) if n]
    pats = [U.word_regex(n) for n in names]
    pats = [p for p in pats if p is not None]
    for src in units:
        if not (src.get('academic') and src.get('access') == 'full_text'):
            continue
        for loc, stext in src['sections']:
            for sent in U.split_sentences(stext):
                if any(p.search(sent) for p in pats) and U.cue_hit(sent, U.DEF_CUES):
                    return True
    return False


def _first_sentence(zh, en, units):
    pats = [p for p in (U.word_regex(n) for n in (zh, en) if n) if p is not None]
    for src in units:
        for loc, stext in src['sections']:
            for sent in U.split_sentences(stext):
                if any(p.search(sent) for p in pats):
                    return sent
    return ''


def compute_baseline(srcinfo, rows, requests, glosses, maps, terms, pendings, evidence_out, changes):
    units = T.readable_units(srcinfo)
    naive = _naive_terms(srcinfo, rows, requests, glosses)

    def grounded(zh, en):
        return A.mapping_status(zh, en, maps) == 'supported' and _full_def_def(zh, en, units)

    ng = sum(1 for t in naive if grounded(t['zh'], t['en']))
    sg = sum(1 for t in terms if grounded(t.get('zh', ''), t.get('en', '')))
    ev_status = {e['id']: e.get('quote_status', '') for e in evidence_out}
    ev_loc = {e['id']: bool(e.get('locator')) for e in evidence_out}

    def traceable(t):
        ids = t.get('evidence_ids', [])
        return bool(ids) and all(ev_status.get(i) == 'verified' and ev_loc.get(i) for i in ids)

    st = sum(1 for t in terms if traceable(t))
    naive_sent = sum(1 for t in naive if _first_sentence(t['zh'], t['en'], units))
    pend_keys = {(U.norm_zh(p.get('zh', '')), U.norm_en(p.get('en', ''))) for p in pendings}
    naive_keys = {(U.norm_zh(t['zh']), U.norm_en(t['en'])) for t in naive}
    wrong = len(pend_keys & naive_keys)
    naive_old = sum(1 for r in rows if any(n.get('old_id') == r['id'] for n in naive))
    surviving = {t['id'] for t in terms} | {p.get('original_id') for p in pendings if p.get('original_id')}
    merged = set()
    for c in changes:
        merged.update(c.get('merged_ids', []))
    skill_old = sum(1 for r in rows if r['id'] in surviving or r['id'] in merged)
    return {
        'naive': {'collected': len(naive), 'grounded': ng, 'old_ids_retained': naive_old,
                  'sources_counted': srcinfo['raw_count'], 'pending': 0,
                  'verifiable_quotes_with_locator': 0, 'sentences_found': naive_sent,
                  'pending_items_wrongly_collected': wrong},
        'skill': {'collected': len(terms), 'grounded': sg, 'old_ids_retained': skill_old,
                  'sources_counted': len(srcinfo['sources']), 'pending': len(pendings),
                  'verifiable_quotes_with_locator': st, 'pending_items_wrongly_collected': 0,
                  'changes_recorded': len(changes)},
        'old_rows_total': len(rows), 'pending_total': len(pendings),
        'note': 'naive baseline = gloss and seed grep without access or definition checks; dedupe overwrites older IDs; no pending table; rubric recomputed on the same inputs; self-test only',
    }


def build_summary(case_id, mode, status, domain, subfield, target_count, terms, pendings, sources_out, evidence_out, changes, audit_issues, run_log, uncertainty, library_info=None):
    def esc(s):
        return str(s).replace('|', '/').replace('\n', ' ').strip()
    L = ['# 术语库结果摘要 · ' + str(case_id), '']
    L.append('- 领域：%s%s' % (domain, (' / ' + subfield) if subfield else ''))
    L.append('- 模式：%s；状态：%s；目标条数：%s；实际收录：%d；待补证：%d' % (mode, status, target_count if target_count is not None else '未指定', len(terms), len(pendings)))
    L.append('- 提示：definition 为原文定义句的抽取子句或旧表继承文本，未改写；collected 表示整理者收录，专家复核状态见 review_status。')
    L.append('')
    L.append('## 术语表（collected）')
    L.append('')
    L.append('| ID | 中文 | English | 子方向 | 定义依据 | 证据数 | 边界来源 | 复核 |')
    L.append('| --- | --- | --- | --- | --- | ---: | --- | --- |')
    for t in terms:
        L.append('| %s | %s | %s | %s | %s | %d | %s | %s |' % (esc(t['id']), esc(t['zh']), esc(t['en']), esc(t.get('subfield', '')), esc(t.get('definition_basis', '')), len(t.get('evidence_ids', [])), esc(t.get('boundary_source', '')), esc(t.get('review_status', ''))))
    L.append('')
    L.append('## 待补证表（pending）')
    L.append('')
    if pendings:
        L.append('| ID | 中文 | English | 原因 | 原 ID | 说明 |')
        L.append('| --- | --- | --- | --- | --- | --- |')
        for p in pendings:
            L.append('| %s | %s | %s | %s | %s | %s |' % (esc(p['id']), esc(p['zh']), esc(p['en']), esc(p['reason']), esc(p.get('original_id', '')), esc(p.get('reason_detail', ''))))
    else:
        L.append('（空）')
    L.append('')
    L.append('## 来源卡与阅读范围')
    L.append('')
    L.append('| 来源 | 题名 | 语言 | 类型 | 访问状态 | 路由 |')
    L.append('| --- | --- | --- | --- | --- | --- |')
    for s in sources_out:
        routes = ', '.join(r['id'] for r in s.get('routes', []))
        L.append('| %s | %s | %s | %s | %s | %s |' % (esc(s['id']), esc(s.get('title', '')), esc(s.get('language', '')), esc(s.get('kind', '')), esc(s.get('access', '')), esc(routes or '-')))
    L.append('')
    L.append('## 变更记录（changes）')
    L.append('')
    if changes:
        L.append('| 变更 | 请求 | 动作 | 对象 | 结果 | 原因 |')
        L.append('| --- | --- | --- | --- | --- | --- |')
        for c in changes:
            L.append('| %s | %s | %s | %s %s | %s | %s |' % (esc(c['id']), esc(c.get('request_id', '')), esc(c.get('action', '')), esc(c.get('target_type', '')), esc(c.get('target_id', '')), esc(c.get('result', '')), esc(c.get('reason', ''))))
    else:
        L.append('（无）')
    L.append('')
    if audit_issues:
        L.append('## 旧表审计问题')
        L.append('')
        for it in audit_issues:
            L.append('- %s `%s`：%s' % (it.get('row_id', ''), it.get('code', ''), it.get('detail', '')))
        L.append('')
    L.append('## 未完成与诊断')
    L.append('')
    if uncertainty.get('unfinished'):
        for x in uncertainty['unfinished']:
            L.append('- ' + str(x))
    else:
        L.append('- 无')
    L.append('')
    L.append('## 既有词库资源说明')
    L.append('')
    li = library_info or {}
    if li.get('present'):
        L.append('- 旧表版本：%s；来源：%s；使用方式：%s' % (esc(li.get('version') or '未声明'), esc(li.get('source') or '未声明'), esc(li.get('usage') or '未声明')))
        if li.get('description'):
            L.append('- 说明：%s' % esc(li.get('description')))
        L.append('- 原表行数：%d；原始摘要：%s；provenance 文件：%s（逐行记录 %d 条）' % (
            li.get('rows_total', 0), esc(li.get('rows_digest') or '-'), esc(li.get('provenance_file') or '未提供'),
            li.get('row_provenance_records', 0)))
        L.append('- 内容区分：保留旧表词条 %d；旧表转待补证 %d；合并旧表行 %s；新增词条 %d；请求新增 %d；新建待补证 %d' % (
            li.get('kept_existing_terms', 0), li.get('pending_from_existing', 0),
            esc(', '.join(li.get('merged_existing_ids') or []) or '无'), li.get('new_terms', 0),
            li.get('request_terms', 0), li.get('pending_new', 0)))
        L.append('- 处理方式：' + esc(li.get('usage_note', '')))
    else:
        L.append('- 本次未提供既有词库；全部词条与待补证均为新增。')
    L.append('')
    L.append('## 统计')
    L.append('')
    for k in ('terms', 'pending', 'sources', 'evidence', 'changes', 'audit_issues', 'gloss_pairs'):
        L.append('- %s：%s' % (k, run_log.get('counts', {}).get(k, 0)))
    L.append('')
    return '\n'.join(L)


def run_case(case_path, task_path=None):
    case_path = Path(case_path)
    base = case_path.parent
    diagnostics = []
    raw = U.read_json(case_path, 'case')
    if not isinstance(raw, dict):
        raise U.GlossaryError('case_json', 'case file must contain a JSON object')
    task_text = ''
    if task_path:
        tp = Path(task_path)
        if tp.is_file():
            task_text = tp.read_text(encoding='utf-8-sig')
        else:
            diagnostics.append('task: task file not found: ' + tp.name)
    brief, brief_name = _resolve_brief(raw, base, diagnostics)
    lib_raw, lib_name, evd_raw, evd_name = _resolve_existing(raw, base, diagnostics)
    prov_raw, prov_name = _resolve_provenance(raw, base, diagnostics)
    req_raw, req_name = _resolve_requests(raw, base, diagnostics)
    rows = O.normalize_existing(lib_raw)
    if lib_raw is not None and not rows:
        diagnostics.append('existing_library: no usable rows found')
    apply_row_provenance(rows, prov_raw)
    old_evs = O.normalize_existing_evidence(evd_raw)
    srcinfo = S.normalize_sources(raw, base, diagnostics)
    mode, mode_source = _mode(raw, rows, req_raw)
    case_id = str(U.first(raw, ['case_id', 'caseId', 'case-id', 'caseID', 'case_key', 'caseKey', 'case_name']) or base.name or 'case')
    subfield = str(U.first(brief, ['subfield', 'sub_direction', 'direction', 'focus']) or '').strip()
    domain = str(U.first(brief, ['domain']) or '未声明领域').strip()
    target_count = brief.get('target_count')
    requests = [O.normalize_request(x, i, srcinfo) for i, x in enumerate(req_raw)]
    glosses = T.extract_glosses(srcinfo)
    maps = A.build_maps(glosses, srcinfo)
    seeds = T.collect_seeds(brief, rows, requests, srcinfo)
    clusters = T.build_clusters(glosses)
    conflicts = T.attach_seeds(clusters, seeds, diagnostics)
    units = T.readable_units(srcinfo)
    for c in clusters:
        c['_units'] = units
        c['evidence'] = T.gather_evidence(c)
        blocked = []
        for ref in c.get('refs', []):
            pid, src = S.canonical_source(ref, srcinfo)
            if src and src['access'] in A.BLOCKED_ACCESS:
                b = {'id': src['id'], 'access': src['access']}
                if b not in blocked:
                    blocked.append(b)
        c['blocked'] = T.blocked_from_titles([c.get('zh', ''), c.get('en', '')], srcinfo, blocked)
    concepts = list(clusters)
    for sd, info in conflicts:
        types = sd.get('origin_types') or []
        if types and all(t == 'existing' for t in types):
            diagnostics.append('existing row seed %s / %s conflicts with source glosses; resolved by row audit' % (sd.get('zh', ''), sd.get('en', '')))
            continue
        c = T.seed_concept(sd, units)
        c['conflict'] = info
        c['blocked'] = T.blocked_from_titles([sd.get('zh', ''), sd.get('en', '')], srcinfo)
        concepts.append(c)
    old_ev_records, old_order = build_old_ev_records(old_evs, srcinfo)
    audit = A.audit_and_decide(concepts, rows, old_ev_records, srcinfo, maps, subfield)
    term_drafts = list(audit['terms'])
    pending_drafts = list(audit['pendings'])
    change_drafts = list(audit['changes'])
    audit_issues = list(audit['issues'])
    for c in concepts:
        if c.get('old_rows'):
            continue
        combined = A.concept_evidence(c, [], list(c.get('evidence', [])))
        decision = T.decide(c, combined)
        if decision['outcome'] == 'collected':
            term_drafts.append(A.make_term(c, c.get('zh', ''), c.get('en', ''), None, decision, combined, [], subfield, 'new'))
        else:
            pending_drafts.append(A.make_pending(c, c.get('zh', ''), c.get('en', ''), None, decision, combined, [], subfield, list(c.get('blocked', []))))
    old_term_ids = [r['id'] for r in rows]
    old_ev_ids = [e['id'] for e in old_evs]
    term_ids = Ids(old_term_ids, 'TERM-', 4)
    pending_ids = Ids([], 'PEND-', 3)
    ev_ids = Ids(old_ev_ids, 'EV-', 3)
    pool = EvPool(old_ev_records, old_order, srcinfo)
    pool.ids = ev_ids
    for d in term_drafts + pending_drafts:
        pool.resolve(d.get('evidence_refs', []))
    terms = []
    existing_drafts = sorted([d for d in term_drafts if d.get('original_id')], key=lambda d: _id_sort_key(d.get('original_id', '')))
    new_drafts = sorted([d for d in term_drafts if not d.get('original_id')], key=lambda d: (U.norm_zh(d.get('zh', '')), U.norm_en(d.get('en', ''))))
    for d in existing_drafts:
        tid = d['original_id']
        term_ids.used.add(tid)
        terms.append(_serialize_term(d, tid, pool))
    for d in new_drafts:
        terms.append(_serialize_term(d, term_ids.take(), pool))
    pendings = []
    for d in sorted(pending_drafts, key=lambda x: (U.norm_zh(x.get('zh', '')), U.norm_en(x.get('en', '')), x.get('reason', ''))):
        pendings.append(_serialize_pending(d, pending_ids.take(), pool))
    _process_requests(requests, terms, pendings, srcinfo, pool, maps, term_ids, pending_ids, change_drafts, diagnostics)
    changes = []
    for i, ch in enumerate(change_drafts):
        ref_ids = pool.resolve(ch.get('evidence_refs', [])) if ch.get('evidence_refs') else []
        evs = []
        for x in ref_ids + list(ch.get('evidence_ids', [])):
            if x and x not in evs:
                evs.append(x)
        changes.append({'id': 'CH-%03d' % (i + 1), 'request_id': ch.get('request_id', ''), 'action': ch.get('action', ''),
                        'target_type': ch.get('target_type', ''), 'target_id': ch.get('target_id', ''),
                        'merged_ids': list(ch.get('merged_ids', [])), 'before': ch.get('before', {}), 'after': ch.get('after', {}),
                        'reason': ch.get('reason', ''), 'result': ch.get('result', ''), 'issue_code': ch.get('issue_code', ''),
                        'evidence_ids': evs})
    evidence_out = pool.output(terms, pendings)
    sources_out = []
    for s in srcinfo['sources']:
        sources_out.append({'id': s['id'], 'work_key': s['work_key'], 'title': s['title'], 'authors': s['authors'],
                            'year': s['year'], 'language': s['language'], 'kind': s['kind'], 'academic': s['academic'],
                            'doi': s['doi'], 'url': s['url'], 'provenance': s['provenance'], 'access': s['access'],
                            'access_inferred': s['access_inferred'], 'section_locators': [loc for loc, _ in s['sections']],
                            'readable_text_chars': len(s['text_all']), 'routes': s['routes'], 'raw_ids': s['raw_ids']})
    status = 'ok' if units else 'partial'
    unfinished = []
    if not units:
        unfinished.append('no readable source material; no term or quote could be verified')
    if target_count is not None and len(terms) < target_count:
        unfinished.append('target_count %d not reached: %d collected terms; pending items need evidence' % (target_count, len(terms)))
    unfinished.extend(diagnostics)
    human_review = []
    for t in terms:
        if t.get('boundary_unspecified'):
            human_review.append({'target': t['id'], 'field': 'boundary', 'note': 'no explicit usage boundary in read materials'})
        if t.get('definition_inherited'):
            human_review.append({'target': t['id'], 'field': 'definition', 'note': 'definition inherited from old table, not extracted from source'})
        if t.get('audit_issues'):
            human_review.append({'target': t['id'], 'field': 'audit_issues', 'note': 'see audit_issues'})
    suspended_requests = [c['request_id'] for c in changes if c.get('request_id') and c.get('result') in ('unresolved', 'still_pending')]
    uncertainty = {'unfinished': unfinished, 'human_review': human_review, 'diagnostics': diagnostics,
                   'notes': ['collected means curated by the skill; expert review status is recorded separately in review_status',
                             'definitions are clauses extracted from quoted source sentences or inherited from the old table; they are not paraphrased',
                             'offline run: only provided materials were read; no network search was performed'],
                   'suspended_requests': suspended_requests,
                   'scope': {'domain': domain, 'subfield': subfield, 'concepts_declared': len(U.as_list(brief.get('concepts')))},
                   'target_count': target_count}
    baseline = compute_baseline(srcinfo, rows, requests, glosses, maps, terms, pendings, evidence_out, changes)
    library_info = build_library_info(rows, lib_raw, prov_raw, lib_name, prov_name, terms, pendings, changes)
    run_log = {'skill': U.SKILL_NAME, 'version': U.SKILL_VERSION, 'case_id': case_id, 'mode': mode, 'mode_source': mode_source,
               'deterministic': True, 'offline': True, 'third_party': False, 'python': '3.10+',
               'inputs': {'case_file': case_path.name, 'task_file': bool(task_text), 'brief': brief_name or '',
                          'existing_library': lib_name or '', 'provenance': prov_name or '',
                          'existing_evidence': evd_name or '', 'change_requests': req_name or '',
                          'sources_raw': srcinfo['raw_count'], 'sources_merged': len(srcinfo['sources'])},
               'steps': [{'step': 1, 'action': 'read_inputs', 'detail': 'normalized brief, sources, existing library, existing evidence, change requests'},
                         {'step': 2, 'action': 'extract_glosses', 'detail': '%d bilingual gloss pairs extracted from readable sources' % len(glosses)},
                         {'step': 3, 'action': 'cluster_terms', 'detail': '%d concepts clustered; %d seed conflicts' % (len(clusters), len(conflicts))},
                         {'step': 4, 'action': 'audit_existing', 'detail': '%d old rows audited; %d audit issues' % (len(rows), len(audit_issues))},
                         {'step': 5, 'action': 'decide_inclusion', 'detail': '%d terms collected; %d pending' % (len(terms), len(pendings))},
                         {'step': 6, 'action': 'maintain_requests', 'detail': '%d change requests processed' % len(requests)},
                         {'step': 7, 'action': 'verify_and_write', 'detail': 'verification report and artifacts written'}],
               'counts': {'terms': len(terms), 'pending': len(pendings), 'sources': len(sources_out), 'evidence': len(evidence_out),
                          'changes': len(changes), 'audit_issues': len(audit_issues), 'gloss_pairs': len(glosses),
                          'target_count': target_count, 'target_met': (target_count is None or len(terms) >= target_count)},
               'tools_used': ['scripts/tg_cli.py build', 'tg_util', 'tg_sources', 'tg_terms', 'tg_ops', 'tg_audit', 'tg_engine', 'tg_verify'],
               'unfinished': unfinished}
    summary_text = build_summary(case_id, mode, status, domain, subfield, target_count, terms, pendings, sources_out,
                                 evidence_out, changes, audit_issues, run_log, uncertainty, library_info=library_info)
    ours = {'skill': {'name': U.SKILL_NAME, 'version': U.SKILL_VERSION, 'language': 'zh-en'}, 'case_id': case_id,
            'mode': mode, 'status': status, 'domain': domain,
            'scope': {'domain': domain, 'subfield': subfield, 'target_count': target_count, 'concepts': U.as_list(brief.get('concepts'))},
            'terms': terms, 'pending': pendings, 'sources': sources_out, 'evidence': evidence_out, 'changes': changes,
            'audit_issues': audit_issues, 'library_info': library_info, 'run_log': run_log,
            'summary_md': summary_text, 'baseline': baseline, 'uncertainty': uncertainty}
    result = dict(raw)
    preserved = {}
    for k, v in ours.items():
        if k == 'case_id' or k not in result:
            result[k] = v
        elif result[k] != v:
            preserved[k] = result[k]
            result[k] = v
    if preserved:
        result['contract_preserved'] = preserved
    return {'result': result, 'terms': terms, 'pending': pendings, 'sources': sources_out, 'evidence': evidence_out,
            'changes': changes, 'run_log': run_log, 'summary_md': summary_text, 'baseline': baseline, 'uncertainty': uncertainty}


def inspect_case(case_path):
    case_path = Path(case_path)
    base = case_path.parent
    diag = []
    raw = U.read_json(case_path, 'case')
    if not isinstance(raw, dict):
        raise U.GlossaryError('case_json', 'case file must contain a JSON object')
    brief, brief_name = _resolve_brief(raw, base, diag)
    lib_raw, lib_name, evd_raw, evd_name = _resolve_existing(raw, base, diag)
    prov_raw, prov_name = _resolve_provenance(raw, base, diag)
    req_raw, req_name = _resolve_requests(raw, base, diag)
    rows = O.normalize_existing(lib_raw)
    apply_row_provenance(rows, prov_raw)
    old_evs = O.normalize_existing_evidence(evd_raw)
    srcinfo = S.normalize_sources(raw, base, diag)
    mode, mode_source = _mode(raw, rows, req_raw)
    lib_info = build_library_info(rows, lib_raw, prov_raw, lib_name, prov_name, [], [], [])
    return {'case_id': str(U.first(raw, ['case_id', 'caseId', 'case-id', 'caseID', 'case_key', 'caseKey', 'case_name']) or base.name or 'case'),
            'mode': mode, 'mode_source': mode_source, 'domain': brief.get('domain'),
            'fields_present': sorted(raw.keys()), 'brief_file': brief_name or '',
            'existing_library_rows': len(rows), 'existing_library_file': lib_name or '',
            'provenance_file': prov_name or '',
            'existing_evidence_records': len(old_evs), 'existing_evidence_file': evd_name or '',
            'change_requests': len(req_raw), 'change_requests_file': req_name or '',
            'sources_raw': srcinfo['raw_count'], 'sources_unique': len(srcinfo['sources']),
            'source_ids': [s['id'] for s in srcinfo['sources']],
            'library_info': lib_info, 'diagnostics': diag}
