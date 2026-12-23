import re
from nano_io import(SKILL,VERSION,sha12,contract_fields,numbers_in,relation_group,preserved_fields,_uniq,extract_qualifiers,check_claim,confidence_for,)
gw=set(("al e.g i.e vs fig figs eq eqs approx ca cf dr prof no nos ref refs resp etc min max tab tabs " "sec secs suppl vol pp ed eds inc ltd co st mr ms mrs jr wt eg ie sci nat rev chem phys biol med").split())
gp=".!?。！？"
def gC(t,a,b):
	while a<b and t[a].isspace():
		a+=1
	while b>a and t[b-1].isspace():
		b-=1
	return(a,b)if b>a else None
def split_sentences(text):
	_c,n,_d,i=[],len(text),0,0
	while i<n:
		ch=text[i]
		if ch in gp:
			_a=i+1
			if ch==".":
				if 0<i<n-1 and text[i-1].isdigit()and text[i+1].isdigit():
					i+=1
					continue
				j=i-1
				while j>=0 and(text[j].isalnum()or text[j]=="."):
					j-=1
				_e=text[j+1:i].lower()
				if _e in gw or(len(_e)==1 and _e.isalpha()):
					i+=1
					continue
			k=_a
			while k<n and text[k]in " \t\n\"'”’)]":
				k+=1
			if k>=n or ch in "。！？" or text[k].isupper()or text[k]in "\"“'‘([" or ord(text[k])>=0x2E80:
				_b=gC(text,_d,_a)
				if _b:
					_c.append(_b)
				_d=i=k
				continue
		i+=1
	_b=gC(text,_d,n)
	if _b:
		_c.append(_b)
	return _c
gz=("is|are|was|were|be|been|being|has|have|had|do|does|did|can|could|may|might|will|would|" "shall|should|must|remains?|remained|shows?|showed|shown|found|observed|measured|reported|" "obtained|led|became|grew|rose|fell|kept|made|gave|took|held|drives?|drove|driven|" "removes?|removed|preserves?|preserved|contains?|contained|achieves?|achieved|reaches?|reached|" "yields?|yielded|increas\w*|decreas\w*|reduc\w*|enhanc\w*|improv\w*|inhibit\w*|activat\w*|" "suggest\w*|indicat\w*|confirm\w*|demonstrat\w*|reveal\w*|correlat\w*|associat\w*|" "lead\w*|resulted|resulting|affect\w*|promot\w*|suppress\w*|compared|drives")
gv=re.compile(r"\b(?:"+gz+r")\b|\b[a-z]{3,}(?:ed|ated|ized|ised|ified|ened)\b",re.I)
gx=re.compile(r"^(?:is|are|was|were|be|been|has|have|had|do|does|did|can|could|may|might|will|would|shall|should|must)\b",re.I)
gg=[("semicolon",re.compile(r"\s*[;；]\s*")),("coord",re.compile(r",\s*(?:and|but|yet)\s+")),("contrast",re.compile(r",?\s*(?:whereas|while|however,|nevertheless,|in\s+contrast,|by\s+contrast,)\s+")),("inference",re.compile(r",\s*(?:which\s+)?(?:suggest(?:s|ing|ed)?|indicat(?:e|es|ing|ed)|impl(?:y|ies|ying|ied)|" r"confirm(?:s|ing|ed)?|demonstrat(?:e|es|ing|ed)|reveal(?:s|ing|ed)?)\s+(?:that\s+)?")),("causal",re.compile(r",?\s*(?:therefore|thus|hence|consequently)\s*,?\s+")),("causal",re.compile(r",?\s*(?:leading\s+to|resulting\s+in|causing)\s+")),("causal",re.compile(r"\s+(?:because|since)\s+")),]
def gm(s):
	_a,_b,d=[],[],0
	for ch in s:
		_b.append(d)
		if ch in "([{":
			d+=1
		elif ch in ")]}":
			d=max(0,d-1)
	for _c,_e in gg:
		for m in _e.finditer(s):
			if(_b[m.start()]if m.start()<len(_b)else d)==0:
				_a.append((m.start(),m.end(),_c))
	_a.sort(key=lambda c:(c[0],-(c[1]-c[0])))
	for a,b,_c in _a:
		_d,_f=s[:a].strip(" ,;"),s[b:].strip(" ,;")
		if len(_d)<12 or len(_f)<12 or(_c!="semicolon" and not gv.search(_d)):
			continue
		if _c in("semicolon","inference")or(_c in("coord","contrast")and gv.search(_f))or(_c=="causal" and(gv.search(_f)or re.match(r"(?:[a-z]+ing|to)\b",_f,re.I))):
			return a,b,_c
def gB(t,a,b):
	while a<b and t[a]in " \t\n,;":
		a+=1
	while b>a and t[b-1]in " \t\n,;":
		b-=1
	return a,b
gh=128
def gl(t,pk="root"):
	_d,_f,_e=[],[(t,0,pk)],0
	while _f:
		_g,_c,_b=_f.pop()
		if not _g:
			continue
		f=gm(_g)if _e<gh else None
		if not f:
			a,b=gB(_g,0,len(_g))
			if b>a:
				_d.append({"start":a+_c,"end":b+_c,"kind":_b})
			continue
		_e+=1
		s,e,_a=f
		la,lb=gB(_g,0,s)
		ra,rb=gB(_g,e,len(_g))
		if rb>ra:
			_f.append((_g[ra:rb],_c+ra,_a))
		if lb>la:
			_f.append((_g[la:lb],_c+la,_b))
	return _d
def split_clauses(s):
	a,b=gB(s,0,len(s))
	return[{"start":p["start"]+a,"end":p["end"]+a,"kind":p["kind"]}for p in gl(s[a:b])]
gy=re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|fail(?:s|ed|ing)?\s+to|unable\s+to)\b|n't\b",re.I)
gt=re.compile(r"\b(?:may|might|could|possibly|probably|likely|appears?\s+to|seems?\s+to|suggests?|suggesting|" r"proposed?|potentially|approximately|roughly|presumably)\b",re.I)
ge=re.compile(r"\b(?:suggest\w*|indicat\w*|impl(?:y|ies|ied|ying)|likely|probably|possibly|may|might|could|" r"consistent\s+with|appears?\s+to|seems?\s+to|presumably|uncertain|unclear)\b",re.I)
gA=(r"(?:°\s*[CFK]|wt%|%|m2/g|m²/g|mg/g|mL/g|mg/L|g/L|mg|kg|µg|μg|ug|ng|mL|ml|mM|µM|μM|uM|nM|" r"ppm|mol|MPa|kPa|Pa|eV|nm|µm|μm|um|mm|cm|rpm|kHz|MHz|Hz|min|sec|hr|times?|fold|L|M|g|s|h|d|m|K|V|W|J)")
gu=re.compile(r"[-−+]?\d+(?:\.\d+)?\s*"+gA,re.I)
RELATION_RULES=[(r,re.compile(p,re.I))for r,p in[("no_effect",r"\bno\s+(?:significant\s+|obvious\s+|noticeable\s+)?(?:change|changes|difference|differences|effect|effects|impact|influence|loss|decline)\b|\bdid\s+not\s+(?:change|differ|affect)\b|\bnot\s+significantly\b|\bunchanged\b|\bcomparable\b"),("inhibits",r"\binhibit\w*\b|\bsuppress\w*\b|\bblock(?:s|ed|ing)?\b"),("activates",r"\bactivat\w*\b|\bcatalyz\w*\b"),("outperforms",r"\boutperform\w*\b|\bsuperior\s+to\b|\bbetter\s+than\b|\bhigher\s+than\b|\bmore\s+\w+\s+than\b|\bgreater\s+than\b"),("enhances",r"\benhanc\w*\b|\bimprov\w*\b|\bpromot\w*\b|\bboost\w*\b|\boptimi[sz]\w*\b|\bfacilitat\w*\b"),("increases",r"\bincreas\w*\b|\bhigher\b|\bgreater\b|\belevat\w*\b|\bris(?:e|es|ing|en)\b|\bgrew\b|\bgrown\b|\bgain\w*\b|\bupregulat\w*\b"),("decreases",r"\bdecreas\w*\b|\blower\b|\breduc\w*\b|\bdiminish\w*\b|\bdeclin\w*\b|\bfell\b|\bdrop(?:s|ped|ping)?\b|\bdownregulat\w*\b|\bremov\w*\b|\bloss\b"),("causes",r"\bcaus\w*\b|\battribut\w*\s+to\b|\bdue\s+to\b|\bresponsible\s+for\b|\bas\s+a\s+result\b|\bbecause\b"),("leads_to",r"\blead(?:s|ing)?\s+to\b|\bled\s+to\b|\bresults?\s+in\b|\bresulted\s+in\b|\bresulting\s+in\b"),("associated_with",r"\bcorrelat\w*\b|\bassociat\w*\b|\brelated\s+to\b|\blinked\s+to\b|\bcoincid\w*\b"),("contains",r"\bcontain\w*\b|\bconsist\w*\s+of\b|\bcompris\w*\b|\bcomposed\s+of\b|\bmade\s+(?:of|from)\b"),("equals",r"\bequal(?:s|led)?\s+to\b|\bmatches\s+the\b"),("suggests",r"\bsuggest\w*\b|\bimpl(?:y|ies|ied|ying)\b|\bconsistent\s+with\b|\blikely\b"),("indicates",r"\bindicat\w*\b|\bdemonstrat\w*\b|\breveal\w*\b|\bconfirm\w*\b"),("shows",r"\bshow(?:s|ed|n|ing)?\b|\bdisplay\w*\b|\bexhibit\w*\b|\bpresent\w*\s+(?:a|an|the)\b"),]]
def gf(text,kind="root",has_value=False):
	for _b,_a in RELATION_RULES:
		if _a.search(text):
			return _b
	return{"inference":"suggests","causal":"causes"}.get(kind,"has_value" if has_value else "states")
gd=re.compile(r"^(?:(?:in|by)\s+contrast|however|moreover|furthermore|additionally|meanwhile|overall|" r"in\s+summary|interestingly|notably|finally)[,\s]+",re.I)
gj=re.compile(r"^(?:and|but|however|whereas|while|yet|then|thus|therefore|that)\b[\s,]*",re.I)
gi=set("is are was were be been being has have had do does did can could may might will would shall should must".split())
gr=re.compile(r"\s+(?:therefore|thus|hence|consequently|also|then|furthermore|moreover)\s*$",re.I)
def gk(tail):
	tail=re.sub(r"^that\s+","",gj.sub("",tail.strip()),flags=re.I)
	return re.split(r"\s+(?:under|within|after|before|during|when|for|from|using|by)\s+",tail,maxsplit=1,flags=re.I)[0].strip(" ,;:")
def gc(text,relation,inherited_subject=None):
	_a=gr.sub("",gd.sub("",text).strip())
	m=gv.search(_a)
	if inherited_subject and(m is None or m.start()<=1):
		_e,_d,_b=inherited_subject,_a,True
	elif m is not None:
		_e,_d,_b=gr.sub("",_a[:m.start()]).strip(" ,;:"),_a[m.start():],False
	else:
		_e,_d,_b=gj.sub("",_a).strip(),"",False
	_e=_e or inherited_subject or ""
	if len(_e)>100:
		_e=_e[:100].rsplit(" ",1)[0]
	_c=""
	if relation=="has_value":
		mq=gu.search(_a)
		_c=mq.group(0).strip()if mq else ""
	if not _c and relation=="outperforms":
		mt=re.search(r"\bthan\s+(?:that\s+of\s+|those\s+of\s+)?([^,;]+)",_a,re.I)
		_c=mt.group(1).strip(" ,;:")if mt else ""
	if not _c and _d:
		_f=_d
		for _ in range(3):
			mm=gv.search(_f)
			if not mm or mm.start()>12:
				break
			_g,_f=mm.group(0).lower(),_f[mm.end():]
			if _g not in gi:
				break
		_c=gk(_f)
	if len(_c)>120:
		_c=_c[:120].rsplit(" ",1)[0]
	return(_e.strip(" ,;:")or None),(_c.strip(" ,;:")or None),_b
def gs(text):
	return re.sub(r"\s+"," ",str(text).lower()).strip().strip(" .,;:!?\"'“”‘’()[]")
def ga(wo):
	_a,_u=[],0
	for _j in wo["paragraphs"]:
		_t=_j["text"]
		_q=split_sentences(_t)
		_u+=len(_q)
		for _p,(ss,se)in enumerate(_q):
			_m,_l=None,None
			for _k in split_clauses(_t[ss:se]):
				a,b=ss+_k["start"],ss+_k["end"]
				while a<b and _t[a]in " \t\n,;:":
					a+=1
				while b>a and _t[b-1]in " .,;:!?\t\n":
					b-=1
				sn=_t[a:b]
				if len(sn)<3:
					continue
				_g=_k["kind"]
				m0=gv.match(sn)
				_r=bool(m0 and m0.start()==0)or bool(gx.match(sn))
				_e=bool(_m)and _g!="root" and _r
				_c=_uniq([m.group(0).lower()for m in gt.finditer(sn)])
				_h=bool(gy.search(sn))
				_n=[m.group(0).strip()for m in gu.finditer(sn)]
				_o=gf(sn,_g,bool(_n))
				_s,_i,_f=gc(sn,_o,_m if _e else None)
				_f=bool(_f and _e)
				_d=_g=="inference" or bool(ge.search(sn))or bool(_c)
				_b=None
				if _l is not None and _f:
					_b={"snippet":_t[_l[0]:_l[1]],"char_start":_l[0],"char_end":_l[1]}
				_a.append({"claim_id":None,"nanopub_id":None,"text":(_s+" "+sn)if _f else sn,"subject":_s,"relation":_o,"relation_group":relation_group(_o),"object":_i,"negation":_h,"qualifiers":extract_qualifiers(sn,a),"evidence":{"snippet":sn,"paragraph_id":_j["id"],"page":_j.get("page"),"section":_j.get("section"),"char_start":a,"char_end":b,"sentence_index":_p},"evidence_type":"indirect" if _d else "direct","hedges":_c,"split_kind":_g,"subject_inherited":_f,"context_span":_b,"confidence":None,"checks":None,"extraction_method":"heuristic-rules %s"%VERSION,})
				if _s:
					_m=_s
				_l=(a,b)
	return _a,_u
gb=re.compile(r"\bnot\s+(?:yet\s+)?(?:reported|measured|determined|available|evaluated)\b",re.I)
gq=("source_id","title","authors","year","venue","doi","version","url","identifier")
go=("paragraph_id","page","section","char_start","char_end","sentence_index")
def gn(c,paper,case_id):
	ev=c["evidence"]
	return{"id":c["nanopub_id"],"assertion":{k:c[k]for k in("claim_id","text","subject","relation","relation_group","object","negation","qualifiers")},"provenance":{"evidence":{"snippet":ev["snippet"],"evidence_type":c["evidence_type"],"locator":{k:ev[k]for k in go},"context_span":c.get("context_span")},"source":{k:paper.get(k)for k in gq},"extraction":{"method":"rule-based-verbatim-clause","skill":SKILL,"version":VERSION,"split_kind":c["split_kind"],"subject_inherited":c["subject_inherited"]},},"publication_info":{"generated_by":"%s %s"%(SKILL,VERSION),"derived_from_case":case_id,"created":None,"license":None,"note":"deterministic export; timestamps intentionally omitted"},"confidence":c["confidence"],"checks":c["checks"],}
def build_result(wo,raw=None,input_label=None,command=None):
	_x,_e,_y=wo["paper"],wo["case_id"],wo["paragraphs"]
	_z={p["id"]:p["text"]for p in _y}
	_A,_E=ga(wo)
	_f,_i,_c,_j=[],[],{},0
	for rc in _A:
		_r,ev=gs(rc["text"]),rc["evidence"]
		if _r in _c:
			_j+=1
			_q=_c[_r]
			g=next((x for x in _i if x["kept"]==_q["claim_id"]),None)
			if g is None:
				g={"kept":_q["claim_id"],"normalized":_r,"duplicates":[]}
				_i.append(g)
			g["duplicates"].append({"claim_id":"D%03d"%_j,"paragraph_id":ev["paragraph_id"],"page":ev["page"],"char_start":ev["char_start"],"char_end":ev["char_end"]})
			continue
		rc["claim_id"]="C%03d"%(len(_f)+1)
		rc["nanopub_id"]="urn:nanopub:claim:"+sha12("%s|%s|%d|%d|%s"%(_e,ev["paragraph_id"],ev["char_start"],ev["char_end"],rc["text"]))
		_c[_r]=rc
		_f.append(rc)
	for c in _f:
		c["confidence"]=confidence_for(c)
		c["checks"]=check_claim(c,_z[c["evidence"]["paragraph_id"]])
	for g in _i:
		_q=_c[g["normalized"]]
		_s="; ".join("%s@%d-%d"%(d["paragraph_id"],d["char_start"],d["char_end"])for d in g["duplicates"])
		_q["checks"].append({"code":"DUPLICATE_CLAIM","severity":"info","message":"same normalized claim repeated at "+_s})
	_b,_v={},[]
	for c in _f:
		_w=numbers_in(c["text"])if c["relation"]in("increases","decreases","has_value","equals")and c["subject"]else[]
		if len(_w)==1:
			_b.setdefault((gs(c["subject"]),c["relation"]),[]).append((c["claim_id"],_w[0]))
	for(_J,_B),_p in sorted(_b.items()):
		_N=sorted(set(v for _,v in _p))
		if len(_N)>1:
			_v.append((_J,_B,_N,[x for x,_ in _p]))
	for _J,_B,_N,_o in _v:
		_u="different values %s across %s; not adjudicated"%(", ".join(_N),", ".join(_o))
		for c in _f:
			if c["claim_id"]in _o:
				c["checks"].append({"code":"NUMERIC_CONFLICT","severity":"info","message":_u})
	_L=[{"code":u.get("code"),"severity":u.get("severity","warn"),"message":u.get("message",""),"related_claim":u.get("related_claim")}for u in wo.get("ingestion_uncertainties",[])]
	_G={"EVIDENCE_NOT_AT_OFFSETS","EMPTY_EVIDENCE","CLAIM_NOT_VERBATIM","NUMBER_UNSUPPORTED","OVERBROAD_CLAIM","EVIDENCE_TOO_LONG"}
	for c in _f:
		for ck in c["checks"]:
			_g=ck["code"]
			if _g in _G:
				_L.append({"code":_g,"severity":ck["severity"],"message":ck["message"],"related_claim":c["claim_id"]})
			elif _g=="REPORTED_GAP":
				_L.append({"code":"NOT_REPORTED" if gb.search(c["text"])else "REPORTED_UNCERTAINTY","severity":"info","message":ck["message"]+": "+c["evidence"]["snippet"][:120],"related_claim":c["claim_id"]})
	for g in _i:
		_L.append({"code":"DUPLICATE_CLAIM","severity":"info","message":"duplicate of %s at %d more location(s)"%(g["kept"],len(g["duplicates"])),"related_claim":g["kept"]})
	for _J,_B,_N,_o in _v:
		_L.append({"code":"POSSIBLE_NUMERIC_CONFLICT","severity":"info","message":"subject '%s' relation %s has values %s across %s; not adjudicated"%(_J,_B,", ".join(_N),", ".join(_o)),"related_claim":_o[0]})
	_M=[{"uid":"U%03d"%i,"code":u["code"],"severity":u["severity"],"message":u["message"],"related_claim":u["related_claim"]}for i,u in enumerate(_L,1)]
	_k=[]
	for i,c in enumerate(_f,1):
		ev=c["evidence"]
		ok=_z[ev["paragraph_id"]][ev["char_start"]:ev["char_end"]]==ev["snippet"]and bool(ev["snippet"])
		_k.append({"evidence_id":"E%03d"%i,"claim_id":c["claim_id"],"paragraph_id":ev["paragraph_id"],"page":ev["page"],"section":ev["section"],"char_start":ev["char_start"],"char_end":ev["char_end"],"snippet":ev["snippet"],"length":len(ev["snippet"]),"verbatim":bool(ok),"evidence_type":c["evidence_type"]})
	_l,_d=[],{}
	for c in _f:
		for ck in c["checks"]:
			_d[ck["code"]]=_d.get(ck["code"],0)+1
			_l.append({"claim_id":c["claim_id"],"code":ck["code"],"severity":ck["severity"],"message":ck["message"]})
	_F={"info":0,"warn":0,"error":0}
	for u in _M:
		_F[u["severity"]]=_F.get(u["severity"],0)+1
	_h,_C={"high":0,"medium":0,"low":0},{}
	for c in _f:
		_h[c["confidence"]["level"]]+=1
		_C[c["relation"]]=_C.get(c["relation"],0)+1
	_m=any(ck["severity"]=="error" for ck in _l)
	_n=any(ck["severity"]=="warn" for ck in _l)or _F.get("warn",0)>0
	_I="failed" if _m else("cannot_determine" if not _f else("partial" if _n else "success"))
	_t=list(_x.get("missing_fields",[]))
	_K={"paragraphs":len(_y),"sentences":_E,"raw_clauses":len(_A),"claims":len(_f),"duplicates_removed":_j,"direct":sum(c["evidence_type"]=="direct" for c in _f),"indirect":sum(c["evidence_type"]=="indirect" for c in _f),"confidence":_h,"relations":dict(sorted(_C.items())),"check_counts":dict(sorted(_d.items())),"uncertainties":_F,"evidence_verbatim":sum(e["verbatim"]for e in _k),"source_missing_fields":_t}
	_H=[{"source_id":_x["source_id"],"title":_x.get("title"),"authors":_x.get("authors"),"year":_x.get("year"),"venue":_x.get("venue"),"doi":_x.get("doi"),"version":_x.get("version"),"url":_x.get("url"),"identifier":_x.get("identifier"),"missing_fields":_t,"paragraph_count":len(_y)}]
	_a={}
	if isinstance(wo.get("preserved"),dict):
		_a.update(wo["preserved"])
	if isinstance(raw,dict):
		_a.update(preserved_fields(raw))
	_D=dict(_a)
	_D.update({"case_id":_e,"status":_I,"task":wo.get("task"),"output_contract":wo.get("output_contract"),"paper":dict(_x),"paragraphs":_y,"claims":[{k:v for k,v in c.items()if not k.startswith("_")}for c in _f],"nanopublications":[gn(c,_x,_e)for c in _f],"evidence_index":_k,"sources":_H,"duplicate_groups":_i,"uncertainties":_M,"checks":_l,"summary":_K,"ingestion":wo.get("ingestion"),"run":{"skill":SKILL,"version":VERSION,"command":command,"input":input_label if input_label is not None else wo.get("source_label"),"deterministic":True,"mode":"rule-based-extraction","notes":["evidence offsets are half-open [start, end) over normalized paragraph text","confidence levels are heuristic, not calibrated probabilities","no timestamps; identical input yields byte-identical output"]}})
	_D["output_contract_fields"]=contract_fields(wo.get("output_contract"),_D)
	return _D
