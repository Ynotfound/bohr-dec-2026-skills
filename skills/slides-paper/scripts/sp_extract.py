"""slides-paper: paper loading, structure parsing, evidence index and mainline extraction.

Pure standard library (3.10+), offline and deterministic. Every span and quote refers
to the normalized paper text (see norm_text); verify re-reads the source and re-slices.
"""
import hashlib
import html
import io
import json
import re
import zipfile
import zlib

SCHEMA = "slides-paper.paper-index/1"


class LoadError(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def norm_text(raw):
    t = str(raw).replace("\r\n", "\n").replace("\r", "\n")
    for ch in ("\u00a0", "\u2007", "\u2009", "\u202f", "\u3000"):
        t = t.replace(ch, " ")
    t = t.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    return t


def display_units(s):
    total = 0
    for ch in s:
        if ch.isspace():
            continue
        total += 2 if ord(ch) >= 0x2E80 else 1
    return total


def has_cjk(s):
    return any(ord(c) >= 0x2E80 for c in s)


def detect_language(text):
    cjk = sum(1 for c in text if ord(c) >= 0x2E80)
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    if cjk == 0:
        return "en"
    if latin == 0:
        return "zh"
    return "zh" if cjk * 3 >= latin else "en"


def decode_text(data):
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace"), "utf-8-sig"
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16", "replace"), "utf-16"
    for enc in ("utf-8", "gb18030"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", "replace"), "latin-1"


def _pdf_unescape(s):
    out = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        i += 1
        if i >= n:
            break
        c = s[i]
        if c in "nrtbf":
            out.append({"n": "\n", "r": "\n", "t": " ", "b": "", "f": ""}[c])
            i += 1
        elif c in "()\\":
            out.append(c)
            i += 1
        elif c.isdigit():
            j = i
            while j < n and j < i + 3 and s[j].isdigit():
                j += 1
            try:
                out.append(chr(int(s[i:j], 8)))
            except ValueError:
                pass
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


_PDF_TOKEN_RE = re.compile(r"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>")
_PDF_OP_RE = re.compile(
    r"(\[(?:(?:\((?:\\.|[^\\()])*\))|(?:<[0-9A-Fa-f\s]+>)|[\s\-+0-9.])*\]\s*TJ)"
    r"|((?:\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>)\s*(?:Tj|'|\"))"
    r"|(T\*|ET|Td|TD|Tm|'|\")")


def _cmap_put(maps, lens, src_hex, dst_hex, code=None):
    try:
        sl = max(1, len(src_hex) // 2)
        key = (sl, int(src_hex, 16) if code is None else code)
        dh = dst_hex if len(dst_hex) % 2 == 0 else dst_hex + "0"
        txt = bytes.fromhex(dh).decode("utf-16-be", "replace") if dh else ""
        if sl not in lens:
            lens.add(sl)
        if txt:
            maps[key] = txt
    except Exception:
        return


def _pdf_cmap_map(data):
    maps = {}
    lens = set()
    for m in re.finditer(rb"stream\r?\n", data):
        end = data.find(b"endstream", m.end())
        if end < 0:
            continue
        raw = data[m.end():end]
        dec = None
        for cand in (raw, raw.rstrip(b"\r\n")):
            try:
                dec = zlib.decompress(cand)
                break
            except Exception:
                continue
        if dec is None:
            dec = raw
        if b"beginbfchar" not in dec and b"beginbfrange" not in dec:
            continue
        cs = dec.decode("latin-1", "ignore")
        for blk in re.findall(r"beginbfchar(.*?)endbfchar", cs, re.S):
            for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
                _cmap_put(maps, lens, src, dst)
        for blk in re.findall(r"beginbfrange(.*?)endbfrange", cs, re.S):
            for m2 in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(<[0-9A-Fa-f]+>|\[[^\]]*\])", blk):
                lo, hi, dst = m2.group(1), m2.group(2), m2.group(3)
                try:
                    a, b = int(lo, 16), int(hi, 16)
                except ValueError:
                    continue
                if b < a or b - a > 4095:
                    continue
                if dst.startswith("["):
                    for off, hx in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", dst)):
                        if a + off <= b:
                            _cmap_put(maps, lens, lo, hx, a + off)
                else:
                    hx = dst.strip("<>")
                    if not hx:
                        continue
                    try:
                        base = int(hx, 16)
                    except ValueError:
                        continue
                    width = len(hx)
                    for off in range(0, b - a + 1):
                        _cmap_put(maps, lens, lo, ("%0*x" % (width, base + off)), a + off)
    return maps, tuple(sorted(lens, reverse=True))


def _cmap_decode(raw, cmap):
    maps, lens = cmap
    out = []
    i = 0
    n = len(raw)
    while i < n:
        hit = False
        for L in lens:
            if i + L <= n:
                key = (L, int.from_bytes(raw[i:i + L], "big"))
                if key in maps:
                    out.append(maps[key])
                    i += L
                    hit = True
                    break
        if not hit:
            out.append(chr(raw[i]))
            i += 1
    return "".join(out)


def _pdf_decode_token(tok, cmap):
    tok = tok.strip()
    if tok.startswith("<"):
        hx = re.sub(r"[^0-9A-Fa-f]", "", tok[1:-1])
        if len(hx) % 2:
            hx += "0"
        try:
            raw = bytes.fromhex(hx)
        except ValueError:
            raw = b""
        if not raw:
            return ""
        if cmap and cmap[0]:
            return _cmap_decode(raw, cmap)
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("latin-1", "replace")
    return _pdf_unescape(tok[1:-1])


def _pdf_text_ops(dec, cmap=None):
    s = dec.decode("latin-1", "ignore")
    out = []
    for m in _PDF_OP_RE.finditer(s):
        g = m.group(0)
        if m.group(3):
            out.append("\n")
            continue
        if m.group(1):
            parts = [_pdf_decode_token(t, cmap) for t in _PDF_TOKEN_RE.findall(m.group(1))]
            out.append("".join(parts) + " ")
            continue
        parts = [_pdf_decode_token(t, cmap) for t in _PDF_TOKEN_RE.findall(g)]
        op = g.rstrip()[-1:]
        out.append("".join(parts) + ("\n" if op in ("'", '"') else " "))
    txt = "".join(out)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r"\n\s*\n+", "\n", txt)
    return txt.strip()


def pdf_extract(data):
    info = {"encrypted": bool(re.search(rb"/Encrypt\b", data)),
            "pages": len(re.findall(rb"/Type\s*/Page\b", data))}
    if info["encrypted"]:
        return None, info
    cmap = _pdf_cmap_map(data)
    info["cmap_entries"] = len(cmap[0])
    chunks = []
    for m in re.finditer(rb"stream\r?\n", data):
        end = data.find(b"endstream", m.end())
        if end < 0:
            continue
        raw = data[m.end():end]
        dec = None
        for cand in (raw, raw.rstrip(b"\r\n")):
            try:
                dec = zlib.decompress(cand)
                break
            except Exception:
                continue
        if dec is None:
            if b"Tj" not in raw and b"TJ" not in raw and b"'" not in raw:
                continue
            dec = raw
        elif b"Tj" not in dec and b"TJ" not in dec and b"'" not in dec:
            continue
        chunks.append(_pdf_text_ops(dec, cmap))
    info["streams"] = len(chunks)
    text = "\n\n".join(c for c in chunks if c.strip())
    return text, info


def text_quality(text):
    t = (text or "").strip()
    if not t:
        return 0.0
    good = 0
    for ch in t:
        if ch.isalnum() or ch.isspace() or ch in ".,;:()[]%+-/='\"_*&":
            good += 1
    alpha = sum(1 for ch in t if ch.isalpha())
    if alpha < 8:
        return 0.0
    words = re.findall(r"[A-Za-z]{2,}|[\u4e00-\u9fff]", t)
    return round((good / float(len(t))) * min(1.0, len(words) / 20.0), 3)


def docx_extract(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        xml = zf.read("word/document.xml").decode("utf-8", "replace")
    except Exception:
        return None
    paras = []
    for pm in re.finditer(r"<w:p\b[^>]*>(.*?)</w:p>", xml, re.S):
        block = pm.group(1)
        style = re.search(r"<w:pStyle\b[^>]*w:val=['\"]([^'\"]+)['\"]", block)
        texts = re.findall(r"<w:t\b[^>]*>(.*?)</w:t>", block, re.S)
        line = html.unescape("".join(texts)).strip()
        if not line:
            continue
        st = (style.group(1) if style else "").lower()
        if st == "title":
            paras.append("# " + line)
        elif st.startswith("heading") or st.startswith("\u6807\u9898"):
            num = re.search(r"(\d+)", st)
            lvl = min(6, max(1, int(num.group(1)))) if num else 1
            paras.append("#" * lvl + " " + line)
        else:
            paras.append(line)
    return norm_text("\n\n".join(paras))


def load_paper_source(path):
    with open(path, "rb") as f:
        data = f.read()
    if not data.strip():
        raise LoadError("paper_empty", "paper file is empty")
    low = path.lower()
    if data[:5] == b"%PDF-" or low.endswith(".pdf"):
        text, info = pdf_extract(data)
        if text is None:
            raise LoadError("pdf_encrypted", "PDF is encrypted; decrypt it or provide a text version")
        if len(text.strip()) < 80:
            raise LoadError("pdf_text_unavailable", "PDF has no usable text layer; convert it with the environment pdf-text-tool/ocr-tool and pass the resulting text")
        if text_quality(text) < 0.4:
            raise LoadError("pdf_naive_weak", "PDF text layer decoded weakly; use the environment pdf-text-tool/ocr-tool for a cleaner extract")
        text = norm_text(text)
        return {"text": text, "encoding": "pdf-streams", "parse_mode": "pdf_naive", "pdf_info": info,
                "notes": ["pdf_naive extraction: layout, sub/superscripts and figure images are not preserved; cross-check quotes against the PDF"]}
    if low.endswith(".docx"):
        dtext = docx_extract(data)
        if dtext is None:
            raise LoadError("docx_unreadable", "cannot read docx word/document.xml")
        if not dtext.strip():
            raise LoadError("paper_empty", "docx has no paragraph text")
        return {"text": dtext, "encoding": "docx-xml", "parse_mode": "docx_markdown", "pdf_info": None,
                "notes": ["docx text extracted from word/document.xml; tables and images are not parsed"]}
    if b"\x00" in data[:4096]:
        raise LoadError("binary_input", "file looks binary and is not a PDF")
    if low.endswith(".json"):
        try:
            obj = json.loads(data.decode("utf-8-sig"))
        except Exception as exc:
            raise LoadError("paper_json_invalid", "cannot parse JSON paper: %s" % exc)
        text = None
        if isinstance(obj, dict):
            for key in ("text", "paper", "content", "body", "full_text"):
                if isinstance(obj.get(key), str):
                    text = obj[key]
                    break
        elif isinstance(obj, str):
            text = obj
        if not text:
            raise LoadError("paper_json_no_text", "JSON paper has no text/paper/content field")
        text = norm_text(text)
        if not text.strip():
            raise LoadError("paper_empty", "paper text is empty")
        return {"text": text, "encoding": "utf-8", "parse_mode": "json", "pdf_info": None, "notes": []}
    raw, enc = decode_text(data)
    text = norm_text(raw)
    if not text.strip():
        raise LoadError("paper_empty", "paper text is empty after decoding")
    mode = "markdown" if low.endswith(".md") else ("latex" if low.endswith(".tex") else "text")
    return {"text": text, "encoding": enc, "parse_mode": mode, "pdf_info": None, "notes": []}


SEC_RULES = [
    ("abstract", (r"abstract", r"摘\s*要", r"\bsummary\b")),
    ("introduction", (r"introduction", r"\bbackground\b", r"related work", r"引\s*言", r"前\s*言", r"背\s*景", r"相关工作")),
    ("methods", (r"method", r"materials", r"experimental", r"procedure", r"方\s*法", r"材\s*料", r"实\s*验")),
    ("results", (r"result", r"结\s*果")),
    ("discussion", (r"discussion", r"讨\s*论")),
    ("limitations", (r"limitation", r"局\s*限")),
    ("conclusion", (r"conclusion", r"concluding", r"outlook", r"结\s*论", r"总\s*结")),
    ("figures", (r"figure", r"caption", r"图\s*表", r"图表")),
    ("references", (r"reference", r"bibliograph", r"参考文献")),
    ("acknowledgements", (r"acknowledg", r"致\s*谢")),
    ("supplementary", (r"supplement", r"附\s*录")),
]

_CAP_STRIP = re.compile(r"^[\s>*_`#]+")
_SEP = r"\s*(?:[*_`]+\s*)?(?:[.:：．]|-)\s*(?:[*_`]+\s*)?"
_CAP_SUPP = re.compile(r"^(?:(?:Fig(?:ure)?s?\.?|图)\s*(S[0-9]+)|(?:Table|表)\s*(S[0-9]+))(?![0-9A-Za-z])" + _SEP + r"(.*)$", re.I | re.S)
_CAP_FIG = re.compile(r"^(Fig(?:ure)?s?\.?|图)\s*([0-9]+)(?![0-9])" + _SEP + r"(.*)$", re.I | re.S)
_CAP_TAB = re.compile(r"^(Table|表)\s*([0-9]+)(?![0-9])" + _SEP + r"(.*)$", re.I | re.S)
_CAP_ZH_FIG = re.compile(r"^(图)\s*([0-9]+)\s+(.{2,})$")
_CAP_ZH_TAB = re.compile(r"^(表)\s*([0-9]+)\s+(.{2,})$")
_ZH_MENTION_VERBS = ("展示", "显示", "给出", "表明", "说明", "列出", "汇总", "总结", "可见", "比较", "对比")
_HEAD_MD = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_HEAD_LATEX = re.compile(r"^\s*\\(?:sub)*section\*?\{([^{}]+)\}\s*$")
_HEAD_EN = re.compile(r"^\s*(Abstract|Introduction|Background|Related Work|Materials and Methods|Methods|Experimental(?: Section)?|Results and Discussion|Results|Discussion|Limitations|Conclusion|Conclusions|References|Acknowledg(?:e)?ments?)\s*$", re.I)
_HEAD_ZH = re.compile(r"^\s*(?:[一二三四五六七八九十]+[、.]\s*)?(摘\s*要|引\s*言|前\s*言|背\s*景|相关工作|方\s*法|材料与方法|实验方法|实验结果|结果与讨论|结果与分析|结\s*果|讨\s*论|局\s*限(?:性)?|结\s*论|总\s*结|参考文献|致\s*谢)\s*$")
_HEAD_NUM = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,2})[.)]?\s+([A-Z][A-Za-z][^.!?;:\n]{1,60})$")


def canon_section(title):
    low = re.sub(r"^[\d.\s]+", "", title.strip().lower())
    for canon, pats in SEC_RULES:
        for p in pats:
            if re.search(p, low):
                return canon
    return "other"


def heading_of(line):
    m = _HEAD_MD.match(line)
    if m:
        return len(m.group(1)), m.group(2).strip()
    m = _HEAD_LATEX.match(line)
    if m:
        return 1, m.group(1).strip()
    m = _HEAD_ZH.match(line)
    if m:
        return 1, m.group(1).strip()
    if _HEAD_EN.match(line):
        return 1, line.strip()
    m = _HEAD_NUM.match(line)
    if m:
        body = line.strip()
        if not (_CAP_FIG.match(body) or _CAP_TAB.match(body) or _CAP_SUPP.match(body)):
            return 1, m.group(2).strip()
    return None


def _clean_md(s):
    s = re.sub(r"\*\*|__|`", "", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_blocks(text):
    lines = []
    pos = 0
    for ln in text.split("\n"):
        lines.append((pos, pos + len(ln), ln))
        pos += len(ln) + 1
    blocks = []
    sections = [{"canonical": "front", "heading": "", "para_ids": [], "level": 0}]
    cur = {"pid": 0, "hid": 0, "sec_idx": 0}
    buf = []

    def trim_span(start, end):
        raw = text[start:end]
        s = start + (len(raw) - len(raw.lstrip()))
        e = start + len(raw.rstrip())
        return s, e

    def add_block(kind, start, end, extra=None):
        s, e = trim_span(start, end)
        if e <= s:
            return None
        sec = sections[cur["sec_idx"]]
        if kind == "heading":
            cur["hid"] += 1
            bid = "h%03d" % cur["hid"]
        else:
            cur["pid"] += 1
            bid = "p%03d" % cur["pid"]
        b = {"id": bid, "kind": kind, "section": sec["canonical"], "heading": sec["heading"],
             "sec_idx": cur["sec_idx"], "text": text[s:e], "start": s, "end": e}
        if extra:
            b.update(extra)
        blocks.append(b)
        if kind != "heading":
            sec["para_ids"].append(bid)
        return b

    def push_para():
        if not buf:
            return
        start, end = buf[0][0], buf[-1][1]
        buf.clear()
        add_block("para", start, end)

    i = 0
    n = len(lines)
    while i < n:
        ls, le, ln = lines[i]
        st = ln.strip()
        if not st:
            push_para()
            i += 1
            continue
        if st.startswith("|") and st.endswith("|"):
            push_para()
            j = i
            while j < n and lines[j][2].strip().startswith("|"):
                j += 1
            add_block("table", lines[i][0], lines[j - 1][1])
            i = j
            continue
        h = heading_of(ln)
        if h:
            push_para()
            level, htext = h
            canon = canon_section(htext)
            first_h1 = cur["sec_idx"] == 0 and not sections[0]["heading"] and level == 1
            if first_h1:
                canon = "front"
            sections.append({"canonical": canon, "heading": htext, "para_ids": [], "level": level})
            cur["sec_idx"] = len(sections) - 1
            add_block("heading", ls, le, {"level": level, "heading_text": htext})
            i += 1
            continue
        buf.append((ls, le))
        i += 1
    push_para()
    return blocks, [s for s in sections if s["heading"] or s["para_ids"]]


_ABBREV = {"fig", "figs", "figure", "figures", "table", "tables", "eq", "eqs", "ref", "refs", "al",
           "e.g", "i.e", "vs", "approx", "no", "dr", "prof", "mr", "ms", "mrs", "sec", "sect",
           "vol", "pp", "ed", "eds", "ca", "resp", "min", "max", "cf", "etc", "st", "mt", "inc", "ltd", "co"}


def _is_abbrev(text, start, dot_idx):
    left = text[start:dot_idx]
    m = re.search(r"([A-Za-z][A-Za-z.]*)$", left)
    if not m:
        return False
    word = m.group(1).lower().strip(".")
    if word in _ABBREV:
        return True
    return bool(re.fullmatch(r"(?:[a-z]\.)+[a-z]", word))


def split_sentences(text, base=0):
    res = []
    n = len(text)
    start = 0
    i = 0
    while i < n:
        ch = text[i]
        if ch in ".!?。！？":
            j = i + 1
            while j < n and text[j] in "”\"')]）】":
                j += 1
            if ch == "." and _is_abbrev(text, start, i):
                i += 1
                continue
            if ch == "." and i + 1 < n and text[i + 1].isdigit():
                i += 1
                continue
            if j >= n or text[j].isspace() or ord(text[j]) >= 0x2E80:
                seg = text[start:j]
                if seg.strip():
                    s0 = base + start + (len(seg) - len(seg.lstrip()))
                    e0 = base + j - (len(seg) - len(seg.rstrip()))
                    res.append((s0, e0))
                start = j
                i = j
                continue
        i += 1
    seg = text[start:n]
    if seg.strip():
        s0 = base + start + (len(seg) - len(seg.lstrip()))
        e0 = base + n - (len(seg) - len(seg.rstrip()))
        res.append((s0, e0))
    return res


def _panels_and_lead(body):
    ms = list(re.finditer(r"(?:^|\s)\(([a-zA-Z])\)\s*", body))
    panels = {}
    for idx, m in enumerate(ms):
        p = m.group(1).lower()
        end = ms[idx + 1].start() if idx + 1 < len(ms) else len(body)
        seg = body[m.end():end].strip()
        if seg:
            panels[p] = seg
    lead = body[:ms[0].start()].strip() if ms else body.strip()
    return panels, lead


def match_caption(block):
    if block.get("kind") != "para":
        return None
    txt = block["text"]
    if len(txt) > 900:
        return None
    head = _CAP_STRIP.sub("", txt)
    m = _CAP_SUPP.match(head)
    if m:
        num = m.group(1) or m.group(2)
        prefix = "fig" if m.group(1) else "table"
        return {"kind": "supplementary", "key": "supp:%s:%s" % (prefix, num),
                "label": ("Fig. S" if prefix == "fig" else "Table S") + num,
                "body": (m.group(3) or "").strip(), "panels": {}, "lead": ""}
    for rx, kind, keypre, labelpre in ((_CAP_FIG, "figure", "fig:", "Figure "), (_CAP_TAB, "table", "table:", "Table ")):
        m = rx.match(head)
        if m:
            body = (m.group(3) or "").strip()
            if m.group(1) == "\u56fe" or m.group(1) == "\u8868":
                if not body:
                    return None
            panels, lead = _panels_and_lead(body) if kind == "figure" else ({}, body)
            return {"kind": kind, "key": keypre + m.group(2), "label": labelpre + m.group(2),
                    "body": body, "panels": panels, "lead": lead}
    if len(txt) <= 260:
        for rx, kind, keypre, labelpre in ((_CAP_ZH_FIG, "figure", "fig:", "Figure "), (_CAP_ZH_TAB, "table", "table:", "Table ")):
            m = rx.match(head)
            if m and not any(m.group(3).startswith(v) for v in _ZH_MENTION_VERBS):
                body = m.group(3).strip()
                panels, lead = _panels_and_lead(body) if kind == "figure" else ({}, body)
                return {"kind": kind, "key": keypre + m.group(2), "label": labelpre + m.group(2),
                        "body": body, "panels": panels, "lead": lead}
    return None


_SCHEM_MARKERS = ("schematic", "示意", "not experimental", "illustration", "流程图", "原理", "workflow", "concept diagram")
_DATA_MARKERS = ("measured", "measurement", "data", "curve", "spectra", "spectrum", "response", "kinetic", "cycling",
                 "rate performance", "conductivity", "retention", "distribution", "comparison of", "result",
                 "测量", "曲线", "数据", "性能", "对比", "分布", "统计", "结果", "容量")


def classify_caption(kind, caption):
    if kind == "table":
        return "data"
    low = caption.lower()
    if any(k in low for k in _SCHEM_MARKERS):
        return "schematic"
    if any(k in low for k in _DATA_MARKERS):
        return "data"
    if re.search(r"\d", re.sub(r"^\D*\d+", "", caption)):
        return "data"
    return "unknown"


def canonical_label(key, lang="en"):
    typ, _, num = key.partition(":")
    if lang == "zh":
        return ("图 " if typ == "fig" else "表 ") + num
    return ("Fig. " if typ == "fig" else "Table ") + num


_M_ENG_FIG = re.compile(r"(?:\bFigs?\.?|\bFigures?)\s*([0-9]+[a-z]?(?:\s*(?:,|and|&)\s*[0-9]+[a-z]?)*)", re.I)
_M_ZH_FIG = re.compile(r"(?<![试意地企版草])图\s*([0-9]+[a-z]?(?:\s*(?:、|和|与|及)\s*[0-9]+[a-z]?)*)")
_M_ENG_TAB = re.compile(r"(?:\bTables?\.?|\bTab\.?)\s*([0-9]+(?:\s*(?:,|and|&)\s*[0-9]+)*)", re.I)
_M_ZH_TAB = re.compile(r"(?<![列发代外])表\s*([0-9]+(?:\s*(?:、|和|与|及)\s*[0-9]+)*)")
_M_SUPP_ENG = re.compile(r"(?:\bFigs?\.?|\bFigures?|\bTables?\.?)\s*(S[0-9]+)", re.I)
_M_SUPP_ZH = re.compile(r"(?:图|表)\s*(S[0-9]+)", re.I)


def _expand_mention_list(raw):
    out = []
    for part in re.split(r"\s*(?:,|and|&|、|和|与|及)\s*", raw.strip()):
        m = re.match(r"^([0-9]+)([a-z]?)$", part.strip(), re.I)
        if m:
            out.append((m.group(1), m.group(2).lower()))
    return out


def build_sentences(blocks, caption_ids):
    sents = []
    order = 0
    for b in blocks:
        if b["kind"] != "para" or b["id"] in caption_ids:
            continue
        for s0, e0 in split_sentences(b["text"], b["start"]):
            seg = _slice_text(b, s0, e0)
            if not seg.strip():
                continue
            sents.append({"order": order, "span": [s0, e0], "para_id": b["id"], "section": b["section"],
                          "text": seg, "clean": _clean_md(seg)})
            order += 1
    return sents


def _slice_text(block, s0, e0):
    off = block["start"]
    return block["text"][s0 - off:e0 - off]


def extract_mentions(sentences, caption_ids, inventory):
    mentions = {}
    dangling = {}
    supp = {}
    warnings = []
    for st in sentences:
        if st["para_id"] in caption_ids:
            continue
        seg = st["text"]
        base = st["span"][0]
        items = []
        for rx, kind in ((_M_ENG_FIG, "fig"), (_M_ZH_FIG, "fig"), (_M_ENG_TAB, "table"), (_M_ZH_TAB, "table")):
            for m in rx.finditer(seg):
                for num, panel in _expand_mention_list(m.group(1)):
                    items.append((m.start(), m.end(), kind, num, panel))
        for m in list(_M_SUPP_ENG.finditer(seg)) + list(_M_SUPP_ZH.finditer(seg)):
            num = m.group(1).upper()
            key = "supp:" + num
            tok = m.group(0).strip()
            if tok.startswith("\u56fe"):
                label = "\u56fe " + num
            elif tok.startswith("\u8868"):
                label = "\u8868 " + num
            else:
                label = ("Fig. " if tok.lower().startswith("fig") else "Table ") + num
            supp.setdefault(key, []).append({"key": key, "label": label, "para_id": st["para_id"],
                                             "span": [base + m.start(), base + m.end()], "quote": seg, "sentence_span": st["span"]})
        seen = set()
        for s0, e0, kind, num, panel in sorted(items):
            key = "%s:%s" % (kind, num)
            if (key, panel, s0) in seen:
                continue
            seen.add((key, panel, s0))
            entry = inventory.get(key)
            if entry is None:
                dangling.setdefault(key, []).append({"key": key, "label": canonical_label(key), "para_id": st["para_id"],
                                                     "span": [base + s0, base + e0], "quote": seg, "sentence_span": st["span"]})
                continue
            if panel and panel not in entry.get("panels", {}):
                warnings.append({"code": "panel_not_in_caption", "key": key, "panel": panel, "para_id": st["para_id"]})
                panel = ""
            mentions.setdefault(key, []).append({"key": key, "para_id": st["para_id"], "span": [base + s0, base + e0],
                                                  "panel": panel or "", "quote": seg, "sentence_span": st["span"]})
    return mentions, dangling, supp, warnings


_STOP_UNITS = {"at", "in", "of", "and", "or", "to", "the", "a", "an", "for", "with", "on", "by", "from", "as",
               "is", "was", "were", "are", "that", "which", "than", "after", "before", "per", "vs", "figure", "fig",
               "table", "section", "p", "pp", "no", "vol", "et", "al", "also", "but", "while", "when", "where",
               "this", "these", "those", "it", "its", "we", "our", "has", "have", "had", "be", "been", "not", "can",
               "may", "could", "should", "would", "using", "used"}
_UNIT_RE = re.compile(r"(?:\s*(?=[%\u2030\u2103])|\s+)(\u00b0[CF]|[%\u2030\u2103]|[A-Za-z\u00b5\u03bc][A-Za-z\u00b5\u03bc\u00b0%/\u00b7^+-]*)")


_NUM_REF_PRE = re.compile(r"(?:figs?\.?|figures?|tables?|tab\.?|\u56fe|\u8868)\s*S?[0-9]+[a-z]?", re.I)


def numeric_tokens(text):
    out = []
    skip = [(x.start(), x.end()) for x in _NUM_REF_PRE.finditer(text)]
    for m in re.finditer(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)", text):
        if any(a <= m.start() < b for a, b in skip):
            continue
        num = m.group(1).replace(",", "").rstrip(".")
        um = _UNIT_RE.match(text, m.end())
        unit = ""
        if um:
            cand = um.group(1)
            after = text[um.end():um.end() + 1]
            if cand.lower() not in _STOP_UNITS and not (len(cand) == 1 and cand in "abcdef" and after == ")"):
                unit = cand.lower()
        out.append((num, unit))
    return out


def numeric_set(text):
    return set(numeric_tokens(text))


CUES = {
    "problem": ("challenge", "problem", "suffer", "sluggish", "poor", "limits their", "limited by", "difficult", "bottleneck",
                "however", "问题", "挑战", "瓶颈", "难以", "不足", "受限于", "然而"),
    "gap": ("few studies", "remains unclear", "remains poorly", "poorly understood", "remains unknown", "unknown", "unclear",
            "unexplored", "open question", "whether", "rarely", "not yet", "no report", "no consensus", "lack", "lacking",
            " gap ", "gap ", "hinders", "缺乏", "空白", "尚未", "鲜有", "仍不清楚", "不清楚",
            "有待", "很少有人", "能否", "是否", "未知", "尚无"),
    "method": ("we develop", "we propose", "we design", "here we", "we report", "we present", "we introduce", "we fabricate",
               "we synthesize", "we prepare", "this work", "was prepared", "were synthesized", "we use", "我们提出", "本文",
               "本研究", "设计了", "构建了", "制备了", "开发了", "采用"),
    "evidence": ("show", "demonstrate", "delivered", "achieved", "reached", "retained", "increased", "decreased", "reduced",
                 "improved", "observed", "compared with", "summarized", "表明", "显示", "达到", "提高", "降低", "优于",
                 "相比", "保持", "实现", "观察到"),
    "conclusion": ("we conclude", "in conclusion", "conclude", "demonstrates that", "demonstrate that", "provides", "providing",
                   "offers", "enables", "practical route", "结论", "表明", "证明", "提供", "实现了", "有望", "可用于"),
    "limitations": ("limitation", "limited to", "future work", "remains to be", "not tested", "did not", "only evaluated",
                    "only in", "further studies", "caveat", "局限", "不足", "仅", "有待", "未来", "未测试", "进一步", "只在"),
}
SECTION_BONUS = {
    "problem": {"abstract": 1.0, "introduction": 1.0, "discussion": 0.5},
    "gap": {"abstract": 0.5, "introduction": 1.5},
    "method": {"methods": 2.0, "abstract": 0.5},
    "evidence": {"results": 2.0, "abstract": 0.5, "discussion": 0.5},
    "conclusion": {"conclusion": 2.0, "discussion": 0.5, "abstract": 0.5},
    "limitations": {"limitations": 3.0, "discussion": 1.0},
}
SKIP_SECTIONS = {"references", "acknowledgements", "supplementary", "figures"}


def extract_mainline(sentences, inventory, mentions):
    def keys_in(st):
        span = tuple(st["span"])
        keys = []
        for key, ms in mentions.items():
            for m in ms:
                if tuple(m["sentence_span"]) == span:
                    keys.append((key, m.get("panel", "")))
        return keys

    enriched = []
    for st in sentences:
        keys = keys_in(st)
        enriched.append(dict(st, keys=keys,
                             data_keys=[(k, p) for k, p in keys if inventory[k]["kind"] == "data"],
                             schem_keys=[(k, p) for k, p in keys if inventory[k]["kind"] == "schematic"],
                             numbers=numeric_tokens(st["text"])))
    used = set()

    def score(role, st, need_cue=True):
        low = st["clean"].lower()
        hits = sum(low.count(c) for c in CUES[role])
        if need_cue and hits == 0:
            return None
        sc = 2.0 * hits + SECTION_BONUS[role].get(st["section"], 0.0)
        if role == "gap":
            if re.match(r"^(?:this|these|such|that|the above|the same)\s+(?:gap|limitation|challenge|issue|problem|question|finding|result|shortcoming)", low):
                sc -= 3.0
            elif re.match(r"^(?:这一|该|上述|此)(?:空白|缺口|问题|局限|挑战)", low):
                sc -= 3.0
        if role == "evidence":
            if st["data_keys"]:
                sc += 2.5
            if st["numbers"]:
                sc += 1.0
            if st["keys"]:
                sc += 0.5
            if st["schem_keys"] and not st["data_keys"]:
                sc -= 4.0
        if len(low) > 320:
            sc -= 0.5
        return sc

    def pick(role, need_cue=True):
        best = None
        for st in enriched:
            if st["order"] in used or st["section"] in SKIP_SECTIONS:
                continue
            sc = score(role, st, need_cue)
            if sc is None:
                continue
            if best is None or sc > best[0]:
                best = (sc, st)
        return best

    def make_item(role, st, sc):
        used.add(st["order"])
        return {"role": role, "text": st["text"], "clean": st["clean"], "para_id": st["para_id"],
                "section": st["section"], "span": st["span"], "score": round(sc, 2),
                "keys": [k for k, _ in st["keys"]], "data_keys": [k for k, _ in st["data_keys"]],
                "has_numbers": bool(st["numbers"])}

    out = {"problem": None, "gap": None, "method": None, "evidence": [], "limitations": None,
           "conclusion": None, "gaps": []}
    b = pick("problem")
    if b is None:
        cands = [s for s in enriched if s["section"] in ("abstract", "introduction") and s["order"] not in used]
        if cands:
            b = (0.0, cands[0])
    if b:
        out["problem"] = make_item("problem", b[1], b[0])
    b = pick("gap")
    if b and out["problem"] and b[1]["span"] == out["problem"]["span"]:
        b = None
    if b:
        out["gap"] = make_item("gap", b[1], b[0])
    b = pick("method")
    if b is None:
        cands = [s for s in enriched if s["section"] == "methods" and s["order"] not in used]
        if cands:
            b = (0.0, cands[0])
    if b:
        out["method"] = make_item("method", b[1], b[0])
    ev = []
    for st in enriched:
        if st["order"] in used or st["section"] in SKIP_SECTIONS:
            continue
        sc = score("evidence", st, need_cue=False)
        low = st["clean"].lower()
        cue_hits = sum(low.count(c) for c in CUES["evidence"])
        pointer = bool(re.match(r"^(?:fig(?:ure)?|table|图|表)\s*[0-9s]+[a-z]?\s*(?:presents?|shows?|illustrates?|depicts?|displays?|summari[sz]es?|gives?|lists?|展示了|给出了|显示了|列出了)", st["clean"], re.I))
        eligible = (cue_hits > 0 and (st["data_keys"] or st["numbers"] or st["section"] == "results")) or \
                   (bool(st["data_keys"]) and bool(st["numbers"]) and not pointer)
        if eligible:
            ev.append((sc, st))
    if any(st["section"] == "results" for _, st in ev):
        ev = [(sc, st) for sc, st in ev if st["section"] != "abstract"]
    ev.sort(key=lambda x: (-x[0], x[1]["order"]))
    chosen = []
    seen_sig = set()
    for sc, st in ev:
        if len(chosen) >= 5:
            break
        if st["data_keys"]:
            sigs = [(k, p) for k, p in st["data_keys"]]
            if all(sig in seen_sig for sig in sigs):
                continue
            for sig in sigs:
                seen_sig.add(sig)
        chosen.append((sc, st))
    chosen.sort(key=lambda x: x[1]["order"])
    for sc, st in chosen:
        it = make_item("evidence", st, sc)
        if st["data_keys"]:
            it["primary_key"] = st["data_keys"][0][0]
            it["primary_panel"] = st["data_keys"][0][1]
        out["evidence"].append(it)
    b = pick("limitations")
    if b is None:
        cands = [s for s in enriched if s["section"] == "limitations" and s["order"] not in used]
        if cands:
            b = (0.0, cands[0])
    if b:
        out["limitations"] = make_item("limitations", b[1], b[0])
    b = pick("conclusion")
    if b is None:
        for sec in ("conclusion", "discussion", "abstract"):
            cands = [s for s in enriched if s["section"] == sec and s["order"] not in used]
            if cands:
                b = (0.0, cands[-1])
                break
    if b:
        out["conclusion"] = make_item("conclusion", b[1], b[0])
    for role in ("problem", "gap", "method", "conclusion", "limitations"):
        if out[role] is None:
            out["gaps"].append(role)
    if not out["evidence"]:
        out["gaps"].append("evidence")
    out["roles_found"] = sum(1 for role in ("problem", "gap", "method", "evidence", "conclusion", "limitations") if out[role])
    return out


def build_index(load, source_name="paper", source_path=""):
    text = load["text"]
    blocks, sections = parse_blocks(text)
    caption_ids = set()
    inventory = {}
    supp_captions = []
    for b in blocks:
        if b["kind"] != "para":
            continue
        cap = match_caption(b)
        if not cap:
            continue
        if cap["kind"] == "supplementary":
            caption_ids.add(b["id"])
            b["caption_key"] = cap["key"]
            supp_captions.append({"key": cap["key"], "label": cap["label"], "para_id": b["id"],
                                  "span": [b["start"], b["end"]], "quote": b["text"]})
            continue
        key = cap["key"]
        if key in inventory:
            continue
        caption_ids.add(b["id"])
        b["caption_key"] = key
        num = key.split(":")[1]
        inventory[key] = {
            "key": key, "type": cap["kind"], "number": num,
            "label_en": ("Fig. " if cap["kind"] == "figure" else "Table ") + num,
            "label_zh": ("图 " if cap["kind"] == "figure" else "表 ") + num,
            "kind": classify_caption(cap["kind"], cap["body"]),
            "caption": _clean_md(cap["body"]), "lead": _clean_md(cap["lead"]),
            "caption_raw": b["text"], "caption_para": b["id"], "caption_span": [b["start"], b["end"]],
            "panels": cap["panels"], "mentions": [],
        }
    sentences = build_sentences(blocks, caption_ids)
    mentions, dangling, supp, warnings = extract_mentions(sentences, caption_ids, inventory)
    for key, ms in mentions.items():
        inventory[key]["mentions"] = ms
    lang = detect_language(text)
    mainline = extract_mainline(sentences, inventory, mentions)
    title = title_quote = None
    title_span = None
    title_block = None
    for b in blocks:
        if b["kind"] == "heading" and b["section"] == "front" and b.get("heading_text"):
            ht = b["heading_text"]
            title = _clean_md(ht)
            pos = b["text"].find(ht)
            title_span = [b["start"] + pos, b["start"] + pos + len(ht)] if pos >= 0 else [b["start"], b["end"]]
            title_quote = text[title_span[0]:title_span[1]]
            title_block = b
            break
    if title is None:
        for b in blocks:
            if b["kind"] == "para" and b["section"] == "front":
                first_line = _clean_md(b["text"].split("\n")[0])
                if 8 <= len(first_line) <= 220:
                    pos = b["text"].find(first_line[:40])
                    pos = max(pos, 0)
                    title = first_line
                    title_span = [b["start"] + pos, b["start"] + pos + len(first_line)]
                    title_quote = text[title_span[0]:title_span[1]]
                    title_block = b
                break
    authors = authors_quote = None
    authors_span = None
    if title_block is not None:
        idx = blocks.index(title_block)
        scan = 0
        for b in blocks[idx + 1:idx + 9]:
            if b["kind"] != "para":
                continue
            raw = b["text"]
            clean = _clean_md(raw).strip()
            if not clean:
                continue
            if len(clean) > 320:
                break
            scan += 1
            low = clean.lower()
            if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", clean):
                break
            if "abstract" in low or low.startswith("摘要") or low.startswith("keywords") or low.startswith("关键词"):
                break
            aff = re.search(r"universit|institut|department|school|college|journal|conference|proceedings|et al|correspond|大学|学院|研究所|实验室|期刊|会议", clean, re.I)
            latin = re.match(r"^[A-Z][A-Za-z.'\-]*(?:\s+[A-Z][A-Za-z.'\-]*){0,3}(?:\s*(?:,|;|and|&)\s*[A-Z][A-Za-z.'\-]*(?:\s+[A-Z][A-Za-z.'\-]*){0,3})+", clean)
            cjk = re.match(r"^[\u4e00-\u9fff·]{2,4}(?:\s*[、,，;；和与]\s*[\u4e00-\u9fff·]{2,4})+", clean)
            head = re.match(r"^(.{2,160}?)\s+[-–—|]\s+\S", clean)
            if (latin or cjk) and aff and head:
                pref = head.group(1).rstrip()
                if (latin and latin.group(0) == pref) or (cjk and cjk.group(0) == pref):
                    off = raw.find(pref)
                    if off >= 0:
                        authors = pref
                        authors_span = [b["start"] + off, b["start"] + off + len(pref)]
                        authors_quote = raw[off:off + len(pref)]
                        break
            if aff or latin or cjk:
                authors = clean
                authors_span = [b["start"], b["end"]]
                authors_quote = raw
                break
            if scan >= 3:
                break
    return {
        "schema": SCHEMA, "language": lang, "title": title, "title_quote": title_quote, "title_span": title_span,
        "authors": authors, "authors_quote": authors_quote, "authors_span": authors_span,
        "sections": sections,
        "paragraphs": [{"id": b["id"], "kind": b["kind"], "section": b["section"], "start": b["start"],
                        "end": b["end"], "text": b["text"], "caption_key": b.get("caption_key")} for b in blocks],
        "figures_tables": inventory,
        "dangling_refs": [x for ms in dangling.values() for x in ms],
        "supplementary_refs": supp_captions + [x for ms in supp.values() for x in ms],
        "mention_warnings": warnings,
        "mainline": mainline,
        "sentences": [{"span": s["span"], "para_id": s["para_id"], "section": s["section"], "text": s["text"]} for s in sentences],
        "sentence_count": len(sentences),
        "source": {"name": source_name, "path": source_path, "sha256": sha256_bytes(text.encode("utf-8")),
                   "chars": len(text), "encoding": load["encoding"], "parse_mode": load["parse_mode"],
                   "pdf_info": load["pdf_info"], "notes": load["notes"]},
    }
