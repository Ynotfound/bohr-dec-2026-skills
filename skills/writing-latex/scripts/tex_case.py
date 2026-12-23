"""Tolerant case/input discovery for harness runs (stdlib only).

The official harness may place materials anywhere under the input directory: explicit
paths in case.json, an environment/resources.yaml manifest, embedded file strings or
file trees, or a plain directory tree. This module finds a LaTeX project, compiler logs
and a template spec without assuming one fixed layout and never raises on malformed
inputs.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from latex_io import load_json
from tex_rules import SPEC_LIST_KEYS

MAX_SCAN_FILES = 600
MAX_FILE_BYTES = 8 * 1024 * 1024
SNIFF_BYTES = 65536
TEXT_EXT = (".tex", ".bib", ".sty", ".cls", ".bst", ".def", ".clo", ".txt", ".md", ".log",
            ".json", ".yaml", ".yml", ".csv", ".dat")
SUPPORT_EXT = (".sty", ".cls", ".bst", ".def", ".clo")
GRAPHICS_EXT = (".pdf", ".png", ".jpg", ".jpeg", ".eps")
SCAN_EXT = TEXT_EXT + GRAPHICS_EXT
_LOG_MARKERS = ("This is pdfTeX", "This is XeTeX", "This is LuaTeX", "This is e-TeX")
_TEX_RE = re.compile(r"\\documentclass(?![A-Za-z@])|\\begin\s*\{document\}|\\section\*?\{|\\usepackage")
_FILE_TOKEN_RE = re.compile(
    r"[A-Za-z0-9_./@+-]+\.(?:tex|bib|log|sty|cls|bst|def|clo|pdf|png|jpg|jpeg|eps|json|yaml|yml|txt|csv|dat)",
    re.I)
_FILENAME_RE = re.compile(r"^[A-Za-z0-9_./@+-]+\.[A-Za-z0-9]{1,6}$")
_SPEC_HINTS = set(SPEC_LIST_KEYS) | {"engine", "bib_backend", "main"}
_TASK_KEYS = ("task", "instruction", "instructions", "prompt", "question", "description", "request",
              "requirement", "requirements", "brief", "user_request")
_TEX_KEYS = ("tex", "latex", "main_tex", "maintex", "tex_source", "latex_source", "manuscript",
             "document", "document_tex", "source_code", "final_tex", "input_tex", "paper_tex")
_LOG_KEYS = ("log", "build_log", "compiler_log", "compile_log", "log_text", "tex_log", "buildlog")
_SPEC_KEYS = ("spec", "template_spec", "template_requirements", "requirements", "constraints", "template")
_CONTENT_KEYS = ("content", "contents", "text", "body", "source", "code", "data", "value")
_NAME_KEYS = ("name", "filename", "file_name", "path", "file", "relpath", "target")
_DIR_KEYS = ("project", "project_dir", "project_path", "projectdir", "source_dir", "sourcedir",
             "root", "root_dir", "rootdir", "folder", "directory", "workdir", "workspace", "repo")
_SKIP_STR_KEYS = ("caseid", "id", "taskid", "outputcontract", "outputs", "contract", "deliverables",
                  "expectedoutput", "expectedoutputs", "resultschema")


def _norm_key(key):
    return re.sub(r"[^a-z0-9_]", "", str(key or "").lower())


def _read_text(path, limit=SNIFF_BYTES):
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > MAX_FILE_BYTES:
            return None
        return p.read_bytes()[:limit].decode("utf-8", "replace")
    except OSError:
        return None


def looks_like_tex(text):
    return bool(text) and bool(_TEX_RE.search(text[:SNIFF_BYTES]))


def looks_like_log(text):
    if not text:
        return False
    if any(m in text[:4096] for m in _LOG_MARKERS):
        return True
    head = text[:SNIFF_BYTES]
    bangs = len(re.findall(r"(?m)^! ", head))
    ctxs = len(re.findall(r"(?m)^l\.\d+", head))
    return (bangs >= 2 and ctxs >= 1) or (bangs >= 1 and ctxs >= 1 and ".tex:" in head)


def looks_like_filename(key):
    key = str(key or "")
    return bool(_FILENAME_RE.match(key)) and not key.startswith(".") and ".." not in key


def normalize_rel(name):
    s = str(name or "").replace("\\", "/").strip()
    while s.startswith("./"):
        s = s[2:]
    if not s or s.startswith("/") or ".." in s.split("/"):
        return None
    if not re.fullmatch(r"[A-Za-z0-9._@+-]+(?:/[A-Za-z0-9._@+-]+)*", s):
        return None
    return s


def _safe_name(name, default):
    rel = normalize_rel(name)
    if rel:
        return rel
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or default)).strip("._") or default
    return base


def classify(path):
    p = Path(path)
    ext = p.suffix.lower()
    name = p.name.lower()
    if ext == ".tex":
        return "tex"
    if ext == ".bib":
        return "bib"
    if ext in SUPPORT_EXT:
        return "support"
    if ext in GRAPHICS_EXT:
        return "graphics"
    if ext in (".log", ".txt", ".md", ".out"):
        if name.startswith("task"):
            return "task"
        text = _read_text(p)
        if looks_like_log(text):
            return "log"
        if ext in (".txt", ".out") and looks_like_tex(text):
            return "tex"
        return "doc"
    if ext in (".yaml", ".yml"):
        return "yaml"
    if ext == ".json":
        return "json"
    return "other"


def extract_embedded(case, warnings=None):
    """Pull file contents, logs, specs and task prose embedded directly in case.json."""
    warnings = warnings if warnings is not None else []
    files, logs, specs, task_parts = {}, [], [], []

    def add_file(name, content):
        if not isinstance(content, str) or not content.strip():
            return
        rel = _safe_name(name, "main.tex")
        if not rel.lower().endswith(".tex") and looks_like_tex(content):
            base = rel.rsplit(".", 1)[0] if "." in Path(rel).name else rel
            rel = base + ".tex"
        if rel and rel not in files:
            files[rel] = content

    def pick_name(node):
        for k in _NAME_KEYS:
            v = node.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return None

    def walk(node, key=""):
        if isinstance(node, dict):
            keys = list(node.keys())
            if keys and all(isinstance(k, str) and looks_like_filename(k) for k in keys) and all(
                    isinstance(v, str) for v in node.values()):
                for k, v in node.items():
                    add_file(k, v)
                return
            name = pick_name(node)
            for k, v in node.items():
                kl = _norm_key(k)
                if kl in _TASK_KEYS and isinstance(v, str) and len(v.strip()) > 20:
                    task_parts.append(v)
                if isinstance(v, str):
                    s = v.strip()
                    if not s:
                        continue
                    if kl in _TEX_KEYS or (looks_like_tex(v) and len(v) > 20):
                        fname = name or (k if looks_like_filename(k) else
                                         ("main.tex" if "main.tex" not in files else
                                          "embedded_%d.tex" % (len(files) + 1)))
                        add_file(fname, v)
                        continue
                    if kl in _LOG_KEYS or looks_like_log(v):
                        logs.append(v)
                        continue
                    if name and kl in _CONTENT_KEYS and kl != "source":
                        add_file(name, v)
                        continue
                    if kl in _TASK_KEYS:
                        if len(s) > 20:
                            task_parts.append(v)
                        continue
                    if kl in _SKIP_STR_KEYS:
                        continue
                elif isinstance(v, dict):
                    if kl in _SPEC_KEYS and (set(map(str, v.keys())) & _SPEC_HINTS):
                        specs.append(v)
                        continue
                    walk(v, k)
                elif isinstance(v, list):
                    if kl in _TASK_KEYS and all(isinstance(x, str) for x in v):
                        task_parts.append("\n".join(v))
                        continue
                    for j, item in enumerate(v):
                        if isinstance(item, dict):
                            lk = {_norm_key(x) for x in item.keys()}
                            if lk & set(_NAME_KEYS) and lk & set(_CONTENT_KEYS) and len(lk) <= 4:
                                nm = pick_name(item)
                                ct = next((item[x] for x in _CONTENT_KEYS if isinstance(item.get(x), str)), None)
                                if nm and ct is not None:
                                    add_file(nm, ct)
                                    continue
                        walk(item, "%s[%d]" % (k, j))
        elif isinstance(node, list):
            for item in node:
                walk(item, key)
    try:
        walk(case)
    except RecursionError:
        warnings.append("case JSON is nested too deeply; embedded extraction stopped")
    if isinstance(case, dict):
        direct = {k: case[k] for k in SPEC_LIST_KEYS + ("engine", "bib_backend", "main") if k in case}
        if set(direct) & set(SPEC_LIST_KEYS):
            specs.append(direct)
    return {"files": files, "logs": logs, "specs": specs, "task_parts": task_parts}


def collect_paths(case, roots):
    """Collect candidate paths referenced as strings inside case.json."""
    refs = []

    def add(path):
        try:
            p = Path(path).resolve()
        except OSError:
            return
        if p not in refs:
            refs.append(p)

    def walk(node, key=""):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, k)
        elif isinstance(node, list):
            for item in node:
                walk(item, key)
        elif isinstance(node, str):
            s = node.strip()
            if not s or len(s) > 300 or "\n" in s or looks_like_tex(s) or looks_like_log(s):
                return
            if not (_FILE_TOKEN_RE.fullmatch(s) or ("/" in s and " " not in s)):
                return
            for root in roots:
                try:
                    cand = Path(s) if os.path.isabs(s) else Path(root) / s
                    if cand.exists():
                        add(cand)
                        return
                except OSError:
                    continue
    try:
        walk(case)
    except RecursionError:
        pass
    return refs


def find_resources_yaml(roots):
    for root in roots:
        d = Path(root)
        if not d.is_dir():
            continue
        for name in ("resources.yaml", "resources.yml"):
            try:
                hits = sorted(d.rglob(name))
            except OSError:
                hits = []
            if hits:
                return hits[0]
    return None


def parse_resources_yaml(path):
    path = Path(path)
    base = path.parent
    text = _read_text(path, 512 * 1024) or ""
    hits = []
    for m in _FILE_TOKEN_RE.finditer(text):
        tok = m.group(0)
        while tok.startswith("./"):
            tok = tok[2:]
        for root in (base, base.parent):
            try:
                cand = root / tok
                if cand.exists():
                    rp = cand.resolve()
                    if rp not in hits:
                        hits.append(rp)
                    break
            except OSError:
                continue
    return {"path": path.resolve(), "dir": base.resolve(), "files": hits}


def _spec_score(obj):
    if not isinstance(obj, dict):
        return 0
    keys = set(map(str, obj.keys()))
    return len(keys & set(SPEC_LIST_KEYS)) * 2 + len(keys & {"engine", "bib_backend", "main"})


def _spec_from_json(path):
    try:
        obj = load_json(path)
    except ValueError:
        return None
    if _spec_score(obj):
        return obj
    if isinstance(obj, dict):
        for key in ("spec", "template_spec", "requirements", "template"):
            nested = obj.get(key)
            if _spec_score(nested):
                return nested
    return None


def _main_candidates(tex_items):
    out = []
    for item in tex_items:
        text = item.get("text")
        if text is None:
            text = _read_text(item["path"]) or ""
        if looks_like_tex(text) and re.search(r"\\documentclass(?![A-Za-z@])", text):
            out.append(item)
    return out


def _rel_label(path, roots):
    p = Path(path)
    for root in roots:
        try:
            rp = Path(root).resolve()
        except OSError:
            continue
        try:
            return p.resolve().relative_to(rp).as_posix(), rp
        except (OSError, ValueError):
            continue
    return p.name, None


def list_project_files(project_root, exclude_paths=(), warnings=None):
    """List files that belong to the LaTeX project (sources, bib, support, graphics, small data)."""
    root = Path(project_root)
    exclude = set()
    for item in exclude_paths or ():
        if item is None:
            continue
        try:
            exclude.add(Path(item).resolve())
        except OSError:
            pass
    out = []
    try:
        for p in sorted(root.rglob("*")):
            if not p.is_file():
                continue
            try:
                rp = p.resolve()
            except OSError:
                continue
            if rp in exclude:
                continue
            rel = p.relative_to(root).as_posix()
            if any(part.startswith(".") or part in ("__pycache__", "node_modules") for part in rel.split("/")):
                continue
            ext = p.suffix.lower()
            if ext == ".log" or ext not in SCAN_EXT:
                continue
            try:
                if ext in (".json", ".yaml", ".yml", ".md", ".txt") and p.stat().st_size > 2 * 1024 * 1024:
                    continue
            except OSError:
                continue
            if ext == ".json":
                head = _read_text(rp, 4096) or ""
                if '"output_contract"' in head or '"case_id"' in head:
                    continue
            if ext in (".txt", ".md") and looks_like_log(_read_text(rp)):
                continue
            out.append(rel)
            if len(out) >= 400:
                if warnings is not None:
                    warnings.append("project file list truncated at 400 files")
                break
    except OSError:
        return []
    out.sort()
    return out


def discover(case_path=None, task_path=None, case=None, work_dir=None, extra_roots=None,
             warnings=None):
    warnings = warnings if warnings is not None else []
    notes = []
    case_path = Path(case_path).resolve() if case_path and Path(case_path).is_file() else None
    task_path = Path(task_path).resolve() if task_path and Path(task_path).is_file() else None
    roots = []
    for cand in [case_path.parent if case_path else None, task_path.parent if task_path else None,
                 *[Path(x) for x in (extra_roots or [])], Path("/input")]:
        if cand is None:
            continue
        try:
            if cand.is_dir() and cand.resolve() not in roots:
                roots.append(cand.resolve())
        except OSError:
            continue
    if task_path is None:
        for root in roots:
            for name in ("task.md", "task.txt"):
                cand = root / name
                if cand.is_file():
                    task_path = cand.resolve()
                    break
            if task_path:
                break
    task_text = ""
    task_label = None
    if task_path:
        task_text = _read_text(task_path, 512 * 1024) or ""
        task_label, _ = _rel_label(task_path, roots)
    if case is None:
        case = {}
        if case_path:
            try:
                case = load_json(case_path)
            except ValueError as exc:
                warnings.append("case JSON could not be parsed: " + str(exc)[:120])
        if not isinstance(case, dict):
            warnings.append("case JSON root is not an object; treating as empty")
            case = {}

    # embedded material in case.json
    embedded = extract_embedded(case, warnings)
    if not task_text and embedded["task_parts"]:
        task_text = "\n\n".join(embedded["task_parts"])
    emb_dir = None
    if embedded["files"] and work_dir is not None:
        emb_dir = Path(work_dir) / "embedded_files"
        try:
            if emb_dir.exists():
                import shutil
                shutil.rmtree(emb_dir, ignore_errors=True)
            for rel, content in sorted(embedded["files"].items()):
                dest = emb_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(content.encode("utf-8"))
        except OSError as exc:
            warnings.append("could not materialize embedded files: " + type(exc).__name__)
            emb_dir = None

    # resources.yaml manifest
    resources_info = None
    res_yaml = find_resources_yaml(roots)
    res_files = []
    if res_yaml is not None:
        try:
            resources_info = parse_resources_yaml(res_yaml)
            res_files = resources_info["files"]
        except OSError:
            resources_info = None
    res_label = None
    if res_yaml is not None:
        res_label, _ = _rel_label(res_yaml, roots)

    # inventory: files scanned from roots + referenced paths + resources manifest
    inventory = []
    seen = set()

    def add_inv(path, source, kind=None, rel=None):
        try:
            p = Path(path).resolve()
            if not p.is_file() or p.stat().st_size > MAX_FILE_BYTES:
                return
        except OSError:
            return
        if p in seen:
            return
        seen.add(p)
        if kind is None:
            kind = classify(p)
        if rel is None:
            rel, _ = _rel_label(p, roots)
        inventory.append({"path": p, "rel": rel, "kind": kind, "source": source})

    for root in roots:
        try:
            entries = sorted(root.rglob("*"))
        except OSError:
            continue
        for p in entries:
            if len(inventory) >= MAX_SCAN_FILES:
                warnings.append("input scan truncated at %d files" % MAX_SCAN_FILES)
                break
            try:
                if not p.is_file():
                    continue
                rel = p.relative_to(root).as_posix()
            except (OSError, ValueError):
                continue
            if any(part.startswith(".") or part in ("__pycache__", "node_modules", "output",
                                                    "work", "skills") for part in rel.split("/")):
                continue
            if p.suffix.lower() not in SCAN_EXT:
                continue
            if p.suffix.lower() == ".json" and p.stat().st_size > 512 * 1024:
                continue
            add_inv(p, "input", rel=rel)
    for p in res_files:
        add_inv(p, "resources.yaml")
    for p in collect_paths(case, roots):
        try:
            if p.is_dir():
                for sub in sorted(p.rglob("*")):
                    if len(inventory) >= MAX_SCAN_FILES:
                        break
                    if sub.is_file() and sub.suffix.lower() in SCAN_EXT:
                        add_inv(sub, "case.json")
            else:
                add_inv(p, "case.json")
        except OSError:
            continue
    if emb_dir is not None:
        for rel in sorted(embedded["files"]):
            add_inv(emb_dir / rel, "case.json", rel=rel)

    # explicit directory hints from case.json
    dir_hints = []
    def walk_dirs(node, key=""):
        if isinstance(node, dict):
            for k, v in node.items():
                kl = _norm_key(k)
                if isinstance(v, str) and kl in _DIR_KEYS:
                    for root in roots + [case_path.parent if case_path else None]:
                        if root is None:
                            continue
                        try:
                            cand = Path(v) if os.path.isabs(v) else Path(root) / v
                            if cand.is_dir() and cand.resolve() not in dir_hints:
                                dir_hints.append(cand.resolve())
                        except OSError:
                            continue
                walk_dirs(v, k)
        elif isinstance(node, list):
            for item in node:
                walk_dirs(item, key)
    try:
        walk_dirs(case)
    except RecursionError:
        pass

    # project root candidates
    tex_items = [i for i in inventory if i["kind"] == "tex" or i["path"].suffix.lower() == ".tex"]
    for item in tex_items:
        if "text" not in item:
            item["text"] = _read_text(item["path"]) or ""
    mains = _main_candidates(tex_items)
    root_scores = {}

    def score_root(root):
        root = Path(root)
        try:
            rp = root.resolve()
        except OSError:
            return None
        files_under = []
        try:
            for p in rp.rglob("*"):
                if p.is_file() and p.suffix.lower() in SCAN_EXT:
                    files_under.append(p)
        except OSError:
            pass
        texs = [p for p in files_under if p.suffix.lower() == ".tex"]
        score = len(texs)
        if any(looks_like_tex(_read_text(p)) and re.search(r"\\documentclass(?![A-Za-z@])", _read_text(p) or "")
               for p in texs):
            score += 12
        if (rp / "main.tex").is_file():
            score += 4
        if any(p.suffix.lower() == ".bib" for p in files_under):
            score += 2
        if any(p.name == "main.log" for p in files_under):
            score += 1
        if rp in dir_hints:
            score += 6
        return rp, score

    candidates = []
    for item in mains:
        candidates.append(item["path"].parent)
    if not mains:
        for item in tex_items:
            candidates.append(item["path"].parent)
    for d in dir_hints:
        if any(d.rglob("*.tex")):
            candidates.append(d)
    for ref in collect_paths(case, roots):
        if ref.is_dir() and any(ref.rglob("*.tex")):
            candidates.append(ref)
        elif ref.is_file() and ref.suffix.lower() == ".tex":
            candidates.append(ref.parent)
    if res_yaml is not None:
        try:
            for p in res_yaml.parent.rglob("*.tex"):
                candidates.append(p.parent)
                break
        except OSError:
            pass
    for cand in candidates:
        sc = score_root(cand)
        if sc is None:
            continue
        rp, score = sc
        if rp not in root_scores or score > root_scores[rp]:
            root_scores[rp] = score
    project_root = None
    if root_scores:
        project_root = sorted(root_scores.items(), key=lambda kv: (-kv[1], len(str(kv[0])), str(kv[0])))[0][0]
        ranked = sorted(root_scores.items(), key=lambda kv: (-kv[1], len(str(kv[0])), str(kv[0])))
        if len(ranked) > 1 and ranked[1][1] >= ranked[0][1]:
            notes.append("multiple candidate project roots; using %s" % project_root.name)

    project_files = []
    project_source = None
    main_hint = None
    if project_root is not None:
        if case_path and project_root == case_path.parent:
            project_source = "case directory"
        elif res_yaml is not None and project_root == res_yaml.parent:
            project_source = "resources.yaml directory"
        elif emb_dir is not None and (emb_dir == project_root or emb_dir in project_root.parents):
            project_source = "embedded in case.json"
        else:
            project_source = "input directory"
        project_files = list_project_files(project_root, (case_path, task_path, res_yaml), warnings)
        # main hint from case fields
        for key in ("main", "main_tex", "main_file", "mainfile", "entry"):
            if isinstance(case, dict) and isinstance(case.get(key), str):
                cand = normalize_rel(case[key])
                if cand and (project_root / cand).is_file() and cand.endswith(".tex"):
                    main_hint = cand
                    break
        if main_hint is None and mains:
            inside = [m for m in mains if m["path"].parent == project_root or project_root in m["path"].parents]
            if inside:
                inside.sort(key=lambda m: (len(m["path"].relative_to(project_root).parts),
                                           len(str(m["path"])), str(m["path"])))
                main_hint = inside[0]["path"].relative_to(project_root).as_posix()
        if not project_files and emb_dir is not None:
            project_root = emb_dir
            project_files = sorted(rel for rel in embedded["files"])

    # logs
    log_items = []
    for item in inventory:
        if item["kind"] == "log":
            text = _read_text(item["path"], 4 * 1024 * 1024) or ""
            log_items.append({"path": item["path"], "label": item["rel"], "text": text,
                              "source": item["source"]})
    for idx, text in enumerate(embedded["logs"]):
        label = "embedded_log_%d.log" % (idx + 1)
        log_path = None
        if work_dir is not None:
            try:
                ld = Path(work_dir) / "embedded_logs"
                ld.mkdir(parents=True, exist_ok=True)
                log_path = ld / label
                log_path.write_bytes(text.encode("utf-8"))
            except OSError:
                log_path = None
        log_items.append({"path": log_path, "label": label, "text": text, "source": "case.json"})
    stem = Path(main_hint).stem if main_hint else "main"

    def log_rank(entry):
        text = entry.get("text") or ""
        bangs = len(re.findall(r"(?m)^! ", text))
        name = Path(entry["label"]).name.lower()
        return (0 if name == stem + ".log" else 1, -bangs, -len(text), entry["label"])

    log_items.sort(key=log_rank)
    logs = []
    for entry in log_items:
        clean = {"label": entry["label"], "source": entry["source"], "chars": len(entry.get("text") or "")}
        clean["_path"] = str(entry["path"]) if entry.get("path") else None
        clean["_text"] = entry.get("text") or ""
        logs.append(clean)

    # spec
    spec = None
    spec_source = None
    best = 0
    for obj in embedded["specs"]:
        sc = _spec_score(obj)
        if sc > best:
            best, spec, spec_source = sc, obj, "case.json"
    for item in inventory:
        if item["kind"] != "json":
            continue
        name = Path(item["rel"]).name.lower()
        bonus = 2 if name.startswith("spec") or name.startswith("requirement") or "template" in name else 0
        obj = _spec_from_json(item["path"])
        if obj is None:
            continue
        sc = _spec_score(obj) + bonus
        if sc > best:
            best, spec, spec_source = sc, obj, item["rel"]
    if spec is not None:
        notes.append("template spec loaded from " + str(spec_source))

    return {
        "case": case, "case_path": str(case_path) if case_path else None,
        "case_label": case_path.name if case_path else None,
        "task_label": task_label, "task_text": task_text,
        "project_root": str(project_root) if project_root else None,
        "project_source": project_source, "project_files": project_files,
        "main_hint": main_hint, "logs": logs, "spec": spec, "spec_source": spec_source,
        "resources_yaml": res_label, "embedded_files": sorted(embedded["files"]),
        "notes": notes, "warnings": warnings,
    }
