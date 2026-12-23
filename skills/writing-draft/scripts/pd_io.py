"""Shared IO, contract discovery and section helpers for paperdraft."""
from __future__ import annotations
import json
import re
from pathlib import Path

CANONICAL_ORDER = [
    "abstract", "keywords", "introduction", "methods", "results", "discussion",
    "conclusion", "limitations", "data_availability", "funding",
    "author_contributions", "conflict_of_interest", "acknowledgements",
    "references", "supplementary",
]

SECTION_SYNONYMS = {
    "abstract": ["abstract", "摘要"],
    "keywords": ["keywords", "key words", "关键词"],
    "introduction": ["introduction", "background", "引言", "背景", "前言"],
    "methods": ["materials and methods", "methodology", "methods", "method",
                "experimental", "材料与方法", "实验方法", "研究方法", "方法"],
    "results": ["results", "result", "findings", "结果"],
    "discussion": ["discussion", "讨论"],
    "conclusion": ["conclusions", "conclusion", "结论", "结语"],
    "limitations": ["limitations", "limitation", "局限", "不足"],
    "data_availability": ["data availability", "data and code availability",
                          "数据可得性", "数据可用性", "数据获取"],
    "funding": ["funding", "基金", "资助"],
    "author_contributions": ["author contributions", "author contribution", "作者贡献"],
    "conflict_of_interest": ["conflict of interest", "competing interest",
                             "declaration of interest", "利益冲突"],
    "acknowledgements": ["acknowledgements", "acknowledgments", "acknowledgement",
                         "acknowledgment", "致谢"],
    "references": ["references", "reference list", "bibliography", "参考文献"],
    "supplementary": ["supplementary", "supporting information", "补充材料"],
}

CASE_ID_KEYS = ["case_id", "caseId", "id", "task_id", "taskId", "sample_id"]
CONTRACT_KEYS = ["output_contract", "outputContract", "contract", "output_schema",
                 "result_schema", "required_outputs", "deliverables"]
FIELD_NAME_KEYS = ["name", "field", "key", "id", "path", "title"]

TASK_TEXT_KEYS = {"task", "tasks", "instruction", "instructions", "prompt", "prompts",
                  "brief", "requirement", "requirements", "description", "goal",
                  "objective", "user_request", "request"}


def read_text(path):
    data = Path(path).read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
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
    s = str(value).strip().replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        s = s.replace(",", "")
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


def detect_required_sections(text):
    """Detect section names demanded by task wording (Chinese and English)."""
    low = str(text or "").lower()
    hits = []
    for key in CANONICAL_ORDER:
        for syn in SECTION_SYNONYMS[key]:
            if syn in low:
                hits.append(key)
                break
    return hits


def find_case_id(case):
    if isinstance(case, dict):
        for key in CASE_ID_KEYS:
            val = case.get(key)
            if isinstance(val, (str, int)) and not isinstance(val, bool) and str(val).strip():
                return str(val).strip()
        for key in ("meta", "metadata", "case"):
            val = case.get(key)
            if isinstance(val, dict):
                found = find_case_id(val)
                if found:
                    return found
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


def parse_contract(value):
    fields = []
    if isinstance(value, dict):
        props = value.get("properties") if isinstance(value.get("properties"), dict) else None
        req_list = value.get("required") if isinstance(value.get("required"), list) else None
        if props:
            for name, spec in props.items():
                desc, req = "", (True if req_list is None else name in req_list)
                if isinstance(spec, dict):
                    desc = str(spec.get("description") or spec.get("desc") or spec.get("type") or "")
                    if "required" in spec:
                        req = bool(spec["required"])
                elif isinstance(spec, str):
                    desc = spec
                fields.append({"field": str(name), "required": req, "description": desc[:400]})
        else:
            for name, spec in value.items():
                if name in ("required", "description", "notes", "type", "$schema", "version"):
                    continue
                desc, req = "", True
                if isinstance(spec, str):
                    desc = spec
                elif isinstance(spec, dict):
                    desc = str(spec.get("description") or spec.get("desc") or spec.get("type") or "")
                    if "required" in spec:
                        req = bool(spec["required"])
                if "optional" in desc.lower() or "可选" in desc:
                    req = False
                fields.append({"field": str(name), "required": req, "description": desc[:400]})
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
                fields.append({"field": name.strip(), "required": bool(item.get("required", True)),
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
            for k, v in node.items():
                kl = str(k).lower()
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
