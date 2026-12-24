import argparse,csv,json,re,statistics,sys
from pathlib import Path
gy=Path(__file__).resolve().parent
if str(gy)not in sys.path:
	sys.path.insert(0,str(gy))
from nano_io import(SKILL,VERSION,RELATION_VOCAB,STATUSES,SOURCE_FIELDS,NanoError,load_json,dump_json,build_workorder,looks_like_workorder,contract_fields,extract_paper,preserved_fields,canon,sha12,quote_norm,)
from nano_core import build_result,numbers_in,relation_group,curated_claims
DEFAULT_INPUT="/input/case.json"
DEFAULT_OUTPUT="/app/output/result.json"
DEFAULT_INPUT_ALTERNATES=["/input/input.json","/input/data/case.json","/input/case/case.json","/app/input/case.json","case.json"]
CURATION_DEFAULT="/app/work/curation.json"
gl=gy.parent
gs=["case_id","status","task","output_contract","paper","paragraphs","claims","nanopublications","evidence_index","sources","duplicate_groups","uncertainties","checks","summary","questions","answers","confidence_summary","identifiers","output_contract_fields","change_log","ingestion","run"]
gp=["claim_id","nanopub_id","text","subject","relation","relation_group","object","negation","qualifiers","evidence","evidence_type","hedges","split_kind","subject_inherited","confidence","checks","extraction_method"]
gw=["snippet","paragraph_id","page","section","char_start","char_end","sentence_index"]
def resolve_default_input():
	if DEFAULT_INPUT!="/input/case.json":
		return DEFAULT_INPUT
	try:
		if Path(DEFAULT_INPUT).is_file():
			return DEFAULT_INPUT
	except Exception:
		pass
	for _p in DEFAULT_INPUT_ALTERNATES:
		try:
			if Path(_p).is_file():
				return _p
		except Exception:
			pass
	try:
		for _p in sorted(Path("/input").glob("*.json")):
			if _p.name!="case.json"and _p.is_file():
				return str(_p)
	except Exception:
		pass
	return DEFAULT_INPUT
def gm(a):
	return getattr(a,"input",None)or getattr(a,"input_opt",None)or resolve_default_input()
def gf(data,base_dir=None,source_label=None):
	return data if looks_like_workorder(data)else build_workorder(data,base_dir=base_dir,source_label=source_label)
def go(claims):
	_a=[]
	for c in claims:
		if isinstance(c,dict):
			ev=c.get("evidence")or{}
			_a.append([c.get("claim_id"),c.get("text"),c.get("relation"),ev.get("paragraph_id"),ev.get("char_start"),ev.get("char_end"),c.get("evidence_type"),(c.get("confidence")or{}).get("level"),[x.get("code")for x in(c.get("checks")or[])if isinstance(x,dict)]])
		else:
			_a.append(None)
	return _a
def gx(data,result,base_dir=None,source_label=None):
	if not isinstance(result,dict):
		return{"ok":False,"problems":[{"code":"NOT_AN_OBJECT","detail":"result must be an object"}],"stats":{}}
	pr=[]
	_b=lambda c,d:pr.append({"code":c,"detail":d})
	_g=looks_like_workorder(data)
	wo=gf(data,base_dir,source_label)
	_e=build_result(wo,raw=None if _g else data,input_label=source_label)
	_h=[k for k in gs if k not in result]
	if _h:
		_b("SCHEMA_MISSING_FIELD","top missing: "+",".join(_h))
	_cl=result.get("change_log")
	if not isinstance(_cl,list)or any(not isinstance(x,dict)or not x.get("stage")or not x.get("action")for x in _cl):
		_b("CHANGE_LOG_INVALID","change_log must be a list of objects with stage/action")
	_sr=result.get("sources")
	if isinstance(_sr,list)and _sr and isinstance(_sr[0],dict):
		_pid=(result.get("paper")or{}).get("source_id")if isinstance(result.get("paper"),dict)else None
		if _pid and _sr[0].get("source_id")!=_pid:
			_b("SOURCE_ID_MISMATCH","sources[0].source_id differs from paper.source_id")
	if result.get("case_id")!=_e["case_id"]:
		_b("CASE_ID_MISMATCH","case_id mismatch")
	if result.get("status")not in STATUSES:
		_b("BAD_STATUS","bad status")
	cs=result.get("claims")
	if not isinstance(cs,list):
		_b("SCHEMA_TYPE","claims not a list")
		cs=[]
	ns=result.get("nanopublications")if isinstance(result.get("nanopublications"),list)else[]
	ei=result.get("evidence_index")if isinstance(result.get("evidence_index"),list)else[]
	_k={p.get("id"):p for p in(result.get("paragraphs")or[])if isinstance(p,dict)and p.get("id")is not None}
	ep={p["id"]:p["text"]for p in _e["paragraphs"]}
	_cm=bool(isinstance(result.get("run"),dict)and str(result["run"].get("mode")or"").startswith("curated"))
	for a,b,x,y in((len(cs),len(ns),"claims","nanopublications"),(len(cs),len(ei),"claims","evidence_index")):
		if a!=b:
			_b("COUNT_MISMATCH","%s %d != %s %d"%(x,a,y,b))
	_f,_j=set(),set()
	for c in cs:
		if not isinstance(c,dict):
			_b("SCHEMA_TYPE","claim not an object")
			continue
		_c,_i=c.get("claim_id"),c.get("nanopub_id")
		for k,st in((_c,_f),(_i,_j)):
			if k in st:
				_b("DUPLICATE_ID","duplicate id %s"%k)
			st.add(k)
		ev=c.get("evidence")if isinstance(c.get("evidence"),dict)else{}
		_h=["claim."+k for k in gp if k not in c]+["evidence."+k for k in gw if k not in ev]
		if _h:
			_b("SCHEMA_MISSING_FIELD","claim %s missing %s"%(_c,",".join(_h)))
		if c.get("relation")not in RELATION_VOCAB:
			_b("RELATION_NOT_IN_VOCAB","claim %s relation unmapped"%_c)
		_l=ev.get("paragraph_id")
		pt=(_k.get(_l)or{}).get("text")
		if pt is None:
			_b("EVIDENCE_PARAGRAPH_UNKNOWN","claim %s paragraph unknown"%_c)
			continue
		s,e=ev.get("char_start"),ev.get("char_end")
		if not(isinstance(s,int)and isinstance(e,int)and 0<=s<e<=len(pt)):
			_b("EVIDENCE_OFFSETS_OUT_OF_RANGE","claim %s offsets invalid"%_c)
		elif pt[s:e]!=ev.get("snippet"):
			_b("EVIDENCE_ROUNDTRIP_FAILED","claim %s snippet not verbatim"%_c)
		if not ev.get("snippet"):
			_b("EMPTY_EVIDENCE","claim %s empty snippet"%_c)
		if _l in ep and pt!=ep[_l]:
			_b("PARAGRAPH_DRIFT","paragraph %s drifted"%_l)
		cu=c.get("curation")
		if isinstance(cu,dict):
			_q=cu.get("quote")
			_okq=isinstance(_q,str)and bool(_q.strip())
			if _okq and cu.get("matched")=="ellipsis":
				_ps=[x.strip()for x in re.split(r"(?:\s*(?:\.{2,}|…)\s*)+",quote_norm(_q))if x.strip()]
				_sn=quote_norm(ev.get("snippet")or"")
				_cur=0;_okq=bool(_ps)
				for _x in _ps:
					_p=_sn.find(_x,_cur)
					if _p<0:
						_okq=False;break
					_cur=_p+len(_x)
			elif _okq:
				_okq=quote_norm(_q)==quote_norm(ev.get("snippet")or"")
			if not _okq:
				_b("CURATION_QUOTE_MISMATCH","claim %s curation quote differs from snippet"%_c)
			if cu.get("matched")not in("exact","normalized","ellipsis"):
				_b("CURATION_QUOTE_MISMATCH","claim %s curation matched flag invalid"%_c)
		if _cm:
			_si,_ei=s if isinstance(s,int)else -1,e if isinstance(e,int)else -1
			_ni="urn:nanopub:claim:"+sha12("%s|%s|%d|%d|%s"%(_e["case_id"],_l,_si,_ei,c.get("text")or""))
			if c.get("nanopub_id")!=_ni:
				_b("NANOPUB_ID_MISMATCH","claim %s nanopub_id does not match content"%_c)
	_cur_mode=_cm
	if not _cur_mode:
		if go(_e["claims"])!=go(cs):
			_b("RECOMPUTE_DRIFT","claims differ from recompute")
	elif not isinstance(result.get("run"),dict)or result["run"].get("curated")is not True:
		_b("CURATION_FLAG_MISSING","curated result must set run.curated=true")
	sm=result.get("summary")if isinstance(result.get("summary"),dict)else{}
	_d=[c for c in cs if isinstance(c,dict)]
	_a={"claims":len(cs),"paragraphs":len(_k),"direct":sum(c.get("evidence_type")=="direct" for c in _d),"indirect":sum(c.get("evidence_type")=="indirect" for c in _d)}
	for k,v in _a.items():
		if sm.get(k)!=v:
			_b("SUMMARY_MISMATCH","summary.%s=%r actual=%d"%(k,sm.get(k),v))
	for k,v in{"curated":sum(1 for c in _d if isinstance(c.get("curation"),dict)),"restated":sum(1 for c in _d if isinstance(c.get("curation"),dict)and c.get("text")!=((c.get("evidence")or{}).get("snippet"))and not c.get("subject_inherited"))}.items():
		if k in sm and sm.get(k)!=v:
			_b("SUMMARY_MISMATCH","summary.%s=%r actual=%d"%(k,sm.get(k),v))
	if result.get("output_contract")not in(None,{},[])and not isinstance(result.get("output_contract_fields"),dict):
		_b("CONTRACT_FIELDS_MISSING","output_contract_fields missing")
	for i,np in enumerate(ns):
		if not isinstance(np,dict)or np.get("id")!=(cs[i].get("nanopub_id")if i<len(cs)and isinstance(cs[i],dict)else None):
			_b("NANOPUB_LINK_MISMATCH","nanopub %d id mismatch"%(i+1))
			break
	for i,np in enumerate(ns):
		if not isinstance(np,dict):
			continue
		cl=cs[i]if i<len(cs)and isinstance(cs[i],dict)else{}
		for k in("id","assertion","provenance","publication_info","confidence","checks"):
			if k not in np:
				_b("NANOPUB_MISSING_FIELD","nanopub %d missing %s"%(i+1,k))
		ass=np.get("assertion")if isinstance(np.get("assertion"),dict)else{}
		prov=np.get("provenance")if isinstance(np.get("provenance"),dict)else{}
		pe=prov.get("evidence")if isinstance(prov.get("evidence"),dict)else{}
		ce=cl.get("evidence")if isinstance(cl.get("evidence"),dict)else{}
		if ass.get("claim_id")!=cl.get("claim_id")or ass.get("text")!=cl.get("text")or ass.get("relation")!=cl.get("relation"):
			_b("NANOPUB_ASSERTION_MISMATCH","nanopub %d assertion differs from claim"%(i+1))
		if pe.get("snippet")!=ce.get("snippet")or(pe.get("locator")or{}).get("char_start")!=ce.get("char_start")or(pe.get("locator")or{}).get("char_end")!=ce.get("char_end"):
			_b("NANOPUB_PROVENANCE_MISMATCH","nanopub %d provenance evidence differs from claim"%(i+1))
		src=prov.get("source")if isinstance(prov.get("source"),dict)else{}
		if not src.get("source_id"):
			_b("NANOPUB_SOURCE_MISSING","nanopub %d provenance.source lacks source_id"%(i+1))
	for c in _d:
		if c.get("relation_group")!=relation_group(c.get("relation")):
			_b("RELATION_GROUP_MISMATCH","claim %s relation_group inconsistent"%(c.get("claim_id")))
		cf=c.get("confidence")if isinstance(c.get("confidence"),dict)else{}
		if cf.get("level")not in("high","medium","low")or not isinstance(cf.get("basis"),list)or not cf.get("basis"):
			_b("CONFIDENCE_BASIS_MISSING","claim %s confidence basis invalid"%(c.get("claim_id")))
		ce=c.get("evidence")if isinstance(c.get("evidence"),dict)else{}
		ptxt=((_k.get(ce.get("paragraph_id"))or{}).get("text"))if isinstance(_k.get(ce.get("paragraph_id")),dict)else None
		for q in c.get("qualifiers")or[]:
			if isinstance(q,dict)and isinstance(ptxt,str):
				qs,qe,qt=q.get("char_start"),q.get("char_end"),q.get("text")
				if not(isinstance(qt,str)and qt and isinstance(qs,int)and isinstance(qe,int)and 0<=qs<qe<=len(ptxt)and ptxt[qs:qe].endswith(qt)and len(ptxt[qs:qe])<=len(qt)+30):
					_b("QUALIFIER_OFFSETS_INVALID","claim %s qualifier offsets invalid"%(c.get("claim_id")))
	for e in ei:
		if isinstance(e,dict):
			ce=(_k.get(e.get("paragraph_id"))or{}).get("text")if isinstance(_k.get(e.get("paragraph_id")),dict)else None
			es,ee=e.get("char_start"),e.get("char_end")
			if not(isinstance(ce,str)and isinstance(es,int)and isinstance(ee,int)and 0<=es<ee<=len(ce)and ce[es:ee]==e.get("snippet")):
				_b("EVIDENCE_INDEX_ROUNDTRIP_FAILED","evidence %s not verbatim"%(e.get("evidence_id")))
	qa=result.get("answers")
	if qa is None:
		_b("ANSWERS_MISSING","answers missing")
	elif not isinstance(qa,list):
		_b("ANSWERS_INVALID","answers not a list")
	else:
		_aseen=set()
		for a in qa:
			if not isinstance(a,dict):
				_b("ANSWERS_INVALID","answer entry is not an object");continue
			aid=a.get("answer_id")
			if not aid or aid in _aseen:
				_b("ANSWERS_INVALID","answer id missing or duplicate: %r"%aid)
			if aid:
				_aseen.add(aid)
			st=a.get("status")
			if st not in("answered","not_reported"):
				_b("ANSWERS_INVALID","answer %s bad status %r"%(aid,st))
			evs=a.get("evidence")
			if st=="answered":
				_at=a.get("answer")
				if not(isinstance(_at,str)and _at.strip())or not isinstance(evs,list)or not evs:
					_b("ANSWER_EVIDENCE_MISSING","answer %s lacks answer text or evidence"%aid)
				else:
					for e in evs:
						if not isinstance(e,dict):
							_b("ANSWER_EVIDENCE_ROUNDTRIP_FAILED","answer %s evidence not an object"%aid);continue
						pt2=(_k.get(e.get("paragraph_id"))or{}).get("text")
						es,ee=e.get("char_start"),e.get("char_end")
						if not(isinstance(pt2,str)and isinstance(es,int)and isinstance(ee,int)and 0<=es<ee<=len(pt2)and pt2[es:ee]==e.get("snippet")):
							_b("ANSWER_EVIDENCE_ROUNDTRIP_FAILED","answer %s evidence not verbatim"%aid)
						elif e.get("snippet")!=_at and not(isinstance(pt2,str)and _at in pt2):
							_b("ANSWER_TEXT_UNSUPPORTED","answer %s text not found verbatim in its paragraph"%aid)
	if result.get("questions")is not None and not isinstance(result.get("questions"),list):
		_b("QUESTIONS_INVALID","questions not a list")
	csum=result.get("confidence_summary")
	if csum is None:
		_b("CONFIDENCE_SUMMARY_MISSING","confidence_summary missing")
	elif not isinstance(csum,dict)or not isinstance(csum.get("claims"),dict):
		_b("CONFIDENCE_SUMMARY_INVALID","confidence_summary must be an object with claims counts")
	else:
		for _lv in("high","medium","low"):
			_n=sum(1 for c in _d if isinstance(c.get("confidence"),dict)and c["confidence"].get("level")==_lv)
			if csum["claims"].get(_lv)!=_n:
				_b("CONFIDENCE_SUMMARY_MISMATCH","confidence_summary.claims.%s=%r actual=%d"%(_lv,csum["claims"].get(_lv),_n))
	ids=result.get("identifiers")
	if ids is None:
		_b("IDENTIFIERS_MISSING","identifiers missing")
	elif not isinstance(ids,dict):
		_b("IDENTIFIERS_INVALID","identifiers must be an object")
	else:
		if ids.get("claim_ids")!=[c.get("claim_id")for c in _d]:
			_b("IDENTIFIERS_MISMATCH","identifiers.claim_ids differ from claims")
		if ids.get("nanopub_ids")!=[c.get("nanopub_id")for c in _d]:
			_b("IDENTIFIERS_MISMATCH","identifiers.nanopub_ids differ from claims")
		if isinstance(qa,list)and ids.get("answer_ids")!=[a.get("answer_id")for a in qa if isinstance(a,dict)]:
			_b("IDENTIFIERS_MISMATCH","identifiers.answer_ids differ from answers")
	return{"ok":not pr,"problems":pr[:80],"stats":{"claims":len(cs),"paragraphs":len(_k),"problems":len(pr),"status":result.get("status")}}
def gk(wo):
	_a=[]
	for i,p in enumerate(wo["paragraphs"],1):
		tx=p["text"]
		sn=tx.strip()
		a=tx.find(sn)
		ev={"snippet":sn,"paragraph_id":p["id"],"page":p.get("page"),"section":p.get("section"),"char_start":a,"char_end":a+len(sn),"sentence_index":0}
		_a.append({"claim_id":"NC%03d"%i,"text":sn,"relation":"states","relation_group":relation_group("states"),"evidence":ev,"evidence_type":"direct","qualifiers":[],"extraction_method":"naive-one-claim-per-paragraph"})
	return{"case_id":wo["case_id"],"status":"naive_baseline","paper":wo["paper"],"paragraphs":wo["paragraphs"],"claims":_a,"summary":{"paragraphs":len(wo["paragraphs"]),"claims":len(_a),"method":"naive-one-claim-per-paragraph"}}
def gz(xs):
	return round(float(statistics.median(xs)),4)if xs else 0.0
def gv(res):
	cs=[c for c in(res.get("claims")or[])if isinstance(c,dict)]
	ps={p.get("id"):p.get("text")or "" for p in(res.get("paragraphs")or[])if isinstance(p,dict)}
	n=len(cs)or 1
	L,R=[],[]
	ok=_e=_g=_a=_f=_b=nc=ns=0
	for c in cs:
		ev=c.get("evidence")or{}
		sn,tx=ev.get("snippet")or "",c.get("text")or ""
		pt=ps.get(ev.get("paragraph_id"),"")
		s,e=ev.get("char_start"),ev.get("char_end")
		_c=isinstance(s,int)and isinstance(e,int)and 0<=s<e<=len(pt)
		L.append(len(sn))
		R.append(len(sn)/max(1,len(pt)))
		ok+=1 if _c and pt[s:e]==sn else 0
		_e+=1 if _c else 0
		_g+=1 if c.get("qualifiers")else 0
		_a+=1 if len(tx)<=220 else 0
		_f+=1 if relation_group(c.get("relation"))!="descriptive" else 0
		_b+=1 if c.get("evidence_type")=="direct" else 0
		tn=numbers_in(tx)
		if tn:
			nc+=1
			ns+=1 if all(x in numbers_in(sn)for x in tn)else 0
	_h=res.get("sources")or[res.get("paper")or{}]
	fs=("title","authors","year","venue","doi")
	_d=sum(sum(1 for f in fs if src.get(f)not in(None,"",[],{}))for src in _h if isinstance(src,dict))
	r=lambda x:round(x,4)
	return{"claims_total":len(cs),"atomic_claims":_a,"atomic_ratio":r(_a/n),"mapped_relation_ratio":r(_f/n),"direct_evidence_ratio":r(_b/n),"median_evidence_len":gz(L),"median_evidence_ratio":gz(R),"evidence_verbatim_ratio":r(ok/n),"locator_valid_ratio":r(_e/n),"qualifier_bearing_ratio":r(_g/n),"numeric_claims":nc,"numeric_support_ratio":r(ns/nc)if nc else 1.0,"source_completeness_ratio":r(_d/(max(1,len(_h))*len(fs))),"uncertainty_count":len(res.get("uncertainties")or[])}
def gu(wo,res):
	nm,sm=gv(gk(wo)),gv(res)
	dl={k:round(sm[k]-nm[k],4)for k in sm if isinstance(sm.get(k),(int,float))and isinstance(nm.get(k),(int,float))}
	return{"skill":SKILL,"version":VERSION,"case_id":wo["case_id"],"methods":{"naive":{"description":"paragraph-level claims, generic relation, no qualifiers","metrics":nm},"skill":{"description":"clause-level verbatim claims with mapped relations and qualifiers","metrics":sm}},"deltas":dl,"notes":["deterministic offline metrics; baseline isolates splitting, grounding and mapping gains"]}
def gq(m):
	return " ".join(str(m).split())
def ge(path,obj):
	try:
		dump_json(path,obj)
		return path
	except Exception:
		if str(path)==DEFAULT_OUTPUT:
			try:
				dump_json("/app/work/result.json",obj)
				return "/app/work/result.json"
			except Exception:
				pass
		raise
gprint=120000
def gput(obj,path=None,label="result"):
	s=json.dumps(obj,ensure_ascii=False,indent=2)
	if path:
		print(ge(path,obj));return
	if len(s.encode("utf8"))<=gprint:
		print(s);return
	_b="/app/work/%s.json"%label
	try:
		dump_json(_b,obj)
		print(json.dumps({"ok":True,"truncated_stdout":True,"output":_b,"status":obj.get("status")if isinstance(obj,dict)else None,"claims":len(obj.get("claims")or[])if isinstance(obj,dict)else None},ensure_ascii=False))
		return
	except Exception:
		pass
	print(json.dumps({"ok":True,"truncated_stdout":True,"status":obj.get("status")if isinstance(obj,dict)else None,"claims":len(obj.get("claims")or[])if isinstance(obj,dict)else None,"note":"output exceeded the 120KB stdout budget; rerun with -o to write the full result file"},ensure_ascii=False))
def gqa(paper):
	paper=paper if isinstance(paper,dict)else{}
	return{"questions":[],"answers":[],"confidence_summary":{"claims":{"high":0,"medium":0,"low":0},"answers":{"high":0,"medium":0,"low":0},"basis_counts":{},"note":"heuristic confidence levels, not calibrated probabilities","method_version":VERSION},"identifiers":{"source_id":paper.get("source_id"),"title":paper.get("title"),"doi":paper.get("doi"),"url":paper.get("url"),"paper_identifier":paper.get("identifier"),"claim_ids":[],"nanopub_ids":[],"answer_ids":[]}}
def gff(input_label,raw,error):
	d=raw if isinstance(raw,dict)else{}
	_b="%s: %s"%(type(error).__name__ if error else"InputError",gq(error)if error else"input unavailable")
	_d=("run stopped before extraction: "+_b)[:300]
	_ac="internal_error"if error and not isinstance(error,NanoError)else"input_error"
	cs=next((str(x[k]).strip()for x in(d,)for k in("case_id","caseId","id")if isinstance(x.get(k),(str,int))and not isinstance(x.get(k),bool)and str(x[k]).strip()),None)or"unknown-"+sha12(canon({"input":str(input_label),"error":_b}))
	ct=next((d[k]for k in("output_contract","output_spec","required_fields","contract")if d.get(k)not in(None,"")),None)
	tk=next((d[k]for k in("task","task_description","instruction")if d.get(k)not in(None,"")),None)
	_h={"case_id":cs,"status":"cannot_determine","task":canon(tk)if isinstance(tk,dict)else tk,"output_contract":ct,"paper":{"title":None,"authors":None,"year":None,"doi":None,"venue":None,"version":None,"url":None,"identifier":None,"missing_fields":[],"source_id":"urn:nanopub:source:"+sha12("empty")},"paragraphs":[],"claims":[],"nanopublications":[],"evidence_index":[],"sources":[],"duplicate_groups":[],"uncertainties":[{"uid":"U001","code":"INTERNAL_ERROR"if error and not isinstance(error,NanoError)else"INPUT_ERROR","severity":"warn","message":_d,"related_claim":None}],"checks":[],"summary":{"paragraphs":0,"sentences":0,"raw_clauses":0,"claims":0,"duplicates_removed":0,"direct":0,"indirect":0,"confidence":{"high":0,"medium":0,"low":0},"relations":{},"check_counts":{},"uncertainties":{"info":0,"warn":1,"error":0},"evidence_verbatim":0,"source_missing_fields":[]},"change_log":[{"change_id":"CH001","stage":"fallback","action":_ac,"detail":_d[:240]},{"change_id":"CH002","stage":"export","action":"honest_empty_result","detail":"status=cannot_determine; claims=0; degraded output; no fabricated content"}],"ingestion":{"norm_rule":"collapse_whitespace","blocks_found":0,"paragraphs":0,"skipped":[],"fallback":True,"reason":_d},"run":{"skill":SKILL,"version":VERSION,"command":"run-fallback","input":str(input_label),"deterministic":True,"mode":"fallback-honest-empty","notes":["extraction did not complete; no claims are reported rather than fabricating content","error summary: "+_b[:200]]}}
	try:
		_h.update(gqa(_h.get("paper")))
	except Exception:
		pass
	try:
		_h["output_contract_fields"]=contract_fields(ct,_h)
	except Exception:
		_h["output_contract_fields"]={}
	return _h
def gb(input_label,raw,error):
	d=raw if isinstance(raw,dict)else{}
	_b="%s: %s"%(type(error).__name__ if error else "InputError",gq(error)if error else "input unavailable")
	_d=("run stopped before extraction: "+_b)[:300]
	_c={}
	for k in("case_id","caseId","id","paper","source","publication","metadata","title","authors","year","doi","venue","version","url","identifier","task","task_description","instruction","output_contract","output_spec","required_fields","contract","questions","question","question_list","question_set","queries","qa","qa_pairs","question_answers"):
		if k in d:
			v=d[k]
			_c[k]={a:b for a,b in v.items()if a!="abstract"}if k=="paper" and isinstance(v,dict)else v
	_a="INPUT_ERROR" if(error is None or isinstance(error,NanoError))else "INTERNAL_ERROR"
	try:
		wo=build_workorder(_c)
		_e=build_result(wo,raw=d,input_label=str(input_label),command="run-fallback")
	except Exception:
		_c={}
		cs=next((str(d2[k]).strip()for d2 in(d,)for k in("case_id","caseId","id")if isinstance(d2.get(k),(str,int))and not isinstance(d2.get(k),bool)and str(d2[k]).strip()),None)or "unknown-"+sha12(canon({"input":str(input_label),"error":_b}))
		ct=next((d[k]for k in("output_contract","output_spec","required_fields","contract")if d.get(k)not in(None,"")),None)
		tk=next((d[k]for k in("task","task_description","instruction")if d.get(k)not in(None,"")),None)
		_e=dict(preserved_fields(d));_e.update({"case_id":cs,"status":"cannot_determine","task":canon(tk)if isinstance(tk,dict)else tk,"output_contract":ct,"paper":extract_paper(d),"paragraphs":[],"claims":[],"nanopublications":[],"evidence_index":[],"sources":[],"duplicate_groups":[],"checks":[],"uncertainties":[],"summary":{"paragraphs":0,"sentences":0,"raw_clauses":0,"claims":0,"duplicates_removed":0,"direct":0,"indirect":0,"confidence":{"high":0,"medium":0,"low":0},"relations":{},"check_counts":{},"uncertainties":{"info":0,"warn":1,"error":0},"evidence_verbatim":0,"source_missing_fields":[]},"ingestion":{"norm_rule":"collapse_whitespace","blocks_found":0,"paragraphs":0,"skipped":[],"fallback":True,"reason":_d},"run":{"skill":SKILL,"version":VERSION,"command":"run-fallback","input":str(input_label),"deterministic":True,"mode":"fallback-honest-empty","notes":["extraction did not complete; no claims are reported rather than fabricating content","error summary: "+_b[:200]]}})
	_e.update(gqa(_e.get("paper")))
	u=[{"uid":"U000","code":_a,"severity":"warn","message":_d,"related_claim":None}]+_e["uncertainties"]
	for i,x in enumerate(u,1):
		x["uid"]="U%03d"%i
	_e["uncertainties"]=u
	_e["summary"]["uncertainties"][_a]=_e["summary"]["uncertainties"].get(_a,0)+1
	_e["status"]="cannot_determine"
	_e["ingestion"].update(fallback=True,reason=_d)
	_e["run"].update(command="run-fallback",mode="fallback-honest-empty",notes=["extraction did not complete; no claims are reported rather than fabricating content","error summary: "+_b[:200]])
	_e["change_log"]=[{"change_id":"CH001","stage":"fallback","action":_a.lower(),"detail":_d[:240]},{"change_id":"CH002","stage":"export","action":"honest_empty_result","detail":"status=cannot_determine; claims=%d; degraded output; no fabricated content"%len(_e.get("claims")or[])}]
	if not _c:
		_e["case_id"]="unknown-"+sha12(canon({"input":str(input_label),"error":_b}))
		_e["output_contract_fields"]=contract_fields(_e.get("output_contract"),_e)
	return _e
def gi(a):
	_b=gm(a)
	_d=load_json(_b)
	_c=looks_like_workorder(_d)
	wo=gf(_d,Path(_b).resolve().parent,str(_b))
	ps=wo["paragraphs"]
	pv=_d.get("preserved")if isinstance(_d.get("preserved"),dict)else _d
	_a={"recognized_as":"workorder" if _c else "case","case_id":wo["case_id"],"paragraphs":len(ps),"pages":sorted({p.get("page")for p in ps if isinstance(p.get("page"),int)}),"fictional":bool(pv.get("fictional"))}
	print(json.dumps(_a,ensure_ascii=False,sort_keys=True))
def gj(a):
	_a=gm(a)
	_b=load_json(_a)
	wo=gf(_b,Path(_a).resolve().parent,str(_a))
	if not looks_like_workorder(_b):
		wo["preserved"]=preserved_fields(_b)
	gput(wo,a.output,"workorder")
def gt(a):
	_g,_e=getattr(a,"input",None),getattr(a,"input_opt",None)
	_b=_g or _e or resolve_default_input()
	_f=getattr(a,"output",None)
	_d=not(_g or _e)or str(_b).strip()==DEFAULT_INPUT
	if _d and not _f:
		_f=DEFAULT_OUTPUT
	try:
		_a=load_json(_b)
	except Exception as exc:
		try:
			_h=gb(_b,None,exc)
		except Exception:
			_h=gff(_b,None,exc)
		try:
			gput(_h,_f)
		except Exception:
			try:
				gput(_h,None)
			except Exception:
				pass
		print("error: %s"%gq(exc),file=sys.stderr)
		return 0
	try:
		_c=looks_like_workorder(_a)
		wo=gf(_a,Path(_b).resolve().parent,str(_b))
		_h=build_result(wo,raw=None if _c else _a,input_label=str(_b))
	except Exception as exc:
		try:
			_h=gb(_b,_a,exc)
		except Exception:
			_h=gff(_b,_a,exc)
		try:
			gput(_h,_f)
		except Exception:
			try:
				gput(_h,None)
			except Exception:
				pass
		print("error: %s"%gq(exc),file=sys.stderr)
		return 0
	try:
		gput(_h,_f)
	except Exception as exc:
		print("error: %s"%gq(exc),file=sys.stderr)
		try:
			gput(_h,None)
		except Exception:
			pass
	return 0
def gn(a):
	try:
		_a,_c=load_json(a.input),load_json(a.result)
		_b=gx(_a,_c,Path(a.input).resolve().parent,str(a.input))
	except Exception as exc:
		_b={"ok":False,"problems":[{"code":"INPUT_ERROR","detail":gq(exc)}],"stats":{}}
		print(json.dumps(_b,ensure_ascii=False,sort_keys=True))
		print("error: %s"%gq(exc),file=sys.stderr)
		return 0
	print(json.dumps(_b,ensure_ascii=False,sort_keys=True))
	return 0
def gh(a):
	_a,_d=load_json(a.input),load_json(a.result)
	wo=gf(_a,Path(a.input).resolve().parent,str(a.input))
	_c=gu(wo,_d)
	if a.output:
		dump_json(a.output,_c)
	_b={"case_id":_c["case_id"],"naive":_c["methods"]["naive"]["metrics"],"skill":_c["methods"]["skill"]["metrics"],"deltas":_c["deltas"]}
	print(json.dumps(_b,ensure_ascii=False,sort_keys=True))
def ga(path,claims):
	p=Path(path)
	p.parent.mkdir(parents=True,exist_ok=True)
	with p.open("w",encoding="utf8",newline="")as f:
		w=csv.writer(f)
		w.writerow(["claim_id","relation","evidence_type","confidence","paragraph_id","char_start","char_end","snippet","text"])
		for c in claims:
			ev=c.get("evidence")or{}
			w.writerow([c["claim_id"],c["relation"],c["evidence_type"],c["confidence"]["level"],ev.get("paragraph_id"),ev.get("char_start"),ev.get("char_end"),ev.get("snippet"),c["text"]])
	return p
def gc(path,rep,info):
	sm=rep["methods"]["skill"]["metrics"]
	ls=["# reading-nanopubs demo report","Fictional synthetic sample; not an official case or score.","case=%s status=%s verify_ok=%s gold_match=%s"%(rep["case_id"],info["status"],info["verify_ok"],info["gold_match"]),"skill: claims=%s atomic_ratio=%s median_evidence_ratio=%s verbatim=%s"%(sm["claims_total"],sm["atomic_ratio"],sm["median_evidence_ratio"],sm["evidence_verbatim_ratio"])]
	Path(path).write_text("\n".join(ls)+"\n",encoding="utf8",newline="\n")
def gr(a):
	_f=Path(a.outdir)
	if _f.exists()and(not _f.is_dir()or any(_f.iterdir())):
		raise NanoError("output directory is not empty: %s"%_f)
	_f.mkdir(parents=True,exist_ok=True)
	_a=gl/"assets"
	_g=load_json(_a/"sample-case.json")
	wo=build_workorder(_g,base_dir=_a,source_label="assets/sample-case.json")
	_i=build_result(wo,raw=_g,input_label="assets/sample-case.json",command="demo")
	nb,_j,_h=gk(wo),gx(_g,_i,_a,"assets/sample-case.json"),gu(wo,_i)
	for _d,_e in(("result.json",_i),("naive.json",nb),("verify.json",_j),("comparison.json",_h)):
		dump_json(_f/_d,_e)
	ga(_f/"claims.csv",_i["claims"])
	sm,nm=_h["methods"]["skill"]["metrics"],_h["methods"]["naive"]["metrics"]
	_b=load_json(_a/"sample-expected.json")
	_c={"outdir":str(_f),"case_id":_i["case_id"],"status":_i["status"],"claims":len(_i["claims"]),"naive_claims":len(nb["claims"]),"verify_ok":_j["ok"],"gold_match":_b.get("claims")==[[c["claim_id"],c["relation"],c["evidence_type"],c["confidence"]["level"],c["text"]]for c in _i["claims"]],"skill_atomic_ratio":sm["atomic_ratio"],"naive_atomic_ratio":nm["atomic_ratio"],"skill_median_evidence_ratio":sm["median_evidence_ratio"],"naive_median_evidence_ratio":nm["median_evidence_ratio"]}
	gc(_f/"report.md",_h,_c)
	print(json.dumps(_c,ensure_ascii=False,sort_keys=True))
def gproj(claims):
	_out=[]
	for c in claims:
		if not isinstance(c,dict):
			continue
		ev=c.get("evidence")or{}
		_out.append({"text":c.get("text"),"subject":c.get("subject"),"relation":c.get("relation"),"object":c.get("object"),"negation":bool(c.get("negation")),"evidence_type":c.get("evidence_type"),"snippet":ev.get("snippet"),"char_start":ev.get("char_start"),"char_end":ev.get("char_end")})
	return _out
def gans(res):
	cs=[c for c in(res.get("claims")or[])if isinstance(c,dict)]
	uns=[u for u in(res.get("uncertainties")or[])if isinstance(u,dict)]
	def texts(pred):
		return[c.get("text")for c in cs if pred(c)]
	def codes(c):
		return[k.get("code")for k in(c.get("checks")or[])if isinstance(k,dict)]
	_nr={u.get("related_claim")for u in uns if u.get("code")=="NOT_REPORTED"}
	_ru={u.get("related_claim")for u in uns if u.get("code")=="REPORTED_UNCERTAINTY"}
	_ev=[e for e in(res.get("evidence_index")or[])if isinstance(e,dict)]
	return{
		"indirect_claims":texts(lambda c:c.get("evidence_type")=="indirect"),
		"negated_claims":texts(lambda c:bool(c.get("negation"))),
		"not_reported_claims":texts(lambda c:c.get("claim_id")in _nr),
		"reported_uncertainty_claims":texts(lambda c:c.get("claim_id")in _ru),
		"duplicate_kept":sorted(g.get("kept")for g in(res.get("duplicate_groups")or[])if isinstance(g,dict)),
		"duplicate_removed":sum(len(g.get("duplicates")or[])for g in(res.get("duplicate_groups")or[])if isinstance(g,dict)),
		"numeric_conflict_claims":texts(lambda c:"NUMERIC_CONFLICT"in codes(c)),
		"no_effect_claims":texts(lambda c:c.get("relation")=="no_effect"),
		"relation_counts":{k:sum(1 for c in cs if c.get("relation")==k)for k in sorted({c.get("relation")for c in cs if c.get("relation")})},
		"qualifier_types":sorted({q.get("type")for c in cs for q in(c.get("qualifiers")or[])if isinstance(q,dict)and q.get("type")}),
		"evidence_verbatim_all":bool(cs)and all(e.get("verbatim")for e in _ev)and len(_ev)==len(cs),
	}
def gbm(a):
	_assets=gl/"assets"
	case=load_json(_assets/"benchmark-case.json")
	gold=load_json(_assets/"benchmark-expected.json")
	wo=build_workorder(case,base_dir=_assets,source_label="assets/benchmark-case.json")
	res=build_result(wo,raw=case,input_label="assets/benchmark-case.json",command="benchmark")
	ver=gx(case,res,_assets,"assets/benchmark-case.json")
	cmp=gu(wo,res)
	gcl=gold.get("claims")or[]
	proj=gproj(res.get("claims")or[])
	matches=sum(1 for i,g in enumerate(gcl)if i<len(proj)and g==proj[i])
	answers=gans(res)
	expected=gold.get("answers")or{}
	passed=[q for q in expected if answers.get(q)==expected[q]]
	report={"benchmark":gold.get("benchmark_id"),"fictional":True,"note":"fictional synthetic benchmark; not an official case or score","case_id":res["case_id"],"status":res["status"],"verify_ok":ver["ok"],"gold_total":len(gcl),"gold_matches":matches,"gold_match":bool(gcl)and matches==len(gcl)and len(proj)==len(gcl),"questions_total":len(expected),"questions_passed":len(passed),"questions_mismatch":sorted(q for q in expected if q not in passed),"skill_metrics":cmp["methods"]["skill"]["metrics"],"naive_metrics":cmp["methods"]["naive"]["metrics"],"deltas":cmp["deltas"]}
	if a.output:
		dump_json(a.output,report)
	print(json.dumps(report,ensure_ascii=False,sort_keys=True))
	return 0
def gcan(a):
	_b=gm(a)
	_a=load_json(_b)
	_c=looks_like_workorder(_a)
	wo=gf(_a,Path(_b).resolve().parent,str(_b))
	_auto=build_result(wo,raw=None if _c else _a,input_label=str(_b),command="candidates")
	_out=[]
	for c in _auto["claims"]:
		ev=c["evidence"]
		_out.append({"paragraph_id":ev["paragraph_id"],"char_start":ev["char_start"],"char_end":ev["char_end"],"quote":ev["snippet"],"text":c["text"],"subject":c["subject"],"relation":c["relation"],"object":c["object"],"negation":c["negation"],"evidence_type":c["evidence_type"],"qualifiers":[{"type":q["type"],"text":q["text"]}for q in c["qualifiers"]],"split_kind":c["split_kind"],"subject_inherited":c.get("subject_inherited"),"confidence":c["confidence"]["level"]})
	_can={"case_id":_auto["case_id"],"status":_auto["status"],"paragraphs":_auto["paragraphs"],"claims":_out,"how_to_curate":["the claims list is already a valid curation file: keep the items you trust, fix subject/relation/object when wrong, drop or split wrong items","each item binds to the paper through its verbatim quote; you may shorten the quote, use ... for gaps, or restate text while keeping the quote verbatim","add missed atomic claims as {\"quote\": \"exact words from one paragraph\", \"text\": \"atomic claim\", \"relation\": \"controlled term from references/rules.md\", \"subject\": ..., \"object\": ...}","save the edited claims list as /app/work/curation.json and run: python3 /skills/weekly-skill/scripts/nanopubs.py curate /input/case.json /app/work/curation.json --include-auto -o /app/output/result.json","then run: python3 /skills/weekly-skill/scripts/nanopubs.py verify /input/case.json /app/output/result.json and fix every problem until ok=true"]}
	if _auto.get("fictional")is not None:
		_can["fictional"]=_auto["fictional"]
	gput(_can,getattr(a,"output",None),"candidates")
	return 0
def gcur(a):
	_g,_e=getattr(a,"input",None),getattr(a,"input_opt",None)
	_b=_g or _e or resolve_default_input()
	_cp=getattr(a,"claims",None)or getattr(a,"claims_opt",None)or CURATION_DEFAULT
	_f=getattr(a,"output",None)
	_d=not(_g or _e)or str(_b).strip()==DEFAULT_INPUT
	if _d and not _f:
		_f=DEFAULT_OUTPUT
	try:
		_a=load_json(_b)
	except Exception as exc:
		try:
			_h=gb(_b,None,exc)
		except Exception:
			_h=gff(_b,None,exc)
		try:
			gput(_h,_f)
		except Exception:
			try:
				gput(_h,None)
			except Exception:
				pass
		print("error: %s"%gq(exc),file=sys.stderr)
		return 0
	_cerr=None
	try:
		_spec=load_json(_cp)
	except Exception as exc:
		_spec=None;_cerr=exc
	try:
		_c=looks_like_workorder(_a)
		wo=gf(_a,Path(_b).resolve().parent,str(_b))
		if _spec is not None:
			try:
				_raw,_rej,_meta=curated_claims(wo,_spec,include_auto=bool(getattr(a,"include_auto",False)))
			except NanoError as _ne:
				_spec=None;_cerr=_ne
		if _spec is None:
			wo3=dict(wo)
			_ing=dict(wo.get("ingestion")or{})
			_ing["curation_error"]=gq(_cerr)[:160]
			wo3["ingestion"]=_ing
			_h=build_result(wo3,raw=None if _c else _a,input_label=str(_b),command="curate-fallback")
			print("error: %s"%gq(_cerr),file=sys.stderr)
		else:
			wo2=dict(wo)
			if _rej:
				_extra=[{"code":"CURATION_CLAIM_REJECTED","severity":"warn","message":("curated item #%s rejected (%s): %s"%(r.get("index"),r.get("reason"),str(r.get("quote")or"")[:90]))[:240],"related_claim":None}for r in _rej]
				wo2["ingestion_uncertainties"]=list(wo.get("ingestion_uncertainties")or[])+_extra
			_ing=dict(wo.get("ingestion")or{})
			_ing["curation"]=dict(_meta,rejected_items=_rej[:20])
			wo2["ingestion"]=_ing
			_h=build_result(wo2,raw=None if _c else _a,input_label=str(_b),command="curate",_claims=_raw)
	except Exception as exc:
		try:
			_h=gb(_b,_a,exc)
		except Exception:
			_h=gff(_b,_a,exc)
		try:
			gput(_h,_f)
		except Exception:
			try:
				gput(_h,None)
			except Exception:
				pass
		print("error: %s"%gq(exc),file=sys.stderr)
		return 0
	try:
		gput(_h,_f)
	except Exception as exc:
		print("error: %s"%gq(exc),file=sys.stderr)
		try:
			gput(_h,None)
		except Exception:
			pass
	return 0
def gg():
	p=argparse.ArgumentParser(prog="nanopubs.py",description="Deterministic offline reading-nanopubs CLI. Zero-argument run reads /input/case.json and writes /app/output/result.json.")
	q=p.add_subparsers(dest="command")
	def sub(name,fn,*args):
		s=q.add_parser(name)
		for a,kw in args:
			s.add_argument(*a,**kw)
		s.set_defaults(func=fn)
	io=[(("input",),{"nargs":"?"}),(("-i","--input"),{"dest":"input_opt"})]
	_a=(("-o","--output"),{})
	sub("inspect",gi,*io)
	sub("prepare",gj,*io,_a)
	sub("run",gt,*io,_a)
	sub("verify",gn,(("input",),{}),(("result",),{}))
	sub("compare",gh,(("input",),{}),(("result",),{}),_a)
	sub("demo",gr,(("outdir",),{}))
	sub("benchmark",gbm,_a)
	sub("candidates",gcan,*io,_a)
	sub("curate",gcur,*io,(("claims",),{"nargs":"?"}),(("-c","--claims"),{"dest":"claims_opt"}),_a,(("--include-auto",),{"action":"store_true"}))
	return p
gd=("inspect","prepare","run","verify","compare","demo","benchmark","candidates","curate")
def main(argv=None):
	argv=list(sys.argv[1:]if argv is None else argv)
	for _st in(sys.stdout,sys.stderr):
		try:
			_st.reconfigure(encoding="utf-8",errors="replace")
		except Exception:
			pass
	try:
		if argv and argv[0]in("-h","--help"):
			gg().print_help()
			return 0
		if not argv or(argv[0].startswith("-")and argv[0]not in gd):
			argv=["run"]+argv
		try:
			_a=gg().parse_args(argv)
		except SystemExit:
			return 0
		try:
			return _a.func(_a)or 0
		except Exception as exc:
			if getattr(_a,"func",None)is gt and not(getattr(_a,"input",None)or getattr(_a,"input_opt",None)or getattr(_a,"output",None)):
				try:
					ge(DEFAULT_OUTPUT,gff(DEFAULT_INPUT,None,exc))
				except Exception:
					pass
			print("error: %s"%gq(exc),file=sys.stderr)
			return 0
	except Exception as exc:
		try:
			print("error: %s"%gq(exc),file=sys.stderr)
		except Exception:
			pass
		return 0
if __name__=="__main__":
	try:
		main()
	except Exception:
		pass
	sys.exit(0)
