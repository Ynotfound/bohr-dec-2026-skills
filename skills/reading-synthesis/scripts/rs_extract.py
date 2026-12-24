"""reading-synthesis: rule-based common-field extraction with evidence spans (stdlib only)."""
import re
from rs_align import canon_material, canon_target, canon_metric, canon_dataset, canon_baseline

FIELDS = [
    ('question', '研究问题/目标', 'object', '原文对研究目标或问题的表述', '取含 aim/objective/this study/本研究 等线索的句子；无则回退到文档标题并标注来源'),
    ('task', '任务动作类型', 'object', '研究执行的动作族（degradation/adsorption/synthesis/detection/treatment/prediction/comparison 等）', '按动作关键词加权计数判族；保留触发句'),
    ('material', '研究对象/材料/催化剂/吸附剂', 'object', '被制备、测试或比较的材料、模型或对象实体', '优先化学式与专名，记录原文写法并归一别名'),
    ('target', '目标对象（污染物/染料/分析物/人群）', 'object', '被去除、降解、检测或作用的目标物', '优先命名化合物/染料/离子；通用词仅作兜底'),
    ('dataset', '数据/实验体系来源', 'data', '数据集、水样/介质、尺度与版本', '保留版本号；deionized water / real wastewater / batch 等归类'),
    ('sample_size', '样本量/重复数', 'data', 'n=、重复数、样本数或队列人数', '数值 + 计数单位（replicates/samples/patients）'),
    ('method', '方法设置', 'method', '合成路线、实验设计、模型或算法', '记录方法关键词并归一'),
    ('condition_ph', 'pH', 'condition', '反应/实验 pH', '数值；无量纲；0-14 以外视为解析异常'),
    ('condition_temperature', '温度', 'condition', '反应温度（排除煅烧/合成温度）', '换算到 °C；合成温度不计入'),
    ('condition_concentration', '目标物浓度', 'condition', '初始/目标物浓度', '换算到 mg/L；mM 保留并标注不可换算'),
    ('condition_dosage', '催化剂/吸附剂投加量', 'condition', '催化剂/材料剂量或负载量', '换算到 mg/L；wt%/mg 保留并标注'),
    ('condition_time', '反应/光照时间', 'condition', '降解/吸附/光照持续时间', '换算到 min；取最长反应时间'),
    ('condition_energy', '光源/能量条件', 'condition', '光源类型、功率、截止波长、暗/光条件', '结构化 lamp/power_w/cutoff_nm'),
    ('metric', '评价指标名称与口径', 'metric', '指标名称（降解率/去除率/速率常数/吸附容量等）', '归一指标族与术语；区分 removal/degradation'),
    ('value', '主要指标数值', 'metric', '主指标数值、单位、限定符', '归一单位并保留原始字面量与换算公式'),
    ('unit', '主指标单位', 'metric', '主指标归一后的单位', '由 value 单元格推导'),
    ('baseline', '对照/基线', 'metric', '对照材料、空白或比较对象', '归一常见对照（如 TiO2 P25）'),
    ('budget', '成本/预算', 'condition', '成本、价格或经济性表述', '识别币种与数值；无汇率不换算'),
    ('direction', '结论方向与强度', 'conclusion', '论文主要结论的方向（positive/negative/neutral/mixed）与强度', '按结论句极性词与强度词判定'),
    ('findings', '主要结论（原文主张）', 'conclusion', '论文作者的结论句', '取结论线索句原文，不转述为事实'),
    ('limitations', '局限性', 'conclusion', '作者报告的局限、不足或后续工作', '取局限线索句原文'),
]
FIELD_KEYS = [f[0] for f in FIELDS]
FIELD_GROUPS = {f[0]: f[2] for f in FIELDS}
FIELD_LABELS = {f[0]: f[1] for f in FIELDS}

_SENT_END = '.!?。！？;；\n'
_ABBR = ('e.g.', 'i.e.', 'vs.', 'no.', 'fig.', 'al.', 'ca.', 'vol.', 'approx.')


def boundaries(text):
    spans, start, i, n = [], 0, 0, len(text)
    while i < n:
        ch = text[i]
        if ch in _SENT_END:
            if ch == '.' and 0 < i < n - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
                i += 1
                continue
            if ch == '.':
                back = text[max(0, i - 6):i + 1].lower()
                if any(back.endswith(a) for a in _ABBR):
                    i += 1
                    continue
            spans.append((start, i + 1))
            start = i + 1
        i += 1
    if start < n and text[start:].strip():
        spans.append((start, n))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def sentence_span(text, start, end, limit=300):
    a = start
    while a > 0:
        ch = text[a - 1]
        if ch in _SENT_END:
            if ch == '.' and a >= 2 and text[a - 2].isdigit() and a < len(text) and text[a].isdigit():
                a -= 1
                continue
            break
        a -= 1
    b = end
    while b < len(text):
        if text[b] in _SENT_END:
            if text[b] == '.' and 0 < b < len(text) - 1 and text[b - 1].isdigit() and text[b + 1].isdigit():
                b += 1
                continue
            break
        b += 1
    if b < len(text) and text[b] in '.!?。！？;；':
        b += 1
    if b - a > limit:
        a = max(a, start - limit // 2)
        b = min(len(text), a + limit)
    while a < len(text) and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    return a, b


def make_cell(doc_id, field, value, pid, ptext, start, end, rule, unit=None,
              raw_literal=None, qualifier=None, canonical=None, extra=None):
    a, b = sentence_span(ptext, start, end)
    c = {'source_document_id': doc_id, 'field': field, 'value': value, 'paragraph_id': pid,
         'quote': ptext[a:b], 'char_start': a, 'char_end': b,
         'extraction_method': 'rule', 'rule_id': rule}
    if unit is not None:
        c['unit'] = unit
    if raw_literal is not None:
        c['raw_literal'] = raw_literal
    if qualifier:
        c['qualifier'] = qualifier
    if canonical is not None:
        c['canonical'] = canonical
    if extra:
        c.update(extra)
    return c


def _title_cell(doc, field, value, rule, canonical=None):
    title = (doc.get('title') or '').strip()
    if not title:
        return None
    c = {'source_document_id': doc['source_document_id'], 'field': field, 'value': value,
         'paragraph_id': '__title__', 'quote': title, 'char_start': 0, 'char_end': len(title),
         'extraction_method': 'rule', 'rule_id': rule}
    if canonical is not None:
        c['canonical'] = canonical
    return c


QU_RX = re.compile(
    r'\b(?:aims?\s+(?:to|at)|the\s+objective|objective\s+(?:is|was|of)|the\s+purpose|purpose\s+(?:is|was|of)|'
    r'this\s+(?:study|work|paper|research|article)|here,?\s+we|'
    r'we\s+(?:investigate|examine|evaluate|study|report|present|explore|assess|compare|develop))\b|旨在|本研究|本文', re.I)


def _extract_question(paras, doc):
    for pid, text in paras:
        m = QU_RX.search(text)
        if m:
            a, b = sentence_span(text, m.start(), m.end())
            return [make_cell(doc['source_document_id'], 'question', text[a:b], pid, text, m.start(), m.end(), 'question.cue')]
    c = _title_cell(doc, 'question', (doc.get('title') or '').strip(), 'question.title')
    return [c] if c else []


TASK_FAMILIES = [
    ('degradation', r'degrad\w*|photocataly\w*|photodegrad\w*|降解|光催化'),
    ('adsorption', r'\badsorp\w*|\buptake\b|吸附'),
    ('synthesis', r'\bsynthesi[sz]\w*|\bfabricat\w*|\bprepar(?:e|ed|ation)\b|合成|制备'),
    ('detection', r'\bdetect\w*|\bsensing\b|\bsensor\b|\bdetermination\b|检测|传感'),
    ('disinfection', r'\bdisinfect\w*|\binactivat\w*|antibacterial|antimicrobial|消毒|杀菌'),
    ('treatment', r'wastewater\s+treatment|water\s+treatment|\bremediation\b|污水处理|修复'),
    ('prediction', r'machine\s+learning|\bpredict\w*|classifier|neural\s+network|预测'),
    ('comparison', r'meta-?analysis|systematic\s+review|comparative\s+study|荟萃分析|系统综述'),
]


def _extract_task(paras, doc):
    title = doc.get('title') or ''
    best = None
    for fam, pat in TASK_FAMILIES:
        rx = re.compile(pat, re.I)
        score, first = 0, None
        for pi, (pid, text) in enumerate(paras[:6]):
            for m in rx.finditer(text):
                score += 2 if pi == 0 else 1
                if first is None:
                    first = (pid, text, m)
        if title and rx.search(title):
            score += 2
        if score and (best is None or score > best[0]):
            best = (score, fam, first)
    if not best:
        return []
    _, fam, first = best
    if first:
        pid, text, m = first
        return [make_cell(doc['source_document_id'], 'task', fam, pid, text, m.start(), m.end(), 'task.family', canonical=fam)]
    c = _title_cell(doc, 'task', fam, 'task.title', canonical=fam)
    return [c] if c else []


NAMED_MATERIALS = (r'(?:reduced graphene oxide|graphitic carbon nitride|carbon nitride|titanium dioxide|titanium\(IV\) oxide|'
                   r'zinc oxide|bismuth vanadate|bismuth tungstate|bismuth oxybromide|bismuth oxychloride|bismuth oxide|'
                   r'bismuth oxyiodide|bismuth sulfide|tungsten trioxide|tungsten disulfide|molybdenum disulfide|'
                   r'manganese dioxide|cerium oxide|nickel oxide|cobalt oxide|strontium titanate|tin dioxide|tin oxide|'
                   r'zinc sulfide|cadmium sulfide|silver phosphate|silver bromide|silver chloride|silver iodide|'
                   r'silver carbonate|zinc indium sulfide|carbon nanotubes?|carbon dots|activated carbon|graphene oxide|'
                   r'metal[- ]organic framework|UiO-66-NH2|NH2-MIL-125|MIL-88A|MIL-101|MIL-88|MIL-53|MIL-100|MIL-125|'
                   r'ZIF-8|ZIF-67|HKUST-1|BiVO4|BiVO₄|Bi2WO6|Bi₂WO₆|BiOBr|BiOCl|BiOI|Bi2O3|Bi₂O₃|Bi2S3|ZnIn2S4|ZnIn₂S₄|'
                   r'TiO2|TiO₂|ZnO|g-C3N4|g-C₃N₄|WO3|WO₃|Fe2O3|Fe₂O₃|Fe3O4|Fe₃O₄|CuO|Cu2O|SnO2|SnO₂|'
                   r'CdS|ZnS|MoS2|MoS₂|WS2|Ag3PO4|AgBr|AgCl|AgI|Ag2CO3|CeO2|CeO₂|MnO2|MnO₂|Co3O4|Co₃O₄|NiO|'
                   r'SrTiO3|SrTiO₃|Nb2O5|In2O3|V2O5|CuS|CdSe|UiO-66|MXene|rGO|CNT|biochar|zeolite|hydrogel|membrane|'
                   r'chitosan|alginate)')
GENERIC_MATERIAL_RX = re.compile(r'\b(photocatalyst|catalyst|adsorbent|composite|nanocomposite|nanoparticles?|nanorods?)\b', re.I)


def _extract_material(paras, doc):
    sid = doc['source_document_id']
    rx = re.compile(r'(?<![A-Za-z0-9-])(' + NAMED_MATERIALS + r')(?![A-Za-z0-9])', re.I)
    cells, seen = [], set()
    for pid, text in paras:
        for m in rx.finditer(text):
            tok = m.group(1)
            key = canon_material(tok)
            if key in seen:
                continue
            seen.add(key)
            cells.append(make_cell(sid, 'material', tok, pid, text, m.start(), m.end(), 'material.named', canonical=key))
            if len(cells) >= 2:
                return cells
    if cells:
        return cells
    for pid, text in paras:
        m = GENERIC_MATERIAL_RX.search(text)
        if m:
            tok = m.group(1).lower()
            return [make_cell(sid, 'material', tok, pid, text, m.start(), m.end(), 'material.generic', canonical=tok)]
    return []


TARGET_FULL = [
    ('methylene blue', 'mb'), ('methylene-blue', 'mb'), ('methyl orange', 'mo'),
    ('rhodamine b', 'rhb'), ('rhodamine-b', 'rhb'), ('rhodamine 6g', 'rh6g'), ('congo red', 'cr'),
    ('malachite green', 'mg'), ('crystal violet', 'cv'), ('methyl violet', 'mv'), ('acid orange 7', 'ao7'),
    ('reactive blue 19', 'rb19'), ('tetracycline', 'tc'), ('ciprofloxacin', 'cipro'),
    ('sulfamethoxazole', 'smx'), ('bisphenol a', 'bpa'), ('4-chlorophenol', '4cp'), ('phenol', 'phenol'),
    ('hexavalent chromium', 'cr6'), ('cr(vi)', 'cr6'), ('pb(ii)', 'pb2'), ('cd(ii)', 'cd2'), ('hg(ii)', 'hg2'),
    ('as(iii)', 'as3'), ('amoxicillin', 'amox'), ('ibuprofen', 'ibu'), ('diclofenac', 'dic'),
    ('nitrate', 'nitrate'), ('phosphate', 'phosphate'),
    ('methyl red', 'mr'), ('brilliant green', 'bg'), ('eosin y', 'eosin_y'), ('sulfadiazine', 'sdz'),
    ('norfloxacin', 'nor'), ('ofloxacin', 'ofl'), ('doxycycline', 'doxy'), ('atrazine', 'atr'),
    ('carbamazepine', 'cbz'), ('2,4-dichlorophenol', '24dcp'),
    ('亚甲基蓝', 'mb'), ('甲基橙', 'mo'), ('罗丹明b', 'rhb'), ('刚果红', 'cr'), ('孔雀石绿', 'mg'),
    ('结晶紫', 'cv'), ('四环素', 'tc'), ('苯酚', 'phenol'), ('六价铬', 'cr6'),
    ('甲基红', 'mr'), ('亮绿', 'bg'), ('磺胺嘧啶', 'sdz'), ('诺氟沙星', 'nor'), ('氧氟沙星', 'ofl'),
    ('多西环素', 'doxy'), ('阿特拉津', 'atr'), ('卡马西平', 'cbz'), ('2,4-二氯酚', '24dcp'),
]
TARGET_ABBR_RX = re.compile(r'(?<![A-Za-z])(MB|MO|RhB|CR|TC|BPA)(?![A-Za-z])')
GENERIC_TARGET_RX = re.compile(
    r'(?:degradation|photodegradation|removal|adsorption|elimination|reduction|oxidation|inactivation|'
    r'decolo(?:u)?rization|discolou?ration)\s+of\s+(?:the\s+)?([A-Za-z][\w-]*(?:\s+[A-Z][\w-]*){0,2})|'
    r'(?:降解|去除|吸附|消除)\s*(?:of\s*)?([\u4e00-\u9fffA-Za-z0-9]{2,10})', re.I)
STOP_TARGET = {'the', 'a', 'an', 'its', 'this', 'that', 'all', 'these', 'those', 'dye', 'dyes', 'pollutant',
               'pollutants', 'contaminant', 'contaminants', 'organic', 'aqueous', 'water', 'wastewater',
               'solution', 'solutions', 'waste', 'target', 'model', 'compound', 'compounds'}


def _extract_target(paras, doc):
    sid = doc['source_document_id']
    found = []
    for pid, text in paras:
        low = text.lower()
        for name, key in TARGET_FULL:
            for m in re.finditer(re.escape(name), low):
                found.append((pid, text, m.start(), m.end(), text[m.start():m.end()], key))
        for m in TARGET_ABBR_RX.finditer(text):
            key = canon_target(m.group(1))
            found.append((pid, text, m.start(), m.end(), m.group(1), key))
    found.sort(key=lambda x: x[2])
    cells, seen = [], set()
    para_order = {pid: i for i, (pid, _) in enumerate(paras)}
    found.sort(key=lambda x: (para_order.get(x[0], 99), x[2]))
    for pid, text, a, b, disp, key in found:
        if key in seen:
            continue
        seen.add(key)
        cells.append(make_cell(sid, 'target', disp, pid, text, a, b, 'target.named', canonical=key))
        if len(cells) >= 2:
            return cells
    if cells:
        return cells
    for pid, text in paras:
        for m in GENERIC_TARGET_RX.finditer(text):
            cap = (m.group(1) or m.group(2) or '').strip()
            if not cap:
                continue
            first = cap.split(' ')[0].lower()
            if first in STOP_TARGET or len(cap) < 2:
                continue
            return [make_cell(sid, 'target', cap, pid, text, m.start(), m.end(), 'target.generic',
                              canonical=canon_target(cap))]
    return []


DATASET_PATTERNS = [
    ('dataset.named', re.compile(r'(?:\bthe\s+)?\b([A-Z][A-Za-z0-9._-]*(?:\s+[A-Z][A-Za-z0-9._-]*){0,3})\s+'
                                 r'(?:dataset|benchmark|corpus|database)\b(?:\s*(?:version|v\.?)\s*(\d+(?:\.\d+)?))?')),
    ('dataset.generic', re.compile(r'\b(dataset|data\s+set|database|benchmark|corpus|cohort)\b'
                                   r'(?:\s*(?:version|v\.?)\s*(\d+(?:\.\d+)?))?', re.I)),
    ('dataset.setting', re.compile(
        r'\b(deionized\s+water|di\s+water|ultrapure\s+water|municipal\s+wastewater|real\s+wastewater|'
        r'real\s+water|synthetic\s+wastewater|synthetic\s+solution|pilot[- ]scale|lab(?:oratory)?[- ]scale|'
        r'field\s+samples?|soil\s+samples?|activated\s+sludge|batch\s+experiments?|batch\s+mode)\b|'
        r'(?:去离子水|超纯水|实际废水|模拟废水|中试)', re.I)),
]


def _extract_dataset(paras, doc):
    sid = doc['source_document_id']
    cands = []
    for pi, (pid, text) in enumerate(paras):
        for ridx, (rule, rx) in enumerate(DATASET_PATTERNS):
            for m in rx.finditer(text):
                raw = m.group(0).strip()
                canon = canon_dataset(raw)
                fam = canon['dataset_family']
                if rule == 'dataset.named':
                    prio = 0
                elif rule == 'dataset.setting':
                    prio = 3 if fam == 'batch' else 1
                else:
                    prio = 2
                cands.append((prio, pi, m.start(), pid, text, m, raw, canon, rule))
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    cells, seen = [], set()
    for prio, pi, pos, pid, text, m, raw, canon, rule in cands:
        fam_key = (canon['dataset_family'], canon['dataset_version'])
        if fam_key in seen:
            continue
        seen.add(fam_key)
        cells.append(make_cell(sid, 'dataset', raw, pid, text, m.start(), m.end(), rule, canonical=canon))
        if len(cells) >= 2:
            break
    return cells


SAMPLE_RULES = [
    ('sample.n', re.compile(r'\b(?:n|N)\s*=\s*(\d[\d,]*)')),
    ('sample.count', re.compile(r'\b(\d[\d,]*)\s+(samples?|patients?|participants?|subjects?|specimens?|replicates?|cycles?|respondents?|sites?|mice|rats)\b', re.I)),
    ('sample.zh', re.compile(r'(\d+)\s*(个样本|例患者|例|次重复|名受试者|只小鼠)')),
]


def _extract_sample_size(paras, doc):
    sid = doc['source_document_id']
    cells, seen = [], set()
    for pid, text in paras:
        for a, b in boundaries(text):
            sent = text[a:b]
            for rule, rx in SAMPLE_RULES:
                for m in rx.finditer(sent):
                    num = m.group(1).replace(',', '')
                    try:
                        val = int(num)
                    except ValueError:
                        continue
                    unit = ''
                    if rule == 'sample.n':
                        um = re.search(r'\b(triplicate|replicates?|samples?|patients?|participants?|subjects?|cycles?)\b', sent, re.I)
                        unit = 'replicates' if um and um.group(1).lower() == 'triplicate' else (um.group(1).lower() if um else 'n')
                    elif rule == 'sample.count':
                        unit = m.group(2).lower()
                    else:
                        unit = m.group(2)
                    key = (val, unit)
                    if key in seen:
                        continue
                    seen.add(key)
                    gs, ge = a + m.start(), a + m.end()
                    cells.append(make_cell(sid, 'sample_size', val, pid, text, gs, ge, rule,
                                           unit=unit, raw_literal=m.group(0).strip()))
                    if len(cells) >= 2:
                        return cells
    return cells


METHOD_PATTERNS = [
    ('sol-gel', r'sol-?gel'), ('hydrothermal', r'hydrothermal'), ('solvothermal', r'solvothermal'),
    ('co-precipitation', r'co-?precipitat\w*'), ('precipitation', r'(?<!co-)\bprecipitat\w*'),
    ('impregnation', r'impregnation|impregnated'), ('calcination', r'calcination|calcined'),
    ('pyrolysis', r'pyrolysis'), ('thermal polymerization', r'thermal\s+polymeri[sz]ation|polymeri[sz]ation'),
    ('electrospinning', r'electrospinning'), ('photodeposition', r'photodeposition'),
    ('CVD', r'chemical\s+vapor\s+deposition|\bCVD\b'), ('ball milling', r'ball[- ]milling'),
    ('microwave', r'microwave'), ('ultrasound', r'ultrasound|ultrasonic'),
    ('batch experiments', r'batch\s+experiments?|batch\s+mode'),
    ('continuous flow', r'continuous[- ]flow|fixed[- ]bed'),
    ('DFT', r'\bDFT\b|density\s+functional'),
    ('randomized controlled trial', r'randomi[sz]ed\s+controlled\s+trial|\bRCT\b'),
    ('meta-analysis', r'meta-?analysis'), ('systematic review', r'systematic\s+review'),
    ('regression', r'\bregression\b'), ('random forest', r'random\s+forest'), ('XGBoost', r'xgboost'),
    ('SVM', r'\bSVM\b|support\s+vector'), ('neural network', r'neural\s+network'),
    ('transformer', r'\btransformer\b'), ('machine learning', r'machine\s+learning'),
    ('commercial reference', r'commercial\s+\w+(?:\s+\w+)?\s+(?:was\s+used|without\s+further)|used\s+without\s+further\s+treatment'),
    ('水热', r'水热'), ('溶胶凝胶', r'溶胶[- ]?凝胶'), ('共沉淀', r'共沉淀'), ('煅烧', r'煅烧'), ('热解', r'热解'),
]
REACTOR_METHODS = {'batch experiments', 'continuous flow'}


def _extract_method(paras, doc):
    sid = doc['source_document_id']
    cells, seen = [], set()
    for pid, text in paras:
        for label, pat in METHOD_PATTERNS:
            key = label.lower()
            if key in seen:
                continue
            m = re.search(pat, text, re.I)
            if not m:
                continue
            seen.add(key)
            cells.append(make_cell(sid, 'method', label, pid, text, m.start(), m.end(),
                                   'method.' + key.replace(' ', '_'), canonical=key))
            if len(cells) >= 3:
                return cells
    return cells
PH_RX = re.compile(r'(?<![A-Za-z])pH\s*(?:value\s*|值\s*)?(?:of|was|were|=|≈|~|:|at|为|是)?\s*(\d+(?:\.\d+)?)', re.I)


def _numval(s):
    v = float(str(s).replace(',', ''))
    return int(v) if v == int(v) else v


def _extract_ph(paras, doc):
    sid = doc['source_document_id']
    cells = []
    for pid, text in paras:
        for m in PH_RX.finditer(text):
            try:
                val = _numval(m.group(1))
            except ValueError:
                continue
            if not (0 <= val <= 14):
                continue
            cells.append(make_cell(sid, 'condition_ph', val, pid, text, m.start(), m.end(), 'condition.ph',
                                   unit='pH', raw_literal=m.group(0).strip()))
            if len(cells) >= 2:
                return cells
    return cells


TEMP_RX = re.compile(r'(-?\d+(?:\.\d+)?)\s*(?P<unit>°\s*C|℃|degrees?\s*C\b|K\b)')
SYNTH_CTX = re.compile(r'\b(?:calcin\w*|anneal\w*|sinter\w*|dried|drying|dry\w*|polymeri[sz]\w*|pyroly\w*|'
                       r'synthes\w*|prepar\w*|deposit\w*|growth)\b|煅烧|合成|聚合', re.I)
REACTION_CTX = re.compile(r'\b(?:reaction|experiment|test|degradation|removal|adsorption|irradiat\w*|photocatal\w*|'
                          r'treatment|measured|carried\s+out|performed|maintained|controlled|conducted)\b|反应|实验|降解|吸附', re.I)


def _extract_temperature(paras, doc):
    sid = doc['source_document_id']
    cells = []
    for pid, text in paras:
        for a, b in boundaries(text):
            sent = text[a:b]
            if SYNTH_CTX.search(sent) and not REACTION_CTX.search(sent):
                continue
            for m in TEMP_RX.finditer(sent):
                unit = re.sub(r'\s+', ' ', m.group('unit')).strip()
                try:
                    val = _numval(m.group(1))
                except ValueError:
                    continue
                cells.append(make_cell(sid, 'condition_temperature', val, pid, text, a + m.start(), a + m.end(),
                                       'condition.temperature', unit=unit, raw_literal=m.group(0).strip()))
                if len(cells) >= 2:
                    return cells
    return cells


TIME_RX = re.compile(r'(\d+(?:\.\d+)?)\s*(?P<unit>min(?:ute)?s?|h|hrs?|hours?|s|secs?|seconds?)\b'
                     r'(?!\s*(?:\^\s*)?[-−⁻^]\s*(?:1|¹))', re.I)
TIME_CTX = re.compile(r'\b(?:degrad\w*|remov\w*|adsorp\w*|irradiat\w*|illuminat\w*|reaction|experiment|contact|'
                      r'equilib\w*|photocatal\w*|treatment|exposed|stirred|incubat\w*|time)\b|光照|反应|降解|吸附|时间', re.I)


def _extract_time(paras, doc):
    sid = doc['source_document_id']
    cells, seen = [], set()
    for pid, text in paras:
        for a, b in boundaries(text):
            sent = text[a:b]
            if not TIME_CTX.search(sent):
                continue
            if SYNTH_CTX.search(sent) and not re.search(r'\b(?:degrad\w*|remov\w*|adsorp\w*|irradiat\w*|photocatal\w*|reaction)\b', sent, re.I):
                continue
            for m in TIME_RX.finditer(sent):
                if re.search(r'\bevery\s*$', sent[max(0, m.start() - 8):m.start()], re.I):
                    continue
                unit = re.sub(r'\s+', ' ', m.group('unit')).strip().lower()
                try:
                    val = _numval(m.group(1))
                except ValueError:
                    continue
                key = (val, unit, pid)
                if key in seen:
                    continue
                seen.add(key)
                cells.append(make_cell(sid, 'condition_time', val, pid, text, a + m.start(), a + m.end(),
                                       'condition.time', unit=unit, raw_literal=m.group(0).strip()))
                if len(cells) >= 3:
                    return cells
    return cells


MASS_UNIT = (r'(?:mg\s*/\s*L|mg\s*[·•∙⋅]\s*L\s*[-−⁻–]\s*1|mg\s*L\s*[-−⁻–]\s*1|mg\s*L\s*[-−⁻–]\s*¹|'
             r'g\s*/\s*L|g\s*[·•∙⋅]\s*L\s*[-−⁻–]\s*1|g\s*L\s*[-−⁻–]\s*1|'
             r'µg\s*/\s*mL|μg\s*/\s*mL|ug\s*/\s*mL|ppm|mM|µM|μM|uM)')
MASS_RX = re.compile(r'(\d+(?:\.\d+)?)\s*(?P<unit>' + MASS_UNIT + r')', re.I)
CAT_WORDS = r'(?:catalyst|adsorbent|photocatalyst|dosage|loading|dose|ZnO|TiO2|g-C3N4|material|P25|投加量|催化剂)'
DOSAGE_PRE = re.compile(r'(?:' + CAT_WORDS + r')\s*(?:dosage|loading|dose|concentration)?\s*(?:of|was|were|=|at|:|为)?\s*$', re.I)
DOSAGE_POST = re.compile(r'^\s*(?:of\s+)?' + CAT_WORDS, re.I)
DOSAGE_EXPLICIT = re.compile(r'(?:' + CAT_WORDS + r')\s*(?:dosage|loading|dose)?\s*(?:of|was|were|=|at|:|为)?\s*'
                             r'(\d+(?:\.\d+)?)\s*(?P<unit>mg\s*/\s*L|mg\s*L\s*[-−⁻]\s*1|g\s*/\s*L|g\s*L\s*[-−⁻]\s*1|mg|g|wt\s*%|%)', re.I)


def _extract_mass(paras, doc):
    sid = doc['source_document_id']
    conc, dose = [], []
    seen = set()
    for pid, text in paras:
        spans = []
        for m in MASS_RX.finditer(text):
            before = text[max(0, m.start() - 45):m.start()]
            after = text[m.end():m.end() + 45]
            is_dose = bool(DOSAGE_PRE.search(before) or DOSAGE_POST.match(after))
            unit = re.sub(r'\s+', ' ', m.group('unit')).strip()
            try:
                val = _numval(m.group(1))
            except ValueError:
                continue
            field = 'condition_dosage' if is_dose else 'condition_concentration'
            rule = 'condition.dosage' if is_dose else 'condition.concentration'
            key = (field, val, unit.lower(), pid, m.start())
            spans.append((m.start(), m.end()))
            if key in seen:
                continue
            seen.add(key)
            cell = make_cell(sid, field, val, pid, text, m.start(), m.end(), rule, unit=unit, raw_literal=m.group(0).strip())
            (dose if is_dose else conc).append(cell)
        for m in DOSAGE_EXPLICIT.finditer(text):
            if any(not (m.end() <= s or m.start() >= e) for s, e in spans):
                continue
            unit = re.sub(r'\s+', ' ', m.group('unit')).strip()
            try:
                val = _numval(m.group(1))
            except ValueError:
                continue
            key = ('condition_dosage', val, unit.lower(), pid, m.start(1))
            if key in seen:
                continue
            seen.add(key)
            dose.append(make_cell(sid, 'condition_dosage', val, pid, text, m.start(1), m.end(), 'condition.dosage',
                                  unit=unit, raw_literal=m.group(0).strip()))
    conc.sort(key=lambda c: c['char_start'])
    dose.sort(key=lambda c: c['char_start'])
    return conc[:3], dose[:3]


ENERGY_CUE = re.compile(r'\b(?:light|lamp|irradiat\w*|UV|visible|solar|sunlight|xenon|Xe\b|LED|halogen|mercury|'
                        r'dark|photo(?:cataly\w*)?)\b|光照|可见光|紫外|氙灯|太阳光|暗反应', re.I)
LAMP_MAP = (('xenon', r'\b(?:xenon|Xe)\b|氙灯'), ('mercury', r'mercury\s+(?:vapor\s+)?lamp|Hg\s+lamp|汞灯'),
            ('halogen', r'halogen|卤素灯'), ('led', r'\bLED\b|发光二极管'),
            ('solar', r'solar|sunlight|simulated\s+sun|太阳光|模拟太阳'),
            ('uv', r'\bUV\b|ultraviolet|紫外'), ('visible', r'\bvisible\b|可见光'))
LAMP_LABEL = {'xenon': 'Xe lamp', 'mercury': 'mercury lamp', 'halogen': 'halogen lamp', 'led': 'LED',
              'solar': 'solar light', 'uv': 'UV', 'visible': 'visible light', 'dark': 'dark'}


def _extract_energy(paras, doc):
    sid = doc['source_document_id']
    cands = []
    for pi, (pid, text) in enumerate(paras):
        for a, b in boundaries(text):
            sent = text[a:b]
            if not ENERGY_CUE.search(sent):
                continue
            if SYNTH_CTX.search(sent) and not re.search(r'\blamp\b|\blight\b|irradiat|UV|visible|sunlight', sent, re.I):
                continue
            lam = None
            for lab, pat in LAMP_MAP:
                if re.search(pat, sent, re.I):
                    lam = lab
                    break
            if lam is None and re.search(r'\bdark\b|暗', sent, re.I):
                lam = 'dark'
            pm = re.search(r'(\d+(?:\.\d+)?)\s*W\b', sent)
            power = _numval(pm.group(1)) if pm else None
            cm = re.search(r'(?:cut-?off(?:\s+filter)?(?:\s+of|=)?|λ\s*>?\s*|>\s*)(\d{3})\s*nm', sent)
            if cm:
                cutoff = int(cm.group(1))
            else:
                cm2 = re.search(r'(\d{3})\s*nm', sent)
                cutoff = int(cm2.group(1)) if cm2 else None
            if lam is None and power is None and cutoff is None:
                continue
            parts = []
            if power is not None:
                parts.append(f'{power:g} W' if isinstance(power, float) else f'{power} W')
            if lam:
                parts.append(LAMP_LABEL[lam])
            if cutoff is not None:
                parts.append(f'cutoff {cutoff} nm')
            display = ' '.join(parts) if parts else sent[:60]
            key = (lam, power, cutoff)
            prio = 0 if (lam and power is not None) else 1
            cands.append((prio, pi, a, key, display, pid, text, a, b))
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    cells, seen = [], set()
    for prio, pi, a, key, display, pid, text, s, e in cands:
        if key in seen:
            continue
        seen.add(key)
        cells.append(make_cell(sid, 'condition_energy', display, pid, text, s, e - 1, 'condition.energy',
                               extra={'energy': {'lamp': key[0], 'power_w': key[1], 'cutoff_nm': key[2]}}))
        if len(cells) >= 2:
            break
    return cells


PERCENT_RX = re.compile(r'(?P<q>≥|<=|≤|>|<|~|≈|about\s+|approximately\s+|up\s+to\s+)?(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>%|percent\b)', re.I)
EFF_CUE = re.compile(r'\b(?:efficiency|removal|degradation|degraded|degrade|decolo(?:u)?r\w*|discolou?r\w*|'
                     r'elimination|minerali[sz]ation|conversion|yield|inhibition)\b|(?:降解率|去除率|降解|去除|矿化率|转化率|产率|吸附率|抑制率)', re.I)
RATE_UNIT = r'(?P<unit>(?:min|h|s)\s*(?:\^\s*)?[-−⁻^]\s*(?:1|¹)|(?:min|h|s)⁻¹|/\s*(?:min|h|s))'
RATE_SCI_RX = re.compile(r'(?P<num>\d+(?:\.\d+)?)\s*[×xX*]\s*10\s*(?:[-−–^]\s*)?\{?\s*(?P<exp>\d+)\s*\}?\s*' + RATE_UNIT, re.I)
RATE_PLAIN_RX = re.compile(r'(?<![A-Za-z])(?:k(?:_?app|_?obs)?\b|rate\s+constant|速率常数)\s*(?:\([^)]{0,30}\)\s*)?'
                           r'(?:k\s*)?(?:of|was|were|=|≈|~|:|about|approximately|为)?\s*(?P<num>\d+(?:\.\d+)?)\s*' + RATE_UNIT, re.I)
RATE_CTX = re.compile(r'\b(?:rate\s+constant|kinetic|pseudo[- ]first[- ]order|apparent)\b|速率常数|k\s*=', re.I)
CAP_RX = re.compile(r'(?:\bq(?:max|e|m)?\b|adsorption\s+capacity|uptake\s+capacity|equilibrium\s+capacity)'
                    r'[^.;\d]{0,25}(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>mg\s*/\s*g|mg\s*g\s*[-−⁻^]?\s*1|mg\s*g⁻¹)', re.I)
EXPLICIT_METRICS = [
    (r'\bphotocatalytic\s+degradation\s+efficiency\b', 'degradation efficiency', 'removal_efficiency', 'degradation'),
    (r'\bdegradation\s+efficiency\b', 'degradation efficiency', 'removal_efficiency', 'degradation'),
    (r'\bdegradation\s+rate\b', 'degradation rate', 'removal_efficiency', 'degradation'),
    (r'\bdegradation\s+percentage\b', 'degradation percentage', 'removal_efficiency', 'degradation'),
    (r'\bremoval\s+efficiency\b', 'removal efficiency', 'removal_efficiency', 'removal'),
    (r'\bremoval\s+rate\b', 'removal rate', 'removal_efficiency', 'removal'),
    (r'\bremoval\s+percentage\b', 'removal percentage', 'removal_efficiency', 'removal'),
    (r'\b(?:decolo(?:u)?ri[sz]ation|discolou?ration)\s+efficiency\b', 'decolorization efficiency', 'removal_efficiency', 'decolorization'),
    (r'\belimination\s+efficiency\b', 'elimination efficiency', 'removal_efficiency', 'elimination'),
    (r'\bTOC\s+removal\b', 'TOC removal', 'mineralization', 'toc_removal'),
    (r'\bCOD\s+removal\b', 'COD removal', 'mineralization', 'cod_removal'),
    (r'\bminerali[sz]ation\b', 'mineralization', 'mineralization', 'mineralization'),
    (r'\bconversion\b', 'conversion', 'conversion', 'conversion'),
    (r'\byield\b', 'yield', 'yield', 'yield'),
]
QUANT_PRIO = {'removal_efficiency': 0, 'mineralization': 1, 'rate_constant': 2, 'adsorption_capacity': 3,
              'conversion': 4, 'yield': 5}


def _metric_from_sentence(sent):
    for pat, label, fam, term in EXPLICIT_METRICS:
        if re.search(pat, sent, re.I):
            return {'metric': label, 'metric_family': fam, 'metric_term': term}
    for word, fam, label, term in (('降解率', 'removal_efficiency', 'degradation efficiency', 'degradation'),
                                    ('降解', 'removal_efficiency', 'degradation efficiency', 'degradation'),
                                    ('去除率', 'removal_efficiency', 'removal efficiency', 'removal'),
                                    ('去除', 'removal_efficiency', 'removal efficiency', 'removal'),
                                    ('脱色', 'removal_efficiency', 'decolorization efficiency', 'decolorization'),
                                    ('矿化', 'mineralization', 'mineralization', 'mineralization'),
                                    ('转化率', 'conversion', 'conversion', 'conversion'),
                                    ('产率', 'yield', 'yield', 'yield'),
                                    ('吸附量', 'adsorption_capacity', 'adsorption capacity', 'adsorption_capacity')):
        if word in sent:
            return {'metric': label, 'metric_family': fam, 'metric_term': term}
    s = sent.lower()
    for word, term in (('degrad', 'degradation'), ('remov', 'removal'), ('decolo', 'decolorization'),
                       ('discolo', 'decolorization'), ('eliminat', 'elimination')):
        if word in s:
            return {'metric': term + ' efficiency', 'metric_family': 'removal_efficiency', 'metric_term': term}
    for word, fam, label in (('minerali', 'mineralization', 'mineralization'), ('inhibit', 'inhibition', 'inhibition'),
                             ('conversion', 'conversion', 'conversion'), ('yield', 'yield', 'yield')):
        if word in s:
            return {'metric': label, 'metric_family': fam, 'metric_term': label}
    return {'metric': 'reported efficiency', 'metric_family': 'reported_efficiency', 'metric_term': 'reported'}


def _rate_metric(sent):
    s = sent.lower()
    if 'pseudo-first-order' in s or 'pseudo first order' in s:
        return 'pseudo-first-order rate constant'
    if 'apparent' in s:
        return 'apparent rate constant'
    return 'rate constant'


def _qualifier(q):
    q = re.sub(r'\s+', ' ', (q or '').strip().lower())
    return {'>=': 'at_least', '≥': 'at_least', '<=': 'at_most', '≤': 'at_most', '>': 'greater_than',
            '<': 'less_than', '~': 'approx', '≈': 'approx', 'about': 'approx', 'approximately': 'approx',
            'up to': 'upper_bound'}.get(q, '')


def _extract_quant(paras, doc):
    sid = doc['source_document_id']
    records = []
    for pid, text in paras:
        for a, b in boundaries(text):
            sent = text[a:b]
            if RATE_CTX.search(sent):
                for m in RATE_SCI_RX.finditer(sent):
                    try:
                        val = _numval(f'{m.group("num")}e-{int(m.group("exp"))}')
                    except ValueError:
                        continue
                    unit = m.group('unit').strip()
                    lit = sent[m.start():m.start('unit')].strip()
                    met = canon_metric(_rate_metric(sent))
                    records.append(make_cell(sid, 'value', val, pid, text, a + m.start(), a + m.end(), 'value.rate_sci',
                                             unit=unit, raw_literal=lit,
                                             extra=dict(met, quant_kind='rate_constant')))
                for m in RATE_PLAIN_RX.finditer(sent):
                    if any(not (m.end() <= sm.start() or m.start() >= sm.end()) for sm in RATE_SCI_RX.finditer(sent)):
                        continue
                    try:
                        val = _numval(m.group('num'))
                    except ValueError:
                        continue
                    unit = re.sub(r'\s+', ' ', m.group('unit')).strip()
                    met = canon_metric(_rate_metric(sent))
                    records.append(make_cell(sid, 'value', val, pid, text, a + m.start(), a + m.end(), 'value.rate_plain',
                                             unit=unit, raw_literal=m.group(0).strip(),
                                             extra=dict(met, quant_kind='rate_constant')))
            if EFF_CUE.search(sent):
                for m in PERCENT_RX.finditer(sent):
                    pre = sent[max(0, m.start() - 32):m.start()]
                    if re.search(r'(?:decreas|drop|declin|loss|fell|reduc)\w*\s*(?:by|of)?\s*$|(?:下降|降低|减少|衰减|损失)[了约]?\s*$', pre, re.I):
                        continue
                    if re.search(r'\b(?:catalyst|adsorbent|dosage|loading)\b', pre, re.I) and not re.search(
                            r'\b(?:efficiency|removal|degradation)\b', pre, re.I):
                        continue
                    try:
                        val = _numval(m.group('num'))
                    except ValueError:
                        continue
                    if val > 100:
                        continue
                    met = _metric_from_sentence(sent)
                    q = _qualifier(m.group('q'))
                    extra = dict(met, quant_kind='efficiency')
                    records.append(make_cell(sid, 'value', val, pid, text, a + m.start(), a + m.end(), 'value.percent',
                                             unit='%', raw_literal=m.group(0).strip(), qualifier=q, extra=extra))
            for m in CAP_RX.finditer(sent):
                try:
                    val = _numval(m.group('num'))
                except ValueError:
                    continue
                records.append(make_cell(sid, 'value', val, pid, text, a + m.start(), a + m.end(), 'value.capacity',
                                         unit=re.sub(r'\s+', ' ', m.group('unit')).strip(), raw_literal=m.group(0).strip(),
                                         extra={'metric': 'adsorption capacity', 'metric_family': 'adsorption_capacity',
                                                'metric_term': 'adsorption_capacity', 'quant_kind': 'capacity'}))
    # dedupe
    out, seen = [], set()
    for c in records:
        key = (c.get('metric_family'), c['value'], c.get('unit'), c['paragraph_id'], c['char_start'])
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def _extract_metric(paras, doc, primary):
    sid = doc['source_document_id']
    if primary:
        c = {k: primary[k] for k in ('paragraph_id', 'quote', 'char_start', 'char_end')}
        c.update({'source_document_id': sid, 'field': 'metric', 'value': primary.get('metric'),
                  'extraction_method': 'rule', 'rule_id': 'metric.from_value',
                  'canonical': {'metric': primary.get('metric'), 'metric_family': primary.get('metric_family'),
                                'metric_term': primary.get('metric_term')}})
        return [c]
    for pid, text in paras:
        for pat, label, fam, term in EXPLICIT_METRICS:
            m = re.search(pat, text, re.I)
            if m:
                return [make_cell(sid, 'metric', label, pid, text, m.start(), m.end(), 'metric.phrase',
                                  canonical={'metric': label, 'metric_family': fam, 'metric_term': term})]
    return []


BASELINE_PATTERNS = [
    ('baseline.compared', re.compile(
        r'(?:compared\s+(?:with|to)|relative\s+to|versus|\bvs\.?|against|\bthan)\s+(?:that\s+of\s+|those\s+of\s+)?'
        r'(?:a\s+|an\s+|the\s+)?(?:commercial\s+)?([A-Z][A-Za-z0-9-]*(?:\s+[A-Z0-9][A-Za-z0-9-]*){0,3})')),
    ('baseline.control', re.compile(
        r'\b(?:blank\s+control|dark\s+control|control\s+group|no\s+catalyst|without\s+catalyst|dark\s+adsorption)\b')),
    ('baseline.outperform', re.compile(r'\boutperform(?:ing|ed|s)?\s+(?:the\s+)?([A-Za-z][\w-]*(?:\s+[A-Za-z][\w-]*){0,2})')),
    ('baseline.reference', re.compile(
        r'(?:reference|benchmark|control)\s+(?:catalyst|material|photocatalyst|adsorbent)\s*(?:was|is)?\s*'
        r'(?:commercial\s+)?([A-Z][A-Za-z0-9-]*(?:\s+[A-Z0-9][A-Za-z0-9-]*){0,2})')),
    ('baseline.zh', re.compile(r'(?:与|相比于|相对于)\s*([一-鿿A-Za-z0-9]{2,12})\s*(?:相比|比较)')),
]


def _extract_baseline(paras, doc):
    sid = doc['source_document_id']
    cands = []
    for pi, (pid, text) in enumerate(paras):
        for prio, (rule, rx) in enumerate(BASELINE_PATTERNS):
            for m in rx.finditer(text):
                raw = (m.group(1) if m.groups() else m.group(0)).strip(' ,.;:')
                if not raw or len(raw) < 2:
                    continue
                canon = canon_baseline(raw)
                if not canon:
                    continue
                cands.append((prio, pi, m.start(), pid, text, m, raw, canon, rule))
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    cells, seen = [], set()
    for prio, pi, pos, pid, text, m, raw, canon, rule in cands:
        if canon in seen:
            continue
        seen.add(canon)
        cells.append(make_cell(sid, 'baseline', raw, pid, text, m.start(), m.end(), rule, canonical=canon))
        if len(cells) >= 2:
            break
    return cells


CUR_RX = re.compile(r'(?:(?P<cur1>\$|US\$|USD|RMB|CNY|EUR|€|¥)\s*(?P<num1>\d+(?:[.,]\d+)*))|'
                    r'(?:(?P<num2>\d+(?:\.\d+)?)\s*(?P<cur2>USD|US\s+dollars?|RMB|CNY|yuan|元|EUR|dollars?))', re.I)
COST_CUE = re.compile(r'\b(?:cost|costs|costing|price|budget|expensive|cheap|low-cost|affordab\w+|economic|'
                      r'per\s+batch|per\s+gram|per\s+kg)\b|成本|费用|价格|预算', re.I)


def _cur_norm(c):
    c = re.sub(r'\s+', ' ', (c or '').strip().lower())
    if c in ('$', 'us$', 'usd', 'us dollar', 'us dollars', 'dollar', 'dollars'):
        return 'USD'
    if c in ('rmb', 'cny', 'yuan', '元', '¥'):
        return 'CNY'
    if c in ('eur', '€'):
        return 'EUR'
    return c.upper()


def _extract_budget(paras, doc):
    sid = doc['source_document_id']
    nums, quals = [], []
    for pid, text in paras:
        for a, b in boundaries(text):
            sent = text[a:b]
            if not COST_CUE.search(sent):
                continue
            found = False
            for m in CUR_RX.finditer(sent):
                if m.group('num1'):
                    num_raw, cur = m.group('num1'), _cur_norm(m.group('cur1'))
                else:
                    num_raw, cur = m.group('num2'), _cur_norm(m.group('cur2'))
                num_raw = num_raw.replace(',', '') if ',' in num_raw and re.search(r',\d{3}\b', num_raw) else num_raw.replace(',', '.')
                try:
                    val = _numval(num_raw)
                except ValueError:
                    continue
                found = True
                nums.append(make_cell(sid, 'budget', val, pid, text, a + m.start(), a + m.end(), 'budget.amount',
                                      unit=cur, raw_literal=m.group(0).strip()))
            if not found:
                quals.append(make_cell(sid, 'budget', sent.strip()[:200], pid, text, a, b - 1, 'budget.qualitative'))
    cells, seen = [], set()
    for c in nums + quals:
        key = (c['value'], c.get('unit'), c['paragraph_id'])
        if key in seen:
            continue
        seen.add(key)
        cells.append(c)
        if len(cells) >= 2:
            break
    return cells


CONC_CUE = re.compile(
    r'\b(?:in\s+conclusion|conclusions?|we\s+conclude|results?\s+(?:show|showed|indicate|indicated|demonstrate|demonstrated|'
    r'reveal|revealed|suggest|suggested)|findings?\s+(?:show|indicate|suggest|demonstrate)|overall|in\s+summary|'
    r'this\s+(?:study|work|paper)\s+(?:shows|demonstrates|confirms)|these\s+results?\s+(?:show|indicate|demonstrate|suggest)|'
    r'confirm(?:s|ing)?\s+that)\b|表明|结果表明|说明|结论|综上|总之|由此可见', re.I)
POS_RX = re.compile(
    r'\b(?:effective(?:ly)?|efficient(?:ly)?|excellent|remarkable|promising|superior|outperform\w*|'
    r'significantly\s+higher|higher\s+than|greater\s+than|\bbest\b|optimal|enhanc\w+|improv\w+|increas\w+|'
    r'high(?:ly)?\s+(?:effective|efficient|removal|degradation|activity|efficiency)|successful(?:ly)?|'
    r'strong\s+(?:activity|performance))\b|有效|高效|优异|显著提高|增强|优于|最佳|良好|出色|突出|高活性', re.I)
NEG_RX = re.compile(
    r'\b(?:insufficient|ineffective|inefficient|poor(?:ly)?|unsatisfactory|limited\s+(?:efficiency|performance|activity|applicability)|'
    r'inferior|worse|much\s+lower|only\s+\d|failed\s+to|not\s+effective|not\s+suitable|unsuitable|negligible|'
    r'inhibit\w*|suppress\w*|(?:lower|decreas\w+|reduc\w+)\s+(?:efficiency|performance|activity|removal|degradation|yield|rate|conversion|capacity|uptake)|'
    r'(?:significantly|markedly|much|considerably)\s+(?:lower|decreas\w+|reduc\w+))\b|不足|较差|不适用|显著降低|抑制|效果有限|'
    r'仅为\s*\d|只有\s*\d|偏低|不理想|不适合|难以|不及', re.I)
NEU_RX = re.compile(r'\b(?:no\s+(?:significant\s+)?(?:difference|effect|change)|no\s+improvement|similar(?:ly)?|'
                    r'comparable\s+(?:to|performance)|unchanged)\b|无显著差异|相当', re.I)
STRONG_RX = re.compile(r'\b(?:significantly|markedly|substantially|dramatically|greatly|considerably|superior|outperform\w*|'
                       r'excellent|remarkable|\bbest\b|optimal|only\s+\d+(?:\.\d+)?\s*%|insufficient|ineffective|failed|negligible)\b|显著|明显|优异|'
                       r'仅为|只有|大幅|极高', re.I)
WEAK_RX = re.compile(r'\b(?:may|might|could|possibly|slightly|marginally|partially|tends?\s+to|seems?\s+to|appears?\s+to)\b|可能|略微|似乎', re.I)


def classify_direction(sent):
    neu = len(NEU_RX.findall(sent))
    clean = NEU_RX.sub(' ', sent)
    pos = len(POS_RX.findall(clean))
    neg = len(NEG_RX.findall(clean))
    if pos > neg:
        pol = 'positive'
    elif neg > pos:
        pol = 'negative'
    elif pos and neg:
        pol = 'mixed'
    elif neu:
        pol = 'neutral'
    else:
        pol = 'unstated'
    if STRONG_RX.search(sent):
        strength = 'strong'
    elif WEAK_RX.search(sent):
        strength = 'weak'
    else:
        strength = 'moderate'
    return pol, strength


def _score_sentence(pi, n_par, sent):
    score = 0
    if CONC_CUE.search(sent):
        score += 5
    if POS_RX.search(sent) or NEG_RX.search(sent) or NEU_RX.search(sent):
        score += 2
    if re.search(r'\bshow|indicate|demonstrat|reveal|suggest|confirm|conclude|found\b|表明|说明|证实', sent, re.I):
        score += 1
    if re.search(r'limitation|drawback|future\s+work|further\s+(?:work|studies)|remains?\s+(?:unclear|challenging)|有待|局限', sent, re.I):
        score -= 4
    if re.search(r'\b(?:herein|were\s+prepared|were\s+synthesi[sz]ed|synthesi[sz]ed\s+by|synthesis\s+of|characteri[sz]ed\s+by)\b', sent, re.I):
        score -= 3
    if pi == n_par - 1:
        score += 1
    if pi == 0:
        score += 1
    return score


def _extract_conclusion(paras, doc):
    sid = doc['source_document_id']
    best = None
    n = len(paras)
    for pi, (pid, text) in enumerate(paras):
        for a, b in boundaries(text):
            sent = text[a:b]
            sc = _score_sentence(pi, n, sent)
            if sc <= 0:
                continue
            key = (sc, pi, -a)
            if best is None or key > best[0]:
                best = (key, pi, pid, text, a, b, sent)
    if best is None or best[0][0] < 4:
        return [], []
    _, pi, pid, text, a, b, sent = best
    pol, strength = classify_direction(sent)
    findings = make_cell(sid, 'findings', sent.strip(), pid, text, a, b - 1, 'conclusion.findings')
    direction = make_cell(sid, 'direction', f'{pol}:{strength}', pid, text, a, b - 1, 'conclusion.direction',
                          canonical=pol, extra={'polarity': pol, 'strength': strength})
    return [findings], [direction]


LIM_EXPLICIT = re.compile(
    r'\b(?:limitations?|drawback|shortcoming|future\s+work|further\s+(?:work|studies|research)\s+(?:is|are)?\s*(?:needed|required)|'
    r'remains?\s+(?:unclear|challenging|limited)|not\s+yet\s+demonstrated|scale-?up\s+has\s+not|requires?\s+(?:acidic|harsh))\b|'
    r'局限|不足|有待|缺点|局限性|较差|稳定性差|循环稳定性', re.I)
LIM_SOFT = re.compile(r'\b(?:however|cost(?:ly)?|expensive|reusability|long-term\s+stability)\b|然而|较差|循环稳定性', re.I)


def _extract_limitations(paras, doc):
    sid = doc['source_document_id']
    cands = []
    for pi, (pid, text) in enumerate(paras):
        for a, b in boundaries(text):
            sent = text[a:b]
            if LIM_EXPLICIT.search(sent):
                prio = 0
            elif LIM_SOFT.search(sent):
                prio = 1
            else:
                continue
            if POS_RX.search(sent) and not LIM_EXPLICIT.search(sent):
                continue
            cands.append((prio, pi, a, pid, text, a, b, sent))
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    cells, seen = [], set()
    for prio, pi, pos, pid, text, a, b, sent in cands:
        key = sent.strip().lower()[:80]
        if key in seen:
            continue
        seen.add(key)
        cells.append(make_cell(sid, 'limitations', sent.strip()[:240], pid, text, a, b - 1, 'limitation.cue'))
        if len(cells) >= 2:
            break
    return cells


def _dedupe(cells):
    out, seen = [], set()
    for c in cells:
        key = (repr(c.get('value')), c.get('paragraph_id'), c.get('char_start'))
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def extract_doc(doc):
    paragraphs = [(p['paragraph_id'], p['text']) for p in doc.get('paragraphs', [])]
    cells = {k: [] for k in FIELD_KEYS}
    if not paragraphs:
        return {'cells': cells, 'notes': ['no_paragraphs']}
    cells['question'] = _extract_question(paragraphs, doc)
    cells['task'] = _extract_task(paragraphs, doc)
    cells['material'] = _extract_material(paragraphs, doc)
    cells['target'] = _extract_target(paragraphs, doc)
    cells['dataset'] = _extract_dataset(paragraphs, doc)
    cells['sample_size'] = _extract_sample_size(paragraphs, doc)
    cells['method'] = _extract_method(paragraphs, doc)
    cells['condition_ph'] = _extract_ph(paragraphs, doc)
    cells['condition_temperature'] = _extract_temperature(paragraphs, doc)
    cells['condition_time'] = _extract_time(paragraphs, doc)
    conc, dose = _extract_mass(paragraphs, doc)
    cells['condition_concentration'] = conc
    cells['condition_dosage'] = dose
    cells['condition_energy'] = _extract_energy(paragraphs, doc)
    quant = _extract_quant(paragraphs, doc)
    order = {pid: i for i, (pid, _) in enumerate(paragraphs)}
    quant.sort(key=lambda c: (QUANT_PRIO.get(c.get('metric_family'), 9), order.get(c['paragraph_id'], 99), c['char_start']))
    cells['value'] = quant[:6]
    cells['metric'] = _extract_metric(paragraphs, doc, quant[0] if quant else None)
    cells['baseline'] = _extract_baseline(paragraphs, doc)
    cells['budget'] = _extract_budget(paragraphs, doc)
    findings, direction = _extract_conclusion(paragraphs, doc)
    cells['findings'] = findings
    cells['direction'] = direction
    cells['limitations'] = _extract_limitations(paragraphs, doc)
    for k in list(cells):
        cells[k] = _dedupe(cells[k])
    return {'cells': cells, 'notes': []}


def extract_dynamic_field(paragraphs, doc, field_name):
    clean = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', field_name)
    clean = re.sub(r'[_\-]+', ' ', clean)
    words = re.findall(r'[A-Za-z\u4e00-\u9fff]{2,}|\d+', clean)
    tokens = [w.lower() for w in words]
    if not tokens:
        return None
    phrase = ' '.join(tokens)
    for pid, text in paragraphs:
        for a, b in boundaries(text):
            sent = text[a:b]
            low = sent.lower()
            if phrase in low or all(t in low for t in tokens):
                return make_cell(doc['source_document_id'], field_name, sent.strip(), pid, text, a, b - 1, 'dynamic.keyword')
    return None
