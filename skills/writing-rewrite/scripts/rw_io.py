"""Input loading and normalization for the fidelity rewrite workbench."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
STRICT_W_NS = "{http://purl.oclc.org/ooxml/wordprocessingml/main}"
ID_RE = re.compile(
    r"^\s*(?:[*_#>\s]*)(?:(?:目标|编号|条目|段落|Passage|Target|Item)\s*)?(?:【|\[|（|\()?\s*([Ee][-_]?\d{1,3})\s*(?:】|\]|）|\))?\s*[*_]*\s*[｜|：:、.\-—]?\s*")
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


def _local(tag) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _wattr(node, name: str) -> str:
    for k, v in getattr(node, "attrib", {}).items():
        if _local(k) == name:
            return str(v)
    return ""


def _tid(raw) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(raw).upper())


def _as_text(val) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, list):
        return " ".join(x for x in (_as_text(v).strip() for v in val) if x)
    if isinstance(val, dict):
        return " ".join(x for x in (_as_text(v).strip() for v in val.values()) if x)
    return str(val)


def _note_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, dict):
        picked = _pick(v, ("note", "text", "instruction", "requirement", "comment", "description", "说明", "要求"))
        if picked is not None:
            return _as_text(picked).strip()
        return _as_text(v).strip()
    if isinstance(v, list):
        return _as_text(v).strip()
    return str(v).strip()


def _is_mark_fill(fill) -> bool:
    f = str(fill or "").strip().lower().lstrip("#")
    if not f:
        return False
    if f in SHADE_VALUES:
        return True
    if len(f) == 6 and all(c in "0123456789abcdef" for c in f):
        try:
            r, g, b = int(f[0:2], 16), int(f[2:4], 16), int(f[4:6], 16)
        except ValueError:
            return False
        return r >= 0xB4 and g >= 0xB4 and b <= 0xA0 and abs(r - g) <= 0x50
    return False


def normalize_language(value) -> str | None:
    return _norm_lang(value)


def derive_notes(instructions: str, notes: dict) -> dict:
    return _derive_notes(instructions, notes)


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
        ids = [m.upper() for m in re.findall(r"\b[Ee]\d{1,3}\b", seg)]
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
                     notes: dict | None = None, case_id_override: str | None = None,
                     fallback_id: str | None = None) -> dict:
    notes = notes or {}
    warnings: list[str] = []
    raw_id = case_id_override or _deep_pick(raw, ("case_id", "caseId", "id"))
    case_id = str(raw_id).strip() if raw_id is not None else ""
    if not case_id and isinstance(notes.get("_case_id"), str):
        case_id = notes["_case_id"].strip()
    if not case_id and fallback_id:
        case_id = str(fallback_id).strip()
    if not case_id:
        raise CaseError("E_INPUT", "输入缺少 case_id（可在输入 JSON 提供 case_id 或用 --case-id 指定）")
    title = _as_text(_deep_pick(raw, ("title", "manuscript_title"), "")).strip()
    instructions = _as_text(_deep_pick(raw, ("instructions", "instruction", "task", "edit_requirements", "brief", "task_instruction", "description", "说明"), "")).strip()
    notes = _derive_notes(instructions, notes)
    raw_targets = _find_targets(raw)
    targets = _normalise_targets(raw_targets, notes, warnings, "输入文件")
    locked = _locked_paragraphs(_deep_pick(raw, ("locked_paragraphs", "locked_context", "context", "readonly", "locked", "context_paragraphs")), warnings)
    all_text = " ".join([title, instructions] + [t["paragraph"] for t in targets])
    language = _norm_lang(_deep_pick(raw, ("language", "lang"))) or infer_language(all_text)
    return {
        "case_id": case_id,
        "language": language,
        "title": title,
        "instructions": instructions,
        "source": {"kind": source_kind, "name": source_name, "sha256": source_sha},
        "targets": targets,
        "locked_paragraphs": locked,
        "warnings": warnings,
    }


def _run_marked(rpr) -> bool:
    if rpr is None:
        return False
    for node in rpr.iter():
        name = _local(node.tag)
        if name == "highlight" and _wattr(node, "val").strip().lower() in HL_VALUES:
            return True
        if name == "shd" and _is_mark_fill(_wattr(node, "fill")):
            return True
    return False


_PARA_SKIP = {"pPr", "drawing", "pict", "object", "txbxContent", "del", "moveFrom",
              "footnoteReference", "endnoteReference"}


def _collect_paragraphs(node, out: list) -> None:
    if _local(node.tag) == "p":
        out.append(node)
        return
    for child in list(node):
        _collect_paragraphs(child, out)


def _iter_runs(node):
    for child in list(node):
        name = _local(child.tag)
        if name in _PARA_SKIP:
            continue
        if name == "r":
            yield child
            continue
        yield from _iter_runs(child)


def _docx_paragraphs(document_xml: bytes) -> list[dict]:
    try:
        root = ET.fromstring(document_xml)
    except ET.ParseError as exc:
        raise CaseError("E_DOCX", f"word/document.xml 无法解析: {exc}") from exc
    nodes: list = []
    _collect_paragraphs(root, nodes)
    paras: list[dict] = []
    for p in nodes:
        para_marked = False
        for child in list(p):
            if _local(child.tag) == "pPr":
                for node in child.iter():
                    if _local(node.tag) == "rPr" and _run_marked(node):
                        para_marked = True
                        break
        parts: list[str] = []
        hl_spans: list[tuple[int, int]] = []
        cursor = 0
        for r in _iter_runs(p):
            rpr = None
            for child in list(r):
                if _local(child.tag) == "rPr":
                    rpr = child
                    break
            marked = para_marked or _run_marked(rpr)
            chunk: list[str] = []
            for node in list(r):
                name = _local(node.tag)
                if name == "t":
                    chunk.append(node.text or "")
                elif name == "tab":
                    chunk.append("\t")
                elif name in ("br", "cr"):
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
               source_name: str, fallback_id: str | None = None) -> dict:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if "word/document.xml" not in set(zf.namelist()):
                raise CaseError("E_DOCX", f"{source_name} 缺少 word/document.xml，不是有效的 docx")
            doc_xml = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise CaseError("E_DOCX", f"{source_name} 无法作为 docx（zip）打开: {exc}") from exc
    except OSError as exc:
        raise CaseError("E_DOCX", f"{source_name} 读取 docx 失败: {exc}") from exc
    paras = _docx_paragraphs(doc_xml)
    notes = _derive_notes(_as_text(notes.get("_instructions", "")), notes)
    warnings: list[str] = []
    targets: list[dict] = []
    locked: list[dict] = []
    any_highlight = False
    items = [(para["text"], para["spans"]) for para in paras if _clean_text(para["text"])]
    idx = 0
    while idx < len(items):
        raw, spans = items[idx]
        text = _clean_text(raw)
        idx += 1
        m = ID_RE.match(text)
        if not m:
            locked.append({"ref": f"P{len(locked) + 1:02d}", "text": text})
            continue
        tid = _tid(m.group(1))
        body = _clean_text(text[m.end():])
        if not body and idx < len(items):
            nxt_raw, nxt_spans = items[idx]
            nxt_text = _clean_text(nxt_raw)
            if nxt_text and not ID_RE.match(nxt_text):
                raw, spans, body = nxt_raw, nxt_spans, nxt_text
                idx += 1
        if not body:
            raise CaseError("E_TARGET", f"docx 目标 {tid} 段落只有编号、没有正文")
        pieces: list[str] = []
        for a, b in spans:
            piece = raw[a:b].strip()
            if piece and piece not in body:
                pm = ID_RE.match(_clean_text(piece))
                if pm:
                    trimmed = _clean_text(_clean_text(piece)[pm.end():])
                    if trimmed and trimmed in body:
                        piece = trimmed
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
            "note": _note_text(notes.get(tid, "")),
        })
    if not targets:
        raise CaseError("E_NO_TARGET", f"{source_name} 中未找到以 E01… 编号开头的段落；请核对编号位置或改用 JSON 输入")
    if not any_highlight:
        warnings.append("W_NO_HIGHLIGHT_ALL: docx 中未检测到黄色高亮，全部编号段落按整段处理")
    _check_ids([t["id"] for t in targets], warnings)
    all_text = " ".join(t["paragraph"] for t in targets)
    case_id = (case_id_override or _note_text(notes.get("_case_id", ""))
               or (str(fallback_id).strip() if fallback_id else "") or path.stem)
    return {
        "case_id": case_id,
        "language": _norm_lang(notes.get("_language")) or infer_language(all_text),
        "title": _as_text(notes.get("_title", "")).strip(),
        "instructions": _as_text(notes.get("_instructions", "")).strip(),
        "source": {"kind": "docx", "name": source_name, "sha256": sha256_bytes(data)},
        "targets": targets,
        "locked_paragraphs": locked,
        "warnings": warnings,
    }


def _load_text(path: Path, data: bytes, notes: dict, case_id_override: str | None,
               source_name: str, fallback_id: str | None = None) -> dict:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CaseError("E_ENCODING", f"{source_name} 不是合法的 UTF-8 文本: {exc}") from exc
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    notes = _derive_notes(_as_text(notes.get("_instructions", "")), notes)
    case_id = case_id_override
    targets: list[dict] = []
    locked: list[dict] = []
    warnings: list[str] = []
    idx = 0
    while idx < len(blocks):
        block = blocks[idx]
        idx += 1
        meta = re.match(r"^\s*case[_-]?id\s*[:：]\s*(.+)$", block, re.I)
        if meta:
            if not case_id:
                case_id = meta.group(1).strip()
            continue
        flat = re.sub(r"\s*\n\s*", " ", block).strip()
        highlights: list[str] = []

        def _collect(match, bucket=highlights):
            inner = match.group(1) if match.group(1) is not None else match.group(2)
            bucket.append(inner.strip())
            return inner

        plain = _clean_text(MARK_RE.sub(_collect, flat))
        m = ID_RE.match(plain)
        if not m:
            locked.append({"ref": f"P{len(locked) + 1:02d}", "text": plain})
            continue
        tid = _tid(m.group(1))
        body = _clean_text(plain[m.end():])
        if not body and idx < len(blocks):
            nxt = blocks[idx]
            if not re.match(r"^\s*case[_-]?id\s*[:：]", nxt, re.I):
                nxt_flat = _clean_text(re.sub(r"\s*\n\s*", " ", nxt).strip())
                if nxt_flat and not ID_RE.match(nxt_flat):
                    highlights.clear()
                    body = _clean_text(MARK_RE.sub(_collect, nxt_flat))
                    idx += 1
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
            "note": _note_text(notes.get(tid, "")),
        })
    if not targets:
        raise CaseError("E_NO_TARGET", f"{source_name} 未找到以 [E01]/E01: 等编号开头的段落")
    _check_ids([t["id"] for t in targets], warnings)
    all_text = " ".join(t["paragraph"] for t in targets)
    final_id = (case_id or _note_text(notes.get("_case_id", ""))
                or (str(fallback_id).strip() if fallback_id else "") or path.stem)
    return {
        "case_id": final_id,
        "language": _norm_lang(notes.get("_language")) or infer_language(all_text),
        "title": _as_text(notes.get("_title", "")).strip(),
        "instructions": _as_text(notes.get("_instructions", "")).strip(),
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
        elif re.match(r"^[Ee][-_]?\d{1,3}$", key):
            out[_tid(key)] = _note_text(v)
        else:
            out[up] = _note_text(v) if isinstance(v, (dict, list)) else v
    return out


def _notes_map(val) -> dict:
    if isinstance(val, dict):
        return _norm_notes(val)
    out: dict = {}
    if isinstance(val, list):
        for item in val:
            if not isinstance(item, dict):
                continue
            tid = _pick(item, ("id", "target", "target_id", "targetId", "para", "paragraph", "paragraph_id", "ref", "编号", "目标"))
            note = _pick(item, ("note", "text", "requirement", "instruction", "comment", "brief", "说明", "要求", "编辑说明"))
            if tid is not None and note is not None:
                k = _tid(tid) if re.match(r"^\s*[Ee][-_]?\d{1,3}\s*$", str(tid)) else str(tid).strip()
                out[k] = _note_text(note)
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


_WRAPPER_KEYS = ("docx", "docx_path", "word_file", "word_docx", "docx_file", "case_docx", "manuscript_docx",
                 "word", "document", "document_path", "manuscript", "manuscript_path", "source_file", "input_file",
                 "file", "file_path", "path", "files", "materials", "attachments", "documents", "primary")
_NOTE_KEYS = ("notes", "target_notes", "edit_notes", "case_notes", "requirements", "note_map", "note", "edit_note",
              "editing_notes", "target_requirements", "paragraph_notes", "instructions_by_target", "per_target_notes",
              "comments", "requirements_by_target")
_SUPPORTED_INPUT = (".docx", ".md", ".markdown", ".txt", ".text")


def _ref_strings(value) -> list[str]:
    out: list[str] = []
    if isinstance(value, str):
        if value.strip():
            out.append(value.strip())
    elif isinstance(value, dict):
        for k in ("path", "file", "filename", "name", "docx", "document", "href", "src", "file_path", "source",
                  "local_path", "relative_path", "file_name", "filepath"):
            if k in value:
                out.extend(_ref_strings(value[k]))
    elif isinstance(value, list):
        for item in value:
            out.extend(_ref_strings(item))
    return out


def _generic_refs(raw, depth: int = 0) -> list[str]:
    out: list[str] = []
    if depth > 6:
        return out
    if isinstance(raw, str):
        s = raw.strip()
        if 0 < len(s) <= 220 and "\n" not in s and "://" not in s and Path(s).suffix.lower() in _SUPPORTED_INPUT:
            out.append(s)
    elif isinstance(raw, dict):
        for v in raw.values():
            out.extend(_generic_refs(v, depth + 1))
    elif isinstance(raw, list):
        for v in raw:
            out.extend(_generic_refs(v, depth + 1))
    return out


def _dedup(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out


def _wrapper_refs(raw: dict, depth: int = 0) -> list[str]:
    if not isinstance(raw, dict) or depth > 4:
        return []
    for key in _WRAPPER_KEYS:
        if key in raw:
            refs = [r for r in _ref_strings(raw[key]) if Path(r).suffix.lower() in _SUPPORTED_INPUT]
            if refs:
                return _dedup(refs)
    for key in _NEST_KEYS + ("files", "attachments", "materials", "entry", "main"):
        sub = raw.get(key)
        if isinstance(sub, dict):
            refs = _wrapper_refs(sub, depth + 1)
            if refs:
                return refs
    return _dedup(_generic_refs(raw))


_EXPLICIT_CONTRACT_KEYS = ("output_contract", "outputContract", "output_schema", "output_requirements",
                           "required_outputs", "required_fields", "output_fields", "result_contract", "output_spec")
_LOOSE_CONTRACT_KEYS = ("contract", "deliverables_spec")
_FIELD_NAME_KEYS = ("name", "field", "key", "id", "path", "title", "字段", "字段名")
_FIELD_TYPE_KEYS = ("type", "types", "dtype", "value_type", "data_type", "类型")
_FIELD_DESC_KEYS = ("desc", "description", "requirement", "note", "notes", "detail", "说明", "要求")
_FIELD_SKIP_KEYS = {"type", "types", "dtype", "value_type", "data_type", "类型", "description", "desc",
                    "required", "must", "optional", "必要", "必需", "version", "schema", "name", "title",
                    "$schema", "additionalproperties", "properties", "fields", "children", "items", "members",
                    "subfields"}
_KNOWN_OUTER_FIELDS = {"case_id", "result", "evidence", "status", "status_detail", "uncertainties"}
_REQ_NAMES = ("output-requirements.md", "output_requirements.md", "output-requirements.txt", "output_requirements.txt")


def _norm_type(t) -> str | None:
    if isinstance(t, list):
        t = "|".join(str(x) for x in t)
    if not isinstance(t, str):
        return None
    s = t.strip().lower()
    if not s:
        return None
    if any(k in s for k in ("array", "list", "数组", "[]", "sequence", "列表")):
        return "array"
    if any(k in s for k in ("object", "dict", "map", "对象", "mapping")):
        return "object"
    if any(k in s for k in ("bool", "布尔")):
        return "boolean"
    if any(k in s for k in ("int", "number", "float", "数字", "数值")):
        return "number"
    if any(k in s for k in ("string", "str", "text", "字符串", "文本")):
        return "string"
    return None


def _contract_field(name, spec, depth: int = 0) -> dict:
    ftype = None
    desc = ""
    required = True
    children: list[dict] = []
    if isinstance(spec, str):
        ftype = _norm_type(spec)
        if ftype is None and spec.strip():
            desc = spec.strip()[:200]
    elif isinstance(spec, dict):
        low = {str(k).lower() for k in spec}
        if depth < 4 and not (low & _FIELD_SKIP_KEYS):
            for k, v in spec.items():
                children.append(_contract_field(str(k), v, depth + 1))
            ftype = "object"
        else:
            ftype = _norm_type(_pick(spec, _FIELD_TYPE_KEYS))
            desc = _as_text(_pick(spec, _FIELD_DESC_KEYS, "")).strip()[:200]
            req = _pick(spec, ("required", "must", "必要", "必需"))
            if isinstance(req, bool):
                required = req
            sub = _pick(spec, ("properties", "fields", "children", "items", "members", "subfields", "schema"))
            if isinstance(sub, dict):
                for k, v in sub.items():
                    if str(k).lower() in _FIELD_SKIP_KEYS:
                        continue
                    children.append(_contract_field(str(k), v, depth + 1))
                if ftype is None:
                    ftype = "object"
            elif isinstance(sub, list):
                for item in sub:
                    children.extend(_contract_list(item, depth + 1))
    elif isinstance(spec, list):
        for item in spec:
            children.extend(_contract_list(item, depth + 1))
        ftype = "array"
    return {"name": str(name).strip(), "type": ftype, "description": desc, "required": required, "children": children}


def _contract_list(item, depth: int = 0) -> list[dict]:
    out: list[dict] = []
    if isinstance(item, str):
        name = item.strip().strip("`\"'")
        if name and name.lower() not in _FIELD_SKIP_KEYS:
            out.append(_contract_field(name, None, depth))
    elif isinstance(item, dict):
        name = _pick(item, _FIELD_NAME_KEYS)
        if name is not None:
            out.append(_contract_field(name, item, depth))
        else:
            for k, v in item.items():
                if str(k).lower() in _FIELD_SKIP_KEYS:
                    continue
                out.append(_contract_field(str(k), v, depth))
    return out


def _contract_fields_from(value, depth: int = 0) -> list[dict]:
    if depth > 4:
        return []
    if isinstance(value, dict):
        props = _pick(value, ("properties", "fields", "schema", "subfields", "members", "required_fields",
                              "required_outputs", "fields_list", "field_names"))
        types = _pick(value, ("types", "field_types", "type_map", "fields_types"))
        if isinstance(props, (dict, list)):
            if isinstance(props, dict):
                fields = _contract_fields_from(props, depth + 1)
            else:
                fields = [f for item in props for f in _contract_list(item, depth + 1)]
            if isinstance(props, list) and isinstance(types, dict):
                for f in fields:
                    if f.get("type") is None and f["name"] in types:
                        f["type"] = _norm_type(types[f["name"]])
            return [f for f in fields if f.get("name")]
        fields = []
        for k, v in value.items():
            key = str(k).strip()
            if key.lower() in _FIELD_SKIP_KEYS or key.startswith("$"):
                continue
            if not re.match(r"^[A-Za-z_\u4e00-\u9fff][\w\u4e00-\u9fff.\-]*$", key):
                continue
            fields.append(_contract_field(key, v, depth + 1))
        return fields
    if isinstance(value, list):
        return [f for item in value for f in _contract_list(item, depth)]
    if isinstance(value, str):
        out: list[dict] = []
        seen: set[str] = set()
        for m in re.finditer(r"`([^`]{1,64})`", value):
            ident = m.group(1).strip()
            typ = None
            mm = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*[:：]\s*(\S+)$", ident)
            if mm:
                ident, typ = mm.group(1), mm.group(2)
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", ident) or ident in seen or ident.lower() in _FIELD_SKIP_KEYS:
                continue
            seen.add(ident)
            out.append({"name": ident, "type": _norm_type(typ), "description": value.strip()[:160],
                        "required": True, "children": []})
        if not out:
            for name in ("case_id", "result", "evidence", "status", "status_detail", "uncertainties"):
                if re.search(r"(?<![A-Za-z_])" + name + r"(?![A-Za-z_])", value):
                    out.append({"name": name, "type": None, "description": value.strip()[:160],
                                "required": True, "children": []})
        return out
    return []


def _looks_like_contract(fields: list[dict], value) -> bool:
    if not fields:
        return False
    names = {f["name"].lower() for f in fields}
    if names & _KNOWN_OUTER_FIELDS:
        return True
    if isinstance(value, dict):
        if any(isinstance(v, str) and _norm_type(v) for v in value.values()):
            return True
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return True
    return False


def extract_output_contract(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    val = _pick(raw, _EXPLICIT_CONTRACT_KEYS)
    if val is None:
        for key in _NEST_KEYS + ("output", "outputs", "spec", "submission", "result_spec", "requirements", "expected_output"):
            sub = raw.get(key)
            if isinstance(sub, dict) and _pick(sub, _EXPLICIT_CONTRACT_KEYS) is not None:
                val = _pick(sub, _EXPLICIT_CONTRACT_KEYS)
                break
        if val is None:
            val = _deep_pick(raw, _EXPLICIT_CONTRACT_KEYS, None)
    if val is not None:
        fields = [f for f in _contract_fields_from(val) if f.get("name")]
        return {"source": "output_contract", "fields": fields} if fields else None
    loose = _pick(raw, _LOOSE_CONTRACT_KEYS)
    if loose is None:
        loose = _deep_pick(raw, _LOOSE_CONTRACT_KEYS, None)
    if loose is not None:
        fields = [f for f in _contract_fields_from(loose) if f.get("name")]
        if _looks_like_contract(fields, loose):
            return {"source": "output_contract:contract", "fields": fields}
    return None


def find_requirements_doc(path) -> Path | None:
    try:
        cur = Path(path).resolve()
        if cur.suffix or not cur.is_dir():
            cur = cur.parent
    except OSError:
        return None
    for _ in range(3):
        for sub in ("", "common"):
            for name in _REQ_NAMES:
                c = (cur / sub / name) if sub else (cur / name)
                try:
                    if c.is_file():
                        return c
                except OSError:
                    continue
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def requirements_contract(path) -> dict | None:
    try:
        doc = find_requirements_doc(path)
        if doc is None:
            return None
        text = doc.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    known = {"case_id": "string", "result": "object", "evidence": "object", "status": "string",
             "status_detail": "object", "uncertainties": "array"}
    fields: list[dict] = []
    for name, ftype in known.items():
        if re.search(r"(?<![A-Za-z_])" + name + r"(?![A-Za-z_])", text):
            fields.append({"name": name, "type": ftype, "description": f"来自 {doc.name} 的输出要求",
                           "required": True, "children": []})
    if not fields:
        return None
    return {"source": f"requirements:{doc.name}", "fields": fields}


def _wrapper_extras(raw: dict, note_map: dict) -> dict:
    out = dict(note_map)
    for key in _NOTE_KEYS:
        val = raw.get(key)
        if isinstance(val, (dict, list)):
            for k, v in _notes_map(val).items():
                out.setdefault(k, v)
    meta = (("_case_id", ("case_id", "caseId", "id")), ("_language", ("language", "lang")),
            ("_title", ("title", "manuscript_title")),
            ("_instructions", ("instructions", "instruction", "task", "edit_requirements", "brief", "task_instruction", "description", "说明")))
    for meta_key, aliases in meta:
        if meta_key not in out:
            val = _deep_pick(raw, aliases)
            if val is not None:
                out[meta_key] = _as_text(val) if meta_key == "_instructions" else val
    return out


def _decode_b64(value) -> bytes | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    m = re.match(r"^data:[^,]*;base64,(.*)$", s, re.S | re.I)
    if m:
        s = m.group(1)
    s = re.sub(r"\s+", "", s)
    if len(s) < 16:
        return None
    try:
        return base64.b64decode(s + "=" * (-len(s) % 4), validate=False)
    except Exception:
        return None


def _find_base64_docx(raw, depth: int = 0) -> bytes | None:
    if depth > 6:
        return None
    if isinstance(raw, str):
        s = raw.strip()
        if len(s) >= 40 and (s.startswith("UEsDB") or re.match(r"^data:[^,]*wordprocessingml[^,]*;base64,", s, re.I)):
            data = _decode_b64(s)
            if data and data[:4] == b"PK\x03\x04":
                return data
        return None
    if isinstance(raw, dict):
        for v in raw.values():
            hit = _find_base64_docx(v, depth + 1)
            if hit is not None:
                return hit
    elif isinstance(raw, list):
        for v in raw:
            hit = _find_base64_docx(v, depth + 1)
            if hit is not None:
                return hit
    return None


def _resolve_ref(p: Path, ref: str, search_root, name: str) -> Path | None:
    cand = Path(ref)
    if cand.is_absolute():
        return cand if cand.is_file() else None
    bases: list[Path] = []
    for b in (p.parent, p.parent / "materials", search_root):
        if b is None:
            continue
        try:
            rb = Path(b).resolve()
        except OSError:
            rb = Path(b)
        if all(rb != x for x in bases):
            bases.append(rb)
    for base in bases:
        for rel in (Path(ref), Path(name), Path("materials") / name, Path("environment") / name):
            c = base / rel
            if c.is_file():
                return c
    for base in bases:
        try:
            hits = sorted(x for x in base.rglob(name) if x.is_file())
        except OSError:
            hits = []
        if hits:
            return hits[0]
    return None


def _fallback_material(p: Path, search_root) -> Path | None:
    bases: list[Path] = [p.parent]
    if search_root is not None:
        try:
            rb = Path(search_root).resolve()
        except OSError:
            rb = Path(search_root)
        try:
            if rb != p.parent.resolve():
                bases.append(rb)
        except OSError:
            bases.append(rb)
    for base in bases:
        if not base.is_dir():
            continue
        try:
            hits = sorted(x for x in base.iterdir()
                          if x.is_file() and x.suffix.lower() in _SUPPORTED_INPUT and x.resolve() != p.resolve()
                          and not re.match(r"^(?:task|readme|output[-_]?requirements|task[-_]?instruction|skill|submission)", x.name, re.I))
        except OSError:
            hits = []
        docx_hits = [x for x in hits if x.suffix.lower() == ".docx"]
        if len(docx_hits) == 1:
            return docx_hits[0]
        if not docx_hits and len(hits) == 1:
            return hits[0]
    return None


def _load_wrapper(p: Path, raw: dict, refs: list[str], note_map: dict, case_id: str | None,
                  search_root=None, fallback_id: str | None = None) -> dict:
    extras = _wrapper_extras(raw, note_map)
    wrapper_warnings: list[str] = []
    if len(refs) > 1:
        wrapper_warnings.append(f"W_WRAPPER_MULTI: 包装 JSON 列出多个材料（{', '.join(refs[:6])}），按顺序尝试直到首个可解析文件")
    last_err: CaseError | None = None
    tried: list[str] = []
    for ref in refs:
        cand = _resolve_ref(p, ref, search_root, Path(ref).name)
        if cand is None:
            last_err = CaseError("E_FILE", f"包装 JSON 引用的材料不存在: {ref}")
            tried.append(ref)
            continue
        try:
            data = cand.read_bytes()
        except OSError as exc:
            last_err = CaseError("E_FILE", f"无法读取 {cand.name}: {exc.strerror or exc}")
            tried.append(ref)
            continue
        suffix = cand.suffix.lower()
        try:
            if suffix == ".docx":
                case = _load_docx(cand, data, extras, case_id, cand.name, fallback_id=fallback_id)
            else:
                case = _load_text(cand, data, extras, case_id, cand.name, fallback_id=fallback_id)
        except CaseError as exc:
            last_err = exc
            tried.append(ref)
            wrapper_warnings.append(f"W_WRAPPER_SKIP: 跳过无法解析的材料 {cand.name}（{exc.code}）")
            continue
        case["source"]["wrapper"] = p.name
        if len(refs) > 1:
            wrapper_warnings.append(f"W_WRAPPER_USED: 使用材料 {cand.name}")
        case["warnings"].extend(wrapper_warnings)
        return case
    fb = _fallback_material(p, search_root)
    if fb is not None:
        try:
            data = fb.read_bytes()
            if fb.suffix.lower() == ".docx":
                case = _load_docx(fb, data, extras, case_id, fb.name, fallback_id=fallback_id)
            else:
                case = _load_text(fb, data, extras, case_id, fb.name, fallback_id=fallback_id)
        except (OSError, CaseError) as exc:
            if isinstance(exc, CaseError):
                last_err = exc
            fb = None
        if fb is not None:
            case["source"]["wrapper"] = p.name
            wrapper_warnings.append(f"W_WRAPPER_FALLBACK: 包装 JSON 引用的材料均不可用，改用同目录唯一材料 {fb.name}")
            if tried:
                wrapper_warnings.append(f"W_WRAPPER_SKIP: 失败引用 {', '.join(tried[:6])}")
            case["warnings"].extend(wrapper_warnings)
            return case
    raise last_err or CaseError("E_INPUT", f"{p.name} 未提供可解析的引用材料（docx/md/txt）")


def _attach_contract(case: dict, contract, source_path) -> dict:
    if not contract:
        contract = requirements_contract(source_path)
    if contract and contract.get("fields"):
        case["output_contract"] = contract
    return case


def load_case(path, notes=None, case_id=None, search_root=None, fallback_id=None) -> dict:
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
        contract = extract_output_contract(raw)
        if not _find_targets(raw):
            blob = _find_base64_docx(raw)
            if blob is not None:
                extras = _wrapper_extras(raw, note_map)
                case = _load_docx(p, blob, extras, case_id, f"{p.stem}.docx", fallback_id=fallback_id)
                case["source"]["name"] = f"{p.name}#docx"
                case["source"]["wrapper"] = p.name
                case["source"]["embedded"] = "base64"
                return _attach_contract(case, contract, p)
            refs = _wrapper_refs(raw)
            if refs:
                case = _load_wrapper(p, raw, refs, note_map, case_id, search_root=search_root, fallback_id=fallback_id)
                return _attach_contract(case, contract, p)
        case = _normalise_case(raw, p.name, "json", sha256_bytes(data), note_map, case_id, fallback_id=fallback_id)
        return _attach_contract(case, contract, p)
    if suffix == ".docx":
        return _attach_contract(_load_docx(p, data, note_map, case_id, p.name, fallback_id=fallback_id), None, p)
    if suffix in {".md", ".markdown", ".txt", ".text"}:
        return _attach_contract(_load_text(p, data, note_map, case_id, p.name, fallback_id=fallback_id), None, p)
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


_POLICY_TEXT_KEYS = ("language", "target_language", "genre", "register", "locked_scope", "author_requirements")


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
        elif key in _POLICY_TEXT_KEYS:
            if isinstance(val, (list, tuple)):
                pol[key] = [str(x).strip() for x in val if str(x).strip()]
            elif isinstance(val, dict):
                pol[key] = {str(k): (v if isinstance(v, (str, list, dict)) else str(v)) for k, v in val.items() if v is not None}
            elif val is not None:
                pol[key] = str(val).strip()
    return pol
