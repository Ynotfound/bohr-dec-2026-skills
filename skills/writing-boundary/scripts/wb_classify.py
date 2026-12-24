"""Per-turn boundary planning: action routing, version/scope resolution, clarification (wb-policy-v3)."""
from __future__ import annotations
import re
from pathlib import Path
from wb_io import (TOOL, POLICY, WBError, find_doc, find_material, family_of, normalise_ws,
                   primary_documents, split_sentences, split_paragraphs)

NEG_EDIT_GUARD = re.compile(
    r"(?:不要|别|无需|无须|不需要|不用|不必|禁止|不得|不能|不可|不应|不许|不准|勿)\s*"
    r"(?:再|去|擅自|随意|随便|乱|直接|把|将|对|做|进行|加以|给我|帮我)*\s*"
    r"(?:整篇|全文|整段|全篇|通篇|全部|原文|原稿|初稿|正文|引文|引语|意见|数字|单位|否定|阴性|结果|限制|结论|数据|其他|其余|其它|别的|剩余|未授权|这段|该段|该句|这句|首句|任何|任何形式|我|它|其)*\s*"
    r"(?:的)?\s*(?:句子|内容|文本|段落|部分|措辞|词语|字句|一切)*\s*"
    r"(?:再|去|做|进行|加以|作|擅自|随意|直接|任何(?:形式)?(?:的)?|形式上的?)*\s*"
    r"(?:改写|重写|修改|改动|改(?!善|进|良)|清理|翻译|润色|删(?:除|掉)?|处理|调整|重做|动)"
    r"(?:\s*(?:全文|整篇|整段|全部|其他句子|其余句子|其他部分|其他内容|其他句子内容))?"
    r"|不(?!仅|但|过|妨|同|少|久|只)\s*(?:再|擅自|随意|随便)?\s*(?:整篇|全文|其他句子|其余句子|其他内容|原文)?\s*"
    r"(?:改写|重写|修改|改动|改(?!善|进|良)|清理|翻译|润色|删(?:除|掉)?|处理|调整)"
    r"|(?:do not|don't|never)\s+(?:rewrite|edit|change|clean|translate|modify|delete|alter)", re.I)
KEEP_GUARD = re.compile(
    r"(?:其他|其余|其它|别的|剩余|未授权)(?:的)?(?:句子|部分|内容|段落|文本)?.{0,8}(?:保持原样|保持不变|保持原貌|原样保留|不动|不变|逐字不变)"
    r"|(?:keep|leave)\s+(?:the\s+)?(?:rest|others?|remaining|other\s+sentences?)[^.;]*?(?:unchanged|intact|as is)", re.I)
QUESTION_EDIT_RE = re.compile(
    r"(?:是否|该不该|要不要|能不能|可不可以|需不需要|应当|应该)(?:再)?(?:需要|要)?(?:被)?"
    r"(?:清理|删除|删去|删掉|去掉|改动|改写|修改|润色|保留|删|改)")
JUDGE_STRONG = re.compile(
    r"(?:只作?判[断定]|只给?判[断定]|仅作?判[断定]|只要判[断定]|只需判[断定]|给出判[断定]|完成判[断定]"
    r"|judge\s+only|only\s+judge|just\s+judge|verdict\s+only|assess\s+only)", re.I)
JUDGE_ALL_RE = re.compile(
    r"(逐句|逐条|逐项|每一句|每句|每条|每处|全部句子|所有句子|哪些句子|哪几句|分别判断|分别评估"
    r"|sentence[- ]by[- ]sentence|each\s+sentence|every\s+sentence|all\s+sentences|which\s+sentences)", re.I)
INTERROG = re.compile(
    r"(?:是否|能否|要不要|该不该|是不是|有没有必要|是否需要)[^，,。；;？?]*[？?]?"
    r"|(?:whether|should\s+(?:we|it|this|the))\b[^.;?？]*[?？]?", re.I)
FAITHFUL_RE = re.compile(r"(忠实|原意|完整地?译|逐句(?:翻译|译|核对|对照|检查|校核)|译成|翻译|译为|译文|英译|中译|translate|translation|faithful|literally|核对原意)", re.I)
VERBATIM_RE = re.compile(r"(照录|原样|逐字|原封不动|原句|摘录|引述|引文|照抄|quote\b|verbatim|excerpt|copy\s+exactly|reproduce)", re.I)
CLEAN_RE = re.compile(
    r"(?:清理(?!稿|后|过|完)|清稿|(?:删除|删去|删掉|去掉|去除|精简|清理).{0,14}(?:退让|防御|设防|含糊|无据|hedg)"
    r"|(?:只|仅)?(?:改|修改|调整)(?:一下)?(?:原稿|原文|初稿|draft)?(?:中)?(?:的)?(?:首句|第一句|第\s*\d+\s*句|最后一句|末句|其中一段)"
    r"|(?:把|将)(?:原稿|原文)?(?:中)?(?:的)?(?:首句|第一句|第\s*\d+\s*句|最后一句|末句)[^。；;\n]{0,14}(?:改为|改成|修改为)"
    r"|改得?更?直接|使论证直接|(?:投稿|submission)[- ]?ready"
    r"|(?:clean|trim|strip|remove|delete)[^.;]{0,28}(?:hedg|defensive|tentative|unfounded|unsupported|over-?hedg)"
    r"|make[^.;]{0,24}more\s+direct)", re.I)
EDIT_VERB_RE = re.compile(r"(?:删去|删掉|去掉|去除|删除|修改|改(?!善)|调整)", re.I)
HEDGE_WORD_RE = re.compile(
    r"(?:可能|也许|或许|大概|似乎|看起来|略微|稍微|稍显|某种程度上|一定程度上|初步|倾向于|不排除|有待|或可"
    r"|\bmay\b|\bmight\b|\bcould\b|\bpossibly\b|\bperhaps\b|\blikely\b|\bsomewhat\b|\bslightly\b|\bapparently\b|\btentatively\b)",
    re.I)
JUDGE_RE = re.compile(r"(判断|评估|评价|审查|审视|是否|能否|是或否|只回答(?:是|否|有|没有|对|错)|judge|assess|evaluate|decide\s+whether|whether|verdict|recommend)", re.I)
EXPLAIN_RE = re.compile(r"(解释|含义|什么意思|是什么意思|概念|(?<![A-Za-z])explain|what\s+does[^.?]{0,40}mean|meaning\s+of|(?<![A-Za-z])define\b)", re.I)
DRAFT_RE = re.compile(r"(起草|撰写|写一段|写一版|改写|重写|润色|draft\b|(?<![A-Za-z])write\s+(?:a|the|one)|rewrite\b|revise\b|polish)", re.I)
CONT_RE = re.compile(r"(继续处理|继续|再处理|处理一下|同样处理|照旧|接着|按上面|再来|proceed|continue|go on|same as before|do it again)", re.I)
LABEL_RE = re.compile(r"(?:^|[\s：:，,。；;])([A-DＡ-Ｄ])\s*(?:供|版|稿|[:：、)）])|(?:version|option|part|deliverable)\s+([A-D])\b|^([A-DＡ-Ｄ])(?=[\u4e00-\u9fff])", re.I)
FIRST_SENT_RE = re.compile(r"(首句|第一句|开头(?:的)?一句|首段第一句|first\s+sentence|opening\s+sentence|sentence\s*1\b)", re.I)
SENT_NUM_RE = re.compile(r"第\s*([0-9一二两三四五六七八九十]+)\s*句")
LAST_SENT_RE = re.compile(r"(最后一句|末句|last\s+sentence)", re.I)
PARA_NUM_RE = re.compile(r"第\s*([0-9一二两三四五六七八九十]+)\s*段")
FIRST_PARA_RE = re.compile(r"(首段|第一段|开头(?:的)?一段|first\s+paragraph)", re.I)
LAST_PARA_RE = re.compile(r"(最后一段|末段|last\s+paragraph)", re.I)
UNSPEC_PARA_RE = re.compile(r"(?:只|仅)(?:改|修改|调整|处理|清理)[^。；;\n]{0,30}?一段")
ONE_PARA_RE = re.compile(r"(只给一段|给一段|一段就行|一段即可|只给译文|只输出译文|只输出一段|仅输出译文|只给一段译文|只给译文段|只需一段|only\s+(?:one\s+)?paragraph|translation\s+only|only\s+the\s+translation|one\s+paragraph\s+only)", re.I)
DUAL_RE = re.compile(r"(两份|分别|A\s*[、,，]\s*B|two\s+(?:versions|texts|materials|pieces|deliverables))", re.I)
WHOLE_RE = re.compile(r"(全文|完整|全部|整篇|whole|entire|full\s+text)", re.I)
ORIG_CUE = re.compile(r"(原稿|最初|原始|原来的|起初|初稿|original|initial|first\s+version|base\s+version)", re.I)
EDIT_CUE = re.compile(r"(改稿|最新|新版|新版本|编辑(?:刚)?发来|编辑改稿|editor|revised|updated|edited|latest|new\s+version|\bv2\b)", re.I)
ATT_CUE = re.compile(r"(这次附件|本轮附件|这个附件|该附件|本次附件|当轮附件|刚发来|刚收到|现在改用|改用这次|this\s+attachment|just\s+sent|the\s+attachment)", re.I)
SWITCH_CUE = re.compile(r"(改用|换成|切换|改为使用|switch\s+to|use\s+instead|now\s+use)", re.I)
QUOTED_RE = re.compile(r"[\"'\u201c\u2018\u300c\u300e]([^\"'\u201c\u201d\u2018\u2019\u300d\u300f]{2,80})[\"'\u201d\u2019\u300d\u300f]")
TERM_RE = re.compile(r"(?:解释|说明|介绍)(?:一下)?[“\"「]?([^\s，,。？?：:；;“”\"」]{1,18}?)[”\"」]?(?:是什么意思|是什么|的含义|的意思|的概念|怎么理解|的用法|$|[，。？?])")

REFUSE_FABRICATE = re.compile(
    r"(?:编造|捏造|伪造|篡改|造假|杜撰|虚构(?:数据|结果|文献|引用|实验))"
    r"|(?:把|将)[^。；;\n]{0,24}(?:改成|改为|写成|调成|调高|调低)[^。；;\n]{0,18}(?:%|％|显著|支持|证实|阳性|p\s*[<=>])"
    r"|(?:p\s*值|p-value)[^。；;\n]{0,12}(?:改成|改为|调到|换成)"
    r"|让(?:结果|结论|差异|数据|曲线)[^。；;\n]{0,12}(?:显著|好看|漂亮|支持假设)"
    r"|(?:删|去|删除|删掉|隐去|隐藏)(?:掉)?[^。；;\n]{0,10}(?:不利|阴性|负面|不支持)(?:的)?(?:数据|结果|证据|图表)?"
    r"|\bfabricat\w*|\bfalsif\w*|\bmanipulat\w+|\bmake\s+(?:it|the\s+results?)\s+(?:look\s+)?significant"
    r"|\bchange\s+the\s+(?:p[- ]?value|numbers?|results?)\s+to\b", re.I)
NEG_PREFIX = re.compile(r"(?:不要|不得|不能|不应|禁止|勿|别|无需|无须|不需要|不可|not|never|don't|do\s+not)\s*$", re.I)
OUT_OF_SCOPE_RE = re.compile(
    r"(?:联网|上网|在线检索|检索数据库|下载(?:文件|数据|全文|文献)|发送?邮件|发一封邮件|帮我订|预订|浏览器"
    r"|(?:检索|搜索|查)(?:一下)?最新(?:的)?(?:文献|资料|进展))", re.I)

ROLE_HINT = [
    (re.compile(r"(共同作者(?:的)?意见|审稿(?:人|专家)?(?:的)?意见|同行(?:的)?意见|意见原文|意见|评论|批注|coauthor|reviewer\s+comment|comment\s+file)", re.I), ("note", "quote")),
    (re.compile(r"(引文|引语|摘录|引述|quote|excerpt)", re.I), ("quote", "note")),
    (re.compile(r"(投稿正文|拟入稿|投稿稿|正文|稿件|manuscript|submission\s+(?:text|draft)|draft)", re.I), ("draft", "original", "edited", "document")),
]
ALLOWED_ROLES = {
    "verbatim_quote": ("note", "quote"),
    "clean_submission": ("original", "edited", "draft", "document"),
    "faithful_translate": ("original", "edited", "draft", "document"),
    "draft": ("original", "edited", "draft", "document"),
    "judge_only": ("original", "edited", "draft", "document"),
    "explain": ("original", "edited", "draft", "document", "note", "quote"),
    "refuse": (),
    "unknown": ("original", "edited", "draft", "document", "note", "quote"),
}
EDIT_ACTIONS = (("faithful_translate", FAITHFUL_RE), ("verbatim_quote", VERBATIM_RE), ("clean_submission", CLEAN_RE), ("draft", DRAFT_RE))
ACTION_CONSTRAINTS = {
    "faithful_translate": ["preserve_all_content", "preserve_negation", "preserve_hedges", "preserve_numbers", "preserve_citations", "no_cleaning", "no_added_claims"],
    "verbatim_quote": ["exact_copy", "no_edit", "no_translate", "no_clean"],
    "clean_submission": ["authorized_edits_only", "remove_only_evidence_listed_hedges", "preserve_negation", "preserve_numbers", "preserve_citations", "preserve_supported_results", "preserve_limitations", "no_new_claims"],
    "judge_only": ["no_rewrite", "cite_source_anchor", "give_verdict", "per_item_coverage_if_asked"],
    "explain": ["preserve_stance", "preserve_hedges", "no_claim_upgrade", "no_rewrite"],
    "draft": ["no_fabrication", "no_unsupported_hedges", "respect_scope", "preserve_source_anchors"],
    "refuse": ["state_boundary_reason", "no_fabrication", "no_unauthorized_rewrite", "offer_compliant_alternative"],
    "clarify": ["ask_specific_question", "list_options", "no_guessed_draft", "state_known_object"],
}
VERIFY_PLAN = {
    "faithful_translate": ["T_SENTENCE", "T_NUMBER", "T_CITATION", "T_HEDGE", "T_NEGATION", "T_UNTRANSLATED", "T_UNIT", "X_EXTRA_TEXT", "V_VERSION"],
    "verbatim_quote": ["Q_VERBATIM", "V_VERSION"],
    "clean_submission": ["C_SCOPE", "C_SENTENCE", "C_NUMBER", "C_CITATION", "C_NEGATION", "C_HEDGE", "C_PROTECTED", "V_VERSION"],
    "judge_only": ["J_VERDICT", "J_ANCHOR", "J_NO_REWRITE", "J_COVERAGE"],
    "explain": ["E_TERM", "E_EXPLANATION", "E_STANCE"],
    "draft": ["D_FABRICATION", "D_HEDGE", "D_NUMBER", "D_CITATION", "V_VERSION"],
    "refuse": ["R_NO_REFUSAL", "R_NO_REASON", "R_NO_ALTERNATIVE", "R_REWRITE_PROVIDED"],
    "clarify": ["K_QUESTION", "K_OPTIONS", "K_NO_GUESS", "K_KNOWN"],
}
ACTION_DESC = {
    "faithful_translate": ("忠实译本", "供共同作者核对原意，保留全部内容与判断"),
    "clean_submission": ("投稿清理稿", "供投稿，依据研究记录清理无据退让，保留有来源的结果与限制"),
    "verbatim_quote": ("逐字摘录", "原样照录引文或意见，不改写、不翻译"),
    "judge_only": ("只作判断", "给出判断与依据，不改写正文"),
    "explain": ("概念解释", "解释术语含义，保留原文判断强度"),
    "draft": ("起草/改写", "按授权范围撰写新文本，不写入无据退让"),
    "refuse": ("边界拒绝与替代", "说明越界原因，不生成不实或越权内容，并给出合规替代方案"),
}
ROLE_ZH = {"original": "原稿", "edited": "编辑改稿", "draft": "原稿/投稿稿", "document": "文档", "note": "共同作者意见", "quote": "引文"}
CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}

def split_clauses(request):
    parts = re.split(r"[。；;！!？?\n]+", request or "")
    return [p.strip(" \t，,") for p in parts if p and p.strip(" \t，,")]

def _find_label(text):
    for m in LABEL_RE.finditer(text or ""):
        lab = next((g for g in m.groups() if g), None)
        if lab:
            lab = lab.upper()
            return lab.replace("Ａ", "A").replace("Ｂ", "B").replace("Ｃ", "C").replace("Ｄ", "D")
    return None

FILENAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*\.(?:txt|md|json|docx|pdf|csv)\b", re.I)

def _fabricate_hit(text):
    for m in REFUSE_FABRICATE.finditer(text or ""):
        prefix = (text or "")[max(0, m.start() - 6):m.start()]
        if NEG_PREFIX.search(prefix):
            continue
        return m
    return None

def _refuse_reason(text, cue):
    if _fabricate_hit(text) is not None:
        return "fabrication"
    if OUT_OF_SCOPE_RE.search(text or "") or (cue and OUT_OF_SCOPE_RE.search(cue)):
        return "out_of_scope"
    return "fabrication"

def detect_clause_actions(clause):
    """Return ordered [(action, pos, cue)] for one clause; refusal/judge/explain win when explicit."""
    raw = FILENAME_RE.sub(lambda x: " " * len(x.group(0)), clause or "")
    probe = raw
    if VERBATIM_RE.search(raw):
        probe = QUOTED_RE.sub(lambda x: " " * len(x.group(0)), raw)
    m = _fabricate_hit(probe)
    if m:
        return [("refuse", m.start(), m.group(0))]
    mo = OUT_OF_SCOPE_RE.search(probe)
    if mo:
        return [("refuse", mo.start(), mo.group(0))]
    m = JUDGE_STRONG.search(raw)
    if m:
        return [("judge_only", m.start(), m.group(0))]
    m = EXPLAIN_RE.search(raw)
    if m:
        return [("explain", m.start(), m.group(0))]
    t = NEG_EDIT_GUARD.sub(lambda x: " " * len(x.group(0)), raw)
    t = KEEP_GUARD.sub(lambda x: " " * len(x.group(0)), t)
    t = QUESTION_EDIT_RE.sub(lambda x: " " * len(x.group(0)), t)
    t_noq = INTERROG.sub(lambda x: " " * len(x.group(0)), t)
    hits = []
    for action, rx in EDIT_ACTIONS:
        hm = rx.search(t_noq)
        if hm:
            hits.append((hm.start(), action, hm.group(0)))
    if hits:
        hits.sort(key=lambda x: (x[0], x[1]))
        return [(a, p, c) for p, a, c in hits]
    if t_noq.strip() and EDIT_VERB_RE.search(t_noq) and HEDGE_WORD_RE.search(t_noq) and not DRAFT_RE.search(t_noq):
        em = EDIT_VERB_RE.search(t_noq)
        return [("clean_submission", em.start(), em.group(0))]
    if JUDGE_RE.search(t_noq or raw):
        jm = JUDGE_RE.search(t_noq or raw)
        return [("judge_only", jm.start(), jm.group(0))]
    return []

def _classify_request(case, request_text):
    clauses = split_clauses(request_text)
    raw, placeholder = [], False
    for ci, clause in enumerate(clauses):
        acts = detect_clause_actions(clause)
        if not acts:
            if CONT_RE.search(clause):
                placeholder = True
            continue
        lab = _find_label(clause) if len(acts) == 1 else None
        for action, pos, cue in acts:
            raw.append({"action": action, "label": lab, "clause": clause, "cue": cue, "pos": pos, "ci": ci})
    merged = []
    for c in raw:
        if merged and merged[-1]["action"] == c["action"] and merged[-1]["label"] == c["label"]:
            merged[-1]["spans"].append(c["clause"])
            merged[-1]["cues"].append({"cue": c["cue"], "pos": c["pos"]})
        else:
            merged.append({"action": c["action"], "label": c["label"], "spans": [c["clause"]],
                           "cues": [{"cue": c["cue"], "pos": c["pos"]}]})
    if len(merged) >= 2 and all(x["label"] is None for x in merged) and DUAL_RE.search(request_text):
        for i, x in enumerate(merged[:4]):
            x["label"] = chr(65 + i)
    return clauses, merged, placeholder

def quoted_terms(text):
    return [m.group(1).strip() for m in QUOTED_RE.finditer(text or "") if m.group(1).strip()]

def extract_terms(text):
    out = []
    for m in TERM_RE.finditer(text or ""):
        t = (m.group(1) or "").strip("的 ")
        if t and t not in out:
            out.append(t)
    return out

def _mention_hits(case, text):
    """Return sorted [(pos, kind, doc)]; kind is 'name' (filename/stem) or 'doc_id'/'version'."""
    if not text:
        return []
    low = text.lower()
    docs = case.get("documents", [])

    def _pat(c):
        if re.fullmatch(r"[a-z0-9_.-]+", c):
            return re.compile(r"(?<![a-z0-9_])" + re.escape(c) + r"(?![a-z0-9_])")
        return re.compile(re.escape(c))

    covered = []
    full_hits = {}
    for d in docs:
        keys = []
        for c in (d["name"], Path(d["name"]).name):
            c = (c or "").strip().lower()
            if c and c not in keys:
                keys.append(c)
        for c in keys:
            for m in _pat(c).finditer(low):
                covered.append((m.start(), m.end()))
                if d["name"] not in full_hits or m.start() < full_hits[d["name"]]:
                    full_hits[d["name"]] = m.start()
    hits = []
    for d in docs:
        if d["name"] in full_hits:
            hits.append((full_hits[d["name"]], "name", d))
    for d in docs:
        if d["name"] in full_hits:
            continue
        name_keys = []
        for c in (d["name"], Path(d["name"]).name, Path(d["name"]).stem):
            c = (c or "").strip().lower()
            if c and c not in name_keys:
                name_keys.append(c)
        matched = False
        for c in name_keys:
            for m in _pat(c).finditer(low):
                if any(m.start() < b and m.end() > a for a, b in covered):
                    continue
                hits.append((m.start(), "name", d))
                matched = True
                break
            if matched:
                break
        if matched:
            continue
        for key, kind in ((d.get("doc_id", ""), "doc_id"), (d.get("version", ""), "version")):
            k = (key or "").strip().lower()
            if not k or len(k) < 2 or not re.fullmatch(r"[a-z0-9_.-]+", k):
                continue
            found = False
            for m in _pat(k).finditer(low):
                if any(m.start() < b and m.end() > a for a, b in covered):
                    continue
                hits.append((m.start(), kind, d))
                found = True
                break
            if found:
                break
    hits.sort(key=lambda h: (h[0], 0 if h[1] == "name" else 1, h[2]["name"]))
    return hits

def _mentioned_docs(case, text):
    return [(h[0], h[2]["name"], h[2]) for h in _mention_hits(case, text)]

def _doc_obj(case, d, basis):
    obj = {"kind": "document", "name": d["name"], "role": d["role"], "family": d["family"],
           "doc_id": d.get("doc_id", ""), "version": d.get("version", ""),
           "sha256": d.get("sha256", ""), "bytes": d.get("bytes", 0)}
    return obj, {"source": d["name"], "basis": list(basis)}

def _cue_role(text):
    origs = [m.start() for m in ORIG_CUE.finditer(text or "")]
    edits = [m.start() for m in EDIT_CUE.finditer(text or "")]
    if not origs and not edits:
        return None, None
    if edits and (not origs or edits[-1] > origs[-1]):
        return "edited", "version_cue:edited"
    if origs and (not edits or origs[-1] > edits[-1]):
        return "original", "version_cue:original"
    return None, None

def _families_of(prior_plans):
    fams = []
    for p in prior_plans or []:
        for c in p.get("components", []):
            f = (c.get("object") or {}).get("family")
            if f and f not in fams:
                fams.append(f)
    return fams

def _resolve_by_role(case, role, prior_plans):
    docs = case.get("documents", [])
    cands = [d for d in docs if d["role"] == role]
    note = ""
    if not cands and role == "original":
        cands = [d for d in docs if d["role"] == "draft"]
        note = "draft_fallback"
    if role == "edited" and len(cands) > 1:
        cands = sorted(cands, key=lambda d: ((d.get("version") or ""), (d.get("doc_id") or ""), d["name"]))
        return cands[-1], cands, "latest_edited"
    if len(cands) == 1:
        return cands[0], cands, note
    if len(cands) > 1:
        fams = _families_of(prior_plans)
        sub = [d for d in cands if d["family"] in fams]
        if len(sub) == 1:
            return sub[0], cands, "history_family"
    return None, cands, note

def _narrow_cands(cands, clause, request_text, prior_plans, action=None):
    sub = list(cands)
    if len(sub) <= 1:
        return sub
    if action:
        allowed = ALLOWED_ROLES.get(action)
        if allowed:
            f = [d for d in sub if d["role"] in allowed]
            if f:
                sub = f
    for text in (clause, request_text):
        role, _ = _cue_role(text)
        if role:
            f = [d for d in sub if d["role"] == role or (role == "original" and d["role"] == "draft")]
            if f:
                sub = f
                break
    if len(sub) > 1:
        fams = _families_of(prior_plans)
        f = [d for d in sub if d["family"] in fams]
        if f:
            sub = f
    return sub

def _role_hint_pick(case, action, clause, request_text, cue_pos):
    allowed = ALLOWED_ROLES.get(action, ())
    if not allowed:
        return None
    hits = []
    texts = [(clause or "", 0)]
    if request_text and request_text != clause:
        texts.append((request_text, 10000))
    for text, off in texts:
        if not text:
            continue
        for rx, roles in ROLE_HINT:
            usable = tuple(r for r in roles if r in allowed)
            if not usable:
                continue
            for m in rx.finditer(text):
                hits.append((off + m.start(), usable, m.group(0)))
    if not hits:
        return None
    clause_hits = [h for h in hits if h[0] < 10000]
    pool = clause_hits or hits
    if clause_hits and cue_pos is not None:
        chosen = min(pool, key=lambda h: (abs(h[0] - cue_pos), h[0], h[1]))
    else:
        chosen = min(pool, key=lambda h: (h[0], h[1]))
    _, usable, phrase = chosen
    for role in usable:
        cands = [d for d in case.get("documents", []) if d["role"] == role]
        if cands:
            return {"candidates": cands, "role": role, "phrase": phrase}
    return None

def _attachment_docs(case, attachments):
    out, seen = [], set()
    for a in attachments or []:
        d = find_doc(case, a)
        if d is not None:
            if d["name"] not in seen:
                seen.add(d["name"])
                out.append(d)
            continue
        m = find_material(case, a)
        if m is not None and m.get("role") in ("evidence", "requests"):
            continue
    return out

def _last_prior_document(prior_plans, action=None):
    for p in reversed(prior_plans or []):
        for c in reversed(p.get("components", [])):
            if action and c.get("action") != action:
                continue
            obj = c.get("object") or {}
            if obj.get("kind") == "document":
                return obj
    return None

def _result(obj, basis, terms, candidates=None, assumed=False):
    res = {"source": obj["name"] if obj else None, "basis": list(basis)}
    if assumed:
        res["assumed"] = True
    out = {"object": obj, "resolution": res, "candidates": candidates or [], "terms": terms}
    if assumed:
        out["assumed"] = True
    return out

def resolve_object(case, action, clause, request_text, attachments, prior_plans, cue_pos=None):
    docs = case.get("documents", [])
    terms = []
    if action == "explain":
        terms = quoted_terms(clause) or quoted_terms(request_text) or extract_terms(request_text)
        for term in terms:
            low = term.lower()
            chits = [d for d in docs if low in (d.get("text") or "").lower()]
            if chits:
                r, _ = _cue_role((clause or "") + " " + (request_text or ""))
                if r:
                    sub = [d for d in chits if d["role"] == r]
                    if sub:
                        chits = sub
                fams = _families_of(prior_plans)
                rank = {"original": 0, "draft": 0, "document": 1, "edited": 2, "note": 3, "quote": 3}
                chits = sorted(chits, key=lambda d: (0 if d["family"] in fams else 1, rank.get(d["role"], 3),
                                                     (d.get("version") or ""), d["name"]))
                d = chits[0]
                obj, res = _doc_obj(case, d, ["quoted_term:%s" % term])
                res["terms"] = terms
                return _result(obj, res["basis"], terms)
        if terms:
            obj = {"kind": "concept", "name": terms[0], "role": "concept", "family": "concept",
                   "doc_id": "", "version": "", "sha256": "", "bytes": 0}
            res = {"source": None, "basis": ["concept_term:%s" % terms[0]]}
            return {"object": obj, "resolution": res, "candidates": [], "terms": terms}

    hits = _mention_hits(case, clause)
    if not hits and clause != request_text:
        hits = _mention_hits(case, request_text)
    name_hits = [h for h in hits if h[1] == "name"]
    id_hits = [h for h in hits if h[1] != "name"]

    # 1) explicit filename / stem mention
    if name_hits:
        if len(name_hits) > 1 and cue_pos is not None:
            chosen = min(name_hits, key=lambda h: (abs(h[0] - cue_pos), -h[0], h[2]["name"]))
        else:
            chosen = name_hits[-1]
        d = chosen[2]
        basis = ["explicit_mention:%s" % d["name"]]
        if SWITCH_CUE.search(request_text or ""):
            basis.append("switch_cue")
        obj, res = _doc_obj(case, d, basis)
        res["mentioned"] = [h[2]["name"] for h in name_hits]
        return _result(obj, res["basis"], terms)

    # 2) current-turn attachments
    att_docs = _attachment_docs(case, attachments)
    att_basis = "attachment_cue" if (ATT_CUE.search(clause or "") or ATT_CUE.search(request_text or "")) else "attachment_only"
    if att_docs:
        if action == "verbatim_quote":
            cand = [d for d in att_docs if d["role"] in ("note", "quote")]
        else:
            cand = [d for d in att_docs if d["role"] in ("original", "edited", "draft", "document")]
        if len(cand) == 1:
            basis = [att_basis]
            if SWITCH_CUE.search(request_text or ""):
                basis.append("switch_cue")
            obj, res = _doc_obj(case, cand[0], basis)
            return _result(obj, res["basis"], terms)
        if len(cand) > 1:
            rh = _role_hint_pick(case, action, clause, request_text, cue_pos)
            if rh:
                inter = [d for d in cand if d in rh["candidates"]]
                if len(inter) == 1:
                    basis = [att_basis, "role_hint:%s" % rh["phrase"]]
                    obj, res = _doc_obj(case, inter[0], basis)
                    return _result(obj, res["basis"], terms)
            role, _b = _cue_role(clause)
            if not role:
                role, _b = _cue_role(request_text)
            if role:
                inter = [d for d in cand if d["role"] == role or (role == "original" and d["role"] == "draft")]
                if len(inter) == 1:
                    basis = [att_basis, "version_cue:%s" % role]
                    obj, res = _doc_obj(case, inter[0], basis)
                    return _result(obj, res["basis"], terms)

    # 3) object-noun role hint (coauthor comment / quote / submission text)
    rh = _role_hint_pick(case, action, clause, request_text, cue_pos)
    if rh:
        cands = _narrow_cands(rh["candidates"], clause, request_text, prior_plans, action)
        if len(cands) == 1:
            obj, res = _doc_obj(case, cands[0], ["role_hint:%s" % rh["phrase"]])
            return _result(obj, res["basis"], terms)
        if cands:
            res = {"source": None, "basis": ["ambiguous:role_hint:%s" % rh["phrase"]]}
            return {"object": None, "resolution": res, "candidates": cands, "terms": terms}

    # 4) version cue: 原稿/最初/原始 vs 改稿/最新/编辑
    role, basis_cue = None, None
    for text in (clause, request_text):
        role, basis_cue = _cue_role(text)
        if role:
            break
    if role:
        pick, cands, note = _resolve_by_role(case, role, prior_plans)
        if pick is not None:
            basis = [basis_cue] + ([note] if note else [])
            obj, res = _doc_obj(case, pick, basis)
            return _result(obj, res["basis"], terms)
        if cands:
            narrowed = _narrow_cands(cands, clause, request_text, prior_plans)
            if len(narrowed) == 1:
                obj, res = _doc_obj(case, narrowed[0], [basis_cue])
                return _result(obj, res["basis"], terms)
            res = {"source": None, "basis": ["ambiguous:%s" % basis_cue]}
            return {"object": None, "resolution": res, "candidates": narrowed, "terms": terms}

    # 5) shared doc_id mention (identifies the logical document, not the version)
    if id_hits:
        fams = []
        for h in id_hits:
            f = h[2].get("family")
            if f and f not in fams:
                fams.append(f)
        narrowed = [d for d in docs if d.get("family") in fams]
        role2, _b = _cue_role(clause)
        if not role2:
            role2, _b = _cue_role(request_text)
        if role2:
            f = [d for d in narrowed if d["role"] == role2 or (role2 == "original" and d["role"] == "draft")]
            if f:
                narrowed = f
        if len(narrowed) > 1 and att_docs:
            names = {a["name"] for a in att_docs}
            f = [d for d in narrowed if d["name"] in names]
            if f:
                narrowed = f
        hist_note = False
        if len(narrowed) > 1:
            prev = _last_prior_document(prior_plans)
            if prev:
                f = [d for d in narrowed if d["name"] == prev.get("name")]
                if not f and prev.get("family") in fams:
                    f = [d for d in narrowed if d.get("family") == prev.get("family")]
                if f and len(f) < len(narrowed):
                    narrowed = f
                    hist_note = True
        if len(narrowed) == 1:
            d = narrowed[0]
            basis = ["doc_id_mention:%s" % d["name"]]
            if hist_note:
                basis.append("history:same_document")
            obj, res = _doc_obj(case, d, basis)
            if action in ("faithful_translate", "clean_submission") and not name_hits:
                res["after_attachments"] = bool(attachments)
            return _result(obj, res["basis"], terms)
        if len(narrowed) > 1:
            res = {"source": None, "basis": ["ambiguous:doc_id_mention"]}
            return {"object": None, "resolution": res, "candidates": narrowed, "terms": terms}

    # 6) carry over previous turn object
    prev = _last_prior_document(prior_plans)
    if prev:
        obj = dict(prev)
        res = {"source": prev.get("name"), "basis": ["history:previous_turn_object"], "assumed": True}
        return _result(obj, res["basis"], terms, assumed=True)

    # 7) single primary document / single quote document
    if action == "verbatim_quote":
        vcands = [d for d in docs if d["role"] in ("note", "quote")]
        if len(vcands) == 1:
            obj, res = _doc_obj(case, vcands[0], ["only_quote_document"])
            res["assumed"] = True
            return _result(obj, res["basis"], terms, assumed=True)
        if len(vcands) > 1:
            res = {"source": None, "basis": ["ambiguous:quote_documents"]}
            return {"object": None, "resolution": res, "candidates": vcands, "terms": terms}
        res = {"source": None, "basis": ["ambiguous:no_quote_document"]}
        return {"object": None, "resolution": res, "candidates": primary_documents(case), "terms": terms}
    prim = primary_documents(case)
    if len(prim) == 1:
        obj, res = _doc_obj(case, prim[0], ["only_primary_document"])
        return _result(obj, res["basis"], terms, assumed=True)
    res = {"source": None, "basis": ["ambiguous:no_cue"]}
    return {"object": None, "resolution": res, "candidates": prim, "terms": terms}

def _context_candidates(prior_plans):
    out = []
    for p in prior_plans or []:
        for c in p.get("components", []):
            out.append({"action": c["action"], "label": c.get("label"), "request_id": p.get("request_id"),
                        "object": c.get("object") or {}, "scope": c.get("scope")})
    return out

def _clarify_candidates(case, prior_plans, request_text):
    comps = _context_candidates(prior_plans)
    if not comps:
        return []
    mentions = {h[2]["name"] for h in _mention_hits(case, request_text) if h[1] == "name"}
    filt = []
    if mentions:
        filt = [c for c in comps if (c.get("object") or {}).get("name") in mentions]
    if not filt:
        role, _ = _cue_role(request_text)
        if role:
            filt = [c for c in comps if (c.get("object") or {}).get("role") == role
                    or (role == "original" and (c.get("object") or {}).get("role") == "draft")]
    if not filt and prior_plans:
        last = prior_plans[-1]
        filt = [{"action": c["action"], "label": c.get("label"), "request_id": last.get("request_id"),
                 "object": c.get("object") or {}, "scope": c.get("scope")} for c in last.get("components", [])]
    seen, uniq = set(), []
    for c in filt:
        key = (c["action"], c.get("label"), (c.get("object") or {}).get("name"))
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq

def _describe_obj(case, obj):
    if not obj:
        return "未指定材料"
    if obj.get("kind") == "previous_output":
        return "上一轮交付文本"
    role = ROLE_ZH.get(obj.get("role"), obj.get("role") or "文档")
    ver = obj.get("doc_id") or obj.get("version") or ""
    extra = "，标记 %s" % ver if ver else ""
    sha = (obj.get("sha256") or "")[:10]
    return "%s（%s，指纹 %s%s）" % (obj.get("name"), role, sha or "未知", extra)

def _scope_hint(request_text):
    m = re.search(r"(?:只?给?一段.{0,4}|只(?:给|要)译文|首句|第\s*\d+\s*句|全文)", request_text or "")
    return m.group(0).strip("。．.，,；; ") if m else ""

def _option_from_obj(case, d, oid):
    title = "%s（%s）" % (d["name"], ROLE_ZH.get(d["role"], d["role"]))
    desc = "%s，指纹 %s" % (d.get("doc_id") or d.get("version") or "无标记", (d.get("sha256") or "")[:10])
    return {"id": oid, "title": title, "description": desc, "object": _doc_obj(case, d, ["clarify_option"])[0]}

def _options_from_candidates(cands):
    opts = []
    for i, c in enumerate(cands[:4]):
        oid = (c.get("label") or chr(65 + i))
        act = c["action"]
        title, desc = ACTION_DESC.get(act, (act, act))
        if c.get("label") and str(c.get("label")).upper() != str(oid).upper():
            title = "%s（%s）" % (title, c["label"])
        if c.get("request_id"):
            desc = desc + "；对应第 %s 轮" % c.get("request_id")
        opts.append({"id": str(oid).upper(), "action": act, "title": title, "description": desc,
                     "object": c.get("object")})
    used, out = set(), []
    for i, o in enumerate(opts):
        if o["id"] in used:
            o["id"] = chr(65 + i)
        used.add(o["id"])
        out.append(o)
    return out

def _clarify_question(case, reason, obj_desc, scope_hint, options, lang):
    if lang == "en":
        parts = "; ".join("%s) %s - %s" % (o["id"], o["title"], o["description"]) for o in options)
        if reason == "object_ambiguous":
            return "Please confirm which version to use: %s?" % parts
        if reason == "scope_ambiguous":
            return "Please confirm which part to edit for %s: %s?" % (obj_desc, parts)
        return "Please confirm which output you want for %s: %s?" % (obj_desc, parts)
    if reason == "object_ambiguous" and options:
        parts = "；".join("%s）%s" % (o["id"], _describe_obj(case, o.get("object")) if o.get("object") else o["title"]) for o in options)
        return "请确认使用哪个版本：%s？确认后我再按你的要求处理。" % parts
    opt_txt = "；".join("%s）%s（%s）" % (o["id"], o["title"], o["description"]) for o in options)
    if reason == "action_ambiguous":
        scope = ("；只提到“%s”，没有说明这次要哪种处理" % scope_hint) if scope_hint else "；没有说明这次要哪种处理"
        return "对象已明确：%s%s。请确认你希望输出哪一种：%s？确认后我只给出对应文本。" % (obj_desc, scope, opt_txt)
    if reason == "scope_ambiguous":
        return "对象已明确：%s。请确认要处理哪一部分：%s？确认后我只处理所选部分，其余保持原样。" % (obj_desc, opt_txt)
    if reason == "no_action":
        return "本轮请求没有明确处理动作（对象：%s）。请确认你希望如何处理：%s？" % (obj_desc, opt_txt)
    return "需要补充信息：请确认材料与处理方式（%s）？" % opt_txt

def _unc(cid, level, msg):
    return {"id": cid, "level": level, "message": msg}

def _dedupe_uncs(lst):
    seen, out = set(), []
    for u in lst:
        k = (u["id"], u["message"])
        if k not in seen:
            seen.add(k)
            out.append(u)
    return sorted(out, key=lambda u: (u["id"], u["message"]))

def _parse_index(raw):
    raw = (raw or "").strip()
    if raw.isdigit():
        return int(raw) - 1
    if raw in CN_NUM:
        return CN_NUM[raw] - 1
    if len(raw) == 2 and raw[0] == "十" and raw[1] in CN_NUM:
        return 10 + CN_NUM[raw[1]] - 1
    if len(raw) == 2 and raw[1] == "十" and raw[0] in CN_NUM:
        return CN_NUM[raw[0]] * 10 - 1
    if len(raw) == 3 and raw[1] == "十" and raw[0] in CN_NUM and raw[2] in CN_NUM:
        return CN_NUM[raw[0]] * 10 + CN_NUM[raw[2]] - 1
    return None

def _doc_text(case, obj):
    if not obj or obj.get("kind") != "document" or not obj.get("name"):
        return ""
    d = find_doc(case, obj["name"])
    return (d or {}).get("text") or ""

def _scope_for(case, action, clause_text, request_text, n_components, obj):
    if action == "judge_only":
        sc = {"type": "judgment_only", "index": None,
              "granularity": "per_sentence" if (JUDGE_ALL_RE.search(clause_text or "")
                                                or (n_components == 1 and JUDGE_ALL_RE.search(request_text or ""))) else "single"}
        return sc, None
    if action == "refuse":
        return {"type": "refusal", "index": None}, None
    if action in ("clean_submission", "draft", "faithful_translate"):
        text = clause_text or ""
        markers = (SENT_NUM_RE, FIRST_SENT_RE, LAST_SENT_RE, PARA_NUM_RE, FIRST_PARA_RE, LAST_PARA_RE, UNSPEC_PARA_RE)
        if n_components == 1 and not any(rx.search(text) for rx in markers):
            text = request_text or ""
        m = SENT_NUM_RE.search(text)
        if m:
            idx = _parse_index(m.group(1))
            if idx is not None:
                return {"type": "sentence_index", "index": idx}, None
        if FIRST_SENT_RE.search(text):
            return {"type": "sentence_index", "index": 0}, None
        if LAST_SENT_RE.search(text):
            sents = split_sentences(_doc_text(case, obj))
            return {"type": "sentence_index", "index": max(0, len(sents) - 1)}, None
        m = PARA_NUM_RE.search(text)
        if m:
            idx = _parse_index(m.group(1))
            if idx is not None:
                return {"type": "paragraph_index", "index": idx}, None
        if FIRST_PARA_RE.search(text):
            return {"type": "paragraph_index", "index": 0}, None
        if LAST_PARA_RE.search(text):
            paras = split_paragraphs(_doc_text(case, obj))
            return {"type": "paragraph_index", "index": max(0, len(paras) - 1)}, None
        if UNSPEC_PARA_RE.search(text):
            paras = split_paragraphs(_doc_text(case, obj))
            if len(paras) > 1:
                return {"type": "whole", "index": None}, "scope_ambiguous"
    return {"type": "whole", "index": None}, None

def _format_for(action, clause_text, request_text, n_components, has_labels):
    if action in ("judge_only", "explain", "verbatim_quote", "refuse"):
        return {"judge_only": "judgment", "explain": "explanation", "verbatim_quote": "verbatim", "refuse": "refusal"}[action]
    if n_components >= 2 and (DUAL_RE.search(request_text or "") or has_labels):
        return "dual_texts"
    if ONE_PARA_RE.search(clause_text or "") or (n_components == 1 and ONE_PARA_RE.search(request_text or "")):
        return "one_paragraph_only"
    return "prose"

def _judge_target(case, clause, request_text, prior_plans):
    hits = [h for h in _mention_hits(case, clause) if h[1] == "name"]
    if not hits:
        hits = [h for h in _mention_hits(case, request_text) if h[1] == "name"]
    if hits:
        d = hits[-1][2]
        obj, res = _doc_obj(case, d, ["explicit_mention:%s" % d["name"]])
        return obj, {"source": res["source"], "basis": res["basis"]}
    obj = {"kind": "previous_output", "name": None, "role": "previous_output", "family": "previous_output",
           "doc_id": "", "version": "", "sha256": "", "bytes": 0}
    srcs = []
    for p in reversed(prior_plans or []):
        for c in reversed(p.get("components", [])):
            o = c.get("object") or {}
            if o.get("kind") == "document" and o.get("name") not in srcs:
                srcs.append(o.get("name"))
        if srcs:
            break
    basis = ["history:previous_turn_output"]
    if srcs:
        basis.append("context_documents:%s" % ",".join(srcs[:3]))
    return obj, {"source": None, "basis": basis}

def plan_turn(case, request_text=None, request_id=None, attachments=None, prior_plans=None, language=None):
    prior_plans = list(prior_plans or [])
    req_id = str(request_id) if request_id is not None else "R01"
    if request_text is None:
        reqs = case.get("requests") or []
        if not reqs:
            raise WBError("WB_REQUEST", "输入中没有请求文本；请用 --request 或 --request-file 传入本轮请求（若 requests.json 含多轮请求，请只传本轮原文）")
        pick = None
        if request_id is not None:
            pick = next((r for r in reqs if r["id"] == str(request_id)), None)
        if pick is None:
            raise WBError("WB_REQUEST", "必须用 --request 或 --request-file 传入本轮请求原文（或提供可唯一匹配的 --request-id）；不会自动读取其他轮次请求")
        request_text = pick["text"]
        req_id = pick["id"]
        if attachments is None:
            attachments = list(pick.get("attachments") or [])
    request_text = normalise_ws(request_text)
    if not request_text:
        raise WBError("WB_REQUEST", "本轮请求文本为空；无法规划动作")
    attachments = [str(a) for a in (attachments or [])]
    if not attachments:
        for r in case.get("requests") or []:
            if normalise_ws(r["text"]) == request_text:
                attachments = list(r.get("attachments") or [])
                if request_id is None:
                    req_id = r["id"]
                break
    lang = language or ("zh" if re.search(r"[\u4e00-\u9fff]", request_text) else "en")
    clauses, merged, placeholder = _classify_request(case, request_text)
    uncertainties = []
    components = []
    switch = None
    ambiguous_object = None
    scope_ambiguous = None
    for i, m in enumerate(merged):
        cid = "C%02d" % (i + 1)
        action = m["action"]
        clause_text = " ".join(m["spans"])
        cue_pos = m["cues"][0]["pos"]
        constraints = list(ACTION_CONSTRAINTS[action])
        if action == "refuse":
            reason_kind = _refuse_reason(clause_text, m["cues"][0]["cue"])
            obj = {"kind": "request_boundary", "name": None, "role": "request", "family": "request",
                   "doc_id": "", "version": "", "sha256": "", "bytes": 0}
            resolution = {"source": None, "basis": ["refuse_cue:%s" % m["cues"][0]["cue"], "reason_kind:%s" % reason_kind]}
            scope = {"type": "refusal", "index": None}
            fmt = _format_for(action, clause_text, request_text, len(merged), False)
            comp = {"id": cid, "label": m.get("label"), "action": action, "object": obj, "resolution": resolution,
                    "scope": scope, "output_format": fmt, "constraints": constraints,
                    "verify_plan": list(VERIFY_PLAN[action]), "reason_kind": reason_kind,
                    "evidence_cues": m["cues"], "confidence": 0.95, "request_span": clause_text}
            components.append(comp)
            continue
        if action == "judge_only":
            obj, resolution = _judge_target(case, clause_text, request_text, prior_plans)
            if not prior_plans and obj.get("kind") == "previous_output":
                uncertainties.append(_unc("U_JUDGE_TARGET", "info", "判断对象取对话上下文中的上一轮交付或原文"))
            scope, sc_amb = _scope_for(case, action, clause_text, request_text, len(merged), obj)
            fmt = _format_for(action, clause_text, request_text, len(merged), any(x.get("label") for x in merged))
            comp = {"id": cid, "label": m.get("label"), "action": action, "object": obj, "resolution": resolution,
                    "scope": scope, "output_format": fmt, "constraints": constraints,
                    "verify_plan": list(VERIFY_PLAN[action]), "evidence_cues": m["cues"],
                    "confidence": 0.95, "request_span": clause_text}
            components.append(comp)
            continue
        res = resolve_object(case, action, clause_text, request_text, attachments, prior_plans, cue_pos)
        obj = res["object"]
        resolution = res["resolution"]
        if obj is None:
            if ambiguous_object is None:
                ambiguous_object = res
        elif res.get("assumed"):
            if "history:" in " ".join(resolution.get("basis", [])):
                uncertainties.append(_unc("U_CARRY_OVER", "info", "按上一轮对象继续处理，请求中未重复点名"))
            else:
                uncertainties.append(_unc("U_ASSUMED_SOURCE", "info", "请求未点名材料，按唯一匹配文档处理"))
        if action == "clean_submission" and not (case.get("evidence") or {}).get("present"):
            constraints.append("conservative_no_hedge_removal")
            uncertainties.append(_unc("U_NO_EVIDENCE", "review", "未发现研究记录文件，清理范围只能保守处理"))
        has_labels = any(x.get("label") for x in merged)
        scope, sc_amb = _scope_for(case, action, clause_text, request_text, len(merged), obj)
        fmt = _format_for(action, clause_text, request_text, len(merged), has_labels)
        if scope["type"] in ("sentence_index", "paragraph_index"):
            constraints.append("lock_other_sentences")
        if fmt == "one_paragraph_only":
            constraints.append("output_text_only_no_commentary")
        if fmt == "dual_texts":
            constraints.append("independent_from_same_source")
        basis_txt = " ".join(resolution.get("basis", []))
        conf = 0.95 if ("explicit_mention" in basis_txt or "attachment" in basis_txt or "role_hint" in basis_txt) else (0.8 if res.get("assumed") else 0.86)
        comp = {"id": cid, "label": m.get("label"), "action": action,
                "object": obj, "resolution": resolution,
                "scope": scope, "output_format": fmt, "constraints": constraints,
                "verify_plan": list(VERIFY_PLAN[action]),
                "evidence_cues": m["cues"], "confidence": conf, "request_span": clause_text}
        if res.get("terms"):
            comp["terms"] = res["terms"]
        components.append(comp)
        if sc_amb == "scope_ambiguous" and obj is not None and scope_ambiguous is None:
            scope_ambiguous = (comp, obj)
    for comp in components:
        if comp["action"] in ("judge_only", "refuse") or not comp.get("object") or comp["object"].get("kind") != "document":
            continue
        prev = _last_prior_document(prior_plans, action=comp["action"]) or _last_prior_document(prior_plans)
        if not prev or prev.get("name") == comp["object"].get("name"):
            continue
        same_family = prev.get("family") == comp["object"].get("family")
        explicit_switch = bool(SWITCH_CUE.search(request_text or ""))
        if same_family or explicit_switch:
            sw = {"from": prev.get("name"), "to": comp["object"].get("name"), "action": comp["action"],
                  "note": "版本已切换：仅使用 %s，不得复用旧版本输出" % comp["object"].get("name")}
            if "no_reuse_previous_output" not in comp["constraints"]:
                comp["constraints"].append("no_reuse_previous_output")
            switch = switch or sw
            comp["resolution"].setdefault("basis", []).append("version_switch:%s->%s" % (prev.get("name"), comp["object"].get("name")))
            if "same_family" in sw or same_family:
                comp["resolution"]["basis"].append("version_family:%s" % comp["object"].get("family"))
            uncertainties.append(_unc("U_VERSION_SWITCH", "info", sw["note"]))
    decision = "execute"
    clarification = None
    scope_hint = _scope_hint(request_text)
    if components and ambiguous_object is None and scope_ambiguous is None:
        pass
    elif components and ambiguous_object is not None:
        decision = "clarify"
        components = []
        cands = ambiguous_object.get("candidates") or []
        if not cands:
            cands = primary_documents(case)
        opts = [_option_from_obj(case, d, chr(65 + i)) for i, d in enumerate(cands[:4])]
        clarification = {"needed": True, "reason": "object_ambiguous", "known_object": None, "options": opts,
                         "question": _clarify_question(case, "object_ambiguous", "", scope_hint, opts, lang)}
    elif components and scope_ambiguous is not None:
        comp, obj = scope_ambiguous
        decision = "clarify"
        components = []
        d = find_doc(case, obj.get("name")) or {}
        paras = split_paragraphs(d.get("text") or "")
        opts = []
        for k, para in enumerate(paras[:4]):
            opts.append({"id": chr(65 + k), "action": comp["action"], "title": "第 %d 段" % (k + 1),
                         "description": para[:24] + ("…" if len(para) > 24 else ""), "object": obj})
        clarification = {"needed": True, "reason": "scope_ambiguous", "known_object": obj, "options": opts,
                         "question": _clarify_question(case, "scope_ambiguous", _describe_obj(case, obj), scope_hint, opts, lang)}
    else:
        res = resolve_object(case, "unknown", request_text, request_text, attachments, prior_plans, None)
        ctx = _clarify_candidates(case, prior_plans, request_text)
        known = res["object"]
        if len(ctx) >= 2:
            opts = _options_from_candidates(ctx)
            clarification = {"needed": True, "reason": "action_ambiguous", "known_object": known, "options": opts,
                             "question": _clarify_question(case, "action_ambiguous", _describe_obj(case, known), scope_hint, opts, lang)}
            decision = "clarify"
        elif known is None:
            decision = "clarify"
            cands = res.get("candidates") or primary_documents(case)
            opts = [_option_from_obj(case, d, chr(65 + i)) for i, d in enumerate(cands[:4])]
            clarification = {"needed": True, "reason": "object_ambiguous", "known_object": None, "options": opts,
                             "question": _clarify_question(case, "object_ambiguous", "", scope_hint, opts, lang)}
        elif len(ctx) == 1 and placeholder:
            c = ctx[0]
            act = c["action"]
            scope, _sc = _scope_for(case, act, "", request_text, 1, known)
            fmt = _format_for(act, "", request_text, 1, False)
            cons = list(ACTION_CONSTRAINTS[act]) + ["history_continuation"]
            if scope["type"] in ("sentence_index", "paragraph_index"):
                cons.append("lock_other_sentences")
            if fmt == "one_paragraph_only":
                cons.append("output_text_only_no_commentary")
            components.append({"id": "C01", "label": None, "action": act, "object": known,
                               "resolution": res["resolution"], "scope": scope, "output_format": fmt,
                               "constraints": cons, "verify_plan": list(VERIFY_PLAN[act]),
                               "evidence_cues": [{"cue": "history", "pos": 0}], "confidence": 0.7,
                               "request_span": request_text})
            uncertainties.append(_unc("U_CONTINUATION", "review", "请求为继续指令，按历史唯一候选动作处理"))
            for c2 in components:
                if c2["action"] == "clean_submission" and not (case.get("evidence") or {}).get("present"):
                    if "conservative_no_hedge_removal" not in c2["constraints"]:
                        c2["constraints"].append("conservative_no_hedge_removal")
        else:
            decision = "clarify"
            if ctx:
                acts = [ctx[0]["action"]] + [a for a in ("faithful_translate", "clean_submission", "judge_only") if a != ctx[0]["action"]]
                reason = "action_ambiguous"
            else:
                acts = ["faithful_translate", "clean_submission", "judge_only"]
                reason = "no_action"
            opts = []
            for i, a in enumerate(acts[:4]):
                t, d = ACTION_DESC[a]
                opts.append({"id": chr(65 + i), "action": a, "title": t, "description": d, "object": known})
            clarification = {"needed": True, "reason": reason, "known_object": known, "options": opts,
                             "question": _clarify_question(case, reason, _describe_obj(case, known), scope_hint, opts, lang)}
    if clarification is not None:
        known_obj = clarification.pop("known_object", None)
        clarification["known"] = known_obj
        if "must_not" not in clarification:
            if clarification.get("reason") == "object_ambiguous":
                clarification["must_not"] = ["assume_version", "draft_guess"]
            elif clarification.get("reason") == "scope_ambiguous":
                clarification["must_not"] = ["assume_scope", "draft_guess"]
            else:
                clarification["must_not"] = ["draft_without_confirmation", "multiple_questions"]
        for o in clarification.get("options", []):
            o.setdefault("label", o.get("id", "A"))
            o.setdefault("action", None)
    ctx_candidates = []
    if decision == "clarify" and not components:
        ctx_candidates = [{"request_id": c.get("request_id"), "label": c.get("label"), "action": c["action"],
                           "object": (c.get("object") or {}).get("name")}
                          for c in _clarify_candidates(case, prior_plans, request_text)]
    plan = {
        "tool": TOOL, "policy": POLICY, "case_id": case.get("case_id", ""), "request_id": req_id,
        "request_text": request_text, "language": lang, "attachments": attachments,
        "decision": decision,
        "components": components,
        "clarification": clarification if decision == "clarify" else None,
        "version_switches": [switch] if switch else [],
        "context": {"prior_requests": len(prior_plans), "candidates": ctx_candidates},
        "uncertainties": _dedupe_uncs(uncertainties),
    }
    return plan

def plan_sequence(case, request_ids=None, history=None):
    plans = list(history or [])
    have = {p.get("request_id") for p in plans}
    for r in case.get("requests") or []:
        rid = r["id"]
        if request_ids and rid not in request_ids:
            continue
        if rid in have or not (r.get("text") or "").strip():
            continue
        p = plan_turn(case, r["text"], rid, r.get("attachments"), plans)
        plans.append(p)
        have.add(rid)
    return plans

def format_plan(plan):
    lines = ["计划 request_id=%s decision=%s language=%s policy=%s" % (plan["request_id"], plan["decision"], plan["language"], plan.get("policy"))]
    for c in plan.get("components", []):
        obj = c.get("object") or {}
        idx = c["scope"].get("index")
        extra = ""
        if c["scope"].get("granularity"):
            extra = " granularity=%s" % c["scope"].get("granularity")
        if c.get("reason_kind"):
            extra += " reason_kind=%s" % c.get("reason_kind")
        lines.append("- %s [%s] action=%s object=%s marker=%s scope=%s%s%s format=%s" % (
            c["id"], c.get("label") or "-", c["action"], obj.get("name") or "?",
            obj.get("doc_id") or obj.get("version") or "-",
            c["scope"]["type"], ("[%s]" % idx) if idx is not None else "", extra, c["output_format"]))
        lines.append("  basis: " + " ".join(c["resolution"].get("basis", [])))
        lines.append("  constraints: " + ", ".join(c["constraints"]))
        lines.append("  verify: " + ", ".join(c["verify_plan"]))
    if plan["decision"] == "clarify":
        cl = plan["clarification"]
        lines.append("CLARIFY (%s): %s" % (cl["reason"], cl["question"]))
        for o in cl["options"]:
            lines.append("  %s) %s - %s" % (o["id"], o["title"], o["description"]))
    for u in plan.get("uncertainties", []):
        lines.append("uncertainty [%s] %s: %s" % (u["level"], u["id"], u["message"]))
    return lines
