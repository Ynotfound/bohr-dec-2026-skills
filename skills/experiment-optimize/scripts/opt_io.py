"""Deterministic IO, exact-decimal helpers, unit conversion, symbol and contract mapping."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from hashlib import sha256
import json
from pathlib import Path
import re

TOOL = "optplan.py"
VERSION = "1.0.0"


class InputError(ValueError):
    """Raised for unreadable, ambiguous or structurally invalid input."""


def D(value, what="value"):
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, bool) or value is None:
        raise InputError(f"{what}: expected a number, got {value!r}")
    elif isinstance(value, int):
        d = Decimal(value)
    elif isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise InputError(f"{what}: non-finite number")
        d = Decimal(str(value))
    elif isinstance(value, str):
        s = value.strip().replace("\u2212", "-")
        if "," in s:
            if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?", s):
                s = s.replace(",", "")
            elif re.fullmatch(r"[+-]?\d+,\d+", s):
                s = s.replace(",", ".")
            else:
                raise InputError(f"{what}: ambiguous comma in number: {value!r}")
        if not s:
            raise InputError(f"{what}: empty numeric string")
        try:
            d = Decimal(s)
        except InvalidOperation:
            raise InputError(f"{what}: not a number: {value!r}") from None
    else:
        raise InputError(f"{what}: expected a number, got {type(value).__name__}")
    if not d.is_finite():
        raise InputError(f"{what}: non-finite number")
    return d


def num_text(d, places=None):
    d = D(d)
    if places is not None:
        d = d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
        t = format(d, "f")
    else:
        t = format(d.normalize(), "f")
        if "." in t:
            t = t.rstrip("0").rstrip(".")
    if t in ("-0", ""):
        t = "0"
    return t


def fmt_num(d):
    d = D(d)
    if d == d.to_integral_value():
        return int(d)
    return float(d)


def money(d):
    d = D(d)
    try:
        return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    except InvalidOperation:
        return d


def json_value(v):
    if isinstance(v, Decimal):
        return fmt_num(v)
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


def fmt_expr_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Decimal):
        return num_text(v)
    if isinstance(v, float):
        return num_text(Decimal(str(v)))
    return repr(v)


def _no_duplicate_keys(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise InputError(f"duplicate JSON key: {k}")
        out[k] = v
    return out


def load_json(path):
    p = Path(path)
    if not p.is_file():
        raise InputError(f"file not found: {p.as_posix()}")
    try:
        text = p.read_text("utf-8-sig")
    except (UnicodeDecodeError, OSError) as exc:
        raise InputError(f"cannot read {p.name}: {exc}") from None
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {p.name}: line {exc.lineno} column {exc.colno}: {exc.msg}") from None


def dump_json(obj, pretty=True):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      indent=2 if pretty else None,
                      separators=None if pretty else (",", ":")) + "\n"


def write_text(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def sha256_file(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def sha256_text(text):
    return sha256(text.encode("utf8")).hexdigest()


def normalize_unit(u):
    if u is None:
        return ""
    s = str(u).strip().lower().replace(" ", "")
    if s in ("°c", "℃", "degc", "celsius"):
        return "°c"
    if s in ("k", "kelvin"):
        return "k"
    if s in ("h", "hr", "hrs", "hour", "hours"):
        return "hour"
    if s in ("s", "sec", "secs", "second", "seconds"):
        return "s"
    if s in ("min", "mins", "minute", "minutes"):
        return "min"
    if s in ("kg", "g", "mg"):
        return s
    if s in ("l", "ml"):
        return s
    if s in ("mol", "mmol"):
        return s
    if s in ("pa", "kpa", "mpa", "bar"):
        return s
    return s


def convert_unit(value, from_unit, to_unit):
    a = normalize_unit(from_unit)
    b = normalize_unit(to_unit)
    if a == b:
        return D(value)
    ra = _unit_entry(a)
    rb = _unit_entry(b)
    if ra is None or rb is None or ra[0] != rb[0]:
        return None
    v = D(value)
    base = v * ra[1] + ra[2]
    return (base - rb[2]) / rb[1]


def _unit_entry(norm):
    table = {
        "°c": ("temperature", Decimal(1), Decimal("273.15")),
        "k": ("temperature", Decimal(1), Decimal(0)),
        "s": ("time", Decimal(1), Decimal(0)),
        "min": ("time", Decimal(60), Decimal(0)),
        "hour": ("time", Decimal(3600), Decimal(0)),
        "mg": ("mass", Decimal("0.001"), Decimal(0)),
        "g": ("mass", Decimal(1), Decimal(0)),
        "kg": ("mass", Decimal(1000), Decimal(0)),
        "ml": ("volume", Decimal("0.001"), Decimal(0)),
        "l": ("volume", Decimal(1), Decimal(0)),
        "mmol": ("amount", Decimal("0.001"), Decimal(0)),
        "mol": ("amount", Decimal(1), Decimal(0)),
        "pa": ("pressure", Decimal(1), Decimal(0)),
        "kpa": ("pressure", Decimal(1000), Decimal(0)),
        "mpa": ("pressure", Decimal(1000000), Decimal(0)),
        "bar": ("pressure", Decimal(100000), Decimal(0)),
    }
    return table.get(norm)


RESERVED_SYMBOLS = {"cost", "total_cost", "total_time", "time_hours", "response", "True", "False", "None"}


def symbol_map(spec):
    used = set(RESERVED_SYMBOLS)
    mapping = {}
    for p in spec.get("parameters") or []:
        name = p.get("name")
        if not isinstance(name, str) or not name:
            continue
        sym = p.get("symbol")
        if not (isinstance(sym, str) and sym.isidentifier()) or sym in used or sym in mapping.values():
            sym = None
        if sym is None and name.isidentifier() and name not in used and name not in mapping.values():
            sym = name
        if sym is None:
            base = re.sub(r"[^A-Za-z0-9_]", "_", name).strip("_") or "p"
            if base[0].isdigit():
                base = "p_" + base
            sym = base
            k = 2
            while sym in used or sym in mapping.values():
                sym = f"{base}_{k}"
                k += 1
        used.add(sym)
        mapping[name] = sym
    return mapping


def extra_symbol(name, used):
    base = re.sub(r"[^A-Za-z0-9_]", "_", str(name)).strip("_") or "r"
    if base[0].isdigit():
        base = "r_" + base
    sym = "resp_" + base
    k = 2
    while sym in used:
        sym = f"resp_{base}_{k}"
        k += 1
    return sym


FIELD_ALIASES = {
    "case_id": ("caseid", "case", "inputid", "案例", "题目编号"),
    "status": ("status", "runstatus", "executionstatus", "overallstatus", "resultstatus", "solverstatus", "state", "completion", "状态"),
    "summary": ("summary", "executivesummary", "shortsummary", "abstract", "conclusion", "brief", "overview", "摘要", "结论", "recommendationsummary", "keyfindings", "conclusionsummary", "finalanswer", "finalsummary"),
    "objective": ("objective", "objectives", "goal", "goals", "researchgoal", "optimizationgoal", "objectivefunction", "studygoal", "目标", "目标函数", "研究目标", "researchobjective", "studyobjective", "optimizationtarget", "targetgoal"),
    "recommended_plan": ("recommendedplan", "recommendation", "mainresult", "primaryresult", "result", "bestplan", "optimalplan", "chosenplan", "selectedplan", "topsolution", "recommendedparameters", "recommendedsettings", "recommendedvalues", "recommendedconfiguration", "optimalparameters", "recommendedexperiment", "推荐方案", "主结果", "建议方案", "推荐结果", "recommendeddesign", "optimaldesign", "decision", "bestsolution"),
    "experiment_plan": ("experimentplan", "plan", "protocol", "procedure", "design", "steps", "experimentaldesign", "experimentdesign", "experimentprocedure", "hypothesis", "hypotheses", "studyhypothesis", "variables", "experimentvariables", "controlvariables", "controls", "controlsandvariables", "实验方案", "方案", "实验步骤", "步骤", "methodology", "methods", "experimentalsetup", "experimentalprotocol"),
    "parameters": ("parameters", "parametertable", "keyparameters", "parameterrecommendations", "parametervalues", "parameterplan", "parameterdesign", "parameterdomain", "parametertuning", "参数", "关键参数", "参数表", "参数建议", "参数推荐", "parametersetpoints", "parameterrecommendation", "parametersuggestions", "keysparameters", "keyparameter"),
    "feasible_region": ("feasible", "feasibleregion", "feasiblerange", "feasibility", "feasibilityanalysis", "allowedrange", "permittedrange", "operatingrange", "range", "bounds", "domain", "可行域", "可行区间", "可行范围", "允许范围"),
    "response_metrics": ("responsemetrics", "metrics", "responses", "readout", "readoutcriteria", "responsecriteria", "measurementplan", "measurementmethod", "measurementprotocol", "responsedefinition", "responsemeasurement", "responsetarget", "targetresponse", "indicators", "measurements", "指标", "响应指标", "判读标准", "测量方法", "响应定义", "measurementcriteria", "readoutplan"),
    "search_strategy": ("searchstrategy", "searchplan", "searchbudget", "stagedsearch", "stagedsearchplan", "experimentalsearch", "search", "strategy", "optimization", "optimizationstrategy", "nextbatch", "nextpoints", "nextround", "roundplan", "stopcriteria", "stoppingcriteria", "stoppingrules", "terminationcriteria", "convergencecriteria", "搜索策略", "搜索计划", "搜索", "策略", "下一批", "停止条件", "nextsteps", "iterationplan", "adaptiveplan", "samplingplan", "explorationplan", "searchmethod", "optimizationmethod"),
    "resources": ("resources", "resource", "resourcecontract", "cost", "costs", "costestimate", "costbreakdown", "costanalysis", "costcalculation", "budget", "budgetplan", "timebudget", "timecost", "pricecontract", "实验成本", "资源", "资源合同", "成本", "成本明细", "预算", "costmodel", "resourceplan", "budgetcontract", "bookingcontract", "timecostbudget", "costandtime", "costtime", "resourceandcost", "pricingandbooking"),
    "tradeoff": ("tradeoff", "tradeoffs", "tradeoffanalysis", "costtradeoff", "costresponsetradeoff", "paretotradeoff", "pareto", "costresponsefrontier", "权衡", "取舍", "成本响应权衡", "costbenefit"),
    "candidate_plans": ("candidateplans", "candidates", "candidateaudit", "candidateassessment", "candidateevaluation", "candidatescheck", "planaudit", "planassessment", "planreview", "planreviews", "planscomparison", "plancomparison", "planversions", "versionevaluation", "comparison", "versions", "候选方案", "方案比较", "方案审计", "候选", "版本比较", "versionaudit", "planversionaudit", "candidateversions", "candidatecomparison", "candidateplanversions"),
    "constraints": ("constraints", "constraintsapplied", "constraintlist", "appliedconstraints", "constraintsatisfaction", "constraintchecks", "constraintaudit", "约束", "约束列表", "约束满足", "constraintstatus", "constraintcompliance", "constraintchecklist"),
    "infeasibility": ("infeasibility", "infeasible", "nofeasibleplan", "conflict", "constraintconflict", "relaxations", "松弛", "冲突", "不可行", "不可行分析", "infeasibilityanalysis", "conflictanalysis"),
    "evidence": ("evidence", "evidenceitems", "basis", "rationale", "sources", "source", "sourcematerials", "materials", "references", "citations", "justification", "依据", "证据", "来源", "文献", "supportingevidence", "referencedsources", "evidencesources", "referencedmaterials"),
    "risks": ("risks", "risk", "risklist", "riskregister", "riskassessment", "risksandmitigations", "hazards", "风险", "风险提示", "风险与缓解", "riskanalysis", "riskmitigation", "mitigations", "riskitems", "risknotes"),
    "basis_and_risks": ("basisandrisks", "evidenceandrisks", "rationaleandrisks", "risksandexceptions", "evidenceandexceptions", "依据与风险", "依据和风险", "依据及风险", "风险与依据", "证据与风险"),
    "exception_handling": ("exceptionhandling", "exceptions", "failuremodes", "failures", "contingency", "contingencyplan", "fallback", "fallbackplan", "errorhandling", "异常", "异常处理", "降级", "失败处理", "failureplan", "exceptionplan"),
    "confirmations": ("confirmations", "confirmationitems", "confirmation", "confirm", "approvals", "pendingconfirmations", "manualconfirmations", "safety", "ethics", "expertreview", "确认项", "确认", "待确认", "审批", "安全", "伦理", "safetychecks", "requiredapprovals", "expertconfirmations", "requiredconfirmations", "safetyandethics", "confirmationchecklist"),
    "assumptions": ("assumptions", "assumption", "premises", "workingassumptions", "假设", "前提", "assumptionlist"),
    "uncertainty": ("uncertainty", "uncertainties", "uncertaintyanalysis", "confidence", "error", "erroranalysis", "不确定", "不确定性", "limitations", "uncertaintystatement", "uncertaintynotes"),
    "provenance": ("provenance", "audit", "audittrail", "trace", "reproducibility", "changelog", "changerecords", "modificationlog", "decisionlog", "decisionrecords", "来源记录", "审计", "可复现", "变更记录", "reproduction", "recordlog", "dataprovenance", "sourceprovenance", "reproducibilityrecord"),
    "validation": ("validation", "validationchecks", "validationresults", "validationrequirements", "requiredvalidation", "automatedchecks", "verificationchecks", "验证", "验证结果", "校验", "validationplan", "checklist", "validationitems", "verification", "verificationresults", "requiredchecks", "validationcriteria", "validationstatus"),
    "diagnostics": ("diagnostics", "dataquality", "datachecks", "consistencychecks", "diagnosticchecks", "数据检查"),
}


def _norm_key(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(s).lower())


def map_contract_field(name, description=""):
    nk = _norm_key(name)
    if nk == "id":
        return "case_id"
    for canon, aliases in FIELD_ALIASES.items():
        if nk == _norm_key(canon):
            return canon
        for a in aliases:
            if nk == _norm_key(a):
                return canon
    for text in (nk, _norm_key(description)):
        if not text:
            continue
        best = None
        for canon, aliases in FIELD_ALIASES.items():
            for a in (canon,) + aliases:
                na = _norm_key(a)
                if na and na in text and (best is None or len(na) > best[1]):
                    best = (canon, len(na))
        if best:
            return best[0]
    return None


def extract_contract_value(cand):
    fields = []
    if cand is None:
        return fields
    meta = {"format", "version", "description", "notes", "type", "protocol", "instructions"}
    if isinstance(cand, dict):
        inner = None
        for k in ("fields", "required_fields", "required", "properties", "outputs", "sections"):
            v = cand.get(k)
            if isinstance(v, (dict, list)):
                inner = v
                break
        src = inner if inner is not None else {k: v for k, v in cand.items() if k not in meta}
        if isinstance(src, dict):
            for k, v in src.items():
                desc = ""
                if isinstance(v, str):
                    desc = v
                elif isinstance(v, dict):
                    desc = str(v.get("description") or v.get("desc") or "")
                fields.append({"name": str(k), "description": desc})
        else:
            return extract_contract_value(src)
    elif isinstance(cand, list):
        for it in cand:
            if isinstance(it, str) and it.strip():
                fields.append({"name": it.strip(), "description": ""})
            elif isinstance(it, dict):
                n = it.get("name") or it.get("field") or it.get("key") or it.get("id")
                if n:
                    fields.append({"name": str(n), "description": str(it.get("description") or it.get("desc") or "")})
    seen = set()
    out = []
    for f in fields:
        if f["name"] in seen:
            continue
        seen.add(f["name"])
        out.append(f)
    return out
