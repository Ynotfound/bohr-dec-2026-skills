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
        for key in ("value", "date", "literal", "timestamp", "date-time", "date_time", "raw"):
            if key in value and value[key] is not None:
                return parse_temporal(value[key], tz)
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
_ARXIV_PREFIX = re.compile(r"^(?:arxiv\s*[:.]\s*|https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/)", re.I)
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
            literal = strip_markup(deep_get(item, "name", "full", "literal", "fullName", default=""))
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
