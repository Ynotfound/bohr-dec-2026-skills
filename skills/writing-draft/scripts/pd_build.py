"""Compile an evidence-mapped draft into a clean manuscript and result.json."""
from __future__ import annotations
import re
from pathlib import Path
import pd_io
import pd_extract
import pd_check

EV_MARK_RE = re.compile(r"\[(E\d{1,4}(?:\s*[,;]\s*E\d{1,4})*)\]")
CITE_MARK_RE = re.compile(r"\[(@[^\]\[]+)\]")
GAP_MARK_RE = re.compile(r"\[\[\s*GAP\b\s*:?\s*([^\[\]]*?)\s*\]\]")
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
        for rx, kind in ((EV_MARK_RE, "ev"), (CITE_MARK_RE, "cite"), (GAP_MARK_RE, "gap")):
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
                ids = [canonical_ev_id(x.strip()) for x in re.split(r"[,;]", m.group(1)) if x.strip()]
                events.append({"pos": pos, "kind": "ev", "ids": ids})
                state["markers"] += len(ids)
                cursor = e
                if rest.startswith(" ") and clean_parts[-1].endswith(" "):
                    cursor = e + 1
            elif kind == "cite":
                keys = [k.strip().lstrip("@") for k in re.split(r"[;,]", m.group(1)) if k.strip().lstrip("@")]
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


def auto_map(name, ctx):
    n = _norm_field(name)
    toks = set(n.split("_"))
    has = lambda *words: any(w in n for w in words)
    has_word = lambda *words: bool(toks & set(words))
    if ("case" in n and "id" in n) or n in ("caseid", "id"):
        return ctx["case_id"], "case_id"
    if n in ("title", "paper_title", "manuscript_title") or n.endswith("_title"):
        return ctx["title"], "title"
    if has("abstract") and "graphical" not in n:
        return ctx["abstract_text"], "abstract"
    if has("keyword"):
        return (ctx["keywords"], "keywords") if ctx.get("keywords") else (None, "")
    if has("translat", "bilingual"):
        return ctx.get("translation"), "translation"
    if has("word_count", "wordcount") or ("word" in n and "count" in n):
        return ctx.get("word_count"), "word_count"
    if has("review_comment", "review_note", "critique", "reviewer"):
        return ctx.get("review_notes"), "review_notes"
    if has("manuscript", "draft", "paper", "article", "document", "revised", "final_text"):
        if has_word("status", "state") or has("count", "check", "review", "issue", "gap"):
            pass
        elif has("path", "file"):
            return "manuscript.md", "manuscript_path"
        elif has("section"):
            return ctx["sections_list"], "sections"
        else:
            return ctx["manuscript_text"], "manuscript"
    if has("section", "coverage", "outline"):
        return ctx["sections_list"], "sections"
    if has("reference", "bibliograph"):
        if has("check", "status", "audit", "issue", "problem", "missing", "error"):
            return ctx["checks"], "checks"
        return ctx["references_cited"], "references"
    if has("citation"):
        return ctx["citations_map"], "citations"
    if has("evidence", "provenance", "source_map", "fact", "claim", "trace", "mapping"):
        return ctx["evidence_map"], "evidence_map"
    if has("gap", "open_question", "not_supported", "caveat", "unsupported", "missing"):
        return ctx["gaps"], "gaps"
    if has("limitation"):
        if "limitations" in ctx.get("section_text", {}):
            return ctx["section_text"]["limitations"], "section:limitations"
        return ctx["gaps"], "gaps"
    if has("human", "review", "todo", "pending", "confirm", "question"):
        return ctx["needs_human_review"], "needs_human_review"
    if has("uncertain", "confidence"):
        return ctx["uncertainty"], "uncertainty"
    if has("change", "revision", "diff", "log", "edit"):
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
    n = _norm_field(name)
    has = lambda *words: any(w in n for w in words)
    if ("case" in n and "id" in n) or n in ("caseid", "id"):
        return "@case_id"
    if n in ("title", "paper_title", "manuscript_title") or n.endswith("_title"):
        return "@title"
    if has("abstract") and "graphical" not in n:
        return "@abstract"
    if has("keyword"):
        return "@keywords"
    if has("translat", "bilingual"):
        return "@translation"
    if has("manuscript", "draft", "paper", "article", "document", "revised", "final_text"):
        return "@manuscript" if not has("section") else "@sections"
    if has("section", "coverage", "outline"):
        return "@sections"
    if has("reference", "bibliograph"):
        return "@checks" if has("check", "status", "audit", "missing", "issue") else "@references"
    if has("citation"):
        return "@citations"
    if has("evidence", "provenance", "source_map", "fact", "claim", "trace", "mapping"):
        return "@evidence_map"
    if has("gap", "missing", "limitation", "open_question", "caveat"):
        return "@gaps"
    if has("human", "review", "todo", "pending", "confirm", "question"):
        return "@needs_human_review"
    if has("uncertain", "confidence"):
        return "@uncertainty"
    if has("change", "revision", "diff", "log", "edit"):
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


def auto_required_sections(case, notes):
    if isinstance(notes.get("sections_required"), list):
        out = []
        for raw in notes["sections_required"]:
            hits = pd_io.canonical_sections(str(raw))
            key = hits[0] if hits else str(raw).strip().lower()
            if key and key not in out:
                out.append(key)
        return out, "notes"
    detected = pd_io.detect_required_sections(pd_io.collect_task_text(case))
    return detected, ("task_text" if detected else "none_detected")


def _claim_numbers(claim_text, idx, cite_style):
    out = []
    masked = pd_check.mask_excluded(claim_text, cite_style)
    for tok in pd_extract.extract_numbers(masked):
        hits, _ = pd_check.find_number_matches(tok["value"], tok["unit"], idx)
        out.append({"raw": tok["raw"], "value": tok["value"], "unit": tok["unit"],
                    "cards": [h["id"] for h in hits[:3]]})
    return out


def compile_draft(case, cards_obj, draft_text, notes=None, draft_name="draft.md"):
    notes = notes or {}
    idx = pd_check.index_cards(cards_obj)
    parsed = pd_io.parse_markdown_sections(draft_text)
    cite_style = str(notes.get("cite_style") or "numeric").lower()
    if cite_style not in ("numeric", "author-year"):
        cite_style = "numeric"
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
    has_refs_section = any("references" in s["canonical"] for s in sections_clean)
    if cited_keys and not has_refs_section:
        ref_heading = "参考文献" if cjk_ratio(draft_text) > 0.15 else "References"
        lines = [format_reference(idx["refs"][k], cit_state["numbers"].get(k) if cite_style == "numeric" else None)
                 for k in cited_keys]
        sections_clean.append({"heading": ref_heading, "canonical": ["references"], "text": "\n".join(lines)})

    required, required_source = auto_required_sections(case, notes)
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

    report = pd_check.run_all(cards_obj, sections_clean, all_claims, required,
                              cite_style=cite_style, cited_keys=cited_keys,
                              ignore_abbr=notes.get("ignore_abbreviations"), gaps=gaps)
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
    if notes.get("keywords") and "keywords" not in section_text:
        section_text["keywords"] = notes["keywords"]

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
    citations_map = [{"key": k, "number": cit_state["numbers"].get(k) if cite_style == "numeric" else None,
                      "label": author_label(idx["refs"][k].get("fields") or {})} for k in cited_keys]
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
    if required_source == "none_detected":
        uncertainty.append("required sections were not detected from task wording; none enforced "
                           "(set sections_required in notes.json to enforce a template)")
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
    word_count = len(re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*", manuscript_text)) + \
        len(re.findall(r"[\u4e00-\u9fff]", manuscript_text))
    ctx = {
        "manuscript_text": manuscript_text, "abstract_text": abstract_text,
        "sections_list": [s["heading"] for s in sections_clean],
        "references_cited": refs_cited, "citations_map": citations_map,
        "evidence_map": compact_map, "checks": checks_obj, "gaps": gaps,
        "gaps_text": [g["text"] for g in gaps],
        "status": status, "sources": sources_obj, "uncertainty": uncertainty,
        "needs_human_review": needs_review,
        "changes": changes,
        "title": title, "case_id": pd_io.find_case_id(case),
        "keywords": notes.get("keywords"),
        "translation": notes.get("translation"),
        "review_notes": notes.get("review_notes"),
        "section_text": section_text,
        "word_count": word_count,
        "all_references": [format_reference(c, (i + 1) if cite_style == "numeric" else None)
                           for i, (k, c) in enumerate(idx["refs"].items())],
    }
    result = {
        "case_id": ctx["case_id"],
        "status": status,
        "title": title,
        "deliverables": {"manuscript": "manuscript.md", "evidence_map": "evidence_map.json",
                         "check_report": "check_report.json"},
        "sections": [{"heading": s["heading"], "canonical": s["canonical"],
                      "characters": len(s["text"])} for s in sections_clean],
        "evidence_map": compact_map,
        "sources": sources_obj,
        "checks": checks_obj,
        "gaps": gaps,
        "uncertainty": uncertainty,
        "needs_human_review": needs_review,
        "changes": changes,
        "contract_fill": {},
    }
    tokens = {"@" + k: v for k, v in ctx.items() if v is not None}
    for sk, sv in section_text.items():
        if sv is not None:
            tokens["@section:" + sk] = sv
    aliases = {
        "@manuscript": "manuscript_text", "@abstract": "abstract_text",
        "@sections": "sections_list", "@references": "references_cited",
        "@cited_references": "references_cited", "@fact_source_map": "evidence_map",
        "@open_questions": "gaps", "@gaps_text": "gaps_text",
        "@human_review": "needs_human_review", "@all_references": "all_references",
        "@keywords": "keywords", "@translation": "translation",
        "@review_notes": "review_notes", "@word_count": "word_count",
    }
    for alias, key in aliases.items():
        if ctx.get(key) is not None:
            tokens[alias] = ctx[key]
    values = notes.get("contract_values") or {}
    fields = list(pd_io.contract_fields(case))
    known = {f["field"] for f in fields}
    for name in values:
        if name not in known:
            fields.append({"field": str(name), "required": True, "description": ""})
    fill = {}
    for fld in fields:
        name = fld["field"]
        if name in values:
            val = resolve_token(values[name], tokens)
            src = "notes"
        else:
            val, rule = auto_map(name, ctx)
            src = ("auto:" + rule) if rule else "missing"
        if val is None:
            fill[name] = {"source": "missing", "required": fld["required"],
                          "description": (fld.get("description") or "")[:200]}
            pd_io.set_path(result, name, None)
            if fld["required"]:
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


def build_brief(case, cards_obj, max_numbers=120, max_passages=60):
    """Compact writer brief: contract fields, sections, numbers, passages, refs, conflicts."""
    idx = pd_check.index_cards(cards_obj)
    summary = cards_obj.get("summary") or {}
    fields = pd_io.contract_fields(case)
    task_text = pd_io.collect_task_text(case)
    required = pd_io.detect_required_sections(task_text)
    lines = ["# Writing brief (%s)" % (pd_io.find_case_id(case) or "no case_id"), ""]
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
    lines.append("## Compose /app/work/draft.md")
    lines.append("- Start with `# Title`, then `## Section` headings for every required section.")
    lines.append("- Mark sentences that use numbers/passages with `[E###]`, citations with `[@key]`,")
    lines.append("  unresolved or conflicting content with `[[GAP: reason]]`. Never invent numbers or refs.")
    lines.append("- Then run: build -> check; fix high findings; verify for byte-identical rebuild.")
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
