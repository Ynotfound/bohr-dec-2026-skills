"""Shared constants, input normalization and deterministic IO for reading-nanopubs."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

SKILL = "reading-nanopubs"
VERSION = "1.0.0"

RELATION_VOCAB = [
    "causes", "leads_to", "increases", "decreases", "no_effect", "enhances",
    "inhibits", "activates", "contains", "has_value", "equals", "outperforms",
    "associated_with", "suggests", "indicates", "shows", "states",
]
RELATION_GROUPS = {
    "causal": ["causes", "leads_to"],
    "quantitative": ["increases", "decreases", "no_effect", "enhances", "inhibits", "activates", "has_value"],
    "comparative": ["outperforms", "equals", "associated_with"],
    "descriptive": ["contains", "shows", "indicates", "states"],
    "epistemic": ["suggests"],
}
STATUSES = ["success", "partial", "cannot_determine", "failed"]
SOURCE_FIELDS = ["title", "authors", "year", "doi", "venue", "version"]

PAPER_ALIASES = {
    "title": ["title", "paper_title", "name"],
    "authors": ["authors", "author", "creators"],
    "year": ["year", "publication_year", "pub_year", "date"],
    "doi": ["doi", "DOI"],
    "venue": ["venue", "journal", "container_title"],
    "version": ["version", "edition", "revision"],
    "url": ["url", "link", "source_url"],
    "identifier": ["identifier", "id", "paper_id"],
}

TEXT_KEYS = ["paragraphs", "passages", "blocks", "materials", "sections", "documents", "corpus"]
CONTRACT_ALIASES = {
    "claims": "claims", "assertions": "claims", "atomic_claims": "claims",
    "nanopublications": "nanopublications", "nanopubs": "nanopublications",
    "evidence": "evidence_index", "evidence_index": "evidence_index", "evidence_spans": "evidence_index",
    "sources": "sources", "source": "sources", "source_metadata": "sources", "provenance": "sources",
    "status": "status", "run_status": "status",
    "uncertainties": "uncertainties", "uncertainty": "uncertainties",
    "summary": "summary", "summary_stats": "summary",
    "case_id": "case_id", "checks": "checks", "run": "run",
}


class NanoError(Exception):
    """Readable, user-facing input or usage error."""


def norm_ws(value):
    return re.sub(r"\s+", " ", str(value)).strip()


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha12(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()[:12]


def dump_json(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    p.write_text(text, encoding="utf8", newline="\n")
    return p


def load_json(path):
    p = Path(path)
    if not p.is_file():
        raise NanoError("input file not found: %s" % path)
    try:
        raw = p.read_bytes()
    except OSError as exc:
        raise NanoError("cannot read input %s: %s" % (path, exc))
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise NanoError("input is not valid UTF-8: %s (%s)" % (path, exc))
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise NanoError("invalid JSON in %s: line %d column %d: %s" % (path, exc.lineno, exc.colno, exc.msg))


_PAGE_LINE = re.compile(
    r"^\s*(?:\[\s*page\s+(\d+)\s*\]|page\s+(\d+)\s*$|-{2,}\s*page\s+(\d+)\s*-{2,}|<!--\s*page\s+(\d+)\s*-->)\s*$",
    re.I,
)
_PAGE_INLINE = re.compile(r"\[\s*page\s+(\d+)\s*\]", re.I)


def split_text_blocks(text, start_page=1):
    """Split free text into paragraph blocks; form feeds and page marker lines set the page."""
    text = str(text).replace("\r\n", "\n").replace("\r", "\n")
    chunks = []
    page = start_page
    for chunk in text.split("\f"):
        cur = page
        page += 1
        buf = []
        for line in chunk.split("\n"):
            m = _PAGE_LINE.match(line)
            if m:
                num = next(g for g in m.groups() if g)
                if buf:
                    chunks.append((cur, "\n".join(buf)))
                    buf = []
                cur = int(num)
                continue
            buf.append(line)
        if buf:
            chunks.append((cur, "\n".join(buf)))
    out = []
    for pg, body in chunks:
        for part in re.split(r"\n\s*\n", body):
            t = norm_ws(_PAGE_INLINE.sub(" ", part))
            if t:
                out.append({"text": t, "page": pg})
    return out


def _as_page(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    m = re.search(r"\d+", str(value))
    return int(m.group(0)) if m else None


def _has_text(item):
    for key in ("text", "content", "paragraph", "body", "passage", "sentence"):
        if isinstance(item.get(key), str) and norm_ws(item[key]):
            return key
    return None


def _item_to_blocks(item, defaults):
    if isinstance(item, str):
        t = norm_ws(item)
        return [dict(defaults, text=t)] if t else []
    if not isinstance(item, dict):
        return []
    pid = item.get("id", item.get("paragraph_id", item.get("pid", defaults.get("id"))))
    page = item.get("page", item.get("page_number", item.get("page_no", defaults.get("page"))))
    section = item.get("section", item.get("section_title", item.get("heading", defaults.get("section"))))
    base = {"id": pid, "page": _as_page(page), "section": section}
    out = []
    tkey = _has_text(item)
    if tkey:
        out.append(dict(base, text=norm_ws(item[tkey])))
    for key in ("paragraphs", "passages", "blocks", "items"):
        if isinstance(item.get(key), list):
            title = item.get("title") if isinstance(item.get("title"), str) else None
            sub_def = {"id": None, "page": base["page"], "section": base["section"] or title}
            for sub in item[key]:
                out.extend(_item_to_blocks(sub, sub_def))
    return out


def _unwrap(raw):
    for wrap in ("case", "input", "data"):
        inner = raw.get(wrap)
        if isinstance(inner, dict) and not any(k in raw for k in TEXT_KEYS + ["full_text", "text"]):
            return inner
    return raw


def collect_blocks(raw, base_dir=None):
    """Collect paragraph blocks from common container keys, free text or text files."""
    blocks, skipped = [], []
    container = _unwrap(raw)
    base_dir = Path(base_dir) if base_dir else None
    for key in TEXT_KEYS:
        value = container.get(key)
        if value is None:
            continue
        if isinstance(value, str):
            for b in split_text_blocks(value):
                blocks.append({"id": None, "page": b["page"], "section": key, "text": b["text"]})
        elif isinstance(value, list):
            for item in value:
                blocks.extend(_item_to_blocks(item, {"id": None, "page": None, "section": key}))
        elif isinstance(value, dict):
            for subkey, sub in value.items():
                for it in (sub if isinstance(sub, list) else [sub]):
                    for b in _item_to_blocks(it, {"id": None, "page": None, "section": subkey}):
                        if not b.get("section"):
                            b["section"] = subkey
                        blocks.append(b)
    if not blocks:
        for key in ("full_text", "text", "body", "abstract_text"):
            if isinstance(container.get(key), str):
                for b in split_text_blocks(container[key]):
                    blocks.append({"id": None, "page": b["page"], "section": "body", "text": b["text"]})
                break
    if not blocks:
        items = []
        for key in ("files", "materials_files", "corpus_files", "attachments"):
            v = container.get(key)
            if isinstance(v, list):
                items.extend(v)
            elif isinstance(v, str):
                items.append(v)
        for dkey in ("materials_dir", "corpus_dir", "input_dir"):
            dv = container.get(dkey)
            if isinstance(dv, str):
                d = Path(dv)
                if not d.is_absolute() and base_dir:
                    d = base_dir / d
                if d.is_dir():
                    items.extend(sorted(str(x) for x in d.iterdir() if x.is_file()))
                else:
                    skipped.append({"source": dv, "reason": "directory_not_found"})
        for item in items:
            if isinstance(item, dict):
                name = str(item.get("path", item.get("name", "")))
            else:
                name = str(item)
            fpath = Path(name)
            if not fpath.is_absolute() and base_dir:
                fpath = base_dir / fpath
            suffix = fpath.suffix.lower()
            if suffix in (".txt", ".md", ".markdown", ".text"):
                if not fpath.is_file():
                    skipped.append({"source": name, "reason": "file_not_found"})
                    continue
                try:
                    content = fpath.read_text("utf-8-sig")
                except (OSError, UnicodeDecodeError):
                    skipped.append({"source": name, "reason": "unreadable_text"})
                    continue
                for b in split_text_blocks(content):
                    blocks.append({"id": None, "page": b["page"], "section": fpath.stem, "text": b["text"]})
            elif suffix == ".json":
                if not fpath.is_file():
                    skipped.append({"source": name, "reason": "file_not_found"})
                    continue
                try:
                    sub = json.loads(fpath.read_text("utf-8-sig"))
                except (OSError, ValueError):
                    skipped.append({"source": name, "reason": "invalid_json"})
                    continue
                sub_raw = sub if isinstance(sub, dict) else {"paragraphs": sub}
                sub_blocks, sub_skipped = collect_blocks(sub_raw, base_dir=fpath.parent)
                blocks.extend(sub_blocks)
                skipped.extend(sub_skipped)
            else:
                skipped.append({"source": name, "reason": "needs_text_extraction", "ext": suffix or "(none)"})
    return blocks, skipped


def extract_paper(raw):
    container = _unwrap(raw)
    src = {}
    for cand in ("paper", "source", "publication", "metadata", "article", "document"):
        if isinstance(container.get(cand), dict):
            src = dict(container[cand])
            break
    else:
        src = {k: container[k] for k in ("title", "authors", "year", "doi", "venue", "version", "url", "identifier") if k in container}
    paper, missing = {}, []
    for field, aliases in PAPER_ALIASES.items():
        val = None
        for alias in aliases:
            if alias in src and src[alias] not in (None, "", [], {}):
                val = src[alias]
                break
        if field == "authors":
            if isinstance(val, str):
                val = [p.strip() for p in re.split(r";|,|\band\b", val) if p.strip()]
            elif isinstance(val, list):
                val = [str(x).strip() for x in val if str(x).strip()]
            else:
                val = None
        if field == "year" and val is not None:
            m = re.search(r"\d{4}", str(val))
            val = int(m.group(0)) if m else None
        if field in ("title", "doi", "venue", "version", "url", "identifier") and val is not None:
            val = str(val).strip()
        paper[field] = val
        if field in SOURCE_FIELDS and val in (None, "", []):
            missing.append(field)
    paper["missing_fields"] = missing
    paper["source_id"] = "urn:nanopub:source:" + sha12(canon({k: paper.get(k) for k in SOURCE_FIELDS + ["url", "identifier"]}))
    return paper


def build_workorder(raw, base_dir=None, source_label=None):
    if not isinstance(raw, dict):
        raise NanoError("case.json must be a JSON object at top level")
    container = _unwrap(raw)
    blocks, skipped = collect_blocks(raw, base_dir)
    paragraphs, seen = [], set()
    for idx, b in enumerate(blocks, 1):
        pid = b.get("id")
        pid = str(pid).strip() if pid not in (None, "") else "p%d" % idx
        base, n = pid, 2
        while pid in seen:
            pid = "%s-%d" % (base, n)
            n += 1
        seen.add(pid)
        text = norm_ws(b.get("text", ""))
        if not text:
            continue
        paragraphs.append({"id": pid, "page": _as_page(b.get("page")), "section": b.get("section"), "text": text})
    paper = extract_paper(raw)
    case_id = None
    for src in (raw, container):
        for key in ("case_id", "caseId", "id"):
            v = src.get(key)
            if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                case_id = str(v).strip()
                break
        if case_id:
            break
    if not case_id:
        case_id = "case-" + sha12(canon({"paper": paper.get("doi"), "n": len(paragraphs), "head": paragraphs[0]["text"][:80] if paragraphs else ""}))
    task = container.get("task", container.get("task_description", container.get("instruction")))
    if isinstance(task, dict):
        task = task.get("description") or task.get("text") or canon(task)
    if task is not None and not isinstance(task, str):
        task = canon(task)
    contract = container.get("output_contract", container.get("output_spec", container.get("required_fields")))
    unc = []
    for item in skipped:
        code = "NEEDS_TEXT_EXTRACTION" if item.get("reason") == "needs_text_extraction" else "MATERIAL_SKIPPED"
        unc.append({"code": code, "severity": "warn", "message": "material not used: %s (%s)" % (item.get("source"), item.get("reason")), "related_claim": None})
    if not paragraphs:
        unc.append({"code": "NO_TEXT_MATERIAL", "severity": "warn", "message": "no paragraph text was found in the input", "related_claim": None})
    for field in paper["missing_fields"]:
        unc.append({"code": "SOURCE_FIELD_MISSING", "severity": "warn", "message": "source metadata field missing: %s" % field, "related_claim": None})
    return {
        "case_id": case_id,
        "task": task,
        "paper": paper,
        "paragraphs": paragraphs,
        "output_contract": contract,
        "ingestion": {"norm_rule": "collapse_whitespace", "blocks_found": len(blocks), "paragraphs": len(paragraphs), "skipped": skipped},
        "ingestion_uncertainties": unc,
        "source_label": source_label,
    }


def looks_like_workorder(obj):
    return isinstance(obj, dict) and isinstance(obj.get("paragraphs"), list) and isinstance(obj.get("paper"), dict) and "ingestion_uncertainties" in obj


def contract_fields(contract, result):
    if isinstance(contract, dict):
        names = [str(k) for k in contract.keys()]
    elif isinstance(contract, list):
        names = [str(x) for x in contract]
    elif isinstance(contract, str):
        names = [x for x in re.split(r"[,;\s]+", contract) if x]
    else:
        names = []
    report = {}
    for name in names:
        low = name.strip().lower().replace(" ", "_")
        target = CONTRACT_ALIASES.get(low)
        if target is None:
            for alias in sorted(CONTRACT_ALIASES, key=len, reverse=True):
                if alias in low:
                    target = CONTRACT_ALIASES[alias]
                    break
        present = bool(target and target in result)
        report[name] = {
            "mapped_to": target,
            "present": present,
            "note": "" if present else "unrecognized contract field; kept verbatim in output_contract; primary results live in claims/nanopublications",
        }
    return report
