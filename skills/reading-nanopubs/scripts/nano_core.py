"""Rule-based atomic claim extraction, evidence binding and nanopublication export."""
from __future__ import annotations

import re

from nano_io import (
    SKILL, VERSION, RELATION_VOCAB, RELATION_GROUPS, STATUSES, SOURCE_FIELDS,
    NanoError, norm_ws, canon, sha12, contract_fields,
)

ABBREV = {
    "al", "e.g", "i.e", "vs", "fig", "figs", "eq", "eqs", "approx", "ca", "cf", "dr",
    "prof", "no", "nos", "ref", "refs", "resp", "etc", "min", "max", "tab", "tabs",
    "sec", "secs", "suppl", "vol", "pp", "ed", "eds", "inc", "ltd", "co", "st", "mr",
    "ms", "mrs", "jr", "wt", "eg", "ie", "sci", "nat", "rev", "chem", "phys", "biol", "med",
}

_SENT_END = ".!?。！？"


def _trim(text, a, b):
    while a < b and text[a].isspace():
        a += 1
    while b > a and text[b - 1].isspace():
        b -= 1
    return (a, b) if b > a else None


def split_sentences(text):
    """Deterministic sentence spans; handles decimals, abbreviations and CJK end marks."""
    spans, n = [], len(text)
    start = i = 0
    while i < n:
        ch = text[i]
        if ch in _SENT_END:
            end = i + 1
            if ch == ".":
                if 0 < i < n - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
                    i += 1
                    continue
                j = i - 1
                while j >= 0 and (text[j].isalnum() or text[j] == "."):
                    j -= 1
                tok = text[j + 1:i].lower()
                if tok in ABBREV or (len(tok) == 1 and tok.isalpha()):
                    i += 1
                    continue
            k = end
            while k < n and text[k] in " \t\n\"'”’)]":
                k += 1
            boundary = k >= n or ch in "。！？"
            if not boundary:
                nxt = text[k]
                boundary = nxt.isupper() or nxt in "\"“'‘([" or ord(nxt) >= 0x2E80
            if boundary:
                seg = _trim(text, start, end)
                if seg:
                    spans.append(seg)
                start = i = k
                continue
        i += 1
    seg = _trim(text, start, n)
    if seg:
        spans.append(seg)
    return spans


_IRREG = (
    "is|are|was|were|be|been|being|has|have|had|do|does|did|can|could|may|might|will|would|"
    "shall|should|must|remains?|remained|shows?|showed|shown|found|observed|measured|reported|"
    "obtained|led|became|grew|rose|fell|kept|made|gave|took|held|drives?|drove|driven|"
    "removes?|removed|preserves?|preserved|contains?|contained|achieves?|achieved|reaches?|reached|"
    "yields?|yielded|increas\\w*|decreas\\w*|reduc\\w*|enhanc\\w*|improv\\w*|inhibit\\w*|activat\\w*|"
    "suggest\\w*|indicat\\w*|confirm\\w*|demonstrat\\w*|reveal\\w*|correlat\\w*|associat\\w*|"
    "lead\\w*|resulted|resulting|affect\\w*|promot\\w*|suppress\\w*|compared|drives"
)
VERB_RE = re.compile(r"\b(?:" + _IRREG + r")\b|\b[a-z]{3,}(?:ed|ated|ized|ised|ified|ened)\b", re.I)
AUX_RE = re.compile(
    r"^(?:is|are|was|were|be|been|has|have|had|do|does|did|can|could|may|might|will|would|shall|should|must)\b",
    re.I,
)

_CONNECTORS = [
    ("semicolon", re.compile(r"\s*[;；]\s*")),
    ("coord", re.compile(r",\s*(?:and|but|yet)\s+")),
    ("contrast", re.compile(r",?\s*(?:whereas|while|however,|nevertheless,|in\s+contrast,|by\s+contrast,)\s+")),
    ("inference", re.compile(
        r",\s*(?:which\s+)?(?:suggest(?:s|ing|ed)?|indicat(?:e|es|ing|ed)|impl(?:y|ies|ying|ied)|"
        r"confirm(?:s|ing|ed)?|demonstrat(?:e|es|ing|ed)|reveal(?:s|ing|ed)?)\s+(?:that\s+)?")),
    ("causal", re.compile(r",?\s*(?:therefore|thus|hence|consequently)\s*,?\s+")),
    ("causal", re.compile(r",?\s*(?:leading\s+to|resulting\s+in|causing)\s+")),
    ("causal", re.compile(r"\s+(?:because|since)\s+")),
]


def _paren_depth(text, pos):
    depth = 0
    for ch in text[:pos]:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
    return depth


def find_split(sentence):
    """Return the leftmost valid split (start, end, kind) inside a sentence, or None."""
    cands = []
    for kind, pat in _CONNECTORS:
        for m in pat.finditer(sentence):
            if _paren_depth(sentence, m.start()) != 0:
                continue
            cands.append((m.start(), m.end(), kind))
    cands.sort(key=lambda c: (c[0], -(c[1] - c[0])))
    for s, e, kind in cands:
        left = sentence[:s].strip(" ,;")
        right = sentence[e:].strip(" ,;")
        if len(left) < 12 or len(right) < 12:
            continue
        if kind == "semicolon":
            return s, e, kind
        if not VERB_RE.search(left):
            continue
        if kind in ("coord", "contrast"):
            if VERB_RE.search(right):
                return s, e, kind
            continue
        if kind == "inference":
            return s, e, kind
        if kind == "causal":
            if VERB_RE.search(right) or re.match(r"(?:[a-z]+ing|to)\b", right, re.I):
                return s, e, kind
    return None


def _clause_trim(text, a, b):
    while a < b and text[a] in " \t\n,;":
        a += 1
    while b > a and text[b - 1] in " \t\n,;":
        b -= 1
    return a, b


def _split_rec(text, prev_kind="root"):
    found = find_split(text)
    if not found:
        a, b = _clause_trim(text, 0, len(text))
        return [{"start": a, "end": b, "kind": prev_kind}] if b > a else []
    s, e, kind = found
    la, lb = _clause_trim(text, 0, s)
    ra, rb = _clause_trim(text, e, len(text))
    left, right = text[la:lb], text[ra:rb]
    out = []
    lp = _split_rec(left) if left else []
    if not lp and left:
        lp = [{"start": 0, "end": len(left), "kind": prev_kind}]
    for p in lp:
        out.append({"start": p["start"] + la, "end": p["end"] + la, "kind": p["kind"]})
    rp = _split_rec(right, prev_kind=kind) if right else []
    if not rp and right:
        rp = [{"start": 0, "end": len(right), "kind": kind}]
    for p in rp:
        out.append({"start": p["start"] + ra, "end": p["end"] + ra, "kind": p["kind"]})
    return out


def split_clauses(sentence):
    """Split one sentence into clause spans relative to the sentence string."""
    a, b = _clause_trim(sentence, 0, len(sentence))
    parts = _split_rec(sentence[a:b])
    return [{"start": p["start"] + a, "end": p["end"] + a, "kind": p["kind"]} for p in parts]


NEG_RE = re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|fail(?:s|ed|ing)?\s+to|unable\s+to)\b|n't\b", re.I)
HEDGE_RE = re.compile(
    r"\b(?:may|might|could|possibly|probably|likely|appears?\s+to|seems?\s+to|suggests?|suggesting|"
    r"proposed?|potentially|approximately|roughly|presumably)\b", re.I)
INFERENCE_RE = re.compile(
    r"\b(?:suggest\w*|indicat\w*|impl(?:y|ies|ied|ying)|likely|probably|possibly|may|might|could|"
    r"consistent\s+with|appears?\s+to|seems?\s+to|presumably|uncertain|unclear)\b", re.I)
GAP_RE = re.compile(
    r"\b(?:remains?\s+(?:uncertain|unclear|unknown)|is\s+not\s+(?:yet\s+)?(?:clear|known)|"
    r"not\s+(?:yet\s+)?(?:reported|measured|determined|available|evaluated)|has\s+yet\s+to\s+be|"
    r"further\s+(?:studies|work|research)\s+(?:are|is)\s+(?:needed|required))\b", re.I)
NUM_RE = re.compile(r"(?<![\w.])[-−+]?\d+(?:[.,]\d+)*(?:[eE][-+]?\d+)?")
_UNITS = (
    r"(?:°\s*[CFK]|wt%|%|m2/g|m²/g|mg/g|mL/g|mg/L|g/L|mg|kg|µg|μg|ug|ng|mL|ml|mM|µM|μM|uM|nM|"
    r"ppm|mol|MPa|kPa|Pa|eV|nm|µm|μm|um|mm|cm|rpm|kHz|MHz|Hz|min|sec|hr|times?|fold|L|M|g|s|h|d|m|K|V|W|J)"
)
QUANT_RE = re.compile(r"[-−+]?\d+(?:\.\d+)?\s*" + _UNITS, re.I)
_QUAL_RE = re.compile(
    r"\b(under|in|at|during|after|before|upon|with|without|using|when|for|from)\s+"
    r"((?:(?!\b(?:under|in|at|during|after|before|upon|with|without|using|when|for|from)\b)[^,;.]|[.](?=[0-9])){1,60})", re.I)

RELATION_RULES = [(r, re.compile(p, re.I)) for r, p in [
    ("no_effect", r"\bno\s+(?:significant\s+|obvious\s+|noticeable\s+)?(?:change|changes|difference|differences|effect|effects|impact|influence|loss|decline)\b|\bdid\s+not\s+(?:change|differ|affect)\b|\bnot\s+significantly\b|\bunchanged\b|\bcomparable\b"),
    ("inhibits", r"\binhibit\w*\b|\bsuppress\w*\b|\bblock(?:s|ed|ing)?\b"),
    ("activates", r"\bactivat\w*\b|\bcatalyz\w*\b"),
    ("outperforms", r"\boutperform\w*\b|\bsuperior\s+to\b|\bbetter\s+than\b|\bhigher\s+than\b|\bmore\s+\w+\s+than\b|\bgreater\s+than\b"),
    ("enhances", r"\benhanc\w*\b|\bimprov\w*\b|\bpromot\w*\b|\bboost\w*\b|\boptimi[sz]\w*\b|\bfacilitat\w*\b"),
    ("increases", r"\bincreas\w*\b|\bhigher\b|\bgreater\b|\belevat\w*\b|\bris(?:e|es|ing|en)\b|\bgrew\b|\bgrown\b|\bgain\w*\b|\bupregulat\w*\b"),
    ("decreases", r"\bdecreas\w*\b|\blower\b|\breduc\w*\b|\bdiminish\w*\b|\bdeclin\w*\b|\bfell\b|\bdrop(?:s|ped|ping)?\b|\bdownregulat\w*\b|\bremov\w*\b|\bloss\b"),
    ("causes", r"\bcaus\w*\b|\battribut\w*\s+to\b|\bdue\s+to\b|\bresponsible\s+for\b|\bas\s+a\s+result\b|\bbecause\b"),
    ("leads_to", r"\blead(?:s|ing)?\s+to\b|\bled\s+to\b|\bresults?\s+in\b|\bresulted\s+in\b|\bresulting\s+in\b"),
    ("associated_with", r"\bcorrelat\w*\b|\bassociat\w*\b|\brelated\s+to\b|\blinked\s+to\b|\bcoincid\w*\b"),
    ("contains", r"\bcontain\w*\b|\bconsist\w*\s+of\b|\bcompris\w*\b|\bcomposed\s+of\b|\bmade\s+(?:of|from)\b"),
    ("equals", r"\bequal(?:s|led)?\s+to\b|\bmatches\s+the\b"),
    ("suggests", r"\bsuggest\w*\b|\bimpl(?:y|ies|ied|ying)\b|\bconsistent\s+with\b|\blikely\b"),
    ("indicates", r"\bindicat\w*\b|\bdemonstrat\w*\b|\breveal\w*\b|\bconfirm\w*\b"),
    ("shows", r"\bshow(?:s|ed|n|ing)?\b|\bdisplay\w*\b|\bexhibit\w*\b|\bpresent\w*\s+(?:a|an|the)\b"),
]]


def relation_group(rel):
    for group, members in RELATION_GROUPS.items():
        if rel in members:
            return group
    return "descriptive"


def map_relation(text, kind="root", has_value=False):
    for rel, pat in RELATION_RULES:
        if pat.search(text):
            return rel
    if kind == "inference":
        return "suggests"
    if kind == "causal":
        return "causes"
    if has_value:
        return "has_value"
    return "states"


def normalize_number(token):
    s = token.replace(",", "").replace("−", "-").replace("+", "").strip()
    try:
        return format(float(s), ".12g")
    except ValueError:
        return s


def numbers_in(text):
    out = []
    for m in NUM_RE.finditer(text or ""):
        tok = m.group(0)
        if tok in ("-", "+", "−", "."):
            continue
        out.append(normalize_number(tok))
    return out


_N_RE = re.compile(r"\bn\s*=\s*\d+", re.I)
_TEMP_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:°\s*[CFK]|K)\b|\b(?:room|ambient)\s+temperature\b", re.I)
_PH_RE = re.compile(r"\bpH\s*(?:(?:exceeded|exceeds|above|below|over|under|was|reached|of) *)?(?:[=<>≥≤] *)?\s*\d", re.I)
_DUR_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:sec|min|hr|days?|weeks?|months?|years?|cycles?|h|d|s)\b|"
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten)\s+(?:cycles?|days?|hours?|weeks?|months?|years?)\b", re.I)
_DOSE_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:mg/g|mg/L|g/L|mL/g|m2/g|wt%|%|mg|kg|µg|μg|ug|ng|mL|ml|mM|µM|μM|uM|nM|ppm|mol|L|g|M)\b",
    re.I,
)
_STOP_QUAL = {"this study", "this work", "addition", "contrast", "summary", "general", "particular", "detail"}


def classify_qualifier(prep, phrase):
    p = prep.lower()
    if _N_RE.search(phrase):
        return "sample_size"
    if _TEMP_RE.search(phrase):
        return "temperature"
    if _PH_RE.search(phrase):
        return "ph"
    if _DUR_RE.search(phrase):
        return "duration"
    if _DOSE_RE.search(phrase):
        return "dose_or_concentration"
    if p in ("under", "in", "at", "when", "after", "before", "during"):
        return "condition"
    return "context"


def extract_qualifiers(text, abs_start):
    out, seen = [], set()
    for m in _QUAL_RE.finditer(text):
        phrase = re.sub(r"\s+(?:and|but|whereas|while|which|that|who)$", "", m.group(2).strip(), flags=re.I)
        phrase = phrase.rstrip(" .,;:")
        phrase = _cut_phrase(phrase)
        key = phrase.lower()
        if len(phrase) < 2 or key in _STOP_QUAL or key in seen:
            continue
        seen.add(key)
        out.append({
            "type": classify_qualifier(m.group(1), phrase),
            "text": phrase,
            "char_start": abs_start + m.start(0),
            "char_end": abs_start + m.start(2) + len(phrase),
        })
        if len(out) >= 4:
            break
    for m in _N_RE.finditer(text):
        if len(out) >= 4:
            break
        phrase = m.group(0).strip()
        if phrase.lower() in seen:
            continue
        seen.add(phrase.lower())
        out.append({"type": "sample_size", "text": phrase, "char_start": abs_start + m.start(0), "char_end": abs_start + m.end(0)})
    out.sort(key=lambda q: q["char_start"])
    return out


_LEAD_DISCARD = re.compile(
    r"^(?:(?:in|by)\s+contrast|however|moreover|furthermore|additionally|meanwhile|overall|"
    r"in\s+summary|interestingly|notably|finally)[,\s]+", re.I)
_LEAD_CONJ = re.compile(r"^(?:and|but|however|whereas|while|yet|then|thus|therefore|that)\b[\s,]*", re.I)
_AUX_WORDS = {"is", "are", "was", "were", "be", "been", "being", "has", "have", "had", "do", "does", "did",
              "can", "could", "may", "might", "will", "would", "shall", "should", "must"}
_SUBJ_ADV = re.compile(r"\s+(?:therefore|thus|hence|consequently|also|then|furthermore|moreover)\s*$", re.I)


def _clean_obj(tail):
    tail = _LEAD_CONJ.sub("", tail.strip())
    tail = re.sub(r"^that\s+", "", tail, flags=re.I)
    tail = re.split(r"\s+(?:under|within|after|before|during|when|for|from|using|by)\s+", tail, maxsplit=1, flags=re.I)[0]
    return tail.strip(" ,;:")


def extract_triplet(text, relation, inherited_subject=None):
    core = _LEAD_DISCARD.sub("", text).strip()
    core = _SUBJ_ADV.sub("", core)
    m = VERB_RE.search(core)
    if inherited_subject and (m is None or m.start() <= 1):
        subject, rest, inherited = inherited_subject, core, True
    elif m is not None:
        subject = _SUBJ_ADV.sub("", core[:m.start()]).strip(" ,;:")
        rest, inherited = core[m.start():], False
    else:
        subject, rest, inherited = _LEAD_CONJ.sub("", core).strip(), "", False
    if not subject:
        subject = inherited_subject or ""
    if len(subject) > 100:
        subject = subject[:100].rsplit(" ", 1)[0]
    obj = ""
    if relation == "has_value":
        mq = QUANT_RE.search(core)
        if mq:
            obj = mq.group(0).strip()
    if not obj and relation == "outperforms":
        mt = re.search(r"\bthan\s+(?:that\s+of\s+|those\s+of\s+)?([^,;]+)", core, re.I)
        if mt:
            obj = mt.group(1).strip(" ,;:")
    if not obj and rest:
        tail = rest
        for _ in range(3):
            mm = VERB_RE.search(tail)
            if not mm or mm.start() > 12:
                break
            word = mm.group(0).lower()
            tail = tail[mm.end():]
            if word not in _AUX_WORDS:
                break
        obj = _clean_obj(tail)
    if len(obj) > 120:
        obj = obj[:120].rsplit(" ", 1)[0]
    return (subject.strip(" ,;:") or None), (obj.strip(" ,;:") or None), inherited


OUTPUT_KEYS = {
    "case_id", "status", "task", "output_contract", "paper", "paragraphs", "claims", "nanopublications",
    "evidence_index", "sources", "duplicate_groups", "uncertainties", "checks", "summary",
    "output_contract_fields", "ingestion", "run", "preserved", "ingestion_uncertainties", "source_label",
}
MATERIAL_KEYS = {
    "paragraphs", "passages", "blocks", "materials", "sections", "documents", "corpus", "full_text",
    "text", "body", "abstract_text", "files", "materials_files", "corpus_files", "attachments",
    "materials_dir", "corpus_dir", "input_dir", "paper", "source", "publication", "metadata",
    "article", "document", "task", "task_description", "instruction", "output_contract", "output_spec",
    "required_fields", "title", "authors", "year", "doi", "venue", "version", "url", "identifier",
}


def preserved_fields(raw):
    if not isinstance(raw, dict):
        return {}
    skip = OUTPUT_KEYS | MATERIAL_KEYS
    return {k: v for k, v in raw.items() if k not in skip}


def _uniq(seq):
    out = []
    for item in seq:
        if item not in out:
            out.append(item)
    return out


def check_claim(claim, para_text):
    checks = []
    ev = claim["evidence"]
    snippet = ev["snippet"]
    if not snippet:
        checks.append({"code": "EMPTY_EVIDENCE", "severity": "error", "message": "empty evidence snippet"})
    if para_text[ev["char_start"]:ev["char_end"]] != snippet:
        checks.append({"code": "EVIDENCE_NOT_AT_OFFSETS", "severity": "error", "message": "snippet does not match paragraph text at the recorded offsets"})
    text = claim["text"]
    verbatim = text == snippet or (claim.get("subject_inherited") and text.endswith(snippet))
    if not verbatim:
        checks.append({"code": "CLAIM_NOT_VERBATIM", "severity": "warn", "message": "claim text is not verbatim evidence (or inherited subject + snippet)"})
    support = snippet
    ctx = claim.get("context_span")
    if claim.get("subject_inherited") and ctx:
        support = ctx["snippet"] + " " + snippet
    sup_nums = set(numbers_in(support))
    unsupported = []
    for num in numbers_in(text):
        if num not in sup_nums and num not in unsupported:
            unsupported.append(num)
    if unsupported:
        checks.append({"code": "NUMBER_UNSUPPORTED", "severity": "warn", "message": "numbers not found in evidence: " + ", ".join(unsupported)})
    if claim["relation"] == "states":
        checks.append({"code": "RELATION_GENERIC", "severity": "info", "message": "no controlled relation cue matched; relation falls back to states"})
    if claim["evidence_type"] == "indirect":
        checks.append({"code": "INFERENCE_INDIRECT", "severity": "info", "message": "inference or hedge cues present; evidence treated as indirect"})
    if claim.get("subject_inherited"):
        checks.append({"code": "SUBJECT_INHERITED", "severity": "info", "message": "subject inherited from the preceding clause; evidence covers the clause only"})
    if len(text) > 260:
        checks.append({"code": "OVERBROAD_CLAIM", "severity": "warn", "message": "claim text exceeds 260 characters; manual re-split recommended"})
    if len(snippet) > 320:
        checks.append({"code": "EVIDENCE_TOO_LONG", "severity": "warn", "message": "evidence snippet exceeds 320 characters"})
    if claim.get("hedges"):
        checks.append({"code": "HEDGE_PRESENT", "severity": "info", "message": "hedge words: " + ", ".join(claim["hedges"])})
    if GAP_RE.search(text):
        checks.append({"code": "REPORTED_GAP", "severity": "info", "message": "source text explicitly reports an uncertainty or gap"})
    return checks


def confidence_for(claim):
    snippet = claim["evidence"]["snippet"]
    ctx = claim.get("context_span")
    support = (ctx["snippet"] + " " + snippet) if (claim.get("subject_inherited") and ctx) else snippet
    sup_nums = set(numbers_in(support))
    nums = numbers_in(claim["text"])
    unsupported = any(n not in sup_nums for n in nums)
    direct = claim["evidence_type"] == "direct"
    mapped = claim["relation"] != "states"
    hedges = claim.get("hedges") or []
    basis = ["direct_evidence" if direct else "inference_marker"]
    if claim["text"] == snippet:
        basis.append("verbatim_evidence")
    elif claim.get("subject_inherited"):
        basis.append("composed_subject_inheritance")
    else:
        basis.append("non_verbatim_text")
    basis.append("relation_mapped" if mapped else "relation_generic")
    if nums:
        basis.append("numeric_unsupported" if unsupported else "numeric_supported")
    else:
        basis.append("no_numeric_values")
    for h in hedges:
        basis.append("hedge:" + h)
    if claim.get("qualifiers"):
        basis.append("qualifiers:%d" % len(claim["qualifiers"]))
    if unsupported or (not direct and (not mapped or hedges)):
        level = "low"
    elif direct and mapped and not hedges and len(claim["text"]) <= 220:
        level = "high"
    else:
        level = "medium"
    return {"level": level, "basis": basis}


def _norm_key(text):
    t = re.sub(r"\s+", " ", str(text).lower()).strip()
    return t.strip(" .,;:!?\"'“”‘’()[]")


def extract_raw_claims(workorder):
    """Split every paragraph into clauses and derive claim fields; ids are assigned later."""
    claims, sentence_total = [], 0
    for para in workorder["paragraphs"]:
        text = para["text"]
        sents = split_sentences(text)
        sentence_total += len(sents)
        for s_index, (ss, se) in enumerate(sents):
            parts = split_clauses(text[ss:se])
            prev_subject, prev_span = None, None
            for part in parts:
                a, b = ss + part["start"], ss + part["end"]
                while a < b and text[a] in " \t\n,;:":
                    a += 1
                while b > a and text[b - 1] in " .,;:!?\t\n":
                    b -= 1
                snippet = text[a:b]
                if len(snippet) < 3:
                    continue
                kind = part["kind"]
                m0 = VERB_RE.match(snippet)
                starts_verb = bool(m0 and m0.start() == 0) or bool(AUX_RE.match(snippet))
                inherit = bool(prev_subject) and kind != "root" and starts_verb
                hedges = _uniq([m.group(0).lower() for m in HEDGE_RE.finditer(snippet)])
                negation = bool(NEG_RE.search(snippet))
                quants = [m.group(0).strip() for m in QUANT_RE.finditer(snippet)]
                relation = map_relation(snippet, kind, bool(quants))
                subject, obj, inherited_used = extract_triplet(snippet, relation, prev_subject if inherit else None)
                inherited_used = bool(inherited_used and inherit)
                claim_text = (subject + " " + snippet) if inherited_used else snippet
                indirect = kind == "inference" or bool(INFERENCE_RE.search(snippet)) or bool(hedges)
                ctx = None
                if prev_span is not None and inherited_used:
                    ca, cb = prev_span
                    ctx = {"snippet": text[ca:cb], "char_start": ca, "char_end": cb}
                claims.append({
                    "claim_id": None,
                    "nanopub_id": None,
                    "text": claim_text,
                    "subject": subject,
                    "relation": relation,
                    "relation_group": relation_group(relation),
                    "object": obj,
                    "negation": negation,
                    "qualifiers": extract_qualifiers(snippet, a),
                    "evidence": {
                        "snippet": snippet,
                        "paragraph_id": para["id"],
                        "page": para.get("page"),
                        "section": para.get("section"),
                        "char_start": a,
                        "char_end": b,
                        "sentence_index": s_index,
                    },
                    "evidence_type": "indirect" if indirect else "direct",
                    "hedges": hedges,
                    "split_kind": kind,
                    "subject_inherited": inherited_used,
                    "context_span": ctx,
                    "confidence": None,
                    "checks": None,
                    "extraction_method": "heuristic-rules %s" % VERSION,
                })
                if subject:
                    prev_subject = subject
                prev_span = (a, b)
    return claims, sentence_total


NOT_REPORTED_RE = re.compile(r"\bnot\s+(?:yet\s+)?(?:reported|measured|determined|available|evaluated)\b", re.I)


def to_nanopub(claim, paper, case_id):
    ev = claim["evidence"]
    return {
        "id": claim["nanopub_id"],
        "assertion": {
            "claim_id": claim["claim_id"],
            "text": claim["text"],
            "subject": claim["subject"],
            "relation": claim["relation"],
            "relation_group": claim["relation_group"],
            "object": claim["object"],
            "negation": claim["negation"],
            "qualifiers": claim["qualifiers"],
        },
        "provenance": {
            "evidence": {
                "snippet": ev["snippet"],
                "evidence_type": claim["evidence_type"],
                "locator": {k: ev[k] for k in ("paragraph_id", "page", "section", "char_start", "char_end", "sentence_index")},
                "context_span": claim.get("context_span"),
            },
            "source": {k: paper.get(k) for k in ("source_id", "title", "authors", "year", "venue", "doi", "version", "url", "identifier")},
            "extraction": {
                "method": "rule-based-verbatim-clause",
                "skill": SKILL,
                "version": VERSION,
                "split_kind": claim["split_kind"],
                "subject_inherited": claim["subject_inherited"],
            },
        },
        "publication_info": {
            "generated_by": "%s %s" % (SKILL, VERSION),
            "derived_from_case": case_id,
            "created": None,
            "license": None,
            "note": "deterministic export; timestamps intentionally omitted",
        },
        "confidence": claim["confidence"],
        "checks": claim["checks"],
    }


def build_result(workorder, raw=None, input_label=None, command=None):
    wo = workorder
    paper = wo["paper"]
    case_id = wo["case_id"]
    paragraphs = wo["paragraphs"]
    para_by_id = {p["id"]: p for p in paragraphs}
    raw_claims, sentence_total = extract_raw_claims(wo)
    claims, duplicate_groups, key_to_claim = [], [], {}
    dup_n = 0
    for rc in raw_claims:
        key = _norm_key(rc["text"])
        if key in key_to_claim:
            dup_n += 1
            kept = key_to_claim[key]
            group = next((g for g in duplicate_groups if g["kept"] == kept["claim_id"]), None)
            if group is None:
                group = {"kept": kept["claim_id"], "normalized": key, "duplicates": []}
                duplicate_groups.append(group)
            group["duplicates"].append({
                "claim_id": "D%03d" % dup_n,
                "paragraph_id": rc["evidence"]["paragraph_id"],
                "page": rc["evidence"]["page"],
                "char_start": rc["evidence"]["char_start"],
                "char_end": rc["evidence"]["char_end"],
            })
            continue
        rc["claim_id"] = "C%03d" % (len(claims) + 1)
        rc["nanopub_id"] = "urn:nanopub:claim:" + sha12("%s|%s|%d|%d|%s" % (
            case_id, rc["evidence"]["paragraph_id"], rc["evidence"]["char_start"], rc["evidence"]["char_end"], rc["text"]))
        key_to_claim[key] = rc
        claims.append(rc)
    for c in claims:
        para_text = para_by_id[c["evidence"]["paragraph_id"]]["text"]
        c["confidence"] = confidence_for(c)
        c["checks"] = check_claim(c, para_text)
    for g in duplicate_groups:
        kept = next(c for c in claims if c["claim_id"] == g["kept"])
        locs = "; ".join("%s@%d-%d" % (d["paragraph_id"], d["char_start"], d["char_end"]) for d in g["duplicates"])
        kept["checks"].append({"code": "DUPLICATE_CLAIM", "severity": "info", "message": "same normalized claim repeated at " + locs})
    buckets, conflict_notes = {}, []
    for c in claims:
        if c["relation"] in ("increases", "decreases", "has_value", "equals") and c["subject"]:
            nums = numbers_in(c["text"])
            if len(nums) == 1:
                buckets.setdefault((_norm_key(c["subject"]), c["relation"]), []).append((c["claim_id"], nums[0]))
    for (subj, rel), items in sorted(buckets.items()):
        vals = sorted(set(v for _, v in items))
        if len(vals) > 1:
            conflict_notes.append((subj, rel, vals, [cid for cid, _ in items]))
    for subj, rel, vals, ids in conflict_notes:
        for cid in ids:
            c = next(x for x in claims if x["claim_id"] == cid)
            c["checks"].append({"code": "NUMERIC_CONFLICT", "severity": "info",
                                "message": "same subject/relation reports different values %s across %s; not adjudicated" % (", ".join(vals), ", ".join(ids))})
    uncertainties = []
    for u in wo.get("ingestion_uncertainties", []):
        uncertainties.append({"code": u.get("code"), "severity": u.get("severity", "warn"), "message": u.get("message", ""), "related_claim": u.get("related_claim")})
    for c in claims:
        for ck in c["checks"]:
            code = ck["code"]
            if code in ("EVIDENCE_NOT_AT_OFFSETS", "EMPTY_EVIDENCE", "CLAIM_NOT_VERBATIM", "NUMBER_UNSUPPORTED", "OVERBROAD_CLAIM", "EVIDENCE_TOO_LONG"):
                uncertainties.append({"code": code, "severity": ck["severity"], "message": ck["message"], "related_claim": c["claim_id"]})
            elif code == "REPORTED_GAP":
                c2 = "NOT_REPORTED" if NOT_REPORTED_RE.search(c["text"]) else "REPORTED_UNCERTAINTY"
                uncertainties.append({"code": c2, "severity": "info", "message": ck["message"] + ": " + c["evidence"]["snippet"][:120], "related_claim": c["claim_id"]})
    for g in duplicate_groups:
        uncertainties.append({"code": "DUPLICATE_CLAIM", "severity": "info",
                              "message": "duplicate of %s at %d additional location(s)" % (g["kept"], len(g["duplicates"])), "related_claim": g["kept"]})
    for subj, rel, vals, ids in conflict_notes:
        uncertainties.append({"code": "POSSIBLE_NUMERIC_CONFLICT", "severity": "info",
                              "message": "subject '%s' with relation %s reports different values %s across %s; not adjudicated" % (subj, rel, ", ".join(vals), ", ".join(ids)),
                              "related_claim": ids[0]})
    final_unc = []
    for i, u in enumerate(uncertainties, 1):
        final_unc.append({"uid": "U%03d" % i, "code": u["code"], "severity": u["severity"], "message": u["message"], "related_claim": u["related_claim"]})
    uncertainties = final_unc
    evidence_index = []
    for i, c in enumerate(claims, 1):
        ev = c["evidence"]
        ok = para_by_id[ev["paragraph_id"]]["text"][ev["char_start"]:ev["char_end"]] == ev["snippet"] and bool(ev["snippet"])
        evidence_index.append({
            "evidence_id": "E%03d" % i,
            "claim_id": c["claim_id"],
            "paragraph_id": ev["paragraph_id"],
            "page": ev["page"],
            "section": ev["section"],
            "char_start": ev["char_start"],
            "char_end": ev["char_end"],
            "snippet": ev["snippet"],
            "length": len(ev["snippet"]),
            "verbatim": bool(ok),
            "evidence_type": c["evidence_type"],
        })
    flat_checks, check_counts = [], {}
    for c in claims:
        for ck in c["checks"]:
            check_counts[ck["code"]] = check_counts.get(ck["code"], 0) + 1
            flat_checks.append({"claim_id": c["claim_id"], "code": ck["code"], "severity": ck["severity"], "message": ck["message"]})
    sev_counts = {"info": 0, "warn": 0, "error": 0}
    for u in uncertainties:
        sev_counts[u["severity"]] = sev_counts.get(u["severity"], 0) + 1
    conf_counts = {"high": 0, "medium": 0, "low": 0}
    rel_counts = {}
    for c in claims:
        conf_counts[c["confidence"]["level"]] += 1
        rel_counts[c["relation"]] = rel_counts.get(c["relation"], 0) + 1
    has_error = any(ck["severity"] == "error" for ck in flat_checks)
    has_warn = any(ck["severity"] == "warn" for ck in flat_checks) or sev_counts.get("warn", 0) > 0
    if has_error:
        status = "failed"
    elif not claims:
        status = "cannot_determine"
    elif has_warn:
        status = "partial"
    else:
        status = "success"
    summary = {
        "paragraphs": len(paragraphs),
        "sentences": sentence_total,
        "raw_clauses": len(raw_claims),
        "claims": len(claims),
        "duplicates_removed": dup_n,
        "direct": sum(1 for c in claims if c["evidence_type"] == "direct"),
        "indirect": sum(1 for c in claims if c["evidence_type"] == "indirect"),
        "confidence": conf_counts,
        "relations": dict(sorted(rel_counts.items())),
        "check_counts": dict(sorted(check_counts.items())),
        "uncertainties": sev_counts,
        "evidence_verbatim": sum(1 for e in evidence_index if e["verbatim"]),
        "source_missing_fields": list(paper.get("missing_fields", [])),
    }
    sources = [{
        "source_id": paper["source_id"], "title": paper.get("title"), "authors": paper.get("authors"),
        "year": paper.get("year"), "venue": paper.get("venue"), "doi": paper.get("doi"),
        "version": paper.get("version"), "url": paper.get("url"), "identifier": paper.get("identifier"),
        "missing_fields": list(paper.get("missing_fields", [])), "paragraph_count": len(paragraphs),
    }]
    nanopubs = [to_nanopub(c, paper, case_id) for c in claims]
    clean_claims = [{k: v for k, v in c.items() if not k.startswith("_")} for c in claims]
    base = {}
    if isinstance(wo.get("preserved"), dict):
        base.update(wo["preserved"])
    if isinstance(raw, dict):
        base.update(preserved_fields(raw))
    result = dict(base)
    result.update({
        "case_id": case_id,
        "status": status,
        "task": wo.get("task"),
        "output_contract": wo.get("output_contract"),
        "paper": dict(paper),
        "paragraphs": paragraphs,
        "claims": clean_claims,
        "nanopublications": nanopubs,
        "evidence_index": evidence_index,
        "sources": sources,
        "duplicate_groups": duplicate_groups,
        "uncertainties": uncertainties,
        "checks": flat_checks,
        "summary": summary,
        "ingestion": wo.get("ingestion"),
        "run": {
            "skill": SKILL,
            "version": VERSION,
            "command": command,
            "input": input_label if input_label is not None else wo.get("source_label"),
            "deterministic": True,
            "mode": "rule-based-extraction",
            "notes": [
                "evidence offsets are half-open [char_start, char_end) over normalized paragraph text",
                "confidence levels are rule-based heuristics, not calibrated probabilities",
                "no timestamps are recorded; identical input yields byte-identical output",
            ],
        },
    })
    result["output_contract_fields"] = contract_fields(wo.get("output_contract"), result)
    return result


_QUAL_CUT_WORDS = {
    "and", "but", "which", "that", "who", "was", "were", "is", "are", "has", "have", "had",
    "shows", "showed", "remains", "remained", "may", "might", "although",
}


def _cut_phrase(phrase):
    """Trim a qualifier phrase at the first clause-continuing word (keeps decimal points intact)."""
    words = phrase.split(" ")
    for i, w in enumerate(words):
        if i > 0 and w.lower().strip(".,;:") in _QUAL_CUT_WORDS:
            return " ".join(words[:i]).strip(" .,;:")
    return phrase
