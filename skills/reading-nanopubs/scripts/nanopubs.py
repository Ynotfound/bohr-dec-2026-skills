#!/usr/bin/env python3
"""reading-nanopubs offline CLI (stdlib only)."""
import argparse, csv, json, statistics, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
	sys.path.insert(0, str(HERE))

from nano_io import SKILL, VERSION, RELATION_VOCAB, STATUSES, NanoError, load_json, dump_json, build_workorder, looks_like_workorder
from nano_core import build_result, preserved_fields, numbers_in, relation_group

SKILL_ROOT = HERE.parent
REQ_TOP = ["case_id","status","task","paper","paragraphs","claims","nanopublications","evidence_index","sources","duplicate_groups","uncertainties","checks","summary","output_contract_fields","ingestion","run"]
REQ_CLAIM = ["claim_id","nanopub_id","text","subject","relation","relation_group","object","negation","qualifiers","evidence","evidence_type","hedges","split_kind","subject_inherited","confidence","checks","extraction_method"]
REQ_EV = ["snippet","paragraph_id","page","section","char_start","char_end","sentence_index"]


def as_workorder(data, base_dir=None, source_label=None):
	return data if looks_like_workorder(data) else build_workorder(data, base_dir=base_dir, source_label=source_label)


def projection(claims):
	out = []
	for c in claims:
		if isinstance(c, dict):
			ev = c.get("evidence") or {}
			out.append([c.get("claim_id"), c.get("text"), c.get("relation"), ev.get("paragraph_id"), ev.get("char_start"), ev.get("char_end"), c.get("evidence_type"), (c.get("confidence") or {}).get("level"), [x.get("code") for x in (c.get("checks") or []) if isinstance(x, dict)]])
		else:
			out.append(None)
	return out


def verify(data, result, base_dir=None, source_label=None):
	if not isinstance(result, dict):
		return {"ok": False, "problems": [{"code": "NOT_AN_OBJECT", "detail": "result must be an object"}], "stats": {}}
	pr = []
	add = lambda c, d: pr.append({"code": c, "detail": d})
	is_wo = looks_like_workorder(data)
	wo = as_workorder(data, base_dir, source_label)
	exp = build_result(wo, raw=None if is_wo else data, input_label=source_label)
	miss = [k for k in REQ_TOP if k not in result]
	if miss:
		add("SCHEMA_MISSING_FIELD", "top missing: " + ",".join(miss))
	if result.get("case_id") != exp["case_id"]:
		add("CASE_ID_MISMATCH", "case_id mismatch")
	if result.get("status") not in STATUSES:
		add("BAD_STATUS", "bad status")
	cs = result.get("claims")
	if not isinstance(cs, list):
		add("SCHEMA_TYPE", "claims not a list")
		cs = []
	ns = result.get("nanopublications") if isinstance(result.get("nanopublications"), list) else []
	ei = result.get("evidence_index") if isinstance(result.get("evidence_index"), list) else []
	paras = {p.get("id"): p for p in (result.get("paragraphs") or []) if isinstance(p, dict) and p.get("id") is not None}
	ep = {p["id"]: p["text"] for p in exp["paragraphs"]}
	for a, b, x, y in ((len(cs), len(ns), "claims", "nanopublications"), (len(cs), len(ei), "claims", "evidence_index")):
		if a != b:
			add("COUNT_MISMATCH", "%s %d != %s %d" % (x, a, y, b))
	ids, nids = set(), set()
	for c in cs:
		if not isinstance(c, dict):
			add("SCHEMA_TYPE", "claim not an object")
			continue
		cid, nid = c.get("claim_id"), c.get("nanopub_id")
		for k, st in ((cid, ids), (nid, nids)):
			if k in st:
				add("DUPLICATE_ID", "duplicate id %s" % k)
			st.add(k)
		ev = c.get("evidence") if isinstance(c.get("evidence"), dict) else {}
		miss = ["claim." + k for k in REQ_CLAIM if k not in c] + ["evidence." + k for k in REQ_EV if k not in ev]
		if miss:
			add("SCHEMA_MISSING_FIELD", "claim %s missing %s" % (cid, ",".join(miss)))
		if c.get("relation") not in RELATION_VOCAB:
			add("RELATION_NOT_IN_VOCAB", "claim %s relation unmapped" % cid)
		pid = ev.get("paragraph_id")
		pt = (paras.get(pid) or {}).get("text")
		if pt is None:
			add("EVIDENCE_PARAGRAPH_UNKNOWN", "claim %s paragraph unknown" % cid)
			continue
		s, e = ev.get("char_start"), ev.get("char_end")
		if not (isinstance(s, int) and isinstance(e, int) and 0 <= s < e <= len(pt)):
			add("EVIDENCE_OFFSETS_OUT_OF_RANGE", "claim %s offsets invalid" % cid)
		elif pt[s:e] != ev.get("snippet"):
			add("EVIDENCE_ROUNDTRIP_FAILED", "claim %s snippet not verbatim" % cid)
		if not ev.get("snippet"):
			add("EMPTY_EVIDENCE", "claim %s empty snippet" % cid)
		if pid in ep and pt != ep[pid]:
			add("PARAGRAPH_DRIFT", "paragraph %s drifted" % pid)
	if projection(exp["claims"]) != projection(cs):
		add("RECOMPUTE_DRIFT", "claims differ from recompute")
	sm = result.get("summary") if isinstance(result.get("summary"), dict) else {}
	cs2 = [c for c in cs if isinstance(c, dict)]
	act = {"claims": len(cs), "paragraphs": len(paras), "direct": sum(c.get("evidence_type") == "direct" for c in cs2), "indirect": sum(c.get("evidence_type") == "indirect" for c in cs2)}
	for k, v in act.items():
		if sm.get(k) != v:
			add("SUMMARY_MISMATCH", "summary.%s=%r actual=%d" % (k, sm.get(k), v))
	if result.get("output_contract") not in (None, {}, []) and not isinstance(result.get("output_contract_fields"), dict):
		add("CONTRACT_FIELDS_MISSING", "output_contract_fields missing")
	for i, np in enumerate(ns):
		if not isinstance(np, dict) or np.get("id") != (cs[i].get("nanopub_id") if i < len(cs) and isinstance(cs[i], dict) else None):
			add("NANOPUB_LINK_MISMATCH", "nanopub %d id mismatch" % (i + 1))
			break
	return {"ok": not pr, "problems": pr[:60], "stats": {"claims": len(cs), "paragraphs": len(paras), "problems": len(pr), "status": result.get("status")}}

def naive_build(wo):
	claims = []
	for i, p in enumerate(wo["paragraphs"], 1):
		tx = p["text"]
		sn = tx.strip()
		a = tx.find(sn)
		ev = {"snippet": sn, "paragraph_id": p["id"], "page": p.get("page"), "section": p.get("section"), "char_start": a, "char_end": a + len(sn), "sentence_index": 0}
		claims.append({"claim_id": "NC%03d" % i, "text": sn, "relation": "states", "relation_group": relation_group("states"), "evidence": ev,
					   "evidence_type": "direct", "qualifiers": [],
					   "extraction_method": "naive-one-claim-per-paragraph"})
	return {"case_id": wo["case_id"], "status": "naive_baseline", "paper": wo["paper"], "paragraphs": wo["paragraphs"], "claims": claims,
			"summary": {"paragraphs": len(wo["paragraphs"]), "claims": len(claims), "method": "naive-one-claim-per-paragraph"}}

def _med(xs):
	return round(float(statistics.median(xs)), 4) if xs else 0.0


def metrics(res):
	cs = [c for c in (res.get("claims") or []) if isinstance(c, dict)]
	ps = {p.get("id"): p.get("text") or "" for p in (res.get("paragraphs") or []) if isinstance(p, dict)}
	n = len(cs) or 1
	L, R = [], []
	ok = loc = qual = atom = mapped = direct = nc = ns = 0
	for c in cs:
		ev = c.get("evidence") or {}
		sn, tx = ev.get("snippet") or "", c.get("text") or ""
		pt = ps.get(ev.get("paragraph_id"), "")
		s, e = ev.get("char_start"), ev.get("char_end")
		good = isinstance(s, int) and isinstance(e, int) and 0 <= s < e <= len(pt)
		L.append(len(sn))
		R.append(len(sn) / max(1, len(pt)))
		ok += 1 if good and pt[s:e] == sn else 0
		loc += 1 if good else 0
		qual += 1 if c.get("qualifiers") else 0
		atom += 1 if len(tx) <= 220 else 0
		mapped += 1 if relation_group(c.get("relation")) != "descriptive" else 0
		direct += 1 if c.get("evidence_type") == "direct" else 0
		tn = numbers_in(tx)
		if tn:
			nc += 1
			ns += 1 if all(x in numbers_in(sn) for x in tn) else 0
	srcs = res.get("sources") or [res.get("paper") or {}]
	fs = ("title", "authors", "year", "venue", "doi")
	have = sum(sum(1 for f in fs if src.get(f) not in (None, "", [], {})) for src in srcs if isinstance(src, dict))
	r = lambda x: round(x, 4)
	return {"claims_total": len(cs), "atomic_claims": atom, "atomic_ratio": r(atom / n), "mapped_relation_ratio": r(mapped / n), "direct_evidence_ratio": r(direct / n),
			"median_evidence_len": _med(L), "median_evidence_ratio": _med(R), "evidence_verbatim_ratio": r(ok / n), "locator_valid_ratio": r(loc / n),
			"qualifier_bearing_ratio": r(qual / n), "numeric_claims": nc, "numeric_support_ratio": r(ns / nc) if nc else 1.0,
			"source_completeness_ratio": r(have / (max(1, len(srcs)) * len(fs))), "uncertainty_count": len(res.get("uncertainties") or [])}

def compare(wo, res):
	nm, sm = metrics(naive_build(wo)), metrics(res)
	dl = {k: round(sm[k] - nm[k], 4) for k in sm if isinstance(sm.get(k), (int, float)) and isinstance(nm.get(k), (int, float))}
	return {"skill": SKILL, "version": VERSION, "case_id": wo["case_id"],
			"methods": {"naive": {"description": "paragraph-level claims, generic relation, no qualifiers", "metrics": nm},
						"skill": {"description": "clause-level verbatim claims with mapped relations and qualifiers", "metrics": sm}},
			"deltas": dl, "notes": ["deterministic offline metrics; baseline isolates splitting, grounding and mapping gains"]}


def _one_line(m):
	return " ".join(str(m).split())


def cmd_inspect(a):
	raw = load_json(a.input)
	is_wo = looks_like_workorder(raw)
	wo = as_workorder(raw, Path(a.input).resolve().parent, str(a.input))
	ps = wo["paragraphs"]
	pv = raw.get("preserved") if isinstance(raw.get("preserved"), dict) else raw
	info = {"recognized_as": "workorder" if is_wo else "case", "case_id": wo["case_id"], "paragraphs": len(ps),
			"pages": sorted({p.get("page") for p in ps if isinstance(p.get("page"), int)}), "fictional": bool(pv.get("fictional"))}
	print(json.dumps(info, ensure_ascii=False, sort_keys=True))

def cmd_prepare(a):
	raw = load_json(a.input)
	wo = as_workorder(raw, Path(a.input).resolve().parent, str(a.input))
	if not looks_like_workorder(raw):
		wo["preserved"] = preserved_fields(raw)
	if a.output:
		dump_json(a.output, wo)
	print(a.output or json.dumps(wo, ensure_ascii=False, indent=2))

def cmd_run(a):
	data = load_json(a.input)
	is_wo = looks_like_workorder(data)
	wo = as_workorder(data, Path(a.input).resolve().parent, str(a.input))
	res = build_result(wo, raw=None if is_wo else data, input_label=str(a.input))
	if a.output:
		dump_json(a.output, res)
	print(a.output or json.dumps(res, ensure_ascii=False, indent=2))

def cmd_verify(a):
	data, res = load_json(a.input), load_json(a.result)
	rep = verify(data, res, Path(a.input).resolve().parent, str(a.input))
	print(json.dumps(rep, ensure_ascii=False, sort_keys=True))
	return 0 if rep["ok"] else 1


def cmd_compare(a):
	data, res = load_json(a.input), load_json(a.result)
	wo = as_workorder(data, Path(a.input).resolve().parent, str(a.input))
	rep = compare(wo, res)
	if a.output:
		dump_json(a.output, rep)
	out = {"case_id": rep["case_id"], "naive": rep["methods"]["naive"]["metrics"], "skill": rep["methods"]["skill"]["metrics"], "deltas": rep["deltas"]}
	print(json.dumps(out, ensure_ascii=False, sort_keys=True))


def write_claims_csv(path, claims):
	p = Path(path)
	p.parent.mkdir(parents=True, exist_ok=True)
	with p.open("w", encoding="utf8", newline="") as f:
		w = csv.writer(f)
		w.writerow(["claim_id", "relation", "evidence_type", "confidence", "paragraph_id", "char_start", "char_end", "snippet", "text"])
		for c in claims:
			ev = c.get("evidence") or {}
			w.writerow([c["claim_id"], c["relation"], c["evidence_type"], c["confidence"]["level"], ev.get("paragraph_id"), ev.get("char_start"), ev.get("char_end"), ev.get("snippet"), c["text"]])
	return p

def write_report_md(path, rep, info):
	sm = rep["methods"]["skill"]["metrics"]
	ls = ["# reading-nanopubs demo report", "Fictional synthetic sample; not an official case or score.",
		  "case=%s status=%s verify_ok=%s gold_match=%s" % (rep["case_id"], info["status"], info["verify_ok"], info["gold_match"]),
		  "skill: claims=%s atomic_ratio=%s median_evidence_ratio=%s verbatim=%s" % (sm["claims_total"], sm["atomic_ratio"], sm["median_evidence_ratio"], sm["evidence_verbatim_ratio"])]
	Path(path).write_text("\n".join(ls) + "\n", encoding="utf8", newline="\n")

def cmd_demo(a):
	out = Path(a.outdir)
	if out.exists() and (not out.is_dir() or any(out.iterdir())):
		raise NanoError("output directory is not empty: %s" % out)
	out.mkdir(parents=True, exist_ok=True)
	assets = SKILL_ROOT / "assets"
	raw = load_json(assets / "sample-case.json")
	wo = build_workorder(raw, base_dir=assets, source_label="assets/sample-case.json")
	res = build_result(wo, raw=raw, input_label="assets/sample-case.json", command="demo")
	nb, vrep, rep = naive_build(wo), verify(raw, res, assets, "assets/sample-case.json"), compare(wo, res)
	for name, obj in (("result.json", res), ("naive.json", nb), ("verify.json", vrep), ("comparison.json", rep)):
		dump_json(out / name, obj)
	write_claims_csv(out / "claims.csv", res["claims"])
	sm, nm = rep["methods"]["skill"]["metrics"], rep["methods"]["naive"]["metrics"]
	gold = load_json(assets / "sample-expected.json")
	info = {"outdir": str(out), "case_id": res["case_id"], "status": res["status"], "claims": len(res["claims"]), "naive_claims": len(nb["claims"]), "verify_ok": vrep["ok"],
			"gold_match": gold.get("claims") == [[c["claim_id"], c["relation"], c["evidence_type"], c["confidence"]["level"], c["text"]] for c in res["claims"]],
			"skill_atomic_ratio": sm["atomic_ratio"], "naive_atomic_ratio": nm["atomic_ratio"], "skill_median_evidence_ratio": sm["median_evidence_ratio"], "naive_median_evidence_ratio": nm["median_evidence_ratio"]}
	write_report_md(out / "report.md", rep, info)
	print(json.dumps(info, ensure_ascii=False, sort_keys=True))


def build_parser():
	p = argparse.ArgumentParser(prog="nanopubs.py", description="Deterministic offline reading-nanopubs CLI.")
	q = p.add_subparsers(dest="command", required=True)
	for spec in ("inspect:input", "prepare:input:-o", "run:input:-o", "verify:input,result", "compare:input,result:-o", "demo:outdir"):
		bits = spec.split(":")
		s = q.add_parser(bits[0])
		for x in bits[1].split(","):
			s.add_argument(x)
		if len(bits) > 2:
			s.add_argument("-o", "--output")
		s.set_defaults(func=globals()["cmd_" + bits[0]])
	return p

def main(argv=None):
	args = build_parser().parse_args(argv)
	try:
		return args.func(args) or 0
	except Exception as exc:
		print("error: %s" % _one_line(exc), file=sys.stderr)
		return 2


if __name__ == "__main__":
	sys.exit(main())
