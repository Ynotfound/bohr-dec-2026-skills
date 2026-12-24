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


def fold_diacritics(text: str) -> str:
    """Fold Latin diacritics (Muller matches M\u00fcller) via NFKD + drop combining marks."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFKC", stripped)


def norm_doi(doi: str) -> str:
    """Normalise a DOI: lowercase, strip resolver URL / doi: prefix and trailing punctuation."""
    d = str(doi or "").strip().lower()
    d = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", d)
    d = re.sub(r"^doi:\s*", "", d)
    return d.rstrip(".,;)]}>")


def basic_tokens(text: str):
    """Lowercased Latin word tokens plus CJK character bigrams (no stopword removal)."""
    if not text:
        return []
    t = fold_diacritics(text).lower()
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

# "[n] " / "(n) " entries may omit the space after the marker; bare "n." keeps requiring a space
_ENTRY_START = re.compile(r"(?m)^[ \t]*(?:\[(\d{1,3})\]|\((\d{1,3})\))[ \t]*|^[ \t]*(\d{1,3})[.)][ \t]+")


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


_DOI_LIKE_RE = re.compile(r"\b10\.([A-Za-z0-9]{2,9})/([^\s\"'<>]+)", re.I)
_VOL_ISSUE_PAGES_RE = re.compile(
    r"(?<!\d)(\d{1,4})\s*[（(](\d{1,4})[）)]\s*[:：]\s*([A-Za-z]?\d{1,5}(?:\s*[\-\u2013\u2014]\s*[A-Za-z]?\d{1,5})?|e\d{3,7})")
_VOL_PAGES_RE = re.compile(
    r"(?<!\d)(\d{1,4})\s*[:：]\s*([A-Za-z]?\d{1,5}\s*[\-\u2013\u2014]\s*[A-Za-z]?\d{1,5}|e\d{3,7})(?!\d)")
_VOL_LABEL_RE = re.compile(r"\b(?:vol\.?|volume)\s*(\d{1,4})\b", re.I)
_ISSUE_LABEL_RE = re.compile(r"\b(?:no\.?|issue)\s*(\d{1,4})\b", re.I)
_PAGES_LABEL_RE = re.compile(r"\b(?:pp?\.?|pages?)\s*([A-Za-z]?\d{1,5}(?:\s*[\-\u2013\u2014]\s*[A-Za-z]?\d{1,5})?)", re.I)
_YEAR_SUFFIX_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}([a-f])(?!\w)")
_PLACEHOLDER_TOKEN_RE = re.compile(r"x{3,}|tbd|pending|placeholder|unknown|todo", re.I)

# --- trailing-bibliography and year-at-end (Nature/APA style) helpers ---
_REF_SEG_BOILER_PREFIX = ("doi", "http", "https", "arxiv", "pmid", "available", "retrieved", "url", "epub")
_REF_NAME_PART_RE = re.compile(r"^[A-Z][a-z\u2019'-]+\.?$|^[A-Z]{1,3}\.?$")
_REF_INITIALS_RE = re.compile(r"(?:^|[\s,&])(?:[A-Z]\.(?:\s*[A-Z]\.)*)(?=$|[\s,&])")
_REF_VOL_ISSUE_COMMA_PAGES_RE = re.compile(
    r"(?<!\d)(\d{1,3})\s*[\uff08(](\d{1,4})[\uff09)]\s*[,\uff0c]\s*"
    r"([A-Za-z]?\d{1,5}(?:\s*[-\u2013\u2014]\s*[A-Za-z]?\d{1,5})?|e\d{3,7})(?!\d)")
_REF_VOL_COMMA_PAGES_RE = re.compile(
    r"(?<!\d)(\d{1,3})\s*[,\uff0c]\s*([A-Za-z]?\d{1,5}\s*[-\u2013\u2014]\s*[A-Za-z]?\d{1,5})(?!\d)")
_REF_YEAR_PAREN_RE = re.compile(r"[\uff08(](?:19|20)\d{2}[a-z]?[\uff09)]")


def _ref_seg_boiler(s):
    sl = s.lower()
    return (len(s) < 4 or sl.startswith(_REF_SEG_BOILER_PREFIX)
            or bool(re.fullmatch(r"[\d\s\-\u2013\u2014(),;:.]+", s)))


def _ref_seg_authorish(s):
    """True for author-block fragments split off by initials ("Smith, J", "& Doe, B", "et al")."""
    sl = s.strip()
    low = sl.lower()
    if not sl:
        return True
    if sl.startswith("&") or low.startswith("and ") or low.startswith("et al"):
        return True
    if _REF_INITIALS_RE.search(sl) and (re.search(r"[,&]", sl) or re.search(r"\band\b", sl)):
        return True
    parts = [p.strip() for p in re.split(r";|&|\band\b|,", sl) if p.strip()]
    return len(parts) >= 2 and all(_REF_NAME_PART_RE.match(p) for p in parts)


def _biblio_tail_match(work):
    """Volume/issue/pages from the end of the entry: APA `12(3), 345-356`, Nature `555, 123-456`.

    Only used when the colon/label patterns found nothing; the match must close the
    entry (only a parenthetical year, punctuation or identifier prefix may follow),
    so page-like numbers inside a title are not picked up.
    """
    tail_start = max(0, len(work) - 160)
    tail = work[tail_start:]
    for rx, with_issue in ((_REF_VOL_ISSUE_COMMA_PAGES_RE, True), (_REF_VOL_COMMA_PAGES_RE, False)):
        for m in rx.finditer(tail):
            after = work[tail_start + m.end():]
            after = _REF_YEAR_PAREN_RE.sub(" ", after)
            after = re.sub(r"\b(?:epub|ahead of print|pt\.?|suppl\.?|supplement)\b[^.;]*", " ", after, flags=re.I)
            after = re.sub(r"\b(?:doi|pmid|arxiv|url)\b\s*:?\s*", " ", after, flags=re.I)
            if re.sub(r"[\s.,;:)\]]+", "", after):
                continue
            if with_issue:
                return m.group(1), m.group(2), _norm_pages(m.group(3))
            return m.group(1), "", _norm_pages(m.group(2))
    return None


def _year_at_end_parts(text, m_paren):
    """Parse Nature-style entries whose parenthetical year closes the entry:
    `Smith, J. A. & Doe, B. C. Title of the study. Nature 555, 123-456 (2020).`
    Returns (authors, title, venue) or None when the layout is not recognised."""
    if not m_paren:
        return None
    after = text[m_paren.end():].strip(" .,;:")
    after = re.sub(r"^(?:doi:?\s*\S+|https?://\S+|www\.\S+|pmid:?\s*\d+|arxiv:\s*\S+)\s*[.,;]?$",
                   "", after, flags=re.I).strip(" .,;:")
    if after:
        return None
    pre = text[:m_paren.start()].strip(" .,;:")
    if len(pre) < 20:
        return None
    work = _PMID_RE.sub(" ", _ARXIV_RE.sub(" ", _DOI_RE.sub(" ", _URL_RE.sub(" ", pre))))
    segs = [s.strip(" ,;:") for s in re.split(r"\.\s+|\u3002", work) if s.strip(" ,;:")]
    seen_author = False
    for i, s in enumerate(segs):
        if _ref_seg_boiler(s):
            continue
        if not seen_author:
            if not _ref_seg_authorish(s):
                return None
            seen_author = True
            continue
        if _ref_seg_authorish(s):
            continue
        if len(s) >= 8 and re.search(r"[A-Za-z]{3,}", s) and not re.search(r"\d\s*,\s*\d", s):
            venue = " ".join(x for x in segs[i + 1:] if not _ref_seg_boiler(x)).strip(" ,;")
            return " ".join(segs[:i]).strip(" ,;"), s, venue
        return None
    return None


def _norm_pages(value) -> str:
    p = re.sub(r"[\u2013\u2014]", "-", str(value or "").strip().lower())
    return re.sub(r"\s+", "", p)


def _extract_biblio(text: str):
    """Best-effort volume/issue/pages/year-suffix extraction from a reference string."""
    work = _URL_RE.sub(" ", text or "")
    work = _DOI_LIKE_RE.sub(" ", work)
    work = _ARXIV_RE.sub(" ", work)
    work = _PMID_RE.sub(" ", work)
    volume = issue = pages = ""
    m = _VOL_ISSUE_PAGES_RE.search(work)
    if m:
        volume, issue, pages = m.group(1), m.group(2), _norm_pages(m.group(3))
    else:
        m2 = _VOL_PAGES_RE.search(work)
        if m2:
            volume, pages = m2.group(1), _norm_pages(m2.group(2))
        else:
            v = _VOL_LABEL_RE.search(work)
            if v:
                volume = v.group(1)
            p = _PAGES_LABEL_RE.search(work)
            if p:
                pages = _norm_pages(p.group(1))
            if not volume and not pages:
                tm = _biblio_tail_match(work)
                if tm:
                    volume, issue, pages = tm
        i = _ISSUE_LABEL_RE.search(work)
        if i and not issue:
            issue = i.group(1)
    ys = _YEAR_SUFFIX_RE.search(work)
    year_suffix = ys.group(1).lower() if ys else ""
    return {"volume": volume, "issue": issue, "pages": pages, "year_suffix": year_suffix}


def _identifier_issues(text: str, doi: str, arxiv: str, pmid: str, url: str):
    """Detect placeholder or malformed DOI/arXiv/PMID/URL identifiers."""
    issues = set()
    low = (text or "").lower()
    m = _DOI_LIKE_RE.search(low)
    if m:
        prefix, suffix = m.group(1), m.group(2)
        if not prefix.isdigit() or _PLACEHOLDER_TOKEN_RE.search(suffix):
            issues.add("placeholder_doi")
    if doi:
        prefix, _, suffix = doi.partition("/")
        if not re.fullmatch(r"10\.\d{4,9}", prefix) or _PLACEHOLDER_TOKEN_RE.search(suffix):
            issues.add("placeholder_doi")
    if re.search(r"arxiv[:\s]*(?:x{3,}|tbd|pending|placeholder|unknown|todo)", low):
        issues.add("placeholder_arxiv")
    if re.search(r"pmid[:\s]*(?:x{3,}|tbd|pending|placeholder|unknown|todo|0+\b)", low):
        issues.add("placeholder_pmid")
    if url and re.search(r"https?://(?:www\.)?(?:example\.(?:com|org|net)|placeholder|invalid|localhost)", url, re.I):
        issues.add("placeholder_url")
    return sorted(issues)


def _hint_true(value):
    """Interpret boolean-ish metadata hints ('corrected': true / 'yes' / 'retracted' / 'medRxiv')."""
    if value is True:
        return True
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "yes", "y", "1", "preprint", "retracted", "retraction", "corrected", "correction", "erratum", "withdrawn"):
            return True
        return bool(re.search(r"preprint|medrxiv|biorxiv|arxiv", low))
    return False


def parse_reference_entry(raw: str, number=None, origin=None, loc=None, origin_doc=None, idx=0, structured=None):
    """Parse a raw reference entry into structured fields with low-confidence flags."""
    raw = raw or ""
    text = re.sub(r"\s+", " ", normalize_newlines(raw)).strip()
    # leading enumerators ("[n]", "(n)", "n.", "n)") belong to numbering, not to authors/title
    text = re.sub(r"^\s*(?:[\[(]\d{1,3}[\])]\s*|\d{1,3}[.)][ 	]+)", "", text)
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
                    yet = _year_at_end_parts(text, m_paren)
                    if yet:
                        authors, title, venue = yet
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
            author_candidates = _author_candidates_from_raw(authors)
        else:
            seg0 = re.split(r";|\band\b|&", authors)[0]
            seg0 = seg0.split(",")[0].strip() if "," in seg0 and "." not in seg0.split(",")[0] else seg0.strip()
            seg0 = fold_diacritics(seg0)
            # for "J. Smith, K. Lee" the first comma part is "J. Smith"
            raw_tokens = [w for w in re.findall(r"[A-Za-z'\u2019\-]+", seg0) if w.lower() not in STOP_FOR_MATCH]
            # drop initials (single letters, with or without trailing dot lost here)
            names = [w for w in raw_tokens if len(w) > 1]
            if names:
                author_candidates = dedupe([names[-1].lower(), " ".join(n.lower() for n in names), names[0].lower()])
        if not author_candidates:
            quality.append("authors_not_parsed")

    bib = _extract_biblio(text)
    final_doi = _clean_doi(str(structured.get("doi") or doi))
    final_arxiv = str(structured.get("arxiv") or arxiv or "")
    final_pmid = str(structured.get("pmid") or pmid or "")
    final_url = str(structured.get("url") or url or "")
    identifier_issues = _identifier_issues(text, final_doi, final_arxiv, final_pmid, final_url)
    if structured.get("identifier_issues"):
        identifier_issues = sorted(set(identifier_issues) | set(structured.get("identifier_issues") or []))
    if structured.get("authors"):
        author_candidates = _author_candidates_from_raw(str(structured.get("authors")))
    author_candidates = _clean_author_candidates(author_candidates, structured.get("author_candidates"))

    # merge structured overrides
    out = {
        "raw": raw,
        "number": number,
        "authors": structured.get("authors") or authors,
        "year": _maybe_int(structured.get("year")) or year,
        "title": structured.get("title") or title,
        "venue": structured.get("venue") or venue,
        "doi": final_doi,
        "arxiv": final_arxiv,
        "pmid": final_pmid,
        "url": final_url,
        "abstract": structured.get("abstract") or "",
        "type_hint": structured.get("type_hint") or "",
        "status_hint": structured.get("status_hint") or "",
        "note": structured.get("note") or "",
        "work_id": structured.get("work_id") or "",
        "version": structured.get("version") or "",
        "volume": str(structured.get("volume") or bib["volume"] or "").strip(),
        "issue": str(structured.get("issue") or bib["issue"] or "").strip(),
        "pages": _norm_pages(structured.get("pages") or bib["pages"] or ""),
        "year_suffix": str(structured.get("year_suffix") or bib["year_suffix"] or "").strip().lower(),
        "identifier_issues": identifier_issues,
        "origin": origin or structured.get("origin") or "text",
        "origin_doc": origin_doc or structured.get("origin_doc"),
        "loc": loc if loc is not None else structured.get("loc"),
        "idx": idx,
        "author_candidates": author_candidates,
        "parse_quality": quality,
    }
    out["title_key"] = title_key(out["title"] or "")
    # apply hints
    hint_text = " ".join([out["type_hint"], out["status_hint"], out["note"],
                          str(structured.get("retracted_hint") or ""),
                          str(structured.get("corrected_hint") or ""),
                          str(structured.get("preprint_hint") or "")]).lower()
    if _hint_true(structured.get("retracted_hint")) or re.search(r"\bretract", hint_text):
        flags.add("retracted")
    if _hint_true(structured.get("corrected_hint")) or re.search(r"\berrat(?:um|a)\b|\bcorrigend(?:um|a)\b|\bcorrect(?:ion|ed|ions)\b", hint_text):
        flags.add("correction")
    if "expression of concern" in hint_text:
        flags.add("expression_of_concern")
    if _hint_true(structured.get("preprint_hint")) or structured.get("peer_reviewed_hint") is False:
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
_NARRATIVE_BARE = re.compile(
    r"\b([A-Z][A-Za-z\u00c0-\u024f'\u2019\-]+(?:\s+(?:et\s+al\.?|and\s+[A-Z][A-Za-z\u00c0-\u024f'\u2019\-]+|&\s*[A-Z][A-Za-z\u00c0-\u024f'\u2019\-]+))?),?\s+((?:19|20)\d{2})([a-f]?)(?!\w)"
)
_NARRATIVE_CJK = re.compile(
    r"([\u3400-\u9fff]{2,4}(?:等人|等|和[\u3400-\u9fff]{1,4}|与[\u3400-\u9fff]{1,4}))\s*[（(]((?:19|20)\d{2})([a-f]?)[）)]"
)
_CJK_NON_AUTHORS = {"研究等", "患者等", "作者等", "数据等", "结果等", "方法等", "本文等", "试验等", "队列等",
                    "综述等", "报道等", "专家等", "学者等", "文献等", "受试者等", "参与者等"}
_TRAILING_YEARS_RE = re.compile(r"^(.*?)[,\s]+((?:(?:19|20)\d{2}[a-f]?\s*,\s*)*(?:19|20)\d{2}[a-f]?)$")


_NON_AUTHOR_WORDS = {
    "in", "on", "at", "since", "from", "between", "during", "by", "until", "till", "after", "before", "prior",
    "early", "late", "mid", "around", "about", "approximately", "circa", "over", "under", "nearly", "almost",
    "more", "less", "than", "overall", "worldwide", "world", "global", "national", "international", "local",
    "regional", "recent", "recently", "previously", "currently", "today", "now", "then", "when", "while",
    "whereas", "although", "though", "however", "moreover", "furthermore", "therefore", "thus", "hence",
    "finally", "first", "second", "third", "last", "next", "the", "this", "these", "those", "that", "there",
    "here", "it", "its", "we", "our", "us", "they", "their", "as", "of", "for", "to", "with", "within",
    "without", "and", "or", "but", "not", "all", "some", "many", "most", "few", "several", "both", "each",
    "every", "other", "another", "such", "same", "only", "also", "just", "even", "still", "yet", "never",
    "always", "often", "sometimes", "usually", "generally", "typically", "commonly", "table", "figure",
    "fig", "section", "appendix", "supplement", "chapter", "study", "trial", "group", "cohort", "report",
    "survey", "review", "analysis", "guideline", "guidelines", "consensus", "statement", "protocol",
    "registration", "version", "model", "phase", "stage", "wave", "round", "quarter", "spring", "summer",
    "autumn", "fall", "winter", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
    "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}
_MONTH_WORDS = {"january", "february", "march", "april", "may", "june", "july", "august", "september",
                "october", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep",
                "sept", "oct", "nov", "dec"}
_STARTER_NON_AUTHORS = {"in", "on", "at", "since", "from", "between", "during", "by", "until", "till",
                        "after", "before", "the", "this", "these", "those", "there", "when", "while",
                        "although", "though", "however", "moreover", "furthermore", "finally", "first",
                        "second", "third", "last", "next", "all", "some", "many", "most", "few", "several",
                        "both", "each", "every", "overall", "recently", "previously", "currently", "today"}


def _marker_author_ok(authors_raw: str) -> bool:
    """Reject prose date phrases ('In 2020', 'March and June 2021') as author-year markers."""
    a = fold_diacritics(authors_raw or "").strip()
    if not a:
        return False
    toks = [w for w in re.split(r"[\s.,;]+", a.lower()) if w and w not in ("et", "al")]
    if not toks:
        return False
    if len(toks) == 1:
        return toks[0] not in _NON_AUTHOR_WORDS
    if any(t in _MONTH_WORDS for t in toks):
        return False
    if toks[0] in _STARTER_NON_AUTHORS:
        return False
    return True


def _trailing_years(authors_raw: str):
    m = _TRAILING_YEARS_RE.match((authors_raw or "").strip())
    if not m:
        return None
    base = m.group(1).strip(" ,;.")
    if not base or not re.search(r"[A-Za-z\u00c0-\u024f\u4e00-\u9fff]", base):
        return None
    yrs = [(y, s or "") for y, s in re.findall(r"((?:19|20)\d{2})([a-f]?)", m.group(2))]
    return base, yrs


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
    raw = fold_diacritics(authors_raw or "")
    if has_cjk(raw):
        cleaned = re.sub(r"(?:等人|等|主编|编)", "", raw)
        parts = [p for p in re.split(r"[和与及、,，;；\s]+", cleaned) if p]
        if not parts:
            return []
        cands = list(parts[:3])
        if len(parts) > 1:
            cands.append("".join(parts))
        return dedupe(cands)
    cands = []
    for w in re.findall(r"[A-Za-z'\u2019\-]+", raw):
        wl = w.lower()
        if wl in STOP_FOR_MATCH or len(w) <= 1:
            continue
        cands.append(wl)
    # first token and last token are the most useful surname candidates
    ordered = dedupe(([cands[0], " ".join(cands), cands[-1]] if len(cands) > 1 else cands))
    return ordered


def _clean_author_candidates(cands, extra=None):
    out = []
    for c in list(cands or []) + list(extra or []):
        text = fold_diacritics(str(c or "")).strip().lower()
        if not text:
            continue
        if has_cjk(text):
            for part in _author_candidates_from_raw(text):
                if part not in out:
                    out.append(part)
        elif text not in out:
            out.append(text)
    return out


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
        if not _marker_author_ok(authors_raw) or authors_raw.lower() in ("eq", "week", "day", "month", "year"):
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
                extra = _trailing_years(parsed.get("authors_raw", ""))
                if extra:
                    base, yrs = extra
                    for yy, suf in yrs:
                        items.append({"authors_raw": base, "year": yy, "suffix": suf, "style": "parenthetical"})
                parsed["style"] = "parenthetical"
                items.append(parsed)
        if not items:
            continue
        markers.append({"start": s, "end": e, "raw": m.group(0), "style": "author_year", "items": items})
        used.append((s, e))

    # narrative citations without parentheses: "Smith et al. 2020", "Smith and Lee 2020"
    for m in _NARRATIVE_BARE.finditer(text or ""):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        authors_raw = m.group(1).strip()
        if not _marker_author_ok(authors_raw) or authors_raw.lower().split()[0] in ("eq", "week", "day", "month", "year"):
            continue
        markers.append({
            "start": s, "end": e, "raw": m.group(0), "style": "author_year_bare",
            "items": [{"authors_raw": authors_raw, "year": m.group(2), "suffix": m.group(3) or "", "style": "narrative"}],
        })
        used.append((s, e))

    # CJK narrative citations: "\u5f20\u4e09\u7b49\uff082020\uff09", "\u674e\u660e\u4e0e\u738b\u82b3\uff082020\uff09"
    for m in _NARRATIVE_CJK.finditer(text or ""):
        s, e = m.start(), m.end()
        if overlaps(s, e):
            continue
        authors_raw = m.group(1).strip()
        if authors_raw in _CJK_NON_AUTHORS:
            continue
        markers.append({
            "start": s, "end": e, "raw": m.group(0), "style": "author_year_cjk",
            "items": [{"authors_raw": authors_raw, "year": m.group(2), "suffix": m.group(3) or "", "style": "narrative"}],
        })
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
        if r.get("_structured") and ("author_candidates" not in r or "flags" not in r):
            # structured reference records still need parsed keys (author candidates, title key,
            # identifier flags, volume/issue/pages) so that author-year matching and metadata checks work
            title_hint = r.get("title") or ""
            year_hint = r.get("year") or ""
            ym = re.search(r"(?:19|20)\d{2}", str(year_hint)) if year_hint else None
            year_str = ym.group(0) if ym else str(year_hint or "")
            synthetic_raw = " ".join(str(x) for x in (r.get("authors") or "", f"({year_str})" if year_str else "",
                                                       title_hint, r.get("venue") or "") if x)
            structured = {k: r.get(k) for k in (
                "authors", "year", "title", "venue", "doi", "arxiv", "pmid", "url", "abstract", "type_hint",
                "status_hint", "peer_reviewed_hint", "work_id", "version", "note", "volume", "issue", "pages",
                "year_suffix", "author_candidates", "identifier_issues",
                "retracted_hint", "corrected_hint", "preprint_hint") if r.get(k) not in (None, "")}
            parsed = parse_reference_entry(
                r.get("raw") or synthetic_raw, number=r.get("number"),
                origin=r.get("origin") or "structured", loc=r.get("loc"), origin_doc=r.get("origin_doc"),
                idx=r.get("idx") or 0, structured=structured)
            parsed["raw"] = r.get("raw") or parsed.get("raw") or ""
            parsed["published_date"] = r.get("published_date") or ""
            parsed["idx"] = r.get("idx") or 0
            if r.get("raw"):
                # raw text is authoritative for the locator; keep structured overrides for fields
                parsed["_raw_backed"] = True
            refs.append(parsed)
        else:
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
            for f in ("authors", "year", "title", "venue", "doi", "arxiv", "pmid", "url", "abstract", "work_id",
                      "volume", "issue", "pages", "year_suffix"):
                if not base.get(f) and r.get(f):
                    base[f] = r[f]
            if not base.get("identifier_issues") and r.get("identifier_issues"):
                base["identifier_issues"] = list(r["identifier_issues"])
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
            cand = fold_diacritics(str(cand or "")).strip().lower()
            if not cand:
                continue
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


def _work_signature(ref):
    """Identity of the cited work; duplicate entries of one work share a signature."""
    if ref.get("doi"):
        return "doi:" + norm_doi(ref["doi"])
    if ref.get("arxiv"):
        return "arxiv:" + re.sub(r"v\d+$", "", str(ref["arxiv"]).lower())
    if ref.get("work_id"):
        return "work:" + str(ref["work_id"]).lower()
    tk = ref.get("title_key") or ()
    if len(tk) >= 3:
        return "title:" + " ".join(tk)
    return "raw:" + re.sub(r"\s+", " ", str(ref.get("raw") or "")).strip().lower()


def resolve_item(item, by_num, by_author_year, by_surname):
    """Resolve one citation item to a reference. Returns dict.

    When several distinct works share the same author-year key the first entry is
    returned deterministically and ``ambiguous`` is set with all candidate ref_ids.
    """
    if item.get("style") == "numeric" or "number" in item:
        num = str(item.get("number"))
        ref = by_num.get(num)
        if ref is None:
            return {"resolved": False, "ref": None, "resolution": "numeric_not_found",
                    "year_mismatch": False, "ambiguous": False, "candidates": []}
        return {"resolved": True, "ref": ref, "resolution": "number",
                "year_mismatch": False, "ambiguous": False, "candidates": []}
    year = str(item.get("year") or "")
    suffix = str(item.get("suffix") or "").strip().lower()
    cands = _author_candidates_from_raw(item.get("authors_raw", ""))
    for c in cands:
        hits = by_author_year.get((c, year))
        if hits:
            hits = dedupe_refs(hits)
            if suffix:
                suffixed = [r for r in hits if str(r.get("year_suffix") or "").strip().lower() == suffix]
                if suffixed:
                    hits = suffixed
            chosen = hits[0]
            distractors = {_work_signature(r) for r in hits}
            return {"resolved": True, "ref": chosen, "resolution": "author_year", "year_mismatch": False,
                    "ambiguous": len(distractors) > 1,
                    "candidates": [r.get("ref_id") for r in hits] if len(hits) > 1 else []}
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
                return {"resolved": True, "ref": best, "resolution": "author_year_mismatch",
                        "year_mismatch": True, "ambiguous": False, "candidates": []}
    return {"resolved": False, "ref": None, "resolution": "unresolved",
            "year_mismatch": False, "ambiguous": False, "candidates": []}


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


def near_duplicate_groups_of_refs(refs, exact_groups=None, min_jaccard=0.75):
    """Group references with near-identical titles that are not exact duplicates.

    Exact duplicates (shared DOI/arXiv/title key) are handled by duplicate_groups_of_refs;
    this catches entries whose titles differ by a word or two (possible copy/mis-citation).
    """
    exact_sets = [{r.get("ref_id") for r in g} for g in (exact_groups or [])]

    def same_exact(a, b):
        ra, rb = a.get("ref_id"), b.get("ref_id")
        return any(ra in s and rb in s for s in exact_sets)

    parents = list(range(len(refs)))

    def find(x):
        while parents[x] != x:
            parents[x] = parents[parents[x]]
            x = parents[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parents[rb] = ra

    for i in range(len(refs)):
        for j in range(i + 1, len(refs)):
            a, b = refs[i], refs[j]
            if same_exact(a, b):
                continue
            sa, sb = set(a.get("title_key") or ()), set(b.get("title_key") or ())
            if len(sa) < 4 or len(sb) < 4:
                continue
            jac = len(sa & sb) / len(sa | sb)
            if jac >= min_jaccard:
                union(i, j)
    groups = defaultdict(list)
    for i in range(len(refs)):
        groups[find(i)].append(i)
    out = []
    for root, idxs in groups.items():
        if len(idxs) < 2:
            continue
        idxs = sorted(idxs)
        sims = []
        for k1 in range(len(idxs)):
            for k2 in range(k1 + 1, len(idxs)):
                a, b = refs[idxs[k1]], refs[idxs[k2]]
                sa, sb = set(a.get("title_key") or ()), set(b.get("title_key") or ())
                if sa and sb:
                    sims.append(len(sa & sb) / len(sa | sb))
        out.append({"refs": [refs[i] for i in idxs], "similarity": round(max(sims), 3) if sims else 0.0})
    out.sort(key=lambda g: (g["refs"][0].get("idx", 0), str(g["refs"][0].get("ref_id", ""))))
    return out


def analyze_citations(bundle, segs, refs, claims_by_sentence=None):
    """Resolve every citation marker in manuscript sentences; annotate references."""
    by_num, by_ay, by_sur = build_reference_index(refs)
    by_ref_id = {r["ref_id"]: r for r in refs}
    occurrences = []
    missing = []
    year_mismatches = []
    ambiguous = []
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
                    res = resolve_item(item, by_num, by_ay, by_sur)
                    ref = res["ref"]
                    if mk["style"] == "author_year_bare" and not res["resolved"]:
                        raw_l = str(mk.get("raw") or "").lower()
                        if " et al" not in raw_l and " and " not in raw_l and "&" not in raw_l:
                            # bare "Word 2020" whose word is not in the reference list: likely a prose date
                            continue
                    counter += 1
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
                        "ambiguous": bool(res.get("ambiguous")),
                        "candidate_ref_ids": list(res.get("candidates") or []),
                        "claim_id": None,
                        "sent_ref": sent["sid"],
                    }
                    occurrences.append(occ)
                    sent["citation_markers"].append(occ)
                    if not res["resolved"]:
                        missing.append(occ)
                    elif res["year_mismatch"]:
                        year_mismatches.append(occ)
                    if occ["ambiguous"]:
                        ambiguous.append(occ)
                    cited_refs = []
                    if ref:
                        cited_refs.append(ref)
                    if occ["ambiguous"]:
                        # every candidate entry is plausibly the cited work; treat as cited
                        # pending manual disambiguation so D02 is not raised spuriously
                        for cid in occ["candidate_ref_ids"]:
                            cr = by_ref_id.get(cid)
                            if cr is not None and cr is not ref:
                                cited_refs.append(cr)
                    for cr in cited_refs:
                        cr["cited"] = True
                        cr["cited_by"].append(occ["id"])
    # document order ids
    for i, occ in enumerate(occurrences, start=1):
        occ["id"] = f"O{i:03d}"
    # duplicate grouping
    dup_groups = duplicate_groups_of_refs(refs)
    near_groups = near_duplicate_groups_of_refs(refs, dup_groups)
    # duplicate numbering
    num_map = defaultdict(list)
    for r in refs:
        if r.get("number") is not None:
            num_map[r["number"]].append(r)
    dup_numbers = [g for g in num_map.values() if len(g) > 1]
    uncited = [r for r in refs if not r.get("cited")]
    numbered_refs = [r for r in refs if r.get("number") is not None]
    style_undetected = bool(numbered_refs) and len(numbered_refs) >= 2 and not occurrences
    return {
        "occurrences": occurrences,
        "style_undetected": style_undetected,
        "missing": missing,
        "year_mismatches": year_mismatches,
        "ambiguous": ambiguous,
        "duplicate_groups": dup_groups,
        "near_duplicate_groups": near_groups,
        "duplicate_numbers": dup_numbers,
        "uncited": uncited,
        "by_ref_id": by_ref_id,
        "stats": {
            "references": len(refs),
            "occurrences": len(occurrences),
            "unique_cited_refs": len({o["ref_id"] for o in occurrences if o["ref_id"]}),
            "unresolved_occurrences": len(missing),
            "year_mismatch_occurrences": len(year_mismatches),
            "ambiguous_occurrences": len(ambiguous),
            "uncited_references": len(uncited),
            "duplicate_groups": len(dup_groups),
            "near_duplicate_groups": len(near_groups),
            "numbered_references": sum(1 for r in refs if r.get("number") is not None),
            "author_year_only_references": sum(1 for r in refs if r.get("number") is None),
        },
    }
