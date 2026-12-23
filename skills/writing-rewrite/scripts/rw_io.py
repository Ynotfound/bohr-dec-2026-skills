"""Input loading and normalization for the fidelity rewrite workbench."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
ID_RE = re.compile(r"^\s*(?:【|\[|（|\()?\s*(E\d{1,3})\s*(?:】|\]|）|\))?\s*[｜|：:、.\-—]?\s*")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"[A-Za-z]{2,}")
TARGET_ID_RE = re.compile(r"^E\d{1,3}$")
MARK_RE = re.compile(r"<mark>(.*?)</mark>|==(.+?)==", re.S)
HL_VALUES = {"yellow", "darkyellow", "gold"}
SHADE_VALUES = {"ffff00", "fff200", "ffeb3b", "fff176", "ffe600", "ffd966", "f4e842", "fff59d", "ffff99", "ffed6f", "ffe082", "ffca28"}


class CaseError(Exception):
    """Readable input error carrying a stable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def infer_language(text: str) -> str:
    cjk = len(CJK_RE.findall(text))
    words = len(WORD_RE.findall(text))
    if cjk == 0:
        return "en"
    if words == 0 or cjk >= 3 * words:
        return "zh"
    return "mixed"


def _norm_lang(value) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    v = value.strip().lower()
    if v in {"zh", "zh-cn", "chinese", "中文", "汉语", "cn"}:
        return "zh"
    if v in {"en", "en-us", "en-gb", "english", "英文", "英语"}:
        return "en"
    if v in {"mixed", "bilingual", "中英", "混合"}:
        return "mixed"
    return None


def _pick(obj: dict, keys, default=None):
    for key in keys:
        if key in obj and obj[key] is not None:
            return obj[key]
    return default


def _clean_text(value: str) -> str:
    text = value.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ").replace("\ufeff", "")
    return text.strip()


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _highlight_list(raw) -> list[str]:
    if raw is None:
        return []
    items = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    out: list[str] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
        elif isinstance(item, dict):
            val = _pick(item, ("text", "value", "span", "phrase", "match"))
            if isinstance(val, str) and val.strip():
                out.append(val.strip())
    return out


KEEP_HINT_TEXT_RE = re.compile(
    r"(原样保留|保持原样|保持不变|原封不动|无需(?:改动|修改|改写|处理|调整)|不做(?:任何)?(?:改动|修改)|可原样|可保留|保留原文|不改动|直接保留|"
    r"keep as is|keep it as is|keep it unchanged|leave as is|leave unchanged|no change|retain as is)", re.I)
SENT_SPLIT_RE = re.compile(r"[。；;\n]+")


def _strip_mark(text: str) -> tuple[str, list[str]]:
    marks: list[str] = []

    def _cap(m):
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        marks.append(inner.strip())
        return inner

    return MARK_RE.sub(_cap, text), marks


def _derive_notes(instructions: str, notes: dict) -> dict:
    out = dict(notes or {})
    if not instructions:
        return out
    for sentence in SENT_SPLIT_RE.split(instructions):
        seg = sentence.strip()
        if not seg or not KEEP_HINT_TEXT_RE.search(seg):
            continue
        ids = [m.upper() for m in re.findall(r"\bE\d{1,3}\b", seg)]
        for tid in ids:
            if str(out.get(tid, "") or "").strip():
                continue
            out[tid] = seg
    return out


def _check_ids(ids: list[str], warnings: list[str]) -> None:
    if len(set(ids)) != len(ids):
        dup = sorted({x for x in ids if ids.count(x) > 1})
        raise CaseError("E_DUPLICATE", "目标编号重复: " + "、".join(dup))
    nums = [int(x[1:]) for x in ids]
    width = max(len(x) - 1 for x in ids)
    if nums != sorted(nums):
        warnings.append("W_ORDER: 目标编号未按升序排列，已保留输入顺序")
    missing = [f"E{n:0{width}d}" for n in range(min(nums), max(nums) + 1) if n not in nums]
    if missing:
        warnings.append("W_GAP: 目标编号不连续，缺少 " + "、".join(missing) + "；不会为缺失编号编造内容")


def _normalise_targets(raw_targets, notes: dict, warnings: list[str], source: str) -> list[dict]:
    if not isinstance(raw_targets, list):
        raise CaseError("E_INPUT", f"{source} 中的目标列表必须是数组（targets/passages）")
    if not raw_targets:
        raise CaseError("E_INPUT", f"{source} 未提供任何编号目标（targets/passages 为空）")
    targets: list[dict] = []
    seen: set[str] = set()
    for idx, item in enumerate(raw_targets):
        if not isinstance(item, dict):
            raise CaseError("E_TARGET", f"{source} 第 {idx + 1} 个目标不是对象")
        raw_id = _pick(item, ("id", "target_id", "targetId", "label", "target", "name", "key", "code"))
        tid = str(raw_id).strip().upper() if raw_id is not None else ""
        if not TARGET_ID_RE.match(tid):
            raise CaseError("E_TARGET", f"{source} 第 {idx + 1} 个目标的编号非法: {raw_id!r}（应形如 E01）")
        if tid in seen:
            raise CaseError("E_DUPLICATE", f"{source} 中目标编号重复: {tid}")
        seen.add(tid)
        raw_text = _pick(item, ("paragraph", "text", "original", "passage", "source", "body", "original_text", "source_text"))
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise CaseError("E_TARGET", f"{source} 目标 {tid} 缺少段落文本（paragraph/text）")
        raw_plain, mark_hls = _strip_mark(raw_text)
        paragraph = _clean_text(raw_plain)
        highlights: list[str] = []
        for hl in mark_hls + _highlight_list(_pick(item, ("highlights", "highlight", "highlighted", "marked", "spans", "marks", "highlight_spans"))):
            if hl in paragraph or (_squash(hl) and _squash(hl) in _squash(paragraph)):
                highlights.append(hl)
            else:
                warnings.append(f"W_HIGHLIGHT: 目标 {tid} 的高亮片段未在段落中逐字出现，已忽略该定位: {hl[:24]}")
        locked = _highlight_list(_pick(item, ("locked", "locked_segments", "fixed", "must_keep")))
        note = _pick(item, ("note", "edit_note", "requirement", "instruction", "goal", "brief", "note_zh", "brief_note", "requirement_text"), "")
        if not note and tid in notes:
            note = notes[tid]
        targets.append({
            "id": tid,
            "paragraph": paragraph,
            "highlights": highlights,
            "locked": locked,
            "note": str(note).strip() if note is not None else "",
        })
    _check_ids([t["id"] for t in targets], warnings)
    return targets


def _locked_paragraphs(raw, warnings: list[str]) -> list[dict]:
    out: list[dict] = []
    if raw is None:
        return out
    items = raw if isinstance(raw, list) else [raw]
    for i, item in enumerate(items):
        ref = None
        if isinstance(item, str):
            text = _clean_text(item)
        elif isinstance(item, dict):
            text = _clean_text(str(_pick(item, ("text", "paragraph", "content"), "")))
            ref = _pick(item, ("ref", "id", "label", "name"))
        else:
            warnings.append(f"W_LOCKED: 第 {i + 1} 个锁定段落格式无法识别，已跳过")
            continue
        if text:
            out.append({"ref": str(ref) if ref is not None else f"P{len(out) + 1:02d}", "text": text})
    return out


_TARGET_KEYS = ("targets", "passages", "numbered_targets", "items", "paragraphs", "segments", "edits", "edit_targets")
_NEST_KEYS = ("case", "meta", "metadata", "task", "input", "case_info", "info", "settings", "data", "material", "source",
              "manuscript", "document", "content", "payload")


def _as_target_list(val):
    if isinstance(val, list) and val:
        return val
    if isinstance(val, dict) and val:
        ids = [str(k).strip().upper() for k in val]
        if all(TARGET_ID_RE.match(x) for x in ids):
            out = []
            for k, v in val.items():
                if isinstance(v, str):
                    out.append({"id": k, "paragraph": v})
                elif isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("id", k)
                    out.append(d)
            return out
    return None


def _find_targets(raw, depth: int = 0):
    if not isinstance(raw, dict) or depth > 4:
        return None
    for key in _TARGET_KEYS:
        if key in raw:
            lst = _as_target_list(raw[key])
            if lst:
                return lst
    for key in _NEST_KEYS:
        sub = raw.get(key)
        if isinstance(sub, dict):
            lst = _find_targets(sub, depth + 1)
            if lst:
                return lst
    return None


def _deep_pick(obj, keys, default=None, depth: int = 0):
    if not isinstance(obj, dict) or depth > 4:
        return default
    val = _pick(obj, keys)
    if val is not None:
        return val
    for k in _NEST_KEYS:
        sub = obj.get(k)
        if isinstance(sub, dict):
            v = _deep_pick(sub, keys, None, depth + 1)
            if v is not None:
                return v
    return default


def _normalise_case(raw: dict, source_name: str, source_kind: str, source_sha: str,
                     notes: dict | None = None, case_id_override: str | None = None) -> dict:
    notes = notes or {}
    warnings: list[str] = []
    raw_id = case_id_override or _deep_pick(raw, ("case_id", "caseId", "id"))
    case_id = str(raw_id).strip() if raw_id is not None else ""
    if not case_id and isinstance(notes.get("_case_id"), str):
        case_id = notes["_case_id"].strip()
    if not case_id:
        raise CaseError("E_INPUT", "输入缺少 case_id（可在输入 JSON 提供 case_id 或用 --case-id 指定）")
    title = _deep_pick(raw, ("title", "manuscript_title"), "")
    instructions = _deep_pick(raw, ("instructions", "instruction", "task", "edit_requirements", "brief", "task_instruction"), "")
    notes = _derive_notes(str(instructions), notes)
    raw_targets = _find_targets(raw)
    targets = _normalise_targets(raw_targets, notes, warnings, "输入文件")
    locked = _locked_paragraphs(_deep_pick(raw, ("locked_paragraphs", "locked_context", "context", "readonly")), warnings)
    all_text = " ".join([str(title), str(instructions)] + [t["paragraph"] for t in targets])
    language = _norm_lang(_deep_pick(raw, ("language", "lang"))) or infer_language(all_text)
    return {
        "case_id": case_id,
        "language": language,
        "title": str(title).strip(),
        "instructions": str(instructions).strip(),
        "source": {"kind": source_kind, "name": source_name, "sha256": source_sha},
        "targets": targets,
        "locked_paragraphs": locked,
        "warnings": warnings,
    }


def _docx_paragraphs(document_xml: bytes) -> list[dict]:
    try:
        root = ET.fromstring(document_xml)
    except ET.ParseError as exc:
        raise CaseError("E_DOCX", f"word/document.xml 无法解析: {exc}") from exc
    paras: list[dict] = []
    for p in root.iter(W_NS + "p"):
        parts: list[str] = []
        hl_spans: list[tuple[int, int]] = []
        cursor = 0
        for r in p.iter(W_NS + "r"):
            rpr = r.find(W_NS + "rPr")
            marked = False
            if rpr is not None:
                h = rpr.find(W_NS + "highlight")
                if h is not None and (h.get(W_NS + "val") or "").lower() in HL_VALUES:
                    marked = True
                shd = rpr.find(W_NS + "shd")
                if shd is not None and (shd.get(W_NS + "fill") or "").lower() in SHADE_VALUES:
                    marked = True
            chunk: list[str] = []
            for node in list(r):
                if node.tag == W_NS + "t":
                    chunk.append(node.text or "")
                elif node.tag == W_NS + "tab":
                    chunk.append("\t")
                elif node.tag in (W_NS + "br", W_NS + "cr"):
                    chunk.append("\n")
            text = "".join(chunk)
            if not text:
                continue
            start = cursor
            parts.append(text)
            cursor += len(text)
            if marked:
                if hl_spans and hl_spans[-1][1] == start:
                    hl_spans[-1] = (hl_spans[-1][0], cursor)
                else:
                    hl_spans.append((start, cursor))
        full = "".join(parts)
        spans = [(a, b) for a, b in hl_spans if full[a:b].strip()]
        paras.append({"text": full, "spans": spans})
    return paras


def _load_docx(path: Path, data: bytes, notes: dict, case_id_override: str | None,
               source_name: str) -> dict:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if "word/document.xml" not in set(zf.namelist()):
                raise CaseError("E_DOCX", f"{source_name} 缺少 word/document.xml，不是有效的 docx")
            doc_xml = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise CaseError("E_DOCX", f"{source_name} 无法作为 docx（zip）打开: {exc}") from exc
    paras = _docx_paragraphs(doc_xml)
    notes = _derive_notes(str(notes.get("_instructions", "")), notes)
    warnings: list[str] = []
    targets: list[dict] = []
    locked: list[dict] = []
    any_highlight = False
    for para in paras:
        raw = para["text"]
        text = _clean_text(raw)
        if not text:
            continue
        m = ID_RE.match(text)
        if m:
            tid = m.group(1).upper()
            body = _clean_text(text[m.end():])
            if not body:
                raise CaseError("E_TARGET", f"docx 目标 {tid} 段落只有编号、没有正文")
            pieces: list[str] = []
            for a, b in para["spans"]:
                piece = raw[a:b].strip()
                if piece and piece in body and piece not in pieces:
                    pieces.append(piece)
            if pieces:
                any_highlight = True
            else:
                warnings.append(f"W_NO_HIGHLIGHT: docx 目标 {tid} 未检测到黄色高亮（或高亮与段落不连续），已按整段处理")
            targets.append({
                "id": tid,
                "paragraph": body,
                "highlights": pieces,
                "locked": [],
                "note": str(notes.get(tid, "")).strip(),
            })
        else:
            locked.append({"ref": f"P{len(locked) + 1:02d}", "text": text})
    if not targets:
        raise CaseError("E_NO_TARGET", f"{source_name} 中未找到以 E01… 编号开头的段落；请核对编号位置或改用 JSON 输入")
    if not any_highlight:
        warnings.append("W_NO_HIGHLIGHT_ALL: docx 中未检测到黄色高亮，全部编号段落按整段处理")
    _check_ids([t["id"] for t in targets], warnings)
    all_text = " ".join(t["paragraph"] for t in targets)
    case_id = case_id_override or str(notes.get("_case_id") or "").strip() or path.stem
    return {
        "case_id": case_id,
        "language": _norm_lang(notes.get("_language")) or infer_language(all_text),
        "title": str(notes.get("_title", "")).strip(),
        "instructions": str(notes.get("_instructions", "")).strip(),
        "source": {"kind": "docx", "name": source_name, "sha256": sha256_bytes(data)},
        "targets": targets,
        "locked_paragraphs": locked,
        "warnings": warnings,
    }


def _load_text(path: Path, data: bytes, notes: dict, case_id_override: str | None,
               source_name: str) -> dict:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CaseError("E_ENCODING", f"{source_name} 不是合法的 UTF-8 文本: {exc}") from exc
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    notes = _derive_notes(str(notes.get("_instructions", "")), notes)
    case_id = case_id_override
    targets: list[dict] = []
    locked: list[dict] = []
    warnings: list[str] = []
    for block in blocks:
        if block.startswith("case_id:"):
            if not case_id:
                case_id = block.split(":", 1)[1].strip()
            continue
        flat = re.sub(r"\s*\n\s*", " ", block).strip()
        highlights: list[str] = []

        def _collect(match, bucket=highlights):
            inner = match.group(1) if match.group(1) is not None else match.group(2)
            bucket.append(inner.strip())
            return inner

        plain = _clean_text(MARK_RE.sub(_collect, flat))
        m = ID_RE.match(plain)
        if m:
            tid = m.group(1).upper()
            body = _clean_text(plain[m.end():])
            if not body:
                raise CaseError("E_TARGET", f"{source_name} 目标 {tid} 只有编号、没有正文")
            kept = [h for h in highlights if h and h in body]
            if len(kept) != len(highlights):
                warnings.append(f"W_HIGHLIGHT: 目标 {tid} 有高亮片段落在编号前缀外或未能逐字匹配，已忽略")
            targets.append({
                "id": tid,
                "paragraph": body,
                "highlights": kept,
                "locked": [],
                "note": str(notes.get(tid, "")).strip(),
            })
        else:
            locked.append({"ref": f"P{len(locked) + 1:02d}", "text": plain})
    if not targets:
        raise CaseError("E_NO_TARGET", f"{source_name} 未找到以 [E01]/E01: 等编号开头的段落")
    _check_ids([t["id"] for t in targets], warnings)
    all_text = " ".join(t["paragraph"] for t in targets)
    final_id = case_id or str(notes.get("_case_id") or "").strip() or path.stem
    return {
        "case_id": final_id,
        "language": _norm_lang(notes.get("_language")) or infer_language(all_text),
        "title": str(notes.get("_title", "")).strip(),
        "instructions": str(notes.get("_instructions", "")).strip(),
        "source": {"kind": "text", "name": source_name, "sha256": sha256_bytes(data)},
        "targets": targets,
        "locked_paragraphs": locked,
        "warnings": warnings,
    }


_META_KEYS = {
    "CASE_ID": "_case_id", "LANGUAGE": "_language", "TITLE": "_title", "INSTRUCTIONS": "_instructions",
}


def _norm_notes(raw: dict) -> dict:
    out: dict = {}
    for k, v in raw.items():
        key = str(k).strip()
        up = key.upper().lstrip("_")
        if up in _META_KEYS:
            out[_META_KEYS[up]] = v
        elif key.startswith("_"):
            out[key.lower()] = v
        else:
            out[up] = v
    return out


def load_notes(notes) -> dict:
    if notes is None:
        return {}
    if isinstance(notes, dict):
        return _norm_notes(notes)
    p = Path(notes)
    if not p.is_file():
        raise CaseError("E_FILE", f"找不到备注文件: {p.name}")
    raw = load_json_file(p)
    if not isinstance(raw, dict):
        raise CaseError("E_NOTES", f"备注文件必须是 JSON 对象: {p.name}")
    return _norm_notes(raw)


def load_json_file(path):
    p = Path(path)
    if not p.exists():
        raise CaseError("E_FILE", f"找不到文件: {p.name}")
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise CaseError("E_FILE", f"无法读取 {p.name}: {exc.strerror or exc}") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CaseError("E_ENCODING", f"{p.name} 不是合法的 UTF-8: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CaseError("E_JSON", f"{p.name} JSON 解析失败（第 {exc.lineno} 行）: {exc.msg}") from exc


_WRAPPER_KEYS = ("docx", "docx_path", "word", "word_file", "document", "document_path", "manuscript", "manuscript_path",
                 "source_file", "input_file", "file", "files", "materials", "attachments", "documents", "path")
_NOTE_KEYS = ("notes", "target_notes", "edit_notes", "case_notes", "requirements", "note_map")
_SUPPORTED_INPUT = (".docx", ".md", ".markdown", ".txt")


def _ref_strings(value) -> list[str]:
    out: list[str] = []
    if isinstance(value, str):
        if value.strip():
            out.append(value.strip())
    elif isinstance(value, dict):
        for k in ("path", "file", "filename", "name", "docx", "document", "href", "src", "file_path", "source"):
            if k in value:
                out.extend(_ref_strings(value[k]))
    elif isinstance(value, list):
        for item in value:
            out.extend(_ref_strings(item))
    return out


def _wrapper_refs(raw: dict, depth: int = 0) -> list[str]:
    if not isinstance(raw, dict) or depth > 4:
        return []
    for key in _WRAPPER_KEYS:
        if key in raw:
            refs = [r for r in _ref_strings(raw[key]) if Path(r).suffix.lower() in _SUPPORTED_INPUT]
            if refs:
                return refs
    for key in _NEST_KEYS + ("files", "attachments", "materials"):
        sub = raw.get(key)
        if isinstance(sub, dict):
            refs = _wrapper_refs(sub, depth + 1)
            if refs:
                return refs
    return []


def _wrapper_extras(raw: dict, note_map: dict) -> dict:
    out = dict(note_map)
    for key in _NOTE_KEYS:
        val = raw.get(key)
        if isinstance(val, dict):
            for k, v in _norm_notes(val).items():
                out.setdefault(k, v)
    meta = (("_case_id", ("case_id", "caseId", "id")), ("_language", ("language", "lang")),
            ("_title", ("title", "manuscript_title")),
            ("_instructions", ("instructions", "instruction", "task", "edit_requirements", "brief", "task_instruction", "description")))
    for meta_key, aliases in meta:
        if meta_key not in out:
            val = _deep_pick(raw, aliases)
            if val is not None:
                out[meta_key] = val
    return out


def _load_wrapper(p: Path, raw: dict, refs: list[str], note_map: dict, case_id: str | None) -> dict:
    extras = _wrapper_extras(raw, note_map)
    wrapper_warnings = []
    if len(refs) > 1:
        wrapper_warnings.append(f"W_WRAPPER_MULTI: 包装 JSON 列出多个材料（{', '.join(refs)}），默认使用第一个可解析文件 {refs[0]}")
    last_err: CaseError | None = None
    for ref in refs:
        cand = Path(ref)
        if not cand.is_absolute():
            cand = p.parent / ref
        if not cand.is_file():
            alt = p.parent / Path(ref).name
            if alt.is_file():
                cand = alt
            else:
                hits = sorted(x for x in p.parent.rglob(Path(ref).name) if x.is_file())
                if hits:
                    cand = hits[0]
        if not cand.is_file():
            last_err = CaseError("E_FILE", f"包装 JSON 引用的材料不存在: {ref}")
            continue
        try:
            data = cand.read_bytes()
        except OSError as exc:
            last_err = CaseError("E_FILE", f"无法读取 {cand.name}: {exc.strerror or exc}")
            continue
        suffix = cand.suffix.lower()
        if suffix == ".docx":
            case = _load_docx(cand, data, extras, case_id, cand.name)
        else:
            case = _load_text(cand, data, extras, case_id, cand.name)
        case["source"]["wrapper"] = p.name
        case["warnings"].extend(wrapper_warnings)
        return case
    raise last_err or CaseError("E_INPUT", f"{p.name} 未提供可解析的引用材料（docx/md/txt）")


def load_case(path, notes=None, case_id=None) -> dict:
    p = Path(path)
    if not p.exists():
        raise CaseError("E_FILE", f"找不到输入文件: {p.name}")
    if p.is_dir():
        raise CaseError("E_FILE", f"输入路径是目录而不是文件: {p.name}")
    try:
        data = p.read_bytes()
    except OSError as exc:
        raise CaseError("E_FILE", f"无法读取 {p.name}: {exc.strerror or exc}") from exc
    note_map = load_notes(notes)
    suffix = p.suffix.lower()
    if suffix == ".json":
        try:
            raw = json.loads(data.decode("utf-8-sig"))
        except UnicodeDecodeError as exc:
            raise CaseError("E_ENCODING", f"{p.name} 不是合法的 UTF-8: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise CaseError("E_JSON", f"{p.name} JSON 解析失败（第 {exc.lineno} 行）: {exc.msg}") from exc
        if not isinstance(raw, dict):
            raise CaseError("E_INPUT", f"{p.name} 顶层必须是 JSON 对象")
        if not _find_targets(raw):
            refs = _wrapper_refs(raw)
            if refs:
                return _load_wrapper(p, raw, refs, note_map, case_id)
        return _normalise_case(raw, p.name, "json", sha256_bytes(data), note_map, case_id)
    if suffix == ".docx":
        return _load_docx(p, data, note_map, case_id, p.name)
    if suffix in {".md", ".markdown", ".txt"}:
        return _load_text(p, data, note_map, case_id, p.name)
    raise CaseError("E_FORMAT", f"不支持的输入类型 {suffix or '(无扩展名)'}；支持 .json、.docx、.md、.txt")


def load_drafts(source, case_id: str | None = None) -> dict:
    if isinstance(source, dict):
        raw = source
        name = "内存草稿"
    else:
        p = Path(source)
        if not p.exists():
            raise CaseError("E_FILE", f"找不到草稿文件: {p.name}")
        raw = load_json_file(p)
        name = p.name
    if not isinstance(raw, dict):
        raise CaseError("E_DRAFTS", f"{name} 顶层必须是 JSON 对象")
    if case_id and case_id in raw and isinstance(raw[case_id], dict):
        raw = raw[case_id]
    elif "drafts" in raw and isinstance(raw["drafts"], dict):
        raw = raw["drafts"]
    elif raw and all(isinstance(v, dict) for v in raw.values()):
        flat_ids = [str(k).upper() for k in raw]
        if not any(TARGET_ID_RE.match(k) for k in flat_ids):
            if case_id:
                raise CaseError("E_DRAFTS", f"草稿文件 {name} 中没有 case_id={case_id} 的条目")
            if len(raw) == 1:
                raw = next(iter(raw.values()))
            else:
                raise CaseError("E_DRAFTS", f"草稿文件 {name} 含多个案例，请用 --case-id 或按 {{案例: {{编号: 文本}}}} 提供")
    out: dict[str, str] = {}
    for k, v in raw.items():
        key = str(k).strip().upper()
        if isinstance(v, dict):
            v = _pick(v, ("rewrite", "text", "draft", "replacement"), "")
        if isinstance(v, str):
            out[key] = v
    if not out:
        raise CaseError("E_DRAFTS", f"{name} 中没有可用的改写文本（应为 {{目标编号: 改写文本}}）")
    return out


def write_json(obj, path) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=1) + "\n"
    p.write_text(text, encoding="utf-8", newline="\n")
    return str(p)


def brief_case(case: dict) -> str:
    lines = [
        f"case_id: {case['case_id']}",
        f"语言: {case['language']} | 来源: {case['source']['kind']} {case['source']['name']} | sha256={case['source']['sha256'][:12]}",
        f"编号目标: {len(case['targets'])} 个 [{' '.join(t['id'] for t in case['targets'])}]",
        f"锁定段落（只读）: {len(case['locked_paragraphs'])} 段",
    ]
    for t in case["targets"]:
        hl = "；".join(t["highlights"]) if t["highlights"] else "（未标出高亮，按整段处理）"
        note = t["note"] or "（无编辑说明）"
        lines.append(f"  {t['id']}: {len(t['paragraph'])} 字 | 高亮: {hl} | 编辑要求: {note}")
    for w in case["warnings"]:
        lines.append("警告 " + w)
    return "\n".join(lines)


DEFAULT_POLICY = {
    "policy_version": "rw-policy-v3",
    "keep_threshold": 8.0,
    "keep_hint_threshold": 18.0,
    "min_tell_drop_ratio": 0.2,
    "length_ratio_min": 0.45,
    "length_ratio_max": 1.4,
    "content_recall_min": 0.5,
    "masked_recall_min": 0.55,
    "edit_map_limit": 40,
    "extra_terms": [],
    "status_vocabulary": ["成功", "部分完成", "无法判断", "失败"],
}
_POLICY_NUMBERS = {"keep_threshold", "keep_hint_threshold", "min_tell_drop_ratio", "length_ratio_min", "length_ratio_max", "content_recall_min", "masked_recall_min", "edit_map_limit"}


def load_policy(source=None) -> dict:
    pol = dict(DEFAULT_POLICY)
    pol["extra_terms"] = []
    pol["status_vocabulary"] = list(DEFAULT_POLICY["status_vocabulary"])
    if source is None:
        return pol
    if isinstance(source, dict):
        raw = source
    else:
        raw = load_json_file(source)
    if not isinstance(raw, dict):
        raise CaseError("E_POLICY", "策略配置必须是 JSON 对象")
    for key, val in raw.items():
        if key in {"policy_version", "notes"}:
            pol[key] = str(val)
        elif key in _POLICY_NUMBERS:
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                raise CaseError("E_POLICY", f"策略项 {key} 必须是数字")
            pol[key] = float(val)
        elif key == "extra_terms":
            if not isinstance(val, list):
                raise CaseError("E_POLICY", "策略项 extra_terms 必须是字符串数组")
            pol[key] = [str(x) for x in val if str(x).strip()]
        elif key == "status_vocabulary":
            if not isinstance(val, list) or not val:
                raise CaseError("E_POLICY", "策略项 status_vocabulary 必须是非空数组")
            pol[key] = [str(x) for x in val]
    return pol
