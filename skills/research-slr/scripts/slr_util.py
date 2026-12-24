'''Shared helpers for the SLR skill: text/JSON utilities, material discovery and offline document reading
(Python 3.10+, stdlib only, deterministic).'''
import csv
import hashlib
import html
import importlib
import io
import json
import re
import shutil
import subprocess
import unicodedata
import zlib
from pathlib import Path


class SlrError(Exception):
    pass


def read_json(path):
    p = Path(path)
    try:
        return json.loads(p.read_text(encoding='utf-8-sig'))
    except FileNotFoundError as exc:
        raise SlrError('file not found: ' + str(p)) from exc
    except json.JSONDecodeError as exc:
        raise SlrError('invalid JSON in ' + str(p) + ' at line ' + str(exc.lineno) + ' col ' + str(exc.colno)) from exc


def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def write_json_compact(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf-8', newline='\n')


def compact_json(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def json_size(obj):
    return len(compact_json(obj).encode('utf-8'))


RESULT_BUDGET_BYTES = 200 * 1024
_LOCATOR_SPAN_RE = re.compile(r'^([A-Za-z0-9_.#:]+)\[(\d+):(\d+)\]$')
_TEXT_CAP_KEYS = ('statement', 'finding', 'detail', 'note', 'summary', 'interpretation', 'recommendation',
                  'reason', 'constraint', 'description', 'effect_on_conclusion')


def _all_dicts(obj, depth=0, max_depth=9):
    if depth > max_depth:
        return
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            if isinstance(v, (dict, list)):
                yield from _all_dicts(v, depth + 1, max_depth)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                yield from _all_dicts(v, depth + 1, max_depth)


def slim_result(result):
    """Lossless de-duplication of source locators: removes only exact duplicate entries, keeping every distinct locator and quote."""
    for s in result.get('sources') or []:
        if not isinstance(s, dict) or not isinstance(s.get('locators'), list):
            continue
        out = []
        seen = set()
        for loc in s['locators']:
            if not isinstance(loc, dict):
                continue
            key = (str(loc.get('locator')), loc.get('quote'), loc.get('field'), loc.get('stage'), loc.get('purpose'))
            if key in seen:
                continue
            seen.add(key)
            out.append(loc)
        s['locators'] = out
    return result


def _shrink_quote(d, cap):
    q = d.get('quote')
    if not isinstance(q, str) or len(q) <= cap:
        return 0
    loc = d.get('locator')
    newq = q[:cap]
    if isinstance(loc, str):
        if loc.startswith('override:') or loc.endswith(':provided') or loc in ('fulltext:availability', 'record:metadata'):
            d['quote'] = newq
            return 1
        m = _LOCATOR_SPAN_RE.match(loc)
        if not m:
            return 0
        start = int(m.group(2))
        d['quote'] = newq
        d['locator'] = m.group(1) + '[' + str(start) + ':' + str(start + len(newq)) + ']'
        return 1
    d['quote'] = newq
    return 1


def _stage_quote_cap(cap):
    def run(result):
        n = 0
        for d in _all_dicts(result):
            if 'quote' in d:
                n += _shrink_quote(d, cap)
        return n
    return run


def _stage_text_cap(cap):
    def run(result):
        n = 0
        for d in _all_dicts(result):
            for k in _TEXT_CAP_KEYS:
                v = d.get(k)
                if isinstance(v, str) and len(v) > cap:
                    d[k] = v[:cap]
                    n += 1
        return n
    return run


def _stage_value_cap(cap):
    def run(result):
        n = 0
        for d in _all_dicts(result):
            v = d.get('value')
            if isinstance(v, str) and len(v) > cap:
                d['value'] = v[:cap]
                n += 1
        return n
    return run


def _stage_locators_cap(limit):
    def run(result):
        n = 0
        for s in result.get('sources') or []:
            if isinstance(s, dict) and isinstance(s.get('locators'), list) and len(s['locators']) > limit:
                omitted = len(s['locators']) - limit
                s['locators'] = s['locators'][:limit]
                s['locators_omitted'] = omitted
                n += omitted
        return n
    return run


def _stage_report_cap(cap):
    def run(result):
        rep = result.get('report')
        if isinstance(rep, str) and len(rep) > cap:
            newrep = rep[:cap].rstrip() + '\n[report truncated by the deterministic output budget; structured sections remain complete]\n'
            for k in list(result.keys()):
                if result[k] == rep:
                    result[k] = newrep
            return 1
        return 0
    return run


def _stage_matrix_quotes_drop(result):
    n = 0
    for row in result.get('evidence_matrix') or []:
        if isinstance(row, dict):
            for item in (row.get('fields') or {}).values():
                if isinstance(item, dict) and item.get('quote'):
                    item.pop('quote', None)
                    n += 1
    for c in (result.get('synthesis') or {}).get('claims') or []:
        if isinstance(c, dict):
            for ev in c.get('evidence') or []:
                if isinstance(ev, dict) and ev.get('quote'):
                    ev.pop('quote', None)
                    n += 1
    return n


def _stage_appraisal_slim(result):
    n = 0
    qa = result.get('quality_appraisal') or {}
    for a in qa.get('assessments') or []:
        if not isinstance(a, dict):
            continue
        if a.pop('grade_meaning', None) is not None:
            n += 1
        for d in a.get('dimensions') or []:
            if isinstance(d, dict):
                for k in ('label_zh', 'label_en'):
                    if k in d:
                        d.pop(k)
                        n += 1
    return n


def _stage_screening_aux(result):
    n = 0
    rounds = (result.get('screening') or {}).get('rounds') or {}
    for stage in ('title_abstract', 'fulltext'):
        for d in rounds.get(stage) or []:
            if not isinstance(d, dict):
                continue
            reason = d.get('reason')
            if d.get('decision') == 'include' and isinstance(reason, str) and len(reason) > 120:
                d['reason'] = reason[:120]
                n += 1
            cc = d.get('criteria_checked')
            if isinstance(cc, list) and len(cc) > 3:
                d['criteria_checked'] = cc[:3]
                n += 1
            for k in ('rule_ids', 'caveats', 'caveat'):
                if d.get(k) == []:
                    d.pop(k)
                    n += 1
    return n


def _stage_matrix_slim(result):
    n = 0
    for row in result.get('evidence_matrix') or []:
        if not isinstance(row, dict):
            continue
        q = row.get('quality')
        if isinstance(q, dict):
            slim = {k: q[k] for k in ('grade', 'total', 'max', 'basis', 'provisional') if k in q}
            if len(slim) < len(q):
                row['quality'] = slim
                n += 1
        cit = row.get('citation')
        if isinstance(cit, dict):
            slimc = {k: cit[k] for k in ('title', 'year', 'type') if k in cit}
            if len(slimc) < len(cit):
                row['citation'] = slimc
                n += 1
    return n


_RECORD_CORE_KEYS = ('record_id', 'title', 'year', 'doi', 'language', 'type', 'screening_decision',
                     'screening_stage', 'reason_code', 'merged_into', 'merged_ids', 'locator_count')


def _stage_records_slim(result):
    """Secondary-text stage: keep the record ledger compact; full citation metadata stays in `sources`."""
    n = 0
    for item in result.get('records') or []:
        if not isinstance(item, dict):
            continue
        for k in list(item.keys()):
            if k not in _RECORD_CORE_KEYS:
                item.pop(k)
                n += 1
    return n


def _stage_empty_meta(result):
    n = 0
    for key in ('sources', 'records'):
        for item in result.get(key) or []:
            if not isinstance(item, dict):
                continue
            for k in list(item.keys()):
                v = item[k]
                if (v is None or v == '' or v == []) and k not in ('record_id', 'screening_decision'):
                    item.pop(k)
                    n += 1
    return n


def _stage_protocol_slim(result):
    """Secondary stage: protocol.search_plan only references the per-database strings kept in search_strategy."""
    n = 0
    proto = result.get('protocol')
    if isinstance(proto, dict):
        sp = proto.get('search_plan')
        if isinstance(sp, dict):
            if isinstance(sp.get('database_queries'), list) and sp['database_queries']:
                sp.pop('database_queries', None)
                sp['database_queries_ref'] = 'search_strategy.database_queries'
                n += 1
            for c in sp.get('concept_blocks') or []:
                if isinstance(c, dict):
                    for k in ('terms', 'intent'):
                        if k in c:
                            c.pop(k)
                            n += 1
        pt = proto.get('provided_protocol_text')
        if isinstance(pt, list) and len(pt) > 1:
            n += len(pt) - 1
            proto['provided_protocol_text'] = pt[:1]
    return n


def _stage_extraction_aux(result):
    """Secondary stage: drop repeated extraction helper keys (matched_terms / note) from evidence-matrix cells."""
    n = 0
    for row in result.get('evidence_matrix') or []:
        if not isinstance(row, dict):
            continue
        for item in (row.get('fields') or {}).values():
            if isinstance(item, dict):
                for k in ('note', 'matched_terms'):
                    if k in item:
                        item.pop(k)
                        n += 1
    return n


def _stage_matrix_locators_drop(result):
    """Secondary stage: evidence_locators duplicates the locators already stored on each field cell."""
    n = 0
    for row in result.get('evidence_matrix') or []:
        if isinstance(row, dict) and row.get('evidence_locators'):
            n += len(row['evidence_locators'])
            row.pop('evidence_locators', None)
    return n


def _stage_appraisal_rationale_drop(result):
    """Secondary stage: drop derived rationale text and keyword-match lists from appraisals (scores, judgments and grades stay)."""
    n = 0
    qa = result.get('quality_appraisal') or {}
    for a in qa.get('assessments') or []:
        if not isinstance(a, dict):
            continue
        for k in ('grade_rationale', 'provided_quality'):
            if a.get(k) not in (None, '', [], {}):
                a.pop(k, None)
                n += 1
        for d in a.get('dimensions') or []:
            if isinstance(d, dict):
                for k in ('matched',):
                    if k in d:
                        d.pop(k)
                        n += 1
    return n


def _stage_sources_meta_slim(result):
    """Secondary stage: keep citation core + locators on sources; drop venue/language/flags bookkeeping."""
    n = 0
    for src in result.get('sources') or []:
        if not isinstance(src, dict):
            continue
        for k in ('venue', 'url', 'language', 'flags', 'retrieval_status', 'retrieval_error', 'abstract_chars', 'fulltext_chars'):
            if k in src and src.get(k) not in (None, '', []):
                src.pop(k, None)
                n += 1
    return n


def _stage_appraisal_evidence_drop(result):
    """Last-resort stage: drop per-dimension evidence quote/locator cells from quality_appraisal (judgment, score, grade stay)."""
    n = 0
    qa = result.get('quality_appraisal') or {}
    for a in qa.get('assessments') or []:
        if not isinstance(a, dict):
            continue
        for d in a.get('dimensions') or []:
            if isinstance(d, dict) and d.get('evidence'):
                n += len(d['evidence'])
                d.pop('evidence', None)
    return n


def _stage_extraction_field_drop(result):
    """Secondary stage: the source section of an extracted value is encoded in its locator; drop the repeated field key."""
    n = 0
    for row in result.get('evidence_matrix') or []:
        if not isinstance(row, dict):
            continue
        for item in (row.get('fields') or {}).values():
            if isinstance(item, dict) and 'field' in item:
                item.pop('field', None)
                n += 1
    return n


def _stage_synthesis_aux_drop(result):
    """Secondary stage: drop repeated scope notes and redundant field keys in synthesis/screening evidence cells."""
    n = 0
    syn = result.get('synthesis') or {}
    for c in syn.get('claims') or []:
        if not isinstance(c, dict):
            continue
        if 'scope_note' in c:
            c.pop('scope_note', None)
            n += 1
        for ev in c.get('evidence') or []:
            if isinstance(ev, dict) and 'field' in ev:
                ev.pop('field', None)
                n += 1
    ans = syn.get('answer')
    if isinstance(ans, dict) and 'question' in ans:
        ans.pop('question', None)
        n += 1
    rounds = (result.get('screening') or {}).get('rounds') or {}
    for stg in ('title_abstract', 'fulltext'):
        for d in rounds.get(stg) or []:
            if isinstance(d, dict):
                for ev in d.get('evidence') or []:
                    if isinstance(ev, dict) and 'field' in ev:
                        ev.pop('field', None)
                        n += 1
    return n


def _stage_screening_deep_slim(result):
    """Secondary stage: compact screening entries further (criteria_checked, default reviewer, long include reasons)."""
    n = 0
    rounds = (result.get('screening') or {}).get('rounds') or {}
    for stg in ('title_abstract', 'fulltext'):
        for d in rounds.get(stg) or []:
            if not isinstance(d, dict):
                continue
            if 'criteria_checked' in d:
                d.pop('criteria_checked', None)
                n += 1
            reason = d.get('reason')
            if d.get('decision') == 'include' and isinstance(reason, str) and len(reason) > 40:
                d['reason'] = reason[:40]
                n += 1
            if d.get('reviewer') == 'rule_engine':
                d.pop('reviewer', None)
                n += 1
    return n


def _stage_locator_aux_drop(result):
    """Last-resort stage: locator strings already encode their field and stage; drop the redundant keys on source locators."""
    n = 0
    for src in result.get('sources') or []:
        if not isinstance(src, dict):
            continue
        for loc in src.get('locators') or []:
            if isinstance(loc, dict):
                for k in ('field', 'stage'):
                    if k in loc:
                        loc.pop(k, None)
                        n += 1
    return n


_BUDGET_STAGES = [
    # Phase 1 (default): lossless / secondary-text stages. Evidence quotes and locator counts stay intact.
    ('empty_meta_fields_dropped', _stage_empty_meta),
    ('records_slimmed', _stage_records_slim),
    ('report_capped_12000', _stage_report_cap(12000)),
    ('protocol_plan_slimmed', _stage_protocol_slim),
    ('extraction_aux_dropped', _stage_extraction_aux),
    ('text_fields_capped_600', _stage_text_cap(600)),
    ('appraisal_labels_dropped', _stage_appraisal_slim),
    ('matrix_quality_slimmed', _stage_matrix_slim),
    ('values_capped_400', _stage_value_cap(400)),
    ('report_capped_8000', _stage_report_cap(8000)),
    ('screening_aux_dropped', _stage_screening_aux),
    ('text_fields_capped_400', _stage_text_cap(400)),
    ('values_capped_240', _stage_value_cap(240)),
    ('report_capped_5000', _stage_report_cap(5000)),
    ('matrix_locators_dropped', _stage_matrix_locators_drop),
    ('extraction_field_dropped', _stage_extraction_field_drop),
    ('text_fields_capped_240', _stage_text_cap(240)),
    ('values_capped_160', _stage_value_cap(160)),
    ('appraisal_rationale_dropped', _stage_appraisal_rationale_drop),
    ('synthesis_aux_dropped', _stage_synthesis_aux_drop),
    ('screening_deep_slimmed', _stage_screening_deep_slim),
    ('sources_meta_slimmed', _stage_sources_meta_slim),
    ('report_capped_3000', _stage_report_cap(3000)),
    ('text_fields_capped_160', _stage_text_cap(160)),
    ('values_capped_100', _stage_value_cap(100)),
    # Phase 2 (last resort only): cap quote length (locator offsets adjusted) and then locator counts.
    ('quotes_capped_480', _stage_quote_cap(480)),
    ('quotes_capped_320', _stage_quote_cap(320)),
    ('quotes_capped_240', _stage_quote_cap(240)),
    ('sources_locators_capped_24', _stage_locators_cap(24)),
    ('quotes_capped_160', _stage_quote_cap(160)),
    ('quotes_capped_120', _stage_quote_cap(120)),
    ('sources_locators_capped_12', _stage_locators_cap(12)),
    ('locator_aux_dropped', _stage_locator_aux_drop),
    ('quotes_capped_80', _stage_quote_cap(80)),
    ('quotes_capped_60', _stage_quote_cap(60)),
    ('sources_locators_capped_6', _stage_locators_cap(6)),
    ('quotes_capped_30', _stage_quote_cap(30)),
    ('sources_locators_capped_3', _stage_locators_cap(3)),
    ('appraisal_evidence_dropped', _stage_appraisal_evidence_drop),
    ('evidence_matrix_quotes_dropped', _stage_matrix_quotes_drop),
    ('report_capped_2500', _stage_report_cap(2500)),
]


def enforce_result_budget(result, max_bytes=None):
    """Deterministically bound the compact JSON size of a result (200KB default). Lossless and secondary-text stages run first; evidence quotes and locators are shortened only as a last resort, and locator offsets stay consistent with shortened quotes."""
    budget = int(max_bytes or RESULT_BUDGET_BYTES)
    initial = json_size(result)
    applied = []
    if initial > budget:
        for name, fn in _BUDGET_STAGES:
            changed = fn(result) or 0
            if changed:
                applied.append(name)
            if json_size(result) <= budget:
                break
    ob = {'budget_bytes': budget, 'initial_bytes': initial, 'trimmed': bool(applied), 'stages_applied': applied}
    result['output_budget'] = ob
    for _ in range(4):
        cur = json_size(result)
        if ob.get('compact_bytes') == cur:
            break
        ob['compact_bytes'] = cur
    if applied:
        log = result.setdefault('change_log', [])
        log.append({'id': 'CH' + str(len(log) + 1).zfill(2), 'type': 'output_budget_trimmed',
                    'detail': 'Result size ' + str(initial) + ' B exceeded the deterministic budget of ' + str(budget)
                              + ' B; trimming stages applied: ' + ', '.join(applied) + '.'})
        for _ in range(4):
            cur = json_size(result)
            if ob.get('compact_bytes') == cur:
                break
            ob['compact_bytes'] = cur
    return result


def norm_key(key):
    return re.sub(r'[^a-z0-9\u4e00-\u9fff]', '', str(key).lower())


def iter_dicts(obj, path=(), depth=0, max_depth=4):
    if depth > max_depth:
        return
    if isinstance(obj, dict):
        yield path, obj
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                yield from iter_dicts(v, path + (str(k),), depth + 1, max_depth)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, dict) and depth < 2:
                yield from iter_dicts(v, path + (str(i),), depth + 1, max_depth)


def iter_lists(obj, path=(), depth=0, max_depth=4):
    if depth > max_depth:
        return
    if isinstance(obj, list):
        yield path, obj
        for i, v in enumerate(obj[:20]):
            if isinstance(v, (dict, list)):
                yield from iter_lists(v, path + (str(i),), depth + 1, max_depth)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                yield from iter_lists(v, path + (str(k),), depth + 1, max_depth)


def sha16(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]


def clean_text(value, keep_newlines=True):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return '; '.join(x for x in (clean_text(i, False) for i in value) if x)
    if isinstance(value, dict):
        for k in ('text', 'value', 'content', 'name', 'title', 'label'):
            if k in value:
                return clean_text(value[k], keep_newlines)
        return ''
    s = str(value).replace('\r\n', '\n').replace('\r', '\n').replace('\u00a0', ' ')
    s = '\n'.join(re.sub(r'[ \t]+', ' ', line).rstrip() for line in s.split('\n'))
    s = re.sub(r'\n{3,}', '\n\n', s)
    if keep_newlines:
        return s.strip()
    return ' '.join(s.split())


def norm_title(s):
    s = unicodedata.normalize('NFKD', clean_text(s, False))
    s = ''.join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = re.sub(r'[^0-9a-z\u4e00-\u9fff]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def norm_doi(s):
    s = clean_text(s, False).lower()
    s = re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*)', '', s)
    return s.strip().rstrip('.')


_DOI_RE = re.compile(r'^10\.\d{4,9}/\S+$')


def valid_doi(s):
    d = norm_doi(s)
    return d if _DOI_RE.match(d) else ''


def parse_year(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if 1800 <= v <= 2100 else None
    m = re.search(r'(?<!\d)(1[89]\d{2}|2[01]\d{2})(?!\d)', clean_text(v, False))
    return int(m.group(1)) if m else None


_LANG = {
    'en': 'en', 'eng': 'en', 'english': 'en', '英文': 'en', '英语': 'en',
    'zh': 'zh', 'zho': 'zh', 'chi': 'zh', 'chinese': 'zh', '中文': 'zh', '汉语': 'zh',
    'de': 'de', 'german': 'de', '德语': 'de',
    'fr': 'fr', 'french': 'fr', '法语': 'fr',
    'es': 'es', 'spanish': 'es', '西班牙语': 'es',
    'ja': 'ja', 'japanese': 'ja', '日语': 'ja',
    'ru': 'ru', 'russian': 'ru', '俄语': 'ru',
    'pt': 'pt', 'portuguese': 'pt', '葡萄牙语': 'pt',
}


def norm_lang(v):
    s = clean_text(v, False).lower().strip()
    if not s:
        return ''
    if s in _LANG:
        return _LANG[s]
    for k, val in _LANG.items():
        if len(k) >= 4 and k in s:
            return val
    return s[:8]


_TYPE = {
    'rct': 'rct', 'randomized controlled trial': 'rct', 'randomised controlled trial': 'rct',
    'randomized trial': 'rct', 'randomised trial': 'rct', '随机对照试验': 'rct', '随机试验': 'rct',
    'cohort': 'cohort', 'cohort study': 'cohort', '队列研究': 'cohort',
    'case-control': 'case_control', 'case control': 'case_control', '病例对照': 'case_control',
    'cross-sectional': 'cross_sectional', 'cross sectional': 'cross_sectional', '横断面': 'cross_sectional',
    'systematic review': 'systematic_review', '系统综述': 'systematic_review',
    'meta-analysis': 'meta_analysis', 'meta analysis': 'meta_analysis', '元分析': 'meta_analysis',
    'review': 'review', '综述': 'review',
    'survey': 'survey', '问卷': 'survey', '问卷调查': 'survey',
    'experiment': 'experiment', 'experimental': 'experiment', '实验': 'experiment',
    'trial': 'trial', '试验': 'trial',
    'protocol': 'protocol', 'study protocol': 'protocol', '研究方案': 'protocol',
    'editorial': 'editorial', 'comment': 'comment', 'letter': 'letter',
    'preprint': 'preprint', '预印本': 'preprint', 'thesis': 'thesis', '学位论文': 'thesis',
    'conference paper': 'conference_paper', 'journal article': 'journal_article', 'article': 'article',
    'original article': 'article', 'research article': 'article', '论文': 'article', '期刊论文': 'article',
    'observational': 'observational', 'observational study': 'observational', '观察性研究': 'observational',
}


def norm_type(v):
    s = clean_text(v, False).lower().strip()
    if not s:
        return ''
    if s in _TYPE:
        return _TYPE[s]
    for k in sorted(_TYPE, key=len, reverse=True):
        if k in s:
            return _TYPE[k]
    return s


def type_matches(rec_type, allowed):
    rt = norm_type(rec_type)
    allowed_norm = [norm_type(a) for a in (allowed or []) if clean_text(a)]
    if not rt or not allowed_norm:
        return None
    if rt in allowed_norm:
        return True
    for a in allowed_norm:
        if a and (a in rt or rt in a):
            return True
    return False


_SENT_END = re.compile(r'[。！？!?]+|[.](?=\s|$)')


def sentences(text):
    text = text or ''
    out = []
    start = 0
    for m in _SENT_END.finditer(text):
        end = m.end()
        raw = text[start:end]
        seg = raw.strip()
        if seg:
            s0 = start + (len(raw) - len(raw.lstrip()))
            out.append({'text': seg, 'start': s0, 'end': s0 + len(seg)})
        start = end
    raw = text[start:]
    seg = raw.strip()
    if seg:
        s0 = start + (len(raw) - len(raw.lstrip()))
        out.append({'text': seg, 'start': s0, 'end': s0 + len(seg)})
    return out


def make_locator(field, index, start, end, text=''):
    base = field + '#s' + str(index + 1)
    if field == 'fulltext' and text:
        base += ':L' + str(text.count('\n', 0, start) + 1)
    return base + '[' + str(start) + ':' + str(end) + ']'


def has_cjk(text):
    s = text or ''
    if not s:
        return False
    cjk = sum(1 for ch in s if '\u4e00' <= ch <= '\u9fff')
    return cjk >= 2 and cjk * 5 >= max(1, len(s.replace(' ', '')))


def first_author(authors):
    a = clean_text(authors, False)
    if not a:
        return ''
    parts = re.split(r'[;,]| and ', a)
    return clean_text(parts[0], False)


TEXT_SUFFIXES = {'.txt', '.md', '.markdown', '.text', '.rst', '.tex', '.json', '.jsonl', '.csv', '.tsv', '.html', '.htm'}
DOC_SUFFIXES = TEXT_SUFFIXES | {'.pdf'}
SKIP_NAMES = {'task.md', 'skill.md', 'readme.md', 'license.txt', 'license', 'submission.md', 'github_url.txt',
              'resources.yaml', 'environment.yaml', 'case.json', 'result.json', 'overrides.json', 'protocol.json',
              'demo_case.json', 'demo_expected.json', 'openai.yaml',
              'report.md', 'protocol.md', 'search_strategy.md', 'comparison.json', 'templates.md',
              'screening_log.csv', 'evidence_matrix.csv', 'quality_appraisal.csv'}
COMMON_SUBDIRS = ('sources', 'source', 'fulltexts', 'full_texts', 'fulltext', 'files', 'materials', 'docs',
                  'documents', 'papers', 'pdfs', 'input')
INPUT_DIRS = ('/input/sources', '/input/source', '/input/fulltexts', '/input/files', '/input/materials',
              '/input/docs', '/input/papers', '/input/pdfs', '/app/work/fulltexts')
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_TEXT_CHARS = 60000


def decode_bytes(data):
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        try:
            return data.decode('utf-16')
        except (UnicodeDecodeError, UnicodeError):
            pass
    for enc in ('utf-8-sig', 'gb18030'):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode('latin-1', 'replace')


def strip_html(text):
    text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', text or '')
    text = re.sub(r'(?s)<[^>]+>', ' ', text)
    return html.unescape(text)


def _decode_text(data):
    return decode_bytes(data)


def _decode_pdf_literal(raw):
    out = bytearray()
    i = 0
    n = len(raw)
    mapping = {b'n': 10, b'r': 13, b't': 9, b'b': 8, b'f': 12, b'(': 40, b')': 41, b'\\': 92}
    while i < n:
        ch = raw[i:i + 1]
        if ch == b'\\':
            i += 1
            if i >= n:
                break
            c = raw[i:i + 1]
            if c.isdigit():
                j = i
                while j < n and j < i + 3 and raw[j:j + 1].isdigit():
                    j += 1
                try:
                    out.append(int(raw[i:j], 8) & 0xFF)
                except ValueError:
                    pass
                i = j
                continue
            if c in mapping:
                out.append(mapping[c])
            elif c in (b'\r', b'\n'):
                if c == b'\r' and raw[i + 1:i + 2] == b'\n':
                    i += 1
            else:
                out.extend(c)
            i += 1
        else:
            out.extend(ch)
            i += 1
    return bytes(out)


def _pdf_stream_text(seg):
    dec = None
    try:
        dec = zlib.decompress(seg)
    except zlib.error:
        try:
            dec = zlib.decompressobj().decompress(seg)
        except zlib.error:
            dec = seg if (b'Tj' in seg or b'TJ' in seg) else None
    if not dec:
        return ''
    chunks = []
    pat = rb'\((?:\\.|[^\\()])*\)\s*Tj|\[(.*?)\]\s*TJ'
    for m in re.finditer(pat, dec, re.S):
        blob = m.group(0)
        if blob.rstrip().endswith(b'TJ'):
            parts = re.findall(rb'\((?:\\.|[^\\()])*\)', blob, re.S)
            chunks.append(b''.join(_decode_pdf_literal(p[1:-1]) for p in parts))
        else:
            pm = re.match(rb'\((.*)\)\s*Tj', blob, re.S)
            if pm:
                chunks.append(_decode_pdf_literal(pm.group(1)))
    return _decode_text(b'\n'.join(chunks))


def _pdf_text_stdlib(path):
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return ''
    texts = []
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', raw, re.S):
        t = _pdf_stream_text(m.group(1))
        if t.strip():
            texts.append(t)
    return '\n'.join(texts)


def _pypdf_text(mod, path):
    reader = mod.PdfReader(str(path))
    return '\n'.join((pg.extract_text() or '') for pg in reader.pages)


def _fitz_text(mod, path):
    doc = mod.open(str(path))
    try:
        return '\n'.join((pg.get_text() or '') for pg in doc)
    finally:
        try:
            doc.close()
        except Exception:
            pass


def _pdfminer_text(mod, path):
    return mod.extract_text(str(path)) or ''


def pdf_text(path):
    """Return (text, method) for a PDF using the first available local extractor."""
    p = Path(path)
    exe = shutil.which('pdftotext')
    if exe:
        for args in ([exe, '-layout', str(p), '-'], [exe, str(p), '-']):
            try:
                cp = subprocess.run(args, capture_output=True, timeout=30)
                if cp.returncode == 0 and cp.stdout.strip():
                    return decode_bytes(cp.stdout), 'pdftotext'
            except (OSError, subprocess.SubprocessError):
                break
    for mod_name, fn in (('pypdf', _pypdf_text), ('PyPDF2', _pypdf_text), ('fitz', _fitz_text), ('pdfminer.high_level', _pdfminer_text)):
        try:
            mod = importlib.import_module(mod_name)
        except Exception:
            continue
        try:
            t = fn(mod, p)
            if t and t.strip():
                return t, mod_name.split('.')[0]
        except Exception:
            continue
    t = _pdf_text_stdlib(p)
    if t.strip():
        return t, 'stdlib_zlib'
    return '', 'unavailable'


def _clean_text_out(txt):
    if not txt:
        return ''
    txt = txt.replace('\r\n', '\n').replace('\r', '\n').replace('\x00', '')
    txt = ''.join(('\n' if ch == '\x0c' else ch) if (ch >= ' ' or ch in '\n\t') else ' ' for ch in txt)
    txt = re.sub(r'[ \t]+\n', '\n', txt)
    txt = re.sub(r'\n{3,}', '\n\n', txt)
    return txt.strip()[:MAX_TEXT_CHARS]


def read_document(path):
    """Read a material file and return (text, method); never raises for unreadable files."""
    p = Path(path)
    try:
        data = p.read_bytes()
    except OSError as e:
        return '', 'error:' + type(e).__name__
    if len(data) > MAX_FILE_BYTES:
        return '', 'error:too_large'
    suf = p.suffix.lower()
    if suf == '.pdf' or data[:5] == b'%PDF-':
        txt, method = pdf_text(p)
        out = _clean_text_out(txt)
        if out:
            return out, method
        return '', ('empty' if method != 'unavailable' else 'unavailable')
    txt = decode_bytes(data)
    if suf in ('.html', '.htm'):
        txt = strip_html(txt)
    elif suf in ('.json', '.jsonl'):
        try:
            obj = json.loads(txt)
            if isinstance(obj, dict):
                for k in ('fulltext', 'full_text', 'text', 'content', 'body', 'article', 'abstract'):
                    v = obj.get(k)
                    if isinstance(v, str) and v.strip():
                        txt = v
                        break
        except ValueError:
            pass
    elif suf in ('.csv', '.tsv'):
        try:
            rows = list(csv.reader(io.StringIO(txt), delimiter='\t' if suf == '.tsv' else ','))
            txt = '\n'.join(' | '.join(c.strip() for c in r if c and c.strip()) for r in rows if any(c and c.strip() for c in r))
        except csv.Error:
            pass
    out = _clean_text_out(txt)
    return (out, 'text') if out else ('', 'empty')


def default_search_dirs(case_dir, extra=None):
    """Directories searched for material files: case dir, common subdirs, /input material dirs and explicit extras."""
    dirs = []
    case_dir = Path(case_dir)
    bases = [case_dir] + [case_dir / s for s in COMMON_SUBDIRS]
    bases += [Path(p) for p in INPUT_DIRS]
    for p in (extra or []):
        if p:
            bases.append(Path(p))
    seen = set()
    for b in bases:
        try:
            key = str(b.resolve()).lower()
        except OSError:
            continue
        if key in seen:
            continue
        seen.add(key)
        try:
            if b.is_dir():
                dirs.append(b)
        except OSError:
            continue
    return dirs


def discover_material_files(case_dir, search_dirs=None, limit=80):
    """List candidate source-material files in deterministic path order (bounded)."""
    roots = [Path(d) for d in (search_dirs if search_dirs is not None else default_search_dirs(case_dir))]
    found = []
    seen = set()
    try:
        case_key = str(Path(case_dir).resolve()).lower()
    except OSError:
        case_key = ''
    for root in roots:
        try:
            if not root.is_dir():
                continue
            entries = sorted(root.rglob('*')) if str(root.resolve()).lower() == case_key else sorted(root.iterdir())
        except OSError:
            continue
        for p in entries:
            if len(found) >= limit:
                return found
            try:
                if not p.is_file():
                    continue
            except OSError:
                continue
            name = p.name.lower()
            if p.suffix.lower() not in DOC_SUFFIXES or name in SKIP_NAMES or name.startswith('.') or name.startswith('~$'):
                continue
            parts_low = [x.lower() for x in p.parts]
            if 'scripts' in parts_low or '__pycache__' in parts_low or '.git' in parts_low:
                continue
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            if sz <= 0 or sz > MAX_FILE_BYTES:
                continue
            key = str(p.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            found.append(p)
    return found


_STOP = set('with from that this these those study studies review systematic effect effects impact impacts influence association between among using used into over under after before during about evidence research literature what which whether does their there where when'.split())


def _id_tokens(rec):
    toks = []
    for k in ('id', 'source_id', 'record_id', 'ref', 'ref_key', 'key', 'uid', 'doc_id', 'document_id', 'label', 'code'):
        v = rec.get(k)
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            s = re.sub(r'[^a-z0-9]+', '', str(v).lower())
            if len(s) >= 2 and s not in toks:
                toks.append(s)
    return toks


def _stem_tokens(stem):
    return set(re.findall(r'[a-z0-9]+', stem.lower()))


def match_material_file(rec, files):
    """Match a record to a discovered material file by id token, DOI or title words in the file name."""
    if not files:
        return None
    toks = _id_tokens(rec)
    doi = re.sub(r'[^a-z0-9]+', '', str(rec.get('doi') or '').lower())
    title = str(rec.get('title') or '')
    words = [w for w in re.findall(r'[a-z0-9]{4,}', title.lower()) if w not in _STOP]
    cjk = re.findall(r'[\u4e00-\u9fff]{4,}', title)
    best = None
    for p in files:
        stem = p.stem
        low = stem.lower()
        stoks = _stem_tokens(stem)
        flat = re.sub(r'[^a-z0-9]+', '', low)
        score = 0
        for t in toks:
            if t in stoks:
                score += 6
            elif len(t) >= 3 and t in flat:
                score += 3
        if doi and len(doi) >= 6 and (doi in flat or doi[-8:] in flat):
            score += 5
        if words:
            head = words[:8]
            hit = sum(1 for w in head if w in stoks or w in low)
            if hit >= 3 and hit * 2 >= len(head):
                score += 4
        elif cjk and any(t[:4] in stem for t in cjk):
            score += 4
        if score >= 4 and (best is None or score > best[0]):
            best = (score, p)
    return best[1] if best else None


def materials_summary(files, records_all):
    """Compact deterministic summary of discovered material files and full-text loading outcomes."""
    methods = set()
    for r in records_all:
        for f in r.get('_flags', []):
            for pre in ('fulltext_loaded_from_file:', 'fulltext_auto_matched:'):
                if f.startswith(pre):
                    bits = f.split(':')
                    if len(bits) >= 3 and bits[-1]:
                        methods.add(bits[-1])
    return {'files_discovered': [p.name for p in files],
            'discovered_count': len(files),
            'fulltext_loaded_ids': [r['id'] for r in records_all if r.get('has_fulltext')],
            'extraction_methods': sorted(m for m in methods if m),
            'unreadable_fulltext_ids': [r['id'] for r in records_all if any(f.startswith('fulltext_path_unreadable') for f in r.get('_flags', []))],
            'note': 'Material files are read offline from the case directory, common source subdirectories and /input material folders; no download is attempted.'}
