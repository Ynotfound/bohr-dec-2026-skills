"""Safe input, date/timezone parsing and JSON helpers for search-tracking."""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

MAX_BYTES = 32 * 1024 * 1024


def require(cond, message):
    if not cond:
        raise ValueError(message)


def sha(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def short_hash(text, n=16):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def serialize(obj, pretty=False):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      indent=2 if pretty else None, separators=None if pretty else (",", ":")) + "\n"


def read_json(path):
    p = Path(path)
    require(p.is_file() and not p.is_symlink(), "missing input file: %s" % p.name)
    raw = p.read_bytes()
    require(len(raw) <= MAX_BYTES, "input file too large (>%dMB): %s" % (MAX_BYTES // (1024 * 1024), p.name))
    require(not raw.startswith(b"\xef\xbb\xbf"), "input has a UTF-8 BOM; re-save without BOM: %s" % p.name)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ValueError("input is not valid UTF-8 (%s): %s" % (p.name, e))
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError("invalid JSON in %s at line %d column %d: %s" % (p.name, e.lineno, e.colno, e.msg))


def write_json(path, obj, pretty=True):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(serialize(obj, pretty=pretty).encode("utf-8"))
    return p


def clean_scalar(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, (str, int, bool)) or v is None:
        return v
    return str(v)


def deep_get(obj, *names, default=None):
    """Return the first non-empty value found under any of the candidate keys."""
    if not isinstance(obj, dict):
        return default
    for name in names:
        if name in obj and obj[name] not in (None, "", [], {}):
            return obj[name]
    return default


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


def first_str(value):
    """Flatten Crossref-style title lists, nested dicts or numbers into one string."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, list):
        for item in value:
            s = first_str(item)
            if s:
                return s
        return ""
    if isinstance(value, dict):
        for key in ("value", "text", "title", "name", "#text"):
            if key in value:
                s = first_str(value[key])
                if s:
                    return s
        return ""
    return str(value)


_MARKUP = re.compile(r"<[^>]{1,80}>|</?[a-zA-Z][^>]*>")
_WS = re.compile(r"\s+")


def strip_markup(text):
    s = first_str(text)
    s = _MARKUP.sub(" ", s)
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'),
                 ("&#39;", "'"), ("&apos;", "'"), ("&nbsp;", " ")):
        s = s.replace(a, b)
    s = _WS.sub(" ", s).strip()
    return s


def fold_text(text):
    """Unicode-fold text: NFKC, strip combining marks, lowercase."""
    s = unicodedata.normalize("NFKC", strip_markup(text)).casefold()
    out = []
    for ch in unicodedata.normalize("NFKD", s):
        if unicodedata.category(ch) == "Mn":
            continue
        out.append(ch)
    return "".join(out)


def title_key(title):
    """Stable title fingerprint: folded alphanumeric tokens joined by single spaces."""
    folded = fold_text(title)
    tokens = []
    cur = []
    for ch in folded:
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N"):
            cur.append(ch)
        else:
            if cur:
                tokens.append("".join(cur))
                cur = []
    if cur:
        tokens.append("".join(cur))
    return " ".join(tokens)


def alnum_len(text):
    return sum(1 for ch in text if unicodedata.category(ch)[0] in ("L", "N"))


_TZ_OFF = re.compile(r"^(?:(?:utc|gmt)\s*)?([+-])\s*(\d{1,2})(?::?(\d{2}))?$", re.I)


def parse_tz(spec):
    """Return (tzinfo, label, fallback_used). Only stdlib timezone + optional zoneinfo."""
    if spec in (None, "", "UTC", "utc", "Z", "z", "GMT", "gmt"):
        return timezone.utc, "UTC", False
    text = str(spec).strip()
    m = _TZ_OFF.match(text)
    if m:
        sign = 1 if m.group(1) == "+" else -1
        hours = int(m.group(2))
        mins = int(m.group(3) or 0)
        if hours <= 14 and mins < 60:
            delta = timedelta(hours=hours, minutes=mins) * sign
            label = "UTC%s%02d:%02d" % ("+" if sign > 0 else "-", hours, mins)
            return timezone(delta), label, False
    m = re.fullmatch(r"(?:etc/)?gmt([+-])(\d{1,2})", text, re.I)
    if m:
        # POSIX Etc/GMT-8 is UTC+8 (sign is inverted by convention).
        sign = 1 if m.group(1) == "+" else -1
        hours = int(m.group(2))
        if hours <= 14:
            return timezone(timedelta(hours=-hours * sign)), "UTC%s%02d:00" % ("+" if -sign > 0 else "-", hours), False
    try:
        from zoneinfo import ZoneInfo  # Python 3.9+
        return ZoneInfo(text), text, False
    except Exception:
        return timezone.utc, "UTC", True


_DATE_RE = re.compile(
    r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T\s](\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d{1,6}))?)?\s*(Z|[+-]\d{2}:?\d{2})?)?$", re.I)
_MONTH_YEAR_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})$")
_MY_TEXT_RE = re.compile(r"^(\d{4})\s+([A-Za-z]{3,9})\.?$")
_YM_TEXT_RE = re.compile(r"^([A-Za-z]{3,9})\.?,?\s+(\d{4})$")
_YEAR_RE = re.compile(r"^(\d{4})$")
_DMY_RE = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})$")
_MDY_RE = re.compile(r"^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$")
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _tz_from_token(token):
    if not token or token.upper() == "Z":
        return timezone.utc
    m = re.fullmatch(r"([+-])(\d{2}):?(\d{2})", token)
    if not m:
        return timezone.utc
    sign = 1 if m.group(1) == "+" else -1
    return timezone(timedelta(hours=int(m.group(2)), minutes=int(m.group(3))) * sign)


def _blank_result(raw):
    return {"utc": None, "day": None, "precision": None, "has_time": False, "ok": False, "raw": raw[:120]}


def _from_datetime(dt, tz, raw):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    u = dt.astimezone(timezone.utc)
    return {"utc": u.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": u.strftime("%Y-%m-%d"),
            "precision": "day", "has_time": True, "ok": True, "raw": raw[:120]}


def _from_date(d, precision, tz, raw):
    local = datetime(d.year, d.month, d.day, tzinfo=tz)
    u = local.astimezone(timezone.utc)
    return {"utc": u.strftime("%Y-%m-%dT%H:%M:%SZ"), "day": d.isoformat(),
            "precision": precision, "has_time": False, "ok": True, "raw": raw[:120]}


def _epoch_result(value, tz):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return _blank_result(str(value))
    if not math.isfinite(num) or num <= 0:
        return _blank_result(str(value))
    if num > 1e17:
        num = num / 1e9
    elif num > 1e14:
        num = num / 1e6
    elif num > 1e11:
        num = num / 1000.0
    try:
        dt = datetime.fromtimestamp(num, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return _blank_result(str(value))
    return _from_datetime(dt, tz, str(value))


def parse_temporal(value, tz=timezone.utc):
    """Parse Crossref date-parts, ISO strings, RFC-ish text or partial years into UTC."""
    if value is None or value == "":
        return _blank_result("")
    if isinstance(value, dict):
        for key in ("date-parts", "date_parts"):
            parts = value.get(key)
            if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
                try:
                    nums = [int(x) for x in parts[0][:3] if x is not None]
                except (TypeError, ValueError):
                    return _blank_result(str(value))
                if nums:
                    return _parts_result(nums, tz, json.dumps(value, ensure_ascii=False, sort_keys=True))
        for key in ("value", "date", "literal", "date-time", "date_time", "datetime", "utc", "raw"):
            if key in value and value[key] not in (None, ""):
                got = parse_temporal(value[key], tz)
                if got["ok"]:
                    return got
        if "timestamp" in value and value["timestamp"] not in (None, ""):
            got = _epoch_result(value["timestamp"], tz)
            if got["ok"]:
                return got
        nums = []
        for key in ("year", "month", "day"):
            if value.get(key) is not None:
                try:
                    nums.append(int(value[key]))
                except (TypeError, ValueError):
                    return _blank_result(str(value))
            else:
                break
        if nums:
            return _parts_result(nums, tz, json.dumps(value, ensure_ascii=False, sort_keys=True))
        return _blank_result(str(value))
    if isinstance(value, list):
        if value and all(isinstance(x, (int, float, str)) for x in value):
            try:
                return _parts_result([int(x) for x in value[:3]], tz, str(value))
            except ValueError:
                pass
        return _blank_result(str(value))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value > 1e9:
            return _epoch_result(value, tz)
        year = int(value)
        if 1000 <= year <= 2999 and float(value) == year:
            return _parts_result([year], tz, str(value))
        return _blank_result(str(value))
    text = strip_markup(value)
    if not text:
        return _blank_result("")
    m = _DATE_RE.match(text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            day = date(y, mo, d)
        except ValueError:
            return _blank_result(text)
        if m.group(4) is not None:
            hh, mm, ss = int(m.group(4)), int(m.group(5)), int(m.group(6) or 0)
            if hh > 23 or mm > 59 or ss > 59:
                return _blank_result(text)
            off = _tz_from_token(m.group(8)) if m.group(8) else tz
            dt = datetime(y, mo, d, hh, mm, ss, tzinfo=off)
            return _from_datetime(dt, tz, text)
        return _from_date(day, "day", tz, text)
    m = _MONTH_YEAR_RE.match(text)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12:
            return _from_date(date(y, mo, 1), "month", tz, text)
        return _blank_result(text)
    m = _MY_TEXT_RE.match(text)
    if m and _MONTHS.get(m.group(2).lower()):
        return _from_date(date(int(m.group(1)), _MONTHS[m.group(2).lower()], 1), "month", tz, text)
    m = _YM_TEXT_RE.match(text)
    if m and _MONTHS.get(m.group(1).lower()):
        return _from_date(date(int(m.group(2)), _MONTHS[m.group(1).lower()], 1), "month", tz, text)
    m = _YEAR_RE.match(text)
    if m:
        return _parts_result([int(m.group(1))], tz, text)
    if re.fullmatch(r"\d{10,16}", text):
        return _epoch_result(text, tz)
    for rx, order in ((_DMY_RE, "dmy"), (_MDY_RE, "mdy")):
        m = rx.match(text)
        if m:
            if order == "dmy":
                d, mon, y = int(m.group(1)), _MONTHS.get(m.group(2).lower()), int(m.group(3))
            else:
                mon, d, y = _MONTHS.get(m.group(1).lower()), int(m.group(2)), int(m.group(3))
            if mon:
                try:
                    return _from_date(date(y, mon, d), "day", tz, text)
                except ValueError:
                    return _blank_result(text)
    return _blank_result(text)


def _parts_result(nums, tz, raw):
    nums = [int(x) for x in nums if x is not None]
    y = nums[0]
    if not (1000 <= y <= 2999):
        return _blank_result(raw)
    mo = nums[1] if len(nums) > 1 else 1
    d = nums[2] if len(nums) > 2 else 1
    prec = "day" if len(nums) > 2 else ("month" if len(nums) > 1 else "year")
    try:
        day = date(y, mo, d)
    except ValueError:
        return _blank_result(raw)
    return _from_date(day, prec, tz, raw)


_DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi\s*:\s*|info:doi/)", re.I)
_DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
_DOI_ANY = re.compile(r"10\.\d{4,9}/[^\s\"<>]+")
_ARXIV_NEW = re.compile(r"^(\d{4}\.\d{4,5})(?:v(\d+))?$", re.I)
_ARXIV_OLD = re.compile(r"^([a-z][a-z-]*(?:\.[a-z]{2})?/\d{7})(?:v(\d+))?$", re.I)
_ARXIV_PREFIX = re.compile(r"^(?:arxiv\s*[:.]\s*|oai:arxiv\.org:(?:arxiv:)?|https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/)", re.I)
_PMCID_RE = re.compile(r"^pmc\d+$", re.I)


def norm_doi(value):
    """Canonical DOI: no resolver prefix, lowercase, no trailing punctuation."""
    text = strip_markup(value).strip()
    if not text:
        return ""
    text = _DOI_PREFIX.sub("", text).strip()
    text = text.replace(" ", "")
    text = text.rstrip(".,;)]}")
    if not _DOI_RE.match(text):
        return ""
    return text.lower()


def find_doi(text):
    s = strip_markup(text)
    s = _DOI_PREFIX.sub("", s.strip())
    m = _DOI_ANY.search(s)
    return norm_doi(m.group(0)) if m else ""


def split_arxiv(value):
    """Return (base_id, version_number) with version 0 meaning unspecified."""
    text = strip_markup(value).strip()
    if not text:
        return "", 0
    text = _ARXIV_PREFIX.sub("", text)
    text = re.sub(r"\.pdf$", "", text, flags=re.I).strip().strip("/")
    for rx in (_ARXIV_NEW, _ARXIV_OLD):
        m = rx.match(text)
        if m:
            return m.group(1).lower(), int(m.group(2) or 0)
    if text.lower().startswith("10.48550/arxiv."):
        return split_arxiv(text[len("10.48550/arxiv."):])
    return "", 0


def norm_pmid(value):
    digits = re.sub(r"\D", "", strip_markup(value))
    return digits if 1 <= len(digits) <= 9 else ""


def norm_pmcid(value):
    text = strip_markup(value).strip().upper().replace(" ", "")
    if not text:
        return ""
    if text.isdigit():
        text = "PMC" + text
    return text.lower() if _PMCID_RE.match(text) else ""


def norm_source(value):
    s = fold_text(value)
    words = [w for w in re.split(r"[^a-z0-9]+", s) if w]
    if not words:
        return "unknown"
    joined = "".join(words)
    if joined in ("med", "ppr", "agr", "ctx", "pat", "hca", "nbk"):
        return "europepmc"
    if joined in ("publisher", "mdpi", "elsevier", "springer", "wiley", "nature", "frontiers", "plos",
                  "acs", "rsc", "tandf", "sage", "ieee", "acm", "bmc", "cell", "oxford", "cambridge"):
        return "publisher"
    for token, canon in (("arxiv", "arxiv"), ("crossref", "crossref"), ("europepmc", "europepmc"),
                         ("europe", "europepmc"), ("pubmed", "pubmed"), ("pmc", "pmc"),
                         ("biorxiv", "biorxiv"), ("medrxiv", "medrxiv"), ("chemrxiv", "chemrxiv"),
                         ("ssrn", "ssrn"), ("openalex", "openalex"), ("semanticscholar", "semanticscholar"),
                         ("s2", "semanticscholar"), ("dblp", "dblp"), ("scopus", "scopus"),
                         ("wos", "wos"), ("webofscience", "wos")):
        if token in joined:
            return canon
    return words[0][:24]


def norm_author_family(text):
    folded = fold_text(text)
    return "".join(ch for ch in folded if unicodedata.category(ch)[0] in ("L", "N"))


def _initials(given):
    parts = [p for p in re.split(r"[\s.-]+", given.strip()) if p]
    return "".join(p[0].upper() for p in parts if p[0].isalpha())[:4]


def _looks_like_initials(token):
    t = token.strip().rstrip(".")
    return bool(re.fullmatch(r"[A-Z]{1,3}", t)) or (2 <= len(t) <= 4 and t.endswith("."))


def _family_initials(text):
    tokens = text.split()
    if len(tokens) < 2 or not _looks_like_initials(tokens[-1]):
        return None
    family = " ".join(tokens[:-1])
    key = norm_author_family(family)
    return (family, tokens[-1], key) if key else None


def parse_authors(value):
    """Parse Crossref/EuropePMC/arXiv author shapes into [{family, given, key}]."""
    out = []
    items = as_list(value)
    if len(items) == 1 and isinstance(items[0], str) and not re.search(r"[,&]", items[0]) and len(items[0]) > 40:
        raw = items[0]
        chunks = []
        for piece in re.split(r";", raw):
            piece = piece.strip()
            if piece:
                chunks.append(piece)
        if len(chunks) == 1 and "," in raw:
            chunks = [c.strip() for c in raw.split(",") if c.strip()]
        items = chunks
    for item in items:
        if isinstance(item, dict):
            family = strip_markup(deep_get(item, "family", "last", "surname", "lastName", default=""))
            given = strip_markup(deep_get(item, "given", "first", "initials", "firstName", default=""))
            literal = strip_markup(deep_get(item, "name", "full", "literal", "fullName", "display_name",
                                            "displayName", default=""))
            if not family and not literal and isinstance(item.get("author"), dict):
                inner = item["author"]
                family = strip_markup(deep_get(inner, "family", "last", "surname", "lastName", default=""))
                given = strip_markup(deep_get(inner, "given", "first", "initials", "firstName", default=""))
                literal = strip_markup(deep_get(inner, "display_name", "displayName", "name", "full", default=""))
            if not family and literal:
                if "," in literal:
                    family, _, given = literal.partition(",")
                    family, given = family.strip(), given.strip()
                else:
                    tokens = literal.split()
                    family, given = tokens[-1], " ".join(tokens[:-1])
            if not family:
                continue
            key = norm_author_family(family)
            if key:
                out.append({"family": family, "given": given, "key": key})
        elif isinstance(item, str):
            text = strip_markup(item)
            if not text or fold_text(text).strip(". ") in ("et al", "and", "others"):
                continue
            if "," in text:
                segs = [s.strip() for s in text.split(",") if s.strip()]
                parsed = [_family_initials(s) for s in segs] if len(segs) >= 2 else []
                if parsed and all(parsed):
                    for fam, giv, key in parsed:
                        out.append({"family": fam, "given": giv, "key": key})
                    continue
                family, _, given = text.partition(",")
                family, given = family.strip(), given.strip()
            else:
                tokens = text.split()
                if len(tokens) == 1:
                    family, given = tokens[0], ""
                elif _looks_like_initials(tokens[-1]):
                    family, given = " ".join(tokens[:-1]), tokens[-1]
                else:
                    family, given = tokens[-1], " ".join(tokens[:-1])
            key = norm_author_family(family)
            if key:
                out.append({"family": family, "given": given, "key": key})
    return out[:200]


_ATTR_RE = re.compile(r"([A-Za-z_:][-A-Za-z0-9_:.]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'=<>`]+))")
_META_RE = re.compile(r"<meta\b[^>]{0,800}>", re.I)
_JSONLD_RE = re.compile(r'<script[^>]+type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
_MONTH_NAMES = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8,
                'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12}


def _tag_attrs(tag):
    out = {}
    for m in _ATTR_RE.finditer(tag):
        val = next((g for g in m.groups()[1:] if g is not None), "")
        out[m.group(1).lower()] = val
    return out


def _html_records(text):
    from html import unescape
    head = text[:900000]
    metas = {}
    authors = []
    for tag in _META_RE.findall(head):
        a = _tag_attrs(tag)
        name = unescape(a.get("name") or a.get("property") or "").strip().lower()
        content = unescape(a.get("content") or "").strip()
        if not name or not content:
            continue
        if name in ("citation_title", "dc.title", "og:title", "twitter:title") and "title" not in metas:
            metas["title"] = content
        elif name in ("citation_doi", "dc.identifier", "dc.identifier.doi", "prism.doi") and "doi" not in metas:
            if "10." in content:
                metas["doi"] = content
        elif name in ("citation_author", "dc.creator", "author", "citation_authors"):
            parts = [p.strip() for p in re.split(r"[;]", content)] if name == "citation_authors" else [content]
            for p in parts:
                if p and p not in authors:
                    authors.append(p)
        elif name in ("citation_publication_date", "citation_date", "citation_online_date", "dc.date",
                      "prism.publicationdate", "article:published_time") and "published" not in metas:
            metas["published"] = content
        elif name in ("citation_journal_title", "citation_conference_title", "prism.publicationname") and "venue" not in metas:
            metas["venue"] = content
        elif name == "citation_pmid" and "pmid" not in metas:
            metas["pmid"] = content
        elif name == "citation_pmcid" and "pmcid" not in metas:
            metas["pmcid"] = content
        elif name in ("citation_arxiv_id", "citation_eprint") and "arxiv" not in metas:
            metas["arxiv"] = content
    if not metas.get("title"):
        for block in _JSONLD_RE.findall(head):
            try:
                data = json.loads(block.strip())
            except Exception:
                continue
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict) and isinstance(data.get("@graph"), list):
                items = data["@graph"]
            else:
                items = [data]
            for item in items:
                if not isinstance(item, dict):
                    continue
                typ = str(item.get("@type") or "").lower()
                if not any(w in typ for w in ("article", "paper", "chapter", "preprint")):
                    continue
                title = first_str(item.get("headline") or item.get("name") or "")
                if title:
                    metas["title"] = title
                if isinstance(item.get("doi"), str) and "doi" not in metas:
                    metas["doi"] = item["doi"]
                if isinstance(item.get("datePublished"), str) and "published" not in metas:
                    metas["published"] = item["datePublished"]
                if not authors:
                    for a in as_list(item.get("author")):
                        if isinstance(a, dict):
                            nm = first_str(a.get("name") or a.get("display_name") or "")
                        else:
                            nm = first_str(a)
                        if nm:
                            authors.append(nm)
                part = item.get("isPartOf") if isinstance(item.get("isPartOf"), dict) else {}
                if isinstance(part.get("name"), str) and "venue" not in metas:
                    metas["venue"] = part["name"]
                break
            if metas.get("title"):
                break
    if not metas.get("title"):
        return []
    rec = {"title": metas["title"]}
    if metas.get("doi"):
        rec["DOI"] = metas["doi"]
    if authors:
        rec["author"] = [{"name": a} for a in authors[:60]]
    if metas.get("venue"):
        rec["container-title"] = metas["venue"]
    if metas.get("published"):
        rec["published"] = metas["published"]
    for src_k, dst in (("pmid", "pmid"), ("pmcid", "pmcid"), ("arxiv", "arxiv")):
        if metas.get(src_k):
            rec[dst] = metas[src_k]
    rec["source"] = "publisher_html"
    return [rec]


def _local_name(tag):
    return str(tag).rsplit("}", 1)[-1].lower()


def _xml_text(node):
    if node is None:
        return ""
    return strip_markup("".join(node.itertext()))


def _xml_records(text):
    import xml.etree.ElementTree as ET
    if "<!ENTITY" in text[:5000].upper():
        return []
    try:
        root = ET.fromstring(text)
    except Exception:
        return []
    out = []
    for meta in root.iter():
        if _local_name(meta.tag) != "article-meta":
            continue
        rec = {}
        for cont in meta:
            if _local_name(cont.tag) == "title-group":
                at = next((e for e in cont.iter() if _local_name(e.tag) == "article-title"), None)
                t = _xml_text(at)
                if t:
                    rec["title"] = t
                    break
        if not rec.get("title"):
            continue
        authors = []
        for contrib in meta.iter():
            if _local_name(contrib.tag) != "contrib":
                continue
            ctype = (contrib.attrib.get("contrib-type") or "").lower()
            if ctype and ctype != "author":
                continue
            fam = next((e for e in contrib.iter() if _local_name(e.tag) in ("surname", "family")), None)
            giv = next((e for e in contrib.iter() if _local_name(e.tag) in ("given-names", "given")), None)
            if fam is not None and _xml_text(fam):
                authors.append({"family": _xml_text(fam), "given": _xml_text(giv)})
            else:
                nm = next((e for e in contrib.iter() if _local_name(e.tag) == "string-name"), None)
                if nm is not None and _xml_text(nm):
                    authors.append({"name": _xml_text(nm)})
        if authors:
            rec["author"] = authors[:60]
        for e in meta.iter():
            if _local_name(e.tag) != "article-id":
                continue
            typ = (e.attrib.get("pub-id-type") or "").lower()
            val = _xml_text(e)
            if not val:
                continue
            if typ in ("doi", "europepmc-doi") and "DOI" not in rec:
                rec["DOI"] = val
            elif "pmc" in typ and "pmcid" not in rec:
                rec["pmcid"] = val
            elif "pmid" in typ and "pmid" not in rec:
                rec["pmid"] = val
            elif "arxiv" in typ and "arxiv" not in rec:
                rec["arxiv"] = val
        for e in meta.iter():
            if _local_name(e.tag) != "pub-date":
                continue
            y = next((c for c in e if _local_name(c.tag) == "year"), None)
            mo = next((c for c in e if _local_name(c.tag) == "month"), None)
            d = next((c for c in e if _local_name(c.tag) == "day"), None)
            yv, mv, dv = _xml_text(y), _xml_text(mo), _xml_text(d)
            if not yv:
                continue
            mon = 1
            if mv:
                if mv.isdigit():
                    mon = int(mv)
                else:
                    mon = _MONTH_NAMES.get(mv[:3].lower(), 1)
            day = int(dv) if dv.isdigit() else 1
            if 1 <= mon <= 12 and 1 <= day <= 31:
                rec.setdefault("published", "%s-%02d-%02d" % (yv, mon, day))
                break
        jt = next((e for e in root.iter() if _local_name(e.tag) == "journal-title"), None)
        if jt is not None and _xml_text(jt):
            rec["container-title"] = _xml_text(jt)
        refs = []
        for ref_el in root.iter():
            if _local_name(ref_el.tag) != "ref":
                continue
            ref = {}
            for pid in ref_el.iter():
                if _local_name(pid.tag) != "pub-id":
                    continue
                typ = (pid.attrib.get("pub-id-type") or "").lower()
                val = _xml_text(pid)
                if not val:
                    continue
                if "doi" in typ:
                    ref["doi"] = val
                elif "pmid" in typ:
                    ref["pmid"] = val
                elif "pmc" in typ:
                    ref["pmcid"] = val
                elif "arxiv" in typ:
                    ref["arxiv"] = val
            at = next((e for e in ref_el.iter() if _local_name(e.tag) in ("article-title", "chapter-title")), None)
            t = _xml_text(at)
            if t:
                ref["title"] = t
            mc = next((e for e in ref_el.iter() if _local_name(e.tag) == "mixed-citation"), None)
            if mc is not None and not t:
                ref["unstructured"] = _xml_text(mc)[:300]
            yr = next((e for e in ref_el.iter() if _local_name(e.tag) == "year"), None)
            if yr is not None and _xml_text(yr):
                ref["year"] = _xml_text(yr)
            if ref:
                refs.append(ref)
            if len(refs) >= 80:
                break
        if refs:
            rec["references"] = refs
        if _local_name(root.tag) == "article" and root.attrib.get("article-type"):
            rec["type"] = root.attrib["article-type"]
        else:
            rec["type"] = "journal-article"
        rec["source"] = "publisher_xml"
        out.append(rec)
        if len(out) >= 100:
            break
    return out


def markup_records(text, suffix):
    """Extract metadata-only records from publisher HTML meta tags or JATS XML."""
    suffix = str(suffix or "").lower()
    if not isinstance(text, str) or not text.strip():
        return []
    try:
        if suffix == ".xml":
            return _xml_records(text)
        if suffix in (".html", ".htm"):
            return _html_records(text)
    except Exception:
        return []
    return []
