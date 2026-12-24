"""Verification checks for evidence-mapped scientific drafts."""
from __future__ import annotations
import re
from bisect import bisect_left, bisect_right
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_HALF_EVEN, ROUND_DOWN
from functools import lru_cache
import pd_io
import pd_extract

IGNORE_ABBR = {
    "DOI", "URL", "HTTP", "HTTPS", "PDF", "JSON", "UTF", "DNA", "RNA", "PCR", "ANOVA",
    "SD", "SE", "CI", "IQR", "HPLC", "GC", "MS", "NMR", "XRD", "SEM", "TEM", "UV", "IR",
    "USA", "UK", "EU", "SI", "ID", "IDS", "AI", "ML", "LLM", "OK", "NOTE", "TODO", "GAP",
    "CSV", "TSV", "MD", "HTML", "XML", "API", "BMI", "PLOS", "IEEE", "ACM", "SPSS",
    "RNA", "CDNA", "MRNA", "ATP", "ADP", "NAD", "PH", "EC", "OC", "TN", "TP", "DOC",
    "LOD", "LOQ", "FTIR", "XPS", "BET", "TGA", "DSC", "ICP", "EDX", "EDS", "CFU", "OD",
    "MIC", "GLM", "LMM", "PCA", "PLS", "RMSE", "MAE", "COD", "BOD", "TSS", "VSS", "HRT",
    "OLR", "CH4", "CO2", "N2O", "NH3", "NH4", "NO3", "PO4", "DOC", "DON", "DIN", "SOM",
    "SOC", "TOC", "OR", "HR", "RR", "AIC", "BIC", "R2", "SSE", "MSE", "EF", "DM",
    "THE", "AND", "FOR", "WITH", "NOT", "BUT", "ALL", "ANY", "ONE", "TWO", "NEW", "USE",
    "VIA", "PER", "SEE", "FIG", "TAB", "EQ", "VS", "CA", "ET", "AL", "US", "WE",
}


def finding(code, severity, detail, **extra):
    out = {"code": code, "severity": severity, "detail": detail}
    out.update(extra)
    return out


@lru_cache(maxsize=131072)
def _clean_cached(text):
    return pd_io.clean_number_text(text)


@lru_cache(maxsize=131072)
def _dec_text(text):
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _dec(value):
    return _dec_text(_clean_cached(str(value)))


def _precision_quantum(text):
    places = len(text.split(".")[1]) if "." in text else 0
    return Decimal(1).scaleb(-places) if places else None


def values_match(draft_value, card_value):
    text = _clean_cached(str(draft_value))
    a = _dec_text(text)
    b = _dec_text(_clean_cached(str(card_value)))
    if a is None or b is None:
        return False
    if a == b:
        return True
    quantum = _precision_quantum(text)
    if quantum is None:
        return False
    for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN, ROUND_DOWN):
        try:
            if b.quantize(quantum, rounding=mode) == a:
                return True
        except (InvalidOperation, ValueError):
            pass
    return False


def index_cards(cards_obj):
    cards = cards_obj.get("cards", [])
    return {
        "all": cards,
        "by_id": {c["id"]: c for c in cards},
        "refs": {c["ref_key"]: c for c in cards if c.get("kind") == "reference"},
        "nums": [c for c in cards if c.get("kind") in ("number", "stat") and c.get("value") is not None],
    }


def _num_index(idx):
    cache = idx.get("_num_index")
    if isinstance(cache, dict):
        return cache
    nums = idx.get("nums") or []
    exact, pairs = {}, []
    for pos, card in enumerate(nums):
        dec = _dec(card.get("value"))
        if dec is None or not dec.is_finite():
            continue
        exact.setdefault(dec, []).append(pos)
        pairs.append((dec, pos))
    pairs.sort(key=lambda item: (item[0], item[1]))
    cache = {"exact": exact, "vals": [p[0] for p in pairs], "pos": [p[1] for p in pairs]}
    idx["_num_index"] = cache
    return cache


def _matching_positions(value, idx):
    cache = _num_index(idx)
    text = _clean_cached(str(value))
    a = _dec_text(text)
    if a is None or not a.is_finite():
        return []
    found = set(cache["exact"].get(a, ()))
    quantum = _precision_quantum(text)
    if quantum is not None:
        try:
            lo = bisect_left(cache["vals"], a - quantum)
            hi = bisect_right(cache["vals"], a + quantum)
        except (InvalidOperation, ValueError):
            lo, hi = 0, 0
        nums = idx["nums"]
        for pos in cache["pos"][lo:hi]:
            if pos not in found and values_match(value, nums[pos]["value"]):
                found.add(pos)
    return sorted(found)


def find_number_matches(value, unit, idx):
    nums = idx["nums"]
    hits = [nums[i] for i in _matching_positions(value, idx)]
    if not hits:
        return [], []
    u = pd_extract.norm_unit(unit)
    if u:
        compat = [c for c in hits if pd_extract.norm_unit(c.get("unit")) == u]
        if compat:
            return compat, []
        unitted = [c for c in hits if pd_extract.norm_unit(c.get("unit"))]
        if unitted:
            return hits, unitted
        return hits, []
    return hits, []


MASK_PATTERNS = [
    r"10\.\d{4,9}/[^\s]+",
    r"https?://\S+",
    r"`[^`]*`",
    r"\[(?:GAP)\s*:[^\]]*\]",
    r"\[\d+(?:\s*[,;–-]\s*\d+)*\]",
    r"\b(?:Supplementary\s+)?(?:Extended\s+Data\s+)?(?:Figure|Fig\.?|Table|Note|Eq\.?)\s*S?\d+[A-Za-z]?",
    r"(?:补充表|补充图|图|表)\s*S?\d+[A-Za-z]?",
    r"\([A-Z][^()]{0,80}?(?:19|20)\d{2}[a-z]?[^()]{0,20}\)",
    r"\([^().\n]{0,80}?(?:19|20)\d{2}[a-z]?"
    r"(?:\s*[;,][^().\n]{0,80}?(?:19|20)\d{2}[a-z]?)*\)",
    r"\b[A-Z][A-Za-z'-]+(?:\s+et\s+al\.)?\s*\((?:19|20)\d{2}[a-z]?\)",
]


def mask_excluded(text, cite_style="numeric"):
    chars = list(text)
    for pat in MASK_PATTERNS:
        for m in re.finditer(pat, text):
            for i in range(m.start(), m.end()):
                if chars[i] != "\n":
                    chars[i] = " "
    return "".join(chars)


def scan_text_numbers(text, idx, where, cite_style="numeric"):
    masked = mask_excluded(text, cite_style)
    findings, tokens = [], []
    for tok in pd_extract.extract_numbers(masked):
        hits, mism = find_number_matches(tok["value"], tok["unit"], idx)
        if not hits:
            findings.append(finding(
                "UNSOURCED_NUMBER", "high",
                "number %r has no matching evidence card" % tok["raw"],
                where=where, snippet=tok["context"][:160]))
        elif mism:
            findings.append(finding(
                "UNIT_MISMATCH", "medium",
                "%r matches %s value %s but units differ (%r vs %r)" % (
                    tok["raw"], mism[0]["id"], mism[0]["value"],
                    tok.get("unit") or "", mism[0].get("unit") or ""),
                where=where, snippet=tok["context"][:140],
                card_ids=[c["id"] for c in mism[:3]]))
        tokens.append({"raw": tok["raw"], "value": tok["value"], "unit": tok.get("unit") or "",
                       "where": where, "matched": [h["id"] for h in hits],
                       "context": tok["context"][:160]})
    return findings, tokens


def check_sections(sections, required):
    covered = []
    headings = []
    for sec in sections:
        headings.append(str(sec.get("heading") or "").lower())
        for key in sec.get("canonical") or []:
            if key not in covered:
                covered.append(key)
    missing = []
    for req in required:
        if req in covered:
            continue
        if req not in pd_io.CANONICAL_ORDER and any(req in h for h in headings):
            covered.append(req)
            continue
        missing.append(req)
    findings = [finding("SECTION_MISSING", "high", "required section %r not found" % r, section=r)
                for r in missing]
    return findings, covered, missing


def check_manuscript_numbers(sections, idx, cite_style="numeric"):
    findings, tokens = [], []
    for sec in sections:
        if "references" in (sec.get("canonical") or []):
            continue
        found, toks = scan_text_numbers(sec.get("text") or "", idx, sec.get("heading") or "", cite_style)
        findings += found
        tokens += toks
    return findings, tokens


def check_abstract_body(sections, cite_style="numeric"):
    abstract = next((s.get("text") or "" for s in sections if "abstract" in (s.get("canonical") or [])), None)
    if abstract is None:
        return []
    body = "\n".join(s.get("text") or "" for s in sections
                     if any(k in (s.get("canonical") or [])
                            for k in ("methods", "results", "discussion", "conclusion")))
    if not body.strip():
        return []
    abs_toks = pd_extract.extract_numbers(mask_excluded(abstract, cite_style))
    body_toks = pd_extract.extract_numbers(mask_excluded(body, cite_style))
    body_vals = [t["value"] for t in body_toks]
    findings = []
    for tok in abs_toks:
        ok = any(values_match(tok["value"], bv) or values_match(bv, tok["value"]) for bv in body_vals)
        if not ok:
            findings.append(finding(
                "ABSTRACT_NUMBER_UNSUPPORTED", "medium",
                "abstract number %r has no matching value in Methods/Results/Discussion" % tok["raw"],
                snippet=tok["context"][:140]))
    return findings


N_EQ_RE = re.compile(r"(?<![A-Za-z])[Nn]\s*=\s*(\d+)")


def check_sample_sizes(sections):
    hits = []
    for sec in sections:
        if "references" in (sec.get("canonical") or []):
            continue
        text = sec.get("text") or ""
        for m in N_EQ_RE.finditer(text):
            hits.append({"value": m.group(1), "section": sec.get("heading") or "",
                         "snippet": pd_io.norm_space(text[max(0, m.start() - 60):m.end() + 30])})
    values = sorted({h["value"] for h in hits}, key=lambda x: int(x))
    if len(values) > 1:
        return [finding("SAMPLE_SIZE_VARIANTS", "medium",
                        "manuscript reports several sample sizes: " + ", ".join("n=" + v for v in values),
                        variants=hits[:12])]
    return []


DEF_ABBR_RE = re.compile(r"([A-Za-z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){0,6})\s*\(([A-Z][A-Z0-9]{1,7})\)")
USE_ABBR_RE = re.compile(r"\b([A-Z]{2,6})\b")


def check_abbreviations(sections, ignore=None):
    ign = set(IGNORE_ABBR) | set(ignore or [])
    text = "\n".join((s.get("text") or "") for s in sections)
    def_pos = {}
    for m in DEF_ABBR_RE.finditer(text):
        def_pos.setdefault(m.group(2), m.start())
    defined = set(def_pos) | ign
    used, before = {}, {}
    for m in USE_ABBR_RE.finditer(text):
        abbr = m.group(1)
        if not abbr.isalpha():
            continue
        if abbr in def_pos and m.start() < def_pos[abbr] and abbr not in before:
            before[abbr] = pd_io.norm_space(text[max(0, m.start() - 40):m.end() + 20])
        if abbr not in defined and abbr not in used:
            used[abbr] = pd_io.norm_space(text[max(0, m.start() - 40):m.end() + 20])
    findings = [finding("ABBR_UNDEFINED", "low", "abbreviation %r is used but never defined" % a,
                        snippet=sn[:120]) for a, sn in list(used.items())[:20]]
    findings += [finding("ABBR_USED_BEFORE_DEFINITION", "low",
                         "abbreviation %r is used before its definition" % a, snippet=sn[:120])
                 for a, sn in list(before.items())[:20]]
    return findings


def check_references(sections, idx, cited_keys=None, cite_style="numeric"):
    findings = []
    refs = idx["refs"]
    text = "\n".join((s.get("text") or "") for s in sections
                     if "references" not in (s.get("canonical") or []))
    cited = list(dict.fromkeys(cited_keys or []))
    for key, card in refs.items():
        fields = card.get("fields") or {}
        missing = [f for f in ("authors", "year", "title", "journal", "doi") if not fields.get(f)]
        if missing:
            findings.append(finding("REFERENCE_FIELD_MISSING", "low",
                                    "reference %s lacks fields: %s" % (key, ", ".join(missing)),
                                    ref_key=key, missing=missing))
    if refs and cited_keys is not None:
        for key in refs:
            if key not in cited:
                findings.append(finding("REFERENCE_UNCITED", "low",
                                        "reference %s is never cited by any claim" % key, ref_key=key))
    if cite_style == "numeric" and refs:
        total = len(refs)
        for m in re.finditer(r"\[(\d+(?:\s*[,–-]\s*\d+)*)\]", text):
            nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
            bad = [x for x in nums if x < 1 or x > total]
            if bad:
                findings.append(finding("CITATION_INDEX_OUT_OF_RANGE", "high",
                                        "citation [%s] exceeds %d reference entries" % (m.group(1), total),
                                        snippet=m.group(0)))
    if refs:
        known = set()
        for key, card in refs.items():
            fields = card.get("fields") or {}
            authors = fields.get("authors") or ""
            first = re.split(r"[;,]", authors)[0].strip() if authors else ""
            surname = first.split()[0].lower() if first else ""
            year = str(fields.get("year") or "")[:4]
            if surname:
                known.add((surname, year))
        patterns = [
            re.compile(r"\(([A-Z][A-Za-z'-]+)(?:\s+et\s+al\.)?[^()]{0,30}?\b((?:19|20)\d{2})[a-z]?\)"),
            re.compile(r"\b([A-Z][A-Za-z'-]+)\s+et\s+al\.\s*\(((?:19|20)\d{2})[a-z]?\)"),
        ]
        seen = set()
        for rx in patterns:
            for m in rx.finditer(text):
                if (m.group(1).lower(), m.group(2)) not in known and m.group(0) not in seen:
                    seen.add(m.group(0))
                    findings.append(finding("CITATION_TEXT_UNMATCHED", "low",
                                            "in-text citation %r matches no reference entry" % m.group(0),
                                            snippet=m.group(0)))
    return findings


def normalize_claims(claims):
    out = []
    for cl in claims or []:
        if not isinstance(cl, dict):
            continue
        out.append({
            "section": cl.get("section") or "",
            "claim": str(cl.get("claim") or cl.get("text") or ""),
            "evidence": list(cl.get("evidence") or []),
            "citations": list(cl.get("citations") or []),
        })
    return out


def check_claims(claims, idx, cite_style="numeric"):
    findings, mismatch, unmarked = [], [], []
    for cl in claims:
        ev = cl.get("evidence") or []
        cites = cl.get("citations") or []
        for eid in ev:
            if eid not in idx["by_id"]:
                findings.append(finding("EVIDENCE_UNRESOLVED", "high",
                                        "evidence marker %s not found in cards" % eid,
                                        section=cl.get("section"), snippet=cl.get("claim", "")[:120]))
        for key in cites:
            if key not in idx["refs"]:
                findings.append(finding("CITATION_UNRESOLVED", "high",
                                        "citation key @%s not found in reference cards" % key,
                                        section=cl.get("section"), snippet=cl.get("claim", "")[:120]))
        masked = mask_excluded(cl.get("claim", ""), cite_style)
        toks = pd_extract.extract_numbers(masked)
        if not toks:
            continue
        if ev:
            num_pool = []
            for eid in ev:
                card = idx["by_id"].get(eid)
                if not card:
                    continue
                if card.get("value") is not None:
                    num_pool.append(str(card["value"]))
                if isinstance(card.get("row"), dict):
                    for v in card["row"].values():
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            num_pool.append(str(v))
                if card.get("kind") == "row":
                    for m in re.finditer(r"[=:]\s*(-?\d+(?:\.\d+)?)", card.get("raw") or ""):
                        num_pool.append(m.group(1))
                if card.get("kind") not in ("number", "reference"):
                    for sub in pd_extract.extract_numbers(card.get("raw") or ""):
                        num_pool.append(sub["value"])
            bad = [tok["raw"] for tok in toks
                   if not any(values_match(tok["value"], v) for v in num_pool)]
            if bad:
                mismatch.append({"section": cl.get("section"),
                                 "claim": cl.get("claim", "")[:140], "evidence": ev,
                                 "uncovered": bad[:8]})
        else:
            unmarked.append({"section": cl.get("section"), "claim": cl.get("claim", "")[:140]})
    for item in mismatch[:12]:
        findings.append(finding("CLAIM_EVIDENCE_MISMATCH", "medium",
                                "sentence reports numbers not covered by its evidence markers", **item))
    if unmarked:
        findings.append(finding("CLAIM_UNMARKED", "low",
                                "%d sentences with numbers carry no evidence marker" % len(unmarked),
                                examples=unmarked[:8]))
    return findings


def check_material_conflicts(cards_obj):
    conflicts = (cards_obj.get("summary") or {}).get("material_conflicts") or []
    return [finding("MATERIAL_CONFLICT", "medium",
                    "materials disagree on the same context: values %s" % ", ".join(c["values"]),
                    cards=c.get("cards"), window=c.get("window", ""), details=c.get("details"))
            for c in conflicts]


def traceability_stats(claims):
    total = len(claims)
    with_ev = sum(1 for c in claims if c.get("evidence"))
    with_cit = sum(1 for c in claims if c.get("citations"))
    factual = [c for c in claims if c.get("evidence") or c.get("citations")
               or pd_extract.extract_numbers(mask_excluded(c.get("claim", "")))]
    traced = [c for c in factual if c.get("evidence") or c.get("citations")]
    return {
        "sentences": total,
        "with_evidence": with_ev,
        "with_citation": with_cit,
        "factual_sentences": len(factual),
        "factual_traced": len(traced),
        "ratio": round(len(traced) / len(factual), 3) if factual else 1.0,
    }


def summarize(findings, gaps=None, traceability=None):
    by_sev = {"high": 0, "medium": 0, "low": 0, "info": 0}
    by_code = {}
    for f in findings:
        sev = f.get("severity", "info")
        by_sev[sev] = by_sev.get(sev, 0) + 1
        by_code[f["code"]] = by_code.get(f["code"], 0) + 1
    suggestion = "complete"
    if by_sev["high"] > 0:
        suggestion = "partial"
    elif by_sev["medium"] > 0 or (gaps or []):
        suggestion = "partial"
    out = {"counts_by_severity": by_sev, "counts_by_code": by_code,
           "status_suggestion": suggestion, "findings_total": len(findings)}
    if traceability is not None:
        out["traceability"] = traceability
    return out


STOP_SUPPORT = {"with", "from", "that", "this", "were", "have", "been", "into", "under", "over",
                "between", "among", "their", "these", "those", "which", "while", "using", "used",
                "show", "shows", "shown", "than", "then", "also", "more", "most", "such", "only",
                "both", "each", "after", "before", "during", "study", "results", "result", "method",
                "methods", "model", "models", "data", "value", "values", "effect", "effects",
                "analysis", "based", "however", "therefore", "whereas", "about", "compared",
                "significant", "significantly", "reported", "observed", "found", "higher", "lower"}

CAPTION_DEF_RE = re.compile(
    r"(?im)^\s*(?:[-*+]\s+)?(?:\*\*)?(Figure|Fig\.?|Table|图|表)\s*(S?\d+)\b(?:\*\*)?\s*"
    r"[.:：—–-]\s*(?:\*\*)?\s*\S")
CAPTION_REF_RE = re.compile(r"(?i)(Figure|Fig\.?|Table)\s*(S?\d+)\b|(图|表)\s*(S?\d+)")


def list_captions(sections):
    defs, refs = [], []
    for sec in sections:
        if "references" in (sec.get("canonical") or []):
            continue
        heading = sec.get("heading") or ""
        text = sec.get("text") or ""
        spans = []
        for m in CAPTION_DEF_RE.finditer(text):
            kind = "figure" if m.group(1).lower().startswith(("fig", "图")) else "table"
            num = m.group(2).lstrip("S")
            defs.append({"kind": kind, "number": num, "label": "%s %s" % (m.group(1), m.group(2)),
                         "section": heading})
            spans.append((m.start(1), m.end(2)))
        for m in CAPTION_REF_RE.finditer(text):
            if any(a <= m.start() < b for a, b in spans):
                continue
            label = m.group(1) or m.group(3) or ""
            kind = "figure" if label.lower().startswith(("fig", "图")) else "table"
            num = (m.group(2) or m.group(4) or "").lstrip("sS")
            refs.append({"kind": kind, "number": num, "section": heading})
    return {"definitions": defs, "references": refs}


def check_captions(sections):
    caps = list_captions(sections)
    findings, seen = [], {}
    for d in caps["definitions"]:
        key = (d["kind"], d["number"])
        if key in seen:
            findings.append(finding("CAPTION_DUPLICATE", "medium",
                                    "caption %s %s is defined more than once" % key,
                                    section=d["section"]))
        else:
            seen[key] = d
    referenced = {(r["kind"], r["number"]) for r in caps["references"]}
    for key, d in seen.items():
        if key not in referenced:
            findings.append(finding("CAPTION_UNCITED", "low",
                                    "caption %s %s is never referenced in the text" % key,
                                    section=d["section"]))
    for kind in ("figure", "table"):
        nums = sorted(int(d["number"]) for d in seen.values()
                      if d["kind"] == kind and str(d["number"]).isdigit())
        if nums:
            missing = [n for n in range(1, max(nums) + 1) if n not in nums]
            if missing:
                findings.append(finding("CAPTION_SEQUENCE_GAP", "low",
                                        "%s captions are not consecutive; missing %s" % (
                                            kind, ", ".join(str(x) for x in missing[:8]))))
    seen_refs = set()
    for r in caps["references"]:
        key = (r["kind"], r["number"])
        if key not in seen and key not in seen_refs:
            seen_refs.add(key)
            findings.append(finding("CAPTION_UNDEFINED", "medium",
                                    "%s %s is referenced but no caption defines it" % key,
                                    section=r["section"]))
    return findings


def check_heading_structure(sections):
    findings, seen, order = [], {}, []
    for sec in sections:
        heading = sec.get("heading") or ""
        if heading == "(preamble)":
            continue
        if not (sec.get("text") or "").strip():
            findings.append(finding("EMPTY_SECTION", "medium",
                                    "section %r has no text" % heading, section=heading))
        for key in sec.get("canonical") or []:
            if key in seen:
                findings.append(finding("DUPLICATE_SECTION", "low",
                                        "section key %r appears in both %r and %r" % (key, seen[key], heading),
                                        section=heading))
            else:
                seen[key] = heading
                if key in pd_io.CANONICAL_ORDER:
                    order.append((pd_io.CANONICAL_ORDER.index(key), heading))
    for (ia, ha), (ib, hb) in zip(order, order[1:]):
        if ib < ia:
            findings.append(finding("SECTION_ORDER", "low",
                                    "section %r is placed after %r although the conventional order is earlier"
                                    % (hb, ha)))
            break
    return findings


def check_duplicate_references(idx):
    findings, seen = [], {}
    for key, card in idx["refs"].items():
        f = card.get("fields") or {}
        doi = re.sub(r"\s+", "", str(f.get("doi") or "")).lower()
        title = re.sub(r"[^a-z0-9]+", "", str(f.get("title") or "").lower())
        sig = ("doi", doi) if doi else (("title", title, str(f.get("year") or "")) if len(title) >= 12 else None)
        if not sig:
            continue
        if sig in seen:
            findings.append(finding("DUPLICATE_REFERENCE", "medium",
                                    "references %s and %s look like the same entry" % (seen[sig], key),
                                    ref_key=key))
        else:
            seen[sig] = key
    return findings


def _support_tokens(text):
    toks = set()
    for word in re.findall(r"[A-Za-z][A-Za-z-]{3,}", str(text or "").lower()):
        for part in word.split("-"):
            if len(part) >= 4 and part not in STOP_SUPPORT:
                toks.add(part[:6])
    return toks


def check_citation_support(claims, idx):
    findings = []
    refs = idx["refs"]
    for cl in claims:
        cites = cl.get("citations") or []
        if not cites:
            continue
        ctoks = _support_tokens(cl.get("claim", ""))
        if not ctoks:
            continue
        for key in cites:
            card = refs.get(key)
            if not card:
                continue
            f = card.get("fields") or {}
            rtoks = _support_tokens(" ".join([str(f.get("title") or ""), str(f.get("journal") or ""),
                                              str(f.get("authors") or ""), key]))
            if rtoks and not (ctoks & rtoks):
                findings.append(finding("CITATION_WEAK_MATCH", "low",
                                        "citation @%s shares no keywords with its sentence (heuristic check)"
                                        % key, section=cl.get("section"),
                                        snippet=cl.get("claim", "")[:140], ref_key=key))
    return findings[:20]


def _term_count(body, term):
    if not term:
        return 0
    if re.search(r"[\u4e00-\u9fff]", term):
        return body.count(term)
    return len(re.findall(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", body, re.I))


def check_terminology(sections, terms=None):
    if not terms:
        return []
    pairs = []
    if isinstance(terms, dict):
        for pref, variants in terms.items():
            if isinstance(variants, str):
                variants = [variants]
            pairs.append((str(pref), [str(v) for v in (variants or [])]))
    elif isinstance(terms, list):
        for item in terms:
            if isinstance(item, dict):
                pref = item.get("preferred") or item.get("term")
                variants = item.get("variants") or item.get("avoid") or []
                if pref:
                    pairs.append((str(pref), [str(v) for v in (
                        variants if isinstance(variants, list) else [variants])]))
    body = "\n".join(s.get("text") or "" for s in sections
                     if "references" not in (s.get("canonical") or []))
    findings = []
    for pref, variants in pairs:
        pref_count = _term_count(body, pref)
        for var in variants:
            if var == pref:
                continue
            vcount = _term_count(body, var)
            if vcount:
                findings.append(finding("TERM_INCONSISTENT", "low",
                                        "term variant %r used %d time(s); preferred term %r used %d time(s)"
                                        % (var, vcount, pref, pref_count),
                                        preferred=pref, variant=var))
    return findings


def check_word_limits(sections, limits=None):
    if not limits:
        return []
    findings = []
    abs_limit = limits.get("abstract_word_limit")
    abs_min = limits.get("abstract_word_min")
    abstract = next((s.get("text") or "" for s in sections if "abstract" in (s.get("canonical") or [])), None)
    if abstract is not None:
        n_abs = pd_io.count_words(abstract)
        try:
            if abs_limit and n_abs > int(abs_limit):
                findings.append(finding("WORD_LIMIT_EXCEEDED", "medium",
                                        "abstract has %d words; limit is %s" % (n_abs, abs_limit),
                                        scope="abstract"))
            if abs_min and n_abs < int(abs_min):
                findings.append(finding("WORD_LIMIT_BELOW", "low",
                                        "abstract has %d words; minimum is %s" % (n_abs, abs_min),
                                        scope="abstract"))
        except (TypeError, ValueError):
            pass
    body_text = "\n".join(s.get("text") or "" for s in sections
                          if "references" not in (s.get("canonical") or []))
    total = pd_io.count_words(body_text)
    try:
        if limits.get("max_words") and total > int(limits["max_words"]):
            findings.append(finding("WORD_LIMIT_EXCEEDED", "medium",
                                    "manuscript has %d words; limit is %s" % (total, limits["max_words"]),
                                    scope="total"))
        if limits.get("min_words") and total < int(limits["min_words"]):
            findings.append(finding("WORD_LIMIT_BELOW", "low",
                                    "manuscript has %d words; minimum is %s" % (total, limits["min_words"]),
                                    scope="total"))
    except (TypeError, ValueError):
        pass
    return findings


def run_all(cards_obj, sections, claims, required, cite_style="numeric",
            cited_keys=None, ignore_abbr=None, gaps=None, terms=None, limits=None, flags=None):
    idx = index_cards(cards_obj)
    claims = normalize_claims(claims)
    flags = flags or {}
    findings = []
    f_sec, covered, missing = check_sections(sections, required or [])
    findings += f_sec
    findings += check_heading_structure(sections)
    findings += check_captions(sections)
    findings += check_word_limits(sections, limits)
    f_num, tokens = check_manuscript_numbers(sections, idx, cite_style)
    findings += f_num
    findings += check_abstract_body(sections, cite_style)
    findings += check_sample_sizes(sections)
    findings += check_abbreviations(sections, ignore_abbr)
    findings += check_references(sections, idx, cited_keys, cite_style)
    findings += check_duplicate_references(idx)
    findings += check_claims(claims, idx, cite_style)
    if not flags.get("ignore_citation_support"):
        findings += check_citation_support(claims, idx)
    findings += check_terminology(sections, terms)
    findings += check_material_conflicts(cards_obj)
    trace = traceability_stats(claims)
    summary = summarize(findings, gaps=gaps, traceability=trace)
    return {
        "summary": summary,
        "findings": findings,
        "tokens": tokens,
        "required_sections": list(required or []),
        "covered_sections": covered,
        "missing_sections": missing,
        "traceability": trace,
    }
