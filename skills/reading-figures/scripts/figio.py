"""Shared IO, number parsing and unit conversion for the reading-figures skill.

Standard library only. Deterministic, UTF-8, LF newlines. Bad inputs raise
FigError with a readable message instead of a traceback.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path


class FigError(Exception):
    """Readable, user-facing diagnostic."""


MINUS_CHARS = "\u2212\u2013\u2014\u2010\u2011"
SUPERSCRIPTS = {
    "\u207b": "-", "\u2070": "0", "\u00b9": "1", "\u00b2": "2", "\u00b3": "3",
    "\u2074": "4", "\u2075": "5", "\u2076": "6", "\u2077": "7", "\u2078": "8", "\u2079": "9",
}


FULLWIDTH_MAP = {ord("０") + i: ord("0") + i for i in range(10)}
FULLWIDTH_MAP.update({
    ord("．"): ".", ord("，"): ",", ord("＋"): "+", ord("－"): "-",
    ord("％"): "%", ord("＾"): "^", ord("＊"): "*",
})


def normalize_fullwidth(text):
    """Fold full-width digits and punctuation to ASCII before parsing."""
    return str(text).translate(FULLWIDTH_MAP)


def load_json(path, label=None):
    """Read a JSON file and report missing files and syntax errors readably."""
    p = Path(path)
    name = label or p.name
    if not p.exists():
        raise FigError(f"{name}: file not found")
    if p.is_dir():
        raise FigError(f"{name}: expected a JSON file, got a directory")
    try:
        text = p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise FigError(f"{name}: not valid UTF-8 ({exc.reason} at byte {exc.start})")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise FigError(f"{name}: invalid JSON at line {exc.lineno} column {exc.colno}: {exc.msg}")
    if not isinstance(data, (dict, list)):
        raise FigError(f"{name}: JSON root must be an object or array, got {type(data).__name__}")
    return data


def write_json(path, data):
    """Write deterministic pretty JSON with LF newlines and no BOM."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")


def _normalize_numeric_text(raw, decimal_comma=False):
    s = normalize_fullwidth(raw).strip()
    for space in ("\u00a0", "\u2009", "\u202f", " "):
        s = s.replace(space, "")
    for ch in MINUS_CHARS:
        s = s.replace(ch, "-")
    for mark in ("\u00d7", "\u00b7", "\u22c5"):
        s = s.replace(mark, "*")
    if decimal_comma:
        s = s.replace(".", "").replace(",", ".")
    out = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch in SUPERSCRIPTS:
            j = i
            buf = []
            while j < len(s) and s[j] in SUPERSCRIPTS:
                buf.append(SUPERSCRIPTS[s[j]])
                j += 1
            out.append("^" + "".join(buf))
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


_PLAIN_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+)(?:[eE][+-]?[0-9]+)?")
_POWER_NUMBER = re.compile(r"([+-]?(?:[0-9]+(?:[.][0-9]*)?|[.][0-9]+))?[*x]?10\^([+-]?[0-9]+)")
_THOUSANDS = re.compile(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+(?:[.][0-9]+)?")


def parse_number(raw, what="value", decimal_comma=False):
    """Parse numbers written as printed tick labels or unicode math text."""
    if isinstance(raw, bool) or raw is None:
        raise FigError(f"{what}: expected a number, got {raw!r}")
    if isinstance(raw, (int, float)):
        if not math.isfinite(raw):
            raise FigError(f"{what}: non-finite number {raw!r}")
        return float(raw)
    if not isinstance(raw, str):
        raise FigError(f"{what}: expected a number or numeric string, got {type(raw).__name__}")
    s = _normalize_numeric_text(raw, decimal_comma)
    if not s:
        raise FigError(f"{what}: empty numeric label")
    m = _POWER_NUMBER.fullmatch(s)
    if m:
        mantissa = float(m.group(1)) if m.group(1) not in (None, "", "+", "-") else 1.0
        exp = int(m.group(2))
        if abs(exp) > 300:
            raise FigError(f"{what}: exponent {exp} out of range in {raw!r}")
        value = mantissa * (10.0 ** exp)
        if not math.isfinite(value):
            raise FigError(f"{what}: number overflow in {raw!r}")
        return value
    if _THOUSANDS.fullmatch(s):
        s = s.replace(",", "")
    if _PLAIN_NUMBER.fullmatch(s):
        value = float(s)
        if not math.isfinite(value):
            raise FigError(f"{what}: non-finite number in {raw!r}")
        return value
    raise FigError(f"{what}: cannot parse a number from {raw!r}")


UNIT_TABLE = {
    "V": ("voltage", 1.0), "mV": ("voltage", 1e-3), "uV": ("voltage", 1e-6), "kV": ("voltage", 1e3),
    "A": ("current", 1.0), "mA": ("current", 1e-3), "uA": ("current", 1e-6), "nA": ("current", 1e-9),
    "m": ("length", 1.0), "cm": ("length", 1e-2), "mm": ("length", 1e-3), "um": ("length", 1e-6),
    "nm": ("length", 1e-9), "pm": ("length", 1e-12), "angstrom": ("length", 1e-10),
    "s": ("time", 1.0), "ms": ("time", 1e-3), "us": ("time", 1e-6), "ns": ("time", 1e-9),
    "min": ("time", 60.0), "h": ("time", 3600.0),
    "Hz": ("frequency", 1.0), "kHz": ("frequency", 1e3), "MHz": ("frequency", 1e6), "GHz": ("frequency", 1e9),
    "K": ("temperature", 1.0), "degC": ("temperature_c", 1.0), "degF": ("temperature_f", 1.0),
    "1": ("dimensionless", 1.0), "a.u.": ("arbitrary", 1.0), "%": ("percent", 1.0),
    "W": ("power", 1.0), "mW": ("power", 1e-3), "uW": ("power", 1e-6),
    "Pa": ("pressure", 1.0), "kPa": ("pressure", 1e3), "MPa": ("pressure", 1e6),
    "T": ("field", 1.0), "mT": ("field", 1e-3),
    "Ohm": ("resistance", 1.0), "kOhm": ("resistance", 1e3), "MOhm": ("resistance", 1e6),
    "M": ("concentration", 1.0), "mM": ("concentration", 1e-3), "uM": ("concentration", 1e-6), "nM": ("concentration", 1e-9),
    "g": ("mass", 1.0), "mg": ("mass", 1e-3), "ug": ("mass", 1e-6), "kg": ("mass", 1e3),
    "g/L": ("mass_concentration", 1.0), "mg/L": ("mass_concentration", 1e-3), "ug/L": ("mass_concentration", 1e-6),
    "mg/mL": ("mass_concentration", 1.0), "ug/mL": ("mass_concentration", 1e-3), "ng/mL": ("mass_concentration", 1e-6),
    "mol/L": ("molar", 1.0), "mmol/L": ("molar", 1e-3), "umol/L": ("molar", 1e-6), "nmol/L": ("molar", 1e-9),
    "ppm": ("fraction", 1e-6), "ppb": ("fraction", 1e-9), "mg/kg": ("fraction", 1e-6),
    "J": ("energy", 1.0), "mJ": ("energy", 1e-3), "kJ": ("energy", 1e3), "MJ": ("energy", 1e6),
    "cal": ("energy", 4.184), "kcal": ("energy", 4184.0),
    "eV": ("energy", 1.602176634e-19), "keV": ("energy", 1.602176634e-16), "MeV": ("energy", 1.602176634e-13),
    "bar": ("pressure", 1e5), "mbar": ("pressure", 100.0), "atm": ("pressure", 101325.0), "psi": ("pressure", 6894.757),
    "L": ("volume", 1.0), "dL": ("volume", 1e-1), "mL": ("volume", 1e-3), "uL": ("volume", 1e-6),
    "mL/min": ("flow", 1.0), "L/min": ("flow", 1000.0), "uL/min": ("flow", 1e-3),
    "rpm": ("rotation_rate", 1.0), "dB": ("level", 1.0), "m/z": ("mass_to_charge", 1.0),
}

UNIT_ALIASES = {
    "\u00b5V": "uV", "\u03bcV": "uV", "\u00b5A": "uA", "\u03bcA": "uA",
    "\u00b5m": "um", "\u03bcm": "um", "\u00b5s": "us", "\u03bcs": "us",
    "\u00b5W": "uW", "\u03bcW": "uW", "\u00b5M": "uM", "\u03bcM": "uM",
    "\u00b5g": "ug", "\u03bcg": "ug", "\u00b0C": "degC", "\u2103": "degC",
    "\u00b0F": "degF", "\u2109": "degF", "\u00c5": "angstrom", "\u2126": "Ohm",
    "k\u2126": "kOhm", "M\u2126": "MOhm", "AU": "a.u.", "A.U.": "a.u.",
    "a.u": "a.u.", "arb. u.": "a.u.", "arb. units": "a.u.", "arbitrary units": "a.u.",
    "sec": "s", "hr": "h",
    "毫伏": "mV", "微伏": "uV", "纳伏": "nV", "千伏": "kV", "伏": "V",
    "毫安": "mA", "微安": "uA", "纳安": "nA", "安": "A",
    "厘米": "cm", "毫米": "mm", "微米": "um", "纳米": "nm", "皮米": "pm", "米": "m", "埃": "angstrom",
    "毫秒": "ms", "微秒": "us", "纳秒": "ns", "分钟": "min", "小时": "h", "秒": "s",
    "赫兹": "Hz", "千赫兹": "kHz", "兆赫兹": "MHz", "吉赫兹": "GHz",
    "开尔文": "K", "摄氏度": "degC", "华氏度": "degF",
    "任意单位": "a.u.", "无量纲": "1", "百分比": "%",
    "瓦": "W", "毫瓦": "mW", "微瓦": "uW", "帕": "Pa", "千帕": "kPa", "兆帕": "MPa",
    "特斯拉": "T", "毫特斯拉": "mT", "欧姆": "Ohm", "千欧": "kOhm", "兆欧": "MOhm",
    "毫摩尔每升": "mM", "微摩尔每升": "uM", "纳摩尔每升": "nM", "摩尔每升": "M",
    "克": "g", "毫克": "mg", "微克": "ug", "千克": "kg", "公斤": "kg",
    "mg/l": "mg/L", "g/l": "g/L", "ug/l": "ug/L", "ug/ml": "ug/mL", "ng/ml": "ng/mL", "mg/ml": "mg/mL",
    "µg/mL": "ug/mL", "μg/mL": "ug/mL", "µg/L": "ug/L", "μg/L": "ug/L",
    "mol/l": "mol/L", "mmol/l": "mmol/L", "umol/l": "umol/L", "nmol/l": "nmol/L",
    "µmol/L": "umol/L", "μmol/L": "umol/L", "ml": "mL", "ul": "uL", "l": "L", "dl": "dL",
}


def canonical_unit(unit):
    if unit is None:
        raise FigError("unit: missing; use 'a.u.' or '1' for dimensionless quantities")
    u = normalize_fullwidth(unit).strip()
    if not u:
        raise FigError("unit: empty string; use 'a.u.' or '1' for dimensionless quantities")
    if u in UNIT_ALIASES:
        u = UNIT_ALIASES[u]
    if u not in UNIT_TABLE:
        if u.count("/") == 1:
            num, den = [p.strip() for p in u.split("/", 1)]
            if num and den:
                cn = canonical_unit(num)
                cd = canonical_unit(den)
                key = f"{cn}/{cd}"
                if key not in UNIT_TABLE:
                    dn, fn = UNIT_TABLE[cn]
                    dd, fd = UNIT_TABLE[cd]
                    factor = None if "arbitrary" in (dn, dd) else fn / fd
                    UNIT_TABLE[key] = (("ratio", dn, dd), factor)
                return key
        raise FigError(f"unit: unknown unit {unit!r}; add it to the unit table or avoid converting")
    return u


def unit_dimension(unit):
    return UNIT_TABLE[canonical_unit(unit)][0]


def _temp_to_kelvin(v, dim):
    if dim == "temperature":
        return v
    if dim == "temperature_c":
        return v + 273.15
    return (v - 32.0) * 5.0 / 9.0 + 273.15


def _kelvin_to_temp(k, dim):
    if dim == "temperature":
        return k
    if dim == "temperature_c":
        return k - 273.15
    return (k - 273.15) * 9.0 / 5.0 + 32.0


def convert_unit(value, from_unit, to_unit, what="value", decimal_comma=False):
    """Convert a value between compatible units. Returns (value, factor)."""
    f = canonical_unit(from_unit)
    t = canonical_unit(to_unit)
    v = parse_number(value, what, decimal_comma=decimal_comma)
    df = UNIT_TABLE[f][0]
    dt = UNIT_TABLE[t][0]
    if f == t:
        return v, 1.0
    temp_dims = ("temperature", "temperature_c", "temperature_f")
    if df in temp_dims or dt in temp_dims:
        if df in temp_dims and dt in temp_dims:
            out = _kelvin_to_temp(_temp_to_kelvin(v, df), dt)
            one = _kelvin_to_temp(_temp_to_kelvin(v + 1.0, df), dt)
            return out, one - out
        raise FigError(f"{what}: cannot convert {from_unit!r} to {to_unit!r} (temperature conversions are affine)")
    if df != dt:
        raise FigError(f"{what}: cannot convert {from_unit!r} ({df}) to {to_unit!r} ({dt})")
    if df == "arbitrary":
        raise FigError(f"{what}: arbitrary units {from_unit!r} cannot be converted to {to_unit!r}")
    if UNIT_TABLE[f][1] is None or UNIT_TABLE[t][1] is None:
        raise FigError(f"{what}: arbitrary units {from_unit!r} cannot be converted to {to_unit!r}")
    factor = UNIT_TABLE[f][1] / UNIT_TABLE[t][1]
    return v * factor, factor


def convert_delta(value, from_unit, to_unit, what="uncertainty"):
    """Convert an interval or uncertainty; no temperature offset is applied."""
    f = canonical_unit(from_unit)
    t = canonical_unit(to_unit)
    v = parse_number(value, what)
    df, ff = UNIT_TABLE[f]
    dt, ft = UNIT_TABLE[t]
    temp_dims = ("temperature", "temperature_c", "temperature_f")
    if df in temp_dims and dt in temp_dims:
        scale = {"temperature": 1.0, "temperature_c": 1.0, "temperature_f": 5.0 / 9.0}
        factor = scale[df] / scale[dt]
        return v * factor, factor
    if df != dt:
        raise FigError(f"{what}: cannot convert {from_unit!r} ({df}) to {to_unit!r} ({dt})")
    if df == "arbitrary" or ff is None or ft is None:
        raise FigError(f"{what}: arbitrary units have no scale conversion")
    factor = ff / ft
    return v * factor, factor


def round_with_sigma(value, sigma, max_sig=2):
    """Round value and uncertainty to the same decimal place (uncertainty first)."""
    value = float(value)
    if sigma is None or not math.isfinite(sigma) or sigma <= 0:
        rounded = float(f"{value:.6g}") if math.isfinite(value) else value
        return {"value": rounded, "sigma": 0.0, "decimals": 6}
    exp = math.floor(math.log10(sigma))
    decimals = max_sig - 1 - exp
    decimals = max(-12, min(9, decimals))
    return {"value": round(value, decimals), "sigma": round(sigma, decimals), "decimals": decimals}


def fmt_num(x, sig=4):
    if x is None:
        return "n/a"
    return f"{x:.{sig}g}"


def fmt_with_sigma(value, sigma, unit=""):
    r = round_with_sigma(value, sigma)
    d = max(r["decimals"], 0)
    suffix = f" {unit}" if unit else ""
    if r["sigma"] > 0:
        return f"{r['value']:.{d}f} +/- {r['sigma']:.{d}f}{suffix}"
    return f"{r['value']}{suffix}"
