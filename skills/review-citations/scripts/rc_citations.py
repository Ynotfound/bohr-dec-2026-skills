"""Citation marker parsing, reference entry parsing and citation matching.

Standard library only. Deterministic. Best-effort parsing is always labelled:
low-confidence parses are flagged so the reviewer can inspect the raw entry.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from rc_io import dedupe, normalize_newlines

STOP_FOR_MATCH = {
    "et", "al", "and", "the", "of", "for", "in", "on", "at", "by", "to", "a", "an", "de", "van", "von", "der", "den", "la", "le",
}

_CJK_RE = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def basic_tokens(text: str):
    """Lowercased Latin word tokens plus CJK character bigrams (no stopword removal)."""
    if not text:
        return []
    t = unicodedata.normalize("NFKC", text).lower()
    tokens = []
    for m in re.finditer(r"[a-z][a-z0-9]*(?:['\-][a-z0-9]+)*", t):
        w = m.group(0)
        if "'" in w or "-" in w:
            tokens.extend(p for p in re.split(r"['\-]", w) if p)
        else:
            tokens.append(w)
    for m in re.finditer(r"[\u3400-\u9fff\uf900-\ufaff]+", t):
        run = m.group(0)
        if len(run) == 1:
            tokens.append(run)
        else:
            for i in range(len(run) - 1):
                tokens.append(run[i:i + 2])
    return tokens


def norm_title(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = re.sub(r"^[\s\W_]+|[\s\W_]+$", "", t)
    t = re.sub(r"\s+", " ", t)
    return t


def title_key(text: str):
    toks = [w for w in basic_tokens(text) if len(w) > 1 or has_cjk(w)]
    # drop leading article words
    return tuple(t for t in toks if t not in ("a", "an", "the"))


# ---------------------------------------------------------------------------
# Reference entries from text
# ---------------------------------------------------------------------------

_ENTRY_START = re.compile(r"(?m)^[ \t]*(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)])[ \t]+")


def extract_reference_entries(text: str, base: int = 0):
    """Return list of dicts: number, raw, char_start, char_end (absolute offsets)."""
    text = normalize_newlines(text)
    entries = []
    matches = list(_ENTRY_START.finditer(text))
    if matches:
        for i, m in enumerate(matches):
            s = m.start()
            e = matches[i + 1].start() if i + 1 < len(matches) else len(text)
            raw = text[s:e].strip()
            if not raw:
                continue
            raw_start = s + (len(text[s:e]) - len(text[s:e].lstrip()))
            raw_end = raw_start + len(raw)
            num = m.group(1) or m.group(2) or m.group(3)
            entries.append({"number": int(num) if num else None, "raw": raw,
                            "char_start": base + raw_start, "char_end": base + raw_end})
        return entries
    # no explicit numbering: split by blank lines, then by single lines if needed
    blocks = []
    pos = 0
    cur_start = None
    for line in text.split("\n"):
        if line.strip():
            if cur_start is None:
                cur_start = pos
            cur_end = pos + len(line)
        else:
            if cur_start is not None:
                blocks.append((cur_start, cur_end))
                cur_start = None
        pos += len(line) + 1
    if cur_start is not None:
        blocks.append((cur_start, cur_end))
    if len(blocks) <= 1:
        # try single-line entries: lines with year and reasonable length
        lines = []
        pos = 0
        for line in text.split("\n"):
            if len(line.strip()) >= 30 and re.search(r"(?:19|20)\d{2}", line):
                lines.append((pos, pos + len(line)))
            pos += len(line) + 1
        if len(lines) >= 2:
            blocks = lines
    for s, e in blocks:
        raw = text[s:e].strip()
        if not raw:
            continue
        rs = s + (len(text[s:e]) - len(text[s:e].lstrip()))
        entries.append({"number": None, "raw": raw, "char_start": base + rs, "char_end": base + rs + len(raw)})
    return entries


_DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>]+", re.I)
_ARXIV_RE = re.compile(r"arxiv[:\s]*([a-z\-]+(?:\.[a-z\-]+)?/\d{7}|\d{4}\.\d{4,5})(v\d+)?", re.I)
_PMID_RE = re.compile(r"pmid[:\s]*(\d{4,9})", re.I)
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.I)

_PREPRINT_HINTS = ("arxiv", "biorxiv", "medrxiv", "ssrn", "research square", "preprints.org", "preprint", "chemrxiv",
                   "techrxiv", "osf preprints", "psyarxiv", "socarxiv", "hal preprint")


def _clean_doi(doi: str) -> str:
    d = doi.strip().rstrip(".,;)]}>")
    return d.lower()


def parse_reference_entry(raw: str, number=None, origin=None, loc=None, origin_doc=None, idx=0, structured=None):
    """Parse a raw reference entry into structured fields with low-confidence flags."""
    raw = raw or ""
    text = re.sub(r"\s+", " ", normalize_newlines(raw)).strip()
    # leading "[n]" markers belong to numbering, not to authors or title
    text = re.sub(r"^\[\d{1,3}\]\s*", "", text)
    structured = structured or {}
    low = text.lower()
    quality = []

    # year: parenthetical first, else first year outside doi/url/arxiv
    year = None
    m_paren = re.search(r"[（(]((?:19|20)\d{2})[a-z]?[）)]", text)
    if m_paren:
        year = int(m_paren.group(1))
    if year is None:
        cleaned = _URL_RE.sub(" ", text)
        cleaned = _DOI_RE.sub(" ", cleaned)
        cleaned = _ARXIV_RE.sub(" ", cleaned)
        ys = re.findall(r"(?<!\d)((?:19|20)\d{2})[a-z]?(?!\d)", cleaned)
        if ys:
            year = int(ys[0])

    # identifiers
    doi = ""
    m = _DOI_RE.search(text)
    if m:
        doi = _clean_doi(m.group(0))
    arxiv = ""
    am = _ARXIV_RE.search(text)
    if am:
        arxiv = am.group(1)
    pmid = ""
    pm = _PMID_RE.search(text)
    if pm:
        pmid = pm.group(1)
    url = ""
    um = _URL_RE.search(text)
    if um:
        url = um.group(0).rstrip(".,;)]}")

    flags = set()
    if re.search(r"\bretracted\b|\bretraction\b|\bwithdrawn\b", low):
        flags.add("retracted")
    if re.search(r"\berratum\b|\bcorrigendum\b|\bcorrection\b", low):
        flags.add("correction")
    if "expression of concern" in low:
        flags.add("expression_of_concern")
    is_preprint = bool(arxiv) or any(h in low for h in _PREPRINT_HINTS)
    if is_preprint:
        flags.add("preprint")

    source_type = "unknown"
    if is_preprint:
        source_type = "preprint"
    elif re.search(r"proceedings|conference|symposium|workshop|abstract book", low):
        source_type = "conference"
    elif re.search(r"\bisbn\b|\bbook\b|\bpress\b|\bpublisher\b", low) and not re.search(r"\bjournal\b", low):
        source_type = "book"
    elif re.search(r"retrieved from|accessed (?:on|at)|web ?site|blog", low):
        source_type = "web"
    elif doi or re.search(r"journal|transactions|letters|review|annals|bulletin|quarterly|proceedings|medicine|science|nature|lancet|cell|plos|bmj|jama|archives", low):
        source_type = "journal"

    # authors and title
    authors = ""
    title = ""
    venue = ""
    author_candidates = []
    if has_cjk(text):
        segs = [s.strip() for s in re.split(r"[.。．]", text) if s.strip()]
        cjk_segs = [s for s in segs if has_cjk(s)]
        # title: longest CJK segment that is not venue-like and not the leading author list
        venue_like = re.compile(r"学报|杂志|期刊|出版社|大学|学院|journal|press|university", re.I)
        cand = [s for s in cjk_segs[1:] if not venue_like.search(s)]
        if not cand:
            cand = [s for s in cjk_segs if not venue_like.search(s)]
        if cand:
            title = max(cand, key=lambda s: len(s))
        if cjk_segs:
            authors = re.sub(r"\s*[（(](?:19|20)\d{2}[a-z]?[）)]\s*$", "", cjk_segs[0]).strip(" ,，;；")
        others = [s for s in cjk_segs[1:] if s != title]
        if others:
            venue = others[-1]
        if not title:
            quality.append("title_not_parsed")
    else:
        # quoted title
        qm = re.search(r"[\u201c\"]([^\u201d\"]{8,300})[\u201d\"]", text)
        if qm:
            title = qm.group(1).strip()
        else:
            # Numeric/Vancouver style entries put the year near the end:
            # "Smith J, Lee K. Title of the study. Journal Name. 2020;12(3):100-110."
            done_numeric = False
            if not m_paren:
                work = _PMID_RE.sub(" ", _ARXIV_RE.sub(" ", _DOI_RE.sub(" ", _URL_RE.sub(" ", text))))

                def _boiler(s):
                    sl = s.lower()
                    return (len(s) < 4 or sl.startswith(("doi", "http", "https", "arxiv", "pmid", "available",
                                                         "retrieved", "url", "epub"))
                            or bool(re.fullmatch(r"[\d\s\-\u2013\u2014(),;:.]+", s)))

                wsegs = [s.strip(" .") for s in re.split(r"\.\s+|\u3002", work)]
                wsegs = [s for s in wsegs if s]
                y_idx = [i for i, s in enumerate(wsegs) if _YEAR_RE.search(s)]
                yi = y_idx[-1] if y_idx else -1
                if len(wsegs) >= 3 and yi >= 2 and yi >= len(wsegs) - 2:
                    ti = None
                    for i in range(1, yi):
                        if _boiler(wsegs[i]):
                            continue
                        ti = i
                        break
                    if ti is not None:
                        title = wsegs[ti]
                        authors = wsegs[0].strip(" ,;.")
                        mid = [s for s in wsegs[ti + 1:yi] if not _boiler(s)]
                        if mid:
                            venue = " ".join(mid).strip(" ,;.")
                        else:
                            venue = re.sub(r"(?<!\d)(?:19|20)\d{2}.*$", "", wsegs[yi]).strip(" ,;.")
                        done_numeric = True
            if not done_numeric:
                # tail after parenthetical year or after authors block
                tail = text
                if m_paren:
                    tail = text[m_paren.end():]
                    authors = text[:m_paren.start()].strip(" ,;.")
                else:
                    ym = None
                    cleaned_for_y = _URL_RE.sub(" ", _DOI_RE.sub(" ", text))
                    ym = re.search(r"(?<!\d)(?:19|20)\d{2}[a-z]?(?!\d)", cleaned_for_y)
                    if ym:
                        tail = text[ym.end():]
                        authors = text[:ym.start()].strip(" ,;.")
                tail = tail.lstrip(" .:;,-\u2013\u2014")
                segs = [s.strip() for s in re.split(r"\.\s+|\u3002", tail) if s.strip()]
                for s in segs:
                    sl = s.lower()
                    if len(s) < 10:
                        continue
                    if sl.startswith(("doi", "http", "https", "arxiv", "pmid", "available", "retrieved", "url", "epub")):
                        continue
                    if re.fullmatch(r"[\d\s\-–—(),;]+", s):
                        continue
                    title = s.strip(" .")
                    break
                if title:
                    idx_title = tail.find(title)
                    rest = tail[idx_title + len(title):].lstrip(" .")
                    rsegs = [s.strip() for s in re.split(r"\.\s+", rest) if s.strip()]
                    for s in rsegs:
                        sl = s.lower()
                        if sl.startswith(("doi", "http", "https", "arxiv", "pmid", "available", "retrieved", "url")):
                            continue
                        venue = re.sub(r"\s*(?:doi|https?|arxiv|pmid)[:\s].*$", "", s, flags=re.I).strip(" ,;.")
                        if venue:
                            break
                if not title:
                    quality.append("title_not_parsed")

    # authors fallback
    if not authors:
        am2 = re.match(r"^(.{2,120}?)(?:[.,]\s*)?[（(]?(?:19|20)\d{2}", text)
        if am2:
            authors = am2.group(1).strip(" ,;.")
    if not authors:
        quality.append("authors_not_parsed")

    if authors:
        if has_cjk(authors):
            first = re.split(r"[,，、;；]", authors)[0].strip()
            author_candidates = [first] if first else []
        else:
            seg0 = re.split(r";|\band\b|&", authors)[0]
            seg0 = seg0.split(",")[0].strip() if "," in seg0 and "." not in seg0.split(",")[0] else seg0.strip()
            # for "J. Smith, K. Lee" the first comma part is "J. Smith"
            raw_tokens = [w for w in re.findall(r"[A-Za-z\u00c0-\u024f'\-]+", seg0) if w.lower() not in STOP_FOR_MATCH]
            # drop initials (single letters, with or without trailing dot lost here)
            names = [w for w in raw_tokens if len(w) > 1]
            if names:
                author_candidates = dedupe([names[-1].lower(), " ".join(n.lower() for n in names), names[0].lower()])
        if not author_candidates:
            quality.append("authors_not_parsed")

    # merge structured overrides
    out = {
        "raw": raw,
        "number": number,
        "authors": structured.get("authors") or authors,
        "year": _maybe_int(structured.get("year")) or year,
        "title": structured.get("title") or title,
        "venue": structured.get("venue") or venue,
        "doi": _clean_doi(structured.get("doi") or doi),
        "arxiv": structured.get("arxiv") or arxiv,
        "pmid": structured.get("pmid") or pmid,
        "url": structured.get("url") or url,
        "abstract": structured.get("abstract") or "",
        "type_hint": structured.get("type_hint") or "",
        "status_hint": structured.get("status_hint") or "",
        "note": structured.get("note") or "",
        "work_id": structured.get("work_id") or "",
        "version": structured.get("version") or "",
        "origin": origin or structured.get("origin") or "text",
        "origin_doc": origin_doc or structured.get("origin_doc"),
        "loc": loc if loc is not None else structured.get("loc"),
        "idx": idx,
        "author_candidates": author_candidates,
        "title_key": title_key(title or structured.get("title") or ""),
        "parse_quality": quality,
    }
    # apply hints
    hint_text = " ".join([out["type_hint"], out["status_hint"], out["note"]]).lower()
    if re.search(r"\bretract", hint_text):
        flags.add("retracted")
    if re.search(r"\b(erratum|corrigendum|correction)\b", hint_text):
        flags.add("correction")
    if "expression of concern" in hint_text:
        flags.add("expression_of_concern")
    if structured.get("peer_reviewed_hint") is False:
        source_type = "preprint" if source_type in ("unknown", "journal") else source_type
        flags.add("preprint")
    elif structured.get("peer_reviewed_hint") is True and source_type == "preprint" and not is_preprint:
        source_type = "journal"
    if "preprint" in hint_text or source_type == "preprint":
        flags.add("preprint")
    if structured.get("type_hint"):
        th = out["type_hint"].lower()
        if any(k in th for k in ("preprint", "posted-content", "posted_content")):
            source_type = "preprint"
            flags.add("preprint")
        elif any(k in th for k in ("journal", "article", "paper")):
            if source_type not in ("preprint",):
                source_type = "journal"
        elif "conference" in th or "proceedings" in th:
            source_type = "conference"
        elif "book" in th:
            source_type = "book"
    out["source_type"] = source_type
    out["flags"] = sorted(flags)
    out["is_preprint"] = "preprint" in flags
    out["retracted"] = "retracted" in flags
    out["corrected"] = "correction" in flags or "expression_of_concern" in flags
    if source_type in ("preprint",):
        out["peer_reviewed"] = False
    elif source_type in ("journal", "conference", "book"):
        out["peer_reviewed"] = True
    else:
        out["peer_reviewed"] = None
    return out


def _maybe_int(value):
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        m = re.search(r"(?:19|20)\d{2}", value)
        if m:
            return int(m.group(0))
    return None


# ---------------------------------------------------------------------------
# Citation markers
# ---------------------------------------------------------------------------

_NUMERIC_BRACKET = re.compile(r"\[(\^?)(\d{1,4}(?:\s*[\-\u2013\u2014,;]\s*\d{1,4})*)\]")
_YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})([a-z]?)(?!\d)")
_PAREN_GROUP = re.compile(r"[（(]([^（）()]{3,220})[）)]")
_NARRATIVE = re.compile(
    r"\b([A-Z][A-Za-z\u00c0-\u024f'\u2019\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\u00c0-\u024f'\u2019\-]+|&\s*[A-Z][A-Za-z\u00c0-\u024f'\u2019\-]+))?)\s*[（(]((?:19|20)\d{2})([a-z]?)[）)]"
)
_LEAD_WORDS = re.compile(r"^\s*(?:e\.g\.,?|i\.e\.,?|see|cf\.|for example,?|for review,?)\s*", re.I)


def _expand_numeric(spec: str):
    nums = []
    for part in re.split(r"[,;]", spec):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,4})\s*[\-\u2013\u2014]\s*(\d{1,4})", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a <= b and b - a <= 60:
                nums.extend(range(a, b + 1))
            else:
                nums.extend([a, b])
        elif re.fullmatch(r"\d{1,4}", part):
            nums.append(int(part))
    return dedupe(nums)


def _parse_author_segment(seg: str):
    seg = _LEAD_WORDS.sub("", seg.strip()).strip()
    seg = seg.strip(" ,;.\uff0c\uff1b")
    m = re.search(r"[（(]?\s*((?:19|20)\d{2})([a-z]?)\s*[）)]?\s*$", seg)
    if not m:
        return None
    year = m.group(1)
    suffix = m.group(2) or ""
    authors_raw = seg[:m.start()].strip(" ,;.\uff0c\uff1b（()）")
    if not authors_raw:
        return None
    return {"authors_raw": authors_raw, "year": year, "suffix": suffix}


def _author_candidates_from_raw(authors_raw: str):
    if has_cjk(authors_raw):
        name = re.sub(r"[等编和与及\s]", "", authors_raw)
        return [name] if name else []
    cands = []
    for w in re.findall(r"[A-Za-z\u00c0-\u024f'\u2019\-]+", authors_raw):
        wl = w.lower()
        if wl in STOP_FOR_MATCH or len(w) <= 1:
            continue
        cands.append(wl)
    # first token and last token are the most useful surname candidates
    ordered = dedupe(([cands[0], " ".join(cands), cands[-1]] if len(cands) > 1 else cands))
    return ordered


def parse_citation_markers(text: str):
    """Find citation markers in one sentence or passage. Offsets are relative to text."""
    markers = []
    used = []

    def overlaps(a, b):
        for s, e in used:
            if a < e and b > s:
                return True
        return False

    for m in _NUMERIC_BRACKET.finditer(text or ""):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        caret = bool(m.group(1))
        nums = _expand_numeric(m.group(2))
        if not nums:
            continue
        items = [{"number": n, "raw": str(n), "style": "numeric"} for n in nums]
        markers.append({"start": s, "end": e, "raw": m.group(0), "style": "numeric_footnote" if caret else "numeric", "items": items})
        used.append((s, e))

    for m in _NARRATIVE.finditer(text or ""):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        authors_raw = m.group(1).strip()
        if authors_raw.lower() in ("table", "figure", "fig", "section", "eq", "model", "phase", "stage", "week", "day", "month", "year", "study", "trial", "version"):
            continue
        year = m.group(2)
        suffix = m.group(3) or ""
        markers.append({
            "start": s, "end": e, "raw": m.group(0), "style": "author_year",
            "items": [{"authors_raw": authors_raw, "year": year, "suffix": suffix, "style": "narrative"}],
        })
        used.append((s, e))

    for m in _PAREN_GROUP.finditer(text or ""):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        inner = m.group(1)
        if not _YEAR_RE.search(inner) or not re.search(r"[A-Za-z\u00c0-\u024f\u4e00-\u9fff]", inner):
            continue
        items = []
        for seg in re.split(r"[;\uff1b]", inner):
            parsed = _parse_author_segment(seg)
            if parsed:
                parsed["style"] = "parenthetical"
                items.append(parsed)
        if not items:
            continue
        markers.append({"start": s, "end": e, "raw": m.group(0), "style": "author_year", "items": items})
        used.append((s, e))

    markers.sort(key=lambda x: x["start"])
    return markers


# ---------------------------------------------------------------------------
# Reference collection and citation resolution
# ---------------------------------------------------------------------------

def collect_references(bundle, segs):
    """Combine structured and text-parsed references; assign unique ref_id."""
    refs = []
    for r in bundle.get("references", []):
        refs.append(dict(r))
    # reference docs and references sections in manuscript docs
    ref_docs = []
    for doc in bundle["docs"]:
        seg = segs.get(doc["name"])
        if seg is None:
            continue
        if doc["role"] == "references":
            ref_docs.append((doc, seg, 0, len(doc["text"])))
            continue
        # references section inside any manuscript/extra doc
        for h in seg["headings"]:
            if h["kind"] == "references":
                start = h["char_end"]
                end = len(doc["text"])
                for h2 in seg["headings"]:
                    if h2["char_start"] > h["char_start"]:
                        end = h2["char_start"]
                        break
                ref_docs.append((doc, seg, start, end))
                break
    for doc, seg, start, end in ref_docs:
        text = doc["text"][start:end]
        entries = extract_reference_entries(text, base=start)
        for ent in entries:
            from rc_io import locate_span
            loc = locate_span(seg, ent["char_start"], ent["char_end"])
            rec = parse_reference_entry(ent["raw"], number=ent["number"], origin="references_section",
                                        loc=loc, origin_doc=doc["name"], idx=len(refs) + 1)
            refs.append(rec)
    # If structured refs exist without locator, try to locate their raw text in reference docs/sections
    _attach_ref_locators(refs, segs)
    # merge structured and text-parsed copies of the same entry.
    # Two numbered entries with the same DOI but different numbers are kept
    # separate on purpose: that is a duplicate reference-list entry (D01).
    merged = []
    seen = defaultdict(list)

    def base_key_of(r):
        if r.get("doi"):
            return "doi:" + r["doi"].lower()
        if r.get("raw"):
            return "raw:" + re.sub(r"\s+", " ", r["raw"]).strip().lower()
        if len(r.get("title_key") or ()) >= 3:
            return "title:" + " ".join(r["title_key"])
        return None

    for r in refs:
        base_key = base_key_of(r)
        target = None
        if base_key:
            for cand in seen[base_key]:
                if cand.get("number") is None or r.get("number") is None or cand.get("number") == r.get("number"):
                    target = cand
                    break
        if target is not None:
            base = target
            for f in ("authors", "year", "title", "venue", "doi", "arxiv", "url", "abstract", "work_id"):
                if not base.get(f) and r.get(f):
                    base[f] = r[f]
            if not base.get("raw") and r.get("raw"):
                base["raw"] = r["raw"]
            if base.get("number") is None and r.get("number") is not None:
                base["number"] = r["number"]
            if base.get("loc") is None and r.get("loc") is not None:
                base["loc"] = r["loc"]
                base["origin_doc"] = r.get("origin_doc")
            continue
        if base_key:
            seen[base_key].append(r)
        merged.append(r)
    refs = merged
    # assign unique ref_id
    used_ids = set()
    for i, r in enumerate(refs, start=1):
        num = r.get("number")
        if num is not None:
            rid = str(num)
        else:
            rid = f"R{i}"
        while rid in used_ids:
            rid = f"{rid}_{i}"
        used_ids.add(rid)
        r["ref_id"] = rid
        r["idx"] = i
        r["cited"] = False
        r["cited_by"] = []
        r.setdefault("flags", [])
        r.setdefault("title_key", title_key(r.get("title", "")))
    return refs


def _attach_ref_locators(refs, segs):
    for r in refs:
        if r.get("loc") is not None:
            continue
        raw = r.get("raw") or ""
        if not raw:
            continue
        probe = raw[:80]
        for dname, seg in segs.items():
            doc = seg["doc"]
            if doc["role"] not in ("manuscript", "references", "extra"):
                continue
            idx = doc["text"].find(probe)
            if idx >= 0:
                from rc_io import locate_span
                r["loc"] = locate_span(seg, idx, idx + len(raw))
                r["origin_doc"] = dname
                break


def build_reference_index(refs):
    by_num = {}
    by_author_year = defaultdict(list)
    by_surname = defaultdict(list)
    for r in refs:
        num = r.get("number")
        if num is not None and str(num) not in by_num:
            by_num[str(num)] = r
        yr = r.get("year")
        for cand in r.get("author_candidates", []):
            if yr:
                by_author_year[(cand, str(yr))].append(r)
            by_surname[cand].append(r)
        if r.get("authors"):
            for tok in basic_tokens(r["authors"])[:8]:
                if len(tok) >= 3 and tok not in STOP_FOR_MATCH:
                    if yr:
                        by_author_year[(tok, str(yr))].append(r)
                    by_surname[tok].append(r)
    for k in by_author_year:
        by_author_year[k] = dedupe_refs(by_author_year[k])
    for k in by_surname:
        by_surname[k] = dedupe_refs(by_surname[k])
    return by_num, by_author_year, by_surname


def dedupe_refs(items):
    out = []
    ids = set()
    for r in items:
        rid = r.get("ref_id") or id(r)
        if rid in ids:
            continue
        ids.add(rid)
        out.append(r)
    return out


def resolve_item(item, by_num, by_author_year, by_surname):
    """Resolve one citation item to a reference. Returns dict."""
    if item.get("style") == "numeric" or "number" in item:
        num = str(item.get("number"))
        ref = by_num.get(num)
        if ref is None:
            return {"resolved": False, "ref": None, "resolution": "numeric_not_found", "year_mismatch": False}
        return {"resolved": True, "ref": ref, "resolution": "number", "year_mismatch": False}
    year = str(item.get("year") or "")
    cands = _author_candidates_from_raw(item.get("authors_raw", ""))
    for c in cands:
        hits = by_author_year.get((c, year))
        if hits:
            return {"resolved": True, "ref": hits[0], "resolution": "author_year", "year_mismatch": False}
    # fallback: same surname, different year -> year mismatch candidate
    for c in cands:
        hits = by_surname.get(c, [])
        if hits:
            def ydiff(r):
                try:
                    return abs(int(r.get("year")) - int(year))
                except (TypeError, ValueError):
                    return 99
            hits_sorted = sorted(hits, key=lambda r: (ydiff(r), str(r.get("ref_id"))))
            best = hits_sorted[0]
            if ydiff(best) <= 3:
                return {"resolved": True, "ref": best, "resolution": "author_year_mismatch", "year_mismatch": True}
    return {"resolved": False, "ref": None, "resolution": "unresolved", "year_mismatch": False}


def duplicate_groups_of_refs(refs):
    """Group references that are duplicates by DOI, arXiv id or normalized title."""
    parent = list(range(len(refs)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    key_map = {}
    for i, r in enumerate(refs):
        keys = []
        if r.get("doi"):
            keys.append("doi:" + r["doi"].lower())
        if r.get("arxiv"):
            base = re.sub(r"v\d+$", "", r["arxiv"].lower())
            keys.append("arxiv:" + base)
        tk = r.get("title_key") or ()
        if len(tk) >= 3:
            keys.append("title:" + " ".join(tk))
        if r.get("work_id"):
            keys.append("work:" + r["work_id"].lower())
        for k in keys:
            if k in key_map:
                union(i, key_map[k])
            else:
                key_map[k] = i
    groups = defaultdict(list)
    for i in range(len(refs)):
        groups[find(i)].append(i)
    out = []
    for root, idxs in groups.items():
        if len(idxs) > 1:
            out.append([refs[i] for i in sorted(idxs)])
    out.sort(key=lambda g: (g[0].get("idx", 0), g[0].get("ref_id", "")))
    return out


def analyze_citations(bundle, segs, refs, claims_by_sentence=None):
    """Resolve every citation marker in manuscript sentences; annotate references."""
    by_num, by_ay, by_sur = build_reference_index(refs)
    by_ref_id = {r["ref_id"]: r for r in refs}
    occurrences = []
    missing = []
    year_mismatches = []
    counter = 0
    for doc in bundle["docs"]:
        if doc["role"] not in ("manuscript", "extra"):
            continue
        seg = segs.get(doc["name"])
        if seg is None:
            continue
        for sent in seg["sentences"]:
            if sent["section_kind"] == "references":
                continue
            markers = parse_citation_markers(sent["quote"])
            if not markers:
                continue
            sent["citation_markers"] = []
            for mk in markers:
                for item in mk["items"]:
                    counter += 1
                    res = resolve_item(item, by_num, by_ay, by_sur)
                    ref = res["ref"]
                    occ = {
                        "id": f"O{counter:03d}",
                        "doc": sent["doc"],
                        "sid": sent["sid"],
                        "marker": mk["raw"],
                        "marker_style": mk["style"],
                        "item_raw": item.get("number") if item.get("style") == "numeric" else f"{item.get('authors_raw')} ({item.get('year')}{item.get('suffix', '')})",
                        "style": mk["style"],
                        "ref_id": ref["ref_id"] if ref else None,
                        "ref_number": ref.get("number") if ref else item.get("number"),
                        "resolved": bool(res["resolved"]),
                        "resolution": res["resolution"],
                        "year_mismatch": bool(res["year_mismatch"]),
                        "claim_id": None,
                        "sent_ref": sent["sid"],
                    }
                    occurrences.append(occ)
                    sent["citation_markers"].append(occ)
                    if not res["resolved"]:
                        missing.append(occ)
                    elif res["year_mismatch"]:
                        year_mismatches.append(occ)
                    if ref:
                        ref["cited"] = True
                        ref["cited_by"].append(occ["id"])
    # document order ids
    for i, occ in enumerate(occurrences, start=1):
        occ["id"] = f"O{i:03d}"
    # duplicate grouping
    dup_groups = duplicate_groups_of_refs(refs)
    # duplicate numbering
    num_map = defaultdict(list)
    for r in refs:
        if r.get("number") is not None:
            num_map[r["number"]].append(r)
    dup_numbers = [g for g in num_map.values() if len(g) > 1]
    uncited = [r for r in refs if not r.get("cited")]
    return {
        "occurrences": occurrences,
        "missing": missing,
        "year_mismatches": year_mismatches,
        "duplicate_groups": dup_groups,
        "duplicate_numbers": dup_numbers,
        "uncited": uncited,
        "by_ref_id": by_ref_id,
        "stats": {
            "references": len(refs),
            "occurrences": len(occurrences),
            "unique_cited_refs": len({o["ref_id"] for o in occurrences if o["ref_id"]}),
            "unresolved_occurrences": len(missing),
            "year_mismatch_occurrences": len(year_mismatches),
            "uncited_references": len(uncited),
            "duplicate_groups": len(dup_groups),
            "numbered_references": sum(1 for r in refs if r.get("number") is not None),
            "author_year_only_references": sum(1 for r in refs if r.get("number") is None),
        },
    }
