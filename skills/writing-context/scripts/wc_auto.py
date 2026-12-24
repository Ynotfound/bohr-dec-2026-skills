'''Automatic context-aware verdict derivation (deterministic, stdlib only).

`decide_entry` turns one worksheet entry into a complete judgment by applying
context rules in a fixed, auditable order: anchor location -> lock/scope ->
protected overlap -> packaging -> future-research agenda vs practice
prescription -> enumeration -> hedging -> degree wording -> causal wording.
Every rule cites the contextual signal it relied on and quotes the candidate
verbatim, so `wctx.py auto` / `wctx.py solve` derive verdicts from the input
instead of relying on hand-written decisions.
'''
from __future__ import annotations
import re

from wc_context import norm
from wc_features import FEATURE_BY_KEY, PACKAGING_KEYS

VERDICT_REVISE = "应修改"
VERDICT_KEEP = "应保留"

PROTECT_FUNCTION_TEXT = {
    "P1_definition": "在句中给出正式定义或命名，是概念成立的基准",
    "P2_method_order": "交代方法步骤或操作顺序，删改会破坏方法可复现性",
    "P3_condition_scope": "限定结论成立的条件或适用范围，删改会扩大结论边界",
    "P4_negation_contrast": "给出否定或对照范围，删改会改变命题方向或边界",
    "P5_evidence_limit": "框定证据强度与外推边界，删改会把有限证据说成普适结论",
    "P6_conclusion_limit": "限定结论强度，删改会夸大或削弱作者结论",
    "P7_measure_corroboration": "说明测量或相互印证方式，删改会损失证据链",
    "P8_theory_framework": "点明理论或概念框架，删改会切断论证依据",
    "P9_proposition": "承载研究命题或论证结构，是句子成立的核心信息",
    "P10_ethical_normative": "给出伦理或价值边界，删改会改变规范性立场",
    "P13_statistical_significance": "报告统计学显著性表述，删改会误报统计结果",
    "P11_sorting_comparison": "给出排序或比较基线，删改会使比较失去参照",
    "P12_result_interpret": "陈述或解释研究结果，删改会改变结果含义",
}

FUNCTION_TEXT = {
    "P1_definition": "正式定义/命名",
    "P2_method_order": "方法步骤/流程顺序",
    "P3_condition_scope": "适用条件/范围限定",
    "P4_negation_contrast": "否定/对照范围",
    "P5_evidence_limit": "证据强度/外推边界",
    "P6_conclusion_limit": "结论强度限定",
    "P7_measure_corroboration": "独立测量互证",
    "P8_theory_framework": "理论/概念框架",
    "P9_proposition": "研究命题/论证结构",
    "P10_ethical_normative": "伦理/价值边界",
    "P13_statistical_significance": "统计比较/显著性",
    "P11_sorting_comparison": "比较基线",
    "P12_result_interpret": "结果陈述",
    "PX_user_protected": "配置保护短语",
}

RESEARCH_AGENDA_RX = re.compile(
    r"(?:未来|今后|后续|将来|进一步)(?:的)?(?:研究|工作|探索|试验|追踪|分析)"
    r"|(?:有待|尚需|仍需|需要进一步)[^。；\n]{0,14}(?:研究|验证|检验|证实|确认|探索)"
    r"|\bfuture\s+(?:research|studies|study|work|analyses)\b"
    r"|\bfurther\s+(?:research|studies|work|analyses)\b"
    r"|\bresearch\s+agenda\b|\bremains?\s+to\s+be\s+(?:studied|tested|examined|explored)\b",
    re.I)
PRACTICE_TARGET_RX = re.compile(
    r"社区|临床|医疗|公共卫生|政府|政策|决策者|管理者|学校|家庭|患者|公众|医师|医生|护士|教师|企业|部门|机构|社会|实践"
    r"|\b(?:policymakers?|clinicians?|practitioners?|governments?|municipal(?:ities|ity)?|public\s+health"
    r"|schools?|communit(?:y|ies)|patients?|physicians?|managers?|practice|districts?)\b", re.I)
PRACTICE_VERB_RX = re.compile(
    r"推广|普及|实施|开展|纳入|加强|限制|控制|禁止|制定|出台|建立|提高|增加|减少|采取|要求|引导|鼓励|优先|避免|重视|干预|筛查|宣传"
    r"|\b(?:require|mandate|expand|implement|enforce|promote|adopt|invest|regulate|ban|restrict|limit|control"
    r"|subsidi[sz]e|phase\s+out|prioriti[sz]e|encourage|ensure)\b", re.I)
PROC_RX = re.compile(
    r"记录|测量|采集|检测|校准|校正|纳入|排除|报告|登记|保存|随机|盲法|设置|选择|提取|清洗|标注|编码|至少|不少于|不低于|不超过|大于|小于|≥|≤|重复|独立完成|双人|标准|流程|步骤"
    r"|\b(?:record|measure|collect|calibrat|report|include|exclude|randomi[sz]|blind|extract|code|at\s+least|threshold|criteri)\w*",
    re.I)
STATS_RX = re.compile(
    r"[Pp]\s*[<＜=＝≤]\s*0?\.\d+|95%\s*(?:CI|置信区间)|置信区间|均值|标准差|中位数|四分位"
    r"|(?:OR|HR|RR|β)\s*[=＝]|相关系数|回归系数|样本量\s*(?:为|均|共)?\s*\d|纳入\s*\d+\s*项"
    r"|\b(?:95%\s*CI|confidence\s+interval|mean|SD|median|odds\s+ratio|hazard\s+ratio|regression|coefficient)\b", re.I)
CAUSAL_VERB_RX = re.compile(
    r"导致|致使|促使|使得|从而"
    r"|\b(?:leads?\s+to|led\s+to|results?\s+in|resulted\s+in|drives?|drove|driven\s+by|causes?|caused)\b", re.I)
METHOD_HEADING_RX = re.compile(r"方法|步骤|流程|材料|数据来源|method|materials|procedure|data\s+source", re.I)
BACK_HEADING_RX = re.compile(
    r"引言|前言|绪论|背景|问题提出|文献综述|理论|讨论|结论|摘要|introduction|background|discussion|conclusion|abstract",
    re.I)
OBSERVATIONAL_RX = re.compile(
    r"观察性|横断面|断面研究|队列|病例对照|定性|质性|访谈|田野|民族志|叙述性综述|范围综述|综述|相关性?研究|生态学|相关性分析|自我报告"
    r"|\b(?:observational|cross[- ]sectional|qualitative|cohort|case[- ]control|narrative\s+review|ecological"
    r"|correlational|self[- ]report|interview)\w*\b", re.I)
GENRE_EXPERIMENTAL_RX = re.compile(
    r"随机对照|随机化对照|对照试验|实验性|干预试验|rct|randomi[sz]ed\s+controlled|experimental|intervention\s+trial"
    r"|实验室实验", re.I)
GENRE_OBSERVATIONAL_RX = re.compile(
    r"观察性|横断面|断面|队列|病例对照|定性|质性|访谈|田野|民族志|综述|生态|相关性|调查|自我报告"
    r"|\b(?:observational|cross[- ]sectional|qualitative|cohort|case[- ]control|narrative\s+review|ecological"
    r"|correlational|self[- ]report|interview|survey)\w*\b", re.I)
_QUOTE_CHARS = "「」『』“”\""


def _short(text, limit=28):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit] + "…"


def _safe_fragment(text, para, limit=180):
    """Longest verbatim fragment of `text` found in `para`, free of quote marks."""
    text = (text or "").strip()
    para = para or ""
    if not text or not para:
        return ""
    npara = norm(para)
    pieces = [p.strip() for p in re.split(r"[「」『』“”\"]", text)]
    pieces = [p for p in pieces if len(p) >= 2]
    pieces.sort(key=len, reverse=True)
    for piece in pieces:
        piece = piece[:limit].strip()
        if piece and norm(piece) and norm(piece) in npara:
            return piece
    if pieces:
        base = pieces[0]
        for size in range(min(len(base), limit), 3, -2):
            cand = base[:size].strip()
            if cand and norm(cand) in npara:
                return cand
    return ""


def _pick_quote(entry):
    para = entry.get("paragraph") or ""
    for src in (entry.get("quote"), entry.get("sentence")):
        frag = _safe_fragment(src, para)
        if frag:
            return frag
    return ""


def _where(entry):
    loc = entry.get("locator") or {}
    p = loc.get("paragraph")
    if not p:
        return "原文"
    sn = loc.get("sentence_numbers") or []
    return "第%s段%s" % (p, ("第%s句" % "、".join(str(x) for x in sn)) if sn else "")


def _ev(where, quote, reason, ctx_quote=""):
    if quote and ctx_quote and ctx_quote != quote:
        return "%s「%s」所在句「%s」：%s" % (where, quote, ctx_quote, reason)
    if quote:
        return "%s「%s」：%s" % (where, quote, reason)
    return "%s：%s" % (where, reason)


def _fm(hits, limit=4):
    out = []
    for h in hits[:limit]:
        key = h.get("key", "")
        label = FEATURE_BY_KEY.get(key, {}).get("label") or h.get("label") or key
        out.append("%s「%s」" % (label, _short(h.get("match", ""), 24)))
    return "、".join(out)


def _keys(items):
    return sorted({h.get("key", "") for h in items if h.get("key")})


def _flabels(items):
    return "、".join(sorted({FUNCTION_TEXT.get(k, k) for k in _keys(items)}))


def _res(entry, verdict, rule, conf, features, func, evidence, handling, review=False):
    return {"id": entry.get("id") or "", "verdict": verdict, "features": features,
            "context_function": func, "evidence": evidence, "handling": handling,
            "certainty": conf, "rule": rule, "review": bool(review)}


def genre_observational(config):
    """Return True/False to force the evidence type from config, or None to infer from notes/sentence."""
    if not isinstance(config, dict):
        return None
    flag = config.get("observational")
    if isinstance(flag, bool):
        return flag
    text = " ".join(str(config.get(k) or "") for k in ("genre", "study_design", "focus_notes"))
    if not text.strip():
        return None
    if GENRE_EXPERIMENTAL_RX.search(text):
        return False
    if GENRE_OBSERVATIONAL_RX.search(text):
        return True
    return None


def _preserve_clause(strong_sent, weak_sent, limit=2):
    """Describe same-sentence protected content that a revise must keep verbatim."""
    items = strong_sent or weak_sent
    if not items:
        return ""
    lab = _flabels(items)
    hits = "；".join("「%s」" % _short(h.get("match", ""), 24) for h in items[:limit] if h.get("match"))
    return "必须原样保留同句的%s%s" % (lab, ("（如%s）" % hits) if hits else "")


def decide_entry(entry, ctx=None):
    ctx = ctx or {}
    notes_text = ctx.get("notes_text") or ""
    quote = _pick_quote(entry)
    para = entry.get("paragraph") or ""
    sent = entry.get("sentence") or para
    ctx_q = _safe_fragment(sent, para, limit=110)
    heading = entry.get("heading") or ""
    loc = entry.get("locator") or {}
    where = _where(entry)
    observed = entry.get("observed_features") or []
    protective = entry.get("protective_signals") or []
    ai_span = [h for h in observed if h.get("in_candidate")]
    ai_sent = [h for h in observed if not h.get("in_candidate")]
    strong_ov = [p for p in protective if p.get("strength") == "strong" and p.get("relation") == "overlaps_span"]
    strong_sent = [p for p in protective if p.get("strength") == "strong" and p.get("relation") == "same_sentence"]
    weak_sent = [p for p in protective if p.get("strength") == "weak" and p.get("relation") == "same_sentence"]
    scope = entry.get("scope") or {}
    status = scope.get("status") or "unknown"
    trigger = entry.get("trigger_check") or {}
    trigger_txt = entry.get("trigger") or ""
    pack_span = [h for h in ai_span if h.get("key") in PACKAGING_KEYS]
    claim_span = [h for h in ai_span if h.get("key") in ("F1_degree", "F7_causal", "F8_claim")]
    enum_span = [h for h in ai_span if h.get("key") == "F2_enum"]
    hedge_span = [h for h in ai_span if h.get("key") == "F6_hedge"]
    f8_span = [h for h in ai_span if h.get("key") == "F8_claim"]
    f1_span = [h for h in ai_span if h.get("key") == "F1_degree"]
    f7_span = [h for h in ai_span if h.get("key") == "F7_causal"]
    obs_flag = ctx.get("observational")
    if isinstance(obs_flag, bool):
        observational = obs_flag
    else:
        observational = bool(OBSERVATIONAL_RX.search(notes_text)) or bool(OBSERVATIONAL_RX.search(sent))

    if not entry.get("located"):
        trig = ("脚本触发「%s」仅按字面提示，" % _short(trigger_txt, 30)) if trigger_txt else ""
        return _res(entry, VERDICT_KEEP, "anchor_not_located", "低",
                    "候选锚点未能在原稿中定位（%s）；%s无可靠语境证据" % (loc.get("method") or "unknown", trig),
                    "锚点缺失，无法确认候选在原句中的功能；不凭脚本标记改动原文。",
                    "%s：未能在稿件中定位候选文字，无法回查原句语境，不臆测上下文。" % where,
                    "原样保留，暂不提出修改；须人工回看 Word 高亮或原稿后再定。", review=True)

    if status == "locked":
        feat = _fm(ai_span) or _fm(strong_ov[:2]) or ("脚本触发「%s」" % _short(trigger_txt, 30) if trigger_txt else "无 AI 形式")
        return _res(entry, VERDICT_KEEP, "scope_locked", "高",
                    "候选位于锁定段，按锁定要求逐字保留；相关形式/功能：%s" % feat,
                    "锁定范围（%s）内的程序性/声明性文字，只核对不改写，不参与正文润色。" % (scope.get("evidence") or "locked"),
                    _ev(where, quote, "候选位于锁定范围（%s），按作者锁定要求只核对、不改写。" % (scope.get("evidence") or "locked"), ctx_q),
                    "保留原样，不对锁定段内文字作任何修改；不得删除或弱化其中的程序性/声明性表述。")

    if status == "out_of_scope":
        feat = _fm(ai_span) or _fm(ai_sent[:2]) or "无 AI 形式"
        return _res(entry, VERDICT_KEEP, "scope_out_of_scope", "中",
                    "候选不在作者本轮编辑范围；观察到的形式：%s" % feat,
                    "超出编辑范围（%s），不越界修改，留给作者在本轮范围外处理。" % (scope.get("evidence") or "out_of_scope"),
                    _ev(where, quote, "该句不在本轮编辑范围内，不属于本次可提出修改的对象。", ctx_q),
                    "保留原样，不改动；不扩大候选范围。", review=True)

    if strong_ov:
        labels = _flabels(strong_ov)
        ov_keys = _keys(strong_ov)
        main = strong_ov[0]
        detail = _fm(strong_ov) or ""
        feat_ai = _fm(ai_span)
        if feat_ai:
            features = "%s；同跨度命中保护功能：%s" % (feat_ai, detail)
        else:
            extras = []
            if ai_sent:
                extras.append("同句的%s位于候选跨度之外，不扩大候选范围" % _fm(ai_sent, 2))
            if trigger.get("reproduced") is False:
                extras.append("脚本触发「%s」属于形式误触发，锚点语境未复现对应 AI 形式" % _short(trigger_txt, 34))
            features = "同跨度命中保护功能：%s%s" % (detail, ("；" + "；".join(extras)) if extras else "")
        m_short = _short(main.get("match", ""), 30)
        func_desc = PROTECT_FUNCTION_TEXT.get(main.get("key") or "", "")
        if func_desc:
            func = "在本句中，「%s」%s；候选与受保护文字重叠，删改会损失%s，属于正常学术表达。" % (
                m_short, func_desc, labels)
        else:
            func = "候选在原句中承担%s功能（%s），属于正常学术表达；删改会损失命题、步骤、条件或证据边界。" % (labels, "、".join(ov_keys))
        reason = "候选与「%s」重叠，承载%s，是句子成立所需的学术信息，不是空泛包装或价值拔高。" % (m_short, labels)
        handling = "保留原样，不作修改；不得按 AI 形式删改或弱化「%s」所承载的%s。" % (m_short, labels)
        return _res(entry, VERDICT_KEEP, "protected_overlap", "高", features, func, _ev(where, quote, reason, ctx_q), handling)

    if pack_span:
        labels = _flabels(pack_span)
        pack_txt = _fm(pack_span, 3)
        claim_txt = _fm(claim_span, 2)
        p_short = _short(pack_span[0].get("match", ""), 26)
        if strong_sent:
            s_lab = _flabels(strong_sent)
            s_match = _short(strong_sent[0].get("match", ""), 28)
            features = "包装/强调形式：%s；同句另有受保护陈述（%s「%s」）不在候选跨度内" % (pack_txt, s_lab, s_match)
            func = "候选是附着在受保护陈述前的%s外壳，本身不承载命题；句子的信息核心是同句的%s。" % (labels, s_lab)
            reason = "「%s」删去后不损失命题；同句「%s」承担%s，必须原样保留。" % (p_short, s_match, s_lab)
            handling = "仅清理%s「%s」这一外壳；必须原样保留同句的%s（如「%s」）以及全部事实、条件与限定，不改变原句命题强度。" % (labels, p_short, s_lab, s_match)
            conf = "中"
        else:
            extra = ("；同跨度还有%s" % claim_txt) if claim_txt else ""
            features = "包装/强调形式：%s%s" % (pack_txt, extra)
            func = "候选由%s构成，属于总结/强调/过渡类包装%s，不承载定义、方法顺序、条件或证据边界，删去后不损失事实信息。" % (labels, "，并伴随价值拔高" if claim_span else "")
            reason = "「%s」是通用套语或价值拔高，所在句未提出新的证据、条件或限定功能，清理后信息不损失。" % p_short
            handling = "仅清理%s「%s」；保留句中事实与主题陈述，使其强度不高于证据边界，不得引入新的因果或价值判断。" % (labels, p_short)
            conf = "高" if not claim_span else "中"
        return _res(entry, VERDICT_REVISE, "packaging_outside_protected" if strong_sent else "packaging_form",
                    conf, features, func, _ev(where, quote, reason, ctx_q), handling)

    agenda = RESEARCH_AGENDA_RX.search(sent or "")
    if agenda and not pack_span and (f8_span or enum_span or f7_span or hedge_span or f1_span):
        a_txt = _short(agenda.group(0), 24)
        feat = _fm(ai_span) or ("同句的%s" % _fm(ai_sent, 2))
        return _res(entry, VERDICT_KEEP, "future_research_agenda", "高",
                    "规范/方法学字面命中：%s；主语或语境为未来研究「%s」" % (feat, a_txt),
                    "针对未来研究的方法学议程或后续工作建议（「%s」），属于学术惯例内的研究展望，不是面向实践或政策的处方。" % a_txt,
                    _ev(where, quote, "该句以「%s」为对象，提出的是后续研究设计或检验方向，属于研究议程，不构成需要清理的越界处方。" % a_txt, ctx_q),
                    "保留原样；不得按规范断言删改面向未来研究的方法学建议。")

    if f8_span:
        m = _short(f8_span[0].get("match", ""), 24)
        target = PRACTICE_TARGET_RX.search(sent)
        proc_ctx = bool(PROC_RX.search(sent)) and not target
        if METHOD_HEADING_RX.search(heading) or proc_ctx:
            return _res(entry, VERDICT_KEEP, "procedural_requirement", "中",
                        "规范字面「%s」出现在方法/程序性语境（%s）" % (m, _short(heading, 20) or "程序性表述"),
                        "方法或程序性要求（操作规范、纳入/排除或记录标准），不是面向社会的价值断言。",
                        _ev(where, quote, "该句规定的是研究操作或程序标准，删改会损失方法可复现性。", ctx_q),
                        "保留原样；不得按规范断言删改方法/程序性要求。", review=True)
        if target and observational and PRACTICE_VERB_RX.search(sent):
            t_short = _short(target.group(0), 16)
            pres = _preserve_clause(strong_sent, weak_sent)
            handling = ("仅清理处方性表达「%s」；保留句中的关联主题与事实内容" % m
                        + ("；" + pres if pres else "")
                        + "；可将语气降调为对证据边界的审慎提示，不得引入新的因果、剂量或实践指令。")
            return _res(entry, VERDICT_REVISE, "practice_prescription_overreach", "高",
                        "规范断言：%s；以「%s」为实践对象，而材料属于观察性/综述类证据" % (_fm(f8_span + [h for h in f7_span if h not in f8_span], 3), t_short),
                        "基于观察性/关联性证据直接给出面向「%s」的实践指令，把关联外推为因果或行动处方，超出证据边界。" % t_short,
                        _ev(where, quote, "候选以「%s」直接下达实践要求，但材料仅提供关联/观察性证据，不能支撑因果或干预处方。" % m, ctx_q),
                        handling)
        pres = _preserve_clause(strong_sent, weak_sent)
        handling = "仅清理规范/价值断言「%s」；保留句中的事实与主题陈述" % m
        handling += ("；" + pres) if pres else ""
        handling += "；不得扩大候选范围，不得引入新的因果、剂量或价值判断。"
        return _res(entry, VERDICT_REVISE, "claim_without_protection", "中",
                    "规范/价值断言：%s；同跨度无定义、条件、否定或证据边界保护" % _fm(ai_span, 3),
                    "空泛的规范/价值断言，未与条件、证据或研究议程绑定，属于可清理的拔高或越界建议。",
                    _ev(where, quote, "候选是未绑定条件或证据的规范/价值断言，清理后不损失事实、方法或证据边界信息。", ctx_q),
                    handling,
                    review=True)

    if enum_span:
        e_txt = _short(enum_span[0].get("match", ""), 28)
        if METHOD_HEADING_RX.search(heading):
            return _res(entry, VERDICT_KEEP, "enumeration_in_methods", "中",
                        "编号/序数结构：%s；位于方法性章节（%s），与操作步骤绑定" % (_fm(enum_span, 2), _short(heading, 20)),
                        "方法流程中的编号步骤，承载操作先后或清单顺序，删去会削弱方法可复现性。",
                        _ev(where, quote, "「%s」对应的是方法步骤或操作清单，而非装饰性行文编号。" % e_txt, ctx_q),
                        "保留原样；不得按编号包装删改方法步骤的序号结构。")
        back = bool(BACK_HEADING_RX.search(heading)) or not heading
        pres = _preserve_clause(strong_sent, weak_sent)
        handling = "仅清理编号外壳，保留各并列项的事实内容"
        handling += ("；" + pres) if pres else ""
        handling += "；不得改变并列项的语义关系或扩大候选范围。"
        return _res(entry, VERDICT_REVISE, "decorative_enumeration", "中" if back else "低",
                    "编号/序数结构：%s；未与步骤、条件或优先级绑定" % _fm(enum_span, 2),
                    "装饰性序数罗列，仅用于组织行文，不承载方法顺序、条件或因果链，删去后不损失信息。",
                    _ev(where, quote, "「%s」只是行文编号，未见与之绑定的步骤、条件或优先级，属于模板化结构。" % e_txt, ctx_q),
                    handling,
                    review=not back)

    if hedge_span:
        support = _flabels(strong_sent + weak_sent)
        handling = "保留原样；不得删除或弱化该限制语所表达的或然性与适用范围。"
        if support:
            handling += "并保护同句的%s。" % support
        return _res(entry, VERDICT_KEEP, "hedge_epistemic", "中",
                    "模糊限制语：%s%s" % (_fm(hedge_span, 2), ("；同句保护：" + support) if support else ""),
                    "或然/程度限制语，用于限定结论强度或外推范围%s，通常保护证据边界。" % (("（%s）" % support) if support else ""),
                    _ev(where, quote, "限制语限定的是结论的确定性与适用范围，删去会拔高结论强度，不能按 AI 模糊语清理。", ctx_q),
                    handling, review=not support)

    if f1_span:
        d_txt = _short(f1_span[0].get("match", ""), 24)
        if STATS_RX.search(sent) or weak_sent:
            kinds = []
            if STATS_RX.search(sent):
                kinds.append("同句统计量/数据")
            if weak_sent:
                kinds.append("、".join(sorted({FUNCTION_TEXT.get(k, k) for k in _keys(weak_sent)})))
            if strong_sent:
                kinds.append("、".join(sorted({FUNCTION_TEXT.get(k, k) for k in _keys(strong_sent)})))
            return _res(entry, VERDICT_KEEP, "degree_with_data", "中",
                        "程度/比较字面：%s；%s" % (_fm(f1_span, 2), "；".join(kinds)),
                        "程度词修饰的是可核查的数据或统计比较（%s），属于统计/实证表述而非修辞拔高。" % "；".join(kinds),
                        _ev(where, quote, "「%s」与同句的数据、统计量或比较基线绑定，删改会损失定量信息或统计含义。" % d_txt, ctx_q),
                        "保留原样；不得按程度拔高词删改与数据、统计量或比较基线绑定的程度表述。")
        pres = _preserve_clause(strong_sent, weak_sent)
        handling = "仅清理拔高措辞「%s」，降调为中性表述；保留句中的事实陈述、条件与证据边界" % d_txt
        handling += ("；" + pres) if pres else ""
        handling += "；不得引入新的事实或评价。"
        return _res(entry, VERDICT_REVISE, "degree_inflation", "高",
                    "程度拔高/比较夸张：%s；所在句无对应统计量或数据支撑" % _fm(f1_span, 2),
                    "空泛的程度拔高措辞，用于抬高议题或结论的分量，不承载定义、条件或证据边界，清理后不损失事实信息。",
                    _ev(where, quote, "「%s」是通用拔高措辞，句中未见与之绑定的统计量、数据或条件限定。" % d_txt, ctx_q),
                    handling)

    if f7_span:
        causal_verbs = [h for h in f7_span if CAUSAL_VERB_RX.search(h.get("match", ""))]
        if causal_verbs and observational and not STATS_RX.search(sent) and not strong_sent:
            v_txt = _short(causal_verbs[0].get("match", ""), 16)
            return _res(entry, VERDICT_REVISE, "causal_overreach_observational", "中",
                        "因果动词：%s；材料为观察性/综述类证据，同句无统计量或实验设计支撑" % _fm(causal_verbs, 2),
                        "在只能支持关联的证据基础上使用因果动词，把相关表述为因果，属于需要降调的因果越界。",
                        _ev(where, quote, "「%s」将关联表述为因果，但材料仅提供观察性或综述类证据，不能支撑因果结论。" % v_txt, ctx_q),
                        "仅将因果动词「%s」降调为关联表述；保留句中的结果、数据与限定，不得删除结果本身。" % v_txt,
                        review=True)
        supported = bool(weak_sent) or bool(strong_sent) or bool(STATS_RX.search(sent))
        support_txt = ""
        if strong_sent:
            support_txt = "，同句有受保护陈述（%s）" % _flabels(strong_sent)
        elif supported:
            support_txt = "，同句有结果或比较陈述"
        c_txt = _short(f7_span[0].get("match", ""), 20)
        handling = "保留原样；不得把常规逻辑连接词当作因果拔高删除。"
        if strong_sent:
            handling += "并保护同句的%s。" % _flabels(strong_sent)
        return _res(entry, VERDICT_KEEP, "causal_connective", "中" if supported else "低",
                    "因果/推断连接词：%s；未见与观察性证据冲突的因果断言" % _fm(f7_span, 2),
                    "逻辑连接词用于串接论证或结果解释%s，本身不改变证据强度，不属于可清理的 AI 包装。" % support_txt,
                    _ev(where, quote, "「%s」是常规逻辑连接词，所在句未见超出证据的因果断言。" % c_txt, ctx_q),
                    handling, review=not supported)

    if ai_sent:
        sup = strong_sent + weak_sent
        func = "候选本身是常规学术表述，AI 式形式在候选跨度之外，按不扩大候选范围原则不据此判改。"
        handling = "保留原样，不作修改；不把候选范围扩大到句中的其他词语。"
        if sup:
            lab = _flabels(sup)
            sm = _short(sup[0].get("match", ""), 24)
            func = "候选所在的句子承担%s功能（如「%s」）；AI 式形式位于候选跨度之外，按不扩大候选范围原则不据此判改。" % (lab, sm)
            handling = "保留原样，不作修改；并保护同句的%s（如「%s」），不把候选范围扩大到句中的其他词语。" % (lab, sm)
        return _res(entry, VERDICT_KEEP, "ai_form_outside_span", "中",
                    "候选跨度内未命中 AI 形式；同句检测到的%s位于候选跨度之外" % _fm(ai_sent, 3),
                    func,
                    _ev(where, quote, "候选跨度内未见空泛包装或越界断言；检测到的形式位于候选之外，不扩大候选范围。", ctx_q),
                    handling, review=True)

    if trigger_txt:
        feat = "脚本触发「%s」仅按字面提示，锚点语境未复现对应 AI 形式" % _short(trigger_txt, 34)
    else:
        feat = "锚点语境未检测到 AI 形式"
    sup = strong_sent + weak_sent
    if sup:
        lab = _flabels(sup)
        sm = _short(sup[0].get("match", ""), 24)
        func = "候选所在的句子承担%s功能（如「%s」）；候选本身是常规学术表述，未发现空泛包装、拔高或越界处方。" % (lab, sm)
        handling = "保留原样，不作修改；并保护同句的%s（如「%s」）。" % (lab, sm)
    elif heading:
        func = "句子属于「%s」小节的常规学术陈述，未发现空泛包装、拔高或越界处方，脚本触发仅为形式线索。" % _short(heading, 24)
        handling = "保留原样，不作修改。"
    else:
        func = "句子为常规学术陈述，未发现空泛包装、拔高或越界处方，脚本触发仅为形式线索。"
        handling = "保留原样，不作修改。"
    return _res(entry, VERDICT_KEEP, "no_ai_form", "高" if trigger.get("reproduced") is False else "中",
                feat, func,
                _ev(where, quote, "候选在原句中未呈现空泛包装、价值拔高或越界断言，不构成编辑问题。", ctx_q),
                handling, review=trigger.get("reproduced") is True)


def notes_text(worksheet):
    parts = []
    for n in worksheet.get("notes") or []:
        if isinstance(n, dict):
            parts.append(str(n.get("text") or ""))
        else:
            parts.append(str(n))
    return "\n".join(parts)


def auto_decisions(worksheet, config=None):
    '''Derive one complete decision per worksheet candidate (input order).'''
    cfg = config if isinstance(config, dict) else worksheet.get("config")
    ctx = {"notes_text": notes_text(worksheet), "observational": genre_observational(cfg)}
    decisions = [decide_entry(e, ctx) for e in worksheet.get("candidates", [])]
    unc = []
    for d in decisions:
        if d.get("review"):
            unc.append("%s（%s）：置信度%s，建议人工复核语境后再定。" % (d["id"], d["rule"], d["certainty"]))
    return {"case_id": worksheet.get("case_id", ""), "status": "成功", "uncertainties": unc,
            "decisions": decisions, "engine": "wc_auto/1"}


def merged_auto_verdict(auto, cid):
    for d in auto.get("decisions", []):
        if d.get("id") == cid:
            return d.get("verdict")
    return None


def merge_decisions(auto, override):
    '''Overlay reviewer overrides on the auto decisions; keep coverage complete.'''
    from wc_build import load_decisions, canonical_decision
    ov = load_decisions(override)
    by_id = {}
    for d in ov.get("decisions", []):
        c = canonical_decision(d)
        if c["id"]:
            by_id[c["id"]] = c
    merged, seen = [], set()
    extra_unc = list(auto.get("uncertainties") or [])
    for d in auto.get("decisions", []):
        cid = d["id"]
        seen.add(cid)
        if cid in by_id:
            c = by_id[cid]
            d = dict(d)
            for key in ("verdict", "features", "context_function", "evidence", "handling", "certainty"):
                if c.get(key):
                    d[key] = c[key]
            d["rule"] = "manual_override"
            d["review"] = False
            changed = c.get("verdict") and c["verdict"] != merged_auto_verdict(auto, cid)
            missing = [k for k in ("features", "context_function", "evidence", "handling") if not c.get(k)]
            if changed and missing:
                extra_unc.append("%s：人工覆盖了判定但未提供 %s，已沿用自动文本，需核对语境依据。"
                                 % (cid, "、".join(missing)))
        merged.append(d)
    for cid, c in by_id.items():
        if cid not in seen and c.get("verdict"):
            merged.append({"id": cid, "verdict": c["verdict"], "features": c["features"],
                           "context_function": c["context_function"], "evidence": c["evidence"],
                           "handling": c["handling"], "certainty": c.get("certainty") or "",
                           "rule": "manual_extra", "review": False})
    for u in ov.get("uncertainties") or []:
        if u not in extra_unc:
            extra_unc.append(u)
    return {"case_id": ov.get("case_id") or auto.get("case_id", ""),
            "status": ov.get("status") or "成功", "status_detail": ov.get("status_detail", ""),
            "uncertainties": extra_unc, "decisions": merged,
            "engine": (auto.get("engine") or "") + "+override"}


def format_auto(auto):
    ds = auto.get("decisions", [])
    rev = sum(1 for d in ds if d.get("verdict") == VERDICT_REVISE)
    keep = sum(1 for d in ds if d.get("verdict") == VERDICT_KEEP)
    lines = ["auto decisions: %d (revise %d, keep %d, review %d)"
             % (len(ds), rev, keep, sum(1 for d in ds if d.get("review")))]
    for d in ds:
        lines.append("[%s] %s | %s | conf=%s%s | %s"
                     % (d["id"], d["verdict"], d["rule"], d["certainty"],
                        " | review" if d.get("review") else "", _short(d.get("evidence", ""), 90)))
    return "\n".join(lines)
