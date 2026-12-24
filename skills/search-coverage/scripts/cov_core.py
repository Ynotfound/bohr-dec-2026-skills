"""Deterministic search-coverage and miss-analysis core (standard library only).

Report schema: search-coverage-report/1.0
Same input -> same report bytes. No network, no clock, no randomness.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

SCHEMA = "search-coverage-report/1.0"
ACCEPT_SIM = 0.86
REVIEW_SIM = 0.75
YEAR_TOL = 1
DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")

REF_LIST_KEYS = ("reference_set", "references", "reference", "known_set", "gold_set", "seed_papers", "corpus")
QUERY_LIST_KEYS = ("iterations", "queries", "search_queries", "search_log")
CONCEPT_KEYS = ("concepts", "synonym_groups", "concept_lexicon")

CATEGORY_LABELS = {
    "identifier_anomaly": "记录标识异常",
    "date_window": "时间窗截断",
    "source_gap": "来源库未收录或未检索",
    "field_restriction": "检索字段限制过窄",
    "synonym_gap": "查询词未覆盖同义表达",
    "retrieval_gap": "查询应命中但结果未返回",
    "match_review": "近似匹配待人工裁决",
    "compound_or_unclear": "复合约束或原因不明",
}
CATEGORY_ORDER = tuple(CATEGORY_LABELS)

EXCLUDED_STATUS = {
    "retracted": "retracted", "withdrawn": "retracted", "撤稿": "retracted",
    "no_fulltext": "no_fulltext", "no-fulltext": "no_fulltext", "no fulltext": "no_fulltext",
    "unavailable": "no_fulltext", "无法获取全文": "no_fulltext",
    "unusable": "unusable", "excluded": "unusable", "not_usable": "unusable",
    "duplicate": "duplicate", "dup": "duplicate",
}
VALID_STATUS = ("included", "retracted", "no_fulltext", "unusable", "duplicate")


class InputError(ValueError):
    """Raised when the case input cannot be interpreted."""


class QueryError(ValueError):
    """Raised when a query expression cannot be parsed."""


def strip_accents(text):
    decomposed = unicodedata.normalize("NFKD", str(text))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def norm_text(value):
    text = strip_accents(value if value is not None else "").lower()
    text = text.replace("_", " ")
    text = re.sub(r"[^\w]+", " ", text)
    return " ".join(text.split())


def norm_doi(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text, flags=re.I)
    text = text.strip().rstrip(".;,").lower()
    return text or None


def is_valid_doi(value):
    doi = norm_doi(value)
    return bool(doi and DOI_RE.match(doi))


def norm_pmid(value):
    if value is None:
        return None
    text = re.sub(r"^pmid[:\s]*", "", str(value).strip(), flags=re.I)
    digits = re.sub(r"\D", "", text)
    return digits or None


def norm_arxiv(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = re.sub(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:\s*)", "", text, flags=re.I)
    text = re.sub(r"v\d+$", "", text, flags=re.I)
    return text.lower() or None


def norm_year(value):
    if value is None or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if 1500 <= value <= 2100 else None
    match = re.search(r"(1[5-9]\d{2}|20\d{2}|21\d{2})", str(value))
    return int(match.group(1)) if match else None


def as_text(value):
    """Coerce str/list/dict title-like values into one plain string."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        for item in value:
            text = as_text(item)
            if text:
                return text
        return ""
    if isinstance(value, dict):
        for key in ("value", "title", "text", "name"):
            if key in value:
                text = as_text(value[key])
                if text:
                    return text
        return ""
    return str(value).strip()


def extract_year(raw, names):
    year = norm_year(_pick(raw, names)) if isinstance(raw, dict) else None
    if year is not None:
        return year
    if isinstance(raw, dict):
        for key in ("issued", "published", "published-print", "published-online",
                    "pubYear", "publication_year", "publication_date", "year", "date"):
            if key in raw:
                year = norm_year(raw[key])
                if year is not None:
                    return year
    return None


def norm_source(value):
    return norm_text(value).replace(" ", "")


def source_matches(query_source, indexed):
    q = norm_source(query_source)
    if not q:
        return False
    for item in indexed:
        n = norm_source(item)
        if not n:
            continue
        if q == n:
            return True
        short, long_ = (n, q) if len(n) <= len(q) else (q, n)
        if len(short) >= 4 and long_.startswith(short):
            return True
    return False


def surname_of(author):
    if isinstance(author, dict):
        raw = author.get("family") or author.get("last") or author.get("surname") or author.get("name") or ""
        parts = norm_text(raw).split()
        return parts[0] if parts else ""
    text = str(author or "").strip()
    if not text:
        return ""
    if "," in text:
        head = norm_text(text.split(",", 1)[0]).split()
        return head[0] if head else ""
    tokens = text.split()
    if len(tokens) == 2 and re.fullmatch(r"[A-Z]{1,3}\.?", tokens[1]):
        head = norm_text(tokens[0]).split()
        return head[0] if head else ""
    parts = norm_text(text).split()
    return parts[-1] if parts else ""


_EPMC_NAME = re.compile(r"^[^\W\d_][\w'-]*\s+[A-Z]{1,3}\.?$")


def split_author_string(value):
    """Split ';' author lists, 'Voss, Lena' style, or EuropePMC 'Voss L, Keller T' style."""
    if ";" in value or "；" in value:
        return [part for part in re.split(r"[;；]", value) if part.strip()]
    if "," in value:
        parts = [part.strip() for part in value.split(",") if part.strip()]
        if parts and all(_EPMC_NAME.match(part) for part in parts):
            return [part.split()[0] for part in parts]
        return [value]
    return [value]


def parse_authors(value):
    items = []
    if value is None:
        return []
    if isinstance(value, str):
        items = split_author_string(value)
    elif isinstance(value, dict):
        items = [value]
    elif isinstance(value, (list, tuple)):
        for entry in value:
            if isinstance(entry, (list, tuple)):
                items.extend(entry)
            else:
                items.append(entry)
    out = []
    for entry in items:
        name = surname_of(entry)
        if name and name not in out:
            out.append(name)
    return out


def as_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


_TOKEN_RE = re.compile(r'\s*(?:(\()|(\))|"([^"]*)"|([^\s()"]+))')


class _QueryParser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos][0] if self.pos < len(self.tokens) else None

    def take(self):
        item = self.tokens[self.pos]
        self.pos += 1
        return item

    def parse(self):
        if not self.tokens:
            raise QueryError("empty query expression")
        node = self.parse_or()
        if self.pos != len(self.tokens):
            kind, value = self.tokens[self.pos]
            raise QueryError("unexpected token %r at token %d" % (value, self.pos + 1))
        return node

    def parse_or(self):
        items = [self.parse_and()]
        while self.peek() == "OR":
            self.take()
            items.append(self.parse_and())
        return items[0] if len(items) == 1 else ("or", items)

    def parse_and(self):
        items = [self.parse_not()]
        while True:
            kind = self.peek()
            if kind == "AND":
                self.take()
                items.append(self.parse_not())
            elif kind in ("WORD", "PHRASE", "LP", "NOT"):
                items.append(self.parse_not())
            else:
                break
        return items[0] if len(items) == 1 else ("and", items)

    def parse_not(self):
        if self.peek() == "NOT":
            self.take()
            if self.peek() is None:
                raise QueryError("NOT is missing an operand")
            return ("not", self.parse_not())
        return self.parse_atom()

    def parse_atom(self):
        kind = self.peek()
        if kind == "LP":
            self.take()
            node = self.parse_or()
            if self.peek() != "RP":
                raise QueryError("missing closing parenthesis")
            self.take()
            return node
        if kind in ("WORD", "PHRASE"):
            _, value = self.take()
            if kind == "WORD" and value.endswith("*") and len(value) > 1:
                term = norm_text(value[:-1])
                if not term:
                    raise QueryError("wildcard term %r has no searchable characters" % value)
                return ("term", term + "*")
            term = norm_text(value)
            if not term:
                raise QueryError("term %r has no searchable characters" % value)
            return ("term", term)
        if kind is None:
            raise QueryError("query ends where a term or '(' was expected")
        value = self.tokens[self.pos][1] if self.pos < len(self.tokens) else str(kind)
        raise QueryError("unexpected token %r where a term or '(' was expected" % value)


def _tokenize(expr):
    tokens = []
    pos = 0
    text = expr.strip()
    while pos < len(text):
        match = _TOKEN_RE.match(text, pos)
        if not match or match.end() == pos:
            raise QueryError("cannot tokenize query near %r" % text[pos:pos + 20])
        pos = match.end()
        if match.group(1):
            tokens.append(("LP", "("))
        elif match.group(2):
            tokens.append(("RP", ")"))
        elif match.group(3) is not None:
            tokens.append(("PHRASE", match.group(3)))
        else:
            word = match.group(4)
            upper = word.upper()
            if upper in ("AND", "&&"):
                tokens.append(("AND", word))
            elif upper in ("OR", "||"):
                tokens.append(("OR", word))
            elif upper in ("NOT", "!"):
                tokens.append(("NOT", word))
            else:
                tokens.append(("WORD", word))
    return tokens


def parse_query(expr):
    if not isinstance(expr, str) or not expr.strip():
        raise QueryError("query expression is empty or not a string")
    if expr.count('"') % 2 == 1:
        raise QueryError("unbalanced double quote in query")
    return _QueryParser(_tokenize(expr)).parse()


def _term_present(term, padded):
    if term.endswith("*"):
        prefix = term[:-1]
        if not prefix:
            return False
        return any(token.startswith(prefix) for token in padded.split())
    return (" " + term + " ") in padded


def _eval_node(node, padded):
    kind = node[0]
    if kind == "term":
        return _term_present(node[1], padded)
    if kind == "not":
        return not _eval_node(node[1], padded)
    if kind == "and":
        return all(_eval_node(child, padded) for child in node[1])
    if kind == "or":
        return any(_eval_node(child, padded) for child in node[1])
    raise QueryError("unknown query node %r" % (kind,))


def evaluate_query(ast, text):
    padded = " " + norm_text(text) + " "
    return _eval_node(ast, padded)


def term_in_text(term, text):
    return _term_present(term, " " + norm_text(text) + " ")


def positive_terms(ast):
    found = []

    def walk(node, negated):
        kind = node[0]
        if kind == "term":
            if not negated and node[1] not in found:
                found.append(node[1])
        elif kind == "not":
            walk(node[1], not negated)
        elif kind in ("and", "or"):
            for child in node[1]:
                walk(child, negated)

    walk(ast, False)
    return found
REF_ALIASES = {
    "ref_id": ("ref_id", "id", "key", "label", "record_id", "ref"),
    "title": ("title", "titles", "name"),
    "doi": ("doi", "DOI"),
    "pmid": ("pmid", "PMID", "pubmed_id"),
    "arxiv": ("arxiv", "arxiv_id", "arXiv"),
    "authors": ("authors", "author", "author_list", "authorString", "creators", "creator"),
    "year": ("year", "pub_year", "publication_year", "published", "date", "pubYear", "issued"),
    "status": ("status", "record_status", "availability", "usability"),
    "duplicate_of": ("duplicate_of", "dup_of"),
    "indexed_in": ("indexed_in", "sources", "databases", "available_in", "indexed_sources", "indexed"),
    "abstract": ("abstract", "summary", "abstract_text", "description"),
    "keywords": ("keywords", "keyword_terms", "subject", "subjects"),
    "include_reason": ("include_reason", "reason", "inclusion_reason"),
    "id_conflict": ("id_conflict", "identifier_conflict"),
    "notes": ("notes", "note"),
}

QUERY_ALIASES = {
    "query_id": ("query_id", "id", "qid", "name", "label"),
    "source": ("source", "database", "db", "source_name", "provider", "platform"),
    "expression": ("query", "expression", "query_string", "string", "text", "terms", "query_text", "search_query", "criteria"),
    "fields": ("fields", "search_fields", "field_scope", "field", "field_list"),
    "date_from": ("date_from", "from_year", "year_from", "start_year", "year_min", "start_date", "date_start", "from_date"),
    "date_to": ("date_to", "to_year", "year_to", "end_year", "year_max", "end_date", "date_end", "to_date"),
    "hits": ("hits", "results", "records", "returned", "items", "retrieved", "retrieved_records", "results_list", "response", "api_response", "raw_response", "returned_records", "records_returned", "output"),
}

HIT_ALIASES = {
    "doi": ("doi", "DOI"),
    "pmid": ("pmid", "PMID", "pubmed_id"),
    "arxiv": ("arxiv", "arxiv_id", "arXiv"),
    "title": ("title", "titles", "name"),
    "authors": ("authors", "author", "author_list", "authorString", "creator"),
    "year": ("year", "pub_year", "publication_year", "published", "date", "pubYear", "issued"),
    "source": ("source", "database", "db", "source_name"),
}

SUPPLEMENT_PHASES = ("supplement", "supplementary", "followup", "follow-up", "补检", "round2")


def _pick(mapping, names):
    if not isinstance(mapping, dict):
        return None
    for name in names:
        if name in mapping and mapping[name] not in (None, "", []):
            return mapping[name]
    return None


def _deep_find(obj, names, depth=0, trail="$", allow_empty=False):
    """Breadth-first search for the first matching list stored under any alias."""
    if isinstance(obj, dict):
        for name in names:
            value = obj.get(name)
            if isinstance(value, list) and (value or allow_empty):
                return value, trail + "." + name
        if depth < 4:
            for key in sorted(obj.keys()):
                found = _deep_find(obj[key], names, depth + 1, trail + "." + key, allow_empty)
                if found[0] is not None:
                    return found
    elif isinstance(obj, list) and depth < 4:
        for index, item in enumerate(obj[:20]):
            found = _deep_find(item, names, depth + 1, "%s[%d]" % (trail, index), allow_empty)
            if found[0] is not None:
                return found
    return None, None


def _coerce_records(value, id_key):
    """Turn a mapping id->record or a wrapper dict into a record list."""
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if value and all(isinstance(v, dict) for v in value.values()):
            out = []
            for key in value:
                item = dict(value[key])
                item.setdefault(id_key, str(key))
                out.append(item)
            return out
        for key in ("nodes", "records", "items", "entries", "references", "queries", "rows", "edges", "results", "data"):
            if isinstance(value.get(key), list):
                return value[key]
    return None


def _deep_find_container(obj, names, depth=0, trail="$"):
    """Find a dict container under an alias whose records can be coerced to a list."""
    if isinstance(obj, dict):
        for name in names:
            value = obj.get(name)
            if isinstance(value, dict) and value:
                if _coerce_records(value, "ref_id") or _coerce_records(value, "query_id"):
                    return value, trail + "." + name
        if depth < 4:
            for key in sorted(obj.keys()):
                found = _deep_find_container(obj[key], names, depth + 1, trail + "." + key)
                if found[0] is not None:
                    return found
    elif isinstance(obj, list) and depth < 4:
        for index, item in enumerate(obj[:20]):
            found = _deep_find_container(item, names, depth + 1, "%s[%d]" % (trail, index))
            if found[0] is not None:
                return found
    return None, None


def locate_lists(raw):
    """Locate the reference list and query list plus their JSON paths."""
    refs_raw, ref_path = _deep_find(raw, REF_LIST_KEYS)
    if refs_raw is None:
        container, path = _deep_find_container(raw, REF_LIST_KEYS)
        if container is not None:
            refs_raw = _coerce_records(container, "ref_id")
            ref_path = path
    if refs_raw is None:
        refs_raw, ref_path = _deep_find(raw, REF_LIST_KEYS, allow_empty=True)
    queries_raw = None
    query_path = None
    for key in QUERY_LIST_KEYS:
        value, path = _deep_find(raw, (key,))
        if value is not None:
            queries_raw = value
            query_path = path
            break
    if queries_raw is None:
        container, path = _deep_find_container(raw, QUERY_LIST_KEYS)
        if container is not None:
            coerced = _coerce_records(container, "query_id")
            if coerced:
                queries_raw = coerced
                query_path = path
    if queries_raw is None:
        for key in QUERY_LIST_KEYS:
            value, path = _deep_find(raw, (key,), allow_empty=True)
            if value is not None:
                queries_raw = value
                query_path = path
                break
    return refs_raw, ref_path, queries_raw, query_path


def _deep_pick_scalar(obj, names, depth=0):
    if isinstance(obj, dict):
        value = _pick(obj, names)
        if isinstance(value, (str, int, float)) and str(value).strip():
            return str(value).strip()
        if depth < 3:
            for key in sorted(obj.keys()):
                found = _deep_pick_scalar(obj[key], names, depth + 1)
                if found:
                    return found
    return ""


def normalize_refs(raw_refs, warnings):
    if not isinstance(raw_refs, list):
        raise InputError("reference set must be a JSON list, got %s" % type(raw_refs).__name__)
    refs = []
    seen_ids = {}
    seen_doi = {}
    seen_title = {}
    for index, raw in enumerate(raw_refs):
        if not isinstance(raw, dict):
            raise InputError("reference_set[%d] must be an object, got %s" % (index, type(raw).__name__))
        rid = str(_pick(raw, REF_ALIASES["ref_id"]) or ("R%02d" % (index + 1))).strip()
        if rid in seen_ids:
            raise InputError("duplicate ref_id %r at reference_set[%d] and reference_set[%d]" % (rid, seen_ids[rid], index))
        seen_ids[rid] = index
        title = as_text(_pick(raw, REF_ALIASES["title"]))
        doi_raw = _pick(raw, REF_ALIASES["doi"])
        doi = norm_doi(doi_raw)
        malformed_doi = bool(doi_raw) and not is_valid_doi(doi_raw)
        if malformed_doi:
            warnings.append("reference %s: DOI %r does not match 10.<prefix>/<suffix>; not usable as identifier" % (rid, str(doi_raw)[:80]))
            doi = None
        pmid = norm_pmid(_pick(raw, REF_ALIASES["pmid"]))
        arxiv = norm_arxiv(_pick(raw, REF_ALIASES["arxiv"]))
        authors = parse_authors(_pick(raw, REF_ALIASES["authors"]))
        year = extract_year(raw, REF_ALIASES["year"])
        status_raw = str(_pick(raw, REF_ALIASES["status"]) or "included").strip().lower()
        status = EXCLUDED_STATUS.get(status_raw, status_raw)
        duplicate_of = _pick(raw, REF_ALIASES["duplicate_of"])
        if duplicate_of is not None and str(duplicate_of).strip():
            status = "duplicate"
            duplicate_of = str(duplicate_of).strip()
        elif status not in VALID_STATUS:
            warnings.append("reference %s: unknown status %r treated as included" % (rid, status_raw))
            status = "included"
        duplicate_reason = None
        if status == "included":
            if doi and doi in seen_doi:
                status = "duplicate"
                duplicate_of = seen_doi[doi]
                duplicate_reason = "same_doi"
            elif title and (norm_text(title), year) in seen_title:
                status = "duplicate"
                duplicate_of = seen_title[(norm_text(title), year)]
                duplicate_reason = "same_title_year"
        if status == "included":
            if doi:
                seen_doi[doi] = rid
            if title:
                seen_title[(norm_text(title), year)] = rid
        elif status == "duplicate" and duplicate_of is None:
            warnings.append("reference %s: marked duplicate without duplicate_of" % rid)
        if not title:
            warnings.append("reference %s: missing title; title-based matching unavailable" % rid)
        indexed_in = []
        for item in as_list(_pick(raw, REF_ALIASES["indexed_in"])):
            name = str(item).strip().lower()
            if name and name not in indexed_in:
                indexed_in.append(name)
        keywords = " ".join(as_text(k) for k in as_list(_pick(raw, REF_ALIASES["keywords"])))
        ref = {
            "ref_id": rid,
            "title": title,
            "doi": doi,
            "doi_raw": None if doi_raw is None else str(doi_raw),
            "malformed_doi": malformed_doi,
            "pmid": pmid,
            "arxiv": arxiv,
            "authors": authors,
            "year": year,
            "status": status,
            "duplicate_of": duplicate_of,
            "duplicate_reason": duplicate_reason,
            "indexed_in": indexed_in,
            "id_conflict": bool(_pick(raw, REF_ALIASES["id_conflict"])),
            "include_reason": str(_pick(raw, REF_ALIASES["include_reason"]) or ""),
            "notes": str(_pick(raw, REF_ALIASES["notes"]) or ""),
            "fields_text": {
                "title": title,
                "abstract": as_text(_pick(raw, REF_ALIASES["abstract"])),
                "keywords": keywords,
            },
        }
        refs.append(ref)
    return refs


def normalize_hit(raw, warnings, qid):
    if isinstance(raw, str):
        raw = {"title": raw}
    if not isinstance(raw, dict):
        warnings.append("query %s: hit %r is not an object; treated as empty" % (qid, type(raw).__name__))
        raw = {}
    return {
        "doi": norm_doi(_pick(raw, HIT_ALIASES["doi"])),
        "pmid": norm_pmid(_pick(raw, HIT_ALIASES["pmid"])),
        "arxiv": norm_arxiv(_pick(raw, HIT_ALIASES["arxiv"])),
        "title": as_text(_pick(raw, HIT_ALIASES["title"])),
        "authors": parse_authors(_pick(raw, HIT_ALIASES["authors"])),
        "year": extract_year(raw, HIT_ALIASES["year"]),
        "source": str(_pick(raw, HIT_ALIASES["source"]) or "").strip().lower(),
    }


RECORD_MARKERS = ("title", "titles", "DOI", "doi", "pmid", "PMID", "arxiv", "arxiv_id", "authorString")
ENVELOPE_KEYS = ("items", "records", "results", "result", "works", "data", "hits", "docs", "documents", "retrieved", "entries", "messages", "list")


def extract_records(value, depth=0, out=None):
    """Collect every record object from raw API responses, import states or envelopes."""
    if out is None:
        out = []
    if isinstance(value, dict):
        if any(key in value for key in RECORD_MARKERS):
            out.append(value)
            return out
        if depth >= 5:
            return out
        for key in sorted(value.keys()):
            if isinstance(value.get(key), (dict, list)):
                extract_records(value[key], depth + 1, out)
    elif isinstance(value, list) and depth < 5:
        for item in value:
            if isinstance(item, dict) and any(key in item for key in RECORD_MARKERS):
                out.append(item)
            elif isinstance(item, (dict, list)):
                extract_records(item, depth + 1, out)
    return out


def flatten_hits(value):
    """Normalize a hits list or raw API response into a flat hit list."""
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, dict) and any(key in item for key in RECORD_MARKERS):
                out.append(item)
            elif isinstance(item, (dict, list)):
                nested = extract_records(item)
                if nested:
                    out.extend(nested)
                else:
                    out.append(item)
            else:
                out.append(item)
        return out
    if isinstance(value, dict):
        if any(key in value for key in RECORD_MARKERS):
            return [value]
        return extract_records(value)
    return []


def normalize_query(raw, iteration_id, warnings, counter):
    if not isinstance(raw, dict):
        raise InputError("query entry must be an object, got %s" % type(raw).__name__)
    counter[0] += 1
    qid = str(_pick(raw, QUERY_ALIASES["query_id"]) or ("Q%02d" % counter[0])).strip()
    source = str(_pick(raw, QUERY_ALIASES["source"]) or "unknown").strip().lower()
    expr = _pick(raw, QUERY_ALIASES["expression"])
    if isinstance(expr, (list, tuple)):
        expr = " AND ".join(str(item) for item in expr)
    expr = "" if expr is None else str(expr).strip()
    ast = None
    error = None
    try:
        ast = parse_query(expr)
    except QueryError as exc:
        error = str(exc)
    fields_raw = _pick(raw, QUERY_ALIASES["fields"])
    fields = []
    for item in as_list(fields_raw) if fields_raw is not None else []:
        for part in re.split(r"[,+;]", str(item)):
            name = part.strip().lower()
            if name in ("all", "all_fields", "*"):
                fields.extend(["title", "abstract", "keywords"])
            elif name:
                fields.append(name)
    if not fields:
        fields = ["title", "abstract"]
    deduped = []
    for field in fields:
        if field not in deduped:
            deduped.append(field)
    for field in deduped:
        if field not in ("title", "abstract", "keywords") and warnings is not None:
            warnings.append("query %s: field %r is not one of title/abstract/keywords; kept empty" % (qid, field))
    date_from = norm_year(_pick(raw, QUERY_ALIASES["date_from"]))
    date_to = norm_year(_pick(raw, QUERY_ALIASES["date_to"]))
    if date_from is not None and date_to is not None and date_from > date_to:
        warnings.append("query %s: date_from %d is after date_to %d" % (qid, date_from, date_to))
    hits_key = None
    for name in QUERY_ALIASES["hits"]:
        if name in raw:
            hits_key = name
            break
    hits = []
    if hits_key is None or raw.get(hits_key) is None:
        warnings.append("query %s: no hits list; treated as zero returned records" % qid)
    else:
        hits_raw = raw.get(hits_key)
        if isinstance(hits_raw, (list, dict)):
            for item in flatten_hits(hits_raw):
                hits.append(normalize_hit(item, warnings, qid))
        else:
            warnings.append("query %s: hits is not a list; treated as zero returned records" % qid)
    return {
        "query_id": qid,
        "source": source,
        "expression": expr,
        "fields": deduped,
        "date_from": date_from,
        "date_to": date_to,
        "iteration_id": iteration_id,
        "ast": ast,
        "error": error,
        "hits": hits,
    }


ITER_QUERY_KEYS = ("queries", "search_queries", "query_list", "queries_run", "round_queries", "search_log")


def iteration_queries(item):
    if not isinstance(item, dict):
        return None
    for key in ITER_QUERY_KEYS:
        value = item.get(key)
        if isinstance(value, list):
            return value
    return None


def normalize_iterations(raw_queries, warnings):
    iterations = []
    counter = [0]
    if raw_queries and isinstance(raw_queries, list) and all(iteration_queries(x) is not None for x in raw_queries):
        for index, item in enumerate(raw_queries):
            iid = str(item.get("iteration_id") or item.get("id") or item.get("round") or item.get("iteration") or ("I%d" % (index + 1))).strip()
            phase = "initial" if index == 0 else "supplement"
            label = str(item.get("label") or item.get("phase") or item.get("name") or phase)
            queries = [normalize_query(q, iid, warnings, counter) for q in iteration_queries(item)]
            iterations.append({"iteration_id": iid, "label": label, "phase": phase, "queries": queries})
    elif raw_queries:
        if not isinstance(raw_queries, list):
            raise InputError("queries must be a list or a list of iteration objects")
        groups = {}
        order = []
        for index, raw in enumerate(raw_queries):
            if not isinstance(raw, dict):
                raise InputError("queries[%d] must be an object, got %s" % (index, type(raw).__name__))
            phase_raw = str(raw.get("phase") or raw.get("stage") or "").strip().lower()
            round_raw = raw.get("iteration", raw.get("round"))
            key = None
            if round_raw not in (None, ""):
                digits = re.search(r"\d+", str(round_raw))
                key = max(0, int(digits.group(0))) if digits else None
            if key is None:
                key = 1 if phase_raw in SUPPLEMENT_PHASES else 0
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(raw)
        order.sort()
        if 0 not in order:
            warnings.append("no initial (iteration 0) queries found; first group is treated as initial")
        for pos, key in enumerate(order):
            iid = "I%d" % (pos + 1)
            phase = "initial" if pos == 0 else "supplement"
            label = "initial" if pos == 0 else "supplement-%d" % pos
            queries = [normalize_query(q, iid, warnings, counter) for q in groups[key]]
            iterations.append({"iteration_id": iid, "label": label, "phase": phase, "queries": queries})
    seen_qids = set()
    for it in iterations:
        for q in it["queries"]:
            if q["query_id"] in seen_qids:
                raise InputError("duplicate query_id %r" % q["query_id"])
            seen_qids.add(q["query_id"])
            if q["error"] is not None:
                warnings.append("query %s: invalid expression (%s); query skipped in matching and replay" % (q["query_id"], q["error"]))
    return iterations


def normalize_concepts(raw, warnings):
    concepts = []
    if raw is None:
        return concepts
    if not isinstance(raw, list):
        warnings.append("concept lexicon must be a list; ignored")
        return concepts
    for index, item in enumerate(raw):
        if isinstance(item, str):
            item = {"concept": item, "terms": [item]}
        if not isinstance(item, dict):
            continue
        name = str(item.get("concept") or item.get("name") or ("concept-%d" % (index + 1)))
        terms = []
        for term in as_list(item.get("terms")):
            normalized = norm_text(term)
            if normalized and normalized not in terms:
                terms.append(normalized)
        if terms:
            concepts.append({"concept": name, "terms": terms})
    return concepts


def normalize_case(raw):
    if not isinstance(raw, dict):
        raise InputError("case input must be a JSON object, got %s" % type(raw).__name__)
    warnings = []
    refs_raw, ref_path, queries_raw, query_path = locate_lists(raw)
    if refs_raw is None:
        raise InputError("no reference list found; expected one of keys %s (top level or nested)" % ", ".join(REF_LIST_KEYS))
    if queries_raw is None:
        warnings.append("no query list found (expected one of %s); zero queries means zero hits" % ", ".join(QUERY_LIST_KEYS))
    concepts_raw = None
    for key in CONCEPT_KEYS:
        value, _ = _deep_find(raw, (key,))
        if value is not None:
            concepts_raw = value
            break
    refs = normalize_refs(refs_raw, warnings)
    iterations = normalize_iterations(queries_raw, warnings) if queries_raw else []
    concepts = normalize_concepts(concepts_raw, warnings)
    case_id = _deep_pick_scalar(raw, ("case_id", "caseId"))
    question = _deep_pick_scalar(raw, ("research_question", "question", "topic"))
    return {
        "case_id": case_id,
        "research_question": question,
        "refs": refs,
        "iterations": iterations,
        "concepts": concepts,
        "warnings": warnings,
        "paths": {"reference_list": ref_path, "query_list": query_path},
    }


def years_compatible(year_a, year_b, tol=YEAR_TOL):
    if year_a is None or year_b is None:
        return True
    return abs(year_a - year_b) <= tol


def authors_compatible(ref_authors, hit_authors):
    if not ref_authors or not hit_authors:
        return True
    return bool(set(ref_authors) & set(hit_authors))


def match_ref_hit(ref, hit):
    """Return (kind, method, similarity) or None.

    kind is one of: identifier, fuzzy, review, conflict.
    """
    if ref["doi"] and hit["doi"] and ref["doi"] == hit["doi"]:
        return ("identifier", "doi", 1.0)
    if ref["pmid"] and hit["pmid"] and ref["pmid"] == hit["pmid"]:
        return ("identifier", "pmid", 1.0)
    if ref["arxiv"] and hit["arxiv"] and ref["arxiv"] == hit["arxiv"]:
        return ("identifier", "arxiv", 1.0)
    title_a = norm_text(ref["title"])
    title_b = norm_text(hit["title"])
    if not title_a or not title_b:
        return None
    if not years_compatible(ref["year"], hit["year"]):
        return None
    if not authors_compatible(ref["authors"], hit["authors"]):
        return None
    similarity = round(difflib.SequenceMatcher(None, title_a, title_b).ratio(), 4)
    if similarity < REVIEW_SIM:
        return None
    if ref["doi"] and hit["doi"] and ref["doi"] != hit["doi"] and similarity >= ACCEPT_SIM:
        return ("conflict", "doi_conflict", similarity)
    if similarity >= ACCEPT_SIM:
        return ("fuzzy", "title_author_year", similarity)
    return ("review", "title_author_year", similarity)


def hit_keys(hit):
    keys = []
    if hit["doi"]:
        keys.append("doi:" + hit["doi"])
    if hit["pmid"]:
        keys.append("pmid:" + hit["pmid"])
    if hit["arxiv"]:
        keys.append("arxiv:" + hit["arxiv"])
    title = norm_text(hit["title"])
    if title:
        keys.append("title:" + title + ":" + str(hit["year"] or ""))
    return keys
def _join_fields(ref, fields):
    return "\n".join(ref["fields_text"].get(field, "") for field in fields)


def _term_covers(concept_term, query_term):
    base = query_term[:-1] if query_term.endswith("*") else query_term
    if concept_term == base:
        return True
    return query_term.endswith("*") and concept_term.startswith(base)


def analyze_query_against_ref(query, ref, concepts):
    ast = query["ast"]
    searched = _join_fields(ref, query["fields"])
    full = _join_fields(ref, ["title", "abstract", "keywords"])
    on_searched = evaluate_query(ast, searched)
    on_full = evaluate_query(ast, full)
    year = ref["year"]
    date_range = query["date_from"] is not None or query["date_to"] is not None
    if date_range and year is None:
        date_ok = None
    else:
        date_ok = True
        if year is not None:
            if query["date_from"] is not None and year < query["date_from"]:
                date_ok = False
            if query["date_to"] is not None and year > query["date_to"]:
                date_ok = False
    source_known = bool(ref["indexed_in"])
    source_ok = source_matches(query["source"], ref["indexed_in"]) if source_known else True
    fields_satisfied = [
        field for field in ("title", "abstract", "keywords")
        if ref["fields_text"].get(field) and evaluate_query(ast, ref["fields_text"][field])
    ]
    terms = positive_terms(ast)
    missing_terms = [term for term in terms if not term_in_text(term, searched)]
    synonym_evidence = []
    for concept in concepts:
        cterms = concept["terms"]
        q_terms = [term for term in cterms if any(_term_covers(term, qt) for qt in terms)]
        if not q_terms:
            continue
        absent_q = [term for term in q_terms if not term_in_text(term, searched)]
        ref_terms = [term for term in cterms if term_in_text(term, full)]
        uncovered = [term for term in ref_terms if not any(_term_covers(term, qt) for qt in terms)]
        if absent_q and uncovered:
            found_in = [
                field for field in ("keywords", "abstract", "title")
                if any(term_in_text(term, ref["fields_text"].get(field, "")) for term in uncovered)
            ]
            synonym_evidence.append({
                "concept": concept["concept"],
                "query_term": absent_q[0],
                "ref_term": uncovered[0],
                "found_in": found_in,
            })
    return {
        "query_id": query["query_id"],
        "source": query["source"],
        "fields": list(query["fields"]),
        "date_from": query["date_from"],
        "date_to": query["date_to"],
        "date_range_defined": date_range,
        "date_ok": date_ok,
        "source_known": source_known,
        "source_ok": source_ok,
        "on_searched_fields": on_searched,
        "on_full_text": on_full,
        "fields_satisfied": fields_satisfied,
        "missing_terms": missing_terms,
        "synonym_evidence": synonym_evidence,
    }


def classify_miss(ref, analyses, conflicts):
    if ref["malformed_doi"] or ref["id_conflict"] or not ref["title"] or ref["year"] is None:
        reasons = []
        if ref["malformed_doi"]:
            reasons.append("DOI 不符合 10.<prefix>/<suffix> 规范")
        if ref["id_conflict"]:
            reasons.append("参考材料标注标识符冲突")
        if not ref["title"]:
            reasons.append("参考记录缺少标题，无法做标题匹配")
        if ref["year"] is None:
            reasons.append("参考记录缺少年份，无法核对时间窗")
        return "identifier_anomaly", {"reasons": reasons, "doi_raw": ref.get("doi_raw")}
    if conflicts:
        return "identifier_anomaly", {
            "conflicts": conflicts,
            "note": "存在标题高度相似但 DOI 冲突的检索记录，未按同一条目计为命中",
        }
    if not analyses:
        return "compound_or_unclear", {"note": "没有可回放的合法初始查询"}
    ranged = [a for a in analyses if a["date_range_defined"] and a["date_ok"] is not None]
    if ranged and all(a["date_ok"] is False for a in ranged):
        return "date_window", {
            "queries": [
                {"query_id": a["query_id"], "date_from": a["date_from"], "date_to": a["date_to"], "ref_year": ref["year"]}
                for a in ranged
            ],
            "note": "该记录年份落在全部带时间窗查询的范围之外",
        }
    known_source = [a for a in analyses if a["source_known"]]
    if known_source and all(a["source_ok"] is False for a in known_source):
        return "source_gap", {
            "indexed_in": list(ref["indexed_in"]),
            "queried_sources": sorted({a["source"] for a in analyses}),
            "note": "参考记录标注的收录来源未被任何初始查询覆盖",
        }
    usable = [a for a in analyses if a["date_ok"] is not False and a["source_ok"]]
    if usable:
        field_hits = [a for a in usable if a["on_full_text"] and not a["on_searched_fields"]]
        if field_hits:
            best = field_hits[0]
            return "field_restriction", {
                "query_id": best["query_id"],
                "fields_searched": list(best["fields"]),
                "fields_satisfied": list(best["fields_satisfied"]),
                "note": "放宽检索字段后查询式可在该记录上成立，但原字段范围过窄",
            }
        synonym_pairs = []
        seen = set()
        for analysis in usable:
            for evidence in analysis["synonym_evidence"]:
                key = (analysis["query_id"], evidence["concept"], evidence["query_term"], evidence["ref_term"])
                if key in seen:
                    continue
                seen.add(key)
                synonym_pairs.append({"query_id": analysis["query_id"], "source": analysis["source"], **evidence})
        if synonym_pairs:
            return "synonym_gap", {
                "pairs": synonym_pairs,
                "note": "查询使用了同一概念的一个表达，记录正文使用了未覆盖的同义表达",
            }
        retrieval = [a for a in usable if a["on_searched_fields"]]
        if retrieval:
            return "retrieval_gap", {
                "queries": [
                    {
                        "query_id": a["query_id"], "source": a["source"], "fields": list(a["fields"]),
                        "date_from": a["date_from"], "date_to": a["date_to"],
                    }
                    for a in retrieval
                ],
                "note": "按查询式、字段与时间窗回放该记录应当命中，但检索结果未返回（执行/索引或来源实际覆盖异常）",
            }
    closest = min(analyses, key=lambda a: (len(a["missing_terms"]), a["query_id"]))
    return "compound_or_unclear", {
        "closest_query": closest["query_id"],
        "missing_terms": list(closest["missing_terms"]),
        "query_summaries": [
            {
                "query_id": a["query_id"], "date_ok": a["date_ok"], "source_ok": a["source_ok"],
                "on_searched_fields": a["on_searched_fields"], "on_full_text": a["on_full_text"],
            }
            for a in analyses
        ],
        "note": "没有单一规则能解释，需人工复核",
    }


def run_case(raw):
    case = normalize_case(raw)
    warnings = case["warnings"]
    errors = []
    refs = case["refs"]
    iterations = case["iterations"]
    concepts = case["concepts"]
    eligible = [ref for ref in refs if ref["status"] == "included"]
    excluded = [ref for ref in refs if ref["status"] != "included"]
    state = {}
    for ref in eligible:
        state[ref["ref_id"]] = {"matched": None, "review": None, "conflicts": [], "matched_by": []}
    seen_hit_keys = set()
    initial_records = 0
    total_records = 0
    seen_signatures = {}
    extra_candidates = []
    extra_seen = set()
    excluded_hits = []
    duplicate_signatures = []
    query_stats = []
    iteration_reports = []
    matched_so_far = set()
    initial_id = iterations[0]["iteration_id"] if iterations else None
    for it in iterations:
        it_new = []
        q_reports = []
        queries_ok = 0
        for q in it["queries"]:
            if q["error"] is not None or q["ast"] is None:
                errors.append({
                    "query_id": q["query_id"], "iteration_id": it["iteration_id"],
                    "type": "invalid_query", "error": q["error"],
                })
                report = {
                    "query_id": q["query_id"], "iteration_id": it["iteration_id"], "source": q["source"],
                    "expression": q["expression"], "fields": list(q["fields"]),
                    "date_from": q["date_from"], "date_to": q["date_to"], "status": "skipped_invalid_query",
                    "error": q["error"], "hits_total": len(q["hits"]), "new_record_count": 0,
                    "new_refs_resolved": [], "mapped_refs": [], "redundant_signature_of": None,
                }
                q_reports.append(report)
                query_stats.append(report)
                continue
            queries_ok += 1
            signature = tuple(sorted({key for hit in q["hits"] for key in hit_keys(hit)}))
            redundant_of = None
            if signature:
                if signature in seen_signatures:
                    redundant_of = seen_signatures[signature]
                    duplicate_signatures.append({"query_id": q["query_id"], "same_as": redundant_of, "hits_total": len(q["hits"])})
                else:
                    seen_signatures[signature] = q["query_id"]
            q_new_refs = []
            q_mapped = []
            q_new_records = 0
            for hit in q["hits"]:
                keys = hit_keys(hit)
                is_new = bool(keys) and not any(key in seen_hit_keys for key in keys)
                if is_new:
                    q_new_records += 1
                    seen_hit_keys.update(keys)
                    total_records += 1
                    if it["phase"] == "initial":
                        initial_records += 1
                ident = fuzzy = conflict = review = None
                for ref in eligible:
                    res = match_ref_hit(ref, hit)
                    if res is None:
                        continue
                    kind, method, score = res
                    if kind == "identifier":
                        ident = (ref, res)
                        break
                    if kind == "fuzzy" and (fuzzy is None or score > fuzzy[1][2]):
                        fuzzy = (ref, res)
                    elif kind == "conflict" and (conflict is None or score > conflict[1][2]):
                        conflict = (ref, res)
                    elif kind == "review" and (review is None or score > review[1][2]):
                        review = (ref, res)
                chosen = ident or fuzzy
                if chosen is None:
                    excluded_ident = None
                    for ref in excluded:
                        res = match_ref_hit(ref, hit)
                        if res is not None and res[0] == "identifier":
                            excluded_ident = (ref, res)
                            break
                    if excluded_ident is not None:
                        ref, res = excluded_ident
                        excluded_hits.append({
                            "ref_id": ref["ref_id"], "exclusion_reason": ref["status"], "query_id": q["query_id"],
                            "method": res[1], "hit_title": hit["title"], "hit_doi": hit["doi"],
                        })
                        q_mapped.append({"ref_id": ref["ref_id"], "role": "excluded_record_hit"})
                        continue
                    chosen = conflict or review
                if chosen is None:
                    excluded_match = None
                    for ref in excluded:
                        res = match_ref_hit(ref, hit)
                        if res is not None and res[0] == "fuzzy":
                            excluded_match = (ref, res)
                            break
                    if excluded_match is not None:
                        ref, res = excluded_match
                        excluded_hits.append({
                            "ref_id": ref["ref_id"], "exclusion_reason": ref["status"], "query_id": q["query_id"],
                            "method": res[1], "hit_title": hit["title"], "hit_doi": hit["doi"],
                        })
                        q_mapped.append({"ref_id": ref["ref_id"], "role": "excluded_record_hit"})
                    elif keys and not any(key in extra_seen for key in keys):
                        extra_seen.update(keys)
                        if len(extra_candidates) < 200:
                            extra_candidates.append({
                                "title": hit["title"], "doi": hit["doi"], "pmid": hit["pmid"],
                                "year": hit["year"], "first_query": q["query_id"],
                            })
                    continue
                ref, (kind, method, score) = chosen
                st = state[ref["ref_id"]]
                entry = {
                    "iteration_id": it["iteration_id"], "query_id": q["query_id"], "source": q["source"],
                    "method": method, "kind": kind, "similarity": score,
                    "hit_title": hit["title"], "hit_doi": hit["doi"],
                }
                if kind in ("identifier", "fuzzy"):
                    if st["matched"] is None:
                        st["matched"] = entry
                        if ref["ref_id"] not in matched_so_far:
                            matched_so_far.add(ref["ref_id"])
                            if ref["ref_id"] not in it_new:
                                it_new.append(ref["ref_id"])
                        if ref["ref_id"] not in q_new_refs:
                            q_new_refs.append(ref["ref_id"])
                    st["matched_by"].append({
                        "iteration_id": it["iteration_id"], "query_id": q["query_id"],
                        "source": q["source"], "method": method,
                    })
                    q_mapped.append({"ref_id": ref["ref_id"], "role": "hit", "method": method})
                elif kind == "conflict":
                    st["conflicts"].append({
                        "query_id": q["query_id"], "similarity": score, "hit_title": hit["title"],
                        "hit_doi": hit["doi"], "ref_doi": ref["doi"],
                    })
                    q_mapped.append({"ref_id": ref["ref_id"], "role": "identifier_conflict"})
                else:
                    if st["review"] is None or score > st["review"]["similarity"]:
                        st["review"] = entry
                    q_mapped.append({"ref_id": ref["ref_id"], "role": "needs_review", "method": method})
            report = {
                "query_id": q["query_id"], "iteration_id": it["iteration_id"], "source": q["source"],
                "expression": q["expression"], "fields": list(q["fields"]),
                "date_from": q["date_from"], "date_to": q["date_to"], "status": "ok",
                "hits_total": len(q["hits"]), "new_record_count": q_new_records,
                "new_refs_resolved": q_new_refs, "mapped_refs": q_mapped,
                "redundant_signature_of": redundant_of,
            }
            q_reports.append(report)
            query_stats.append(report)
        eligible_n = len(eligible)
        matched_count = len(matched_so_far)
        iteration_reports.append({
            "iteration_id": it["iteration_id"], "label": it["label"], "phase": it["phase"],
            "queries": q_reports, "queries_ok": queries_ok, "newly_matched": it_new,
            "cumulative_matched": matched_count,
            "coverage": round(matched_count / eligible_n, 4) if eligible_n else None,
            "marginal_gain": round(len(it_new) / eligible_n, 4) if eligible_n else None,
            "idle": it["phase"] == "supplement" and queries_ok > 0 and not it_new,
        })
    report = _build_report(case, state, iteration_reports, query_stats, excluded_hits, extra_candidates,
                           duplicate_signatures, errors, total_records, initial_records, initial_id, matched_so_far)
    return report
def _build_report(case, state, iteration_reports, query_stats, excluded_hits, extra_candidates,
                  duplicate_signatures, errors, total_records, initial_records, initial_id, matched_so_far):
    refs = case["refs"]
    iterations = case["iterations"]
    concepts = case["concepts"]
    eligible = [ref for ref in refs if ref["status"] == "included"]
    eligible_n = len(eligible)
    ref_rows = []
    for ref in refs:
        rid = ref["ref_id"]
        if ref["status"] != "included":
            ref_rows.append({
                "ref_id": rid, "title": ref["title"], "year": ref["year"], "doi": ref["doi"],
                "role": "excluded", "exclusion_reason": ref["status"],
                "duplicate_of": ref["duplicate_of"], "duplicate_reason": ref["duplicate_reason"],
                "hit_status": "excluded_from_denominator", "first_match": None, "matched_by": [],
            })
            continue
        st = state[rid]
        if st["matched"] is not None:
            hit_status = "matched_identifier" if st["matched"]["kind"] == "identifier" else "matched_fuzzy"
            first_match = st["matched"]
        elif st["review"] is not None:
            hit_status = "needs_review"
            first_match = None
        else:
            hit_status = "missed"
            first_match = None
        ref_rows.append({
            "ref_id": rid, "title": ref["title"], "year": ref["year"], "doi": ref["doi"],
            "role": "eligible", "exclusion_reason": None, "hit_status": hit_status,
            "first_match": first_match, "matched_by": st["matched_by"] if st["matched"] is not None else [],
            "needs_review_candidate": st["review"], "identifier_conflicts": st["conflicts"],
        })
    initial_ok = [q for it in iterations if it["phase"] == "initial" for q in it["queries"] if q["ast"] is not None]
    all_ok = [q for it in iterations for q in it["queries"] if q["ast"] is not None]
    replay_queries = initial_ok or all_ok
    misses = []
    for ref in eligible:
        rid = ref["ref_id"]
        st = state[rid]
        if st["matched"] is not None:
            continue
        if st["review"] is not None:
            category = "match_review"
            evidence = {
                "candidate": st["review"],
                "note": "标题相似度处于复核区间 [%.2f, %.2f)，未计入覆盖率分子" % (REVIEW_SIM, ACCEPT_SIM),
            }
            status = "needs_review"
        else:
            analyses = [analyze_query_against_ref(q, ref, concepts) for q in replay_queries]
            category, evidence = classify_miss(ref, analyses, st["conflicts"])
            status = "missed"
        misses.append({
            "ref_id": rid, "title": ref["title"], "year": ref["year"], "doi": ref["doi"],
            "status": status, "category": category, "category_label": CATEGORY_LABELS[category],
            "evidence": evidence,
        })
    category_counts = {}
    for name in CATEGORY_ORDER:
        count = sum(1 for miss in misses if miss["category"] == name)
        if count:
            category_counts[name] = count
    status_counts = {"matched_identifier": 0, "matched_fuzzy": 0, "needs_review": 0, "missed": 0}
    for row in ref_rows:
        if row["role"] == "eligible":
            status_counts[row["hit_status"]] = status_counts.get(row["hit_status"], 0) + 1
    matched_total = len(matched_so_far)
    coverage = round(matched_total / eligible_n, 4) if eligible_n else None
    coverage_upper = round((matched_total + status_counts["needs_review"]) / eligible_n, 4) if eligible_n else None
    supplement_rounds = []
    effective_supplements = []
    idle_supplements = []
    for it_rep in iteration_reports:
        if it_rep["phase"] != "supplement":
            continue
        supplement_rounds.append({
            "iteration_id": it_rep["iteration_id"], "label": it_rep["label"],
            "newly_matched": list(it_rep["newly_matched"]),
            "marginal_gain": it_rep["marginal_gain"], "coverage": it_rep["coverage"],
            "idle": it_rep["idle"], "queries_ok": it_rep["queries_ok"],
        })
        for query in it_rep["queries"]:
            if query["status"] != "ok":
                continue
            if query["new_refs_resolved"]:
                effective_supplements.append({
                    "query_id": query["query_id"], "iteration_id": it_rep["iteration_id"],
                    "new_refs_resolved": list(query["new_refs_resolved"]),
                })
            else:
                idle_supplements.append({
                    "query_id": query["query_id"], "iteration_id": it_rep["iteration_id"],
                    "hits_total": query["hits_total"], "new_record_count": query["new_record_count"],
                    "redundant_signature_of": query["redundant_signature_of"],
                    "reason": "no_new_records" if query["new_record_count"] == 0 else "new_records_no_reference_gain",
                })
    residual = [ref for ref in eligible if state[ref["ref_id"]]["matched"] is None]
    if not supplement_rounds:
        stop = {"decision": "no_supplement_rounds", "iteration_id": None,
                "reason": "只有初始检索轮次；建议按残余遗漏类别设计补检", "residual_misses": len(residual)}
    else:
        idle_round = next((item for item in supplement_rounds if item["idle"]), None)
        if idle_round is not None:
            stop = {"decision": "stop", "iteration_id": idle_round["iteration_id"],
                    "reason": "该补检轮次未新增任何参考集命中（空转），继续同质补检无边际收益",
                    "residual_misses": len(residual)}
        elif not residual:
            stop = {"decision": "stop_complete", "iteration_id": supplement_rounds[-1]["iteration_id"],
                    "reason": "参考集全部命中，残余遗漏为 0", "residual_misses": 0}
        else:
            stop = {"decision": "continue", "iteration_id": supplement_rounds[-1]["iteration_id"],
                    "reason": "仍有 %d 条残余遗漏，且最后一轮有新增，建议按遗漏类别定向补检" % len(residual),
                    "residual_misses": len(residual)}
    initial_rep = iteration_reports[0] if iteration_reports else None
    initial_coverage = initial_rep["coverage"] if initial_rep else None
    supplement_ok = [q for q in query_stats if q["iteration_id"] != initial_id and q["status"] == "ok"]
    baseline = {
        "naive_result_defined": {
            "denominator": "unique returned records",
            "basis": "初始检索轮次去重后的返回记录数",
            "unique_returned_records": initial_records,
            "coverage": 1.0 if initial_records else None,
            "misses_reported": 0,
            "supplement_queries_claimed_as_gain": sum(1 for q in supplement_ok if q["hits_total"] > 0),
            "note": "以结果自身定义分母、把未返回的已知文献视为不相关，遗漏数为 0",
        },
        "verified_reference_denominator": {
            "denominator": "eligible reference set",
            "eligible": eligible_n,
            "initial_unique_records": initial_records,
            "initial_coverage": initial_coverage,
            "final_coverage": coverage,
            "misses_reported": len(misses),
            "effective_supplement_queries": len(effective_supplements),
            "note": "分母来自冻结参考集的合格条目；补检只按新增参考命中计收益",
        },
    }
    return {
        "schema": SCHEMA,
        "case_id": case["case_id"],
        "research_question": case["research_question"],
        "rules": {
            "identifier_match": "归一化 DOI/PMID/arXiv 完全一致",
            "fuzzy_match": "标题相似度 >= %.2f 且年份差 <= %d 且作者姓氏有交集" % (ACCEPT_SIM, YEAR_TOL),
            "review_band": "[%.2f, %.2f)" % (REVIEW_SIM, ACCEPT_SIM),
            "denominator": "参考集中 status=included 且非重复的条目；撤稿、无法获取全文、不可用与重复条目单列排除",
            "miss_priority": list(CATEGORY_ORDER),
        },
        "input_paths": case["paths"],
        "reference_summary": {
            "total": len(refs),
            "eligible": eligible_n,
            "excluded_count": len(refs) - eligible_n,
            "excluded": [
                {"ref_id": r["ref_id"], "reason": r["status"], "duplicate_of": r["duplicate_of"],
                 "duplicate_reason": r["duplicate_reason"], "title": r["title"], "year": r["year"]}
                for r in refs if r["status"] != "included"
            ],
            "concepts_loaded": len(concepts),
        },
        "coverage": {
            "eligible": eligible_n, "matched": matched_total,
            "matched_identifier": status_counts["matched_identifier"],
            "matched_fuzzy": status_counts["matched_fuzzy"],
            "needs_review": status_counts["needs_review"],
            "missed": eligible_n - matched_total,
            "missed_unmatched": status_counts["missed"],
            "coverage": coverage,
            "coverage_upper_with_review": coverage_upper,
            "miss_rate": round((eligible_n - matched_total) / eligible_n, 4) if eligible_n else None,
        },
        "iterations": iteration_reports,
        "query_stats": query_stats,
        "references": ref_rows,
        "misses": misses,
        "miss_category_counts": category_counts,
        "supplement": {
            "rounds": supplement_rounds,
            "effective_queries": effective_supplements,
            "idle_queries": idle_supplements,
            "duplicate_signatures": duplicate_signatures,
            "recommended_stop": stop,
        },
        "baseline": baseline,
        "diagnostics": {
            "warnings": list(case["warnings"]),
            "errors": list(errors),
            "unique_returned_records_all_rounds": total_records,
            "extra_candidates_count": len(extra_candidates),
            "extra_candidates_truncated": len(extra_candidates) >= 200,
            "extra_candidates": extra_candidates,
            "excluded_record_hits": excluded_hits,
        },
    }
import json

RESULT_SCHEMA = "search-coverage-result/1.0"
CONTRACT_FIELD_ALIASES = {
    "change_records": "change_log",
    "changelog": "change_log",
    "change_history": "change_log",
    "uncertainty": "uncertainties",
    "evidence_records": "evidence",
    "query_log": "queries",
    "queries_log": "queries",
    "reference_set": "references",
    "reference_records": "references",
    "candidate_records": "extra_candidates",
}
PRESERVED_SKIP_KEYS = set(REF_LIST_KEYS) | set(QUERY_LIST_KEYS) | set(CONCEPT_KEYS) | {
    "case_id", "caseId", "research_question", "question", "topic", "output_contract", "note", "notes"
}


def contract_required_fields(contract):
    """Extract required result field names from common output_contract shapes."""
    fields = []
    if isinstance(contract, list):
        for item in contract:
            name = None
            if isinstance(item, str):
                name = item
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
            if isinstance(name, str) and name.strip() and name.strip() not in fields:
                fields.append(name.strip())
    elif isinstance(contract, dict):
        for key in ("required_fields", "fields", "required", "output_fields", "must_include"):
            if key in contract:
                for name in contract_required_fields(contract[key]):
                    if name not in fields:
                        fields.append(name)
    return fields


def build_result(raw, report):
    """Map a report into a contract-shaped result.json without fabricating data."""
    cov = report["coverage"]
    diag = report["diagnostics"]
    reasons = []
    if diag["errors"]:
        reasons.append("%d 条非法查询被跳过" % len(diag["errors"]))
    if cov["needs_review"]:
        reasons.append("%d 条近似匹配处于待人工复核区间" % cov["needs_review"])
    unclear = [m["ref_id"] for m in report["misses"] if m["category"] == "compound_or_unclear"]
    if unclear:
        reasons.append("%d 条遗漏无法归入单一可操作类别（compound_or_unclear）" % len(unclear))
    if diag["warnings"]:
        reasons.append("%d 条输入诊断告警（见 uncertainties/diagnostics）" % len(diag["warnings"]))
    status = "partial" if reasons else "completed"
    uncertainties = []
    for row in report["references"]:
        if row.get("hit_status") == "needs_review":
            cand = row.get("needs_review_candidate") or {}
            uncertainties.append({"type": "needs_review", "ref_id": row["ref_id"],
                                  "similarity": cand.get("similarity"),
                                  "note": "标题相似度处于复核区间，未计入覆盖率分子，需人工裁决"})
    for miss in report["misses"]:
        if miss["category"] in ("compound_or_unclear", "match_review"):
            uncertainties.append({"type": miss["category"], "ref_id": miss["ref_id"], "evidence": miss["evidence"]})
    for err in diag["errors"]:
        uncertainties.append({"type": "invalid_query", "query_id": err.get("query_id"), "error": err.get("error")})
    for warn in diag["warnings"]:
        uncertainties.append({"type": "warning", "detail": warn})
    hits = [row for row in report["references"]
            if row.get("role") == "eligible" and row.get("hit_status") in ("matched_identifier", "matched_fuzzy")]
    queries = [{
        "query_id": q["query_id"], "iteration_id": q["iteration_id"], "source": q["source"],
        "expression": q["expression"], "fields": q["fields"],
        "date_from": q["date_from"], "date_to": q["date_to"],
        "hits_total": q["hits_total"], "new_refs_resolved": q["new_refs_resolved"], "status": q["status"],
    } for q in report["query_stats"]]
    result = {
        "schema": RESULT_SCHEMA,
        "case_id": report.get("case_id") or "",
        "research_question": report.get("research_question") or "",
        "status": status,
        "status_reasons": reasons,
        "coverage": dict(cov),
        "coverage_summary": {
            "eligible": cov["eligible"], "matched": cov["matched"],
            "coverage": cov["coverage"], "coverage_upper_with_review": cov["coverage_upper_with_review"],
            "missed": cov["missed"], "miss_rate": cov["miss_rate"],
        },
        "reference_summary": report["reference_summary"],
        "references": report["references"],
        "hits": hits,
        "misses": report["misses"],
        "miss_category_counts": report["miss_category_counts"],
        "queries": queries,
        "iterations": [{
            "iteration_id": it["iteration_id"], "label": it["label"], "phase": it["phase"],
            "queries_ok": it["queries_ok"], "newly_matched": it["newly_matched"],
            "cumulative_matched": it["cumulative_matched"], "coverage": it["coverage"],
            "marginal_gain": it["marginal_gain"], "idle": it["idle"],
        } for it in report["iterations"]],
        "supplement": report["supplement"],
        "baseline": report["baseline"],
        "evidence": {
            "query_records": report["query_stats"],
            "miss_evidence": [{"ref_id": m["ref_id"], "category": m["category"], "evidence": m["evidence"]} for m in report["misses"]],
        },
        "sources": {
            "input_paths": report.get("input_paths"),
            "query_sources": sorted({q["source"] for q in report["query_stats"]}),
            "extra_candidates": report["diagnostics"]["extra_candidates"],
            "excluded_record_hits": report["diagnostics"]["excluded_record_hits"],
        },
        "extra_candidates": report["diagnostics"]["extra_candidates"],
        "uncertainties": uncertainties,
        "diagnostics": report["diagnostics"],
        "rules": report["rules"],
        "change_log": [{"step": "initial_run", "note": "由 search-coverage 脚本按输入重算生成，未使用预制答案或人工改数"}],
    }
    if isinstance(raw, dict):
        preserved = {key: raw[key] for key in raw if key not in PRESERVED_SKIP_KEYS}
        if preserved:
            result["preserved_input_sections"] = preserved
        contract = raw.get("output_contract")
        if contract is not None:
            result["output_contract"] = contract
            required = contract_required_fields(contract)
            mapped = []
            for field in required:
                if field in result:
                    continue
                target = CONTRACT_FIELD_ALIASES.get(field)
                if target and target in result:
                    result[field] = result[target]
                    mapped.append({"field": field, "mapped_from": target})
            result["contract_fields_status"] = {
                "required": required,
                "present": [f for f in required if f in result],
                "missing": [f for f in required if f not in result],
                "mapped": mapped,
            }
    return result


def verify_result(raw, report, result):
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    if not isinstance(result, dict):
        return {"ok": False, "checks": [{"name": "result_is_object", "ok": False, "detail": "result.json 顶层不是对象"}]}
    expected = build_result(raw, report)
    check("result_schema", result.get("schema") == RESULT_SCHEMA, "schema=%r" % result.get("schema"))
    check("result_case_id_matches", result.get("case_id") == expected.get("case_id"),
          "case_id=%r expected=%r" % (result.get("case_id"), expected.get("case_id")))
    cov = result.get("coverage") or {}
    rc = report["coverage"]
    check("result_coverage_matches_report",
          cov.get("coverage") == rc["coverage"] and cov.get("matched") == rc["matched"] and cov.get("eligible") == rc["eligible"],
          "coverage=%r" % cov.get("coverage"))
    miss_ids = [m.get("ref_id") for m in result.get("misses") or []]
    report_miss_ids = [m["ref_id"] for m in report["misses"]]
    check("result_misses_match_report", miss_ids == report_miss_ids,
          "misses=%s expected=%s" % (miss_ids[:5], report_miss_ids[:5]))
    check("result_status_valid", result.get("status") in ("completed", "partial", "failed"), "status=%r" % result.get("status"))
    check("result_uncertainty_listed", isinstance(result.get("uncertainties"), list), "uncertainties must be a list")
    if isinstance(raw, dict) and raw.get("output_contract") is not None:
        required = contract_required_fields(raw.get("output_contract"))
        status = result.get("contract_fields_status") or {}
        present = status.get("present") or []
        missing = status.get("missing") or []
        check("result_contract_status_recorded",
              sorted(list(present) + list(missing)) == sorted(required),
              "required=%s present=%s missing=%s" % (required[:10], present[:10], missing[:10]))
    return {"ok": all(item["ok"] for item in checks), "checks": checks}


def verify_report(raw, report):
    """Recompute the report from raw input and check internal reconciliation."""
    checks = []

    def check(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    if not isinstance(report, dict):
        return {"ok": False, "checks": [{"name": "report_is_object", "ok": False, "detail": "report.json 顶层不是对象"}]}
    recomputed = run_case(raw)
    left = json.dumps(recomputed, sort_keys=True, ensure_ascii=False)
    right = json.dumps(report, sort_keys=True, ensure_ascii=False)
    check("report_matches_recomputation", left == right, "落盘 report.json 与按输入重算的结果不一致")
    check("schema_matches", report.get("schema") == SCHEMA, "schema=%r" % report.get("schema"))
    check("case_id_matches_input", report.get("case_id") == recomputed.get("case_id"),
          "case_id=%r expected=%r" % (report.get("case_id"), recomputed.get("case_id")))
    cov = report.get("coverage") or {}
    eligible = cov.get("eligible")
    matched = cov.get("matched")
    missed = cov.get("missed")
    check("coverage_arithmetic", isinstance(eligible, int) and isinstance(matched, int) and isinstance(missed, int)
          and matched + missed == eligible, "eligible=%s matched=%s missed=%s" % (eligible, matched, missed))
    expected_cov = round(matched / eligible, 4) if isinstance(eligible, int) and eligible else None
    check("coverage_ratio", cov.get("coverage") == expected_cov, "expected %r got %r" % (expected_cov, cov.get("coverage")))
    ref_summary = report.get("reference_summary") or {}
    check("eligible_matches_reference_summary", ref_summary.get("eligible") == eligible,
          "summary=%s coverage=%s" % (ref_summary.get("eligible"), eligible))
    rows = report.get("references") or []
    ids = [row.get("ref_id") for row in rows]
    check("reference_ids_unique", len(ids) == len(set(ids)), "rows=%d unique=%d" % (len(ids), len(set(ids))))
    check("rows_match_reference_total", len(rows) == ref_summary.get("total"),
          "rows=%d total=%s" % (len(rows), ref_summary.get("total")))
    eligible_rows = [row for row in rows if row.get("role") == "eligible"]
    check("eligible_rows_match_denominator", len(eligible_rows) == eligible,
          "rows=%d eligible=%s" % (len(eligible_rows), eligible))
    matched_rows = {row["ref_id"] for row in eligible_rows if row.get("hit_status") in ("matched_identifier", "matched_fuzzy")}
    check("matched_rows_reconcile", len(matched_rows) == matched, "rows=%d matched=%s" % (len(matched_rows), matched))
    misses = report.get("misses") or []
    miss_ids = [m.get("ref_id") for m in misses]
    check("miss_ids_unique", len(miss_ids) == len(set(miss_ids)), "misses=%d unique=%d" % (len(miss_ids), len(set(miss_ids))))
    expected_miss_ids = {row["ref_id"] for row in eligible_rows if row.get("hit_status") not in ("matched_identifier", "matched_fuzzy")}
    check("misses_cover_all_unmatched", set(miss_ids) == expected_miss_ids,
          "missing=%s extra=%s" % (sorted(expected_miss_ids - set(miss_ids))[:5], sorted(set(miss_ids) - expected_miss_ids)[:5]))
    check("no_matched_ref_listed_as_miss", not (set(miss_ids) & matched_rows),
          "overlap=%s" % sorted(set(miss_ids) & matched_rows)[:5])
    bad_category = [m.get("ref_id") for m in misses if m.get("category") not in CATEGORY_LABELS]
    check("miss_categories_in_taxonomy", not bad_category, "invalid=%s" % bad_category[:5])
    empty_evidence = [m.get("ref_id") for m in misses if not m.get("evidence")]
    check("miss_evidence_present", not empty_evidence, "empty=%s" % empty_evidence[:5])
    cumulative = 0
    cumulative_ok = True
    for it_rep in report.get("iterations") or []:
        cumulative += len(it_rep.get("newly_matched") or [])
        if it_rep.get("cumulative_matched") != cumulative:
            cumulative_ok = False
    check("iteration_cumulative_reconciles", cumulative_ok and cumulative == matched,
          "cumulative=%d matched=%s" % (cumulative, matched))
    category_counts = report.get("miss_category_counts") or {}
    check("miss_category_counts_reconcile", sum(category_counts.values()) == len(misses),
          "sum=%s misses=%d" % (sum(category_counts.values()), len(misses)))
    return {"ok": all(item["ok"] for item in checks), "checks": checks}


def inspect_case(raw):
    if not isinstance(raw, dict):
        raise InputError("case input must be a JSON object, got %s" % type(raw).__name__)
    refs_raw, ref_path, queries_raw, query_path = locate_lists(raw)
    problems = []
    if refs_raw is None:
        problems.append("未找到参考集列表，可用键: " + ", ".join(REF_LIST_KEYS))
    if queries_raw is None:
        problems.append("未找到查询列表，可用键: " + ", ".join(QUERY_LIST_KEYS))

    def field_names(items):
        names = set()
        for item in items[:20]:
            if isinstance(item, dict):
                names.update(str(key) for key in item.keys())
        return sorted(names)

    nested_iterations = bool(queries_raw) and isinstance(queries_raw, list) and all(iteration_queries(x) is not None for x in queries_raw)
    flat_queries = []
    if queries_raw:
        if nested_iterations:
            for item in queries_raw:
                flat_queries.extend(iteration_queries(item) or [])
        elif isinstance(queries_raw, list):
            flat_queries = queries_raw
    info = {
        "case_id": _deep_pick_scalar(raw, ("case_id", "caseId")),
        "research_question": _deep_pick_scalar(raw, ("research_question", "question", "topic")),
        "top_level_keys": sorted(str(key) for key in raw.keys()),
        "unmapped_section_keys": sorted(str(key) for key in raw.keys() if key not in PRESERVED_SKIP_KEYS),
        "output_contract_fields": contract_required_fields(raw.get("output_contract")),
        "reference_list_path": ref_path,
        "reference_count": len(refs_raw) if isinstance(refs_raw, list) else 0,
        "reference_field_names": field_names(refs_raw if isinstance(refs_raw, list) else []),
        "query_list_path": query_path,
        "query_layout": "iterations" if nested_iterations else ("flat" if queries_raw else "none"),
        "query_group_count": len(queries_raw) if nested_iterations else (1 if queries_raw else 0),
        "query_count": len(flat_queries),
        "query_field_names": field_names(flat_queries),
        "problems": problems,
        "warnings": [],
    }
    if refs_raw is not None:
        try:
            case = normalize_case(raw)
            info["warnings"] = case["warnings"][:20]
            info["normalized_reference_count"] = len(case["refs"])
            info["eligible_count"] = sum(1 for ref in case["refs"] if ref["status"] == "included")
            info["excluded_count"] = sum(1 for ref in case["refs"] if ref["status"] != "included")
            info["invalid_queries"] = [
                {"query_id": q["query_id"], "error": q["error"]}
                for it in case["iterations"] for q in it["queries"] if q["error"] is not None
            ]
            info["ready_to_run"] = True
        except InputError as exc:
            info["problems"].append(str(exc))
            info["ready_to_run"] = False
    else:
        info["ready_to_run"] = False
    return info


def render_summary(report):
    """Render a short deterministic Markdown summary of a report."""
    cov = report["coverage"]
    lines = []
    lines.append("# 检索覆盖率与遗漏分析摘要")
    lines.append("")
    lines.append("- 案例: %s" % (report.get("case_id") or "(未提供 case_id)"))
    if report.get("research_question"):
        lines.append("- 研究问题: %s" % report["research_question"])
    lines.append("- 报告 schema: %s" % report["schema"])
    lines.append("- 参考集: 总 %d 条，合格 %d 条，排除 %d 条" % (
        report["reference_summary"]["total"], report["reference_summary"]["eligible"],
        report["reference_summary"]["excluded_count"]))
    lines.append("")
    lines.append("## 覆盖率（分母来自冻结参考集）")
    lines.append("")
    cov_text = "%.2f%%" % (cov["coverage"] * 100) if cov["coverage"] is not None else "n/a（无合格条目）"
    upper_text = "%.2f%%" % (cov["coverage_upper_with_review"] * 100) if cov["coverage_upper_with_review"] is not None else "n/a"
    lines.append("- 命中 %d / 合格 %d，覆盖率 %s；含待复核上限 %s" % (
        cov["matched"], cov["eligible"], cov_text, upper_text))
    lines.append("- 命中构成: 标识符 %d，近似匹配 %d；待复核 %d；未命中 %d（其中完全无匹配 %d）" % (
        cov["matched_identifier"], cov["matched_fuzzy"], cov["needs_review"],
        cov["missed"], cov["missed_unmatched"]))
    lines.append("")
    lines.append("## 迭代与补检")
    lines.append("")
    lines.append("| 轮次 | 阶段 | 新增命中 | 累计命中 | 覆盖率 | 边际增益 | 空转 |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | --- |")
    for it_rep in report["iterations"]:
        cov_it = "%.2f%%" % (it_rep["coverage"] * 100) if it_rep["coverage"] is not None else "n/a"
        gain_it = "%.2f%%" % (it_rep["marginal_gain"] * 100) if it_rep["marginal_gain"] is not None else "n/a"
        lines.append("| %s | %s | %d | %d | %s | %s | %s |" % (
            it_rep["iteration_id"], it_rep["phase"], len(it_rep["newly_matched"]),
            it_rep["cumulative_matched"], cov_it, gain_it, "yes" if it_rep["idle"] else "no"))
    stop = report["supplement"]["recommended_stop"]
    lines.append("")
    lines.append("- 停止建议: %s（轮次 %s）：%s；残余遗漏 %d 条" % (
        stop["decision"], stop["iteration_id"], stop["reason"], stop["residual_misses"]))
    idle = report["supplement"]["idle_queries"]
    if idle:
        lines.append("- 空转补检查询: " + "，".join(
            "%s(%s)" % (item["query_id"], item["reason"]) for item in idle))
    lines.append("")
    lines.append("## 残余遗漏分类")
    lines.append("")
    if not report["misses"]:
        lines.append("- 无残余遗漏")
    else:
        lines.append("| ref_id | 状态 | 类别 | 说明 |")
        lines.append("| --- | --- | --- | --- |")
        for miss in report["misses"]:
            evidence = miss["evidence"]
            note = evidence.get("note") or "; ".join(evidence.get("reasons") or [])
            lines.append("| %s | %s | %s (%s) | %s |" % (
                miss["ref_id"], miss["status"], miss["category"], miss["category_label"], note.replace("|", "/")))
    lines.append("")
    lines.append("## 查询记录")
    lines.append("")
    lines.append("| query_id | 轮次 | 来源 | 字段 | 时间窗 | 返回记录 | 新解决条目 | 状态 |")
    lines.append("| --- | --- | --- | --- | --- | ---: | --- | --- |")
    for q in report["query_stats"]:
        window = "%s-%s" % (q["date_from"] if q["date_from"] is not None else "*", q["date_to"] if q["date_to"] is not None else "*")
        lines.append("| %s | %s | %s | %s | %s | %d | %s | %s |" % (
            q["query_id"], q["iteration_id"], q["source"], ",".join(q["fields"]), window,
            q["hits_total"], ",".join(q["new_refs_resolved"]) or "-", q["status"]))
    lines.append("")
    lines.append("## 逐条遗漏证据")
    lines.append("")
    if not report["misses"]:
        lines.append("- 无遗漏，无需归因证据")
    for miss in report["misses"]:
        lines.append("- %s [%s]: %s" % (miss["ref_id"], miss["category"],
                     json.dumps(miss["evidence"], ensure_ascii=False, sort_keys=True)))
    lines.append("")
    lines.append("## 朴素基线对照")
    lines.append("")
    naive = report["baseline"]["naive_result_defined"]
    verified = report["baseline"]["verified_reference_denominator"]
    naive_cov = "100.00%" if naive["coverage"] == 1.0 else "n/a"
    lines.append("| 口径 | 分母 | 覆盖率 | 报告遗漏数 |")
    lines.append("| --- | --- | ---: | ---: |")
    lines.append("| 朴素（结果定义分母） | %s | %s | %d |" % (naive["denominator"], naive_cov, naive["misses_reported"]))
    init_cov = "%.2f%%" % (verified["initial_coverage"] * 100) if verified["initial_coverage"] is not None else "n/a"
    lines.append("| 本方法（初始） | %s | %s | — (最终 %d) |" % (verified["denominator"], init_cov, verified["misses_reported"]))
    lines.append("")
    lines.append("- 补检声明收益: 朴素口径计 %d 次查询，本方法核实有效 %d 次" % (
        naive["supplement_queries_claimed_as_gain"], verified["effective_supplement_queries"]))
    diag = report["diagnostics"]
    lines.append("")
    lines.append("## 诊断")
    lines.append("")
    lines.append("- 警告 %d 条，错误 %d 条，参考集外候选 %d 条，排除记录被命中 %d 次" % (
        len(diag["warnings"]), len(diag["errors"]), diag["extra_candidates_count"],
        len(diag["excluded_record_hits"])))
    for warn in diag["warnings"][:10]:
        lines.append("- 警告: %s" % warn)
    for err in diag["errors"][:10]:
        lines.append("- 错误: %s: %s" % (err.get("query_id"), err.get("error")))
    lines.append("")
    return "\n".join(lines)
