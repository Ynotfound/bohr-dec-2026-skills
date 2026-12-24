"""Schema-tolerant normalization for research-novelty case inputs.

Accepts dict/list layouts and common field aliases (English and Chinese).
Every guess is recorded in mapping/issues; nothing is invented silently.
"""
import json
import re

class InputError(Exception):
    pass


def _issue(code, detail, refs=None):
    return {"code": code, "detail": detail, "refs": list(refs or [])}


def load_json(path):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise InputError("cannot read input file: %s" % (exc.strerror or exc)) from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("input file is not valid UTF-8 text: %s" % exc) from None
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError("invalid JSON at line %d column %d: %s" % (exc.lineno, exc.colno, exc.msg)) from None


def _txt(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        parts = [_txt(x) for x in value]
        return "，".join(p for p in parts if p)
    return ""


def _deep_text(value, depth=0):
    if depth > 4:
        return ""
    if isinstance(value, dict):
        parts = []
        for k, v in value.items():
            if str(k).lower() in ("id", "type", "kind", "name", "key"):
                continue
            t = _txt(v) if not isinstance(v, (dict, list)) else _deep_text(v, depth + 1)
            if t:
                parts.append(t)
        return "；".join(parts)
    if isinstance(value, list):
        parts = []
        for v in value:
            t = _txt(v) if not isinstance(v, (dict, list)) else _deep_text(v, depth + 1)
            if t:
                parts.append(t)
        return "，".join(parts)
    return _txt(value)


def _first(d, keys):
    if not isinstance(d, dict):
        return None
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return None


def _pick(d, keys):
    if not isinstance(d, dict):
        return None, None
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return k, d[k]
    return None, None


def _norm_ref(ref):
    if isinstance(ref, str):
        s = ref.strip()
        if not s:
            return None
        return {"source": s, "locator": "", "quote": "", "field": "",
                "polarity_raw": None, "contradicts": "", "note": ""}
    if isinstance(ref, dict):
        src = _txt(_first(ref, ("source", "source_id", "sourceId", "ref", "record", "record_id",
                                "doc", "document", "doc_id", "document_id", "paper", "paper_id", "id")))
        loc = _txt(_first(ref, ("locator", "location", "where", "section", "sec", "page", "pages",
                                "passage_id", "anchor", "span", "locus", "locus_id")))
        quote = _txt(_first(ref, ("quote", "text", "excerpt", "passage", "evidence_text",
                                  "snippet", "content", "exact_quote", "verbatim_quote",
                                  "quote_text", "evidence_quote")))
        field = _txt(_first(ref, ("field", "metric", "aspect", "dimension", "claim_field", "indicator",
                                  "attribute", "signal", "criterion")))
        pol = _first(ref, ("polarity", "direction", "stance", "sign"))
        if pol is None and isinstance(ref.get("supports"), (bool, str, int)):
            pol = ref.get("supports")
        contra_raw = _first(ref, ("contradicts", "contradict", "opposes", "conflicts_with"))
        contra = "" if isinstance(contra_raw, bool) else _txt(contra_raw)
        note = _txt(_first(ref, ("note", "reason", "comment", "remark", "rationale",
                                 "justification", "explanation")))
        return {"source": src, "locator": loc, "quote": quote, "field": field,
                "polarity_raw": pol, "contradicts": contra, "note": note}
    return None


def _refs(raw):
    if raw is None or raw == "":
        return []
    if isinstance(raw, (str, dict)):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        r = _norm_ref(item)
        if r is not None:
            out.append(r)
    return out


def _keywords(value):
    if value is None:
        return []
    items = []
    if isinstance(value, str):
        items = re.split(r"[,，;；、|\n]+", value)
    elif isinstance(value, list):
        for x in value:
            if isinstance(x, str):
                items.extend(re.split(r"[,，;；、|\n]+", x))
            elif isinstance(x, dict):
                items.append(_txt(_first(x, ("term", "keyword", "text", "criterion", "rule", "name", "value"))))
    elif isinstance(value, dict):
        for ik in ("keywords", "terms", "include", "exclude", "items", "list", "criteria"):
            if ik in value and isinstance(value[ik], (list, str)):
                return _keywords(value[ik])
        one = _first(value, ("term", "keyword", "text", "criterion", "rule", "name", "value"))
        if isinstance(one, str) and one.strip():
            items = [one]
        else:
            items = [str(k) for k in value.keys()]
    else:
        return []
    out = []
    for it in items:
        s = str(it).strip()
        s = re.sub(r"^[-*•·–—]\s*", "", s)
        s = re.sub(r"^\d{1,2}[.)、:：]\s*", "", s)
        s = re.sub(r"^(?:纳入|排除|剔除|include|exclude|必须|需要|需|应当|should|must|不得|不要)\s*"
                   r"(?:标准|条件|关键词|criteria)?\s*[:：]\s*", "", s, flags=re.I)
        s = s.strip().strip("。.;；").strip('“”‘’"\'')
        if s and s not in out:
            out.append(s)
    return out


def _str_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [x.strip() for x in re.split(r"[\n;；]+", value) if x.strip()]
    if isinstance(value, list):
        out = []
        for x in value:
            if isinstance(x, str) and x.strip():
                out.append(x.strip())
            elif isinstance(x, dict):
                t = _txt(_first(x, ("query", "text", "term", "name", "value")))
                if t:
                    out.append(t)
        return out
    if isinstance(value, dict):
        return [str(k) for k in value.keys()]
    return []


def _norm_passage(p, default_verbatim):
    if isinstance(p, str):
        return {"id": "", "locator": "", "quote": p.strip(), "field": "",
                "polarity_raw": None, "contradicts": "", "note": "",
                "verbatim": bool(default_verbatim)}
    if not isinstance(p, dict):
        return None
    quote_keys = ("quote", "excerpt", "passage", "evidence_text", "snippet", "exact_quote",
                  "verbatim_quote", "quote_text", "evidence_quote")
    quote = _txt(_first(p, ("quote", "excerpt", "passage", "evidence_text", "snippet",
                            "text", "content", "finding", "statement", "claim",
                            "exact_quote", "verbatim_quote", "quote_text", "evidence_quote")))
    locator = _txt(_first(p, ("locator", "location", "where", "section", "sec", "page", "pages",
                              "passage_id", "anchor", "span", "locus", "locus_id")))
    pid = _txt(_first(p, ("id", "evidence_id", "record_id", "key", "ref_id")))
    field = _txt(_first(p, ("field", "metric", "aspect", "dimension", "indicator",
                            "attribute", "signal", "criterion")))
    pol = _first(p, ("polarity", "direction", "stance", "sign"))
    if pol is None and isinstance(p.get("supports"), (bool, str, int)):
        pol = p.get("supports")
    contra_raw = _first(p, ("contradicts", "contradict", "opposes", "conflicts_with"))
    contra = "" if isinstance(contra_raw, bool) else _txt(contra_raw)
    note = _txt(_first(p, ("note", "reason", "comment", "remark", "rationale",
                           "justification", "explanation")))
    verbatim = p.get("verbatim") if isinstance(p.get("verbatim"), bool) else None
    if verbatim is None:
        verbatim = bool(default_verbatim) or any(k in p for k in quote_keys)
    return {"id": pid, "locator": locator, "quote": quote, "field": field,
            "polarity_raw": pol, "contradicts": contra, "note": note, "verbatim": verbatim}


def _norm_claim(c, idx, issues):
    if isinstance(c, str):
        c = {"text": c}
    if not isinstance(c, dict):
        issues.append(_issue("CLAIM_BAD_ENTRY", "第 %d 条创新陈述不是对象或字符串，已跳过。" % (idx + 1), ["index:%d" % idx]))
        return None
    raw_id = _first(c, ("id", "claim_id", "claimId", "key"))
    cid = _txt(raw_id) or "C%d" % (idx + 1)
    if not _txt(raw_id):
        issues.append(_issue("GENERATED_CLAIM_ID", "第 %d 条创新陈述缺少 id，已生成 %s。" % (idx + 1, cid), [cid]))
    text = _txt(_first(c, ("text", "statement", "claim", "claim_text", "description", "title", "content",
                           "innovation", "novelty_claim", "innovation_claim", "point", "contribution",
                           "assertion", "summary", "创新点", "创新陈述")))
    ctype = _first(c, ("type", "category", "kind", "novelty_type", "类型"))
    refs_raw = None
    for rk in ("evidence", "links", "prior_work", "prior_works", "supports", "sources", "refs",
               "references", "citations", "backlinks", "evidence_refs", "prior_evidence", "support_refs",
               "record_refs", "evidence_ids", "records", "source_ids", "citations_list"):
        if rk in c:
            refs_raw = c[rk]
            break
    return {"id": cid, "text": text, "type_explicit": _txt(ctype), "refs": _refs(refs_raw)}


def _norm_premise(x, idx, issues):
    if isinstance(x, str):
        x = {"text": x}
    if not isinstance(x, dict):
        issues.append(_issue("PREMISE_BAD_ENTRY", "第 %d 条可行性前提不是对象或字符串，已跳过。" % (idx + 1), ["index:%d" % idx]))
        return None
    raw_id = _first(x, ("id", "premise_id", "key"))
    pid = _txt(raw_id) or "P%d" % (idx + 1)
    if not _txt(raw_id):
        issues.append(_issue("GENERATED_PREMISE_ID", "第 %d 条前提缺少 id，已生成 %s。" % (idx + 1, pid), [pid]))
    text = _txt(_first(x, ("text", "statement", "premise", "premise_text", "description", "constraint",
                           "condition", "requirement", "assumption", "item", "内容", "前提")))
    status = _first(x, ("status", "state", "assessment", "support_status"))
    if status is None and isinstance(x.get("assumption"), bool):
        status = "assumption" if x["assumption"] else None
    category = _first(x, ("category", "type", "kind", "dimension"))
    refs_raw = None
    for rk in ("evidence", "support", "supports", "sources", "refs", "references",
               "evidence_refs", "grounding", "record_refs", "evidence_ids", "citations", "citation",
               "records"):
        if rk in x and not isinstance(x[rk], bool):
            refs_raw = x[rk]
            break
    if refs_raw is None:
        for rk in ("basis", "grounds", "justification"):
            v = x.get(rk)
            if isinstance(v, (list, dict)) or (isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,32}", v.strip() or "x")):
                refs_raw = v
                break
    return {"id": pid, "text": text, "status_explicit": _txt(status), "category_explicit": _txt(category),
            "refs": _refs(refs_raw)}


def _norm_source(item, idx, issues):
    if isinstance(item, str):
        item = {"id": item, "title": item, "text": ""}
    if not isinstance(item, dict):
        raise InputError("source entry %d must be an object or string; got %s" % (idx + 1, type(item).__name__))
    raw_id = _first(item, ("id", "source_id", "sourceId", "ref", "key", "record_id", "paper_id"))
    sid = _txt(raw_id) or "S%02d" % (idx + 1)
    if not _txt(raw_id):
        issues.append(_issue("GENERATED_SOURCE_ID", "第 %d 个来源缺少 id，已生成 %s。" % (idx + 1, sid), [sid]))
    title = _txt(_first(item, ("title", "name", "heading")))
    body_parts = []
    for bk in ("text", "abstract", "content", "full_text", "fulltext", "fullText", "body", "body_text",
               "bodyText", "excerpt", "summary", "snippet", "paper_text", "paperText", "extracted_text",
               "extractedText", "abstract_text", "abstractText", "plain_text", "plainText", "raw_text",
               "rawText", "source_text", "sourceText", "document_text", "paper_content", "full_content",
               "tldr", "正文", "摘要", "全文"):
        val = item.get(bk)
        joined = _txt(val) if not isinstance(val, (dict, list)) else _deep_text(val)
        if joined and joined not in body_parts:
            body_parts.append(joined)
    secs = item.get("sections")
    if isinstance(secs, list):
        for sec in secs:
            if isinstance(sec, dict):
                st = _txt(_first(sec, ("text", "content", "body")))
                if st and st not in body_parts:
                    body_parts.append(st)
    body = "\n".join(body_parts)
    fields = {}
    f_raw = _first(item, ("fields", "comparison", "matrix", "attributes", "comparison_fields",
                          "extracted_fields", "key_fields", "field_values"))
    if isinstance(f_raw, dict):
        for fk, fv in f_raw.items():
            v = _txt(fv) if not isinstance(fv, (dict, list)) else _deep_text(fv)
            if v:
                fields[str(fk)] = v
    elif isinstance(f_raw, list):
        for entry in f_raw:
            if not isinstance(entry, dict):
                continue
            fk = _txt(_first(entry, ("field", "name", "dimension", "aspect", "key")))
            fv = _first(entry, ("value", "text", "content", "description"))
            v = _txt(fv) if not isinstance(fv, (dict, list)) else _deep_text(fv)
            if fk and v:
                fields[str(fk)] = v
    top_field_keys = {
        "task": ("task", "research_task", "problem", "objective", "任务", "研究任务"),
        "method": ("method", "methods", "approach", "technique", "methods_used", "方法"),
        "data": ("data", "dataset", "datasets", "data_source", "corpus", "数据", "数据集"),
        "evaluation": ("evaluation", "evaluation_metric", "evaluation_methods", "metric", "metrics",
                       "benchmark", "evaluation_method", "评价", "评价方式", "评价指标"),
        "conclusion": ("conclusion", "findings", "finding", "result", "results", "main_finding",
                       "key_finding", "结论", "主要结论"),
    }
    for canon, keys in top_field_keys.items():
        if canon in fields:
            continue
        _, v = _pick(item, keys)
        if _txt(v) and not isinstance(v, (list, dict)):
            fields[canon] = _txt(v)
    disp = None
    reason = ""
    inc_flag = item.get("included")
    if isinstance(inc_flag, bool):
        disp = "included" if inc_flag else "excluded"
        reason = "explicit included flag"
    exc_flag = item.get("excluded")
    if disp is None and isinstance(exc_flag, bool):
        disp = "excluded" if exc_flag else "included"
        reason = "explicit excluded flag"
    if disp is None:
        for ek in ("decision", "eligibility", "status", "disposition", "screening", "screen",
                   "screen_decision", "screening_decision", "inclusion_decision"):
            val = item.get(ek)
            if isinstance(val, str) and val.strip():
                low = val.strip().lower()
                if any(w in low for w in ("exclud", "ineligib", "reject", "排除", "不纳入")):
                    disp = "excluded"
                elif any(w in low for w in ("includ", "eligib", "纳入", "合格")):
                    disp = "included"
                elif any(w in low for w in ("maybe", "uncertain", "unclear", "待定", "不确定", "可能")):
                    disp = "unclear"
                if disp is not None:
                    reason = "explicit %s=%s" % (ek, low[:40])
                    break
    explicit_reason = _txt(_first(item, ("reason", "decision_reason", "exclusion_reason", "screen_reason",
                                         "eligibility_reason", "纳排理由")))
    if explicit_reason:
        reason = explicit_reason
    passages = []
    lists = (("passages", "evidence", "quotes", "excerpts", "spans", "snippets", "evidence_quotes",
              "supporting_quotes", "evidence_records"), True), (("findings", "results", "claims"), False)
    for keys, default_verb in lists:
        for pk in keys:
            v = item.get(pk)
            if isinstance(v, list):
                for entry in v:
                    p = _norm_passage(entry, default_verb)
                    if p is not None and (p["quote"] or p["locator"]):
                        passages.append(p)
            elif isinstance(v, dict):
                p = _norm_passage(v, default_verb)
                if p is not None and (p["quote"] or p["locator"]):
                    passages.append(p)
    return {
        "id": sid, "title": title, "body": body, "fields": fields,
        "year": _txt(_first(item, ("year", "publication_year", "published", "date"))),
        "venue": _txt(_first(item, ("venue", "journal", "conference", "publisher"))),
        "explicit_disposition": disp, "explicit_reason": reason,
        "passages": passages, "order": idx,
    }


def extract_required_fields(contract):
    """Collect required output field names from many contract shapes.

    Accepts wrapper dicts/lists, json-schema style properties/required,
    field objects, mapping dicts (field -> description), Chinese field names
    and free-text contracts (backticked names, snake_case names).
    """
    names = []

    def add(n):
        n = str(n).strip().strip('`').strip()
        if n and len(n) <= 80 and n not in names:
            names.append(n)

    def alias_ok(tok):
        try:
            from nv_policy import alias_canonical as _ac
        except Exception:
            return False
        try:
            return bool(_ac(str(tok)))
        except Exception:
            return False

    def known_key(tok):
        try:
            from nv_policy import RESULT_KEYS as _RK
        except Exception:
            return False
        return str(tok) in _RK

    wrapper_keys = ("required_fields", "required", "fields", "properties", "sections", "keys",
                    "required_keys", "output_fields", "top_level_fields", "required_sections",
                    "result_fields", "contract_fields", "required_output_fields", "output_sections",
                    "expected_fields", "fields_required", "must_include", "deliverables",
                    "output_elements", "required_items", "output_contract", "contract",
                    "output_schema", "result_schema", "schema")
    name_keys = ("name", "field", "key", "id", "section", "column", "label", "title")
    skip_words = {"string", "object", "array", "list", "bool", "boolean", "number", "integer",
                  "int", "float", "null", "true", "false", "required", "optional", "must",
                  "include", "includes", "should", "and", "or", "the", "with", "fields", "field",
                  "output", "json", "format", "markdown", "file", "report", "description", "type",
                  "types", "text", "value", "values"}

    def is_cjk_name(tok):
        return bool(re.fullmatch(r"[\u4e00-\u9fff]{2,10}", tok)) and alias_ok(tok)

    def add_text(s, direct=False):
        s = str(s).strip()
        if not s:
            return
        ticks = re.findall(r"`([^`]+)`", s)
        if ticks:
            for tok in ticks:
                tok = tok.strip()
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", tok) or is_cjk_name(tok):
                    add(tok)
            return
        if direct:
            head = re.split(r"[:(（\[]", s, 1)[0].strip().strip("`").strip()
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head) and head.lower() not in skip_words:
                add(head)
                return
            if is_cjk_name(head):
                add(head)
                return
        before = len(names)
        for part in re.split(r"[,;\n\u3001\uff0c]+", s):
            t = part.strip().strip("`").strip().lstrip("*-\u2022").strip()
            if not t:
                continue
            head = re.split(r"[:(（\[]", t, 1)[0].strip().strip("`").strip()
            head = re.sub(r"^(?:and|or|with|plus)\s+", "", head, flags=re.I)
            head = re.sub(r"^(?:以及|和|及|与)\s*", "", head)
            if not head:
                continue
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", head):
                if head.lower() not in skip_words and known_key(head):
                    add(head)
            elif 2 <= len(head) <= 6 and is_cjk_name(head):
                add(head)
        if len(names) == before:
            for tok in re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", s):
                if tok.lower() not in skip_words and known_key(tok):
                    add(tok)
            for chunk in re.findall(r"[\u4e00-\u9fff]+", s):
                if 2 <= len(chunk) <= 6 and is_cjk_name(chunk):
                    add(chunk)

    def walk_list(lst, depth):
        for x in lst[:100]:
            if isinstance(x, str):
                add_text(x, direct=True)
            elif isinstance(x, dict):
                nm = _first(x, name_keys)
                if isinstance(nm, str) and nm.strip():
                    add(nm)
                else:
                    for kk in x.keys():
                        add(kk)
                for kk, vv in x.items():
                    if str(kk).lower() in wrapper_keys or str(kk).lower() == "properties":
                        walk(vv, depth + 1)
            else:
                walk(x, depth + 1)

    def walk(obj, depth=0):
        if depth > 6:
            return
        if isinstance(obj, dict):
            for k, v in obj.items():
                kl = str(k).lower()
                if kl in wrapper_keys or kl == "properties":
                    if isinstance(v, list):
                        walk_list(v, depth)
                    elif isinstance(v, dict):
                        inner = {str(x).lower() for x in v.keys()}
                        if inner & set(wrapper_keys) or "properties" in inner:
                            walk(v, depth + 1)
                        else:
                            nested_wrappers = set(wrapper_keys) - {"properties", "required"}
                            for kk, vv in v.items():
                                add(kk)
                                if isinstance(vv, dict) and ({str(x).lower() for x in vv.keys()} & nested_wrappers):
                                    walk(vv, depth + 1)
                    elif isinstance(v, str):
                        add_text(v, direct=False)
                        if not names:
                            for tok in re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", v):
                                add(tok)
                elif kl == "required" and isinstance(v, list):
                    walk_list(v, depth)
                elif isinstance(v, (dict, list)):
                    walk(v, depth + 1)
        elif isinstance(obj, list):
            walk_list(obj, depth + 1)
        elif isinstance(obj, str):
            add_text(obj, direct=False)
            if not names:
                for tok in re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", obj):
                    add(tok)

    walk(contract)
    if not names and isinstance(contract, dict):
        skip = {"format", "version", "schema", "description", "notes", "note", "language", "type",
                "required_output", "required_output_format", "style", "tone", "audience",
                "deadline", "grading", "rubric", "constraints", "tips", "instructions",
                "deliverable", "deliverables", "task", "question"}
        for k in contract.keys():
            ks = str(k).strip()
            if ks in skip:
                continue
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", ks) or is_cjk_name(ks):
                add(k)
    return names


_PREMISE_KEYS = {"data", "dataset", "compute", "gpu", "experimental", "experiment", "time",
                 "personnel", "team", "other", "数据", "算力", "实验", "时间", "人员", "其他"}


def _to_items(raw, what, issues, dict_category=False):
    if isinstance(raw, dict):
        items = []
        for k, v in raw.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("id", k)
                if dict_category and str(k).lower() in _PREMISE_KEYS and "category" not in d:
                    d["category"] = str(k)
                items.append(d)
            else:
                item = {"id": k, "text": _txt(v) if not isinstance(v, (dict, list)) else _deep_text(v)}
                if dict_category and str(k).lower() in _PREMISE_KEYS:
                    item["category"] = str(k)
                    item["id"] = "P_" + str(k)
                items.append(item)
        issues.append(_issue(what.upper() + "_OBJECT_FORMAT", "%s 以对象映射给出，已按输入顺序转为列表。" % what, []))
        return items
    if isinstance(raw, list):
        return raw
    issues.append(_issue(what.upper() + "_NOT_LIST", "%s 字段类型为 %s，应为列表；已按空列表处理。" % (what, type(raw).__name__), []))
    return []


def _split_protocol_entries(entries):
    inc, exc = [], []
    for entry in entries:
        if isinstance(entry, str):
            s = entry.strip()
            if not s:
                continue
            low = s.lower()
            if low.startswith(("exclude", "exclusion", "排除", "剔除")):
                t = re.sub(r"^(?:exclude|exclusion|排除|剔除)\s*(?:criteria|标准|条件)?\s*[:：]?\s*", "", s, flags=re.I)
                if t:
                    exc.append(t)
            elif low.startswith(("include", "inclusion", "纳入")):
                t = re.sub(r"^(?:include|inclusion|纳入)\s*(?:criteria|标准|条件)?\s*[:：]?\s*", "", s, flags=re.I)
                if t:
                    inc.append(t)
            else:
                inc.append(s)
        elif isinstance(entry, dict):
            kind = _txt(_first(entry, ("type", "kind", "action", "rule", "category", "类型"))).lower()
            text = _txt(_first(entry, ("criterion", "text", "rule", "term", "condition", "value", "标准")))
            if not text:
                continue
            if any(w in kind for w in ("exclud", "排除", "剔除")) or entry.get("exclude") is True:
                exc.append(text)
            else:
                inc.append(text)
    return inc, exc


def normalize_case(raw, material_scan=None, pre_issues=None):
    if not isinstance(raw, dict):
        raise InputError("case JSON root must be an object with proposal/sources fields; got " + type(raw).__name__)
    issues = []
    if pre_issues is None and isinstance(raw.get("_pre_issues"), list):
        pre_issues = raw.get("_pre_issues")
    if material_scan is None and isinstance(raw.get("_material_scan"), list):
        material_scan = raw.get("_material_scan")
    for item in (pre_issues or []):
        if isinstance(item, dict) and item.get("code"):
            issues.append({"code": str(item.get("code")), "detail": str(item.get("detail", "")),
                           "refs": [str(r) for r in (item.get("refs") or [])]})
    mapping = {}

    ckey, cval = _pick(raw, ("case_id", "caseId", "id", "slug", "task_id"))
    case_id = _txt(cval)
    if ckey:
        mapping["case_id"] = ckey
    if not case_id:
        issues.append(_issue("MISSING_CASE_ID", "输入缺少 case_id；结果中 case_id 留空并列入不确定性。", []))
    task_text = _txt(_first(raw, ("task", "task_description", "instruction", "brief", "background")))

    pkey, p_raw = _pick(raw, ("proposal", "research_proposal", "idea", "topic", "study", "研究设想", "选题", "submission"))
    p = {}
    if pkey:
        mapping["proposal"] = pkey
    if isinstance(p_raw, str):
        p = {"text": p_raw}
    elif isinstance(p_raw, dict):
        p = dict(p_raw)
        inner = p.get("proposal")
        if isinstance(inner, (dict, str)) and "text" not in p and "question" not in p:
            p = dict(inner) if isinstance(inner, dict) else {"text": _txt(inner)}
    q_src = p if p else raw
    _, question_val = _pick(q_src, ("question", "research_question", "研究问题"))
    question_txt = _txt(question_val)
    text_parts = []
    for k in ("question", "research_question", "研究问题", "text", "statement", "description",
              "summary", "background", "title", "topic"):
        if k in q_src:
            val = _txt(q_src.get(k))
            if val and val not in text_parts:
                text_parts.append(val)
    if not p:
        for k in ("question", "research_question", "研究问题", "text", "statement", "title", "summary"):
            if k in raw:
                val = _txt(raw.get(k))
                if val and val not in text_parts:
                    text_parts.append(val)
    proposal_text = "\n".join(text_parts)
    if not proposal_text and not p:
        issues.append(_issue("MISSING_PROPOSAL", "未找到研究设想或研究问题字段；问题拆解与创新性判断将标为无法确定。", []))

    boundary_raw = None
    for bk in ("boundaries", "boundary", "scope_boundary", "boundary_statements", "claim_boundary",
               "bounded_scope", "bounded_claims", "scope_limits", "not_claiming", "non_claims",
               "non_claim", "not_claimed", "caveats", "boundary_conditions",
               "边界", "边界声明", "不声称"):
        for container in (q_src, p, raw):
            if bk in container and container[bk] not in (None, ""):
                boundary_raw = container[bk]
                break
        if boundary_raw is not None:
            break
    boundaries = []
    if isinstance(boundary_raw, str):
        if boundary_raw.strip():
            boundaries.append(boundary_raw.strip())
    elif isinstance(boundary_raw, list):
        for x in boundary_raw:
            t = _txt(x) if not isinstance(x, (dict, list)) else _deep_text(x)
            if t:
                boundaries.append(t)
    elif isinstance(boundary_raw, dict):
        for k, v in boundary_raw.items():
            t = _txt(v) if not isinstance(v, (dict, list)) else _deep_text(v)
            if t:
                boundaries.append(t)
    if boundaries:
        mapping["proposal_boundaries"] = "boundaries"

    comp_src = p.get("components") if isinstance(p.get("components"), dict) else {}
    comp_keys = {
        "object": ("object", "research_object", "object_of_study", "study_object", "target", "subject",
                   "population", "domain", "application", "研究对象", "对象"),
        "variables": ("variables", "key_variables", "metrics", "variables_of_interest", "outcomes",
                      "outcome_variables", "measures", "indicators", "outcome", "primary_outcome",
                      "endpoints", "evaluation_metrics", "target_metrics", "dependent_variable",
                      "变量", "关键变量", "指标", "评价指标"),
        "baseline": ("baseline", "baselines", "baseline_method", "baseline_model", "baseline_system",
                     "comparator", "comparison_baseline", "comparison_group", "control_group", "controls",
                     "control", "reference", "comparison", "基线", "比较基线", "对比基线", "对照"),
        "expected": ("expected", "expected_outcome", "expectation", "hypothesis", "research_hypothesis",
                     "expected_result", "expected_finding", "expected_effect", "prediction",
                     "预期", "预期结论", "预期结果", "预期效果"),
        "falsification": ("falsification", "falsification_condition", "falsification_criteria",
                          "falsification_criterion", "falsification_test", "falsifier",
                          "refutation", "refutation_condition", "refutation_criteria",
                          "disconfirm", "disconfirming_evidence", "可证伪条件", "证伪条件", "证伪标准"),
    }
    components = {}
    for name, keys in comp_keys.items():
        val = ""
        for container in (comp_src, p, raw):
            if not isinstance(container, dict):
                continue
            _, hit = _pick(container, keys)
            if _txt(hit):
                val = _txt(hit)
                break
        components[name] = val

    c_key, c_raw = _pick(p, ("claims", "claims_list", "claim_list", "novelty_claims", "innovation_claims",
                            "innovation_points", "novelty_statements", "innovations", "contributions",
                            "proposed_contributions", "claimed_contributions", "创新点", "创新陈述", "贡献"))
    if c_raw is None:
        c_key, c_raw = _pick(raw, ("claims", "claims_list", "claim_list", "novelty_claims", "innovation_claims",
                                   "innovation_points", "novelty_statements", "innovations", "contributions",
                                   "proposed_contributions", "claimed_contributions", "创新点", "创新陈述"))
    if c_key:
        mapping["claims"] = c_key
    c_items = _to_items([] if c_raw is None else c_raw, "claims", issues)
    claims = []
    seen = set()
    for idx, c in enumerate(c_items):
        cl = _norm_claim(c, idx, issues)
        if cl is None:
            continue
        if cl["id"] in seen:
            new_id = "%s_%d" % (cl["id"], idx + 1)
            issues.append(_issue("DUPLICATE_CLAIM_ID", "创新陈述 id 重复：%s，已改名为 %s。" % (cl["id"], new_id), [cl["id"]]))
            cl["id"] = new_id
        seen.add(cl["id"])
        claims.append(cl)

    feas_obj = _first(p, ("feasibility", "可行性"))
    if feas_obj is None:
        feas_obj = _first(raw, ("feasibility", "可行性"))
    pr_key, prem_raw = _pick(p, ("premises", "feasibility_premises", "feasibility_constraints",
                                "feasibility_requirements", "feasibility_conditions", "resource_constraints",
                                "requirements", "resources", "resource_requirements", "prerequisites",
                                "constraints", "constraints_list", "conditions", "conditions_list",
                                "assumptions", "assumptions_list", "limits", "前提", "约束条件", "约束"))
    if prem_raw is None and isinstance(feas_obj, dict):
        pr_key, prem_raw = _pick(feas_obj, ("premises", "constraints", "conditions", "assumptions", "items",
                                          "requirements", "resources", "resource_requirements", "前提"))
    if prem_raw is None:
        pr_key, prem_raw = _pick(raw, ("premises", "feasibility_premises", "feasibility_constraints",
                                      "feasibility_requirements", "constraints", "constraints_list",
                                      "assumptions", "assumptions_list", "requirements", "resources",
                                      "resource_requirements", "feasibility_conditions", "prerequisites",
                                      "前提", "约束条件"))
    if pr_key:
        mapping["premises"] = pr_key
    pr_items = _to_items([] if prem_raw is None else prem_raw, "premises", issues, dict_category=True)
    premises = []
    seen_p = set()
    for idx, x in enumerate(pr_items):
        pm = _norm_premise(x, idx, issues)
        if pm is None:
            continue
        if pm["id"] in seen_p:
            new_id = "%s_%d" % (pm["id"], idx + 1)
            issues.append(_issue("DUPLICATE_PREMISE_ID", "前提 id 重复：%s，已改名为 %s。" % (pm["id"], new_id), [pm["id"]]))
            pm["id"] = new_id
        seen_p.add(pm["id"])
        premises.append(pm)

    s_key, src_raw = _pick(raw, ("sources", "sources_list", "source_documents", "papers", "literature",
                                  "studies", "articles", "documents", "references", "bibliography",
                                  "evidence_base", "evidence_sources", "corpus", "source_corpus",
                                  "文献", "资料"))
    records_raw = None
    for rk in ("records", "evidence_records", "evidence", "records_list", "record_list", "evidence_list",
               "evidence_table", "evidence_items", "quotes", "snippets", "extracted_evidence"):
        if isinstance(raw.get(rk), (list, dict)):
            records_raw = raw.get(rk)
            break
    if src_raw is None:
        s_key, src_raw = _pick(raw, ("records", "items", "entries"))
        records_raw = None
    if src_raw is None:
        raise InputError("no sources found: expected a list/dict under sources, records, papers, literature or documents")
    if s_key:
        mapping["sources"] = s_key
    if not isinstance(src_raw, (list, dict)):
        raise InputError("sources must be a list or object; got %s" % type(src_raw).__name__)
    if isinstance(src_raw, dict):
        s_items = []
        for k, v in src_raw.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("id", k)
                s_items.append(d)
            else:
                s_items.append({"id": k, "text": _txt(v)})
    else:
        s_items = list(src_raw)
    sources = []
    seen_s = set()
    for idx, item in enumerate(s_items):
        s = _norm_source(item, idx, issues)
        if s["id"] in seen_s:
            new_id = "%s_%d" % (s["id"], idx + 1)
            issues.append(_issue("DUPLICATE_SOURCE_ID", "来源 id 重复：%s，已改名为 %s。" % (s["id"], new_id), [s["id"]]))
            s["id"] = new_id
        seen_s.add(s["id"])
        sources.append(s)

    orphan = []
    records_count = 0
    if records_raw:
        if isinstance(records_raw, dict):
            rec_items = []
            for k, v in records_raw.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("id", k)
                    rec_items.append(d)
                else:
                    rec_items.append({"id": k, "text": _txt(v)})
        else:
            rec_items = list(records_raw)
        by_id = {s["id"]: s for s in sources}
        by_id_fold = {s["id"].casefold(): s for s in sources}
        for idx, rec in enumerate(rec_items):
            r = _norm_ref(rec)
            if r is None:
                issues.append(_issue("RECORD_BAD_ENTRY", "第 %d 条 record 无法解析，已跳过。" % (idx + 1), ["index:%d" % idx]))
                continue
            rid = _txt(_first(rec, ("id", "record_id", "evidence_id", "key"))) if isinstance(rec, dict) else ""
            if rid:
                r["id"] = rid
            else:
                r["id"] = "R%02d" % (idx + 1)
            explicit_verbatim = rec.get("verbatim") if isinstance(rec, dict) else None
            r["verbatim"] = explicit_verbatim if isinstance(explicit_verbatim, bool) else True
            records_count += 1
            target = by_id.get(r["source"]) or by_id_fold.get(r["source"].casefold())
            if target is not None:
                target["passages"].append(r)
            else:
                orphan.append(dict(r, ref_kind="record"))
    if records_count == 0:
        records_count = sum(len(s["passages"]) for s in sources)

    sc_key, scope_raw = _pick(raw, ("scope", "retrieval", "search_scope", "protocol", "review_scope",
                                    "search_protocol", "screening_protocol", "retrieval_protocol",
                                    "search_strategy", "search", "检索范围", "检索协议", "筛选方案"))
    protocol_text = ""
    list_inc, list_exc = [], []
    if isinstance(scope_raw, str):
        protocol_text = scope_raw.strip()
        scope_raw = {}
    elif isinstance(scope_raw, list):
        list_inc, list_exc = _split_protocol_entries(scope_raw)
        scope_raw = {}
    if not isinstance(scope_raw, dict):
        if scope_raw is not None:
            issues.append(_issue("SCOPE_NOT_OBJECT", "scope 字段不是对象，已忽略其内容。", []))
        scope_raw = {}
    if sc_key:
        mapping["scope"] = sc_key
    layers = [scope_raw]
    for nk in ("screening", "criteria", "eligibility", "rules", "protocol_detail"):
        nv = scope_raw.get(nk)
        if isinstance(nv, dict):
            layers.append(nv)
        elif isinstance(nv, list):
            add_inc, add_exc = _split_protocol_entries(nv)
            list_inc.extend(add_inc)
            list_exc.extend(add_exc)
    if not protocol_text:
        for k in ("protocol_status", "protocol_note", "status", "review_status", "registration", "prisma"):
            val = scope_raw.get(k)
            if isinstance(val, str) and val.strip():
                protocol_text = val.strip()
                break
    inc_raw = exc_raw = None
    for layer in layers:
        if inc_raw is None:
            _, inc_raw = _pick(layer, ("include_keywords", "inclusion", "include", "inclusion_criteria",
                                       "includes", "keywords", "include_terms", "inclusion_keywords",
                                       "must_include", "纳入关键词", "纳入标准", "核心关键词"))
        if exc_raw is None:
            _, exc_raw = _pick(layer, ("exclude_keywords", "exclusion", "exclude", "exclusion_criteria",
                                       "excludes", "exclude_terms", "exclusion_keywords",
                                       "must_exclude", "排除关键词", "排除标准", "剔除标准"))
    if isinstance(inc_raw, dict) and exc_raw is None:
        _d = inc_raw
        _exc = _first(_d, ("exclude_keywords", "exclusion", "exclude", "excludes", "exclude_terms",
                           "排除关键词", "排除标准", "排除"))
        _inc = _first(_d, ("include_keywords", "inclusion", "include", "includes", "include_terms",
                           "纳入关键词", "纳入标准", "纳入"))
        if _exc is not None:
            exc_raw = _exc
        if _inc is not None:
            inc_raw = _inc
    if inc_raw is None and list_inc:
        inc_raw = list_inc
    if exc_raw is None and list_exc:
        exc_raw = list_exc
    if inc_raw is None:
        inc_raw = _first(raw, ("inclusion_criteria", "include_criteria"))
    if exc_raw is None:
        exc_raw = _first(raw, ("exclusion_criteria", "exclude_criteria"))
    if isinstance(inc_raw, dict):
        _d = inc_raw
        _exc = _first(_d, ("exclude_keywords", "exclusion", "exclude", "excludes", "exclude_terms",
                           "排除关键词", "排除标准", "排除"))
        _inc = _first(_d, ("include_keywords", "inclusion", "include", "includes", "include_terms",
                           "纳入关键词", "纳入标准", "纳入"))
        if _exc is not None and exc_raw is None:
            exc_raw = _exc
        if _inc is not None:
            inc_raw = _inc
    if isinstance(inc_raw, str) and exc_raw is None and ("排除" in inc_raw or "exclude" in inc_raw.lower()):
        pos_i, pos_e = [], []
        for line in re.split(r"[\n;；]+", inc_raw):
            s = line.strip()
            if not s:
                continue
            if s.lower().startswith(("exclude", "exclusion", "排除", "剔除")):
                t = re.sub(r"^(?:exclude|exclusion|排除|剔除)\s*(?:criteria|标准|条件)?\s*[:：]?\s*", "", s, flags=re.I)
                if t:
                    pos_e.append(t)
            else:
                t = re.sub(r"^(?:include|inclusion|纳入)\s*(?:criteria|标准|条件)?\s*[:：]?\s*", "", s, flags=re.I)
                if t:
                    pos_i.append(t)
        if pos_i or pos_e:
            inc_raw, exc_raw = pos_i, pos_e
    for nm in ("inc_raw", "exc_raw"):
        v = inc_raw if nm == "inc_raw" else exc_raw
        if isinstance(v, str) and re.search(r"[\n;；]", v):
            v = [x.strip() for x in re.split(r"[\n;；]+", v) if x.strip()]
            if nm == "inc_raw":
                inc_raw = v
            else:
                exc_raw = v

    def _scope_val(keys):
        for layer in layers:
            _, v = _pick(layer, keys)
            if v not in (None, "", []):
                return v
        return None

    queries_raw = _scope_val(("queries", "search_queries", "query", "search_strings", "search_terms", "检索式", "检索词"))
    databases_raw = _scope_val(("databases", "database", "sources_searched", "source_types", "search_engines", "数据库", "检索库"))
    language_raw = _scope_val(("language", "languages", "语言"))
    protocol_status = _scope_val(("protocol_status", "review_status", "registration", "prisma", "status", "协议状态"))
    date_range = _txt(_scope_val(("date_range", "years", "time_window", "year_range", "published",
                                  "year_filter", "date_filter", "publication_years", "时间范围")))
    scope = {
        "include_keywords": _keywords(inc_raw),
        "exclude_keywords": _keywords(exc_raw),
        "date_range": date_range,
        "inclusion_raw": inc_raw if isinstance(inc_raw, (str, list)) else _txt(inc_raw),
        "exclusion_raw": exc_raw if isinstance(exc_raw, (str, list)) else _txt(exc_raw),
        "queries": _str_list(queries_raw),
        "databases": _keywords(databases_raw),
        "language": _txt(language_raw),
        "protocol_status": _txt(protocol_status) or ("reported" if protocol_text else ""),
        "protocol_note": protocol_text,
    }

    cont_key, contract_raw = _pick(raw, ("output_contract", "outputContract", "contract"))
    if cont_key:
        mapping["output_contract"] = cont_key
    contract = {
        "present": cont_key is not None,
        "raw": contract_raw,
        "required_fields": extract_required_fields(contract_raw),
    }
    return {
        "case_id": case_id,
        "task": task_text,
        "proposal": {
            "title": _txt(_first(p, ("title", "name", "topic"))),
            "question": question_txt,
            "text": proposal_text,
            "components": components,
            "boundaries": boundaries,
        },
        "claims": claims,
        "premises": premises,
        "sources": sources,
        "orphan_evidence": orphan,
        "records_total": records_count,
        "scope": scope,
        "contract": contract,
        "issues": issues,
        "mapping": mapping,
        "raw_top_keys": sorted(str(k) for k in raw.keys() if not str(k).startswith("_")),
        "material_scan": [dict(x) for x in (material_scan or []) if isinstance(x, dict)],
    }
