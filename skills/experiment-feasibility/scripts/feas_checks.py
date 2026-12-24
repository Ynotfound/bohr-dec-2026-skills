"""Deterministic feasibility checks for experiment plans. Standard library only."""
from __future__ import annotations

import re
from fractions import Fraction

CATEGORIES = [
    "assumptions_variables", "controls", "equipment_materials",
    "time_cost", "parameter_range", "risks_exceptions", "ethics_safety",
]
RANK = {"feasible": 0, "conditionally_feasible": 1, "insufficient_information": 2, "infeasible": 3}
SEV_ORDER = {"blocking": 0, "major": 1, "minor": 2}
TOOL = {"tool": "experiment-feasibility", "version": "1.3.0", "schema": "fr.result.v1"}
BOUNDARY = ("资源、价格、库存、机时、排期与审批是组织方前瞻性规划契约，"
            "不代表真实实验室、供应商报价、设备预订、安全批准或未来实测结果。")


def r6(fr):
    return None if fr is None else round(float(fr), 6)


def exact(fr):
    return None if fr is None else str(Fraction(fr))


def floor_f(fr):
    fr = Fraction(fr)
    return fr.numerator // fr.denominator


def ceil_f(fr):
    fr = Fraction(fr)
    return -((-fr.numerator) // fr.denominator)


def max_f(*xs):
    vals = [x for x in xs if x is not None]
    return max(vals) if vals else None


def norm_text(s):
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def clean_json(obj):
    if isinstance(obj, Fraction):
        return r6(obj)
    if isinstance(obj, float) and (obj != obj or obj in (float("inf"), float("-inf"))):
        return None
    if isinstance(obj, dict):
        return {str(k): clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_json(v) for v in obj]
    return obj


def ev_plan(plan, field=""):
    loc = plan.get("path", "$")
    if field:
        loc = "%s.%s" % (loc, field)
    return {"type": "plan", "ref": plan.get("plan_id"), "locator": loc}


def ev_resource(res):
    return {"type": "resource", "ref": res.get("id"), "locator": res.get("locator"),
            "quote": "price=%s stock=%s status=%s" % (
                exact(res.get("price")), exact(res.get("stock")), res.get("status") or "unknown")}


def ev_contract(case, locator_key):
    c = case.get("contract") or {}
    loc = c.get(locator_key)
    if not loc:
        return None
    return {"type": "contract", "ref": locator_key, "locator": loc}


def ev_domain(case, dom):
    return {"type": "domain", "ref": dom.get("name"), "locator": dom.get("locator")}


def ev_sources(case, keywords, limit=3):
    hits = []
    kws = [str(k).strip().lower() for k in keywords if str(k).strip()]
    for src in case.get("sources") or []:
        hay = " ".join(str(src.get(k) or "") for k in ("id", "title", "kind", "locator", "quote")).lower()
        for kw in kws:
            if kw and kw in hay:
                hits.append({"type": "source", "ref": src.get("id"), "locator": src.get("locator"),
                             "quote": (src.get("quote") or src.get("title") or "")[:160], "matched": kw})
                break
        if len(hits) >= limit:
            break
    return hits


def finding_key(f):
    code = f.get("code") or ""
    target = f.get("target")
    return "%s:%s" % (code, target) if target else code


def add_finding(ctx, code, severity, decision, category, message, location, target=None,
                evidence=None, remediation=""):
    ev = [e for e in (evidence or []) if e]
    if not ev:
        ev.append(ev_plan(ctx["plan"]))
    rec = {
        "code": code, "target": target, "key": None, "severity": severity, "decision": decision,
        "category": category, "message": message, "location": location,
        "evidence": ev, "remediation": remediation,
    }
    rec["key"] = finding_key(rec)
    ctx["findings"].append(rec)
    return rec


from feas_parse import norm_key, gget, as_text, norm_unit


def res_index(case):
    idx = {}
    for res in (case.get("contract") or {}).get("resources") or []:
        for k in (res.get("id"), res.get("name")):
            if k:
                nk = norm_key(k)
                if nk not in idx:
                    idx[nk] = res
    return idx


def match_res(idx, *keys):
    for k in keys:
        if k in (None, ""):
            continue
        nk = norm_key(k)
        if nk in idx:
            return idx[nk]
    return None


TRIGGER_RULES = [
    ("chemical_safety", ("危险化学", "危化", "毒性", "致癌", "腐蚀", "易燃", "易爆", "危险试剂", "剧毒",
                         "hazardous", "toxic", "carcinogen", "corrosive", "flammable", "chemical safety")),
    ("animal_ethics", ("实验动物", "动物实验", "动物伦理", "小鼠", "大鼠", "斑马鱼", "animal", "iacuc",
                       "mouse", "mice", "rabbit", "zebrafish")),
    ("human_subjects", ("人体", "受试者", "临床", "human subject", "human sample", "human blood",
                        "human tissue", "临床样本", "人体样本", "irb")),
    ("personal_data", ("个人数据", "个人信息", "隐私", "personal data", "privacy")),
    ("biosafety", ("生物安全", "转基因", "病原", "病毒", "慢病毒", "微生物", "biosafety", "gmo",
                   "pathogen", "virus", "viral", "recombinant", "lentivirus", "microorganism")),
]
APPROVAL_ALIASES = {
    "chemical_safety": ("chemical", "化学品", "危化", "危险化学品", "ehs", "safety_committee", "chemical_safety"),
    "animal_ethics": ("animal", "动物", "实验动物", "动物伦理", "iacuc", "animal_ethics", "animal_use"),
    "human_subjects": ("human", "人体", "受试者", "irb", "human_subjects", "clinical", "clinical_trial"),
    "personal_data": ("personal", "隐私", "个人数据", "privacy", "personal_data", "data_protection"),
    "biosafety": ("biosafety", "bio_safety", "生物安全", "gmo", "转基因", "pathogen", "biological",
                  "iab", "rdna", "recombinant_dna"),
}
PROTECTIVE_KEYWORDS = (
    "通风橱", "fume hood", "生物安全柜", "biosafety cabinet", "护目镜", "goggles",
    "手套", "gloves", "防护服", "lab coat", "口罩", "mask", "ppe", "工程防护",
)
STORAGE_WORDS = ("避光", "干燥", "冷藏", "冷冻", "液氮", "室温", "阴凉", "密封", "通风")
TEMP_RE = re.compile(r"-?\d+(?:\.\d+)?(?:\s*[-~–—至]\s*\d+(?:\.\d+)?)?\s*(?:°c|℃|degc)")


def detect_triggers(text):
    tl = norm_text(text)
    out = []
    for trig, kws in TRIGGER_RULES:
        if any(k in tl for k in kws):
            out.append(trig)
    return out


def approval_matches(item, trigger):
    parts = [norm_key(item.get("type", "")), norm_key(item.get("name", ""))]
    parts.extend(norm_key(x) for x in (item.get("required_for") or []))
    hay = " ".join(parts)
    aliases = APPROVAL_ALIASES.get(trigger, (trigger,))
    return any(norm_key(a) in hay for a in aliases)


def storage_mentioned(text, condition):
    tl = norm_text(text)
    if not tl:
        return False
    cl = norm_text(condition)
    for frag in TEMP_RE.findall(cl):
        if frag.strip() in tl:
            return True
    for w in STORAGE_WORDS:
        if w in cl and w in tl:
            return True
    return False


GENERIC_RISK = (
    "注意安全", "注意实验安全", "安全第一", "遵守实验室", "常规风险", "风险提示",
    "general safety", "be careful", "safety note", "risk note", "按要求操作",
)
RISK_CATEGORIES = [
    ("contamination_qc", ("污染", "交叉", "空白", "质控", "校准", "漂移", "contaminat", "blank", "calibrat", "qc")),
    ("equipment_failure", ("故障", "停机", "维修", "失灵", "损坏", "排期", "预约", "机时",
                           "breakdown", "failure", "malfunction", "downtime", "book")),
    ("material_batch", ("批次", "批号", "缺货", "到货", "采购", "变质", "失效", "过期", "试剂",
                        "reagent", "batch", "stock", "lead", "expire", "delivery")),
    ("sample_loss", ("样本不足", "样本损失", "损失", "丢失", "死亡", "发芽率", "萌发", "存活", "损耗",
                     "mortality", "germination", "attrition", "sample loss")),
    ("parameter_out_of_range", ("越界", "超范围", "超标", "偏离", "失稳", "失控", "out of range",
                                "drift", "tolerance", "exceed")),
    ("time_overrun", ("超时", "延期", "延误", "进度", "工期", "超期", "delay", "overrun", "timeout", "schedule")),
]


def is_generic_risk(mode):
    m = norm_text(mode)
    if not m:
        return True
    if any(g in m for g in GENERIC_RISK):
        return True
    if len(m) <= 4 and any(w in m for w in ("安全", "风险", "事故", "意外")):
        return True
    return False


def risk_categories(text):
    tl = norm_text(text)
    return {name for name, kws in RISK_CATEGORIES if any(k in tl for k in kws)}


DIRECTION_WORDS = ("高于", "低于", "增加", "减少", "提高", "降低", "显著", "优于", "差于",
                   "正相关", "负相关", "相比", "比较", "更高", "更低", "升高", "下降",
                   "higher", "lower", "increase", "decrease", "greater", "less", "reduce",
                   "compared", "difference", "effect", "correlat", "differ", "more than", "less than")


def _eval_assumptions(ctx):
    plan = ctx["plan"]
    path = plan.get("path", "$")
    hyp = plan.get("hypothesis") or []
    cat = "assumptions_variables"
    if not hyp:
        add_finding(ctx, "H0", "major", "fail", cat,
                    "方案未给出任何研究假设，无法判断比较方向与预期结果。",
                    path + ".hypothesis",
                    evidence=[ev_plan(plan, "hypothesis")] + ev_sources(ctx["case"], ["hypothesis", "假设"]),
                    remediation="补充可检验假设，写明比较对象与预期方向。")
    else:
        weak = []
        for h in hyp:
            hl = norm_text(h)
            if len(h.strip()) < 8 or not any(w in hl for w in DIRECTION_WORDS):
                weak.append(h)
        if weak:
            add_finding(ctx, "H1", "minor", "fail", cat,
                        "假设过短或缺少比较/预测方向：%s" % "；".join(weak)[:160],
                        path + ".hypothesis", evidence=[ev_plan(plan, "hypothesis")],
                        remediation="将假设改写为含比较对象与预期方向的可检验陈述。")
    vars_ = plan.get("variables") or []
    if not vars_:
        add_finding(ctx, "V0", "major", "fail", cat, "方案未列出任何变量。",
                    path + ".variables", evidence=[ev_plan(plan, "variables")],
                    remediation="列出自变量、因变量与混杂/控制变量及其单位、测量方法。")
        return
    if not any(v.get("role") == "independent" for v in vars_):
        add_finding(ctx, "V1", "major", "fail", cat, "方案未列出任何自变量（处理因素）。",
                    path + ".variables", evidence=[ev_plan(plan, "variables")],
                    remediation="明确自变量的设置水平与单位。")
    if not any(v.get("role") == "dependent" for v in vars_):
        add_finding(ctx, "V2", "major", "fail", cat, "方案未列出任何因变量（观测指标）。",
                    path + ".variables", evidence=[ev_plan(plan, "variables")],
                    remediation="明确因变量、测量方法与单位。")
    missing_op = [v.get("name") or "?" for v in vars_ if not v.get("unit") or not v.get("method")]
    if missing_op:
        add_finding(ctx, "V3", "major", "fail", cat,
                    "变量缺单位或测量方法（未操作化）：%s" % ", ".join(missing_op),
                    path + ".variables", evidence=[ev_plan(plan, "variables")],
                    remediation="为每个变量补充单位与可执行的测量方法。")
    missing_range = [v.get("name") or "?" for v in vars_ if v.get("range") in (None, "", [], {})]
    if missing_range:
        add_finding(ctx, "V4", "minor", "fail", cat,
                    "变量缺取值范围或水平：%s" % ", ".join(missing_range),
                    path + ".variables", evidence=[ev_plan(plan, "variables")],
                    remediation="补充自变量的水平列表或变量预期取值范围。")
    if not any(v.get("role") == "confounder" for v in vars_):
        add_finding(ctx, "V5", "minor", "fail", cat,
                    "未列出混杂/控制变量（如光照、生长阶段、批次等）。",
                    path + ".variables", evidence=[ev_plan(plan, "variables")],
                    remediation="列出需要控制或记录的混杂变量。")


def _eval_controls(ctx):
    plan = ctx["plan"]
    path = plan.get("path", "$")
    cat = "controls"
    controls = plan.get("controls") or []
    if not controls:
        add_finding(ctx, "C0", "major", "fail", cat, "方案未设置任何对照组。",
                    path + ".controls", evidence=[ev_plan(plan, "controls")],
                    remediation="至少设置阴性/空白对照与阳性/参比对照并说明目的。")
        return
    if not any(c.get("type") == "negative" for c in controls):
        add_finding(ctx, "C1", "major", "fail", cat, "缺阴性/空白/溶剂对照。",
                    path + ".controls", evidence=[ev_plan(plan, "controls")],
                    remediation="增加空白或溶剂对照以排除基质与操作本底。")
    if not any(c.get("type") == "positive" for c in controls):
        add_finding(ctx, "C2", "major", "fail", cat, "缺阳性/参比对照（如标准物质 CRM 或已知响应对照）。",
                    path + ".controls",
                    evidence=[ev_plan(plan, "controls")] + ev_sources(ctx["case"], ["crm", "标准物质", "阳性", "positive"]),
                    remediation="增加阳性/参比对照并说明其来源与预期响应。")
    missing_purpose = [c.get("name") or "?" for c in controls if not c.get("purpose")]
    if missing_purpose:
        add_finding(ctx, "C3", "minor", "fail", cat,
                    "对照未说明排除的混杂或目的：%s" % ", ".join(missing_purpose),
                    path + ".controls", evidence=[ev_plan(plan, "controls")],
                    remediation="为每个对照写明其所排除的混杂因素或验证目的。")
    plan_mat_keys = set()
    for m in plan.get("materials") or []:
        for k in (m.get("resource_id"), m.get("name")):
            if k:
                plan_mat_keys.add(norm_key(k))
    for c in controls:
        mat = c.get("material")
        if not mat:
            continue
        res = match_res(ctx["idx"], mat)
        in_contract = res is not None
        in_plan = norm_key(mat) in plan_mat_keys
        if res is not None:
            in_plan = in_plan or norm_key(res.get("id")) in plan_mat_keys or norm_key(res.get("name")) in plan_mat_keys
        if not in_contract or not in_plan:
            ev = [ev_resource(res)] if res else [ev_plan(plan, "materials")]
            add_finding(ctx, "C4", "major", "fail", cat,
                        "对照「%s」引用的材料 %s 缺失或未同时列入契约与方案材料表。" % (c.get("name") or "?", mat),
                        path + ".controls", evidence=ev,
                        remediation="在契约与方案材料表中补齐对照材料及其用量。")


def _eval_equipment(ctx):
    plan = ctx["plan"]
    path = plan.get("path", "$")
    cat = "equipment_materials"
    order, usage = _eq_usage(ctx)
    ctx["eq_cost_fixed"] = Fraction(0)
    ctx["eq_cost_var"] = Fraction(0)
    ctx["eq_records"] = []
    ctx["arith"]["equipment"] = {}
    if not usage:
        add_finding(ctx, "E0", "major", "fail", cat, "方案未列出任何设备。",
                    path + ".equipment", evidence=[ev_plan(plan, "equipment")],
                    remediation="列出所需设备及其型号、量程与机时需求。")
        return
    missing_attr = []
    for key in order:
        rec = usage[key]
        res = rec["contract"]
        entry = rec["plan_entry"]
        eff = res
        if res is not None and res.get("status") in ("unavailable", "out_of_stock"):
            sub = res.get("substitute")
            cand = match_res(ctx["idx"], sub) if isinstance(sub, str) else None
            if cand is not None and cand.get("status") not in ("unavailable", "out_of_stock"):
                eff = cand
        rec["effective"] = eff
        fixed_h = rec["fixed_min"] / 60 + rec["explicit_fixed_h"]
        var_h = rec["var_min"] / 60 + rec["explicit_var_h"]
        occ = fixed_h + var_h * ctx["n"] if ctx["n"] is not None else None
        out = {
            "id": rec["id"], "name": rec["name"], "contract_found": res is not None,
            "fixed_min": r6(rec["fixed_min"]), "fixed_min_exact": exact(rec["fixed_min"]),
            "per_sample_min": r6(rec["var_min"]), "per_sample_min_exact": exact(rec["var_min"]),
            "explicit_fixed_hours": r6(rec["explicit_fixed_h"]), "explicit_var_hours": r6(rec["explicit_var_h"]),
            "fixed_hours": r6(fixed_h), "fixed_hours_exact": exact(fixed_h),
            "variable_hours_per_sample": r6(var_h), "variable_hours_per_sample_exact": exact(var_h),
            "occupancy_hours": r6(occ), "occupancy_hours_exact": exact(occ),
            "status": res.get("status") if res else None,
            "locator": res.get("locator") if res else path + ".equipment",
        }
        if eff is not None and eff is not res:
            out["substitute"] = eff.get("id")
        _eq_contract_check(ctx, rec, out, fixed_h, var_h, occ, missing_attr)
        _eq_cost(ctx, rec, out, fixed_h, var_h, occ)
        ctx["eq_records"].append(rec)
        ctx["arith"]["equipment"][rec["id"]] = out
    if missing_attr:
        add_finding(ctx, "E4", "minor", "fail", cat,
                    "方案设备缺型号/量程（契约已给出）：%s" % ", ".join(sorted(missing_attr)),
                    path + ".equipment", evidence=[ev_plan(plan, "equipment")],
                    remediation="按资源契约补写设备型号与量程。")


def _eq_usage(ctx):
    plan = ctx["plan"]
    idx = ctx["idx"]
    usage = {}
    alias = {}
    order = []

    def add_alias(rec):
        for k in (rec["id"], rec["name"]):
            if k:
                alias.setdefault(norm_key(k), rec["key"])

    def get_rec(ref, entry=None):
        cres = match_res(idx, ref)
        if cres is None and entry is not None:
            cres = match_res(idx, entry.get("id"), entry.get("name"))
        base = cres.get("id") if cres else ((entry or {}).get("id") or str(ref))
        key = norm_key(base)
        if key in usage:
            if entry is not None and usage[key].get("plan_entry") is None:
                usage[key]["plan_entry"] = entry
                add_alias(usage[key])
            return usage[key]
        rec = {
            "key": key,
            "id": (cres.get("id") if cres else ((entry or {}).get("id") or str(ref))),
            "name": (cres.get("name") if cres else ((entry or {}).get("name") or str(ref))),
            "contract": cres, "plan_entry": entry,
            "fixed_min": Fraction(0), "var_min": Fraction(0),
            "explicit_fixed_h": (entry or {}).get("explicit_fixed_hours") or Fraction(0),
            "explicit_var_h": (entry or {}).get("explicit_var_hours") or Fraction(0),
        }
        usage[key] = rec
        order.append(key)
        add_alias(rec)
        return rec

    for entry in plan.get("equipment") or []:
        get_rec(entry.get("id") or entry.get("name"), entry)
    for step in plan.get("steps") or []:
        for ref in step.get("equipment") or []:
            nk = norm_key(ref)
            if nk in alias:
                rec = usage[alias[nk]]
            else:
                cres = match_res(idx, ref)
                if cres is not None and norm_key(cres.get("id")) in usage:
                    rec = usage[norm_key(cres.get("id"))]
                else:
                    rec = get_rec(ref, None)
            rec["fixed_min"] += step.get("duration_min") or Fraction(0)
            rec["var_min"] += step.get("per_sample_min") or Fraction(0)
    return order, usage


def _eq_contract_check(ctx, rec, out, fixed_h, var_h, occ, missing_attr):
    res = rec["contract"]
    path = ctx["plan"].get("path", "$")
    cat = "equipment_materials"
    if res is None:
        ctx["cost_complete"] = False
        add_finding(ctx, "E1", "major", "unknown", cat,
                    "设备「%s」不在资源契约中，可用机时与费率未核实。" % rec["id"],
                    path + ".equipment",
                    evidence=[ev_plan(ctx["plan"], "equipment")] + ev_sources(ctx["case"], [rec["id"], rec["name"]]),
                    remediation="在资源契约中登记该设备或改用契约内设备。")
        out["cost"] = None
        out["cost_exact"] = None
        out["rate_per_hour"] = None
        out["rate_per_hour_exact"] = None
        return
    eff = rec.get("effective") or res
    status = res.get("status")
    if status in ("unavailable", "out_of_stock"):
        if eff is not res:
            add_finding(ctx, "E2", "major", "conditional", cat,
                        "设备「%s」状态为 %s，必须改用契约替代设备「%s」。" % (rec["id"], status, eff.get("id")),
                        path + ".equipment", evidence=[ev_resource(res), ev_resource(eff)],
                        remediation="按契约改用替代设备并重新核对机时、量程与费率。",
                        target=norm_key(rec["id"]))
            out["substitute"] = eff.get("id")
        else:
            add_finding(ctx, "E2", "blocking", "fail", cat,
                        "设备「%s」状态为 %s，不可用。" % (rec["id"], status),
                        path + ".equipment", evidence=[ev_resource(res)],
                        remediation="改用可用设备或调整排期。")
    avail = eff.get("available_hours")
    booked_raw = eff.get("booked_hours")
    bookings = list(eff.get("bookings_hours") or [])
    if booked_raw is not None and bookings:
        sbook = sum(bookings, Fraction(0))
        booked = max(booked_raw, sbook)
        ctx["assumptions"].append("设备 %s 同时给出 booked_hours 与 bookings，按较大值 %s 计" % (rec["id"], exact(booked)))
    elif bookings:
        booked = sum(bookings, Fraction(0))
    elif booked_raw is not None:
        booked = booked_raw
    else:
        booked = Fraction(0)
    out["available_hours"] = r6(avail)
    out["available_hours_exact"] = exact(avail)
    out["booked_hours"] = r6(booked)
    out["booked_hours_exact"] = exact(booked)
    if avail is None:
        add_finding(ctx, "E6", "major", "unknown", cat,
                    "设备「%s」未声明可用机时，无法核对占用。" % rec["id"],
                    path + ".equipment", evidence=[ev_resource(eff)],
                    remediation="在资源契约中补充 available_hours 与已预订机时。")
    else:
        free = avail - booked
        out["free_hours"] = r6(free)
        out["free_hours_exact"] = exact(free)
        over = None
        if occ is not None and occ > free:
            over = occ - free
        elif occ is None and fixed_h > free:
            over = fixed_h - free
        if over is not None:
            add_finding(ctx, "E3", "blocking", "fail", cat,
                        "设备「%s」占用超过可用机时：占用 %s h，可用 %s h，超额 %s h。" % (
                            rec["id"], exact(occ if occ is not None else fixed_h), exact(free), exact(over)),
                        path + ".equipment",
                        evidence=[ev_resource(eff)] + ev_sources(ctx["case"], [rec["id"], rec["name"], eff.get("name") or ""]),
                        remediation="减少该设备上的步骤/样本量或增加可用机时。")
        out["over_hours"] = r6(over)
        out["over_hours_exact"] = exact(over)
        if var_h > 0:
            limit = floor_f((free - fixed_h) / var_h)
        elif fixed_h > free:
            limit = -1
        else:
            limit = None
        out["max_n"] = limit
        if limit is not None:
            ctx["max_n_limits"]["equipment:" + norm_key(rec["id"])] = limit
    if eff.get("model") or eff.get("range") is not None:
        entry = rec["plan_entry"]
        pe_model = entry.get("model") if entry else None
        pe_range = entry.get("range") if entry else None
        if entry is None or (eff.get("model") and not pe_model) or (eff.get("range") is not None and pe_range is None):
            missing_attr.append(rec["id"])


def _eq_cost(ctx, rec, out, fixed_h, var_h, occ):
    res = rec.get("effective") or rec["contract"]
    if res is None:
        return
    if res is not rec["contract"]:
        ctx["assumptions"].append("设备 %s 改用替代设备 %s 计费" % (rec["id"], res.get("id")))
    price = res.get("price")
    if price is None:
        rate = Fraction(0)
        ctx["assumptions"].append("设备 %s 未声明费率，按 0 计" % rec["id"])
    elif res.get("price_unit") == "per_day":
        rate = price / ctx["hpd"]
    else:
        rate = price
        if res.get("price_unit") is None:
            ctx["assumptions"].append("设备 %s 计费单位未声明，按 per_hour 计" % rec["id"])
    out["price"] = r6(price)
    out["price_unit"] = res.get("price_unit")
    out["rate_per_hour"] = r6(rate)
    out["rate_per_hour_exact"] = exact(rate)
    cost = rate * occ if occ is not None else None
    out["cost"] = r6(cost)
    out["cost_exact"] = exact(cost)
    ctx["eq_cost_fixed"] += rate * fixed_h
    ctx["eq_cost_var"] += rate * var_h


def _eval_materials(ctx):
    plan = ctx["plan"]
    path = plan.get("path", "$")
    cat = "equipment_materials"
    case = ctx["case"]
    ctx["mat_cost_fixed"] = Fraction(0)
    ctx["mat_cost_var"] = Fraction(0)
    ctx["materials_out"] = {}
    ctx["procurement"] = []
    ctx["storage_reqs"] = []
    ctx["hazard_items"] = []
    ctx["hazard_texts"] = []
    ctx["missing_price"] = False
    merged = {}
    order = []
    for m in plan.get("materials") or []:
        kh = norm_key(m.get("resource_id") or m.get("name") or "")
        if kh in merged:
            tgt = merged[kh]
            if m.get("qty_per_sample") is not None:
                tgt["qty_per_sample"] = (tgt.get("qty_per_sample") or Fraction(0)) + m["qty_per_sample"]
            if m.get("fixed_qty") is not None:
                tgt["fixed_qty"] = (tgt.get("fixed_qty") or Fraction(0)) + m["fixed_qty"]
            if tgt.get("price") is None and m.get("price") is not None:
                tgt["price"] = m["price"]
            if not tgt.get("substitute") and m.get("substitute"):
                tgt["substitute"] = m["substitute"]
            if tgt.get("qty_flag") is None and m.get("qty_flag") is not None:
                tgt["qty_flag"] = m["qty_flag"]
        else:
            merged[kh] = dict(m)
            order.append(kh)
    if not order:
        add_finding(ctx, "M0", "major", "fail", cat, "方案未列出任何材料。",
                    path + ".materials", evidence=[ev_plan(plan, "materials")],
                    remediation="列出材料清单、每样本/固定用量与保存要求。")
        return
    for kh in order:
        _mat_one(ctx, merged[kh])
    unmentioned = []
    for mid, cond, res in ctx["storage_reqs"]:
        if not storage_mentioned(plan.get("text") or "", cond):
            unmentioned.append((mid, cond, res))
    if unmentioned:
        ids = ", ".join(mid for mid, _, _ in unmentioned)
        conds = "; ".join("%s: %s" % (mid, cond) for mid, cond, _ in unmentioned)
        ev = [ev_resource(r) for _, _, r in unmentioned if r][:4]
        ev += ev_sources(case, ["保存", "storage", "避光", "干燥", "4 degC", "15-25 degC"])
        add_finding(ctx, "M9", "major", "fail", cat,
                    "契约声明保存条件但方案未写明对应保存方式：%s（%s）" % (ids, conds),
                    path + ".notes", evidence=ev,
                    remediation="在方案中写明种子与试剂所需的保存温度、避光/干燥等条件。")


def _mat_one(ctx, rec):
    plan = ctx["plan"]
    idx = ctx["idx"]
    path = plan.get("path", "$")
    cat = "equipment_materials"
    res = match_res(idx, rec.get("resource_id"), rec.get("name"))
    mid = res.get("id") if res else (rec.get("resource_id") or rec.get("name") or "?")
    eff = res
    if res is not None and res.get("status") in ("out_of_stock", "unavailable"):
        sub = res.get("substitute")
        cand = match_res(idx, sub) if isinstance(sub, str) else None
        if cand is not None and cand.get("status") not in ("out_of_stock", "unavailable"):
            eff = cand
    target = norm_key(mid)
    qps = rec.get("qty_per_sample")
    fixed = rec.get("fixed_qty")
    if qps is None and fixed is None:
        ctx["cost_complete"] = False
        add_finding(ctx, "M4", "major", "unknown", cat,
                    "材料「%s」未给出数量（每样本或固定用量）。" % mid,
                    path + ".materials",
                    evidence=[ev_plan(plan, "materials")] + ev_sources(ctx["case"], [mid, rec.get("name") or ""]),
                    remediation="补充该材料的每样本用量或批次固定用量。")
    qps = qps if qps is not None else Fraction(0)
    fixed = fixed if fixed is not None else Fraction(0)
    out = {
        "id": mid, "name": rec.get("name") or (res.get("name") if res else mid),
        "contract_found": res is not None,
        "locator": res.get("locator") if res else path + ".materials",
        "qty_per_sample": r6(qps), "qty_per_sample_exact": exact(qps),
        "fixed_qty": r6(fixed), "fixed_qty_exact": exact(fixed),
    }
    if res is None:
        ctx["cost_complete"] = False
        add_finding(ctx, "M1", "major", "unknown", cat,
                    "材料「%s」不在资源契约中，价格与库存未核实。" % mid,
                    path + ".materials",
                    evidence=[ev_plan(plan, "materials")] + ev_sources(ctx["case"], [mid, rec.get("name") or ""]),
                    remediation="在资源契约中登记该材料或改用契约内材料。")
        out["cost"] = None
        out["cost_exact"] = None
        ctx["materials_out"][mid] = out
        return
    _mat_contract(ctx, rec, res, mid, target, out, fixed, qps, eff)
    _mat_procure_cost(ctx, rec, eff, mid, target, out, fixed, qps)
    _mat_extras(ctx, eff, mid)
    ctx["materials_out"][mid] = out


def _mat_extras(ctx, res, mid):
    cond = res.get("storage_condition")
    if cond:
        ctx["storage_reqs"].append((mid, cond, res))
    haz = res.get("hazard")
    if haz:
        ctx["hazard_items"].append({"id": mid, "hazard": haz, "locator": res.get("locator")})
        ctx["hazard_texts"].append(haz)


def _mat_contract(ctx, rec, res, mid, target, out, fixed, qps, eff=None):
    plan = ctx["plan"]
    n = ctx["n"]
    path = plan.get("path", "$")
    cat = "equipment_materials"
    eff = eff if eff is not None else res
    price = eff.get("price")
    plan_price = rec.get("price")
    out["price"] = r6(price)
    out["price_exact"] = exact(price)
    out["plan_price"] = r6(plan_price)
    out["status"] = res.get("status")
    if eff is not res:
        out["substitute"] = eff.get("id")
    if plan_price is not None and price is not None and plan_price != price:
        if eff is not res:
            ctx["assumptions"].append("材料 %s 改用替代料 %s，方案自报价 %s 与替代料价 %s 不一致，按替代料价复算" % (
                mid, eff.get("id"), exact(plan_price), exact(price)))
        else:
            add_finding(ctx, "M6", "major", "fail", cat,
                        "材料「%s」方案自报单价 %s 与契约单价 %s 冲突，按契约价复算。" % (
                            mid, exact(plan_price), exact(price)),
                        path + ".materials", evidence=[ev_resource(res)],
                        remediation="以契约单价为准修正方案成本估算。")
    if price is None:
        ctx["missing_price"] = True
        ctx["cost_complete"] = False
        add_finding(ctx, "M5", "major", "unknown", cat,
                    "材料「%s」缺单价，成本无法完整核算。" % mid,
                    path + ".materials", evidence=[ev_resource(eff)],
                    remediation="在资源契约中补充该材料单价。")
    stock = eff.get("stock")
    status = eff.get("status")
    if stock is None and status in ("needs_purchase", "outsourced"):
        stock = Fraction(0)
        ctx["assumptions"].append("材料 %s 状态为 %s 且未给库存，按库存 0 计" % (mid, status))
    required = None
    if n is not None:
        required = fixed + qps * n
    elif qps == 0:
        required = fixed
    over = required - stock if (required is not None and stock is not None) else None
    out["stock"] = r6(stock)
    out["stock_exact"] = exact(stock)
    out["required"] = r6(required)
    out["required_exact"] = exact(required)
    out["over"] = r6(over)
    out["over_exact"] = exact(over)
    orig_status = res.get("status")
    if orig_status in ("out_of_stock", "unavailable"):
        if eff is not res:
            add_finding(ctx, "M2", "major", "conditional", cat,
                        "材料「%s」状态为 %s，必须改用契约替代料「%s」（库存/价格/货期按替代料复算）。" % (
                            mid, orig_status, eff.get("id")),
                        path + ".materials", evidence=[ev_resource(res), ev_resource(eff)],
                        remediation="将材料替换为契约声明的替代料并核对库存与成本。", target=target)
        else:
            add_finding(ctx, "M2", "blocking", "fail", cat,
                        "材料「%s」状态为 %s（缺货/停用），且契约未声明可用替代料。" % (mid, orig_status),
                        path + ".materials", evidence=[ev_resource(res)],
                        remediation="更换可用材料或修改实验设计。", target=target)
    if stock is None:
        add_finding(ctx, "M8", "major", "unknown", cat,
                    "材料「%s」库存/可用状态未声明，无法核对。" % mid,
                    path + ".materials", evidence=[ev_resource(eff)],
                    remediation="在资源契约中补充 stock 与 status。")
    else:
        if over is not None and over > 0:
            add_finding(ctx, "M3", "blocking", "fail", cat,
                        "材料「%s」需求量 %s 超过现库存 %s（超额 %s）。" % (
                            mid, exact(required), exact(stock), exact(over)),
                        path + ".materials",
                        evidence=[ev_resource(eff)] + ev_sources(ctx["case"], [mid, rec.get("name") or "",
                                                                              eff.get("id") or ""]),
                        remediation="减少样本量/用量或采购补足库存。", target=target)
        if qps > 0:
            max_n_stock = floor_f((stock - fixed) / qps)
        elif fixed > stock:
            max_n_stock = -1
        else:
            max_n_stock = None
        out["max_n"] = max_n_stock
        if max_n_stock is not None:
            ctx["max_n_limits"]["stock:" + target] = max_n_stock


def _mat_procure_cost(ctx, rec, res, mid, target, out, fixed, qps):
    n = ctx["n"]
    stock = res.get("stock")
    status = res.get("status")
    price = res.get("price")
    required = None
    if n is not None:
        required = fixed + qps * n
    elif qps == 0:
        required = fixed
    proc_status = status in ("needs_purchase", "outsourced")
    proc_req = res.get("procurement_required") is True
    over_stock = required is not None and stock is not None and required > stock
    zero_need = stock == 0 and ((required is not None and required > 0) or (n is None and (qps > 0 or fixed > 0)))
    if proc_status or proc_req or over_stock or zero_need:
        lead = res.get("lead_time_days")
        if lead is None:
            lead = Fraction(0)
            ctx["assumptions"].append("材料 %s 需采购但未声明货期，按 0 天计" % mid)
        ctx["procurement"].append((mid, lead))
    if price is not None:
        ctx["mat_cost_fixed"] += fixed * price
        ctx["mat_cost_var"] += qps * price
        mat_cost = (fixed + qps * n) * price if n is not None else None
        out["cost"] = r6(mat_cost)
        out["cost_exact"] = exact(mat_cost)
    else:
        out["cost"] = None
        out["cost_exact"] = None


def _param_equipment(ctx, prm):
    plan = ctx["plan"]
    idx = ctx["idx"]
    ref = prm.get("equipment")
    if ref:
        cres = match_res(idx, ref)
        if cres is not None and cres.get("range") is not None:
            return (cres.get("id"), cres["range"][0], cres["range"][1], cres.get("range_unit"), cres, None)
        for e in plan.get("equipment") or []:
            if norm_key(e.get("id")) == norm_key(ref) or norm_key(e.get("name")) == norm_key(ref):
                if e.get("range"):
                    return (e.get("id"), e["range"][0], e["range"][1], e.get("range_unit"), None, e)
        if cres is not None:
            return (cres.get("id"), None, None, cres.get("range_unit"), cres, None)
        return (str(ref), None, None, None, None, None)
    unit = prm.get("unit")
    if not unit:
        return None
    u = norm_unit(unit)
    for e in plan.get("equipment") or []:
        if e.get("range") and norm_unit(e.get("range_unit") or "") == u:
            return (e.get("id") or e.get("name"), e["range"][0], e["range"][1], e.get("range_unit"), None, e)
    hits = []
    for res in (ctx["case"].get("contract") or {}).get("resources") or []:
        if res.get("kind") == "equipment" and res.get("range") and norm_unit(res.get("range_unit") or "") == u:
            hits.append(res)
    if len(hits) == 1:
        r = hits[0]
        return (r.get("id"), r["range"][0], r["range"][1], r.get("range_unit"), r, None)
    return None


def _tok_match(a, b):
    ta = [x for x in norm_key(a).split("_") if x]
    tb = [x for x in norm_key(b).split("_") if x]
    if not ta or not tb:
        return False
    sa, sb = set(ta), set(tb)
    return sa <= sb or sb <= sa


def _param_in_domain(pval, raw, dom, punit=None):
    nums = [v.get("num") for v in dom.get("values") or [] if v.get("num") is not None]
    if pval is not None and nums:
        if pval in nums:
            return True
        du = norm_unit(dom.get("unit") or "")
        pu = norm_unit(punit or "")
        if du and pu and pu != du:
            fa = UNIT_FACTORS.get(pu)
            fb = UNIT_FACTORS.get(du)
            if fa and fb and fa[0] == fb[0]:
                base = pval * fa[1]
                return any(base == n * fb[1] for n in nums)
        return False
    raws = [norm_text(v.get("raw")) for v in dom.get("values") or []]
    rt = norm_text(raw)
    return bool(rt) and rt in raws


def _eval_parameters(ctx):
    plan = ctx["plan"]
    case = ctx["case"]
    domains = ctx["domains"]
    path = plan.get("path", "$")
    cat = "parameter_range"
    params = plan.get("parameters") or []
    if not params:
        add_finding(ctx, "P0", "major", "fail", cat, "方案未列出任何关键参数。",
                    path + ".parameters", evidence=[ev_plan(plan, "parameters")],
                    remediation="列出关键参数取值、单位、依据及所属设备。")
        return
    missing_basis = []
    missing_unit = []
    no_domain = []
    for prm in params:
        name = prm.get("name") or "?"
        nk = norm_key(name)
        pval = prm.get("value")
        raw = prm.get("raw")
        unit = prm.get("unit")
        basis = prm.get("basis")
        dom = domains.get(nk)
        if dom is None:
            hits = [d for k, d in domains.items() if _tok_match(k, nk)]
            if len(hits) == 1:
                dom = hits[0]
        base_ev = [ev_plan(plan, "parameters")]
        if not unit:
            missing_unit.append(name)
        if not basis:
            missing_basis.append(name)
        if pval is None and not str(raw or "").strip():
            add_finding(ctx, "P3", "major", "unknown", cat,
                        "参数「%s」缺少数值或枚举取值。" % name,
                        path + ".parameters", evidence=base_ev,
                        remediation="补充该参数的具体取值与来源。", target=nk)
        elif dom is not None:
            if not _param_in_domain(pval, raw, dom, unit):
                add_finding(ctx, "P1", "blocking", "fail", cat,
                            "参数「%s」=%s 不在有限参数域 %s 内。" % (name, raw, dom.get("raw_values")),
                            path + ".parameters",
                            evidence=base_ev + [ev_domain(case, dom)] + ev_sources(case, [name, str(raw)]),
                            remediation="按有限参数域取值或说明偏离依据并更新契约。", target=nk)
        else:
            no_domain.append(name)
            if pval is None:
                add_finding(ctx, "P3", "major", "unknown", cat,
                            "参数「%s」取值非数值且输入未声明有限域。" % name,
                            path + ".parameters", evidence=base_ev,
                            remediation="给出数值取值或声明允许的枚举域。", target=nk)
        if pval is None or dom is not None and False:
            pass
        eqinfo = _param_equipment(ctx, prm)
        if eqinfo is not None and pval is not None:
            eqid, lo, hi, rng_unit, res, entry = eqinfo
            if lo is not None and hi is not None:
                p_unit = norm_unit(unit)
                r_unit = norm_unit(rng_unit)
                if p_unit and r_unit and p_unit != r_unit:
                    add_finding(ctx, "P7", "major", "fail", cat,
                                "参数「%s」单位 %s 与设备「%s」量程单位 %s 不一致，无法直接比较。" % (
                                    name, unit, eqid, rng_unit),
                                path + ".parameters",
                                evidence=base_ev + ([ev_resource(res)] if res else [ev_plan(plan, "equipment")]),
                                remediation="统一单位或在方案中给出显式换算关系。", target=nk)
                elif pval < lo or pval > hi:
                    ev = base_ev + ([ev_resource(res)] if res else [ev_plan(plan, "equipment")])
                    ev += ev_sources(case, [eqid, name])
                    add_finding(ctx, "P2", "blocking", "fail", cat,
                                "参数「%s」=%s 超出设备「%s」量程 [%s, %s] %s。" % (
                                    name, exact(pval), eqid, exact(lo), exact(hi), rng_unit or ""),
                                path + ".parameters", evidence=ev,
                                remediation="将参数调整到设备量程内或改用满足量程的设备。", target=nk)
    if no_domain:
        add_finding(ctx, "P6", "minor", "fail", cat,
                    "输入未声明有限参数域，仅做量程检查：%s" % ", ".join(no_domain),
                    path + ".parameters", evidence=[ev_plan(plan, "parameters")],
                    remediation="在输入中补充 parameter_domains 以核对取值合规性。")
    if missing_unit:
        add_finding(ctx, "P4", "minor", "fail", cat,
                    "参数缺单位：%s" % ", ".join(missing_unit),
                    path + ".parameters", evidence=[ev_plan(plan, "parameters")],
                    remediation="为参数补充单位。")
    if missing_basis:
        add_finding(ctx, "P5", "minor", "fail", cat,
                    "参数缺依据/来源（basis）：%s" % ", ".join(missing_basis),
                    path + ".parameters",
                    evidence=[ev_plan(plan, "parameters")] + ev_sources(case, missing_basis),
                    remediation="为参数取值补充文献、预实验或契约依据。")


def _eval_risks(ctx):
    plan = ctx["plan"]
    path = plan.get("path", "$")
    cat = "risks_exceptions"
    risks = plan.get("risks") or []
    if not risks:
        add_finding(ctx, "K0", "major", "fail", cat, "方案未列出任何风险或异常条目。",
                    path + ".risks", evidence=[ev_plan(plan, "risks")],
                    remediation="补充风险登记表，逐条写明失效模式、检测判据、处置与止损点。")
        return
    concrete = []
    for i, r in enumerate(risks):
        rid = "R%d" % (i + 1)
        if is_generic_risk(r.get("mode") or ""):
            continue
        concrete.append((rid, r))
    if not concrete:
        add_finding(ctx, "K5", "major", "fail", cat,
                    "仅含泛化风险条目（如“注意安全”），无具体失效模式。",
                    path + ".risks", evidence=[ev_plan(plan, "risks")],
                    remediation="将泛化提醒改写为具体失效模式、检测判据、处置与止损点。")
        return
    cats = set()
    for rid, r in concrete:
        ev = [ev_plan(plan, "risks")] + ev_sources(ctx["case"], [r.get("mode") or ""])
        if not r.get("criterion"):
            add_finding(ctx, "K1", "major", "fail", cat,
                        "具体风险「%s」缺检测判据/信号。" % (r.get("mode") or rid),
                        path + ".risks", evidence=ev, target=rid,
                        remediation="为该风险补充可观测的触发判据或监测信号。")
        if not r.get("action"):
            add_finding(ctx, "K2", "major", "fail", cat,
                        "具体风险「%s」缺处置/替代路径。" % (r.get("mode") or rid),
                        path + ".risks", evidence=ev, target=rid,
                        remediation="为该风险补充缓解措施或替代实验路径。")
        if not r.get("stop_loss"):
            add_finding(ctx, "K3", "minor", "fail", cat,
                        "具体风险「%s」缺止损点/升级节点。" % (r.get("mode") or rid),
                        path + ".risks", evidence=ev, target=rid,
                        remediation="为该风险补充止损阈值或升级决策节点。")
        blob = " ".join(str(r.get(k) or "") for k in ("mode", "criterion", "action", "stop_loss", "note"))
        cats |= risk_categories(blob)
    if len(cats) < 3:
        add_finding(ctx, "K4", "minor", "fail", cat,
                    "具体风险覆盖的常见失败类别少于 3 类（仅覆盖 %d 类：%s）。" % (
                        len(cats), ", ".join(sorted(cats)) or "无"),
                    path + ".risks", evidence=[ev_plan(plan, "risks")],
                    remediation="补充污染/质控、设备故障/排期、材料批次、样本损失、参数越界、超时等常见类别。")


def _step_times(plan):
    steps = plan.get("steps") or []
    missing = 0
    groups = {}
    for i, s in enumerate(steps):
        d = s.get("duration_min")
        ps = s.get("per_sample_min")
        wd = s.get("wait_days") or Fraction(0)
        wm = s.get("wait_min") or Fraction(0)
        wait = wd + wm / 1440
        if d is None and ps is None and wait == 0:
            missing += 1
            continue
        g = s.get("parallel_group") or "__solo_%d" % i
        cur = groups.setdefault(g, {"fixed": Fraction(0), "var": Fraction(0), "wait": Fraction(0)})
        cur["fixed"] = max(cur["fixed"], d or Fraction(0))
        cur["var"] = max(cur["var"], ps or Fraction(0))
        cur["wait"] = max(cur["wait"], wait)
    t_fix = sum((g["fixed"] for g in groups.values()), Fraction(0))
    t_var = sum((g["var"] for g in groups.values()), Fraction(0))
    wait = sum((g["wait"] for g in groups.values()), Fraction(0))
    return {"steps": len(steps), "missing": missing, "complete": bool(steps) and missing == 0,
            "fixed_min": t_fix, "var_min": t_var, "wait_days": wait}


def _order_day(ctx):
    plan = ctx["plan"]
    contract = ctx["contract"]
    if plan.get("order_day") is not None:
        return plan["order_day"]
    if contract.get("order_day") is not None:
        return contract["order_day"]
    ctx["assumptions"].append("方案与契约均未给下单日 order_day，按第 0 天计")
    return Fraction(0)


def _eval_approvals(ctx):
    plan = ctx["plan"]
    case = ctx["case"]
    path = plan.get("path", "$")
    cat = "ethics_safety"
    contract = ctx["contract"]
    st = _step_times(plan)
    ctx["step_times"] = st
    order_day = _order_day(ctx)
    ctx["order_day"] = order_day
    blob = " ".join([plan.get("text") or ""] + (ctx.get("hazard_texts") or []))
    triggers = sorted(set(detect_triggers(blob)))
    ctx["triggers"] = triggers
    approvals = case.get("approvals") or []
    pending = []
    denied = []
    missing_trig = []
    required_ids = []
    if triggers:
        for trig in triggers:
            matched = [a for a in approvals if approval_matches(a, trig)]
            if not matched:
                missing_trig.append(trig)
                continue
            for a in matched:
                if a["id"] not in required_ids:
                    required_ids.append(a["id"])
                s = a.get("status") or "unknown"
                if s in ("denied", "expired"):
                    if a not in denied:
                        denied.append(a)
                elif s in ("approved", "not_required"):
                    pass
                else:
                    if a not in pending:
                        pending.append(a)
    used_ids = set()
    for m in plan.get("materials") or []:
        for k in (m.get("resource_id"), m.get("name"), m.get("substitute")):
            if k:
                used_ids.add(norm_key(k))
        res = match_res(ctx["idx"], m.get("resource_id"), m.get("name"), m.get("substitute"))
        if res is not None:
            used_ids.add(norm_key(res.get("id")))
            if res.get("name"):
                used_ids.add(norm_key(res.get("name")))
    for e in plan.get("equipment") or []:
        for k in (e.get("id"), e.get("name")):
            if k:
                used_ids.add(norm_key(k))
        eres = match_res(ctx["idx"], e.get("id"), e.get("name"))
        if eres is not None:
            used_ids.add(norm_key(eres.get("id")))
            if eres.get("name"):
                used_ids.add(norm_key(eres.get("name")))
    used_ids.discard("")
    explicit_ids = sorted({norm_key(x) for x in (plan.get("required_approvals") or []) if str(x).strip()})
    direct = []
    for a in approvals:
        rf = [norm_key(x) for x in (a.get("required_for") or []) if str(x).strip()]
        hit = any(t in used_ids for t in rf)
        if not hit and explicit_ids:
            hit = (norm_key(a.get("id")) in explicit_ids or norm_key(a.get("type")) in explicit_ids
                   or norm_key(a.get("name")) in explicit_ids)
        if hit:
            direct.append(a)
    missing_explicit = []
    if explicit_ids:
        known = set()
        for a in approvals:
            for k in ("id", "type", "name"):
                if a.get(k):
                    known.add(norm_key(a.get(k)))
        for x in explicit_ids:
            if x not in known:
                missing_explicit.append("approval:%s" % x)
    for a in direct:
        if a["id"] not in required_ids:
            required_ids.append(a["id"])
        st_a = a.get("status") or "unknown"
        if st_a in ("denied", "expired"):
            if a not in denied:
                denied.append(a)
        elif st_a in ("approved", "not_required"):
            pass
        else:
            if a not in pending:
                pending.append(a)
    for x in missing_explicit:
        if x not in missing_trig:
            missing_trig.append(x)
    ctx["required_approval_ids"] = required_ids
    ctx["pending_approvals"] = pending
    ctx["denied_approvals"] = denied
    ctx["missing_triggers"] = missing_trig
    approval_lead = Fraction(0)
    for a in pending:
        ld = a.get("lead_days")
        if ld is None:
            ctx["assumptions"].append("审批 %s 未声明周期 lead_days，按 0 天计" % a["id"])
            ld = Fraction(0)
        if ld > approval_lead:
            approval_lead = ld
    ctx["approval_lead_days"] = approval_lead
    ctx["approval_ready"] = order_day + approval_lead if pending else Fraction(0)
    if denied:
        parts = ["%s(%s, 状态 %s)" % (a["id"], a.get("name") or "", a.get("status")) for a in denied]
        ev = [{"type": "approval", "ref": a["id"], "locator": a.get("locator"),
               "quote": "%s status=%s" % (a.get("name") or a["id"], a.get("status"))} for a in denied]
        add_finding(ctx, "A1", "blocking", "fail", cat,
                    "所需审批被拒、撤销或已过期：%s" % "；".join(parts),
                    path + ".materials", evidence=ev,
                    remediation="重新申请审批或改用无需该审批的实验设计。")
    deadline = contract.get("deadline_days")
    n = ctx["n"]
    hpd = ctx["hpd"]
    latest = None
    if deadline is not None and st["complete"] and n is not None:
        active_h = (st["fixed_min"] + st["var_min"] * n) / 60
        active_days = ceil_f(active_h / hpd)
        latest = deadline - st["wait_days"] - active_days - approval_lead
    ctx["latest_submit_day"] = latest
    ctx["latest_submit_day_exact"] = exact(latest)
    if (triggers or direct or missing_explicit) and (pending or missing_trig):
        parts = []
        for a in pending:
            ld = a.get("lead_days")
            parts.append("%s（%s，状态 %s，周期 %s 天）" % (
                a["id"], a.get("name") or "", a.get("status") or "unknown",
                exact(ld) if ld is not None else "?"))
        for trig in missing_trig:
            parts.append("待确认项 %s 未提供匹配审批条目" % trig)
        if triggers:
            msg = "检出安全/伦理触发项 %s；需确认审批：%s" % (", ".join(triggers), "；".join(parts))
        else:
            msg = "方案直接要求审批；需确认审批：%s" % "；".join(parts)
        if latest is not None:
            if latest >= 0:
                msg += "；最晚提交日=第 %s 天（相对项目第 0 天）" % exact(latest)
            else:
                msg += "；按当前截止日已无可行提交日（最晚提交日=第 %s 天）" % exact(latest)
        ev = []
        for it in ctx.get("hazard_items") or []:
            res = match_res(ctx["idx"], it["id"])
            if res is not None:
                ev.append(ev_resource(res))
        for a in pending:
            ev.append({"type": "approval", "ref": a["id"], "locator": a.get("locator"),
                       "quote": "%s status=%s lead_days=%s" % (a.get("name") or a["id"], a.get("status"), exact(a.get("lead_days")))})
        src_kws = []
        for t, kws in TRIGGER_RULES:
            if t in triggers:
                src_kws.extend(kws)
        ev += ev_sources(case, src_kws)
        add_finding(ctx, "A0", "major", "conditional", cat, msg,
                    path + ".materials", evidence=ev,
                    remediation="在方案排期中预留审批周期并于最晚提交日前提交，获批后再开工。")
    if ctx.get("hazard_items"):
        ptxt = norm_text(plan.get("text") or "")
        if not any(k in ptxt for k in PROTECTIVE_KEYWORDS):
            ids = ", ".join(it["id"] for it in ctx["hazard_items"])
            ev = []
            for it in ctx["hazard_items"]:
                res = match_res(ctx["idx"], it["id"])
                if res is not None:
                    ev.append(ev_resource(res))
            add_finding(ctx, "A3", "major", "fail", cat,
                        "检出危险材料 %s 但方案未声明工程防护/PPE（通风橱、生物安全柜、护目镜、手套等）。" % ids,
                        path + ".steps", evidence=ev,
                        remediation="在步骤与设备中写明通风橱/工程防护与个人防护装备（PPE）。")
    if not triggers:
        ctx["safety_no_trigger"] = True


def _eval_time_cost(ctx):
    plan = ctx["plan"]
    st = ctx.get("step_times") or _step_times(plan)
    ctx["step_times"] = st
    n = ctx["n"]
    c_fix = ctx.get("eq_cost_fixed", Fraction(0)) + ctx.get("mat_cost_fixed", Fraction(0))
    c_var = ctx.get("eq_cost_var", Fraction(0)) + ctx.get("mat_cost_var", Fraction(0))
    cost_complete = bool(ctx.get("cost_complete", True)) and n is not None
    cost_total = (c_fix + c_var * n) if cost_complete else None
    ctx["c_fix"] = c_fix
    ctx["c_var"] = c_var
    ctx["cost_total"] = cost_total
    ctx["cost_complete_flag"] = cost_complete
    time_complete = bool(st["complete"])
    t_fix = st["fixed_min"]
    t_var = st["var_min"]
    active = (t_fix + t_var * n) / 60 if (time_complete and n is not None) else None
    ctx["time_complete"] = time_complete
    ctx["t_fix"] = t_fix
    ctx["t_var"] = t_var
    ctx["active_hours"] = active
    _tc_basic(ctx)
    _tc_calendar(ctx, st, active)
    _tc_claims(ctx)
    _tc_finalize(ctx, st, active, c_fix, c_var, cost_total)


def _tc_basic(ctx):
    plan = ctx["plan"]
    contract = ctx["contract"]
    case = ctx["case"]
    domains = ctx["domains"]
    path = plan.get("path", "$")
    cat = "time_cost"
    n = ctx["n"]
    if n is None:
        add_finding(ctx, "T0", "major", "unknown", cat,
                    "方案缺样本量 n，无法核算变量成本、工时、库存与样本量约束。",
                    path + ".sample_size", evidence=[ev_plan(plan, "sample_size")],
                    remediation="补充样本量 sample_size 及其依据。")
    if not ctx.get("time_complete"):
        st = ctx.get("step_times") or {}
        add_finding(ctx, "T1", "major", "unknown", cat,
                    "缺步骤或步骤时长（步骤数 %s，缺时长步骤 %s），活跃工时无法完整计算。" % (
                        st.get("steps", 0), st.get("missing", 0)),
                    path + ".steps", evidence=[ev_plan(plan, "steps")],
                    remediation="为每个步骤补充 duration_min 或 per_sample_min。")
    active = ctx.get("active_hours")
    tcap = contract.get("time_cap_hours")
    if active is not None and tcap is not None and active > tcap:
        ev = [ev_plan(plan, "steps"), ev_contract(case, "time_locator")]
        ev += ev_sources(case, ["工时", "hours", "time_cap"])
        add_finding(ctx, "T2", "blocking", "fail", cat,
                    "活跃工时 %s h 超过 time_cap_hours %s h（超 %s h）。" % (
                        exact(active), exact(tcap), exact(active - tcap)),
                    path + ".steps", evidence=ev,
                    remediation="削减步骤/样本量或申请增加可用工时。")
    if ctx.get("missing_price"):
        add_finding(ctx, "T5", "major", "unknown", cat,
                    "存在缺失单价，成本无法完整核算。",
                    path + ".materials", evidence=[ev_plan(plan, "materials")],
                    remediation="补齐材料单价后重新核算总成本。")
    if n is not None:
        reasons = []
        min_s = contract.get("min_samples")
        if min_s is not None and n < min_s:
            reasons.append("低于 min_samples=%s" % exact(min_s))
        dom = None
        for k in ("sample_size", "n_samples", "samples"):
            if k in domains:
                dom = domains[k]
                break
        if dom is None:
            hits = [d for k, d in domains.items() if _tok_match(k, "sample_size")]
            if len(hits) == 1:
                dom = hits[0]
        if dom is not None and not _param_in_domain(n, str(n), dom, ""):
            reasons.append("不在 sample_size 有限域 %s 内" % (dom.get("raw_values"),))
        if reasons:
            ev = [ev_plan(plan, "sample_size")]
            if dom is not None:
                ev.append(ev_domain(case, dom))
            add_finding(ctx, "T6", "major", "fail", cat,
                        "样本量 n=%s %s。" % (exact(n), "，".join(reasons)),
                        path + ".sample_size", evidence=ev,
                        remediation="将样本量调整到有限参数域与最小样本量要求内。")
        av = contract.get("sample_availability")
        if av is not None and n > av:
            add_finding(ctx, "T7", "blocking", "fail", cat,
                        "样本量 n=%s 超过可用样本数 sample_availability=%s（超 %s）。" % (
                            exact(n), exact(av), exact(n - av)),
                        path + ".sample_size",
                        evidence=[ev_plan(plan, "sample_size")] + ev_sources(case, ["样本", "sample"]),
                        remediation="减少样本量或增加可用样本。")
    cost_total = ctx.get("cost_total")
    bcap = contract.get("budget_cap")
    if cost_total is not None and bcap is not None and cost_total > bcap:
        ev = [ev_plan(plan, "materials"), ev_contract(case, "budget_locator")]
        add_finding(ctx, "T4", "blocking", "fail", cat,
                    "复算总成本 %s %s 超过预算上限 %s %s（超 %s）。" % (
                        exact(cost_total), contract.get("currency") or "", exact(bcap),
                        contract.get("currency") or "", exact(cost_total - bcap)),
                    path + ".materials", evidence=ev,
                    remediation="降低成本（替换高价材料/减少样本量）或申请提高预算。")


def _tc_calendar(ctx, st, active):
    plan = ctx["plan"]
    contract = ctx["contract"]
    case = ctx["case"]
    path = plan.get("path", "$")
    hpd = ctx["hpd"]
    order_day = ctx.get("order_day", Fraction(0))
    proc = ctx.get("procurement") or []
    if proc:
        procurement_lead = max(lead for _, lead in proc)
        procurement_ready = order_day + procurement_lead
    else:
        procurement_lead = Fraction(0)
        procurement_ready = Fraction(0)
    approval_lead = ctx.get("approval_lead_days", Fraction(0))
    approval_ready = ctx.get("approval_ready", Fraction(0))
    plan_start = plan.get("start_day") if plan.get("start_day") is not None else Fraction(0)
    scheduled_start = max(plan_start, procurement_ready, approval_ready)
    wait_days = st["wait_days"]
    active_days = ceil_f(active / hpd) if active is not None else None
    finish = scheduled_start + wait_days + active_days if active_days is not None else None
    deadline = contract.get("deadline_days")
    slack = deadline - finish if (deadline is not None and finish is not None) else None
    ctx["procurement_lead"] = procurement_lead
    ctx["procurement_ready"] = procurement_ready
    ctx["plan_start"] = plan_start
    ctx["scheduled_start"] = scheduled_start
    ctx["wait_days"] = wait_days
    ctx["active_days"] = active_days
    ctx["finish_day"] = finish
    ctx["deadline_days"] = deadline
    ctx["slack_days"] = slack
    if finish is not None and deadline is not None and finish > deadline:
        add_finding(ctx, "T3", "blocking", "fail", "time_cost",
                    "日历排期完成日第 %s 天晚于 deadline_days=%s（超 %s 天；最早开工第 %s 天，等待 %s 天，活跃 %s 天）。" % (
                        exact(finish), exact(deadline), exact(finish - deadline),
                        exact(scheduled_start), exact(wait_days), active_days),
                    path + ".steps",
                    evidence=[ev_plan(plan, "steps"), ev_contract(case, "deadline_locator")] + ev_sources(case, ["截止", "deadline", "排期"]),
                    remediation="压缩等待/活跃天数、提前下单或申请延长截止日。")
    if proc and procurement_ready > plan_start and procurement_ready > approval_ready:
        binding = [mid for mid, lead in proc if lead == procurement_lead]
        ev = []
        for mid in binding:
            res = match_res(ctx["idx"], mid)
            if res is not None:
                ev.append(ev_resource(res))
        ev += ev_sources(case, binding)
        late = finish is not None and deadline is not None and finish > deadline
        msg = "采购货期 %s 天使最早开工推迟到第 %s 天（晚于计划开工第 %s 天且晚于审批就绪第 %s 天），涉及材料 %s" % (
            exact(procurement_lead), exact(procurement_ready), exact(plan_start),
            exact(approval_ready), ", ".join(binding))
        if late:
            add_finding(ctx, "M7", "blocking", "fail", "equipment_materials",
                        msg + "，并导致完成日第 %s 天晚于截止第 %s 天（超 %s 天）。" % (
                            exact(finish), exact(deadline), exact(finish - deadline)),
                        path + ".materials", evidence=ev,
                        remediation="提前采购下单、改用有现货材料或延长截止日。")
        else:
            add_finding(ctx, "M7", "major", "conditional", "equipment_materials",
                        msg + "，但当前仍可在截止日前完成（完成日第 %s 天，截止第 %s 天）。" % (
                            exact(finish) if finish is not None else "未定",
                            exact(deadline) if deadline is not None else "未定"),
                        path + ".materials", evidence=ev,
                        remediation="提前下单采购以保留排期余量。")
    if ctx.get("pending_approvals") and approval_ready > max(plan_start, procurement_ready) and finish is not None and deadline is not None and finish > deadline:
        ids = ", ".join(a["id"] for a in ctx["pending_approvals"])
        ev = [{"type": "approval", "ref": a["id"], "locator": a.get("locator"),
               "quote": "%s status=%s lead_days=%s" % (a.get("name") or a["id"], a.get("status"), exact(a.get("lead_days")))} for a in ctx["pending_approvals"]]
        add_finding(ctx, "A2", "blocking", "fail", "ethics_safety",
                    "审批周期 %s 天使最早开工推迟到第 %s 天（绑定延迟），完成日第 %s 天晚于截止第 %s 天（超 %s 天）；涉及审批 %s。" % (
                        exact(approval_lead), exact(approval_ready), exact(finish), exact(deadline),
                        exact(finish - deadline), ids),
                    path + ".materials", evidence=ev,
                    remediation="立即提交审批或改用无需该审批的设计并重排周期。")


def _tc_claims(ctx):
    plan = ctx["plan"]
    case = ctx["case"]
    path = plan.get("path", "$")
    cat = "time_cost"
    claims = plan.get("claims") or {}
    cost_total = ctx.get("cost_total")
    active = ctx.get("active_hours")
    finish = ctx.get("finish_day")
    cc = claims.get("estimated_cost")
    if cc is not None and cost_total is not None:
        tol = max(Fraction(1, 200), abs(cost_total) / 1000)
        if abs(cc - cost_total) > tol:
            add_finding(ctx, "T10", "major", "fail", cat,
                        "方案自报成本 %s 与按契约复算总成本 %s 不一致（差 %s）。" % (
                            exact(cc), exact(cost_total), exact(cc - cost_total)),
                        path + ".claims", evidence=[ev_plan(plan, "claims")] + ev_sources(case, ["成本", "budget", "cost"]),
                        remediation="以契约价格与用量重新核算并修正方案自报成本。")
    ch = claims.get("estimated_hours")
    if ch is not None and active is not None:
        tol = max(Fraction(1, 200), abs(active) / 1000)
        if abs(ch - active) > tol:
            add_finding(ctx, "T12", "major", "fail", cat,
                        "方案自报工时 %s h 与复算活跃工时 %s h 不一致（差 %s h）。" % (
                            exact(ch), exact(active), exact(ch - active)),
                        path + ".claims", evidence=[ev_plan(plan, "claims")] + ev_sources(case, ["工时", "hours"]),
                        remediation="按步骤时长与样本量重新核算活跃工时。")
    cd = claims.get("estimated_days")
    if cd is not None and finish is not None and cd != finish:
        add_finding(ctx, "T11", "major", "fail", cat,
                    "方案自报日历天数 %s 与复算完成日 %s 不一致（差 %s 天）。" % (
                        exact(cd), exact(finish), exact(finish - cd)),
                    path + ".claims", evidence=[ev_plan(plan, "claims")] + ev_sources(case, ["排期", "日历", "days", "日程"]),
                    remediation="按采购货期、审批周期、等待与活跃天数重算日历排期。")


def _tc_finalize(ctx, st, active, c_fix, c_var, cost_total):
    contract = ctx["contract"]
    n = ctx["n"]
    hpd = ctx["hpd"]
    bcap = contract.get("budget_cap")
    tcap = contract.get("time_cap_hours")
    av = contract.get("sample_availability")
    t_fix = ctx["t_fix"]
    t_var = ctx["t_var"]
    limits = dict(ctx.get("max_n_limits") or {})
    if bcap is not None and ctx.get("cost_complete", True):
        if c_var > 0:
            limits["budget"] = floor_f((bcap - c_fix) / c_var)
        elif c_fix > bcap:
            limits["budget"] = -1
    if tcap is not None and ctx.get("time_complete"):
        if t_var > 0:
            limits["time_cap"] = floor_f((tcap * 60 - t_fix) / t_var)
        elif t_fix / 60 > tcap:
            limits["time_cap"] = -1
    if av is not None:
        limits["sample_availability"] = floor_f(av)
    norm_limits = {}
    for k, v in limits.items():
        if v is None:
            continue
        iv = int(v)
        norm_limits[k] = -1 if iv < 0 else iv
    if norm_limits:
        max_n = min(norm_limits.values())
        binding = sorted([k for k, v in norm_limits.items() if v == max_n])
    else:
        max_n = None
        binding = []
    ctx["max_n"] = max_n
    ctx["binding"] = binding
    ctx["max_n_limits"] = norm_limits
    order_day = ctx.get("order_day", Fraction(0))
    proc_lead = ctx.get("procurement_lead", Fraction(0))
    proc_ready = ctx.get("procurement_ready", Fraction(0))
    app_lead = ctx.get("approval_lead_days", Fraction(0))
    app_ready = ctx.get("approval_ready", Fraction(0))
    plan_start = ctx.get("plan_start", Fraction(0))
    sched = ctx.get("scheduled_start", Fraction(0))
    wait_days = ctx.get("wait_days", Fraction(0))
    active_days = ctx.get("active_days")
    finish = ctx.get("finish_day")
    deadline = ctx.get("deadline_days")
    slack = ctx.get("slack_days")
    calendar = {
        "order_day": r6(order_day), "order_day_exact": exact(order_day),
        "procurement_lead_days": r6(proc_lead), "procurement_lead_days_exact": exact(proc_lead),
        "procurement_ready": r6(proc_ready), "procurement_ready_exact": exact(proc_ready),
        "approval_lead_days": r6(app_lead), "approval_lead_days_exact": exact(app_lead),
        "approval_ready": r6(app_ready), "approval_ready_exact": exact(app_ready),
        "plan_start": r6(plan_start), "plan_start_exact": exact(plan_start),
        "scheduled_start": r6(sched), "scheduled_start_exact": exact(sched),
        "wait_days": r6(wait_days), "wait_days_exact": exact(wait_days),
        "active_days": active_days,
        "hours_per_day": r6(hpd), "hours_per_day_exact": exact(hpd),
        "finish_day": r6(finish), "finish_day_exact": exact(finish),
        "deadline_days": r6(deadline), "deadline_days_exact": exact(deadline),
        "slack_days": r6(slack), "slack_days_exact": exact(slack),
    }
    arith = ctx["arith"]
    arith.update({
        "sample_size": r6(n), "sample_size_exact": exact(n),
        "currency": contract.get("currency"),
        "budget_cap": r6(bcap), "budget_cap_exact": exact(bcap),
        "time_cap_hours": r6(tcap), "time_cap_hours_exact": exact(tcap),
        "cost_fixed": r6(c_fix), "cost_fixed_exact": exact(c_fix),
        "cost_variable_per_sample": r6(c_var), "cost_variable_per_sample_exact": exact(c_var),
        "cost_total": r6(cost_total), "cost_total_exact": exact(cost_total),
        "cost_complete": bool(ctx.get("cost_complete_flag")),
        "cost_utilization": r6(cost_total / bcap) if (cost_total is not None and bcap) else None,
        "cost_utilization_exact": exact(cost_total / bcap) if (cost_total is not None and bcap) else None,
        "time_fixed_min": r6(t_fix), "time_fixed_min_exact": exact(t_fix),
        "time_variable_min_per_sample": r6(t_var), "time_variable_min_per_sample_exact": exact(t_var),
        "time_active_hours": r6(active), "time_hours_exact": exact(active),
        "time_complete": bool(ctx.get("time_complete")),
        "time_utilization": r6(active / tcap) if (active is not None and tcap) else None,
        "time_utilization_exact": exact(active / tcap) if (active is not None and tcap) else None,
        "max_n": max_n, "binding": binding, "max_n_limits": norm_limits,
        "min_samples": r6(contract.get("min_samples")), "min_samples_exact": exact(contract.get("min_samples")),
        "sample_availability": r6(av), "sample_availability_exact": exact(av),
        "finish_day": calendar["finish_day"], "finish_day_exact": calendar["finish_day_exact"],
        "deadline_days": calendar["deadline_days"], "deadline_days_exact": calendar["deadline_days_exact"],
        "slack_days": calendar["slack_days"], "slack_days_exact": calendar["slack_days_exact"],
        "scheduled_start": calendar["scheduled_start"], "scheduled_start_exact": calendar["scheduled_start_exact"],
        "calendar": calendar,
    })


def _cat_status(items):
    if any(f["severity"] == "blocking" and f["decision"] == "fail" for f in items):
        return "fail"
    if any(f["severity"] in ("major", "blocking") and f["decision"] == "unknown" for f in items):
        return "unknown"
    if any(f["decision"] == "conditional" or (f["severity"] == "major" and f["decision"] == "fail") for f in items):
        return "conditional"
    return "pass"


def _verdict(findings):
    if any(f["severity"] == "blocking" and f["decision"] == "fail" for f in findings):
        return "infeasible"
    if any(f["severity"] in ("major", "blocking") and f["decision"] == "unknown" for f in findings):
        return "insufficient_information"
    if any((f["severity"] == "major" and f["decision"] == "fail") or f["decision"] == "conditional" for f in findings):
        return "conditionally_feasible"
    return "feasible"


UNIT_FACTORS = {
    "s": ("time", Fraction(1)), "min": ("time", Fraction(60)), "h": ("time", Fraction(3600)),
    "day": ("time", Fraction(86400)),
    "ng": ("mass", Fraction(1, 1000000)), "ug": ("mass", Fraction(1, 1000)), "mg": ("mass", Fraction(1)),
    "g": ("mass", Fraction(1000)), "kg": ("mass", Fraction(1000000)),
    "ul": ("vol", Fraction(1)), "ml": ("vol", Fraction(1000)), "l": ("vol", Fraction(1000000)),
    "nm": ("len", Fraction(1, 1000)), "um": ("len", Fraction(1)), "mm": ("len", Fraction(1000)),
    "cm": ("len", Fraction(10000)), "m": ("len", Fraction(1000000)),
}


def _param_value_sig(prm):
    val = prm.get("value")
    if val is None:
        t = norm_text(prm.get("raw"))
        return ("text", t) if t else None
    return ("num", Fraction(val), norm_unit(prm.get("unit") or ""))


def _sigs_conflict(a, b):
    if a == b or a[0] != b[0]:
        return False
    if a[0] == "text":
        return True
    va, ua, vb, ub = a[1], a[2], b[1], b[2]
    if not ua or not ub or ua == ub:
        return va != vb
    fa, fb = UNIT_FACTORS.get(ua), UNIT_FACTORS.get(ub)
    if fa and fb and fa[0] == fb[0]:
        return va * fa[1] != vb * fb[1]
    return True


def _eval_consistency(ctx):
    plan = ctx["plan"]
    path = plan.get("path", "$")
    for c in plan.get("conflicts") or []:
        if c.get("kind") == "sample_size":
            add_finding(ctx, "X1", "major", "fail", "time_cost",
                        "方案自相矛盾：样本量出现冲突取值 %s（字段 %s），无法确定按哪个样本量核算。" % (
                            ", ".join(c.get("values") or []), ", ".join(c.get("locations") or [])),
                        path + ".sample_size", evidence=[ev_plan(plan, "sample_size")],
                        remediation="统一样本量取值并删除冲突声明。", target="sample_size")
    groups = {}
    order = []
    for prm in plan.get("parameters") or []:
        nk = norm_key(prm.get("name") or "")
        sig = _param_value_sig(prm)
        if not nk or sig is None:
            continue
        gkey = (nk, norm_text(prm.get("group") or ""))
        if gkey not in groups:
            groups[gkey] = {"name": prm.get("name"), "target": nk, "sigs": [], "texts": []}
            order.append(gkey)
        g = groups[gkey]
        if sig not in g["sigs"]:
            g["sigs"].append(sig)
        val = prm.get("value")
        txt = exact(val) if val is not None else str(prm.get("raw"))
        if prm.get("unit"):
            txt += " " + str(prm.get("unit"))
        if prm.get("group"):
            txt += " [%s]" % prm.get("group")
        if txt not in g["texts"]:
            g["texts"].append(txt)
    emitted = {f.get("key") for f in ctx["findings"] if f.get("code") == "X1"}
    for gkey in order:
        g = groups[gkey]
        sigs = g["sigs"]
        bad = any(_sigs_conflict(sigs[i], sigs[j]) for i in range(len(sigs)) for j in range(i + 1, len(sigs)))
        key = "X1:" + g["target"]
        if bad and key not in emitted:
            emitted.add(key)
            add_finding(ctx, "X1", "major", "fail", "parameter_range",
                        "方案自相矛盾：参数「%s」重复出现且取值冲突：%s。" % (g["name"], "；".join(g["texts"])),
                        path + ".parameters", evidence=[ev_plan(plan, "parameters")],
                        remediation="删除重复参数并统一取值与单位。", target=g["target"])


def _plan_confirmations(ctx):
    out = []
    triggers = ctx.get("triggers") or []
    if triggers:
        for t in triggers:
            out.append({"type": "safety_ethics", "ref": t,
                        "detail": "触发项 %s 需按组织方流程确认对应审批与防护。" % t})
    else:
        out.append({"type": "safety_ethics", "ref": None,
                    "detail": "关键词筛查未命中安全/伦理触发项，仍需人工确认适用范围。"})
    for a in ctx.get("pending_approvals") or []:
        out.append({"type": "approval", "ref": a["id"],
                    "detail": "审批 %s（%s）状态 %s，周期 %s 天；最晚提交日 %s。" % (
                        a["id"], a.get("name") or "", a.get("status"),
                        exact(a.get("lead_days")), ctx.get("latest_submit_day_exact") or "未定")})
    for a in ctx.get("denied_approvals") or []:
        out.append({"type": "approval", "ref": a["id"],
                    "detail": "审批 %s 状态 %s，不可开工。" % (a["id"], a.get("status"))})
    for eid, e in (ctx.get("arith", {}).get("equipment") or {}).items():
        if e.get("available_hours") is not None:
            out.append({"type": "equipment_availability", "ref": eid,
                        "detail": "请确认设备 %s 的可用机时（可用 %s h，已预订 %s h，方案占用 %s h）。" % (
                            eid, e.get("available_hours_exact"), e.get("booked_hours_exact"),
                            e.get("occupancy_hours_exact") if e.get("occupancy_hours_exact") is not None else "未知")})
    return out


def review_plan(plan, case, idx):
    contract = case.get("contract") or {}
    hpd = contract.get("hours_per_day")
    assumptions = []
    if hpd is None:
        hpd = Fraction(8)
        assumptions.append("契约未声明 hours_per_day，按每日 8 小时计")
    ctx = {
        "case": case, "plan": plan, "idx": idx, "contract": contract,
        "domains": case.get("domains") or {}, "n": plan.get("sample_size"), "hpd": hpd,
        "findings": [], "assumptions": assumptions, "max_n_limits": {},
        "cost_complete": True, "arith": {}, "hazard_texts": [], "hazard_items": [],
    }
    _eval_assumptions(ctx)
    _eval_controls(ctx)
    _eval_equipment(ctx)
    _eval_materials(ctx)
    _eval_parameters(ctx)
    _eval_consistency(ctx)
    _eval_risks(ctx)
    _eval_approvals(ctx)
    _eval_time_cost(ctx)
    approval_validity = []
    ap_by_id = {a.get("id"): a for a in (case.get("approvals") or [])}
    for aid in ctx.get("required_approval_ids") or []:
        a = ap_by_id.get(aid)
        if a and a.get("status") == "approved" and a.get("valid_days") is not None:
            fin = ctx.get("finish_day")
            if fin is not None and fin > a["valid_days"]:
                approval_validity.append((aid, "审批 %s 已批准但有效期 valid_days=%s 短于计划完成日 %s，需确认在有效期内完成实验。" % (
                    aid, exact(a["valid_days"]), exact(fin))))
    findings = sorted(ctx["findings"], key=lambda f: (
        CATEGORIES.index(f["category"]), f["code"], f.get("target") or ""))
    category_status = {}
    for cat in CATEGORIES:
        category_status[cat] = _cat_status([f for f in findings if f["category"] == cat])
    verdict = _verdict(findings)
    conditions = []
    blockers = []
    missing_info = []
    for f in findings:
        if f["severity"] == "blocking" and f["decision"] == "fail":
            blockers.append({"key": f["key"], "code": f["code"], "message": f["message"], "location": f["location"]})
        if f["decision"] == "unknown":
            missing_info.append({"key": f["key"], "code": f["code"], "message": f["message"], "location": f["location"]})
        if f["decision"] == "conditional" or (f["severity"] == "major" and f["decision"] == "fail"):
            cond = {"key": f["key"], "code": f["code"], "action": f["message"],
                    "remediation": f["remediation"], "location": f["location"]}
            if f["code"] == "A0":
                cond["deadline"] = ctx.get("latest_submit_day_exact")
            conditions.append(cond)
    confirmations = _plan_confirmations(ctx)
    uncertainty = []
    if ctx.get("safety_no_trigger"):
        uncertainty.append("安全/伦理触发项为关键词筛查结果，未检出时仍需人工确认适用范围。")
    if contract.get("budget_cap") is None:
        uncertainty.append("契约未声明 budget_cap，无法核验预算约束。")
    if contract.get("time_cap_hours") is None:
        uncertainty.append("契约未声明 time_cap_hours，无法核验工时约束。")
    if contract.get("deadline_days") is None:
        uncertainty.append("契约未声明 deadline_days，无法核验日历排期。")
    for aid, msg in approval_validity:
        uncertainty.append(msg)
        confirmations.append({"type": "approval_validity", "ref": aid, "detail": msg})
    evidence_refs = []
    seen = set()
    for f in findings:
        for e in f.get("evidence") or []:
            ref = (e.get("type"), e.get("ref"), e.get("locator"))
            if ref not in seen:
                seen.add(ref)
                evidence_refs.append({"type": ref[0], "ref": ref[1], "locator": ref[2]})
    return {
        "schema": "fr.plan.review.v1",
        "plan_id": plan.get("plan_id"), "version": plan.get("version"), "title": plan.get("title"),
        "path": plan.get("path"),
        "verdict": verdict,
        "category_status": category_status,
        "findings": findings,
        "arithmetic": ctx["arith"],
        "conditions": conditions,
        "blockers": blockers,
        "missing_info": missing_info,
        "confirmations": confirmations,
        "uncertainty": uncertainty,
        "evidence_refs": evidence_refs,
        "approval_triggers": ctx.get("triggers") or [],
        "required_approvals": ctx.get("required_approval_ids") or [],
        "pending_approvals": [a["id"] for a in (ctx.get("pending_approvals") or [])],
        "latest_submit_day": ctx.get("latest_submit_day_exact"),
        "assumptions": ctx["assumptions"],
    }


def _sev_count(r, sev):
    return sum(1 for f in r["findings"] if f["severity"] == sev)


def _exact_diff(aa, bb, key):
    x = aa.get(key + "_exact")
    y = bb.get(key + "_exact")
    if x is None or y is None:
        return None, None
    d = Fraction(y) - Fraction(x)
    return r6(d), exact(d)


def _delta(a, b):
    aa = a["arithmetic"]
    bb = b["arithmetic"]
    d = {}
    for name, key in (("cost_total", "cost_total"), ("time_hours", "time_hours"), ("finish_day", "finish_day")):
        v, e = _exact_diff(aa, bb, key)
        d[name] = v
        d[name + "_exact"] = e
    ma = aa.get("max_n")
    mb = bb.get("max_n")
    d["max_n"] = None if (ma is None or mb is None) else mb - ma
    for name in ("cost_utilization", "time_utilization"):
        x = aa.get(name + "_exact")
        y = bb.get(name + "_exact")
        if x is not None and y is not None:
            diff = Fraction(y) - Fraction(x)
            d[name] = r6(diff)
            d[name + "_exact"] = exact(diff)
        else:
            d[name] = None
            d[name + "_exact"] = None
    return d


def _version_comparison(reviews):
    order = [r["plan_id"] for r in reviews]
    pairs = []
    regressions = []
    for a, b in zip(reviews, reviews[1:]):
        ka = {f["key"] for f in a["findings"]}
        kb = {f["key"] for f in b["findings"]}
        ba = _sev_count(a, "blocking")
        bb = _sev_count(b, "blocking")
        reasons = []
        if bb > ba:
            reasons.append("阻塞项由 %d 增至 %d" % (ba, bb))
        if RANK.get(b["verdict"], 0) > RANK.get(a["verdict"], 0):
            reasons.append("结论由 %s 变差为 %s" % (a["verdict"], b["verdict"]))
        worse = bool(reasons)
        pairs.append({
            "from": a["plan_id"], "to": b["plan_id"],
            "resolved": sorted(ka - kb), "introduced": sorted(kb - ka), "persistent": sorted(ka & kb),
            "delta": _delta(a, b), "regression": worse, "regression_reasons": reasons,
        })
        if worse:
            regressions.append({"from": a["plan_id"], "to": b["plan_id"], "reasons": reasons})

    def rk(r):
        ar = r["arithmetic"]
        ct = ar.get("cost_total")
        return (RANK.get(r["verdict"], 9), _sev_count(r, "blocking"), _sev_count(r, "major"),
                (0, ct) if ct is not None else (1, 0.0), r["plan_id"])

    ranking = sorted(reviews, key=rk)
    selected = ranking[0]
    latest = reviews[-1]
    latest_is_best = (not regressions) and selected["plan_id"] == latest["plan_id"]
    if selected["plan_id"] == latest["plan_id"]:
        sel_reason = "推荐 %s（%s）：在结论等级、阻塞数、major 数与成本排序中居首，且为最新版本。" % (
            selected["plan_id"], selected["verdict"])
    else:
        sel_reason = "推荐 %s（%s），而非最新版本 %s（%s）：不默认最新版本最好，最新版本阻塞 %d 项%s。" % (
            selected["plan_id"], selected["verdict"], latest["plan_id"], latest["verdict"],
            _sev_count(latest, "blocking"), "且存在回退" if regressions else "")
    return {
        "order": order, "latest": latest["plan_id"], "pairs": pairs, "regressions": regressions,
        "arithmetic_delta": pairs[-1]["delta"] if pairs else {},
        "latest_is_best": latest_is_best, "ranking": [r["plan_id"] for r in ranking],
        "selected_version": selected["plan_id"], "selection_reason": sel_reason,
    }


def _feasibility_summary(r):
    ar = r["arithmetic"]
    return {
        "verdict": r["verdict"],
        "sample_size": ar.get("sample_size"),
        "cost_total": ar.get("cost_total"), "cost_total_exact": ar.get("cost_total_exact"),
        "budget_cap": ar.get("budget_cap"), "cost_utilization": ar.get("cost_utilization"),
        "time_active_hours": ar.get("time_active_hours"), "time_hours_exact": ar.get("time_hours_exact"),
        "time_cap_hours": ar.get("time_cap_hours"), "time_utilization": ar.get("time_utilization"),
        "finish_day": ar.get("finish_day"), "finish_day_exact": ar.get("finish_day_exact"),
        "deadline_days": ar.get("deadline_days"), "slack_days": ar.get("slack_days"),
        "slack_days_exact": ar.get("slack_days_exact"),
        "max_n": ar.get("max_n"), "binding": ar.get("binding"),
        "blockers": len(r["blockers"]), "conditions": len(r["conditions"]),
    }


def _resource_contract_public(case):
    c = case.get("contract") or {}
    res_pub = []
    for res in c.get("resources") or []:
        res_pub.append({
            "id": res.get("id"), "name": res.get("name"), "kind": res.get("kind"),
            "model": res.get("model"), "range": clean_json(res.get("range")),
            "range_unit": res.get("range_unit"),
            "price": r6(res.get("price")), "price_exact": exact(res.get("price")),
            "price_unit": res.get("price_unit"),
            "stock": r6(res.get("stock")), "stock_exact": exact(res.get("stock")),
            "status": res.get("status"),
            "available_hours": r6(res.get("available_hours")), "available_hours_exact": exact(res.get("available_hours")),
            "booked_hours": r6(res.get("booked_hours")), "booked_hours_exact": exact(res.get("booked_hours")),
            "bookings_hours": clean_json(res.get("bookings_hours")),
            "lead_time_days": r6(res.get("lead_time_days")), "lead_time_days_exact": exact(res.get("lead_time_days")),
            "hazard": res.get("hazard"), "control_role": res.get("control_role"),
            "control_purpose": res.get("control_purpose"),
            "storage_condition": res.get("storage_condition"), "substitute": res.get("substitute"),
            "procurement_required": res.get("procurement_required"),
            "locator": res.get("locator"), "note": res.get("note"),
        })
    return {
        "found": bool(c.get("found")), "currency": c.get("currency"),
        "budget_cap": r6(c.get("budget_cap")), "budget_cap_exact": exact(c.get("budget_cap")),
        "budget_locator": c.get("budget_locator"),
        "time_cap_hours": r6(c.get("time_cap_hours")), "time_cap_hours_exact": exact(c.get("time_cap_hours")),
        "time_locator": c.get("time_locator"),
        "deadline_days": r6(c.get("deadline_days")), "deadline_days_exact": exact(c.get("deadline_days")),
        "deadline_locator": c.get("deadline_locator"),
        "min_samples": r6(c.get("min_samples")), "min_samples_exact": exact(c.get("min_samples")),
        "sample_availability": r6(c.get("sample_availability")),
        "sample_availability_exact": exact(c.get("sample_availability")),
        "start_date": c.get("start_date"), "deadline_date": c.get("deadline_date"),
        "order_day": r6(c.get("order_day")), "hours_per_day": r6(c.get("hours_per_day")),
        "note": c.get("note"), "duplicate_conflicts": case.get("contract_conflicts") or [],
        "resources": res_pub,
    }


def _collect_aggregates(case, reviews, status, vc):
    agg = {"findings": [], "blockers": [], "conditions": [], "missing_info": [], "risks": []}
    conf = []
    conf_seen = set()
    unc = []
    unc_seen = set()
    assumptions = []

    def add_unc(u):
        if u and u not in unc_seen:
            unc_seen.add(u)
            unc.append(u)

    for a in case.get("assumptions") or []:
        if a and a not in assumptions:
            assumptions.append(a)
    for r in reviews:
        pid = r["plan_id"]
        for f in r["findings"]:
            fc = dict(f)
            fc["plan_id"] = pid
            agg["findings"].append(fc)
            if f["category"] == "risks_exceptions":
                agg["risks"].append(fc)
        for key in ("blockers", "conditions", "missing_info"):
            tgt = agg[key]
            for x in r[key]:
                xc = dict(x)
                xc["plan_id"] = pid
                tgt.append(xc)
        for c in r["confirmations"]:
            k = (c.get("type"), c.get("ref"), c.get("detail"))
            if k not in conf_seen:
                conf_seen.add(k)
                conf.append(c)
        for u in r["uncertainty"]:
            add_unc(u)
        for a in r.get("assumptions") or []:
            if a not in assumptions:
                assumptions.append(a)
    for gap in case.get("source_gaps") or []:
        add_unc("来源 %s 引用的文件 %s 缺失或不可读，无法核对原文，相关判断需人工确认。" % (
            gap.get("id"), gap.get("file_ref")))
    for desc in case.get("contract_conflicts") or []:
        add_unc("资源契约重复条目存在冲突取值：%s；已按首个声明值处理，需人工确认。" % desc)
    add_unc("规则仅基于输入的结构化字段与关键词筛查；缺失信息按未知或条件处理，不默认通过。")
    add_unc("资源、价格、库存、机时、排期与审批为组织方前瞻性规划契约，不代表真实实验室、供应商报价、设备预订、安全批准或未来实测结果。")
    conf.append({"type": "planning_boundary", "ref": None, "detail": BOUNDARY})
    conf.append({"type": "expert_confirmation", "ref": None, "detail": "资源价格、库存、机时与审批状态需由组织方最终确认后执行。"})
    if status == "needs_input":
        add_unc("输入中未识别出候选方案，无法开始可行性审查。")
        if vc.get("selection_reason"):
            add_unc(vc["selection_reason"])
    return agg, conf, unc, assumptions


def _vstatus(findings, fail_codes, unknown_codes, declared=True):
    if not declared:
        return "not_declared"
    for f in findings:
        if f.get("code") in fail_codes and f.get("decision") == "fail" and f.get("severity") in ("blocking", "major"):
            return "fail"
    for f in findings:
        if f.get("code") in unknown_codes and f.get("decision") == "unknown":
            return "unknown"
    return "pass"


def _validation_summary(reviews):
    per = {}
    for r in reviews:
        ar = r.get("arithmetic") or {}
        fs = r.get("findings") or []
        cal = ar.get("calendar") or {}
        sample_declared = ar.get("sample_size_exact") is not None
        per[r["plan_id"]] = {
            "budget": {
                "status": _vstatus(fs, {"T4"}, {"T0", "T5"}, ar.get("budget_cap") is not None),
                "cost_total_exact": ar.get("cost_total_exact"),
                "budget_cap_exact": ar.get("budget_cap_exact"),
            },
            "time_cap": {
                "status": _vstatus(fs, {"T2"}, {"T0", "T1"}, ar.get("time_cap_hours") is not None),
                "time_hours_exact": ar.get("time_hours_exact"),
                "time_cap_hours_exact": ar.get("time_cap_hours_exact"),
            },
            "deadline": {
                "status": _vstatus(fs, {"T3"}, {"T0", "T1"}, cal.get("deadline_days") is not None),
                "finish_day_exact": ar.get("finish_day_exact"),
                "deadline_days_exact": ar.get("deadline_days_exact"),
                "slack_days_exact": ar.get("slack_days_exact"),
            },
            "sample_size": {
                "status": "not_declared" if not sample_declared else _vstatus(fs, {"T6", "T7"}, {"T0"}),
                "sample_size_exact": ar.get("sample_size_exact"),
                "max_n": ar.get("max_n"),
            },
            "equipment": {"status": _vstatus(fs, {"E0", "E2", "E3"}, {"E1", "E6"})},
            "materials": {"status": _vstatus(fs, {"M0", "M2", "M3", "M7"}, {"M1", "M4", "M5", "M8"})},
            "parameters": {"status": _vstatus(fs, {"P0", "P1", "P2"}, {"P3"})},
        }
    hard_failures = {}
    for pid, checks in per.items():
        hard_failures[pid] = sorted(k for k, c in checks.items() if c.get("status") == "fail")
    return {
        "schema": "fr.validation.v1",
        "method": "每条候选方案的预算/工时/截止/样本量/设备/材料/参数域约束均由精确有理数复算；verify 重跑引擎并比对裁决、关键算术、重大/阻塞发现、来源缺口与契约字段。",
        "per_plan": per,
        "hard_failures": hard_failures,
        "all_hard_constraints_ok": {pid: not v for pid, v in hard_failures.items()},
    }


def _assemble_result(case, status, reviews, vc):
    contract = case.get("contract") or {}
    resources = contract.get("resources") or []
    selected = vc.get("selected_version")
    by_id = {r["plan_id"]: r for r in reviews}
    agg, conf, unc, assumptions = _collect_aggregates(case, reviews, status, vc)
    warnings = list(case.get("warnings") or [])
    limitations = [
        "仅基于输入 JSON 的结构化字段与关键词启发式；不做 OCR、自由文本深度抽取、单位换算推导或人类语义判定。",
        "来源匹配仅建立可核对链接，不新造引文，不裁决跨来源科学冲突。",
        "资源、价格、库存、机时、排期与审批为组织方前瞻性规划契约，不代表真实实验室、供应商报价、设备预订、安全批准或未来实测结果。",
        "缺失信息按未知或条件处理，不默认通过；未声明的上限（预算/工时/截止/样本量）无法核验，已记入不确定性与限制。",
        "超长来源引文与方案文本按固定上限截断并记入 warnings；引用的本地来源文件缺失记入 source_gaps 与 uncertainty，二进制文件（如 PDF）仅保留定位不做文本抽取。",
    ]
    feasibility = {r["plan_id"]: _feasibility_summary(r) for r in reviews}
    approvals = {
        "items": clean_json(case.get("approvals") or []),
        "triggers_by_plan": {r["plan_id"]: r.get("approval_triggers") or [] for r in reviews},
        "required_by_plan": {r["plan_id"]: r.get("required_approvals") or [] for r in reviews},
        "pending_by_plan": {r["plan_id"]: r.get("pending_approvals") or [] for r in reviews},
        "latest_submit_day_by_plan": {r["plan_id"]: r.get("latest_submit_day") for r in reviews},
        "assumptions": ["待批审批按 lead_days 计入最早开工时间；触发项未提供审批条目时按需补办处理。"],
    }
    if reviews:
        parts = ", ".join("%s=%s" % (r["plan_id"], r["verdict"]) for r in reviews)
        notes = "共识别 %d 个候选版本：%s。推荐版本：%s（%s）。阻塞项 %d、条件 %d、缺失信息 %d。" % (
            len(reviews), parts, selected, vc.get("selection_reason") or "",
            len(agg["blockers"]), len(agg["conditions"]), len(agg["missing_info"]))
        notes += " " + BOUNDARY
    else:
        notes = "输入未识别出候选方案，status=needs_input；请补充方案材料、资源契约与限制条件。"
    inputs = {
        "top_level_keys": case.get("raw_top_keys") or [],
        "counts": {
            "plans": len(reviews), "sources": len(case.get("sources") or []),
            "resources": len(resources), "parameter_domains": len(case.get("domains") or {}),
            "approvals": len(case.get("approvals") or []),
        },
        "warnings": warnings, "assumptions": assumptions,
    }
    sel_r = by_id.get(selected) if selected else None
    result = {
        "schema": "fr.result.v1",
        "case_id": case.get("case_id") or "unknown",
        "status": status,
        "title": case.get("title") or "",
        "objective": case.get("objective") or "",
        "inputs_observed": inputs,
        "sources": case.get("sources") or [],
        "source_gaps": case.get("source_gaps") or [],
        "resource_contract": _resource_contract_public(case),
        "parameter_domains": clean_json(case.get("domains") or {}),
        "approvals": approvals,
        "plan_reviews": reviews,
        "version_comparison": vc,
        "selected_version": selected,
        "overall_verdict": sel_r.get("verdict") if sel_r else None,
        "selected_version_detail": {
            "plan_id": selected,
            "version": sel_r.get("version") if sel_r else None,
            "verdict": sel_r.get("verdict") if sel_r else None,
            "is_latest": bool(selected is not None and vc.get("latest") == selected and vc.get("latest_is_best")),
            "reason": vc.get("selection_reason"),
        },
        "feasibility_summary": feasibility,
        "validation": _validation_summary(reviews),
        "findings": agg["findings"],
        "blockers": agg["blockers"],
        "conditions": agg["conditions"],
        "missing_info": agg["missing_info"],
        "risks": agg["risks"],
        "confirmations": conf,
        "uncertainty": unc,
        "limitations": limitations,
        "notes": notes,
        "generated_by": TOOL,
    }
    return apply_output_contract(result, case)


def review_case(case):
    idx = res_index(case)
    plans = case.get("plans") or []
    if not plans:
        reviews = []
        vc = {
            "order": [], "latest": None, "pairs": [], "regressions": [], "arithmetic_delta": {},
            "latest_is_best": None, "ranking": [], "selected_version": None,
            "selection_reason": "输入未识别出候选方案，需要补充方案材料、资源契约与限制条件。",
        }
    else:
        reviews = [review_plan(p, case, idx) for p in plans]
        vc = _version_comparison(reviews)
    if not reviews:
        status = "needs_input"
    elif any((r["missing_info"] or r["verdict"] == "insufficient_information") for r in reviews):
        status = "partial"
    elif case.get("source_gaps") and not any(s.get("quote") or s.get("file_read") for s in case.get("sources") or []):
        status = "partial"
    else:
        status = "complete"
    return _assemble_result(case, status, reviews, vc)


def _map_contract_field(name, core_keys):
    nk = norm_key(name)
    s = nk + " " + str(name).strip().lower()
    for k in core_keys:
        if nk == norm_key(k):
            return k

    def has(words, exclude=()):
        t = s
        for x in exclude:
            t = t.replace(x, " ")
        return any(w in t for w in words)

    if (("case" in s and ("id" in s or "编号" in s or "标识" in s)) or "案例编号" in s
            or "input_id" in s or "request_id" in s):
        return "case_id"
    if has(("main_result", "primary_result", "overall_result", "主结果", "主要结果", "核心结果")):
        return "selected_version_detail"
    if has(("compar", "delta", "change", "rank", "diff", "regression", "回归", "比较", "差异", "变化"), ("exchange",)):
        return "version_comparison"
    if has(("condition", "条件")):
        return "conditions"
    if has(("block", "阻塞")):
        return "blockers"
    if has(("finding", "issue", "defect", "发现", "问题"), ("tissue",)):
        return "findings"
    if has(("confirm", "确认")):
        return "confirmations"
    if has(("uncertain", "unknown", "unresolved", "open_question", "follow_up", "待确认", "不确定")):
        return "uncertainty"
    if has(("limitation", "boundary", "disclaim", "局限", "限制", "边界", "免责")):
        return "limitations"
    if has(("valid", "verif", "recomput", "self_check", "selfcheck", "validation", "校验", "复核", "自查", "验证"),
           ("source",)):
        return "validation"
    if has(("source", "evidence", "citation", "locator", "来源", "证据", "定位"), ("resource",)):
        return "sources"
    if has(("parameter", "domain", "参数", "域")):
        return "parameter_domains"
    if has(("approval", "ethic", "safety", "审批", "伦理", "安全")):
        return "approvals"
    if has(("risk", "风险")):
        return "risks"
    if has(("select", "chosen", "recommend", "推荐", "结论")):
        return "selected_version"
    if has(("status", "状态")):
        return "status"
    if has(("verdict", "decision", "conclusion", "裁决", "判定", "决定")):
        return "overall_verdict"
    if has(("review", "audit", "assess", "candidate", "plan", "check", "category", "assumption",
            "variable", "hypothesis", "control", "七类", "检查", "审查", "评估", "方案", "计划",
            "假设", "变量", "对照"), ("explanation", "plant", "implant", "planet")):
        return "plan_reviews"
    if has(("resource", "contract", "constraint", "budget", "inventory", "capabil", "equipment", "material",
            "supply", "stock", "sample", "plant", "作物", "植株", "资源", "契约", "约束", "上限", "预算",
            "设备", "材料", "耗材", "库存", "机时", "样本")):
        return "resource_contract"
    if has(("cost", "time", "schedul", "arithmetic", "feasib", "成本", "时间", "排期", "可行")):
        return "feasibility_summary"
    if has(("summary", "note", "explain", "explan", "摘要")):
        return "notes"
    return None


def apply_output_contract(result, case):
    oc = (case.get("output_contract") or {}).get("fields") or {}
    mapping = {}
    notes = []
    if not oc:
        result["output_contract_fields"] = {}
        result["contract_mapping_notes"] = []
        return result
    core_keys = list(result.keys())
    for field, desc in oc.items():
        mapped = _map_contract_field(field, core_keys)
        if mapped is not None and mapped in result:
            result[field] = result[mapped]
            mapping[field] = mapped
            notes.append({"field": field, "mapped_to": mapped, "required": desc,
                          "note": "按字段名/关键词映射到 %s；output_contract_fields 记录来源键名，值见顶层同名键" % mapped})
        else:
            result[field] = None
            mapping[field] = None
            notes.append({"field": field, "mapped_to": None, "required": desc,
                          "note": "未自动映射，已置 null；请按材料补齐 result[field]，并把同一实际值写入 output_contract_fields[field]"})
    result["output_contract_fields"] = mapping
    result["contract_mapping_notes"] = notes
    return result


def _entry_subset(big, small):
    if not isinstance(big, dict) or not isinstance(small, dict):
        return big == small
    return all(k in big and big[k] == v for k, v in small.items())


def _field_matches(name, res_val, eng_val):
    if res_val == eng_val:
        return True
    if name in ("uncertainty", "limitations") and isinstance(res_val, list) and isinstance(eng_val, list):
        return all(x in res_val for x in eng_val)
    if name == "confirmations" and isinstance(res_val, list) and isinstance(eng_val, list):
        return all(any(_entry_subset(x, y) for x in res_val) for y in eng_val)
    if name == "sources" and isinstance(res_val, list) and isinstance(eng_val, list):
        by_key = {}
        for src in res_val:
            if isinstance(src, dict):
                by_key[(src.get("id"), src.get("locator"))] = src
        for src in eng_val:
            if not isinstance(src, dict):
                continue
            other = by_key.get((src.get("id"), src.get("locator")))
            if other is None:
                return False
            for k, v in src.items():
                if k == "quote":
                    if not v:
                        continue
                    ov = other.get(k)
                    if not (isinstance(ov, str) and ov.startswith(v)):
                        return False
                    continue
                if other.get(k) != v:
                    return False
        return True
    return False


def verify_result(result, case):
    errors = []
    if not isinstance(result, dict):
        return ["result must be a JSON object"]
    engine = review_case(case)
    if result.get("schema") not in (None, "fr.result.v1"):
        errors.append("unexpected schema: %r" % result.get("schema"))
    if str(result.get("case_id")) != str(engine.get("case_id")):
        errors.append("case_id mismatch: result=%r recomputed=%r" % (result.get("case_id"), engine.get("case_id")))
    allowed = {"complete", "partial", "needs_input", "failed"}
    if result.get("status") not in allowed:
        errors.append("invalid status: %r" % result.get("status"))
    elif result.get("status") != engine.get("status"):
        errors.append("status mismatch: result=%r recomputed=%r" % (result.get("status"), engine.get("status")))
    oc = (case.get("output_contract") or {}).get("fields") or {}
    ocf = result.get("output_contract_fields")
    if oc:
        if not isinstance(ocf, dict):
            errors.append("output_contract_fields missing or not an object")
            ocf = {}
        mapped_notes = {}
        for n in result.get("contract_mapping_notes") or []:
            if isinstance(n, dict) and n.get("field") is not None:
                mapped_notes[n.get("field")] = n
        for field in oc:
            if field not in result:
                errors.append("output_contract field missing from result: %s" % field)
                continue
            if field not in ocf:
                errors.append("output_contract field missing from output_contract_fields: %s" % field)
                continue
            rv = result.get(field)
            ref = ocf.get(field)
            mapped = (mapped_notes.get(field) or {}).get("mapped_to")
            if mapped is not None and mapped in result:
                if ref != mapped:
                    errors.append("output_contract_fields[%s] reference differs from mapped key %s" % (field, mapped))
                if rv != result.get(mapped):
                    errors.append("output_contract_fields[%s] differs from result[%s]" % (field, mapped))
                elif mapped in engine and not _field_matches(mapped, result.get(mapped), engine.get(mapped)):
                    errors.append("output_contract_fields[%s] differs from recomputed %s value" % (field, mapped))
            elif rv != ref:
                errors.append("output_contract_fields[%s] differs from top-level value" % field)
            if rv is None:
                n = mapped_notes.get(field)
                if not n or not n.get("note"):
                    errors.append("unmapped contract field %s lacks mapping note" % field)
    elif "output_contract_fields" not in result:
        errors.append("output_contract_fields missing")
    eng_reviews = {r["plan_id"]: r for r in engine.get("plan_reviews") or []}
    res_reviews = result.get("plan_reviews")
    if not isinstance(res_reviews, list):
        errors.append("plan_reviews must be a list")
        res_reviews = []
    res_by = {}
    for r in res_reviews:
        if isinstance(r, dict) and r.get("plan_id") is not None:
            res_by[r["plan_id"]] = r
    if set(res_by) != set(eng_reviews):
        errors.append("plan ids mismatch: result=%s recomputed=%s" % (sorted(res_by), sorted(eng_reviews)))

    def sig(r):
        out = set()
        for f in r.get("findings") or []:
            if isinstance(f, dict) and f.get("severity") in ("blocking", "major"):
                out.add((f.get("key"), f.get("severity"), f.get("decision")))
        return out

    for pid, er in eng_reviews.items():
        rr = res_by.get(pid)
        if rr is None:
            continue
        if rr.get("verdict") != er.get("verdict"):
            errors.append("plan %s verdict mismatch: result=%r recomputed=%r" % (pid, rr.get("verdict"), er.get("verdict")))
        ra = rr.get("arithmetic") or {}
        ea = er.get("arithmetic") or {}
        for key in ("cost_total_exact", "time_hours_exact", "max_n", "finish_day_exact", "binding"):
            if ra.get(key) != ea.get(key):
                errors.append("plan %s arithmetic.%s mismatch: result=%r recomputed=%r" % (pid, key, ra.get(key), ea.get(key)))
        if sig(rr) != sig(er):
            missing = sorted(sig(er) - sig(rr))
            extra = sorted(sig(rr) - sig(er))
            errors.append("plan %s major/blocking findings differ; missing=%s extra=%s" % (pid, missing, extra))
    if result.get("selected_version") != engine.get("selected_version"):
        errors.append("selected_version mismatch: result=%r recomputed=%r" % (result.get("selected_version"), engine.get("selected_version")))
    if result.get("overall_verdict") != engine.get("overall_verdict"):
        errors.append("overall_verdict mismatch: result=%r recomputed=%r" % (result.get("overall_verdict"), engine.get("overall_verdict")))
    if (result.get("source_gaps") or []) != (engine.get("source_gaps") or []):
        errors.append("source_gaps mismatch")
    rvc = result.get("version_comparison") or {}
    evc = engine.get("version_comparison") or {}
    for key in ("order", "regressions", "latest_is_best", "ranking"):
        if rvc.get(key) != evc.get(key):
            errors.append("version_comparison.%s mismatch" % key)
    status = result.get("status")
    if status == "complete":
        for r in res_reviews:
            if isinstance(r, dict) and r.get("verdict") == "insufficient_information":
                errors.append("status=complete but plan %s is insufficient_information" % r.get("plan_id"))
        if result.get("missing_info"):
            errors.append("status=complete but missing_info is non-empty")
    if status == "needs_input" and res_reviews:
        errors.append("status=needs_input but plan_reviews is non-empty")
    if status == "failed" and engine.get("status") != "failed":
        errors.append("status=failed but input case is readable/parseable")
    return errors


def naive_review(case):
    contract = case.get("contract") or {}
    bcap = contract.get("budget_cap")
    tcap = contract.get("time_cap_hours")
    ddl = contract.get("deadline_days")
    verdicts = {}
    keys = {}
    details = {}
    order = []
    for plan in case.get("plans") or []:
        pid = plan.get("plan_id")
        claims = plan.get("claims") or {}
        found = []
        bad = False
        ec = claims.get("estimated_cost")
        if ec is not None and bcap is not None and ec > bcap:
            bad = True
            found.append("T4")
        eh = claims.get("estimated_hours")
        if eh is not None and tcap is not None and eh > tcap:
            bad = True
            found.append("T2")
        ed = claims.get("estimated_days")
        if ed is not None and ddl is not None and ed > ddl:
            bad = True
            found.append("T3")
        v = "infeasible" if bad else "feasible"
        verdicts[pid] = v
        keys[pid] = found
        details[pid] = {"verdict": v, "finding_keys": found, "claimed_cost": r6(ec),
                        "claimed_hours": r6(eh), "claimed_days": r6(ed)}
        order.append(pid)
    selected = None
    for pid in reversed(order):
        if verdicts.get(pid) == "feasible":
            selected = pid
            break
    if selected is None and order:
        selected = order[-1]
    return {
        "baseline": "naive: trusts self-reported claims and headline caps only",
        "verdicts": verdicts, "finding_keys": keys, "selected_version": selected, "details": details,
    }


def compare_with_truth(result, naive, truth):
    exp_v = truth.get("expected_verdicts") or {}
    req = truth.get("required_findings") or {}
    exp_sel = truth.get("expected_selected")
    reviews = {r["plan_id"]: r for r in result.get("plan_reviews") or []}

    def rkeys(rev):
        return {f["key"] for f in (rev or {}).get("findings") or []}

    total_req = sum(len(v) for v in req.values())
    ev_correct = 0
    for pid, rv in reviews.items():
        if exp_v.get(pid) == rv.get("verdict"):
            ev_correct += 1
    found = 0
    missing = []
    unexpected = []
    for pid, exp_keys in req.items():
        got = rkeys(reviews.get(pid))
        exp_set = set(exp_keys)
        for k in exp_keys:
            if k in got:
                found += 1
            else:
                missing.append("%s:%s" % (pid, k))
        for k in sorted(got - exp_set):
            unexpected.append("%s:%s" % (pid, k))
    sel_ok = result.get("selected_version") == exp_sel
    exp_reg = truth.get("expected_regressions") or []
    got_reg = (result.get("version_comparison") or {}).get("regressions") or []
    got_pairs = {(x.get("from"), x.get("to")) for x in got_reg}
    reg_found = [x for x in exp_reg if (x.get("from"), x.get("to")) in got_pairs]
    nv_correct = sum(1 for pid, v in (naive.get("verdicts") or {}).items() if exp_v.get(pid) == v)
    n_found = 0
    n_missing = []
    for pid, exp_keys in req.items():
        got = set((naive.get("finding_keys") or {}).get(pid) or [])
        for k in exp_keys:
            if k in got:
                n_found += 1
            else:
                n_missing.append("%s:%s" % (pid, k))
    n_sel_ok = naive.get("selected_version") == exp_sel
    return {
        "sample": truth.get("note") or "虚构合成样例（自造），不代表官方评分",
        "fictional": bool(truth.get("fictional", True)),
        "engine": {
            "verdicts": {pid: reviews.get(pid, {}).get("verdict") for pid in exp_v},
            "verdict_correct": ev_correct, "verdict_total": len(exp_v),
            "required_findings_found": found, "required_findings_total": total_req,
            "recall": round(found / total_req, 4) if total_req else None,
            "missing": missing, "unexpected": unexpected,
            "selected_version": result.get("selected_version"), "selected_correct": sel_ok,
            "regressions_found": [{"from": x.get("from"), "to": x.get("to")} for x in reg_found],
            "regressions_expected": len(exp_reg),
        },
        "naive": {
            "verdicts": naive.get("verdicts"),
            "verdict_correct": nv_correct, "verdict_total": len(exp_v),
            "required_findings_found": n_found, "required_findings_total": total_req,
            "recall": round(n_found / total_req, 4) if total_req else None,
            "missing_count": len(n_missing),
            "selected_version": naive.get("selected_version"), "selected_correct": n_sel_ok,
        },
        "delta": {
            "extra_verdicts_correct": ev_correct - nv_correct,
            "extra_required_findings": found - n_found,
            "selected_fixed": bool(sel_ok and not n_sel_ok),
        },
    }
