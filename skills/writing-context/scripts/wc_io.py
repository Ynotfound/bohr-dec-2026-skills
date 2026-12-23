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

CASE_ID_KEYS = ["case_id", "caseId", "sample_id", "task_id", "id"]
TEXT_KEYS = ["manuscript", "manuscript_text", "full_text", "document_text", "doc_text",
             "paper_text", "article_text", "word_text", "body", "content", "text", "source_text"]
PARAGRAPH_KEYS = ["paragraphs", "manuscript_paragraphs", "doc_paragraphs", "sections", "blocks"]
FILE_KEYS = ["docx_path", "docx", "manuscript_path", "manuscript_file", "document_path",
             "document_file", "word_file", "word_path", "doc_path", "source_file", "file", "path"]
B64_KEYS = ["docx_base64", "manuscript_docx_base64", "document_base64", "word_base64", "docx_b64"]
CANDIDATE_KEYS = ["candidates", "candidate_list", "candidate_items", "script_candidates",
                  "candidate_hits", "flagged", "flags", "hits", "anchors", "markers", "items"]
CANDIDATE_FILE_KEYS = ["candidates_path", "candidates_file", "candidate_list_path", "flag_file",
                       "flags_path", "candidate_list_file"]
SCOPE_KEYS = ["edit_scope", "editing_scope", "author_scope", "author_edit_scope", "scope",
              "allowed_scope", "edit_range", "author_range"]
LOCK_KEYS = ["locked", "locks", "locked_segments", "locked_ranges", "lock_requirements",
             "do_not_edit", "protected_ranges", "locked_text"]
NOTES_KEYS = ["notes", "case_notes", "study_design", "design_notes", "terminology", "glossary",
              "background", "context_notes", "editorial_notes", "instructions", "hints", "remarks"]
CONTRACT_KEYS = ["output_contract", "outputContract", "contract", "output_schema",
                 "output_requirements", "required_outputs", "deliverables"]
ID_KEYS = ["id", "candidate_id", "candidateId", "cid", "anchor_id", "no", "编号", "key"]
QUOTE_KEYS = ["text", "quote", "anchor", "span", "highlight", "highlighted", "surface",
              "excerpt", "matched_text", "expression", "hit", "candidate", "snippet", "原文"]
TRIGGER_KEYS = ["feature", "features", "trigger", "pattern", "rule", "rule_name", "type",
                "category", "reason", "script_feature", "matched_pattern", "script_hint", "tag", "kind"]
LOC_KEYS = ["paragraph", "para", "paragraph_index", "sentence", "offset", "start", "end",
            "start_offset", "end_offset", "char_start", "char_end", "range", "locator", "position"]
NEST_KEYS = ["manuscript", "document", "word", "case_material", "material", "paper", "source"]


def _nk(key):
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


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
        for nest in ("meta", "metadata", "case"):
            sub = case.get(nest)
            if isinstance(sub, dict):
                _, val = pick(sub, CASE_ID_KEYS)
                if isinstance(val, (str, int)) and str(val).strip():
                    return str(val).strip()
    if base_dir is not None:
        p = Path(base_dir) / "case.json"
        if p.is_file():
            try:
                sub = load_json(p)
                if isinstance(sub, dict) and sub.get("case_id"):
                    return str(sub["case_id"]).strip()
            except Exception:
                pass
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

    containers = []
    if isinstance(case, dict):
        containers.append(("case", case))
        for nest in NEST_KEYS:
            k, v = pick(case, [nest])
            if isinstance(v, (str, list)):
                containers.append((k, {k: v}))
            elif isinstance(v, dict):
                containers.append((k, v))
    for _, box in containers:
        key, val = pick(box, PARAGRAPH_KEYS)
        if isinstance(val, list) and val:
            paras = normalize_paragraphs(val)
            if paras:
                return ok(paras, "%s.%s" % (_, key), "paragraphs")
        key, val = pick(box, B64_KEYS)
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
        key, val = pick(box, TEXT_KEYS)
        if isinstance(val, str) and val.strip():
            return ok(paras_from_text(val), "%s.%s" % (_, key), "text")
        key, val = pick(box, FILE_KEYS)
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
    # last resort: scan sibling .docx/.txt files next to case.json
    if base_dir is not None and Path(base_dir).is_dir():
        for pattern in ("*.docx", "*.md", "*.txt"):
            for path in sorted(Path(base_dir).glob(pattern)):
                if path.name.lower() in ("task.md", "readme.md", "task-instruction.txt"):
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
