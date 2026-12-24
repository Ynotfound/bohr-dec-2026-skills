"""Core parsing for review-arguments: sections, sentences, guards, claims, case loading.

Python 3.10+ standard library only. Deterministic, offline, UTF-8 without BOM.
"""
import json
import re
from pathlib import Path

MAX_CHARS = 400000
VALID_SEVERITIES = ('critical', 'major', 'minor', 'needs_review')

ROLE_PATTERNS = [
    ('abstract', r'^(?:abstract|summary)\b|^摘要'),
    ('introduction', r'^(?:introduction|background)\b|^引言|^背景'),
    ('methods', r'^(?:(?:materials?\s+and\s+)?methods?|materials?\s+and\s+methods?|methods?\s+and\s+materials?|methodology|'
                r'experimental(?:\s+(?:section|procedures?|methods?))?|study\s+design)\b|^材料与方法|^方法'),
    ('results', r'^(?:results?|findings)\b|^实验结果|^结果'),
    ('discussion', r'^(?:discussion|general discussion)\b|^讨论'),
    ('conclusion', r'^(?:conclusions?|concluding remarks)\b|^结论'),
    ('limitations', r'^(?:limitations?)\b|^局限'),
]

# Unrecognized headings that end the main text; their content must not inherit a claim role.
BACK_MATTER = re.compile(
    r'^(?:author\s+contributions?|conflicts?\s+of\s+interest|competing\s+interests?|declaration\s+of\s+interests?|'
    r'funding|acknowledg\w*|supporting\s+information|supplementary\w*|data\s+availability|references?|bibliography|'
    r'ethics?\b.*|orcid\b|abbreviations?|keywords?|highlights?|publisher.s\s+note)\b'
    r'|^(?:致谢|参考文献|利益冲突|作者贡献|基金|补充材料)', re.I)

CLAIM_ROLES = ('abstract', 'introduction', 'results', 'discussion', 'conclusion', 'body')

CLAIM_CUE = re.compile(
    r'\b(?:we|our|this study|this work|this paper|these results|these findings|the results|the data|it)\b'
    r'[^.]*?\b(?:show|shows|showed|shown|demonstrate|demonstrates|demonstrated|find|finds|found|reveal|reveals|'
    r'revealed|suggest|suggests|suggested|indicate|indicates|indicated|confirm|confirms|confirmed|prove|proves|'
    r'proved|establish|establishes|argue|argues|conclude|concludes|report|reports|reporting|observe|observed|'
    r'provide|provides|support|supports|is associated|are associated)\b'
    r'|结果表明|结果显示|我们发现|本研究表明|本研究|本文|显示|表明|说明|证明|证实|提示|支持|发现|观察到', re.I)

STRENGTH = {
    'certain': re.compile(r'\b(?:prove[sdn]?|proof|demonstrate[sd]?|confirm(?:s|ed)?|guarantee[sd]?|establish(?:es|ed)?|'
                          r'always|never|certainly|definitively|unambiguously|conclusively)\b|证明|证实|必然|总是|绝对|毫无疑问', re.I),
    'causal': re.compile(r'\b(?:cause[sd]?|causal|causality|leads?\s+to|led\s+to|drives?|driven\s+by|results?\s+in|'
                         r'resulted\s+in|due\s+to|because\s+of|attributable\s+to)\b|导致|引起|造成|归因于|促使', re.I),
    'comparative': re.compile(r'\b(?:better|superior|outperform(?:s|ed)?|more\s+effective|less\s+effective|'
                              r'significantly\s+(?:higher|lower|better|greater|improved|reduced|increased|more|less))\b'
                              r'|\b(?:was|were|is|are|be|been|being|became|remained|found|showed|shows|observed|had|have|has)\s+'
                              r'(?:significantly\s+|substantially\s+|markedly\s+)?(?:higher|lower|greater)\b'
                              r'|优于|显著高于|显著低于|(?:更|较)好|显著更高|显著更低', re.I),
    'hedged': re.compile(r'\b(?:may|might|could|suggest(?:s|ed)?|possibl[ey]|likely|potential(?:ly)?|associat(?:e|es|ed|ion)|'
                         r'correlat(?:e|es|ed|ion)|consistent\s+with|appear(?:s|ed)?\s+to|tend(?:s|ed)?\s+to)\b'
                         r'|可能|或许|也许|相关|关联|提示|倾向于|一致', re.I),
}

GUARDS = [
    ('hypothesis', re.compile(r'\b(?:we\s+hypothesi[sz]e[ds]?|hypothesi[sz]ed\s+that|hypothesis\s+(?:was|is)|'
                             r'we\s+assume[ds]?|assuming\b|under\s+the\s+assumption|we\s+speculate[ds]?)\b'
                             r'|假定|假设(?:情形|条件)?|猜想', re.I)),
    ('counterfactual', re.compile(r'\b(?:would\s+(?:have\s+)?(?:be|been|lead|increase|decrease|result|improve)|could\s+have|'
                                  r'had\s+we|if\s+(?:we|the|a|an)\b[^.]*\b(?:were|was|had|would))\b'
                                  r'|反事实|若能|本应|假如', re.I)),
    ('control', re.compile(r'\b(?:control\s+group|negative\s+control|positive\s+control|placebo|sham\s+control|'
                          r'untreated\s+control|对照组|空白对照|阴性对照)\b', re.I)),
    ('limitation', re.compile(r'\b(?:limitations?|caveat|our\s+study\s+cannot|we\s+do\s+not\s+(?:claim|measure)|'
                              r'cannot\s+rule\s+out|future\s+work\s+should)\b|局限|不足|尚不能|无法排除', re.I)),
]

CITE_MARK = re.compile(
    r'\[\d+(?:\s*[,\-]\s*\d+)*\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,?\s*(?:19|20)\d{2}[a-z]?\)'
    r'|[A-Z][A-Za-z\-]+\s+et\s+al\.\s*\((?:19|20)\d{2}[a-z]?\)')
CITE_REPORT = re.compile(
    r'\b(?:reported|shown|showed|demonstrated|suggested|found|argued|proposed|observed|noted|revealed|established)\s+that\b'
    r'|\b(?:has|have|was|were|had)\s+(?:been\s+)?(?:reported|shown|demonstrated|suggested|found|argued|observed|noted|revealed|established)\b'
    r'|\b(?:previous|prior|earlier|recent|other)\s+(?:studies|study|work|research|literature|reports?|investigations?)\b'
    r'|\b(?:an?|one)\s+(?:earlier|previous|prior|recent|independent)\s+(?:study|report|work)\b'
    r'|\bothers\s+have\b|\bstudies\s+have\s+(?:shown|reported|demonstrated|suggested|found)\b'
    r'|已有研究|先前研究|既往研究|研究者(?:发现|指出|认为|报告)|据报道', re.I)
# Attribution without an explicit citation mark ("it has been reported that", "an earlier study showed").
ATTRIB_ONLY = re.compile(
    r'\b(?:it\s+(?:has|have|had|was|were)\s+(?:\w+\s+){0,2}been\b[^.]{0,80}?\b(?:reported|shown|demonstrated|suggested|found|argued|observed|noted|revealed|established)\b'
    r'|it\s+(?:is|was)\s+(?:also\s+|further\s+|widely\s+|generally\s+)?(?:reported|shown|suggested|noted|believed|thought)\b'
    r'|(?:previous|prior|earlier|recent)\s+(?:studies|study|work|research|reports?|literature)\b[^.]{0,80}?\b(?:reported|shown|showed|demonstrated|suggested|found|argued|observed|noted|revealed|established|used|employed)\b'
    r'|others\s+have\b[^.]{0,60}?\b(?:shown|reported|demonstrated|suggested|found|argued|observed|noted)\b'
    r'|studies\s+have\s+(?:shown|reported|demonstrated|suggested|found)\b'
    r'|meta-?analys[ei]s\b[^.]{0,40}?\b(?:revealed|showed|shown|demonstrated|suggested|found|reported|indicated)\b'
    r'|preclinical\s+(?:data|studies|work)\b[^.]{0,60}?\b(?:shown|showed|reported|demonstrated|suggested|found)\b'
    r'|research\s+(?:has|have)\s+(?:shown|demonstrated|reported|suggested|found)\b'
    r'|(?:was|were|has\s+been|have\s+been)\s+(?:reported|shown|demonstrated|suggested|found)\s+to\b'
    r'|已有研究|先前研究|既往研究|研究者(?:发现|指出|认为|报告)|据报道)', re.I)

OBS_DESIGN = re.compile(
    r'\b(?:observational|cross[-\s]sectional|survey|questionnaire|correlational?|retrospective|prospective\s+cohort|'
    r'cohort\s+study|case[-\s]control|secondary\s+analysis|no\s+intervention|without\s+(?:any\s+)?intervention|'
    r'database\s+records|epidemiological|nationwide\s+registry)\b|观察性|横断面|问卷调查|相关性分析|回顾性|未经干预|未进行干预', re.I)
EXP_DESIGN = re.compile(
    r'\b(?:randomi[sz]ed|randomly\s+assigned|intervention\s+(?:group|arm|condition)|controlled\s+trial|experimental\s+group|treatment\s+group|'
    r'we\s+(?:assigned|administered|treated|injected|immunized|transfected|implanted|infused|synthesi[sz]ed|prepared|fabricated|'
    r'cultured|isolated|performed)\b|'
    r'(?:mice|rats|animals|monkeys|pigs|zebrafish|cells)\s+(?:were|was)\s+(?:randomly\s+)?(?:assigned|divided|treated|administered|'
    r'injected|immunized|housed|fed|sacrificed|killed|anesthetized|anesthetised|subjected|exposed|transfected|cultured|stimulated|infused)|'
    r'(?:were|was)\s+(?:treated|injected|administered|immunized|transfected|implanted|infused|anesthetized|sacrificed)\s+with\b|'
    r'knockout\s+(?:mice|rats|animals|cells)|knock[-‐-―]?out\s+(?:mice|rats|animals|cells)|'
    r'wild[-\s]type\s+(?:mice|rats|animals|cells)|placebo[-\s]controlled|'
    r'in\s+vivo\s+(?:experiment|study|treatment|infusion|injection)|in\s+vitro\s+(?:experiment|assay|study|culture)|'
    r'cell\s+culture|cultured\s+cells|primary\s+culture|'
    r'(?:samples?|mixtures?|powders?|solutions?|suspensions?|cells?|materials?)\s+(?:were|was)\s+(?:heated|milled|mixed|dissolved|'
    r'centrifuged|sonicated|dried|ground|dispersed|stirred|washed|incubated|filtered|annealed|sintered|coated)|'
    r'we\s+conducted\s+(?:a\s+|an\s+)?(?:randomi[sz]ed|experiment|animal|in\s+vivo|in\s+vitro))\b'
    r'|随机(?:分组|对照)|干预(?:试验|组)|对照实验|实验组|细胞培养|动物实验|小鼠(?:随机|分组)', re.I)

NUM_RE = re.compile(r'(?<![A-Za-z0-9_.])\d+(?:,\d{3})*(?:\.\d+)?%?')
SAMPLE_RE = re.compile(
    r'\b(?:n|N|sample\s+size)\s*(?:=|of|was|were|:|：)?\s*(\d{1,3}(?:,\d{3})+|\d+)\b'
    r'|(\d{1,3}(?:,\d{3})+|\d+)\s*(?:名|例|位|个)\s*(?:受试者|参与者|患者|样本|对象)')

STOPWORDS = set('''the and for that with this from were was are has have had not but which their they them then than into '
    'onto over under about above below after before during between within without using used use uses study studies '
    'paper papers result results show shows showed shown demonstrate demonstrates demonstrated significant significantly '
    'our ours we this these those such also more most less least very high higher low lower may might could can '
    'will would should been being its it is was were be by as at an a of to in on or and'''.split())


def _role_for_title(title):
    low = title.strip().lower()
    low = re.sub(r'^(?:[0-9]+(?:\.[0-9]+)*)[.)]?\s*', '', low)
    for role, pat in ROLE_PATTERNS:
        if re.search(pat, low, re.I):
            return role
    return None


def _heading_title(line):
    """Return (title, level) for a markdown/numbered/short heading line, else None."""
    s = line.strip()
    if not s:
        return None
    m = re.match(r'^(#{1,6})\s+(.+?)\s*#*$', s)
    if m:
        return m.group(2).strip(), len(m.group(1))
    if len(s) <= 70:
        m = re.match(r'^(\d+(?:\.\d+)*)[.)]?\s+(.{1,58})$', s)
        if m and not s.endswith(('.', ',', ';', '。', '，')):
            t = m.group(2).strip()
            if (t[0].isupper() or '\u4e00' <= t[0] <= '\u9fff' or _role_for_title(t)) \
                    and len(t.split()) <= 8 and not re.search(r'[,;]', t):
                return s, 1 + m.group(1).count('.')
        if _role_for_title(s) and (s.endswith(':') or s.isupper() or len(s.split()) <= 4
                                   or re.match(r'^[\u4e00-\u9fff]{2,8}$', s)):
            return s, 1
    return None


def split_sections(text):
    """Return sections [{role,title,start,end,text}] with char offsets into text.

    Every markdown/numbered heading starts a new section. Headings without a
    known role inherit the enclosing role (sub-sections); back-matter headings
    get role 'backmatter' and are skipped by claim/guard analysis. Structured
    abstract sub-headings (Background/Methods/Results/Conclusions) stay abstract.
    """
    lines = text.splitlines(keepends=True)
    heads = []
    pos = 0
    for line in lines:
        stripped = line.rstrip('\r\n')
        head = _heading_title(stripped)
        if head:
            title, level = head
            raw = re.sub(r'^(?:#{1,6}\s+|\d+(?:\.\d+)*[.)]?\s+)', '', title).strip()
            heads.append((pos, pos + len(stripped), title.strip(), level, _role_for_title(raw), raw))
        pos += len(line)
    marks = []
    cur_role = None
    cur_level = 0
    struct_abs = False
    for idx, (hs, he, title, level, role0, raw) in enumerate(heads):
        role = role0
        raw_low = raw.lower()
        if BACK_MATTER.match(raw):
            role = 'backmatter'
            struct_abs = False
        elif cur_role == 'abstract' and level >= cur_level and len(raw.split()) <= 3 \
                and role in ('introduction', 'methods', 'results', 'conclusion', 'limitations'):
            nxt = [h[4] for h in heads[idx + 1: idx + 4]]
            later = [h[4] for h in heads[idx + 1:]]
            if struct_abs and role0 == 'introduction' and raw_low.startswith('introduction'):
                struct_abs = False
            elif struct_abs or (('conclusion' in nxt or raw_low in ('background', 'objective', 'objectives', 'aim', 'aims', 'purpose'))
                                and 'introduction' in later):
                role = 'abstract'
                struct_abs = (role0 != 'conclusion')
        if role is None or (cur_role and level > cur_level and cur_role != 'abstract'):
            role = cur_role or 'body'
        if role != 'abstract':
            struct_abs = False
        marks.append((hs, he, role, title))
        cur_role = role
        cur_level = level
    sections = []
    if not marks:
        if text.strip():
            sections.append({'role': 'body', 'title': 'body', 'start': 0, 'end': len(text), 'text': text})
        return sections
    for i, (hs, he, role, title) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        body = text[he:end]
        lead = len(body) - len(body.lstrip('\r\n'))
        sections.append({'role': role, 'title': title, 'start': he + lead, 'end': end, 'text': body[lead:]})
    return sections


ABBREV = re.compile(r'(?:\b(?:et\s+al|e\.g|i\.e|vs|cf|fig|figs|eq|eqs|no|dr|mr|mrs|approx|ca|resp|al)\.)$', re.I)


def split_sentences(section_text, base_offset):
    """Split one section into sentence dicts with absolute char offsets."""
    out = []
    n = len(section_text)
    start = 0
    i = 0
    while i < n:
        ch = section_text[i]
        if ch not in '.!?。！？':
            i += 1
            continue
        nxt = section_text[i + 1] if i + 1 < n else ''
        prev_seg = section_text[start:i + 1].strip()
        if ch == '.':
            if prev_seg and ABBREV.search(prev_seg):
                i += 1
                continue
            if nxt.isdigit() or (nxt and nxt.isalpha() and nxt.islower()):
                i += 1
                continue
            if nxt and not (nxt.isspace() or nxt in '\"\'”’)]}\n'):
                i += 1
                continue
        end = i + 1
        # include closing quotes/brackets directly attached
        while end < n and section_text[end] in '\"\'”’)]}':
            end += 1
        seg = section_text[start:end]
        lead = len(seg) - len(seg.lstrip())
        q = seg.strip()
        if q:
            out.append({'quote': q, 'start': base_offset + start + lead, 'end': base_offset + start + lead + len(q)})
        start = end
        i = end
    tail = section_text[start:]
    q = tail.strip()
    if q:
        lead = len(tail) - len(tail.lstrip())
        out.append({'quote': q, 'start': base_offset + start + lead, 'end': base_offset + start + lead + len(q)})
    # paragraph numbers from blank-line blocks
    para = 1
    last_end = 0
    for item in out:
        between = section_text[last_end - base_offset: item['start'] - base_offset] if item['start'] >= base_offset else ''
        # compute using relative offsets instead
        last_end = item['end']
    rel = []
    cursor = 0
    para = 1
    for item in out:
        rs = item['start'] - base_offset
        chunk = section_text[cursor:rs]
        para += chunk.count('\n\n')
        rel.append((para, rs))
        cursor = rs
    for item, (para, _) in zip(out, rel):
        item['paragraph'] = para
    return out


def classify_guard(text, role):
    if role == 'limitations':
        return {'guard': 'limitation', 'cue': 'section:limitations'}
    for name, pat in GUARDS:
        m = pat.search(text)
        if m:
            return {'guard': name, 'cue': m.group(0)[:60]}
    cm = CITE_MARK.search(text)
    rm = CITE_REPORT.search(text)
    if cm and rm:
        return {'guard': 'cited_claim', 'cue': (cm.group(0) + ' | ' + rm.group(0))[:60]}
    am = ATTRIB_ONLY.search(text)
    if am:
        return {'guard': 'attributed', 'cue': am.group(0)[:60]}
    return None


def strength_of(text):
    for name in ('certain', 'causal', 'comparative', 'hedged'):
        m = STRENGTH[name].search(text)
        if m:
            return name, m.group(0)
    return 'none', ''


def strength_cues(text, level):
    return sorted(set(m.group(0).lower() for m in STRENGTH[level].finditer(text)))


def detect_design(methods_text):
    if not methods_text:
        return 'unknown', []
    obs = sorted(set(m.group(0).lower() for m in OBS_DESIGN.finditer(methods_text)))
    exp = sorted(set(m.group(0).lower() for m in EXP_DESIGN.finditer(methods_text)))
    if exp and not obs:
        return 'experimental', exp
    if obs and not exp:
        return 'correlational', obs
    if obs and exp:
        return 'mixed', obs + exp
    return 'unknown', []


def content_terms(text):
    terms = set()
    for m in re.finditer(r'[A-Za-z][A-Za-z\-]{3,}', text):
        w = m.group(0).lower().strip('-')
        if w in STOPWORDS or len(w) < 4:
            continue
        terms.add(w)
        if '-' in w:
            for part in w.split('-'):
                if len(part) >= 4 and part not in STOPWORDS:
                    terms.add(part)
    for m in re.finditer(r'[\u4e00-\u9fff]{2,}', text):
        run = m.group(0)
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in ('的是', '了这', '我们', '以及', '并且', '因此', '可以', '进行', '通过', '结果', '表明'):
                terms.add(bg)
    return terms


def extract_numbers(text):
    out = []
    for m in NUM_RE.finditer(text):
        raw = m.group(0)
        val = raw.replace(',', '')
        out.append({'raw': raw, 'value': val, 'percent': raw.endswith('%'), 'start': m.start(), 'end': m.end()})
    return out


def extract_sample_sizes(text):
    out = []
    for m in SAMPLE_RE.finditer(text):
        val = m.group(1) or m.group(2)
        if val:
            out.append({'n': int(val.replace(',', '')), 'raw': m.group(0), 'start': m.start(), 'end': m.end()})
    return out


def analyze_text(text):
    """Parse full manuscript text into sections, sentences, claims and guards."""
    sections = split_sections(text)
    sentences = []
    claims = []
    guards = []
    for sec in sections:
        if sec['role'] == 'backmatter':
            continue
        sents = split_sentences(sec['text'], sec['start'])
        for si, s in enumerate(sents, 1):
            sent = {
                'index': len(sentences) + 1,
                'section': sec['role'],
                'section_title': sec['title'],
                'section_index': si,
                'paragraph': s['paragraph'],
                'quote': s['quote'],
                'char_start': s['start'],
                'char_end': s['end'],
            }
            sentences.append(sent)
            g = classify_guard(s['quote'], sec['role'])
            strength, cue = strength_of(s['quote'])
            has_cue = bool(CLAIM_CUE.search(s['quote']))
            is_claim = (sec['role'] in CLAIM_ROLES and (has_cue or strength in ('certain', 'causal', 'comparative')
                        or (sec['role'] in ('abstract', 'results') and bool(NUM_RE.search(s['quote']))))) or sec['role'] == 'methods' and False
            if g:
                guards.append({'location': {'section': sec['role'], 'sentence_index': sent['section_index'], 'char_start': sent['char_start'], 'char_end': sent['char_end']},
                               'quote': sent['quote'], 'guard': g['guard'], 'cue': g['cue'], 'sentence': sent})
                sent['guard'] = g['guard']
                continue
            if is_claim:
                claim = {'id': 'C%02d' % (len(claims) + 1), 'location': {'section': sec['role'], 'sentence_index': sent['section_index'], 'char_start': sent['char_start'], 'char_end': sent['char_end']},
                         'quote': sent['quote'], 'strength': strength, 'strength_cue': cue, 'sentence': sent}
                claims.append(claim)
                sent['claim_id'] = claim['id']
                sent['strength'] = strength
    return {'sections': sections, 'sentences': sentences, 'claims': claims, 'guards': guards}


MANU_KEYS = ('manuscript', 'paper', 'paper_text', 'article', 'text', 'draft', 'full_text', 'content',
             'main_text', 'paper_content', 'source_text', 'document', 'fulltext', 'body_text')
REF_KEYS = ('references', 'bibliography', 'citations', 'reference_texts', 'reference_list', 'refs', 'references_text')


def _sections_to_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for s in value:
            if isinstance(s, str):
                parts.append(s)
            elif isinstance(s, dict):
                title = s.get('heading') or s.get('name') or s.get('title') or s.get('section') or ''
                body = s.get('text') or s.get('content') or s.get('body') or ''
                parts.append((title + '\n' if title else '') + str(body))
        return '\n\n'.join(parts)
    if isinstance(value, dict):
        for k in ('text', 'content', 'body', 'full_text'):
            if isinstance(value.get(k), str):
                return value[k]
        if isinstance(value.get('sections'), (list, dict)):
            return _sections_to_text(value['sections'])
        if all(isinstance(v, str) for v in value.values()) and value:
            return '\n\n'.join(str(k) + '\n' + v for k, v in value.items())
    return ''


def _norm_refs(value):
    out = []
    if isinstance(value, dict):
        for k, v in value.items():
            txt = _sections_to_text(v) if not isinstance(v, str) else v
            out.append({'id': str(k), 'text': txt})
    elif isinstance(value, list):
        for i, item in enumerate(value, 1):
            if isinstance(item, str):
                out.append({'id': 'R%d' % i, 'text': item})
            elif isinstance(item, dict):
                rid = item.get('id') or item.get('key') or item.get('ref') or ('R%d' % i)
                txt = item.get('text') or item.get('abstract') or item.get('content') or ''
                title = item.get('title') or ''
                out.append({'id': str(rid), 'text': (title + '. ' if title else '') + str(txt)})
    out.sort(key=lambda r: r['id'])
    return out


def _contract_fields(data):
    contract = data.get('output_contract') or data.get('contract') or {}
    fields = []
    if isinstance(contract, dict):
        for key in ('required_fields', 'fields', 'output_fields', 'must_include', 'keys'):
            val = contract.get(key)
            if isinstance(val, list):
                fields = [str(v) for v in val if isinstance(v, (str, int))]
                break
            if isinstance(val, dict):
                fields = [str(v) for v in val.keys()]
                break
        if not fields and contract and all(isinstance(v, (str, dict)) for v in contract.values()):
            fields = [str(k) for k in contract.keys()]
    elif isinstance(contract, list):
        fields = [str(v) for v in contract if isinstance(v, str)]
    return fields, contract


def load_case(path):
    """Load /input/case.json with tolerant aliases and readable diagnostics."""
    p = Path(path)
    info = {'ok': False, 'path': str(p), 'case_id': None, 'text': '', 'references': [], 'notes': [],
            'contract_fields': [], 'contract': {}, 'uncertainties': [], 'unchecked': [], 'materials': []}
    try:
        raw = p.read_bytes()
    except OSError as e:
        info['error'] = 'cannot read input file: %s' % e
        return info
    if not raw.strip():
        info['error'] = 'input file is empty'
        return info
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as e:
        info['error'] = 'input is not valid UTF-8 text (byte %d): %s' % (e.start, e.reason)
        return info
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        info['error'] = 'invalid JSON at line %d column %d: %s' % (e.lineno, e.colno, e.msg)
        return info
    if not isinstance(data, dict):
        info['error'] = 'case JSON must be an object, got %s' % type(data).__name__
        return info
    case_id = data.get('case_id') or data.get('caseId') or data.get('id')
    if case_id is None:
        info['uncertainties'].append({'item': 'case_id', 'reason': 'input has no case_id; used file stem', 'needs': 'confirm identifier with task.md'})
        case_id = p.stem
    info['case_id'] = str(case_id)
    manu = ''
    for key in MANU_KEYS:
        if key in data and data[key]:
            manu = _sections_to_text(data[key])
            if manu.strip():
                break
    refs_raw = None
    for key in REF_KEYS:
        if key in data and data[key]:
            refs_raw = data[key]
            break
    if refs_raw is not None:
        info['references'] = _norm_refs(refs_raw)
    if not manu.strip():
        cands = sorted(((len(v), str(k)) for k, v in data.items() if isinstance(v, str) and len(v) >= 800), reverse=True)
        if cands:
            manu = data[cands[0][1]]
            info['uncertainties'].append({'item': 'manuscript_field',
                                          'reason': 'no standard manuscript key found; used longest text field %r' % cands[0][1],
                                          'needs': 'confirm this field is the full manuscript text'})
    if isinstance(data.get('notes'), list):
        info['notes'] = [str(x) for x in data['notes']]
    mat_inline = data.get('materials')
    if isinstance(mat_inline, dict):
        for mk, mv in mat_inline.items():
            txt = mv if isinstance(mv, str) else _sections_to_text(mv)
            low = str(mk).lower()
            info['materials'].append({'name': str(mk), 'chars': len(txt), 'inline': True})
            if ('ref' in low or 'cite' in low or 'biblio' in low) and not info['references']:
                info['references'] = _norm_refs({str(mk): txt})
            elif not manu.strip() and ('paper' in low or 'manu' in low or 'draft' in low or 'article' in low):
                manu = txt
            else:
                info['notes'].append(txt)
    mat_dir = p.parent / 'materials'
    if mat_dir.is_dir():
        for f in sorted(mat_dir.iterdir()):
            if not f.is_file() or f.suffix.lower() not in ('.txt', '.md', '.json'):
                continue
            try:
                content = f.read_bytes().decode('utf-8-sig')
            except (OSError, UnicodeDecodeError) as e:
                info['unchecked'].append({'item': 'material:' + f.name, 'reason': 'unreadable text: %s' % e})
                continue
            name = f.name.lower()
            info['materials'].append({'name': f.name, 'chars': len(content)})
            if ('ref' in name or 'cite' in name or 'biblio' in name) and not info['references']:
                info['references'] = [{'id': 'file:' + f.name, 'text': content}]
            elif not manu.strip() and ('paper' in name or 'manu' in name or 'draft' in name or 'article' in name):
                manu = content
            else:
                info['notes'].append(content)
    fields, contract = _contract_fields(data)
    info['contract_fields'] = fields
    info['contract'] = contract if isinstance(contract, (dict, list)) else {}
    if not manu.strip():
        info['error'] = 'no manuscript text found in input keys %s or materials/' % (', '.join(MANU_KEYS),)
        return info
    if len(manu) > MAX_CHARS:
        info['unchecked'].append({'item': 'truncation', 'reason': 'manuscript longer than %d chars; review covers first %d chars only' % (MAX_CHARS, MAX_CHARS)})
        info['truncated'] = True
        manu = manu[:MAX_CHARS]
    info['text'] = manu.replace('\r\n', '\n').replace('\r', '\n')
    fields, contract = _contract_fields(data)
    info['contract_fields'] = fields
    info['contract'] = contract if isinstance(contract, (dict, list)) else {}
    info['ok'] = True
    info['data_keys'] = sorted(str(k) for k in data.keys())
    return info
