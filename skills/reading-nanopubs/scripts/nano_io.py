"""Constants, input normalization and deterministic IO for reading-nanopubs."""
import hashlib, json, re
from pathlib import Path

SKILL = "reading-nanopubs"
VERSION = "1.0.0"
RELATION_VOCAB = ["causes","leads_to","increases","decreases","no_effect","enhances","inhibits","activates","contains","has_value","equals","outperforms","associated_with","suggests","indicates","shows","states"]
RELATION_GROUPS = {"causal":["causes","leads_to"],"quantitative":["increases","decreases","no_effect","enhances","inhibits","activates","has_value"],"comparative":["outperforms","equals","associated_with"],"descriptive":["contains","shows","indicates","states"],"epistemic":["suggests"]}
STATUSES = ["success","partial","cannot_determine","failed"]
SOURCE_FIELDS = ["title","authors","year","doi","venue","version"]
PAPER_ALIASES = {"title":["title","paper_title","name"],"authors":["authors","author","creators"],"year":["year","publication_year","pub_year","date"],"doi":["doi","DOI"],"venue":["venue","journal","container_title"],"version":["version","edition","revision"],"url":["url","link","source_url"],"identifier":["identifier","id","paper_id"]}
TEXT_KEYS = ["paragraphs","passages","blocks","materials","sections","documents","corpus"]
CONTRACT_ALIASES = {"claims":"claims","assertions":"claims","atomic_claims":"claims","nanopublications":"nanopublications","nanopubs":"nanopublications","evidence":"evidence_index","evidence_index":"evidence_index","evidence_spans":"evidence_index","sources":"sources","source":"sources","source_metadata":"sources","provenance":"sources","status":"status","run_status":"status","uncertainties":"uncertainties","uncertainty":"uncertainties","summary":"summary","summary_stats":"summary","case_id":"case_id","checks":"checks","run":"run"}


class NanoError(Exception):
	"""Readable, user-facing input or usage error."""


def norm_ws(v):
	return re.sub(r"\s+", " ", str(v)).strip()


def canon(o):
	return json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha12(t):
	return hashlib.sha256(t.encode("utf8")).hexdigest()[:12]


def dump_json(path, obj):
	p = Path(path)
	p.parent.mkdir(parents=True, exist_ok=True)
	p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
	return p


def load_json(path):
	p = Path(path)
	if not p.is_file():
		raise NanoError("input file not found: %s" % path)
	try:
		raw = p.read_bytes()
	except OSError as exc:
		raise NanoError("cannot read input %s: %s" % (path, exc))
	try:
		text = raw.decode("utf-8-sig")
	except UnicodeDecodeError as exc:
		raise NanoError("input is not valid UTF-8: %s (%s)" % (path, exc))
	try:
		return json.loads(text)
	except json.JSONDecodeError as exc:
		raise NanoError("invalid JSON in %s: line %d column %d: %s" % (path, exc.lineno, exc.colno, exc.msg))


_PAGE_LINE = re.compile(r"^\s*(?:\[\s*page\s+(\d+)\s*\]|page\s+(\d+)\s*$|-{2,}\s*page\s+(\d+)\s*-{2,}|<!--\s*page\s+(\d+)\s*-->)\s*$", re.I)
_PAGE_INLINE = re.compile(r"\[\s*page\s+(\d+)\s*\]", re.I)


def split_text_blocks(text, start_page=1):
	"""Split free text into blocks; form feeds and page marker lines set the page."""
	text = str(text).replace("\r\n", "\n").replace("\r", "\n")
	chunks, page = [], start_page
	for chunk in text.split("\f"):
		cur, page = page, page + 1
		buf = []
		for line in chunk.split("\n"):
			m = _PAGE_LINE.match(line)
			if m:
				if buf:
					chunks.append((cur, "\n".join(buf)))
					buf = []
				cur = int(next(g for g in m.groups() if g))
				continue
			buf.append(line)
		if buf:
			chunks.append((cur, "\n".join(buf)))
	out = []
	for pg, body in chunks:
		for part in re.split(r"\n\s*\n", body):
			t = norm_ws(_PAGE_INLINE.sub(" ", part))
			if t:
				out.append({"text": t, "page": pg})
	return out


def _as_page(v):
	if v is None or isinstance(v, bool):
		return None
	if isinstance(v, int):
		return v
	m = re.search(r"\d+", str(v))
	return int(m.group(0)) if m else None


def _has_text(item):
	for k in ("text", "content", "paragraph", "body", "passage", "sentence"):
		if isinstance(item.get(k), str) and norm_ws(item[k]):
			return k
	return None


def _item_to_blocks(item, defaults):
	if isinstance(item, str):
		t = norm_ws(item)
		return [dict(defaults, text=t)] if t else []
	if not isinstance(item, dict):
		return []
	pid = item.get("id", item.get("paragraph_id", item.get("pid", defaults.get("id"))))
	page = item.get("page", item.get("page_number", item.get("page_no", defaults.get("page"))))
	sec = item.get("section", item.get("section_title", item.get("heading", defaults.get("section"))))
	base = {"id": pid, "page": _as_page(page), "section": sec}
	out = []
	tk = _has_text(item)
	if tk:
		out.append(dict(base, text=norm_ws(item[tk])))
	for k in ("paragraphs", "passages", "blocks", "items"):
		if isinstance(item.get(k), list):
			title = item.get("title") if isinstance(item.get("title"), str) else None
			sd = {"id": None, "page": base["page"], "section": base["section"] or title}
			for sub in item[k]:
				out.extend(_item_to_blocks(sub, sd))
	return out


def _unwrap(raw):
	for w in ("case", "input", "data"):
		inner = raw.get(w)
		if isinstance(inner, dict) and not any(k in raw for k in TEXT_KEYS + ["full_text", "text"]):
			return inner
	return raw


def collect_blocks(raw, base_dir=None):
	blocks, skipped = [], []
	c = _unwrap(raw)
	base_dir = Path(base_dir) if base_dir else None
	for key in TEXT_KEYS:
		v = c.get(key)
		if v is None:
			continue
		if isinstance(v, str):
			for b in split_text_blocks(v):
				blocks.append({"id": None, "page": b["page"], "section": key, "text": b["text"]})
		elif isinstance(v, list):
			for it in v:
				blocks.extend(_item_to_blocks(it, {"id": None, "page": None, "section": key}))
		elif isinstance(v, dict):
			for sk, sub in v.items():
				for it in (sub if isinstance(sub, list) else [sub]):
					for b in _item_to_blocks(it, {"id": None, "page": None, "section": sk}):
						if not b.get("section"):
							b["section"] = sk
						blocks.append(b)
	if not blocks:
		for key in ("full_text", "text", "body", "abstract_text"):
			if isinstance(c.get(key), str):
				for b in split_text_blocks(c[key]):
					blocks.append({"id": None, "page": b["page"], "section": "body", "text": b["text"]})
				break
	if not blocks:
		items = []
		for key in ("files", "materials_files", "corpus_files", "attachments"):
			v = c.get(key)
			if isinstance(v, list):
				items.extend(v)
			elif isinstance(v, str):
				items.append(v)
		for dk in ("materials_dir", "corpus_dir", "input_dir"):
			dv = c.get(dk)
			if isinstance(dv, str):
				d = Path(dv)
				if not d.is_absolute() and base_dir:
					d = base_dir / d
				if d.is_dir():
					items.extend(sorted(str(x) for x in d.iterdir() if x.is_file()))
				else:
					skipped.append({"source": dv, "reason": "directory_not_found"})
		for item in items:
			name = str(item.get("path", item.get("name", ""))) if isinstance(item, dict) else str(item)
			fp = Path(name)
			if not fp.is_absolute() and base_dir:
				fp = base_dir / fp
			sfx = fp.suffix.lower()
			if sfx in (".txt", ".md", ".markdown", ".text"):
				if not fp.is_file():
					skipped.append({"source": name, "reason": "file_not_found"})
					continue
				try:
					content = fp.read_text("utf-8-sig")
				except (OSError, UnicodeDecodeError):
					skipped.append({"source": name, "reason": "unreadable_text"})
					continue
				for b in split_text_blocks(content):
					blocks.append({"id": None, "page": b["page"], "section": fp.stem, "text": b["text"]})
			elif sfx == ".json":
				if not fp.is_file():
					skipped.append({"source": name, "reason": "file_not_found"})
					continue
				try:
					sub = json.loads(fp.read_text("utf-8-sig"))
				except (OSError, ValueError):
					skipped.append({"source": name, "reason": "invalid_json"})
					continue
				sb, ss = collect_blocks(sub if isinstance(sub, dict) else {"paragraphs": sub}, base_dir=fp.parent)
				blocks.extend(sb)
				skipped.extend(ss)
			else:
				skipped.append({"source": name, "reason": "needs_text_extraction", "ext": sfx or "(none)"})
	return blocks, skipped


def extract_paper(raw):
	c = _unwrap(raw)
	src = {}
	for cand in ("paper", "source", "publication", "metadata", "article", "document"):
		if isinstance(c.get(cand), dict):
			src = dict(c[cand])
			break
	else:
		src = {k: c[k] for k in ("title", "authors", "year", "doi", "venue", "version", "url", "identifier") if k in c}
	paper, missing = {}, []
	for field, aliases in PAPER_ALIASES.items():
		val = None
		for a in aliases:
			if a in src and src[a] not in (None, "", [], {}):
				val = src[a]
				break
		if field == "authors":
			if isinstance(val, str):
				val = [p.strip() for p in re.split(r";|,|\band\b", val) if p.strip()]
			elif isinstance(val, list):
				val = [str(x).strip() for x in val if str(x).strip()]
			else:
				val = None
		if field == "year" and val is not None:
			m = re.search(r"\d{4}", str(val))
			val = int(m.group(0)) if m else None
		if field in ("title", "doi", "venue", "version", "url", "identifier") and val is not None:
			val = str(val).strip()
		paper[field] = val
		if field in SOURCE_FIELDS and val in (None, "", []):
			missing.append(field)
	paper["missing_fields"] = missing
	paper["source_id"] = "urn:nanopub:source:" + sha12(canon({k: paper.get(k) for k in SOURCE_FIELDS + ["url", "identifier"]}))
	return paper


def build_workorder(raw, base_dir=None, source_label=None):
	if not isinstance(raw, dict):
		raise NanoError("case.json must be a JSON object at top level")
	c = _unwrap(raw)
	blocks, skipped = collect_blocks(raw, base_dir)
	paragraphs, seen = [], set()
	for idx, b in enumerate(blocks, 1):
		pid = b.get("id")
		pid = str(pid).strip() if pid not in (None, "") else "p%d" % idx
		base, n = pid, 2
		while pid in seen:
			pid = "%s-%d" % (base, n)
			n += 1
		seen.add(pid)
		text = norm_ws(b.get("text", ""))
		if not text:
			continue
		paragraphs.append({"id": pid, "page": _as_page(b.get("page")), "section": b.get("section"), "text": text})
	paper = extract_paper(raw)
	case_id = None
	for src in (raw, c):
		for key in ("case_id", "caseId", "id"):
			v = src.get(key)
			if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
				case_id = str(v).strip()
				break
		if case_id:
			break
	if not case_id:
		case_id = "case-" + sha12(canon({"paper": paper.get("doi"), "n": len(paragraphs), "head": paragraphs[0]["text"][:80] if paragraphs else ""}))
	task = c.get("task", c.get("task_description", c.get("instruction")))
	if isinstance(task, dict):
		task = task.get("description") or task.get("text") or canon(task)
	if task is not None and not isinstance(task, str):
		task = canon(task)
	contract = c.get("output_contract", c.get("output_spec", c.get("required_fields")))
	unc = []
	for item in skipped:
		code = "NEEDS_TEXT_EXTRACTION" if item.get("reason") == "needs_text_extraction" else "MATERIAL_SKIPPED"
		unc.append({"code": code, "severity": "warn", "message": "material not used: %s (%s)" % (item.get("source"), item.get("reason")), "related_claim": None})
	if not paragraphs:
		unc.append({"code": "NO_TEXT_MATERIAL", "severity": "warn", "message": "no paragraph text was found in the input", "related_claim": None})
	for field in paper["missing_fields"]:
		unc.append({"code": "SOURCE_FIELD_MISSING", "severity": "warn", "message": "source metadata field missing: %s" % field, "related_claim": None})
	return {
		"case_id": case_id, "task": task, "paper": paper, "paragraphs": paragraphs,
		"output_contract": contract,
		"ingestion": {"norm_rule": "collapse_whitespace", "blocks_found": len(blocks), "paragraphs": len(paragraphs), "skipped": skipped},
		"ingestion_uncertainties": unc, "source_label": source_label,
	}


def looks_like_workorder(obj):
	return isinstance(obj, dict) and isinstance(obj.get("paragraphs"), list) and isinstance(obj.get("paper"), dict) and "ingestion_uncertainties" in obj


def contract_fields(contract, result):
	if isinstance(contract, dict):
		names = [str(k) for k in contract.keys()]
	elif isinstance(contract, list):
		names = [str(x) for x in contract]
	elif isinstance(contract, str):
		names = [x for x in re.split(r"[,;\s]+", contract) if x]
	else:
		names = []
	report = {}
	for name in names:
		low = name.strip().lower().replace(" ", "_")
		target = CONTRACT_ALIASES.get(low)
		if target is None:
			for alias in sorted(CONTRACT_ALIASES, key=len, reverse=True):
				if alias in low:
					target = CONTRACT_ALIASES[alias]
					break
		present = bool(target and target in result)
		report[name] = {"mapped_to": target, "present": present,
						"note": "" if present else "unrecognized contract field; kept verbatim in output_contract; primary results live in claims/nanopublications"}
	return report



NUM_RE = re.compile(r"(?<![\w.])[-−+]?\d+(?:[.,]\d+)*(?:[eE][-+]?\d+)?")
_N_RE = re.compile(r"\bn\s*=\s*\d+", re.I)
_TEMP_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:°\s*[CFK]|K)\b|\b(?:room|ambient)\s+temperature\b", re.I)
_PH_RE = re.compile(r"\bpH\s*(?:(?:exceeded|exceeds|above|below|over|under|was|reached|of) *)?(?:[=<>≥≤] *)?\s*\d", re.I)
_DUR_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:sec|min|hr|days?|weeks?|months?|years?|cycles?|h|d|s)\b|\b(?:two|three|four|five|six|seven|eight|nine|ten)\s+(?:cycles?|days?|hours?|weeks?|months?|years?)\b", re.I)
_DOSE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:mg/g|mg/L|g/L|mL/g|m2/g|wt%|%|mg|kg|µg|μg|ug|ng|mL|ml|mM|µM|μM|uM|nM|ppm|mol|L|g|M)\b", re.I)
_QUAL_RE = re.compile(r"\b(under|in|at|during|after|before|upon|with|without|using|when|for|from)\s+((?:(?!\b(?:under|in|at|during|after|before|upon|with|without|using|when|for|from)\b)[^,;.]|[.](?=[0-9])){1,60})", re.I)
_STOP_QUAL = {"this study", "this work", "addition", "contrast", "summary", "general", "particular", "detail"}
_QUAL_CUT_WORDS = {"and", "but", "which", "that", "who", "was", "were", "is", "are", "has", "have", "had", "shows", "showed", "remains", "remained", "may", "might", "although"}


def normalize_number(tok):
	s = tok.replace(",", "").replace("−", "-").replace("+", "").strip()
	try:
		return format(float(s), ".12g")
	except ValueError:
		return s


def numbers_in(text):
	out = []
	for m in NUM_RE.finditer(text or ""):
		tok = m.group(0)
		if tok not in ("-", "+", "−", "."):
			out.append(normalize_number(tok))
	return out


def relation_group(rel):
	for g, members in RELATION_GROUPS.items():
		if rel in members:
			return g
	return "descriptive"


OUTPUT_KEYS = {"case_id","status","task","output_contract","paper","paragraphs","claims","nanopublications","evidence_index","sources","duplicate_groups","uncertainties","checks","summary","output_contract_fields","ingestion","run","preserved","ingestion_uncertainties","source_label"}
MATERIAL_KEYS = {"paragraphs","passages","blocks","materials","sections","documents","corpus","full_text","text","body","abstract_text","files","materials_files","corpus_files","attachments","materials_dir","corpus_dir","input_dir","paper","source","publication","metadata","article","document","task","task_description","instruction","output_contract","output_spec","required_fields","title","authors","year","doi","venue","version","url","identifier"}


def preserved_fields(raw):
	if not isinstance(raw, dict):
		return {}
	skip = OUTPUT_KEYS | MATERIAL_KEYS
	return {k: v for k, v in raw.items() if k not in skip}


def _uniq(seq):
	out = []
	for x in seq:
		if x not in out:
			out.append(x)
	return out


def _cut_phrase(phrase):
	words = phrase.split(" ")
	for i, w in enumerate(words):
		if i > 0 and w.lower().strip(".,;:") in _QUAL_CUT_WORDS:
			return " ".join(words[:i]).strip(" .,;:")
	return phrase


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
		phrase = _cut_phrase(phrase.rstrip(" .,;:"))
		key = phrase.lower()
		if len(phrase) < 2 or key in _STOP_QUAL or key in seen:
			continue
		seen.add(key)
		out.append({"type": classify_qualifier(m.group(1), phrase), "text": phrase, "char_start": abs_start + m.start(0), "char_end": abs_start + m.start(2) + len(phrase)})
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



GAP_RE = re.compile(r"\b(?:remains?\s+(?:uncertain|unclear|unknown)|is\s+not\s+(?:yet\s+)?(?:clear|known)|not\s+(?:yet\s+)?(?:reported|measured|determined|available|evaluated)|has\s+yet\s+to\s+be|further\s+(?:studies|work|research)\s+(?:are|is)\s+(?:needed|required))\b", re.I)


def check_claim(claim, para_text):
	ev, text = claim["evidence"], claim["text"]
	sn = ev["snippet"]
	ctx = claim.get("context_span")
	sup = set(numbers_in((ctx["snippet"] + " " + sn) if (claim.get("subject_inherited") and ctx) else sn))
	bad = _uniq([n for n in numbers_in(text) if n not in sup])
	rules = [
		(not sn, "EMPTY_EVIDENCE", "error", "empty snippet"),
		(para_text[ev["char_start"]:ev["char_end"]] != sn, "EVIDENCE_NOT_AT_OFFSETS", "error", "snippet differs from text at offsets"),
		(not (text == sn or (claim.get("subject_inherited") and text.endswith(sn))), "CLAIM_NOT_VERBATIM", "warn", "claim text not verbatim"),
		(bool(bad), "NUMBER_UNSUPPORTED", "warn", "unsupported numbers: " + ", ".join(bad)),
		(claim["relation"] == "states", "RELATION_GENERIC", "info", "no relation cue; states"),
		(claim["evidence_type"] == "indirect", "INFERENCE_INDIRECT", "info", "inference or hedge cue; indirect"),
		(bool(claim.get("subject_inherited")), "SUBJECT_INHERITED", "info", "subject inherited from previous clause"),
		(len(text) > 260, "OVERBROAD_CLAIM", "warn", "claim exceeds 260 chars"),
		(len(sn) > 320, "EVIDENCE_TOO_LONG", "warn", "snippet exceeds 320 chars"),
		(bool(claim.get("hedges")), "HEDGE_PRESENT", "info", "hedges: " + ", ".join(claim.get("hedges") or [])),
		(bool(GAP_RE.search(text)), "REPORTED_GAP", "info", "text reports uncertainty or gap"),
	]
	return [{"code": c, "severity": s, "message": m} for hit, c, s, m in rules if hit]


def confidence_for(claim):
	sn, text = claim["evidence"]["snippet"], claim["text"]
	ctx = claim.get("context_span")
	sup = set(numbers_in((ctx["snippet"] + " " + sn) if (claim.get("subject_inherited") and ctx) else sn))
	nums = numbers_in(text)
	bad = any(n not in sup for n in nums)
	direct, mapped, hedges = claim["evidence_type"] == "direct", claim["relation"] != "states", claim.get("hedges") or []
	basis = ["direct_evidence" if direct else "inference_marker"]
	basis.append("verbatim_evidence" if text == sn else ("composed_subject_inheritance" if claim.get("subject_inherited") else "non_verbatim_text"))
	basis.append("relation_mapped" if mapped else "relation_generic")
	basis.append(("numeric_unsupported" if bad else "numeric_supported") if nums else "no_numeric_values")
	basis += ["hedge:" + h for h in hedges] + (["qualifiers:%d" % len(claim["qualifiers"])] if claim.get("qualifiers") else [])
	level = "low" if (bad or (not direct and (not mapped or hedges))) else ("high" if (direct and mapped and not hedges and len(text) <= 220) else "medium")
	return {"level": level, "basis": basis}
