import json,re
from nano_io import(SKILL,VERSION,RELATION_VOCAB,sha12,contract_fields,numbers_in,relation_group,preserved_fields,_uniq,extract_qualifiers,check_claim,confidence_for,compose_text,quote_norm,load_config,NanoError,)
gw=set(("al e.g i.e vs fig figs eq eqs approx ca cf dr prof no nos ref refs resp etc min max tab tabs "
 "sec secs suppl vol vols pp ed eds inc ltd co corp st mr ms mrs jr sr dept univ sci nat rev chem phys biol med eg ie et").split())
gw_end=set("min sec max etc wt mol".split())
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
			k=_a
			if ch==".":
				while k<n and text[k]in(chr(34),"'",'”','’',')',']'):
					k+=1
			_b=k
			while _b<n and text[_b].isspace():
				_b+=1
			if ch==".":
				if 0<i<n-1 and text[i-1].isdigit()and text[i+1].isdigit():
					i+=1
					continue
				if i+1<n and not text[i+1].isspace()and text[i+1]not in(chr(34),"'",'”','’',')',']','}'):
					i+=1
					continue
				j=i-1
				while j>=0 and(text[j].isalnum()or text[j]=="."):
					j-=1
				_e=text[j+1:i];_l=_e.lower()
				_up=_b<n and text[_b].isupper()
				if _l in gw and not(_up and _l in gw_end):
					i+=1
					continue
				if len(_e)==1 and _e.isalpha():
					_p=j
					while _p>=0 and text[_p].isspace()and ord(text[_p])!=10:
						_p-=1
					_dg=_p>=0 and(text[_p].isdigit()or text[_p]in"°º")
					if(j<0 or text[j].isspace()or text[j]in"([{")and not(_dg and _up):
						i+=1
						continue
				elif re.fullmatch("(?:[A-Za-z]"+chr(92)+".){2,}[A-Za-z]?",_e):
					i+=1
					continue
			if _b>=n or ch in"。！？"or text[_b].isupper()or text[_b]in(chr(34),"“","'","‘","(","[")or text[_b].isdigit()or ord(text[_b])>=0x2E80:
				_x=gC(text,_d,k)
				if _x:
					_c.append(_x)
				_d=i=_b
				continue
		i+=1
	_x=gC(text,_d,n)
	if _x:
		_c.append(_x)
	return _c
_VB=("show indicate suggest confirm demonstrate reveal correlate associate increase decrease reduce enhance improve inhibit activate promote suppress remove preserve contain achieve reach yield report observe measure exhibit display present omit lose exceed outperform surpass depend differ occur exist appear seem contribute reflect represent correspond involve include consist comprise compose retain maintain bind adsorb degrade oxidize eliminate generate produce form provide allow require need use apply test evaluate compare change stay remain keep grow drop decline match equal dominate control determine scale tend shift move transfer separate capture trap release consume destroy attack quench recycle reuse recover regenerate drive lead result cause affect influence follow support prevent block boost inactivate mineralize mineralise decompose scavenge immobilize immobilise volatilize volatilise hydrolyze hydrolyse cleave sequester shorten shrink accelerate prolong").split()
_VB+=("propose develop establish obtain gain win connect link combine integrate synthesize fabricate prepare design construct characterize quantify assess validate employ utilize adopt extend identify detect find estimate predict calculate compute simulate model attribute ascribe arise originate derive stem enable permit underlie accompany coincide contradict disagree outnumber cut double triple halve elevate fall rise climb peak saturate stabilize stabilise plateau fluctuate vary minimize minimise maximize maximise encapsulate load coat deposit collect monitor track examine investigate explore map infer deduce recommend conclude summarize summarise highlight emphasize emphasise note mention describe discuss restore convert transform oxidise irradiate anneal sinter polymerize polymerise graft functionalize functionalise dope alloy crystallize crystallise nucleate aggregate suspend dissolve leach elute migrate permeate diffuse flow pump circulate inject withdraw sample aliquot titrate calibrate replicate randomize randomise enroll recruit diagnose treat heal infect kill sterilize sterilise disinfect store transport metabolize metabolise excrete accumulate uptake translocate").split()
_vs=set()
for _b in _VB:
	_vs.update((_b,_b+"s",_b+"es",_b+"ed",_b+"ing"))
	if _b.endswith("e"):
		_r=_b[:-1];_vs.update((_r+"ing",_r+"ed",_r+"es"))
_vr="|".join(sorted(_vs,key=len,reverse=True))
_ZH_VB="表明|显示|发现|证实|证明|揭示|观察到|观察|报道|测量|获得|达到|保持|含有|包含|具有|表现出|表现|提高|增加|升高|增大|上升|增强|降低|减少|减小|下降|抑制|促进|改善|优于|高于|低于|超过|导致|引起|影响|使得|驱动|决定|去除|移除|生成|形成|提供|采用|利用|比较|维持|存在|相关|关联|归因于|不清楚|为|是|使"
gz=("is|are|was|were|be|been|being|has|have|had|do|does|did|can|could|may|might|will|would|"
 "shall|should|must|remains?|remained|lost|found|observed|measured|reported|obtained|led|became|grew|rose|fell|"
 "kept|made|gave|took|held|drove|driven|preserved|shown|yielded|reached|achieved|contained|provided|"
 "won|built|brought|drew|drawn|began|begun|went|gone|came|undertook|undertaken|sought|"
 "suggest\\w*|indicat\\w*|confirm\\w*|demonstrat\\w*|reveal\\w*|correlat\\w*|associat\\w*|"
 "lead\\w*|affect\\w*|promot\\w*|suppress\\w*|compared|exceed\\w*|outperform\\w*|surpass\\w*")
gv=re.compile(r"\b(?:"+gz+r")\b|\b(?:"+_vr+r")\b|\b[a-z]{3,}(?:ed|ated|ized|ised|ified|ened)\b|(?:"+_ZH_VB+")",re.I)
gx=re.compile(r"^(?:is|are|was|were|be|been|has|have|had|do|does|did|can|could|may|might|will|would|shall|should|must)\b",re.I)
gg=[("semicolon",re.compile(r"\s*[;；]\s*")),
 ("coord",re.compile(r",\s*(?:and|but|yet)\s+")),
 ("coord",re.compile(r"\s+and\s+(?=(?:the|its|their|this|these|those|it|they|he|she|we|our|his|her)\s)",re.I)),
 ("coord",re.compile(r"\s+and\s+(?=(?:show(?:s|ed)?|exhibit(?:s|ed)?|retain(?:s|ed)?|maintain(?:s|ed)?|keep(?:s|t)?|demonstrat(?:e|es|ed)|reveal(?:s|ed)?|reach(?:es|ed)?|achiev(?:e|es|ed)|remain(?:s|ed)?|increas(?:e|es|ed)|decreas(?:e|es|ed)|reduc(?:e|es|ed)|improv(?:e|es|ed)|exceed(?:s|ed)?|los(?:e|es|t)|gain(?:s|ed)?|drop(?:s|ped)?|declin(?:e|es|ed)|ros(?:e|ing)|inhibit(?:s|ed)?|suppress(?:es|ed)?)\b)",re.I)),
 ("contrast",re.compile(r",?\s*(?:whereas|while|however,|nevertheless,|in\s+contrast,|by\s+contrast,)\s*",re.I)),
 ("concessive",re.compile(r",\s*(?:although|though|even\s+though)\s+",re.I)),
 ("inference",re.compile(r",\s*(?:which\s+)?(?:suggest(?:s|ing|ed)?|indicat(?:e|es|ing|ed)|impl(?:y|ies|ying|ied)|confirm(?:s|ing|ed)?|demonstrat(?:e|es|ing|ed)|reveal(?:s|ing|ed)?)\s+(?:that\s+)?",re.I)),
 ("causal",re.compile(r",?\s*(?:therefore|thus|hence|consequently)\s*,?\s+",re.I)),
 ("causal",re.compile(r",?\s*(?:leading\s+to|resulting\s+in|causing)\s+",re.I)),
 ("causal",re.compile(r"\s+(?:because|since)\s+",re.I)),
 ("contrast",re.compile(r"[，,]\s*(?:而(?!且|是|言)|但是|然而|不过)")),
 ("coord",re.compile(r"[，,]\s*(?:并且|并(?!且)|同时|且)")),
 ("inference",re.compile(r"[，,]\s*(?:这表明|这些结果表明|结果表明|表明|说明|提示|暗示|推测)")),
 ("causal",re.compile(r"[，,]\s*(?:因此|所以|从而|进而|致使)")),]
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
	_min=8 if re.search(r"[一-鿿]",s)else 12
	for a,b,_c in _a:
		_d,_f=s[:a].strip(" ,;"),s[b:].strip(" ,;")
		if len(_d)<_min or len(_f)<_min or(_c!="semicolon" and not gv.search(_d)):
			continue
		if _c in("semicolon","inference")or(_c in("coord","contrast","concessive")and gv.search(_f))or(_c=="causal"and(gv.search(_f)or re.match(r"(?:[a-z]+ing|to)\b",_f,re.I))):
			return a,b,_c
GLS=re.compile(r"^(?:although|though|even\s+though|because|since|while|whereas|when|whenever|if|unless|after|before|once|as)\b[^,;]{2,180},\s+",re.I)
GLS_SKIP=re.compile(r"^(?:when|if|after|before|once|while|as)\s+(?:compared|shown|tested|heated|measured|observed|used|added|evaluated|analy[sz]ed|calculated|based|mentioned|described|reported|illustrated|expected|noted|discussed|defined|opposed|well|such|a\s+(?:result|consequence))\b",re.I)
def gls(s):
	m=GLS.match(s)
	if not m:
		return None
	comma=m.end()-1
	left=s[:comma].strip()
	right=s[m.end():].strip()
	if len(left)<12 or len(right)<12 or not gv.search(left)or not gv.search(right)or GLS_SKIP.match(left):
		return None
	return(comma,m.end(),"main","subordinate")
def gB(t,a,b):
	while a<b and t[a]in" \t\n,;":
		a+=1
	while b>a and t[b-1]in" \t\n,;":
		b-=1
	return a,b
gh=128
def gl(t,pk="root"):
	_d,_f,_e=[],[(t,0,pk)],0
	while _f:
		_g,_c,_b=_f.pop()
		if not _g:
			continue
		f=None
		if _e<gh:
			if _b=="root":
				f=gls(_g)
			if f is None:
				f=gm(_g)
		if not f:
			a,b=gB(_g,0,len(_g))
			if b>a:
				_d.append({"start":a+_c,"end":b+_c,"kind":_b})
			continue
		_e+=1
		s,e,_a=f[0],f[1],f[2]
		_kb=f[3]if len(f)>3 else _b
		la,lb=gB(_g,0,s)
		ra,rb=gB(_g,e,len(_g))
		if rb>ra:
			_f.append((_g[ra:rb],_c+ra,_a))
		if lb>la:
			_f.append((_g[la:lb],_c+la,_kb))
	return _d
def split_clauses(s):
	a,b=gB(s,0,len(s))
	return[{"start":p["start"]+a,"end":p["end"]+a,"kind":p["kind"]}for p in gl(s[a:b])]
gy=re.compile(r"\b(?:not|no|never|neither|nor|without|cannot|fail(?:s|ed|ing)?\s+to|unable\s+to)\b|n't\b|没有|并无|并未|不能|无法|未能|并非|不再|尚未(?:报道|报告|测定|测量|确定|评估|检测|研究)|未(?:见|能|曾|达到|发生|检测到|观察到|报道|报告|证实)",re.I)
gt=re.compile(r"\b(?:may|might|could|possibly|probably|likely|appears?\s+to|seems?\s+to|suggests?|suggesting|" r"proposed?|potentially|approximately|roughly|presumably|reportedly|allegedly|is\s+thought\s+to|are\s+thought\s+to|believed\s+to)\b|可能|或许|大概|推测|似乎|估计",re.I)
ge=re.compile(r"\b(?:suggest\w*|indicat\w*|impl(?:y|ies|ied|ying)|likely|probably|possibly|may|might|could|" r"consistent\s+with|appears?\s+to|seems?\s+to|presumably|reportedly|allegedly)\b|表明|提示|暗示|推测|可能|似乎|不确定|尚不清楚",re.I)
gA_UNITS=sorted(["°C","°F","wt%","m2/g","m²/g","mg/g","mL/g","mmol/g","mmol/L","mol/L","mg/L","g/L","mg/mL","µg/mL","μg/mL","ug/mL","mg/kg","µg/kg","μg/kg","mg","kg","µg","μg","ug","ng","pg","mL","ml","µL","μL","uL","L","g-1","L-1","h-1","min-1","mM","µM","μM","uM","nM","pM","M","ppm","ppb","mol","mmol","µmol","μmol","umol","MPa","kPa","GPa","Pa","eV","meV","keV","nm","µm","μm","um","mm","cm","km","rpm","kHz","MHz","GHz","Hz","min","sec","ms","hr","h","d","s","K","V","mV","W","mW","kW","J","kJ","times","fold"],key=len,reverse=True)
gA="(?:"+"|".join(re.escape(u)for u in gA_UNITS)+r"|%)"
gu=re.compile(r"[-−+]?\d+(?:\.\d+)?(?:\s*±\s*\d+(?:\.\d+)?)?\s*"+gA+r"(?![A-Za-z])",re.I)
RELATION_RULES=[(r,re.compile(p,re.I))for r,p in[
("no_effect",r"\bno\s+(?:significant\s+|obvious\s+|noticeable\s+|apparent\s+)?(?:change|changes|difference|differences|effect|effects|impact|influence|loss|decline)\b|\bdid\s+not\s+(?:change|differ|affect|lose|decrease|reduce|show\s+any)\b|\bnot\s+(?:significantly|substantially)\b|\bunchanged\b|\bcomparable\b|\bwithout\s+(?:any\s+|significant\s+)?(?:loss|change)\b|\bremain(?:s|ed|ing)?\s+(?:stable|unchanged|intact|active|effective)\b|无显著(?:差异|变化|影响|降低|下降)?|没有显著(?:差异|变化|影响)?|未见显著|未(?:观察|发现|检测)?到显著|保持不变|保持稳定"),
("inhibits",r"\binhibit\w*\b|\bsuppress\w*\b|\bblock(?:s|ed|ing)?\b|抑制|阻断|阻碍"),
("activates",r"\bactivat\w*\b|\bcataly[sz](?:e|es|ed|ing|er|ers)\b|\bcatalysis\b|激活|催化(?!剂)"),
("outperforms",r"\boutperform\w*\b|\bsuperior\s+to\b|\bbetter\s+than\b|\bhigher\s+than\b|\bmore\s+\w+\s+than\b|\bgreater\s+than\b|\bexceed\w*\s+(?:that|those)\s+of\b|\bsurpass\w*\b|优于|高于|超过|强于|好于"),
("enhances",r"\benhanc\w*\b|\bimprov\w*\b|\bpromot\w*\b|\bboost\w*\b|\boptimi[sz]\w*\b|\bfacilitat\w*\b|\baccelerat\w*\b|增强|改善|促进|优化"),
("decreases",r"\bdecreas\w*\b|\blower\b|\breduc\w*\b|\bdiminish\w*\b|\bdeclin\w*\b|\bfell\b|\bdrop(?:s|ped|ping)?\b|\bdownregulat\w*\b|\bremov(?:e|es|ed|ing)\b|\bdegrad(?:e|es|ed|ing)\b|\badsorb(?:s|ed|ing)?\b|\beliminat(?:e|es|ed|ing)\b|\binactivat(?:e|es|ed|ing)\b|\bminerali[sz](?:e|es|ed|ing)\b|\bdecompos(?:e|es|ed|ing)\b|\bdestro(?:y|ys|yed|ying)\b|\bquench(?:es|ed|ing)?\b|\bimmobili[sz](?:e|es|ed|ing)\b|\bvolatili[sz](?:e|es|ed|ing)\b|\bhydroly[sz](?:e|es|ed|ing)\b|\bcleav(?:e|es|ed|ing)\b|\bsequest(?:er|ers|ered|ering)\b|\bshorten\w*\b|\bshrink\w*\b|\bscaveng(?:ed|es)\b|\bcaptur\w*\b|\btrap(?:s|ped|ping)?\b|\bconsum\w*\b|\bkill(?:s|ed|ing)?\b|\bdisinfect\w*\b|\bsterili[sz]\w*\b|\bloss\b|\blost\b|降低|减少|减小|下降|削弱|缩短|去除(?!率)|移除|清除|降解|吸附|灭活|矿化"),
("increases",r"\bincreas\w*\b|\bhigher\b|\bgreater\b|\belevat\w*\b|\bris(?:e|es|ing|en)\b|\bgrew\b|\bgrown\b|\bgain\w*\b|\bupregulat\w*\b|\brose\b|\bprolong\w*\b|增加|提高|提升|升高|增大|上升|增长|延长"),
("causes",r"\bcaus\w*\b|\battribut\w*\s+to\b|\bdue\s+to\b|\bresponsible\s+for\b|\bas\s+a\s+result\b|\bbecause\b|\bowing\s+to\b|导致|引起|归因于|由于"),
("leads_to",r"\blead(?:s|ing)?\s+to\b|\bled\s+to\b|\bresults?\s+in\b|\bresulted\s+in\b|\bresulting\s+in\b|从而|进而|致使"),
("associated_with",r"\bcorrelat\w*\b|\bassociat\w*\b|\brelated\s+to\b|\blinked\s+to\b|\bcoincid\w*\b|相关|关联"),
("contains",r"\bcontain\w*\b|\bconsist\w*\s+of\b|\bcompris\w*\b|\bcomposed\s+of\b|\bmade\s+(?:of|from)\b|含有|包含|组成|构成"),
("equals",r"\bequal(?:s|led)?\s+to\b|\bmatches\s+the\b|等于|相当于"),
("suggests",r"\bsuggest\w*\b|\bimpl(?:y|ies|ied|ying)\b|\binfer\w*\b|\bdeduc\w*\b|\bconsistent\s+with\b|\blikely\b|表明|提示|暗示|推测"),
("indicates",r"\bindicat\w*\b|\bdemonstrat\w*\b|\breveal\w*\b|\bconfirm\w*\b|\bpoints?\s+to\b|证实|证明|显示|揭示|确认"),
("shows",r"\bshow(?:s|ed|n|ing)?\b|\bdisplay\w*\b|\bexhibit\w*\b|\bpresent\w*\s+(?:a|an|the)\b|展示|表现出|呈现"),]]
COMP=re.compile(r"\b(?:higher|greater|more|better|faster|stronger|superior|larger|enhanc\w*|improv\w*|outperform\w*|surpass\w*)\b",re.I)
def gf(text,kind="root",has_value=False,lead_cmp=False):
	if lead_cmp and COMP.search(text):
		return "outperforms"
	pos={}
	for _b,_a in RELATION_RULES:
		if _b in pos:
			continue
		m=_a.search(text)
		if m:
			pos[_b]=m.start()
	if not pos:
		return{"inference":"suggests","causal":"causes"}.get(kind,"has_value" if has_value else "states")
	for _c in("leads_to","causes"):
		if _c in pos and all(pos[_c]<=p for p in pos.values()):
			return _c
	for _b,_a in RELATION_RULES:
		if _b in pos:
			return _b
	return"states"
gd=re.compile(r"^(?:in\s+contrast(?:\s+to\s+[^,]{1,80})?|however|moreover|furthermore|additionally|meanwhile|overall|" r"in\s+summary|interestingly|notably|finally|first|second|third|next|similarly|consequently|therefore|thus|hence|specifically|" r"in\s+particular|instead|in\s+addition|by\s+comparison|in\s+comparison|in\s+fact|indeed|surprisingly|importantly|" r"consistently|accordingly|then|herein|here|recently|currently|previously|" r"in\s+this\s+(?:study|work|paper|report)|in\s+the\s+present\s+(?:study|work)|to\s+this\s+end|in\s+general|" r"taken\s+together|collectively|for\s+example|for\s+instance|in\s+turn|as\s+a\s+result|further)[,\s]+",re.I)
LEAD=re.compile(r"^(?:(?:compared\s+(?:with|to)|relative\s+to|in\s+contrast\s+to|in\s+comparison\s+(?:with|to)|unlike|versus|vs\.?)\s+[^,]{1,90}|" r"as\s+(?:shown|reported|described|noted|illustrated|expected|observed)(?:\s+in\s+[^,]{1,30})?|" r"in\s+addition\s+to\s+[^,]{1,60}|given\s+that\s+[^,]{1,80}|despite\s+[^,]{1,80}|according\s+to\s+[^,]{1,60}|"r"(?:after|during|before|over)\s+[^,]{1,50}|" r"(?:when|if|while|after)\s+(?:compared\s+(?:with|to)|tested|measured|evaluated|heated)\s+[^,]{0,60}|" r"(?:solely\s+|mainly\s+|largely\s+|partly\s+|primarily\s+|mostly\s+)?(?:due\s+to|owing\s+to|thanks\s+to|because\s+of|as\s+a\s+(?:result|consequence)\s+of)\s+[^,]{1,90})\s*,\s*",re.I)
gpc=re.compile(r"\b(?:is|are|was|were|be|been|being|has\s+been|have\s+been|had\s+been|can\s+be|could\s+be|may\s+be|might\s+be|must\s+be|should\s+be|will\s+be|would\s+be|is\s+being|was\s+being|were\s+being)\s+(?:(?:mainly|primarily|largely|partly|partially|mostly|chiefly|principally|also|therefore|thus|hence|then|only|not|further|likely|potentially|apparently|probably|possibly|similarly|consequently|correspondingly|directly|indirectly|strongly|weakly|closely)\s+)*(?:(?:attributed|ascribed|credited)\s+to|due\s+to|owing\s+to|because\s+of|caused\s+by)\b",re.I)
GSUB=re.compile(r"^(?:although|though|even\s+though|while|whereas|because|since|when|whenever|if|unless|after|before|once)\b\s*",re.I)
FRE=re.compile(r"^it\s+(?:has|have|had|is|was|are|were|can|could|may|might|must|should|would|will)\b(?:\s+\w+){0,4}?\s+(?:that|to)\s+",re.I)
DET=set("the a an its their his her our your this that these those some any no every each of with by in on at for from to between among both such other another all more most less least much many few several various which who whom whose where".split())
AUX=set("is are was were be been being has have had do does did can could may might will would shall should must remains remain seemed seem seems appears appear appeared became become becomes".split())
def find_verb(s):
	for m in gv.finditer(s):
		w=m.group(0).lower()
		if m.start()==0 and w.endswith("ing"):
			continue
		pre=s[:m.start()].rstrip()
		pw=pre.rsplit(None,1)[-1].lower().strip(",;:()[]{}\"'")if pre else""
		if pw in DET and w not in AUX:
			continue
		nx=re.match(r"\s+([A-Za-z]+)",s[m.end():])
		if nx and(gv.fullmatch(nx.group(1))or gx.fullmatch(nx.group(1))):
			continue
		return m.start(),m.end(),w
	return None
def gk(tail):
	tail=re.sub(r"^that\s+","",gj.sub("",gj_zh.sub("",tail.strip())),flags=re.I)
	tail=re.sub(r"^with\s+","",tail,flags=re.I)
	_parts=re.split(r"\s+(?:under|within|after|before|during|when|for|from|using|by)\s+",tail,maxsplit=1,flags=re.I)
	_head=_parts[0].strip(" ,;:")
	if _head:
		_head=re.sub(r"^(?:by|to)\s+","",_head,flags=re.I).strip(" ,;:")
		_mt=re.search(r"\s+to\s+([a-z]{3,})\b",_head)
		if _mt and gv.fullmatch(_mt.group(1)):
			_cut=_head[:_mt.start()].strip(" ,;:")
			if _cut.lower() in("able","unable","capable","possible","likely","unlikely","ready","easy","hard","difficult"):
				_cut=_head[_mt.end():].strip(" ,;:")
			_head=_cut
	if _head:
		return _head
	_m=re.match(r"(?:under|within|after|before|during|when|for|from|using|by|with|at|in|to|of)\s+(.+)",tail,re.I)
	return(_m.group(1).strip(" ,;:")if _m else tail.strip(" ,;:"))
gj=re.compile(r"^(?:and|but|however|whereas|while|yet|then|thus|therefore|that)\b[\s,]*",re.I)
gi=AUX
ADV_BASE=("also|often|frequently|generally|typically|usually|significantly|substantially|markedly|greatly|dramatically|"
 "rapidly|slowly|strongly|weakly|partially|completely|fully|sharply|drastically|efficiently|effectively|readily|easily|"
 "clearly|consistently|gradually|negligibly|slightly|moderately|remarkably|notably|obviously|apparently|roughly|"
 "nearly|almost|considerably|marginally|appreciably|sustainably|successfully|totally|virtually|potentially|favorably|"
 "favourably|simultaneously|subsequently|eventually|initially|steadily|continuously|preferentially|selectively")
ADV_RE=re.compile(r"^(?:(?:"+ADV_BASE+r")\b[\s,;]*)+$",re.I)
ADV_LEAD=re.compile(r"^(?:(?:"+ADV_BASE+r")\b[\s,;]*)+",re.I)
AUX_TAIL=re.compile(r"\s+(?:is|are|was|were|be|been|being|has|have|had|do|does|did|will|would|can|could|may|might|shall|should|must)\s*$",re.I)
gr=re.compile(r"\s+(?:"+ADV_BASE+r"|therefore|thus|hence|consequently|furthermore|moreover|always|never|only|still|even|further|then|not)\s*$",re.I)
PRON=re.compile(r"(?:it|they|its|their|his|her|he|she)\b",re.I)
def starts_verb(s):
	if gx.match(s):
		return True
	v=find_verb(s)
	return bool(v and v[0]==0)
def build_obj(rel,full,rest):
	_c=""
	if rel=="has_value":
		mq=gu.search(full)
		_c=mq.group(0).strip()if mq else""
	if not _c and rel=="outperforms":
		mt=re.search(r"\bthan\s+(?:that\s+of\s+|those\s+of\s+)?([^,;]+)",full,re.I)
		if not mt:
			mt=re.search(r"\b(?:compared\s+(?:with|to)|relative\s+to|versus|vs\.?)\s+([^,;]+)",full,re.I)
		if not mt:
			mt=re.search(r"\b(?:times?|fold)\s+(?:that|those)\s+of\s+([^,;]+?)(?=\s+and\s+|\s*[,;.]|$)",full,re.I)
		if not mt:
			mt=re.search(r"\b(?:superior|better|higher|greater)\s+(?:to|than)\s+([^,;]+?)(?=\s+and\s+|\s*[,;.]|$)",full,re.I)
		if not mt:
			mt=re.search(r"\b(?:outperform(?:s|ed|ing)?|surpass(?:es|ed|ing)?)\s+([^,;.]+?)(?=\s+(?:in|under|at|when|after|before|by|for)\s+|[,;.]|$)",full,re.I)
		if not mt:
			mt=re.search(r"(?:优于|高于|低于|超过|强于|好于)(?:了)?([^，。；,;]{1,40})",full)
		_c=mt.group(1).strip(" ,;:")if mt else""
	if not _c and rel=="causes":
		mt=re.search(r"\b(?:attributed\s+to|due\s+to|because\s+of|owing\s+to)\s+([^,;]+)",full,re.I)
		if not mt:
			mt=re.search(r"(?:归因于|由于)([^，。；,;]{1,50})",full)
		if mt:
			_c=mt.group(1).strip(" ,;:")
	if not _c and rest:
		_f=rest
		for _ in range(7):
			mm=gv.search(_f)
			if not mm:
				break
			_head=_f[:mm.start()].strip(" ,;:")
			if _head and not re.fullmatch(r"(?:not|only|still|even|further|then|thus)",_head,re.I) and not ADV_RE.fullmatch(_head):
				break
			_f=_f[mm.end():].lstrip(" ,;:")
		_f=ADV_LEAD.sub("",_f).strip()or _f
		_c=gk(_f)
		if not _c and _f.strip():
			_c=_f.strip(" ,;:")
	if len(_c)>120:
		_c=_c[:120].rsplit(" ",1)[0]
	return(_c.strip(" ,;:")or None)
lead_re=re.compile(r"^(?:compared\s+(?:with|to)|relative\s+to|in\s+contrast\s+to|in\s+comparison\s+(?:with|to)|unlike|versus|vs\.?)\s+[^,]{1,90}",re.I)
gd_zh=re.compile(r"^(?:然而|但是|此外|另外|因此|所以|相反|总之|同时|值得注意的是|总体而言|具体而言|首先|其次|最后|结果表明|研究显示)[,，\s]*")
gj_zh=re.compile(r"^(?:并且|而且|但是|然而|因此|所以|同时|且|并|而|但)[，,\s]*")
def analyze(text,kind,hedges=None):
	_h=list(hedges or[])
	_full=text
	fr=FRE.match(text)
	if fr:
		_f=text[:fr.end()]
		_h+=["reported"]if re.search(r"report",_f,re.I)else(["suggested"]if re.search(r"suggest",_f,re.I)else[])
		text=text[fr.end():].strip()
	a=text
	m=gd.match(a)or gd_zh.match(a)
	if m and len(a)-m.end()>=8:
		a=a[m.end():]
	lead=None
	ltype=None
	m=LEAD.match(a)
	if m and len(a)-m.end()>=8:
		lead=a[:m.end()].strip(" ,")
		ltype="comparison"if re.search(r"\b(?:compared\s+(?:with|to)|relative\s+to|in\s+contrast\s+to|in\s+comparison|unlike|versus|vs\.?)",lead,re.I)else"condition"
		a=a[m.end():]
	core=GSUB.sub("",a,count=1)if GSUB.match(a)else a
	_mr=re.match(r"^([^,;]{3,90}),\s*(?:which|who|whom|whose)\b[^,;]{1,140},\s*(.+)$",core)
	if _mr:
		_hd,_rs=_mr.group(1).strip(),_mr.group(2).strip()
		if _hd and _rs and len(_rs)>=8:
			core=_hd+" "+_rs
	v=find_verb(core)
	if v:
		p=v[0]
		subj=core[:p].strip(" ,;:")
		rest=core[p:]
	else:
		subj=""
		rest=""
	rel=gf(rest if v else core,kind,bool(gu.search(_full)),ltype=="comparison")
	if rel in("states","has_value"):
		_alt=gf(core,kind,bool(gu.search(_full)),ltype=="comparison")
		if _alt not in("states","has_value"):
			rel=_alt
	if subj:
		subj=gj_zh.sub("",subj)
		subj=gr.sub("",subj).strip(" ,;:")
		subj=re.sub(r"^在[^，。；,;]{1,30}?(?:下|时|中|后|前)","",subj).strip(" ,;:")
		subj=re.sub(r"在[^，。；,;]{1,30}?(?:下|时|中)$","",subj).strip(" ,;:")
		subj=subj.strip(" ,;:")
		for _ in range(4):
			_ns=AUX_TAIL.sub("",subj).strip(" ,;:")
			if _ns==subj:
				break
			subj=_ns
	subj=re.sub(r",\s*(?:which|who|whom|whose)\b.*$","",subj).strip(" ,;:")if subj else subj
	if subj and subj.lower()=="there":
		mt=re.search(r"\bbetween\s+([^,;(]+?)(?=\s+and\s+|\s*[,;(]|$)",_full,re.I)
		subj=mt.group(1).strip()if mt else None
	elif subj and subj.lower()=="it":
		subj=None
	obj=build_obj(rel,_full,rest)
	if rel=="causes"and subj and obj and gpc.search(core)and subj.strip().lower()not in("this","that","these","those","it","they","there","which"):
		_os=subj.strip(" ,;:.")
		_oo=obj.strip(" ,;:.")
		if _os and _oo:
			_m=re.match(r"^(The|This|These|That|Those|Its|Their|Our|A|An)\b",_os)
			subj=_oo
			obj=(_m.group(1).lower()+_os[_m.end():])if _m else _os
	if not subj:
		if not v and gu.search(core):
			mn=gu.search(core)
			subj=core[:mn.start()].strip(" ,;:为是")
		elif not v:
			subj=gj_zh.sub("",gj.sub("",core)).strip()
	if subj and len(subj)>100:
		subj=subj[:100].rsplit(" ",1)[0]
	return(subj.strip(" ,;:")if subj else None),obj,rel,lead,ltype,_h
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
				while a<b and _t[a]in" \t\n,;:":
					a+=1
				while b>a and _t[b-1]in" .,;:!?\t\n":
					b-=1
				sn=_t[a:b]
				if len(sn)<3:
					continue
				_g=_k["kind"]
				_inh=False
				_tx=sn
				if _m and _g!="root" and(starts_verb(sn)or PRON.match(sn)):
					_tx=compose_text(_m,sn)
					_inh=True
				_s,_i,_o,_lead,_ldr,_xh=analyze(_tx,_g)
				_c=_uniq([m.group(0).lower()for m in gt.finditer(sn)]+_xh)
				_h=bool(gy.search(sn))
				_f=bool(_inh)
				_d=_g=="inference"or bool(ge.search(sn))or bool(_c)
				_b=None
				if _l is not None and _f:
					_b={"snippet":_t[_l[0]:_l[1]],"char_start":_l[0],"char_end":_l[1],"subject":_m}
				_a.append({"claim_id":None,"nanopub_id":None,"text":_tx if _inh else sn,"subject":_s,"relation":_o,"relation_group":relation_group(_o),"object":_i,"negation":_h,"qualifiers":extract_qualifiers(sn,a),"evidence":{"snippet":sn,"paragraph_id":_j["id"],"page":_j.get("page"),"section":_j.get("section"),"char_start":a,"char_end":b,"sentence_index":_p},"evidence_type":"indirect"if _d else"direct","hedges":_c,"split_kind":_g,"subject_inherited":_f,"context_span":_b,"confidence":None,"checks":None,"extraction_method":"heuristic-rules %s"%VERSION,})
				if _s:
					_m=_s
				_l=(a,b)
	return _a,_u
MAX_CLAIMS=400
MAX_RESULT_BYTES=1200000
gb=re.compile(r"\bnot\s+(?:yet\s+)?(?:reported|measured|determined|available|evaluated)\b|(?:尚未|未|没有)(?:报道|报告|测定|测量|确定|评估|检测)",re.I)
gq=("source_id","title","authors","year","venue","doi","version","url","identifier")
go=("paragraph_id","page","section","char_start","char_end","sentence_index")
def gn(c,paper,case_id):
	ev=c["evidence"]
	_x={"method":"agent-curated+deterministic-export"if isinstance(c.get("curation"),dict)else"rule-based-verbatim-clause","skill":SKILL,"version":VERSION,"split_kind":c["split_kind"],"subject_inherited":c["subject_inherited"]}
	if isinstance(c.get("curation"),dict):
		_x["curation"]=c["curation"]
	return{"id":c["nanopub_id"],"assertion":{k:c[k]for k in("claim_id","text","subject","relation","relation_group","object","negation","qualifiers")},"provenance":{"evidence":{"snippet":ev["snippet"],"evidence_type":c["evidence_type"],"locator":{k:ev[k]for k in go},"context_span":c.get("context_span")},"source":{k:paper.get(k)for k in gq},"extraction":_x},"publication_info":{"generated_by":"%s %s"%(SKILL,VERSION),"derived_from_case":case_id,"created":None,"license":None,"note":"deterministic export; timestamps intentionally omitted"},"confidence":c["confidence"],"checks":c["checks"],}
gANS_STOP=set("what which who whom whose when where why how is are was were be been being am do does did done the a an of in on at to for from by with and or but if then than that this these those it its they them their he she his her we our you your i as about into over under between among during after before per via not no yes any some all each both more most less least such same other another can could may might will would shall should must have has had having there here also thus therefore however whereas while whether much many long often".split())
gZH_STOP=set("的了呢吗么吧啊呀哦是在和与及或对中为有何以所其之者也而但并就被把将于从到向等个这那哪些什么怎如何否多少哪几谁")
def _ans_stem(w):
	if len(w)>3 and w.endswith("s")and not w.endswith(("ss","us","is")):
		w=w[:-1]
	for _sf in("ing","ed","ly"):
		if len(w)>4 and w.endswith(_sf):
			w=w[:-len(_sf)]
			break
	if len(w)>3 and w.endswith("e"):
		w=w[:-1]
	return w
def _ans_terms(q):
	out=[]
	for w in re.findall(r"[a-z0-9]+(?:[-'][a-z0-9]+)*|[\u4e00-\u9fff]",str(q or"").lower()):
		if re.fullmatch(r"[\u4e00-\u9fff]",w):
			if w not in gZH_STOP:
				out.append(w)
		elif w not in gANS_STOP:
			out.append(_ans_stem(w))
	return _uniq(out)
def _answer_type(q,ans):
	ql=str(q or"").lower()
	if re.search(r"\bhow\s+many\b|\bhow\s+much\b|数量|多少",ql):
		return "number"
	if re.search(r"\bwhy\b|原因|为何|为什么",ql):
		return "cause"
	if re.search(r"\bhow\b|如何|怎样|怎么|方法",ql):
		return "method"
	if re.search(r"\b(?:compare|compared|better|higher|lower|superior|versus|vs\.?|difference|differ)\b|比较|相比|哪个更|差异",ql):
		return "comparison"
	return "extract"
def answer_questions(wo,claims,questions):
	_cfg=load_config()
	try:
		_thr=float(_cfg.get("answer_min_coverage")or 0.5)
	except Exception:
		_thr=0.5
	try:
		_cap=max(1,int(_cfg.get("max_questions")or 40))
	except Exception:
		_cap=40
	sents=[]
	for p in wo.get("paragraphs")or[]:
		if not isinstance(p,dict):
			continue
		t=p.get("text")or""
		for si,(a,b)in enumerate(split_sentences(t)):
			x=gC(t,a,b)
			if x is None:
				continue
			a2,b2=x
			sn=t[a2:b2]
			if len(sn)<12:
				continue
			sents.append({"p":p,"si":si,"a":a2,"b":b2,"sn":sn,"tok":set(_ans_terms(sn))})
	out=[]
	for q in list(questions or[])[:_cap]:
		if not isinstance(q,dict):
			continue
		qt=_ans_terms(q.get("question"))
		best,bs,bm=None,0.0,[]
		if qt:
			for s in sents:
				m=[t for t in qt if t in s["tok"]]
				cov=len(m)/float(len(qt))
				if cov>bs:
					best,bs,bm=s,cov,m
		qid=q.get("question_id")
		if best is None or bs<_thr or not bm:
			out.append({"answer_id":"A%03d"%(len(out)+1),"question_id":qid,"question":q.get("question"),"status":"not_reported","answer":None,"answer_type":None,"evidence":[],"matched_terms":sorted(bm),"term_coverage":round(bs,4),"confidence":{"level":"low","basis":["no_sentence_covers_question_terms"]},"note":"no sentence in the provided paragraphs covers enough question terms; no answer is fabricated"})
			continue
		p=best["p"]
		lid=[]
		for c in claims:
			ev=c.get("evidence")if isinstance(c.get("evidence"),dict)else{}
			if ev.get("paragraph_id")==p.get("id")and isinstance(ev.get("char_start"),int)and best["a"]<=ev["char_start"]<best["b"]:
				if c.get("claim_id")and c["claim_id"]not in lid:
					lid.append(c["claim_id"])
		style=_answer_type(q.get("question"),best["sn"])
		basis=["verbatim_sentence","term_coverage:%d%%"%int(round(bs*100))]
		if style!="extract":
			basis.append("answer_type:"+style)
		if lid:
			basis.append("linked_claims:%d"%len(lid))
		lvl="high" if(bs>=0.999 and lid)else("medium" if bs>=0.75 else "low")
		out.append({"answer_id":"A%03d"%(len(out)+1),"question_id":qid,"question":q.get("question"),"status":"answered","answer":best["sn"],"answer_type":style,"evidence":[{"paragraph_id":p.get("id"),"page":p.get("page"),"section":p.get("section"),"char_start":best["a"],"char_end":best["b"],"snippet":best["sn"],"sentence_index":best["si"],"claim_id":lid[0]if lid else None,"linked_claim_ids":lid}],"matched_terms":sorted(bm),"term_coverage":round(bs,4),"confidence":{"level":lvl,"basis":basis},"note":"extractive answer copied verbatim from one sentence; offsets are half-open over the paragraph text"})
	return out
def build_confidence_summary(claims,answers):
	lv={"high":0,"medium":0,"low":0}
	al={"high":0,"medium":0,"low":0}
	bcnt={}
	for c in claims:
		cf=c.get("confidence")if isinstance(c.get("confidence"),dict)else{}
		l=cf.get("level")
		if l in lv:
			lv[l]+=1
		for b in cf.get("basis")or[]:
			k=str(b).split(":",1)[0]
			bcnt[k]=bcnt.get(k,0)+1
	for a in answers:
		cf=a.get("confidence")if isinstance(a.get("confidence"),dict)else{}
		l=cf.get("level")
		if l in al:
			al[l]+=1
	return{"claims":lv,"answers":al,"basis_counts":dict(sorted(bcnt.items())),"note":"heuristic confidence levels, not calibrated probabilities","method_version":VERSION}
def build_identifiers(paper,claims,answers):
	return{"source_id":paper.get("source_id"),"title":paper.get("title"),"doi":paper.get("doi"),"url":paper.get("url"),"paper_identifier":paper.get("identifier"),"claim_ids":[c.get("claim_id")for c in claims],"nanopub_ids":[c.get("nanopub_id")for c in claims],"answer_ids":[a.get("answer_id")for a in answers]}
def build_result(wo,raw=None,input_label=None,command=None,_lim=None,_raw=None,_claims=None):
	_x,_e,_y=wo["paper"],wo["case_id"],wo["paragraphs"]
	_z={p["id"]:p["text"]for p in _y}
	_qs=wo.get("questions")if isinstance(wo.get("questions"),list)else[]
	if _raw is None:
		if _claims is None:
			_all,_E=ga(wo)
		else:
			_all,_E=list(_claims),sum(len(split_sentences(p["text"]))for p in _y)
	else:
		_all,_E=_raw
	_raw_n=len(_all)
	_cap=min(_raw_n,MAX_CLAIMS)if _lim is None else max(0,min(int(_lim),_raw_n))
	_A=_all[:_cap]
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
		if isinstance(c.get("curation"),dict):
			_sn=c["evidence"]["snippet"]
			_rl=c.get("relation")
			_cue=gf(_sn,"root",bool(gu.search(_sn)),False)
			if _rl in("increases","decreases","no_effect")and _cue in("increases","decreases","no_effect")and _cue!=_rl:
				c["checks"].append({"code":"RELATION_CUE_CONFLICT","severity":"warn","message":"relation %s conflicts with surface cue %s"%(_rl,_cue)})
			if c["curation"].get("relation_source")in("auto","auto_fallback","alias"):
				c["checks"].append({"code":"RELATION_AUTO_MAPPED","severity":"info","message":"relation set by %s mapping to %s"%(c["curation"]["relation_source"],_rl)})
			if c["curation"].get("paragraph_repaired"):
				c["checks"].append({"code":"PARAGRAPH_REPAIRED","severity":"info","message":"paragraph_id repaired to %s by quote search"%(c["evidence"]["paragraph_id"])})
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
	_ans=answer_questions(wo,_f,_qs)
	_L=[{"code":u.get("code"),"severity":u.get("severity","warn"),"message":u.get("message",""),"related_claim":u.get("related_claim")}for u in wo.get("ingestion_uncertainties",[])]
	_ig=wo.get("ingestion")if isinstance(wo.get("ingestion"),dict)else{}
	if command=="curate-fallback":
		_L.insert(0,{"code":"CURATION_INPUT_ERROR","severity":"warn","message":("curation file not usable (%s); deterministic auto extraction used instead"%str(_ig.get("curation_error")or"unknown"))[:240],"related_claim":None})
	_G={"EVIDENCE_NOT_AT_OFFSETS","EMPTY_EVIDENCE","CLAIM_NOT_VERBATIM","NUMBER_UNSUPPORTED","OVERBROAD_CLAIM","EVIDENCE_TOO_LONG","RELATION_CUE_CONFLICT"}
	for c in _f:
		for ck in c["checks"]:
			_g=ck["code"]
			if _g in _G:
				_L.append({"code":_g,"severity":ck["severity"],"message":ck["message"],"related_claim":c["claim_id"]})
			elif _g=="REPORTED_GAP":
				_L.append({"code":"NOT_REPORTED"if gb.search(c["text"])else"REPORTED_UNCERTAINTY","severity":"info","message":ck["message"]+": "+c["evidence"]["snippet"][:120],"related_claim":c["claim_id"]})
	for g in _i:
		_L.append({"code":"DUPLICATE_CLAIM","severity":"info","message":"duplicate of %s at %d more location(s)"%(g["kept"],len(g["duplicates"])),"related_claim":g["kept"]})
	for _J,_B,_N,_o in _v:
		_L.append({"code":"POSSIBLE_NUMERIC_CONFLICT","severity":"info","message":"subject '%s' relation %s has values %s across %s; not adjudicated"%(_J,_B,", ".join(_N),", ".join(_o)),"related_claim":_o[0]})
	_M=[{"uid":"U%03d"%i,"code":u["code"],"severity":u["severity"],"message":u["message"],"related_claim":u["related_claim"]}for i,u in enumerate(_L,1)]
	if _cap<_raw_n:
		_M.append({"uid":"U%03d"%(len(_M)+1),"code":"CLAIM_LIMIT_REACHED","severity":"warn","message":"claims truncated: kept %d of %d raw clauses"%(_cap,_raw_n),"related_claim":None})
	for _a in _ans:
		if _a["status"]=="not_reported":
			_M.append({"uid":"U%03d"%(len(_M)+1),"code":"QUESTION_NOT_REPORTED","severity":"info","message":("question %s not answered from the text (term coverage %.2f): %s"%(_a["question_id"],_a["term_coverage"],str(_a["question"])[:80]))[:240],"related_claim":None})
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
	_m=any(ck["severity"]=="error"for ck in _l)
	_n=any(ck["severity"]=="warn"for ck in _l)or _F.get("warn",0)>0
	_I="failed"if _m else("cannot_determine"if not _f else("partial"if _n or command=="curate-fallback"else"success"))
	_t=list(_x.get("missing_fields",[]))
	_cu=sum(1 for c in _f if isinstance(c.get("curation"),dict))
	_rs=sum(1 for c in _f if isinstance(c.get("curation"),dict)and c["text"]!=c["evidence"]["snippet"]and not c.get("subject_inherited"))
	_K={"paragraphs":len(_y),"sentences":_E,"raw_clauses":_raw_n,"claims":len(_f),"duplicates_removed":_j,"direct":sum(c["evidence_type"]=="direct"for c in _f),"indirect":sum(c["evidence_type"]=="indirect"for c in _f),"curated":_cu,"restated":_rs,"questions":len(_qs),"answered":sum(1 for a in _ans if a["status"]=="answered"),"not_reported_questions":sum(1 for a in _ans if a["status"]=="not_reported"),"confidence":_h,"relations":dict(sorted(_C.items())),"check_counts":dict(sorted(_d.items())),"uncertainties":_F,"evidence_verbatim":sum(e["verbatim"]for e in _k),"source_missing_fields":_t}
	_H=[{"source_id":_x["source_id"],"title":_x.get("title"),"authors":_x.get("authors"),"year":_x.get("year"),"venue":_x.get("venue"),"doi":_x.get("doi"),"version":_x.get("version"),"url":_x.get("url"),"identifier":_x.get("identifier"),"missing_fields":_t,"paragraph_count":len(_y)}]
	_a={}
	if isinstance(wo.get("preserved"),dict):
		_a.update(wo["preserved"])
	if isinstance(raw,dict):
		_a.update(preserved_fields(raw))
	_curated_mode=(command=="curate"or _cu>0)and command!="curate-fallback"
	_mode="curation-fallback-auto"if command=="curate-fallback"else("curated-agent+deterministic-export"if _curated_mode else"rule-based-extraction")
	_ch=[]
	def _chg(stage,action,detail):
		_ch.append({"change_id":"CH%03d"%(len(_ch)+1),"stage":stage,"action":action,"detail":str(detail)[:300]})
	_sk=_ig.get("skipped")if isinstance(_ig.get("skipped"),list)else[]
	_chg("input","parse_input","case_id=%s; paragraphs=%d; raw_clauses=%d; text_chars=%s; skipped_materials=%d"%(str(_e),len(_y),_raw_n,_ig.get("text_chars",sum(len(p.get("text")or"")for p in _y)),len(_sk)))
	for _s in _sk[:8]:
		if isinstance(_s,dict):
			_chg("input","skip_material","%s (%s)"%(str(_s.get("source")or"?")[:80],str(_s.get("reason")or"unknown")[:60]))
	_disc=_ig.get("discovered_files")if isinstance(_ig.get("discovered_files"),list)else[]
	if _disc:
		_chg("input","auto_discover_materials","%d file(s): %s"%(len(_disc),", ".join(str(x)[:80]for x in _disc[:8])))
	try:
		_ls=int(_ig.get("long_paragraphs_split")or 0)
	except Exception:
		_ls=0
	if _ls>0:
		_chg("split","split_long_paragraphs","%d long paragraph(s) split at sentence boundaries"%_ls)
	_cm=_ig.get("curation")if isinstance(_ig.get("curation"),dict)else None
	if command=="curate-fallback":
		_chg("curate","curation_fallback","curation input was unusable (%s); deterministic rule-based extraction used"%str(_ig.get("curation_error")or"unknown")[:120])
	elif _curated_mode:
		if _cm:
			_chg("curate","bind_curated_claims","provided=%s; accepted=%s; rejected=%s; include_auto=%s; auto_added=%s"%(str(_cm.get("provided",0))[:12],str(_cm.get("accepted",0))[:12],str(_cm.get("rejected",0))[:12],bool(_cm.get("include_auto")),str(_cm.get("auto_added",0))[:12]))
			for _r in (_cm.get("rejected_items")or[])[:5]:
				if isinstance(_r,dict):
					_chg("curate","reject_curated_item","item #%s: %s"%(_r.get("index"),str(_r.get("reason")or"unknown")[:80]))
			if _cm.get("auto_added"):
				_chg("curate","autofill_remaining_clauses","%s auto-extracted claim(s) added from uncovered spans"%_cm.get("auto_added"))
		else:
			_chg("curate","bind_curated_claims","curated claims bound to verbatim quotes and re-validated")
	else:
		_chg("extract","rule_extraction","deterministic rules version=%s; raw_clauses=%d; kept=%d"%(VERSION,_raw_n,len(_f)))
	if _i:
		_chg("dedup","group_duplicates","normalized duplicates merged: %d group(s), %d removed"%(len(_i),_j))
	if _cap<_raw_n:
		_chg("cap","truncate_claims","kept %d of %d raw clauses (MAX_CLAIMS/byte budget)"%(_cap,_raw_n))
	if _v:
		_chg("check","flag_numeric_conflict","%d subject/relation group(s) with differing numeric values"%len(_v))
	_D=dict(_a)
	_D.update({"case_id":_e,"status":_I,"task":wo.get("task"),"output_contract":wo.get("output_contract"),"paper":dict(_x),"paragraphs":_y,"claims":[{k:v for k,v in c.items()if not k.startswith("_")}for c in _f],"nanopublications":[gn(c,_x,_e)for c in _f],"evidence_index":_k,"sources":_H,"duplicate_groups":_i,"uncertainties":_M,"checks":_l,"summary":_K,"questions":_qs,"answers":_ans,"confidence_summary":build_confidence_summary(_f,_ans),"identifiers":build_identifiers(_x,_f,_ans),"ingestion":wo.get("ingestion"),"run":{"skill":SKILL,"version":VERSION,"command":command,"input":input_label if input_label is not None else wo.get("source_label"),"deterministic":True,"mode":_mode,"curated":bool(_curated_mode),"notes":["evidence offsets are half-open [start, end) over normalized paragraph text","confidence levels are heuristic, not calibrated probabilities","no timestamps; identical input yields byte-identical output"]+(["curated claims were bound to verbatim quotes and re-validated deterministically; offsets remain mandatory"]if _curated_mode else[])+(["curation input was unusable; claims come from deterministic rule-based extraction only"]if command=="curate-fallback"else[])}})
	_D["change_log"]=_ch
	_D["output_contract_fields"]=contract_fields(wo.get("output_contract"),_D)
	_cf=_D.get("output_contract_fields")if isinstance(_D.get("output_contract_fields"),dict)else{}
	_ok=sum(1 for v in _cf.values()if isinstance(v,dict)and v.get("present"))
	_chg("contract","backfill_contract_fields","%d contract field(s): %d present; %d backfilled as null"%(len(_cf),_ok,len(_cf)-_ok))
	_chg("answer","answer_questions","questions=%d; answered=%d; not_reported=%d"%(len(_qs),sum(1 for a in _ans if a["status"]=="answered"),sum(1 for a in _ans if a["status"]=="not_reported")))
	_chg("export","write_result","status=%s; mode=%s; claims=%d; nanopublications=%d; evidence_verbatim=%d; deterministic=true"%(_I,_mode,len(_f),len(_f),sum(1 for e in _k if e["verbatim"])))
	if _lim is None and _cap>0 and len(json.dumps(_D,ensure_ascii=False,indent=2).encode("utf8"))>MAX_RESULT_BYTES:
		lo,hi=0,_cap
		while lo<hi:
			mid=(lo+hi+1)//2
			_r=build_result(wo,raw,input_label,command,_lim=mid,_raw=(_all,_E))
			if len(json.dumps(_r,ensure_ascii=False,indent=2).encode("utf8"))<=MAX_RESULT_BYTES:
				lo=mid
			else:
				hi=mid-1
		if lo!=_cap:
			_D=build_result(wo,raw,input_label,command,_lim=lo,_raw=(_all,_E))
	return _D
REL_ALIAS={"increase":"increases","raise":"increases","raises":"increases","decrease":"decreases","reduce":"decreases","reduces":"decreases","lower":"decreases","lowers":"decreases","degrade":"decreases","degrades":"decreases","remove":"decreases","removes":"decreases","adsorb":"decreases","adsorbs":"decreases","eliminate":"decreases","eliminates":"decreases","diminish":"decreases","decline":"decreases","inhibit":"inhibits","suppress":"inhibits","suppresses":"inhibits","blocks":"inhibits","activate":"activates","catalyze":"activates","catalyzes":"activates","enhance":"enhances","improves":"enhances","promote":"enhances","promotes":"enhances","noeffect":"no_effect","outperform":"outperforms","associate":"associated_with","associated":"associated_with","correlate":"associated_with","correlates":"associated_with","associates":"associated_with","relates":"associated_with","linked":"associated_with","suggest":"suggests","imply":"suggests","implies":"suggests","indicate":"indicates","reveals":"indicates","confirms":"indicates","demonstrates":"indicates","show":"shows","exhibits":"shows","displays":"shows","state":"states","contain":"contains","comprises":"contains","equal":"equals","hasvalue":"has_value","cause":"causes","caused":"causes","lead":"leads_to","leads":"leads_to","leadsto":"leads_to","result":"leads_to","result_in":"leads_to","results_in":"leads_to"}
_CMP={"‘":"'","’":"'","‚":"'","“":'"',"”":'"',"„":'"',"–":"-","—":"-","−":"-","‑":"-","\u00a0":" ","\u2009":" ","\u202f":" ","\ufeff":""}
def _norm_index(text):
	out,idx,prev=[],[],True
	for i,ch in enumerate(text):
		c=_CMP.get(ch,ch)
		if c.isspace():
			if not prev:
				out.append(" ");idx.append(i);prev=True
			continue
		for cc in c.lower():
			out.append(cc);idx.append(i)
		prev=False
	while out and out[-1]==" ":
		out.pop();idx.pop()
	return"".join(out),idx
def locate_quote(paragraphs,quote,paragraph_id=None,occurrence=1):
	q=str(quote or"").strip()
	if not q:
		return None
	occ=max(1,int(occurrence or 1))
	cands=[p for p in paragraphs if str(p.get("id"))==str(paragraph_id)]if paragraph_id not in(None,"")else list(paragraphs)
	for p in cands:
		t=p.get("text")or""
		pos,start=-1,0
		for _k in range(occ):
			pos=t.find(q,start)
			if pos<0:
				break
			start=pos+1
		if pos>=0:
			a,b=pos,pos+len(q)
			return{"paragraph":p,"char_start":a,"char_end":b,"matched":"exact","snippet":t[a:b]}
	qn=quote_norm(q)
	if not qn:
		return None
	for p in cands:
		t=p.get("text")or""
		nt,idx=_norm_index(t)
		pos=nt.find(qn)
		if pos>=0:
			a,b=idx[pos],idx[pos+len(qn)-1]+1
			if 0<=a<b<=len(t):
				return{"paragraph":p,"char_start":a,"char_end":b,"matched":"normalized","snippet":t[a:b]}
	if re.search(r"(?:\.{2,}|…)",qn):
		_ep=[x.strip()for x in re.split(r"(?:\s*(?:\.{2,}|…)\s*)+",qn)if len(x.strip())>=3]
		if len(_ep)>=2:
			for p in cands:
				t=p.get("text")or""
				nt,idx=_norm_index(t)
				cur=0;_sa=None;_eb=None
				for part in _ep:
					pos=nt.find(part,cur)
					if pos<0:
						break
					if _sa is None:
						_sa=idx[pos]
					_eb=idx[pos+len(part)-1]+1
					cur=pos+len(part)
				if _sa is not None and _eb is not None and 0<=_sa<_eb<=len(t):
					return{"paragraph":p,"char_start":_sa,"char_end":_eb,"matched":"ellipsis","snippet":t[_sa:_eb]}
	return None
def _pick1(d,keys):
	if not isinstance(d,dict):
		return None
	for k in keys:
		if k in d and d[k]not in(None,"",[],{}):
			return d[k]
	return None
def _qual_type(qt,pt,pos):
	if "°"in qt or re.search(r"℃|温度",qt):
		return"temperature"
	if re.search(r"\bpH\b",qt,re.I):
		return"ph"
	if re.search(r"\d+(?:\.\d+)?\s*(?:min|h|hr|hours?|days?|weeks?|cycles?|s|sec|ms|天|小时|分钟|次|周期|年|月|周)",qt,re.I)or re.search(r"循环|时长",qt):
		return"duration"
	if re.search(r"\bn\s*=\s*\d+",qt,re.I):
		return"sample_size"
	if re.search(r"\d+(?:\.\d+)?\s*(?:mg|g|kg|µg|μg|ug|ng|mL|ml|L|mM|µM|μM|uM|nM|ppm|wt%|%|mol)\b",qt,re.I):
		return"dose_or_concentration"
	pre=pt[max(0,pos-12):pos]
	if re.search(r"(?:^|\s)(?:at|under|within|during|after|before|when|in|using)\s*$",pre,re.I)or re.match(r"(?:at|under|within|during|after|before|when|in|using)\b",qt,re.I):
		return"condition"
	return"context"
def curated_claims(wo,spec,include_auto=False):
	ps=wo["paragraphs"]
	items=spec
	if isinstance(spec,dict):
		for k in("claims","assertions","items","edits","curated_claims","statements"):
			if isinstance(spec.get(k),list):
				items=spec[k];break
		else:
			raise NanoError("curation object needs one of: claims, assertions, items, edits, curated_claims, statements (a list)")
		if spec.get("include_auto"):
			include_auto=True
	if not isinstance(items,list):
		raise NanoError("curation file must be a list of claims or an object with a 'claims' list")
	raws,rej=[],[]
	for i,it in enumerate(items,1):
		if isinstance(it,str):
			it={"quote":it}
		if not isinstance(it,dict):
			rej.append({"index":i,"reason":"not_an_object","quote":"","paragraph_id":None});continue
		q=_pick1(it,("quote","snippet","evidence_quote","evidence_text","span","quote_text","evidence"))
		if isinstance(q,dict):
			q=_pick1(q,("snippet","quote","text"))
		pid=_pick1(it,("paragraph_id","para","paragraph","pid"))
		if q is None or not str(q).strip():
			q=_pick1(it,("text","claim","statement","assertion","claim_text"))
		if not isinstance(q,str)or not q.strip():
			rej.append({"index":i,"reason":"missing_quote","quote":"","paragraph_id":pid});continue
		try:
			occ=max(1,int(it.get("occurrence",1)))
		except Exception:
			occ=1
		loc=locate_quote(ps,q,pid,occ)
		repaired=False
		if loc is None and pid not in(None,""):
			loc=locate_quote(ps,q,None,occ)
			repaired=loc is not None
		if loc is None:
			rej.append({"index":i,"reason":"quote_not_found","quote":re.sub(r"\s+"," ",str(q)).strip()[:90],"paragraph_id":pid});continue
		p=loc["paragraph"];sn=loc["snippet"];a,b=loc["char_start"],loc["char_end"]
		pt=p.get("text")or""
		tx=_pick1(it,("text","claim","statement","assertion","claim_text"))
		tx=tx.strip()if isinstance(tx,str)and tx.strip()else sn
		rel_raw=_pick1(it,("relation","predicate","relation_type"))
		hasval=bool(gu.search(sn))
		rel_src="provided"
		if isinstance(rel_raw,str)and rel_raw.strip():
			rn=re.sub(r"[\s\-]+","_",rel_raw.strip().lower())
			if rn in RELATION_VOCAB:
				rel=rn
			elif rn in REL_ALIAS:
				rel=REL_ALIAS[rn];rel_src="alias"
			else:
				rel=gf(tx or sn,"root",hasval,False);rel_src="auto_fallback"
		else:
			rel=gf(tx or sn,"root",hasval,False);rel_src="auto"
		_as,_ao,_ar,_al,_alt,_ah=analyze(sn,"root")
		subj=_pick1(it,("subject","entity","subject_text"))
		subj=subj.strip(" ,;:")if isinstance(subj,str)and subj.strip()else _as
		obj=_pick1(it,("object","obj","value","object_text"))
		if isinstance(obj,str)and obj.strip():
			obj=obj.strip(" ,;:")
		else:
			obj=build_obj(rel,sn,sn)or _ao
		if obj and len(obj)>120:
			obj=obj[:120].rsplit(" ",1)[0]
		neg=it.get("negation")
		if not isinstance(neg,bool):
			neg=bool(gy.search(sn))
		et=_pick1(it,("evidence_type",))
		if et not in("direct","indirect"):
			et="indirect"if(ge.search(tx)or ge.search(sn))else"direct"
		rh=it.get("hedges")
		hedges=[str(h)for h in rh if str(h).strip()]if isinstance(rh,list)else _uniq([m.group(0).lower()for m in gt.finditer(sn)])
		quals=[]
		rq=_pick1(it,("qualifiers","conditions","qualifier"))
		if isinstance(rq,list):
			for qq in rq[:6]:
				if len(quals)>=4:
					break
				if isinstance(qq,str):
					qt,qtype=qq.strip(),None
				elif isinstance(qq,dict):
					_qv=_pick1(qq,("text","quote","value","phrase"))
					qt=_qv.strip()if isinstance(_qv,str)else""
					qtype=_pick1(qq,("type","kind"))
				else:
					continue
				if not qt:
					continue
				pos=pt.find(qt)
				if pos<0:
					pos=pt.lower().find(qt.lower())
				if pos<0:
					continue
				if not(isinstance(qtype,str)and qtype.strip()):
					qtype=_qual_type(qt,pt,pos)
				quals.append({"type":qtype.strip(),"text":pt[pos:pos+len(qt)],"char_start":pos,"char_end":pos+len(qt)})
		quals.sort(key=lambda x:x["char_start"])
		inh=False;ctx=None
		pref=None
		if tx!=sn:
			if tx.endswith(sn)and len(tx)>len(sn):
				pref=tx[:len(tx)-len(sn)].strip()
			else:
				psub=_pick1(it,("subject","entity","subject_text"))
				if isinstance(psub,str)and psub.strip()and compose_text(psub,sn)==tx:
					pref=psub.strip(" ,;:")
		if pref and len(pref)<=80 and compose_text(pref,sn)==tx:
			inh=True
			ctx={"snippet":sn,"paragraph_id":p["id"],"char_start":a,"char_end":b,"subject":pref}
			if _pick1(it,("subject","entity","subject_text"))is None:
				subj=pref
		sidx=0
		try:
			for si,(ss,se)in enumerate(split_sentences(pt)):
				if ss<=a<se:
					sidx=si;break
		except Exception:
			pass
		ev={"snippet":sn,"paragraph_id":p["id"],"page":p.get("page"),"section":p.get("section"),"char_start":a,"char_end":b,"sentence_index":sidx}
		rat=_pick1(it,("rationale","basis","why","note","reason","comment"))
		cur={"quote":re.sub(r"\s+"," ",str(q)).strip(),"matched":loc["matched"],"paragraph_repaired":bool(repaired),"relation_source":rel_src,"text_mode":"verbatim"if tx==sn else("composed"if inh else"restated"),"rationale":str(rat).strip()[:240]if isinstance(rat,str)and rat.strip()else None}
		_level=None
		cf=_pick1(it,("confidence",))
		if isinstance(cf,str)and cf.strip().lower()in("high","medium","low"):
			_level=cf.strip().lower()
		elif isinstance(cf,dict)and cf.get("level")in("high","medium","low"):
			_level=cf["level"]
		raws.append({"claim_id":None,"nanopub_id":None,"text":tx,"subject":subj,"relation":rel,"relation_group":relation_group(rel),"object":obj,"negation":bool(neg),"qualifiers":quals,"evidence":ev,"evidence_type":et,"hedges":hedges,"split_kind":"curated","subject_inherited":inh,"context_span":ctx,"confidence":None,"checks":None,"extraction_method":"agent-curated %s"%VERSION,"curation":cur,"_cur_level":_level})
	auto_added=0
	if include_auto:
		auto,_n=ga(wo)
		spans=[(c["evidence"]["paragraph_id"],c["evidence"]["char_start"],c["evidence"]["char_end"])for c in raws]
		ntexts={gs(c["text"])for c in raws}
		for c in auto:
			ev=c["evidence"]
			if any(ev["paragraph_id"]==pid and not(ev["char_end"]<=a or ev["char_start"]>=b)for pid,a,b in spans):
				continue
			if gs(c["text"])in ntexts:
				continue
			ntexts.add(gs(c["text"]))
			c["extraction_method"]="auto-fill %s"%VERSION
			raws.append(c);auto_added+=1
	meta={"provided":len(items),"accepted":len(raws)-auto_added,"rejected":len(rej),"include_auto":bool(include_auto),"auto_added":auto_added}
	return raws,rej,meta
