"""slides-paper: constraint resolution, extractive condensation and page-level outline planning.

Pure standard library, offline and deterministic. Bullets and claims are extractive: every
number and unit on a page comes verbatim from the quoted source sentence.
"""
import re

from sp_extract import canonical_label, display_units, has_cjk, numeric_set, numeric_tokens

OUTLINE_SCHEMA = "slides-paper.outline/1"
EVIDENCE_SCHEMA = "slides-paper.evidence-map/1"
VERSION = "slides-paper/1.0.0"

DEFAULT_DENSITY = {"max_title_units": 68, "max_claim_units": 150, "max_bullet_units": 92,
                   "max_bullets": 4, "notes_min_chars": 30, "notes_max_trigram_dup": 0.30}

DEFAULT_PLACEHOLDERS = {
    "title": {"x": 609600, "y": 420000, "w": 10972800, "h": 860000, "size_pt": 30, "min_pt": 20, "bold": True, "color": "1F3864"},
    "body": {"x": 609600, "y": 1420000, "w": 6900000, "h": 4600000, "size_pt": 16, "min_pt": 11, "bold": False, "color": "222222"},
    "evidence": {"x": 7800000, "y": 1420000, "w": 3700000, "h": 4600000, "size_pt": 11, "min_pt": 9, "bold": False, "color": "333333"},
    "footer": {"x": 609600, "y": 6360000, "w": 9000000, "h": 300000, "size_pt": 10, "min_pt": 8, "bold": False, "color": "777777"},
    "pagenum": {"x": 10800000, "y": 6360000, "w": 780000, "h": 300000, "size_pt": 10, "min_pt": 8, "bold": False, "color": "777777"},
}
SAFE_FONTS = ("Arial", "Calibri", "Times New Roman", "Georgia", "Cambria", "Verdana", "Tahoma", "Segoe UI",
              "SimSun", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "PingFang SC")
KIND_LABELS = {"title": ("\u6807\u9898", "Title"), "problem": ("\u80cc\u666f\u4e0e\u95ee\u9898", "Problem"),
               "gap": ("\u7814\u7a76\u7a7a\u767d", "Gap"), "method": ("\u65b9\u6cd5", "Method"),
               "evidence": ("\u5173\u952e\u8bc1\u636e", "Evidence"), "text_evidence": ("\u7ed3\u679c\u8981\u70b9", "Result point"),
               "limitations": ("\u5c40\u9650", "Limitations"), "conclusion": ("\u7ed3\u8bba", "Conclusion"),
               "backup": ("\u5907\u4efd", "Backup")}
SECTION_LABELS = {"abstract": ("\u6458\u8981", "abstract"), "introduction": ("\u5f15\u8a00", "introduction"),
                  "methods": ("\u65b9\u6cd5", "methods"), "results": ("\u7ed3\u679c", "results"),
                  "discussion": ("\u8ba8\u8bba", "discussion"), "limitations": ("\u5c40\u9650", "limitations"),
                  "conclusion": ("\u7ed3\u8bba", "conclusion"), "other": ("\u6b63\u6587", "body"),
                  "front": ("\u9996\u9875", "front"), "figures": ("\u56fe\u8868", "figures"),
                  "references": ("\u53c2\u8003\u6587\u732e", "references")}


def _num(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _txt(v, default=""):
    return v.strip() if isinstance(v, str) and v.strip() else default


def resolve_template(template, source_kind="default", source_path="", source_sha256=""):
    spec = template if isinstance(template, dict) else {}
    req = spec.get("required_placeholders")
    required = [str(x) for x in req] if isinstance(req, list) and req else ["title", "body", "footer"]
    gaps = []
    given = spec.get("placeholders") if isinstance(spec.get("placeholders"), dict) else {}
    for name in required:
        if name not in given:
            gaps.append({"code": "placeholder_missing", "slot": name})
    ph = {}
    for name, default_box in DEFAULT_PLACEHOLDERS.items():
        box = dict(default_box)
        if isinstance(given.get(name), dict):
            box.update({k: v for k, v in given[name].items() if v is not None})
        ph[name] = box
    for name, gbox in given.items():
        if name not in ph and isinstance(gbox, dict):
            box = dict(DEFAULT_PLACEHOLDERS["body"])
            box.update(gbox)
            ph[name] = box
    fonts = {"title": "Georgia", "body": "Arial", "latin": "Arial", "ea": "Microsoft YaHei"}
    if isinstance(spec.get("fonts"), dict):
        for k, v in spec["fonts"].items():
            if isinstance(v, str) and v.strip():
                fonts[k] = v.strip()
    colors = {"accent": "1F3864", "text": "222222", "muted": "666666", "panel": "F2F4F8"}
    if isinstance(spec.get("colors"), dict):
        for k, v in spec["colors"].items():
            if isinstance(v, str) and re.fullmatch(r"[0-9A-Fa-f]{6}", v):
                colors[k] = v.upper()
    density = dict(DEFAULT_DENSITY)
    if isinstance(spec.get("density"), dict):
        for k, v in spec["density"].items():
            if k in density:
                try:
                    density[k] = int(v) if isinstance(density[k], int) else float(v)
                except (TypeError, ValueError):
                    pass
    width = spec.get("slide_width_emu") if isinstance(spec.get("slide_width_emu"), int) else 12192000
    height = spec.get("slide_height_emu") if isinstance(spec.get("slide_height_emu"), int) else 6858000
    risky = sorted({f for f in fonts.values() if f not in SAFE_FONTS})
    return {"name": _txt(spec.get("name"), "default-16x9"), "source_kind": source_kind, "source_path": source_path,
            "source_sha256": source_sha256, "slide_width_emu": int(width), "slide_height_emu": int(height),
            "placeholders": ph, "required_placeholders": required, "gaps": gaps, "fonts": fonts, "colors": colors,
            "density": density, "footer_format": _txt(spec.get("footer_format"), "{paper} | {page}/{total}"),
            "font_risky": risky, "font_substitution_risk": "high" if risky else "low",
            "description": _txt(spec.get("description"), "")}


def resolve_constraints(case, template, overrides=None):
    overrides = overrides or {}
    src = {}
    for key in ("constraints", "requirements", "spec", "brief"):
        if isinstance(case.get(key), dict):
            src = dict(case[key])
            break
    minutes = _num(overrides.get("minutes") or src.get("minutes") or src.get("duration_minutes") or
                   src.get("time_minutes") or src.get("duration"), 10.0)
    raw_max = overrides.get("max_slides") or src.get("max_slides") or src.get("slide_limit") or src.get("slide_count") or src.get("max_pages")
    try:
        max_slides = int(raw_max) if raw_max is not None and str(raw_max).strip() != "" else None
    except (TypeError, ValueError):
        max_slides = None
    audience = str(overrides.get("audience") or src.get("audience") or "academic peers")
    language = overrides.get("language") or src.get("language") or "auto"
    if language not in ("zh", "en"):
        language = "auto"
    density = dict(template["density"])
    budget = max_slides if max_slides is not None else max(5, min(16, int(round(minutes * 0.9)) + 1))
    if budget < 1:
        budget = 1
    return {"minutes": minutes, "max_slides": max_slides, "budget": budget, "audience": audience,
            "language": language, "density": density}


_CLAUSE_SPLIT = re.compile(r"[;\uff1b]|,\s+")


def clauses_of(text):
    out = []
    last = 0
    for m in _CLAUSE_SPLIT.finditer(text):
        seg = text[last:m.start()]
        if seg.strip():
            s = last + (len(seg) - len(seg.lstrip()))
            e = last + len(seg.rstrip())
            out.append((s, e))
        last = m.end()
    seg = text[last:]
    if seg.strip():
        s = last + (len(seg) - len(seg.lstrip()))
        e = last + len(seg.rstrip())
        out.append((s, e))
    return out


def _trim_to_units(s, limit):
    if display_units(s) <= limit:
        return s, False
    cut = 0
    units = 0
    last_space = -1
    for i, ch in enumerate(s):
        w = 0 if ch.isspace() else (2 if ord(ch) >= 0x2E80 else 1)
        if units + w > max(1, limit - 1):
            break
        units += w
        cut = i + 1
        if ch.isspace():
            last_space = i
    if last_space > 0 and not has_cjk(s[:cut]):
        cut = last_space
    while 0 < cut < len(s) and s[cut].isdigit() and (s[cut - 1].isdigit() or s[cut - 1] in ".-±"):
        cut -= 1
    while cut > 0 and s[cut - 1] in ".-±":
        cut -= 1
    piece = s[:cut].rstrip(" ,;:\uff0c\uff1b\uff1a\u3001-")
    return piece, True


def condense(text, limit):
    """Extractive condensation: pick contiguous clauses <= limit display units.

    Numbers are weighted heavily so numeric claims survive whenever they fit.
    Returns (text, trimmed_bool).
    """
    raw = text.strip()
    if display_units(raw) <= limit:
        return raw, False
    cls = clauses_of(raw)
    if not cls:
        piece, _ = _trim_to_units(raw, limit)
        return piece + "\u2026", True
    nums = numeric_set(raw)
    best = None
    n = len(cls)
    for i in range(n):
        for j in range(i + 1, n + 1):
            w0, w1 = cls[i][0], cls[j - 1][1]
            window = raw[w0:w1].strip()
            pre = "\u2026" if i > 0 else ""
            suf = "\u2026" if j < n else ""
            full = pre + window + suf
            if display_units(full) > limit:
                if j == i + 1:
                    piece, _ = _trim_to_units(window, max(1, limit - len(pre) - len(suf) - 1))
                    full = pre + piece.rstrip(" ,;:\uff0c\uff1b\uff1a\u3001") + suf
                    if display_units(full) > limit:
                        full, _ = _trim_to_units(full, limit)
                    covered = len([t for t in nums if t in numeric_set(full)])
                    score = 100.0 * covered + display_units(full) * 0.01
                    if best is None or score > best[0]:
                        best = (score, full)
                continue
            covered = len([t for t in nums if t in numeric_set(window)])
            score = 100.0 * covered + display_units(window) * 0.01 - (0.5 if i > 0 else 0.0) - (0.5 if j < n else 0.0)
            if best is None or score > best[0]:
                best = (score, full)
    if best is None:
        piece, _ = _trim_to_units(raw, max(1, limit - 1))
        return piece + "\u2026", True
    return best[1], True


def shorten_title(title, limit):
    if display_units(title) <= limit:
        return title, False
    piece, _ = _trim_to_units(title, max(1, limit - 1))
    return piece + "\u2026", True


def label_for(key, inv, lang, panel=""):
    e = inv.get(key)
    if e:
        base = e["label_zh"] if lang == "zh" else e["label_en"]
    else:
        base = canonical_label(key, lang)
    return base + (panel or "")


def sec_label(section, lang):
    pair = SECTION_LABELS.get(section, (section, section))
    return pair[0] if lang == "zh" else pair[1]


def notes_trigram_dup(notes, page_text):
    def grams(s):
        s = re.sub(r"\s+", "", s.lower())
        s = re.sub(r"[^\w\u4e00-\u9fff]", "", s)
        return {s[i:i + 3] for i in range(max(0, len(s) - 2))}
    ng = grams(notes)
    if not ng:
        return 0.0
    pg = grams(page_text)
    return round(len(ng & pg) / len(ng), 3)


def page_text(page):
    parts = [page.get("title", ""), page.get("claim", "")]
    parts += [b.get("text", "") for b in page.get("bullets", []) if not b.get("meta")]
    return " ".join(parts)


def _fmt_minutes(m):
    return str(int(m)) if float(m).is_integer() else ("%.1f" % m)


def make_bullet(body, para_id, span, quote, evidence=None, meta=False, trimmed=False):
    return {"text": body, "source": None if meta else {"para_id": para_id, "span": span, "quote": quote},
            "evidence": evidence or [], "meta": meta, "trimmed": trimmed}


def bullet_from_span(para_id, span, quote, limit, evidence=None, trimmed=None):
    if trimmed is None:
        body, trimmed = condense(quote, limit)
    else:
        body = quote
    return make_bullet(body, para_id, span, quote, evidence, meta=False, trimmed=trimmed)


def ev_section(item, role="locator"):
    return {"type": "section", "section": item["section"], "para_id": item["para_id"], "span": item["span"],
            "quote": item["text"], "role": role, "kind": "text"}


def ev_figure(key, inv, role, panel, used_for):
    e = inv[key]
    entry = {"type": "figure" if e["type"] == "figure" else "table", "key": key,
             "label": e["label_en"], "label_zh": e["label_zh"], "kind": e["kind"], "panel": panel or "",
             "role": role, "caption_quote": e["caption_raw"], "caption_span": e["caption_span"],
             "caption_para": e["caption_para"], "used_for": list(used_for)}
    chosen = None
    for m in e.get("mentions", []):
        if panel and m.get("panel") == panel:
            chosen = m
            break
    if chosen is None:
        for m in e.get("mentions", []):
            if not m.get("panel") or m.get("panel") == panel:
                chosen = m
                break
    if chosen is None and e.get("mentions"):
        chosen = e["mentions"][0]
    if chosen:
        entry["mention_para"] = chosen["para_id"]
        entry["mention_span"] = chosen["sentence_span"]
        entry["mention_quote"] = chosen["quote"]
    return entry


def caption_sub_bullet(e, sub, limit, ev_keys):
    raw_block = e["caption_raw"]
    base = e["caption_span"][0]
    pos = raw_block.find(sub)
    if pos >= 0:
        s0 = base + pos
        s1 = s0 + len(sub)
        quote = raw_block[pos:pos + len(sub)]
        body, trimmed = condense(quote, limit)
        return make_bullet(body, e["caption_para"], [s0, s1], quote, ev_keys, trimmed=trimmed)
    body, trimmed = condense(e["caption"], limit)
    return make_bullet(body, e["caption_para"], e["caption_span"], raw_block, ev_keys, trimmed=trimmed)


def clause_bullets(item, limit, evidence=None, max_n=2, skip_if_full=True):
    raw = item["text"]
    body0, trimmed0 = condense(raw, limit)
    if skip_if_full and not trimmed0:
        return []
    out = []
    for c0, c1 in clauses_of(raw):
        clause = raw[c0:c1]
        if len(clause.strip()) < 12 or display_units(clause) < 24:
            continue
        cbody, ctrim = condense(clause, limit)
        if cbody in body0 and body0 == raw.strip():
            continue
        out.append(make_bullet(cbody, item["para_id"], [item["span"][0] + c0, item["span"][0] + c1], clause, evidence, trimmed=ctrim))
        if len(out) >= max_n:
            break
    return out


def assemble_notes(parts, lang):
    return parts["transition"] + "\n" + parts["explain"] + "\n" + parts["qa"]


def find_para_id(index, span):
    for p in index["paragraphs"]:
        if p["start"] <= span[0] and p["end"] >= span[1] - 1:
            return p["id"]
    return ""


def title_page(index, constraints, density, lang, page_id, changes):
    full = index.get("title") or ("Untitled paper" if lang == "en" else "\u672a\u547d\u540d\u8bba\u6587")
    title, shortened = shorten_title(full, density["max_title_units"])
    if shortened:
        changes.append({"code": "title_shortened", "page": page_id, "title_full": full})
    bullets = []
    if index.get("authors"):
        ab, atr = condense(index["authors"], density["max_bullet_units"])
        aid = find_para_id(index, index["authors_span"])
        bullets.append(make_bullet(ab, aid, index["authors_span"], index["authors_quote"], [], trimmed=atr))
    mins = _fmt_minutes(constraints["minutes"])
    if lang == "zh":
        sub = "\u6c47\u62a5\u5bf9\u8c61\uff1a%s\uff5c\u7ea6 %s \u5206\u949f\uff5c\u8ba1\u5212 %d \u9875" % (constraints["audience"], mins, constraints["budget"])
    else:
        sub = "Audience: %s | about %s min | planned %d slides" % (constraints["audience"], mins, constraints["budget"])
    bullets.append(make_bullet(sub, "", None, "", [], meta=True))
    ev = []
    if index.get("title_span"):
        ev.append({"type": "section", "section": "front", "para_id": find_para_id(index, index["title_span"]),
                   "span": index["title_span"], "quote": index["title_quote"], "role": "title", "kind": "text"})
    ml = index["mainline"]
    if lang == "zh":
        trans = "\u5f00\u573a\uff1a\u7528\u4e00\u53e5\u8bdd\u70b9\u51fa\u8bba\u6587\u8981\u89e3\u51b3\u7684\u95ee\u9898\uff0c\u5e76\u9884\u544a\u300c\u95ee\u9898-\u65b9\u6cd5-\u8bc1\u636e-\u9650\u5236-\u7ed3\u8bba\u300d\u7684\u8bb2\u89e3\u987a\u5e8f\u3002"
        explain = "\u6f14\u8bb2\u63d0\u793a\uff1a\u9996\u9875\u53ea\u7ed9\u51fa\u9898\u540d\u4e0e\u6765\u6e90\uff0c\u4e0d\u63d0\u524d\u7ed9\u7ed3\u8bba\uff1b\u5ba1\u7a3f/\u540c\u884c\u573a\u5408\u53ef\u5728\u5f00\u573a\u5f3a\u8c03\u672c\u6b21\u6c47\u62a5\u7684\u65f6\u957f\u4e0e\u540c\u5b66\u79d1\u5bf9\u8bdd\u8bed\u5883\u3002"
        if ml.get("problem"):
            explain += " \u80cc\u666f\u951a\u70b9\u4f4d\u4e8e %s\uff08span %d-%d\uff09\u3002" % (ml["problem"]["para_id"], ml["problem"]["span"][0], ml["problem"]["span"][1])
        qa = "\u8ffd\u95ee\u51c6\u5907\uff1a\u8bba\u6587\u6807\u9898\u5b9a\u4f4d %s\uff1b\u6f14\u8bb2\u65f6\u957f\u4e0e\u542c\u4f17\u6765\u81ea\u4efb\u52a1\u7ea6\u675f\uff0c\u4e0d\u662f\u8bba\u6587\u5185\u5bb9\u3002" % (ev[0]["para_id"] if ev else "n/a")
    else:
        trans = "Opening: state the problem in one sentence and preview the arc problem, method, evidence, limitations, conclusion."
        explain = "Delivery note: the title slide only gives title and provenance; it does not spoil the conclusion before the setup is shown."
        if ml.get("problem"):
            explain += " Problem anchor sits at %s (span %d-%d)." % (ml["problem"]["para_id"], ml["problem"]["span"][0], ml["problem"]["span"][1])
        qa = "Backup: title locator is %s; audience and duration come from task constraints, not from the paper." % (ev[0]["para_id"] if ev else "n/a")
    notes_parts = {"transition": trans, "explain": explain, "qa": qa}
    return {"id": page_id, "kind": "title", "title": title, "title_full": full, "title_shortened": shortened,
            "claim": "", "claim_source": None, "bullets": bullets, "evidence": ev,
            "notes_parts": notes_parts, "warnings": []}


def problem_page(index, item, page_id, lang, density, kind):
    claim, ctrim = condense(item["text"], density["max_claim_units"])
    bullets = clause_bullets(item, density["max_bullet_units"], evidence=item.get("keys", []), max_n=2)
    ev = [ev_section(item, "primary")]
    title = KIND_LABELS[kind][0 if lang == "zh" else 1]
    sec = sec_label(item["section"], lang)
    if lang == "zh":
        trans = "\u627f\u63a5\u4e0a\u4e00\u9875\uff1a\u672c\u9875\u7ed9\u51fa\u300c%s\u300d\u7684\u6838\u5fc3\u4e3b\u5f20\uff0c\u53ea\u4fdd\u7559\u4e00\u53e5\u7ed3\u8bba\u6027\u8868\u8ff0\u3002" % title
        explain = "\u539f\u6587\u5b9a\u4f4d\uff1a%s %s\uff08span %d-%d\uff09\u3002\u4e3b\u5f20\u4e0e\u8981\u70b9\u5747\u4e3a\u8be5\u53e5\u7684\u62bd\u53d6\u5b50\u53e5\uff0c\u4e0d\u6539\u5199\u6570\u5b57\u3001\u5355\u4f4d\u6216\u9650\u5b9a\u8bcd\u3002" % (sec, item["para_id"], item["span"][0], item["span"][1])
        qa = "\u8ffd\u95ee\u51c6\u5907\uff1a\u82e5\u88ab\u95ee\u5230\u8be5\u4e3b\u5f20\u7684\u51fa\u5904\uff0c\u56de\u770b %s %s\uff08span %d-%d\uff09\uff1b\u7701\u7565\u90e8\u5206\u5728\u9875\u9762\u4e0a\u4ee5\u7701\u7565\u53f7\u6807\u51fa\u3002" % (sec, item["para_id"], item["span"][0], item["span"][1])
    else:
        trans = "Following the previous slide: this page states one core %s claim." % title.lower()
        explain = "Source locator: %s %s (span %d-%d). Claim and bullets are extractive sub-clauses; numbers, units and qualifiers are unchanged." % (sec, item["para_id"], item["span"][0], item["span"][1])
        qa = "Backup: for provenance go back to %s %s (span %d-%d); omitted clauses are marked with an ellipsis on the slide." % (sec, item["para_id"], item["span"][0], item["span"][1])
    return {"id": page_id, "kind": kind, "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": {"para_id": item["para_id"], "span": item["span"], "quote": item["text"], "section": item["section"]},
            "bullets": bullets, "evidence": ev, "notes_parts": {"transition": trans, "explain": explain, "qa": qa},
            "warnings": [] if not ctrim else ["claim_condensed"]}


def method_page(index, ml, inv, page_id, lang, density, changes):
    item = ml["method"]
    limit = density["max_bullet_units"]
    claim, ctrim = condense(item["text"], density["max_claim_units"])
    if ctrim:
        changes.append({"code": "condensed_claim", "page": page_id, "role": "method"})
    bullets = []
    method_para_ids = set()
    for p in index["paragraphs"]:
        if p["section"] == "methods" and p["kind"] == "para" and not p.get("caption_key"):
            method_para_ids.add(p["id"])
    details = []
    for s in index.get("sentences", []):
        if s["section"] != "methods" or s["para_id"] not in method_para_ids:
            continue
        if s["span"] == item["span"]:
            continue
        txt = s["text"]
        kw = re.search(r"were|was|performed|assembled|mixed|carbonized|dried|washed|using|cells|electrolyte|\u91c7\u7528|\u5236\u5907|\u7ec4\u88c5|\u6d4b\u8bd5|\u5e72\u71e5|\u7145\u70e7", txt, re.I)
        if numeric_tokens(txt) or kw:
            details.append(s)
    for s in details[:max(0, density["max_bullets"] - 1)]:
        body, trimmed = condense(s["text"], limit)
        if trimmed:
            changes.append({"code": "condensed_bullet", "page": page_id, "para_id": s["para_id"], "span": s["span"]})
        bullets.append(make_bullet(body, s["para_id"], s["span"], s["text"], []))
    ev = [ev_section(item, "primary")]
    warnings = []
    mention_para = set()
    for s in index.get("sentences", []):
        if s["para_id"] in method_para_ids or s["span"] == item["span"]:
            mention_para.add(s["para_id"])
    mention_para.add(item["para_id"])
    schem_used = []
    for key, e in inv.items():
        if e["kind"] != "schematic":
            continue
        if any(m["para_id"] in mention_para for m in e.get("mentions", [])) or key in item.get("keys", []):
            ev.append(ev_figure(key, inv, "method_illustration", "", ["method_illustration"]))
            schem_used.append(key)
            if len(bullets) < density["max_bullets"]:
                lbl = label_for(key, inv, lang)
                msg = ("\u793a\u610f\u56fe\uff1a%s \u4e3a\u65b9\u6cd5\u793a\u610f/\u6d41\u7a0b\uff0c\u4e0d\u662f\u5b9e\u9a8c\u6570\u636e" % lbl) if lang == "zh" else ("Schematic: %s illustrates the workflow; it is not experimental data" % lbl)
                bullets.append(make_bullet(msg, "", None, "", [key], meta=True))
            warnings.append("schematic_illustration:%s" % key)
    if not bullets:
        for c0, c1 in clauses_of(item["text"])[:max(0, density["max_bullets"] - 1)]:
            clause = item["text"][c0:c1]
            if display_units(clause) < 20:
                continue
            body, trimmed = condense(clause, limit)
            bullets.append(make_bullet(body, item["para_id"], [item["span"][0] + c0, item["span"][0] + c1], clause, [], trimmed=trimmed))
    title = "\u65b9\u6cd5\u8def\u7ebf" if lang == "zh" else "Method"
    if lang == "zh":
        trans = "\u627f\u63a5\u4e0a\u4e00\u9875\uff1a\u672c\u9875\u8bf4\u6e05\u6838\u5fc3\u505a\u6cd5\u4e0e\u5173\u952e\u6761\u4ef6\uff0c\u4e3a\u540e\u7eed\u8bc1\u636e\u9875\u94fa\u57ab\u53e3\u5f84\u3002"
        explain = "\u6761\u4ef6\u8bf4\u660e\uff1a\u65b9\u6cd5\u53e5\u4e0e\u7ec6\u8282\u53d6\u81ea %s %s\uff08span %d-%d\uff09\u53ca\u65b9\u6cd5\u7ae0\u8282\u5176\u4ed6\u539f\u53e5\uff1b\u6e29\u5ea6\u3001\u65f6\u9574\u3001\u7535\u538b\u7b49\u53c2\u6570\u4fdd\u6301\u539f\u6587\u5355\u4f4d\uff0c\u4e0d\u505a\u6362\u7b97\u3002" % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
        if schem_used:
            explain += " \u6ce8\u610f\uff1a%s \u4e3a\u793a\u610f\u56fe\uff0c\u53ea\u7528\u4e8e\u8bf4\u660e\u6d41\u7a0b\uff0c\u4e0d\u80fd\u5f53\u4f5c\u5b9e\u9a8c\u6570\u636e\u6216\u7ed3\u679c\u5f15\u7528\u3002" % label_for(schem_used[0], inv, lang)
        qa = "\u8ffd\u95ee\u51c6\u5907\uff1a\u5408\u6210\u4e0e\u6d4b\u8bd5\u53c2\u6570\u56de\u770b %s %s\uff08span %d-%d\uff09\uff1b\u672c\u9875\u4ee3\u66ff\u4e86\u5b8c\u6574\u5b9e\u9a8c\u7ec6\u8282\uff0c\u9700\u8981\u65f6\u518d\u5c55\u5f00\u3002" % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
    else:
        trans = "Following the previous slide: this page fixes the procedure and conditions that the evidence pages rely on."
        explain = "Conditions: the method sentence and details come from %s %s (span %d-%d) and other methods sentences; temperatures, durations and voltages keep original units." % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
        if schem_used:
            explain += " Note: %s is a schematic illustration, not experimental data, and is never cited as a numeric result." % label_for(schem_used[0], inv, lang)
        qa = "Backup: synthesis and test parameters are at %s %s (span %d-%d); this slide compresses the protocol, expand only when asked." % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
    return {"id": page_id, "kind": "method", "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": {"para_id": item["para_id"], "span": item["span"], "quote": item["text"], "section": item["section"]},
            "bullets": bullets[:density["max_bullets"]], "evidence": ev,
            "notes_parts": {"transition": trans, "explain": explain, "qa": qa}, "warnings": warnings}


def evidence_page(index, item, inv, page_id, lang, density, changes):
    limit = density["max_bullet_units"]
    claim, ctrim = condense(item["text"], density["max_claim_units"])
    if ctrim:
        changes.append({"code": "condensed_claim", "page": page_id, "span": item["span"]})
    claim_source = {"para_id": item["para_id"], "span": item["span"], "quote": item["text"], "section": item["section"]}
    key = item.get("primary_key")
    panel = item.get("primary_panel") or ""
    ev = []
    bullets = []
    warnings = []
    kind = "evidence"
    if key and key in inv and inv[key]["kind"] == "data":
        e = inv[key]
        ev.append(ev_figure(key, inv, "primary", panel, ["claim"]))
        for k in item.get("data_keys", []):
            if k != key and k in inv and inv[k]["kind"] == "data":
                ev.append(ev_figure(k, inv, "context", (item.get("panels") or {}).get(k, ""), ["claim"]))
        for k in item.get("keys", []):
            if k in inv and inv[k]["kind"] == "schematic":
                ev.append(ev_figure(k, inv, "context", "", ["context"]))
        lead = e["lead"] or e["caption"]
        if lead:
            bullets.append(caption_sub_bullet(e, lead, limit, [key]))
        if panel and panel in e["panels"]:
            bullets.append(caption_sub_bullet(e, e["panels"][panel], limit, [key]))
        title_base = label_for(key, inv, lang, panel)
        title = ("%s：关键证据" % title_base) if lang == "zh" else ("Evidence from %s" % title_base)
        if lang == "zh":
            explain = "本页主张对应 %s：正文引用定位 %s（span %d-%d），图注定位 %s（span %d-%d）。只引用图注中与主张直接相关的部分，其余分面与误差口径在追问时回看图注原文，备注不复述页面文字。" % (
                title_base, item["para_id"], item["span"][0], item["span"][1], e["caption_para"], e["caption_span"][0], e["caption_span"][1])
            qa = "追问准备：若被问到样本量、误差条或测试条件，回看正文 %s（span %d-%d）与图注 %s；数字与单位不做换算。" % (item["para_id"], item["span"][0], item["span"][1], e["caption_para"])
        else:
            explain = "The claim maps to %s: in-text reference at %s (span %d-%d), caption at %s (span %d-%d). Only caption parts tied to the claim are cited; check the full caption for other panels, error bars or sample sizes." % (
                title_base, item["para_id"], item["span"][0], item["span"][1], e["caption_para"], e["caption_span"][0], e["caption_span"][1])
            qa = "Backup: for sample size, error bars or test conditions, go back to %s (span %d-%d) and the caption at %s; numbers and units are not converted." % (item["para_id"], item["span"][0], item["span"][1], e["caption_para"])
    else:
        kind = "text_evidence"
        ev.append(ev_section(item, "primary"))
        for b in clause_bullets(item, limit, evidence=item.get("keys", []), max_n=2):
            bullets.append(b)
        title = ("结果要点（%s）" % sec_label(item["section"], lang)) if lang == "zh" else ("Result point (%s)" % sec_label(item["section"], lang))
        if lang == "zh":
            explain = "本页主张来自 %s %s（span %d-%d）；原文没有直接引用编号图表，因此只做章节定位，不把文本结果包装成图表证据。" % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
            qa = "追问准备：若被问到数据来源，回看 %s %s（span %d-%d）原句；需要图表支撑时再回原文定位相关图注。" % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
        else:
            explain = "The claim comes from %s %s (span %d-%d); no numbered figure or table is cited, so only a section locator is attached and the text result is not dressed up as figure evidence." % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
            qa = "Backup: for provenance go back to %s %s (span %d-%d); locate a figure caption only if a figure is actually cited." % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
    if not bullets:
        for b in clause_bullets(item, limit, evidence=item.get("keys", []), max_n=2):
            bullets.append(b)
    if lang == "zh":
        trans = "承接上一页：本页只讲一个证据主张，右侧列出对应图表类型与原文定位。"
    else:
        trans = "Following the previous slide: this page carries one evidence claim with its figure or table locator."
    return {"id": page_id, "kind": kind, "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": claim_source, "bullets": bullets[:density["max_bullets"]],
            "evidence": ev, "notes_parts": {"transition": trans, "explain": explain, "qa": qa}, "warnings": warnings}


def limitations_page(index, item, page_id, lang, density, changes):
    claim, ctrim = condense(item["text"], density["max_claim_units"])
    bullets = clause_bullets(item, density["max_bullet_units"], max_n=2)
    if ctrim:
        changes.append({"code": "condensed_claim", "page": page_id, "span": item["span"]})
    ev = [ev_section(item, "primary")]
    title = "局限与适用边界" if lang == "zh" else "Limitations and scope"
    if lang == "zh":
        trans = "承接证据页：讲完成绩后，本页主动交代论文自述的边界，避免把结论外推到未测试条件。"
        explain = "边界说明：只陈述论文自述的局限（%s %s，span %d-%d）；论文没写的局限不在本页补造，如需延伸须标明为汇报者判断。" % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
        qa = "追问准备：回答审稿式提问时先引用限制原句 %s（span %d-%d），再说明哪些条件尚未测试、需要何种后续实验。" % (item["para_id"], item["span"][0], item["span"][1])
    else:
        trans = "Following the evidence pages: before the takeaway, this slide states the boundaries the paper itself reports."
        explain = "Scope note: only limitations stated by the paper are shown (%s %s, span %d-%d); no unreported limitation is invented here." % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
        qa = "Backup: when challenged, quote the limitation sentence at %s (span %d-%d) first, then name the untested conditions and follow-up experiments." % (item["para_id"], item["span"][0], item["span"][1])
    return {"id": page_id, "kind": "limitations", "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": {"para_id": item["para_id"], "span": item["span"], "quote": item["text"], "section": item["section"]},
            "bullets": bullets, "evidence": ev, "notes_parts": {"transition": trans, "explain": explain, "qa": qa},
            "warnings": ["claim_condensed"] if ctrim else []}


def conclusion_page(index, ml, inv, page_id, lang, density, changes):
    item = ml["conclusion"]
    limit = density["max_bullet_units"]
    claim, ctrim = condense(item["text"], density["max_claim_units"])
    if ctrim:
        changes.append({"code": "condensed_claim", "page": page_id, "span": item["span"]})
    bullets = []
    ev = [ev_section(item, "primary")]
    for e in ml["evidence"][:3]:
        body, trimmed = condense(e["text"], limit)
        key = e.get("primary_key")
        bullets.append(make_bullet(body, e["para_id"], e["span"], e["text"], [key] if key else [], trimmed=trimmed))
        if key and key in inv:
            ev.append(ev_figure(key, inv, "conclusion", e.get("primary_panel") or "", ["bullet:%d" % len(bullets)]))
    if ml.get("limitations") and len(bullets) < density["max_bullets"]:
        lim = ml["limitations"]
        body, trimmed = condense(lim["text"], limit)
        bullets.append(make_bullet(body, lim["para_id"], lim["span"], lim["text"], [], trimmed=trimmed))
    title = "结论与要点" if lang == "zh" else "Conclusions"
    n_ev = len(ev) - 1
    if lang == "zh":
        trans = "收束全篇：回到结论句，并用证据页的关键结果与限制句回扣主线，不再引入新数据。"
        explain = "主线核对：结论定位 %s（span %d-%d）；页面上的要点分别回指 %d 条证据句与限制句，全部可在原文复核，未新增未报告的数字。" % (item["para_id"], item["span"][0], item["span"][1], n_ev)
        qa = "追问准备：若被问到结论是否超出数据，先对照证据页与限制句 %s；超出部分明确回答为推测而非论文结论。" % item["para_id"]
    else:
        trans = "Closing the arc: return to the conclusion sentence and tie key results and limitations back to the mainline without adding new data."
        explain = "Mainline check: conclusion locator %s (span %d-%d); each bullet points back to one evidence sentence or the limitation sentence and can be re-checked in the source, with no unreported numbers added." % (item["para_id"], item["span"][0], item["span"][1])
        qa = "Backup: if asked whether the takeaway exceeds the data, compare against the evidence slides and limitation sentence at %s; label anything beyond them as speculation, not as a paper claim." % item["para_id"]
    return {"id": page_id, "kind": "conclusion", "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": {"para_id": item["para_id"], "span": item["span"], "quote": item["text"], "section": item["section"]},
            "bullets": bullets[:density["max_bullets"]], "evidence": ev,
            "notes_parts": {"transition": trans, "explain": explain, "qa": qa}, "warnings": []}


def backup_page(index, page_id, lang, density):
    inv = index["figures_tables"]
    limit = density["max_bullet_units"]
    bullets = []
    ev = []
    for key, e in inv.items():
        label = label_for(key, inv, lang)
        room = max(20, limit - display_units(label) - 14)
        body, trimmed = condense(e["caption"] or label, room)
        text = "%s [%s] %s" % (label, e["kind"], body)
        bullets.append(make_bullet(text, e["caption_para"], e["caption_span"], e["caption_raw"], [key], trimmed=trimmed))
        ev.append(ev_figure(key, inv, "index", "", ["backup"]))
    seen_d = set()
    for d in index.get("dangling_refs", []):
        if d["key"] in seen_d:
            continue
        seen_d.add(d["key"])
        msg = ("正文提及但图表清单中未找到：%s（%s）" % (d["label"], d["para_id"])) if lang == "zh" else ("Mentioned in text but missing from the figure/table inventory: %s (%s)" % (d["label"], d["para_id"]))
        bullets.append(make_bullet(msg, "", None, "", [], meta=True))
    seen_s = set()
    for s in index.get("supplementary_refs", []):
        if s["key"] in seen_s:
            continue
        seen_s.add(s["key"])
        msg = ("补充材料引用（未纳入主文证据）：%s（%s）" % (s["label"], s["para_id"])) if lang == "zh" else ("Supplementary reference (not used as main-text evidence): %s (%s)" % (s["label"], s["para_id"]))
        bullets.append(make_bullet(msg, "", None, "", [], meta=True))
    title = "备份：图表与证据索引" if lang == "zh" else "Backup: figure and table index"
    if lang == "zh":
        trans = "备用页：正常汇报不展示，仅在提问时翻到此页核对图表编号与类型。"
        explain = "类型说明：schematic 只作方法示意，data 才可支撑数值结论；正文提到但清单中没有的编号不会被标为证据。"
        qa = "追问准备：按标签核对正文引用与图注定位；悬空引用与补充材料引用已在本页如实列出。"
    else:
        trans = "Backup slide: not shown in the normal flow; open it during Q&A to check figure/table numbers and types."
        explain = "Kind rule: schematic items only illustrate methods, data items support numeric claims; numbers mentioned in text but absent from the inventory are never marked as evidence."
        qa = "Backup: verify labels against in-text references and caption locators; dangling and supplementary references are listed honestly on this slide."
    return {"id": page_id, "kind": "backup", "title": title, "title_full": title, "title_shortened": False,
            "claim": "", "claim_source": None, "bullets": bullets[:8], "evidence": ev,
            "notes_parts": {"transition": trans, "explain": explain, "qa": qa}, "warnings": []}


def build_outline(index, constraints, template, case):
    lang = constraints["language"]
    if lang == "auto":
        lang = index.get("language", "en")
    density = constraints["density"]
    ml = index["mainline"]
    inv = index["figures_tables"]
    case_id = case.get("case_id", "unknown-case")
    changes = []
    warnings = []
    budget = constraints["budget"]
    n_ev = len(ml["evidence"])
    fixed = 4 + (1 if ml.get("gap") else 0) + (1 if ml.get("limitations") else 0)
    quota = min(n_ev, max(1, budget - fixed)) if n_ev else 0
    if n_ev > quota:
        warnings.append({"code": "evidence_pages_omitted_due_to_budget", "available": n_ev, "used": quota})
    specs = [("title", None), ("problem", None)]
    if ml.get("gap"):
        specs.append(("gap", None))
    specs.append(("method", None))
    for e in ml["evidence"][:quota]:
        specs.append(("evidence", e))
    if ml.get("limitations"):
        specs.append(("limitations", None))
    specs.append(("conclusion", None))
    dropped = []
    drop_order = ["evidence", "limitations", "gap", "method", "conclusion", "problem", "title"]
    while len(specs) > budget:
        done = False
        for kind in drop_order:
            idxs = [i for i, (k, _) in enumerate(specs) if k == kind]
            if kind in ("title", "problem") and budget >= 2:
                idxs = []
            if not idxs:
                continue
            i = idxs[-1]
            dk, dp = specs.pop(i)
            dropped.append({"kind": dk, "key": dp.get("primary_key") if isinstance(dp, dict) else None})
            done = True
            break
        if not done:
            break
    if dropped:
        warnings.append({"code": "slide_budget_truncation", "budget": budget, "dropped": dropped})
        changes.append({"code": "pages_dropped", "count": len(dropped), "dropped": dropped})
    if len(specs) < budget:
        specs.append(("backup", None))
    pages = []
    for kind, payload in specs:
        pid = "s%02d" % (len(pages) + 1)
        if kind == "title":
            pg = title_page(index, constraints, density, lang, pid, changes)
        elif kind in ("problem", "gap"):
            pg = problem_page(index, ml[kind], pid, lang, density, kind)
        elif kind == "method":
            pg = method_page(index, ml, inv, pid, lang, density, changes)
        elif kind == "evidence":
            pg = evidence_page(index, payload, inv, pid, lang, density, changes)
        elif kind == "limitations":
            pg = limitations_page(index, ml["limitations"], pid, lang, density, changes)
        elif kind == "conclusion":
            pg = conclusion_page(index, ml, inv, pid, lang, density, changes)
        else:
            pg = backup_page(index, pid, lang, density)
        pg["index"] = len(pages) + 1
        pg["notes"] = assemble_notes(pg["notes_parts"], lang)
        pg["notes_stats"] = {"chars": len(pg["notes"]),
                             "trigram_dup": notes_trigram_dup(pg["notes"], page_text(pg))}
        pages.append(pg)
    paper_short = index.get("title") or index["source"]["name"]
    paper_short, _ = shorten_title(paper_short, 44)
    total = len(pages)
    for pg in pages:
        pg["footer"] = template["footer_format"].format(paper=paper_short, page=pg["index"], total=total)
    mainline_gaps = [{"code": "mainline_role_missing", "role": role,
                      "detail": "no sentence matched the %s role; no page or claim was fabricated" % role}
                     for role in ml.get("gaps", [])]
    outline = {"schema": OUTLINE_SCHEMA, "version": VERSION, "case_id": case_id, "language": lang,
               "constraints": {"minutes": constraints["minutes"], "max_slides": constraints["max_slides"],
                               "budget": budget, "audience": constraints["audience"]},
               "density": density, "mainline": ml, "pages": pages, "changes": changes,
               "warnings": warnings, "dropped_pages": dropped, "mainline_gaps": mainline_gaps,
               "footer_paper": paper_short}
    evmap = build_evidence_map(index, outline, case_id, lang)
    return outline, evmap


def _page_source_text(page):
    texts = []
    if page.get("claim_source"):
        texts.append(page["claim_source"].get("quote", ""))
    for e in page.get("evidence", []):
        for k in ("caption_quote", "mention_quote", "quote"):
            if e.get(k):
                texts.append(e[k])
    return "\n".join(texts)


def build_evidence_map(index, outline, case_id, lang):
    pages = []
    audit = {"pages_total": len(outline["pages"]), "content_pages": 0, "pages_with_evidence": 0, "pages_with_locator": 0,
             "evidence_refs": 0, "quotes_recorded": 0, "numbers_on_pages": 0, "numbers_traced": 0}
    for pg in outline["pages"]:
        if pg["kind"] != "title":
            audit["content_pages"] += 1
        entry = {"page": pg["index"], "slide_id": pg["id"], "kind": pg["kind"], "title": pg["title"],
                 "claim": pg.get("claim", ""), "claim_source": pg.get("claim_source"),
                 "evidence": pg.get("evidence", []),
                 "bullet_sources": [{"bullet": j, "text": b["text"], "para_id": b["source"]["para_id"],
                                     "span": b["source"]["span"], "quote": b["source"]["quote"],
                                     "evidence": b.get("evidence", [])}
                                    for j, b in enumerate(pg.get("bullets", [])) if not b.get("meta") and b.get("source")],
                 "notes_locator": pg.get("notes_parts", {}).get("qa", "")}
        if any(ev.get("type") in ("figure", "table") for ev in pg.get("evidence", [])):
            audit["pages_with_evidence"] += 1
        if pg.get("evidence"):
            audit["pages_with_locator"] += 1
        audit["evidence_refs"] += sum(1 for ev in pg.get("evidence", []) if ev.get("type") in ("figure", "table"))
        if pg.get("claim_source"):
            audit["quotes_recorded"] += 1
        for b in pg.get("bullets", []):
            if not b.get("meta") and b.get("source"):
                audit["quotes_recorded"] += 1
        if pg["kind"] not in ("title", "backup"):
            checks = []
            if pg.get("claim") and pg.get("claim_source"):
                checks.append((pg["claim"], pg["claim_source"].get("quote", "")))
            for b in pg.get("bullets", []):
                if b.get("meta") or not b.get("source"):
                    continue
                checks.append((b["text"], b["source"].get("quote", "")))
            for text, src in checks:
                srcset = numeric_set(src)
                for tok in numeric_tokens(text):
                    audit["numbers_on_pages"] += 1
                    if tok in srcset:
                        audit["numbers_traced"] += 1
        pages.append(entry)
    figs = []
    for key, e in index["figures_tables"].items():
        figs.append({"key": key, "type": e["type"], "kind": e["kind"], "label_en": e["label_en"],
                     "label_zh": e["label_zh"], "caption": e["caption"], "caption_para": e["caption_para"],
                     "caption_span": e["caption_span"], "panels": sorted(e.get("panels", {}).keys()),
                     "mentions": [{"para_id": m["para_id"], "panel": m.get("panel", ""), "span": m["span"],
                                   "sentence_span": m["sentence_span"], "quote": m["quote"]}
                                  for m in e.get("mentions", [])]})
    return {"schema": EVIDENCE_SCHEMA, "version": VERSION, "case_id": case_id, "language": lang,
            "paper": {"name": index["source"]["name"], "path": index["source"].get("path", ""),
                      "sha256": index["source"]["sha256"], "parse_mode": index["source"]["parse_mode"]},
            "normalization": "normalized text: CRLF->LF, nbsp/thin space->space, unicode minus/dash->'-'; spans index the normalized paper text",
            "figures_tables": figs, "dangling_refs": index.get("dangling_refs", []),
            "supplementary_refs": index.get("supplementary_refs", []),
            "mention_warnings": index.get("mention_warnings", []), "pages": pages, "audit": audit}
