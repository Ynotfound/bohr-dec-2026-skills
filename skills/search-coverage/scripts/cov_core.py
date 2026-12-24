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

REF_LIST_KEYS = (
    "reference_set", "references", "reference", "known_set", "gold_set", "seed_papers", "corpus",
    "reference_graph", "retained_reference_graph", "citation_graph", "reference_network", "ref_graph",
    "reference_nodes", "reference_records", "known_references",
)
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
RECORD_WRAPPER_KEYS = ("metadata", "bib", "bibliographic", "record", "work", "paper", "csl",
                       "article", "source_record", "raw_record", "fields", "document")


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
    if not isinstance(raw, dict):
        return None
    year = norm_year(_pick_nested(raw, names))
    if year is not None:
        return year
    for key in ("issued", "published", "published-print", "published-online",
                "pubYear", "publication_year", "publication_date", "year", "date",
                "pubdate", "pub_date", "dc:date", "prism:coverDate",
                "prism:coverDisplayDate", "coverDate", "cover_date"):
        if key in raw:
            year = norm_year(raw[key])
            if year is not None:
                return year
    for wrapper in RECORD_WRAPPER_KEYS:
        sub_value = raw.get(wrapper)
        if isinstance(sub_value, dict):
            year = extract_year(sub_value, names)
            if year is not None:
                return year
    return None


SOURCE_ALIASES = (
    ("europepmc", ("europepmc", "epmc")),
    ("pubmedcentral", ("pubmedcentral", "pmc", "pmcopenaccess")),
    ("pubmed", ("pubmed", "medline", "nlm")),
    ("crossref", ("crossref",)),
    ("openalex", ("openalex",)),
    ("semanticscholar", ("semanticscholar", "s2")),
    ("scopus", ("scopus",)),
    ("wos", ("wos", "webofscience", "webofknowledge", "clarivate")),
    ("arxiv", ("arxiv",)),
    ("publisher", ("publisher",)),
)
SOURCE_QUALIFIERS = ("api", "rest", "web", "site", "online", "service", "interface", "org", "com", "db", "database")


def norm_source(value):
    return norm_text(value).replace(" ", "")


def canon_source(value):
    n = norm_source(value)
    if not n:
        return ""
    for canonical, prefixes in SOURCE_ALIASES:
        if n in prefixes or any(n.startswith(prefix) for prefix in prefixes):
            return canonical
    return n


def source_matches(query_source, indexed):
    q = canon_source(query_source)
    if not q:
        return False
    for item in indexed:
        n = canon_source(item)
        if not n:
            continue
        if q == n:
            return True
        short, long_ = (n, q) if len(n) <= len(q) else (q, n)
        if len(short) >= 4 and long_.startswith(short) and long_[len(short):] in SOURCE_QUALIFIERS:
            return True
    return False


TRUE_FLAG_VALUES = ("true", "yes", "1", "y", "available", "retained", "fulltext", "full_text", "included")
FALSE_FLAG_VALUES = ("false", "no", "0", "n", "none", "unavailable", "not_retained", "not retained",
                     "missing", "absent", "excluded", "no_fulltext", "no fulltext", "unusable")


def flag_value(value):
    if value is None or value == "" or value == []:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in TRUE_FLAG_VALUES:
        return True
    if text in FALSE_FLAG_VALUES:
        return False
    return None


def surname_of(author):
    if isinstance(author, dict):
        raw = (author.get("family") or author.get("last") or author.get("surname")
               or author.get("ce:surname") or author.get("name")
               or author.get("ce:indexed-name") or author.get("ce:indexed_name") or "")
        if isinstance(raw, dict):
            return surname_of(raw)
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
        inner = None
        for key in ("authors", "author", "authorList", "author_list", "creators", "creator", "list"):
            candidate = value.get(key)
            if isinstance(candidate, (list, tuple, str, dict)):
                inner = candidate
                break
        if inner is not None:
            return parse_authors(inner)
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
    "title": ("title", "titles", "name", "original-title", "original_title", "article-title",
              "article_title", "dc:title", "dc.title"),
    "doi": ("doi", "DOI", "prism:doi", "prism_doi"),
    "pmid": ("pmid", "PMID", "pubmed_id", "uid"),
    "arxiv": ("arxiv", "arxiv_id", "arXiv"),
    "authors": ("authors", "author", "author_list", "authorString", "creators", "creator",
                "authorList", "authors_list", "dc:creator", "ce:creator"),
    "year": ("year", "pub_year", "publication_year", "published", "date", "pubYear", "issued",
             "pubdate", "pub_date", "dc:date", "prism:coverDate", "prism:coverDisplayDate",
             "coverDate", "cover_date"),
    "status": ("status", "record_status", "availability", "usability"),
    "duplicate_of": ("duplicate_of", "dup_of"),
    "indexed_in": ("indexed_in", "sources", "databases", "available_in", "indexed_sources", "indexed"),
    "abstract": ("abstract", "summary", "abstract_text", "description", "abstractText", "dc:description"),
    "keywords": ("keywords", "keyword_terms", "subject", "subjects", "keyword_list", "keywordList"),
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
    "hits": ("hits", "results", "records", "returned", "items", "retrieved", "retrieved_records", "results_list", "response", "api_response", "raw_response", "returned_records", "records_returned", "output", "response_file", "hits_file", "api_response_file", "raw_response_file", "response_path", "hits_path", "result_file", "results_file", "records_file", "items_file", "output_file", "raw_file", "retrieval_file", "api_file"),
}
QUERY_WRAPPER_KEYS = ("request", "params", "spec", "definition", "input")

HIT_ALIASES = {
    "doi": ("doi", "DOI", "prism:doi", "prism_doi"),
    "pmid": ("pmid", "PMID", "pubmed_id", "uid"),
    "arxiv": ("arxiv", "arxiv_id", "arXiv"),
    "title": ("title", "titles", "name", "original-title", "original_title", "article-title",
              "article_title", "dc:title", "dc.title"),
    "authors": ("authors", "author", "author_list", "authorString", "creator", "authorList", "authors_list", "dc:creator", "ce:creator"),
    "year": ("year", "pub_year", "publication_year", "published", "date", "pubYear", "issued",
             "pubdate", "pub_date", "dc:date", "prism:coverDate", "prism:coverDisplayDate",
             "coverDate", "cover_date"),
    "source": ("source", "database", "db", "source_name", "provider", "platform"),
}

SUPPLEMENT_PHASES = ("supplement", "supplementary", "followup", "follow-up", "补检", "round2")


def _pick(mapping, names):
    if not isinstance(mapping, dict):
        return None
    for name in names:
        if name in mapping and mapping[name] not in (None, "", []):
            return mapping[name]
    return None


def _pick_nested(mapping, names, wrappers=RECORD_WRAPPER_KEYS, depth=0):
    """Pick a field directly, or fall back to a nested metadata/bibliographic wrapper object."""
    value = _pick(mapping, names)
    if value is not None:
        return value
    if not isinstance(mapping, dict) or depth >= 2:
        return None
    for key in wrappers:
        sub_value = mapping.get(key)
        if isinstance(sub_value, dict):
            value = _pick_nested(sub_value, names, wrappers, depth + 1)
            if value is not None:
                return value
    return None


def _raw_flag(raw, key):
    """Read a boolean-ish flag directly on a record or inside its metadata wrapper."""
    if not isinstance(raw, dict):
        return None, False
    if key in raw and raw.get(key) not in (None, ""):
        return raw.get(key), True
    for wrapper in RECORD_WRAPPER_KEYS:
        sub_value = raw.get(wrapper)
        if isinstance(sub_value, dict) and key in sub_value and sub_value.get(key) not in (None, ""):
            return sub_value.get(key), True
    return None, False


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


IMPORT_KEYS = ("import_state", "import_states", "import", "imports", "incremental_import",
               "incremental_imports", "import_meta", "import_status", "import_info",
               "local_import_states", "organizer_import_states", "import_batches", "ingest_states")


def is_import_key(key):
    low = str(key).strip().lower()
    if low in IMPORT_KEYS:
        return True
    return "import" in low and any(word in low for word in ("state", "batch", "log", "meta", "status"))


def query_path_in_import(path):
    if not path:
        return False
    return any(is_import_key(part) for part in re.findall(r"\.([A-Za-z0-9_]+)", str(path)))


def _iter_state_items(value, depth=0):
    """Yield dict items that look like import states carrying a queries list."""
    if depth > 4:
        return
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                if iteration_queries(item) is not None:
                    yield item
                else:
                    for sub in _iter_state_items(item, depth + 1):
                        yield sub
    elif isinstance(value, dict):
        for key in sorted(value.keys()):
            sub = value[key]
            if isinstance(sub, dict) and iteration_queries(sub) is not None:
                item = dict(sub)
                item.setdefault("state_id", str(key))
                yield item
            elif isinstance(sub, list) and sub and all(isinstance(x, dict) and iteration_queries(x) is not None for x in sub):
                for x in sub:
                    yield x
            elif isinstance(sub, (dict, list)) and str(key) not in ITER_QUERY_KEYS:
                for item in _iter_state_items(sub, depth + 1):
                    yield item


def collect_state_iterations(raw):
    """Gather queries stored inside organizer-local import state sections as iterations."""
    if not isinstance(raw, dict):
        return None
    for key in sorted(raw.keys()):
        if not is_import_key(key):
            continue
        section = raw[key]
        if isinstance(section, dict) and iteration_queries(section) is not None:
            items = [section]
        else:
            items = list(_iter_state_items(section))
        iterations = []
        for pos, item in enumerate(items):
            queries = iteration_queries(item)
            if queries is None:
                continue
            sid = str(item.get("state_id") or item.get("iteration_id") or item.get("id")
                      or item.get("label") or item.get("name") or ("S%d" % (pos + 1))).strip()
            enriched = []
            for q in queries:
                if isinstance(q, dict):
                    copy_q = dict(q)
                    copy_q.setdefault("iteration_id", sid)
                    if pos > 0:
                        copy_q.setdefault("phase", "supplement")
                    enriched.append(copy_q)
                else:
                    enriched.append(q)
            iterations.append({"iteration_id": sid, "label": sid, "queries": enriched})
        if iterations:
            return iterations
    return None


QUERY_EXPR_HINTS = ("query", "expression", "query_string", "string", "text", "terms",
                     "search_query", "criteria", "query_text")
QUERY_SOURCE_HINTS = ("source", "database", "db", "source_name", "provider", "platform")
QUERY_FIELD_HINTS = ("fields", "field", "search_fields", "field_scope", "date_from", "date_to",
                     "from_year", "to_year", "year_from", "year_to")


def _looks_like_query_item(item):
    if not isinstance(item, dict):
        return 0
    low = {str(key).strip().lower(): key for key in item.keys()}
    score = 0
    if any(hint in low for hint in QUERY_EXPR_HINTS):
        score += 3
    if any(hint in low for hint in QUERY_SOURCE_HINTS):
        score += 1
    for hint in QUERY_ALIASES["hits"]:
        if hint in low:
            value = item[low[hint]]
            if isinstance(value, (list, dict)):
                score += 3 if value else 1
            else:
                score += 1
            break
    if any(hint in low for hint in QUERY_FIELD_HINTS):
        score += 1
    return score


def _is_iteration_list(value):
    if not isinstance(value, list) or not value:
        return False
    groups = [x for x in value if isinstance(x, dict) and iteration_queries(x) is not None]
    return bool(groups and (len(groups) == len(value) or any(iteration_queries(x) for x in groups)))


def _query_candidate_score(value):
    if not isinstance(value, list) or not value:
        return 0
    groups = [x for x in value if isinstance(x, dict) and iteration_queries(x) is not None]
    if _is_iteration_list(value):
        inner = []
        for group in groups[:10]:
            for q in (iteration_queries(group) or [])[:10]:
                inner.append(_looks_like_query_item(q))
        positive = [score for score in inner if score > 0]
        return 12 + (sorted(positive)[len(positive) // 2] if positive else 0)
    scores = [_looks_like_query_item(x) for x in value[:10] if isinstance(x, dict)]
    positive = [score for score in scores if score > 0]
    if not positive:
        return 0
    positive.sort()
    return 4 + positive[len(positive) // 2]


def _query_alias_rank(path):
    parts = [part for part in re.split(r"[.\[\]]+", str(path or "")) if part]
    name = parts[-1] if parts else ""
    for index, key in enumerate(QUERY_LIST_KEYS):
        if name == key:
            return index
    return len(QUERY_LIST_KEYS)


def _query_list_candidates(obj, out, depth=0, trail="$"):
    """Collect every list stored under a query-list alias with its JSON path and depth."""
    if depth > 4:
        return
    if isinstance(obj, dict):
        for name in QUERY_LIST_KEYS:
            if name in obj and isinstance(obj[name], list):
                out.append((obj[name], trail + "." + name, depth))
        for key in sorted(obj.keys()):
            if key in QUERY_LIST_KEYS:
                continue
            value = obj[key]
            if isinstance(value, (dict, list)):
                _query_list_candidates(value, out, depth + 1, trail + "." + key)
    elif isinstance(obj, list):
        for index, item in enumerate(obj[:20]):
            if isinstance(item, (dict, list)):
                _query_list_candidates(item, out, depth + 1, "%s[%d]" % (trail, index))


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
    candidates = []
    _query_list_candidates(raw, candidates)
    non_empty = [item for item in candidates if item[0]]
    queries_raw = None
    query_path = None
    if non_empty:
        best_key = None
        best_score = None
        for value, path, depth in non_empty:
            score = _query_candidate_score(value)
            in_import = 1 if query_path_in_import(path) else 0
            key = (in_import, -score, depth, _query_alias_rank(path), path)
            if best_key is None or key < best_key:
                best_key = key
                best_score = score
                queries_raw = value
                query_path = path
        if best_score <= 0:
            state_iterations = collect_state_iterations(raw)
            if state_iterations:
                return refs_raw, ref_path, state_iterations, "$.import_states"
            container, cpath = _deep_find_container(raw, QUERY_LIST_KEYS)
            if container is not None:
                coerced = _coerce_records(container, "query_id")
                if coerced and any(isinstance(x, dict) and _looks_like_query_item(x) > 0 for x in coerced[:3]):
                    return refs_raw, ref_path, coerced, cpath
        elif query_path_in_import(query_path):
            state_iterations = collect_state_iterations(raw)
            if state_iterations:
                return refs_raw, ref_path, state_iterations, query_path
    if queries_raw is None:
        state_iterations = collect_state_iterations(raw)
        if state_iterations:
            return refs_raw, ref_path, state_iterations, "$.import_states"
        container, path = _deep_find_container(raw, QUERY_LIST_KEYS)
        if container is not None:
            coerced = _coerce_records(container, "query_id")
            if coerced:
                queries_raw = coerced
                query_path = path
    if queries_raw is None and candidates:
        chosen = sorted(candidates, key=lambda item: (item[2], _query_alias_rank(item[1]), item[1]))[0]
        queries_raw = chosen[0]
        query_path = chosen[1]
    return refs_raw, ref_path, queries_raw, query_path


def _state_hit_payload(item):
    if not isinstance(item, dict):
        return None
    for name in QUERY_ALIASES["hits"]:
        if name in item and item[name] not in (None, [], {}):
            return item[name]
    return None


def _collect_flat_state_hits(node, mapping, depth=0):
    if depth > 4:
        return
    if isinstance(node, list):
        for item in node[:200]:
            _collect_flat_state_hits(item, mapping, depth + 1)
        return
    if not isinstance(node, dict):
        return
    if iteration_queries(node) is not None:
        return
    payload = _state_hit_payload(node)
    if payload is not None:
        qid = str(_pick(node, QUERY_ALIASES["query_id"]) or "").strip()
        if qid and qid not in mapping:
            mapping[qid] = payload
        return
    for key in sorted(node.keys()):
        if str(key) in ITER_QUERY_KEYS:
            continue
        sub = node[key]
        if isinstance(sub, dict) and _state_hit_payload(sub) is not None:
            qid = str(_pick(sub, QUERY_ALIASES["query_id"]) or key).strip()
            if qid and qid not in mapping:
                mapping[qid] = _state_hit_payload(sub)
        elif isinstance(sub, (dict, list)):
            _collect_flat_state_hits(sub, mapping, depth + 1)


def _state_query_hits(raw):
    """Collect hit payloads attached to queries inside organizer-local import states, keyed by query_id."""
    mapping = {}
    iterations = collect_state_iterations(raw)
    for it in iterations or []:
        for q in it.get("queries") or []:
            if not isinstance(q, dict):
                continue
            qid = str(_pick(q, QUERY_ALIASES["query_id"]) or "").strip()
            if not qid or qid in mapping:
                continue
            payload = _state_hit_payload(q)
            if payload is not None:
                mapping[qid] = payload
    if isinstance(raw, dict):
        for key in sorted(raw.keys()):
            if is_import_key(key) and isinstance(raw.get(key), (dict, list)):
                _collect_flat_state_hits(raw[key], mapping)
    return mapping


def _merge_one_query_hits(item, state_hits):
    if not isinstance(item, dict):
        return item, 0
    qid = str(_pick(item, QUERY_ALIASES["query_id"]) or "").strip()
    if not qid or qid not in state_hits:
        return item, 0
    for name in QUERY_ALIASES["hits"]:
        if name in item and item[name] is not None:
            return item, 0
    copy_item = dict(item)
    copy_item["hits"] = state_hits[qid]
    return copy_item, 1


def _merge_state_hits(queries_raw, raw):
    """Fill empty explicit query entries with hit payloads recorded in import states (same query_id)."""
    if not isinstance(queries_raw, list):
        return queries_raw, 0
    state_hits = _state_query_hits(raw)
    if not state_hits:
        return queries_raw, 0
    merged = 0
    out = []
    for item in queries_raw:
        if isinstance(item, dict) and iteration_queries(item) is not None:
            copy_item = dict(item)
            for key in ITER_QUERY_KEYS:
                if isinstance(item.get(key), list):
                    new_list = []
                    for q in item[key]:
                        new_q, added = _merge_one_query_hits(q, state_hits)
                        merged += added
                        new_list.append(new_q)
                    copy_item[key] = new_list
                    break
            out.append(copy_item)
        else:
            new_q, added = _merge_one_query_hits(item, state_hits)
            merged += added
            out.append(new_q)
    return out, merged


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
        title = as_text(_pick_nested(raw, REF_ALIASES["title"]))
        doi_raw = _pick_nested(raw, REF_ALIASES["doi"])
        doi = norm_doi(doi_raw)
        malformed_doi = bool(doi_raw) and not is_valid_doi(doi_raw)
        if malformed_doi:
            warnings.append("reference %s: DOI %r does not match 10.<prefix>/<suffix>; not usable as identifier" % (rid, str(doi_raw)[:80]))
            doi = None
        pmid = norm_pmid(_pick_nested(raw, REF_ALIASES["pmid"]))
        arxiv = norm_arxiv(_pick_nested(raw, REF_ALIASES["arxiv"]))
        authors = parse_authors(_pick_nested(raw, REF_ALIASES["authors"]))
        year = extract_year(raw, REF_ALIASES["year"])
        status_raw = str(_pick_nested(raw, REF_ALIASES["status"]) or "included").strip().lower()
        status = EXCLUDED_STATUS.get(status_raw, status_raw)
        duplicate_of = _pick(raw, REF_ALIASES["duplicate_of"])
        status_flag = None
        retracted_raw, has_retracted = _raw_flag(raw, "retracted")
        if has_retracted and flag_value(retracted_raw) is True and status == "included":
            status = "retracted"
            status_flag = "retracted"
        if duplicate_of is not None and str(duplicate_of).strip():
            status = "duplicate"
            duplicate_of = str(duplicate_of).strip()
        elif status not in VALID_STATUS:
            warnings.append("reference %s: unknown status %r treated as included" % (rid, status_raw))
            status = "included"
        if status == "included" and isinstance(raw, dict):
            for flag_key in ("fulltext_available", "has_fulltext", "fulltext", "full_text",
                             "retained", "available", "accessible", "in_corpus"):
                raw_flag, has_flag = _raw_flag(raw, flag_key)
                if not has_flag:
                    continue
                flag = flag_value(raw_flag)
                if flag is False:
                    status = "no_fulltext"
                    status_flag = flag_key
                    break
                if flag is True:
                    break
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
        for item in as_list(_pick_nested(raw, REF_ALIASES["indexed_in"])):
            name = str(item).strip().lower()
            if name and name not in indexed_in:
                indexed_in.append(name)
        keywords = " ".join(as_text(k) for k in as_list(_pick_nested(raw, REF_ALIASES["keywords"])))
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
            "status_flag": status_flag,
            "duplicate_of": duplicate_of,
            "duplicate_reason": duplicate_reason,
            "indexed_in": indexed_in,
            "id_conflict": bool(_pick(raw, REF_ALIASES["id_conflict"])),
            "include_reason": str(_pick_nested(raw, REF_ALIASES["include_reason"]) or ""),
            "notes": str(_pick(raw, REF_ALIASES["notes"]) or ""),
            "fields_text": {
                "title": title,
                "abstract": as_text(_pick_nested(raw, REF_ALIASES["abstract"])),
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
        "doi": norm_doi(_pick_nested(raw, HIT_ALIASES["doi"])),
        "pmid": norm_pmid(_pick_nested(raw, HIT_ALIASES["pmid"])),
        "arxiv": norm_arxiv(_pick_nested(raw, HIT_ALIASES["arxiv"])),
        "title": as_text(_pick_nested(raw, HIT_ALIASES["title"])),
        "authors": parse_authors(_pick_nested(raw, HIT_ALIASES["authors"])),
        "year": extract_year(raw, HIT_ALIASES["year"]),
        "source": str(_pick_nested(raw, HIT_ALIASES["source"]) or "").strip().lower(),
    }


RECORD_MARKERS = ("title", "titles", "DOI", "doi", "pmid", "PMID", "arxiv", "arxiv_id", "authorString",
                  "article-title", "dc:title", "prism:doi", "uid")
ENVELOPE_KEYS = ("items", "records", "results", "result", "works", "data", "hits", "docs", "documents", "retrieved", "entries", "messages", "list")
WRAPPER_SIBLING_CONTAINER_KEYS = ("records", "items", "results", "hits", "queries", "documents",
                                  "entries", "works", "messages", "data")


def _is_record_object(value):
    # True for a record dict, including one wrapped in metadata/bib/record/csl style objects.
    if not isinstance(value, dict):
        return False
    markers = any(key in value for key in RECORD_MARKERS)
    has_container = any(key in value for key in WRAPPER_SIBLING_CONTAINER_KEYS)
    if markers:
        if has_container and not any(key in value for key in ("DOI", "doi", "pmid", "PMID", "arxiv", "arxiv_id", "prism:doi")):
            return False
        return True
    if has_container:
        return False
    for key in RECORD_WRAPPER_KEYS:
        sub_value = value.get(key)
        if isinstance(sub_value, dict) and any(marker in sub_value for marker in RECORD_MARKERS):
            return True
    return False


def extract_records(value, depth=0, out=None):
    """Collect every record object from raw API responses, import states or envelopes."""
    if out is None:
        out = []
    if isinstance(value, dict):
        if _is_record_object(value):
            out.append(value)
            return out
        if depth >= 5:
            return out
        for key in sorted(value.keys()):
            if isinstance(value.get(key), (dict, list)):
                extract_records(value[key], depth + 1, out)
    elif isinstance(value, list) and depth < 5:
        for item in value:
            if isinstance(item, dict) and _is_record_object(item):
                out.append(item)
            elif isinstance(item, (dict, list)):
                extract_records(item, depth + 1, out)
    return out


def flatten_hits(value):
    """Normalize a hits list or raw API response into a flat hit list."""
    if isinstance(value, list):
        out = []
        for item in value:
            if isinstance(item, dict) and _is_record_object(item):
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
        if _is_record_object(value):
            return [value]
        return extract_records(value)
    return []


SOURCE_FAIL_VALUES = ("error", "failed", "failure", "timeout", "timed_out", "timedout", "unavailable",
                      "denied", "forbidden", "unauthorized", "rate_limited", "throttled", "exception",
                      "server_error", "client_error", "bad_request", "invalid", "expired", "aborted")
SOURCE_OK_VALUES = ("ok", "okay", "success", "succeeded", "successful", "completed", "complete",
                    "done", "zero_results", "empty", "passed", "valid")
SOURCE_ERROR_HINTS = ("timeout", "timed out", "timed_out", "deadline", "rate limit", "rate_limit",
                      "too many requests", "throttl", "quota", "connection reset", "connectionerror",
                      "connection refused", "unavailable", "overloaded", "permission denied",
                      "access denied", "not authorized", "unauthorized", "forbidden", "interrupted")
SOURCE_ERROR_VALUE_KEYS = ("error", "errors", "error_message", "err", "failure", "failed", "exception", "fault")
SOURCE_STATUS_KEYS = ("status", "source_status", "response_status", "outcome", "state")


def _source_error_text(value):
    if value is None or value in ("", [], {}):
        return ""
    if value is True:
        return "reported error"
    if value is False:
        return ""
    if isinstance(value, dict):
        for key in ("message", "msg", "detail", "error", "errors", "reason", "code", "type", "status"):
            if key in value:
                text = _source_error_text(value[key])
                if text:
                    return text
        return ""
    if isinstance(value, (list, tuple)):
        for item in value[:3]:
            text = _source_error_text(item)
            if text:
                return text
        return ""
    return str(value).strip()[:160]


def _status_error_label(value):
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip().lower()
    if not text:
        return None
    if text in SOURCE_FAIL_VALUES:
        return str(value).strip()
    if text in SOURCE_OK_VALUES:
        return None
    if re.fullmatch(r"[45]\d\d", text):
        return "HTTP " + text
    if re.fullmatch(r"[1-3]\d\d", text):
        return None
    if any(hint in text for hint in SOURCE_ERROR_HINTS):
        return str(value).strip()
    return None


def _detect_error_mapping(mapping):
    if not isinstance(mapping, dict):
        return None
    for key in SOURCE_ERROR_VALUE_KEYS:
        value = mapping.get(key)
        if value not in (None, "", [], {}, False):
            if value is True:
                return "%s=True" % key
            text = _source_error_text(value)
            if text:
                return text
    for key in ("ok", "success"):
        if mapping.get(key) is False:
            for other in ("status", "error", "error_message", "message", "reason"):
                if other in mapping:
                    text = _status_error_label(mapping.get(other)) or _source_error_text(mapping.get(other))
                    if text:
                        return text
            return "%s=False" % key
    for key in SOURCE_STATUS_KEYS:
        if key in mapping:
            label = _status_error_label(mapping.get(key))
            if label:
                if label.lower() in ("error", "failed", "failure", "exception", "aborted"):
                    for other in ("message", "msg", "detail", "error", "error_message", "reason"):
                        if other in mapping:
                            detail = _source_error_text(mapping.get(other))
                            if detail:
                                return "%s: %s" % (label, detail)
                return label
    for key in ("http_status", "http_status_code", "status_code"):
        value = mapping.get(key)
        if isinstance(value, bool) or value is None:
            continue
        text = str(value).strip()
        if re.fullmatch(r"[45]\d\d", text):
            return "HTTP " + text
    return None


def detect_source_error(raw_query, hits_raw):
    """Detect an explicit source failure (timeout/rate limit/permission/HTTP error) reported in the input."""
    label = _detect_error_mapping(raw_query)
    if label:
        return label[:160]
    if isinstance(hits_raw, dict):
        label = _detect_error_mapping(hits_raw)
        if label:
            return label[:160]
    return None


def normalize_query(raw, iteration_id, warnings, counter):
    if not isinstance(raw, dict):
        raise InputError("query entry must be an object, got %s" % type(raw).__name__)
    counter[0] += 1
    qid = str(_pick(raw, QUERY_ALIASES["query_id"]) or ("Q%02d" % counter[0])).strip()
    source = str(_pick_nested(raw, QUERY_ALIASES["source"], QUERY_WRAPPER_KEYS) or "unknown").strip().lower()
    expr = _pick_nested(raw, QUERY_ALIASES["expression"], QUERY_WRAPPER_KEYS)
    if isinstance(expr, (list, tuple)):
        expr = " AND ".join(str(item) for item in expr)
    expr = "" if expr is None else str(expr).strip()
    ast = None
    error = None
    try:
        ast = parse_query(expr)
    except QueryError as exc:
        error = str(exc)
    fields_raw = _pick_nested(raw, QUERY_ALIASES["fields"], QUERY_WRAPPER_KEYS)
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
    date_from = norm_year(_pick_nested(raw, QUERY_ALIASES["date_from"], QUERY_WRAPPER_KEYS))
    date_to = norm_year(_pick_nested(raw, QUERY_ALIASES["date_to"], QUERY_WRAPPER_KEYS))
    if date_from is not None and date_to is not None and date_from > date_to:
        warnings.append("query %s: date_from %d is after date_to %d" % (qid, date_from, date_to))
    hits_key = None
    for name in QUERY_ALIASES["hits"]:
        if name in raw:
            hits_key = name
            break
    hits_raw = raw.get(hits_key) if hits_key is not None else None
    source_error = detect_source_error(raw, hits_raw)
    hits = []
    if hits_key is None or hits_raw is None:
        if source_error is None:
            warnings.append("query %s: no hits list; treated as zero returned records" % qid)
    else:
        if isinstance(hits_raw, (list, dict)):
            for item in flatten_hits(hits_raw):
                hits.append(normalize_hit(item, warnings, qid))
        elif source_error is None:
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
        "source_error": source_error,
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
    if _is_iteration_list(raw_queries):
        emitted = 0
        for index, item in enumerate(raw_queries):
            if not isinstance(item, dict) or iteration_queries(item) is None:
                warnings.append("iteration list entry %d has no queries list; skipped" % (index + 1))
                continue
            iid = str(item.get("iteration_id") or item.get("id") or item.get("round") or item.get("iteration") or ("I%d" % (emitted + 1))).strip()
            phase = "initial" if emitted == 0 else "supplement"
            label = str(item.get("label") or item.get("phase") or item.get("name") or phase)
            queries = [normalize_query(q, iid, warnings, counter) for q in iteration_queries(item)]
            iterations.append({"iteration_id": iid, "label": label, "phase": phase, "queries": queries})
            emitted += 1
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
        term_values = []
        for key in ("terms", "synonyms", "variants", "forms", "aliases", "expressions",
                    "term_list", "surface_forms", "term"):
            if key in item:
                term_values.extend(as_list(item.get(key)))
        for term in term_values:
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
    queries_raw, merged_state_hits = _merge_state_hits(queries_raw, raw)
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
    scan = raw.get("input_scan") if isinstance(raw.get("input_scan"), dict) else None
    if scan is None:
        scan = {"scanned": [], "skipped": [],
                "note": "input_scan not provided; run through the coverage.py CLI to scan sibling material files"}
    return {
        "case_id": case_id,
        "research_question": question,
        "refs": refs,
        "iterations": iterations,
        "concepts": concepts,
        "warnings": warnings,
        "paths": {"reference_list": ref_path, "query_list": query_path},
        "sections": section_inventory(raw),
        "graph": summarize_reference_graph(raw, ref_path),
        "workflows": collect_workflows(raw),
        "import_state": summarize_import_state(raw),
        "quality": extract_quality_review(raw),
        "input_scan": scan,
        "state_hits_merged": merged_state_hits,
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
        return "compound_or_unclear", {"note": "没有可回放的初始查询（表达式非法或来源报错），无法归因"}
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


GRAPH_KEY_RE = re.compile(r"(reference.?graph|citation.?graph|ref.?graph|reference.?network|ref.?network|^graph$)", re.I)
WORKFLOW_KEY_RE = re.compile(r"(workflow|quality|review|adjudicat|audit|spot.?check|manual.?check|rubric|protocol|quality.?control|复核|抽检|质控)", re.I)
RESPONSE_KEY_RE = re.compile(r"(crossref|europepmc|europe.?pmc|pubmed|openalex|publisher|response|raw.?records|search.?results|retrieval)", re.I)
META_SECTION_KEYS = ("case_id", "caseId", "research_question", "question", "topic", "output_contract", "note", "notes")


def _serialized_chars(value):
    try:
        return len(json.dumps(value, ensure_ascii=False))
    except (TypeError, ValueError):
        return len(str(value))


def classify_section_key(key):
    text = str(key)
    if text == "input_scan":
        return "scan_meta"
    if text in META_SECTION_KEYS:
        return "meta"
    if GRAPH_KEY_RE.search(text):
        return "reference_graph"
    if is_import_key(text):
        return "import_state"
    if text in REF_LIST_KEYS:
        return "reference_list"
    if text in QUERY_LIST_KEYS:
        return "query_list"
    if text in CONCEPT_KEYS:
        return "concept_list"
    if WORKFLOW_KEY_RE.search(text):
        return "workflow_or_quality"
    if RESPONSE_KEY_RE.search(text):
        return "api_response"
    return "other"


def section_inventory(raw):
    rows = []
    if not isinstance(raw, dict):
        return rows
    for key in sorted(raw.keys()):
        value = raw[key]
        row = {"key": str(key), "type": type(value).__name__, "chars": _serialized_chars(value),
               "role": classify_section_key(key)}
        if isinstance(value, dict):
            row["keys"] = sorted(str(k) for k in value.keys())[:12]
        elif isinstance(value, list):
            row["length"] = len(value)
        rows.append(row)
    if len(rows) > 60:
        rows = rows[:60] + [{"key": "(truncated)", "type": "n/a", "chars": 0, "role": "other"}]
    return rows


def _top_key_of_path(path):
    if not path:
        return None
    match = re.match(r"^\$\.([^.\[\]]+)", str(path))
    return match.group(1) if match else None


def _node_sample(item, index):
    if not isinstance(item, dict):
        return {"id": "node-%d" % (index + 1), "title": as_text(item)[:90], "year": None}
    rid = None
    for key in ("ref_id", "id", "node_id", "key", "record_id", "paper_id"):
        value = item.get(key)
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
            rid = str(value).strip()
            break
    title = as_text(_pick_nested(
        item, ("title", "titles", "name", "label", "original-title", "article-title", "dc:title")))
    year = extract_year(item, ("year", "pub_year", "publication_year", "published", "issued", "date"))
    out = {"id": rid or ("node-%d" % (index + 1)), "title": title[:90], "year": year}
    for key in ("degree", "in_degree", "out_degree", "retained"):
        if key in item and isinstance(item.get(key), (bool, int, float)):
            out[key] = item[key]
    return out


def _edge_sample(item, index):
    if not isinstance(item, dict):
        return {"from": as_text(item)[:40], "to": "", "relation": ""}
    source = target = relation = ""
    for key in ("source", "from", "src", "citing", "parent", "start"):
        if key in item and isinstance(item[key], (str, int)) and not isinstance(item[key], bool):
            source = str(item[key])[:60]
            break
    for key in ("target", "to", "dst", "cited", "child", "end"):
        if key in item and isinstance(item[key], (str, int)) and not isinstance(item[key], bool):
            target = str(item[key])[:60]
            break
    for key in ("type", "relation", "rel", "label", "kind"):
        if key in item and isinstance(item[key], str):
            relation = item[key][:40]
            break
    return {"from": source, "to": target, "relation": relation}


def _graph_parts(value):
    nodes = []
    edges = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict) and any(k in item for k in ("source", "from", "src", "target", "to", "dst")):
                edges.append(item)
            else:
                nodes.append(item)
    elif isinstance(value, dict):
        for key in sorted(value.keys()):
            sub = value[key]
            low = str(key).lower()
            if not isinstance(sub, list):
                continue
            if any(word in low for word in ("edge", "link", "relation", "citation", "connection", "arc")):
                edges.extend(sub)
            elif any(word in low for word in ("node", "vertex", "record", "reference", "paper", "item", "retained", "document")):
                nodes.extend(sub)
        if not nodes and not edges and value and all(isinstance(v, dict) for v in value.values()):
            for key in sorted(value.keys()):
                item = dict(value[key])
                item.setdefault("id", str(key))
                nodes.append(item)
    return nodes, edges


def summarize_reference_graph(raw, ref_path):
    sections = []
    if isinstance(raw, dict):
        for key in sorted(raw.keys()):
            if GRAPH_KEY_RE.search(str(key)):
                sections.append(str(key))
    nodes = []
    edges = []
    for key in sections:
        part_nodes, part_edges = _graph_parts(raw.get(key))
        nodes.extend(part_nodes)
        edges.extend(part_edges)
    top_key = _top_key_of_path(ref_path)
    used_as_list = bool(top_key and GRAPH_KEY_RE.search(top_key))
    found = bool(sections) or used_as_list
    return {
        "found": found,
        "sections": sections,
        "nodes": len(nodes) if found else 0,
        "edges": len(edges) if found else 0,
        "node_sample": [_node_sample(item, idx) for idx, item in enumerate(nodes[:5])],
        "edge_sample": [_edge_sample(item, idx) for idx, item in enumerate(edges[:8])],
        "used_as_reference_list": used_as_list,
        "applied": False,
        "note": ("参考关系图仅做结构摘要与回显，不参与覆盖率分母，也不据此声明引用关系或全文状态"
                 if found else "输入未包含参考关系图（引用图）数据"),
    }


def collect_workflows(raw):
    sections = []
    if isinstance(raw, dict):
        for key in sorted(raw.keys()):
            text = str(key)
            if text in META_SECTION_KEYS or text in REF_LIST_KEYS or text in QUERY_LIST_KEYS or text in CONCEPT_KEYS:
                continue
            if is_import_key(text) or GRAPH_KEY_RE.search(text) or not WORKFLOW_KEY_RE.search(text):
                continue
            value = raw[key]
            item = {"section": text, "type": type(value).__name__, "chars": _serialized_chars(value),
                    "executed": False}
            if isinstance(value, dict):
                item["keys"] = sorted(str(k) for k in value.keys())[:12]
                for flag_key in ("executed", "ran", "run", "completed", "status"):
                    if flag_key in value and isinstance(value[flag_key], (bool, str)):
                        item["declared_" + flag_key] = value[flag_key]
                for step_key in ("steps", "workflow", "stages", "tasks"):
                    if isinstance(value.get(step_key), list):
                        item["step_count"] = len(value[step_key])
                        break
            elif isinstance(value, list):
                item["length"] = len(value)
            sections.append(item)
    return {
        "found": bool(sections),
        "executed": False,
        "sections": sections,
        "note": "工作流/质控/复核材料仅按输入回显（executed=false），本技能不自动执行任何外部步骤",
    }


def _state_brief(section, sid, value, order):
    brief = {"section": section, "state_id": sid, "order": order}
    if isinstance(value, dict):
        brief["keys"] = sorted(str(k) for k in value.keys())[:12]
        queries = iteration_queries(value)
        brief["query_count"] = len(queries) if queries is not None else 0
        brief["record_count"] = len(extract_records(value))
        for flag_key in ("stage", "batch", "scope", "mode", "source", "imported_at"):
            if flag_key in value and isinstance(value[flag_key], (str, int, float)):
                brief[flag_key] = str(value[flag_key])[:60]
    elif isinstance(value, list):
        brief["length"] = len(value)
        brief["record_count"] = len(extract_records(value))
        brief["query_count"] = 0
    return brief


def summarize_import_state(raw):
    keys = sorted(str(k) for k in raw.keys() if is_import_key(k)) if isinstance(raw, dict) else []
    if not keys:
        return {
            "present": False,
            "scope": "provided_exports_only",
            "sections": [],
            "states": [],
            "note": "输入未包含组织方本地增量导入状态；结论仅基于已提供导出，不外推到远程库实时或全局覆盖",
        }
    states = []
    for key in keys:
        value = raw.get(key)
        if isinstance(value, list):
            for pos, item in enumerate(value[:20]):
                sid = ""
                if isinstance(item, dict):
                    sid = str(item.get("state_id") or item.get("id") or item.get("name") or item.get("stage") or "")
                states.append(_state_brief(key, sid or ("S%d" % (pos + 1)), item, pos))
        elif isinstance(value, dict):
            if iteration_queries(value) is not None or any(k in value for k in ("records", "items", "hits")):
                sid = str(value.get("state_id") or value.get("id") or value.get("name") or key)
                states.append(_state_brief(key, sid, value, 0))
            else:
                pos = 0
                for sub_key in sorted(value.keys()):
                    sub = value[sub_key]
                    if not isinstance(sub, (dict, list)):
                        continue
                    if isinstance(sub, dict):
                        sid = str(sub.get("state_id") or sub.get("id") or sub_key)
                    else:
                        sid = str(sub_key)
                    states.append(_state_brief(key, sid, sub, pos))
                    pos += 1
    return {
        "present": True,
        "scope": "organizer_local_incremental",
        "sections": keys,
        "states": states[:20],
        "note": "增量导入状态为组织方本地范围（organizer_local_incremental）；只逐条重放输入中已提供的状态与记录，不代表远程库实时或全局覆盖",
    }


QUALITY_ROW_ID_KEYS = ("ref_id", "record_id", "paper_id", "item_id", "candidate_id",
                        "reference_id", "ref", "id", "key", "label")
HIT_DECISION_KEYS = ("human_hit_status", "final_hit_status", "adjudicated_hit_status", "hit_status",
                     "adjudicated_status", "human_status", "review_status", "human_decision",
                     "review_decision", "adjudication", "decision", "verdict", "outcome",
                     "judgment", "judgement", "conclusion", "label", "status", "result", "call")
HIT_BOOL_KEYS = ("hit", "is_hit", "human_hit", "relevant", "included", "correct_hit", "matched")
AGREE_KEYS = ("agrees_with_auto", "agrees", "agree", "is_correct", "correct", "consistent")
HIT_TOKENS = {"hit", "hits", "yes", "y", "true", "1", "命中", "是", "计入", "保留", "include", "included"}
MISS_TOKENS = {"miss", "missed", "misses", "no", "n", "false", "0", "未命中", "否", "不计入", "排除"}
REVIEW_TOKENS = {"needs_review", "review", "pending", "uncertain", "unclear", "maybe", "suspected",
                 "待复核", "待人工", "待裁决", "人工复核"}
EXCLUDED_TOKENS = {"excluded", "exclude", "not_eligible", "not_included", "不在分母"}


def _decision_from_text(value):
    if value is None or isinstance(value, (bool, dict, list)):
        return None
    text = re.sub(r"[\s\-]+", "_", str(value).strip().lower())
    if not text:
        return None
    if text in HIT_TOKENS:
        return "hit"
    if text in MISS_TOKENS:
        return "miss"
    if text in REVIEW_TOKENS:
        return "needs_review"
    if text in EXCLUDED_TOKENS:
        return "excluded"
    if text.startswith(("not_hit", "not_matched", "not_a_hit", "not_a_match", "no_hit", "no_match",
                        "unmatched", "non_hit", "irrelevant", "reject", "miss")) or text.endswith(("_miss", "_missed")):
        return "miss"
    if text.startswith(("hit", "matched", "match", "confirm", "accept", "retain")) or text.endswith(("_hit", "_matched")):
        return "hit"
    if "review" in text or "uncertain" in text or "pending" in text:
        return "needs_review"
    return None


def _agree_from_value(value):
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = re.sub(r"[\s\-]+", "_", str(value).strip().lower())
    if text in ("true", "yes", "y", "1", "agree", "agreed", "consistent", "correct", "match", "一致", "相符"):
        return True
    if text in ("false", "no", "n", "0", "disagree", "disagreed", "inconsistent", "incorrect", "mismatch", "不一致", "不符"):
        return False
    return None


def _row_id_from(node):
    for key in QUALITY_ROW_ID_KEYS:
        if key in node:
            value = node[key]
            if isinstance(value, (str, int)) and not isinstance(value, bool):
                text = str(value).strip()
                if text:
                    return text
    return None


def _row_decision(node):
    for key in HIT_DECISION_KEYS:
        if key in node and node[key] not in (None, "") and not isinstance(node[key], (dict, list)):
            decision = _decision_from_text(node[key])
            if decision:
                return decision
    for key in HIT_BOOL_KEYS:
        if key in node and node[key] not in (None, ""):
            value = node[key]
            if isinstance(value, bool):
                return "hit" if value else "miss"
            decision = _decision_from_text(value)
            if decision:
                return decision
    return None


def _row_agree(node):
    for key in AGREE_KEYS:
        if key in node and node[key] not in (None, ""):
            flag = _agree_from_value(node[key])
            if flag is not None:
                return flag
    return None


def collect_quality_rows(section, node, out, depth=0):
    if depth > 6 or len(out) >= 300:
        return
    if isinstance(node, list):
        for item in node:
            collect_quality_rows(section, item, out, depth + 1)
        return
    if not isinstance(node, dict):
        return
    rid = _row_id_from(node)
    decision = _row_decision(node)
    agree = _row_agree(node)
    if rid is not None and (decision is not None or agree is not None):
        out.append({"ref_id": rid, "human_status": decision, "agree_flag": agree, "section": section})
        return
    values = list(node.values())
    if rid is None and values and all(isinstance(v, dict) for v in values):
        keys_ok = all(re.fullmatch(r"[A-Za-z0-9_.:\-]{1,32}", str(k)) for k in node.keys())
        if keys_ok and any((_row_decision(v) is not None or _row_agree(v) is not None) for v in values):
            for key in sorted(node.keys()):
                sub = node[key]
                sub_decision = _row_decision(sub)
                sub_agree = _row_agree(sub)
                if sub_decision is not None or sub_agree is not None:
                    out.append({"ref_id": str(key), "human_status": sub_decision,
                                "agree_flag": sub_agree, "section": section})
            return
    for key in sorted(node.keys()):
        value = node[key]
        if isinstance(value, (dict, list)):
            collect_quality_rows(section, value, out, depth + 1)


QUALITY_SECTION_HINTS = ("quality", "review", "adjudicat", "audit", "spot check", "spot_check",
                         "spot-check", "manual check", "manual_check", "rubric", "protocol",
                         "quality_control", "复核", "抽检", "质控")


def _is_quality_like_key(key):
    text = str(key or "")
    low = text.strip().lower()
    if not WORKFLOW_KEY_RE.search(text):
        return False
    if "workflow" in low and not any(hint in low for hint in QUALITY_SECTION_HINTS):
        return False
    return True


def _collect_nested_quality(prefix, value, sections, rows, depth=0):
    if depth > 4:
        return
    if isinstance(value, dict):
        for key in sorted(value.keys()):
            text = str(key)
            if _is_quality_like_key(text):
                label = prefix + "." + text
                if label not in sections:
                    sections.append(label)
                collect_quality_rows(label, value[key], rows)
            else:
                _collect_nested_quality(prefix + "." + text, value[key], sections, rows, depth + 1)
    elif isinstance(value, list):
        for item in value[:20]:
            if isinstance(item, dict):
                marker = item.get("key") or item.get("name") or item.get("section") or ""
                if _is_quality_like_key(marker):
                    label = prefix + "." + str(marker)
                    if label not in sections:
                        sections.append(label)
                    collect_quality_rows(label, item, rows)
                else:
                    _collect_nested_quality(prefix, item, sections, rows, depth + 1)
            elif isinstance(item, list):
                _collect_nested_quality(prefix, item, sections, rows, depth + 1)


def extract_quality_review(raw):
    rows = []
    sections = []
    if isinstance(raw, dict):
        for key in sorted(raw.keys()):
            text = str(key)
            if text in META_SECTION_KEYS or text in REF_LIST_KEYS or text in QUERY_LIST_KEYS or text in CONCEPT_KEYS:
                continue
            if not WORKFLOW_KEY_RE.search(text) or is_import_key(text) or GRAPH_KEY_RE.search(text):
                continue
            if _is_quality_like_key(text):
                if text not in sections:
                    sections.append(text)
                collect_quality_rows(text, raw[key], rows)
            else:
                _collect_nested_quality(text, raw[key], sections, rows)
    deduped = {}
    for row in rows:
        deduped[(row["section"], row["ref_id"])] = row
    ordered = [deduped[key] for key in sorted(deduped.keys())]
    return {"sections": sections, "rows": ordered[:300]}


def evaluate_quality_review(quality, report):
    rows = (quality or {}).get("rows") or []
    sections = (quality or {}).get("sections") or []
    report = report or {}
    auto = {}
    eligible_ids = []
    for row in report.get("references") or []:
        rid = row.get("ref_id")
        if row.get("role") != "eligible":
            auto[rid] = "excluded"
            continue
        eligible_ids.append(rid)
        if row.get("hit_status") in ("matched_identifier", "matched_fuzzy"):
            auto[rid] = "hit"
        elif row.get("hit_status") == "needs_review":
            auto[rid] = "needs_review"
        else:
            auto[rid] = "miss"
    agreed = disagreed = undecided = pending_resolved = 0
    adjudications = []
    disagreements = []
    unmatched = set()
    adjudicated_hits = {rid for rid in eligible_ids if auto.get(rid) == "hit"}
    for row in rows:
        rid = row["ref_id"]
        human = row.get("human_status")
        agree_flag = row.get("agree_flag")
        if rid not in auto:
            if human is not None or agree_flag is not None:
                unmatched.add(rid)
            continue
        auto_status = auto[rid]
        if human is not None:
            if auto_status == "hit":
                verdict = "agree" if human == "hit" else "disagree"
            elif auto_status == "miss":
                verdict = "agree" if human == "miss" else ("disagree" if human in ("hit", "excluded") else "undecided")
            elif auto_status == "needs_review":
                verdict = "agree" if human == "needs_review" else ("pending_resolved" if human in ("hit", "miss", "excluded") else "undecided")
            else:
                verdict = "agree" if human == "excluded" else "undecided"
        elif agree_flag is not None:
            verdict = "agree" if agree_flag else "disagree"
        else:
            verdict = "undecided"
        if verdict == "agree":
            agreed += 1
        elif verdict == "disagree":
            disagreed += 1
        elif verdict == "pending_resolved":
            pending_resolved += 1
        else:
            undecided += 1
        if verdict in ("agree", "disagree", "pending_resolved"):
            adjudications.append({"ref_id": rid, "section": row["section"], "auto_status": auto_status,
                                  "human_status": human, "verdict": verdict, "agree_flag": agree_flag})
            if verdict == "disagree":
                disagreements.append({"ref_id": rid, "auto_status": auto_status,
                                      "human_status": human if human is not None else ("agree" if agree_flag else "disagree"),
                                      "section": row["section"]})
            if rid in eligible_ids and human in ("hit", "miss", "excluded"):
                if human == "hit" and auto_status in ("hit", "miss", "needs_review"):
                    adjudicated_hits.add(rid)
                elif human in ("miss", "excluded"):
                    adjudicated_hits.discard(rid)
    judged = agreed + disagreed
    agreement_rate = round(agreed / judged, 4) if judged else None
    eligible_n = len(eligible_ids)
    coverage_adjudicated = None
    if eligible_n and (judged or pending_resolved):
        coverage_adjudicated = round(len(adjudicated_hits) / eligible_n, 4)
    base_cov = (report.get("coverage") or {}).get("coverage")
    delta = None
    if coverage_adjudicated is not None and base_cov is not None:
        delta = round(coverage_adjudicated - base_cov, 4)
    return {
        "found": bool(sections),
        "sections": list(sections),
        "adjudication_count": len(adjudications),
        "agreed": agreed,
        "disagreed": disagreed,
        "undecided": undecided,
        "pending_resolved": pending_resolved,
        "agreement_rate": agreement_rate,
        "adjudications": adjudications[:60],
        "disagreements": disagreements[:30],
        "unmatched_ids": sorted(unmatched)[:20],
        "coverage_adjudicated": coverage_adjudicated,
        "coverage_adjudicated_delta": delta,
        "note": "人工裁决仅用于一致性核对与 coverage_adjudicated；不改写自动覆盖率 coverage",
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
            if q.get("source_error"):
                errors.append({
                    "query_id": q["query_id"], "iteration_id": it["iteration_id"],
                    "type": "source_error", "source": q["source"], "error": q["source_error"],
                })
            else:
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
                "date_from": q["date_from"], "date_to": q["date_to"],
                "status": "source_error" if q.get("source_error") else "ok",
                "hits_total": len(q["hits"]), "new_record_count": q_new_records,
                "new_refs_resolved": q_new_refs, "mapped_refs": q_mapped,
                "redundant_signature_of": redundant_of,
            }
            if q.get("source_error"):
                report["source_error"] = q["source_error"]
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
    initial_ok = [q for it in iterations if it["phase"] == "initial" for q in it["queries"]
                  if q["ast"] is not None and not (q.get("source_error") and not q["hits"])]
    all_ok = [q for it in iterations for q in it["queries"]
              if q["ast"] is not None and not (q.get("source_error") and not q["hits"])]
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
        elif supplement_rounds[-1].get("queries_ok", 0) == 0:
            stop = {"decision": "continue", "iteration_id": supplement_rounds[-1]["iteration_id"],
                    "reason": "最后一轮补检没有成功执行的查询（表达式非法或来源报错），不能判定为空转；"
                              "仍有 %d 条残余遗漏，建议修正后重试或改用其他来源" % len(residual),
                    "residual_misses": len(residual)}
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
    report = {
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
                 "duplicate_reason": r["duplicate_reason"], "derived_from_flag": r.get("status_flag"),
                 "title": r["title"], "year": r["year"]}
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
        "input_sections": case.get("sections") or [],
        "input_scan": case.get("input_scan") or {"scanned": [], "skipped": [], "note": ""},
        "reference_graph": case.get("graph") or summarize_reference_graph({}, None),
        "workflows": case.get("workflows") or collect_workflows({}),
        "import_state": case.get("import_state") or summarize_import_state({}),
        "quality_review": {},
    }
    report["quality_review"] = evaluate_quality_review(case.get("quality") or [], report)
    return report
import json

RESULT_SCHEMA = "search-coverage-result/1.0"
CONTRACT_FIELD_ALIASES = {
    "change_records": "change_log",
    "changelog": "change_log",
    "change_history": "change_log",
    "changes": "change_log",
    "uncertainty": "uncertainties",
    "evidence_records": "evidence",
    "evidence_log": "evidence",
    "query_log": "queries",
    "queries_log": "queries",
    "search_log": "queries",
    "queries_executed": "queries",
    "query_records": "queries",
    "reference_set": "references",
    "reference_records": "references",
    "reference_list": "references",
    "reference_status": "references",
    "per_reference": "references",
    "hit_matrix": "references",
    "reference_rows": "references",
    "candidate_records": "extra_candidates",
    "candidates": "extra_candidates",
    "quality_checks": "quality_review",
    "quality": "quality_review",
    "review": "quality_review",
    "quality_workflow": "quality_review",
    "human_review": "quality_review",
    "adjudication": "quality_review",
    "adjudications": "quality_review",
    "review_log": "quality_review",
    "workflow": "workflows",
    "workflow_echo": "workflows",
    "executed_workflows": "workflows",
    "import": "import_state",
    "import_states": "import_state",
    "import_state_summary": "import_state",
    "incremental_import": "import_state",
    "graph": "reference_graph",
    "citation_graph": "reference_graph",
    "reference_network": "reference_graph",
    "inputs": "input_sections",
    "input_inventory": "input_sections",
    "input_files": "input_sections",
    "method": "rules",
    "methodology": "rules",
    "matching_rules": "rules",
    "baseline_comparison": "baseline",
    "stop_rule": "supplement",
    "stop": "supplement",
    "supplement_rounds": "supplement",
    "miss_classification": "miss_category_counts",
    "classification": "miss_category_counts",
    "misses_by_category": "miss_category_counts",
    "hit_list": "hits",
    "matched_references": "hits",
    "miss_list": "misses",
    "unmatched": "misses",
    "source_details": "sources",
    "diagnostics_log": "diagnostics",
    "result_status": "status",
    "status_reasons": "status_reasons",
}
PRESERVED_SKIP_KEYS = set(REF_LIST_KEYS) | set(QUERY_LIST_KEYS) | set(CONCEPT_KEYS) | {
    "case_id", "caseId", "research_question", "question", "topic", "output_contract", "note", "notes",
    "input_scan",
}
PRESERVED_TOTAL_CHARS = 24000
PRESERVED_SECTION_CHARS = 6000
PRESERVED_MAX_SECTIONS = 12
RESULT_BUDGET_CHARS = 120000
CONTRACT_META_KEYS = ("version", "schema", "description", "notes", "note", "rubric", "instructions",
                      "title", "format", "metadata", "$schema", "type", "name", "kind", "reason")
CONTRACT_NAME_KEYS = ("name", "field", "key", "field_name", "path", "id")
CONTRACT_WRAPPER_KEYS = ("required_fields", "required_output_fields", "output_fields",
                         "output_contract_fields", "fields", "required", "must_include",
                         "must_return", "must_have", "required_outputs", "contract_fields",
                         "schema_fields", "deliverables", "outputs", "items", "expects",
                         "contract", "result", "output", "schema", "artifact", "data", "properties")


def _contract_field_name(item):
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in CONTRACT_NAME_KEYS:
            value = item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def contract_required_fields(contract):
    """Extract required result field names from common output_contract shapes."""
    fields = []
    if isinstance(contract, str):
        text = contract.strip()
        return [text] if text else []
    if isinstance(contract, list):
        for item in contract:
            name = _contract_field_name(item)
            if name and name not in fields:
                fields.append(name)
            if isinstance(item, dict):
                for key in ("fields", "required_fields", "required", "contract", "schema", "items", "properties"):
                    if isinstance(item.get(key), (list, dict)):
                        for nested in contract_required_fields(item[key]):
                            if nested not in fields:
                                fields.append(nested)
                        break
    elif isinstance(contract, dict):
        consumed = False
        for key in CONTRACT_WRAPPER_KEYS:
            if key in contract and isinstance(contract[key], (list, dict)):
                before = len(fields)
                for name in contract_required_fields(contract[key]):
                    if name not in fields:
                        fields.append(name)
                if contract[key] == [] or len(fields) > before:
                    consumed = True
        if not consumed:
            for key in contract:
                text = str(key).strip()
                low = text.lower()
                if not text or low in CONTRACT_META_KEYS or text.startswith("_"):
                    continue
                if text not in fields:
                    fields.append(text)
    return fields


def _normalize_field_name(name):
    return re.sub(r"[^0-9a-z]+", "_", str(name).strip().lower()).strip("_")


def _resolve_contract_field(field, result):
    if field in result:
        return field
    target = CONTRACT_FIELD_ALIASES.get(field) or CONTRACT_FIELD_ALIASES.get(_normalize_field_name(field))
    if target and target in result:
        return target
    normalized = _normalize_field_name(field)
    if normalized in result:
        return normalized
    for key in sorted(result.keys()):
        if _normalize_field_name(key) == normalized:
            return key
    return None


def build_preserved_sections(raw):
    """Keep small unmapped input sections verbatim; stub oversized ones for the result budget."""
    preserved = {}
    stubbed = []
    budget = PRESERVED_TOTAL_CHARS
    if not isinstance(raw, dict):
        return preserved, stubbed
    for key in sorted(raw.keys()):
        if key in PRESERVED_SKIP_KEYS:
            continue
        value = raw[key]
        chars = _serialized_chars(value)
        if chars <= PRESERVED_SECTION_CHARS and budget - chars >= 0 and len(preserved) < PRESERVED_MAX_SECTIONS:
            preserved[key] = value
            budget -= chars
            continue
        reason = "section_too_large_for_result_budget" if chars > PRESERVED_SECTION_CHARS else "preserved_section_budget_exhausted"
        preserved[key] = {
            "omitted": True,
            "reason": reason,
            "serialized_chars": chars,
            "note": "原样内容过大或超出保留预算，未写入 result.json；见 report.json、input_sections 与输入原件",
            "keys": sorted(str(k) for k in value.keys())[:12] if isinstance(value, dict) else [],
            "length": len(value) if isinstance(value, list) else None,
        }
        stubbed.append(str(key))
    return preserved, stubbed


def result_chars(result):
    return _serialized_chars(result)


def _stub_result_section(value, why):
    stub = {"omitted": True, "reason": why, "serialized_chars": _serialized_chars(value)}
    if isinstance(value, dict):
        stub["keys"] = sorted(str(k) for k in value.keys())[:12]
    elif isinstance(value, list):
        stub["length"] = len(value)
    return stub


OUTPUT_CONTRACT_KEYS = ("output_contract", "result_contract", "output_spec", "output_schema")


def _find_output_contract(raw):
    if not isinstance(raw, dict):
        return None
    for key in OUTPUT_CONTRACT_KEYS:
        if raw.get(key) is not None:
            return raw.get(key)
    for meta_key in ("meta", "metadata", "case_meta", "task"):
        sub = raw.get(meta_key)
        if isinstance(sub, dict):
            for key in OUTPUT_CONTRACT_KEYS:
                if sub.get(key) is not None:
                    return sub.get(key)
    return None


def _slim_budget_value(value, max_str=160, depth=2):
    if isinstance(value, str):
        return value if len(value) <= max_str else value[:max_str] + '...'
    if isinstance(value, dict):
        if depth <= 0:
            return {'summary': _serialized_chars(value)}
        return {str(key): _slim_budget_value(value[key], max_str, depth - 1)
                for key in sorted(value.keys(), key=str)[:12]}
    if isinstance(value, list):
        return [_slim_budget_value(item, max_str, depth - 1) for item in value[:6]]
    return value


def _sync_contract_aliases(result, target):
    status = result.get('contract_fields_status')
    if not isinstance(status, dict):
        return
    for item in status.get('mapped') or []:
        if isinstance(item, dict) and item.get('mapped_from') == target and item.get('field') in result:
            result[item['field']] = result.get(target)


def apply_output_budget(result, limit=RESULT_BUDGET_CHARS):
    """Deterministically trim low-value detail so result.json stays within a readable budget."""
    trims = []

    def over():
        return result_chars(result) > limit

    if over():
        extra = result.get("extra_candidates")
        if isinstance(extra, list) and len(extra) > 40:
            result["extra_candidates"] = extra[:40]
            sources = result.get("sources")
            if isinstance(sources, dict) and isinstance(sources.get("extra_candidates"), list):
                sources["extra_candidates"] = sources["extra_candidates"][:40]
            diag = result.get("diagnostics")
            if isinstance(diag, dict) and isinstance(diag.get("extra_candidates"), list):
                diag["extra_candidates"] = diag["extra_candidates"][:40]
            trims.append({"section": "extra_candidates", "action": "keep_first_40", "before": len(extra), "after": 40})
    if over():
        diag = result.get("diagnostics")
        if isinstance(diag, dict):
            for name in ("warnings", "excluded_record_hits", "errors"):
                value = diag.get(name)
                if isinstance(value, list) and len(value) > 60:
                    diag[name] = value[:60]
                    trims.append({"section": "diagnostics." + name, "action": "keep_first_60", "before": len(value), "after": 60})
    if over():
        preserved = result.get("preserved_input_sections")
        if isinstance(preserved, dict):
            for key in sorted(preserved.keys()):
                value = preserved[key]
                if isinstance(value, dict) and value.get("omitted") is True:
                    continue
                before = _serialized_chars(value)
                if before > 1500:
                    preserved[key] = _stub_result_section(value, "output_budget_trimmed")
                    trims.append({"section": "preserved_input_sections." + str(key), "action": "stubbed", "before": before, "after": 0})
    if over():
        evidence = result.get("evidence")
        if isinstance(evidence, dict) and isinstance(evidence.get("query_records"), list):
            before = len(evidence["query_records"])
            evidence["query_records"] = {"omitted": True, "reason": "output_budget_trimmed", "count": before}
            trims.append({"section": "evidence.query_records", "action": "stubbed", "before": before, "after": 0})
    if over():
        misses = result.get("misses")
        if isinstance(misses, list):
            changed = 0
            for miss in misses:
                if isinstance(miss, dict) and isinstance(miss.get("evidence"), dict):
                    evidence = miss["evidence"]
                    slim = {"note": evidence.get("note") or "", "slimmed": True}
                    if _serialized_chars(slim) < _serialized_chars(evidence):
                        miss["evidence"] = slim
                        changed += 1
            if changed:
                trims.append({"section": "misses.evidence", "action": "slimmed", "before": changed, "after": changed})
    if over():
        rows = result.get("references")
        if isinstance(rows, list):
            changed = 0
            for row in rows:
                if isinstance(row, dict) and isinstance(row.get("matched_by"), list) and len(row["matched_by"]) > 3:
                    changed += len(row["matched_by"]) - 3
                    row["matched_by"] = row["matched_by"][:3]
            if changed:
                trims.append({"section": "references.matched_by", "action": "keep_first_3", "before": changed, "after": 0})
    if over():
        evidence = result.get("evidence")
        if isinstance(evidence, dict):
            stubbed = 0
            for name in ("miss_evidence", "query_records"):
                value = evidence.get(name)
                if isinstance(value, list):
                    evidence[name] = {"omitted": True, "reason": "output_budget_trimmed", "count": len(value)}
                    stubbed += 1
            if stubbed:
                trims.append({"section": "evidence", "action": "stub_lists", "before": stubbed, "after": 0})
    if over():
        rows = result.get("references")
        if isinstance(rows, list):
            before_chars = _serialized_chars(rows)
            slim_rows = []
            for row in rows:
                if not isinstance(row, dict):
                    slim_rows.append(row)
                    continue
                slim = {}
                for name in ("ref_id", "role", "exclusion_reason", "hit_status", "year", "doi"):
                    if name in row:
                        slim[name] = row[name]
                if row.get("title") is not None:
                    slim["title"] = str(row.get("title"))[:180]
                matched = row.get("matched_by")
                if isinstance(matched, list) and matched:
                    slim["matched_by"] = matched[:2]
                slim_rows.append(slim)
            after_chars = _serialized_chars(slim_rows)
            if after_chars < before_chars:
                result["references"] = slim_rows
                _sync_contract_aliases(result, "references")
                trims.append({"section": "references", "action": "slim_rows",
                              "before": before_chars, "after": after_chars})
    if over():
        hits = result.get("hits")
        if isinstance(hits, list):
            before_chars = _serialized_chars(hits)
            slim_hits = []
            for row in hits[:300]:
                if isinstance(row, dict):
                    slim_hits.append({key: row.get(key) for key in
                                      ("ref_id", "title", "year", "doi", "hit_status") if key in row})
                else:
                    slim_hits.append(row)
            after_chars = _serialized_chars(slim_hits)
            if after_chars < before_chars:
                result["hits"] = slim_hits
                _sync_contract_aliases(result, "hits")
                trims.append({"section": "hits", "action": "slim_rows",
                              "before": before_chars, "after": after_chars})
    if over():
        sources = result.get("sources")
        if isinstance(sources, dict):
            changed = 0
            for name in ("extra_candidates", "excluded_record_hits"):
                value = sources.get(name)
                if isinstance(value, list) and len(value) > 10:
                    sources[name] = value[:10]
                    changed += 1
            if changed:
                trims.append({"section": "sources", "action": "keep_first_10", "before": changed, "after": changed})
        extra = result.get("extra_candidates")
        if isinstance(extra, list) and len(extra) > 10:
            result["extra_candidates"] = extra[:10]
            _sync_contract_aliases(result, "extra_candidates")
            trims.append({"section": "extra_candidates", "action": "keep_first_10", "before": len(extra), "after": 10})
    if over():
        diag = result.get("diagnostics")
        if isinstance(diag, dict):
            changed = 0
            for name in ("warnings", "errors", "excluded_record_hits", "extra_candidates"):
                value = diag.get(name)
                if isinstance(value, list) and len(value) > 20:
                    diag[name] = value[:20]
                    changed += 1
            if changed:
                trims.append({"section": "diagnostics", "action": "keep_first_20", "before": changed, "after": changed})
    if over():
        preserved = result.get("preserved_input_sections")
        if isinstance(preserved, dict):
            changed = 0
            for key in sorted(preserved.keys()):
                value = preserved[key]
                if isinstance(value, dict) and value.get("omitted") is True:
                    continue
                preserved[key] = _stub_result_section(value, "output_budget_trimmed")
                changed += 1
            if changed:
                trims.append({"section": "preserved_input_sections", "action": "stub_all",
                              "before": changed, "after": changed})
    if over():
        sections = result.get("input_sections")
        if isinstance(sections, list) and len(sections) > 40:
            result["input_sections"] = sections[:40]
            trims.append({"section": "input_sections", "action": "keep_first_40",
                          "before": len(sections), "after": 40})
    if over():
        uncertainties = result.get("uncertainties")
        if isinstance(uncertainties, list):
            before_chars = _serialized_chars(uncertainties)
            slim_unc = []
            for item in uncertainties[:250]:
                if isinstance(item, dict):
                    slim = {}
                    for name in ("type", "ref_id", "query_id", "source", "error", "similarity",
                                 "count", "detail", "note"):
                        if name in item:
                            value = item[name]
                            slim[name] = value if not isinstance(value, str) else value[:200]
                    if "evidence" in item:
                        slim["evidence"] = _slim_budget_value(item["evidence"], 160, 2)
                    slim_unc.append(slim)
                else:
                    slim_unc.append(str(item)[:200])
            after_chars = _serialized_chars(slim_unc)
            if after_chars < before_chars:
                result["uncertainties"] = slim_unc
                trims.append({"section": "uncertainties", "action": "slim_items",
                              "before": before_chars, "after": after_chars})
    if over():
        queries = result.get("queries")
        if isinstance(queries, list) and len(queries) > 120:
            result["queries"] = queries[:120]
            _sync_contract_aliases(result, "queries")
            trims.append({"section": "queries", "action": "keep_first_120",
                          "before": len(queries), "after": 120})
    if over():
        supplement = result.get("supplement")
        if isinstance(supplement, dict):
            changed = 0
            for name in ("supplement_rounds", "effective_queries", "idle_queries"):
                value = supplement.get(name)
                if isinstance(value, list) and len(value) > 20:
                    supplement[name] = value[:20]
                    changed += 1
            if changed:
                trims.append({"section": "supplement", "action": "keep_first_20", "before": changed, "after": changed})
    if over():
        misses = result.get("misses")
        if isinstance(misses, list):
            before_chars = _serialized_chars(misses)
            slim_misses = []
            for miss in misses:
                if not isinstance(miss, dict):
                    slim_misses.append(miss)
                    continue
                slim = {}
                for name in ("ref_id", "status", "category", "category_label", "year", "doi"):
                    if name in miss:
                        slim[name] = miss[name]
                if miss.get("title") is not None:
                    slim["title"] = str(miss.get("title"))[:120]
                evidence = miss.get("evidence")
                note = ""
                if isinstance(evidence, dict):
                    note = evidence.get("note") or evidence.get("summary") or evidence.get("reason") or ""
                elif evidence is not None:
                    note = str(evidence)
                slim["evidence"] = {"note": str(note)[:160], "slimmed": True}
                slim_misses.append(slim)
            after_chars = _serialized_chars(slim_misses)
            if after_chars < before_chars:
                result["misses"] = slim_misses
                _sync_contract_aliases(result, "misses")
                trims.append({"section": "misses", "action": "slim_rows",
                              "before": before_chars, "after": after_chars})
    if over():
        protected = {"schema", "case_id", "research_question", "status", "status_reasons", "coverage",
                     "coverage_summary", "reference_summary", "misses", "uncertainties", "limitations",
                     "output_budget", "contract_fields_status", "quality_review"}
        keys = [key for key in result.keys() if key not in protected]
        keys.sort(key=lambda key: (-_serialized_chars(result.get(key)), str(key)))
        for key in keys:
            if not over():
                break
            value = result.get(key)
            if _serialized_chars(value) <= 2500:
                continue
            before_chars = _serialized_chars(value)
            result[key] = _stub_result_section(value, "output_budget_trimmed")
            _sync_contract_aliases(result, key)
            trims.append({"section": str(key), "action": "stubbed",
                          "before": before_chars, "after": 0})
    if over():
        misses = result.get("misses")
        if isinstance(misses, list):
            minimal = []
            for miss in misses:
                if isinstance(miss, dict):
                    minimal.append({"ref_id": miss.get("ref_id"), "status": miss.get("status"),
                                    "category": miss.get("category")})
                else:
                    minimal.append(miss)
            result["misses"] = minimal
            _sync_contract_aliases(result, "misses")
            trims.append({"section": "misses", "action": "minimal_ids", "before": len(minimal), "after": len(minimal)})
    if over():
        uncertainties = result.get("uncertainties")
        if isinstance(uncertainties, list) and len(uncertainties) > 20:
            result["uncertainties"] = uncertainties[:20]
            trims.append({"section": "uncertainties", "action": "keep_first_20",
                          "before": len(uncertainties), "after": 20})
    budget = {"limit_chars": limit, "trims": trims, "final_chars": 0, "within_budget": False}
    result["output_budget"] = budget
    for _ in range(10):
        current = result_chars(result)
        within = current <= limit
        if budget["final_chars"] == current and budget["within_budget"] == within:
            break
        budget["final_chars"] = current
        budget["within_budget"] = within
    return result


def build_result(raw, report):
    """Map a report into a contract-shaped result.json without fabricating data."""
    cov = report["coverage"]
    diag = report["diagnostics"]
    qr = report.get("quality_review") or {}
    imp = report.get("import_state") or {}
    reasons = []
    invalid_errors = [err for err in diag["errors"] if (err.get("type") or "invalid_query") != "source_error"]
    source_errors = [err for err in diag["errors"] if err.get("type") == "source_error"]
    if invalid_errors:
        reasons.append("%d 条非法查询被跳过" % len(invalid_errors))
    if source_errors:
        reasons.append("%d 条查询来源报错（超时/限流/权限等），仅按已返回记录计入" % len(source_errors))
    if cov["needs_review"]:
        reasons.append("%d 条近似匹配处于待人工复核区间" % cov["needs_review"])
    unclear = [m["ref_id"] for m in report["misses"] if m["category"] == "compound_or_unclear"]
    if unclear:
        reasons.append("%d 条遗漏无法归入单一可操作类别（compound_or_unclear）" % len(unclear))
    if qr.get("disagreed"):
        reasons.append("%d 条人工裁决与自动判定不一致（见 quality_review）" % qr["disagreed"])
    if imp.get("present"):
        reasons.append("使用组织方本地增量导入状态（organizer_local_incremental），结论仅限已导入范围")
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
        kind = err.get("type") or "invalid_query"
        if kind == "source_error":
            uncertainties.append({"type": "source_error", "query_id": err.get("query_id"),
                                  "source": err.get("source"), "error": err.get("error"),
                                  "note": "来源返回报错/超时，未按正常检索计入空转与停止判断"})
        else:
            uncertainties.append({"type": kind, "query_id": err.get("query_id"), "error": err.get("error")})
    for warn in diag["warnings"]:
        uncertainties.append({"type": "warning", "detail": warn})
    if imp.get("present"):
        uncertainties.append({"type": "organizer_local_import_scope", "detail": imp.get("note")})
    if qr.get("disagreed"):
        uncertainties.append({"type": "quality_review_disagreement", "count": qr["disagreed"],
                              "note": "人工复核与自动判定不一致，明细见 quality_review.disagreements"})
    if qr.get("pending_resolved"):
        uncertainties.append({"type": "review_band_adjudicated", "count": qr["pending_resolved"],
                              "note": "原处于复核区间的条目已有人工裁决；自动 coverage 不变，裁决后覆盖率见 quality_review.coverage_adjudicated"})
    if qr.get("unmatched_ids"):
        uncertainties.append({"type": "quality_review_unmatched_ids", "ref_ids": qr["unmatched_ids"][:10],
                              "note": "复核记录中的这些编号不在参考集内，未计入一致性统计"})
    limitations = [
        "覆盖率与遗漏归因仅基于输入中的冻结参考集与已提供检索记录做离线重算；不进行在线检索，不代表任何数据库的实时或全局覆盖。",
        "不做全局新颖性判断或最新发表声明，也不声明全文获取、引用关系或记录状态；参考关系图与工作流仅作结构回显，不参与覆盖判定。",
    ]
    if imp.get("present"):
        limitations.append("导入范围为 organizer_local_incremental（组织方本地增量导入状态）：逐条重放输入中的状态与记录，结论不外推到其他时间点或远程库。")
    if qr.get("adjudication_count"):
        limitations.append("人工裁决只进入 quality_review.coverage_adjudicated 与裁决明细，不改写自动覆盖率 coverage=%s。" % cov["coverage"])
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
        "quality_review": report.get("quality_review") or {},
        "workflows": report.get("workflows") or collect_workflows({}),
        "import_state": report.get("import_state") or summarize_import_state({}),
        "reference_graph": report.get("reference_graph") or summarize_reference_graph({}, None),
        "input_sections": report.get("input_sections") or [],
        "input_scan": report.get("input_scan") or {"scanned": [], "skipped": [], "note": ""},
        "limitations": limitations,
        "uncertainties": uncertainties,
        "diagnostics": report["diagnostics"],
        "rules": report["rules"],
        "change_log": [{"step": "initial_run", "note": "由 search-coverage 脚本按输入重算生成，未使用预制答案或人工改数"}],
    }
    if isinstance(raw, dict):
        preserved, stubbed = build_preserved_sections(raw)
        if preserved:
            result["preserved_input_sections"] = preserved
        if stubbed:
            result["preserved_stubbed_sections"] = stubbed
        contract = _find_output_contract(raw)
        if contract is not None:
            result["output_contract"] = contract
            required = contract_required_fields(contract)
            mapped = []
            for field in required:
                if field in result:
                    continue
                target = _resolve_contract_field(field, result)
                if target and target != field:
                    result[field] = result[target]
                    mapped.append({"field": field, "mapped_from": target})
            result["contract_fields_status"] = {
                "required": required,
                "present": [f for f in required if f in result],
                "missing": [f for f in required if f not in result],
                "mapped": mapped,
            }
    apply_output_budget(result)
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
    check("result_quality_review_matches_report",
          result.get("quality_review") == expected.get("quality_review"),
          "quality_review 与按输入重算的结果不一致")
    check("result_workflows_not_executed",
          isinstance(result.get("workflows"), dict) and result["workflows"].get("executed") is False,
          "workflows 回显必须标记 executed=false")
    imp = result.get("import_state")
    exp_imp = expected.get("import_state") or {}
    check("result_import_scope_echoed",
          isinstance(imp, dict) and imp.get("present") == exp_imp.get("present") and imp.get("scope") == exp_imp.get("scope"),
          "import_state present=%r scope=%r" % (imp.get("present") if isinstance(imp, dict) else None,
                                                imp.get("scope") if isinstance(imp, dict) else None))
    budget = result.get("output_budget")
    within = (isinstance(budget, dict) and budget.get("within_budget") is True
              and budget.get("limit_chars") == RESULT_BUDGET_CHARS
              and result_chars(result) <= RESULT_BUDGET_CHARS)
    check("result_output_budget_within", within,
          "chars=%d limit=%d" % (result_chars(result), RESULT_BUDGET_CHARS))
    if _find_output_contract(raw) is not None:
        required = contract_required_fields(_find_output_contract(raw))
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
    qr = report.get("quality_review") or {}
    qr_ok = True
    detail = ""
    if qr.get("found") or qr.get("adjudication_count"):
        agreed = qr.get("agreed")
        disagreed = qr.get("disagreed")
        pending = qr.get("pending_resolved")
        count = qr.get("adjudication_count")
        if not all(isinstance(v, int) and v >= 0 for v in (agreed, disagreed, pending, count)):
            qr_ok = False
            detail = "计数缺失或非法"
        elif agreed + disagreed + pending != count:
            qr_ok = False
            detail = "agreed(%s)+disagreed(%s)+pending(%s)!=adjudication_count(%s)" % (agreed, disagreed, pending, count)
        else:
            judged = agreed + disagreed
            exp_rate = round(agreed / judged, 4) if judged else None
            if qr.get("agreement_rate") != exp_rate:
                qr_ok = False
                detail = "agreement_rate=%r expected=%r" % (qr.get("agreement_rate"), exp_rate)
            ca = qr.get("coverage_adjudicated")
            if ca is not None and not (isinstance(ca, (int, float)) and 0 <= ca <= 1):
                qr_ok = False
                detail = "coverage_adjudicated=%r" % ca
            if ca is not None and cov.get("eligible"):
                base = cov.get("coverage")
                delta = qr.get("coverage_adjudicated_delta")
                if base is not None and delta is None:
                    qr_ok = False
                    detail = "coverage_adjudicated_delta missing"
                elif base is not None and abs((ca - base) - delta) > 1e-9:
                    qr_ok = False
                    detail = "coverage_adjudicated_delta=%r" % delta
    check("quality_review_reconciles", qr_ok, detail)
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

    nested_iterations = _is_iteration_list(queries_raw)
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
        "output_contract_fields": contract_required_fields(_find_output_contract(raw)),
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
    imp = summarize_import_state(raw)
    graph = summarize_reference_graph(raw, ref_path)
    wf = collect_workflows(raw)
    scan = raw.get("input_scan") if isinstance(raw.get("input_scan"), dict) else {}
    info["input_sections"] = section_inventory(raw)
    info["import_state_present"] = imp["present"]
    info["import_state_scope"] = imp["scope"]
    info["reference_graph_detected"] = graph["found"]
    info["reference_graph_sections"] = graph["sections"]
    info["quality_sections"] = [item["section"] for item in wf["sections"]]
    info["input_scan_scanned"] = len(scan.get("scanned") or [])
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
            info["source_errors"] = [
                {"query_id": q["query_id"], "source": q["source"], "error": q.get("source_error")}
                for it in case["iterations"] for q in it["queries"] if q.get("source_error")
            ]
            info["quality_review_rows"] = len((case.get("quality") or {}).get("rows") or [])
            info["import_state_states"] = len(case["import_state"]["states"])
            info["state_hits_merged"] = case.get("state_hits_merged", 0)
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
    qr = report.get("quality_review") or {}
    imp = report.get("import_state") or {}
    graph = report.get("reference_graph") or {}
    wf = report.get("workflows") or {}
    lines.append("## 输入材料与复核")
    lines.append("")
    lines.append("- 工作流/质控材料: %d 段（仅回显，executed=false）" % len(wf.get("sections") or []))
    lines.append("- 增量导入状态: %s（%s）" % ("有" if imp.get("present") else "无", imp.get("scope")))
    lines.append("- 参考关系图: %s（节点 %d，边 %d，不参与覆盖率）" % (
        "有" if graph.get("found") else "无", graph.get("nodes") or 0, graph.get("edges") or 0))
    if qr.get("adjudication_count"):
        rate = "%.2f%%" % (qr["agreement_rate"] * 100) if qr.get("agreement_rate") is not None else "n/a"
        adj = "%.2f%%" % (qr["coverage_adjudicated"] * 100) if qr.get("coverage_adjudicated") is not None else "n/a"
        base = report["coverage"]["coverage"]
        lines.append("- 人工裁决: %d 条，一致率 %s，裁决后覆盖率 %s（自动 %s）" % (
            qr["adjudication_count"], rate, adj, ("%.2f%%" % (base * 100)) if base is not None else "n/a"))
    lines.append("")
    return "\n".join(lines)
