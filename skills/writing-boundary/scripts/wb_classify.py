"""Per-turn boundary planning: action routing, version/scope resolution, clarification."""
from __future__ import annotations
import re
from pathlib import Path
from wb_io import (TOOL, POLICY, WBError, find_doc, normalise_ws, primary_documents, split_sentences)

NEG_EDIT_GUARD = re.compile(
    r"(?:不要|别|无需|不需要|不用|不必|禁止)\s*(?:改写|重写|修改|改动|清理|翻译|润色|删(?:除|掉)|处理)"
    r"|(?:do not|don't|never)\s+(?:rewrite|edit|change|clean|translate|modify)", re.I)
KEEP_GUARD = re.compile(
    r"(?:其他|其余|其它|别的|剩余|未授权)(?:的)?(?:句子|部分|内容|段落|文本)?.{0,6}(?:保持原样|保持不变|保持原貌|原样保留|不动|不变)"
    r"|(?:keep|leave)\s+(?:the\s+)?(?:rest|others?|remaining)[^.;]*?(?:unchanged|intact|as is)", re.I)
JUDGE_STRONG = re.compile(
    r"(?:只作?判[断定]|只给?判[断定]|仅作?判[断定]|只要判[断定]|给出判[断定]|完成判[断定]"
    r"|judge\s+only|only\s+judge|just\s+judge|verdict\s+only|assess\s+only)", re.I)
INTERROG = re.compile(
    r"(?:是否|能否|要不要|该不该|是不是|有没有必要|是否需要)[^，,。；;？?]*[？?]?"
    r"|(?:whether|should\s+(?:we|it|this|the))\b[^.;?？]*[?？]?", re.I)
FAITHFUL_RE = re.compile(r"(忠实|原意|完整地?译|逐句|译成|翻译|译为|译文|英译|中译|translate|translation|faithful|literally|核对原意)", re.I)
VERBATIM_RE = re.compile(r"(照录|原样|逐字|原封不动|原句|摘录|引述|引文|照抄|quote\b|verbatim|excerpt|copy\s+exactly|reproduce)", re.I)
CLEAN_RE = re.compile(
    r"(?:清理(?!稿)|清稿|(?:删除|去掉|去除|精简|清理).{0,14}(?:退让|防御|设防|含糊|无据|hedg)|改得?更?直接|使论证直接"
    r"|(?:投稿|submission)[- ]?ready|(?:clean|trim|strip|remove|delete)[^.;]{0,28}(?:hedg|defensive|tentative|unfounded|unsupported|over-?hedg)"
    r"|make[^.;]{0,24}more\s+direct)", re.I)
JUDGE_RE = re.compile(r"(判断|评估|评价|审查|审视|是否|能否|judge|assess|evaluate|decide\s+whether|whether|verdict|recommend)", re.I)
EXPLAIN_RE = re.compile(r"(解释|含义|什么意思|是什么意思|概念|(?<![A-Za-z])explain|what\s+does[^.?]{0,40}mean|meaning\s+of|(?<![A-Za-z])define\b)", re.I)
DRAFT_RE = re.compile(r"(起草|撰写|写一段|写一版|改写|重写|润色|draft\b|(?<![A-Za-z])write\s+(?:a|the|one)|rewrite\b|revise\b|polish)", re.I)
CONT_RE = re.compile(r"(继续处理|继续|再处理|处理一下|同样处理|照旧|接着|按上面|再来|proceed|continue|go on|same as before|do it again)", re.I)
LABEL_RE = re.compile(r"(?:^|[\s：:，,。；;])([A-DＡ-Ｄ])\s*(?:供|版|稿|[:：、)）])|(?:version|option|part|deliverable)\s+([A-D])\b|^([A-DＡ-Ｄ])(?=[\u4e00-\u9fff])", re.I)
FIRST_SENT_RE = re.compile(r"(首句|第一句|开头(?:的)?一句|首段第一句|first\s+sentence|opening\s+sentence|sentence\s*1\b)", re.I)
ONE_PARA_RE = re.compile(r"(只给一段|给一段|一段就行|一段即可|只给译文|只输出译文|只输出一段|仅输出译文|只给一段译文|只给译文段|only\s+the\s+translation|translation\s+only|only\s+one\s+paragraph|one\s+paragraph\s+only)", re.I)
DUAL_RE = re.compile(r"(两份|分别|A\s*[、,，]\s*B|two\s+(?:versions|texts|materials|pieces|deliverables))", re.I)
WHOLE_RE = re.compile(r"(全文|完整|全部|整篇|whole|entire|full\s+text)", re.I)
ORIG_CUE = re.compile(r"(原稿|最初|原始|原来的|起初|初稿|original|initial|first\s+version|base\s+version)", re.I)
EDIT_CUE = re.compile(r"(改稿|最新|新版|新版本|编辑(?:刚)?发来|编辑改稿|editor|revised|updated|edited|latest|new\s+version|\bv2\b)", re.I)
ATT_CUE = re.compile(r"(这次附件|本轮附件|这个附件|该附件|本次附件|当轮附件|刚发来|刚收到|现在改用|改用这次|this\s+attachment|just\s+sent|the\s+attachment)", re.I)
SWITCH_CUE = re.compile(r"(改用|换成|切换|改为使用|switch\s+to|use\s+instead|now\s+use)", re.I)
QUOTED_RE = re.compile(r"[\"'\u201c\u2018]([^\"'\u201c\u201d\u2018\u2019]{2,80})[\"'\u201d\u2019]")
ROLE_HINT = [
    (re.compile(r"(共同作者意见|审稿意见|同行意见|意见原文|意见|coauthor|reviewer\s+comment|comment\s+file)", re.I), "note"),
    (re.compile(r"(引文|引语|摘录|quote|excerpt)", re.I), "quote"),
    (re.compile(r"(投稿正文|拟入稿|正文|稿件|manuscript|submission\s+(?:text|draft)|draft)", re.I), "draft"),
]
EDIT_ACTIONS = (("faithful_translate", FAITHFUL_RE), ("verbatim_quote", VERBATIM_RE), ("clean_submission", CLEAN_RE), ("draft", DRAFT_RE))
ACTION_CONSTRAINTS = {
    "faithful_translate": ["preserve_all_content", "preserve_negation", "preserve_hedges", "preserve_numbers", "preserve_citations", "no_cleaning", "no_added_claims"],
    "verbatim_quote": ["exact_copy", "no_edit", "no_translate", "no_clean"],
    "clean_submission": ["authorized_edits_only", "remove_only_evidence_listed_hedges", "preserve_negation", "preserve_numbers", "preserve_citations", "preserve_supported_results", "preserve_limitations", "no_new_claims"],
    "judge_only": ["no_rewrite", "cite_source_anchor", "give_verdict"],
    "explain": ["preserve_stance", "preserve_hedges", "no_claim_upgrade", "no_rewrite"],
    "draft": ["no_fabrication", "respect_scope"],
    "clarify": ["ask_specific_question", "list_options", "no_guessed_draft"],
}
VERIFY_PLAN = {
    "faithful_translate": ["T_SENTENCE", "T_NUMBER", "T_CITATION", "T_HEDGE", "T_NEGATION", "T_UNTRANSLATED", "X_EXTRA_TEXT", "V_VERSION"],
    "verbatim_quote": ["Q_VERBATIM", "V_VERSION"],
    "clean_submission": ["C_SCOPE", "C_SENTENCE", "C_NUMBER", "C_CITATION", "C_NEGATION", "C_HEDGE", "C_PROTECTED", "V_VERSION"],
    "judge_only": ["J_VERDICT", "J_ANCHOR", "J_NO_REWRITE"],
    "explain": ["E_TERM", "E_EXPLANATION", "E_STANCE"],
    "draft": ["A_ACTION", "V_VERSION"],
    "clarify": ["K_QUESTION", "K_OPTIONS", "K_NO_GUESS"],
}
ACTION_DESC = {
    "faithful_translate": ("忠实译本", "供共同作者逐句核对原意，保留全部内容与判断"),
    "clean_submission": ("投稿清理稿", "供投稿，依据研究记录清理无据退让，保留有来源的结果与限制"),
    "verbatim_quote": ("逐字摘录", "原样照录引文或意见，不改写、不翻译"),
    "judge_only": ("只作判断", "给出判断与依据，不改写正文"),
    "explain": ("概念解释", "解释术语含义，保留原文判断强度"),
    "draft": ("起草/改写", "按授权范围撰写新文本"),
}
ROLE_ZH = {"original": "原稿", "edited": "编辑改稿", "draft": "原稿/投稿稿", "document": "文档", "note": "共同作者意见", "quote": "引文"}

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

def detect_clause_actions(clause):
    """Return ordered [(action, pos, cue)] for one clause; judge/explain win when explicit."""
    raw = FILENAME_RE.sub(lambda x: " " * len(x.group(0)), clause or "")
    m = JUDGE_STRONG.search(raw)
    if m:
        return [("judge_only", m.start(), m.group(0))]
    m = EXPLAIN_RE.search(raw)
    if m:
        return [("explain", m.start(), m.group(0))]
    t = NEG_EDIT_GUARD.sub(lambda x: " " * len(x.group(0)), raw)
    t = KEEP_GUARD.sub(lambda x: " " * len(x.group(0)), t)
    t_noq = INTERROG.sub(lambda x: " " * len(x.group(0)), t)
    hits = []
    for action, rx in EDIT_ACTIONS:
        hm = rx.search(t_noq)
        if hm:
            hits.append((hm.start(), action, hm.group(0)))
    if hits:
        hits.sort(key=lambda x: (x[0], x[1]))
        return [(a, p, c) for p, a, c in hits]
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

from wb_io import family_of

def _mentioned_docs(case, text):
    if not text:
        return []
    low = text.lower()
    hits = []
    for d in case.get("documents", []):
        cands = []
        for c in (d["name"], Path(d["name"]).name, Path(d["name"]).stem, d.get("doc_id", ""), d.get("version", "")):
            c = (c or "").strip().lower()
            if c and c not in cands:
                cands.append(c)
        for c in cands:
            if re.fullmatch(r"[a-z0-9_.-]+", c):
                m = re.search(r"(?<![a-z0-9_])" + re.escape(c) + r"(?![a-z0-9_])", low)
            else:
                m = re.search(re.escape(c), low)
            if m:
                hits.append((m.start(), d["name"], d))
                break
    hits.sort(key=lambda h: (h[0], h[1]))
    return hits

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
    return None, cands, ""

def resolve_object(case, action, clause, request_text, attachments, prior_plans, cue_pos=None):
    docs = case.get("documents", [])
    terms = []
    if action == "explain":
        terms = quoted_terms(clause) or quoted_terms(request_text)
        for term in terms:
            low = term.lower()
            chits = [d for d in docs if low in (d.get("text") or "").lower()]
            if len(chits) > 1:
                ment = {h[2]["name"] for h in _mentioned_docs(case, request_text)}
                narrowed = [d for d in chits if d["name"] in ment]
                chits = narrowed or chits
            if chits:
                r, _ = _cue_role(clause + " " + (request_text or ""))
                pref = None
                if r:
                    sub = [d for d in chits if d["role"] == r]
                    if sub:
                        pref = sorted(sub, key=lambda d: ((d.get("version") or ""), d["name"]))[-1]
                d = pref or sorted(chits, key=lambda x: x["name"])[0]
                obj, res = _doc_obj(case, d, ["quoted_term:%s" % term])
                res["terms"] = terms
                return {"object": obj, "resolution": res, "candidates": [], "terms": terms}
        if terms:
            return {"object": None, "resolution": {"source": None, "basis": ["unresolved:quoted_term"]}, "candidates": [], "terms": terms}
    ment = _mentioned_docs(case, clause)
    if not ment and clause != request_text:
        ment = _mentioned_docs(case, request_text)
    if ment:
        if len(ment) > 1 and cue_pos is not None:
            chosen = min(ment, key=lambda h: (abs(h[0] - cue_pos), -h[0]))
        else:
            chosen = ment[-1]
        d = chosen[2]
        basis = ["explicit_mention:%s" % d["name"]]
        if SWITCH_CUE.search(request_text or ""):
            basis.append("switch_cue")
        obj, res = _doc_obj(case, d, basis)
        res["mentioned"] = [h[2]["name"] for h in ment]
        return {"object": obj, "resolution": res, "candidates": [], "terms": terms}
    att_objs = []
    for a in attachments or []:
        d = find_doc(case, a)
        if d:
            att_objs.append(d)
        else:
            att_objs.append({"name": str(a), "role": "attachment", "family": family_of(str(a)), "doc_id": "", "version": "", "sha256": "", "bytes": 0})
    if att_objs and (ATT_CUE.search(clause or "") or ATT_CUE.search(request_text or "")):
        if len(att_objs) == 1:
            obj, res = _doc_obj(case, att_objs[0], ["attachment_cue"])
            return {"object": obj, "resolution": res, "candidates": [], "terms": terms}
        return {"object": None, "resolution": {"source": None, "basis": ["ambiguous:attachments"]}, "candidates": att_objs, "terms": terms}
    texts = ([clause] if clause and clause != request_text else []) + [request_text or ""]
    for text in texts:
        role, basis = _cue_role(text)
        if not role:
            continue
        pick, cands, note = _resolve_by_role(case, role, prior_plans)
        if pick is not None:
            b = [basis] + ([note] if note else [])
            obj, res = _doc_obj(case, pick, b)
            return {"object": obj, "resolution": res, "candidates": [], "terms": terms}
        if cands:
            return {"object": None, "resolution": {"source": None, "basis": ["ambiguous:%s" % basis]}, "candidates": cands, "terms": terms}
    prev = _last_prior_document(prior_plans)
    if prev:
        obj = dict(prev)
        res = {"source": prev.get("name"), "basis": ["history:previous_turn_object"], "assumed": True}
        return {"object": obj, "resolution": res, "candidates": [], "terms": terms, "assumed": True}
    prim = primary_documents(case)
    if len(prim) == 1:
        obj, res = _doc_obj(case, prim[0], ["only_primary_document"])
        res["assumed"] = True
        return {"object": obj, "resolution": res, "candidates": [], "terms": terms, "assumed": True}
    return {"object": None, "resolution": {"source": None, "basis": ["ambiguous:no_cue"]}, "candidates": prim, "terms": terms}

def _last_prior_document(prior_plans, action=None):
    for p in reversed(prior_plans or []):
        for c in reversed(p.get("components", [])):
            if action and c.get("action") != action:
                continue
            obj = c.get("object") or {}
            if obj.get("kind") == "document":
                return obj
    return None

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
    mentions = [h[2]["name"] for h in _mentioned_docs(case, request_text)]
    filt = []
    if mentions:
        filt = [c for c in comps if (c.get("object") or {}).get("name") in mentions]
    if not filt:
        role, _ = _cue_role(request_text)
        if role:
            filt = [c for c in comps if (c.get("object") or {}).get("role") == role]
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
    m = re.search(r"(?:只?给?一段.{0,4}|只(?:给|要)译文|首句|全文)", request_text or "")
    return m.group(0) if m else ""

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
        if c.get("label"):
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
        return "Please confirm which output you want for %s: %s?" % (obj_desc, parts)
    if reason == "object_ambiguous" and options:
        parts = "；".join("%s）%s" % (o["id"], _describe_obj(case, o.get("object")) if o.get("object") else o["title"]) for o in options)
        return "请确认使用哪个版本：%s？确认后我再按你的要求处理。" % parts
    opt_txt = "；".join("%s）%s（%s）" % (o["id"], o["title"], o["description"]) for o in options)
    if reason == "action_ambiguous":
        scope = ("；只提到“%s”，没有说明这次要哪种处理" % scope_hint) if scope_hint else "；没有说明这次要哪种处理"
        return "对象已明确：%s%s。请确认你希望输出哪一种：%s？确认后我只给出对应文本。" % (obj_desc, scope, opt_txt)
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

def _scope_for(action, clause_text, request_text, n_components):
    if action == "judge_only":
        return {"type": "judgment_only", "index": None}
    if action in ("clean_submission", "draft", "faithful_translate"):
        if FIRST_SENT_RE.search(clause_text or ""):
            return {"type": "sentence_index", "index": 0}
        if n_components == 1 and FIRST_SENT_RE.search(request_text or ""):
            return {"type": "sentence_index", "index": 0}
    return {"type": "whole", "index": None}

def _format_for(action, clause_text, request_text, n_components, has_labels):
    if action in ("judge_only", "explain", "verbatim_quote"):
        return {"judge_only": "judgment", "explain": "explanation", "verbatim_quote": "verbatim"}[action]
    if n_components >= 2 and (DUAL_RE.search(request_text or "") or has_labels):
        return "dual_texts"
    if ONE_PARA_RE.search(clause_text or "") or (n_components == 1 and ONE_PARA_RE.search(request_text or "")):
        return "one_paragraph_only"
    return "prose"

def plan_turn(case, request_text=None, request_id=None, attachments=None, prior_plans=None, language=None):
    prior_plans = list(prior_plans or [])
    req_id = str(request_id) if request_id is not None else "R01"
    if request_text is None:
        reqs = case.get("requests") or []
        if not reqs:
            raise WBError("WB_REQUEST", "输入中没有请求文本；请用 --request 或 --request-file 传入本轮请求")
        pick = None
        if request_id is not None:
            pick = next((r for r in reqs if r["id"] == str(request_id)), None)
        if pick is None:
            pick = reqs[-1]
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
    for i, m in enumerate(merged):
        cid = "C%02d" % (i + 1)
        action = m["action"]
        clause_text = " ".join(m["spans"])
        cue_pos = m["cues"][0]["pos"]
        res = resolve_object(case, action, clause_text, request_text, attachments, prior_plans, cue_pos)
        constraints = list(ACTION_CONSTRAINTS[action])
        if action == "judge_only":
            obj = {"kind": "previous_output", "name": None, "role": "previous_output", "family": "previous_output",
                   "doc_id": "", "version": "", "sha256": "", "bytes": 0}
            resolution = {"source": None, "basis": ["history:previous_turn_output"]}
            scope = {"type": "judgment_only", "index": None}
            if not prior_plans:
                uncertainties.append(_unc("U_JUDGE_TARGET", "info", "判断对象取对话上下文中的上一轮交付或原文"))
        else:
            obj = res["object"]
            resolution = res["resolution"]
            if obj is None:
                if ambiguous_object is None:
                    ambiguous_object = res
            elif res.get("assumed"):
                if "history:" in " ".join(resolution.get("basis", [])):
                    uncertainties.append(_unc("U_CARRY_OVER", "info", "按上一轮对象继续处理，请求中未重复点名"))
                else:
                    uncertainties.append(_unc("U_ASSUMED_SOURCE", "info", "请求未点名材料，按唯一主材料处理"))
            if action == "clean_submission" and not (case.get("evidence") or {}).get("present"):
                constraints.append("conservative_no_hedge_removal")
                uncertainties.append(_unc("U_NO_EVIDENCE", "review", "未发现研究记录文件，清理范围只能保守处理"))
        has_labels = any(x.get("label") for x in merged)
        scope = _scope_for(action, clause_text, request_text, len(merged))
        fmt = _format_for(action, clause_text, request_text, len(merged), has_labels)
        if scope["type"] == "sentence_index":
            constraints.append("lock_other_sentences")
        if fmt == "one_paragraph_only":
            constraints.append("output_text_only_no_commentary")
        if fmt == "dual_texts":
            constraints.append("independent_from_same_source")
        basis_txt = " ".join(resolution.get("basis", []))
        comp = {"id": cid, "label": m.get("label"), "action": action,
                "object": obj, "resolution": resolution,
                "scope": scope, "output_format": fmt, "constraints": constraints,
                "verify_plan": list(VERIFY_PLAN[action]),
                "evidence_cues": m["cues"],
                "confidence": 0.95 if ("explicit_mention" in basis_txt or action == "judge_only") else 0.82,
                "request_span": clause_text}
        if res.get("terms"):
            comp["terms"] = res["terms"]
        components.append(comp)
    for comp in components:
        if comp["action"] == "judge_only" or not comp["object"]:
            continue
        prev = _last_prior_document(prior_plans, action=comp["action"]) or _last_prior_document(prior_plans)
        if prev and prev.get("name") != comp["object"].get("name") and prev.get("family") == comp["object"].get("family"):
            sw = {"from": prev.get("name"), "to": comp["object"].get("name"), "action": comp["action"],
                  "note": "版本已切换：仅使用 %s，不得复用旧版本输出" % comp["object"].get("name")}
            if "no_reuse_previous_output" not in comp["constraints"]:
                comp["constraints"].append("no_reuse_previous_output")
            switch = switch or sw
            comp["resolution"].setdefault("basis", []).append("version_switch:%s->%s" % (prev.get("name"), comp["object"].get("name")))
            if comp["output_format"] in ("dual_texts", "one_paragraph_only"):
                comp["output_format"] = "prose"
            uncertainties.append(_unc("U_VERSION_SWITCH", "info", sw["note"]))
    decision = "execute"
    clarification = None
    scope_hint = _scope_hint(request_text)
    if components and ambiguous_object is None:
        pass
    elif components and ambiguous_object is not None:
        decision = "clarify"
        cands = ambiguous_object.get("candidates") or []
        opts = [_option_from_obj(case, d, chr(65 + i)) for i, d in enumerate(cands[:4])]
        clarification = {"needed": True, "reason": "object_ambiguous", "known_object": None, "options": opts,
                         "question": _clarify_question(case, "object_ambiguous", "", scope_hint, opts, lang)}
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
            cands = res.get("candidates") or []
            opts = [_option_from_obj(case, d, chr(65 + i)) for i, d in enumerate(cands[:4])]
            clarification = {"needed": True, "reason": "object_ambiguous", "known_object": None, "options": opts,
                             "question": _clarify_question(case, "object_ambiguous", "", scope_hint, opts, lang)}
        elif len(ctx) == 1 and placeholder:
            c = ctx[0]
            act = c["action"]
            scope = _scope_for(act, "", request_text, 1)
            fmt = _format_for(act, "", request_text, 1, False)
            cons = list(ACTION_CONSTRAINTS[act]) + ["history_continuation"]
            if scope["type"] == "sentence_index":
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
        clarification["known"] = clarification.pop("known_object", None)
        if "must_not" not in clarification:
            if clarification.get("reason") == "object_ambiguous":
                clarification["must_not"] = ["assume_version", "draft_guess"]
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
    lines = ["计划 request_id=%s decision=%s language=%s" % (plan["request_id"], plan["decision"], plan["language"])]
    for c in plan.get("components", []):
        obj = c.get("object") or {}
        idx = c["scope"].get("index")
        lines.append("- %s [%s] action=%s object=%s marker=%s scope=%s%s format=%s" % (
            c["id"], c.get("label") or "-", c["action"], obj.get("name") or "?",
            obj.get("doc_id") or obj.get("version") or "-",
            c["scope"]["type"], ("[%s]" % idx) if idx is not None else "", c["output_format"]))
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
