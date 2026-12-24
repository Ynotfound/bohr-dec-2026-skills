"""reading-kg corpus loader: discover, parse and normalise paper materials.

Standard library only. Offline and deterministic: sorted traversal, no clocks,
no random state. Bad input raises CorpusError or yields readable warnings.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from xml.etree import ElementTree as ET

SCHEMA = "reading-kg-corpus/1"
TEXT_SUFFIXES = {".json", ".xml", ".txt"}
SKIP_NAMES = {"case.json", "task.md", "gold.json", "claims.json", "binding.json"}
MAX_DEPTH = 3
MAX_FILES = 300


class CorpusError(Exception):
    """Raised when the corpus cannot be read at all."""


_WS = re.compile(r"\s+")
_DASH = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]")
_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '\"', "\u201d": '\"', "\u00a0": " ", "\u202f": " ", "\u2009": " "})


def clean_text(text):
    s = str(text if text is not None else "").translate(_QUOTES)
    s = _DASH.sub("-", s)
    return _WS.sub(" ", s).strip()


def identity_name(text):
    return clean_text(text).strip("\"'`.,;:()[]").casefold()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path):
    path = Path(path)
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CorpusError("%s: not valid UTF-8 (%s at byte %d)" % (path.name, exc.reason, exc.start))
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CorpusError("%s: invalid JSON, line %d column %d: %s" % (path.name, exc.lineno, exc.colno, exc.msg))


def first_of(mapping, keys, default=None):
    if isinstance(mapping, dict):
        for key in keys:
            value = mapping.get(key)
            if value not in (None, "", []):
                return value
    return default


def norm_doi(value):
    s = clean_text(value).lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:", "doi "):
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s.strip()


def discover(root):
    base = Path(root)
    if base.is_file():
        base = base.parent
    found = []
    if not base.is_dir():
        return found
    for dirpath, dirnames, filenames in os.walk(base):
        rel_depth = len(Path(dirpath).relative_to(base).parts)
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in {"__pycache__", "output", "node_modules"})
        if rel_depth >= MAX_DEPTH:
            dirnames[:] = []
        for name in sorted(filenames):
            fp = Path(dirpath) / name
            if fp.suffix.lower() in TEXT_SUFFIXES and len(found) < MAX_FILES:
                found.append(fp)
    return found


def _walk_strings(value, depth=0):
    if depth > 4:
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _walk_strings(item, depth + 1)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk_strings(item, depth + 1)


def _safe_rel(path, base):
    try:
        return Path(path).relative_to(base).as_posix()
    except ValueError:
        return Path(path).name


def _guess_role(name):
    low = name.lower()
    if "primary" in low:
        return "primary"
    if "secondary" in low:
        return "secondary"
    return ""


def _paper_sort_key(fp):
    role = _guess_role(Path(fp).name)
    rank = 0 if role == "primary" else (1 if role == "secondary" else 2)
    return (rank, Path(fp).name.lower())


def _author_list(value):
    if value in (None, ""):
        return []
    if isinstance(value, str):
        parts = re.split(r";|&", value)
        return [clean_text(p) for p in parts if clean_text(p)]
    if isinstance(value, list):
        names = []
        for item in value:
            if isinstance(item, dict):
                nm = clean_text(first_of(item, ["name", "literal", "full_name"], "") or "")
            else:
                nm = clean_text(item)
            if nm:
                names.append(nm)
        return names
    return []


_SOURCE_META_KEYS = (("doi", ("doi", "DOI")), ("title", ("title",)), ("authors", ("authors", "author", "creators")), ("license", ("license", "licence")))


def _extract_meta(data):
    """Source-level metadata from a JSON object (top level or nested metadata/paper/article/document maps)."""
    out = {}
    if not isinstance(data, dict):
        return out
    nested_maps = [data[k] for k in ("metadata", "paper", "article", "document") if isinstance(data.get(k), dict)]
    for field, keys in _SOURCE_META_KEYS:
        value = first_of(data, keys)
        if value in (None, "", []):
            for nested in nested_maps:
                value = first_of(nested, keys)
                if value not in (None, "", []):
                    break
        if value in (None, "", []):
            continue
        if field == "doi":
            value = norm_doi(value)
        elif field == "authors":
            value = _author_list(value)
        elif field == "title":
            value = clean_text(value) if isinstance(value, str) else ""
        elif field == "license":
            value = clean_text(value) if isinstance(value, (str, int, float)) else ""
        if value not in (None, "", []):
            out[field] = value
    return out


def _fill_meta(rec, meta):
    filled = []
    for field in ("doi", "title", "authors", "license"):
        if rec.get(field) in (None, "", []):
            value = meta.get(field)
            if value not in (None, "", []):
                rec[field] = value
                filled.append(field)
    return filled


def _primary_source(sources):
    for rec in sources:
        if str(rec.get("role") or "").lower() == "primary":
            return rec
    return sources[0] if sources else None


def _apply_root_metadata(sources, root, warnings, origin):
    """Attribute root-level DOI/authors/license (and a matched title) to the primary paper only.

    The brief states that root DOI/title/authors belong to the first paper; they are never copied to
    any other source.  A root title is accepted only when the root explicitly points at a source or
    carries a DOI/authors value matching the target, so a corpus or case title cannot leak in.
    """
    if not isinstance(root, dict) or not sources:
        return
    pref = first_of(root, ["source_id", "paper_id", "article_id"])
    if pref not in (None, ""):
        key = clean_text(pref).lower()
        target = next((rec for rec in sources if str(rec.get("source_id") or "").lower() == key), None)
        explicit = True
    else:
        target = _primary_source(sources)
        explicit = False
    if target is None:
        return
    meta = _extract_meta(root)
    if not meta:
        return
    filled = _fill_meta(target, {k: v for k, v in meta.items() if k != "title"})
    if meta.get("title") and not target.get("title"):
        same_doi = bool(meta.get("doi")) and norm_doi(meta["doi"]) == norm_doi(target.get("doi"))
        same_authors = bool(meta.get("authors")) and meta.get("authors") == target.get("authors")
        if explicit or same_doi or same_authors:
            target["title"] = meta["title"]
            filled.append("title")
    if filled:
        warnings.append("root-level metadata (%s) filled %s for %s only; other papers keep their own metadata" % (origin, ", ".join(sorted(set(filled))), target.get("source_id")))


def parse_manifest(data, warnings):
    """Normalise corpus-manifest.json into a list of source records."""
    items = None
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        cand = first_of(data, ["papers", "sources", "items", "documents", "corpus", "records", "entries", "materials", "works", "articles", "files"])
        if isinstance(cand, dict):
            cand = [v for _, v in sorted(cand.items()) if isinstance(v, dict)]
        if isinstance(cand, list):
            items = cand
        elif any(k in data for k in ("doi", "DOI", "title", "file", "path", "filename")):
            items = [data]
    if not isinstance(items, list):
        warnings.append("manifest: no paper list found; metadata will be derived from material files")
        return []
    sources = []
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            continue
        nested = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}

        def pick(keys, default=None):
            value = first_of(item, keys)
            if value in (None, "", []):
                value = first_of(nested, keys)
            return default if value in (None, "", []) else value

        sid = pick(["source_id", "paper_id", "article_id", "work_id", "id", "key", "source", "name"])
        sid = clean_text(sid) if sid not in (None, "") else "S%d" % index
        file_name = pick(["file", "path", "filename", "material_file", "xml", "json", "paragraphs_file", "text_file", "location"], "")
        if not file_name:
            files = item.get("files") or nested.get("files")
            if isinstance(files, list) and files:
                first_file = files[0]
                file_name = (first_file.get("path") or first_file.get("file") or first_file.get("name") or "") if isinstance(first_file, dict) else str(first_file)
            elif isinstance(files, dict):
                for fk in ("material", "json", "paragraphs", "text", "primary", "file", "path"):
                    fv = files.get(fk)
                    if isinstance(fv, dict):
                        fv = fv.get("path") or fv.get("file") or fv.get("name")
                    if isinstance(fv, str) and fv.strip():
                        file_name = fv
                        break
        role = clean_text(pick(["role", "kind", "part"], "") or "").lower()
        rec = {
            "source_id": sid,
            "role": role,
            "doi": norm_doi(pick(["doi", "DOI"], "") or ""),
            "title": clean_text(pick(["title"], "") or ""),
            "authors": _author_list(pick(["authors", "author", "creators"], [])),
            "license": clean_text(pick(["license", "licence", "rights"], "") or ""),
            "file": clean_text(file_name) if file_name else "",
            "sha256_claimed": str(pick(["sha256", "source_hash", "hash", "checksum", "content_sha256", "file_sha256"], "") or "").strip().lower(),
            "from_manifest": True,
        }
        if rec["role"] not in ("primary", "secondary", "supplement", "supplementary", "supporting", "other"):
            rec["role"] = _guess_role(rec["file"])
        if not rec["sha256_claimed"]:
            files = item.get("files") if item.get("files") is not None else nested.get("files")
            entries = []
            if isinstance(files, list):
                entries = [f for f in files if isinstance(f, dict)]
            elif isinstance(files, dict):
                entries = [f for f in files.values() if isinstance(f, dict)]
            base_name = Path(str(rec.get("file") or "").replace("\\", "/")).name.lower()
            ordered = [f for f in entries if base_name and base_name in {str(f.get(k) or "").replace("\\", "/").split("/")[-1].lower() for k in ("name", "file", "path", "filename")}] + entries
            for f in ordered:
                h = first_of(f, ["sha256", "hash", "checksum", "content_sha256", "file_sha256"])
                if h:
                    rec["sha256_claimed"] = str(h).strip().lower()
                    break
        sources.append(rec)
    return sources


def iter_material_paragraphs(data, warnings):
    """Yield raw paragraph entries from a material index structure."""
    if isinstance(data, list):
        for item in data:
            yield item
        return
    if not isinstance(data, dict):
        raise CorpusError("material index: expected a JSON object or list")
    for key in ("paragraphs", "items", "records", "entries", "material", "documents", "sections", "index", "paragraph_index"):
        value = data.get(key)
        if isinstance(value, list):
            for item in value:
                yield item
            return
        if isinstance(value, dict) and value and any(isinstance(v, list) for v in value.values()):
            for group in sorted(value.keys(), key=str):
                for item in value[group] or []:
                    if isinstance(item, dict):
                        entry = dict(item)
                        entry.setdefault("_group_paper", group)
                        yield entry
                    elif isinstance(item, str):
                        yield {"paragraph_id": item, "_group_paper": group}
            return
        if isinstance(value, dict) and value and all(isinstance(v, (str, dict)) for v in value.values()):
            for pid in sorted(value.keys(), key=str):
                v = value[pid]
                if isinstance(v, dict):
                    item = dict(v)
                    item.setdefault("paragraph_id", pid)
                else:
                    item = {"paragraph_id": pid, "text": v}
                yield item
            return
    yielded = False
    for key, value in data.items():
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    if not first_of(item, ["source_id", "paper_id", "paper_key", "paper", "source", "document", "doc", "work_id", "article_id", "article", "doi", "paper_doi"]):
                        item = dict(item)
                        item["_group_paper"] = key
                    yield item
                elif isinstance(item, str):
                    yield {"paragraph_id": item, "_group_paper": key}
                yielded = True
        elif isinstance(value, dict):
            for pid in sorted(value.keys(), key=str):
                v = value[pid]
                if isinstance(v, list):
                    for item in v:
                        if isinstance(item, dict):
                            entry = dict(item)
                            entry.setdefault("_group_paper", pid)
                            yield entry
                            yielded = True
                        elif isinstance(item, str):
                            yield {"paragraph_id": item, "_group_paper": pid}
                            yielded = True
                elif isinstance(v, dict):
                    item = dict(v)
                    item.setdefault("paragraph_id", pid)
                    item.setdefault("_group_paper", key)
                    yield item
                    yielded = True
                elif isinstance(v, str):
                    yield {"paragraph_id": pid, "text": v, "_group_paper": key}
                    yielded = True
    if not yielded:
        raise CorpusError("material index: no paragraph list found")


def paragraph_record(raw, default_source=None, order=0, origin="material"):
    if isinstance(raw, str):
        return {"source_id": default_source, "paragraph_id": None, "text": clean_text(raw), "section": "", "order": order, "origin": origin}
    if not isinstance(raw, dict):
        return None
    text = first_of(raw, ["text", "content", "paragraph_text", "plain_text", "body", "raw", "sentence", "full_text", "excerpt"])
    pid = first_of(raw, ["paragraph_id", "id", "pid", "para_id", "p_id", "paragraph", "para", "jats_id", "xml:id", "xml_id", "label", "ref"])
    paper = first_of(raw, ["source_id", "paper_id", "paper_key", "paper", "source", "document", "doc", "work_id", "article_id", "article", "doi", "paper_doi", "lookup"])
    if paper is None:
        paper = raw.get("_group_paper", default_source)
    section = first_of(raw, ["section", "section_title", "title", "sec", "heading"])
    if section is None:
        section = ""
    return {
        "source_id": clean_text(paper) if paper not in (None, "") else default_source,
        "paragraph_id": clean_text(pid) if pid not in (None, "") else None,
        "text": clean_text(text) if text not in (None, "") else "",
        "section": clean_text(section) if isinstance(section, (str, int, float)) else "",
        "order": order,
        "origin": origin,
    }


def _local(tag):
    return tag.split("}")[-1] if isinstance(tag, str) else ""


def parse_xml_paragraphs(raw_bytes, fname):
    """Extract JATS-style paragraphs (<p>, <caption>) with their ids and section titles."""
    try:
        root = ET.fromstring(raw_bytes)
    except ET.ParseError as exc:
        raise CorpusError("%s: XML parse error: %s" % (fname, exc))
    parent = {child: parent_el for parent_el in root.iter() for child in parent_el}
    out = []
    serial = 0
    xml_id = "{http://www.w3.org/XML/1998/namespace}id"
    for el in root.iter():
        if _local(el.tag) not in {"p", "caption"}:
            continue
        text = clean_text("".join(el.itertext()))
        if not text:
            continue
        serial += 1
        pid = el.attrib.get("id") or el.attrib.get(xml_id)
        section = ""
        node = parent.get(el)
        hops = 0
        while node is not None and hops < 6:
            if _local(node.tag) in {"sec", "article"}:
                for child in list(node):
                    if _local(child.tag) == "title":
                        section = clean_text("".join(child.itertext()))
                        break
                if section:
                    break
            node = parent.get(node)
            hops += 1
        out.append({"paragraph_id": clean_text(pid) if pid else "jats-%04d" % serial, "text": text, "section": section})
    if not out:
        text = clean_text("".join(root.itertext()))
        if text:
            out.append({"paragraph_id": "jats-0001", "text": text, "section": ""})
    return out


_META_KEYS = {"source_id", "paper_id", "article_id", "work_id", "id", "doi", "title", "authors", "author", "note", "notes", "license", "licence", "abstract", "keywords", "metadata", "schema", "venue", "year", "journal", "publisher", "url", "role", "created", "date", "version", "summary"}


def _paragraphs_from_dict(mapping):
    out = []
    if not isinstance(mapping, dict):
        return out
    for pid in sorted(mapping.keys(), key=str):
        if not isinstance(pid, str) or pid.startswith("_") or pid in _META_KEYS:
            continue
        value = mapping[pid]
        if isinstance(value, str):
            text = clean_text(value)
            if text:
                out.append({"paragraph_id": clean_text(pid), "text": text, "section": ""})
        elif isinstance(value, dict):
            payload = dict(value)
            payload.setdefault("paragraph_id", pid)
            rec = paragraph_record(payload, order=len(out) + 1, origin="paper")
            if rec and rec["text"]:
                out.append({"paragraph_id": rec["paragraph_id"] or clean_text(pid), "text": rec["text"], "section": rec["section"]})
    return out


def _looks_like_paragraph_map(mapping):
    keys = [k for k in mapping if isinstance(k, str) and k not in _META_KEYS and not k.startswith("_")]
    if not keys:
        return False
    id_like = sum(1 for k in keys if any(ch.isdigit() for ch in k) or k.lower().startswith(("p", "para", "sec")))
    dict_text = sum(1 for k in keys if isinstance(mapping[k], dict) and first_of(mapping[k], ["text", "content", "paragraph_text", "plain_text", "body", "sentence"]) not in (None, ""))
    return id_like * 2 >= len(keys) or dict_text * 2 >= len(keys)


def _paragraphs_from_list(items, default_section=""):
    out = []
    for index, item in enumerate(items, 1):
        if isinstance(item, str):
            text = clean_text(item)
            if text:
                out.append({"paragraph_id": "p%03d" % (len(out) + 1), "text": text, "section": default_section})
        elif isinstance(item, dict):
            sub = item.get("paragraphs")
            if isinstance(sub, list) and first_of(item, ["text", "content", "paragraph_text", "plain_text", "body", "raw", "sentence"]) in (None, ""):
                sec = clean_text(first_of(item, ["section", "section_title", "title", "heading"], default_section) or default_section)
                out.extend(_paragraphs_from_list(sub, sec))
                continue
            rec = paragraph_record(item, order=len(out) + 1, origin="paper")
            if rec and rec["text"]:
                pid = rec["paragraph_id"] or "p%03d" % (len(out) + 1)
                out.append({"paragraph_id": pid, "text": rec["text"], "section": rec["section"] or default_section})
    return out


def parse_paper_json(data, warnings, fname):
    """Extract paragraphs from a paper JSON file (dict, list, string or text field)."""
    if isinstance(data, str):
        out = []
        for index, block in enumerate(re.split(r"\n\s*\n", data), 1):
            text = clean_text(block)
            if text:
                out.append({"paragraph_id": "p%03d" % index, "text": text, "section": ""})
        return out
    if isinstance(data, list):
        out = _paragraphs_from_list(data)
        if not out:
            warnings.append("%s: no paragraphs found" % fname)
        return out
    if isinstance(data, dict):
        for key in ("paragraphs", "items", "records", "entries", "body", "sections", "blocks", "text_blocks", "passages", "paragraph_list"):
            value = data.get(key)
            if isinstance(value, list):
                out = _paragraphs_from_list(value)
                if out:
                    return out
            elif isinstance(value, dict):
                if _looks_like_paragraph_map(value):
                    out = _paragraphs_from_dict(value)
                    if out:
                        return out
                out = parse_paper_json(value, warnings, fname)
                if out:
                    return out
        for key in ("text", "content", "full_text", "plain_text"):
            value = data.get(key)
            if isinstance(value, str):
                return parse_paper_json(value, warnings, fname)
        if _looks_like_paragraph_map(data):
            out = _paragraphs_from_dict(data)
            if out:
                return out
        grouped = []
        for key, value in data.items():
            if isinstance(key, str) and key not in _META_KEYS and isinstance(value, list):
                grouped.extend(_paragraphs_from_list(value, clean_text(key)))
        if grouped:
            return grouped
        for key in ("paper", "document", "data", "article", "source", "material"):
            value = data.get(key)
            if isinstance(value, (dict, list)):
                out = parse_paper_json(value, warnings, fname)
                if out:
                    return out
    warnings.append("%s: no paragraphs found" % fname)
    return []


def _resolve_ref(value, table):
    if value in (None, ""):
        return None
    key = clean_text(value).lower()
    if key in table:
        return table[key]
    key2 = norm_doi(value)
    if key2 in table:
        return table[key2]
    base = Path(str(value).replace("\\", "/")).name.lower()
    return table.get(base)


def _build_resolver(sources):
    table = {}

    def _add(key, sid):
        key = str(key or "").strip().lower()
        if key:
            table.setdefault(key, sid)

    for rec in sources:
        sid = rec["source_id"]
        _add(sid, sid)
        if rec.get("doi"):
            d = norm_doi(rec["doi"])
            for key in (d, "doi:" + d, "https://doi.org/" + d):
                _add(key, sid)
        if rec.get("file"):
            base = Path(rec["file"].replace("\\", "/"))
            _add(base.name, sid)
            _add(base.stem, sid)
        if rec.get("title"):
            _add(rec["title"].casefold(), sid)
        role = str(rec.get("role") or "").strip().lower()
        if role:
            for key in (role, role + "_paper", role + "-material"):
                _add(key, sid)
            if role == "primary":
                for key in ("paper1", "paper_1", "first", "first_paper", "main_paper"):
                    _add(key, sid)
            elif role == "secondary":
                for key in ("paper2", "paper_2", "second", "second_paper", "new_paper"):
                    _add(key, sid)
    return table


def _is_under(path, base):
    try:
        Path(path).relative_to(base)
        return True
    except ValueError:
        return False


_AUX_DIRS = {"artifacts", "artifact", "aux", "auxiliary", "reference", "references", "supplement", "supplementary"}
_AUX_NAME_HINTS = ("publisher", "rubric", "gold", "expected", "answer_key")


def _is_auxiliary_unlisted(fp, base):
    """True for unlisted reference/artifact files that must not become paper sources."""
    try:
        parts = Path(fp).relative_to(base).parts[:-1]
    except ValueError:
        parts = Path(fp).parts[:-1]
    if any(part.lower() in _AUX_DIRS for part in parts):
        return True
    low = Path(fp).name.lower()
    return any(hint in low for hint in _AUX_NAME_HINTS)


def load_corpus(source, case_data=None):
    """Load and normalise a corpus from a directory, a case file, or a dict spec."""
    warnings = []
    case = {}
    if isinstance(source, dict):
        spec = source
        base = Path(spec.get("base_dir") or ".")
        paths = [base / f for f in (spec.get("files") or [])]
        case = spec.get("case") or case_data or {}
    else:
        p = Path(source)
        if p.is_file():
            base = p.parent
            if p.suffix.lower() == ".json":
                loaded = read_json(p)
                if isinstance(loaded, dict):
                    case = loaded
            if isinstance(case_data, dict):
                case = dict(case, **case_data)
            paths = discover(base)
            for sub in ("resources", "materials", "input"):
                if (base / sub).is_dir():
                    paths.extend(discover(base / sub))
        elif p.is_dir():
            base = p
            case = case_data if isinstance(case_data, dict) else {}
            paths = discover(p)
        else:
            raise CorpusError("input path does not exist: %s" % (p.name or str(p)))
    extras = []
    for key in ("corpus", "corpus_dir", "materials_dir", "files", "materials", "resources", "inputs", "attachments"):
        for text in _walk_strings(case.get(key)):
            if not isinstance(text, str) or not text.strip():
                continue
            t = text.strip()
            if "://" in t and not t.lower().startswith("file:"):
                continue
            if t.lower().startswith("file:"):
                t = t[5:]
            cand = base / t
            if cand.is_file() and cand not in paths:
                extras.append(cand)
            elif cand.is_dir():
                extras.extend(fp for fp in discover(cand) if fp not in paths)

    def _sort_key(fp):
        under = _is_under(fp, base)
        depth = len(fp.relative_to(base).parts) if under else 99
        return (0 if under else 1, depth, fp.as_posix())

    paths = sorted(set(paths + extras), key=_sort_key)
    manifest_data = None
    manifest_path = None
    material_path = None
    paper_paths = []
    for fp in paths:
        if not fp.is_file():
            continue
        name = fp.name.lower()
        if name in SKIP_NAMES or name.startswith("readme") or name.startswith("license"):
            continue
        suffix = fp.suffix.lower()
        if suffix == ".json" and "manifest" in name:
            if manifest_path is None:
                manifest_data = read_json(fp)
                manifest_path = fp
            continue
        if name == "material.json":
            material_path = fp
            continue
        if suffix in {".json", ".xml", ".txt"}:
            paper_paths.append(fp)
    paper_paths = sorted(set(paper_paths), key=_paper_sort_key)

    sources = parse_manifest(manifest_data, warnings) if manifest_data is not None else []
    if not sources:
        for index, fp in enumerate(paper_paths, 1):
            data = None
            if fp.suffix.lower() == ".json":
                try:
                    data = read_json(fp)
                except CorpusError as exc:
                    warnings.append(str(exc))
                    continue
            meta = data if isinstance(data, dict) else {}
            sid = first_of(meta, ["source_id", "paper_id", "id", "key"])
            role = _guess_role(fp.name)
            if not sid:
                sid = "S1" if role == "primary" else ("S2" if role == "secondary" else "S%d" % index)
            rec = {
                "source_id": clean_text(sid),
                "role": role or clean_text(first_of(meta, ["role"], "") or "").lower(),
                "doi": norm_doi(first_of(meta, ["doi", "DOI"], "") or ""),
                "title": clean_text(first_of(meta, ["title"], "") or ""),
                "authors": _author_list(first_of(meta, ["authors", "author"], [])),
                "license": clean_text(first_of(meta, ["license", "licence"], "") or ""),
                "file": _safe_rel(fp, base) if _is_under(fp, base) else fp.name,
                "sha256_claimed": "",
                "from_manifest": False,
            }
            sources.append(rec)
            warnings.append("source metadata for %s derived from %s; manifest entry missing" % (rec["source_id"], fp.name))
    seen_ids = set()
    unique_sources = []
    for rec in sources:
        sid = rec["source_id"]
        if sid in seen_ids:
            warnings.append("duplicate source_id %s; keeping first record" % sid)
            continue
        seen_ids.add(sid)
        unique_sources.append(rec)
    sources = unique_sources

    by_name = {}
    for fp in paths:
        if fp.is_file():
            by_name.setdefault(fp.name, fp)
    for rec in sources:
        fname = Path(str(rec.get("file") or "").replace("\\", "/")).name
        fp = by_name.get(fname) if fname else None
        if fp is not None and fp.is_file():
            actual = sha256_file(fp)
            rec["hash_actual"] = actual
            claimed = rec.get("sha256_claimed") or ""
            rec["hash_match"] = (claimed == actual) if claimed else None
            if claimed and claimed != actual:
                warnings.append("manifest hash mismatch for %s (%s)" % (rec["source_id"], fname))
            rec["file"] = fp.name
        else:
            rec["hash_actual"] = None
            rec["hash_match"] = None
            rec["file"] = fname
            if fname:
                warnings.append("manifest file for %s not found in input: %s" % (rec["source_id"], fname))

    table = _build_resolver(sources)
    resolver_file = {}
    for rec in sources:
        if rec.get("file"):
            resolver_file.setdefault(Path(rec["file"]).name.lower(), rec["source_id"])
    paper_paras = {}
    paper_files = []
    auxiliary = []
    deferred_xml = []
    main_paths = []
    for fp in paper_paths:
        if fp.suffix.lower() == ".xml" and fp.name.lower() not in resolver_file and sources:
            deferred_xml.append(fp)
        else:
            main_paths.append(fp)
    next_index = len(sources) + 1
    for fp in main_paths:
        rel_early = _safe_rel(fp, base) if _is_under(fp, base) else fp.name
        if fp.name.lower() not in resolver_file and sources and _is_auxiliary_unlisted(fp, base):
            auxiliary.append({"file": rel_early, "role": "auxiliary_file", "note": "unlisted reference/artifact file kept for inspection only; not treated as a paper source"})
            warnings.append("unlisted auxiliary file %s ignored as a paper source" % rel_early)
            continue
        suffix = fp.suffix.lower()
        data = None
        if suffix == ".json":
            try:
                data = read_json(fp)
            except CorpusError as exc:
                warnings.append(str(exc))
                continue
            paras = parse_paper_json(data, warnings, fp.name)
        elif suffix == ".xml":
            try:
                paras = parse_xml_paragraphs(fp.read_bytes(), fp.name)
            except CorpusError as exc:
                warnings.append(str(exc))
                continue
        else:
            try:
                raw = fp.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                warnings.append("%s: not valid UTF-8, skipped" % fp.name)
                continue
            paras = parse_paper_json(raw, warnings, fp.name)
        if not paras:
            continue
        rel = _safe_rel(fp, base) if _is_under(fp, base) else fp.name
        sid = resolver_file.get(fp.name.lower())
        if sid is None and isinstance(data, dict):
            embedded = first_of(data, ["source_id", "paper_id"])
            if embedded and clean_text(embedded).lower() in table:
                sid = table[clean_text(embedded).lower()]
        if sid is None:
            role = _guess_role(fp.name)
            if role:
                for rec in sources:
                    if rec.get("role") == role:
                        sid = rec["source_id"]
                        break
        if sid is None:
            embedded = first_of(data, ["source_id", "paper_id", "id"]) if isinstance(data, dict) else None
            sid = clean_text(embedded) if embedded else "S%d" % next_index
            next_index += 1
            if sid not in {rec["source_id"] for rec in sources}:
                meta = data if isinstance(data, dict) else {}
                sources.append({
                    "source_id": sid,
                    "role": _guess_role(fp.name),
                    "doi": norm_doi(first_of(meta, ["doi", "DOI"], "") or ""),
                    "title": clean_text(first_of(meta, ["title"], "") or ""),
                    "authors": _author_list(first_of(meta, ["authors", "author"], [])),
                    "license": clean_text(first_of(meta, ["license", "licence"], "") or ""),
                    "file": fp.name,
                    "sha256_claimed": "",
                    "from_manifest": False,
                    "hash_actual": sha256_file(fp),
                    "hash_match": None,
                })
                table[sid.lower()] = sid
                warnings.append("paper file %s not listed in manifest; derived source_id %s" % (fp.name, sid))
        source_meta = next((rec for rec in sources if rec.get("source_id") == sid), None)
        if source_meta is not None and isinstance(data, dict):
            _fill_meta(source_meta, _extract_meta(data))
        bucket = paper_paras.setdefault(sid, [])
        known = {item["paragraph_id"] for item in bucket}
        for item in paras:
            if item["paragraph_id"] in known:
                warnings.append("duplicate paragraph id %s in %s; kept first" % (item["paragraph_id"], fp.name))
                continue
            bucket.append({"paragraph_id": item["paragraph_id"], "text": item["text"], "section": item.get("section", ""), "origin": rel})
            known.add(item["paragraph_id"])
        paper_files.append({"file": rel, "source_id": sid, "paragraphs": len(paras)})

    _apply_root_metadata(sources, manifest_data, warnings, "corpus-manifest root")
    _apply_root_metadata(sources, case, warnings, "case root")
    deferred_parsed = []
    for fp in deferred_xml:
        rel = _safe_rel(fp, base) if _is_under(fp, base) else fp.name
        try:
            paras = parse_xml_paragraphs(fp.read_bytes(), fp.name)
        except (CorpusError, OSError) as exc:
            auxiliary.append({"file": rel, "role": "auxiliary_xml", "readable": False, "source_id": None, "note": "XML copy could not be parsed; ignored as a paper source"})
            warnings.append("auxiliary XML %s could not be parsed (%s); ignored as a paper source" % (rel, str(exc)[:80]))
            continue
        deferred_parsed.append({"file": rel, "paras": paras})

    ref_by_pid = {}
    for sid, bucket in paper_paras.items():
        for item in bucket:
            ref_by_pid.setdefault(item["paragraph_id"], []).append({"source_id": sid, "paragraph_id": item["paragraph_id"], "text": item["text"]})
    table = _build_resolver(sources)

    paragraphs = []
    seen = set()
    order = 0
    mat_seen = {}
    if material_path is not None:
        material_root = None
        try:
            index_data = read_json(material_path)
            raw_entries = list(iter_material_paragraphs(index_data, warnings))
            if isinstance(index_data, dict) and (any(isinstance(index_data.get(k), (list, dict)) for k in ("paragraphs", "items", "records", "entries", "material", "documents", "sections", "index", "paragraph_index")) or any(k in index_data for k in ("schema", "source_id", "paper_id"))):
                material_root = index_data
        except CorpusError as exc:
            warnings.append(str(exc))
            raw_entries = []
        if material_root is not None:
            _apply_root_metadata(sources, material_root, warnings, "material.json root")
        mat_rel = _safe_rel(material_path, base) if _is_under(material_path, base) else material_path.name
        for raw in raw_entries:
            order += 1
            rec = paragraph_record(raw, order=order, origin=mat_rel)
            if rec is None:
                warnings.append("material index entry %d is not an object or string; skipped" % order)
                continue
            raw_paper = None
            if isinstance(raw, dict):
                raw_paper = first_of(raw, ["source_id", "paper_id", "paper_key", "paper", "source", "document", "doc", "work_id", "article_id", "article", "doi", "paper_doi", "lookup", "_group_paper"])
            sid = _resolve_ref(raw_paper, table) if raw_paper not in (None, "") else None
            if sid is None and rec["source_id"]:
                sid = _resolve_ref(rec["source_id"], table)
            pid = rec["paragraph_id"]
            pid_given = bool(pid)
            text = rec["text"]
            if sid is None:
                cands = ref_by_pid.get(pid or "", [])
                if text:
                    same_text = [c for c in cands if c["text"] == text]
                    if len(same_text) == 1:
                        cands = same_text
                if len(cands) == 1:
                    sid = cands[0]["source_id"]
                    if not text:
                        text = cands[0]["text"]
                else:
                    sid = "unknown"
                    warnings.append("material index: cannot attribute paragraph %s to a paper; kept as source 'unknown'" % (pid or order))
            pos = mat_seen.get(sid, 0)
            bucket = paper_paras.get(sid, [])
            if not text:
                match = [item for item in bucket if item["paragraph_id"] == pid] if pid else []
                if match:
                    text = match[0]["text"]
                    if not rec["section"]:
                        rec["section"] = match[0].get("section", "")
                elif pos < len(bucket):
                    alt = bucket[pos]
                    text = alt["text"]
                    if not rec["section"]:
                        rec["section"] = alt.get("section", "")
                    if not pid_given:
                        pid = alt["paragraph_id"]
                    warnings.append("material index entry %d for %s had no text; filled from paper file paragraph %s by order" % (order, sid, alt["paragraph_id"]))
                else:
                    warnings.append("material index paragraph %s/%s has no text and no paper-file match; skipped" % (sid, pid or order))
                    continue
            if not pid:
                for item in bucket:
                    if text and item["text"] == text:
                        pid = item["paragraph_id"]
                        break
                if not pid:
                    pid = "%s-p%03d" % (sid, order)
                    warnings.append("material index entry %d has no paragraph_id; generated %s" % (order, pid))
            key = (sid, pid)
            if key in seen:
                warnings.append("duplicate paragraph %s/%s; kept first" % key)
                continue
            seen.add(key)
            mat_seen[sid] = pos + 1
            paragraphs.append({"source_id": sid, "paragraph_id": pid, "text": text, "section": rec["section"], "order": order, "origin": rec["origin"]})

    ordered_sources = [rec["source_id"] for rec in sources]
    for sid in paper_paras:
        if sid not in ordered_sources:
            ordered_sources.append(sid)
    by_key = {(p["source_id"], p["paragraph_id"]): p for p in paragraphs}
    for sid in ordered_sources:
        for item in paper_paras.get(sid, []):
            key = (sid, item["paragraph_id"])
            if key in by_key:
                if by_key[key]["text"] != item["text"]:
                    warnings.append("text variant for paragraph %s/%s between material index and paper file; kept material index text" % key)
                continue
            order += 1
            rec = {"source_id": sid, "paragraph_id": item["paragraph_id"], "text": item["text"], "section": item.get("section", ""), "order": order, "origin": item["origin"]}
            paragraphs.append(rec)
            by_key[key] = rec

    for entry in deferred_parsed:
        paras = entry["paras"]
        rel = entry["file"]
        if not paras:
            auxiliary.append({"file": rel, "role": "auxiliary_xml", "readable": False, "source_id": None, "note": "XML copy has no paragraphs; ignored as a paper source"})
            warnings.append("auxiliary XML %s has no paragraphs; ignored as a paper source" % rel)
            continue
        role = _guess_role(Path(rel).name)
        target = None
        if role:
            for rec in sources:
                if rec.get("role") == role:
                    target = rec["source_id"]
                    break
        if target is None:
            xids = {it["paragraph_id"] for it in paras}
            overlap = {}
            for p in paragraphs:
                if p["paragraph_id"] in xids:
                    overlap[p["source_id"]] = overlap.get(p["source_id"], 0) + 1
            if len(overlap) == 1:
                target = next(iter(overlap))
        target_has_text = bool(target and any(p["source_id"] == target for p in paragraphs))
        if target and not target_has_text:
            for it in paras:
                order += 1
                paragraphs.append({"source_id": target, "paragraph_id": it["paragraph_id"], "text": it["text"], "section": it.get("section", ""), "order": order, "origin": rel})
                paper_paras.setdefault(target, []).append({"paragraph_id": it["paragraph_id"], "text": it["text"], "section": it.get("section", ""), "origin": rel})
            paper_files.append({"file": rel, "source_id": target, "paragraphs": len(paras), "role": "adopted_xml"})
            warnings.append("XML %s adopted as paragraph text for %s because no other paragraph source was found" % (rel, target))
            continue
        matched, mismatches, mismatch_total = 0, [], 0
        for it in paras:
            found = None
            if target:
                for p in paragraphs:
                    if p["source_id"] == target and p["paragraph_id"] == it["paragraph_id"]:
                        found = p
                        break
            if found is None:
                cand = [p for p in paragraphs if p["paragraph_id"] == it["paragraph_id"]]
                if len(cand) == 1:
                    found = cand[0]
            if found is None:
                cand = [p for p in paragraphs if p["text"] == it["text"]]
                if len(cand) == 1:
                    found = cand[0]
            if found is None:
                continue
            matched += 1
            if found["text"] != it["text"]:
                mismatch_total += 1
                if len(mismatches) < 3:
                    mismatches.append({"paragraph_id": found["paragraph_id"], "xml_chars": len(it["text"]), "indexed_chars": len(found["text"])})
        auxiliary.append({
            "file": rel, "role": "auxiliary_xml", "readable": True, "source_id": target,
            "paragraphs_in_file": len(paras), "matched_paragraphs": matched,
            "text_mismatch_count": mismatch_total, "text_mismatches": mismatches,
            "note": "raw XML copy kept for cross-checking only; not counted as a separate paper, paragraph or cross-paper evidence",
        })
        if matched < len(paras):
            warnings.append("auxiliary XML %s: %d of %d paragraphs could not be matched to indexed paragraphs; kept for reference only" % (rel, len(paras) - matched, len(paras)))
        if mismatch_total:
            warnings.append("auxiliary XML %s: %d paragraph text variant(s) vs indexed text (first: %s); indexed material text is authoritative" % (rel, mismatch_total, mismatches[0]["paragraph_id"]))
        if target is None:
            warnings.append("auxiliary XML %s: no source matched by role or paragraph id; kept for reference only" % rel)

    if any(p["source_id"] == "unknown" for p in paragraphs) and "unknown" not in {rec["source_id"] for rec in sources}:
        sources.append({"source_id": "unknown", "role": "", "doi": "", "title": "", "authors": [], "license": "", "file": "", "sha256_claimed": "", "from_manifest": False, "hash_actual": None, "hash_match": None})
    if not paragraphs:
        raise CorpusError("no readable paragraphs found in corpus input")

    corpus = {
        "schema": SCHEMA,
        "input": base.name or "input",
        "files": {
            "manifest": _safe_rel(manifest_path, base) if manifest_path else None,
            "material_index": _safe_rel(material_path, base) if material_path else None,
            "papers": paper_files,
            "auxiliary": auxiliary,
        },
        "sources": sources,
        "paragraphs": paragraphs,
        "warnings": warnings,
    }
    corpus["acronym_definitions"] = detect_acronym_definitions(corpus)
    corpus["acronym_conflicts"] = acronym_conflicts(corpus)
    per_source = {}
    for p in paragraphs:
        per_source[p["source_id"]] = per_source.get(p["source_id"], 0) + 1
    corpus["stats"] = {
        "sources": len(sources),
        "paragraphs": len(paragraphs),
        "per_source": {rec["source_id"]: per_source.get(rec["source_id"], 0) for rec in sources},
        "digest": corpus_digest(corpus),
    }
    return corpus


_ACRO = re.compile(r"([A-Za-z][A-Za-z0-9\-]*(?:\s+[A-Za-z0-9\-]+){0,7})\s*\(\s*([A-Z][A-Z0-9\-]{1,9})s?\s*\)")
_STOP = {"of", "the", "and", "for", "in", "on", "with", "a", "an", "to", "by", "using", "from", "at"}


def _expansion_tail(prefix, acronym):
    words = prefix.split()
    acr = "".join(ch for ch in acronym if ch.isalpha()).upper()
    if not acr:
        return None
    exact, prefix_hit = None, None
    for start in range(len(words)):
        cand = words[start:]
        if len(cand) > 9:
            continue
        letters = "".join(w[0].upper() for w in cand if w[0].isalpha() and w.lower() not in _STOP)
        if letters == acr and exact is None:
            exact = " ".join(cand)
        if letters.startswith(acr) and prefix_hit is None:
            prefix_hit = " ".join(cand)
    return exact or prefix_hit


def detect_acronym_definitions(corpus):
    """Find inline definitions such as 'Full Name (ABC)' with paragraph evidence."""
    defs = []
    for p in corpus.get("paragraphs", []):
        for m in _ACRO.finditer(p["text"]):
            prefix, acronym = m.group(1), m.group(2)
            expansion = _expansion_tail(prefix, acronym)
            if not expansion or len(identity_name(expansion)) < 3:
                continue
            defs.append({
                "acronym": acronym,
                "expansion": clean_text(expansion),
                "source_id": p["source_id"],
                "paragraph_id": p["paragraph_id"],
                "quote": clean_text(m.group(0)),
                "char_start": m.start(),
                "char_end": m.end(),
            })
    return defs


def acronym_conflicts(corpus):
    """Acronyms defined with different expansions (same name, different object)."""
    groups = {}
    for d in detect_acronym_definitions(corpus):
        groups.setdefault(d["acronym"].upper(), []).append(d)
    conflicts = []
    for acr in sorted(groups):
        items = groups[acr]
        by_expansion = {}
        for d in items:
            by_expansion.setdefault(identity_name(d["expansion"]), []).append(d)
        keys = sorted(by_expansion)
        if len(keys) < 2:
            continue
        distinct = True
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if a in b or b in a:
                    distinct = False
        if not distinct:
            continue
        conflicts.append({
            "kind": "acronym_conflict",
            "acronym": acr,
            "expansions": [{"expansion": by_expansion[k][0]["expansion"], "term": by_expansion[k][0]["acronym"], "source_id": by_expansion[k][0]["source_id"], "paragraph_id": by_expansion[k][0]["paragraph_id"], "quote": by_expansion[k][0]["quote"], "char_start": by_expansion[k][0]["char_start"], "char_end": by_expansion[k][0]["char_end"], "match": "exact"} for k in keys],
            "sources": sorted({d["source_id"] for d in items}),
            "reason": "same acronym has different expansions; these objects must not be merged",
        })
    return conflicts


def corpus_digest(corpus):
    payload = {
        "sources": [{k: rec.get(k) for k in ("source_id", "doi", "title", "authors", "license", "role")} for rec in corpus.get("sources", [])],
        "paragraphs": [[p["source_id"], p["paragraph_id"], p["text"]] for p in corpus.get("paragraphs", [])],
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")
    return hashlib.sha256(blob).hexdigest()


def index_paragraphs(corpus):
    return {(p["source_id"], p["paragraph_id"]): p for p in corpus.get("paragraphs", [])}


def source_map(corpus):
    return {rec["source_id"]: rec for rec in corpus.get("sources", [])}
