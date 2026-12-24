#!/usr/bin/env python3
'''review-methods: deterministic evidence-bound methods & statistics audit.

Subcommands: inspect, run, verify, demo, selftest.
Pure Python 3.10+ standard library; offline; deterministic; UTF-8.
'''
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import msstats as ms

VERSION = '1.4.0'
TEXT_EXT = {'.md', '.txt', '.tex', '.csv', '.tsv', '.json', '.rtf', '.text'}
PDF_EXT = {'.pdf'}
TEXT_KEYS = {'manuscript', 'text', 'paper', 'article', 'content', 'material', 'materials',
             'document', 'full_text', 'manuscript_text', 'body', 'source_text', 'study_text',
             'fulltext', 'paper_text', 'article_text', 'manuscript_content', 'body_text',
             'document_text', 'markdown', 'plain_text', 'transcript'}
FILE_KEYS = {'files', 'file', 'path', 'paths', 'attachments', 'inputs', 'resources',
             'supplements', 'supplement_files', 'input_files'}
ID_KEYS = ('case_id', 'caseid', 'task_id', 'taskid')
MAX_TEXT_BYTES = 400000
SEV_ORDER = {'critical': 0, 'major': 1, 'minor': 2, 'info': 3}
KINDS = ('fact_error', 'insufficient_evidence', 'reporting_norm', 'suggestion')
SEVS = ('critical', 'major', 'minor', 'info')
STATUSES = ('pass', 'issues_found', 'to_review', 'partial')
FACETS = ('design', 'variables', 'statistics', 'sample_size', 'reporting',
          'fact_check', 'citation_support', 'argumentation', 'norms')
FACET_FACE = {
    'design': '研究设计', 'variables': '变量定义', 'statistics': '统计方法',
    'sample_size': '样本量', 'reporting': '结果报告', 'fact_check': '事实核验',
    'citation_support': '引用支持', 'argumentation': '论证链', 'norms': '学术规范',
}
FACET_FACE2 = {
    'design': '方法设计', 'variables': '方法设计', 'statistics': '统计报告',
    'sample_size': '统计报告', 'reporting': '统计报告', 'fact_check': '事实核验',
    'citation_support': '引用支持', 'argumentation': '论证链', 'norms': '学术规范',
}


def _safe_name(p):
    name = Path(str(p).replace('\\', '/')).name
    return name or 'material'


def _read_text_file(path, limit=MAX_TEXT_BYTES * 2):
    try:
        data = Path(path).read_bytes()[:limit]
    except OSError:
        return None
    if b'\x00' in data[:4000]:
        return None
    for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'latin-1'):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def _pdf_to_text(pdf_path):
    exe = shutil.which('pdftotext')
    if not exe:
        return None
    try:
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / 'out.txt'
            subprocess.run([exe, '-layout', str(pdf_path), str(out)], check=False,
                           capture_output=True, timeout=90)
            if out.is_file():
                txt = _read_text_file(out)
                if txt and txt.strip():
                    return txt
    except Exception:
        return None
    return None


def _walk_case(obj, prefix, texts, refs, ids, depth=0):
    if depth > 7:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            path = (prefix + '.' + str(k)).lstrip('.')
            if kl in ID_KEYS and isinstance(v, (str, int)) and 'case_id' not in ids:
                ids['case_id'] = str(v)
                ids['field'] = path
            if kl in TEXT_KEYS and isinstance(v, str):
                if len(v.strip()) >= 20:
                    texts.append({'source': path, 'text': v})
                else:
                    refs.append(v)
            elif kl in FILE_KEYS or kl.endswith('_file') or kl.endswith('_files') or kl.endswith('_path'):
                refs.append(v)
            elif isinstance(v, (dict, list)):
                _walk_case(v, path, texts, refs, ids, depth + 1)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _walk_case(v, '%s[%d]' % (prefix, i), texts, refs, ids, depth + 1)


def _collect_refs(refs):
    out = []

    def add(ref, depth=0):
        if depth > 4 or ref is None:
            return
        if isinstance(ref, str):
            if 0 < len(ref) <= 300:
                out.append(ref)
        elif isinstance(ref, dict):
            hit = False
            for k in ('path', 'file', 'name', 'href', 'source'):
                if isinstance(ref.get(k), str) and ref.get(k).strip():
                    add(ref[k], depth + 1)
                    hit = True
                    break
            if not hit:
                for k in ('content', 'text'):
                    if isinstance(ref.get(k), str) and len(ref[k].strip()) >= 20:
                        add('inline:' + str(ref.get('id') or 'material'), depth + 1)
                        return
        elif isinstance(ref, list):
            for v in ref:
                add(v, depth + 1)

    for r in refs:
        add(r)
    return out


def load_corpus(case_path, overrides=()):
    case_path = Path(case_path)
    if not case_path.is_file():
        raise SystemExit('case file not found: %s' % case_path.name)
    try:
        case = json.loads(case_path.read_text('utf-8-sig'))
    except Exception as exc:
        raise SystemExit('cannot parse case JSON %s: %s' % (case_path.name, exc))
    base = case_path.parent
    texts, refs_raw, ids = [], [], {}
    _walk_case(case, '', texts, refs_raw, ids)
    docs, unresolved, seen = [], [], set()

    def push(source, text):
        norm = re.sub(r'\s+', ' ', text).strip()
        if len(norm) < 20 or norm in seen:
            return
        seen.add(norm)
        docs.append({'source': source, 'text': text})

    for p in overrides:
        p = Path(p)
        txt = _read_text_file(p)
        if txt is None:
            raise SystemExit('cannot read text override: %s' % p.name)
        push('text:' + p.name, txt)
    for item in texts:
        push('case:' + item['source'], item['text'])
    for ref in _collect_refs(refs_raw):
        if ref.startswith('inline:'):
            continue
        rel = Path(ref.replace('\\', '/'))
        cand = rel if rel.is_absolute() else (base / rel)
        name = _safe_name(ref)
        if not cand.is_file():
            hits = sorted(h for h in base.rglob(name) if h.is_file()) if base.is_dir() else []
            cand = hits[0] if hits else None
        if cand is None:
            unresolved.append({'ref': name, 'reason': 'file not found next to case input'})
            continue
        ext = cand.suffix.lower()
        if ext in TEXT_EXT and cand.stat().st_size <= MAX_TEXT_BYTES * 2:
            txt = _read_text_file(cand)
            if txt is not None:
                push('file:' + name, txt)
            else:
                unresolved.append({'ref': name, 'reason': 'attachment not decodable as text'})
        elif ext in PDF_EXT:
            txt = _pdf_to_text(cand)
            if not txt:
                for alt in ('.txt', '.md'):
                    sib = cand.with_suffix(alt)
                    if sib.is_file() and _read_text_file(sib):
                        txt = _read_text_file(sib)
                        break
            if txt:
                push('file:' + name, txt)
            else:
                unresolved.append({'ref': name, 'reason': 'pdf text layer not extracted; run pdftotext or OCR and pass --text'})
        else:
            unresolved.append({'ref': name, 'reason': 'unsupported or binary attachment'})
    for doc in docs:
        doc['lines'] = doc['text'].splitlines()
    case_id = ids.get('case_id')
    if not case_id and isinstance(case, dict):
        for k in ('id', 'uid', 'slug'):
            if isinstance(case.get(k), (str, int)):
                case_id = str(case[k])
                ids['field'] = k
                break
    return {'case': case, 'case_id': case_id or case_path.stem, 'case_id_field': ids.get('field'),
            'docs': docs, 'unresolved': unresolved, 'case_name': case_path.name}


HEAD_RE = re.compile(
    r'^\s{0,3}(?:#{1,6}\s*)?(?:\*\*)?'
    r'(?:(?:\d+(?:\.\d+)*[\.\)、]|\d+(?:\.\d+)*|[IVX]+[\.\)、])\s*)?'
    r'(Abstract|Summary|Introduction|Background|'
    r'(?:[A-Za-z]+\s+){0,2}and\s+Methods?|Methods?|Methodology|'
    r'Study [Dd]esign|Research [Dd]esign|Trial [Dd]esign|'
    r'Design,\s*[Ss]etting(?:,?\s+and\s+Participants?)?|Design and (?:[Ss]etting|Participants?)|'
    r'Study [Pp]opulation|Participants|Sample [Ss]ize|'
    r'Statistical [Aa]nalysis|Statistics|Data [Cc]ollection|'
    r'Results?|Findings|Discussion|Conclusions?|Limitations|'
    r'Declarations|Ethics|Ethical approval|Ethical statement|Acknowledg(?:e)?ments?|Funding|Consent for publication|'
    r'References|Bibliography|Reference list|Works cited|Literature cited|'
    r'摘要|引言|前言|(?:[^\s。.]{0,8})(?:与|和)方法|研究方法|方法|结果|讨论|结论|局限性|参考文献)(?![A-Za-z])', re.I)


def canon_section(raw):
    r = raw.strip().lower()
    if r.startswith(('abstract', 'summary')) or r == '摘要':
        return 'abstract'
    if r.startswith(('intro', 'backg')) or r in ('引言', '前言'):
        return 'introduction'
    if ('method' in r
            or r.startswith(('material', 'study design', 'research design', 'trial design',
                             'study population', 'participant', 'statistical', 'statistic',
                             'sample size', 'data collection', 'patients and', 'patient and',
                             'subjects and', 'subject and', 'design,', 'design and'))
            or '方法' in r):
        return 'methods'
    if r.startswith(('result', 'finding')) or r == '结果':
        return 'results'
    if r.startswith('discussion') or r == '讨论':
        return 'discussion'
    if r.startswith('conclusion') or r == '结论':
        return 'conclusion'
    if r.startswith('limitation') or r == '局限性':
        return 'limitations'
    if r.startswith(('reference', 'bibliograph', 'works cited', 'literature cited')) or r == '参考文献':
        return 'references'
    return 'other'


def map_sections(doc):
    """Return per-line section names and heading list."""
    out, headings, cur = [], [], 'body'
    for i, line in enumerate(doc['lines']):
        s = line.strip()
        is_head = False
        m = HEAD_RE.match(s)
        if m:
            plain = re.sub(r'^[#*>\s]+', '', s)
            if s.startswith('#') or (len(s) <= 64 and not s.endswith(('.', '。'))):
                is_head = True
        if is_head:
            cur = canon_section(m.group(1))
            headings.append({'line': i + 1, 'section': cur, 'text': s[:120]})
        out.append(cur)
    return out, headings


BOUNDARY_RE = re.compile(r'[;；。]\s*|(?<=[.!?])\s+(?=[A-Z0-9(\[\u4e00-\u9fff\u03c7])')


def split_segments(line):
    out, start = [], 0
    for m in BOUNDARY_RE.finditer(line):
        if m.start() > start:
            out.append((start, m.start()))
        start = m.end()
    if start < len(line):
        out.append((start, len(line)))
    return [(a, b) for a, b in out if line[a:b].strip()]


def build_units(corpus):
    """Flatten corpus into lines, segments and paragraphs with section + offsets."""
    lines, segments, paragraphs = [], [], []
    for d_i, doc in enumerate(corpus['docs']):
        secs, headings = map_sections(doc)
        doc['sections'] = headings
        doc['line_sections'] = secs
        for l_i, line in enumerate(doc['lines']):
            lines.append({'doc': d_i, 'source': doc['source'], 'line': l_i + 1,
                          'section': secs[l_i], 'text': line})
            for a, b in split_segments(line):
                segments.append({'doc': d_i, 'source': doc['source'], 'line': l_i + 1,
                                 'section': secs[l_i], 'start': a, 'end': b, 'text': line[a:b]})
        para, p_start = [], None
        for l_i, line in enumerate(doc['lines']):
            if not line.strip():
                if para:
                    paragraphs.append({'doc': d_i, 'source': doc['source'], 'start_line': p_start,
                                       'end_line': l_i, 'section': secs[p_start - 1],
                                       'text': ' '.join(para)})
                    para, p_start = [], None
                continue
            if p_start is None:
                p_start = l_i + 1
            para.append(line.strip())
        if para:
            paragraphs.append({'doc': d_i, 'source': doc['source'], 'start_line': p_start,
                               'end_line': len(doc['lines']), 'section': secs[p_start - 1],
                               'text': ' '.join(para)})
    return {'lines': lines, 'segments': segments, 'paragraphs': paragraphs}


P_RE = re.compile(r'(?<![A-Za-z])[Pp](?:\s*-?\s*value)?\s*(=|==|<|>|≤|≥|<=|>=)\s*(0?[.,]\d+|1(?:[.,]\d+)?|0)(?![0-9])')
T_RE = re.compile(r'(?<![A-Za-z])t\s*(?:\(\s*(?:df\s*=\s*)?(\d+(?:\.\d+)?)\s*\))?\s*=\s*(-?\d+(?:\.\d+)?)(?![\w.])')
F_RE = re.compile(r'(?<![A-Za-z])F\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)\s*=\s*([0-9]+(?:\.[0-9]+)?)')
F_ALT = re.compile(r'(?<![A-Za-z])F\s*=\s*([0-9]+(?:\.[0-9]+)?)\s*[,;]\s*df\s*=\s*(\d+)\s*,\s*(\d+)')
CHI_RE = re.compile(r'(?:χ\s*2|χ²|χ\^2|chi-?\s*square(?:d)?|chi2|X\s*2|X²)\s*(?:\(\s*(?:df\s*=\s*)?(\d+)[^)]{0,24}\)\s*)?\s*(?:=|:)?\s*([0-9]+(?:\.[0-9]+)?)(?![\w.])')
Z_RE = re.compile(r'(?<![A-Za-z])[zZ]\s*=\s*(-?[0-9]+(?:\.[0-9]+)?)(?![\w.])')
R_RE = re.compile(r'(?<![A-Za-z])r\s*(?:\(\s*(\d+)\s*\))?\s*=\s*(-?0?\.\d+)(?![\w.])')
CI_RE = re.compile(r'(?:(\d{2})\s*%\s*)?(?:CI|confidence interval)\s*(?:=|:|,)?\s*[\(\[]?\s*(-?\d+(?:\.\d+)?)\s*(?:,|;|\bto\b|至|–|—|~)\s*(-?\d+(?:\.\d+)?)', re.I)
N_RE = re.compile(r'(?<![A-Za-z0-9])([Nn])\s*=\s*(\d[\d,]*)')
PCT_RE1 = re.compile(r'(\d[\d,]*)\s*(?:of|/)\s*(\d[\d,]*)\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)')
PCT_RE2 = re.compile(r'(\d+(?:\.\d+)?)\s*%\s*\(\s*(\d[\d,]*)\s*(?:/|of)\s*(\d[\d,]*)\s*\)')
MEANSD_RE = re.compile(r'(-?\d+(?:\.\d+)?)\s*(?:±|\+/-|\+-)\s*(\d+(?:\.\d+)?)\s*(?:[^\w\n]{0,6}n\s*=\s*(\d[\d,]*))?')
GROUP_PAIR_RE = re.compile(r'(\d+)\s*(?:and|vs\.?|versus|与|和)\s*(\d+)\s*(?:participants|patients|subjects|women|men|infants|children|adults|controls|cases|individuals|participants|受试者|患者|参与者)')
PER_GROUP_RE = re.compile(r'(\d+)\s*(?:participants|patients|subjects|women|men|controls|cases|individuals)?\s*(?:in|per)\s+(?:each\s+)?(?:group|arm|treatment|condition|组)')

KW = {
    'randomized': r'\brandomi[sz]ed\b|\brandomly (?:assigned|allocated)\b|\bRCT\b|随机(?:分组|分配)',
    'observational': r'\bobservational\b|\bcohort\b|cross-?sectional|case-?control|retrospective|registry|survey|队列研究|横断面|病例对照|回顾性',
    'paired': r'\bpaired\b|repeated[- ]measures|pre-?post|crossover|cross-over|within-?subject|matched pairs|自身对照|配对',
    'paired_analysis': r'paired\s+t-?tests?|paired\s+comparison|mixed[- ]effects?|random[- ]intercepts?|generalized estimating|\bGEE\b|repeated[- ]measures (?:anova|models?|regression)|配对t检验|混合效应',
    'control': r'\bcontrols?\b|\bcontrolled\b|\bcomparator\b|comparison group|placebo|usual care|standard care|wait-?list|sham|compared (?:with|to)|\bversus\b|\bvs\.?\b|two (?:groups|arms)|three (?:groups|arms)|对照|安慰剂|比较组|两组|三组',
    'power': r'\bpower\b|\bpowered\b|a priori sample|g\*power|required sample|sample[- ]size[^.]{0,40}(?:calculat|estimat|comput|determin|justif|based)|to detect (?:a|an) (?:difference|effect|hazard|risk)|\b(?:participants|patients|subjects|sample)\b[^.]{0,40}\b(?:were|was)\s+(?:required|needed)\b|把握度|检验效能|样本量(?:估算|计算|估计)',
    'posthoc_power': r'post[- ]hoc power|observed power|事后(?:检验)?效能',
    'missing_data': r'\bmissing\b|imput|complete[- ]case|intention[- ]to[- ]treat|\bITT\b|per[- ]protocol|dropout|drop[- ]out|attrition|lost to follow|缺失|插补',
    'multiplicity': r'bonferroni|holm|tukey|scheff|dunnett|benjamini|hochberg|false discovery|\bFDR\b|multiple compar|multiple test|multiplicity|corrected for|校正|多重比较',
    'effect_size': r'effect size|cohen|hedges|odds ratio|hazard ratio|risk ratio|rate ratio|relative risk|prevalence ratio|mean difference|risk difference|between[- ]group difference|standardized mean difference|regression coefficient|coefficient|eta squared|R2|R²|AUC|(?-i:\b(?:OR|aOR|HR|aHR|RR|aRR|IRR|SMD|PR)\b)|β|效应量',
    'primary_outcome': r'primary (?:outcome|endpoint|end[ -]?point|efficacy|safety|objective|aim|hypothesis)|primary\b[^.]{0,20}(?:outcome|endpoint|objective|aim)|main (?:outcome|endpoint|end[ -]?point)|主要(?:结局|终点|指标)|首要(?:结局|终点)',
    'dichotomize': r'dichotomi|dichotom|median split|cut-?off|cutoff|tertiles?|quartiles?|二分类|切点|中位数(?:分|切)',
    'rationale_cut': r'predefined|pre-specified|prespecified|established|standard|validated|clinical(?:ly)? (?:defined|relevant)|previous(?:ly)?|literature|guideline|recommend|consensus|criteria|既定|预设|公认|文献|指南|共识',
    'significant_word': r'\bsignificant(?:ly)?\b|显著',
    'nosig_proof': r'(?:no|not|non|neither)\s+(?:statistically\s+)?significan(?:t|tly)[^.;]{0,70}?(?:prov(?:es?|en|ing)|confirm(?:s|ed|ing)?|demonstrat(?:es?|ed|ing)?|establish(?:es|ed|ing)?|indicat(?:es?|ed|ing)?|show(?:s|ed|ing)?)\s+(?:that\s+)?(?:[\w-]+(?:\s+[\w-]+){0,4}\s+)?(?:no\s+(?:true\s+)?(?:difference|effect|association|relationship|benefit|impact)|(?:the\s+)?absence\s+of\s+(?:an?\s+)?(?:effect|difference|association)|equivalen(?:ce|t)|(?:are|were|is|was)\s+(?:equivalent|equally effective|the same)|(?:had|has|have)\s+no\s+(?:effect|benefit|impact))|(?:proves?|demonstrates?|confirms?|establishes?)\s+(?:that\s+)?(?:there\s+(?:is|was)\s+)?no\s+(?:difference|effect|association)|absence of evidence|无显著差异[^。]{0,25}(?:证明|说明|表明)(?:两组)?(?:无|没有)(?:差异|效果)',
    'trend_sig': r'trend toward(?:s)? significan|marginally significant|borderline significant|approached significance|边缘显著|趋于显著',
    'causal': r'\bcaus(?:e|es|ed|al|ally)\b|led to|resulted in|attributable to|导致|引起|造成|因果',
    'citation_inline': r'\[\d+(?:[,–-]\s*\d+)*\]|(?<![A-Za-z0-9)²³])\(\s*\d{1,3}(?:\s*[,;–-]\s*\d{1,3})*\s*\)|\([A-Z][A-Za-z-]+(?:\s+et al\.?)?,?\s+(?:19|20)\d{2}[a-z]?\)|\b[A-Z][A-Za-z-]+(?:\s+(?:and|&)\s+[A-Z][A-Za-z-]+)?(?:\s+et al\.?)?\s*\((?:19|20)\d{2}[a-z]?\)|（\d+(?:[,，–-]\s*\d+)*）',
    'ethics': r'\bethic|review board|\bIRB\b|informed consent|\bconsent\b|Helsinki|伦理|知情同意|机构审查|审查委员会|\bexempt(?:ion)?\b|\bwaiv(?:er|ed)\b|de-?identified|publicly available (?:data|dataset|database)',
    'review_or_sim': r'systematic review|meta-?analys|scoping review|narrative review|umbrella review|simulation study|simulated data|系统综述|荟萃分析|Meta分析|模拟研究',
    'review_article': r'(?:this|our|present|current)\s+(?:systematic\s+review|meta-?analys[ie]s|scoping\s+review|narrative\s+review|umbrella\s+review)|we\s+(?:systematic(?:ally)?\s+)?(?:searched|screened)\b|we\s+pooled\s+(?:\d+|the|all|these|those)\s+(?:studies|trials|estimates|results)|we\s+(?:conducted|performed|undertook)\s+(?:a\s+|this\s+)?(?:systematic\s+review|meta-?analys[ie]s|scoping\s+review|umbrella\s+review)|(?:systematic\s+review|meta-?analys[ie]s)(?:\s+and\s+meta-?analys[ie]s)?\s+(?:was|were)\s+(?:conducted|performed|undertaken)|本(?:系统综述|荟萃分析|Meta分析)|本文(?:系统综述|荟萃分析)',
    'trend_claim': r'\b(?:prove[sd]?|definitive(?:ly)?|established fact|首次|填补空白|确凿)\b',
    'unit_kg': r'\d+(?:\.\d+)?\s*(?:kg|kilograms?)\b',
    'unit_lb': r'\d+(?:\.\d+)?\s*(?:lb|lbs|pounds?)\b',
    'unit_cm': r'\d+(?:\.\d+)?\s*(?:cm|centimet(?:er|re)s?)\b',
    'unit_in': r'\d+(?:\.\d+)?\s*(?:inch(?:es)?|in\.)\b',
    'unit_mmol': r'\d+(?:\.\d+)?\s*mmol/L',
    'unit_mgdl': r'\d+(?:\.\d+)?\s*mg/dL',
}

DESIGN_SECTIONS = ('abstract', 'methods', 'body', 'other')
KW_SCOPE = {
    'randomized': DESIGN_SECTIONS, 'paired': DESIGN_SECTIONS, 'paired_analysis': DESIGN_SECTIONS,
    'observational': DESIGN_SECTIONS, 'control': DESIGN_SECTIONS, 'power': DESIGN_SECTIONS,
    'posthoc_power': DESIGN_SECTIONS, 'primary_outcome': DESIGN_SECTIONS,
    'dichotomize': DESIGN_SECTIONS,
    'missing_data': DESIGN_SECTIONS + ('results',),
    'multiplicity': DESIGN_SECTIONS + ('results',),
    'ethics': DESIGN_SECTIONS + ('results',),
}


def quote_of(seg, a, b, corpus, pad=100):
    line = corpus['docs'][seg['doc']]['lines'][seg['line'] - 1]
    s = max(0, seg['start'] + a - pad)
    e = min(len(line), seg['start'] + b + pad)
    hit_a, hit_b = seg['start'] + a, seg['start'] + b
    if s > 0 and line[s - 1].isalnum() and line[s].isalnum():
        sp = line.find(' ', s, hit_a)
        if sp != -1:
            s = sp + 1
    if e < len(line) and line[e - 1].isalnum() and line[e].isalnum():
        sp = line.rfind(' ', hit_b, e)
        if sp != -1:
            e = sp
    return line[s:e].strip()


def extract_facts(corpus):
    units = build_units(corpus)
    facts = {'tests': [], 'pvals': [], 'cis': [], 'ns': [], 'pcts': [], 'meansd': [],
             'kw': {}, 'headings': {}, 'segments': units['segments'], 'units': units,
             'docs': corpus['docs']}
    kw_hits = {}
    for doc in corpus['docs']:
        for h in doc.get('sections', []):
            facts['headings'].setdefault(h['section'], {'source': doc['source'], 'line': h['line'], 'text': h['text']})
    for si, seg in enumerate(units['segments']):
        text = seg['text']
        base = {'doc': seg['doc'], 'source': seg['source'], 'line': seg['line'],
                'section': seg['section'], 'seg': si}
        seg_line = corpus['docs'][seg['doc']]['lines'][seg['line'] - 1]
        ref_like = seg['section'] == 'references' or bool(re.match(r'^\s*\[\d+\]\s+\S', seg_line))
        for name, pat in KW.items():
            if ref_like or (name in KW_SCOPE and seg['section'] not in KW_SCOPE[name]):
                continue
            m = re.search(pat, text, re.I)
            if m and name not in kw_hits:
                kw_hits[name] = dict(base, start=m.start(), end=m.end(),
                                     quote=quote_of(seg, m.start(), m.end(), corpus))
        for m in P_RE.finditer(text):
            try:
                val = float(m.group(2).replace(',', '.'))
            except ValueError:
                continue
            facts['pvals'].append(dict(base, start=m.start(), end=m.end(), op=m.group(1),
                                       value=val, raw=m.group(0).strip(),
                                       quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in T_RE.finditer(text):
            df, stat = m.group(1), float(m.group(2))
            if df is None and (abs(stat) > 50 or not re.search(r't-?test|\bdf\b|[Pp]\s*[=<>]', text)):
                continue
            if df is None:
                md = re.search(r'\bdf\s*=\s*(\d+(?:\.\d+)?)', text[m.end(): m.end() + 40])
                if md:
                    df = md.group(1)
            facts['tests'].append(dict(base, kind='t', stat=stat, df1=float(df) if df else None,
                                       df2=None, raw=m.group(0).strip(), start=m.start(), end=m.end(),
                                       quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in F_RE.finditer(text):
            facts['tests'].append(dict(base, kind='F', stat=float(m.group(3)), df1=float(m.group(1)),
                                       df2=float(m.group(2)), raw=m.group(0).strip(), start=m.start(),
                                       end=m.end(), quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in F_ALT.finditer(text):
            facts['tests'].append(dict(base, kind='F', stat=float(m.group(1)), df1=float(m.group(2)),
                                       df2=float(m.group(3)), raw=m.group(0).strip(), start=m.start(),
                                       end=m.end(), quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in CHI_RE.finditer(text):
            df = m.group(1)
            if df is None:
                md = re.search(r'df\s*=\s*(\d+)', text[m.end(): m.end() + 40])
                if md:
                    df = md.group(1)
            facts['tests'].append(dict(base, kind='chi2', stat=float(m.group(2)),
                                       df1=float(df) if df else None, df2=None,
                                       raw=m.group(0).strip(), start=m.start(), end=m.end(),
                                       quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in Z_RE.finditer(text):
            if not re.search(r'test|score|\bOR\b|\bHR\b|\bRR\b|CI|confidence|[Pp]\s*[=<>]', text):
                continue
            facts['tests'].append(dict(base, kind='z', stat=float(m.group(1)), df1=None, df2=None,
                                       raw=m.group(0).strip(), start=m.start(), end=m.end(),
                                       quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in R_RE.finditer(text):
            if m.group(1) is None and not re.search(r'correlat|associat|[Pp]\s*[=<>]|CI\b', text, re.I):
                continue
            facts['tests'].append(dict(base, kind='r', stat=float(m.group(2)),
                                       df1=float(m.group(1)) if m.group(1) else None, df2=None,
                                       raw=m.group(0).strip(), start=m.start(), end=m.end(),
                                       quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in CI_RE.finditer(text):
            level = int(m.group(1)) if m.group(1) else None
            lo, hi = float(m.group(2)), float(m.group(3))
            est = None
            pre = text[max(0, m.start() - 30): m.start()]
            me = re.search(r'(-?\d+(?:\.\d+)?)\s*[\w%]{0,8}\s*[;,(]?\s*(?:(\d{2})\s*%\s*)?$', pre)
            if me:
                cand = float(me.group(1))
                if cand not in (level, 95, 99, 90) and abs(cand) < 10000:
                    est = cand
            facts['cis'].append(dict(base, start=m.start(), end=m.end(), level=level, lo=lo, hi=hi,
                                     est=est, raw=m.group(0).strip(),
                                     quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in N_RE.finditer(text):
            facts['ns'].append(dict(base, start=m.start(), end=m.end(), label=m.group(1),
                                    value=int(m.group(2).replace(',', '')), raw=m.group(0).strip()))
        for m in PCT_RE1.finditer(text):
            facts['pcts'].append(dict(base, start=m.start(), end=m.end(), num=int(m.group(1).replace(',', '')),
                                      den=int(m.group(2).replace(',', '')), pct=float(m.group(3)), raw=m.group(0).strip(),
                                      quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in PCT_RE2.finditer(text):
            facts['pcts'].append(dict(base, start=m.start(), end=m.end(), num=int(m.group(2).replace(',', '')),
                                      den=int(m.group(3).replace(',', '')), pct=float(m.group(1)), raw=m.group(0).strip(),
                                      quote=quote_of(seg, m.start(), m.end(), corpus)))
        for m in MEANSD_RE.finditer(text):
            facts['meansd'].append(dict(base, start=m.start(), end=m.end(), m=float(m.group(1)),
                                        sd=float(m.group(2)),
                                        n=int(m.group(3).replace(',', '')) if m.group(3) else None,
                                        raw=m.group(0).strip(),
                                        quote=quote_of(seg, m.start(), m.end(), corpus)))
    if 'review_article' not in kw_hits:
        for doc in corpus['docs'][:1]:
            first = next((l.strip() for l in doc['lines'] if l.strip()), '')
            if first and not HEAD_RE.match(first):
                m = re.search(r'systematic\s+review|meta-?analys|scoping\s+review|narrative\s+review|umbrella\s+review|系统综述|荟萃分析|Meta分析', first, re.I)
                if m:
                    kw_hits['review_article'] = {'doc': 0, 'source': doc['source'], 'line': 1, 'section': 'other',
                                                 'seg': -1, 'start': m.start(), 'end': m.end(), 'quote': first[:160]}
    facts['kw'] = kw_hits
    return facts


def _loc(item):
    return {'source': item['source'], 'section': item['section'], 'line': item['line'],
            'quote': item['quote']}


def _abs(facts, item):
    return facts['segments'][item['seg']]['start'] + item['start']


def _mk(rule, facet, kind, severity, confidence, item, evidence, revision, title):
    return {'rule': rule, 'facet': facet, 'kind': kind, 'severity': severity,
            'confidence': confidence, 'title': title, 'location': _loc(item),
            'evidence': evidence, 'revision': revision}


def _line_loc(corpus, doc_i, line_no, limit=240):
    doc = corpus['docs'][doc_i]
    line = doc['lines'][line_no - 1]
    return {'source': doc['source'], 'section': doc['line_sections'][line_no - 1],
            'line': line_no, 'quote': line.strip()[:limit]}


def _heading_loc(corpus, facts, section='methods'):
    h = facts['headings'].get(section)
    if h:
        return {'source': h['source'], 'section': section, 'line': h['line'], 'quote': h['text'][:160]}
    for doc in corpus['docs']:
        for i, line in enumerate(doc['lines']):
            if line.strip():
                return {'source': doc['source'], 'section': doc['line_sections'][i],
                        'line': i + 1, 'quote': line.strip()[:200]}
    return {'source': 'input', 'section': 'body', 'line': 0, 'quote': ''}


def _group_ns(facts, item):
    seg = facts['segments'][item['seg']]['text']
    m = GROUP_PAIR_RE.search(seg)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = PER_GROUP_RE.search(seg)
    if m:
        g = int(m.group(1))
        return g, g
    m = re.search(r'n\s*=\s*(\d+)\s*(?:in|per)\s*(?:each\s+)?(?:group|arm)', seg)
    if m:
        g = int(m.group(1))
        return g, g
    return None


def _compare_p(t, p, p_calc, df_used, out):
    op, rep = p['op'], p['value']
    loc = _loc(t)
    ev = 'reported %s with %s; recomputed p = %.3g%s%s' % (
        t['raw'], p['raw'], p_calc, (' (df=%g)' % df_used) if df_used else '',
        ' [one-sided]' if t.get('one_sided') else '')
    if rep <= 0:
        return
    if op in ('=', '=='):
        flips = (rep < 0.05) != (p_calc < 0.05)
        ratio = max(rep / p_calc, p_calc / rep) if p_calc > 0 else 1e9
        if flips and abs(rep - p_calc) > 0.015:
            out.append(_mk('F03', 'fact_check', 'fact_error', 'critical', 'high', t,
                           ev + '; significance at 0.05 differs between reported and recomputed p',
                           'Recompute the test from the raw data and correct the reported statistic, df or p value; the significance conclusion changes.',
                           'Reported p (%s) contradicts statistic %s' % (p['raw'], t['raw'])))
        elif ratio > 2.5 and abs(rep - p_calc) > 0.02:
            out.append(_mk('F03', 'fact_check', 'fact_error', 'major', 'high', t,
                           ev + '; reported p differs from recomputed p beyond rounding tolerance',
                           'Verify the test statistic, degrees of freedom and p value against the analysis output and correct the inconsistent number.',
                           'Reported p (%s) inconsistent with statistic %s' % (p['raw'], t['raw'])))
    elif op in ('<', '<=', '≤'):
        if p_calc > rep * 1.0001 + 1e-12 and abs(p_calc - rep) > 0.001:
            out.append(_mk('F04', 'fact_check', 'fact_error', 'major', 'high', t,
                           ev + '; recomputed p exceeds the reported upper bound',
                           'Report the exact p value from the analysis; the stated inequality is contradicted by the test statistic.',
                           'p bound %s contradicted by recomputed p' % p['raw']))
    elif op in ('>', '>='):
        if p_calc < rep * 0.9999 and abs(p_calc - rep) > 0.001:
            out.append(_mk('F04', 'fact_check', 'fact_error', 'major', 'high', t,
                           ev + '; recomputed p is below the reported lower bound',
                           'Report the exact p value from the analysis; the stated inequality is contradicted by the test statistic.',
                           'p bound %s contradicted by recomputed p' % p['raw']))


def _check_p_values(facts, out):
    for p in facts['pvals']:
        if p['value'] > 1.0 or (p['op'] in ('>', '>=') and p['value'] < 0):
            out.append(_mk('F02', 'fact_check', 'fact_error', 'major', 'high', p,
                           'recorded p value is outside [0, 1]: %s' % p['raw'],
                           'Correct the p value.', 'Impossible p value'))
        elif p['op'] in ('=', '==') and p['value'] <= 0:
            out.append(_mk('F01', 'reporting', 'reporting_norm', 'minor', 'high', p,
                           'p value recorded as %s' % p['raw'],
                           'Report p < 0.001 instead of p = 0.000 (or give more decimal places only if software supports precision).',
                           'p value reported as zero'))


def _check_stat_p(facts, out):
    tests, pvals = facts['tests'], facts['pvals']
    used = set()
    for t in tests:
        best = None
        for pi, p in enumerate(pvals):
            if pi in used or p['doc'] != t['doc'] or p['line'] != t['line'] or p['value'] > 1.0:
                continue
            gap = _abs(facts, p) - _abs(facts, t)
            if -5 <= gap <= 180 and (best is None or gap < best[0]):
                best = (gap, pi)
        if best is None:
            line_txt = facts['docs'][t['doc']]['lines'][t['line'] - 1].rstrip()
            if line_txt and line_txt[-1] not in '.。;；!?':
                if not any(x['doc'] == t['doc'] and x['line'] == t['line'] + 1 for x in tests):
                    for pi, p in enumerate(pvals):
                        if pi in used or p['doc'] != t['doc'] or p['line'] != t['line'] + 1 or p['value'] > 1.0:
                            continue
                        pseg = facts['segments'][p['seg']]
                        if pseg['section'] == 'references':
                            continue
                        pos = pseg['start'] + p['start']
                        if pos > 60:
                            continue
                        nxt = facts['docs'][p['doc']]['lines'][p['line'] - 1]
                        if re.search(r'[.!?;。]', nxt[:pos]):
                            continue
                        if best is None or pos < best[0]:
                            best = (pos, pi)
        if best is None:
            continue
        pi = best[1]
        used.add(pi)
        p = pvals[pi]
        p['paired_with_test'] = True
        p_calc, df_used = None, None
        if t['kind'] == 't' and t['df1']:
            p_calc, df_used = ms.t_two_sided_p(t['stat'], t['df1']), t['df1']
        elif t['kind'] == 't' and not t['df1']:
            g = _group_ns(facts, t)
            seg_t = facts['segments'][t['seg']]['text']
            if g and not re.search(KW['paired'], seg_t, re.I):
                df_try = g[0] + g[1] - 2
                if df_try >= 1:
                    p_calc, df_used = ms.t_two_sided_p(t['stat'], df_try), df_try
        elif t['kind'] == 'chi2' and t['df1']:
            p_calc, df_used = ms.chi2_upper_p(abs(t['stat']), t['df1']), t['df1']
        elif t['kind'] == 'F' and t['df1'] and t['df2']:
            p_calc = ms.f_upper_p(t['stat'], t['df1'], t['df2'])
        elif t['kind'] == 'z':
            p_calc = ms.z_two_sided_p(t['stat'])
        elif t['kind'] == 'r' and t['df1']:
            p_calc = ms.r_two_sided_p(t['stat'], t['df1'])
        if p_calc is None:
            continue
        if t['kind'] in ('t', 'z') and re.search(r'one[- ]sided|one[- ]tailed|单侧', facts['segments'][t['seg']]['text'], re.I):
            p_calc, t['one_sided'] = p_calc / 2.0, True
        t['p_calc'], t['p_rep'], t['p_op'] = p_calc, p['value'], p['op']
        _compare_p(t, p, p_calc, df_used, out)


def _check_df(facts, out):
    for t in facts['tests']:
        if t['kind'] != 't' or not t['df1'] or abs(t['df1'] - round(t['df1'])) > 1e-9:
            continue
        seg = facts['segments'][t['seg']]['text']
        if re.search(r'welch|satterthwaite|unequal varianc|one[- ]sample|单样本', seg, re.I):
            continue
        g = _group_ns(facts, t)
        expect = None
        basis = ''
        if re.search(r'paired|pre-?post|配对|自身对照', seg, re.I):
            mp = re.search(r'(\d+)\s*(?:matched\s+)?pairs?\b|(\d+)\s*对', seg, re.I)
            if mp:
                npairs = mp.group(1) or mp.group(2)
                expect = int(npairs) - 1
                basis = 'paired design with %s pairs' % npairs
            else:
                mn = re.search(r'(\d+)\s*(?:participants|patients|subjects|受试者)', seg)
                if mn and not re.search(r'matched\s+pairs?|匹配', seg, re.I):
                    expect = int(mn.group(1)) - 1
                    basis = 'paired design with N=%s' % mn.group(1)
        if expect is None and g and not re.search(KW['paired'], seg, re.I):
            expect = g[0] + g[1] - 2
            basis = 'two independent groups n=%d and n=%d' % g
        if expect is not None and abs(t['df1'] - expect) >= 1:
            out.append(_mk('F05', 'statistics', 'fact_error', 'major', 'medium', t,
                           'reported df=%g but %s implies df=%g' % (t['df1'], basis, expect),
                           'Check the degrees of freedom implied by the stated group sizes and test type, and correct either df or n.',
                           'df inconsistent with reported group sizes'))


_RATIO_MEASURE_RE = re.compile(
    r'(?-i:\b(?:a?OR|a?HR|a?RR|a?IRR|IRR|PR)\b)|\b(?:odds ratio|hazard ratio|risk ratio|rate ratio|relative risk|prevalence ratio|incidence rate ratio)\b',
    re.I)
_LINEAR_MEASURE_RE = re.compile(
    r'\b(?:mean difference|risk difference|difference|change|beta|β|coefficient|slope|score|points?|percent(?:age)?|proportion|rate difference|mmHg)\b',
    re.I)


def _ci_is_ratio_scale(pre):
    rm, lm = None, None
    for m in _RATIO_MEASURE_RE.finditer(pre):
        rm = m
    if rm is None:
        return False
    for m in _LINEAR_MEASURE_RE.finditer(pre):
        lm = m
    return lm is None or rm.start() > lm.start()


def _check_cis(facts, out):
    for ci in facts['cis']:
        if ci['lo'] >= ci['hi']:
            out.append(_mk('F06', 'fact_check', 'fact_error', 'major', 'high', ci,
                           'confidence interval bounds are not ordered: %s' % ci['raw'],
                           'Correct the lower and upper limits of the interval.',
                           'Confidence interval bounds reversed or equal'))
            continue
        est = ci.get('est')
        if est is None:
            continue
        seg = facts['segments'][ci['seg']]['text']
        pre = seg[:ci['start']]
        if re.search(r'[Nn]\s*=\s*\d+(?:\.\d+)?\s*[;,(]?\s*(?:\d{2}\s*%\s*)?$', pre):
            ci['est'] = None
            continue
        if re.search(r'%[^0-9%]{0,6}$', pre) and not re.search(
                r'difference|change|reduction|increase|decrease|coefficient|beta|β|effect', pre[-90:], re.I):
            continue
        if abs(est - ci['lo']) < 1e-9 or abs(est - ci['hi']) < 1e-9:
            continue
        if _ci_is_ratio_scale(pre) and ci['lo'] > 0 and ci['hi'] > 0 and est > 0:
            mid = math.sqrt(ci['lo'] * ci['hi'])
            hw = 0.5 * math.log(ci['hi'] / ci['lo'])
            tol = max(0.06, 0.15 * hw)
            if abs(math.log(est / mid)) > tol:
                out.append(_mk('F06', 'fact_check', 'fact_error', 'major', 'medium', ci,
                               'point estimate %g is not centred in %s on the log scale (geometric midpoint %.3g)' % (est, ci['raw'], mid),
                               'Verify whether the point estimate and the confidence interval come from the same model; correct the mismatched value.',
                               'Estimate inconsistent with confidence interval'))
            continue
        mid, hw = ms.ci_mid_halfwidth(ci['lo'], ci['hi'])
        tol = max(0.06, 0.15 * hw)
        if abs(mid - est) > tol:
            out.append(_mk('F06', 'fact_check', 'fact_error', 'major', 'medium', ci,
                           'point estimate %g is not centred in %s (midpoint %.3g, half-width %.3g)' % (est, ci['raw'], mid, hw),
                           'Verify whether the point estimate and the confidence interval come from the same model; correct the mismatched value.',
                           'Estimate inconsistent with confidence interval'))


_EFFECT_CI_RE = re.compile(
    r'(?-i:\b(?:a?OR|a?HR|a?RR|a?IRR|PR)\b)|\b(?:odds ratio|hazard ratio|risk ratio|rate ratio|relative risk|'
    r'prevalence ratio|incidence rate ratio|mean difference|risk difference|difference|change|reduction|'
    r'increase|decrease|effect|coefficient|contrast|slope|ratio)\b|β', re.I)


def _check_ci_vs_p(facts, out):
    by_seg = {}
    for ci in facts['cis']:
        by_seg.setdefault(ci['seg'], []).append(ci)
    for p in facts['pvals']:
        if p['value'] <= 0:
            continue
        eq = p['op'] in ('=', '==')
        lt = p['op'] == '<' and p['value'] <= 0.04
        if not (eq or lt):
            continue
        cis = by_seg.get(p['seg'])
        if not cis:
            continue
        seg = facts['segments'][p['seg']]['text']
        if any(c['level'] and c['level'] != 95 for c in cis):
            continue
        ci = min(cis, key=lambda c: abs(_abs(facts, p) - _abs(facts, c)))
        clause = re.split(r'[;,]|\band\b', seg[max(0, ci['start'] - 110): ci['start']])[-1]
        if not _EFFECT_CI_RE.search(clause):
            continue
        ratio_scale = _ci_is_ratio_scale(clause)
        null = 1.0 if ratio_scale else 0.0
        excludes = ci['lo'] > null or ci['hi'] < null
        sig = p['value'] < 0.05
        if (excludes and eq and p['value'] > 0.06) or ((not excludes) and p['value'] < 0.04):
            out.append(_mk('F07', 'fact_check', 'fact_error', 'critical', 'medium', p,
                           '%s %s the null value %g while %s %s 0.05 in the same sentence'
                           % (ci['raw'], 'excludes' if excludes else 'includes', null, p['raw'],
                              '<' if sig else '>'),
                           'Recheck the analysis output: the confidence interval and the p value disagree about the null hypothesis; report values from the same model.',
                           'Confidence interval and p value disagree'))


def _check_significant_words(facts, out):
    by_seg = {}
    for p in facts['pvals']:
        by_seg.setdefault(p['seg'], []).append(p)
    for si, seg in enumerate(facts['segments']):
        ps = by_seg.get(si)
        if not ps:
            continue
        text = seg['text']
        clean = re.sub(r'clinically significant(?:ly)?|\bsignificant (?:risk|other|amount|adverse|safety|comorbid|medical)\b'
                       r'|\b(?:detect|detecting|detected|show|finding|find|demonstrate|identify)\s+(?:a\s+|an\s+|any\s+)?(?:[\w-]+\s+){0,2}significant(?:ly)?\b',
                       ' ', text, flags=re.I)
        nosig = re.search(r'\b(?:no|not|non|neither)\s+(?:statistically\s+)?significant(?:ly)?\b|\bnot significantly\b|\bnon[- ]?significant\b|无显著|未见显著|无明显|没有显著|无统计学(?:意义|差异)', clean, re.I)
        residual = clean
        if nosig:
            residual = clean[:nosig.start()] + ' ' + clean[nosig.end():]
        pos = re.search(r'\bsignificant(?:ly)?\b|显著', residual, re.I)
        if nosig and not pos:
            polarity = -1
        elif pos and not nosig:
            polarity = 1
        else:
            continue
        for p in ps:
            if p['op'] not in ('=', '==') or p['value'] <= 0:
                continue
            if polarity == 1 and p['value'] > 0.05:
                out.append(_mk('F32', 'fact_check', 'fact_error', 'major', 'high', p,
                               'sentence calls the result significant but reports %s' % p['raw'],
                               'Align the wording with the reported p value and pre-specified alpha; describe the finding as non-significant or report the correct p value.',
                               'Significance wording contradicts reported p'))
            if polarity == -1 and p['value'] < 0.05:
                out.append(_mk('F32', 'fact_check', 'fact_error', 'major', 'high', p,
                               'sentence states no significant difference but reports %s' % p['raw'],
                               'Align the wording with the reported p value and pre-specified alpha.',
                               'Significance wording contradicts reported p'))
            break


def _check_percentages(facts, out):
    for item in facts['pcts']:
        if item['den'] <= 0:
            continue
        if item['num'] > item['den']:
            out.append(_mk('F08', 'fact_check', 'fact_error', 'major', 'high', item,
                           'numerator exceeds denominator in %s' % item['raw'],
                           'Correct the count or percentage.', 'Count exceeds total'))
            continue
        expected = 100.0 * item['num'] / item['den']
        tol = 0.55 if abs(item['pct'] - round(item['pct'])) < 1e-9 else 0.12
        if abs(expected - item['pct']) > tol:
            out.append(_mk('F08', 'fact_check', 'fact_error', 'major', 'high', item,
                           'reported %s; %d/%d = %.1f%%' % (item['raw'], item['num'], item['den'], expected),
                           'Recompute the percentage from the event count and group size and correct the reported value.',
                           'Percentage does not match numerator/denominator'))


def _check_flow(facts, corpus, out):
    enroll_re = re.compile(r'(\d[\d,]*)\s*(?:participants|patients|subjects|women|men|individuals|adults|children)?\s*(?:were\s+|was\s+)?(?:randomi[sz]ed|enrolled|recruited|assessed for eligibility)', re.I)
    analyzed_re = re.compile(r'(\d[\d,]*)\s*(?:participants|patients|subjects)?\s*(?:were\s+|was\s+)?(?:included in the (?:final )?analysis|analy[sz]ed|completed(?: the study| follow-?up)?|retained)', re.I)
    lost_re = re.compile(r'(\d[\d,]*)\s*(?:participants|patients|subjects)?\s*(?:were\s+|was\s+)?(?:lost to follow-?up|dropped out|withdr[ae]w|excluded|missing)', re.I)
    for para in facts['units']['paragraphs']:
        text = para['text']
        if re.search(r'\bof (?:whom|which|these)\b|\bincluding\b|其中', text, re.I):
            continue
        mes, mas, mls = list(enroll_re.finditer(text)), list(analyzed_re.finditer(text)), list(lost_re.finditer(text))
        if not (mes and mas and mls):
            continue
        prior = [m for m in mes if m.start() < mas[0].start()]
        me = prior[-1] if prior else mes[0]
        n_enr = int(me.group(1).replace(',', ''))
        n_ana = int(mas[0].group(1).replace(',', ''))
        losts = [int(m.group(1).replace(',', '')) for m in mls]
        total_lost = sum(losts)
        loss_txt = ' + '.join(str(v) for v in losts)
        if n_ana > n_enr or any(v > n_enr for v in losts):
            detail = 'participant flow reports %d enrolled/randomised, %d analysed/completed and losses %s; a component exceeds the enrolled total' % (n_enr, n_ana, loss_txt)
        elif n_ana == n_enr or n_ana + total_lost == n_enr:
            continue
        elif n_ana + total_lost < n_enr:
            detail = 'participant flow reports %d enrolled/randomised, %d analysed/completed and losses %s (%d); %d + %d = %d < %d' % (n_enr, n_ana, loss_txt, total_lost, n_ana, total_lost, n_ana + total_lost, n_enr)
        else:
            continue
        loc = _line_loc(corpus, para['doc'], para['start_line'])
        seg_item = {'source': loc['source'], 'section': loc['section'], 'line': loc['line'], 'quote': loc['quote']}
        out.append(_mk('F09', 'sample_size', 'fact_error', 'major', 'medium', seg_item, detail,
                       'Reconcile the participant flow numbers so that analysed + excluded/lost equals the number enrolled/randomised (or explain the difference).',
                       'Participant flow arithmetic does not add up'))


def _check_meansd_t(facts, out):
    for para in facts['units']['paragraphs']:
        if re.search(KW['paired'], para['text'], re.I) or re.search(KW['paired_analysis'], para['text'], re.I):
            continue
        msd = [m for m in facts['meansd'] if m['doc'] == para['doc']
               and para['start_line'] <= m['line'] <= para['end_line'] and m['n']]
        if len(msd) < 2:
            continue
        ts = [t for t in facts['tests'] if t['kind'] == 't' and t['doc'] == para['doc']
              and para['start_line'] <= t['line'] <= para['end_line']]
        if not ts:
            continue
        a = b = t = None
        for i in range(len(msd) - 1):
            ca, cb = msd[i], msd[i + 1]
            if cb['line'] - ca['line'] > 1:
                continue
            follow = [x for x in ts if 0 <= x['line'] - cb['line'] <= 1
                      and (x['line'] > cb['line'] or _abs(facts, x) >= _abs(facts, cb))]
            if follow:
                a, b, t = ca, cb, follow[0]
                break
        if t is None:
            continue
        t_calc, df_calc = ms.welch_t(a['m'], a['sd'], a['n'], b['m'], b['sd'], b['n'])
        if t_calc is None:
            continue
        diff = abs(abs(t_calc) - abs(t['stat']))
        rel = diff / max(abs(t['stat']), 1e-9)
        if rel > 0.25 and diff > 0.2:
            out.append(_mk('F10', 'fact_check', 'fact_error', 'major', 'medium', t,
                           'from %g±%g (n=%d) vs %g±%g (n=%d), Welch t = %.2f (df≈%.1f) but %s is reported'
                           % (a['m'], a['sd'], a['n'], b['m'], b['sd'], b['n'], t_calc, df_calc or 0, t['raw']),
                           'Recompute the group comparison from the reported summary statistics and raw data; check group means, SDs, n and the reported test statistic.',
                           'Reported t inconsistent with group means and SDs'))


def _check_abstract_n(facts, out):
    after_re = re.compile(r'^\s*(?:were\s+|was\s+|who\s+(?:were|was)\s+)?(randomi[sz]ed|enrolled|recruited|assigned|allocated|analy[sz]ed|completed)\b', re.I)
    before_re = re.compile(r'(randomi[sz]ed|enrolled|recruited|assigned|allocated|analy[sz]ed)\s+(?:a total of\s+|totally?\s+)?$', re.I)
    noun_re = re.compile(r'(\d[\d,]*)\s*(?:participants|patients|subjects|women|men|individuals|adults|children|受试者|患者|参与者)', re.I)

    def classify(text, m):
        ma = after_re.match(text[m.end(): m.end() + 30])
        verb = ma.group(1).lower() if ma else ''
        if not verb:
            mb = before_re.search(text[max(0, m.start() - 30):m.start()])
            verb = mb.group(1).lower() if mb else ''
        if not verb:
            return None
        if verb.startswith(('randomi', 'enroll', 'enrol', 'recruit', 'assign', 'allocat')):
            return 'enroll'
        return 'analyzed'

    split_after = re.compile(
        r'^\s*(?:participants|patients|subjects|women|men|individuals|adults|children)?\s*(?:to|into|in)\s+'
        r'(?:the\s+)?(?:intervention|control|treatment|comparison|placebo|usual care|standard care|each|either|'
        r'one of|two|both|active|sham|another|\w+\s+(?:group|arm))', re.I)

    def per_arm_split(text, ms):
        vals = [m.group(1) for m in ms]
        if len(vals) >= 2 and len(vals) != len(set(vals)):
            return True
        for m in ms:
            if split_after.match(text[m.end(): m.end() + 40]) and len(
                    re.findall(r'(?<![\d.])%s(?![\d.])' % re.escape(m.group(1)), text)) >= 2:
                return True
        return False

    buckets = {}
    for seg in facts['segments']:
        if seg['section'] not in ('abstract', 'methods'):
            continue
        ms = list(noun_re.finditer(seg['text']))
        if not ms or per_arm_split(seg['text'], ms):
            continue
        for m in ms:
            cat = classify(seg['text'], m)
            if cat is None:
                continue
            slot = buckets.setdefault((seg['doc'], seg['source']), {})
            slot.setdefault(seg['section'], []).append(
                {'value': int(m.group(1).replace(',', '')), 'cat': cat,
                 'source': seg['source'], 'section': seg['section'], 'line': seg['line'],
                 'quote': facts['docs'][seg['doc']]['lines'][seg['line'] - 1].strip()[:200]})
            break
    for key, slot in buckets.items():
        abs_list, met_list = slot.get('abstract') or [], slot.get('methods') or []
        if not abs_list or not met_list:
            continue
        common = {(x['value'], x['cat']) for x in abs_list} & {(x['value'], x['cat']) for x in met_list}
        if common:
            continue
        a = abs_list[0]
        m = next((x for x in met_list if x['cat'] == a['cat']), None)
        if m is None or m['value'] == a['value']:
            continue
        if True:
            out.append(_mk('F11', 'fact_check', 'fact_error', 'major', 'medium', m,
                           'abstract states %d participants while methods state %d (same quantity: %s)'
                           % (a['value'], m['value'], a['cat']),
                           'Reconcile the sample size in the abstract and methods; state the analysed N and the randomised N separately if they differ.',
                           'Sample size mismatch between abstract and methods'))


def _seg_loc(facts, seg, limit=240):
    line = facts['docs'][seg['doc']]['lines'][seg['line'] - 1]
    return {'source': seg['source'], 'section': seg['section'], 'line': seg['line'],
            'quote': line.strip()[:limit]}


def _inline_citation(facts):
    hit = facts['kw'].get('citation_inline')
    if hit and hit['section'] != 'references':
        return hit
    segs = facts['segments']
    for d_i, doc in enumerate(facts['docs']):
        secs = doc.get('line_sections') or []
        for l_i, line in enumerate(doc['lines']):
            sec = secs[l_i] if l_i < len(secs) else 'other'
            if sec == 'references' or HEAD_RE.match(line):
                continue
            m = re.search(KW['citation_inline'], line, re.I)
            if not m:
                continue
            for si, seg in enumerate(segs):
                if seg['doc'] == d_i and seg['line'] == l_i + 1 and seg['start'] <= m.start() < seg['end']:
                    return {'source': seg['source'], 'section': seg['section'], 'line': seg['line'],
                            'quote': quote_of(seg, m.start() - seg['start'], m.end() - seg['start'],
                                              {'docs': facts['docs']}),
                            'seg': si}
            return {'source': doc['source'], 'section': sec, 'line': l_i + 1,
                    'quote': line.strip()[:160], 'seg': -1}
    return None


def _check_design_and_reporting(facts, corpus, out):
    kw = facts['kw']
    segments = facts['segments']
    analytic = bool(facts['pvals'] or facts['tests'])
    pvals, tests, cis = facts['pvals'], facts['tests'], facts['cis']
    p_eq = [p for p in pvals if p['op'] in ('=', '==') and p['value'] > 0]
    p_ineq = [p for p in pvals if p['op'] in ('<', '<=', '>', '>=', '≤', '≥') and p['value'] > 0]

    if 'paired' in kw and 'paired_analysis' not in kw and 'review_article' not in kw:
        for seg in segments:
            m = re.search(r'(?i)(?:independent|unpaired|two[- ]sample)\s+(?:samples?\s+)?t-?test|student\'?s t-?test', seg['text'])
            if not m:
                continue
            around = seg['text'][max(0, m.start() - 30): m.end() + 12]
            if re.search(r'paired|配对|自身对照', around, re.I):
                continue
            if re.search(r'between[- ](?:group|arm)s?|between groups|change(?:s)? (?:from baseline|score)|compared between groups|group comparison', seg['text'], re.I):
                continue
            out.append(_mk('F12', 'design', 'fact_error', 'major', 'medium', _seg_loc(facts, seg),
                           'design mentions paired/repeated measures (%s) but the analysis reports an independent test (%s)'
                           % (kw['paired']['quote'][:110], m.group(0)),
                           'Analyse paired/repeated observations with a paired t-test, mixed-effects model or GEE, or justify treating observations as independent.',
                           'Paired or repeated design analysed with an independent-samples test'))
            break

    keyed_p, seen_p = [], set()
    for p in pvals:
        if p['op'] in ('=', '==') and p['value'] > 0:
            key = ('=', round(p['value'], 4))
        elif p.get('paired_with_test') and p['op'] not in ('=', '=='):
            key = (p['op'], round(p['value'], 4))
        else:
            continue
        if key in seen_p:
            continue
        seen_p.add(key)
        keyed_p.append(p)
    n_tests = len(keyed_p)
    if n_tests >= 3 and 'multiplicity' not in kw:
        anchor = keyed_p[0]
        out.append(_mk('F13', 'statistics', 'reporting_norm', 'minor', 'low', anchor,
                       '%d distinct statistical comparisons are reported with no mention of multiplicity control' % n_tests,
                       'State whether any multiplicity correction was applied (e.g. Bonferroni, Holm, FDR) or justify why unadjusted tests are appropriate.',
                       'Multiple comparisons without stated correction'))

    if analytic and 'power' not in kw and 'review_article' not in kw:
        out.append(_mk('F14', 'sample_size', 'insufficient_evidence', 'major', 'high',
                       _heading_loc(corpus, facts, 'methods'),
                       'no sample-size justification or power calculation found in the supplied material',
                       'Report an a priori sample-size calculation (assumed effect size, alpha, power) and whether the achieved sample met it; if exploratory, say so explicitly.',
                       'Sample-size justification not reported'))
    if analytic and 'power' in kw and 'review_article' not in kw:
        hits = [s for s in segments if re.search(KW['power'], s['text'], re.I)]
        if hits and all(re.search(KW['posthoc_power'], s['text'], re.I) for s in hits):
            out.append(_mk('F20', 'sample_size', 'reporting_norm', 'minor', 'medium', kw['power'],
                           'only post-hoc/observed power appears: %s' % kw['power']['quote'][:140],
                           'Replace post-hoc power with an a priori sample-size justification and report precision (confidence intervals) instead.',
                           'Only post-hoc power reported'))

    if p_eq and 'effect_size' not in kw and not cis:
        has_magnitude = bool(facts['meansd'])
        out.append(_mk('F15', 'reporting', 'insufficient_evidence', 'minor' if has_magnitude else 'major',
                       'medium' if has_magnitude else 'high', p_eq[0],
                       'p values are reported without effect sizes or confidence intervals (e.g. %s)' % p_eq[0]['raw'],
                       'Report effect sizes with confidence intervals for the primary outcomes so readers can judge magnitude and precision.',
                       'Effect sizes and confidence intervals not reported'))

    if 'observational' in kw and 'randomized' not in kw:
        hedge = re.compile(r'cannot|can not|not\s+(?:be\s+)?(?:able to\s+)?(?:establish|infer|determine|claim|prove|exclude)|should not|no causal|unmeasured|\b(?:may|might|could|possibly|potentially|perhaps|likely|unlikely|hypothesi[sz]|speculat)\b|无法|不能|不宜|不作因果|可能', re.I)
        causal_method = re.compile(r'causal (?:inference|analysis|framework|model|effect|estimate|identif\w*|pathway|diagram|DAG|mediation|relationship)|target trial|marginal structural|instrumental variable|inverse probability|propensity[- ]score|g-compution|g-computation|g-formula|difference-in-differences|regression discontinuity|directed acyclic|counterfactual', re.I)
        logistics = re.compile(r'exclu|missing|lost to follow|dropout|drop-out|attrition|analytic sample|sample of|analy[sz]|enrol|recruit|non-?response|consent|eligib', re.I)
        hit = None
        for seg in segments:
            if seg['section'] not in ('abstract', 'results', 'discussion', 'conclusion'):
                continue
            for m in re.finditer(KW['causal'], seg['text'], re.I):
                window = seg['text'][max(0, m.start() - 60): m.end() + 40]
                if hedge.search(window) or causal_method.search(window):
                    continue
                if re.match(r'(?:led to|resulted in)', m.group(0), re.I) and logistics.search(
                        seg['text'][m.end(): m.end() + 60]):
                    continue
                hit = {'source': seg['source'], 'section': seg['section'], 'line': seg['line'],
                       'quote': quote_of(seg, m.start(), m.end(), {'docs': facts['docs']})}
                break
            if hit:
                break
        if hit:
            out.append(_mk('F16', 'argumentation', 'insufficient_evidence', 'major', 'medium', hit,
                           'observational design (%s) paired with causal wording (%s)'
                           % (kw['observational']['quote'][:110], hit['quote'][:130]),
                           'Replace causal verbs with association language, or provide a causal design and explicit confounding control; state residual confounding in limitations.',
                           'Causal wording not supported by observational design'))

    if 'randomized' in kw and 'control' not in kw and 'review_article' not in kw:
        out.append(_mk('F17', 'design', 'insufficient_evidence', 'major', 'medium', kw['randomized'],
                       'randomisation is mentioned (%s) but no control/comparator arm is described' % kw['randomized']['quote'][:140],
                       'Describe the control or comparator arm, including what participants received and how allocation was concealed.',
                       'Randomised design without described control arm'))

    if 'randomized' in kw and 'review_article' not in kw:
        has_alloc = False
        for seg in segments:
            st = seg['text']
            if (GROUP_PAIR_RE.search(st) or PER_GROUP_RE.search(st)
                    or re.search(r'n\s*=\s*\d+[^.;]{0,30}n\s*=\s*\d+', st)
                    or re.search(r'\d[\d,]*\s*(?:in|to)\s+(?:the\s+|each\s+)?(?:[\w-]+\s+){0,2}(?:group|arm)\b', st, re.I)
                    or re.search(r'(?:group|arm)\s*[A-Za-z0-9]*\s*[:(=]\s*\(?n\s*=\s*\d+', st, re.I)
                    or re.search(r'\d[\d,]*\s*and\s*\d[\d,]*\s+(?:were\s+)?(?:randomi[sz]ed|assigned|allocated)', st, re.I)):
                has_alloc = True
                break
        if not has_alloc:
            out.append(_mk('F18', 'sample_size', 'insufficient_evidence', 'major', 'medium', kw['randomized'],
                           'no per-arm sample size found next to the randomisation statement (%s)' % kw['randomized']['quote'][:120],
                           'Report the number randomised and analysed per arm, with losses and exclusions for each arm.',
                           'Per-arm allocation numbers not reported'))

    nosig_re = re.compile(KW['nosig_proof'], re.I)
    neg_re = re.compile(r"(?:\b(?:not|never|neither|without|cannot|can't|fail(?:s|ed)? to|rather than)\b|n't\b|不能|无法|并非|不等)", re.I)
    hit = None
    for si, seg in enumerate(segments):
        for m in nosig_re.finditer(seg['text']):
            inner = re.sub(r'^(?:no|not|non|neither)\s+(?:statistically\s+)?significan(?:t|tly)\s*', '',
                           m.group(0), flags=re.I)
            around = (seg['text'][max(0, m.start() - 45): m.start()] + ' ' + inner + ' '
                      + seg['text'][m.end(): min(len(seg['text']), m.end() + 30)])
            if neg_re.search(around):
                continue
            hit = {'source': seg['source'], 'section': seg['section'], 'line': seg['line'],
                   'quote': quote_of(seg, m.start(), m.end(), {'docs': facts['docs']}), 'seg': si}
            break
        if hit:
            break
    if hit:
        out.append(_mk('F19', 'argumentation', 'fact_error', 'major', 'medium', hit,
                       'non-significance is interpreted as evidence of no effect or equivalence: %s' % hit['quote'][:160],
                       'Remove proof/equivalence claims based on non-significance; report the confidence interval and, if equivalence is intended, use an equivalence test with a pre-specified margin.',
                       'Non-significance presented as proof of no effect'))

    if analytic and 'missing_data' not in kw and 'review_article' not in kw:
        out.append(_mk('F21', 'reporting', 'insufficient_evidence', 'minor', 'medium',
                       _heading_loc(corpus, facts, 'methods'),
                       'no description of missing data, dropout or exclusions from analysis found in the supplied material',
                       'State the amount of missing data and how it was handled (complete-case, imputation, mixed model) and whether the analysis was intention-to-treat.',
                       'Missing-data handling not reported'))

    if 'dichotomize' in kw:
        hit = kw['dichotomize']
        seg = segments[hit['seg']]
        if not re.search(KW['rationale_cut'], seg['text'], re.I):
            out.append(_mk('F22', 'variables', 'suggestion', 'minor', 'medium', hit,
                           'categorisation/cut-point used without an adjacent rationale or reference: %s' % hit['quote'][:150],
                           'Justify the cut-point with an established definition or analyse the variable as continuous; report a sensitivity analysis across cut-points.',
                           'Cut-point or dichotomisation lacks rationale'))

    unlevelled = [c for c in cis if not c['level']]
    if unlevelled:
        out.append(_mk('F23', 'reporting', 'reporting_norm', 'minor', 'high', unlevelled[0],
                       'confidence interval reported without stating its level: %s' % unlevelled[0]['raw'],
                       'State the confidence level explicitly (e.g. 95% CI).',
                       'Confidence interval level not stated'))

    if p_ineq and not p_eq:
        out.append(_mk('F24', 'reporting', 'reporting_norm', 'minor', 'high', p_ineq[0],
                       'p values are given only as thresholds (%s) with no exact values' % p_ineq[0]['raw'],
                       'Report exact p values (e.g. p = 0.032) alongside or instead of threshold statements.',
                       'Exact p values not reported'))
    if tests and not pvals:
        out.append(_mk('F25', 'reporting', 'reporting_norm', 'major', 'medium', tests[0],
                       'test statistic %s is reported without any p value' % tests[0]['raw'],
                       'Report the p value and degrees of freedom corresponding to each test statistic.',
                       'Test statistics reported without p values'))
    if p_eq and not tests and 'effect_size' not in kw:
        out.append(_mk('F25', 'reporting', 'reporting_norm', 'minor', 'medium', p_eq[0],
                       'p values are reported without test statistics or degrees of freedom (e.g. %s)' % p_eq[0]['raw'],
                       'Report the test name, test statistic and degrees of freedom alongside p values.',
                       'p values reported without test statistics'))

    for a, b in (('unit_kg', 'unit_lb'), ('unit_cm', 'unit_in'), ('unit_mmol', 'unit_mgdl')):
        if a not in kw or b not in kw:
            continue
        found = None
        for seg in segments:
            st = seg['text']
            if re.search(r'convert|equiv|factor|换算|折合|相当于', st, re.I):
                continue
            ma = list(re.finditer(KW[a], st, re.I))
            mb = list(re.finditer(KW[b], st, re.I))
            if not ma or not mb:
                continue
            for x in ma:
                for y in mb:
                    if abs(x.start() - y.start()) <= 120:
                        found = {'source': seg['source'], 'section': seg['section'], 'line': seg['line'],
                                 'quote': quote_of(seg, min(x.start(), y.start()), max(x.end(), y.end()),
                                                   {'docs': facts['docs']}),
                                 'rawa': x.group(0), 'rawb': y.group(0)}
                        break
                if found:
                    break
            if found:
                break
        if found:
            out.append(_mk('F26', 'variables', 'reporting_norm', 'minor', 'medium', found,
                           'both units appear in the same sentence: %s | %s' % (found['rawa'], found['rawb']),
                           'Use a single unit system or report conversion factors and make sure values are comparable across tables and text.',
                           'Mixed units for the same quantity'))

    if analytic and 'primary_outcome' not in kw and 'review_article' not in kw:
        out.append(_mk('F27', 'design', 'insufficient_evidence', 'minor', 'medium',
                       _heading_loc(corpus, facts, 'methods'),
                       'no pre-specified primary outcome/endpoint is identified in the supplied material',
                       'Name the primary outcome and time point, distinguishing it from secondary and exploratory analyses.',
                       'Primary outcome not specified'))

    has_refs = 'references' in facts['headings'] or any(re.match(r'^\s*\[1\]\s+[A-Z]', l) for d in corpus['docs'] for l in d['lines'])
    inline_hit = _inline_citation(facts)
    inline = inline_hit is not None
    if has_refs and not inline:
        href = facts['headings'].get('references')
        anchor = {'source': href['source'], 'section': 'references', 'line': href['line'], 'quote': href['text'][:160]} if href else _heading_loc(corpus, facts, 'body')
        out.append(_mk('F28', 'citation_support', 'reporting_norm', 'minor', 'medium', anchor,
                       'a reference list is present but no in-text citation markers were found in the body',
                       'Link each literature-based statement to its reference with in-text citations and check that every listed reference is cited.',
                       'Reference list without in-text citations'))
    if inline and not has_refs:
        out.append(_mk('F28', 'citation_support', 'insufficient_evidence', 'minor', 'medium', inline_hit,
                       'in-text citation markers appear (%s) but no reference list was found in the supplied material' % inline_hit['quote'][:110],
                       'Provide the reference list (or confirm that it is missing from the supplied material) so each citation can be verified.',
                       'In-text citations without a reference list'))
    if 'trend_claim' in kw and not has_refs and not inline:
        tc = kw['trend_claim']
        if not ('nosig_proof' in kw and kw['nosig_proof']['seg'] == tc['seg']):
            out.append(_mk('F29', 'citation_support', 'insufficient_evidence', 'minor', 'medium', tc,
                           'strong or priority claim without any citation or reference list in the supplied material: %s' % tc['quote'][:140],
                           'Support priority/novelty claims with citations to prior work, or remove the claim.',
                           'Strong claim without citation support'))

    if 'trend_sig' in kw:
        hit = kw['trend_sig']
        out.append(_mk('F30', 'reporting', 'reporting_norm', 'minor', 'medium', hit,
                       'borderline-significance wording used: %s' % hit['quote'][:140],
                       'Avoid "trend toward significance"; report the effect estimate with confidence interval and interpret it as non-significant or uncertain.',
                       'Borderline significance wording'))

    if analytic and 'ethics' not in kw and 'review_or_sim' not in kw:
        out.append(_mk('F31', 'norms', 'reporting_norm', 'minor', 'medium',
                       _heading_loc(corpus, facts, 'methods'),
                       'no statement of ethics approval or informed consent was found in the supplied material',
                       'Add a statement on ethics approval and informed consent (or the reason for a waiver) for the reported study.',
                       'Ethics approval or informed consent statement not found'))


def analyze(corpus):
    facts = extract_facts(corpus)
    raw = []
    _check_p_values(facts, raw)
    _check_stat_p(facts, raw)
    _check_df(facts, raw)
    _check_cis(facts, raw)
    _check_ci_vs_p(facts, raw)
    _check_significant_words(facts, raw)
    _check_percentages(facts, raw)
    _check_flow(facts, corpus, raw)
    _check_meansd_t(facts, raw)
    _check_abstract_n(facts, raw)
    _check_design_and_reporting(facts, corpus, raw)
    seen, findings = set(), []
    for f in raw:
        key = (f['rule'], f['location']['source'], f['location']['line'], f['location']['quote'])
        if key in seen:
            continue
        seen.add(key)
        findings.append(f)
    findings.sort(key=lambda f: (SEV_ORDER[f['severity']], f['location']['source'],
                                 f['location']['line'], f['rule'], f['title']))
    ordered = []
    for i, f in enumerate(findings, 1):
        ordered.append({'id': 'F-%02d' % i, 'rule': f['rule'], 'title': f['title'],
                        'facet': f['facet'], 'face': FACET_FACE[f['facet']],
                        'kind': f['kind'], 'severity': f['severity'], 'confidence': f['confidence'],
                        'location': f['location'], 'evidence': f['evidence'], 'revision': f['revision']})
    return {'facts': facts, 'findings': ordered}


def build_checklist(findings, facts, corpus):
    by_facet = {}
    for f in findings:
        by_facet.setdefault(f['facet'], []).append(f)
    has_refs = 'references' in facts['headings'] or any(
        re.match(r'^\s*\[1\]\s+[A-Z]', l) for d in corpus['docs'] for l in d['lines'])
    inline = _inline_citation(facts) is not None
    items = []
    for i, facet in enumerate(FACETS, 1):
        fs = by_facet.get(facet, [])
        ids = [f['id'] for f in fs]
        if fs:
            hard = any(f['kind'] == 'fact_error' or f['severity'] in ('critical', 'major') for f in fs)
            if hard:
                status = 'issue'
                note = '%d issue(s): %s' % (len(fs), ', '.join(f['rule'] for f in fs))
            elif any(f['kind'] == 'insufficient_evidence' for f in fs):
                status = 'to_review'
                note = '%d item(s) need author clarification or evidence: %s' % (len(fs), ', '.join(f['rule'] for f in fs))
            else:
                status = 'issue'
                note = '%d minor/normative item(s): %s' % (len(fs), ', '.join(f['rule'] for f in fs))
        elif facet == 'fact_check':
            status = 'to_review' if corpus['docs'] else 'not_checked'
            note = 'internal numeric checks found no contradiction; external factual claims require cited sources and were not verified offline'
        elif facet == 'citation_support':
            if has_refs and inline:
                status = 'pass'
                note = 'reference list and in-text citation markers present; whether each citation supports its claim needs manual reading'
            else:
                status = 'to_review' if corpus['docs'] else 'not_checked'
                note = 'citation presence could not be fully checked from the supplied material'
        elif facet in ('design', 'variables', 'statistics', 'sample_size', 'reporting', 'argumentation', 'norms'):
            if corpus['docs']:
                status = 'pass'
                note = 'no rule-triggered issue; manual expert review still recommended'
            else:
                status = 'not_checked'
                note = 'no manuscript text available'
        else:
            status = 'not_checked'
            note = ''
        items.append({'id': 'C-%02d' % i, 'facet': facet, 'face': FACET_FACE[facet],
                      'review_face': FACET_FACE2[facet], 'status': status,
                      'finding_ids': ids, 'note': note})
    return items


def build_uncertainties(corpus):
    out = []
    for u in corpus['unresolved']:
        out.append({'kind': 'material_gap', 'status': 'to_review',
                    'detail': 'Attachment %s: %s' % (u['ref'], u['reason'])})
    if not corpus['docs']:
        out.append({'kind': 'no_text', 'status': 'to_review',
                    'detail': 'No manuscript text could be extracted from the case input.'})
    out.append({'kind': 'scope_limit', 'status': 'to_review',
                'detail': 'External facts, prior literature, ethical approval, trial registration and raw data are unavailable offline; claims resting on them remain unverified.'})
    out.append({'kind': 'scope_limit', 'status': 'to_review',
                'detail': 'Whether each citation supports its sentence, and whether variable definitions and design match the research question, require expert reading beyond the deterministic rules.'})
    return out


def build_result(corpus, analysis):
    import hashlib
    facts, findings = analysis['facts'], analysis['findings']
    checklist = build_checklist(findings, facts, corpus)
    uncertainties = build_uncertainties(corpus)
    sources = []
    for d in corpus['docs']:
        sources.append({'source': d['source'], 'chars': len(d['text']), 'lines': len(d['lines']),
                        'sha256_12': hashlib.sha256(d['text'].encode('utf8')).hexdigest()[:12]})
    counts = {k: 0 for k in SEVS}
    kinds = {k: 0 for k in KINDS}
    for f in findings:
        counts[f['severity']] += 1
        kinds[f['kind']] += 1
    if not corpus['docs'] or corpus['unresolved']:
        status = 'partial'
    elif findings:
        status = 'issues_found'
    else:
        status = 'pass'
    summary = ('%d findings (%d critical, %d major, %d minor, %d info) from %d source(s); '
               'kinds: %d fact_error, %d insufficient_evidence, %d reporting_norm, %d suggestion; '
               'unresolved material items: %d'
               % (len(findings), counts['critical'], counts['major'], counts['minor'], counts['info'],
                  len(sources), kinds['fact_error'], kinds['insufficient_evidence'],
                  kinds['reporting_norm'], kinds['suggestion'], len(corpus['unresolved'])))
    cstat = {}
    for c in checklist:
        cstat[c['status']] = cstat.get(c['status'], 0) + 1
    result = {
        'case_id': corpus['case_id'],
        'status': status,
        'summary': summary,
        'findings': findings,
        'checklist': checklist,
        'uncertainties': uncertainties,
        'sources': sources,
        'counts': {'findings': len(findings), 'severity': counts, 'kind': kinds, 'checklist': cstat},
        'materials': [d['source'] for d in corpus['docs']],
        'change_record': [{'step': '1', 'action': 'deterministic audit run',
                           'detail': 'msaudit %s on %d source(s); %d findings, %d unresolved attachment(s)'
                                     % (VERSION, len(sources), len(findings), len(corpus['unresolved']))}],
        'tool': {'name': 'review-methods/msaudit.py', 'version': VERSION,
                 'offline': True, 'deterministic': True},
    }
    return result


_CONTRACT_KEYS = {'output_contract', 'outputcontract', 'output_fields', 'required_fields', 'expected_fields'}
_CONTRACT_STRING_NAMES = {'findings', 'issues', 'checklist', 'checks', 'status', 'summary',
                          'sources', 'uncertainties', 'evidence', 'report', 'results', 'changes',
                          'materials', 'counts', 'limitations', 'verdict', 'recommendations'}
_CONTRACT_STOP = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'must', 'should', 'include',
                  'return', 'json', 'object', 'array', 'field', 'fields', 'value', 'values', 'type',
                  'types', 'each', 'item', 'items', 'all', 'any', 'string', 'list', 'dict', 'output',
                  'format', 'description', 'contains', 'required', 'optional', 'using', 'given',
                  'into', 'only', 'also', 'where', 'which', 'when', 'then', 'than', 'such', 'have',
                  'has', 'are', 'was', 'were', 'will', 'can', 'may', 'not', 'but', 'one', 'two', 'in',
                  'of', 'to', 'be', 'is', 'as', 'by', 'on', 'or', 'an', 'at'}


def contract_fields(case):
    hits = []

    def walk(o, depth=0):
        if depth > 8:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if str(k).lower().replace(' ', '_') in _CONTRACT_KEYS:
                    hits.append(v)
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o:
                walk(v, depth + 1)

    walk(case)
    names = []
    for h in hits:
        if isinstance(h, dict):
            sub = h.get('fields') if isinstance(h.get('fields'), (dict, list)) else h
            if isinstance(sub, dict):
                for k in sub:
                    names.append(str(k))
            elif isinstance(sub, list):
                for v in sub:
                    if isinstance(v, str):
                        names.append(v)
                    elif isinstance(v, dict):
                        n = v.get('name') or v.get('field') or v.get('key')
                        if n:
                            names.append(str(n))
        elif isinstance(h, list):
            for v in h:
                if isinstance(v, str):
                    names.append(v)
                elif isinstance(v, dict):
                    n = v.get('name') or v.get('field') or v.get('key')
                    if n:
                        names.append(str(n))
        elif isinstance(h, str):
            h = re.sub(r'(?i)\bcase\s+id\b', 'case_id', h)
            for tok in re.findall(r'[A-Za-z_][A-Za-z0-9_]*', h):
                low = tok.lower()
                if low in _CONTRACT_STOP:
                    continue
                if low in _CONTRACT_STRING_NAMES and '_' not in tok and len(tok) <= 20:
                    names.append(tok)
                elif '_' in tok and len(tok) <= 40:
                    names.append(tok)
    out = []
    for n in names:
        n = n.strip()
        if n and n not in out:
            out.append(n)
    return out


def _canon_field(name):
    n = name.strip().lower().replace('-', '_').replace(' ', '_')
    table = {
        'case_id': 'case_id', 'caseid': 'case_id', 'task_id': 'case_id', 'id': 'case_id',
        'findings': 'findings', 'issues': 'findings', 'review_items': 'findings',
        'checklist': 'checklist', 'checks': 'checklist',
        'status': 'status', 'result_status': 'status', 'overall_status': 'status',
        'summary': 'summary', 'review_summary': 'summary',
        'uncertainties': 'uncertainties', 'pending_review': 'uncertainties', 'to_review': 'uncertainties',
        'sources': 'sources', 'evidence': 'sources', 'source_locations': 'sources',
        'change_record': 'change_record', 'revision_history': 'change_record', 'changes': 'change_record',
    }
    if n in table:
        return table[n]
    if 'finding' in n or 'issue' in n or 'defect' in n or 'problem' in n:
        return 'findings'
    if 'checklist' in n or ('check' in n and 'review' not in n):
        return 'checklist'
    if 'status' in n or n == 'verdict':
        return 'status'
    if 'uncertain' in n or 'pending' in n or 'limitation' in n:
        return 'uncertainties'
    if 'source' in n or 'evidence' in n or 'citation' in n:
        return 'sources'
    if 'summary' in n or 'conclusion' in n:
        return 'summary'
    if 'case' in n and 'id' in n:
        return 'case_id'
    if 'change' in n or 'revision' in n or 'history' in n:
        return 'change_record'
    return None


def apply_contract(result, case, corpus):
    names = contract_fields(case)
    filled = []
    for name in names:
        if name in result:
            continue
        canon = _canon_field(name)
        if canon and canon in result:
            result[name] = result[canon]
        else:
            result[name] = None
        filled.append({'field': name, 'mapped_to': canon or 'null_placeholder'})
    if filled:
        result['contract_fields'] = filled
        result['change_record'].append({'step': '2', 'action': 'contract field adaptation',
                                        'detail': 'discovered %d output_contract field(s); mapped or filled as recorded in contract_fields' % len(filled)})
    unknown = [x['field'] for x in filled if x['mapped_to'] == 'null_placeholder']
    if unknown:
        result['uncertainties'].append({'kind': 'contract_field', 'status': 'to_review',
                                        'detail': 'output_contract fields without automatic mapping were set to null and must be filled by the agent: ' + ', '.join(unknown)})
    return result


def verify_result(result_path, case_path, overrides=()):
    problems = []
    try:
        res = json.loads(Path(result_path).read_text('utf-8-sig'))
    except Exception as exc:
        return ['result.json unreadable: %s' % exc]
    if not isinstance(res, dict):
        return ['result.json is not a JSON object']
    corpus = load_corpus(case_path, overrides)
    all_text = '\n'.join(d['text'] for d in corpus['docs'])
    docs = {d['source']: d['text'] for d in corpus['docs']}
    for k in ('case_id', 'status', 'findings', 'checklist', 'uncertainties', 'sources', 'summary'):
        if k not in res:
            problems.append('missing top-level field: %s' % k)
    if res.get('status') not in STATUSES:
        problems.append('invalid status: %r' % (res.get('status'),))
    if str(res.get('case_id')) != str(corpus['case_id']):
        problems.append('case_id mismatch: result %r vs input %r' % (res.get('case_id'), corpus['case_id']))
    for name in contract_fields(corpus['case']):
        if name not in res:
            problems.append('contract field missing in result: %s' % name)
    findings = res.get('findings')
    if not isinstance(findings, list):
        problems.append('findings is not a list')
        findings = []
    ids = set()
    for i, f in enumerate(findings):
        if not isinstance(f, dict):
            problems.append('finding %d is not an object' % i)
            continue
        fid = f.get('id', '#%d' % i)
        for k in ('id', 'facet', 'kind', 'severity', 'confidence', 'location', 'evidence', 'revision'):
            if k not in f:
                problems.append('finding %s missing field %s' % (fid, k))
        if fid in ids:
            problems.append('duplicate finding id %s' % fid)
        ids.add(fid)
        for k, allowed in (('kind', KINDS), ('severity', SEVS), ('facet', FACETS)):
            if f.get(k) not in allowed:
                problems.append('finding %s invalid %s %r' % (fid, k, f.get(k)))
        loc = f.get('location') if isinstance(f.get('location'), dict) else {}
        q = loc.get('quote')
        src = loc.get('source')
        if not q or not isinstance(q, str):
            problems.append('finding %s has empty quote' % fid)
        else:
            hay = docs.get(src) if src in docs else None
            if (hay is not None and q not in hay) and q not in all_text:
                problems.append('finding %s quote not found verbatim in source text' % fid)
        if not f.get('revision'):
            problems.append('finding %s missing revision' % fid)
        ev = f.get('evidence')
        if ev is None or (isinstance(ev, str) and not ev.strip()) or (isinstance(ev, (list, dict)) and not ev):
            problems.append('finding %s has empty evidence' % fid)
    checklist = res.get('checklist')
    if isinstance(checklist, list):
        seen = set()
        for c in checklist:
            if not isinstance(c, dict):
                continue
            seen.add(c.get('facet'))
            if c.get('status') not in ('pass', 'issue', 'to_review', 'not_checked', 'issues_found', 'partial'):
                problems.append('checklist %s invalid status %r' % (c.get('id'), c.get('status')))
        missing = [x for x in FACETS if x not in seen]
        if missing:
            problems.append('checklist missing facets: %s' % ', '.join(missing))
    else:
        problems.append('checklist is not a list')
    if not isinstance(res.get('uncertainties'), list):
        problems.append('uncertainties is not a list')
    if not isinstance(res.get('sources'), list):
        problems.append('sources is not a list')
    return problems


def render_review_md(result):
    lines = ['# Review Methods · 审查单', '', '- case_id: `%s`' % result['case_id'],
             '- status: `%s`' % result['status'], '- summary: %s' % result['summary'], '',
             '## 检查面覆盖', '', '| 检查面 | 审查面 | 状态 | 发现 | 说明 |', '| --- | --- | --- | --- | --- |']
    for c in result['checklist']:
        lines.append('| %s | %s | %s | %s | %s |' % (c['face'], c['review_face'], c['status'],
                     ', '.join(c['finding_ids']) or '-', c['note'].replace('|', '/')))
    lines += ['', '## 发现', '']
    if not result['findings']:
        lines.append('未触发确定性规则；仍需人工复核与外部核验。')
    for f in result['findings']:
        loc = f['location']
        lines += ['### %s [%s / %s] %s' % (f['id'], f['severity'], f['kind'], f['title']), '',
                  '- 检查面: %s (%s)' % (f['face'], f['facet']),
                  '- 规则: %s · 置信度: %s' % (f['rule'], f['confidence']),
                  '- 位置: %s 第 %s 行 (%s)' % (loc['source'], loc['line'], loc['section']),
                  '- 原文: `%s`' % loc['quote'].replace('`', "'"),
                  '- 依据: %s' % f['evidence'],
                  '- 修改建议: %s' % f['revision'], '']
    lines += ['## 待复核与不确定性', '']
    for u in result['uncertainties']:
        lines.append('- [%s] %s' % (u['kind'], u['detail']))
    lines += ['', '## 来源', '']
    for s in result['sources']:
        lines.append('- %s: %d chars, %d lines, sha256:%s' % (s['source'], s['chars'], s['lines'], s['sha256_12']))
    return '\n'.join(lines) + '\n'


def naive_scan(corpus):
    text = '\n'.join(d['text'] for d in corpus['docs'])
    hits = []
    if re.search(r'[Pp]\s*=\s*0?\.0{2,}(?![0-9])', text):
        hits.append({'rule': 'F01', 'located': False, 'note': 'surface pattern p = 0.000'})
    if re.search(r'(?i)independent\s+(?:samples?\s+)?t-?test', text) and re.search(r'(?i)pre-?post|paired', text):
        hits.append({'rule': 'F12', 'located': False, 'note': 'keyword co-occurrence: paired design + independent t-test'})
    if not re.search(r'(?i)\bpower\b|sample size', text):
        hits.append({'rule': 'F14', 'located': False, 'note': 'keywords power/sample size absent'})
    if not re.search(r'(?i)95\s*%\s*CI|confidence interval', text):
        hits.append({'rule': 'F15', 'located': False, 'note': 'no CI wording found'})
    if not re.search(r'(?i)\bmissing\b|imput|intention[- ]to[- ]treat', text):
        hits.append({'rule': 'F21', 'located': False, 'note': 'no missing-data wording found'})
    return hits


def run_demo(outdir):
    here = Path(__file__).resolve().parent.parent
    assets = here / 'assets'
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for stem in ('demo-case', 'clean-case'):
        case_file = assets / (stem + '.json')
        if not case_file.is_file():
            raise SystemExit('missing demo asset: %s' % case_file.name)
        case = json.loads(case_file.read_text('utf-8'))
        corpus = load_corpus(case_file)
        analysis = analyze(corpus)
        result = apply_contract(build_result(corpus, analysis), case, corpus)
        rp = out / (stem + '.result.json')
        rp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')
        (out / (stem + '.review.md')).write_text(render_review_md(result), encoding='utf8', newline='\n')
        ann = case.get('demo_only_annotations') or {}
        planted = ann.get('planted_rules') or []
        numeric = ann.get('numeric_rules') or []
        got_rules = {f['rule'] for f in result['findings']}
        naive_rules = {h['rule'] for h in naive_scan(corpus)}
        located = sum(1 for f in result['findings'] if f['location']['quote'])
        rows.append({'case': stem, 'status': result['status'],
                     'planted_rules': planted, 'numeric_rules': numeric,
                     'audit_rules': sorted(got_rules), 'naive_rules': sorted(naive_rules),
                     'planted_matched_by_audit': sorted(set(planted) & got_rules),
                     'planted_matched_by_naive': sorted(set(planted) & naive_rules),
                     'numeric_matched_by_audit': sorted(set(numeric) & got_rules),
                     'numeric_matched_by_naive': sorted(set(numeric) & naive_rules),
                     'extra_audit_rules': sorted(got_rules - set(planted)),
                     'audit_findings': len(result['findings']), 'audit_located': located,
                     'naive_findings': len(naive_rules), 'naive_located': 0})
        problems = verify_result(rp, case_file)
        if problems:
            raise SystemExit('demo verify failed for %s: %s' % (stem, '; '.join(problems[:6])))
    report = {'note': 'Synthetic fictional materials only; not official cases or scores.',
              'rows': rows}
    (out / 'compare.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


def cmd_inspect(args):
    corpus = load_corpus(args.case, args.text or [])
    analysis = analyze(corpus)
    facts = analysis['facts']
    out = {'case_id': corpus['case_id'], 'case_id_field': corpus['case_id_field'],
           'unresolved': corpus['unresolved'],
           'sources': [{'source': d['source'], 'chars': len(d['text']), 'lines': len(d['lines']),
                        'headings': d.get('sections', [])} for d in corpus['docs']],
           'design_keywords': {k: facts['kw'][k]['quote'][:120] for k in
                               ('randomized', 'observational', 'paired', 'control', 'power',
                                'missing_data', 'multiplicity', 'effect_size') if k in facts['kw']},
           'counts': {'pvals': len(facts['pvals']), 'tests': len(facts['tests']),
                      'cis': len(facts['cis']), 'ns': len(facts['ns']),
                      'pcts': len(facts['pcts']), 'meansd': len(facts['meansd'])},
           'pvals': [{'source': p['source'], 'line': p['line'], 'section': p['section'],
                      'raw': p['raw'], 'quote': p['quote'][:160]} for p in facts['pvals']],
           'tests': [{'source': t['source'], 'line': t['line'], 'raw': t['raw'], 'kind': t['kind'],
                      'p_recomputed': t.get('p_calc')} for t in facts['tests']],
           'cis': [{'source': c['source'], 'line': c['line'], 'raw': c['raw'],
                    'lo': c['lo'], 'hi': c['hi'], 'est': c['est']} for c in facts['cis']],
           'findings_preview': [{'rule': f['rule'], 'severity': f['severity'], 'kind': f['kind'],
                                 'line': f['location']['line'], 'title': f['title']}
                                for f in analysis['findings']]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def _fallback_result(case_path, case, corpus, exc):
    case_id = ''
    if isinstance(corpus, dict):
        case_id = corpus.get('case_id') or ''
    if not case_id and isinstance(case, dict):
        for k in ('case_id', 'caseId', 'task_id', 'taskId', 'id', 'uid', 'slug'):
            v = case.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                case_id = str(v).strip()
                break
    if not case_id:
        case_id = Path(str(case_path)).stem
    reason = type(exc).__name__
    return {
        'case_id': case_id,
        'status': 'partial',
        'summary': 'audit aborted before completion (%s); no findings were produced; fix the input and rerun' % reason,
        'findings': [],
        'checklist': [{'id': 'C-%02d' % (i + 1), 'facet': f, 'face': FACET_FACE[f],
                       'review_face': FACET_FACE2[f], 'status': 'not_checked',
                       'finding_ids': [], 'note': 'audit aborted: %s' % reason}
                      for i, f in enumerate(FACETS)],
        'uncertainties': [{'kind': 'tool_error', 'status': 'to_review',
                           'detail': 'the deterministic audit raised %s; no conclusion was produced from it' % reason}],
        'sources': [],
        'counts': {'findings': 0, 'severity': {k: 0 for k in SEVS}, 'kind': {k: 0 for k in KINDS},
                   'checklist': {'not_checked': len(FACETS)}},
        'materials': [],
        'change_record': [{'step': '1', 'action': 'audit aborted',
                           'detail': 'unexpected %s during analysis; honest partial result written' % reason}],
        'tool': {'name': 'review-methods/msaudit.py', 'version': VERSION,
                 'offline': True, 'deterministic': True},
    }


def cmd_run(args):
    outdir = Path(args.outdir)
    try:
        case_obj = json.loads(Path(args.case).read_text('utf-8-sig'))
    except Exception:
        case_obj = None
    try:
        corpus = load_corpus(args.case, args.text or [])
        analysis = analyze(corpus)
        result = apply_contract(build_result(corpus, analysis), corpus['case'], corpus)
        facts = analysis['facts']
    except SystemExit:
        raise
    except Exception as exc:
        fallback = _fallback_result(args.case, case_obj, {}, exc)
        result = apply_contract(fallback, case_obj if isinstance(case_obj, dict) else {}, {})
        outdir.mkdir(parents=True, exist_ok=True)
        rp = outdir / 'result.json'
        rp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')
        try:
            (outdir / 'review.md').write_text(render_review_md(result), encoding='utf8', newline='\n')
        except Exception:
            pass
        print(json.dumps({'result': str(rp), 'status': result['status'], 'summary': result['summary'],
                          'contract_fields': result.get('contract_fields', []), 'findings': []},
                         ensure_ascii=False, indent=1))
        return 0
    outdir.mkdir(parents=True, exist_ok=True)
    rp = outdir / 'result.json'
    rp.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')
    (outdir / 'review.md').write_text(render_review_md(result), encoding='utf8', newline='\n')
    pub = {'case_id': corpus['case_id'],
           'counts': {'pvals': len(facts['pvals']), 'tests': len(facts['tests']),
                      'cis': len(facts['cis']), 'ns': len(facts['ns']),
                      'pcts': len(facts['pcts']), 'meansd': len(facts['meansd'])},
           'tests': [{'raw': t['raw'], 'p_recomputed': t.get('p_calc'), 'line': t['line']} for t in facts['tests']]}
    (outdir / 'facts.json').write_text(json.dumps(pub, ensure_ascii=False, indent=2) + '\n', encoding='utf8', newline='\n')
    print(json.dumps({'result': str(rp), 'status': result['status'], 'summary': result['summary'],
                      'contract_fields': result.get('contract_fields', []),
                      'findings': [{'id': f['id'], 'rule': f['rule'], 'severity': f['severity'],
                                    'kind': f['kind'], 'line': f['location']['line'],
                                    'title': f['title']} for f in result['findings']]},
                     ensure_ascii=False, indent=1))
    return 0


def cmd_verify(args):
    problems = verify_result(args.result, args.case, args.text or [])
    if problems:
        print('VERIFY FAILED (%d):' % len(problems))
        for p in problems[:40]:
            print(' -', p)
        return 1
    res = json.loads(Path(args.result).read_text('utf-8-sig'))
    case = json.loads(Path(args.case).read_text('utf-8-sig'))
    print('VERIFY OK: case_id=%s status=%s findings=%d checklist=%d contract_fields=%d'
          % (res.get('case_id'), res.get('status'), len(res.get('findings', [])),
             len(res.get('checklist', [])), len(contract_fields(case))))
    return 0


def cmd_selftest(args):
    bad = ms.selfcheck()
    for b in bad:
        print('FAIL', b)
    if bad:
        return 1
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        rc = run_demo(td)
    print('selftest ok: distribution probes passed; demo ran and verified')
    return rc


def main(argv=None):
    try:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, 'reconfigure'):
                stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='Deterministic methods & statistics manuscript audit')
    ap.add_argument('--version', action='version', version=VERSION)
    sub = ap.add_subparsers(dest='cmd')
    p = sub.add_parser('inspect')
    p.add_argument('case')
    p.add_argument('--text', action='append', default=[])
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser('run')
    p.add_argument('case')
    p.add_argument('outdir')
    p.add_argument('--text', action='append', default=[])
    p.set_defaults(func=cmd_run)
    p = sub.add_parser('verify')
    p.add_argument('result')
    p.add_argument('case')
    p.add_argument('--text', action='append', default=[])
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser('demo')
    p.add_argument('outdir')
    p.set_defaults(func=lambda a: run_demo(a.outdir))
    p = sub.add_parser('selftest')
    p.set_defaults(func=cmd_selftest)
    args = ap.parse_args(argv)
    if not getattr(args, 'func', None):
        ap.print_help()
        return 2
    return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
