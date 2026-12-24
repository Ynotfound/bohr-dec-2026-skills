"""Reference audit, academic norms, and argument/method consistency rules.

Rules implemented here:
  C01 missing numeric citation target      D01 duplicate reference entries
  D02 uncited reference                    D03 incomplete reference entry
  D04 author-year mismatch                 D05 duplicate reference number
  D06 unresolved author-year citation      D07 reference/source metadata mismatch
  D08 identifier/work mismatch             D09 placeholder identifier
  D10 ambiguous author-year citation       D11 near-duplicate reference entries
  N01-N06 missing declarations
  A01 causal overreach from study design   A03 overgeneralisation
  A05 consensus claim without citation     A07 missing limitations
  M01 missing control group                M02 primary outcome not reported

A02 (conclusion number absent from Results) lives in rc_numbers.py.
All findings are deterministic and carry verbatim quotes wherever the source
text exists; missing-declaration findings use an explicit synthetic locator.
"""
from __future__ import annotations

import re

from rc_io import find_spans, locate_span, _as_list
from rc_text import content_tokens, content_set, strength_features, _TRIAL_EN, _OBSERVATIONAL_EN
from rc_model import make_finding, evidence_item, sha256_text
import rc_citations as rc_cit
from rc_support import _metadata_evidence

VERSION = "1.0.0"

DECLARATIONS = [
    ("N01", "data_availability", "minor", r"\bdata\s+availability\b|\bdata\s+sharing\b|\bavailability\s+of\s+data\b|\bdata\s+(?:are|is|will\s+be)\s+(?:available|deposited|archived|shared)\b|\bdata\s+(?:available|deposited|archived|shared)\s+(?:from|at|in|upon|on)\b|\bdata\s+(?:may|can)\s+be\s+(?:obtained|requested)\b|\u6570\u636e\u53ef\u7528\u6027"),
    ("N02", "code_availability", "info", r"\bcode\s+availability\b|\bsoftware\s+availability\b|\bcode\s+(?:is|are|will\s+be)\s+(?:available|deposited|archived|shared)\b|\bcode\s+(?:available|deposited|archived|shared)\s+(?:from|at|in|upon|on)\b|\bsoftware\s+(?:is|are|will\s+be)\s+(?:available|deposited|publicly\s+available)\b|\bcode\s+(?:may|can)\s+be\s+(?:obtained|requested)\b|\u4ee3\u7801\u53ef\u7528\u6027"),
    ("N03", "conflict", "minor", r"conflict[s]?\s+of\s+interest|\bcompeting\s+interests?\b|declaration\s+of\s+interests?|\u5229\u76ca\u51b2\u7a81"),
    ("N04", "funding", "minor", r"\bfunding\b|\bfinancial\s+support\b|\bfunded\s+by\b|\u8d44\u52a9"),
    ("N05", "author_contributions", "minor", r"author[s']?\s+contributions?|\u4f5c\u8005\u8d21\u732e"),
    ("N06", "ethics", "auto", r"ethics\s+(?:approval|statement|committee)|\binstitutional\s+review\s+board\b|\bIRB\s+approval\b|\binformed\s+consent\b|\u4f26\u7406"),
]
DECL_KINDS = {"data_availability", "code_availability", "conflict", "funding", "author_contributions", "ethics"}
HUMAN_ANIMAL_CUES = re.compile(
    r"\bpatients?|participants?|subjects?|adults?|children|women|men|mice|mouse|rats?|animals?|clinical\s+trial|informed\s+consent\b|"
    r"\u60a3\u8005|\u53d7\u8bd5\u8005|\u5c0f\u9f20|\u5927\u9f20", re.I)
CAUSAL_OVERREACH_DESIGNS = re.compile(
    r"retrospective|observational|cross[- ]sectional|case[- ]control|registry|database\s+study|chart\s+review|"
    r"single[- ](?:arm|group|centre|center)|uncontrolled|\u56de\u987e\u6027|\u89c2\u5bdf\u6027|\u6a2a\u65ad\u9762", re.I)
NO_CONTROL_RE = re.compile(
    r"\bno\s+control\s+(?:group|arm)\b|\bwithout\s+(?:a\s+)?control\b|\bsingle[- ](?:arm|group)\b|\buncontrolled\b|"
    r"\bno\s+(?:comparator|placebo|reference)\s+(?:group|arm)\b|\black(?:ed|s)?\s+(?:a\s+)?control\b|\u65e0\u5bf9\u7167", re.I)
CONTROL_MENTION_RE = re.compile(
    r"\bcontrol\s+(?:group|arm)\b|\bplacebo\b|\bcomparator\b|\brandomi[sz]ed\b|\bsham\b|\buntreated\b|\breference\s+group\b|\u5bf9\u7167\u7ec4", re.I)


def _first_loc_for_doc(segs, doc_name):
    seg = segs.get(doc_name)
    if not seg:
        return None
    if seg["sentences"]:
        s = seg["sentences"][0]
        return s["loc"]
    return None


def _synthetic_loc(doc_name, section_label, char_pos=0, section_kind="body"):
    loc = {
        "doc": doc_name,
        "section": section_label,
        "section_kind": section_kind,
        "paragraph": None,
        "sentence": None,
        "line": None,
        "char_start": char_pos,
        "char_end": char_pos,
        "synthetic": True,
    }
    loc["locator"] = f"{doc_name} \u00a7{section_label} [{char_pos}-{char_pos}]"
    return loc


def _ref_loc_quote(ref, segs, docs):
    loc = ref.get("loc")
    raw = ref.get("raw") or ""
    if loc is None and raw:
        for doc in docs:
            seg = segs.get(doc["name"])
            if not seg:
                continue
            probe = raw[:120]
            spans = find_spans(doc["text"], probe)
            if spans:
                s0, e0, _m = spans[0]
                # extend to the full raw entry when possible
                if doc["text"][s0:s0 + len(raw)] == raw:
                    e0 = s0 + len(raw)
                loc = locate_span(seg, s0, e0, doc_name=doc["name"])
                break
    if loc is None:
        loc = {
            "doc": (docs[0]["name"] if docs else "references"),
            "section": "References", "section_kind": "references",
            "paragraph": None, "sentence": None, "line": None,
            "char_start": 0, "char_end": 0, "synthetic": True,
            "locator": f"references:{ref.get('ref_id')}",
        }
    quote = raw
    dname = loc.get("doc")
    if dname in segs:
        t = segs[dname]["doc"]["text"]
        s, e = loc.get("char_start"), loc.get("char_end")
        if s is not None and e is not None and 0 <= s <= e <= len(t) and t[s:e].strip():
            quote = t[s:e]
    return loc, quote


def _collect_norms(bundle, segs, manuscript_docs, claims, findings):
    mtext = "\n".join(d["text"] for d in manuscript_docs)
    kinds = set()
    for d in manuscript_docs:
        seg = segs.get(d["name"])
        if seg:
            for h in seg["headings"]:
                kinds.add(h["kind"])
            for p in seg["paragraphs"]:
                kinds.add(p.get("section_kind"))
    canonical = kinds & {"abstract", "introduction", "methods", "results", "discussion", "conclusion"}
    is_full = (len(canonical) >= 3 or ("methods" in kinds and "results" in kinds)) and len(mtext.strip()) >= 1200
    has_human_animal = bool(HUMAN_ANIMAL_CUES.search(mtext))
    doc_name = manuscript_docs[0]["name"] if manuscript_docs else "manuscript"
    checks = []
    not_checked = []
    if not manuscript_docs:
        for rule_id, item, sev, _pat in DECLARATIONS:
            checks.append({"id": rule_id, "item": item, "status": "not_checked", "severity": None,
                           "locator": None, "note": "no manuscript text available"})
            not_checked.append({"facet": "academic_norm", "item": item, "reason": "no_manuscript_text",
                                "detail": "No manuscript text was provided, so required declarations cannot be checked."})
        return {"is_full_manuscript": False, "manuscript_sections": sorted(canonical), "norm_checks": checks,
                "not_checked": not_checked}
    if not is_full:
        for rule_id, item, sev, _pat in DECLARATIONS:
            checks.append({"id": rule_id, "item": item, "status": "not_checked", "severity": None,
                           "locator": None,
                           "note": "input looks like an excerpt or is too short; missing declarations are not asserted"})
            not_checked.append({
                "facet": "academic_norm", "item": item, "reason": "manuscript_excerpt_only",
                "detail": "The provided manuscript text is a short excerpt without a complete section structure; "
                          "missing-declaration findings (N01-N06) are only emitted for full manuscripts.",
            })
        return {"is_full_manuscript": False, "manuscript_sections": sorted(canonical), "norm_checks": checks,
                "not_checked": not_checked}
    # full manuscript: check each declaration
    loc_end = _synthetic_loc(doc_name, "(missing declaration)", 0)
    for rule_id, item, sev, pat in DECLARATIONS:
        present = item in kinds or bool(re.search(pat, mtext, re.I))
        if sev == "auto":
            sev_final = "major" if has_human_animal else "minor"
        else:
            sev_final = sev
        if present:
            checks.append({"id": rule_id, "item": item, "status": "present", "severity": None,
                           "locator": doc_name, "note": "declaration or section heading found"})
            continue
        checks.append({"id": rule_id, "item": item, "status": "missing", "severity": sev_final,
                       "locator": loc_end["locator"], "note": "no declaration or section heading found"})
        labels = {
            "data_availability": ("Data availability statement is missing", "data availability"),
            "code_availability": ("Code availability statement is missing", "code availability"),
            "conflict": ("Conflict of interest declaration is missing", "conflict of interest"),
            "funding": ("Funding statement is missing", "funding"),
            "author_contributions": ("Author contributions statement is missing", "author contributions"),
            "ethics": ("Ethics approval statement is missing", "ethics approval / informed consent"),
        }
        title, human_item = labels[item]
        reason = f"The manuscript has a complete section structure but no {human_item} section, heading or statement was found."
        if item == "ethics":
            reason += " The text describes human or animal subjects, so an ethics approval statement is expected."
        f = make_finding(
            rule_id, "academic_norm", "normative_issue", sev_final, title,
            loc_end, "", reason,
            f"Add a {human_item} statement (section heading or declaration paragraph) describing the actual arrangement.",
            confidence="medium", status="issue", requires_review=False, claim="",
            key_extra=f"missing:{item}",
        )
        f["declaration_item"] = item
        findings.append(f)
    return {"is_full_manuscript": True, "manuscript_sections": sorted(canonical), "norm_checks": checks,
            "not_checked": not_checked}


def _context(segs, manuscript_docs):
    mtext = "\n".join(d["text"] for d in manuscript_docs)
    methods_text = []
    results_text = []
    kinds = set()
    for d in manuscript_docs:
        seg = segs.get(d["name"])
        if not seg:
            continue
        for p in seg["paragraphs"]:
            sk = p.get("section_kind")
            kinds.add(sk)
            if sk == "methods":
                methods_text.append(p["text"])
            elif sk == "results":
                results_text.append(p["text"])
    methods_blob = "\n".join(methods_text)
    results_blob = "\n".join(results_text)
    trials = [m.group(0) for m in _TRIAL_EN.finditer(mtext)]
    obs = [m.group(0) for m in _OBSERVATIONAL_EN.finditer(mtext)]
    is_trial = bool(trials) and not bool(CAUSAL_OVERREACH_DESIGNS.search(methods_blob or mtext))
    # explicit single-arm / no-control cues override a loose "trial" match
    explicit_no_control = bool(NO_CONTROL_RE.search(methods_blob or mtext))
    if explicit_no_control and re.search(r"retrospective|cohort|observational|case[- ]control|cross[- ]sectional",
                                          methods_blob or mtext, re.I):
        is_trial = False
    has_randomized = bool(trials) and not explicit_no_control and not re.search(
        r"retrospective|observational|case[- ]control|cross[- ]sectional", methods_blob or mtext, re.I)
    design = "trial" if has_randomized else ("observational" if (obs or CAUSAL_OVERREACH_DESIGNS.search(methods_blob or mtext) or explicit_no_control) else "unknown")
    return {
        "mtext": mtext, "methods_blob": methods_blob, "results_blob": results_blob,
        "kinds": kinds, "has_methods": bool(methods_text), "has_results": bool(results_text),
        "trial_cues": sorted(set(x.lower() for x in trials)),
        "observational_cues": sorted(set(x.lower() for x in obs)),
        "is_trial": has_randomized, "design": design,
        "explicit_no_control": explicit_no_control,
        "has_control_mention": bool(CONTROL_MENTION_RE.search(methods_blob)) and not explicit_no_control,
    }


def _sentence_at(segs, doc_name, start):
    seg = segs.get(doc_name)
    if not seg:
        return None
    best = None
    best_ov = 0
    for s in seg["sentences"]:
        ov = min(start + 1, s["char_end"]) - max(start, s["char_start"])
        if ov > best_ov:
            best_ov = ov
            best = s
    return best


TITLE_JACCARD_MATCH = 0.6
TITLE_JACCARD_CONFLICT = 0.25
_ID_ISSUE_LABELS = {
    "placeholder_doi": "DOI is a placeholder or malformed",
    "placeholder_arxiv": "arXiv identifier is a placeholder",
    "placeholder_pmid": "PMID is a placeholder",
    "placeholder_url": "URL points to a placeholder host",
}


def _year_of(value):
    m = re.search(r"(?:19|20)\d{2}", str(value or ""))
    return m.group(0) if m else ""


def _norm_vol(value) -> str:
    s = re.sub(r"\s+", "", str(value or "")).strip().lower()
    return str(int(s)) if s.isdigit() else s


def _norm_pg(value) -> str:
    p = re.sub(r"[\u2013\u2014]", "-", str(value or "").strip().lower())
    p = re.sub(r"\s+", "", p)
    parts = p.split("-")
    if len(parts) == 2 and all(x.isdigit() for x in parts):
        return f"{int(parts[0])}-{int(parts[1])}"
    return p


def _compare_ref_source(ref, src):
    """Compare one reference entry with its matched source record.

    Returns an ordered list of check dicts {field, reference_value, source_value, status, note}.
    Only fields present on both sides are compared.
    """
    checks = []
    ry, sy = _year_of(ref.get("year")), _year_of(src.get("year"))
    if ry and sy:
        checks.append({"field": "year", "reference_value": ry, "source_value": sy,
                       "status": "match" if ry == sy else "mismatch", "note": ""})
    rd, sd = rc_cit.norm_doi(ref.get("doi")), rc_cit.norm_doi(src.get("doi"))
    if rd and sd:
        checks.append({"field": "doi", "reference_value": rd, "source_value": sd,
                       "status": "match" if rd == sd else "mismatch", "note": ""})
    for field, normalizer in (("volume", _norm_vol), ("issue", _norm_vol), ("pages", _norm_pg)):
        rv, sv = normalizer(ref.get(field)), normalizer(src.get(field))
        if rv and sv:
            checks.append({"field": field, "reference_value": rv, "source_value": sv,
                           "status": "match" if rv == sv else "mismatch", "note": ""})
    rk = set(ref.get("title_key") or ()) or set(rc_cit.title_key(ref.get("title") or ""))
    sk = set(src.get("title_key") or ()) or set(rc_cit.title_key(src.get("title") or ""))
    if len(rk) >= 3 and len(sk) >= 3 and ref.get("title") and src.get("title"):
        jac = len(rk & sk) / len(rk | sk)
        st = "match" if jac >= TITLE_JACCARD_MATCH else ("mismatch" if jac < TITLE_JACCARD_CONFLICT else "uncertain")
        checks.append({"field": "title", "reference_value": ref.get("title"), "source_value": src.get("title"),
                       "status": st, "note": f"title token Jaccard {jac:.2f}"})
    return checks


def _run_reference_checks(refs, citations, segs, all_docs, support, ref_evidence):
    """D07/D08: compare reference metadata with matched sources; build reference_checks rows."""
    findings = []
    rows = []
    support = support or {}
    sources_by_id = {s.get("source_id"): s for s in (support.get("sources") or []) if isinstance(s, dict)}
    links_by_ref = {}
    for link in support.get("source_links") or []:
        if isinstance(link, dict):
            links_by_ref.setdefault(link.get("ref_id"), []).append(link)
    ref_order = {r.get("ref_id"): i for i, r in enumerate(refs)}
    for rid in links_by_ref:
        links_by_ref[rid].sort(key=lambda l: str(l.get("source_id")))

    for ref in refs:
        rid = ref.get("ref_id")
        links = links_by_ref.get(rid) or []
        if not links:
            continue
        loc, q = ref_evidence(ref)
        hard, title_bad = [], []
        for link in links:
            src = sources_by_id.get(link.get("source_id"))
            if not src:
                continue
            matched_by = link.get("matched_by") or []
            strong_ids = [m for m in matched_by if m in ("doi", "arxiv", "pmid")]
            for item in _compare_ref_source(ref, src):
                rows.append({
                    "ref_id": rid, "source_id": src.get("source_id"), "field": item["field"],
                    "reference_value": item["reference_value"], "source_value": item["source_value"],
                    "status": item["status"], "locator": loc.get("locator"), "note": item.get("note") or "",
                })
                if item["status"] == "mismatch" and item["field"] in ("year", "doi", "volume", "issue", "pages"):
                    hard.append((src, item, matched_by))
                elif item["status"] == "mismatch" and item["field"] == "title" and strong_ids:
                    title_bad.append((src, item, strong_ids))
        if hard:
            fields_txt = "; ".join(
                f"{src.get('source_id')} {item['field']}: reference '{item['reference_value']}' vs source '{item['source_value']}'"
                for src, item, _mb in hard)
            ev = []
            if q and not loc.get("synthetic"):
                ev.append(evidence_item(loc, q, kind="reference", ref_id=rid, verified=True,
                                        note="reference entry as printed"))
            seen_src = set()
            for src, _item, _mb in hard:
                sid = src.get("source_id")
                if sid in seen_src:
                    continue
                seen_src.add(sid)
                ev.append(_metadata_evidence(source=src, ref=ref, note="source record metadata (provided material)"))
            f = make_finding(
                "D07", "factual", "fact_error", "minor",
                "Reference metadata disagrees with the matched source record",
                loc, q,
                f"Reference [{rid}] does not match the metadata of its matched source record: {fields_txt}. "
                "Both values are taken verbatim from the provided material, so at least one record is wrong "
                "(or the wrong version/record was supplied).",
                "Compare the reference entry with the publisher/source record and correct the year, volume, issue, pages or DOI; "
                "if the linked source record is a different version, link the correct record.",
                confidence="high", status="needs_review", requires_review=True, claim=q, evidence=ev,
                key_extra=f"D07:{rid}",
            )
            f["ref_id"] = rid
            findings.append(f)
        for src, item, strong_ids in title_bad:
            ev = []
            if q and not loc.get("synthetic"):
                ev.append(evidence_item(loc, q, kind="reference", ref_id=rid, verified=True,
                                        note="reference entry as printed"))
            ev.append(_metadata_evidence(source=src, ref=ref, note="source record metadata (provided material)"))
            f = make_finding(
                "D08", "factual", "fact_error", "major",
                "Reference identifier points to a different work (title mismatch)",
                loc, q,
                f"Reference [{rid}] shares {', '.join(strong_ids)} with source {src.get('source_id')}, but the reference title "
                f"('{item['reference_value']}') has low token overlap with the source title ('{item['source_value']}'); "
                f"{item.get('note')}. Either the identifier is wrong or the reference entry describes another work.",
                "Verify the DOI/arXiv/PMID against the cited article and correct the reference entry; if the source record is the "
                "intended work, fix the reference title/authors, otherwise link the correct source.",
                confidence="high", status="needs_review", requires_review=True, claim=q, evidence=ev,
                key_extra=f"D08:{rid}:{src.get('source_id')}:title",
            )
            f["ref_id"] = rid
            findings.append(f)

    # references linked to a source by ref_hint whose strong identifiers conflict (D08)
    conflicts = list(support.get("source_conflicts") or [])
    conflicts.sort(key=lambda c: (ref_order.get(c.get("ref_id"), 9999), str(c.get("source_id"))))
    for c in conflicts:
        ref = citations.get("by_ref_id", {}).get(c.get("ref_id"))
        if ref is None:
            continue
        loc, q = ref_evidence(ref)
        src = sources_by_id.get(c.get("source_id")) or {
            "source_id": c.get("source_id"), "title": c.get("source_title"), "doi": c.get("source_doi"),
            "arxiv": c.get("source_arxiv"), "pmid": c.get("source_pmid"), "venue": "", "year": "",
        }
        diffs = []
        for fld in c.get("fields") or []:
            diffs.append(f"{fld}: reference '{c.get('ref_' + fld) or ''}' vs source '{c.get('source_' + fld) or ''}'")
        ev = []
        if q and not loc.get("synthetic"):
            ev.append(evidence_item(loc, q, kind="reference", ref_id=ref.get("ref_id"), verified=True,
                                    note="reference entry as printed"))
        ev.append(_metadata_evidence(source=src, ref=ref, note="source record metadata (provided material)"))
        f = make_finding(
            "D08", "factual", "fact_error", "major",
            "Reference identifier conflicts with the linked source record",
            loc, q,
            f"Source {c.get('source_id')} is linked to reference [{c.get('ref_id')}] by reference number, but the strong "
            f"identifiers disagree ({'; '.join(diffs)}). Either the source record belongs to a different work or the "
            "reference entry cites the wrong identifier.",
            "Check which work the in-text marker intends; correct the reference DOI/arXiv/PMID or re-link the source record.",
            confidence="high", status="needs_review", requires_review=True, claim=q, evidence=ev,
            key_extra=f"D08:{c.get('ref_id')}:{c.get('source_id')}",
        )
        f["ref_id"] = ref.get("ref_id")
        findings.append(f)
    return findings, rows


def run_rules(bundle, segs, refs, citations, claims, links, info, support=None):
    findings = []
    not_checked = []
    manuscript_docs = [d for d in bundle["docs"] if d["role"] == "manuscript"]
    if not manuscript_docs:
        manuscript_docs = [d for d in bundle["docs"] if d["role"] == "extra"]
    all_docs = bundle["docs"]
    sent_by_sid = {}
    for d in all_docs:
        seg = segs.get(d["name"])
        if not seg:
            continue
        for s in seg["sentences"]:
            sent_by_sid[s["sid"]] = s

    # ---------------- C01 / D06: unresolved in-text citations ----------------
    for occ in citations.get("missing", []):
        s = sent_by_sid.get(occ.get("sid"))
        if s is None:
            continue
        if occ.get("resolution") == "numeric_not_found":
            f = make_finding(
                "C01", "citation_support", "fact_error", "major",
                "In-text citation target is missing from the reference list",
                s["loc"], s["quote"],
                f"The marker '{occ.get('marker')}' cites reference number {occ.get('item_raw')}, but no numbered reference entry [{occ.get('item_raw')}] exists in the reference list.",
                "Add the missing reference entry or renumber the in-text citation to the intended reference; check every marker in the sentence.",
                confidence="high", status="issue", claim=s["quote"], key_extra=f"{occ.get('id')}:{occ.get('marker')}",
            )
            f["occurrence_id"] = occ.get("id")
            findings.append(f)
        else:
            f = make_finding(
                "D06", "citation_support", "insufficient_evidence", "major",
                "Author-year citation could not be matched to a reference entry",
                s["loc"], s["quote"],
                f"The marker '{occ.get('marker')}' ({occ.get('item_raw')}) could not be resolved to any author-year entry in the reference list.",
                "Check the author name/year against the reference list, correct the in-text citation, or add the missing reference.",
                confidence="medium", status="needs_review", requires_review=True, claim=s["quote"],
                key_extra=f"{occ.get('id')}:{occ.get('marker')}",
            )
            f["occurrence_id"] = occ.get("id")
            findings.append(f)

    # ---------------- D04: author-year year mismatch ----------------
    for occ in citations.get("year_mismatches", []):
        s = sent_by_sid.get(occ.get("sid"))
        if s is None:
            continue
        ref = citations["by_ref_id"].get(occ.get("ref_id"))
        ref_year = ref.get("year") if ref else None
        m = re.search(r"(\d{4})", str(occ.get("item_raw") or ""))
        cited_year = m.group(1) if m else "?"
        f = make_finding(
            "D04", "factual", "fact_error", "minor",
            "In-text year does not match the reference entry",
            s["loc"], s["quote"],
            f"The in-text marker '{occ.get('marker')}' points to reference [{occ.get('ref_id')}] whose year is {ref_year}, but the marker says {cited_year}.",
            "Correct the year in the in-text citation or point to the correct reference entry (check whether a preprint/published version with another year was intended).",
            confidence="high", status="needs_review", requires_review=True, claim=s["quote"],
            key_extra=f"{occ.get('id')}:{occ.get('ref_id')}:{cited_year}",
        )
        f["occurrence_id"] = occ.get("id")
        f["ref_id"] = occ.get("ref_id")
        findings.append(f)

    # ---------------- D01 / D02 / D03 / D05: reference-list hygiene ----------------
    def ref_evidence(r):
        loc, q = _ref_loc_quote(r, segs, all_docs)
        return loc, q

    for group in citations.get("duplicate_groups", []):
        r0 = group[0]
        loc0, q0 = ref_evidence(r0)
        ids = [str(r.get("ref_id")) for r in group]
        ev = []
        for r in group[1:]:
            l2, q2 = ref_evidence(r)
            if q2 and not l2.get("synthetic"):
                ev.append(evidence_item(l2, q2, kind="reference", ref_id=r.get("ref_id"), verified=True,
                                        note="duplicate entry"))
        doi = r0.get("doi") or (group[1].get("doi") if len(group) > 1 else "")
        f = make_finding(
            "D01", "academic_norm", "normative_issue", "minor",
            "Duplicate reference entries for the same work",
            loc0, q0,
            f"References {', '.join('[' + i + ']' for i in ids)} resolve to the same work"
            + (f" (shared DOI {doi})" if doi else " (same title/identifier)")
            + "; the reference list contains duplicate entries.",
            "Keep one entry and update all in-text markers to that number; renumber the reference list.",
            confidence="high", status="issue", claim=q0, evidence=ev, key_extra="dup:" + ",".join(ids),
        )
        f["ref_ids"] = [r.get("ref_id") for r in group]
        findings.append(f)

    if citations.get("style_undetected"):
        # numbered reference list but no in-text markers recognised (e.g. superscript or another
        # non-bracketed numeric style): do not accuse every reference of being uncited
        not_checked.append({
            "facet": "citation_support", "item": "in-text citation markers",
            "reason": "citation_style_not_detected",
            "detail": "no bracketed numeric or author-year markers were recognised in the manuscript while a numbered reference list is present (likely superscript or another numeric style); uncited-reference checks were skipped and citations must be matched manually",
        })
    for ref in ([] if citations.get("style_undetected") else citations.get("uncited", [])):
        loc, q = ref_evidence(ref)
        f = make_finding(
            "D02", "academic_norm", "normative_issue", "minor",
            "Reference entry is never cited in the text",
            loc, q,
            f"Reference [{ref.get('ref_id')}] ({ref.get('title') or (ref.get('raw') or '')[:80]}) has no matching in-text citation marker in the reviewed manuscript.",
            "Cite the reference where it supports a statement or remove it from the reference list.",
            confidence="medium", status="issue", claim=q, key_extra=f"uncited:{ref.get('ref_id')}",
        )
        f["ref_id"] = ref.get("ref_id")
        findings.append(f)

    for ref in refs:
        if ref.get("origin") != "references_section" and ref.get("origin_doc") is None:
            continue
        missing_title = not ref.get("title")
        missing_year = not ref.get("year")
        missing_authors = not ref.get("authors")
        if (missing_title or missing_year or missing_authors) and (ref.get("raw") or "").strip():
            loc, q = ref_evidence(ref)
            missing = [n for n, ok in (("title", not missing_title), ("year", not missing_year),
                                       ("authors", not missing_authors)) if not ok]
            f = make_finding(
                "D03", "academic_norm", "normative_issue", "minor",
                "Reference entry is incomplete",
                loc, q,
                f"Reference [{ref.get('ref_id')}] could not be fully parsed; missing field(s): {', '.join(missing)}. "
                + (f"Parser flags: {', '.join(ref.get('parse_quality') or [])}." if ref.get("parse_quality") else ""),
                "Complete the reference entry (authors, year, title, venue, identifier) so readers can locate the cited work.",
                confidence="medium", status="needs_review", requires_review=True, claim=q,
                key_extra=f"incomplete:{ref.get('ref_id')}",
            )
            f["ref_id"] = ref.get("ref_id")
            findings.append(f)

    for grp in citations.get("duplicate_numbers", []):
        r0 = grp[0]
        loc0, q0 = ref_evidence(r0)
        ids = [str(r.get("ref_id")) for r in grp]
        f = make_finding(
            "D05", "academic_norm", "normative_issue", "minor",
            "Duplicate reference number in the reference list",
            loc0, q0,
            f"Reference number {r0.get('number')} is assigned to {len(grp)} different entries (ref_ids: {', '.join(ids)}); in-text markers are ambiguous.",
            "Renumber the reference list so every entry has a unique number and update the markers.",
            confidence="high", status="needs_review", requires_review=True, claim=q0,
            key_extra="dupnum:" + ",".join(ids),
        )
        findings.append(f)

    # ---------------- D07/D08: reference vs source metadata and identifier checks ----------------
    ref_meta_findings, reference_checks = _run_reference_checks(refs, citations, segs, all_docs, support, ref_evidence)
    findings.extend(ref_meta_findings)

    # ---------------- D09: placeholder / malformed identifiers ----------------
    for ref in refs:
        issues = list(ref.get("identifier_issues") or [])
        if not issues:
            continue
        loc, q = ref_evidence(ref)
        desc = "; ".join(_ID_ISSUE_LABELS.get(it, it) for it in sorted(set(issues)))
        f = make_finding(
            "D09", "academic_norm", "normative_issue", "minor",
            "Reference identifier is a placeholder or malformed",
            loc, q,
            f"Reference [{ref.get('ref_id')}] carries an identifier that cannot be resolved or verified ({desc}). "
            "Placeholder identifiers (e.g. 10.xxxx/..., TBD or pending values) make the cited work untraceable and are a reference-hygiene problem.",
            "Replace the placeholder with the real DOI/arXiv/PMID/URL from the publisher record or remove the identifier; verify the whole entry against the source.",
            confidence="high", status="needs_review", requires_review=True, claim=q,
            key_extra=f"identifier:{ref.get('ref_id')}",
        )
        f["ref_id"] = ref.get("ref_id")
        findings.append(f)

    # ---------------- D10: ambiguous author-year citation ----------------
    for occ in citations.get("ambiguous", []):
        s = sent_by_sid.get(occ.get("sid"))
        if s is None:
            continue
        cands = [c for c in (occ.get("candidate_ref_ids") or []) if c]
        cand_txt = ", ".join(f"[{c}]" for c in cands)
        f = make_finding(
            "D10", "citation_support", "insufficient_evidence", "minor",
            "Author-year citation is ambiguous: several reference entries match",
            s["loc"], s["quote"],
            f"The author-year marker '{occ.get('marker')}' matches several distinct reference entries ({cand_txt}); "
            f"it was resolved deterministically to [{occ.get('ref_id')}], but another entry may be the intended work. "
            "Several works share the same first-author surname and year without year suffixes (e.g. 2019a/2019b) or numeric markers.",
            "Use a numeric citation, or add year suffixes (2020a/2020b) consistently in the reference list and in every in-text marker; "
            "confirm which entry actually supports the sentence.",
            confidence="medium", status="needs_review", requires_review=True, claim=s["quote"],
            key_extra=f"{occ.get('id')}:{occ.get('marker')}",
        )
        f["occurrence_id"] = occ.get("id")
        f["ref_id"] = occ.get("ref_id")
        f["ref_ids"] = cands or ([occ.get("ref_id")] if occ.get("ref_id") else [])
        findings.append(f)

    # ---------------- D11: near-duplicate reference entries ----------------
    version_sets = [set(str(x) for x in (g.get("ref_ids") or [])) for g in ((support or {}).get("version_groups") or [])]
    for grp in citations.get("near_duplicate_groups", []):
        rs = grp.get("refs") or []
        if len(rs) < 2:
            continue
        grp_ids = set(str(r.get("ref_id")) for r in rs)
        # preprint/published version pairs are handled by the version checks; do not report them as duplicates
        if any(grp_ids <= vs for vs in version_sets if vs):
            continue
        r0 = rs[0]
        loc0, q0 = ref_evidence(r0)
        ids = [str(r.get("ref_id")) for r in rs]
        ev = []
        for r in rs[1:]:
            l2, q2 = ref_evidence(r)
            if q2 and not l2.get("synthetic"):
                ev.append(evidence_item(l2, q2, kind="reference", ref_id=r.get("ref_id"), verified=True,
                                        note="near-identical title"))
        f = make_finding(
            "D11", "academic_norm", "normative_issue", "minor",
            "Possible duplicate reference entries (near-identical titles)",
            loc0, q0,
            f"References {', '.join('[' + i + ']' for i in ids)} have near-identical normalized titles "
            f"(token Jaccard {grp.get('similarity')}) but are not exact duplicates (different identifier/author metadata): "
            f"'{r0.get('title') or (r0.get('raw') or '')[:100]}'. One entry may duplicate or miscopy the other, or two distinct works share an almost identical title.",
            "Merge the entries if they describe the same work and update the in-text markers; if they are distinct works, correct the titles/identifiers and author lists so readers can tell them apart.",
            confidence="medium", status="needs_review", requires_review=True, claim=q0, evidence=ev,
            key_extra="near_dup:" + ",".join(ids),
        )
        f["ref_ids"] = [r.get("ref_id") for r in rs]
        findings.append(f)

    # ---------------- norms / declarations ----------------
    norm_res = _collect_norms(bundle, segs, manuscript_docs, claims, findings)
    is_full = norm_res["is_full_manuscript"]
    not_checked.extend(norm_res["not_checked"])

    # ---------------- context ----------------
    ctx = _context(segs, manuscript_docs)
    if not ctx["has_methods"] and not is_full:
        not_checked.append({
            "facet": "method_design", "item": "study_design_checks", "reason": "methods_section_not_in_input",
            "detail": "No Methods section was found in the provided excerpt; design-dependent checks (control group, primary outcome, causal overreach) were not run.",
        })
    if not (ctx["has_methods"] and ctx["has_results"]):
        not_checked.append({
            "facet": "statistical_report", "item": "cross_section_numeric_consistency",
            "reason": "methods_or_results_section_not_in_input",
            "detail": "Cross-section numeric consistency (Abstract/Methods/Results/Conclusion) needs both Methods and Results; only checks within the provided text were run.",
        })
    if not bundle.get("sources"):
        not_checked.append({
            "facet": "citation_support", "item": "source_text_verification", "reason": "no_source_texts_provided",
            "detail": "No source texts were supplied, so citation support can only be judged for reference metadata; one consolidated E02 finding lists the affected references and every citation link is marked undetermined.",
        })

    # findings already attached to claims (support + numeric)
    rules_by_claim = {}
    for f in findings:
        cid = f.get("claim_id")
        if cid:
            rules_by_claim.setdefault(cid, set()).add(f.get("rule_id"))

    own_text = ctx["mtext"]
    # ---------------- A05 consensus without citation ----------------
    for claim in claims:
        if claim.get("cited_ref_ids") or claim.get("input_ref_ids"):
            continue
        strength = claim.get("strength") or {}
        q = claim["quote"]
        if strength.get("consensus") and claim.get("section_kind") in ("introduction", "background", "discussion", "abstract", "body", "conclusion"):
            f = make_finding(
                "A05", "argument_chain", "insufficient_evidence", "minor",
                "Consensus or 'well-known' claim has no citation",
                claim["loc"], q,
                f"The sentence appeals to consensus/established knowledge ({', '.join(strength.get('consensus_words', [])[:3])}) without any citation marker or source.",
                "Cite a review, guideline or primary source for the consensus statement, or rewrite it as the authors' own framing without claiming consensus.",
                confidence="medium", status="needs_review", requires_review=True, claim=q,
                key_extra=f"{claim['claim_id']}:A05",
            )
            f["claim_id"] = claim["claim_id"]
            findings.append(f)
            rules_by_claim.setdefault(claim["claim_id"], set()).add("A05")

    # ---------------- A01 causal overreach from study design ----------------
    if ctx["design"] == "observational":
        for claim in claims:
            strength = claim.get("strength") or {}
            if not strength.get("causal"):
                continue
            if claim.get("section_kind") not in ("abstract", "conclusion", "discussion"):
                continue
            if claim.get("cited_ref_ids"):
                continue  # citation-based overreach is handled by S05
            if rules_by_claim.get(claim["claim_id"], set()) & {"A05", "S01", "S03", "S04", "S05", "S06", "S08"}:
                continue
            q = claim["quote"]
            f = make_finding(
                "A01", "argument_chain", "insufficient_evidence", "major",
                "Causal wording goes beyond an observational study design",
                claim["loc"], q,
                f"The sentence uses causal wording ({', '.join(strength.get('causal_words', [])[:4])}) in the {claim.get('section_kind')}, "
                f"but the manuscript describes an observational design ({', '.join(ctx['observational_cues'][:4]) or 'retrospective/single-arm cohort'}; no randomized comparison detected).",
                "Reword causal verbs as associations (e.g. 'was associated with', 'may contribute to'), or provide evidence from a controlled experimental design; state the design limitation explicitly.",
                confidence="medium", status="issue", requires_review=False, claim=q,
                key_extra=f"{claim['claim_id']}:A01",
            )
            f["claim_id"] = claim["claim_id"]
            findings.append(f)
            rules_by_claim.setdefault(claim["claim_id"], set()).add("A01")

    # ---------------- A03 overgeneralisation of own results ----------------
    total_ns = []
    for claim in claims:
        for qn in claim.get("numbers") or []:
            if qn.get("class") == "sample_size" and qn.get("role") == "total":
                total_ns.append(int(qn["value"]))
    smallest_n = min(total_ns) if total_ns else None
    for claim in claims:
        strength = claim.get("strength") or {}
        if not strength.get("universal") or claim.get("cited_ref_ids") or claim.get("input_ref_ids"):
            continue
        if claim.get("section_kind") not in ("abstract", "conclusion", "discussion"):
            continue
        if rules_by_claim.get(claim["claim_id"], set()) & {"A05", "A01", "S05", "S06"}:
            continue
        small = (smallest_n is not None and smallest_n < 200) or ctx["design"] == "observational"
        if not small:
            continue
        q = claim["quote"]
        n_note = f"the study reports N = {smallest_n}" if smallest_n is not None else "no adequate sample size is reported"
        f = make_finding(
            "A03", "argument_chain", "insufficient_evidence", "major",
            "Conclusion generalises beyond the study population",
            claim["loc"], q,
            f"The sentence uses universal wording ({', '.join(strength.get('universal_words', [])[:3])}), but {n_note} and the design is {ctx['design']}; "
            "the evidence comes from a single cohort and does not support a universal claim.",
            "Restrict the claim to the studied population and setting (e.g. 'in this retrospective cohort'), and remove universal quantifiers unless supported by a representative trial.",
            confidence="medium", status="issue", requires_review=False, claim=q,
            key_extra=f"{claim['claim_id']}:A03",
        )
        f["claim_id"] = claim["claim_id"]
        findings.append(f)
        rules_by_claim.setdefault(claim["claim_id"], set()).add("A03")

    # ---------------- A07 missing limitations ----------------
    if is_full and not re.search(r"\blimitations?\b|\u5c40\u9650\u6027", own_text, re.I):
        doc_name = manuscript_docs[0]["name"]
        loc = _synthetic_loc(doc_name, "(missing limitations)", 0)
        f = make_finding(
            "A07", "argument_chain", "suggestion", "info",
            "Limitations of the study are not discussed",
            loc, "",
            "The manuscript contains a full set of sections (including Discussion/Conclusion) but no limitations section or paragraph was found.",
            "Add a limitations paragraph covering design (observational/single-arm), sample size, generalisability and residual confounding.",
            confidence="medium", status="issue", requires_review=False, claim="",
            key_extra="missing:limitations",
        )
        findings.append(f)

    # ---------------- M01 missing control group ----------------
    if not_checked and any(nc.get("item") == "study_design_checks" for nc in not_checked):
        pass  # excerpt-only: M01 skipped, already recorded as not_checked
    elif ctx["explicit_no_control"]:
        # locate the sentence stating the absence of a control
        target_sent = None
        for d in manuscript_docs:
            seg = segs.get(d["name"])
            if not seg:
                continue
            for s in seg["sentences"]:
                if NO_CONTROL_RE.search(s["quote"]):
                    target_sent = s
                    break
            if target_sent:
                break
        if target_sent is not None:
            loc, quote = target_sent["loc"], target_sent["quote"]
        else:
            loc = _synthetic_loc(manuscript_docs[0]["name"], "Methods", 0, "methods")
            quote = ""
        efficacy_claims = [c for c in claims if (c.get("strength") or {}).get("efficacy") or c.get("section_kind") == "results"]
        f = make_finding(
            "M01", "method_design", "insufficient_evidence", "major",
            "No control group: efficacy cannot be attributed to the intervention",
            loc, quote,
            "The manuscript explicitly states that there was no control group (single-group/uncontrolled design)"
            + (f" ('{quote}')" if quote else "")
            + f", while the text makes efficacy claims ({len(efficacy_claims)} claim statement(s) with efficacy or result wording). "
              "Without a concurrent control or randomization, changes cannot be attributed to the intervention rather than natural history, regression to the mean or co-interventions.",
            "Add a concurrent control or external comparator with the same outcome definitions, or reframe all efficacy statements as descriptive within-group changes and move causal/efficacy claims to hypotheses.",
            confidence="high", status="issue", requires_review=False, claim=quote,
            key_extra="M01",
        )
        findings.append(f)
    elif ctx["design"] == "observational" and not ctx["has_control_mention"] and ctx["has_methods"]:
        efficacy_claims = [c for c in claims if (c.get("strength") or {}).get("efficacy") or c.get("section_kind") == "results"]
        if efficacy_claims:
            loc = _synthetic_loc(manuscript_docs[0]["name"], "Methods", 0, "methods")
            f = make_finding(
                "M01", "method_design", "insufficient_evidence", "major",
                "No control or comparator group described in Methods",
                loc, "",
                "The Methods describe an observational/retrospective design and never mention a control group, comparator, placebo or untreated group, yet the manuscript makes efficacy/comparative claims.",
                "Describe the control/comparator group explicitly, or add one; otherwise restrict the claims to associations and state the single-group design as a limitation.",
                confidence="medium", status="needs_review", requires_review=True, claim="",
                key_extra="M01:needs_review",
            )
            findings.append(f)

    # ---------------- M02 primary outcome not reported in Results ----------------
    if ctx["has_methods"] and ctx["has_results"]:
        primary_sent = None
        for d in manuscript_docs:
            seg = segs.get(d["name"])
            if not seg:
                continue
            for s in seg["sentences"]:
                if s["section_kind"] == "methods" and re.search(r"\bprimary\s+(?:outcome|endpoint|end\s+point)\b|\u4e3b\u8981\u7ed3\u5c40", s["quote"], re.I):
                    primary_sent = s
                    break
            if primary_sent:
                break
        if primary_sent is not None:
            m = re.search(r"(?:primary\s+(?:outcome|endpoint|end\s+point)\s*(?:was|were|is|:)?\s*)([^.;\n]{5,140})",
                          primary_sent["quote"], re.I)
            phrase = m.group(1) if m else primary_sent["quote"]
            keys = [t for t in content_tokens(phrase) if t not in ("chang", "primari", "endpoint", "outcom")]
            if len(keys) >= 2:
                res_tokens = content_set(ctx["results_blob"])
                covered = [k for k in keys if k in res_tokens]
                need = max(2, int(0.6 * len(keys) + 0.999))
                if len(covered) < need:
                    f = make_finding(
                        "M02", "method_design", "insufficient_evidence", "major",
                        "Primary outcome defined in Methods is not reported in Results",
                        primary_sent["loc"], primary_sent["quote"],
                        f"The Methods define the primary outcome with key term(s) {', '.join(keys)}, but the Results section mentions only {', '.join(covered) or 'none of them'} "
                        f"(matched {len(covered)}/{len(keys)}; need {need}). A pre-specified primary outcome that is not reported is a selective-reporting concern.",
                        "Report the primary outcome result (effect estimate, confidence interval, p-value, N) in Results, or explain the deviation from the protocol; if the primary outcome changed, state it.",
                        confidence="medium", status="needs_review", requires_review=True, claim=primary_sent["quote"],
                        key_extra="M02",
                    )
                    findings.append(f)

    return {
        "findings": findings,
        "not_checked": not_checked,
        "norm_checks": norm_res["norm_checks"],
        "reference_checks": reference_checks,
        "context": ctx,
        "is_full_manuscript": is_full,
    }
