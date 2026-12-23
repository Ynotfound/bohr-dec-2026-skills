"""IO, tolerant case normalisation, document registry and sentence splitting (wb-policy-v3)."""
from __future__ import annotations
import hashlib, json, re, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

TOOL = "writing-boundary"
POLICY = "wb-policy-v3"
ENTRY_NAMES = ("input.json", "case.json", "case_input.json", "task_input.json")
VALID_ROLES = ("original", "edited", "draft", "document", "note", "quote", "evidence", "requests")
NON_MATERIAL_DIRS = ("materials", "common", "output", "outputs", "work", ".git", "__pycache__", "assets", "tests", "node_modules")
EXCLUDED_FILE_NAMES = ("task.md", "readme.md", "output-requirements.md", "output_requirements.md", "requests.json") + ENTRY_NAMES

class WBError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message

def read_text(path):
    p = Path(path)
    if not p.is_file():
        raise WBError("WB_FILE", "文件不存在: %s" % p)
    data = p.read_bytes()
    try:
        s = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise WBError("WB_ENCODING", "文件不是 UTF-8 文本: %s (%s)" % (p.name, e))
    return s.replace("\r\n", "\n").replace("\r", "\n")

def load_json(path):
    s = read_text(path)
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        raise WBError("WB_JSON", "JSON 解析失败: %s 第%d行第%d列: %s" % (Path(path).name, e.lineno, e.colno, e.msg))

def sha256_text(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()

def normalise_ws(text):
    return re.sub(r"\s+", " ", text or "").strip()

def docx_text(path):
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml")
    except Exception as e:
        raise WBError("WB_DOCX", "无法读取 docx: %s (%s)" % (Path(path).name, e))
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise WBError("WB_DOCX", "docx XML 损坏: %s" % e)
    paras = []
    for p in root.iter(ns + "p"):
        line = "".join(t.text or "" for t in p.iter(ns + "t")).strip()
        if line:
            paras.append(line)
    return "\n".join(paras)

ZH_END = "。！？；"
EN_ABBR = {"e.g.", "i.e.", "et al.", "fig.", "eq.", "vs.", "no.", "cf.", "ref."}
QUOTES = "\"\u201d\u2019'"

def _split_para(para):
    sents, buf = [], []
    i, n = 0, len(para)
    while i < n:
        ch = para[i]
        buf.append(ch)
        cut = False
        if ch in ZH_END:
            cut = True
        elif ch in ".!?":
            nxt = para[i + 1] if i + 1 < n else ""
            if ch == ".":
                m = re.search(r"([A-Za-z.]+)$", "".join(buf))
                word = m.group(1) if m else ""
                core = word[:-1]
                if not core:
                    prev = "".join(buf[:-1])[-1:] if len(buf) > 1 else ""
                    if prev and prev in ")]}" + QUOTES + "）%":
                        cut = (nxt == "" or nxt.isspace() or nxt in QUOTES + ")]}）")
                    else:
                        cut = False
                elif core.lower() + "." in EN_ABBR or re.search(r"\d$", core):
                    cut = False
                else:
                    cut = (nxt == "" or nxt.isspace() or nxt in QUOTES + ")")
            else:
                cut = (nxt == "" or nxt.isspace() or nxt in QUOTES + ")")
        if cut:
            j = i + 1
            while j < n and para[j] in QUOTES + "\uff09)":
                buf.append(para[j]); j += 1
            s = "".join(buf).strip()
            if s:
                sents.append(s)
            buf = []
            i = j
            continue
        i += 1
    tail = "".join(buf).strip()
    if tail:
        sents.append(tail)
    return sents

def split_sentences(text):
    """Deterministic sentence segmentation with stable ids S01, S02, ..."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    out = []
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    for pidx, para in enumerate(paras):
        for s in _split_para(para):
            s = s.strip()
            if s:
                out.append({"sid": "S%02d" % (len(out) + 1), "para": pidx, "idx": len(out), "text": s})
    return out

def split_paragraphs(text):
    """Deterministic paragraph splitting: blank-line separated, else single newlines, else whole text."""
    t = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not t:
        return []
    paras = [p.strip() for p in re.split(r"\n\s*\n", t) if p.strip()]
    if len(paras) <= 1:
        paras = [p.strip() for p in t.split("\n") if p.strip()]
    return paras

# ---------- material extraction ----------
PARA_KEYS = ("paragraphs", "paragraph", "sentences", "sections", "blocks")
TEXT_KEYS = ("text", "content", "body", "full_text", "translation")
META_KEYS = ("document_id", "doc_id", "id", "version", "label", "status", "editor", "language", "lang", "title", "notes", "note", "role", "kind")
REQUEST_KEYS = ("requests", "turns", "rounds", "messages", "dialogue", "conversation")
MATERIAL_KEYS = ("materials", "files", "attachments", "documents", "resources")
TEXT_FIELDS = ("text", "request", "content", "prompt", "user", "instruction", "message", "query")
ID_FIELDS = ("request_id", "turn_id", "id", "round_id", "round", "name")

def _paragraphs_from_obj(obj):
    if isinstance(obj, str):
        return [obj] if obj.strip() else []
    if isinstance(obj, list):
        out = []
        for it in obj:
            if isinstance(it, str) and it.strip():
                out.append(it)
            elif isinstance(it, dict):
                for k in ("text", "content", "sentence", "paragraph", "value"):
                    if isinstance(it.get(k), str) and it[k].strip():
                        out.append(it[k]); break
        return out
    if isinstance(obj, dict):
        for k in PARA_KEYS:
            if k in obj:
                paras = _paragraphs_from_obj(obj[k])
                if paras:
                    return paras
        for k in TEXT_KEYS:
            if isinstance(obj.get(k), str) and obj[k].strip():
                return [obj[k]]
    return []

def _meta_from_obj(obj):
    meta = {}
    if isinstance(obj, dict):
        for k in META_KEYS:
            v = obj.get(k)
            if isinstance(v, (str, int, float)) and str(v).strip():
                meta[k] = str(v).strip()
    return meta

def _material_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return "\n".join(p.strip() for p in _paragraphs_from_obj(value) if p and p.strip())
    return ""

def _collect_strings(value, out):
    if isinstance(value, str):
        if value.strip():
            out.append(value.strip())
    elif isinstance(value, list):
        for it in value:
            _collect_strings(it, out)
    elif isinstance(value, dict):
        for k in ("text", "claim", "phrase", "quote", "description", "value", "result", "detail"):
            if isinstance(value.get(k), str) and value[k].strip():
                out.append(value[k].strip()); return
        for v in value.values():
            _collect_strings(v, out)

UNSUP_KEYS = ("unsupported_hedges", "hedges_to_remove", "unfounded_hedges", "remove_hedges", "overhedging", "unsupported")
SUP_KEYS = ("supported_results", "supported", "sourced_results", "keep_results", "results", "verified_results")
LIM_KEYS = ("limitations", "limitation", "limits", "caveats")
PROT_KEYS = ("protected_numbers", "numbers", "facts")

def _dedupe(items):
    seen, out = set(), []
    for x in items:
        if x not in seen:
            seen.add(x); out.append(x)
    return out

def parse_evidence(obj):
    out = {"present": obj is not None, "unsupported_hedges": [], "supported_results": [],
           "limitations": [], "protected_numbers": [], "raw": obj if obj is not None else {}}
    if isinstance(obj, list):
        for it in obj:
            if isinstance(it, str) and it.strip():
                out["limitations"].append(it.strip())
    if isinstance(obj, dict):
        for k in UNSUP_KEYS:
            if k in obj:
                _collect_strings(obj.get(k), out["unsupported_hedges"])
        for k in SUP_KEYS:
            if k in obj:
                _collect_strings(obj.get(k), out["supported_results"])
        for k in LIM_KEYS:
            if k in obj:
                _collect_strings(obj.get(k), out["limitations"])
        vals = []
        for k in PROT_KEYS:
            if k in obj:
                _collect_strings(obj.get(k), vals)
        out["protected_numbers"].extend(vals)
        for k in ("unsupported_hedges", "supported_results", "limitations", "protected_numbers"):
            out[k] = _dedupe(out[k])
    return out

def infer_role(name, meta, text):
    meta = meta or {}
    explicit = str(meta.get("role") or meta.get("kind") or "").strip().lower()
    if explicit in VALID_ROLES:
        return explicit
    low = (name or "").lower()
    if any(k in low for k in ("coauthor", "note", "comment", "\u610f\u89c1", "\u6279\u6ce8", "review")):
        return "note"
    if any(k in low for k in ("quote", "excerpt", "\u5f15\u6587", "\u6458\u5f55")):
        return "quote"
    if any(k in low for k in ("evidence", "research_record", "research-record", "\u7814\u7a76\u8bb0\u5f55")):
        return "evidence"
    if "request" in low:
        return "requests"
    ver = str(meta.get("version", "")).lower().strip()
    status = str(meta.get("status", "")) + str(meta.get("label", ""))
    if ("editor" in low or "revised" in low or "\u6539\u7a3f" in low or "\u7f16\u8f91" in low or "\u4fee\u8ba2" in low
            or re.search(r"(?:^|[-_])v\d+(?:[-_.]|$)", low) or ver in ("v2", "v3", "v4", "2", "3", "new", "edited", "revised")
            or "\u6539\u7a3f" in status):
        return "edited"
    if "draft" in low or "\u521d\u7a3f" in low or "\u6295\u7a3f" in low:
        return "draft"
    if "source" in low or "manuscript" in low or "\u539f\u7a3f" in low or "\u539f\u6587" in low:
        return "original"
    return "document"

VER_WORDS = {"editor", "revised", "edited", "new", "final", "updated", "latest", "copy", "revision", "rev"}

def family_of(name):
    stem = Path(str(name)).stem.lower()
    toks = [t for t in re.split(r"[^a-z0-9]+", stem) if t]
    kept = [t for t in toks if not (t in VER_WORDS or re.fullmatch(r"v\d+|\d+", t))]
    return "-".join(kept) if kept else stem

def _req_text(item):
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for k in TEXT_FIELDS:
            v = item.get(k)
            if isinstance(v, str) and v.strip():
                return v
    return ""

def _req_id(item, idx):
    if isinstance(item, dict):
        for k in ID_FIELDS:
            v = item.get(k)
            if isinstance(v, (str, int)) and str(v).strip():
                return str(v)
    return "R%02d" % (idx + 1)

def _name_list(value):
    out = []
    if isinstance(value, list):
        for it in value:
            if isinstance(it, str) and it.strip():
                out.append(it.strip())
            elif isinstance(it, dict):
                nm = it.get("name") or it.get("file") or it.get("filename")
                if isinstance(nm, str) and nm.strip():
                    out.append(nm.strip())
    elif isinstance(value, str) and value.strip():
        out = [x.strip() for x in value.split(",") if x.strip()]
    return out

def _req_attachments(item):
    if not isinstance(item, dict):
        return []
    for k in ("attachments", "files", "materials"):
        got = _name_list(item.get(k))
        if got:
            return got
    return []

def _requests_from_obj(obj):
    if not isinstance(obj, dict):
        return []
    for k in REQUEST_KEYS:
        v = obj.get(k)
        if isinstance(v, list) and v:
            return [{"id": _req_id(it, i), "text": _req_text(it), "attachments": _req_attachments(it), "raw": it} for i, it in enumerate(v)]
        if isinstance(v, dict) and v:
            out = []
            for i, (rk, rv) in enumerate(v.items()):
                if isinstance(rv, str):
                    out.append({"id": str(rk), "text": rv, "attachments": [], "raw": rv})
                elif isinstance(rv, dict):
                    rid = _req_id(rv, i) if any(x in rv for x in ("request_id", "turn_id", "id")) else str(rk)
                    out.append({"id": rid, "text": _req_text(rv), "attachments": _req_attachments(rv), "raw": rv})
            if out:
                return out
    for k in ("request", "current_request", "prompt", "instruction", "user"):
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            rid = str(obj.get("request_id") or obj.get("turn_id") or "R01")
            return [{"id": rid, "text": v, "attachments": _req_attachments(obj), "raw": obj}]
    return []

def _requests_from_any(obj):
    if isinstance(obj, dict):
        return _requests_from_obj(obj)
    if isinstance(obj, list):
        out = []
        for i, it in enumerate(obj):
            tx = _req_text(it)
            if tx and tx.strip():
                out.append({"id": _req_id(it, i), "text": tx, "attachments": _req_attachments(it), "raw": it})
        return out
    if isinstance(obj, str) and obj.strip():
        return [{"id": "R01", "text": obj, "attachments": [], "raw": obj}]
    return []

MATERIAL_EXT = (".txt", ".md", ".json", ".docx", ".csv", ".tsv", ".yaml", ".yml", ".tex")

def _basename_ref(s):
    s = (s or "").strip()
    return Path(s.replace("\\", "/")).name if s and "\n" not in s and len(s) <= 260 else s

def _inline_material_ref(val, nm, base, root):
    """Resolve a material value that is a path reference (dict or list form) to a file on disk."""
    ref = None
    if isinstance(val, str):
        s = val.strip()
        if not s or "\n" in s or len(s) > 260:
            return None
        low = s.lower()
        if not (low.endswith(MATERIAL_EXT) or "/" in s or "\\" in s or s == nm):
            return None
        ref = s
    elif isinstance(val, dict):
        if any(isinstance(val.get(k), str) and val.get(k).strip() for k in ("text", "content")) or any(k in val for k in PARA_KEYS):
            return None
        p = val.get("path") or val.get("file") or val.get("filename")
        if not isinstance(p, str) or not p.strip():
            return None
        ref = p.strip()
    else:
        return None
    rp = Path(ref)
    cands = []
    if rp.is_absolute():
        cands.append(rp)
    else:
        for d in [base, root] + _material_dirs(base, root):
            cands.extend([d / ref, d / "materials" / ref, d / rp.name, d / "materials" / rp.name])
    seen = set()
    for c in cands:
        try:
            key = str(c.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            if c.is_file():
                return c
        except OSError:
            continue
    return None

def _materials_inline(value):
    items = []
    if isinstance(value, dict):
        for k in sorted(value.keys()):
            items.append((str(k), value[k]))
    elif isinstance(value, list):
        for i, it in enumerate(value):
            if isinstance(it, str):
                items.append((_basename_ref(it), None))
            elif isinstance(it, dict):
                nm = it.get("name") or it.get("file") or it.get("filename") or it.get("path") or ("material-%02d" % (i + 1))
                nm = _basename_ref(str(nm)) if ("path" in it and not it.get("name")) else str(nm)
                if isinstance(it.get("text"), str) or isinstance(it.get("content"), str) or any(k in it for k in PARA_KEYS):
                    items.append((str(nm), it))
                else:
                    items.append((str(nm), None))
    elif isinstance(value, str) and value.strip():
        s = value.strip()
        items.append((_basename_ref(s) if ("\n" not in s and len(s) <= 260) else s, None))
    return items

def _load_material_file(path, display_name, warnings):
    p = Path(path)
    suffix = p.suffix.lower()
    try:
        if suffix in (".txt", ".md"):
            return read_text(p), None
        if suffix == ".json":
            obj = load_json(p)
            return _material_text(obj), obj
        if suffix == ".docx":
            return docx_text(p), None
    except WBError as e:
        warnings.append("%s: %s" % (display_name, e.message))
        return None
    warnings.append("跳过不支持的素材类型: %s" % display_name)
    return None

def _safe_load_json(path):
    try:
        return load_json(path)
    except Exception:
        return None

def _entry_score(obj):
    if not isinstance(obj, dict):
        return 0
    score = 0
    rl = _requests_from_obj(obj)
    if any((r.get("text") or "").strip() for r in rl):
        score += 4
    for k in MATERIAL_KEYS:
        if obj.get(k):
            score += 3
            break
    for k in ("evidence", "research_record"):
        if obj.get(k) is not None:
            score += 2
            break
    if any(k in obj for k in ("case", "case_id", "output_contract", "required_fields", "title")):
        score += 1
    return score

def discover_entry(path):
    """Find the case entry file from a file or directory (input.json/case.json or one-level case dirs)."""
    p = Path(path)
    if p.is_file():
        return str(p)
    if not p.is_dir():
        return None
    for nm in ENTRY_NAMES:
        c = p / nm
        if c.is_file():
            return str(c)
    sub_hits = []
    for sub in sorted(p.iterdir()):
        if not sub.is_dir() or sub.name in NON_MATERIAL_DIRS:
            continue
        for nm in ENTRY_NAMES:
            c = sub / nm
            if c.is_file():
                sub_hits.append((sub.name, str(c)))
                break
        else:
            for sub2 in sorted(sub.iterdir()):
                if not sub2.is_dir() or sub2.name in NON_MATERIAL_DIRS:
                    continue
                for nm in ENTRY_NAMES:
                    c = sub2 / nm
                    if c.is_file():
                        sub_hits.append((sub.name + "/" + sub2.name, str(c)))
                        break
    if sub_hits:
        if len(sub_hits) == 1:
            return sub_hits[0][1]
        ranked = sorted(sub_hits, key=lambda x: (-_entry_score(_safe_load_json(x[1])), x[1]))
        return ranked[0][1]
    tops = []
    for f in sorted(p.iterdir()):
        if not f.is_file() or f.suffix.lower() != ".json" or f.name.lower() in EXCLUDED_FILE_NAMES:
            continue
        if "evidence" in f.name.lower():
            continue
        obj = _safe_load_json(f)
        if isinstance(obj, dict) and any(k in obj for k in ("request", "requests", "turns", "materials", "case_id", "case")):
            sc = _entry_score(obj)
            if sc > 0:
                tops.append((sc, str(f)))
    if tops:
        tops.sort(key=lambda x: (-x[0], x[1]))
        return tops[0][1]
    return None

def locate_paths(path):
    """Discover the conventional layout: entry input file, task.md, common/output-requirements.md, materials dir."""
    p = Path(path)
    info = {"input": str(path), "dir": None, "input_file": None, "task_md": None,
            "output_requirements": None, "materials_dir": None}
    root = p if p.is_dir() else p.parent
    info["dir"] = str(root)
    entry = discover_entry(p)
    info["input_file"] = entry
    bases = [root]
    if entry:
        eb = Path(entry).parent
        if eb != root:
            bases.append(eb)
    for b in bases:
        if info["task_md"] is None:
            for nm in ("task.md", "TASK.md"):
                c = b / nm
                if c.is_file():
                    info["task_md"] = str(c)
                    break
        if info["output_requirements"] is None:
            for nm in ("common/output-requirements.md", "output-requirements.md", "output_requirements.md"):
                c = b / nm
                if c.is_file():
                    info["output_requirements"] = str(c)
                    break
        if info["materials_dir"] is None and (b / "materials").is_dir():
            info["materials_dir"] = str(b / "materials")
    return info

def _material_dirs(base, root):
    dirs = []
    for d in (base / "materials", root / "materials"):
        if d.is_dir() and d not in dirs:
            dirs.append(d)
    return dirs

def load_case(path):
    """Load case input (json/txt/md/docx or directory) into a normalised case dict (tolerant to layout variants)."""
    p = Path(path)
    if not p.exists():
        raise WBError("WB_FILE", "输入不存在: %s" % path)
    root = p if p.is_dir() else p.parent
    located = locate_paths(path)
    was_dir = p.is_dir()
    if was_dir:
        entry = discover_entry(p)
        if entry is None:
            raise WBError("WB_FORMAT", "目录中未找到输入文件（input.json/case.json 或含请求的 JSON）: %s" % path)
        p = Path(entry)
    base = p.parent
    raw, warnings = {}, []
    suffix = p.suffix.lower()
    if suffix == ".json":
        raw = load_json(p)
        if not isinstance(raw, dict):
            raw = {"requests": raw} if isinstance(raw, list) else {"request": str(raw)}
    elif suffix in (".txt", ".md"):
        raw = {"request": read_text(p)}
    elif suffix == ".docx":
        raw = {"request": docx_text(p)}
    else:
        raise WBError("WB_FORMAT", "不支持的输入格式: %s (支持 .json/.txt/.md/.docx 或目录)" % suffix)

    cands = [raw]
    if isinstance(raw.get("case"), dict):
        cands.append(raw["case"])
    if isinstance(raw.get("input"), dict):
        cands.append(raw["input"])

    case_id = ""
    for c in cands:
        for k in ("case_id", "caseId", "id"):
            if isinstance(c.get(k), (str, int)) and str(c.get(k)).strip():
                case_id = str(c.get(k)).strip(); break
        if case_id:
            break
    if not case_id:
        case_id = p.stem if p.is_file() else root.name

    requests = []
    for c in cands:
        requests = _requests_from_obj(c)
        if requests:
            break

    inline = {}
    for c in cands:
        for k in MATERIAL_KEYS:
            if k in c and c[k]:
                for nm, val in _materials_inline(c[k]):
                    inline.setdefault(nm, val)
    inline_refs = {}
    for nm in list(inline.keys()):
        ref = _inline_material_ref(inline.get(nm), nm, base, root)
        if ref is not None:
            inline.pop(nm, None)
            inline_refs[nm] = ref

    ev_obj = None
    for c in cands:
        if "evidence" in c and c["evidence"] is not None:
            ev_obj = c["evidence"]; break

    seen_req_files = set()
    req_search_dirs = []
    for d in [base, root] + _material_dirs(base, root):
        if d.is_dir() and d not in req_search_dirs:
            req_search_dirs.append(d)
    for d in req_search_dirs:
        rj = d / "requests.json"
        if not rj.is_file() or rj.resolve() in seen_req_files:
            continue
        seen_req_files.add(rj.resolve())
        robj = _safe_load_json(rj)
        if robj is None:
            warnings.append("requests.json 解析失败，已忽略")
            continue
        rlist = [r for r in _requests_from_any(robj) if (r.get("text") or "").strip()]
        if not rlist:
            continue
        in_materials = d.name == "materials"
        if requests:
            continue
        if in_materials and len(rlist) != 1:
            warnings.append("材料中的 requests.json 含 %d 条请求，未自动读取以免提前看到后续轮次；请用 --request/--request-id 指定本轮请求" % len(rlist))
            continue
        requests = rlist
        if len(rlist) > 1:
            warnings.append("requests.json 含 %d 条请求（多轮）；逐轮规划时请用 --request-id 或 --request 指定本轮" % len(rlist))

    disk_files = {}
    for md in _material_dirs(base, root):
        for f in sorted(md.rglob("*")):
            if f.is_file() and f.name.lower() != "requests.json":
                disk_files.setdefault(f.name, f)
    for nm, ref in sorted(inline_refs.items()):
        disk_files[nm] = ref
    if was_dir and base == root:
        for f in sorted(base.iterdir()):
            low = f.name.lower()
            if not f.is_file() or low in EXCLUDED_FILE_NAMES:
                continue
            if f.suffix.lower() in (".txt", ".md", ".json", ".docx"):
                try:
                    if f.resolve() == p.resolve():
                        continue
                except OSError:
                    pass
                disk_files.setdefault(f.name, f)
    for nm in list(inline.keys()):
        if inline[nm] is None and nm not in disk_files:
            for cand in (base / nm, base / "materials" / nm, root / "materials" / nm, root / nm):
                if cand.is_file():
                    disk_files[nm] = cand
                    break

    raw_materials = []
    for nm in sorted(inline.keys()):
        val = inline[nm]
        if val is None:
            continue
        raw_materials.append((nm, _material_text(val), val, "inline"))
    inline_names = {nm for nm, _, _, _ in raw_materials}
    for nm in sorted(disk_files.keys()):
        if nm in inline_names:
            continue
        got = _load_material_file(disk_files[nm], nm, warnings)
        if got is None:
            continue
        text, obj = got
        raw_materials.append((nm, text, obj, "file"))

    materials, docs = [], []
    for nm, text, obj, origin in raw_materials:
        meta = _meta_from_obj(obj)
        role = infer_role(nm, meta, text)
        if role == "requests" and not text.strip():
            continue
        rec = {"name": nm, "role": role, "family": family_of(nm),
               "doc_id": meta.get("document_id") or meta.get("doc_id") or meta.get("id") or "",
               "version": meta.get("version", ""), "label": meta.get("label") or meta.get("title") or "",
               "text": text, "paragraphs": [x.strip() for x in text.split("\n") if x.strip()] if text else [],
               "sha256": sha256_text(text), "bytes": len(text.encode("utf-8")), "meta": meta, "origin": origin}
        materials.append(rec)
        if role == "evidence":
            if ev_obj is None:
                ev_obj = obj if obj is not None else text
            continue
        if role == "requests":
            if not requests and text.strip():
                rlist = _requests_from_any(obj if obj is not None else text)
                if len(rlist) == 1 and (rlist[0].get("text") or "").strip():
                    requests = rlist
                elif len(rlist) > 1:
                    warnings.append("材料中的 requests.json 含 %d 条请求，未自动读取以免提前看到后续轮次；请用 --request/--request-id 指定本轮请求" % len(rlist))
            continue
        if not text.strip():
            warnings.append("素材内容为空: %s" % nm)
            continue
        docs.append(rec)

    if ev_obj is None:
        for c in cands:
            if isinstance(c.get("research_record"), (dict, list)):
                ev_obj = c["research_record"]; break
    evidence = parse_evidence(ev_obj)
    if not evidence["present"]:
        warnings.append("未找到 evidence 研究记录；清理授权词表不可核验")

    synthetic = any(c.get("synthetic") is True for c in cands)
    required_fields = []
    contract = None
    for c in cands:
        oc = c.get("output_contract")
        if isinstance(oc, dict):
            contract = oc
            rf = oc.get("required_fields") or oc.get("fields") or oc.get("outer_fields")
            if isinstance(rf, list):
                required_fields.extend(str(x) for x in rf if isinstance(x, str))
        elif isinstance(oc, list):
            required_fields.extend(str(x) for x in oc if isinstance(x, str))
        if isinstance(c.get("required_fields"), list):
            required_fields.extend(str(x) for x in c["required_fields"] if isinstance(x, str))
    required_fields = _dedupe(required_fields)

    title = ""
    for c in cands:
        if isinstance(c.get("title"), str):
            title = c["title"]; break

    return {"tool": TOOL, "policy": POLICY, "case_id": case_id, "title": title, "source_path": str(p),
            "located": located, "raw": raw, "requests": requests, "materials": materials, "documents": docs,
            "evidence": evidence, "required_fields": required_fields, "output_contract": contract,
            "warnings": warnings, "synthetic": synthetic}

def find_doc(case, ref):
    """Resolve a document reference (filename, stem, doc_id) case-insensitively."""
    if not ref:
        return None
    r = str(ref).strip().lower()
    base = Path(r).name
    docs = case.get("documents", [])
    for d in docs:
        if d["name"].lower() == r or Path(d["name"]).name.lower() == base:
            return d
    for d in docs:
        if Path(d["name"]).stem.lower() == Path(base).stem.lower():
            return d
        if d.get("doc_id") and d["doc_id"].lower() == r:
            return d
    return None

def find_material(case, ref):
    """Resolve any material (document, evidence, requests, skipped) by filename or stem."""
    if not ref:
        return None
    r = str(ref).strip().lower()
    base = Path(r).name
    mats = case.get("materials", [])
    for m in mats:
        if m["name"].lower() == r or Path(m["name"]).name.lower() == base:
            return m
    for m in mats:
        if Path(m["name"]).stem.lower() == Path(base).stem.lower():
            return m
    return None

def primary_documents(case):
    return [d for d in case.get("documents", []) if d["role"] in ("original", "edited", "draft", "document")]

def write_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return p
