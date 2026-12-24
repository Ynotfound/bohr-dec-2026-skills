'''Deterministic offline core for deep-research evidence synthesis (stdlib only).'''
from __future__ import annotations
import copy, hashlib, json, re, unicodedata
from pathlib import Path

VERSION = 'research-synthesis/1.1'
RESERVED = ['case_id', 'status', 'research_question', 'output_contract', 'decomposition', 'search_plan',
            'tool_ledger', 'evidence_matrix', 'conflicts', 'synthesis', 'gaps', 'uncertainty', 'verification', 'changes']

class SynthError(Exception):
    '''Readable diagnostic for bad inputs.'''

STOP_EN = set('''a an the of in on for with and or to is are was were be been being by as at from that this these those
 does do did can could how what which why whether compared comparison compare versus vs than more less most between among
 into over under about after before during within without their its it they we our has have had not no patient patients
 adult adults people person study studies evidence result results outcome outcomes treatment effect effects efficacy
 effectiveness improve improves improved improving reduce reduces reduced reducing increase increases increased show shows
 showed find finds found report reports reported use used using may might also such other others condition conditions
 disease diseases marker markers level levels status long short term healthy general'''.split())
STOP_ZH = set('的在与和及对其能为是有可被把将等了吗呢')
STOP_BIGRAMS = {'成人', '患者', '研究', '证据', '效果', '能否', '是否', '如何', '什么', '哪些', '相比', '比较',
                '降低', '增加', '改善', '有效', '限制', '空白', '机制', '安全', '边界'}

CONCEPTS = {
    'hba1c': ['glycated hemoglobin', 'glycated haemoglobin', 'hba1c', '糖化血红蛋白', '血糖'],
    'weight': ['body weight', 'weight loss', 'bmi', '体重'],
    'inflammation': ['inflammatory markers', 'inflammation', '炎症'],
    'remission': ['remission', '缓解'],
    'mortality': ['mortality', 'death', '死亡'],
    'response': ['response rate', 'response', '应答'],
    'fasting': ['intermittent fasting', 'time-restricted eating', 'alternate-day fasting', 'fasting', '间歇性禁食', '轻断食', '禁食'],
    'calorie': ['continuous energy restriction', 'calorie restriction', 'caloric restriction', 'energy restriction', '热量限制'],
    'diabetes': ['type 2 diabetes', 'type 2 diabetic', 'diabetes', '糖尿病'],
    'insulin': ['insulin sensitivity', 'insulin resistance', 'insulin', '胰岛素'],
    'safety': ['adverse events', 'adverse event', 'hypoglycemia', 'hypoglycaemia', 'dizziness', 'safety', '安全性', '不良反应', '低血糖'],
    'placebo': ['placebo', '安慰剂'],
    'mechanism': ['mechanism', 'mechanisms', 'mediate', 'mediates', 'mediated', 'attributed to', 'pathway', 'pathways', 'via', '机制', '介导', '通路'],
    'gap': ['remain unknown', 'remains unknown', 'not known', 'unclear', 'future research', 'further studies', 'further research', 'limitations', 'limitation', 'research gap', 'unknown', 'limit', '空白', '尚不明确', '未知', '未来研究', '局限'],
    'comparison': ['compared with', 'compared to', 'compared', 'versus', 'vs', 'than', '相比', '比较'],
    'noeffect': ['no significant difference', 'no significant', 'not significant', 'no difference', 'no benefit', 'ineffective', 'not superior', 'similar', '无显著差异', '无差异', '无效'],
    'effect': ['greater reduction', 'effects', 'effect', 'reduced', 'reduction', 'improved', 'improves', 'improvement', 'effective', 'efficacy', 'non-inferior', 'superior', 'modest', 'benefit', 'lower', 'better', 'larger', 'greater', '改善', '降低', '有效'],
    'quantity': ['weighted mean difference', 'mean difference', 'risk ratio', 'odds ratio', 'hazard ratio', '95% ci', 'confidence interval', 'p <', 'p =', 'n =', '%'],
    'boundary': ['older adults', 'shorter than', 'longer than', 'subgroups', 'subgroup', 'boundary', 'adherence', 'duration', '边界', '亚组', '老年人', '依从性'],
}
ENTITY_CONCEPTS = {'hba1c', 'weight', 'inflammation', 'remission', 'mortality', 'response', 'fasting',
                   'calorie', 'diabetes', 'insulin', 'safety', 'placebo'}
OUTCOME_FAMILIES = {
    'hba1c': ['glycated hemoglobin', 'glycated haemoglobin', 'hba1c', '糖化血红蛋白', '血糖'],
    'weight': ['body weight', 'weight loss', 'bmi', '体重'],
    'inflammation': ['inflammatory markers', 'inflammation', '炎症'],
    'remission': ['remission', '缓解'],
    'mortality': ['mortality', 'death', '死亡'],
    'response': ['response rate', 'response', '应答'],
}
TEXT_KEYS = ['text', 'abstract', 'content', 'passage', 'excerpt', 'snippet', 'summary', 'body', 'fulltext']


def norm_text(s):
    if s is None:
        return ''
    s = unicodedata.normalize('NFKC', str(s))
    return s.replace('\r\n', '\n').replace('\r', '\n')


def load_json(path):
    p = Path(path)
    try:
        raw = p.read_text('utf8')
    except FileNotFoundError:
        raise SynthError(f'input file not found: {p.name}')
    except OSError as e:
        raise SynthError(f'input file cannot be read: {p.name}: {e.strerror or type(e).__name__}')
    except UnicodeDecodeError as e:
        raise SynthError(f'input file is not valid UTF-8: {p.name}: {e.reason}')
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise SynthError(f'input is not valid JSON: {p.name}: line {e.lineno} col {e.colno}: {e.msg}')


def dump_json(obj, path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')


def first_key(d, keys):
    for k in keys:
        if k in d and d[k] not in (None, ''):
            return k, d[k]
    return None, None


def first_val(d, keys):
    for k in keys:
        if k in d and d[k] not in (None, ''):
            return d[k]
    return None


def _dup_norm(text):
    s = unicodedata.normalize('NFKC', str(text or '')).lower()
    return re.sub(r'\s+', ' ', s).strip()


def _dup_title_key(title):
    s = unicodedata.normalize('NFKC', str(title or '')).lower()
    s = re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', s)
    return s if len(s) >= 12 else ''


def source_dup_keys(src):
    '''Identity keys for duplicate detection: identifiers, title+year, normalized full text.'''
    keys = []
    meta = {}
    for k, v in (src.get('meta') or {}).items():
        meta[str(k).lower()] = v
    for f in ('doi', 'pmid', 'pmcid', 'arxiv', 'arxiv_id'):
        val = meta.get(f)
        if val in (None, '') or isinstance(val, bool):
            continue
        sval = str(val).strip().lower()
        name = f
        if f == 'doi':
            sval = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', sval).strip()
        elif f in ('arxiv', 'arxiv_id'):
            sval = re.sub(r'^arxiv:\s*', '', sval).strip()
            name = 'arxiv'
        if sval:
            keys.append(name + ':' + sval)
    tkey = _dup_title_key(src.get('title'))
    if tkey:
        yr = src.get('year')
        keys.append('title:' + tkey + ':' + (str(yr) if yr is not None else 'na'))
    text = _dup_norm('\n'.join(seg.get('text') or '' for seg in src.get('segments') or []))
    if len(text) >= 120:
        keys.append('text:' + hashlib.sha256(text.encode('utf8')).hexdigest()[:16])
    return keys


def deduplicate_sources(sources):
    '''Keep the first occurrence of each record; later duplicates are listed, never dropped silently.'''
    kept, dups, first_by_key = [], [], {}
    for src in sources:
        keys = source_dup_keys(src)
        hit = None
        for key in keys:
            if key in first_by_key:
                hit = (key, first_by_key[key])
                break
        if hit is None:
            kept.append(src)
            for key in keys:
                first_by_key.setdefault(key, src)
            continue
        key, first = hit
        dups.append({'source_id': src['source_id'], 'orig_id': src.get('orig_id'), 'title': src.get('title', ''),
                     'year': src.get('year'), 'duplicate_of': first['source_id'],
                     'duplicate_of_orig_id': first.get('orig_id'), 'matched_on': key.split(':', 1)[0],
                     'segment_ids': [seg['segment_id'] for seg in src.get('segments', [])]})
    return kept, dups


def parse_year(item):
    for k in ['year', 'pub_year', 'publication_year', 'publicationYear', 'date']:
        v = item.get(k)
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, (int, float)) and 1500 <= int(v) <= 2100:
            return int(v)
        m = re.search(r'(19|20)\d{2}', str(v))
        if m:
            return int(m.group(0))
    return None


def concept_matches(text):
    low = norm_text(text).lower()
    masked = low
    hits = []
    for cid, forms in CONCEPTS.items():
        best = None
        for surf in sorted(forms, key=len, reverse=True):
            if re.search(r'[a-z0-9]', surf):
                pat = r'(?<![a-z0-9])' + re.escape(surf) + r'(?![a-z0-9])'
            else:
                pat = re.escape(surf)
            m = re.search(pat, low)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), pat)
            if m:
                masked = re.sub(pat, lambda mm: ' ' * (mm.end() - mm.start()), masked)
        if best is not None:
            hits.append((best[0], cid))
    hits.sort(key=lambda x: x[0])
    return [cid for _, cid in hits], masked


def leftover_tokens(masked):
    toks = []
    for m in re.finditer(r'[a-z][a-z0-9\-]{1,}|[\u4e00-\u9fff]+', masked.lower()):
        w = m.group(0)
        if re.match(r'[\u4e00-\u9fff]', w):
            for i in range(len(w) - 1):
                bg = w[i:i + 2]
                if bg in STOP_BIGRAMS or w[i] in STOP_ZH or w[i + 1] in STOP_ZH:
                    continue
                toks.append(bg)
        else:
            if w in STOP_EN or w.isdigit():
                continue
            toks.append(w)
    out = []
    for t in toks:
        if t not in out:
            out.append(t)
    return out


def parse_time_range(case, question):
    for k in ['time_range', 'year_range', 'time_window', 'years']:
        v = case.get(k)
        lo = hi = None
        if isinstance(v, (list, tuple)) and len(v) == 2:
            try:
                lo, hi = int(v[0]), int(v[1])
            except (TypeError, ValueError):
                lo = hi = None
        elif isinstance(v, dict):
            try:
                lo = int(v.get('from', v.get('start'))) if v.get('from', v.get('start')) is not None else None
                hi = int(v.get('to', v.get('end'))) if v.get('to', v.get('end')) is not None else None
            except (TypeError, ValueError):
                lo = hi = None
        if lo is not None or hi is not None:
            return [lo, hi]
    m = re.search(r'\b(19\d{2}|20\d{2})\s*(?:-|–|to|至|到)\s*(19\d{2}|20\d{2})\b', question)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return [min(a, b), max(a, b)]
    m = re.search(r'(?:since|after|from)\s+(19\d{2}|20\d{2})', question, re.I)
    if m:
        return [int(m.group(1)), None]
    return [None, None]


def _deep_find_items(obj, depth=0):
    if depth > 3 or not isinstance(obj, dict):
        return None
    for v in obj.values():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v[:3]) and any(any(t in x for t in TEXT_KEYS) for x in v[:3]):
            return v
    for v in obj.values():
        if isinstance(v, dict):
            got = _deep_find_items(v, depth + 1)
            if got is not None:
                return got
    return None


def normalize_case(case, label='case'):
    if not isinstance(case, dict):
        raise SynthError('case must be a JSON object with a question and sources')
    changes, assumptions = [], []
    _, cid = first_key(case, ['case_id', 'caseId', 'id', 'challenge_id', 'slug', 'record_id'])
    case_id = str(cid) if cid is not None else 'unknown'
    if cid is None:
        changes.append({'step': 'load', 'note': 'case_id missing; recorded as unknown'})
    _, q = first_key(case, ['question', 'research_question', 'researchQuestion', 'query', 'topic', 'prompt', 'goal', 'task', 'title'])
    question = norm_text('' if q is None else q).strip()
    title = norm_text(case.get('title', '') or '')
    raw_items, used_key = None, None
    for key in ['sources', 'records', 'documents', 'papers', 'corpus', 'materials', 'literature', 'items', 'passages']:
        if isinstance(case.get(key), list):
            raw_items, used_key = case[key], key
            break
    if raw_items is None:
        raw_items = _deep_find_items(case) or []
        used_key = 'nested'
    if used_key not in ('sources', None):
        changes.append({'step': 'load', 'note': f'source list read from alias key: {used_key}'})
    sources, failed = [], []
    for idx, item in enumerate(raw_items, 1):
        sid = f'S{idx}'
        if not isinstance(item, dict):
            failed.append({'source_id': sid, 'orig_id': None, 'title': '', 'status': 'failed', 'reason': 'non_object_source_record'})
            continue
        orig = None
        for kk in ['id', 'source_id', 'doc_id', 'paper_id', 'record_id', 'doi', 'title']:
            if item.get(kk) not in (None, ''):
                orig = str(item[kk])
                break
        title_i = norm_text(item.get('title', '') or '')
        year = parse_year(item)
        design = first_val(item, ['study_design', 'design', 'study_type', 'type'])
        population = first_val(item, ['population', 'scope', 'group'])
        meta = {kk: vv for kk, vv in item.items() if kk not in TEXT_KEYS + ['segments', 'passages'] and isinstance(vv, (str, int, float, bool))}
        status_raw = str(item.get('status', '') or '').lower()
        err = str(item.get('error', '') or '')
        segs = []
        raw_segs = item.get('segments') or item.get('passages')
        base_loc = {'source_orig_id': orig}
        for lk in ['page', 'section', 'paragraph', 'para', 'line', 'figure', 'table']:
            if item.get(lk) not in (None, ''):
                base_loc[lk] = item[lk]
        if isinstance(raw_segs, list) and raw_segs:
            for j, seg in enumerate(raw_segs, 1):
                if isinstance(seg, str):
                    seg = {'text': seg}
                if not isinstance(seg, dict):
                    continue
                txt = norm_text(first_val(seg, TEXT_KEYS) or '')
                loc = dict(base_loc)
                if seg.get('id') not in (None, ''):
                    loc['segment_orig_id'] = str(seg.get('id'))
                for lk in ['page', 'section', 'paragraph', 'para', 'line', 'figure', 'table']:
                    if seg.get(lk) not in (None, ''):
                        loc[lk] = seg[lk]
                segs.append({'segment_id': f'{sid}P{j}', 'text': txt, 'locator': loc})
        else:
            txt = norm_text(first_val(item, TEXT_KEYS) or '')
            segs.append({'segment_id': f'{sid}P1', 'text': txt, 'locator': base_loc})
        ok_text = any(s['text'].strip() for s in segs)
        marked_bad = status_raw in {'error', 'failed', 'fail', 'unavailable', 'missing'} or item.get('retrieved') is False
        if marked_bad or not ok_text:
            reason = err or (('status_' + status_raw) if marked_bad and status_raw not in ('ok', 'success') else 'empty_text')
            failed.append({'source_id': sid, 'orig_id': orig, 'title': title_i, 'status': 'failed', 'reason': reason})
            changes.append({'step': 'load', 'note': f'{sid} unusable source logged as failed: {reason}'})
            continue
        sources.append({'source_id': sid, 'orig_id': orig, 'title': title_i, 'year': year, 'design': design,
                        'source_type': design, 'population': population, 'meta': meta, 'segments': segs})
    sources, duplicates = deduplicate_sources(sources)
    for d in duplicates:
        changes.append({'step': 'load', 'note': f"{d['source_id']} is a duplicate of {d['duplicate_of']} (matched_on={d['matched_on']}); counted once"})
    rules = {'include': [], 'exclude': [], 'text_notes': []}
    for keys, bucket in [(['inclusion_criteria', 'inclusion', 'include_rules', 'inclusionRules'], 'include'),
                         (['exclusion_criteria', 'exclusion', 'exclude_rules', 'exclusionRules'], 'exclude')]:
        for kk in keys:
            val = case.get(kk)
            if isinstance(val, list):
                for it in val:
                    if isinstance(it, dict) and it.get('field') and it.get('op'):
                        r = dict(it)
                        r.setdefault('id', f"{bucket[0].upper()}{len(rules[bucket]) + 1}")
                        rules[bucket].append(r)
                    elif isinstance(it, dict) and (it.get('text') or it.get('description')):
                        rules['text_notes'].append(str(it.get('text') or it.get('description')))
                    elif isinstance(it, str) and it.strip():
                        rules['text_notes'].append(it.strip())
                break
            if isinstance(val, str) and val.strip():
                rules['text_notes'].append(val.strip())
                break
    tr = parse_time_range(case, question)
    if tr == [None, None]:
        assumptions.append('no time range stated in case or question; no year limit applied')
    contract = case.get('output_contract', case.get('contract'))
    cfg = dict(case.get('config') or {}) if isinstance(case.get('config'), dict) else {}
    raw_log = None
    for k in ['tool_log', 'tool_calls', 'retrieval_log', 'logs', 'steps']:
        if isinstance(case.get(k), list):
            raw_log = case[k]
            break
    return {'case_id': case_id, 'question': question, 'title': title, 'label': label, 'sources': sources,
            'failed_sources': failed, 'duplicates': duplicates, 'rules': rules, 'time_range': tr, 'contract': contract,
            'config': cfg, 'raw_log': raw_log, 'changes': changes, 'assumptions': assumptions}


def apply_contract(result, contract):
    required, missing, entries = [], [], {}
    if contract is None:
        return required, missing
    result['output_contract'] = copy.deepcopy(contract)
    if isinstance(contract, dict):
        for k, v in contract.items():
            if k in ('required', 'required_fields', 'fields') and isinstance(v, list) and all(isinstance(x, str) for x in v):
                required.extend(v)
            else:
                entries[k] = v
    elif isinstance(contract, list):
        required = [x for x in contract if isinstance(x, str)]
    supplied = set(entries) | set(RESERVED)
    for k, v in entries.items():
        if k in RESERVED or k == 'output_contract':
            result['contract_' + k] = copy.deepcopy(v)
        else:
            result[k] = copy.deepcopy(v)
    for name in required:
        if name in supplied:
            continue
        missing.append(name)
        if name in RESERVED or name == 'output_contract':
            continue
        result[name] = None
    return required, missing


def parse_features(question):
    low = question.lower()
    concepts, masked = concept_matches(question)
    comp = re.search(r'compared with|compared to|versus|\bvs\.?\b|相比|比较|优于', low)
    mech = bool(re.search(r'mechanism|mechanisms|how does|pathway|机制', low)) or ('mechanism' in concepts)
    evid = re.findall(r'rct|randomi[sz]ed|meta-analysis|meta analysis|systematic review|cohort|case-control|随机对照|荟萃|meta分析|系统综述|定量|机制', low)
    return {'concepts': concepts, 'leftover': leftover_tokens(masked), 'comparison': bool(comp),
            'comparison_text': comp.group(0) if comp else None, 'mechanism': mech,
            'evidence_terms': sorted(set(evid)), 'masked_length': len(masked)}


def build_focus(features):
    focus = [('concept', c) for c in features['concepts'] if c in ENTITY_CONCEPTS][:4]
    for w in features['leftover']:
        if len(focus) >= 4:
            break
        focus.append(('word', w))
    return focus


def format_time_range(tr):
    lo, hi = tr if tr else (None, None)
    if lo is not None and hi is not None:
        return f'{lo}-{hi}年'
    if lo is not None:
        return f'{lo}年以来'
    if hi is not None:
        return f'{hi}年以前'
    return '未限定时间范围'


def build_terms(dim, focus, features, leftover):
    def mk(kind, name, focus_term=False):
        t = {'kind': kind, 'term': name}
        if focus_term:
            t['focus'] = True
        return t
    f = [mk(k, v, True) for k, v in focus]
    rule = {'all_of': [], 'any_of': [], 'need_focus': False, 'min_ratio': None}
    if dim == 'scope':
        terms = f[:4] or [mk('word', w) for w in leftover[:3]]
        rule['min_ratio'] = 0.5
    elif dim == 'mechanism':
        if features['mechanism']:
            terms = [mk('concept', 'mechanism')] + f[:1]
            rule['all_of'] = [mk('concept', 'mechanism')]
        elif features['comparison']:
            terms = [mk('concept', 'comparison'), mk('concept', 'effect')] + f[:1]
            rule['all_of'] = [mk('concept', 'comparison')]
        else:
            terms = [mk('concept', 'effect')] + f[:2]
            rule['all_of'] = [mk('concept', 'effect')]
    elif dim == 'effect':
        terms = [mk('concept', 'effect'), mk('concept', 'quantity')] + f[:1]
        rule['any_of'] = [mk('concept', 'effect'), mk('concept', 'quantity')]
        rule['need_focus'] = True
    elif dim == 'conflict':
        terms = [mk('concept', 'boundary'), mk('concept', 'noeffect')]
        rule['any_of'] = [mk('concept', 'boundary'), mk('concept', 'noeffect')]
    else:
        terms = [mk('concept', 'gap')] + f[:1]
        rule['all_of'] = [mk('concept', 'gap')]
    if not terms:
        terms = [mk('word', w) for w in leftover[:3]]
        rule = {'all_of': [], 'any_of': [], 'need_focus': False, 'min_ratio': 0.5}
    out = []
    for t in terms:
        if all((t['kind'], t['term']) != (o['kind'], o['term']) for o in out):
            out.append(t)
    return out, rule


def render_term(term):
    if term['kind'] == 'concept':
        forms = CONCEPTS.get(term['term'], [term['term']])[:3]
        return '(' + ' OR '.join('"' + x + '"' for x in forms) + ')'
    return '"' + term['term'] + '"'


def render_query(terms):
    return ' AND '.join(render_term(t) for t in terms) if terms else '(no terms)'


def decompose(nc):
    q = nc['question']
    f = nc['features']
    focus = build_focus(f)
    tr = nc['time_range']
    t_text = format_time_range(tr)
    q_one = (q.split('?')[0].split('？')[0].strip() or q.strip())
    short = q_one if len(q_one) <= 72 else q_one[:72] + '…'
    spec = [
        ('scope', '研究范围与总体证据', f'在{t_text}内，围绕「{short}」有哪些直接证据？', [], 1),
        ('mechanism', '机制、方法或比较关系', (f'「{short}」的作用机制是什么？' if f['mechanism'] else f'「{short}」在方法或比较关系上的证据是什么？'), ['SQ1'], 2),
        ('effect', '定量效果与证据强度', f'「{short}」的效果大小、显著性与样本量等定量证据是什么？', ['SQ1'], 2),
        ('conflict', '冲突证据与边界条件', '是否存在相反结果、无显著差异或适用人群、疗程等边界条件？', ['SQ2', 'SQ3'], 3),
        ('gap', '局限与研究空白', '材料明确指出的未知、局限与未来研究方向是什么？', ['SQ2', 'SQ3', 'SQ4'], 4),
    ]
    needed = {'scope': '至少 2 条独立来源覆盖研究范围与时间窗',
              'mechanism': '机制、方法或比较关系的直接陈述',
              'effect': '含效应量、置信区间、样本量或显著性的定量证据',
              'conflict': '相反方向、无显著差异或边界条件证据',
              'gap': '材料明确陈述的局限、未知或未来方向'}
    max_cand = int(nc['config'].get('max_candidates', 120))
    sqs = []
    for i, (dim, zh, text, deps, pri) in enumerate(spec, 1):
        terms, rule = build_terms(dim, focus, f, f['leftover'])
        sqs.append({'sub_question_id': f'SQ{i}', 'dimension': dim, 'dimension_zh': zh, 'question': text,
                    'depends_on': deps, 'priority': pri,
                    'terms': terms, 'rule': rule,
                    'evidence_needed': needed[dim],
                    'stop_condition': f'纳入 ≥2 条独立来源，或筛完本层全部候选（预算 {max_cand} 句）'})
    slots = {'object': short, 'time_range': tr, 'comparison': f['comparison_text'],
             'mechanism_question': f['mechanism'], 'evidence_requirement': f['evidence_terms'],
             'focus_terms': [t for _, t in focus]}
    return {'slots': slots, 'sub_questions': sqs, 'assumptions': list(nc['assumptions'])}


def plan_searches(nc, decomposition):
    sqs = decomposition['sub_questions']
    by_id = {s['sub_question_id']: s for s in sqs}
    max_cand = int(nc['config'].get('max_candidates', 120))
    queries = []
    for sq in sqs:
        q = {'query_id': f'Q{len(queries) + 1}', 'sub_question_id': sq['sub_question_id'], 'terms': sq['terms'],
             'query': render_query(sq['terms']), 'status': 'planned', 'dedup_of': None}
        qkeys = {(t['kind'], t['term']) for t in sq['terms']}
        for prev in queries:
            pkeys = {(t['kind'], t['term']) for t in prev['terms']}
            if qkeys and (qkeys == pkeys or qkeys < pkeys):
                q['status'] = 'deduplicated'
                q['dedup_of'] = prev['query_id']
                break
        queries.append(q)
    layer = {}

    def lay(sid):
        if sid in layer:
            return layer[sid]
        deps = [d for d in by_id[sid]['depends_on'] if d in by_id]
        layer[sid] = 0 if not deps else 1 + max(lay(d) for d in deps)
        return layer[sid]

    for sid in by_id:
        lay(sid)
    n_waves = max(layer.values()) + 1 if layer else 0
    waves = []
    for w in range(n_waves):
        sids = [s['sub_question_id'] for s in sqs if layer[s['sub_question_id']] == w]
        qids = [q['query_id'] for q in queries if q['sub_question_id'] in sids and q['status'] == 'planned']
        waves.append({'wave': w + 1, 'sub_question_ids': sids, 'queries': qids, 'parallel': len(sids) > 1,
                      'mode': 'parallel' if len(sids) > 1 else 'sequential',
                      'stop_condition': f'本层每个子问题纳入 ≥2 条独立来源，或候选句达到预算 {max_cand}'})
    planned = [q for q in queries if q['status'] == 'planned']
    plan = {'queries': queries, 'waves': waves, 'deduplicated_queries': len(queries) - len(planned),
            'dependency_edges': sum(len([d for d in s['depends_on'] if d in by_id]) for s in sqs),
            'text_criteria_notes': nc['rules']['text_notes'],
            'budget': {'max_model_requests': 64, 'max_seconds': 900, 'max_candidates': max_cand,
                       'planned_search_calls': len(planned)},
            'stop_rules': ['per-sub-question saturation at 2 independent sources',
                           'corpus exhausted for the wave',
                           'candidate budget reached: raise max_candidates only with explicit reason']}
    return plan


def split_sentences(text):
    out = []
    base = 0
    for line in text.split('\n'):
        for m in re.finditer(r'.+?(?:[.!?。！？]+(?=\s|$)|$)', line):
            s, e = base + m.start(), base + m.end()
            while s < e and text[s].isspace():
                s += 1
            while e > s and text[e - 1].isspace():
                e -= 1
            if e > s and text[s:e].strip(' .,;:!?。！？；：'):
                out.append((s, e, text[s:e]))
        base += len(line) + 1
    return out


def sentence_features(text):
    concepts, _ = concept_matches(text)
    low = text.lower()
    words = set(re.findall(r'[a-z][a-z0-9\-]+', low))
    for run in re.findall(r'[\u4e00-\u9fff]+', low):
        words.add(run)
        for i in range(len(run) - 1):
            words.add(run[i:i + 2])
    return {'concepts': set(concepts), 'words': words}


def term_match(info, term):
    if term['kind'] == 'concept':
        return term['term'] in info['concepts']
    return term['term'] in info['words']


LOWER_IS_BETTER = {'hba1c', 'weight', 'inflammation', 'mortality'}
KNOWN_NEG = ['no significant difference', 'no significant', 'not significant', 'no difference', 'no benefit',
             'ineffective', 'not superior', 'similar', '无显著差异', '无差异', '无效']
KNOWN_POS = ['greater reduction', 'non-inferior', 'superior', 'greater', 'larger', 'reduced', 'reduction',
             'improved', 'improves', 'improvement', 'effective', 'benefit', 'lower', 'better', '改善', '降低', '有效']
NOEFFECT_CUES = KNOWN_NEG + ['no effect', 'no effects', 'no improvement', 'no change', 'no significant effect',
                             'no significant change', 'no significant improvement', 'no significant benefit', 'no advantage',
                             'did not improve', 'did not increase', 'did not reduce', 'did not decrease', 'did not differ',
                             'did not change', 'did not affect', 'failed to improve', 'failed to reduce', 'failed to show',
                             'not improve', 'not improved', 'not increase', 'not reduced', 'not associated', 'non-significant',
                             'nonsignificant', 'unchanged', 'comparable', 'equivalent', 'no different', 'not different',
                             '无明显差异', '无统计学差异', '无改善', '未见改善', '无显著改善']
GOOD_CUES = ['improved', 'improves', 'improve', 'improving', 'improvement', 'improvements', 'better', 'superior', 'non-inferior',
             'effective', 'efficacy', 'benefit', 'benefits', 'beneficial', '改善', '有效']
UP_CUES = ['increased', 'increase', 'increases', 'increasing', 'higher', 'elevated', 'elevates', 'boosted', 'boosts', 'boost',
           'promoted', 'promotes', 'promotion', 'gained', 'gains', 'extended', 'prolonged', 'raised', 'raises', 'enhanced',
           'enhances', 'enhance', 'enhancing', '提高', '增加', '升高', '增强', '提升', '延长']
DOWN_CUES = ['reduced', 'reduces', 'reduce', 'reducing', 'reduction', 'reductions', 'decreased', 'decreases', 'decrease',
             'decreasing', 'lower', 'lowered', 'lowers', 'lowering', 'smaller', 'declined', 'declines', 'decline', 'attenuated',
             'curbed', 'suppressed', 'inhibited', 'shortened', 'cut', '降低', '减少', '下降', '缩短']
UP_BIGRAMS = ['greater increase', 'larger increase', 'greater rise', 'greater gain', 'greater elevation', 'higher increase']
DOWN_BIGRAMS = ['greater reduction', 'larger reduction', 'greater decrease', 'larger decrease', 'greater decline',
                'greater drop', 'greater fall', 'greater loss', 'greater lowering']


def _cue_pat(cue):
    if re.search(r'[a-z]', cue):
        return re.compile(r'(?<![a-z])' + re.escape(cue) + r'(?![a-z])')
    return re.compile(re.escape(cue))


def _cue_pats(cues):
    return [_cue_pat(c) for c in cues]


NOEFFECT_PATS = _cue_pats(NOEFFECT_CUES)
KNOWN_NEG_PATS = _cue_pats(KNOWN_NEG)
KNOWN_POS_PATS = _cue_pats(KNOWN_POS)
GOOD_PATS = _cue_pats(GOOD_CUES)
UP_PATS = _cue_pats(UP_CUES) + _cue_pats(UP_BIGRAMS)
DOWN_PATS = _cue_pats(DOWN_CUES) + _cue_pats(DOWN_BIGRAMS)

_GEN_VERBS = (r'(?:increased|increases|increase|increasing|reduced|reduces|reduce|reducing|decreased|decreases|decrease|decreasing|'
              r'improved|improves|improve|improving|enhanced|enhances|enhance|enhancing|boosted|boosts|boost|lowered|lowers|lower|'
              r'lowering|elevated|promoted|promotes|extended|prolonged|raised|declined|declines|decline|attenuated|suppressed|'
              r'inhibited|shortened|cut|affected|affects|affect|changed|changes|change|altered|alters|alter|modulated|modulates|'
              r'modulate|impacted|impacts|impact|influenced|influences|influence|lifted|lifts|doubled|doubles|halved|halves)')
_GEN_COMP = r'(?:higher|greater|larger|lower|reduced|increased|improved|enhanced|diminished|decreased|elevated)'
_GEN_NOUNS = (r'(?:effects?|impacts?|influences?|outcomes?|differences?|changes?|improvements?|increases?|reductions?|decreases?|'
              r'benefits?|gains?|advantages?)')
_GEN_PREPS = r'(?:on|in|of|for|to)'
_GEN_PREP_STOP = r'(?:in|on|of|for|to|than|by|at|with|among|between|across|during|after|before|from|versus|vs)'
_GEN_PHRASE = r'([a-z][a-z0-9\-]*(?: [a-z0-9][a-z0-9\-]*){0,5})'
_GEN_PRE_PHRASE = r'([a-z][a-z0-9\-]*(?: [a-z][a-z0-9\-]*){0,5}?)'
_GEN_ADJ = r'(?:comparable|similar|equivalent|unchanged|identical)'
_GEN_COPULA = r'(?:comparable|similar|equivalent|unchanged|no\s+different|not\s+different|not\s+significantly\s+different)'
_GEN_NO_PREFIX = (r'\bno\s+(?:significant\s+|clear\s+|apparent\s+|sizable\s+|meaningful\s+|detectable\s+|observable\s+|'
                  r'statistically\s+significant\s+)*' + _GEN_NOUNS)
GEN_PATTERNS = [
    re.compile(_GEN_VERBS + r'\s+' + _GEN_PHRASE),
    re.compile(_GEN_COMP + r'\s+(?!' + _GEN_PREP_STOP + r'\b)' + _GEN_PHRASE),
    re.compile(_GEN_NOUNS + r'\s+' + _GEN_PREPS + r'\s+' + _GEN_PHRASE),
    re.compile(_GEN_NO_PREFIX + r'\s+' + _GEN_PREPS + r'\s+' + _GEN_PHRASE),
    re.compile(_GEN_ADJ + r'\s+(?!(?:to|in|on|of|for|at|with|among|between|across|during|after|before|from|than|by|versus|vs)\b)' + _GEN_PHRASE),
    re.compile(_GEN_PRE_PHRASE + r'\s+(?:was|were|is|are|remained|stayed)\s+' + _GEN_COPULA + r'\b'),
]
_GEN_STOP = set(STOP_EN) | {'via', 'through', 'using', 'under', 'across', 'compared', 'relative', 'between', 'when', 'while',
                            'where', 'which', 'that', 'both', 'all', 'any', 'each', 'per', 'like', 'well', 'only', 'even', 'still',
                            'overall', 'however', 'although', 'though', 'because', 'due', 'including', 'include', 'includes',
                            'included', 'such', 'more', 'most', 'much', 'many', 'several', 'various', 'different', 'significantly',
                            'significant', 'slightly', 'markedly', 'substantially', 'consistently', 'experiments', 'experiment',
                            'trial', 'trials', 'data', 'results', 'analysis', 'authors', 'synthetic', 'remain', 'remains',
                            'remained', 'require', 'requires', 'required', 'suggest', 'suggests', 'suggested', 'indicate',
                            'indicates', 'indicated', 'show', 'shows', 'showed', 'shown', 'find', 'finds', 'found', 'report',
                            'reports', 'reported', 'note', 'noted', 'observed', 'observe', 'observes', 'provides', 'provided',
                            'provide', 'yielded', 'achieved', 'achieves', 'leads', 'led', 'resulting'}
_OUTCOME_MODIFIERS = {'level', 'levels', 'content', 'contents', 'status', 'rate', 'rates', 'value', 'values', 'score', 'scores'}
_GEN_SKIP_NOUNS = {'event', 'events', 'patient', 'patients', 'participant', 'participants', 'subject', 'subjects', 'group',
                   'groups', 'control', 'controls', 'cell', 'cells', 'cathode', 'cathodes', 'anode', 'anodes', 'sample',
                   'samples', 'site', 'sites', 'author', 'authors', 'researcher', 'researchers', 'unit', 'units'}
_POLARITY_LOWER = re.compile(r'\b(?:reduce|reduces|reducing|reduction|decrease|decreases|decreasing|lower|lowering|curb|curbing|'
                             r'mitigate|mitigating|prevent|preventing|suppress|suppressing|inhibit|inhibiting|cut|minimize|'
                             r'minimizing|minimise|lessen|lessening|alleviate|alleviating|decline|drop)\b')
_POLARITY_HIGHER = re.compile(r'\b(?:improve|improves|improving|improvement|increase|increases|increasing|enhance|enhances|'
                              r'enhancing|raise|raising|boost|boosting|higher|greater|better|maximize|maximizing|promote|'
                              r'promoting|elevate|elevating|benefit|gain)\b')


def _singular(w):
    if len(w) > 4 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 3 and w.endswith('s') and not w.endswith(('ss', 'us', 'is', 'ics')):
        return w[:-1]
    return w


def _outcome_tokens(phrase):
    toks = []
    for w in re.findall(r'[a-z][a-z0-9\-]*', phrase.lower()):
        if len(toks) >= 4:
            break
        if w in _GEN_SKIP_NOUNS:
            return []
        if len(w) < 3 or w in _GEN_STOP or w.endswith('ly'):
            if toks:
                break
            continue
        toks.append(_singular(w))
    while toks and toks[-1] in _OUTCOME_MODIFIERS:
        toks.pop()
    return toks


def generic_family(low):
    """Best-effort outcome family for domains outside OUTCOME_FAMILIES (English heuristics)."""
    for idx, pat in enumerate(GEN_PATTERNS):
        for m in pat.finditer(low):
            phrase = m.group(1)
            if idx in (2, 3):
                padded = ' ' + phrase + ' '
                if ' on ' in padded:
                    phrase = padded.rsplit(' on ', 1)[1].strip()
            toks = _outcome_tokens(phrase)
            if toks:
                return toks[-1]
    return 'general'


def question_polarity(question, head):
    """Return 'lower'/'higher' when the question asks for a reduction/increase of <head>; None if <head> absent."""
    if not question or not head or head == 'general':
        return None
    low = norm_text(question).lower()
    pos = low.find(head)
    if pos < 0:
        return None
    window = low[max(0, pos - 80):pos]
    red = [m.end() for m in _POLARITY_LOWER.finditer(window)]
    imp = [m.end() for m in _POLARITY_HIGHER.finditer(window)]
    if red and (not imp or max(red) > max(imp)):
        return 'lower'
    return 'higher'


def _sign_direction(metric, value, lower_better):
    if lower_better is None or value is None or metric not in ('mean_diff', 'ratio'):
        return 'unknown'
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 'unknown'
    if metric == 'ratio':
        if v == 1.0:
            return 'contradicts'
        up = v > 1.0
    else:
        if v == 0.0:
            return 'contradicts'
        up = v > 0.0
    return 'supports' if (up != lower_better) else 'contradicts'


def _p_significant(p):
    m = re.match(r'\s*(<=|<|>=|>|=)\s*([0-9]*\.?[0-9]+)', str(p or ''))
    if not m:
        return None
    op, num = m.group(1), float(m.group(2))
    if op in ('<', '<='):
        return True if num <= 0.05 else None
    if op in ('>', '>='):
        return False if num >= 0.05 else None
    return num < 0.05


def _hit(pats, low):
    return any(p.search(low) for p in pats)


def _change_direction(low, lower_better):
    if _hit(GOOD_PATS, low):
        return 'supports'
    up = _hit(UP_PATS, low)
    down = _hit(DOWN_PATS, low)
    if up and down:
        return 'unknown'
    if lower_better is None:
        return 'unknown'
    if up:
        return 'contradicts' if lower_better else 'supports'
    if down:
        return 'supports' if lower_better else 'contradicts'
    return 'unknown'


def extract_metrics(text, question=None):
    low = text.lower()
    out = {'metric': 'qualitative', 'value': None, 'unit': None, 'ci_low': None, 'ci_high': None,
           'sample_size': None, 'p_value': None, 'direction': 'unknown', 'metric_family': 'general'}
    fam = None
    for fam_name, forms in OUTCOME_FAMILIES.items():
        hit = False
        for form in forms:
            pat = (r'(?<![a-z0-9])' + re.escape(form) + r'(?![a-z0-9])') if re.search(r'[a-z0-9]', form) else re.escape(form)
            if re.search(pat, low):
                hit = True
                break
        if hit:
            fam = fam_name
            break
    known = fam is not None
    if not known:
        fam = generic_family(low)
    out['metric_family'] = fam
    m = re.search(r'95%\s*(?:ci|confidence interval)\s*(-?[0-9]+(?:\.[0-9]+)?)\s*(?:to|-|–|,)\s*(-?[0-9]+(?:\.[0-9]+)?)', low)
    if m:
        out['ci_low'], out['ci_high'] = float(m.group(1)), float(m.group(2))
    m = re.search(r'(?:weighted mean difference|mean difference)\s*(?:of|=|:)?\s*(-?[0-9]+(?:\.[0-9]+)?)', low)
    if m:
        out['metric'] = 'mean_diff'
        out['value'] = float(m.group(1))
        out['unit'] = '%' if low[m.end():m.end() + 3].startswith('%') else None
    if out['metric'] == 'qualitative':
        m = re.search(r'(?:risk ratio|odds ratio|hazard ratio|\bor\b|\brr\b|\bhr\b)\s*(?:of|=|:)?\s*([0-9]+(?:\.[0-9]+)?)', low)
        if m:
            out['metric'] = 'ratio'
            out['value'] = float(m.group(1))
    if out['metric'] == 'qualitative':
        m = re.search(r'\bp\s*([<>=]+)\s*([0-9]*\.?[0-9]+)', low)
        if m:
            out['metric'] = 'p_value'
            out['p_value'] = m.group(1) + m.group(2)
            out['value'] = out['p_value']
    if out['metric'] == 'qualitative':
        pct = [float(x) for x in re.findall(r'(?<![0-9.])([0-9]+(?:\.[0-9]+)?)\s*%', low) if float(x) != 95.0]
        if pct:
            out['metric'] = 'percent'
            out['value'] = pct[0]
            out['unit'] = '%'
    m = re.search(r'\bn\s*=\s*([0-9]+)', low)
    if m and out['sample_size'] is None:
        out['sample_size'] = int(m.group(1))
    lower_better = None
    if known:
        lower_better = fam in LOWER_IS_BETTER
        if _hit(KNOWN_NEG_PATS, low) or _hit(NOEFFECT_PATS, low):
            out['direction'] = 'contradicts'
        else:
            out['direction'] = _change_direction(low, lower_better)
            if out['direction'] == 'unknown' and _hit(KNOWN_POS_PATS, low):
                out['direction'] = 'supports'
    elif fam != 'general':
        pol = question_polarity(question, fam)
        lower_better = None if pol is None else (pol == 'lower')
        if _hit(NOEFFECT_PATS, low):
            out['direction'] = 'contradicts'
        else:
            out['direction'] = _change_direction(low, lower_better)
    else:
        if _hit(NOEFFECT_PATS, low):
            out['direction'] = 'contradicts'
        elif _hit(KNOWN_POS_PATS, low):
            out['direction'] = 'supports'
    lo, hi = out['ci_low'], out['ci_high']
    if lo is not None and hi is not None:
        null = 1.0 if out['metric'] == 'ratio' else 0.0
        if lo <= null <= hi:
            out['direction'] = 'contradicts'
    if out['direction'] == 'unknown' and fam != 'general' and out['metric'] in ('mean_diff', 'ratio'):
        out['direction'] = _sign_direction(out['metric'], out['value'], lower_better)
    if out['direction'] == 'supports' and out['metric'] == 'p_value' and _p_significant(out['p_value']) is False:
        out['direction'] = 'contradicts'
    return out


def get_src_field(src, field):
    if field in src and src[field] not in (None, ''):
        return src[field]
    for k, v in src.get('meta', {}).items():
        if k.lower() == field.lower():
            return v
    return None


def rule_applies(src, rule):
    field = str(rule.get('field', ''))
    op = str(rule.get('op', 'eq')).lower()
    val = rule.get('value')
    actual = get_src_field(src, field)
    if actual is None:
        return None
    if op == 'year_in_range':
        try:
            lo, hi = (list(val) + [None, None])[:2] if isinstance(val, (list, tuple)) else (val, None)
            y = int(actual)
            if lo is not None and y < int(lo):
                return False
            if hi is not None and y > int(hi):
                return False
            return True
        except (TypeError, ValueError):
            return None
    if op == 'eq':
        return str(actual).strip().lower() == str(val).strip().lower()
    if op == 'ne':
        return str(actual).strip().lower() != str(val).strip().lower()
    if op == 'in':
        vals = val if isinstance(val, list) else [val]
        return str(actual).strip().lower() in [str(x).strip().lower() for x in vals]
    if op == 'contains':
        return str(val).strip().lower() in str(actual).strip().lower()
    if op in ('ge', 'le', 'gt', 'lt'):
        try:
            a, b = float(actual), float(val)
        except (TypeError, ValueError):
            return None
        return {'ge': a >= b, 'le': a <= b, 'gt': a > b, 'lt': a < b}[op]
    if op == 'exists':
        return bool(str(actual).strip())
    return None


def screen(nc):
    kept, excluded = [], []
    for src in nc['sources']:
        reasons = []
        for rule in nc['rules']['exclude']:
            if rule_applies(src, rule) is True:
                reasons.append({'rule_id': rule.get('id'), 'field': rule.get('field'), 'op': rule.get('op'),
                                'value': rule.get('value'), 'reason': rule.get('reason') or 'exclusion criterion met'})
        for rule in nc['rules']['include']:
            if rule_applies(src, rule) is False:
                reasons.append({'rule_id': rule.get('id'), 'field': rule.get('field'), 'op': rule.get('op'),
                                'value': rule.get('value'), 'reason': rule.get('reason') or 'inclusion criterion not met'})
        if reasons:
            excluded.append({'source_id': src['source_id'], 'orig_id': src['orig_id'], 'title': src['title'],
                             'year': src['year'], 'reasons': reasons})
        else:
            kept.append(src)
    return kept, excluded


def relevance_of(info, sq, threshold):
    terms = sq.get('terms') or []
    if not terms:
        return False, 0.0, []
    matched = [t['term'] for t in terms if term_match(info, t)]
    mkeys = {(t['kind'], t['term']) for t in terms if term_match(info, t)}
    rule = sq.get('rule') or {}
    all_of = rule.get('all_of') or []
    any_of = rule.get('any_of') or []
    ok = all((t['kind'], t['term']) in mkeys for t in all_of)
    if ok and any_of:
        ok = any((t['kind'], t['term']) in mkeys for t in any_of)
    if ok and rule.get('need_focus') and any(t.get('focus') for t in terms):
        ok = any((t['kind'], t['term']) in mkeys for t in terms if t.get('focus'))
    if ok and not all_of and not any_of:
        ok = bool(matched)
    ratio = len(matched) / len(terms)
    if ok and rule.get('min_ratio') is not None and ratio < rule['min_ratio']:
        ok = False
    return ok, ratio, matched


def analyze_corpus(nc, sqs, threshold, max_candidates):
    kept, excluded = screen(nc)
    evidence, screened = [], 0
    total_segments = sum(len(s['segments']) for s in nc['sources'])
    for src in kept:
        for seg in src['segments']:
            for (s, e, quote) in split_sentences(seg['text']):
                if screened >= max_candidates:
                    break
                screened += 1
                info = sentence_features(quote)
                hits = []
                for sq in sqs:
                    ok, rel, matched = relevance_of(info, sq, threshold)
                    if ok:
                        hits.append({'sq': sq['sub_question_id'], 'relevance': round(rel, 3), 'matched_terms': matched})
                if not hits:
                    continue
                m = extract_metrics(quote, nc['question'])
                row = {'evidence_id': f'EV-{len(evidence) + 1:03d}', 'source_id': src['source_id'],
                       'orig_id': src['orig_id'], 'segment_id': seg['segment_id'], 'title': src['title'],
                       'year': src['year'], 'source_type': src['source_type'], 'population': src['population'],
                       'quote': quote, 'char_start': s, 'char_end': e,
                       'locator': dict(seg['locator'], char_start=s, char_end=e),
                       'sub_question_ids': [h['sq'] for h in hits],
                       'relevance': {h['sq']: h['relevance'] for h in hits},
                       'matched_terms': {h['sq']: h['matched_terms'] for h in hits},
                       'direction': m['direction'], 'metric': m['metric'], 'metric_family': m['metric_family'],
                       'value': m['value'], 'unit': m['unit'], 'ci_low': m['ci_low'], 'ci_high': m['ci_high'],
                       'sample_size': m['sample_size'], 'p_value': m['p_value']}
                evidence.append(row)
    return {'evidence': evidence, 'excluded': excluded, 'kept_sources': kept, 'screened_sentences': screened,
            'total_segments': total_segments}


FACETS = ['problem_decomposition', 'retrieval_coverage', 'evidence_backlink', 'conflict_evidence',
          'synthesis_conclusion', 'research_gap']


def shorten(s, n=96):
    s = ' '.join(str(s).split())
    return s if len(s) <= n else s[:n - 1] + '…'


def detect_conflicts(evidence):
    groups = {}
    for ev in evidence:
        fam = ev['metric_family']
        if fam == 'general':
            continue
        groups.setdefault(fam, []).append(ev)
    conflicts = []
    for fam in sorted(groups):
        rows = groups[fam]
        sup = [r for r in rows if r['direction'] == 'supports']
        con = [r for r in rows if r['direction'] == 'contradicts']
        kinds, involved = [], []
        if sup and con and {r['source_id'] for r in sup} != {r['source_id'] for r in con}:
            kinds.append('direction')
            involved = sup + con
        neg_ci = [r for r in rows if r['ci_high'] is not None and r['ci_high'] < 0]
        pos_ci = [r for r in rows if r['ci_low'] is not None and r['ci_low'] > 0]
        above1 = [r for r in rows if r['metric'] == 'ratio' and r['ci_low'] is not None and r['ci_low'] > 1]
        below1 = [r for r in rows if r['metric'] == 'ratio' and r['ci_high'] is not None and r['ci_high'] < 1]
        ratios = [r for r in rows if r['metric'] == 'ratio' and r['value'] is not None]
        num_hit = False
        if (neg_ci and pos_ci) or (above1 and below1):
            kinds.append('numeric_ci'); num_hit = True
            involved = involved + neg_ci + pos_ci + above1 + below1
        if len(ratios) >= 2 and max(r['value'] for r in ratios) > 1 > min(r['value'] for r in ratios):
            kinds.append('numeric_direction'); num_hit = True
            involved = involved + ratios
        if not kinds:
            continue
        seen, uniq = set(), []
        for r in involved:
            if r['evidence_id'] not in seen:
                seen.add(r['evidence_id']); uniq.append(r)
        order = {e['evidence_id']: i for i, e in enumerate(evidence)}
        uniq.sort(key=lambda r: order[r['evidence_id']])
        if len({r['source_id'] for r in uniq}) < 2:
            continue
        scope = {}
        for factor in ['population', 'year', 'source_type']:
            vals = {r['source_id']: r.get(factor) for r in uniq}
            if len({str(v) for v in vals.values()}) > 1:
                scope[factor] = vals
        sup_ids = [r['evidence_id'] for r in uniq if r['direction'] == 'supports'] if 'direction' in kinds else []
        con_ids = [r['evidence_id'] for r in uniq if r['direction'] == 'contradicts'] if 'direction' in kinds else []
        srcs = sorted({r['source_id'] for r in uniq})
        if 'direction' in kinds:
            scope_txt = '；'.join(f + '=' + ','.join(str(v) for v in sorted({str(x) for x in vals.values()})) for f, vals in scope.items())
            exp = (f"同指标 {fam} 下 {len(sup_ids)} 条支持证据（{', '.join(sorted({r['source_id'] for r in uniq if r['evidence_id'] in sup_ids}))}）"
                   f"与 {len(con_ids)} 条相反/无差异证据（{', '.join(sorted({r['source_id'] for r in uniq if r['evidence_id'] in con_ids}))}）并存"
                   + (f'；边界差异：{scope_txt}' if scope_txt else '') + '；不按多数、年份或均值裁决，双方均保留。')
        else:
            exp = f"同指标 {fam} 下数值或置信区间不相容（{', '.join(r['evidence_id'] for r in uniq)}）；均保留，不取平均、不择一。"
        conflicts.append({'conflict_id': f'CF-{len(conflicts) + 1:03d}', 'metric_family': fam, 'kind': '+'.join(kinds),
                          'evidence_ids': [r['evidence_id'] for r in uniq], 'supporting': sup_ids, 'contradicting': con_ids,
                          'source_ids': srcs, 'scope_factors': scope, 'handling': 'both_presented_unresolved',
                          'explanation': exp})
    return conflicts


def build_gaps(nc, sqs, evidence, analysis, failed, time_range):
    gaps = []
    kept = analysis['kept_sources']
    n_ok_segments = sum(len(s['segments']) for s in kept)
    lo, hi = (time_range + [None, None])[:2] if time_range else (None, None)

    def add(sid, gtype, basis, counts):
        gaps.append({'gap_id': f'GAP-{len(gaps) + 1:03d}', 'sub_question_id': sid, 'type': gtype, 'basis': basis,
                     'counts': counts, 'data_based': True})

    for sq in sqs:
        sid = sq['sub_question_id']
        evs = [e for e in evidence if sid in e['sub_question_ids']]
        if not evs:
            add(sid, 'retrieval_gap',
                f'检索式在 {n_ok_segments} 个可用段落 / {analysis["screened_sentences"]} 个候选句中未获得任何纳入证据（0 条）',
                {'screened_sentences': analysis['screened_sentences'], 'sources_available': len(kept),
                 'included_evidence': 0, 'excluded_sources': len(analysis['excluded']),
                 'duplicate_records': len(nc.get('duplicates') or []), 'failed_sources': len(failed)})
            continue
        srcs = sorted({e['source_id'] for e in evs})
        if len(srcs) == 1:
            add(sid, 'single_source_gap', f'仅 1 条来源（{srcs[0]}）覆盖该子问题，缺少独立重复',
                {'evidence': len(evs), 'independent_sources': 1})
        if not any(e['value'] is not None for e in evs):
            add(sid, 'no_quantitative_gap', f'{len(evs)} 条纳入证据均未包含效应量、区间或百分比等定量字段',
                {'evidence': len(evs), 'quantitative_evidence': 0})
        years = sorted({e['year'] for e in evs if e.get('year') is not None})
        if (lo is not None or hi is not None) and (not years or not any((lo is None or y >= lo) and (hi is None or y <= hi) for y in years)):
            add(sid, 'time_window_gap', f'纳入证据年份 {years or "无"} 不在时间窗 [{lo}, {hi}] 内',
                {'evidence': len(evs), 'in_window': 0, 'window': [lo, hi]})
    if failed:
        add(None, 'source_unavailable_gap',
            '; '.join(f"{f['source_id']} ({f.get('orig_id')}): {f['reason']}" for f in failed),
            {'failed_sources': len(failed), 'total_sources': len(nc['sources']) + len(failed) + len(nc.get('duplicates') or []),
             'usable_sources': len(kept), 'duplicate_records': len(nc.get('duplicates') or [])})
    return gaps


def build_claims(sqs, evidence, conflicts, gaps):
    claims = []
    ev_by_id = {e['evidence_id']: e for e in evidence}
    for sq in sqs:
        sid = sq['sub_question_id']
        dim = sq['dimension']
        evs = [e for e in evidence if sid in e['sub_question_ids']]
        ev_ids = [e['evidence_id'] for e in evs]
        rel = [c for c in conflicts if set(c['evidence_ids']) & set(ev_ids)]
        if not evs:
            status, strength, conf, ctype, cited, cids = 'insufficient_evidence', 'none', 'none', 'undetermined', [], []
            statement = f"子问题 {sid}（{sq['dimension_zh']}）：本次语料的可用段落中没有纳入证据，无法作答；缺口见对应空白记录。"
        elif rel:
            status, strength, conf, ctype = 'conflicting', 'limited', 'low', 'inference'
            cids = [c['conflict_id'] for c in rel]
            sup_ids = sorted({i for c in rel for i in c.get('supporting', [])})
            con_ids = sorted({i for c in rel for i in c.get('contradicting', [])})
            cited = sorted(set(ev_ids) | {i for c in rel for i in c['evidence_ids']})
            parts = []
            if sup_ids:
                parts.append(f"支持方 {', '.join(sup_ids)}（来源 {', '.join(sorted({ev_by_id[i]['source_id'] for i in sup_ids}))}）")
            if con_ids:
                parts.append(f"反对方 {', '.join(con_ids)}（来源 {', '.join(sorted({ev_by_id[i]['source_id'] for i in con_ids}))}）")
            scope_txt = []
            for c in rel:
                for f, vals in c.get('scope_factors', {}).items():
                    scope_txt.append(f + ': ' + '; '.join(f'{k}={v}' for k, v in vals.items()))
            statement = (f"子问题 {sid}（{sq['dimension_zh']}）：现有证据存在冲突（{', '.join(cids)}），不作单方裁决；"
                         + '；'.join(parts) + '。'
                         + ('边界差异：' + '；'.join(scope_txt) + '。' if scope_txt else '')
                         + f"代表摘录：「{shorten(evs[0]['quote'])}」。")
        else:
            srcs = []
            for e in evs:
                if e['source_id'] not in srcs:
                    srcs.append(e['source_id'])
            n_src = len(srcs)
            ctype = 'material_fact' if n_src == 1 else 'inference'
            dirs = {e['direction'] for e in evs if e['direction'] in ('supports', 'contradicts')}
            max_n = max([e['sample_size'] for e in evs if e['sample_size']] or [0])
            has_meta = any(str(e.get('source_type') or '').lower() in ('meta-analysis', 'systematic review', 'meta分析') for e in evs)
            if n_src >= 2:
                strength = 'strong' if (has_meta or max_n >= 200) else 'moderate'
                status = 'supported'
                conf = 'high' if strength == 'strong' else 'medium'
            else:
                strength, status, conf = 'limited', 'single_source', 'low'
            cited, cids = ev_ids, []
            reps = '；'.join(f"{e['evidence_id']}（{e['source_id']}）：「{shorten(e['quote'])}」" for e in evs[:2])
            if dim in ('gap', 'mechanism', 'conflict'):
                statement = (f"子问题 {sid}（{sq['dimension_zh']}）：{n_src} 条来源（{', '.join(srcs)}）给出直接陈述，"
                             f"代表证据 {reps}；结论仅限原文表述范围，不外推。")
            else:
                dir_zh = ('支持（正向/改善）' if dirs == {'supports'} else
                          ('不支持或无显著差异' if dirs == {'contradicts'} else '方向不完全一致'))
                pops = sorted({str(e['population']) for e in evs if e.get('population')})
                statement = (f"子问题 {sid}（{sq['dimension_zh']}）：{n_src} 条独立来源（{', '.join(srcs)}）{dir_zh}，"
                             f"代表证据 {reps}" + (f"；适用人群/条件：{'；'.join(pops)}" if pops else '')
                             + f"；证据强度：{strength}。")
        claims.append({'claim_id': f'CL-{len(claims) + 1:03d}', 'sub_question_id': sid, 'dimension': dim,
                       'statement': statement, 'claim_type': ctype, 'status': status, 'strength': strength,
                       'confidence': conf, 'evidence_ids': cited, 'conflict_ids': cids,
                       'gap_ids': [g['gap_id'] for g in gaps if g.get('sub_question_id') == sid]})
    return claims


def build_uncertainty(nc, evidence, conflicts, gaps, claims, failed):
    cannot = []
    for g in gaps:
        cannot.append({'item': g['gap_id'], 'type': g['type'], 'sub_question_id': g.get('sub_question_id'), 'why': g['basis']})
    for c in conflicts:
        cannot.append({'item': c['conflict_id'], 'type': 'unresolved_conflict', 'sub_question_id': None,
                       'why': f"冲突未裁决：{c['metric_family']} 的证据方向/数值不一致，已并列呈现"})
    lims = []
    srcs_seen = {}
    for e in evidence:
        srcs_seen.setdefault(e['source_id'], e)
    small = sorted({e['source_id'] for e in srcs_seen.values() if e['sample_size'] is not None and e['sample_size'] < 100})
    if small:
        lims.append({'type': 'small_sample', 'sources': small, 'note': '样本量 < 100，效应估计不稳定'})
    no_ci = sorted({e['source_id'] for e in srcs_seen.values() if e['value'] is not None and e['metric'] in ('mean_diff', 'ratio') and e['ci_low'] is None})
    if no_ci:
        lims.append({'type': 'no_confidence_interval', 'sources': no_ci, 'note': '报告了效应量但未提取到 95% 置信区间'})
    single = [c['sub_question_id'] for c in claims if c['status'] == 'single_source']
    if single:
        lims.append({'type': 'single_source_subquestions', 'sub_question_ids': single, 'note': '仅单一来源，无独立重复'})
    insuff = [c['sub_question_id'] for c in claims if c['status'] == 'insufficient_evidence']
    if insuff:
        lims.append({'type': 'unanswered_subquestions', 'sub_question_ids': insuff, 'note': '无纳入证据，不能作答'})
    dups = list(nc.get('duplicates') or [])
    if dups:
        lims.append({'type': 'duplicate_records_removed', 'source_ids': [d['source_id'] for d in dups],
                     'note': '重复记录按 DOI/编号/标题+年份/全文哈希识别，只计一次，不计入独立证据'})
    lims.append({'type': 'offline_corpus_scope', 'note': '结论仅基于输入语料中可解析的段落；未联网补充检索，不代表数据库全量'})
    return {'cannot_determine': cannot, 'limitations': lims, 'failed_sources': failed,
            'assumptions': list(nc['assumptions']), 'missing_contract_fields': [],
            'conflict_ids': [c['conflict_id'] for c in conflicts], 'duplicate_records': dups}


def build_ledger(nc, decomposition, plan, analysis, evidence, conflicts):
    steps = []

    def add(tool, inputs, outputs, status='ok', reason=None, handling=None):
        steps.append({'step_id': f'T{len(steps) + 1:02d}', 'tool': tool, 'inputs': inputs, 'outputs': outputs,
                      'status': status, 'reason': reason, 'handling': handling})

    dups = list(nc.get('duplicates') or [])
    add('case.load', {'label': nc['label'], 'schema_version': VERSION},
        {'sources_total': len(nc['sources']) + len(nc['failed_sources']) + len(dups), 'usable_sources': len(nc['sources']),
         'failed_sources': len(nc['failed_sources']), 'duplicate_records': len(dups), 'segments': analysis['total_segments']})
    for d in dups:
        add('source.dedup', {'source_id': d['source_id'], 'orig_id': d.get('orig_id'), 'matched_on': d['matched_on']},
            {'decision': 'duplicate_record', 'duplicate_of': d['duplicate_of'], 'counted_once_as': d['duplicate_of']},
            handling='excluded_from_screening_and_evidence; counted_once')
    add('question.decompose', {'question_chars': len(nc['question'])},
        {'sub_questions': len(decomposition['sub_questions']), 'dependencies': plan['dependency_edges'],
         'time_range': nc['time_range']})
    add('search.plan', {'queries': len(plan['queries'])},
        {'waves': len(plan['waves']), 'deduplicated_queries': plan['deduplicated_queries']})
    for f in nc['failed_sources']:
        add('source.fetch', {'source_id': f['source_id'], 'orig_id': f.get('orig_id'), 'title': f.get('title', '')},
            {'usable': False, 'retry_allowed': False, 'offline': True}, status='failed', reason=f['reason'],
            handling='excluded_from_evidence; logged_in_gaps; no fabrication')
    for src in analysis['excluded']:
        add('source.screen', {'source_id': src['source_id'], 'orig_id': src['orig_id']},
            {'decision': 'exclude', 'rules': [r['rule_id'] for r in src['reasons']]})
    for w in plan['waves']:
        for qid in w['queries']:
            q = next(x for x in plan['queries'] if x['query_id'] == qid)
            evs = [e['evidence_id'] for e in evidence if q['sub_question_id'] in e['sub_question_ids']]
            add('corpus.search', {'query_id': qid, 'sub_question_id': q['sub_question_id'], 'query': q['query'], 'wave': w['wave']},
                {'hits': len(evs), 'evidence_ids': evs}, status='ok' if evs else 'empty')
    add('evidence.extract', {'screened_sentences': analysis['screened_sentences'],
                             'threshold': float(nc['config'].get('threshold', 0.5))},
        {'evidence_rows': len(evidence), 'span_verified': len(evidence)})
    add('conflict.scan', {'evidence_rows': len(evidence)},
        {'conflicts': len(conflicts), 'handling': 'both_presented_unresolved'})
    add('report.verify', {'evidence_rows': len(evidence)}, {'output': 'result.json'})
    ingested = [{'index': i, 'entry': item} for i, item in enumerate(nc.get('raw_log') or [], 1)]
    return {'steps': steps, 'ingested_log': ingested, 'total_steps': len(steps)}


def expected_status(result):
    em = result.get('evidence_matrix') if isinstance(result.get('evidence_matrix'), dict) else {}
    ev = em.get('evidence') or []
    if not ev:
        return 'insufficient'
    if result.get('conflicts') or result.get('gaps'):
        return 'partial'
    syn = result.get('synthesis') if isinstance(result.get('synthesis'), dict) else {}
    if any(c.get('status') in ('single_source', 'insufficient_evidence') for c in syn.get('claims', [])):
        return 'partial'
    return 'complete'


def _facets(sqs, plan, evidence, claims, conflicts, gaps):
    return {
        'problem_decomposition': len(sqs) >= 3 and plan['dependency_edges'] >= 2,
        'retrieval_coverage': len(plan['queries']) >= len(sqs) and len(plan['waves']) >= 2,
        'evidence_backlink': bool(evidence) and all(e.get('span_verified') for e in evidence)
                             and all((c['status'] == 'insufficient_evidence') or bool(c['evidence_ids']) for c in claims),
        'conflict_evidence': all(c.get('handling') == 'both_presented_unresolved' for c in conflicts),
        'synthesis_conclusion': len(claims) == len(sqs) and len(claims) > 0,
        'research_gap': len(gaps) >= 1,
    }


def run_case(case, label='case', case_id_override=None, allow_empty_question=False):
    nc = normalize_case(case, label)
    if not nc['question']:
        if not allow_empty_question:
            raise SynthError('research question is missing or empty; provide question/research_question or pass --allow-empty-question')
        nc['question'] = 'Untitled research question'
        nc['assumptions'].append('input question was empty; a generic placeholder question was used')
        nc['changes'].append({'step': 'load', 'note': 'empty question replaced by generic placeholder'})
    if case_id_override:
        nc['changes'].append({'step': 'load', 'note': f"case_id overridden from {nc['case_id']} to {case_id_override}"})
        nc['case_id'] = str(case_id_override)
    nc['features'] = parse_features(nc['question'])
    decomposition = decompose(nc)
    plan = plan_searches(nc, decomposition)
    threshold = float(nc['config'].get('threshold', 0.5))
    max_cand = int(nc['config'].get('max_candidates', 120))
    analysis = analyze_corpus(nc, decomposition['sub_questions'], threshold, max_cand)
    evidence = analysis['evidence']
    seg_index = {}
    for src in analysis['kept_sources']:
        for seg in src['segments']:
            seg_index[seg['segment_id']] = seg['text']
    for e in evidence:
        txt = seg_index.get(e['segment_id'], '')
        e['span_verified'] = bool(0 <= e['char_start'] < e['char_end'] <= len(txt) and txt[e['char_start']:e['char_end']] == e['quote'])
    dup_excluded = [{'source_id': d['source_id'], 'orig_id': d['orig_id'], 'title': d['title'], 'year': d['year'],
                     'reasons': [{'rule_id': 'DUP', 'field': 'duplicate_record', 'op': 'same_as', 'value': d['duplicate_of'],
                                  'reason': f"duplicate of {d['duplicate_of']} (matched on {d['matched_on']}); counted once"}]}
                    for d in nc['duplicates']]
    conflicts = detect_conflicts(evidence)
    gaps = build_gaps(nc, decomposition['sub_questions'], evidence, analysis, nc['failed_sources'], nc['time_range'])
    claims = build_claims(decomposition['sub_questions'], evidence, conflicts, gaps)
    uncertainty = build_uncertainty(nc, evidence, conflicts, gaps, claims, nc['failed_sources'])
    ledger = build_ledger(nc, decomposition, plan, analysis, evidence, conflicts)
    facets = _facets(decomposition['sub_questions'], plan, evidence, claims, conflicts, gaps)
    if not evidence:
        status = 'insufficient'
        summary = (f"语料中未找到可纳入证据（可用来源 {len(analysis['kept_sources'])} 个、失败 {len(nc['failed_sources'])} 个、"
                   f"重复 {len(nc['duplicates'])} 个、候选句 {analysis['screened_sentences']} 个）；{len(claims)} 个子问题均无法作答，仅交付结构化拆解、检索计划与缺口记录。")
    else:
        partial = bool(conflicts or gaps or nc['failed_sources'] or any(c['status'] in ('single_source', 'insufficient_evidence') for c in claims))
        status = 'partial' if partial else 'complete'
        counts = {k: sum(1 for c in claims if c['status'] == k) for k in ('supported', 'conflicting', 'single_source', 'insufficient_evidence')}
        dup_note = f"（另有 {len(nc['duplicates'])} 条重复记录已去重，不计入独立证据）" if nc['duplicates'] else ''
        summary = (f"基于 {len(analysis['kept_sources'])} 个可用来源{dup_note}、{len(evidence)} 条可回链证据（{len(conflicts)} 组未裁决冲突，{len(gaps)} 项数据驱动空白）："
                   f"{counts['supported']} 个子问题得到有界支持，{counts['conflicting']} 个存在冲突，{counts['single_source']} 个仅单一来源，"
                   f"{counts['insufficient_evidence']} 个无证据。所有结论仅适用于输入语料及其报告范围，不外推。")
    etype = {k: sum(1 for c in claims if c['claim_type'] == k) for k in ('material_fact', 'inference', 'undetermined')}
    synthesis = {'claims': claims, 'summary': summary, 'epistemic_breakdown': etype, 'facet_coverage': facets,
                 'boundary_notes': [{'evidence_id': e['evidence_id'], 'source_id': e['source_id'], 'quote': shorten(e['quote'], 160)}
                                    for e in evidence if 'SQ5' in e['sub_question_ids']]}
    result = {'case_id': nc['case_id'], 'status': status,
              'research_question': {'text': nc['question'], 'title': nc['title'], 'slots': decomposition['slots']}}
    req, missing = apply_contract(result, nc['contract'])
    if nc['contract'] is None:
        result['output_contract'] = {}
    uncertainty['missing_contract_fields'] = missing
    result['decomposition'] = {'slots': decomposition['slots'], 'sub_questions': decomposition['sub_questions'],
                               'assumptions': decomposition['assumptions']}
    result['search_plan'] = plan
    result['tool_ledger'] = ledger
    result['evidence_matrix'] = {'evidence': evidence, 'excluded': analysis['excluded'] + dup_excluded}
    result['conflicts'] = conflicts
    result['synthesis'] = synthesis
    result['gaps'] = gaps
    result['uncertainty'] = uncertainty
    result['verification'] = {}
    result['changes'] = nc['changes'] + [{'step': 'report', 'note': f"contract_fields_required={len(req)}; missing={len(missing)}"}]
    result['verification'] = verify_result(result, case, expected_case_id=nc['case_id'])
    return result


def verify_result(result, case, expected_case_id=None):
    if not isinstance(result, dict):
        return {'ok': False, 'errors': ['result must be a JSON object'], 'checks': 0}
    try:
        nc = normalize_case(case, 'case')
    except SynthError as e:
        return {'ok': False, 'errors': [str(e)], 'checks': 0}
    errors, checks = [], 0
    exp = expected_case_id if expected_case_id is not None else nc['case_id']
    checks += 1
    if result.get('case_id') != exp:
        errors.append(f"case_id mismatch: result={result.get('case_id')!r} expected={exp!r}")
    checks += 1
    if result.get('error'):
        err = result['error']
        errors.append('result records a run error: ' + str(err.get('message') if isinstance(err, dict) else err)[:200])
    if nc['contract'] is not None:
        checks += 1
        if result.get('output_contract') != nc['contract']:
            errors.append('output_contract differs from input output_contract')
        if isinstance(nc['contract'], dict):
            for k, v in nc['contract'].items():
                if k in ('required', 'required_fields', 'fields') and isinstance(v, list) and all(isinstance(x, str) for x in v):
                    for name in v:
                        checks += 1
                        if name in RESERVED or name == 'output_contract':
                            if name not in result:
                                errors.append(f'reserved contract field missing: {name}')
                        elif name not in result and ('contract_' + name) not in result:
                            errors.append(f'required contract field missing: {name}')
                    continue
                fk = ('contract_' + k) if (k in RESERVED or k == 'output_contract') else k
                checks += 1
                if fk not in result:
                    errors.append(f'flattened contract field missing: {fk}')
                elif k not in RESERVED and result.get(fk) != v:
                    errors.append(f'contract field value changed: {fk}')
    seg_index = {}
    for src in nc['sources']:
        for seg in src['segments']:
            seg_index[seg['segment_id']] = seg['text']
    dup_by_seg = {}
    for d in nc.get('duplicates') or []:
        for seg_id in d.get('segment_ids') or []:
            dup_by_seg[seg_id] = d
    excluded_ids = {}
    _, rule_excluded = screen(nc)
    for x in rule_excluded:
        excluded_ids[x['source_id']] = ','.join(sorted({str(r.get('rule_id')) for r in x['reasons']}))
    for d in nc.get('duplicates') or []:
        excluded_ids[d['source_id']] = 'DUP'
    em = result.get('evidence_matrix') if isinstance(result.get('evidence_matrix'), dict) else {}
    evidence = [e for e in (em.get('evidence') or []) if isinstance(e, dict)]
    ev_by_id = {e.get('evidence_id'): e for e in evidence}
    dec = result.get('decomposition') if isinstance(result.get('decomposition'), dict) else {}
    sqids = {s.get('sub_question_id') for s in dec.get('sub_questions', []) if isinstance(s, dict)}
    verified_spans = 0
    for e in evidence:
        checks += 1
        txt = seg_index.get(e.get('segment_id'))
        if txt is None:
            d = dup_by_seg.get(e.get('segment_id'))
            if d is not None:
                errors.append(f"{e.get('evidence_id')}: cites duplicate record {d['source_id']} of {d['duplicate_of']} "
                              f"(matched_on={d['matched_on']}); duplicates are counted once and cannot be independent evidence")
            else:
                errors.append(f"{e.get('evidence_id')}: segment_id not found in case sources: {e.get('segment_id')}")
            continue
        if e.get('source_id') in excluded_ids:
            errors.append(f"{e.get('evidence_id')}: evidence cites excluded source {e.get('source_id')} (rule {excluded_ids[e['source_id']]})")
        s, t = e.get('char_start'), e.get('char_end')
        if not (isinstance(s, int) and isinstance(t, int) and 0 <= s < t <= len(txt)):
            errors.append(f"{e.get('evidence_id')}: char span out of range")
            continue
        if txt[s:t] != e.get('quote'):
            errors.append(f"{e.get('evidence_id')}: quote does not match source text at recorded span")
            continue
        verified_spans += 1
        for q in e.get('sub_question_ids', []):
            checks += 1
            if q not in sqids:
                errors.append(f"{e.get('evidence_id')}: unknown sub-question {q}")
    syn = result.get('synthesis') if isinstance(result.get('synthesis'), dict) else {}
    claims = syn.get('claims') or []
    conflicts = result.get('conflicts') if isinstance(result.get('conflicts'), list) else []
    conflict_ids = {c.get('conflict_id') for c in conflicts if isinstance(c, dict)}
    for c in claims:
        checks += 1
        if c.get('status') != 'insufficient_evidence' and not c.get('evidence_ids'):
            errors.append(f"{c.get('claim_id')}: missing evidence_ids")
        for eid in c.get('evidence_ids', []):
            if eid not in ev_by_id:
                errors.append(f"{c.get('claim_id')}: evidence {eid} not in matrix")
        for cid in c.get('conflict_ids', []):
            if cid not in conflict_ids:
                errors.append(f"{c.get('claim_id')}: conflict {cid} missing")
        if c.get('sub_question_id') not in sqids:
            errors.append(f"{c.get('claim_id')}: unknown sub-question {c.get('sub_question_id')}")
    for c in conflicts:
        checks += 1
        ids = c.get('evidence_ids', [])
        if len(ids) < 2:
            errors.append(f"{c.get('conflict_id')}: fewer than 2 evidence rows")
        for eid in ids:
            if eid not in ev_by_id:
                errors.append(f"{c.get('conflict_id')}: evidence {eid} not in matrix")
        srcs = {ev_by_id[eid].get('source_id') for eid in ids if eid in ev_by_id}
        if len(srcs) < 2:
            errors.append(f"{c.get('conflict_id')}: conflict must span at least 2 sources")
        if c.get('handling') != 'both_presented_unresolved':
            errors.append(f"{c.get('conflict_id')}: conflict was resolved to one side")
        if 'direction' in str(c.get('kind', '')):
            dirs = {ev_by_id[eid].get('direction') for eid in ids if eid in ev_by_id}
            if not ({'supports', 'contradicts'} <= dirs):
                errors.append(f"{c.get('conflict_id')}: direction conflict lacks opposing evidence")
    for g in result.get('gaps') or []:
        checks += 1
        if not isinstance(g.get('counts'), dict) or not g.get('counts'):
            errors.append(f"{g.get('gap_id')}: gap missing counts")
        if not str(g.get('basis', '')).strip():
            errors.append(f"{g.get('gap_id')}: gap missing basis")
    checks += 1
    exp_status = expected_status(result)
    if result.get('status') != exp_status:
        errors.append(f"status mismatch: result={result.get('status')} expected={exp_status}")
    if result.get('status') == 'complete':
        fc = syn.get('facet_coverage') or {}
        for f in FACETS:
            if not fc.get(f):
                checks += 1
                errors.append(f'status complete but facet not covered: {f}')
    return {'ok': not errors, 'errors': errors, 'checks': checks, 'verified_spans': verified_spans,
            'evidence_rows': len(evidence), 'claims': len(claims), 'conflicts': len(conflicts)}


def verify_file(result_path, case_path):
    return verify_result(load_json(result_path), load_json(case_path))


def naive_case(case):
    nc = normalize_case(case, 'naive')
    q = nc['question']
    en = [w for w in re.findall(r'[a-z][a-z0-9]{2,}', q.lower()) if w not in STOP_EN]
    zh = [t for t in leftover_tokens(norm_text(q).lower()) if re.search(r'[\u4e00-\u9fff]', t)]
    toks = []
    for t in en + zh:
        if t not in toks:
            toks.append(t)
    toks = toks[:8] or re.findall(r'[a-z]{3,}', q.lower())[:6]
    query = ' '.join('"' + t + '"' for t in toks)
    rows = []
    for src in nc['sources']:
        for seg in src['segments']:
            low = seg['text'].lower()
            if not any(t in low for t in toks):
                continue
            m = extract_metrics(seg['text'], q)
            rows.append({'evidence_id': f'NAIVE-{len(rows) + 1:02d}', 'source_id': src['source_id'], 'segment_id': seg['segment_id'],
                         'quote': seg['text'][:150], 'char_start': 0, 'char_end': None, 'direction': m['direction'],
                         'metric': m['metric'], 'value': m['value'], 'sample_size': m['sample_size'], 'sub_question_ids': ['NQ1']})
    picked = rows[0]['evidence_id'] if rows else None
    claim = {'claim_id': 'NAIVE-C1', 'sub_question_id': 'NQ1',
             'statement': ('Based on the first matching source, the intervention is effective.' if rows else 'No answer.'),
             'status': 'supported' if rows else 'insufficient_evidence', 'evidence_ids': [picked] if picked else []}
    gaps = [{'gap_id': 'NAIVE-GAP-1', 'sub_question_id': 'NQ1', 'type': 'generic',
             'basis': 'Further research is needed.', 'counts': {}}]
    return {'case_id': nc['case_id'], 'method': 'naive_baseline',
            'sub_questions': [{'sub_question_id': 'NQ1', 'question': q, 'depends_on': [],
                               'terms': [{'kind': 'word', 'term': t} for t in toks]}],
            'queries': [{'query_id': 'NQ1', 'sub_question_id': 'NQ1', 'query': query, 'terms': toks}],
            'evidence': rows, 'claims': [claim], 'conflicts': [], 'gaps': gaps,
            'status': 'complete' if rows else 'insufficient'}


def compare_methods(case):
    full = run_case(case)
    naive = naive_case(case)
    seg_index = {}
    for src in normalize_case(case)['sources']:
        for seg in src['segments']:
            seg_index[seg['segment_id']] = seg['text']

    def span_ok(e):
        txt = seg_index.get(e.get('segment_id'))
        s, t = e.get('char_start'), e.get('char_end')
        return bool(txt is not None and isinstance(s, int) and isinstance(t, int) and 0 <= s < t <= len(txt) and txt[s:t] == e.get('quote'))

    fe = full['evidence_matrix']['evidence']
    ne = naive['evidence']
    vf = sum(1 for e in fe if span_ok(e))
    vn = sum(1 for e in ne if span_ok(e))
    vf_ids = {e['evidence_id'] for e in fe if span_ok(e)}
    vn_ids = {e['evidence_id'] for e in ne if span_ok(e)}
    fq = [{(t['kind'], t['term']) for t in q['terms']} for q in full['search_plan']['queries']]
    dup = sum(1 for i in range(len(fq)) if any(fq[i] and (fq[i] == fq[j] or fq[i] < fq[j]) for j in range(i)))
    full_facets = full['synthesis']['facet_coverage']
    naive_facets = {
        'problem_decomposition': False,
        'retrieval_coverage': False,
        'evidence_backlink': bool(ne) and vn == len(ne) and all(c['evidence_ids'] or c['status'] == 'insufficient_evidence' for c in naive['claims']),
        'conflict_evidence': not (any(e['direction'] == 'supports' for e in ne) and any(e['direction'] == 'contradicts' for e in ne)),
        'synthesis_conclusion': bool(naive['claims']),
        'research_gap': all(isinstance(g.get('counts'), dict) and bool(g.get('counts')) for g in naive['gaps']),
    }
    full_metrics = {
        'sub_questions': len(full['decomposition']['sub_questions']), 'dependency_edges': full['search_plan']['dependency_edges'],
        'queries': len(full['search_plan']['queries']), 'queries_in_waves': len(full['search_plan']['waves']), 'duplicate_queries': dup,
        'evidence_rows': len(fe), 'verified_evidence_spans': vf,
        'quote_verification_rate': round(vf / len(fe), 3) if fe else 0.0,
        'claims': len(full['synthesis']['claims']),
        'claims_with_valid_backlink': sum(1 for c in full['synthesis']['claims'] if c['status'] != 'insufficient_evidence' and c['evidence_ids'] and all(i in vf_ids for i in c['evidence_ids'])),
        'conflicts_reported_with_both_sides': sum(1 for c in full['conflicts'] if c['handling'] == 'both_presented_unresolved' and len(c['evidence_ids']) >= 2),
        'gaps_with_counts': sum(1 for g in full['gaps'] if isinstance(g.get('counts'), dict) and bool(g['counts'])),
        'out_of_scope_sources_excluded': sum(1 for x in full['evidence_matrix']['excluded'] if not any(r.get('rule_id') == 'DUP' for r in x.get('reasons', []))),
        'duplicate_records_excluded': sum(1 for x in full['evidence_matrix']['excluded'] if any(r.get('rule_id') == 'DUP' for r in x.get('reasons', []))),
        'failed_sources_logged': len(full['uncertainty']['failed_sources']),
        'tool_steps_logged': len(full['tool_ledger']['steps']),
        'facets_covered': sum(1 for v in full_facets.values() if v),
    }
    naive_metrics = {
        'sub_questions': len(naive['sub_questions']), 'dependency_edges': 0, 'queries': len(naive['queries']),
        'queries_in_waves': 0, 'duplicate_queries': 0,
        'evidence_rows': len(ne), 'verified_evidence_spans': vn,
        'quote_verification_rate': round(vn / len(ne), 3) if ne else 0.0,
        'claims': len(naive['claims']),
        'claims_with_valid_backlink': sum(1 for c in naive['claims'] if c['status'] != 'insufficient_evidence' and c['evidence_ids'] and all(i in vn_ids for i in c['evidence_ids'])),
        'conflicts_reported_with_both_sides': 0,
        'gaps_with_counts': sum(1 for g in naive['gaps'] if isinstance(g.get('counts'), dict) and bool(g['counts'])),
        'out_of_scope_sources_excluded': 0, 'duplicate_records_excluded': 0, 'failed_sources_logged': 0, 'tool_steps_logged': 0,
        'facets_covered': sum(1 for v in naive_facets.values() if v),
    }
    return {'full': full_metrics, 'naive': naive_metrics, 'full_facets': full_facets, 'naive_facets': naive_facets,
            'naive_contradicting_rows_ignored': (sum(1 for e in ne if e['direction'] == 'contradicts') if not naive['conflicts'] else 0),
            'full_status': full['status'], 'naive_status': naive['status']}


def demo(outdir):
    here = Path(__file__).resolve().parent.parent
    case_path = here / 'assets' / 'synthetic_case.json'
    case = load_json(case_path)
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    result = run_case(case, label='assets/synthetic_case.json')
    dump_json(result, out / 'result.json')
    dump_json(naive_case(case), out / 'naive.json')
    comp = compare_methods(case)
    dump_json(comp, out / 'comparison.json')
    v = verify_file(out / 'result.json', case_path)
    return {'outdir': str(outdir), 'status': result['status'], 'sub_questions': len(result['decomposition']['sub_questions']),
            'evidence': len(result['evidence_matrix']['evidence']), 'excluded_sources': len(result['evidence_matrix']['excluded']),
            'conflicts': len(result['conflicts']), 'gaps': len(result['gaps']), 'claims': len(result['synthesis']['claims']),
            'verify_ok': v['ok'], 'verify_checks': v['checks'], 'full': comp['full'], 'naive': comp['naive']}


_PATH_WIN = re.compile(r'(?<![A-Za-z])[A-Za-z]:[\\/][^\s\'"<>|,;]*')
_PATH_POSIX = re.compile(r'(?<![\w.])/(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]*')


def safe_error_text(exc, limit=280):
    """One-line diagnostic for logs and fallback results; local absolute paths are masked."""
    msg = str(exc) if isinstance(exc, SynthError) else f'{type(exc).__name__}: {exc}'
    msg = _PATH_WIN.sub('<path>', msg)
    msg = _PATH_POSIX.sub('<path>', msg)
    msg = ' '.join(msg.split())
    if not msg:
        msg = type(exc).__name__
    return msg if len(msg) <= limit else msg[:limit - 1] + '…'


def _fallback_case_id(name):
    stem = re.sub(r'[^A-Za-z0-9._-]+', '_', Path(name).stem).strip('._-')
    return stem or 'unknown'


def fallback_result(case_path, exc, case_id_override=None, label=None):
    """Honest skeleton written when a run cannot finish: records the error and contract fields only."""
    msg = safe_error_text(exc)
    name = label or Path(str(case_path)).name or 'case'
    try:
        raw = load_json(case_path)
    except Exception:
        raw = None
    case_id, contract, question, title = None, None, '', ''
    if isinstance(raw, dict):
        _, cid = first_key(raw, ['case_id', 'caseId', 'id', 'challenge_id', 'slug', 'record_id'])
        if cid is not None:
            case_id = str(cid)
        c = raw.get('output_contract', raw.get('contract'))
        if isinstance(c, (dict, list)):
            contract = copy.deepcopy(c)
        _, q = first_key(raw, ['question', 'research_question', 'researchQuestion', 'query', 'topic', 'prompt', 'goal', 'task', 'title'])
        question = norm_text('' if q is None else q).strip()
        title = norm_text(raw.get('title', '') or '')
    from_name = case_id is None
    if from_name:
        case_id = _fallback_case_id(name)
    if case_id_override:
        case_id = str(case_id_override)
    result = {'case_id': case_id, 'status': 'insufficient',
              'research_question': {'text': question, 'title': title, 'slots': {}}}
    req, missing = apply_contract(result, contract)
    if contract is None:
        result['output_contract'] = {}
    assumptions = ['fallback result: run failed before screening or synthesis; no evidence was extracted or inferred']
    step = {'step_id': 'T01', 'tool': 'case.load', 'inputs': {'label': name, 'schema_version': VERSION},
            'outputs': {'error': msg}, 'status': 'failed', 'reason': msg,
            'handling': 'honest_fallback_result_written; no evidence or conclusion fabricated'}
    result['decomposition'] = {'slots': {}, 'sub_questions': [], 'assumptions': assumptions}
    result['search_plan'] = {'queries': [], 'waves': [], 'deduplicated_queries': 0, 'dependency_edges': 0, 'text_criteria_notes': [],
                             'budget': {'max_model_requests': 64, 'max_seconds': 900, 'max_candidates': 0, 'planned_search_calls': 0},
                             'stop_rules': []}
    result['tool_ledger'] = {'steps': [step], 'ingested_log': [], 'total_steps': 1}
    result['evidence_matrix'] = {'evidence': [], 'excluded': []}
    result['conflicts'] = []
    result['synthesis'] = {'claims': [], 'summary': '本次运行在处理早期失败，未产生可回链证据与结论：' + msg,
                           'epistemic_breakdown': {'material_fact': 0, 'inference': 0, 'undetermined': 0},
                           'facet_coverage': {f: False for f in FACETS}, 'boundary_notes': []}
    result['gaps'] = []
    result['uncertainty'] = {
        'cannot_determine': [{'item': 'RUN-ERROR', 'type': 'processing_error', 'sub_question_id': None, 'why': msg}],
        'limitations': [{'type': 'fallback_result', 'note': '运行未完成：只写出错误诊断与契约字段，不含证据或结论；修正输入后请重新运行。'}],
        'failed_sources': [], 'assumptions': assumptions, 'missing_contract_fields': missing,
        'conflict_ids': [], 'duplicate_records': []}
    result['verification'] = {'ok': False, 'errors': ['run failed: ' + msg], 'checks': 0, 'verified_spans': 0,
                              'evidence_rows': 0, 'claims': 0, 'conflicts': 0}
    notes = [{'step': 'load', 'note': 'fallback result: run failed before evidence screening and synthesis'}]
    if from_name and not case_id_override:
        notes.append({'step': 'load', 'note': f'case_id taken from file name stem: {case_id}'})
    if case_id_override:
        notes.append({'step': 'load', 'note': f'case_id overridden to {case_id_override}'})
    notes.append({'step': 'report', 'note': f'contract_fields_required={len(req)}; missing={len(missing)}; status=insufficient; fallback=True'})
    result['changes'] = notes
    result['error'] = {'type': type(exc).__name__, 'message': msg}
    return result
