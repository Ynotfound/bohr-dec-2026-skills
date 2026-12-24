#!/usr/bin/env python3
"""paperdraft: evidence-traceable scientific paper drafting toolkit (stdlib only).

Subcommands: run, inspect, cards, brief, notes-init, autodraft, build, check, verify, diff, demo.
"""
from __future__ import annotations
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pd_io
import pd_extract
import pd_check
import pd_build

MANUSCRIPT_KEYS = ["manuscript_md", "manuscript", "draft_md", "draft", "paper",
                   "article", "final_text", "revised_text", "text"]


def cmd_inspect(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    input_dir = Path(args.input_dir) if args.input_dir else case_path.parent
    cards_obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None)
    task_text = pd_io.gather_task_text(case, case_path)
    fields, contract_source = pd_io.resolve_contract(case, task_text)
    sibs = []
    if input_dir.is_dir():
        sibs = sorted(p.name for p in input_dir.iterdir()
                      if p.is_file() and p.name.lower() not in ("case.json", "task.md"))
    summary = cards_obj["summary"]
    info = {
        "case_file": case_path.name,
        "case_id": pd_io.find_case_id(case),
        "top_level_keys": list(case.keys()) if isinstance(case, dict) else type(case).__name__,
        "contract_path": pd_io.find_contract(case)[1],
        "contract_fields": fields,
        "contract_source": contract_source,
        "task_text_excerpt": task_text[:900],
        "detected_sections": pd_io.detect_required_sections(task_text),
        "detected_constraints": pd_io.detect_constraints(task_text),
        "materials": {"cards": summary["cards"], "by_kind": summary["by_kind"],
                      "numbers": summary["numbers"], "references": summary["references"],
                      "sources": summary["sources"],
                      "material_conflicts": summary["material_conflicts"],
                      "warnings": summary.get("warnings", [])},
        "sibling_files": sibs,
        "next_steps": [
            "quick path: run  (cards -> brief -> notes -> draft scaffold -> build into /app/output)",
            "manual path: cards CASE --out cards.json --list; brief CASE --cards cards.json --out brief.md",
            "write /app/work/draft.md with [E###] / [@refkey] / [[GAP: ...]] markers",
            "build --case CASE --cards cards.json --draft draft.md --notes notes.json --out /app/output",
            "check --case CASE --cards cards.json --result /app/output/result.json",
        ],
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))


def cmd_brief(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    if args.cards:
        cards_obj = pd_io.load_json(args.cards)
    else:
        input_dir = Path(args.input_dir) if args.input_dir else case_path.parent
        cards_obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None,
                                           extras=args.extra or [])
    task_text = pd_io.gather_task_text(case, case_path)
    brief = pd_build.build_brief(case, cards_obj, task_text=task_text)
    if args.out:
        pd_io.write_text(args.out, brief)
        fields, contract_source = pd_io.resolve_contract(case, task_text)
        print(json.dumps({"brief": args.out, "characters": len(brief),
                          "contract_fields": [f["field"] for f in fields],
                          "contract_source": contract_source,
                          "required_sections": pd_io.detect_required_sections(task_text),
                          "constraints": pd_io.detect_constraints(task_text),
                          "cards": (cards_obj.get("summary") or {}).get("cards", 0)},
                         ensure_ascii=False, indent=2))
    else:
        print(brief)


def _init_notes(case, task_text):
    fields, contract_source = pd_io.resolve_contract(case, task_text)
    values, unmapped = {}, []
    for fld in fields:
        tok = pd_build.token_for_field(fld["field"])
        if tok:
            values[fld["field"]] = tok
        else:
            unmapped.append(fld["field"])
    detected = pd_io.detect_required_sections(task_text)
    constraints = pd_io.detect_constraints(task_text)
    notes = {
        "contract_values": values,
        "sections_required": detected,
        "cite_style": constraints.get("cite_style") or "numeric",
        "gaps": [],
        "uncertainty": [],
        "changes": [],
    }
    if constraints:
        notes["constraints"] = constraints
    meta = {"contract_values": values, "unmapped_fields": unmapped,
            "sections_required": detected, "contract_source": contract_source,
            "sections_source": "task_text" if detected else "none_detected",
            "constraints": constraints}
    return notes, meta


def cmd_notes_init(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    task_text = pd_io.gather_task_text(case, case_path)
    notes, meta = _init_notes(case, task_text)
    if args.out:
        pd_io.dump_json(args.out, notes)
    meta["notes_out"] = args.out or ""
    meta["tokens_to_fill_in_draft"] = sorted({v for v in meta["contract_values"].values()
                                              if isinstance(v, str)})
    meta["hint"] = ("tokens such as @section:<name>, @gaps_text, @translation, @word_count, "
                    "@captions, @revision and literal values are also accepted in contract_values")
    print(json.dumps(meta, ensure_ascii=False, indent=2))


def cmd_cards(args):
    case = pd_io.load_json(args.case)
    input_dir = Path(args.input_dir) if args.input_dir else Path(args.case).parent
    obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None,
                                 extras=args.extra or [])
    if args.out:
        pd_io.dump_json(args.out, obj)
    if args.list:
        for card in obj["cards"]:
            if card["kind"] == "reference":
                print("%s ref %s fields=%s missing=%s" % (
                    card["id"], card["ref_key"], sorted((card["fields"] or {}).keys()),
                    ",".join(card.get("missing_fields") or [])))
            elif card.get("value") is not None:
                print("%s %s value=%s unit=%s raw=%r src=%s" % (
                    card["id"], card["kind"], card["value"], card.get("unit") or "-",
                    card["raw"][:50], card["source"]))
            else:
                print("%s %s %r src=%s" % (card["id"], card["kind"],
                                           (card.get("raw") or "")[:70].replace("\n", " "),
                                           card["source"]))
    summary = dict(obj["summary"])
    summary["out"] = args.out or ""
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def _load_notes(path):
    if not path:
        return {}
    try:
        data = pd_io.load_json(path)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _section_headings(res):
    secs = res.get("sections")
    if isinstance(secs, list) and secs and isinstance(secs[0], dict):
        return [s.get("heading") for s in secs]
    checks = res.get("checks") if isinstance(res.get("checks"), dict) else {}
    detail = checks.get("sections_detail")
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        return [s.get("heading") for s in detail]
    if isinstance(secs, list) and all(isinstance(x, str) for x in secs):
        return list(secs)
    cov = checks.get("covered_sections")
    return list(cov) if isinstance(cov, list) else []


def _task_text_for(case, case_path, task_path=None):
    task_text = pd_io.gather_task_text(case, case_path)
    if task_path:
        extra = pd_io.read_text(task_path)
        if extra.strip() and extra.strip() not in task_text:
            task_text = (task_text.rstrip() + "\n" + extra).strip()
    return task_text


def cmd_build(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    cards_obj = pd_io.load_json(args.cards)
    draft_text = pd_io.read_text(args.draft)
    notes = _load_notes(args.notes)
    task_text = _task_text_for(case, case_path, getattr(args, "task", None))
    base_text = pd_io.read_text(args.base_draft) if getattr(args, "base_draft", None) else None
    comp = pd_build.compile_draft(case, cards_obj, draft_text, notes,
                                  draft_name=Path(args.draft).name,
                                  task_text=task_text, base_text=base_text,
                                  base_name=Path(args.base_draft).name if args.base_draft else None)
    files = pd_build.write_outputs(args.out, comp)
    res = comp["result"]
    out = {
        "case_id": res["case_id"],
        "status": res["status"],
        "out": args.out,
        "files": [Path(f).name for f in files],
        "sections": _section_headings(res),
        "findings": res["checks"]["summary"]["counts_by_code"],
        "severity": res["checks"]["summary"]["counts_by_severity"],
        "gaps": len(res["gaps"]),
        "contract_fill": {k: v["source"] for k, v in res["contract_fill"].items()},
        "traceability": res["checks"]["summary"].get("traceability"),
        "constraints": res.get("constraints") or {},
    }
    if res.get("revision"):
        out["revision_summary"] = res["revision"]["summary"]
    print(json.dumps(out, ensure_ascii=False, indent=2))


def _manuscript_from_result(result, fields=None):
    for key in MANUSCRIPT_KEYS:
        val = result.get(key)
        if isinstance(val, str) and len(val.strip()) > 40 and ("#" in val or "\n" in val):
            return val
    if fields and isinstance(result, dict):
        for fld in fields:
            name = fld.get("field")
            try:
                if pd_build.token_for_field(name) != "@manuscript":
                    continue
            except Exception:
                continue
            val = pd_io.get_path(result, name)
            if isinstance(val, str) and len(val.strip()) > 40 and ("#" in val or "\n" in val):
                return val
    for val in result.values():
        if isinstance(val, str) and len(val) > 120 and ("\n## " in val or val.lstrip().startswith("# ")):
            return val
    return None


def cmd_check(args):
    case = pd_io.load_json(args.case)
    cards_obj = pd_io.load_json(args.cards)
    result = pd_io.load_json(args.result)
    task_text = _task_text_for(case, Path(args.case), getattr(args, "task", None))
    fields, contract_source = pd_io.resolve_contract(case, task_text)
    cite_style = getattr(args, "cite_style", "auto") or "auto"
    if cite_style == "auto":
        cite_style = str(pd_io.detect_constraints(task_text).get("cite_style") or "numeric")
    text = (pd_io.read_text(args.manuscript) if args.manuscript
            else _manuscript_from_result(result, fields))
    findings = []
    expected = pd_io.find_case_id(case)
    actual = result.get("case_id")
    if expected is None:
        if actual is None:
            findings.append(pd_check.finding("CASE_ID_MISSING", "medium",
                                             "case id found in neither case.json nor result.json"))
    elif actual != expected:
        findings.append(pd_check.finding("CASE_ID_MISMATCH", "high",
                                         "result case_id %r does not equal case.json %r" % (actual, expected)))
    present, non_empty = 0, 0
    for fld in fields:
        name = fld["field"]
        if not pd_io.has_path(result, name):
            sev = "high" if fld["required"] else "low"
            findings.append(pd_check.finding("CONTRACT_FIELD_MISSING", sev,
                                             "output_contract field %r missing from result.json" % name,
                                             field=name))
            continue
        present += 1
        val = pd_io.get_path(result, name)
        if val is None or val == "" or val == [] or val == {}:
            sev = "high" if fld["required"] else "low"
            findings.append(pd_check.finding("CONTRACT_FIELD_EMPTY", sev,
                                             "output_contract field %r is empty" % name, field=name))
        else:
            non_empty += 1
    status = result.get("status")
    if status not in ("complete", "partial", "needs_review", "failed"):
        findings.append(pd_check.finding("STATUS_INVALID", "medium",
                                         "status %r is not one of complete/partial/needs_review/failed" % status))
    report = None
    if text is None:
        findings.append(pd_check.finding("MANUSCRIPT_UNAVAILABLE", "high",
                                         "no manuscript text found in --manuscript or result.json"))
    else:
        if re.search(r"\[\s*E\d{3,4}\s*\]|\[@[A-Za-z0-9_.:-]+\]|\[\[\s*GAP", text):
            findings.append(pd_check.finding("MARKER_RESIDUAL", "high",
                                             "unprocessed markers remain in the manuscript text"))
        parsed = pd_io.parse_markdown_sections(text)
        claims = result.get("evidence_map") if isinstance(result.get("evidence_map"), list) else []
        checks_meta = result.get("checks") if isinstance(result.get("checks"), dict) else {}
        required = checks_meta.get("required_sections") if isinstance(checks_meta.get("required_sections"), list) else []
        cited = []
        for cl in pd_check.normalize_claims(claims):
            for key in cl["citations"]:
                if key not in cited:
                    cited.append(key)
        gaps = result.get("gaps") if isinstance(result.get("gaps"), list) else []
        report = pd_check.run_all(cards_obj, parsed["sections"], claims, required,
                                  cite_style=cite_style, cited_keys=cited, gaps=gaps)
        findings += report["findings"]
    summary = pd_check.summarize(findings, gaps=result.get("gaps"),
                                 traceability=(report or {}).get("traceability"))
    out = {
        "result_file": Path(args.result).name,
        "case_id": actual,
        "contract_source": contract_source,
        "contract_fields": {"total": len(fields), "present": present, "non_empty": non_empty},
        "status_in_result": status,
        "checks_summary": summary["counts_by_code"],
        "severity": summary["counts_by_severity"],
        "findings": findings,
        "manuscript_checks": (report or {}).get("summary"),
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    raise SystemExit(0 if summary["counts_by_severity"].get("high", 0) == 0 else 1)


def cmd_verify(args):
    case = pd_io.load_json(args.case)
    cards_obj = pd_io.load_json(args.cards)
    draft_text = pd_io.read_text(args.draft)
    notes = _load_notes(args.notes)
    task_text = _task_text_for(case, Path(args.case), getattr(args, "task", None))
    base_text = pd_io.read_text(args.base_draft) if getattr(args, "base_draft", None) else None
    names = ["manuscript.md", "evidence_map.json", "check_report.json", "result.json"]
    out_dir = Path(args.out)
    ok, lines = True, []
    with tempfile.TemporaryDirectory() as tmp:
        comp = pd_build.compile_draft(case, cards_obj, draft_text, notes,
                                      draft_name=Path(args.draft).name,
                                      task_text=task_text, base_text=base_text,
                                      base_name=Path(args.base_draft).name if args.base_draft else None)
        pd_build.write_outputs(tmp, comp)
        for name in names:
            fresh = Path(tmp, name).read_bytes()
            have_path = out_dir / name
            if not have_path.is_file():
                ok = False
                lines.append("%s missing in out dir" % name)
                continue
            have = have_path.read_bytes()
            if fresh == have:
                lines.append("%s identical (%d bytes)" % (name, len(have)))
            else:
                ok = False
                lines.append("%s DIFFERS (rebuilt %d bytes vs out %d bytes)" % (name, len(fresh), len(have)))
    print("\n".join(lines))
    raise SystemExit(0 if ok else 1)


def cmd_autodraft(args):
    case_path = Path(args.case)
    case = pd_io.load_json(case_path)
    if args.cards:
        cards_obj = pd_io.load_json(args.cards)
    else:
        input_dir = Path(args.input_dir) if args.input_dir else case_path.parent
        cards_obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None,
                                           extras=args.extra or [])
    notes = _load_notes(args.notes)
    task_text = _task_text_for(case, case_path, args.task)
    draft = pd_build.compose_auto_draft(case, cards_obj, notes, task_text=task_text)
    if args.out:
        pd_io.write_text(args.out, draft)
    else:
        print(draft)
    if args.out:
        heads = re.findall(r"(?m)^##\s+(.+)$", draft)
        print(json.dumps({"draft_out": args.out, "characters": len(draft), "sections": heads,
                          "hint": "baseline scaffold only: rewrite prose, resolve [[GAP]] items, "
                                  "then build -> check -> verify"},
                         ensure_ascii=False, indent=2))


def cmd_diff(args):
    base = pd_io.read_text(args.base)
    revised = pd_io.read_text(args.revised)
    track = pd_build.revision_track(base, revised)
    track["base"] = Path(args.base).name
    track["revised"] = Path(args.revised).name
    if args.out:
        pd_io.dump_json(args.out, track)
    print(json.dumps(track, ensure_ascii=False, indent=2))
    raise SystemExit(0)


def _run_pipeline(args):
    case_path = Path(args.case)
    input_dir = Path(args.input_dir) if args.input_dir else case_path.parent
    work_dir = Path(args.work)
    out_dir = Path(args.out)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    case_error = None
    try:
        case = pd_io.load_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json does not contain a JSON object")
    except Exception as exc:
        case_error = exc
        cid = _salvage_case_id(case_path)
        case = {"case_id": cid} if cid else {}
    task_text = _task_text_for(case, case_path, args.task)
    cards_obj = pd_extract.build_cards(case, input_dir=input_dir if input_dir.is_dir() else None,
                                       extras=args.extra or [])
    if case_error is not None:
        if not cards_obj.get("cards"):
            raise case_error
        cards_obj.setdefault("summary", {}).setdefault("warnings", []).insert(
            0, "case.json could not be parsed (%s); continued with materials from the input "
               "directory" % type(case_error).__name__)
    cards_path = work_dir / "cards.json"
    pd_io.dump_json(cards_path, cards_obj)
    brief_path = work_dir / "brief.md"
    pd_io.write_text(brief_path, pd_build.build_brief(case, cards_obj, task_text=task_text))
    notes_path = Path(args.notes) if args.notes else (work_dir / "notes.json")
    if notes_path.is_file():
        notes = _load_notes(notes_path)
        notes_source = notes_path.name
    else:
        notes, _meta = _init_notes(case, task_text)
        pd_io.dump_json(notes_path, notes)
        notes_source = "generated:" + notes_path.name
    auto_path = work_dir / "autodraft.md"
    draft_path = Path(args.draft) if args.draft else (work_dir / "draft.md")
    auto_written = False
    if not draft_path.is_file():
        draft_path = work_dir / "draft.md"
        auto_text = pd_build.compose_auto_draft(case, cards_obj, notes, task_text=task_text)
        pd_io.write_text(auto_path, auto_text)
        pd_io.write_text(draft_path, auto_text)
        draft_source = "auto_generated"
        auto_written = True
    else:
        draft_source = "existing"
    base_path = None
    if not auto_written:
        if args.base_draft:
            base_path = Path(args.base_draft)
        elif auto_path.is_file() and auto_path.resolve() != draft_path.resolve():
            base_path = auto_path
    base_text = pd_io.read_text(base_path) if base_path and base_path.is_file() else None
    draft_text = pd_io.read_text(draft_path)
    if base_text is not None and base_text == draft_text:
        base_text = None
    comp = pd_build.compile_draft(case, cards_obj, draft_text, notes,
                                  draft_name=draft_path.name, task_text=task_text,
                                  base_text=base_text,
                                  base_name=base_path.name if base_text is not None else None)
    files = pd_build.write_outputs(out_dir, comp)
    res = comp["result"]
    summary = res["checks"]["summary"]
    out = {
        "case_id": res["case_id"],
        "status": res["status"],
        "draft": str(draft_path),
        "draft_source": draft_source,
        "notes_source": notes_source,
        "work_files": [str(cards_path), str(brief_path), str(notes_path)],
        "out_dir": str(out_dir),
        "files": [Path(f).name for f in files],
        "sections": _section_headings(res),
        "findings": summary["counts_by_code"],
        "severity": summary["counts_by_severity"],
        "gaps": len(res["gaps"]),
        "traceability": summary.get("traceability"),
        "contract_fields": len(res["contract_fill"]),
        "contract_fill": {k: v["source"] for k, v in res["contract_fill"].items()},
        "constraints": res.get("constraints") or {},
    }
    if res.get("revision"):
        out["revision_summary"] = res["revision"]["summary"]
    if auto_written:
        existing_meta = cards_obj.get("existing_draft") if isinstance(cards_obj, dict) else None
        if isinstance(existing_meta, dict) and existing_meta.get("card_ids"):
            out["autodraft_from"] = "input_draft"
            out["note"] = ("No draft existed: the draft found in the materials (%s) was reused as the "
                           "starting point (structure kept, evidence markers attached, inline citations "
                           "normalised, missing required sections appended) and compiled. Edit "
                           "/app/work/draft.md, resolve [GAP] items, then re-run `run`." %
                           (existing_meta.get("source") or "input draft"))
        else:
            out["autodraft_from"] = "evidence_cards"
            out["note"] = ("No draft existed: a deterministic scaffold was built from evidence cards and "
                           "compiled. Rewrite /app/work/draft.md with proper prose, resolve [GAP] items, "
                           "then re-run `run` (it reuses your draft and diffs against autodraft.md).")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    raise SystemExit(0)


def _salvage_case_id(case_path):
    """Best-effort case_id recovery from a damaged or unexpected case file."""
    try:
        case = pd_io.load_json(case_path)
        cid = pd_io.find_case_id(case)
        if cid:
            return cid
    except Exception:
        pass
    try:
        raw = pd_io.read_text(case_path)
    except Exception:
        return None
    m = re.search(r'"(?:case_id|caseId|task_id|taskId|sample_id)"\s*:\s*"([^"]{1,120})"', raw)
    if m:
        return m.group(1).strip()
    m = re.search(r'"(?:case_id|caseId|task_id|taskId|sample_id)"\s*:\s*(\d{1,20})', raw)
    return m.group(1) if m else None


_FAILURE_FIELD_PATTERNS = [
    ("manuscript", re.compile(r"manuscript|draft|final_text|full_text|paper|article|全文|稿件|正文|论文|初稿")),
    ("abstract", re.compile(r"abstract|摘要")),
    ("status", re.compile(r"status|状态|完成度")),
    ("uncertainty", re.compile(r"uncertain|不确定")),
    ("review", re.compile(r"human|review|confirm|人工|待确认|复核|确认")),
]


def _failure_value(kind, payload):
    if kind == "manuscript":
        return payload["_placeholder"]
    if kind == "abstract":
        return payload["_abstract"]
    if kind == "status":
        return "failed"
    if kind == "uncertainty":
        return [payload["_message"]]
    if kind == "review":
        return ["pipeline failed before a verified deliverable was produced"]
    return None


def write_failure_output(args, exc):
    """Honest early result when the pipeline cannot finish: keep case_id and every contract field."""
    err = "%s: %s" % (type(exc).__name__, str(exc)[:300])
    case_path = Path(args.case)
    out_dir = Path(getattr(args, "out", None) or "/app/output")
    work_dir = Path(getattr(args, "work", None) or "/app/work")
    for d in (out_dir, work_dir):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
    existing = out_dir / "result.json"
    if existing.is_file():
        try:
            prev = pd_io.load_json(existing)
            if isinstance(prev, dict) and prev.get("case_id"):
                return {"case_id": prev.get("case_id"), "status": prev.get("status"),
                        "error": err, "error_type": type(exc).__name__,
                        "out_dir": str(out_dir), "preserved_existing_result": True,
                        "note": "run failed; the previous valid result.json was kept unchanged"}
        except Exception:
            pass
    cid = _salvage_case_id(case_path)
    task_text = ""
    try:
        task_text = _task_text_for({}, case_path, getattr(args, "task", None))
    except Exception:
        pass
    fields = []
    try:
        fields, _src = pd_io.resolve_contract({}, task_text)
    except Exception:
        fields = []
    placeholder = ("# Manuscript unavailable\n\n"
                   "[GAP: the automated drafting pipeline failed (%s) before a verified manuscript "
                   "was produced. Read the error field in result.json, fix the input or draft, then "
                   "re-run the pipeline.]" % type(exc).__name__)
    payload = {"_placeholder": placeholder,
               "_abstract": "[GAP: pipeline failed before an abstract was produced]",
               "_message": "pipeline failed: " + err}
    result = {
        "case_id": cid,
        "status": "failed",
        "error": err,
        "manuscript_md": placeholder,
        "uncertainty": [payload["_message"]],
        "needs_human_review": ["pipeline failed before a verified deliverable was produced"],
        "gaps": ["pipeline failure; see result.json error"],
    }
    fill = {
        "case_id": {"source": "case_file", "required": True},
        "status": {"source": "pipeline_failure", "required": True},
        "manuscript_md": {"source": "placeholder", "required": True},
    }
    for fld in fields:
        name = str(fld.get("field") or "")
        if not name or name in fill:
            continue
        if pd_io.get_path(result, name) is not None:
            continue
        kind = ""
        for key, pat in _FAILURE_FIELD_PATTERNS:
            if pat.search(name.lower()) or pat.search(name):
                kind = key
                break
        val = _failure_value(kind, payload)
        try:
            pd_io.set_path(result, name, val)
        except Exception:
            result[name] = val
        fill[name] = {"source": "failure_placeholder" if val is not None else "missing",
                      "required": bool(fld.get("required"))}
    result["contract_fill"] = fill
    files = []
    try:
        pd_io.dump_json(out_dir / "result.json", result)
        pd_io.write_text(out_dir / "manuscript.md", placeholder + "\n")
        files = ["result.json", "manuscript.md"]
    except Exception:
        pass
    return {"case_id": cid, "status": "failed", "error": err, "error_type": type(exc).__name__,
            "out_dir": str(out_dir), "files": files, "contract_fields": len(fill),
            "note": "honest degraded result written; fix the cause and re-run `run`"}


def cmd_run(args):
    try:
        return _run_pipeline(args)
    except SystemExit:
        raise
    except Exception as exc:
        out = write_failure_output(args, exc)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        raise SystemExit(0)


def cmd_demo(args):
    import pd_demo
    report = pd_demo.run_demo(args.out, args.assets)
    print(pd_demo.format_report(report))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="paperdraft",
                                 description="Evidence-traceable scientific paper drafting toolkit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run", help="one-command pipeline: cards -> brief -> notes -> draft scaffold -> build")
    p.add_argument("--case", default="/input/case.json")
    p.add_argument("--input-dir")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--out", default="/app/output")
    p.add_argument("--notes")
    p.add_argument("--draft")
    p.add_argument("--base-draft")
    p.add_argument("--task")
    p.add_argument("--extra", action="append", default=[])
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("inspect", help="summarize case.json, contract fields, materials and references")
    p.add_argument("case")
    p.add_argument("--input-dir")
    p.set_defaults(func=cmd_inspect)
    p = sub.add_parser("cards", help="extract evidence cards with locators")
    p.add_argument("case")
    p.add_argument("--out")
    p.add_argument("--input-dir")
    p.add_argument("--extra", action="append", default=[])
    p.add_argument("--list", action="store_true")
    p.set_defaults(func=cmd_cards)
    p = sub.add_parser("brief", help="write a compact writer brief from evidence cards")
    p.add_argument("case")
    p.add_argument("--cards")
    p.add_argument("--input-dir")
    p.add_argument("--extra", action="append", default=[])
    p.add_argument("--out")
    p.set_defaults(func=cmd_brief)
    p = sub.add_parser("notes-init", help="write a notes.json skeleton with contract token mapping")
    p.add_argument("case")
    p.add_argument("--out")
    p.set_defaults(func=cmd_notes_init)
    p = sub.add_parser("build", help="compile a marked draft into manuscript.md and result.json")
    p.add_argument("--case", required=True)
    p.add_argument("--cards", required=True)
    p.add_argument("--draft", required=True)
    p.add_argument("--notes")
    p.add_argument("--task")
    p.add_argument("--base-draft")
    p.add_argument("--out", default="/app/output")
    p.set_defaults(func=cmd_build)
    p = sub.add_parser("check", help="validate result.json against the contract and re-run checks")
    p.add_argument("--case", required=True)
    p.add_argument("--cards", required=True)
    p.add_argument("--result", required=True)
    p.add_argument("--manuscript")
    p.add_argument("--task")
    p.add_argument("--cite-style", choices=["numeric", "author-year", "auto"], default="auto")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("verify", help="rebuild in a temp dir and compare bytes with --out")
    p.add_argument("--case", required=True)
    p.add_argument("--cards", required=True)
    p.add_argument("--draft", required=True)
    p.add_argument("--notes")
    p.add_argument("--task")
    p.add_argument("--base-draft")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_verify)
    p = sub.add_parser("autodraft", help="deterministic baseline draft composed from evidence cards")
    p.add_argument("case")
    p.add_argument("--cards")
    p.add_argument("--notes")
    p.add_argument("--input-dir")
    p.add_argument("--task")
    p.add_argument("--extra", action="append", default=[])
    p.add_argument("--out")
    p.set_defaults(func=cmd_autodraft)
    p = sub.add_parser("diff", help="sentence-level diff between a base and revised draft")
    p.add_argument("--base", required=True)
    p.add_argument("--revised", required=True)
    p.add_argument("--out")
    p.set_defaults(func=cmd_diff)
    p = sub.add_parser("demo", help="run the fictional synthetic demo")
    p.add_argument("out")
    p.add_argument("--assets")
    p.set_defaults(func=cmd_demo)
    args = ap.parse_args(argv)
    try:
        args.func(args)
    except SystemExit:
        raise
    except Exception as exc:
        payload = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:300]),
                   "error_type": type(exc).__name__, "command": getattr(args, "cmd", ""),
                   "status": "failed"}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
