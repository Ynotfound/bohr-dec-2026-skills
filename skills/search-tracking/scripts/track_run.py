'''Round engine: subscription config, windows, snapshot diff, reminders and state.'''
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from track_io import (
    alnum_len, as_list, first_str, fold_text, markup_records, parse_temporal, parse_tz, read_json, require,
    serialize, sha, short_hash, strip_markup, title_key,
)
from track_core import (
    DEFAULT_SOURCE_RANK, KIND_PRIORITY, LABEL_RANK, STATUS_RANK, SUPPRESS_ONLY, cluster_records, day_of,
    merge_work_entry, normalize_record, record_keys, version_entry, version_fp, work_year,
)

SKILL_VERSION = '1.2.0'
RECORD_HINT_KEYS = ('records', 'papers', 'items', 'entries', 'results', 'works', 'documents', 'candidates',
                    'articles', 'publications', 'corpus', 'hits', 'data', 'imported_records', 'new_records',
                    'added_records', 'snapshot_records', 'source_records', 'fetched_records')
STOPWORDS = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'into', 'using', 'based', 'study', 'studies',
             'review', 'new', 'novel', 'their', 'have', 'has', 'was', 'were', 'are', 'been', 'not', 'but', 'its',
             'via', 'among', 'between', 'during', 'over', 'under', 'about', 'than', 'then', 'also', 'such', 'more',
             'most', 'some', 'any', 'all', 'can', 'may', 'will', 'would', 'could', 'should', 'of', 'in', 'on', 'to',
             'a', 'an', 'by', 'as', 'at', 'or', 'is', 'be', 'it', 'we', 'our', 'which', 'what', 'how', 'when'}


def utc_dt(text):
    return datetime.strptime(text, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


def utc_str(dt):
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


QUERY_SYNTAX_WORDS = {'title', 'abstract', 'tiab', 'mesh', 'keyword', 'keywords', 'author', 'authors',
                      'journal', 'publication', 'date', 'year', 'pt', 'ft', 'tw', 'all', 'subject', 'topic',
                      'search', 'query', 'retrieval', 'database', 'crossref', 'europepmc', 'arxiv', 'pubmed',
                      'pmc', 'and', 'or', 'not'}
_QUERY_PREFIX_RE = re.compile(r'\b(?:title|abstract|tiab|mesh|keywords?|authors?|journal|publication|pt|tw|ft|all|subject|topic|date|year|search)\s*:\s*')


def compile_terms(values):
    out = []
    for item in as_list(values):
        text = fold_text(first_str(item))
        text = re.sub(r'\[[^\]]{0,60}\]', ' ', text)
        text = _QUERY_PREFIX_RE.sub(' ', text)
        for word in re.findall(r'[a-z0-9][a-z0-9\-]{2,}', text):
            if word.isdigit() or word in STOPWORDS or word in QUERY_SYNTAX_WORDS or word in out:
                continue
            out.append(word)
    return out[:60]


def _truthy(value, default):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


def _int(value, default, low=1, high=10000):
    try:
        n = int(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, n))


def normalize_config(raw, windows_raw=None):
    raw = raw if isinstance(raw, dict) else {}
    tz_spec = raw.get('timezone') or raw.get('tz') or raw.get('time_zone') or 'UTC'
    tz, tz_label, tz_fallback = parse_tz(tz_spec)
    sched = raw.get('schedule') if isinstance(raw.get('schedule'), dict) else {}
    start = sched.get('start') or raw.get('anchor') or raw.get('window_start') or raw.get('start') or raw.get('since')
    end = sched.get('end') or raw.get('window_end') or raw.get('end')
    step_hours = sched.get('step_hours') or raw.get('step_hours') or raw.get('window_hours')
    if step_hours is None:
        days = sched.get('step_days') or raw.get('step_days') or raw.get('window_days')
        hours = sched.get('step_minutes') or raw.get('window_minutes')
        if days is not None:
            step_hours = float(days) * 24
        elif hours is not None:
            step_hours = float(hours) / 60.0
    raw_queries = raw.get('queries') or raw.get('search_queries') or raw.get('query_log')
    query_texts = []
    for item in as_list(raw_queries):
        if isinstance(item, dict):
            q = first_str(item.get('query') or item.get('text') or item.get('string') or item.get('q')
                          or item.get('expression') or item.get('search') or '')
        else:
            q = first_str(item)
        if q.strip():
            query_texts.append(q.strip())
    include = raw.get('include_terms') or raw.get('keywords') or raw.get('terms')
    topic = first_str(raw.get('topic') or raw.get('query') or raw.get('title') or '')
    if not topic and query_texts:
        topic = query_texts[0]
    if not include:
        pieces = ([topic] if topic else []) + query_texts
        include = ' '.join(pieces) if pieces else None
    sources = []
    for s in as_list(raw.get('sources') or raw.get('source_list')):
        if isinstance(s, dict):
            s = s.get('name') or s.get('id') or ''
        name = fold_text(first_str(s)).strip()
        if name and name not in ('all', '*'):
            sources.append(name)
    notify = raw.get('notify') if isinstance(raw.get('notify'), dict) else raw.get('policy') if isinstance(raw.get('policy'), dict) else {}
    paused_raw = raw.get('paused')
    if paused_raw is None and raw.get('enabled') is not None:
        paused_raw = not _truthy(raw.get('enabled'), True)
    if paused_raw is None and raw.get('active') is not None:
        paused_raw = not _truthy(raw.get('active'), True)
    if paused_raw is None and str(raw.get('status') or '').strip().lower() == 'paused':
        paused_raw = True
    cfg = {
        'topic': topic,
        'include_terms': compile_terms(include),
        'exclude_terms': compile_terms(raw.get('exclude_terms') or raw.get('exclude')),
        'require_topic_match': _truthy(raw.get('require_topic_match') or notify.get('require_topic_match'), False),
        'sources': sources,
        'strict_sources': _truthy(raw.get('strict_sources'), False),
        'paused': _truthy(paused_raw, False),
        'timezone': tz_label,
        'timezone_spec': first_str(tz_spec),
        'timezone_fallback': tz_fallback,
        'schedule': {'start': start, 'end': end, 'step_hours': float(step_hours) if step_hours is not None else None},
        'windows_raw': windows_raw if windows_raw is not None else raw.get('windows'),
        'max_items': _int(raw.get('max_items') or notify.get('max_items'), 20),
        'notify_retraction': _truthy(raw.get('notify_retraction') if raw.get('notify_retraction') is not None else notify.get('retraction'), True),
        'notify_corrections': _truthy(raw.get('notify_corrections') if raw.get('notify_corrections') is not None else notify.get('corrections'), True),
        'notify_version_updates': _truthy(raw.get('notify_version_updates') if raw.get('notify_version_updates') is not None else notify.get('version_updates'), True),
        'notify_preprints': _truthy(raw.get('notify_preprints') if raw.get('notify_preprints') is not None else notify.get('preprints'), False),
        'notify_metadata': _truthy(raw.get('notify_metadata') if raw.get('notify_metadata') is not None else notify.get('metadata'), False),
        'backfill_window_hours': raw.get('backfill_window_hours'),
        'source_rank': DEFAULT_SOURCE_RANK,
    }
    return cfg, tz


_OK_STATUSES = ('ok', 'success', 'succeeded', 'completed', 'healthy', '200', 'available', 'done', '')


def _status_entry(val):
    if isinstance(val, str):
        txt = fold_text(val).strip()
        if not txt or (' ' not in txt and len(txt) <= 40):
            return ('ok' if txt in _OK_STATUSES else txt), ''
        return 'ok', ''
    if isinstance(val, list):
        return 'ok', ''
    if isinstance(val, dict):
        st_raw = val.get('status') if val.get('status') is not None else (
            val.get('state') if val.get('state') is not None else val.get('result'))
        detail = first_str(val.get('message') or val.get('error') or val.get('detail') or '')
        if isinstance(st_raw, str) and st_raw.strip():
            st = fold_text(st_raw).strip()
            return ('ok' if st in _OK_STATUSES else st), detail[:160]
        if val.get('error') not in (None, '', False):
            return 'error', detail[:160]
        return 'ok', detail[:160]
    return 'ok', ''


def parse_source_status(round_dict):
    '''Return {source: {'status': label, 'detail': ...}}; payload containers are treated as ok sources.'''
    out = {}
    if not isinstance(round_dict, dict):
        return out
    for key in ('source_status', 'source_statuses', 'source_health', 'sources_status', 'sources'):
        block = round_dict.get(key)
        if isinstance(block, dict):
            if any(str(k).lower() in ('title', 'doi') for k in block) and not any(
                    k in block for k in ('status', 'state', 'error', 'result')):
                continue
            for src, val in block.items():
                name = fold_text(first_str(src)).strip()
                if not name:
                    continue
                st, detail = _status_entry(val)
                out[name] = {'status': st, 'detail': detail}
        elif isinstance(block, list):
            for entry in block:
                if isinstance(entry, dict):
                    if not any(k in entry for k in ('status', 'state', 'result', 'error')) and (
                            'title' in entry or 'DOI' in entry or 'doi' in entry or 'message' in entry):
                        continue
                    name = fold_text(first_str(entry.get('source') or entry.get('name') or '')).strip()
                    if name:
                        st, detail = _status_entry(entry)
                        out[name] = {'status': st, 'detail': detail}
                # Plain string entries list source names/payload hints, not failures;
                # explicit failures come from failed_sources/errors or status objects.
    for key in ('failed_sources', 'errors', 'source_errors'):
        for entry in as_list(round_dict.get(key)):
            if isinstance(entry, str):
                name, detail = fold_text(entry).strip(), ''
            elif isinstance(entry, dict):
                name = fold_text(first_str(entry.get('source') or entry.get('name') or '')).strip()
                detail = first_str(entry.get('message') or entry.get('detail') or '')[:160]
            else:
                continue
            if name:
                out[name] = {'status': 'error', 'detail': detail}
    return out


def _round_records(r):
    for k in RECORD_HINT_KEYS:
        if k in r and r[k] not in (None, '', [], {}):
            return r[k]
    return None


_ROUND_IMPORT_KEYS = ('imported_at', 'import_time', 'fetched_at', 'retrieved_at', 'captured_at',
                      'snapshot_at', 'import_timestamp', 'as_of', 'run_at', 'generated_at')


def round_import_time(r):
    if not isinstance(r, dict):
        return None
    for k in _ROUND_IMPORT_KEYS:
        v = r.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return v
    for holder in ('import_state', 'state_meta', 'meta', 'import_meta', 'query'):
        sub = r.get(holder)
        if isinstance(sub, dict):
            for k in _ROUND_IMPORT_KEYS:
                v = sub.get(k)
                if isinstance(v, (str, int)) and str(v).strip():
                    return v
    win = r.get('window')
    if isinstance(win, dict):
        for k in _ROUND_IMPORT_KEYS:
            v = win.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return v
    return None


def resolve_case_refs(case, base_dir):
    '''Replace string values that reference readable JSON/JSONL files beside the case with their content.'''
    base = Path(base_dir)
    try:
        base_res = base.resolve()
    except OSError:
        return case

    def load_ref(text):
        t = text.strip()
        if not t or len(t) > 300 or '\n' in t:
            return None
        low = t.lower()
        if not low.endswith(('.json', '.jsonl', '.xml', '.html', '.htm')):
            return None
        try:
            p = (base / t).resolve()
            if not p.is_relative_to(base_res) or p.is_symlink() or not p.is_file():
                return None
            raw = p.read_bytes()
        except Exception:
            return None
        if len(raw) > 32 * 1024 * 1024:
            return None
        suffix = p.suffix.lower()
        if suffix in ('.xml', '.html', '.htm'):
            try:
                markup_text = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                return None
            recs = markup_records(markup_text, suffix)
            return recs if recs else None
        try:
            text_data = raw.decode('utf-8-sig')
            if suffix == '.jsonl':
                return [json.loads(line) for line in text_data.splitlines() if line.strip()]
            return json.loads(text_data)
        except Exception:
            return None

    def walk(obj, d):
        if isinstance(obj, dict):
            return {k: walk(v, d + 1) for k, v in obj.items()}
        if isinstance(obj, list):
            return [walk(v, d + 1) for v in obj]
        if isinstance(obj, str) and d <= 8:
            got = load_ref(obj)
            return got if got is not None else obj
        return obj

    try:
        return walk(case, 0) if isinstance(case, dict) else case
    except Exception:
        return case


_SKIP_POOL_KEYS = {'snapshot', 'previous_snapshot', 'previous_state', 'last_snapshot', 'state', 'prior_state',
                   'last_state', 'initial_state', 'subscription', 'config', 'tracking', 'subscription_config',
                   'plan', 'output_contract', 'output_fields', 'required_fields', 'reference_graph', 'queries',
                   'search_queries', 'query_log', 'workflows', 'materials', 'quality', 'task', 'notes', 'note',
                   'title', 'case_id', 'id', 'reference', 'references'}


def pool_records(case):
    if not isinstance(case, dict):
        return []
    for k in RECORD_HINT_KEYS:
        if k in case and case[k] not in (None, ''):
            pairs = extract_records_safe(case[k])
            if pairs:
                return pairs
    filtered = {k: v for k, v in case.items() if k not in _SKIP_POOL_KEYS and isinstance(v, (list, dict))}
    pairs = extract_records_safe(filtered)
    if pairs:
        return pairs
    for k, v in case.items():
        if k in _SKIP_POOL_KEYS:
            continue
        if isinstance(v, (list, dict)) and re.search(r'records?|papers?|items?|entries|results?|works?|documents?|candidates?|corpus', str(k), re.I):
            pairs = extract_records_safe(v)
            if pairs:
                return pairs
    return []


def extract_records_safe(value):
    from track_core import extract_records
    return extract_records(value)


def _window_spec_from(d, idx, default_id=None):
    w = None
    for key in ('window', 'time_window', 'timeWindow', 'period', 'range', 'interval', 'time_range',
                'date_range', 'coverage', 'bounds', 'window_spec'):
        if isinstance(d.get(key), dict):
            w = d[key]
            break
    if w is None:
        w = d
    start = (w.get('start') or w.get('start_utc') or w.get('from') or w.get('since') or w.get('from_date')
             or w.get('start_date') or w.get('start_time') or w.get('begin') or w.get('lower')
             or d.get('window_start') or d.get('start_utc') or d.get('from_date') or d.get('start_date'))
    end = (w.get('end') or w.get('end_utc') or w.get('to') or w.get('until') or w.get('to_date')
           or w.get('end_date') or w.get('end_time') or w.get('finish') or w.get('upper')
           or d.get('window_end') or d.get('end_utc') or d.get('to_date') or d.get('end_date'))
    wid = (w.get('window_id') or w.get('id') or w.get('name') or w.get('label') or d.get('window_id')
           or d.get('window_name') or default_id)
    if start is None and end is None:
        return None
    spec = {'start': start, 'end': end, 'window_id': wid}
    hours = w.get('hours') or w.get('step_hours') or d.get('window_hours')
    if end is None and hours is not None:
        spec['hours'] = hours
    return spec


def normalize_window(spec, tz, idx=0, default_start=None):
    spec = spec if isinstance(spec, dict) else {}
    wid = first_str(spec.get('window_id') or 'W%d' % (idx + 1))
    start_raw = spec.get('start') or default_start
    p = parse_temporal(start_raw, tz)
    require(p['ok'], 'invalid window start for %s: %r' % (wid, str(start_raw)[:60]))
    start_dt = utc_dt(p['utc'])
    if spec.get('end') not in (None, ''):
        pe = parse_temporal(spec['end'], tz)
        require(pe['ok'], 'invalid window end for %s: %r' % (wid, str(spec['end'])[:60]))
        end_dt = utc_dt(pe['utc'])
    else:
        hours = spec.get('hours') or spec.get('step_hours') or 168
        try:
            end_dt = start_dt + timedelta(hours=float(hours))
        except (TypeError, ValueError):
            raise ValueError('invalid window length for %s: %r' % (wid, str(hours)[:40]))
    require(end_dt > start_dt, 'window %s end must be after start' % wid)
    return {'window_id': wid, 'start': utc_str(start_dt), 'end': utc_str(end_dt),
            'local_start': start_dt.astimezone(tz).strftime('%Y-%m-%d %H:%M %z'),
            'local_end': end_dt.astimezone(tz).strftime('%Y-%m-%d %H:%M %z'),
            'declared': bool(spec.get('start'))}


def validate_windows(windows):
    notes = []
    for prev, cur in zip(windows, windows[1:]):
        if cur['start'] == prev['end']:
            continue
        if cur['start'] > prev['end']:
            notes.append({'code': 'window_gap', 'between': [prev['window_id'], cur['window_id']], 'interval': [prev['end'], cur['start']]})
        else:
            notes.append({'code': 'window_overlap', 'between': [prev['window_id'], cur['window_id']], 'interval': [cur['start'], prev['end']]})
    return notes


def extract_case(case, overlay=None):
    require(isinstance(case, dict), 'case.json must be a JSON object')
    if isinstance(case.get('case'), dict):
        inner = dict(case['case'])
        inner.update({k: v for k, v in case.items() if k != 'case'})
        case = inner
    case_id = first_str(case.get('case_id') or case.get('caseId') or case.get('id') or 'case-unknown')
    raw_cfg = None
    for k in ('subscription', 'config', 'tracking', 'subscription_config', 'plan'):
        if isinstance(case.get(k), dict):
            raw_cfg = dict(case[k])
            break
    raw_cfg = raw_cfg or {}
    if isinstance(overlay, dict):
        raw_cfg.update(overlay)
    cfg, tz = normalize_config(raw_cfg, windows_raw=case.get('windows') if 'windows' in case and not raw_cfg.get('windows') else None)
    snapshot_raw = None
    for k in ('snapshot', 'previous_snapshot', 'last_snapshot', 'state', 'previous_state', 'prior_state',
              'last_state', 'initial_state', 'baseline_snapshot', 'known_works'):
        if case.get(k) not in (None, '', [], {}):
            snapshot_raw = case[k]
            break
    return case_id, cfg, tz, snapshot_raw, case


def empty_snapshot():
    return {'works': {}, 'key_index': {}, 'watermarks': {'default': '', 'sources': {}},
            'delivered': {}, 'deferred': [], 'pending_sources': {}, 'needs_review': [], 'revision': 0}


def normalize_snapshot(raw, cfg, tz):
    empty = empty_snapshot()
    if raw in (None, '', {}, []):
        return empty, 'empty'
    if isinstance(raw, dict) and isinstance(raw.get('works'), dict):
        snap = dict(empty)
        snap['works'] = raw.get('works', {})
        snap['key_index'] = raw.get('key_index') or {k: w for w, e in snap['works'].items() for k in e.get('keys', [])}
        snap['watermarks'] = raw.get('watermarks') or {'default': raw.get('last_window_end', ''), 'sources': {}}
        snap['delivered'] = raw.get('delivered') or {}
        snap['deferred'] = raw.get('deferred') or []
        snap['pending_sources'] = raw.get('pending_sources') or {}
        snap['needs_review'] = raw.get('needs_review') or []
        snap['revision'] = raw.get('revision', 0)
        return snap, 'state'
    if isinstance(raw, dict):
        works = {}
        for k, v in raw.items():
            if isinstance(v, dict) and 'versions' in v and 'work_id' in v:
                works[v['work_id']] = v
        if works:
            snap = dict(empty)
            snap['works'] = works
            snap['key_index'] = {k: w for w, e in works.items() for k in e.get('keys', [])}
            return snap, 'works-map'
    if isinstance(raw, list):
        from track_core import extract_records
        pairs = extract_records(raw) or [('', r) for r in raw if isinstance(r, dict)]
        recs = [normalize_record(p, 'S%04d' % (i + 1), h, tz, cfg) for i, (h, p) in enumerate(pairs)]
        snap = dict(empty)
        for cl in cluster_records(recs, snap):
            keys = sorted({k for r in cl['recs'] for k in r['keys']})
            seed = keys[0] if keys else (cl['recs'][0]['title_key'] or cl['recs'][0]['ref'])
            wid = 'W-' + short_hash(seed, 10)
            entry, _fps, _kinds, _has = merge_work_entry(wid, None, cl['recs'], 'S0', cfg)
            entry['notified'] = True
            entry['first_seen_window'] = 'S0'
            snap['works'][wid] = entry
        snap['key_index'] = {k: w for w, e in snap['works'].items() for k in e.get('keys', [])}
        snap['watermarks'] = {'default': '', 'sources': {}}
        return snap, 'record-list'
    return empty, 'empty'


def score_relevance(title, kw, abstract, include_terms, exclude_terms):
    if not include_terms and not exclude_terms:
        return {'score': None, 'matched': [], 'excluded': [], 'basis': 'unscored'}
    t = fold_text(title or '')
    k = fold_text(kw or '')
    a = fold_text(abstract or '')[:6000]
    score = 0
    matched = []
    for term in include_terms:
        rx = re.compile(r'(?<![a-z0-9])' + re.escape(term))
        if rx.search(t):
            score += 3
            matched.append(term)
        elif rx.search(k):
            score += 2
            matched.append(term)
        elif rx.search(a):
            score += 1
            matched.append(term)
    excluded = []
    for term in exclude_terms:
        rx = re.compile(r'(?<![a-z0-9])' + re.escape(term))
        if rx.search(t) or rx.search(k):
            excluded.append(term)
    return {'score': score, 'matched': matched, 'excluded': excluded, 'basis': 'title+keywords+abstract'}


def reminder_decision(kinds, relevance, version_label, cfg):
    kind_set = set(kinds)
    if not kind_set:
        return {'notify': False, 'reason': 'duplicate'}
    if cfg.get('paused'):
        return {'notify': False, 'reason': 'subscription_paused'}
    if kind_set == {'notice_external'}:
        return {'notify': False, 'reason': 'notice_target_missing'}
    if kind_set == {'metadata_update'} and cfg['notify_metadata']:
        return {'notify': True, 'reason': 'priority:metadata_update', 'primary': 'metadata_update'}
    if kind_set <= SUPPRESS_ONLY:
        if 'metadata_update' in kind_set:
            reason = 'metadata_only'
        elif 'preprint_linked' in kind_set:
            reason = 'preprint_of_known_published'
        else:
            reason = 'already_retracted'
        return {'notify': False, 'reason': reason}
    if relevance.get('excluded'):
        return {'notify': False, 'reason': 'excluded_term'}
    if cfg['require_topic_match'] and cfg['include_terms'] and relevance.get('score') is not None and relevance['score'] <= 0:
        return {'notify': False, 'reason': 'low_relevance'}
    primary = max(kind_set, key=lambda k: (KIND_PRIORITY.get(k, 0), k))
    if primary == 'new_work' and version_label == 'preprint' and not cfg['notify_preprints']:
        return {'notify': False, 'reason': 'preprint_notify_disabled'}
    if primary == 'retraction' and not cfg['notify_retraction']:
        return {'notify': False, 'reason': 'retraction_notify_disabled'}
    if primary in ('correction', 'concern') and not cfg['notify_corrections']:
        return {'notify': False, 'reason': 'correction_notify_disabled'}
    if primary in ('published_version', 'revision') and not cfg['notify_version_updates']:
        return {'notify': False, 'reason': 'version_notify_disabled'}
    return {'notify': True, 'reason': 'priority:' + primary, 'primary': primary}


ROUND_CONTAINER_KEYS = ('rounds', 'imports', 'import_states', 'incremental_import_states', 'incremental_imports',
                        'iterations', 'iteration_states', 'import_snapshots', 'states', 'cycles')
ROUND_WRAPPER_KEYS = ('import_state', 'iteration_state', 'round_state', 'state_data', 'snapshot_state',
                      'run', 'query_run', 'import_run', 'fetch_result', 'round_data', 'iteration')
_SKIP_ROUND_KEYS = {'window', 'time_window', 'timeWindow', 'period', 'range', 'interval', 'time_range',
                    'date_range', 'window_id', 'round_id', 'round', 'id', 'name', 'label', 'state_id',
                    'iteration_id', 'snapshot_id', 'source_status', 'source_statuses', 'source_health',
                    'sources_status', 'failed_sources', 'errors', 'source_errors', 'notes', 'note',
                    'queried_at', 'fetched_at', 'snapshot', 'previous_snapshot', 'previous_state',
                    'prior_state', 'queries', 'query', 'search_query', 'query_log', 'request', 'requests',
                    'url', 'endpoint', 'meta', 'metadata', 'state_meta', 'import_meta'}
_PAYLOAD_CONTAINERS = ('sources', 'source_responses', 'responses', 'payloads', 'source_payloads',
                       'source_data', 'raw_responses', 'fetched', 'source_snapshots', 'snapshot_data',
                       'response', 'source_records', 'batch')
_SNAPSHOT_TOP_KEYS = {'snapshot', 'previoussnapshot', 'lastsnapshot', 'state', 'previousstate', 'priorstate',
                      'laststate', 'initialsnapshot', 'baselinesnapshot', 'knownworks'}


def _unwrap_round(r):
    if not isinstance(r, dict):
        return {}
    out = dict(r)
    for key in ROUND_WRAPPER_KEYS:
        inner = out.get(key)
        if isinstance(inner, dict):
            merged = dict(inner)
            for k, v in out.items():
                if k == key:
                    continue
                if v not in (None, '', [], {}) or k not in merged:
                    merged[k] = v
            out = merged
            break
    return out


def _round_snapshot(r):
    for k in ('snapshot', 'previous_snapshot', 'previous_state', 'prior_state'):
        if isinstance(r.get(k), dict) and r[k]:
            return r[k]
    return None


def extract_round_pairs(r):
    try:
        r = _unwrap_round(r)
        for k in RECORD_HINT_KEYS:
            if k in r and r[k] not in (None, '', [], {}):
                pairs = extract_records_safe(r[k])
                if pairs:
                    return pairs
        for pk in _PAYLOAD_CONTAINERS:
            if pk in r and r[pk] not in (None, '', [], {}):
                pairs = extract_records_safe({pk: r[pk]})
                if pairs:
                    return pairs
        container = {k: v for k, v in r.items() if k not in _SKIP_ROUND_KEYS and isinstance(v, (list, dict))}
        return extract_records_safe(container)
    except Exception:
        return []


def _as_round_list(raw):
    if isinstance(raw, list):
        return list(raw)
    if isinstance(raw, dict):
        out = []
        for key, val in raw.items():
            if isinstance(val, dict):
                item = dict(val)
                item.setdefault('round_id', str(key))
                out.append(item)
            elif isinstance(val, list) and any(isinstance(x, dict) for x in val):
                out.append({'round_id': str(key), 'records': val})
        return out
    return []


def build_rounds(case, cfg, tz):
    windows_raw = cfg.get('windows_raw')
    if isinstance(windows_raw, (list, dict)):
        wlist = [w for w in _as_round_list(windows_raw) if isinstance(w, dict)]
        if wlist and any(extract_round_pairs(_unwrap_round(w)) for w in wlist):
            rounds = []
            for idx, w in enumerate(wlist):
                wr = _unwrap_round(w)
                win = _window_spec_from(wr, idx, default_id=first_str(wr.get('window_id') or ''))
                wid = first_str((win or {}).get('window_id') or wr.get('window_id') or wr.get('round_id') or wr.get('id') or 'W%d' % (idx + 1))
                rounds.append({'round_id': first_str(wr.get('round_id') or wr.get('state_id') or 'R%d' % (idx + 1)),
                               'window_id': wid, 'window_spec': win, 'pairs': extract_round_pairs(wr),
                               'status': parse_source_status(wr), 'declared_window': bool(win),
                               'import_time': round_import_time(wr), 'snapshot': _round_snapshot(wr)})
            return rounds, 'windows'
        if wlist:
            windows = [normalize_window(_window_spec_from(w, idx, default_id=first_str((w or {}).get('window_id') or (w or {}).get('round_id') or 'W%d' % (idx + 1))) or {}, tz, idx) for idx, w in enumerate(wlist)]
            return [{'round_id': 'R1', 'window_id': windows[0]['window_id'], 'windows': windows, 'pairs': pool_records(case),
                     'status': parse_source_status(case), 'declared_window': False, 'import_time': round_import_time(case),
                     'snapshot': None}], 'assigned'
    rounds_raw = None
    for key in ROUND_CONTAINER_KEYS:
        if case.get(key) not in (None, '', [], {}):
            rounds_raw = case.get(key)
            break
    if rounds_raw is None:
        for key, val in case.items():
            kl = re.sub(r'[^a-z0-9]', '', str(key).lower())
            if kl in _SNAPSHOT_TOP_KEYS:
                continue
            if not any(w in kl for w in ('round', 'import', 'iteration', 'snapshot', 'increment')):
                continue
            if not isinstance(val, (list, dict)) or not val:
                continue
            cand = [x for x in _as_round_list(val) if isinstance(x, dict)]
            if cand and any(extract_round_pairs(x) or _window_spec_from(_unwrap_round(x), 0) for x in cand[:5]):
                rounds_raw = val
                break
    if isinstance(rounds_raw, dict):
        for subkey in ('states', 'imports', 'rounds', 'items', 'history', 'snapshots', 'iterations'):
            if isinstance(rounds_raw.get(subkey), list):
                rounds_raw = rounds_raw[subkey]
                break
    rlist = [r for r in _as_round_list(rounds_raw) if isinstance(r, dict)] if rounds_raw is not None else []
    if rlist:
        rounds = []
        for idx, raw_r in enumerate(rlist):
            r = _unwrap_round(raw_r)
            rid = first_str(r.get('round_id') or r.get('round') or r.get('state_id') or r.get('iteration_id')
                            or r.get('name') or r.get('id') or 'R%d' % (idx + 1))
            win = _window_spec_from(r, idx, default_id=first_str(r.get('window_id') or ''))
            wid = first_str(r.get('window_id') or (win or {}).get('window_id') or rid or 'W%d' % (idx + 1))
            rounds.append({'round_id': rid, 'window_id': wid, 'window_spec': win,
                           'pairs': extract_round_pairs(r), 'status': parse_source_status(r),
                           'declared_window': bool(win), 'import_time': round_import_time(r),
                           'snapshot': _round_snapshot(r)})
        return rounds, 'rounds'
    return [{'round_id': 'R1', 'window_id': 'W1', 'window_spec': None, 'pairs': pool_records(case),
             'status': parse_source_status(case), 'declared_window': False, 'import_time': round_import_time(case),
             'snapshot': None}], 'single'


def _rec_order_local(rec, source_rank):
    sealed = rec['notice_kind'] if rec['notice_kind'] else (rec['label'] or 'unknown')
    rank = LABEL_RANK.get(sealed, 9)
    sr = source_rank.index(rec['source']) if rec['source'] in source_rank else len(source_rank)
    return (rank, sr, rec['ref'])


def combine_entries(entries):
    entries = [e for e in entries if e]
    if not entries:
        return None
    if len(entries) == 1:
        return dict(entries[0])
    base = sorted(entries, key=lambda e: (0 if e.get('version_label') == 'published' else 1,
                                          e.get('first_seen_window', '~'), e.get('work_id', '')))[0]
    merged = dict(base)
    versions = {}
    for e in entries:
        versions.update(e.get('versions', {}))
    merged['versions'] = versions
    merged['keys'] = sorted({k for e in entries for k in e.get('keys', [])})
    merged['notice_refs'] = sorted({r for e in entries for r in e.get('notice_refs', [])})
    merged['sources'] = sorted({s for e in entries for s in e.get('sources', [])})
    merged['conflicts'] = [c for e in entries for c in e.get('conflicts', [])]
    merged['notified'] = any(e.get('notified') for e in entries)
    merged['first_seen_window'] = min(e.get('first_seen_window', '~') for e in entries)
    merged['work_status'] = max((e.get('work_status', 'active') for e in entries), key=lambda s: STATUS_RANK.get(s, 0))
    merged['work_id'] = base.get('work_id', '')
    return merged


def derive_work_id(cluster):
    keys = sorted({k for r in cluster['recs'] for k in r.get('keys', [])})
    strong = [k for k in keys if k.split(':', 1)[0] in ('doi', 'arxiv', 'pmid', 'pmcid')]
    seed = (strong or keys or ['ref:' + r['ref'] for r in cluster['recs']])[0]
    return 'W-' + short_hash(seed, 10)


def relevance_for(entry, recs, cfg):
    if not cfg['include_terms'] and not cfg['exclude_terms']:
        return {'score': None, 'matched': [], 'excluded': [], 'basis': 'unscored'}
    kw = ' ; '.join(r.get('kw_join', '') for r in recs if r.get('kw_join'))
    abstract = ' '.join(r.get('abstract', '') for r in recs if r.get('abstract'))[:6000]
    rel = score_relevance(entry.get('title', ''), kw, abstract, cfg['include_terms'], cfg['exclude_terms'])
    rel['terms'] = cfg['include_terms'][:20]
    return rel


def _query_entry(item, scope='input'):
    if isinstance(item, str):
        text = item.strip()
        return {'scope': scope, 'text': text[:300]} if text else None
    if not isinstance(item, dict):
        return None
    text = first_str(item.get('query') or item.get('text') or item.get('string') or item.get('q')
                      or item.get('expression') or item.get('search') or item.get('terms') or '')
    if not text:
        return None
    out = {'scope': scope, 'text': text[:300]}
    for key in ('query_id', 'id', 'name', 'source', 'database', 'provider'):
        if item.get(key) not in (None, ''):
            out[key] = first_str(item.get(key))[:80]
    return out


def collect_queries(case, rounds, cfg):
    out, seen = [], set()

    def add(q):
        if not q:
            return
        sig = (q.get('scope', ''), q.get('round_id', ''), q.get('window_id', ''), q.get('text', ''))
        if sig in seen:
            return
        seen.add(sig)
        out.append(q)

    def scan_round(r):
        r = _unwrap_round(r)
        rid = first_str(r.get('round_id') or r.get('state_id') or r.get('iteration_id') or r.get('id') or '')
        wid = first_str(r.get('window_id') or '')
        for key in ('queries', 'search_queries', 'query_log', 'query', 'search_query', 'query_string', 'queries_used'):
            val = r.get(key)
            if val in (None, '', [], {}):
                continue
            for item in as_list(val):
                q = _query_entry(item, 'round')
                if q:
                    if rid:
                        q['round_id'] = rid
                    if wid:
                        q['window_id'] = wid
                    add(q)
        req = r.get('request')
        if isinstance(req, dict) and (req.get('query') or req.get('url') or req.get('endpoint')):
            q = _query_entry(req, 'round')
            if q:
                if rid:
                    q['round_id'] = rid
                add(q)
        for wkey in ('workflow', 'workflows', 'iteration_log', 'search_log', 'steps', 'query_workflow'):
            if wkey not in r:
                continue
            stack = [(r[wkey], 0)]
            while stack:
                cur, depth = stack.pop(0)
                if depth > 5:
                    continue
                if isinstance(cur, list):
                    stack.extend((it, depth + 1) for it in cur[:100] if isinstance(it, (dict, list)))
                    continue
                if not isinstance(cur, dict):
                    continue
                for k, v in cur.items():
                    if k in ('queries', 'search_queries', 'query_log', 'query', 'search_query', 'query_string',
                             'queries_used') and v not in (None, '', [], {}):
                        for item in as_list(v):
                            q = _query_entry(item, 'workflow')
                            if q:
                                if rid:
                                    q['round_id'] = rid
                                if wid:
                                    q['window_id'] = wid
                                add(q)
                    elif isinstance(v, (dict, list)):
                        stack.append((v, depth + 1))

    if isinstance(case, dict):
        for key in ('queries', 'search_queries', 'query_log', 'query_plan', 'queries_used'):
            for item in as_list(case.get(key)):
                add(_query_entry(item, 'input'))
        raw_cfg = None
        for k in ('subscription', 'config', 'tracking', 'subscription_config', 'plan'):
            if isinstance(case.get(k), dict):
                raw_cfg = case[k]
                break
        if isinstance(raw_cfg, dict):
            for key in ('queries', 'search_queries', 'query_log'):
                for item in as_list(raw_cfg.get(key)):
                    add(_query_entry(item, 'subscription'))
        for key in ROUND_CONTAINER_KEYS:
            val = case.get(key)
            if isinstance(val, (list, dict)) and val:
                for r in _as_round_list(val):
                    if isinstance(r, dict):
                        scan_round(r)
        wraw = cfg.get('windows_raw')
        if isinstance(wraw, (list, dict)):
            for r in _as_round_list(wraw):
                if isinstance(r, dict):
                    scan_round(r)
        skip_scan = {'records', 'papers', 'items', 'results', 'works', 'ledger', 'digests', 'reminders',
                     'snapshot', 'state', 'previous_snapshot', 'previous_state', 'reference_graph', 'references',
                     'rounds', 'imports', 'importstates', 'incrementalimportstates', 'incrementalimports',
                     'importsnapshots'}
        query_keys = ('queries', 'search_queries', 'query_log', 'query', 'search_query', 'query_string', 'queries_used')

        def scan_nested(obj, depth=0, scope='workflow'):
            if depth > 5 or not isinstance(obj, (dict, list)):
                return
            if isinstance(obj, list):
                for it in obj[:200]:
                    scan_nested(it, depth + 1, scope)
                return
            for k, v in obj.items():
                lk = re.sub(r'[^a-z0-9]', '', str(k).lower())
                if lk in skip_scan:
                    continue
                if k in query_keys and v not in (None, '', [], {}):
                    for item in as_list(v):
                        q = _query_entry(item, scope)
                        if q:
                            add(q)
                    continue
                if isinstance(v, (dict, list)) and depth < 5:
                    if any(w in lk for w in ('workflow', 'iteration', 'query', 'search', 'log', 'plan', 'step',
                                             'round', 'material', 'note', 'method', 'protocol', 'instruction')):
                        scan_nested(v, depth + 1, 'workflow')

        for key in ('workflow', 'workflows', 'query_workflow', 'search_workflow', 'search_log', 'materials',
                    'notes', 'method', 'protocol', 'iteration_log', 'steps'):
            if key in case:
                scan_nested({key: case[key]}, 0, 'workflow')
    if not out:
        text = first_str(cfg.get('topic') or '')
        if text:
            q = _query_entry({'text': text, 'name': 'subscription'}, 'subscription')
            if q:
                q['terms'] = list(cfg.get('include_terms') or [])[:20]
                if cfg.get('exclude_terms'):
                    q['exclude_terms'] = list(cfg['exclude_terms'])[:20]
                out.append(q)
    return out


def _ref_target_key(ref):
    if not isinstance(ref, dict):
        return ''
    if ref.get('doi'):
        return 'doi:' + str(ref['doi'])
    if ref.get('arxiv'):
        return 'arxiv:' + str(ref['arxiv'])
    if ref.get('pmid'):
        return 'pmid:' + str(ref['pmid'])
    if ref.get('pmcid'):
        return 'pmcid:' + str(ref['pmcid'])
    if ref.get('title'):
        return 'title:' + title_key(str(ref['title']))
    return ''


def run_case(case, overlay=None):
    case_id, cfg, tz, snapshot_raw, case = extract_case(case, overlay)
    rounds, mode = build_rounds(case, cfg, tz)
    queries = collect_queries(case, rounds, cfg)
    ref_edges = {}
    snap_src = snapshot_raw
    if rounds and rounds[0].get('snapshot'):
        snap_src = rounds[0]['snapshot']
    snapshot, snapshot_mode = normalize_snapshot(snap_src, cfg, tz)
    state = {
        'works': dict(snapshot['works']), 'key_index': dict(snapshot['key_index']),
        'watermarks': {'default': (snapshot['watermarks'] or {}).get('default', '') or '',
                       'sources': dict((snapshot['watermarks'] or {}).get('sources') or {})},
        'delivered': dict(snapshot['delivered']), 'deferred': list(snapshot['deferred']),
        'pending_sources': dict(snapshot.get('pending_sources') or {}),
        'needs_review': list(snapshot.get('needs_review') or []),
        'revision': int(snapshot.get('revision', 0) or 0),
    }
    revision_base = state['revision']
    inherited_ids = sorted(state['works'])
    status_notes = []
    if snapshot_mode == 'empty':
        status_notes.append({'code': 'no_previous_snapshot', 'detail': 'bootstrap run: every in-window work is new'})
    elif snapshot_mode != 'state':
        status_notes.append({'code': 'snapshot_adapted', 'detail': 'previous snapshot converted from: ' + snapshot_mode})
    if cfg['timezone_fallback']:
        status_notes.append({'code': 'timezone_fallback', 'detail': 'unknown timezone; UTC used'})
    ledger, digests, reminders, window_plan, round_history = [], [], [], [], []
    ref_seq = [0]

    def next_refs(n):
        out = []
        for _ in range(n):
            ref_seq[0] += 1
            out.append('R%04d' % ref_seq[0])
        return out

    def process_window(win, pairs, status_map, round_id, recs=None, import_time=None):
        window_id = win['window_id']
        start, end = win['start'], win['end']
        local_start_day = win['local_start'][:10]
        if recs is None:
            refs = next_refs(len(pairs))
            recs = [normalize_record(pairs[i][1], refs[i], pairs[i][0], tz, cfg) for i in range(len(pairs))]
        imp_t = parse_temporal(import_time, tz) if import_time not in (None, '') else None
        if imp_t is not None and not imp_t.get('ok'):
            imp_t = None
        failures = {s: v for s, v in status_map.items() if v['status'] != 'ok'}
        pending = state['pending_sources']
        recovered = {s: dict(v) for s, v in pending.items() if s not in failures}
        accepted, pre = [], {}
        for rec in recs:
            source = rec['source']
            if cfg['sources'] and source not in cfg['sources']:
                if cfg['strict_sources']:
                    pre[rec['ref']] = {'disposition': 'excluded_unsubscribed', 'reason': 'source_not_in_subscription'}
                    continue
                rec['issues'] = sorted(set(rec['issues']) | {'source_outside_subscription'})
            if imp_t is not None:
                if not rec['indexed']:
                    rec['indexed'] = imp_t
                    rec['indexed_from'] = 'round_import'
                    rec['issues'] = sorted((set(rec['issues']) - {'undated'}) | {'round_import_time'})
                elif (rec['indexed_from'].endswith('_fallback') and start <= imp_t['utc'] < end
                      and not (start <= rec['indexed']['utc'] < end)):
                    rec['indexed'] = imp_t
                    rec['indexed_from'] = 'round_import'
                    rec['issues'] = sorted(set(rec['issues']) | {'round_import_window'})
            anchor = rec['indexed']['utc'] if rec['indexed'] else ''
            if not anchor:
                pre[rec['ref']] = {'disposition': 'needs_review', 'reason': 'undated_record'}
                continue
            lo = start
            if source in pending and pending[source].get('since'):
                lo = min(lo, pending[source]['since'])
            if anchor < lo:
                known = any(k in state['key_index'] for k in record_keys(rec))
                pre[rec['ref']] = {'disposition': 'out_of_window_past', 'reason': 'indexed_before_window_start',
                                   'anchor': anchor, 'already_known': known, 'unseen_backlog': not known}
                continue
            if anchor >= end:
                pre[rec['ref']] = {'disposition': 'out_of_window_future', 'reason': 'indexed_at_or_after_window_end',
                                   'anchor': anchor}
                continue
            rec['window_id'] = window_id
            rec['anchor'] = anchor
            rec['recovered'] = source in recovered or source in failures
            rec['recovered_from'] = recovered.get(source, {}).get('since', '')
            pub = rec['published'] or rec['posted']
            pub_day = pub['day'] if pub and pub.get('precision') == 'day' else ''
            rec['late_indexed'] = bool(pub_day and pub_day < local_start_day)
            rec['lag_days'] = (date.fromisoformat(local_start_day) - date.fromisoformat(pub_day)).days if rec['late_indexed'] else 0
            accepted.append(rec)
        clusters = cluster_records(accepted, {'works': state['works'], 'key_index': state['key_index']})
        candidates, suppressed_items, cluster_ledger = [], [], []
        for cl in clusters:
            absorbed = cl.get('absorbed') or []
            prev_entries = [cl['snapshot_entry']] if cl['snapshot_entry'] else []
            prev_entries += [state['works'][w] for w in absorbed if w in state['works']]
            prev_entry = combine_entries(prev_entries) if prev_entries else None
            work_id = cl['work_id'] or derive_work_id(cl)
            for r in cl['recs']:
                for ref in (r.get('references') or []):
                    tkey = _ref_target_key(ref)
                    if tkey and (work_id, tkey) not in ref_edges and len(ref_edges) < 600:
                        ref_edges[(work_id, tkey)] = {'from_work': work_id, 'from_ref': r['ref'], 'target': ref}
            entry, new_fps, kinds, _has_article = merge_work_entry(work_id, prev_entry, cl['recs'], window_id, cfg)
            rel = relevance_for(entry, cl['recs'], cfg)
            entry['relevance'] = rel
            decision = reminder_decision(kinds, rel, entry['version_label'], cfg)
            latest_fp = new_fps[-1] if new_fps else ''
            dkey = 'D-' + short_hash(work_id + '|' + '|'.join(sorted(kinds)) + '|' + latest_fp, 16)
            flags = {'late_indexed': any(r.get('late_indexed') for r in cl['recs']),
                     'late_lag_days': max([r.get('lag_days', 0) for r in cl['recs']] or [0]),
                     'recovered': any(r.get('recovered') for r in cl['recs']),
                     'recovered_from': sorted({r.get('recovered_from') for r in cl['recs'] if r.get('recovered_from')}),
                     'source_failed_now': sorted({r['source'] for r in cl['recs'] if r.get('source') in failures})}
            item = {
                'delivery_key': dkey, 'work_id': work_id, 'change_kinds': kinds,
                'primary_kind': kinds[0] if kinds else '',
                'priority': max([KIND_PRIORITY.get(k, 0) for k in kinds] or [0]),
                'title': entry['title'], 'doi': entry['doi'], 'arxiv': entry['arxiv'], 'pmid': entry['pmid'],
                'pmcid': entry['pmcid'], 'venue': entry['venue'], 'published_day': entry['published_day'],
                'posted_day': entry['posted_day'], 'version_label': entry['version_label'],
                'work_status': entry['work_status'], 'identity_confidence': entry['identity_confidence'],
                'relevance': rel, 'refs': sorted(r['ref'] for r in cl['recs']),
                'sources': sorted({r['source'] for r in cl['recs']}), 'window_id': window_id,
                'reason': decision.get('reason', ''), 'flags': flags,
                'evidence': {'window': [start, end], 'snapshot_work_id': cl['snapshot_work_id'],
                             'absorbed_snapshot_works': absorbed, 'version_fingerprints': new_fps,
                             'records': [{'ref': r['ref'], 'source': r['source'], 'raw_dates': r['date_raw'],
                                          'indexed_from': r['indexed_from'], 'targets': r['targets'],
                                          'type_texts': r['type_texts'], 'issues': r['issues'],
                                          'late_indexed': r.get('late_indexed', False)} for r in cl['recs']]},
            }
            if decision['notify'] and dkey in state['delivered']:
                decision = {'notify': False, 'reason': 'already_delivered'}
            if decision['notify']:
                candidates.append(item)
                cluster_ledger.append((cl, item, None))
            else:
                reason = decision.get('reason', 'suppressed')
                suppressed_items.append({'work_id': work_id, 'title': entry['title'], 'doi': entry['doi'],
                                         'change_kinds': kinds, 'reason': reason, 'refs': item['refs'],
                                         'delivery_key': dkey})
                cluster_ledger.append((cl, item, reason))
            state['works'][work_id] = entry
            for w in absorbed:
                state['works'].pop(w, None)
                for k, v in list(state['key_index'].items()):
                    if v == w:
                        state['key_index'][k] = work_id
            for k in entry['keys']:
                state['key_index'][k] = work_id
        cand_by_work = {c['work_id']: c for c in candidates}
        kept = []
        for d in state['deferred']:
            wid = d.get('work_id')
            if wid in cand_by_work or d['delivery_key'] in state['delivered']:
                continue
            if wid not in state['works']:
                continue
            kept.append(dict(d, carried_over=True))
        pool = kept + candidates

        def order(it):
            rel = it.get('relevance') or {}
            score = rel.get('score') if isinstance(rel.get('score'), (int, float)) else 0
            d = it.get('published_day') or it.get('posted_day') or '9999-99-99'
            return (-it.get('priority', 0), 0 if it.get('carried_over') else 1, -score, d, it.get('work_id', ''))
        pool.sort(key=order)
        selected, overflow = pool[:cfg['max_items']], pool[cfg['max_items']:]
        state['deferred'] = [dict(it, since_window=it.get('since_window') or window_id, carried_over=False) for it in overflow]
        delivered_items = []
        for it in selected:
            fresh = dict(it)
            fresh['window_id'] = window_id
            fresh['delivery_revision'] = state['revision'] + 1
            state['delivered'][it['delivery_key']] = {'work_id': it['work_id'], 'window_id': window_id,
                                                      'change_kinds': it['change_kinds']}
            if it['work_id'] in state['works']:
                state['works'][it['work_id']]['notified'] = True
            delivered_items.append(fresh)
        selected_keys = {it['delivery_key'] for it in selected}
        overflow_keys = {it['delivery_key'] for it in overflow}
        rec_rows = {}
        for (cl, item, suppress_reason) in cluster_ledger:
            ordered_recs = sorted(cl['recs'], key=lambda r: _rec_order_local(r, cfg['source_rank']))
            canonical = ordered_recs[0]
            for r in ordered_recs:
                row = {'ref': r['ref'], 'work_id': item['work_id'], 'window_id': window_id, 'source': r['source'],
                       'title': r['title'], 'doi': r['doi'], 'arxiv': r['arxiv'], 'pmid': r['pmid'], 'pmcid': r['pmcid'],
                       'label': r['label'], 'version': r['version'], 'notice_kind': r['notice_kind'],
                       'indexed_utc': r['indexed']['utc'] if r['indexed'] else '', 'indexed_from': r['indexed_from'],
                       'published_day': day_of(r['published']), 'posted_day': day_of(r['posted']),
                       'anchor': r.get('anchor', ''), 'late_indexed': bool(r.get('late_indexed')),
                       'recovered': bool(r.get('recovered')), 'recovered_from': r.get('recovered_from', ''),
                       'issues': r['issues'], 'keys': r.get('keys', []), 'delivery_key': item['delivery_key'],
                       'reference_count': r.get('reference_count', 0)}
                if r is not canonical:
                    row['disposition'] = 'merged_duplicate'
                    row['reason'] = 'same_work:' + item['work_id']
                    row['role'] = 'merged_notice' if r['notice_kind'] else 'merged_duplicate'
                elif item['delivery_key'] in selected_keys:
                    row['disposition'] = 'notified_' + (item['primary_kind'] or 'new_work')
                    row['reason'] = item['reason']
                    row['role'] = 'canonical'
                elif item['delivery_key'] in overflow_keys:
                    row['disposition'] = 'deferred_digest_cap'
                    row['reason'] = 'digest_cap_reached'
                    row['role'] = 'canonical'
                else:
                    row['disposition'] = 'suppressed_' + (suppress_reason or 'unknown')
                    row['reason'] = suppress_reason or ''
                    row['role'] = 'canonical'
                rec_rows[r['ref']] = row
        for ref, meta in pre.items():
            rec = next(r for r in recs if r['ref'] == ref)
            row = {'ref': ref, 'work_id': '', 'window_id': window_id, 'source': rec['source'], 'title': rec['title'],
                   'doi': rec['doi'], 'arxiv': rec['arxiv'], 'pmid': rec['pmid'], 'pmcid': rec['pmcid'],
                   'label': rec['label'], 'version': rec['version'], 'notice_kind': rec['notice_kind'],
                   'indexed_utc': rec['indexed']['utc'] if rec['indexed'] else '', 'indexed_from': rec['indexed_from'],
                   'published_day': day_of(rec['published']), 'posted_day': day_of(rec['posted']),
                   'anchor': rec['indexed']['utc'] if rec['indexed'] else '', 'late_indexed': False,
                   'recovered': False, 'recovered_from': '', 'issues': rec['issues'], 'keys': record_keys(rec),
                   'reference_count': rec.get('reference_count', 0)}
            row.update(meta)
            if row['disposition'] == 'needs_review':
                sig = short_hash((rec['title_key'] or rec['ref']) + '|' + (rec['doi'] or rec['arxiv']), 12)
                if not any(u.get('signature') == sig for u in state['needs_review']):
                    state['needs_review'].append({'signature': sig, 'ref': ref, 'window_id': window_id,
                                                  'source': rec['source'], 'title': rec['title'], 'doi': rec['doi'],
                                                  'arxiv': rec['arxiv'], 'issues': rec['issues']})
            rec_rows[ref] = row
        for ref in sorted(rec_rows):
            ledger.append(rec_rows[ref])
        ok_sources = sorted({s for s, v in status_map.items() if v['status'] == 'ok'} |
                            {r['source'] for r in accepted if r['source'] not in failures})
        for s in ok_sources + sorted(recovered):
            state['watermarks']['sources'][s] = end
        for s in sorted(recovered):
            pending.pop(s, None)
        for s, v in sorted(failures.items()):
            old = pending.get(s) or {}
            since = old.get('since') or start
            pending[s] = {'since': min(since, start), 'attempts': int(old.get('attempts', 0)) + 1,
                          'last_error': v['status'], 'detail': v.get('detail', ''), 'last_window': window_id}
        state['watermarks']['default'] = end
        state['revision'] += 1
        suppressed_counts = {}
        for s in suppressed_items:
            suppressed_counts[s['reason']] = suppressed_counts.get(s['reason'], 0) + 1
        for row in rec_rows.values():
            d = row['disposition']
            if d.startswith(('suppressed_', 'excluded_', 'out_of_window')):
                suppressed_counts[d] = suppressed_counts.get(d, 0) + 1
        needs_rows = [r for r in rec_rows.values() if r['disposition'] == 'needs_review']
        notes = []
        if not delivered_items and not overflow:
            notes.append('empty_digest')
        if failures:
            notes.append('partial_sources')
        if recovered:
            notes.append('recovered_sources')
        if any(r.get('late_indexed') for r in accepted):
            notes.append('late_indexed_records')
        if win.get('window_inferred'):
            notes.append('window_inferred')
        if win.get('window_default_epoch'):
            notes.append('window_default_epoch')
        window_plan.append({'round_id': round_id, 'window_id': window_id, 'start': start, 'end': end,
                            'local_start': win['local_start'], 'local_end': win['local_end'],
                            'declared': bool(win.get('declared')), 'status': 'partial' if failures else 'complete',
                            'sources_ok': ok_sources, 'sources_failed': {s: v['status'] for s, v in sorted(failures.items())},
                            'sources_recovered': sorted(recovered), 'pending_sources': sorted(pending), 'notes': notes})
        digests.append({'round_id': round_id, 'window_id': window_id, 'start': start, 'end': end,
                        'local_start': win['local_start'], 'local_end': win['local_end'],
                        'status': 'partial' if failures else 'complete', 'delivered': delivered_items,
                        'deferred': [{'work_id': it['work_id'], 'delivery_key': it['delivery_key'],
                                      'change_kinds': it['change_kinds'], 'priority': it['priority'],
                                      'since_window': it.get('since_window', window_id)} for it in overflow],
                        'suppressed': suppressed_items, 'suppressed_counts': suppressed_counts,
                        'needs_review': [{'ref': r['ref'], 'title': r.get('title', ''), 'issues': r['issues'],
                                          'reason': r.get('reason', '')} for r in needs_rows],
                        'sources': {'ok': ok_sources, 'failed': {s: v['status'] for s, v in sorted(failures.items())},
                                    'recovered': sorted(recovered), 'pending': sorted(pending)},
                        'counts': {'raw_records': len(recs), 'accepted': len(accepted), 'works_touched': len(clusters),
                                   'delivered': len(delivered_items), 'deferred': len(overflow),
                                   'suppressed_works': len(suppressed_items), 'needs_review': len(needs_rows)},
                        'notes': notes})
        reminders.extend(delivered_items)
        round_history.append({'round_id': round_id, 'window_id': window_id,
                              'status': 'partial' if failures else 'complete', 'window': [start, end],
                              'raw_records': len(recs), 'delivered': len(delivered_items),
                              'state_revision': state['revision']})

    def assigned_buckets(windows, pairs, import_time):
        refs = next_refs(len(pairs))
        recs = [normalize_record(pairs[i][1], refs[i], pairs[i][0], tz, cfg) for i in range(len(pairs))]
        imp_t = parse_temporal(import_time, tz) if import_time not in (None, '') else None
        if imp_t is not None and not imp_t.get('ok'):
            imp_t = None
        buckets = {w['window_id']: [] for w in windows}
        for rec in recs:
            anchor = rec['indexed']['utc'] if rec['indexed'] else ''
            target = None
            if anchor:
                for w in windows:
                    if w['start'] <= anchor < w['end']:
                        target = w
                        break
            if target is None and imp_t is not None and (not rec['indexed'] or rec['indexed_from'].endswith('_fallback')):
                for w in windows:
                    if w['start'] <= imp_t['utc'] < w['end']:
                        target = w
                        break
            if target is None:
                if anchor and anchor < windows[0]['start']:
                    target = windows[0]
                elif anchor:
                    target = windows[-1] if anchor >= windows[-1]['end'] else next(
                        (w for w in windows if w['start'] <= anchor), windows[0])
                else:
                    target = windows[0]
            buckets[target['window_id']].append(rec)
        return buckets

    for ri, r in enumerate(rounds):
        if 'windows' in r:
            wins = []
            for win in r['windows']:
                w = dict(win)
                w['declared'] = True
                wins.append(w)
            if len(wins) > 1 and r['pairs']:
                buckets = assigned_buckets(wins, r['pairs'], r.get('import_time'))
                for w in wins:
                    process_window(w, r['pairs'], r.get('status', {}), r['round_id'],
                                   recs=buckets[w['window_id']], import_time=r.get('import_time'))
            else:
                for w in wins:
                    process_window(w, r['pairs'], r.get('status', {}), r['round_id'],
                                   import_time=r.get('import_time'))
            continue
        win_spec = r.get('window_spec')
        if win_spec:
            win = normalize_window(win_spec, tz, ri)
            win['window_id'] = r['window_id'] or win['window_id']
            win['declared'] = True
            process_window(win, r['pairs'], r.get('status', {}), r['round_id'],
                           import_time=r.get('import_time'))
            continue
        sched = cfg['schedule']
        if sched.get('start'):
            ps = parse_temporal(sched['start'], tz)
            require(ps['ok'], 'invalid schedule start: %r' % str(sched['start'])[:60])
            step_h = float(sched.get('step_hours') or 168.0)
            start_dt = utc_dt(ps['utc']) + timedelta(hours=step_h * ri)
            prev = state['watermarks'].get('default')
            if prev and utc_dt(prev) > start_dt:
                start_dt = utc_dt(prev)
            end_dt = start_dt + timedelta(hours=step_h)
            if sched.get('end'):
                pe = parse_temporal(sched['end'], tz)
                if pe['ok']:
                    sched_end = utc_dt(pe['utc'])
                    if start_dt >= sched_end:
                        status_notes.append({'code': 'round_after_schedule_end', 'round_id': r['round_id']})
                        continue
                    end_dt = min(end_dt, sched_end)
            win = {'window_id': r['window_id'], 'start': utc_str(start_dt), 'end': utc_str(end_dt),
                   'local_start': start_dt.astimezone(tz).strftime('%Y-%m-%d %H:%M %z'),
                   'local_end': end_dt.astimezone(tz).strftime('%Y-%m-%d %H:%M %z'), 'declared': True}
            process_window(win, r['pairs'], r.get('status', {}), r['round_id'],
                           import_time=r.get('import_time'))
            continue
        refs = next_refs(len(r['pairs']))
        recs = [normalize_record(r['pairs'][i][1], refs[i], r['pairs'][i][0], tz, cfg) for i in range(len(r['pairs']))]
        anchors = sorted(x['indexed']['utc'] for x in recs if x['indexed'])
        if anchors:
            s_dt = utc_dt(anchors[0])
            e_dt = utc_dt(anchors[-1]) + timedelta(seconds=1)
            inferred, epoch = True, False
        else:
            s_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
            e_dt = s_dt + timedelta(hours=float(sched.get('step_hours') or 168.0))
            inferred, epoch = False, True
        win = {'window_id': r['window_id'], 'start': utc_str(s_dt), 'end': utc_str(e_dt),
               'local_start': s_dt.astimezone(tz).strftime('%Y-%m-%d %H:%M %z'),
               'local_end': e_dt.astimezone(tz).strftime('%Y-%m-%d %H:%M %z'),
               'declared': False, 'window_inferred': inferred, 'window_default_epoch': epoch}
        process_window(win, r['pairs'], r.get('status', {}), r['round_id'], recs=recs,
                       import_time=r.get('import_time'))

    return build_result(case_id, cfg, mode, snapshot_mode, window_plan, digests, reminders, ledger, state,
                        status_notes, round_history, revision_base, inherited_ids, case_obj=case,
                        queries=queries, reference_edges=ref_edges)



def _count(values):
    out = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


_CONTRACT_HINTS = ('output_contract', 'output_fields', 'required_fields', 'required_output',
                   'deliverable_fields', 'contract')
_CONTRACT_ALIASES = {
    'reminders': 'reminders', 'alerts': 'reminders', 'notifications': 'reminders',
    'new_items': 'candidates', 'new_works': 'candidates', 'new_literature': 'candidates',
    'new_papers': 'candidates', 'new_publications': 'candidates', 'changed_items': 'candidates',
    'updated_items': 'candidates',
    'candidates': 'candidates', 'results': 'candidates', 'papers': 'candidates', 'items': 'candidates',
    'literature': 'candidates', 'updates': 'candidates', 'changes': 'candidates',
    'evidence': 'evidence', 'evidence_records': 'evidence', 'provenance': 'evidence', 'replay': 'evidence',
    'omissions': 'omissions', 'missed': 'omissions', 'gaps': 'omissions', 'limitations': 'limitations',
    'uncertainty': 'uncertainty', 'status': 'status', 'status_notes': 'status_notes', 'counts': 'counts',
    'summary': 'counts', 'works': 'works', 'ledger': 'ledger', 'windows': 'windows', 'digests': 'digests',
    'history': 'history', 'input': 'input', 'subscription': 'subscription', 'case_id': 'case_id',
    'query_log': 'queries', 'queries': 'queries', 'search_queries': 'queries', 'query_plan': 'queries',
    'queries_used': 'queries', 'search_log': 'queries',
    'references': 'reference_graph', 'reference_graph': 'reference_graph', 'citation_graph': 'reference_graph',
    'reference_edges': 'reference_graph', 'reference_records': 'reference_graph', 'citations': 'reference_graph',
    'reference_metadata': 'reference_graph',
    'source_coverage': 'source_coverage', 'source_summary': 'source_coverage', 'sources_summary': 'source_coverage',
    'source_status': 'source_coverage', 'sources': 'source_coverage', 'source_snapshots': 'source_coverage',
    'quality': 'quality', 'quality_checks': 'quality', 'quality_report': 'quality', 'checks': 'quality',
    'validation': 'quality', 'self_check': 'quality',
    'history_log': 'history', 'state': 'state', 'has_new': 'has_new', 'case': 'case_id',
}
_CONTRACT_SPEC_WORDS = {'type', 'description', 'desc', 'format', 'items', 'properties', 'schema',
                         'spec', 'specification', 'constraints', 'example', 'examples', 'nullable',
                         'default', 'enum', 'value_type', 'valuetype', 'title', 'required', 'optional',
                         'optional_fields', 'extras', 'bonus', 'name', 'field', 'key', 'id', 'path'}
_CONTRACT_GROUP_WORDS = {'required', 'fields', 'required_fields', 'fields_required', 'keys', 'names',
                         'list', 'properties', 'fields_list', 'items_required', 'mandatory'}
_FUZZY_CONTRACT = (
    (('candidate', 'newitems', 'newworks', 'newpapers', 'newrecords', 'newpublications',
      'newliterature', 'changeditems', 'changedworks', 'updateditems', 'updatedworks', 'incremental',
      'increments', 'changes', 'updates'), 'candidates'),
    (('evidence', 'provenance', 'trace', 'justification', 'rationale'), 'evidence'),
    (('omit', 'miss', 'gap', 'exclu', 'uncovered'), 'omissions'),
    (('limitation', 'caveat', 'drawback'), 'limitations'),
    (('uncertain', 'ambig', 'conflict'), 'uncertainty'),
    (('query', 'searchstr', 'searchlog'), 'queries'),
    (('reference', 'citation', 'cited'), 'reference_graph'),
    (('sourcecoverage', 'sourcesnapshot', 'sourcestatus', 'sourcesummary', 'coverage'), 'source_coverage'),
    (('quality', 'check', 'valid', 'selfaudit'), 'quality'),
    (('digest',), 'digests'),
    (('reminder', 'alert', 'notif'), 'reminders'),
    (('ledger', 'disposition', 'audit'), 'ledger'),
    (('history', 'iteration', 'changelog', 'changerecord', 'revisionlog'), 'history'),
    (('subscription', 'config', 'policy'), 'subscription'),
    (('window', 'period'), 'windows'),
    (('work', 'item', 'paper', 'publication'), 'works'),
    (('summary', 'count', 'metric', 'stat'), 'counts'),
    (('input', 'case'), 'input'),
)


def _fuzzy_contract_target(name, result):
    kl = re.sub(r'[^a-z0-9]', '', str(name).lower())
    if not kl:
        return None
    if kl == 'statusnotes':
        return 'status_notes' if 'status_notes' in result else None
    for tokens, target in _FUZZY_CONTRACT:
        if target not in result:
            continue
        if kl == target.replace('_', ''):
            return target
        if any(tok in kl for tok in tokens):
            return target
    return None


def _contract_field_names(val, out):
    if isinstance(val, str):
        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', val) and val not in out:
            out.append(val)
        return
    if isinstance(val, list):
        for item in val:
            _contract_field_names(item, out)
        return
    if isinstance(val, dict):
        for key in ('name', 'field', 'key', 'id', 'path'):
            if isinstance(val.get(key), str) and val.get(key):
                _contract_field_names(val[key], out)
                return
        for k, v in val.items():
            lk = str(k).lower()
            if lk in ('optional', 'optional_fields', 'extras', 'bonus'):
                continue
            if lk in _CONTRACT_GROUP_WORDS and isinstance(v, (list, dict)):
                _contract_field_names(v, out)
                continue
            if lk in _CONTRACT_SPEC_WORDS:
                if isinstance(v, (dict, list)):
                    _contract_field_names(v, out)
                continue
            if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', str(k)):
                if str(k) not in out:
                    out.append(str(k))
                continue
            if isinstance(v, (dict, list)):
                _contract_field_names(v, out)


def contract_names(case):
    out = []

    def scan(obj, depth=0):
        if depth > 4:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                low = str(k).lower()
                if low in _CONTRACT_HINTS or 'output_contract' in low or low.startswith('output_fields') or low.startswith('required_'):
                    _contract_field_names(v, out)
                elif isinstance(v, (dict, list)) and not any(skip in low for skip in ('records', 'rounds', 'items', 'data', 'papers', 'works')):
                    scan(v, depth + 1)
        elif isinstance(obj, list) and len(obj) <= 20:
            for item in obj:
                scan(item, depth + 1)

    if isinstance(case, dict):
        scan(case)
    return out[:60]


def build_result(case_id, cfg, mode, snapshot_mode, window_plan, digests, reminders, ledger, state, status_notes, round_history, revision_base=0, inherited_ids=None, case_obj=None, queries=None, reference_edges=None):
    notes = list(status_notes)
    for n in validate_windows(window_plan):
        notes.append(dict(n, detail='windows are not contiguous; each record is assigned to the first matching window'))
    if cfg['timezone'] != 'UTC' and not cfg['timezone_fallback']:
        notes.append({'code': 'timezone_applied', 'detail': 'naive timestamps interpreted in ' + cfg['timezone']})
    needs_review = [r for r in ledger if r['disposition'] == 'needs_review']
    pending = sorted(state['pending_sources'])
    partial_windows = [w['window_id'] for w in window_plan if w['status'] != 'complete']
    empty_windows = [d['window_id'] for d in digests if not d['delivered'] and not d['deferred']]
    conflicts = [dict(c, work_id=w['work_id']) for w in state['works'].values() for c in w.get('conflicts', [])]
    status = 'partial' if (partial_windows or pending or needs_review) else 'complete'
    if partial_windows:
        notes.append({'code': 'partial_windows', 'detail': ','.join(partial_windows)})
    if pending:
        notes.append({'code': 'sources_pending_retry', 'detail': ','.join(pending)})
    if needs_review:
        notes.append({'code': 'undated_needs_review', 'detail': '%d record(s) without any parseable date' % len(needs_review)})
    if conflicts:
        notes.append({'code': 'metadata_conflicts', 'detail': '%d field conflict(s) resolved by source priority' % len(conflicts)})
    if empty_windows:
        notes.append({'code': 'empty_windows', 'detail': ','.join(empty_windows)})
    if not reminders:
        notes.append({'code': 'no_reminders', 'detail': 'no work qualified for notification under current policy'})
    if cfg.get('paused'):
        notes.append({'code': 'subscription_paused', 'detail': 'subscription is paused; no reminders are delivered until it is resumed'})
    if any(r.get('disposition') == 'suppressed_preprint_notify_disabled' for r in ledger):
        notes.append({'code': 'preprint_notify_disabled', 'detail': 'preprint updates were suppressed by policy; set notify_preprints=true to deliver them'})
    round_anchor = [r['ref'] for r in ledger if 'round_import_time' in r.get('issues', []) or 'round_import_window' in r.get('issues', [])]
    if round_anchor:
        notes.append({'code': 'round_import_anchor', 'detail': ','.join(round_anchor[:20])})
    if not ledger:
        notes.append({'code': 'no_records_extracted', 'detail': 'no records were recognized in the input; run inspect or provide --config overrides'})
        if status == 'complete':
            status = 'partial'
    works = [state['works'][w] for w in sorted(state['works'])]
    uncertainty = {
        'identity_confidence': _count(w.get('identity_confidence', 'low') for w in works),
        'missing_identifiers': [r['ref'] for r in ledger if any(i in ('weak_identity', 'title_only_identity') for i in r.get('issues', []))],
        'undated_records': [r['ref'] for r in needs_review],
        'date_conflicts': [r['ref'] for r in ledger if 'date_conflict' in r.get('issues', [])],
        'unparsed_dates': [r['ref'] for r in ledger if 'unparsed_date' in r.get('issues', [])],
        'date_fallbacks': [r['ref'] for r in ledger if 'date_fallback' in r.get('issues', [])],
        'field_conflicts': conflicts,
        'late_indexed': [r['ref'] for r in ledger if r.get('late_indexed')],
        'recovered': [r['ref'] for r in ledger if r.get('recovered')],
        'out_of_window_past_unseen': [r['ref'] for r in ledger if r.get('disposition') == 'out_of_window_past' and r.get('unseen_backlog')],
        'partial_windows': partial_windows,
        'pending_sources': pending,
        'timezone_fallback': bool(cfg['timezone_fallback']),
        'snapshot_mode': snapshot_mode,
        'relevance_unscored': not bool(cfg['include_terms']),
    }
    counts = {
        'rounds_processed': len(round_history),
        'raw_records': len(ledger),
        'works_total': len(works),
        'delivered_reminders': len(reminders),
        'suppressed_works': sum(len(d['suppressed']) for d in digests),
        'deferred': len(state['deferred']),
        'needs_review': len(needs_review),
        'revision_base': revision_base,
        'status_counts': _count(r['disposition'] for r in ledger),
        'per_window': [{'window_id': d['window_id'], 'status': d['status'], 'counts': d['counts']} for d in digests],
    }
    uncertainty['round_import_anchor'] = round_anchor
    candidates = []
    deliveries = {}
    for d in digests:
        for it in d['delivered']:
            deliveries[it['work_id']] = ('notified:' + (it.get('primary_kind') or 'new_work'), d['window_id'], it)
        for it in d['deferred']:
            deliveries.setdefault(it['work_id'], ('deferred_digest_cap', d['window_id'], it))
        for s in d['suppressed']:
            deliveries.setdefault(s['work_id'], ('suppressed:' + (s.get('reason') or 'unknown'), d['window_id'], s))
    rows_by_work = {}
    for row in ledger:
        if row.get('work_id'):
            rows_by_work.setdefault(row['work_id'], []).append(row)
    for w in works:
        wid = w['work_id']
        rows = rows_by_work.get(wid, [])
        if not rows:
            continue
        decision, wmid, item = deliveries.get(wid, ('screened_out', rows[0].get('window_id', ''), {}))
        cand = {
            'work_id': wid, 'decision': decision, 'window_id': wmid,
            'title': w.get('title', ''), 'doi': w.get('doi', ''), 'arxiv': w.get('arxiv', ''),
            'pmid': w.get('pmid', ''), 'pmcid': w.get('pmcid', ''), 'venue': w.get('venue', ''),
            'authors': [a.get('family', '') for a in (w.get('authors') or []) if isinstance(a, dict)][:5],
            'author_count': w.get('author_count', 0),
            'published_day': w.get('published_day', ''), 'posted_day': w.get('posted_day', ''),
            'version_label': w.get('version_label', ''), 'work_status': w.get('work_status', 'active'),
            'identity_confidence': w.get('identity_confidence', ''),
            'relevance': {k: v for k, v in (w.get('relevance') or {}).items() if k != 'terms'},
            'sources': w.get('sources') or [],
            'refs': sorted(r['ref'] for r in rows),
            'disposition_counts': _count(r['disposition'] for r in rows),
            'notified': bool(w.get('notified')),
        }
        if w.get('reference_count'):
            cand['reference_count'] = w['reference_count']
        if isinstance(item, dict) and item.get('delivery_key'):
            cand['delivery_key'] = item.get('delivery_key')
        if isinstance(item, dict) and item.get('priority') is not None:
            cand['priority'] = item.get('priority')
            cand['change_kinds'] = item.get('change_kinds', [])
        candidates.append(cand)
    candidates.sort(key=lambda c: (0 if c['decision'].startswith('notified') else 1, c['window_id'], c['work_id']))
    for rank, cand in enumerate(candidates, 1):
        cand['rank'] = rank
    evidence = {
        'records': {r['ref']: {k: r.get(k) for k in ('source', 'window_id', 'indexed_utc', 'indexed_from',
                                                     'published_day', 'posted_day', 'disposition', 'reason', 'work_id')}
                    for r in ledger},
        'reminders': {m['delivery_key']: {'work_id': m.get('work_id'), 'window_id': m.get('window_id'),
                                          'refs': m.get('refs', [])} for m in reminders},
        'rules': {'interval': 'half-open [start, end) compared in UTC; local time rendered with subscription timezone',
                  'window_anchor': 'indexed/import timestamp first, fallbacks recorded in indexed_from',
                  'dedup_keys': 'doi / arxiv base / pmid / pmcid / title+first-author / title+year / title-only',
                  'record_detail': 'full per-record metadata and dedup keys are in ledger[] keyed by the same ref',
                  'reminder_detail': 'full per-reminder fingerprints, targets and raw dates are in reminders[].evidence',
                  'query_log': 'queries[] lists subscription and per-round query strings retained from the input',
                  'reference_scope': 'reference_graph retains supplied reference metadata only; no remote citation lookup is performed',
                  'timezone': cfg['timezone']},
    }
    omissions = {
        'out_of_window_past': [r['ref'] for r in ledger if r['disposition'] == 'out_of_window_past'],
        'out_of_window_future': [r['ref'] for r in ledger if r['disposition'] == 'out_of_window_future'],
        'needs_review': [{'ref': r['ref'], 'title': r.get('title', ''), 'issues': r.get('issues', []),
                          'reason': r.get('reason', '')} for r in ledger if r['disposition'] == 'needs_review'],
        'excluded_unsubscribed': [r['ref'] for r in ledger if r['disposition'] == 'excluded_unsubscribed'],
        'suppressed_counts': _count(r['disposition'] for r in ledger if r['disposition'].startswith('suppressed_')),
        'deferred_digest_cap': [{'work_id': it.get('work_id'), 'delivery_key': it.get('delivery_key'),
                                 'since_window': it.get('since_window', '')} for it in state.get('deferred', [])],
        'pending_sources': {s: v for s, v in sorted((state.get('pending_sources') or {}).items())},
        'not_covered': ['offline only: no live database coverage or global novelty/latest claims'] + (
            ['no records were extracted from the input; check inspect output and input shape'] if not ledger else []),
    }
    limitations = [
        'offline only: runs on supplied records and source status; no live Crossref/EuropePMC/publisher queries',
        'relevance is explainable token matching (title x3, keywords x2, abstract x1), not semantic understanding',
        'dates are compared at day precision in UTC; month/year-only dates do not trigger late_indexed lag',
        'notice targets missing from snapshot and current records stay recorded as suppressed_notice_target_missing',
        'records with no parseable date and no round import timestamp stay needs_review and make status partial',
        'author string parsing is heuristic; unusual name formats may be conservative',
        'reference_graph and queries reflect supplied input metadata only; no remote citation or query execution is performed',
    ]
    subscription = {k: cfg[k] for k in ('topic', 'include_terms', 'exclude_terms', 'require_topic_match', 'sources',
                                        'strict_sources', 'paused', 'timezone', 'schedule', 'max_items', 'notify_retraction',
                                        'notify_corrections', 'notify_version_updates', 'notify_preprints', 'notify_metadata')}
    def _cov_entry():
        return {'records': 0, 'notified': 0, 'suppressed': 0, 'out_of_window': 0, 'needs_review': 0,
                'windows_failed': [], 'recovered': False, 'watermark': ''}

    source_coverage = {}
    for row in ledger:
        sname = row.get('source', 'unknown') or 'unknown'
        ent = source_coverage.setdefault(sname, _cov_entry())
        ent['records'] += 1
        disp = row.get('disposition', '')
        if disp.startswith('notified_'):
            ent['notified'] += 1
        elif disp.startswith(('suppressed_', 'merged_')):
            ent['suppressed'] += 1
        elif disp.startswith('out_of_window'):
            ent['out_of_window'] += 1
        elif disp == 'needs_review':
            ent['needs_review'] += 1
        if row.get('recovered'):
            ent['recovered'] = True
    for w in window_plan:
        for sname in (w.get('sources_failed') or {}):
            ent = source_coverage.setdefault(sname, _cov_entry())
            if w['window_id'] not in ent['windows_failed']:
                ent['windows_failed'].append(w['window_id'])
    watermarks = state.get('watermarks') or {}
    for sname in sorted(source_coverage):
        ent = source_coverage[sname]
        ent['windows_failed'] = sorted(ent['windows_failed'])
        ent['watermark'] = (watermarks.get('sources') or {}).get(sname) or watermarks.get('default', '') or ''
    source_coverage = {k: source_coverage[k] for k in sorted(source_coverage)}
    edges = []
    for key in sorted((reference_edges or {}), key=lambda kv: (str(kv[0]), str(kv[1]))):
        ent = (reference_edges or {})[key]
        edges.append({'from_work': ent.get('from_work', ''), 'from_ref': ent.get('from_ref', ''),
                      'target': ent.get('target', {})})
        if len(edges) >= 400:
            break
    input_ref_summary = None
    retained_input = None
    if isinstance(case_obj, dict):
        for key, val in case_obj.items():
            kl = re.sub(r'[^a-z0-9]', '', str(key).lower())
            if not isinstance(val, (dict, list)) or not val:
                continue
            if not ('reference' in kl or 'citation' in kl):
                continue
            if kl in ('referencecount', 'referencecounts', 'referencescount'):
                continue
            input_ref_summary = {'key': str(key), 'type': type(val).__name__, 'size': len(val)}
            try:
                blob = json.dumps(val, ensure_ascii=False, sort_keys=True)
            except (TypeError, ValueError):
                blob = ''
            if blob and len(blob) <= 60000:
                retained_input = val
            break
    reference_graph = {
        'edge_count': len(reference_edges or {}),
        'edges': edges,
        'input_summary': input_ref_summary,
        'input': retained_input,
        'note': 'reference edges come from supplied record/reference metadata only; no remote citation lookup is performed',
    }
    result = {
        'case_id': case_id,
        'skill': {'name': 'search-tracking', 'version': SKILL_VERSION},
        'status': status, 'has_new': bool(reminders),
        'status_notes': notes,
        'subscription': subscription,
        'input': {'mode': mode, 'snapshot_mode': snapshot_mode, 'rounds': len(round_history),
                  'inherited_work_ids': list(inherited_ids or []),
                  'queries_detected': len(queries or []),
                  'reference_edges_detected': len(reference_edges or {})},
        'windows': window_plan,
        'digests': digests,
        'reminders': reminders,
        'ledger': ledger,
        'works': works,
        'candidates': candidates,
        'evidence': evidence,
        'omissions': omissions,
        'limitations': limitations,
        'state': state,
        'uncertainty': uncertainty,
        'counts': counts,
        'history': round_history,
        'queries': queries or [],
        'reference_graph': reference_graph,
        'source_coverage': source_coverage,
    }
    problems = check_invariants(result)
    gap_codes = {n.get('code') for n in notes if n.get('code') in ('window_gap', 'window_overlap')}
    all_ledger_keys = {k for r in ledger for k in r.get('keys', [])}
    inherited_set = set(inherited_ids or [])
    works_traceable = all(
        (set(w.get('keys', [])) & all_ledger_keys) or w.get('first_seen_window') == 'S0' or w['work_id'] in inherited_set
        for w in works)
    trace_ids = set(state['works']) | {r.get('work_id') for r in ledger if r.get('work_id')}
    trace_ids |= {v.get('work_id') for v in (state.get('delivered') or {}).values() if isinstance(v, dict)}
    result['quality'] = {
        'invariants_ok': not problems,
        'invariant_failures': problems[:20],
        'checks': {
            'windows_contiguous': not gap_codes,
            'ledger_refs_unique': len({r['ref'] for r in ledger}) == len(ledger),
            'delivery_keys_unique': len({m['delivery_key'] for m in reminders}) == len(reminders),
            'records_accounted': len(ledger) == sum(d['counts']['raw_records'] for d in digests),
            'works_traceable': works_traceable,
            'reference_edges_traceable': all(e.get('from_work') in trace_ids for e in edges),
        },
        'dedup_keys': len(all_ledger_keys),
        'note': 'quality runs verify invariants on the result; run verify to recompute all outputs byte for byte',
    }
    declared = contract_names(case_obj) if isinstance(case_obj, dict) else []
    if declared:
        filled = {}
        for name in declared:
            if name in result:
                continue
            target = _CONTRACT_ALIASES.get(name.lower())
            if not target:
                target = _fuzzy_contract_target(name, result)
            if target and target in result:
                result[name] = result[target]
                filled[name] = target
        result['contract'] = {'declared_fields': declared,
                              'present_fields': [n for n in declared if n in result],
                              'auto_filled_aliases': filled,
                              'unfilled_fields': [n for n in declared if n not in result]}
    return result


def outputs_of(result):
    files = {
        'result.json': result,
        'state.json': dict(result['state'], case_id=result['case_id'], skill_version=SKILL_VERSION),
        'ledger.json': result['ledger'],
        'reminders.json': result['reminders'],
        'digests.json': result['digests'],
        'summary.json': {'case_id': result['case_id'], 'status': result['status'], 'has_new': result['has_new'],
                         'status_notes': result['status_notes'], 'counts': result['counts'],
                         'uncertainty': result['uncertainty'], 'windows': result['windows'],
                         'quality': result.get('quality', {})},
    }
    data = {name: serialize(obj, pretty=True).encode('utf-8') for name, obj in files.items()}
    data['files.json'] = serialize({name: sha(blob) for name, blob in sorted(data.items())}, pretty=True).encode('utf-8')
    return data


def write_outputs(result, dest, force=False):
    dest = Path(dest)
    require(not dest.is_symlink(), 'destination must not be a symlink')
    data = outputs_of(result)
    if dest.exists() and any(dest.iterdir()) and not force:
        raise ValueError('output directory is not empty; choose a new directory or pass --force')
    dest.mkdir(parents=True, exist_ok=True)
    for name, blob in data.items():
        path = dest / name
        require(not path.is_symlink(), 'refusing to write through a symlink: ' + name)
        path.write_bytes(blob)
    return {name: len(blob) for name, blob in data.items()}


ALLOWED_DISPOSITIONS = {
    'notified_new_work', 'notified_published_version', 'notified_revision', 'notified_retraction', 'notified_correction',
    'notified_concern', 'notified_metadata_update', 'merged_duplicate', 'deferred_digest_cap', 'needs_review', 'out_of_window_past',
    'out_of_window_future', 'excluded_unsubscribed', 'suppressed_duplicate', 'suppressed_notice_target_missing',
    'suppressed_metadata_only', 'suppressed_preprint_of_known_published', 'suppressed_already_retracted',
    'suppressed_excluded_term', 'suppressed_low_relevance', 'suppressed_already_delivered',
    'suppressed_retraction_notify_disabled', 'suppressed_correction_notify_disabled', 'suppressed_version_notify_disabled',
    'suppressed_preprint_notify_disabled',
    'suppressed_digest_only', 'suppressed_unknown', 'suppressed_subscription_paused',
}


def check_invariants(result):
    problems = []
    wins = result['windows']
    ids = [w['window_id'] for w in wins]
    if len(ids) != len(set(ids)):
        problems.append('duplicate window_id')
    for w in wins:
        if not w['start'] < w['end']:
            problems.append('window %s is empty or inverted' % w['window_id'])
    for prev, cur in zip(wins, wins[1:]):
        if cur['start'] < prev['end'] and cur['window_id'] != prev['window_id']:
            problems.append('windows %s/%s overlap' % (prev['window_id'], cur['window_id']))
    ledger = result['ledger']
    refs = [r['ref'] for r in ledger]
    if len(refs) != len(set(refs)):
        problems.append('duplicate ledger refs')
    if len(ledger) != result['counts']['raw_records']:
        problems.append('ledger size does not match counts.raw_records')
    for row in ledger:
        if row['disposition'] not in ALLOWED_DISPOSITIONS:
            problems.append('unknown disposition %s in %s' % (row['disposition'], row['ref']))
    works = {w['work_id']: w for w in result['works']}
    # Absorbed snapshot works leave works[] but remain traceable via ledger rows and past deliveries.
    known_work_ids = set(works) | {r.get('work_id') for r in ledger if r.get('work_id')}
    for ent in (result.get('state', {}).get('delivered') or {}).values():
        if isinstance(ent, dict) and ent.get('work_id'):
            known_work_ids.add(ent['work_id'])
    seen_keys = set()
    for rem in result['reminders']:
        dk = rem['delivery_key']
        if dk in seen_keys:
            problems.append('reminder delivery_key repeated: ' + dk)
        seen_keys.add(dk)
        if dk not in result['state']['delivered']:
            problems.append('reminder missing from state.delivered: ' + dk)
        wid = rem['work_id']
        if wid not in known_work_ids:
            problems.append('reminder work_id not traceable to works or ledger: ' + wid)
        if not rem['refs']:
            problems.append('reminder without record refs: ' + wid)
        for ref in rem['refs']:
            if ref not in set(refs):
                problems.append('reminder ref not in ledger: ' + str(ref))
        ev_refs = [r['ref'] for r in rem.get('evidence', {}).get('records', [])]
        if sorted(ev_refs) != sorted(rem['refs']):
            problems.append('reminder evidence refs differ from refs: ' + wid)
    rows_by_ref = {r['ref']: r for r in ledger}
    for rem in result['reminders']:
        for ref in rem['refs']:
            row = rows_by_ref.get(ref)
            if row and row.get('work_id') and row['work_id'] != rem['work_id']:
                problems.append('reminder %s cites record %s of another work' % (rem['delivery_key'], ref))
    ledger_keys = {k for r in ledger for k in r.get('keys', [])}
    inherited = set(result.get('input', {}).get('inherited_work_ids') or [])
    for w in works.values():
        if w.get('first_seen_window') == 'S0' or w.get('work_id') in inherited:
            continue
        if not (set(w.get('keys', [])) & ledger_keys):
            problems.append('work %s has no supporting ledger record' % w['work_id'])
        if w.get('doi'):
            if w['doi'] not in {r.get('doi') for r in ledger if r.get('doi')} and w.get('first_seen_window') != 'S0':
                if 'doi:' + w['doi'] not in ledger_keys:
                    problems.append('work %s DOI not traceable to input: %s' % (w['work_id'], w['doi']))
    if result['state']['revision'] != result.get('counts', {}).get('revision_base', 0) + len(wins):
        problems.append('state revision does not match processed windows')
    if result['counts']['delivered_reminders'] != len(result['reminders']):
        problems.append('delivered count mismatch')
    return problems


def verify_case(case, outdir, overlay=None):
    dest = Path(outdir)
    require(dest.is_dir() and not dest.is_symlink(), 'output directory not found')
    result = run_case(case, overlay)
    expected = outputs_of(result)
    changed = []
    for name, blob in expected.items():
        p = dest / name
        if p.is_symlink() or not p.is_file() or p.read_bytes() != blob:
            changed.append(name)
    extra = sorted(p.name for p in dest.iterdir() if p.is_file() and p.name not in expected)
    require(not changed and not extra, 'outputs differ: %s; extra files: %s' % (changed[:6], extra[:6]))
    problems = check_invariants(result)
    require(not problems, 'invariant failures: ' + '; '.join(problems[:5]))
    return {'counts': result['counts'], 'status': result['status'], 'files': sorted(expected)}


def replay_check(case, overlay=None):
    '''Run the case, then replay its final round against the final state; expect zero deliveries.'''
    result = run_case(case, overlay)
    case_id, cfg, tz, snapshot_raw, case_obj = extract_case(case, overlay)
    rounds, mode = build_rounds(case_obj, cfg, tz)
    if not rounds or not result['windows']:
        return {'replayed': False, 'ok': False, 'reason': 'replay_not_supported_for_mode:' + mode}
    last = rounds[-1]
    win = result['windows'][-1]
    hist = result['history'][-1]
    if hist['window_id'] != win['window_id']:
        return {'replayed': False, 'ok': False, 'reason': 'last round did not run'}
    by_container = {}
    for hint, raw in last.get('pairs', []):
        by_container.setdefault(hint if hint else 'records', []).append(raw)
    raw_cfg = {}
    for k in ('subscription', 'config', 'tracking', 'subscription_config', 'plan'):
        if isinstance(case_obj.get(k), dict):
            raw_cfg = dict(case_obj[k])
            break
    if isinstance(overlay, dict):
        raw_cfg.update(overlay)
    replay_input = {
        'case_id': str(case_id) + '-replay',
        'subscription': raw_cfg,
        'snapshot': result['state'],
        'rounds': [{'round_id': 'replay', 'window_id': win['window_id'],
                    'window': {'start': hist['window'][0], 'end': hist['window'][1], 'window_id': win['window_id']},
                    'records': by_container,
                    'captured_at': last.get('import_time'),
                    'source_status': {s: v['status'] for s, v in last.get('status', {}).items()}}],
    }
    rep = run_case(replay_input)
    works_same = rep['state']['works'] == result['state']['works']
    delivered_same = rep['state']['delivered'] == result['state']['delivered']
    return {'replayed': True, 'case_id': case_id, 'window_id': win['window_id'],
            'replay_deliveries': len(rep['reminders']), 'works_identical': works_same,
            'delivered_ledger_identical': delivered_same,
            'replay_suppressed': _count(r['disposition'] for r in rep['ledger']),
            'ok': len(rep['reminders']) == 0 and works_same and delivered_same}
