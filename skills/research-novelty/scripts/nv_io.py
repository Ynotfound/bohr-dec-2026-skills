"""Input discovery, extra-material ingestion and the zero-argument auto run.

Standard library only, offline, deterministic. Discovers the case JSON, task
brief and any extra material files under an input directory (text, markdown,
CSV/TSV tables, JSON/JSONL, best-effort PDF text), merges them into an
effective case, runs the audit pipeline and writes result.json plus report,
verification and the effective case. Failures still produce an honest
partial result.json with the full schema.
"""
import csv
import hashlib
import io
import json
import re
import zlib
from pathlib import Path

from nv_audit import audit
from nv_model import InputError, extract_required_fields, load_json, normalize_case
from nv_result import (
    build_fallback_result, build_result, validate_result_file, verify_result,
    write_json, write_text,
)

CASE_KEYS = ("sources", "papers", "literature", "records", "evidence_records", "proposal",
             "research_proposal", "claims", "novelty_claims", "output_contract")
SOURCE_KEYS = ("sources", "papers", "literature", "documents", "references", "evidence_base",
               "corpus", "studies", "articles", "bibliography", "source_documents")
RECORD_KEYS = ("records", "evidence_records", "evidence", "records_list", "evidence_table",
               "evidence_items", "quotes", "snippets", "extracted_evidence")
CLAIM_KEYS = ("claims", "novelty_claims", "innovations", "contributions", "novelty_claim",
              "proposed_contributions", "research_contributions")
PREMISE_KEYS = ("premises", "feasibility_premises", "constraints", "assumptions",
                "prerequisites", "requirements", "feasibility_conditions")
SCOPE_KEYS = ("scope", "search_protocol", "retrieval", "protocol", "search_scope",
              "screening_protocol", "review_scope", "search_strategy")
CONTRACT_KEYS = ("output_contract", "outputContract", "result_contract",
                 "deliverables_contract", "contract")
SKIP_FILES = {"task.md", "readme.md", "skill.md", "license.txt", "github_url.txt", "resources.yaml"}
TEXT_EXTS = {".txt", ".md", ".markdown", ".rst", ".tex", ".html", ".htm", ".csv", ".tsv",
             ".json", ".jsonl", ".yaml", ".yml", ".log", ".text"}
MATERIAL_EXTS = TEXT_EXTS | {".pdf"}
BINARY_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".zip", ".docx", ".pptx", ".xlsx", ".doc",
               ".ppt", ".xls", ".bmp", ".tif", ".tiff", ".mp3", ".mp4"}
MAX_BYTES = 4 * 1024 * 1024
FIELD_ALIASES = {
    "task": ("task", "objective", "goal", "problem", "research task", "任务", "研究任务"),
    "method": ("method", "approach", "methodology", "方法", "算法"),
    "data": ("data", "dataset", "data source", "corpus", "数据", "数据集"),
    "evaluation": ("evaluation", "metric", "evaluation metric", "benchmark", "评价", "评价方式", "指标"),
    "conclusion": ("conclusion", "finding", "result", "结论", "主要结论"),
}


def _rel(path, root):
    try:
        return path.relative_to(root).as_posix()
    except Exception:
        return path.name


def _read_text(path):
    data = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "gb18030"):
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


def _norm_space(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _hash_text(text):
    return hashlib.sha1(_norm_space(text).lower().encode("utf-8")).hexdigest()


def _source_text_of(item):
    if isinstance(item, str):
        return item
    if not isinstance(item, dict):
        return ""
    parts = []
    keys = ("text", "abstract", "content", "full_text", "fulltext", "fullText", "body",
            "body_text", "bodyText", "excerpt", "summary", "snippet", "paper_text",
            "extracted_text", "abstract_text", "plain_text", "ocr_text", "content_text",
            "document_text", "article_text", "markdown", "md", "正文", "摘要")
    for k in keys:
        v = item.get(k)
        if isinstance(v, str) and v.strip() and v.strip() not in parts:
            parts.append(v.strip())
        elif isinstance(v, (list, dict)):
            t = _deep_join(v)
            if t and t not in parts:
                parts.append(t)
    return "\n".join(parts)


def _deep_join(value, depth=0):
    if depth > 3:
        return ""
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            t = v if isinstance(v, str) else _deep_join(v, depth + 1)
            if t and str(t).strip():
                out.append(str(t).strip())
        return "；".join(out)
    if isinstance(value, list):
        return "，".join(t for t in (_deep_join(v, depth + 1) if isinstance(v, (list, dict)) else str(v) for v in value) if t and t.strip())
    return str(value).strip() if value is not None else ""


def _year_of(text):
    m = re.search(r"(?:19|20)\d{2}", str(text or ""))
    return m.group(0) if m else ""


def _dims_from_text(text):
    fields = {}
    for line in str(text or "").splitlines()[:160]:
        m = re.match(r"^\s*[-*•]?\s*([^:：]{1,24})\s*[:：]\s*(.+?)\s*$", line)
        if not m:
            continue
        key = m.group(1).strip().lower()
        val = m.group(2).strip()
        if not val:
            continue
        for canon, aliases in FIELD_ALIASES.items():
            if canon in fields:
                continue
            if any(key == a or key.startswith(a + " ") or key.startswith(a + "_") for a in aliases):
                fields[canon] = val
                break
    return fields


def _source_from_text(text, rel, sid):
    lines = [ln.strip() for ln in str(text or "").splitlines() if ln.strip()]
    title = ""
    for ln in lines[:6]:
        if ln.startswith("#"):
            title = ln.lstrip("#").strip()
            break
    if not title and lines:
        title = lines[0][:100]
    return {"id": sid, "title": title[:200], "year": _year_of(" ".join(lines[:8]) + " " + rel),
            "text": text[:400000], "fields": _dims_from_text(text), "origin": rel}


def _meaningful_count(text):
    return sum(1 for ch in str(text or "") if ch.isalnum())


def _pdf_unescape(raw):
    out = bytearray()
    i, n = 0, len(raw)
    mapping = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12,
               ord("("): 40, ord(")"): 41, ord("\\"): 92}
    while i < n:
        c = raw[i]
        if c == 0x5c and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in mapping:
                out.append(mapping[nxt]); i += 2; continue
            if 48 <= nxt <= 55:
                j = i + 1; digits = b""
                while j < n and len(digits) < 3 and 48 <= raw[j] <= 55:
                    digits += bytes([raw[j]]); j += 1
                out.append(int(digits, 8) & 0xFF); i = j; continue
            if nxt in (10, 13):
                i += 2
                if nxt == 13 and i < n and raw[i] == 10:
                    i += 1
                continue
            out.append(nxt); i += 2; continue
        out.append(c); i += 1
    return bytes(out)


def _decode_text_bytes(b):
    if b.startswith(b"\xfe\xff"):
        return b[2:].decode("utf-16-be", errors="ignore")
    if len(b) >= 4 and len(b) % 2 == 0 and b.count(b"\x00") >= len(b) // 3:
        return b.decode("utf-16-be", errors="ignore")
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("latin-1", errors="ignore")


def _hex_text(hex_bytes):
    clean = re.sub(rb"[^0-9A-Fa-f]", b"", hex_bytes)
    if len(clean) % 2:
        clean += b"0"
    try:
        return _decode_text_bytes(bytes.fromhex(clean.decode("ascii")))
    except Exception:
        return ""


def _pdf_array_text(arr):
    out = []
    k, n = 0, len(arr)
    while k < n:
        ch = arr[k:k + 1]
        if ch == b"(":
            e = k + 1; d = 1
            while e < n and d:
                if arr[e:e + 1] == b"\\":
                    e += 2; continue
                if arr[e:e + 1] == b"(":
                    d += 1
                elif arr[e:e + 1] == b")":
                    d -= 1
                e += 1
            out.append(_decode_text_bytes(_pdf_unescape(arr[k + 1:e - 1])))
            k = e; continue
        if ch == b"<":
            e = arr.find(b">", k)
            if e < 0:
                break
            out.append(_hex_text(arr[k + 1:e]))
            k = e + 1; continue
        mnum = re.match(rb"-?\d+(?:\.\d+)?", arr[k:])
        if mnum:
            try:
                if float(mnum.group(0)) < -120:
                    out.append(" ")
            except Exception:
                pass
            k += mnum.end(); continue
        k += 1
    return "".join(out)


def _pdf_stream_text(blob):
    parts = []
    for m in re.finditer(rb"BT(.*?)ET", blob, re.S):
        s = m.group(1)
        i, n = 0, len(s)
        buf = []
        while i < n:
            c = s[i:i + 1]
            if c == b"(":
                j = i + 1; depth = 1
                while j < n and depth:
                    if s[j:j + 1] == b"\\":
                        j += 2; continue
                    if s[j:j + 1] == b"(":
                        depth += 1
                    elif s[j:j + 1] == b")":
                        depth -= 1
                    j += 1
                lit = s[i + 1:j - 1] if j <= n else s[i + 1:]
                buf.append(_decode_text_bytes(_pdf_unescape(lit)))
                i = j; continue
            if c == b"<" and s[i:i + 2] != b"<<":
                j = s.find(b">", i)
                if j < 0:
                    break
                buf.append(_hex_text(s[i + 1:j]))
                i = j + 1; continue
            if c == b"[":
                j = i + 1; depth = 1
                while j < n and depth:
                    ch = s[j:j + 1]
                    if ch == b"\\":
                        j += 2; continue
                    if ch == b"[":
                        depth += 1
                    elif ch == b"]":
                        depth -= 1
                    j += 1
                buf.append(_pdf_array_text(s[i + 1:j - 1]))
                i = j; continue
            if c in (b"T", b"'", b'"'):
                op = s[i:i + 2]
                if op in (b"T*", b"Td", b"TD", b"Tm", b"Tj", b"TJ", b"'", b'"'):
                    buf.append("\n")
            i += 1
        text = "".join(buf)
        if text.strip():
            parts.append(text)
    return "\n".join(parts)


def _extract_pdf(data, path=None):
    text = ""
    if data[:4] == b"%PDF":
        chunks = []
        try:
            for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
                raw = m.group(1).rstrip(b"\r\n")
                try:
                    blob = zlib.decompress(raw)
                except Exception:
                    blob = raw
                t = _pdf_stream_text(blob)
                if t.strip():
                    chunks.append(t)
        except Exception:
            chunks = []
        text = "\n".join(chunks)
    return text


def pdf_text(data, path=None):
    """Best-effort deterministic PDF text extraction (stdlib only)."""
    try:
        return _extract_pdf(bytes(data or b""), path)
    except Exception:
        return ""


def _next_mid(state):
    while True:
        state["n"] += 1
        mid = "M%02d" % state["n"]
        if mid not in state["used"]:
            state["used"].add(mid)
            return mid


def _item_list(value):
    if isinstance(value, list):
        return [dict(x) if isinstance(x, dict) else x for x in value]
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if isinstance(v, dict):
                d = dict(v); d.setdefault("id", str(k)); out.append(d)
            else:
                out.append({"id": str(k), "text": _deep_join(v)})
        return out
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _source_items(value):
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if isinstance(v, dict):
                d = dict(v); d.setdefault("id", str(k)); out.append(d)
            elif isinstance(v, str):
                d = {"id": str(k)}
                if str(k).lower().startswith("http"):
                    d["title"] = str(k)[:120]; d["text"] = v
                else:
                    d["text"] = v; d["title"] = str(k)
                out.append(d)
        return out
    if isinstance(value, list):
        out = []
        for x in value:
            if isinstance(x, dict):
                out.append(dict(x))
            elif isinstance(x, str) and x.strip():
                out.append({"text": x.strip(), "title": x.strip().splitlines()[0][:100]})
        return out
    if isinstance(value, str) and value.strip():
        return [{"text": value.strip(), "title": value.strip().splitlines()[0][:100]}]
    return []


def _record_items(value):
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            if isinstance(v, dict):
                d = dict(v); d.setdefault("id", str(k)); out.append(d)
        return out
    if isinstance(value, list):
        return [dict(x) for x in value if isinstance(x, dict)]
    return []


def _premise_items(value):
    if isinstance(value, dict):
        out = []
        for k, v in value.items():
            id_like = bool(re.fullmatch(r"[A-Za-z]{1,2}\d+", str(k)))
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("id", str(k))
                if not id_like:
                    d.setdefault("category", str(k))
                out.append(d)
            elif isinstance(v, str) and v.strip():
                d = {"id": str(k) if id_like else "P_" + str(k), "text": v.strip()}
                if not id_like:
                    d["category"] = str(k)
                out.append(d)
        return out
    if isinstance(value, list):
        return [dict(x) if isinstance(x, dict) else x for x in value]
    return []


def _json_bundle(obj, rel, counter):
    if isinstance(obj, list):
        out = {"sources": [], "records": [], "claims": [], "premises": []}
        for item in obj:
            if isinstance(item, str) and item.strip():
                out["sources"].append({"title": item.strip().splitlines()[0][:100], "text": item.strip()})
            elif isinstance(item, dict):
                keys = set(item.keys())
                if any(k in keys for k in ("quote", "exact_quote", "verbatim_quote", "quote_text", "evidence_quote")) and any(k in keys for k in ("source", "source_id", "paper", "paper_id", "doc", "doc_id", "ref")):
                    out["records"].append(dict(item))
                elif any(k in keys for k in ("claim", "claim_text", "statement")) and any(k in keys for k in ("novelty_type", "innovation_type", "type", "refs", "evidence", "supports")):
                    out["claims"].append(dict(item))
                else:
                    out["sources"].append(dict(item))
        return out if any(out.values()) else {"skipped": "json 列表未含可识别的来源/记录"}
    if not isinstance(obj, dict):
        return {"skipped": "json 根类型为 %s，未解析" % type(obj).__name__}
    bundle = {"sources": [], "records": [], "claims": [], "premises": [],
              "scope": None, "output_contract": None}
    src_l = {k.lower() for k in SOURCE_KEYS}
    rec_l = {k.lower() for k in RECORD_KEYS}
    clm_l = {k.lower() for k in CLAIM_KEYS}
    pre_l = {k.lower() for k in PREMISE_KEYS}
    scp_l = {k.lower() for k in SCOPE_KEYS}
    con_l = {k.lower() for k in CONTRACT_KEYS}
    for k, v in obj.items():
        kl = str(k).lower()
        if kl in src_l and isinstance(v, (list, dict, str)):
            bundle["sources"].extend(_source_items(v))
        elif kl in rec_l and isinstance(v, (list, dict)):
            bundle["records"].extend(_record_items(v))
        elif kl in clm_l and isinstance(v, (list, dict, str)):
            bundle["claims"].extend(_item_list(v))
        elif kl in pre_l and isinstance(v, (list, dict)):
            bundle["premises"].extend(_premise_items(v))
        elif kl in scp_l and isinstance(v, (dict, list, str)):
            if bundle["scope"] is None:
                bundle["scope"] = v
        elif kl in con_l and isinstance(v, (dict, list, str)):
            if bundle["output_contract"] is None:
                bundle["output_contract"] = v
    if not any(bundle[k] for k in ("sources", "records", "claims", "premises")) and bundle["scope"] is None and bundle["output_contract"] is None:
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                sub = _json_bundle(v, rel, counter)
                if sub.get("sources") or sub.get("records"):
                    return sub
        return {"skipped": "json 文件未含可识别的来源/记录/前提字段"}
    return bundle


def _parse_table(text, suffix):
    delim = "\t" if suffix == ".tsv" else ","
    lines = str(text or "").splitlines()
    first = lines[0] if lines else ""
    if suffix == ".csv" and first.count("\t") > first.count(","):
        delim = "\t"
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    return [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]


def _col_of(header, cands):
    for i, h in enumerate(header):
        if any(c == h or c in h for c in cands):
            return i
    return -1


def _table_bundle(rows, rel):
    if not rows:
        return {"skipped": "表格为空"}
    header = [re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", c.strip().lower()).strip("_") for c in rows[0]]
    data_rows = rows[1:]
    quote_col = _col_of(header, ("quote", "excerpt", "evidence_text", "verbatim", "snippet"))
    src_col = _col_of(header, ("source_id", "source", "paper_id", "paper", "doc_id", "doc", "ref"))
    if quote_col >= 0 and src_col >= 0:
        recs = []
        cols = {"locator": _col_of(header, ("locator", "section", "page", "locus", "location")),
                "field": _col_of(header, ("field", "metric", "dimension", "aspect")),
                "polarity": _col_of(header, ("polarity", "direction", "stance")),
                "note": _col_of(header, ("note", "reason", "comment"))}
        for idx, r in enumerate(data_rows):
            q = r[quote_col].strip() if quote_col < len(r) else ""
            if not q:
                continue
            rec = {"id": "MR%02d" % (idx + 1),
                   "source": r[src_col].strip() if src_col < len(r) else "",
                   "quote": q, "locator": "", "field": "", "verbatim": True}
            for key, ci in cols.items():
                if 0 <= ci < len(r) and r[ci].strip():
                    rec[key] = r[ci].strip()
            recs.append(rec)
        return {"records": recs, "note": "表格按证据记录解析（%d 行）" % len(recs)}
    id_col = _col_of(header, ("source_id", "paper_id", "id", "key"))
    title_col = _col_of(header, ("title", "name", "heading", "paper"))
    year_col = _col_of(header, ("year", "date", "published", "publication"))
    body_cols = [i for i, h in enumerate(header) if any(c in h for c in ("abstract", "text", "content", "summary", "description", "snippet", "notes"))]
    sources = []
    for idx, r in enumerate(data_rows):
        get = lambda i: (r[i].strip() if isinstance(i, int) and 0 <= i < len(r) else "")
        sid = get(id_col) or "MS%02d" % (idx + 1)
        title = get(title_col) or (r[0].strip()[:100] if r else sid)
        body_parts = [get(i) for i in body_cols if get(i)]
        if not body_parts:
            body_parts = [v for i, v in enumerate(r) if v and i not in (id_col, title_col)]
        fields = {}
        for i, h in enumerate(header):
            if i in (id_col, title_col, year_col) or i in body_cols or not h:
                continue
            val = get(i)
            if not val:
                continue
            canon = None
            for c, aliases in FIELD_ALIASES.items():
                if any(a == h or a in h for a in aliases):
                    canon = c; break
            fields[canon or h] = val
        sources.append({"id": sid, "title": title[:200], "year": get(year_col),
                        "text": ". ".join(body_parts), "fields": fields, "origin": rel})
    return {"sources": sources, "note": "表格按来源解析（%d 行）" % len(sources)}


def _html_to_text(text):
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", str(text or ""))
    text = re.sub(r"(?i)<(br|/p|/div|/h[1-6]|/li|/tr)[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'"), ("&nbsp;", " ")):
        text = text.replace(a, b)
    return re.sub(r"[ \t]+", " ", text)


def load_material(path, rel, state):
    suffix = path.suffix.lower()
    kind = suffix.lstrip(".") or "text"
    scan = {"file": rel, "kind": kind, "status": "skipped", "source_ids": [], "chars": 0, "note": ""}
    empty = {"bundle": {}, "scan": scan}
    try:
        size = path.stat().st_size
        if size == 0:
            scan["note"] = "空文件"
            return empty
        if size > MAX_BYTES:
            scan["status"] = "too_large"
            scan["note"] = "超过 4MB 上限未解析（%d 字节）" % size
            return empty
        if suffix == ".pdf":
            text = _extract_pdf(path.read_bytes(), str(path))
            if _meaningful_count(text) < 20:
                scan["status"] = "unreadable"
                scan["note"] = "PDF 文本提取为空（可能为扫描件或嵌入字体编码）；需 OCR 或人工读取，未纳入证据。"
                return empty
            sid = _next_mid(state)
            src = _source_from_text(text, rel, sid)
            scan.update(status="ingested", source_ids=[sid], chars=len(text),
                        note="PDF 文本提取（best-effort，公式/表格/断行需人工抽查）")
            return {"bundle": {"sources": [src], "records": []}, "scan": scan}
        if suffix in (".json", ".jsonl"):
            text = _read_text(path)
            if suffix == ".jsonl":
                items = []
                for line in text.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        items.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
                obj = items
            else:
                obj = json.loads(text)
            bundle = _json_bundle(obj, rel, state)
            if bundle.get("skipped"):
                scan["note"] = bundle["skipped"]
                return empty
            scan.update(status="merged", chars=len(text),
                        note="结构化材料：sources=%d records=%d claims=%d premises=%d" % (
                            len(bundle.get("sources", [])), len(bundle.get("records", [])),
                            len(bundle.get("claims", [])), len(bundle.get("premises", []))))
            scan["source_ids"] = [str(s.get("id", "")) for s in bundle.get("sources", []) if isinstance(s, dict)]
            return {"bundle": bundle, "scan": scan}
        if suffix in (".csv", ".tsv"):
            text = _read_text(path)
            bundle = _table_bundle(_parse_table(text, suffix), rel)
            if bundle.get("skipped"):
                scan["note"] = bundle["skipped"]
                return empty
            scan.update(status="merged", chars=len(text), note=bundle.get("note", "表格已解析"))
            scan["source_ids"] = [str(s.get("id", "")) for s in bundle.get("sources", []) if isinstance(s, dict)]
            if bundle.get("records"):
                scan["record_ids"] = [str(r.get("id", "")) for r in bundle["records"]]
            return {"bundle": bundle, "scan": scan}
        text = _read_text(path)
        if suffix in (".html", ".htm"):
            text = _html_to_text(text)
        if not text.strip():
            scan["note"] = "文本为空"
            return empty
        sid = _next_mid(state)
        src = _source_from_text(text, rel, sid)
        scan.update(status="ingested", source_ids=[sid], chars=len(text),
                    note="文本材料已作为来源纳入（标题/字段为启发式抽取，需按原文核对）")
        return {"bundle": {"sources": [src], "records": []}, "scan": scan}
    except Exception as exc:
        scan["status"] = "error"
        scan["note"] = "解析异常：%s" % type(exc).__name__
        return empty


def _norm_title(t):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(t or "").lower())


def _iter_files(input_dir):
    out = []
    try:
        for p in sorted(input_dir.rglob("*"), key=lambda x: _rel(x, input_dir)):
            if not p.is_file():
                continue
            rel = _rel(p, input_dir)
            parts = rel.split("/")
            if any(part.startswith(".") or part in ("__pycache__", "node_modules") for part in parts):
                continue
            out.append(p)
    except OSError:
        pass
    return out


def _extract_case_id(task_text):
    if not task_text:
        return ""
    m = re.search(r"(?i)case[_\s-]?id\s*[:：=]\s*[`\"' ]*([A-Za-z0-9][\w.-]{1,64})", task_text)
    if m:
        return m.group(1).strip("`\"' .")
    m = re.search(r"案例[^\n:：]{0,6}[:：]\s*[`\"' ]*([A-Za-z0-9][\w.-]{1,64})", task_text)
    if m:
        return m.group(1).strip("`\"' .")
    return ""


def _extract_task_contract(task_text):
    if not task_text:
        return None
    for m in re.finditer(r"```(?:json|JSON)?\s*(\{.*?\})\s*```", task_text, re.S):
        try:
            obj = json.loads(m.group(1))
        except Exception:
            continue
        if isinstance(obj, dict):
            for k in CONTRACT_KEYS:
                if k in obj and isinstance(obj[k], (dict, list, str)):
                    return obj[k]
            if any(k in obj for k in ("required_fields", "required", "fields", "sections")):
                return obj
    decoder = json.JSONDecoder()
    low = task_text.lower()
    for needle in ("output_contract", "required_fields", "输出契约"):
        start = 0
        while True:
            idx = low.find(needle.lower(), start)
            if idx < 0:
                break
            start = idx + 1
            brace = -1
            for ch in ("{", "["):
                pos = task_text.find(ch, idx)
                if pos >= 0 and (brace < 0 or pos < brace):
                    brace = pos
            if brace < 0 or brace - idx > 240:
                continue
            try:
                obj, end = decoder.raw_decode(task_text[brace:])
            except Exception:
                continue
            if isinstance(obj, dict):
                for k in CONTRACT_KEYS:
                    if k in obj and isinstance(obj[k], (dict, list, str)):
                        return obj[k]
                if any(k in obj for k in ("required_fields", "required", "fields", "sections")):
                    return obj
            elif isinstance(obj, list) and needle == "required_fields":
                return obj
    return None


def _raw_sources(raw):
    for k in SOURCE_KEYS:
        if k in raw and isinstance(raw[k], (list, dict)):
            v = raw[k]
            items = []
            if isinstance(v, dict):
                for kk, vv in v.items():
                    if isinstance(vv, dict):
                        d = dict(vv); d.setdefault("id", str(kk)); items.append(d)
                    elif isinstance(vv, str):
                        items.append({"id": str(kk), "title": str(kk), "text": vv})
            else:
                items = [x for x in v if isinstance(x, dict)]
            return k, items
    return None, []


def _find_attach_or_dup(raw_sources, new_sources, title, text, rel):
    nt = _norm_title(title)
    nr = _norm_title(Path(rel).stem)
    nbody = _norm_space(text).lower()
    for coll in (raw_sources, new_sources):
        for s in coll:
            if not isinstance(s, dict):
                continue
            et = _norm_title(s.get("title", ""))
            ebody = _norm_space(_source_text_of(s)).lower()
            if not ebody.strip():
                file_hit = False
                for k in ("file", "path", "filename", "source_file", "origin"):
                    sv = str(s.get(k, "") or "")
                    if sv and Path(sv).name == Path(rel).name:
                        file_hit = True
                if file_hit or (et and (et == nt or et == nr or (len(nt) >= 4 and (nt in et or et in nt)))):
                    return "attach", s
                continue
            if nbody and len(nbody) >= 60 and (nbody in ebody or ebody in nbody):
                return "dup", s
    return None, None


def _record_exists(raw, new_records, rec):
    def sig(r):
        return (_norm_space(str(r.get("source", r.get("source_id", "")) or "")).lower(),
                _norm_space(str(r.get("quote", r.get("exact_quote", r.get("quote_text", ""))) or "")).lower(),
                _norm_space(str(r.get("locator", "") or "")).lower())
    s = sig(rec)
    if not s[1]:
        return False
    existing = raw.get("records")
    pool = []
    if isinstance(existing, list):
        pool.extend([x for x in existing if isinstance(x, dict)])
    elif isinstance(existing, dict):
        pool.extend([x for x in existing.values() if isinstance(x, dict)])
    for r in pool + list(new_records):
        if sig(r) == s:
            return True
    return False


def _sources_container_append(effective, new_sources):
    key, cur = _raw_sources(effective)
    if key is None:
        effective["sources"] = list(new_sources)
    elif isinstance(effective.get(key), dict):
        d = effective[key]
        for s in new_sources:
            d[str(s.get("id", ""))] = s
    else:
        effective[key] = list(effective.get(key) or []) + list(new_sources)


def _unwrap_raw(raw):
    if not isinstance(raw, dict):
        return {}
    ignore = ("format", "version", "schema", "schema_version", "notes", "note", "metadata", "meta")
    for _ in range(2):
        meaningful = [k for k in raw.keys() if k not in ignore]
        if len(meaningful) == 1 and isinstance(raw[meaningful[0]], dict) and str(meaningful[0]).lower() in ("case", "case_data", "input", "payload", "data", "task_input", "案例"):
            raw = raw[meaningful[0]]
        else:
            break
    return raw


def _find_case_file(files):
    for f in files:
        if f.name.lower() == "case.json":
            return f
    for f in files:
        if f.suffix.lower() == ".json" and "case" in f.name.lower():
            return f
    for f in files:
        if f.suffix.lower() != ".json":
            continue
        try:
            obj = json.loads(_read_text(f))
        except Exception:
            continue
        if isinstance(obj, dict) and any(k in obj for k in CASE_KEYS):
            return f
    return None


def _load_case_file(cpath, issues):
    if cpath is None or not cpath.is_file():
        issues.append({"code": "CASE_JSON_MISSING", "detail": "输入目录未找到 case.json 或可识别的 JSON 案例文件；已按空案例加材料文件继续，结果标为证据不足。", "refs": []})
        return {}
    try:
        loaded = load_json(cpath)
    except InputError as exc:
        issues.append({"code": "CASE_JSON_INVALID", "detail": str(exc), "refs": []})
        return {}
    if isinstance(loaded, list):
        first = next((x for x in loaded if isinstance(x, dict)), None)
        if first is not None:
            issues.append({"code": "CASE_ROOT_LIST", "detail": "case JSON 根为列表，已取第一个对象（共 %d 项）。" % len(loaded), "refs": []})
            return dict(first)
        issues.append({"code": "CASE_ROOT_LIST", "detail": "case JSON 根为列表且无对象项，按空案例分析。", "refs": []})
        return {}
    if isinstance(loaded, dict):
        return dict(loaded)
    issues.append({"code": "CASE_ROOT_NOT_OBJECT", "detail": "case JSON 根类型为 %s，按空案例分析。" % type(loaded).__name__, "refs": []})
    return {}


def _prepare_raw(input_dir):
    files = _iter_files(input_dir)
    scan, issues = [], []
    task_text = ""
    for f in files:
        if f.name.lower() == "task.md":
            try:
                task_text = _read_text(f)
            except OSError:
                task_text = ""
            break
    return files, scan, issues, task_text


def _merge_materials(effective, files, input_dir, cpath, scan, state):
    raw_sources = _raw_sources(effective)[1]
    new_sources, new_records = [], []
    extra_claims, extra_premises = [], []
    extra_scope, extra_contract = None, None
    for f in files:
        rel = _rel(f, input_dir)
        if cpath is not None and f.resolve() == cpath.resolve():
            continue
        if f.name.lower() == "task.md" or f.name.lower() in SKIP_FILES:
            continue
        suffix = f.suffix.lower()
        if suffix in BINARY_EXTS:
            scan.append({"file": rel, "kind": suffix.lstrip("."), "status": "skipped_binary",
                         "source_ids": [], "chars": 0,
                         "note": "二进制/办公文件不在离线解析范围；请先转为文本或文本型 PDF。"})
            continue
        if suffix not in MATERIAL_EXTS:
            continue
        res = load_material(f, rel, state)
        entry = res["scan"]
        scan.append(entry)
        bundle = res.get("bundle") or {}
        for s in bundle.get("sources", []):
            if not isinstance(s, dict):
                continue
            text = _source_text_of(s)
            if not text.strip():
                continue
            title = str(s.get("title", "") or "")
            action, target = _find_attach_or_dup(raw_sources, new_sources, title, text, rel)
            if action == "dup":
                entry["status"] = "skipped_duplicate"
                entry["note"] = (entry.get("note", "") + "；与已有来源内容重复，已跳过").strip("；")
                continue
            if action == "attach":
                target["text"] = text
                if isinstance(s.get("fields"), dict) and s["fields"] and not target.get("fields"):
                    target["fields"] = dict(s["fields"])
                if not target.get("year") and s.get("year"):
                    target["year"] = s["year"]
                entry.setdefault("attached_to", []).append(str(target.get("id", "")))
                entry["status"] = "attached"
                entry["note"] = (entry.get("note", "") + "；已合入已有来源（原正文为空）").strip("；")
                continue
            s = dict(s)
            sid = str(s.get("id", "") or "").strip()
            if not sid or sid in state["used"]:
                s["id"] = _next_mid(state)
            else:
                state["used"].add(sid)
            s.setdefault("origin", rel)
            new_sources.append(s)
            entry["source_ids"].append(str(s["id"]))
        for r in bundle.get("records", []):
            if not isinstance(r, dict) or not str(r.get("quote", "") or "").strip():
                continue
            if _record_exists(effective, new_records, r):
                continue
            r = dict(r)
            r.setdefault("verbatim", True)
            new_records.append(r)
            entry.setdefault("record_ids", []).append(str(r.get("id", "")))
        for c in bundle.get("claims", []):
            if isinstance(c, (dict, str)):
                extra_claims.append(c)
        for p in bundle.get("premises", []):
            if isinstance(p, (dict, str)):
                extra_premises.append(p)
        if bundle.get("scope") is not None and extra_scope is None:
            extra_scope = bundle["scope"]
        if bundle.get("output_contract") is not None and extra_contract is None:
            extra_contract = bundle["output_contract"]
    if new_sources:
        _sources_container_append(effective, new_sources)
    if new_records:
        existing_records = effective.get("records")
        if isinstance(existing_records, dict):
            merged = dict(existing_records)
            for r in new_records:
                merged[str(r.get("id", ""))] = r
            effective["records"] = merged
        elif isinstance(existing_records, list):
            effective["records"] = existing_records + new_records
        else:
            effective["records"] = new_records
    if extra_claims and not any(k in effective for k in CLAIM_KEYS):
        effective["claims"] = extra_claims
    has_proposal_prem = isinstance(effective.get("proposal"), dict) and any(k in effective["proposal"] for k in ("premises",))
    if extra_premises and not has_proposal_prem and not any(k in effective for k in PREMISE_KEYS):
        effective["premises"] = extra_premises
    if extra_scope is not None and not any(k in effective for k in SCOPE_KEYS):
        effective["scope"] = extra_scope
    if extra_contract is not None and not any(k in effective for k in CONTRACT_KEYS):
        effective["output_contract"] = extra_contract
    if not any(k in effective for k in SOURCE_KEYS) and not any(k in effective for k in ("records", "items", "entries")):
        effective["sources"] = []
    return effective


def build_effective_case(input_dir, case_path=None):
    input_dir = Path(input_dir)
    files, scan, issues, task_text = _prepare_raw(input_dir)
    if case_path:
        cpath = Path(case_path)
        if not cpath.is_absolute():
            cpath = input_dir / cpath
    else:
        cpath = _find_case_file(files)
    raw = _unwrap_raw(_load_case_file(cpath, issues))
    if not str(raw.get("case_id", "") or "").strip():
        cid = _extract_case_id(task_text)
        if cid:
            raw["case_id"] = cid
            issues.append({"code": "CASE_ID_FROM_TASK", "detail": "case_id 取自 task.md。", "refs": [cid]})
    if not any(k in raw for k in CONTRACT_KEYS):
        con = _extract_task_contract(task_text)
        if con is not None:
            raw["output_contract"] = con
            issues.append({"code": "CONTRACT_FROM_TASK", "detail": "output_contract 取自 task.md。", "refs": []})
    effective = dict(raw)
    state = {"n": 0, "used": set()}
    for s in _raw_sources(effective)[1]:
        sid = str(s.get("id", "") or "").strip()
        if sid:
            state["used"].add(sid)
    effective = _merge_materials(effective, files, input_dir, cpath, scan, state)
    effective["_material_scan"] = scan
    effective["_pre_issues"] = issues
    info = {"case_path": _rel(cpath, input_dir) if cpath is not None else "",
            "task_path": "task.md" if task_text else ""}
    return effective, scan, info


def _fallback_report(reason):
    return ("# research-novelty 评估未完成（诚实部分结果）\n\n"
            "- status: `insufficient_evidence`\n"
            "- 原因: `%s`\n"
            "- 已写出符合完整 schema 的 result.json 骨架，未编造任何文献、证据或结论；请修复输入后重跑 `auto`。\n" % reason)


def _raw_case_id(raw):
    if not isinstance(raw, dict):
        return ""
    for k in ("case_id", "caseId", "id", "slug", "task_id"):
        v = raw.get(k)
        if isinstance(v, (str, int)) and str(v).strip():
            return str(v).strip()
    return ""


def auto_run(input_dir=None, out_dir=None, work_dir=None, case_path=None):
    # Discover inputs under input_dir, run the audit pipeline and write outputs.
    # Always leaves an honest full-schema result.json even when discovery or the
    # pipeline fails; returns (exit_code, summary). Exit code 0 means result.json
    # was written, 2 means no output directory could be written.
    input_dir = Path(input_dir or "/input")
    out_dir = Path(out_dir or "/app/output")
    work_dir = Path(work_dir) if work_dir else None
    raw, scan, info = {}, [], {}
    try:
        raw, scan, info = build_effective_case(input_dir, case_path)
    except Exception as exc:
        scan = [{"file": "?", "kind": "input", "status": "error", "source_ids": [], "chars": 0,
                 "note": "输入探查异常：%s" % type(exc).__name__}]
        raw = {"sources": [],
               "_pre_issues": [{"code": "DISCOVERY_ERROR", "detail": "输入探查失败：%s" % type(exc).__name__, "refs": []}],
               "_material_scan": scan}
    case, analysis, result, report, report_md = None, None, None, None, ""
    try:
        case = normalize_case(raw, material_scan=scan)
        analysis = audit(case)
        result = build_result(case, analysis, case["contract"])
        result["material_scan"] = [dict(x) for x in scan if isinstance(x, dict)]
        result["input_discovery"] = dict(info)
        report = verify_result(case, result, recomputed=analysis)
        result["verification"] = {"ok": report["ok"], "failed": report["failed"],
                                  "checks": [{"name": c["name"], "ok": c["ok"]} for c in report["checks"]]}
        try:
            from novelty import render_brief
            report_md = render_brief(case, result, report)
        except Exception:
            report_md = ("# research-novelty 报告" + chr(10) + chr(10) + "状态：%s；决策：%s。" + chr(10)) % (result.get("status", ""), result.get("decision", {}).get("recommendation_zh", ""))
    except Exception as exc:
        reason = str(exc)[:160] if isinstance(exc, InputError) else type(exc).__name__
        req = []
        try:
            for ck in CONTRACT_KEYS:
                if isinstance(raw, dict) and isinstance(raw.get(ck), (dict, list)):
                    req = extract_required_fields(raw.get(ck))
                    break
        except Exception:
            req = []
        cid = case["case_id"] if case is not None else _raw_case_id(raw)
        result = build_fallback_result(case_id=cid, required_fields=req, error=reason, material_scan=scan)
        result["input_discovery"] = dict(info)
        report = {"ok": False, "checks": [], "failed": ["analysis_not_completed"]}
        result["verification"] = {"ok": False, "failed": list(report["failed"]), "checks": []}
        report_md = _fallback_report(reason)
    targets = []
    for d in [out_dir] + ([work_dir / "out"] if work_dir is not None else []):
        try:
            d.mkdir(parents=True, exist_ok=True)
            if all(str(d) != str(x) for x in targets):
                targets.append(d)
        except (OSError, ValueError):
            continue
    for d in targets:
        try:
            write_json(d / "result.json", result)
            write_text(d / "report.md", report_md)
            write_json(d / "verification.json", report)
            if analysis is not None:
                write_json(d / "analysis.json", analysis)
            eff = dict(raw) if isinstance(raw, dict) else {}
            eff["_material_scan"] = scan
            write_json(d / "effective_case.json", eff)
        except (OSError, TypeError, ValueError):
            continue
    vr = None
    if case is not None:
        try:
            vr = validate_result_file(case, result)
        except Exception:
            vr = None
    cc = result.get("contract_check", {})
    output_files = []
    if targets:
        try:
            output_files = sorted(p.name for p in targets[0].iterdir() if p.is_file())
        except OSError:
            output_files = []
    out_written = bool(targets) and (targets[0] / "result.json").is_file()
    summary = {
        "mode": "auto",
        "case_id": result.get("case_id", ""),
        "status": result.get("status", ""),
        "decision": result.get("decision", {}).get("recommendation", ""),
        "decision_zh": result.get("decision", {}).get("recommendation_zh", ""),
        "fallback": bool(result.get("fallback")),
        "verification_ok": bool(result.get("verification", {}).get("ok")),
        "verification_failed": result.get("verification", {}).get("failed", []),
        "validate_ok": bool(vr.get("ok")) if isinstance(vr, dict) else None,
        "validate_errors": (vr.get("errors", []) if isinstance(vr, dict) else []),
        "contract_missing": cc.get("missing", []),
        "novelty_classes": result.get("novelty_assessment", {}).get("novelty_classes", {}),
        "sources_total": result.get("input_summary", {}).get("sources_total", 0),
        "claims_total": result.get("input_summary", {}).get("claims_total", 0),
        "discovery": {"case_path": info.get("case_path", ""), "task_path": info.get("task_path", "")},
        "materials": [{"file": s.get("file"), "status": s.get("status"), "note": s.get("note", "")}
                      for s in scan if isinstance(s, dict)],
        "output_files": output_files,
        "result_written": out_written,
        "next": "读 result.json 与 report.md；若 fallback=true 或 verification_failed 或 validate_errors 非空，按 decision.required_actions 修复输入后重跑；不要手工改已核实字段。",
    }
    return (0 if out_written else 2), summary
