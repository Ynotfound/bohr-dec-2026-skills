import csv,hashlib,html,io,json,re,shutil,subprocess,zlib
from pathlib import Path
SKILL="reading-nanopubs"
VERSION="3.8.0"
RELATION_VOCAB=["causes","leads_to","increases","decreases","no_effect","enhances","inhibits","activates","contains","has_value","equals","outperforms","associated_with","suggests","indicates","shows","states"]
RELATION_GROUPS={"causal":["causes","leads_to"],"quantitative":["increases","decreases","no_effect","enhances","inhibits","activates","has_value"],"comparative":["outperforms","equals","associated_with"],"descriptive":["contains","shows","indicates","states"],"epistemic":["suggests"]}
STATUSES=["success","partial","cannot_determine","failed"]
SOURCE_FIELDS=["title","authors","year","doi","venue","version"]
CORE_SOURCE=("title","authors","year")
gq={"title":["title","paper_title","name","article_title","paper_name","document_title"],"authors":["authors","author","creators","author_list","author_names","byline"],"year":["year","publication_year","pub_year","date","published_year","publication_date","published","year_published","issued"],"doi":["doi","DOI"],"venue":["venue","journal","container_title","journal_name","publication_title","booktitle","proceedings","journal_title"],"version":["version","edition","revision"],"url":["url","link","source_url"],"identifier":["identifier","id","paper_id","pmid","pmcid","arxiv","arxiv_id"]}
gE=["paragraphs","passages","blocks","materials","pages","page_texts","sections","documents","corpus","chunks","article","article_text","body_text","main_text","text_blocks","abstracts","excerpts","excerpt","source_text","raw_text","paper_text","input_text","texts","content_blocks","reading_material","content","manuscript","fulltext","full_text_body","material_text","materials_text","text_body","body","paper_content","document_text","main_content","article_body","source_text_body"]
gP1=re.compile(r"(?i)^(it|they|this|these|he|she)\b\s*")
gP2=re.compile(r"(?i)^(its|their|his|her)\b\s*")
def compose_text(subj,sn):
	s=str(subj or"").strip().strip(" ,;:")
	if not s:
		return sn
	m=gP1.match(sn)
	if m:
		return s+" "+sn[m.end():]
	m=gP2.match(sn)
	if m:
		return s+("'"if s.endswith("s")else"'s")+" "+sn[m.end():]
	return s+" "+sn
gd={"claims":"claims","assertions":"claims","claim_list":"claims","claims_list":"claims","claim_items":"claims","claim_records":"claims","atomic_claims":"claims","atomic_claim":"claims","extracted_claims":"claims","knowledge_claims":"claims","knowledge_units":"claims","knowledge_triples":"claims","triples":"claims","assertion_list":"claims","statement":"claims","statements":"claims","findings":"claims","results":"claims","断言":"claims","声明":"claims","声明列表":"claims","原子断言":"claims",
"nanopublications":"nanopublications","nanopublication":"nanopublications","nanopubs":"nanopublications","nanopub":"nanopublications","nanopub_list":"nanopublications","nanopub_records":"nanopublications","nanopub_claims":"nanopublications","纳米出版物":"nanopublications",
"evidence":"evidence_index","evidence_index":"evidence_index","evidence_spans":"evidence_index","evidence_list":"evidence_index","evidences":"evidence_index","evidence_records":"evidence_index","evidence_table":"evidence_index","quotes":"evidence_index","证据":"evidence_index","证据片段":"evidence_index","证据定位":"evidence_index",
"sources":"sources","source":"sources","provenance":"sources","source_list":"sources","references":"sources","citations":"sources","bibliography":"sources","provenance_records":"sources","source_info":"sources","source_metadata":"sources","来源":"sources","来源信息":"sources","论文信息":"sources",
"status":"status","run_status":"status","completion_status":"status","状态":"status","运行状态":"status",
"uncertainties":"uncertainties","uncertainty":"uncertainties","limitations":"uncertainties","limitations_and_uncertainties":"uncertainties","caveats":"uncertainties","unresolved_items":"uncertainties","open_questions":"uncertainties","gaps":"uncertainties","不确定性":"uncertainties","局限":"uncertainties",
"summary":"summary","stats":"summary","statistics":"summary","摘要":"summary","统计":"summary",
"case_id":"case_id","checks":"checks","check_results":"checks","validation":"checks","检查":"checks","自检":"checks",
"paragraphs":"paragraphs","paragraph_list":"paragraphs","text_paragraphs":"paragraphs","段落":"paragraphs","原文段落":"paragraphs",
"run":"run","task":"task","task_text":"task","task_description":"task","instruction":"task","instruction_text":"task","user_task":"task","任务":"task","任务说明":"task",
"paper":"paper","paper_metadata":"paper","article_metadata":"paper","metadata":"paper","source_metadata_info":"paper",
"duplicates":"duplicate_groups","duplicate_groups":"duplicate_groups","ingestion":"ingestion",
"change_log":"change_log","changelog":"change_log","change_records":"change_log","change_notes":"change_log","change_history":"change_log","revision_log":"change_log","edit_log":"change_log","modification_log":"change_log","audit_log":"change_log","history":"change_log","变更记录":"change_log","修改记录":"change_log","变更日志":"change_log",
"questions":"questions","question_list":"questions","question_items":"questions","question_set":"questions","queries":"questions","evaluation_questions":"questions","query_list":"questions","问题":"questions","问题列表":"questions","问题清单":"questions","题目":"questions",
"answers":"answers","answer_list":"answers","qa":"answers","qa_pairs":"answers","question_answers":"answers","questions_answers":"answers","question_answer_pairs":"answers","questions_and_answers":"answers","answers_list":"answers","responses":"answers","问答":"answers","答案":"answers","问答对":"answers","问题答案":"answers","回答":"answers","答案列表":"answers",
"confidence_summary":"confidence_summary","confidence":"confidence_summary","confidence_levels":"confidence_summary","confidence_overview":"confidence_summary","confidence_distribution":"confidence_summary","confidence_stats":"confidence_summary","confidence_counts":"confidence_summary","confidence_breakdown":"confidence_summary","置信度汇总":"confidence_summary","置信度分布":"confidence_summary","置信度统计":"confidence_summary","置信度":"confidence_summary",
"identifiers":"identifiers","identifier_list":"identifiers","ids":"identifiers","id_list":"identifiers","external_ids":"identifiers","paper_ids":"identifiers","source_ids":"identifiers","paper_identifiers":"identifiers","document_identifiers":"identifiers","标识符":"identifiers","文献标识符":"identifiers","标识信息":"identifiers"}
gD=(".txt",".md",".markdown",".text",".rst",".tex")
gC=(".html",".htm",".xhtml")
gb=8000
gl=4000
g_budget=60000

gM=re.compile(r"[^\s<>\"']+\.(?:pdf|txt|md|markdown|text|rst|tex|html?|xhtml|json|csv|tsv)$",re.I)
gm={"output_contract","output contract","contract","result","result.json","fields","required_fields","required fields","output_fields","output fields","schema","输出契约","交付要求","输出要求","输出","结果","要求","字段","字段名","field","fields list","field_name","类型","说明","含义","备注","示例","描述"}
class NanoError(Exception):
	"""Readable, user-facing input or usage error."""
def gQ(v):
	return re.sub(r"\s+"," ",str(v)).strip()
def canon(o):
	return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":"))
def sha12(t):
	return hashlib.sha256(t.encode("utf8")).hexdigest()[:12]
_NQ={"‘":"'","’":"'","‚":"'","“":'"',"”":'"',"„":'"',"–":"-","—":"-","−":"-","‑":"-","\u00a0":" ","\u2009":" ","\u202f":" ","\ufeff":""}
def quote_norm(s):
	t="".join(_NQ.get(ch,ch)for ch in str(s or""))
	return re.sub(r"\s+"," ",t).strip().lower()
def dump_json(path,obj):
	p=Path(path)
	p.parent.mkdir(parents=True,exist_ok=True)
	p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf8",newline="\n")
	return p
def load_json(path):
	p=Path(path)
	if not p.is_file():
		raise NanoError("input file not found: %s"%path)
	try:
		return json.loads(p.read_bytes().decode("utf-8-sig"))
	except OSError as exc:
		raise NanoError("cannot read input %s: %s"%(path,exc))
	except UnicodeDecodeError as exc:
		raise NanoError("input is not valid UTF-8: %s (%s)"%(path,exc))
	except json.JSONDecodeError as exc:
		raise NanoError("invalid JSON in %s: line %d column %d: %s"%(path,exc.lineno,exc.colno,exc.msg))
gy=re.compile(r"^\s*(?:\[\s*page\s+(\d+)\s*\]|page\s+(\d+)\s*$|-{2,}\s*page\s+(\d+)\s*-{2,}|<!--\s*page\s+(\d+)\s*-->)\s*$",re.I)
gt=re.compile(r"\[\s*page\s+(\d+)\s*\]",re.I)
gO=re.compile(r"(?is)<(script|style)[^>]*>.*?</\1>")
gA=re.compile(r"(?i)</?(?:p|div|br|li|tr|h[1-6]|section|article|table|ul|ol|pre|blockquote)[^>]*>")
gV=re.compile(r"(?s)<[^>]+>")
def gu(s):
	s=gA.sub("\n",gO.sub(" ",str(s)))
	return html.unescape(gV.sub(" ",s))
def split_text_blocks(text,start_page=1):
	text=str(text).replace("\r\n","\n").replace("\r","\n")
	_d,_h=[],start_page
	for _c in text.split("\f"):
		_e,_h=_h,_h+1
		_b=[]
		for _f in _c.split("\n"):
			m=gy.match(_f)
			if m:
				if _b:
					_d.append((_e,"\n".join(_b)));_b=[]
				_e=int(next(g for g in m.groups()if g));continue
			_b.append(_f)
		if _b:
			_d.append((_e,"\n".join(_b)))
	_g=[]
	for pg,_a in _d:
		for _i in re.split(r"\n\s*\n",_a):
			t=gQ(gt.sub(" ",_i))
			if t:
				_g.append({"text":t,"page":pg})
	return _g
def gL(v):
	if v is None or isinstance(v,bool):
		return None
	if isinstance(v,int):
		return v
	m=re.search(r"\d+",str(v))
	return int(m.group(0))if m else None
def gF(item):
	for k in("text","content","paragraph","paragraph_text","body","passage","raw_text","sentence","chunk","value"):
		if isinstance(item.get(k),str)and gQ(item[k]):
			return k
	return None
def gk(item,defs,depth=0):
	if depth>6:
		return[]
	if isinstance(item,str):
		t=gQ(item)
		return[dict(defs,text=t)]if t else[]
	if isinstance(item,list):
		return[b for sub in item for b in gk(sub,defs,depth+1)]
	if not isinstance(item,dict):
		return[]
	_d=item.get("id",item.get("paragraph_id",item.get("pid",defs.get("id"))))
	_c=item.get("page",item.get("page_number",item.get("page_no",defs.get("page"))))
	_e=item.get("section",item.get("section_title",item.get("heading",defs.get("section"))))
	_a={"id":_d,"page":gL(_c),"section":_e}
	tk=gF(item)
	_b=[dict(_a,text=gQ(item[tk]))]if tk else[]
	for k in("paragraphs","passages","blocks","items","pages"):
		if isinstance(item.get(k),list):
			sd={"id":None,"page":_a["page"],"section":_a["section"]or(item.get("title")if isinstance(item.get("title"),str)else None)}
			for _f in item[k]:
				_b.extend(gk(_f,sd,depth+1))
	return _b
def gP(raw):
	if not isinstance(raw,dict):
		return raw
	for w in("case","input","data","workorder","payload","request","case_data","case_info","record","entry","params","submission"):
		_a=raw.get(w)
		if isinstance(_a,dict)and not any(k in raw for k in gE+["full_text","text","body","abstract_text"]):
			return _a
	return raw
gWRAP=("case","input","data","workorder","payload","request","case_data","case_info","record","entry","params","submission","meta","metadata","context","task_info","source")
def deep_pick(obj,keys,depth=3):
	if not isinstance(obj,dict)or depth<0:
		return None
	for k in keys:
		v=obj.get(k)
		if v not in(None,"",[],{}):
			return v
	for w in gWRAP:
		v=obj.get(w)
		if isinstance(v,dict):
			r=deep_pick(v,keys,depth-1)
			if r is not None:
				return r
	return None
gCF=re.compile(r"[^\s<>\"']+\.(?:json|ya?ml|txt|md|markdown|text)$",re.I)
gDEEP_SKIP=set("case_id caseid id ids output_contract output_spec required_fields contract output_contract_file contract_file output_fields deliverable_fields task task_description task_text instruction instructions instruction_text prompt query question questions qa question_list qa_pairs answers output title authors year doi venue version url identifier result schema constraints grading rubric notes note description desc instructions disclaimer license citation citations acknowledgments acknowledgement keywords preserved preserved_fields fictional".split())
gDEEP_WRAP=set("paper source publication metadata".split())
def _deep_texts(obj,path="",depth=0,out=None):
	if out is None:
		out=[]
	if depth>5 or len(out)>=40:
		return out
	if isinstance(obj,str):
		t=obj.strip()
		if len(t)>=40 and not gM.fullmatch(t)and t[:1]not in("{["):
			out.append((path,t))
		return out
	if isinstance(obj,list):
		for it in obj:
			_deep_texts(it,path,depth+1,out)
		return out
	if isinstance(obj,dict):
		for k,v in obj.items():
			kl=str(k).lower()
			if kl in gDEEP_SKIP or kl.startswith("$"):
				continue
			if kl in gDEEP_WRAP and isinstance(v,dict):
				continue
			if isinstance(v,(str,list,dict)):
				_deep_texts(v,(path+"."+str(k))if path else str(k),depth+1,out)
	return out
gQ_KEYS=("questions","question_list","question_items","question_set","queries","evaluation_questions","query_list")
gQ_ITEM_KEYS=("question","q","query","text","prompt","question_text","ask","content")
gQ_CUE=re.compile(r"[?？]|什么|哪些|哪个|哪一|哪几|如何|怎样|怎么|是否|多少|为何|为什么|试述|简述")
gCFG_DEFAULT={"max_questions":40,"answer_min_coverage":0.5}
def load_config():
	_cfg=dict(gCFG_DEFAULT)
	try:
		p=Path(__file__).resolve().parent.parent/"config.json"
		if p.is_file():
			d=json.loads(p.read_bytes().decode("utf-8-sig"))
			if isinstance(d,dict):
				src=d.get("defaults")if isinstance(d.get("defaults"),dict)else d
				for k,v in src.items():
					if k in _cfg and isinstance(v,(int,float))and not isinstance(v,bool):
						_cfg[k]=v
	except Exception:
		pass
	return _cfg
def _q_text(it):
	if isinstance(it,str):
		return gQ(it)
	if isinstance(it,dict):
		for k in gQ_ITEM_KEYS:
			v=it.get(k)
			if isinstance(v,str)and gQ(v):
				return gQ(v)
	return None
gQ_SKIP=set("output_contract output_spec required_fields contract contract_file output_contract_file output_fields deliverable_fields schema properties definitions rubric grading criteria scoring".split())
def gq_clean(s):
	t=re.sub(r"[*_`]+","",str(s or""))
	t=re.sub(r"^(?:[-*•‣●◦–—]+|(?:问题|题目|q|Q)\s*\d*\s*[:.、：)）]|\d+\s*[.)、：:])\s*","",t.strip()).strip()
	return gQ(t)
def sibling_task_text(base_dir):
	if not base_dir:
		return ""
	try:
		bd=Path(base_dir)
	except Exception:
		return ""
	for nm in("task.md","task.txt"):
		try:
			p=bd/nm
			if p.is_file():
				t=p.read_bytes().decode("utf-8-sig","ignore")
				t=re.sub(r"\r\n?","\n",t).strip()
				if t:
					return t[:4000]
		except OSError:
			continue
	return ""
def _task_question_lines(task):
	out=[]
	for ln in str(task).replace("\r","\n").splitlines():
		s=ln.strip()
		if not s or len(s)<6 or len(s)>300:
			continue
		if s.startswith(("#","|",">","```","~~~")) or s.count("|")>=2 or re.fullmatch(r"[-=*_~\s]{3,}",s):
			continue
		if re.search(r"https?://|www\.",s,re.I):
			continue
		s2=gq_clean(s)
		if len(s2)<6 or len(s2)>300:
			continue
		if not gQ_CUE.search(s2):
			continue
		if s2.endswith(("：",":","。")) and not s2.endswith(("？","?")):
			continue
		out.append(s2)
	return out
def _deep_questions(obj,depth=3):
	if depth<0 or not isinstance(obj,dict):
		return None
	for k in gQ_KEYS:
		v=obj.get(k)
		if isinstance(v,(list,dict))and v:
			return v
	for k,v in obj.items():
		if str(k).lower()in gQ_SKIP or not isinstance(v,dict):
			continue
		r=_deep_questions(v,depth-1)
		if r is not None:
			return r
	return None
def extract_questions(raw,base_dir=None):
	c=gP(raw)
	c=c if isinstance(c,dict)else{}
	out,seen=[],set()
	_limit=int(load_config().get("max_questions")or 40)
	def add(txt,src):
		t=gq_clean(txt)
		if not t or len(t)<4 or len(t)>400:
			return
		k=t.lower()
		if k in seen or len(out)>=_limit:
			return
		seen.add(k)
		out.append({"question_id":"Q%03d"%(len(out)+1),"question":t,"source":src})
	def walk(v,src):
		if isinstance(v,str):
			add(v,src)
		elif isinstance(v,list):
			for it in v:
				walk(it,src)
		elif isinstance(v,dict):
			if any(k in v for k in gQ_ITEM_KEYS):
				t=_q_text(v)
				if t:
					add(t,src)
			else:
				for vv in v.values():
					walk(vv,src)
	srcs=[x for x in(c,raw)if isinstance(x,dict)]
	for src in srcs:
		for k in gQ_KEYS:
			v=src.get(k)
			if v not in(None,"",[],{}):
				walk(v,"explicit")
				break
		if out:
			break
	if not out:
		for src in srcs:
			v=_deep_questions(src)
			if v is not None:
				walk(v,"explicit")
				if out:
					break
	if not out:
		for src in srcs:
			v=src.get("question")
			if isinstance(v,(str,list)):
				walk(v,"explicit")
	if not out:
		for src in srcs:
			task=next((src[k]for k in("task","task_description","task_text","instruction","instruction_text","prompt")if src.get(k)not in(None,"",[],{})),None)
			if isinstance(task,dict):
				task=task.get("description")or task.get("text")or task.get("question")
			if isinstance(task,str):
				for ln in _task_question_lines(task):
					add(ln,"task_lines")
				if out:
					break
	if not out:
		for ln in _task_question_lines(sibling_task_text(base_dir)):
			add(ln,"task_md")
	return out
def resolve_contract(v,base_dir=None):
	if isinstance(v,dict):
		if v and set(v)<={"$ref","ref","file","path","source","filename"}:
			f=next((v[k]for k in("$ref","ref","file","path","source","filename")if isinstance(v.get(k),str)),None)
			if f:
				return resolve_contract(f,base_dir)
		return v
	if not isinstance(v,str):
		return v
	s=v.strip().strip("\"'")
	if len(s)>300 or not gCF.fullmatch(s):
		return v
	p=Path(s)
	if p.is_absolute():
		cands=[p]
	elif base_dir:
		bd=Path(base_dir)
		cands=[bd/p,bd/"environment"/p,bd/"input"/p,p]
	else:
		cands=[p]
	for cp in cands:
		try:
			if not cp.is_file():
				continue
			txt=cp.read_bytes().decode("utf-8-sig","ignore")
		except OSError:
			continue
		if not txt.strip():
			return v
		if cp.suffix.lower()==".json":
			try:
				return json.loads(txt)
			except Exception:
				return txt
		return txt
	return v
def ge(name,base_dir):
	s=str(name).strip().strip("\"'")
	p=Path(s)
	if p.is_absolute()or not base_dir:
		return[p]
	bd=Path(base_dir)
	return[bd/p,bd/"environment"/p,p]
def gs(b):
	mp=dict(zip(b"nrtbf",b"\n\r\t\b\f"))
	def rep(m):
		s=m.group(1)
		if s[:1]in b"01234567":
			return bytes([int(s,8)&255])
		return b"" if s in(b"\n",b"\r")else mp.get(s,s)
	return re.sub(rb"\\([0-7]{1,3}|[\s\S])",rep,b)
def gG(b):
	if b[:2]==b"\xfe\xff":
		return b[2:].decode("utf-16-be","ignore")
	try:
		return b.decode("utf-8")
	except UnicodeDecodeError:
		return b.decode("latin-1","ignore")
gI=re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]+>|Tj|TJ|'|\"|Td|TD|T\*|Tm")
def gg(content):
	_b=[]
	for bt in re.finditer(rb"BT(.*?)ET",content,re.S):
		_a=[]
		for m in gI.finditer(bt.group(1)):
			t=m.group(0)
			if t[:1]==b"(":
				_a.append(gG(gs(t[1:-1])))
			elif t[:1]==b"<" and t[-1:]==b">":
				h=re.sub(rb"\s+",b"",t[1:-1])
				h+=b"0"*(len(h)%2)
				try:
					_a.append(gG(bytes.fromhex(h.decode("ascii"))))
				except ValueError:
					pass
			else:
				_a.append(" ")
		s=" ".join("".join(_a).split())
		if s:
			_b.append(s)
	return " ".join(_b)
def extract_pdf_text(data):
	_r=""
	try:
		_xp=Path(__file__).resolve().parent
		import sys as _sys
		if str(_xp)not in _sys.path:
			_sys.path.insert(0,str(_xp))
		import nano_pdf
		_r=nano_pdf.extract_pages_text(data)
	except Exception:
		_r=""
	if _r and pdf_text_clean(_r):
		return _r
	return extract_pdf_text_legacy(data)
def extract_pdf_text_legacy(data):
	_d,_tot=[],0
	try:
		for m in re.finditer(rb"stream\r?\n(.*?)endstream",data,re.S):
			if _tot>=2000000 or len(_d)>=500:
				break
			_e=m.group(1)
			_e=_e[:-2]if _e.endswith(b"\r\n")else(_e[:-1]if _e.endswith((b"\n",b"\r"))else _e)
			_b=[]
			try:
				_c=zlib.decompressobj().decompress(_e,4000000)
				if _c:
					_b.append(_c)
			except Exception:
				pass
			_b.append(_e)
			for _a in _b:
				if b"BT" in _a and(b"Tj" in _a or b"TJ" in _a):
					st=gg(_a)
					if st:
						_d.append(st);_tot+=len(st);break
	except Exception:
		return ""
	return "\f".join(_d)
def pdf_text_clean(t,min_chars=30,min_ratio=0.75):
	_s=str(t or"").replace("\f","").strip()
	if len(_s)<min_chars:
		return False
	_g=sum(1 for ch in _s if ch.isprintable()and(ch.isascii()or ch.isalpha()or ord(ch)>=0x2E80 or ch in"°±µμ·–—‘’“”"))
	return _g/float(max(1,len(_s)))>=min_ratio
def pdf_text_external(fp,timeout=25):
	try:
		exe=shutil.which("pdftotext")
		if not exe:
			return ""
		for args in((exe,"-layout","-enc","UTF-8",str(fp),"-"),(exe,str(fp),"-")):
			try:
				cp=subprocess.run(args,capture_output=True,timeout=timeout)
			except Exception:
				continue
			out=cp.stdout.decode("utf-8","ignore")if cp.stdout else""
			if cp.returncode==0 and out.strip():
				return out
	except Exception:
		pass
	return ""
def gW(data):
	try:
		return data.decode("utf-8-sig")
	except UnicodeDecodeError:
		return data.decode("latin-1","ignore")
def gB(fp,skipped,name,depth=0):
	_f,_g=fp.suffix.lower(),fp.stem
	def skip(reason):
		skipped.append({"source":name,"reason":reason,"ext":_f})
	try:
		_c=fp.read_bytes()
	except OSError:
		skip("unreadable_file");return[]
	def pack(text):
		return[{"id":None,"page":b["page"],"section":_g,"text":b["text"]}for b in split_text_blocks(text)]
	if _f==".pdf":
		_j=extract_pdf_text(_c)
		if not pdf_text_clean(_j):
			_alt=pdf_text_external(fp)
			if _alt and len(_alt.strip())>len((_j or"").strip()):
				_j=_alt
		_a=pack(_j)if (_j or"").strip()else[]
		if not _a:
			skip("pdf_text_unavailable")
		return _a
	if _f in gC:
		return pack(gu(gW(_c)))
	if _f in(".csv",".tsv"):
		_i,_e=gW(_c),[]
		try:
			for _d in csv.reader(io.StringIO(_i),delimiter="\t" if _f==".tsv" else ","):
				_b=[gQ(c)for c in _d if gQ(c)]
				if _b:
					_e.append(" ".join(_b))
		except Exception:
			_e=[gQ(x)for x in _i.splitlines()if gQ(x)]
		return[{"id":None,"page":None,"section":_g,"text":t}for t in _e]
	if _f==".json":
		if depth>3:
			return[]
		try:
			_h=json.loads(gW(_c))
		except Exception:
			skip("invalid_json");return[]
		sb,ss=gn(_h if isinstance(_h,dict)else{"paragraphs":_h},fp.parent,depth+1)
		skipped.extend(ss);return sb
	if _f in gD:
		if b"\x00" in _c[:4096]:
			skip("needs_text_extraction");return[]
		return pack(gW(_c))
	skip("needs_text_extraction")
	return[]
def gr(item):
	if not isinstance(item,dict):
		return None
	for k in("path","file","filename","file_path","source_path","local_path"):
		v=item.get(k)
		if isinstance(v,str)and v.strip():
			return v.strip()
	for k in("name","title","material"):
		v=item.get(k)
		if isinstance(v,str)and gM.fullmatch(v.strip()):
			return v.strip()
	return None
def gn(raw,base_dir=None,depth=0):
	_a,_d=[],[]
	c=gP(raw)
	if depth>4 or not isinstance(c,dict):
		return _a,_d
	base_dir=Path(base_dir)if base_dir else None
	_seen=set()
	def add_file(name):
		name=str(name).strip().strip("\"'")
		if name in _seen:
			return
		_seen.add(name)
		fp=next((cp for cp in ge(name,base_dir)if cp.is_file()),None)
		if fp:
			_a.extend(gB(fp,_d,name,depth));return
		_g=Path(name).suffix.lower()
		_f="file_not_found" if _g in(".txt",".md",".markdown",".text",".json",".csv",".tsv",".html",".htm")else "needs_text_extraction"
		_d.append({"source":name,"reason":_f,"ext":_g or "(none)"})
	def add_dir(path):
		p=Path(str(path))
		cands=[p]if p.is_absolute()else([base_dir/p]if base_dir else[])+[p]
		dp=next((x for x in cands if x.is_dir()),None)
		if not dp:
			return
		ok=set(gD)|set(gC)|{".pdf",".json",".csv",".tsv"}
		try:
			files=sorted((x for x in dp.rglob("*")if x.is_file()and x.suffix.lower()in ok),key=lambda x:str(x))
		except OSError:
			files=[]
		for fp in files[:60]:
			if base_dir:
				try:
					nm=fp.relative_to(base_dir).as_posix()
				except ValueError:
					nm=str(fp)
			else:
				nm=str(fp)
			add_file(nm)
	def add_text(txt,sec,page=None):
		if re.search(r"<(?:p|html|div|br)\b",txt,re.I):
			txt=gu(txt)
		for b in split_text_blocks(txt):
			_a.append({"id":None,"page":gL(page)if page is not None else b["page"],"section":sec,"text":b["text"]})
	def put(it,sec,page=None):
		if isinstance(it,str):
			if gM.fullmatch(it.strip()):
				add_file(it)
			else:
				add_text(it,sec,page)
			return
		_f=gr(it)
		_a.extend(gk(it,{"id":None,"page":page,"section":sec}))
		if _f:
			add_file(_f)
	for _b in gE:
		v=c.get(_b)
		if v is None:
			continue
		if isinstance(v,str):
			add_text(v,_b)
		elif isinstance(v,dict):
			if gF(v)or any(k in v for k in("paragraphs","passages","blocks","items","pages")):
				put(v,_b)
			else:
				for sk,_e in v.items():
					for it in(_e if isinstance(_e,list)else[_e]):
						put(it,sk)
		elif isinstance(v,list):
			for i,it in enumerate(v):
				if _b in("pages","page_texts"):
					if isinstance(it,dict)and not any(it.get(k)is not None for k in("page","page_number","page_no")):
						it=dict(it,page=i+1)
					put(it,_b,i+1)
				else:
					put(it,_b)
	if not _a:
		for _b in("full_text","text","body","abstract_text","abstract"):
			if isinstance(c.get(_b),str):
				add_text(c[_b],"body");break
	if not _a and isinstance(c.get("paper"),dict)and isinstance(c["paper"].get("abstract"),str):
		add_text(c["paper"]["abstract"],"abstract")
	for _b in("materials_dir","corpus_dir","input_dir"):
		v=c.get(_b)
		for it in(v if isinstance(v,list)else([v]if isinstance(v,str)else[])):
			if isinstance(it,str)and it.strip():
				add_dir(it)
	for _b in("files","materials_files","corpus_files","attachments","resources"):
		v=c.get(_b)
		if v is None:
			continue
		if isinstance(v,dict):
			items=[]
			for k,x in v.items():
				if k in("path","file","filename"):
					items.append({"path":x}if isinstance(x,str)else x)
				elif isinstance(x,str):
					items.append({"name":k,"path":x}if gM.fullmatch(x.strip())else {"name":k,"content":x})
				else:
					items.append(x)
		else:
			items=v if isinstance(v,list)else([v]if isinstance(v,str)else[])
		for it in items:
			if isinstance(it,str):
				if gM.fullmatch(it.strip()):
					add_file(it)
				else:
					add_text(it,_b)
			elif isinstance(it,dict):
				_f=next((it[k]for k in("content","text","body","paragraphs")if isinstance(it.get(k),str)),None)
				if _f is not None and gQ(_f):
					add_text(_f,str(it.get("name")or _b),it.get("page"))
					continue
				_c=gr(it)
				if _c:
					add_file(_c)
	return _a,_d
gAUTH_KEYS=("name","full_name","fullname","display_name","author","name_native","literal","value")
def authors_of(v):
	if isinstance(v,str):
		return[p.strip()for p in re.split(r";|；|,|，|、|\band\b",v)if p.strip()]
	if isinstance(v,list):
		out=[]
		for x in v:
			t=None
			if isinstance(x,str):
				t=x.strip()
			elif isinstance(x,dict):
				t=next((str(x[k]).strip()for k in gAUTH_KEYS if isinstance(x.get(k),str)and x[k].strip()),None)
				if not t:
					g=x.get("given")or x.get("first")or x.get("given_name")or x.get("first_name")
					f=x.get("family")or x.get("last")or x.get("family_name")or x.get("last_name")
					t=" ".join(str(y).strip()for y in(g,f)if isinstance(y,str)and y.strip())or None
			if t:
				out.append(t)
		return out
	return None
def extract_paper(raw):
	c=gP(raw)
	c=c if isinstance(c,dict)else{}
	_r=raw if isinstance(raw,dict)else{}
	_d=None
	for _src in(_r,c):
		if _d is None:
			for k in("paper","source","publication","metadata","article","document"):
				if isinstance(_src.get(k),dict):
					_d=dict(_src[k]);break
	_mk=("title","authors","year","doi","venue","version","url","identifier")
	if _d is not None and not any(_d.get(k)not in(None,"",[],{})for k in _mk):
		for k in("paper","source","publication","article","document"):
			if isinstance(_d.get(k),dict):
				_d=dict(_d[k]);break
	if _d is None:
		_d={}
		for _src in(_r,c):
			for k in _mk:
				if k in _src and _src[k]not in(None,"",[],{}):
					_d[k]=_src[k]
	for _src in(c,_r):
		for k in _mk:
			if _d.get(k)in(None,"",[],{})and _src.get(k)not in(None,"",[],{}):
				_d[k]=_src[k]
	for _src in(_r,c,_d):
		for _idk in("identifiers","ids","external_ids"):
			_v=_src.get(_idk)
			if isinstance(_v,dict):
				for k,_al in(("doi",("doi",)),("pmid",("pmid",)),("pmcid",("pmcid",)),("arxiv",("arxiv","arxiv_id")),("url",("url","link","source_url")),("identifier",("identifier","id"))):
					_val=next((_v[a]for a in _al if _v.get(a)not in(None,"",[],{})),None)
					if _d.get(k)in(None,"",[],{})and _val not in(None,"",[],{}):
						_d[k]=_val
	if _d.get("title")in(None,"",[],{})and isinstance(_r.get("paper"),str)and _r["paper"].strip():
		_d["title"]=_r["paper"].strip()
	_c,_b={},[]
	for f,_a in gq.items():
		v=next((_d[a]for a in _a if _d.get(a)not in(None,"",[],{})),None)
		if f=="authors":
			v=authors_of(v)
		elif f=="year" and v is not None:
			m=re.search(r"\d{4}",str(v));v=int(m.group(0))if m else None
		elif v is not None:
			v=str(v).strip()
		_c[f]=v
		if f in SOURCE_FIELDS and v in(None,"",[]):
			_b.append(f)
	_c["missing_fields"]=_b
	_c["source_id"]="urn:nanopub:source:"+sha12(canon({k:_c.get(k)for k in SOURCE_FIELDS+["url","identifier"]}))
	return _c
def gh(t,limit=gb):
	if len(t)<=limit:
		return[t]
	_b,s,n=[],0,len(t)
	while s<n:
		e=min(n,s+limit)
		if e<n:
			_a=max(t.rfind(ch,s,e)for ch in ".!?。！？")
			if _a>s+limit//2:
				e=_a+1
			else:
				sp=t.rfind(" ",s,e)
				if sp>s+limit//2:
					e=sp
		_c=t[s:e].strip()
		if _c:
			_b.append(_c)
		s=e
		while s<n and t[s].isspace():
			s+=1
	return _b
def deep_text_blocks(path,txt):
	out=[]
	if re.search(r"<(?:p|html|div|br)\b",txt,re.I):
		txt=gu(txt)
	for b in split_text_blocks(txt):
		out.append({"id":None,"page":b["page"],"section":path,"text":b["text"],"origin":"deep_text_fallback"})
	return out
def build_workorder(raw,base_dir=None,source_label=None):
	if isinstance(raw,list):
		raw={"paragraphs":raw}
	if isinstance(raw,str):
		raw={"paragraphs":[raw]}
	if not isinstance(raw,dict):
		raise NanoError("case.json must be a JSON object or array at top level")
	c=gP(raw)
	c=c if isinstance(c,dict)else raw
	_b,_o=gn(raw,base_dir)
	_disc=[]
	_bd=Path(base_dir)if base_dir else None
	_tm=sibling_task_text(_bd)
	if not _b and _bd:
		_ok=set(gD)|set(gC)|{".pdf"}
		_skip={"case.json","task.md","task.txt","readme.md","resources.yaml","resources.yml","skill.md","license","notice.md"}
		_seen=set()
		def _relname(_fp):
			try:
				return _fp.relative_to(_bd).as_posix()
			except ValueError:
				return None
		def _collect(_sub,_depth):
			if not _sub.is_dir():
				return
			try:
				if _depth<=1:
					_ents=sorted((x for x in _sub.iterdir()if x.is_file()and not x.name.startswith(".")),key=lambda x:x.name.lower())
				else:
					_ents=sorted((x for x in _sub.rglob("*")if x.is_file()and not x.name.startswith(".")and not any(part.startswith(".")for part in x.relative_to(_sub).parts)),key=lambda x:str(x).lower())
			except OSError:
				_ents=[]
			for _fp in _ents:
				if len(_disc)>=20:
					break
				if _fp.name.lower()in _skip or _fp.suffix.lower()not in _ok:
					continue
				_rel=_relname(_fp)or str(_fp)
				if _rel in _seen:
					continue
				_seen.add(_rel)
				_disc.append(_rel)
		for _sub in(_bd,_bd/"materials",_bd/"input"):
			if len(_disc)<20:
				_collect(_sub,1)
		for _sub in(_bd/"environment",_bd/"resources",_bd/"files",_bd/"data",_bd/"attachments",_bd/"materials"):
			if len(_disc)<20:
				_collect(_sub,2)
		for _ry in(_bd/"environment"/"resources.yaml",_bd/"resources.yaml",_bd/"environment"/"resources.yml"):
			if not _ry.is_file():
				continue
			try:
				_txt=_ry.read_bytes().decode("utf-8-sig","ignore")
			except OSError:
				continue
			for _m in re.finditer(r"[^\s<>\"',;\[\]{}]+\.(?:pdf|txt|md|markdown|text|rst|tex|html?|xhtml|json|csv|tsv)",_txt,re.I):
				_tok=_m.group(0).strip("\"'`")
				if Path(_tok).name.lower()in _skip:
					continue
				for _cand in(_bd/"environment"/_tok,_bd/_tok):
					try:
						_okp=_cand.is_file()and _cand.suffix.lower()in _ok
					except OSError:
						_okp=False
					if _okp:
						_rel=_relname(_cand)
						if _rel and _rel not in _seen and len(_disc)<20:
							_seen.add(_rel)
							_disc.append(_rel)
			break
		if _disc:
			_b2,_o2=gn({"materials":_disc},base_dir)
			if _b2:
				_b=_b2
				_o=_o+[x for x in _o2 if x not in _o]
			else:
				_o=_o+_o2
	if not _b:
		_h=[]
		for _dp,_dt in _deep_texts(c):
			_h.extend(deep_text_blocks(_dp or"body",_dt))
		if _h:
			_b=_h
	_deep=sorted({str(x.get("section"))for x in _b if isinstance(x,dict)and x.get("origin")=="deep_text_fallback"})
	_i,_n,_g=[],set(),0
	_used,_stop=0,False
	for _f,b in enumerate(_b,1):
		_q=gQ(b.get("text",""))
		if not _q:
			continue
		_m=b.get("id")
		_a=str(_m).strip()if _m not in(None,"")else "p%d"%_f
		_l=gh(_q)
		_g+=len(_l)>1
		for j,_k in enumerate(_l):
			if len(_i)>=gl or _used+len(_k)>g_budget:
				_o.append({"source":"blocks","reason":"paragraph_limit_exceeded" if len(_i)>=gl else "text_budget_exceeded","ext":""})
				_stop=True
				break
			_c=_a if j==0 else "%s-%d"%(_a,j+1)
			_j,k=_c,2
			while _j in _n:
				_j="%s-%d"%(_c,k);k+=1
			_n.add(_j)
			_used+=len(_k)
			_i.append({"id":_j,"page":gL(b.get("page")),"section":b.get("section"),"text":_k})
		if _stop:
			break
	_h=extract_paper(raw)
	_d=next((str(d[k]).strip()for d in(raw,c)for k in("case_id","caseId","id")if isinstance(d.get(k),(str,int))and not isinstance(d.get(k),bool)and str(d[k]).strip()),None)
	if not _d:
		_v=deep_pick(raw,("case_id","caseId","caseid","case-id","case_key","task_id"))
		if isinstance(_v,(str,int))and not isinstance(_v,bool)and str(_v).strip():
			_d=str(_v).strip()
	if not _d:
		_d="case-"+sha12(canon({"paper":_h.get("doi"),"n":len(_i),"head":_i[0]["text"][:80]if _i else ""}))
	def pick(keys):
		for k in keys:
			for d in(c,raw):
				if isinstance(d,dict)and d.get(k)not in(None,"",[],{}):
					return d[k]
		return None
	def pick_deep(keys):
		v=pick(keys)
		return v if v is not None else deep_pick(raw,keys)
	_p=pick_deep(("task","task_description","instruction","instruction_text","task_text","prompt","query","question","任务","任务说明"))
	if isinstance(_p,dict):
		_p=_p.get("description")or _p.get("text")or _p.get("task")or _p.get("question")or canon(_p)
	elif _p is not None and not isinstance(_p,str):
		_p=canon(_p)
	_tsrc="case"if _p not in(None,"")else None
	if _p in(None,"")and _tm:
		_p,_tsrc=_tm,"task.md"
	_e=pick_deep(("output_contract","output_spec","required_fields","contract","output_contract_file","contract_file","output_spec_file","output_fields","deliverable_fields"))
	_e=resolve_contract(_e,_bd)
	U=lambda c,s,m:{"code":c,"severity":s,"message":m,"related_claim":None}
	_r=[U("NEEDS_TEXT_EXTRACTION" if it.get("reason")in("needs_text_extraction","pdf_text_unavailable")else "MATERIAL_TRUNCATED" if it.get("reason")in("paragraph_limit_exceeded","text_budget_exceeded") else "MATERIAL_SKIPPED","warn","material not used: %s (%s)"%(it.get("source"),it.get("reason")))for it in _o]
	if _g:
		_r.append(U("LONG_PARAGRAPH_SPLIT","info","%d long paragraph(s) split at sentence boundaries"%_g))
	if _deep and _i:
		_r.append(U("DEEP_TEXT_FALLBACK","info","no standard text field matched; used nested text values from: "+", ".join(_deep[:6])))
	if _disc and _i:
		_r.append(U("MATERIALS_AUTO_DISCOVERED","info","materials discovered next to the case file: "+", ".join(_disc)))
	if _tsrc=="task.md":
		_r.append(U("TASK_MD_FALLBACK","info","task text was read from the sibling task.md/task.txt next to the input"))
	if not _i:
		_r.append(U("NO_TEXT_MATERIAL","warn","no paragraph text was found in the input"))
	_r+=[U("SOURCE_FIELD_MISSING","warn"if f in CORE_SOURCE else"info","source metadata field missing: %s"%f)for f in _h["missing_fields"]]
	return{"case_id":_d,"task":_p,"paper":_h,"paragraphs":_i,"output_contract":_e,"questions":extract_questions(raw,_bd),"ingestion":{"norm_rule":"collapse_whitespace","blocks_found":len(_b),"paragraphs":len(_i),"text_chars":_used,"skipped":_o,"long_paragraphs_split":_g,"discovered_files":_disc,"deep_text_fields":_deep,"task_source":_tsrc},"ingestion_uncertainties":_r,"source_label":source_label}
def looks_like_workorder(obj):
	return isinstance(obj,dict)and isinstance(obj.get("paragraphs"),list)and isinstance(obj.get("paper"),dict)and "ingestion_uncertainties" in obj
def gw(s):
	return re.sub(r"\s+"," ",re.sub(r"^\d+[.)、]\s*","",str(s).strip().strip("`*_#-• \t\"'"))).strip()
def ga(text):
	_a=[]
	_lines=str(text).replace("\r","\n").splitlines()
	for _i,ln in enumerate(_lines):
		ln=ln.strip()
		if not ln:
			continue
		if ln.startswith("```")or ln.startswith("~~~"):
			continue
		if ln.startswith("|"):
			_nx=_lines[_i+1].strip()if _i+1<len(_lines)else""
			if re.fullmatch(r"\|?[\s:\-|]+\|?",_nx)and "-"in _nx:
				continue
			ln=ln.strip("|").split("|")[0].strip()
			if not ln or re.fullmatch(r"[\s:\-]+",ln):
				continue
		ln=re.sub(r"^\s*(?:#+|[-*+•>]|\d+[.)、])\s*","",ln).replace("**","").replace("`","").strip()
		if not ln:
			continue
		_head=re.split(r"[:：]|—|–|\s-\s",ln,1)[0]
		for p in re.split(r"[,;/、]",_head):
			p=p.strip().strip("\"' ")
			p=re.sub(r"\s*[（(].*$","",p).strip()
			if p and len(p)<=40 and len(p.split())<=5 and re.fullmatch(r"[\w\u4e00-\u9fff .\-/]+",p):
				_a.append(p)
	if not _a and str(text).strip():
		_a=[p for p in re.split(r"[,;\s]+",str(text).strip())if p]
	return _a
gMETA=set("type description title version schema_version notes note instructions $schema additionalproperties required definitions oneof anyof allof example examples default format enum const name".split())
def go(c,depth=0):
	_d=[]
	if depth>4:
		return[]
	if isinstance(c,dict):
		if isinstance(c.get("properties"),dict):
			_d=list(c["properties"])
		else:
			for _a in("schema","fields","required_fields","output_fields","expected_fields"):
				if c.get(_a)is not None:
					_d=go(c[_a],depth+1)
					if _d:
						break
			if not _d:
				for _a in("columns","keys","contract","output_contract","items"):
					_v=c.get(_a)
					if isinstance(_v,(list,dict)):
						_d=go(_v,depth+1)
						if _d:
							break
			if not _d and isinstance(c.get("required"),list):
				_d=go(c["required"],depth+1)
			if not _d:
				_schema=any(k in c for k in("type","$schema","required","properties","additionalproperties","additionalProperties","oneOf","anyOf","allOf","definitions"))
				_d=[k for k in c if isinstance(k,str)and not k.startswith("$")and(not _schema or k.lower()not in gMETA)]
	elif isinstance(c,list):
		for it in c:
			if isinstance(it,str):
				_d.append(it)
			elif isinstance(it,dict):
				_b=next((it[k]for k in("name","field","field_name","key","id","title","path","column","column_name","property","label")if isinstance(it.get(k),str)),None)or(next(iter(it))if len(it)==1 and isinstance(next(iter(it)),str)else None)
				if _b is not None:
					_d.append(_b)
				else:
					_d.extend(go(it,depth+1))
			elif isinstance(it,(list,tuple)):
				_d.extend(go(list(it),depth+1))
	elif isinstance(c,str):
		_s=c.strip()
		if _s[:1]in("{["):
			try:
				return go(json.loads(_s),depth+1)
			except Exception:
				pass
		for m in re.finditer(r"```[A-Za-z]*\s*([\[{][\s\S]*?[\]}])\s*```",_s):
			try:
				_blk=json.loads(m.group(1))
			except Exception:
				continue
			_g=go(_blk,depth+1)
			if _g:
				_d=_g;break
		if not _d:
			_d=ga(_s)
	_c=[]
	for n in _d:
		if not isinstance(n,str):
			continue
		n=gw(n)
		if n and len(n)<=80 and "\n" not in n and n.lower().replace(" ","_")not in gm and all(n.lower()!=x.lower()for x in _c):
			_c.append(n)
	return _c
def gf(name):
	_c=re.sub(r"[^\w\u4e00-\u9fff]+","_",str(name).strip().lower()).strip("_")
	if _c in gd:
		return gd[_c]
	_b=_c.replace("_","")
	if _b in gd:
		return gd[_b]
	if re.search(r"(?:^|_)ids?$",_c)or re.search(r"(?:^|_)counts?$",_c)or re.search(r"(?:^|_)(?:notes?|comments?|descriptions?|desc|labels?|hints?|examples?|help|explanations?|remarks?|memo|footnotes?)$",_c):
		return None
	for _a in sorted(gd,key=len,reverse=True):
		if len(_a)>=2 and(_a in _c or _a.replace("_","")in _b):
			return gd[_a]
	return None
def contract_fields(contract,result):
	_b={}
	for _a in go(contract):
		t=gf(_a)
		p=bool(t and t in result)or bool(_a in result and result.get(_a)is not None)
		if _a not in result:
			result[_a]=result[t]if(t and t in result)else None
		_b[_a]={"mapped_to":t,"present":bool(p),"note":"" if p else("unrecognized contract field; kept verbatim in output_contract; primary results live in claims/nanopublications" if t is None else "expected result field missing")}
	return _b
gS=re.compile(r"(?<![\w.])[-−+]?\d+(?:[.,]\d+)*(?:[eE][-+]?\d+)?")
gU=re.compile(r"\bn\s*=\s*\d+",re.I)
gK=re.compile(r"\d+(?:\.\d+)?\s*(?:°\s*[CFK]|K)\b|\b(?:room|ambient)\s+temperature\b",re.I)
gT=re.compile(r"\bpH\s*(?:(?:exceeded|exceeds|above|below|over|under|was|reached|of) *)?(?:[=<>≥≤] *)?\s*\d",re.I)
gN=re.compile(r"\d+(?:\.\d+)?\s*(?:sec|min|hr|days?|weeks?|months?|years?|cycles?|h|d|s)\b|\b(?:two|three|four|five|six|seven|eight|nine|ten)\s+(?:cycles?|days?|hours?|weeks?|months?|years?)\b",re.I)
gH=re.compile(r"\d+(?:\.\d+)?\s*(?:mg/g|mg/L|g/L|mL/g|m2/g|wt%|%|mg|kg|µg|μg|ug|ng|mL|ml|mM|µM|μM|uM|nM|ppm|mol|L|g|M)\b",re.I)
gJ=re.compile(r"\b(under|in|at|during|after|before|upon|with|without|using|when|for|from)\s+((?:(?!\b(?:under|in|at|during|after|before|upon|with|without|using|when|for|from)\b)[^,;.]|[.](?=[0-9])){1,60})",re.I)
gX=re.compile(r"\b(?:compared\s+(?:with|to)|relative\s+to|versus|vs\.?)\s+([^,;.]{1,50})",re.I)
gZ=re.compile(r"在\s*([^，。；,;\s][^，。；,;]{1,40}?)\s*(?:(?:条件)?[下时中]|期间|过程中|之后|之前|后|前)")
def zh_qualifier_type(t):
	if "°" in t or "温度" in t:
		return "temperature"
	if re.search(r"pH",t,re.I):
		return "ph"
	if re.search(r"\d+(?:\.\d+)?\s*(?:min|h|小时|分钟|天|周|月|年|次|周期)",t)or "循环" in t:
		return "duration"
	return "condition"
gY=re.compile(r"\b(?:attributed\s+to|due\s+to|because\s+of|owing\s+to)\s+([^,;.]{1,60})",re.I)
gz={"this study","this work","addition","contrast","summary","general","particular","detail"}
gj={"and","but","which","that","who","was","were","is","are","has","have","had","shows","showed","remains","remained","may","might","although"}
def gi(tok):
	s=tok.replace(",","").replace("−","-").replace("+","").strip()
	try:
		return format(float(s),".12g")
	except ValueError:
		return s
def numbers_in(text):
	_a=[]
	for m in gS.finditer(text or ""):
		_b=m.group(0)
		if _b not in("-","+","−","."):
			_a.append(gi(_b))
	return _a
def relation_group(rel):
	for g,_a in RELATION_GROUPS.items():
		if rel in _a:
			return g
	return "descriptive"
gv=set("case_id status task output_contract paper paragraphs claims nanopublications evidence_index sources duplicate_groups uncertainties checks summary output_contract_fields ingestion run preserved ingestion_uncertainties source_label change_log questions answers confidence_summary identifiers".split())
gp=set(gE+("full_text text body abstract abstract_text files materials_files corpus_files attachments resources materials_dir corpus_dir input_dir paper source publication metadata article document task task_description instruction output_contract output_spec required_fields contract title authors year doi venue version url identifier case input data workorder questions question question_list question_set queries qa qa_pairs question_answers evaluation_questions").split())
def preserved_fields(raw):
	if not isinstance(raw,dict):
		return{}
	_a=gv|gp
	return{k:v for k,v in raw.items()if k not in _a}
def _uniq(seq):
	_a=[]
	for x in seq:
		if x not in _a:
			_a.append(x)
	return _a
def gx(phrase):
	_a=phrase.split(" ")
	for i,w in enumerate(_a):
		if i>0 and w.lower().strip(".,;:")in gj:
			return " ".join(_a[:i]).strip(" .,;:")
	return phrase
def gc(prep,phrase):
	p=prep.lower()
	if gU.search(phrase):
		return "sample_size"
	if gK.search(phrase):
		return "temperature"
	if gT.search(phrase):
		return "ph"
	if gN.search(phrase):
		return "duration"
	if gH.search(phrase):
		return "dose_or_concentration"
	if p in("under","in","at","when","after","before","during"):
		return "condition"
	return "context"
def extract_qualifiers(text,abs_start):
	_b,_d=[],set()
	for m in gJ.finditer(text):
		_c=re.sub(r"\s+(?:and|but|whereas|while|which|that|who)$","",m.group(2).strip(),flags=re.I)
		_c=gx(_c.rstrip(" .,;:"))
		_a=_c.lower()
		if len(_c)<2 or _a in gz or _a in _d:
			continue
		_d.add(_a)
		_b.append({"type":gc(m.group(1),_c),"text":_c,"char_start":abs_start+m.start(0),"char_end":abs_start+m.start(2)+len(_c)})
		if len(_b)>=4:
			break
	for _pm,_pt in((gX,"comparison"),(gY,"cause")):
		for m in _pm.finditer(text):
			if len(_b)>=4:
				break
			_raw=m.group(1)
			_c=_raw.strip(" ,;")
			_a=_c.lower()
			if len(_c)<2 or _a in _d:
				continue
			_off=_raw.find(_c)
			_st=abs_start+m.start(1)+(_off if _off>=0 else 0)
			_d.add(_a)
			_b.append({"type":_pt,"text":_c,"char_start":_st,"char_end":_st+len(_c)})
	for m in gZ.finditer(text):
		if len(_b)>=4:
			break
		_raw=m.group(1)
		_c=_raw.strip()
		_a=_c.lower()
		if len(_c)<2 or _a in _d:
			continue
		_off=_raw.find(_c)
		_st=abs_start+m.start(1)+(_off if _off>=0 else 0)
		_d.add(_a)
		_b.append({"type":zh_qualifier_type(_c),"text":_c,"char_start":_st,"char_end":_st+len(_c)})
	for m in gU.finditer(text):
		if len(_b)>=4:
			break
		_c=m.group(0).strip()
		if _c.lower()in _d:
			continue
		_d.add(_c.lower())
		_b.append({"type":"sample_size","text":_c,"char_start":abs_start+m.start(0),"char_end":abs_start+m.end(0)})
	_b.sort(key=lambda q:q["char_start"])
	return _b
gR=re.compile(r"\b(?:remains?\s+(?:uncertain|unclear|unknown)|is\s+not\s+(?:yet\s+)?(?:clear|known)|not\s+(?:yet\s+)?(?:reported|measured|determined|available|evaluated)|has\s+yet\s+to\s+be|further\s+(?:studies|work|research)\s+(?:are|is)\s+(?:needed|required))\b|(?:尚|仍)?未(?:见)?(?:报道|报告|测定|测量|确定|评估|检测|研究)|(?:尚|仍)?不清楚|不确定|有待(?:进一步)?(?:研究|验证|确认)",re.I)
def _tok(s):
	return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]",str(s or"").lower()))
def restatement_overlap(claim_text,snippet):
	a,b=_tok(claim_text),_tok(snippet)
	if not a or not b:
		return 0.0
	return round(len(a&b)/float(len(a)),4)
def check_claim(claim,para_text):
	ev,_e=claim["evidence"],claim["text"]
	sn=ev["snippet"]
	_b=claim.get("context_span")
	_ps=(_b or {}).get("subject")
	_ctx_ok=bool(claim.get("subject_inherited")and _ps and _e==compose_text(_ps,sn))
	_d=set(numbers_in((_b["snippet"]+" "+sn)if(claim.get("subject_inherited")and _b)else sn))
	_a=_uniq([n for n in numbers_in(_e)if n not in _d])
	_cur=isinstance(claim.get("curation"),dict)
	_ov=restatement_overlap(_e,sn)if _cur and not(_e==sn or _ctx_ok)else 1.0
	_restated=bool(_cur and not(_e==sn or _ctx_ok)and not _a and _ov>=0.5)
	_nv=(not(_e==sn or _ctx_ok))and not _restated
	_c=[(not sn,"EMPTY_EVIDENCE","error","empty snippet"),(para_text[ev["char_start"]:ev["char_end"]]!=sn,"EVIDENCE_NOT_AT_OFFSETS","error","snippet differs from text at offsets"),(_nv,"CLAIM_NOT_VERBATIM","warn","claim text not verbatim"),(_restated,"CLAIM_RESTATED","info","curated restatement supported by evidence (token overlap %.2f)"%_ov),(bool(_a),"NUMBER_UNSUPPORTED","warn","unsupported numbers: "+", ".join(_a)),(claim["relation"]=="states","RELATION_GENERIC","info","no relation cue; states"),(claim["evidence_type"]=="indirect","INFERENCE_INDIRECT","info","inference or hedge cue; indirect"),(bool(claim.get("subject_inherited")),"SUBJECT_INHERITED","info","subject inherited from previous clause"),(len(_e)>260,"OVERBROAD_CLAIM","info","claim exceeds 260 chars"),(len(sn)>320,"EVIDENCE_TOO_LONG","info","snippet exceeds 320 chars"),(bool(claim.get("hedges")),"HEDGE_PRESENT","info","hedges: "+", ".join(claim.get("hedges")or[])),(bool(gR.search(_e)),"REPORTED_GAP","info","text reports uncertainty or gap"),]
	return[{"code":c,"severity":s,"message":m}for hit,c,s,m in _c if hit]
def confidence_for(claim):
	sn,_j=claim["evidence"]["snippet"],claim["text"]
	_c=claim.get("context_span")
	_i=set(numbers_in((_c["snippet"]+" "+sn)if(claim.get("subject_inherited")and _c)else sn))
	_h=numbers_in(_j)
	_a=any(n not in _i for n in _h)
	_d,_g,_e=claim["evidence_type"]=="direct",claim["relation"]!="states",claim.get("hedges")or[]
	_b=["direct_evidence" if _d else "inference_marker"]
	_b.append("verbatim_evidence" if _j==sn else("composed_subject_inheritance" if claim.get("subject_inherited")else("restated_evidence" if claim.get("curation")else "non_verbatim_text")))
	_b.append("relation_mapped" if _g else "relation_generic")
	_b.append(("numeric_unsupported" if _a else "numeric_supported")if _h else "no_numeric_values")
	_b+=["hedge:"+h for h in _e]+(["qualifiers:%d"%len(claim["qualifiers"])]if claim.get("qualifiers")else[])
	_f="low" if(_a or(not _d and(not _g or _e)))else("high" if(_d and _g and not _e and len(_j)<=220)else "medium")
	if isinstance(claim.get("curation"),dict):
		_cu=claim["curation"]
		_b+=["agent_curated","curated_quote_"+str(_cu.get("matched")or"exact")]
		_lv=claim.get("_cur_level")
		if _lv in("high","medium","low")and not _a:
			_f=_lv
	return{"level":_f,"basis":_b}
