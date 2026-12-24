"""Deterministic review packet and override template for LLM-in-the-loop contextual review."""

NL = chr(10)

FIVE_QUESTIONS = [
    "Q1 语境功能：候选在原句中承担什么功能（命题/方法/证据边界/条件/限定，还是总结、强调、过渡、价值拔高）？",
    "Q2 保护信号：同跨度或同句是否命中受保护功能（P1–P13：定义、方法步骤、条件、证据边界、引用归属、程序性要求等）？",
    "Q3 触发真实性：脚本触发（若有）是否为字面误触发？锚点语境是否真的复现 AI 形式？",
    "Q4 边界与锁定：候选是否在编辑范围内？是否位于锁定段（锁定内容逐字保留，不得改动）？",
    "Q5 最小修改：若判「应修改」，是否只清理包装/强调外壳，同时原样保留同句事实、条件、限定与命题强度？",
]

OVERRIDE_RULES = [
    "逐候选阅读「原句/前句/后句/所在段落」，不得只看自动基线的 verdict 或关键词命中。",
    "可改写 verdict（只能为「应修改」或「应保留」），并填写 features、context_function、evidence、handling、certainty。",
    "context_function 必须是针对本候选所在句子的自然语言说明（该短语在句中做什么），不要只复述规则名或功能标签。",
    "evidence 必须能回查：写明段落号与可核对的原文片段（引用原句中的字词），不要写无法核查的泛泛理由。",
    "handling 写清「改什么、保留什么」；判「应保留」时写明不得改动的原因。",
    "锁定段与编辑范围外的候选一律「应保留」，不得提出修改。",
    "锚点未定位的候选不要臆测语境：保留自动基线并在 uncertainties 中说明。",
    "输出 UTF-8 JSON，结构与 review_template.json 相同（decisions 覆盖全部候选，id 原样保留）。",
]


def _clip(text, limit=260):
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    return t[: max(1, limit - 1)] + "…"


def json_dumps(obj):
    import json
    try:
        return json.dumps(obj, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return str(obj)


def _fmt_loc(entry):
    loc = entry.get("locator") or {}
    parts = []
    para = loc.get("paragraph")
    if para:
        sn = loc.get("sentence_numbers") or []
        parts.append("第%s段%s" % (para, (" 第%s句" % "/".join(str(x) for x in sn)) if sn else ""))
    else:
        parts.append("段号未知")
    parts.append("method=%s" % (loc.get("method") or "?"))
    if loc.get("occurrences"):
        parts.append("occurrences=%s" % loc.get("occurrences"))
    ratio = loc.get("fuzzy_ratio")
    if ratio not in (None, 1, 1.0):
        parts.append("fuzzy=%.2f" % float(ratio))
    return "，".join(parts)


def _fmt_hits(items, limit=4):
    if not items:
        return "无"
    chunks = []
    for h in items[:limit]:
        tag = h.get("key") or "?"
        rel = h.get("relation") or ""
        strength = h.get("strength") or ""
        in_cand = "in_span" if h.get("in_candidate") else "same_sentence"
        match = _clip(h.get("match") or "", 30)
        meta = ",".join(x for x in (rel, strength, in_cand) if x)
        chunks.append("%s「%s」(%s)" % (tag, match, meta))
    if len(items) > limit:
        chunks.append("…另 %d 项" % (len(items) - limit))
    return "；".join(chunks)


def _scope_line(ws):
    scope = ws.get("scope") or {}
    edit = scope.get("edit_scope") or []
    locked = scope.get("locked") or []
    return "edit_scope=%s；locked=%s" % (
        _clip(json_dumps(edit), 200) if edit else "未声明（按全文可编辑处理，仍需遵守锁定与保护规则）",
        _clip(json_dumps(locked), 200) if locked else "未声明")


def _notes_lines(ws, limit=12):
    out = []
    for n in (ws.get("notes") or [])[:limit]:
        if isinstance(n, dict):
            out.append("- [%s] %s" % (n.get("key") or "note", _clip(n.get("text") or "", 300)))
        else:
            out.append("- %s" % _clip(n, 300))
    if not out:
        out.append("- 无")
    return out


def _contract_lines(ws):
    c = ws.get("contract") or {}
    out = ["- top_fields: %s" % ("、".join(c.get("top_fields") or []) or "未找到输出契约（按默认 result.json 契约输出）")]
    req = c.get("requirements_doc") or {}
    if req:
        out.append("- requirements_doc: file=%s fields=%s judgment_fields=%s mentions_rewrite=%s"
                   % (req.get("file") or "?", "、".join(req.get("fields") or []),
                      "、".join(req.get("judgment_fields") or []), bool(req.get("mentions_rewrite"))))
    return out


def _candidate_block(entry, decision):
    lines = []
    lines.append("### [%s] 自动基线：%s（rule=%s，certainty=%s%s）"
                 % (entry.get("id") or "", decision.get("verdict") or "?", decision.get("rule") or "?",
                    decision.get("certainty") or "?", "，review" if decision.get("review") else ""))
    trig = ("；脚本触发：「%s」" % _clip(entry.get("trigger"), 60)) if entry.get("trigger") else ""
    lines.append("- 候选文字：「%s」%s" % (_clip(entry.get("quote"), 120), trig))
    head = ("；小标题：「%s」" % _clip(entry.get("heading"), 40)) if entry.get("heading") else ""
    lines.append("- 位置：%s%s" % (_fmt_loc(entry), head))
    scope = entry.get("scope") or {}
    lines.append("- 编辑范围核对：%s（%s）" % (scope.get("status") or "unknown", _clip(scope.get("evidence") or "", 120)))
    if entry.get("located"):
        lines.append("- 原句：%s" % (_clip(entry.get("sentence"), 240) or "（空）"))
        lines.append("- 前句：%s" % (_clip(entry.get("prev_sentence"), 160) or "（无）"))
        lines.append("- 后句：%s" % (_clip(entry.get("next_sentence"), 160) or "（无）"))
        lines.append("- 所在段落（第%s段）：%s" % ((entry.get("locator") or {}).get("paragraph") or "?", _clip(entry.get("paragraph"), 420)))
        prev_p = _clip(entry.get("prev_paragraph"), 140)
        next_p = _clip(entry.get("next_paragraph"), 140)
        if prev_p:
            lines.append("- 上一段摘录：%s" % prev_p)
        if next_p:
            lines.append("- 下一段摘录：%s" % next_p)
    else:
        lines.append("- 锚点未定位：稿件中找不到该候选文字，无原句语境；不要臆测，保留自动基线并记入 uncertainties。")
    lines.append("- 观察到的形式：%s" % _fmt_hits(entry.get("observed_features")))
    lines.append("- 保护性信号：%s" % _fmt_hits(entry.get("protective_signals")))
    tc = entry.get("trigger_check") or {}
    if tc:
        lines.append("- 触发核对：reproduced=%s" % tc.get("reproduced"))
    lens = entry.get("lens") or {}
    lines.append("- 透镜提示（仅参考，非结论）：suggested=%s，confidence=%s" % (lens.get("suggested") or "?", lens.get("confidence") or "?"))
    lines.append("- 自动证据：%s" % _clip(decision.get("evidence"), 320))
    lines.append("- 自动功能说明：%s" % _clip(decision.get("context_function"), 260))
    lines.append("- 自动处理：%s" % _clip(decision.get("handling"), 260))
    qs = entry.get("questions") or []
    if qs:
        lines.append("- 本候选复核问题：")
        for q in qs[:4]:
            lines.append("  - %s" % q)
    lines.append("- 模板已预填自动文本；请逐项核对，若与语境不符则在 override.json 中改写；沿用自动基线时须确认 evidence 与原句一致。")
    return lines


def build_review_packet(ws, auto):
    decisions = auto.get("decisions") or []
    by_id = {d.get("id"): d for d in decisions}
    entries = ws.get("candidates") or []
    rev = sum(1 for d in decisions if d.get("verdict") == "应修改")
    keep = sum(1 for d in decisions if d.get("verdict") == "应保留")
    rv = sum(1 for d in decisions if d.get("review"))
    m = ws.get("manuscript") or {}
    lines = ["# Writing-Context 语境复核工作单（review packet）", ""]
    lines.append("- case_id: %s" % (ws.get("case_id") or ""))
    lines.append("- 候选数: %d（自动基线：应修改 %d / 应保留 %d / 待复核 %d）" % (len(entries), rev, keep, rv))
    lines.append("- 稿件: %s（%s），段落 %s，字符 %s，黄色高亮 %s"
                 % (m.get("source") or "?", m.get("format") or "?", m.get("paragraph_count", "?"),
                    m.get("char_count", "?"), m.get("highlight_count", 0)))
    lines.append("- 警告: %s" % (_clip("；".join(ws.get("warnings") or []), 300) or "无"))
    lines.append("")
    lines.append("## 编辑边界与说明")
    lines.append("- 边界: %s" % _scope_line(ws))
    lines.append("- 备注/说明:")
    lines.extend(_notes_lines(ws))
    lines.append("- 输出契约:")
    lines.extend(_contract_lines(ws))
    lines.append("")
    lines.append("## 复核规则（如何覆盖自动基线）")
    for i, rule in enumerate(OVERRIDE_RULES, 1):
        lines.append("%d. %s" % (i, rule))
    lines.append("")
    lines.append("## 五个复核问题（每个候选都要过一遍）")
    for q in FIVE_QUESTIONS:
        lines.append("- %s" % q)
    lines.append("")
    lines.append("## 候选逐条复核")
    lines.append("")
    template_decisions = []
    for e in entries:
        d = by_id.get(e.get("id")) or {}
        lines.extend(_candidate_block(e, d))
        lines.append("")
        template_decisions.append({
            "id": e.get("id") or "",
            "verdict": d.get("verdict") or "",
            "features": d.get("features") or "",
            "context_function": d.get("context_function") or "",
            "evidence": d.get("evidence") or "",
            "handling": d.get("handling") or "",
            "certainty": d.get("certainty") or "",
            "auto_rule": d.get("rule") or "",
            "auto_review": bool(d.get("review")),
            "quote": e.get("quote") or "",
            "paragraph": (e.get("locator") or {}).get("paragraph") or 0,
        })
    lines.append("## 输出要求")
    lines.append("- 将 decisions 数组按语境改写后保存为 override.json（结构见 review_template.json），再运行 solve --decisions override.json。")
    lines.append("- verdict 仅能取「应修改」或「应保留」；不确定时保留自动基线，并在 uncertainties 写明候选 id 与原因。")
    lines.append("- 若只改判定而未改其他字段，构建器会沿用自动文本并追加不确定提示，仍须核对语境依据。")
    lines.append("")
    template = {
        "case_id": ws.get("case_id") or "",
        "status": auto.get("status") or "成功",
        "status_detail": "",
        "decisions": template_decisions,
        "uncertainties": list(auto.get("uncertainties") or []),
    }
    return NL.join(lines) + NL, template


def write_review_packet(ws, auto, out_path, tpl_path):
    import json
    from pathlib import Path
    packet, template = build_review_packet(ws, auto)
    out_path = Path(out_path)
    tpl_path = Path(tpl_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tpl_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(packet, encoding="utf8", newline=NL)
    tpl_path.write_text(json.dumps(template, ensure_ascii=False, indent=2) + NL, encoding="utf8", newline=NL)
    return {"packet": out_path.name, "template": tpl_path.name, "packet_chars": len(packet),
            "candidates": len(template["decisions"]),
            "lines": ["review packet: %s (%d chars, %d candidates)" % (out_path.name, len(packet), len(template["decisions"])),
                      "review template: %s" % tpl_path.name]}
