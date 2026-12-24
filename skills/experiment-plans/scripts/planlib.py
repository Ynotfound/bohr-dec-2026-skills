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
UNAVAILABLE_STATUSES = {"unavailable", "maintenance", "out_of_service", "outofservice", "down", "broken", "inactive", "retired", "decommissioned"}
MATERIAL_UNAVAILABLE = {"unavailable", "out_of_stock", "outofstock", "discontinued", "expired", "depleted", "recalled", "quarantined"}
OUTPUT_SEGMENTS = {"outputcontract", "outputschema", "requiredoutput", "requiredoutputfields",
                   "resultcontract", "requiredfields", "outputfields", "responsecontract", "resultfields"}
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


def soft_key(key):
    return re.sub(r"[\s_\-./]+", "", str(key).strip().lower())


def norm_status(value):
    if value is None:
        return None
    return re.sub(r"[\s\-]+", "_", str(value).strip().lower())


def _value_like_text(value):
    if not isinstance(value, str):
        return True
    s = value.strip()
    if not s or len(s) > 48:
        return False
    if re.search(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", s) or re.search(r"\d{1,2}:\d{2}", s):
        return False
    lead = (r"(?:[<>=≤≥~≈]{1,2}\s*)?"
            r"(?:(?:at\s+most|no\s+more\s+than|not\s+(?:to\s+)?exceed(?:ing)?|up\s+to|max(?:imum)?|"
            r"cap(?:ped)?\s+at|limit(?:ed)?\s+(?:to|of)|within|under|below|"
            r"不超过|不多于|不高于|最多|至多|上限|预算|约|大约)\s*)?")
    cur_pre = r"(?:(?:[$¥€£]|usd|cny|rmb|eur|gbp|us\$)\s*)?"
    num = r"-?\d[\d,]*(?:\.\d+)?"
    unit = (r"(?:\s*(?:usd|cny|rmb|eur|gbp|dollars?|yuan|元|美元|人民币|小时|h|hrs?|hours?|天|days?|day|"
            r"min|mins|minutes?|samples?|replicates?|wells?|plates?|%)"
            r"(?:\s*/\s*(?:sample|well|plate|day|hour|h|样本|孔|板|天|小时))?)?")
    tail_word = (r"(?:in\s+total|total|or\s+less|or\s+fewer|max(?:imum)?|cap|limit|budget|approx(?:imately)?|"
                 r"含税|不含税|税后|税前|总计|合计|上限|以内|以下|左右|约)")
    tail = (r"(?:\s*" + tail_word + r")*(?:\s*\([^()]{0,20}\))?(?:\s*" + tail_word + r")*\s*")
    return bool(re.fullmatch(lead + cur_pre + num + unit + tail, s, re.I))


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
    if isinstance(value, dict):
        mins = get_field(value, "minutes", "min", "mins")
        if mins is not None:
            return parse_minutes(mins)
        hrs = get_field(value, "hours", "h", "hrs", "hour")
        if hrs is not None:
            m = parse_minutes(hrs)
            if m is not None and not (isinstance(hrs, str) and re.search(r"(?:min|minute|分钟)", hrs.strip().lower())):
                return m * 60.0
            return m
        for kk in ("value", "duration", "amount"):
            if get_field(value, kk) is not None:
                return parse_minutes(get_field(value, kk))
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
        if rest.startswith(("d", "day", "天")):
            return num * 1440.0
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
    price = to_number(get_field(raw, "price", "unit_price", "unit_cost", "cost", "rate", "per_hour",
                                  "price_per_hour", "hourly_rate", "hourly_cost", "cost_per_hour", "fee",
                                  "unit_price_usd", "unit_cost_usd", "rate_usd", "hourly_rate_usd",
                                  "price_usd", "cost_usd", "rate_per_hour", "price_per_hour_usd",
                                  "cost_per_hour_usd", "usd_per_hour", "price_per_day", "day_rate",
                                  "daily_rate", "cost_per_day", "rate_per_day", "usd_per_day"))
    price_unit = get_field(raw, "price_unit", "pricing", "billing", "billing_unit", "charge_unit", "unit_note")
    kind = get_field(raw, "kind", "type", "category")
    named = "%s %s" % (rid, name)
    has_equip_keys = any(
        get_field(raw, k) is not None
        for k in ("range", "measurement_range", "operating_range", "working_range", "wavelength_range",
                  "available_hours", "hours_available", "booked_hours", "capacity_hours", "model",
                  "bookings", "slots", "reservations", "rate_per_hour", "price_per_hour",
                  "price_per_day", "daily_rate", "day_rate", "hours_per_day")
    )
    if not kind:
        if has_equip_keys or re.search(r"equipment|device|reader|incubator|centrifuge|pump|microscope|spectrometer|chromatograph|instrument|仪|设备|孵育器|移液器|离心机|检测仪", named, re.I):
            kind = "equipment"
        else:
            kind = "material"
    kind = str(kind).lower()
    if any(w in kind for w in ("equip", "device", "instrument", "apparatus", "hardware", "设备", "仪器")):
        kind = "equipment"
    elif any(w in kind for w in ("material", "reagent", "consum", "supply", "supplies", "chemical", "试剂", "耗材", "材料")):
        kind = "material"
    if price_unit is None and any(
            "perday" in norm_key(k) or "daily" in norm_key(k) or "dayrate" in norm_key(k)
            for k in raw.keys() if isinstance(raw, dict)):
        price_unit = "per_day"
    if price_unit is None and (kind == "equipment" and price is not None):
        price_unit = "per_hour"
    if price_unit is None and any(
            norm_key(k) == "rate" or "perhour" in norm_key(k) or "hourly" in norm_key(k)
            for k in raw.keys() if isinstance(raw, dict)):
        price_unit = "per_hour"
    stock = to_number(get_field(raw, "stock", "inventory", "qty_available", "remaining", "on_hand", "available_qty",
                               "quantity", "stock_qty", "stock_quantity", "quantity_available", "count_available",
                               "units_available", "remaining_qty", "remaining_stock"))
    avail = to_number(get_field(raw, "available_hours", "hours_available", "capacity_hours", "weekly_hours",
                               "total_available_hours", "usable_hours", "available", "capacity",
                               "available_capacity_hours", "operational_hours", "total_hours"))
    booked_field = to_number(get_field(raw, "booked_hours", "booked", "reserved_hours", "used_hours", "hours_booked",
                                       "occupied_hours", "busy_hours", "booking_hours")) or 0.0
    bookings = get_field(raw, "bookings", "slots", "reservations", "booking_slots", "booked_slots", "reserved_slots")
    booking_sum = 0.0
    if isinstance(bookings, list):
        for b in bookings:
            if isinstance(b, dict):
                h = to_number(get_field(b, "hours", "duration_hours", "duration"))
                if h is None:
                    h = _clock_hours(get_field(b, "start", "from", "start_time", "begin"),
                                     get_field(b, "end", "to", "end_time", "finish"))
                if h is not None:
                    booking_sum += float(h)
            elif isinstance(b, (int, float)) and not isinstance(b, bool):
                booking_sum += float(b)
    elif isinstance(bookings, dict):
        h = to_number(get_field(bookings, "hours", "total_hours", "duration_hours"))
        if h is not None:
            booking_sum += float(h)
    booked = max(booked_field, booking_sum)
    status = norm_status(get_field(raw, "status", "availability", "state"))
    rng = parse_range(get_field(raw, "range", "measurement_range", "operating_range", "working_range", "wavelength_range", "capacity_range"))
    avail_eff = None
    if avail is not None:
        avail_eff = max(0.0, float(avail) - float(booked))
    res = {
        "id": str(rid),
        "name": str(name),
        "kind": kind,
        "model": get_field(raw, "model", "specification", "spec", "catalog", "model_number"),
        "price": price,
        "price_unit": str(price_unit) if price_unit else None,
        "unit": get_field(raw, "unit", "units", "uom"),
        "stock": stock,
        "available_hours": avail,
        "booked_hours": booked if (avail is not None or booked) else None,
        "booking_hours_from_slots": booking_sum if booking_sum else None,
        "available_effective_hours": avail_eff,
        "range": rng,
        "range_unit": get_field(raw, "range_unit", "range_units", "measurement_unit"),
        "status": status,
        "substitute": get_field(raw, "substitute", "alternative", "replacement", "replace_with", "backup", "alt", "alternatives"),
        "aliases": get_field(raw, "aliases", "alias") or [],
        "control_role": get_field(raw, "control_role", "role", "control_type", "control_role_type"),
        "control_purpose": get_field(raw, "control_purpose", "purpose", "control_note"),
        "hazard": get_field(raw, "hazard", "hazard_note", "safety", "ppe"),
        "notes": get_field(raw, "notes", "note", "description", "comment"),
        "hours_per_day": to_number(get_field(raw, "hours_per_day", "hours_per_day_lab", "day_hours")),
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
    plan_owned = set()
    for _p, raw_plan in find_candidate_plans(case):
        if isinstance(raw_plan, dict):
            plan_owned.add(id(raw_plan))
            for _sp, sub in walk(raw_plan):
                if isinstance(sub, (dict, list)):
                    plan_owned.add(id(sub))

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
        if any(norm_key(seg) in OUTPUT_SEGMENTS for seg in path):
            continue
        if id(obj) in plan_owned:
            continue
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
                    al = get_field(item, "allowed", "allowed_values", "values", "domain", "levels",
                                   "options", "choices", "finite_values", "valid_values", "domain_values",
                                   "permitted_values", "enum")
                    if nm is not None and isinstance(al, list) and al:
                        ctx["domains"][str(nm)] = {
                            "key": str(nm), "values": list(al),
                            "unit": get_field(item, "unit", "units"),
                            "source": "/".join(path) or "domains",
                        }


def _scan_sources(case, ctx):
    body_keys = ("quote", "text", "excerpt", "snippet", "content", "passage", "finding", "findings",
                 "summary", "abstract", "claim", "key_point", "key_points")
    loc_keys = ("locator", "location", "page", "pages", "path", "lines", "line", "section", "url", "uri",
                "file", "figure", "table", "paragraph", "doi", "citation")
    source_containers = {"sources", "source", "references", "reference", "refs", "ref", "evidence",
                         "citations", "citation", "literature", "documents", "document", "attachments",
                         "attachment", "bibliography", "excerpts", "excerpt", "notes", "casenotes"}
    source_words = ("source", "reference", "evidence", "citation", "literature", "document", "attachment",
                    "bibliography", "excerpt")
    excluded_segments = {"outputcontract", "outputschema", "requiredoutput", "requiredoutputfields",
                         "resultcontract", "requiredfields", "outputfields", "resources", "resourcecontract",
                         "domains", "parameterdomains", "resourcetables", "plans", "candidates",
                         "candidateplans", "plan", "contract", "constraints", "budget", "schedule"}
    plan_objects = set()
    for _p, raw in find_candidate_plans(case):
        if isinstance(raw, dict):
            plan_objects.add(id(raw))
            for _sp, sub in walk(raw):
                if isinstance(sub, dict):
                    plan_objects.add(id(sub))
    strict_containers = {"sources", "source", "references", "reference", "refs", "ref", "evidence",
                         "citations", "citation", "literature", "documents", "document", "attachments",
                         "attachment", "bibliography", "excerpts", "excerpt"}
    seen = set()

    def add_plain_source(text, path, fallback_id=None):
        s = str(text).strip()
        if not s:
            return
        key = (str(fallback_id) if fallback_id is not None else s[:60], "/".join(path))
        if key in seen:
            return
        seen.add(key)
        ctx["sources"].append({
            "id": str(fallback_id) if fallback_id is not None else "src-%d" % (len(ctx["sources"]) + 1),
            "title": None,
            "locator": "/".join(path),
            "excerpt": s[:800],
            "quote": s[:4000],
            "locator_path": "/".join(path),
            "fields": [],
        })

    def add_source(item, path, fallback_id=None):
        if not isinstance(item, dict):
            return
        if get_field(item, "price", "unit_price", "stock", "available_hours") is not None:
            return
        ident = get_field(item, "id", "source_id", "ref", "name", "title")
        if ident is None:
            ident = fallback_id
        loc = get_field(item, *loc_keys)
        body = get_field(item, *body_keys)
        if isinstance(body, list):
            body = " | ".join(str(x) for x in body if isinstance(x, (str, int, float)))
        if isinstance(loc, (int, float)) and not isinstance(loc, bool):
            loc = str(loc)
        if ident is None and loc is None and body is None:
            return
        if body is None and loc is None:
            return
        key = (str(ident), "/".join(path))
        if key in seen:
            return
        seen.add(key)
        src = {
            "id": str(ident) if ident is not None else "src-%d" % (len(ctx["sources"]) + 1),
            "title": get_field(item, "title", "name", "label"),
            "locator": loc if isinstance(loc, str) else (json.dumps(loc, ensure_ascii=False) if loc is not None else None),
            "excerpt": (str(body)[:800] if body is not None else None),
            "quote": str(body)[:4000] if body is not None else None,
            "locator_path": "/".join(path),
            "fields": sorted(str(x) for x in item.keys()),
        }
        ctx["sources"].append(src)

    for path, obj in walk(case):
        seg_norm = [norm_key(x) for x in path]
        if any(s in excluded_segments for s in seg_norm):
            continue
        if isinstance(obj, list):
            plain_ok = bool(seg_norm) and (seg_norm[-1] in strict_containers or any(w in seg_norm[-1] for w in source_words))
            for item in obj:
                if isinstance(item, dict) and not looks_like_plan(item) and id(item) not in plan_objects:
                    add_source(item, path)
                elif plain_ok and isinstance(item, str) and len(item.strip()) >= 8:
                    add_plain_source(item, path)
        elif isinstance(obj, dict):
            if looks_like_plan(obj) or id(obj) in plan_objects:
                continue
            last_seg = seg_norm[-1] if seg_norm else ""
            in_source_container = bool(last_seg) and (last_seg in source_containers
                                                     or any(w in last_seg for w in source_words))
            for k, v in obj.items():
                if (in_source_container and isinstance(v, str) and len(v.strip()) >= 8
                        and norm_key(k) not in {"note", "notes", "comment", "comments", "description",
                                                "instructions", "usage", "howto"}):
                    add_plain_source(v, path + (str(k),), fallback_id=str(k))
                    continue
                if not isinstance(v, dict) or looks_like_plan(v) or id(v) in plan_objects:
                    continue
                if get_field(v, "price", "unit_price", "stock", "available_hours") is not None:
                    continue
                loc = get_field(v, *loc_keys)
                body = get_field(v, *body_keys)
                if body is None and loc is None:
                    continue
                has_ident = get_field(v, "id", "source_id", "ref", "title", "doi", "citation") is not None
                if in_source_container or (loc is not None and (body is not None or has_ident)):
                    add_source(v, path + (str(k),), fallback_id=str(k))


def _apply_resource_tables(case, ctx):
    """Attach separate price tables / booking tables / per-day rates to resources."""
    idx = ctx["resource_index"]
    booking_hours = {}

    def _res_for(key):
        if key is None:
            return None
        res = idx.get(norm_key(key))
        if res is not None:
            return res
        sk = soft_key(key)
        for r in ctx["resources"]:
            names = [r.get("id"), r.get("name")] + list(r.get("aliases") or [])
            if any(soft_key(x) == sk for x in names if x):
                return r
        return None
    for path, obj in walk(case):
        if any(norm_key(seg) in OUTPUT_SEGMENTS for seg in path):
            continue
        last = norm_key(path[-1]) if path else ""
        if isinstance(obj, dict) and (last in {"price", "prices", "pricelist", "unitprices", "unitprice", "priceschedule",
                                              "costs", "costtable", "unitcosts", "unitcost", "pricetable", "pricing",
                                              "fees", "rates", "resourceprices", "ratecard", "hourlyrates", "dayrates",
                                              "pricingtable", "costlist", "pricemap"}
                                      or last.endswith("pricelist") or last.endswith("prices") or last.endswith("pricetable")
                                      or last.endswith("ratecard")):
            for k, v in obj.items():
                res = _res_for(k)
                if res is None:
                    continue
                pu = None
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    price = float(v)
                elif isinstance(v, dict):
                    price = to_number(get_field(v, "price", "unit_price", "unit_cost", "value", "amount", "rate",
                                                  "hourly_rate", "price_per_hour", "cost_per_hour", "hourly_rate_usd"))
                    pu = get_field(v, "price_unit", "pricing", "billing", "unit")
                elif isinstance(v, str):
                    price = to_number(v)
                else:
                    continue
                if price is None:
                    continue
                if res.get("price") is None:
                    res["price"] = price
                elif abs(float(res["price"]) - float(price)) > 1e-9:
                    ctx["warnings"].append("conflicting price for %s: resource entry %s vs price table %s; kept resource entry" % (res["id"], res["price"], price))
                if res.get("price_unit") is None and pu:
                    res["price_unit"] = str(pu)
        if isinstance(obj, dict) and ("booking" in last or "reserv" in last or last in {"schedule", "calendar", "occupancy"}):
            for k, v in obj.items():
                res = _res_for(k)
                if res is None:
                    continue
                entries = v if isinstance(v, list) else [v]
                for b in entries:
                    h = None
                    if isinstance(b, (int, float)) and not isinstance(b, bool):
                        h = float(b)
                    elif isinstance(b, dict):
                        h = to_number(get_field(b, "hours", "duration_hours", "duration"))
                        if h is None:
                            h = _clock_hours(get_field(b, "start", "from", "start_time", "begin"),
                                             get_field(b, "end", "to", "end_time", "finish"))
                    if h is not None:
                        key = norm_key(res["id"])
                        booking_hours[key] = booking_hours.get(key, 0.0) + float(h)
        if isinstance(obj, list) and ("booking" in last or "reserv" in last or "schedule" in last or "slots" in last
                                      or last in {"calendar", "occupancy"}):
            for b in obj:
                if not isinstance(b, dict):
                    continue
                ref = get_field(b, "resource_id", "equipment_id", "resource", "item_id", "id", "name", "equipment",
                                "device", "resource_name", "equipment_name")
                res = _res_for(ref)
                if res is None:
                    continue
                h = to_number(get_field(b, "hours", "duration_hours", "duration"))
                if h is None:
                    h = _clock_hours(get_field(b, "start", "from", "start_time", "begin"),
                                     get_field(b, "end", "to", "end_time", "finish"))
                if h is not None:
                    key = norm_key(res["id"])
                    booking_hours[key] = booking_hours.get(key, 0.0) + float(h)
    if booking_hours:
        touched = False
        for r in ctx["resources"]:
            extra = booking_hours.get(norm_key(r["id"]))
            if extra is None:
                continue
            old = float(r.get("booked_hours") or 0.0)
            new_b = max(old, extra)
            if abs(new_b - old) > 1e-9:
                r["booked_hours"] = new_b
                if r.get("available_hours") is not None:
                    r["available_effective_hours"] = max(0.0, float(r["available_hours"]) - new_b)
                touched = True
        if touched:
            ctx["assumptions"].append("device booked hours use max(booked_hours, separate booking entries total) as a conservative reading")
    for r in ctx["resources"]:
        pu = (r.get("price_unit") or "").lower()
        if r.get("price") is not None and any(w in pu for w in ("day", "天")):
            hpd = r.get("hours_per_day") or 8.0
            try:
                hpd = float(hpd)
            except (TypeError, ValueError):
                hpd = 8.0
            if hpd > 0:
                r["price"] = round(float(r["price"]) / hpd, 6)
                r["price_unit"] = "per_hour"
                ctx["assumptions"].append("device %s price per day converted to hourly rate using %.1f h/day" % (r["id"], hpd))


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

    budget_keys = {"budget", "budgetcap", "maxbudget", "budgetlimit", "totalbudget", "costcap", "maxcost",
                   "budgetusd", "budgetcny", "budgeteur", "costlimit", "budgetmax", "totalcostcap", "maxcostusd",
                   "maxbudgetusd", "budgetamount", "costbudget", "budgettotal", "totalbudgetusd",
                   "maxtotalcostusd", "maxtotalcost", "totalcostlimit", "maxspend", "spendcap", "spendlimit",
                   "costceiling", "maxexpense", "expensecap", "maxlabcost", "labcostcap", "budgetcapusd"}
    time_keys = {"timecap", "timecaphours", "deadlinehours", "maxhours", "hourscap", "labhours", "totalhours",
                 "timelimit", "timelimithours", "durationlimit", "timebudgethours", "timebudget", "timewindowhours",
                 "timewindow", "maxdurationhours", "deadline", "maxtimehours", "maxlabhours", "hourslimit",
                 "deadlinedays", "maxdays", "labdays", "durationdays", "timelimitdays", "maxtimehours",
                 "projectdays", "workingdays", "experimentdays", "maxlabdays"}
    time_param_exclude = ("minute", "second", "incubat", "cycle", "reaction", "persample", "perwell",
                          "perread", "perscan", "perwash", "wash", "step", "interval", "timeout",
                          "cooldown", "delay", "read", "scan", "centrifug", "mix", "settle", "wait",
                          "perplate", "perunit", "min", "sec", "ms")
    for path, obj in walk(case):
        if any(norm_key(seg) in OUTPUT_SEGMENTS for seg in path):
            continue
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
            obj_keys = {norm_key(x) for x in obj.keys()}
            res_num_keys = {"price", "unitprice", "unitcost", "stock", "availablehours", "bookedhours",
                            "capacityhours", "dayrate", "dailyrate", "hoursperday"}
            res_meta_keys = {"model", "range", "bookings", "slots", "reservations"}
            res_id_keys = {"id", "resourceid", "itemid", "sku", "code", "name", "reagent", "equipment", "kind"}
            resource_like = bool(obj_keys & res_id_keys) and bool(obj_keys & (res_num_keys | res_meta_keys))
            plan_like = len(obj_keys & PLAN_SIGNATURE) >= 3
            for k, v in obj.items():
                nk = norm_key(k)
                kstr = str(k)
                cn_budget = ("预算" in kstr and any(w in kstr for w in ("上限", "限额", "总额", "总预算", "最大", "金额", "封顶")))
                cn_time = (any(w in kstr for w in ("时间", "时长", "工时", "耗时", "周期"))
                           and any(w in kstr for w in ("上限", "限额", "不超过", "最多", "最大", "总", "预算"))
                           and not any(w in kstr for w in ("说明", "备注", "每", "孵育", "分钟", "秒", "循环",
                                                           "单步", "步骤", "间隔", "读数", "扫描", "离心", "静置", "等待", "清洗")))
                budget_hit = (nk in budget_keys
                              or cn_budget
                              or ("budget" in nk and not any(w in nk for w in ("currency", "used", "spent", "note", "unit", "per", "remaining")))
                              or (any(w in nk for w in ("cost", "spend", "expense"))
                                  and any(w in nk for w in ("cap", "limit", "max", "ceiling", "budget"))
                                  and not any(w in nk for w in ("currency", "used", "spent", "note", "unit", "per", "remaining"))))
                if ctx["budget_cap"] is None and not resource_like and not plan_like and budget_hit:
                    if isinstance(v, dict):
                        braw = get_field(v, "cap", "limit", "max", "amount", "total", "value", "usd", "cny",
                                         "cap_usd", "limit_usd", "max_usd", "budget", "max_budget", "usd_amount")
                        num = to_number(braw) if _value_like_text(braw) else None
                    else:
                        num = to_number(v) if _value_like_text(v) else None
                    if num is not None:
                        ctx["budget_cap"] = float(num)
                        ctx["budget_cap_key"] = str(k)
                time_hit = nk in time_keys or cn_time or (
                    not plan_like
                    and any(w in nk for w in ("time", "hour", "duration", "deadline", "labday", "projectday", "workingday", "experimentday"))
                    and any(w in nk for w in ("cap", "limit", "max", "budget", "window", "deadline"))
                    and not any(w in nk for w in time_param_exclude))
                if ctx["time_cap_hours"] is None and not resource_like and time_hit:
                    h = None
                    used = False
                    if isinstance(v, (int, float)) and not isinstance(v, bool) and "day" in nk:
                        h, used = float(v) * 8.0, True
                    elif isinstance(v, dict):
                        d_raw = get_field(v, "days", "max_days")
                        m_raw = get_field(v, "minutes", "mins")
                        h_raw = get_field(v, "hours", "limit", "value", "amount", "max")
                        if d_raw is not None and h_raw is None and m_raw is None:
                            dnum = to_number(d_raw)
                            if dnum is not None:
                                h, used = float(dnum) * 8.0, True
                        elif m_raw is not None and h_raw is None and d_raw is None:
                            m = parse_minutes(m_raw)
                            if m is not None:
                                h, used = m / 60.0, False
                        elif h_raw is not None and _value_like_text(h_raw):
                            h, used = parse_hours(h_raw)
                    else:
                        if _value_like_text(v):
                            h, used = parse_hours(v)
                    if h is not None:
                        ctx["time_cap_hours"] = float(h)
                        ctx["time_cap_key"] = str(k)
                        if used:
                            ctx["assumptions"].append("time cap expressed in days converted with 1 day = 8 lab hours (%s)" % k)
                if ctx["min_samples"] is None and (
                        nk in {"minsamples", "minn", "minsamplesize", "minreplicatesamples", "minimumsamples",
                               "minsamplenumber", "minreplicates", "minsamplen", "minsamplecount"}
                        or nk.startswith("minsamples")
                        or nk.startswith("minsamplecount")
                        or nk.startswith("minsamplenumber")
                        or any(tok in str(k) for tok in ("最小样本", "最少样本"))):
                    ms_raw = v
                    if isinstance(v, dict):
                        ms_raw = get_field(v, "value", "min", "count", "n", "samples", "min_samples", "amount", "number", "size")
                    num = to_number(ms_raw) if _value_like_text(ms_raw) else None
                    if num is not None:
                        ctx["min_samples"] = int(num)
            if ctx["output_contract"] is None:
                oc = get_field(obj, "output_contract", "outputcontract", "required_output", "output_schema",
                               "required_output_fields", "output_fields", "result_contract", "required_fields")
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
        if keys & {"resources", "resourcecontract", "budgetcap", "timecaphours", "minsamples"}:
            return False
        if keys & {"quote", "excerpt", "text", "passage", "locator"} and not keys & {"price", "stock"}:
            return False
        if not keys & res_keys:
            return False
        return bool(keys & {"id", "name", "resource", "resourceid", "item", "itemid", "sku", "code", "reagent", "equipment"})

    for path, obj in walk(case):
        if any(norm_key(seg) in OUTPUT_SEGMENTS for seg in path):
            continue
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
    _apply_resource_tables(case, ctx)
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


def _key_variants(text):
    out = set()
    nk = norm_key(text)
    sk = soft_key(text)
    for tag, val in (("n", nk), ("s", sk)):
        if not val:
            continue
        out.add((tag, val))
        st = strip_unit_suffix(val)
        if st and st != val:
            out.add((tag, st))
    return out


def lookup_domain(ctx, name):
    if not ctx.get("domains"):
        return None
    name_variants = _key_variants(name)
    if not name_variants:
        return None
    for dk, dv in ctx["domains"].items():
        if name_variants & _key_variants(dk):
            return dv
    ascii_keys = {v for tag, v in name_variants if tag == "n"}
    soft_keys = {v for tag, v in name_variants if tag == "s"}
    for dk, dv in ctx["domains"].items():
        for tag, dval in _key_variants(dk):
            if len(dval) < 4:
                continue
            if tag == "n" and any(k.startswith(dval) for k in ascii_keys):
                return dv
            if tag == "s" and any(k.startswith(dval) for k in soft_keys):
                return dv
    return None


def lookup_sample_size_domain(ctx):
    for name in ("sample_size", "samples", "n_samples", "number_of_samples", "wells", "n",
                 "样本量", "样本数", "样本数量", "所需样本量", "样本含量", "例数", "孔数"):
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
    if raw is None:
        return None
    raw_s = str(raw).lower()
    s = norm_key(raw) + " " + raw_s
    if not s.strip():
        return None
    if any(w in s for w in ("indep", "自变", "独立", "factor", "treatment", "dose", "exposure", "predictor", "manipulat")):
        return "independent"
    if any(w in s for w in ("depend", "因变", "响应", "结局", "response", "outcome", "measurement", "readout")):
        return "dependent"
    if any(w in s for w in ("confound", "covariat", "control", "混杂", "控制", "协变量", "nuisance", "block")):
        return "confounder"
    return str(raw)


def _classify_control(raw_type, name):
    t = (str(raw_type or "") + " " + str(name or "")).lower()
    if any(w in t for w in ("positive", "reference", "standard", "阳性", "参比", "参考", "calibrat", "标准品")):
        return "positive"
    if any(w in t for w in ("negative", "blank", "vehicle", "background", "mock", "sham", "untreated", "空白", "阴性", "溶剂", "背景", "基线")):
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
            "model": get_field(raw, "model", "specification", "spec", "catalog", "type", "model_number"),
            "range": parse_range(get_field(raw, "range", "working_range", "measurement_range", "operating_range", "wavelength_range", "capacity_range")),
            "range_unit": get_field(raw, "range_unit", "range_units", "unit", "measurement_unit"),
            "rate": to_number(get_field(raw, "rate", "price_per_hour", "hourly_rate", "cost_per_hour", "hourly_cost", "price",
                                         "rate_usd", "hourly_rate_usd", "price_per_hour_usd", "cost_per_hour_usd", "rate_per_hour")),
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
        qps = get_field(raw, "qty_per_sample", "per_sample_qty", "qps", "qtypersample", "per_reaction", "amount_per_sample")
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
            "resource_id": get_field(raw, "resource_id", "resource", "material_id", "reagent", "resource_ref"),
            "unit": get_field(raw, "unit", "units"),
            "per_sample_qty": per_sample_qty,
            "fixed_qty": fixed_qty,
            "price": to_number(get_field(raw, "price", "unit_price", "unit_cost")),
            "stock": to_number(get_field(raw, "stock", "inventory")),
            "status": norm_status(get_field(raw, "status", "availability")),
            "substitute": get_field(raw, "substitute", "alternative", "replacement", "replace_with", "backup", "alt", "alternatives"),
            "origin": get_field(raw, "origin"),
            "needs_confirmation": bool(get_field(raw, "needs_confirmation", default=False) or False),
        }
    name = str(raw if key is None else key)
    return {"id": name, "name": name, "resource_id": None, "unit": None, "per_sample_qty": None, "fixed_qty": None,
            "price": None, "stock": None, "status": None, "substitute": None, "origin": None, "needs_confirmation": False}


def normalize_parameter(key, raw):
    if isinstance(raw, dict):
        name = str(get_field(raw, "name", "parameter", "param", "symbol", "key") or key or "param")
        value = get_field(raw, "value", "setting", "target", "level", "default", "planned_value", "setpoint", default=None)
        if isinstance(value, str):
            num = to_number(value)
            if num is not None and re.fullmatch(r"\s*-?\d+(?:\.\d+)?\s*", value):
                value = num
        allowed = get_field(raw, "allowed", "allowed_values", "allowedvalues", "finite_values", "finite_domain",
                            "options", "choices", "enum", "domain", "domain_values", "values", "valid_values",
                            "permitted_values", "levels", "candidate_values", "allowed_set")
        eq = get_field(raw, "equipment", "device", "instrument", "equipment_id", "device_id", "instrument_id",
                       "equipment_name", "device_name", "equipment_ref", "device_ref")
        if isinstance(eq, dict):
            eq = get_field(eq, "id", "name", "equipment")
        if isinstance(eq, (list, tuple)):
            eq = eq[0] if eq else None
        return {
            "name": name,
            "value": value,
            "unit": get_field(raw, "unit", "units", "uom"),
            "allowed": list(allowed) if isinstance(allowed, list) else None,
            "equipment": eq,
            "basis": get_field(raw, "basis", "source", "evidence", "rationale", "reference", "justification", "provenance"),
            "notes": get_field(raw, "notes", "note"),
        }
    if isinstance(raw, (int, float, str)) and not isinstance(raw, bool):
        name = str(key or "param")
        return {"name": name, "value": raw, "unit": None, "allowed": None, "equipment": None, "basis": None, "notes": None}
    return {"name": str(key or "param"), "value": None, "unit": None, "allowed": None, "equipment": None, "basis": None, "notes": None}


_METADATA_STRING_KEYS = {"id", "source", "sourceid", "sourceids", "ref", "reference", "references",
                         "locator", "evidence", "confidence", "note", "notes", "version", "type",
                         "category", "code", "unit", "citation", "page", "pages"}


def _extract_string_list(value, keys):
    out = []

    def add(v):
        if v is None or isinstance(v, bool):
            return
        if isinstance(v, str):
            if v.strip():
                out.append(v)
        elif isinstance(v, (int, float)):
            out.append(str(v))
        elif isinstance(v, list):
            for x in v:
                add(x)
        elif isinstance(v, dict):
            for k, x in v.items():
                if norm_key(k) in _METADATA_STRING_KEYS:
                    continue
                if isinstance(x, str) and x.strip():
                    out.append(x)

    if isinstance(value, str):
        add(value)
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (str, int, float)):
                add(item)
            elif isinstance(item, dict):
                v = get_field(item, *keys)
                if v is not None:
                    add(v)
                else:
                    vals = [x for k, x in item.items()
                            if isinstance(x, str) and x.strip() and norm_key(k) not in _METADATA_STRING_KEYS]
                    if len(vals) == 1:
                        add(vals[0])
    elif isinstance(value, dict):
        v = get_field(value, *keys)
        if v is not None:
            add(v)
        else:
            for k, x in value.items():
                if norm_key(k) in _METADATA_STRING_KEYS:
                    continue
                add(x)
    return out


def _step_minutes(raw, minute_keys, hour_keys):
    val = get_field(raw, *minute_keys)
    if val is not None:
        return parse_minutes(val)
    val = get_field(raw, *hour_keys)
    if isinstance(val, dict):
        return parse_minutes(val)
    if val is not None:
        if isinstance(val, str):
            s = val.strip().lower()
            if re.search(r"(?:\d|^)\s*(?:min|mins|minute|minutes|分钟)\s*$", s):
                return parse_minutes(val)
            if re.search(r"(?:\d|^)\s*(?:h|hr|hrs|hour|hours|小时|d|day|days|天)\s*$", s):
                return parse_minutes(val)
        num = to_number(val) if _value_like_text(val) else None
        if num is not None:
            return float(num) * 60.0
    return None


def normalize_step(key, raw, idx):
    if isinstance(raw, dict):
        name = str(get_field(raw, "name", "step", "title", "action", "id") or key or "step-%d" % (idx + 1))
        dur = _step_minutes(
            raw,
            ("duration_min", "duration", "minutes", "duration_minutes", "time_min", "fixed_min", "duration_min_fixed"),
            ("duration_hours", "duration_hr", "duration_h", "fixed_hours", "time_hours"))
        per = _step_minutes(
            raw,
            ("duration_min_per_sample", "per_sample_min", "per_sample_duration", "minutes_per_sample",
             "duration_per_sample", "sample_min", "per_sample_minutes", "time_per_sample_min"),
            ("per_sample_hours", "duration_hours_per_sample", "hours_per_sample", "per_sample_time_hours"))
        refs = get_field(raw, "parameters", "parameter_refs", "params")
        if not isinstance(refs, list):
            refs = [refs] if isinstance(refs, str) else []
        eq = get_field(raw, "equipment", "device", "instrument", "equipment_id", "device_id")
        if isinstance(eq, dict):
            eq = get_field(eq, "id", "name", "equipment")
        if isinstance(eq, (list, tuple)):
            eq = eq[0] if eq else None
        return {
            "id": str(get_field(raw, "id", "step_id") or "S%d" % (idx + 1)),
            "name": name,
            "duration_min": dur,
            "per_sample_min": per,
            "equipment": eq,
            "parallel_group": get_field(raw, "parallel_group", "parallel", "group", "parallel_with", "parallel_group_id"),
            "parameter_refs": [str(x) for x in refs],
            "notes": get_field(raw, "notes", "note", "description"),
        }
    name = str(raw if key is None else key)
    return {"id": "S%d" % (idx + 1), "name": name, "duration_min": None, "per_sample_min": None, "equipment": None,
            "parallel_group": None, "parameter_refs": [], "notes": None}


def normalize_risk(key, raw):
    if isinstance(raw, dict):
        mode = get_field(raw, "mode", "failure_mode", "failure", "failure_type", "risk", "event", "anomaly", "name", "risk_name")
        if isinstance(mode, list):
            mode = "; ".join(str(x) for x in mode)
        return {
            "mode": str(mode) if mode is not None else str(key or ""),
            "criterion": get_field(raw, "criterion", "signal", "detection", "indicator", "judgement", "judgment", "threshold", "trigger", "detection_criterion", "detect"),
            "action": get_field(raw, "action", "contingency", "fallback", "fallback_path", "mitigation", "remediation", "response", "corrective", "alternative", "contingency_plan"),
            "stop_loss": get_field(raw, "stop_loss", "stoploss", "stop_condition", "abort", "abort_criteria", "stopping_rule", "limit", "stop_loss_point"),
        }
    return {"mode": str(raw if key is None else key), "criterion": None, "action": None, "stop_loss": None}


def _split_plan_resources(res_raw):
    eq_items, mat_items = [], []
    for k, v in _iter_named(res_raw):
        if not isinstance(v, dict):
            continue
        kind = str(get_field(v, "kind", "type", "category", "role") or "").lower()
        equip_keys = any(get_field(v, kk) is not None for kk in ("range", "model", "available_hours", "booked_hours", "rate", "measurement_range"))
        if any(w in kind for w in ("equip", "device", "instrument", "设备", "仪")) or (not kind and equip_keys):
            eq_items.append((k, v))
        else:
            mat_items.append((k, v))

    def materialize(items):
        out = []
        for k, v in items:
            vv = dict(v)
            if k is not None and get_field(vv, "id", "name", "resource_id", "reagent", "material_id") is None:
                vv["id"] = k
            out.append(vv)
        return out

    return materialize(eq_items), materialize(mat_items)


def normalize_plan(raw, source_path, idx):
    title = get_field(raw, "title", "name", "scenario")
    pid = get_field(raw, "plan_id", "candidate_id", "id", "label", "name")
    version = get_field(raw, "version", "plan_version", "v", "version_id")
    if pid is None:
        last = source_path[-1] if source_path else None
        if last is not None and not str(last).isdigit():
            pid = str(last)
        else:
            pid = "candidate-%d" % (idx + 1) if version is None else "plan-v%s" % (version,)
    hyp = _extract_string_list(get_field(raw, "hypothesis", "hypotheses", "hypothesis_statement", "claim", "predictions"),
                               ("statement", "text", "hypothesis", "description", "prediction"))
    variables = [normalize_variable(k, v) for k, v in _iter_named(get_field(raw, "variables", "factors", "key_variables"))]
    controls = [normalize_control(k, v) for k, v in _iter_named(get_field(raw, "controls", "control_groups"))]
    eq_raw = get_field(raw, "equipment", "devices", "instruments", "apparatus", "hardware")
    mat_raw = get_field(raw, "materials", "reagents", "consumables", "chemicals", "supplies")
    res_raw = get_field(raw, "resources", "items", "resource_list")
    if eq_raw is None and mat_raw is None and res_raw is not None:
        eq_raw, mat_raw = _split_plan_resources(res_raw)
    equipment = [normalize_equipment(k, v) for k, v in _iter_named(eq_raw)]
    materials = [normalize_material(k, v) for k, v in _iter_named(mat_raw)]
    steps_raw = get_field(raw, "steps", "protocol", "procedure", "workflow", "plan_steps")
    steps = [normalize_step(k, v, i) for i, (k, v) in enumerate(_iter_named(steps_raw))]
    parameters = [normalize_parameter(k, v) for k, v in _iter_named(get_field(raw, "parameters", "params", "settings"))]
    risks_raw = get_field(raw, "risks", "risk_register", "failure_modes", "anomaly_handling", "contingencies", "risk_analysis")
    risks = [normalize_risk(k, v) for k, v in _iter_named(risks_raw)]
    dec_raw = get_field(raw, "decision_criteria", "acceptance_criteria", "success_criteria", "interpretation",
                        "readout_criteria", "judgment_criteria", "decision_rules", "criteria",
                        "decision_criterion", "decision_rule", "acceptance_criterion", "success_criterion",
                        "interpretation_criteria", "evaluation_criteria", "judgment_rules", "conclusion_rules")
    if dec_raw is None:
        for _k, _v in raw.items():
            if any(t in str(_k) for t in ("判读标准", "判定标准", "判断标准", "决策标准", "验收标准",
                                          "接受标准", "成功标准", "判定规则", "判读规则", "成功判据", "判定依据")):
                dec_raw = _v
                break
    decision_criteria = _extract_string_list(dec_raw, ("criterion", "rule", "text", "description", "statement",
                                                       "name", "decision", "condition", "conclusion", "outcome"))
    sample_size = get_field(raw, "sample_size", "n_samples", "samples", "n", "sample_n", "sample_count")
    if isinstance(sample_size, dict):
        sample_size = get_field(sample_size, "n", "count", "total", "size", "value")
    num = to_number(sample_size)
    sample_size = int(num) if num is not None and float(num).is_integer() else sample_size
    _ms0 = get_field(raw, "min_samples", "min_n", "min_sample_size")
    if isinstance(_ms0, dict):
        _ms0 = get_field(_ms0, "value", "min", "count", "n", "samples", "min_samples", "amount", "number", "size")
    min_samples = to_number(_ms0) if _value_like_text(_ms0) else None
    if min_samples is None:
        for _k, _v in raw.items():
            _nk = norm_key(_k)
            if (_nk in {"minsamples", "minn", "minsamplesize", "minsamplen", "minsamplecount",
                        "minreplicatesamples", "minimumsamples"}
                    or _nk.startswith("minsamples") or _nk.startswith("minsamplecount")
                    or _nk.startswith("minsamplenumber")
                    or any(t in str(_k) for t in ("最小样本", "最少样本"))):
                _mv = _v
                if isinstance(_mv, dict):
                    _mv = get_field(_mv, "value", "min", "count", "n", "samples", "min_samples", "amount", "number", "size")
                min_samples = to_number(_mv) if _value_like_text(_mv) else None
                if min_samples is not None:
                    break
    known_keys = {"hypothesis", "hypotheses", "hypothesisstatement", "claim", "predictions", "variables", "factors", "keyvariables",
                  "controls", "controlgroups", "equipment", "devices", "instruments", "apparatus", "hardware", "materials", "reagents",
                  "consumables", "chemicals", "supplies", "resources", "items", "resourcelist", "steps", "protocol", "procedure",
                  "workflow", "plansteps", "parameters", "params", "settings", "risks", "riskregister", "failuremodes",
                  "anomalyhandling", "contingencies", "riskanalysis", "decisioncriteria", "acceptancecriteria",
                  "successcriteria", "interpretation", "readoutcriteria", "judgmentcriteria", "decisionrules", "criteria",
                  "decisioncriterion", "decisionrule", "acceptancecriterion", "successcriterion",
                  "interpretationcriteria", "evaluationcriteria", "judgmentrules", "conclusionrules",
                  "samplesize", "nsamples", "samples", "n", "samplen", "minsamples", "minn", "minsamplesize", "planid",
                  "candidateid", "id", "label", "name", "version", "planversion", "v", "versionid", "title", "scenario"}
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
        "decision_criteria": decision_criteria,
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
        if line.get("contract_status") in UNAVAILABLE_STATUSES:
            cap_min = float(avail) * 60.0 if avail is not None else 0.0
            constraints.append({"name": "equipment:" + str(line["id"]), "unit": "min", "cap": cap_min,
                                "fixed": line["fixed_min"], "per_sample": line["per_sample_min"], "max_n": -1})
        elif avail is not None:
            cap_min = float(avail) * 60.0
            if avail <= 0:
                constraints.append({"name": "equipment:" + str(line["id"]), "unit": "min", "cap": cap_min,
                                    "fixed": line["fixed_min"], "per_sample": line["per_sample_min"], "max_n": -1})
            else:
                add_constraint("equipment:" + str(line["id"]), None, line["fixed_min"], line["per_sample_min"], "min", cap=cap_min)
    for sl in stock_lines:
        pqs = sl.get("per_sample_qty") or 0.0
        if pqs > 0 and sl.get("status") not in MATERIAL_UNAVAILABLE and (sl.get("stock") or 0) > 0:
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
    if str(value) in {str(v) for v in values}:
        return True
    if isinstance(value, str):
        s = value.strip()
        if re.fullmatch(r"[<>≈~≤≥=]*\s*-?\d[\d,]*(?:\.\d+)?\s*(?:°\s*[cf]|[a-zμµ%/]+|小时|分钟|秒|天|摄氏度)?", s, re.I):
            num = to_number(s)
            if num is not None:
                for v in values:
                    vn = to_number(v) if isinstance(v, str) else v
                    if isinstance(vn, (int, float)) and not isinstance(vn, bool) and abs(float(vn) - float(num)) <= 1e-9:
                        return True
    return False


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

    if not plan.get("decision_criteria"):
        add("D1", "hypothesis_variables", "minor", "decision_criteria",
            "no explicit decision/acceptance criteria describing how the readout is interpreted; advisory gap")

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
        if ee.get("contract_status") in UNAVAILABLE_STATUSES or (ee.get("available_effective_hours") is not None and ee["available_effective_hours"] <= 0):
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
        if em.get("status") in MATERIAL_UNAVAILABLE or (em.get("stock") is not None and em.get("stock") <= 0):
            add("M2", "equipment_materials", "major", loc, "material unavailable/out of stock in contract",
                fixable=bool(m.get("substitute") or resolve_contract_resource(ctx, ref) and resolve_contract_resource(ctx, ref).get("substitute")))
    feas = feasibility(plan, ctx)
    for sl in feas["stock"]:
        if sl.get("status") in MATERIAL_UNAVAILABLE or (sl.get("stock") or 0) <= 0:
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
        dom = lookup_domain(ctx, p["name"])
        if value is None:
            add("P2", "parameter_range", "major", loc, "parameter value missing")
        else:
            num_val = value
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                num_val = to_number(value)
            if dom is not None:
                if not _value_in_domain(value, dom["values"]):
                    add("P3", "parameter_range", "major", loc,
                        "value %s not in finite domain %s=%s" % (value, dom["key"], dom["values"]),
                        allowed=dom["values"], domain_key=dom["key"], fixable=True)
            elif isinstance(p.get("allowed"), list):
                if not _value_in_domain(value, p["allowed"]):
                    add("P3", "parameter_range", "major", loc,
                        "value %s not in allowed list %s" % (value, p["allowed"]),
                        allowed=p["allowed"], fixable=True)
            elif num_val is None:
                add("P6", "parameter_range", "minor", loc,
                    "non-numeric value %r without an enumerated domain or allowed list; manual review only" % (value,), fixable=False)
            else:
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
        elif em.get("status") in MATERIAL_UNAVAILABLE or (em.get("stock") is not None and em.get("stock") <= 0):
            need = True
            why = "material unavailable/out of stock (status=%s, stock=%s)" % (em.get("status"), em.get("stock"))
        if not need:
            if em.get("price") is None and resolve_contract_resource(ctx, ref):
                m["price"] = resolve_contract_resource(ctx, ref).get("price")
            continue
        sub_refs = []
        for sv in (m.get("substitute"),):
            if sv:
                sub_refs.extend(sv if isinstance(sv, list) else [sv])
        cr = resolve_contract_resource(ctx, ref)
        if cr and cr.get("substitute"):
            csv = cr.get("substitute")
            sub_refs.extend(csv if isinstance(csv, list) else [csv])
        sub = None
        for sr in sub_refs:
            if not isinstance(sr, (str, int, float)):
                continue
            cand = resolve_contract_resource(ctx, sr)
            if (cand and cand.get("status") not in MATERIAL_UNAVAILABLE
                    and cand.get("status") not in UNAVAILABLE_STATUSES
                    and (cand.get("stock") is None or cand.get("stock") > 0)):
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
            if (role and wanted in role and res.get("status") not in MATERIAL_UNAVAILABLE
                    and res.get("status") not in UNAVAILABLE_STATUSES
                    and (res.get("stock") is None or res.get("stock") > 0)
                    and norm_key(res["id"]) not in used_material_keys):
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
            target = None
            if dom_ss is not None:
                cands = []
                for v in dom_ss:
                    if isinstance(v, bool):
                        continue
                    num = to_number(v) if not isinstance(v, (int, float)) else v
                    if num is None or not float(num).is_integer():
                        continue
                    iv = int(num)
                    if iv >= min_n and (max_n is None or iv <= max_n):
                        cands.append(iv)
                if cands:
                    target = min(cands)
            elif max_n is None or min_n <= max_n:
                target = min_n
            if target is not None and target != n_int:
                revised["sample_size"] = target
                changes.append({
                    "code": "T0", "element": "time_cost", "location": "sample_size",
                    "before": n_int, "after": target,
                    "reason": "sample size %d is below min_samples=%d; raised to the smallest feasible size >= min_samples" % (n_int, min_n),
                    "evidence": "min_samples=%d from resource contract; finite domain %s; max_n=%s" % (min_n, dom_ss, max_n),
                    "auto_fixed": True, "needs_confirmation": True,
                })
            else:
                detail = "sample size %d is below min_samples=%d and no feasible size >= min_samples exists" % (n_int, min_n)
                if max_n is not None:
                    detail += " (max_n=%s, binding: %s)" % (max_n, ", ".join(feas["binding"]))
                if dom_ss is not None:
                    detail += " (finite domain %s)" % dom_ss
                infeasible.append({"code": "T0", "location": "sample_size", "detail": detail})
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
    if isinstance(contract, dict) and len(contract) == 1:
        _only_k = list(contract.keys())[0]
        _only_v = contract[_only_k]
        if isinstance(_only_v, (dict, list)) and norm_key(_only_k) in {"fields", "required", "requiredfields", "outputs",
                                                                        "outputfields", "items", "columns"}:
            return _contract_fields(_only_v)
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
                name = get_field(it, "name", "field", "key", "field_name", "output_field")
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
        "revisedplan": lambda: result.get("revised_plan"),
        "revisedplanid": lambda: (result.get("revised_plan") or {}).get("plan_id"),
        "planid": lambda: (result.get("revised_plan") or {}).get("plan_id"),
        "changes": lambda: result.get("changes"),
        "revisionnotes": lambda: result.get("changes"),
        "candidateaudits": lambda: result.get("candidate_audits"),
        "validation": lambda: result.get("validation"),
        "feasibility": lambda: (result.get("validation") or {}).get("feasibility"),
        "remainingdefects": lambda: (result.get("validation") or {}).get("remaining_defects"),
        "checks": lambda: (result.get("validation") or {}).get("checks"),
        "elementstatus": lambda: (result.get("validation") or {}).get("element_status"),
        "ranking": lambda: (result.get("selected_candidate") or {}).get("ranking"),
        "comparison": lambda: {"ranking": (result.get("selected_candidate") or {}).get("ranking"),
                               "candidate_audits": result.get("candidate_audits")},
        "revisionhistory": lambda: {"candidate_audits": result.get("candidate_audits"), "changes": result.get("changes")},
        "versionhistory": lambda: {"candidate_audits": result.get("candidate_audits"), "changes": result.get("changes")},
        "versions": lambda: result.get("candidate_audits"),
        "diff": lambda: result.get("changes"),
        "decisioncriteria": lambda: (result.get("revised_plan") or {}).get("decision_criteria"),
        "decisionrules": lambda: (result.get("revised_plan") or {}).get("decision_criteria"),
        "acceptancecriteria": lambda: (result.get("revised_plan") or {}).get("decision_criteria"),
        "successcriteria": lambda: (result.get("revised_plan") or {}).get("decision_criteria"),
        "interpretation": lambda: (result.get("revised_plan") or {}).get("decision_criteria"),
        "hypothesis": lambda: (result.get("revised_plan") or {}).get("hypothesis"),
        "variables": lambda: (result.get("revised_plan") or {}).get("variables"),
        "controls": lambda: (result.get("revised_plan") or {}).get("controls"),
        "equipment": lambda: (result.get("revised_plan") or {}).get("equipment"),
        "materials": lambda: (result.get("revised_plan") or {}).get("materials"),
        "steps": lambda: (result.get("revised_plan") or {}).get("steps"),
        "parameters": lambda: (result.get("revised_plan") or {}).get("parameters"),
        "samplesize": lambda: (result.get("revised_plan") or {}).get("sample_size"),
        "resourcecontract": lambda: result.get("resource_contract"),
        "assumptions": lambda: ((result.get("inputs_observed") or {}).get("assumptions") or (result.get("resource_contract") or {}).get("assumptions") or []),
        "limitations": lambda: {"uncertainty": result.get("uncertainty"), "mapping_notes": result.get("contract_mapping_notes")},
        "gaps": lambda: {"uncertainty": result.get("uncertainty"), "mapping_notes": result.get("contract_mapping_notes")},
        "openquestions": lambda: result.get("uncertainty"),
        "safety": lambda: [c for c in (result.get("confirmations") or []) if c.get("category") == "safety"],
        "safetyconfirmations": lambda: [c for c in (result.get("confirmations") or []) if c.get("category") == "safety"],
        "ethics": lambda: [c for c in (result.get("confirmations") or []) if c.get("category") == "ethics"],
        "expertconfirmations": lambda: [c for c in (result.get("confirmations") or []) if c.get("category") == "expert"],
        "rationale": lambda: {"selection_reason": (result.get("selected_candidate") or {}).get("reason"), "changes": result.get("changes")},
        "justification": lambda: {"selection_reason": (result.get("selected_candidate") or {}).get("reason"), "changes": result.get("changes")},
        "result": lambda: {"case_id": result.get("case_id"), "status": result.get("status"), "selected_plan_id": (result.get("selected_candidate") or {}).get("plan_id")},
        "mainresult": lambda: {"status": result.get("status"), "selected_plan_id": (result.get("selected_candidate") or {}).get("plan_id"), "revised_plan_id": (result.get("revised_plan") or {}).get("plan_id"), "summary": result.get("summary")},
        "overview": lambda: {"status": result.get("status"), "selected_plan_id": (result.get("selected_candidate") or {}).get("plan_id"), "summary": result.get("summary"), "changes_count": len(result.get("changes") or [])},
        "review": lambda: {"validation": result.get("validation"), "candidate_audits": result.get("candidate_audits"), "uncertainty": result.get("uncertainty")},
        "issues": lambda: result.get("uncertainty"),
        "planchanges": lambda: result.get("changes"),
        "planvalidation": lambda: result.get("validation"),
        "planaudit": lambda: result.get("candidate_audits"),
        "plancomparison": lambda: {"ranking": (result.get("selected_candidate") or {}).get("ranking"), "candidate_audits": result.get("candidate_audits")},
        "planranking": lambda: (result.get("selected_candidate") or {}).get("ranking"),
        "finalplan": lambda: result.get("revised_plan"),
        "finalplanid": lambda: (result.get("revised_plan") or {}).get("plan_id"),
        "contract": lambda: result.get("resource_contract"),
        "budgetcheck": lambda: {"resource_contract": result.get("resource_contract"), "validation": result.get("validation")},
        "timecheck": lambda: {"resource_contract": result.get("resource_contract"), "validation": result.get("validation")},
    }
    if nk in aliases:
        return aliases[nk]()
    if "status" in nk and "plan" in nk:
        return result.get("status")
    if "plan" in nk and not any(w in nk for w in ("candidate", "audit", "change", "select", "raw", "id",
                                                 "valid", "verif", "check", "compar", "rank", "diff", "history",
                                                 "version", "risk", "confirm", "uncertain", "decision", "criteri",
                                                 "status")):
        return result.get("revised_plan")
    if "chang" in nk or "revision" in nk or "revisedlog" in nk:
        return result.get("changes")
    if "compar" in nk:
        return {"ranking": (result.get("selected_candidate") or {}).get("ranking"),
                "candidate_audits": result.get("candidate_audits")}
    if "candidate" in nk or "rank" in nk or ("audit" in nk and "auditfields" not in nk):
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
    if any(w in nk for w in ("decision", "criteri", "acceptance", "evaluation", "判读", "判定", "验收", "决策")):
        return (result.get("revised_plan") or {}).get("decision_criteria")
    if any(w in nk for w in ("limitation", "gap", "openquestion")):
        return {"uncertainty": result.get("uncertainty"), "mapping_notes": result.get("contract_mapping_notes")}
    if "assumption" in nk:
        return ((result.get("inputs_observed") or {}).get("assumptions") or (result.get("resource_contract") or {}).get("assumptions") or [])
    if any(w in nk for w in ("safety", "ethic", "expert")):
        cats = []
        if "safety" in nk:
            cats.append("safety")
        if "ethic" in nk:
            cats.append("ethics")
        if "expert" in nk:
            cats.append("expert")
        return [c for c in (result.get("confirmations") or []) if c.get("category") in cats]
    if any(w in nk for w in ("history", "version", "diff", "comparison")):
        return {"candidate_audits": result.get("candidate_audits"), "changes": result.get("changes"), "ranking": (result.get("selected_candidate") or {}).get("ranking")}
    if any(w in nk for w in ("rationale", "justif")):
        return {"selection_reason": (result.get("selected_candidate") or {}).get("reason"), "changes": result.get("changes")}
    if any(w in nk for w in ("hypothes", "variable", "control", "materials", "equipment", "steps", "parameters", "samplesize")):
        rp = result.get("revised_plan") or {}
        for key in ("hypothesis", "variables", "controls", "materials", "equipment", "steps", "parameters", "sample_size"):
            if norm_key(key) in nk:
                return rp.get(key)
    for k, v in result.items():
        if norm_key(k) == nk:
            return v
    return _MISS


def _pick_cjk_value(field, result):
    rp = result.get("revised_plan") or {}
    rules = (
        (("状态", "运行状态"), lambda: result.get("status")),
        (("案例", "编号", "标识", "用例"), lambda: result.get("case_id")),
        (("选定", "选中", "选择"), lambda: {"plan_id": (result.get("selected_candidate") or {}).get("plan_id"),
                                          "reason": (result.get("selected_candidate") or {}).get("reason")}),
        (("候选", "排序", "比较", "对比"), lambda: {"ranking": (result.get("selected_candidate") or {}).get("ranking"),
                                               "candidate_audits": result.get("candidate_audits")}),
        (("变更", "修改记录", "修订记录", "改动", "变化"), lambda: result.get("changes")),
        (("验证", "校验", "核验", "检查", "可行性", "预算", "成本", "费用", "时间", "排期", "约束", "预订", "价格", "报价"), lambda: {"resource_contract": result.get("resource_contract"), "validation": result.get("validation")}),
        (("确认", "待确认", "询价", "待办"), lambda: result.get("confirmations")),
        (("不确定", "局限", "限制", "遗留"), lambda: result.get("uncertainty")),
        (("风险",), lambda: {"risks": rp.get("risks"), "uncertainty": result.get("uncertainty")}),
        (("来源", "证据", "引用", "文献", "出处", "定位"), lambda: result.get("sources")),
        (("判读", "判定", "决策", "验收", "成功标准", "接受标准"), lambda: rp.get("decision_criteria")),
        (("假设",), lambda: rp.get("hypothesis")),
        (("变量",), lambda: rp.get("variables")),
        (("对照",), lambda: rp.get("controls")),
        (("设备", "仪器"), lambda: rp.get("equipment")),
        (("材料", "试剂", "耗材"), lambda: rp.get("materials")),
        (("步骤", "流程"), lambda: rp.get("steps")),
        (("参数",), lambda: rp.get("parameters")),
        (("样本量", "样本数", "样本含量"), lambda: rp.get("sample_size")),
        (("修订", "修改", "新版", "最终方案", "方案"), lambda: rp),
        (("摘要", "总结", "概述", "说明", "备注"), lambda: result.get("summary")),
        (("目标", "目的", "问题"), lambda: result.get("objective")),
        (("前提", "条件"), lambda: result.get("resource_contract")),
    )
    text = str(field)
    for keys, fn in rules:
        if any(k in text for k in keys):
            return fn()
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
        nk_f = norm_key(f)
        v = _pick_contract_value(nk_f, result) if nk_f else _MISS
        if v is _MISS and any("\u4e00" <= ch <= "\u9fff" for ch in str(f)):
            v = _pick_cjk_value(f, result)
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


def build_confirmations(ctx, plan, changes, infeasible=None):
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
    if any(k in blob for k in ("human", "patient", "animal", "mouse", "mice", "rat", "donor", "primary cell", "tissue", "blood", "serum", "clinical", "in vivo", "informed consent", "irb", "iacuc", "人", "患者", "动物", "小鼠", "大鼠", "临床", "原代", "伦理", "组织", "血液", "血清", "受试者", "知情同意", "审批")):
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
    if not plan.get("decision_criteria"):
        items.append({
            "category": "expert", "item": "判读/决策标准缺失需专家确认",
            "detail": "方案未给出明确的判读或接受标准（decision_criteria），无法机械判断实验成立与否；需由专家与组织方确认读数口径、阈值与失败判定规则",
            "blocking_for_execution": False, "status": "requires_human_confirmation",
        })
    if not ctx["has_resource_contract"]:
        items.append({
            "category": "resource_contract", "item": "资源/价格/排期契约缺失需补充",
            "detail": "输入未提供可识别的资源、价格、库存或排期契约；成本、库存与机时均未核实，不能视为可执行方案",
            "blocking_for_execution": True, "status": "requires_input",
        })
    for inf in (infeasible or []):
        items.append({
            "category": "feasibility", "item": "不可行约束需人工调整: %s" % inf.get("location"),
            "detail": str(inf.get("detail") or inf.get("code") or "infeasible constraint"),
            "blocking_for_execution": True, "status": "requires_human_confirmation",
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
    if not plan.get("decision_criteria"):
        out.append("方案未明确判读/决策标准（decision_criteria）；无法自动判断实验是否成立，需人工补充或确认。")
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
        "equipment_available": all(line.get("contract_status") not in UNAVAILABLE_STATUSES for line in feas["equipment"]),
        "stock_ok": all(sl.get("sufficient") is not False for sl in feas["stock"]),
        "parameters_in_domain": param_dom_ok,
        "parameters_in_device_range": param_rng_ok,
        "controls_negative": any(c.get("type") == "negative" for c in revised["controls"]),
        "controls_positive": any(c.get("type") == "positive" for c in revised["controls"]),
        "risks_have_criterion_and_fallback": bool(revised["risks"]) and all(r.get("criterion") and r.get("action") for r in revised["risks"]),
        "sample_size_present": revised.get("sample_size") is not None,
        "sample_size_meets_min": (revised.get("sample_size") is not None and (
            to_number(revised.get("sample_size")) is None
            or feas.get("min_samples") is None
            or float(to_number(revised.get("sample_size"))) >= float(feas["min_samples"]) - 1e-9)),
        "decision_criteria_present": bool(revised.get("decision_criteria")),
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
    result["confirmations"] = build_confirmations(ctx, revised, changes, infeasible)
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
    valid_statuses = {"complete", "partial", "needs_input", "failed"}
    status_ok = result.get("status") in valid_statuses
    if not status_ok:
        errors.append("invalid status %r (expected one of %s)" % (result.get("status"), sorted(valid_statuses)))
    checks.append({"name": "status_value", "ok": status_ok})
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
    unc = result.get("uncertainty")
    unc_ok = isinstance(unc, list) and len(unc) > 0
    if not unc_ok:
        errors.append("uncertainty must be a non-empty list (honest limits and planning boundary)")
    checks.append({"name": "uncertainty_present", "ok": unc_ok})
    confs = result.get("confirmations")
    safety_ok = isinstance(confs, list) and any(isinstance(c, dict) and c.get("category") == "safety" for c in confs)
    if not isinstance(confs, list) or not confs:
        errors.append("confirmations must be a non-empty list")
    if not safety_ok:
        errors.append("confirmations missing a safety item")
    checks.append({"name": "confirmations_safety", "ok": bool(isinstance(confs, list) and confs and safety_ok)})

    try:
        norm = normalize_plan(plan, ("revised_plan",), 0)
    except Exception as exc:  # pragma: no cover - defensive
        errors.append("cannot normalize revised_plan: %s" % exc)
        return {"ok": False, "checks": checks, "errors": errors}
    feas = feasibility(norm, ctx)
    declared_infeasible = bool((result.get("validation") or {}).get("infeasible"))
    lenient = result.get("status") != "complete" and declared_infeasible

    if ctx["budget_cap"] is not None and feas["cost"]["complete"] and feas["cost"]["total"] is not None:
        ok = feas["cost"]["total"] <= ctx["budget_cap"] + 1e-6
        checks.append({"name": "budget", "ok": ok, "total": feas["cost"]["total"], "cap": ctx["budget_cap"],
                       "advisory": (not ok and lenient)})
        if not ok and not lenient:
            errors.append("revised plan cost %.2f exceeds budget cap %.2f" % (feas["cost"]["total"], ctx["budget_cap"]))
    if ctx["time_cap_hours"] is not None and feas["time"]["complete"] and feas["time"]["total_hours"] is not None:
        ok = feas["time"]["total_hours"] <= ctx["time_cap_hours"] + 1e-9
        checks.append({"name": "time", "ok": ok, "hours": feas["time"]["total_hours"], "cap": ctx["time_cap_hours"],
                       "advisory": (not ok and lenient)})
        if not ok and not lenient:
            errors.append("revised plan duration %.2f h exceeds cap %.2f h" % (feas["time"]["total_hours"], ctx["time_cap_hours"]))
    for line in feas["equipment"]:
        if line.get("within_hours") is False and not lenient:
            errors.append("equipment %s usage %.2f h exceeds available %.2f h" % (line.get("id"), line.get("usage_hours_at_n"), line.get("available_effective_hours")))
        if line.get("contract_status") in UNAVAILABLE_STATUSES:
            errors.append("equipment %s is unavailable in contract (status=%s)" % (line.get("id"), line.get("contract_status")))
    eq_unavail = any(line.get("contract_status") in UNAVAILABLE_STATUSES for line in feas["equipment"])
    eq_over = any(line.get("within_hours") is False for line in feas["equipment"])
    checks.append({"name": "equipment", "ok": not (eq_over or eq_unavail),
                   "advisory": (lenient and eq_over and not eq_unavail)})
    bad_stock = [sl for sl in feas["stock"] if sl.get("sufficient") is False]
    if bad_stock and not lenient:
        for sl in bad_stock:
            errors.append("material %s required %.3f exceeds stock %.3f" % (sl["id"], sl["required_at_n"], sl["stock"]))
    checks.append({"name": "stock", "ok": not bad_stock, "advisory": (bool(bad_stock) and lenient)})
    bad_dom = []
    bad_allowed = []
    bad_rng = []
    bad_nonnum = []
    for p in norm["parameters"]:
        dom = lookup_domain(ctx, p["name"])
        allowed = p.get("allowed")
        val = p.get("value")
        if dom is not None and val is not None and not _value_in_domain(val, dom["values"]):
            bad_dom.append("%s=%s not in %s" % (p["name"], val, dom["values"]))
        if dom is None and isinstance(allowed, list) and val is not None and not _value_in_domain(val, allowed):
            bad_allowed.append("%s=%s not in %s" % (p["name"], val, allowed))
        if val is not None:
            num = val if isinstance(val, (int, float)) and not isinstance(val, bool) else to_number(val)
            if num is None and dom is None and not isinstance(allowed, list):
                bad_nonnum.append("%s=%r has no finite domain or allowed list" % (p["name"], val))
        eq = _param_equipment(norm, ctx, p)
        if eq and eq.get("range") and val is not None:
            num = to_number(val) if not isinstance(val, (int, float)) else val
            if num is not None and not (eq["range"][0] - 1e-9 <= float(num) <= eq["range"][1] + 1e-9):
                bad_rng.append("%s=%s outside [%s,%s]" % (p["name"], val, eq["range"][0], eq["range"][1]))
    if bad_dom:
        errors.extend("parameter domain violation: " + x for x in bad_dom)
    if bad_allowed:
        errors.extend("parameter allowed-list violation: " + x for x in bad_allowed)
    if bad_rng:
        errors.extend("parameter device-range violation: " + x for x in bad_rng)
    checks.append({"name": "parameter_domains", "ok": not bad_dom, "violations": bad_dom})
    checks.append({"name": "parameter_allowed_values", "ok": not bad_allowed, "violations": bad_allowed})
    checks.append({"name": "parameter_device_ranges", "ok": not bad_rng, "violations": bad_rng})
    checks.append({"name": "parameter_values_numeric_or_domain", "ok": not bad_nonnum, "violations": bad_nonnum, "advisory": True})
    ss_dom = lookup_sample_size_domain(ctx)
    if ss_dom is not None and norm["sample_size"] is not None and not _value_in_domain(norm["sample_size"], ss_dom["values"]):
        errors.append("sample_size %s not in finite domain %s" % (norm["sample_size"], ss_dom["values"]))
    checks.append({"name": "sample_size_domain", "ok": not (ss_dom is not None and norm["sample_size"] is not None and not _value_in_domain(norm["sample_size"], ss_dom["values"]))})
    min_ss_ok = True
    min_ss_error = True
    below_min_detail = None
    if norm["sample_size"] is not None and feas.get("min_samples") is not None:
        n_num = norm["sample_size"] if isinstance(norm["sample_size"], (int, float)) and not isinstance(norm["sample_size"], bool) else to_number(norm["sample_size"])
        if n_num is not None and float(n_num) < float(feas["min_samples"]) - 1e-9:
            min_ss_ok = False
            min_ss_error = result.get("status") == "complete" or not declared_infeasible
            below_min_detail = "sample_size %s is below min_samples=%s (status=%s)" % (
                norm["sample_size"], feas["min_samples"], result.get("status"))
            if min_ss_error:
                errors.append("sample_size %s is below min_samples=%s" % (norm["sample_size"], feas["min_samples"]))
    checks.append({"name": "sample_size_min", "ok": min_ss_ok,
                   "advisory": (min_ss_ok is False and not min_ss_error),
                   "detail": below_min_detail})
    checks.append({"name": "decision_criteria", "ok": bool(norm.get("decision_criteria")), "advisory": True})
    if result.get("status") == "complete":
        rem = audit_plan(norm, ctx)
        majors = [d for d in rem if d["severity"] in ("major", "blocking")]
        if majors:
            errors.append("status=complete but revised plan has %d major/blocking defects: %s" % (len(majors), ", ".join(sorted({d["code"] for d in majors}))))
        checks.append({"name": "status_consistency", "ok": not majors})
    return {"ok": not errors, "checks": checks, "errors": errors}
