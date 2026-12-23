"""Build the contract-valid result.json from editor decisions (+ optional worksheet)."""
from __future__ import annotations

from wc_io import find_case_id, dump_json, write_text
from wc_io_candidates import (extract_candidates, find_contract, contract_top_fields,
                              contract_subfields, contract_field_spec)

OUTER = ["case_id", "result", "evidence", "status", "uncertainties"]
VERDICT_REVISE = "应修改"
VERDICT_KEEP = "应保留"
_REVISE = {"应修改", "修改", "revise", "revise.", "change", "edit", "rewrite", "需修改"}
_KEEP = {"应保留", "保留", "keep", "keep.", "retain", "不改", "无需修改", "保留原文"}
_STATUS_MAP = [
    ("部分完成", "部分完成"), ("部分", "部分完成"), ("partial", "部分完成"),
    ("无法判断", "无法判断"), ("undetermined", "无法判断"), ("unknown", "无法判断"), ("cannot", "无法判断"),
    ("失败", "失败"), ("failed", "失败"), ("error", "失败"),
    ("成功", "成功"), ("完成", "成功"), ("complete", "成功"), ("success", "成功"),
]
_DEFAULT_STATUS = {
    "成功": "成功：全部候选已完成语境判断，字段齐全。",
    "部分完成": "部分完成：存在未覆盖候选或字段缺口，已如实记录。",
    "无法判断": "无法判断：当前材料不足以形成逐候选结论。",
    "失败": "失败：输入材料无法读取或解析。",
}


def normalize_verdict(value):
    v = str(value or "").strip()
    low = v.lower()
    if v in (VERDICT_REVISE, VERDICT_KEEP):
        return v
    if low in _REVISE:
        return VERDICT_REVISE
    if low in _KEEP:
        return VERDICT_KEEP
    if v.startswith("应修改") or v.startswith("修改"):
        return VERDICT_REVISE
    if v.startswith("应保留") or v.startswith("保留"):
        return VERDICT_KEEP
    return v


def normalize_status(value):
    """Return (code, text). code is one of the four canonical Chinese labels or ''."""
    raw = str(value or "").strip()
    if not raw:
        return "", ""
    low = raw.lower()
    for prefix, code in _STATUS_MAP:
        if raw.startswith(prefix) or low.startswith(prefix):
            return code, raw
    return "", raw


def status_text(code, detail=""):
    base = _DEFAULT_STATUS.get(code, code)
    if detail:
        return base.split("：")[0] + "：" + detail
    return base


def _pick_any(d, names):
    if not isinstance(d, dict):
        return None
    low = {str(k).lower().replace("-", "_"): k for k in d}
    for n in names:
        if n in low:
            return d[low[n]]
    for n in names:
        for k in d:
            if n in str(k).lower():
                return d[k]
    return None


def _text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "；".join(_text(v) for v in value if _text(v))
    if isinstance(value, dict):
        return "；".join(_text(v) for v in value.values() if _text(v))
    return str(value).strip()


def load_decisions(obj):
    """Normalize a decisions object (file content) into {case_id, status, uncertainties, decisions}."""
    if isinstance(obj, list):
        return {"case_id": "", "status": "", "uncertainties": [], "decisions": obj}
    if not isinstance(obj, dict):
        raise ValueError("decisions file must be a JSON object or list")
    items = _pick_any(obj, ["decisions", "judgments", "judgements", "items", "answers", "results"])
    if items is None:
        # maybe a mapping id -> verdict/object
        if obj and all(isinstance(v, (str, dict)) for v in obj.values()) and not any(
                k in obj for k in ("case_id", "status", "uncertainties", "notes")):
            items = []
            for k, v in obj.items():
                if isinstance(v, str):
                    items.append({"id": k, "verdict": v})
                else:
                    item = dict(v)
                    item.setdefault("id", k)
                    items.append(item)
        else:
            items = []
    if not isinstance(items, list):
        items = []
    unc = _pick_any(obj, ["uncertainties", "uncertainty", "limitations", "notes"]) or []
    if isinstance(unc, str):
        unc = [unc]
    return {"case_id": _text(_pick_any(obj, ["case_id", "caseid"])),
            "status": _text(_pick_any(obj, ["status", "state"])),
            "status_detail": _text(_pick_any(obj, ["status_detail", "detail"])),
            "uncertainties": [_text(u) for u in unc if _text(u)],
            "decisions": [d for d in items if isinstance(d, dict)]}


def canonical_decision(d):
    return {
        "id": _text(_pick_any(d, ["id", "candidate_id", "candidateid", "cid", "编号"])),
        "verdict": normalize_verdict(_pick_any(d, ["verdict", "judgment", "judgement", "label", "decision", "判断", "结论"])),
        "features": _text(_pick_any(d, ["features", "observed_features", "feature", "表达特征", "观察到的表达特征"])),
        "context_function": _text(_pick_any(d, ["context_function", "function", "context", "语境功能", "功能"])),
        "evidence": _text(_pick_any(d, ["evidence", "basis", "依据", "可回查依据", "理由"])),
        "handling": _text(_pick_any(d, ["handling", "direction", "action", "处理方向", "处理"])),
        "certainty": _text(_pick_any(d, ["certainty", "confidence", "uncertainty"])),
    }


def locator_text(entry):
    if not entry:
        return ""
    loc = entry.get("locator") or {}
    if not entry.get("located"):
        return "未定位（锚点未在原稿中找到）"
    sn = ",".join(str(n) for n in loc.get("sentence_numbers") or []) or "?"
    return "第%s段第%s句（字符%s-%s，%s）" % (loc.get("paragraph"), sn, loc.get("start"), loc.get("end"), loc.get("method"))


def _match_hint(name, hints):
    n = str(name).lower().replace("-", "_").replace(" ", "_")
    return any(h in n for h in hints)


JUDGMENT_HINTS = ["judg", "item", "candidate", "answer", "assess", "decision", "opinion", "entry", "判断", "逐项", "逐候选", "候选"]
SUMMARY_HINTS = ["summary", "count", "overview", "统计", "汇总", "摘要"]
REWRITE_HINTS = ["rewrite", "revised", "new_text", "new_manuscript", "改写", "rewritten"]
EVIDENCE_HINTS = ["evidence", "source", "locator", "basis", "citation", "来源", "依据", "证据"]
STATUS_HINTS = ["status", "状态"]
UNCERTAIN_HINTS = ["uncertain", "不确定"]
CASE_ID_HINTS = ["case_id", "caseid", "案例编号"]


def _value_for(name, full, notes):
    low = str(name).lower()
    if low in ("case_id", "caseid"):
        return full["case_id"]
    if _match_hint(name, REWRITE_HINTS):
        notes.append("字段 %s 指向改写稿；任务禁止改写原文，保留为空并在 uncertainties 说明。" % name)
        return None
    if _match_hint(name, CASE_ID_HINTS):
        return full["case_id"]
    if _match_hint(name, JUDGMENT_HINTS):
        return full["judgments"]
    if _match_hint(name, SUMMARY_HINTS):
        return full["summary"]
    if _match_hint(name, EVIDENCE_HINTS):
        return full["evidence"]
    if _match_hint(name, STATUS_HINTS):
        return full["status"]
    if _match_hint(name, UNCERTAIN_HINTS):
        return full["uncertainties"]
    if low in ("result", "main_result", "output", "主结果", "结果"):
        return full["result_core"]
    notes.append("契约字段 %s 未能自动映射，保留为 null，需按题面手工补全。" % name)
    return None


def map_contract(contract, full):
    notes = []
    judgments = full["judgments"]
    summary = full["summary"]
    evidence = full["evidence"]
    evidence_spec = None
    if contract:
        evidence_spec = contract_field_spec(contract, "evidence")
    if isinstance(evidence_spec, dict) and contract_subfields(evidence_spec):
        sub_names = contract_subfields(evidence_spec)
        obj = {}
        for n in sub_names:
            if _match_hint(n, ["item", "record", "list", "per", "条", "明细", "记录"]):
                obj[n] = evidence
            elif _match_hint(n, ["source", "来源", "file", "manuscript"]):
                obj[n] = full.get("manuscript_source", "")
            elif _match_hint(n, ["locator", "定位"]):
                obj[n] = [{ "candidate_id": e["candidate_id"], "locator": e["locator"]} for e in evidence]
            elif _match_hint(n, ["basis", "依据", "diff", "差异"]):
                obj[n] = [{"candidate_id": e["candidate_id"], "verdict": e["verdict"], "basis": e["basis"]} for e in evidence]
            else:
                obj[n] = None
                notes.append("evidence 子字段 %s 未映射，保留为 null。" % n)
        evidence_val = obj
    else:
        evidence_val = evidence
    result_core = {"judgments": judgments, "summary": summary}
    if contract and isinstance(contract, dict):
        spec = contract_field_spec(contract, "result")
        if spec is not None and not isinstance(spec, str):
            sub_names = contract_subfields(spec)
            if sub_names:
                proposed = {}
                for n in sub_names:
                    if _match_hint(n, SUMMARY_HINTS) and not _match_hint(n, JUDGMENT_HINTS):
                        proposed[n] = summary
                    elif _match_hint(n, REWRITE_HINTS):
                        notes.append("result.%s 指向改写稿；任务禁止改写原文，保留为空。" % n)
                        proposed[n] = None
                    elif _match_hint(n, JUDGMENT_HINTS):
                        proposed[n] = judgments
                    elif _match_hint(n, EVIDENCE_HINTS):
                        proposed[n] = evidence_val
                    elif _match_hint(n, STATUS_HINTS):
                        proposed[n] = full["status"]
                    elif _match_hint(n, UNCERTAIN_HINTS):
                        proposed[n] = full["uncertainties"]
                    elif _match_hint(n, CASE_ID_HINTS):
                        proposed[n] = full["case_id"]
                    else:
                        proposed[n] = None
                        notes.append("result.%s 未映射，保留为 null，需手工补全。" % n)
                result_core = proposed
    full["result_core"] = result_core
    top = contract_top_fields(contract) if contract else []
    if not top:
        top = list(OUTER)
    out = {}
    fill = {}
    for name in top:
        low = str(name).lower()
        if low in ("result", "main_result", "output", "主结果", "结果"):
            out[name] = result_core
            fill[name] = "judgments+summary"
        elif low in ("evidence", "依据", "证据") or _match_hint(name, EVIDENCE_HINTS):
            out[name] = evidence_val
            fill[name] = "per-candidate evidence"
        elif low == "case_id" or low == "caseid" or _match_hint(name, CASE_ID_HINTS):
            out[name] = full["case_id"]
            fill[name] = "case_id"
        elif low == "status" or _match_hint(name, STATUS_HINTS):
            out[name] = full["status"]
            fill[name] = "status"
        elif low == "uncertainties" or _match_hint(name, UNCERTAIN_HINTS):
            out[name] = full["uncertainties"]
            fill[name] = "uncertainties"
        elif _match_hint(name, JUDGMENT_HINTS):
            out[name] = judgments
            fill[name] = "judgments"
        elif _match_hint(name, SUMMARY_HINTS):
            out[name] = summary
            fill[name] = "summary"
        else:
            out[name] = None
            fill[name] = "null (unmapped)"
            notes.append("契约字段 %s 未能自动映射，保留为 null。" % name)
    for name in OUTER:
        if name == "result" and any(str(k).lower() in ("result", "main_result", "output", "主结果", "结果") for k in out):
            continue
        if name not in out:
            if name == "case_id":
                out = {"case_id": full["case_id"], **out}
            elif name == "result":
                out[name] = result_core
            elif name == "evidence":
                out[name] = evidence_val
            elif name == "status":
                out[name] = full["status"]
            elif name == "uncertainties":
                out[name] = full["uncertainties"]
            fill.setdefault(name, "outer default")
    return out, fill, notes


def build(case, decisions_obj, worksheet=None, base_dir=None):
    dec = load_decisions(decisions_obj)
    warnings = []
    ws_entries = {}
    order = []
    if worksheet:
        order = [e["id"] for e in worksheet.get("candidates", [])]
        ws_entries = {e["id"]: e for e in worksheet.get("candidates", [])}
    else:
        cands, cwarn = extract_candidates(case, base_dir, find_case_id(case, base_dir))
        warnings.extend(cwarn)
        if not cands:
            try:
                from wc_context import build_worksheet
                worksheet = build_worksheet(case, base_dir=base_dir)
                order = [e["id"] for e in worksheet.get("candidates", [])]
                ws_entries = {e["id"]: e for e in worksheet.get("candidates", [])}
                if order:
                    warnings.append("candidate order taken from worksheet fallback (highlights)")
            except Exception as exc:
                warnings.append("worksheet fallback failed: %s" % str(exc)[:80])
        if not order:
            order = [c["id"] for c in cands]
    case_id = (worksheet or {}).get("case_id") or find_case_id(case, base_dir)
    if dec["case_id"] and dec["case_id"] != case_id:
        warnings.append("decisions.case_id (%s) differs from input case_id (%s); input kept." % (dec["case_id"], case_id))
    by_id = {}
    for d in dec["decisions"]:
        c = canonical_decision(d)
        cid = c["id"]
        if not cid:
            warnings.append("a decision without id was ignored")
            continue
        if cid in by_id:
            warnings.append("duplicate decision for %s ignored (first kept)" % cid)
            continue
        by_id[cid] = c
    judgments, evidence = [], []
    missing, invalid, incomplete = [], [], []
    for cid in order:
        d = by_id.get(cid)
        if d is None:
            missing.append(cid)
            continue
        entry = ws_entries.get(cid)
        j = {"id": cid, "verdict": d["verdict"], "features": d["features"],
             "context_function": d["context_function"], "evidence": d["evidence"],
             "handling": d["handling"]}
        lt = locator_text(entry) if entry else ""
        if lt:
            j["locator"] = lt
        if d.get("certainty"):
            j["certainty"] = d["certainty"]
        if j["verdict"] not in (VERDICT_REVISE, VERDICT_KEEP):
            invalid.append(cid)
        gaps = [k for k in ("features", "context_function", "evidence", "handling") if not j[k]]
        if gaps:
            incomplete.append({"id": cid, "missing": gaps})
        judgments.append(j)
        quote = ""
        if entry:
            quote = entry.get("quote") or ""
        evidence.append({"candidate_id": cid, "verdict": j["verdict"], "locator": lt or "unknown",
                         "quote": quote, "basis": j["evidence"],
                         "source": (worksheet or {}).get("manuscript", {}).get("source", "") if worksheet else ""})
    unknown = [cid for cid in by_id if cid not in set(order)]
    summary = {"total": len(order), "judged": len(judgments),
               "revise": sum(1 for j in judgments if j["verdict"] == VERDICT_REVISE),
               "keep": sum(1 for j in judgments if j["verdict"] == VERDICT_KEEP),
               "missing": len(missing), "invalid_verdict": len(invalid),
               "incomplete_fields": len(incomplete), "unknown_ids": len(unknown)}
    code, text = normalize_status(dec["status"])
    if not code:
        code = "成功" if not (missing or invalid or incomplete or unknown) else "部分完成"
        if not order:
            code = "无法判断"
    elif code == "成功" and (missing or invalid or incomplete or unknown):
        warnings.append("declared status was 成功 but coverage/fields are incomplete; downgraded to 部分完成")
        code = "部分完成"
    detail = dec.get("status_detail") or ""
    if not detail:
        detail = "%d/%d 候选已判断（应修改 %d，应保留 %d）" % (len(judgments), len(order), summary["revise"], summary["keep"])
        if missing:
            detail += "；缺 %d 项" % len(missing)
        if incomplete:
            detail += "；%d 项字段不全" % len(incomplete)
        if unknown:
            detail += "；忽略 %d 个清单外 ID" % len(unknown)
    status = status_text(code, detail)
    uncertainties = list(dec["uncertainties"])
    if missing:
        uncertainties.append("未覆盖候选：" + ", ".join(missing))
    if invalid:
        uncertainties.append("判断不是严格的\"应修改\"或\"应保留\"：" + ", ".join(invalid))
    if incomplete:
        uncertainties.append("字段不全：" + ", ".join("%s(%s)" % (i["id"], "/".join(i["missing"])) for i in incomplete))
    if unknown:
        uncertainties.append("决策中包含清单外候选 ID（已忽略，不越出候选范围）：" + ", ".join(unknown))
    contract = find_contract(case, base_dir)
    full = {"case_id": case_id, "judgments": judgments, "summary": summary,
            "evidence": evidence, "status": status, "uncertainties": uncertainties,
            "manuscript_source": (worksheet or {}).get("manuscript", {}).get("source", "") if worksheet else ""}
    result_obj, fill, cnotes = map_contract(contract, full)
    for n in cnotes:
        if n not in uncertainties:
            uncertainties.append(n)
    # keep uncertainties in sync after mapping notes
    for key in list(result_obj):
        if str(key).lower() == "uncertainties":
            result_obj[key] = uncertainties
    report = {"case_id": case_id, "candidate_total": len(order), "summary": summary,
              "missing_ids": missing, "unknown_ids": unknown, "invalid_verdict_ids": invalid,
              "incomplete_fields": incomplete, "status_code": code, "status": status,
              "contract_found": contract is not None, "contract_fill": fill,
              "warnings": warnings + cnotes}
    return result_obj, report
