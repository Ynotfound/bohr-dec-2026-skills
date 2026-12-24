"""Numeric and statistical extraction plus cross-section consistency checks.

Standard library only. Every rule reports the exact source sentence, the
compared values and a deterministic rule id. No external knowledge is used.
"""
from __future__ import annotations

import re
from collections import defaultdict

from rc_model import make_finding, evidence_item
from rc_text import content_set, content_tokens, stem

NUM = r"-?\d+(?:\.\d+)?"
_PVALUE = re.compile(r"(?<![A-Za-z])[pP](?![A-Za-z])(?:\s*[-\u2010-\u2015]?\s*values?)?\s*(==|=|<=|>=|<|>|\u2264|\u2265)\s*(0?\.\d+|1(?:\.0+)?|[01])(?![\d.])")
_ALPHA = re.compile(r"(?:alpha|\u03b1|significance\s+(?:level|threshold)|\u663e\u8457\u6027\u6c34\u5e73)\s*(?:=|of|was|at|:)?\s*(0?\.\d+)", re.I)
_EFFECT = re.compile(
    r"\b(OR|HR|RR|IRR|aOR|aHR|odds\s+ratio|hazard\s+ratio|risk\s+ratio|relative\s+risk|mean\s+difference|MD|SMD)\b"
    r"\s*(?:=|of|:)?\s*(-?\d+(?:\.\d+)?)\s*"
    r"(?:[（(]\s*(?:95\s*%\s*(?:CI|confidence\s+interval)\s*[,:;]?\s*)?(-?\d+(?:\.\d+)?)\s*(?:to|,|;|\u2013|\u2014|-)\s*(-?\d+(?:\.\d+)?)\s*[）)])?",
    re.I,
)
_CI = re.compile(
    r"(?:95\s*%\s*(?:CI|confidence\s+interval)|CI|confidence\s+interval)\s*[,:;=]?\s*[\[(]?\s*"
    r"(-?\d+(?:\.\d+)?)\s*(?:to|,|;|\u2013|\u2014|-)\s*(-?\d+(?:\.\d+)?)\s*[\])]?",
    re.I,
)
_MEAN_SD = re.compile(r"(?<![\d.])(-?\d+(?:\.\d+)?)\s*(?:\u00b1|\+/-|\+-)\s*(\d+(?:\.\d+)?)")
_MEAN_SD2 = re.compile(r"\bmean\s*(?:of)?\s*(-?\d+(?:\.\d+)?)\s*[（(]\s*(?:SD|s\.d\.)\s*=?\s*(\d+(?:\.\d+)?)\s*[）)]", re.I)
_N_EQ = re.compile(r"(?<![A-Za-z0-9])N\s*[=:]\s*(\d{1,7})")
_n_EQ = re.compile(r"(?<![A-Za-z0-9])n\s*[=:]\s*(\d{1,7})")
_TOTAL_PHRASE = re.compile(
    r"(?:a\s+total\s+of|total\s+of|included|enrolled|recruited|analy[sz]ed|comprising|consisting\s+of|involving)\s+"
    r"(\d{1,6})\s+(participants?|patients?|subjects?|adults?|children|women|men|mice|rats|samples?|records?|individuals?|cases?|respondents?)",
    re.I,
)
_COUNT_PHRASE = re.compile(
    r"(\d{1,6})\s+(participants?|patients?|subjects?|adults?|children|women|men|mice|rats|samples?|records?|individuals?|cases?|respondents?)\b",
    re.I,
)
_COMBO = re.compile(
    r"(?<![\d.])(\d{1,6})\s*(?:of|/|out\s+of)\s*(\d{1,6})\s*"
    r"(?:participants?|patients?|subjects?|adults?|children|women|men|cases?|individuals?|respondents?)?\s*"
    r"[（(]\s*(\d{1,3}(?:\.\d+)?)\s*%\s*[）)]",
    re.I,
)
_FRACTION = re.compile(r"(?<![\d.])(\d{1,6})\s*(?:/|of|out\s+of)\s*(\d{1,6})(?![\d.%])", re.I)
_PERCENT = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d+)?)\s*(?:%|\uff05|percent\b)(?!\s*(?:CI|confidence|level)\b)", re.I)

_NEG_SIG = re.compile(
    r"\b(no\s+(?:statistically\s+)?significant|not\s+(?:statistically\s+)?significant|non[- ]?significant|nonsignificant|"
    r"no\s+statistically\s+significant|without\s+significant|failed\s+to\s+reach\s+significance|"
    r"did\s+not\s+reach\s+(?:statistical\s+)?significance|not\s+reach\s+significance|"
    r"not\s+significantly\s+(?:different|differ|higher|lower|associated|greater|increased|decreased|reduced|improved|"
    r"change[ds]?|affect\w*|alter\w*|shift\w*|respond\w*)|"
    r"(?:did|does|do|was|were)\s+not\s+(?:differ|change|improve|increase|decrease|reduce|affect|alter|shift|respond)\w*\s+significantly|"
    r"marginally\s+significant|borderline\s+significant)\b",
    re.I,
)
_POS_SIG = re.compile(
    r"\b(statistically\s+significant(?:ly)?|"
    r"significantly\s+(?:higher|lower|greater|increased|decreased|reduced|improved|better|worse|associated|correlated|more|less|different)|"
    r"significant\s+(?:increase|decrease|reduction|improvement|difference|association|effect|benefit|correlation)|"
    r"significantly\s+(?:improved|reduced|increased))\b",
    re.I,
)
_NEG_SIG_ZH = re.compile(r"(?:无|未见|没有|未达|不)\s*显著|显著性差异无|差异无统计学意义|无统计学意义")
_POS_SIG_ZH = re.compile(r"显著(?:提高|降低|增加|减少|改善|差异|相关|升高|下降)|差异显著|具有统计学意义")
_CHANGE_WORDS = re.compile(r"increas|decreas|reduc|improv|change|higher|lower|fold|by\s+\d|increase|增长|下降|增加|减少|提高|降低|倍", re.I)
_TOTAL_CUES = re.compile(r"\b(total|enrolled|included|recruited|analy[sz]ed|received|participated|were\s+included|study\s+population|cohort\s+of)\b|共|纳入|总计|入组", re.I)
_GROUP_CUES = re.compile(r"\b(arm|group|subgroup|treatment|control|placebo|stratum|site|center|centre|respectively)\b|组|分别|亚组", re.I)
_PCT_CHANGE_RE = re.compile(r"\b(by|increas\w*|decreas\w*|reduc\w*|declin\w*|rise|rose|improv\w*|higher|lower|greater|elevat\w*)\b|提高|降低|减少|增加", re.I)
_PCT_INCIDENCE_RE = re.compile(r"\b(occurred|occurrence|incidence|reported|experienced|prevalence|rate\s+was|patients|participants)\b|发生|例", re.I)


def _pct_kind(text: str) -> str:
    if _PCT_CHANGE_RE.search(text or ""):
        return "change"
    if _PCT_INCIDENCE_RE.search(text or ""):
        return "incidence"
    return "plain"


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _canon_float(v):
    if v is None:
        return ""
    s = f"{float(v):.10f}".rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def _norm_cmp(cmp):
    m = {"==": "=", "\u2264": "<=", "\u2265": ">="}.get(cmp, cmp)
    return m


def extract_quantities(text: str):
    """Extract quantities from one sentence/passage. Offsets are relative to text."""
    text = text or ""
    out = []
    used = []

    def taken(s, e):
        for a, b in used:
            if s < b and e > a:
                return True
        return False

    def add(q, s, e, mark=True):
        if s < 0 or e > len(text) or e <= s:
            return
        if taken(s, e):
            return
        q["start"] = s
        q["end"] = e
        q["raw"] = text[s:e]
        out.append(q)
        if mark:
            used.append((s, e))

    for m in _ALPHA.finditer(text):
        v = _f(m.group(1))
        if v is None:
            continue
        add({"class": "alpha", "value": v, "comparator": "=", "canonical": ["alpha:" + _canon_float(v)]}, m.start(), m.end(), mark=False)

    for m in _PVALUE.finditer(text):
        cmp = _norm_cmp(m.group(1))
        v = _f(m.group(2))
        if v is None:
            continue
        add({"class": "pvalue", "value": v, "comparator": cmp, "canonical": [f"p{cmp}{_canon_float(v)}"], "display": f"p {cmp} {_canon_float(v)}"},
            m.start(), m.end())

    for m in _EFFECT.finditer(text):
        label = m.group(1)
        v = _f(m.group(2))
        if v is None:
            continue
        ratio = label.upper() in ("OR", "HR", "RR", "IRR", "AOR", "AHR") or bool(re.search(r"odds|hazard|risk|relative", label, re.I))
        q = {"class": "effect", "label": label, "effect_type": "ratio" if ratio else "difference", "value": v,
             "canonical": [f"effect:{_canon_float(v)}"]}
        if m.group(3) is not None and m.group(4) is not None:
            lo, hi = _f(m.group(3)), _f(m.group(4))
            q["ci_low"] = lo
            q["ci_high"] = hi
            q["ci_explicit"] = True
        add(q, m.start(), m.end())

    for m in _CI.finditer(text):
        lo, hi = _f(m.group(1)), _f(m.group(2))
        if lo is None or hi is None:
            continue
        add({"class": "ci", "ci_low": lo, "ci_high": hi, "canonical": [f"ci:{_canon_float(lo)}:{_canon_float(hi)}"]}, m.start(), m.end())

    for rx in (_MEAN_SD, _MEAN_SD2):
        for m in rx.finditer(text):
            mean, sd = _f(m.group(1)), _f(m.group(2))
            if mean is None or sd is None:
                continue
            add({"class": "mean_sd", "mean": mean, "sd": sd, "value": mean,
                 "canonical": [f"mean_sd:{_canon_float(mean)}:{_canon_float(sd)}"]}, m.start(), m.end())

    for m in _N_EQ.finditer(text):
        add({"class": "sample_size", "value": int(m.group(1)), "letter": "N", "role": "total", "unit": "participants",
             "canonical": [f"n:{int(m.group(1))}"]}, m.start(), m.end())

    for m in _n_EQ.finditer(text):
        add({"class": "sample_size", "value": int(m.group(1)), "letter": "n", "role": "count", "unit": "participants",
             "canonical": [f"n:{int(m.group(1))}"]}, m.start(), m.end())

    # count+percent combos and fractions are consumed before plain count phrases
    # so that "38 of 100 participants (42%)" is not split into separate count/percent items
    for m in _COMBO.finditer(text):
        num, den, pct = int(m.group(1)), int(m.group(2)), _f(m.group(3))
        dec = len(m.group(3).split(".")[1]) if "." in m.group(3) else 0
        add({"class": "combo_count_percent", "numerator": num, "denominator": den, "pct": pct, "pct_decimals": dec,
             "canonical": [f"fraction:{num}/{den}", f"percent:{_canon_float(pct)}"]}, m.start(), m.end())

    for m in _FRACTION.finditer(text):
        num, den = int(m.group(1)), int(m.group(2))
        if 1900 <= num <= 2100 and 1900 <= den <= 2100:
            continue
        if re.match(r"\s*(?:/|of|out\s+of)", m.group(0), re.I) and den == 0:
            continue
        add({"class": "fraction", "numerator": num, "denominator": den, "canonical": [f"fraction:{num}/{den}"]}, m.start(), m.end())

    for m in _TOTAL_PHRASE.finditer(text):
        add({"class": "sample_size", "value": int(m.group(1)), "letter": "phrase", "role": "total", "unit": m.group(2).lower(),
             "canonical": [f"n:{int(m.group(1))}"]}, m.start(), m.end())

    for m in _COUNT_PHRASE.finditer(text):
        val = int(m.group(1))
        add({"class": "count", "value": val, "unit": m.group(2).lower(), "role": "count", "canonical": [f"count:{val}"]},
            m.start(), m.end())

    for m in _PERCENT.finditer(text):
        v = _f(m.group(1))
        if v is None:
            continue
        dec = len(m.group(1).split(".")[1]) if "." in m.group(1) else 0
        add({"class": "percent", "value": v, "decimals": dec, "unit": "percent",
             "canonical": [f"percent:{_canon_float(v)}"]}, m.start(), m.end())

    out.sort(key=lambda q: (q["start"], q["end"]))
    return out


def statement_features(text: str):
    text = text or ""
    recs = []
    for rx, kind in ((_NEG_SIG, "negative"), (_POS_SIG, "positive"), (_NEG_SIG_ZH, "negative"), (_POS_SIG_ZH, "positive")):
        for m in rx.finditer(text):
            recs.append({"kind": kind, "raw": m.group(0), "start": m.start(), "end": m.end()})
    recs.sort(key=lambda r: r["start"])
    # resolve overlap: negative wins when spans overlap (e.g., "no significant")
    kept = []
    for r in recs:
        if kept and r["start"] < kept[-1]["end"]:
            if r["kind"] == "negative" and kept[-1]["kind"] == "positive":
                kept[-1] = r
            continue
        kept.append(r)
    borderline = []
    for r in kept:
        if re.search(r"marginally|borderline|边缘|趋势", r["raw"], re.I):
            borderline.append(r)
    return {"statements": kept, "kinds": sorted({r["kind"] for r in kept}), "borderline": bool(borderline),
            "positive": any(r["kind"] == "positive" for r in kept),
            "negative": any(r["kind"] == "negative" for r in kept)}


def p_side(value, comparator, alpha):
    cmp = _norm_cmp(comparator or "=")
    if value is None:
        return "ambiguous"
    if cmp == "=":
        if abs(value - alpha) < 1e-9:
            return "borderline"
        return "sig" if value < alpha else "non"
    if cmp in ("<", "<="):
        if value <= alpha:
            return "sig"
        return "ambiguous"
    if cmp in (">", ">="):
        return "non"
    return "ambiguous"


def _apply_roles(sentence):
    qs = sentence.get("quantities", [])
    n_small = sum(1 for q in qs if q["class"] == "sample_size" and q.get("letter") == "n")
    total_cue = bool(_TOTAL_CUES.search(sentence.get("quote", "")))
    group_cue = bool(_GROUP_CUES.search(sentence.get("quote", "")))
    for q in qs:
        if q["class"] != "sample_size":
            continue
        if q.get("letter") == "N" or q.get("letter") == "phrase":
            q["role"] = "total"
        elif q.get("letter") == "n":
            if n_small >= 2 or group_cue:
                q["role"] = "subgroup"
            elif sentence.get("section_kind") == "abstract" or total_cue:
                q["role"] = "total"
            else:
                q["role"] = "count"


def annotate(bundle, segs):
    """Attach quantities and significance statements to manuscript sentences."""
    alpha = 0.05
    alpha_src = None
    manuscript_docs = [d for d in bundle["docs"] if d["role"] in ("manuscript", "extra")]
    full_text = "\n".join(d["text"] for d in manuscript_docs)
    m = _ALPHA.search(full_text)
    if m:
        v = _f(m.group(1))
        if v is not None and 0 < v <= 0.2:
            alpha = v
            alpha_src = m.group(0).strip()
    sentences = []
    for doc in manuscript_docs:
        seg = segs.get(doc["name"])
        if seg is None:
            continue
        for s in seg["sentences"]:
            if s["section_kind"] == "references":
                s["quantities"] = []
                s["statements"] = statement_features("")
                continue
            s["quantities"] = extract_quantities(s["quote"])
            s["statements"] = statement_features(s["quote"])
            _apply_roles(s)
            sentences.append(s)
    return {"alpha": alpha, "alpha_source": alpha_src, "sentences": sentences,
            "by_sid": {s["sid"]: s for s in sentences}}


def _tol(dec_a, dec_b):
    d = max(dec_a, dec_b)
    return 0.5 * (10 ** (-d)) + 0.01


def _tokens_seq(text):
    return content_tokens(text)


def _pair_similarity(A, B):
    sa, sb = A["tok_set"], B["tok_set"]
    shared = sa & sb
    if len(shared) < 2:
        return None
    overlap = len(shared) / min(len(sa), len(sb))
    jac = len(shared) / len(sa | sb)
    ba = set(zip(A["tok_seq"], A["tok_seq"][1:]))
    bb = set(zip(B["tok_seq"], B["tok_seq"][1:]))
    shared_bigram = bool(ba & bb)
    if shared_bigram or overlap >= 0.35 or (jac >= 0.18 and len(shared) >= 2) or (len(shared) >= 3 and overlap >= 0.25):
        return {"shared_tokens": sorted(shared), "overlap": round(overlap, 3), "jaccard": round(jac, 3),
                "shared_bigram": shared_bigram}
    return None


def _ev_from_loc(loc, quote, kind="manuscript", note=None):
    return evidence_item(loc, quote, kind=kind, note=note)


def run_checks(bundle, segs, info):
    """Run local and cross-section numeric consistency checks. Returns findings/checks."""
    alpha = info["alpha"]
    findings = []
    checks = []
    sentences = info["sentences"]
    manuscript_docs = [d for d in bundle["docs"] if d["role"] == "manuscript"]
    if not manuscript_docs:
        manuscript_docs = [d for d in bundle["docs"] if d["role"] == "extra"]
    manuscript_names = {d["name"] for d in manuscript_docs}

    def add_check(rule_id, ok, detail, sid=None, pair=None):
        checks.append({"id": f"K{len(checks) + 1:03d}", "rule_id": rule_id, "status": "pass" if ok else "fail",
                       "detail": detail, "sentence": sid, "pair": pair})

    # ---------------- local sentence checks ----------------
    for s in sentences:
        qs = s["quantities"]
        st = s["statements"]
        loc = s["loc"]
        quote = s["quote"]

        pvals = [q for q in qs if q["class"] == "pvalue"]
        cval = [q for q in qs if q["class"] in ("ci", "effect")]
        effects = [q for q in qs if q["class"] == "effect"]
        cis = [q for q in qs if q["class"] == "ci"]

        # T06 impossible p value
        for p in pvals:
            bad = (p["comparator"] == "=" and p["value"] <= 0.0) or (p["comparator"] in ("<", "<=") and p["value"] <= 0.0)
            add_check("T06", not bad, f"p {p['comparator']} {p['value']} at {s['locator']}", sid=s["sid"])
            if bad:
                findings.append(make_finding(
                    "T06", "statistical_report", "fact_error", "minor",
                    "Impossible p-value reported",
                    loc, quote,
                    f"The sentence reports '{p['display']}'. A p-value of exactly 0 (or p < 0) cannot occur; report the numerical bound instead (for example p < 0.001).",
                    f"Replace '{p['raw']}' with a valid bound such as 'p < 0.001' and confirm the value in the analysis output.",
                    confidence="high", status="issue", claim=quote,
                    key_extra=f"p:{p['raw']}",
                ))

        # T07 CI order
        for c in cis:
            bad = c["ci_low"] > c["ci_high"]
            add_check("T07", not bad, f"CI {c['ci_low']} to {c['ci_high']} at {s['locator']}", sid=s["sid"])
            if bad:
                findings.append(make_finding(
                    "T07", "statistical_report", "fact_error", "major",
                    "Confidence interval bounds are reversed",
                    loc, quote,
                    f"The interval is written as {c['ci_low']} to {c['ci_high']}; the lower bound exceeds the upper bound.",
                    "Correct the interval order or re-extract the interval from the analysis output.",
                    confidence="high", status="issue", claim=quote, key_extra=f"ci:{c['raw']}",
                ))

        # T16 / T05 effect validity and CI containment
        for ef in effects:
            ratio = ef.get("effect_type") == "ratio"
            if ratio and (ef["value"] <= 0 or ("ci_low" in ef and ef["ci_low"] <= 0)):
                add_check("T16", False, f"invalid ratio effect {ef['raw']} at {s['locator']}", sid=s["sid"])
                findings.append(make_finding(
                    "T16", "statistical_report", "fact_error", "major",
                    "Invalid ratio effect estimate",
                    loc, quote,
                    f"'{ef['raw']}' reports a ratio-type estimate ({ef.get('label', 'effect')}) with a non-positive value or lower bound, which is not a valid ratio measure.",
                    "Recheck the effect estimate and its confidence limits; ratios must be positive.",
                    confidence="high", status="issue", claim=quote, key_extra=f"eff:{ef['raw']}",
                ))
            if "ci_low" in ef and "ci_high" in ef:
                lo, hi = ef["ci_low"], ef["ci_high"]
                inside = lo - 1e-9 <= ef["value"] <= hi + 1e-9
                add_check("T05", inside, f"effect {ef['value']} within CI [{lo}, {hi}] at {s['locator']}", sid=s["sid"])
                if not inside:
                    findings.append(make_finding(
                        "T05", "statistical_report", "fact_error", "major",
                        "Effect estimate lies outside its confidence interval",
                        loc, quote,
                        f"The reported estimate {ef['value']} is outside its own interval [{lo}, {hi}] in '{ef['raw']}'.",
                        "Recheck the estimate and interval; one of the numbers is inconsistent with the other.",
                        confidence="high", status="issue", claim=quote, key_extra=f"out:{ef['raw']}",
                    ))

        # T05 for a bare effect estimate next to a single confidence interval in the same sentence
        if len(cis) == 1:
            c = cis[0]
            lo, hi = c["ci_low"], c["ci_high"]
            for ef in effects:
                if "ci_low" in ef:
                    continue
                inside = lo - 1e-9 <= ef["value"] <= hi + 1e-9
                add_check("T05", inside, f"effect {ef['value']} within CI [{lo}, {hi}] at {s['locator']}", sid=s["sid"])
                if not inside:
                    findings.append(make_finding(
                        "T05", "statistical_report", "fact_error", "major",
                        "Effect estimate lies outside its confidence interval",
                        loc, quote,
                        f"The reported estimate {ef['value']} ({ef.get('label', 'effect')}) is outside the confidence interval {lo} to {hi} reported in the same sentence.",
                        "Recheck the estimate and interval; one of the numbers is inconsistent with the other.",
                        confidence="high", status="issue", claim=quote, key_extra=f"out:{ef['raw']}:{c['raw']}",
                    ))

        # T04 CI vs significance statement
        sig_present = st["positive"] or st["negative"]
        if sig_present:
            pairs_ci = []
            for ef in effects:
                if "ci_low" in ef and "ci_high" in ef:
                    pairs_ci.append((ef, ef.get("effect_type", "difference")))
            for c in cis:
                ratio_hint = bool(re.search(r"\b(OR|HR|RR|IRR|odds|hazard|risk)\b", quote, re.I))
                pairs_ci.append((c, "ratio" if ratio_hint else "difference"))
            if not pairs_ci and effects:
                for ef in effects:
                    pairs_ci.append((ef, ef.get("effect_type", "difference")))
            for obj, etype in pairs_ci:
                if "ci_low" not in obj or "ci_high" not in obj:
                    continue
                lo, hi = obj["ci_low"], obj["ci_high"]
                null = 1.0 if etype == "ratio" else 0.0
                includes_null = lo - 1e-9 <= null <= hi + 1e-9
                bad = (st["positive"] and includes_null) or (st["negative"] and not includes_null)
                add_check("T04", not bad, f"CI [{lo}, {hi}] vs significance ({'positive' if st['positive'] else 'negative'}) at {s['locator']}", sid=s["sid"])
                if bad:
                    if st["positive"] and includes_null:
                        reason = f"The sentence calls the result significant, but the interval {lo} to {hi} includes the null value {null:g}."
                    else:
                        reason = f"The sentence reports no significant effect, but the interval {lo} to {hi} excludes the null value {null:g}."
                    findings.append(make_finding(
                        "T04", "statistical_report", "fact_error", "major",
                        "Significance wording conflicts with the confidence interval",
                        loc, quote, reason,
                        "Align the significance wording with the interval, or report the correct confidence interval.",
                        confidence="high", status="issue", claim=quote, key_extra=f"ci:{lo}:{hi}:{'pos' if st['positive'] else 'neg'}",
                    ))

        # T02 p-value vs significance wording; T15 borderline
        for p in pvals:
            side = p_side(p["value"], p["comparator"], alpha)
            if st["positive"] or st["negative"]:
                if st["borderline"]:
                    continue
                if side == "borderline":
                    add_check("T15", False, f"p at alpha boundary at {s['locator']}", sid=s["sid"])
                    findings.append(make_finding(
                        "T15", "statistical_report", "insufficient_evidence", "minor",
                        "p-value sits exactly on the significance threshold",
                        loc, quote,
                        f"'{p['display']}' equals the threshold {alpha:g}; whether the result is significant depends on the pre-specified rule.",
                        "State the pre-specified alpha and whether the result met it at the threshold.",
                        confidence="medium", status="needs_review", requires_review=True, claim=quote, key_extra=f"border:{p['raw']}",
                    ))
                    continue
                bad = (st["positive"] and side == "non") or (st["negative"] and side == "sig") or \
                      (st["positive"] and side == "ambiguous" and p["comparator"] in (">", ">=")) or \
                      (st["negative"] and side == "ambiguous" and p["comparator"] in ("<", "<=") and p["value"] <= alpha)
                if st["negative"] and side == "ambiguous" and p["comparator"] in ("<", "<=") and p["value"] > alpha:
                    add_check("T15", False, f"non-significant wording with p {p['comparator']} {p['value']} at {s['locator']}", sid=s["sid"])
                    findings.append(make_finding(
                        "T15", "statistical_report", "insufficient_evidence", "minor",
                        "Non-significance wording does not follow from the reported bound",
                        loc, quote,
                        f"The sentence says the result was not significant but only reports '{p['display']}', which does not exclude a value below {alpha:g}.",
                        "Report the exact p-value or explain the decision rule.",
                        confidence="medium", status="needs_review", requires_review=True, claim=quote, key_extra=f"nsbound:{p['raw']}",
                    ))
                    continue
                add_check("T02", not bad, f"significance wording vs '{p['display']}' (alpha={alpha:g}) at {s['locator']}", sid=s["sid"])
                if bad:
                    word = "significant" if st["positive"] else "not significant"
                    findings.append(make_finding(
                        "T02", "statistical_report", "fact_error", "major",
                        "Significance wording conflicts with the reported p-value",
                        loc, quote,
                        f"The sentence calls the result {word} while reporting '{p['display']}' with alpha {alpha:g} (side={side}).",
                        "Make the wording match the test result, or correct the p-value.",
                        confidence="high", status="issue", claim=quote, key_extra=f"sig:{p['raw']}:{word}",
                    ))
                elif p["comparator"] in ("<", "<=") and p["value"] <= alpha and st["positive"]:
                    pass
        # T08 / T09 / T10 / T17 local
        for q in qs:
            if q["class"] in ("combo_count_percent", "fraction"):
                num, den = q["numerator"], q["denominator"]
                bad = den <= 0 or num > den
                add_check("T08", not bad, f"fraction {num}/{den} at {s['locator']}", sid=s["sid"])
                if bad:
                    findings.append(make_finding(
                        "T08", "statistical_report", "fact_error", "major",
                        "Fraction numerator exceeds denominator",
                        loc, quote,
                        f"'{q['raw']}' reports {num} out of {den}, which is impossible for a subset proportion.",
                        "Recheck the numerator and denominator (and whether the denominator is a complete count).",
                        confidence="high", status="issue", claim=quote, key_extra=f"frac:{q['raw']}",
                    ))
                if q["class"] == "combo_count_percent" and not bad:
                    expected = (num / den * 100.0) if den else 0.0
                    tol = 0.5 * 10 ** (-q.get("pct_decimals", 0)) + 0.01
                    diff = abs(expected - (q["pct"] or 0.0))
                    ok = diff <= tol
                    add_check("T09", ok, f"{num}/{den} = {expected:.2f}% vs reported {q['pct']}% at {s['locator']}", sid=s["sid"])
                    if not ok:
                        findings.append(make_finding(
                            "T09", "statistical_report", "fact_error", "major",
                            "Count and percentage do not agree",
                            loc, quote,
                            f"'{q['raw']}' reports {num} of {den} as {q['pct']}%, but {num}/{den} = {expected:.1f}%.",
                            "Correct the count, denominator or percentage so the three agree.",
                            confidence="high", status="issue", claim=quote, key_extra=f"cp:{num}/{den}:{q['pct']}",
                        ))
            if q["class"] == "percent":
                impossible = q["value"] > 100 and not _CHANGE_WORDS.search(quote)
                add_check("T10", not impossible, f"percent {q['value']}% at {s['locator']}", sid=s["sid"])
                if impossible:
                    findings.append(make_finding(
                        "T10", "statistical_report", "fact_error", "major",
                        "Percentage exceeds 100% without a change context",
                        loc, quote,
                        f"'{q['raw']}' exceeds 100% in a sentence that does not describe a relative change.",
                        "Recheck the percentage; values above 100% are only valid for relative changes (clearly worded as such).",
                        confidence="high", status="issue", claim=quote, key_extra=f"pct:{q['raw']}",
                    ))
        # T17 subgroup/total within sentence
        totals = [q for q in qs if q["class"] == "sample_size" and q.get("role") == "total"]
        subs = [q for q in qs if q["class"] == "sample_size" and q.get("role") in ("subgroup", "count") and q.get("letter") in ("n", "N")]
        if totals:
            total = totals[0]["value"]
            bad_sub = [q for q in subs if q["value"] > total]
            sum_bad = len(subs) >= 2 and sum(q["value"] for q in subs) > total
            bad = bool(bad_sub) or sum_bad
            if subs:
                add_check("T17", not bad, f"subgroup counts vs total N={total} at {s['locator']}", sid=s["sid"])
            if bad:
                detail = ", ".join(str(q["value"]) for q in bad_sub) if bad_sub else f"sum {sum(q['value'] for q in subs)}"
                findings.append(make_finding(
                    "T17", "statistical_report", "fact_error", "major",
                    "Subgroup counts exceed the stated total sample size",
                    loc, quote,
                    f"The sentence states a total of {total} but the group count(s) {detail} exceed it.",
                    "Recheck the group sizes and the total N; the parts cannot exceed the whole.",
                    confidence="high", status="issue", claim=quote, key_extra=f"sub:{total}",
                ))

    # ---------------- sample-size totals across sections ----------------
    totals_by_section = {}
    for s in sentences:
        if s["doc"] not in manuscript_names:
            continue
        sk = s["section_kind"]
        if sk not in ("abstract", "methods", "results"):
            continue
        for q in s["quantities"]:
            if q["class"] == "sample_size" and q.get("role") == "total":
                totals_by_section.setdefault(sk, []).append((q["value"], s))
    def first_total(section):
        items = totals_by_section.get(section, [])
        return items[0] if items else None

    def add_t01(sec_a, sec_b, a_item, b_item):
        va, sa = a_item
        vb, sb = b_item
        if va == vb:
            add_check("T01", True, f"N({sec_a})={va} == N({sec_b})={vb}", sid=sa["sid"], pair=(sa["sid"], sb["sid"]))
            return
        add_check("T01", False, f"N({sec_a})={va} != N({sec_b})={vb}", sid=sa["sid"], pair=(sa["sid"], sb["sid"]))
        loc_s, other_s = sa, sb
        findings.append(make_finding(
            "T01", "statistical_report", "fact_error", "major",
            "Sample size differs between sections",
            loc_s["loc"], loc_s["quote"],
            f"{sec_a.capitalize()} reports N = {va} ('{sa['quote']}'), while {sec_b} reports N = {vb} ('{sb['quote']}').",
            "Reconcile the analyzed sample size across Abstract, Methods and Results (and table captions); state exclusions explicitly.",
            confidence="high", status="issue", claim=loc_s["quote"],
            evidence=[_ev_from_loc(other_s["loc"], other_s["quote"], note=f"{sec_b} report")],
            key_extra=f"{sec_a}:{va}->{sec_b}:{vb}",
        ))

    abs_t, meth_t, res_t = first_total("abstract"), first_total("methods"), first_total("results")
    if abs_t and meth_t:
        if abs_t[0] != meth_t[0]:
            add_t01("abstract", "methods", abs_t, meth_t)
        else:
            add_check("T01", True, f"N(abstract)={abs_t[0]} == N(methods)={meth_t[0]}", sid=abs_t[1]["sid"], pair=(abs_t[1]["sid"], meth_t[1]["sid"]))
    if abs_t and res_t and abs_t[0] != res_t[0]:
        # when Methods and Results agree with each other, the single Abstract-vs-body discrepancy is already captured
        if not (meth_t and res_t[0] == meth_t[0]):
            add_t01("abstract", "results", abs_t, res_t)
        else:
            add_check("T01", True, f"N(results)={res_t[0]} == N(methods)={meth_t[0]}", sid=res_t[1]["sid"], pair=(res_t[1]["sid"], meth_t[1]["sid"]))
    if meth_t and res_t and meth_t[0] != res_t[0]:
        add_t01("methods", "results", meth_t, res_t)

    # ---------------- cross-section sentence pairing ----------------
    profiles = []
    for s in sentences:
        if s["doc"] not in manuscript_names:
            continue
        seq = _tokens_seq(s["quote"])
        prof = {"s": s, "tok_seq": seq, "tok_set": set(seq), "section_kind": s["section_kind"],
                "pvals": [q for q in s["quantities"] if q["class"] == "pvalue"],
                "percents": [q for q in s["quantities"] if q["class"] == "percent"],
                "effects": [q for q in s["quantities"] if q["class"] == "effect"],
                "means": [q for q in s["quantities"] if q["class"] == "mean_sd"],
                "st": s["statements"]}
        if not (prof["pvals"] or prof["percents"] or prof["effects"] or prof["means"] or prof["st"]["statements"]):
            continue
        profiles.append(prof)

    A_profiles = [p for p in profiles if p["section_kind"] in ("abstract", "conclusion")]
    B_profiles = [p for p in profiles if p["section_kind"] in ("results", "methods", "discussion")]
    mismatch_sids = set()
    A02_checked = set()

    for A in A_profiles:
        for B in B_profiles:
            if A["s"]["doc"] != B["s"]["doc"]:
                continue  # pairing within a document; cross-file abstract/body is handled by totals only
            sim = _pair_similarity(A, B)
            if sim is None:
                continue
            sa, sb = A["s"], B["s"]
            pair_key = (sa["sid"], sb["sid"])
            detail_base = f"pair {sa['locator']} <-> {sb['locator']} shared={sim['shared_tokens']}"

            # ---- T18 / T03 / T19 p-value and significance ----
            pa, pb = A["pvals"], B["pvals"]
            st_a, st_b = A["st"], B["st"]
            side_a_word = "positive" if st_a["positive"] else ("negative" if st_a["negative"] else None)
            side_b_word = "positive" if st_b["positive"] else ("negative" if st_b["negative"] else None)
            pside_a = p_side(pa[0]["value"], pa[0]["comparator"], alpha) if pa else None
            pside_b = p_side(pb[0]["value"], pb[0]["comparator"], alpha) if pb else None
            effective_a = "sig" if (side_a_word == "positive" or pside_a == "sig") else ("non" if (side_a_word == "negative" or pside_a == "non") else None)
            effective_b = "sig" if (side_b_word == "positive" or pside_b == "sig") else ("non" if (side_b_word == "negative" or pside_b == "non") else None)
            if (pa or pb or st_a["statements"] or st_b["statements"]) and (effective_a in ("sig", "non") and effective_b in ("sig", "non")):
                if effective_a != effective_b:
                    mismatch_sids.add(sa["sid"])
                    add_check("T18", False, f"significance conflict across sections: {detail_base}", sid=sa["sid"], pair=pair_key)
                    detail_vals = []
                    if pa:
                        detail_vals.append(f"{sa['section']} p {pa[0]['comparator']} {_canon_float(pa[0]['value'])}")
                    if pb:
                        detail_vals.append(f"{sb['section']} p {pb[0]['comparator']} {_canon_float(pb[0]['value'])}")
                    findings.append(make_finding(
                        "T18", "statistical_report", "fact_error", "major",
                        "Significance conclusion differs between sections",
                        sa["loc"], sa["quote"],
                        f"{sa['section']} indicates a {'significant' if effective_a == 'sig' else 'non-significant'} result ('{sa['quote']}'), "
                        f"but the matched {sb['section']} sentence indicates the opposite ('{sb['quote']}'). Values: {'; '.join(detail_vals) or 'wording only'}. Shared topic tokens: {', '.join(sim['shared_tokens'][:8])}.",
                        f"Reconcile the Abstract/{sa['section']} statement with the full {sb['section']} result; report the same endpoint, model and p-value in both places.",
                        confidence="medium" if not (pa and pb) else "high", status="issue", claim=sa["quote"],
                        evidence=[_ev_from_loc(sb["loc"], sb["quote"], note=f"matched {sb['section']} sentence")],
                        key_extra=f"{sa['sid']}:{sb['sid']}:T18",
                    ))
                elif pa and pb:
                    vals_a = {(q["comparator"], _canon_float(q["value"])) for q in pa}
                    vals_b = {(q["comparator"], _canon_float(q["value"])) for q in pb}
                    reported_elsewhere = any(
                        P["s"]["doc"] == sa["doc"] and P["section_kind"] == sb["section_kind"]
                        and P["s"]["sid"] != sb["sid"]
                        and any((q["comparator"], _canon_float(q["value"])) in vals_a for q in P["pvals"])
                        for P in B_profiles
                    )
                    if not (vals_a & vals_b) and not reported_elsewhere:
                        add_check("T03", False, f"p-values differ across sections: {detail_base}", sid=sa["sid"], pair=pair_key)
                        findings.append(make_finding(
                            "T03", "statistical_report", "insufficient_evidence", "minor",
                            "p-value differs between sections for the same topic",
                            sa["loc"], sa["quote"],
                            f"{sa['section']} reports '{pa[0]['display']}' while the matched {sb['section']} sentence reports '{pb[0]['display']}' (same conclusion side but different values).",
                            "Confirm whether these are the same test/endpoint; report one consistent p-value or label different analyses explicitly.",
                            confidence="medium", status="needs_review", requires_review=True, claim=sa["quote"],
                            evidence=[_ev_from_loc(sb["loc"], sb["quote"], note=f"matched {sb['section']} sentence")],
                            key_extra=f"{sa['sid']}:{sb['sid']}:T03",
                        ))
                    elif reported_elsewhere:
                        add_check("T03", True, f"p-values reported elsewhere in {sb['section']}: {detail_base}", sid=sa["sid"], pair=pair_key)
                    else:
                        add_check("T03", True, f"p-values consistent {detail_base}", sid=sa["sid"], pair=pair_key)
                else:
                    add_check("T03", True, f"no numeric p comparison needed {detail_base}", sid=sa["sid"], pair=pair_key)
            else:
                # T19: abstract claims significance, matched results give neither p nor statement.
                # Traceable only when another Results sentence reports the SAME abstract p-value pair,
                # or (abstract has no numeric p) a topically overlapping Results sentence is significant.
                pa_pairs = {(q["comparator"], _canon_float(q["value"])) for q in pa}
                sa_toks = set(A["tok_set"]) | set(B["tok_set"])
                traceable = False
                for P in B_profiles:
                    if P["s"]["doc"] != sa["doc"] or P["section_kind"] != "results" or P["s"]["sid"] == sb["sid"]:
                        continue
                    sig_here = bool(P["st"]["positive"] or P["st"]["statements"]
                                    or any(p_side(q["value"], q["comparator"], alpha) == "sig" for q in P["pvals"]))
                    if not sig_here:
                        continue
                    same_p = bool(pa_pairs) and any((q["comparator"], _canon_float(q["value"])) in pa_pairs for q in P["pvals"])
                    same_topic = len(P["tok_set"] & sa_toks) >= 2
                    if same_p or (not pa_pairs and same_topic):
                        traceable = True
                        break
                if A["section_kind"] == "abstract" and effective_a == "sig" and B["section_kind"] == "results" \
                        and not pb and not st_b["statements"] and (pa or st_a["positive"]) \
                        and sa["sid"] not in mismatch_sids and not traceable:
                    add_check("T19", False, f"abstract significance not traceable in matched results: {detail_base}", sid=sa["sid"], pair=pair_key)
                    findings.append(make_finding(
                        "T19", "statistical_report", "insufficient_evidence", "minor",
                        "Abstract significance claim is not traceable in the matched Results sentence",
                        sa["loc"], sa["quote"],
                        f"The Abstract states a significant result, but the matched Results sentence ('{sb['quote']}') reports neither a p-value nor a significance decision.",
                        "Report the supporting test statistic and p-value in Results, or soften the Abstract wording.",
                        confidence="low", status="needs_review", requires_review=True, claim=sa["quote"],
                        evidence=[_ev_from_loc(sb["loc"], sb["quote"], note="matched Results sentence")],
                        key_extra=f"{sa['sid']}:{sb['sid']}:T19",
                    ))

            # ---- T13 percentage mismatch ----
            pct_a, pct_b = A["percents"], B["percents"]
            if pct_a and pct_b:
                kind_a, kind_b = _pct_kind(sa["quote"]), _pct_kind(sb["quote"])
                pct_compatible = (kind_a == "change") == (kind_b == "change")
                if not pct_compatible:
                    pct_a, pct_b = [], []
            if pct_a and pct_b:
                matched_a, matched_b = set(), set()
                for i, qa in enumerate(pct_a):
                    for j, qb in enumerate(pct_b):
                        tol = _tol(qa.get("decimals", 0), qb.get("decimals", 0))
                        if abs(qa["value"] - qb["value"]) <= tol:
                            matched_a.add(i)
                            matched_b.add(j)
                            break
                rem_a = [qa for i, qa in enumerate(pct_a) if i not in matched_a]
                rem_b = [qb for j, qb in enumerate(pct_b) if j not in matched_b]
                if rem_a and rem_b and (sim["overlap"] >= 0.45 or sim["shared_bigram"] or len(rem_a) == len(rem_b)):
                    used_b = set()
                    for qa in rem_a:
                        best_j, best_diff = None, None
                        for j, qb in enumerate(rem_b):
                            if j in used_b:
                                continue
                            diff = abs(qa["value"] - qb["value"])
                            if best_diff is None or diff < best_diff:
                                best_j, best_diff = j, diff
                        if best_j is None:
                            continue
                        qb = rem_b[best_j]
                        tol = _tol(qa.get("decimals", 0), qb.get("decimals", 0))
                        if abs(qa["value"] - qb["value"]) > tol:
                            used_b.add(best_j)
                            mismatch_sids.add(sa["sid"])
                            add_check("T13", False, f"percentage mismatch {qa['value']}% vs {qb['value']}%: {detail_base}", sid=sa["sid"], pair=pair_key)
                            findings.append(make_finding(
                                "T13", "statistical_report", "fact_error", "major",
                                "Percentage differs between sections for the same topic",
                                sa["loc"], sa["quote"],
                                f"{sa['section']} reports {_fmt_num(qa['value'])}%, while the matched {sb['section']} sentence ('{sb['quote']}') reports {_fmt_num(qb['value'])}%. Shared topic tokens: {', '.join(sim['shared_tokens'][:8])}.",
                                "Reconcile the values across sections (same timepoint, denominator and analysis set) or state why they differ.",
                                confidence="medium", status="issue", claim=sa["quote"],
                                evidence=[_ev_from_loc(sb["loc"], sb["quote"], note=f"matched {sb['section']} sentence")],
                                key_extra=f"{sa['sid']}:{sb['sid']}:pct:{qa['value']}:{qb['value']}",
                            ))
                elif pct_a and pct_b and matched_a and matched_b:
                    add_check("T13", True, f"percentages consistent: {detail_base}", sid=sa["sid"], pair=pair_key)

            # ---- T20 effect / mean mismatch ----
            for cls, key_name in (("effect", "effects"), ("mean_sd", "means")):
                va = A[key_name]
                vb = B[key_name]
                if va and vb:
                    ca = {tuple(q["canonical"]) for q in va}
                    cb = {tuple(q["canonical"]) for q in vb}
                    if not (ca & cb):
                        mismatch_sids.add(sa["sid"])
                        add_check("T20", False, f"{cls} differs across sections: {detail_base}", sid=sa["sid"], pair=pair_key)
                        findings.append(make_finding(
                            "T20", "statistical_report", "fact_error", "major",
                            f"{'Effect estimate' if cls == 'effect' else 'Mean value'} differs between sections for the same topic",
                            sa["loc"], sa["quote"],
                            f"{sa['section']} reports '{va[0]['raw']}', while the matched {sb['section']} sentence reports '{vb[0]['raw']}'.",
                            "Confirm the endpoint and analysis set; report one consistent value or label the different analyses.",
                            confidence="medium", status="issue", claim=sa["quote"],
                            evidence=[_ev_from_loc(sb["loc"], sb["quote"], note=f"matched {sb['section']} sentence")],
                            key_extra=f"{sa['sid']}:{sb['sid']}:{cls}",
                        ))
                    else:
                        add_check("T20", True, f"{cls} consistent: {detail_base}", sid=sa["sid"], pair=pair_key)

    # ---------------- T14 abstract numbers absent from body ----------------
    body_quantities = []
    for s in sentences:
        if s["doc"] not in manuscript_names:
            continue
        if s["section_kind"] in ("methods", "results", "discussion"):
            body_quantities.extend(s["quantities"])
    body_canon = set()
    for q in body_quantities:
        for c in q.get("canonical", []):
            body_canon.add(c)
    table_texts = []
    for dname in manuscript_names:
        seg = segs.get(dname)
        if seg:
            for tb in seg["tables"]:
                for row in tb["rows"]:
                    table_texts.append(" ".join(row["cells"]))
    table_blob = " \n ".join(table_texts)

    def value_in_body(q):
        for c in q.get("canonical", []):
            if c in body_canon:
                return True
        if q["class"] == "percent":
            if re.search(r"(?<![\d.])" + re.escape(_fmt_num(q["value"])) + r"\s*%", table_blob):
                return True
        if q["class"] == "sample_size":
            if re.search(r"(?<![\d.])" + str(q["value"]) + r"(?![\d.])", table_blob):
                return True
        return False

    has_body_sections = any(s["doc"] in manuscript_names and s["section_kind"] in ("methods", "results", "discussion")
                            for s in sentences)
    if has_body_sections:
        for s in sentences:
            if s["doc"] not in manuscript_names or s["section_kind"] != "abstract":
                continue
            if s["sid"] in mismatch_sids:
                continue
            relevant = [q for q in s["quantities"] if q["class"] in ("percent", "pvalue", "sample_size", "effect", "mean_sd", "fraction")]
            missing = []
            for q in relevant:
                if q["class"] == "sample_size":
                    # total N is checked directly by T01 when Methods/Results state a total
                    if (meth_t or res_t) or q.get("role") != "total":
                        continue
                if not value_in_body(q):
                    missing.append(q)
            add_check("T14", not missing, f"abstract values traceable in body at {s['locator']}" + (f"; missing: {[q['raw'] for q in missing]}" if missing else ""), sid=s["sid"])
            if missing:
                vals = ", ".join(f"'{q['raw']}'" for q in missing)
                findings.append(make_finding(
                    "T14", "statistical_report", "insufficient_evidence", "minor",
                    "Abstract value is not found in the body or tables",
                    s["loc"], s["quote"],
                    f"The Abstract sentence reports {vals}, which does not appear in the Methods, Results, Discussion or parsed table cells of this manuscript.",
                    "Either report the supporting value in the Results/tables or remove it from the Abstract.",
                    confidence="medium", status="needs_review", requires_review=True, claim=s["quote"],
                    key_extra=";".join(q["raw"] for q in missing),
                ))

    # ---------------- A02 conclusion numbers absent from Results/Discussion ----------------
    if any(s["section_kind"] == "results" for s in sentences if s["doc"] in manuscript_names):
        body2_canon = set()
        for s in sentences:
            if s["doc"] in manuscript_names and s["section_kind"] in ("results", "discussion"):
                for q in s["quantities"]:
                    for c in q.get("canonical", []):
                        body2_canon.add(c)
        for s in sentences:
            if s["doc"] not in manuscript_names or s["section_kind"] != "conclusion":
                continue
            relevant = [q for q in s["quantities"] if q["class"] in ("percent", "pvalue", "sample_size", "effect", "mean_sd", "fraction")]
            missing = []
            for q in relevant:
                if q["class"] == "sample_size" and q.get("role") != "total":
                    continue
                if not any(c in body2_canon for c in q.get("canonical", [])):
                    if q["class"] == "percent" and re.search(r"(?<![\d.])" + re.escape(_fmt_num(q["value"])) + r"\s*%", table_blob):
                        continue
                    missing.append(q)
            add_check("A02", not missing, f"conclusion values traceable in Results/Discussion at {s['locator']}" + (f"; missing: {[q['raw'] for q in missing]}" if missing else ""), sid=s["sid"])
            if missing:
                vals = ", ".join(f"'{q['raw']}'" for q in missing)
                findings.append(make_finding(
                    "A02", "argument_chain", "insufficient_evidence", "major",
                    "Conclusion reports a value that does not appear in Results or Discussion",
                    s["loc"], s["quote"],
                    f"The Conclusion sentence reports {vals}, but no matching value of the same kind appears in the Results/Discussion sections or parsed tables. This is a conclusion jump: the reader cannot trace the number to reported evidence.",
                    "Report the supporting analysis in Results, or remove the unsupported number from the Conclusion and align the wording with the reported data.",
                    confidence="medium", status="issue", claim=s["quote"],
                    key_extra=";".join(q["raw"] for q in missing),
                ))

    # ---------------- table N sum check (T11) + specific-label table/text (T12) ----------------
    tables_checked = []
    for dname in sorted(manuscript_names):
        seg = segs.get(dname)
        if not seg:
            continue
        for tb in seg["tables"]:
            headers = tb.get("header", [])
            rows = tb.get("rows", [])
            if not rows:
                continue
            tables_checked.append({"doc": dname, "table": tb["id"], "section": tb["section"], "headers": headers,
                                   "rows": len(rows), "locator": tb["locator"]})
            n_col = None
            for ci, h in enumerate(headers):
                if re.fullmatch(r"(n|N|sample\s*size|number|count|participants|patients|samples|例数|样本量)", h.strip(), re.I):
                    n_col = ci
                    break
            total = None
            cap = tb.get("caption") or ""
            mcap = re.search(r"(?:^|[^A-Za-z])[Nn]\s*=\s*(\d{1,6})", cap)
            if mcap:
                total = int(mcap.group(1))
            if total is None:
                # look for "Table k ... N = x" in a nearby sentence
                for s in seg["sentences"]:
                    if f"Table {tb['table_no']}" in s["quote"] or f"table {tb['table_no']}" in s["quote"].lower():
                        mm = re.search(r"(?:^|[^A-Za-z])[Nn]\s*=\s*(\d{1,6})", s["quote"])
                        if mm:
                            total = int(mm.group(1))
                            break
            if n_col is not None and total is not None:
                vals = []
                cells_refs = []
                for r in rows:
                    cells = r.get("cells", [])
                    label = cells[0] if cells else ""
                    if re.fullmatch(r"\s*(total|overall|all|sum|合计|总计|总计)\s*", label, re.I):
                        continue
                    if n_col < len(cells):
                        mm = re.fullmatch(r"\s*(\d{1,6})\s*", cells[n_col])
                        if mm:
                            vals.append(int(mm.group(1)))
                            sp = r.get("cell_spans", [])
                            cells_refs.append((int(mm.group(1)), cells[n_col], sp[n_col] if n_col < len(sp) else [tb["char_start"], tb["char_end"]]))
                if len(vals) >= 2:
                    ssum = sum(vals)
                    ok = ssum == total
                    add_check("T11", ok, f"table {tb['id']} n-sum {ssum} vs total N={total} ({tb['locator']})")
                    if not ok:
                        loc = _table_loc(seg, tb, dname)
                        quote = seg["doc"]["text"][tb["char_start"]:tb["char_end"]]
                        findings.append(make_finding(
                            "T11", "statistical_report", "fact_error", "major",
                            "Table group counts do not add up to the stated total N",
                            loc, quote,
                            f"{cap or tb['locator']} states N = {total}, but the '{headers[n_col]}' column values {vals} sum to {ssum}.",
                            "Reconcile the table group sizes with the stated total N (or fix the caption / group counts).",
                            confidence="high", status="issue", claim=quote, key_extra=f"table:{tb['id']}:{ssum}:{total}",
                        ))
            # T12 specific row label vs text percent
            for ci, h in enumerate(headers):
                if not re.search(r"%|percent|rate|比例|率", h, re.I):
                    continue
                for r in rows:
                    cells = r.get("cells", [])
                    if ci >= len(cells) or not cells:
                        continue
                    mm = re.fullmatch(r"\s*(\d{1,3}(?:\.\d+)?)\s*%?\s*", cells[ci])
                    if not mm:
                        continue
                    val = float(mm.group(1))
                    label_toks = content_set(cells[0])
                    if len(label_toks) < 2:
                        continue
                    for s in seg["sentences"]:
                        if s["section_kind"] not in ("results", "methods"):
                            continue
                        if not label_toks.issubset(content_set(s["quote"])):
                            continue
                        for q in s["quantities"]:
                            if q["class"] == "percent" and abs(q["value"] - val) > 0.5:
                                if _pct_kind(s["quote"]) == "change" or _pct_kind(" ".join([h, cells[0]])) == "change":
                                    continue
                                add_check("T12", False, f"table {tb['id']} cell {cell_raw(cells, ci)} vs text {q['raw']}")
                                loc_t = _table_loc(seg, tb, dname)
                                quote_t = seg["doc"]["text"][tb["char_start"]:tb["char_end"]]
                                findings.append(make_finding(
                                    "T12", "statistical_report", "fact_error", "major",
                                    "Table cell percentage differs from the text",
                                    loc_t, quote_t,
                                    f"{tb['locator']} reports {_fmt_num(val)}% for '{cells[0]}', while the matched text sentence ('{s['quote']}') reports {_fmt_num(q['value'])}%.",
                                    "Reconcile the table cell and the text (same group, timepoint and denominator).",
                                    confidence="medium", status="needs_review", requires_review=True, claim=quote_t,
                                    evidence=[_ev_from_loc(s["loc"], s["quote"], note="matched text sentence")],
                                    key_extra=f"table:{tb['id']}:{val}:{q['value']}",
                                ))
                                break

    stats = {
        "quantities": sum(len(s["quantities"]) for s in sentences),
        "pvalues": sum(1 for s in sentences for q in s["quantities"] if q["class"] == "pvalue"),
        "sample_sizes": sum(1 for s in sentences for q in s["quantities"] if q["class"] == "sample_size"),
        "percents": sum(1 for s in sentences for q in s["quantities"] if q["class"] == "percent"),
        "effects": sum(1 for s in sentences for q in s["quantities"] if q["class"] == "effect"),
        "fractions": sum(1 for s in sentences for q in s["quantities"] if q["class"] in ("fraction", "combo_count_percent")),
        "tables": len(tables_checked),
        "checks_run": len(checks),
        "checks_failed": sum(1 for c in checks if c["status"] == "fail"),
    }
    return {"findings": findings, "checks": checks, "tables": tables_checked, "stats": stats}


def cell_raw(cells, ci):
    return cells[ci] if ci < len(cells) else ""


def _fmt_num(v):
    if v is None:
        return ""
    s = f"{float(v):.4f}".rstrip("0").rstrip(".")
    return s if s else "0"


def _table_loc(seg, tb, dname):
    from rc_io import locate_span
    loc = locate_span(seg, tb["char_start"], tb["char_end"], doc_name=dname)
    loc["table"] = tb.get("id")
    loc["locator"] = f"{dname} \u00a7{loc['section']} Table {tb.get('table_no')} [{tb['char_start']}-{tb['char_end']}]"
    return loc
