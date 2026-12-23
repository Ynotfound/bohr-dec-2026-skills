"""Harness-first case runner and input inventory for the reading-figures skill.

`figure_skill.py case` is the zero-argument entry point for the fixed cases:
it reads /input/case.json (tolerantly, whatever its shape), lists the actual
image, PDF and table materials, probes decodable images for panel rectangles,
writes /app/work/case_probe.json plus an honest undetermined-only partial
/app/output/result.json, and prints the shortest next steps. No number is
ever invented: every placeholder answer is `undetermined` with a reason, so
the partial already passes scripts/figaudit.py until real readings replace it.
`extract` converts an image to PNG or exports embedded raster images from a
PDF so PDF-only material can still reach probe/ticks/digitize.
"""
from __future__ import annotations

import json
import re
import zlib
from pathlib import Path

from figio import FigError, write_json
from figdecode import decode_image, write_rgb_png
import figimage
import figtable

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp",
              ".ppm", ".pgm", ".pbm", ".pnm"}
TABLE_EXTS = {".csv", ".tsv", ".tab", ".txt", ".md", ".markdown", ".html", ".htm",
              ".json", ".jsonl", ".dat"}
PDF_EXTS = {".pdf"}
MAX_DEPTH = 4
STANDARD_FIELDS = ["case_id", "status", "status_reason", "results", "evidence",
                   "uncertainty", "missing", "verification", "changes"]
CASE_KEYS = ("case_id", "caseId", "caseID", "id", "task_id", "taskId")


def _has_pillow():
    try:
        import PIL.Image  # noqa: F401
        return True
    except Exception:
        return False


def header_dims(data):
    """Read width/height/format from magic bytes without decoding pixels."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
            return {"width": int.from_bytes(data[16:20], "big"),
                    "height": int.from_bytes(data[20:24], "big"),
                    "format": "png", "header_only": True}
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seglen = int.from_bytes(data[i + 2:i + 4], "big")
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                              0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h = int.from_bytes(data[i + 5:i + 7], "big")
                    w = int.from_bytes(data[i + 7:i + 9], "big")
                    return {"width": w, "height": h, "format": "jpeg", "header_only": True,
                            "progressive": marker in (0xC2, 0xC6, 0xCA, 0xCE)}
                if seglen < 2:
                    break
                i += 2 + seglen
            return {"format": "jpeg", "header_only": True}
        if data[:2] == b"BM" and len(data) >= 26:
            w = int.from_bytes(data[18:22], "little", signed=True)
            h = int.from_bytes(data[22:26], "little", signed=True)
            return {"width": abs(w), "height": abs(h), "format": "bmp", "header_only": True}
        if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
            return {"width": int.from_bytes(data[6:8], "little"),
                    "height": int.from_bytes(data[8:10], "little"),
                    "format": "gif", "header_only": True}
        if data[:4] in (b"II*\x00", b"MM\x00*"):
            return {"format": "tiff", "header_only": True}
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return {"format": "webp", "header_only": True}
        if data[:1] == b"P" and data[1:2] in (b"1", b"2", b"3", b"4", b"5", b"6"):
            toks = data[:120].split()
            if len(toks) >= 3 and toks[1].isdigit() and toks[2].isdigit():
                return {"width": int(toks[1]), "height": int(toks[2]),
                        "format": "pnm", "header_only": True}
    except Exception:
        pass
    return {}


def _err_text(exc, limit=160):
    text = str(exc) if not isinstance(exc, type) else exc.__name__
    text = re.sub(r"[^ -~]+", " ", text).strip()
    return text[:limit] or type(exc).__name__


def probe_image_file(path, rel):
    """Inventory one image: header dimensions, then a guarded decode and panel probe."""
    p = Path(path)
    entry = {"file": rel, "size_bytes": p.stat().st_size, "kind": "image"}
    try:
        data = p.read_bytes()
    except OSError as exc:
        entry["error"] = f"read failed: {type(exc).__name__}"
        return entry
    if not data:
        entry["error"] = "empty file"
        return entry
    entry.update(header_dims(data))
    w, h = entry.get("width"), entry.get("height")
    pillow = _has_pillow()
    too_big = isinstance(w, int) and isinstance(h, int) and not pillow and (
        w * h > 6000000 or (entry.get("format") == "jpeg" and w * h > 1200000))
    if too_big:
        entry["decoded"] = False
        entry["error"] = (f"decoding skipped for speed without Pillow ({w}x{h} {entry.get('format')}); "
                          "convert to PNG or use an environment with Pillow")
        return entry
    try:
        img = decode_image(str(p))
        entry["decoded"] = True
        entry["width"], entry["height"] = img["width"], img["height"]
        entry["format"] = img.get("format") or entry.get("format")
        masks = figimage.build_masks(img)
        layout = figimage.find_panels(img, masks=masks)
        summ = figimage.image_summary(img, masks=masks, layout=layout)
        entry["background"] = summ["background"]
        entry["light_background"] = summ["light_background"]
        entry["panels"] = [{"id": pn["id"], "frame": pn.get("frame"),
                            "bbox_px": [pn["left"], pn["top"], pn["right"], pn["bottom"]],
                            "width": pn.get("width"), "height": pn.get("height")}
                           for pn in summ["panels"]]
        entry["colors"] = [f"{c['hex']}:{c['pixels']}" for c in summ["colors"][:6]]
        entry["flags"] = sorted({f.get("code", "?") for f in summ["flags"]})
    except FigError as exc:
        entry["decoded"] = False
        entry["error"] = _err_text(exc)
    except Exception as exc:  # never crash the inventory on a corrupt file
        entry["decoded"] = False
        entry["error"] = _err_text(exc)
    return entry


def probe_table_file(path, rel):
    """Inventory one table file; parse failures are recorded, never raised."""
    p = Path(path)
    entry = {"file": rel, "size_bytes": p.stat().st_size, "kind": "table"}
    try:
        table = figtable.load_table(str(p))
        entry.update({"parsed": True, "format": table.get("format"),
                      "header": table.get("header"), "n_rows": table.get("n_rows"),
                      "n_cols": table.get("n_cols"), "sample_rows": table.get("rows", [])[:5]})
    except FigError as exc:
        entry["parsed"] = False
        entry["error"] = _err_text(exc)
    except Exception as exc:
        entry["parsed"] = False
        entry["error"] = _err_text(exc)
    return entry


def pdf_info(path, rel):
    """Lightweight PDF inventory without external libraries."""
    p = Path(path)
    entry = {"file": rel, "size_bytes": p.stat().st_size, "kind": "pdf"}
    try:
        data = p.read_bytes()
    except OSError as exc:
        entry["error"] = f"read failed: {type(exc).__name__}"
        return entry
    entry["pdf_header"] = data[:5] == b"%PDF-"
    entry["encrypted"] = b"/Encrypt" in data
    entry["pages_estimate"] = len(re.findall(rb"/Type\s*/Page[^s]", data))
    entry["image_streams"] = len(re.findall(rb"/Subtype\s*/Image", data))
    entry["note"] = ("run `figure_skill.py extract <pdf> --out DIR` to export embedded raster images, "
                     "or render pages to PNG with the environment PDF tool, then probe/digitize the PNG")
    return entry


def scan_input(input_dir, case_path=None):
    """List every material below the input directory in a deterministic order."""
    root = Path(input_dir)
    rcase = Path(case_path).resolve() if case_path else None
    images, tables, pdfs, documents, others = [], [], [], [], []
    for p in sorted(root.rglob("*"), key=lambda q: q.as_posix().lower()):
        if not p.is_file():
            continue
        parts = p.relative_to(root).parts
        rel = p.relative_to(root).as_posix()
        if len(parts) > MAX_DEPTH or any(part.startswith(".") or part == "__pycache__" for part in parts):
            continue
        if rcase is not None and p.resolve() == rcase:
            continue
        if rel == "task.md" or rel.lower() == "readme.md" or rel.lower() == "instructions.md":
            documents.append({"file": rel, "size_bytes": p.stat().st_size})
            continue
        ext = p.suffix.lower()
        if ext in IMAGE_EXTS:
            images.append(probe_image_file(p, rel))
        elif ext in PDF_EXTS:
            pdfs.append(pdf_info(p, rel))
        elif ext in TABLE_EXTS:
            if re.search(r"(^|/)case[^/]*\.json$", rel.lower()):
                continue
            tables.append(probe_table_file(p, rel))
        else:
            others.append({"file": rel, "size_bytes": p.stat().st_size, "kind": "other"})
    return {"images": images, "tables": tables, "pdfs": pdfs,
            "documents": documents, "others": others}


def _as_id_list(value):
    out = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                v = item.get("id") or item.get("qid") or item.get("key")
                if v not in (None, ""):
                    out.append(str(v))
    elif isinstance(value, str) and value.strip():
        out.append(value.strip())
    return out


def parse_questions(case):
    """Normalise questions of any common shape to [{'id','text',...}]."""
    raw = None
    for key in ("questions", "tasks", "items", "subquestions"):
        if isinstance(case.get(key), (list, dict)) and case[key]:
            raw = case[key]
            break
    items = []
    if isinstance(raw, list):
        for i, q in enumerate(raw):
            if isinstance(q, dict):
                explicit = any(q.get(k) not in (None, "") for k in ("id", "qid", "key"))
                qid = q.get("id") or q.get("qid") or q.get("key") or f"Q{i + 1}"
                text = q.get("text") or q.get("question") or q.get("prompt") or q.get("title") or ""
                rec = {"id": str(qid), "text": str(text), "from_dict": explicit}
                for k in ("unit", "panel", "figure", "answer_type", "target"):
                    if q.get(k) not in (None, ""):
                        rec[k] = q[k]
                items.append(rec)
            elif isinstance(q, str) and q.strip():
                items.append({"id": f"Q{i + 1}", "text": q.strip(), "from_dict": False})
    elif isinstance(raw, dict):
        for k, v in raw.items():
            text = v.get("text") if isinstance(v, dict) else v
            items.append({"id": str(k), "text": str(text or ""), "from_dict": True})
    return items


def _default_for(type_name, field):
    t = str(type_name or "").strip().lower()
    f = str(field or "").strip().lower()
    if f in ("artifacts", "files", "deliverables", "outputs", "attachments"):
        return []
    if t in ("list", "array"):
        return []
    if t in ("dict", "object", "mapping"):
        return {}
    if t in ("str", "string", "text"):
        return ""
    if t in ("bool", "boolean"):
        return False
    return None


def parse_contract(case):
    """Read output_contract (or contract) fields and required answer ids leniently."""
    raw = {}
    if isinstance(case, dict):
        for key in ("output_contract", "contract", "outputContract"):
            v = case.get(key)
            if isinstance(v, dict) and v:
                raw = v
                break
    fields_raw = raw.get("required_fields")
    if fields_raw is None:
        fields_raw = raw.get("fields")
    required_fields, defaults = [], {}
    if isinstance(fields_raw, dict):
        for k, spec in fields_raw.items():
            required_fields.append(str(k))
            t = spec if isinstance(spec, str) else (spec.get("type") if isinstance(spec, dict) else "")
            defaults[str(k)] = _default_for(t, k)
    elif isinstance(fields_raw, list):
        for item in fields_raw:
            if isinstance(item, str) and item.strip():
                required_fields.append(item.strip())
            elif isinstance(item, dict) and item.get("name"):
                name = str(item["name"])
                required_fields.append(name)
                defaults[name] = _default_for(item.get("type"), name)
    questions = parse_questions(case) if isinstance(case, dict) else []
    req_answers = (_as_id_list(raw.get("required_answers")) or _as_id_list(raw.get("answers"))
                   or (_as_id_list(case.get("required_answers")) if isinstance(case, dict) else [])
                   or (_as_id_list(case.get("answers")) if isinstance(case, dict) else []))
    if not req_answers:
        req_answers = [q["id"] for q in questions if q.get("from_dict")]
        if not req_answers:
            req_answers = [q["id"] for q in questions]
    status_values = [str(x) for x in (raw.get("status_values") or []) if isinstance(x, str)] \
        or ["success", "partial", "unable", "refused"]
    evidence_classes = [str(x) for x in (raw.get("evidence_classes") or []) if isinstance(x, str)] \
        or ["direct", "inferred", "undetermined"]
    answer_fields = [str(x) for x in (raw.get("answer_fields") or []) if isinstance(x, str)]
    return {"raw": raw, "required_fields": required_fields, "field_defaults": defaults,
            "required_answers": req_answers, "questions": questions,
            "status_values": status_values, "evidence_classes": evidence_classes,
            "answer_fields": answer_fields}


def build_partial_result(case_id, contract, materials, figure_id=None, title=None):
    """Build the honest, undetermined-only partial result written before any reading."""
    qmap = {q["id"]: q for q in contract["questions"]}
    answers = []
    for aid in contract["required_answers"]:
        q = qmap.get(aid, {})
        hint = q.get("text") or ""
        reason = "Initial honest partial written before reading the materials"
        if hint:
            reason += ": " + hint[:180]
        reason += (". Replace with a calibrated reading (inferred), a printed quote (direct), "
                   "or a final undetermined reason.")
        answers.append({"id": aid, "value": None, "evidence_class": "undetermined",
                        "evidence": [], "locator": "pending: not yet read from the materials",
                        "reason": reason})
    images = materials.get("images", [])
    tables = materials.get("tables", [])
    pdfs = materials.get("pdfs", [])
    has_material = bool(images or tables or pdfs)
    status_values = contract["status_values"]
    if has_material:
        status = "partial" if "partial" in status_values else status_values[0]
        status_reason = ("Initial honest partial: materials were inventoried but no figure or table "
                         "has been read yet; every answer stays undetermined until calibrated readings replace it.")
    else:
        status = "unable" if "unable" in status_values else status_values[0]
        status_reason = "No image, PDF or table material was found next to case.json, so no answer can be read yet."
    missing, n = [], 0
    if not has_material:
        n += 1
        missing.append({"id": f"M{n}", "what": "no image, PDF or table material found in the input directory",
                        "handling": "answers stay undetermined until the actual files are located"})
    for img in images:
        n += 1
        what = f"image {img['file']} has not been read yet"
        if img.get("error"):
            what += f" (inventory note: {img['error']})"
        missing.append({"id": f"M{n}", "what": what,
                        "handling": "run probe/ticks/digitize or hand-write a reading-sheet panel, then replace the placeholder answers"})
    for tb in tables:
        n += 1
        what = f"table {tb['file']} has not been read yet"
        if tb.get("error"):
            what += f" (inventory note: {tb['error']})"
        missing.append({"id": f"M{n}", "what": what,
                        "handling": "run tables/tablecell and cite printed cells as direct evidence"})
    for pdf in pdfs:
        n += 1
        missing.append({"id": f"M{n}", "what": f"PDF {pdf['file']} has not been read yet",
                        "handling": "run extract <pdf> --out DIR to export embedded images, or render pages to PNG, then digitize"})
    if has_material and answers:
        n += 1
        missing.append({"id": f"M{n}", "what": f"{len(answers)} required answer(s) still hold placeholder undetermined entries",
                        "handling": "read the materials and replace each placeholder with value/unit/evidence/locator/uncertainty"})
    results = {"answers": answers}
    if contract["questions"]:
        results["questions"] = contract["questions"]
    result = {
        "case_id": case_id,
        "status": status,
        "status_reason": status_reason,
        "results": results,
        "evidence": [],
        "uncertainty": [{"id": "U1", "scope": "all answers",
                         "note": "Initial skeleton: no reading has been taken yet; placeholder values are null."}],
        "missing": missing,
        "verification": {"checked": len(answers), "issues": 0, "recomputed": 0, "ok": False,
                         "note": "pending: fill answers from the reading sheet, run audit, then update this block"},
        "changes": [{"rev": 1,
                     "note": "initial honest partial written by scripts/figure_skill.py case; no value read yet"}],
        "notes": ["Honest partial created before reading the materials; every placeholder is undetermined with a null value."],
    }
    if figure_id:
        result["figure_id"] = figure_id
    if title:
        result["title"] = title
    if contract["raw"]:
        result["output_contract"] = contract["raw"]
    for f in contract["required_fields"]:
        if f not in result:
            result[f] = contract["field_defaults"].get(f)
    if not str(result.get("case_id") or "").strip():
        result["case_id"] = "case"
    return result


def _load_case_file(input_dir, case_path=None):
    root = Path(input_dir)
    if case_path:
        explicit = Path(case_path)
        if explicit.is_file():
            return explicit
        root_cand = root / case_path
        if root_cand.is_file():
            return root_cand
        raise FigError(f"case file not found: {explicit.name}")
    direct = root / "case.json"
    if direct.is_file():
        return direct
    cands = sorted([p for p in root.glob("*case*.json") if p.is_file()],
                   key=lambda q: q.name.lower())
    return cands[0] if cands else None


def _load_case_json(cf, root):
    """Return (case_dict, error_or_None). Never raises on malformed JSON."""
    try:
        text = cf.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        return {}, f"case file unreadable: {type(exc).__name__}"
    try:
        data = json.loads(text)
    except ValueError as exc:
        return {}, f"case file is not valid JSON: {exc}"
    if isinstance(data, dict):
        return data, None
    if isinstance(data, list):
        return {"questions": data}, None
    return {"value": data}, None


def next_steps(materials, contract):
    """Shortest deterministic workflow hints printed after `case`."""
    steps = []
    for img in materials.get("images", []):
        f = img["file"]
        steps.append(f"view/probe {f}: ascii {f} --width 100 ; probe {f} --out work/{Path(f).stem}_probe.json ; ticks {f} --panel 1")
        steps.append(f"digitize {f}: digitize {f} --panel 1 --kind line --x0 A --y0 B --x1 C --y1 D --series 'Name=#rrggbb' (calibrate A..D from ticks)")
        if not img.get("decoded"):
            steps.append(f"{f} could not be decoded here: try extract {f} --out work/converted, or hand-write the reading-sheet panel from viewing the image")
    if materials.get("images"):
        steps.append("axis-free diagram/schematic/micrograph panel: hand-write {kind: 'diagram', source: '<file>', bbox_px: [l,t,r,b], texts: [{text, bbox_px, locator}], elements: [{name, role}]} into the sheet and run read")
    for tb in materials.get("tables", []):
        f = tb["file"]
        steps.append(f"table {f}: tables {f} ; tablecell {f} --row ROW --col COL (cite printed cells as direct evidence)")
    for pdf in materials.get("pdfs", []):
        f = pdf["file"]
        steps.append(f"pdf {f}: extract {f} --out work/extracted (exports embedded images to PNG/JPEG), then probe/ticks/digitize the PNGs")
    steps.append("read the sheet: read <sheet.json> --panel all --out work/report.json (or audit with --sheet to recompute)")
    steps.append("write /app/output/result.json keeping every output_contract field and case_id; replace each placeholder answer with value/unit/evidence_class/evidence/locator/uncertainty")
    steps.append("verify: audit /app/output/result.json --case <case.json> [--sheet work/sheet.json] [--tables <table>] ; then set verification {checked, issues, recomputed, ok} from the audit summary and re-run audit")
    steps.append("deliver a CSV of every reading: export work/sheet.json --out /app/output/readings.csv")
    if contract["required_fields"]:
        steps.append("required output_contract fields: " + ", ".join(contract["required_fields"]))
    if contract["required_answers"]:
        steps.append("required answer ids: " + ", ".join(contract["required_answers"]))
    return steps


def run_case(input_dir, out_dir, work_dir, case_path=None, force=False):
    """Inventory the case, write probe + honest partial result, never invent values."""
    root = Path(input_dir)
    if not root.is_dir():
        raise FigError(f"input directory not found: {root.name}")
    cf = _load_case_file(root, case_path)
    case, case_error = ({}, None)
    case_rel = None
    if cf is not None:
        case, case_error = _load_case_json(cf, root)
        try:
            case_rel = cf.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            case_rel = cf.name
    case_id = None
    for key in CASE_KEYS:
        v = case.get(key)
        if isinstance(v, (str, int, float)) and str(v).strip():
            case_id = str(v).strip()
            break
    if not case_id:
        case_id = "case"
    figure_id = case.get("figure_id") or case.get("figureId") or case.get("figure")
    title = case.get("title") or case.get("name")
    contract = parse_contract(case)
    materials = scan_input(root, cf)
    counts = {k: len(materials[k]) for k in ("images", "tables", "pdfs", "documents", "others")}
    probe = {
        "generated_by": "figure_skill.py case",
        "case_id": case_id,
        "figure_id": figure_id if isinstance(figure_id, (str, int, float)) else None,
        "title": title if isinstance(title, str) else None,
        "case_file": case_rel,
        "case_error": case_error,
        "case_keys_seen": sorted(str(k) for k in case.keys())[:40],
        "contract": {"required_fields": contract["required_fields"],
                     "required_answers": contract["required_answers"],
                     "status_values": contract["status_values"],
                     "evidence_classes": contract["evidence_classes"]},
        "materials": materials,
        "counts": counts,
    }
    work = Path(work_dir)
    out = Path(out_dir)
    work.mkdir(parents=True, exist_ok=True)
    probe_path = work / "case_probe.json"
    write_json(probe_path, probe)
    result = build_partial_result(case_id, contract, materials,
                                  figure_id=probe["figure_id"], title=probe["title"])
    skeleton_path = work / "result_skeleton.json"
    write_json(skeleton_path, result)
    result_path = out / "result.json"
    if result_path.exists() and not force:
        action = "preserved existing result.json (pass --force 1 to overwrite)"
    else:
        write_json(result_path, result)
        action = "written initial honest partial (undetermined placeholders only)"
    probe["status"] = result["status"]
    probe["next_steps"] = next_steps(materials, contract)
    write_json(probe_path, probe)
    return {"case_id": case_id, "status": result["status"], "counts": counts,
            "case_file": case_rel, "case_error": case_error,
            "case_probe": probe_path.name, "skeleton": skeleton_path.name,
            "result_name": result_path.name, "result_action": action,
            "contract": contract, "materials": materials, "next_steps": probe["next_steps"]}


def _int_field(slice_bytes, name, default=None):
    m = re.search(rb"/" + name + rb"\s+(\d+)(?!\s+\d+\s+R)", slice_bytes)
    if not m:
        return default
    try:
        return int(m.group(1))
    except ValueError:
        return default


def _strip_eol(raw):
    if raw.endswith(b"\r\n"):
        return raw[:-2]
    if raw.endswith(b"\n") or raw.endswith(b"\r"):
        return raw[:-1]
    return raw


def extract_pdf_images(path, out_dir, limit=20, max_bytes=26214400):
    """Export embedded raster images from a PDF (DCTDecode JPEG, simple Flate RGB/Gray)."""
    p = Path(path)
    if not p.is_file():
        raise FigError(f"{p.name}: PDF file not found")
    data = p.read_bytes()
    if not data.startswith(b"%PDF-"):
        raise FigError(f"{p.name}: not a PDF file (missing %PDF- header)")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", p.stem) or "pdf"
    res = {"source": p.name, "extracted": [], "skipped": [], "n_extracted": 0,
           "encrypted": b"/Encrypt" in data}
    idx = 0
    for m in re.finditer(rb"(?<![A-Za-z])stream\r?\n", data):
        if res["n_extracted"] >= limit:
            res["skipped"].append({"index": None, "reason": f"limit of {limit} images reached"})
            break
        start = m.end()
        ctx = data[max(0, m.start() - 4000):m.start()]
        cut = max(ctx.rfind(b" obj"), ctx.rfind(b"endobj"))
        if cut != -1:
            ctx = ctx[cut:]
        if not re.search(rb"/Subtype\s*/Image", ctx):
            continue
        idx += 1
        end = data.find(b"endstream", start)
        raw = data[start:end if end != -1 else len(data)]
        if len(raw) > max_bytes:
            res["skipped"].append({"index": idx, "reason": f"stream larger than {max_bytes} bytes"})
            continue
        w = _int_field(ctx, b"Width")
        h = _int_field(ctx, b"Height")
        bits = _int_field(ctx, b"BitsPerComponent", 8)
        name_base = f"{stem}_img{idx}"
        if b"DCTDecode" in ctx and raw:
            jpg = _strip_eol(raw)
            if jpg[:2] != b"\xff\xd8":
                res["skipped"].append({"index": idx, "reason": "DCTDecode stream is not a JPEG"})
                continue
            target = out / (name_base + ".jpg")
            target.write_bytes(jpg)
            res["extracted"].append({"index": idx, "file": target.name, "format": "jpeg",
                                     "width": w, "height": h, "bytes": len(jpg)})
            res["n_extracted"] += 1
            continue
        if (b"FlateDecode" in ctx and b"DecodeParms" not in ctx and bits == 8
                and (b"/DeviceRGB" in ctx or b"/DeviceGray" in ctx) and w and h):
            try:
                dec = zlib.decompressobj()
                buf = dec.decompress(raw) + dec.flush()
            except zlib.error:
                res["skipped"].append({"index": idx, "reason": "FlateDecode stream failed to decompress"})
                continue
            if b"/DeviceRGB" in ctx:
                exp = w * h * 3
                if len(buf) < exp:
                    res["skipped"].append({"index": idx, "reason": f"RGB stream too short ({len(buf)} < {exp})"})
                    continue
                rows = [buf[y * w * 3:(y + 1) * w * 3] for y in range(h)]
            else:
                exp = w * h
                if len(buf) < exp:
                    res["skipped"].append({"index": idx, "reason": f"Gray stream too short ({len(buf)} < {exp})"})
                    continue
                rows = []
                for y in range(h):
                    line = bytearray()
                    for v in buf[y * w:(y + 1) * w]:
                        line.extend((v, v, v))
                    rows.append(bytes(line))
            target = out / (name_base + ".png")
            write_rgb_png(str(target), w, h, rows)
            res["extracted"].append({"index": idx, "file": target.name, "format": "png",
                                     "width": w, "height": h, "bytes": target.stat().st_size})
            res["n_extracted"] += 1
            continue
        res["skipped"].append({"index": idx, "reason": "unsupported image encoding (only DCTDecode JPEG and 8-bit Flate DeviceRGB/DeviceGray are exported)"})
    return res


def convert_image_file(path, out_dir):
    """Decode any supported image and rewrite it as a PNG for downstream tools."""
    p = Path(path)
    img = decode_image(str(p))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", p.stem) or "image"
    target = out / (stem + ".png")
    write_rgb_png(str(target), img["width"], img["height"], img["rows"])
    return {"file": p.name, "out": target.name, "width": img["width"],
            "height": img["height"], "format": img.get("format")}
