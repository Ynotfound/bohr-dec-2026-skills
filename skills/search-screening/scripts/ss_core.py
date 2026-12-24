"""Core rules for the search-screening skill (Python 3.10+, standard library only).

Offline, deterministic literature screening: input normalization, concept and
criteria interpretation, deduplication of versions/exports, explainable labels,
stable scoring/ranking, tie handling and fixture-opinion conflict escalation.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

VERSION = "1.0.0"

LABELS = ("core", "method", "background", "pending", "excluded", "duplicate")
DECISIONS = ("keep", "pending", "exclude", "merged")
LABEL_DECISION = {
    "core": "keep",
    "method": "keep",
    "background": "keep",
    "pending": "pending",
    "excluded": "exclude",
    "duplicate": "merged",
}
DECISION_LABEL = {
    "keep": "core",
    "pending": "pending",
    "exclude": "excluded",
    "merged": "duplicate",
}
TIER = {"core": 0, "method": 1, "background": 2}

STOP_WORDS = """
a an the and or nor but if then else of in on at to for with without within into from by as
is are was were be been being am do does did doing done have has had having this that these those
it its they them their we our us he she his her you your i me my not no than too very can could
should would may might must will shall also such via using used use between among across during
before after over under more most less least other others same each any all both few many much
some own so just about against above below up down out off again further once here there when where
why how what which who whom whose per vs versus e g ie etc et al paper papers article
articles research researcher researchers result results data reported report reports show shows showed
shown suggest suggests suggested include includes included including based new novel compared
""".split()

CJK_STOP = set("的与和在对中及或等为是与了也从到把被就而但并其之这那有和无不为以于")

EXCLUSION_GENERIC = """
result results data outcome outcomes study studies paper papers article articles research report reports
reported population populations only without with and or include includes excluding excluded
""".split()

NEGATION_CUES = {"no", "not", "without", "never", "neither", "nor", "non"}

FIELD_SYNONYMS = {
    "id": ["id", "record_id", "paper_id", "candidate_id", "document_id", "uid", "key",
           "recordid", "paperid", "candidateid", "documentid", "编号", "记录id", "文献id"],
    "title": ["title", "paper_title", "article_title", "name", "papertitle", "articletitle", "display_name", "displayname", "标题", "题名", "文献标题", "篇名"],
    "abstract": ["abstract", "summary", "abstract_text", "abst", "description", "abstracttext", "summary_text", "snippet", "excerpt", "abstract_inverted_index", "abstractinvertedindex", "摘要", "内容摘要"],
    "year": ["year", "publication_year", "pub_year", "pubyear", "publication_date", "date", "issued",
             "published", "publicationyear", "published_year", "date_published", "publicationdate",
             "年份", "出版年份", "发表年份", "出版年", "发表年"],
    "venue": ["venue", "journal", "conference", "container_title", "journal_title", "publication",
              "booktitle", "publisher", "source_title", "journaltitle", "containertitle", "conferencename",
              "期刊", "来源", "会议", "出版社", "发表期刊"],
    "doi": ["doi", "DOI", "identifier_doi", "doi_url", "doiurl"],
    "authors": ["authors", "author", "author_names", "creators", "authornames", "author_list", "authorships", "作者"],
    "type": ["type", "publication_type", "pub_type", "document_type", "study_type", "genre", "kind",
             "publicationtype", "documenttype", "studytype", "类型", "文献类型", "研究类型"],
    "keywords": ["keywords", "keyword", "index_terms", "mesh_terms", "mesh", "tags", "indexterms", "关键词"],
    "source": ["source", "database", "provider", "export", "origin", "source_name", "sourcename", "来源数据库", "数据库"],
    "url": ["url", "link", "href", "landing_page", "landingpage", "链接"],
}

CANDIDATE_CONTAINER_KEYS = [
    "candidates", "candidate_records", "records", "papers", "documents", "search_results",
    "results", "hits", "items", "candidate_papers", "articles", "entries", "corpus",
    "candidaterecords", "searchresults", "paper_records", "candidate_set", "search_records",
    "exported_records", "article_records", "candidatepapers", "paperlist", "record_list",
    "候选文献", "候选记录", "候选列表", "文献列表", "记录列表", "检索结果", "候选集",
]

QUESTION_KEYS = [
    "research_question", "research_query", "question", "query", "topic", "objective",
    "aim", "research_aim", "pico", "research_topic", "title",
    "researchquestion", "researchquery", "researchproblem", "query_text", "user_question",
    "task_question", "question_text", "researchtopic",
    "研究问题", "检索问题", "研究主题", "研究目的", "问题",
]

INCLUDE_KEYS = [
    "include_criteria", "inclusion_criteria", "include", "inclusions", "eligibility_include",
    "criteria_include", "must_have", "inclusion", "screening_include",
    "includecriteria", "inclusioncriteria", "screening_include_criteria", "included_criteria",
    "eligibility_criteria_include", "include_rules",
    "纳入标准", "纳入条件", "纳入规则", "纳入要求", "包括",
]
EXCLUDE_KEYS = [
    "exclude_criteria", "exclusion_criteria", "exclude", "exclusions", "eligibility_exclude",
    "criteria_exclude", "must_not", "exclusion", "screening_exclude",
    "excludecriteria", "exclusioncriteria", "exclusion_rules", "exclude_rules", "excluded_criteria",
    "排除标准", "排除条件", "排除规则", "排除要求", "剔除标准",
]
TOP_K_KEYS = ["top_k", "topk", "k", "top_n", "topn", "cutoff", "review_budget", "budget", "rank_k"]
CONTRACT_KEYS = ["output_contract", "output_schema", "expected_output", "deliverable",
                 "required_output", "result_contract", "outputcontract", "outputschema",
                 "result_schema", "required_fields", "required_output_fields",
                 "输出契约", "输出要求", "输出字段", "结果格式"]

ANNOTATION_LIST_KEYS = [
    "screening_annotations", "annotations", "opinions", "manual_labels", "fixture_opinions",
    "reviews", "judgements", "judgments", "votes", "human_labels", "screening_decisions",
    "screeningannotations", "fixtureopinions", "manual_labels_fixture", "annotation_fixture",
    "opinions_fixture", "conflicting_opinions", "reviewer_opinions", "fixture_annotations",
    "annotation_conflicts", "conflicting_labels", "search_opinions", "candidate_opinions",
    "人工标注", "标注意见", "筛选意见", "标注结果",
]
INLINE_ANNOTATION_KEYS = [
    "annotations", "labels", "opinions", "votes", "decisions", "screening_decision",
    "decision", "manual_label", "human_label", "reviewers", "assessments", "fixture_label",
    "screeningdecision", "manuallabel", "humanlabel", "fixture_annotations",
    "reviewer_opinions", "fixture_opinions", "conflicting_opinions", "opinion",
]

PREPRINT_DOI_PREFIXES = (
    "10.1101/", "10.21203/", "10.48550/", "10.2139/", "10.26434/", "10.20944/",
    "10.31219/", "10.31234/", "10.31235/",
)
PREPRINT_TEXT_RE = re.compile(
    r"\b(preprint|biorxiv|medrxiv|arxiv|ssrn|research square|chemrxiv|osf preprints|"
    r"preprints?\.org|techrxiv|psyarxiv|eartharxiv)\b", re.I)

REVIEW_RE = re.compile(
    r"\b(systematic review|meta[- ]analys[ie]s|scoping review|narrative review|"
    r"literature review|integrative review|umbrella review|review article|"
    r"overview of reviews|overview of (?:the )?(?:literature|evidence)|"
    r"we (?:systematically )?review|this review|in this review|a review of)\b", re.I)
REVIEW_ABSTRACT_RE = re.compile(
    r"\b(this systematic review|this meta[- ]analysis|we systematically reviewed|in this review)\b", re.I)

INDIRECT_RE = re.compile(
    r"\b(secondary analysis|mediation analysis|process evaluation|qualitative|"
    r"semi[- ]structured interview|interviews?|validation study|psychometric|"
    r"measurement propert|instrument development|cost[- ]effectiveness analysis|"
    r"economic evaluation|study protocol|protocol for)\b", re.I)

QUANT_CUE_RE = re.compile(
    r"\b(randomi[sz]ed|participants|patients|cohort|we (?:conducted|recruited|enrolled|randomly|"
    r"analy[sz]ed|assessed|measured|evaluated)|n\s*=\s*\d+|\d+(?:\.\d+)?\s*%|"
    r"p\s*[<>=]\s*0?\.\d+|confidence interval|odds ratio|hazard ratio)\b", re.I)

RETRACT_RE = re.compile(r"^\s*retracted[:\s]|\bretracted (?:article|paper|study)\b|"
                        r"\bthis article has been retracted\b", re.I)

TRIAL_ID_RE = re.compile(r"\b(NCT\d{8}|ISRCTN\d{8,}|ChiCTR[\w-]+|EudraCT\s?\d{4}-\d{6}-\d{2})\b", re.I)
YEAR_RE = re.compile(r"(?<![0-9A-Za-z])(19\d{2}|20\d{2})(?![0-9A-Za-z])")

FIELD_FACTORS = {"abstract": 1.0, "keywords": 0.9, "title": 0.6}
FIELD_PRIORITY = {"abstract": 0, "keywords": 1, "title": 2}


def round2(x):
    return round(float(x) + 0.0, 2)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def norm_text(value):
    if value is None:
        return ""
    s = unicodedata.normalize("NFKC", str(value)).lower()
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def is_cjk(ch):
    return "\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf"


def stem(word):
    w = unicodedata.normalize("NFKC", str(word)).lower()
    if not w or is_cjk(w[0]):
        return w
    w = (w.replace("behaviour", "behavior").replace("paediatric", "pediatric")
         .replace("paediatr", "pediatr").replace("haemoglobin", "hemoglobin")
         .replace("anaemia", "anemia").replace("oedema", "edema")
         .replace("oesophag", "esophag").replace("aetiology", "etiology")
         .replace("tumour", "tumor").replace("analyses", "analysis"))
    if w.endswith("isation") and len(w) > 7:
        w = w[:-7] + "ization"
    elif w.endswith("ised") and len(w) > 5:
        w = w[:-4] + "ized"
    elif w.endswith("ising") and len(w) > 6:
        w = w[:-5] + "izing"
    elif w.endswith("ise") and len(w) > 4:
        w = w[:-3] + "ize"
    elif w.endswith("yse") and len(w) > 4:
        w = w[:-3] + "yze"
    if w.endswith("ours") and len(w) > 6:
        w = w[:-4] + "ors"
    elif w.endswith("our") and len(w) > 5:
        w = w[:-3] + "or"
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif (w.endswith("ses") or w.endswith("xes") or w.endswith("zes")
          or w.endswith("ches") or w.endswith("shes")) and len(w) > 4:
        w = w[:-2]
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]
    if w.endswith("ed") and len(w) > 4:
        base = w[:-2]
        if len(base) >= 4 and base[-1] == base[-2] and base[-1] not in "aeiou":
            base = base[:-1]
        w = base
    elif w.endswith("ing") and len(w) > 6:
        base = w[:-3]
        if len(base) >= 4 and base[-1] == base[-2] and base[-1] not in "aeiou":
            base = base[:-1]
        w = base
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


STOP_STEMS = {stem(w) for w in STOP_WORDS} | {w for w in STOP_WORDS}
EXCLUSION_GENERIC_STEMS = {stem(w) for w in EXCLUSION_GENERIC}

_EQUIV_WORDS = [
    ("digital", "internet", "online", "web", "electronic", "ehealth", "mhealth", "telehealth", "smartphone", "mobile"),
]


def _build_equiv_stems():
    table = {}
    for group in _EQUIV_WORDS:
        stems = []
        for w in group:
            st = stem(w)
            if st not in stems:
                stems.append(st)
        for st in stems:
            table[st] = tuple(x for x in stems if x != st)
    return table


EQUIV_STEMS = _build_equiv_stems()


def raw_tokens(text):
    """Tokenize text with original spans. CJK characters are single tokens."""
    text = "" if text is None else str(text)
    out = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if is_cjk(ch):
            out.append({"raw": ch, "start": i, "end": i + 1, "cjk": True, "idx": len(out)})
            i += 1
        elif ch.isalnum():
            j = i + 1
            while j < n and text[j].isalnum() and not is_cjk(text[j]):
                j += 1
            raw = text[i:j]
            out.append({"raw": raw, "start": i, "end": j, "cjk": False, "idx": len(out)})
            i = j
        else:
            i += 1
    for tok in out:
        tok["stem"] = stem(tok["raw"])
        tok["num"] = (not tok["cjk"]) and tok["raw"].isdigit()
        if tok["cjk"]:
            tok["content"] = tok["raw"] not in CJK_STOP
        else:
            tok["content"] = (not tok["num"]) and tok["stem"] not in STOP_STEMS and len(tok["stem"]) >= 2
    return out


def split_clauses(text, extra_or=True):
    if text is None:
        return []
    s = unicodedata.normalize("NFKC", str(text)).strip()
    if not s:
        return []
    parts = re.split(r"[;；\n。]+|,\s*|，|、", s)
    out = []
    for part in parts:
        part = part.strip(" \t-*•\u2022")
        if not part:
            continue
        if extra_or:
            subs = re.split(r"\s+(?:or|and)\s+|(?<=[\u4e00-\u9fff])[或和](?=[\u4e00-\u9fff])", part, flags=re.I)
        else:
            subs = [part]
        for sub in subs:
            sub = sub.strip(" \t-*•\u2022")
            sub = re.sub(r"^(?:include[sd]?|including|exclude[sd]?|excluding|must|should|only|"
                         r"we (?:will )?include|studies must|papers must|纳入|排除|包括)[\s:：]*",
                         "", sub, flags=re.I)
            sub = sub.strip()
            if sub:
                out.append(sub)
    return out


def make_term(kind, stems, display, weight, group, source, aliases=None):
    return {
        "kind": kind,
        "stems": tuple(stems),
        "display": display[:120],
        "weight": float(weight),
        "group": group,
        "source": source,
        "aliases": tuple(aliases or ()),
    }


def _acronym_aliases(latin_tokens):
    runs = []
    run = []
    for t in latin_tokens:
        if not run or t["idx"] == run[-1]["idx"] + 1:
            run.append(t)
        else:
            if run:
                runs.append(run)
            run = [t]
    if run:
        runs.append(run)
    aliases = []
    for r in runs:
        for a in range(len(r)):
            for b in range(a + 3, min(len(r), a + 4) + 1):
                seq = r[a:b]
                if all(len(t["raw"]) >= 2 and t["raw"].isalpha() for t in seq):
                    acr = "".join(t["raw"][0] for t in seq).lower()
                    stems = (stem(acr),)
                    if 3 <= len(acr) <= 6 and stems not in aliases:
                        aliases.append(stems)
    return tuple(aliases)


def build_terms_from_clause(text, base_weight, group, source, drop_generic=False):
    toks = raw_tokens(text)
    stop = STOP_STEMS | EXCLUSION_GENERIC_STEMS if drop_generic else STOP_STEMS

    def is_content(t):
        if t["cjk"]:
            return t["raw"] not in CJK_STOP
        return (not t["num"]) and t["stem"] not in stop and len(t["stem"]) >= 2

    content = [t for t in toks if is_content(t)]
    terms = []
    if not content:
        return terms, toks
    # single-character CJK run: keep as low-weight word
    cjk_runs = []
    cur = []
    for t in content:
        if t["cjk"] and (not cur or t["idx"] == cur[-1]["idx"] + 1):
            cur.append(t)
        else:
            if cur:
                cjk_runs.append(cur)
            cur = [t] if t["cjk"] else []
    if cur:
        cjk_runs.append(cur)
    for run in cjk_runs:
        if len(run) == 1:
            terms.append(make_term("word", [run[0]["stem"]], run[0]["raw"],
                                   max(1, base_weight - 1), group, source))
        else:
            for a, b in zip(run, run[1:]):
                terms.append(make_term("phrase", [a["stem"], b["stem"]],
                                       a["raw"] + b["raw"], base_weight, group, source))
            if 2 <= len(run) <= 4:
                terms.append(make_term("phrase", [t["stem"] for t in run],
                                       "".join(t["raw"] for t in run), base_weight + 1, group, source))
    latin = [t for t in content if not t["cjk"]]
    for t in latin:
        terms.append(make_term("word", [t["stem"]], t["raw"], base_weight, group, source))
    for a, b in zip(latin, latin[1:]):
        if b["idx"] == a["idx"] + 1:
            terms.append(make_term("phrase", [a["stem"], b["stem"]],
                                   a["raw"] + " " + b["raw"], base_weight + 1, group, source))
    if 2 <= len(content) <= 5:
        terms.append(make_term("phrase", [t["stem"] for t in content],
                               " ".join(t["raw"] for t in content), base_weight + 2, group, source,
                               aliases=_acronym_aliases(latin)))
    # dedupe inside clause
    seen = {}
    for t in terms:
        key = (t["kind"], t["stems"])
        if key not in seen or t["weight"] > seen[key]["weight"]:
            seen[key] = t
    return list(seen.values()), toks


def classify_clause(text):
    low = text.lower()
    if re.search(r"randomi[sz]ed|cohort|case[- ]control|cross[- ]sectional|\btrial|study design|"
                 r"controlled trial|observational|qualitative|experiment|protocol|review|meta[- ]analys", low):
        return "design"
    if re.search(r"\b(adults?|children|child|adolescents?|infants?|neonates?|pediatric|paediatric|"
                 r"elderly|older adults?|mice|rats|animals?|patients?|pregnan\w*|women|men|"
                 r"population)\b|成人|儿童|青少年|老年|人群|患者|动物", low):
        return "population"
    return "topic"


KEY_GROUPS = {
    "population": "population", "participants": "population", "objects": "population",
    "species": "population", "population_inclusion": "population", "subjects": "population",
    "method": "design", "methods": "design", "design": "design", "study_design": "design",
    "study_types": "design", "intervention": "design", "designs": "design",
}
TIME_KEYS = {"time_range", "year_range", "publication_years", "date_range", "time_scope",
             "years", "year", "year_min", "year_max", "min_year", "max_year",
             "start_year", "end_year", "from_year", "to_year", "publication_year_range",
             "year_constraints", "date_constraints", "publication_years_range", "pub_year_range",
             "publicationyearrange", "yearrange", "timerange", "daterange", "yearconstraints", "year_range",
             "时间范围", "年份范围", "发表年份范围", "发表时间范围", "年份限制"}


def _get_ci(d, keys):
    if not isinstance(d, dict):
        return None, None
    low = {str(k).lower(): k for k in d}
    for key in keys:
        if key.lower() in low:
            return d[low[key.lower()]], low[key.lower()]
    return None, None


def parse_year_range(value):
    """Return (start, end) from many common shapes, or (None, None)."""
    if value is None:
        return None, None
    if isinstance(value, dict):
        low = {str(k).lower(): v for k, v in value.items()}
        start = end = None
        for k in ("start", "from", "min", "begin", "after", "since", "gte", "year_min", "min_year"):
            if k in low:
                start = _year_value(low[k])
                if start is not None:
                    break
        for k in ("end", "to", "max", "until", "before", "lte", "year_max", "max_year"):
            if k in low:
                end = _year_value(low[k])
                if end is not None:
                    break
        return start, end
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return _year_value(value[0]), _year_value(value[1])
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        y = int(value)
        return (y, y) if 1900 <= y <= 2100 else (None, None)
    if isinstance(value, str):
        s = value.strip()
        m = re.search(r"((?:19|20)\d{2})\s*(?:-|–|—|~|to|至|到|through|and)\s*((?:19|20)\d{2})", s, re.I)
        if m:
            return int(m.group(1)), int(m.group(2))
        m = re.search(r"(?:since|after|from|自|从)\s*((?:19|20)\d{2})", s, re.I)
        if m:
            return int(m.group(1)), None
        m = re.search(r"(?:before|until|to|至|到)\s*((?:19|20)\d{2})", s, re.I)
        if m:
            return None, int(m.group(1))
        years = YEAR_RE.findall(s)
        if len(years) == 1:
            return int(years[0]), int(years[0])
    return None, None


def _year_value(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        y = int(v)
        return y if 1900 <= y <= 2100 else None
    if isinstance(v, str):
        m = YEAR_RE.search(v)
        return int(m.group(1)) if m else None
    return None


def merge_range(acc, new):
    s, e = new
    a_s, a_e = acc
    if s is not None:
        a_s = s if a_s is None else min(a_s, s)
    if e is not None:
        a_e = e if a_e is None else max(a_e, e)
    return a_s, a_e


def parse_criteria_range_from_text(text):
    out = (None, None)
    if not text:
        return out
    for m in re.finditer(r"between\s+((?:19|20)\d{2})\s+and\s+((?:19|20)\d{2})", str(text), re.I):
        out = merge_range(out, (int(m.group(1)), int(m.group(2))))
    for m in re.finditer(r"((?:19|20)\d{2})\s*(?:-|–|—|~|to|至|到|through)\s*((?:19|20)\d{2})", str(text), re.I):
        out = merge_range(out, (int(m.group(1)), int(m.group(2))))
    for m in re.finditer(r"(?:since|after|from|自|从)\s*((?:19|20)\d{2})", str(text), re.I):
        out = merge_range(out, (int(m.group(1)), None))
    for m in re.finditer(r"(?:before|until|earlier than|至|到)\s*((?:19|20)\d{2})", str(text), re.I):
        out = merge_range(out, (None, int(m.group(1))))
    return out


_TASK_TIME_CUE_RE = re.compile(
    r"(?:publish\w*|publication|year|date|time|period|range|"
    r"since|from|between|after|before|prior|within|recent|last|past|"
    r"发表|出版|年份|年度|时间|时期|期间|范围|覆盖|自|从|以来|以后|之前|最近|近|限定|起止)", re.I)


def _time_range_from_task_text(text):
    """Parse year-range hints from task prose lines that mention time/publication context."""
    out = (None, None)
    if not isinstance(text, str) or not text.strip():
        return out
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or not _TASK_TIME_CUE_RE.search(line):
            continue
        r = parse_criteria_range_from_text(line)
        if r != (None, None):
            out = merge_range(out, r)
    return out


def _collect_strings(value, depth=0):
    if value is None or depth > 4:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [str(value)]
    if isinstance(value, (list, tuple)):
        out = []
        for v in value:
            out.extend(_collect_strings(v, depth + 1))
        return out
    if isinstance(value, dict):
        out = []
        for v in value.values():
            out.extend(_collect_strings(v, depth + 1))
        return out
    return []


_TASK_INC_HEAD_RE = re.compile(
    r'^(?:include|includes|inclusion|inclusion\s+criteria|include\s+criteria|eligible\s+criteria|'
    r'eligibility\s+criteria|must\s+have|纳入标准|纳入条件|纳入)\s*[:：]?\s*$', re.I)
_TASK_EXC_HEAD_RE = re.compile(
    r'^(?:exclude|excludes|exclusion|exclusion\s+criteria|exclude\s+criteria|excluded\s+criteria|'
    r'not\s+eligible|must\s+not\s+include|排除标准|排除条件|排除)\s*[:：]?\s*$', re.I)
_TASK_BULLET_RE = re.compile(r'^(?:[-*+•·–—]\s+|\d{1,2}[\.\)、]\s*|\(\d{1,2}\)\s*)(.+)$')


def _criteria_sections_from_text(text):
    '''Parse bullet/numbered lists that follow an Inclusion criteria / Exclusion criteria header line.'''
    include, exclude = [], []
    if not isinstance(text, str) or not text.strip():
        return include, exclude
    current = None
    buf = []

    def flush():
        if current is not None and buf:
            joined = ' '.join(s.strip() for s in buf if s.strip()).strip()
            if joined:
                (include if current == 'include' else exclude).append(joined)
        buf.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        indented = raw_line[:1] in (' ', '\t')
        plain = re.sub(r'^#{1,6}\s*', '', line).replace('**', '').replace('__', '').strip()
        plain = plain.strip('*_ \t').strip()
        if not plain:
            continue
        if _TASK_INC_HEAD_RE.match(plain):
            flush()
            current = 'include'
            continue
        if _TASK_EXC_HEAD_RE.match(plain):
            flush()
            current = 'exclude'
            continue
        if current is None:
            continue
        m = _TASK_BULLET_RE.match(line)
        if m:
            flush()
            buf.append(m.group(1))
        elif buf and indented:
            buf.append(line)
        else:
            flush()
            current = None
    flush()
    return include, exclude


def extract_criteria(case):
    """Discover include/exclude criteria and time range from flexible case shapes."""
    include_raw = []
    exclude_raw = []
    found_keys = {}
    containers = []
    containers.append(("case", case))
    for key in ("input", "data", "task_data", "case", "case_input", "screening", "criteria", "eligibility", "task", "task_spec", "spec", "task_info"):
        v, kk = _get_ci(case, [key])
        if isinstance(v, dict):
            containers.append((key, v))
    meta_keys = {"note", "notes", "description", "source", "version", "comment", "comments",
                 "rationale", "policy", "label_rules", "unknown", "title"}
    for cname, cont in containers:
        if not isinstance(cont, dict):
            continue
        inc, k1 = _get_ci(cont, INCLUDE_KEYS)
        if inc is not None:
            include_raw.append((cname, k1, inc))
            found_keys.setdefault("include", "%s.%s" % (cname, k1))
        exc, k2 = _get_ci(cont, EXCLUDE_KEYS)
        if exc is not None:
            exclude_raw.append((cname, k2, exc))
            found_keys.setdefault("exclude", "%s.%s" % (cname, k2))
        nested, k3 = _get_ci(cont, ["criteria", "screening_criteria", "eligibility_criteria",
                                    "inclusion_exclusion", "criteria_text"])
        if isinstance(nested, dict):
            inner_inc, ik1 = _get_ci(nested, ["include", "inclusion", "include_criteria", "inclusion_criteria"])
            inner_exc, ik2 = _get_ci(nested, ["exclude", "exclusion", "exclude_criteria", "exclusion_criteria"])
            if inner_inc is not None:
                include_raw.append((cname + "." + str(k3), ik1, inner_inc))
                found_keys.setdefault("include", "%s.%s.%s" % (cname, k3, ik1))
            if inner_exc is not None:
                exclude_raw.append((cname + "." + str(k3), ik2, inner_exc))
                found_keys.setdefault("exclude", "%s.%s.%s" % (cname, k3, ik2))
            # structured criteria dict: {"population": ..., "design": ..., "time_range": ...}
            for kk, vv in nested.items():
                lk = str(kk).lower()
                if lk in ("include", "inclusion", "include_criteria", "inclusion_criteria",
                          "exclude", "exclusion", "exclude_criteria", "exclusion_criteria"):
                    continue
                if vv is None or lk in meta_keys:
                    continue
                include_raw.append((cname + "." + str(k3), kk, {kk: vv}))
                if lk not in TIME_KEYS:
                    found_keys.setdefault("include", "%s.%s.%s" % (cname, k3, kk))
        elif isinstance(nested, str) and nested.strip():
            for label, target in ((r"(?:include|inclusion)(?:\s+criteria)?|纳入标准|纳入", include_raw),
                                  (r"(?:exclude|exclusion)(?:\s+criteria)?|排除标准|排除", exclude_raw)):
                for m in re.finditer(r"(?:" + label + r")[ \t]*[:：][ \t]*([^\n]+)", nested, re.I):
                    text = m.group(1)
                    if text and text.strip():
                        target.append((cname + "." + str(k3), "criteria_text", text.strip()))
                        found_keys.setdefault("include" if target is include_raw else "exclude",
                                              "%s.%s" % (cname, k3))
        nested2, k4 = _get_ci(cont, ["pico", "picox", "scope", "constraints"])
        if isinstance(nested2, dict):
            for kk, vv in nested2.items():
                lk = str(kk).lower()
                if vv is None or lk in meta_keys:
                    continue
                include_raw.append((cname + "." + str(k4), kk, {kk: vv}))
        if cname == "criteria" and isinstance(cont, dict):
            # top-level "criteria": {"population": ..., "design": ..., ...}
            for kk, vv in cont.items():
                lk = str(kk).lower()
                if lk in ("include", "inclusion", "include_criteria", "inclusion_criteria",
                          "exclude", "exclusion", "exclude_criteria", "exclusion_criteria",
                          "criteria", "screening_criteria", "eligibility_criteria",
                          "inclusion_exclusion", "criteria_text", "pico", "picox", "scope",
                          "constraints"):
                    continue
                if vv is None or lk in meta_keys:
                    continue
                include_raw.append((cname, kk, {kk: vv}))
                if lk not in TIME_KEYS:
                    found_keys.setdefault("include", "%s.%s" % (cname, kk))

    time_range = (None, None)
    time_sources = []
    for cname, cont in containers:
        if not isinstance(cont, dict):
            continue
        for key in TIME_KEYS:
            v, kk = _get_ci(cont, [key])
            if v is not None:
                r = parse_year_range(v) if key != "year" or isinstance(v, (dict, list, str)) else (None, None)
                if key in ("year_min", "min_year", "start_year", "from_year"):
                    r = (_year_value(v), None)
                elif key in ("year_max", "max_year", "end_year", "to_year"):
                    r = (None, _year_value(v))
                if r != (None, None):
                    time_range = merge_range(time_range, r)
                    time_sources.append("%s.%s" % (cname, kk))

    # free text range hints inside criteria and question
    for cname, k, v in include_raw + exclude_raw:
        for s in _collect_strings(v):
            r = parse_criteria_range_from_text(s)
            if r != (None, None):
                time_range = merge_range(time_range, r)
                time_sources.append("%s.%s(text)" % (cname, k))
    q_val, _ = _get_ci(case, QUESTION_KEYS)
    for s in _collect_strings(q_val):
        r = parse_criteria_range_from_text(s)
        if r != (None, None):
            time_range = merge_range(time_range, r)
            time_sources.append("question(text)")

    # task text fallback lines like "Include:" / "排除标准："
    task_text = ""
    for key in ("task", "task_description", "instructions", "prompt", "description",
                "_external_task_text", "task_md", "task_text"):
        v, _ = _get_ci(case, [key])
        if isinstance(v, str) and len(v) > len(task_text):
            task_text = v
    for _sub in ("input", "data", "task_spec", "spec"):
        _sv, _ = _get_ci(case, [_sub])
        if isinstance(_sv, dict):
            for _key in ("task", "instructions", "description", "task_text"):
                _tv, _ = _get_ci(_sv, [_key])
                if isinstance(_tv, str) and len(_tv) > len(task_text):
                    task_text = _tv
    if task_text:
        def _has_text(items):
            for _c, _k, v in items:
                if any(str(s).strip() for s in _collect_strings(v)):
                    return True
            return False
        explicit_inc = _has_text(include_raw)
        explicit_exc = _has_text(exclude_raw)
        explicit_time = time_range != (None, None)
        task_inc_lines, task_exc_lines = [], []
        for label, target in ((r"(?:include|inclusion)(?:\s+criteria)?|纳入标准|纳入", task_inc_lines),
                              (r"(?:exclude|exclusion)(?:\s+criteria)?|排除标准|排除", task_exc_lines)):
            for m in re.finditer(r"(?:" + label + r")[ \t]*[:：][ \t]*([^\n]+)", task_text, re.I):
                text = m.group(1)
                if text and text.strip():
                    target.append(text.strip())
        inc_bullets, exc_bullets = _criteria_sections_from_text(task_text)
        inc_prose = [m.group(1).strip() for m in re.finditer(
            r"(?:eligible\s+if|included\s+if|were\s+included\s+if|inclusion\s+criteria\s+(?:are|were|include))[ \t]*[:：]?[ \t]*([^\n.;]+)",
            task_text, re.I) if m.group(1).strip()]
        exc_prose = [m.group(1).strip() for m in re.finditer(
            r"(?:excluded\s+if|were\s+excluded\s+if|not\s+eligible\s+if|exclusion\s+criteria\s+(?:are|were|include))[ \t]*[:：]?[ \t]*([^\n.;]+)",
            task_text, re.I) if m.group(1).strip()]
        task_clauses = []
        if not explicit_inc:
            for text in task_inc_lines:
                include_raw.append(("task_text", "criteria", text))
            for text in inc_bullets:
                include_raw.append(("task_text", "criteria_section", text))
            for text in inc_prose:
                include_raw.append(("task_text", "criteria_prose", text))
            task_clauses.extend(task_inc_lines + inc_bullets + inc_prose)
        if not explicit_exc:
            for text in task_exc_lines:
                exclude_raw.append(("task_text", "criteria", text))
            for text in exc_bullets:
                exclude_raw.append(("task_text", "criteria_section", text))
            for text in exc_prose:
                exclude_raw.append(("task_text", "criteria_prose", text))
            task_clauses.extend(task_exc_lines + exc_bullets + exc_prose)
        if not explicit_time:
            r = _time_range_from_task_text(task_text)
            for text in task_clauses:
                r = merge_range(r, parse_criteria_range_from_text(text))
            if r != (None, None):
                time_range = merge_range(time_range, r)
                time_sources.append("task_text")

    # normalize include/exclude into clause specs
    include_clauses = []  # dicts: text, group, source
    exclude_clauses = []  # dicts: text, source
    for cname, k, v in include_raw:
        if isinstance(v, dict):
            for kk, vv in v.items():
                lk = str(kk).lower()
                if lk in TIME_KEYS:
                    r = parse_year_range(vv)
                    if r != (None, None):
                        time_range = merge_range(time_range, r)
                        time_sources.append("%s.%s.%s" % (cname, k, kk))
                    continue
                force = KEY_GROUPS.get(lk)
                for s in _collect_strings(vv):
                    segs = split_clauses(s, extra_or=True)
                    if not segs:
                        segs = [s]
                    for seg in segs:
                        include_clauses.append({
                            "text": seg,
                            "group": force or classify_clause(seg),
                            "source": "include",
                            "origin": "%s.%s.%s" % (cname, k, kk),
                        })
        else:
            for s in _collect_strings(v):
                for seg in split_clauses(s, extra_or=True):
                    include_clauses.append({
                        "text": seg,
                        "group": classify_clause(seg),
                        "source": "include",
                        "origin": "%s.%s" % (cname, k),
                    })
    for cname, k, v in exclude_raw:
        if isinstance(v, dict):
            for kk, vv in v.items():
                lk = str(kk).lower()
                if lk in TIME_KEYS:
                    r = parse_year_range(vv)
                    if r != (None, None):
                        time_range = merge_range(time_range, r)
                        time_sources.append("%s.%s.%s" % (cname, k, kk))
                    continue
                for s in _collect_strings(vv):
                    for seg in split_clauses(s, extra_or=True):
                        exclude_clauses.append({"text": seg, "source": "exclude",
                                                "origin": "%s.%s.%s" % (cname, k, kk)})
        else:
            for s in _collect_strings(v):
                for seg in split_clauses(s, extra_or=True):
                    exclude_clauses.append({"text": seg, "source": "exclude",
                                            "origin": "%s.%s" % (cname, k)})
    def dedupe_clauses(items):
        seen = set()
        out = []
        for c in items:
            key = (c.get("source"), c.get("text"), c.get("group"))
            if key in seen:
                continue
            seen.add(key)
            out.append(c)
        return out

    return {
        "include": dedupe_clauses(include_clauses),
        "exclude": dedupe_clauses(exclude_clauses),
        "time_range": time_range,
        "time_sources": sorted(set(time_sources)),
        "found_keys": found_keys,
        "task_text": task_text,
    }


TASK_TEXT_KEYS = ["_external_task_text", "task_md", "task_text", "task_description",
                  "task_instructions", "instructions", "description", "prompt", "task_prompt"]

_LABEL_Q_RE = re.compile(
    r"(?:research\s+question|research\s+topic|research\s+aim|objective|研究问题|研究主题|"
    r"检索问题|研究目的|题目)\s*[:：]\s*(.+)", re.I)
_PROCEDURAL_RE = re.compile(
    r"^(?:please\s+)?(?:return|output|write|produce|generate|give|provide|print|list|rank|sort|order|"
    r"ensure|do not|don't|never|note|use\b|follow\b|read\b|run\b|only\b|json|schema|contract|"
    r"format|respond|answer|返回|输出|列出|排序|给出|按照|根据|确保|不要|请只|只返回|格式|注意|说明)",
    re.I)
_IMPERATIVE_TOPIC_RE = re.compile(
    r"^(?:please\s+)?(?:screen|select|identify|find|search|collect|retrieve|filter|sift|review|sort|rank)\b"
    r"[^.:;：；]{0,40}?\b(?:on|about|for|regarding|related\s+to|of|covering)\b\s*", re.I)
_CN_IMPERATIVE_RE = re.compile(r"^(?:请)?(?:筛选|检索|查找|找出|选出|整理|排序)[^：:。；;]{0,24}?(?:关于|有关|针对|涉及|主题为|主题是)\s*")


def _question_from_task_text(text, strict=False):
    """Derive a short research-topic phrase from task/instruction prose when no explicit question field exists.

    strict=True only accepts an explicitly labeled question, a question mark, or an
    imperative topic sentence ("Screen candidates on ..."), so generic task headings
    are not mistaken for a research topic.
    """
    if not isinstance(text, str):
        return ""
    lines = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("```"):
            continue
        ln = ln.lstrip("#").strip()
        ln = re.sub(r"^[\-\*\u2022]+\s*", "", ln)
        ln = re.sub(r"^\d+[\.\)\u3001]\s*", "", ln)
        if ln:
            lines.append(ln)
    clean_text = "\n".join(lines)
    mt = _LABEL_Q_RE.search(clean_text)
    if mt:
        seg = mt.group(1).strip().split("\n")[0].strip()
        seg = seg[:320]
        if len(seg) >= 3:
            return seg
    segs = re.split(r"(?<=[.!?。！？])\s+|\n+", clean_text)
    picked = []
    total = 0
    for seg in segs:
        raw_seg = seg
        seg = seg.strip().strip('"').strip("'")
        if not seg or _PROCEDURAL_RE.match(seg):
            continue
        before = seg
        seg = _IMPERATIVE_TOPIC_RE.sub("", seg)
        had_imperative = seg != before
        if not had_imperative:
            seg = _CN_IMPERATIVE_RE.sub("", seg)
            had_imperative = seg != before
        if strict and not had_imperative and "?" not in raw_seg and "？" not in raw_seg:
            continue
        seg = seg.strip(" :：-—")
        if len(seg) < 3 or _PROCEDURAL_RE.match(seg):
            continue
        if len(seg) > 260:
            seg = seg[:260].rsplit(" ", 1)[0] or seg[:260]
        if total + len(seg) > 320 and picked:
            break
        picked.append(seg)
        total += len(seg)
        if len(picked) >= 2:
            break
    return " ; ".join(picked)


def _task_text_question(case, strict=True):
    """Return (question_text, source_key) from task prose on the case or nested containers."""
    for tk in TASK_TEXT_KEYS:
        v, k = _get_ci(case, [tk])
        if isinstance(v, str) and v.strip():
            src_name = "task.md" if str(k) == "_external_task_text" else str(k)
            q3 = _question_from_task_text(v, strict=strict)
            if q3:
                return q3, src_name
    for sub in ("input", "data", "case", "task", "task_spec", "spec", "task_info"):
        v, _ = _get_ci(case, [sub])
        if isinstance(v, dict):
            for tk in TASK_TEXT_KEYS:
                v2, k2 = _get_ci(v, [tk])
                if isinstance(v2, str) and v2.strip():
                    q3 = _question_from_task_text(v2, strict=strict)
                    if q3:
                        return q3, "%s.%s" % (sub, k2)
    return None


def _queries_as_question(case):
    """Use actual query-input texts as the retrieval topic when no explicit research question exists."""
    if not isinstance(case, dict):
        return ""
    sources = [case]
    for sub in ("input", "data", "case_input", "task_spec"):
        v, _ = _get_ci(case, [sub])
        if isinstance(v, dict):
            sources.append(v)
    for src in sources:
        for qkey in QUERY_CONTAINER_KEYS:
            qv, _ = _get_ci(src, [qkey])
            texts = []
            if isinstance(qv, list):
                for it in qv:
                    t = it.strip() if isinstance(it, str) else _query_text(it)
                    if t and t.strip():
                        texts.append(t.strip())
            elif isinstance(qv, dict):
                for _qid, sub in qv.items():
                    if isinstance(sub, str):
                        t = sub.strip()
                    elif isinstance(sub, (dict, list)):
                        t = _query_text(sub)
                    else:
                        t = ""
                    if t and t.strip():
                        texts.append(t.strip())
            elif isinstance(qv, str) and qv.strip():
                texts.append(qv.strip())
            uniq = list(dict.fromkeys(texts))
            if uniq:
                return " ; ".join(uniq)[:320]
    return ""


def extract_research_question(case):
    parts = []
    key = None
    scopes = []
    if isinstance(case, dict):
        scopes.append(("", case))
        for sub in ("input", "data", "case", "task_data", "task", "task_spec", "spec"):
            v, _ = _get_ci(case, [sub])
            if isinstance(v, dict):
                scopes.append((sub + ".", v))
    strong_keys = [k for k in QUESTION_KEYS if str(k).lower() != "title"]
    for prefix, scope in scopes:
        q, k = _get_ci(scope, strong_keys)
        if q is None:
            continue
        vals = [s.strip() for s in _collect_strings(q) if s.strip()]
        if vals:
            parts = vals
            key = prefix + str(k)
            break
    if not parts:
        # 1) labeled question or interrogative/imperative topic sentence in task prose
        hit = _task_text_question(case, strict=True)
        if hit:
            parts.append(hit[0])
            key = hit[1]
    if not parts:
        # 2) actual query inputs as retrieval topic when no explicit question exists
        qt = _queries_as_question(case)
        if qt:
            parts.append(qt)
            key = "queries"
    if not parts:
        # 3) generic title field only when no stronger question source exists
        for prefix, scope in scopes:
            q, k = _get_ci(scope, ["title"])
            if q is None:
                continue
            vals = [s.strip() for s in _collect_strings(q) if s.strip()]
            if vals:
                parts = vals
                key = prefix + str(k)
                break
    if not parts:
        # 4) loose task-prose fallback (may pick descriptive sentences)
        hit = _task_text_question(case, strict=False)
        if hit:
            parts.append(hit[0])
            key = hit[1]
    text = " ; ".join(dict.fromkeys(parts))
    return text, (key if parts else None)


def build_terms(case):
    """Interpret criteria into weighted term tables and exclusion clauses."""
    crit = extract_criteria(case)
    question, qsrc = extract_research_question(case)
    term_map = {}

    def add_term(term):
        key = (term["group"], term["kind"], term["stems"])
        if key in term_map:
            old = term_map[key]
            new_weight = max(old["weight"], term["weight"])
            if term["source"] not in old["sources"]:
                new_weight += 1.0
                old["sources"].append(term["source"])
            old["weight"] = new_weight
            if len(term["display"]) > len(old["display"]):
                old["display"] = term["display"]
            if term.get("aliases"):
                old["aliases"] = tuple(dict.fromkeys(list(old.get("aliases", ())) + list(term.get("aliases", ()))))
        else:
            item = dict(term)
            item["sources"] = [term["source"]]
            term_map[key] = item

    # question terms
    for seg in split_clauses(question, extra_or=False):
        ts, _ = build_terms_from_clause(seg, 2.0, "topic", "question")
        for t in ts:
            add_term(t)
    # include clauses
    for clause in crit["include"]:
        group = clause["group"]
        base = 4.0 if group == "population" else 3.0
        ts, _ = build_terms_from_clause(clause["text"], base, group, "include")
        for t in ts:
            add_term(t)
    # exclusion clauses
    ex_clauses = []
    for clause in crit["exclude"]:
        ts, toks = build_terms_from_clause(clause["text"], 4.0, "exclude", "exclude", drop_generic=True)
        if not ts:
            continue
        words = [t for t in ts if t["kind"] == "word"]
        phrases = [t for t in ts if t["kind"] == "phrase"]
        ex_clauses.append({
            "text": clause["text"],
            "origin": clause.get("origin"),
            "words": words,
            "phrases": phrases,
        })
    all_terms = list(term_map.values())
    acr_expansions = {}
    for t in all_terms:
        for al in t.get("aliases", ()) or ():
            if len(al) == 1:
                acr_expansions.setdefault(al[0], [])
                if tuple(t["stems"]) not in acr_expansions[al[0]]:
                    acr_expansions[al[0]].append(tuple(t["stems"]))
    for t in all_terms:
        if t["kind"] == "word" and len(t["stems"]) == 1:
            exps = acr_expansions.get(t["stems"][0])
            if exps:
                merged = list(t.get("aliases", ()) or ())
                for e in exps:
                    if len(e) >= 2 and e not in merged:
                        merged.append(e)
                t["aliases"] = tuple(merged)
    groups = {
        "topic": [t for t in all_terms if t["group"] == "topic"],
        "population": [t for t in all_terms if t["group"] == "population"],
        "design": [t for t in all_terms if t["group"] == "design"],
    }
    include_stems = set()
    include_displays = {}
    for g in ("topic", "population", "design"):
        for t in groups[g]:
            if "include" not in (t.get("sources") or []):
                continue
            for s in t["stems"]:
                include_stems.add(s)
                include_displays.setdefault(s, t["display"])
            for al in t.get("aliases", ()) or ():
                for s in al:
                    include_stems.add(s)
                    include_displays.setdefault(s, t["display"])
    criteria_conflicts = []
    seen_conf = set()
    for c in ex_clauses:
        for t in c["words"]:
            for s in t["stems"]:
                if s in include_stems and s not in seen_conf:
                    seen_conf.add(s)
                    criteria_conflicts.append({
                        "term": include_displays.get(s) or t["display"],
                        "stems": list(t["stems"]),
                        "clause": c["text"],
                        "note": "同一词项同时出现在纳入与排除条款；按硬性排除优先处理，并提示人工确认标准是否冲突",
                    })
    return {
        "question": question,
        "question_source": qsrc,
        "terms": groups,
        "exclude_clauses": ex_clauses,
        "time_range": crit["time_range"],
        "time_sources": crit["time_sources"],
        "criteria_keys": crit["found_keys"],
        "include_clauses": crit["include"],
        "exclude_clauses_raw": crit["exclude"],
        "criteria_conflicts": criteria_conflicts,
        "no_criteria": not (groups["topic"] or groups["population"] or groups["design"]),
    }


def _pick(record, keys):
    low = {str(k).lower(): k for k in record}
    for key in keys:
        if key.lower() in low:
            v = record[low[key.lower()]]
            if v is not None:
                return v, low[key.lower()]
    return None, None


def _as_text(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "; ".join(_as_text(x) for x in v if x is not None)
    if isinstance(v, dict):
        return "; ".join(str(x) for x in v.values() if x is not None)
    return str(v)


def _parse_year(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        y = int(v)
        return y if 1900 <= y <= 2100 else None
    m = YEAR_RE.search(str(v))
    return int(m.group(1)) if m else None


def normalize_doi(v):
    s = _as_text(v).strip().lower()
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s)
    s = s.strip().strip("/").rstrip(".")
    return s


def _author_name(x):
    if isinstance(x, dict):
        nested = x.get("author") if isinstance(x.get("author"), dict) else None
        for src in ([nested] if nested else []) + [x]:
            for key in ("name", "full_name", "fullname", "raw_author_name", "display_name", "displayName"):
                v = src.get(key)
                if isinstance(v, str) and v.strip():
                    return v.strip()
            family = src.get("family") or src.get("last") or src.get("last_name") or src.get("surname")
            given = src.get("given") or src.get("first") or src.get("first_name")
            if family and given:
                return "%s %s" % (str(given).strip(), str(family).strip())
            if family:
                return str(family).strip()
            if given:
                return str(given).strip()
        return ""
    return "" if x is None else str(x)


def normalize_authors(v):
    if v is None:
        return []
    if isinstance(v, (list, tuple)):
        out = []
        for x in v:
            name = _author_name(x)
            if name.strip():
                out.append(name.strip())
        return out
    if isinstance(v, dict):
        single = _author_name(v)
        return [single] if single.strip() else []
    s = _as_text(v)
    if not s.strip():
        return []
    parts = re.split(r"\s*;\s*|\s+and\s+|\s*\|\s*", s)
    return [p.strip() for p in parts if p.strip()]


def _venue_text(v):
    if isinstance(v, dict):
        for key in ("display_name", "displayName", "name", "title", "journal", "venue", "source"):
            x = v.get(key)
            if isinstance(x, str) and x.strip():
                return x.strip()
            if isinstance(x, dict):
                inner = _venue_text(x)
                if inner:
                    return inner
        return _as_text(v).strip()
    return _as_text(v).strip()


def _keywords_text(v):
    if isinstance(v, str):
        return v.strip()
    parts = []
    if isinstance(v, (list, tuple)):
        for item in v:
            t = _keywords_text(item)
            if t:
                parts.append(t)
    elif isinstance(v, dict):
        for key in ("display_name", "displayName", "name", "keyword", "term", "value", "text"):
            x = v.get(key)
            if isinstance(x, str) and x.strip():
                parts.append(x.strip())
                break
        else:
            for key in ("keywords", "items", "values", "terms"):
                x = v.get(key)
                if isinstance(x, (list, tuple, dict, str)):
                    t = _keywords_text(x)
                    if t:
                        parts.append(t)
                    break
    return "; ".join(dict.fromkeys(p for p in parts if p))


def _deep_find_scalar(obj, names, depth=0, max_depth=3):
    if depth > max_depth:
        return None
    if isinstance(obj, dict):
        low = {str(k).lower(): v for k, v in obj.items()}
        for name in names:
            v = low.get(name)
            if v is not None and not isinstance(v, (dict, list)) and str(v).strip():
                return v
        for v in obj.values():
            r = _deep_find_scalar(v, names, depth + 1, max_depth)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj[:20]:
            r = _deep_find_scalar(v, names, depth + 1, max_depth)
            if r is not None:
                return r
    return None


def _reconstruct_inverted_index(value):
    if not isinstance(value, dict) or not value:
        return ""
    pairs = []
    for word, positions in value.items():
        if not isinstance(positions, (list, tuple)):
            continue
        for pos in positions:
            if isinstance(pos, int):
                pairs.append((pos, str(word)))
    pairs.sort(key=lambda x: (x[0], x[1]))
    return " ".join(w for _, w in pairs)


def first_author_surname(authors):
    if not authors:
        return ""
    a = authors[0].strip()
    if "," in a:
        return norm_text(a.split(",")[0])
    toks = norm_text(a).split()
    return toks[-1] if toks else ""


QUERY_CONTAINER_KEYS = [
    "queries", "searches", "search_queries", "query_records", "query_log", "search_log",
    "query_inputs", "search_inputs", "retrieval_queries", "search_requests", "query_runs",
]
QUERY_TEXT_KEYS = ["query", "query_text", "querytext", "question", "text", "search_query", "terms", "q"]
RECORD_MARKER_KEYS = {"title", "abstract", "doi", "paper_title", "article_title", "abstracttext",
                      "abstract_text", "display_name", "displayname", "abstract_inverted_index"}
LIST_WRAPPER_KEYS = ("candidates", "records", "papers", "items", "documents", "results", "hits",
                     "search_results", "candidate_records", "articles", "entries", "corpus")


def _looks_like_record(d):
    if not isinstance(d, dict):
        return False
    low = {str(k).lower(): k for k in d}
    for ck in LIST_WRAPPER_KEYS:
        if ck in low and isinstance(d[low[ck]], (list, dict)):
            return False
    return bool(set(low) & RECORD_MARKER_KEYS)


def _query_text(item):
    if isinstance(item, (list, tuple)):
        parts = [_query_text(x) for x in item]
        return "; ".join(dict.fromkeys(p for p in parts if p))
    if not isinstance(item, dict):
        return str(item).strip() if isinstance(item, str) else ""
    for key in QUERY_TEXT_KEYS:
        v, _ = _get_ci(item, [key])
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return str(v)
    return ""


def _find_record_lists(node, path, out, depth=0):
    if depth > 5:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, (dict, list)):
                _find_record_lists(v, path + [str(k)], out, depth + 1)
    elif isinstance(node, list):
        dicts = [x for x in node if isinstance(x, dict)]
        if dicts and len(dicts) * 5 >= len(node) * 4:
            recs = [x for x in dicts if _looks_like_record(x)]
            if recs and len(recs) * 5 >= len(dicts) * 4:
                out.append((path, [x for x in node if isinstance(x, dict)]))
                return
        for v in node:
            if isinstance(v, (dict, list)):
                _find_record_lists(v, path, out, depth + 1)


def find_candidates(case):
    """Return list of (raw_record, context dict)."""
    results = []
    root, key = _get_ci(case, CANDIDATE_CONTAINER_KEYS)
    if root is not None:
        _add_candidates(root, {}, results)
    for qkey in QUERY_CONTAINER_KEYS:
        qv, qk = _get_ci(case, [qkey])
        if isinstance(qv, list):
            for item in qv:
                if isinstance(item, dict):
                    qtext = _query_text(item)
                    found = False
                    for ck in CANDIDATE_CONTAINER_KEYS:
                        cv, _ = _get_ci(item, [ck])
                        if isinstance(cv, (list, dict)):
                            _add_query_candidates(cv, {"query": qtext, "query_source": str(qk)}, results)
                            found = True
                            break
                    if not found and _looks_like_record(item):
                        _add_candidates([item], {"query": qtext, "query_source": str(qk)}, results)
        elif isinstance(qv, dict):
            for qid, sub in qv.items():
                if isinstance(sub, dict):
                    qtext = _query_text(sub) or str(qid)
                    found = False
                    for ck in CANDIDATE_CONTAINER_KEYS:
                        cv, _ = _get_ci(sub, [ck])
                        if isinstance(cv, (list, dict)):
                            _add_query_candidates(cv, {"query": qtext, "query_source": str(qk)}, results)
                            found = True
                            break
                    if not found and _looks_like_record(sub):
                        _add_candidates([sub], {"query": qtext, "query_source": str(qk)}, results)
                elif isinstance(sub, list):
                    _add_query_candidates(sub, {"query": str(qid), "query_source": str(qk)}, results)
    if not results:
        for sub in ("input", "data", "case", "case_input", "payload", "task", "task_spec"):
            sv, sk = _get_ci(case, [sub])
            if isinstance(sv, dict):
                cv, ck = _get_ci(sv, CANDIDATE_CONTAINER_KEYS)
                if cv is not None:
                    _add_candidates(cv, {"candidate_key": "%s.%s" % (sk, ck)}, results)
                    if results:
                        break
    if not results and isinstance(case, dict):
        best = None
        for k, v in case.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                if any((set(str(kk).lower() for kk in x) & RECORD_MARKER_KEYS) for x in v):
                    if best is None or len(v) > len(best[1]):
                        best = (k, v)
        if best is not None:
            _add_candidates(best[1], {"candidate_key": best[0]}, results)
    if not results:
        found_lists = []
        _find_record_lists(case, [], found_lists)
        for path, items in found_lists:
            _add_candidates(items, {"candidate_key": ".".join(path) or "root"}, results)
    container_key = key
    if results and results[0][1].get("_container_key"):
        container_key = results[0][1].get("_container_key")
    if not container_key:
        for _raw, ctx in results:
            if ctx.get("candidate_key"):
                container_key = ctx["candidate_key"]
                break
    return results, container_key


def _add_query_candidates(value, context, results):
    """Collect candidates listed inside a query container (query log entry).

    Query logs often reference candidates by ID string only (e.g. [{"query": "...",
    "candidates": ["P1", "P2"]}]). Such references are not records: string refs and
    id-only dict stubs are passed on as ``_ref_id``/stub entries so
    normalize_candidates can remember the query text as a hint without inventing
    placeholder records.
    """
    if isinstance(value, list):
        dicts = [x for x in value if isinstance(x, dict)]
        if dicts and len(dicts) * 5 >= len(value) * 4:
            for item in value:
                if isinstance(item, dict):
                    results.append((item, dict(context)))
                elif isinstance(item, str) and item.strip():
                    results.append(({"_ref_id": item.strip()}, dict(context)))
        elif dicts:
            _add_candidates(dicts, context, results)
            for item in value:
                if isinstance(item, str) and item.strip():
                    results.append(({"_ref_id": item.strip()}, dict(context)))
        else:
            for item in value:
                if isinstance(item, str) and item.strip():
                    results.append(({"_ref_id": item.strip()}, dict(context)))
        return
    if isinstance(value, dict):
        if _looks_like_record(value):
            results.append((value, dict(context)))
            return
        for inner in LIST_WRAPPER_KEYS:
            iv, _ = _get_ci(value, [inner])
            if isinstance(iv, (list, dict)):
                _add_query_candidates(iv, context, results)
                return
        if len(value) <= 3 and all(isinstance(v, (str, int, float)) for v in value.values()):
            results.append((value, dict(context)))
            return
        _add_candidates(value, context, results)
        return
    if isinstance(value, str) and value.strip():
        results.append(({"_ref_id": value.strip()}, dict(context)))


def _add_candidates(value, context, results):
    if isinstance(value, dict):
        if _looks_like_record(value):
            results.append((value, dict(context)))
            return
        for inner in LIST_WRAPPER_KEYS:
            iv, _ = _get_ci(value, [inner])
            if isinstance(iv, (list, dict)):
                _add_candidates(iv, context, results)
                return
        list_vals = []
        for _k, v in value.items():
            if isinstance(v, list) and v and isinstance(v[0], dict) and any(_looks_like_record(x) for x in v if isinstance(x, dict)):
                list_vals.append([x for x in v if isinstance(x, dict) and _looks_like_record(x)])
        if list_vals:
            for v in list_vals:
                _add_candidates(v, context, results)
            return
        dict_vals = [v for v in value.values() if isinstance(v, dict)]
        if len(value) >= 2 and len(dict_vals) == len(value) and not (set(str(k).lower() for k in value) & RECORD_MARKER_KEYS):
            for k, v in value.items():
                if _looks_like_record(v):
                    rec = dict(v)
                    low = {str(x).lower() for x in rec}
                    if not (low & {"id", "record_id", "paper_id", "candidate_id", "document_id"}):
                        rec["id"] = str(k)
                    results.append((rec, dict(context)))
                else:
                    _add_candidates(v, context, results)
            return
        results.append((value, dict(context)))
        return
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                results.append((item, dict(context)))
            else:
                results.append(({"_non_dict": True, "_raw": str(item)}, dict(context)))


def normalize_candidates(case):
    raw_items, container_key = find_candidates(case)
    records = []
    warnings = []
    used_ids = {}
    # Query containers may list id-only references to candidates defined elsewhere.
    # Such refs/stubs are never real records: remember query text as a hint, drop the
    # placeholder, and report refs that cannot be resolved to any candidate record.
    content_ids = set()
    query_hints = {}
    ref_keys = {"id", "record_id", "paper_id", "candidate_id", "document_id", "recordid",
                "paperid", "candidateid", "documentid", "query", "query_id", "search_query",
                "search_id", "rank", "score", "note", "source"}
    for raw, ctx in raw_items:
        if not isinstance(raw, dict) or "_non_dict" in raw:
            continue
        if "_ref_id" in raw:
            query_hints.setdefault(str(raw["_ref_id"]).strip().lower(), ctx.get("query", ""))
            continue
        rid_raw, _ = _pick(raw, FIELD_SYNONYMS["id"])
        if rid_raw is None or not str(rid_raw).strip():
            continue
        rid_low = str(rid_raw).strip().lower()
        has_content = bool(_as_text(_pick(raw, FIELD_SYNONYMS["title"])[0]).strip()
                           or _pick(raw, FIELD_SYNONYMS["abstract"])[0]
                           or _pick(raw, FIELD_SYNONYMS["doi"])[0])
        if has_content:
            content_ids.add(rid_low)
        elif ctx.get("query"):
            query_hints.setdefault(rid_low, ctx.get("query"))
    filtered = []
    dropped_refs = 0
    unresolved_refs = []
    for raw, ctx in raw_items:
        if isinstance(raw, dict) and "_ref_id" in raw:
            rid = str(raw["_ref_id"]).strip()
            if rid.lower() in content_ids:
                dropped_refs += 1
            else:
                unresolved_refs.append(rid)
            continue
        if isinstance(raw, dict) and "_non_dict" not in raw and ctx.get("query"):
            rid_raw, _ = _pick(raw, FIELD_SYNONYMS["id"])
            keys_low = {str(k).lower() for k in raw.keys()}
            if rid_raw is not None and str(rid_raw).strip() != "" and keys_low <= ref_keys:
                rid = str(rid_raw).strip()
                if rid.lower() in content_ids:
                    dropped_refs += 1
                else:
                    unresolved_refs.append(rid)
                continue
        filtered.append((raw, ctx))
    if dropped_refs or unresolved_refs:
        notes = []
        if dropped_refs:
            notes.append("%d id-only query references resolved to candidate records" % dropped_refs)
        if unresolved_refs:
            notes.append("%d query references without a matching candidate record were ignored: %s" % (
                len(unresolved_refs), ", ".join(sorted(set(unresolved_refs))[:5])))
        warnings.append("; ".join(notes))
    raw_items = filtered
    total_raw = len(raw_items)
    for idx, (raw, ctx) in enumerate(raw_items):
        if not isinstance(raw, dict) or "_non_dict" in raw:
            warnings.append("candidate %d is not an object; kept as pending record" % (idx + 1))
            syn = "rec-%03d" % (idx + 1)
            while syn in used_ids:
                used_ids[syn] += 1
                syn = "%s__dup%d" % (syn, used_ids[syn])
            used_ids[syn] = 1
            rec = {
                "id": syn, "input_id": syn, "title": "", "abstract": "",
                "year": None, "venue": "", "doi": "", "authors": [], "type": "", "keywords": "",
                "source": ctx.get("query_source", ""), "url": "", "query": ctx.get("query", ""),
                "input_index": idx,
                "flags": ["malformed_record", "missing_id", "missing_title", "missing_abstract",
                          "missing_year", "missing_venue", "missing_doi", "missing_authors", "missing_type"],
                "raw_keys": [], "extra": {}, "raw": {"_raw": str(raw.get("_raw") if isinstance(raw, dict) else raw)},
            }
            records.append(rec)
            continue
        flags = []
        rid_raw, idkey = _pick(raw, FIELD_SYNONYMS["id"])
        orig_id_low = str(rid_raw).strip().lower() if rid_raw is not None else ""
        if rid_raw is None or str(rid_raw).strip() == "":
            syn = "rec-%03d" % (idx + 1)
            while syn in used_ids:
                used_ids[syn] += 1
                syn = "%s__dup%d" % (syn, used_ids[syn])
            rid = syn
            flags.append("missing_id")
            input_id = rid
        else:
            input_id = str(rid_raw).strip()
            rid = input_id
            if rid in used_ids:
                used_ids[rid] += 1
                new_id = "%s__dup%d" % (rid, used_ids[rid])
                flags.append("duplicate_input_id")
                rid = new_id
                input_id = new_id
            used_ids[rid] = 1
        title = _as_text(_pick(raw, FIELD_SYNONYMS["title"])[0]).strip()
        abstract_val, abstract_key = _pick(raw, FIELD_SYNONYMS["abstract"])
        if isinstance(abstract_val, dict) and str(abstract_key).lower() in ("abstract_inverted_index", "abstractinvertedindex"):
            abstract_val = _reconstruct_inverted_index(abstract_val)
        abstract = _as_text(abstract_val).strip()
        if not abstract:
            inv, _ = _pick(raw, ["abstract_inverted_index", "abstractinvertedindex"])
            if isinstance(inv, dict):
                abstract = _reconstruct_inverted_index(inv).strip()
        year_raw, _ = _pick(raw, FIELD_SYNONYMS["year"])
        year = _parse_year(year_raw)
        if year_raw is not None and year is None:
            flags.append("unparsed_year")
        venue = _venue_text(_pick(raw, FIELD_SYNONYMS["venue"])[0])
        if not venue:
            venue = _venue_text(_pick(raw, ["primary_location", "host_venue"])[0])
        doi = normalize_doi(_pick(raw, FIELD_SYNONYMS["doi"])[0])
        if not doi:
            doi = normalize_doi(_deep_find_scalar(raw, ["doi"]))
        authors = normalize_authors(_pick(raw, FIELD_SYNONYMS["authors"])[0])
        query_ctx = _as_text(_pick(raw, ["query", "query_id", "search_query", "search_id"])[0]).strip()
        type_raw, type_key = _pick(raw, FIELD_SYNONYMS["type"])
        rtype = _as_text(type_raw).strip()
        keywords = _keywords_text(_pick(raw, FIELD_SYNONYMS["keywords"])[0])
        source = _as_text(_pick(raw, FIELD_SYNONYMS["source"])[0]).strip() or ctx.get("query_source", "")
        url = _as_text(_pick(raw, FIELD_SYNONYMS["url"])[0]).strip()
        if not url:
            url = _as_text(_deep_find_scalar(raw, ["landing_page_url", "landingpageurl", "url", "link", "href"])).strip()
        if not title:
            flags.append("missing_title")
        if not abstract:
            flags.append("missing_abstract")
        if year is None:
            flags.append("missing_year")
        if not venue:
            flags.append("missing_venue")
        if not doi:
            flags.append("missing_doi")
        if not authors:
            flags.append("missing_authors")
        if not type_key:
            flags.append("missing_type")
        if not source:
            source = ""
        known_lower = set()
        for v in FIELD_SYNONYMS.values():
            for k in v:
                known_lower.add(k.lower())
        for extra_key in ("annotations", "labels", "opinions", "votes", "decisions",
                          "screening_decision", "decision", "manual_label", "human_label",
                          "reviewers", "assessments", "fixture_label", "retracted", "is_retracted"):
            known_lower.add(extra_key.lower())
        extra = {k: v for k, v in raw.items() if str(k).lower() not in known_lower}
        rec = {
            "id": rid,
            "input_id": input_id if input_id is not None else rid,
            "title": title,
            "abstract": abstract,
            "year": year,
            "venue": venue,
            "doi": doi,
            "authors": authors,
            "type": rtype,
            "keywords": keywords,
            "source": source,
            "url": url,
            "query": query_ctx or ctx.get("query", "") or query_hints.get(orig_id_low, ""),
            "flags": flags,
            "raw_keys": sorted(str(k) for k in raw.keys()),
            "extra": extra,
            "raw": raw,
            "input_index": idx,
        }
        records.append(rec)
    return records, {
        "raw_candidate_count": total_raw,
        "container_key": container_key,
        "warnings": warnings,
    }


def detect_retracted(rec):
    raw = rec.get("raw", {})
    for key in ("retracted", "is_retracted"):
        v, _ = _pick(raw, [key])
        if v is True or (isinstance(v, str) and v.strip().lower() in ("true", "yes", "1")):
            return True
    text = (rec.get("title") or "") + " " + (rec.get("abstract") or "")[:200]
    return bool(RETRACT_RE.search(text))


def detect_preprint(rec):
    doi = (rec.get("doi") or "").lower()
    if any(doi.startswith(p) for p in PREPRINT_DOI_PREFIXES):
        return True
    if any(x in (rec.get("type") or "").lower() for x in ("preprint", "posted-content", "posted content")):
        return True
    blob = " ".join([rec.get("venue") or "", rec.get("type") or "", rec.get("source") or ""])
    return bool(PREPRINT_TEXT_RE.search(blob))


def detect_published(rec):
    if detect_preprint(rec):
        return False
    rtype = (rec.get("type") or "").lower()
    if any(x in rtype for x in ("journal", "article", "published", "proceedings", "conference-paper")):
        if "preprint" not in rtype:
            return True
    return bool(rec.get("venue")) and not detect_preprint(rec)


def detect_review(rec):
    rtype = (rec.get("type") or "").lower()
    if any(x in rtype for x in ("review", "meta-analysis", "meta analysis", "meta_analysis", "survey")):
        return True
    title = rec.get("title") or ""
    if REVIEW_RE.search(title) or re.match(r"^\s*(review|meta[- ]analysis)\s*[:.]", title, re.I):
        return True
    abstract = rec.get("abstract") or ""
    return bool(REVIEW_ABSTRACT_RE.search(abstract))


def detect_indirect(rec):
    rtype = (rec.get("type") or "").lower()
    if any(x in rtype for x in ("protocol", "editorial", "comment", "erratum", "qualitative")):
        return True
    blob = (rec.get("title") or "") + " " + (rec.get("abstract") or "")[:400]
    return bool(INDIRECT_RE.search(blob))


def extract_trial_ids(rec):
    blob = (rec.get("title") or "") + " " + (rec.get("abstract") or "")
    found = []
    for m in TRIAL_ID_RE.finditer(blob):
        val = re.sub(r"\s+", "", m.group(1)).upper()
        if val not in found:
            found.append(val)
    return sorted(found)


def opinion_decision(value):
    s = norm_text(value)
    tokens = set(s.split())
    if not tokens:
        return "unknown"
    keep = {"include", "included", "keep", "retain", "relevant", "core", "method", "background", "accept", "eligible", "yes", "in", "保留", "纳入", "相关"}
    exclude = {"exclude", "excluded", "reject", "irrelevant", "out", "no", "drop", "ineligible", "exclude_from_review", "排除", "不相关"}
    pending = {"maybe", "uncertain", "pending", "borderline", "unsure", "unclear", "review", "defer", "待定", "不确定"}
    if tokens & keep or any(w in s for w in ("include", "保留", "纳入")):
        if tokens & exclude or any(w in s for w in ("exclude", "排除")):
            return "unknown"
        return "keep"
    if tokens & exclude or any(w in s for w in ("exclude", "排除")):
        return "exclude"
    if tokens & pending or any(w in s for w in ("pending", "待定", "uncertain")):
        return "pending"
    return "unknown"


def collect_annotations(case, records):
    """Parse inline and top-level fixture opinions. Returns (by_record_id, unmatched)."""
    by_id = {}
    unmatched = []
    rec_ids = {r["id"] for r in records} | {r["input_id"] for r in records if r.get("input_id")}

    def add(item):
        rid = item.get("record_id")
        if rid is None or str(rid) not in rec_ids:
            unmatched.append(item)
            return
        by_id.setdefault(str(rid), []).append(item)

    def parse_value(value, rid, reviewer, source, note=None):
        if isinstance(value, list):
            for v in value:
                parse_value(v, rid, reviewer, source, note)
            return
        if isinstance(value, dict):
            dec_raw, dec_key = _pick(value, ["decision", "label", "verdict", "opinion", "judgement",
                                             "judgment", "vote", "screening", "suggestion", "status", "relevant"])
            local_rid = value.get("record_id") or value.get("id") or value.get("paper_id") or rid
            if dec_raw is None:
                nested = []
                for nk in ("opinions", "reviews", "annotations", "labels", "votes", "decisions",
                           "reviewer_opinions", "fixture_opinions", "conflicting_opinions"):
                    nv, _ = _get_ci(value, [nk])
                    if nv is not None and nv is not value:
                        nested.append(nv)
                if nested:
                    for nv in nested:
                        parse_value(nv, local_rid, None, source, note)
                    return
                mapped = []
                for rv, dv in value.items():
                    if isinstance(dv, str) and opinion_decision(dv) != "unknown":
                        mapped.append((str(rv), dv))
                if mapped and (len(mapped) == len(value) or len(mapped) >= 2):
                    for rv, dv in mapped:
                        parse_value(dv, local_rid, rv, source, note)
                    return
                if rid is None and not mapped:
                    for rv, dv in value.items():
                        parse_value(dv, None, str(rv), source)
                    return
                add({"record_id": local_rid, "reviewer": reviewer, "decision_raw": _as_text(value),
                     "decision": opinion_decision(value), "note": _as_text(note),
                     "source": source})
                return
            rev = value.get("reviewer") or value.get("annotator") or value.get("rater") or reviewer
            nt = value.get("note") or value.get("comment") or value.get("reason") or value.get("rationale") or note
            add({"record_id": local_rid, "reviewer": rev, "decision_raw": _as_text(dec_raw),
                 "decision": opinion_decision(dec_raw), "note": _as_text(nt),
                 "source": source})
            return
        if value is None:
            return
        add({"record_id": rid, "reviewer": reviewer, "decision_raw": _as_text(value),
             "decision": opinion_decision(value), "note": _as_text(note), "source": source})

    for rec in records:
        raw = rec.get("raw", {})
        if not isinstance(raw, dict):
            continue
        for key in INLINE_ANNOTATION_KEYS:
            v, kk = _pick(raw, [key])
            if v is None:
                continue
            if isinstance(v, str) and len(v) > 200:
                continue
            parse_value(v, rec["input_id"] or rec["id"], None, "inline:%s" % kk)
        for key, val in raw.items():
            lk = str(key).lower()
            if lk in {str(k).lower() for k in INLINE_ANNOTATION_KEYS}:
                continue
            if not re.match(r"^(reviewer|annotator|rater|opinion)([_\- ]?(?:[1-9]\d*|[a-z]))?$", lk):
                continue
            if not isinstance(val, str):
                continue
            text_val = val.strip()
            if not text_val or len(text_val) > 30 or len(text_val.split()) > 3:
                continue
            if opinion_decision(text_val) == "unknown":
                continue
            parse_value(text_val, rec["input_id"] or rec["id"], key, "inline:%s" % key)

    for key in ANNOTATION_LIST_KEYS:
        v, kk = _get_ci(case, [key])
        if v is None:
            continue
        if isinstance(v, list):
            for item in v:
                if isinstance(item, dict):
                    rid = None
                    for idkey in ("record_id", "candidate_id", "paper_id", "document_id", "id"):
                        if idkey in item:
                            rid = item[idkey]
                            break
                    if rid is None:
                        continue
                    parse_value(item, rid, item.get("reviewer") or item.get("annotator") or item.get("rater"),
                                "top_level:%s" % kk)
                elif isinstance(item, dict):
                    continue
        elif isinstance(v, dict):
            for rid, val in v.items():
                if str(rid).lower() in ("note", "description"):
                    continue
                parse_value(val, rid, None, "top_level:%s" % kk)

    # also check nested input containers for top-level annotation lists
    for sub in ("input", "data", "case", "case_input"):
        sv, _ = _get_ci(case, [sub])
        if isinstance(sv, dict):
            for key in ANNOTATION_LIST_KEYS:
                v, kk = _get_ci(sv, [key])
                if v is None:
                    continue
                if isinstance(v, list):
                    for item in v:
                        if isinstance(item, dict):
                            rid = item.get("record_id") or item.get("candidate_id") or item.get("paper_id") or item.get("id")
                            if rid is None:
                                continue
                            parse_value(item, rid, item.get("reviewer") or item.get("annotator"),
                                        "top_level:%s.%s" % (sub, kk))
                elif isinstance(v, dict):
                    for rid, val in v.items():
                        parse_value(val, rid, None, "top_level:%s.%s" % (sub, kk))

    return by_id, unmatched


def build_views(rec):
    views = {}
    for field in ("title", "abstract", "keywords", "type", "venue"):
        text = rec.get(field) or ""
        if isinstance(text, (list, tuple)):
            text = "; ".join(str(x) for x in text)
        toks = raw_tokens(text)
        content = [t for t in toks if t["content"]]
        views[field] = {
            "text": text,
            "tokens": toks,
            "content": content,
            "content_stems": [t["stem"] for t in content],
            "stem_set": {t["stem"] for t in toks if not t["num"]},
        }
    return views


def match_term_in_field(term, view):
    if not view["text"]:
        return None
    if term["kind"] == "word":
        target = term["stems"][0]
        targets = {target}
        if term.get("group") != "exclude":
            # equivalence expansion applies to relevance terms only; exclusion clauses
            # stay literal so e.g. excluding "telehealth" cannot drop a paper saying "online"
            targets.update(EQUIV_STEMS.get(target, ()))
        for t in view["content"]:
            if t["stem"] in targets:
                return t, t
        for alias in term.get("aliases", ()) or ():
            al = list(alias)
            m = len(al)
            if m < 2 or len(view["content"]) < m:
                continue
            seq_w = view["content_stems"]
            for i in range(0, len(seq_w) - m + 1):
                if seq_w[i:i + m] == al:
                    return view["content"][i], view["content"][i + m - 1]
        return None
    stems = list(term["stems"])
    seq = view["content_stems"]
    n = len(stems)
    if n == 0 or len(seq) < n:
        return None
    first = None
    for i in range(0, len(seq) - n + 1):
        if seq[i:i + n] == stems:
            first = view["content"][i]
            last = view["content"][i + n - 1]
            return first, last
    for alias in term.get("aliases", ()) or ():
        al = list(alias)
        m = len(al)
        if m == 0 or len(seq) < m:
            continue
        for i in range(0, len(seq) - m + 1):
            if seq[i:i + m] == al:
                first = view["content"][i]
                last = view["content"][i + m - 1]
                return first, last
    return None


def is_negated(view, first_tok, last_tok):
    toks = view["tokens"]
    i1 = first_tok["idx"]
    i2 = last_tok["idx"]
    before = [t["stem"] for t in toks[max(0, i1 - 2):i1]]
    after = [t["stem"] for t in toks[i2 + 1:i2 + 3]]
    return any(x in NEGATION_CUES for x in before) or any(x in NEGATION_CUES for x in after)


def make_quote(text, start, end, pad=30, max_len=170):
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    if e - s > max_len:
        s = max(0, start - 40)
        e = min(len(text), s + max_len)
    while s < start and text[s].isspace():
        s += 1
    while e > end and text[e - 1].isspace():
        e -= 1
    return s, e


def match_term(term, views):
    """Best field match for a relevance term; prefers abstract > keywords > title."""
    for field in ("abstract", "keywords", "title"):
        view = views[field]
        m = match_term_in_field(term, view)
        if m is not None:
            first, last = m
            if is_negated(view, first, last):
                continue
            start, end = make_quote(view["text"], first["start"], last["end"])
            return {
                "field": field,
                "start": start,
                "end": end,
                "quote": view["text"][start:end],
                "term": term["display"],
                "group": term["group"],
                "weight": term["weight"],
                "factor": FIELD_FACTORS[field],
                "kind": term["kind"],
                "sources": term["sources"],
            }
    return None


def coverage_of(terms_list, views):
    total = sum(t["weight"] for t in terms_list)
    if total <= 0:
        return {"present": False, "coverage": 0.0, "total_weight": 0.0, "hit_weight": 0.0,
                "terms_total": 0, "terms_hit": 0, "matches": []}
    hit_weight = 0.0
    matches = []
    for t in terms_list:
        m = match_term(t, views)
        if m is not None:
            hit_weight += t["weight"] * m["factor"]
            matches.append(m)
    return {
        "present": True,
        "coverage": round(hit_weight / total, 4),
        "total_weight": round(total, 2),
        "hit_weight": round(hit_weight, 2),
        "terms_total": len(terms_list),
        "terms_hit": len(matches),
        "matches": matches,
    }


def exclusion_hit(clause, views):
    for t in clause["phrases"]:
        for field in ("title", "type", "abstract", "venue", "keywords"):
            view = views[field]
            m = match_term_in_field(t, view)
            if m is not None:
                first, last = m
                if is_negated(view, first, last):
                    continue
                start, end = make_quote(view["text"], first["start"], last["end"])
                return {"term": t["display"], "field": field, "start": start, "end": end,
                        "quote": view["text"][start:end], "clause": clause["text"]}
    words = clause["words"]
    if not words:
        return None
    if len(words) == 1:
        t = words[0]
        for field in ("title", "type", "abstract", "venue", "keywords"):
            view = views[field]
            m = match_term_in_field(t, view)
            if m is not None:
                first, last = m
                if is_negated(view, first, last):
                    continue
                start, end = make_quote(view["text"], first["start"], last["end"])
                return {"term": t["display"], "field": field, "start": start, "end": end,
                        "quote": view["text"][start:end], "clause": clause["text"]}
        return None
    # multi-word clause: require all terms present in title/abstract/type
    found = []
    for t in words:
        hit = None
        for field in ("title", "abstract", "type", "venue", "keywords"):
            view = views[field]
            m = match_term_in_field(t, view)
            if m is not None:
                first, last = m
                if is_negated(view, first, last):
                    continue
                start, end = make_quote(view["text"], first["start"], last["end"])
                hit = {"term": t["display"], "field": field, "start": start, "end": end,
                       "quote": view["text"][start:end], "clause": clause["text"]}
                break
        if hit is None:
            return None
        found.append(hit)
    return found[0]


def completeness_score(rec):
    score = 0
    score += 2 if rec.get("title") else 0
    score += 3 if rec.get("abstract") else 0
    score += 2 if rec.get("year") is not None else 0
    score += 1 if rec.get("venue") else 0
    score += 1 if rec.get("doi") else 0
    score += 1 if rec.get("authors") else 0
    return score


def title_tokens_key(title):
    return [t["stem"] for t in raw_tokens(title or "") if t["content"]]


def jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))


def build_dedup_groups(records):
    n = len(records)
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    doi_map = {}
    title_map = {}
    for i, rec in enumerate(records):
        doi = rec.get("doi") or ""
        if doi.startswith("10."):
            if doi in doi_map:
                union(i, doi_map[doi])
            else:
                doi_map[doi] = i
        tk = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", norm_text(rec.get("title") or ""))
        if tk:
            if tk in title_map:
                union(i, title_map[tk])
            else:
                title_map[tk] = i
    if n <= 2000:
        tok_cache = [title_tokens_key(r.get("title")) for r in records]
        abs_cache = [title_tokens_key(r.get("abstract")) for r in records]
        fa_cache = [first_author_surname(r.get("authors")) for r in records]
        trial_cache = [bool(extract_trial_ids(r)) for r in records]
        for i in range(n):
            for j in range(i + 1, n):
                if find(i) == find(j):
                    continue
                yr_i, yr_j = records[i].get("year"), records[j].get("year")
                fa_i, fa_j = fa_cache[i], fa_cache[j]
                author_ok = bool(fa_i and fa_j and fa_i == fa_j)
                year_ok = (yr_i is None or yr_j is None or abs(yr_i - yr_j) <= 1)
                year_same = (yr_i is not None and yr_i == yr_j)
                no_trials = not (trial_cache[i] or trial_cache[j])
                title_jac = jaccard(tok_cache[i], tok_cache[j]) if tok_cache[i] and tok_cache[j] else 0.0
                if title_jac >= 0.92 and (author_ok or year_ok):
                    union(i, j)
                    continue
                # looser near-duplicate rules require the exact same year and no trial
                # registration id: multiple reports of one trial must stay separate
                # (they are linked through linked_reports instead of being merged)
                if title_jac >= 0.85 and author_ok and year_same and no_trials:
                    union(i, j)
                    continue
                if (no_trials and author_ok and year_ok and len(abs_cache[i]) >= 12
                        and len(abs_cache[j]) >= 12 and jaccard(abs_cache[i], abs_cache[j]) >= 0.90):
                    union(i, j)
    groups_map = {}
    for i in range(n):
        groups_map.setdefault(find(i), []).append(i)
    groups = []
    for root_idx in sorted(groups_map, key=lambda r: min(groups_map[r])):
        member_idxs = groups_map[root_idx]
        groups.append([records[i] for i in member_idxs])
    return groups


def choose_representative(members):
    def rank(rec):
        preprint_pen = 1 if detect_preprint(rec) else 0
        published_bonus = 0 if detect_published(rec) else 1
        return (preprint_pen, published_bonus, -completeness_score(rec),
                0 if rec.get("abstract") else 1, rec["id"], rec.get("input_index", 0))
    return sorted(members, key=rank)[0]


def duplicate_relation(rec, rep):
    if rec.get("doi") and rep.get("doi") and rec["doi"] == rep["doi"]:
        return "duplicate_record_same_doi"
    if detect_preprint(rec) and detect_published(rep):
        return "preprint_of_published"
    tk_r = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", norm_text(rec.get("title") or ""))
    tk_p = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", norm_text(rep.get("title") or ""))
    if tk_r and tk_r == tk_p:
        return "duplicate_title_record"
    return "near_duplicate_same_study"


def group_opinions(members, annotations):
    opinions = []
    seen = set()
    for rec in members:
        for rid in (rec.get("input_id"), rec.get("id")):
            if rid is None:
                continue
            for op in annotations.get(str(rid), []):
                key = (str(op.get("reviewer")), str(op.get("decision_raw")), str(op.get("decision")), str(op.get("source")))
                if key in seen:
                    continue
                seen.add(key)
                item = dict(op)
                item["record_id"] = str(rid)
                opinions.append(item)
    return opinions


def combine_coverage(cov_topic, cov_pop, cov_design):
    parts = [("topic", cov_topic, 0.60)]
    if cov_pop["present"] and cov_design["present"]:
        parts = [("topic", cov_topic, 0.60), ("population", cov_pop, 0.20), ("design", cov_design, 0.20)]
    elif cov_pop["present"]:
        parts = [("topic", cov_topic, 0.65), ("population", cov_pop, 0.35)]
    elif cov_design["present"]:
        parts = [("topic", cov_topic, 0.65), ("design", cov_design, 0.35)]
    total = sum(c["coverage"] * w for _, c, w in parts)
    return round(total, 4), {name: round(c["coverage"], 4) for name, c, _ in parts}


def screen_unique(rec, terms, time_range, opinions, title_only_mode=False):
    views = build_views(rec)
    flags = set(rec.get("flags", []))
    reasons = []
    evidence = []
    exclusion_hits = []
    score_components = {}
    year = rec.get("year")
    criteria_missing = bool(terms.get("no_criteria"))
    has_abs = bool((rec.get("abstract") or "").strip())
    is_retracted = detect_retracted(rec)
    is_preprint = detect_preprint(rec)
    is_published = detect_published(rec)
    is_review = detect_review(rec) and not rec.get("_question_asks_review")
    is_indirect = detect_indirect(rec)
    if is_retracted:
        flags.add("retracted")
    if is_preprint:
        flags.add("preprint")
    if is_review:
        flags.add("review_detected")
    if is_indirect:
        flags.add("indirect_design")

    cov_topic = coverage_of(terms["terms"]["topic"], views)
    cov_pop = coverage_of(terms["terms"]["population"], views)
    cov_design = coverage_of(terms["terms"]["design"], views)
    combined, part_cov = combine_coverage(cov_topic, cov_pop, cov_design)

    # all matched relevance evidence
    rel_matches = cov_topic["matches"] + cov_pop["matches"] + cov_design["matches"]
    for m in rel_matches:
        evidence.append({
            "record_id": rec["id"], "field": m["field"], "start": m["start"], "end": m["end"],
            "quote": m["quote"], "term": m["term"], "role": m["group"], "weight": m["weight"],
        })

    # 1. hard exclusion: retracted / exclusion clauses / time range
    hard_excluded = False
    if is_retracted:
        hard_excluded = True
        reasons.append({"rule": "EX4", "message": "记录被标记为撤稿，按规则排除（retracted）"})
    for clause in terms["exclude_clauses"]:
        hit = exclusion_hit(clause, views)
        if hit is not None:
            hard_excluded = True
            exclusion_hits.append(hit)
            evidence.append({
                "record_id": rec["id"], "field": hit["field"], "start": hit["start"],
                "end": hit["end"], "quote": hit["quote"], "term": hit["term"],
                "role": "exclusion", "weight": 0,
            })
            reasons.append({"rule": "EX1",
                            "message": "命中排除条件「%s」：字段 %s 出现「%s」" % (clause["text"], hit["field"], hit["term"])})
    start_y, end_y = time_range
    time_note = ""
    if year is not None and (start_y is not None or end_y is not None):
        if (start_y is not None and year < start_y) or (end_y is not None and year > end_y):
            hard_excluded = True
            flags.add("out_of_time_range")
            reasons.append({"rule": "EX2",
                            "message": "出版年 %s 超出时间范围 [%s, %s]" % (
                                year, start_y if start_y is not None else "-", end_y if end_y is not None else "-")})
    elif year is None and (start_y is not None or end_y is not None):
        flags.add("missing_year")
        time_note = "missing_year"

    label = None
    decision = None
    confidence = 0.5
    base_label = None

    core_min = 0.35 if title_only_mode else 0.58
    off_min = 0.14 if title_only_mode else 0.24
    design_min = 0.18 if title_only_mode else 0.30
    pop_min = 0.20 if title_only_mode else 0.34
    if title_only_mode and not has_abs:
        flags.add("title_only_evidence")
    if hard_excluded:
        base_label = "excluded"
    elif criteria_missing:
        base_label = "pending"
        flags.add("criteria_missing")
        reasons.append({"rule": "P0",
                        "message": "未识别到研究问题或纳入标准，无法可靠判断相关性；不臆测排除或纳入，全部交人工复核（criteria_missing）"})
    elif not has_abs and not title_only_mode:
        base_label = "pending"
        reasons.append({"rule": "P1", "message": "缺少摘要/关键文本证据，不能仅凭标题判断（missing_abstract）"})
    elif cov_topic["coverage"] < off_min:
        base_label = "excluded"
        reasons.append({"rule": "EX3",
                        "message": "主题覆盖度过低（topic_coverage=%.2f），标题/摘要未支持研究问题" % cov_topic["coverage"]})
    elif is_review:
        if cov_topic["coverage"] >= 0.30:
            base_label = "background"
            reasons.append({"rule": "R3",
                            "message": "综述/荟萃分析，主题相关（topic_coverage=%.2f），保留为背景资料" % cov_topic["coverage"]})
        else:
            base_label = "pending"
            reasons.append({"rule": "P9", "message": "综述且主题覆盖度偏低，需人工判断是否保留为背景"})
    elif is_indirect and cov_topic["coverage"] >= 0.35:
        base_label = "method"
        reasons.append({"rule": "R2", "message": "间接设计（定性/二次分析/验证/方案等），保留为方法参考"})
    elif cov_topic["coverage"] >= core_min:
        if cov_design["present"] and cov_design["coverage"] < design_min:
            base_label = "method"
            reasons.append({"rule": "P5", "message": "主题相关但研究设计未满足纳入标准（design_coverage=%.2f），降为方法参考" % cov_design["coverage"]})
        elif cov_pop["present"] and cov_pop["coverage"] < pop_min and not title_only_mode:
            base_label = "pending"
            reasons.append({"rule": "P4", "message": "研究对象/人群域未确认（population_coverage=%.2f），升级人工复核" % cov_pop["coverage"]})
        else:
            base_label = "core"
            if title_only_mode and not has_abs:
                reasons.append({"rule": "R1",
                                "message": "仅有标题信息（title_only_mode）：标题主题覆盖度 %.2f，纳入标准检查通过；置信度受限" % cov_topic["coverage"]})
            else:
                reasons.append({"rule": "R1",
                                "message": "主题覆盖度 %.2f 且摘要提供直接证据；纳入标准检查通过" % cov_topic["coverage"]})
    elif cov_topic["coverage"] >= off_min:
        base_label = "method"
        reasons.append({"rule": "R4", "message": "部分相关（topic_coverage=%.2f），保留为方法/间接参考" % cov_topic["coverage"]})
    else:
        base_label = "excluded"

    # missing year escalates keep -> pending
    if base_label in ("core", "method", "background") and time_note == "missing_year":
        base_label = "pending"
        reasons.append({"rule": "P2", "message": "出版年缺失，无法核对时间范围 [%s, %s]，升级人工复核" % (
            start_y if start_y is not None else "-", end_y if end_y is not None else "-")})

    # opinion fixture handling
    labels_of_opinions = [op["decision"] for op in opinions if op.get("decision") in ("keep", "exclude", "pending")]
    conflict = False
    if opinions:
        flags.add("has_annotations")
        uniq = sorted(set(labels_of_opinions))
        if len(uniq) > 1:
            conflict = True
            flags.add("annotation_conflict")
            base_label = "pending"
            reasons.append({"rule": "P6",
                            "message": "输入标注互相冲突（%s），升级人工复核，不按多数裁决" % ", ".join(uniq)})
        elif len(uniq) == 1:
            op_dec = uniq[0]
            if op_dec == "pending":
                if base_label != "excluded" or not hard_excluded:
                    base_label = "pending"
                flags.add("annotation_uncertain")
                reasons.append({"rule": "P8", "message": "输入标注为待定/不确定，保持人工复核"})
            elif op_dec == "exclude":
                if base_label in ("core", "method", "background"):
                    base_label = "pending"
                    flags.add("annotation_disagrees")
                    reasons.append({"rule": "P7", "message": "自动判断保留，但输入标注建议排除，升级人工复核"})
                elif base_label == "pending":
                    flags.add("annotation_disagrees")
                    reasons.append({"rule": "P7", "message": "自动判断待定，输入标注建议排除，记录分歧"})
                elif hard_excluded:
                    flags.add("annotation_agrees")
                    reasons.append({"rule": "R5", "message": "输入标注与硬性排除一致"})
                else:
                    flags.add("annotation_agrees")
            elif op_dec == "keep":
                if base_label == "excluded" and hard_excluded:
                    flags.add("annotation_disagrees")
                    reasons.append({"rule": "P7", "message": "输入标注建议保留，但命中硬性排除规则；保留排除并记录分歧"})
                elif base_label == "excluded":
                    base_label = "pending"
                    flags.add("annotation_disagrees")
                    reasons.append({"rule": "P7", "message": "自动判断排除，但输入标注建议保留，升级人工复核"})
                elif base_label == "pending":
                    flags.add("annotation_disagrees")
                    reasons.append({"rule": "P7", "message": "自动判断待定，输入标注建议保留，记录分歧"})
                else:
                    flags.add("annotation_agrees")
                    reasons.append({"rule": "R5", "message": "输入标注与自动判断一致（保留）"})

    label = base_label
    decision = LABEL_DECISION[label]

    # scoring (0-100, 7 components)
    rel_points = 45.0 * combined
    ev_points = 0.0
    abstract_text = rec.get("abstract") or ""
    if has_abs:
        ev_points += 8.0
        if len(abstract_text) >= 200:
            ev_points += 2.0
        if QUANT_CUE_RE.search(abstract_text):
            ev_points += 3.0
        abstract_hits = [m for m in rel_matches if m["field"] == "abstract"]
        if len(abstract_hits) >= 2:
            ev_points += 2.0
    crit_points = 15.0
    if cov_pop["present"] and cov_pop["coverage"] < 0.34:
        crit_points -= 6.0
    if cov_design["present"] and cov_design["coverage"] < 0.30:
        crit_points -= 5.0
    if time_note == "missing_year":
        crit_points -= 4.0
    crit_points = max(0.0, crit_points)
    meta_points = 0.0
    meta_points += 2.0 if rec.get("title") else 0.0
    meta_points += 3.0 if has_abs else 0.0
    meta_points += 2.0 if year is not None else 0.0
    meta_points += 1.0 if rec.get("venue") else 0.0
    meta_points += 1.0 if rec.get("doi") else 0.0
    meta_points += 1.0 if rec.get("authors") else 0.0
    if is_published:
        source_points = 5.0 if rec.get("doi") else 4.0
    elif is_preprint:
        source_points = 3.0 if rec.get("doi") else 2.0
    else:
        source_points = 1.0
    if is_review:
        type_points = 2.0
    elif is_indirect or not rec.get("type"):
        type_points = 3.0 if rec.get("type") else 3.0
        if is_indirect:
            type_points = 2.0
    else:
        type_points = 5.0
    consistency_points = 5.0 if "annotation_agrees" in flags else 0.0
    total_score = rel_points + ev_points + crit_points + meta_points + source_points + type_points + consistency_points
    total_score = max(0.0, min(100.0, total_score))
    score_components = {
        "relevance": round2(rel_points),
        "evidence": round2(ev_points),
        "criteria_fit": round2(crit_points),
        "metadata": round2(meta_points),
        "source_quality": round2(source_points),
        "type_fit": round2(type_points),
        "annotation_consistency": round2(consistency_points),
    }

    # confidence
    if label == "core":
        confidence = min(0.97, 0.55 + 0.35 * combined + (0.05 if len([m for m in rel_matches if m["field"] == "abstract"]) >= 2 else 0.0) + (0.05 if "annotation_agrees" in flags else 0.0))
    elif label in ("method", "background"):
        confidence = min(0.92, 0.45 + 0.30 * combined + (0.05 if "annotation_agrees" in flags else 0.0))
    elif label == "pending":
        if conflict:
            confidence = 0.30
        elif "criteria_missing" in flags:
            confidence = 0.25
        elif "missing_abstract" in flags:
            confidence = 0.35
        else:
            confidence = min(0.60, 0.32 + 0.20 * combined)
    else:
        if hard_excluded:
            confidence = 0.90
        else:
            confidence = min(0.90, 0.60 + 0.25 * (1.0 - cov_topic["coverage"]))
    if title_only_mode and not has_abs:
        confidence = min(confidence, 0.55)
    confidence = round2(confidence)

    # evidence: dedupe by (field, start) keeping highest weight, role priority
    dedup = {}
    for ev in evidence:
        key = (ev["field"], ev["start"], ev["end"])
        if key not in dedup or ev.get("weight", 0) > dedup[key].get("weight", 0):
            dedup[key] = ev
    ev_sorted = sorted(dedup.values(), key=lambda e: (
        0 if e["role"] == "exclusion" else 1,
        e["field"], -(e.get("weight") or 0), e["start"], e["term"]))
    top_evidence = ev_sorted[:6]

    # matched terms summary
    matched_terms = sorted(rel_matches, key=lambda m: (-m["weight"] * m["factor"], m["field"], m["term"]))
    matched_terms_out = [{
        "term": m["term"], "group": m["group"], "field": m["field"],
        "weight": m["weight"], "factor": m["factor"],
        "start": m["start"], "end": m["end"], "quote": m["quote"],
    } for m in matched_terms[:8]]

    missing_fields = sorted({f for f in ("title", "abstract", "year", "venue", "doi", "authors", "type")
                             if f in flags or (f == "year" and year is None) or (f == "title" and not rec.get("title"))
                             or (f == "abstract" and not has_abs) or (f == "venue" and not rec.get("venue"))
                             or (f == "doi" and not rec.get("doi")) or (f == "authors" and not rec.get("authors"))})
    missing_fields = [f for f in missing_fields if f in ("title", "abstract", "year", "venue", "doi", "authors", "type")]

    return {
        "id": rec["id"],
        "record_id": rec["id"],
        "input_id": rec.get("input_id") or rec["id"],
        "rationale": "；".join("[%s] %s" % (x.get("rule"), x.get("message")) for x in reasons),
        "decision": decision,
        "label": label,
        "hard_excluded": hard_excluded,
        "conflict": conflict,
        "confidence": confidence,
        "score": round2(total_score),
        "score_hundredths": int(round(total_score * 100)),
        "score_components": score_components,
        "coverage": {
            "topic": cov_topic["coverage"],
            "population": cov_pop["coverage"] if cov_pop["present"] else None,
            "design": cov_design["coverage"] if cov_design["present"] else None,
            "combined": combined,
            "parts": part_cov,
        },
        "title": rec.get("title") or "",
        "year": year,
        "venue": rec.get("venue") or "",
        "doi": rec.get("doi") or "",
        "authors": rec.get("authors") or [],
        "type": rec.get("type") or "",
        "source": rec.get("source") or "",
        "query": rec.get("query") or "",
        "url": rec.get("url") or "",
        "input_index": rec.get("input_index"),
        "matched_terms": matched_terms_out,
        "matched_counts": {"topic_hit": cov_topic["terms_hit"], "topic_total": cov_topic["terms_total"],
                           "population_hit": cov_pop["terms_hit"], "population_total": cov_pop["terms_total"],
                           "design_hit": cov_design["terms_hit"], "design_total": cov_design["terms_total"]},
        "exclusion_hits": exclusion_hits,
        "reasons": reasons,
        "evidence": top_evidence,
        "flags": sorted(flags),
        "missing_fields": missing_fields,
        "opinions": opinions,
        "merged_into": None,
        "merged_record_ids": [],
        "duplicate_relation": None,
        "version_note": None,
        "trial_ids": extract_trial_ids(rec),
        "is_preprint": is_preprint,
        "is_published": is_published,
        "is_review": is_review,
        "is_indirect": is_indirect,
    }


def collect_query_inputs(case, records):
    entries = []

    def add(text, source, count=0):
        text = (text or "").strip()
        if not text:
            return
        low = text.lower()
        for e in entries:
            if e["query"].lower() == low:
                e["record_refs"] += count or 0
                if source not in e["sources"]:
                    e["sources"].append(source)
                return
        entries.append({"query": text, "sources": [source], "record_refs": count or 0})

    def ref_count(item):
        if not isinstance(item, dict):
            return 0
        for ck in CANDIDATE_CONTAINER_KEYS:
            cv, _ = _get_ci(item, [ck])
            if isinstance(cv, (list, dict)):
                return len(cv)
        return 0

    from_records = {}
    for rec in records:
        q = rec.get("query")
        if q:
            from_records[q] = from_records.get(q, 0) + 1
    if isinstance(case, dict):
        for qkey in QUERY_CONTAINER_KEYS:
            qv, qk = _get_ci(case, [qkey])
            if isinstance(qv, list):
                for item in qv:
                    if isinstance(item, str):
                        add(item, "case.%s" % qk)
                    elif isinstance(item, dict):
                        add(_query_text(item), "case.%s" % qk, ref_count(item))
                    elif isinstance(item, (list, tuple)):
                        add(_query_text(item), "case.%s" % qk)
            elif isinstance(qv, dict):
                for qid, sub in qv.items():
                    if isinstance(sub, str):
                        add(sub, "case.%s" % qk)
                    elif isinstance(sub, list):
                        add(_query_text(sub) or str(qid), "case.%s" % qk, len(sub))
                    elif isinstance(sub, dict):
                        add(_query_text(sub) or str(qid), "case.%s" % qk, ref_count(sub))
            elif isinstance(qv, str):
                add(qv, "case.%s" % qk)
        for qkey in ("query", "research_query", "search_query", "query_text", "query_string"):
            qv, qk = _get_ci(case, [qkey])
            if isinstance(qv, str) and qv.strip() and qv.strip() != str(case.get("research_question") or "").strip():
                add(qv, "case.%s" % qk)
    for q, cnt in from_records.items():
        add(q, "record_context", 0)
        for e in entries:
            if e["query"].lower() == q.strip().lower():
                e["record_refs"] = max(e["record_refs"], cnt)
                if "record_context" not in e["sources"]:
                    e["sources"].append("record_context")
                break
    return entries


def result_of_case_input(case, case_path=None, raw_bytes=None):
    if isinstance(case, dict):
        case_id = None
        for key in ("case_id", "caseId", "caseID", "id", "slug", "name"):
            v, _ = _get_ci(case, [key])
            if isinstance(v, (str, int)) and str(v).strip():
                case_id = str(v).strip()
                break
        if case_id is None and case_path:
            import os
            base = os.path.basename(str(case_path))
            case_id = re.sub(r"\.json$", "", base, flags=re.I) or "case"
        if case_id is None:
            case_id = "case"
    else:
        case_id = "case"
    return case_id


TOP_K_TEXT_PATTERNS = (
    r"\btop[_\-\s]?k\s*[:=]\s*(\d{1,3})\b",
    r"\btop[\s\-](\d{1,3})\b",
    r"(?:^|[^\w])k\s*=\s*(\d{1,3})\b",
    r"前\s*(\d{1,3})\s*[篇条名个]",
    r"返回\s*(\d{1,3})\s*[篇条名个]",
)


def _top_k_from_text(case):
    texts = []
    for key in ("task", "task_description", "instructions", "prompt", "description",
                "note", "notes", "_external_task_text", "task_md", "task_text"):
        v, _ = _get_ci(case, [key])
        if isinstance(v, str):
            texts.append(v)
    for sub in ("input", "data", "task_spec", "spec"):
        sv, _ = _get_ci(case, [sub])
        if isinstance(sv, dict):
            for key in ("task", "instructions", "description", "note", "notes"):
                v, _ = _get_ci(sv, [key])
                if isinstance(v, str):
                    texts.append(v)
    for text in texts:
        for pat in TOP_K_TEXT_PATTERNS:
            m = re.search(pat, text, re.I)
            if m:
                val = int(m.group(1))
                if 1 <= val <= 100:
                    return val
    return None


def extract_top_k(case, override=None):
    if override is not None:
        return max(1, int(override)), "cli_override"
    if isinstance(case, dict):
        for key in TOP_K_KEYS:
            v, kk = _get_ci(case, [key])
            if isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0:
                return int(v), "case.%s" % kk
            if isinstance(v, str) and v.strip().isdigit():
                return int(v.strip()), "case.%s" % kk
        for sub in ("input", "data", "case", "task", "task_spec", "spec", "screening"):
            sv, sk = _get_ci(case, [sub])
            if isinstance(sv, dict):
                for key in TOP_K_KEYS:
                    v, kk = _get_ci(sv, [key])
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0:
                        return int(v), "case.%s.%s" % (sk, kk)
                    if isinstance(v, str) and v.strip().isdigit():
                        return int(v.strip()), "case.%s.%s" % (sk, kk)
        hint = _top_k_from_text(case)
        if hint is not None:
            return hint, "text_hint"
    return 10, "default"


def extract_contract(case):
    spec = None
    key_used = None
    for key in CONTRACT_KEYS:
        v, kk = _get_ci(case, [key])
        if v is not None:
            spec = v
            key_used = kk
            break
    if spec is None and isinstance(case, dict):
        for sub in ("input", "data", "case", "task", "task_spec", "spec"):
            sv, _ = _get_ci(case, [sub])
            if isinstance(sv, dict):
                for key in CONTRACT_KEYS:
                    v, kk = _get_ci(sv, [key])
                    if v is not None:
                        spec = v
                        key_used = "%s.%s" % (sub, kk)
                        break
                if spec is not None:
                    break
    required = []
    nested = {}
    list_like = {"required_fields", "fields", "required", "properties", "output_fields", "columns", "must_include"}
    meta_keys = {"version", "schema_version", "description", "note", "notes", "format", "type_desc"}

    def add_names(v, target):
        if isinstance(v, str):
            target.append(v.strip())
        elif isinstance(v, (list, tuple)):
            for x in v:
                if isinstance(x, str):
                    target.append(x.strip())
                elif isinstance(x, dict):
                    for k in x.keys():
                        if isinstance(k, str):
                            target.append(k.strip())
        elif isinstance(v, dict):
            for k in v.keys():
                if isinstance(k, str):
                    target.append(k.strip())

    if isinstance(spec, str):
        for part in re.split(r"[,;\n\s]+", spec):
            part = part.strip(" .`\"'")
            if part and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", part):
                required.append(part)
    elif isinstance(spec, list):
        add_names(spec, required)
    elif isinstance(spec, dict):
        for k, v in spec.items():
            lk = str(k).lower()
            if lk in list_like:
                add_names(v, required)
                continue
            if lk in meta_keys and isinstance(v, (str, int, float)):
                continue
            if isinstance(v, list):
                if v and all(isinstance(x, str) for x in v):
                    nested[str(k)] = list(v)
                continue
            if isinstance(v, dict):
                schema_like = any(str(x).lower() in ("fields", "required_fields", "required", "properties", "type", "description", "items") for x in v.keys())
                names = []
                if schema_like:
                    for fk in ("fields", "required_fields", "required", "properties"):
                        if isinstance(v.get(fk), (list, dict)):
                            add_names(v.get(fk), names)
                            break
                if schema_like and not names and isinstance(v.get("items"), dict):
                    items_spec = v.get("items")
                    for fk in ("fields", "required_fields", "required", "properties"):
                        if isinstance(items_spec.get(fk), (list, dict)):
                            add_names(items_spec.get(fk), names)
                            break
                elif v and all(isinstance(x, str) for x in v.values()):
                    names = [str(x) for x in v.keys()]
                nested[str(k)] = [n for n in dict.fromkeys(names) if n]
                continue
            required.append(str(k))
    required = [r for r in dict.fromkeys(required) if r]
    return {"spec_found": spec is not None, "key": key_used, "required_fields": required, "nested": nested}


CONTRACT_ALIASES = {
    "candidates": "screened_records", "candidate_records": "screened_records",
    "records": "screened_records", "screened": "screened_records", "results": "screened_records",
    "all_records": "screened_records", "screened_records": "screened_records",
    "ranking": "ranking", "ranked": "ranking", "ranked_records": "ranking",
    "priority": "ranking", "ordered": "ranking", "ordered_records": "ranking",
    "ranked_ids": "ranking",
    "duplicates": "duplicates", "duplicate_groups": "duplicates", "merged": "duplicates",
    "conflicts": "conflicts", "conflict": "conflicts",
    "uncertainty": "uncertainty", "uncertainties": "uncertainty",
    "status": "status", "summary": "summary", "stats": "summary", "counts": "summary",
    "evidence": "evidence_log", "evidence_log": "evidence_log", "audit": "evidence_log",
    "query": "research_question", "research_question": "research_question",
    "question": "research_question",
    "pending": "pending", "manual_review": "pending", "review_queue": "pending",
    "excluded": "excluded", "merged_duplicates": "merged_duplicates",
    "handoff": "handoff", "top_k": "top_k", "top_k_ids": "top_k_ids",
    "case_id": "case_id", "input": "input", "schema_version": "schema_version",
    "criteria_interpretation": "criteria_interpretation",
    "linked_reports": "linked_reports", "warnings": "warnings",
    "queries": "queries", "query_inputs": "queries", "search_queries": "queries",
    "search_log": "queries", "query_log": "queries",
    "limitations": "limitations", "limitation": "limitations", "omissions": "limitations",
    "omission_notes": "limitations", "gaps": "limitations", "missing_notes": "limitations",
    "data_access": "data_access", "permissions": "data_access", "access_notes": "data_access",
    "screened_candidates": "screened_records", "candidate_screening": "screened_records",
    "ranked_papers": "ranking", "priority_list": "ranking", "ordering": "ranking",
    "needs_review": "pending", "review_items": "pending", "human_review": "pending",
    "rejected": "excluded", "exclusions": "excluded", "excluded_records": "excluded",
    "duplicate_records": "duplicates", "version_groups": "duplicates",
    "sources": "sources", "source_records": "sources", "source_index": "sources",
    "provenance": "sources", "source_locations": "sources",
    "change_records": "change_records", "changes": "change_records",
    "change_log": "change_records", "changelog": "change_records",
    "revision_log": "change_records", "audit_trail": "change_records",
    "screening_results": "screened_records", "screening_result": "screened_records",
    "main_results": "screened_records", "decisions": "screened_records",
    "screening_decisions": "screened_records",
    "evidence_records": "evidence_log", "source_evidence": "evidence_log",
    "criteria": "criteria_interpretation", "criteria_used": "criteria_interpretation",
    "screening_criteria": "criteria_interpretation", "eligibility_criteria": "criteria_interpretation",
    "time_range": "time_range", "time_filter": "time_range",
    "status_detail": "status_detail", "status_notes": "status_detail",
    "next_steps": "handoff",
    "all_candidates": "screened_records", "candidate_results": "screened_records",
    "top_k_entries": "top_k_entries", "top_k_source": "top_k_source",
    "linked_reports": "linked_reports", "merged_duplicates": "merged_duplicates",
    "skill": "skill", "skill_version": "skill_version",
    "pipeline_completed": "pipeline_completed",
}

NESTED_FIELD_ALIASES = {
    "record_id": "id", "paper_id": "id", "candidate_id": "id", "document_id": "id",
    "rationale": "@rationale", "reason": "@rationale", "why": "@rationale",
    "explanation": "@rationale", "justification": "@rationale", "reasoning": "@rationale",
    "reason_codes": "@reason_codes",
    "total_score": "score", "relevance_score": "score", "final_score": "score",
    "position": "rank", "priority_rank": "rank",
    "tier": "label", "category": "label", "screening_label": "label",
    "status": "decision", "final_decision": "decision",
    "link": "url", "source_url": "url", "landing_page_url": "url",
    "duplicate_of": "merged_into", "merged_to": "merged_into",
    "missing": "missing_fields", "missing_metadata": "missing_fields",
    "quotes": "evidence", "supporting_evidence": "evidence", "evidence_items": "evidence",
}


def _nested_field_value(entry, field):
    '''Derive a contract-required nested field from an existing entry field; returns (value, source).'''
    alias = NESTED_FIELD_ALIASES.get(str(field).lower())
    if alias is None:
        return None, None
    if alias == "@rationale":
        reasons = entry.get("reasons")
        if isinstance(reasons, list) and reasons:
            parts = []
            for x in reasons:
                if isinstance(x, dict):
                    code = x.get("rule") or x.get("code")
                    msg = x.get("message") or x.get("detail") or ""
                    parts.append(("[%s] %s" % (code, msg)).strip() if code else str(msg))
                else:
                    parts.append(str(x))
            text = "；".join(p for p in parts if p)
            if text:
                return text, "reasons"
        if isinstance(entry.get("rationale"), str) and entry.get("rationale"):
            return entry["rationale"], "rationale"
        return None, None
    if alias == "@reason_codes":
        reasons = entry.get("reasons")
        if isinstance(reasons, list) and reasons:
            codes = [x.get("rule") for x in reasons if isinstance(x, dict) and x.get("rule")]
            if codes:
                return codes, "reasons"
        return None, None
    if alias in entry and entry.get(alias) is not None:
        return entry[alias], alias
    return None, None


def apply_contract(result, case):
    spec = extract_contract(case)
    required = spec["required_fields"]
    present = set(result.keys())
    low_present = {str(k).lower(): k for k in present}
    added = []
    missing = []
    for name in required:
        if name in present:
            continue
        lower = name.lower()
        if lower in low_present:
            result[name] = result[low_present[lower]]
            added.append({"field": name, "source": low_present[lower]})
            continue
        target = CONTRACT_ALIASES.get(lower)
        if target and target in result:
            result[name] = result[target]
            added.append({"field": name, "source": target})
            continue
        missing.append(name)
    nested_report = {}
    for section, fields in spec["nested"].items():
        if not fields:
            nested_report[section] = {"checked": False, "missing": []}
            continue
        target = CONTRACT_ALIASES.get(section.lower(), section)
        items = result.get(target)
        if isinstance(items, list) and items and isinstance(items[0], dict):
            miss = []
            for f in fields:
                if f in items[0]:
                    continue
                values = []
                src_used = None
                ok = True
                for entry in items:
                    if not isinstance(entry, dict):
                        ok = False
                        break
                    if f in entry:
                        values.append((entry, entry[f]))
                        continue
                    val, src = _nested_field_value(entry, f)
                    if val is None:
                        ok = False
                        break
                    values.append((entry, val))
                    src_used = src or src_used
                if ok and len(values) == len(items):
                    for entry, val in values:
                        entry[f] = val
                    added.append({"field": "%s[].%s" % (section, f),
                                  "source": "%s[].%s" % (section, src_used or f)})
                else:
                    miss.append(f)
            nested_report[section] = {"checked": True, "missing": miss}
            if miss:
                missing.extend("%s[].%s" % (section, f) for f in miss)
        else:
            nested_report[section] = {"checked": False, "missing": []}
    return {
        "contract_key": spec["key"],
        "spec_found": spec["spec_found"],
        "required_fields": required,
        "aliased_fields": added,
        "missing_from_result": missing,
        "nested_checks": nested_report,
        "note": "result 顶层保留全部计算字段；契约要求字段缺失时由执行 Agent 依据本结果补齐，不得删除已有字段。",
    }


def run_pipeline(case, case_path=None, top_k_override=None, input_bytes=None):
    case_id = result_of_case_input(case, case_path)
    terms = build_terms(case)
    records, norm_meta = normalize_candidates(case)
    annotations, unmatched_annotations = collect_annotations(case, records)
    k, k_source = extract_top_k(case, top_k_override)
    question = terms["question"]
    asks_review = bool(re.search(r"\b(review|meta[- ]analys|overview|synthesis|survey)\b|综述|荟萃", question, re.I))
    for rec in records:
        rec["_question_asks_review"] = asks_review
    warnings = list(norm_meta["warnings"])
    unmatched = list(unmatched_annotations)
    if unmatched_annotations:
        warnings.append("%d annotation entries reference unknown record ids" % len(unmatched_annotations))
    no_criteria = bool(terms.get("no_criteria"))
    if records and no_criteria:
        warnings.append("no research question or inclusion criteria recognized; all records kept pending (P0) instead of guessing exclusions")
    criteria_conflicts = terms.get("criteria_conflicts", []) or []
    if criteria_conflicts:
        warnings.append("%d include term(s) also appear in exclude clauses: %s; hard exclusion takes precedence and the conflict is flagged for human confirmation" % (
            len(criteria_conflicts), ", ".join(c["term"] for c in criteria_conflicts[:5])))

    with_abs = sum(1 for r in records if (r.get("abstract") or "").strip())
    title_only_mode = len(records) >= 2 and with_abs == 0
    groups = build_dedup_groups(records)
    change_records = []

    def add_change(ctype, target, detail):
        change_records.append({"seq": len(change_records) + 1, "type": ctype,
                               "target": target, "detail": detail})

    screened_records = []
    duplicate_groups_out = []
    linked_groups_map = {}
    conflict_records = []
    for members in groups:
        rep = choose_representative(members)
        aliases = [m for m in members if m is not rep]
        origin = {f: rep["id"] for f in ("title", "abstract", "keywords", "year", "venue", "doi", "authors", "type", "url") if rep.get(f) not in (None, "", [])}
        enriched = dict(rep)
        for alias in aliases:
            for f in ("title", "abstract", "keywords", "year", "venue", "doi", "authors", "type", "url"):
                if (enriched.get(f) in (None, "", [])) and alias.get(f) not in (None, "", []):
                    enriched[f] = alias.get(f)
                    origin[f] = alias["id"]
                    fill = _as_text(enriched[f])
                    if len(fill) > 60:
                        fill = fill[:57] + "..."
                    add_change("metadata_enrichment", rep["id"],
                               "字段 %s 缺失，按重复组补自记录 %s（值：%s）" % (f, alias["id"], fill))
        enriched["_question_asks_review"] = asks_review
        opinions = group_opinions(members, annotations)
        row = screen_unique(enriched, terms, terms["time_range"], opinions, title_only_mode=title_only_mode)
        row["id"] = rep["id"]
        row["input_id"] = rep.get("input_id") or rep["id"]
        row["title"] = enriched.get("title") or ""
        row["year"] = enriched.get("year")
        row["venue"] = enriched.get("venue") or ""
        row["doi"] = enriched.get("doi") or ""
        row["authors"] = enriched.get("authors") or []
        row["type"] = enriched.get("type") or ""
        row["source"] = enriched.get("source") or ""
        row["query"] = enriched.get("query") or ""
        row["url"] = enriched.get("url") or ""
        row["input_index"] = rep.get("input_index")
        row["is_preprint"] = detect_preprint(enriched)
        row["is_published"] = detect_published(enriched)
        row["is_review"] = detect_review(enriched) and not asks_review
        row["is_indirect"] = detect_indirect(enriched)
        row["trial_ids"] = extract_trial_ids(enriched)
        row["evidence_origin"] = origin
        # fix evidence record ids: evidence was built from enriched but origin may differ
        for ev in row["evidence"]:
            ev["record_id"] = origin.get(ev["field"], rep["id"])
            ev["locator"] = "%s#%s[%s:%s]" % (ev["record_id"], ev["field"], ev["start"], ev["end"])
        row["merged_record_ids"] = [a["id"] for a in aliases]
        if aliases:
            flags = set(row.get("flags", []))
            flags.add("version_merged")
            if any(detect_preprint(a) for a in aliases) and row["is_published"]:
                row["version_note"] = "published_version_selected_preprint_merged"
            else:
                row["version_note"] = "duplicate_exports_merged"
            row["flags"] = sorted(flags)
            dup_members = []
            for a in aliases:
                rel = duplicate_relation(a, enriched)
                dup_members.append({
                    "id": a["id"], "input_id": a.get("input_id") or a["id"],
                    "relationship": rel, "is_preprint": detect_preprint(a),
                    "year": a.get("year"), "venue": a.get("venue") or "",
                    "doi": a.get("doi") or "", "source": a.get("source") or "",
                    "input_index": a.get("input_index"),
                })
            duplicate_groups_out.append({
                "representative": rep["id"], "merged_into": rep["id"],
                "members": dup_members, "size": len(members),
                "reason": "同一 DOI/标题/近似标题合并（带注册号的多篇报告不合并）；优先正式发表版本，其次元数据完整度，再按 ID 字典序",
                "dedup_key": ("same_doi" if all((a["doi"] and a["doi"] == (enriched["doi"] or "")) for a in aliases) else
                              ("same_title" if all(re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", norm_text(a.get("title") or "")) ==
                                                   re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", norm_text(enriched.get("title") or "")) for a in aliases) else "near_duplicate")),
            })
        if row.get("conflict"):
            conflict_records.append({
                "record_id": row["id"],
                "issue": "conflicting_fixture_opinions",
                "opinions": row.get("opinions", []),
                "action": "escalated_to_pending",
                "note": "输入标注互相冲突，不按多数或平均值裁决，交给人工复核。",
            })
        if row.get("hard_excluded") and opinions and "annotation_disagrees" in row.get("flags", []):
            conflict_records.append({
                "record_id": row["id"],
                "issue": "fixture_keep_vs_hard_exclusion",
                "opinions": row.get("opinions", []),
                "action": "kept_excluded_with_disagreement_note",
            })
        screened_records.append(row)
        for tid in row.get("trial_ids", []):
            linked_groups_map.setdefault(tid, []).append(row["id"])
        # alias rows
        for a in aliases:
            rel = duplicate_relation(a, enriched)
            add_change("merge_duplicate", a["id"],
                       "与代表记录 %s 合并（%s）；原记录保留在 screened_records/merged_duplicates 供核对" % (
                           rep["id"], rel))
            alias_row = {
                "id": a["id"], "record_id": a["id"], "input_id": a.get("input_id") or a["id"],
                "decision": "merged", "label": "duplicate", "hard_excluded": False, "conflict": False,
                "confidence": 1.0, "score": None, "score_hundredths": None, "score_components": {},
                "coverage": {}, "title": a.get("title") or "", "year": a.get("year"),
                "venue": a.get("venue") or "", "doi": a.get("doi") or "", "authors": a.get("authors") or [],
                "type": a.get("type") or "", "source": a.get("source") or "", "query": a.get("query") or "",
                "url": a.get("url") or "", "input_index": a.get("input_index"),
                "matched_terms": [], "matched_counts": {}, "exclusion_hits": [],
                "reasons": [{"rule": "M1",
                             "message": "与 %s 为同一论文的重复记录/版本变体（%s），合并到代表记录，不重复排序" % (rep["id"], rel)}],
                "rationale": "[M1] 与 %s 为同一论文的重复记录/版本变体（%s），合并到代表记录，不重复排序" % (rep["id"], rel),
                "evidence": [], "flags": sorted(set(a.get("flags", [])) | {"merged_duplicate"}),
                "missing_fields": [], "opinions": annotations.get(str(a.get("input_id")), []) + annotations.get(str(a["id"]), []),
                "merged_into": rep["id"], "merged_record_ids": [], "duplicate_relation": rel,
                "version_note": ("preprint_of_published" if rel == "preprint_of_published" else None),
                "trial_ids": extract_trial_ids(a), "is_preprint": detect_preprint(a),
                "is_published": detect_published(a), "is_review": detect_review(a), "is_indirect": detect_indirect(a),
            }
            seen_ops = set()
            uniq_ops = []
            for op in alias_row["opinions"]:
                key = (str(op.get("reviewer")), str(op.get("decision_raw")), str(op.get("source")))
                if key not in seen_ops:
                    seen_ops.add(key)
                    uniq_ops.append(op)
            alias_row["opinions"] = uniq_ops
            screened_records.append(alias_row)

    # unique canonical rows
    unique_rows = [r for r in screened_records if r["decision"] != "merged"]
    aliases_rows = [r for r in screened_records if r["decision"] == "merged"]

    # ranking
    def rank_key(r):
        return (TIER.get(r["label"], 9), -r["score_hundredths"], -len(r.get("evidence", [])),
                -(r.get("year") if r.get("year") else 0), r["id"])

    keep_rows = sorted([r for r in unique_rows if r["decision"] == "keep"], key=rank_key)
    pending_rows = sorted([r for r in unique_rows if r["decision"] == "pending"], key=lambda r: (-r["score_hundredths"], r["id"]))
    excluded_rows = sorted([r for r in unique_rows if r["decision"] == "exclude"], key=lambda r: (-r["score_hundredths"], r["id"]))
    if records and not keep_rows:
        warnings.append("no record met the inclusion criteria; ranking is empty — check question/criteria parsing before accepting")

    # assign tie groups and ranks
    tie_groups = {}
    tie_counter = 0
    last_tie_key = None
    for r in keep_rows + pending_rows + excluded_rows:
        r["rank"] = None
        r["tie_group"] = None
    for pos, r in enumerate(keep_rows, start=1):
        r["rank"] = pos
        tk = (TIER[r["label"]], r["score_hundredths"])
        if tk != last_tie_key:
            tie_counter += 1
            tie_groups[tk] = "G%02d" % tie_counter
            last_tie_key = tk
        r["tie_group"] = tie_groups[tk]
    pending_tie = {}
    for pos, r in enumerate(pending_rows, start=1):
        r["review_priority"] = pos
        tk = ("pending", r["score_hundredths"])
        if tk not in tie_groups:
            tie_counter += 1
            tie_groups[tk] = "G%02d" % tie_counter
        r["tie_group"] = tie_groups[tk]
    for r in excluded_rows:
        r["review_priority"] = None

    # ensure all rows carry rank/tie_group/review_priority defaults
    for r in screened_records:
        r.setdefault("rank", None)
        r.setdefault("tie_group", None)
        r.setdefault("review_priority", None)

    top_ids = [r["id"] for r in keep_rows[:k]]
    top_entries = [{
        "rank": r["rank"], "tie_group": r["tie_group"], "id": r["id"], "record_id": r["id"],
        "label": r["label"], "rationale": r.get("rationale") or "",
        "score": r["score"], "confidence": r["confidence"], "title": r["title"],
        "year": r["year"], "doi": r["doi"], "reason_codes": [x["rule"] for x in r["reasons"]],
        "evidence": r["evidence"][:2],
    } for r in keep_rows[:k]]

    linked_reports = []
    for tid, ids in sorted(linked_groups_map.items()):
        if len(ids) > 1:
            linked_reports.append({
                "trial_id": tid, "record_ids": sorted(ids),
                "note": "同一注册号的多篇报告/随访；不视为重复，保留各自排序并在此关联，供人工合并阅读。",
            })

    counts = {
        "input_records": len(records),
        "unique_records": len(unique_rows),
        "merged_duplicates": len(aliases_rows),
        "kept": len(keep_rows),
        "core": sum(1 for r in unique_rows if r["label"] == "core"),
        "method": sum(1 for r in unique_rows if r["label"] == "method"),
        "background": sum(1 for r in unique_rows if r["label"] == "background"),
        "pending": len(pending_rows),
        "excluded": len(excluded_rows),
        "version_groups": len(duplicate_groups_out),
        "conflicts": len(conflict_records),
        "missing_abstract": sum(1 for r in unique_rows if "missing_abstract" in r.get("flags", [])),
        "missing_year": sum(1 for r in unique_rows if r.get("year") is None),
        "preprint_records": sum(1 for r in screened_records if r.get("is_preprint")),
        "linked_report_groups": len(linked_reports),
    }

    human_review_ids = [r["id"] for r in pending_rows]
    conflict_ids = sorted({c["record_id"] for c in conflict_records})
    missing_total = counts["missing_abstract"] + counts["missing_year"]
    if len(records) == 0:
        status = "empty"
        status_detail = "候选集为空：未筛选任何记录，未补造文献。"
    else:
        issues = []
        if pending_rows:
            issues.append("%d 条待人工复核" % len(pending_rows))
        if conflict_records:
            issues.append("%d 条标注冲突" % len(conflict_records))
        if missing_total:
            issues.append("%d 条缺失摘要或年份" % missing_total)
        if title_only_mode:
            issues.append("全部候选缺摘要，仅按标题证据筛选")
        if no_criteria:
            issues.append("未识别到研究问题或纳入标准，全部记录待人工复核")
        if criteria_conflicts:
            issues.append("纳入与排除条款共享词项，需人工确认标准")
        if issues:
            status = "partial"
            status_detail = "已完成全部 %d 条候选的机器筛选；%s，需人工确认后再定稿。" % (len(records), "，".join(issues))
        else:
            status = "complete"
            status_detail = "全部 %d 条候选已完成筛选，无待定项。" % len(records)
    if len(records) > 0:
        if keep_rows:
            status_detail = status_detail + " 排序仅覆盖保留项 %d 条（k=%d）。" % (len(keep_rows), k)
        else:
            status_detail = status_detail + " 无保留项（k=%d），ranking 为空；请核对研究问题与标准解析及 pending/excluded 清单。" % k

    uncertainty_items = []
    for r in pending_rows:
        codes = [x["rule"] for x in r["reasons"]]
        uncertainty_items.append({"record_id": r["id"], "level": "high" if r.get("conflict") else "medium",
                                  "issue": "; ".join(codes), "detail": r["reasons"][-1]["message"] if r["reasons"] else ""})
    for a in aliases_rows:
        uncertainty_items.append({"record_id": a["id"], "level": "low", "issue": "merged_duplicate",
                                  "detail": "合并到 %s（%s）" % (a["merged_into"], a["duplicate_relation"])})
    for la in linked_reports:
        uncertainty_items.append({"record_id": la["record_ids"][0], "level": "low", "issue": "same_trial_multiple_reports",
                                  "detail": "注册号 %s 关联 %d 条记录" % (la["trial_id"], len(la["record_ids"]))})
    if unmatched:
        uncertainty_items.append({"record_id": None, "level": "medium", "issue": "unmatched_annotations",
                                  "detail": "%d 条标注引用了不存在的记录 ID，已保留在 evidence_log 未参与判定" % len(unmatched)})
    if title_only_mode:
        uncertainty_items.append({"record_id": None, "level": "high", "issue": "title_only_corpus",
                                  "detail": "全部候选均缺少摘要，仅依据标题与元数据筛选（阈值放宽、置信度上限 0.55）；建议人工补读摘要。"})
        warnings.append("title_only_mode: no candidate has an abstract; screening relies on title evidence only")
    if records and no_criteria:
        uncertainty_items.append({"record_id": None, "level": "high", "issue": "criteria_missing",
                                  "detail": "未识别到研究问题或纳入标准，未执行自动相关性判定；全部记录保留为 pending，需人工补充标准后复核。"})
    if criteria_conflicts:
        uncertainty_items.append({"record_id": None, "level": "medium", "issue": "criteria_conflict",
                                  "detail": "纳入与排除条款共享词项（%s）；硬性排除优先，请人工确认标准是否互相冲突。" % ", ".join(c["term"] for c in criteria_conflicts[:5])})
    if counts["unique_records"] == 0:
        u_level = "unknown"
    elif conflict_records or pending_rows or unmatched:
        u_level = "high" if (conflict_records or counts["pending"] > max(1, counts["unique_records"] // 4)) else "medium"
    elif missing_total or criteria_conflicts:
        u_level = "medium"
    else:
        u_level = "low"

    query_for_log = question
    if not query_for_log:
        queries = []
        for r in records:
            if r.get("query"):
                queries.append(r["query"])
        query_for_log = " ; ".join(dict.fromkeys(queries))

    input_info = {
        "path": None,
        "filename": case_path,
        "sha256": sha256_text(input_bytes.decode("utf-8")) if isinstance(input_bytes, (bytes, bytearray)) else (
            sha256_text(input_bytes) if isinstance(input_bytes, str) else None),
        "candidate_count": len(records),
        "candidate_container": norm_meta.get("container_key"),
        "top_k_source": k_source,
        "top_k": k,
    }
    if case_path:
        import os
        input_info["filename"] = os.path.basename(str(case_path))

    criteria_interp = {
        "research_question": question,
        "research_question_source": terms["question_source"],
        "criteria_keys": terms["criteria_keys"],
        "criteria_missing": bool(terms.get("no_criteria")),
        "time_range": {"start": terms["time_range"][0], "end": terms["time_range"][1],
                       "sources": terms["time_sources"]},
        "groups_present": {g: len(terms["terms"][g]) > 0 for g in ("topic", "population", "design")},
        "term_counts": {g: len(terms["terms"][g]) for g in ("topic", "population", "design")},
        "topic_terms": [{"term": t["display"], "kind": t["kind"], "weight": t["weight"], "sources": t["sources"]}
                        for t in sorted(terms["terms"]["topic"], key=lambda x: (-x["weight"], x["display"]))[:40]],
        "population_terms": [{"term": t["display"], "kind": t["kind"], "weight": t["weight"], "sources": t["sources"]}
                             for t in sorted(terms["terms"]["population"], key=lambda x: (-x["weight"], x["display"]))[:30]],
        "design_terms": [{"term": t["display"], "kind": t["kind"], "weight": t["weight"], "sources": t["sources"]}
                         for t in sorted(terms["terms"]["design"], key=lambda x: (-x["weight"], x["display"]))[:30]],
        "exclusion_clauses": [{"text": c["text"],
                               "terms": [t["display"] for t in c["words"]] + [p["display"] for p in c["phrases"]]}
                              for c in terms["exclude_clauses"]],
        "label_rules": "core/method/background -> keep; pending -> human review; excluded -> exclude; duplicate -> merged",
        "question_asks_review": asks_review,
        "criteria_conflicts": terms.get("criteria_conflicts", []),
    }

    query_entries = collect_query_inputs(case, records)
    limitations = [
        "离线有限快照：仅处理输入 /input/case.json 中的候选记录，不连接数据库或在线检索接口，不声称全局召回。",
        "相关性匹配为词法级（轻量词干、常见缩写与少量同义组、中文二元组），不做语义向量或受控词表扩展；阈值（0.24/0.58 等）为启发式，边界记录保守进入 pending。",
        "输入中的标注、重复导出、冲突意见等 fixture 只作输入线索，不是人工金标准；未进行或伪造真实人工复核。",
        "排序只覆盖保留项（core/method/background），待定与排除单列清单，最终科学取舍由人工复核。",
    ]
    if title_only_mode:
        limitations.append("全部候选缺少摘要，已切换 title_only_mode：仅按标题/元数据匹配，阈值放宽且置信度上限 0.55。")
    if terms.get("no_criteria"):
        limitations.append("未识别到研究问题或纳入标准，未执行自动相关性判定；全部记录进入 pending，需人工补充标准。")
    if criteria_conflicts:
        limitations.append("纳入与排除条款共享词项（%s）：按硬性排除优先处理，并在 uncertainty 中提示人工确认标准冲突。" % ", ".join(c["term"] for c in criteria_conflicts[:5]))
    if records and not keep_rows:
        limitations.append("本次运行没有任何记录通过纳入判定，ranking 为空；请检查研究问题与标准解析是否正确。")
    data_access = {
        "mode": "offline_snapshot",
        "network_used": False,
        "credentials_required": False,
        "note": "未连接数据库或外部接口，也不需要访问权限；仅读取输入文件中的候选快照。若输入为空、字段缺失或标注无法匹配，已在 status/uncertainty/warnings 中如实说明，未补造文献或复核结论。",
    }
    if not records:
        data_access["note"] = "输入中未发现任何候选记录（可能为空快照或字段不匹配）；未补造文献，status=empty。"
    ranking_entries = []
    for r in keep_rows:
        ranking_entries.append({
            "rank": r["rank"], "tie_group": r["tie_group"], "id": r["id"], "record_id": r["id"],
            "decision": r["decision"],
            "label": r["label"], "score": r["score"], "confidence": r["confidence"],
            "rationale": r.get("rationale") or "",
            "title": r["title"], "year": r["year"], "venue": r["venue"], "doi": r["doi"],
            "authors": r["authors"], "type": r["type"],
            "url": r.get("url") or "", "source": r.get("source") or "", "query": r.get("query") or "",
            "topic_coverage": r["coverage"].get("topic"), "combined_coverage": r["coverage"].get("combined"),
            "matched_terms": r["matched_terms"][:6],
            "matched_counts": r["matched_counts"],
            "reasons": r["reasons"], "evidence": r["evidence"][:4],
            "flags": r["flags"], "merged_record_ids": r["merged_record_ids"],
            "version_note": r["version_note"], "trial_ids": r["trial_ids"],
            "score_components": r["score_components"],
        })

    pending_entries = [{
        "review_priority": r["review_priority"], "id": r["id"], "record_id": r["id"],
        "score": r["score"], "rationale": r.get("rationale") or "",
        "confidence": r["confidence"], "title": r["title"], "year": r["year"], "doi": r["doi"],
        "url": r.get("url") or "", "source": r.get("source") or "", "query": r.get("query") or "",
        "reasons": r["reasons"], "flags": r["flags"], "missing_fields": r["missing_fields"],
        "opinions": r["opinions"], "evidence": r["evidence"][:3],
    } for r in pending_rows]
    excluded_entries = [{
        "id": r["id"], "record_id": r["id"], "score": r["score"], "rationale": r.get("rationale") or "",
        "title": r["title"], "year": r["year"], "doi": r["doi"],
        "url": r.get("url") or "", "source": r.get("source") or "", "query": r.get("query") or "",
        "reasons": r["reasons"], "flags": r["flags"], "exclusion_hits": r["exclusion_hits"],
    } for r in excluded_rows]

    sources = [{
        "record_id": r["id"],
        "input_id": r.get("input_id") or r["id"],
        "input_index": r.get("input_index"),
        "input_file": input_info["filename"],
        "locator": "candidates[%s]#%s" % (
            r.get("input_index") if r.get("input_index") is not None else "?", r["id"]),
        "source": r.get("source") or "",
        "query": r.get("query") or "",
        "title": r.get("title") or "",
        "year": r.get("year"),
        "doi": r.get("doi") or "",
        "url": r.get("url") or "",
    } for r in sorted(records, key=lambda x: (
        x.get("input_index") if isinstance(x.get("input_index"), int) else 10 ** 9, x["id"]))]
    if records:
        add_change("input_read", "input",
                   "读取 %d 条候选记录（文件=%s，容器=%s，sha256=%s）；未改写原始记录" % (
                       len(records), input_info["filename"] or "n/a", norm_meta.get("container_key"),
                       (input_info["sha256"] or "")[:12] or "n/a"))
        add_change("criteria_interpretation", "research_question",
                   "研究问题来源=%s；topic=%d/population=%d/design=%d 词项，排除条款=%d，时间范围=[%s,%s]" % (
                       terms["question_source"], len(terms["terms"]["topic"]),
                       len(terms["terms"]["population"]), len(terms["terms"]["design"]),
                       len(terms["exclude_clauses"]), terms["time_range"][0], terms["time_range"][1]))
    for r in pending_rows:
        add_change("pending_review", r["id"], "转入人工复核：%s" % ", ".join(x["rule"] for x in r["reasons"]))
    add_change("screen_and_rank", "ranking",
               "筛选完成：保留=%d 待复核=%d 排除=%d 合并=%d；评分与规则见 screened_records[].reasons/evidence" % (
                   len(keep_rows), len(pending_rows), len(excluded_rows), len(aliases_rows)))
    add_change("editorial_note", "all",
               "以上为确定性机器流水：未做人工改写、未伪造复核结论；输入 fixture 标注仅作线索记录于 opinions/conflicts。")

    result = {
        "schema_version": "1.0",
        "skill": "search-screening",
        "skill_version": VERSION,
        "case_id": case_id,
        "research_question": question,
        "time_range": {"start": terms["time_range"][0], "end": terms["time_range"][1],
                       "sources": terms["time_sources"]},
        "status": status,
        "status_detail": status_detail,
        "pipeline_completed": True,
        "summary": counts,
        "top_k": k,
        "top_k_source": k_source,
        "top_k_ids": top_ids,
        "top_k_entries": top_entries,
        "ranking": ranking_entries,
        "pending": pending_entries,
        "excluded": excluded_entries,
        "human_review_ids": human_review_ids,
        "merged_duplicates": [{
            "id": a["id"], "merged_into": a["merged_into"], "duplicate_relation": a["duplicate_relation"],
            "title": a["title"], "year": a["year"], "doi": a["doi"], "venue": a["venue"],
            "source": a["source"], "reasons": a["reasons"],
        } for a in aliases_rows],
        "screened_records": screened_records,
        "duplicates": {
            "policy": "同一 DOI、规范化标题一致、标题词集合 Jaccard>=0.92（且作者姓氏重叠或年份相近）、Jaccard>=0.85 且第一作者相同、年份一致且双方均无注册号，或摘要词集合 Jaccard>=0.90 且第一作者相同、年份±1 且双方均无注册号的记录合并（带注册号的多篇报告不视为重复，见 linked_reports）；"
                      "代表记录优先正式发表版本，其次元数据完整度，再按 ID 字典序；合并项不参与排序。",
            "groups": duplicate_groups_out,
        },
        "conflicts": {
            "policy": "输入标注（fixture）彼此冲突时不按多数裁决，升级为 pending；与硬性排除冲突时保留排除并记录分歧。",
            "items": conflict_records,
        },
        "linked_reports": linked_reports,
        "uncertainty": {
            "level": u_level,
            "items": uncertainty_items,
            "handling": "缺失摘要/年份、标注冲突、低覆盖边界均保守置为 pending；不补造数据。",
        },
        "handoff": {
            "human_review_ids": human_review_ids,
            "review_queue": [{"id": r["id"], "priority": r["review_priority"],
                              "why": [x["rule"] for x in r["reasons"]]} for r in pending_rows],
            "k": k,
            "tie_policy": "先按标签层级 core<method<background 排序，再按百分制得分降序；同分按摘要证据数多者、年份新者、"
                          "ID 字典序升序排；完全同分同层共享 tie_group。",
        },
        "criteria_interpretation": criteria_interp,
        "input": input_info,
        "sources": sources,
        "queries": query_entries,
        "limitations": limitations,
        "data_access": data_access,
        "change_records": change_records,
        "warnings": warnings,
        "unmatched_annotations": unmatched,
        "violations": [],
        "evidence_log": {
            "query": query_for_log,
            "query_inputs": query_entries,
            "criteria_sources": terms["criteria_keys"],
            "time_range": {"start": terms["time_range"][0], "end": terms["time_range"][1]},
            "steps": [
                {"step": 1, "action": "read_input", "detail": "case_id=%s; candidates=%d; container=%s" % (
                    case_id, len(records), norm_meta.get("container_key"))},
                {"step": 2, "action": "interpret_criteria",
                 "detail": "topic=%d population=%d design=%d exclude_clauses=%d time_range=%s" % (
                     len(terms["terms"]["topic"]), len(terms["terms"]["population"]), len(terms["terms"]["design"]),
                     len(terms["exclude_clauses"]), str(terms["time_range"]))},
                {"step": 3, "action": "collect_fixture_opinions",
                 "detail": "opinion_entries=%d unmatched=%d" % (
                     sum(len(v) for v in annotations.values()), len(unmatched))},
                {"step": 4, "action": "deduplicate", "detail": "groups=%d merged_duplicates=%d" % (
                    len(groups), len(aliases_rows))},
                {"step": 5, "action": "screen_and_score",
                 "detail": "scoring=0-100 additive (relevance45+evidence15+criteria15+metadata10+source5+type5+consistency5); "
                           "ranking_tiers=core<method<background; ties shared tie_group"},
                {"step": 6, "action": "rank_and_handoff",
                 "detail": "k=%d kept=%d pending=%d excluded=%d" % (k, len(keep_rows), len(pending_rows), len(excluded_rows))},
            ],
            "ruleset": "references/rules.md; references/contract.md",
            "tool": "scripts/screen.py (%s)" % VERSION,
            "deterministic": True,
        },
    }
    contract_check = apply_contract(result, case)
    result["output_contract_check"] = contract_check
    for item in contract_check.get("aliased_fields", []) or []:
        add_change("contract_alias", item["field"],
                   "按 output_contract 以字段名 %s 提供（内容与 %s 相同）" % (item["field"], item["source"]))
    if contract_check["missing_from_result"]:
        result["warnings"].append("output_contract fields not auto-filled: %s" % ", ".join(contract_check["missing_from_result"]))
        if result["status"] == "complete":
            result["status"] = "partial"
            result["status_detail"] = result["status_detail"] + " 但输出契约字段 %s 需由执行 Agent 补齐。" % ", ".join(contract_check["missing_from_result"])
    return result


def derive_gold_decision(label):
    if label in ("core", "method", "background"):
        return "keep"
    if label == "duplicate":
        return "merged"
    if label == "pending":
        return "pending"
    if label in ("excluded", "exclude"):
        return "exclude"
    return "keep" if label in ("keep", "relevant", "include") else "exclude"


def evaluate(result, gold):
    recs = {}
    for r in result.get("screened_records", []):
        recs[str(r.get("id"))] = r
    ranking_ids = [str(r.get("id")) for r in result.get("ranking", []) if isinstance(r, dict)]
    gold_labels = gold.get("labels", {}) if isinstance(gold, dict) else {}
    gold_dec = {str(k): derive_gold_decision(str(v)) for k, v in gold_labels.items()}
    total = len(gold_labels)
    dec_match = 0
    label_match = 0
    screened_total = 0
    screened_label_match = 0
    for rid, gl in gold_labels.items():
        gl = str(gl)
        r = recs.get(str(rid))
        if r is None:
            continue
        if r.get("decision") == gold_dec[str(rid)]:
            dec_match += 1
        if r.get("label") == gl:
            label_match += 1
        if gl != "duplicate":
            screened_total += 1
            if r.get("label") == gl:
                screened_label_match += 1
    k = gold.get("k") or result.get("top_k") or 5
    k = int(k)
    key = [str(x) for x in gold.get("key_papers", [])]
    top = ranking_ids[:k]
    hits = [x for x in key if x in top]
    rank_pos = {}
    for pos, rid in enumerate(ranking_ids, start=1):
        rank_pos[rid] = pos
    key_ranks = {x: rank_pos.get(x) for x in key}
    found_ranks = [v for v in key_ranks.values() if v is not None]
    dup_total = 0
    dup_ok = 0
    for grp in gold.get("expected_duplicates", []):
        dup_total += 1
        mapped = set()
        merged_members = 0
        ok = True
        for rid in grp:
            r = recs.get(str(rid))
            if r is None:
                ok = False
                break
            if r.get("decision") == "merged":
                merged_members += 1
                mapped.add(str(r.get("merged_into")))
            else:
                mapped.add(str(rid))
        if ok and len(mapped) == 1 and merged_members == len(grp) - 1:
            dup_ok += 1
    conf_total = len(gold.get("expected_conflicts", []))
    conf_ok = 0
    for rid in gold.get("expected_conflicts", []):
        r = recs.get(str(rid))
        if r is None:
            continue
        if r.get("decision") == "pending" and ("annotation_conflict" in r.get("flags", []) or
                                                any(x.get("rule") == "P6" for x in r.get("reasons", []))):
            conf_ok += 1
    unique_rows = [r for r in result.get("screened_records", []) if r.get("decision") != "merged"]
    pending_count = sum(1 for r in unique_rows if r.get("decision") == "pending")
    kept = [r for r in unique_rows if r.get("decision") == "keep"]
    reason_cov = sum(1 for r in result.get("screened_records", []) if r.get("reasons"))
    ev_cov = sum(1 for r in kept if r.get("evidence"))
    metrics = {
        "records_expected": total,
        "decision_accuracy": round(dec_match / float(total), 4) if total else None,
        "label_accuracy": round(label_match / float(total), 4) if total else None,
        "label_accuracy_screened": round(screened_label_match / float(screened_total), 4) if screened_total else None,
        "k": k,
        "top_k_recall": round(len(hits) / float(len(key)), 4) if key else None,
        "top_k_precision": round(len(hits) / float(k), 4) if key else None,
        "key_ranks": key_ranks,
        "key_mean_rank": round(sum(found_ranks) / float(len(found_ranks)), 2) if found_ranks else None,
        "key_missing_from_ranking": sum(1 for v in key_ranks.values() if v is None),
        "duplicates_resolved": round(dup_ok / float(dup_total), 4) if dup_total else None,
        "duplicates_resolved_count": "%d/%d" % (dup_ok, dup_total),
        "conflicts_escalated": round(conf_ok / float(conf_total), 4) if conf_total else None,
        "conflicts_escalated_count": "%d/%d" % (conf_ok, conf_total),
        "pending_count": pending_count,
        "pending_rate": round(pending_count / float(len(unique_rows)), 4) if unique_rows else None,
        "kept_count": len(kept),
        "reason_coverage": round(reason_cov / float(len(result.get("screened_records", []))), 4) if result.get("screened_records") else None,
        "evidence_coverage_kept": round(ev_cov / float(len(kept)), 4) if kept else None,
    }
    return metrics
