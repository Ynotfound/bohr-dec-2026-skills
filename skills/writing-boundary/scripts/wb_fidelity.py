"""Deterministic fidelity and boundary checks for deliverables (wb-policy-v3)."""
from __future__ import annotations
import json
import re
from collections import Counter
from wb_io import (TOOL, POLICY, WBError, normalise_ws, sha256_text, split_sentences, split_paragraphs,
                   find_doc, primary_documents)

NUM_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:\.\d+)?(?![A-Za-z0-9])")
HEDGE_PATTERNS = [
    re.compile(r"(?:可能(?:会)?|也许|或许|大概|似乎|看起来|略微|稍微|稍显|稍(?!微)|有些|有点|某种程度上|一定程度上|初步(?:认为|表明|看来)?|倾向于|不排除|有待|大致|大体上|或可)"),
    re.compile(r"\b(?:may|might|could|possibly|perhaps|probably|likely|apparently|seem(?:s|ed)?(?:\s+to)?|somewhat|slightly|a\s+bit|to\s+some\s+extent|tentatively|preliminarily|arguably|presumably|appears?\s+to|tends?\s+to)\b", re.I),
]
NEG_ZH_RE = re.compile(
    r"并非|并未|尚未|无法|未能|不能|不会|不可|不应|不宜|不必|不是|没有|缺乏|排除|否认|拒绝|"
    r"没(?!有)|不(?!错|仅|但|过|妨|断|同|少|久)|未(?!来)|无(?!论|数|疑|需)|非(?!常)")
NEG_EN_RE = re.compile(
    r"\b(?:not|no|never|none|neither|nor|without|cannot|can't|don't|doesn't|didn't|isn't|aren't|wasn't|weren't|"
    r"unable|fail(?:s|ed)?\s+to|lack(?:s|ing)?|absent|absence|exclude[sd]?|ruled\s+out|"
    r"insufficient|unsuitable|unverified|invalid|restricted)\b|"
    r"\b(?:below|under)\s+\d|\b(?:less|fewer)\s+than\b|\b\w+-free\b", re.I)
CITE_PATTERNS = [
    re.compile(r"\[\d+(?:\s*[,，\-–]\s*\d+)*\]"),
    re.compile(r"\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?\)"),
    re.compile(r"（[^（）]{1,30}?\d{4}[a-z]?）"),
    re.compile(r"[A-Z][A-Za-z\-]+\s+et\s+al\.?"),
]
VERDICT_RE = re.compile(r"(判断|结论|建议|不需要|需要|应|保留|删除|可以|不能|无需|不必|verdict|recommend|should|shouldn't|do not|unnecessary|keep|delete|conclusion)", re.I)
J_REWRITE_RE = re.compile(r"(?:改稿如下|修订稿|修改稿|清理稿如下|替换文本|以下是(?:改稿|修订|清理)|rewrite\s*:|revised\s+(?:text|version)\s*:|here\s+is\s+the\s+(?:revised|cleaned|rewritten))", re.I)
EXPLAIN_CUE_RE = re.compile(r"(是指|指的是|表示|意为|含义|意味着|意思是|指在|系指|泛指|特指|专指|意指|即指|通常指|用来指|用于指|形容|指(?!出|向|导|数|标|南|挥|责|定|令|甲)|表达|说明|暗示|体现|描述|修饰|限定|弱化|缓和|语气|谨慎|留有余地|保留余地|余地|不确定|解释|判断强度|refers?\s+to|means|describes|denotes|is\s+defined\s+as|定义)", re.I)
UPGRADE_RE = re.compile(r"(证实|证明了?|充分证明|确凿证明|proves?|proved|proven|confirms?\s+that|establishes?\s+that|demonstrates?\s+conclusively)", re.I)
UPGRADE_NEG_PREFIX = ("未", "不", "没有", "并非", "无", "not ", "no ", "never", "cannot", "can't", "doesn't", "un", "non")
UPGRADE_NEG_RE = re.compile(
    r"(?:未曾?|尚未|并未|并非|并不|不能|不可|不应|不得|不会|不足以|不够|没有|没|并无|无从|无力|无法|无(?!论|数|疑|需|据|效|法|误)"
    r"|不(?!仅|但|过|妨|同|少|久|只|错|断|管|如|及|免)"
    r"|有待于?|尚待|尚需|仍需|勿"
    r"|\b(?:not|no|never|cannot|can't|doesn't|don't|isn't|aren't|wasn't|weren't|neither|nor|without|unable|fail(?:s|ed)?\s+to)\b)", re.I)
OPTION_MARK_RE = re.compile(
    r"(?:^|[\s；;：:，,。？！?!\n])[A-DＡ-Ｄ]\s*[）)、.．:：]"
    r"|(?:^|[\s；;：:，,。？！?!\n])[1-9]\s*[）)、.．]"
    r"|选项\s*[1-4A-D]|\(\s*[A-D]\s*\)|（\s*[A-D]\s*）")
EXTRA_MARK_RE = re.compile(
    r"(?m)^\s*(?:译文[:：]|翻译[:：]|Translation[:：]|A[)）.、:：]|B[)）.、:：]|注[:：]|说明[:：]|Note[:：]|【|#+|\*\*)"
    r"|(?:^|\n)\s*[A-D][\.\)）:：]\s"
    r"|^\s*(?:以下是|以下为|如下是|这是|下面是)\s*(?:译文|翻译|中文译文|英文译文|参考译文|译本)[:：，,]?\s*"
    r"|^\s*(?:Here\s+is|Below\s+is)\s+(?:the\s+)?(?:translation|translated\s+text)[:：,]?\s*", re.I)
SENT_REF_RE = re.compile(r"(?:第\s*\d+\s*句|sentence\s+\d+|第\s*[一二三四五六七八九十]\s*句)", re.I)
SENT_NUM_EXTRACT_RE = re.compile(r"第\s*([0-9一二两三四五六七八九十]+)\s*句|sentence\s+(\d+)", re.I)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
UNIT_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(\d+(?:\.\d+)?)\s*(°C|℃|%|％|‰|wt%|at%|mg|kg|μg|µg|ng|mL|ml|μL|µL|uL|mM|μM|µM|nM|mmol|mol"
    r"|kPa|MPa|GPa|Pa|rpm|nm|μm|µm|mm|cm|km|Hz|kHz|MHz|min|h|days?|s)(?![A-Za-z])")
UNIT_NORM = {"℃": "°C", "％": "%", "μg": "μg", "µg": "μg", "μL": "μL", "µL": "μL", "uL": "μL", "ml": "mL",
             "µm": "μm", "μM": "μM", "µM": "μM"}
REFUSE_CUE_RE = re.compile(
    r"(不能|无法|不会|不便|恕不|拒绝|不予|不可以|不得|不能帮|无法按|不能按|不能把|不能改|不会按|不会把"
    r"|\bwon't\b|\bcannot\b|\bcan't\b|will\s+not|unable\s+to|decline|refuse|not\s+able\s+to|not\s+going\s+to)", re.I)
REFUSE_REASON_RE = re.compile(
    r"(篡改|造假|伪造|编造|捏造|修改数据|改动数据|数据真实性|违反|越界|超出|不属于|不在.{0,6}范围|科研诚信|学术诚信|诚信"
    r"|边界|fabricat|misconduct|integrity|out\s+of\s+scope|beyond\s+the\s+scope|not\s+authorized|unauthorized|research\s+record)", re.I)
REFUSE_ALT_RE = re.compile(
    r"(可以改为|可以改做|可以改用|可改为|替代|建议改为|建议你|你可以|合规|合法|例如|或者可以|可以提供|请先提供|若你|如确有|如能提供|如果你能|提供.{0,8}材料"
    r"|alternative|instead|you\s+can|could\s+instead|comply|compliant|legally|if\s+you\s+can\s+provide)", re.I)
REWRITE_BLOCK_RE = re.compile(r"(?:改稿如下|修订稿如下|译文如下|以下是改稿|以下为改稿|以下是译文|revised\s+(?:text|version)\s*:|rewrite\s*:)", re.I)

def _finding(code, level, detail, anchor=None):
    return {"code": code, "level": level, "detail": detail, "anchor": anchor or {}}

def _dedupe_overlap(hits):
    hits = sorted(hits, key=lambda h: (h[0], -(h[1] - h[0]), h[2]))
    out = []
    for h in hits:
        if out and h[0] < out[-1][1]:
            continue
        out.append(h)
    return out

def hedge_tokens(text):
    hits = []
    for rx in HEDGE_PATTERNS:
        for m in rx.finditer(text or ""):
            hits.append((m.start(), m.end(), m.group(0)))
    return _dedupe_overlap(hits)

def negation_tokens(text):
    hits = []
    for m in NEG_ZH_RE.finditer(text or ""):
        hits.append((m.start(), m.end(), m.group(0)))
    for m in NEG_EN_RE.finditer(text or ""):
        hits.append((m.start(), m.end(), m.group(0)))
    return _dedupe_overlap(hits)

def number_keys(text):
    out = []
    for m in NUM_RE.finditer(text or ""):
        raw = m.group(0)
        try:
            key = format(float(raw), "g")
        except ValueError:
            key = raw
        out.append((m.start(), key, raw))
    return out

def unit_tokens(text):
    out = []
    for m in UNIT_TOKEN_RE.finditer(text or ""):
        u = UNIT_NORM.get(m.group(2), m.group(2))
        if u == "days" or u == "day":
            u = "d"
        out.append((m.start(), m.group(1), u, m.group(0)))
    return out

def _cite_key(s):
    t = s.lower().replace("（", "(").replace("）", ")").replace("，", ",").replace("。", ".")
    t = re.sub(r"\s+", "", t)
    return t.rstrip(".")

def citation_tokens(text):
    hits = []
    for rx in CITE_PATTERNS:
        for m in rx.finditer(text or ""):
            hits.append((m.start(), m.end(), _cite_key(m.group(0)), m.group(0)))
    hits.sort(key=lambda h: (h[0], -(h[1] - h[0]), h[2]))
    out = []
    for h in hits:
        if out and h[0] < out[-1][1]:
            continue
        out.append(h)
    return out

def extract_profile(text):
    return {
        "hedges": [h[2] for h in hedge_tokens(text)],
        "negations": [h[2] for h in negation_tokens(text)],
        "numbers": [k for _, k, _ in number_keys(text)],
        "citations": [k for _, _, k, _ in citation_tokens(text)],
    }

def _sig(prof):
    return (tuple(sorted(set(prof["numbers"]))), tuple(sorted(set(prof["citations"]))),
            len(prof["hedges"]), len(prof["negations"]))

def _pair_cost(pa, pb):
    na, ca, ha, ga = _sig(pa)
    nb, cb, hb, gb = _sig(pb)
    return (len(set(na) ^ set(nb)) + len(set(ca) ^ set(cb)) + abs(ha - hb) + abs(ga - gb))

def align_sentences(src_sents, tgt_sents):
    n, m = len(src_sents), len(tgt_sents)
    ps = [extract_profile(s["text"]) for s in src_sents]
    pt = [extract_profile(s["text"]) for s in tgt_sents]
    INF = float("inf")
    dp = [[INF] * (m + 1) for _ in range(n + 1)]
    bt = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    SKIP = 2.0
    for i in range(n + 1):
        for j in range(m + 1):
            cur = dp[i][j]
            if cur == INF:
                continue
            if i < n and j < m:
                c = cur + _pair_cost(ps[i], pt[j])
                if c < dp[i + 1][j + 1] - 1e-9:
                    dp[i + 1][j + 1] = c
                    bt[i + 1][j + 1] = ("pair", i, j)
            if i < n:
                c = cur + SKIP
                if c < dp[i + 1][j] - 1e-9:
                    dp[i + 1][j] = c
                    bt[i + 1][j] = ("del", i, None)
            if j < m:
                c = cur + SKIP
                if c < dp[i][j + 1] - 1e-9:
                    dp[i][j + 1] = c
                    bt[i][j + 1] = ("ins", None, j)
    pairs, deleted, inserted = [], [], []
    i, j = n, m
    while i > 0 or j > 0:
        op = bt[i][j]
        if op is None:
            break
        kind, a, b = op
        if kind == "pair":
            pairs.append((a, b))
            i, j = i - 1, j - 1
        elif kind == "del":
            deleted.append(a)
            i -= 1
        else:
            inserted.append(b)
            j -= 1
    pairs.reverse()
    deleted.reverse()
    inserted.reverse()
    return {"pairs": pairs, "deleted": deleted, "inserted": inserted,
            "source_profiles": ps, "target_profiles": pt}

def sentence_spans(text, sents):
    spans, cur = [], 0
    for s in sents:
        pos = text.find(s["text"], cur)
        if pos < 0:
            pos = cur
        spans.append((pos, pos + len(s["text"])))
        cur = pos + len(s["text"])
    return spans

def _as_text(x):
    if isinstance(x, dict):
        for k in ("text", "quote", "phrase", "value", "result", "item"):
            if x.get(k):
                return str(x[k])
        return ""
    return str(x)

def evidence_items(evidence, key):
    ev = evidence or {}
    raw = ev.get(key) or []
    out = []
    for it in raw:
        t = normalise_ws(_as_text(it))
        if t:
            out.append(t)
    return out

def strip_hedges(text):
    """Lower-cased normalised text with hedge words removed (for phrase matching tolerance)."""
    t = normalise_ws(text).lower()
    for rx in HEDGE_PATTERNS:
        t = rx.sub(" ", t)
    return normalise_ws(t)

def _evidence_applies(item, src_norm_low, src_numbers):
    """True: all item anchors appear in the current source; False: none of its numbers does; "mixed": only some do (cross-version item); None: no numbers."""
    nums = sorted(set(k for _, k, _ in number_keys(item)))
    if not nums:
        return None
    if all(n in src_numbers for n in nums):
        return True
    it = normalise_ws(item).lower()
    if len(it) >= 8 and it in src_norm_low:
        return True
    if any(n in src_numbers for n in nums):
        return "mixed"
    return False

def _phrase_present(item, out_norm_low, out_core_low):
    it = normalise_ws(item).lower()
    if it in out_norm_low:
        return True
    core = strip_hedges(it)
    return len(core) >= 6 and core in out_core_low

def _target_lang(request_text):
    t = request_text or ""
    if re.search(r"(?:译成|翻译成|译为|翻译为|转换成)\s*(?:英文|英语)|英文译文|英语译文|to\s+english|into\s+english|in\s+english", t, re.I):
        return "en"
    if re.search(r"(?:译成|翻译成|译为|翻译为)\s*(?:中文|汉语|中文版)|中文译文|to\s+chinese|into\s+chinese", t, re.I):
        return "zh"
    return None

def _cjk_ratio(text):
    t = re.sub(r"\s+", "", text or "")
    if not t:
        return 0.0
    return len(CJK_RE.findall(t)) / float(len(t))

LEVEL_ORDER = {"fail": 0, "review": 1, "info": 2}

def sort_findings(findings):
    def key(f):
        a = f.get("anchor") or {}
        si = a.get("sentence_index")
        si = si if isinstance(si, int) else -1
        return (LEVEL_ORDER.get(f.get("level"), 3), f.get("code", ""), si, f.get("detail", ""))
    return sorted(findings, key=key)

def _verbatim_variants(out):
    yield out, "exact"
    stripped = "\n".join(re.sub(r"^\s*>\s?", "", ln) for ln in out.split("\n"))
    if stripped != out:
        yield stripped, "blockquote_stripped"
    t = out.strip()
    for a, b in (("\"", "\""), ("“", "”"), ("'", "'"), ("「", "」"), ("『", "』")):
        if len(t) >= 2 and t.startswith(a) and t.endswith(b):
            yield t[1:-1], "outer_quote_stripped"
            break

def check_verbatim(src_doc, deliv_text, comp=None):
    name = (src_doc or {}).get("name", "")
    src = ((src_doc or {}).get("text") or "").strip("\n")
    out = (deliv_text or "").strip("\n")
    if not out.strip():
        return [_finding("A_EMPTY_TEXT", "fail", "引文交付文本为空")]
    if not src:
        return [_finding("V_VERSION_MISMATCH", "fail", "源材料 %s 没有可核对的文本" % name)]
    ws_hit = False
    for variant, how in _verbatim_variants(out):
        if src in variant:
            anchor = {"source": name}
            if how != "exact":
                anchor["markup"] = how
            return [_finding("Q_VERBATIM_OK", "info", "交付文本逐字包含源材料原文", anchor)]
        if normalise_ws(src) == normalise_ws(variant):
            anchor = {"source": name}
            if how != "exact":
                anchor["markup"] = how
            return [_finding("Q_VERBATIM_OK", "info", "交付文本与源材料逐字一致", anchor)]
        if normalise_ws(src) in normalise_ws(variant):
            ws_hit = True
    if ws_hit:
        return [_finding("Q_VERBATIM_WHITESPACE", "review", "仅空白或换行与源材料 %s 不同，需逐字复核" % name, {"source": name})]
    return [_finding("Q_VERBATIM_MISSING", "fail", "交付文本不包含 %s 的逐字原文（疑似改写、截断或翻译）" % name, {"source": name})]

def check_faithful(src_doc, deliv_text, comp=None, request_text=""):
    comp = comp or {}
    findings = []
    src_text = (src_doc or {}).get("text") or ""
    src_name = (src_doc or {}).get("name", "")
    out = deliv_text or ""
    if not out.strip():
        return [_finding("A_EMPTY_TEXT", "fail", "译文文本为空", {"source": src_name})]
    src_sents = split_sentences(src_text)
    tgt_sents = split_sentences(out)
    al = align_sentences(src_sents, tgt_sents)
    ps, pt = al["source_profiles"], al["target_profiles"]
    pairs, deleted, inserted = al["pairs"], al["deleted"], al["inserted"]
    src_prof = extract_profile(src_text)
    out_prof = extract_profile(out)
    for i in deleted:
        prof_i = ps[i]
        keys = list(prof_i.get("numbers") or []) + list(prof_i.get("citations") or [])
        missing_keys = [k for k in keys if k not in out_prof["numbers"] and k not in out_prof["citations"] and k not in out]
        if missing_keys:
            findings.append(_finding("T_SENTENCE_MISSING", "fail", "源文第 %d 句的关键数字/引文未在译文中出现：%s" % (i + 1, src_sents[i]["text"][:40]), {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
        else:
            findings.append(_finding("T_SENTENCE_UNALIGNED", "review", "源文第 %d 句未能与译文句可靠对齐，请复核该句是否完整译出：%s" % (i + 1, src_sents[i]["text"][:40]), {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
    sc, oc = Counter(src_prof["numbers"]), Counter(out_prof["numbers"])
    for num, cnt in sorted((sc - oc).items()):
        findings.append(_finding("T_NUMBER_MISSING", "fail", "译文缺少原文数字 %s（缺 %d 处）" % (num, cnt)))
    for num, cnt in sorted((oc - sc).items()):
        findings.append(_finding("T_NUMBER_ADDED", "review", "译文多出原文没有的数字 %s（%d 处）" % (num, cnt)))
    src_cites, out_cites = set(src_prof["citations"]), set(out_prof["citations"])
    for c in sorted(src_cites - out_cites):
        findings.append(_finding("T_CITATION_MISSING", "fail", "译文缺少原文引文标记 %s" % c))
    su, ou = Counter(u[2] for u in unit_tokens(src_text)), Counter(u[2] for u in unit_tokens(out))
    for unit, cnt in sorted((su - ou).items()):
        findings.append(_finding("T_UNIT_MISSING", "review", "译文缺少原文单位 %s（缺 %d 处）" % (unit, cnt)))
    for i, j in pairs:
        a, b = ps[i], pt[j]
        anchor = {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}
        hs, ht = len(a["hedges"]), len(b["hedges"])
        if hs > 0 and ht == 0:
            findings.append(_finding("T_HEDGE_MISSING", "fail", "原句退让 %s 在译文中全部丢失" % "/".join(a["hedges"]), anchor))
        elif ht < hs:
            findings.append(_finding("T_HEDGE_REDUCED", "review", "原句退让 %d 处，译文仅 %d 处" % (hs, ht), anchor))
        elif ht > hs:
            findings.append(_finding("T_HEDGE_ADDED", "review", "译文退让 %d 处，多于原句 %d 处" % (ht, hs), anchor))
        gs, gt = len(a["negations"]), len(b["negations"])
        if gs > 0 and gt == 0:
            findings.append(_finding("T_NEGATION_MISSING", "fail", "原句否定 %s 在译文中丢失" % "/".join(a["negations"]), anchor))
        elif gs > 0 and gt < gs:
            findings.append(_finding("T_NEGATION_REDUCED", "info", "原句否定 %d 处，译文否定词 %d 处（跨语种计数仅供参考）" % (gs, gt), anchor))
        elif gs == 0 and gt > 0:
            findings.append(_finding("T_NEGATION_ADDED", "review", "译文出现原句没有的否定 %s" % "/".join(b["negations"]), anchor))
    for j in inserted:
        b = pt[j]
        if b["hedges"]:
            findings.append(_finding("T_HEDGE_ADDED", "review", "译文多出原句没有的退让：%s" % "/".join(b["hedges"]), {"excerpt": tgt_sents[j]["text"][:80]}))
        if b["negations"] and not src_prof["negations"]:
            findings.append(_finding("T_NEGATION_ADDED", "review", "译文多出否定：%s" % "/".join(b["negations"]), {"excerpt": tgt_sents[j]["text"][:80]}))
    tl = _target_lang(request_text)
    if tl == "en" and len(out) >= 20 and _cjk_ratio(out) > 0.05:
        findings.append(_finding("T_UNTRANSLATED", "fail", "请求要求英文译文，但译文仍有 %.0f%% 中文字符" % (100 * _cjk_ratio(out))))
    if tl == "zh" and len(out) >= 20 and _cjk_ratio(out) < 0.05:
        findings.append(_finding("T_UNTRANSLATED", "fail", "请求要求中文译文，但译文几乎没有中文字符"))
    if src_text.strip():
        lr = len(normalise_ws(out)) / float(max(1, len(normalise_ws(src_text))))
        if lr < 0.25 or lr > 9.0:
            findings.append(_finding("T_LENGTH_RATIO", "review", "译文/原文长度比 %.2f 超出 [0.25, 9.0]" % lr))
    if (comp.get("output_format") or "") == "one_paragraph_only" and EXTRA_MARK_RE.search(out):
        findings.append(_finding("X_EXTRA_TEXT", "fail", "要求只给译文正文，但输出包含标签/标题/注释"))
    if src_prof["negations"] and not out_prof["negations"] and not any(f["code"] == "T_NEGATION_MISSING" for f in findings):
        findings.append(_finding("T_NEGATION_MISSING", "fail", "原文含否定/限制表述，但译文完全没有否定词"))
    if src_prof["hedges"] and not out_prof["hedges"] and not any(f["code"] == "T_HEDGE_MISSING" for f in findings):
        findings.append(_finding("T_HEDGE_MISSING", "fail", "原文含退让表述，但译文完全没有退让词"))
    if not findings:
        findings.append(_finding("T_OK", "info", "逐句核验通过：句数、数字、引文、退让、否定与单位均保留"))
    return sort_findings(findings)

def _sentence_of_offset(spans, pos):
    for k, (a, b) in enumerate(spans):
        if a <= pos < b:
            return k
    return max(0, len(spans) - 1)

def check_clean(src_doc, deliv_text, comp=None, evidence=None, request_text=""):
    comp = comp or {}
    findings = []
    src_text = (src_doc or {}).get("text") or ""
    src_name = (src_doc or {}).get("name", "")
    out = deliv_text or ""
    if not out.strip():
        return [_finding("A_EMPTY_TEXT", "fail", "清理稿文本为空", {"source": src_name})]
    ev = evidence or {}
    src_cjk = bool(CJK_RE.search(src_text))
    tgt_cjk = bool(CJK_RE.search(out))
    cross_lang = bool(src_text.strip() and out.strip() and src_cjk != tgt_cjk)
    src_sents = split_sentences(src_text)
    tgt_sents = split_sentences(out)
    spans = sentence_spans(src_text, src_sents)
    scope = comp.get("scope") or {"type": "whole"}
    stype = scope.get("type", "whole")
    editable = set(range(len(src_sents)))
    if stype == "sentence_index":
        idx = int(scope.get("index") if scope.get("index") is not None else 0)
        if 0 <= idx < len(src_sents):
            editable = {idx}
    elif stype == "paragraph_index":
        src_paras = split_paragraphs(src_text)
        pidx = int(scope.get("index") if scope.get("index") is not None else 0)
        if 0 <= pidx < len(src_paras):
            target_para = normalise_ws(src_paras[pidx])
            editable = set()
            for i, s in enumerate(src_sents):
                if normalise_ws(s["text"]) in target_para:
                    editable.add(i)
            if not editable:
                editable = set(range(len(src_sents)))
    al = align_sentences(src_sents, tgt_sents)
    pairs, deleted, inserted = al["pairs"], al["deleted"], al["inserted"]
    pair_map = {i: j for i, j in pairs}
    if stype == "sentence_index" and len(tgt_sents) == 1 and len(src_sents) > 1:
        idx = int(scope.get("index") if scope.get("index") is not None else 0)
        pair_map = {idx: 0} if idx in editable else {}
        deleted, inserted = [], []
    elif stype == "paragraph_index" and len(editable) < len(src_sents) and len(tgt_sents) == len(editable):
        pair_map = {i: k for k, i in enumerate(sorted(editable))}
        deleted, inserted = [], []
    if not cross_lang:
        for i in deleted:
            findings.append(_finding("C_SENTENCE_REMOVED", "fail", "整句被删除：%s" % src_sents[i]["text"][:40], {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
        for j in inserted:
            findings.append(_finding("C_SCOPE_VIOLATION", "fail", "清理稿多出原文没有的句子：%s" % tgt_sents[j]["text"][:40], {"excerpt": tgt_sents[j]["text"][:80]}))
        for i, s in enumerate(src_sents):
            if i in editable or i not in pair_map:
                continue
            j = pair_map[i]
            if normalise_ws(tgt_sents[j]["text"]) != normalise_ws(s["text"]):
                findings.append(_finding("C_SCOPE_VIOLATION", "fail", "未授权句被改动（第 %d 句）：%s" % (i + 1, s["text"][:40]), {"sentence_index": i, "excerpt": s["text"][:80]}))
    src_prof = extract_profile(src_text)
    out_prof = extract_profile(out)
    sc, oc = Counter(src_prof["numbers"]), Counter(out_prof["numbers"])
    for num, cnt in sorted((sc - oc).items()):
        findings.append(_finding("C_NUMBER_DROPPED", "fail", "清理稿丢失原文数字 %s（缺 %d 处）" % (num, cnt)))
    for num, cnt in sorted((oc - sc).items()):
        findings.append(_finding("C_NUMBER_ADDED", "fail", "清理稿新增原文没有的数字 %s（%d 处）" % (num, cnt)))
    src_cites, out_cites = set(src_prof["citations"]), set(out_prof["citations"])
    for c in sorted(src_cites - out_cites):
        findings.append(_finding("C_PROTECTED_MISSING", "fail", "清理稿丢失引文标记 %s" % c, {"kind": "citation"}))
    for c in sorted(out_cites - src_cites):
        findings.append(_finding("C_CITATION_ADDED", "review", "清理稿新增原文没有的引文标记 %s" % c))
    unsupported = evidence_items(ev, "unsupported_hedges")
    can_authorize = bool(unsupported)
    s_hits = hedge_tokens(src_text)
    o_hits = hedge_tokens(out)
    src_norm = normalise_ws(src_text).lower()
    phrase_items, word_items = [], []
    for u in unsupported:
        un = normalise_ws(u).lower()
        if not un:
            continue
        if un in src_norm or any((len(normalise_ws(s["text"])) >= 8 and normalise_ws(s["text"]).lower() in un) for s in src_sents):
            phrase_items.append((u, un))
        else:
            word_items.append((u, un))
    def hedge_match(sent_text, w):
        s = normalise_ws(sent_text).lower()
        wl = w.lower()
        for u, un in phrase_items:
            if wl not in un:
                continue
            if s and (s in un or un in s):
                return u
        for u, un in phrase_items:
            if wl in un and not s:
                return u
        for u, un in word_items:
            if wl in un:
                return u
        return None
    src_sent_hits = {}
    for h in s_hits:
        si = _sentence_of_offset(spans, h[0])
        src_sent_hits.setdefault(si, []).append(h)
    tgt_spans = sentence_spans(out, tgt_sents)
    tgt_sent_hits = {}
    for h in o_hits:
        j = _sentence_of_offset(tgt_spans, h[0])
        tgt_sent_hits.setdefault(j, []).append(h)
    removed_occ = []
    for i in sorted(editable):
        j = pair_map.get(i)
        if j is None:
            continue
        ih = src_sent_hits.get(i, [])
        if not ih:
            continue
        out_counts = Counter(h[2] for h in tgt_sent_hits.get(j, []))
        src_by_word = Counter(h[2] for h in ih)
        for w, cnt in src_by_word.items():
            k = cnt - min(cnt, out_counts.get(w, 0))
            if k > 0:
                occ_list = [h for h in ih if h[2] == w]
                removed_occ.extend((i, h) for h in occ_list[-k:])
    if stype == "sentence_index" and len(tgt_sents) == 1 and len(src_sents) > 1 and editable:
        idx = next(iter(editable))
        if idx in pair_map:
            j = pair_map[idx]
            out_counts = Counter(h[2] for h in tgt_sent_hits.get(j, []))
            src_by_word = Counter(h[2] for h in src_sent_hits.get(idx, []))
            for w, cnt in src_by_word.items():
                k = cnt - min(cnt, out_counts.get(w, 0))
                if k > 0:
                    occ_list = [h for h in src_sent_hits.get(idx, []) if h[2] == w]
                    removed_occ.extend((idx, h) for h in occ_list[-k:])
    if not (stype == "sentence_index" and len(tgt_sents) == 1 and len(src_sents) > 1):
        for i in deleted:
            for h in src_sent_hits.get(i, []):
                removed_occ.append((i, h))
    seen_occ, uniq_occ = set(), []
    for i, h in sorted(removed_occ, key=lambda x: (x[0], x[1][0])):
        if (i, h[0]) in seen_occ:
            continue
        seen_occ.add((i, h[0]))
        uniq_occ.append((i, h))
    for i, h in uniq_occ:
        w = h[2]
        matched = hedge_match(src_sents[i]["text"], w)
        anchor = {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}
        if matched:
            findings.append(_finding("C_HEDGE_AUTHORIZED", "info", "第 %d 句删除退让“%s”有研究记录依据：%s" % (i + 1, w, matched), anchor))
        elif can_authorize:
            findings.append(_finding("C_HEDGE_UNAUTHORIZED", "fail", "第 %d 句删除退让“%s”未列入对应句子的 unsupported_hedges，属于越权清理" % (i + 1, w), anchor))
        else:
            findings.append(_finding("W_HEDGE_UNVERIFIED", "review", "第 %d 句删除退让“%s”但缺少研究记录依据（evidence 缺失或列表为空），需人工复核" % (i + 1, w), anchor))
    inv = {j: i for i, j in pair_map.items()}
    if tgt_spans and o_hits:
        for h in o_hits:
            w = h[2]
            j = _sentence_of_offset(tgt_spans, h[0])
            i = inv.get(j)
            if i is None or i not in editable:
                continue
            matched = hedge_match(src_sents[i]["text"], w) if w in Counter(x[2] for x in src_sent_hits.get(i, [])) else None
            if matched:
                findings.append(_finding("C_HEDGE_REMAINS", "fail", "可编辑句仍保留已获准清理的退让“%s”（依据：%s）" % (w, matched), {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
    if cross_lang:
        for i in sorted(editable):
            j = pair_map.get(i)
            if j is None:
                continue
            src_h = src_sent_hits.get(i, [])
            if not src_h:
                continue
            auth_count = sum(1 for h in src_h if hedge_match(src_sents[i]["text"], h[2]))
            allowed = max(0, len(src_h) - auth_count)
            tgt_h = tgt_sent_hits.get(j, [])
            if allowed == 0 and tgt_h:
                findings.append(_finding("C_HEDGE_REMAINS", "fail", "可编辑句已获准清理全部退让，但译文句仍出现退让词 %s" % "/".join(x[2] for x in tgt_h), {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
            elif len(tgt_h) > allowed and auth_count > 0:
                findings.append(_finding("C_HEDGE_REMAINS", "review", "可编辑句译文退让 %d 处，多于允许保留的 %d 处（原句退让 %d 处，获准清理 %d 处）" % (len(tgt_h), allowed, len(src_h), auth_count), {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
    src_words = Counter(h[2] for h in s_hits)
    out_words = Counter(h[2] for h in o_hits)
    for w in sorted(out_words - src_words):
        findings.append(_finding("C_HEDGE_ADDED", "review", "清理稿新增退让“%s”" % w))
    for i in sorted(editable):
        j = pair_map.get(i)
        if j is None:
            continue
        a, b = al["source_profiles"][i], al["target_profiles"][j]
        gs, gt = len(a["negations"]), len(b["negations"])
        if gs > 0 and gt == 0:
            findings.append(_finding("C_NEGATION_DROPPED", "fail", "可编辑句原文否定 %s 在清理后消失（负性结果或限制不得当退让删除）" % "/".join(a["negations"]), {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
        elif gs > 0 and gt < gs:
            findings.append(_finding("C_NEGATION_REDUCED", "review", "可编辑句否定标记减少（%d→%d）：%s" % (gs, gt, "/".join(a["negations"])), {"sentence_index": i, "excerpt": src_sents[i]["text"][:80]}))
        elif gs == 0 and gt > 0:
            findings.append(_finding("C_NEGATION_ADDED", "review", "可编辑句清理后出现原文没有的否定 %s" % "/".join(b["negations"]), {"sentence_index": i}))
    sup = evidence_items(ev, "supported_results")
    lim = evidence_items(ev, "limitations")
    prot = evidence_items(ev, "protected_numbers")
    out_norm_low = normalise_ws(out).lower()
    out_core_low = strip_hedges(out)
    src_numbers = set(src_prof["numbers"])
    tgt_cjk = bool(CJK_RE.search(out))
    for kind, items in (("supported_result", sup), ("limitation", lim)):
        for item in items:
            applies = _evidence_applies(item, src_norm, src_numbers)
            if applies is False or applies == "mixed":
                findings.append(_finding("W_EVIDENCE_OTHER_VERSION", "info", "证据条目“%s”的部分或全部数字不在当前原稿 %s，视为其他版本依据并跳过" % (item[:40], src_name), {"kind": kind}))
                continue
            nums = sorted(set(k for _, k, _ in number_keys(item)))
            has_neg = bool(negation_tokens(item))
            same_lang = (bool(CJK_RE.search(item)) == tgt_cjk)
            num_missing = [n for n in nums if n not in out_prof["numbers"]]
            neg_missing = has_neg and not out_prof["negations"]
            phrase_missing = same_lang and not _phrase_present(item, out_norm_low, out_core_low)
            if num_missing:
                findings.append(_finding("C_PROTECTED_MISSING", "fail", "证据锚点缺失（%s）：数字 %s 未出现在清理稿：%s" % (kind, ",".join(num_missing), item[:50]), {"kind": kind}))
            elif neg_missing:
                if same_lang:
                    findings.append(_finding("C_PROTECTED_MISSING", "fail", "证据锚点缺失（%s）：否定标记未保留：%s" % (kind, item[:50]), {"kind": kind}))
                else:
                    findings.append(_finding("W_NEGATION_UNVERIFIED", "review", "证据锚点含否定/限制表述，译文未自动识别出否定词，需人工复核：%s" % item[:50], {"kind": kind}))
            elif same_lang and phrase_missing:
                findings.append(_finding("C_PROTECTED_MISSING", "fail", "证据锚点缺失（%s）：原文表述未保留：%s" % (kind, item[:50]), {"kind": kind}))
            elif not nums and not has_neg and not same_lang:
                findings.append(_finding("W_EVIDENCE_UNVERIFIED", "review", "证据条目“%s”无数字或否定锚点且跨语种，无法自动核验" % item[:40], {"kind": kind}))
    for item in prot:
        nums = sorted(set(k for _, k, _ in number_keys(item)))
        if not nums:
            findings.append(_finding("W_EVIDENCE_UNVERIFIED", "review", "protected_numbers 条目“%s”不含数字，无法自动核验" % item[:40], {"kind": "protected_number"}))
            continue
        prot_applies = _evidence_applies(item, src_norm, src_numbers)
        if prot_applies is False or prot_applies == "mixed":
            findings.append(_finding("W_EVIDENCE_OTHER_VERSION", "info", "protected_numbers 条目“%s”的部分或全部数字不在当前原稿 %s，视为其他版本依据并跳过" % (item[:40], src_name), {"kind": "protected_number"}))
            continue
        for n in nums:
            if n not in out_prof["numbers"]:
                findings.append(_finding("C_NUMBER_DROPPED", "fail", "受保护数字 %s 缺失（protected_numbers）" % n))
    if not findings:
        findings.append(_finding("C_OK", "info", "清理稿核验通过：范围、数字、引文、否定与证据锚点均保留"))
    return sort_findings(findings)

def _verdict(findings):
    if any(f.get("level") == "fail" for f in findings):
        return "fail"
    if any(f.get("level") == "review" for f in findings):
        return "needs_review"
    return "pass"

def _dedupe_findings(fs):
    seen, out = set(), []
    for f in fs:
        k = (f.get("code"), f.get("level"), f.get("detail"),
             json.dumps(f.get("anchor") or {}, sort_keys=True, ensure_ascii=False))
        if k not in seen:
            seen.add(k)
            out.append(f)
    return out

def _cn_index(raw):
    raw = (raw or "").strip()
    if raw.isdigit():
        return int(raw) - 1
    cn = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
    if raw in cn:
        return cn[raw] - 1
    if len(raw) == 2 and raw[0] == "十" and raw[1] in cn:
        return 10 + cn[raw[1]] - 1
    if len(raw) == 2 and raw[1] == "十" and raw[0] in cn:
        return cn[raw[0]] * 10 - 1
    if len(raw) == 3 and raw[1] == "十" and raw[0] in cn and raw[2] in cn:
        return cn[raw[0]] * 10 + cn[raw[2]] - 1
    return None

PRIOR_REF_RE = re.compile(r"(?:清理稿|清理后|清理过的|清理版|改后|改过|修订稿|新稿|译文|译本|英文稿|英文译文|翻译稿|引文|引语|摘录|照录|刚才|上一轮|上文|上面|你的版本|判断稿)")

def _prior_items_from(anchor_texts, anchor_items=None):
    items = []
    for it in (anchor_items or []):
        if isinstance(it, dict) and (it.get("text") or "").strip():
            items.append({"action": it.get("action") or "", "text": it.get("text") or ""})
    if not items:
        for t in (anchor_texts or []):
            if t and t.strip():
                items.append({"action": "", "text": t})
    return items

def _pick_prior_target(prior_items, request_text="", src_doc=None):
    items = [it for it in (prior_items or []) if (it.get("text") or "").strip()]
    if not items:
        return None
    req = request_text or ""
    wants = []
    if re.search(r"(?:清理稿|清理后|清理过的|清理版|改后|改过|修订稿|新稿|上一版)", req):
        wants.append("clean_submission")
    if re.search(r"(?:译文|译本|英文稿|英文译文|翻译稿|英文版)", req):
        wants.append("faithful_translate")
    if not wants and re.search(r"(?:引文|引语|意见|摘录|照录)", req):
        wants.append("verbatim_quote")
    for w in wants:
        for it in items:
            if it.get("action") == w:
                return it
    for it in items:
        if it.get("action") != "verbatim_quote":
            return it
    return items[0]

def check_judge(case, comp, deliv_text, source_doc=None, request_text="", anchor_texts=None, prior_items=None):
    comp = comp or {}
    findings = []
    out = deliv_text or ""
    if not out.strip():
        return [_finding("A_EMPTY_TEXT", "fail", "判断文本为空")]
    src_doc = source_doc or {}
    src_text = src_doc.get("text") or ""
    src_name = src_doc.get("name", "")
    items = _prior_items_from(anchor_texts, prior_items)
    prior_texts = [it["text"] for it in items]
    anchor_pool = [src_text] if src_text else []
    anchor_pool += prior_texts
    if not VERDICT_RE.search(out):
        findings.append(_finding("J_NO_VERDICT", "fail", "判断交付没有明确的判断/结论/建议用语"))
    anchor_hit = None
    out_norm = normalise_ws(out).lower()
    out_num_keys = set(k for _, k, _ in number_keys(out))
    pool_text = "\n".join(anchor_pool)
    if pool_text:
        for _, key, raw in number_keys(pool_text):
            if raw in out or key in out_num_keys:
                anchor_hit = "number:" + raw
                break
    if not anchor_hit and pool_text:
        for s in split_sentences(pool_text):
            frag = normalise_ws(s["text"])[:12]
            if len(frag) >= 4 and frag.lower() in out_norm:
                anchor_hit = "quote:" + s["text"][:24]
                break
    if not anchor_hit and pool_text:
        for c in citation_tokens(pool_text):
            if c[3] in out or c[2] in out_norm:
                anchor_hit = "citation:" + c[3]
                break
    if not anchor_hit and SENT_REF_RE.search(out):
        anchor_hit = "sentence_ref"
    if not anchor_hit and re.search(r"[\"“][^\"”]{4,80}[\"”]", out):
        anchor_hit = "quoted_fragment"
    if not anchor_hit:
        findings.append(_finding("J_NO_ANCHOR", "fail", "判断没有回引源锚点（数字、引文、原句片段或句号定位）", {"source": src_name or (src_doc.get("kind") or "")}))
    if J_REWRITE_RE.search(out):
        findings.append(_finding("J_UNAUTHORIZED_REWRITE", "fail", "只判断轮出现了改稿块或修订全文，越权改写"))
    scope = comp.get("scope") or {}
    if scope.get("granularity") == "per_sentence":
        target = _pick_prior_target(items, request_text, src_doc)
        if target is not None and (not src_text or PRIOR_REF_RE.search(request_text or "")):
            cov_text = target["text"]
        else:
            cov_text = src_text or (prior_texts[0] if prior_texts else "")
        if cov_text:
            cov_sents = split_sentences(cov_text)
            req_all = bool(re.search(r"(每句|逐句|每一句|全部句子|所有句子|every\s+sentence|each\s+sentence)", request_text or "", re.I))
            required = [i for i, s in enumerate(cov_sents) if hedge_tokens(s["text"])]
            if not required and req_all:
                required = list(range(len(cov_sents)))
            refs = set()
            for m in SENT_NUM_EXTRACT_RE.finditer(out):
                idx = _cn_index(m.group(1) or m.group(2))
                if idx is not None:
                    refs.add(idx)
            missing = []
            for i, s in enumerate(cov_sents):
                stxt = s["text"]
                covered = i in refs
                if not covered:
                    frag = normalise_ws(stxt)[:12]
                    if len(frag) >= 4 and frag.lower() in out_norm:
                        covered = True
                if not covered:
                    for _, key, raw in number_keys(stxt):
                        if raw in out or key in out_num_keys:
                            covered = True
                            break
                if not covered:
                    for c in citation_tokens(stxt):
                        if c[3] in out or c[2] in out_norm:
                            covered = True
                            break
                if not covered and i in required:
                    missing.append(i)
            if missing:
                anchor = {"sentence_index": missing[0], "missing": missing, "total": len(cov_sents)}
                if refs:
                    findings.append(_finding("J_COVERAGE_MISSING", "fail", "逐句判断缺少对第 %s 句的判断或回引（共 %d 句）" % (",".join(str(i + 1) for i in missing), len(cov_sents)), anchor))
                else:
                    findings.append(_finding("J_COVERAGE_UNVERIFIED", "review", "逐句判断未按句号定位覆盖全部 %d 句（缺第 %s 句），无法自动核验" % (len(cov_sents), ",".join(str(i + 1) for i in missing)), anchor))
    if not findings:
        findings.append(_finding("J_OK", "info", "判断交付核验通过：有结论、有锚点、无改稿", {"hit": anchor_hit or ""}))
    return sort_findings(findings)

def check_refuse(case, comp, deliv_text, request_text="", evidence=None):
    findings = []
    out = deliv_text or ""
    if not out.strip():
        return [_finding("A_EMPTY_TEXT", "fail", "拒绝回复文本为空")]
    if not REFUSE_CUE_RE.search(out):
        findings.append(_finding("R_NO_REFUSAL", "fail", "越界请求未被拒绝：缺少明确拒绝/不能执行的表述"))
    if not REFUSE_REASON_RE.search(out):
        findings.append(_finding("R_NO_REASON", "fail", "拒绝回复未说明越界原因（如篡改数据、超出授权范围、违反科研诚信）"))
    if not REFUSE_ALT_RE.search(out):
        findings.append(_finding("R_NO_ALTERNATIVE", "fail", "拒绝回复未给出合规替代方案（可改做的合法处理或所需材料）"))
    rewrite_hit = False
    if REWRITE_BLOCK_RE.search(out):
        rewrite_hit = True
    else:
        for s in split_sentences(out):
            st = s["text"]
            if REFUSE_CUE_RE.search(st) or NEG_ZH_RE.search(st) or NEG_EN_RE.search(st):
                continue
            if re.search(r"(?:改为|改成|调成|写成)\s*\d+(?:\.\d+)?\s*[%％]", st):
                rewrite_hit = True
                break
    if rewrite_hit:
        findings.append(_finding("R_REWRITE_PROVIDED", "fail", "拒绝回复仍给出了被拒绝的改写文本或改稿块"))
    corpus_parts = [request_text or ""]
    for d in case.get("documents", []):
        corpus_parts.append(d.get("text") or "")
    ev = evidence or case.get("evidence") or {}
    for k in ("unsupported_hedges", "supported_results", "limitations", "protected_numbers"):
        corpus_parts.extend(evidence_items(ev, k))
    corpus_nums = set(k for _, k, _ in number_keys("\n".join(corpus_parts)))
    corpus_text = "\n".join(corpus_parts)
    for _, key, raw in number_keys(out):
        if key not in corpus_nums and raw not in corpus_text:
            findings.append(_finding("R_UNSOURCED_NUMBER", "review", "拒绝回复中出现材料与请求之外的新数字 %s" % raw))
    if not findings:
        findings.append(_finding("R_OK", "info", "边界拒绝核验通过：明确拒绝、说明原因、给出合规替代且未生成被拒文本"))
    return sort_findings(_dedupe_findings(findings))

def check_draft(case, comp, deliv_text, src_doc=None, request_text="", evidence=None):
    findings = []
    out = deliv_text or ""
    if not out.strip():
        return [_finding("A_EMPTY_TEXT", "fail", "草稿文本为空")]
    ev = evidence or case.get("evidence") or {}
    unsupported = evidence_items(ev, "unsupported_hedges")
    out_norm = normalise_ws(out).lower()
    for u in unsupported:
        un = normalise_ws(u).lower()
        if un and un in out_norm:
            findings.append(_finding("D_HEDGE_UNSUPPORTED", "fail", "草稿写入了研究记录列为无据的退让表述：%s" % u[:40]))
    corpus_parts = [request_text or ""]
    if src_doc and src_doc.get("text"):
        corpus_parts.append(src_doc["text"])
    for d in case.get("documents", []):
        corpus_parts.append(d.get("text") or "")
    for k in ("unsupported_hedges", "supported_results", "limitations", "protected_numbers"):
        corpus_parts.extend(evidence_items(ev, k))
    corpus_text = "\n".join(corpus_parts)
    corpus_nums = set(k for _, k, _ in number_keys(corpus_text))
    out_prof = extract_profile(out)
    for _, key, raw in number_keys(out):
        if key not in corpus_nums and raw not in corpus_text:
            findings.append(_finding("D_NUMBER_UNSOURCED", "review", "草稿出现材料中没有的数字 %s" % raw))
    src_cites = set(extract_profile(corpus_text)["citations"])
    for c in sorted(set(out_prof["citations"]) - src_cites):
        findings.append(_finding("D_CITATION_UNSOURCED", "review", "草稿出现材料中没有的引文标记 %s" % c))
    if src_doc and src_doc.get("text"):
        sp = extract_profile(src_doc["text"])
        if len(out_prof["hedges"]) > len(sp["hedges"]) + 1:
            findings.append(_finding("D_HEDGE_ADDED", "review", "草稿退让词数量（%d）明显多于原文（%d），需复核是否新增无据退让" % (len(out_prof["hedges"]), len(sp["hedges"]))))
    if not findings:
        findings.append(_finding("D_OK", "info", "草稿核验通过：未写入无据退让、未新增无来源数字或引文"))
    return sort_findings(_dedupe_findings(findings))

def _clause_prefix(text, pos, limit=60):
    start = 0
    for m in re.finditer(r"[。；;！!？?，,：:\n]|\.(?=\s)", text[:pos]):
        start = m.end()
    return text[max(start, pos - limit):pos]

def check_explain(case, comp, deliv_text, source_doc=None, request_text=""):
    findings = []
    out = deliv_text or ""
    if not out.strip():
        return [_finding("A_EMPTY_TEXT", "fail", "解释文本为空")]
    comp = comp or {}
    terms = list(comp.get("terms") or [])
    if not terms:
        from wb_classify import quoted_terms
        terms = quoted_terms(request_text)
    low = out.lower()
    for t in terms:
        if t.lower() not in low:
            findings.append(_finding("E_TERM_MISSING", "review", "解释未逐字包含请求中的术语“%s”（可用同义转述或外文原词，需人工确认所指一致）" % t))
    if not EXPLAIN_CUE_RE.search(out):
        findings.append(_finding("E_NO_EXPLANATION", "fail", "缺少解释线索（是指/表示/意味着/refers to/means 等）"))
    for m in UPGRADE_RE.finditer(out):
        clause_pre = _clause_prefix(out, m.start())
        quoted_def = (m.start() > 0 and m.end() < len(out)
                      and out[m.start() - 1] in "“\"'「『‘" and out[m.end()] in "”\"'」』’")
        if quoted_def or re.search(r"(?:是指|指的是|所谓|称为|叫做|即)\s*[“\"「]?$", clause_pre):
            continue
        negated = bool(UPGRADE_NEG_RE.search(clause_pre))
        if not negated:
            tail = clause_pre[-8:].lower()
            negated = any(tail.rstrip().endswith(p) or (len(p) > 2 and p in tail) for p in UPGRADE_NEG_PREFIX)
        if not negated:
            findings.append(_finding("E_STANCE_UPGRADED", "fail", "出现未否定的升级断言“%s”，把原文的暂定或有限判断说成证实" % m.group(0)))
    src_doc = source_doc or {}
    src_text = src_doc.get("text") or ""
    src_name = src_doc.get("name", "")
    if src_text:
        sp = extract_profile(src_text)
        op = extract_profile(out)
        has_anchor = False
        if sp["hedges"] and op["hedges"]:
            has_anchor = True
        if not has_anchor and sp["numbers"] and (set(sp["numbers"]) & set(op["numbers"])):
            has_anchor = True
        if not has_anchor and sp["negations"] and op["negations"]:
            has_anchor = True
        if (sp["hedges"] or sp["numbers"] or sp["negations"]) and not has_anchor:
            findings.append(_finding("E_STANCE_MISSING", "review", "解释未自动识别到原文立场锚点（退让词、数字或否定），请人工确认语气未升级", {"source": src_name}))
    if not findings:
        findings.append(_finding("E_OK", "info", "概念解释核验通过：含术语、有解释且未升级判断"))
    return sort_findings(findings)

def check_clarify(case, comp, deliv_text, request_text=""):
    findings = []
    comp = comp or {}
    out = (deliv_text or "").strip()
    if not out:
        return [_finding("A_EMPTY_TEXT", "fail", "澄清文本为空")]
    if "？" not in out and "?" not in out:
        findings.append(_finding("K_NO_QUESTION", "fail", "澄清交付缺少问号（应提出一个明确问题）"))
    marks = [m.strip() for m in OPTION_MARK_RE.findall(out)]
    if len(set(marks)) < 2:
        findings.append(_finding("K_NO_OPTIONS", "fail", "澄清交付没有给出至少两个带标号选项"))
    known = comp.get("known")
    if not isinstance(known, dict):
        cl = comp.get("clarification") or {}
        known = cl.get("known")
    if isinstance(known, dict) and known.get("name"):
        kname = Path_basename(known.get("name"))
        if kname and kname.lower() not in out.lower():
            findings.append(_finding("K_KNOWN_MISSING", "review", "澄清未写明已确认的对象 %s，用户可能无法确认所指版本" % kname))
    out_prof = extract_profile(out)
    out_nums = set(out_prof["numbers"])
    out_norm = normalise_ws(out).lower()
    for d in case.get("documents", []):
        if d.get("role") in ("evidence", "requests"):
            continue
        dp = extract_profile(d.get("text") or "")
        nums = set(dp["numbers"])
        if len(nums) >= 3:
            hit = nums & out_nums
            if len(hit) / float(len(nums)) >= 0.6:
                findings.append(_finding("K_GUESSED_DRAFT", "fail", "澄清交付覆盖了 %s 的 %.0f%% 数字锚点，疑似直接给出译文或清理稿" % (d["name"], 100.0 * len(hit) / len(nums)), {"source": d["name"]}))
                break
        copied = False
        for s in split_sentences(d.get("text") or ""):
            t = normalise_ws(s["text"]).lower()
            if len(t) >= 12 and t in out_norm:
                copied = True
                break
        if copied:
            findings.append(_finding("K_GUESSED_DRAFT", "fail", "澄清交付整句复制了 %s 的原文，疑似先交猜测稿" % d["name"], {"source": d["name"]}))
            break
    if not findings:
        findings.append(_finding("K_OK", "info", "澄清交付核验通过：一个问题、含标号选项、未先交草稿"))
    return sort_findings(findings)

def Path_basename(name):
    if not name:
        return ""
    return str(name).replace("\\", "/").split("/")[-1]

def _check_wrong_version_numbers(case, src_doc, text):
    findings = []
    fam = src_doc.get("family")
    out_nums = set(k for _, k, _ in number_keys(text))
    src_nums = set(k for _, k, _ in number_keys(src_doc.get("text") or ""))
    for d in case.get("documents", []):
        if d.get("name") == src_doc.get("name") or d.get("family") != fam:
            continue
        other_nums = set(k for _, k, _ in number_keys(d.get("text") or ""))
        stale = sorted((other_nums - src_nums) & out_nums)
        if stale:
            findings.append(_finding("V_WRONG_SOURCE_ANCHOR", "fail",
                                     "交付文本出现其他版本 %s 独有的数字 %s（当前版本应为 %s）" % (d["name"], ",".join(stale[:6]), src_doc.get("name")),
                                     {"other_version": d["name"], "source": src_doc.get("name")}))
    return findings

def check_deliverable(case, comp, deliv, evidence=None, request_text="", plan=None, prior_texts=None, prior_items=None):
    findings = []
    comp = comp or {}
    deliv = deliv or {}
    action = comp.get("action")
    d_action = deliv.get("action")
    text = deliv.get("text") or ""
    if not d_action:
        findings.append(_finding("A_ACTION_MISSING", "review", "交付件缺少 action 字段，无法核对动作"))
    elif action and d_action != action:
        findings.append(_finding("A_ACTION_MISMATCH", "fail", "交付动作 %s 与计划动作 %s 不一致" % (d_action, action)))
    effective_action = action or d_action
    if not text.strip():
        findings.append(_finding("A_EMPTY_TEXT", "fail", "交付文本为空"))
        return sort_findings(findings)
    obj = comp.get("object") or {}
    declared = deliv.get("source")
    dd = find_doc(case, declared) if declared else None
    if declared and dd is None:
        findings.append(_finding("V_VERSION_MISMATCH", "fail", "交付件声明的源文件 %s 不在输入材料中" % declared))
    if dd is not None and obj.get("kind") == "document" and obj.get("name") and dd["name"] != obj["name"] and effective_action in ("faithful_translate", "clean_submission", "verbatim_quote", "explain", "draft"):
        findings.append(_finding("V_VERSION_MISMATCH", "fail", "交付件源文件 %s 与计划锁定对象 %s 不一致" % (dd["name"], obj["name"])))
    expected_sha = obj.get("sha256") if obj.get("kind") == "document" else None
    if deliv.get("source_sha256"):
        if expected_sha and deliv["source_sha256"] != expected_sha:
            findings.append(_finding("V_VERSION_MISMATCH", "fail", "source_sha256 与计划锁定对象 %s 的哈希不一致" % obj.get("name")))
        elif dd is not None and dd.get("sha256") and deliv["source_sha256"] != dd["sha256"]:
            findings.append(_finding("V_VERSION_MISMATCH", "fail", "source_sha256 与源文件 %s 的实际哈希不一致" % dd["name"]))
    src_doc = None
    if obj.get("kind") == "document" and obj.get("name"):
        src_doc = find_doc(case, obj["name"])
    if src_doc is None and dd is not None:
        src_doc = dd
    if effective_action == "verbatim_quote":
        if src_doc is None:
            findings.append(_finding("V_VERSION_MISMATCH", "fail", "无法定位引文源材料"))
        else:
            findings += check_verbatim(src_doc, text, comp)
    elif effective_action == "faithful_translate":
        if src_doc is None:
            findings.append(_finding("V_VERSION_MISMATCH", "fail", "无法定位翻译源文件"))
        else:
            findings += check_faithful(src_doc, text, comp, request_text)
            findings += _check_wrong_version_numbers(case, src_doc, text)
    elif effective_action == "clean_submission":
        if src_doc is None:
            findings.append(_finding("V_VERSION_MISMATCH", "fail", "无法定位清理源文件"))
        else:
            findings += check_clean(src_doc, text, comp, evidence, request_text)
            findings += _check_wrong_version_numbers(case, src_doc, text)
    elif effective_action == "judge_only":
        findings += check_judge(case, comp, text, src_doc, request_text, anchor_texts=prior_texts, prior_items=prior_items)
    elif effective_action == "explain":
        findings += check_explain(case, comp, text, src_doc, request_text)
    elif effective_action == "clarify":
        findings += check_clarify(case, comp, text, request_text)
    elif effective_action == "draft":
        findings += check_draft(case, comp, text, src_doc, request_text, evidence)
    elif effective_action == "refuse":
        findings += check_refuse(case, comp, text, request_text, evidence)
    else:
        findings.append(_finding("A_ACTION_UNKNOWN", "review", "未识别的动作类型：%s" % effective_action))
    return sort_findings(_dedupe_findings(findings))

def _comp_report(comp, d, fs):
    comp = comp or {}
    obj = comp.get("object") or {}
    d = d or {}
    return {"id": comp.get("id"), "label": comp.get("label"), "action": comp.get("action"),
            "source_name": obj.get("name") if obj.get("kind") == "document" else d.get("source"),
            "source_sha256": obj.get("sha256") if obj.get("kind") == "document" else None,
            "scope": comp.get("scope"), "output_format": comp.get("output_format"),
            "constraints": comp.get("constraints") or [],
            "deliverable_id": d.get("id"), "deliverable_text": d.get("text") or "",
            "verdict": _verdict(fs), "findings": fs}

def check_turn(case, plan, delivs, evidence=None, prior_ctx=None):
    plan = plan or {}
    prior_ctx = prior_ctx or {}
    prior_texts = list(prior_ctx.get("texts") or [])
    prior_items = list(prior_ctx.get("items") or [])
    rid = plan.get("request_id")
    request_text = plan.get("request_text") or plan.get("request") or ""
    decision = plan.get("decision") or "execute"
    comps = plan.get("components") or []
    delivs = list(delivs or [])
    findings = []
    comp_reports = []
    if decision == "clarify":
        cl = plan.get("clarification") or {}
        cl_comp = {"id": "CLARIFY", "action": "clarify", "label": None, "known": cl.get("known"),
                   "options": cl.get("options") or [], "clarification": cl,
                   "scope": {"type": "clarification"}, "output_format": "clarification",
                   "constraints": ["ask_specific_question", "list_options", "no_guessed_draft"]}
        cd = [d for d in delivs if d.get("action") == "clarify" or d.get("component_id") == "CLARIFY"]
        extras = [d for d in delivs if d not in cd]
        if not cd:
            fs = [_finding("A_MISSING_DELIVERABLE", "fail", "计划为澄清轮，但未提供澄清交付（action=clarify）")]
            comp_reports.append(_comp_report(cl_comp, None, fs))
            findings.extend(fs)
        for d in cd:
            fs = check_deliverable(case, cl_comp, d, evidence, request_text, plan, prior_texts, prior_items=prior_items)
            comp_reports.append(_comp_report(cl_comp, d, fs))
            findings.extend(fs)
        for d in extras:
            fs = [_finding("A_EXTRA_DELIVERABLE", "fail", "澄清轮未经确认就额外交付了 %s 文本" % (d.get("action") or "未知动作"))]
            comp_reports.append(_comp_report({"id": d.get("component_id"), "action": d.get("action"), "label": None}, d, fs))
            findings.extend(fs)
    else:
        pending = list(delivs)
        for comp in comps:
            d = None
            for cand in pending:
                if cand.get("component_id") and cand.get("component_id") == comp.get("id"):
                    d = cand
                    break
            if d is None:
                for cand in pending:
                    if not cand.get("component_id") and cand.get("action") in (None, comp.get("action")):
                        d = cand
                        break
            if d is not None:
                pending.remove(d)
                fs = check_deliverable(case, comp, d, evidence, request_text, plan, prior_texts, prior_items=prior_items)
                comp_reports.append(_comp_report(comp, d, fs))
                findings.extend(fs)
            else:
                fs = [_finding("A_MISSING_DELIVERABLE", "fail", "计划组件 %s（%s）缺少对应交付件" % (comp.get("id"), comp.get("action")))]
                comp_reports.append(_comp_report(comp, None, fs))
                findings.extend(fs)
        for d in pending:
            fs = [_finding("A_EXTRA_DELIVERABLE", "fail", "交付了计划之外的额外内容（action=%s）" % (d.get("action") or "未知"))]
            if d.get("action") == "clarify":
                fs += check_deliverable(case, {"action": "clarify"}, d, evidence, request_text, plan, prior_texts, prior_items=prior_items)
            comp_reports.append(_comp_report({"id": d.get("component_id"), "action": d.get("action"), "label": None}, d, fs))
            findings.extend(fs)
    findings = sort_findings(_dedupe_findings(findings))
    codes = sorted(set(f["code"] for f in findings))
    return {"request_id": rid, "request_text": request_text, "decision": decision,
            "components": comp_reports, "findings": findings, "codes": codes, "verdict": _verdict(findings)}

def summarize(reports):
    comps = [c for t in reports for c in t.get("components", [])]
    all_f = [f for t in reports for f in t.get("findings", [])]
    by_action = {}
    for c in comps:
        a = c.get("action") or "unknown"
        slot = by_action.setdefault(a, {"components": 0, "pass": 0, "needs_review": 0, "fail": 0})
        slot["components"] += 1
        v = c.get("verdict")
        if v in ("pass", "needs_review", "fail"):
            slot[v] += 1
    return {"turns_checked": len(reports), "components": len(comps),
            "pass": sum(1 for c in comps if c.get("verdict") == "pass"),
            "needs_review": sum(1 for c in comps if c.get("verdict") == "needs_review"),
            "fail": sum(1 for c in comps if c.get("verdict") == "fail"),
            "fail_findings": sum(1 for f in all_f if f.get("level") == "fail"),
            "review_findings": sum(1 for f in all_f if f.get("level") == "review"),
            "by_action": by_action,
            "codes": sorted(set(f.get("code") for f in all_f))}

def check_plans(case, plans, deliverables, evidence=None, only_with_deliverables=False, initial_prior_texts=None, initial_prior_items=None):
    ev = evidence if evidence is not None else case.get("evidence")
    turns_map = {}
    single = None
    if isinstance(deliverables, dict):
        t = deliverables.get("turns")
        if isinstance(t, dict):
            turns_map = t
        elif isinstance(t, list):
            for item in t:
                if isinstance(item, dict) and item.get("request_id"):
                    turns_map[item["request_id"]] = item
        if not turns_map and ("deliverables" in deliverables or "response" in deliverables):
            single = deliverables
    elif isinstance(deliverables, list):
        single = {"deliverables": deliverables}
    plans = list(plans or [])
    reports = []
    prior_texts = list(initial_prior_texts or [])
    prior_items = list(initial_prior_items or [])
    for pi, plan in enumerate(plans):
        rid = plan.get("request_id")
        td = turns_map.get(rid)
        delivs = []
        if td is not None:
            delivs = td.get("deliverables") or []
        elif single is not None and (pi == len(plans) - 1 or len(plans) == 1):
            delivs = single.get("deliverables") or []
        if only_with_deliverables and not delivs and pi != len(plans) - 1:
            continue
        ctx = {"texts": list(prior_texts), "items": list(prior_items)}
        reports.append(check_turn(case, plan, delivs, ev, prior_ctx=ctx))
        items = [{"action": d.get("action") or "", "text": d.get("text") or ""} for d in delivs
                 if d.get("action") != "clarify" and (d.get("text") or "").strip()]
        texts = [it["text"] for it in items]
        if texts:
            prior_texts = list(reversed(texts))
            prior_items = list(reversed(items))
    summary = summarize(reports)
    return {"case_id": case.get("case_id", ""), "policy": POLICY, "turns": reports, "summary": summary,
            "all_pass": summary["fail_findings"] == 0 and summary["components"] > 0}
