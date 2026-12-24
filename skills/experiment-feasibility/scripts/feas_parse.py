"""Normalize experiment feasibility inputs. Python 3.10+, standard library only."""
from __future__ import annotations

import json
import re
from datetime import date
from fractions import Fraction
from pathlib import Path

PLAN_FEATURES = (
    "hypothesis", "hypotheses", "variables", "factors", "controls", "control_groups",
    "equipment", "devices", "materials", "reagents", "consumables", "steps", "protocol",
    "parameters", "params", "risks", "risk_register", "failure_modes", "sample_size", "n_samples",
)
PLAN_CONTAINERS = (
    "candidate_plans", "candidate_plan", "plans", "plan_versions", "versions",
    "candidates", "alternatives", "proposals", "versioned_candidate_plans",
    "candidate_plan_versions", "plan_candidates", "plan_revisions",
)
RESOURCE_CONTAINERS = (
    "resource_contract", "resources", "resource_catalog", "equipment_catalog",
    "materials_catalog", "inventory", "supplies", "catalog", "price_list",
)
SPLIT_RESOURCE_CONTAINERS = (
    "resource_contracts", "price_contract", "price_contracts", "pricing_contract", "price_catalog",
    "prices", "booking_contract", "booking_contracts", "bookings_contract", "booking_calendar",
    "equipment_bookings", "resource_bookings", "availability_contract", "capacity_contract",
)
SOURCE_KEYS = ("sources", "references", "literature", "evidence", "source_documents",
               "scientific_sources", "source_materials", "reference_list", "citation_list", "source_list")
DOMAIN_KEYS = ("parameter_domains", "domains", "allowed_values", "finite_domains", "levels", "grid",
               "value_domains", "finite_parameter_domains", "parameter_domain", "domain_constraints",
               "constrained_parameters", "allowed_parameter_values")
APPROVAL_KEYS = (
    "approvals", "approval", "approvals_list", "ethics", "safety", "safety_approvals",
    "ethics_approvals", "permits", "regulatory", "compliance", "required_approvals",
    "approval_requirements", "regulatory_approvals", "ethical_review", "safety_review",
)
CONTRACT_KEYS = ("output_contract", "required_output", "output_schema", "output_fields", "required_fields",
                 "output_contracts", "required_outputs", "return_fields", "result_fields", "submission_fields")


def norm_key(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "_", str(s).strip().lower()).strip("_")


def nlookup(d):
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            nk = norm_key(k)
            if nk not in out:
                out[nk] = (k, v)
    return out


def get_any(d, aliases):
    if not isinstance(d, dict):
        return None, None
    lookup = nlookup(d)
    for a in aliases:
        hit = lookup.get(norm_key(a))
        if hit is not None:
            return hit
    return None, None


def path_str(path):
    out = ""
    for part in path:
        if str(part).isdigit():
            out += "[%s]" % part
        else:
            out = (out + "." + str(part)) if out else str(part)
    return out or "$"


def walk(obj, path=(), max_depth=64):
    stack = [(path, obj, 0)]
    while stack:
        p, cur, depth = stack.pop()
        yield p, cur
        if depth >= max_depth:
            continue
        if isinstance(cur, dict):
            stack.extend((p + (str(k),), v, depth + 1) for k, v in reversed(list(cur.items())))
        elif isinstance(cur, list):
            stack.extend((p + (str(i),), v, depth + 1) for i, v in reversed(list(enumerate(cur))))


def as_text(v):
    if v is None:
        return ""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    if isinstance(v, (list, tuple)):
        return " ".join(t for t in (as_text(x) for x in v) if t)
    if isinstance(v, dict):
        parts = []
        for k, x in v.items():
            t = as_text(x)
            if t:
                parts.append(str(k) + ": " + t)
        return "; ".join(parts)
    return str(v)


TEXT_LIMIT = 4000
PLAN_TEXT_LIMIT = 120000


def cap_text(v, limit=TEXT_LIMIT):
    s = as_text(v)
    if len(s) <= limit:
        return s, False
    return s[:limit] + " …[truncated]", True


def _brief(v):
    if isinstance(v, Fraction):
        return str(v)
    if isinstance(v, list):
        return [str(x) for x in v]
    return str(v)


def parse_fraction(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, int):
        return Fraction(v)
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return None
        return Fraction(str(v))
    if isinstance(v, str):
        s = v.strip().replace("\u2212", "-").replace("−", "-")
        if not s:
            return None
        s2 = s.replace(" ", "")
        if re.match(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$", s2):
            s2 = s2.replace(",", "")
        try:
            if "/" in s2:
                a, b = s2.split("/", 1)
                den = Fraction(b)
                if den == 0:
                    return None
                return Fraction(a) / den
            return Fraction(s2)
        except Exception:
            m = re.match(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)", s)
            if m:
                try:
                    return Fraction(m.group(1))
                except Exception:
                    return None
    return None


def split_num_unit(v):
    if isinstance(v, Fraction):
        return v, ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return parse_fraction(v), ""
    if not isinstance(v, str):
        return None, ""
    s = v.strip().replace("\u2212", "-").replace("−", "-")
    m = re.match(r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?:\s*/\s*\d+)?)\s*(.*)$", s)
    if not m:
        return None, s
    num = m.group(1).replace(" ", "")
    return parse_fraction(num), m.group(2).strip()


def truthy(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in ("true", "yes", "1", "y", "是")
    return bool(v)


def load_json(path):
    p = Path(path)
    if not p.is_file():
        return None, "missing input file"
    try:
        return json.loads(p.read_text(encoding="utf-8-sig")), None
    except Exception as exc:
        return None, "cannot parse JSON: %s: %s" % (type(exc).__name__, exc)


TEXT_FILE_EXTS = {".txt", ".md", ".json", ".csv", ".tsv", ".yaml", ".yml", ".html", ".htm",
                  ".xml", ".tex", ".bib", ".log", ".py", ".r", ".js", ".rtf"}
BINARY_FILE_EXTS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".png", ".jpg", ".jpeg",
                    ".tif", ".tiff", ".gif", ".zip", ".gz", ".tar", ".bin", ".h5", ".parquet"}


def is_local_file_ref(ref):
    """True only when ref plausibly points to a local file (not a URL, DOI or label)."""
    if not isinstance(ref, str):
        return False
    s = ref.strip()
    if not s or len(s) > 300 or any(ch in s for ch in "\n\t"):
        return False
    low = s.lower()
    if re.match(r"^[a-z][a-z0-9+.\-]*://", low) or low.startswith(("doi:", "www.", "mailto:", "urn:", "#")):
        return False
    if re.match(r"^10\.\d{4,9}/\S+$", s):
        return False
    base = re.split(r"[#?]", s)[0].replace("\\", "/").rsplit("/", 1)[-1]
    ext = ("." + base.rsplit(".", 1)[-1].lower()) if "." in base else ""
    if ext in TEXT_FILE_EXTS or ext in BINARY_FILE_EXTS:
        return True
    return ("/" in s or "\\" in s) and " " not in s


def load_text(path, limit=8000):
    try:
        p = Path(path)
        if not p.is_file():
            return None
        data = p.read_bytes()[:max(limit * 4, 8192)]
        if data.startswith(b"%PDF") or b"\x00" in data[:4096]:
            return None
        txt = data.decode("utf-8-sig", errors="replace")
        if txt.count("�") > max(8, len(txt) // 20):
            return None
        return txt[:limit]
    except Exception:
        return None


UNIT_ALIASES = {
    "": "", "-": "", "none": "", "na": "",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h", "小时": "h",
    "min": "min", "mins": "min", "minute": "min", "minutes": "min", "分钟": "min",
    "s": "s", "sec": "s", "second": "s", "seconds": "s", "秒": "s",
    "d": "day", "day": "day", "days": "day", "天": "day", "日": "day",
    "c": "degc", "degc": "degc", "deg_c": "degc", "°c": "degc", "℃": "degc",
    "celsius": "degc", "摄氏度": "degc",
    "k": "k", "kelvin": "k",
    "nm": "nm", "um": "um", "µm": "um", "μm": "um", "mm": "mm", "cm": "cm", "m": "m",
    "ul": "ul", "µl": "ul", "μl": "ul", "ml": "ml", "l": "l",
    "ug": "ug", "µg": "ug", "μg": "ug", "mg": "mg", "g": "g", "kg": "kg", "ng": "ng",
    "umol_l": "um", "µmol_l": "um", "mg_ml": "mg/ml", "rpm": "rpm",
    "ph": "ph", "%": "%", "percent": "%", "pct": "%",
    "count": "count", "counts": "count", "plant": "plant", "plants": "plant", "株": "plant",
    "sample": "sample", "samples": "sample", "个": "sample", "reaction": "reaction",
    "well": "well", "batch": "batch", "kit": "kit", "pack": "pack",
    "cylinder": "cylinder", "bottle": "bottle", "tube": "tube", "box": "box",
}


def norm_unit(u):
    if u is None:
        return ""
    s = str(u).strip().lower().replace(" ", "").replace("·", "/")
    return UNIT_ALIASES.get(s, s)


def parse_range(v):
    if v is None:
        return None, None, None
    if isinstance(v, dict):
        lk = nlookup(v)
        if "range" in lk and len(lk) <= 2:
            return parse_range(lk["range"][1])
        lo = next((lk[k][1] for k in ("min", "low", "lo", "lower") if k in lk), None)
        hi = next((lk[k][1] for k in ("max", "high", "hi", "upper") if k in lk), None)
        unit = next((lk[k][1] for k in ("unit", "range_unit", "units") if k in lk), None)
        if lo is not None and hi is not None:
            a, _ = split_num_unit(lo)
            b, _ = split_num_unit(hi)
            return a, b, (str(unit) if unit else None)
        return None, None, None
    if isinstance(v, (list, tuple)) and len(v) == 2:
        a, ua = split_num_unit(v[0])
        b, ub = split_num_unit(v[1])
        return a, b, (ua or ub or None)
    if isinstance(v, str):
        s = v.strip()
        m = re.match(r"^\s*[\[\(]?\s*(-?\d+(?:\.\d+)?)\s*(?:-|–|—|~|to|至|,)\s*(-?\d+(?:\.\d+)?)\s*[\]\)]?\s*(.*)$", s)
        if m:
            return Fraction(m.group(1)), Fraction(m.group(2)), (m.group(3).strip() or None)
    return None, None, None


def parse_minutes(v, unit=""):
    fr, u = split_num_unit(v)
    if fr is None:
        return None
    uu = norm_unit(u or unit)
    if uu == "h":
        return fr * 60
    if uu == "day":
        return fr * 1440
    if uu == "s":
        return fr / 60
    return fr


def parse_days(v, unit=""):
    fr, u = split_num_unit(v)
    if fr is None:
        return None
    uu = norm_unit(u or unit)
    if uu == "h":
        return fr / 24
    if uu == "min":
        return fr / 1440
    if uu == "s":
        return fr / 86400
    return fr


def parse_hours(v):
    if isinstance(v, dict):
        lk = nlookup(v)
        for n in ("hours", "value", "amount", "available", "total", "duration", "duration_hours"):
            if n in lk:
                return parse_hours(lk[n][1])
        return None
    fr, u = split_num_unit(v)
    if fr is None:
        return None
    uu = norm_unit(u)
    if uu == "min":
        return fr / 60
    if uu == "day":
        return fr * 24
    if uu == "s":
        return fr / 3600
    return fr


def parse_qty(v):
    if isinstance(v, dict):
        lk = nlookup(v)
        for n in ("quantity", "qty", "amount", "value", "count", "units", "on_hand", "stock", "available", "total"):
            if n in lk:
                return parse_qty(lk[n][1])
        return None
    fr, _ = split_num_unit(v)
    return fr if fr is not None else parse_fraction(v)


def parse_lead_days(v):
    if isinstance(v, dict):
        lk = nlookup(v)
        if "hours" in lk:
            h = parse_fraction(lk["hours"][1])
            return None if h is None else h / 24
        if "weeks" in lk:
            w = parse_fraction(lk["weeks"][1])
            return None if w is None else w * 7
        for n in ("days", "lead_days", "lead_time_days", "value", "duration_days", "amount", "count"):
            if n in lk:
                return parse_days(lk[n][1])
        return None
    return parse_days(v)


def _clock_minutes(s):
    m = re.search(r"(?:^|[T\s])(\d{1,2}):(\d{2})", str(s))
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    return None


def parse_iso_days(start, end):
    try:
        a = date.fromisoformat(str(start)[:10])
        b = date.fromisoformat(str(end)[:10])
        return Fraction((b - a).days)
    except Exception:
        return None


def norm_status(v):
    if v is None:
        return None
    s = str(v).strip().lower()
    table = {
        "available": "available", "in_stock": "available", "ok": "available", "ready": "available",
        "active": "available", "normal": "available", "可用": "available", "在库": "available", "正常": "available",
        "out_of_stock": "out_of_stock", "outofstock": "out_of_stock", "sold_out": "out_of_stock",
        "depleted": "out_of_stock", "缺货": "out_of_stock", "无库存": "out_of_stock",
        "unavailable": "unavailable", "maintenance": "unavailable", "offline": "unavailable",
        "disabled": "unavailable", "retired": "unavailable", "停用": "unavailable", "维修": "unavailable",
        "不可用": "unavailable", "故障": "unavailable",
        "needs_purchase": "needs_purchase", "on_order": "needs_purchase", "to_order": "needs_purchase",
        "procurement": "needs_purchase", "采购": "needs_purchase", "待采购": "needs_purchase", "在途": "needs_purchase",
        "outsourced": "outsourced", "external": "outsourced", "外协": "outsourced",
        "pending": "pending", "in_review": "pending", "submitted": "pending", "applied": "pending",
        "申请中": "pending", "待批": "pending", "审核中": "pending",
        "approved": "approved", "passed": "approved", "通过": "approved", "已批准": "approved", "有效": "approved",
        "denied": "denied", "rejected": "denied", "revoked": "denied", "拒绝": "denied", "撤销": "denied",
        "expired": "expired", "过期": "expired",
        "not_required": "not_required", "none_required": "not_required", "na": "not_required",
        "n/a": "not_required", "无需": "not_required", "不需要": "not_required",
        "unknown": "unknown", "未定": "unknown", "未知": "unknown",
    }
    return table.get(s, s)


def booking_hours(v):
    if isinstance(v, dict):
        lk = nlookup(v)
        if "hours" in lk:
            return parse_hours(lk["hours"][1])
        if "duration_hours" in lk:
            return parse_hours(lk["duration_hours"][1])
        if "duration_min" in lk or "duration_minutes" in lk:
            m = parse_minutes(gget(lk, "duration_min", "duration_minutes"))
            return None if m is None else m / 60
        if "duration" in lk:
            d = parse_hours(lk["duration"][1])
            if d is not None:
                return d
        if "minutes" in lk or "min" in lk:
            m = parse_minutes(gget(lk, "minutes", "min"))
            if m is not None:
                return m / 60
        a = gget(lk, "start", "start_time", "from", "begin", "start_at")
        b = gget(lk, "end", "end_time", "to", "finish", "end_at")
        if a is not None and b is not None:
            x = _clock_minutes(a)
            y = _clock_minutes(b)
            if x is None or y is None:
                xn = parse_fraction(a)
                yn = parse_fraction(b)
                x = None if xn is None else xn * 60
                y = None if yn is None else yn * 60
            if x is not None and y is not None:
                if y < x:
                    y += 24 * 60
                return Fraction(y - x) / 60
        return None
    fr = parse_hours(v)
    return fr if fr is not None else None


def normalize_resource(item, path=()):
    loc = path_str(path)
    if isinstance(item, str):
        item = {"name": item}
    if not isinstance(item, dict):
        return None
    lk = nlookup(item)
    def pick(*names):
        for n in names:
            if norm_key(n) in lk:
                return lk[norm_key(n)][1]
        return None
    rid = pick("id", "resource_id", "equipment_id", "material_id", "code", "key", "resource", "name", "title")
    name = pick("name", "title", "label") or rid
    kind_text = str(pick("kind", "type", "category", "class", "resource_type", "item_type") or "").lower()
    if any(w in kind_text for w in ("equipment", "device", "instrument", "设备", "仪器")):
        kind = "equipment"
    elif any(w in kind_text for w in ("sample", "样本")):
        kind = "sample"
    elif any(w in kind_text for w in ("material", "reagent", "consumable", "supply", "材料", "试剂", "耗材")):
        kind = "material"
    elif any(w in kind_text for w in ("service", "room", "服务", "机时")):
        kind = "service"
    elif any(k in lk for k in ("available_hours", "booked_hours", "bookings", "bookings_hours", "booked_slots",
                               "booking_slots", "range", "range_spec", "model", "price_unit", "hourly_rate",
                               "rate_per_hour", "price_per_hour", "price_per_day", "operating_hours")):
        kind = "equipment"
    elif any(k in lk for k in ("stock", "on_hand", "qty_on_hand", "units_in_stock", "control_role", "hazard",
                               "hazardous", "lead_time_days", "storage_condition", "procurement_required")):
        kind = "material"
    else:
        kind = "resource"
    rng_raw = pick("range", "range_spec", "measurement_range", "spec_range", "detection_range")
    lo = hi = None
    unit_r = pick("range_unit", "unit_of_range", "range_units")
    if rng_raw is not None:
        lo, hi, u = parse_range(rng_raw)
        unit_r = unit_r or u
    else:
        lo, hi, u = parse_range([pick("range_min", "min_value", "min"), pick("range_max", "max_value", "max")])
        unit_r = unit_r or u
    price_raw = None
    price_key = None
    for pn in ("price", "unit_price", "cost", "unit_cost", "fee", "rate", "hourly_rate", "rate_per_hour",
               "price_per_hour", "daily_rate", "price_per_day", "cost_per_hour", "cost_per_unit", "list_price"):
        if norm_key(pn) in lk:
            price_key = norm_key(pn)
            price_raw = lk[price_key][1]
            break
    price = None
    if isinstance(price_raw, dict):
        price = parse_qty(gget(nlookup(price_raw), "amount", "value", "price", "rate", "unit_price", "cost"))
    else:
        price, _pu = split_num_unit(price_raw)
    price_unit_raw = pick("price_unit", "billing", "charge_unit", "cost_unit", "fee_unit",
                          "pricing_unit", "charge_basis", "billing_unit", "per")
    if isinstance(price_raw, dict):
        price_unit_raw = price_unit_raw or gget(nlookup(price_raw), "unit", "price_unit", "per", "billing", "basis")
    if price_unit_raw is None and price_key:
        if "hour" in price_key or "hourly" in price_key:
            price_unit_raw = "per_hour"
        elif "day" in price_key or "daily" in price_key:
            price_unit_raw = "per_day"
    if price_unit_raw is None and kind == "equipment":
        price_unit_raw = pick("unit", "units", "billing_unit")
    if price_unit_raw is None:
        uraw = pick("unit", "units", "unit_name", "price_units")
        if uraw is not None and re.search(
                r"(per|/|hour|day|unit|item|sample|kg|mg|ml|reaction|次|小时|天|个|份)", str(uraw).lower()):
            price_unit_raw = uraw
    pu_norm = None
    if price_unit_raw is not None:
        ps = str(price_unit_raw).strip().lower()
        if "day" in ps or "天" in ps or ps in ("/d", "d", "d-1"):
            pu_norm = "per_day"
        elif "hour" in ps or "hr" in ps or "小时" in ps or ps in ("/h", "h", "h-1"):
            pu_norm = "per_hour"
        else:
            pu_norm = "per_unit"
    stock_fr = parse_qty(pick("stock", "on_hand", "quantity", "available_qty", "inventory", "qty_available",
                              "stock_units", "units_in_stock", "qty_on_hand", "available_quantity", "remaining"))
    lead_raw = pick("lead_time_days", "lead_days", "procurement_days", "delivery_days", "lead_time",
                    "order_lead_days")
    lead_days = parse_lead_days(lead_raw) if lead_raw is not None else None
    booked_raw = pick("booked_hours", "reserved_hours", "hours_booked", "occupied_hours")
    bookings_raw = pick("bookings", "reservations", "schedule", "booking_slots", "booked_slots", "booking_records",
                        "slots", "time_slots", "booking_windows")
    bookings_list = []
    if isinstance(bookings_raw, list):
        for b in bookings_raw:
            bh = booking_hours(b)
            if bh is not None:
                bookings_list.append(bh)
    elif isinstance(bookings_raw, dict):
        bh = booking_hours(bookings_raw)
        if bh is not None:
            bookings_list.append(bh)
    if booked_raw is None and not bookings_list and any(
            w in norm_key(path_str(path)) for w in ("booking", "reserv", "occup", "slot")):
        if any(k in lk for k in ("start", "start_time", "end", "end_time", "from", "to", "hours",
                                 "duration", "duration_hours", "duration_min", "duration_minutes", "minutes", "min")):
            bh = booking_hours(item)
            if bh is not None:
                booked_raw = bh
    proc_req = pick("procurement_required", "requires_purchase")
    sens = pick("sensitive", "perishable")
    return {
        "id": str(rid) if rid is not None else None,
        "name": str(name) if name is not None else None,
        "kind": kind,
        "model": pick("model", "specification", "spec", "cat_no"),
        "range": [lo, hi] if lo is not None and hi is not None else None,
        "range_unit": str(unit_r) if unit_r else None,
        "price": price,
        "price_unit": pu_norm,
        "stock": stock_fr,
        "status": norm_status(pick("status", "availability", "state", "stock_status")),
        "available_hours": parse_hours(pick("available_hours", "capacity_hours", "free_hours", "hours_available",
                                           "operating_hours", "total_hours", "host_hours")),
        "booked_hours": parse_hours(booked_raw),
        "bookings_hours": bookings_list,
        "lead_time_days": lead_days,
        "hazard": as_text(pick("hazard", "hazards", "hazardous", "hazard_class", "safety", "danger",
                               "risk_note", "hazard_note", "hazard_description")),
        "control_role": str(pick("control_role", "role_in_design")).strip().lower() if pick("control_role", "role_in_design") else None,
        "control_purpose": as_text(pick("control_purpose", "purpose")),
        "substitute": pick("substitute", "substitute_id", "material_substitute", "equipment_substitute",
                           "alternative", "alternate", "fallback_resource", "backup_resource"),
        "storage_condition": as_text(pick("storage_condition", "storage", "storage_requirements",
                                          "preservation", "store_condition")),
        "procurement_required": truthy(proc_req) if proc_req is not None else None,
        "sensitive": truthy(sens) if sens is not None else None,
        "note": as_text(pick("note", "notes", "description", "constraints")),
        "locator": loc,
    }


def inside_any(path, prefixes):
    for pref in prefixes:
        if len(path) >= len(pref) and tuple(path[:len(pref)]) == tuple(pref):
            return True
    return False


def extract_sources(obj, base_dir=None):
    found = []
    seen = set()
    for path, val in walk(obj):
        if not path or norm_key(path[-1]) not in [norm_key(k) for k in SOURCE_KEYS]:
            continue
        if isinstance(val, (str, int, float)):
            continue
        items = []
        if isinstance(val, list):
            items = [(path + (str(i),), it) for i, it in enumerate(val)]
        elif isinstance(val, dict):
            lk = nlookup(val)
            if any(k in lk for k in ("quote", "text", "excerpt", "content", "locator", "title", "id", "source_id",
                                     "citation", "snippet", "file", "url")):
                items = [(path, val)]
            else:
                for k, v in val.items():
                    if isinstance(v, dict):
                        vlk = nlookup(v)
                        if not any(x in vlk for x in ("id", "source_id", "ref", "code", "key")):
                            nv = dict(v)
                            nv["id"] = k
                            v = nv
                        items.append((path + (str(k),), v))
                    else:
                        items.append((path + (str(k),), {"id": k, "quote": v} if isinstance(v, str) else v))
        for p, it in items:
            if isinstance(it, str):
                it = {"quote": it}
            if not isinstance(it, dict):
                continue
            lk = nlookup(it)
            def sp(*names):
                for n in names:
                    if norm_key(n) in lk:
                        return lk[norm_key(n)][1]
                return None
            sid = sp("id", "source_id", "ref", "code", "key", "ref_id")
            quote = as_text(sp("quote", "text", "excerpt", "content", "summary", "passage",
                               "citation", "snippet", "abstract", "claim", "verbatim"))
            raw_file_ref = sp("file", "path", "source_path", "file_path", "document", "attachment", "source_file")
            file_ref = str(raw_file_ref).strip() if is_local_file_ref(raw_file_ref) else None
            loc_parts = []
            for k in ("locator", "location", "file", "path", "source_path", "file_path", "document", "attachment",
                      "url", "page", "pages", "lines", "section", "doi", "pmid"):
                v = sp(k)
                if v is not None and str(v).strip():
                    loc_parts.append(str(v).strip() if not loc_parts else "%s=%s" % (k, v))
            loc = " | ".join(loc_parts)
            file_read = False
            file_missing = False
            file_binary = False
            if not quote and file_ref:
                rel = file_ref.replace(chr(92), "/")
                cands = ([Path(base_dir) / rel] if base_dir is not None else []) + [Path(rel), Path(file_ref)]
                candidate = next((c for c in cands if c.is_file()), None)
                if candidate is None and base_dir is not None:
                    name = rel.rsplit("/", 1)[-1]
                    if name and "." in name:
                        try:
                            hits = sorted(q for q in Path(base_dir).rglob(name) if q.is_file())
                        except Exception:
                            hits = []
                        if hits:
                            candidate = hits[0]
                if candidate is None:
                    file_missing = True
                else:
                    txt = load_text(candidate)
                    if txt:
                        quote = txt
                        file_read = True
                    elif candidate.stat().st_size > 0:
                        file_binary = True
                    else:
                        file_read = True
            quote, quote_truncated = cap_text(quote)
            rec = {"id": str(sid) if sid is not None else "S%d" % (len(found) + 1),
                   "title": as_text(sp("title", "name", "label")),
                   "locator": loc, "quote": quote, "file_read": file_read,
                   "file_ref": file_ref, "file_missing": file_missing,
                   "file_binary": file_binary, "quote_truncated": quote_truncated,
                   "kind": as_text(sp("kind", "type")), "path": path_str(p)}
            key = (rec["id"], rec["locator"], rec["quote"][:120])
            if key not in seen:
                seen.add(key)
                found.append(rec)
    return found


def _range_step_values(d):
    lk = nlookup(d)
    lo = parse_fraction(gget(lk, "min", "low", "from", "start", "lower"))
    hi = parse_fraction(gget(lk, "max", "high", "to", "end", "upper"))
    step = gget(lk, "step", "increment", "interval", "by")
    st = parse_fraction(step) if step is not None else None
    if lo is None or hi is None or st is None or st <= 0 or lo > hi:
        return None
    vals = []
    cur = lo
    for _ in range(2000):
        if cur > hi:
            break
        vals.append(str(cur))
        cur += st
    return vals if vals else None


def extract_domains(obj, skip_prefixes=()):
    out = {}
    seen_keys = set()
    vnames = ("allowed", "values", "domain", "levels", "list", "options", "choices", "set",
              "allowed_values", "members")
    for path, val in walk(obj):
        if not path or norm_key(path[-1]) not in [norm_key(k) for k in DOMAIN_KEYS]:
            continue
        if inside_any(path, skip_prefixes):
            continue
        entries = []
        if isinstance(val, dict):
            for k, v in val.items():
                if norm_key(k) in ("unit", "units", "note", "notes", "description", "comment"):
                    continue
                unit = None
                raw_vals = v
                if isinstance(v, dict):
                    lk = nlookup(v)
                    unit = gget(lk, "unit", "units", "measure_unit")
                    raw_vals = next((lk[n][1] for n in vnames if n in lk), None)
                    if raw_vals is None:
                        raw_vals = _range_step_values(v)
                if isinstance(raw_vals, (list, tuple)):
                    entries.append((str(k), list(raw_vals), path + (str(k),), unit))
        elif isinstance(val, list):
            for i, it in enumerate(val):
                if isinstance(it, dict):
                    lk = nlookup(it)
                    nm = next((lk[n][1] for n in ("name", "parameter", "key", "param", "variable") if n in lk), None)
                    unit = gget(lk, "unit", "units", "measure_unit")
                    raw_vals = next((lk[n][1] for n in vnames if n in lk), None)
                    if raw_vals is None and ("min" in lk or "low" in lk):
                        raw_vals = _range_step_values(it)
                    if nm is not None and isinstance(raw_vals, (list, tuple)):
                        entries.append((str(nm), list(raw_vals), path + (str(i),), unit))
        for name, raw_vals, p, unit in entries:
            nk = norm_key(name)
            if nk in seen_keys:
                continue
            seen_keys.add(nk)
            vals = []
            for x in raw_vals:
                if isinstance(x, dict):
                    lk = nlookup(x)
                    x = next((lk[n][1] for n in ("value", "name", "label") if n in lk), x)
                if isinstance(x, Fraction):
                    x = str(x)
                vals.append({"raw": x, "num": parse_fraction(x)})
            rec = {"name": name, "values": vals, "raw_values": raw_vals, "locator": path_str(p)}
            if unit is not None and str(unit).strip():
                rec["unit"] = str(unit).strip()
            out[nk] = rec
    return out


BUDGET_KEYS = ("budget_cap", "max_cost", "cost_cap", "budget_limit", "budget_usd", "total_budget", "budget",
               "cost_budget", "budget_ceiling", "budget_max", "max_budget", "max_budget_usd", "budget_cap_usd",
               "cost_limit", "spending_cap")
TIME_KEYS = ("time_cap_hours", "max_hours", "time_limit_hours", "bench_hours_cap", "active_hours_cap",
             "lab_hours", "time_cap", "time_limit", "max_active_hours", "active_hours_limit", "total_hours_cap",
             "hours_cap", "max_bench_hours", "max_lab_hours", "bench_time_cap", "time_budget_hours", "hour_cap")
DEADLINE_KEYS = ("deadline_days", "max_days", "deadline_day", "project_deadline_days", "duration_cap_days",
                 "deadline", "max_project_days", "days_limit", "total_days_cap", "timeline_cap_days",
                 "deadline_day_limit", "project_duration_cap_days", "max_calendar_days")
MIN_SAMPLE_KEYS = ("min_samples", "minimum_samples", "min_n", "min_sample_size", "minimum_sample_size")
AVAIL_SAMPLE_KEYS = ("sample_availability", "available_samples", "samples_available", "n_samples_available",
                     "available_sample_count", "sample_pool", "available_n", "samples_available_count", "sample_supply")
START_DATE_KEYS = ("start_date", "planned_start_date", "order_date", "project_start_date", "project_start")
END_DATE_KEYS = ("deadline_date", "end_date", "project_end_date", "due_date")
ORDER_DAY_KEYS = ("order_day", "planned_order_day", "day_zero", "order_start_day", "day0")
HOURS_PER_DAY_KEYS = ("hours_per_day", "working_hours_per_day", "bench_hours_per_day", "hours_per_working_day",
                      "daily_hours", "bench_hours")


def search_assignment(obj, names, skip_prefixes=()):
    wanted = {norm_key(n) for n in names}
    hits = []
    for path, val in walk(obj):
        if not path or inside_any(path, skip_prefixes):
            continue
        if norm_key(path[-1]) in wanted:
            hits.append((path, val))
    if not hits:
        return None, None
    hits.sort(key=lambda pv: (len(pv[0]), 0 if any(norm_key(x) in ("resource_contract", "contract") for x in pv[0][:-1]) else 1))
    return hits[0][1], path_str(hits[0][0])


def _loose_contract(obj, skip_prefixes, must, any_of, exclude=()):
    hits = []
    for p, val in walk(obj):
        if not p or inside_any(p, skip_prefixes):
            continue
        if not isinstance(val, (int, float, str, dict)):
            continue
        if any(norm_key(x) in ("candidate_plans", "plans", "candidate_plan", "plan_versions") for x in p):
            continue
        nk = norm_key(p[-1])
        if any(w in nk for w in must) and any(w in nk for w in any_of) and not any(e in nk for e in exclude):
            hits.append((len(p), p, val))
    if not hits:
        return None, None
    hits.sort(key=lambda x: (x[0], x[1]))
    return hits[0][2], path_str(hits[0][1])


def extract_contract(obj, skip_prefixes=()):
    assumption_hits = []
    budget_raw, budget_loc = search_assignment(obj, BUDGET_KEYS, skip_prefixes)
    if budget_raw is None:
        budget_raw, budget_loc = _loose_contract(obj, skip_prefixes, ("budget", "cost"),
                                                 ("cap", "limit", "max", "ceiling", "total"))
    currency = None
    budget_cap = None
    if isinstance(budget_raw, dict):
        lk = nlookup(budget_raw)
        currency = as_text(next((lk[n][1] for n in ("currency", "unit", "code") if n in lk), "")) or None
        amt = next((lk[n][1] for n in ("amount", "value", "max", "cap", "limit") if n in lk), None)
        budget_cap = parse_fraction(amt)
    else:
        fr, unit_txt = split_num_unit(budget_raw)
        budget_cap = fr
        if unit_txt and re.match(r"^[A-Za-z]{3}$", unit_txt.strip()):
            currency = unit_txt.strip()
    cur_raw, _ = search_assignment(obj, ("currency", "currency_code", "cost_unit"), skip_prefixes)
    if cur_raw and not isinstance(cur_raw, (dict, list)):
        currency = currency or str(cur_raw).strip()
    time_raw, time_loc = search_assignment(obj, TIME_KEYS, skip_prefixes)
    if time_raw is None:
        time_raw, time_loc = _loose_contract(obj, skip_prefixes, ("time", "hour"), ("cap", "limit", "max"),
                                             ("per_day", "daily", "per_week", "sample", "lead"))
    time_cap = parse_hours(time_raw)
    if isinstance(time_raw, str) and norm_unit(split_num_unit(time_raw)[1]) == "day":
        assumption_hits.append("time cap given in days converted")
    deadline_raw, deadline_loc = search_assignment(obj, DEADLINE_KEYS, skip_prefixes)
    if deadline_raw is None:
        deadline_raw, deadline_loc = _loose_contract(obj, skip_prefixes, ("deadline",),
                                                     ("day", "days", "limit", "cap", "max"), ("date",))
    deadline_days = parse_fraction(deadline_raw)
    min_raw, _ = search_assignment(obj, MIN_SAMPLE_KEYS, skip_prefixes)
    avail_raw, _ = search_assignment(obj, AVAIL_SAMPLE_KEYS, skip_prefixes)
    if avail_raw is None:
        avail_raw, _ = _loose_contract(obj, skip_prefixes, ("sample",), ("avail", "pool", "supply", "stock"))
    sdate_raw, _ = search_assignment(obj, START_DATE_KEYS, skip_prefixes)
    edate_raw, _ = search_assignment(obj, END_DATE_KEYS, skip_prefixes)
    sdate = str(sdate_raw).strip() if isinstance(sdate_raw, str) and re.match(r"^\d{4}-\d{2}-\d{2}", str(sdate_raw).strip()) else None
    edate = str(edate_raw).strip() if isinstance(edate_raw, str) and re.match(r"^\d{4}-\d{2}-\d{2}", str(edate_raw).strip()) else None
    if deadline_days is None and sdate and edate:
        deadline_days = parse_iso_days(sdate, edate)
    order_day = parse_qty(search_assignment(obj, ORDER_DAY_KEYS, skip_prefixes)[0])
    hpd = parse_qty(search_assignment(obj, HOURS_PER_DAY_KEYS, skip_prefixes)[0])
    note = ""
    note_raw, _ = search_assignment(obj, ("note", "notes", "contract_note"), skip_prefixes)
    if isinstance(note_raw, str):
        note = note_raw.strip()
    resources = extract_resources(obj, skip_prefixes)
    found = bool(resources or budget_cap is not None or time_cap is not None or deadline_days is not None)
    return {
        "found": found,
        "currency": currency or "unspecified",
        "budget_cap": budget_cap, "budget_locator": budget_loc,
        "time_cap_hours": time_cap, "time_locator": time_loc,
        "deadline_days": deadline_days, "deadline_locator": deadline_loc,
        "min_samples": parse_qty(min_raw),
        "sample_availability": parse_qty(avail_raw),
        "start_date": sdate, "deadline_date": edate,
        "order_day": order_day, "hours_per_day": hpd,
        "note": note, "resources": resources,
        "parse_assumptions": assumption_hits,
    }


RESOURCE_WRAPPER_KEYS = ("resources", "items", "entries", "records", "list", "catalog", "inventory",
                         "equipment", "materials")
RESOURCE_ID_KEYS = ("id", "resource_id", "equipment_id", "material_id", "code", "key", "resource")
RESOURCE_FEATURE_KEYS = ("price", "unit_price", "unit_cost", "stock", "available_hours", "booked_hours",
                         "lead_time_days", "range", "range_spec", "bookings", "hourly_rate", "rate_per_hour",
                         "price_per_hour", "price_per_day", "price_unit", "booked_slots", "booking_slots",
                         "operating_hours")
RESOURCE_META_KEYS = ("currency", "currency_code", "note", "notes", "policy", "rules", "terms", "unit", "units",
                      "basis", "description", "valid_from", "valid_until", "effective_date", "as_of")


def _resource_meta_key(k):
    k = norm_key(k)
    if k in RESOURCE_META_KEYS:
        return True
    return any(w in k for w in ("budget", "deadline", "time_cap", "sample_avail", "min_sample", "order_day",
                                "hours_per_day"))


def _resource_items(path, val, items):
    if isinstance(val, list):
        items.extend((path + (str(i),), x) for i, x in enumerate(val) if isinstance(x, (dict, str)))
        return
    if not isinstance(val, dict):
        return
    lk = nlookup(val)
    if any(k in lk for k in RESOURCE_ID_KEYS + ("name", "title")) and any(k in lk for k in RESOURCE_FEATURE_KEYS):
        items.append((path, val))
        return
    wrapped = False
    for w in RESOURCE_WRAPPER_KEYS:
        if w in lk and isinstance(lk[w][1], (dict, list)):
            wrapped = True
            _resource_items(path + (str(w),), lk[w][1], items)
    if wrapped:
        return
    for k, v in val.items():
        if _resource_meta_key(k):
            continue
        if isinstance(v, dict):
            vlk = nlookup(v)
            if not any(x in vlk for x in RESOURCE_ID_KEYS):
                nv = dict(v)
                nv["id"] = k
                v = nv
            items.append((path + (str(k),), v))
        elif isinstance(v, str):
            items.append((path + (str(k),), {"name": k, "note": v}))
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            ptx = norm_key(path_str(path) + " " + str(k))
            if any(w in ptx for w in ("price", "cost", "fee", "rate")):
                items.append((path + (str(k),), {"id": k, "price": v}))
            elif any(w in ptx for w in ("book", "reserv", "occup", "slot")):
                items.append((path + (str(k),), {"id": k, "booked_hours": v}))
            elif any(w in ptx for w in ("stock", "inventory", "supply", "supplies", "material")):
                items.append((path + (str(k),), {"id": k, "stock": v}))


def extract_resources(obj, skip_prefixes=()):
    items = []
    container_set = {norm_key(k) for k in RESOURCE_CONTAINERS}
    split_set = {norm_key(k) for k in SPLIT_RESOURCE_CONTAINERS}
    handled = []
    for path, val in walk(obj):
        if not path or inside_any(path, skip_prefixes) or inside_any(path, handled):
            continue
        nk = norm_key(path[-1])
        if (nk in container_set or nk in split_set) and isinstance(val, (dict, list)):
            _resource_items(path, val, items)
            handled.append(path)
    if not items:
        for path, val in walk(obj):
            if not path or inside_any(path, skip_prefixes) or not isinstance(val, dict):
                continue
            lk = nlookup(val)
            if (any(k in lk for k in RESOURCE_ID_KEYS + ("name",))
                    and any(n in lk for n in RESOURCE_FEATURE_KEYS)):
                items.append((path, val))
    resources = []
    by_key = {}
    for p, item in items:
        norm = normalize_resource(item, p)
        if not norm:
            continue
        key = norm["id"] or norm["name"] or ""
        if not key:
            continue
        if key in by_key:
            tgt = by_key[key]
            for k, v in norm.items():
                if k == "locator":
                    continue
                if k == "name" and tgt.get("name") in (None, "", tgt.get("id")) and v not in (None, "", tgt.get("id")):
                    tgt[k] = v
                    continue
                if k == "kind" and tgt.get("kind") in (None, "", "resource") and v not in (None, "", "resource"):
                    tgt[k] = v
                    continue
                if tgt.get(k) in (None, "", []) and v not in (None, "", []):
                    tgt[k] = v
                elif (k in ("price", "stock", "status", "available_hours", "booked_hours", "lead_time_days", "range")
                      and v not in (None, "", []) and tgt.get(k) not in (None, "", []) and tgt.get(k) != v):
                    desc = "%s: %s vs %s" % (k, _brief(tgt.get(k)), _brief(v))
                    tgt.setdefault("merge_conflicts", [])
                    if desc not in tgt["merge_conflicts"]:
                        tgt["merge_conflicts"].append(desc)
            continue
        by_key[key] = norm
        resources.append(norm)
    return resources


PLAN_FEATURE_SET = {norm_key(k) for k in PLAN_FEATURES}
PLAN_CONTAINER_SET = {norm_key(k) for k in PLAN_CONTAINERS}


def is_plan_like(d):
    if not isinstance(d, dict):
        return False
    nk = set(nlookup(d).keys())
    return len(nk & PLAN_FEATURE_SET) >= 3


def extract_plans(obj):
    chosen = None
    best = None
    for path, val in walk(obj):
        if not path or norm_key(path[-1]) not in PLAN_CONTAINER_SET:
            continue
        if isinstance(val, (str, int, float)):
            continue
        items = []
        if isinstance(val, list):
            for i, it in enumerate(val):
                if isinstance(it, (dict, str)):
                    items.append((path + (str(i),), it))
        elif isinstance(val, dict):
            if is_plan_like(val):
                items.append((path, val))
            else:
                for k, it in val.items():
                    if isinstance(it, dict):
                        vlk = nlookup(it)
                        if not any(x in vlk for x in ("plan_id", "id", "candidate_id", "version_id")):
                            nv = dict(it)
                            nv["plan_id"] = k
                            it = nv
                        items.append((path + (str(k),), it))
                    elif isinstance(it, str):
                        items.append((path + (str(k),), it))
        if not items:
            continue
        score = (len(path), -sum(1 for _, it in items if is_plan_like(it)), -len(items))
        if best is None or score < best:
            best = score
            chosen = items
    if not chosen:
        candidates = []
        for path, val in walk(obj):
            if is_plan_like(val):
                candidates.append((path, val))
        candidates.sort(key=lambda pv: (len(pv[0]), pv[0]))
        picked = []
        picked_paths = []
        for path, val in candidates:
            if any(len(path) > len(pp) and tuple(path[:len(pp)]) == tuple(pp) for pp in picked_paths):
                continue
            picked.append((path, val))
            picked_paths.append(path)
        chosen = picked
    plans = []
    prefixes = []
    for path, it in chosen:
        plan = normalize_plan(it, path, len(plans))
        if plan is not None:
            plans.append(plan)
            prefixes.append(path)
    plans.sort(key=lambda p: (p["_sort_version"], p["_order_index"], p["plan_id"]))
    return plans, prefixes


def gget(lk, *names):
    for n in names:
        k = norm_key(n)
        if k in lk:
            return lk[k][1]
    return None


def _pairs(val):
    if isinstance(val, list):
        return [(str(i), v) for i, v in enumerate(val)]
    if isinstance(val, dict):
        return [(str(k), v) for k, v in val.items()]
    return []


def _infer_role(text, explicit=None):
    s = (str(explicit or "") + " " + str(text or "")).lower()
    if any(w in s for w in ("indep", "自变量", "treatment", "factor", "dosage", "dose",
                            "predictor", "explanatory", "feature", "exposure")):
        return "independent"
    if any(w in s for w in ("depend", "因变量", "response", "outcome", "readout")):
        return "dependent"
    if any(w in s for w in ("confound", "control", "covariat", "nuisance", "block", "混杂", "控制变量", "协变量")):
        return "confounder"
    return str(explicit).strip().lower() if explicit else "unspecified"


def _norm_variables(val):
    out = []
    for key, item in _pairs(val):
        if isinstance(item, str):
            out.append({"name": item, "role": _infer_role(item), "unit": None, "method": None, "range": None, "raw": item})
            continue
        if not isinstance(item, dict):
            continue
        lk = nlookup(item)
        name = as_text(gget(lk, "name", "variable", "factor", "symbol")) or key
        role_raw = gget(lk, "role", "type", "kind")
        role = _infer_role(name, role_raw)
        unit = gget(lk, "unit", "units")
        method = as_text(gget(lk, "method", "measurement", "measure", "assay", "operation", "protocol"))
        rng = gget(lk, "range", "levels", "values", "settings", "concentrations")
        out.append({"name": name, "role": role, "unit": str(unit) if unit is not None else None,
                    "method": method or None, "range": rng, "raw": item})
    return out


def _infer_control_type(text, explicit=None):
    s = (str(explicit or "") + " " + str(text or "")).lower()
    if any(w in s for w in ("positive", "reference", "阳性", "参比", "crm", "标准物质", "标准品",
                            "standard", "标准")):
        return "positive"
    if any(w in s for w in ("negative", "blank", "vehicle", "solvent", "空白", "阴性", "溶剂")):
        return "negative"
    return "other"


def _norm_controls(val):
    out = []
    for key, item in _pairs(val):
        if isinstance(item, str):
            out.append({"name": item, "type": _infer_control_type(item), "purpose": None, "material": None, "raw": item})
            continue
        if not isinstance(item, dict):
            continue
        lk = nlookup(item)
        name = as_text(gget(lk, "name", "control", "label")) or key
        typ = gget(lk, "type", "role", "kind", "control_type")
        mat = gget(lk, "material", "resource_id", "control_material", "reagent", "substance")
        if isinstance(mat, dict):
            mlk = nlookup(mat)
            mat = gget(mlk, "id", "resource_id", "name")
        out.append({"name": name, "type": _infer_control_type(name, typ),
                    "purpose": as_text(gget(lk, "purpose", "function", "rationale")) or None,
                    "material": str(mat) if mat is not None else None, "raw": item})
    return out


def _norm_equipment(val):
    out = []
    for key, item in _pairs(val):
        if isinstance(item, str):
            out.append({"id": item, "name": item, "model": None, "range": None, "range_unit": None, "raw": item})
            continue
        if not isinstance(item, dict):
            continue
        lk = nlookup(item)
        name = as_text(gget(lk, "name", "equipment", "device", "instrument")) or key
        rid = gget(lk, "id", "resource_id", "equipment_id", "model")
        rng = gget(lk, "range", "range_spec", "measurement_range")
        lo, hi, u = parse_range(rng)
        unit_r = gget(lk, "range_unit", "unit_of_range", "units") or u
        explicit_fixed = gget(lk, "hours_used", "occupancy_hours", "fixed_hours", "usage_hours",
                              "fixed_usage_hours", "planned_hours", "duration_hours")
        explicit_var = gget(lk, "hours_per_sample", "per_sample_hours", "per_sample_h", "occupancy_per_sample_hours",
                            "per_sample_usage_hours")
        out.append({"id": str(rid) if rid is not None else name, "name": name,
                    "model": gget(lk, "model", "spec", "specification"),
                    "range": [lo, hi] if lo is not None and hi is not None else None,
                    "range_unit": str(unit_r) if unit_r else None,
                    "explicit_fixed_hours": parse_fraction(explicit_fixed),
                    "explicit_var_hours": parse_fraction(explicit_var), "raw": item})
    return out


def _norm_materials(val):
    out = []
    for key, item in _pairs(val):
        if isinstance(item, str):
            out.append({"resource_id": item, "name": item, "qty_per_sample": None, "fixed_qty": None,
                        "price": None, "substitute": None, "raw": item, "qty_flag": None})
            continue
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            out.append({"resource_id": key, "name": key, "qty_per_sample": parse_fraction(item), "fixed_qty": None,
                        "price": None, "substitute": None, "raw": item, "qty_flag": True})
            continue
        if not isinstance(item, dict):
            continue
        lk = nlookup(item)
        rid = gget(lk, "resource_id", "id", "material_id", "resource", "name", "reagent",
                   "consumable", "material") or key
        name = as_text(gget(lk, "name", "label")) or str(rid)
        qps = parse_fraction(gget(lk, "qty_per_sample", "per_sample_qty", "qty_each", "amount_per_sample",
                                  "quantity_per_sample", "units_per_sample", "per_sample_quantity",
                                  "qty_per_reaction", "amount_each", "each_qty", "qps"))
        fixed = parse_fraction(gget(lk, "fixed_qty", "fixed", "batch_qty", "qty_fixed", "base_qty",
                                    "fixed_amount", "fixed_quantity", "batch_quantity", "qty_batch",
                                    "total_fixed_qty", "batch_amount"))
        qty = parse_fraction(gget(lk, "qty", "quantity", "amount"))
        ps_flag = gget(lk, "per_sample", "is_per_sample")
        flag = truthy(ps_flag) if ps_flag is not None else None
        if qps is None and qty is not None:
            if flag is False:
                if fixed is None:
                    fixed = qty
            else:
                qps = qty
        if flag is True and qps is None and qty is None:
            qps = Fraction(1)
        out.append({
            "resource_id": str(rid), "name": name, "qty_per_sample": qps, "fixed_qty": fixed,
            "price": parse_fraction(gget(lk, "price", "unit_price", "unit_cost", "price_per_unit",
                                         "price_each", "list_price")),
            "substitute": gget(lk, "substitute", "substitute_id", "material_substitute", "alternative",
                               "alternate", "backup_material"),
            "raw": item, "qty_flag": flag,
        })
    return out


def _norm_steps(val):
    out = []
    for key, item in _pairs(val):
        if isinstance(item, str):
            out.append({"id": "", "name": item, "duration_min": None, "per_sample_min": None,
                        "wait_days": Fraction(0), "wait_min": Fraction(0), "equipment": [],
                        "parallel_group": None, "raw": item})
            continue
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            out.append({"id": "", "name": key, "duration_min": parse_minutes(item), "per_sample_min": None,
                        "wait_days": Fraction(0), "wait_min": Fraction(0), "equipment": [],
                        "parallel_group": None, "raw": item})
            continue
        if not isinstance(item, dict):
            continue
        lk = nlookup(item)
        d_raw = gget(lk, "duration", "time")
        dur = parse_minutes(
            gget(lk, "duration_min", "duration_minutes", "minutes", "min", "time_min", "duration_mins",
                 "fixed_min", "duration", "time"),
            gget(lk, "duration_unit", "time_unit") or "")
        d_h = gget(lk, "duration_hours", "duration_h", "hours", "time_hours")
        if dur is None and d_h is not None:
            dur = parse_minutes(d_h, "h")
        if isinstance(d_raw, dict):
            dlk = nlookup(d_raw)
            unit_d = gget(dlk, "unit", "units") or ("h" if "hours" in dlk else "")
            cur = parse_minutes(gget(dlk, "value", "amount", "fixed", "base", "total", "minutes", "min",
                                     "hours", "duration_hours"), unit_d)
            if cur is not None:
                dur = cur
        ps = parse_minutes(
            gget(lk, "per_sample_min", "per_sample_minutes", "min_per_sample", "per_sample_duration",
                 "per_sample_min_duration", "time_per_sample"),
            gget(lk, "per_sample_unit", "time_unit") or "")
        if ps is None:
            ps_h = gget(lk, "per_sample_hours", "per_sample_h", "hours_per_sample", "per_sample_time_hours",
                        "per_sample_duration_hours")
            if ps_h is not None:
                ps = parse_minutes(ps_h, "h")
        if isinstance(d_raw, dict):
            dlk = nlookup(d_raw)
            pv = gget(dlk, "per_sample", "variable", "per_sample_min", "per_sample_minutes",
                      "per_sample_hours", "per_sample_duration")
            if pv is not None and ps is None:
                p_unit = gget(dlk, "per_sample_unit") or ("h" if "per_sample_hours" in dlk else "")
                if isinstance(pv, dict):
                    pv = gget(nlookup(pv), "value", "minutes", "min", "hours")
                ps = parse_minutes(pv, p_unit)
        w_min = parse_minutes(gget(lk, "wait_min", "wait_minutes", "waiting_min", "incubation_min"))
        wd_raw = gget(lk, "wait_days", "wait_day", "waiting_days", "incubation_days", "incubation_time_days",
                      "wait", "waiting", "wait_period")
        if isinstance(wd_raw, dict):
            wd = parse_days(gget(nlookup(wd_raw), "days", "value"))
        else:
            wd = parse_days(wd_raw)
        if wd is None:
            wd = Fraction(0)
        wh_raw = gget(lk, "wait_hours", "waiting_hours", "incubation_hours", "wait_h", "incubation_h")
        w_h = parse_hours(wh_raw) or Fraction(0)
        wm = w_min if w_min is not None else Fraction(0)
        eq = gget(lk, "equipment", "equipment_id", "device", "instrument")
        if eq is None:
            eqs = []
        elif isinstance(eq, list):
            eqs = []
            for x in eq:
                if isinstance(x, dict):
                    x = gget(nlookup(x), "id", "equipment_id", "name", "resource_id")
                if x is not None:
                    eqs.append(str(x))
        elif isinstance(eq, dict):
            ev = gget(nlookup(eq), "id", "equipment_id", "name", "resource_id")
            eqs = [str(ev)] if ev is not None else []
        else:
            eqs = [str(eq)]
        pg = gget(lk, "parallel_group", "group", "parallel")
        out.append({
            "id": as_text(gget(lk, "id", "step_id")) or (key if not key.isdigit() else ""),
            "name": as_text(gget(lk, "name", "step", "title")) or str(key),
            "duration_min": dur, "per_sample_min": ps,
            "wait_days": wd + w_h / 24, "wait_min": wm, "equipment": eqs,
            "parallel_group": str(pg) if pg not in (None, "") else None, "raw": item,
        })
    return out


def _norm_parameters(val):
    out = []
    for key, item in _pairs(val):
        if isinstance(item, dict):
            lk = nlookup(item)
            name = as_text(gget(lk, "name", "parameter", "param", "symbol")) or str(key)
            raw_val = gget(lk, "value", "val", "setting")
            unit = gget(lk, "unit", "units")
            fr, u2 = split_num_unit(raw_val)
            if unit is None and u2:
                unit = u2
            eq = gget(lk, "equipment", "device", "equipment_id")
            basis = as_text(gget(lk, "basis", "source", "reference", "rationale", "justification"))
            grp = gget(lk, "group", "arm", "condition", "treatment", "stage", "phase", "step",
                       "step_id", "timepoint", "cohort", "branch")
            out.append({"name": name, "value": fr, "raw": raw_val,
                        "unit": str(unit) if unit is not None else None,
                        "equipment": str(eq) if eq is not None else None, "basis": basis or None,
                        "group": as_text(grp) if grp is not None else None})
        else:
            fr, u2 = split_num_unit(item)
            out.append({"name": str(key), "value": fr, "raw": item, "unit": u2 or None,
                        "equipment": None, "basis": None, "group": None})
    return out


def _norm_risks(val):
    out = []
    for key, item in _pairs(val):
        if isinstance(item, str):
            out.append({"mode": item, "criterion": None, "action": None, "stop_loss": None, "note": None, "raw": item})
            continue
        if not isinstance(item, dict):
            continue
        lk = nlookup(item)
        out.append({
            "mode": as_text(gget(lk, "mode", "failure_mode", "risk", "name", "failure", "event", "hazard",
                                 "risk_description", "failure_event")),
            "criterion": as_text(gget(lk, "criterion", "detection", "signal", "trigger", "threshold", "monitor",
                                      "indicator", "detection_method", "metric")) or None,
            "action": as_text(gget(lk, "action", "mitigation", "mitigation_plan", "mitigation_action", "response",
                                   "fallback", "contingency", "plan", "control", "remediation", "rescue_plan",
                                   "corrective_action")) or None,
            "stop_loss": as_text(gget(lk, "stop_loss", "stop_loss_criterion", "abort", "abort_criterion",
                                      "stop_criterion", "termination_criterion", "stopping_rule", "go_no_go",
                                      "escalation", "stop", "limit", "escalate")) or None,
            "note": as_text(gget(lk, "note", "notes", "description", "rationale")) or None,
            "raw": item,
        })
    return out


def _claim_num(v):
    fr = parse_fraction(v)
    if fr is None and isinstance(v, str):
        m = re.search(r"[-+]?\d+(?:\.\d+)?", v)
        if m:
            fr = parse_fraction(m.group(0))
    return fr


def normalize_plan(item, path, index):
    pstr = path_str(path)
    if isinstance(item, str):
        raw_text, text_truncated = cap_text(item, PLAN_TEXT_LIMIT)
        return {"schema": "fr.plan.v1", "plan_id": "plan-%d" % (index + 1), "version": None, "title": None,
                "path": pstr, "hypothesis": [item.strip()[:1000]] if item.strip() else [], "variables": [],
                "controls": [], "equipment": [], "materials": [], "steps": [], "parameters": [],
                "risks": [], "sample_size": None, "claims": {}, "order_day": None, "start_day": None,
                "start_date": None, "notes": cap_text(item, TEXT_LIMIT)[0], "text": raw_text,
                "text_truncated": text_truncated, "conflicts": [], "unstructured_text": True,
                "parse_assumptions": [], "_sort_version": (1, index), "_order_index": index}
    if not isinstance(item, dict):
        return None
    lk = nlookup(item)
    def g(*names):
        return gget(lk, *names)
    plan_id = g("plan_id", "id", "candidate_id", "version_id")
    version = g("version", "plan_version", "revision", "rev")
    hyp_raw = g("hypothesis", "hypotheses", "claim", "aim")
    if hyp_raw is None:
        hyp = []
    elif isinstance(hyp_raw, list):
        hyp = [as_text(x) for x in hyp_raw if as_text(x)]
    elif isinstance(hyp_raw, dict):
        hlk = nlookup(hyp_raw)
        t = as_text(gget(hlk, "statement", "text", "value", "description")) or as_text(hyp_raw)
        hyp = [t] if t else []
    else:
        hyp = [as_text(hyp_raw)] if as_text(hyp_raw) else []
    params = _norm_parameters(g("parameters", "params", "parameter_values", "parameter_settings"))
    ss_raw = g("sample_size", "n_samples", "total_samples", "sample_count", "samples", "n",
               "number_of_samples", "total_sample_count")
    sample_size = parse_fraction(ss_raw)
    ss_per_group = bool(re.search(
        r"(per\s*(group|arm|condition|treatment|day|batch)|/\s*(group|arm)|each\s+(group|arm|batch)|每组|每臂|每个?(处理|组))",
        as_text(ss_raw).lower()))
    clean = []
    ns_seen = []
    if sample_size is not None and not ss_per_group:
        ns_seen.append(("sample_size", sample_size))
    for p in params:
        if norm_key(p["name"]) in ("sample_size", "n_samples", "total_samples"):
            p_txt = "%s %s %s" % (norm_key(p["name"]), as_text(p.get("raw")).lower(), as_text(p.get("unit")).lower())
            per_grp = bool(p.get("group")) or bool(re.search(
                r"(per\s*(group|arm|condition|treatment|day|batch)|/\s*(group|arm)|each\s+(group|arm|batch)|每组|每臂|每组样本)",
                p_txt))
            if p["value"] is not None:
                if not per_grp:
                    ns_seen.append((p["name"], p["value"]))
                if sample_size is None:
                    sample_size = p["value"]
            continue
        clean.append(p)
    params = clean
    conflicts = []
    ns_values = sorted({v for _, v in ns_seen})
    if len(ns_values) > 1:
        conflicts.append({"kind": "sample_size", "values": [str(v) for v in ns_values],
                          "locations": [str(n) for n, _ in ns_seen]})
    claims_raw = g("claims", "estimates", "estimated_metrics")
    clk = nlookup(claims_raw) if isinstance(claims_raw, dict) else {}
    c_cost = g("estimated_cost", "total_cost", "cost_estimate", "claimed_cost", "budget_estimate",
               "estimated_total_cost", "expected_cost", "projected_cost")
    c_hours = g("estimated_hours", "total_hours", "duration_hours", "estimated_duration_hours", "time_estimate",
                "expected_hours", "projected_hours", "estimated_total_hours")
    c_days = g("estimated_days", "total_days", "duration_days", "timeline_days", "estimated_duration_days",
               "expected_days", "projected_days", "estimated_total_days")
    if clk:
        if c_cost is None:
            c_cost = gget(clk, "estimated_cost", "estimated_total_cost", "total_cost", "expected_cost", "cost")
        if c_hours is None:
            c_hours = gget(clk, "estimated_hours", "estimated_total_hours", "total_hours", "expected_hours", "hours")
        if c_days is None:
            c_days = gget(clk, "estimated_days", "estimated_total_days", "total_days", "expected_days", "days")
    ra_raw = g("required_approvals", "approvals_required", "approval_ids", "approval_requirements")
    ra_list = []
    if isinstance(ra_raw, str):
        ra_raw = [ra_raw]
    if isinstance(ra_raw, list):
        for x in ra_raw:
            if isinstance(x, dict):
                x = gget(nlookup(x), "id", "approval_id", "type", "name")
            if x is not None and str(x).strip():
                ra_list.append(str(x).strip())
    def _claim(v):
        if isinstance(v, dict):
            vlk = nlookup(v)
            v = gget(vlk, "value", "amount", "days", "hours")
        return _claim_num(v)
    sdate = g("start_date", "planned_start_date", "scheduled_start_date")
    sdate = str(sdate).strip() if isinstance(sdate, str) and re.match(r"^\d{4}-\d{2}-\d{2}", sdate.strip()) else None
    vfr = parse_fraction(version)
    sort_v = (0, vfr) if vfr is not None else (1, index)
    plan_text, text_truncated = cap_text(item, PLAN_TEXT_LIMIT)
    return {
        "schema": "fr.plan.v1",
        "plan_id": str(plan_id) if plan_id not in (None, "") else "plan-%d" % (index + 1),
        "version": version if version not in (None, "") else None,
        "title": as_text(g("title", "name", "label")) or None,
        "path": pstr,
        "hypothesis": hyp,
        "variables": _norm_variables(g("variables", "factors")),
        "controls": _norm_controls(g("controls", "control_groups", "control")),
        "equipment": _norm_equipment(g("equipment", "devices", "instruments")),
        "materials": _norm_materials(g("materials", "reagents", "consumables")),
        "steps": _norm_steps(g("steps", "protocol", "procedure")),
        "parameters": params,
        "risks": _norm_risks(g("risks", "risk_register", "failure_modes", "risk")),
        "sample_size": sample_size,
        "claims": {"estimated_cost": _claim(c_cost), "estimated_hours": _claim(c_hours), "estimated_days": _claim(c_days)},
        "required_approvals": ra_list,
        "order_day": parse_fraction(g("order_day", "planned_order_day", "order_start_day", "day0")),
        "start_day": parse_fraction(g("planned_start_day", "start_day", "day_offset")),
        "start_date": sdate,
        "notes": cap_text(g("notes", "note", "description", "rationale", "assumptions"), TEXT_LIMIT)[0],
        "text": plan_text, "text_truncated": text_truncated, "conflicts": conflicts,
        "unstructured_text": False,
        "parse_assumptions": [],
        "_sort_version": sort_v, "_order_index": index,
    }


def _norm_approval_item(item, path, idx):
    lk = nlookup(item)
    def g(*names):
        return gget(lk, *names)
    rf = g("required_for", "covers", "applies_to", "trigger", "triggers", "required_for_resources")
    if isinstance(rf, str):
        rf = [x.strip() for x in re.split(r"[,;，；、]+", rf) if x.strip()]
    elif isinstance(rf, dict):
        rf = [rf]
    if isinstance(rf, list):
        norm_rf = []
        for x in rf:
            if isinstance(x, dict):
                x = gget(nlookup(x), "id", "name", "type", "resource_id", "resource", "category")
            if x is not None and str(x).strip():
                norm_rf.append(str(x).strip().lower())
        rf = norm_rf
    else:
        rf = []
    docs = g("documents", "docs", "required_documents", "materials")
    if isinstance(docs, str):
        docs = [docs]
    elif not isinstance(docs, list):
        docs = []
    aid = g("id", "approval_id", "code", "key", "name") or "AP-%d" % (idx + 1)
    return {
        "id": str(aid),
        "type": str(g("type", "approval_type", "category", "kind") or "").strip().lower(),
        "name": as_text(g("name", "title", "label")) or str(aid),
        "status": norm_status(g("status", "state", "approval_status")) or "unknown",
        "lead_days": parse_days(g("lead_days", "lead_time_days", "review_days", "duration_days",
                                  "processing_days", "turnaround_days", "review_period_days")),
        "valid_days": parse_days(g("valid_days", "validity_days", "valid_for_days", "expires_in_days")),
        "required_for": [str(x).strip().lower() for x in rf],
        "documents": [as_text(x) for x in docs if as_text(x)],
        "note": as_text(g("note", "notes", "description")),
        "locator": path_str(path),
    }


def extract_approvals(obj, skip_prefixes=()):
    items = []
    seen = set()
    keyset = {norm_key(k) for k in APPROVAL_KEYS}
    for path, val in walk(obj):
        if not path or inside_any(path, skip_prefixes):
            continue
        if norm_key(path[-1]) not in keyset or isinstance(val, (str, int, float)):
            continue
        cand = []
        if isinstance(val, list):
            cand = [(path + (str(i),), it) for i, it in enumerate(val) if isinstance(it, dict)]
        elif isinstance(val, dict):
            lk = nlookup(val)
            nested = next((lk[n][1] for n in ("items", "records", "approvals", "entries", "list") if n in lk), None)
            if isinstance(nested, list):
                cand = [(path + (str(i),), it) for i, it in enumerate(nested) if isinstance(it, dict)]
            elif any(n in lk for n in ("status", "approval_status", "lead_days", "required_for", "approval_type",
                                       "type", "documents", "valid_days")):
                cand = [(path, val)]
            else:
                for k, v in val.items():
                    if isinstance(v, dict):
                        vlk = nlookup(v)
                        if not any(x in vlk for x in ("id", "approval_id", "code", "key")):
                            nv = dict(v)
                            nv["id"] = k
                            v = nv
                        cand.append((path + (str(k),), v))
        items.extend(cand)
    if not items:
        appr_states = {"pending", "approved", "denied", "expired", "not_required"}
        for path, val in walk(obj):
            if not path or inside_any(path, skip_prefixes) or not isinstance(val, dict):
                continue
            lk = nlookup(val)
            st = norm_status(gget(lk, "status", "approval_status"))
            if st in appr_states and any(n in lk for n in ("lead_days", "required_for", "approval_type",
                                                           "documents", "valid_days")):
                items.append((path, val))
    out = []
    for path, it in items:
        rec = _norm_approval_item(it, path, len(out))
        if rec["id"] in seen:
            continue
        seen.add(rec["id"])
        out.append(rec)
    return out


def _contract_meta_keys():
    return {"description", "note", "notes", "comment", "type", "required", "version", "schema", "format"}


def _contract_field_text(v):
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        lk = nlookup(v)
        return as_text(gget(lk, "type", "description", "desc", "requirement", "format")) or ""
    return as_text(v)


def _parse_contract_value(val):
    fields = {}
    if isinstance(val, dict):
        lk = nlookup(val)
        for n in ("fields", "required_fields", "properties", "keys", "items", "schema", "output_fields"):
            if n in lk and isinstance(lk[n][1], (dict, list)):
                inner = _parse_contract_value(lk[n][1])
                if inner:
                    return inner
        for k, v in val.items():
            if norm_key(k) in ("fields", "required_fields", "properties", "items") and isinstance(v, (dict, list)):
                inner = _parse_contract_value(v)
                if inner:
                    fields.update(inner)
                continue
            fields[str(k)] = _contract_field_text(v)
        return fields
    if isinstance(val, list):
        for it in val:
            if isinstance(it, str):
                fields[it] = ""
            elif isinstance(it, dict):
                lk = nlookup(it)
                nm = gget(lk, "name", "field", "key", "id")
                if nm is not None and str(nm).strip():
                    fields[str(nm)] = _contract_field_text(gget(lk, "description", "desc", "type", "requirement"))
        return fields
    return fields


def extract_output_contract(obj, skip_prefixes=()):
    keyset = {norm_key(k) for k in CONTRACT_KEYS}
    for path, val in walk(obj):
        if not path or inside_any(path, skip_prefixes):
            continue
        if norm_key(path[-1]) not in keyset:
            continue
        if isinstance(val, (dict, list)):
            fields = _parse_contract_value(val)
            if fields:
                return fields, path_str(path)
    return {}, None


def load_case(path):
    raw, err = load_json(path)
    if err:
        return None, err
    if not isinstance(raw, dict):
        return None, "case JSON root must be an object"
    base_dir = Path(path).resolve().parent
    warnings = []
    plans, plan_prefixes = extract_plans(raw)
    if not plans:
        warnings.append("no candidate plans detected in input")
    cid = None
    _, cid = get_any(raw, ("case_id", "caseId", "id", "input_id", "request_id"))
    if cid is None or not str(cid).strip():
        for p, v in walk(raw):
            if p and norm_key(p[-1]) in ("case_id", "caseid", "input_id", "request_id") and isinstance(v, (str, int)):
                cid = v
                break
    case_id = str(cid).strip() if cid is not None and str(cid).strip() else "unknown"
    _, title = get_any(raw, ("title", "name", "scenario_title"))
    _, objective = get_any(raw, ("objective", "goal", "research_goal", "question", "aim", "summary", "task"))
    sources = extract_sources(raw, base_dir)
    contract = extract_contract(raw, plan_prefixes)
    domains = extract_domains(raw, plan_prefixes)
    approvals = extract_approvals(raw, plan_prefixes)
    oc_fields, oc_loc = extract_output_contract(raw, plan_prefixes)
    assumptions = list(contract.pop("parse_assumptions", []))
    if not sources:
        warnings.append("no source entries with identifiable locators")
    if not contract.get("found"):
        warnings.append("no resource or price contract located")
    if not approvals:
        warnings.append("no approval records located")
    source_gaps = [{"id": s.get("id"), "locator": s.get("locator"), "file_ref": s.get("file_ref")}
                   for s in sources if s.get("file_missing")]
    if source_gaps:
        warnings.append("referenced local source files missing or unreadable: %s" % ", ".join(str(g.get("id")) for g in source_gaps))
    binary_src = [str(s.get("id")) for s in sources if s.get("file_binary")]
    if binary_src:
        warnings.append("binary source files (e.g. PDF) kept by locator only, no text extraction: %s" % ", ".join(binary_src))
    truncated_src = [str(s.get("id")) for s in sources if s.get("quote_truncated")]
    if truncated_src:
        warnings.append("long source quote truncated to %d chars: %s" % (TEXT_LIMIT, ", ".join(truncated_src)))
    truncated_plans = [str(p.get("plan_id")) for p in plans if p.get("text_truncated")]
    if truncated_plans:
        warnings.append("long plan text truncated to %d chars: %s" % (PLAN_TEXT_LIMIT, ", ".join(truncated_plans)))
    contract_conflicts = []
    for res in contract.get("resources") or []:
        for desc in res.get("merge_conflicts") or []:
            contract_conflicts.append("%s: %s" % (res.get("id"), desc))
    if contract_conflicts:
        warnings.append("resource contract duplicate entries conflict: %s" % "; ".join(contract_conflicts))
    try:
        input_bytes = Path(path).stat().st_size
    except Exception:
        input_bytes = None
    if input_bytes is not None and input_bytes > 2000000:
        warnings.append("large input JSON (%.1f MB); parsed structurally, source quotes capped at %d chars" % (
            input_bytes / 1000000.0, TEXT_LIMIT))
    for plan in plans:
        if plan.get("start_date") and contract.get("start_date"):
            sd = parse_iso_days(contract["start_date"], plan["start_date"])
            if sd is not None and plan.get("start_day") is None:
                plan["start_day"] = sd
        if plan.get("unstructured_text"):
            assumptions.append("plan %s parsed from plain text; fields are heuristic" % plan.get("plan_id"))
        for a in plan.get("parse_assumptions", []) or []:
            if a not in assumptions:
                assumptions.append(a)
    case = {
        "schema": "fr.case.v1",
        "case_id": case_id,
        "title": as_text(title),
        "objective": as_text(objective),
        "input_path": str(path),
        "sources": sources,
        "contract": contract,
        "domains": domains,
        "plans": plans,
        "approvals": approvals,
        "output_contract": {"fields": oc_fields, "locator": oc_loc},
        "warnings": warnings,
        "assumptions": assumptions,
        "source_gaps": source_gaps,
        "contract_conflicts": contract_conflicts,
        "input_bytes": input_bytes,
        "raw_top_keys": [str(k) for k in raw.keys()],
    }
    return case, None
