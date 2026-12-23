"""Validate result.json against the case input and worksheet; findings carry code/severity."""
from __future__ import annotations
import re

from wc_build import VERDICT_KEEP, VERDICT_REVISE
from wc_context import norm
from wc_io import find_case_id, load_manuscript
from wc_io_candidates import find_contract, contract_top_fields

STATUS_PREFIXES = ("成功", "部分完成", "无法判断", "失败")
QUOTE_RX = re.compile(r"[「『“\"]([^」』”\"]{2,300})[」』”\"]")
ID_KEYS = ["id", "candidate_id", "candidateId", "cid", "编号"]
VERDICT_KEYS = ["verdict", "judgment", "judgement", "label", "decision", "判断", "结论"]
FEATURE_KEYS = ["features", "observed_features", "feature", "表达特征", "观察到的表达特征", "特征"]
FUNC_KEYS = ["context_function", "function", "语境功能", "功能"]
EVID_KEYS = ["evidence", "basis", "依据", "可回查依据", "理由"]
HANDLE_KEYS = ["handling", "direction", "处理方向", "处理"]
REQUIRED_JUDGMENT_FIELDS = [("id", ID_KEYS), ("verdict", VERDICT_KEYS), ("features", FEATURE_KEYS),
                            ("context_function", FUNC_KEYS), ("evidence", EVID_KEYS), ("handling", HANDLE_KEYS)]
PRESERVE_RX = re.compile(r"保留|保护|维持|不得删|不可删|不改变|不丢失|不可丢失|原样|keep|preserve|retain", re.IGNORECASE)
KEEP_RX = re.compile(r"保留|保护|维持|不改|不修改|无需修改|keep|retain|protect|leave", re.IGNORECASE)
REWRITE_RISK_RX = re.compile(
    r"(?:重写|改写|重构)(?:整段|全段|整篇|全文|整段落)|删除(?:整段|本段|该段|整个段落|全文)|"
    r"rewrite\s+(?:the\s+)?(?:whole|entire)\s+(?:paragraph|section|text)", re.IGNORECASE)
REWRITE_KEY_RX = re.compile(r"rewrite|rewritten|revised_text|new_text|new_manuscript|改写稿|改写文本", re.IGNORECASE)


def _get(d, keys):
    if not isinstance(d, dict):
        return None
    low = {str(k).lower().replace("-", "_"): k for k in d}
    for k in keys:
        lk = k.lower()
        if lk in low:
            return d[low[lk]]
        for real in d:
            if str(real).lower().replace("_", "") == lk.replace("_", ""):
                return d[real]
    return None


def _looks_judgment(d):
    return isinstance(d, dict) and (_get(d, ID_KEYS) is not None or _get(d, VERDICT_KEYS) is not None)


def _collect_lists(obj, path="", depth=0, out=None):
    if out is None:
        out = []
    if depth > 4:
        return out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = ("%s.%s" % (path, k)) if path else str(k)
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v) and any(_looks_judgment(x) for x in v):
                out.append((p, v))
            elif isinstance(v, dict):
                _collect_lists(v, p, depth + 1, out)
    return out


def find_judgments(result_obj, expected_ids):
    """Pick the per-candidate judgment list (not the evidence array).

    Ranking: number of items that look like full judgments (verdict plus
    features/context_function/handling), then id coverage, then path name.
    """
    expected = set(expected_ids or [])
    best, best_score = ("", []), None
    for path, items in _collect_lists(result_obj):
        ids = {str(_get(it, ID_KEYS)) for it in items}
        coverage = len(ids & expected) if expected else len(items)
        rich = sum(1 for it in items
                   if _get(it, VERDICT_KEYS) is not None
                   and any(_get(it, keys) is not None for keys in (FEATURE_KEYS, FUNC_KEYS, HANDLE_KEYS)))
        leaf = path.rsplit(".", 1)[-1].lower()
        not_evidence = 0 if ("evidence" in leaf or "依据" in leaf or "证据" in leaf) else 1
        score = (rich, coverage, not_evidence)
        if best_score is None or score > best_score:
            best, best_score = (path, items), score
    return best


def _scan_rewrite(obj, path="", depth=0, hits=None):
    if hits is None:
        hits = []
    if depth > 5:
        return hits
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = ("%s.%s" % (path, k)) if path else str(k)
            if REWRITE_KEY_RX.search(str(k)) and isinstance(v, (str, list)) and v:
                hits.append((p, str(v)[:60]))
            else:
                _scan_rewrite(v, p, depth + 1, hits)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:30]):
            _scan_rewrite(v, "%s[%d]" % (path, i), depth + 1, hits)
    return hits


def _quotes(text):
    return [m.group(1).strip() for m in QUOTE_RX.finditer(text or "") if m.group(1).strip()]


def _fragment_traceable(frag, normalized_ms):
    if not normalized_ms:
        return True
    parts = [p for p in re.split(r"…+|\.{3,}", frag) if p.strip()]
    pieces = [norm(p) for p in parts] or [norm(frag)]
    pieces = [p for p in pieces if len(p) >= 2]
    if not pieces:
        return True
    return any(p in normalized_ms for p in pieces)


def add_finding(findings, code, severity, message, cid=None):
    findings.append({"code": code, "severity": severity, "candidate_id": cid, "message": message})


def summarize(findings):
    summary = {"high": 0, "medium": 0, "low": 0, "total": len(findings)}
    for f in findings:
        summary[f["severity"]] = summary.get(f["severity"], 0) + 1
    return summary


def format_findings(findings, summary=None, limit=60):
    summary = summary or summarize(findings)
    lines = ["findings: high=%d medium=%d low=%d total=%d" % (summary["high"], summary["medium"], summary["low"], summary["total"])]
    order = {"high": 0, "medium": 1, "low": 2}
    for f in sorted(findings, key=lambda x: (order.get(x["severity"], 9), x["code"], str(x.get("candidate_id") or "")))[:limit]:
        cid = (" [%s]" % f["candidate_id"]) if f.get("candidate_id") else ""
        lines.append("%-6s %s%s: %s" % (f["severity"].upper(), f["code"], cid, f["message"]))
    if len(findings) > limit:
        lines.append("... %d more findings" % (len(findings) - limit))
    return "\n".join(lines)


def check_result(case, result_obj, worksheet=None, base_dir=None):
    findings = []
    if not isinstance(result_obj, dict):
        add_finding(findings, "RESULT_NOT_OBJECT", "high", "result.json 顶层必须是 JSON 对象")
        return findings, summarize(findings), {}
    case_id = (worksheet or {}).get("case_id") or find_case_id(case, base_dir)
    if worksheet is None:
        try:
            from wc_context import build_worksheet
            worksheet = build_worksheet(case, base_dir)
        except Exception as exc:
            add_finding(findings, "WORKSHEET_FALLBACK", "low", "无法从输入生成语境工作表：%s" % str(exc)[:80])
            worksheet = {"case_id": case_id, "candidates": [], "manuscript": {}}
    entries = {e["id"]: e for e in worksheet.get("candidates", [])}
    expected = [e["id"] for e in worksheet.get("candidates", [])]
    ms_text = ""
    try:
        ms_text = load_manuscript(case, base_dir)["text"]
    except Exception:
        ms_text = ""
    if not ms_text:
        seen_p, parts = set(), []
        for e in worksheet.get("candidates", []):
            t = e.get("paragraph") or ""
            if t and t not in seen_p:
                seen_p.add(t)
                parts.append(t)
        ms_text = "\n".join(parts)
    n_ms = norm(ms_text)
    for field, sev in (("case_id", "high"), ("result", "high"), ("status", "high"),
                       ("evidence", "medium"), ("uncertainties", "medium")):
        if field not in result_obj:
            add_finding(findings, "OUTER_FIELD_MISSING", sev, "顶层缺少统一字段 %s" % field)
    if str(result_obj.get("case_id", "")) != str(case_id):
        add_finding(findings, "CASE_ID_MISMATCH", "high",
                    "case_id=%r 与输入 %r 不一致" % (str(result_obj.get("case_id"))[:40], case_id))
    contract = find_contract(case, base_dir)
    if contract:
        for name in contract_top_fields(contract):
            if name not in result_obj:
                add_finding(findings, "CONTRACT_FIELD_MISSING", "high", "契约字段 %s 未出现在 result.json 顶层" % name)
    status = str(result_obj.get("status", ""))
    if not status.startswith(STATUS_PREFIXES):
        add_finding(findings, "STATUS_INVALID", "high", "status 需以 成功/部分完成/无法判断/失败 开头，实际：%r" % status[:40])
    for path, sample in _scan_rewrite(result_obj):
        add_finding(findings, "REWRITE_PRODUCED", "high", "%s 含改写内容（任务禁止改写原文）：%r" % (path, sample))
    jpath, judgments = find_judgments(result_obj, expected)
    if expected and not judgments:
        add_finding(findings, "JUDGMENTS_MISSING", "high", "未找到逐候选判断列表（expected %d 项）" % len(expected))
    seen = {}
    for idx, j in enumerate(judgments):
        cid_raw = _get(j, ID_KEYS)
        cid = str(cid_raw).strip() if cid_raw is not None else ""
        label = cid or ("#%d" % (idx + 1))
        if not cid:
            add_finding(findings, "JUDGMENT_ID_MISSING", "high", "第 %d 条判断缺少候选编号" % (idx + 1))
        elif cid in seen:
            add_finding(findings, "CANDIDATE_DUPLICATE", "high", "候选 %s 重复出现" % cid, cid)
        else:
            seen[cid] = j
        if cid and expected and cid not in entries:
            add_finding(findings, "CANDIDATE_UNKNOWN", "high", "候选 %s 不在输入清单中（越出候选范围）" % cid, cid)
        verdict_raw = _get(j, VERDICT_KEYS)
        verdict = str(verdict_raw).strip() if verdict_raw is not None else ""
        if verdict not in (VERDICT_REVISE, VERDICT_KEEP):
            add_finding(findings, "VERDICT_INVALID", "high",
                        "判断必须严格为“应修改”或“应保留”，实际：%r" % verdict[:20], cid or None)
        for fname, keys in REQUIRED_JUDGMENT_FIELDS:
            val = _get(j, keys)
            if val is None or not str(val).strip():
                add_finding(findings, "FIELD_EMPTY", "high", "候选 %s 缺少必需字段 %s" % (label, fname), cid or None)
        entry = entries.get(cid)
        ev = str(_get(j, EVID_KEYS) or "")
        quotes = _quotes(ev)
        if not quotes:
            add_finding(findings, "EVIDENCE_NO_QUOTE", "medium", "依据未引用可回查的原文片段（用「」或“”标出原句）", cid or None)
        else:
            traceable = [q for q in quotes if _fragment_traceable(q, n_ms)]
            if not traceable:
                add_finding(findings, "EVIDENCE_NOT_IN_SOURCE", "high",
                            "依据中的引文均未在原稿中找到：%r" % quotes[0][:40], cid or None)
            elif entry and entry.get("paragraph"):
                npara = norm(entry["paragraph"])
                if not any(_fragment_traceable(q, npara) for q in traceable):
                    add_finding(findings, "EVIDENCE_OUT_OF_CONTEXT", "medium",
                                "依据引文能回到原稿但不在候选所在段，请确认语境对位", cid or None)
        handling = str(_get(j, HANDLE_KEYS) or "")
        func = str(_get(j, FUNC_KEYS) or "")
        if verdict == VERDICT_REVISE:
            if REWRITE_RISK_RX.search(handling):
                add_finding(findings, "HANDLING_REWRITE_RISK", "high",
                            "处理方向主张整段重写/删除，越出“只清理对象”的编辑边界", cid or None)
            if handling and not PRESERVE_RX.search(handling):
                add_finding(findings, "PRESERVE_UNDECLARED", "medium",
                            "应修改项的处理方向未说明必须保留的内容（不可丢失信息）", cid or None)
            if entry:
                scope_status = (entry.get("scope") or {}).get("status")
                if scope_status == "locked":
                    add_finding(findings, "LOCK_VIOLATION", "high", "候选位于锁定范围却建议修改", cid or None)
                elif scope_status == "out_of_scope":
                    add_finding(findings, "OUT_OF_SCOPE_REVISE", "medium", "候选不在作者本轮编辑范围却建议修改", cid or None)
                prot = [p for p in entry.get("protective_signals") or []
                        if p.get("relation") == "overlaps_span" and p.get("strength") == "strong"]
                if prot:
                    codes = ",".join(p["key"] for p in prot[:3])
                    sev = "medium" if PRESERVE_RX.search(handling) else "high"
                    tail = "处理方向已声明保留，需人工确认" if sev == "medium" else "且未声明保留，存在严重误伤风险"
                    add_finding(findings, "PROTECTED_REVISE_RISK", sev,
                                "候选与受保护功能重叠（%s）却被判应修改；%s" % (codes, tail), cid or None)
        elif verdict == VERDICT_KEEP:
            if handling and not KEEP_RX.search(handling):
                add_finding(findings, "KEEP_HANDLING_UNCLEAR", "low", "应保留项的处理方向未明确写“保留/不修改”", cid or None)
            if not func:
                add_finding(findings, "KEEP_FUNCTION_EMPTY", "medium", "应保留项缺少语境功能说明", cid or None)
    missing = [cid for cid in expected if cid not in seen]
    for cid in missing:
        add_finding(findings, "CANDIDATE_MISSING", "high", "输入清单中的候选 %s 没有对应判断" % cid, cid)
    core_codes = ("VERDICT_INVALID", "FIELD_EMPTY", "CANDIDATE_UNKNOWN", "CANDIDATE_DUPLICATE")
    if status.startswith("成功") and (missing or any(f["code"] in core_codes for f in findings)):
        add_finding(findings, "STATUS_OVERSTATED", "medium", "status 声明成功，但覆盖或字段存在问题，应降为“部分完成”")
    stats = {"expected": len(expected), "judged": len(seen), "missing": len(missing), "judgment_path": jpath}
    return findings, summarize(findings), stats
