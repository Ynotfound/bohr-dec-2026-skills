"""Compile an evidence-mapped draft into a clean manuscript and result.json."""
from __future__ import annotations
import re
from pathlib import Path
import pd_io
import pd_extract
import pd_check

EV_MARK_RE = re.compile(r"\[\s*(E\d{1,4}(?:[ \t]*[,;，；][ \t]*E\d{1,4})*)\s*\]")
CITE_MARK_RE = re.compile(r"\[(@[^\]\[]+)\]")
GAP_MARK_RE = re.compile(r"\[\[\s*GAP\b\s*:?\s*([^\[\]]*?)\s*\]\]")
GAP_VISIBLE_RE = re.compile(r"\[GAP\b(?:\s*:\s*([^\[\]]*?))?\s*\]")
SECTION_FIELDS = ("data_availability", "funding", "author_contributions",
                  "conflict_of_interest", "ethics", "acknowledgements", "limitations",
                  "keywords", "supplementary")


def cjk_ratio(text):
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    nonspace = sum(1 for ch in text if not ch.isspace())
    return cjk / nonspace if nonspace else 0.0


def _author_parts(authors):
    raw = str(authors or "").strip()
    if not raw:
        return []
    s = raw.rstrip(".;").strip()
    if ";" in s:
        parts = re.split(r"\s*;\s*", s)
    elif re.search(r",\s*and\s+|\s+and\s+", s):
        parts = re.split(r",\s*and\s+|\s+and\s+", s)
    elif "&" in s:
        parts = re.split(r"\s*&\s*", s)
    else:
        parts = [s]
    if len(parts) == 1 and s.count(",") == 1:
        head, tail = s.split(",", 1)
        if re.fullmatch(r"(?:[A-Z]\.?\s*)+", tail.strip()):
            parts = [s]
        else:
            parts = [head.strip(), tail]
    return [p.strip(" ,;.") for p in parts if p and p.strip(" ,;.")]


def author_label(fields, fallback="Anon."):
    fields = fields or {}
    authors = str(fields.get("authors") or "").strip()
    year = str(fields.get("year") or "").strip()[:4] or "n.d."
    if not authors:
        return "%s, %s" % (fallback, year)
    surnames = []
    for part in _author_parts(authors):
        surname = part.split(",")[0].strip() if "," in part else part.split()[0]
        if surname:
            surnames.append(surname)
    if not surnames:
        return "%s, %s" % (fallback, year)
    if len(surnames) == 1:
        return "%s, %s" % (surnames[0], year)
    if len(surnames) == 2:
        return "%s & %s, %s" % (surnames[0], surnames[1], year)
    return "%s et al., %s" % (surnames[0], year)


def _sentence_end(text):
    return text if text.endswith((".", "?", "!", "。", "？", "！")) else text + "."


def format_reference(card, number=None):
    fields = card.get("fields") or {}
    authors = str(fields.get("authors") or "").strip().rstrip(".")
    year = str(fields.get("year") or "n.d.").strip()
    title = str(fields.get("title") or "").strip()
    journal = str(fields.get("journal") or "").strip().rstrip(".")
    volume = str(fields.get("volume") or "").strip()
    issue = str(fields.get("issue") or "").strip()
    pages = str(fields.get("pages") or "").strip()
    loc = ""
    if volume:
        loc = volume + ("(%s)" % issue if issue else "") + (", %s" % pages if pages else "")
    elif pages:
        loc = pages
    bits = []
    if authors:
        bits.append(_sentence_end(authors))
    bits.append("(%s)." % year)
    if title:
        bits.append(_sentence_end(title))
    if journal:
        bits.append(journal + (", " if loc else "."))
    if loc:
        bits.append(loc + ".")
    if fields.get("doi"):
        bits.append("DOI: %s" % fields["doi"])
    elif fields.get("url"):
        bits.append(str(fields["url"]))
    body = pd_io.norm_space(" ".join(b for b in bits if b))
    return ("[%s] %s" % (number, body)) if number else body


def make_citation_renderer(idx, style):
    refs = idx["refs"]
    order, numbers, missing = [], {}, []

    def render(keys):
        for key in keys:
            if key not in refs:
                if key not in missing:
                    missing.append(key)
                continue
            if key not in numbers:
                order.append(key)
                numbers[key] = len(order)
        if style == "author-year":
            labels = [author_label(refs[k].get("fields") or {}) if k in refs else "?%s" % k for k in keys]
            return "(" + "; ".join(labels) + ")"
        parts = [str(numbers[k]) for k in keys if k in numbers]
        for key in keys:
            if key not in refs:
                parts.append("?%s" % key)
        return "[" + ",".join(parts) + "]" if parts else "[?]"

    return render, {"order": order, "numbers": numbers, "missing": missing}


def canonical_ev_id(raw):
    digits = raw[1:]
    if len(digits) <= 2:
        return "E%03d" % int(digits)
    return "E" + digits


def resolve_block(block, state, heading):
    clean_parts, events, pos = [], [], 0
    for li, line in enumerate(block.split("\n")):
        if li > 0:
            clean_parts.append("\n")
            pos += 1
        matches = []
        for rx, kind in ((EV_MARK_RE, "ev"), (CITE_MARK_RE, "cite"),
                         (GAP_MARK_RE, "gap"), (GAP_VISIBLE_RE, "gap")):
            for m in rx.finditer(line):
                matches.append((m.start(), m.end(), kind, m))
        matches.sort(key=lambda x: (x[0], x[1]))
        cursor = 0
        for s, e, kind, m in matches:
            if s < cursor:
                continue
            chunk = line[cursor:s]
            rest = line[e:]
            if kind == "ev" and chunk.endswith(" ") and re.match(r"^[ \t]*(?:[.,;:!?]|$)", rest):
                chunk = chunk[:-1]
            if kind == "gap" and not chunk.strip() and clean_parts and clean_parts[-1].endswith(" "):
                chunk = ""
            clean_parts.append(chunk)
            pos += len(chunk)
            if kind == "ev":
                ids = [canonical_ev_id(x.strip()) for x in re.split(r"[,;，；]", m.group(1)) if x.strip()]
                events.append({"pos": pos, "kind": "ev", "ids": ids})
                state["markers"] += len(ids)
                cursor = e
                if rest.startswith(" ") and clean_parts[-1].endswith(" "):
                    cursor = e + 1
            elif kind == "cite":
                keys = [k.strip().lstrip("@") for k in re.split(r"[,;，；、]", m.group(1)) if k.strip().lstrip("@")]
                rep = state["render_citation"](keys)
                events.append({"pos": pos, "kind": "cite", "keys": keys})
                clean_parts.append(rep)
                pos += len(rep)
                cursor = e
            else:
                text = pd_io.norm_space(m.group(1) or "") or "to be confirmed"
                rep = "[GAP: " + text + "]"
                events.append({"pos": pos, "kind": "gap", "text": text})
                clean_parts.append(rep)
                pos += len(rep)
                cursor = e
        tail = line[cursor:]
        clean_parts.append(tail)
        pos += len(tail)
    return "".join(clean_parts), events


def claims_for_section(heading, clean_text, events):
    spans = pd_extract.split_sentences(clean_text)
    items = []
    for a, b in spans:
        sent = clean_text[a:b].strip()
        if not sent:
            continue
        items.append({"section": heading, "claim": sent, "evidence": [],
                      "citations": [], "gaps": [], "_a": a, "_b": b})
    for ev in events:
        target = None
        p = ev["pos"]
        for it in items:
            if it["_a"] <= p < it["_b"]:
                target = it
                break
        if target is None and items:
            target = min(items, key=lambda it: min(abs(it["_a"] - p), abs(it["_b"] - p)))
        if target is None:
            continue
        if ev["kind"] == "ev":
            for eid in ev["ids"]:
                if eid not in target["evidence"]:
                    target["evidence"].append(eid)
        elif ev["kind"] == "cite":
            for key in ev["keys"]:
                if key not in target["citations"]:
                    target["citations"].append(key)
        elif ev["kind"] == "gap":
            target["gaps"].append(ev["text"])
    for it in items:
        it.pop("_a")
        it.pop("_b")
    return items


def _norm_field(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


CJK_RULES = [
    (("案例编号", "任务编号", "输入标识", "案例", "编号"), "case_id"),
    (("标题", "题目", "篇名"), "title"),
    (("摘要",), "abstract"),
    (("关键词",), "keywords"),
    (("译文", "翻译", "双语"), "translation"),
    (("字数", "词数"), "word_count"),
    (("评审意见", "审稿意见", "批注", "修改意见", "评审"), "review_notes"),
    (("边界", "异常", "警告", "版本与边界", "版本说明", "版本信息"), "boundaries"),
    (("引用格式", "引用体例", "引用风格"), "cite_style"),
    (("目标产物", "主结果", "主要结果", "交付物", "交付文本", "输出文本", "产物",
      "稿件", "成稿", "初稿", "修订稿", "正文", "论文全文", "全文", "论文", "文稿"), "manuscript"),
    (("章节", "结构", "目录", "覆盖"), "sections"),
    (("参考文献", "参考书目", "文献列表", "文献"), "references"),
    (("引用",), "citations"),
    (("证据", "事实来源", "来源映射", "事实映射", "溯源", "定位", "出处"), "evidence_map"),
    (("局限", "不足"), "limitations"),
    (("缺口", "缺失", "待补", "未支持"), "gaps"),
    (("问题清单", "问题列表", "发现问题", "存在问题", "待解决问题", "问题说明"), "issues"),
    (("人工", "待确认", "待核", "复核", "确认项"), "needs_human_review"),
    (("不确定", "置信"), "uncertainty"),
    (("修改记录", "变更", "改动", "修订记录", "修改", "版本", "差异"), "changes"),
    (("状态", "完成度"), "status"),
    (("来源", "材料"), "sources"),
    (("检查", "校验", "核查", "质检", "一致性"), "checks"),
]
CJK_TOKENS = {
    "case_id": "@case_id", "title": "@title", "abstract": "@abstract", "keywords": "@keywords",
    "translation": "@translation", "word_count": "@word_count", "review_notes": "@review_notes",
    "boundaries": "@boundaries", "cite_style": "@cite_style",
    "manuscript": "@manuscript", "sections": "@sections", "references": "@references",
    "citations": "@citations", "evidence_map": "@evidence_map", "limitations": "@limitations",
    "gaps": "@gaps", "issues": "@issues", "needs_human_review": "@needs_human_review",
    "uncertainty": "@uncertainty", "changes": "@changes", "status": "@status",
    "sources": "@sources", "checks": "@checks",
}


def _cjk_key(name):
    raw = str(name or "").strip().lower()
    if not re.search(r"[\u4e00-\u9fff]", raw):
        return None
    for words, key in CJK_RULES:
        if any(w in raw for w in words):
            return key
    return None


def _field_lang(name):
    """Language hinted by a contract field name (abstract_en / 中文摘要 / abstract_zh)."""
    raw = str(name or "").lower()
    if re.search(r"[\u4e00-\u9fff]", raw):
        if re.search(r"英文|英语|外文", raw):
            return "en"
        if re.search(r"中文|汉语|中译", raw):
            return "zh"
        return ""
    toks = set(_norm_field(raw).split("_"))
    if toks & {"en", "eng", "english"}:
        return "en"
    if toks & {"zh", "cn", "chs", "chinese", "chn"}:
        return "zh"
    return ""


def auto_map(name, ctx):
    cj = _cjk_key(name)
    if cj:
        pref = _field_lang(name)
        if pref and cj in ("abstract", "keywords"):
            cj = cj + "_" + pref
        return auto_map("_" + cj, ctx)
    n = _norm_field(name)
    toks = set(n.split("_"))
    has = lambda *words: any(w in n for w in words)
    has_word = lambda *words: bool(toks & set(words))
    if ("case" in n and "id" in n) or n in ("caseid", "id", "input_id", "sample_id",
                                            "instance_id", "example_id", "record_id"):
        return ctx["case_id"], "case_id"
    if n in ("title", "paper_title", "manuscript_title") or n.endswith("_title"):
        return ctx["title"], "title"
    if has("abstract") and "graphical" not in n and not has("translat", "bilingual"):
        pref = _field_lang(n)
        if pref:
            val = ctx.get("abstract_" + pref)
            return (val, "abstract_" + pref) if val else (None, "")
        return ctx["abstract_text"], "abstract"
    if n in ("summary", "synopsis", "executive_summary", "overview", "short_summary"):
        return ctx["abstract_text"], "abstract"
    if n in ("cite_style", "citation_style", "reference_style", "referencing_style") \
            or n.endswith("_cite_style"):
        return (ctx.get("cite_style") or (ctx.get("constraints") or {}).get("cite_style")), "cite_style"
    if has("boundar") or has("anomal", "exception", "warning") \
            or n in ("version_and_boundaries", "versions_and_boundaries",
                     "version_boundaries", "versions_boundaries",
                     "version_info", "version_note", "version_notes"):
        return ctx.get("boundaries"), "boundaries"
    if n in ("text", "content", "output_text", "result_text", "deliverable", "deliverable_md",
             "result_md", "output_md", "final_manuscript", "manuscript_text", "full_text",
             "target_artifact", "target_output", "target_deliverable", "target_manuscript",
             "main_result", "primary_result", "primary_output", "main_output", "main_deliverable",
             "final_output", "final_deliverable", "final_draft", "final_paper", "final_article",
             "manuscript_final", "manuscript_md", "draft_md", "paper_md", "paper_text",
             "article_text", "draft_text", "revised_manuscript", "revised_draft",
             "deliverable_text", "deliverable_markdown", "output_manuscript", "output_artifact",
             "main_manuscript", "full_manuscript", "artifact_text", "primary_artifact"):
        return ctx["manuscript_text"], "manuscript"
    if has("keyword"):
        pref = _field_lang(n)
        val = ctx.get("keywords_" + pref) if pref else None
        if not val:
            val = ctx.get("keywords")
        return (val, "keywords") if val else (None, "")
    if has("translat", "bilingual"):
        return ctx.get("translation"), "translation"
    if has("word_count", "wordcount") or ("word" in n and "count" in n):
        return ctx.get("word_count"), "word_count"
    if has("caption", "figure_list", "figures") and not has("count", "check", "status"):
        return (ctx.get("captions") or None), "captions"
    if has("constraint"):
        return (ctx.get("constraints") or None), "constraints"
    if has("diff"):
        rev = ctx.get("revision")
        if rev is None:
            rev = {"base_draft": None,
                   "note": "no base draft was supplied; see changes for the compiled-draft log",
                   "changes": ctx.get("changes") or []}
        return rev, "revision"
    if has("review_comment", "review_note", "critique", "reviewer"):
        return ctx.get("review_notes"), "review_notes"
    if has("manuscript", "draft", "paper", "article", "document", "revised", "final_text"):
        if has_word("status", "state") or has("count", "check", "review", "issue", "gap"):
            pass
        elif has("path", "file"):
            return "manuscript.md", "manuscript_path"
        elif has("section"):
            return ctx["sections_list"], "sections"
        elif has("type", "genre", "style", "format", "language", "audience", "venue",
                 "journal", "template", "rubric", "guideline", "requirement", "length"):
            pass
        else:
            return ctx["manuscript_text"], "manuscript"
    if has("section", "coverage", "outline"):
        return ctx["sections_list"], "sections"
    if has("reference", "bibliograph"):
        if has("check", "status", "audit", "issue", "problem", "missing", "error"):
            return ctx["checks"], "checks"
        return ctx.get("references_list", ctx["references_cited"]), "references"
    if has("citation"):
        return ctx["citations_map"], "citations"
    if has("issue", "problem") and not has("review"):
        return (ctx.get("issues") or None), "issues"
    if has("evidence", "provenance", "source_map", "fact", "claim", "trace", "mapping", "locator"):
        return ctx["evidence_map"], "evidence_map"
    if has("limitation"):
        val = ctx.get("limitations")
        if val:
            return val, "limitations"
        if "limitations" in ctx.get("section_text", {}):
            return ctx["section_text"]["limitations"], "section:limitations"
        return ctx["gaps"], "gaps"
    if has("gap", "open_question", "not_supported", "caveat", "unsupported", "missing"):
        return ctx["gaps"], "gaps"
    if has("human", "review", "todo", "pending", "confirm", "question"):
        return ctx["needs_human_review"], "needs_human_review"
    if has("uncertain", "confidence"):
        return ctx["uncertainty"], "uncertainty"
    if has("changelog", "change_log", "edit_log", "editlog", "change", "revis", "diff",
           "history") or has_word("log", "logs", "edit", "edits", "changed"):
        return ctx["changes"], "changes"
    if has("check", "valid", "audit", "qc", "consisten", "verification", "report"):
        return ctx["checks"], "checks"
    if has_word("status", "state", "status_label", "completion"):
        return ctx["status"], "status"
    if has("source"):
        return ctx["sources"], "sources"
    canon = pd_io.canonical_sections(n.replace("_", " "))
    if len(canon) == 1 and canon[0] in ctx.get("section_text", {}):
        key = canon[0]
        if key in SECTION_FIELDS or n in (key, key + "_statement") or key in n:
            return ctx["section_text"][key], "section:" + key
    return None, ""


def token_for_field(name):
    """Suggest a notes contract token for a contract field name."""
    cj = _cjk_key(name)
    if cj:
        pref = _field_lang(name)
        if pref and cj in ("abstract", "keywords"):
            return "@%s_%s" % (cj, pref)
        return CJK_TOKENS.get(cj, "")
    n = _norm_field(name)
    toks = set(n.split("_"))
    has = lambda *words: any(w in n for w in words)
    has_word = lambda *words: bool(toks & set(words))
    if ("case" in n and "id" in n) or n in ("caseid", "id", "input_id", "sample_id",
                                            "instance_id", "example_id", "record_id"):
        return "@case_id"
    if n in ("title", "paper_title", "manuscript_title") or n.endswith("_title"):
        return "@title"
    if has("abstract") and "graphical" not in n and not has("translat", "bilingual"):
        pref = _field_lang(n)
        return ("@abstract_" + pref) if pref else "@abstract"
    if n in ("summary", "synopsis", "executive_summary", "overview", "short_summary"):
        return "@abstract"
    if n in ("cite_style", "citation_style", "reference_style", "referencing_style") \
            or n.endswith("_cite_style"):
        return "@cite_style"
    if has("boundar") or has("anomal", "exception", "warning") \
            or n in ("version_and_boundaries", "versions_and_boundaries",
                     "version_boundaries", "versions_boundaries",
                     "version_info", "version_note", "version_notes"):
        return "@boundaries"
    if n in ("text", "content", "output_text", "result_text", "deliverable", "deliverable_md",
             "result_md", "output_md", "final_manuscript", "manuscript_text", "full_text",
             "target_artifact", "target_output", "target_deliverable", "target_manuscript",
             "main_result", "primary_result", "primary_output", "main_output", "main_deliverable",
             "final_output", "final_deliverable", "final_draft", "final_paper", "final_article",
             "manuscript_final", "manuscript_md", "draft_md", "paper_md", "paper_text",
             "article_text", "draft_text", "revised_manuscript", "revised_draft",
             "deliverable_text", "deliverable_markdown", "output_manuscript", "output_artifact",
             "main_manuscript", "full_manuscript", "artifact_text", "primary_artifact"):
        return "@manuscript"
    if has("keyword"):
        pref = _field_lang(n)
        return ("@keywords_" + pref) if pref else "@keywords"
    if has("translat", "bilingual"):
        return "@translation"
    if has("caption", "figures"):
        return "@captions"
    if has("constraint"):
        return "@constraints"
    if has("diff"):
        return "@revision"
    if has("review_comment", "review_note", "critique", "reviewer"):
        return "@review_notes"
    if has("manuscript", "draft", "paper", "article", "document", "revised", "final_text"):
        if has("type", "genre", "style", "format", "language", "audience", "venue",
               "journal", "template", "rubric", "guideline", "requirement", "length"):
            return ""
        return "@manuscript" if not has("section") else "@sections"
    if has("section", "coverage", "outline"):
        return "@sections"
    if has("reference", "bibliograph"):
        return "@checks" if has("check", "status", "audit", "missing", "issue") else "@references"
    if has("citation"):
        return "@citations"
    if has("issue", "problem") and not has("review"):
        return "@issues"
    if has("evidence", "provenance", "source_map", "fact", "claim", "trace", "mapping", "locator"):
        return "@evidence_map"
    if has("limitation"):
        return "@limitations"
    if has("gap", "missing", "open_question", "caveat"):
        return "@gaps"
    if has("human", "review", "todo", "pending", "confirm", "question"):
        return "@needs_human_review"
    if has("uncertain", "confidence"):
        return "@uncertainty"
    if has("changelog", "change_log", "edit_log", "editlog", "change", "revis", "diff",
           "history") or has_word("log", "logs", "edit", "edits", "changed"):
        return "@changes"
    if has("check", "valid", "audit", "qc", "consisten", "verification", "report"):
        return "@checks"
    if has("status", "state"):
        return "@status"
    if has("source"):
        return "@sources"
    return ""


def resolve_token(value, tokens):
    if isinstance(value, str) and value.startswith("@") and value in tokens:
        return tokens[value]
    if isinstance(value, dict):
        return {k: resolve_token(v, tokens) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_token(v, tokens) for v in value]
    return value


def unresolved_tokens(value, tokens):
    """Token-like strings in a notes value that resolve to no known token."""
    found = []
    if isinstance(value, str):
        s = value.strip()
        if s.startswith("@") and len(s) > 1 and s not in tokens and " " not in s \
                and all(ch.isalnum() or ch in "_:.-" or ord(ch) > 127 for ch in s[1:]):
            found.append(s)
    elif isinstance(value, dict):
        for v in value.values():
            found.extend(unresolved_tokens(v, tokens))
    elif isinstance(value, list):
        for v in value:
            found.extend(unresolved_tokens(v, tokens))
    return found


def auto_required_sections(case, notes, task_text=None):
    if isinstance(notes.get("sections_required"), list):
        out = []
        for raw in notes["sections_required"]:
            hits = pd_io.canonical_sections(str(raw))
            key = hits[0] if hits else str(raw).strip().lower()
            if key and key not in out:
                out.append(key)
        return out, "notes"
    if task_text is None:
        task_text = pd_io.collect_task_text(case)
    detected = pd_io.detect_required_sections(task_text)
    return detected, ("task_text" if detected else "none_detected")


def _claim_numbers(claim_text, idx, cite_style):
    out = []
    masked = pd_check.mask_excluded(claim_text, cite_style)
    for tok in pd_extract.extract_numbers(masked):
        hits, _ = pd_check.find_number_matches(tok["value"], tok["unit"], idx)
        out.append({"raw": tok["raw"], "value": tok["value"], "unit": tok["unit"],
                    "cards": [h["id"] for h in hits[:3]]})
    return out


def compile_draft(case, cards_obj, draft_text, notes=None, draft_name="draft.md",
                  task_text=None, base_text=None, base_name=None):
    notes = notes if isinstance(notes, dict) else {}
    if not isinstance(cards_obj, dict):
        cards_obj = {"cards": []}
    idx = pd_check.index_cards(cards_obj)
    parsed = pd_io.parse_markdown_sections(draft_text)
    if task_text is None:
        task_text = pd_io.collect_task_text(case)
    constraints = pd_io.detect_constraints(task_text)
    for key, val in (notes.get("constraints") or {}).items():
        if val is not None:
            constraints[key] = val
    cite_style = str(notes.get("cite_style") or constraints.get("cite_style") or "numeric").lower()
    if cite_style == "auto":
        cite_style = str(constraints.get("cite_style") or "numeric")
    if cite_style not in ("numeric", "author-year"):
        cite_style = "numeric"
    required, required_source = auto_required_sections(case, notes, task_text)
    render_citation, cit_state = make_citation_renderer(idx, cite_style)
    state = {"markers": 0, "citations": 0, "render_citation": render_citation}
    sections_clean, all_claims, gaps = [], [], []

    def add_block(heading, canonical, block):
        clean, events = resolve_block(block, state, heading)
        clean = clean.strip()
        sections_clean.append({"heading": heading, "canonical": canonical, "text": clean})
        all_claims.extend(claims_for_section(heading, clean, events))
        for ev in events:
            if ev["kind"] == "gap":
                gaps.append({"text": ev["text"], "section": "" if heading == "(preamble)" else heading,
                             "origin": "draft"})

    if parsed["preamble"].strip():
        add_block("(preamble)", [], parsed["preamble"])
    for sec in parsed["sections"]:
        add_block(sec["heading"], sec["canonical"], sec["text"])

    cited_keys = list(cit_state["order"])
    missing_keys = list(cit_state["missing"])
    refs_sec = next((s for s in sections_clean if "references" in s["canonical"]), None)
    ref_heading = "参考文献" if cjk_ratio(draft_text) > 0.15 else "References"
    refs_listed_only = []
    refs_filled_count = 0
    if cited_keys:
        lines = [format_reference(idx["refs"][k],
                                  cit_state["numbers"].get(k) if cite_style == "numeric" else None)
                 for k in cited_keys]
        if refs_sec is None:
            sections_clean.append({"heading": ref_heading, "canonical": ["references"],
                                   "text": "\n".join(lines)})
        elif not (refs_sec.get("text") or "").strip():
            refs_sec["text"] = "\n".join(lines)
            refs_filled_count = len(cited_keys)
    elif "references" in required and idx["refs"]:
        lines = [format_reference(c, (i + 1) if cite_style == "numeric" else None)
                 for i, (k, c) in enumerate(idx["refs"].items())]
        if refs_sec is None:
            sections_clean.append({"heading": ref_heading, "canonical": ["references"],
                                   "text": "\n".join(lines)})
            refs_listed_only = list(idx["refs"].keys())
        elif not (refs_sec.get("text") or "").strip():
            refs_sec["text"] = "\n".join(lines)
            refs_listed_only = list(idx["refs"].keys())
            refs_filled_count = len(idx["refs"])

    for item in notes.get("gaps") or []:
        if isinstance(item, dict):
            gaps.append({"text": str(item.get("text") or item.get("gap") or ""),
                         "section": str(item.get("section") or ""), "origin": "notes"})
        else:
            gaps.append({"text": str(item), "section": "", "origin": "notes"})
    for conf in (cards_obj.get("summary") or {}).get("material_conflicts") or []:
        context = conf["window"].split("|")[0][:90]
        gaps.append({
            "text": "materials disagree near '%s': values %s (cards %s); confirm the intended value before submission" % (
                context, ", ".join(conf["values"]), ", ".join(conf["cards"])),
            "section": "", "origin": "material_conflict", "cards": conf["cards"],
        })

    terms = notes.get("terms") or notes.get("terminology")
    limits = {}
    for key in ("abstract_word_limit", "abstract_word_min", "min_words", "max_words"):
        if constraints.get(key) is not None:
            limits[key] = constraints[key]
    flags = {"ignore_citation_support": bool(notes.get("ignore_citation_support"))}
    report = pd_check.run_all(cards_obj, sections_clean, all_claims, required,
                              cite_style=cite_style, cited_keys=cited_keys,
                              ignore_abbr=notes.get("ignore_abbreviations"), gaps=gaps,
                              terms=terms, limits=limits, flags=flags)
    title = parsed["title"] or str(notes.get("title") or "")
    lines = []
    if title:
        lines.extend(["# " + title, ""])
    for sec in sections_clean:
        if sec["heading"] == "(preamble)":
            lines.extend([sec["text"], ""])
        else:
            lines.extend(["## " + sec["heading"], "", sec["text"], ""])
    manuscript_text = "\n".join(lines).rstrip("\n") + "\n"
    abstract_text = next((s["text"] for s in sections_clean if "abstract" in s["canonical"]), None)
    section_text = {}
    for sec in sections_clean:
        for key in sec["canonical"]:
            if key not in section_text and sec["text"].strip():
                section_text[key] = sec["text"]
    abstract_texts = [s["text"] for s in sections_clean
                      if "abstract" in s["canonical"] and s["text"].strip()]
    keyword_texts = [s["text"] for s in sections_clean
                     if "keywords" in s["canonical"] and s["text"].strip()]

    def _lang_text(texts, lang):
        for txt in texts:
            if (cjk_ratio(txt) > 0.15) == (lang == "zh"):
                return txt
        return None

    if notes.get("keywords") and "keywords" not in section_text:
        section_text["keywords"] = notes["keywords"]
    kw_default = notes.get("keywords") or (keyword_texts[0] if keyword_texts else None)
    abstract_by_lang = {"en": _lang_text(abstract_texts, "en"),
                        "zh": _lang_text(abstract_texts, "zh")}
    keywords_by_lang = {"en": _lang_text(keyword_texts, "en"),
                        "zh": _lang_text(keyword_texts, "zh")}
    issues = [{"code": f.get("code"), "severity": f.get("severity"),
               "detail": f.get("detail", "")} for f in report["findings"]][:100]
    limitations_val = section_text.get("limitations") or gaps
    captions = pd_check.list_captions(sections_clean)["definitions"]
    revision = None
    if base_text is not None and base_text != draft_text:
        base_comp = compile_draft(case, cards_obj, base_text, notes,
                                  draft_name=base_name or "base.md", task_text=task_text)
        revision = diff_texts(base_comp["manuscript_text"], manuscript_text)
        revision["base_draft"] = base_name or "base"

    refs_cited = []
    for key in cited_keys:
        card = idx["refs"][key]
        number = cit_state["numbers"].get(key) if cite_style == "numeric" else None
        refs_cited.append({
            "number": number, "key": key,
            "label": author_label(card.get("fields") or {}),
            "text": format_reference(card, number),
            "fields": card.get("fields") or {},
            "missing_fields": card.get("missing_fields") or [],
        })
    listed_refs = []
    if refs_listed_only and not cited_keys:
        for i, key in enumerate(refs_listed_only):
            card = idx["refs"][key]
            number = (i + 1) if cite_style == "numeric" else None
            listed_refs.append({
                "number": number, "key": key,
                "label": author_label(card.get("fields") or {}),
                "text": format_reference(card, number),
                "fields": card.get("fields") or {},
                "missing_fields": card.get("missing_fields") or [],
                "listed_only": True,
            })
    result_references = refs_cited + listed_refs
    claim_cites = {}
    for cl in all_claims:
        for key in cl["citations"]:
            claim_cites[key] = claim_cites.get(key, 0) + 1
    weak_cite_keys = {f.get("ref_key") for f in report["findings"]
                      if f.get("code") == "CITATION_WEAK_MATCH"}

    def _cite_entry(key, cited):
        card = idx["refs"][key]
        fields = card.get("fields") or {}
        entry = {"key": key,
                 "number": (cit_state["numbers"].get(key) if cite_style == "numeric" else None)
                 if cited else None,
                 "label": author_label(fields), "cited": bool(cited),
                 "claims": claim_cites.get(key, 0) if cited else 0,
                 "source": card.get("source"),
                 "missing_fields": card.get("missing_fields") or [],
                 "weak_support": key in weak_cite_keys}
        for fld in ("authors", "year", "title", "journal", "doi"):
            if fields.get(fld):
                entry[fld] = fields[fld]
        return entry

    citations_map = [_cite_entry(k, True) for k in cited_keys]
    citations_map.extend(_cite_entry(k, False) for k in idx["refs"] if k not in cited_keys)

    def _evidence_detail(eid):
        card = idx["by_id"].get(eid)
        if not card:
            return {"id": eid, "missing": True}
        detail = {"id": card.get("id"), "kind": card.get("kind"),
                  "source": card.get("source"), "locator": card.get("locator"),
                  "quote": pd_io.norm_space(card.get("context") or card.get("raw") or "")[:200]}
        if card.get("value") is not None:
            detail["value"] = card["value"]
            if card.get("unit"):
                detail["unit"] = card["unit"]
        return detail

    def _citation_detail(key):
        card = idx["refs"].get(key)
        if not card:
            return {"key": key, "unresolved": True}
        fields = card.get("fields") or {}
        detail = {"key": key, "label": author_label(fields), "source": card.get("source")}
        for fld in ("year", "title", "journal", "doi"):
            if fields.get(fld):
                detail[fld] = fields[fld]
        if card.get("missing_fields"):
            detail["missing_fields"] = card["missing_fields"]
        return detail

    compact_map = []
    for cl in all_claims:
        if not (cl["evidence"] or cl["citations"]):
            continue
        locs = []
        for eid in cl["evidence"]:
            card = idx["by_id"].get(eid)
            if card:
                suffix = ""
                if card.get("value") is not None:
                    suffix = "=" + str(card["value"]) + (card.get("unit") or "")
                locs.append("%s#%s%s" % (card["source"], card["id"], suffix))
            else:
                locs.append("?" + eid)
        for key in cl["citations"]:
            locs.append("ref:" + key)
        entry = {"section": cl["section"], "claim": cl["claim"],
                 "evidence": cl["evidence"], "citations": cl["citations"],
                 "locators": locs}
        nums = _claim_numbers(cl["claim"], idx, cite_style)
        if nums:
            entry["numbers"] = nums
        if cl.get("gaps"):
            entry["gaps"] = cl["gaps"]
        if cl["evidence"]:
            entry["evidence_detail"] = [_evidence_detail(eid) for eid in cl["evidence"]]
        if cl["citations"]:
            entry["citation_detail"] = [_citation_detail(key) for key in cl["citations"]]
        compact_map.append(entry)

    by_sev = report["summary"]["counts_by_severity"]
    status = notes.get("status") or report["summary"]["status_suggestion"]
    if status not in ("complete", "partial", "needs_review", "failed"):
        status = "needs_review"
    status_note = ""
    if status == "complete" and (by_sev.get("high", 0) or by_sev.get("medium", 0) or gaps):
        status_note = "requested status 'complete' downgraded to 'partial' because gaps or unresolved checks remain"
        status = "partial"
    if status == "failed" and manuscript_text.strip():
        status = "partial"
        status_note = "requested status 'failed' downgraded to 'partial' because a manuscript was produced"
    changes = [{
        "version": 1,
        "action": "compiled evidence-mapped draft; markers stripped, citations rendered, gaps preserved",
        "draft": draft_name,
        "evidence_markers_stripped": state["markers"],
        "citations_resolved": len(cited_keys),
        "citations_missing": missing_keys,
        "gap_markers": sum(1 for g in gaps if g["origin"] == "draft"),
    }]
    if status_note:
        changes.append({"version": 1, "action": status_note})
    if refs_filled_count:
        changes.append({"version": 1,
                        "action": "filled an empty References section with %d cited reference entries"
                                  % refs_filled_count})
    if refs_listed_only:
        changes.append({"version": 1,
                        "action": "References lists all %d supplied reference entries because no citations "
                                  "were placed in the draft; verify which entries are actually cited"
                                  % len(refs_listed_only),
                        "listed_references": refs_listed_only})
    if revision:
        rs = revision["summary"]
        changes.append({"version": 1,
                        "action": "diff against base draft %r: %d changed, %d added, %d removed sentences"
                                  % (revision.get("base_draft"), rs["changed"], rs["added"], rs["removed"]),
                        "revision_summary": rs})
    for item in notes.get("changes") or []:
        changes.append(item if isinstance(item, dict) else {"action": str(item)})

    uncertainty = []
    for f in report["findings"]:
        if f.get("severity") in ("high", "medium"):
            uncertainty.append("%s: %s" % (f["code"], f.get("detail", "")))
    for warn in (cards_obj.get("summary") or {}).get("warnings") or []:
        uncertainty.append("material note: " + str(warn))
    if missing_keys:
        uncertainty.append("unresolved citation keys: " + ", ".join(missing_keys))
    if refs_listed_only:
        uncertainty.append("no citations were placed in the draft; the References section lists supplied "
                           "entries only (uncited entries are flagged REFERENCE_UNCITED)")
    if required_source == "none_detected":
        uncertainty.append("required sections were not detected from task wording; none enforced "
                           "(set sections_required in notes.json to enforce a template)")
    for g in gaps:
        gtext = str(g.get("text") or "").strip()
        if gtext:
            uncertainty.append("material gap: " + gtext)
    for item in notes.get("uncertainty") or []:
        uncertainty.append(str(item))
    needs_review = []
    for g in gaps:
        needs_review.append(g["text"])
    for item in notes.get("needs_human_review") or []:
        needs_review.append(str(item))
    uncertainty = list(dict.fromkeys(u for u in uncertainty if u))
    needs_review = list(dict.fromkeys(u for u in needs_review if u))

    checks_obj = {
        "summary": report["summary"],
        "required_sections": required,
        "required_sections_source": required_source,
        "covered_sections": report["covered_sections"],
        "missing_sections": report["missing_sections"],
        "findings": report["findings"],
    }
    sources_obj = {
        "materials": (cards_obj.get("summary") or {}).get("sources", []),
        "reference_keys": list(idx["refs"].keys()),
        "evidence_cards": len(cards_obj.get("cards", [])),
        "warnings": (cards_obj.get("summary") or {}).get("warnings", []),
    }
    word_count = pd_io.count_words(manuscript_text)
    boundaries = {
        "status": status,
        "changes": changes,
        "gaps": gaps,
        "uncertainty": uncertainty,
        "needs_human_review": needs_review,
        "material_conflicts": (cards_obj.get("summary") or {}).get("material_conflicts") or [],
        "warnings": sources_obj["warnings"],
        "check_summary": {
            "severity": by_sev,
            "findings_by_code": report["summary"].get("counts_by_code") or {},
            "missing_sections": report["missing_sections"],
            "traceability_ratio": (report["summary"].get("traceability") or {}).get("ratio"),
        },
    }
    if status_note:
        boundaries["status_note"] = status_note
    if revision:
        boundaries["revision"] = {"base_draft": revision.get("base_draft"),
                                  "summary": revision.get("summary")}
    ctx = {
        "manuscript_text": manuscript_text, "abstract_text": abstract_text,
        "sections_list": [s["heading"] for s in sections_clean],
        "references_cited": refs_cited, "references_list": result_references,
        "citations_map": citations_map,
        "evidence_map": compact_map, "checks": checks_obj, "gaps": gaps,
        "gaps_text": [g["text"] for g in gaps],
        "status": status, "sources": sources_obj, "uncertainty": uncertainty,
        "needs_human_review": needs_review, "changes": changes,
        "boundaries": boundaries, "cite_style": cite_style,
        "title": title, "case_id": pd_io.find_case_id(case),
        "keywords": kw_default,
        "keywords_en": keywords_by_lang["en"], "keywords_zh": keywords_by_lang["zh"],
        "abstract_en": abstract_by_lang["en"], "abstract_zh": abstract_by_lang["zh"],
        "limitations": limitations_val, "issues": issues,
        "translation": notes.get("translation"),
        "review_notes": notes.get("review_notes"),
        "section_text": section_text,
        "word_count": word_count,
        "captions": captions,
        "constraints": constraints,
        "revision": revision,
        "all_references": [format_reference(c, (i + 1) if cite_style == "numeric" else None)
                           for i, (k, c) in enumerate(idx["refs"].items())],
    }
    result = {
        "case_id": ctx["case_id"],
        "status": status,
        "title": title,
        "word_count": word_count,
        "deliverables": {"manuscript": "manuscript.md", "evidence_map": "evidence_map.json",
                         "check_report": "check_report.json"},
        "sections": [{"heading": s["heading"], "canonical": s["canonical"],
                      "characters": len(s["text"])} for s in sections_clean],
        "manuscript": manuscript_text,
        "references": result_references,
        "evidence_map": compact_map,
        "sources": sources_obj,
        "checks": checks_obj,
        "gaps": gaps,
        "uncertainty": uncertainty,
        "needs_human_review": needs_review,
        "changes": changes,
        "boundaries": boundaries,
        "constraints": constraints,
        "captions": captions,
        "contract_fill": {},
    }
    if revision is not None:
        result["revision"] = revision
    tokens = {"@" + k: v for k, v in ctx.items() if v is not None}
    for sk, sv in section_text.items():
        if sv is not None:
            tokens["@section:" + sk] = sv
    aliases = {
        "@manuscript": "manuscript_text", "@abstract": "abstract_text",
        "@sections": "sections_list", "@references": "references_list",
        "@cited_references": "references_cited", "@fact_source_map": "evidence_map",
        "@open_questions": "gaps", "@gaps_text": "gaps_text",
        "@human_review": "needs_human_review", "@all_references": "all_references",
        "@keywords": "keywords", "@translation": "translation",
        "@review_notes": "review_notes", "@word_count": "word_count",
        "@captions": "captions", "@revision": "revision", "@constraints": "constraints",
        "@citations": "citations_map", "@limitations": "limitations", "@issues": "issues",
    }
    for alias, key in aliases.items():
        if ctx.get(key) is not None:
            tokens[alias] = ctx[key]
    if "@revision" not in tokens:
        tokens["@revision"] = {"base_draft": None,
                               "note": "no base draft was supplied; see changes for the compiled-draft log",
                               "changes": changes}
    values = notes.get("contract_values") or {}
    fields, _contract_source = pd_io.resolve_contract(case, task_text)
    fields = list(fields)
    known = {f["field"] for f in fields}
    for name in values:
        if name not in known:
            fields.append({"field": str(name), "required": True, "description": ""})
    fill = {}
    for fld in fields:
        name = fld["field"]
        unresolved = []
        if name in values:
            unresolved = unresolved_tokens(values[name], tokens)
            val = None if unresolved else resolve_token(values[name], tokens)
            src = "notes"
        else:
            val, rule = auto_map(name, ctx)
            src = ("auto:" + rule) if rule else "missing"
        if name == "sections" and isinstance(result.get("sections"), list) and result["sections"] \
                and isinstance(result["sections"][0], dict) and isinstance(checks_obj, dict):
            checks_obj["sections_detail"] = result["sections"]
        if val is None:
            fill[name] = {"source": "missing", "required": fld["required"],
                          "description": (fld.get("description") or "")[:200]}
            pd_io.set_path(result, name, None)
            if unresolved:
                fill[name]["unresolved_tokens"] = sorted(set(unresolved))
                uncertainty.append("contract field %r referenced unresolved notes token(s) %s; fill it manually"
                                   % (name, ", ".join(sorted(set(unresolved))[:4])))
            elif fld["required"]:
                uncertainty.append("contract field %r was not filled automatically; see output_contract description" % name)
            continue
        pd_io.set_path(result, name, val)
        fill[name] = {"source": src, "required": fld["required"]}
    result["contract_fill"] = fill

    cards_used = {}
    for cl in all_claims:
        for eid in cl["evidence"]:
            if eid in idx["by_id"] and eid not in cards_used:
                cards_used[eid] = idx["by_id"][eid]
    evidence_map = {
        "generated_by": "writing-draft/paperdraft",
        "case_id": ctx["case_id"],
        "cite_style": cite_style,
        "claims": all_claims,
        "cards_used": cards_used,
        "citations": citations_map,
        "gaps": gaps,
        "counts": {"claims": len(all_claims),
                   "with_evidence": sum(1 for c in all_claims if c["evidence"]),
                   "with_citation": sum(1 for c in all_claims if c["citations"]),
                   "cards_used": len(cards_used)},
    }
    return {"manuscript_text": manuscript_text, "result": result, "evidence_map": evidence_map,
            "check_report": report, "gaps": gaps, "required_source": required_source}


def build_brief(case, cards_obj, max_numbers=120, max_passages=60, task_text=None):
    """Compact writer brief: contract fields, sections, numbers, passages, refs, conflicts."""
    idx = pd_check.index_cards(cards_obj)
    summary = cards_obj.get("summary") or {}
    if task_text is None:
        task_text = pd_io.collect_task_text(case)
    fields, _contract_source = pd_io.resolve_contract(case, task_text)
    required = pd_io.detect_required_sections(task_text)
    constraints = pd_io.detect_constraints(task_text)
    lines = ["# Writing brief (%s)" % (pd_io.find_case_id(case) or "no case_id"), ""]
    existing_meta = cards_obj.get("existing_draft") if isinstance(cards_obj, dict) else None
    if isinstance(existing_meta, dict) and existing_meta.get("card_ids"):
        lines.append("## Existing input draft detected")
        lines.append("- Source: `%s` (%d characters, cards %s). `autodraft`/`draft.md` keep its "
                     "structure and wording, attach [E###] markers, normalise inline citations and "
                     "append missing required sections; revise that text instead of rewriting from scratch."
                     % (existing_meta.get("source"), existing_meta.get("chars") or 0,
                        ", ".join(existing_meta.get("card_ids") or [])))
        lines.append("")
    lines.append("## Contract fields (%d)" % len(fields))
    if fields:
        for fld in fields:
            tok = token_for_field(fld["field"])
            req = "required" if fld["required"] else "optional"
            desc = (fld.get("description") or "").replace("\n", " ")[:160]
            lines.append("- `%s` (%s)%s %s" % (fld["field"], req,
                                                (" -> " + tok) if tok else "", desc))
    else:
        lines.append("- none detected; read task.md and write fields in notes.contract_values")
    lines.append("")
    lines.append("## Required sections detected from task wording")
    lines.append("- " + (", ".join(required) if required else
                         "none detected; set notes.sections_required explicitly from task.md"))
    lines.append("")
    lines.append("## Constraints detected from task wording")
    if constraints:
        for key in sorted(constraints):
            lines.append("- %s: %s" % (key, constraints[key]))
    else:
        lines.append("- none detected (add explicit limits under notes.constraints if the task states them)")
    lines.append("")
    lines.append("## Materials: %d cards, %d numeric tokens, %d references, %d conflicts, %d warnings" % (
        summary.get("cards", 0), summary.get("numbers", 0), summary.get("references", 0),
        len(summary.get("material_conflicts") or []), len(summary.get("warnings") or [])))
    for warn in summary.get("warnings") or []:
        lines.append("- WARNING: " + warn)
    lines.append("")
    lines.append("## Numbers (id value unit | context | source)")
    shown = 0
    for c in cards_obj.get("cards", []):
        if c.get("value") is None:
            continue
        if shown >= max_numbers:
            lines.append("- ... %d more numeric cards in cards.json" % (summary.get("numbers", 0) - shown))
            break
        ctx = pd_io.norm_space(c.get("context") or c.get("raw") or "")[:150]
        lines.append("- %s %s%s | %s | %s" % (c["id"], c["value"],
                                              (" " + c["unit"]) if c.get("unit") else "", ctx, c["source"]))
        shown += 1
    lines.append("")
    lines.append("## Passages / captions / notes (id | text | source)")
    shown = 0
    for c in cards_obj.get("cards", []):
        if c["kind"] not in ("passage", "note", "caption", "row"):
            continue
        if shown >= max_passages:
            lines.append("- ... more passage cards in cards.json")
            break
        text = pd_io.norm_space(c.get("raw") or "")[:260]
        lines.append("- %s [%s] | %s | %s" % (c["id"], c["kind"], text, c["source"]))
        shown += 1
    lines.append("")
    lines.append("## References ([@key] markers)")
    refs = [c for c in cards_obj.get("cards", []) if c["kind"] == "reference"]
    if refs:
        for c in refs:
            f = c.get("fields") or {}
            miss = ", ".join(c.get("missing_fields") or []) or "none"
            lines.append("- %s (cite as [@%s]) %s | %s | %s | missing: %s" % (
                c["ref_key"], c["ref_key"], author_label(f),
                f.get("title", ""), f.get("journal", f.get("doi", "")), miss))
    else:
        lines.append("- no reference cards found; cite only reference keys present in the materials or mark a GAP")
    lines.append("")
    conflicts = summary.get("material_conflicts") or []
    lines.append("## Material conflicts (%d, both values must be kept with a GAP marker)" % len(conflicts))
    for conf in conflicts:
        lines.append("- %s -> values %s (cards %s)" % (conf["window"], ", ".join(conf["values"]),
                                                     ", ".join(conf["cards"])))
    lines.append("")
    lines.append("## Figure/table captions extracted (%d)" % sum(
        1 for c in cards_obj.get("cards", []) if c.get("kind") == "caption"))
    for c in cards_obj.get("cards", []):
        if c.get("kind") == "caption":
            lines.append("- %s | %s" % (c["id"], pd_io.norm_space(c.get("raw") or "")[:160]))
    lines.append("")
    lines.append("## Compose /app/work/draft.md (your own prose; autodraft.md is only a scaffold)")
    lines.append("- Start with `# Title`, then `## Section` headings for every required section.")
    lines.append("- Write prose in your own words; mark every sentence carrying numbers with `[E###]`,")
    lines.append("  citations with `[@key]`, unresolved or conflicting content with `[[GAP: reason]]`.")
    lines.append("  Never invent numbers, statistics or references.")
    lines.append("- Captions: write `Figure 1. ...` / `Table 1. ...` (or `图 1：...`) lines and reference")
    lines.append("  them in the text; keep numbering consecutive.")
    lines.append("- Then run the same `run` command again: it compiles draft.md, diffs against autodraft.md and rewrites result.json; fix high/medium findings and re-run.")
    return "\n".join(lines) + "\n"


def write_outputs(out_dir, compilation):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    names = ["manuscript.md", "evidence_map.json", "check_report.json", "result.json"]
    pd_io.write_text(out / names[0], compilation["manuscript_text"])
    pd_io.dump_json(out / names[1], compilation["evidence_map"])
    pd_io.dump_json(out / names[2], compilation["check_report"])
    pd_io.dump_json(out / names[3], compilation["result"])
    return [str(out / n) for n in names]

AUTO_SECTION_WORDS = {
    "abstract": ("abstract", "摘要"),
    "keywords": ("keyword", "关键词"),
    "introduction": ("introduction", "background", "leaching", "concern", "引言", "背景", "前言"),
    "methods": ("method", "protocol", "procedure", "experimental", "synthesis", "preparation",
                "amend", "pot", "replicate", "assay", "measured", "sample", "soil",
                "材料", "方法", "步骤", "实验", "处理", "样品", "合成", "制备", "测定", "培养"),
    "results": ("result", "retention", "concentration", "increased", "decreased", "yield",
                "significant", "table", "figure", "caption", "data", "结果", "数据", "产率",
                "浓度", "保留", "含量", "提高", "降低", "值"),
    "discussion": ("discussion", "consistent", "suggest", "mechanism", "previous", "compare",
                   "讨论", "机制", "一致", "表明"),
    "conclusion": ("conclusion", "in summary", "结论", "结语"),
    "limitations": ("limitation", "not recorded", "no error", "caveat", "局限", "不足",
                    "未记录", "仅有"),
    "data_availability": ("data availability", "data_availability", "数据可得", "数据可用"),
    "funding": ("funding", "资助", "基金"),
    "ethics": ("ethic", "伦理", "consent"),
    "acknowledgements": ("acknowledg", "致谢"),
    "author_contributions": ("author contribution", "作者贡献"),
    "conflict_of_interest": ("conflict of interest", "competing interest", "利益冲突"),
}
SECTION_DISPLAY = {
    "abstract": ("Abstract", "摘要"), "keywords": ("Keywords", "关键词"),
    "introduction": ("Introduction", "引言"), "methods": ("Materials and Methods", "材料与方法"),
    "results": ("Results", "结果"), "discussion": ("Discussion", "讨论"),
    "conclusion": ("Conclusion", "结论"), "limitations": ("Limitations", "局限性"),
    "data_availability": ("Data Availability", "数据可得性"), "funding": ("Funding", "基金资助"),
    "ethics": ("Ethics Statement", "伦理声明"), "acknowledgements": ("Acknowledgements", "致谢"),
    "author_contributions": ("Author Contributions", "作者贡献"),
    "conflict_of_interest": ("Conflict of Interest", "利益冲突"),
    "references": ("References", "参考文献"),
}


def _auto_tokens(text):
    toks = set()
    raw = str(text or "")
    for word in re.findall(r"[A-Za-z][A-Za-z-]{3,}", raw.lower()):
        for part in word.split("-"):
            if len(part) >= 4 and part not in pd_check.STOP_SUPPORT:
                toks.add(part[:6])
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", raw):
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
    return toks


def _auto_citations(sentence, ref_cards, max_refs=2):
    st = _auto_tokens(sentence)
    if not st or not ref_cards:
        return []
    scored = []
    low = str(sentence).lower()
    for card in ref_cards:
        f = card.get("fields") or {}
        ref_text = " ".join([str(f.get("title") or ""), str(f.get("journal") or ""),
                             str(f.get("authors") or ""), str(card.get("ref_key") or "")])
        score = len(st & _auto_tokens(ref_text))
        for surname in re.findall(r"[A-Z][A-Za-z-]{2,}|[\u4e00-\u9fff]{2,}", str(f.get("authors") or "")):
            if surname.lower() in low:
                score += 2
        if score >= 2:
            scored.append((score, str(card.get("ref_key") or "")))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [k for _, k in scored[:max_refs] if k]


def _auto_card_section(card):
    kind = card.get("kind") or "passage"
    if kind == "caption":
        return "results"
    hint = str(card.get("source") or "").lower()
    if kind == "row":
        if any(w in hint for w in ("method", "protocol", "材料", "方法", "synthes", "prepar")):
            return "methods"
        return "results"
    blob = " ".join([hint, str((card.get("locator") or {}).get("json_path") or ""),
                     str(card.get("raw") or "")[:300]]).lower()
    scores = {}
    for sec, words in AUTO_SECTION_WORDS.items():
        scores[sec] = sum(1 for w in words if w in blob)
    best_score = max(scores.values()) if scores else 0
    if best_score <= 0:
        return "results" if any(ch.isdigit() for ch in str(card.get("raw") or "")) else "discussion"
    pref = ["results", "methods", "discussion", "limitations", "introduction", "conclusion"]
    order = pref + [k for k in scores if k not in pref]
    for sec in order:
        if scores.get(sec, 0) == best_score:
            return sec
    return "results"


def _lookup_json_path(obj, path):
    cur = obj
    for tok in re.findall(r"[A-Za-z0-9_$-]+|\[\d+\]", re.sub(r"^\$\.", "", str(path or ""))):
        if tok.startswith("["):
            idx = int(tok[1:-1])
            if isinstance(cur, list) and 0 <= idx < len(cur):
                cur = cur[idx]
            else:
                return None
        elif isinstance(cur, dict) and tok in cur:
            cur = cur[tok]
        else:
            return None
    return cur


def _caption_label(card, case=None):
    fields = card.get("fields") if isinstance(card.get("fields"), dict) else {}
    for key in ("label", "caption_label", "name"):
        val = str(fields.get(key) or "").strip()
        if re.match(r"(?i)^(?:Figure|Fig\.?|Table|图|表)\s*S?\d+$", val):
            return re.sub(r"(?i)^Fig\.?$", "Figure", val)
    raw = str(card.get("raw") or "")
    m = re.match(r"(?i)^\s*(Figure|Fig\.?|Table|图|表)\s*S?(\d+)\s*[.:：]?", raw)
    if m:
        word = re.sub(r"(?i)^Fig\.?$", "Figure", m.group(1))
        return "%s %s" % (word, m.group(2))
    path = str((card.get("locator") or {}).get("json_path") or "")
    if case is not None and path:
        parent = re.sub(r"\.(?:caption|raw|text)$", "", path)
        obj = _lookup_json_path(case, parent)
        if isinstance(obj, dict):
            val = str(obj.get("label") or obj.get("name") or "").strip()
            if re.match(r"(?i)^(?:Figure|Fig\.?|Table|图|表)\s*S?\d+$", val):
                return re.sub(r"(?i)^Fig\.?$", "Figure", val)
    m = re.search(r"figures?\[(\d+)\]", path)
    if m:
        return "Figure %d" % (int(m.group(1)) + 1)
    m = re.search(r"tables?\[(\d+)\]", path)
    if m:
        return "Table %d" % (int(m.group(1)) + 1)
    return None


def _auto_sentences(raw, card_id, ref_cards, lang, prefix=""):
    out = []
    text = str(raw or "").strip()
    for idx, (a, b) in enumerate(pd_extract.split_sentences(text)):
        sent = text[a:b].strip()
        if not sent:
            continue
        if idx == 0 and prefix:
            sent = prefix + " " + sent
        keys = _auto_citations(sent, ref_cards)
        tail = ""
        m = re.search(r"([.!?。！？])\s*$", sent)
        if m:
            tail = m.group(1)
            sent = sent[:m.start()].rstrip()
        else:
            tail = "."
        marks = ""
        if keys:
            marks += " [@%s]" % "; @".join(keys)
        marks += " [%s]" % card_id
        out.append("%s%s%s" % (sent, marks, tail))
    if not out and text:
        out.append("%s [%s]." % (text.rstrip("."), card_id))
    return out


def _auto_safe(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


_AUTO_LIMIT_CUES = (
    "not recorded", "not available", "no error", "unrecorded", "not documented",
    "run once", "single run", "only once", "not measured", "was not", "were not",
    "cannot be", "no estimate", "未记录", "未提供", "没有记录", "未测", "仅有", "无法",
    "未给出", "缺失",
    "limitation", "caveat", "only one", "one trial", "single trial", "single experiment",
    "one experiment", "single batch", "only two", "single site", "one site", "one season",
    "small sample", "limited ", "not validated", "not tested", "not verified",
    "further studies", "further research", "future work", "future studies",
    "should be validated", "should be interpreted", "仅一次", "仅有一", "仅一个", "单次",
    "单一", "未验证", "有待", "后续研究", "未来工作", "局限性", "局限",
)
_AUTO_METHOD_STRONG = (
    "was amended", "were amended", "was measured", "were measured", "was collected",
    "were collected", "was prepared", "were prepared", "was produced", "were produced",
    "was incubated", "were incubated", "was determined", "were determined",
    "each treatment", "per treatment", "per plot", "samples were", "sample was",
    "pots were", "plots were", "was performed", "were performed", "assays were",
    "assay was", "we surveyed", "we measured", "we collected", "we prepared",
    "each plot", "each pot", "each replicate", "each sample", "each batch",
    "received", "was applied", "were applied", "was added", "were added",
    "amended with", "was conducted", "were conducted", "was carried out",
    "were carried out", "was synthesized", "were synthesized", "was synthesised",
    "were synthesised", "synthesized at", "synthesised at", "was grown", "were grown",
    "was planted", "were planted", "was sampled", "were sampled", "collected from",
    "sampled at", "sieved", "randomized block", "block design", "replicates were",
    "were extracted", "was extracted", "measured using", "determined using",
    "analyzed by", "analysed by", "cultured at", "fermented at",
    "we grew", "we planted", "we applied", "we incubated", "we randomized", "we assigned",
    "grown at", "grown in", "maintained at", "conducted in", "conducted at",
    "performed in", "performed at", "was set up", "were set up", "were assigned",
    "was assigned", "were randomized", "was randomized", "were divided", "was divided",
    "in triplicate", "in duplicate", "采用", "培养", "测定", "制备", "设置", "每组", "样品",
    "实验方法", "合成", "施加", "施用", "接种", "采样", "过筛", "提取", "随机", "每个小区",
    "每个样",
)
_AUTO_METHOD_WEAK = (
    "replicate", "replicates", "protocol", "procedure", "randomized", "重复", "方法", "步骤",
)
_AUTO_RESULT_STRONG = (
    "increased", "decreased", "significant", "significantly", "compared with",
    "compared to", "higher than", "lower than", "reduced", "improved", "averaged",
    "提高", "降低", "显著", "相比", "增加了", "减少了", "升高", "下降", "高于", "低于",
)
_AUTO_DISCUSS_CUES = (
    "consistent with", "suggests", "suggest ", "indicates", "indicate ", "may ",
    "might ", "likely", "mechanism", "attributable", "explain", "表明", "提示",
    "一致", "机制", "可能",
)
_AUTO_LABEL_ONLY_RE = re.compile(
    r"(?i)^\s*(?:Figure|Fig\.?|Table|图|表)\s*S?\d+\s*[.。:：]?\s*$")
_AUTO_HEADING_RE = re.compile(r"#{1,6}\s+[^\n]+")


def _auto_terminal(text, zh):
    t = _auto_safe(text)
    m = re.search(r"([.!?。！？])\s*$", t)
    if m:
        return t[:m.start()].rstrip(), m.group(1)
    return t, ("。" if zh else ".")


def _auto_marked(text, cids, zh):
    body, tail = _auto_terminal(text, zh)
    body = body.rstrip(";；,， ")
    ids = [str(c) for c in cids if c]
    if not body or not ids:
        return ""
    if body[:1].islower():
        body = body[0].upper() + body[1:]
    return "%s [%s]%s" % (body, ",".join(ids), tail)


def _auto_plain(text, zh):
    body, tail = _auto_terminal(text, zh)
    if body[:1].islower():
        body = body[0].upper() + body[1:]
    return body + tail


def _auto_clean(text):
    t = str(text or "").strip()
    t = re.sub(r"^\s*(?:#{1,6}\s+|>\s+|[-*+•]\s+|\d+[.)]\s+)", "", t)
    return t.strip()


def _auto_clauses(text):
    parts = re.split(r";\s*|；\s*", str(text or ""))
    out = []
    for p in parts:
        p = _auto_clean(p).strip(" ,，;；")
        if p:
            out.append(p)
    return out


def _auto_sentence_section(sentence):
    low = _auto_safe(sentence).lower()
    if any(c in low for c in _AUTO_LIMIT_CUES):
        return "limitations"
    strong_method = any(c in low for c in _AUTO_METHOD_STRONG)
    if strong_method and not any(c in low for c in _AUTO_RESULT_STRONG):
        return "methods"
    if any(c in low for c in _AUTO_DISCUSS_CUES):
        return "discussion"
    if pd_extract.extract_numbers(sentence) or any(c in low for c in _AUTO_RESULT_STRONG):
        return "results"
    if any(c in low for c in _AUTO_METHOD_WEAK):
        return "methods"
    return "introduction"


def _auto_ref_topic(fields):
    title = _auto_safe((fields or {}).get("title")).strip(" .;")
    if not title:
        return ""
    if not re.search(r"\d", title):
        return title
    words = [w for w in re.split(r"\s+", title) if w and not re.search(r"\d", w)]
    out = " ".join(words).strip(" ,:;")
    return out if len(out) >= 8 else ""


def _auto_table_name(parent):
    p = str(parent or "")
    if p.startswith("file:"):
        return (p[5:].split(":")[0] or "table").strip()
    tail = [t for t in re.split(r"[.\]]+", p.strip("$.")) if t]
    return tail[-1] if tail else "table"


def _auto_row_pairs(card):
    row = card.get("row") if isinstance(card.get("row"), dict) else None
    if row:
        return [(str(k), "" if v is None else str(v)) for k, v in row.items()]
    pairs = []
    for part in str(card.get("raw") or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip()
            if k:
                pairs.append((k, v.strip()))
    return pairs


def _auto_render_table(cards):
    cols, rows = [], []
    for card in cards:
        pairs = _auto_row_pairs(card)
        if not pairs:
            return None, [], []
        for k, _v in pairs:
            if k not in cols:
                cols.append(k)
        rows.append((card, dict(pairs)))
    if len(cols) < 2:
        return None, [], []
    lines = ["| " + " | ".join("`%s`" % str(c).replace("_", " ").replace("|", "/")
                              for c in cols) + " |",
             "| " + " | ".join("---" for _ in cols) + " |"]
    for card, mapping in rows:
        vals = []
        for c in cols:
            v = mapping.get(c, "")
            vals.append(str(v).replace("|", "/").replace("\n", " "))
        vals[-1] = (vals[-1] + " [%s]" % card.get("id")).strip()
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines), cols, rows


def _auto_row_sentence(card, zh):
    pairs = _auto_row_pairs(card)
    if not pairs:
        return _auto_marked(card.get("raw") or "", [card.get("id")], zh)
    if zh:
        parts = ["%s 为 %s" % (k.replace("_", " "), v) for k, v in pairs]
        return _auto_marked("记录显示 " + "，".join(parts), [card.get("id")], zh)
    parts = ["%s %s" % (k.replace("_", " "), v) for k, v in pairs]
    return _auto_marked("The record lists " + ", ".join(parts), [card.get("id")], zh)


def _auto_title(case, notes, zh, cards_obj=None):
    title = _auto_safe(notes.get("title"))
    if title:
        return title
    if isinstance(case, dict):
        for key in ("paper_title", "manuscript_title", "article_title"):
            val = _auto_safe(case.get(key))
            if val:
                return val
        raw = _auto_safe(case.get("title"))
        if raw and len(raw) <= 120 and not re.search(
                r"(?i)\b(?:draft|drafting|write|writing|compose|manuscript|article|paper|report)\b|"
                r"撰写|起草|初稿|论文|写作|根据", raw):
            return raw
    for card in (cards_obj or {}).get("cards") or []:
        if not isinstance(card, dict) or card.get("kind") not in ("passage", "note"):
            continue
        m = re.search(r"(?im)^\s*(?:\*\*)?(?:title|题目|论文题目|标题)(?:\*\*)?\s*[:：]\s*(.+?)\s*$",
                      str(card.get("raw") or ""))
        if not m:
            continue
        cand = pd_io.norm_space(m.group(1)).strip("*_\"'“”")
        if 3 <= len(cand) <= 160 and not re.search(
                r"(?i)\b(?:draft|drafting|write|writing|compose)\b|撰写|起草|初稿|写作", cand):
            return cand
    return "论文初稿（标题待定）" if zh else "Draft manuscript (title to be confirmed)"


AUTO_FALLBACK_GAPS = {
    "abstract": ("write an abstract within the stated word limit", "摘要需在字数限制内人工撰写"),
    "introduction": ("background and research question are not stated in the provided materials",
                     "材料未说明研究背景与研究问题"),
    "methods": ("the provided materials do not describe the methods in enough detail",
                "材料未充分描述研究方法"),
    "results": ("no quantitative results were found in the provided materials",
                "材料中未找到可报告的定量结果"),
    "discussion": ("the provided materials do not include discussion or interpretation",
                   "材料未给出讨论与机制解释"),
    "conclusion": ("the provided materials do not contain a separate conclusion",
                   "材料未提供独立的结论陈述"),
    "limitations": ("the provided materials do not state limitations of the study",
                    "材料未说明研究局限"),
    "data_availability": ("no data availability statement is provided in the materials",
                          "材料未提供数据可得性声明"),
    "funding": ("no funding information is provided in the materials", "材料未提供资助信息"),
    "ethics": ("no ethics statement is provided in the materials", "材料未提供伦理声明"),
    "acknowledgements": ("no acknowledgements are provided in the materials", "材料未提供致谢信息"),
    "author_contributions": ("no author contributions are provided in the materials",
                             "材料未提供作者贡献信息"),
    "conflict_of_interest": ("no conflict of interest statement is provided in the materials",
                             "材料未提供利益冲突声明"),
}


def auto_fallback_gap(sec, zh):
    pair = AUTO_FALLBACK_GAPS.get(sec)
    if pair:
        return "[[GAP: %s]]" % (pair[1] if zh else pair[0])
    return "[[GAP: no material in the inputs supports this section]]"


_DRAFT_HEADING_LINE_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_DRAFT_CAPTION_START_RE = re.compile(r"(?i)^\s*(?:\*\*)?(?:Figure|Fig\.?|Table|图|表)\s*S?\d+\b")
_DRAFT_NUMERIC_CITE_RE = re.compile(r"\[(\d{1,3})\]")


def existing_draft_parts(cards_obj):
    """[(card_id, text), ...] when the materials contain a draft to revise, else []."""
    if not isinstance(cards_obj, dict):
        return []
    meta = cards_obj.get("existing_draft")
    if not isinstance(meta, dict):
        return []
    by_id = {c.get("id"): c for c in cards_obj.get("cards") or [] if isinstance(c, dict)}
    parts = []
    for cid in meta.get("card_ids") or []:
        card = by_id.get(cid)
        if not card:
            continue
        text = str(card.get("raw") or "").strip()
        if text:
            parts.append((cid, text))
    if not parts or sum(len(t) for _cid, t in parts) < 120:
        return []
    return parts


def _first_surname(authors):
    first = re.split(r"[;,]", str(authors or ""))[0].strip()
    for tok in first.split():
        t = tok.strip(".")
        if re.match(r"^[A-Z][A-Za-z'\-]+$", t):
            return t
    return ""


def _make_cite_converter(style, idx):
    """Turn inline citations already present in a draft into [@key] markers."""
    refs = idx["refs"]
    keys = list(refs.keys())
    if not keys:
        return None
    if style == "numeric":
        def conv(text):
            def rep(m):
                n = int(m.group(1))
                return "[@%s]" % keys[n - 1] if 1 <= n <= len(keys) else m.group(0)
            return _DRAFT_NUMERIC_CITE_RE.sub(rep, text)
        return conv
    known = []
    for key, card in refs.items():
        fields = card.get("fields") or {}
        surname = _first_surname(fields.get("authors"))
        year = str(fields.get("year") or "")[:4]
        if surname and re.match(r"^(?:19|20)\d{2}$", year):
            known.append((surname.lower(), year, key))
    if not known:
        return None
    pat = re.compile(r"[（(]\s*([A-Z][A-Za-z'\-]+)(?:\s+et\s+al\.?|\s*等|"
                     r"\s*(?:&|和|、|and)\s*[A-Z][A-Za-z'\-]+)?"
                     r"\s*[,，]\s*((?:19|20)\d{2})[a-z]?\s*[）)]")

    def conv_ay(text):
        def rep(m):
            sn, yr = m.group(1).lower(), m.group(2)
            for k_sn, k_yr, key in known:
                if k_sn == sn and k_yr == yr:
                    return "[@%s]" % key
            return m.group(0)
        return pat.sub(rep, text)
    return conv_ay


def _draft_attach(text, fallback_ids, idx_other):
    """Append an [E###] marker (before the terminal punctuation) to one draft sentence."""
    s = str(text or "").rstrip()
    if not s:
        return s
    ids = [i for i in list(fallback_ids)[:1] if i]
    toks = pd_extract.extract_numbers(pd_check.mask_excluded(s))
    for tok in toks:
        hits, _mism = pd_check.find_number_matches(tok["value"], tok["unit"], idx_other)
        for h in hits[:1]:
            if h["id"] not in ids and len(ids) < 3:
                ids.append(h["id"])
    if not ids:
        return text
    m = re.search(r"([.!?。！？])[\"'”’)\]]*$", s)
    if m:
        pos = m.start(1)
        return s[:pos].rstrip() + " [%s]" % ",".join(ids) + s[pos:]
    return s + " [%s]" % ",".join(ids)


def _mark_text(text, fallback_ids, conv, idx_other):
    spans = pd_extract.split_sentences(text)
    if not spans:
        return text
    parts, last = [], 0
    for a, b in spans:
        parts.append(text[last:a])
        seg = text[a:b]
        stripped = seg.rstrip()
        if stripped.strip():
            core = conv(stripped) if conv else stripped
            parts.append(_draft_attach(core, fallback_ids, idx_other))
            parts.append(seg[len(stripped):])
        else:
            parts.append(seg)
        last = b
    parts.append(text[last:])
    return "".join(parts)


def _mark_lines(block, fallback_ids, conv, idx_other):
    out, buf = [], []

    def flush():
        if not buf:
            return
        chunk = "\n".join(buf)
        buf.clear()
        if _DRAFT_CAPTION_START_RE.match(chunk.strip()):
            out.append(_draft_attach(chunk.strip(), fallback_ids, idx_other))
        else:
            out.append(_mark_text(chunk, fallback_ids, conv, idx_other).rstrip("\n"))

    for ln in block.split("\n"):
        if ln.lstrip().startswith("|"):
            flush()
            out.append(ln.rstrip())
        else:
            buf.append(ln)
    flush()
    return "\n".join(out)


def _mark_draft_body(text, fallback_ids, conv, idx_other):
    """Attach evidence markers (and normalise inline citations) without rewriting the draft."""
    norm = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    out, in_refs = [], False
    for block in re.split(r"\n\s*\n", norm):
        if not block.strip():
            continue
        lines = block.split("\n")
        head_lines, i = [], 0
        while i < len(lines) and _DRAFT_HEADING_LINE_RE.match(lines[i].lstrip()):
            head_lines.append(lines[i])
            i += 1
        head = "\n".join(head_lines)
        rest = "\n".join(lines[i:])
        if head_lines:
            m = _DRAFT_HEADING_LINE_RE.match(head_lines[-1].lstrip())
            canon = pd_io.canonical_sections(m.group(2))
            if "references" in canon:
                in_refs = True
            elif len(m.group(1)) <= 2:
                in_refs = False
        pieces = []
        if head:
            pieces.append(head)
        if rest.strip():
            if in_refs:
                pieces.append(rest.rstrip())
            else:
                pieces.append(_mark_lines(rest, fallback_ids, conv, idx_other))
        if pieces:
            out.append("\n".join(pieces))
    return "\n\n".join(out)


def _compose_existing_draft(case, cards_obj, notes, task_text, parts):
    constraints = pd_io.detect_constraints(task_text)
    for key, val in (notes.get("constraints") or {}).items():
        if val is not None:
            constraints[key] = val
    lang = constraints.get("language") or ("zh" if cjk_ratio(task_text) > 0.2 else "en")
    if not constraints.get("language") and cjk_ratio(str(notes.get("language") or "")) > 0.5:
        lang = "zh"
    zh = lang == "zh"
    required, _ = auto_required_sections(case, notes, task_text)
    joined = "\n\n".join(t for _cid, t in parts)
    parsed = pd_io.parse_markdown_sections(joined)
    if not parsed["sections"] and not parsed["title"]:
        return None
    idx = pd_check.index_cards(cards_obj)
    draft_ids = [cid for cid, _t in parts]
    draft_set = set(draft_ids)
    idx_other = {
        "by_id": {k: v for k, v in idx["by_id"].items() if k not in draft_set},
        "refs": idx["refs"],
        "nums": [c for c in idx["nums"] if c.get("id") not in draft_set],
        "all": [c for c in idx["all"] if c.get("id") not in draft_set],
    }
    has_refs_section = any("references" in (s.get("canonical") or [])
                           for s in parsed["sections"])
    body_text = "\n".join(s["text"] for s in parsed["sections"]
                          if "references" not in (s.get("canonical") or []))
    style = str(notes.get("cite_style") or constraints.get("cite_style") or "numeric").lower()
    if style == "auto":
        style = str(constraints.get("cite_style") or "numeric")
    if style not in ("numeric", "author-year"):
        style = "numeric"
    conv = None
    if not has_refs_section or style == "author-year":
        conv = _make_cite_converter(style, idx)
    else:
        seen = []
        for m in _DRAFT_NUMERIC_CITE_RE.finditer(body_text):
            n = int(m.group(1))
            if n not in seen:
                seen.append(n)
        keys = list(idx["refs"].keys())
        if seen and seen == list(range(1, len(seen) + 1)) and len(seen) <= len(keys):
            conv = _make_cite_converter("numeric", idx)
    marked = [_mark_draft_body(text, [cid], conv, idx_other) for cid, text in parts]
    body_md = "\n\n".join(m for m in marked if m.strip())
    cleaned = pd_io.parse_markdown_sections(body_md)
    if not cleaned["sections"] and not cleaned["title"]:
        return None
    items = [{"heading": s["heading"], "canonical": list(s.get("canonical") or []),
              "text": s["text"]} for s in cleaned["sections"]]
    covered = set()
    for s in items:
        covered.update(s["canonical"])
    missing = [k for k in required if k not in covered and k != "references"]
    if missing:
        by_id = {c.get("id"): c for c in cards_obj.get("cards") or [] if isinstance(c, dict)}
        draft_sources = {by_id[cid].get("source") for cid in draft_ids if cid in by_id}
        root = (cards_obj.get("existing_draft") or {}).get("source")
        if root:
            draft_sources.add(root)
        other_cards = dict(cards_obj)
        other_cards["cards"] = [c for c in cards_obj.get("cards") or []
                                if isinstance(c, dict) and c.get("id") not in draft_set
                                and c.get("source") not in draft_sources]
        scaffold = _compose_scaffold(case, other_cards, notes, task_text)
        sc = pd_io.parse_markdown_sections(scaffold)
        fallback = {}
        for sec in sc["sections"]:
            for key in sec.get("canonical") or []:
                fallback.setdefault(key, (sec["heading"], sec["text"]))

        def order_idx(canon):
            hits = [pd_io.CANONICAL_ORDER.index(k) for k in canon
                    if k in pd_io.CANONICAL_ORDER]
            return min(hits) if hits else 10 ** 6

        for key in missing:
            head, body = fallback.get(key, (None, None))
            if head is None:
                disp = SECTION_DISPLAY.get(key, (key.replace("_", " ").title(),
                                                  key.replace("_", " ").title()))
                head = disp[1] if zh else disp[0]
            if not body or not str(body).strip():
                body = auto_fallback_gap(key, zh)
            new = {"heading": head, "canonical": [key], "text": str(body).strip()}
            key_ord = pd_io.CANONICAL_ORDER.index(key) if key in pd_io.CANONICAL_ORDER else 10 ** 6
            pos = len(items)
            for i, it in enumerate(items):
                if order_idx(it["canonical"]) > key_ord:
                    pos = i
                    break
            items.insert(pos, new)
    title = cleaned["title"] or _auto_title(case, notes, zh, cards_obj)
    lines = ["# " + title, ""]
    if cleaned["preamble"].strip():
        lines.extend([cleaned["preamble"].strip(), ""])
    for it in items:
        lines.extend(["## " + it["heading"], "", (it["text"] or "").strip(), ""])
    return "\n".join(lines).rstrip("\n") + "\n"


def compose_auto_draft(case, cards_obj, notes=None, task_text=None):
    """Deterministic scaffold draft built from evidence cards (a starting point to rewrite)."""
    notes = notes if isinstance(notes, dict) else {}
    cards_obj = cards_obj if isinstance(cards_obj, dict) else {}
    parts = existing_draft_parts(cards_obj)
    if parts:
        if task_text is None:
            task_text = pd_io.collect_task_text(case)
        reused = _compose_existing_draft(case, cards_obj, notes, task_text, parts)
        if reused:
            return reused
    return _compose_scaffold(case, cards_obj, notes, task_text)


def _compose_scaffold(case, cards_obj, notes=None, task_text=None):
    notes = notes if isinstance(notes, dict) else {}
    cards_obj = cards_obj if isinstance(cards_obj, dict) else {}
    if task_text is None:
        task_text = pd_io.collect_task_text(case)
    constraints = pd_io.detect_constraints(task_text)
    for key, val in (notes.get("constraints") or {}).items():
        if val is not None:
            constraints[key] = val
    lang = constraints.get("language") or ("zh" if cjk_ratio(task_text) > 0.2 else "en")
    if not constraints.get("language") and cjk_ratio(str(notes.get("language") or "")) > 0.5:
        lang = "zh"
    zh = lang == "zh"
    required, _ = auto_required_sections(case, notes, task_text)
    if not required:
        required = ["abstract", "methods", "results", "discussion"]
    if "abstract" not in required:
        required = ["abstract"] + list(required)
    cards = cards_obj.get("cards") or []
    summary = cards_obj.get("summary") or {}
    refs = [c for c in cards if c.get("kind") == "reference"]
    caption_cards = [c for c in cards if c.get("kind") == "caption"]
    row_cards = [c for c in cards if c.get("kind") == "row"]
    text_cards = [c for c in cards if c.get("kind") in ("passage", "note")]
    section_keys = [s for s in required if s != "references"]
    buckets = {k: [] for k in section_keys}
    plain = {k: [] for k in section_keys}
    used_sources, seen, seen_raw = set(), set(), set()

    def route(sec):
        if sec in buckets:
            return sec
        if sec == "limitations" and "discussion" in buckets:
            return "discussion"
        if "results" in buckets:
            return "results"
        return section_keys[0] if section_keys else None

    def add(sec, entry, marked=None):
        if not entry:
            return
        buckets[sec].append(entry)
        if marked is not None:
            plain[sec].append(marked)

    # 1) prose passages and notes: split into clauses, classify each sentence
    for card in text_cards:
        raw = str(card.get("raw") or "").strip()
        if not raw or raw in seen_raw or _AUTO_LABEL_ONLY_RE.match(raw):
            continue
        if _AUTO_HEADING_RE.fullmatch(raw):
            continue
        seen_raw.add(raw)
        used_sources.add(card.get("source"))
        for a, b in pd_extract.split_sentences(raw):
            sent = raw[a:b].strip()
            if not sent:
                continue
            for clause in _auto_clauses(sent):
                key = _auto_safe(clause).lower()
                if not clause or key in seen:
                    continue
                seen.add(key)
                tgt = route(_auto_sentence_section(clause))
                marked = _auto_marked(clause, [card.get("id")], zh)
                if tgt and marked:
                    add(tgt, marked, marked)

    # 2) captions and tables (results material)
    caption_sources = [(c, str(c.get("raw") or ""), None) for c in caption_cards]
    table_rows = []
    for card in row_cards:
        pairs = _auto_row_pairs(card)
        keys = {k.lower() for k, _v in pairs}
        mapping = {k.lower(): v for k, v in pairs}
        if keys and keys <= {"label", "name", "caption", "text", "title"} and \
                ({"caption", "text", "title"} & keys):
            label = _auto_safe(mapping.get("label") or mapping.get("name"))
            body = _auto_safe(mapping.get("caption") or mapping.get("text") or mapping.get("title"))
            caption_sources.append((card, body, label))
        else:
            table_rows.append(card)
    caption_entries = []
    label_seen = set()
    for card, raw_in, label_in in caption_sources:
        used_sources.add(card.get("source"))
        raw = _auto_safe(raw_in)
        if not raw or _AUTO_LABEL_ONLY_RE.match(raw):
            continue
        label = None
        if label_in and re.match(r"(?i)^(?:Figure|Fig\.?|Table|图|表)\s*S?\d+$", label_in):
            label = re.sub(r"(?i)^Fig\.?$", "Figure", label_in)
        if not label:
            label = _caption_label(card, case)
        if not label:
            continue
        if label in label_seen:
            continue
        label_seen.add(label)
        body = re.sub(r"(?i)^\s*(?:Figure|Fig\.?|Table|图|表)\s*S?\d+\s*[.:：]?\s*", "", raw).strip()
        if not body:
            body = raw
        line = _auto_marked(label + ". " + body, [card.get("id")], zh)
        if line:
            kind = "table" if label.lower().startswith(("table", "表")) else "figure"
            caption_entries.append({"label": label, "kind": kind, "line": line,
                                    "card": card, "raw": raw})

    groups, gorder = {}, []
    for card in table_rows:
        parent = re.sub(r"\[[^\]]*\]$", "", str(card.get("source") or "")) or "table"
        if parent not in groups:
            groups[parent] = []
            gorder.append(parent)
        groups[parent].append(card)
    max_tbl = 0
    for entry in caption_entries:
        m = re.match(r"(?i)^(?:Table|表)\s*S?(\d+)$", entry["label"])
        if m:
            max_tbl = max(max_tbl, int(m.group(1)))
    tbl_ctr = [max_tbl + 1]

    def next_table_label():
        while True:
            n = tbl_ctr[0]
            tbl_ctr[0] += 1
            if zh:
                lbl = "表 %d" % n
            else:
                lbl = "Table %d" % n
            if lbl not in label_seen:
                return lbl, n

    table_blocks, table_caption_ids = [], set()
    table_caption_cards = [e for e in caption_entries if e["kind"] == "table"]
    for parent in gorder:
        cards_ = groups[parent]
        for card in cards_:
            used_sources.add(card.get("source"))
        markdown, cols, _rows = _auto_render_table(cards_)
        if not markdown:
            res_key = route("results")
            for card in cards_:
                sentence = _auto_row_sentence(card, zh)
                if res_key and sentence:
                    add(res_key, sentence, sentence)
            continue
        name = _auto_table_name(parent)
        pair = None
        for entry in table_caption_cards:
            if entry["label"] in table_caption_ids:
                continue
            blob = (entry["raw"] + " " + str(entry["card"].get("source") or "")).lower()
            if name and name.lower() not in ("row", "table", "data") and name.lower() in blob:
                pair = entry
                break
        if pair is None and len(gorder) == 1 and len(table_caption_cards) == 1 \
                and not table_caption_ids:
            pair = table_caption_cards[0]
        ids = [c.get("id") for c in cards_]
        if pair is not None:
            table_caption_ids.add(pair["label"])
            label, line = pair["label"], pair["line"]
        else:
            label, _n = next_table_label()
            if zh:
                text_ = "记录值（%s）" % name
            else:
                text_ = "Values recorded for %s" % str(name).replace("_", " ")
            line = _auto_marked(label + ". " + text_, ids, zh)
            if not line:
                line = _auto_plain(label + ". " + text_, zh)
        label_seen.add(label)
        table_blocks.append({"label": label, "line": line, "markdown": markdown, "ids": ids})

    figure_entries = [e for e in caption_entries
                      if e["kind"] != "table" or e["label"] not in table_caption_ids]
    results_extra = []
    labels_all = []
    for entry in figure_entries + table_blocks:
        if entry["label"] not in labels_all:
            labels_all.append(entry["label"])
    if labels_all and "results" in buckets:
        joined = ("、" if zh else ", ").join(labels_all)
        lead = ("材料提供以下图表：" if zh else "The provided materials include these plotted or tabulated summaries: ") + joined
        results_extra.append(_auto_plain(lead, zh))
    for entry in figure_entries:
        results_extra.append(entry["line"])
    for block in table_blocks:
        results_extra.append(block["line"])
        results_extra.append("")
        results_extra.extend(block["markdown"].split("\n"))
        results_extra.append("")

    # 4) reference metadata sentences: introduction (or discussion when no introduction)
    intro_key = "introduction" if "introduction" in buckets else (
        "discussion" if "discussion" in buckets else None)
    used_ref_keys = set()
    if intro_key and refs:
        for card in refs:
            fields = card.get("fields") if isinstance(card.get("fields"), dict) else {}
            key = str(card.get("ref_key") or "")
            if not key:
                continue
            topic = _auto_ref_topic(fields)
            if topic:
                sent = ("已有研究涉及“%s” [@%s]。" % (topic, key)) if zh else \
                    ('Previous work has examined "%s" [@%s].' % (topic, key))
            else:
                who = _auto_safe(author_label(fields)) if fields else ""
                if not who or who == "Anon." or re.search(r"\d", who):
                    continue
                sent = ("%s 的相关工作见 [@%s]。" % (who, key)) if zh else \
                    ("Related prior work by %s [@%s]." % (who, key))
            buckets[intro_key].append(sent)
            used_ref_keys.add(key)
    if "introduction" in buckets and not plain.get("introduction"):
        gap = ("[[GAP: 材料未说明研究问题、研究缺口与研究动机]]" if zh else
               "[[GAP: the research question, gap being addressed and study rationale are not stated in the provided materials]]")
        buckets["introduction"].append(gap)

    # 5) discussion: only explicitly relevant prior work (token overlap with results)
    if "discussion" in buckets:
        result_blob = " ".join(plain.get("results") or [])
        rtoks = _auto_tokens(result_blob)
        matched = []
        if rtoks and refs:
            for card in refs:
                key = str(card.get("ref_key") or "")
                fields = card.get("fields") if isinstance(card.get("fields"), dict) else {}
                topic = _auto_ref_topic(fields)
                if not key or not topic or key in used_ref_keys:
                    continue
                score = len(rtoks & _auto_tokens(topic))
                if score >= 2:
                    matched.append((score, key, topic))
        matched.sort(key=lambda x: (-x[0], x[1]))
        for _score, key, topic in matched[:3]:
            if zh:
                sent = "上述观察可结合“%s”的相关研究加以讨论 [@%s]。" % (topic, key)
            else:
                sent = ('The observations above can be discussed alongside related work on "%s" [@%s].'
                        % (topic, key))
            buckets["discussion"].append(sent)
            used_ref_keys.add(key)
        if not plain.get("discussion"):
            gap = ("[[GAP: 材料未给出机制解释及与已有研究的具体比较]]" if zh else
                   "[[GAP: mechanistic interpretation and comparison with prior findings are not stated in the provided materials]]")
            buckets["discussion"].append(gap)

    # 6) limitations: conflicts, input warnings, incomplete bibliography
    if "limitations" in buckets:
        for conf in summary.get("material_conflicts") or []:
            ids = [str(c) for c in (conf.get("cards") or []) if c]
            details = conf.get("details") or []
            raws = [_auto_safe(d.get("raw") or "") for d in details if isinstance(d, dict)]
            raws = [r for r in raws if r] or [str(v) for v in (conf.get("values") or [])]
            if len(raws) < 2 or not ids:
                continue
            if zh:
                text_ = "材料对同一语境给出冲突数值 %s 与 %s" % (raws[0], raws[1])
                gap = "[[GAP: 请确认应采用哪个数值]]"
            else:
                text_ = "The materials report conflicting values %s versus %s for the same context" % (
                    raws[0], raws[1])
                gap = "[[GAP: confirm which value is correct]]"
            marked = _auto_marked(text_, ids, zh)
            if marked:
                buckets["limitations"].append(marked + " " + gap)
        for warn in (summary.get("warnings") or [])[:8]:
            w = _auto_safe(warn)[:160].replace("[", "(").replace("]", ")")
            if w:
                buckets["limitations"].append("[[GAP: input warning - %s]]" % w)
        missing_notes = []
        for card in refs:
            miss = card.get("missing_fields") or []
            if miss:
                key = str(card.get("ref_key") or "ref")
                missing_notes.append("%s lacks %s" % (key, "/".join(str(x) for x in miss)))
        if missing_notes:
            buckets["limitations"].append("[[GAP: bibliography entries incomplete (%s)]]" % (
                "; ".join(missing_notes[:6]).replace("[", "(").replace("]", ")")))
    elif refs:
        missing_notes = []
        for card in refs:
            miss = card.get("missing_fields") or []
            if miss:
                missing_notes.append("%s lacks %s" % (str(card.get("ref_key") or "ref"),
                                                      "/".join(str(x) for x in miss)))
        if missing_notes and "discussion" in buckets:
            buckets["discussion"].append("[[GAP: bibliography entries incomplete (%s)]]" % (
                "; ".join(missing_notes[:6]).replace("[", "(").replace("]", ")")))

    if results_extra and "results" in buckets:
        buckets["results"].extend(results_extra)

    # 6b) leftover numeric cards whose source sentence was not used anywhere
    res_key = route("results")
    if res_key:
        orphans, order = {}, []
        for card in cards:
            if card.get("value") is None or card.get("source") in used_sources:
                continue
            if card.get("kind") not in ("number", "stat"):
                continue
            src = card.get("source") or ""
            if src not in orphans:
                orphans[src] = []
                order.append(src)
            orphans[src].append(card)
        for src in order:
            group = orphans[src]
            raws = []
            for card in group:
                raw = _auto_safe(card.get("raw"))
                if raw and raw not in raws:
                    raws.append(raw)
            if not raws:
                continue
            head = "记录数值：" if zh else "Reported values: "
            sep = "，" if zh else ", "
            marked = _auto_marked(head + sep.join(raws), [c.get("id") for c in group], zh)
            if marked:
                add(res_key, marked, marked)

    # 7) abstract: first supported result sentences within any stated word limit
    if "abstract" in buckets:
        limit = constraints.get("abstract_word_limit")
        abs_lines = []
        for sent in (plain.get("results") or []):
            cand = abs_lines + [sent]
            try:
                if limit is not None and pd_io.count_words("\n".join(cand)) > int(limit):
                    continue
            except (TypeError, ValueError):
                pass
            abs_lines = cand
            if len(abs_lines) >= 3:
                break
        if abs_lines:
            buckets["abstract"] = abs_lines
        elif not buckets["abstract"]:
            buckets["abstract"] = ["[[GAP: 材料未提供可写入摘要的结果，摘要需在字数限制内人工撰写]]" if zh
                                   else "[[GAP: no result sentence fits the abstract word limit; write the abstract manually]]"]

    cap = 40
    for sec in list(buckets):
        entries = [e for e in buckets[sec] if str(e).strip()]
        if len(entries) > cap:
            rest = len(entries) - cap
            entries = entries[:cap] + [
                "[[GAP: %d further material sentences were not incorporated; expand before submission]]" % rest]
        if not entries:
            entries = [auto_fallback_gap(sec, zh)]
        buckets[sec] = entries

    title = _auto_title(case, notes, zh, cards_obj)
    order = [s for s in pd_io.CANONICAL_ORDER if s in buckets] + \
            [s for s in buckets if s not in pd_io.CANONICAL_ORDER]
    lines = ["# " + title, ""]
    for sec in order:
        head = SECTION_DISPLAY.get(sec, (sec.title(), sec))
        lines.extend(["## " + (head[1] if zh else head[0]), ""])
        lines.extend(buckets.get(sec) or [])
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def _diff_units(text):
    units = []
    for block in re.split(r"\n\s*\n", str(text or "").replace("\r\n", "\n").replace("\r", "\n")):
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            units.extend(line.strip() for line in block.split("\n") if line.strip())
            continue
        for a, b in pd_extract.split_sentences(block):
            seg = block[a:b].strip()
            if seg:
                units.append(seg)
    return units


def diff_texts(base_text, revised_text, max_edits=400):
    """Deterministic sentence-level diff between a base and a revised draft."""
    import difflib
    a = _diff_units(base_text)
    b = _diff_units(revised_text)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    edits = []
    stats = {"added": 0, "removed": 0, "changed": 0, "unchanged": 0}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            stats["unchanged"] += i2 - i1
            continue
        if tag == "insert":
            for unit in b[j1:j2]:
                edits.append({"type": "added", "after": unit})
                stats["added"] += 1
            continue
        if tag == "delete":
            for unit in a[i1:i2]:
                edits.append({"type": "removed", "before": unit})
                stats["removed"] += 1
            continue
        n = min(i2 - i1, j2 - j1)
        for k in range(n):
            edits.append({"type": "changed", "before": a[i1 + k], "after": b[j1 + k]})
            stats["changed"] += 1
        for unit in a[i1 + n:i2]:
            edits.append({"type": "removed", "before": unit})
            stats["removed"] += 1
        for unit in b[j1 + n:j2]:
            edits.append({"type": "added", "after": unit})
            stats["added"] += 1
    return {"generated_by": "writing-draft/paperdraft", "summary": stats,
            "edits_total": len(edits), "edits": edits[:max_edits]}


def revision_track(base_text, revised_text):
    track = diff_texts(base_text, revised_text)
    track["base_units"] = len(_diff_units(base_text))
    track["revised_units"] = len(_diff_units(revised_text))
    return track
