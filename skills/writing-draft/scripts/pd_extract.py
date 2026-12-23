"""Evidence card extraction from arbitrary case.json and text materials."""
from __future__ import annotations
import csv
import io
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path
import pd_io

UNIT_LIST = [
    "mg/kg", "mg/L", "µg/L", "μg/L", "g/L", "g/kg", "mg/g", "m2/g", "m²/g", "cm-1", "cm−1",
    "mmol/L", "µmol/L", "μmol/L", "mol/L", "mM", "µM", "μM", "nM", "kPa", "MPa", "GPa", "Pa",
    "kDa", "Da", "ppm", "ppb", "vol%", "wt%", "rpm", "a.u.", "fold", "folds", "copies",
    "seeds", "plants", "cells", "pots", "patients", "participants", "samples", "replicates",
    "blocks", "plots", "°C", "℃", "%", "mg", "µg", "μg", "ng", "kg", "mL", "µL", "μL", "km",
    "cm", "mm", "µm", "μm", "nm", "ms", "min", "hr", "wk", "weeks", "week", "months",
    "month", "years", "year", "kW", "mW", "kV", "mV", "mA", "kHz", "MHz", "GHz", "Hz",
    "bp", "kb", "g", "L", "K", "M", "m", "s", "d", "h", "W", "V", "A", "x",
]
_UNITS = sorted({u for u in UNIT_LIST} | {u.lower() for u in UNIT_LIST if len(u) > 1},
                key=len, reverse=True)
UNIT_RE = re.compile(r"\s?(" + "|".join(re.escape(u) for u in _UNITS) + r")(?![A-Za-z0-9])")

NUM_RE = re.compile(r"(?<![\w.])([+\-−–]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)")
P_RE = re.compile(r"(?<![A-Za-z])[Pp]\s*(?:<=|>=|≤|≥|<|>|=|≈|~)\s*(\d*\.?\d+)")
N_RE = re.compile(r"(?<![A-Za-z])[Nn]\s*=\s*(\d+)")
SD_RE = re.compile(r"(?<![\w.])([+\-−–]?\d+(?:\.\d+)?)\s*(±|\+/-)\s*(\d+(?:\.\d+)?)")
FOLD_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)[\s-]*(?:fold|folds)\b")
CIT_BRACKET_RE = re.compile(r"\[\s*\d+(?:\s*[,;–-]\s*\d+)*\s*\]")
SENT_RE = re.compile(r"(?:[.!?]+(?=\s|$)|[。！？]+)\s*")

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
    "year": "year", "date": "year", "published": "year", "publication_year": "year",
    "title": "title",
    "journal": "journal", "venue": "journal", "container": "journal",
    "journal_name": "journal", "publication": "journal",
    "doi": "doi", "volume": "volume", "vol": "volume", "issue": "issue",
    "number": "issue", "pages": "pages", "page": "pages", "url": "url", "link": "url",
}


def canon_decimal(value):
    text = pd_io.clean_number_text(value)
    if text.startswith("."):
        text = "0" + text
    elif text.startswith("-."):
        text = "-0" + text[1:]
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        return None
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None
    out = format(dec, "f")
    if "." in out:
        out = out.rstrip("0").rstrip(".")
    if out in ("-0", "+0", ""):
        out = "0"
    return out


def norm_unit(unit):
    if not unit:
        return ""
    s = str(unit).strip().replace("µ", "μ").replace("℃", "°C")
    return s.lower().replace(" ", "")


def split_sentences(text):
    spans, start = [], 0
    for m in SENT_RE.finditer(text):
        if m.end() > start and text[start:m.end()].strip():
            spans.append((start, m.end()))
        start = max(start, m.end())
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


def extract_numbers(text):
    spans = split_sentences(text)
    found, covered = [], []

    def overlaps(s, e):
        return any(not (e <= a or s >= b) for a, b in covered)

    def unit_after(pos):
        m = UNIT_RE.match(text, pos)
        return m.group(1) if m else ""

    def add(kind, m, value, unit, uncertainty, end_pos):
        if value is None:
            return
        s, e = m.start(), end_pos
        covered.append((m.start(), m.end()))
        ctx = context_at(text, s, e, spans)
        sent_start = 0
        for a, b in spans:
            if a <= s < b:
                sent_start = a
                break
        found.append({
            "kind": kind, "raw": pd_io.norm_space(text[s:e]), "value": value,
            "unit": unit or "", "uncertainty": uncertainty, "start": s, "end": e,
            "context": ctx, "window": window_key(text, sent_start, s, unit),
        })

    for m in P_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        add("stat", m, canon_decimal(m.group(1)), "p", None, m.end())
    for m in SD_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        unit = unit_after(m.end()) or unit_after(m.end(1))
        add("stat", m, canon_decimal(m.group(1)), unit, m.group(3), m.end())
    for m in N_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        add("stat", m, canon_decimal(m.group(1)), "n", None, m.end())
    for m in FOLD_RE.finditer(text):
        if overlaps(m.start(), m.end()):
            continue
        add("stat", m, canon_decimal(m.group(1)), "fold", None, m.end())

    for m in NUM_RE.finditer(text):
        s, e = m.span()
        if overlaps(s, e):
            continue
        if any(b.start() <= s < b.end() for b in CIT_BRACKET_RE.finditer(text)):
            continue
        value = canon_decimal(m.group(1))
        if value is None:
            continue
        um = UNIT_RE.match(text, e)
        unit = um.group(1) if um else ""
        end_pos = um.end() if um else e
        digits = re.sub(r"\D", "", m.group(1).split(".")[0])
        has_dec = "." in m.group(1)
        if not (unit or has_dec or len(digits) >= 3):
            continue
        if not unit and s > 0 and text[s - 1] in "%°":
            continue
        add("number", m, value, unit, None, end_pos)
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
    fields = {}
    m = re.search(r"10\.\d{4,9}/[^\s\"'<>]+", text)
    if m:
        fields["doi"] = m.group(0).rstrip(".,;)")
    m = re.search(r"\b(?:19|20)\d{2}\b", text)
    if m:
        fields["year"] = m.group(0)
        prefix = text[:m.start()].strip(" .(),;")
        if prefix and len(prefix) <= 160 and not re.search(r"\d", prefix):
            fields["authors"] = prefix
    m = re.search(r"\)\.?\s+([^.]{12,})\.", text) or re.search(r"\b(?:19|20)\d{2}\b[.\s]+([^.]{12,})\.", text)
    if m:
        fields["title"] = m.group(1).strip()
    if not fields.get("title"):
        parts = [p.strip() for p in re.split(r"\.\s+", text) if len(p.strip()) > 12]
        if parts:
            fields["title"] = parts[0]
    if fields.get("title") and fields["title"] in text:
        rest = text.split(fields["title"], 1)[1].lstrip(". ").strip()
        jm = re.match(r"([A-Z][^,.;]{3,80})", rest)
        if jm:
            fields["journal"] = jm.group(1).strip()
    if not fields.get("authors"):
        head = text.split(".")[0].strip()
        if head and not re.search(r"\d", head):
            fields["authors"] = head
    return fields


def _collect_refs(items, path, refs):
    for i, item in enumerate(items):
        src = f"{path}[{i}]"
        fields = {}
        if isinstance(item, str):
            raw = item.strip()
            fields = parse_ref_string(raw)
        elif isinstance(item, dict):
            raw = "; ".join(f"{k}: {_fmt_scalar(v)}" for k, v in item.items() if _is_scalar(v))
            for k, v in item.items():
                kl = str(k).lower()
                if kl in ("key", "citekey", "cite_key", "label"):
                    if _is_scalar(v) and str(v).strip():
                        fields["key"] = str(v).strip()
                    continue
                alias = REF_ALIASES.get(kl)
                if alias and _is_scalar(v) and v is not None and str(v).strip():
                    val = str(v).strip()
                    if alias == "year":
                        ym = re.search(r"(?:19|20)\d{2}", val)
                        val = ym.group(0) if ym else val
                    fields[alias] = val
        else:
            continue
        ref_key = fields.pop("key", None) or f"R{len(refs) + 1}"
        missing = [f for f in ("authors", "year", "title", "journal", "doi") if not fields.get(f)]
        refs.append({"ref_key": str(ref_key), "fields": fields, "missing": missing,
                     "source": src, "raw": raw[:400]})


def _walk_tree(node, units, refs, prefix="$", hint="", root=False):
    if isinstance(node, dict):
        for key, val in node.items():
            ks = str(key)
            if root and ks.lower() in ROOT_SKIP:
                continue
            if not root and ks.lower() in INNER_SKIP:
                continue
            child_hint = _hint(ks, hint)
            if REF_KEY_RE.match(ks) and isinstance(val, list) and val:
                _collect_refs(val, prefix + "." + ks, refs)
                continue
            _walk_tree(val, units, refs, prefix + "." + ks, child_hint, False)
    elif isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node) and _looks_like_ref_rows(node):
            _collect_refs(node, prefix, refs)
            return
        text_cols = {"note", "notes", "text", "content", "body", "caption", "paragraph",
                     "sentence", "details", "description"}
        if node and all(isinstance(x, dict) for x in node):
            text_rows = sum(1 for row in node if any(
                str(k).lower() in text_cols and isinstance(v, str) and len(v.strip()) >= 25
                for k, v in row.items()))
            if len(node) == 1 and text_rows == 0:
                text_rows = 0
            if text_rows * 2 >= len(node):
                for i, item in enumerate(node):
                    _walk_tree(item, units, refs, f"{prefix}[{i}]", hint, False)
                return
        if node and all(isinstance(x, dict) for x in node) and all(
                sum(1 for v in x.values() if _is_scalar(v)) >= 2 for x in node):
            for i, row in enumerate(node):
                scalars = [(str(k), _fmt_scalar(v)) for k, v in row.items() if _is_scalar(v)]
                row_text = "; ".join(f"{k}={v}" for k, v in scalars)
                units.append({"path": f"{prefix}[{i}]", "hint": "row", "kind": "row",
                              "text": row_text, "row": dict(scalars)})
                for k, v in row.items():
                    if not _is_scalar(v):
                        _walk_tree(v, units, refs, f"{prefix}[{i}].{k}", _hint(k, hint), False)
            return
        for i, item in enumerate(node):
            if isinstance(item, (str, int, float)):
                if isinstance(item, str) and len(item.strip()) >= 8:
                    units.append({"path": f"{prefix}[{i}]", "hint": hint,
                                  "kind": _classify(hint), "text": item.strip()})
            else:
                _walk_tree(item, units, refs, f"{prefix}[{i}]", hint, False)
    elif isinstance(node, str):
        text = node.strip()
        if len(text) >= 8 and not re.fullmatch(
                r"(?i)(?:fig(?:ure)?\.?|table|supp(?:lementary)?)\s*S?\d+[A-Za-z]?|(?:图|表|补充图|补充表)\s*S?\d+",
                text):
            units.append({"path": prefix, "hint": hint, "kind": _classify(hint), "text": text})


def _add_text_file(path, units, refs, label=None):
    suffix = path.suffix.lower()
    name = label or path.name
    text = pd_io.read_text(path)
    if suffix == ".json":
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if data is not None:
            _walk_tree(data, units, refs, prefix="file:" + name + ":$", root=True)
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
                    col = header[j] if j < len(header) and header[j] else f"col{j + 1}"
                    pairs.append(f"{col}={cell.strip()}")
                row_text = "; ".join(pairs)
                units.append({"path": f"file:{name}:row[{i}]", "hint": "row",
                              "kind": "row", "text": row_text, "row": dict(p.split("=", 1) for p in pairs)})
        return
    pos = 0
    for m in re.finditer(r"[^\n]+(?:\n(?!\s*\n)[^\n]+)*", text):
        para = m.group(0).strip()
        if len(para) >= 8:
            units.append({"path": f"file:{name}:para[{pos}]", "hint": "note",
                          "kind": _classify("note"), "text": para,
                          "file_char": [m.start(), m.end()]})
        pos += 1


def collect_materials(case, input_dir=None, extras=()):
    units, refs = [], []
    _walk_tree(case, units, refs, root=True)
    seen = set()
    dirs = []
    if input_dir:
        dirs.append(Path(input_dir))
    for d in dirs:
        if not d.is_dir():
            continue
        for path in sorted(d.iterdir(), key=lambda p: p.name):
            if not path.is_file() or path.name.startswith("."):
                continue
            if path.name.lower() in ("case.json", "task.md", "result.json"):
                continue
            if path.suffix.lower() not in (".md", ".txt", ".tsv", ".csv", ".json", ".markdown"):
                continue
            key = str(path.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            _add_text_file(path, units, refs)
    for extra in extras or []:
        path = Path(extra)
        if not path.is_file():
            continue
        key = str(path.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        _add_text_file(path, units, refs)
    return units, refs


def find_conflicts(cards):
    groups = {}
    for c in cards:
        if c.get("kind") not in ("number", "stat") or not c.get("window") or c.get("value") is None:
            continue
        key = c["window"]
        if len(key.split("|")[0]) < 8:
            continue
        groups.setdefault(key, []).append(c)
    conflicts = []
    for key, group in groups.items():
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


def summarize(cards, conflicts):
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
    }


def build_cards(case, input_dir=None, extras=()):
    units, refs = collect_materials(case, input_dir=input_dir, extras=extras)
    cards, counter = [], [0]

    def nid():
        counter[0] += 1
        return "E%03d" % counter[0]

    for unit in units:
        text = unit["text"]
        kind = unit.get("kind") or "passage"
        loc = {"json_path": unit["path"]}
        if "file_char" in unit:
            loc["char"] = unit["file_char"]
        cards.append({
            "id": nid(), "kind": kind, "raw": text[:1500], "text": text[:1500],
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
    return {
        "generated_by": "writing-draft/paperdraft",
        "case_id": pd_io.find_case_id(case),
        "cards": cards,
        "summary": summarize(cards, conflicts),
    }
