"""Deterministic core for the experiment-plans skill (standard library only).

Audit, revise and verify experimental plans against an organizer resource,
price and booking contract, finite parameter domains and budgets.
"""
from __future__ import annotations

import json
import math
import re
from copy import deepcopy

PLAN_SCHEMA = "ep.plan.v1"
RESULT_SCHEMA = "ep.result.v1"
TOOL_VERSION = "1.0"
ELEMENTS = (
    "hypothesis_variables",
    "controls",
    "equipment_materials",
    "time_cost",
    "parameter_range",
    "risks",
)
WEIGHTS = {
    "hypothesis_variables": 20,
    "controls": 15,
    "equipment_materials": 15,
    "time_cost": 15,
    "parameter_range": 20,
    "risks": 15,
}
CORE_MISSING = {"H0", "V0", "C0", "E0", "M0", "T0", "T1", "P0", "K0"}
_MISS = object()
PLAN_SIGNATURE = {
    "hypothesis", "hypotheses", "variables", "controls", "equipment",
    "materials", "steps", "protocol", "parameters", "params", "risks",
    "riskregister", "failuremodes",
}
PLAN_CORE = {
    "parameters", "params", "steps", "protocol", "controls",
    "hypotheses", "hypothesis", "variables", "risks", "riskregister",
}
RISK_CATEGORIES = {
    "contamination": ("contamin", "污染", "交叉", "carryover"),
    "no_signal": ("no signal", "no-signal", "无信号", "背景", "background", "signal"),
    "reproducibility": ("reproduc", "重复", "cv", "变异", "replicate"),
    "sample_shortage": ("sample shortage", "insufficient sample", "样本不足", "样本量不足", "数量不足", "sample size"),
    "supply_equipment": ("stockout", "shortage", "缺货", "设备故障", "排期", "breakdown", "booking"),
    "schedule_overrun": ("timeout", "超时", "延期", "overrun", "delay"),
}


# ---------------------------------------------------------------------------
# generic helpers


def norm_key(key):
    return re.sub(r"[^a-z0-9]+", "", str(key).lower())


def walk(obj, path=()):
    yield path, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, path + (str(k),))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk(v, path + (str(i),))


def get_field(d, *names, default=None):
    if not isinstance(d, dict):
        return default
    targets = {norm_key(n) for n in names}
    for k, v in d.items():
        if norm_key(k) in targets:
            return v
    return default


def to_number(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        s = value.strip().replace(",", "")
        m = re.search(r"-?\d+(?:\.\d+)?", s)
        if m:
            txt = m.group()
            return float(txt) if "." in txt else int(txt)
    return None


def parse_range(value):
    if value is None:
        return None
    if isinstance(value, dict):
        lo = to_number(get_field(value, "min", "low", "from", "lower"))
        hi = to_number(get_field(value, "max", "high", "to", "upper"))
        if lo is not None and hi is not None:
            return [lo, hi]
        return None
    if isinstance(value, (list, tuple)) and len(value) == 2:
        lo, hi = to_number(value[0]), to_number(value[1])
        if lo is not None and hi is not None:
            return [lo, hi]
        return None
    if isinstance(value, str):
        s = value.replace("–", "-").replace("—", "-")
        m = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|~|to|至)\s*(-?\d+(?:\.\d+)?)", s)
        if m:
            return [float(m.group(1)), float(m.group(2))]
        nums = re.findall(r"-?\d+(?:\.\d+)?", s)
        if len(nums) >= 2:
            return [float(nums[0]), float(nums[1])]
    return None


def parse_hours(value):
    """Return (hours, assumption_used)."""
    if isinstance(value, bool) or value is None:
        return None, False
    if isinstance(value, (int, float)):
        return float(value), False
    if isinstance(value, str):
        s = value.strip().lower()
        m = re.search(r"(\d+(?:\.\d+)?)", s)
        if not m:
            return None, False
        num = float(m.group(1))
        rest = s[m.end():].strip()
        if rest.startswith(("d", "day", "天")):
            return num * 8.0, True
        if rest.startswith(("min", "分钟")):
            return num / 60.0, False
        if rest.startswith(("s", "sec", "秒")):
            return num / 3600.0, False
        return num, False
    return None, False


def parse_minutes(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        s = value.strip().lower()
        m = re.search(r"(\d+(?:\.\d+)?)", s)
        if not m:
            return None
        num = float(m.group(1))
        rest = s[m.end():].strip()
        if rest.startswith(("h", "hour", "小时")):
            return num * 60.0
        if rest.startswith(("s", "sec", "秒")) and not rest.startswith("sample"):
            return num / 60.0
        return num
    return None


def infer_unit(name):
    s = str(name or "")
    rules = (
        (r"(?:^|_)nM$", "nM"),
        (r"(?:^|_)uM$", "uM"),
        (r"(?:^|_)mM$", "mM"),
        (r"(?:^|_)ng$", "ng"),
        (r"(?:^|_)nm$", "nm"),
        (r"(?:^|_)um$", "um"),
        (r"(?:^|_)mm$", "mm"),
        (r"(?:^|_)cm$", "cm"),
        (r"(?:^|_)ml$", "mL"),
        (r"(?:^|_)ul$", "uL"),
        (r"(?:^|_)egfr$", "ng/mL"),
        (r"(?:^|_)(?:degc|c|celsius)$", "degC"),
        (r"(?:^|_)k$", "K"),
        (r"(?:^|_)(?:min|mins|minutes)$", "min"),
        (r"(?:^|_)(?:h|hr|hrs|hours)$", "h"),
        (r"(?:^|_)(?:s|sec|seconds)$", "s"),
        (r"(?:^|_)rpm$", "rpm"),
        (r"(?:^|_)(?:pct|percent)$", "%"),
        (r"(?:^|_)(?:x|fold)$", "x"),
    )
    for pat, unit in rules:
        if re.search(pat, s):
            return unit
    return None


UNIT_SUFFIXES = ("nm", "um", "mm", "cm", "ml", "ul", "km", "min", "hours", "hour", "hr", "rpm", "pct", "mM", "uM", "nM", "degc", "celsius", "count")


def strip_unit_suffix(key):
    low = key
    for suf in sorted(UNIT_SUFFIXES, key=len, reverse=True):
        if low.endswith(suf) and len(low) > len(suf) + 1:
            return low[: -len(suf)]
    return low


# ---------------------------------------------------------------------------
# context extraction


def normalize_resource(raw, idx, fallback_id=None):
    rid = get_field(raw, "id", "resource_id", "item_id", "sku", "code")
    name = get_field(raw, "name", "resource", "item", "reagent", "equipment", "title")
    if rid is None:
        rid = fallback_id if fallback_id is not None else (name if name is not None else "res-%d" % idx)
    if name is None:
        name = rid
    price = to_number(get_field(raw, "price", "unit_price", "unit_cost", "cost", "rate", "per_hour", "price_per_hour", "hourly_rate"))
    price_unit = get_field(raw, "price_unit", "pricing", "billing", "unit_note")
    kind = get_field(raw, "kind", "type", "category")
    named = "%s %s" % (rid, name)
    has_equip_keys = any(
        get_field(raw, k) is not None
        for k in ("range", "measurement_range", "operating_range", "working_range", "available_hours", "hours_available", "booked_hours", "capacity_hours", "model")
    )
    if not kind:
        if has_equip_keys or re.search(r"equipment|device|reader|incubator|centrifuge|pump|仪|设备|孵育器|移液器", named, re.I):
            kind = "equipment"
        else:
            kind = "material"
    kind = str(kind).lower()
    if price_unit is None and (kind == "equipment" and price is not None):
        price_unit = "per_hour"
    if price_unit is None and any(norm_key(k) in {"rate", "perhour", "priceperhour", "hourlyrate"} for k in raw.keys() if isinstance(raw, dict)):
        price_unit = "per_hour"
    stock = to_number(get_field(raw, "stock", "inventory", "qty_available", "remaining"))
    avail = to_number(get_field(raw, "available_hours", "hours_available", "capacity_hours", "weekly_hours", "available", "capacity"))
    booked = to_number(get_field(raw, "booked_hours", "booked", "reserved_hours", "used_hours", "hours_booked")) or 0.0
    bookings = get_field(raw, "bookings", "slots", "reservations")
    if isinstance(bookings, list):
        for b in bookings:
            if isinstance(b, dict):
                h = to_number(get_field(b, "hours", "duration_hours", "duration"))
                if h is not None:
                    booked += float(h)
                else:
                    st = get_field(b, "start", "from")
                    en = get_field(b, "end", "to")
                    dh = _clock_hours(st, en)
                    if dh is not None:
                        booked += dh
            elif isinstance(b, (int, float)):
                booked += float(b)
    status = get_field(raw, "status", "availability", "state")
    status = str(status).lower() if status is not None else None
    rng = parse_range(get_field(raw, "range", "measurement_range", "operating_range", "working_range", "wavelength_range", "capacity_range"))
    avail_eff = None
    if avail is not None:
        avail_eff = max(0.0, float(avail) - float(booked))
    res = {
        "id": str(rid),
        "name": str(name),
        "kind": kind,
        "model": get_field(raw, "model", "specification", "spec", "catalog"),
        "price": price,
        "price_unit": str(price_unit) if price_unit else None,
        "unit": get_field(raw, "unit", "units", "uom"),
        "stock": stock,
        "available_hours": avail,
        "booked_hours": booked if (avail is not None or booked) else None,
        "available_effective_hours": avail_eff,
        "range": rng,
        "range_unit": get_field(raw, "range_unit", "range_units", "measurement_unit"),
        "status": status,
        "substitute": get_field(raw, "substitute", "alternative", "backup", "alt"),
        "aliases": get_field(raw, "aliases", "alias") or [],
        "control_role": get_field(raw, "control_role", "role"),
        "control_purpose": get_field(raw, "control_purpose", "control_note"),
        "hazard": get_field(raw, "hazard", "hazard_note", "safety", "ppe"),
        "notes": get_field(raw, "notes", "note", "description", "comment"),
    }
    return res


def _clock_hours(start, end):
    if start is None or end is None:
        return None
    pat = re.compile(r"(\d{1,2}):(\d{2})")
    a = pat.search(str(start))
    b = pat.search(str(end))
    if not a or not b:
        return None
    h1 = int(a.group(1)) + int(a.group(2)) / 60.0
    h2 = int(b.group(1)) + int(b.group(2)) / 60.0
    if h2 < h1:
        h2 += 24.0
    return h2 - h1


def _scan_domains(case, ctx):
    def accepted_values(d):
        vals = {}
        if not isinstance(d, dict) or not d:
            return None
        for k, v in d.items():
            if isinstance(v, dict):
                al = get_field(v, "allowed", "values", "domain", "levels", "range")
                if isinstance(al, list) and al:
                    vals[k] = {"values": list(al), "unit": get_field(v, "unit", "units"), "notes": get_field(v, "note", "source", "basis")}
                else:
                    return None
            elif isinstance(v, list) and v and all(isinstance(x, (int, float, str)) and not isinstance(x, bool) for x in v):
                vals[k] = {"values": list(v), "unit": None, "notes": None}
            else:
                return None
        return vals

    hint_keys = {"domains", "domain", "parameterdomains", "allowedvalues", "finitedomains", "levels", "parameterlevels", "grid", "candidates", "parameterspace", "finite", "allowed"}
    for path, obj in walk(case):
        if isinstance(obj, dict):
            hint = any(norm_key(p) in hint_keys or "domain" in norm_key(p) or "allowed" in norm_key(p) or "finite" in norm_key(p) for p in path)
            vals = accepted_values(obj)
            if vals is None:
                continue
            resource_like = any("resource" in norm_key(p) or "source" in norm_key(p) for p in path)
            numeric_lists = all(all(isinstance(x, (int, float)) for x in v["values"]) for v in vals.values())
            if hint and not (resource_like and not any("domain" in norm_key(p) for p in path)):
                for k, v in vals.items():
                    ctx["domains"][k] = {"key": k, "values": v["values"], "unit": v["unit"], "source": "/".join(path) or "domains"}
            elif numeric_lists and not resource_like and len(vals) >= 1:
                for k, v in vals.items():
                    if norm_key(k) not in ctx["domains"]:
                        ctx["domains"][k] = {"key": k, "values": v["values"], "unit": v["unit"], "source": "/".join(path) or "domains"}
        elif isinstance(obj, list):
            for item in obj:
                if isinstance(item, dict):
                    nm = get_field(item, "name", "parameter", "param", "key")
                    al = get_field(item, "allowed", "values", "domain", "levels")
                    if nm is not None and isinstance(al, list) and al:
                        ctx["domains"][str(nm)] = {
                            "key": str(nm), "values": list(al),
                            "unit": get_field(item, "unit", "units"),
                            "source": "/".join(path) or "domains",
                        }


def _scan_sources(case, ctx):
    for path, obj in walk(case):
        if not isinstance(obj, list):
            continue
        for item in obj:
            if not isinstance(item, dict):
                continue
            if get_field(item, "price", "unit_price", "stock", "available_hours") is not None:
                continue
            ident = get_field(item, "id", "source_id", "ref", "name", "title")
            loc = get_field(item, "locator", "location", "page", "pages", "path", "lines", "line", "section", "url", "file", "figure", "table")
            body = get_field(item, "quote", "text", "excerpt", "snippet", "content", "passage")
            if ident is None and loc is None and body is None:
                continue
            if body is None and loc is None:
                continue
            if path and any(norm_key(p) in {"resources", "domains", "parameterdomains"} for p in path):
                continue
            src = {
                "id": str(ident) if ident is not None else "src-%d" % (len(ctx["sources"]) + 1),
                "title": get_field(item, "title", "name", "label"),
                "locator": loc if isinstance(loc, str) else (json.dumps(loc, ensure_ascii=False) if loc is not None else None),
                "excerpt": (str(body)[:800] if body is not None else None),
                "quote": str(body) if body is not None else None,
                "locator_path": "/".join(path),
                "fields": sorted(str(k) for k in item.keys()),
            }
            ctx["sources"].append(src)


def extract_context(case):
    if not isinstance(case, dict):
        case = {"value": case}
    ctx = {
        "case_id": None, "objective": None,
        "budget_cap": None, "budget_cap_key": None,
        "time_cap_hours": None, "time_cap_key": None,
        "currency": None, "min_samples": None,
        "resources": [], "resource_index": {},
        "domains": {}, "sources": [], "output_contract": None,
        "has_resource_contract": False,
        "assumptions": [], "warnings": [],
        "top_level_keys": [str(k) for k in case.keys()],
    }
    cid = get_field(case, "case_id", "caseid", "id")
    if cid is None:
        for _, obj in walk(case):
            if isinstance(obj, dict):
                cid = get_field(obj, "case_id")
                if cid is not None:
                    break
    ctx["case_id"] = str(cid) if cid is not None else None

    for _, obj in walk(case):
        if isinstance(obj, dict):
            if ctx["objective"] is None:
                for key in ("objective", "research_goal", "goal", "question", "task_brief", "brief", "task"):
                    v = get_field(obj, key)
                    if isinstance(v, str) and len(v) > 8:
                        ctx["objective"] = v
                        break
            if ctx["currency"] is None:
                c = get_field(obj, "currency", "currency_code")
                if isinstance(c, str) and len(c) <= 6:
                    ctx["currency"] = c
            for k, v in obj.items():
                nk = norm_key(k)
                if ctx["budget_cap"] is None and nk in {"budget", "budgetcap", "maxbudget", "budgetlimit", "totalbudget", "costcap", "maxcost", "budgetusd", "budgetcny", "budgeteur", "costlimit", "budgetmax"}:
                    if isinstance(v, dict):
                        num = to_number(get_field(v, "cap", "limit", "max", "amount", "total", "value"))
                    else:
                        num = to_number(v)
                    if num is not None:
                        ctx["budget_cap"] = float(num)
                        ctx["budget_cap_key"] = str(k)
                if ctx["time_cap_hours"] is None and nk in {"timecap", "timecaphours", "deadlinehours", "maxhours", "hourscap", "labhours", "totalhours", "timelimit", "durationlimit", "timebudgethours", "timebudget", "timewindowhours", "timewindow", "maxdurationhours", "deadline"}:
                    h, used = parse_hours(v if not isinstance(v, dict) else get_field(v, "hours", "limit", "value", "amount"))
                    if h is not None:
                        ctx["time_cap_hours"] = float(h)
                        ctx["time_cap_key"] = str(k)
                        if used:
                            ctx["assumptions"].append("time cap expressed in days converted with 1 day = 8 lab hours (%s)" % k)
                if ctx["min_samples"] is None and nk in {"minsamples", "minn", "minsamplesize", "minreplicatesamples"}:
                    num = to_number(v)
                    if num is not None:
                        ctx["min_samples"] = int(num)
            if ctx["output_contract"] is None:
                oc = get_field(obj, "output_contract", "outputcontract", "required_output", "output_schema")
                if isinstance(oc, (dict, list)) and oc:
                    ctx["output_contract"] = oc

    _scan_domains(case, ctx)
    _scan_sources(case, ctx)

    raw_resources = []
    seen = {}
    owned = set()
    for _, raw_plan in find_candidate_plans(case):
        for _, sub in walk(raw_plan):
            if isinstance(sub, dict):
                owned.add(id(sub))
                for vv in sub.values():
                    if isinstance(vv, dict):
                        owned.add(id(vv))
    res_keys = {"price", "unitprice", "unitcost", "cost", "rate", "rateperhour", "priceperhour", "hourlyrate",
                "stock", "inventory", "availablehours", "hoursavailable", "capacityhours", "weeklyhours",
                "bookedhours", "hoursbooked", "bookings", "slots", "reservations", "available"}
    skip_keys = {"parameter", "parameters", "hypothesis", "hypotheses", "variables", "controls", "steps",
                 "samplesize", "risk", "risks", "outputcontract"}

    def _is_resource_item(item):
        if not isinstance(item, dict) or id(item) in owned:
            return False
        keys = {norm_key(k) for k in item.keys()}
        if keys & skip_keys:
            return False
        if keys & {"quote", "excerpt", "text", "passage", "locator"} and not keys & {"price", "stock"}:
            return False
        if not keys & res_keys:
            return False
        return bool(keys & {"id", "name", "resource", "resourceid", "item", "itemid", "sku", "code", "reagent", "equipment"})

    for path, obj in walk(case):
        candidates = []
        if isinstance(obj, list):
            candidates = [(None, x) for x in obj if isinstance(x, dict)]
        elif isinstance(obj, dict):
            candidates = [(str(k), v) for k, v in obj.items() if isinstance(v, dict)]
        for map_key, item in candidates:
            if _is_resource_item(item):
                if map_key is not None and get_field(item, "id", "resource_id", "item_id", "sku", "code") is None:
                    item = dict(item)
                    item["id"] = map_key
                    if not get_field(item, "aliases", "alias"):
                        item["aliases"] = [map_key]
                r = normalize_resource(item, len(raw_resources))
                raw_resources.append(r)
    for r in raw_resources:
        nk = norm_key(r["id"])
        if nk in seen:
            old = seen[nk]
            for field in ("model", "price", "price_unit", "unit", "stock", "available_hours", "booked_hours",
                          "available_effective_hours", "range", "range_unit", "status", "substitute",
                          "control_role", "control_purpose", "hazard", "notes", "kind"):
                if old.get(field) in (None, []) and r.get(field) not in (None, []):
                    old[field] = r[field]
            if r.get("aliases"):
                old.setdefault("aliases", [])
                old["aliases"] = list(old["aliases"]) + list(r["aliases"])
            continue
        seen[nk] = r
        for extra in (r["id"], r["name"]) + tuple(r.get("aliases") or []):
            if extra:
                ctx["resource_index"][norm_key(extra)] = r
        if r["kind"] == "equipment" and r.get("price_unit") is None and r.get("price") is not None:
            r["price_unit"] = "per_hour"
        ctx["resources"].append(r)
    ctx["has_resource_contract"] = bool(ctx["resources"])
    if ctx["has_resource_contract"] and (ctx["budget_cap"] is None and ctx["time_cap_hours"] is None):
        ctx["warnings"].append("resource contract found but no budget cap or time cap was detected")
    if ctx["resources"]:
        kinds = sorted({r["kind"] for r in ctx["resources"]})
        ctx["resource_kinds"] = kinds
    return ctx


def resolve_contract_resource(ctx, ref):
    if ref is None:
        return None
    return ctx["resource_index"].get(norm_key(ref))


def lookup_domain(ctx, name):
    if not ctx.get("domains"):
        return None
    nk = norm_key(name)
    for dk, dv in ctx["domains"].items():
        if norm_key(dk) == nk:
            return dv
    stripped = strip_unit_suffix(nk)
    if stripped != nk:
        for dk, dv in ctx["domains"].items():
            dnk = norm_key(dk)
            if dnk == stripped or strip_unit_suffix(dnk) == stripped:
                return dv
    for dk, dv in ctx["domains"].items():
        dnk = norm_key(dk)
        if dnk and len(dnk) >= 4 and (nk.startswith(dnk) or stripped.startswith(dnk)):
            return dv
    return None


def lookup_sample_size_domain(ctx):
    for name in ("sample_size", "samples", "n_samples", "number_of_samples", "wells", "n"):
        dom = lookup_domain(ctx, name)
        if dom is not None:
            return dom
    return None


# ---------------------------------------------------------------------------
# plan detection and normalization


def looks_like_plan(d):
    if not isinstance(d, dict):
        return False
    keys = {norm_key(k) for k in d.keys()}
    hits = keys & PLAN_SIGNATURE
    return len(hits) >= 3 and bool(keys & PLAN_CORE)


def find_candidate_plans(case):
    found = []
    seen = set()

    def visit(obj, path):
        if isinstance(obj, list):
            for i, item in enumerate(obj):
                if isinstance(item, dict) and looks_like_plan(item):
                    if id(item) not in seen:
                        seen.add(id(item))
                        found.append((path + (str(i),), item))
                elif isinstance(item, (list, dict)):
                    visit(item, path + (str(i),))
        elif isinstance(obj, dict):
            if looks_like_plan(obj):
                if id(obj) not in seen:
                    seen.add(id(obj))
                    found.append((path, obj))
                return
            if obj and all(isinstance(v, dict) and looks_like_plan(v) for v in obj.values()):
                parent = norm_key(path[-1]) if path else ""
                if len(obj) >= 2 or any(w in parent for w in ("plan", "candidate", "version", "scheme", "option")):
                    for k, v in obj.items():
                        if id(v) not in seen:
                            seen.add(id(v))
                            found.append((path + (str(k),), v))
                    return
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    visit(v, path + (str(k),))

    visit(case, ())
    return found


def _iter_named(value):
    if isinstance(value, list):
        for x in value:
            yield None, x
    elif isinstance(value, dict):
        for k, x in value.items():
            yield str(k), x
    elif value is not None:
        yield None, value


def _classify_variable_role(raw):
    s = norm_key(raw)
    if not s:
        return None
    if any(w in s for w in ("indep", "自变", "factor", "treatment", "dose", "exposure", "predictor")):
        return "independent"
    if any(w in s for w in ("depend", "因变", "response", "outcome", "measurement", "readout")):
        return "dependent"
    if any(w in s for w in ("confound", "covariat", "control", "混杂", "控制", "nuisance", "block")):
        return "confounder"
    return str(raw)


def _classify_control(raw_type, name):
    t = (str(raw_type or "") + " " + str(name or "")).lower()
    if any(w in t for w in ("positive", "reference", "standard", "阳性", "参比", "参考")):
        return "positive"
    if any(w in t for w in ("negative", "blank", "vehicle", "background", "空白", "阴性", "溶剂", "背景")):
        return "negative"
    return "other"


def normalize_variable(key, raw):
    if isinstance(raw, dict):
        return {
            "name": str(get_field(raw, "name", "variable", "symbol", "label") or key or "variable"),
            "role": _classify_variable_role(get_field(raw, "role", "type", "kind", "category")),
            "unit": get_field(raw, "unit", "units"),
            "method": get_field(raw, "method", "measurement", "measure", "instrument", "assay", "operational_definition", "measurement_method"),
            "range": get_field(raw, "range", "levels", "values", "allowed"),
            "notes": get_field(raw, "notes", "note", "description"),
        }
    return {"name": str(raw if key is None else key), "role": None, "unit": None, "method": None, "range": None, "notes": None}


def normalize_control(key, raw):
    if isinstance(raw, dict):
        name = str(get_field(raw, "name", "control", "label", "id") or key or "control")
        rtype = get_field(raw, "type", "role", "kind", "control_type")
        return {
            "name": name,
            "type": _classify_control(rtype, name),
            "raw_type": rtype,
            "purpose": get_field(raw, "purpose", "confound", "excludes", "rationale", "addresses", "controls_for"),
            "material": get_field(raw, "material", "resource", "reagent", "material_id", "resource_id"),
            "origin": get_field(raw, "origin"),
            "needs_confirmation": bool(get_field(raw, "needs_confirmation", default=False) or False),
        }
    name = str(raw if key is None else key)
    return {"name": name, "type": _classify_control(None, name), "raw_type": None, "purpose": None, "material": None, "origin": None, "needs_confirmation": False}


def normalize_equipment(key, raw):
    if isinstance(raw, dict):
        eid = get_field(raw, "id", "equipment", "equipment_id", "name", "device", "instrument")
        name = get_field(raw, "name", "equipment", "device", "instrument")
        if eid is None:
            eid = name if name is not None else key
        if name is None:
            name = eid
        return {
            "id": str(eid) if eid is not None else None,
            "name": str(name) if name is not None else None,
            "model": get_field(raw, "model", "specification", "spec", "catalog", "type"),
            "range": parse_range(get_field(raw, "range", "working_range", "measurement_range", "operating_range")),
            "range_unit": get_field(raw, "range_unit", "range_units", "unit"),
            "rate": to_number(get_field(raw, "rate", "price_per_hour", "hourly_rate", "cost_per_hour", "price")),
            "available_hours": to_number(get_field(raw, "available_hours", "hours_available", "capacity_hours")),
            "booked_hours": to_number(get_field(raw, "booked_hours", "booked", "reserved_hours")),
        }
    name = str(raw if key is None else key)
    return {"id": name, "name": name, "model": None, "range": None, "range_unit": None, "rate": None, "available_hours": None, "booked_hours": None}


def normalize_material(key, raw):
    if isinstance(raw, dict):
        name = get_field(raw, "name", "material", "reagent", "item", "resource")
        mid = get_field(raw, "id", "material_id", "resource_id", "resource", "reagent") or name or key
        if name is None:
            name = mid
        qps = get_field(raw, "qty_per_sample", "per_sample_qty", "qtypersample", "per_reaction", "amount_per_sample")
        per_flag = get_field(raw, "per_sample")
        if isinstance(per_flag, (int, float)) and not isinstance(per_flag, bool) and qps is None:
            qps = per_flag
            per_flag = True
        qty = get_field(raw, "qty", "quantity", "amount", "qty_total", "fixed_qty")
        per_sample_qty = None
        fixed_qty = None
        if qps is not None and isinstance(qps, (int, float)) and not isinstance(qps, bool):
            per_sample_qty = float(qps)
        elif per_flag is True and isinstance(qty, (int, float)):
            per_sample_qty = float(qty)
        elif qty is not None and isinstance(qty, (int, float)):
            fixed_qty = float(qty)
        return {
            "id": str(mid) if mid is not None else None,
            "name": str(name) if name is not None else None,
            "resource_id": get_field(raw, "resource_id", "resource", "material_id", "reagent"),
            "unit": get_field(raw, "unit", "units"),
            "per_sample_qty": per_sample_qty,
            "fixed_qty": fixed_qty,
            "price": to_number(get_field(raw, "price", "unit_price", "unit_cost")),
            "stock": to_number(get_field(raw, "stock", "inventory")),
            "status": get_field(raw, "status", "availability"),
            "substitute": get_field(raw, "substitute", "alternative", "backup", "alt"),
            "origin": get_field(raw, "origin"),
            "needs_confirmation": bool(get_field(raw, "needs_confirmation", default=False) or False),
        }
    name = str(raw if key is None else key)
    return {"id": name, "name": name, "resource_id": None, "unit": None, "per_sample_qty": None, "fixed_qty": None,
            "price": None, "stock": None, "status": None, "substitute": None, "origin": None, "needs_confirmation": False}


def normalize_parameter(key, raw):
    if isinstance(raw, dict):
        name = str(get_field(raw, "name", "parameter", "param", "symbol", "key") or key or "param")
        value = get_field(raw, "value", "setting", "target", "level", default=None)
        if isinstance(value, str):
            num = to_number(value)
            if num is not None and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", value):
                value = num
        allowed = get_field(raw, "allowed", "domain", "values", "levels")
        return {
            "name": name,
            "value": value,
            "unit": get_field(raw, "unit", "units"),
            "allowed": list(allowed) if isinstance(allowed, list) else None,
            "equipment": get_field(raw, "equipment", "device", "instrument", "equipment_id"),
            "basis": get_field(raw, "basis", "source", "evidence", "rationale", "reference", "justification"),
            "notes": get_field(raw, "notes", "note"),
        }
    if isinstance(raw, (int, float, str)) and not isinstance(raw, bool):
        name = str(key or "param")
        return {"name": name, "value": raw, "unit": None, "allowed": None, "equipment": None, "basis": None, "notes": None}
    return {"name": str(key or "param"), "value": None, "unit": None, "allowed": None, "equipment": None, "basis": None, "notes": None}


def _extract_string_list(value, keys):
    out = []
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                v = get_field(item, *keys)
                if v is not None:
                    out.append(str(v))
    elif isinstance(value, dict):
        v = get_field(value, *keys)
        if v is not None:
            out.append(str(v))
    return out


def normalize_step(key, raw, idx):
    if isinstance(raw, dict):
        name = str(get_field(raw, "name", "step", "title", "action", "id") or key or "step-%d" % (idx + 1))
        dur = parse_minutes(get_field(raw, "duration_min", "duration", "minutes", "duration_minutes", "time_min"))
        per = parse_minutes(get_field(raw, "duration_min_per_sample", "per_sample_min", "per_sample_duration", "minutes_per_sample", "duration_per_sample"))
        refs = get_field(raw, "parameters", "parameter_refs", "params")
        if not isinstance(refs, list):
            refs = [refs] if isinstance(refs, str) else []
        return {
            "id": str(get_field(raw, "id", "step_id") or "S%d" % (idx + 1)),
            "name": name,
            "duration_min": dur,
            "per_sample_min": per,
            "equipment": get_field(raw, "equipment", "device", "instrument"),
            "parallel_group": get_field(raw, "parallel_group", "parallel", "group", "parallel_with"),
            "parameter_refs": [str(x) for x in refs],
            "notes": get_field(raw, "notes", "note", "description"),
        }
    name = str(raw if key is None else key)
    return {"id": "S%d" % (idx + 1), "name": name, "duration_min": None, "per_sample_min": None, "equipment": None,
            "parallel_group": None, "parameter_refs": [], "notes": None}


def normalize_risk(key, raw):
    if isinstance(raw, dict):
        mode = get_field(raw, "mode", "failure_mode", "failure", "risk", "event", "name", "risk_name")
        if isinstance(mode, list):
            mode = "; ".join(str(x) for x in mode)
        return {
            "mode": str(mode) if mode is not None else str(key or ""),
            "criterion": get_field(raw, "criterion", "signal", "detection", "indicator", "judgement", "judgment", "threshold", "trigger", "detection_criterion"),
            "action": get_field(raw, "action", "contingency", "fallback", "mitigation", "response", "corrective", "alternative", "contingency_plan"),
            "stop_loss": get_field(raw, "stop_loss", "stoploss", "stop_condition", "abort", "limit", "stop_loss_point"),
        }
    return {"mode": str(raw if key is None else key), "criterion": None, "action": None, "stop_loss": None}


def normalize_plan(raw, source_path, idx):
    title = get_field(raw, "title", "name", "scenario")
    pid = get_field(raw, "plan_id", "candidate_id", "id", "label", "name")
    version = get_field(raw, "version", "plan_version", "v")
    if pid is None:
        last = source_path[-1] if source_path else None
        if last is not None and not str(last).isdigit():
            pid = str(last)
        else:
            pid = "candidate-%d" % (idx + 1) if version is None else "plan-v%s" % (version,)
    hyp = _extract_string_list(get_field(raw, "hypothesis", "hypotheses", "hypothesis_statement", "claim"), ("statement", "text", "hypothesis", "description"))
    variables = [normalize_variable(k, v) for k, v in _iter_named(get_field(raw, "variables", "factors", "key_variables"))]
    controls = [normalize_control(k, v) for k, v in _iter_named(get_field(raw, "controls", "control_groups"))]
    equipment = [normalize_equipment(k, v) for k, v in _iter_named(get_field(raw, "equipment", "devices", "instruments"))]
    materials = [normalize_material(k, v) for k, v in _iter_named(get_field(raw, "materials", "reagents", "consumables"))]
    steps_raw = get_field(raw, "steps", "protocol", "procedure", "workflow")
    steps = [normalize_step(k, v, i) for i, (k, v) in enumerate(_iter_named(steps_raw))]
    parameters = [normalize_parameter(k, v) for k, v in _iter_named(get_field(raw, "parameters", "params", "settings"))]
    risks_raw = get_field(raw, "risks", "risk_register", "failure_modes", "anomaly_handling", "contingencies")
    risks = [normalize_risk(k, v) for k, v in _iter_named(risks_raw)]
    sample_size = get_field(raw, "sample_size", "n_samples", "samples", "n", "sample_n")
    if isinstance(sample_size, dict):
        sample_size = get_field(sample_size, "n", "count", "total", "size")
    num = to_number(sample_size)
    sample_size = int(num) if num is not None and float(num).is_integer() else sample_size
    min_samples = to_number(get_field(raw, "min_samples", "min_n", "min_sample_size"))
    known_keys = {"hypothesis", "hypotheses", "hypothesisstatement", "claim", "variables", "factors", "keyvariables",
                  "controls", "controlgroups", "equipment", "devices", "instruments", "materials", "reagents",
                  "consumables", "steps", "protocol", "procedure", "workflow", "parameters", "params", "settings",
                  "risks", "riskregister", "failuremodes", "anomalyhandling", "contingencies", "samplesize",
                  "nsamples", "samples", "n", "samplen", "minsamples", "minn", "minsamplesize", "planid",
                  "candidateid", "id", "label", "name", "version", "planversion", "v", "title", "scenario"}
    extra = [str(k) for k in raw.keys() if norm_key(k) not in known_keys]
    return {
        "schema": PLAN_SCHEMA,
        "plan_id": str(pid),
        "version": version,
        "title": title,
        "hypothesis": hyp,
        "variables": variables,
        "controls": controls,
        "equipment": equipment,
        "materials": materials,
        "steps": steps,
        "parameters": parameters,
        "risks": risks,
        "sample_size": sample_size,
        "min_samples": int(min_samples) if min_samples is not None else None,
        "source_path": "/".join(source_path),
        "extra_fields": extra,
    }


# ---------------------------------------------------------------------------
# effective resources and feasibility arithmetic


def effective_equipment(plan, ctx, ref):
    if ref is None:
        return None
    nk = norm_key(ref)
    for e in plan.get("equipment", []):
        if nk in (norm_key(e.get("id") or ""), norm_key(e.get("name") or "")):
            return _merge_equipment(e, ctx)
    res = resolve_contract_resource(ctx, ref)
    if res:
        return _merge_equipment({"id": res["id"], "name": res["name"], "model": None, "range": None,
                                 "range_unit": None, "rate": None, "available_hours": None, "booked_hours": None}, ctx, res)
    return None


def _merge_equipment(e, ctx, res=None):
    if res is None:
        res = resolve_contract_resource(ctx, e.get("id") or e.get("name"))
    out = {
        "id": e.get("id") or (res or {}).get("id"),
        "name": e.get("name") or (res or {}).get("name"),
        "model": e.get("model"),
        "range": e.get("range"),
        "range_unit": e.get("range_unit"),
        "rate": e.get("rate"),
        "available_hours": e.get("available_hours"),
        "booked_hours": e.get("booked_hours"),
        "in_contract": bool(res),
        "contract_status": None,
        "available_effective_hours": None,
    }
    if res:
        if out["model"] is None:
            out["model"] = res.get("model")
        if res.get("range") is not None:
            out["range"] = res["range"]
        if out["range_unit"] is None:
            out["range_unit"] = res.get("range_unit")
        if res.get("price") is not None and (res.get("price_unit") == "per_hour" or res.get("kind") == "equipment" or out["rate"] is None):
            out["rate"] = res.get("price")
        if res.get("available_hours") is not None:
            out["available_hours"] = res.get("available_hours")
        if res.get("booked_hours") is not None:
            out["booked_hours"] = res.get("booked_hours")
        out["contract_status"] = res.get("status")
        out["available_effective_hours"] = res.get("available_effective_hours")
    elif out["available_hours"] is not None:
        out["available_effective_hours"] = max(0.0, float(out["available_hours"]) - float(out["booked_hours"] or 0.0))
    return out


def effective_material(ctx, m):
    ref = m.get("resource_id") or m.get("id") or m.get("name")
    res = resolve_contract_resource(ctx, ref)
    out = dict(m)
    out["in_contract"] = bool(res)
    if res:
        out["contract_id"] = res["id"]
        if res.get("price") is not None:
            out["price"] = res["price"]
        if res.get("stock") is not None:
            out["stock"] = res["stock"]
        if res.get("status"):
            out["status"] = res.get("status")
        out["contract_name"] = res.get("name")
    return out


def _step_groups(plan):
    groups = []
    index = {}
    for i, s in enumerate(plan.get("steps", [])):
        key = s.get("parallel_group")
        gkey = ("g", norm_key(key)) if key not in (None, "") else ("s", i)
        if gkey not in index:
            index[gkey] = {"steps": [], "label": "steps[%d] %s" % (i, s.get("name"))}
            groups.append(index[gkey])
        index[gkey]["steps"].append(s)
    return groups


def feasibility(plan, ctx):
    n_raw = plan.get("sample_size")
    n = None
    if isinstance(n_raw, (int, float)) and not isinstance(n_raw, bool):
        n = float(n_raw)
    min_n = plan.get("min_samples") or ctx.get("min_samples") or 6

    cost_fixed = 0.0
    cost_var = 0.0
    cost_missing = []
    material_lines = []
    stock_lines = []
    for m in plan.get("materials", []):
        em = effective_material(ctx, m)
        price = em.get("price")
        pqs = em.get("per_sample_qty")
        fq = em.get("fixed_qty")
        ref = em.get("contract_id") or em.get("id") or em.get("name")
        line = {"id": ref, "price": price,
                "per_sample_qty": pqs, "fixed_qty": fq,
                "in_contract": em["in_contract"], "status": em.get("status")}
        if price is None:
            cost_missing.append(str(ref))
        else:
            if pqs is not None:
                cost_var += pqs * price
            if fq is not None:
                cost_fixed += fq * price
        material_lines.append(line)
        if em.get("stock") is not None:
            req = None
            if n is not None:
                req = (pqs or 0.0) * n + (fq or 0.0)
            stock_lines.append({
                "id": ref, "stock": em.get("stock"), "required_at_n": (round(req, 4) if req is not None else None),
                "sufficient": (req <= em.get("stock") + 1e-9) if req is not None else None,
                "per_sample_qty": pqs, "fixed_qty": fq,
                "status": em.get("status"),
            })

    # equipment usage
    equip_map = {}
    for e in plan.get("equipment", []):
        ee = _merge_equipment(e, ctx)
        key = norm_key(ee["id"] or ee["name"])
        equip_map[key] = {"info": ee, "fixed_min": 0.0, "per_sample_min": 0.0, "steps": []}
    unknown_equipment = []
    for i, s in enumerate(plan.get("steps", [])):
        ref = s.get("equipment")
        if ref is None:
            continue
        k = norm_key(ref)
        if k not in equip_map:
            ee = _merge_equipment({"id": ref, "name": ref, "model": None, "range": None, "range_unit": None,
                                   "rate": None, "available_hours": None, "booked_hours": None}, ctx)
            if ee["in_contract"]:
                equip_map[k] = {"info": ee, "fixed_min": 0.0, "per_sample_min": 0.0, "steps": []}
            else:
                unknown_equipment.append({"step_index": i, "step": s.get("name"), "equipment": str(ref)})
                continue
        slot = equip_map[k]
        slot["fixed_min"] += float(s.get("duration_min") or 0.0)
        slot["per_sample_min"] += float(s.get("per_sample_min") or 0.0)
        slot["steps"].append(s.get("id") or s.get("name"))

    time_complete = bool(plan.get("steps"))
    total_fixed_min = 0.0
    total_var_min = 0.0
    for g in _step_groups(plan):
        gf = 0.0
        gv = 0.0
        for s in g["steps"]:
            if s.get("duration_min") is None and s.get("per_sample_min") is None:
                time_complete = False
            gf = max(gf, float(s.get("duration_min") or 0.0))
            gv = max(gv, float(s.get("per_sample_min") or 0.0))
        total_fixed_min += gf
        total_var_min += gv

    equip_cost_fixed = 0.0
    equip_cost_var = 0.0
    equip_lines = []
    for key, slot in equip_map.items():
        info = slot["info"]
        rate = float(info.get("rate") or 0.0)
        equip_cost_fixed += slot["fixed_min"] / 60.0 * rate
        equip_cost_var += slot["per_sample_min"] / 60.0 * rate
        usage_at_n = None
        within = None
        if n is not None:
            usage_at_n = (slot["fixed_min"] + slot["per_sample_min"] * n) / 60.0
            if info.get("available_effective_hours") is not None:
                within = usage_at_n <= info["available_effective_hours"] + 1e-9
        equip_lines.append({
            "id": info.get("id"), "name": info.get("name"), "model": info.get("model"),
            "rate": rate,
            "range": info.get("range"),
            "range_unit": info.get("range_unit"),
            "fixed_min": round(slot["fixed_min"], 4),
            "per_sample_min": round(slot["per_sample_min"], 4),
            "usage_hours_at_n": round(usage_at_n, 4) if usage_at_n is not None else None,
            "available_hours": info.get("available_hours"),
            "booked_hours": info.get("booked_hours"),
            "available_effective_hours": info.get("available_effective_hours"),
            "within_hours": within,
            "contract_status": info.get("contract_status"),
            "in_contract": info.get("in_contract"),
            "steps": slot["steps"],
        })

    c_fix = cost_fixed + equip_cost_fixed
    c_var = cost_var + equip_cost_var
    t_fix = total_fixed_min
    t_var = total_var_min
    total_cost = round(c_fix + c_var * n, 4) if (n is not None and not cost_missing) else None
    total_min = t_fix + t_var * n if n is not None else None

    constraints = []

    def add_constraint(name, limit, fixed, var, unit, cap=None):
        max_n = None
        if cap is not None:
            if var and var > 0:
                max_n = math.floor((cap - fixed) / var + 1e-9)
            elif fixed > cap + 1e-9:
                max_n = -1
        constraints.append({"name": name, "unit": unit, "cap": cap, "fixed": round(fixed, 6),
                            "per_sample": round(var, 6), "max_n": max_n})

    if ctx.get("budget_cap") is not None and not cost_missing:
        add_constraint("budget", ctx["budget_cap"], c_fix, c_var, ctx.get("currency") or "cost", cap=float(ctx["budget_cap"]))
    if ctx.get("time_cap_hours") is not None and time_complete:
        add_constraint("time_cap", ctx["time_cap_hours"] * 60.0, t_fix, t_var, "min", cap=float(ctx["time_cap_hours"]) * 60.0)
    for line in equip_lines:
        avail = line.get("available_effective_hours")
        if avail is not None:
            cap_min = float(avail) * 60.0
            if avail <= 0:
                max_n = -1
                constraints.append({"name": "equipment:" + str(line["id"]), "unit": "min", "cap": cap_min,
                                    "fixed": line["fixed_min"], "per_sample": line["per_sample_min"], "max_n": max_n})
            else:
                add_constraint("equipment:" + str(line["id"]), None, line["fixed_min"], line["per_sample_min"], "min", cap=cap_min)
    for sl in stock_lines:
        pqs = sl.get("per_sample_qty") or 0.0
        if pqs > 0 and sl.get("status") not in ("unavailable", "out_of_stock", "discontinued") and (sl.get("stock") or 0) > 0:
            cap = float(sl["stock"])
            fixed = float(sl.get("fixed_qty") or 0.0)
            add_constraint("stock:" + str(sl["id"]), None, fixed, pqs, "unit", cap=cap)

    limited = [c for c in constraints if c["max_n"] is not None]
    max_n = min(c["max_n"] for c in limited) if limited else None
    binding = sorted({c["name"] for c in limited if c["max_n"] == max_n}) if max_n is not None else []
    domain = lookup_sample_size_domain(ctx)
    return {
        "sample_size": int(n) if n is not None and float(n).is_integer() else n,
        "min_samples": min_n,
        "cost": {
            "currency": ctx.get("currency"),
            "fixed": round(c_fix, 4),
            "per_sample": round(c_var, 6),
            "total": total_cost,
            "complete": not cost_missing,
            "missing_prices": cost_missing,
            "budget_cap": ctx.get("budget_cap"),
            "within_budget": (total_cost <= ctx["budget_cap"] + 1e-6) if (total_cost is not None and ctx.get("budget_cap") is not None) else None,
            "materials": material_lines,
        },
        "time": {
            "fixed_min": round(t_fix, 4),
            "per_sample_min": round(t_var, 4),
            "total_min": round(total_min, 4) if total_min is not None else None,
            "total_hours": round(total_min / 60.0, 4) if total_min is not None else None,
            "complete": time_complete,
            "time_cap_hours": ctx.get("time_cap_hours"),
            "within_cap": (total_min / 60.0 <= ctx["time_cap_hours"] + 1e-9) if (total_min is not None and ctx.get("time_cap_hours") is not None) else None,
        },
        "equipment": equip_lines,
        "stock": stock_lines,
        "unknown_equipment": unknown_equipment,
        "constraints": constraints,
        "max_n": max_n,
        "binding": binding,
        "sample_size_domain": domain["values"] if domain else None,
    }


# ---------------------------------------------------------------------------
# auditing


def _value_in_domain(value, values):
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        for v in values:
            num = to_number(v) if isinstance(v, str) else v
            if isinstance(num, (int, float)) and not isinstance(num, bool) and abs(float(num) - float(value)) <= 1e-9:
                return True
        return False
    return str(value) in {str(v) for v in values}


def _nearest_value(candidates, target, tie_lower=True):
    nums = []
    for v in candidates:
        num = to_number(v) if isinstance(v, str) and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", v) else v
        if isinstance(num, (int, float)) and not isinstance(num, bool):
            nums.append(num)
        elif target is None:
            return v
    if not nums:
        return None
    if target is None:
        return min(nums) if tie_lower else max(nums)
    t = float(target)
    return min(nums, key=lambda x: (abs(float(x) - t), x if tie_lower else -x))


def _unit_compatible(unit_a, unit_b):
    if not unit_a or not unit_b:
        return True
    a = norm_key(unit_a).replace("μ", "u").replace("µ", "u")
    b = norm_key(unit_b).replace("μ", "u").replace("µ", "u")
    if a == b:
        return True
    equiv = [{"degc", "c", "celsius", "摄氏度"}, {"um", "micromolar"}, {"nm"}, {"min", "minutes"}, {"h", "hr", "hours"}]
    return any(a in g and b in g for g in equiv)


def _param_equipment(plan, ctx, p):
    ref = p.get("equipment")
    if ref is not None:
        return effective_equipment(plan, ctx, ref)
    nk = norm_key(p.get("name"))
    for s in plan.get("steps", []):
        refs = [norm_key(x) for x in s.get("parameter_refs", [])]
        if nk in refs and s.get("equipment"):
            return effective_equipment(plan, ctx, s.get("equipment"))
    return None


def audit_plan(plan, ctx):
    defects = []

    def add(code, element, severity, location, message, **extra):
        d = {"code": code, "element": element, "severity": severity, "location": location, "message": message}
        d.update(extra)
        defects.append(d)

    # hypothesis and variables
    if not plan["hypothesis"]:
        add("H0", "hypothesis_variables", "major", "hypothesis", "missing a testable hypothesis")
    else:
        for i, h in enumerate(plan["hypothesis"]):
            if len(str(h).strip()) < 15:
                add("H1", "hypothesis_variables", "minor", "hypothesis[%d]" % i,
                    "hypothesis is too terse to state a comparison or prediction")
    vars_ = plan["variables"]
    if not vars_:
        add("V0", "hypothesis_variables", "major", "variables", "no variables defined")
    else:
        roles = [v.get("role") for v in vars_]
        if not any(r == "independent" for r in roles):
            add("V1", "hypothesis_variables", "major", "variables", "no independent variable identified")
        if not any(r == "dependent" for r in roles):
            add("V2", "hypothesis_variables", "major", "variables", "no dependent variable identified")
        if not any(r == "confounder" for r in roles):
            add("V6", "hypothesis_variables", "minor", "variables", "no confounder/controlled variable listed")
        for i, v in enumerate(vars_):
            loc = "variables[%d] %s" % (i, v["name"])
            if not v.get("unit") or not v.get("method"):
                add("V3", "hypothesis_variables", "major", loc,
                    "variable lacks operational definition (needs unit and measurement method)")
            if v.get("range") is None:
                add("V4", "hypothesis_variables", "minor", loc, "variable lacks expected range or levels")
            if not v.get("role"):
                add("V5", "hypothesis_variables", "minor", loc, "variable role is not stated")

    # controls
    controls = plan["controls"]
    ctrl_material_ids = {norm_key(m.get("resource_id") or m.get("id") or m.get("name")) for m in plan["materials"]}
    if not controls:
        add("C0", "controls", "major", "controls", "no control groups defined")
    else:
        types = {c.get("type") for c in controls}
        if "negative" not in types:
            add("C1", "controls", "major", "controls", "no negative/blank/vehicle control")
        if "positive" not in types:
            add("C2", "controls", "major", "controls", "no positive/reference control")
        for i, c in enumerate(controls):
            loc = "controls[%d] %s" % (i, c["name"])
            if not c.get("purpose"):
                add("C3", "controls", "minor", loc, "control does not state which confound it excludes")
            mat = c.get("material")
            if mat is not None and norm_key(mat) not in ctrl_material_ids:
                add("C4", "controls", "minor", loc, "control material %s is not in the material list" % mat)

    # equipment and materials
    equipment = plan["equipment"]
    if not equipment:
        add("E0", "equipment_materials", "major", "equipment", "no equipment listed")
    for i, e in enumerate(equipment):
        ee = _merge_equipment(e, ctx)
        loc = "equipment[%d] %s" % (i, e.get("id") or e.get("name"))
        if not ee.get("model") and not ee.get("range"):
            add("E1", "equipment_materials", "minor", loc, "equipment lacks model/specification")
        if ee.get("range") is None:
            add("E2", "equipment_materials", "minor", loc, "equipment lacks working/measurement range")
        if ctx["has_resource_contract"] and not ee["in_contract"]:
            add("E3", "equipment_materials", "major", loc, "equipment not found in resource contract; availability unverified")
        if ee.get("contract_status") == "unavailable" or (ee.get("available_effective_hours") is not None and ee["available_effective_hours"] <= 0):
            add("E4", "equipment_materials", "major", loc, "equipment unavailable or no remaining booked-available hours")

    materials = plan["materials"]
    if not materials:
        add("M0", "equipment_materials", "major", "materials", "no materials/reagents listed")
    for i, m in enumerate(materials):
        em = effective_material(ctx, m)
        ref = em.get("contract_id") or em.get("id") or em.get("name")
        loc = "materials[%d] %s" % (i, ref)
        if ctx["has_resource_contract"] and not em["in_contract"]:
            add("M1", "equipment_materials", "major", loc, "material not found in resource contract; price/stock unverified",
                fixable=bool(m.get("substitute")))
        if em.get("per_sample_qty") is None and em.get("fixed_qty") is None:
            add("M4", "equipment_materials", "major", loc, "material quantity missing")
        if em.get("status") == "unavailable" or (em.get("stock") is not None and em.get("stock") == 0):
            add("M2", "equipment_materials", "major", loc, "material unavailable/out of stock in contract",
                fixable=bool(m.get("substitute") or resolve_contract_resource(ctx, ref) and resolve_contract_resource(ctx, ref).get("substitute")))
    feas = feasibility(plan, ctx)
    for sl in feas["stock"]:
        if sl.get("status") in ("unavailable", "out_of_stock", "discontinued") or (sl.get("stock") or 0) <= 0:
            continue
        if sl.get("sufficient") is False:
            add("M3", "equipment_materials", "major", "materials %s" % sl["id"],
                "required %.3f exceeds stock %.3f at sample size %s" % (sl["required_at_n"], sl["stock"], plan.get("sample_size")),
                fixable=True)
    for ue in feas["unknown_equipment"]:
        add("E3", "equipment_materials", "major", "steps[%d] %s" % (ue["step_index"], ue["step"]),
            "equipment %s not found in plan or contract; availability unverified" % ue["equipment"])

    # parameters
    parameters = plan["parameters"]
    if not parameters:
        add("P0", "parameter_range", "major", "parameters", "no key parameters listed")
    for i, p in enumerate(parameters):
        loc = "parameters[%d] %s" % (i, p["name"])
        if not p.get("unit"):
            add("P1", "parameter_range", "minor", loc, "parameter unit missing",
                inferred_unit=infer_unit(p["name"]))
        value = p.get("value")
        if value is None:
            add("P2", "parameter_range", "major", loc, "parameter value missing")
        else:
            dom = lookup_domain(ctx, p["name"])
            if dom is not None:
                if not _value_in_domain(value, dom["values"]):
                    add("P3", "parameter_range", "major", loc,
                        "value %s not in finite domain %s=%s" % (value, dom["key"], dom["values"]),
                        allowed=dom["values"], domain_key=dom["key"], fixable=True)
            elif p.get("allowed") is None:
                add("P6", "parameter_range", "minor", loc, "no finite domain declared for this parameter; only device-range checks apply")
            eq = _param_equipment(plan, ctx, p)
            if eq and eq.get("range"):
                lo, hi = eq["range"]
                num = to_number(value) if not isinstance(value, (int, float)) else value
                if num is not None:
                    if not (lo - 1e-9 <= float(num) <= hi + 1e-9):
                        add("P4", "parameter_range", "major", loc,
                            "value %s outside equipment %s range [%s, %s] %s" % (value, eq.get("id"), lo, hi, eq.get("range_unit") or ""),
                            equipment=eq.get("id"), allowed_range=[lo, hi], fixable=True)
                    if p.get("unit") and eq.get("range_unit") and not _unit_compatible(p.get("unit"), eq.get("range_unit")):
                        add("P7", "parameter_range", "minor", loc,
                            "parameter unit %s differs from device range unit %s" % (p.get("unit"), eq.get("range_unit")))
            if not p.get("basis"):
                add("P5", "parameter_range", "minor", loc, "parameter basis/source not stated")
    param_names = {norm_key(p["name"]) for p in parameters}
    for s in plan["steps"]:
        for ref in s.get("parameter_refs", []):
            if norm_key(ref) not in param_names:
                add("S1", "parameter_range", "minor", "steps %s" % s.get("id"),
                    "step references parameter %s that is not in the parameter table" % ref)

    # sample size, time, budget
    if plan.get("sample_size") is None:
        add("T0", "time_cost", "major", "sample_size", "sample size missing; schedule and budget cannot be computed at a concrete scale",
            fixable=feas["max_n"] is not None)
    elif feas["sample_size_domain"] is not None and not _value_in_domain(plan["sample_size"], feas["sample_size_domain"]):
        add("S2", "parameter_range", "major", "sample_size",
            "sample size %s not in finite domain %s" % (plan["sample_size"], feas["sample_size_domain"]),
            allowed=feas["sample_size_domain"], fixable=True)
    if not plan["steps"]:
        add("T1", "time_cost", "major", "steps", "no executable steps listed")
    elif not feas["time"]["complete"]:
        add("T1", "time_cost", "major", "steps", "some steps lack durations; schedule incomplete")
    if ctx.get("budget_cap") is None:
        add("B3", "time_cost", "minor", "budget", "no budget cap provided; cost reported without cap comparison")
    elif feas["cost"]["complete"] and feas["cost"]["total"] is not None:
        if feas["cost"]["within_budget"] is False:
            add("B1", "time_cost", "major", "budget",
                "estimated cost %.2f exceeds budget cap %.2f" % (feas["cost"]["total"], ctx["budget_cap"]),
                over=round(feas["cost"]["total"] - ctx["budget_cap"], 4), fixable=feas["max_n"] is not None)
    if feas["cost"]["missing_prices"]:
        add("B2", "time_cost", "minor", "cost", "price missing for: %s" % ", ".join(feas["cost"]["missing_prices"]))
    if ctx.get("time_cap_hours") is None:
        add("T4", "time_cost", "minor", "schedule", "no time cap provided; duration reported without cap comparison")
    elif feas["time"]["complete"] and feas["time"]["total_hours"] is not None:
        if feas["time"]["within_cap"] is False:
            add("T2", "time_cost", "major", "schedule",
                "estimated duration %.2f h exceeds time cap %.2f h" % (feas["time"]["total_hours"], ctx["time_cap_hours"]),
                over_hours=round(feas["time"]["total_hours"] - ctx["time_cap_hours"], 4), fixable=feas["max_n"] is not None)
    for line in feas["equipment"]:
        if line.get("within_hours") is False:
            add("T3", "time_cost", "major", "equipment %s" % line.get("id"),
                "equipment usage %.2f h exceeds remaining available %.2f h" % (line.get("usage_hours_at_n"), line.get("available_effective_hours")),
                fixable=feas["max_n"] is not None)

    # risks
    risks = plan["risks"]
    if not risks:
        add("K0", "risks", "major", "risks", "no failure modes or anomaly handling listed")
    else:
        for i, r in enumerate(risks):
            loc = "risks[%d] %s" % (i, str(r.get("mode"))[:40])
            if not r.get("criterion"):
                add("K2", "risks", "major", loc, "risk lacks detection criterion/signal")
            if not r.get("action"):
                add("K3", "risks", "major", loc, "risk lacks contingency/fallback path")
            if not r.get("stop_loss"):
                add("K4", "risks", "minor", loc, "risk lacks stop-loss point")
        blob = " ".join(str(r.get(k) or "") for r in risks for k in ("mode", "criterion", "action", "stop_loss")).lower()
        covered = [name for name, kws in RISK_CATEGORIES.items() if any(kw in blob for kw in kws)]
        if len(covered) < 3:
            add("K5", "risks", "minor", "risks",
                "risk coverage limited: %d/6 typical failure categories (%s)" % (len(covered), ", ".join(sorted(covered)) or "none"))
    return defects


def summarize(defects, plan=None):
    status = {}
    score = 0.0
    for el in ELEMENTS:
        el_defs = [d for d in defects if d["element"] == el]
        if any(d["code"] in CORE_MISSING for d in el_defs):
            st = "missing"
        elif any(d["severity"] in ("major", "blocking") for d in el_defs):
            st = "partial"
        else:
            st = "ok"
        status[el] = st
        score += WEIGHTS[el] * {"ok": 1.0, "partial": 0.5, "missing": 0.0}[st]
    return status, int(round(score))


# ---------------------------------------------------------------------------
# revision


def _snap_parameter(value, dom, rng):
    """Return (new_value, reason, evidence, flags)."""
    reasons = []
    evidence = []
    flags = []
    orig = value
    numeric = to_number(value) if not isinstance(value, (int, float)) else value
    if isinstance(numeric, bool):
        numeric = None
    pool = None
    if dom is not None:
        pool = list(dom["values"])
    if pool is not None and rng is not None:
        lo, hi = rng
        in_range = [v for v in pool if (to_number(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else v) is not None
                    and lo - 1e-9 <= float(to_number(v) if not isinstance(v, (int, float)) or isinstance(v, bool) else v) <= hi + 1e-9]
        had_domain_violation = not _value_in_domain(orig, pool)
        if in_range:
            pool = in_range
        elif had_domain_violation or not _value_in_domain(orig, pool):
            flags.append("no_allowed_value_within_device_range")
            return orig, "", [], flags
        else:
            # value in domain but out of range and no domain value fits the range
            flags.append("no_allowed_value_within_device_range")
            return orig, "", [], flags
    if pool is not None:
        if _value_in_domain(numeric if numeric is not None else orig, pool):
            new_val = orig
            if numeric is not None and isinstance(orig, str) and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", orig):
                new_val = numeric
            reasons.append("value kept inside finite domain %s=%s" % (dom["key"], dom["values"]))
            evidence.append(dom.get("source") or "organizer finite domain")
            return new_val, "; ".join(reasons), "; ".join(evidence), flags
        new_val = _nearest_value(pool, numeric)
        if new_val is None:
            flags.append("cannot_snap_domain")
            return orig, "", [], flags
        reasons.append("snapped from %s to nearest allowed value %s in finite domain %s=%s" % (orig, new_val, dom["key"], dom["values"]))
        evidence.append(dom.get("source") or "organizer finite domain")
        if rng is not None:
            reasons.append("candidate restricted to intersection with device range [%s, %s]" % (rng[0], rng[1]))
            evidence.append("equipment range intersection")
        return new_val, "; ".join(reasons), "; ".join(evidence), flags
    if rng is not None and numeric is not None:
        lo, hi = rng
        if lo - 1e-9 <= float(numeric) <= hi + 1e-9:
            return orig, "", [], flags
        new_val = min(max(numeric, lo), hi)
        if float(new_val).is_integer() and isinstance(numeric, int):
            new_val = int(new_val)
        reasons.append("clamped from %s into device range [%s, %s]" % (orig, lo, hi))
        evidence.append("equipment range")
        return new_val, "; ".join(reasons), "; ".join(evidence), flags
    return orig, "", [], flags


def revise_plan(plan, ctx):
    revised = deepcopy(plan)
    changes = []
    infeasible = []
    orig_id = plan.get("plan_id")
    version = plan.get("version")
    try:
        new_version = int(version) + 1 if version is not None else 2
    except (TypeError, ValueError):
        new_version = 2
    revised["plan_id"] = str(orig_id) + "-revised"
    revised["derived_from"] = orig_id
    revised["version"] = new_version

    # 1. material substitution
    for i, m in enumerate(revised["materials"]):
        em = effective_material(ctx, m)
        ref = em.get("contract_id") or em.get("id") or em.get("name")
        need = False
        why = None
        if ctx["has_resource_contract"] and not em["in_contract"]:
            need = True
            why = "material not found in organizer resource contract"
        elif em.get("status") == "unavailable" or (em.get("stock") is not None and em.get("stock") == 0):
            need = True
            why = "material unavailable/out of stock (status=%s, stock=%s)" % (em.get("status"), em.get("stock"))
        if not need:
            if em.get("price") is None and resolve_contract_resource(ctx, ref):
                m["price"] = resolve_contract_resource(ctx, ref).get("price")
            continue
        sub_refs = []
        if m.get("substitute"):
            sub_refs.append(m["substitute"])
        cr = resolve_contract_resource(ctx, ref)
        if cr and cr.get("substitute"):
            sub_refs.append(cr.get("substitute"))
        sub = None
        for sr in sub_refs:
            cand = resolve_contract_resource(ctx, sr)
            if cand and cand.get("status") != "unavailable" and (cand.get("stock") is None or cand.get("stock") > 0):
                sub = cand
                break
        loc = "materials[%d] %s" % (i, ref)
        if sub is not None:
            before = {"resource": ref, "name": m.get("name"), "price": em.get("price")}
            m["resource_id"] = sub["id"]
            m["id"] = sub["id"]
            m["name"] = sub["name"]
            m["price"] = sub.get("price")
            m["stock"] = sub.get("stock")
            m["status"] = sub.get("status")
            changes.append({
                "code": "M2", "element": "equipment_materials", "location": loc,
                "before": "%s (price=%s)" % (before["resource"], before["price"]),
                "after": "%s (price=%s, stock=%s)" % (sub["id"], sub.get("price"), sub.get("stock")),
                "reason": why + "; substituted with in-stock alternative declared in contract/material entry",
                "evidence": "contract resource %s" % sub["id"], "auto_fixed": True, "needs_confirmation": False,
            })
        else:
            infeasible.append({"code": "M2", "location": loc, "detail": why + "; no available declared substitute"})

    # 2. parameter units and snapping
    for i, p in enumerate(revised["parameters"]):
        loc = "parameters[%d] %s" % (i, p["name"])
        if not p.get("unit"):
            inferred = infer_unit(p.get("name"))
            if inferred:
                p["unit"] = inferred
                changes.append({
                    "code": "P1", "element": "parameter_range", "location": loc,
                    "before": None, "after": inferred,
                    "reason": "unit missing; inferred from parameter name suffix",
                    "evidence": "unit suffix table in references/rules.md", "auto_fixed": True,
                    "needs_confirmation": True,
                })
        if p.get("value") is None:
            continue
        dom = lookup_domain(ctx, p["name"])
        dom_pair = {"key": dom["key"], "values": dom["values"], "source": dom.get("source")} if dom else None
        if dom_pair is None and isinstance(p.get("allowed"), list):
            dom_pair = {"key": p["name"], "values": p["allowed"], "source": "plan parameter allowed values"}
        eq = _param_equipment(revised, ctx, p)
        rng = eq.get("range") if eq else None
        had_domain_violation = dom_pair is not None and not _value_in_domain(p["value"], dom_pair["values"])
        had_range_violation = False
        if rng is not None:
            num = to_number(p["value"]) if not isinstance(p["value"], (int, float)) else p["value"]
            if num is not None and not (rng[0] - 1e-9 <= float(num) <= rng[1] + 1e-9):
                had_range_violation = True
        if not had_domain_violation and not had_range_violation:
            continue
        new_val, reason, evidence, flags = _snap_parameter(p["value"], dom_pair, rng)
        if flags:
            infeasible.append({"code": "P3/P4", "location": loc, "detail": "; ".join(flags) + "; value kept as %s" % p["value"]})
            continue
        if new_val != p["value"]:
            code = "P3" if had_domain_violation and had_range_violation else ("P3" if had_domain_violation else "P4")
            before = p["value"]
            p["value"] = new_val
            if not p.get("basis"):
                p["basis"] = evidence or "derived from organizer contract/domain"
            changes.append({
                "code": code, "element": "parameter_range", "location": loc,
                "before": before, "after": new_val, "reason": reason,
                "evidence": evidence or "organizer finite domain / equipment range",
                "auto_fixed": True, "needs_confirmation": True,
            })

    # 3. control proposals from contract resources
    present_types = {c.get("type") for c in revised["controls"]}
    used_material_keys = {norm_key(c.get("material") or "") for c in revised["controls"] if c.get("material")}
    for wanted, code, label, default_purpose in (
        ("positive", "C2", "阳性", "验证检测体系对已知参照物产生预期响应，排除体系失效导致的假阴性"),
        ("negative", "C1", "阴性", "排除溶剂、背景信号与操作噪声，建立基线"),
    ):
        if wanted in present_types:
            continue
        cand = None
        for res in ctx["resources"]:
            role = str(res.get("control_role") or "").lower()
            if role and wanted in role and res.get("status") != "unavailable" and norm_key(res["id"]) not in used_material_keys:
                cand = res
                break
        if cand is None:
            continue
        ctrl = {
            "name": "%s对照（%s）" % (label, cand["name"]),
            "type": wanted,
            "raw_type": wanted,
            "purpose": cand.get("control_purpose") or default_purpose,
            "material": cand["id"],
            "origin": "derived_from_contract_resource",
            "needs_confirmation": True,
        }
        revised["controls"].append(ctrl)
        changes.append({
            "code": code, "element": "controls", "location": "controls",
            "before": "missing %s control" % wanted,
            "after": "%s control using contract resource %s" % (wanted, cand["id"]),
            "reason": "control class required by rubric; resource contract declares control_role=%s" % cand.get("control_role"),
            "evidence": "contract resource %s" % cand["id"], "auto_fixed": True, "needs_confirmation": True,
        })
        present_types.add(wanted)
        mats = {norm_key(m.get("resource_id") or m.get("id") or m.get("name")) for m in revised["materials"]}
        if norm_key(cand["id"]) not in mats:
            revised["materials"].append({
                "id": cand["id"], "name": cand["name"], "resource_id": cand["id"],
                "unit": cand.get("unit"), "per_sample_qty": 1.0, "fixed_qty": None,
                "price": cand.get("price"), "stock": cand.get("stock"), "status": cand.get("status"),
                "substitute": cand.get("substitute"), "origin": "derived_from_control_proposal",
                "needs_confirmation": True,
            })
            changes.append({
                "code": code, "element": "controls", "location": "materials",
                "before": "control material not listed",
                "after": "%s added with placeholder qty_per_sample=1" % cand["id"],
                "reason": "proposed control needs its material in the costed material list; quantity is a placeholder",
                "evidence": "contract resource %s" % cand["id"], "auto_fixed": True, "needs_confirmation": True,
            })

    # 4. sample size scaling / domain snapping
    feas = feasibility(revised, ctx)
    n_raw = revised.get("sample_size")
    n_val = to_number(n_raw) if not isinstance(n_raw, (int, float)) or isinstance(n_raw, bool) else n_raw
    n_int = int(n_val) if isinstance(n_val, (int, float)) and float(n_val).is_integer() else None
    min_n = int(feas["min_samples"])
    max_n = feas["max_n"]
    dom_ss = feas["sample_size_domain"]

    def pick_target(cur, hi, allowed, min_n):
        if allowed is not None:
            cand = []
            for v in allowed:
                if isinstance(v, bool):
                    continue
                num = to_number(v) if not isinstance(v, (int, float)) else v
                if num is None or not float(num).is_integer():
                    continue
                iv = int(num)
                if iv >= min_n and (hi is None or iv <= hi):
                    cand.append(iv)
            if not cand:
                return None
            if cur is not None and hi is not None and cur <= hi:
                return _nearest_value(cand, cur)
            return max(cand)
        if hi is None:
            return None
        return int(math.floor(hi))

    if n_int is not None:
        domain_bad = dom_ss is not None and not _value_in_domain(n_int, dom_ss)
        capacity_bad = max_n is not None and n_int > max_n
        below_min = n_int < min_n
        if capacity_bad or domain_bad:
            hi = max_n if max_n is not None else n_int
            target = pick_target(n_int, hi, dom_ss, min_n)
            if target is not None and target < min_n:
                target = None
            if target is not None and target != n_int:
                reasons = []
                if capacity_bad:
                    reasons.append("sample size %d exceeds resource limit %s (binding: %s)" % (n_int, max_n, ", ".join(feas["binding"])))
                if domain_bad:
                    reasons.append("sample size snapped into finite domain %s" % dom_ss)
                revised["sample_size"] = target
                changes.append({
                    "code": "S3", "element": "time_cost", "location": "sample_size",
                    "before": n_int, "after": target,
                    "reason": "; ".join(reasons) + "; scope of conclusion narrows to the reduced sample size",
                    "evidence": "recomputed feasibility constraints (budget/time/equipment/stock/domain)",
                    "auto_fixed": True, "needs_confirmation": False,
                })
            else:
                detail = "no feasible sample size >= min_samples=%d" % min_n
                if max_n is not None:
                    detail += " (max_n=%s, binding: %s)" % (max_n, ", ".join(feas["binding"]))
                if domain_bad:
                    detail += " (finite domain %s)" % dom_ss
                infeasible.append({"code": "S3", "location": "sample_size", "detail": detail})
        elif below_min:
            infeasible.append({"code": "T0", "location": "sample_size",
                               "detail": "sample size %d is below min_samples=%d" % (n_int, min_n)})
    else:
        if max_n is not None:
            target = pick_target(None, max_n, dom_ss, min_n)
            if target is not None and target < min_n:
                target = None
            if target is not None:
                revised["sample_size"] = int(target)
                changes.append({
                    "code": "T0", "element": "time_cost", "location": "sample_size",
                    "before": n_raw, "after": int(target),
                    "reason": "sample size missing; derived from resource limits (max_n=%s, binding: %s)" % (max_n, ", ".join(feas["binding"])),
                    "evidence": "recomputed feasibility constraints", "auto_fixed": True, "needs_confirmation": True,
                })
            else:
                infeasible.append({"code": "T0", "location": "sample_size",
                                   "detail": "sample size missing and no feasible size >= min_samples=%d" % min_n})
        else:
            infeasible.append({"code": "T0", "location": "sample_size",
                               "detail": "sample size missing and no resource caps available to derive it"})

    revised["revision"] = {
        "derived_from": orig_id,
        "version": new_version,
        "auto_changes": len(changes),
    }
    return revised, changes, infeasible


# ---------------------------------------------------------------------------
# result assembly


def _feas_summary(feas):
    return {
        "sample_size": feas["sample_size"],
        "min_samples": feas["min_samples"],
        "cost": feas["cost"],
        "time": feas["time"],
        "equipment": feas["equipment"],
        "stock": feas["stock"],
        "constraints": feas["constraints"],
        "max_n": feas["max_n"],
        "binding": feas["binding"],
        "sample_size_domain": feas["sample_size_domain"],
    }


def _contract_fields(contract):
    out = {}
    if isinstance(contract, dict):
        for k, v in contract.items():
            if isinstance(v, str):
                out[str(k)] = v
            elif isinstance(v, dict):
                out[str(k)] = str(get_field(v, "description", "desc", "requirement", "type") or json.dumps(v, ensure_ascii=False))
            else:
                out[str(k)] = json.dumps(v, ensure_ascii=False)
    elif isinstance(contract, list):
        for it in contract:
            if isinstance(it, str):
                out[it] = ""
            elif isinstance(it, dict):
                name = get_field(it, "name", "field", "key")
                if name:
                    out[str(name)] = str(get_field(it, "description", "desc", "requirement") or "")
    return out


def _pick_contract_value(nk, result):
    aliases = {
        "selectedplan": lambda: (result.get("selected_candidate") or {}).get("plan_id"),
        "selectedplanid": lambda: (result.get("selected_candidate") or {}).get("plan_id"),
        "selectedcandidate": lambda: result.get("selected_candidate"),
        "selectedcandidateid": lambda: (result.get("selected_candidate") or {}).get("plan_id"),
        "notes": lambda: result.get("summary"),
        "note": lambda: result.get("summary"),
        "caseid": lambda: result.get("case_id"),
        "id": lambda: result.get("case_id"),
        "status": lambda: result.get("status"),
        "runstatus": lambda: result.get("status"),
        "objective": lambda: result.get("objective"),
        "researchgoal": lambda: result.get("objective"),
        "summary": lambda: result.get("summary"),
        "explanation": lambda: result.get("summary"),
        "report": lambda: result.get("summary"),
        "risks": lambda: (result.get("revised_plan") or {}).get("risks"),
        "riskanalysis": lambda: {"risks": (result.get("revised_plan") or {}).get("risks"), "confirmations": result.get("confirmations")},
        "riskandexceptions": lambda: {"risks": (result.get("revised_plan") or {}).get("risks"), "uncertainty": result.get("uncertainty")},
        "uncertainty": lambda: result.get("uncertainty"),
        "uncertainties": lambda: result.get("uncertainty"),
        "confirmations": lambda: result.get("confirmations"),
        "confirmationitems": lambda: result.get("confirmations"),
        "sources": lambda: result.get("sources"),
        "evidence": lambda: {"sources": result.get("sources"), "changes": result.get("changes"), "validation": result.get("validation")},
        "sourcelocators": lambda: result.get("sources"),
        "references": lambda: result.get("sources"),
    }
    if nk in aliases:
        return aliases[nk]()
    if "plan" in nk and not any(w in nk for w in ("candidate", "audit", "change", "select", "raw", "id")):
        return result.get("revised_plan")
    if "chang" in nk or "revision" in nk or "revisedlog" in nk:
        return result.get("changes")
    if "candidate" in nk or "compar" in nk or "rank" in nk or ("audit" in nk and "auditfields" not in nk):
        return result.get("candidate_audits")
    if "valid" in nk or "check" in nk or "verif" in nk or "feasib" in nk:
        return result.get("validation")
    if "confirm" in nk or "uncertain" in nk:
        return {"confirmations": result.get("confirmations"), "uncertainty": result.get("uncertainty")}
    if "source" in nk or "reference" in nk or "citation" in nk:
        return result.get("sources")
    if any(w in nk for w in ("resource", "contract", "budget", "cost", "time", "schedule", "constraint", "booking", "price")):
        return {"resource_contract": result.get("resource_contract"), "validation": result.get("validation")}
    if "risk" in nk or "exception" in nk or "anomal" in nk:
        return {"risks": (result.get("revised_plan") or {}).get("risks"), "uncertainty": result.get("uncertainty")}
    for k, v in result.items():
        if norm_key(k) == nk:
            return v
    return _MISS


def apply_output_contract(result, contract):
    if not contract:
        result.setdefault("output_contract_fields", {})
        result.setdefault("contract_mapping_notes", [])
        return result
    fields = _contract_fields(contract)
    mapped = {}
    notes = []
    for f, desc in fields.items():
        v = _pick_contract_value(norm_key(f), result)
        if v is _MISS:
            mapped[f] = None
            result.setdefault(f, None)
            notes.append({"field": f, "issue": "no automatic mapping; fill from actual case materials", "description": desc})
            result["uncertainty"].append("output_contract field %s could not be auto-mapped and is left null for manual completion" % f)
        else:
            mapped[f] = v
            if f not in result:
                result[f] = v
    result["output_contract_fields"] = mapped
    result["contract_mapping_notes"] = notes
    return result


def build_confirmations(ctx, plan, changes):
    items = []
    hazards = [r for r in ctx["resources"] if r.get("hazard")]
    if hazards:
        detail = "涉及有危害/生物安全标注的材料: " + "; ".join("%s: %s" % (r["id"], r["hazard"]) for r in hazards)
    else:
        detail = "按机构化学品、生物与设备安全规定审查方案；本方案不是安全批准文件"
    items.append({
        "category": "safety", "item": "实验安全审查", "detail": detail,
        "blocking_for_execution": True, "status": "requires_human_confirmation",
    })
    blob_parts = [str(ctx.get("objective") or "")]
    blob_parts += [str(r.get("name") or "") + " " + str(r.get("notes") or "") for r in ctx["resources"]]
    blob_parts += [str(s.get("title") or "") + " " + str(s.get("excerpt") or "") for s in ctx["sources"]]
    blob_parts += [c.get("name") or "" for c in plan.get("controls", [])]
    blob = " ".join(blob_parts).lower()
    if any(k in blob for k in ("human", "patient", "animal", "mouse", "mice", "rat", "donor", "primary cell", "人", "患者", "动物", "小鼠", "大鼠", "临床", "原代", "伦理")):
        items.append({
            "category": "ethics", "item": "生物样本来源与伦理审查确认",
            "detail": "方案涉及人体/动物来源材料或生物样本；需确认来源合法性、知情同意或伦理豁免与生物安全等级",
            "blocking_for_execution": True, "status": "requires_human_confirmation",
        })
    for e in plan.get("equipment", []):
        ee = _merge_equipment(e, ctx)
        if ee.get("available_effective_hours") is not None:
            det = "契约可用机时 %.1f h（available=%s, booked=%s）；需按预约窗口复核排期" % (
                ee["available_effective_hours"], ee.get("available_hours"), ee.get("booked_hours"))
        else:
            det = "输入未提供该设备排期；需确认可用机时、量程与校准状态"
        items.append({
            "category": "equipment_availability", "item": "%s 可用性与排期确认" % (ee.get("name") or ee.get("id")),
            "detail": det, "blocking_for_execution": True, "status": "requires_human_confirmation",
        })
    for c in plan.get("controls", []):
        if c.get("origin") or c.get("needs_confirmation"):
            items.append({
                "category": "expert", "item": "自动补充的对照需专家确认: %s" % c.get("name"),
                "detail": "该对照依据资源契约的 control_role 自动补入（origin=%s）；需确认浓度、材料与判读标准" % c.get("origin"),
                "blocking_for_execution": False, "status": "requires_human_confirmation",
            })
    snapped = [ch for ch in changes if ch.get("code") in ("P3", "P4", "P3/P4", "P1")]
    if snapped:
        items.append({
            "category": "expert", "item": "自动修正的参数需专家确认",
            "detail": "; ".join("%s: %s -> %s" % (ch["location"], ch["before"], ch["after"]) for ch in snapped),
            "blocking_for_execution": False, "status": "requires_human_confirmation",
        })
    items.append({
        "category": "planning_boundary", "item": "资源/价格/排期契约仅为组织方前瞻性规划输入",
        "detail": "不代表真实实验室、供应商报价、设备预订或安全/伦理批准；执行前必须重新核实",
        "blocking_for_execution": False, "status": "informational",
    })
    return items


def build_uncertainty(ctx, plan, changes, infeasible):
    out = []
    out.append("资源、价格与排期数字来自输入的前瞻性规划契约，不是实际实验室报价、设备预订或安全/伦理批准。")
    if not ctx["has_resource_contract"]:
        out.append("输入未提供可识别的资源/价格/排期契约；成本、库存与设备可用性未核实。")
    if ctx.get("budget_cap") is None:
        out.append("未提供预算上限；成本仅按已知单价估算，未做上限比较。")
    if ctx.get("time_cap_hours") is None:
        out.append("未提供时间上限；排期仅给出顺序估计，未做交期比较。")
    for a in ctx.get("assumptions", []):
        out.append("假设: " + a)
    if ctx.get("warnings"):
        for w in ctx["warnings"]:
            out.append("输入提示: " + w)
    if any(m.get("per_sample_qty") is not None for m in plan.get("materials", [])):
        out.append("材料用量按全部样本均一计费；分层或条件特异的用量需按最终设计另行核对。")
    missing_basis = [p["name"] for p in plan.get("parameters", []) if not p.get("basis")]
    if missing_basis:
        out.append("参数缺少来源依据: " + ", ".join(missing_basis))
    for inf in infeasible:
        out.append("不可行约束: %s %s" % (inf.get("location"), inf.get("detail")))
    if any(ch.get("needs_confirmation") for ch in changes):
        out.append("自动修订包含需人工确认的变更（单位推断、参数吸附、对照补充或样本量推导）。")
    seen = set()
    uniq = []
    for s in out:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def skeleton_plan():
    return {
        "schema": PLAN_SCHEMA, "plan_id": "skeleton", "version": 1, "title": None,
        "hypothesis": [], "variables": [], "controls": [], "equipment": [], "materials": [],
        "steps": [], "parameters": [], "risks": [], "sample_size": None, "min_samples": None,
        "source_path": "", "extra_fields": [], "needs_input": True,
    }


def _ctx_summary(ctx):
    return {
        "top_level_keys": ctx["top_level_keys"],
        "objective": ctx["objective"],
        "budget_cap": ctx["budget_cap"], "budget_cap_key": ctx["budget_cap_key"],
        "time_cap_hours": ctx["time_cap_hours"], "time_cap_key": ctx["time_cap_key"],
        "currency": ctx["currency"], "min_samples": ctx["min_samples"],
        "has_resource_contract": ctx["has_resource_contract"],
        "resource_count": len(ctx["resources"]),
        "domains": {k: v["values"] for k, v in ctx["domains"].items()},
        "domain_sources": {k: v["source"] for k, v in ctx["domains"].items()},
        "source_count": len(ctx["sources"]),
        "output_contract_fields": list(_contract_fields(ctx["output_contract"]).keys()) if ctx["output_contract"] else [],
        "assumptions": ctx["assumptions"], "warnings": ctx["warnings"],
    }


def _summary_text(result):
    sel = result.get("selected_candidate") or {}
    rp = result.get("revised_plan") or {}
    val = result.get("validation") or {}
    fe = val.get("feasibility") or {}
    parts = []
    if result.get("status") == "failed":
        return "输入处理失败: %s" % (result.get("error") or "unknown")
    parts.append("状态=%s" % result.get("status"))
    if sel:
        parts.append("选中候选=%s（原始分 %s）" % (sel.get("plan_id"), sel.get("raw_score")))
    if rp:
        parts.append("修订方案=%s v%s，样本量=%s" % (rp.get("plan_id"), rp.get("version"), rp.get("sample_size")))
    if fe:
        cost = fe.get("cost") or {}
        tm = fe.get("time") or {}
        parts.append("成本=%s/%s，时长=%s h/%s h" % (cost.get("total"), cost.get("budget_cap"), tm.get("total_hours"), tm.get("time_cap_hours")))
    parts.append("修订后得分=%s，剩余缺陷=%d" % (val.get("rubric_score"), len(val.get("remaining_defects") or [])))
    return "；".join(parts)


def solve_case(case):
    ctx = extract_context(case)
    result = {
        "case_id": ctx["case_id"],
        "status": "partial",
        "objective": ctx["objective"],
        "inputs_observed": _ctx_summary(ctx),
        "sources": ctx["sources"],
        "resource_contract": {
            "has_resource_contract": ctx["has_resource_contract"],
            "budget_cap": ctx["budget_cap"], "budget_cap_key": ctx["budget_cap_key"],
            "time_cap_hours": ctx["time_cap_hours"], "time_cap_key": ctx["time_cap_key"],
            "currency": ctx["currency"], "min_samples": ctx["min_samples"],
            "resources": ctx["resources"],
            "assumptions": ctx["assumptions"],
        },
        "domains": {k: {"values": v["values"], "unit": v["unit"], "source": v["source"]} for k, v in ctx["domains"].items()},
        "candidate_audits": [],
        "selected_candidate": None,
        "revised_plan": None,
        "changes": [],
        "validation": {},
        "confirmations": [],
        "uncertainty": [],
        "output_contract_fields": {},
        "contract_mapping_notes": [],
        "generated_by": {"skill": "experiment-plans", "tool": "plan_tool.py", "version": TOOL_VERSION, "schema": RESULT_SCHEMA},
    }

    found = find_candidate_plans(case)
    if not found:
        result["status"] = "needs_input"
        result["revised_plan"] = skeleton_plan()
        result["validation"] = {
            "rubric_score": 0,
            "element_status": {el: "missing" for el in ELEMENTS},
            "remaining_defects": [{"code": "I0", "element": "all", "severity": "major", "location": "case", "message": "no candidate plan detected in case input"}],
            "feasibility": None, "checks": {}, "infeasible": [],
        }
        result["confirmations"] = [{
            "category": "input", "item": "未在输入中识别到候选实验方案",
            "detail": "需要按 schema.md 的方案字段提供至少一个候选（hypothesis/variables/controls/steps/parameters/equipment/materials/risks），或由执行 Agent 依据材料生成后再审计",
            "blocking_for_execution": True, "status": "requires_input",
        }]
        result["uncertainty"] = ["未识别到候选方案对象；仅输出规范骨架，未编造方案内容。"]
        result["summary"] = "状态=needs_input；未识别到候选方案，输出骨架。"
        apply_output_contract(result, ctx["output_contract"])
        return result

    normalized = []
    seen_ids = {}
    for idx, (path, raw) in enumerate(found):
        p = normalize_plan(raw, path, idx)
        pid = p["plan_id"]
        if pid in seen_ids:
            seen_ids[pid] += 1
            p["plan_id"] = "%s-%d" % (pid, seen_ids[pid])
        else:
            seen_ids[pid] = 1
        normalized.append(p)

    audits = []
    for p in normalized:
        defects = audit_plan(p, ctx)
        status, score = summarize(defects, p)
        feas = feasibility(p, ctx)
        counts = {"blocking": 0, "major": 0, "minor": 0}
        for d in defects:
            counts[d["severity"]] = counts.get(d["severity"], 0) + 1
        audits.append({
            "plan_id": p["plan_id"],
            "source_path": p["source_path"],
            "version": p["version"],
            "score": score,
            "element_status": status,
            "defect_counts": counts,
            "defects": defects,
            "feasibility_summary": {
                "sample_size": feas["sample_size"],
                "cost_total": feas["cost"]["total"],
                "budget_cap": ctx["budget_cap"],
                "time_hours": feas["time"]["total_hours"],
                "time_cap_hours": ctx["time_cap_hours"],
                "max_n": feas["max_n"],
                "binding": feas["binding"],
                "within_budget": feas["cost"]["within_budget"],
                "within_time_cap": feas["time"]["within_cap"],
            },
        })
    result["candidate_audits"] = audits

    best_i = max(range(len(audits)), key=lambda i: (audits[i]["score"], -i))
    best_plan = normalized[best_i]
    result["selected_candidate"] = {
        "plan_id": best_plan["plan_id"],
        "raw_score": audits[best_i]["score"],
        "reason": "highest rubric score among candidate plans before revision; ties resolved by earliest candidate",
        "ranking": [{"plan_id": a["plan_id"], "score": a["score"]} for a in sorted(audits, key=lambda a: (-a["score"], [x["plan_id"] for x in audits].index(a["plan_id"])))],
    }

    revised, changes, infeasible = revise_plan(best_plan, ctx)
    if best_plan.get("plan_id") is not None:
        revised["plan_id"] = revised["plan_id"]
    rem_defects = audit_plan(revised, ctx)
    rem_status, rem_score = summarize(rem_defects, revised)
    feas = feasibility(revised, ctx)

    blocked = any(d["severity"] in ("major", "blocking") for d in rem_defects) or bool(infeasible)
    if not ctx["has_resource_contract"]:
        blocked = True
    status = "partial" if blocked else "complete"

    param_dom_ok = True
    param_rng_ok = True
    for p in revised["parameters"]:
        dom = lookup_domain(ctx, p["name"])
        if dom is not None and p.get("value") is not None and not _value_in_domain(p["value"], dom["values"]):
            param_dom_ok = False
        eq = _param_equipment(revised, ctx, p)
        if eq and eq.get("range") and p.get("value") is not None:
            num = to_number(p["value"]) if not isinstance(p["value"], (int, float)) else p["value"]
            if num is not None and not (eq["range"][0] - 1e-9 <= float(num) <= eq["range"][1] + 1e-9):
                param_rng_ok = False
    checks = {
        "budget_within_cap": feas["cost"]["within_budget"],
        "time_within_cap": feas["time"]["within_cap"],
        "equipment_hours_ok": all(line.get("within_hours") is not False for line in feas["equipment"]),
        "equipment_available": all(line.get("contract_status") != "unavailable" for line in feas["equipment"]),
        "stock_ok": all(sl.get("sufficient") is not False for sl in feas["stock"]),
        "parameters_in_domain": param_dom_ok,
        "parameters_in_device_range": param_rng_ok,
        "controls_negative": any(c.get("type") == "negative" for c in revised["controls"]),
        "controls_positive": any(c.get("type") == "positive" for c in revised["controls"]),
        "risks_have_criterion_and_fallback": bool(revised["risks"]) and all(r.get("criterion") and r.get("action") for r in revised["risks"]),
        "sample_size_present": revised.get("sample_size") is not None,
        "auto_changes": len([c for c in changes if c.get("auto_fixed")]),
    }
    result["revised_plan"] = revised
    result["changes"] = changes
    result["validation"] = {
        "rubric_score": rem_score,
        "element_status": rem_status,
        "remaining_defects": rem_defects,
        "feasibility": _feas_summary(feas),
        "checks": checks,
        "infeasible": infeasible,
    }
    result["confirmations"] = build_confirmations(ctx, revised, changes)
    result["uncertainty"] = build_uncertainty(ctx, revised, changes, infeasible)
    result["status"] = status
    result["summary"] = _summary_text(result)
    apply_output_contract(result, ctx["output_contract"])
    return result


def failed_result(case_id, message):
    return {
        "case_id": case_id,
        "status": "failed",
        "error": message,
        "objective": None,
        "inputs_observed": {},
        "sources": [],
        "resource_contract": {},
        "domains": {},
        "candidate_audits": [],
        "selected_candidate": None,
        "revised_plan": None,
        "changes": [],
        "validation": {"rubric_score": 0, "element_status": {}, "remaining_defects": [], "feasibility": None, "checks": {}, "infeasible": []},
        "confirmations": [],
        "uncertainty": [message],
        "output_contract_fields": {},
        "contract_mapping_notes": [],
        "summary": "状态=failed；" + message,
        "generated_by": {"skill": "experiment-plans", "tool": "plan_tool.py", "version": TOOL_VERSION, "schema": RESULT_SCHEMA},
    }


# ---------------------------------------------------------------------------
# independent verification


def verify_result(result, case):
    errors = []
    checks = []
    ctx = extract_context(case)
    if not isinstance(result, dict):
        return {"ok": False, "checks": [], "errors": ["result is not a JSON object"]}
    if ctx["case_id"] is not None and str(result.get("case_id")) != str(ctx["case_id"]):
        errors.append("case_id mismatch: result=%s input=%s" % (result.get("case_id"), ctx["case_id"]))
    checks.append({"name": "case_id", "ok": not errors})
    if result.get("status") == "failed":
        checks.append({"name": "status_failed", "ok": True})
        return {"ok": not errors, "checks": checks, "errors": errors}
    fields = _contract_fields(ctx["output_contract"]) if ctx["output_contract"] else {}
    missing_fields = [f for f in fields if f not in result]
    if missing_fields:
        errors.append("output_contract fields missing from result: " + ", ".join(missing_fields))
    checks.append({"name": "output_contract_fields", "ok": not missing_fields, "fields": list(fields.keys())})
    plan = result.get("revised_plan")
    if not isinstance(plan, dict):
        errors.append("revised_plan missing")
        return {"ok": False, "checks": checks, "errors": errors}
    missing_keys = [k for k in ("hypothesis", "variables", "controls", "equipment", "materials", "steps", "parameters", "risks") if k not in plan]
    if missing_keys:
        errors.append("revised_plan missing elements: " + ", ".join(missing_keys))
    checks.append({"name": "plan_six_elements", "ok": not missing_keys})
    if result.get("status") == "needs_input":
        checks.append({"name": "needs_input_skeleton", "ok": plan.get("needs_input") is True})
        return {"ok": not errors, "checks": checks, "errors": errors}

    try:
        norm = normalize_plan(plan, ("revised_plan",), 0)
    except Exception as exc:  # pragma: no cover - defensive
        errors.append("cannot normalize revised_plan: %s" % exc)
        return {"ok": False, "checks": checks, "errors": errors}
    # keep canonical fields that normalization might drop (origin flags etc.)
    norm["controls"] = plan.get("controls", norm["controls"])
    norm["parameters"] = plan.get("parameters", norm["parameters"])
    norm["materials"] = plan.get("materials", norm["materials"])
    norm["equipment"] = plan.get("equipment", norm["equipment"])
    norm["sample_size"] = plan.get("sample_size")
    norm["min_samples"] = plan.get("min_samples")
    feas = feasibility(norm, ctx)

    if ctx["budget_cap"] is not None and feas["cost"]["complete"] and feas["cost"]["total"] is not None:
        ok = feas["cost"]["total"] <= ctx["budget_cap"] + 1e-6
        checks.append({"name": "budget", "ok": ok, "total": feas["cost"]["total"], "cap": ctx["budget_cap"]})
        if not ok:
            errors.append("revised plan cost %.2f exceeds budget cap %.2f" % (feas["cost"]["total"], ctx["budget_cap"]))
    if ctx["time_cap_hours"] is not None and feas["time"]["complete"] and feas["time"]["total_hours"] is not None:
        ok = feas["time"]["total_hours"] <= ctx["time_cap_hours"] + 1e-9
        checks.append({"name": "time", "ok": ok, "hours": feas["time"]["total_hours"], "cap": ctx["time_cap_hours"]})
        if not ok:
            errors.append("revised plan duration %.2f h exceeds cap %.2f h" % (feas["time"]["total_hours"], ctx["time_cap_hours"]))
    for line in feas["equipment"]:
        if line.get("within_hours") is False:
            errors.append("equipment %s usage %.2f h exceeds available %.2f h" % (line.get("id"), line.get("usage_hours_at_n"), line.get("available_effective_hours")))
        if line.get("contract_status") == "unavailable":
            errors.append("equipment %s is unavailable in contract" % line.get("id"))
    checks.append({"name": "equipment", "ok": all(line.get("within_hours") is not False and line.get("contract_status") != "unavailable" for line in feas["equipment"])})
    bad_stock = [sl for sl in feas["stock"] if sl.get("sufficient") is False]
    if bad_stock:
        for sl in bad_stock:
            errors.append("material %s required %.3f exceeds stock %.3f" % (sl["id"], sl["required_at_n"], sl["stock"]))
    checks.append({"name": "stock", "ok": not bad_stock})
    bad_dom = []
    bad_rng = []
    for p in norm["parameters"]:
        dom = lookup_domain(ctx, p["name"])
        if dom is not None and p.get("value") is not None and not _value_in_domain(p["value"], dom["values"]):
            bad_dom.append("%s=%s not in %s" % (p["name"], p.get("value"), dom["values"]))
        eq = _param_equipment(norm, ctx, p)
        if eq and eq.get("range") and p.get("value") is not None:
            num = to_number(p["value"]) if not isinstance(p["value"], (int, float)) else p["value"]
            if num is not None and not (eq["range"][0] - 1e-9 <= float(num) <= eq["range"][1] + 1e-9):
                bad_rng.append("%s=%s outside [%s,%s]" % (p["name"], p["value"], eq["range"][0], eq["range"][1]))
    if bad_dom:
        errors.extend("parameter domain violation: " + x for x in bad_dom)
    if bad_rng:
        errors.extend("parameter device-range violation: " + x for x in bad_rng)
    checks.append({"name": "parameter_domains", "ok": not bad_dom, "violations": bad_dom})
    checks.append({"name": "parameter_device_ranges", "ok": not bad_rng, "violations": bad_rng})
    ss_dom = lookup_sample_size_domain(ctx)
    if ss_dom is not None and norm["sample_size"] is not None and not _value_in_domain(norm["sample_size"], ss_dom["values"]):
        errors.append("sample_size %s not in finite domain %s" % (norm["sample_size"], ss_dom["values"]))
    checks.append({"name": "sample_size_domain", "ok": not (ss_dom is not None and norm["sample_size"] is not None and not _value_in_domain(norm["sample_size"], ss_dom["values"]))})
    if result.get("status") == "complete":
        rem = audit_plan(norm, ctx)
        majors = [d for d in rem if d["severity"] in ("major", "blocking")]
        if majors:
            errors.append("status=complete but revised plan has %d major/blocking defects: %s" % (len(majors), ", ".join(sorted({d["code"] for d in majors}))))
        checks.append({"name": "status_consistency", "ok": not majors})
    return {"ok": not errors, "checks": checks, "errors": errors}
