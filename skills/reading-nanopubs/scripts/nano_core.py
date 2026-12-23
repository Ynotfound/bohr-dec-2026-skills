"""Rule-based atomic claim extraction, evidence binding and nanopublication export."""
import re
from nano_io import (
	SKILL, VERSION, sha12, contract_fields, numbers_in, relation_group, preserved_fields, _uniq, extract_qualifiers,
	check_claim, confidence_for,
)

ABBREV = set((
	"al e.g i.e vs fig figs eq eqs approx ca cf dr prof no nos ref refs resp etc min max tab tabs "
	"sec secs suppl vol pp ed eds inc ltd co st mr ms mrs jr wt eg ie sci nat rev chem phys biol med").split())
_SENT_END = ".!?。！？"

def _trim(t, a, b):
	while a < b and t[a].isspace():
		a += 1
	while b > a and t[b - 1].isspace():
		b -= 1
	return (a, b) if b > a else None

def split_sentences(text):
	spans, n, start, i = [], len(text), 0, 0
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
			if k >= n or ch in "。！？" or text[k].isupper() or text[k] in "\"“'‘([" or ord(text[k]) >= 0x2E80:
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
	"yields?|yielded|increas\w*|decreas\w*|reduc\w*|enhanc\w*|improv\w*|inhibit\w*|activat\w*|"
	"suggest\w*|indicat\w*|confirm\w*|demonstrat\w*|reveal\w*|correlat\w*|associat\w*|"
	"lead\w*|resulted|resulting|affect\w*|promot\w*|suppress\w*|compared|drives"
)
VERB_RE = re.compile(r"\b(?:" + _IRREG + r")\b|\b[a-z]{3,}(?:ed|ated|ized|ised|ified|ened)\b", re.I)
AUX_RE = re.compile(r"^(?:is|are|was|were|be|been|has|have|had|do|does|did|can|could|may|might|will|would|shall|should|must)\b", re.I)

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

def _paren_depth(t, pos):
	d = 0
	for ch in t[:pos]:
		if ch in "([{":
			d += 1
		elif ch in ")]}":
			d = max(0, d - 1)
	return d

def find_split(s):
	cands = []
	for kind, pat in _CONNECTORS:
		for m in pat.finditer(s):
			if _paren_depth(s, m.start()) == 0:
				cands.append((m.start(), m.end(), kind))
	cands.sort(key=lambda c: (c[0], -(c[1] - c[0])))
	for a, b, kind in cands:
		left, right = s[:a].strip(" ,;"), s[b:].strip(" ,;")
		if len(left) < 12 or len(right) < 12 or (kind != "semicolon" and not VERB_RE.search(left)):
			continue
		if kind in ("semicolon", "inference") or (kind in ("coord", "contrast") and VERB_RE.search(right)) or (kind == "causal" and (VERB_RE.search(right) or re.match(r"(?:[a-z]+ing|to)\b", right, re.I))):
			return a, b, kind

def _ctrim(t, a, b):
	while a < b and t[a] in " \t\n,;":
		a += 1
	while b > a and t[b - 1] in " \t\n,;":
		b -= 1
	return a, b

def _split_rec(t, pk="root"):
	f = find_split(t)
	if not f:
		a, b = _ctrim(t, 0, len(t))
		return [{"start": a, "end": b, "kind": pk}] if b > a else []
	s, e, kind = f
	la, lb = _ctrim(t, 0, s)
	ra, rb = _ctrim(t, e, len(t))
	out = []
	for sub, off, dk in ((t[la:lb], la, pk), (t[ra:rb], ra, kind)):
		if sub:
			ps = _split_rec(sub, dk) or [{"start": 0, "end": len(sub), "kind": dk}]
			out += [{"start": p["start"] + off, "end": p["end"] + off, "kind": p["kind"]} for p in ps]
	return out

def split_clauses(s):
	a, b = _ctrim(s, 0, len(s))
	return [{"start": p["start"] + a, "end": p["end"] + a, "kind": p["kind"]} for p in _split_rec(s[a:b])]

NEG_RE = re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|fail(?:s|ed|ing)?\s+to|unable\s+to)\b|n't\b", re.I)
HEDGE_RE = re.compile(
	r"\b(?:may|might|could|possibly|probably|likely|appears?\s+to|seems?\s+to|suggests?|suggesting|"
	r"proposed?|potentially|approximately|roughly|presumably)\b", re.I)
INFERENCE_RE = re.compile(
	r"\b(?:suggest\w*|indicat\w*|impl(?:y|ies|ied|ying)|likely|probably|possibly|may|might|could|"
	r"consistent\s+with|appears?\s+to|seems?\s+to|presumably|uncertain|unclear)\b", re.I)
_UNITS = (
	r"(?:°\s*[CFK]|wt%|%|m2/g|m²/g|mg/g|mL/g|mg/L|g/L|mg|kg|µg|μg|ug|ng|mL|ml|mM|µM|μM|uM|nM|"
	r"ppm|mol|MPa|kPa|Pa|eV|nm|µm|μm|um|mm|cm|rpm|kHz|MHz|Hz|min|sec|hr|times?|fold|L|M|g|s|h|d|m|K|V|W|J)"
)
QUANT_RE = re.compile(r"[-−+]?\d+(?:\.\d+)?\s*" + _UNITS, re.I)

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

def map_relation(text, kind="root", has_value=False):
	for rel, pat in RELATION_RULES:
		if pat.search(text):
			return rel
	return {"inference": "suggests", "causal": "causes"}.get(kind, "has_value" if has_value else "states")


_LEAD_DISCARD = re.compile(
	r"^(?:(?:in|by)\s+contrast|however|moreover|furthermore|additionally|meanwhile|overall|"
	r"in\s+summary|interestingly|notably|finally)[,\s]+", re.I)
_LEAD_CONJ = re.compile(r"^(?:and|but|however|whereas|while|yet|then|thus|therefore|that)\b[\s,]*", re.I)
_AUX_WORDS = set("is are was were be been being has have had do does did can could may might will would shall should must".split())
_SUBJ_ADV = re.compile(r"\s+(?:therefore|thus|hence|consequently|also|then|furthermore|moreover)\s*$", re.I)

def _clean_obj(tail):
	tail = re.sub(r"^that\s+", "", _LEAD_CONJ.sub("", tail.strip()), flags=re.I)
	return re.split(r"\s+(?:under|within|after|before|during|when|for|from|using|by)\s+", tail, maxsplit=1, flags=re.I)[0].strip(" ,;:")

def extract_triplet(text, relation, inherited_subject=None):
	core = _SUBJ_ADV.sub("", _LEAD_DISCARD.sub("", text).strip())
	m = VERB_RE.search(core)
	if inherited_subject and (m is None or m.start() <= 1):
		subject, rest, inherited = inherited_subject, core, True
	elif m is not None:
		subject, rest, inherited = _SUBJ_ADV.sub("", core[:m.start()]).strip(" ,;:"), core[m.start():], False
	else:
		subject, rest, inherited = _LEAD_CONJ.sub("", core).strip(), "", False
	subject = subject or inherited_subject or ""
	if len(subject) > 100:
		subject = subject[:100].rsplit(" ", 1)[0]
	obj = ""
	if relation == "has_value":
		mq = QUANT_RE.search(core)
		obj = mq.group(0).strip() if mq else ""
	if not obj and relation == "outperforms":
		mt = re.search(r"\bthan\s+(?:that\s+of\s+|those\s+of\s+)?([^,;]+)", core, re.I)
		obj = mt.group(1).strip(" ,;:") if mt else ""
	if not obj and rest:
		tail = rest
		for _ in range(3):
			mm = VERB_RE.search(tail)
			if not mm or mm.start() > 12:
				break
			word, tail = mm.group(0).lower(), tail[mm.end():]
			if word not in _AUX_WORDS:
				break
		obj = _clean_obj(tail)
	if len(obj) > 120:
		obj = obj[:120].rsplit(" ", 1)[0]
	return (subject.strip(" ,;:") or None), (obj.strip(" ,;:") or None), inherited

def _norm_key(text):
	return re.sub(r"\s+", " ", str(text).lower()).strip().strip(" .,;:!?\"'“”‘’()[]")


def extract_raw_claims(wo):
	claims, total = [], 0
	for para in wo["paragraphs"]:
		text = para["text"]
		sents = split_sentences(text)
		total += len(sents)
		for s_idx, (ss, se) in enumerate(sents):
			prev_subj, prev_span = None, None
			for part in split_clauses(text[ss:se]):
				a, b = ss + part["start"], ss + part["end"]
				while a < b and text[a] in " \t\n,;:":
					a += 1
				while b > a and text[b - 1] in " .,;:!?\t\n":
					b -= 1
				sn = text[a:b]
				if len(sn) < 3:
					continue
				kind = part["kind"]
				m0 = VERB_RE.match(sn)
				starts_verb = bool(m0 and m0.start() == 0) or bool(AUX_RE.match(sn))
				inherit = bool(prev_subj) and kind != "root" and starts_verb
				hedges = _uniq([m.group(0).lower() for m in HEDGE_RE.finditer(sn)])
				negation = bool(NEG_RE.search(sn))
				quants = [m.group(0).strip() for m in QUANT_RE.finditer(sn)]
				relation = map_relation(sn, kind, bool(quants))
				subject, obj, inherited = extract_triplet(sn, relation, prev_subj if inherit else None)
				inherited = bool(inherited and inherit)
				indirect = kind == "inference" or bool(INFERENCE_RE.search(sn)) or bool(hedges)
				ctx = None
				if prev_span is not None and inherited:
					ctx = {"snippet": text[prev_span[0]:prev_span[1]], "char_start": prev_span[0], "char_end": prev_span[1]}
				claims.append({
					"claim_id":None,"nanopub_id":None,"text":(subject + " " + sn) if inherited else sn,
					"subject":subject,"relation":relation,"relation_group":relation_group(relation),
					"object":obj,"negation":negation,"qualifiers":extract_qualifiers(sn, a),
					"evidence":{"snippet":sn,"paragraph_id":para["id"],"page":para.get("page"),"section":para.get("section"),"char_start":a,"char_end":b,"sentence_index":s_idx},
					"evidence_type":"indirect" if indirect else "direct","hedges":hedges,"split_kind":kind,
					"subject_inherited":inherited,"context_span":ctx,"confidence":None,"checks":None,
					"extraction_method":"heuristic-rules %s" % VERSION,
				})
				if subject:
					prev_subj = subject
				prev_span = (a, b)
	return claims, total


NOT_REPORTED_RE = re.compile(r"\bnot\s+(?:yet\s+)?(?:reported|measured|determined|available|evaluated)\b", re.I)
_SRC_KEYS = ("source_id", "title", "authors", "year", "venue", "doi", "version", "url", "identifier")
_LOC_KEYS = ("paragraph_id", "page", "section", "char_start", "char_end", "sentence_index")

def to_nanopub(c, paper, case_id):
	ev = c["evidence"]
	return {
		"id": c["nanopub_id"],
		"assertion": {k: c[k] for k in ("claim_id", "text", "subject", "relation", "relation_group", "object", "negation", "qualifiers")},
		"provenance": {
			"evidence": {"snippet":ev["snippet"],"evidence_type":c["evidence_type"],"locator":{k: ev[k] for k in _LOC_KEYS},"context_span":c.get("context_span")},
			"source": {k: paper.get(k) for k in _SRC_KEYS},
			"extraction": {"method":"rule-based-verbatim-clause","skill":SKILL,"version":VERSION,"split_kind":c["split_kind"],"subject_inherited":c["subject_inherited"]},
		},
		"publication_info": {"generated_by":"%s %s" % (SKILL, VERSION),"derived_from_case":case_id,"created":None,"license":None,"note":"deterministic export; timestamps intentionally omitted"},
		"confidence": c["confidence"], "checks": c["checks"],
	}

def build_result(workorder, raw=None, input_label=None, command=None):
	wo = workorder
	paper, case_id, paragraphs = wo["paper"], wo["case_id"], wo["paragraphs"]
	ptext = {p["id"]: p["text"] for p in paragraphs}
	raw_claims, sentence_total = extract_raw_claims(wo)
	claims, dup_groups, by_key, dup_n = [], [], {}, 0
	for rc in raw_claims:
		key, ev = _norm_key(rc["text"]), rc["evidence"]
		if key in by_key:
			dup_n += 1
			kept = by_key[key]
			g = next((x for x in dup_groups if x["kept"] == kept["claim_id"]), None)
			if g is None:
				g = {"kept": kept["claim_id"], "normalized": key, "duplicates": []}
				dup_groups.append(g)
			g["duplicates"].append({"claim_id": "D%03d" % dup_n, "paragraph_id": ev["paragraph_id"], "page": ev["page"], "char_start": ev["char_start"], "char_end": ev["char_end"]})
			continue
		rc["claim_id"] = "C%03d" % (len(claims) + 1)
		rc["nanopub_id"] = "urn:nanopub:claim:" + sha12("%s|%s|%d|%d|%s" % (case_id, ev["paragraph_id"], ev["char_start"], ev["char_end"], rc["text"]))
		by_key[key] = rc
		claims.append(rc)
	for c in claims:
		c["confidence"] = confidence_for(c)
		c["checks"] = check_claim(c, ptext[c["evidence"]["paragraph_id"]])
	for g in dup_groups:
		kept = next(c for c in claims if c["claim_id"] == g["kept"])
		locs = "; ".join("%s@%d-%d" % (d["paragraph_id"], d["char_start"], d["char_end"]) for d in g["duplicates"])
		kept["checks"].append({"code": "DUPLICATE_CLAIM", "severity": "info", "message": "same normalized claim repeated at " + locs})
	buckets, notes = {}, []
	for c in claims:
		nums = numbers_in(c["text"]) if c["relation"] in ("increases", "decreases", "has_value", "equals") and c["subject"] else []
		if len(nums) == 1:
			buckets.setdefault((_norm_key(c["subject"]), c["relation"]), []).append((c["claim_id"], nums[0]))
	for (subj, rel), items in sorted(buckets.items()):
		vals = sorted(set(v for _, v in items))
		if len(vals) > 1:
			notes.append((subj, rel, vals, [cid for cid, _ in items]))
	for subj, rel, vals, ids in notes:
		for cid in ids:
			next(x for x in claims if x["claim_id"] == cid)["checks"].append({"code": "NUMERIC_CONFLICT", "severity": "info",
				"message": "different values %s across %s; not adjudicated" % (", ".join(vals), ", ".join(ids))})
	unc = [{"code": u.get("code"), "severity": u.get("severity", "warn"), "message": u.get("message", ""), "related_claim": u.get("related_claim")} for u in wo.get("ingestion_uncertainties", [])]
	for c in claims:
		for ck in c["checks"]:
			code = ck["code"]
			if code in ("EVIDENCE_NOT_AT_OFFSETS", "EMPTY_EVIDENCE", "CLAIM_NOT_VERBATIM", "NUMBER_UNSUPPORTED", "OVERBROAD_CLAIM", "EVIDENCE_TOO_LONG"):
				unc.append({"code": code, "severity": ck["severity"], "message": ck["message"], "related_claim": c["claim_id"]})
			elif code == "REPORTED_GAP":
				unc.append({"code": "NOT_REPORTED" if NOT_REPORTED_RE.search(c["text"]) else "REPORTED_UNCERTAINTY", "severity": "info",
							"message": ck["message"] + ": " + c["evidence"]["snippet"][:120], "related_claim": c["claim_id"]})
	for g in dup_groups:
		unc.append({"code": "DUPLICATE_CLAIM", "severity": "info", "message": "duplicate of %s at %d more location(s)" % (g["kept"], len(g["duplicates"])), "related_claim": g["kept"]})
	for subj, rel, vals, ids in notes:
		unc.append({"code": "POSSIBLE_NUMERIC_CONFLICT", "severity": "info", "message": "subject '%s' relation %s has values %s across %s; not adjudicated" % (subj, rel, ", ".join(vals), ", ".join(ids)), "related_claim": ids[0]})
	uncertainties = [{"uid": "U%03d" % i, "code": u["code"], "severity": u["severity"], "message": u["message"], "related_claim": u["related_claim"]} for i, u in enumerate(unc, 1)]
	evidence_index = []
	for i, c in enumerate(claims, 1):
		ev = c["evidence"]
		ok = ptext[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]] == ev["snippet"] and bool(ev["snippet"])
		evidence_index.append({"evidence_id": "E%03d" % i, "claim_id": c["claim_id"], "paragraph_id": ev["paragraph_id"], "page": ev["page"], "section": ev["section"],
							   "char_start": ev["char_start"], "char_end": ev["char_end"], "snippet": ev["snippet"], "length": len(ev["snippet"]), "verbatim": bool(ok), "evidence_type": c["evidence_type"]})
	flat_checks, check_counts = [], {}
	for c in claims:
		for ck in c["checks"]:
			check_counts[ck["code"]] = check_counts.get(ck["code"], 0) + 1
			flat_checks.append({"claim_id": c["claim_id"], "code": ck["code"], "severity": ck["severity"], "message": ck["message"]})
	sev = {"info": 0, "warn": 0, "error": 0}
	for u in uncertainties:
		sev[u["severity"]] = sev.get(u["severity"], 0) + 1
	conf, rels = {"high": 0, "medium": 0, "low": 0}, {}
	for c in claims:
		conf[c["confidence"]["level"]] += 1
		rels[c["relation"]] = rels.get(c["relation"], 0) + 1
	has_err = any(ck["severity"] == "error" for ck in flat_checks)
	has_warn = any(ck["severity"] == "warn" for ck in flat_checks) or sev.get("warn", 0) > 0
	status = "failed" if has_err else ("cannot_determine" if not claims else ("partial" if has_warn else "success"))
	summary = {"paragraphs":len(paragraphs),"sentences":sentence_total,"raw_clauses":len(raw_claims),"claims":len(claims),"duplicates_removed":dup_n,
		"direct":sum(1 for c in claims if c["evidence_type"] == "direct"),"indirect":sum(1 for c in claims if c["evidence_type"] == "indirect"),
		"confidence":conf,"relations":dict(sorted(rels.items())),"check_counts":dict(sorted(check_counts.items())),"uncertainties":sev,
		"evidence_verbatim":sum(1 for e in evidence_index if e["verbatim"]),"source_missing_fields":list(paper.get("missing_fields", []))}
	sources = [{"source_id":paper["source_id"],"title":paper.get("title"),"authors":paper.get("authors"),"year":paper.get("year"),"venue":paper.get("venue"),
		"doi":paper.get("doi"),"version":paper.get("version"),"url":paper.get("url"),"identifier":paper.get("identifier"),
		"missing_fields":list(paper.get("missing_fields", [])),"paragraph_count":len(paragraphs)}]
	base = {}
	if isinstance(wo.get("preserved"), dict):
		base.update(wo["preserved"])
	if isinstance(raw, dict):
		base.update(preserved_fields(raw))
	result = dict(base)
	result.update({"case_id":case_id,"status":status,"task":wo.get("task"),"output_contract":wo.get("output_contract"),"paper":dict(paper),
		"paragraphs":paragraphs,"claims":[{k: v for k, v in c.items() if not k.startswith("_")} for c in claims],
		"nanopublications":[to_nanopub(c, paper, case_id) for c in claims],"evidence_index":evidence_index,"sources":sources,
		"duplicate_groups":dup_groups,"uncertainties":uncertainties,"checks":flat_checks,"summary":summary,"ingestion":wo.get("ingestion"),
		"run":{"skill":SKILL,"version":VERSION,"command":command,"input":input_label if input_label is not None else wo.get("source_label"),
			"deterministic":True,"mode":"rule-based-extraction",
			"notes":["evidence offsets are half-open [start, end) over normalized paragraph text",
				"confidence levels are heuristic, not calibrated probabilities",
				"no timestamps; identical input yields byte-identical output"]}})
	result["output_contract_fields"] = contract_fields(wo.get("output_contract"), result)
	return result
