"""Evidence card extraction from arbitrary case.json and text materials."""
from __future__ import annotations
import csv
import io
import json
import os
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
import pd_io
import pd_materials

UNIT_LIST = [
    "mg/kg", "mg/L", "µg/L", "μg/L", "g/L", "g/kg", "mg/g", "mg/mL", "µg/mL", "μg/mL",
    "ng/mL", "ng/L", "pg/mL", "m2/g", "m²/g", "cm-1", "cm−1", "mmol/L", "µmol/L",
    "μmol/L", "nmol/L", "mol/L", "mM", "µM", "μM", "nM", "pM", "kPa", "MPa", "GPa", "Pa",
    "kDa", "Da", "ppm", "ppb", "vol%", "v/v", "wt%", "w/w", "rpm", "a.u.", "fold", "folds",
    "copies", "CFU/mL", "CFU/g", "seeds", "plants", "cells", "pots", "patients",
    "participants", "samples", "replicates", "blocks", "plots", "trees", "animals",
    "mice", "rats", "wells", "cultures", "colonies", "°C", "℃", "%", "％", "mg", "µg",
    "μg", "ng", "pg", "kg", "mL", "µL", "μL", "dL", "km", "cm", "mm", "µm", "μm", "nm",
    "ms", "µs", "μs", "min", "hr", "hrs", "wk", "weeks", "week", "months", "month",
    "years", "year", "days", "day", "kW", "mW", "kV", "mV", "mA", "kHz", "MHz", "GHz",
    "Hz", "bp", "kb", "Mb", "Gb", "g", "L", "K", "M", "m", "s", "d", "h", "W", "V", "A",
    "J", "kJ", "MJ", "N",
]
_UNITS = sorted({u for u in UNIT_LIST} | {u.lower() for u in UNIT_LIST if len(u) > 1},
                key=len, reverse=True)
UNIT_RE = re.compile(r"\s?(" + "|".join(re.escape(u) for u in _UNITS) + r")(?![A-Za-z0-9])")

ATOMS = (r"(?:mg|µg|μg|ng|pg|kg|g|mol|mmol|µmol|μmol|nmol|mL|µL|μL|dL|L|m2|m²|cm2|cm²|"
         r"ha|cm|mm|nm|µm|μm|m|days|day|wk|yr|s|h|d|K|N|P|C)")
ATOMS_LIST = ["mg", "μg", "ng", "pg", "kg", "g", "mmol", "mol", "μmol", "nmol", "ml", "μl",
              "dl", "l", "m2", "cm2", "cm", "mm", "nm", "μm", "ha", "days", "day", "wk", "yr",
              "s", "h", "d", "k", "n", "p", "c", "w", "v", "a", "j"]
_ATOM_PAT = "(?:" + "|".join(re.escape(a) for a in sorted(ATOMS_LIST, key=len, reverse=True)) + ")"
POW_MINUS = r"(?:[-\u2212]?1|\u207b\u00b9)"
COMPOUND_UNIT_RE = re.compile(
    r"\s?(" + ATOMS + r"\s*[·\s/]\s*" + ATOMS + r"\s*" + POW_MINUS + r")(?![0-9A-Za-z])")

_NUM_CORE = r"[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:[.,]\d+)?"
NUM_RE = re.compile(r"(?<![\w.])(" + _NUM_CORE + r")")
P_RE = re.compile(r"(?<![A-Za-z])[Pp](?:-[Vv]alues?)?\s*(?:<=|>=|≤|≥|<|>|=|≈|~)\s*(\d*\.?\d+)")
N_RE = re.compile(r"(?<![A-Za-z])[Nn]\s*=\s*(\d+)")
SD_RE = re.compile(r"(?<![\w.])([+\-−]?\d+(?:\.\d+)?)\s*(±|\+/-)\s*(\d+(?:\.\d+)?)")
SD_PREFIX_RE = re.compile(r"(?<![A-Za-z])(?:SD|SE|SEM|s\.d\.|S\.D\.)\s*[=:]?\s*([+\-−]?\d+(?:\.\d+)?)")
FOLD_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)[\s-]*(?:fold|folds)\b")
SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
SCI_RE = re.compile(
    r"(?<![\w.])([+\-−]?\d+(?:[.,]\d+)?)\s*[×xX*·]\s*10\s*(?:\^|\*\*)?\s*"
    r"([+\-−]?\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)(?![\w.])")
SCI_E_RE = re.compile(r"(?<![\w.])([+\-−]?\d+(?:\.\d+)?)[eE]([+\-−]?\d+)(?![\w.])")
RANGE_RE = re.compile(
    r"(?<![\w.])(" + _NUM_CORE + r")\s*(?:–|—|-|to|through)\s*(" + _NUM_CORE + r")")
CIT_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[,;–-]\s*\d+)*\s*\]")
SENT_RE = re.compile(r"(?:[.!?]+(?=\s|$)|[。！？]+)\s*")
ABBREV_END_RE = re.compile(
    r"(?i)(?:\bet al|\bfigs?|\beqs?|\brefs?|\btab|\btable|\bvs|\bnos?|\bapprox|\bca|"
    r"\be\.g|\bi\.e|\bcf|\bdr|\bprof|\bst|\bmr|\bms|\binc|\bspp|\bal|\bed|\beds|\bvol|"
    r"\bpp|\bcomp|\bno)\.$")
INITIAL_RE = re.compile(r"(?:^|[\s(])[A-Z]\.$")

ROOT_SKIP = {"task", "tasks", "instruction", "instructions", "prompt", "prompts",
             "output_contract", "outputcontract", "contract", "rubric", "scoring",
             "requirements", "case_id", "caseid", "id", "task_id", "title", "audience",
             "tone", "style", "language", "meta", "metadata", "description", "goal"}
INNER_SKIP = {"task", "instruction", "instructions", "prompt", "output_contract",
              "rubric", "scoring", "requirements", "contract"}
REF_KEY_RE = re.compile(r"^(references?|bibliography|refs|literature|citations?)$", re.I)
REF_FIELDS = ["authors", "year", "title", "journal", "doi", "volume", "issue", "pages", "url"]
REF_ALIASES = {
    "authors": "authors", "author": "authors", "creators": "authors",
    "author_names": "authors", "authors_list": "authors",
    "year": "year", "date": "year", "published": "year", "publication_year": "year",
    "pub_year": "year", "year_published": "year",
    "title": "title",
    "journal": "journal", "venue": "journal", "container": "journal",
    "journal_name": "journal", "publication": "journal", "source": "journal",
    "booktitle": "journal", "conference": "journal",
    "doi": "doi", "doi_url": "doi", "volume": "volume", "vol": "volume",
    "issue": "issue", "number": "issue", "pages": "pages", "page": "pages",
    "url": "url", "link": "url",
}
JSON_SUFFIXES = {".md", ".markdown", ".txt", ".log", ".rst", ".csv", ".tsv", ".json"}
TEXT_SUFFIXES = JSON_SUFFIXES | {".pdf", ".docx", ".xlsx", ".pptx", ".html", ".htm", ".xhtml", ".bib", ".bibtex"}


def canon_decimal(value):
    text = pd_io.clean_number_text(value)
    if text.startswith("."):
        text = "0" + text
    elif text.startswith("-."):
        text = "-0" + text[1:]
    elif text.startswith("+."):
        text = "+0" + text[1:]
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        return None
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None
    return decimal_to_plain(dec)


def decimal_to_plain(dec):
    out = format(dec, "f")
    if "." in out:
        out = out.rstrip("0").rstrip(".")
    if out in ("-0", "+0", ""):
        out = "0"
    return out


def norm_unit(unit):
    if not unit:
        return ""
    s = str(unit).strip()
    s = s.replace("µ", "μ").replace("℃", "°C").replace("％", "%")
    s = s.replace("⁻¹", "-1").replace("\u2212", "-").replace("²", "2").replace("³", "3")
    low = s.lower()
    m = re.fullmatch(r"(" + _ATOM_PAT + r")\s*[·./\s]?\s*(" + _ATOM_PAT + r")\s*-1", low)
    if m:
        return m.group(1) + "/" + m.group(2)
    return re.sub(r"\s+", "", low)


def split_sentences(text):
    spans, start = [], 0
    for m in SENT_RE.finditer(text):
        end = m.end()
        if m.group(0).startswith("."):
            seg = text[start:m.end()].rstrip()
            if ABBREV_END_RE.search(seg) or INITIAL_RE.search(seg):
                continue
        if end > start and text[start:end].strip():
            spans.append((start, end))
        start = max(start, end)
    if text[start:].strip():
        spans.append((start, len(text)))
    if not spans and text.strip():
        spans = [(0, len(text))]
    return spans


def context_at(text, start, end, spans):
    for a, b in spans:
        if a <= start < b:
            sent = text[a:b].strip()
            if len(sent) <= 360:
                return sent
            lo = max(a, start - 130)
            hi = min(b, end + 130)
            out = text[lo:hi].strip()
            return ("... " + out + " ...") if (lo > a or hi < b) else out
    lo = max(0, start - 120)
    hi = min(len(text), end + 120)
    return text[lo:hi].strip()


def window_key(text, sent_start, start, unit):
    chunk = text[sent_start:start]
    tokens = re.findall(r"[A-Za-z0-9_%/.,=()-]+", chunk)[-4:]
    norm = []
    for tok in tokens:
        t = re.sub(r"\d+(?:[.,]\d+)?", "#", tok)
        norm.append(t.lower())
    alpha = [t for t in norm if re.search(r"[a-z]", t)]
    if len(alpha) < 2 or not any(len(t) >= 3 for t in alpha):
        return ""
    return " ".join(norm) + "|" + norm_unit(unit)


def _sent_start(spans, pos):
    for a, b in spans:
        if a <= pos < b:
            return a
    return 0


def _sent_end(spans, pos, limit):
    for a, b in spans:
        if a <= pos < b:
            return b
    return limit


def _conflict_pre(text, sent_start, start):
    """Numbers mentioned shortly before the token (same sentence) act as conditions."""
    chunk = text[sent_start:start]
    tokens = re.findall(r"[A-Za-z0-9_%/.,=()-]+", chunk)[-8:]
    out = []
    for tok in tokens:
        core = tok.strip(",;:()[]")
        for digits in re.findall(r"\d+(?:[.,]\d+)?", core):
            out.append(digits)
    return out[-3:]


def _conflict_post(text, end, sent_end):
    """Bare small integers right after the token (e.g. 'replicate 2') identify items."""
    chunk = text[end:sent_end]
    out = []
    for tok in re.findall(r"[A-Za-z0-9_%/.,=()-]+", chunk):
        if re.fullmatch(r"\d{1,3}[.,;:)]*", tok):
            out.append(tok.rstrip(".,;:)"))
            if len(out) >= 2:
                break
    return out


def window_meta(text, sent_start, start, end, unit, sent_end):
    return {
        "window": window_key(text, sent_start, start, unit),
        "window_pre": _conflict_pre(text, sent_start, start),
        "window_post": _conflict_post(text, end, sent_end),
    }


def extract_numbers(text):
    spans = split_sentences(text)
    found, covered = [], []

    def overlaps(s, e):
        return any(not (e <= a or s >= b) for a, b in covered)

    def unit_at(pos):
        cm = COMPOUND_UNIT_RE.match(text, pos)
        if cm:
            return cm.group(1), cm.end()
        um = UNIT_RE.match(text, pos)
        if um:
            return um.group(1), um.end()
        return "", pos

    def display_unit(u):
        if not u:
            return ""
        s = str(u).replace("％", "%").replace("℃", "°C").replace("µ", "μ")
        s = s.replace("\u2212", "-").replace("\u00a0", " ")
        return pd_io.norm_space(s)

    def add(kind, s, e, raw, value, unit, uncertainty, end_pos):
        if value is None:
            return
        covered.append((s, e))
        if end_pos > e:
            covered.append((e, end_pos))
        sent_start = _sent_start(spans, s)
        meta = window_meta(text, sent_start, s, end_pos, unit, _sent_end(spans, s, len(text)))
        found.append({
            "kind": kind, "raw": pd_io.norm_space(raw), "value": value,
            "unit": display_unit(unit), "uncertainty": uncertainty, "start": s, "end": end_pos,
            "context": context_at(text, s, end_pos, spans),
            "window": meta["window"], "window_pre": meta["window_pre"],
            "window_post": meta["window_post"],
        })

    def sci_value(mant, exp_text):
        exp_text = exp_text.translate(SUPERSCRIPT)
        try:
            exp = int(exp_text)
        except ValueError:
            return None
        if abs(exp) > 30:
            return None
        mant_clean = pd_io.clean_number_text(mant)
        try:
            return decimal_to_plain(Decimal(mant_clean) * (Decimal(10) ** exp))
        except (InvalidOperation, ValueError):
            return None

    for rx, has_e in ((SCI_RE, False), (SCI_E_RE, True)):
        for m in rx.finditer(text):
            if overlaps(m.start(), m.end()):
                continue
            exp_group = m.group(2) if has_e else m.group(2)
            value = sci_value(m.group(1), exp_group)
            if value is None:
                continue
            unit, end_pos = unit_at(m.end())
            add("number", m.start(), m.end(), text[m.start():end_pos], value, unit, None, end_pos)

    for m in RANGE_RE.finditer(text):
        if overlaps(m.start(1), m.end(1)) or overlaps(m.start(2), m.end(2)):
            continue
        unit, end_pos = unit_at(m.end())
        if not unit:
            continue  # unitless ranges are handled bound by bound by the generic pass
        v1 = canon_decimal(m.group(1))
        v2 = canon_decimal(m.group(2))
        add("number", m.start(1), m.end(1), text[m.start(1):m.end(1)] + " " + unit,
            v1, unit, None, end_pos)
        add("number", m.start(2), m.end(2), text[m.start(2):end_pos],
            v2, unit, None, end_pos)

    for m in P_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        add("stat", m.start(), m.end(), m.group(0), canon_decimal(m.group(1)), "p", None, m.end())
    for m in SD_PREFIX_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        add("stat", m.start(), m.end(), m.group(0), canon_decimal(m.group(1)), "sd", None, m.end())
    for m in SD_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        unit, end_pos = unit_at(m.end())
        if not unit:
            unit, end_pos = unit_at(m.end(1))
        add("stat", m.start(), m.end(), m.group(0), canon_decimal(m.group(1)), unit, m.group(3), end_pos)
        sd_val = canon_decimal(m.group(3))
        if sd_val is not None and not overlaps(m.start(3), m.end(3)):
            covered.append((m.start(3), m.end(3)))
            meta = window_meta(text, _sent_start(spans, m.start()), m.start(3), m.end(3), "sd",
                               _sent_end(spans, m.start(), len(text)))
            found.append({
                "kind": "stat", "raw": pd_io.norm_space("SD " + m.group(3)), "value": sd_val,
                "unit": "sd", "uncertainty": None, "start": m.start(3), "end": m.end(3),
                "context": context_at(text, m.start(), m.end(), spans),
                "window": meta["window"], "window_pre": meta["window_pre"],
                "window_post": meta["window_post"],
            })
    for m in N_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        add("stat", m.start(), m.end(), m.group(0), canon_decimal(m.group(1)), "n", None, m.end())
    for m in FOLD_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        add("stat", m.start(), m.end(), m.group(0), canon_decimal(m.group(1)), "fold", None, m.end())

    for m in NUM_RE.finditer(text):
        s, e = m.span()
        if overlaps(s, e):
            continue
        if any(b.start() <= s < b.end() for b in CIT_BRACKET_RE.finditer(text)):
            continue
        value = canon_decimal(m.group(1))
        if value is None:
            continue
        unit, end_pos = unit_at(e)
        digits = re.sub(r"\D", "", m.group(1).split(".")[0].split(",")[0])
        has_dec = bool(re.search(r"[.,]\d", m.group(1)))
        if not (unit or has_dec or len(digits) >= 3):
            continue
        if not unit and s > 0 and text[s - 1] in "%°":
            continue
        add("number", s, end_pos, text[s:end_pos], value, unit, None, end_pos)
    found.sort(key=lambda r: r["start"])
    return found


def _is_scalar(value):
    return isinstance(value, (str, int, float, bool)) or value is None


def _fmt_scalar(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    return str(value)


def _hint(key, parent):
    low = re.sub(r"[^a-z0-9]+", "_", str(key).lower()).strip("_")
    return low or parent


def _classify(hint):
    h = hint or ""
    if any(t in h for t in ("caption", "figure", "fig_", "legend")):
        return "caption"
    if "note" in h:
        return "note"
    if any(t in h for t in ("table", "row", "record", "measure", "data", "summary")):
        return "row"
    return "passage"


def _looks_like_ref_rows(node):
    refish = {"doi", "journal", "venue", "authors", "author", "title", "year", "pages"}
    for row in node:
        if not isinstance(row, dict):
            return False
        keys = {str(k).lower() for k in row}
        if len(keys & refish) < 2:
            return False
    return True


def parse_ref_string(text):
    raw = pd_io.norm_space(text)
    fields = {}
    dm = re.search(r"10\.\d{4,9}/[^\s\"'<>]+", raw)
    if dm:
        fields["doi"] = dm.group(0).rstrip(".,;)")
    ym = re.search(r"\((?:19|20)\d{2}[a-z]?\)", raw) or re.search(r"\b(?:19|20)\d{2}[a-z]?\b", raw)
    if ym:
        fields["year"] = re.search(r"(?:19|20)\d{2}", ym.group(0)).group(0)
        prefix = raw[:ym.start()].strip(" .(),;")
        if 2 <= len(prefix) <= 200 and not re.search(r"\d", prefix):
            fields["authors"] = prefix
    if ym:
        after = raw[ym.end():].lstrip(" .")
        tm = re.match(r"([^.]{10,}?)\.(?:\s|$)", after)
        if tm:
            fields["title"] = tm.group(1).strip()
    if not fields.get("title"):
        parts = [p.strip() for p in re.split(r"\.\s+", raw) if len(p.strip()) > 12]
        if parts:
            fields["title"] = parts[0]
    tail = raw
    if fields.get("title") and fields["title"] in raw:
        tail = raw.split(fields["title"], 1)[1].lstrip(". ").strip()
        jm = re.match(r"([A-Z][^,.;]{2,80})", tail)
        if jm:
            fields["journal"] = jm.group(1).strip()
            tail = tail[jm.end():]
    vm = re.search(r",\s*(\d+)\s*(?:\(([^)]+)\))?\s*(?:,\s*([A-Za-z]?\d+\s*[–-]?\s*\d*))?", tail)
    if vm:
        fields["volume"] = vm.group(1)
        if vm.group(2):
            fields["issue"] = vm.group(2)
        if vm.group(3):
            fields["pages"] = vm.group(3).strip()
    if not fields.get("authors"):
        head = raw.split(".")[0].strip()
        if 2 <= len(head) <= 160 and not re.search(r"\d", head):
            fields["authors"] = head
    return fields


def _unique_key(base, used):
    key = base
    n = 2
    while key in used:
        key = "%s_%d" % (base, n)
        n += 1
    used.add(key)
    return key


def _ref_from_scalar_fields(fields, raw, source, used):
    ref_key = fields.pop("key", None) or fields.pop("id", None) or "R%d" % (len(used) + 1)
    ref_key = _unique_key(str(ref_key).strip(), used)
    missing = [f for f in ("authors", "year", "title", "journal", "doi") if not fields.get(f)]
    return {"ref_key": ref_key, "fields": fields, "missing": missing,
            "source": source, "raw": raw[:400]}


def _collect_refs(items, path, refs, used):
    for i, item in enumerate(items):
        src = "%s[%d]" % (path, i)
        fields = {}
        if isinstance(item, str):
            raw = item.strip()
            fields = parse_ref_string(raw)
            if len(raw) < 200 and re.fullmatch(r"[A-Za-z0-9_.:-]+", raw):
                fields = {"key": raw}
        elif isinstance(item, dict):
            raw = "; ".join("%s: %s" % (k, _fmt_scalar(v)) for k, v in item.items() if _is_scalar(v))
            for k, v in item.items():
                kl = str(k).lower()
                if kl in ("key", "citekey", "cite_key", "label", "ref_key", "citation_key"):
                    if _is_scalar(v) and str(v).strip():
                        fields["key"] = str(v).strip()
                    continue
                if kl == "id" and _is_scalar(v) and str(v).strip():
                    fields.setdefault("id", str(v).strip())
                    continue
                alias = REF_ALIASES.get(kl)
                if alias and _is_scalar(v) and v is not None and str(v).strip():
                    val = str(v).strip()
                    if alias == "year":
                        ym = re.search(r"(?:19|20)\d{2}", val)
                        val = ym.group(0) if ym else val
                    if alias == "authors" and isinstance(v, list):
                        val = "; ".join(str(x) for x in v)
                    fields[alias] = val
        else:
            continue
        if not fields:
            continue
        refs.append(_ref_from_scalar_fields(fields, raw, src, used))


def _collect_ref_map(mapping, path, refs, used):
    for key, val in mapping.items():
        src = "%s.%s" % (path, key)
        fields = {"key": str(key)}
        if isinstance(val, str):
            parsed = parse_ref_string(val)
            fields.update(parsed)
            raw = val.strip()
        elif isinstance(val, dict):
            raw = "; ".join("%s: %s" % (k, _fmt_scalar(v)) for k, v in val.items() if _is_scalar(v))
            for k, v in val.items():
                alias = REF_ALIASES.get(str(k).lower())
                if alias and _is_scalar(v) and v is not None and str(v).strip():
                    text = str(v).strip()
                    if alias == "year":
                        ym = re.search(r"(?:19|20)\d{2}", text)
                        text = ym.group(0) if ym else text
                    fields[alias] = text
        else:
            continue
        refs.append(_ref_from_scalar_fields(fields, raw, src, used))


def _collect_ref_list(node, path, refs, used):
    if _looks_like_ref_rows(node):
        _collect_refs(node, path, refs, used)
    else:
        for i, item in enumerate(node):
            if isinstance(item, dict):
                _collect_refs([item], "%s[%d]" % (path, i), refs, used)


def _dict_scalar_row(node):
    scalars = []
    for k, v in node.items():
        if not _is_scalar(v) or v is None:
            continue
        if isinstance(v, str) and len(v.strip()) >= 8:
            continue
        scalars.append((str(k), _fmt_scalar(v)))
    if len(scalars) >= 2:
        return scalars
    return None


def _walk_tree(node, units, refs, used_keys, prefix="$", hint="", root=False):
    if isinstance(node, dict):
        if not root:
            row = _dict_scalar_row(node)
            if row:
                units.append({"path": prefix, "hint": "row", "kind": "row",
                              "text": "; ".join("%s=%s" % kv for kv in row), "row": dict(row)})
        skip = ROOT_SKIP if root else INNER_SKIP
        for key, val in node.items():
            ks = str(key)
            if ks.lower() in skip:
                continue
            child_hint = _hint(ks, hint)
            if REF_KEY_RE.match(ks) and val:
                if isinstance(val, list):
                    _collect_ref_list(val, prefix + "." + ks, refs, used_keys)
                    continue
                if isinstance(val, dict):
                    keys_low = {str(x).lower() for x in val}
                    if any(k in REF_ALIASES or k in ("key", "citekey", "label") for k in keys_low):
                        _collect_refs([val], prefix + "." + ks, refs, used_keys)
                    else:
                        _collect_ref_map(val, prefix + "." + ks, refs, used_keys)
                    continue
            _walk_tree(val, units, refs, used_keys, prefix + "." + ks, child_hint, False)
    elif isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node) and _looks_like_ref_rows(node):
            _collect_refs(node, prefix, refs, used_keys)
            return
        text_cols = {"note", "notes", "text", "content", "body", "caption", "paragraph",
                     "sentence", "details", "description"}
        if node and all(isinstance(x, dict) for x in node):
            text_rows = sum(1 for row in node if any(
                str(k).lower() in text_cols and isinstance(v, str) and len(v.strip()) >= 25
                for k, v in row.items()))
            if text_rows * 2 >= len(node):
                for i, item in enumerate(node):
                    _walk_tree(item, units, refs, used_keys, "%s[%d]" % (prefix, i), hint, False)
                return
        if node and all(isinstance(x, dict) for x in node) and all(
                sum(1 for v in x.values() if _is_scalar(v)) >= 2 for x in node):
            for i, row in enumerate(node):
                scalars = [(str(k), _fmt_scalar(v)) for k, v in row.items() if _is_scalar(v)]
                row_text = "; ".join("%s=%s" % (k, v) for k, v in scalars)
                units.append({"path": "%s[%d]" % (prefix, i), "hint": "row", "kind": "row",
                              "text": row_text, "row": dict(scalars)})
                for k, v in row.items():
                    if not _is_scalar(v):
                        _walk_tree(v, units, refs, used_keys, "%s[%d].%s" % (prefix, i, k),
                                   _hint(k, hint), False)
            return
        for i, item in enumerate(node):
            if isinstance(item, (str, int, float)):
                if isinstance(item, str) and len(item.strip()) >= 8:
                    units.append({"path": "%s[%d]" % (prefix, i), "hint": hint,
                                  "kind": _classify(hint), "text": item.strip()})
            else:
                _walk_tree(item, units, refs, used_keys, "%s[%d]" % (prefix, i), hint, False)
    elif isinstance(node, str):
        text = node.strip()
        if len(text) >= 8 and not re.fullmatch(
                r"(?i)(?:fig(?:ure)?\.?|table|supp(?:lementary)?)\s*S?\d+[A-Za-z]?|(?:图|表|补充图|补充表)\s*S?\d+",
                text):
            units.append({"path": prefix, "hint": hint, "kind": _classify(hint), "text": text})


def parse_bibtex(text):
    """Parse BibTeX entries into reference field dicts (stdlib only, best effort)."""
    entries = []
    n = len(text)
    for m in re.finditer(r"@(\w+)\s*\{", text):
        open_idx = m.end() - 1
        depth, j = 0, open_idx
        while j < n:
            ch = text[j]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        if depth != 0:
            continue
        body = text[open_idx + 1:j]
        if "," not in body:
            continue
        key, rest = body.split(",", 1)
        key = key.strip()
        if not key or not re.fullmatch(r"[A-Za-z0-9_.:/-]+", key):
            continue
        fields = {}
        rest_len = len(rest)
        for fm in re.finditer(r"([A-Za-z][A-Za-z0-9_-]*)\s*=\s*", rest):
            name = fm.group(1).lower()
            vpos = fm.end()
            if vpos >= rest_len:
                continue
            if rest[vpos] == "{":
                d, k = 0, vpos
                while k < rest_len:
                    if rest[k] == "{":
                        d += 1
                    elif rest[k] == "}":
                        d -= 1
                        if d == 0:
                            break
                    k += 1
                val = rest[vpos + 1:k]
            elif rest[vpos] == '"':
                k = rest.find('"', vpos + 1)
                if k == -1:
                    k = rest_len
                val = rest[vpos + 1:k]
            else:
                am = re.match(r"[^,\n]+", rest[vpos:])
                val = am.group(0) if am else ""
            val = pd_io.norm_space(val.replace("{", "").replace("}", ""))
            if val and name not in fields:
                fields[name] = val
        if not fields:
            continue
        out_fields = {"key": key}
        for k, v in fields.items():
            if k in ("author", "authors", "editor"):
                v = re.sub(r"\s+and\s+", "; ", v)
                out_fields["authors"] = out_fields.get("authors") or v
            elif k in ("year", "date"):
                ym = re.search(r"(?:19|20)\d{2}", v)
                out_fields.setdefault("year", ym.group(0) if ym else v)
            elif k in ("journal", "booktitle", "journaltitle"):
                out_fields.setdefault("journal", v)
            elif k == "title":
                out_fields.setdefault("title", v)
            elif k == "doi":
                out_fields["doi"] = v
            elif k == "volume":
                out_fields["volume"] = v
            elif k in ("number", "issue"):
                out_fields.setdefault("issue", v)
            elif k == "pages":
                out_fields["pages"] = v
            elif k in ("url", "howpublished", "link"):
                out_fields.setdefault("url", v)
        raw = pd_io.norm_space(text[m.start():j + 1])
        entries.append({"fields": out_fields, "raw": raw[:400]})
    return entries


def _add_text_file(path, units, refs, used_keys, warnings, label=None):
    suffix = path.suffix.lower()
    name = label or path.name
    if suffix in pd_materials.SUPPORTED_EXTS:
        blocks, warns = pd_materials.extract_blocks(path)
        for remark in warns:
            warnings.append("%s: %s" % (name, remark))
        for locator, kind, text, row in blocks:
            unit = {"path": "file:%s:%s" % (name, locator), "hint": kind, "kind": kind, "text": text}
            if row:
                unit["row"] = row
            units.append(unit)
        return
    text = pd_io.read_text(path)
    if suffix == ".json":
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if data is not None:
            _walk_tree(data, units, refs, used_keys, prefix="file:" + name + ":$", root=True)
            return
    if suffix in (".csv", ".tsv"):
        delim = "\t" if suffix == ".tsv" else ","
        try:
            rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        except csv.Error:
            rows = []
        if rows:
            header = [h.strip() for h in rows[0]]
            for i, row in enumerate(rows[1:], start=1):
                if not any(cell.strip() for cell in row):
                    continue
                pairs = []
                for j, cell in enumerate(row):
                    col = header[j] if j < len(header) and header[j] else "col%d" % (j + 1)
                    pairs.append("%s=%s" % (col, cell.strip()))
                row_text = "; ".join(pairs)
                units.append({"path": "file:%s:row[%d]" % (name, i), "hint": "row",
                              "kind": "row", "text": row_text, "row": dict(p.split("=", 1) for p in pairs)})
        return
    if suffix in (".bib", ".bibtex"):
        for i, item in enumerate(parse_bibtex(text)):
            refs.append(_ref_from_scalar_fields(item["fields"], item["raw"],
                                                "file:%s:entry[%d]" % (name, i), used_keys))
        return
    pidx, pending = 0, []
    for m in re.finditer(r"[^\n]+(?:\n(?!\s*\n)[^\n]+)*", text):
        lines = m.group(0).split("\n")
        i = 0
        while i < len(lines) and re.match(r"^\s*#{1,6}\s+", lines[i]):
            pending.append(lines[i].strip())
            i += 1
        kept = [ln for ln in lines[i:]
                if not re.match(r"^\s*(?:#{1,6}\s+|```|[-*_]{3,}\s*$)", ln)]
        if not kept:
            continue
        para = "\n".join(kept).strip()
        if len(para) < 8:
            continue
        kind = _classify("note")
        if re.match(r"(?i)^\s*(?:Figure|Fig\.?|Table|图|表)\s*S?\d+\s*[.:：]", para):
            kind = "caption"
        unit = {"path": "file:%s:para[%d]" % (name, pidx), "hint": "note",
                "kind": kind, "text": para, "file_char": [m.start(), m.end()]}
        if pending:
            unit["head_prefix"] = "\n".join(pending)
            pending = []
        units.append(unit)
        pidx += 1
    if pending:
        units.append({"path": "file:%s:heading[%d]" % (name, pidx), "hint": "note",
                      "kind": "heading", "text": "\n".join(pending)})


SKIP_INPUT_FILES = ("case.json", "task.md", "task.txt", "instructions.md", "result.json",
                    "output-requirements.md", "resources.yaml")
SKIP_INPUT_DIRS = ("common", "environment", "__pycache__", "node_modules", ".git")
MAX_SCAN_DEPTH = 3


def _unsupported_warning(name, suffix):
    if suffix in pd_materials.IMAGE_EXTS:
        return ("%s: image material is not parsed offline; run OCR/vision on it, "
                "save the text, and add it with --extra" % name)
    if suffix in pd_materials.OFFICE_LEGACY_EXTS:
        return "%s: legacy Office format; convert to docx/xlsx/pptx or csv/txt" % name
    return "%s: unsupported file type (%s); convert to text and use --extra" % (
        name, suffix or "no extension")


def _iter_input_files(d):
    """Top-level input files first, then nested files up to MAX_SCAN_DEPTH (label=relative path)."""
    top = []
    for path in sorted(d.iterdir(), key=lambda p: p.name):
        if path.is_file() and not path.name.startswith("."):
            top.append((path, path.name))
    nested = []
    for root, dirs, files in os.walk(str(d)):
        root_path = Path(root)
        rel_dir = root_path.relative_to(d)
        depth = 0 if rel_dir == Path(".") else len(rel_dir.parts)
        dirs[:] = sorted(x for x in dirs if not x.startswith(".")
                         and x not in SKIP_INPUT_DIRS and depth < MAX_SCAN_DEPTH)
        if depth == 0:
            continue
        for fname in sorted(files):
            if fname.startswith("."):
                continue
            path = root_path / fname
            if path.is_file():
                nested.append((path, path.relative_to(d).as_posix()))
    return top + nested


def collect_materials(case, input_dir=None, extras=()):
    units, refs, warnings, used_keys, seen = [], [], [], set(), set()
    _walk_tree(case, units, refs, used_keys, root=True)
    if input_dir:
        d = Path(input_dir)
        if d.is_dir():
            if (d / "environment" / "resources.yaml").is_file():
                warnings.append("resources.yaml: resource index skipped as evidence; materials in the "
                                "input directory are indexed automatically")
            for path, label in _iter_input_files(d):
                if path.name.lower() in SKIP_INPUT_FILES:
                    if label == "resources.yaml":
                        warnings.append("resources.yaml: resource index skipped as evidence; materials "
                                        "in the input directory are indexed automatically")
                    continue
                suffix = path.suffix.lower()
                if suffix not in TEXT_SUFFIXES:
                    warnings.append(_unsupported_warning(label, suffix))
                    continue
                key = str(path.resolve()).lower()
                if key in seen:
                    continue
                seen.add(key)
                try:
                    _add_text_file(path, units, refs, used_keys, warnings,
                                   label=None if label == path.name else label)
                except Exception as exc:
                    warnings.append("%s: could not be read (%s)" % (label, type(exc).__name__))
        else:
            warnings.append("input directory not found: %s" % d.name)
    for extra in extras or []:
        path = Path(extra)
        if not path.is_file():
            warnings.append("extra material not found: %s" % path.name)
            continue
        key = str(path.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            _add_text_file(path, units, refs, used_keys, warnings)
        except Exception as exc:
            warnings.append("extra %s: could not be read (%s)" % (path.name, type(exc).__name__))
    return units, refs, warnings


def find_conflicts(cards):
    groups = {}
    for c in cards:
        if c.get("kind") not in ("number", "stat") or not c.get("window") or c.get("value") is None:
            continue
        key = c["window"]
        if len(key.split("|")[0]) < 8:
            continue
        # Same phrasing only counts as the same quantity when the surrounding conditions
        # (numbers just before, item labels just after) also agree.
        sig = (key, tuple(c.get("window_pre") or ()), tuple(c.get("window_post") or ()))
        groups.setdefault(sig, []).append(c)
    conflicts = []
    for sig, group in groups.items():
        key = sig[0]
        values = []
        for c in group:
            if c["value"] not in values:
                values.append(c["value"])
        if len(values) > 1:
            conflicts.append({
                "window": key,
                "values": values,
                "cards": [c["id"] for c in group],
                "sources": [c["source"] for c in group],
                "details": [{"id": c["id"], "raw": c["raw"], "source": c["source"]} for c in group],
            })
    conflicts.sort(key=lambda x: (x["cards"][0] if x["cards"] else "", x["window"]))
    return conflicts


def summarize(cards, conflicts, warnings=None):
    counts = {}
    for c in cards:
        counts[c["kind"]] = counts.get(c["kind"], 0) + 1
    sources = []
    for c in cards:
        src = c["source"]
        root = re.sub(r"\[\d+\].*$", "", src)
        if root not in sources:
            sources.append(root)
    return {
        "cards": len(cards),
        "by_kind": counts,
        "numbers": sum(1 for c in cards if c.get("value") is not None),
        "passages": sum(1 for c in cards if c["kind"] in ("passage", "note", "caption", "row")),
        "references": sum(1 for c in cards if c["kind"] == "reference"),
        "sources": sources[:80],
        "material_conflicts": conflicts,
        "warnings": list(warnings or []),
    }


DRAFT_STRONG_RE = re.compile(
    r"(?i)(?:^|[._\[\d$_])(?:draft|manuscript|draft_text|draft_md|draft_markdown|"
    r"manuscript_md|manuscript_text|initial_draft|input_draft|revised_draft|original_draft)"
    r"(?:$|[._\[\]\d])|初稿|原稿|草稿|待修改|待润色|待校对|手稿|论文初稿|原论文")
DRAFT_WEAK_RE = re.compile(
    r"(?i)(?:^|[._\[\d$_])(?:paper_text|article_text|document_text|existing_text|revised_text|"
    r"original_text|submitted_text|full_text|input_text)(?:$|[._\[\]\d])|原文")
DRAFT_EXCLUDE_RE = re.compile(
    r"(?i)comment|review|feedback|critique|rubric|instruction|checklist|prompt|"
    r"评语|意见|要求|评价")
DRAFT_HEAD_RE = re.compile(r"(?m)^#{1,3}\s+\S")
DRAFT_HEAD2_RE = re.compile(r"(?m)^##\s+\S")
DRAFT_FILE_STEM_RE = re.compile(
    r"(?i)^(?:draft|manuscript|paper|original|revised|existing|submitted|初稿|原稿|草稿|待修改|手稿)"
    r"(?:[_\- ].*)?$")
DRAFT_LOCATOR_RE = re.compile(
    r"^file:(.+?):(?:para|heading|page|row|sheet|slide|entry|char)[\[:]")


def _draft_unit_ok(unit):
    return (unit.get("kind") or "passage") in ("passage", "note", "caption")


def _draft_unit_text(unit):
    text = str(unit.get("text") or "").strip()
    pre = str(unit.get("head_prefix") or "").strip()
    if pre and text:
        return pre + "\n\n" + text
    return pre or text


def pick_existing_draft(units):
    """Locate material units that look like a draft waiting to be revised."""
    candidates, grouped, order = [], {}, []
    for i, unit in enumerate(units):
        path = str(unit.get("path") or "")
        kind = unit.get("kind") or "passage"
        text = str(unit.get("text") or "").strip()
        m = DRAFT_LOCATOR_RE.match(path)
        if m:
            root = m.group(1)
            if DRAFT_EXCLUDE_RE.search(root):
                continue
            base = root.rsplit("/", 1)[-1]
            stem = base.rsplit(".", 1)[0] if "." in base else base
            usable = _draft_unit_ok(unit) or kind == "heading"
            if DRAFT_FILE_STEM_RE.match(stem) and usable and text:
                if root not in grouped:
                    grouped[root] = []
                    order.append(root)
                grouped[root].append(i)
            continue
        if not _draft_unit_ok(unit) or not text or DRAFT_EXCLUDE_RE.search(path):
            continue
        if DRAFT_STRONG_RE.search(path) and len(text) >= 200:
            candidates.append({"source": path, "units": [i], "text": text})
        elif DRAFT_WEAK_RE.search(path) and len(text) >= 200 and DRAFT_HEAD_RE.search(text):
            candidates.append({"source": path, "units": [i], "text": text})
    for root in order:
        idxs = grouped[root]
        body = "\n\n".join(_draft_unit_text(units[j]) for j in idxs
                           if _draft_unit_text(units[j]))
        if len(body) >= 200:
            candidates.append({"source": root, "units": idxs, "text": body})
    for i, unit in enumerate(units):
        if not _draft_unit_ok(unit):
            continue
        text = str(unit.get("text") or "").strip()
        if len(text) >= 400 and len(DRAFT_HEAD2_RE.findall(text)) >= 2:
            candidates.append({"source": str(unit.get("path") or ""), "units": [i], "text": text})
    if not candidates:
        return None
    candidates.sort(key=lambda c: -len(c["text"]))
    return candidates[0] if len(candidates[0]["text"]) >= 200 else None


def build_cards(case, input_dir=None, extras=()):
    units, refs, warnings = collect_materials(case, input_dir=input_dir, extras=extras)
    cards, counter = [], [0]
    draft_pick = pick_existing_draft(units)
    draft_units = set(draft_pick["units"]) if draft_pick else set()
    unit_cards = {}

    def nid():
        counter[0] += 1
        return "E%03d" % counter[0]

    for ui, unit in enumerate(units):
        kind = unit.get("kind") or "passage"
        is_draft = ui in draft_units
        if kind == "heading" and not is_draft:
            continue
        text = unit["text"]
        if is_draft and unit.get("head_prefix"):
            text = str(unit["head_prefix"]).strip() + "\n\n" + text
        loc = {"json_path": unit["path"]}
        if "file_char" in unit:
            loc["char"] = unit["file_char"]
        kept = text[:60000] if is_draft else text[:1500]
        cid = nid()
        unit_cards[ui] = cid
        cards.append({
            "id": cid, "kind": kind, "raw": kept, "text": kept,
            "value": None, "unit": None, "uncertainty": None,
            "context": pd_io.norm_space(text)[:240], "source": unit["path"],
            "locator": loc, "ref_key": None, "fields": None,
        })
        row_prefix = ""
        if kind == "row" and unit.get("row"):
            first_key = next(iter(unit["row"].items()))
            row_prefix = "row:%s=%s" % (first_key[0], first_key[1])
        for num in extract_numbers(text):
            window = num["window"]
            if row_prefix and window:
                window = row_prefix + "|" + window
            cards.append({
                "id": nid(), "kind": num["kind"], "raw": num["raw"], "text": num["context"],
                "value": num["value"], "unit": num["unit"], "uncertainty": num["uncertainty"],
                "context": num["context"], "window": window,
                "window_pre": num.get("window_pre") or [],
                "window_post": num.get("window_post") or [],
                "source": unit["path"],
                "locator": {"json_path": unit["path"], "char": [num["start"], num["end"]]},
                "ref_key": None, "fields": None,
            })
    for ref in refs:
        cards.append({
            "id": nid(), "kind": "reference", "raw": ref["raw"], "text": ref["raw"],
            "value": None, "unit": None, "uncertainty": None,
            "context": ref["raw"][:240], "source": ref["source"],
            "locator": {"json_path": ref["source"]}, "ref_key": ref["ref_key"],
            "fields": ref["fields"], "missing_fields": ref["missing"],
        })
    conflicts = find_conflicts(cards)
    payload = {
        "generated_by": "writing-draft/paperdraft",
        "case_id": pd_io.find_case_id(case),
        "cards": cards,
        "summary": summarize(cards, conflicts, warnings),
    }
    if draft_pick:
        payload["existing_draft"] = {
            "source": draft_pick["source"],
            "card_ids": [unit_cards[i] for i in draft_pick["units"] if i in unit_cards],
            "chars": len(draft_pick["text"]),
        }
    return payload
