"""Candidate, scope, notes and output-contract extraction (split for size)."""
from __future__ import annotations
import csv
import io
import json
import re
from pathlib import Path

from wc_io import (ID_KEYS, QUOTE_KEYS, TRIGGER_KEYS, LOC_KEYS, CANDIDATE_KEYS, CANDIDATE_FILE_KEYS,
                   SCOPE_KEYS, LOCK_KEYS, NOTES_KEYS, CONTRACT_KEYS, pick, read_text, load_json, iter_boxes)

FIELD_NAME_KEYS = ["name", "field", "key", "id", "path", "title"]


def _join_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "；".join(_join_text(v) for v in value if _join_text(v))
    if isinstance(value, dict):
        return "；".join(_join_text(v) for v in value.values() if _join_text(v))
    return str(value).strip()


def normalize_candidate(item, position, case_id):
    out = {"id": "", "quote": "", "trigger": "", "hints": {}, "raw": item}
    if isinstance(item, str):
        out["quote"] = item.strip()
    elif isinstance(item, dict):
        _, cid = pick(item, ID_KEYS)
        if isinstance(cid, (str, int)) and not isinstance(cid, bool) and str(cid).strip():
            out["id"] = str(cid).strip()
        _, quote = pick(item, QUOTE_KEYS)
        if isinstance(quote, dict):
            _, quote = pick(quote, QUOTE_KEYS)
        out["quote"] = _join_text(quote)
        _, trig = pick(item, TRIGGER_KEYS)
        out["trigger"] = _join_text(trig)
        for lk in LOC_KEYS:
            _, lv = pick(item, [lk])
            if isinstance(lv, (int, float, str)) and str(lv).strip() != "":
                out["hints"][lk] = lv
    if not out["id"]:
        out["id"] = "%s-%d" % (case_id, position + 1)
    return out


def _load_candidate_file(path, case_id):
    suffix = path.suffix.lower()
    if suffix == ".csv":
        rows = list(csv.DictReader(io.StringIO(read_text(path))))
        items = []
        for row in rows:
            low = {re.sub(r"[^a-z0-9]", "", k.lower()): v for k, v in row.items() if k}
            item = {}
            for target, aliases in (("id", ID_KEYS), ("text", QUOTE_KEYS), ("trigger", TRIGGER_KEYS)):
                for alias in aliases:
                    nk = re.sub(r"[^a-z0-9]", "", alias.lower())
                    if nk in low and low[nk]:
                        item[target] = low[nk]
                        break
            items.append(item)
        return items
    obj = load_json(path)
    if isinstance(obj, dict):
        _, inner = pick(obj, CANDIDATE_KEYS)
        if inner is not None:
            obj = inner
        elif any(isinstance(v, list) for v in obj.values()):
            obj = next(v for v in obj.values() if isinstance(v, list))
        elif obj and all(isinstance(v, (str, int, float)) for v in obj.values()):
            obj = [{"id": k, "text": v} for k, v in obj.items()]
    return obj if isinstance(obj, list) else []


def extract_candidates(case, base_dir=None, case_id="unknown"):
    warnings = []
    raw, cfile = None, None
    if isinstance(case, dict):
        boxes = iter_boxes(case)
        for _, box in boxes:
            _, val = pick(box, CANDIDATE_KEYS)
            if isinstance(val, list) and val:
                raw = val
                break
            if isinstance(val, dict) and val:
                raw = val
                break
            if isinstance(val, str) and val.strip().startswith(("[", "{")):
                raw = val
                break
        for _, box in boxes:
            _, val = pick(box, CANDIDATE_FILE_KEYS)
            if isinstance(val, str) and val.strip():
                cfile = val
                break
    if raw is None and isinstance(cfile, str) and cfile.strip():
        path = Path(base_dir) / cfile if base_dir is not None else Path(cfile)
        if not path.is_file() and base_dir is not None:
            alt = Path(base_dir) / Path(cfile).name
            path = alt if alt.is_file() else path
        if path.is_file():
            try:
                raw = _load_candidate_file(path, case_id)
            except Exception as exc:
                warnings.append("candidate file failed (%s): %s" % (path.name, exc))
        else:
            warnings.append("candidate file not found: %s" % cfile)
    if isinstance(raw, str) and raw.strip().startswith(("[", "{")):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            warnings.append("candidate JSON string failed: %s" % exc)
            raw = None
    if isinstance(raw, dict):
        _, inner = pick(raw, CANDIDATE_KEYS + ["records", "list", "data"])
        if isinstance(inner, list):
            raw = inner
        elif any(pick(raw, [k])[1] for k in QUOTE_KEYS):
            raw = [raw]
        elif raw and all(isinstance(v, (str, int, float)) for v in raw.values()):
            raw = [{"id": k, "text": v} for k, v in raw.items()]
        else:
            raw = []
    if not isinstance(raw, list):
        raw = []
        warnings.append("no candidate list found in case input")
    items = [normalize_candidate(item, i, case_id) for i, item in enumerate(raw)]
    seen = {}
    for it in items:
        base = it["id"]
        if base in seen:
            seen[base] += 1
            it["id"] = "%s#%d" % (base, seen[base])
            warnings.append("duplicate candidate id in input: %s" % base)
        else:
            seen[base] = 1
    return items, warnings


def _entry(d):
    e = {}
    _, text = pick(d, ["text", "quote", "content", "segment", "value", "原文", "范围", "description"])
    if text is not None:
        e["text"] = _join_text(text)
    _, paras = pick(d, ["paragraphs", "paragraph", "para", "paragraph_index"])
    if paras is not None:
        e["paragraphs"] = paras if isinstance(paras, list) else [paras]
    for alias in ("start", "start_paragraph", "start_para", "begin", "from"):
        _, v = pick(d, [alias])
        if isinstance(v, (int, float)):
            e["start"] = int(v)
            break
    for alias in ("end", "end_paragraph", "end_para", "to"):
        _, v = pick(d, [alias])
        if isinstance(v, (int, float)):
            e["end"] = int(v)
            break
    for k in ("char_start", "char_end", "offset"):
        _, v = pick(d, [k])
        if isinstance(v, (int, float)):
            e[k] = int(v)
    _, label = pick(d, ["label", "name", "id", "reason", "requirement", "title"])
    if label is not None:
        e["label"] = _join_text(label)
    return e


def _as_entries(value):
    entries = []
    if value is None:
        return entries
    if isinstance(value, str):
        if value.strip():
            entries.append({"text": value.strip()})
    elif isinstance(value, list):
        for v in value:
            entries.extend(_as_entries(v))
    elif isinstance(value, dict):
        marker_keys = ["text", "quote", "content", "paragraph", "paragraphs", "range", "start", "end",
                       "start_paragraph", "end_paragraph", "begin", "from", "to"]
        if any(pick(value, [k])[0] is not None for k in marker_keys):
            entries.append(_entry(value))
        else:
            for k, v in value.items():
                for e in _as_entries(v):
                    e.setdefault("label", str(k))
                    entries.append(e)
    return [e for e in entries if e.get("text") or e.get("paragraphs") or "start" in e]


_RANGE_RX = re.compile(
    r"第?\s*(\d{1,3})\s*(?:段|paragraphs?|paras?)?\s*(?:-|–|—|~|～|至|到|to)\s*(?:第\s*)?(\d{1,3})\s*(?:段|paragraphs?|paras?)?",
    re.IGNORECASE)
_SINGLE_PARA_RX = re.compile(r"第\s*(\d{1,3})\s*段")


def _scope_entries(value):
    if isinstance(value, str):
        hits = _RANGE_RX.findall(value)
        if hits:
            return [{"start": int(a), "end": int(b)} for a, b in hits if int(a) <= int(b)]
        nums = _SINGLE_PARA_RX.findall(value)
        if nums and re.search(r"仅|只|范围|锁定|逐字|保留|不得修改|不可修改|paragraph", value, re.I):
            return [{"paragraphs": sorted({int(n) for n in nums})}]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return [{"paragraphs": [int(value)]}]
    if isinstance(value, list) and value and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
        return [{"paragraphs": [int(v) for v in value]}]
    return _as_entries(value)


def extract_scope(case):
    scope, locks = [], []
    if isinstance(case, dict):
        for _, box in iter_boxes(case):
            if not scope:
                _, v = pick(box, SCOPE_KEYS)
                if v is not None:
                    scope = _scope_entries(v)
            if not locks:
                _, v = pick(box, LOCK_KEYS)
                if v is not None:
                    locks = _scope_entries(v)
            if scope and locks:
                break
    return {"edit_scope": scope, "locked": locks}


def extract_notes(case, depth=0):
    out = []
    if not isinstance(case, dict) or depth > 2:
        return out
    seen = set()

    def walk(v, key, d, sink):
        if v is None or d > 3:
            return
        if isinstance(v, str):
            if v.strip():
                sink.append({"key": key, "text": v.strip()})
        elif isinstance(v, (int, float)):
            sink.append({"key": key, "text": str(v)})
        elif isinstance(v, list):
            for item in v:
                walk(item, key, d + 1, sink)
        elif isinstance(v, dict):
            for k, item in v.items():
                walk(item, str(k), d + 1, sink)

    for _, box in iter_boxes(case):
        _, val = pick(box, NOTES_KEYS)
        if val is None:
            continue
        collected = []
        walk(val, "notes", 0, collected)
        for n in collected:
            sig = (n["key"], n["text"])
            if sig not in seen:
                seen.add(sig)
                out.append(n)
    return out


_REQ_FIELDS = ["case_id", "result", "evidence", "status", "uncertainties"]
_REQ_JUDGMENT_HINTS = [
    ("id", r"\bid\b|candidate_id|编号"),
    ("verdict", r"verdict|judg|判断"),
    ("features", r"features|表达特征|特征"),
    ("context_function", r"context_function|语境功能|功能"),
    ("evidence", r"evidence|依据"),
    ("handling", r"handling|处理方向|处理"),
]


def requirements_doc(base_dir):
    """Read common/output-requirements.md next to the case when the task shares one."""
    if base_dir is None:
        return None
    base = Path(base_dir)
    path = None
    for cand in (base / "common" / "output-requirements.md", base / "output-requirements.md",
                 base.parent / "common" / "output-requirements.md",
                 base / "environment" / "common" / "output-requirements.md",
                 base.parent / "environment" / "common" / "output-requirements.md",
                 base.parent / "output-requirements.md"):
        try:
            if cand.is_file():
                path = cand
                break
        except OSError:
            continue
    if path is None:
        try:
            cands = (sorted(base.glob("*/output-requirements.md"))
                     + sorted(base.glob("*/*/output-requirements.md"))
                     + sorted(base.glob("*/*/*/output-requirements.md")))
        except OSError:
            cands = []
        if not cands:
            return None
        path = cands[0]
    try:
        text = read_text(path)
    except OSError:
        return None
    fields = [f for f in _REQ_FIELDS if re.search(r"`?\b%s\b`?" % f, text)]
    judgment_fields = [name for name, rx in _REQ_JUDGMENT_HINTS if re.search(rx, text, re.I)]
    return {"file": path.name, "fields": fields, "judgment_fields": judgment_fields,
            "chars": len(text),
            "mentions_rewrite": bool(re.search(r"改写稿|rewritten|rewrite", text, re.I))}


def find_contract(case, base_dir=None):
    contract = None
    if isinstance(case, dict):
        for _, box in iter_boxes(case):
            _, val = pick(box, CONTRACT_KEYS)
            if isinstance(val, (dict, list, str)) and val:
                contract = val
                break
        if contract is None:
            for nest in ("task", "output", "submission", "spec"):
                sub = case.get(nest)
                if isinstance(sub, dict):
                    _, val = pick(sub, CONTRACT_KEYS)
                    if isinstance(val, (dict, list, str)) and val:
                        contract = val
                        break
    if contract is not None:
        return contract
    doc = requirements_doc(base_dir)
    if doc and len(doc["fields"]) >= 3 and "result" in doc["fields"]:
        spec = {}
        if "case_id" in doc["fields"]:
            spec["case_id"] = "字符串：原样带回输入 case_id"
        spec["result"] = {
            "judgments": "数组：逐候选判断（%s）" % "、".join(doc["judgment_fields"] or ["id", "verdict"]),
            "summary": "对象：候选计数与应修改/应保留数量"}
        if "evidence" in doc["fields"]:
            spec["evidence"] = "数组：每条候选可回查依据（candidate_id、quote、basis、locator）"
        if "status" in doc["fields"]:
            spec["status"] = "字符串：成功/部分完成/无法判断/失败及原因"
        if "uncertainties" in doc["fields"]:
            spec["uncertainties"] = "数组：未解决的不确定点"
        return spec
    return None


def _names_from_spec(spec):
    names = []
    if isinstance(spec, list):
        for item in spec:
            if isinstance(item, str) and item.strip():
                names.append(item.strip())
            elif isinstance(item, dict):
                _, n = pick(item, FIELD_NAME_KEYS)
                if n is not None and str(n).strip():
                    names.append(str(n).strip())
    elif isinstance(spec, dict):
        _, props = pick(spec, ["properties", "fields", "schema", "required_fields"])
        if props is not None and props is not spec:
            return _names_from_spec(props)
        for k, v in spec.items():
            if str(k).lower() in ("type", "description", "desc", "version", "title", "notes", "required"):
                continue
            names.append(str(k))
    elif isinstance(spec, str):
        names = re.findall(r"`([^`]{1,40})`", spec)
    seen, out = set(), []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def contract_top_fields(contract):
    return _names_from_spec(contract) if contract else []


def contract_subfields(spec):
    if isinstance(spec, dict):
        _, props = pick(spec, ["properties", "fields", "items", "schema"])
        if props is not None:
            return _names_from_spec(props)
        scalar = all(not isinstance(v, (dict, list)) for v in spec.values())
        if scalar:
            return _names_from_spec(spec)
        return _names_from_spec(spec)
    if isinstance(spec, (list, str)):
        return _names_from_spec(spec)
    return []


def contract_field_spec(contract, name):
    if isinstance(contract, dict):
        for k, v in contract.items():
            if str(k) == name:
                return v
    return None
