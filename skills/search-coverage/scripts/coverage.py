#!/usr/bin/env python3
"""Command line entry for the search-coverage skill (standard library only, offline)."""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import cov_core as core

DEFAULT_CASE = "/input/case.json"
DEFAULT_OUTPUT_DIR = "/app/output"
NO_SCAN = "--no-scan" in sys.argv[1:]
MATERIAL_EXTS = (".json", ".jsonl", ".csv", ".tsv")
MAX_MATERIAL_FILES = 24
MAX_MATERIAL_BYTES = 500 * 1024
SCAN_SUBDIRS = ("materials", "attachments", "inputs", "data", "materials/data", "inputs/materials")
SKIP_FILE_NAMES = {"task.md", "result.json", "report.json", "summary.md", "normalized_case.json"}
ROLE_RULES = (
    ("reference_graph", re.compile(r"(reference|ref|citation)[_\-\s.]*(graph|network|edges|nodes)|^graph$", re.I)),
    ("import_state", re.compile(r"import", re.I)),
    ("quality", re.compile(r"(workflow|quality|review|adjudicat|spot.?check|manual.?check|audit|rubric|protocol|复核|抽检|质控)", re.I)),
    ("reference", re.compile(r"(^|[_\-\s.])(references?|refs?|gold[_\-\s.]?set|corpus|seed[_\-\s.]?papers|known[_\-\s.]?set)([_\-\s.]|$)", re.I)),
    ("concept", re.compile(r"(concept|synonym|lexicon|thesaurus|vocab)", re.I)),
    ("iteration", re.compile(r"(iteration|round|supplement|stage)", re.I)),
    ("query", re.compile(r"(queries|query|search[_\-\s.]?log|search[_\-\s.]?plan|strategy|strings)", re.I)),
    ("response", re.compile(r"(response|crossref|europepmc|europe[_\-\s.]?pmc|pubmed|openalex|publisher|raw[_\-\s.]?records|search[_\-\s.]?results|retrieval|api)", re.I)),
)

USAGE = """usage: coverage.py <command> [args] [--no-scan]
commands:
  inspect <case.json>            detect structure, candidate fields and mapping problems
  run <case.json> <out_dir>      write report.json and summary.md into out_dir
  verify <case.json> <out_dir>   recompute from case.json and verify out_dir/report.json (and result.json if present)
  result <case.json> <out_dir> [result_path]  write a contract-shaped result.json from the report
  baseline <case.json>           print naive vs verified comparison
  demo <out_dir>                 run the bundled fictional asset and print the comparison
notes:
  <case.json> defaults to /input/case.json and <out_dir> to /app/output when omitted and that path exists.
  Sibling material files (json/jsonl/csv/tsv) next to the case or in materials/, attachments/, inputs/, data/
  are scanned and attached automatically unless --no-scan is given.
"""


def load_json(path):
    target = Path(path)
    if not target.is_file():
        raise core.InputError("input file not found: %s" % path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise core.InputError("input is not valid UTF-8 text: %s (%s)" % (path, exc))
    except OSError as exc:
        raise core.InputError("cannot read %s: %s" % (path, exc))
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise core.InputError("invalid JSON in %s at line %d column %d: %s" % (path, exc.lineno, exc.colno, exc.msg))


def load_material(path, suffix):
    target = Path(path)
    try:
        text = target.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise core.InputError("material is not valid UTF-8 text: %s (%s)" % (target.name, exc))
    if suffix == ".json":
        return json.loads(text)
    if suffix == ".jsonl":
        rows = []
        for line in text.splitlines():
            line = line.strip()
            if line:
                rows.append(json.loads(line))
        return rows
    if suffix == ".tsv":
        return [dict(row) for row in csv.DictReader(text.splitlines(), delimiter="\t")]
    return [dict(row) for row in csv.DictReader(text.splitlines())]


def classify_material(path):
    stem = Path(path).stem.lower()
    for role, pattern in ROLE_RULES:
        if pattern.search(stem):
            return role
    return "other"


def write_text(path, text):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def dump_json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def _collect_material_paths(node, out, depth=0):
    if depth > 5:
        return
    if isinstance(node, str):
        text = node.strip()
        if len(text) <= 200 and text.lower().endswith(MATERIAL_EXTS) and "\n" not in text:
            out.append(text)
    elif isinstance(node, list):
        for item in node[:50]:
            _collect_material_paths(item, out, depth + 1)
    elif isinstance(node, dict):
        for key in sorted(node.keys()):
            _collect_material_paths(node[key], out, depth + 1)


def _id_keys_for(kind):
    if kind == "reference":
        return ("ref_id", "id", "key", "label", "record_id", "ref")
    return ("query_id", "id", "qid", "name", "label")


def _collect_ids(value, kind, out):
    if isinstance(value, list):
        for item in value:
            _collect_ids(item, kind, out)
    elif isinstance(value, dict):
        for key in _id_keys_for(kind):
            if key in value and isinstance(value[key], (str, int)) and not isinstance(value[key], bool):
                text = str(value[key]).strip()
                if text:
                    out.add(text)
                break
        for key in ("queries", "iterations", "search_queries"):
            if isinstance(value.get(key), list):
                _collect_ids(value[key], kind, out)


def _rename_colliding_ids(value, kind, used):
    if isinstance(value, list):
        return [_rename_colliding_ids(item, kind, used) for item in value]
    if isinstance(value, dict):
        item = dict(value)
        id_key = None
        for key in _id_keys_for(kind):
            if key in item and isinstance(item[key], (str, int)) and not isinstance(item[key], bool) and str(item[key]).strip():
                id_key = key
                break
        if id_key is not None:
            current = str(item[id_key]).strip()
            if current in used:
                base = current
                n = 2
                while current in used:
                    current = "%s_%d" % (base, n)
                    n += 1
                item[id_key] = current
            used.add(current)
        for key in ("queries", "iterations", "search_queries"):
            if isinstance(item.get(key), list):
                item[key] = _rename_colliding_ids(item[key], kind, used)
        return item
    return value


def attach_named(raw, key, value):
    candidate = key
    existing = raw.get(key)
    if isinstance(existing, str):
        raw[key] = value
        return key
    n = 2
    while candidate in raw:
        candidate = "%s_%d" % (key, n)
        n += 1
    raw[candidate] = value
    return candidate


def attach_generic(raw, stem, value):
    key = re.sub(r"[^0-9A-Za-z_]+", "_", stem).strip("_").lower() or "material"
    return attach_named(raw, key, value)


def attach_reference(raw, value, used_ids):
    refs_raw, _, _, _ = core.locate_lists(raw)
    items = value if isinstance(value, list) else ([value] if isinstance(value, dict) else [])
    incoming = [item for item in items if isinstance(item, dict)]
    if not incoming:
        return None
    existing = []
    if isinstance(refs_raw, list):
        existing = list(refs_raw)
    elif refs_raw is not None:
        existing = core._coerce_records(refs_raw, "ref_id") or []
    _collect_ids(existing, "reference", used_ids)
    renamed = _rename_colliding_ids(incoming, "reference", used_ids)
    raw["reference_set"] = existing + renamed
    return "reference_set"


def attach_queries(raw, value, used_ids):
    _, _, queries_raw, _ = core.locate_lists(raw)
    existing = []
    if isinstance(queries_raw, list):
        existing = list(queries_raw)
    elif queries_raw is not None:
        existing = core._coerce_records(queries_raw, "query_id") or []
    _collect_ids(existing, "query", used_ids)
    if isinstance(value, list):
        incoming = value
    elif isinstance(value, dict):
        if isinstance(value.get("iterations"), list):
            incoming = value["iterations"]
        elif isinstance(value.get("queries"), list):
            incoming = [value]
        elif isinstance(value.get("queries"), dict):
            incoming = core._coerce_records(value["queries"], "query_id") or []
        else:
            incoming = [value]
    else:
        return None
    incoming = [item for item in incoming if isinstance(item, dict)]
    if not incoming:
        return None
    renamed = _rename_colliding_ids(incoming, "query", used_ids)
    raw["queries"] = existing + renamed
    return "queries"


def attach_concepts(raw, value):
    items = value if isinstance(value, list) else ([value] if isinstance(value, dict) else None)
    if isinstance(value, dict) and isinstance(value.get("concepts"), list):
        items = value["concepts"]
    if not items:
        return None
    existing = []
    if isinstance(raw.get("concepts"), list):
        existing = list(raw["concepts"])
    raw["concepts"] = existing + items
    return "concepts"


POINTER_SKIP_KEYS = {"case_id", "caseid", "id", "ref_id", "reference_id", "query_id", "iteration_id",
                     "state_id", "doi", "pmid", "arxiv", "title", "abstract", "expression", "query",
                     "query_string", "search_query", "text", "description", "note", "notes", "source",
                     "research_question", "status", "reason", "url", "link", "role", "name", "label",
                     "output_contract"}
POINTER_HITS_KEYS = {"hits", "hits_file", "response", "response_file", "api_response", "api_response_file",
                     "raw_response", "raw_response_file", "response_path", "hits_path", "result_file",
                     "results_file", "records_file", "items_file", "output", "output_file", "raw_file",
                     "retrieval_file", "api_file", "hit_list", "returned_records", "retrieved_records",
                     "results", "items", "records"}
INPLACE_KEYS = (set(core.REF_LIST_KEYS) | set(core.QUERY_LIST_KEYS) | set(core.IMPORT_KEYS)
                | set(core.CONCEPT_KEYS)
                | {"reference_graph", "graph", "quality_review", "quality", "workflows", "workflow",
                   "review", "adjudication", "concepts"})
MAX_POINTER_FILES = 50


def _looks_like_material_path(text):
    if not isinstance(text, str):
        return False
    probe = text.strip()
    if not probe or len(probe) > 200 or "\n" in probe or "\r" in probe:
        return False
    if "://" in probe or probe.startswith("/") or re.match(r"^[A-Za-z]:", probe):
        return False
    if ".." in re.split(r"[\\/]+", probe):
        return False
    return probe.lower().endswith(MATERIAL_EXTS)


def _is_hits_pointer(key):
    low = str(key or "").strip().lower()
    return ("response" in low or low in POINTER_HITS_KEYS
            or low.startswith("hits_") or low.endswith("_hits"))


def _pointer_inplace(key, depth):
    low = str(key or "").strip().lower()
    if low in INPLACE_KEYS or _is_hits_pointer(low):
        return True
    if depth > 0 and low.endswith("_file") and "/" not in low:
        if any(tag in low for tag in ("hit", "query", "ref", "import", "quality", "review", "graph",
                                      "result", "record", "item", "output", "retrieval", "api")):
            return True
    return False


def _pointer_role(key, path):
    if _is_hits_pointer(key):
        return "hits"
    role = classify_material(path)
    if role == "other":
        role = "pointer"
    return role


def _resolve_explicit_pointers(node, base, base_resolved, main_resolved, state, depth=0, key=None):
    # Explicit pointer fields: load a referenced material file in place of the path string.
    if depth > 6 or state["count"] >= MAX_POINTER_FILES:
        return node
    if isinstance(node, dict):
        for name in list(node.keys()):
            if str(name).strip().lower() in POINTER_SKIP_KEYS:
                continue
            value = node[name]
            if isinstance(value, str):
                if not _looks_like_material_path(value) or not _pointer_inplace(name, depth):
                    continue
                node[name] = _resolve_explicit_pointers(value, base, base_resolved, main_resolved, state, depth + 1, name)
            elif isinstance(value, (dict, list)):
                node[name] = _resolve_explicit_pointers(value, base, base_resolved, main_resolved, state, depth + 1, name)
        return node
    if isinstance(node, list):
        for index, item in enumerate(node):
            if isinstance(item, (dict, list)):
                node[index] = _resolve_explicit_pointers(item, base, base_resolved, main_resolved, state, depth + 1, key)
        return node
    if isinstance(node, str):
        probe = node.strip()
        if not _looks_like_material_path(probe):
            return node
        label = probe.replace("\\", "/")
        state["handled"].add(label)
        path = base / label
        try:
            resolved = path.resolve()
            resolved.relative_to(base_resolved)
        except (OSError, ValueError):
            state["skipped"].append({"name": label, "reason": "outside_input_dir", "pointer": key})
            return node
        if main_resolved is not None and resolved == main_resolved:
            state["skipped"].append({"name": label, "reason": "main_input_reference", "pointer": key})
            return node
        if not path.is_file():
            state["skipped"].append({"name": label, "reason": "explicit_material_not_found", "pointer": key})
            return node
        if path.suffix.lower() not in MATERIAL_EXTS:
            state["skipped"].append({"name": label, "reason": "unsupported_extension", "pointer": key})
            return node
        try:
            size = path.stat().st_size
        except OSError:
            state["skipped"].append({"name": label, "reason": "stat_failed", "pointer": key})
            return node
        if size > MAX_MATERIAL_BYTES:
            state["skipped"].append({"name": label, "reason": "too_large", "bytes": size, "pointer": key})
            return node
        try:
            value = load_material(path, path.suffix.lower())
        except (ValueError, OSError, UnicodeDecodeError) as exc:
            state["skipped"].append({"name": label, "reason": "unreadable", "detail": type(exc).__name__, "pointer": key})
            return node
        if value in (None, [], {}):
            state["skipped"].append({"name": label, "reason": "empty", "pointer": key})
            return node
        state["count"] += 1
        state["resolved"].add(resolved)
        state["scanned"].append({"name": label, "role": _pointer_role(key, path), "bytes": size,
                                 "attached_as": key or label, "explicit": True, "in_place": True})
        return value
    return node


def expand_materials(raw, base_dir, main_path):
    """Scan sibling material files next to the case and attach them deterministically."""
    scan = {"scanned": [], "skipped": [], "note": ""}
    if NO_SCAN:
        scan["note"] = "附加材料扫描已按 --no-scan 关闭"
        raw["input_scan"] = scan
        return raw
    base = Path(base_dir)
    try:
        base_resolved = base.resolve()
    except OSError:
        base_resolved = base
    try:
        main_resolved = Path(main_path).resolve()
    except OSError:
        main_resolved = None
    pointer_state = {"scanned": scan["scanned"], "skipped": scan["skipped"], "resolved": set(),
                     "handled": set(), "count": 0}
    raw = _resolve_explicit_pointers(raw, base, base_resolved, main_resolved, pointer_state)
    explicit_paths = []
    _collect_material_paths(raw, explicit_paths)
    targets = []
    seen = set()
    for rel in sorted(set(explicit_paths)):
        if rel.strip().replace("\\", "/") in pointer_state["handled"]:
            continue
        targets.append((base / rel, True, rel))
    dirs = [base] + [base / sub for sub in SCAN_SUBDIRS if (base / sub).is_dir()]
    for folder in dirs:
        try:
            entries = sorted(folder.iterdir(), key=lambda item: item.name.lower())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_file() or entry.suffix.lower() not in MATERIAL_EXTS:
                continue
            if entry.name.lower() in SKIP_FILE_NAMES:
                continue
            try:
                resolved = entry.resolve()
            except OSError:
                continue
            if main_resolved is not None and resolved == main_resolved:
                continue
            if resolved in seen:
                continue
            seen.add(resolved)
            targets.append((entry, False, entry.name))
    attached_count = pointer_state["count"]
    used_ref_ids = set()
    used_qids = set()
    handled = set(pointer_state["resolved"])
    for path, is_explicit, label in targets:
        try:
            resolved = path.resolve()
        except OSError:
            scan["skipped"].append({"name": label, "reason": "unresolvable_path"})
            continue
        if main_resolved is not None and resolved == main_resolved:
            continue
        if resolved in handled:
            continue
        handled.add(resolved)
        if not path.is_file():
            if is_explicit:
                scan["skipped"].append({"name": label, "reason": "explicit_material_not_found"})
            continue
        try:
            size = path.stat().st_size
        except OSError:
            scan["skipped"].append({"name": label, "reason": "stat_failed"})
            continue
        if size > MAX_MATERIAL_BYTES:
            scan["skipped"].append({"name": label, "reason": "too_large", "bytes": size})
            continue
        if attached_count >= MAX_MATERIAL_FILES:
            scan["skipped"].append({"name": label, "reason": "file_limit_reached"})
            continue
        role = classify_material(path)
        if not is_explicit and role == "other":
            scan["skipped"].append({"name": label, "reason": "unrecognized_role"})
            continue
        try:
            value = load_material(path, path.suffix.lower())
        except (ValueError, OSError, UnicodeDecodeError) as exc:
            scan["skipped"].append({"name": label, "reason": "unreadable", "detail": type(exc).__name__})
            continue
        if value in (None, [], {}):
            scan["skipped"].append({"name": label, "reason": "empty"})
            continue
        if role == "reference_graph":
            attached_as = attach_named(raw, "reference_graph", value)
        elif role == "import_state":
            attached_as = attach_named(raw, "import_states", value)
        elif role == "reference":
            attached_as = attach_reference(raw, value, used_ref_ids)
        elif role in ("query", "iteration"):
            attached_as = attach_queries(raw, value, used_qids)
        elif role == "concept":
            attached_as = attach_concepts(raw, value)
        else:
            attached_as = attach_generic(raw, path.stem, value)
        if attached_as is None:
            scan["skipped"].append({"name": label, "reason": "no_usable_records"})
            continue
        attached_count += 1
        scan["scanned"].append({"name": label, "role": role, "bytes": size,
                                "attached_as": attached_as, "explicit": bool(is_explicit)})
    scan["note"] = "已检查 %d 个附加材料文件并附加 %d 个（单文件上限 %d 字节，最多 %d 个）" % (
        len(scan["scanned"]) + len(scan["skipped"]), attached_count, MAX_MATERIAL_BYTES, MAX_MATERIAL_FILES)
    raw["input_scan"] = scan
    return raw


def load_case(path):
    raw = load_json(path)
    if not isinstance(raw, dict):
        return raw
    try:
        base = Path(path).resolve().parent
    except OSError:
        base = Path(path).parent
    return expand_materials(raw, base, path)


def emit_run(raw, out_dir):
    report = core.run_case(raw)
    out = Path(out_dir)
    write_text(out / "report.json", dump_json(report))
    write_text(out / "summary.md", core.render_summary(report))
    cov = report["coverage"]
    return report, {
        "ok": True,
        "case_id": report["case_id"],
        "out_dir": str(out),
        "report": str(out / "report.json"),
        "summary": str(out / "summary.md"),
        "eligible": cov["eligible"],
        "matched": cov["matched"],
        "coverage": cov["coverage"],
        "misses": len(report["misses"]),
        "warnings": len(report["diagnostics"]["warnings"]),
        "errors": len(report["diagnostics"]["errors"]),
        "stop": report["supplement"]["recommended_stop"]["decision"],
        "quality_adjudications": report["quality_review"]["adjudication_count"],
        "import_scope": report["import_state"]["scope"],
        "input_scan_scanned": len(report["input_scan"].get("scanned") or []),
    }


def _default_args(args, command):
    if args:
        return args
    if Path(DEFAULT_CASE).is_file():
        if command in ("inspect", "baseline"):
            return [DEFAULT_CASE]
        return [DEFAULT_CASE, DEFAULT_OUTPUT_DIR]
    return args


def cmd_inspect(args):
    args = _default_args(args, "inspect")
    if len(args) != 1:
        raise core.InputError(USAGE)
    raw = load_case(args[0])
    info = core.inspect_case(raw)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_run(args):
    args = _default_args(args, "run")
    if len(args) != 2:
        raise core.InputError(USAGE)
    raw = load_case(args[0])
    _, brief = emit_run(raw, args[1])
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args):
    args = _default_args(args, "verify")
    if len(args) != 2:
        raise core.InputError(USAGE)
    raw = load_case(args[0])
    report_path = Path(args[1]) / "report.json"
    if not report_path.is_file():
        raise core.InputError("report.json not found in %s; run the run command first" % args[1])
    report = load_json(str(report_path))
    result = core.verify_report(raw, report)
    result_path = Path(args[1]) / "result.json"
    if result_path.is_file():
        try:
            stored = load_json(str(result_path))
        except core.InputError as exc:
            result["checks"].append({"name": "result_json_readable", "ok": False, "detail": str(exc)})
        else:
            result["checks"].extend(core.verify_result(raw, report, stored)["checks"])
        result["result_checked"] = True
        result["ok"] = all(item["ok"] for item in result["checks"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def cmd_result(args):
    args = _default_args(args, "result")
    if len(args) not in (2, 3):
        raise core.InputError(USAGE)
    raw = load_case(args[0])
    out = Path(args[1])
    report, _ = emit_run(raw, out)
    result = core.build_result(raw, report)
    target = Path(args[2]) if len(args) == 3 else out / "result.json"
    write_text(target, dump_json(result))
    contract = result.get("contract_fields_status") or {}
    budget = result.get("output_budget") or {}
    brief = {
        "ok": True,
        "case_id": result["case_id"],
        "status": result["status"],
        "result": str(target),
        "report": str(out / "report.json"),
        "summary": str(out / "summary.md"),
        "eligible": report["coverage"]["eligible"],
        "matched": report["coverage"]["matched"],
        "coverage": report["coverage"]["coverage"],
        "misses": len(report["misses"]),
        "missing_contract_fields": contract.get("missing", []),
        "uncertainties": len(result["uncertainties"]),
        "result_chars": budget.get("final_chars"),
        "result_within_budget": budget.get("within_budget"),
        "preserved_stubbed_sections": result.get("preserved_stubbed_sections", []),
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_baseline(args):
    args = _default_args(args, "baseline")
    if len(args) != 1:
        raise core.InputError(USAGE)
    raw = load_case(args[0])
    report = core.run_case(raw)
    brief = {
        "case_id": report["case_id"],
        "coverage": report["coverage"],
        "miss_category_counts": report["miss_category_counts"],
        "baseline": report["baseline"],
        "stop": report["supplement"]["recommended_stop"],
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


def cmd_demo(args):
    if len(args) != 1:
        raise core.InputError(USAGE)
    asset = HERE.parent / "assets" / "demo_case.json"
    raw = load_case(str(asset))
    report, brief = emit_run(raw, args[0])
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    print("")
    print(core.render_summary(report))
    return 0


COMMANDS = {
    "inspect": cmd_inspect,
    "run": cmd_run,
    "verify": cmd_verify,
    "result": cmd_result,
    "baseline": cmd_baseline,
    "demo": cmd_demo,
}


def _safe_error_text(exc):
    text = str(exc).replace("\r", " ").replace("\n", " ").strip()
    return text[:300]


def _failure_result_target(command, args):
    try:
        if command == "result":
            if len(args) == 3:
                return Path(args[2])
            if len(args) >= 2:
                return Path(args[1]) / "result.json"
        elif command == "run" and len(args) >= 2:
            return Path(args[1]) / "result.json"
        elif command == "demo" and len(args) >= 1:
            return Path(args[0]) / "result.json"
    except (TypeError, ValueError, OSError):
        return None
    return None


def _write_failure_result(command, args, exc):
    target = _failure_result_target(command, args)
    if target is None:
        return None
    detail = _safe_error_text(exc)
    result = {
        "schema": core.RESULT_SCHEMA,
        "case_id": "",
        "status": "failed",
        "status_reasons": ["脚本在命令 %s 执行时遇到未预期错误（%s），未完成覆盖率重算" % (command, type(exc).__name__)],
        "error": {"type": type(exc).__name__, "message": detail},
        "coverage": None,
        "references": [],
        "hits": [],
        "misses": [],
        "queries": [],
        "uncertainties": [{"type": "script_error", "detail": type(exc).__name__}],
        "limitations": ["脚本异常终止，未完成覆盖率重算；本结果不包含任何覆盖率或命中结论。"],
        "output_budget": {"limit_chars": core.RESULT_BUDGET_CHARS, "trims": [], "final_chars": 0, "within_budget": True},
        "change_log": [{"step": "error_fallback", "note": "捕获未预期异常后写出的诚实失败结果，未使用预制答案或人工改数"}],
    }
    result["output_budget"]["final_chars"] = len(json.dumps(result, ensure_ascii=False))
    result["output_budget"]["within_budget"] = result["output_budget"]["final_chars"] <= core.RESULT_BUDGET_CHARS
    try:
        write_text(target, dump_json(result))
    except (OSError, ValueError, TypeError):
        return None
    return str(target)


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except (ValueError, OSError):
                pass
    argv = [item for item in argv if item != "--no-scan"]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0 if argv else 2
    command = COMMANDS.get(argv[0])
    if command is None:
        sys.stderr.write("error: unknown command %r\n%s" % (argv[0], USAGE))
        return 2
    try:
        return command(argv[1:])
    except core.InputError as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 2
    except core.QueryError as exc:
        sys.stderr.write("error: query expression rejected: %s\n" % exc)
        return 2
    except OSError as exc:
        sys.stderr.write("error: file system problem: %s\n" % exc)
        return 2
    except Exception as exc:
        written = _write_failure_result(argv[0], argv[1:], exc)
        msg = "error: unexpected %s: %s" % (type(exc).__name__, _safe_error_text(exc))
        if written:
            msg += " (failure result written)"
        sys.stderr.write(msg + "\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
