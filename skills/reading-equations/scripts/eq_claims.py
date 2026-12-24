"""Audit explicit numeric metrics and conditions when formulas or raw data are missing.

Stdlib-only and deterministic. Explicit numeric statements that carry a unit,
a named assignment or a metric/condition cue are recorded with a locator back
to the provided text, table row or JSON path. Cross-checks only compare
repeated explicit statements; values are never recomputed or guessed.
"""
from __future__ import annotations

import csv
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from eq_core import TOOL, VERSION, norm_space
from eq_draft import (BLOCK_SPLIT_RE, DATA_SUFFIXES, FORMULA_BLOCK_RE, TEXT_SUFFIXES, _clean_unit,
                      _looks_xml, _read_lenient, _strip_markup)
from eq_units import describe_dims, parse_unit

MAX_CLAIMS = 60
SKIP_NAMES = {"case.json", "task.md"}
NUM_BODY = (r"[+\-−]?\d+(?:\.\d+)?(?:\s*[×xX*·]\s*10\s*\^?\s*\(?\s*[+\-−]?\d+\s*\)?"
            r"|[eE][+\-−]?\d+)?")
NUM_TOKEN_RE = re.compile(r"(?<![\w.^])" + NUM_BODY + r"(?![\w])")
UNIT_WORD = r"[A-Za-zµμΩÅ°%][A-Za-z0-9µμΩÅ°%/*^·⁻⁰¹²³⁴⁵⁶⁷⁸⁹\-]{0,14}"
UNIT_STOP = r"(?i:at|in|after|for|under|during|over|with|using|and|or|the|of|to|by|from|is|are|was|were|a|an|per)"
UNIT_PIECE = r"(?!" + UNIT_STOP + r"(?![A-Za-z0-9_]))" + UNIT_WORD
UNIT_CHAIN_RE = re.compile(r"\s*(" + UNIT_PIECE + r"(?:\s+" + UNIT_PIECE + r"){0,3})")
UNIT_SYNONYMS = {
    "percent": "%", "percents": "%", "percentage": "%", "per cent": "%",
    "kelvin": "K", "kelvins": "K", "hour": "h", "hours": "h", "hr": "h", "hrs": "h",
    "second": "s", "seconds": "s", "sec": "s", "minute": "min", "minutes": "min",
    "day": "day", "days": "day", "gram": "g", "grams": "g", "kilogram": "kg", "kilograms": "kg",
    "meter": "m", "meters": "m", "metre": "m", "metres": "m", "nanometer": "nm",
    "micrometer": "μm", "millimeter": "mm", "centimeter": "cm", "pascal": "Pa",
    "kilopascal": "kPa", "megapascal": "MPa", "volt": "V", "ampere": "A", "molar": "M",
}
WORD_UNITS = {"cycles", "cycle", "times", "fold", "folds", "layers", "epochs", "steps",
              "runs", "trials", "seeds", "points", "items", "samples", "images", "spectra",
              "models", "datasets", "tasks", "benchmarks", "classes"}
QUANTITY_NAMES = {"K": "temperature", "h": "time", "s": "time", "min": "time", "day": "time",
                   "%": "percentage", "Pa": "pressure", "kPa": "pressure", "MPa": "pressure",
                   "bar": "pressure", "atm": "pressure", "V": "voltage", "A": "current",
                   "M": "concentration", "kg": "mass", "g": "mass", "m": "length",
                   "nm": "length", "μm": "length", "mm": "length", "cm": "length"}
METRIC_WORDS = re.compile(
    r"(?i)\b(accuracy|precision|recall|f1|f-?1|auc|auroc|auprc|mae|mse|rmse|r2|r²|correlation|"
    r"coefficient|sensitivity|specificity|selectivity|conversion|retention|yield|efficiency|"
    r"conductivity|diffusivity|viscosity|capacity|recovery|response|throughput|latency|error|"
    r"deviation|improvement|gain|reduction|rate|ratio|fraction|score|loss|perplexity|bleu|"
    r"rouge|meteor|fidelity|stability)\b")
PREP_RE = re.compile(r"(?i)\b(at|in|after|for|under|during|over|with|using)\s+(?:the\s+|a\s+|an\s+)?$")
COND_RE = re.compile(r"(?i)\b(at|in|after|for|under|during|over|with|using)\s+(" + NUM_BODY + r")"
                     r"(?:\s+(" + UNIT_PIECE + r"(?:\s+" + UNIT_PIECE + r"){0,2}))?")
SEP_RE = re.compile(r"(?i),\s*(?:and|but|while|whereas|then)\b|;\s|\b(?:while|whereas)\b")
EQ_REF_RE = re.compile(r"(?i)\((?:eq\.?\s*)?\d+(?:[.\-]\d+)?[a-z]?\)|"
                       r"\beq(?:uation)?s?\.?\s*\(?\d+(?:\.\d+)?\)?")
BRACKET_REF_RE = re.compile(r"\[[\d,;\s\-–]+\]")
YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
COUNT_AFTER_RE = re.compile(
    r"(?i)\s+(samples?|participants?|patients?|subjects?|items?|images?|spectra|records?|"
    r"cases?|trials?|seeds?|epochs?|folds?|runs?|replicates?|instances?)\b")
TRIM_WORDS = {"the", "a", "an", "of", "is", "was", "were", "are", "and", "or", "to", "by",
              "with", "that", "this", "its", "their", "at", "in", "after", "for", "under",
              "over", "during", "using", "about", "around", "approximately", "nearly", "only",
              "some", "value", "values", "level", "levels", "number", "numbers", "amount",
              "reached", "retained", "achieved", "showed", "shows", "show", "reported",
              "reports", "report", "measured", "measures", "obtained", "obtains", "found",
              "finds", "yielded", "yields", "yield", "observed", "observes", "recorded",
              "records", "gave", "gives", "give", "attained", "attains", "has", "had", "have",
              "produced", "produces", "exhibited", "exhibits", "been", "being", "be", "as",
              "from", "into", "equal", "equals", "roughly", "up", "per"}


def _decimal_of(raw):
    text = str(raw).replace("−", "-").replace("–", "-").strip()
    m = re.match(r"^([+\-]?\d+(?:\.\d+)?)\s*[×xX*·]\s*10\s*\^?\s*\(?\s*([+\-]?\d+)\s*\)?$", text)
    if m:
        text = m.group(1) + "e" + m.group(2)
    text = re.sub(r"\s+", "", text)
    try:
        dec = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    return dec if dec.is_finite() else None


def _claim_unit(chain):
    if not chain:
        return None
    raw = norm_space(chain).strip(" .,;:()[]")
    if not raw:
        return None
    low = raw.lower()
    if low in UNIT_SYNONYMS:
        return UNIT_SYNONYMS[low]
    cleaned = _clean_unit(raw)
    if cleaned:
        return cleaned
    tokens = [t.strip(".,;:()[]") for t in raw.split()]
    for i in range(len(tokens)):
        head = " ".join(tokens[:i + 1]).lower()
        if head in UNIT_SYNONYMS:
            return UNIT_SYNONYMS[head]
    for tok in tokens:
        low_tok = tok.lower()
        if low_tok in UNIT_SYNONYMS:
            return UNIT_SYNONYMS[low_tok]
        if low_tok in WORD_UNITS:
            return low_tok
    return None


def _metric_word(text):
    m = METRIC_WORDS.search(text or "")
    return norm_space(m.group(1)).lower() if m else None


def _assign_name(prefix):
    left = prefix.rstrip()
    if not left or left[-1] not in "=≈≃~:":
        return None
    left = re.sub(r"(?:=|≈|≃|~|:=)+\s*$", "", left).rstrip()
    seg = re.split(r"[,;:]", left)[-1].strip()
    if not seg:
        return None
    words = seg.split()[-4:]
    while len(words) > 1 and words[0].lower() in ("the", "a", "an", "its", "their", "measured", "for"):
        words.pop(0)
    name = " ".join(words[-3:]).strip(" ,;:")
    return name if re.search(r"[A-Za-z]", name) else None


def _prose_name(prefix):
    words = re.findall(r"[A-Za-z][A-Za-z0-9\-]*", prefix)
    if not words:
        return None
    while words and words[-1].lower() in TRIM_WORDS:
        words.pop()
    picked = []
    while words and len(picked) < 3 and words[-1].lower() not in TRIM_WORDS:
        picked.append(words.pop())
    if not picked:
        return None
    name = " ".join(reversed(picked))
    return name if re.search(r"[A-Za-z]", name) else None


def _name_before(sentence, start):
    prefix = sentence[:start]
    assigned = _assign_name(prefix)
    if assigned:
        return assigned
    return _prose_name(prefix)


def _conditions_for(sentence, start, end):
    out = []
    for cm in COND_RE.finditer(sentence):
        if cm.start() <= start < cm.end():
            continue
        if cm.end() <= start:
            between = sentence[cm.end():start]
        elif cm.start() >= end:
            between = sentence[end:cm.start()]
        else:
            continue
        if len(between) > 110 or SEP_RE.search(between):
            continue
        unit = _claim_unit(cm.group(3)) if cm.group(3) else None
        phrase = f"{cm.group(1)} {norm_space(cm.group(2))}" + (f" {unit}" if unit else "")
        out.append({"phrase": phrase, "value": norm_space(cm.group(2)), "unit": unit})
    return out[:4]


def _kind_of(sentence, match, unit, pair, name):
    prefix = sentence[:match.start()]
    if re.search(r"(?i)\bn\s*=\s*$", prefix):
        return "count"
    if COUNT_AFTER_RE.match(sentence, match.end()):
        return "count"
    if pair:
        return "condition"
    if unit or re.search(r"(?:=|≈|≃|~|:=)\s*$", prefix) or _metric_word(sentence) or _metric_word(name):
        return "metric"
    return "stated_number"


def _chunk_text(plain, limit=2200):
    if len(plain) <= limit:
        return [plain]
    parts = re.split(r"(?<=[.!?。！？])\s+", plain)
    chunks = []
    cur = ""
    for part in parts:
        if cur and len(cur) + len(part) + 1 > limit:
            chunks.append(cur)
            cur = part
        else:
            cur = (cur + " " + part).strip()
    if cur:
        chunks.append(cur)
    return chunks or [plain[:limit]]


def _claim_segments(path, rel):
    suffix = path.suffix.lower()
    text = _read_lenient(path)
    if not text.strip():
        return []
    markup = suffix in (".xml", ".html", ".htm") or (suffix == ".txt" and _looks_xml(path))
    if markup:
        body = text
        for _ in range(3):
            stripped = FORMULA_BLOCK_RE.sub(" ", body)
            if stripped == body:
                break
            body = stripped
        raw_segments = BLOCK_SPLIT_RE.split(body)
    else:
        raw_segments = []
        cur = []
        for line in text.splitlines():
            if line.strip():
                cur.append(line.strip())
            elif cur:
                raw_segments.append(" ".join(cur))
                cur = []
        if cur:
            raw_segments.append(" ".join(cur))
    out = []
    seg_no = 0
    for raw in raw_segments:
        plain = _strip_markup(raw) if markup else norm_space(raw)
        if len(plain) < 12:
            continue
        for chunk in _chunk_text(plain):
            seg_no += 1
            out.append((rel, f"{rel}#seg-{seg_no}", chunk))
    return out


def _text_claims(rel, locator, plain):
    out = []
    for chunk in re.split(r"(?<=[.!?。！？])\s+|(?<=[;；])\s*", plain):
        sentence = norm_space(chunk)
        if len(sentence) < 12:
            continue
        if len(sentence) > 900:
            sentence = sentence[:900]
        if not re.search(r"\d", sentence):
            continue
        spans = [(m.start(), m.end()) for m in EQ_REF_RE.finditer(sentence)]
        spans += [(m.start(), m.end()) for m in BRACKET_REF_RE.finditer(sentence)]
        for m in NUM_TOKEN_RE.finditer(sentence):
            if any(a <= m.start() < b for a, b in spans):
                continue
            raw_num = norm_space(m.group(0))
            dec = _decimal_of(raw_num)
            if dec is None:
                continue
            chain = UNIT_CHAIN_RE.match(sentence, m.end())
            unit = _claim_unit(chain.group(1)) if chain else None
            prefix = sentence[:m.start()]
            pair = PREP_RE.search(prefix)
            assigned = bool(re.search(r"(?:=|≈|≃|~|:=)\s*$", prefix))
            if unit is None and pair is None and not assigned:
                if YEAR_RE.match(raw_num) or dec == dec.to_integral_value():
                    continue
            name = _name_before(sentence, m.start())
            kind = _kind_of(sentence, m, unit, pair, name)
            if kind == "condition":
                if unit in QUANTITY_NAMES:
                    name = QUANTITY_NAMES[unit]
                elif unit:
                    name = str(unit)
                elif not name:
                    name = pair.group(1).lower() if pair else "condition"
            elif kind == "metric":
                if not name or not _metric_word(name):
                    mw = _metric_word(sentence[m.end():m.end() + 45]) or _metric_word(name)
                    if mw:
                        name = mw
            elif kind == "stated_number" and unit is None and pair is None and not assigned:
                continue
            conds = _conditions_for(sentence, m.start(), m.end())
            out.append({"kind": kind, "name": name, "value": str(dec), "raw": raw_num,
                        "unit": unit, "conditions": conds, "locator": locator, "file": rel,
                        "quote": sentence[:240]})
            if len(out) >= MAX_CLAIMS:
                break
        if len(out) >= MAX_CLAIMS:
            break
    return out


def _table_claims(rel, path):
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return []
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    rows = [r for r in csv.reader(text.splitlines(), delimiter=delim) if any(c.strip() for c in r)]
    if len(rows) < 2:
        return []
    header = [c.strip().lower() for c in rows[0]]

    def col(keys):
        for i, h in enumerate(header):
            if any(k in h for k in keys):
                return i
        return None

    ni = col(("name", "key", "condition", "metric", "quantity", "label", "parameter", "item",
              "symbol", "variable"))
    vi = col(("value", "val", "number", "numeric", "result", "score", "measurement"))
    ui = col(("unit",))
    if vi is None:
        return []
    out = []
    for n, row in enumerate(rows[1:], 2):
        if vi >= len(row):
            continue
        cell = row[vi].strip()
        raw = cell
        dec = _decimal_of(cell)
        m = NUM_TOKEN_RE.search(cell)
        if dec is None:
            dec = _decimal_of(m.group(0)) if m else None
        if dec is None:
            continue
        if ni is not None and ni < len(row) and row[ni].strip():
            name = row[ni].strip()
        else:
            name = " / ".join(c.strip() for c in row[:vi] if c.strip()) or f"row {n}"
        unit = None
        if ui is not None and ui < len(row) and row[ui].strip():
            unit = _claim_unit(row[ui])
        if unit is None and m is not None:
            chain = UNIT_CHAIN_RE.match(cell, m.end())
            unit = _claim_unit(chain.group(1)) if chain else None
        if unit is None:
            for j, c in enumerate(row):
                if j == vi:
                    continue
                cand = _claim_unit(c)
                if cand:
                    unit = cand
                    break
        out.append({"kind": "table_value", "name": name, "value": str(dec), "raw": raw,
                    "unit": unit, "conditions": [], "locator": f"{rel}#row-{n}", "file": rel,
                    "quote": " | ".join(c.strip() for c in row if c.strip())[:200]})
        if len(out) >= MAX_CLAIMS:
            break
    return out


def _json_claims(rel, path):
    try:
        doc = json.loads(path.read_bytes().decode("utf-8-sig"))
    except Exception:
        return []
    out = []

    def add(name, dec, raw, unit, trail):
        out.append({"kind": "json_value", "name": name, "value": str(dec), "raw": raw,
                    "unit": unit, "conditions": [], "locator": f"{rel}#{'.'.join(trail)}",
                    "file": rel, "quote": f"{'.'.join(trail)} = {raw}"[:200]})

    def walk(node, trail, depth):
        if len(out) >= MAX_CLAIMS or depth > 5:
            return
        if isinstance(node, dict):
            for key in node:
                walk(node[key], trail + [str(key)], depth + 1)
        elif isinstance(node, list):
            for i, value in enumerate(node[:20]):
                walk(value, trail + [f"[{i}]"], depth + 1)
        elif isinstance(node, bool) or node is None:
            return
        elif isinstance(node, (int, float)):
            dec = _decimal_of(str(node))
            if dec is not None:
                name = ".".join(t for t in trail if not t.startswith("[")) or "value"
                add(name, dec, str(node), None, trail)
        elif isinstance(node, str):
            text = node.strip()
            if not (1 <= len(text) <= 80):
                return
            if not (re.match(r"^[+\-−]?\d", text) or "%" in text or "percent" in text.lower()):
                return
            m = NUM_TOKEN_RE.search(text)
            dec = _decimal_of(m.group(0)) if m else None
            if dec is None:
                return
            unit = None
            if "%" in text or "percent" in text.lower():
                unit = "%"
            else:
                chain = UNIT_CHAIN_RE.match(text, m.end())
                unit = _claim_unit(chain.group(1)) if chain else None
            name = ".".join(t for t in trail if not t.startswith("[")) or "value"
            add(name, dec, text, unit, trail)

    walk(doc, [], 0)
    return out[:MAX_CLAIMS]


def _unit_key(unit):
    if not unit:
        return None
    try:
        return describe_dims(parse_unit(unit).dims)
    except Exception:
        return str(unit).lower()


def _sig(claim):
    conds = sorted(str(c.get("phrase", "")).lower() for c in (claim.get("conditions") or []))
    return "|".join(conds)


def _finalize(claims):
    deduped = []
    seen = set()
    for item in claims:
        key = (item.get("locator"), item.get("kind"), item.get("name"), item.get("value"), item.get("unit"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    claims = deduped[:MAX_CLAIMS]
    for i, item in enumerate(claims, 1):
        item["id"] = f"c{i:02d}"
    support = {}
    values_by = {}
    for item in claims:
        try:
            dec = Decimal(item["value"])
        except Exception:
            continue
        name = (item.get("name") or "").strip().lower()
        key = (str(name), dec, str(_unit_key(item.get("unit"))), _sig(item))
        support.setdefault(key, set()).add(str(item.get("locator") or ""))
        ckey = (str(name), str(_unit_key(item.get("unit"))), _sig(item))
        values_by.setdefault(ckey, []).append((item, dec))
    for item in claims:
        try:
            dec = Decimal(item["value"])
            name = (item.get("name") or "").strip().lower()
            key = (str(name), dec, str(_unit_key(item.get("unit"))), _sig(item))
            locs = sorted(l for l in support.get(key, set()) if l)
        except Exception:
            locs = []
        if len(locs) > 1:
            item["check"] = {"status": "consistent_across_sources",
                             "detail": f"same explicit value repeated in {len(locs)} locations: "
                                       + ", ".join(locs[:3])}
        else:
            item["check"] = {"status": "recorded",
                             "detail": "explicit statement recorded with locator; not independently "
                                       "recomputable from the provided materials"}
    conflicts = []
    for key in sorted(values_by, key=lambda k: (k[0], k[2], k[1])):
        pairs = values_by[key]
        name = key[0]
        if len(name) < 3:
            continue
        locs = sorted({str(c.get("locator")) for c, _ in pairs if c.get("locator")})
        distinct = sorted({str(dec) for _, dec in pairs})
        if len(distinct) < 2 or len(locs) < 2:
            continue
        conflicts.append({
            "name": name, "unit_key": key[1], "conditions": key[2], "values": distinct,
            "locators": [c.get("locator") for c, _ in pairs[:6]],
            "detail": "; ".join(f"{c.get('locator')}: {c.get('raw')}" for c, _ in pairs[:4])})
        for c, _ in pairs:
            c["check"] = {"status": "conflict",
                          "detail": "different explicit values reported for the same named quantity "
                                    "under the same stated conditions; not silently reconciled"}
    counts = {"metrics": 0, "conditions": 0, "counts": 0, "table_values": 0, "json_values": 0,
              "stated_numbers": 0}
    kind_map = {"metric": "metrics", "condition": "conditions", "count": "counts",
                "table_value": "table_values", "json_value": "json_values",
                "stated_number": "stated_numbers"}
    for item in claims:
        bucket = kind_map.get(item.get("kind"), "stated_numbers")
        counts[bucket] += 1
    summary = {"total": len(claims)}
    summary.update(counts)
    summary["consistent_across_sources"] = sum(
        1 for item in claims if item["check"]["status"] == "consistent_across_sources")
    summary["conflicts"] = len(conflicts)
    return {
        "tool": TOOL, "version": VERSION, "auto_draft": True,
        "note": ("Explicit numeric metrics and conditions recorded from the provided materials with "
                 "locators. Values are copied from the materials; they are not recomputed, inferred "
                 "or filled with zero."),
        "summary": summary, "claims": claims, "conflicts": conflicts,
        "limitations": [
            "Consistency checks only compare repeated explicit statements; without formulas or "
            "per-item raw data these values cannot be independently recomputed.",
            "A recorded value without a repeated source is a single reported statement, not an "
            "independently verified result.",
        ],
    }


def audit_claims(input_root):
    root = Path(input_root)
    if root.is_file():
        root = root.parent
    if not root.is_dir():
        return _finalize([])
    files = []
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(root).as_posix()
        if rel.rsplit("/", 1)[-1] in SKIP_NAMES:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        files.append((size, rel, path))
    files.sort(key=lambda item: (item[0], item[1]))
    claims = []
    for _size, rel, path in files:
        suffix = path.suffix.lower()
        chunk = []
        try:
            if suffix in DATA_SUFFIXES:
                chunk = _table_claims(rel, path)
            elif suffix == ".json":
                chunk = _json_claims(rel, path)
            elif suffix in TEXT_SUFFIXES:
                for _f, locator, plain in _claim_segments(path, rel):
                    chunk.extend(_text_claims(rel, locator, plain))
                    if len(chunk) >= MAX_CLAIMS:
                        break
        except Exception:
            chunk = []
        for item in chunk:
            claims.append(item)
            if len(claims) >= MAX_CLAIMS:
                break
        if len(claims) >= MAX_CLAIMS:
            break
    return _finalize(claims)
