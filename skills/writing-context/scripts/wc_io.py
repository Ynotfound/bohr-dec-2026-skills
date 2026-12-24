"""Shared IO, case loading and output-contract discovery for writing-context.

Input shapes vary between cases, so every lookup is by normalized key aliases and
always falls back with readable warnings instead of crashing.
"""
from __future__ import annotations
import base64
import csv
import io
import json
import re
from pathlib import Path

from wc_docx import parse_docx_bytes

CASE_ID_KEYS = ["case_id", "caseId", "sample_id", "task_id", "id", "case_no", "案例编号", "编号"]
TEXT_KEYS = ["manuscript", "manuscript_text", "full_text", "document_text", "doc_text",
             "paper_text", "article_text", "word_text", "case_text", "docx_text", "body", "content", "text",
             "source_text", "正文", "全文", "文本", "稿件", "稿件正文", "材料文本"]
PARAGRAPH_KEYS = ["paragraphs", "manuscript_paragraphs", "doc_paragraphs", "document_paragraphs",
                  "text_paragraphs", "sections", "blocks", "段落", "段落列表", "正文段落"]
FILE_KEYS = ["docx_path", "docx", "docx_file", "doc_file", "word_file", "word_path",
             "manuscript_path", "manuscript_file", "manuscript_docx", "document_path",
             "document_file", "material_path", "material_file", "doc_path", "source_file", "source_path",
             "file", "path", "稿件文件", "稿件路径", "文档文件", "文档路径", "文件", "路径"]
B64_KEYS = ["docx_base64", "manuscript_docx_base64", "document_base64", "word_base64", "docx_b64",
            "docx_content", "document_docx_base64"]
CANDIDATE_KEYS = ["candidates", "candidate_list", "candidate_items", "script_candidates",
                  "candidate_hits", "candidate_expressions", "candidate_spans", "flagged",
                  "flagged_expressions", "script_flags", "flags", "hits", "anchors", "markers", "items",
                  "候选", "候选清单", "候选列表", "候选表达", "候选锚点", "待判候选"]
CANDIDATE_FILE_KEYS = ["candidates_path", "candidates_file", "candidate_list_path", "candidate_path",
                       "flag_file", "flags_path", "candidate_list_file", "候选文件"]
SCOPE_KEYS = ["edit_scope", "editing_scope", "author_scope", "author_edit_scope", "author_edit_range",
              "editable_scope", "allowed_scope", "edit_range", "author_range", "scope",
              "编辑范围", "作者编辑范围", "修改范围"]
LOCK_KEYS = ["locked", "locks", "locked_segments", "locked_ranges", "locked_paragraphs",
             "lock_requirements", "do_not_edit", "protected_ranges", "locked_text",
             "锁定", "锁定范围", "锁定要求", "锁定段落", "不可修改"]
NOTES_KEYS = ["notes", "note", "case_notes", "study_design", "design_notes", "study_notes", "task_notes",
              "terminology", "glossary", "background", "context_notes", "editorial_notes",
              "case_description", "instructions", "hints", "remarks",
              "说明", "逐案说明", "案例说明", "术语", "术语说明", "研究设计", "研究设计说明", "背景", "备注", "提示"]
CONTRACT_KEYS = ["output_contract", "outputContract", "contract", "output_schema",
                 "output_requirements", "required_outputs", "deliverables", "output_spec", "output_format",
                 "required_fields", "输出契约", "输出要求", "输出字段", "输出格式"]
ID_KEYS = ["id", "candidate_id", "candidateId", "cid", "anchor_id", "candidate_no", "no", "序号", "编号", "候选编号", "key"]
QUOTE_KEYS = ["text", "quote", "anchor", "span", "highlight", "highlighted", "anchor_text", "span_text",
              "highlight_text", "highlighted_text", "selected_text", "surface_form", "phrase",
              "excerpt", "matched_text", "expression", "expression_text", "candidate_text",
              "hit", "candidate", "snippet", "原文", "片段", "高亮文本", "高亮片段", "候选文本", "候选片段", "表达"]
TRIGGER_KEYS = ["feature", "features", "trigger", "trigger_type", "trigger_desc", "pattern", "rule",
                "rule_id", "rule_name", "rule_desc", "script_rule", "script_feature", "matched_pattern",
                "script_hint", "feature_name", "feature_type", "feature_desc", "type", "category",
                "reason", "tag", "kind", "命中特征", "触发规则", "规则", "特征"]
LOC_KEYS = ["paragraph", "para", "paragraph_index", "paragraph_number", "para_index", "sentence",
            "sentence_index", "offset", "start", "end", "start_offset", "end_offset", "char_start",
            "char_end", "range", "locator", "position", "段落", "段号"]
NEST_KEYS = ["manuscript", "document", "word", "word_material", "case_material", "material",
             "case_input", "input", "data", "payload", "paper", "source", "record",
             "case", "case_data", "task_input", "meta", "metadata", "info", "context", "environment"]


def _nk(key):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]", "", str(key).lower())


def iter_boxes(case, max_depth=3):
    """Yield (name, dict) boxes: the top-level case plus nested containers that may hold case material."""
    boxes = []
    if not isinstance(case, dict):
        return boxes
    seen = set()
    queue = [("case", case, 0)]
    while queue:
        name, box, depth = queue.pop(0)
        if id(box) in seen:
            continue
        seen.add(id(box))
        boxes.append((name, box))
        if depth >= max_depth:
            continue
        for nest in NEST_KEYS:
            k, v = pick(box, [nest])
            if k is None:
                continue
            if isinstance(v, dict):
                queue.append((str(k), v, depth + 1))
            elif isinstance(v, (str, list)):
                queue.append((str(k), {str(k): v}, depth + 1))
    return boxes


def pick(d, names):
    if not isinstance(d, dict):
        return None, None
    lookup = {_nk(k): k for k in d}
    for name in names:
        real = lookup.get(_nk(name))
        if real is not None:
            return real, d[real]
    return None, None


def read_text(path):
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc).replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def dump_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def load_json(path):
    return json.loads(read_text(path))


def find_case_id(case, base_dir=None, fallback="unknown"):
    if isinstance(case, dict):
        _, val = pick(case, CASE_ID_KEYS)
        if isinstance(val, (str, int)) and not isinstance(val, bool) and str(val).strip():
            return str(val).strip()
        for nest in ("meta", "metadata", "case", "info", "task", "input", "case_material"):
            sub = case.get(nest)
            if isinstance(sub, dict):
                _, val = pick(sub, CASE_ID_KEYS)
                if isinstance(val, (str, int)) and str(val).strip():
                    return str(val).strip()
    if base_dir is not None:
        for fname in ("case.json", "input.json"):
            p = Path(base_dir) / fname
            if p.is_file():
                try:
                    sub = load_json(p)
                    if isinstance(sub, dict):
                        _, val = pick(sub, CASE_ID_KEYS)
                        if isinstance(val, (str, int)) and not isinstance(val, bool) and str(val).strip():
                            return str(val).strip()
                except Exception:
                    pass
        m = re.match(r"^([A-Za-z]{1,3}\d{1,4})$", Path(base_dir).name.strip())
        if m:
            return m.group(1)
    return fallback


def paras_from_text(text):
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    paras = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        style = "Heading1" if re.match(r"^\s*#{1,3}\s+", line) else ""
        clean = re.sub(r"^\s*#{1,3}\s+", "", line) if style else line
        paras.append({"index": len(paras) + 1, "text": clean, "style": style, "highlights": []})
    return paras


def normalize_paragraphs(value, default_style=""):
    if isinstance(value, str):
        return paras_from_text(value)
    if not isinstance(value, list):
        return []
    paras = []
    for item in value:
        if isinstance(item, str):
            text, style, spans = item, "", []
        elif isinstance(item, dict):
            _, text = pick(item, ["text", "content", "paragraph", "sentence", "body"])
            _, style = pick(item, ["style", "type", "kind", "role", "heading"])
            _, spans = pick(item, ["highlights", "highlight", "anchors", "spans", "marks"])
            text = text if isinstance(text, str) else ""
            style = style if isinstance(style, str) else default_style
            if not isinstance(spans, list):
                spans = []
            if spans and isinstance(spans[0], (int, float)) and len(spans) >= 2:
                spans = [[int(spans[0]), int(spans[1])]]
            elif isinstance(spans, dict):
                spans = [[int(spans.get("start", 0)), int(spans.get("end", 0))]]
        else:
            continue
        if not str(text).strip():
            continue
        clean_spans = []
        for sp in spans:
            if isinstance(sp, dict):
                sp = [sp.get("start", 0), sp.get("end", 0)]
            if isinstance(sp, (list, tuple)) and len(sp) >= 2:
                try:
                    clean_spans.append([int(sp[0]), int(sp[1])])
                except (TypeError, ValueError):
                    pass
        paras.append({"index": len(paras) + 1, "text": text, "style": style, "highlights": clean_spans})
    return paras


def _resolve(base_dir, name):
    if base_dir is None or not isinstance(name, str) or not name.strip():
        return None
    base = Path(base_dir)
    for cand in (base / name, base / Path(name).name, base / "environment" / name, base / "materials" / name):
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _paras_from_any_file(path):
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return parse_docx_bytes(path.read_bytes())
    if suffix == ".json":
        obj = load_json(path)
        for key in ("paragraphs", "manuscript", "text", "content", "document"):
            if isinstance(obj, dict) and key in obj:
                return normalize_paragraphs(obj[key])
        return normalize_paragraphs(obj)
    if suffix in (".txt", ".md", ".markdown", ".tex", ".csv"):
        return normalize_paragraphs(read_text(path))
    return None


def _looks_like_b64(value):
    return isinstance(value, str) and value.strip().startswith("UEsDB")


def load_manuscript(case, base_dir=None):
    """Return {source, format, paragraphs, text, warnings}."""
    warnings = []
    cache = {}

    def ok(paras, source, fmt):
        return {"source": source, "format": fmt, "paragraphs": paras,
                "text": "\n".join(p["text"] for p in paras), "warnings": warnings}

    containers = iter_boxes(case)
    for _, box in containers:
        key, val = pick(box, PARAGRAPH_KEYS)
        if isinstance(val, list) and val:
            paras = normalize_paragraphs(val)
            if paras:
                return ok(paras, "%s.%s" % (_, key), "paragraphs")
        key, val = pick(box, B64_KEYS)
        if isinstance(val, dict):
            _, inner = pick(val, ["base64", "data", "content", "b64", "bytes", "docx_base64"])
            val = inner if isinstance(inner, str) else None
        if isinstance(val, str) and val.strip():
            try:
                paras = parse_docx_bytes(base64.b64decode(val))
                return ok(paras, "%s.%s" % (_, key), "docx-base64")
            except Exception as exc:
                warnings.append("docx base64 decode failed at %s: %s" % (key, exc))
        for k, v in box.items():
            if _looks_like_b64(v):
                try:
                    return ok(parse_docx_bytes(base64.b64decode(v)), k, "docx-base64")
                except Exception as exc:
                    warnings.append("docx base64 decode failed at %s: %s" % (k, exc))
            elif isinstance(v, dict):
                for k2, v2 in v.items():
                    if _looks_like_b64(v2):
                        try:
                            return ok(parse_docx_bytes(base64.b64decode(v2)), "%s.%s" % (k, k2), "docx-base64")
                        except Exception as exc:
                            warnings.append("docx base64 decode failed at %s.%s: %s" % (k, k2, exc))
        key, val = pick(box, TEXT_KEYS)
        if isinstance(val, str) and val.strip():
            return ok(paras_from_text(val), "%s.%s" % (_, key), "text")
        key, val = pick(box, FILE_KEYS)
        if isinstance(val, dict):
            _, inner = pick(val, ["path", "file", "filename", "filepath", "name", "docx_path", "source"])
            if not isinstance(inner, str):
                _, b64v = pick(val, ["base64", "data", "content", "b64"])
                if isinstance(b64v, str) and b64v.strip():
                    try:
                        return ok(parse_docx_bytes(base64.b64decode(b64v)), "%s.%s.base64" % (_, key), "docx-base64")
                    except Exception as exc:
                        warnings.append("docx base64 decode failed at %s: %s" % (key, exc))
            val = inner if isinstance(inner, str) else None
        if isinstance(val, str) and val.strip():
            path = _resolve(base_dir, val)
            if path is None and Path(val).is_file():
                path = Path(val)
            if path is not None:
                try:
                    paras = _paras_from_any_file(path)
                    if paras:
                        return ok(paras, path.name, "file:" + path.suffix.lower())
                    warnings.append("manuscript file had no usable paragraphs: %s" % path.name)
                except Exception as exc:
                    warnings.append("manuscript file failed (%s): %s" % (path.name, exc))
            else:
                warnings.append("manuscript file not found: %s" % val)
    # last resort: scan sibling .docx/.md/.txt files next to the case file (and one level below)
    if base_dir is not None and Path(base_dir).is_dir():
        candidates_paths = []
        for pattern in ("*.docx", "*.md", "*.txt", "*/*.docx"):
            candidates_paths.extend(sorted(Path(base_dir).glob(pattern)))
        for path in candidates_paths:
            if path.name.lower() in ("task.md", "readme.md", "task-instruction.txt", "output-requirements.md"):
                continue
            if path.parent.name.lower() in ("common", "environment"):
                continue
            try:
                paras = _paras_from_any_file(path)
            except Exception:
                continue
            if paras:
                warnings.append("manuscript loaded by directory scan: %s" % path.name)
                return ok(paras, path.name, "file:" + path.suffix.lower())
    warnings.append("no manuscript text or Word file found in case input")
    return ok([], "", "none")
