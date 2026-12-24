"""Input harvesting, text normalization, segmentation and locators.

Python 3.10+ standard library only. Offline and deterministic.
The module never fabricates content: when an input file cannot be read or a
PDF cannot be parsed it returns a readable warning and an honest placeholder.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

VERSION = "1.0.0"
MAX_TEXT_BYTES = 4 * 1024 * 1024
MAX_SCAN_FILES = 200

TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".tex", ".html", ".htm", ".xml", ".csv", ".tsv", ".yaml", ".yml"}
JSON_SUFFIXES = {".json"}
PDF_SUFFIXES = {".pdf"}

MANUSCRIPT_KEYS = {
    "manuscript", "paper", "article", "fulltext", "full_text", "paper_text", "manuscript_text",
    "body", "draft", "main_text", "maintext", "text", "content", "document", "document_text",
    "scientific_text", "source_text", "paper_body",
}
TASK_KEYS = {"task", "task_text", "instructions", "instruction", "prompt", "description", "brief", "question", "problem", "user_task"}
TITLE_KEYS = {"title", "paper_title", "manuscript_title"}
REFERENCE_KEYS = {
    "references", "reference_list", "bibliography", "refs", "cited_works", "works_cited",
    "reference_entries", "literature", "citations_list",
}
SOURCE_KEYS = {
    "sources", "source_records", "source_texts", "evidence_sources", "evidence_list",
    "cited_passages", "reference_texts", "library", "library_entries", "retrieval",
    "retrieved_sources", "source_passages", "evidence_passages", "passages",
}
CLAIM_KEYS = {"claims", "claim_list", "statements", "assertions", "check_items", "items", "claim_table", "fact_claims"}
CONTRACT_KEYS = {"output_contract", "output_schema", "result_contract", "required_output", "deliverable_contract"}
RUBRIC_KEYS = {"rubric", "scoring", "criteria", "checklist", "review_facets", "facets", "focus", "requirements", "task_requirements"}
MATERIAL_KEYS = {"materials", "files", "documents", "resources", "attachments", "inputs", "corpus"}
CASE_ID_KEYS = ("case_id", "id", "challenge_id", "task_id", "input_id", "instance_id")

SECTION_KNOWN = {
    "abstract": "abstract", "summary": "abstract", "摘要": "abstract",
    "introduction": "introduction", "background": "introduction", "引言": "introduction", "背景": "introduction",
    "methods": "methods", "method": "methods", "materials and methods": "methods", "patients and methods": "methods",
    "methodology": "methods", "study design": "methods", "experimental procedures": "methods", "方法": "methods",
    "材料与方法": "methods", "研究方法": "methods",
    "results": "results", "result": "results", "findings": "results", "结果": "results",
    "discussion": "discussion", "讨论": "discussion",
    "conclusion": "conclusion", "conclusions": "conclusion", "concluding remarks": "conclusion",
    "interpretation": "conclusion", "结论": "conclusion",
    "limitations": "limitations", "局限性": "limitations",
    "references": "references", "reference list": "references", "bibliography": "references",
    "参考文献": "references",
    "acknowledgements": "acknowledgements", "acknowledgments": "acknowledgements", "acknowledgement": "acknowledgements",
    "acknowledgment": "acknowledgements", "致谢": "acknowledgements",
    "funding": "funding", "funding statement": "funding", "financial support": "funding", "funding sources": "funding",
    "资助": "funding", "基金": "funding", "基金资助": "funding",
    "data availability": "data_availability", "data availability statement": "data_availability",
    "data and code availability": "data_availability", "availability of data": "data_availability",
    "data sharing": "data_availability", "data sharing statement": "data_availability",
    "数据可用性": "data_availability", "数据获取": "data_availability",
    "code availability": "code_availability", "code availability statement": "code_availability",
    "software availability": "code_availability", "代码可用性": "code_availability",
    "conflict of interest": "conflict", "conflicts of interest": "conflict", "competing interests": "conflict",
    "declaration of competing interest": "conflict", "declaration of interests": "conflict",
    "declaration of conflicting interest": "conflict", "disclosure": "conflict", "利益冲突": "conflict",
    "ethics statement": "ethics", "ethics approval": "ethics", "ethical approval": "ethics",
    "ethics": "ethics", "institutional review board": "ethics", "伦理": "ethics", "伦理声明": "ethics",
    "author contributions": "author_contributions", "authors' contributions": "author_contributions",
    "author contribution": "author_contributions", "credit authorship contribution statement": "author_contributions",
    "作者贡献": "author_contributions",
    "supplementary material": "supplementary", "supplementary information": "supplementary",
    "supplementary materials": "supplementary", "appendix": "supplementary", "附录": "supplementary",
    "supplementary": "supplementary",
}

ABBREV_WORDS = {
    "al", "e.g", "i.e", "vs", "fig", "figs", "no", "eq", "dr", "mr", "ms", "prof", "st", "approx",
    "cf", "p", "pp", "vol", "ref", "refs", "inc", "ltd", "co", "jr", "sr", "b", "a", "c", "d",
    "eqs", "sec", "tab", "tabs", "resp", "spp", "var", "ca", "ed", "eds",
}

_CHINESE_SENT_END = "\u3002\uff01\uff1f"
_MD_HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_NUM_HEAD = re.compile(r"^(\d+(?:\.\d+)*)[.)]\s+(.{2,80})$")


class InputError(Exception):
    """Readable error for malformed or missing user input."""


def sha256_text(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def sha256_short(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def normalize_newlines(text: str) -> str:
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    return text


def read_text_bytes(raw: bytes):
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig"), "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8", "gb18030", "big5", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace"), "utf-8-replace"


def load_text_file(path):
    p = Path(path)
    raw = p.read_bytes()
    truncated = False
    if len(raw) > MAX_TEXT_BYTES:
        raw = raw[:MAX_TEXT_BYTES]
        truncated = True
    text, enc = read_text_bytes(raw)
    return normalize_newlines(text), enc, truncated, len(raw)


def load_json_file(path):
    p = Path(path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read JSON file {p.name}: {exc}") from exc
    try:
        text, _enc = read_text_bytes(raw)
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {p.name}: line {exc.lineno} column {exc.colno}: {exc.msg}") from exc


# ---------------------------------------------------------------------------
# Quote lookup (exact first, whitespace-normalized fallback with offset map)
# ---------------------------------------------------------------------------

_WS = re.compile(r"\s+")


def build_ws_map(text: str):
    out = []
    idx = []
    i = 0
    n = len(text)
    while i < n:
        if text[i].isspace():
            j = i
            while j < n and text[j].isspace():
                j += 1
            out.append(" ")
            idx.append(i)
            i = j
        else:
            out.append(text[i])
            idx.append(i)
            i += 1
    idx.append(n)
    return "".join(out), idx


def find_spans(text: str, quote: str, max_hits: int = 25):
    """Return list of (start, end, mode) spans where quote occurs in text."""
    if not quote or not quote.strip():
        return []
    q = quote.strip()
    spans = []
    start = 0
    while True:
        pos = text.find(q, start)
        if pos < 0:
            break
        spans.append((pos, pos + len(q), "exact"))
        start = pos + max(1, len(q))
        if len(spans) >= max_hits:
            return spans
    if spans:
        return spans
    hay, idx = build_ws_map(text)
    nq = _WS.sub(" ", q).strip()
    if not nq:
        return []
    pos = hay.find(nq)
    if pos < 0:
        return []
    s = idx[pos]
    e = idx[pos + len(nq) - 1] + 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return [(s, e, "whitespace_normalized")]


# ---------------------------------------------------------------------------
# Segmentation
# ---------------------------------------------------------------------------

def _clean_heading_text(raw: str) -> str:
    t = raw.strip()
    t = re.sub(r"^[*_`]+|[*_`]+$", "", t).strip()
    t = re.sub(r"^\d+(?:\.\d+)*[.)]?\s+", "", t).strip()
    t = re.sub(r"[:：]\s*$", "", t).strip()
    t = unicodedata.normalize("NFKC", t)
    return re.sub(r"\s+", " ", t).strip()


def heading_kind(raw: str):
    t = _clean_heading_text(raw)
    low = t.lower()
    if low in SECTION_KNOWN:
        return SECTION_KNOWN[low]
    if t in SECTION_KNOWN:
        return SECTION_KNOWN[t]
    # tolerate trailing qualifiers such as "Data availability statement"
    for suffix in (" statement", " information", " declaration", " sections", " section"):
        if low.endswith(suffix):
            base = low[: -len(suffix)].strip()
            if base in SECTION_KNOWN:
                return SECTION_KNOWN[base]
    return None


def _heading_from_line(line: str):
    stripped = line.strip()
    if not stripped:
        return None
    m = _MD_HEAD.match(stripped)
    title = None
    level = None
    if m:
        title = _clean_heading_text(m.group(2))
        level = len(m.group(1))
    else:
        cand = stripped
        if cand.startswith("**") and cand.endswith("**") and len(cand) > 4:
            cand = cand[2:-2].strip()
        kind0 = heading_kind(cand)
        if kind0 is not None and len(cand) <= 70 and not cand.rstrip().endswith((".", "\u3002", "?", "!", "\uff1f", "\uff01")):
            words = cand.split()
            if len(words) <= 9:
                title = _clean_heading_text(cand)
                level = 2
        if title is None:
            m2 = _NUM_HEAD.match(cand)
            if m2:
                t2 = m2.group(2).strip()
                kind2 = heading_kind(t2)
                words = t2.split()
                looks_title = False
                if kind2 is not None:
                    looks_title = True
                elif len(words) <= 8 and not t2.endswith((".", "\u3002", ";", ",")):
                    letters = [w for w in words if any(ch.isalpha() for ch in w)]
                    if letters and (t2.istitle() or t2.isupper()):
                        looks_title = True
                if looks_title:
                    title = _clean_heading_text(t2)
                    level = 2
        if title is None and stripped.isupper() and 2 <= len(stripped.split()) <= 9:
            letters = [c for c in stripped if c.isalpha()]
            if len(letters) >= 4 and len(stripped) <= 80 and not stripped.endswith("."):
                title = _clean_heading_text(stripped)
                level = 2
    if title is None:
        return None
    kind = heading_kind(title) or "other"
    return {"title": title, "kind": kind, "level": level or 2}


def _is_table_line(line: str) -> bool:
    s = line.strip()
    if s.count("|") < 2:
        return False
    if not (s.startswith("|") or s.endswith("|") or s.count("|") >= 3):
        return False
    return True


def _split_cells(line: str):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    cells = []
    cur = []
    depth = 0
    for ch in s:
        if ch == "[":
            depth += 1
        elif ch == "]" and depth > 0:
            depth -= 1
        if ch == "|" and depth == 0:
            cells.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    cells.append("".join(cur).strip())
    return cells


def _is_separator_row(cells) -> bool:
    if not cells:
        return False
    for c in cells:
        if not c:
            continue
        if not re.fullmatch(r":?-{1,}:?", c.replace(" ", "")):
            return False
    return True


_CAPTION_RE = re.compile(r"^\s*(Table|Tab\.?|\u8868|Figure|Fig\.?|\u56fe)\s*([A-Za-z]?\d+[A-Za-z]?)\b")


def _line_table_block(lines, offsets):
    """Return pipe tables found in a list of (line_text, start, end) tuples."""
    tables = []
    i = 0
    n = len(lines)
    while i < n:
        text, st, en = lines[i]
        if not _is_table_line(text):
            i += 1
            continue
        j = i
        block = []
        while j < n and _is_table_line(lines[j][0]):
            block.append(lines[j])
            j += 1
        cells_rows = [_split_cells(t) for t, _s, _e in block]
        if len(block) >= 2 and len(cells_rows[0]) >= 2:
            header = cells_rows[0]
            sep_idx = None
            if len(cells_rows) > 1 and _is_separator_row(cells_rows[1]):
                sep_idx = 1
            data_start = 2 if sep_idx == 1 else 1
            rows = []
            for r_i in range(data_start, len(block)):
                cells = cells_rows[r_i]
                if _is_separator_row(cells):
                    continue
                if not any(c.strip() for c in cells):
                    continue
                line_text, lstart, lend = block[r_i]
                spans = []
                cursor = 0
                for cell in cells:
                    if cell:
                        pos = line_text.find(cell, cursor)
                        if pos < 0:
                            pos = cursor
                        spans.append([lstart + pos, lstart + pos + len(cell)])
                        cursor = pos + len(cell)
                    else:
                        spans.append([lstart, lstart])
                rows.append({"cells": cells, "line": r_i, "char_span": [lstart, lend], "cell_spans": spans})
            tables.append({
                "header": header,
                "rows": rows,
                "char_start": block[0][1],
                "char_end": block[-1][2],
                "line_start": i,
                "line_end": j - 1,
            })
        i = max(j, i + 1)
    return tables


def split_sentences(para_text: str, base: int):
    """Split a paragraph into sentence spans (absolute offsets into doc text)."""
    spans = []
    n = len(para_text)
    start = 0
    i = 0
    while i < n:
        ch = para_text[i]
        cut = None
        if ch in _CHINESE_SENT_END:
            cut = i + 1
        elif ch in "!?":
            cut = i + 1
        elif ch == ".":
            prev_digit = i > 0 and para_text[i - 1].isdigit()
            next_digit = i + 1 < n and para_text[i + 1].isdigit()
            if prev_digit and next_digit:
                cut = None
            else:
                seg = para_text[start:i + 1]
                m = re.search(r"([A-Za-z][A-Za-z.]*)$", seg)
                word = m.group(1).lower().rstrip(".") if m else ""
                protect_single = False
                if len(word) == 1 and word.isalpha() and m:
                    # single capital letters are protected initials only at the start
                    # of a sentence/name segment ("A. Smith", "J. K. Rowling"),
                    # not when they terminate a name-like phrase ("syndrome Q.").
                    j = start + m.start(1) - 1
                    while j >= start and para_text[j] in " \t":
                        j -= 1
                    if j < start or para_text[j] == ".":
                        protect_single = True
                if word in ABBREV_WORDS or protect_single:
                    cut = None
                else:
                    k = i + 1
                    while k < n and para_text[k] in " \t":
                        k += 1
                    if k >= n:
                        cut = i + 1
                    else:
                        nxt = para_text[k]
                        if nxt.isupper() or nxt.isdigit() or nxt in "\"'\u201c\u2018([{" or "\u4e00" <= nxt <= "\u9fff":
                            cut = i + 1
                        else:
                            cut = None
        if cut is not None:
            # include trailing closing quotes/brackets that hug the terminator
            k = cut
            while k < n and para_text[k] in "\"\u201d\u2019)]\uff09\u300d\u300f":
                k += 1
            raw = para_text[start:k]
            lead = len(raw) - len(raw.lstrip())
            trail = len(raw) - len(raw.rstrip())
            s = start + lead
            e = k - trail
            if e > s and para_text[s:e].strip():
                spans.append((base + s, base + e))
            start = k
            i = k
            continue
        i += 1
    if start < n:
        raw = para_text[start:]
        lead = len(raw) - len(raw.lstrip())
        trail = len(raw) - len(raw.rstrip())
        s = start + lead
        e = n - trail
        if e > s and para_text[s:e].strip():
            spans.append((base + s, base + e))
    return spans


def segment_document(doc: dict) -> dict:
    text = doc.get("text", "")
    lines = []
    pos = 0
    for raw_line in text.split("\n"):
        lines.append((raw_line, pos, pos + len(raw_line)))
        pos += len(raw_line) + 1
    newline_positions = [i for i, ch in enumerate(text) if ch == "\n"]

    def line_no(offset: int) -> int:
        lo, hi = 0, len(newline_positions)
        while lo < hi:
            mid = (lo + hi) // 2
            if newline_positions[mid] < offset:
                lo = mid + 1
            else:
                hi = mid
        return lo + 1

    headings = []
    table_line_idx = set()
    table_blocks = _line_table_block(lines, None)
    for tb in table_blocks:
        for li in range(tb["line_start"], tb["line_end"] + 1):
            table_line_idx.add(li)

    for li, (raw_line, st, en) in enumerate(lines):
        if li in table_line_idx:
            continue
        h = _heading_from_line(raw_line)
        if h is not None:
            h["line"] = li + 1
            h["char_start"] = st
            h["char_end"] = en
            headings.append(h)

    # regular paragraphs exclude headings and tables
    heading_line_idx = {h["line"] - 1 for h in headings}
    paragraphs = []
    cur = []
    cur_start = None
    cur_end = None

    def flush():
        nonlocal cur, cur_start, cur_end
        if not cur:
            return
        block = "\n".join(t for _s, _e, t in cur)
        # trim
        lead = len(block) - len(block.lstrip())
        trail = len(block) - len(block.rstrip())
        start = cur_start + lead
        end = cur_end - trail
        if end > start:
            paragraphs.append({"text": text[start:end], "char_start": start, "char_end": end, "line": line_no(start)})
        cur = []
        cur_start = None
        cur_end = None

    for li, (raw_line, st, en) in enumerate(lines):
        if li in table_line_idx or li in heading_line_idx:
            flush()
            continue
        if raw_line.strip() == "":
            flush()
            continue
        if cur_start is None:
            cur_start = st
        cur_end = en
        cur.append((st, en, raw_line))
    flush()

    def section_at(offset: int, default_kind: str, default_title: str):
        cur_h = None
        for h in headings:
            if h["char_start"] <= offset:
                cur_h = h
            else:
                break
        if cur_h is None:
            return default_title, default_kind, None
        return cur_h["title"], cur_h["kind"], cur_h["line"]

    if doc.get("role") == "references":
        default_title, default_kind = "References", "references"
    else:
        default_title, default_kind = "Body", "body"

    sentences = []
    for pi, p in enumerate(paragraphs, start=1):
        p["id"] = pi
        sname, skind, sline = section_at(p["char_start"], default_kind, default_title)
        p["section"] = sname
        p["section_kind"] = skind
        spans = split_sentences(p["text"], p["char_start"])
        p["sentences"] = []
        if not spans:
            spans = [(p["char_start"], p["char_end"])]
        for si, (ss, se) in enumerate(spans, start=1):
            q = text[ss:se]
            is_caption = bool(_CAPTION_RE.match(q)) or (q.strip().lower().startswith(("table ", "figure ", "图 ", "表 ")) and len(q) < 400)
            loc = {
                "doc": doc["name"],
                "section": sname,
                "section_kind": skind,
                "paragraph": pi,
                "sentence": si,
                "line": line_no(ss),
                "char_start": ss,
                "char_end": se,
            }
            loc["locator"] = make_locator_str(loc)
            sent = {
                "sid": f"{doc.get('doc_index', 0)}-p{pi}-s{si}",
                "doc": doc["name"],
                "section": sname,
                "section_kind": skind,
                "paragraph": pi,
                "sentence": si,
                "line": line_no(ss),
                "quote": q,
                "char_start": ss,
                "char_end": se,
                "locator": loc["locator"],
                "loc": loc,
                "kind": "caption" if is_caption else "sentence",
                "tokens": None,
            }
            sentences.append(sent)
            p["sentences"].append(si)

    captions = []
    for s in sentences:
        if s["kind"] == "caption":
            m = _CAPTION_RE.match(s["quote"])
            if m:
                raw_kind = m.group(1).lower()
                ckind = "table" if raw_kind.startswith(("table", "tab", "\u8868")) else "figure"
                label = ("Table " if ckind == "table" else "Figure ") + m.group(2)
                captions.append({"kind": ckind, "label": label, "text": s["quote"], "locator": s["locator"],
                                 "loc": s["loc"], "char_span": [s["char_start"], s["char_end"]], "sentence": s})

    tables = []
    for ti, tb in enumerate(table_blocks, start=1):
        tb2 = dict(tb)
        tb2["table_no"] = ti
        tb2["id"] = f"T{ti}"
        sname, skind, _sl = section_at(tb["char_start"], default_kind, default_title)
        tb2["section"] = sname
        tb2["section_kind"] = skind
        tb2["locator"] = f"{doc['name']} Table {ti} (lines {tb['line_start'] + 1}-{tb['line_end'] + 1})"
        cap = ""
        if tb["line_start"] - 1 >= 0:
            probe = lines[tb["line_start"] - 1][0].strip()
            if probe and _CAPTION_RE.match(probe):
                cap = probe
            elif not probe and tb["line_start"] - 2 >= 0:
                probe2 = lines[tb["line_start"] - 2][0].strip()
                if probe2 and _CAPTION_RE.match(probe2):
                    cap = probe2
        if not cap and tb["line_end"] + 1 < len(lines):
            probe = lines[tb["line_end"] + 1][0].strip()
            if probe and _CAPTION_RE.match(probe):
                cap = probe
        tb2["caption"] = cap
        tables.append(tb2)

    sections = [{"title": h["title"], "kind": h["kind"], "level": h["level"], "line": h["line"],
                 "char_start": h["char_start"], "char_end": h["char_end"]} for h in headings]
    return {
        "doc": doc,
        "headings": headings,
        "sections": sections,
        "paragraphs": paragraphs,
        "sentences": sentences,
        "captions": captions,
        "tables": tables,
        "newline_positions": newline_positions,
        "line_no": line_no,
    }


def make_locator_str(loc: dict) -> str:
    parts = [loc.get("doc", "?")]
    sec = loc.get("section") or "body"
    parts[0] = f"{parts[0]} \u00a7{sec}"
    if loc.get("paragraph") is not None:
        parts.append(f"\u00b6{loc['paragraph']}")
    if loc.get("sentence") is not None:
        parts.append(f"S{loc['sentence']}")
    if loc.get("line") is not None:
        parts.append(f"L{loc['line']}")
    if loc.get("char_start") is not None and loc.get("char_end") is not None:
        parts.append(f"[{loc['char_start']}-{loc['char_end']}]")
    return " ".join(parts)


def locate_span(seg: dict, start: int, end: int, doc_name: str = None, extra: dict = None) -> dict:
    doc = seg["doc"]
    text = doc["text"]
    start = max(0, min(int(start), len(text)))
    end = max(start, min(int(end), len(text)))
    best_p = None
    best_overlap = -1
    for p in seg["paragraphs"]:
        ov = min(end, p["char_end"]) - max(start, p["char_start"])
        if ov > best_overlap:
            best_overlap = ov
            best_p = p
    para_id = None
    sent_idx = None
    section = "Body"
    skind = "body"
    if best_overlap > 0 and best_p is not None:
        para_id = best_p["id"]
        section = best_p["section"]
        skind = best_p["section_kind"]
        best_s = -1
        for s in seg["sentences"]:
            if s["paragraph"] != para_id:
                continue
            ov = min(end, s["char_end"]) - max(start, s["char_start"])
            if ov > best_s:
                best_s = ov
                sent_idx = s["sentence"]
    else:
        # locate section via headings
        cur = None
        for h in seg["headings"]:
            if h["char_start"] <= start:
                cur = h
            else:
                break
        if cur is not None:
            section = cur["title"]
            skind = cur["kind"]
        elif doc.get("role") == "references":
            section, skind = "References", "references"
        # try sentence containment even if outside paragraphs
        for s in seg["sentences"]:
            if s["char_start"] <= start and end <= s["char_end"]:
                sent_idx = s["sentence"]
                para_id = s["paragraph"]
                section = s["section"]
                skind = s["section_kind"]
                break
    loc = {
        "doc": doc_name or doc["name"],
        "section": section,
        "section_kind": skind,
        "paragraph": para_id,
        "sentence": sent_idx,
        "line": seg["line_no"](start),
        "char_start": start,
        "char_end": end,
    }
    if extra and isinstance(extra, dict):
        for k, v in extra.items():
            if k not in loc:
                loc[k] = v
    loc["locator"] = make_locator_str(loc)
    return loc


# ---------------------------------------------------------------------------
# Reference / source normalization
# ---------------------------------------------------------------------------

def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def _first(mapping: dict, keys, default=None):
    for k in keys:
        if k in mapping and mapping[k] not in (None, "", [], {}):
            return mapping[k]
    return default


def _text_of(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "; ".join(_text_of(v) for v in value if v is not None)
    if isinstance(value, dict):
        return "; ".join(_text_of(v) for v in value.values() if v is not None)
    return str(value)


def normalize_reference(item, number=None, origin="structured", loc=None, origin_doc=None, idx=0):
    """Normalize one reference record. Parsing of raw text happens later."""
    rec = {}
    if isinstance(item, str):
        rec["raw"] = item
        rec["_structured"] = False
    elif isinstance(item, dict):
        rec["_structured"] = True
        num = _first(item, ("number", "num", "ref_number", "citation_number", "index", "n"))
        if num is not None:
            m = re.search(r"\d+", str(num))
            if m and number is None:
                number = int(m.group(0))
        rec["raw"] = _text_of(_first(item, ("raw", "text", "entry", "reference", "citation", "full", "string", "line"), ""))
        rec["authors"] = _text_of(_first(item, ("authors", "author", "author_list", "creators")))
        rec["year"] = _text_of(_first(item, ("year", "published_year", "pub_year", "date")))
        rec["title"] = _text_of(_first(item, ("title", "work_title", "paper_title")))
        rec["venue"] = _text_of(_first(item, ("venue", "journal", "container_title", "source", "publisher", "booktitle", "conference")))
        rec["doi"] = _text_of(_first(item, ("doi", "DOI")))
        rec["arxiv"] = _text_of(_first(item, ("arxiv", "arxiv_id", "arXiv")))
        rec["pmid"] = _text_of(_first(item, ("pmid", "PMID", "pubmed_id")))
        rec["url"] = _text_of(_first(item, ("url", "URL", "link", "href")))
        rec["volume"] = _text_of(_first(item, ("volume", "vol")))
        rec["issue"] = _text_of(_first(item, ("issue", "issue_number", "no")))
        rec["pages"] = _text_of(_first(item, ("pages", "page_range", "page_numbers", "pagination")))
        rec["year_suffix"] = _text_of(_first(item, ("year_suffix", "suffix", "year_letter")))
        rec["abstract"] = _text_of(_first(item, ("abstract", "summary", "snippet")))
        rec["type_hint"] = _text_of(_first(item, ("type", "source_type", "kind", "publication_type", "entry_type")))
        rec["status_hint"] = _text_of(_first(item, ("status", "publication_status", "state", "correction_status", "retraction_status")))
        rec["peer_reviewed_hint"] = _first(item, ("peer_reviewed", "peerReviewed", "is_peer_reviewed"))
        rec["work_id"] = _text_of(_first(item, ("work_id", "work", "study_id", "family_id", "cluster_id", "version_of")))
        rec["version"] = _text_of(_first(item, ("version", "edition")))
        rec["note"] = _text_of(_first(item, ("note", "notes", "comment", "remark")))
        rec["published_date"] = _text_of(_first(item, ("published", "published_at", "publication_date", "date")))
        rec["retracted_hint"] = _first(item, ("retracted", "is_retracted"))
        rec["corrected_hint"] = _first(item, ("corrected", "is_corrected", "has_correction"))
        rec["preprint_hint"] = _first(item, ("preprint", "is_preprint", "posted_preprint"))
    else:
        rec["raw"] = _text_of(item)
        rec["_structured"] = False
    rec["number"] = number if number is not None else None
    rec["origin"] = origin
    rec["origin_doc"] = origin_doc
    rec["loc"] = loc
    rec["idx"] = idx
    return rec


def normalize_source(item, idx=0, origin="structured"):
    out = []
    base = {}
    if isinstance(item, str):
        base = {"source_id": f"S{idx}", "text": item}
        item = {}
    elif isinstance(item, dict):
        sid = _first(item, ("source_id", "id", "sid", "source", "key", "label"), f"S{idx}")
        base = {
            "source_id": _text_of(sid) or f"S{idx}",
            "title": _text_of(_first(item, ("title", "work_title", "paper_title"))),
            "authors": _text_of(_first(item, ("authors", "author", "author_list"))),
            "year": _text_of(_first(item, ("year", "published_year", "date"))),
            "venue": _text_of(_first(item, ("venue", "journal", "container_title", "source", "publisher"))),
            "doi": _text_of(_first(item, ("doi", "DOI"))),
            "arxiv": _text_of(_first(item, ("arxiv", "arxiv_id", "arXiv"))),
            "pmid": _text_of(_first(item, ("pmid", "PMID"))),
            "url": _text_of(_first(item, ("url", "URL", "link"))),
            "volume": _text_of(_first(item, ("volume", "vol"))),
            "issue": _text_of(_first(item, ("issue", "issue_number", "no"))),
            "pages": _text_of(_first(item, ("pages", "page_range", "page_numbers", "pagination"))),
            "year_suffix": _text_of(_first(item, ("year_suffix", "suffix"))),
            "status": _text_of(_first(item, ("status", "publication_status", "state", "correction_status", "retraction_status"))),
            "type_hint": _text_of(_first(item, ("type", "source_type", "kind", "publication_type", "entry_type"))),
            "peer_reviewed_hint": _first(item, ("peer_reviewed", "peerReviewed", "is_peer_reviewed")),
            "work_id": _text_of(_first(item, ("work_id", "work", "study_id", "family_id", "cluster_id", "version_of"))),
            "version": _text_of(_first(item, ("version", "edition", "label"))),
            "retracted": _first(item, ("retracted", "is_retracted")),
            "correction": _text_of(_first(item, ("correction", "erratum", "corrigendum", "expression_of_concern"))),
            "corrected_hint": _first(item, ("corrected", "is_corrected", "has_correction")),
            "preprint_hint": _first(item, ("preprint", "is_preprint", "posted_preprint")),
            "ref_hint": _first(item, ("ref_hint", "ref_hints", "ref_id", "ref", "reference", "reference_number", "ref_number", "ref_num", "citation", "citation_number", "cites", "number")),
            "locator_text": _text_of(_first(item, ("locator", "location", "page", "section", "paragraph", "anchor", "where", "position", "line"))),
            "note": _text_of(_first(item, ("note", "notes", "comment", "remark"))),
            "abstract": _text_of(_first(item, ("abstract", "summary", "snippet"))),
        }
        text = _text_of(_first(item, ("text", "passage", "excerpt", "content", "fulltext", "full_text", "quote", "body", "evidence")))
        if text:
            base["text"] = text
            base["text_kind"] = "passage"
        elif base.get("abstract"):
            base["text"] = base["abstract"]
            base["text_kind"] = "abstract"
        else:
            base["text"] = ""
            base["text_kind"] = "none"
    else:
        base = {"source_id": f"S{idx}", "text": _text_of(item), "text_kind": "passage"}

    versions = item.get("versions") if isinstance(item, dict) else None
    if isinstance(versions, list) and versions:
        for vi, ver in enumerate(versions):
            if not isinstance(ver, dict):
                continue
            rec = dict(base)
            for k_src, k_dst in (("title", "title"), ("authors", "authors"), ("year", "year"), ("venue", "venue"),
                                 ("doi", "doi"), ("arxiv", "arxiv"), ("pmid", "pmid"), ("url", "url"), ("status", "status"),
                                 ("volume", "volume"), ("issue", "issue"), ("pages", "pages"),
                                 ("year_suffix", "year_suffix"),
                                 ("type", "type_hint"), ("source_type", "type_hint"), ("peer_reviewed", "peer_reviewed_hint"),
                                 ("version", "version"), ("label", "version"), ("work_id", "work_id"),
                                 ("abstract", "abstract"), ("text", "text"), ("fulltext", "text"), ("passage", "text"),
                                 ("locator", "locator_text"), ("note", "note")):
                if k_src in ver and ver[k_src] not in (None, ""):
                    rec[k_dst] = ver[k_src] if k_dst == "peer_reviewed_hint" else _text_of(ver[k_src])
            if "text" in ver and ver.get("text"):
                rec["text_kind"] = "passage"
            elif "abstract" in ver and ver.get("abstract"):
                rec["text"] = _text_of(ver["abstract"])
                rec["text_kind"] = "abstract"
            rec["source_id"] = f"{base.get('source_id', 'S' + str(idx))}{chr(97 + vi) if vi < 26 else '_' + str(vi)}"
            rec["origin"] = origin
            out.append(rec)
        return out
    base["origin"] = origin
    base.setdefault("text_kind", "none")
    out.append(base)
    return out


# ---------------------------------------------------------------------------
# Harvesting
# ---------------------------------------------------------------------------

def _classify_doc_role(name: str, role_hint: str = "") -> str:
    low = (name + " " + role_hint).lower()
    if any(k in low for k in ("task", "prompt", "brief", "instruction")):
        return "task"
    if any(k in low for k in ("reference", "bibliograph", "refs")):
        return "references"
    if any(k in low for k in ("source", "evidence", "citation_text", "retrieved")):
        return "source"
    if any(k in low for k in ("manuscript", "paper", "article", "fulltext", "full_text", "draft", "main_text", "maintext", "preprint")):
        return "manuscript"
    if any(k in low for k in ("rubric", "criteria", "checklist")):
        return "rubric"
    return "extra"


def _extract_pdf_text(path: Path):
    errors = []
    exe = shutil.which("pdftotext")
    if exe:
        try:
            cp = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, timeout=90)
            if cp.returncode == 0 and len(cp.stdout) > 60:
                text, enc = read_text_bytes(cp.stdout)
                return normalize_newlines(text), "pdftotext"
            errors.append(f"pdftotext rc={cp.returncode}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"pdftotext failed: {type(exc).__name__}")
    for modname in ("pypdf", "PyPDF2", "fitz", "pdfminer.high_level"):
        try:
            if modname == "pypdf":
                from pypdf import PdfReader  # type: ignore
                reader = PdfReader(str(path))
                text = "\n\n".join((pg.extract_text() or "") for pg in reader.pages)
            elif modname == "PyPDF2":
                from PyPDF2 import PdfReader  # type: ignore
                reader = PdfReader(str(path))
                text = "\n\n".join((pg.extract_text() or "") for pg in reader.pages)
            elif modname == "fitz":
                import fitz  # type: ignore
                doc = fitz.open(str(path))
                text = "\n\n".join(pg.get_text() for pg in doc)
            else:
                from pdfminer.high_level import extract_text  # type: ignore
                text = extract_text(str(path))
            if text and len(text.strip()) > 60:
                return normalize_newlines(text), modname
            errors.append(f"{modname}: empty text")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{modname}: {type(exc).__name__}")
    return None, "; ".join(errors) if errors else "no pdf text backend available"


class Harvester:
    def __init__(self, case_path=None, task_path=None, with_dirs=None, case_obj=None):
        self.case_path = Path(case_path).resolve() if case_path else None
        self.case_dir = self.case_path.parent if self.case_path else None
        self.task_path = Path(task_path).resolve() if task_path else None
        self.with_dirs = [Path(d).resolve() for d in (with_dirs or [])]
        self.case_obj = case_obj
        self.bundle = {
            "case_id": None,
            "case_path": str(self.case_path) if self.case_path else None,
            "input_dir": str(self.case_dir) if self.case_dir else None,
            "task_text": "",
            "task_title": "",
            "docs": [],
            "references": [],
            "refs_raw_texts": [],
            "sources": [],
            "claims_input": [],
            "rubric": {"facets": [], "raw": []},
            "output_contract": None,
            "contract_fields": [],
            "warnings": [],
            "not_checked": [],
            "input_files": [],
            "pdf_attempts": [],
            "rubric_requested_facets": [],
        }
        self._doc_hashes = {}
        self._ref_counter = 0
        self._source_counter = 0
        self._seen_files = set()

    # -- helpers ---------------------------------------------------------
    def warn(self, msg: str):
        if msg not in self.bundle["warnings"]:
            self.bundle["warnings"].append(msg)

    def _record_file(self, path: Path, role: str, kind: str):
        try:
            raw = path.read_bytes()
            rec = {"name": path.name, "bytes": len(raw), "sha256_12": sha256_short(raw), "kind": kind, "role": role}
        except OSError:
            rec = {"name": path.name, "bytes": 0, "sha256_12": "", "kind": kind, "role": role}
        key = (rec["name"], rec["sha256_12"], role)
        if not any((x["name"], x["sha256_12"], x["role"]) == key for x in self.bundle["input_files"]):
            self.bundle["input_files"].append(rec)

    def add_doc(self, name: str, text: str, role: str, origin: str, encoding: str = "utf-8", force: bool = False):
        text = normalize_newlines(text or "")
        if not text.strip():
            return None
        h = sha256_text(text)
        if not force and h in self._doc_hashes:
            existing = self._doc_hashes[h]
            # prefer manuscript role over extra/source when duplicate
            priority = {"manuscript": 3, "references": 2, "rubric": 2, "source": 1, "extra": 1, "task": 0}
            if priority.get(role, 0) > priority.get(existing["role"], 0):
                existing["role"] = role
            return existing
        doc = {"name": name, "text": text, "role": role, "origin": origin, "encoding": encoding, "chars": len(text)}
        self.bundle["docs"].append(doc)
        self._doc_hashes[h] = doc
        return doc

    def add_task_text(self, text: str):
        text = normalize_newlines(text or "")
        if text.strip() and not self.bundle["task_text"]:
            self.bundle["task_text"] = text

    # -- case JSON walk --------------------------------------------------
    def set_contract(self, obj):
        if self.bundle["output_contract"] is None:
            self.bundle["output_contract"] = obj
        elif isinstance(self.bundle["output_contract"], list):
            self.bundle["output_contract"].append(obj)
        else:
            self.bundle["output_contract"] = [self.bundle["output_contract"], obj]

    def add_rubric(self, obj):
        self.bundle["rubric"]["raw"].append(obj)

    def _parse_refs_value(self, key: str, value, parent_path: str):
        if isinstance(value, str):
            if value.strip():
                self.bundle["refs_raw_texts"].append(value)
                self.add_doc(f"references_{len(self.bundle['refs_raw_texts'])}.txt", value, "references", f"{parent_path}.{key}", force=True)
            return
        for item in _as_list(value):
            self._add_ref(item, origin=f"{parent_path}.{key}")

    def _add_ref(self, item, origin):
        self._ref_counter += 1
        rec = normalize_reference(item, number=None, origin=origin, idx=self._ref_counter)
        self.bundle["references"].append(rec)

    def _parse_sources_value(self, key: str, value, parent_path: str):
        if isinstance(value, dict):
            # mapping id -> record, or a single source record
            looks_single = any(k in value for k in ("title", "text", "abstract", "doi", "passage", "excerpt", "venue", "authors"))
            if looks_single:
                items = [value]
            else:
                items = []
                for k, v in value.items():
                    if isinstance(v, dict):
                        vv = dict(v)
                        vv.setdefault("id", k)
                        items.append(vv)
                    else:
                        items.append({"id": k, "text": _text_of(v)})
        else:
            items = _as_list(value)
        for item in items:
            self._source_counter += 1
            for rec in normalize_source(item, idx=self._source_counter, origin=f"{parent_path}.{key}"):
                self.bundle["sources"].append(rec)
                self._source_counter += 1

    def _harvest_material_entry(self, item, origin: str):
        if isinstance(item, str):
            p = self._resolve_path(item)
            if p is not None:
                self._ingest_path(p, role_hint=_classify_doc_role(p.name))
            else:
                self.add_doc(f"material_{len(self.bundle['docs']) + 1}.txt", item, "extra", origin)
            return
        if not isinstance(item, dict):
            return
        name = _text_of(_first(item, ("name", "filename", "file_name", "path", "title"), f"material_{len(self.bundle['docs']) + 1}"))
        role_hint = _text_of(_first(item, ("role", "type", "kind", "category"), ""))
        text = _first(item, ("text", "content", "body", "fulltext", "full_text", "manuscript"))
        if isinstance(text, str) and text.strip():
            self.add_doc(name if "." in name else name + ".txt", text, _classify_doc_role(name, role_hint), origin)
            return
        path_val = _first(item, ("path", "file", "filename", "file_path", "source_path", "href"))
        if isinstance(path_val, str):
            p = self._resolve_path(path_val)
            if p is not None:
                self._ingest_path(p, role_hint=role_hint)
            else:
                self.warn(f"referenced material not found: {path_val}")
        for sub_key in ("sections", "chunks", "documents", "files", "parts"):
            if sub_key in item:
                for sub in _as_list(item[sub_key]):
                    self._harvest_material_entry(sub, f"{origin}.{sub_key}")

    def _resolve_path(self, raw: str):
        s = str(raw).strip()
        if not s or "\n" in s:
            return None
        candidates = []
        p = Path(s)
        if p.is_absolute():
            candidates.append(p)
        else:
            if self.case_dir:
                candidates.append(self.case_dir / p)
            if self.case_path:
                candidates.append(self.case_path.parent / p)
            for d in self.with_dirs:
                candidates.append(d / p)
        for c in candidates:
            try:
                if c.is_file():
                    return c.resolve()
            except OSError:
                continue
        return None

    def _ingest_path(self, p: Path, role_hint: str = ""):
        key = str(p).lower()
        if key in self._seen_files:
            return
        self._seen_files.add(key)
        suffix = p.suffix.lower()
        if suffix in PDF_SUFFIXES:
            text, info = _extract_pdf_text(p)
            if text:
                self.add_doc(p.name, text, _classify_doc_role(p.name, role_hint), f"pdf:{info}", encoding="pdf-text")
                self.bundle["pdf_attempts"].append({"name": p.name, "ok": True, "backend": info})
                self._record_file(p, _classify_doc_role(p.name, role_hint), "pdf")
            else:
                self.bundle["pdf_attempts"].append({"name": p.name, "ok": False, "detail": info})
                self._record_file(p, "pdf_unparsed", "pdf")
                self.warn(f"PDF text could not be extracted from {p.name} ({info}); extract text with the environment PDF tool and pass it with --with-dir or --task.")
                self.bundle["not_checked"].append({
                    "facet": "harvest", "item": p.name, "reason": "pdf_text_unavailable",
                    "detail": info, "hint": "run the environment pdf-text-tool/ocr-tool, save a UTF-8 .txt/.md file, then rerun with --with-dir",
                })
            return
        if suffix in JSON_SUFFIXES:
            self._record_file(p, "json", "json")
            try:
                obj = load_json_file(p)
            except InputError as exc:
                self.warn(str(exc))
                return
            low = p.stem.lower()
            sample = obj if isinstance(obj, list) else ([obj] if isinstance(obj, dict) else [])
            sample_dicts = [x for x in sample if isinstance(x, dict)]
            looks_refs = bool(sample_dicts) and all(
                any(k in x for k in ("authors", "author", "year", "doi", "venue", "journal", "title"))
                and not any(k in x for k in ("text", "passage", "excerpt", "abstract", "fulltext", "full_text", "ref_id", "source_id"))
                for x in sample_dicts
            )
            looks_sources = bool(sample_dicts) and all(
                any(k in x for k in ("text", "passage", "excerpt", "abstract", "fulltext", "full_text", "ref_id", "source_id", "versions"))
                for x in sample_dicts
            )
            if any(k in low for k in ("reference", "bibliograph", "refs")) or looks_refs and not looks_sources:
                self._parse_refs_value(p.stem, obj, "file")
                return
            if any(k in low for k in ("source", "evidence", "cited", "retrieval")) or looks_sources:
                self._parse_sources_value(p.stem, obj, "file")
                return
            sub = Harvester(case_path=self.case_path, task_path=self.task_path, with_dirs=self.with_dirs)
            sub.bundle = self.bundle
            sub._doc_hashes = self._doc_hashes
            sub._ref_counter = self._ref_counter
            sub._source_counter = self._source_counter
            sub._seen_files = self._seen_files
            sub._harvest_obj(obj, p.stem, top=True, is_extra_file=True)
            self._ref_counter = sub._ref_counter
            self._source_counter = sub._source_counter
            return
        if suffix in TEXT_SUFFIXES:
            try:
                text, enc, truncated, nbytes = load_text_file(p)
            except OSError as exc:
                self.warn(f"cannot read {p.name}: {type(exc).__name__}")
                return
            role = _classify_doc_role(p.name, role_hint)
            if p.name.lower() == "task.md":
                role = "task"
            self._record_file(p, role, "text")
            if truncated:
                self.warn(f"{p.name} exceeds {MAX_TEXT_BYTES} bytes and was truncated for review; verify the omitted part manually.")
            if role == "task":
                self.add_task_text(text)
            elif role == "rubric":
                self.add_rubric(text)
                self.add_doc(p.name, text, "rubric", "file", encoding=enc)
            else:
                self.add_doc(p.name, text, role, "file", encoding=enc)
            return
        self.warn(f"unsupported file type ignored: {p.name}")

    def _harvest_obj(self, obj, path_name: str, top: bool = True, is_extra_file: bool = False):
        if isinstance(obj, str):
            if len(obj.strip()) >= 20 and not self.bundle["task_text"] and not is_extra_file:
                pass
            return
        if isinstance(obj, list):
            for i, item in enumerate(obj):
                self._harvest_obj(item, f"{path_name}[{i}]", top=False, is_extra_file=is_extra_file)
            return
        if not isinstance(obj, dict):
            return
        # case_id
        if not is_extra_file or self.bundle["case_id"] is None:
            if self.bundle["case_id"] is None:
                for k in CASE_ID_KEYS:
                    if k in obj and isinstance(obj[k], (str, int)) and str(obj[k]).strip():
                        self.bundle["case_id"] = obj[k]
                        break
        # title
        if not self.bundle["task_title"]:
            for k in ("title", "title_zh", "paper_title", "manuscript_title"):
                if k in obj and isinstance(obj[k], str) and obj[k].strip():
                    if k in ("paper_title", "manuscript_title") or "task" in path_name or top:
                        self.bundle["task_title"] = obj[k].strip()
                        break
        for key, value in obj.items():
            if not isinstance(key, str):
                continue
            kl = key.lower()
            sub_path = f"{path_name}.{key}" if path_name else key
            if kl in CONTRACT_KEYS:
                self.set_contract(value)
                continue
            if kl in RUBRIC_KEYS:
                self.add_rubric(value)
                continue
            if kl in REFERENCE_KEYS:
                self._parse_refs_value(key, value, path_name)
                continue
            if kl in SOURCE_KEYS:
                self._parse_sources_value(key, value, path_name)
                continue
            if kl in CLAIM_KEYS and isinstance(value, (list, dict)):
                if isinstance(value, list):
                    self.bundle["claims_input"].extend(value)
                else:
                    self.bundle["claims_input"].append(value)
                continue
            if kl in MATERIAL_KEYS and isinstance(value, (list, dict)):
                for item in _as_list(value):
                    self._harvest_material_entry(item, sub_path)
                continue
            if kl in ("path", "file", "filename", "file_path", "source_path") and isinstance(value, str):
                p = self._resolve_path(value)
                if p is not None:
                    self._ingest_path(p, role_hint=_text_of(obj.get("role", "")))
                continue
            if isinstance(value, str):
                if kl in TASK_KEYS and len(value) > 10:
                    self.add_task_text(value)
                elif kl in MANUSCRIPT_KEYS and len(value) > 40:
                    title = _text_of(_first(obj, ("name", "filename", "title"), "")) or f"{path_name}_{key}"
                    if "." not in title:
                        title += ".txt"
                    self.add_doc(title, value, "manuscript", sub_path)
                elif kl in ("abstract",) and len(value) > 40 and "title" in obj:
                    # abstract inside a material/source record; handled by source record path if present
                    pass
                elif kl in ("task_md", "task_description", "task_markdown"):
                    self.add_task_text(value)
                elif len(value) > 400 and kl in ("content", "body", "text_block", "scientific_material"):
                    self.add_doc(f"{path_name}_{key}.txt", value, _classify_doc_role(f"{path_name} {key}"), sub_path)
                continue
            if isinstance(value, (dict, list)):
                # nested container: check if it is a list of source-like / material-like objects
                if kl in ("materials", "material", "inputs", "attachments"):
                    for item in _as_list(value):
                        self._harvest_material_entry(item, sub_path)
                    continue
                self._harvest_obj(value, sub_path, top=False, is_extra_file=is_extra_file)

    # -- main entry ------------------------------------------------------
    def harvest(self) -> dict:
        if self.case_obj is not None:
            self._harvest_obj(self.case_obj, "case")
        elif self.case_path is not None:
            if not self.case_path.is_file():
                raise InputError(f"case file not found: {self.case_path.name}")
            obj = load_json_file(self.case_path)
            if not isinstance(obj, (dict, list)):
                raise InputError(f"case JSON must be an object or array, got {type(obj).__name__}")
            raw = self.case_path.read_bytes()
            self._record_file(self.case_path, "case", "json")
            self._harvest_obj(obj, "case")
            if self.bundle["case_id"] is None:
                self.bundle["case_id"] = self.case_path.stem
        if self.bundle["case_id"] is None and self.task_path and self.task_path.is_file():
            # look for "case_id: ..." in task.md
            try:
                tt, _enc, _tr, _nb = load_text_file(self.task_path)
                m = re.search(r"case[_ ]id\s*[:：]\s*([A-Za-z0-9._-]+)", tt, re.I)
                if m:
                    self.bundle["case_id"] = m.group(1)
            except OSError:
                pass
        if self.bundle["case_id"] is None:
            self.bundle["case_id"] = (self.case_path.stem if self.case_path else "unknown-case")
        if self.case_dir is not None:
            self._scan_files(self.case_dir, exclude={self.case_path, self.task_path})
        elif self.case_obj is None:
            self._scan_files(Path.cwd(), exclude={self.task_path})
            # when no case file is given, scanning cwd is a best-effort fallback;
            # an explicit case object relies only on with_dirs to avoid noisy inputs
        for d in self.with_dirs:
            self._scan_files(d, exclude={self.case_path, self.task_path})
        if self.task_path is not None and self.task_path.is_file():
            try:
                tt, enc, tr, nb = load_text_file(self.task_path)
                self.add_task_text(tt)
                self._record_file(self.task_path, "task", "text")
            except OSError as exc:
                self.warn(f"cannot read task file: {type(exc).__name__}")
        self._finalize()
        return self.bundle

    def _scan_files(self, folder: Path, exclude=None):
        exclude = {p.resolve() for p in (exclude or []) if p is not None}
        if not folder.is_dir():
            self.warn(f"scan directory not found: {folder.name}")
            return
        count = 0
        for p in sorted(folder.rglob("*")):
            if count >= MAX_SCAN_FILES:
                self.warn(f"file scan limit {MAX_SCAN_FILES} reached in {folder.name}; remaining files were not read.")
                break
            try:
                if not p.is_file() or p.is_symlink():
                    continue
            except OSError:
                continue
            if p.name.lower() in ("case.json", "task.md"):
                continue
            if p.resolve() in exclude:
                continue
            rel_parts = p.relative_to(folder).parts
            if any(part.startswith(".") or part == "__pycache__" or part == "extracted" for part in rel_parts[:-1]):
                continue
            suffix = p.suffix.lower()
            if suffix in TEXT_SUFFIXES or suffix in JSON_SUFFIXES or suffix in PDF_SUFFIXES:
                count += 1
                self._ingest_path(p)

    def _finalize(self):
        b = self.bundle
        # dedupe docs by name+hash (keep roles priority order manuscript, references, rubric, source, extra, task)
        role_prio = {"manuscript": 5, "references": 4, "rubric": 3, "source": 2, "extra": 1, "task": 0}
        docs = sorted(b["docs"], key=lambda d: (-role_prio.get(d["role"], 0), d["name"]))
        seen_hash = {}
        kept = []
        for d in docs:
            h = sha256_text(d["text"])
            if h in seen_hash:
                continue
            seen_hash[h] = d
            kept.append(d)
        if not any(d["role"] == "manuscript" for d in kept):
            # promote the longest non-task, non-reference doc to manuscript
            cands = [d for d in kept if d["role"] in ("extra", "source") and len(d["text"]) >= 200]
            if cands:
                longest = max(cands, key=lambda d: len(d["text"]))
                longest["role"] = "manuscript"
                b["warnings"].append(f"no explicit manuscript field found; treating longest text document '{longest['name']}' as the manuscript")
        order = {"manuscript": 0, "references": 1, "rubric": 2, "extra": 3, "source": 4, "task": 5, "pdf_unparsed": 6}
        kept.sort(key=lambda d: (order.get(d["role"], 9), d["name"]))
        for i, d in enumerate(kept, start=1):
            d["doc_index"] = i
        b["docs"] = kept
        # task title fallback
        if not b["task_title"]:
            tt = b["task_text"]
            m = re.search(r"^#{1,6}\s+(.+)$", tt, re.M)
            if m:
                b["task_title"] = m.group(1).strip()
            else:
                first = next((ln.strip() for ln in tt.splitlines() if ln.strip()), "")
                b["task_title"] = first[:120]
        # task text fallback from task doc
        if not b["task_text"]:
            for d in kept:
                if d["role"] == "task":
                    b["task_text"] = d["text"]
                    break
        # rubric facets from task/rubric/contract text
        b["rubric_requested_facets"] = detect_requested_facets(
            "\n".join([b["task_text"], json.dumps(b["rubric"]["raw"], ensure_ascii=False) if b["rubric"]["raw"] else ""])
        )
        if isinstance(b["output_contract"], dict):
            b["contract_fields"] = extract_contract_fields(b["output_contract"])
        elif isinstance(b["output_contract"], list):
            fields = []
            for item in b["output_contract"]:
                fields.extend(extract_contract_fields(item))
            b["contract_fields"] = dedupe(fields)
        else:
            b["contract_fields"] = []
        # if no sources/refs but docs role references/source exist, leave to higher modules
        if not b["docs"]:
            b["warnings"].append("no reviewable text was found in the input; result will be partial and list not_checked facets")
        return b


def dedupe(seq):
    out = []
    for x in seq:
        if x not in out:
            out.append(x)
    return out


FACET_KEYWORDS = {
    "factual": ("事实核验", "事实核查", "事实错误", "factual", "fact check", "fact-check", "source reliability", "来源可靠", "撤稿", "retract", "版本差异", "version"),
    "citation_support": ("引用支持", "引文语义", "引用是否支持", "citation support", "over-inference", "过度推断", "引文", "citation"),
    "method_design": ("方法设计", "方法学", "method design", "methodology", "study design", "missing control", "对照"),
    "statistical_report": ("统计报告", "数值与统计", "统计一致性", "statistical report", "statistics", "sample size", "样本量", "显著性", "significance"),
    "argument_chain": ("论证链", "论证", "逻辑", "argument chain", "argument", "conclusion jump", "overgeneralization", "循环论证"),
    "academic_norm": ("学术规范", "规范", "academic norm", "academic integrity", "ethics", "伦理", "利益冲突", "conflict of interest", "数据可用性", "data availability", "作者贡献", "author contributions"),
}


def detect_requested_facets(text: str):
    low = (text or "").lower()
    found = []
    for facet, kws in FACET_KEYWORDS.items():
        if facet.lower() in low or any(kw.lower() in low for kw in kws):
            found.append(facet)
    return found


def extract_contract_fields(contract) -> list:
    fields = []

    def walk(obj, depth=0):
        if depth > 8:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).lower()
                if kl in ("required_fields", "fields", "required", "output_fields", "deliverables", "must_include", "required_keys", "columns", "required_top_level_fields"):
                    if isinstance(v, list):
                        for item in v:
                            if isinstance(item, str):
                                fields.append(item)
                            elif isinstance(item, dict):
                                for kk in ("name", "field", "key", "id"):
                                    if isinstance(item.get(kk), str):
                                        fields.append(item[kk])
                                        break
                    elif isinstance(v, dict):
                        fields.extend(str(x) for x in v.keys())
                    elif isinstance(v, str):
                        fields.append(v)
                elif kl in ("properties", "schema", "output_schema") and isinstance(v, dict):
                    if kl == "properties":
                        fields.extend(str(x) for x in v.keys())
                    else:
                        walk(v, depth + 1)
                elif isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", item):
                    fields.append(item)
                elif isinstance(item, dict):
                    for kk in ("name", "field", "key"):
                        if isinstance(item.get(kk), str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", item[kk]):
                            fields.append(item[kk])
                            break
                    walk(item, depth + 1)
                else:
                    walk(item, depth + 1)

    walk(contract)
    return dedupe(fields)
