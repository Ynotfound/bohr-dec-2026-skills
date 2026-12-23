import csv,io,json,re,unicodedata as U
from difflib import SequenceMatcher as SM
_0='status';_1='source';_2='fields';_3='sources';_4='research_question';_5='query_text';_6='retracted';_7='duplicate_records_removed';_8='name';_9='returned_count';_00='records';_01='database';_02='member_raw_ids';_03='unknown';_04='title';_05='case_id';_06='summary';_07='merged_id';_08='retracted_records';_09='single_source_records';_0a='type';_0b='conflicts';_0c='confidence';_0d='status_detail';_0e='total_merged';_0f='query';_0g='uncertainty';_0h='error';_0i='missing';_0j='candidates';_0k='raw_id';_0l='score';_0m='source_priority';_0n='contract_check';_0o='decision';_0p='merge';_0q='anomalies';_0r='raw_count';_0s='skipped_count';_0t='total_skipped';_0u='0.55*relevance + 0.25*agreement + 0.20*completeness';_0v='doi';_0w='retraction_signal';_0x='total_raw_records';_0y='components';_0z='rank_score';_0A='reasons';_0B='arxiv_id';_0C='detail';_0D='failed';_0E='families';_0F='total_parsed';_0G='relevance';_0H='required_fields';_0I='limitations';_0J='year';_0K='attached_files';_0L='case_query_log';_0M='family';_0N='origin';_0O='partial';_0P='queries';_0Q='count';_0R='coverage';_0S='evidence';_0T='pmid';_0U='provenance';_0V='value';_0W='chosen_source';_0X='arxiv';_0Y='empty';_0Z='journal';_10='pmcid';_11='arbitration_pairs';_12='query_terms';_13='source_data';_14=r'[^a-z0-9]+';_15='failed_or_empty_sources_reported';_16='class';_17='input_scan';_18='method';_19='rank_components';_1a='resolution';_1b='semanticscholar';_1c='unmapped_fields';_1d='derived_template_not_executed';_1e='authors';_1f='change_records';_1g='note';_1h='present';_1i='result_summary';_1j='skipped';_1k='case_sections';_1l='field';_1m='given';_1n='systematic_missing_fields';_1o='completeness';_1p='display_name';_1q='field_states';_1r='gaps';_1s='parsed_count';_1t='pubmed';_1u='raw_records';_1v='case.output_contract';_1w='fuzzy_merged_records';_1x='metas';_1y='ok';_1z='rank';_1A='merged_contribution';_1B='agreement';_1C='chosen';_1D='completed';_1E='errors';_1F='europepmc';_1G='evidence.conflicts';_1H='parsed';_1I='review';_1J='total_raw';_1K='utf-8-sig';_1L='values';_1M='exclude_retracted';_1N='include_retracted';_1O='input unreadable';_1P='none';_1Q='primary_location';_1R='records_detected';_1S='search-federated';_1T='warnings';_1U='already_present';_1V='exact';_1W='fuzzy';_1X='index';_1Y='output_contract';_1Z='ratio';_20='raw_field_names';_21='sources_partial';_22='total';_23='max_scan_bytes';_24='max_scan_files';_25='message';_26='request';_27='sources_failed';_28='database_name';_29='deterministic';_2a='explicit_flag';_2b='mapped_fields';_2c='min_relevance';_2d='sources_empty';_2e='sources_total';_2f='checks';_2g='config';_2h='evidence_ref';_2i='expected_dbs';_2j='groups';_2k='high';_2l='input_failed';_2m='journal_info';_2n='meta';_2o='query_string';_2p='right_raw_id';_2q='journalinfo';_2r='left_raw_id';_2s='source_name';_2t='auto_merge';_2u='host_venue';_2v='iterations';_2w='merged_ids';_2x='query_plan';_2y='sources_ok';_2z='term_count'
from pathlib import Path
V='1.0.0'
CF='title authors year journal doi pmid pmcid arxiv_id abstract type volume issue pages language url keywords'.split()
QF='title authors year journal doi abstract type'.split()
_t=set('a an the of and or for in on with to from by as at is are was were be been being this that these those we our its it into via using use used study studies review systematic meta analysis between vs not no than also may can should about across within without over under more most less least new based'.split())
_C={_0m:'crossref pubmed europepmc openalex semanticscholar arxiv scopus wos ieee springer elsevier other'.split(),'dedupe':{_2t:0.86,_1I:0.62,'weights':{_04:0.62,_1e:0.20,_0J:0.13,'venue':0.05}},'ranking':{_0G:0.55,_1B:0.25,_1o:0.20,_2c:0.08,_1N:False},_23:500000,_24:24,'output_budget':120000}
_h=re.compile(r'^10\.\d{4,9}/\S+$');_u=re.compile(r'^[A-Z]\.?$|^[A-Z]{1,2}$')
_e=set('records record items item hits results result documents docs entries papers works articles data list rows response output'.split())
_i=set('sources databases dbs exports responses search_results results_by_database per_source by_source records_by_source payload body blocks runs queries batches imports snapshots'.split())
_f=_e|_i|{_25,'resultlist','root',''}
TK='title article_title paper_title document_title display_name'.split()
AU='authors author author_list authorships creators byline contributors authorstring author_string'.split()
YK='year pub_year pubyear publication_year published_year publication_date pubdate pub_date issued published date'.split()
JK='journal journaltitle fulljournalname venue container_title journal_title source_title publication_title journal_name'.split()
DK='doi doi_url'.split();PK='pmid pubmed_id medline_id pubmedid'.split();CK='pmcid pmc_id pmc'.split();AK='arxiv_id arxiv arxivid'.split()
_s='abstract abstract_text abstracttext summary description'.split();VK='volume vol journal_volume'.split();IK='issue number journal_issue no'.split()
_y='pages page page_range pagination pageinfo first_page fpage'.split();TY='type publication_type pubtype publicationtypes doc_type work_type genre document_type article_type'.split()
LK='language lang'.split();UK='url link landing_page html_url fulltext_url doi_link'.split();_z='keywords keyword subjects concepts mesh_terms topics'.split();RK='is_retracted retracted retraction is_retraction'.split()
_j=((_04,TK),(_1e,AU),(_0J,YK),(_0Z,JK+[_1Q,_2u,_2m,_2q,_0Z]),(_0v,DK),(_0T,PK),(_10,CK),(_0B,AK),('abstract',_s),(_0a,TY),('volume',VK),('issue',IK),('pages',_y),('language',LK),('url',UK),('keywords',_z))
_D={k for _,ks in _j for k in ks}|set('id uid record_id key source database db'.split())
_E={_1t,'crossref','openalex',_1F,'europe pmc','semantic scholar',_1b,_0X,'scopus','wos','web of science','ieee','doaj','core','scholar','google scholar','springer','elsevier','wiley',_03,'other'}
_k=('expected','answer','ground_truth','gold','rubric','whiteboard','example','contract','scoring','evaluation','reference','citation','cited','bibliograph')
_v=(_0h,'fail','rate','limit','timeout','denied','unauthor','forbidden','permission','quota','expired','unavailable','throttl','429','500','503')
_l=(('medline',_1t),('europe_pmc',_1F),('semantic',_1b),('web_of_science','wos'))
CN=('crossref',_1t,_1F,'openalex',_1b,_0X,'scopus','wos','ieee','doaj','springer','elsevier')
KN=set(CN);_c={'.json','.jsonl','.csv','.tsv'}
_m={'case.json','task.md','result.json','compare.json','verify.json','workbench-public.jsonl','authoring.jsonl'}
def dm(a,b):
 o=dict(a)
 if isinstance(b,dict):
  for k,v in b.items():o[k]=dm(o[k],v)if isinstance(v,dict)and isinstance(o.get(k),dict)else v
 return o
def load_config(p=None):
 c=_C
 if p:
  try:
   with open(p,encoding='utf-8')as f:c=dm(c,json.load(f))
  except Exception:pass
 return c
def clean_text(v):
 if v is None:return ''
 if isinstance(v,bool):return 'true' if v else 'false'
 if isinstance(v,(int,float)):return str(v)
 if isinstance(v,(list,tuple)):return '; '.join(x for x in map(clean_text,v)if x)
 if isinstance(v,dict):
  for k in(_0V,_8,_04,_1p,'text'):
   if k in v:return clean_text(v[k])
  return ''
 return v.replace('\u00a0',' ').replace('\u200b','').strip()if isinstance(v,str)else ''
def fix_mojibake(s):
 if s and any(m in s for m in('Ã','Â','â€','Ð','Ñ')):
  for e in('latin-1','cp1252'):
   try:
    f=s.encode(e).decode('utf-8')
    if f!=s:return f,True
   except Exception:pass
 return s,False
def nt(v):return re.sub(r'\s+',' ',U.normalize('NFKC',fix_mojibake(clean_text(v))[0])).strip()
def fold(s):
 s=U.normalize('NFKD',nt(s).lower().replace('&',' and '))
 return re.sub(r'\s+',' ',''.join(c if c.isalnum()else ' ' for c in s if not U.combining(c))).strip()
def tokenize(t):
 o=[]
 for w in fold(t).split():
  if any('\u4e00'<=c<='\u9fff' for c in w):
   q=''.join(c for c in w if '\u4e00'<=c<='\u9fff');o.extend([q]if len(q)==1 else[q[i:i+2]for i in range(len(q)-1)])
  elif len(w)>=2 and w not in _t:o.append(w)
 return o
def norm_doi(v):
 s=nt(v if not isinstance(v,dict)else v.get(_0V,''))
 s=re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*|doi\s+)','',s,flags=re.I).strip().rstrip('.,;').lower()if s else ''
 return s if s and _h.match(s)else ''
def norm_pmid(v):
 s=re.sub(r'^pmid:?\s*','',nt(v),flags=re.I)
 return s if re.fullmatch(r'\d{1,9}',s)else ''
def norm_pmcid(v):
 s=nt(v).upper().replace('PMCID:','').replace(' ','').strip()
 return s if re.fullmatch(r'PMC\d+',s)else ''
def norm_arxiv(v):return re.sub(r'v\d+$','',re.sub(r'^(arxiv:\s*|https?://arxiv\.org/abs/)','',nt(v).lower()).strip())
def parse_year(v):
 if v is None or v=='':return None,_0i
 if isinstance(v,bool):return None,_03
 if isinstance(v,(int,float)):
  y=int(v);return(y,_1y)if 1500<=y<=2100 else(y,_03)
 if isinstance(v,dict):
  for k in('date-parts','date_parts'):
   a=v.get(k)
   if isinstance(a,list)and a and isinstance(a[0],list)and a[0]:return parse_year(a[0][0])
  for k in(_0J,_0V,'date','published','issued','raw'):
   if k in v:return parse_year(v[k])
  return None,_03
 if isinstance(v,list):return parse_year(v[0])if v else(None,_0i)
 s=nt(v);m=re.search(r'(1[5-9]\d{2}|20\d{2}|21\d{2})',s)
 if m:return int(m.group(1)),_1y
 return None,(_03 if s else _0i)
def ma(n):
 n=nt(n)
 if not n:return None
 if n.count(',')==1:
  a,b=[x.strip()for x in n.split(',')]
  if a and b:return{_8:(b+' '+a).strip(),_0M:a,_1m:b}
 t=n.split()
 if len(t)==1:return{_8:n,_0M:t[0],_1m:''}
 if all(_u.match(x)for x in t[1:])and not _u.match(t[0]):return{_8:n,_0M:t[0],_1m:' '.join(t[1:])}
 return{_8:n,_0M:t[-1],_1m:' '.join(t[:-1])}
def parse_authors(v):
 o=[]
 if v is None:return o
 if isinstance(v,str):
  s=nt(v)
  if not s:return o
  if ';' in s:d=[x.strip()for x in s.split(';')if x.strip()]
  elif ',' in s:
   p=[x.strip()for x in s.split(',')if x.strip()]
   if len(p)==2 and len(p[0].split())==1 and p[1].split()and not _u.match(p[1].split()[0]):return[ma(p[1]+' '+p[0])]
   d=p
  else:d=[s]
  return[a for a in(ma(x)for x in d)if a]
 if isinstance(v,dict):v=[v]
 for b in v if isinstance(v,list)else[]:
  if isinstance(b,str):
   for z in b.split(';'):
    a=ma(z)
    if a:o.append(a)
  elif isinstance(b,dict):
   q=b.get('author')if isinstance(b.get('author'),dict)else b
   c=nt(q.get(_0M)or q.get('last_name')or q.get('surname')or q.get('familyName')or '')
   e=nt(q.get(_1m)or q.get('first_name')or q.get('given_name')or q.get('givenName')or '')
   f=next((nt(q[k])for k in(_1p,_8,'full_name','literal',_0V)if isinstance(q.get(k),str)and q[k].strip()),'')
   if c:o.append({_8:(e+' '+c).strip()if e else c,_0M:c,_1m:e})
   elif f:
    a=ma(f)
    if a:o.append(a)
 return o
def km(r):
 m={}
 for k,v in r.items():
  if isinstance(k,str):
   a=re.sub(_14,'_',k.lower()).strip('_')
   if a and a not in m:m[a]=v
 return m
def fv(m,ks):
 for k in ks:
  v=m.get(k)
  if v is not None and not(isinstance(v,str)and not v.strip())and not(isinstance(v,(list,dict))and not v):return v
 return None
def uw(v):
 if isinstance(v,list):
  for x in v:
   r=uw(x)
   if r:return r
  return ''
 if isinstance(v,dict):
  for k in(_1p,_8,_04,'journal_title',_0V,_1,_0Z):
   if k in v:
    r=uw(v[k])
    if r:return r
  return ''
 return nt(v)
def ej(m):
 for k in JK+[_1Q,_2u,_2m,_2q,_0Z,_1]:
  if k in m:
   r=uw(m[k])
   if r and not(k==_1 and r.lower()in _E):return r
 return ''
def et(m):
 for k in TK:
  if k in m:
   r=uw(m[k])
   if r:return r
 return ''
def _w(m):
 o={_0v:'',_0T:'',_10:'',_0X:''};l={_0v:_0v,_1t:_0T,_0T:_0T,'pmc':_10,_10:_10,_0X:_0X,_0B:_0X}
 n={_0v:norm_doi,_1t:norm_pmid,_0T:norm_pmid,'pmc':norm_pmcid,_10:norm_pmcid,_0X:norm_arxiv,_0B:norm_arxiv}
 def i(k,v):
  k=str(k or '').lower()
  if k in n and not o[l[k]]:
   x=n[k](v)
   if x:o[l[k]]=x
 for k in('ids','externalids','external_ids','articleids','article_ids','identifiers'):
  v=m.get(k)
  if isinstance(v,dict):
   for a,b in v.items():i(a,b)
  elif isinstance(v,list):
   for d in v:
    if isinstance(d,dict):i(d.get('idtype')or d.get(_0a)or d.get(_1)or d.get('scheme'),d.get(_0V)if d.get(_0V)is not None else d.get('id'))
 def j(ks,c):
  for k in ks:
   if k in m:
    x=c(m[k])
    if x:return x
  return ''
 e=j(DK,norm_doi)or o[_0v];h=j(PK,norm_pmid)or o[_0T];f=j(CK,norm_pmcid)or o[_10];g=j(AK,norm_arxiv)or o[_0X]
 if not g and e.startswith('10.48550/arxiv.'):g=norm_arxiv(e.split('arxiv.',1)[1])
 return e,h,f,g
def _x(m,a):
 for k in RK:
  v=m.get(k)
  if isinstance(v,bool):return v,'explicit_bool'
  if isinstance(v,str):
   s=v.strip().lower()
   if s in('true','yes','1','y',_6):return True,_2a
   if s in('false','no','0','n',_1P,'not_retracted'):return False,_2a
   if s:return True,'explicit_text'
 t=nt(fv(m,TY)or '').lower();l=(a or '').lower()
 return(True,'inferred_type_or_title')if('retract' in t or l.startswith((_6,'[retracted'))or 'retraction note' in l or 'retraction:' in l[:25])else(None,'absent')
def lr(d):
 if not isinstance(d,dict):return False
 m=km(d)
 return sum(fv(m,ks)is not None for ks in(TK,AU,DK,PK,JK,YK,_s))>=2
def normalize_record(raw,source,idx,sp):
 m=km(raw);b=et(m);q=parse_authors(fv(m,AU));e,j=parse_year(fv(m,YK));g,h,d,l=_w(m)
 r=fv(m,DK);s=_1y if g else((_03 if isinstance(r,dict)else 'invalid')if r is not None else _0i)
 c=fv(m,_z);n=[]
 if isinstance(c,list):n=[t for t in((uw(x)if isinstance(x,dict)else nt(x))for x in c)if t]
 elif c not in(None,''):n=[x.strip()for x in re.split(r'[;,]',nt(c))if x.strip()]
 o,u=_x(m,b);v=['mojibake_repaired']if any(fix_mojibake(clean_text(fv(m,k)))[1]for k in(TK,_s))else[]
 f=dict(zip(CF,[b,[a[_8]for a in q],e,ej(m),g,h,d,l,nt(fv(m,_s)),nt(fv(m,TY)),nt(fv(m,VK)),nt(fv(m,IK)),nt(fv(m,_y)),nt(fv(m,LK)),nt(fv(m,UK)),n]))
 p={x:(_0i if f[x]in(None,'',[])else _1y)for x in CF};p[_0J]=j;p[_0v]=s
 i={}
 for x,ks in _j:
  k=next((k for k in ks if k in m and m[k]not in(None,'',[],{})),None)
  if k:i[x]=k
 for x in CF:
  if x not in i and f[x]not in(None,'',[]):i[x]='nested'
 return{_0k:sp+'-R'+str(idx+1).zfill(3),_1:source,_1X:idx,_2:f,'states':p,_0E:[fold(a[_0M])for a in q if a.get(_0M)],_6:o,_0w:u,_0q:v,_20:i}
def normalize_raw(raw,source,idx,sp):
 if not isinstance(raw,dict):return None,'not_a_mapping'
 r=normalize_record(raw,source,idx,sp);f=r[_2]
 if not(f[_04]or f[_0v]or f[_0T]or f[_0B]or f[_10]):return None,'no_title_or_identifier'
 return r,None
def _A(s):return any(w in str(s or '').lower()for w in _v)
def _a(n):
 s=re.sub(_14,'_',str(n or '').strip().lower()).strip('_')
 if not s:return _03
 for k,v in _l:
  if k in s:return v
 for k in CN:
  if k in s:return k
 return s
def en(m,w=1):
 ks=(_01,_1,'db','provider',_1X,_2s,_28,'platform',_8)if w else(_01,'db','provider',_1X,_2s,_28,'platform')
 for k in ks:
  v=m.get(k)
  if isinstance(v,str)and 0<len(v.strip())<=60:
   c=_a(v)
   if c not in _f:return c
 return ''
def bm(m):
 o={}
 for k in(_0,'state','http_status','httpstatus'):
  v=m.get(k)
  if isinstance(v,(str,int))and str(v).strip():o[_0]=str(v).strip().lower();break
 for k in(_0h,_1E,'error_message','error_description','failure_reason'):
  v=m.get(k)
  if isinstance(v,list)and v:v=v[0]
  if isinstance(v,dict):v=v.get(_25)
  if isinstance(v,str)and v.strip():o[_0h]=v.strip()[:160];break
 v=m.get(_25)
 if _0h not in o and isinstance(v,str)and any(w in v.lower()for w in(_0h,'fail','timeout','rate limit','denied','unauthorized','forbidden','429')):o[_0h]=v.strip()[:160]
 v=next((m[k].strip()[:200]for k in(_0f,_2o,_5,'search_query','q',_12,'query_used')if isinstance(m.get(k),str)and m[k].strip()),'')
 if v:o[_0f]=v
 if m.get(_26)is not None:
  r=m[_26];o[_26]=r[:160]if isinstance(r,str)else json.dumps(r,ensure_ascii=False,default=str)[:160]
 v=next((m[k]for k in(_22,'total_count',_0Q,'hit_count','num_found','totalresults')if isinstance(m.get(k),int)),None)
 if v is not None:o['reported_total']=v
 return o
def ll(v):
 if not isinstance(v,list)or not v:return False
 a=[x for x in v if isinstance(x,dict)]
 if not a:return False
 pr=a[:20];h=sum(lr(x)for x in pr);return h>=1 and h>=.4*len(pr)
def mk(n,m,r,p):return{_8:_a(n)if n else _03,_2n:m or{},_00:r,'path':p}
def _B(a,n,c,d,h,i):
 e=n if(n and n not in _f)else(h if h and h not in _f else '')
 if not e:
  f={};b=0
  for x in a:
   g=en(km(x),0)
   if g:b+=1
   f.setdefault(g,[]).append(x)
  if b>=max(1,int(.5*len(a))):
   for g,j in f.items():i.append(mk(g or _03,c,j,d))
   return
  e=_03
 i.append(mk(e,c,a,d))
def _d(a,h,c,j,d=0):
 if d>14:return
 if isinstance(a,list):
  if a and ll(a):_B([x for x in a if isinstance(x,dict)],h,{},c,'',j);return
  for i,x in enumerate(a):
   if isinstance(x,(dict,list)):_d(x,h,c+[str(i)],j,d+1)
  return
 if not isinstance(a,dict):return
 m=km(a);b=en(m)or h;g=bm(m)
 for key,e in a.items():
  f=re.sub(_14,'_',str(key).lower()).strip('_')if isinstance(key,str)else ''
  if f and any(p in f for p in _k):continue
  l=b if b not in _f else(f if f and f not in _f else b)
  if isinstance(e,list):
   if e and ll(e):_B([x for x in e if isinstance(x,dict)],b,g,c+[f],f,j);continue
   if not e:
    if f in _e and b and b not in _f:j.append(mk(b,g,[],c+[f]))
    continue
   _d(e,l,c+[f],j,d+1);continue
  if isinstance(e,dict):_d(e,l,c+[f],j,d+1)
def cg(d):
 c={}
 for g in d:
  a=g.get(_8)or _03
  if a in _f:a=_03
  b=c.get(a)
  if b is None:b={_8:a,_1x:[],_00:[],'paths':[]};c[a]=b
  b[_1x].append(g.get(_2n)or{});b[_00].extend(g.get(_00)or[]);b['paths'].append('/'.join(str(x)for x in(g.get('path')or[])))
 return[c[k]for k in sorted(c)]
def ss(b):
 e=b.get(_1x)or[]
 a=[str(m[_0h])for m in e if m.get(_0h)];c=[str(m[_0])for m in e if m.get(_0)]
 n=len(b.get(_00)or[]);d=any(_A(x)for x in c+a)
 if n:return(_0O if d else _1y),(a[0]if a else 'status: '+','.join(c))if d else '',c,a
 if d:return _0D,a[0]if a else('status: '+','.join(c)if c else _0D),c,a
 return _0Y,'',c,a
def _b(i,o,b=None):
 q=[];l=[]
 if not i.is_dir():return q,l
 try:d=Path(b).resolve()if b else None
 except Exception:d=None
 f=[]
 for p in sorted(i.rglob('*')):
  try:
   m=p.relative_to(i)
   if not p.is_file()or len(m.parts)>3 or any(x.startswith('.')for x in m.parts):continue
   if p.name.lower()in _m or 'output' in[x.lower()for x in m.parts]or p.suffix.lower()not in _c:continue
   if d is not None and p.resolve()==d:continue
   if p.stat().st_size>o.get(_23,2000000):continue
  except Exception:continue
  f.append(p)
  if len(f)>=o.get(_24,40):break
 for p in f:
  e={'file':p.relative_to(i).as_posix(),_0a:p.suffix.lower()[1:],_1H:False,_1R:0,_2j:[],_1g:''}
  try:
   t=p.read_text(encoding=_1K,errors='replace');n=p.suffix.lower();a=None
   if n=='.json':a=json.loads(t)
   elif n=='.jsonl':
    a=[]
    for s in t.splitlines():
     s=s.strip()
     if s:
      try:a.append(json.loads(s))
      except Exception:a.append({'__unparsed_line__':s[:120]})
   else:
    j=list(csv.reader(io.StringIO(t),delimiter='\t' if n=='.tsv' else ','))
    if j:
     u=[re.sub(_14,'_',h.lower()).strip('_')for h in j[0]]
     if sum(h in _D for h in u)>=2:a=[dict(zip(j[0],r))for r in j[1:]if any(c.strip()for c in r)]
     else:e[_1g]='csv header lacks aliases'
   e[_1H]=a is not None
   if isinstance(a,(dict,list)):
    v=len(q);_d(a,_a(p.stem),[e['file']],q)
    for g in q[v:]:
     e[_1R]+=len(g.get(_00)or[])
     if g.get(_8)not in e[_2j]and len(e[_2j])<8:e[_2j].append(g.get(_8))
  except Exception as ex:e[_1g]=type(ex).__name__
  l.append(e)
 return q,l
def _n(c,a=None):
 if isinstance(c,dict):
  for s in(c,c.get('case')if isinstance(c.get('case'),dict)else{},c.get(_2n)if isinstance(c.get(_2n),dict)else{}):
   for k in(_05,'caseId','id'):
    if isinstance(s.get(k),(str,int))and str(s[k]).strip():return str(s[k]).strip()
 return Path(a).stem if a is not None else _03
def load_case(path):
 p=Path(path)
 if not p.is_file():raise FileNotFoundError('case file not found')
 b=p.read_text(encoding=_1K,errors='replace')
 if not b.strip():raise ValueError('empty case file')
 try:return json.loads(b)
 except Exception as e:
  try:
   a=[json.loads(x)for x in b.splitlines()if x.strip()]
   if a and all(isinstance(r,dict)for r in a):return{_05:p.stem,_00:a,_1g:'case parsed as jsonl'}
  except Exception:pass
  raise ValueError('invalid case json: '+type(e).__name__)
def _F(c):
 if not isinstance(c,dict):return[]
 a=[]
 for k in('expected_databases','required_databases','databases',_3,'expected_sources'):
  v=c.get(k)
  if isinstance(v,str):v=[v]
  elif isinstance(v,dict):v=list(v)
  elif not isinstance(v,list):continue
  for x in v:
   if isinstance(x,dict):x=x.get(_8)or x.get(_01)or x.get(_1)or ''
   s=_a(x)if isinstance(x,str)and x.strip()else ''
   if s and s not in _f and s not in a:a.append(s)
 return a
def _o(a,b):
 o=[]
 if isinstance(a,dict):
  for key in(_0P,'query_log',_2v,'iteration_log',_2x,'search_log','query_history','query_workflow','steps'):
   v=a.get(key)
   if isinstance(v,list):
    for x in v:
     if isinstance(x,dict):
      q=x.get(_5)or x.get(_0f)or x.get(_2o)or x.get('q')or x.get('text')
      g=x.get(_01)or x.get(_1)or x.get('db')or ''
      e=x.get(_9)if isinstance(x.get(_9),int)else(x.get(_0Q)if isinstance(x.get(_0Q),int)else None)
      if isinstance(q,str)and q.strip():o.append({_0N:_0L,_01:_a(g)if g else '',_5:q.strip()[:200],_0:str(x.get(_0)or '')[:80],_9:e})
   elif isinstance(v,dict):
    for h,c in v.items():
     if isinstance(c,str)and c.strip():o.append({_0N:_0L,_01:_a(h),_5:c.strip()[:200],_0:'',_9:None})
     elif isinstance(c,list):
      for x in c:
       if isinstance(x,dict):
        q=x.get(_5)or x.get(_0f)or x.get('q')or x.get('text');e=x.get(_9)if isinstance(x.get(_9),int)else None
        if isinstance(q,str)and q.strip():o.append({_0N:'derived' if False else _0L,_01:_a(h),_5:q.strip()[:200],_0:str(x.get(_0)or '')[:80],_9:e})
 for d in b:
  for f in d['block'].get(_1x)or[]:
   if isinstance(f.get(_0f),str)and f[_0f].strip():o.append({_0N:'source_block',_01:d[_8],_5:f[_0f].strip()[:200],_0:d[_0],_9:d[_0r]})
 return o
def _p(c,a=None,d=None,l=True):
 e=load_config(None)
 if isinstance(d,str):e=dm(e,load_config(d))
 elif isinstance(d,dict):e=dm(e,d)
 if isinstance(c,dict)and isinstance(c.get(_2g),dict):e=dm(e,c[_2g])
 p={str(k):{_0a:type(v).__name__,'size':len(v)if isinstance(v,(list,dict,str))else None}for k,v in c.items()}if isinstance(c,dict)else{}
 q=[];j=[]
 if c is not None:_d(c,'',[],q)
 if l and a:
  try:
   g,m=_b(Path(a).resolve().parent,e,a);q+=g;j+=m
  except Exception:pass
 n=[];h=[];f=[];x=0
 for y,b in enumerate(cg(q)):
  A,B,C,z=ss(b);o='S'+str(y+1);s=[];t=[];u=b.get(_00)or[]
  for i,D in enumerate(u):
   r,w=normalize_raw(D,b[_8],i,o)
   if r is None:t.append({_1:b[_8],_1X:i,_0k:o+'-R'+('%03d'%(i+1)),'reason':w})
   else:r['source_index']=y;s.append(r)
  n+=s;x+=len(u);f+=t
  h.append({_8:b[_8],'block':b,_0:A,_0h:B,_1H:s,_1j:t,_0r:len(u)})
 return{'cfg':e,_05:_n(c,a),'sections':p,'materials':j,_13:h,_1u:n,_1j:f,_1J:x,_2i:_F(c)}
def tk(t):return re.sub(r'^(retracted|retraction note|erratum|corrigendum|withdrawn)\s+','',fold(t))
def pr(s,b):
 a=[_a(x)for x in b.get(_0m,[])];s=_a(s)
 return a.index(s)if s in a else len(a)
def pair_score(a,b,cfg):
 d=cfg['dedupe'];o=a[_2];p=b[_2];t=''
 for i in(_0v,_0T,_0B):
  x=o.get(i);y=p.get(i)
  if x and y:
   if x==y:return{_0l:1.0,_16:_1V,_0A:[i+'_exact'],_0y:{'identifier':1.0,'identifier_field':i}}
   if i==_0v:return{_0l:0.0,_16:'distinct',_0A:['doi_conflict'],_0y:{'doi_a':x,'doi_b':y}}
   t=i+'_conflict'
 u=tk(o.get(_04)or '');v=tk(p.get(_04)or '')
 if not u or not v:return{_0l:0.0,_16:_1P,_0A:['missing_title'],_0y:{}}
 j=SM(None,u,v).ratio();C=set(u.split());D=set(v.split());E=C|D;l=len(C&D)/len(E)if E else 0.0;z=0.6*j+0.4*l
 c={_04:round(z,4),'title_ratio':round(j,4),'title_jaccard':round(l,4)}
 q=set(a[_0E]);r=set(b[_0E]);f=None
 if q and r:
  F=q|r;f=len(q&r)/len(F)if F else 0.0;c[_1e]=round(f,4)
 G=o.get(_0J);H=p.get(_0J);A=None;h=None
 if G and H:h=abs(G-H);A=1.0 if h==0 else(0.5 if h==1 else 0.0);c[_0J]=A;c['year_delta']=h
 I=fold(o.get(_0Z)or '');J=fold(p.get(_0Z)or '');B=None
 if I and J:B=SM(None,I,J).ratio();c['venue']=round(B,4)
 w=d.get('weights',{});m=g=0.0
 for L,s in((_04,z),(_1e,f),(_0J,A),('venue',B)):
  if s is not None:
   K=float(w.get(L,0.0));m+=K*s;g+=K
 e=m/g if g else 0.0;n=['title_fuzzy']
 if z<.5:e=min(e,.35);n.append('title_below_gate')
 if h is not None and h>2:e=min(e,.35);n.append('year_gap_gate')
 if q and r and f is not None and f<.2:e=min(e,.55);n.append('author_disjoint_gate')
 if t:e=min(e,.5);n.append(t)
 e=round(e,4);M='auto' if e>=float(d[_2t])else(_1I if e>=float(d[_1I])else _1P)
 return{_0l:e,_16:M,_0A:n,_0y:c}
def _g(d,q):
 n=len(d)
 if n<=140:return[(i,j)for i in range(n)for j in range(i+1,n)]
 m={}
 for i,r in enumerate(d):
  f=r[_2];ks=[]
  for g in(_0v,_0T,_0B):
   if f.get(g):ks.append(g+':'+str(f[g]))
  l=r[_0E][0]if r[_0E]else '';o=f.get(_0J)or ''
  if l and o:ks.append('ay:'+l+':'+str(o))
  p=tokenize(f.get(_04)or '')
  if len(p)>=3:ks.append('t:'+' '.join(p[:3]))
  for k in ks:m.setdefault(k,[]).append(i)
 e=set();h=[]
 for c in m.values():
  c=c[:400]
  for a in range(len(c)):
   for b in range(a+1,len(c)):
    i,j=c[a],c[b]
    if i==j:continue
    x=(min(i,j),max(i,j))
    if x not in e:e.add(x);h.append(x)
 h.sort();return h
def cluster_records(records,cfg):
 o=list(range(len(records)))
 def f(x):
  while o[x]!=x:o[x]=o[o[x]];x=o[x]
  return x
 def l(a,b):
  c,d=f(a),f(b)
  if c!=d:o[max(c,d)]=min(c,d)
 h={}
 for i,j in _g(records,cfg):
  e=pair_score(records[i],records[j],cfg);h[(i,j)]=e
  if e[_16]in(_1V,'auto'):l(i,j)
 n={}
 for i in range(len(records)):n.setdefault(f(i),[]).append(i)
 m=sorted([sorted(v)for v in n.values()],key=lambda x:min(x));g=[]
 for(i,j),e in sorted(h.items()):
  if e[_16]==_1I and f(i)!=f(j):
   g.append({_2r:records[i][_0k],'left_source':records[i][_1],'left_title':records[i][_2][_04][:200],_2p:records[j][_0k],'right_source':records[j][_1],'right_title':records[j][_2][_04][:200],_0l:e[_0l],_0y:e[_0y],_0A:e[_0A],'suggested_action':'human review; not auto-merged'})
 return m,h,g
def _q(e,l,f):
 if len(e)==1:return 'single'
 for h in(_0v,_0T,_0B):
  d=[f[i][_2].get(h)for i in e]
  if all(d)and len(set(d))==1:return _1V
 c=1.0;g=False
 for a in range(len(e)):
  for b in range(a+1,len(e)):
   i,j=e[a],e[b];r=l.get((min(i,j),max(i,j)))
   if r:
    if r[_16]==_1V:g=True
    c=min(c,r[_0l])
 return _2k if(g or c>=.95)else _1W
def _G(c,p):
 q=sorted(c,key=lambda r:(pr(r[_1],p),r[_0k]))
 g={};h={};y={};s=[]
 for f in CF:
  i=[];t=[]
  for r in q:
   u=r['states'].get(f,_0i);v=r[_2].get(f)
   if u==_1y and v not in(None,'',[]):i.append((pr(r[_1],p),-len(str(v)),r[_0k],r))
   elif u in('invalid',_03):t.append(u)
  if not i:g[f]=None;h[f]=t[0]if t else _0i;continue
  i.sort(key=lambda x:(x[0],x[1],x[2]));C,_,l,b=i[0];z=b[_2][f];g[f]=z;h[f]=_1y
  w=sorted({r[_1]for A,_,m,r in i[1:]})
  y[f]={_1:b[_1],_0k:l,'raw_field':b.get(_20,{}).get(f)or 'nested'}
  if w:y[f]['also_sources']=w
  d=[]
  for A,_,m,r in i:
   j=r[_2][f];key=tuple(sorted(set(r[_0E])))if(f==_1e and r.get(_0E))else(tuple(sorted(fold(x)for x in j))if isinstance(j,list)else fold(str(j)))
   if key not in[x[0]for x in d]:d.append((key,r))
  if len(d)>1:
   s.append({_1l:f,_1C:z,_0W:b[_1],_1L:[{_1:r[_1],_0V:r[_2][f]}for A,_,m,r in i],_1a:'priority_order'})
 e=[(r[_6],r)for r in q if r[_6]is not None]
 B=True if any(v is True for v,_ in e)else(False if e else None)
 n=sorted({r[_1]for v,r in e if v is True});o=('any_source_retracted:'+','.join(n))if n else None
 if len({v for v,_ in e})>1:
  s.append({_1l:_6,_1C:B,_0W:'',_1L:[{_1:r[_1],_0V:v}for v,r in e],_1a:'safety_any_true'})
 return{_2:g,_1q:h,_0U:y,_0b:s,_6:B,_0w:o,_3:sorted({r[_1]for r in q}),_02:[r[_0k]for r in c],_0q:sorted({a for r in c for a in r.get(_0q,[])})}
def bq(b):
 if not isinstance(b,dict):return '',[]
 c=[]
 for ks in((_4,'question',_0f,'topic','objective','task_description','goal','task'),(_04,)):
  for k in ks:
   v=b.get(k)
   if isinstance(v,str)and v.strip():c.append(v.strip())
   elif isinstance(v,list)and v and all(isinstance(x,str)for x in v):c.extend(x.strip()for x in v if x.strip())
  if c:break
 d=b.get('research')
 if isinstance(d,dict):
  for k in('question',_0f,'objective','topic'):
   v=d.get(k)
   if isinstance(v,str)and v.strip():c.append(v.strip())
 e=' '.join(c).strip();a=[]
 for t in tokenize(e):
  if t not in a:a.append(t)
 return e,a
def rl(f,a):
 if not a:return None
 d=set(tokenize(f.get(_04)or ''));e=set(tokenize(' '.join(f.get('keywords')or[])));g=set(tokenize(f.get('abstract')or ''))
 b=[];c=0
 for t in a:
  w=3 if t in d else(2 if t in e else(1 if t in g else 0))
  if w:b.append(t)
  c+=w
 return{_0l:round(min(1,c/(3*len(a))),4),'matched_terms':b[:15],'matched_count':len(b),_12:len(a)}
def _H(f):return round(sum(f.get(x)not in(None,'',[])for x in QF)/7,4)
def run_case(case,case_path=None,config=None,scan=True):
 p=_p(case,case_path,config,scan);y=p['cfg'];u=p[_1u]
 cl,ps,h=cluster_records(u,y);I=[]
 for ms in cl:
  m=_G([u[i]for i in ms],y);m[_0c]=_q(ms,ps,u);I.append(m)
 H,b=bq(case);R='case_research_question' if b else _1P
 if not b and isinstance(case,dict):
  for key in(_0P,'query_log',_2v,_2x):
   for x in(case.get(key)if isinstance(case.get(key),list)else[]):
    if isinstance(x,dict):
     sq=str(x.get(_5)or x.get(_0f)or x.get('q')or '').strip()
     if sq:
      H,b=bq({_0f:sq})
      if b:R=_0L
   if b:break
 if not b:
  for z in p[_13]:
   fq=next((x[_0f].strip()for x in z['block'].get(_1x)or[]if isinstance(x.get(_0f),str)and x[_0f].strip()),'')
   if fq:
    H,b=bq({_0f:fq})
    if b:R='source_block_query';break
 mx=max([len(m[_3])for m in I],default=1)or 1
 J=y.get('ranking',{});rw=float(J.get(_0G,.55));aw=float(J.get(_1B,.25));cw=float(J.get(_1o,.20));mr=float(J.get(_2c,.08))
 v=[]
 for m in I:
  f=m[_2];j=rl(f,b);S=len(m[_3])/mx;T=_H(f)
  sc=(rw*j[_0l]+aw*S+cw*T)if j else(.45*S+.35*T+.20*bool(f.get(_0v)))
  fm=_0u if j else '0.45*agreement+0.35*completeness+0.20*has_doi'
  fl=([_6]if m[_6]else[])+m[_0q]+(['has_conflicts']if m[_0b]else[])+(['single_source']if len(m[_3])==1 else[])+(['fuzzy_merge']if m[_0c]==_1W else(['fuzzy_merge_high']if m[_0c]==_2k else[]))
  B='include'
  if m[_6]and not J.get(_1N,False):B=_1M;sc*=.4
  elif j and j[_0l]<mr:B='exclude_low_relevance'
  m.update({_0G:j,_0z:round(sc,4),_19:{_0G:j[_0l]if j else None,_1B:round(S,4),_1o:T,'sources_count':len(m[_3]),'max_sources':mx,'formula':fm},'flags':fl,_0o:B});v.append(m)
 v.sort(key=lambda m:(m[_0o]==_1M,-m[_0z],fold(m[_2].get(_04)or ''),str(m[_2].get(_0v)or ''),tuple(m[_02])))
 d=[];by={r[_0k]:r for r in u}
 for i,m in enumerate(v):
  f=m[_2];W='M%03d'%(i+1)
  d.append(_rec_out(m,W,i+1,by))
 D=[{_07:r[_07],_1z:r[_1z],_0o:r[_0o],_04:r[_2].get(_04),_0J:r[_2].get(_0J),_0v:r[_2].get(_0v),_0z:r[_0z],_0c:r[_0p][_0c],_3:r[_0p][_3]}for r in d]
 n=len(d);E={}
 for m in I:
  for s in m[_3]:E[s]=E.get(s,0)+1
 e=[{_8:z[_8],_0:z[_0],_0h:z[_0h]or None,_0r:z[_0r],_1s:len(z[_1H]),_0s:len(z[_1j]),_1A:E.get(z[_8],0)}for z in p[_13]]
 A={x:{_1h:c,_0i:n-c,_22:n}for x in CF for c in[sum(m[_2].get(x)not in(None,'',[])for m in I)]}
 w=[x for x in QF if n and not A[x][_1h]];l=[r[_07]for r in d if len(r[_0p][_3])==1];K=len(u)-n
 X={_0e:n,_7:K,'field_fill':A,_1n:w,_09:len(l),'single_source_merged_ids':l,'multi_source_records':n-len(l),'source_contributions':{s[_8]:s[_1A]for s in e}}
 P=_o(case,p[_13]);qt=len(P);P=P[:60];L={q[_01]for q in P if q.get(_5)and q.get(_01)}
 for s in e:
  if s[_8]not in L and(H or b):P.append({_0N:_1d,_01:s[_8],_5:(H[:300]if H else ' '.join(b[:8])),_0:'not_executed_offline',_9:s[_0r]or None})
 g=[]
 for s in e:
  Y=s[_0];Z=s[_8];er=s[_0h]
  if Y in(_0D,_0O,_0Y,'not_available'):g.append({_0a:'source_'+Y,_1:Z,_0C:er or('zero records provided' if Y==_0Y else 'no records or failure status')})
  if s[_0s]:g.append({_0a:'records_skipped',_1:Z,_0Q:s[_0s],'items':[x for x in p[_1j]if x[_1]==Z][:5]})
 for db in p[_2i]:
  if db not in{s[_8]for s in e}:g.append({_0a:'source_not_provided',_1:db,_0C:'expected database has no data block'})
 if w:g.append({_0a:_1n,_2:w,_0C:'absent from every merged record'})
 for x in QF:
  if n and 0<A[x][_1h]<n and A[x][_1h]<.5*n:g.append({_0a:'low_field_coverage',_1l:x,_1h:A[x][_1h],_22:n})
 if l:g.append({_0a:_09,_0Q:len(l),_2w:l})
 if h:g.append({_0a:'arbitration_pending',_0Q:len(h),'pairs':[{'left':a[_2r],'right':a[_2p],_0l:a[_0l]}for a in h[:24]]})
 for q in P:
  if q[_0N]!=_1d and _A(q.get(_0)or ''):g.append({_0a:'query_failed',_01:q.get(_01),_5:q.get(_5),_0:q.get(_0)})
 Q=[{_07:r[_07],_1l:c[_1l],_0W:c.get(_0W),_1C:c.get(_1C),'n_values':len(c.get(_1L)or[]),_1a:c.get(_1a)}for r in d for c in r[_0b]]
 o=[]
 if qt>60:o.append({_0a:'queries_truncated',_0Q:qt,'kept':60})
 if h:o.append({_0a:'possible_duplicates_unmerged',_0Q:len(h),_2h:'evidence.arbitration_queue'})
 if Q:o.append({_0a:'field_conflicts_resolved_by_priority',_0Q:len(Q),_2h:_1G})
 for ty,M in((_1w,lambda r:r[_0p][_0c]in(_2k,_1W)),(_08,lambda r:r[_0p][_6]),('encoding_anomalies_repaired',lambda r:r[_0p][_0q])):
  N=[r[_07]for r in d if M(r)]
  if N:o.append({_0a:ty,_2w:N})
 mc={x:A[x][_0i]for x in QF if A[x][_0i]}
 if mc:o.append({_0a:'missing_metadata','merged_records_missing':mc,_22:n})
 o.append({_0a:'offline_exports_only',_0C:'only provided records; no remote API call'})
 if b:o.append({_0a:'relevance_heuristic',_0C:'token overlap heuristic',_12:len(b)})
 nf=sum(s[_0]==_0D for s in e);F=sum(s[_0]==_0O for s in e);ne=sum(s[_0]==_0Y for s in e);G=len(p[_1j])
 sr=[x for x in([str(nf)+' source(s) failed']if nf else[])+([str(F)+' source(s) partial']if F else[])+([str(G)+' record(s) skipped']if G else[])+([str(len(h))+' pair(s) await arbitration']if h else[])]
 t=_0Y if n==0 else(_0O if sr else _1D)
 lim=['offline; no live query','Relevance and fuzzy dedupe are heuristics.','conflicts follow source priority','unmapped fields flagged, never fabricated']
 O=sum(r[_0o]=='include' for r in d)
 sm={_0x:p[_1J],_0F:len(u),_0t:G,_0e:n,_7:K,_2e:len(e),_2y:sum(s[_0]==_1y for s in e),_21:F,_2d:ne,_27:nf,_0b:len(Q),_11:len(h),_08:sum(r[_0p][_6]is True for r in d),_1w:sum(r[_0p][_0c]in(_2k,_1W)for r in d),_09:len(l),'included_candidates':O,'excluded_candidates':n-O,_12:len(b),'reconciliation':'raw=parsed+skipped; parsed=merged+duplicate_removed'}
 ev={'arbitration_queue':h[:24],'arbitration_queue_total':len(h),_0b:Q,'pair_scores_evaluated':len(ps)}
 md={_1D:'all sources parsed; no gaps',_0O:'usable result; input has gaps or arbitration pending',_0Y:'no usable records; see gaps',_0D:_1O}
 res={_05:p[_05],_0:t,_0d:{'meaning':md.get(t,''),_0A:sr},_06:sm,_4:{_5:H[:600],'terms':b[:40],_2z:len(b),_0N:R},_0P:P,_3:e,_0R:X,_00:d,_0j:D,_0S:ev,_1r:g,_0g:o,_0I:lim,_08:[r[_07]for r in d if r[_0p][_6]],_17:{_1k:dict(list(p['sections'].items())[:24]),_0K:p['materials']},_18:{'skill':_1S,'version':V,_29:True,'offline':True,_0m:[_a(x)for x in y.get(_0m,[])],'relevance_formula':'title=3 keywords=2 abstract=1 / (3*terms)','ranking_formula':_0u},_0n:{},_1f:[{'step':'pipeline',_0:'done',_0C:'deterministic offline run'}]}
 return _fit(ac(res,_r(case)),y.get('output_budget',OUT_BUDGET_DEFAULT))
def _r(b):
 if not isinstance(b,dict):return[]
 c=b.get(_1Y)if b.get(_1Y)is not None else b.get('output_schema')
 if c is None:return[]
 a=c if isinstance(c,list)else next((c[k]for k in(_0H,_2,'required','keys','top_level_fields','output_fields')if isinstance(c.get(k),(list,dict))),None)if isinstance(c,dict)else None
 if isinstance(a,dict):a=list(a)
 if not a and isinstance(c,dict):a=list(c)
 r=[]
 for x in a or[]:
  s=x.strip()if isinstance(x,str)else next((x[k].strip()for k in(_8,_1l,'key','id')if isinstance(x.get(k),str)and x[k].strip()),'')if isinstance(x,dict)else ''
  if s and s not in r:r.append(s)
 return r
def ac(r,a):
 b=[];c=[];d=[]
 for f in a:
  if f in r:b.append(f);continue
  l=f.lower();v=None;s=''
  if 'case' in l:v=r.get(_05);s=_05
  elif l in(_0,'state'):v=r.get(_0);s=_0
  elif any(w in l for w in(_0,'state','progress')):v=r.get(_0d);s=_0d
  elif any(w in l for w in('uncertain','risk','limit','gap','miss','issue')):v={_1r:r.get(_1r),_0g:r.get(_0g),_0I:r.get(_0I)};s='gaps+uncertainty+limitations'
  elif 'conflict' in l:v=r.get(_0S,{}).get(_0b);s=_1G
  elif any(w in l for w in('evid','trace',_0U,'audit','track')):v=r.get(_0S);s=_0S
  elif any(w in l for w in('quer','strategy','plan','search')):v={_4:r.get(_4),_0P:r.get(_0P)};s='research_question+queries'
  elif any(w in l for w in(_0R,_1,_01,'db_')):v={_3:r.get(_3),_0R:r.get(_0R)};s='sources+coverage'
  elif any(w in l for w in(_1z,'order','sort','screen','select','candidate')):v=r.get(_0j);s=_0j
  elif any(w in l for w in('record','paper','literature','result','item','document','doc','merged','corpus','article','work')):v=r.get(_00);s=_00
  elif any(w in l for w in(_18,_2g,'setting')):v=r.get(_18);s=_18
  elif any(w in l for w in(_06,'stat',_0Q,'metric','overview')):v=r.get(_06);s=_06
  elif any(w in l for w in('term','keyword')):v=r.get(_4);s=_4
  elif any(w in l for w in(_1g,'comment','explain')):v=r.get(_0d);s=_0d
  if v is not None:r[f]=v;c.append({'contract_field':f,'source_key':s})
  else:r[f]={_0:'not_directly_mapped',_1g:'see records/candidates/evidence/sources/gaps/uncertainty'};d.append(f)
 r[_0n]={_1:_1v,_0H:a,_1U:b,_2b:c,_1c:d,_1g:'unknown fields flagged, not fabricated'}
 return r
def failed_result(cp,err):
 b=Path(cp).stem if cp else _03;a=type(err).__name__+': '+str(err)[:200]
 c={k:0 for k in(_0x,_0F,_0t,_0e,_7,_2e,_2y,_21,_2d,_27)}
 return{_05:b,_0:_0D,_0d:{'meaning':_1O,_0A:[a]},_06:c,_4:{_5:'','terms':[],_2z:0,_0N:_1P},_0P:[],_3:[],_0R:{},_00:[],_0j:[],_0S:{},_1r:[{_0a:_2l,_0C:a}],_0g:[{_0a:_2l,_0C:a}],_0I:['case unreadable'],_08:[],_17:{_1k:{},_0K:[]},_18:{'skill':_1S,'version':V,_29:True,'offline':True},_0n:{_1:_1v,_0H:[],_1U:[_05,_0],_2b:[],_1c:[]},_1f:[{'step':'input_load',_0:_0D,_0C:a}]}
def compare_naive(case,case_path=None,config=None):
 p=_p(case,case_path,config,True);a=run_case(case,case_path,config,True)
 d=p[_1u];b=set();e=0
 for r in d:
  k=r[_2].get(_0v)or tk(r[_2].get(_04)or '')or r[_0k]
  if k not in b:b.add(k);e+=1
 c=len(d);g=a[_06][_0e];f=sum(s[_0]in(_0D,_0O,_0Y)for s in a[_3]);h=sum(bool(r.get(_0U))for r in a[_00])
 return{'disclaimer':'Computed by search-federated; not an official score.',_05:a[_05],'naive_concatenation':{'records_after_concat':c,'distinct_after_exact_id_or_title_dedupe':e,'duplicates_left_after_exact_dedupe':c-e,'field_level_provenance':False,_15:False},'skill_pipeline':{'merged_records':g,'duplicates_removed':c-g,'conflicts_explained':a[_06][_0b],'arbitration_pairs_kept_separate':a[_06][_11],'records_with_field_provenance':h,'single_source_records_identified':a[_06][_09],_15:f,'gaps_reported':len(a[_1r]),'uncertainty_items':len(a[_0g])}}
def inspect_case(case,case_path=None,config=None):
 r=run_case(case,case_path,config,True)
 return{_05:r[_05],_0:r[_0],'top_level_sections':r[_17][_1k],'contract_required_fields':(r[_0n].get(_0H)or[])[:20],'contract_unmapped_fields':(r[_0n].get(_1c)or[])[:8],_4:{_0f:r[_4].get(_0f),'term_count':r[_4].get(_2z),_0N:r[_4].get(_0N)},_3:[{_8:s[_8],_0:s[_0],_0r:s[_0r],_1s:s[_1s],_0s:s[_0s],_0h:(s[_0h]or'')[:80]or None}for s in r[_3]],_0K:[f.get('file')for f in(r[_17][_0K]or[])[:8]],_06:{k:v for k,v in r[_06].items()if k!='reconciliation'},'gap_types':_uniq([g.get(_0a)for g in r[_1r]])[:10],'uncertainty_types':_uniq([u.get(_0a)for u in r[_0g]])[:10],'titles_preview':[str(c.get(_04)or'')[:70]for c in r[_0j][:3]],'truncated':bool(r.get('output_budget',{}).get('truncated')),_1g:'summary only; writes nothing'}
def verify(case_path,result_path,skip_recompute=False,config_path=None):
 e=[];n=0
 def c(x,m):
  nonlocal n
  n+=1
  if not x:e.append(m)
  return x
 try:d=load_case(case_path);b=json.loads(Path(result_path).read_text(encoding=_1K))
 except Exception as ex:return{_1y:False,'mode':'full',_2f:1,_1E:['load input: '+type(ex).__name__+': '+str(ex)[:160]],_1T:[],_1i:{}}
 if not isinstance(b,dict):return{_1y:False,'mode':'full',_2f:1,_1E:['result is not an object'],_1T:[],_1i:{}}
 o=None
 if config_path:
  try:o=json.loads(Path(config_path).read_text(encoding='utf-8'))
  except Exception as ex:e.append('config: '+str(ex)[:100])
 p=_r(d);a=b.get(_00)if isinstance(b.get(_00),list)else[];g=b.get(_0j)if isinstance(b.get(_0j),list)else[]
 ob=b.get('output_budget')if isinstance(b.get('output_budget'),dict)else{}
 om=ob.get('omitted_records',0);om=om if isinstance(om,int)and not isinstance(om,bool)and om>=0 else 0
 t=b.get(_06)or{};ks=(_0x,_0F,_0t,_0e,_7);u,q,v,s,w=[t.get(k)for k in ks]
 c(b.get(_05)==_n(d,case_path),'case_id mismatch');c(b.get(_0)in(_1D,_0O,_0Y,_0D),'bad status');c(not[f for f in p if f not in b],'missing contract fields')
 if c(all(isinstance(x,int)for x in(u,q,v,s,w)),'summary counts not integers'):
  c(u==q+v,'total_raw_records != total_parsed + total_skipped');c(q==s+w,'total_parsed != total_merged + duplicate_records_removed');c(s==len(a)+om,'summary.total_merged != len(records)')
 l=[r.get(_07)for r in a if isinstance(r,dict)];h=[x for r in a if isinstance(r,dict)for x in((r.get(_0p)or{}).get(_02)or[])]
 c(len(l)==len(set(l))==len(a),'merged_id duplicate/missing');c(len(g)==len(a)and[r.get(_1z)for r in a if isinstance(r,dict)]==list(range(1,len(a)+1)),'ranks not 1..N');c(set(l)=={x.get(_07)for x in g if isinstance(x,dict)},'candidate/record ids differ');c(len(h)==len(set(h)),'raw record assigned twice')
 for k in(_3,_1r,_0g,_0I,_0P,_08,_1f):c(k in b,'missing section: '+k)
 for k in(_0S,_0R,_0d):c(isinstance(b.get(k),dict),'missing object: '+k)
 i='internal';y={_0:b.get(_0),_1J:u,_0F:q,_0t:v,_0e:s,_7:w,'records_checked':len(a),'raw_members_seen':len(h)}
 if not skip_recompute:
  i='full'
  try:j=run_case(d,case_path,o,True)
  except Exception as ex:e.append('recompute failed: '+type(ex).__name__+': '+str(ex)[:160]);j=None
  if isinstance(j,dict):
   for k in(_0x,_0F,_0t,_0e,_7,_0b,_11,_09,_08):c(t.get(k)==j[_06].get(k),'summary.'+k+' differs: '+repr(t.get(k))+' != '+repr(j[_06].get(k)))
   z=lambda r:(r.get(_07),r.get(_1z),r.get(_0o),(r.get(_2)or{}).get(_04),(r.get(_2)or{}).get(_0v),(r.get(_2)or{}).get(_0J),tuple((r.get(_0p)or{}).get(_02)or[]))
   c([z(r)for r in a]==[z(r)for r in j.get(_00,[])],'records differ from recomputation')
   c(b.get(_0)==j.get(_0),'status differs from recomputation');c(all(f in j for f in p),'recomputed result misses contract fields')
  y['recomputed']=j is not None
 return{_1y:not e,'mode':i,_2f:n,'error_count':len(e),_1E:[str(x)[:160]for x in e[:8]],_1T:[],_1i:y}

# --- output compaction and deterministic size budget (readable helpers) ---
TRUNC_MARK=' [truncated]'
OUT_LIMITS={'title':300,'journal':200,'abstract':600,'url':300,'type':80,'volume':60,'issue':60,'pages':80,'language':40}
OUT_FALLBACK_LIMIT=240
OUT_AUTHORS_MAX=30
OUT_KEYWORDS_MAX=20
OUT_KEYWORD_LEN=80
OUT_CONFLICT_MAX=160
OUT_BUDGET_DEFAULT=120000

def dumps_out(o):
 def enc(v):
  return json.dumps(v,ensure_ascii=False,separators=(',',':'))
 if not isinstance(o,dict):
  return enc(o)+'\n'
 keys=list(o.keys())
 lines=['{']
 for i,k in enumerate(keys):
  v=o[k]
  comma=',' if i<len(keys)-1 else ''
  kn=json.dumps(k,ensure_ascii=False)
  if isinstance(v,list)and v and all(isinstance(x,dict)for x in v):
   lines.append('  '+kn+': [')
   for j,x in enumerate(v):
    lines.append('    '+enc(x)+(',' if j<len(v)-1 else ''))
   lines.append('  ]'+comma)
  else:
   lines.append('  '+kn+': '+enc(v)+comma)
 lines.append('}')
 return '\n'.join(lines)+'\n'

def out_size(o):
 return len(dumps_out(o).encode('utf-8'))

def _cut(v,n):
 if isinstance(v,str)and len(v)>n:
  return v[:n].rstrip()+TRUNC_MARK,True
 return v,False

def _cut_any(v,n):
 if isinstance(v,str):
  return _cut(v,n)[0]
 if isinstance(v,list):
  return [_cut(x,n)[0]if isinstance(x,str)else x for x in v[:30]]
 return v

def _tight_conflicts(cs,nv,ref=None):
 out=[]
 for c in cs or[]:
  if not isinstance(c,dict):
   continue
  d=dict(c)
  if 'chosen'in d:
   fd=d.get('field')
   if isinstance(ref,dict)and fd in ref and d['chosen']==ref.get(fd):
    d.pop('chosen',None)
   else:
    d['chosen']=_cut_any(d['chosen'],nv)
  vals=[]
  for x in (d.get('values')or[])[:12]:
   if isinstance(x,dict):
    y=dict(x)
    if 'value'in y:
     y['value']=_cut_any(y['value'],nv)
    vals.append(y)
   else:
    vals.append(x)
  d['values']=vals
  out.append(d)
 return out

def _uniq(xs):
 out=[]
 for x in xs:
  if x not in out:
   out.append(x)
 return out

def _rec_out(m,W,rank,by):
 f=dict(m[_2])
 trunc=[]
 for k in list(f.keys()):
  v=f.get(k)
  if isinstance(v,str):
   lim=OUT_LIMITS.get(k,OUT_FALLBACK_LIMIT)
   nv,ch=_cut(v,lim)
   if ch:
    f[k]=nv
    trunc.append(k)
 a=f.get('authors')
 if isinstance(a,list):
  if len(a)>OUT_AUTHORS_MAX:
   trunc.append('authors')
  f['authors']=[_cut_any(x,160)for x in a[:OUT_AUTHORS_MAX]]
 ks=f.get('keywords')
 if isinstance(ks,list):
  if len(ks)>OUT_KEYWORDS_MAX:
   trunc.append('keywords')
  f['keywords']=[_cut_any(x,OUT_KEYWORD_LEN)for x in ks[:OUT_KEYWORDS_MAX]]
 st=m[_1q];groups={}
 for s in('missing','unknown','invalid'):
  xs=[k for k in CF if st.get(k)==s]
  if xs:
   groups[s]=xs
 mg={_0c:m[_0c],'n_records':len(m[_02]),'n_sources':len(m[_3]),_3:m[_3],_02:m[_02],_0q:list(m[_0q]),_0w:m[_0w],_6:m[_6]}
 flags=list(m.get('flags')or[])
 if trunc:
  if 'content_truncated'not in flags:
   flags.append('content_truncated')
  if 'content_truncated'not in mg[_0q]:
   mg[_0q].append('content_truncated')
 rel=m[_0G]
 if isinstance(rel,dict):
  rel=dict(rel)
  mt=rel.get('matched_terms')
  if isinstance(mt,list)and len(mt)>8:
   rel['matched_terms']=mt[:8]
 return{_07:W,_1z:rank,_0o:m[_0o],_0z:m[_0z],_19:m[_19],'flags':flags,_2:f,_1q:groups,_0U:dict(m[_0U]),_0b:_tight_conflicts(m[_0b],OUT_CONFLICT_MAX,f),_0p:mg,_0G:rel,'raw_members':[{_0k:C,_1:by[C][_1]}for C in m[_02]if C in by]}

def _fit(res,budget):
 try:
  budget=int(budget)
 except Exception:
  budget=OUT_BUDGET_DEFAULT
 if budget<20000:
  budget=OUT_BUDGET_DEFAULT
 ob={'limit_bytes':budget,'truncated':False,'steps':[],'omitted_records':0,'omitted_conflicts':0}
 res['output_budget']=ob
 if out_size(res)<=budget:
  return res
 ob['truncated']=True
 soft=budget-800
 lim=res.get('limitations')
 if isinstance(lim,list):
  lim.append('result compacted to fit the output size budget; see output_budget')
 unc=res.get('uncertainty')
 if isinstance(unc,list):
  unc.append({'type':'output_size_budget','detail':'see output_budget','limit_bytes':budget})
 recs=res.get('records')if isinstance(res.get('records'),list)else[]
 for r in recs:
  if not isinstance(r,dict):
   continue
  f=r.get('fields')
  if isinstance(f,dict):
   for k in('abstract','url'):
    nv,ch=_cut(f.get(k),160)
    if ch:
     f[k]=nv
   a=f.get('authors')
   if isinstance(a,list)and len(a)>8:
    f['authors']=a[:8]
   ks=f.get('keywords')
   if isinstance(ks,list)and len(ks)>5:
    f['keywords']=ks[:5]
  r['conflicts']=_tight_conflicts(r.get('conflicts'),80,r.get('fields')or{})
  rel=r.get('relevance')
  if isinstance(rel,dict):
   mt=rel.get('matched_terms')
   if isinstance(mt,list)and len(mt)>5:
    rel['matched_terms']=mt[:5]
  fl=r.get('flags')
  if isinstance(fl,list)and 'content_truncated'not in fl:
   fl.append('content_truncated')
 ob['steps'].append('trim_long_text')
 if out_size(res)<=soft:
  return res
 for r in recs:
  if not isinstance(r,dict):
   continue
  r['raw_members']=[]
  pv=r.get('provenance')
  if isinstance(pv,dict):
   for k,v in pv.items():
    if isinstance(v,dict):
     v.pop('also_sources',None)
     if v.get('raw_field')==k:
      v.pop('raw_field',None)
  rc=r.get('rank_components')
  if isinstance(rc,dict):
   rc.pop('formula',None)
  mg=r.get('merge')
  if isinstance(mg,dict):
   mg.pop('n_records',None)
  rel=r.get('relevance')
  if isinstance(rel,dict):
   rel.pop('query_terms',None)
   mt=rel.get('matched_terms')
   if isinstance(mt,list)and len(mt)>3:
    rel['matched_terms']=mt[:3]
  cs=r.get('conflicts')
  if isinstance(cs,list):
   for c in cs:
    if isinstance(c,dict)and isinstance(c.get('values'),list):
     vs=[v for v in c['values']if isinstance(v,dict)][:4]
     for v in vs:
      v['value']=_cut_any(v.get('value'),60)
     c['values']=vs
 ev=res.get('evidence')
 if isinstance(ev,dict):
  aq=ev.get('arbitration_queue')
  if isinstance(aq,list)and len(aq)>8:
   ev['arbitration_queue']=aq[:8]
   ev['arbitration_queue_truncated']=len(aq)-8
 qs=res.get('queries')
 if isinstance(qs,list)and len(qs)>30:
  del qs[30:]
 ob['steps'].append('slim_details')
 if out_size(res)<=soft:
  return res
 cands=res.get('candidates')if isinstance(res.get('candidates'),list)else[]
 omitted=[];omc=0
 while len(recs)>1 and out_size(res)>soft:
  k=max(1,int(len(recs)*0.85))
  if k>=len(recs):
   k=len(recs)-1
  omitted.extend(x.get('merged_id')for x in recs[k:]if isinstance(x,dict))
  del recs[k:]
  keep={x.get('merged_id')for x in recs if isinstance(x,dict)}
  cands[:]=[c for c in cands if isinstance(c,dict)and c.get('merged_id')in keep]
  if isinstance(ev,dict):
   cf=ev.get('conflicts')
   if isinstance(cf,list):
    nv=[x for x in cf if isinstance(x,dict)and x.get('merged_id')in keep]
    omc+=len(cf)-len(nv)
    cf[:]=nv
 ob['omitted_records']=len(omitted)
 ob['omitted_record_ids']=omitted[:40]
 ob['omitted_conflicts']=omc
 if omitted:
  ob['steps'].append('drop_tail_records')
 if out_size(res)>budget:
  ob['steps'].append('minimal_sections')
  if isinstance(ev,dict):
   ev['arbitration_queue']=[]
   ev['conflicts']=[]
  for k in('gaps','uncertainty'):
   xs=res.get(k)
   if isinstance(xs,list)and len(xs)>10:
    del xs[10:]
  if isinstance(qs,list)and len(qs)>10:
   del qs[10:]
  for r in recs:
   if isinstance(r,dict):
    r['provenance']={}
    r['conflicts']=[]
 return res
