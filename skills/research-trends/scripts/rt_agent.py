'''Optional agent-authored inputs from the work directory: config, corpus digest, contract overrides, answer.'''
from __future__ import annotations

import hashlib
import json
from pathlib import Path

WORK_DIR = '/app/work'
CONFIG_NAME = 'config.json'
DIGEST_NAME = 'corpus_digest.json'
OVERRIDES_NAME = 'contract_overrides.json'
ANSWER_NAME = 'answer.md'
MAX_JSON_BYTES = 2000000
MAX_ANSWER_CHARS = 60000


def _read_json(path, warnings, label):
    try:
        with open(path, 'rb') as handle:
            raw = handle.read(MAX_JSON_BYTES)
    except OSError:
        warnings.append(label + '_unreadable')
        return None
    try:
        return json.loads(raw.decode('utf-8-sig'))
    except (UnicodeError, ValueError):
        warnings.append(label + '_invalid_json')
        return None


def _pick(explicit, work_dir, name):
    if explicit:
        return Path(explicit)
    return work_dir / name


def load_work_inputs(work_dir=None, digest=None, overrides=None, answer=None):
    '''Collect optional agent-authored files under the work directory (default /app/work).'''
    wd = Path(work_dir) if work_dir else Path(WORK_DIR)
    warnings = []
    out = {
        'work_dir_present': wd.is_dir(),
        'config': None, 'config_found': False,
        'digest_found': False, 'digest_path': None, 'digest_config': None, 'digest_records': [],
        'overrides_found': False, 'overrides': {}, 'override_fields': [],
        'answer_text': None, 'answer_name': None,
        'warnings': warnings,
    }
    cfg_path = _pick(None, wd, CONFIG_NAME)
    if cfg_path.is_file():
        out['config_found'] = True
        data = _read_json(cfg_path, warnings, 'work_config')
        if isinstance(data, dict):
            out['config'] = data
        elif data is not None:
            warnings.append('work_config_not_object')
    dg_path = _pick(digest, wd, DIGEST_NAME)
    digest_data = None
    if dg_path.is_file():
        out['digest_found'] = True
        try:
            out['digest_path'] = str(dg_path.resolve())
        except OSError:
            out['digest_path'] = str(dg_path)
        digest_data = _read_json(dg_path, warnings, 'digest')
    elif digest:
        warnings.append('digest_missing')
    if isinstance(digest_data, list):
        recs = [r for r in digest_data if isinstance(r, dict)]
        if len(recs) != len(digest_data):
            warnings.append('digest_non_object_records_skipped')
        out['digest_records'] = recs
    elif isinstance(digest_data, dict):
        recs = digest_data.get('records')
        if recs is None:
            recs = digest_data.get('source_records')
        if isinstance(recs, list):
            out['digest_records'] = [r for r in recs if isinstance(r, dict)]
        if isinstance(digest_data.get('config'), dict):
            out['digest_config'] = digest_data['config']
    elif digest_data is not None:
        warnings.append('digest_not_object_or_list')
    merged = {}
    if isinstance(digest_data, dict) and isinstance(digest_data.get('contract_fields'), dict):
        for key, val in digest_data['contract_fields'].items():
            if isinstance(key, str) and key.strip() and val not in (None, '', [], {}):
                merged[key.strip()] = val
    ov_path = _pick(overrides, wd, OVERRIDES_NAME)
    if ov_path.is_file():
        out['overrides_found'] = True
        ov_data = _read_json(ov_path, warnings, 'overrides')
        if isinstance(ov_data, dict):
            for key, val in ov_data.items():
                if isinstance(key, str) and key.strip() and val not in (None, '', [], {}):
                    merged[key.strip()] = val
        elif ov_data is not None:
            warnings.append('overrides_not_object')
    elif overrides:
        warnings.append('overrides_missing')
    out['overrides'] = merged
    out['override_fields'] = sorted(merged)
    ans_path = _pick(answer, wd, ANSWER_NAME)
    if ans_path.is_file():
        try:
            text = ans_path.read_text(encoding='utf-8-sig')[:MAX_ANSWER_CHARS].strip()
        except (OSError, UnicodeError):
            warnings.append('answer_unreadable')
            text = ''
        if text:
            out['answer_text'] = text
            out['answer_name'] = ans_path.name
    elif answer:
        warnings.append('answer_missing')
    return out


def merge_config(*sources):
    '''Shallow-merge config dicts; nested dict values are merged key by key.'''
    out = {}
    for src in sources:
        if not isinstance(src, dict):
            continue
        for key, val in src.items():
            if isinstance(val, dict) and isinstance(out.get(key), dict):
                sub = dict(out[key])
                sub.update(val)
                out[key] = sub
            else:
                out[key] = val
    return out


def apply_digest_to_case(case, digest_path, digest_records):
    '''Attach digest records to a shallow copy of the case without mutating the original.'''
    recs = [dict(r) for r in (digest_records or []) if isinstance(r, dict)]
    if not recs:
        return case
    if isinstance(case, list):
        return list(case) + recs
    if isinstance(case, dict) and digest_path:
        out = dict(case)
        cur = out.get('materials')
        items = list(cur) if isinstance(cur, list) else ([cur] if cur not in (None, '', {}) else [])
        ref = str(digest_path)
        if ref not in items:
            items.append(ref)
        out['materials'] = items
        return out
    return case


def build_agent_meta(inputs, cfg_source, result):
    '''Small provenance block describing which agent-authored inputs were used.'''
    if not isinstance(inputs, dict):
        return None
    work_cfg_used = bool(inputs.get('config')) and str(cfg_source).startswith('work_config')
    interesting = (work_cfg_used or inputs.get('digest_found') or inputs.get('overrides_found')
                   or inputs.get('answer_text') or inputs.get('warnings'))
    if not interesting:
        return None
    applied = sorted(c.get('field') for c in (result.get('contract_fields') or [])
                     if isinstance(c, dict) and str(c.get('resolution') or '').startswith('override:'))
    return {
        'config_source': cfg_source,
        'work_config_loaded': work_cfg_used,
        'digest_loaded': bool(inputs.get('digest_found')),
        'n_digest_records': len(inputs.get('digest_records') or []),
        'override_fields_supplied': list(inputs.get('override_fields') or []),
        'override_fields_applied': applied,
        'answer_loaded': bool(inputs.get('answer_text')),
        'warnings': list(inputs.get('warnings') or []),
        'note': 'agent-authored inputs are optional; script-derived quantitative blocks are unchanged and verified separately',
    }


def attach_answer(result, text, name='answer.md'):
    '''Embed the agent-authored synthesis markdown into the result as a separate block.'''
    clean = (text or '').strip()
    if not clean or not isinstance(result, dict):
        return False
    result['answer_synthesis'] = {
        'status': 'agent_authored',
        'source_file': name,
        'n_chars': len(clean),
        'sha256_16': hashlib.sha256(clean.encode('utf-8')).hexdigest()[:16],
        'note': 'agent-authored synthesis written from the provided sources; script-derived blocks are computed and verified separately',
        'text': clean,
    }
    return True
