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
    ('counterfactual', re.compile(r'\b(?:would\s+(?:have\s+)?(?:be|been|lead|increase|decrease|result|improve|cause|reduce|'
                                  r'raise|lower|drive|affect|impact|prevent|worsen|contribute|make)|could\s+have|'
                                  r'had\s+we|if\s+(?:we|the|a|an)\b[^.]*\b(?:were|was|had|would))\b'
                                  r'|反事实|若能|本应|假如', re.I)),
    ('control', re.compile(r'\b(?:control\s+group|negative\s+control|positive\s+control|placebo|sham\s+control|'
                          r'untreated\s+control|对照组|空白对照|阴性对照)\b', re.I)),
    ('limitation', re.compile(r'\b(?:limitations?|caveat|shortcomings?|weakness(?:es)?|drawbacks?|our\s+study\s+cannot|'
                              r'we\s+do\s+not\s+(?:claim|measure)|cannot\s+rule\s+out|future\s+work\s+should|'
                              r'caution\s+is\s+warranted)\b'
                              r'|(?:results?|findings?|observations?)\s+should\s+be\s+interpreted\s+(?:with\s+)?caution\b'
                              r'|局限|不足|尚不能|无法排除|不无局限', re.I)),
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
# Consensus/established-knowledge framing; guarded only when the sentence carries no
# contrastive author-result clause (see own_result_after_contrast).
CONSENSUS_ATTR = re.compile(
    r'\b(?:it\s+(?:is|was|has\s+(?:long\s+|now\s+|widely\s+|generally\s+|also\s+)?been)\s+'
    r'(?:(?:also|further|widely|generally|commonly|broadly|universally|long|now|well)[\s-]+){0,3}'
    r'(?:established|known|recognized|recognised|accepted|documented|acknowledged|agreed)\b'
    r'|\b(?:is|are|was|were)\s+(?:a\s+|an\s+)?well[-\s](?:established|known|recognized|recognised|accepted|documented|acknowledged)\b'
    r'|\b(?:is|are)\s+(?:widely|generally|commonly|broadly|universally|increasingly)\s+'
    r'(?:recognized|recognised|accepted|acknowledged|established|known|documented|believed|thought|considered)\b'
    r'|(?:the\s+)?(?:role|importance|value|benefit|benefits|effect|effects|impact|association|link|relationship|contribution)\s+'
    r'of\s+[^,.;]{1,60}?\s+(?:is|are)\s+(?:well|widely|generally|commonly|broadly|universally|increasingly|now)\s+'
    r'(?:established|known|recognized|recognised|accepted|acknowledged|documented|supported)\b'
    r'|\bwell[-\s](?:established|known|recognized|recognised|accepted|documented|acknowledged)\s+'
    r'(?:causes?|risk\s+factors?|determinants?|predictors?|confounders?|contributors?|markers?|targets?|mechanisms?)\b'
    r'|众所周知|(?:人们)?公认)', re.I)
CONTRAST = re.compile(r'\b(?:but|however|nevertheless|nonetheless|yet|whereas|while|although|though)\b', re.I)
AUTHOR_RESULT = re.compile(
    r'\b(?:we|our|us)\b[^.;]{0,80}?\b(?:show|shows|showed|shown|demonstrate|demonstrates|demonstrated|find|finds|found|'
    r'reveal|reveals|revealed|confirm|confirms|confirmed|prove|proves|proved|establish|establishes|established|'
    r'report|reports|reported|observe|observed|conclude|concludes|concluded|identify|identifies|identified)\b'
    r'|\b(?:this|the\s+present|the\s+current|these|our)\s+(?:study|analysis|trial|results?|findings?|data)\b'
    r'[^.;]{0,60}?\b(?:show|shows|showed|demonstrate|demonstrates|demonstrated|find|finds|found|reveal|reveals|revealed|'
    r'confirm|confirms|confirmed|prove|proves|proved|establish|establishes|established|indicate|indicates|indicated)\b'
    r'|我们发现|结果表明|结果显示|本研究表明|本研究证实|本研究发现', re.I)


def own_result_after_contrast(text):
    """True when a guarded-looking sentence also states the authors' own result after a contrast."""
    return bool(CONTRAST.search(text) and AUTHOR_RESULT.search(text))
# Forward-looking sentences: proposals for future work, not assertions about this study's data.
FUTURE_WORK = re.compile(
    r'\b(?:future|further|additional|more|larger(?:[-\s]scale)?|longer[-\s]term|upcoming)\s+'
    r'(?:studies|study|research|work|trials?|experiments?|investigations?|analyses|analysis)\b[^.]{0,80}?\b'
    r'(?:are|is|will\s+be|would\s+be|should\s+be|must\s+be|need(?:s)?|need(?:s)?\s+to\s+be|remain(?:s)?|needed|required|warranted|necessary|'
    r'should|will|would|must|may|might|to\s+(?:confirm|verify|validate|replicate|test|examine|explore|investigate|clarify|determine|assess|evaluate|establish|address|extend|understand|elucidate))\b'
    r'|\b(?:these|such|our|the|current|present|this)\s+(?:findings?|results?|observations?|data|conclusions?|hypothes[ie]s?|effects?|associations?|estimates?)\s+'
    r'(?:need|needs|require|requires|warrant|warrants|should\s+be|must\s+be|remain\s+to\s+be|await)\s+(?:to\s+be\s+)?'
    r'(?:confirmed|verified|validated|replicated|tested|examined|further\s+(?:investigated|examined|tested|validated|studied)|investigated|evaluated|assessed|checked)\b'
    r'|\b(?:remains?|remain)\s+to\s+be\s+(?:confirmed|verified|validated|replicated|tested|determined|established|seen|shown|investigated|elucidated|examined|assessed|resolved|answered|addressed|clarified)\b'
    r'|\b(?:should|must|need\s+to|needs\s+to|ought\s+to|warrants?)\s+be\s+(?:further\s+)?(?:confirmed|verified|validated|replicated|tested|investigated|examined|evaluated|explored|clarified|assessed|determined|established)\s+'
    r'(?:in|by|with|using|through|before|across|among)\b'
    r'|\b(?:we|researchers|investigators|authors|it)\s+(?:call\s+for|recommend|suggest|urge|advocate)\s+(?:that\s+)?(?:future|further|additional|more|larger)\s+(?:studies|research|work|trials?|investigations?|analyses)\b'
    r'|\b(?:would|will)\s+be\s+(?:valuable|useful|warranted|needed|interesting|informative)\s+to\s+(?:test|examine|explore|investigate|confirm|verify|determine|evaluate|assess|replicate|extend)\b'
    r'|\b(?:trials?|studies|study|research|experiments?|work|investigation|analyses|analysis|evidence)\s+(?:is|are|will\s+be|would\s+be)\s+(?:needed|required|warranted|necessary)\s+to\s+(?:confirm|verify|validate|replicate|test|examine|explore|investigate|clarify|determine|assess|evaluate|establish|address|extend|understand|elucidate)\b'
    r'|\b(?:is|would\s+be|seems?)\s+premature\s+to\s+(?:conclude|infer|determine|assess)\b'
    r'|\b(?:is|are|was|were)\s+beyond\s+the\s+scope\s+of\s+this\s+(?:study|paper|work|article|analysis|review)\b'
    r'|\b(?:we\s+)?(?:did\s+not|have\s+not|have\s+not\s+yet|had\s+not|were\s+unable\s+to|could\s+not)\s+(?:examine|test|assess|evaluate|investigate|address|determine|explore|measure|include|adjust\s+for|account\s+for|confirm|verify)\b'
    r'|\b(?:has|have|had)\s+not\s+(?:yet\s+)?been\s+(?:examined|tested|assessed|evaluated|investigated|explored|addressed|established|confirmed|validated|replicated)\b'
    r'|\bnot\s+yet\s+(?:examined|tested|assessed|evaluated|investigated|explored|addressed|established|confirmed|validated|replicated)\b'
    r'|\byet\s+to\s+be\s+(?:confirmed|established|determined|tested|validated)\b'
    r'|\b(?:needs?|requires?|warrants?|merits?)\s+(?:further|additional)\s+(?:study|research|work|investigation|examination|validation|attention)\b'
    r'|有待(?:进一步)?(?:研究|证实|验证|检验|确认|探讨|明确|揭示|考察)|(?:未来|今后|后续|将来)(?:进一步)?的?(?:研究|工作|试验|实验|探索)'
    r'|尚(?:需|待)(?:进一步)?(?:研究|证实|验证|检验|确认|探讨|明确)|还需(?:要)?(?:进一步)?(?:研究|验证|证实|检验|确认)'
    r'|需要(?:进一步|更大样本|多中心|前瞻性|随机对照|长期|更多)(?:的)?(?:研究|试验|实验|验证|证实)'
    r'|(?:本|该|此)?研究(?:需要|尚需|仍需)(?:进一步)?(?:证实|验证|检验|确认)|超出(?:了)?(?:本|该)研究(?:的)?范围', re.I)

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


def _strip_emph(s):
    return s.strip().strip('*_` ').strip()


def _role_for_title(title):
    low = _strip_emph(title).lower()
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
        return _strip_emph(m.group(2)), len(m.group(1))
    if len(s) <= 70:
        m = re.match(r'^(\d+(?:\.\d+)*)[.)]?\s+(.{1,58})$', s)
        if m and not s.endswith(('.', ',', ';', '。', '，')):
            t = _strip_emph(m.group(2))
            if t and (t[0].isupper() or '\u4e00' <= t[0] <= '\u9fff' or _role_for_title(t)) \
                    and len(t.split()) <= 8 and not re.search(r'[,;]', t):
                return s, 1 + m.group(1).count('.')
        if _role_for_title(s) and (s.endswith(':') or s.isupper() or len(s.split()) <= 4
                                   or re.match(r'^[\u4e00-\u9fff]{2,8}$', s)) \
                and not s.endswith(('.', ',', ';', '。', '，', '?', '？', '!', '！')):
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
            raw = _strip_emph(re.sub(r'^(?:#{1,6}\s+|\d+(?:\.\d+)*[.)]?\s+)', '', title))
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
    if not own_result_after_contrast(text):
        km = CONSENSUS_ATTR.search(text)
        if km:
            return {'guard': 'attributed', 'cue': km.group(0)[:60]}
        fm = FUTURE_WORK.search(text)
        if fm:
            return {'guard': 'future_work', 'cue': fm.group(0)[:60]}
    return None


# Spans whose wording looks like certainty/causation but does not assert this study's claim:
# evidential pointers (Figure/Table, "as shown in"), idioms ("prove useful", "cause of death"),
# interrogative "whether" clauses, consensus/attribution clauses and explicit denials of evidence or causation.
# Spans stop at commas/semicolons/periods, contrastive conjunctions and new author-result clauses, so a real
# claim after a contrast ("... not cause X, but Y causes Z" / "... and our results demonstrate ...") is kept.
_SEG = (r'(?:(?!\b(?:but|however|yet|whereas|while|although|though)\b'
        r'|\band\s+(?:we|our|us|found|showed|shows?|observed|revealed|confirmed|reported|'
        r'the\s+(?:results?|findings?|data)|these\s+(?:results?|findings?)))[^,.;])*')
_ZSEG = r'(?:(?!但|然而|不过|却)[^。；])*'
FUTURE_WORK_SPAN = re.compile(r'(?:' + FUTURE_WORK.pattern + r')' + _SEG, re.I)
NON_ASSERTION = [re.compile(p, re.I) for p in (
    r'\bas\s+(?:shown|demonstrated|illustrated|evidenced|indicated|confirmed|suggested|reported|described|detailed|discussed|noted|seen|depicted|presented|summari[sz]ed|outlined)\s+(?:in|by)\b' + _SEG,
    r'\b(?:figures?|figs?\.?|tables?|图|表)\s*S?\d+[A-Za-z]?(?:\s*[A-Za-z])?\s+(?:shows?|showed|shown|demonstrates?|demonstrated|illustrates?|illustrated|reveals?|revealed|presents?|presented|summari[sz]es?|summari[sz]ed|depicts?|depicted|indicates?|indicated|confirms?|confirmed|suggests?|suggested)\b',
    r'\bproof[-\s]of[-\s](?:concept|principle|mechanism)\b',
    r'\b(?:may|might|could|can|will|would|to)\s+prove\s+(?:to\s+be\s+)?(?:useful|valuable|effective|beneficial|important|helpful|promising|superior|successful|safe|feasible)\b',
    r'\bprove[sd]?\s+to\s+be\b',
    r'\b(?:the\s+)?(?:leading\s+|major\s+|primary\s+|main\s+|common\s+|underlying\s+)?causes?\s+of\s+(?:death|mortality|morbidity|disability|hospitali[sz]ation|injury|disease\s+burden)\b',
    r'\b(?:the|our|these|such|its|their|my)\s+results?\s+in\b',
    r'\bresults?\s+in\s+(?:Table|Fig(?:ure)?s?\.?)\b',
    r'\b(?:whether|if)\b' + _SEG,
    r'\bno\s+(?:clear\s+|direct\s+|strong\s+|conclusive\s+|convincing\s+|significant\s+)?evidence\s+(?:that|for|of)\b' + _SEG,
    r'\b(?:cannot|can\s+not|could\s+not|unable\s+to)\s+(?:rule\s+out|prove|confirm|establish|demonstrate|determine|exclude|verify|infer)\b' + _SEG,
    r'\bnot\s+(?:a\s+)?proof\b' + _SEG,
    r'\bnot\s+necessarily\b' + _SEG,
    r'\bnot\s+(?:always|uniquely|by\s+itself|sufficient\s+to|in\s+itself)\b' + _SEG,
    r'\b(?:does|do|did|can|could|will|would|may|might|is|are|was|were|has|have|had)\s+not\s+(?:always\s+|directly\s+|necessarily\s+|by\s+itself\s+|in\s+itself\s+|alone\s+)?(?:cause|lead\s+to|result\s+in|drive|increase|decrease|reduce|raise|lower|affect|impact|explain|predict|determine|contribute\s+to|imply|indicate|mean|suggest|show|prove|confirm|establish|demonstrate|guarantee|depend\s+on)\b' + _SEG,
    r"\b(?:doesn't|don't|didn't|won't|wouldn't|can't|cannot|couldn't|isn't|aren't|wasn't|weren't|hasn't|haven't|hadn't)\s+(?:always\s+|directly\s+|necessarily\s+|by\s+itself\s+|alone\s+)?(?:cause|lead\s+to|result\s+in|drive|increase|decrease|reduce|raise|lower|affect|impact|explain|predict|determine|contribute\s+to|imply|indicate|mean|suggest|show|prove|confirm|establish|demonstrate|guarantee)\b" + _SEG,
    r'\b(?:cannot|can\s+not|could\s+not|unable\s+to|not\s+able\s+to)\s+(?:establish|infer|determine|conclude|demonstrate|prove)\s+(?:a\s+)?caus(?:e|al|ality)\b' + _SEG,
    r'\bcausal\s+(?:relationship|association|link|effect|inference|direction|role)\s+(?:cannot|can\s+not|could\s+not|should\s+not)\s+be\s+(?:established|inferred|determined|drawn|made|assessed|ruled\s+out|assumed)\b' + _SEG,
    r'\bnot\s+causal(?:ly)?\b' + _SEG,
    r'\b(?:is|are|was|were)\s+not\s+(?:due\s+to|because\s+of|caused\s+by|attributable\s+to|the\s+cause)\b' + _SEG,
    r'(?:并不能|不能|无法|不可|难以|尚不能|不足以)(?:说明|表明|证明|证实|推断|确定|得出|判断|区分|排除)' + _ZSEG,
    r'(?:并非|并非是|不等同于|不等于|不代表|未必|不一定|并不必然|不必然)(?:导致|引起|造成|表明|说明|意味着|是因果|存在因果)' + _ZSEG,
    r'(?:没有|无)(?:足够)?(?:的)?证据(?:表明|显示|证明|支持)?' + _ZSEG,
    r'未见(?:明显)?(?:因果|证据)' + _ZSEG,
    r'(?:相关|关联|相关性)(?:(?!但|然而|不过|却)[^。；]){0,10}(?:不等于|并非|不代表|不能说明)' + _ZSEG,
    r'(?:\bit\s+(?:is|was|has\s+(?:long\s+|now\s+|widely\s+|generally\s+|also\s+)?been)\s+'
    r'(?:(?:also|further|widely|generally|commonly|broadly|universally|long|now|well)[\s-]+){0,3}'
    r'(?:established|known|recognized|recognised|accepted|documented|acknowledged|agreed)\b'
    r'|\b(?:is|are|was|were)\s+(?:a\s+|an\s+)?well[-\s](?:established|known|recognized|recognised|accepted|documented|acknowledged)\b'
    r'|\b(?:is|are)\s+(?:widely|generally|commonly|broadly|universally|increasingly)\s+'
    r'(?:recognized|recognised|accepted|acknowledged|established|known|documented|believed|thought|considered)\b)' + _SEG,
    r'(?:\b(?:the\s+)?(?:role|importance|value|benefit|benefits|effect|effects|impact|association|link|relationship|contribution)\s+'
    r'of\s+[^,.;]{1,60}?\s+(?:is|are)\s+(?:well|widely|generally|commonly|broadly|universally|increasingly|now)\s+'
    r'(?:established|known|recognized|recognised|accepted|acknowledged|documented|supported)\b)' + _SEG,
    r'\bwell[-\s](?:established|known|recognized|recognised|accepted|documented|acknowledged)\s+'
    r'(?:causes?|risk\s+factors?|determinants?|predictors?|confounders?|contributors?|markers?|targets?|mechanisms?)\b',
    r'(?:众所周知|(?:人们)?公认)' + _ZSEG,
)]


def assertion_text(text):
    """Blank out non-assertive spans so strength cues only reflect the sentence's own claim."""
    out = text
    for pat in NON_ASSERTION:
        out = pat.sub(' ', out)
    out = FUTURE_WORK_SPAN.sub(' ', out)
    return out


def strength_of(text):
    scan = assertion_text(text)
    for name in ('certain', 'causal', 'comparative', 'hedged'):
        m = STRENGTH[name].search(scan)
        if m:
            return name, m.group(0)
    return 'none', ''


def strength_cues(text, level):
    return sorted(set(m.group(0).lower() for m in STRENGTH[level].finditer(assertion_text(text))))


# Unambiguous manipulation markers; used to decide whether a methods section that mentions
# both observational and experimental wording is genuinely mixed or just observational
# (e.g. "we performed a retrospective cohort study" or "patients were treated with X").
EXP_STRONG = re.compile(
    r'\b(?:randomi[sz]ed|randomly\s+(?:assigned|allocated)|controlled\s+trial|placebo[-\s]controlled|'
    r'(?:intervention|treatment|experimental)\s+(?:group|arm|condition)|'
    r'knockout\s+(?:mice|rats|animals|cells)|knock[-\u2010-\u2015]?out\s+(?:mice|rats|animals|cells)|'
    r'wild[-\s]type\s+(?:mice|rats|animals|cells)|in\s+vivo\s+(?:experiment|treatment|infusion|injection)|'
    r'in\s+vitro\s+(?:experiment|assay|culture)|cell\s+culture|cultured\s+cells|primary\s+culture|'
    r'we\s+(?:randomly\s+)?(?:assigned|administered|treated|injected|immunized|transfected|implanted|infused|sacrificed)\b|'
    r'we\s+conducted\s+(?:a\s+|an\s+)?(?:randomi[sz]ed|experiment|animal|in\s+vivo|in\s+vitro)|'
    r'(?:mice|rats|animals|monkeys|pigs|zebrafish|cells)\s+(?:were|was)\s+(?:randomly\s+)?(?:assigned|divided|treated|administered|'
    r'injected|immunized|housed|fed|sacrificed|killed|anesthetized|anesthetised|subjected|exposed|transfected|cultured|stimulated|infused))\b'
    r'|随机(?:分组|对照)|干预(?:试验|组)|对照实验|实验组|细胞培养|动物实验|小鼠(?:随机|分组)', re.I)


def detect_design(methods_text):
    if not methods_text:
        return 'unknown', []
    obs = sorted(set(m.group(0).lower() for m in OBS_DESIGN.finditer(methods_text)))
    exp = sorted(set(m.group(0).lower() for m in EXP_DESIGN.finditer(methods_text)))
    strong = sorted(set(m.group(0).lower() for m in EXP_STRONG.finditer(methods_text)))
    if exp and not obs:
        return 'experimental', exp
    if obs and not exp:
        return 'correlational', obs
    if obs and exp:
        if strong:
            return 'mixed', strong + [x for x in obs if x not in strong] + [x for x in exp if x not in strong and x not in obs]
        return 'correlational', obs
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


def _parse_ref_string(text):
    """Split a raw references blob ("1. Smith J. ... 2. Lee K. ...") into numbered entries."""
    text = text.strip()
    if not text:
        return []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    line_items = []
    for ln in lines:
        m = re.match(r'^(?:\[\s*(\d{1,3})\s*\]|(\d{1,3})[.)])\s*(.+)$', ln)
        if m:
            line_items.append([m.group(1) or m.group(2), m.group(3)])
        elif line_items:
            line_items[-1][1] += ' ' + ln
        else:
            line_items.append([None, ln])
    if len(line_items) > 1 and all(it[0] for it in line_items):
        return [{'id': 'R' + it[0], 'number': int(it[0]), 'text': it[1].strip()} for it in line_items]
    marks = []
    for m in re.finditer(r'(?:^|(?<=[\s;]))\[?(\d{1,3})[\].)]\s+(?=\S)', text):
        num = int(m.group(1))
        if num == len(marks) + 1:
            marks.append((num, m.start(), m.end()))
    if len(marks) >= 2:
        res = []
        for i, (num, ms, me) in enumerate(marks):
            nxt = marks[i + 1][1] if i + 1 < len(marks) else len(text)
            res.append({'id': 'R%d' % num, 'number': num, 'text': text[me:nxt].strip()})
        return res
    return []


def _norm_refs(value):
    out = []
    if isinstance(value, str):
        parsed = _parse_ref_string(value)
        if parsed:
            return sorted(parsed, key=lambda r: r['id'])
        return [{'id': 'R1', 'text': value.strip()}] if value.strip() else []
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
        for key in ('required_fields', 'fields', 'output_fields', 'must_include', 'keys',
                    'required_outputs', 'required', 'expected_fields', 'output_keys'):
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
    pdfs = []
    for dk, dv in data.items():
        if isinstance(dv, str) and dv.strip().lower().endswith('.pdf'):
            pdfs.append(dv.strip().replace('\\', '/').rsplit('/', 1)[-1][:80] or str(dk))
            info['unchecked'].append({'item': 'material:' + str(dk),
                                      'reason': 'input points to a PDF (%s); PDF text is not extracted automatically' % pdfs[-1]})
    mat_inline = data.get('materials')
    if isinstance(mat_inline, dict):
        for mk, mv in mat_inline.items():
            raw_txt = mv if isinstance(mv, str) else None
            if raw_txt is not None and (raw_txt.startswith('%PDF-')
                                        or (raw_txt.strip().lower().endswith('.pdf') and len(raw_txt) < 300)):
                pdfs.append(str(mk))
                info['materials'].append({'name': str(mk), 'chars': 0, 'inline': True, 'pdf': True})
                info['unchecked'].append({'item': 'material:' + str(mk),
                                          'reason': 'material is a PDF or PDF path; PDF text is not extracted automatically'})
                continue
            txt = mv if isinstance(mv, str) else _sections_to_text(mv)
            low = str(mk).lower()
            info['materials'].append({'name': str(mk), 'chars': len(txt), 'inline': True})
            if ('ref' in low or 'cite' in low or 'biblio' in low) and not info['references']:
                info['references'] = _norm_refs(txt)
            elif not manu.strip() and ('paper' in low or 'manu' in low or 'draft' in low or 'article' in low):
                manu = txt
            else:
                info['notes'].append(txt)
    mat_dir = p.parent / 'materials'
    if mat_dir.is_dir():
        for f in sorted(mat_dir.iterdir()):
            if not f.is_file():
                continue
            suf = f.suffix.lower()
            if suf in ('.pdf', '.doc', '.docx', '.png', '.jpg', '.jpeg', '.tif', '.tiff'):
                pdfs.append(f.name)
                info['unchecked'].append({'item': 'material:' + f.name,
                                          'reason': 'binary material (%s) is not parsed automatically; extract its text first' % suf})
                continue
            if suf not in ('.txt', '.md', '.json'):
                continue
            try:
                content = f.read_bytes().decode('utf-8-sig')
            except (OSError, UnicodeDecodeError) as e:
                info['unchecked'].append({'item': 'material:' + f.name, 'reason': 'unreadable text: %s' % e})
                continue
            name = f.name.lower()
            info['materials'].append({'name': f.name, 'chars': len(content)})
            if ('ref' in name or 'cite' in name or 'biblio' in name) and not info['references']:
                info['references'] = _norm_refs(content)
            elif not manu.strip() and ('paper' in name or 'manu' in name or 'draft' in name or 'article' in name):
                manu = content
            else:
                info['notes'].append(content)
    fields, contract = _contract_fields(data)
    info['contract_fields'] = fields
    info['contract'] = contract if isinstance(contract, (dict, list)) else {}
    if not manu.strip():
        if pdfs:
            info['error'] = ('no plain-text manuscript found; PDF input(s) present (%s) - extract the text layer '
                             '(pdf-to-text or OCR helper) into UTF-8 text and provide it as the manuscript field'
                             % ', '.join(str(x) for x in pdfs[:5]))
        else:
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
