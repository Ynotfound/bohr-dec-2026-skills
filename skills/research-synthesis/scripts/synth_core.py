'''Deterministic offline core for deep-research evidence synthesis (stdlib only).'''
from __future__ import annotations
import copy, hashlib, json, re, unicodedata
from pathlib import Path

VERSION = 'research-synthesis/2.0'
RESERVED = ['case_id', 'status', 'research_question', 'output_contract', 'schema', 'run_meta', 'task_profile',
            'decomposition', 'search_plan', 'tool_ledger', 'evidence_matrix', 'conflicts', 'synthesis', 'gaps',
            'uncertainty', 'protocol', 'review', 'bounded_proposal', 'verification', 'changes']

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
STOP_PHRASE = STOP_EN | {'trial', 'trials', 'week', 'weeks', 'month', 'months', 'year', 'years', 'day', 'days',
                         'participant', 'participants', 'group', 'groups', 'dose', 'doses', 'shorter', 'longer',
                         'more', 'less', 'higher', 'lower', 'larger', 'smaller', 'greater', 'effect', 'effects',
                         'change', 'changes', 'difference', 'differences', 'decrease', 'reduction'}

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
    'safety': ['adverse events', 'adverse event', 'hypoglycemia', 'hypoglycaemia', 'dizziness', 'thermal runaway', 'toxicity', 'dissolution', 'safety', '安全性', '不良反应', '低血糖', '热失控', '溶解'],
    'placebo': ['placebo', '安慰剂'],
    'mechanism': ['mechanism', 'mechanisms', 'mediate', 'mediates', 'mediated', 'attributed to', 'pathway', 'pathways', 'via', 'through', 'due to', 'driven by', '机制', '介导', '通路', '通过', '源于'],
    'gap': ['remain unknown', 'remains unknown', 'not known', 'unclear', 'future research', 'further studies', 'further research', 'further work', 'open question', 'open questions', 'limitations', 'limitation', 'research gap', 'remain limited', 'remains limited', 'remain unclear', 'remains unclear', 'remain uncertain', 'unknown', 'limit', '空白', '尚不明确', '未知', '未来研究', '局限', '尚未明确', '仍需'],
    'comparison': ['compared with', 'compared to', 'compared', 'versus', 'vs', 'than', '相比', '比较'],
    'noeffect': ['no significant difference', 'no significant', 'not significant', 'no statistically significant', 'not statistically significant', 'no difference', 'no benefit', 'no change', 'no detectable', 'no effect', 'no improvement', 'unchanged', 'did not differ', 'did not change', 'failed to improve', 'failed to show', 'did not improve', 'not improved', 'ineffective', 'not superior', 'comparable', 'equivalent', 'similar', 'declined', 'decline', '无显著差异', '无统计学差异', '无明显差异', '无差异', '未见差异', '无效', '无改善', '相当'],
    'effect': ['greater reduction', 'effects', 'effect', 'reduced', 'reduction', 'improved', 'improves', 'improve', 'improvement', 'improving', 'enhanced', 'enhances', 'enhance', 'increased', 'increases', 'increase', 'boosted', 'outperformed', 'outperforms', 'optimized', 'promising', 'effective', 'efficacy', 'non-inferior', 'superior', 'modest', 'benefit', 'lower', 'better', 'larger', 'greater', 'higher', '改善', '降低', '有效', '提升', '增强', '提高'],
    'quantity': ['weighted mean difference', 'mean difference', 'standardized mean difference', 'risk ratio', 'odds ratio', 'hazard ratio', '95% ci', 'confidence interval', 'p <', 'p =', 'n =', '%', 'i2'],
    'boundary': ['older adults', 'shorter than', 'longer than', 'subgroups', 'subgroup', 'boundary', 'adherence', 'duration', 'limited by', 'scale-up', 'above', 'below', 'up to', 'at high', 'at low', '边界', '亚组', '老年人', '依从性', '规模放大', '上限', '下限'],
    'protocol': ['screening protocol', 'search protocol', 'eligibility criteria', 'inclusion criteria', 'exclusion criteria', 'screening', 'inclusion', 'exclusion', 'protocol', 'criteria', '纳排', '筛选', '纳入', '排除', '标准', '方案'],
    'constraint': ['budget', 'cost', 'constraint', 'constraints', 'feasibility', 'resource', 'resources', 'duration', 'deadline', '预算', '约束', '成本', '可行', '资源', '周期'],
    'trend': ['trend', 'trends', 'temporal', 'yearly', 'over time', 'annual', 'trajectory', '趋势', '年度', '演化', '逐年'],
}
CONCEPTS['capacity'] = ['rate capability', 'specific capacity', 'capacity retention', 'capacity', 'capacities', '倍率性能', '容量', '容量保持率']
CONCEPTS['efficiency'] = ['conversion efficiency', 'energy efficiency', 'efficiency', 'efficiencies', '效率', '转化率']
CONCEPTS['yield'] = ['product yield', 'yield', 'yields', '产率', '收率', '产量']
CONCEPTS['stability'] = ['cycling stability', 'stability', 'durability', '稳定性', '循环寿命', '耐久性']
CONCEPTS['accuracy'] = ['accuracy', 'precision', 'recall', '准确率', '精度']
CONCEPTS['latency'] = ['latency', 'runtime', 'throughput', '延迟', '吞吐']
CONCEPTS['cost'] = ['cost', 'costs', 'price', '成本', '价格']
CONCEPTS['strength'] = ['mechanical strength', 'tensile strength', 'hardness', 'toughness', '强度', '韧性', '硬度']
ENTITY_CONCEPTS = {'hba1c', 'weight', 'inflammation', 'remission', 'mortality', 'response', 'fasting',
                   'calorie', 'diabetes', 'insulin', 'safety', 'placebo', 'capacity', 'efficiency', 'yield',
                   'stability', 'accuracy', 'latency', 'cost', 'strength'}
OUTCOME_FAMILIES = {
    'hba1c': ['glycated hemoglobin', 'glycated haemoglobin', 'hba1c', '糖化血红蛋白', '血糖'],
    'weight': ['body weight', 'weight loss', 'bmi', '体重'],
    'inflammation': ['inflammatory markers', 'inflammation', '炎症'],
    'remission': ['remission', '缓解'],
    'mortality': ['mortality', 'death', '死亡'],
    'response': ['response rate', 'response', '应答'],
    'capacity': ['rate capability', 'specific capacity', 'capacity retention', 'capacity', 'capacities', '倍率性能', '容量', '容量保持率'],
    'efficiency': ['conversion efficiency', 'energy efficiency', 'efficiency', 'efficiencies', '效率', '转化率'],
    'yield': ['product yield', 'yield', 'yields', '产率', '收率', '产量'],
    'stability': ['cycling stability', 'stability', 'durability', '稳定性', '循环寿命', '耐久性'],
    'accuracy': ['accuracy', 'precision', 'recall', '准确率', '精度'],
    'latency': ['latency', 'runtime', 'throughput', '延迟', '吞吐'],
    'strength': ['mechanical strength', 'tensile strength', 'hardness', 'toughness', '强度', '韧性', '硬度'],
}
TEXT_KEYS = ['text', 'abstract', 'content', 'passage', 'excerpt', 'snippet', 'summary', 'body', 'fulltext',
             'full_text', 'raw_text', 'transcription', 'paragraphs', 'chunks']
FAILED_STATUSES = {'error', 'failed', 'fail', 'unavailable', 'missing', 'denied', 'permission_denied', 'timeout', 'rate_limited'}
LOCATOR_KEYS = ['page', 'section', 'paragraph', 'para', 'line', 'figure', 'table', 'file', 'filename', 'row', 'slide', 'chunk']
SOURCE_KEYS = ['sources', 'records', 'documents', 'papers', 'corpus', 'materials', 'literature', 'items', 'passages',
               'evidence_records', 'references']


# ---------------------------------------------------------------------------
# utility layer
# ---------------------------------------------------------------------------
def norm_text(value):
    text = unicodedata.normalize('NFKC', str(value or ''))
    text = text.replace('\u00a0', ' ').replace('\u3000', ' ')
    return re.sub(r'\s+', ' ', text).strip()


def load_json(path):
    p = Path(path)
    if not p.is_file():
        raise SynthError(f'input file not found: {p.name or p}')
    try:
        raw = p.read_bytes().decode('utf8')
    except UnicodeDecodeError as exc:
        raise SynthError(f'{p.name} is not valid UTF-8: {exc}') from None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SynthError(f'{p.name} is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}') from None
    if not isinstance(data, dict):
        raise SynthError(f'{p.name} must be a JSON object, got {type(data).__name__}')
    return data


def dump_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2) + '\n'
    p.write_bytes(text.encode('utf8'))


def first_key(mapping, keys, default=None):
    if not isinstance(mapping, dict):
        return default
    for key in keys:
        if key in mapping and mapping[key] is not None:
            val = mapping[key]
            if val == '' or val == []:
                continue
            return val
    return default


def parse_year(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if 1900 <= value <= 2100 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and 1900 <= value <= 2100 else None
    m = re.search(r'(19|20|21)\d{2}', str(value))
    if m:
        year = int(m.group(0))
        if 1900 <= year <= 2100:
            return year
    return None


def parse_time_range(text):
    t = norm_text(text)
    if not t:
        return None
    patterns = [
        r'between\s+((?:19|20)\d{2})\s+and\s+((?:19|20)\d{2})',
        r'from\s+((?:19|20)\d{2})\s+(?:to|through|until)\s+((?:19|20)\d{2})',
        r'((?:19|20)\d{2})\s*(?:-|~|to|至|到|–|—)\s*((?:19|20)\d{2})',
        r'((?:19|20)\d{2})\s*年?\s*(?:到|至|~|-|–|—)\s*((?:19|20)\d{2})\s*年?',
    ]
    for pat in patterns:
        m = re.search(pat, t, re.I)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 1900 <= a <= b <= 2100:
                return [a, b]
    return None


def phrase_in(text, phrase):
    phrase = norm_text(phrase).lower()
    if not phrase:
        return False
    if re.search(r'[\u4e00-\u9fff]', phrase):
        return phrase in text
    pat = r'(?<![a-z0-9])' + re.escape(phrase) + r'(?![a-z0-9])'
    return re.search(pat, text) is not None


def stem_word(word):
    w = word.lower()
    if len(w) > 5 and w.endswith('ies'):
        return w[:-3] + 'y'
    if len(w) > 5 and w.endswith('ing'):
        return w[:-3]
    if len(w) > 5 and w.endswith('tion'):
        return w[:-4] + 't'
    if len(w) > 4 and w.endswith('ed'):
        return w[:-2]
    if len(w) > 4 and w.endswith('es'):
        return w[:-2]
    if len(w) > 3 and w.endswith('s') and not w.endswith('ss'):
        return w[:-1]
    return w


def tokenize(text):
    return re.findall(r'[a-z0-9]+', norm_text(text).lower())


def zh_bigrams(text):
    grams = set()
    for run in re.findall(r'[\u4e00-\u9fff]+', norm_text(text)):
        if len(run) == 1:
            if run not in STOP_ZH:
                grams.add(run)
            continue
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg in STOP_BIGRAMS or any(ch in STOP_ZH for ch in bg):
                continue
            grams.add(bg)
    return grams


def concepts_in(text_norm):
    text_norm = norm_text(text_norm).lower()
    hits = []
    for order, (name, phrases) in enumerate(CONCEPTS.items()):
        best = None
        for p in phrases:
            if phrase_in(text_norm, p):
                idx = text_norm.find(norm_text(p).lower())
                if idx < 0:
                    idx = 10 ** 9
                if best is None or idx < best:
                    best = idx
        if best is not None:
            hits.append((best, order, name))
    hits.sort()
    return [name for _, _, name in hits]


def leftover_tokens(text, concepts):
    used = set()
    for name in concepts:
        for phrase in CONCEPTS.get(name, []):
            for w in tokenize(phrase):
                used.add(stem_word(w))
    out = []
    for w in tokenize(text):
        if len(w) < 3 or w in STOP_EN or stem_word(w) in used:
            continue
        out.append(w)
    seen = []
    for w in out:
        if w not in seen:
            seen.append(w)
    return seen


def split_sentences(text):
    '''Return (start, end, sentence) triples with exact offsets into the original text.'''
    out = []
    if not isinstance(text, str) or not text:
        return out
    n = len(text)
    start = 0
    i = 0

    def emit(a, b):
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if b > a:
            out.append((a, b, text[a:b]))

    while i < n:
        ch = text[i]
        if ch in '.!?。！？':
            nxt = text[i + 1] if i + 1 < n else ''
            prev = text[i - 1] if i > 0 else ''
            boundary = True
            if ch == '.' and prev.isdigit() and nxt.isdigit():
                boundary = False
            if ch == '.' and re.match(r'[A-Za-z]', prev or '') and re.search(r'\b(?:vs|et al|e\.g|i\.e|Dr|No|Fig|approx)\.$', text[max(0, i - 7):i + 1]):
                boundary = False
            if boundary:
                j = i + 1
                while j < n and text[j] in '"\')]”’' and (j == i + 1 or True):
                    if text[j] in '"\')]”’' and (j + 1 >= n or text[j + 1].isspace() or ch in '。！？'):
                        j += 1
                    else:
                        break
                emit(start, j)
                start = j
                i = j
                continue
        elif ch == ';' and ch == '；':
            pass
        i += 1
    emit(start, n)
    return out


def sentence_features(sentence):
    raw = norm_text(sentence)
    low = raw.lower()
    words = set(tokenize(low))
    stems = {stem_word(w) for w in words}
    return {'raw': raw, 'low': low, 'words': words, 'stems': stems,
            'bigrams': zh_bigrams(low), 'concepts': concepts_in(low)}


def term_match(term, feats, require_all=False):
    kind = term.get('kind', 'concept')
    value = norm_text(term.get('term', '')).lower()
    if not value:
        return False
    if kind == 'concept':
        if value in CONCEPTS:
            if value in feats['concepts']:
                return True
            return any(phrase_in(feats['low'], p) for p in CONCEPTS[value])
        return any(phrase_in(feats['low'], p) for p in [value])
    if kind == 'phrase' or kind == 'keyword':
        if phrase_in(feats['low'], value):
            return True
        parts = [p for p in tokenize(value) if p not in STOP_EN and len(p) >= 3]
        if not parts:
            return False
        hits = sum(1 for p in parts if p in feats['words'] or stem_word(p) in feats['stems'])
        return hits == len(parts) if require_all else hits >= max(1, (len(parts) + 1) // 2)
    if kind == 'zh':
        if value in feats['low']:
            return True
        grams = [g for g in zh_bigrams(value) if g]
        if not grams:
            return False
        hits = sum(1 for g in grams if g in feats['bigrams'])
        return hits >= max(1, (len(grams) + 1) // 2)
    return phrase_in(feats['low'], value)


# ---------------------------------------------------------------------------
# case normalization and screening
# ---------------------------------------------------------------------------
SRC_TEXT_KEYS = set(TEXT_KEYS) | {'segments', 'raw', 'path'}
FIELD_ALIASES = {
    'year': ['year', 'pub_year', 'publication_year', 'pubyear', 'date'],
    'study_design': ['study_design', 'design', 'study_type', 'method', 'design_type'],
    'population': ['population', 'participants', 'subjects', 'sample'],
    'title': ['title', 'name', 'heading'],
    'id': ['id', 'doc_id', 'record_id', 'source_id', 'paper_id', 'key'],
}


def get_src_field(src, field):
    '''Read a metadata field from a normalized source using alias lists (case-insensitive).'''
    key = norm_text(field).lower()
    meta = src.get('meta') or {}
    aliases = FIELD_ALIASES.get(key, [key])
    for cand in [key] + aliases:
        for obj in (src, meta):
            for k, v in obj.items():
                if k.lower() == cand and v is not None and v != '':
                    return v
    if key == 'year':
        return src.get('year')
    return None


def _text_from_value(val):
    if isinstance(val, str):
        return val if val.strip() else ''
    if isinstance(val, list):
        parts = []
        for item in val:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
            elif isinstance(item, dict):
                t = first_key(item, TEXT_KEYS + ['value'])
                if isinstance(t, str) and t.strip():
                    parts.append(t.strip())
        return '\n\n'.join(parts)
    return ''


def _extract_source_text(raw):
    for key in TEXT_KEYS:
        if key in raw:
            text = _text_from_value(raw.get(key))
            if text:
                return text
    return ''


def _locator_from(obj):
    loc = {}
    for k in LOCATOR_KEYS:
        if k in obj and isinstance(obj[k], (str, int, float)) and not isinstance(obj[k], bool):
            loc[k] = obj[k]
    return loc


def _normalize_segments(raw, sid, orig_id, base_locator):
    raw_segs = raw.get('segments')
    segs = []
    if not isinstance(raw_segs, list):
        return segs
    for idx, seg in enumerate(raw_segs, start=1):
        if isinstance(seg, str):
            seg = {'text': seg, 'id': f'p{idx}'}
        if not isinstance(seg, dict):
            continue
        label = first_key(seg, ['id', 'segment_id', 'label', 'paragraph', 'para'])
        if label is None:
            label = first_key(seg, ['page'], idx)
        label_s = str(label)
        clean = re.sub(r'[^A-Za-z0-9]', '', label_s).upper() or str(idx)
        if clean.startswith('P') and len(clean) > 1 and re.match(r'^P\d+$', clean):
            clean = clean[1:]
        seg_id = f'{sid}P{clean}'
        text = _text_from_value(first_key(seg, TEXT_KEYS + ['text'], ''))
        if not text:
            continue
        loc = dict(base_locator)
        loc.update(_locator_from(seg))
        loc.setdefault('segment_id', label_s)
        segs.append({'segment_id': seg_id, 'local_id': label_s, 'text': text, 'locator': loc})
    return segs


def normalize_source(raw, index):
    raw = raw if isinstance(raw, dict) else {'text': str(raw)}
    sid = f'S{index}'
    orig_id = str(first_key(raw, FIELD_ALIASES['id'], sid))
    title = first_key(raw, FIELD_ALIASES['title'], '')
    title = title if isinstance(title, str) else str(title)
    year = parse_year(first_key(raw, FIELD_ALIASES['year']))
    authors = first_key(raw, ['authors', 'author'])
    if isinstance(authors, str):
        authors = [a.strip() for a in re.split(r'[;,]', authors) if a.strip()]
    if not isinstance(authors, list):
        authors = []
    authors = [str(a) for a in authors]
    meta = {str(k): copy.deepcopy(v) for k, v in raw.items() if k not in SRC_TEXT_KEYS and k not in ('segments',)}
    base_locator = _locator_from(raw)
    base_locator.setdefault('record', orig_id)
    text = _extract_source_text(raw)
    segments = _normalize_segments(raw, sid, orig_id, base_locator)
    if not text and segments:
        text = '\n'.join(s['text'] for s in segments)
    status = str(first_key(raw, ['status', 'fetch_status', 'access_status'], 'ok')).strip().lower()
    reason = first_key(raw, ['error', 'error_reason', 'failure_reason', 'reason', 'failure'])
    if not isinstance(reason, str) or not reason.strip():
        reason = status if status in FAILED_STATUSES else ''
    failed = status in FAILED_STATUSES or not (text.strip() or segments)
    if failed and not reason:
        reason = 'no_text_content'
    src = {
        'id': sid, 'orig_id': orig_id, 'title': title, 'year': year, 'authors': authors,
        'doi': first_key(raw, ['doi', 'DOI']), 'venue': first_key(raw, ['venue', 'journal', 'container_title']),
        'design': first_key(raw, ['study_design', 'design', 'study_type', 'method']),
        'population': first_key(raw, ['population', 'participants', 'subjects']),
        'status': status, 'failed': bool(failed), 'reason': (reason or ''),
        'text': text, 'segments': segments, 'locator': base_locator, 'meta': meta,
    }
    return src


def _dup_keys(src):
    keys = []
    oid = norm_text(src.get('orig_id'))
    if oid and oid.lower() not in ('', 's' + src['id'][1:]):
        keys.append('id:' + oid.lower())
    doi = norm_text(src.get('doi')).lower()
    if doi:
        keys.append('doi:' + doi)
    title = norm_text(src.get('title')).lower()
    if title and src.get('year'):
        keys.append(f'title_year:{title}|{src["year"]}')
    text_norm = norm_text(src.get('text')).lower()
    if len(text_norm) >= 80:
        keys.append('text:' + hashlib.sha256(text_norm.encode('utf8')).hexdigest())
    return keys


def mark_duplicates(sources):
    ''':returns: (duplicates, kept_map) where duplicates reference the first kept source.'''
    first_by_key = {}
    duplicates = []
    for src in sources:
        if src['failed']:
            continue
        keys = _dup_keys(src)
        match = None
        for k in keys:
            if k in first_by_key:
                match = first_by_key[k]
                break
        if match:
            src['duplicate_of'] = match['id']
            src['duplicate_of_orig_id'] = match['orig_id']
            duplicates.append({
                'source_id': src['id'], 'orig_id': src['orig_id'], 'duplicate_of': match['id'],
                'duplicate_of_orig_id': match['orig_id'],
                'matched_by': [k.split(':', 1)[0] for k in keys if k in first_by_key][:3],
                'title': src['title'], 'year': src['year'],
                'handling': 'merged_as_duplicate_record_not_counted_twice',
            })
        else:
            for k in keys:
                first_by_key.setdefault(k, src)
    return duplicates


def normalize_criteria_list(raw_list, prefix, group):
    out = []
    if isinstance(raw_list, dict):
        raw_list = [raw_list]
    if not isinstance(raw_list, list):
        return out
    for i, item in enumerate(raw_list, start=1):
        if isinstance(item, str):
            low = item.lower()
            field, op, value = 'text', 'contains', item
            rid = f'{prefix}{i}'
            reason = item
        elif isinstance(item, dict):
            item = copy.deepcopy(item)
            rid = str(first_key(item, ['id', 'rule_id', 'code'], f'{prefix}{i}'))
            field = str(first_key(item, ['field', 'variable', 'name', 'criterion'], 'text'))
            value = first_key(item, ['value', 'values', 'threshold', 'range', 'target'])
            op = str(first_key(item, ['op', 'operator', 'relation'], '')).lower().strip()
            if not op:
                if field.lower() in ('year', 'pub_year', 'publication_year') and isinstance(value, list) and len(value) == 2:
                    op = 'year_in_range'
                elif isinstance(value, list):
                    op = 'in'
                else:
                    op = 'eq'
            reason = first_key(item, ['reason', 'label', 'note', 'message'], '')
        else:
            continue
        out.append({'rule_id': rid, 'group': group, 'field': field, 'op': op, 'value': value,
                    'reason': str(reason or ''), 'text': item if isinstance(item, str) else ''})
    return out


def _ci(v):
    return norm_text(v).lower()


def apply_criterion(crit, src, time_range=None):
    field = crit.get('field', 'text')
    op = str(crit.get('op', 'eq')).lower()
    target = crit.get('value')
    actual = get_src_field(src, field)
    if field.lower() == 'text':
        actual = src.get('text', '')
    fl = field.lower()
    if fl in ('time_range', 'years', 'year_range', 'publication_years') and target is None:
        target = time_range
    unknown = actual is None
    passed = False
    if op in ('in', 'one_of', 'any_of'):
        vals = target if isinstance(target, list) else [target]
        if isinstance(actual, list):
            passed = any(_ci(a) in [_ci(v) for v in vals] for a in actual)
        else:
            passed = not unknown and _ci(actual) in [_ci(v) for v in vals]
    elif op in ('not_in', 'none_of'):
        vals = target if isinstance(target, list) else [target]
        passed = not unknown and _ci(actual) not in [_ci(v) for v in vals]
    elif op in ('eq', 'equals', '=='):
        passed = not unknown and _ci(actual) == _ci(target)
    elif op in ('ne', 'neq', '!='):
        passed = not unknown and _ci(actual) != _ci(target)
    elif op in ('contains', 'includes'):
        passed = not unknown and _ci(target) in _ci(actual)
    elif op in ('exists', 'present'):
        passed = not unknown and actual != ''
    elif op in ('absent', 'missing'):
        passed = unknown or actual == ''
    elif op in ('year_in_range', 'in_range', 'between'):
        rng = target if isinstance(target, list) and len(target) == 2 else (time_range or [None, None])
        year = parse_year(actual)
        now = _ci(actual)
        in_cn = bool(rng and rng[0] and re.search(r'((?:19|20)\d{2})\s*年?\s*(?:到|至|~|-|–|—)\s*((?:19|20)\d{2})', now))
        if year is not None and rng and rng[0] is not None and rng[1] is not None:
            passed = int(rng[0]) <= year <= int(rng[1])
        elif in_cn and rng and rng[0] is not None and rng[1] is not None:
            passed = bool(re.search(r'((?:19|20)\d{2})\s*年?\s*(?:到|至|~|-|–|—)\s*((?:19|20)\d{2})', now)) and str(rng[1]) in now
        else:
            unknown = year is None
    elif op in ('gte', 'ge', '>=', 'min'):
        try:
            passed = not unknown and float(actual) >= float(target)
        except (TypeError, ValueError):
            passed = False
    elif op in ('lte', 'le', '<=', 'max'):
        try:
            passed = not unknown and float(actual) <= float(target)
        except (TypeError, ValueError):
            passed = False
    elif op in ('gt', '>'):
        try:
            passed = not unknown and float(actual) > float(target)
        except (TypeError, ValueError):
            passed = False
    elif op in ('lt', '<'):
        try:
            passed = not unknown and float(actual) < float(target)
        except (TypeError, ValueError):
            passed = False
    elif op in ('regex', 'matches'):
        try:
            passed = not unknown and re.search(str(target), str(actual), re.I) is not None
        except re.error:
            passed = False
    else:
        passed = not unknown and _ci(actual) == _ci(target)
    return {'passed': bool(passed), 'unknown': bool(unknown), 'observed': actual}


FILE_REF_KEYS = ['file', 'path', 'filename', 'source_file', 'local_path', 'file_path', 'text_file']
FILE_TEXT_EXTS = ('.txt', '.md', '.markdown', '.csv', '.tsv', '.htm', '.html', '.json', '.jsonl')
FILE_MAX_BYTES = 4000000


def _safe_basename(ref):
    base = str(ref).replace('\\', '/').rsplit('/', 1)[-1].strip()
    return base[:160] if base else 'referenced_file'


def _html_to_text(text):
    import html as _html
    text = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', text)
    text = re.sub(r'(?s)<[^>]+>', '\n', text)
    try:
        text = _html.unescape(text)
    except Exception:
        pass
    return '\n'.join(ln.strip() for ln in text.splitlines() if ln.strip())


def _json_segments(segs):
    out = []
    if not isinstance(segs, list):
        return out
    for i, seg in enumerate(segs, start=1):
        if isinstance(seg, str) and seg.strip():
            out.append({'id': f'p{i}', 'text': seg.strip()})
        elif isinstance(seg, dict):
            txt = _text_from_value(first_key(seg, TEXT_KEYS + ['text', 'value'], ''))
            if txt.strip():
                keep = {k: seg[k] for k in ('id', 'page', 'paragraph', 'section', 'line', 'row') if k in seg}
                keep.setdefault('id', f'p{i}')
                keep['text'] = txt.strip()
                out.append(keep)
    return out


def _file_ref_error(raw, ref, reason):
    out = copy.deepcopy(raw)
    for key in FILE_REF_KEYS:
        out.pop(key, None)
    out['_referenced_file'] = _safe_basename(ref)
    out['file'] = _safe_basename(ref)
    out['status'] = 'error'
    out['error'] = reason
    return out


def _load_one_referenced(raw, ref, base_dir):
    if not isinstance(ref, str) or not ref.strip():
        return None, 'empty_file_reference'
    ref_s = ref.strip().replace('\\', '/')
    if '\x00' in ref_s or ref_s.startswith('/') or re.match(r'^[A-Za-z]:', ref_s) or '..' in [p for p in ref_s.split('/') if p]:
        return None, 'unsupported_file_reference'
    if base_dir is None:
        return None, 'referenced_file_unresolved'
    base_abs = Path(base_dir).resolve()
    full = (base_abs / ref_s).resolve()
    try:
        full.relative_to(base_abs)
    except ValueError:
        return None, 'unsupported_file_reference'
    if not full.is_file():
        return None, 'referenced_file_not_found'
    ext = full.suffix.lower()
    base = _safe_basename(ref_s)
    if ext == '.pdf':
        return None, 'pdf_text_not_extracted'
    if ext not in FILE_TEXT_EXTS:
        return None, 'unsupported_file_extension'
    try:
        with open(str(full), 'rb') as fh:
            data = fh.read(FILE_MAX_BYTES + 1)
    except OSError:
        return None, 'referenced_file_unreadable'
    over = len(data) > FILE_MAX_BYTES
    data = data[:FILE_MAX_BYTES]
    try:
        content = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        content = data.decode('utf-8', errors='replace')
    fields = {'_referenced_file': base, 'file': base}
    if over:
        fields['_referenced_file_truncated'] = True
    if ext in ('.htm', '.html'):
        content = _html_to_text(content)
        if not content:
            return None, 'empty_referenced_file'
        fields['text'] = content
    elif ext == '.json':
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return None, 'referenced_file_unreadable'
        if isinstance(parsed, dict):
            for mk in ('title', 'year', 'authors', 'doi', 'venue', 'journal', 'population', 'design', 'study_design', 'url'):
                if mk in parsed and not raw.get(mk):
                    raw[mk] = copy.deepcopy(parsed[mk])
            txt = _extract_source_text(parsed)
            segs = _json_segments(parsed.get('segments'))
            if txt:
                fields['text'] = txt
            if segs:
                fields['segments'] = segs
            if not txt and not segs:
                fields['text'] = json.dumps(parsed, ensure_ascii=False)
        else:
            fields['text'] = json.dumps(parsed, ensure_ascii=False)
    elif ext == '.jsonl':
        segs = []
        for i, line in enumerate([ln.strip() for ln in content.splitlines() if ln.strip()], start=1):
            txt_line = ''
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                obj = None
                txt_line = line
            if isinstance(obj, dict):
                txt_line = (_extract_source_text(obj) or _text_from_value(first_key(obj, ['value', 'line', 'sentence'], ''))
                            or json.dumps(obj, ensure_ascii=False))
            elif isinstance(obj, str):
                txt_line = obj
            elif obj is not None:
                txt_line = json.dumps(obj, ensure_ascii=False)
            if txt_line.strip():
                segs.append({'id': f'L{i}', 'text': txt_line.strip()})
        if not segs:
            return None, 'empty_referenced_file'
        fields['segments'] = segs
    else:
        if not content.strip():
            return None, 'empty_referenced_file'
        fields['text'] = content
    if not (str(fields.get('text', '')).strip() or fields.get('segments')):
        return None, 'empty_referenced_file'
    return fields, None


def _load_referenced_files(raw_sources, base_dir):
    # Resolve relative file references (text/markdown/csv/html/json/jsonl) inside the case directory.
    loaded = []
    for item in raw_sources:
        if not isinstance(item, dict):
            loaded.append(item)
            continue
        ref_key = None
        for k in FILE_REF_KEYS:
            if k in item and item.get(k) not in (None, ''):
                ref_key = k
                break
        if ref_key is None:
            loaded.append(item)
            continue
        raw = copy.deepcopy(item)
        ref_val = raw.pop(ref_key)
        for k in FILE_REF_KEYS:
            raw.pop(k, None)
        if isinstance(ref_val, dict):
            ref_val = first_key(ref_val, ['name', 'file', 'path', 'filename'], '')
        has_inline = bool(_extract_source_text(raw).strip()) or bool(isinstance(raw.get('segments'), list) and raw.get('segments'))
        if has_inline:
            base = _safe_basename(ref_val) if isinstance(ref_val, str) and ref_val.strip() else ''
            if base:
                raw['_referenced_file'] = base
                raw['file'] = base
            loaded.append(raw)
            continue
        fields, err = _load_one_referenced(raw, ref_val, base_dir)
        if err:
            loaded.append(_file_ref_error(raw, ref_val if isinstance(ref_val, str) else '', err))
        else:
            raw.update(fields)
            loaded.append(raw)
    return loaded


def normalize_case(case, allow_empty_question=False, case_id_override=None, base_dir=None):
    if not isinstance(case, dict):
        raise SynthError('case must be a JSON object')
    c = copy.deepcopy(case)
    cid = case_id_override or str(first_key(c, ['case_id', 'id', 'caseId', 'caseID'], 'CASE-001'))
    q_raw = first_key(c, ['question', 'research_question', 'researchQuestion', 'query', 'prompt', 'topic'])
    placeholder = False
    if not isinstance(q_raw, str) or not q_raw.strip():
        if not allow_empty_question:
            raise SynthError('research question is missing; supply question/research_question or pass --allow-empty-question')
        question = 'PLACEHOLDER research question: summarize the supplied evidence.'
        placeholder = True
    else:
        question = q_raw.strip()
    time_range = None
    tr = first_key(c, ['time_range', 'timeRange', 'year_range', 'years'])
    if isinstance(tr, list) and len(tr) == 2:
        a, b = parse_year(tr[0]), parse_year(tr[1])
        if a and b and a <= b:
            time_range = [a, b]
    if time_range is None:
        time_range = parse_time_range(question)
    contract = first_key(c, ['output_contract', 'outputContract', 'contract'], {})
    if not isinstance(contract, dict):
        contract = {}
    raw_sources = []
    for key in SOURCE_KEYS:
        if isinstance(c.get(key), list):
            raw_sources = c[key]
            break
    if not raw_sources:
        for alt in ('data', 'records', 'items'):
            if isinstance(c.get(alt), list):
                raw_sources = c[alt]
                break
    raw_sources = _load_referenced_files(raw_sources, base_dir)
    sources = [normalize_source(r, i) for i, r in enumerate(raw_sources, start=1)]
    duplicates = mark_duplicates(sources)
    includes = normalize_criteria_list(first_key(c, ['inclusion_criteria', 'include_criteria', 'criteria_include', 'inclusion'], []), 'INC', 'include')
    if isinstance(c.get('eligibility'), dict):
        includes += normalize_criteria_list(c['eligibility'].get('include', []), 'INC', 'include')
    excludes = normalize_criteria_list(first_key(c, ['exclusion_criteria', 'exclude_criteria', 'criteria_exclude', 'exclusion'], []), 'EXC', 'exclude')
    if isinstance(c.get('eligibility'), dict):
        excludes += normalize_criteria_list(c['eligibility'].get('exclude', []), 'EXC', 'exclude')
    rules = c.get('rules') if isinstance(c.get('rules'), dict) else {}
    rules = copy.deepcopy(rules)
    notes = first_key(rules, ['text_notes', 'notes'], None)
    if notes is None:
        notes = first_key(c, ['text_criteria_notes', 'text_notes'], [])
    if isinstance(notes, str):
        notes = [notes]
    rules['text_notes'] = [str(n) for n in notes] if isinstance(notes, list) else []
    config = c.get('config') if isinstance(c.get('config'), dict) else {}
    config = copy.deepcopy(config)
    config.setdefault('max_candidates', 50)
    config.setdefault('max_search_calls', 8)
    config.setdefault('max_evidence_per_source', 12)
    tool_log = first_key(c, ['tool_log', 'toolLog', 'search_log', 'retrieval_log'], [])
    if not isinstance(tool_log, list):
        tool_log = []
    deliverables = first_key(c, ['deliverables', 'deliverable', 'tasks'], [])
    if isinstance(deliverables, str):
        deliverables = [deliverables]
    constraints = first_key(c, ['constraints', 'limits', 'bounds', 'budget_constraints'], [])
    candidates = first_key(c, ['candidates', 'options', 'proposals', 'pilot_options', 'proposed_options'], [])
    return {
        'case_id': cid, 'question': question, 'question_placeholder': placeholder,
        'time_range': time_range, 'output_contract': contract,
        'sources': sources, 'duplicates': duplicates,
        'criteria': {'include': includes, 'exclude': excludes},
        'rules': rules, 'config': config, 'tool_log': copy.deepcopy(tool_log),
        'deliverables_raw': deliverables if isinstance(deliverables, list) else [],
        'constraints_raw': copy.deepcopy(constraints),
        'candidates_raw': copy.deepcopy(candidates),
        'title': str(first_key(c, ['title', 'name'], '')),
        'raw_keys': sorted(str(k) for k in c.keys()),
    }


def screen_sources(nc):
    '''Apply criteria to non-failed, non-duplicate sources. Returns (included, excluded).'''
    included, excluded = [], []
    inc_rules = nc['criteria']['include']
    exc_rules = nc['criteria']['exclude']
    tr = nc.get('time_range')
    for src in nc['sources']:
        if src['failed'] or src.get('duplicate_of'):
            continue
        reasons = []
        checks = []
        for crit in inc_rules:
            res = apply_criterion(crit, src, tr)
            checks.append({'rule_id': crit['rule_id'], 'group': 'include', 'passed': res['passed'],
                           'unknown': res['unknown'], 'observed': _jsonable(res['observed']),
                           'expected': _jsonable(crit.get('value')), 'op': crit['op'], 'field': crit['field']})
            if not res['passed']:
                label = crit.get('reason') or f"{crit['rule_id']} not met: {crit['field']} {crit['op']} {crit.get('value')}"
                reasons.append({'rule_id': crit['rule_id'], 'group': 'include',
                                'reason': f"{crit['rule_id']}: {label}",
                                'field': crit['field'], 'observed': _jsonable(res['observed'])})
        for crit in exc_rules:
            res = apply_criterion(crit, src, tr)
            checks.append({'rule_id': crit['rule_id'], 'group': 'exclude', 'passed': res['passed'],
                           'unknown': res['unknown'], 'observed': _jsonable(res['observed']),
                           'expected': _jsonable(crit.get('value')), 'op': crit['op'], 'field': crit['field']})
            if res['passed']:
                label = crit.get('reason') or f"matched exclusion rule {crit['rule_id']}"
                reasons.append({'rule_id': crit['rule_id'], 'group': 'exclude',
                                'reason': f"{crit['rule_id']}: {label}",
                                'field': crit['field'], 'observed': _jsonable(res['observed'])})
        src['criteria_checks'] = checks
        src['screening_reasons'] = reasons
        if reasons:
            excluded.append({'source_id': src['id'], 'orig_id': src['orig_id'], 'title': src['title'],
                             'year': src['year'], 'reasons': reasons})
        else:
            included.append(src)
    return included, excluded


def _jsonable(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return str(value)


# ---------------------------------------------------------------------------
# question understanding, decomposition and search planning
# ---------------------------------------------------------------------------
META_CONCEPTS = {'mechanism', 'gap', 'comparison', 'noeffect', 'effect', 'quantity', 'boundary',
                 'protocol', 'constraint', 'trend'}


def is_zh(text):
    return bool(re.search(r'[\u4e00-\u9fff]', text or ''))


def format_time_range(time_range):
    if time_range and len(time_range) == 2 and time_range[0] is not None:
        return f'{time_range[0]}-{time_range[1]}'
    return 'unspecified'


_VERB_EN = (r'(?:improve[sd]?|reduc(?:e[sd]?|tion)|lower(?:s|ed)?|increase[sd]?|enhance[sd]?|affect[s]?|'
            r'influence[sd]?|impact[s]?|change[sd]?|boost[sd]?|decrease[sd]?|prevent[sd]?|promote[sd]?|'
            r'lead to|result in|cause[sd]?|predict[sd]?|mitigate[sd]?|modulate[sd]?)')
_ENTITY_SPLIT_RE = re.compile(r'\b(?:compared\s+(?:with|to)|versus|vs\.?|relative\s+to|and what|and which)\b|相比|对比|以及|\?|？|。', re.I)
_POP_SPLIT_RE = re.compile(r'\s+(?:in|among)\s+(?:adults|patients|children|women|men|participants|subjects|people|mice|rats|older)\b', re.I)


def _clean_entity(text, max_words=8):
    t = norm_text(text)
    t = _ENTITY_SPLIT_RE.split(t)[0]
    t = _POP_SPLIT_RE.split(t)[0]
    t = t.split(',')[0]
    words = t.split()
    if len(words) > max_words:
        t = ' '.join(words[:max_words])
    return t.strip(' ,.;:?!()[]"').strip(chr(39))


def extract_question_entities(question):
    # Heuristic extraction of question focus entities (intervention, comparator, outcome, population).
    raw = norm_text(question)
    out = {'intervention': '', 'comparator': '', 'outcome': '', 'population': ''}
    if not raw:
        return out
    q = raw.rstrip('?？.。 ')
    if not is_zh(raw):
        m = re.search(r'\b(?:does|do|can|could|is|are|will|would|should|did)\s+(.{2,70}?)\s+' + _VERB_EN + r'\s+(.{2,60})', q, re.I)
        if m:
            out['intervention'] = _clean_entity(m.group(1))
            out['outcome'] = _clean_entity(m.group(2))
        else:
            m2 = re.search(r'\b(?:effect|effects|impact|influence|role|efficacy|effectiveness)\s+of\s+(.{2,60}?)\s+(?:on|in|for)\s+(.{2,60})', q, re.I)
            if m2:
                out['intervention'] = _clean_entity(m2.group(1))
                out['outcome'] = _clean_entity(m2.group(2))
            else:
                m3 = re.search(r'(' + _VERB_EN + r')\s+(?:\w+\s+){0,2}?(.{2,50}?)\s+(?:in|among|for)\s', q, re.I)
                if m3:
                    out['outcome'] = _clean_entity(m3.group(2))
        m = re.search(r'\b(?:compared\s+(?:with|to)|versus|vs\.?|relative\s+to|against)\s+(.{2,60}?)(?:\s*[,;?]|\s+(?:in|among|for)\b|$)', q, re.I)
        if m:
            out['comparator'] = _clean_entity(m.group(1))
        m = re.search(r'\b(?:in|among)\s+([^,;?]{3,70})', q, re.I)
        if m:
            out['population'] = _clean_entity(m.group(1), 10)
    else:
        m = re.search(r'(?:^|[,;:!?、\s])([^,;:!?]{2,30}?)(?:相比|对比|较|与)([^,;:!?]{2,30}?)(?:能否|是否|能|可以|可|会|显著|更有效|更)?(?:地)?(?:更有效|有效)?(?:地)?(?:降低|提高|改善|减少|增加|增强|提升|影响|调节|缓解)([^,;:!?]{1,30})', q)
        if m:
            out['intervention'] = _clean_entity(m.group(1))
            out['comparator'] = _clean_entity(m.group(2))
            out['outcome'] = _clean_entity(m.group(3))
        else:
            m = re.search(r'(?:能否|是否|能|可以|会|显著|更有效|有效|地)*(?:降低|提高|改善|减少|增加|增强|提升|影响|调节|缓解)([^,;:!?]{1,30})', q)
            if m:
                out['outcome'] = _clean_entity(m.group(1))
            if not out['intervention']:
                m = re.search(r'(?:^|[,;:!?\s])([^,;:!?]{2,30}?)(?:相比|对比)', q)
                if m:
                    out['intervention'] = _clean_entity(m.group(1))
        m = re.search(r'在([^,;:!?]{2,30}?)(?:中|患者|人群|成人)', raw)
        if m:
            out['population'] = _clean_entity(m.group(1))
        if not out['intervention']:
            m = re.search(r'([^,;:!?]{2,30}?)(?:相比|对比)', q)
            if m:
                out['intervention'] = _clean_entity(m.group(1))
    return out


def parse_features(nc):
    q = nc['question']
    low = norm_text(q).lower()
    concepts = concepts_in(low)
    entities = extract_question_entities(q)
    fam_concepts = [c for c in concepts if c in OUTCOME_FAMILIES]
    outcome_like = fam_concepts or [c for c in concepts if c == 'safety']
    ent_concepts = [c for c in concepts if c in ENTITY_CONCEPTS and c not in ('placebo', 'diabetes')]
    non_meta = [c for c in concepts if c not in META_CONCEPTS]
    focus = []
    for c in outcome_like + ent_concepts + non_meta:
        if c not in focus:
            focus.append(c)
    if not focus:
        toks = [w for w in tokenize(low) if len(w) >= 3 and w not in STOP_EN][:4]
        focus = toks or ['evidence']
    outcomes = [fam for fam, phrases in OUTCOME_FAMILIES.items() if any(phrase_in(low, p) for p in phrases)]
    if not outcomes:
        outcomes = [c for c in focus if c in OUTCOME_FAMILIES]
    if not outcomes:
        qfam = detect_family(low)
        if qfam == 'general' and entities.get('outcome'):
            toks = [w for w in re.findall(r'[a-z][a-z\-]+', entities['outcome'].lower()) if w not in STOP_PHRASE and w not in STOP_EN and len(w) > 2]
            if toks:
                qfam = '_'.join(toks[:3])
        if qfam != 'general':
            outcomes = [qfam]
    zh = is_zh(q)
    q_low = low
    deliverables = []
    for d in nc.get('deliverables_raw') or []:
        d_norm = norm_text(d).lower().replace('-', '_').replace(' ', '_')
        if d_norm and d_norm not in deliverables:
            deliverables.append(d_norm)
    if concepts_in(low) and 'protocol' in concepts:
        deliverables.append('screening_protocol')
    if any(phrase_in(low, p) for p in CONCEPTS['constraint'] + ['propose one', 'propose a', 'pilot', 'candidate', 'proposal', '推荐', '提案', '候选', '试点']) or nc.get('constraints_raw') or nc.get('candidates_raw'):
        deliverables.append('bounded_proposal')
    if 'trend' in concepts or any(phrase_in(low, p) for p in CONCEPTS['trend']):
        deliverables.append('trend_analysis')
    seen = []
    for d in deliverables:
        if d not in seen:
            seen.append(d)
    deliverables = seen or ['evidence_synthesis']
    asks_mechanism = ('mechanism' in concepts) or bool(re.search(r'机制|mechanism|how does|why does', q_low))
    asks_safety = ('safety' in concepts) or bool(re.search(r'safety|adverse|安全|不良', q_low))
    asks_gap = ('gap' in concepts) or bool(re.search(r'空白|unknown|unclear|gap|future research|further research', q_low))
    asks_conflict = bool(re.search(r'conflict|inconsisten|disagree|contradict|矛盾|分歧|不一致|差异', q_low)) or ('noeffect' in concepts)
    asks_scope = True
    slots = {
        'time_range': nc.get('time_range'),
        'comparison': ('comparison' in concepts) or bool(re.search(r'compared|versus|\bvs\b|相比|对比|对照', q_low)),
        'outcomes': outcomes,
        'focus_concepts': focus,
        'asks_mechanism': asks_mechanism,
        'asks_safety': asks_safety,
        'asks_gap': asks_gap,
        'asks_conflict': asks_conflict,
        'deliverables': deliverables,
        'language': 'zh' if zh else 'en',
        'primary_outcome': focus[0] if focus else '',
        'entities': entities,
        'intervention': entities.get('intervention', ''),
        'comparator': entities.get('comparator', ''),
        'outcome_phrase': entities.get('outcome', ''),
        'population': entities.get('population', ''),
    }
    task_profile = {
        'question_language': 'zh' if zh else 'en',
        'concepts_detected': concepts,
        'outcome_families': outcomes,
        'task_types': [],
        'deliverables': deliverables,
        'prospective_protocol_requested': 'screening_protocol' in deliverables or bool(nc['criteria']['include'] or nc['criteria']['exclude']),
        'bounded_proposal_requested': 'bounded_proposal' in deliverables,
        'trend_requested': 'trend_analysis' in deliverables,
        'constraints_provided': bool(nc.get('constraints_raw')),
        'candidates_provided': bool(nc.get('candidates_raw')),
        'source_count_raw': len(nc.get('sources', [])),
        'question_entities': entities,
    }
    task_profile['task_types'] = [d for d in deliverables if d in ('screening_protocol', 'bounded_proposal', 'trend_analysis')]
    return {'low': low, 'concepts': concepts, 'focus': focus, 'outcomes': outcomes, 'zh': zh,
            'slots': slots, 'task_profile': task_profile, 'entities': entities,
            'asks_mechanism': asks_mechanism, 'asks_safety': asks_safety, 'asks_gap': asks_gap,
            'asks_conflict': asks_conflict}


def _concept_label(concept, zh):
    phrases = CONCEPTS.get(concept, [concept])
    if zh:
        for p in phrases:
            if is_zh(p):
                return p
    return phrases[0]


def _term(kind, term):
    return {'kind': kind, 'term': term}


def build_focus(nc, feats=None):
    feats = feats or parse_features(nc)
    return list(feats['focus'])


def build_terms(nc, feats=None):
    feats = feats or parse_features(nc)
    focus = feats['focus'][:4]
    terms = [_term('concept', c) if c in CONCEPTS else _term('phrase', str(c)) for c in focus]
    ents = feats.get('entities') or {}
    for key in ('intervention', 'comparator', 'outcome'):
        raw = norm_text(ents.get(key, ''))
        val = raw.lower()
        if not val or len(val) < 3:
            continue
        labels = [norm_text(render_term(t, feats['zh'])).lower() for t in terms]
        if any(val == lb or (lb and len(lb) >= 2 and lb in val) for lb in labels):
            continue
        terms.append(_term('phrase', raw))
    for extra in ['comparison', 'effect', 'noeffect', 'boundary']:
        if extra in feats['concepts'] and extra not in focus:
            terms.append(_term('concept', extra))
    if not terms:
        for w in (focus or feats['focus']):
            terms.append(_term('phrase', str(w)))
    return terms


def render_term(term, zh=False):
    kind = term.get('kind', 'concept')
    val = term.get('term', '')
    if kind == 'concept' and val in CONCEPTS:
        return _concept_label(val, zh)
    return val


def render_query(terms, slots, nc=None):
    zh = bool(slots and slots.get('language') == 'zh')
    parts = []
    for t in terms:
        text = render_term(t, zh)
        if text and text not in parts:
            parts.append(text)
    query = ' '.join(parts) if zh else ' AND '.join(parts)
    tr = slots.get('time_range') if isinstance(slots, dict) else None
    if tr:
        query = f'{query} ({tr[0]}-{tr[1]})'
    return query.strip()


def decompose(nc, feats=None):
    feats = feats or parse_features(nc)
    zh = feats['zh']
    focus = feats['focus'][:3]
    label = _concept_label(focus[0], zh) if focus else 'the outcome'
    tr = nc.get('time_range')
    tr_txt = format_time_range(tr)
    pop = ''
    pop_m = re.search(r'(?:in|among)\s+([a-z0-9 \-]{3,50}?)(?:\s*[,?]|\s+with\s+|\s+compared)', feats['low'])
    if zh:
        m = re.search(r'在([^，。？?]{2,30}?)(?:中|患者)', nc['question'])
        pop = m.group(1) if m else ''
    elif pop_m:
        pop = pop_m.group(1).strip()
    base = f"{label} ({tr_txt})" if tr else label
    ent = feats.get('entities') or {}
    inter = norm_text(ent.get('intervention'))
    comp = norm_text(ent.get('comparator'))
    outc = norm_text(ent.get('outcome')) or label
    if zh:
        qtxt = {
            'scope': (f"范围与定义：现有材料覆盖哪些人群、干预/对照与结局？针对{inter}与{comp or '对照'}在{outc}上的比较（{tr_txt}）。"
                      if inter else f"范围与定义：现有材料覆盖哪些人群、比较与结局？聚焦{label}（{tr_txt}）。"),
            'mechanism': (f"机制：来源如何解释{inter}影响{outc}的机制或中介路径？"
                          if inter else f"机制：来源对{label}给出了哪些机制或中介路径的解释？"),
            'effect': (f"效应：{inter}相比{comp or '对照'}对{outc}的方向、幅度与确定性如何（{tr_txt}）？"
                       if inter else f"效应：证据对{label}的方向、幅度与确定性是什么（{tr_txt}）？"),
            'conflict': (f"冲突与一致性：来源在{outc}上（{inter}对比{comp or '对照'}）哪里不一致，哪些研究层面因素可解释分歧？"
                         if inter else f"冲突与一致性：来源在{label}上哪里不一致，哪些研究层面因素可解释分歧？"),
            'gap': (f"证据空白与边界：{inter}与{outc}方面还有什么未知或研究不足？"
                    if inter else f"证据空白与边界：{label}方面还有什么未知或研究不足？"),
        }
    else:
        qtxt = {
            'scope': (f"Scope and definitions: which populations, comparators and outcomes does the supplied evidence cover for {inter} versus {comp or 'comparator'} on {outc} ({tr_txt})?"
                      if inter else f"Scope and definitions: which populations, comparisons and outcomes are covered by the evidence on {base}?"),
            'mechanism': (f"Mechanism: what mechanisms or mediators explain the reported effect of {inter} on {outc}?"
                          if inter else f"Mechanism: what mechanisms or mediators explain effects on {base}?"),
            'effect': (f"Effect: what are the direction, magnitude and certainty of the quantitative effect of {inter} versus {comp or 'comparator'} on {outc} ({tr_txt})?"
                       if inter else f"Effect: what is the direction, magnitude and certainty of the quantitative effect on {base}?"),
            'conflict': (f"Conflict and consistency: where do sources disagree on {outc} for {inter} versus {comp or 'comparator'}, and which study-level factors explain the disagreement?"
                         if inter else f"Conflict and consistency: where do sources disagree on {base}, and which study-level factors explain the disagreement?"),
            'gap': (f"Evidence gaps and boundaries: what remains unknown or under-studied about {inter} and {outc}?"
                    if inter else f"Evidence gaps and boundaries: what remains unknown or under-studied about {base}?"),
        }

    def mk(sid, dim, role, text, deps, terms):
        return {'sub_question_id': sid, 'dimension': dim, 'role': role, 'question': text,
                'depends_on': deps, 'terms': terms, 'answer_status': 'pending'}

    f_terms = [_term('concept', c) if c in CONCEPTS else _term('phrase', str(c)) for c in focus] or [_term('phrase', 'evidence')]
    _labels = [norm_text(render_term(t, zh)).lower() for t in f_terms]
    for _key in ('intervention', 'comparator', 'outcome'):
        _raw = norm_text(ent.get(_key))
        _val = _raw.lower()
        if _val and len(_val) >= 3 and not any(_val == lb or (lb and len(lb) >= 2 and lb in _val) for lb in _labels):
            f_terms.append(_term('phrase', _raw))
            _labels.append(_val)
    sq1 = mk('SQ1', 'scope', 'scoping', qtxt['scope'],
             [], f_terms + [_term('concept', 'comparison')] if 'comparison' not in focus else f_terms)
    sq2 = mk('SQ2', 'mechanism', 'mechanism', qtxt['mechanism'],
             ['SQ1'], f_terms + [_term('concept', 'mechanism')])
    sq3 = mk('SQ3', 'effect', 'effect', qtxt['effect'],
             ['SQ1'], f_terms + [_term('concept', 'effect'), _term('concept', 'quantity')])
    sq4 = mk('SQ4', 'conflict', 'conflict', qtxt['conflict'],
             ['SQ2', 'SQ3'], f_terms + [_term('concept', 'noeffect'), _term('concept', 'boundary')])
    sq5 = mk('SQ5', 'gap', 'gap', qtxt['gap'],
             ['SQ2', 'SQ3', 'SQ4'], f_terms + [_term('concept', 'gap')])
    sqs = [sq1, sq2, sq3, sq4, sq5]
    operational = []
    oq_i = 1
    for d in feats['slots']['deliverables']:
        if d == 'screening_protocol':
            operational.append({'operational_id': f'OQ-{oq_i:03d}', 'deliverable': d, 'dimension': 'screening',
                                'question': f"Which records satisfy the prospective eligibility rules, which are excluded and why, and how many duplicate or unavailable records are removed? (time window {tr_txt})"})
            oq_i += 1
            operational.append({'operational_id': f'OQ-{oq_i:03d}', 'deliverable': d, 'dimension': 'screening',
                                'question': 'Are the search strategy, screening criteria and extraction form fully specified in advance so the review is reproducible?'})
            oq_i += 1
        if d == 'bounded_proposal':
            operational.append({'operational_id': f'OQ-{oq_i:03d}', 'deliverable': d, 'dimension': 'proposal',
                                'question': 'Which candidate options satisfy every hard constraint, which violate a constraint, and where is evidence insufficient to verify feasibility?'})
            oq_i += 1
            operational.append({'operational_id': f'OQ-{oq_i:03d}', 'deliverable': d, 'dimension': 'proposal',
                                'question': 'What is the single recommended option within hard constraints, and which unresolved evidence gaps bound that recommendation?'})
            oq_i += 1
        if d == 'trend_analysis':
            operational.append({'operational_id': f'OQ-{oq_i:03d}', 'deliverable': d, 'dimension': 'trend',
                                'question': f"How do included sources and evidence rows distribute by year across {tr_txt}, and which years are uncovered?"})
            oq_i += 1
    slots = copy.deepcopy(feats['slots'])
    slots['question_type'] = 'prospective_protocol_and_synthesis' if feats['slots']['deliverables'] != ['evidence_synthesis'] else 'evidence_synthesis'
    slots['population'] = pop or (feats.get('entities') or {}).get('population', '')
    return {'sub_questions': sqs, 'slots': slots, 'question_types': feats['slots']['deliverables'],
            'operational_questions': operational, 'task_profile': feats['task_profile']}


def plan_searches(nc, decomposition):
    sqs = decomposition.get('sub_questions', []) if isinstance(decomposition, dict) else []
    slots = decomposition.get('slots', {}) if isinstance(decomposition, dict) else {}
    config = nc.get('config') if isinstance(nc.get('config'), dict) else {}
    rules = nc.get('rules') if isinstance(nc.get('rules'), dict) else {}
    queries = []
    seen = []
    for i, sq in enumerate(sqs, start=1):
        qid = f'Q{i}'
        terms = sq.get('terms') or build_terms(nc)
        query = render_query(terms, slots, nc)
        key = norm_text(query).lower()
        tset = {norm_text(render_term(t, bool(slots.get('language') == 'zh'))).lower() for t in terms if isinstance(t, dict)}
        tset.discard('')
        entry = {'query_id': qid, 'sub_question_id': sq.get('sub_question_id', f'SQ{i}'),
                 'dimension': sq.get('dimension', ''), 'query': query, 'terms': terms,
                 'status': 'planned', 'dedup_of': None}
        match = None
        for prev_id, prev_key, prev_tset in seen:
            if (key and key == prev_key) or (tset and prev_tset and tset < prev_tset) or (tset and tset == prev_tset):
                match = prev_id
                break
        if match:
            entry['status'] = 'deduplicated'
            entry['dedup_of'] = match
            entry['reason'] = 'query terms already covered by ' + match
        elif key or tset:
            seen.append((qid, key, tset))
        queries.append(entry)
    planned = [q for q in queries if q['status'] == 'planned']
    dedup_count = len(queries) - len(planned)
    edges = []
    for sq in sqs:
        sid = sq.get('sub_question_id')
        for dep in sq.get('depends_on', []) or []:
            edges.append({'from': dep, 'to': sid})
    sq_by_id = {sq.get('sub_question_id'): sq for sq in sqs}
    levels = {}

    def level_of(sid, stack=None):
        if sid in levels:
            return levels[sid]
        stack = stack or []
        if sid in stack:
            return 0
        deps = [d for d in (sq_by_id.get(sid, {}).get('depends_on') or []) if d in sq_by_id]
        lvl = 0 if not deps else 1 + max(level_of(d, stack + [sid]) for d in deps)
        levels[sid] = lvl
        return lvl

    for sq in sqs:
        level_of(sq.get('sub_question_id'))
    waves = []
    if levels:
        for lvl in range(0, max(levels.values()) + 1):
            qids = [q['query_id'] for q in queries if q['status'] == 'planned'
                    and levels.get(q['sub_question_id']) == lvl]
            sids = [sq.get('sub_question_id') for sq in sqs if levels.get(sq.get('sub_question_id')) == lvl]
            if sids:
                waves.append({'wave': len(waves), 'level': lvl, 'sub_question_ids': sids,
                              'queries': qids, 'parallel': len(qids) > 1})
    max_calls = config.get('max_search_calls', 8)
    try:
        max_calls = int(max_calls)
    except (TypeError, ValueError):
        max_calls = 8
    notes = rules.get('text_notes', [])
    if isinstance(notes, str):
        notes = [notes]
    return {
        'queries': queries,
        'dependency_edges': len(edges),
        'dependency_graph': edges,
        'deduplicated_queries': dedup_count,
        'waves': waves,
        'text_criteria_notes': list(notes),
        'budget': {'max_search_calls': max_calls, 'planned_search_calls': len(planned),
                   'deduplicated_queries': dedup_count, 'max_candidates': config.get('max_candidates', 50),
                   'within_budget': len(planned) <= max_calls},
        'strategy_notes': [
            'queries are derived from the question concepts and sub-question dimensions, not from a fixed template',
            'dependent sub-questions run only after their prerequisite waves',
            'duplicate queries are collapsed and counted against the plan budget',
        ],
    }


# ---------------------------------------------------------------------------
# quantitative and qualitative evidence extraction
# ---------------------------------------------------------------------------
LOWER_IS_BETTER = {'hba1c', 'weight', 'inflammation', 'mortality', 'cost', 'latency'}
HIGHER_IS_BETTER = {'remission', 'response', 'capacity', 'efficiency', 'yield', 'stability', 'accuracy', 'strength'}
NOEFFECT_PATTERNS = ['no significant difference', 'no significant', 'not significant', 'no statistically significant',
                     'not statistically significant', 'no difference', 'no benefit', 'no change', 'no detectable',
                     'no effect', 'no improvement', 'unchanged', 'did not differ', 'did not change', 'failed to improve',
                     'failed to show', 'did not improve', 'not improved', 'ineffective', 'not superior', 'comparable',
                     'equivalent', 'similar', 'declined', 'decline', '无显著差异', '无统计学差异', '无明显差异',
                     '无差异', '未见差异', '无效', '无改善', '相当']
NUM_RE = r'[-+]?\d+(?:\.\d+)?'


def detect_family(low):
    for fam, phrases in OUTCOME_FAMILIES.items():
        if any(phrase_in(low, p) for p in phrases):
            return fam
    # generic outcome noun phrase fallback; rejects comparison boilerplate such as "trials shorter than 12 weeks"
    candidates = []
    for m in re.finditer(r'(?:improved|improves|increase[ds]?|reduce[ds]?|decrease[ds]?|enhance[ds]?|boost(?:ed|s)?|lower(?:ed|s)?|'
                         r'higher|greater|better|change[ds]?|effect on|effects on|outcome[s]? (?:of|on)|impact on|on|for)\s+([a-z][a-z \-/]{2,48})', low):
        segment = re.split(r'[.,;:()]| compared | versus | vs | than | in | among | with | at | over | after | before ', m.group(1))[0]
        toks = [w for w in re.findall(r'[a-z][a-z\-]+', segment) if w not in STOP_PHRASE and w not in STOP_EN and len(w) > 2]
        if toks:
            candidates.append('_'.join(toks[:3]))
    if candidates:
        return candidates[0]
    return 'general'


def extract_metrics(text, family_hint=None):
    raw = norm_text(text)
    low = raw.lower()
    low = low.replace('≤', '<=').replace('≥', '>=').replace('–', '-').replace('—', '-')
    family = detect_family(low)
    if family_hint and family_hint not in OUTCOME_FAMILIES and family != 'safety' and family not in OUTCOME_FAMILIES:
        family = family_hint
    out = {'metric': 'qualitative', 'value': None, 'unit': '', 'ci_low': None, 'ci_high': None,
           'sample_size': None, 'study_count': None, 'p_value': None, 'effect_phrase': '',
           'metric_family': family, 'direction': 'supports', 'significant': 'not_reported',
           'has_quantitative': False, 'ci_excludes_null': None}
    ci_span = None
    m_ci = re.search(r'(?:95\s*%\s*(?:ci|confidence interval)|confidence interval|\bci\b)\s*[:=,]?\s*[\[(]?\s*(' + NUM_RE + r')\s*%?\s*'
                     r'(?:to|,|~|至|到|-)\s*(' + NUM_RE + r')\s*%?\s*[\])]?', low)
    if m_ci:
        a, b = float(m_ci.group(1)), float(m_ci.group(2))
        if a <= b:
            out['ci_low'], out['ci_high'] = a, b
            ci_span = m_ci.span()
    m_n = re.search(r'(?<![a-z])n\s*=\s*(\d+)', low) or re.search(r'(\d+)\s+(?:participants|patients|subjects|samples|records)\b', low)
    if m_n:
        out['sample_size'] = int(m_n.group(1))
    m_st = re.search(r'(\d+)\s+(?:randomi[sz]ed\s+)?(?:trials|studies|experiments|rcts)\b', low)
    if m_st:
        out['study_count'] = int(m_st.group(1))
    m_p = re.search(r'(?<![a-z])p(?:\s*-\s*value|\s+value)?\s*(<=|>=|<|>|=)\s*(\d*\.?\d+)', low)
    if m_p:
        op, pnum = m_p.group(1), float(m_p.group(2))
        out['metric'] = 'p_value'
        out['p_value'] = op + (m_p.group(2))
        out['value'] = pnum
        out['unit'] = 'p'
        out['effect_phrase'] = m_p.group(0)
        out['has_quantitative'] = True
        if (op in ('<', '<=') and pnum <= 0.05) or (op == '=' and pnum < 0.05):
            out['significant'] = 'significant'
        else:
            out['significant'] = 'not_significant'
    else:
        m_ratio = re.search(r'(risk ratio|odds ratio|hazard ratio|relative risk|rate ratio|response ratio)\s*'
                            r'(?:of|was|is|=|:|,)?\s*(' + NUM_RE + r')', low)
        m_ratio_abbr = re.search(r'\b(RR|OR|HR)\b\s*(?:of|=|:)?\s*(' + NUM_RE + r')', raw)
        m_md = re.search(r'(weighted mean difference|standardized mean difference|mean difference|\bwmd\b|\bsmd\b)\s*'
                         r'(?:of|was|is|=|:|,)?\s*(' + NUM_RE + r')\s*(%)?', low)
        m_abs = None
        for m in re.finditer(r'(' + NUM_RE + r')\s*(mAh/g|Wh/kg|MPa|GPa|nm|mm|um|mg/L|°C|hours|h)\b', raw):
            if ci_span and ci_span[0] <= m.start() <= ci_span[1]:
                continue
            m_abs = m
            break
        m_pct = None
        for m in re.finditer(r'(' + NUM_RE + r')\s*(%)', raw):
            if ci_span and ci_span[0] <= m.start() <= ci_span[1]:
                continue
            if m.group(1) == '95' and re.match(r'\s*ci\b', low[m.end():m.end() + 5] or ''):
                continue
            if ci_span and ci_span[0] <= m.start() + len(m.group(0)) <= ci_span[1]:
                continue
            m_pct = m
            break
        m_evt = re.search(r'(' + NUM_RE + r')\s*%\s*(?:vs\.?|versus)\s*(' + NUM_RE + r')\s*%', low)
        if m_evt and any(phrase_in(low, w) for w in ('adverse', 'dizziness', 'event', 'toxicity', 'hypoglycemia', 'hypoglycaemia', 'nausea', 'headache', 'bleeding')):
            out['metric'] = 'event_rate'
            out['value'] = float(m_evt.group(1))
            out['unit'] = '%'
            out['effect_phrase'] = m_evt.group(0)
            out['has_quantitative'] = True
            out['metric_family'] = 'adverse_events'
            family = 'adverse_events'
            out['event_direction'] = 'contradicts' if float(m_evt.group(1)) > float(m_evt.group(2)) else 'supports'
        if m_evt:
            pass
        elif m_ratio or m_ratio_abbr:
            out['metric'] = 'ratio'
            if m_ratio:
                out['value'] = float(m_ratio.group(2))
                out['effect_phrase'] = m_ratio.group(1) + ' ' + m_ratio.group(2)
            else:
                out['value'] = float(m_ratio_abbr.group(2))
                out['effect_phrase'] = m_ratio_abbr.group(0)
            out['has_quantitative'] = True
        elif m_md:
            out['metric'] = 'mean_diff'
            out['value'] = float(m_md.group(2))
            out['unit'] = m_md.group(3) or ''
            out['effect_phrase'] = m_md.group(1) + ' ' + m_md.group(2)
            out['has_quantitative'] = True
        elif m_pct:
            out['metric'] = 'percent'
            out['value'] = float(m_pct.group(1))
            out['unit'] = '%'
            out['effect_phrase'] = m_pct.group(0).strip()
            out['has_quantitative'] = True
        elif m_abs:
            out['metric'] = 'value'
            out['value'] = float(m_abs.group(1))
            out['unit'] = m_abs.group(2)
            out['effect_phrase'] = m_abs.group(0).strip()
            out['has_quantitative'] = True
        if out['has_quantitative'] and out['ci_low'] is not None:
            null = 1.0 if out['metric'] == 'ratio' else 0.0
            excl = not (out['ci_low'] <= null <= out['ci_high'])
            out['ci_excludes_null'] = excl
            out['significant'] = 'significant' if excl else 'not_significant'
    noeffect = any(phrase_in(low, p) for p in NOEFFECT_PATTERNS)
    if out.get('event_direction'):
        direction = out['event_direction']
    elif out['metric'] == 'p_value':
        direction = 'supports' if out['significant'] == 'significant' and not noeffect else 'contradicts'
    elif noeffect:
        direction = 'contradicts'
    elif out['has_quantitative']:
        val = out['value']
        if out['ci_low'] is not None and out['ci_excludes_null'] is False:
            direction = 'contradicts'
        elif out['metric'] == 'ratio':
            higher_better = family not in LOWER_IS_BETTER
            direction = 'supports' if ((val > 1 and higher_better) or (val < 1 and not higher_better)) else 'contradicts'
        elif out['metric'] in ('mean_diff', 'percent', 'value'):
            if family in HIGHER_IS_BETTER:
                direction = 'supports' if val >= 0 else 'contradicts'
            elif family in LOWER_IS_BETTER:
                direction = 'supports' if val <= 0 else 'contradicts'
            else:
                direction = 'supports' if val != 0 else 'contradicts'
        else:
            direction = 'supports'
    else:
        direction = 'supports'
    # explicit positive lexical cues cannot rescue non-significant or no-effect statements
    if noeffect or out['significant'] == 'not_significant':
        direction = 'contradicts'
    out['direction'] = direction
    return out


def extract_relations(text):
    '''Collect mechanism phrases, limitations and future-work cues stated by a sentence.'''
    raw = norm_text(text)
    low = raw.lower()
    rel = {'mechanism': False, 'mechanism_phrase': '', 'limitation': False, 'future_research': False,
           'safety': False, 'boundary': False, 'numeric_years': []}
    m = re.search(r'(?:attributed to|mediated by|may mediate|through|via|driven by|due to|mechanism(?:s)? (?:is|are|involve|involves)?)\s+([^.;]{3,120})', raw, re.I)
    if m:
        rel['mechanism'] = True
        rel['mechanism_phrase'] = m.group(0).strip()
    elif any(phrase_in(low, p) for p in CONCEPTS['mechanism']):
        rel['mechanism'] = True
    rel['limitation'] = any(phrase_in(low, p) for p in ['limitation', 'limitations', 'remain unknown', 'remains unknown',
                          'remain limited', 'remains limited', 'remain unclear', 'remains unclear', 'remain uncertain',
                          'unknown', 'unclear', 'limited by', 'may limit', '局限', '尚不明确', '未知', '尚未明确', '仍需'])
    rel['future_research'] = any(phrase_in(low, p) for p in ['future research', 'further studies', 'further research',
                                 'further work', 'open question', 'open questions', '未来研究', '仍需'])
    rel['safety'] = any(phrase_in(low, p) for p in CONCEPTS['safety'])
    rel['boundary'] = any(phrase_in(low, p) for p in CONCEPTS['boundary'])
    rel['numeric_years'] = [int(y) for y in re.findall(r'\b((?:19|20)\d{2})\b', raw)]
    return rel


# ---------------------------------------------------------------------------
# corpus analysis: screening, evidence spans and accounting
# ---------------------------------------------------------------------------
GAP_SENTENCE_RE = ['remain unknown', 'remains unknown', 'remain unclear', 'remains unclear', 'remain uncertain',
                   'future research', 'further studies', 'further research', 'further work', 'remain limited',
                   'remains limited', 'open question', '尚未明确', '尚不明确', '未来研究']


def _norm_rel_path(value):
    s = norm_text(value).replace('\\', '/')
    return s.rsplit('/', 1)[-1] if s else ''


def analyze_corpus(nc, feats):
    included_srcs, excluded = screen_sources(nc)
    failed = []
    for src in nc['sources']:
        if src['failed']:
            failed.append({'source_id': src['id'], 'orig_id': src['orig_id'], 'reason': src['reason'],
                           'status': src['status'], 'title': src['title'], 'year': src['year'],
                           'handling': 'reported_as_unavailable_not_used_as_evidence_no_fabrication'})
    duplicates = [dict(d) for d in nc.get('duplicates', [])]
    dup_by_id = {d['source_id']: d for d in duplicates}
    excluded_by_id = {e['source_id']: e for e in excluded}
    included_by_id = {s['id']: s for s in included_srcs}
    evidence = []
    ev_counter = 0
    subq_ids = ['SQ1', 'SQ2', 'SQ3', 'SQ4', 'SQ5']
    hint = feats['outcomes'][0] if feats.get('outcomes') else None
    for src in nc['sources']:
        if src['id'] not in included_by_id:
            continue
        units = []
        if src['segments']:
            for seg in src['segments']:
                units.append({'text': seg['text'], 'segment_id': seg['segment_id'], 'locator': seg['locator'], 'ref': 'segment'})
        else:
            units.append({'text': src['text'], 'segment_id': None, 'locator': src['locator'], 'ref': 'source'})
        for unit in units:
            for (st, en, sent) in split_sentences(unit['text']):
                m = extract_metrics(sent, family_hint=hint)
                rel = extract_relations(sent)
                low = norm_text(sent).lower()
                gap_sentence = any(phrase_in(low, p) for p in GAP_SENTENCE_RE)
                has_cue = (m['metric'] != 'qualitative') or (m['direction'] == 'contradicts') or rel['mechanism'] or \
                          any(phrase_in(low, p) for p in NOEFFECT_PATTERNS) or any(phrase_in(low, p) for p in ['improved', 'reduced', 'increased', 'decreased', 'enhanced', 'declined', 'greater', 'larger', 'non-inferior', 'suppressed'])
                if not has_cue and not gap_sentence and not (rel['limitation'] or rel['future_research'] or rel['safety'] or rel['boundary']):
                    continue
                if gap_sentence and not has_cue and not rel['mechanism']:
                    continue
                ev_counter += 1
                eid = f'EV-{ev_counter:03d}'
                qids = ['SQ1']
                if m['metric'] != 'qualitative' or any(phrase_in(low, p) for p in ['improved', 'reduced', 'increased', 'decreased', 'enhanced', 'non-inferior', 'effect', 'effects']):
                    qids.append('SQ3')
                if m['direction'] == 'contradicts' or any(phrase_in(low, p) for p in NOEFFECT_PATTERNS):
                    qids.append('SQ4')
                if rel['mechanism']:
                    qids.append('SQ2')
                if gap_sentence or rel['future_research'] or (rel['limitation'] and m['metric'] == 'qualitative'):
                    qids.append('SQ5')
                if rel['boundary'] and 'SQ4' not in qids:
                    qids.append('SQ4')
                qids = [q for q in subq_ids if q in set(qids)]
                ev = {
                    'evidence_id': eid, 'source_id': src['id'], 'orig_id': src['orig_id'],
                    'segment_id': unit['segment_id'], 'text_ref': unit['ref'],
                    'quote': sent, 'char_start': st, 'char_end': en, 'span_verified': unit['text'][st:en] == sent,
                    'locator': copy.deepcopy(unit['locator']),
                    'sub_question_ids': qids, 'dimensions': qids,
                    'year': src['year'], 'study_design': get_src_field(src, 'study_design'),
                    'population': get_src_field(src, 'population'), 'title': src['title'],
                    'metric': m['metric'], 'value': m['value'], 'unit': m['unit'],
                    'ci_low': m['ci_low'], 'ci_high': m['ci_high'], 'sample_size': m['sample_size'],
                    'study_count': m['study_count'], 'p_value': m['p_value'], 'effect_phrase': m['effect_phrase'],
                    'metric_family': m['metric_family'], 'direction': m['direction'],
                    'significant': m['significant'], 'has_quantitative': m['has_quantitative'],
                    'mechanism': rel['mechanism'], 'mechanism_phrase': rel['mechanism_phrase'],
                    'limitation': rel['limitation'], 'future_research': rel['future_research'],
                    'safety': rel['safety'], 'boundary': rel['boundary'],
                    'gap_statement': bool(gap_sentence),
                    'used_in_claim_ids': [], 'conflict_ids': [],
                }
                evidence.append(ev)
    matrix = []
    for src in nc['sources']:
        sid = src['id']
        if src['failed']:
            decision = 'failed'
            reason_list = [{'rule_id': 'FETCH', 'reason': src['reason']}]
        elif sid in dup_by_id:
            decision = 'duplicate'
            reason_list = [{'rule_id': 'DUP', 'reason': f"duplicate of {duplicates[0]['duplicate_of'] if False else dup_by_id[sid]['duplicate_of']}"}]
        elif sid in excluded_by_id:
            decision = 'excluded'
            reason_list = [{'rule_id': r['rule_id'], 'reason': r['reason']} for r in excluded_by_id[sid]['reasons']]
        else:
            decision = 'included'
            reason_list = []
        ev_ids = [e['evidence_id'] for e in evidence if e['source_id'] == sid]
        matrix.append({
            'source_id': sid, 'orig_id': src['orig_id'], 'title': src['title'], 'year': src['year'],
            'study_design': get_src_field(src, 'study_design'), 'population': get_src_field(src, 'population'),
            'decision': decision, 'reasons': reason_list,
            'criteria_checks': src.get('criteria_checks', []),
            'duplicate_of': dup_by_id.get(sid, {}).get('duplicate_of'),
            'failure_reason': src['reason'] if src['failed'] else None,
            'evidence_ids': ev_ids, 'evidence_count': len(ev_ids),
        })
    counts = {
        'records_identified': len(matrix),
        'records_included': sum(1 for m in matrix if m['decision'] == 'included'),
        'records_excluded': sum(1 for m in matrix if m['decision'] == 'excluded'),
        'reports_unavailable': sum(1 for m in matrix if m['decision'] == 'failed'),
        'duplicates_removed': sum(1 for m in matrix if m['decision'] == 'duplicate'),
    }
    counts['accounted_total'] = counts['records_included'] + counts['records_excluded'] + counts['reports_unavailable'] + counts['duplicates_removed']
    counts['balanced'] = counts['accounted_total'] == counts['records_identified']
    accounting = {
        'total_records': counts['records_identified'], 'included': counts['records_included'],
        'excluded_by_criteria': counts['records_excluded'], 'failed_sources': counts['reports_unavailable'],
        'duplicates_removed': counts['duplicates_removed'], 'accounted_total': counts['accounted_total'],
        'balanced': counts['balanced'],
        'rule': 'total_records = included + excluded_by_criteria + failed_sources + duplicates_removed',
    }
    return {'included_sources': included_srcs, 'excluded': excluded, 'failed': failed, 'duplicates': duplicates,
            'evidence': evidence, 'source_matrix': matrix, 'prisma_counts': counts, 'accounting': accounting}


# ---------------------------------------------------------------------------
# conflict detection and prospective review protocol
# ---------------------------------------------------------------------------
def _fmt_num(value):
    if value is None:
        return 'NA'
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _ev_label(ev):
    val = _fmt_num(ev.get('value'))
    unit = ev.get('unit') or ''
    ci = ''
    if ev.get('ci_low') is not None and ev.get('ci_high') is not None:
        ci = f" [{_fmt_num(ev['ci_low'])}, {_fmt_num(ev['ci_high'])}]"
    p = ev.get('p_value')
    p_txt = f" p{p}" if p else ''
    return f"{ev['evidence_id']} ({ev['source_id']}, {ev['year']}): {ev['metric']} {val}{unit}{ci}{p_txt}"


def detect_conflicts(evidence, sources_by_id):
    families = []
    for ev in evidence:
        fam = ev.get('metric_family') or 'general'
        if fam == 'general':
            continue
        if fam not in families:
            families.append(fam)
    conflicts = []
    for fam in families:
        rows = [e for e in evidence if (e.get('metric_family') or 'general') == fam]
        supports = [e for e in rows if e['direction'] == 'supports']
        contradicts = [e for e in rows if e['direction'] == 'contradicts']
        src_sup = {e['source_id'] for e in supports}
        src_con = {e['source_id'] for e in contradicts}
        if not supports or not contradicts or len(src_sup | src_con) < 2:
            continue
        pairs = []
        ci_overlap = None
        for a in supports:
            for b in contradicts:
                if a['metric'] != b['metric'] or a.get('ci_low') is None or b.get('ci_low') is None:
                    continue
                if a['metric'] not in ('mean_diff', 'ratio', 'percent', 'value'):
                    continue
                hi_a, lo_a = a['ci_high'], a['ci_low']
                hi_b, lo_b = b['ci_high'], b['ci_low']
                disjoint = hi_a < lo_b or hi_b < lo_a
                pairs.append({'supporting': a['evidence_id'], 'contradicting': b['evidence_id'],
                              'supporting_ci': [lo_a, hi_a], 'contradicting_ci': [lo_b, hi_b],
                              'ci_disjoint': bool(disjoint), 'measure': a['metric']})
                if disjoint and ci_overlap is None:
                    ci_overlap = False
                elif ci_overlap is None:
                    ci_overlap = True
        metrics = sorted({e['metric'] for e in rows if e['metric'] != 'qualitative'})
        involved_srcs = sorted(src_sup | src_con)
        pops, designs, years = [], [], []
        for sid in involved_srcs:
            src = sources_by_id.get(sid, {})
            p = norm_text(get_src_field(src, 'population')).lower()
            d = norm_text(get_src_field(src, 'study_design')).lower()
            if p and p not in pops:
                pops.append(p)
            if d and d not in designs:
                designs.append(d)
            y = src.get('year')
            if y and y not in years:
                years.append(y)
        durations = []
        for e in rows:
            for m in re.finditer(r'(\d+)[\s-]*(week|weeks|month|months|year|years|cycle|cycles)\b', norm_text(e['quote']).lower()):
                dur_val = f'{m.group(1)} {m.group(2)}'
                if dur_val not in durations:
                    durations.append(dur_val)
        factors = []
        if len(pops) > 1:
            factors.append('population')
        if len(designs) > 1:
            factors.append('study_design')
        if len(durations) > 1:
            factors.append('duration')
        if len(metrics) > 1:
            factors.append('effect_measure')
        if len(years) > 1:
            factors.append('publication_year')
        kind = 'direction'
        if ci_overlap is False:
            kind += '+ci_non_overlap'
        if len(metrics) > 1:
            kind += '+different_effect_measures'
        cid = f'CF-{len(conflicts) + 1:03d}'
        support_txt = '; '.join(_ev_label(e) for e in supports)
        contra_txt = '; '.join(_ev_label(e) for e in contradicts)
        conflicts.append({
            'conflict_id': cid, 'metric_family': fam, 'kind': kind,
            'evidence_ids': [e['evidence_id'] for e in supports + contradicts],
            'supporting_evidence_ids': [e['evidence_id'] for e in supports],
            'contradicting_evidence_ids': [e['evidence_id'] for e in contradicts],
            'supporting_sources': sorted(src_sup), 'contradicting_sources': sorted(src_con),
            'supporting_side': support_txt, 'contradicting_side': contra_txt,
            'scope_factors': factors,
            'scope_detail': {'populations': sorted(pops), 'study_designs': sorted(designs),
                             'years': sorted(years), 'durations': sorted(durations), 'effect_measures': metrics},
            'quantitative_comparison': {'ci_pairs': pairs[:6], 'any_ci_disjoint': ci_overlap is False,
                                        'assessment': ('confidence intervals do not overlap for at least one pair' if ci_overlap is False
                                                       else 'confidence intervals overlap or unavailable')},
            'handling': 'both_presented_unresolved',
            'handling_note': 'Both sides are reported verbatim with source ids and locators; the conflict is not averaged away or resolved to one side.',
            'summary': f"{fam}: supporting side -> {support_txt} || contradicting side -> {contra_txt}",
        })
    return conflicts


# ---------------------------------------------------------------------------
# prospective review protocol
# ---------------------------------------------------------------------------
def build_protocol(nc, feats, decomp, analysis, plan):
    tr = nc.get('time_range')
    slots = decomp.get('slots', {})
    inc = nc['criteria']['include']
    exc = nc['criteria']['exclude']
    def pub_rule(c):
        return {'rule_id': c['rule_id'], 'field': c['field'], 'op': c['op'], 'value': _jsonable(c.get('value')),
                'reason': c.get('reason', '')}
    suggested = []
    applied = bool(inc or exc)
    if not applied:
        if tr:
            suggested.append({'rule_id': 'SUG1', 'field': 'year', 'op': 'year_in_range', 'value': tr,
                              'reason': 'suggested from the question time window; not applied retroactively to the supplied corpus'})
        if slots.get('outcomes'):
            suggested.append({'rule_id': f'SUG{len(suggested) + 1}', 'field': 'outcome_match', 'op': 'in',
                              'value': slots['outcomes'],
                              'reason': 'suggested outcome family filter for future prospective screening'})
    designs = []
    for c in inc:
        if c.get('field') == 'study_design' and isinstance(c.get('value'), list):
            designs = [str(v) for v in c['value']]
    per_source = []
    for src in analysis['included_sources']:
        rows = [e for e in analysis['evidence'] if e['source_id'] == src['id']]
        quant = sum(1 for e in rows if e['metric'] != 'qualitative')
        ns = [e['sample_size'] for e in rows if e.get('sample_size')]
        n_val = max(ns) if ns else None
        detail = get_src_field(src, 'study_design')
        design_l = norm_text(detail).lower()
        if 'meta' in design_l:
            rob, score, note = 'low_to_moderate', 3, 'pooled analysis; heterogeneity and primary-study quality require inspection'
        elif 'cohort' in design_l or 'observational' in design_l or 'survey' in design_l:
            rob, score, note = 'high', 1, 'observational design cannot support causal claims; excluded when criteria exclude it'
        elif design_l:
            if n_val is not None and n_val >= 100:
                rob, score, note = 'low_to_moderate', 3, 'comparative design with sample size >= 100'
            elif n_val is not None:
                rob, score, note = 'some_concerns', 2, 'comparative design with small sample size (< 100)'
            else:
                rob, score, note = 'unclear', 1, 'design reported but sample size and precision unclear'
        else:
            rob, score, note = 'unclear', 1, 'study design not reported in extracted metadata'
        per_source.append({'source_id': src['id'], 'orig_id': src['orig_id'], 'study_design': detail,
                           'sample_size': n_val, 'quantitative_rows': quant, 'evidence_rows': len(rows),
                           'max_study_count': max([e['study_count'] for e in rows if e.get('study_count')] or [None]) if any(e.get('study_count') for e in rows) else None,
                           'risk_of_bias': rob, 'appraisal_score_0_3': score, 'appraisal_note': note})
    prisma = dict(analysis['prisma_counts'])
    prisma['records_screened'] = analysis['prisma_counts']['records_included'] + analysis['prisma_counts']['records_excluded']
    prisma['evidence_rows_extracted'] = len(analysis['evidence'])
    screening_log = [{'source_id': m['source_id'], 'orig_id': m['orig_id'], 'decision': m['decision'],
                      'rule_ids': [r['rule_id'] for r in m['reasons']],
                      'reasons': [r['reason'] for r in m['reasons']]} for m in analysis['source_matrix']]
    extraction_form = [
        {'field': 'source_id / orig_id', 'description': 'normalized and original record identifiers'},
        {'field': 'quote + char_start + char_end', 'description': 'verbatim evidence sentence with exact span into the supplied text'},
        {'field': 'locator', 'description': 'page/section/segment/record locator copied from the input'},
        {'field': 'study_design / population / year', 'description': 'record-level metadata used for scope and subgroup analysis'},
        {'field': 'metric / value / unit / ci_low / ci_high', 'description': 'effect measure, point estimate, unit and 95% confidence interval'},
        {'field': 'sample_size / study_count / p_value', 'description': 'sample size, number of pooled studies and reported p-value'},
        {'field': 'direction / strength_basis', 'description': 'whether the claim supports or contradicts the outcome, with grading rationale'},
    ]
    deviations = []
    if not applied:
        deviations.append('no explicit eligibility criteria supplied; all unique retrievable records were included and suggested criteria are marked prospective only')
    if not tr:
        deviations.append('no time window could be parsed; time eligibility is unspecified')
    if analysis['duplicates']:
        deviations.append(f"{len(analysis['duplicates'])} duplicate record(s) merged before screening")
    if analysis['failed']:
        deviations.append(f"{len(analysis['failed'])} unavailable report(s) logged as failed without fabrication")
    return {
        'protocol_version': VERSION, 'prospective': True,
        'status': 'prospective_specification_with_screening_accounting',
        'picot_frame': {
            'question': nc['question'], 'population': slots.get('population') or 'as defined by eligible sources',
            'intervention_or_exposure': ' and '.join(feats['focus'][:2]) or 'not specified',
            'comparison': 'as defined by the question (comparator/control group)' if slots.get('comparison') else 'not explicitly stated',
            'outcomes': slots.get('outcomes') or ['general evidence'],
            'time_window': tr, 'language': slots.get('language'),
            'study_designs': designs or sorted({norm_text(get_src_field(s, 'study_design')) for s in analysis['included_sources'] if get_src_field(s, 'study_design')}),
        },
        'search_strategy': {
            'concepts': feats['focus'], 'queries': [{'query_id': q['query_id'], 'query': q['query']} for q in plan.get('queries', [])],
            'databases': ['supplied_local_corpus'], 'network_calls': 0, 'offline': True,
            'budget': plan.get('budget', {}),
            'notes': ['offline protocol: no external database was queried; queries are specified in advance for a future literature search',
                      'deduplication rules: original id, DOI, normalized title+year, and normalized full-text hash'],
        },
        'screening_criteria': {'include': [pub_rule(c) for c in inc], 'exclude': [pub_rule(c) for c in exc],
                               'suggested_prospective': suggested, 'applied_to_supplied_corpus': applied,
                               'text_notes': list(nc['rules'].get('text_notes', [])),
                               'decision_rule': 'include only if every include rule passes and no exclude rule matches; failed retrievals and duplicates are counted separately'},
        'extraction_form': extraction_form,
        'quality_appraisal': {'dimensions': ['design_match', 'sample_size_and_precision', 'risk_of_bias', 'reporting_completeness'],
                              'per_source': per_source,
                              'summary': {'sources_appraised': len(per_source),
                                          'with_quantitative_evidence': sum(1 for x in per_source if x['quantitative_rows'] > 0)}},
        'screening_log': screening_log,
        'prisma_counts': prisma,
        'deviations': deviations,
        'required_sections': ['picot_frame', 'search_strategy', 'screening_criteria', 'extraction_form',
                              'quality_appraisal', 'screening_log', 'prisma_counts', 'deviations'],
    }


# ---------------------------------------------------------------------------
# temporal trend analysis
# ---------------------------------------------------------------------------
def build_trend(nc, analysis, evidence, feats):
    tr = nc.get('time_range')
    included = analysis['included_sources']
    obs_years = sorted({s['year'] for s in included if s.get('year')})
    if tr and tr[0] is not None and tr[1] is not None and (tr[1] - tr[0]) <= 60:
        years = list(range(int(tr[0]), int(tr[1]) + 1))
    elif obs_years:
        years = list(range(obs_years[0], obs_years[-1] + 1))
    else:
        years = []
    series = []
    for y in years:
        ysrcs = [s for s in included if s.get('year') == y]
        yev = [e for e in evidence if e.get('year') == y]
        sup = sum(1 for e in yev if e['direction'] == 'supports')
        con = sum(1 for e in yev if e['direction'] == 'contradicts')
        vals = [{'evidence_id': e['evidence_id'], 'source_id': e['source_id'], 'metric_family': e['metric_family'],
                 'metric': e['metric'], 'value': e['value'], 'unit': e['unit'], 'direction': e['direction']}
                for e in yev if e.get('has_quantitative')]
        series.append({'year': y, 'included_sources': len(ysrcs), 'source_ids': [s['id'] for s in ysrcs],
                       'evidence_rows': len(yev), 'supporting_rows': sup, 'contradicting_rows': con,
                       'quantitative_rows': vals})
    observed_with_sources = [x['year'] for x in series if x['included_sources'] > 0]
    missing_years = [x['year'] for x in series if x['included_sources'] == 0]
    ev_sorted = sorted([e for e in evidence if e.get('year')], key=lambda e: (e['year'], e['evidence_id']))
    direction = 'insufficient_evidence'
    basis = {'early_supporting_share': None, 'late_supporting_share': None, 'early_rows': 0, 'late_rows': 0}
    if len(ev_sorted) >= 4:
        mid = len(ev_sorted) // 2
        early, late = ev_sorted[:mid], ev_sorted[mid:]
        es = sum(1 for e in early if e['direction'] == 'supports')
        ls = sum(1 for e in late if e['direction'] == 'supports')
        basis = {'early_supporting_share': round(es / max(1, len(early)), 3),
                 'late_supporting_share': round(ls / max(1, len(late)), 3),
                 'early_rows': len(early), 'late_rows': len(late)}
        diff = basis['late_supporting_share'] - basis['early_supporting_share']
        if diff >= 0.15:
            direction = 'increasing_support_over_time'
        elif diff <= -0.15:
            direction = 'decreasing_support_over_time'
        else:
            direction = 'stable_or_mixed'
        basis['share_difference'] = round(diff, 3)
    fam_trend = []
    for fam in sorted({e['metric_family'] for e in evidence if e.get('metric_family') and e['metric_family'] != 'general'}):
        rows = [e for e in evidence if e.get('metric_family') == fam]
        fy = sorted({e['year'] for e in rows if e.get('year')})
        fam_trend.append({'metric_family': fam, 'first_year': fy[0] if fy else None, 'last_year': fy[-1] if fy else None,
                          'rows': len(rows), 'supporting_rows': sum(1 for e in rows if e['direction'] == 'supports'),
                          'contradicting_rows': sum(1 for e in rows if e['direction'] == 'contradicts')})
    requested = 'trend_analysis' in feats['slots'].get('deliverables', []) or feats['task_profile'].get('trend_requested', False)
    return {
        'requested': bool(requested), 'time_window': tr, 'years': years,
        'observed_years_with_sources': observed_with_sources, 'missing_years': missing_years,
        'series': series, 'family_trends': fam_trend,
        'trend_direction': direction, 'trend_basis': basis,
        'method_note': 'yearly counts and supporting share are computed from included sources and extracted evidence rows only; missing years are reported, not imputed',
    }


# ---------------------------------------------------------------------------
# bounded proposal: constraint normalization and option evaluation
# ---------------------------------------------------------------------------
OP_ALIASES = {'<=': 'le', 'le': 'le', 'lte': 'le', 'max': 'le', 'at_most': 'le', 'at most': 'le', 'not_more_than': 'le',
              'no_more_than': 'le', 'within': 'le', 'at most ': 'le', '不超过': 'le', '以内': 'le', '最多': 'le',
              '>=': 'ge', 'ge': 'ge', 'gte': 'ge', 'min': 'ge', 'at_least': 'ge', 'at least': 'ge', '不少于': 'ge', '至少': 'ge',
              '<': 'lt', 'lt': 'lt', 'less_than': 'lt', '>': 'gt', 'gt': 'gt', 'greater_than': 'gt',
              '=': 'eq', '==': 'eq', 'eq': 'eq', 'equals': 'eq', 'equal': 'eq', 'is': 'eq',
              '!=': 'ne', 'ne': 'ne', 'neq': 'ne'}
FIELD_GROUPS = {
    'budget': ['budget', 'budget_usd', 'cost', 'cost_usd', 'costs', 'price', 'amount', 'capex', 'opex', 'funding', '预算', '成本', '费用'],
    'duration': ['duration', 'duration_months', 'months', 'timeline', 'timeline_months', 'period', 'period_months', '工期', '周期', '时长'],
    'safety': ['lab_safety', 'safety', 'safety_status', 'safety_check', 'safety_test', 'certification', '安全'],
}


def canonical_field(field, unit=''):
    f = norm_text(field).lower().replace('-', '_').replace(' ', '_')
    u = norm_text(unit or '').lower()
    for group, names in FIELD_GROUPS.items():
        if any(n in f or f in n for n in names):
            if group == 'budget':
                return 'budget_usd' if ('usd' in f or 'usd' in u or '$' in u or 'dollar' in u or '美元' in u) else 'budget'
            if group == 'duration':
                return 'duration_months' if ('month' in f or 'month' in u or '月' in u or 'month' in f) else 'duration'
            return 'safety'
    return f or 'unspecified'


def _norm_op(op):
    o = norm_text(op).lower()
    return OP_ALIASES.get(o, OP_ALIASES.get(o.strip(), o or 'le'))


def _to_number(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r'[-+]?\d+(?:\.\d+)?', str(v).replace(',', ''))
    return float(m.group(0)) if m else None


def normalize_constraints(raw_constraints):
    out = []
    if raw_constraints is None:
        items = []
    elif isinstance(raw_constraints, (str, dict)):
        items = [raw_constraints]
    elif isinstance(raw_constraints, list):
        items = raw_constraints
    else:
        items = []
    counter = 0

    def add(field, op, value, unit, text, evaluable=True, note=''):
        nonlocal counter
        counter += 1
        cid = None
        out.append({'constraint_id': f'C{counter}', 'field': field, 'canonical_field': canonical_field(field, unit),
                    'op': _norm_op(op), 'value': value, 'unit': unit or '', 'raw_text': text,
                    'evaluable': bool(evaluable), 'note': note})

    for item in items:
        if isinstance(item, str):
            t = norm_text(item)
            pat = r'(.+?)\s*(<=|>=|≤|≥|<|>|=|at most|at least|no more than|not more than|up to|within|不超过|不少于|最多|至少)\s*([-+]?\d+(?:[.,]\d+)?)\s*([A-Za-z%/$µ]+|个月|月|美元|万元|年|天)?'
            m = re.search(pat, t, re.I)
            if m:
                raw_op = m.group(2).replace('≤', '<=').replace('≥', '>=')
                unit = m.group(4) or ''
                val = _to_number(m.group(3))
                add(m.group(1).strip(), raw_op, val if ',' not in m.group(3) else float(m.group(3).replace(',', '')),
                    unit, t)
            else:
                add('unparsed_constraint', 'le', None, '', t, evaluable=False,
                    note='constraint could not be parsed into field/op/value; not evaluated and flagged')
        elif isinstance(item, dict):
            d = copy.deepcopy(item)
            cid_given = first_key(d, ['id', 'constraint_id', 'code', 'name', 'label'])
            field = first_key(d, ['field', 'key', 'variable', 'resource', 'metric'])
            op = first_key(d, ['op', 'operator', 'relation', 'constraint_type'])
            value = first_key(d, ['value', 'limit', 'threshold', 'max', 'min', 'cap'])
            unit = first_key(d, ['unit', 'units', 'currency'], '') or ''
            desc = first_key(d, ['description', 'text', 'raw_text', 'note', 'reason'], '')
            if field is not None and value is not None:
                ev = _to_number(value) if not isinstance(value, (list, dict)) else None
                num = ev if (ev is not None and not isinstance(value, str)) else value
                if isinstance(value, str):
                    num_v = _to_number(value)
                    num = num_v if num_v is not None else value
                op_norm = _norm_op(op or 'le')
                evaluable = (num is not None) or (op_norm in ('eq', 'ne') and isinstance(value, str))
                before = len(out)
                add(str(field), op or 'le', num, unit, desc or f"{field} {op or 'le'} {value}",
                    evaluable=evaluable, note='' if evaluable else 'non-numeric constraint cannot be evaluated automatically')
                if cid_given:
                    out[before]['constraint_id'] = str(cid_given)
                counter = len(out)
            else:
                # shorthand forms such as {"max_budget_usd": 300000} or {"duration_months_le": 18}
                added = False
                for k, v in d.items():
                    kl = str(k).lower()
                    if kl in ('id', 'constraint_id', 'code', 'name', 'label', 'unit', 'units', 'currency', 'description', 'note', 'reason'):
                        continue
                    if isinstance(v, dict):
                        continue
                    if not isinstance(v, (int, float, str)) or isinstance(v, bool):
                        continue
                    inferred_op = 'le'
                    kfield = kl
                    for pref in ('max_', 'min_', 'at_most_', 'at_least_'):
                        if kl.startswith(pref):
                            inferred_op = 'le' if pref in ('max_', 'at_most_') else 'ge'
                            kfield = kl[len(pref):]
                    for suf in ('_max', '_min', '_le', '_ge', '_lte', '_gte'):
                        if kfield.endswith(suf) and suf in ('_max', '_min', '_le', '_ge', '_lte', '_gte'):
                            inferred_op = 'le' if suf in ('_max', '_le', '_lte') else 'ge'
                            kfield = kfield[:-len(suf)]
                    u = unit
                    for cand_u in ('usd', 'months', 'month', 'weeks', 'days', 'percent', '%'):
                        if kfield.endswith('_' + cand_u):
                            u = cand_u
                    num_v = _to_number(v)
                    before = len(out)
                    add(kfield, inferred_op, num_v if num_v is not None else v, u, desc or f"{k} = {v}",
                        evaluable=num_v is not None,
                        note='' if num_v is not None else 'value is not numeric')
                    if cid_given and not added:
                        out[before]['constraint_id'] = str(cid_given)
                    added = True
                if not added:
                    add('unparsed_constraint', 'le', None, unit, desc or str(d), evaluable=False,
                        note='constraint object has no recognised field/value; flagged for manual review')
    return out


FIELD_LOOKUP_ALIASES = {
    'budget_usd': ['budget_usd', 'budget', 'cost_usd', 'cost', 'price_usd', 'price', 'amount_usd', 'capex'],
    'budget': ['budget', 'cost', 'price', 'amount', 'capex'],
    'duration_months': ['duration_months', 'months', 'duration', 'timeline_months', 'period_months'],
    'duration': ['duration', 'months', 'timeline', 'period'],
    'safety': ['lab_safety', 'safety', 'safety_status', 'safety_check', 'safety_test'],
}


def _cand_lookup(cand, constraint):
    cf = constraint.get('canonical_field') or canonical_field(constraint.get('field', ''), constraint.get('unit', ''))
    aliases = FIELD_LOOKUP_ALIASES.get(cf, [cf, constraint.get('field', '')])
    merged = dict(cand)
    for nest in ('attributes', 'fields', 'params', 'parameters', 'values', 'metadata'):
        if isinstance(cand.get(nest), dict):
            for k, v in cand[nest].items():
                merged.setdefault(k, v)
    options = []
    for k, v in merged.items():
        kl = str(k).lower().strip()
        if kl in ('id', 'option_id', 'candidate_id', 'name', 'title', 'description', 'rationale', 'notes'):
            continue
        if kl in aliases or canonical_field(kl) == cf:
            options.append((k, v))
    if not options:
        for a in aliases:
            for k, v in merged.items():
                if str(k).lower().strip() == a:
                    options.append((k, v))
    return options[0] if options else (None, None)


def _eval_check(constraint, cand):
    field = constraint.get('field')
    op = constraint.get('op', 'le')
    target = constraint.get('value')
    cid = constraint['constraint_id']
    base = {'constraint_id': cid, 'field': field, 'canonical_field': constraint.get('canonical_field'),
            'op': op, 'threshold': target, 'unit': constraint.get('unit', '')}
    if not constraint.get('evaluable'):
        return dict(base, observed=None, status='unknown',
                    reason='constraint is not machine-evaluable: ' + (constraint.get('note') or 'unparsed constraint'))
    key, observed = _cand_lookup(cand, constraint)
    if key is None:
        return dict(base, observed=None, status='unknown',
                    reason=f"candidate does not report {field}; feasibility cannot be verified")
    if op in ('eq', 'ne'):
        a, b = norm_text(observed).lower(), norm_text(target).lower()
        if isinstance(observed, bool):
            a = 'true' if observed else 'false'
        ok = (a == b) if op == 'eq' else (a != b)
        return dict(base, observed=_jsonable(observed), status='pass' if ok else 'fail',
                    reason=f"{key}={observed} {'matches' if ok else 'does not match'} {field} {op} {target}")
    a_num, b_num = _to_number(observed), _to_number(target)
    if a_num is None or b_num is None:
        return dict(base, observed=_jsonable(observed), status='unknown',
                    reason=f"{field} value {observed!r} is not numeric and cannot be compared with {target!r}")
    ok = {'le': a_num <= b_num, 'lt': a_num < b_num, 'ge': a_num >= b_num, 'gt': a_num > b_num}.get(op, a_num == b_num)
    symbol = {'le': '<=', 'lt': '<', 'ge': '>=', 'gt': '>', 'eq': '='}.get(op, op)
    return dict(base, observed=a_num, status='pass' if ok else 'fail',
                reason=f"{key}={_fmt_num(a_num)} {symbol} {_fmt_num(b_num)} is {'true' if ok else 'false'}")

# ---------------------------------------------------------------------------
# bounded proposal construction
# ---------------------------------------------------------------------------
def _evidence_links(cand_text, evidence, feats):
    toks = {stem_word(w) for w in tokenize(cand_text) if len(w) >= 4 and w not in STOP_EN and w not in STOP_PHRASE}
    fams = set(feats.get('outcomes') or [])
    scored = []
    for e in evidence:
        etoks = {stem_word(w) for w in tokenize(e.get('quote', '')) if len(w) >= 4 and w not in STOP_EN}
        overlap = len(toks & etoks)
        fam_hit = 1 if e.get('metric_family') in fams else 0
        score = overlap * 2 + fam_hit
        if score > 0:
            scored.append((score + (1 if e['direction'] == 'supports' else 0), e))
    scored.sort(key=lambda x: (-x[0], x[1]['evidence_id']))
    linked = [e for _, e in scored[:5]]
    return [e['evidence_id'] for e in linked], linked


def build_bounded_proposal(nc, feats, analysis, evidence, conflicts):
    requested = 'bounded_proposal' in feats['slots'].get('deliverables', []) or bool(nc.get('constraints_raw')) or bool(nc.get('candidates_raw'))
    constraints = normalize_constraints(nc.get('constraints_raw'))
    raw_cands = nc.get('candidates_raw')
    if isinstance(raw_cands, dict):
        raw_cands = raw_cands.get('candidates') or raw_cands.get('options') or [raw_cands]
    if not isinstance(raw_cands, list):
        raw_cands = []
    candidates = []
    for i, rc in enumerate(raw_cands, start=1):
        if not isinstance(rc, dict):
            rc = {'name': str(rc)}
        meta = {}
        for nest in ('attributes', 'fields', 'params', 'parameters', 'values', 'metadata'):
            if isinstance(rc.get(nest), dict):
                meta.update(rc[nest])
        pid = str(first_key(rc, ['id', 'option_id', 'candidate_id', 'code', 'name'], f'P{i}'))
        name = str(first_key(rc, ['name', 'title', 'label'], pid))
        desc = str(first_key(rc, ['description', 'summary', 'rationale', 'notes'], ''))
        flat = {k: v for k, v in rc.items() if not isinstance(v, (dict, list))}
        flat.update(meta)
        checks = [_eval_check(c, flat) for c in constraints]
        fails = [c for c in checks if c['status'] == 'fail']
        unknowns = [c for c in checks if c['status'] == 'unknown']
        if not constraints:
            feasibility = 'unverified_no_constraints'
        elif fails:
            feasibility = 'violates_constraints'
        elif unknowns:
            feasibility = 'needs_verification'
        else:
            feasibility = 'within_constraints'
        cand_text = ' '.join([name, desc] + [str(v) for k, v in flat.items() if isinstance(v, str)])
        ev_ids, linked = _evidence_links(cand_text, evidence, feats)
        sup = sum(1 for e in linked if e['direction'] == 'supports')
        con = sum(1 for e in linked if e['direction'] == 'contradicts')
        candidates.append({
            'candidate_id': pid, 'name': name, 'description': desc,
            'reported_fields': {str(k): _jsonable(v) for k, v in flat.items() if not isinstance(v, (dict, list))},
            'checks': checks,
            'failed_constraint_ids': [c['constraint_id'] for c in fails],
            'unknown_constraint_ids': [c['constraint_id'] for c in unknowns],
            'feasibility': feasibility,
            'evidence_links': ev_ids, 'evidence_summary': {'linked_rows': len(ev_ids), 'supporting_rows': sup, 'contradicting_rows': con},
            'evidence_score': sup * 2 - con + len(ev_ids) * 0.1,
        })
    feasible = [c for c in candidates if c['feasibility'] == 'within_constraints']
    feasible_sorted = sorted(feasible, key=lambda c: (-c['evidence_score'], c['candidate_id']))
    recommended = feasible_sorted[0] if feasible_sorted else None
    for c in candidates:
        c['recommended'] = bool(recommended and c['candidate_id'] == recommended['candidate_id'])
    counts = {
        'constraints_total': len(constraints),
        'constraints_evaluable': sum(1 for c in constraints if c['evaluable']),
        'constraints_unevaluable': sum(1 for c in constraints if not c['evaluable']),
        'candidates_total': len(candidates),
        'within_constraints': sum(1 for c in candidates if c['feasibility'] == 'within_constraints'),
        'violates_constraints': sum(1 for c in candidates if c['feasibility'] == 'violates_constraints'),
        'needs_verification': sum(1 for c in candidates if c['feasibility'] == 'needs_verification'),
        'unverified_no_constraints': sum(1 for c in candidates if c['feasibility'] == 'unverified_no_constraints'),
        'constraint_checks': sum(len(c['checks']) for c in candidates),
        'checks_passed': sum(1 for c in candidates for ch in c['checks'] if ch['status'] == 'pass'),
        'checks_failed': sum(1 for c in candidates for ch in c['checks'] if ch['status'] == 'fail'),
        'checks_unknown': sum(1 for c in candidates for ch in c['checks'] if ch['status'] == 'unknown'),
    }
    implications = []
    for c in constraints:
        if not c['evaluable']:
            implications.append(f"{c['constraint_id']} cannot be machine-checked and must be verified manually: {c['raw_text']}")
    if constraints and not candidates:
        clist = ', '.join(f"{c['constraint_id']} ({c['raw_text']})" for c in constraints)
        implications.append('No candidate options were supplied; any proposal must satisfy the supplied hard constraints: ' + clist + '.')
    for cf in conflicts:
        implications.append(f"Conflicting evidence on {cf['metric_family']} ({cf['conflict_id']}) remains unresolved; claims about {cf['metric_family']} cannot justify a recommendation on their own.")
    if recommended:
        rid, rname = recommended['candidate_id'], recommended['name']
        others_feasible = [c['candidate_id'] for c in feasible if c['candidate_id'] != rid]
        if counts['within_constraints'] == 1:
            why = f"{rid} ({rname}) is the only candidate satisfying all evaluable hard constraints"
        else:
            why = f"{rid} ({rname}) ranks first among {counts['within_constraints']} candidates satisfying all evaluable hard constraints"
        unk = [f"{c['candidate_id']}:{','.join(c['unknown_constraint_ids'])}" for c in candidates if c['unknown_constraint_ids'] and c['feasibility'] == 'needs_verification']
        extra = ('; unresolved checks remain for ' + '; '.join(unk)) if unk else ''
        bounded = f"Bounded recommendation (derived only from supplied constraints and linked evidence, not a new experiment): {why}{extra}."
        if recommended['evidence_summary']['contradicting_rows']:
            bounded += f" Linked evidence for {rid} includes {recommended['evidence_summary']['contradicting_rows']} contradicting row(s) and is graded accordingly."
        basis = {'type': 'constraint_satisfaction_with_evidence_ranking', 'constraint_ids': [c['constraint_id'] for c in constraints],
                 'candidate_id': rid, 'evidence_links': recommended['evidence_links'], 'unresolved_for': unk}
    elif candidates:
        bounded = (f"No supplied candidate is recommended: none satisfies all evaluable hard constraints "
                   f"({counts['violates_constraints']} violate constraints, {counts['needs_verification']} need verification, "
                   f"{counts['unverified_no_constraints']} have no constraints to verify against).")
        basis = {'type': 'no_feasible_candidate', 'constraint_ids': [c['constraint_id'] for c in constraints]}
    else:
        bounded = ('No bounded proposal is made: no candidate options were supplied, so no option is recommended or invented. '
                   'Decision-relevant constraints and unresolved conflicts are listed for a future bounded decision.')
        basis = {'type': 'no_candidates_supplied', 'constraint_ids': [c['constraint_id'] for c in constraints]}
    return {
        'scenario_provided': bool(requested), 'requested': bool(requested),
        'constraints': constraints,
        'candidates': candidates,
        'recommended': ({'candidate_id': recommended['candidate_id'], 'name': recommended['name'],
                         'feasibility': recommended['feasibility'], 'checks': recommended['checks'],
                         'evidence_links': recommended['evidence_links'],
                         'evidence_summary': recommended['evidence_summary']} if recommended else None),
        'recommended_id': recommended['candidate_id'] if recommended else None,
        'feasible_candidate_ids': [c['candidate_id'] for c in feasible_sorted],
        'summary': counts,
        'derived_implications': implications,
        'bounded_statement': bounded,
        'recommendation_basis': basis,
        'rules': ['a candidate is recommended only if every evaluable hard constraint passes',
                  'missing candidate data is treated as needs_verification, never as a pass',
                  'no candidate is invented when none are supplied and no experiment is claimed'],
    }


# ---------------------------------------------------------------------------
# data-driven research gaps
# ---------------------------------------------------------------------------
def build_gaps(nc, feats, decomp, plan, analysis, conflicts=None, proposal=None, trend=None):
    evidence = analysis['evidence']
    sqs = decomp['sub_questions']
    plan_queries = plan.get('queries', [])
    raw_gaps = []
    for sq in sqs:
        sid = sq['sub_question_id']
        rows = [e for e in evidence if sid in e['sub_question_ids']]
        quant_rows = [e for e in rows if e.get('has_quantitative')]
        src_ids = sorted({e['source_id'] for e in rows})
        qids = [q['query_id'] for q in plan_queries if q.get('sub_question_id') == sid]
        if not rows:
            raw_gaps.append({
                'type': 'retrieval_gap', 'sub_question_id': sid, 'dimension': sq['dimension'],
                'statement': f"No evidence rows in the supplied corpus address {sid} ({sq['dimension']}); the question cannot be answered from this corpus.",
                'basis': f"0 evidence rows mapped to {sid} out of {len(evidence)} extracted rows",
                'basis_type': 'data_count', 'counts': {'evidence_rows': 0, 'quantitative_rows': 0,
                                                        'total_evidence_rows': len(evidence), 'sources': 0},
                'related_query_ids': qids, 'evidence_ids': [], 'data_based': True,
                'suggested_next_step': f"Run the planned query/queries {qids or ['for ' + sid]} against an external literature source and add retrievable records.",
                'priority': 'high',
            })
        elif not quant_rows:
            raw_gaps.append({
                'type': 'no_quantitative_gap', 'sub_question_id': sid, 'dimension': sq['dimension'],
                'statement': f"{sid} ({sq['dimension']}) is supported only by qualitative statements; no quantitative effect estimate or precision interval addresses it.",
                'basis': f"{len(rows)} evidence row(s) mapped to {sid} but 0 contain a quantitative estimate with sample size or interval",
                'basis_type': 'data_count', 'counts': {'evidence_rows': len(rows), 'quantitative_rows': 0,
                                                        'sources': len(src_ids), 'total_evidence_rows': len(evidence)},
                'related_query_ids': qids, 'evidence_ids': [e['evidence_id'] for e in rows], 'data_based': True,
                'suggested_next_step': f"Extract or prospectively collect quantitative measures for {sid} ({sq['dimension']}).",
                'priority': 'medium',
            })
    failed = analysis['failed']
    for f in failed:
        raw_gaps.append({
            'type': 'source_unavailable_gap', 'sub_question_id': None, 'source_id': f['source_id'],
            'dimension': 'availability',
            'statement': f"Record {f['source_id']} could not be retrieved ({f['reason']}); its evidence is missing and was not fabricated.",
            'basis': f"1 failed retrieval ({f['source_id']}: {f['reason']}) among {analysis['accounting']['total_records']} identified records",
            'basis_type': 'source_failure',
            'counts': {'failed_sources': len(failed), 'total_records': analysis['accounting']['total_records'],
                       'failed_source_ids': [f['source_id']]},
            'related_query_ids': [], 'evidence_ids': [], 'data_based': True,
            'suggested_next_step': f"Obtain an accessible full text for {f['source_id']} (reason: {f['reason']}) before drawing conclusions that depend on it.",
            'priority': 'high',
        })
    if proposal:
        unknown_checks = [(c['candidate_id'], ch) for c in proposal.get('candidates', []) for ch in c['checks'] if ch['status'] == 'unknown']
        if unknown_checks:
            cand_ids = sorted({cid for cid, _ in unknown_checks})
            raw_gaps.append({
                'type': 'candidate_data_gap', 'sub_question_id': None, 'dimension': 'proposal',
                'statement': f"Feasibility checks for {', '.join(cand_ids)} are incomplete because some candidate attributes are missing; these candidates cannot be recommended.",
                'basis': f"{len(unknown_checks)} unknown constraint check(s) across {len(cand_ids)} candidate(s)",
                'basis_type': 'data_count',
                'counts': {'unknown_checks': len(unknown_checks), 'candidates_affected': len(cand_ids),
                           'candidates_total': proposal['summary']['candidates_total']},
                'related_query_ids': [], 'evidence_ids': [], 'data_based': True,
                'suggested_next_step': 'Obtain the missing candidate attributes before feasibility can be verified.',
                'priority': 'high',
            })
    if trend and trend.get('requested') and trend.get('missing_years'):
        yrs = trend['missing_years']
        raw_gaps.append({
            'type': 'temporal_coverage_gap', 'sub_question_id': None, 'dimension': 'trend',
            'statement': f"The time window {format_time_range(nc.get('time_range'))} has no included source in year(s) {', '.join(str(y) for y in yrs)}.",
            'basis': f"{len(yrs)} year(s) with 0 included sources in the requested time window",
            'basis_type': 'data_count',
            'counts': {'missing_years': len(yrs), 'years_in_window': len(trend.get('years', [])),
                       'observed_years': len(trend.get('observed_years_with_sources', []))},
            'related_query_ids': [], 'evidence_ids': [], 'data_based': True,
            'suggested_next_step': 'Search specifically for sources published in the uncovered year(s) before claiming a temporal trend.',
            'priority': 'medium',
        })
    gaps = []
    for i, g in enumerate(raw_gaps, start=1):
        item = {'gap_id': f'GAP-{i:03d}'}
        item.update(g)
        item['inference_label'] = 'data_derived_from_counts'
        gaps.append(item)
    return gaps


# ---------------------------------------------------------------------------
# claim synthesis, grading and citation binding
# ---------------------------------------------------------------------------
def _shorten(text, limit=140):
    t = norm_text(text)
    return t if len(t) <= limit else t[:limit - 3].rstrip() + '...'


def _design_set(rows):
    out = set()
    for r in rows:
        d = norm_text(r.get('study_design')).lower()
        if d:
            out.add(d)
    return out


def _grade_rows(rows, status):
    if not rows:
        return 'none', 'no evidence rows support this claim', 'no_evidence'
    sup = sum(1 for r in rows if r['direction'] == 'supports')
    con = sum(1 for r in rows if r['direction'] == 'contradicts')
    n_sources = len({r['source_id'] for r in rows})
    quant = [r for r in rows if r.get('has_quantitative')]
    designs = _design_set(rows)
    has_meta = any('meta' in d for d in designs)
    max_n = max([r['sample_size'] for r in rows if r.get('sample_size')] or [0])
    max_studies = max([r['study_count'] for r in rows if r.get('study_count')] or [0])
    if status == 'conflicting' or (sup and con):
        return ('low',
                f"conflicting directions: {sup} supporting row(s) vs {con} contradicting row(s) across {n_sources} source(s); conflict retained unresolved",
                'conflicting')
    consistency = 'single_source' if n_sources == 1 else 'consistent'
    if not quant:
        return 'low', f"qualitative only: {len(rows)} row(s) from {n_sources} source(s) with no quantitative estimate", consistency
    if has_meta and n_sources >= 3 and max_studies >= 10:
        return 'high', f"pooled meta-analysis ({max_studies} studies) plus {n_sources} independent sources with consistent direction", consistency
    if has_meta and (n_sources >= 2 or max_studies >= 5):
        return 'moderate', f"meta-analytic evidence ({max_studies or 'unspecified'} pooled studies) in {n_sources} source(s), direction consistent", consistency
    trial_like = any(any(k in d for k in ('rct', 'random', 'experimental', 'trial', 'non-inferior')) for d in designs)
    if n_sources >= 2 and trial_like:
        return ('moderate' if max_n >= 100 else 'low',
                f"{n_sources} controlled/experimental sources with consistent direction; largest sample size {max_n or 'unreported'}",
                consistency)
    if n_sources >= 2:
        return 'low', f"{n_sources} sources with consistent direction but no pooled or adequately powered comparative evidence", consistency
    return 'low', f"single source ({next(iter(designs), 'design unreported')}) without independent replication", consistency


def _ev_value_text(e):
    if e.get('effect_phrase'):
        return _shorten(e['effect_phrase'], 110)
    if e.get('has_quantitative') and e.get('value') is not None:
        unit = e.get('unit') or ''
        ci = ''
        if e.get('ci_low') is not None and e.get('ci_high') is not None:
            ci = f" 95%CI [{_fmt_num(e['ci_low'])}, {_fmt_num(e['ci_high'])}]"
        return f"{e['metric']} {_fmt_num(e['value'])}{unit}{ci}"
    return _shorten(e['quote'], 90)


def _side_brief(rows, limit=4):
    parts = []
    for e in rows[:limit]:
        yr = e.get('year') if e.get('year') else 'n.d.'
        parts.append(f"{_ev_value_text(e)} [{e['evidence_id']}, {e['source_id']}, {yr}]")
    if len(rows) > limit:
        parts.append(f"(+{len(rows) - limit} more)")
    return '; '.join(parts) if parts else 'none'


def build_claims(nc, feats, decomp, analysis, conflicts):
    zh = feats['zh']
    evidence = analysis['evidence']
    ev_by_id = {e['evidence_id']: e for e in evidence}
    label_map = {'hba1c': 'HbA1c', 'fasting': '间歇性禁食' if zh else 'intermittent fasting'}
    claims = []
    for i, sq in enumerate(decomp['sub_questions'], start=1):
        cid = f'CL-{i:03d}'
        sid = sq['sub_question_id']
        rows = [e for e in evidence if sid in e['sub_question_ids']]
        ev_ids = [e['evidence_id'] for e in rows]
        relevant_conflicts = [c for c in conflicts if any(eid in c['evidence_ids'] for eid in ev_ids)]
        conflict_ids = [c['conflict_id'] for c in relevant_conflicts]
        support_rows = [e for e in rows if e['direction'] == 'supports']
        oppose_rows = [e for e in rows if e['direction'] == 'contradicts']
        if conflict_ids:
            status = 'conflicting'
        elif rows:
            status = 'supported'
        else:
            status = 'insufficient_evidence'
        fams = [e.get('metric_family') for e in rows if e.get('metric_family') and e['metric_family'] != 'general']
        fam_label = fams[0] if fams else '_'.join(feats['focus'][:2])
        n_sources = len({e['source_id'] for e in rows})
        quant_rows = [e for e in rows if e.get('has_quantitative')]
        if status == 'conflicting':
            cf_txt = '; '.join(f"{c['conflict_id']} on {fam_label} ({c['kind']})" for c in relevant_conflicts)
            disp = label_map.get(fam_label) or (_concept_label(fam_label, zh) if fam_label in CONCEPTS else str(fam_label).replace('_', ' '))
            first_cf = relevant_conflicts[0]
            cf_sup_rows = [ev_by_id[i] for i in first_cf.get('supporting_evidence_ids', []) if i in ev_by_id]
            cf_con_rows = [ev_by_id[i] for i in first_cf.get('contradicting_evidence_ids', []) if i in ev_by_id]
            sup_txt = _side_brief(cf_sup_rows, 4)
            con_txt = _side_brief(cf_con_rows, 4)
            cf_sup_src = ', '.join(first_cf.get('supporting_sources', []))
            cf_con_src = ', '.join(first_cf.get('contradicting_sources', []))
            cf_factors = ', '.join(first_cf.get('scope_factors', [])) or ('无元数据可解释因素' if zh else 'no metadata-level factor identified')
            cf_ci = (first_cf.get('quantitative_comparison') or {}).get('assessment', '')
            dim = sq['dimension']
            if dim == 'scope':
                inc_years = safe_span(sorted({s['year'] for s in analysis['included_sources'] if s.get('year')}))
                if zh:
                    statement = (f"范围与定义：纳入{len(analysis['included_sources'])}篇来源、抽取{len(evidence)}条带精确原文跨度的证据（年份{inc_years}）；"
                                 f"但在{disp}上来源结论不一致（{cf_txt}）。支持方：{sup_txt}；反对方：{con_txt}。该分歧不强行合并为单边结论。")
                else:
                    statement = (f"Scope and definitions: {len(analysis['included_sources'])} source(s) were included and {len(evidence)} exact-span evidence row(s) extracted "
                                 f"(years {inc_years}); however, the sources disagree on {disp} ({cf_txt}). Supporting side: {sup_txt}. "
                                 f"Contradicting side: {con_txt}. The disagreement is not collapsed into a single scope statement.")
            elif dim == 'mechanism':
                mechs = [e['mechanism_phrase'] or _shorten(e['quote'], 90) for e in rows if e.get('mechanism')]
                m_txt = '; '.join(_shorten(m, 100) for m in mechs[:2]) or ('来源未给出明确机制陈述' if zh else 'no explicit mechanism statement in these rows')
                if zh:
                    statement = (f"机制：来源提出的机制线索为{m_txt}；但{disp}上的证据本身存在冲突（{cf_txt}），因此机制解释仅为来源陈述、仍属暂定。"
                                 f"支持方：{sup_txt}；反对方：{con_txt}。")
                else:
                    statement = (f"Mechanism: sources propose {m_txt}; however, the evidence on {disp} is itself conflicting ({cf_txt}), so this explanation stays "
                                 f"tentative and is not a verified causal pathway. Supporting side: {sup_txt}. Contradicting side: {con_txt}.")
            elif dim == 'conflict':
                if zh:
                    statement = (f"冲突与一致性：{first_cf['conflict_id']}（{disp}，{first_cf['kind']}）显示{len(first_cf.get('supporting_sources', []))}篇支持来源（{cf_sup_src}）"
                                 f"与{len(first_cf.get('contradicting_sources', []))}篇矛盾来源（{cf_con_src}）结论不一致。支持方：{sup_txt}；反对方：{con_txt}。"
                                 f"可解释差异的研究层面因素：{cf_factors}；置信区间比较：{cf_ci or 'unavailable'}。处理：双方并列保留、不强行合并。")
                else:
                    statement = (f"Conflict and consistency: {first_cf['conflict_id']} ({disp}, {first_cf['kind']}) pits {len(first_cf.get('supporting_sources', []))} supporting source(s) "
                                 f"({cf_sup_src}) against {len(first_cf.get('contradicting_sources', []))} contradicting source(s) ({cf_con_src}). Supporting side: {sup_txt}. "
                                 f"Contradicting side: {con_txt}. Candidate study-level factors: {cf_factors}; confidence-interval comparison: {cf_ci or 'unavailable'}. "
                                 f"Handling: both sides presented unresolved.")
            else:
                if zh:
                    statement = (f"效应：关于{disp}的证据存在冲突（{cf_txt}），不能归并为单一方向或合并估计。支持方：{sup_txt}；反对方：{con_txt}。"
                                 f"共{len(rows)}条证据（支持{len(cf_sup_rows)}条、矛盾{len(cf_con_rows)}条、定量{len(quant_rows)}条，来自{n_sources}篇来源），均带原文引用并列保留。")
                else:
                    statement = (f"Effect: evidence on {disp} is conflicting ({cf_txt}); the effect cannot be reduced to a single direction or pooled estimate. "
                                 f"Supporting rows: {sup_txt}. Contradicting rows: {con_txt}. All {len(rows)} row(s) "
                                 f"({len(cf_sup_rows)} supporting vs {len(cf_con_rows)} contradicting, {len(quant_rows)} quantitative, {n_sources} source(s)) are kept with verbatim quotes.")
        elif status == 'insufficient_evidence':
            if zh:
                statement = f"当前证据集不足以回答“{sq['question']}”：无可用证据行，无法作答，需要补充检索或新证据。"
            else:
                statement = f"Insufficient evidence to answer \"{sq['question']}\": zero usable evidence rows; cannot answer from the supplied corpus."
        else:
            dim = sq['dimension']
            if dim == 'scope':
                included = analysis['included_sources']
                years = sorted({s['year'] for s in included if s.get('year')})
                designs = sorted({norm_text(get_src_field(s, 'study_design')) for s in included if get_src_field(s, 'study_design')})
                if zh:
                    statement = (f"范围：共纳入{len(included)}篇来源（年份{safe_span(years)}；设计{('、'.join(designs) or '未报告')}），"
                                 f"提取{len(evidence)}条带原文跨度的证据行覆盖范围型子问题。")
                else:
                    statement = (f"Scope: {len(included)} included source(s) (years {safe_span(years)}; designs {', '.join(designs) or 'unreported'}) "
                                 f"yield {len(evidence)} span-bound evidence row(s) describing scope.")
            elif dim == 'mechanism':
                mechs = [e['mechanism_phrase'] or _shorten(e['quote'], 100) for e in rows if e.get('mechanism')]
                detail = '; '.join(_shorten(m, 110) for m in mechs[:3]) or _shorten(rows[0]['quote'], 140)
                if zh:
                    statement = f"机制线索（{len(rows)}条、{n_sources}篇来源）：来源报告了{detail}；这是来源原文的机制陈述，尚非因果验证。"
                else:
                    statement = f"Mechanism clues ({len(rows)} row(s), {n_sources} source(s)): sources report {detail}; these are source-stated mechanisms, not verified causation."
            elif dim == 'gap':
                clues = '; '.join(_shorten(e['quote'], 110) for e in rows[:3])
                if zh:
                    statement = f"证据边界与空白（{len(rows)}条、{n_sources}篇来源）：{clues}；这些边界来自来源陈述，需后续研究确认。"
                else:
                    statement = f"Evidence boundaries and gaps ({len(rows)} row(s), {n_sources} source(s)): {clues}; these are source-stated limitations requiring further research."
            else:
                signs = []
                if quant_rows:
                    vals = '; '.join(_ev_value_text(e) + f" [{e['evidence_id']}, {e['source_id']}]" for e in quant_rows[:4])
                    signs.append(vals)
                disp = label_map.get(fam_label) or (_concept_label(fam_label, zh) if fam_label in CONCEPTS else str(fam_label).replace('_', ' '))
                if dim == 'conflict':
                    if zh:
                        statement = (f"冲突与一致性（{len(rows)}条、{n_sources}篇来源）：未检测到方向相反的直接冲突；相关证据：{'；'.join(signs) if signs else '均为定性陈述'}。")
                    else:
                        statement = (f"Conflict and consistency ({len(rows)} row(s), {n_sources} source(s)): no direct direction conflict was detected; "
                                     f"related evidence: {'; '.join(signs) if signs else 'qualitative statements only'}.")
                elif zh:
                    statement = (f"关于{disp}，{len(rows)}条证据（{n_sources}篇来源，{len(quant_rows)}条定量）"
                                 f"方向一致地支持回答：{'；'.join(signs) if signs else '均为定性证据'}。")
                else:
                    statement = (f"On {disp}, {len(rows)} evidence row(s) from {n_sources} source(s) ({len(quant_rows)} quantitative) "
                                 f"consistently support the answer: {'; '.join(signs) if signs else 'qualitative statements only'}.")
        grade, basis, consistency = _grade_rows(rows, status)
        claim_type = 'insufficient' if not rows else ('inference' if (status == 'conflicting' or n_sources >= 2) else 'material_fact')
        citations = [{'evidence_id': e['evidence_id'], 'source_id': e['source_id'], 'orig_id': e['orig_id'],
                      'segment_id': e['segment_id'], 'quote': e['quote'], 'char_start': e['char_start'],
                      'char_end': e['char_end'], 'locator': copy.deepcopy(e['locator']),
                      'span_verified': bool(e['span_verified']), 'direction': e['direction'],
                      'metric_family': e['metric_family'], 'year': e['year']} for e in rows]
        pops = sorted({norm_text(e.get('population')).lower() for e in rows if norm_text(e.get('population'))})
        years = sorted({e['year'] for e in rows if e.get('year')})
        designs = sorted(_design_set(rows))
        claim = {
            'claim_id': cid, 'sub_question_id': sid, 'dimension': sq['dimension'],
            'statement': statement, 'status': status, 'claim_type': claim_type,
            'evidence_strength': grade, 'strength_grade': grade, 'grade': grade,
            'consistency': consistency, 'strength_basis': basis,
            'evidence_ids': ev_ids, 'citations': citations,
            'supporting_evidence_ids': [e['evidence_id'] for e in support_rows],
            'opposing_evidence_ids': [e['evidence_id'] for e in oppose_rows],
            'conflict_ids': conflict_ids,
            'counts': {'evidence_rows': len(rows), 'sources': n_sources, 'quantitative_rows': len(quant_rows),
                       'supporting_rows': len(support_rows), 'contradicting_rows': len(oppose_rows)},
            'scope': {'populations': pops, 'years': years, 'study_designs': designs,
                      'time_window': nc.get('time_range')},
            'citation_policy': 'every claim row binds to a verbatim quote with char_start/char_end and locator from the supplied source',
        }
        claims.append(claim)
        for e in rows:
            if cid not in e['used_in_claim_ids']:
                e['used_in_claim_ids'].append(cid)
            for c in relevant_conflicts:
                if c['conflict_id'] not in e['conflict_ids']:
                    e['conflict_ids'].append(c['conflict_id'])
    return claims


def safe_span(years):
    if not years:
        return 'unreported'
    return f"{years[0]}-{years[-1]}" if len(years) > 1 else str(years[0])


def build_direct_answer(nc, feats, analysis, evidence, conflicts, claims, gaps, proposal, trend):
    # Question-specific answer brief placed near the top of the result for direct consumption.
    zh = feats['zh']
    label_map = {'hba1c': 'HbA1c'}
    by_claim = {cl['dimension']: cl for cl in claims}
    ev_by_id = {e['evidence_id']: e for e in evidence}
    n_inc = len(analysis['included_sources'])
    sentences = []
    if not evidence:
        sentences.append('当前材料中未抽取到可用证据行，无法作答；下文列出检索空白与不可用来源。' if zh else
                         'No usable evidence rows could be extracted from the supplied material, so the question cannot be answered; retrieval gaps and unavailable sources are listed below.')
    else:
        if zh:
            sentences.append(f"证据基础：从{analysis['accounting']['total_records']}条记录中纳入{n_inc}篇来源，抽取{len(evidence)}条带精确原文跨度的证据行。")
        else:
            sentences.append(f"Evidence base: {n_inc} source(s) of {analysis['accounting']['total_records']} record(s) yield {len(evidence)} evidence row(s) with exact verbatim spans.")
        if conflicts:
            for c in conflicts[:3]:
                sup_rows = [ev_by_id[i] for i in c['supporting_evidence_ids'] if i in ev_by_id]
                con_rows = [ev_by_id[i] for i in c['contradicting_evidence_ids'] if i in ev_by_id]
                disp = label_map.get(c['metric_family']) or (_concept_label(c['metric_family'], zh) if c['metric_family'] in CONCEPTS else str(c['metric_family']).replace('_', ' '))
                if zh:
                    sentences.append(f"关键分歧：{disp}上存在未消解冲突（{c['conflict_id']}，{c['kind']}）。支持方：{_side_brief(sup_rows, 2)}；反对方：{_side_brief(con_rows, 2)}。双方证据并列保留，未强行合并。")
                else:
                    sentences.append(f"Key disagreement: evidence on {disp} conflicts ({c['conflict_id']}, {c['kind']}). Supporting: {_side_brief(sup_rows, 2)}. Contradicting: {_side_brief(con_rows, 2)}. Both sides are kept unresolved.")
        else:
            eff = by_claim.get('effect')
            if eff and eff['status'] == 'supported':
                sentences.append(_shorten(eff['statement'], 420))
        mech = by_claim.get('mechanism')
        if mech and mech.get('evidence_ids'):
            mechs = [ev_by_id[i].get('mechanism_phrase') or _shorten(ev_by_id[i]['quote'], 90) for i in mech['evidence_ids'][:2] if i in ev_by_id]
            if zh:
                sentences.append(f"机制线索：{'；'.join(_shorten(m, 100) for m in mechs)}（来源陈述，未做因果验证）。")
            else:
                sentences.append(f"Mechanism clues: {'; '.join(_shorten(m, 100) for m in mechs)} (source-stated, not causally verified).")
        if gaps:
            gtypes = []
            for g in gaps:
                if g['type'] not in gtypes:
                    gtypes.append(g['type'])
            first_gap = _shorten(gaps[0].get('statement', ''), 160)
            if zh:
                sentences.append(f"证据空白：{len(gaps)}项数据驱动空白（{('、'.join(gtypes))}），例如：{first_gap}。")
            else:
                sentences.append(f"Evidence gaps: {len(gaps)} data-derived gap(s) ({', '.join(gtypes)}), e.g. {first_gap}.")
        if trend and trend.get('requested') and trend.get('series'):
            ser = '; '.join(f"{x['year']}:{x['included_sources']}" for x in trend['series'])
            missing = ', '.join(str(y) for y in trend.get('missing_years', []) or [])
            if zh:
                sentences.append(f"年度趋势：各年纳入来源数 {ser}" + (f"；缺失年份 {missing}" if missing else '') + "。")
            else:
                sentences.append(f"Yearly trend: included sources per year {ser}" + (f"; missing years {missing}" if missing else '') + ".")
        if proposal.get('candidates'):
            sentences.append(('约束情景：' if zh else 'Bounded scenario: ') + _shorten(proposal.get('bounded_statement', ''), 420))
    short_answer = ' '.join(sentences)
    key_findings = []
    for cl in claims:
        key_findings.append({'claim_id': cl['claim_id'], 'sub_question_id': cl['sub_question_id'], 'dimension': cl['dimension'],
                             'finding': _shorten(cl['statement'], 320), 'status': cl['status'],
                             'strength_grade': cl['evidence_strength'], 'evidence_ids': list(cl['evidence_ids'])})
    conflict_summary = []
    for c in conflicts:
        conflict_summary.append({'conflict_id': c['conflict_id'], 'metric_family': c['metric_family'], 'kind': c['kind'],
                                 'supporting_sources': list(c['supporting_sources']),
                                 'contradicting_sources': list(c['contradicting_sources']),
                                 'scope_factors': list(c['scope_factors']), 'handling': c['handling'],
                                 'summary': _shorten(c['summary'], 360)})
    gap_summary = [{'gap_id': g['gap_id'], 'type': g['type'], 'statement': _shorten(g['statement'], 240),
                    'suggested_next_step': _shorten(g.get('suggested_next_step', ''), 160)} for g in gaps]
    return {
        'short_answer': short_answer,
        'key_findings': key_findings,
        'conflict_summary': conflict_summary,
        'gap_summary': gap_summary,
        'recommended_id': proposal.get('recommended_id'),
        'bounded_statement': _shorten(proposal.get('bounded_statement', ''), 420),
        'usage_note': 'short_answer answers the research question from the supplied corpus only; every finding maps to evidence_ids whose verbatim quote and char span live in evidence_matrix.evidence',
        'evidence_rows': len(evidence),
        'sources_included': n_inc,
    }


# ---------------------------------------------------------------------------
# structured narrative review
# ---------------------------------------------------------------------------
SECTION_BACKING = {
    'question_decomposition': 'decomposition', 'search_plan': 'search_plan', 'tool_log': 'tool_ledger',
    'tool_ledger': 'tool_ledger', 'evidence_matrix': 'evidence_matrix', 'conflict_analysis': 'conflicts',
    'conflicts': 'conflicts', 'synthesis': 'synthesis', 'review_themes': 'review', 'method_comparison': 'review.method_comparison',
    'research_gaps': 'gaps', 'gaps': 'gaps', 'uncertainty': 'uncertainty', 'screening_protocol': 'protocol',
    'protocol': 'protocol', 'bounded_proposal': 'bounded_proposal', 'proposal': 'bounded_proposal',
    'trend_analysis': 'trend', 'trend': 'trend', 'executive_summary': 'summary',
}


def build_review(nc, feats, decomp, plan, analysis, evidence, conflicts, claims, gaps, protocol, proposal, trend):
    zh = feats['zh']
    themes = []
    dim_labels = {'scope': '范围与定义', 'mechanism': '机制', 'effect': '效应与确定性', 'conflict': '冲突与一致性', 'gap': '证据空白与边界'}
    for i, cl in enumerate(claims, start=1):
        themes.append({
            'theme_id': f'TH-{i:03d}', 'sub_question_id': cl['sub_question_id'], 'dimension': cl['dimension'],
            'label': dim_labels.get(cl['dimension'], cl['dimension']) + (' theme' if not zh else '主题'),
            'synthesis_claim_id': cl['claim_id'], 'status': cl['status'], 'strength_grade': cl['evidence_strength'],
            'summary': _shorten(cl['statement'], 260), 'evidence_ids': list(cl['evidence_ids']),
            'conflict_ids': list(cl['conflict_ids']),
            'counts': dict(cl['counts']),
        })
    outcome_themes = []
    fams = []
    for e in evidence:
        fam = e.get('metric_family') or 'general'
        if fam not in fams:
            fams.append(fam)
    for fam in fams:
        rows = [e for e in evidence if (e.get('metric_family') or 'general') == fam]
        sup = [e for e in rows if e['direction'] == 'supports']
        con = [e for e in rows if e['direction'] == 'contradicts']
        quant = [e for e in rows if e.get('has_quantitative')]
        vals = '; '.join(_ev_label(e) for e in quant[:4])
        cf_ids = sorted({c['conflict_id'] for c in conflicts if c['metric_family'] == fam})
        outcome_themes.append({
            'metric_family': fam, 'evidence_ids': [e['evidence_id'] for e in rows],
            'sources': sorted({e['source_id'] for e in rows}), 'years': sorted({e['year'] for e in rows if e.get('year')}),
            'supporting_rows': len(sup), 'contradicting_rows': len(con), 'quantitative_rows': len(quant),
            'conflict_ids': cf_ids,
            'summary': (f"{fam}: {len(rows)} row(s), {len(sup)} supporting, {len(con)} contradicting"
                        + (f"; quantitative: {vals}" if vals else "; qualitative statements only")),
        })
    appraisal = {x['source_id']: x for x in protocol['quality_appraisal']['per_source']}
    srcs_by_id = {s['id']: s for s in analysis['included_sources']}
    method_rows = []
    for src in analysis['included_sources']:
        rows = [e for e in evidence if e['source_id'] == src['id']]
        sup = sum(1 for e in rows if e['direction'] == 'supports')
        con = sum(1 for e in rows if e['direction'] == 'contradicts')
        quant = [e for e in rows if e.get('has_quantitative')]
        app = appraisal.get(src['id'], {})
        method_rows.append({
            'source_id': src['id'], 'orig_id': src['orig_id'], 'year': src['year'], 'title': src['title'],
            'study_design': get_src_field(src, 'study_design'), 'population': get_src_field(src, 'population'),
            'sample_size_max': max([e['sample_size'] for e in rows if e.get('sample_size')] or [None]) if any(e.get('sample_size') for e in rows) else None,
            'study_count_max': max([e['study_count'] for e in rows if e.get('study_count')] or [None]) if any(e.get('study_count') for e in rows) else None,
            'evidence_rows': len(rows), 'quantitative_rows': len(quant),
            'supporting_rows': sup, 'contradicting_rows': con,
            'risk_of_bias': app.get('risk_of_bias'), 'appraisal_score_0_3': app.get('appraisal_score_0_3'),
            'metric_families': sorted({e['metric_family'] for e in rows}),
            'evidence_ids': [e['evidence_id'] for e in rows],
            'key_effect': ('; '.join(_shorten(e['effect_phrase'] or f"{e['metric']} {_fmt_num(e['value'])}{e['unit']}", 80) for e in quant[:3]) or 'qualitative only'),
        })
    conflict_fams = sorted({c['metric_family'] for c in conflicts})
    consensus_items = []
    single_items = []
    for ot in outcome_themes:
        if ot['metric_family'] == 'general' or ot['conflict_ids']:
            continue
        if len(ot['sources']) == 1:
            single_items.append({'metric_family': ot['metric_family'], 'sources': ot['sources'], 'note': 'single-source only'})
        else:
            consensus_items.append({
                'metric_family': ot['metric_family'],
                'statement': f"{ot['metric_family']}: {ot['supporting_rows']} supporting vs {ot['contradicting_rows']} contradicting row(s) across {len(ot['sources'])} sources with no detected direct conflict",
                'basis_evidence_ids': ot['evidence_ids'], 'sources': ot['sources'],
            })
    disagreement = [{'conflict_id': c['conflict_id'], 'metric_family': c['metric_family'], 'kind': c['kind'],
                     'supporting_sources': c['supporting_sources'], 'contradicting_sources': c['contradicting_sources'],
                     'scope_factors': c['scope_factors'], 'handling': c['handling'], 'summary': c['summary']}
                    for c in conflicts]
    consensus = {
        'consensus': consensus_items, 'disagreement': disagreement,
        'conflicting_families': conflict_fams,
        'single_source_families': [x['metric_family'] for x in single_items],
        'counts': {'consensus_items': len(consensus_items), 'disagreements': len(disagreement),
                   'conflicting_families': len(conflict_fams)},
    }
    agenda = []
    for i, g in enumerate(gaps, start=1):
        agenda.append({'agenda_id': f'AG-{i:03d}', 'gap_id': g['gap_id'], 'type': g['type'],
                       'priority': g.get('priority', 'medium'), 'question_or_action': g['suggested_next_step'],
                       'rationale': g['statement'], 'basis_counts': dict(g['counts']),
                       'related_query_ids': list(g.get('related_query_ids', []))})
    required = nc.get('output_contract', {}).get('required_sections') or []
    if isinstance(required, str):
        required = [required]
    sections = []
    for name in required:
        key = SECTION_BACKING.get(str(name).lower())
        sections.append({'section': str(name), 'present': True, 'backing_key': key or 'placeholder',
                         'note': 'backed by generated field ' + (key or 'placeholder (not in vocabulary)')})
    standard_order = ['question_decomposition', 'search_plan', 'tool_log', 'screening_protocol', 'evidence_matrix',
                      'conflict_analysis', 'synthesis', 'review_themes', 'method_comparison', 'trend_analysis',
                      'bounded_proposal', 'research_gaps', 'uncertainty']
    coverage = {str(name): (SECTION_BACKING.get(str(name).lower()) is not None) or str(name).lower() in ('executive_summary',) for name in required}
    counts = analysis['accounting']
    zh_narr = (
        f"本综述基于离线提供的{counts['total_records']}条记录，经去重{counts['duplicates_removed']}条、筛选排除{counts['excluded_by_criteria']}条、"
        f"不可用{counts['failed_sources']}条后纳入{counts['included']}篇来源，抽取{len(evidence)}条带精确原文跨度的证据行。"
        f"共识别{len(conflicts)}项未消解冲突并并列呈现双方证据；形成{len(claims)}条子问题论断（强度等级："
        + '、'.join(f"{c['claim_id']}={c['evidence_strength']}" for c in claims) +
        f"）以及{len(gaps)}项数据驱动的研究空白。" +
        (f"趋势：{format_time_range(nc.get('time_range'))}内每年纳入来源数依次为"
         + '、'.join(f"{x['year']}:{x['included_sources']}" for x in trend['series']) + "。" if trend.get('series') else "") +
        f"约束情景：{proposal['bounded_statement']}"
    ) if zh else (
        f"This review screened {counts['total_records']} supplied records (duplicates removed {counts['duplicates_removed']}, "
        f"excluded {counts['excluded_by_criteria']}, unavailable {counts['failed_sources']}), included {counts['included']} sources and "
        f"extracted {len(evidence)} evidence rows with exact verbatim spans. It reports {len(conflicts)} unresolved conflict(s) with both sides, "
        f"{len(claims)} graded sub-question claims (" + ', '.join(f"{c['claim_id']}={c['evidence_strength']}" for c in claims) + f"), and {len(gaps)} data-derived gap(s). " +
        (f"Trend: yearly included sources over {format_time_range(nc.get('time_range'))} are "
         + ', '.join(f"{x['year']}:{x['included_sources']}" for x in trend['series']) + ". " if trend.get('series') else "") +
        f"Bounded scenario: {proposal['bounded_statement']}"
    )
    boundary_notes = []
    for c in conflicts:
        boundary_notes.append(f"Conflict {c['conflict_id']} on {c['metric_family']} remains unresolved and is presented with both sides.")
    for g in gaps:
        boundary_notes.append(f"{g['gap_id']} ({g['type']}): {g['basis']}.")
    if not boundary_notes:
        boundary_notes.append('No unresolved conflict or data-derived gap was detected; conclusions remain limited to the supplied corpus.')
    return {
        'themes': themes, 'outcome_themes': outcome_themes, 'method_comparison': method_rows,
        'method_comparison_summary': {
            'sources_compared': len(method_rows),
            'designs': sorted({str(r['study_design']) for r in method_rows if r.get('study_design')}),
            'total_evidence_rows': len(evidence),
            'sources_with_quantitative_rows': sum(1 for r in method_rows if r['quantitative_rows'] > 0),
        },
        'consensus_and_disagreement': consensus,
        'consensus': consensus_items, 'disagreement': disagreement,
        'research_agenda': agenda,
        'sections': sections, 'standard_section_order': standard_order,
        'required_sections_coverage': coverage,
        'narrative': zh_narr,
        'abstract': zh_narr,
        'boundary_notes': boundary_notes,
        'citation_policy': 'Claims cite evidence_ids; each citation carries the verbatim quote, character span into the supplied text, and its locator. Conflicting evidence is always shown for both sides.',
    }


# ---------------------------------------------------------------------------
# uncertainty, assumptions and contract-aware placeholders
# ---------------------------------------------------------------------------
STANDARD_RESULT_KEYS = ['case_id', 'status', 'research_question', 'output_contract', 'schema', 'run_meta',
                        'task_profile', 'decomposition', 'search_plan', 'tool_ledger', 'evidence_matrix',
                        'conflicts', 'synthesis', 'gaps', 'uncertainty', 'protocol', 'review', 'trend',
                        'bounded_proposal', 'verification', 'changes']


def contract_missing_fields(nc):
    contract = nc.get('output_contract') or {}
    req = contract.get('required_fields') or []
    if isinstance(req, str):
        req = [req]
    missing = []
    for name in req:
        key = str(name)
        if key in contract:
            continue
        if key in STANDARD_RESULT_KEYS or key in ('summary', 'evidence', 'conflicts'):
            if key in ('summary', 'evidence') and key not in contract:
                missing.append(key)
            continue
        missing.append(key)
    return missing


def build_uncertainty(nc, feats, decomp, analysis, conflicts, gaps, claims, protocol, proposal, trend):
    assumptions = []
    if not nc.get('time_range'):
        assumptions.append('no time range was supplied or parsed from the question; the search window is unspecified and no year-based screening was applied')
    if nc.get('question_placeholder'):
        assumptions.append('the research question is missing; a placeholder question was used with --allow-empty-question and conclusions are not question-specific')
    assumptions.append('offline deterministic run: no network search was executed; only the supplied corpus, criteria and logs were used')
    if not (nc['criteria']['include'] or nc['criteria']['exclude']):
        assumptions.append('no explicit eligibility criteria were supplied; all unique retrievable records were included and suggested protocol criteria are prospective only')
    assumptions.append('unresolved conflicts are presented with both sides and are never averaged or silently resolved to one side')
    if nc.get('duplicates'):
        assumptions.append(f"{len(nc['duplicates'])} duplicate record(s) were merged before counting and are not double-counted as evidence")
    cannot = []
    for c in conflicts:
        cannot.append({
            'type': 'unresolved_conflict', 'conflict_id': c['conflict_id'], 'metric_family': c['metric_family'],
            'kind': c['kind'], 'reason': 'sources disagree and study-level factors do not resolve the disagreement',
            'supporting_sources': c['supporting_sources'], 'contradicting_sources': c['contradicting_sources'],
            'scope_factors': c['scope_factors'],
            'needed_to_resolve': 'a prospectively designed study or individual-participant data stratified by ' + (', '.join(c['scope_factors']) or 'scope factors'),
        })
    for f in analysis['failed']:
        cannot.append({'type': 'source_unavailable', 'source_id': f['source_id'], 'reason': f['reason'],
                       'detail': 'content could not be read; no evidence was fabricated for this record'})
    for g in gaps:
        if g['type'] == 'retrieval_gap':
            cannot.append({'type': 'retrieval_gap', 'gap_id': g['gap_id'], 'sub_question_id': g.get('sub_question_id'),
                           'reason': g['statement']})
        elif g['type'] == 'no_quantitative_gap':
            cannot.append({'type': 'no_quantitative_estimate', 'gap_id': g['gap_id'], 'sub_question_id': g.get('sub_question_id'),
                           'reason': g['statement']})
    for c in proposal.get('candidates', []):
        for chk in c['checks']:
            if chk['status'] == 'unknown':
                cannot.append({'type': 'candidate_feasibility_unknown', 'candidate_id': c['candidate_id'],
                               'constraint_id': chk['constraint_id'], 'reason': chk['reason']})
    for c in proposal.get('constraints', []):
        if not c['evaluable']:
            cannot.append({'type': 'constraint_not_evaluable', 'constraint_id': c['constraint_id'],
                           'reason': c['raw_text']})
    if trend and trend.get('requested') and trend.get('missing_years'):
        cannot.append({'type': 'temporal_coverage_gap', 'missing_years': trend['missing_years'],
                       'reason': 'no included source in these years; trend across them cannot be determined'})
    ext_fail = []
    for i, entry in enumerate(nc.get('tool_log', []), start=1):
        if not isinstance(entry, dict):
            continue
        st = str(entry.get('status') or '').lower()
        http = entry.get('http') or entry.get('http_status') or entry.get('status_code')
        bad_http = False
        try:
            bad_http = http is not None and int(http) in (401, 403, 404, 408, 429) or (http is not None and int(http) >= 500)
        except (TypeError, ValueError):
            bad_http = False
        if st in FAILED_STATUSES or bad_http:
            ext_fail.append({'index': i, 'tool': entry.get('tool') or entry.get('name') or 'unspecified_tool',
                             'query': entry.get('query'), 'status': st or 'error', 'http': http,
                             'handling': 'logged as an external tool failure; offline run does not retry or fabricate results'})
    limitations = []
    for f in analysis['failed']:
        limitations.append(f"{f['source_id']} unavailable ({f['reason']}); its findings are missing from synthesis")
    for c in conflicts:
        limitations.append(f"Conflict {c['conflict_id']} on {c['metric_family']} is unresolved; both sides are reported")
    if any(cl['evidence_strength'] in ('low', 'very_low', 'none') for cl in claims):
        limitations.append('One or more claims are graded low/none due to conflicting, qualitative-only, single-source or absent evidence')
    if analysis['duplicates']:
        limitations.append(f"{len(analysis['duplicates'])} duplicate record(s) were removed before screening")
    if ext_fail:
        limitations.append(f"{len(ext_fail)} external tool failure(s) recorded in the supplied tool log")
    limitations.append('Synthesis is limited to the supplied corpus; no global completeness or novelty claim is made')
    limitations.append('Bounded recommendations are constraint-derived only and do not constitute completed experiments or new data')
    missing = contract_missing_fields(nc)
    return {
        'cannot_determine': cannot,
        'limitations': limitations,
        'assumptions': assumptions,
        'failed_sources': [dict(f) for f in analysis['failed']],
        'external_tool_failures': ext_fail,
        'duplicate_records': [dict(d) for d in analysis['duplicates']],
        'missing_contract_fields': missing,
        'offline': True,
        'network_calls': 0,
        'conflict_count': len(conflicts),
        'epistemic_note': 'statements distinguish source-reported facts (quotes) from cross-source inferences (claims) and data-derived gaps',
    }


# ---------------------------------------------------------------------------
# verification of result structure, evidence spans, claims and conflicts
# ---------------------------------------------------------------------------
def _prepare_verify(result, nc, need, errors):
    res = result if isinstance(result, dict) else {}
    need(isinstance(result, dict), 'result must be a JSON object')
    ctx = {'res': res, 'nc': nc, 'need': need, 'ev': [], 'claims': [], 'conflicts': [], 'gaps': [],
           'ev_by_id': {}, 'claim_by_id': {}, 'cf_by_id': {}, 'src_by_id': {s['id']: s for s in nc['sources']},
           'seg_text': {}, 'sq_ids': set()}
    for s in nc['sources']:
        for seg in s.get('segments', []):
            ctx['seg_text'][seg['segment_id']] = seg['text']
    schema = res.get('schema') if isinstance(res.get('schema'), dict) else {}
    top = schema.get('required_top_level') if isinstance(schema.get('required_top_level'), list) else STANDARD_RESULT_KEYS
    for key in top:
        need(key in res, f"schema: required top-level field {key} is missing")
    need(schema.get('version') == VERSION, f"schema: version mismatch (expected {VERSION})")
    need(res.get('status') in SCHEMA_ENUMS['status'], f"schema: invalid status {res.get('status')!r}")
    run_meta = res.get('run_meta') if isinstance(res.get('run_meta'), dict) else {}
    need(run_meta.get('version') == VERSION, 'run_meta: version mismatch')
    need(run_meta.get('offline') is True and run_meta.get('network_calls') == 0, 'run_meta: offline/no-network flags invalid')
    need(run_meta.get('fabricated_sources') is False, 'run_meta: fabricated_sources must be false')
    expected_case = nc['case_id']
    contract = nc.get('output_contract') or {}
    need(res.get('output_contract') == contract, 'output_contract: contract object was altered')
    for k, v in contract.items():
        need(k in res, f"output_contract: field {k} missing from result")
        if k in res:
            need(res[k] == v, f"contract field value changed: {k}")
    missing = contract_missing_fields(nc)
    unc = res.get('uncertainty') if isinstance(res.get('uncertainty'), dict) else {}
    need(unc.get('missing_contract_fields') == missing, 'output_contract: missing_contract_fields list does not match required_fields')
    for name in missing:
        need(name in res and res[name] is None, f"output_contract: required placeholder {name} must exist with null value")
    tr = nc.get('time_range')
    rq = res.get('research_question') if isinstance(res.get('research_question'), dict) else {}
    slots = rq.get('slots') if isinstance(rq.get('slots'), dict) else {}
    need(slots.get('time_range') == tr, 'decomposition: research_question.slots.time_range does not match the case time_range')
    need(rq.get('question') == nc['question'], 'research_question: question text does not match input')
    ctx.update({'schema': schema, 'run_meta': run_meta, 'contract': contract, 'tr': tr,
                'ev': res.get('evidence_matrix', {}).get('evidence', []) if isinstance(res.get('evidence_matrix'), dict) else [],
                'claims': res.get('synthesis', {}).get('claims', []) if isinstance(res.get('synthesis'), dict) else [],
                'conflicts': res.get('conflicts', []) if isinstance(res.get('conflicts'), list) else [],
                'gaps': res.get('gaps', []) if isinstance(res.get('gaps'), list) else []})
    need(isinstance(ctx['ev'], list) and isinstance(ctx['claims'], list) and isinstance(ctx['conflicts'], list) and isinstance(ctx['gaps'], list),
         'schema: evidence, claims, conflicts and gaps must be lists')
    return ctx


def _verify_core(ctx):
    res, nc, need = ctx['res'], ctx['nc'], ctx['need']
    ev, claims, conflicts = ctx['ev'], ctx['claims'], ctx['conflicts']
    src_by_id = ctx['src_by_id']
    matrix = res.get('evidence_matrix') if isinstance(res.get('evidence_matrix'), dict) else {}
    # ---- decomposition and search plan ----
    dec = res.get('decomposition') if isinstance(res.get('decomposition'), dict) else {}
    sqs = dec.get('sub_questions') if isinstance(dec.get('sub_questions'), list) else []
    sq_ids = [s.get('sub_question_id') for s in sqs if isinstance(s, dict)]
    ctx['sq_ids'] = set(sq_ids)
    need(len(sq_ids) >= 3, 'decomposition: at least three sub-questions are required')
    need(len(sq_ids) == len(set(sq_ids)), 'decomposition: duplicate sub_question_id values')
    need(all(isinstance(i, str) and re.match(ID_PATTERNS['sub_question'], i) for i in sq_ids),
         'decomposition: sub_question_id format invalid')
    total_deps = 0
    for sq in sqs:
        if not isinstance(sq, dict):
            continue
        sid = sq.get('sub_question_id')
        need(bool(sq.get('question')) and bool(sq.get('dimension')), f"decomposition: sub-question {sid} lacks question/dimension")
        for dep in sq.get('depends_on') or []:
            total_deps += 1
            need(dep in ctx['sq_ids'], f"decomposition: sub-question {sid} depends on unknown {dep}")
            need(dep != sid, f"decomposition: sub-question {sid} depends on itself")
    # cycle detection
    graph = {s.get('sub_question_id'): [d for d in (s.get('depends_on') or [])] for s in sqs if isinstance(s, dict)}
    visiting, visited = set(), set()

    def has_cycle(node):
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for d in graph.get(node, []):
            if has_cycle(d):
                return True
        visiting.discard(node)
        visited.add(node)
        return False
    need(not any(has_cycle(n) for n in graph), 'decomposition: dependency graph contains a cycle')
    plan = res.get('search_plan') if isinstance(res.get('search_plan'), dict) else {}
    queries = plan.get('queries') if isinstance(plan.get('queries'), list) else []
    need(len(queries) >= len(sq_ids), 'search_plan: fewer queries than sub-questions')
    q_ids = [q.get('query_id') for q in queries if isinstance(q, dict)]
    need(len(q_ids) == len(set(q_ids)), 'search_plan: duplicate query_id values')
    planned = 0
    for q in queries:
        if not isinstance(q, dict):
            continue
        need(q.get('query_id') and re.match(ID_PATTERNS['query'], str(q.get('query_id'))), f"search_plan: bad query_id {q.get('query_id')!r}")
        need(q.get('sub_question_id') in ctx['sq_ids'], f"search_plan: query {q.get('query_id')} maps to unknown sub-question")
        need(bool(q.get('query')), f"search_plan: query {q.get('query_id')} has empty query text")
        if q.get('status') == 'planned':
            planned += 1
        elif q.get('status') == 'deduplicated':
            need(q.get('dedup_of') in q_ids, f"search_plan: query {q.get('query_id')} dedup_of is invalid")
        else:
            need(False, f"search_plan: query {q.get('query_id')} has invalid status {q.get('status')!r}")
    need(plan.get('dependency_edges') == total_deps, 'search_plan: dependency_edges does not equal the number of sub-question dependencies')
    w_qids = [qid for w in plan.get('waves', []) if isinstance(w, dict) for qid in w.get('queries', [])]
    need(len(w_qids) == planned and len(set(w_qids)) == planned, 'search_plan: wave queries do not exactly cover planned queries')
    budget = plan.get('budget') if isinstance(plan.get('budget'), dict) else {}
    need(budget.get('planned_search_calls') == planned, 'search_plan: budget.planned_search_calls mismatch')
    need(budget.get('deduplicated_queries') == len(queries) - planned, 'search_plan: budget.deduplicated_queries mismatch')
    need(plan.get('deduplicated_queries') == len(queries) - planned, 'search_plan: deduplicated_queries mismatch')
    # ---- evidence rows ----
    ev_by_id = {}
    for e in ev:
        if not isinstance(e, dict):
            need(False, 'evidence_matrix: non-object evidence row')
            continue
        eid = e.get('evidence_id')
        need(isinstance(eid, str) and re.match(ID_PATTERNS['evidence'], eid), f"evidence_matrix: bad evidence_id {eid!r}")
        need(eid not in ev_by_id, f"evidence_matrix: duplicate evidence_id {eid}")
        ev_by_id[eid] = e
        sid = e.get('source_id')
        need(sid in src_by_id, f"evidence {eid}: unknown source_id {sid!r}")
        need(e.get('direction') in SCHEMA_ENUMS['evidence_direction'], f"evidence {eid}: invalid direction {e.get('direction')!r}")
        need(isinstance(e.get('sub_question_ids'), list) and e['sub_question_ids'] and all(q in ctx['sq_ids'] for q in e['sub_question_ids']),
             f"evidence {eid}: sub_question_ids must be non-empty and reference known sub-questions")
        need(isinstance(e.get('locator'), dict), f"evidence {eid}: locator must be an object")
        if e.get('ci_low') is not None and e.get('ci_high') is not None:
            need(e['ci_low'] <= e['ci_high'], f"evidence {eid}: confidence interval bounds are reversed")
        src = src_by_id.get(sid)
        if src is not None:
            need(not src.get('failed'), f"evidence {eid}: draws on unavailable source {sid}")
            need(not src.get('duplicate_of'), f"evidence {eid}: draws on duplicate record {sid}")
            if e.get('text_ref') == 'segment':
                txt = ctx['seg_text'].get(e.get('segment_id'))
            else:
                txt = src.get('text', '')
            st, en = e.get('char_start'), e.get('char_end')
            ok_span = isinstance(txt, str) and isinstance(st, int) and isinstance(en, int) and 0 <= st < en <= len(txt) and txt[st:en] == e.get('quote')
            need(ok_span, f"evidence {eid}: quote does not match supplied text at char_start/char_end")
            need(e.get('span_verified') is True and ok_span, f"evidence {eid}: span_verified must be true and consistent")
    ctx['ev_by_id'] = ev_by_id
    need(len(ev_by_id) == len(ev), 'evidence_matrix: evidence_id values must be unique')
    return ctx


def _verify_claims_conflicts(ctx):
    res, nc, need = ctx['res'], ctx['nc'], ctx['need']
    ev, claims, conflicts = ctx['ev'], ctx['claims'], ctx['conflicts']
    src_by_id = ctx['src_by_id']
    ev_by_id = ctx['ev_by_id']
    # ---- claims, citations, backlinks ----
    claim_ids = []
    for cl in claims:
        if not isinstance(cl, dict):
            need(False, 'synthesis: non-object claim')
            continue
        cid = cl.get('claim_id')
        claim_ids.append(cid)
        need(isinstance(cid, str) and re.match(ID_PATTERNS['claim'], cid), f"synthesis: bad claim_id {cid!r}")
        need(cl.get('status') in SCHEMA_ENUMS['claim_status'], f"claim {cid}: invalid status {cl.get('status')!r}")
        need(cl.get('evidence_strength') in SCHEMA_ENUMS['strength_grade'], f"claim {cid}: invalid strength grade {cl.get('evidence_strength')!r}")
        need(cl.get('claim_type') in SCHEMA_ENUMS['claim_type'], f"claim {cid}: invalid claim_type {cl.get('claim_type')!r}")
        need(bool(cl.get('statement')) and bool(cl.get('strength_basis')), f"claim {cid}: statement and strength_basis must be non-empty")
        need(cl.get('sub_question_id') in ctx['sq_ids'], f"claim {cid}: unknown sub_question_id")
        eids = cl.get('evidence_ids') if isinstance(cl.get('evidence_ids'), list) else []
        need(len(eids) == len(set(eids)), f"claim {cid}: duplicate evidence_ids")
        for eid in eids:
            need(eid in ev_by_id, f"claim {cid} references unknown evidence id {eid}")
        for cfid in cl.get('conflict_ids') or []:
            need(cfid in [c.get('conflict_id') for c in conflicts if isinstance(c, dict)], f"claim {cid} references unknown conflict id {cfid}")
        # status must follow evidence rows and conflicts
        rows = [ev_by_id[i] for i in eids if i in ev_by_id]
        expected_status = 'insufficient_evidence' if not rows else ('conflicting' if cl.get('conflict_ids') else 'supported')
        need(cl.get('status') == expected_status, f"claim {cid}: status {cl.get('status')!r} inconsistent with evidence/conflicts (expected {expected_status})")
        expected_cf = sorted({c.get('conflict_id') for c in conflicts if isinstance(c, dict) and any(i in (c.get('evidence_ids') or []) for i in eids)})
        need(sorted(cl.get('conflict_ids') or []) == expected_cf, f"claim {cid}: conflict_ids do not match conflicts touching its evidence")
        need(sorted(cl.get('supporting_evidence_ids') or []) == sorted([r['evidence_id'] for r in rows if r.get('direction') == 'supports']),
             f"claim {cid}: supporting_evidence_ids mismatch")
        need(sorted(cl.get('opposing_evidence_ids') or []) == sorted([r['evidence_id'] for r in rows if r.get('direction') == 'contradicts']),
             f"claim {cid}: opposing_evidence_ids mismatch")
        cits = cl.get('citations') if isinstance(cl.get('citations'), list) else []
        need(len(cits) == len(eids), f"claim {cid}: citations must exactly match evidence_ids")
        need(sorted([c.get('evidence_id') for c in cits if isinstance(c, dict)]) == sorted(eids),
             f"claim {cid}: citations reference a different evidence id set")
        for cit in cits:
            if not isinstance(cit, dict):
                continue
            eid = cit.get('evidence_id')
            row = ev_by_id.get(eid)
            if not row:
                need(False, f"claim {cid}: citation references unknown evidence id {eid}")
                continue
            need(cit.get('quote') == row.get('quote') and cit.get('char_start') == row.get('char_start') and
                 cit.get('char_end') == row.get('char_end') and cit.get('source_id') == row.get('source_id') and
                 cit.get('locator') == row.get('locator'),
                 f"claim {cid}: citation {eid} span/locator does not match its evidence row")
            need(cit.get('span_verified') is True, f"claim {cid}: citation {eid} span_verified is not true")
            src = src_by_id.get(row.get('source_id'))
            if src is not None:
                txt = ctx['seg_text'].get(row.get('segment_id')) if row.get('text_ref') == 'segment' else src.get('text', '')
                st, en = cit.get('char_start'), cit.get('char_end')
                okc = isinstance(txt, str) and isinstance(st, int) and isinstance(en, int) and 0 <= st < en <= len(txt) and txt[st:en] == cit.get('quote')
                need(okc, f"claim {cid}: citation {eid} quote does not match supplied text")
        ctx.setdefault('claim_backlinks', []).append((cid, eids))
    need(len(claim_ids) == len(set(claim_ids)), 'synthesis: duplicate claim_id values')
    need(sorted(claim_ids) == sorted([f'CL-{i:03d}' for i in range(1, len(ctx['sq_ids']) + 1)]),
         'synthesis: claims must provide exactly one CL-xxx claim per sub-question')
    ctx['claim_by_id'] = {c.get('claim_id'): c for c in claims if isinstance(c, dict)}
    # backlinks from evidence rows to claims
    for cid, eids in ctx.get('claim_backlinks', []):
        for eid in eids:
            if eid in ev_by_id:
                need(cid in (ev_by_id[eid].get('used_in_claim_ids') or []), f"evidence {eid}: missing claim backlink {cid}")
    # ---- conflicts ----
    cf_by_id = {}
    for c in conflicts:
        if not isinstance(c, dict):
            need(False, 'conflicts: non-object entry')
            continue
        cfid = c.get('conflict_id')
        need(isinstance(cfid, str) and re.match(ID_PATTERNS['conflict'], cfid), f"conflicts: bad conflict_id {cfid!r}")
        need(cfid not in cf_by_id, f"conflicts: duplicate conflict_id {cfid}")
        cf_by_id[cfid] = c
    for cfid, c in cf_by_id.items():
        need(c.get('handling') == 'both_presented_unresolved',
             f"conflict {cfid}: handling {c.get('handling')!r} resolved to one side; must be both_presented_unresolved")
        eids = c.get('evidence_ids') or []
        need(len(eids) >= 2, f"conflict {cfid}: needs evidence from both sides")
        for eid in eids:
            need(eid in ev_by_id, f"conflict {cfid}: references unknown evidence id {eid}")
        sup = c.get('supporting_evidence_ids') or []
        con = c.get('contradicting_evidence_ids') or []
        need(bool(sup) and bool(con), f"conflict {cfid}: both supporting and contradicting evidence are required")
        need(all(i in eids for i in sup) and all(i in eids for i in con), f"conflict {cfid}: side ids must be subsets of evidence_ids")
        need(all(ev_by_id.get(i, {}).get('direction') == 'supports' for i in sup), f"conflict {cfid}: supporting ids do not all support")
        need(all(ev_by_id.get(i, {}).get('direction') == 'contradicts' for i in con), f"conflict {cfid}: contradicting ids do not all contradict")
        sup_src = {ev_by_id.get(i, {}).get('source_id') for i in sup}
        con_src = {ev_by_id.get(i, {}).get('source_id') for i in con}
        need(len(sup_src | con_src) >= 2, f"conflict {cfid}: conflict requires at least two distinct sources")
        need(sorted(c.get('supporting_sources') or []) == sorted(sup_src), f"conflict {cfid}: supporting_sources mismatch")
        need(sorted(c.get('contradicting_sources') or []) == sorted(con_src), f"conflict {cfid}: contradicting_sources mismatch")
        need(bool(c.get('scope_factors')), f"conflict {cfid}: scope_factors must not be empty")
        qc = c.get('quantitative_comparison') if isinstance(c.get('quantitative_comparison'), dict) else {}
        need(('ci_non_overlap' in str(c.get('kind', ''))) == bool(qc.get('any_ci_disjoint')),
             f"conflict {cfid}: ci_non_overlap kind disagrees with quantitative_comparison.any_ci_disjoint")
        for eid in eids:
            if eid in ev_by_id:
                need(cfid in (ev_by_id[eid].get('conflict_ids') or []), f"evidence {eid}: missing conflict backlink {cfid}")
    try:
        recomputed = detect_conflicts(ev, src_by_id)
    except Exception:
        recomputed = None
    if recomputed is not None:
        rec_fams = sorted(x['metric_family'] for x in recomputed)
        res_fams = sorted(x.get('metric_family') for x in conflicts if isinstance(x, dict))
        for fam in rec_fams:
            if fam not in res_fams:
                need(False, f"conflict check: conflict on metric family {fam} was omitted from conflicts")
        for fam in res_fams:
            if fam not in rec_fams:
                need(False, f"conflict check: reported metric family {fam} is not supported by the evidence directions")
    ctx['cf_by_id'] = cf_by_id
    return ctx


def _verify_extended_a(ctx):
    res, nc, need = ctx['res'], ctx['nc'], ctx['need']
    ev, claims, conflicts, gaps = ctx['ev'], ctx['claims'], ctx['conflicts'], ctx['gaps']
    matrix = res.get('evidence_matrix') if isinstance(res.get('evidence_matrix'), dict) else {}
    sm = matrix.get('source_matrix') if isinstance(matrix.get('source_matrix'), list) else []
    # ---- record accounting ----
    acc = matrix.get('accounting') if isinstance(matrix.get('accounting'), dict) else {}
    decisions = [m.get('decision') for m in sm if isinstance(m, dict)]
    need(all(d in SCHEMA_ENUMS['record_decision'] for d in decisions), 'accounting: invalid record decision value')
    need(sorted([m.get('source_id') for m in sm if isinstance(m, dict)]) == sorted([s['id'] for s in nc['sources']]),
         'accounting: source_matrix must contain every input record exactly once')
    c_in = decisions.count('included')
    c_ex = decisions.count('excluded')
    c_fa = decisions.count('failed')
    c_du = decisions.count('duplicate')
    exp_acc = {'total_records': len(nc['sources']), 'included': c_in, 'excluded_by_criteria': c_ex,
               'failed_sources': c_fa, 'duplicates_removed': c_du, 'accounted_total': c_in + c_ex + c_fa + c_du}
    for k, v in exp_acc.items():
        need(acc.get(k) == v, f"accounting: {k} is {acc.get(k)!r} but source records imply {v}")
    need(acc.get('balanced') is True and acc.get('accounted_total') == acc.get('total_records'),
         'accounting: records are not fully accounted for (included+excluded+failed+duplicates must equal total)')
    need(len(matrix.get('excluded') or []) == c_ex, 'accounting: excluded list length does not match excluded_by_criteria')
    need(len(matrix.get('failed') or []) == c_fa, 'accounting: failed list length does not match failed_sources')
    need(len(matrix.get('duplicates') or []) == c_du, 'accounting: duplicates list length does not match duplicates_removed')
    for m in sm:
        if isinstance(m, dict) and m.get('decision') == 'excluded':
            need(bool(m.get('reasons')) and all(r.get('rule_id') for r in m.get('reasons', [])),
                 f"accounting: excluded record {m.get('source_id')} lacks rule ids")
    decision_by_id = {m.get('source_id'): m.get('decision') for m in sm if isinstance(m, dict)}
    for e in ev:
        need(decision_by_id.get(e.get('source_id')) == 'included',
             f"evidence {e.get('evidence_id')}: source {e.get('source_id')} is not marked included")
    ms = matrix.get('summary') if isinstance(matrix.get('summary'), dict) else {}
    exp_ms = {'evidence_rows': len(ev), 'span_verified_rows': sum(1 for e in ev if e.get('span_verified')),
              'sources_included': c_in, 'sources_excluded': c_ex, 'sources_failed': c_fa, 'duplicates_removed': c_du,
              'claims_with_citations': sum(1 for c in claims if c.get('citations')),
              'citations_total': sum(len(c.get('citations') or []) for c in claims)}
    for k, v in exp_ms.items():
        need(ms.get(k) == v, f"evidence_matrix: summary.{k} is {ms.get(k)!r}, expected {v}")
    ctx.update({'matrix': matrix, 'sm': sm, 'acc': acc, 'c_in': c_in, 'c_ex': c_ex, 'c_fa': c_fa, 'c_du': c_du})
    # ---- protocol / PRISMA ----
    proto = res.get('protocol') if isinstance(res.get('protocol'), dict) else {}
    need(bool(proto), 'protocol: missing or not an object')
    need(proto.get('prospective') is True, 'protocol: prospective flag must be true')
    for sec in ['picot_frame', 'search_strategy', 'screening_criteria', 'extraction_form', 'quality_appraisal',
                'screening_log', 'prisma_counts', 'deviations']:
        need(sec in proto, f"protocol: required section {sec} is missing")
    need(set(proto.get('required_sections') or []) == {'picot_frame', 'search_strategy', 'screening_criteria', 'extraction_form',
                                                       'quality_appraisal', 'screening_log', 'prisma_counts', 'deviations'},
         'protocol: required_sections does not list the eight protocol sections')
    picot = proto.get('picot_frame') if isinstance(proto.get('picot_frame'), dict) else {}
    need(bool(picot.get('question')) and bool(picot.get('outcomes')) and 'time_window' in picot,
         'protocol: picot_frame is incomplete')
    ss = proto.get('search_strategy') if isinstance(proto.get('search_strategy'), dict) else {}
    need(ss.get('offline') is True and ss.get('network_calls') == 0, 'protocol: search_strategy must be offline with zero network calls')
    need(isinstance(ss.get('queries'), list) and len(ss.get('queries')) == len((res.get('search_plan') or {}).get('queries', [])),
         'protocol: search_strategy queries do not match search_plan')
    sc = proto.get('screening_criteria') if isinstance(proto.get('screening_criteria'), dict) else {}
    for key in ('include', 'exclude', 'suggested_prospective', 'decision_rule'):
        need(key in sc, f"protocol: screening_criteria.{key} missing")
    need(isinstance(proto.get('extraction_form'), list) and len(proto.get('extraction_form')) >= 4, 'protocol: extraction_form is incomplete')
    qa = proto.get('quality_appraisal') if isinstance(proto.get('quality_appraisal'), dict) else {}
    qa_ids = sorted([x.get('source_id') for x in qa.get('per_source', []) if isinstance(x, dict)])
    need(qa_ids == sorted([m.get('source_id') for m in sm if isinstance(m, dict) and m.get('decision') == 'included']),
         'protocol: quality_appraisal must cover every included source exactly once')
    slog = proto.get('screening_log') if isinstance(proto.get('screening_log'), list) else []
    need(len(slog) == len(sm), 'protocol: screening_log must contain one entry per identified record')
    sm_by_id = {m.get('source_id'): m for m in sm if isinstance(m, dict)}
    for row in slog:
        if not isinstance(row, dict):
            need(False, 'protocol: non-object screening_log entry')
            continue
        m = sm_by_id.get(row.get('source_id'))
        if not m:
            need(False, f"protocol: screening_log references unknown record {row.get('source_id')}")
            continue
        need(row.get('decision') == m.get('decision'), f"protocol: screening_log decision mismatch for {row.get('source_id')}")
        need(sorted(row.get('rule_ids') or []) == sorted([r.get('rule_id') for r in m.get('reasons', [])]),
             f"protocol: screening_log rule_ids mismatch for {row.get('source_id')}")
    prisma = proto.get('prisma_counts') if isinstance(proto.get('prisma_counts'), dict) else {}
    exp_prisma = {'records_identified': acc.get('total_records'), 'records_included': acc.get('included'),
                  'records_excluded': acc.get('excluded_by_criteria'), 'reports_unavailable': acc.get('failed_sources'),
                  'duplicates_removed': acc.get('duplicates_removed'), 'evidence_rows_extracted': len(ev),
                  'records_screened': c_in + c_ex}
    for k, v in exp_prisma.items():
        need(prisma.get(k) == v, f"prisma: {k} is {prisma.get(k)!r} but accounting/evidence implies {v}")
    # ---- gaps ----
    gap_ids = []
    gap_sq = set()
    for g in gaps:
        if not isinstance(g, dict):
            need(False, 'gap: non-object entry')
            continue
        gid = g.get('gap_id')
        gap_ids.append(gid)
        need(isinstance(gid, str) and re.match(ID_PATTERNS['gap'], gid), f"gap: bad gap_id {gid!r}")
        need(g.get('type') in SCHEMA_ENUMS['gap_type'], f"gap {gid}: invalid type {g.get('type')!r}")
        need(bool(g.get('basis')) and isinstance(g.get('counts'), dict) and bool(g.get('counts')), f"gap {gid}: basis and counts are required")
        need(g.get('data_based') is True, f"gap {gid}: data_based must be true")
        if g.get('sub_question_id') is not None:
            need(g.get('sub_question_id') in ctx['sq_ids'], f"gap {gid}: unknown sub_question_id")
            gap_sq.add(g.get('sub_question_id'))
        if g.get('source_id') is not None:
            need(g.get('source_id') in ctx['src_by_id'], f"gap {gid}: unknown source_id")
        cnt = g.get('counts') if isinstance(g.get('counts'), dict) else {}
        if g.get('type') == 'source_unavailable_gap':
            need(cnt.get('failed_sources') == c_fa and cnt.get('total_records') == len(nc['sources']),
                 f"gap {gid}: source_unavailable_gap counts mismatch")
        elif g.get('type') == 'retrieval_gap':
            need(cnt.get('total_evidence_rows') == len(ev) and cnt.get('evidence_rows') == 0,
                 f"gap {gid}: retrieval_gap counts mismatch")
        elif g.get('type') == 'no_quantitative_gap':
            rows = [e for e in ev if g.get('sub_question_id') in (e.get('sub_question_ids') or [])]
            need(cnt.get('total_evidence_rows') == len(ev) and cnt.get('quantitative_rows') == 0 and
                 cnt.get('evidence_rows') == len(rows) and cnt.get('sources') == len({e.get('source_id') for e in rows}) and len(rows) > 0 and
                 sorted(g.get('evidence_ids') or []) == sorted(e.get('evidence_id') for e in rows),
                 f"gap {gid}: no_quantitative_gap counts mismatch")
    need(len(gap_ids) == len(set(gap_ids)), 'gap: duplicate gap_id values')
    for sid in ctx['sq_ids']:
        rows = [e for e in ev if sid in (e.get('sub_question_ids') or [])]
        if not rows and sid not in gap_sq:
            need(False, f"gap: sub-question {sid} has no evidence rows and no gap recorded")
    failed_ids = [m.get('source_id') for m in sm if isinstance(m, dict) and m.get('decision') == 'failed']
    for fid in failed_ids:
        need(any(g.get('source_id') == fid and g.get('type') == 'source_unavailable_gap' for g in gaps if isinstance(g, dict)),
             f"gap: unavailable source {fid} has no source_unavailable_gap")
    ctx['gap_ids'] = gap_ids
    ctx['failed_ids'] = failed_ids
    # ---- uncertainty ----
    unc = res.get('uncertainty') if isinstance(res.get('uncertainty'), dict) else {}
    need(bool(unc.get('limitations')) and bool(unc.get('assumptions')), 'uncertainty: limitations and assumptions are required')
    if not nc.get('time_range'):
        need(any('no time range' in str(a) for a in unc.get('assumptions', [])), 'uncertainty: missing assumption note for absent time range')
    failed_entries = matrix.get('failed') if isinstance(matrix.get('failed'), list) else []
    need(sorted([f.get('source_id') for f in unc.get('failed_sources', []) if isinstance(f, dict)]) == sorted(failed_ids),
         'uncertainty: failed_sources do not match evidence_matrix.failed')
    need(sorted([(f.get('source_id'), f.get('reason')) for f in unc.get('failed_sources', []) if isinstance(f, dict)]) ==
         sorted([(f.get('source_id'), f.get('reason')) for f in failed_entries if isinstance(f, dict)]),
         'uncertainty: failed source reasons do not match evidence_matrix.failed')
    cd = unc.get('cannot_determine') if isinstance(unc.get('cannot_determine'), list) else []
    for c in conflicts:
        need(any(x.get('type') == 'unresolved_conflict' and x.get('conflict_id') == c.get('conflict_id') for x in cd if isinstance(x, dict)),
             f"uncertainty: conflict {c.get('conflict_id')} missing from cannot_determine")
    expected_ext = sum(1 for e in nc.get('tool_log', []) if isinstance(e, dict) and str(e.get('status', '')).lower() in FAILED_STATUSES)
    need(len(unc.get('external_tool_failures') or []) >= expected_ext, 'uncertainty: supplied external tool failures were not logged')
    need(sorted([d.get('source_id') for d in unc.get('duplicate_records', []) if isinstance(d, dict)]) ==
         sorted([m.get('source_id') for m in sm if isinstance(m, dict) and m.get('decision') == 'duplicate']),
         'uncertainty: duplicate_records do not match the source matrix')
    return ctx


def _verify_extended_b(ctx):
    res, nc, need = ctx['res'], ctx['nc'], ctx['need']
    ev, claims, conflicts, gaps = ctx['ev'], ctx['claims'], ctx['conflicts'], ctx['gaps']
    sm, c_in = ctx['sm'], ctx['c_in']
    # ---- review ----
    review = res.get('review') if isinstance(res.get('review'), dict) else {}
    for key in ['themes', 'outcome_themes', 'method_comparison', 'consensus_and_disagreement', 'research_agenda', 'sections', 'narrative', 'citation_policy']:
        need(key in review, f"review: required key {key} is missing")
    theme_claims = sorted([t.get('synthesis_claim_id') for t in review.get('themes', []) if isinstance(t, dict)])
    need(theme_claims == sorted([c.get('claim_id') for c in claims if isinstance(c, dict)]), 'review: themes must cover every claim exactly once')
    claims_by_id = {c.get('claim_id'): c for c in claims if isinstance(c, dict)}
    for t in review.get('themes', []):
        if not isinstance(t, dict):
            continue
        cl = claims_by_id.get(t.get('synthesis_claim_id'))
        if not cl:
            continue
        need(t.get('status') == cl.get('status') and t.get('strength_grade') == cl.get('evidence_strength'),
             f"review: theme {t.get('theme_id')} status/grade does not match its claim")
        need(t.get('evidence_ids') == cl.get('evidence_ids') and t.get('conflict_ids') == cl.get('conflict_ids'),
             f"review: theme {t.get('theme_id')} evidence/conflict ids do not match its claim")
        need(t.get('summary') == _shorten(cl.get('statement', ''), 260),
             f"review: theme {t.get('theme_id')} summary does not match its claim statement")
    mc = review.get('method_comparison') if isinstance(review.get('method_comparison'), list) else []
    need(sorted([m.get('source_id') for m in mc if isinstance(m, dict)]) == sorted([m.get('source_id') for m in sm if isinstance(m, dict) and m.get('decision') == 'included']),
         'review: method_comparison must compare every included source')
    cad = review.get('consensus_and_disagreement') if isinstance(review.get('consensus_and_disagreement'), dict) else {}
    need(len(cad.get('disagreement') or []) == len(conflicts), 'review: disagreement items must match conflicts')
    ag = review.get('research_agenda') if isinstance(review.get('research_agenda'), list) else []
    need(sorted([a.get('gap_id') for a in ag if isinstance(a, dict)]) == sorted(ctx['gap_ids']), 'review: research_agenda must cover every gap')
    required = (nc.get('output_contract') or {}).get('required_sections') or []
    if isinstance(required, str):
        required = [required]
    sec_names = {s.get('section') for s in review.get('sections', []) if isinstance(s, dict)}
    for name in required:
        need(str(name) in sec_names, f"review: output_contract required section {name} is not covered in review.sections")
    need(bool(review.get('narrative')) and bool(review.get('citation_policy')), 'review: narrative and citation_policy must be non-empty')
    # ---- bounded proposal ----
    prop = res.get('bounded_proposal') if isinstance(res.get('bounded_proposal'), dict) else {}
    need(bool(prop) and 'recommended_id' in prop, 'bounded_proposal: missing or malformed')
    cons = prop.get('constraints') if isinstance(prop.get('constraints'), list) else []
    cids = [c.get('constraint_id') for c in cons if isinstance(c, dict)]
    need(len(cids) == len(set(cids)), 'bounded_proposal: duplicate constraint ids')
    cands = prop.get('candidates') if isinstance(prop.get('candidates'), list) else []
    feas_counts = {k: 0 for k in SCHEMA_ENUMS['feasibility']}
    total_checks = passed = failedc = unknownc = 0
    for c in cands:
        if not isinstance(c, dict):
            need(False, 'bounded_proposal: non-object candidate')
            continue
        checks = c.get('checks') if isinstance(c.get('checks'), list) else []
        need(sorted([ch.get('constraint_id') for ch in checks if isinstance(ch, dict)]) == sorted(cids),
             f"bounded_proposal: candidate {c.get('candidate_id')} was not checked against every constraint exactly once")
        statuses = [ch.get('status') for ch in checks]
        need(all(s in ('pass', 'fail', 'unknown') for s in statuses), f"bounded_proposal: invalid check status for {c.get('candidate_id')}")
        nf, nk = statuses.count('fail'), statuses.count('unknown')
        if not cons:
            exp_f = 'unverified_no_constraints'
        elif nf:
            exp_f = 'violates_constraints'
        elif nk:
            exp_f = 'needs_verification'
        else:
            exp_f = 'within_constraints'
        need(c.get('feasibility') == exp_f, f"bounded_proposal: candidate {c.get('candidate_id')} feasibility {c.get('feasibility')!r} expected {exp_f!r}")
        feas_counts[exp_f] += 1
        total_checks += len(checks)
        passed += statuses.count('pass')
        failedc += nf
        unknownc += nk
        need(sorted(c.get('failed_constraint_ids') or []) == sorted([ch.get('constraint_id') for ch in checks if ch.get('status') == 'fail']),
             f"bounded_proposal: failed_constraint_ids mismatch for {c.get('candidate_id')}")
        need(sorted(c.get('unknown_constraint_ids') or []) == sorted([ch.get('constraint_id') for ch in checks if ch.get('status') == 'unknown']),
             f"bounded_proposal: unknown_constraint_ids mismatch for {c.get('candidate_id')}")
        if c.get('recommended'):
            need(exp_f == 'within_constraints', f"bounded_proposal: candidate {c.get('candidate_id')} is recommended but does not satisfy all constraints")
    feasible_ids = [c.get('candidate_id') for c in cands if isinstance(c, dict) and c.get('feasibility') == 'within_constraints']
    rid = prop.get('recommended_id')
    if rid is not None:
        need(rid in feasible_ids, 'bounded_proposal: recommended_id is not among candidates that satisfy all constraints')
        recs = [c.get('candidate_id') for c in cands if isinstance(c, dict) and c.get('recommended')]
        need(recs == [rid], 'bounded_proposal: exactly one recommended candidate must match recommended_id')
    else:
        need(not any(c.get('recommended') for c in cands if isinstance(c, dict)), 'bounded_proposal: a candidate is marked recommended without recommended_id')
        need(not feasible_ids, 'bounded_proposal: a feasible candidate exists but recommended_id is null')
    need(sorted(prop.get('feasible_candidate_ids') or []) == sorted(feasible_ids), 'bounded_proposal: feasible_candidate_ids mismatch')
    exp_sum = {'constraints_total': len(cons),
               'constraints_evaluable': sum(1 for c in cons if isinstance(c, dict) and c.get('evaluable')),
               'constraints_unevaluable': sum(1 for c in cons if isinstance(c, dict) and not c.get('evaluable')),
               'candidates_total': len(cands), 'constraint_checks': total_checks, 'checks_passed': passed,
               'checks_failed': failedc, 'checks_unknown': unknownc, **feas_counts}
    psum = prop.get('summary') if isinstance(prop.get('summary'), dict) else {}
    for k, v in exp_sum.items():
        need(psum.get(k) == v, f"bounded_proposal: summary.{k} is {psum.get(k)!r}, expected {v}")
    need(bool(prop.get('bounded_statement')), 'bounded_proposal: bounded_statement must be non-empty')
    # ---- trend ----
    trend = res.get('trend') if isinstance(res.get('trend'), dict) else {}
    need(bool(trend) and isinstance(trend.get('series'), list), 'trend: missing or malformed')
    if nc.get('time_range'):
        a, b = nc['time_range']
        need(trend.get('time_window') == [a, b], 'trend: time_window does not match the case time range')
        need(trend.get('years') == list(range(int(a), int(b) + 1)), 'trend: years do not cover the case time window')
    ser = trend.get('series') if isinstance(trend.get('series'), list) else []
    inc_with_year = [m for m in sm if isinstance(m, dict) and m.get('decision') == 'included'
                     and ctx['src_by_id'].get(m.get('source_id'), {}).get('year') is not None]
    need(sum(x.get('included_sources', 0) for x in ser if isinstance(x, dict)) == len(inc_with_year),
         'trend: yearly included sources do not sum to the number of included sources with a reported year')
    inc_by_year = {}
    for m in inc_with_year:
        yr = ctx['src_by_id'].get(m.get('source_id'), {}).get('year')
        inc_by_year[yr] = inc_by_year.get(yr, 0) + 1
    for x in ser:
        if isinstance(x, dict):
            need(x.get('included_sources') == inc_by_year.get(x.get('year'), 0),
                 f"trend: year {x.get('year')} source count mismatch")
    exp_missing = [x.get('year') for x in ser if isinstance(x, dict) and x.get('included_sources') == 0]
    need(trend.get('missing_years') == exp_missing, 'trend: missing_years mismatch')
    for g in gaps:
        if not isinstance(g, dict):
            continue
        cnt = g.get('counts') if isinstance(g.get('counts'), dict) else {}
        if g.get('type') == 'temporal_coverage_gap':
            need(cnt.get('missing_years') == len(exp_missing), f"gap {g.get('gap_id')}: temporal_coverage_gap counts mismatch")
        if g.get('type') == 'candidate_data_gap':
            unk_total = sum(1 for c in cands if isinstance(c, dict) for ch in (c.get('checks') or [])
                            if isinstance(ch, dict) and ch.get('status') == 'unknown')
            need(cnt.get('unknown_checks') == unk_total, f"gap {g.get('gap_id')}: candidate_data_gap counts mismatch")
    # ---- tool ledger ----
    ledger = res.get('tool_ledger') if isinstance(res.get('tool_ledger'), dict) else {}
    steps = ledger.get('steps') if isinstance(ledger.get('steps'), list) else []
    need(len(steps) >= 8, 'tool_ledger: too few recorded steps')
    failed_steps = [s for s in steps if isinstance(s, dict) and s.get('status') == 'failed']
    fetch_failed = [s for s in failed_steps if s.get('tool') == 'source.fetch']
    need(len(fetch_failed) == ctx['c_fa'], 'tool_ledger: failed source.fetch steps must match unavailable sources')
    for s in fetch_failed:
        need('no fabrication' in str(s.get('handling', '')), 'tool_ledger: failed fetch step must state no fabrication handling')
    lsum = ledger.get('summary') if isinstance(ledger.get('summary'), dict) else {}
    need(lsum.get('steps') == len(steps) and lsum.get('failed') == len(failed_steps), 'tool_ledger: summary counts mismatch')
    ingested = ledger.get('ingested_log') if isinstance(ledger.get('ingested_log'), list) else []
    tool_entries = nc.get('tool_log', [])
    need(len(ingested) == len(tool_entries), 'tool_ledger: ingested_log must contain every supplied tool_log entry')
    for i, item in enumerate(ingested, start=1):
        if isinstance(item, dict):
            need(item.get('index') == i, f"tool_ledger: ingested_log index {item.get('index')!r} expected {i}")
            if i - 1 < len(tool_entries):
                need(item.get('entry') == tool_entries[i - 1], f"tool_ledger: ingested_log entry {i} differs from supplied tool_log")
    # ---- synthesis consistency ----
    synth = res.get('synthesis') if isinstance(res.get('synthesis'), dict) else {}
    need(bool(synth.get('summary')), 'synthesis: summary is required')
    eb = synth.get('epistemic_breakdown') if isinstance(synth.get('epistemic_breakdown'), dict) else {}
    for t in ('material_fact', 'inference', 'insufficient'):
        need(eb.get(t) == sum(1 for c in claims if isinstance(c, dict) and c.get('claim_type') == t),
             f"synthesis: epistemic_breakdown.{t} does not match claims")
    sc = synth.get('status_counts') if isinstance(synth.get('status_counts'), dict) else {}
    for st in SCHEMA_ENUMS['claim_status']:
        need(sc.get(st) == sum(1 for c in claims if isinstance(c, dict) and c.get('status') == st),
             f"synthesis: status_counts.{st} does not match claims")
    sd = synth.get('strength_distribution') if isinstance(synth.get('strength_distribution'), dict) else {}
    for g in SCHEMA_ENUMS['strength_grade']:
        need(sd.get(g) == sum(1 for c in claims if isinstance(c, dict) and c.get('evidence_strength') == g),
             f"synthesis: strength_distribution.{g} does not match claims")
    sm_by_dec = lambda d: [m for m in sm if isinstance(m, dict) and m.get('decision') == d]
    exp_status = expected_status(nc, {'evidence': ev, 'failed': sm_by_dec('failed'), 'excluded': sm_by_dec('excluded'),
                                      'duplicates': sm_by_dec('duplicate')}, conflicts, gaps, claims)
    need(res.get('status') == exp_status, f"status: result status {res.get('status')!r} inconsistent with expected {exp_status!r}")
    if res.get('status') == 'insufficient':
        need('无法作答' in str(synth.get('summary', '')), 'synthesis: insufficient summary must state unable to answer (无法作答)')
    return ctx


def verify_result(result, nc, case_id_override_done=False, check_stored=True):
    errors = []
    checks = [0]

    def need(cond, msg):
        checks[0] += 1
        if not cond:
            errors.append(msg)

    try:
        ctx = _prepare_verify(result, nc, need, errors)
        if not case_id_override_done and isinstance(result, dict):
            need(result.get('case_id') == nc['case_id'], f"case_id: result {result.get('case_id')!r} does not match case {nc['case_id']!r}")
        _verify_core(ctx)
        _verify_claims_conflicts(ctx)
        _verify_extended_a(ctx)
        _verify_extended_b(ctx)
    except Exception as exc:
        errors.append(f"verification error: {type(exc).__name__}: {exc}")
    ok = not errors
    stored = result.get('verification') if isinstance(result, dict) and isinstance(result.get('verification'), dict) else None
    if check_stored and stored is not None and stored.get('ok') is not None and bool(stored.get('ok')) != ok:
        errors.append('verification: stored ok flag does not match recomputed verification')
        ok = not errors
    return {'ok': ok, 'errors': errors[:120], 'error_count': len(errors), 'checks': checks[0],
            'passed_checks': max(0, checks[0] - len(errors)), 'version': VERSION}


def verify_file(result_path, case_path, allow_empty_question=False):
    result = load_json(result_path)
    case = load_json(case_path)
    nc = normalize_case(case, allow_empty_question=allow_empty_question, base_dir=str(Path(case_path).resolve().parent))
    override = any(isinstance(c, dict) and 'case_id overridden' in str(c.get('note', '')) for c in (result.get('changes') or []))
    return verify_result(result, nc, case_id_override_done=override)


def inspect_case(case, base_dir=None):
    '''Human-readable summary printed by the inspect CLI command.'''
    nc = normalize_case(case, base_dir=base_dir)
    feats = parse_features(nc)
    analysis = analyze_corpus(nc, feats)
    included, excluded, failed, duplicates = analysis['included_sources'], analysis['excluded'], analysis['failed'], analysis['duplicates']
    lines = []
    lines.append(f"case_id={nc['case_id']}")
    lines.append(f"question={nc['question']}")
    lines.append(f"time_range={format_time_range(nc.get('time_range'))}")
    lines.append(f"concepts={','.join(feats['concepts']) or 'none'}")
    lines.append(f"outcome_families={','.join(feats['outcomes']) or 'none'}")
    lines.append(f"deliverables={','.join(feats['slots']['deliverables'])}")
    lines.append(f"records_total={len(nc['sources'])}")
    lines.append(f"usable_sources={len(nc['sources']) - len(failed)}")
    lines.append(f"included_sources={len(included)}")
    lines.append(f"excluded_sources={len(excluded)}")
    lines.append(f"duplicate_sources={len(duplicates)}")
    lines.append(f"failed_sources={len(failed)}")
    lines.append(f"criteria=include:{len(nc['criteria']['include'])},exclude:{len(nc['criteria']['exclude'])}")
    for src in nc['sources']:
        label = src['id'] if src['orig_id'] == src['id'] else f"{src['id']}/{src['orig_id']}"
        if src['failed']:
            lines.append(f"  {label} FAILED reason={src['reason']}")
        elif src.get('duplicate_of'):
            lines.append(f"  {label} DUPLICATE of {src['duplicate_of']}")
        else:
            ex = next((e for e in excluded if e['source_id'] == src['id']), None)
            if ex:
                lines.append(f"  {label} EXCLUDED rules={','.join(r['rule_id'] for r in ex['reasons'])}")
            else:
                lines.append(f"  {label} INCLUDED year={src['year']} design={get_src_field(src, 'study_design')}")
    contract = nc.get('output_contract') or {}
    lines.append(f"contract_keys={','.join(contract.keys()) or 'none'}")
    lines.append(f"evidence_rows={len(analysis['evidence'])}")
    lines.append(f"accounting=total:{len(nc['sources'])},included:{len(included)},excluded:{len(excluded)},failed:{len(failed)},duplicates:{len(duplicates)}")
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# tool ledger, schema, status logic and contract application
# ---------------------------------------------------------------------------
SCHEMA_ENUMS = {
    'status': ['complete', 'partial', 'insufficient'],
    'claim_status': ['supported', 'conflicting', 'insufficient_evidence'],
    'evidence_direction': ['supports', 'contradicts'],
    'strength_grade': ['high', 'moderate', 'low', 'very_low', 'none'],
    'gap_type': ['retrieval_gap', 'no_quantitative_gap', 'source_unavailable_gap', 'candidate_data_gap', 'temporal_coverage_gap'],
    'conflict_handling': ['both_presented_unresolved'],
    'feasibility': ['within_constraints', 'violates_constraints', 'needs_verification', 'unverified_no_constraints'],
    'record_decision': ['included', 'excluded', 'failed', 'duplicate'],
    'claim_type': ['material_fact', 'inference', 'insufficient'],
}
ID_PATTERNS = {'sub_question': '^SQ\\d+$', 'query': '^Q\\d+$', 'evidence': '^EV-\\d{3}$', 'conflict': '^CF-\\d{3}$',
               'claim': '^CL-\\d{3}$', 'gap': '^GAP-\\d{3}$', 'theme': '^TH-\\d{3}$', 'agenda': '^AG-\\d{3}$',
               'constraint': '^C\\d+$|^[A-Za-z][A-Za-z0-9_-]*$', 'error_ref': '^E\\d+$'}


def build_schema():
    top = ['case_id', 'status', 'research_question', 'output_contract', 'schema', 'run_meta', 'task_profile',
           'decomposition', 'search_plan', 'tool_ledger', 'evidence_matrix', 'conflicts', 'synthesis', 'gaps',
           'uncertainty', 'protocol', 'review', 'trend', 'bounded_proposal', 'verification', 'changes']
    return {
        'schema_name': 'research-synthesis-result', 'version': VERSION,
        'required_top_level': top,
        'output_contract_policy': 'every key/value in the input output_contract is copied verbatim to the result top level; missing required_fields are explicit null placeholders listed in uncertainty.missing_contract_fields',
        'enumerations': copy.deepcopy(SCHEMA_ENUMS),
        'id_patterns': dict(ID_PATTERNS),
        'evidence_invariants': [
            'quote equals supplied_text[char_start:char_end]', 'every evidence row has a source_id and sub_question_ids',
            'every claim evidence id exists in evidence_matrix.evidence and has a matching citation',
            'conflicts include supporting and contradicting evidence ids and are never resolved to one side',
        ],
        'accounting_invariant': 'total_records == included + excluded_by_criteria + failed_sources + duplicates_removed',
        'offline': True,
    }


def expected_status(nc, analysis, conflicts, gaps, claims):
    if not analysis['evidence'] or all(c['status'] == 'insufficient_evidence' for c in claims):
        return 'insufficient'
    if conflicts or gaps or analysis['failed'] or analysis['excluded'] or analysis['duplicates']:
        return 'partial'
    if any(c['status'] != 'supported' for c in claims):
        return 'partial'
    return 'complete'


def _facets(result):
    dec = result.get('decomposition', {})
    plan = result.get('search_plan', {})
    em = result.get('evidence_matrix', {})
    claims = result.get('synthesis', {}).get('claims', [])
    ev = em.get('evidence', [])
    ev_ids = {e.get('evidence_id') for e in ev}
    conf = result.get('conflicts', [])
    gaps = result.get('gaps', [])
    return {
        'problem_decomposition': len(dec.get('sub_questions', [])) >= 3 and len(plan.get('queries', [])) >= 3,
        'retrieval_coverage': len(plan.get('queries', [])) >= 3 and len(em.get('source_matrix', [])) >= 1,
        'evidence_backlink': bool(ev) and all(e.get('span_verified') for e in ev) and all(
            all(eid in ev_ids for eid in c.get('evidence_ids', [])) and len(c.get('citations', [])) == len(c.get('evidence_ids', []))
            for c in claims),
        'conflict_evidence': all(c.get('handling') == 'both_presented_unresolved' and
                                 any(i in c.get('supporting_evidence_ids', []) for i in c.get('evidence_ids', [])) and
                                 any(i in c.get('contradicting_evidence_ids', []) for i in c.get('evidence_ids', []))
                                 for c in conf) if conf else any(e.get('span_verified') for e in ev),
        'synthesis_conclusion': len(claims) >= 3 and all(c.get('evidence_strength') in SCHEMA_ENUMS['strength_grade'] for c in claims) and bool(result.get('review', {}).get('themes')),
        'research_gap': len(gaps) >= 1 and all(g.get('basis') and g.get('counts') and g.get('data_based') for g in gaps),
    }


def build_ledger(nc, decomp, plan, analysis, conflicts, claims, gaps, protocol, proposal, trend, review):
    steps = []

    def add(step, tool, status, summary, counts=None, handling='', target=None):
        item = {'step_id': f'ST-{len(steps) + 1:03d}', 'step': step, 'tool': tool, 'status': status,
                'summary': summary, 'counts': counts or {}, 'handling': handling}
        if target:
            item['target'] = target
        steps.append(item)

    add('load_case', 'case.load', 'ok', f"loaded case {nc['case_id']} with {len(nc['sources'])} raw record(s)",
        {'records': len(nc['sources'])}, 'input read from local JSON; no network')
    add('normalize_records', 'case.normalize', 'ok', 'normalized record ids, metadata, text and segments',
        {'sources': len(nc['sources']), 'segments': sum(len(s['segments']) for s in nc['sources'])})
    add('detect_duplicates', 'corpus.dedup', 'ok', f"detected and merged {len(analysis['duplicates'])} duplicate record(s)",
        {'duplicates_removed': len(analysis['duplicates'])}, 'duplicate records are counted once and never double-counted as evidence')
    for src in nc['sources']:
        if src['failed']:
            add('fetch_source_' + src['id'], 'source.fetch', 'failed',
                f"{src['id']} unavailable: {src['reason']}",
                {'source_id': src['id'], 'orig_id': src['orig_id'], 'reason': src['reason']},
                'logged as unavailable; no fabrication; excluded from evidence and reported in uncertainty.failed_sources',
                target=src['id'])
    accessible = sum(1 for s in nc['sources'] if not s['failed'])
    add('fetch_accessible_sources', 'source.fetch', 'ok', f"{accessible} record(s) had readable text or segments",
        {'accessible': accessible, 'failed': len(analysis['failed'])})
    add('screen_records', 'corpus.screen', 'ok', f"screened records against {len(nc['criteria']['include'])} include and {len(nc['criteria']['exclude'])} exclude rule(s)",
        {'included': len(analysis['included_sources']), 'excluded': len(analysis['excluded']),
         'failed': len(analysis['failed']), 'duplicates': len(analysis['duplicates'])},
        'excluded records keep rule ids and observed values in evidence_matrix.excluded')
    add('extract_evidence', 'evidence.extract', 'ok', f"extracted {len(analysis['evidence'])} sentence-level evidence row(s) with exact spans",
        {'evidence_rows': len(analysis['evidence']), 'span_verified': sum(1 for e in analysis['evidence'] if e['span_verified'])})
    add('build_protocol', 'protocol.spec', 'ok', 'constructed prospective PICO frame, search strategy, screening criteria, extraction form and PRISMA counts',
        {'protocol_sections': len(protocol.get('required_sections', [])), 'prisma_records': protocol['prisma_counts']['records_identified']})
    add('appraise_quality', 'protocol.appraise', 'ok', f"appraised {protocol['quality_appraisal']['summary']['sources_appraised']} included source(s)",
        protocol['quality_appraisal']['summary'])
    add('detect_conflicts', 'conflict.detect', 'ok', f"detected {len(conflicts)} metric-family conflict(s); all kept unresolved with both sides",
        {'conflicts': len(conflicts), 'families': [c['metric_family'] for c in conflicts]},
        'conflicting evidence is presented side by side and never resolved to one side')
    add('synthesize_claims', 'synthesis.claims', 'ok', f"built {len(claims)} claim(s) with quote-bound citations and strength grades",
        {'claims': len(claims), 'claim_types': sorted({c['claim_type'] for c in claims})})
    add('build_review', 'review.build', 'ok', f"built {len(review['themes'])} theme(s), {len(review['method_comparison'])} method comparison row(s) and {len(review['research_agenda'])} agenda item(s)",
        {'themes': len(review['themes']), 'method_rows': len(review['method_comparison']), 'agenda_items': len(review['research_agenda'])})
    add('analyze_trend', 'analysis.trend', 'ok', f"computed yearly series over {len(trend.get('years', []))} year(s); missing years {len(trend.get('missing_years', []))}",
        {'years': len(trend.get('years', [])), 'missing_years': len(trend.get('missing_years', []))})
    add('evaluate_constraints', 'proposal.constraints', 'ok', f"normalized {len(proposal['constraints'])} constraint(s)",
        {'constraints': len(proposal['constraints']), 'evaluable': proposal['summary']['constraints_evaluable']},
        'unevaluable constraints are flagged, not treated as satisfied')
    add('evaluate_candidates', 'proposal.evaluate', 'ok', f"evaluated {len(proposal['candidates'])} candidate(s) against constraints",
        {'candidates': len(proposal['candidates']), 'recommended': proposal.get('recommended_id'),
         'checks': proposal['summary']['constraint_checks']},
        'recommendation only among candidates passing all evaluable hard constraints')
    add('derive_gaps', 'gap.derive', 'ok', f"derived {len(gaps)} data-driven gap(s)",
        {'gaps': len(gaps), 'types': sorted({g['type'] for g in gaps})})
    add('build_uncertainty', 'uncertainty.build', 'ok', 'assembled cannot_determine items, limitations, assumptions and failed sources',
        {'cannot_determine': len(protocol.get('deviations', []))})
    entries = nc.get('tool_log', [])
    failed_log = [e for e in entries if isinstance(e, dict) and (str(e.get('status', '')).lower() in FAILED_STATUSES)]
    add('reconcile_tool_log', 'tool_log.reconcile', 'ok', f"logged {len(entries)} supplied tool-log entr(ies)",
        {'supplied_entries': len(entries), 'failed_entries': len(failed_log)},
        'external failures are recorded and never replaced with fabricated results')
    ingested_log = [{'index': i, 'entry': copy.deepcopy(e)} for i, e in enumerate(entries, start=1)]
    return {
        'ledger_version': VERSION,
        'steps': steps,
        'ingested_log': ingested_log,
        'summary': {'steps': len(steps), 'ok': sum(1 for s in steps if s['status'] == 'ok'),
                    'failed': sum(1 for s in steps if s['status'] == 'failed'),
                    'failed_tools': sorted({s['tool'] for s in steps if s['status'] == 'failed'}),
                    'offline': True, 'network_calls': 0},
    }


def apply_contract(nc, result):
    contract = nc.get('output_contract') or {}
    result['output_contract'] = copy.deepcopy(contract)
    for key, value in contract.items():
        result[key] = copy.deepcopy(value)
    for name in contract_missing_fields(nc):
        if name not in result:
            result[name] = None
        elif name not in contract:
            result[name] = None
    return result


# ---------------------------------------------------------------------------
# output size budget: deterministic guard for oversized results (quotes are never trimmed)
# ---------------------------------------------------------------------------
OUTPUT_BUDGET_DEFAULT = 700000
TRUNC_MARK = ' [truncated]'


def dumps_size(obj):
    return len((json.dumps(obj, ensure_ascii=False, indent=2) + chr(10)).encode('utf8'))


def _trunc(text, limit):
    if not isinstance(text, str) or len(text) <= limit:
        return text
    return text[:limit].rstrip() + TRUNC_MARK


def _shorten_fields(result):
    changed = [0]

    def cut(obj, key, limit):
        if isinstance(obj, dict) and isinstance(obj.get(key), str):
            t = _trunc(obj[key], limit)
            if t != obj[key]:
                obj[key] = t
                changed[0] += 1

    review = result.get('review') if isinstance(result.get('review'), dict) else {}
    cut(review, 'narrative', 4000)
    cut(review, 'executive_summary', 1200)
    synth_obj = result.get('synthesis') if isinstance(result.get('synthesis'), dict) else {}
    da = synth_obj.get('direct_answer') if isinstance(synth_obj.get('direct_answer'), dict) else {}
    cut(da, 'short_answer', 1200)
    cut(da, 'bounded_statement', 300)
    cut(da, 'usage_note', 200)
    for kf in da.get('key_findings', []) or []:
        cut(kf, 'finding', 220)
    for cs in da.get('conflict_summary', []) or []:
        cut(cs, 'summary', 220)
    for gs in da.get('gap_summary', []) or []:
        cut(gs, 'statement', 200)
        cut(gs, 'suggested_next_step', 140)
    for t in review.get('themes', []) or []:
        cut(t, 'label', 80)
    for t in review.get('outcome_themes', []) or []:
        cut(t, 'summary', 400)
    for m in review.get('method_comparison', []) or []:
        cut(m, 'title', 200)
        cut(m, 'population', 120)
        cut(m, 'key_effect', 200)
    for a in review.get('research_agenda', []) or []:
        cut(a, 'question_or_action', 180)
        cut(a, 'rationale', 180)
    claims = (result.get('synthesis') or {}).get('claims') or []
    for cl in claims:
        cut(cl, 'statement', 900)
        cut(cl, 'strength_basis', 500)
        cut(cl, 'citation_policy', 120)
        sc = cl.get('scope')
        if isinstance(sc, dict):
            for k in ('populations', 'study_designs'):
                if isinstance(sc.get(k), list):
                    sc[k] = [_trunc(str(x), 60) for x in sc[k][:12]]
    by_cid = {c.get('claim_id'): c for c in claims if isinstance(c, dict)}
    for t in review.get('themes', []) or []:
        if isinstance(t, dict) and t.get('synthesis_claim_id') in by_cid:
            t['summary'] = _shorten(by_cid[t['synthesis_claim_id']].get('statement', ''), 260)
    for g in result.get('gaps', []) or []:
        cut(g, 'statement', 400)
        cut(g, 'basis', 400)
        cut(g, 'suggested_next_step', 180)
    for c in result.get('conflicts', []) or []:
        cut(c, 'summary', 400)
        sc = c.get('scope_factors')
        if isinstance(sc, dict):
            for k, v in list(sc.items()):
                if isinstance(v, list):
                    sc[k] = [_trunc(str(x), 60) for x in v[:10]]
                elif isinstance(v, str):
                    sc[k] = _trunc(v, 80)
    for e in ((result.get('evidence_matrix') or {}).get('evidence') or []):
        cut(e, 'title', 200)
        cut(e, 'population', 120)
        cut(e, 'effect_phrase', 80)
        cut(e, 'mechanism_phrase', 80)
    for m in ((result.get('evidence_matrix') or {}).get('source_matrix') or []):
        cut(m, 'title', 200)
        cut(m, 'population', 120)
        if isinstance(m.get('criteria_checks'), list):
            for ch in m['criteria_checks']:
                if isinstance(ch, dict):
                    for k in ('observed', 'expected'):
                        if ch.get(k) is not None:
                            ch[k] = _trunc(str(ch[k]), 60)
                            changed[0] += 1
    proto = result.get('protocol') if isinstance(result.get('protocol'), dict) else {}
    cut(proto.get('picot_frame'), 'question', 300)
    for row in proto.get('screening_log', []) or []:
        if isinstance(row, dict) and isinstance(row.get('reasons'), list):
            row['reasons'] = [_trunc(str(r), 120) for r in row['reasons']]
    qa = proto.get('quality_appraisal') if isinstance(proto.get('quality_appraisal'), dict) else {}
    for row in qa.get('per_source', []) or []:
        cut(row, 'appraisal_note', 120)
    if isinstance(proto.get('deviations'), list):
        proto['deviations'] = [_trunc(str(d), 200) for d in proto['deviations']]
    for q in ((result.get('search_plan') or {}).get('queries') or []):
        cut(q, 'query', 400)
    for sq in ((result.get('decomposition') or {}).get('sub_questions') or []):
        cut(sq, 'question', 400)
    unc = result.get('uncertainty') if isinstance(result.get('uncertainty'), dict) else {}
    for x in unc.get('cannot_determine', []) or []:
        if isinstance(x, dict):
            cut(x, 'reason', 200)
            cut(x, 'detail', 200)
            cut(x, 'needed_to_resolve', 160)
    for key in ('limitations', 'assumptions'):
        if isinstance(unc.get(key), list):
            unc[key] = [_trunc(str(x), 220) for x in unc[key]]
    prop = result.get('bounded_proposal') if isinstance(result.get('bounded_proposal'), dict) else {}
    cut(prop, 'bounded_statement', 600)
    for c in prop.get('candidates', []) or []:
        cut(c, 'description', 160)
        for ch in c.get('checks', []) or []:
            cut(ch, 'reason', 140)
    if isinstance(prop.get('derived_implications'), list):
        prop['derived_implications'] = [_trunc(str(x), 200) for x in prop['derived_implications']]
    tl = result.get('tool_ledger') if isinstance(result.get('tool_ledger'), dict) else {}
    for st in tl.get('steps', []) or []:
        cut(st, 'summary', 140)
        cut(st, 'handling', 140)
    tr = result.get('trend') if isinstance(result.get('trend'), dict) else {}
    cut(tr, 'method_note', 180)
    schema = result.get('schema') if isinstance(result.get('schema'), dict) else {}
    cut(schema, 'output_contract_policy', 200)
    return changed[0]

_OPTIONAL_EV_KEYS = ('mechanism_phrase', 'effect_phrase', 'population', 'title', 'significant',
                     'has_quantitative', 'mechanism', 'limitation', 'future_research', 'safety',
                     'boundary', 'gap_statement')


def _drop_evidence_extras(result):
    removed = 0
    for e in ((result.get('evidence_matrix') or {}).get('evidence') or []):
        if isinstance(e, dict):
            for k in _OPTIONAL_EV_KEYS:
                if k in e:
                    e.pop(k, None)
                    removed += 1
    return removed


def _compact_citations(result):
    removed = 0
    for cl in ((result.get('synthesis') or {}).get('claims') or []):
        if not isinstance(cl, dict):
            continue
        for cit in (cl.get('citations') or []):
            if isinstance(cit, dict):
                for k in ('segment_id', 'direction', 'metric_family', 'year'):
                    if k in cit:
                        cit.pop(k, None)
                        removed += 1
    return removed


def _slim_aux_sections(result):
    n = 0
    review = result.get('review') if isinstance(result.get('review'), dict) else None
    if review is not None:
        bn = review.get('boundary_notes')
        if isinstance(bn, list) and len(bn) > 6:
            n += len(bn) - 6
            review['boundary_notes'] = bn[:6]
        for ot in review.get('outcome_themes', []) or []:
            if isinstance(ot, dict) and 'years' in ot:
                ot.pop('years', None)
                n += 1
        for m in review.get('method_comparison', []) or []:
            if isinstance(m, dict):
                for k in ('metric_families', 'study_count_max', 'orig_id'):
                    if k in m:
                        m.pop(k, None)
                        n += 1
    prop = result.get('bounded_proposal') if isinstance(result.get('bounded_proposal'), dict) else None
    if prop is not None:
        rec = prop.get('recommended')
        if isinstance(rec, dict):
            prop['recommended'] = {'candidate_id': rec.get('candidate_id'), 'feasibility': rec.get('feasibility'),
                                   'evidence_summary': rec.get('evidence_summary')}
            n += 1
        for c in prop.get('candidates', []) or []:
            if isinstance(c, dict) and isinstance(c.get('checks'), list):
                for ch in c['checks']:
                    if isinstance(ch, dict) and 'reason' in ch:
                        ch['reason'] = _trunc(str(ch['reason']), 80)
    unc = result.get('uncertainty') if isinstance(result.get('uncertainty'), dict) else None
    if unc is not None and isinstance(unc.get('cannot_determine'), list) and len(unc['cannot_determine']) > 16:
        cd = unc['cannot_determine']
        keep = [x for x in cd if isinstance(x, dict) and x.get('type') == 'unresolved_conflict']
        rest = [x for x in cd if not (isinstance(x, dict) and x.get('type') == 'unresolved_conflict')]
        unc['cannot_determine'] = keep + rest[:max(0, 16 - len(keep))]
        n += len(cd) - len(unc['cannot_determine'])
    proto = result.get('protocol') if isinstance(result.get('protocol'), dict) else None
    if proto is not None:
        ss = proto.get('search_strategy') if isinstance(proto.get('search_strategy'), dict) else None
        if ss is not None and isinstance(ss.get('queries'), list):
            for q in ss['queries']:
                if isinstance(q, dict) and isinstance(q.get('query'), str) and len(q['query']) > 90:
                    q['query'] = _trunc(q['query'], 90)
                    n += 1
        qa = proto.get('quality_appraisal') if isinstance(proto.get('quality_appraisal'), dict) else None
        if qa is not None:
            for ps in qa.get('per_source', []) or []:
                if isinstance(ps, dict):
                    for k in ('orig_id', 'max_study_count', 'quantitative_rows'):
                        if k in ps:
                            ps.pop(k, None)
                            n += 1
    dec = result.get('decomposition') if isinstance(result.get('decomposition'), dict) else None
    if dec is not None and isinstance(dec.get('operational_questions'), list):
        oq = dec['operational_questions']
        if len(oq) > 8:
            n += len(oq) - 8
            oq = dec['operational_questions'] = oq[:8]
        for i, x in enumerate(oq):
            if isinstance(x, str):
                oq[i] = _trunc(x, 140)
            elif isinstance(x, dict):
                for k in ('question', 'text', 'label'):
                    if isinstance(x.get(k), str):
                        x[k] = _trunc(x[k], 140)
    return n


def _slim_trend(result):
    n = 0
    tr = result.get('trend') if isinstance(result.get('trend'), dict) else None
    if tr is not None and isinstance(tr.get('series'), list):
        for x in tr['series']:
            if isinstance(x, dict) and isinstance(x.get('quantitative_rows'), list):
                rows = x['quantitative_rows']
                if rows and isinstance(rows[0], dict):
                    x['quantitative_rows'] = [r.get('evidence_id') for r in rows if isinstance(r, dict)]
                    n += len(rows)
    return n


def _slim_review_deep(result):
    n = 0
    review = result.get('review') if isinstance(result.get('review'), dict) else None
    if review is None:
        return 0
    cad = review.get('consensus_and_disagreement') if isinstance(review.get('consensus_and_disagreement'), dict) else None
    if cad is not None:
        for d in cad.get('disagreement', []) or []:
            if isinstance(d, dict):
                for k in ('supporting_sources', 'contradicting_sources', 'scope_factors', 'handling_note',
                          'supporting_side', 'contradicting_side'):
                    if k in d:
                        d.pop(k, None)
                        n += 1
                if isinstance(d.get('summary'), str):
                    d['summary'] = _trunc(d['summary'], 160)
        for c in cad.get('consensus', []) or []:
            if isinstance(c, dict):
                for k in list(c.keys()):
                    if isinstance(c.get(k), list) and len(c[k]) > 4:
                        c[k] = c[k][:4]
                        n += 1
                if isinstance(c.get('summary'), str):
                    c['summary'] = _trunc(c['summary'], 160)
    for ot in review.get('outcome_themes', []) or []:
        if isinstance(ot, dict):
            ids = ot.get('evidence_ids')
            if isinstance(ids, list):
                ot.pop('evidence_ids', None)
                ot['evidence_count'] = len(ids)
                n += 1
            for k in list(ot.keys()):
                if isinstance(ot.get(k), str) and len(ot[k]) > 160:
                    ot[k] = _trunc(ot[k], 160)
                    n += 1
    for m in review.get('method_comparison', []) or []:
        if isinstance(m, dict):
            for k in ('evidence_ids', 'key_effect', 'title', 'population'):
                if k in m:
                    m.pop(k, None)
                    n += 1
    for a in review.get('research_agenda', []) or []:
        if isinstance(a, dict):
            for k in ('rationale', 'basis_counts', 'related_query_ids'):
                if k in a:
                    a.pop(k, None)
                    n += 1
    return n


def _slim_conflicts_deep(result):
    n = 0
    for c in result.get('conflicts', []) or []:
        if not isinstance(c, dict):
            continue
        for k in ('supporting_side', 'contradicting_side', 'scope_detail', 'handling_note'):
            if k in c:
                c.pop(k, None)
                n += 1
        qc = c.get('quantitative_comparison')
        if isinstance(qc, dict) and isinstance(qc.get('ci_pairs'), list) and len(qc['ci_pairs']) > 2:
            qc['ci_pairs'] = qc['ci_pairs'][:2]
            n += 1
    return n


def _slim_evidence_core(result):
    removed = 0
    for e in ((result.get('evidence_matrix') or {}).get('evidence') or []):
        if not isinstance(e, dict):
            continue
        for k in ('orig_id', 'study_design', 'year', 'p_value', 'study_count'):
            if k in e:
                e.pop(k, None)
                removed += 1
        if 'segment_id' in e and e.get('segment_id') is None:
            e.pop('segment_id', None)
            removed += 1
        if e.get('text_ref') == 'source':
            e.pop('text_ref', None)
            removed += 1
        if e.get('conflict_ids') == []:
            e.pop('conflict_ids', None)
            removed += 1
    return removed


def _slim_misc_deep(result):
    n = 0
    matrix = result.get('evidence_matrix') if isinstance(result.get('evidence_matrix'), dict) else None
    if matrix is not None:
        for m in matrix.get('source_matrix', []) or []:
            if isinstance(m, dict) and 'criteria_checks' in m:
                m.pop('criteria_checks', None)
                n += 1
    for cl in ((result.get('synthesis') or {}).get('claims') or []):
        if isinstance(cl, dict):
            for k in ('citation_policy', 'scope', 'counts'):
                if k in cl:
                    cl.pop(k, None)
                    n += 1
    schema = result.get('schema') if isinstance(result.get('schema'), dict) else None
    if schema is not None:
        for k in ('enumerations', 'required_top_level'):
            if k in schema:
                schema.pop(k, None)
                n += 1
    proto = result.get('protocol') if isinstance(result.get('protocol'), dict) else None
    if proto is not None:
        qa = proto.get('quality_appraisal') if isinstance(proto.get('quality_appraisal'), dict) else None
        if qa is not None:
            for ps in qa.get('per_source', []) or []:
                if isinstance(ps, dict) and 'appraisal_note' in ps:
                    ps.pop('appraisal_note', None)
                    n += 1
        ss = proto.get('search_strategy') if isinstance(proto.get('search_strategy'), dict) else None
        if ss is not None:
            for q in ss.get('queries', []) or []:
                if isinstance(q, dict):
                    for k in ('terms', 'rationale', 'notes'):
                        if k in q:
                            q.pop(k, None)
                            n += 1
                    if isinstance(q.get('query'), str) and len(q['query']) > 60:
                        q['query'] = _trunc(q['query'], 60)
                        n += 1
    tl = result.get('tool_ledger') if isinstance(result.get('tool_ledger'), dict) else None
    if tl is not None:
        for st in tl.get('steps', []) or []:
            if isinstance(st, dict) and 'counts' in st:
                st.pop('counts', None)
                n += 1
    return n


def enforce_output_budget(result, limit=None):
    '''Deterministic size budget: shrink optional detail only when the indented result exceeds limit.
    Evidence quotes, citation quotes and their char spans are never truncated or dropped.'''
    try:
        limit = int(limit) if limit is not None else OUTPUT_BUDGET_DEFAULT
    except (TypeError, ValueError):
        limit = OUTPUT_BUDGET_DEFAULT
    if limit < 20000:
        limit = OUTPUT_BUDGET_DEFAULT
    ob = {'limit_bytes': limit, 'truncated': False, 'steps': []}
    contract = result.get('output_contract') if isinstance(result.get('output_contract'), dict) else {}
    result['output_guard' if 'output_budget' in contract else 'output_budget'] = ob
    margin = 800
    if dumps_size(result) <= limit - margin:
        return result
    ob['truncated'] = True
    steps = ob['steps']

    def over():
        return dumps_size(result) > limit - margin

    steps.append({'step': 'shorten_free_text', 'fields_changed': _shorten_fields(result)})
    if not over():
        return result
    steps.append({'step': 'slim_aux_sections', 'items': _slim_aux_sections(result)})
    if not over():
        return result
    steps.append({'step': 'slim_review_deep', 'items': _slim_review_deep(result)})
    if not over():
        return result
    steps.append({'step': 'slim_conflicts_deep', 'items': _slim_conflicts_deep(result)})
    if not over():
        return result
    steps.append({'step': 'slim_misc_deep', 'items': _slim_misc_deep(result)})
    if not over():
        return result
    steps.append({'step': 'slim_trend', 'rows_compacted': _slim_trend(result)})
    if not over():
        return result
    steps.append({'step': 'compact_citations', 'keys_removed': _compact_citations(result)})
    if not over():
        return result
    steps.append({'step': 'drop_optional_evidence_fields', 'fields_removed': _drop_evidence_extras(result)})
    if not over():
        return result
    steps.append({'step': 'slim_evidence_core', 'fields_removed': _slim_evidence_core(result)})
    return result


def safe_error_text(exc):
    '''Short, path-free description of an exception for stderr and fallback records.'''
    try:
        msg = type(exc).__name__ + ': ' + str(exc)
    except Exception:
        msg = 'Exception'
    msg = msg.replace(chr(92), '/')
    msg = re.sub(r'[A-Za-z]:/[^\s]*', '<path>', msg)
    msg = re.sub(r'/(?:home|users|mnt|tmp|var|opt|root|private)/[^\s]*', '<path>', msg)
    msg = ' '.join(msg.split())
    if len(msg) > 300:
        msg = msg[:300].rstrip() + TRUNC_MARK
    return msg


def emergency_result(case, exc, case_id_override=None):
    '''Honest partial result written when the pipeline hits an unexpected exception.'''
    case = case if isinstance(case, dict) else {}
    msg = safe_error_text(exc)
    cid = case_id_override or case.get('case_id') or 'UNKNOWN-CASE'
    q = case.get('research_question')
    if isinstance(q, dict):
        qobj = dict(q)
    else:
        qobj = {'question': str(q or '')}
    oc = case.get('output_contract') if isinstance(case.get('output_contract'), dict) else {}
    result = {
        'case_id': cid,
        'status': 'insufficient',
        'research_question': qobj,
        'output_contract': oc,
        'error': {'stage': 'run_case', 'type': type(exc).__name__, 'message': msg,
                  'note': 'pipeline failed before synthesis completed; this is an honest partial record, not a verified answer'},
        'schema': {'schema_name': 'research-synthesis-result', 'version': VERSION},
        'evidence_matrix': {'evidence': [], 'source_matrix': [], 'excluded': [], 'failed': [], 'duplicates': [],
                            'summary': {'evidence_rows': 0, 'span_verified_rows': 0}},
        'conflicts': [],
        'gaps': [],
        'synthesis': {'summary': '无法作答：pipeline failed before synthesis completed (' + msg + ')', 'claims': []},
        'uncertainty': {'limitations': ['pipeline failed before full synthesis: ' + msg], 'assumptions': [],
                        'cannot_determine': []},
        'changes': [{'type': 'emergency_fallback', 'note': 'unexpected exception handled; honest partial result written'}],
        'verification': {'ok': False, 'errors': ['emergency fallback: ' + msg], 'error_count': 1,
                         'checks': 0, 'passed_checks': 0, 'version': VERSION},
    }
    gkey = 'output_guard' if 'output_budget' in oc else 'output_budget'
    result[gkey] = {'limit_bytes': OUTPUT_BUDGET_DEFAULT, 'truncated': True, 'steps': [{'step': 'emergency_fallback'}]}
    for k, v in oc.items():
        result.setdefault(k, v)
    return result


# ---------------------------------------------------------------------------
# pipeline driver
# ---------------------------------------------------------------------------
_RESULT_ORDER = ['case_id', 'status', 'research_question', 'output_contract', 'summary', 'synthesis', 'review',
                 'conflicts', 'gaps', 'bounded_proposal', 'protocol', 'trend', 'evidence_matrix', 'uncertainty',
                 'decomposition', 'search_plan', 'tool_ledger', 'task_profile', 'run_meta', 'changes', 'schema',
                 'error', 'verification', 'output_budget', 'output_guard']


def _order_result(result):
    # Readability: decision-ready fields near the top; output_contract keys follow the contract object.
    if not isinstance(result, dict):
        return result
    contract = result.get('output_contract') if isinstance(result.get('output_contract'), dict) else {}
    ordered = {}
    for key in _RESULT_ORDER:
        if key in result:
            ordered[key] = result[key]
        if key == 'output_contract':
            for ck in contract:
                if ck in result and ck not in ordered:
                    ordered[ck] = result[ck]
    for key, val in result.items():
        if key not in ordered:
            ordered[key] = val
    return ordered


def run_case(case, allow_empty_question=False, case_id_override=None, ingest_meta=None, base_dir=None):
    nc = normalize_case(case, allow_empty_question=allow_empty_question, case_id_override=case_id_override, base_dir=base_dir)
    feats = parse_features(nc)
    decomp = decompose(nc, feats)
    plan = plan_searches(nc, decomp)
    analysis = analyze_corpus(nc, feats)
    sources_by_id = {s['id']: s for s in nc['sources']}
    conflicts = detect_conflicts(analysis['evidence'], sources_by_id)
    protocol = build_protocol(nc, feats, decomp, analysis, plan)
    claims = build_claims(nc, feats, decomp, analysis, conflicts)
    trend = build_trend(nc, analysis, analysis['evidence'], feats)
    proposal = build_bounded_proposal(nc, feats, analysis, analysis['evidence'], conflicts)
    gaps = build_gaps(nc, feats, decomp, plan, analysis, conflicts, proposal, trend)
    direct = build_direct_answer(nc, feats, analysis, analysis['evidence'], conflicts, claims, gaps, proposal, trend)
    review = build_review(nc, feats, decomp, plan, analysis, analysis['evidence'], conflicts, claims, gaps, protocol, proposal, trend)
    review['executive_summary'] = direct['short_answer']
    _narr = direct['short_answer'] + '\n\n' + review['narrative']
    review['narrative'] = _narr
    review['abstract'] = _narr
    uncertainty = build_uncertainty(nc, feats, decomp, analysis, conflicts, gaps, claims, protocol, proposal, trend)
    ledger = build_ledger(nc, decomp, plan, analysis, conflicts, claims, gaps, protocol, proposal, trend, review)
    evidence = analysis['evidence']
    n_ev = len(evidence)
    n_src = len(analysis['included_sources'])
    zh = feats['zh']
    if n_ev == 0:
        syn_summary = (f"当前证据集无法作答：未抽取到可用证据行（纳入{n_src}篇来源）；已报告检索空白与失败来源，不编造结论。"
                       if zh else
                       f"Insufficient evidence: no usable evidence rows were extracted from {n_src} included source(s); 无法作答 (cannot answer) and no conclusion is fabricated.")
    else:
        grades = [c['evidence_strength'] for c in claims]
        if zh:
            syn_summary = (f"基于{analysis['accounting']['total_records']}条记录（纳入{n_src}篇，排除{analysis['accounting']['excluded_by_criteria']}篇，"
                           f"去重{analysis['accounting']['duplicates_removed']}条，不可用{analysis['accounting']['failed_sources']}篇），抽取{n_ev}条带原文跨度的证据，"
                           f"形成{len(claims)}条分级论断（强/中/低/无：{grades.count('high')}/{grades.count('moderate')}/{grades.count('low')}/{grades.count('none')}），"
                           f"{len(conflicts)}项冲突并列保留、{len(gaps)}项数据驱动空白。")
        else:
            syn_summary = (f"From {analysis['accounting']['total_records']} record(s) ({n_src} included, {analysis['accounting']['excluded_by_criteria']} excluded, "
                           f"{analysis['accounting']['duplicates_removed']} duplicate, {analysis['accounting']['failed_sources']} unavailable), {n_ev} span-verified "
                           f"evidence row(s) yield {len(claims)} graded claim(s) (high/moderate/low/none: "
                           f"{grades.count('high')}/{grades.count('moderate')}/{grades.count('low')}/{grades.count('none')}), "
                           f"{len(conflicts)} unresolved conflict(s) shown on both sides and {len(gaps)} data-derived gap(s).")
    type_counts = {'material_fact': 0, 'inference': 0, 'insufficient': 0}
    for c in claims:
        type_counts[c['claim_type']] = type_counts.get(c['claim_type'], 0) + 1
    type_counts['total'] = len(claims)
    synth = {
        'summary': syn_summary, 'direct_answer': direct, 'claims': claims,
        'epistemic_breakdown': type_counts,
        'status_counts': {s: sum(1 for c in claims if c['status'] == s) for s in SCHEMA_ENUMS['claim_status']},
        'strength_distribution': {g: sum(1 for c in claims if c['evidence_strength'] == g) for g in SCHEMA_ENUMS['strength_grade']},
        'conflict_ids': [c['conflict_id'] for c in conflicts],
        'gap_ids': [g['gap_id'] for g in gaps],
        'bounded_statement': proposal['bounded_statement'],
    }
    status = expected_status(nc, analysis, conflicts, gaps, claims)
    task_profile = copy.deepcopy(feats['task_profile'])
    task_profile.update({'operational_question_count': len(decomp.get('operational_questions', [])),
                         'pipeline_version': VERSION, 'deterministic': True})
    research_question = {'question': nc['question'], 'raw_question_present': not nc.get('question_placeholder'),
                         'slots': decomp['slots'], 'task_profile': task_profile,
                         'concepts_detected': feats['concepts'], 'outcome_families': feats['outcomes']}
    decomp_out = copy.deepcopy(decomp)
    decomp_out['task_profile'] = task_profile
    matrix = {
        'evidence': evidence,
        'excluded': analysis['excluded'],
        'failed': analysis['failed'],
        'duplicates': analysis['duplicates'],
        'source_matrix': analysis['source_matrix'],
        'accounting': analysis['accounting'],
        'summary': {
            'evidence_rows': n_ev,
            'span_verified_rows': sum(1 for e in evidence if e['span_verified']),
            'sources_included': n_src,
            'sources_excluded': len(analysis['excluded']),
            'sources_failed': len(analysis['failed']),
            'duplicates_removed': len(analysis['duplicates']),
            'claims_with_citations': sum(1 for c in claims if c.get('citations')),
            'citations_total': sum(len(c.get('citations', [])) for c in claims),
        },
    }
    uncertainty['missing_contract_fields'] = contract_missing_fields(nc)
    changes = [{'note': f'generated by deterministic offline pipeline {VERSION}; no network calls and no fabricated sources'}]
    if case_id_override:
        changes.append({'field': 'case_id', 'note': f'case_id overridden to {nc["case_id"]}'})
    if nc.get('question_placeholder'):
        changes.append({'field': 'research_question', 'note': 'placeholder question used via --allow-empty-question'})
    if nc.get('output_contract'):
        changes.append({'field': 'output_contract', 'note': 'all output_contract keys and values preserved verbatim at the result top level'})
    if ingest_meta:
        changes.append({'field': 'ingest', 'note': f"ingested {ingest_meta.get('files_ingested', 0)} file(s); {ingest_meta.get('pdf_placeholders', 0)} PDF placeholder(s) recorded as failed without text extraction"})
    result = {
        'case_id': nc['case_id'],
        'status': status,
        'research_question': research_question,
        'output_contract': copy.deepcopy(nc.get('output_contract', {})),
        'schema': build_schema(),
        'run_meta': {
            'version': VERSION, 'offline': True, 'network_calls': 0, 'deterministic': True, 'stdlib_only': True,
            'fabricated_sources': False, 'input_records': len(nc['sources']), 'included_sources': n_src,
            'evidence_rows': n_ev, 'time_range': nc.get('time_range'),
            'ingest': ingest_meta or {'files_ingested': 0, 'pdf_placeholders': 0},
        },
        'task_profile': task_profile,
        'decomposition': decomp_out,
        'search_plan': plan,
        'tool_ledger': ledger,
        'evidence_matrix': matrix,
        'conflicts': conflicts,
        'synthesis': synth,
        'gaps': gaps,
        'uncertainty': uncertainty,
        'protocol': protocol,
        'review': review,
        'trend': trend,
        'bounded_proposal': proposal,
        'changes': changes,
    }
    apply_contract(nc, result)
    if 'summary' not in (nc.get('output_contract') or {}):
        result['summary'] = syn_summary
    result['verification'] = {}
    budget = (nc.get('config') or {}).get('output_budget', OUTPUT_BUDGET_DEFAULT)
    result = enforce_output_budget(result, budget)
    contract_obj = result.get('output_contract') if isinstance(result.get('output_contract'), dict) else {}
    ob = result.get('output_guard' if 'output_budget' in contract_obj else 'output_budget')
    if isinstance(ob, dict):
        ob['final_bytes'] = 0
        ob['limit_met'] = False
    result['verification'] = verify_result(result, nc, case_id_override_done=bool(case_id_override), check_stored=False)
    if isinstance(ob, dict):
        lim = ob.get('limit_bytes', OUTPUT_BUDGET_DEFAULT)
        for _ in range(4):
            real = dumps_size(result)
            if ob.get('final_bytes') == real:
                break
            ob['final_bytes'] = real
            ob['limit_met'] = real <= lim
    result = _order_result(result)
    return result


# ---------------------------------------------------------------------------
# naive baseline and comparison harness
# ---------------------------------------------------------------------------
def naive_case(case):
    '''Naive single-pass baseline: one question, no screening, no conflicts, no spans.'''
    q = first_key(case, ['question', 'research_question', 'researchQuestion', 'query', 'prompt', 'topic'], '') if isinstance(case, dict) else ''
    raw_sources = []
    if isinstance(case, dict):
        for key in SOURCE_KEYS:
            if isinstance(case.get(key), list):
                raw_sources = case[key]
                break
    evidence = []
    used_sources = []
    for i, raw in enumerate(raw_sources, start=1):
        if not isinstance(raw, dict):
            continue
        orig = str(first_key(raw, FIELD_ALIASES['id'], f'S{i}'))
        text = _extract_source_text(raw)
        if not text.strip():
            continue
        used_sources.append(orig)
        for (st, en, sent) in split_sentences(text):
            m = extract_metrics(sent)
            if m['metric'] == 'qualitative' and not any(phrase_in(norm_text(sent).lower(), p) for p in NOEFFECT_PATTERNS):
                continue
            evidence.append({
                'source_id': orig, 'orig_id': orig, 'quote': sent, 'char_start': None, 'char_end': None,
                'span_verified': False, 'metric': m['metric'], 'value': m['value'], 'unit': m['unit'],
                'ci_low': m['ci_low'], 'ci_high': m['ci_high'], 'sample_size': m['sample_size'],
                'p_value': m['p_value'], 'metric_family': m['metric_family'], 'direction': m['direction'],
            })
    if not evidence:
        # keep at least one surfaced sentence per readable source so the baseline is not empty
        for i, raw in enumerate(raw_sources, start=1):
            if isinstance(raw, dict):
                text = _extract_source_text(raw)
                if text.strip():
                    orig = str(first_key(raw, FIELD_ALIASES['id'], f'S{i}'))
                    evidence.append({'source_id': orig, 'orig_id': orig, 'quote': norm_text(text)[:160],
                                     'char_start': None, 'char_end': None, 'span_verified': False,
                                     'metric': 'qualitative', 'value': None, 'unit': '', 'ci_low': None,
                                     'ci_high': None, 'sample_size': None, 'p_value': None,
                                     'metric_family': 'general', 'direction': 'supports'})
    return {
        'method': 'naive_baseline', 'case_id': first_key(case, ['case_id', 'id'], 'CASE') if isinstance(case, dict) else 'CASE',
        'question': q if isinstance(q, str) else '',
        'sub_questions': [{'sub_question_id': 'SQ1', 'question': str(q), 'dimension': 'overall'}],
        'queries': [{'query_id': 'Q1', 'query': str(q)}],
        'evidence': evidence,
        'conflicts': [], 'gaps': [], 'citations': [],
        'sources_used': used_sources,
        'limitations': ['no screening', 'no quote spans', 'no conflict handling', 'no grading', 'no gaps'],
    }


def _naive_metrics(naive):
    ev = naive.get('evidence', [])
    return {
        'method': 'naive_baseline', 'sub_questions': len(naive.get('sub_questions', [])),
        'dependency_edges': 0, 'queries': len(naive.get('queries', [])),
        'evidence_rows': len(ev), 'verified_evidence_spans': sum(1 for e in ev if e.get('span_verified')),
        'claims': 0, 'claims_with_citations': 0, 'citations_total': 0, 'citations_verified': 0,
        'strength_graded_claims': 0, 'conflicts_detected': 0, 'conflicts_reported_with_both_sides': 0,
        'gaps_with_counts': 0, 'themes': 0, 'method_comparison_rows': 0, 'research_agenda_items': 0,
        'consensus_items': 0, 'protocol_sections': 0, 'prisma_records_identified': 0, 'duplicates_removed': 0,
        'proposal_candidates_evaluated': 0, 'proposal_constraint_checks': 0, 'bounded_recommendation': None,
        'facets_covered': 0, 'out_of_scope_sources_excluded': 0, 'failed_sources_logged': 0,
    }


def _full_metrics(res):
    dec = res.get('decomposition', {})
    plan = res.get('search_plan', {})
    em = res.get('evidence_matrix', {})
    ev = em.get('evidence', [])
    claims = res.get('synthesis', {}).get('claims', [])
    gaps = res.get('gaps', [])
    conflicts = res.get('conflicts', [])
    review = res.get('review', {})
    proto = res.get('protocol', {})
    proposal = res.get('bounded_proposal', {})
    cits = [c for cl in claims for c in cl.get('citations', [])]
    facets = _facets(res)
    return {
        'method': 'structured_research_synthesis', 'sub_questions': len(dec.get('sub_questions', [])),
        'dependency_edges': plan.get('dependency_edges', 0), 'queries': len(plan.get('queries', [])),
        'evidence_rows': len(ev), 'verified_evidence_spans': sum(1 for e in ev if e.get('span_verified')),
        'claims': len(claims), 'claims_with_citations': sum(1 for c in claims if c.get('citations')),
        'citations_total': len(cits), 'citations_verified': sum(1 for c in cits if c.get('span_verified')),
        'strength_graded_claims': sum(1 for c in claims if c.get('evidence_strength') in SCHEMA_ENUMS['strength_grade'] and c.get('strength_basis')),
        'conflicts_detected': len(conflicts),
        'conflicts_reported_with_both_sides': sum(1 for c in conflicts if c.get('handling') == 'both_presented_unresolved' and c.get('supporting_evidence_ids') and c.get('contradicting_evidence_ids')),
        'gaps_with_counts': sum(1 for g in gaps if g.get('basis') and g.get('counts') and g.get('data_based')),
        'themes': len(review.get('themes', [])), 'method_comparison_rows': len(review.get('method_comparison', [])),
        'research_agenda_items': len(review.get('research_agenda', [])),
        'consensus_items': len(review.get('consensus_and_disagreement', {}).get('consensus', [])),
        'protocol_sections': len([k for k in proto.get('required_sections', []) if k in proto]),
        'prisma_records_identified': proto.get('prisma_counts', {}).get('records_identified', 0),
        'duplicates_removed': em.get('accounting', {}).get('duplicates_removed', 0),
        'proposal_candidates_evaluated': len(proposal.get('candidates', [])),
        'proposal_constraint_checks': proposal.get('summary', {}).get('constraint_checks', 0),
        'bounded_recommendation': proposal.get('recommended_id'),
        'facets_covered': sum(1 for v in facets.values() if v),
        'facet_detail': facets,
        'out_of_scope_sources_excluded': len(em.get('excluded', [])),
        'failed_sources_logged': len(em.get('failed', [])),
    }


def compare_methods(case):
    full_res = run_case(case)
    naive = naive_case(case)
    fm = _full_metrics(full_res)
    nm = _naive_metrics(naive)
    naive_contradicting = sum(1 for e in naive.get('evidence', []) if e.get('direction') == 'contradicts')
    gains = {k: (nm.get(k), fm.get(k)) for k in fm if k not in ('method', 'facet_detail') and nm.get(k) != fm.get(k)}
    return {
        'case_id': full_res.get('case_id'),
        'full_method': fm['method'], 'naive_method': 'naive_baseline',
        'full': fm, 'naive': nm,
        'naive_contradicting_rows_ignored': naive_contradicting,
        'gains': gains,
        'naive_evidence_count': len(naive.get('evidence', [])),
        'full_verification_ok': bool(full_res.get('verification', {}).get('ok')),
        'caveat': 'synthetic self-check comparison only; it is not an official score or benchmark result',
        'full_result': full_res, 'naive_result': naive,
    }


# ---------------------------------------------------------------------------
# demo, baseline comparison and offline ingestion helper
# ---------------------------------------------------------------------------
def demo(out_dir):
    assets = Path(__file__).resolve().parent.parent / 'assets'
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    summary = {'output_dir': str(out), 'cases': {}}
    case = load_json(assets / 'synthetic_case.json')
    res = run_case(case)
    dump_json(out / 'result.json', res)
    naive = naive_case(case)
    dump_json(out / 'naive.json', naive)
    comp = compare_methods(case)
    comp.pop('full_result', None)
    comp.pop('naive_result', None)
    dump_json(out / 'comparison.json', comp)
    v = res.get('verification', {})
    summary['cases']['synthetic'] = {
        'case_id': res['case_id'], 'status': res['status'], 'verify_ok': bool(v.get('ok')),
        'evidence_rows': len(res['evidence_matrix']['evidence']), 'conflicts': len(res['conflicts']),
        'gaps': len(res['gaps']), 'claims': len(res['synthesis']['claims']),
        'verify_checks': v.get('checks'), 'error_count': v.get('error_count'),
    }
    print(f"synthetic case_id={res['case_id']} status={res['status']} verify_ok={bool(v.get('ok'))} "
          f"evidence_rows={len(res['evidence_matrix']['evidence'])} conflicts={len(res['conflicts'])} "
          f"gaps={len(res['gaps'])} claims={len(res['synthesis']['claims'])}")
    proto_path = assets / 'protocol_case.json'
    if proto_path.is_file():
        pcase = load_json(proto_path)
        pres = run_case(pcase)
        dump_json(out / 'protocol_result.json', pres)
        pcomp = compare_methods(pcase)
        pcomp.pop('full_result', None)
        pcomp.pop('naive_result', None)
        dump_json(out / 'protocol_comparison.json', pcomp)
        pv = pres.get('verification', {})
        summary['cases']['protocol'] = {
            'case_id': pres['case_id'], 'status': pres['status'], 'verify_ok': bool(pv.get('ok')),
            'evidence_rows': len(pres['evidence_matrix']['evidence']), 'conflicts': len(pres['conflicts']),
            'gaps': len(pres['gaps']), 'claims': len(pres['synthesis']['claims']),
            'duplicates_removed': pres['protocol']['prisma_counts']['duplicates_removed'],
            'recommended_id': pres['bounded_proposal']['recommended_id'],
            'verify_checks': pv.get('checks'), 'error_count': pv.get('error_count'),
        }
        print(f"protocol case_id={pres['case_id']} status={pres['status']} verify_ok={bool(pv.get('ok'))} "
              f"evidence_rows={len(pres['evidence_matrix']['evidence'])} conflicts={len(pres['conflicts'])} "
              f"gaps={len(pres['gaps'])} claims={len(pres['synthesis']['claims'])} "
              f"recommended={pres['bounded_proposal']['recommended_id']}")
    dump_json(out / 'demo_summary.json', summary)
    return summary


def ingest_path(input_path, out_path=None):
    '''Merge a case.json with sibling .txt/.md/.jsonl records into one case file.'''
    src = Path(input_path)
    if not src.exists():
        raise SynthError(f'ingest input not found: {src.name}')
    files_ingested = 0
    skipped = []
    pdf_placeholders = 0
    records_added = 0
    if src.is_file():
        info = {'input_kind': 'file', 'files_ingested': 0, 'records_added': 0, 'pdf_placeholders': 0,
                'skipped': [], 'files': []}
        if out_path is not None:
            case = load_json(src)
            dump_json(out_path, case)
        return case if out_path is None else info
    base = None
    for cand in ('case.json', 'meta.json', 'base.json'):
        if (src / cand).is_file():
            base = load_json(src / cand)
            files_ingested += 1
            break
    if base is None:
        base = {'case_id': 'INGESTED-' + re.sub(r'[^A-Za-z0-9]+', '-', src.name).strip('-').upper()[:24] or 'INGESTED-001',
                'question': '', 'sources': []}
    if not isinstance(base.get('sources'), list):
        base['sources'] = []
    qfile = src / 'question.txt'
    if qfile.is_file():
        qtext = qfile.read_text('utf8').strip()
        if qtext:
            base.setdefault('question', qtext)
            if not base.get('question'):
                base['question'] = qtext
        files_ingested += 1
    out_name = Path(out_path).name if out_path else None
    f_idx = 0
    j_idx = 0
    p_idx = 0
    used_ids = {str(s.get('id')) for s in base['sources'] if isinstance(s, dict)}
    manifest = []
    for path in sorted(src.iterdir(), key=lambda x: x.name.lower()):
        if not path.is_file() or path.name in ('case.json', 'meta.json', 'base.json', 'question.txt'):
            continue
        if out_name and path.name == out_name:
            continue
        suffix = path.suffix.lower()
        try:
            if suffix in ('.txt', '.md'):
                text = path.read_bytes().decode('utf8')
                if not text.strip():
                    skipped.append({'file': path.name, 'reason': 'empty'})
                    continue
                f_idx += 1
                rid = f'F{f_idx}'
                while rid in used_ids:
                    f_idx += 1
                    rid = f'F{f_idx}'
                used_ids.add(rid)
                base['sources'].append({
                    'id': rid, 'title': path.stem, 'year': parse_year(path.stem) or parse_year(text[:400]),
                    'text': text, 'locator': {'file': path.name}, 'record_type': 'text_file',
                })
                files_ingested += 1
                records_added += 1
                manifest.append({'file': path.name, 'kind': 'text', 'records': 1, 'source_id': rid})
            elif suffix == '.jsonl':
                count = 0
                for line_no, line in enumerate(path.read_text('utf8').splitlines(), start=1):
                    line = line.strip()
                    if not line:
                        continue
                    obj = json.loads(line)
                    if not isinstance(obj, dict):
                        skipped.append({'file': path.name, 'line': line_no, 'reason': 'not a JSON object'})
                        continue
                    j_idx += 1
                    rid = str(obj.get('id') or f'J{j_idx}')
                    while rid in used_ids:
                        j_idx += 1
                        rid = f'J{j_idx}'
                    obj['id'] = rid
                    obj.setdefault('locator', {'file': path.name, 'row': line_no})
                    base['sources'].append(obj)
                    used_ids.add(rid)
                    count += 1
                    records_added += 1
                if count:
                    files_ingested += 1
                    manifest.append({'file': path.name, 'kind': 'jsonl', 'records': count})
            elif suffix == '.json':
                data = load_json(path)
                recs = []
                if isinstance(data.get('sources'), list):
                    recs = data['sources']
                elif isinstance(data.get('records'), list):
                    recs = data['records']
                cnt = 0
                for obj in recs:
                    if not isinstance(obj, dict):
                        continue
                    j_idx += 1
                    rid = str(obj.get('id') or f'J{j_idx}')
                    while rid in used_ids:
                        j_idx += 1
                        rid = f'J{j_idx}'
                    obj = dict(obj)
                    obj['id'] = rid
                    base['sources'].append(obj)
                    used_ids.add(rid)
                    cnt += 1
                    records_added += 1
                if cnt:
                    files_ingested += 1
                    manifest.append({'file': path.name, 'kind': 'json', 'records': cnt})
            elif suffix == '.pdf':
                p_idx += 1
                rid = f'P{p_idx}'
                while rid in used_ids:
                    p_idx += 1
                    rid = f'P{p_idx}'
                used_ids.add(rid)
                base['sources'].append({
                    'id': rid, 'title': path.stem, 'year': parse_year(path.stem),
                    'status': 'error', 'error': 'pdf_text_not_extracted', 'text': '',
                    'source_format': 'pdf', 'locator': {'file': path.name},
                    'note': 'PDF binary is not parsed by the offline stdlib pipeline; convert it to .txt/.jsonl with the environment PDF text tool and ingest again',
                })
                files_ingested += 1
                pdf_placeholders += 1
                records_added += 1
                manifest.append({'file': path.name, 'kind': 'pdf_placeholder', 'records': 1, 'source_id': rid})
            else:
                skipped.append({'file': path.name, 'reason': 'unsupported extension ' + suffix})
        except (UnicodeDecodeError, json.JSONDecodeError, SynthError) as exc:
            skipped.append({'file': path.name, 'reason': str(exc)[:120]})
    base['_ingest'] = {
        'input_kind': 'directory', 'files_ingested': files_ingested, 'records_added': records_added,
        'pdf_placeholders': pdf_placeholders, 'skipped': skipped, 'files': manifest,
    }
    if out_path is not None:
        dump_json(out_path, base)
        return base['_ingest']
    return base
