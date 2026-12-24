"""Context extraction, lock/scope checks and the rule lens for writing-context.

The lens is a transparent heuristic that the editor (LLM) confirms against context;
it is never treated as the final verdict by itself.
"""
from __future__ import annotations
import difflib
import re
import unicodedata

from wc_features import (detect, overlaps, match_trigger, FEATURE_BY_KEY, STRONG_KEYS, WEAK_KEYS,
                         AI_KEYS, PACKAGING_KEYS)

_QUOTE_MAP = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "「": '"', "」": '"',
                            "『": '"', "』": '"', "《": "", "》": "", "—": "-", "–": "-",
                            "…": ".", "．": ".", "\u3000": " ", "\u00a0": " "})
_SKIP = set("*`")
_SENT_END = "。！？!?；;"
_CLOSERS = "”’\"')）】」』"
_HEADING_RX = re.compile(
    r"^(?:[一二三四五六七八九十]+[、.．]|第[一二三四五六七八九十\d]+[章节部分]|[（(]?[一二三四五六七八九十]+[）)]"
    r"|\d+(?:\.\d+)*[、.．\s]|#{1,3}\s+"
    r"|(?:abstract|introduction|methods?|results?|discussion|conclusions?|references|limitations?|appendix"
    r"|摘要|引言|方法|结果|讨论|结论|参考文献|局限|附录)\b)", re.IGNORECASE)
_SCOPE_PROSE = re.compile(
    r"(?:允许|仅限|范围|可编辑|可以修改|不得修改|编辑|逐字|保留原样|scope|allowed|editable|author)", re.IGNORECASE)
_ABBREV = re.compile(r"(?:et al|fig|vs|i\.e|e\.g|no|dr|mr|mrs|approx|ca)\.$")


def normalize_with_map(text):
    chars, idx = [], []
    for i, ch in enumerate(text or ""):
        piece = unicodedata.normalize("NFKC", ch).translate(_QUOTE_MAP)
        for c in piece:
            if c.isspace() or c in _SKIP:
                continue
            chars.append(c)
            idx.append(i)
    return "".join(chars), idx


def norm(text):
    return normalize_with_map(text)[0]


def _find_all(hay, needle, limit=60):
    out, start = [], 0
    while len(out) < limit:
        i = hay.find(needle, start)
        if i < 0:
            break
        out.append(i)
        start = i + 1
    return out


def _nearest(positions, target):
    if target is None:
        return positions[0]
    return min(positions, key=lambda p: (abs(p - target), p))


def _prefer_position(positions, hint_start=None, para_range=None):
    if not positions:
        return None
    if isinstance(hint_start, int):
        return _nearest(positions, hint_start)
    if para_range is not None:
        inside = [p for p in positions if para_range[0] <= p < para_range[1]]
        if inside:
            return inside[0]
    return positions[0]


def locate_in_text(manuscript, quote, hint_start=None, para_range=None):
    quote = (quote or "").strip()
    if not quote or not manuscript:
        return {"found": False, "method": "empty", "start": None, "end": None, "occurrences": 0}
    positions = _find_all(manuscript, quote)
    if positions:
        start = _prefer_position(positions, hint_start, para_range)
        return {"found": True, "method": "exact", "start": start, "end": start + len(quote),
                "occurrences": len(positions), "matched_text": manuscript[start:start + len(quote)]}
    nq = norm(quote)
    nm, idx = normalize_with_map(manuscript)
    if nq:
        npos = _find_all(nm, nq)
        if npos:
            starts = [idx[j] for j in npos]
            start = _prefer_position(starts, hint_start, para_range)
            j = npos[starts.index(start)]
            start = idx[j]
            end = idx[j + len(nq) - 1] + 1
            return {"found": True, "method": "normalized", "start": start, "end": end,
                    "occurrences": len(npos), "matched_text": manuscript[start:end]}
        try:
            sm = difflib.SequenceMatcher(None, nm, nq, autojunk=False)
            block = sm.find_longest_match(0, len(nm), 0, len(nq))
        except Exception:
            block = None
        if block is not None and block.size >= max(4, int(0.6 * len(nq))):
            j = block.a
            start = idx[j]
            k = min(len(nm), j + len(nq)) - 1
            end = idx[k] + 1
            return {"found": True, "method": "fuzzy", "start": start, "end": end, "occurrences": 0,
                    "matched_text": manuscript[start:end], "fuzzy_ratio": round(block.size / len(nq), 2)}
    return {"found": False, "method": "not_found", "start": None, "end": None, "occurrences": 0}


def paragraph_offsets(paragraphs):
    offs, pos = [], 0
    for p in paragraphs:
        offs.append(pos)
        pos += len(p["text"]) + 1
    return offs


def hint_paragraph(hints):
    """Extract a 1-based paragraph hint (int, numeric string or 'di N duan')."""
    hints = hints or {}
    for k in ("paragraph", "para", "paragraph_index", "paragraph_number", "para_index", "段落", "段号"):
        v = hints.get(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            return int(v)
        if isinstance(v, str):
            m = re.search(r"\d+", v)
            if m:
                return int(m.group(0))
    return None


def locate_candidate(manuscript, paragraphs, cand, highlight=None):
    hints = cand.get("hints") or {}
    hint_start = None
    for k in ("start", "offset", "char_start", "索引"):
        v = hints.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            hint_start = int(v)
            break
    para_range = None
    hpara = hint_paragraph(hints)
    if hpara and paragraphs and 1 <= hpara <= len(paragraphs):
        p_offs = paragraph_offsets(paragraphs)
        p0 = p_offs[hpara - 1]
        para_range = (p0, p0 + len(paragraphs[hpara - 1]["text"]))
    quote = (cand.get("quote") or "").strip()
    if not quote and highlight is not None:
        p_idx, s, e = highlight
        ptext = paragraphs[p_idx - 1]["text"]
        quote = ptext[s:e]
    loc = locate_in_text(manuscript, quote, hint_start=hint_start, para_range=para_range)
    offs = paragraph_offsets(paragraphs)
    if not loc["found"] and hint_start is not None and 0 <= hint_start < len(manuscript):
        length = len(quote) or 1
        loc = {"found": True, "method": "offset_hint", "start": hint_start,
               "end": min(len(manuscript), hint_start + length), "occurrences": 0,
               "matched_text": manuscript[hint_start:min(len(manuscript), hint_start + length)]}
    if not loc["found"] and highlight is not None:
        p_idx, s, e = highlight
        ptext = paragraphs[p_idx - 1]["text"]
        start = offs[p_idx - 1] + s
        loc = {"found": True, "method": "highlight", "start": start, "end": start + (e - s),
               "occurrences": 0, "matched_text": ptext[s:e]}
    if loc["found"]:
        start, end = loc["start"], loc["end"]
        p_idx = 1
        for i, off in enumerate(offs):
            if off <= start:
                p_idx = i + 1
            else:
                break
        ptext = paragraphs[p_idx - 1]["text"]
        local_start = max(0, min(len(ptext), start - offs[p_idx - 1]))
        local_end = max(local_start, min(len(ptext), end - offs[p_idx - 1]))
        loc["paragraph_index"] = p_idx
        loc["start_in_paragraph"] = local_start
        loc["end_in_paragraph"] = local_end
        loc["quote"] = quote or loc.get("matched_text", "")
    else:
        loc["paragraph_index"] = None
        loc["start_in_paragraph"] = 0
        loc["end_in_paragraph"] = 0
        loc["quote"] = quote
    return loc


def split_sentences(text):
    spans, n, start, i = [], len(text or ""), 0, 0
    while i < n:
        ch = text[i]
        if ch in _SENT_END:
            j = i + 1
            while j < n and text[j] in _CLOSERS:
                j += 1
            spans.append((start, j))
            start, i = j, j
            continue
        if ch == ".":
            prev = text[i - 1] if i > 0 else ""
            nxt = text[i + 1] if i + 1 < n else ""
            if not (prev.isdigit() and nxt.isdigit()) and (nxt == "" or nxt.isspace() or nxt in _CLOSERS):
                tail = text[max(start, i - 6):i + 1].lower()
                if not _ABBREV.search(tail):
                    j = i + 1
                    while j < n and text[j] in _CLOSERS:
                        j += 1
                    spans.append((start, j))
                    start, i = j, j
                    continue
        i += 1
    if start < n and text[start:].strip():
        spans.append((start, n))
    if not spans:
        spans = [(0, n)]
    return spans


def sentence_for_span(spans, cs, ce):
    idxs = [k for k, (a, b) in enumerate(spans) if a < max(ce, cs + 1) and cs < b]
    if not idxs:
        return [0], spans[0]
    return idxs, (spans[idxs[0]][0], spans[idxs[-1]][1])


def _ngram_hit(et, hay, n_min=4, n_max=10):
    if not et or not hay:
        return None
    for size in range(min(n_max, len(et)), n_min - 1, -1):
        for i in range(0, len(et) - size + 1):
            piece = et[i:i + size]
            if piece in hay:
                return piece
    return None


def _is_range_entry(entry):
    if entry.get("paragraphs") or "start" in entry:
        return True
    t = (entry.get("text") or "").strip()
    return bool(t) and len(t) <= 40 and not _SCOPE_PROSE.search(t)


def _entry_hits(entry, ptext, p_idx, sent_text, quote, heading, use_ngram=False):
    if entry.get("paragraphs"):
        for p in entry.get("paragraphs") or []:
            try:
                if int(p) == int(p_idx):
                    return "paragraph %s" % p_idx
            except (TypeError, ValueError):
                continue
    elif "start" in entry:
        try:
            r_start = int(entry.get("start"))
            r_end = int(entry.get("end", r_start))
            if r_start <= int(p_idx) <= r_end:
                return "paragraph range %s-%s" % (r_start, r_end)
        except (TypeError, ValueError):
            pass
    et = norm(entry.get("text") or "")
    q = norm(quote or "")
    ptn = norm(ptext or "")
    sn = norm(sent_text or "")
    hd = norm(heading or "")
    if not et:
        return None
    if q and q in et:
        return "entry text contains the candidate"
    if et in sn:
        return "entry text inside the candidate sentence"
    if et in ptn:
        return "entry text inside paragraph %s" % p_idx
    if hd and (et in hd or hd in et):
        return "entry text matches section heading"
    if use_ngram:
        piece = _ngram_hit(et, ptn) or _ngram_hit(et, hd)
        if piece:
            return "shared phrase '%s' in paragraph/heading" % piece
    return None


def check_scope(scope, loc, paragraphs, sent_text, quote, heading):
    p_idx = loc.get("paragraph_index")
    ptext = paragraphs[p_idx - 1]["text"] if p_idx and 0 < p_idx <= len(paragraphs) else ""
    locked_ev, scope_ev = None, None
    for entry in scope.get("locked") or []:
        hit = _entry_hits(entry, ptext, p_idx, sent_text, quote, heading,
                          use_ngram=not _is_range_entry(entry))
        if hit:
            locked_ev = hit
            break
    if locked_ev:
        return {"status": "locked", "evidence": locked_ev}
    scope_entries = [e for e in (scope.get("edit_scope") or []) if _is_range_entry(e)]
    if not scope_entries:
        note = "no enforceable edit-scope range detected; treated as in scope"
        return {"status": "in_scope", "evidence": note}
    for entry in scope_entries:
        hit = _entry_hits(entry, ptext, p_idx, sent_text, quote, heading)
        if hit:
            scope_ev = hit
            break
    if scope_ev:
        return {"status": "in_scope", "evidence": scope_ev}
    return {"status": "out_of_scope", "evidence": "no edit-scope entry covers paragraph %s" % p_idx}


def detect_heading(paragraphs, p_idx, ptext):
    if p_idx and _HEADING_RX.match((ptext or "").strip()) and len((ptext or "").strip()) <= 40:
        return ptext.strip()
    for i in range((p_idx or 1) - 2, -1, -1):
        t = paragraphs[i]["text"].strip()
        st = (paragraphs[i].get("style") or "").lower()
        if (st.startswith("heading") or _HEADING_RX.match(t)) and len(t) <= 60:
            return t
    return ""


def _trim(text, limit=220):
    text = (text or "").strip()
    return text if len(text) <= limit else text[:limit] + "…"


def _term_hits(text, terms, key, label, kind, strength=""):
    out = []
    for term in terms or []:
        term = str(term).strip()
        if not term:
            continue
        start = 0
        while True:
            i = text.find(term, start)
            if i < 0:
                break
            out.append({"key": key, "label": label, "kind": kind, "strength": strength,
                        "start": i, "end": i + len(term), "match": term})
            start = i + 1
    return out


def _extra_hits(text, config):
    cfg = config or {}
    return (_term_hits(text, cfg.get("extra_protected"), "PX_user_protected", "配置保护短语", "protected", "strong")
            + _term_hits(text, cfg.get("extra_flags"), "FX_user_flag", "配置候选短语", "ai_form"))


def _dedupe_features(hits):
    seen, out = set(), []
    for h in hits:
        sig = (h["key"], h["match"])
        if sig in seen:
            continue
        seen.add(sig)
        out.append(h)
    return out


def _entries_for(hits, cs, ce, located, with_relation=True):
    out = []
    for h in _dedupe_features(hits):
        item = {"key": h["key"], "label": h["label"], "match": h["match"],
                "span": [h["start"], h["end"]]}
        if h["kind"] == "ai_form":
            item["in_candidate"] = bool(located and overlaps(h, cs, ce))
        else:
            item["strength"] = h.get("strength", "")
            if with_relation:
                item["relation"] = "overlaps_span" if located and overlaps(h, cs, ce) else "same_sentence"
        out.append(item)
    return out


def compute_lens(located, scope, ai_span, ai_sent, strong_overlap, strong_sent, weak_sent, trigger):
    keys_span = {h["key"] for h in ai_span}
    keys_sent = {h["key"] for h in ai_sent}
    strong_ov_keys = sorted({h["key"] for h in strong_overlap})
    strong_sent_keys = sorted({h["key"] for h in strong_sent})
    if not located:
        return {"suggested": "keep", "confidence": "low", "basis": ["anchor_not_located"],
                "note": "锚点未能在原稿定位，不能凭脚本标记修改；回看 Word 高亮或原文后再定。"}
    if scope["status"] == "locked":
        return {"suggested": "keep", "confidence": "high", "basis": ["locked:" + scope["evidence"]],
                "note": "候选位于锁定范围，按锁定要求逐字保留，不修改。"}
    if scope["status"] == "out_of_scope":
        return {"suggested": "keep", "confidence": "medium", "basis": ["out_of_scope"],
                "note": "候选不在作者本轮编辑范围，不越界修改；可在不确定项说明。"}
    if strong_overlap:
        return {"suggested": "keep", "confidence": "high",
                "basis": ["protected_overlaps_span"] + ["protected:" + k for k in strong_ov_keys],
                "note": "候选本身承担受保护功能（定义/方法顺序/条件/否定/证据边界等），默认保留。"}
    packaging = sorted(keys_span & PACKAGING_KEYS)
    claim_like = sorted(keys_span & {"F1_degree", "F7_causal", "F8_claim"})
    if packaging or claim_like:
        if strong_sent:
            return {"suggested": "revise", "confidence": "medium",
                    "basis": ["packaging_outside_protected_statement"]
                            + ["ai:" + k for k in packaging + claim_like]
                            + ["co_sentence_protected:" + k for k in strong_sent_keys],
                    "note": "同句存在受保护陈述，但受保护内容不在候选跨度内；只可清理包装形式，必须原样保留同句事实、条件、否定与证据边界。"}
        conf = "high" if packaging else "medium"
        return {"suggested": "revise", "confidence": conf,
                "basis": ["ai_form_without_protective_function"] + ["ai:" + k for k in packaging + claim_like],
                "note": "候选是未承担定义/顺序/条件/证据功能的空泛形式；建议仅清理该形式并保留事实内容。"}
    if keys_span & {"F2_enum"}:
        return {"suggested": "revise", "confidence": "medium", "basis": ["enumeration_without_method_order"],
                "note": "编号/序数结构未与步骤、条件或优先级绑定；默认视为包装，需确认并列项是否承载方法顺序或因果链。"}
    if (keys_sent & {"F6_hedge"}) or weak_sent:
        return {"suggested": "keep", "confidence": "medium",
                "basis": ["hedge_or_result_statement"]
                        + ["weak:" + k for k in sorted({h["key"] for h in weak_sent})],
                "note": "限制语或结果陈述通常保护证据边界；需确认其不是与语境矛盾的空泛限定。"}
    if not ai_span and not ai_sent:
        basis = ["no_ai_form_reproduced_in_anchor_context"]
        if trigger.get("reproduced") is False:
            basis.append("trigger_not_reproduced")
        return {"suggested": "keep", "confidence": "low", "basis": basis,
                "note": "脚本触发形式未在锚点语境复现（形式触发不等于清单正式命中）；默认不据此修改，需回看原文确认。"}
    return {"suggested": "revise", "confidence": "low",
            "basis": ["ai_form_needs_context_review"] + ["ai:" + k for k in sorted(keys_sent)],
            "note": "检测到 AI 式形式但没有保护或空包装的明确证据；请结合语境功能复核后再定。"}


def _questions_for(ai_span, strong_sent, strong_overlap, scope):
    qs = []
    if scope["status"] == "locked":
        qs.append("该段是否属于锁定/逐字保留范围？若锁定则不得提出修改。")
    labels = sorted({h["label"] for h in strong_sent})
    if strong_overlap:
        qs.append("候选形式与受保护功能（%s）是否不可分割？若是则保留，不得删弱。" % "、".join(labels))
    elif strong_sent:
        qs.append("同句受保护陈述（%s）是否依赖该候选形式？若否，只能清理候选包装并原样保留受保护陈述。" % "、".join(labels))
    if any(h["key"] in PACKAGING_KEYS for h in ai_span):
        qs.append("去掉该总结/强调/过渡形式后是否损失事实、条件、否定、方法顺序或证据边界？")
    if any(h["key"] == "F2_enum" for h in ai_span):
        qs.append("编号结构是承载方法顺序/并列机制，还是仅用于装饰性罗列？")
    if any(h["key"] in ("F7_causal", "F8_claim") for h in ai_span):
        qs.append("该因果或规范性结论是否超出所引证据（如观察性/综述材料）所能支持的范围？")
    if any(h["key"] in ("F1_degree", "F6_hedge") for h in ai_span):
        qs.append("程度/模糊表述在原句中是统计含义、证据限定，还是空泛拔高？")
    if not qs:
        qs.append("候选所在句承担什么论证功能？请引用原句与相邻句说明。")
    return qs


def apply_config(scope, config):
    """Apply config knobs: author edit scope, locked paragraphs, context notes (reuse)."""
    from wc_io_candidates import _scope_entries
    out = {"edit_scope": list(scope.get("edit_scope") or []), "locked": list(scope.get("locked") or [])}
    notes = []
    if not isinstance(config, dict):
        return out, notes
    for key in ("edit_scope", "edit_range"):
        if config.get(key) not in (None, "", [], {}):
            parsed = _scope_entries(config[key])
            if parsed:
                out["edit_scope"] = parsed
    for key in ("locked", "do_not_edit", "protected_ranges"):
        if config.get(key) not in (None, "", [], {}):
            parsed = _scope_entries(config[key])
            if parsed:
                for e in parsed:
                    if e not in out["locked"]:
                        out["locked"].append(e)
    a = config.get("author_scope")
    if isinstance(a, str) and a.strip() and not out["edit_scope"]:
        if re.search(r"第\s*\d{1,3}\s*段|\d{1,3}\s*[-~—至到]\s*\d{1,3}\s*段", a):
            parsed = _scope_entries(a)
            if parsed and all(("start" in e or "paragraphs" in e) for e in parsed):
                out["edit_scope"] = parsed
    for key in ("genre", "author_scope", "focus_notes", "context_notes", "terminology", "notes"):
        val = config.get(key)
        if isinstance(val, str) and val.strip():
            notes.append({"key": "config:" + key, "text": val.strip()})
        elif isinstance(val, dict):
            for k, v in val.items():
                if str(v).strip():
                    notes.append({"key": "config:%s.%s" % (key, k), "text": str(v).strip()})
    return out, notes


def build_worksheet(case, base_dir=None, config=None, manuscript_override=None):
    from wc_io import find_case_id, load_manuscript
    from wc_io_candidates import (extract_candidates, extract_scope, extract_notes,
                                  find_contract, contract_top_fields, requirements_doc)
    case_id = find_case_id(case, base_dir)
    ms = manuscript_override or load_manuscript(case, base_dir)
    paragraphs = ms["paragraphs"]
    ms_text = ms["text"]
    candidates, cwarn = extract_candidates(case, base_dir, case_id)
    scope = extract_scope(case)
    notes = extract_notes(case)
    contract = find_contract(case, base_dir)
    req_doc = requirements_doc(base_dir)
    if config is None:
        config = case.get("config") if isinstance(case, dict) else None
    config = config or {}
    scope, cfg_notes = apply_config(scope, config)
    notes = notes + cfg_notes
    hl_list = [(p["index"], s, e) for p in paragraphs for s, e in (p.get("highlights") or [])]
    cand_source = "list"
    if not candidates and hl_list:
        # no explicit candidate list: derive candidates from Word yellow highlights in document order
        offs = paragraph_offsets(paragraphs)
        synth = []
        for hp, hs, he in hl_list:
            ptext = paragraphs[hp - 1]["text"]
            hq = ptext[hs:he].strip()
            if not hq:
                continue
            synth.append({"id": "%s-%d" % (case_id, len(synth) + 1), "quote": hq,
                          "trigger": "Word 黄色高亮（文档脚本标出的候选）",
                          "hints": {"start": offs[hp - 1] + hs}})
        if synth:
            cwarn = [w for w in cwarn if "no candidate list" not in w]
            cwarn.append("no explicit candidate list; candidates derived from %d Word highlights" % len(synth))
            candidates = synth
            cand_source = "highlights"
    elif not candidates:
        cand_source = "none"
    used_hl = set()

    def _pick_highlight(cand, i):
        q = norm(cand.get("quote") or "")
        hpara = hint_paragraph(cand.get("hints") or {})

        def _matches(hl):
            p_idx, hs, he = hl
            return bool(q) and norm(paragraphs[p_idx - 1]["text"][hs:he]) == q

        if hpara:
            for k, hl in enumerate(hl_list):
                if k not in used_hl and hl[0] == hpara and (_matches(hl) or not q):
                    used_hl.add(k)
                    return hl
        if i < len(hl_list) and i not in used_hl:
            used_hl.add(i)
            return hl_list[i]
        if not q:
            for k, hl in enumerate(hl_list):
                if k not in used_hl:
                    used_hl.add(k)
                    return hl
            return None
        for k, hl in enumerate(hl_list):
            if k not in used_hl and _matches(hl):
                used_hl.add(k)
                return hl
        return None

    entries = []
    for i, cand in enumerate(candidates):
        highlight = _pick_highlight(cand, i)
        loc = locate_candidate(ms_text, paragraphs, cand, highlight=highlight)
        p_idx = loc.get("paragraph_index")
        ptext = paragraphs[p_idx - 1]["text"] if p_idx else ""
        heading = detect_heading(paragraphs, p_idx, ptext) if p_idx else ""
        spans = split_sentences(ptext) if ptext else []
        if ptext and loc["found"]:
            cs, ce = loc["start_in_paragraph"], loc["end_in_paragraph"]
            sent_idxs, (ss, se) = sentence_for_span(spans, cs, ce)
        else:
            cs = ce = ss = se = 0
            sent_idxs = []
        sent_text = ptext[ss:se] if ptext and sent_idxs else ""
        prev_s = ""
        next_s = ""
        if sent_idxs:
            if sent_idxs[0] > 0:
                a, b = spans[sent_idxs[0] - 1]
                prev_s = ptext[a:b]
            if sent_idxs[-1] + 1 < len(spans):
                a, b = spans[sent_idxs[-1] + 1]
                next_s = ptext[a:b]
        hits = detect(ptext) + _extra_hits(ptext, config)
        ai_hits = [h for h in hits if h["kind"] == "ai_form"]
        strong_hits = [h for h in hits if h["kind"] == "protected" and h["strength"] == "strong"]
        weak_hits = [h for h in hits if h["kind"] == "protected" and h["strength"] == "weak"]
        if ptext and loc["found"]:
            ai_span = [h for h in ai_hits if overlaps(h, cs, ce)]
            ai_sent = [h for h in ai_hits if overlaps(h, ss, se)]
            strong_overlap = [h for h in strong_hits if overlaps(h, cs, ce)]
            strong_sent = [h for h in strong_hits if overlaps(h, ss, se)]
            weak_sent = [h for h in weak_hits if overlaps(h, ss, se)]
        else:
            ai_span = ai_sent = strong_overlap = strong_sent = weak_sent = []
        trigger = match_trigger(cand.get("trigger", ""), ptext, hits)
        quote = loc.get("quote") or cand.get("quote", "")
        if loc["found"]:
            scope_res = check_scope(scope, loc, paragraphs, sent_text, quote, heading)
        else:
            scope_res = {"status": "unknown", "evidence": "anchor not located"}
        lens = compute_lens(loc["found"], scope_res, ai_span, ai_sent, strong_overlap,
                            strong_sent, weak_sent, trigger)
        observed = _entries_for(ai_span + [h for h in ai_sent if h not in ai_span], cs, ce, loc["found"])
        protective = _entries_for(strong_overlap + [h for h in strong_sent if h not in strong_overlap]
                                  + weak_sent, cs, ce, loc["found"])
        prev_para = _trim(paragraphs[p_idx - 2]["text"]) if p_idx and p_idx >= 2 else ""
        next_para = _trim(paragraphs[p_idx]["text"]) if p_idx and p_idx < len(paragraphs) else ""
        far = []
        if p_idx:
            for k in (p_idx - 2, p_idx + 2):
                if 1 <= k <= len(paragraphs):
                    far.append({"paragraph": k, "text": _trim(paragraphs[k - 1]["text"], 140)})
        entries.append({
            "id": cand["id"],
            "quote": quote,
            "trigger": cand.get("trigger", ""),
            "located": bool(loc["found"]),
            "locator": {
                "paragraph": p_idx,
                "start": loc.get("start"),
                "end": loc.get("end"),
                "start_in_paragraph": loc.get("start_in_paragraph"),
                "end_in_paragraph": loc.get("end_in_paragraph"),
                "method": loc.get("method"),
                "occurrences": loc.get("occurrences", 0),
                "sentence_numbers": [k + 1 for k in sent_idxs],
                "fuzzy_ratio": loc.get("fuzzy_ratio"),
                "matched_text": _trim(loc.get("matched_text", ""), 200),
            },
            "heading": heading,
            "sentence": sent_text,
            "prev_sentence": prev_s,
            "next_sentence": next_s,
            "paragraph": ptext,
            "prev_paragraph": prev_para,
            "next_paragraph": next_para,
            "far_context": far,
            "observed_features": observed,
            "protective_signals": protective,
            "trigger_check": trigger,
            "scope": scope_res,
            "lens": lens,
            "questions": _questions_for(ai_span, strong_sent, strong_overlap, scope_res),
        })
    summary = {
        "total": len(entries),
        "located": sum(1 for e in entries if e["located"]),
        "unlocated": sum(1 for e in entries if not e["located"]),
        "lens_keep": sum(1 for e in entries if e["lens"]["suggested"] == "keep"),
        "lens_revise": sum(1 for e in entries if e["lens"]["suggested"] == "revise"),
        "needs_review": sum(1 for e in entries if e["lens"]["confidence"] == "low"),
        "locked": sum(1 for e in entries if e["scope"]["status"] == "locked"),
        "trigger_not_reproduced": sum(1 for e in entries if e["trigger_check"].get("reproduced") is False),
    }
    return {
        "schema": "writing-context-worksheet/1",
        "case_id": case_id,
        "tool": "scripts/wctx.py context (Python stdlib, offline, deterministic)",
        "manuscript": {"source": ms["source"], "format": ms["format"], "paragraph_count": len(paragraphs),
                       "char_count": len(ms_text), "highlight_count": len(hl_list), "warnings": ms["warnings"]},
        "config": config,
        "scope": scope,
        "notes": notes,
        "contract": {"found": contract is not None,
                     "top_fields": contract_top_fields(contract) if contract else [],
                     "requirements_doc": req_doc or {}},
        "candidate_source": cand_source,
        "candidate_count": len(entries),
        "candidates": entries,
        "summary": summary,
        "warnings": cwarn + ms["warnings"],
    }


def format_digest(ws, max_sentence=160):
    lines = []
    m = ws["manuscript"]
    s = ws["summary"]
    lines.append("case_id=%s candidates=%d located=%d lens_keep=%d lens_revise=%d needs_review=%d locked=%d"
                 % (ws["case_id"], s["total"], s["located"], s["lens_keep"], s["lens_revise"],
                    s["needs_review"], s["locked"]))
    lines.append("manuscript=%s (%s) paragraphs=%d chars=%d highlights=%d"
                 % (m["source"] or "?", m["format"], m["paragraph_count"], m["char_count"], m["highlight_count"]))
    if ws["warnings"]:
        lines.append("warnings: " + " | ".join(ws["warnings"][:4]))
    for e in ws["candidates"]:
        loc = e["locator"]
        where = "p%s s%s [%s]" % (loc["paragraph"], ",".join(str(n) for n in loc["sentence_numbers"]),
                                    loc["method"]) if e["located"] else "NOT-LOCATED"
        feats = ", ".join("%s:%s" % (f["key"], f["match"]) for f in e["observed_features"][:4]) or "-"
        prot = ", ".join("%s(%s)" % (p["key"], p.get("relation", "")) for p in e["protective_signals"][:4]) or "-"
        note = (" | trigger: " + e["trigger_check"]["note"]) if e["trigger_check"].get("reproduced") is False else ""
        lines.append("[%s] %s | scope=%s | lens=%s(%s) | feats=%s | protect=%s%s"
                     % (e["id"], where, e["scope"]["status"], e["lens"]["suggested"],
                        e["lens"]["confidence"], feats, prot, note))
        if e["sentence"]:
            lines.append("    sentence: " + _trim(e["sentence"], max_sentence))
    return "\n".join(lines)
