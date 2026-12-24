"""Shared IO, contract discovery and section helpers for paperdraft."""
from __future__ import annotations
import json
import re
from pathlib import Path

CANONICAL_ORDER = [
    "abstract", "keywords", "introduction", "methods", "results", "discussion",
    "conclusion", "limitations", "data_availability", "funding",
    "author_contributions", "conflict_of_interest", "ethics",
    "acknowledgements", "references", "supplementary",
]

SECTION_SYNONYMS = {
    "abstract": ["abstract", "摘要"],
    "keywords": ["keywords", "key words", "关键词"],
    "introduction": ["introduction", "background", "引言", "背景", "前言", "研究背景"],
    "methods": ["materials and methods", "methods and materials", "methodology",
                "methods", "method", "experimental procedures", "experimental section",
                "experimental", "材料与方法", "材料和方法", "实验方法", "研究方法", "方法"],
    "results": ["results", "result", "findings", "结果", "结果与分析"],
    "discussion": ["discussion", "讨论"],
    "conclusion": ["conclusions", "conclusion", "结论", "结语"],
    "limitations": ["limitations", "limitation", "study limitations", "局限", "不足之处", "不足"],
    "data_availability": ["data availability", "data and code availability", "availability of data",
                          "data availability statement", "数据可得性", "数据可用性", "数据获取", "数据可用"],
    "funding": ["funding", "funding statement", "financial support", "基金", "资助"],
    "author_contributions": ["author contributions", "author contribution", "author contribution statement",
                             "作者贡献"],
    "conflict_of_interest": ["conflict of interest", "conflicts of interest", "competing interest",
                             "competing interests", "declaration of interest", "利益冲突"],
    "ethics": ["ethics statement", "ethical approval", "ethics approval", "伦理声明", "伦理"],
    "acknowledgements": ["acknowledgements", "acknowledgments", "acknowledgement",
                         "acknowledgment", "致谢"],
    "references": ["references", "reference list", "bibliography", "参考文献"],
    "supplementary": ["supplementary", "supporting information", "补充材料"],
}

CASE_ID_KEYS = ["case_id", "caseId", "task_id", "taskId", "sample_id", "sampleId"]
CASE_ID_LOOSE = ["id"]
CONTRACT_KEYS = ["output_contract", "outputContract", "contract", "output_schema",
                 "result_schema", "required_outputs", "deliverables"]
FIELD_NAME_KEYS = ["name", "field", "key", "id", "path", "title"]

TASK_TEXT_KEYS = {"task", "tasks", "instruction", "instructions", "prompt", "prompts",
                  "brief", "requirement", "requirements", "description", "goal",
                  "objective", "user_request", "request", "constraint", "constraints",
                  "format", "formats", "deliverable", "deliverables", "rules", "spec",
                  "word_limit", "word_count", "length", "section_requirements",
                  "paper_type", "genre", "venue", "style", "language", "audience"}

MATERIAL_CONTAINERS = {"materials", "material", "references", "bibliography", "figures",
                       "tables", "datasets", "data", "records", "inputs", "supplementary"}

REQUIREMENT_CUES = [
    "包含", "包括", "含", "需", "须", "要求", "附", "至少", "至少含", "写明", "给出",
    "补全", "补充", "补齐", "完善", "附上",
    "with", "include", "including", "includes", "contain", "containing", "contains",
    "cover", "covering", "covers", "require", "required", "requires", "must", "should",
    "organize", "organise", "organized", "organised", "structure", "structured",
    "section", "sections", "format", "template", "comprise", "comprising", "consist",
]

SCHEMA_WRAPPERS = ("fields", "schema", "outputs", "required_fields", "items", "result_fields",
                   "output_contract", "outputContract", "contract")


def read_text(path):
    data = Path(path).read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = data.decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def dump_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def load_json(path):
    return json.loads(read_text(path))


def norm_space(value):
    return re.sub(r"\s+", " ", str(value)).strip()


def clean_number_text(value):
    s = str(value).strip()
    s = s.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    s = s.replace("\uff05", "%").replace("\u00a0", " ")
    s = s.strip()
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"[+-]?\d+,\d{1,2}", s):
        s = s.replace(",", ".")
    return s


def canonical_sections(heading):
    """Map a free-form heading to canonical section keys (may cover several)."""
    low = str(heading or "").strip().lower()
    if not low:
        return []
    hits = []
    for key in CANONICAL_ORDER:
        for syn in SECTION_SYNONYMS[key]:
            if syn in low:
                hits.append(key)
                break
    return hits


def _clauses(text):
    return [c for c in re.split(r"[\n。；;!?！？]+|(?<=[a-z])\.\s+", str(text)) if c.strip()]


def _has_cue(clause):
    low = clause.lower()
    return any(cue in low for cue in REQUIREMENT_CUES)


def _occurrence_allowed(clause, syn, original):
    if _has_cue(clause):
        return True
    if syn.isascii():
        m = re.search(r"\b" + re.escape(syn) + r"\b", original, re.I)
        if m and m.group(0)[:1].isupper():
            return True
    return False


def detect_required_sections(text):
    """Detect section names demanded by task wording (Chinese and English).

    Short synonyms (for example the bare Chinese word for 'method') are only
    accepted inside a clause that carries a requirement cue (include/contain/
    需/包含/...) or, for English, when written as a capitalised heading word.
    This avoids forcing a Methods section when the task merely says the skill
    should improve a method.
    """
    raw = str(text or "")
    clauses = _clauses(raw)
    hits = []
    for key in CANONICAL_ORDER:
        found = False
        for syn in SECTION_SYNONYMS[key]:
            for clause in clauses:
                low = clause.lower()
                start = 0
                while True:
                    idx = low.find(syn, start)
                    if idx < 0:
                        break
                    start = idx + 1
                    original = clause[idx:idx + len(syn)]
                    if _occurrence_allowed(clause, syn, original):
                        found = True
                        break
                if found:
                    break
            if found:
                break
        if found:
            hits.append(key)
    return hits


def find_case_id(case):
    if not isinstance(case, dict):
        return None
    hit = _find_key(case, CASE_ID_KEYS, depth=3)
    if hit:
        val = hit[1]
        if isinstance(val, (str, int)) and not isinstance(val, bool) and str(val).strip():
            return str(val).strip()
    for key in ("meta", "metadata", "case", "input", "inputs"):
        val = case.get(key)
        if isinstance(val, dict):
            hit = _find_key(val, CASE_ID_KEYS, depth=2)
            if hit and isinstance(hit[1], (str, int)) and not isinstance(hit[1], bool) and str(hit[1]).strip():
                return str(hit[1]).strip()
    val = case.get("id")
    if isinstance(val, (str, int)) and not isinstance(val, bool) and str(val).strip():
        return str(val).strip()
    return None


def _find_key(node, keys, depth=0, path="$"):
    if depth > 4 or not isinstance(node, dict):
        return None
    for key in keys:
        if key in node:
            return path + "." + key, node[key]
    for key, val in node.items():
        if isinstance(val, dict):
            found = _find_key(val, keys, depth + 1, path + "." + str(key))
            if found:
                return found
    return None


def _parse_field_spec(name, spec, default_req=True):
    desc, req = "", default_req
    if isinstance(spec, str):
        desc = spec
    elif isinstance(spec, dict):
        desc = str(spec.get("description") or spec.get("desc") or spec.get("type") or "")
        if "required" in spec:
            req = bool(spec["required"])
    if "optional" in desc.lower() or "可选" in desc:
        req = False
    return {"field": str(name), "required": req, "description": str(desc)[:400]}


def _flatten_props(prefix, node, out, depth=0):
    """Flatten nested JSON-Schema object properties into dotted field paths."""
    if depth > 3 or not isinstance(node, dict):
        return
    props = node.get("properties") if isinstance(node.get("properties"), dict) else None
    if not props:
        return
    req_list = node.get("required") if isinstance(node.get("required"), list) else None
    for name, spec in props.items():
        path = prefix + "." + str(name) if prefix else str(name)
        req = True if req_list is None else (name in req_list)
        out.append(_parse_field_spec(path, spec, req))
        if isinstance(spec, dict) and isinstance(spec.get("properties"), dict):
            _flatten_props(path, spec, out, depth + 1)


def parse_contract(value, _depth=0):
    fields = []
    if _depth > 3 or value is None:
        return fields
    if isinstance(value, dict):
        props = value.get("properties") if isinstance(value.get("properties"), dict) else None
        req_list = value.get("required") if isinstance(value.get("required"), list) else None
        if props:
            if any(isinstance(spec, dict) and isinstance(spec.get("properties"), dict)
                   for spec in props.values()):
                nested = []
                _flatten_props("", value, nested, _depth + 1)
                fields.extend(nested)
            else:
                for name, spec in props.items():
                    req = (True if req_list is None else name in req_list)
                    fields.append(_parse_field_spec(name, spec, req))
        elif any(k in value and isinstance(value[k], (dict, list)) for k in SCHEMA_WRAPPERS) and all(
                k in SCHEMA_WRAPPERS or k in ("notes", "note", "description", "title", "version",
                                              "instructions", "hints") for k in value):
            for key in SCHEMA_WRAPPERS:
                if key in value and isinstance(value[key], (dict, list)):
                    fields.extend(parse_contract(value[key], _depth + 1))
            return fields
        elif len(value) == 1 and next(iter(value)) in SCHEMA_WRAPPERS and isinstance(value[next(iter(value))], (dict, list)):
            inner = value[next(iter(value))]
            return parse_contract(inner, _depth + 1)
        elif req_list is not None and all(isinstance(x, str) for x in req_list) and len(value) <= 2:
            for name in req_list:
                fields.append({"field": name.strip(), "required": True, "description": ""})
        else:
            for name, spec in value.items():
                if name in ("required", "description", "type", "$schema",
                            "version", "additionalProperties", "title"):
                    continue
                fields.append(_parse_field_spec(name, spec))
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                fields.append({"field": item.strip(), "required": True, "description": ""})
            elif isinstance(item, dict):
                name = None
                for key in FIELD_NAME_KEYS:
                    if isinstance(item.get(key), str) and item[key].strip():
                        name = item[key]
                        break
                if not name:
                    continue
                desc = str(item.get("description") or item.get("desc") or "")
                req = bool(item.get("required", True))
                if "optional" in desc.lower() or "可选" in desc:
                    req = False
                fields.append({"field": name.strip(), "required": req,
                               "description": desc[:400]})
    seen, uniq = set(), []
    for fld in fields:
        if fld["field"] not in seen:
            seen.add(fld["field"])
            uniq.append(fld)
    return uniq


def find_contract(case):
    hit = _find_key(case, CONTRACT_KEYS)
    if not hit:
        return [], None
    path, value = hit
    return parse_contract(value), path


def contract_fields(case):
    return find_contract(case)[0]


def collect_task_text(case):
    """Collect instruction-like strings (never used as evidence)."""
    parts = []

    def walk(node, key=""):
        if isinstance(node, dict):
            if key in MATERIAL_CONTAINERS:
                return
            for k, v in node.items():
                kl = str(k).lower()
                if kl in MATERIAL_CONTAINERS:
                    continue
                if kl in TASK_TEXT_KEYS or kl in ("output_contract", "outputcontract", "contract"):
                    walk(v, kl)
                elif isinstance(v, (dict, list)):
                    walk(v, kl)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, str):
                    parts.append(item)
                else:
                    walk(item, key)
        elif isinstance(node, str):
            parts.append(node)

    walk(case)
    fields = contract_fields(case)
    for fld in fields:
        if fld.get("description"):
            parts.append(fld["description"])
    return "\n".join(parts)


TASK_SIBLING_FILES = ("task.md", "task.txt", "instructions.md", "output-requirements.md")


def gather_task_text(case, case_path):
    """Instruction text from case.json plus sibling task/requirement files (never evidence)."""
    parts = [collect_task_text(case)]
    if case_path:
        base = Path(case_path).parent
        candidates = [base / name for name in TASK_SIBLING_FILES]
        candidates.append(base / "common" / "output-requirements.md")
        seen = set()
        for path in candidates:
            if not path.is_file():
                continue
            try:
                extra = read_text(path).strip()
            except Exception:
                continue
            if extra and extra not in seen:
                seen.add(extra)
                parts.append(extra)
    return "\n".join(p for p in parts if p).strip()


def parse_contract_from_text(text):
    """Best-effort conservative contract extraction from task.md wording."""
    raw = str(text or "")
    fields = []
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S):
        try:
            obj = json.loads(m.group(1))
        except ValueError:
            continue
        if isinstance(obj, dict) and ("output_contract" in obj or "properties" in obj):
            cand = obj.get("output_contract", obj)
            fields = parse_contract(cand)
            if fields:
                return fields
    header = None
    for line in raw.splitlines():
        if not line.strip().startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        low = [c.lower() for c in cells]
        if header is None and any(re.search(r"字段|field|字段名|key|输出", c) for c in low) and \
                any(re.search(r"说明|description|要求|含义|类型|格式", c) for c in low):
            header = low
            continue
        if header is not None and any(re.fullmatch(r"-{2,}:?", c) for c in cells):
            continue
        if header is not None and cells:
            name = cells[0].strip("`* ")
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{1,40}|[\u4e00-\u9fff_]{2,20}", name):
                desc = cells[1] if len(cells) > 1 else ""
                req = not ("optional" in desc.lower() or "可选" in desc)
                fields.append({"field": name, "required": req, "description": desc[:400]})
    m = re.search(r"(?:输出字段|输出契约|output_contract|输出要求|Output fields)[:：]\s*([^\n]+)", raw, re.I)
    if not fields and m:
        for tok in re.findall(r"`([^`]+)`", m.group(1)):
            fields.append({"field": tok.strip(), "required": True, "description": ""})
    seen, uniq = set(), []
    for fld in fields:
        if fld["field"] not in seen:
            seen.add(fld["field"])
            uniq.append(fld)
    return uniq


def resolve_contract(case, task_text=""):
    fields = contract_fields(case)
    if fields:
        return fields, find_contract(case)[1]
    if task_text:
        parsed = parse_contract_from_text(task_text)
        if parsed:
            return parsed, "task_text"
    return [], None


_ABSTRACT_LIMIT_PATTERNS = [
    r"(?:abstract|abstracts|摘要)[^.\n]{0,40}?(?:≤|<=|不超过|最多|at most|no more than|max(?:imum)?(?:\s+of)?|within|限(?:于)?|控制在)\s*(\d[\d,]*)\s*(?:words?|词|字)",
    r"(?:abstract|abstracts|摘要)[^.\n]{0,40}?(\d[\d,]*)\s*(?:words?|词|字)\s*(?:or (?:less|fewer)|max(?:imum)?|以内|以下|内)",
    r"(?:abstract|abstracts|摘要)[^.\n]{0,40}?(?:must|should|shall)\s+(?:be\s+)?(?:no more than\s+|under\s+|within\s+|at most\s+)?(\d[\d,]*)\s*(?:words?|词|字)",
]
_RANGE_PATTERNS = [
    r"(\d[\d,]*)\s*(?:[-–—~至到]|to)\s*(\d[\d,]*)\s*(?:words?|词|字)",
    r"between\s+(\d[\d,]*)\s+and\s+(\d[\d,]*)\s+words?",
]
_MAX_WORDS_PATTERNS = [
    r"(?:total|manuscript|paper|全文|正文|稿件)?[^.\n]{0,24}?(?:≤|<=|不超过|at most|no more than|within|no longer than)\s*(\d[\d,]*)\s*(?:words?|词|字)",
    r"(?:total|manuscript|paper|全文|正文|稿件)[^.\n]{0,24}?(\d[\d,]*)\s*(?:words?|词|字)\s*(?:or (?:less|fewer)|max(?:imum)?|以内|以下|内)",
]
_MIN_WORDS_PATTERNS = [
    r"[^.\n]{0,24}?(?:≥|>=|不少于|至少|at least|no fewer than|no less than)\s*(\d[\d,]*)\s*(?:words?|词|字)",
]


def _clause_before(raw, pos):
    seg = raw[max(0, pos - 30):pos]
    seg = re.split(r"[，,。.;；\n]", seg)[-1]
    return seg.lower()


def _clause_at(raw, pos):
    seg = re.split(r"[，,。.;；\n]", raw[:pos])[-1]
    return seg.lower()


def detect_constraints(text):
    """Detect explicit, deterministic constraints stated in task wording."""
    raw = str(text or "")
    out = {}
    for pat in _ABSTRACT_LIMIT_PATTERNS:
        m = re.search(pat, raw, re.I)
        if m:
            out["abstract_word_limit"] = int(m.group(1).replace(",", ""))
            break
    for pat in _RANGE_PATTERNS:
        m = re.search(pat, raw, re.I)
        if m:
            pre = _clause_before(raw, m.start())
            if "abstract_word_limit" not in out and re.search(r"abstract|摘要", _clause_at(raw, m.end())):
                out.setdefault("abstract_word_min", int(m.group(1).replace(",", "")))
                out.setdefault("abstract_word_limit", int(m.group(2).replace(",", "")))
            else:
                out.setdefault("min_words", int(m.group(1).replace(",", "")))
                out.setdefault("max_words", int(m.group(2).replace(",", "")))
            break
    if "max_words" not in out:
        done = False
        for pat in _MAX_WORDS_PATTERNS:
            for m in re.finditer(pat, raw, re.I):
                pre = _clause_at(raw, m.end())
                val = int(m.group(1).replace(",", ""))
                if re.search(r"abstract|摘要", pre):
                    if "abstract_word_limit" not in out:
                        out["abstract_word_limit"] = val
                    continue
                out.setdefault("max_words", val)
                done = True
                break
            if done:
                break
    if "min_words" not in out:
        for pat in _MIN_WORDS_PATTERNS:
            m = re.search(pat, raw, re.I)
            if m:
                pre = _clause_at(raw, m.end())
                if not re.search(r"abstract|摘要", pre):
                    out.setdefault("min_words", int(m.group(1).replace(",", "")))
                break
    if re.search(r"作者[-－—]年份|著者[-－—]出版年|author[-\s]?year|harvard|\bAPA\b", raw, re.I):
        out["cite_style"] = "author-year"
    elif re.search(r"数字(?:编号|顺序|上标)?(?:制|格式)|顺序编码|numeric|vancouver|numbered\s+citations?|"
                   r"引用(?:格式|风格)[^\n]{0,12}(?:数字|\[\d|方括号)", raw, re.I):
        out["cite_style"] = "numeric"
    if re.search(r"(?:用|以|使用|撰写|写作|write|written|draft|prepare)[^\n]{0,14}(?:中文|汉语)|"
                 r"Chinese\s+(?:manuscript|paper|abstract|draft)", raw, re.I):
        out["language"] = "zh"
    elif re.search(r"(?:用|以|使用|撰写|写作|in|write|written|draft|prepare)[^\n]{0,20}?\b(?:英文|English)\b|"
                   r"English\s+(?:manuscript|paper|abstract|draft)", raw, re.I):
        out["language"] = "en"
    return out


def count_words(text):
    """Deterministic word count: ASCII words plus one per CJK character."""
    body = re.sub(r"\[GAP:[^\]]*\]", " ", str(text or ""))
    return len(re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", body)) + \
        len(re.findall(r"[\u4e00-\u9fff]", body))


def has_path(obj, path):
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False
    return True


def get_path(obj, path):
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def set_path(obj, path, value):
    parts = str(path).split(".")
    cur = obj
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def parse_markdown_sections(text):
    lines = str(text).split("\n")
    title, preamble, sections, cur = "", [], [], None
    for line in lines:
        if re.match(r"^#\s+", line) and not title:
            title = re.sub(r"^#\s+", "", line).strip()
            continue
        m = re.match(r"^(#{2,3})\s+(.*\S)\s*$", line)
        if m and len(m.group(1)) == 2:
            cur = {"heading": m.group(2).strip(),
                   "canonical": canonical_sections(m.group(2)), "lines": []}
            sections.append(cur)
            continue
        if cur is None:
            preamble.append(line)
        else:
            cur["lines"].append(line)
    return {
        "title": title,
        "preamble": "\n".join(preamble).strip(),
        "sections": [{"heading": s["heading"], "canonical": s["canonical"],
                      "text": "\n".join(s["lines"]).strip()} for s in sections],
    }
