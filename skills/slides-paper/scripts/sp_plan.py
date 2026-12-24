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
SAFE_FONTS = ("Arial", "Arial Black", "Arial Narrow", "Calibri", "Calibri Light", "Aptos", "Aptos Display",
              "Aptos Narrow", "Times New Roman", "Georgia", "Cambria", "Garamond", "Palatino Linotype", "Book Antiqua",
              "Trebuchet MS", "Verdana", "Tahoma", "Segoe UI", "Segoe UI Semibold", "Segoe UI Light", "Consolas",
              "Courier New", "Franklin Gothic Book", "SimSun", "Microsoft YaHei", "Microsoft JhengHei", "DengXian",
              "KaiTi", "FangSong", "Noto Sans CJK SC", "Noto Serif CJK SC", "Source Han Sans SC", "PingFang SC")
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


def parse_task_constraints(text):
    if not isinstance(text, str) or not text.strip():
        return {}
    t = text.replace("\u3000", " ").replace("\uff1a", ":").replace("\uff0c", ",")
    out = {}
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:\u5206\u949f|minutes?\b|mins?\b)", t, re.I)
    if not m:
        m = re.search(r"(?:\u65f6\u957f|\u65f6\u95f4|\u6c47\u62a5|\u6f14\u8bb2|talk|presentation)[^\n]{0,24}?(\d+(?:\.\d+)?)\s*(?:\u5206\u949f|min\b)", t, re.I)
    if not m:
        m = re.search(r"(\d+(?:\.\d+)?)\s*[-\s]?\s*min(?:ute)?s?\s+(?:talk|presentation|slot|long|limit)", t, re.I)
    if not m:
        m = re.search(r"(?:\u65f6\u957f|\u6f14\u8bb2|\u6c47\u62a5|\btime\b|\bduration\b)[^0-9\n]{0,12}(\d+(?:\.\d+)?)\s*(?:\u5206\u949f|min)", t, re.I)
    if m:
        try:
            out["minutes"] = float(m.group(1))
        except ValueError:
            pass
    ex = re.search(r"(?:\u56fa\u5b9a(?:\u4e3a|\u4e3a)?|\u6070\u597d|\u6b63\u597d|\u5171|\u603b\u5171|\u603b\u9875\u6570|\u7cbe\u786e|exactly|fixed(?:\s+at)?|total\s+of)\s*(?:\u4e3a|\u662f)?\s*(\d+)\s*(?:\u9875|\u5f20|slides?\b|pages?\b)", t, re.I)
    mx = re.search(r"(?:\u4e0d\u8d85\u8fc7|\u6700\u591a|\u81f3\u591a|\u4ee5\u5185|\u2264|<=|at most|up to|no more than|within)\s*(\d+)\s*(?:\u9875|\u5f20|slides?\b|pages?\b)", t, re.I)
    if ex:
        out["target_slides"] = int(ex.group(1))
    elif mx:
        out["max_slides"] = int(mx.group(1))
    else:
        m2 = re.search(r"(\d+)\s*(?:\u9875|\u5f20)\s*(?:\u4ee5\u5185|\u4e4b\u5185|\u4e0a\u9650)", t)
        if m2:
            out["max_slides"] = int(m2.group(1))
    ma = re.search(r"(?:\u542c\u4f17|\u53d7\u4f17|\u5bf9\u8c61)\s*:\s*([^\n,;\u3002]{2,40})", t)
    if not ma:
        ma = re.search(r"\baudience\s*:\s*([^\n,;.]{2,50})", t, re.I)
    if not ma:
        ma = re.search(r"(?:\u9762\u5411|\u4e3a)\s*([^\n,;\u3002]{2,30}?)\s*(?:\u542c\u4f17|\u53d7\u4f17)\s*(?:\u6c47\u62a5|\u6f14\u8bb2|\u8bb2\u89e3|\u505a|\u5236\u4f5c)?", t)
    if ma:
        aud = ma.group(1).strip(" `\"'\u300c\u300d")
        aud = re.sub(r"^(?:\u4e00\u573a|\u4e00\u4e2a)", "", aud).strip()
        if aud:
            out["audience"] = aud[:80]
    lang = None
    ml = re.search(r"(?:\u8bed\u8a00|language)\s*:\s*([^\n,;\u3002]{1,20})", t, re.I)
    if not ml:
        ml = re.search(r"(?:\u7528|\u4ee5|\u91c7\u7528|\u4f7f\u7528)\s*(\u4e2d\u6587|\u4e2d\u56fd\u8bed|\u666e\u901a\u8bdd|\u82f1\u6587|\u82f1\u8bed)\s*(?:\u6c47\u62a5|\u6f14\u8bb2|\u8bb2\u89e3|\u5c55\u793a|\u7ec4\u7ec7|\u8f93\u51fa|\u5236\u4f5c|\u7248|\u5199|\u7ffb\u8bd1)", t)
    if not ml:
        ml = re.search(r"\b(?:in|into)\s+(chinese|english)\b", t, re.I)
    if not ml:
        ml = re.search(r"\b(chinese|english)\s*(?:language\s*)?(?:slides?|presentation|talk|deck)\b", t, re.I)
    if not ml:
        ml = re.search(r"(\u4e2d\u6587|\u82f1\u6587|\u4e2d\u56fd\u8bed|\u82f1\u8bed)\s*(?:PPT|ppt|\u5e7b\u706f\u7247|\u6f14\u793a\u6587\u7a3f|\u7248|\u6c47\u62a5|\u6f14\u8bb2|\u8bb2\u89e3|\u5c55\u793a)", t)
    if ml:
        tok = ml.group(1).lower().strip()
        if tok.startswith("zh") or any(k in tok for k in ("\u4e2d\u6587", "\u4e2d\u56fd\u8bed", "\u666e\u901a\u8bdd", "chinese")):
            lang = "zh"
        elif tok.startswith("en") or any(k in tok for k in ("\u82f1\u6587", "\u82f1\u8bed", "english")):
            lang = "en"
    if lang:
        out["language"] = lang
    return out


def _as_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v)
    m = re.search(r"-?\d+", str(v or ""))
    return int(m.group(0)) if m else None


def resolve_constraints(case, template, overrides=None, task_text=""):
    overrides = overrides or {}
    buckets = []
    if isinstance(case, dict):
        for key in ("constraints", "requirements", "spec", "brief", "params", "settings"):
            if isinstance(case.get(key), dict):
                buckets.append(case[key])
        buckets.append(case)
    task_c = parse_task_constraints(task_text or "")

    def get(*keys):
        for k in keys:
            v = overrides.get(k)
            if v is not None and str(v).strip() != "":
                return v, "override"
        for b in buckets:
            for k in keys:
                v = b.get(k)
                if v is not None and str(v).strip() != "":
                    return v, "case"
        for k in keys:
            if k in task_c:
                return task_c[k], "task_md"
        return None, None

    minutes_val, minutes_src = get("minutes", "duration_minutes", "time_minutes", "duration", "talk_minutes", "time", "duration_min", "talk_time", "presentation_minutes", "time_limit")
    try:
        minutes = float(minutes_val) if minutes_val is not None else 10.0
    except (TypeError, ValueError):
        _mm = re.search(r"\d+(?:\.\d+)?", str(minutes_val or ""))
        minutes = float(_mm.group(0)) if _mm else 10.0
    if minutes <= 0 or minutes > 600:
        minutes = 10.0
    raw_target, target_src = get("target_slides", "exact_slides", "fixed_slides", "slide_target", "target_slide_count", "exact_slide_count", "slides_exact")
    target = None
    if raw_target is not None:
        target = _as_int(raw_target)
    raw_max, max_src = get("max_slides", "slide_limit", "max_pages", "page_limit", "slide_cap", "max_slide_count", "slide_max")
    if raw_max is None and target is None:
        sc, sc_src = get("slide_count", "slides", "num_slides", "page_count", "total_slides", "slide_total", "deck_size", "number_of_slides")
        if sc is not None:
            exact = bool(re.search(r"(?:\u56fa\u5b9a|\u6070\u597d|\u6b63\u597d|\u5171|\u603b\u5171|\u7cbe\u786e|exactly|fixed|total\s+of)", task_text or "", re.I))
            if not exact and isinstance(case, dict):
                _bk = [case] + [case.get(k) for k in ("constraints", "requirements", "spec", "brief", "params", "settings") if isinstance(case.get(k), dict)]
                exact = any(isinstance(b, dict) and any(b.get(k) for k in ("exact_slides", "fixed_slides", "target_slides", "exact_slide_count", "slide_target")) for b in _bk)
            if exact and _as_int(sc) is not None:
                target, target_src = _as_int(sc), sc_src
            else:
                raw_max, max_src = sc, sc_src
    max_slides = None
    if raw_max is not None:
        max_slides = _as_int(raw_max)
    if target is not None and target < 1:
        target = None
    if max_slides is not None and max_slides < 1:
        max_slides = None
    if target is not None and max_slides is not None and max_slides < target:
        target = max_slides
        target_src = max_src
    audience_val, audience_src = get("audience", "target_audience", "listeners", "for", "audience_desc", "audience_type", "target_listener")
    audience = str(audience_val or "academic peers")
    language_val, language_src = get("language", "lang", "output_language", "deck_language", "slide_language")
    language = str(language_val or "auto").strip().lower()
    if language in ("zh", "zh-cn", "zh_cn", "cn", "chinese", "\u4e2d\u6587"):
        language = "zh"
    elif language in ("en", "en-us", "en_us", "english", "\u82f1\u6587"):
        language = "en"
    if language not in ("zh", "en"):
        language = "auto"
    density = dict(template["density"])
    budget = target if target is not None else (max_slides if max_slides is not None else max(5, min(16, int(round(minutes * 0.9)) + 1)))
    if budget < 1:
        budget = 1
    sources = {"minutes": minutes_src or "default", "audience": audience_src or "default", "language": language_src or "default",
               "max_slides": max_src if max_slides is not None else "default",
               "target_slides": target_src if target is not None else "default"}
    return {"minutes": minutes, "max_slides": max_slides, "target_slides": target, "budget": budget,
            "audience": audience, "language": language, "density": density, "sources": sources}


_CLAUSE_SPLIT = re.compile(r"[;\uff1b]|,\s+|(?<=[.!?])\s+(?=[A-Z(\[\u4e00-\u9fff])|(?<=[\u3002\uff01\uff1f])")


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


_DANGLE_EN = frozenset(("a", "an", "the", "and", "or", "but", "nor", "of", "to", "in", "on", "at", "for", "with",
                        "without", "by", "from", "as", "than", "then", "that", "which", "who", "whom", "whose", "where",
                        "when", "while", "because", "although", "though", "if", "into", "via", "using", "between",
                        "among", "after", "before", "during", "under", "over", "per", "within", "across", "about", "is",
                        "are", "was", "were", "be", "been", "being", "its", "their", "our", "your", "his", "her", "this",
                        "these", "those", "such", "also", "can", "could", "may", "might", "will", "would", "shall",
                        "should", "has", "have", "had", "not", "no", "very", "more", "most", "less", "least", "respectively"))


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
    if piece and not has_cjk(piece):
        words = piece.split()
        while len(words) > 1 and re.sub(r"[^a-z-]", "", words[-1].lower()) in _DANGLE_EN:
            words.pop()
        piece = " ".join(words).rstrip(" ,;:\uff0c\uff1b\uff1a\u3001-")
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
            w_txt = window[:-1].rstrip() if (suf and window.endswith(".")) else window
            full = pre + w_txt + suf
            if display_units(full) > limit:
                if j == i + 1:
                    suf2 = suf if suf else "\u2026"
                    piece, _ = _trim_to_units(window, max(1, limit - len(pre) - len(suf2)))
                    piece = piece.rstrip(" ,;:\uff0c\uff1b\uff1a\u3001")
                    full = pre + piece + suf2
                    if display_units(full) > limit:
                        full, _ = _trim_to_units(full, max(1, limit - 1))
                        full = full.rstrip(" ,;:") + "\u2026"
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


_CONT_EN = ("and", "or", "but", "which", "that", "whereas", "while", "although", "though", "because", "with", "without", "to", "of", "in", "for", "by", "as", "than", "then", "also", "however", "these", "this", "such", "its", "their", "respectively")
_CONT_ZH = ("\u4f46", "\u800c", "\u4e14", "\u5e76", "\u6216", "\u4ee5\u53ca", "\u56e0\u6b64", "\u6240\u4ee5", "\u4f7f\u5f97", "\u4ece\u800c", "\u4f46\u662f", "\u800c\u662f", "\u5bf9\u6b64", "\u8fd9\u4e9b", "\u8be5", "\u5176", "\u5373", "\u4e5f", "\u8fd8", "\u53c8", "\u5219", "\u6545")


def _starts_continuation(clause):
    s = (clause or "").strip()
    if not s:
        return True
    if s[0] in "\uff0c,\uff1b;\uff1a:\u3001\uff09)":
        return True
    m = re.match(r"([A-Za-z]+)\b", s)
    if m:
        return m.group(1).islower() and m.group(1) in _CONT_EN
    for w in _CONT_ZH:
        if s.startswith(w):
            return True
    return False


def _overlap(span, spans):
    a, b = span[0], span[1]
    for s in spans:
        if a < s[1] and s[0] < b:
            return True
    return False


_RESULT_CUE_RE = re.compile(r"\b(?:delivered|achieved|retained|exhibited|outperformed)\b|\b(?:these|our|the)\s+results?\b|\bresults?\s+(?:show|indicate|demonstrate|suggest|confirm)\b|\bhere we\b|\bwe\s+(?:report|show|demonstrate|conclude|present|propose|find|found|developed|achieved|design)\b|\bmAh\b|\bWh\s*kg|\u672c\u6587|\u6211\u4eec|\u7ed3\u679c\u8868\u660e|\u5b9e\u73b0\u4e86|\u8fbe\u5230\u4e86|\u5236\u5907\u4e86", re.I)
_ANAPHORA_RE = re.compile(r"^(?:this|these|such|that|the above|the same)\s+(?:gap|limitation|challenge|issue|problem|question|finding|result|shortcoming|drawback|approach|strategy|method)\b|^(?:\u8fd9\u4e00|\u8be5|\u4e0a\u8ff0|\u6b64)(?:\u7a7a\u767d|\u7f3a\u53e3|\u95ee\u9898|\u5c40\u9650|\u6311\u6218|\u65b9\u6cd5)", re.I)
_ROLE_CUES = {
    "problem": re.compile(r"\b(?:suffer|suffers|suffered|challenge|challenges|challenging|limitation|limited|sluggish|poor|difficult|drawback|bottleneck|obstacle|issue|problem|lack|lacks|constraint|unstable|degrad\w*|expensive|costly|hinder|hinders|restrict\w*|obstruct\w*|slow)\b|\u9762\u4e34|\u95ee\u9898|\u6311\u6218|\u53d7\u9650|\u4e0d\u8db3|\u7f13\u6162|\u56f0\u96be|\u74f6\u9888|\u96be\u4ee5", re.I),
    "gap": re.compile(r"\b(?:few studies|remains?|unclear|unknown|poorly understood|unexplored|rarely|not yet|no report|no consensus|lack|lacking|open question|whether|unresolved|scarce|missing|gap)\b|\u7f3a\u4e4f|\u7a7a\u767d|\u5c1a\u672a|\u9c9c\u6709|\u4e0d\u6e05\u695a|\u6709\u5f85|\u672a\u77e5|\u5c1a\u65e0|\u80fd\u5426|\u662f\u5426", re.I),
    "limitations": re.compile(r"\b(?:limitation|limited|only|not tested|not examined|not evaluated|did not|does not|future work|further|should|remain|remains|uncertain|unclear|cannot)\b|\u5c40\u9650|\u4ec5|\u5c1a\u672a|\u672a\u6765|\u8fdb\u4e00\u6b65|\u6709\u5f85|\u672a\u80fd|\u4e0d\u8db3", re.I),
}


def support_bullets(index, item, limit, evidence=None, max_n=2, used_spans=None, role=None):
    """Pick complete neighbouring sentences from the same section as supporting bullets.

    Used only when clause extraction yields fewer than two fragments; never invents text
    and skips sentences already used on other pages or on the mainline. When role is set,
    problem/gap pages exclude result-like candidates and expand context to the abstract and
    introduction; role cue words receive a small bonus.
    """
    if max_n <= 0:
        return []
    sec = item.get("section")
    allow_secs = {sec}
    if role in ("problem", "gap"):
        allow_secs.update(("abstract", "introduction"))
    own = tuple(item.get("span") or [])
    avoid = set(tuple(s) for s in (used_spans or ()) if s)
    if own:
        avoid.add(own)
    raw = (item.get("text") or "").strip()
    cands = []
    for k, s in enumerate(index.get("sentences", [])):
        if s.get("section") not in allow_secs:
            continue
        span = tuple(s.get("span") or [])
        txt = (s.get("text") or "").strip()
        if len(span) != 2 or span == own or _overlap(span, avoid):
            continue
        if len(txt) < 24 or display_units(txt) < 24 or not re.search(r"[A-Za-z\u4e00-\u9fff]", txt):
            continue
        if raw and txt != raw and (txt in raw or raw in txt) and len(txt) < len(raw):
            continue
        if role in ("problem", "gap") and _RESULT_CUE_RE.search(txt):
            continue
        if role != "gap" and _ANAPHORA_RE.match(txt):
            continue
        score = 0.0
        if numeric_tokens(txt):
            score += 2.0 if role not in ("problem", "gap", "limitations") else 0.25
        if s.get("para_id") == item.get("para_id"):
            score += 1.0
        if role and s.get("section") == sec:
            score += 0.5
        if role in _ROLE_CUES and _ROLE_CUES[role].search(txt):
            score += 1.5
        if re.search(r"\b(?:we|our|here|show|shows|shown|found|find|report|reported|demonstrate|demonstrates|indicate|indicates|reveal|reveals|suggest|suggests|result|results|figure|table)\b|\u672c\u6587|\u6211\u4eec|\u7814\u7a76|\u7ed3\u679c|\u8868\u660e|\u53d1\u73b0|\u8bc1\u660e|\u663e\u793a|\u5982\u56fe", txt, re.I):
            score += 0.5
        cands.append((-score, span[0], k, s))
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    out = []
    for allow_trimmed in (False, True):
        for _, _, _, s in cands:
            if len(out) >= max_n:
                break
            body, trimmed = condense(s["text"], limit)
            if trimmed and not allow_trimmed:
                continue
            out.append(make_bullet(body, s["para_id"], s["span"], s["text"], evidence or [], trimmed=trimmed))
        if out:
            break
    return out


def clause_bullets(item, limit, evidence=None, max_n=2, skip_if_full=True, claim_text=None):
    raw = item["text"]
    body0, trimmed0 = condense(raw, limit)
    if skip_if_full and not trimmed0:
        return []
    claim_norm = re.sub(r"\s+", " ", claim_text or "").strip()
    out = []
    for c0, c1 in clauses_of(raw):
        clause = raw[c0:c1]
        if len(clause.strip()) < 12 or display_units(clause) < 24:
            continue
        if claim_norm and re.sub(r"\s+", " ", clause).strip().rstrip(".;,") in claim_norm:
            continue
        if _starts_continuation(clause):
            continue
        cbody, ctrim = condense(clause, limit)
        if ctrim:
            continue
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
    planned = constraints.get("target_slides") or constraints["budget"]
    if lang == "zh":
        sub = "\u6c47\u62a5\u5bf9\u8c61\uff1a%s\uff5c\u7ea6 %s \u5206\u949f\uff5c\u8ba1\u5212 %d \u9875" % (constraints["audience"], mins, planned)
    else:
        sub = "Audience: %s | about %s min | planned %d slides" % (constraints["audience"], mins, planned)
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


def problem_page(index, item, page_id, lang, density, kind, used_spans=None):
    claim, ctrim = condense(item["text"], density["max_claim_units"])
    bullets = clause_bullets(item, density["max_bullet_units"], evidence=item.get("keys", []), max_n=2, claim_text=claim)
    if len(bullets) < 2:
        bullets += support_bullets(index, item, density["max_bullet_units"], evidence=item.get("keys", []), max_n=2 - len(bullets), used_spans=used_spans, role=kind)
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
        bullets.append(make_bullet(body, s["para_id"], s["span"], s["text"], [], trimmed=trimmed))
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


def evidence_page(index, item, inv, page_id, lang, density, changes, used_spans=None):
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
        for b in clause_bullets(item, limit, evidence=item.get("keys", []), max_n=2, claim_text=claim):
            bullets.append(b)
        if len(bullets) < 2:
            bullets.extend(support_bullets(index, item, limit, evidence=item.get("keys", []), max_n=2 - len(bullets), used_spans=used_spans))
        title = ("结果要点（%s）" % sec_label(item["section"], lang)) if lang == "zh" else ("Result point (%s)" % sec_label(item["section"], lang))
        if lang == "zh":
            explain = "本页主张来自 %s %s（span %d-%d）；原文没有直接引用编号图表，因此只做章节定位，不把文本结果包装成图表证据。" % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
            qa = "追问准备：若被问到数据来源，回看 %s %s（span %d-%d）原句；需要图表支撑时再回原文定位相关图注。" % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
        else:
            explain = "The claim comes from %s %s (span %d-%d); no numbered figure or table is cited, so only a section locator is attached and the text result is not dressed up as figure evidence." % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
            qa = "Backup: for provenance go back to %s %s (span %d-%d); locate a figure caption only if a figure is actually cited." % (sec_label(item["section"], lang), item["para_id"], item["span"][0], item["span"][1])
    if not bullets:
        for b in clause_bullets(item, limit, evidence=item.get("keys", []), max_n=2, claim_text=claim):
            bullets.append(b)
    if lang == "zh":
        trans = "承接上一页：本页只讲一个证据主张，右侧列出对应图表类型与原文定位。"
    else:
        trans = "Following the previous slide: this page carries one evidence claim with its figure or table locator."
    return {"id": page_id, "kind": kind, "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": claim_source, "bullets": bullets[:density["max_bullets"]],
            "evidence": ev, "notes_parts": {"transition": trans, "explain": explain, "qa": qa}, "warnings": warnings}


def limitations_page(index, item, page_id, lang, density, changes, used_spans=None):
    claim, ctrim = condense(item["text"], density["max_claim_units"])
    bullets = clause_bullets(item, density["max_bullet_units"], max_n=2, claim_text=claim)
    if len(bullets) < 2:
        bullets += support_bullets(index, item, density["max_bullet_units"], max_n=2 - len(bullets), used_spans=used_spans, role="limitations")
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
        if trimmed and body.startswith("\u2026"):
            body, _ = _trim_to_units(e["text"], max(1, limit - 1))
            body = body.rstrip(" ,;:") + "\u2026"
        key = e.get("primary_key")
        bullets.append(make_bullet(body, e["para_id"], e["span"], e["text"], [key] if key else [], trimmed=trimmed))
        if key and key in inv:
            ev.append(ev_figure(key, inv, "conclusion", e.get("primary_panel") or "", ["bullet:%d" % len(bullets)]))
    if ml.get("limitations") and len(bullets) < density["max_bullets"]:
        lim = ml["limitations"]
        lim_b = clause_bullets(lim, limit, max_n=1)
        if lim_b:
            bullets.append(lim_b[0])
        else:
            body, trimmed = condense(lim["text"], limit)
            if trimmed and body.startswith("\u2026"):
                body, _ = _trim_to_units(lim["text"], max(1, limit - 1))
                body = body.rstrip(" ,;:") + "\u2026"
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
        if trimmed and body.startswith("\u2026"):
            body, _ = _trim_to_units(e["caption"] or label, max(1, room - 1))
            body = body.rstrip(" ,;:") + "\u2026"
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


def _clean_heading(text):
    s = re.sub(r"^\s*#{1,6}\s*", "", text or "")
    s = re.sub(r"[*_`]+", "", s).strip()
    return s


def agenda_page(index, page_id, lang, density):
    heads = []
    for sec in index.get("sections", []):
        if sec.get("canonical") in ("front", "references", "other", "figures"):
            continue
        h = _clean_heading(sec.get("heading", ""))
        if not h or h in [x["text"] for x in heads]:
            continue
        pid = sec.get("para_ids", [None])[0] if sec.get("para_ids") else None
        block = None
        for p in index.get("paragraphs", []):
            if p["id"] == pid or (p["kind"] == "heading" and _clean_heading(p["text"]) == h):
                block = p
                break
        span = [block["start"], block["end"]] if block else None
        quote = block["text"] if block else h
        heads.append({"text": h, "para_id": block["id"] if block else "", "span": span, "quote": quote,
                      "section": sec.get("canonical", "other")})
    if len(heads) < 3:
        return None
    lim = max(2, density["max_bullets"])
    first = heads[0]
    rest = heads[1:lim + 1]
    claim, ctrim = condense(first["text"], density["max_claim_units"])
    claim_source = {"para_id": first["para_id"], "span": first["span"], "quote": first["quote"], "section": first["section"]}
    bullets = []
    for h in rest:
        body, trimmed = condense(h["text"], density["max_bullet_units"])
        bullets.append(make_bullet(body, h["para_id"], h["span"], h["quote"], [], trimmed=trimmed))
    ev = [{"type": "section", "section": first["section"], "para_id": first["para_id"], "span": first["span"],
           "quote": first["quote"], "role": "primary", "kind": "text"}]
    for h in rest:
        ev.append({"type": "section", "section": h["section"], "para_id": h["para_id"], "span": h["span"],
                   "quote": h["quote"], "role": "agenda", "kind": "text"})
    title = "\u6c47\u62a5\u5927\u7eb2" if lang == "zh" else "Outline"
    ids = "\u3001".join(h["para_id"] or "-" for h in heads[:lim + 1])
    if lang == "zh":
        trans = "\u627f\u63a5\u9996\u9875\uff1a\u5148\u7ed9\u51fa\u8bba\u6587\u7ae0\u8282\u987a\u5e8f\uff0c\u8ba9\u542c\u4f17\u77e5\u9053\u63a5\u4e0b\u6765\u7684\u8bb2\u89e3\u8def\u5f84\u3002"
        explain = "\u6765\u6e90\u8bf4\u660e\uff1a\u672c\u9875\u6761\u76ee\u76f4\u63a5\u53d6\u81ea\u8bba\u6587\u5404\u7ae0\u8282\u6807\u9898\uff08%s\uff09\uff0c\u4e0d\u65b0\u589e\u4e3b\u9898\u3002" % ids
        qa = "\u8ffd\u95ee\u51c6\u5907\uff1a\u82e5\u88ab\u95ee\u5230\u62a5\u544a\u7ed3\u6784\uff0c\u6309\u7ae0\u8282\u6807\u9898\u56de\u6307\u539f\u6587\u5bf9\u5e94\u6bb5\u843d\uff1b\u8282\u9009\u4e0d\u4ee3\u8868\u5220\u53bb\u539f\u6587\u5185\u5bb9\u3002"
    else:
        trans = "Following the title slide: show the paper section order so the audience knows the path of the talk."
        explain = "Provenance: every entry is taken directly from a paper section heading (%s); no new topic is added." % ", ".join(h["para_id"] or "-" for h in heads[:lim + 1])
        qa = "Backup: if asked about structure, map each heading back to its paragraph; omitting a section here does not remove it from the paper."
    return {"id": page_id, "kind": "agenda", "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": claim_source, "bullets": bullets[:lim], "evidence": ev,
            "notes_parts": {"transition": trans, "explain": explain, "qa": qa},
            "warnings": ["claim_condensed"] if ctrim else []}


def _pick_sentences(index, sections, used_spans, min_chars, need_digit, limit):
    chosen = []
    for s in index.get("sentences", []):
        if s.get("section") not in sections:
            continue
        span = tuple(s.get("span") or [])
        if not span or span in used_spans:
            continue
        txt = (s.get("text") or "").strip()
        if len(txt) < min_chars:
            continue
        if need_digit and not re.search(r"\d", txt):
            continue
        chosen.append({"para_id": s["para_id"], "span": s["span"], "text": s["text"], "section": s["section"]})
        if len(chosen) >= limit:
            break
    return chosen


def _text_result_page(page_id, kind, sentences, lang, density, title_zh, title_en, zh_note, en_note):
    if len(sentences) < 3:
        return None
    lim = max(2, density["max_bullets"])
    first = sentences[0]
    claim, ctrim = condense(first["text"], density["max_claim_units"])
    claim_source = {"para_id": first["para_id"], "span": first["span"], "quote": first["text"], "section": first["section"]}
    bullets = []
    rest = sentences[1:lim + 1]
    for s in rest:
        body, trimmed = condense(s["text"], density["max_bullet_units"])
        bullets.append(make_bullet(body, s["para_id"], s["span"], s["text"], [], trimmed=trimmed))
    ev = [ev_section(first, "primary")]
    for s in rest:
        ev.append(ev_section(s, "supporting"))
    title = title_zh if lang == "zh" else title_en
    if lang == "zh":
        trans = zh_note[0]
        explain = zh_note[1] % (first["para_id"], first["span"][0], first["span"][1])
        qa = zh_note[2] % (first["para_id"], first["span"][0], first["span"][1])
    else:
        trans = en_note[0]
        explain = en_note[1] % (first["para_id"], first["span"][0], first["span"][1])
        qa = en_note[2] % (first["para_id"], first["span"][0], first["span"][1])
    return {"id": page_id, "kind": kind, "title": title, "title_full": title, "title_shortened": False,
            "claim": claim, "claim_source": claim_source, "bullets": bullets[:lim], "evidence": ev,
            "notes_parts": {"transition": trans, "explain": explain, "qa": qa},
            "warnings": ["claim_condensed"] if ctrim else []}


def _pick_extra_sentences(index, sections, used_spans, min_chars, need_digit, lim):
    sents = _pick_sentences(index, sections, used_spans, min_chars, need_digit, lim)
    if len(sents) >= 3:
        return sents
    seen = set(tuple(s["span"]) for s in sents)
    for s in _pick_sentences(index, sections, set(), min_chars, need_digit, lim):
        if tuple(s["span"]) not in seen:
            sents.append(s)
            seen.add(tuple(s["span"]))
        if len(sents) >= lim:
            break
    return sents


def quantities_page(index, ml, lang, density, used_spans):
    lim = max(3, density["max_bullets"]) + 1
    sents = _pick_extra_sentences(index, ("results", "discussion", "abstract", "conclusion"), used_spans, 25, True, lim)
    return _text_result_page(
        "quantities", "quantities", sents, lang, density, "\u5173\u952e\u6570\u636e", "Key numbers",
        ("\u627f\u63a5\u8bc1\u636e\u9875\uff1a\u628a\u6563\u89c1\u4e8e\u7ed3\u679c\u4e0e\u8ba8\u8bba\u4e2d\u7684\u5173\u952e\u6570\u503c\u96c6\u4e2d\u4e00\u9875\uff0c\u4fbf\u4e8e\u5bf9\u7167\u8bb0\u5fc6\u3002",
         "\u6765\u6e90\u8bf4\u660e\uff1a\u672c\u9875\u6570\u503c\u53d6\u81ea %s\uff08span %d-%d\uff09\u7b49\u539f\u53e5\uff0c\u5355\u4f4d\u4e0e\u6709\u6548\u4f4d\u4e0e\u539f\u6587\u4e00\u81f4\u3002",
         "\u8ffd\u95ee\u51c6\u5907\uff1a\u82e5\u88ab\u8981\u6c42\u6838\u5bf9\u6570\u503c\uff0c\u56de\u770b %s\uff08span %d-%d\uff09\u53ca\u5176\u4ed6\u5f15\u7528\u53e5\uff0c\u4e0d\u505a\u6362\u7b97\u3002"),
        ("Following the evidence pages: collect key numbers reported across results and discussion for comparison.",
         "Provenance: numbers on this slide come from source sentences such as %s (span %d-%d); units and significant digits are unchanged.",
         "Backup: if asked to verify a number, return to %s (span %d-%d) and the other cited sentences; no conversion is applied."))


def discussion_page(index, ml, lang, density, used_spans):
    lim = max(3, density["max_bullets"]) + 1
    sents = _pick_extra_sentences(index, ("discussion", "limitations", "conclusion"), used_spans, 40, False, lim)
    return _text_result_page(
        "discussion", "discussion", sents, lang, density, "\u8ba8\u8bba\u4e0e\u5c55\u671b", "Discussion",
        ("\u627f\u63a5\u7ed3\u8bba\uff1a\u8865\u5145\u8bba\u6587\u5bf9\u7ed3\u679c\u7684\u89e3\u91ca\u4e0e\u9002\u7528\u8fb9\u754c\uff0c\u4fdd\u6301\u4e0e\u4e3b\u7ebf\u4e00\u81f4\u3002",
         "\u6765\u6e90\u8bf4\u660e\uff1a\u7ecf\u9009\u81ea %s\uff08span %d-%d\uff09\u7b49\u8ba8\u8bba\u53e5\uff0c\u672a\u52a0\u5165\u8bba\u6587\u672a\u62a5\u544a\u7684\u63a8\u65ad\u3002",
         "\u8ffd\u95ee\u51c6\u5907\uff1a\u82e5\u88ab\u8ffd\u95ee\u673a\u7406\u6216\u8fb9\u754c\uff0c\u56de\u770b %s\uff08span %d-%d\uff09\u539f\u53e5\uff1b\u8d85\u51fa\u539f\u6587\u7684\u5185\u5bb9\u6807\u660e\u4e3a\u4e2a\u4eba\u5224\u65ad\u3002"),
        ("Following the conclusion: add the paper's own discussion of results and scope, staying on the mainline.",
         "Provenance: selected from discussion sentences such as %s (span %d-%d); no inference beyond the paper is added.",
         "Backup: if asked about mechanism or scope, quote %s (span %d-%d); label anything beyond the source as the presenter's own view."))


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
    target = constraints.get("target_slides")
    used_spans = set()
    for role in ("problem", "gap", "method", "limitations", "conclusion"):
        it = ml.get(role)
        if it and it.get("span"):
            used_spans.add(tuple(it["span"]))
    for it in ml["evidence"]:
        if it.get("span"):
            used_spans.add(tuple(it["span"]))
    if index.get("title_span"):
        used_spans.add(tuple(index["title_span"]))
    n_ev = len(ml["evidence"])
    fixed = 1 + sum(1 for r in ("problem", "gap", "method", "limitations", "conclusion") if ml.get(r))
    quota = min(n_ev, max(1, budget - fixed)) if n_ev else 0
    if n_ev > quota:
        warnings.append({"code": "evidence_pages_omitted_due_to_budget", "available": n_ev, "used": quota})
    specs = [("title", None)]
    if ml.get("problem"):
        specs.append(("problem", None))
    if ml.get("gap"):
        specs.append(("gap", None))
    if ml.get("method"):
        specs.append(("method", None))
    for e in ml["evidence"][:quota]:
        specs.append(("evidence", e))
    if ml.get("limitations"):
        specs.append(("limitations", None))
    if ml.get("conclusion"):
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
    if target is None and len(specs) < budget:
        specs.append(("backup", None))
    pages = []
    extras_used = []

    def add_page(kind, payload=None):
        pid = "s%02d" % (len(pages) + 1)
        if kind == "title":
            pg = title_page(index, constraints, density, lang, pid, changes)
        elif kind in ("problem", "gap"):
            pg = problem_page(index, ml[kind], pid, lang, density, kind, used_spans=used_spans)
        elif kind == "method":
            pg = method_page(index, ml, inv, pid, lang, density, changes)
        elif kind == "evidence":
            pg = evidence_page(index, payload, inv, pid, lang, density, changes, used_spans=used_spans)
        elif kind == "limitations":
            pg = limitations_page(index, ml["limitations"], pid, lang, density, changes, used_spans=used_spans)
        elif kind == "conclusion":
            pg = conclusion_page(index, ml, inv, pid, lang, density, changes)
        elif kind == "agenda":
            pg = agenda_page(index, pid, lang, density)
        elif kind == "quantities":
            pg = quantities_page(index, ml, lang, density, used_spans)
        elif kind == "discussion":
            pg = discussion_page(index, ml, lang, density, used_spans)
        else:
            pg = backup_page(index, pid, lang, density)
        if pg is None:
            return False
        pg["index"] = len(pages) + 1
        pg["notes"] = assemble_notes(pg["notes_parts"], lang)
        pg["notes_stats"] = {"chars": len(pg["notes"]),
                             "trigram_dup": notes_trigram_dup(pg["notes"], page_text(pg))}
        srcs = [pg.get("claim_source")] + [b.get("source") for b in pg.get("bullets", []) if not b.get("meta") and b.get("source")]
        for cs in srcs:
            if cs and cs.get("span"):
                used_spans.add(tuple(cs["span"]))
        pages.append(pg)
        return True

    for kind, payload in specs:
        add_page(kind, payload)
    if target is not None:
        for kind in ("agenda", "quantities", "discussion"):
            if len(pages) >= target:
                break
            if add_page(kind):
                extras_used.append(kind)
        if len(pages) < target and not any(pg["kind"] == "backup" for pg in pages):
            add_page("backup")
        if len(pages) < target:
            warnings.append({"code": "slide_count_target_shortfall", "target": target, "produced": len(pages)})
        if extras_used:
            changes.append({"code": "extras_added_for_target", "kinds": extras_used, "target": target})
    order = {"title": 0, "agenda": 1, "problem": 2, "gap": 3, "method": 4, "evidence": 5, "text_evidence": 5,
             "quantities": 6, "discussion": 7, "limitations": 8, "conclusion": 9, "backup": 10}
    if target is not None:
        pages.sort(key=lambda p: (order.get(p.get("kind"), 6), p.get("index", 0)))
    paper_short = index.get("title") or index["source"]["name"]
    paper_short, _ = shorten_title(paper_short, 44)
    total = len(pages)
    for i, pg in enumerate(pages, 1):
        pg["index"] = i
        pg["footer"] = template["footer_format"].format(paper=paper_short, page=i, total=total)
    for i in range(len(pages) - 1):
        pg = pages[i]
        nxt = pages[i + 1]
        t = ("\u4e0b\u4e00\u9875\uff1a\u300c%s\u300d\u3002" % nxt["title"]) if lang == "zh" else ("Next slide: \"%s\"." % nxt["title"])
        pg["notes_parts"]["transition"] = pg["notes_parts"]["transition"] + " " + t
        pg["notes"] = assemble_notes(pg["notes_parts"], lang)
        pg["notes_stats"] = {"chars": len(pg["notes"]), "trigram_dup": notes_trigram_dup(pg["notes"], page_text(pg))}
    mainline_gaps = [{"code": "mainline_role_missing", "role": role,
                      "detail": "no sentence matched the %s role; no page or claim was fabricated" % role}
                     for role in ml.get("gaps", [])]
    outline = {"schema": OUTLINE_SCHEMA, "version": VERSION, "case_id": case_id, "language": lang,
               "constraints": {"minutes": constraints["minutes"], "max_slides": constraints["max_slides"],
                               "target_slides": target, "budget": budget, "audience": constraints["audience"],
                               "sources": constraints.get("sources", {}),
                               "slide_count_satisfied": (len(pages) == target) if target is not None else (constraints["max_slides"] is None or len(pages) <= constraints["max_slides"])},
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
