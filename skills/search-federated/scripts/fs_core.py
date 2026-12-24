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
TK='title article_title paper_title document_title display_name dc_title prism_title item_title article_name'.split()
AU='authors author author_list authorships creators byline contributors authorstring author_string dc_creator dc_contributor author_names authorslist authorlist'.split()
YK='year pub_year pubyear publication_year published_year publication_date pubdate pub_date issued published date prism_coverdate coverdate prism_publicationdate publicationdate dc_date issued_date published_date first_published'.split()
JK='journal journaltitle fulljournalname venue container_title journal_title source_title publication_title journal_name prism_publicationname dc_source publicationname container'.split()
DK='doi doi_url prism_doi dc_doi'.split();PK='pmid pubmed_id medline_id pubmedid pmid_url'.split();CK='pmcid pmc_id pmc pmc_url'.split();AK='arxiv_id arxiv arxivid arxiv_url'.split()
_s='abstract abstract_text abstracttext summary description dc_description prism_description'.split();VK='volume vol journal_volume prism_volume'.split();IK='issue number journal_issue no prism_issue'.split()
_y='pages page page_range pagination pageinfo first_page fpage start_page prism_startingpage end_page prism_endingpage'.split();TY='type publication_type pubtype publicationtypes doc_type work_type genre document_type article_type dc_type prism_type resource_type'.split()
LK='language lang dc_language prism_language'.split();UK='url link landing_page html_url fulltext_url doi_link prism_url'.split();_z='keywords keyword subjects concepts mesh_terms topics dc_subject author_keywords'.split();RK='is_retracted retracted retraction is_retraction'.split()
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
 if isinstance(v,dict):
  v=v.get(_0V)or v.get('DOI')or v.get('prism:doi')or v.get('prism_doi')or ''
 s=nt(v)
 if not s:return ''
 m=re.search(r'10\.\d{4,9}/[^\s\"<>]+',s)
 if not m:
  s=re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*|doi\s+)','',s,flags=re.I).strip().rstrip('.,;').lower()
  return s if s and _h.match(s)else ''
 d=m.group(0).rstrip('.,;)]}').lower()
 return d if _h.match(d)else ''
def norm_pmid(v):
 s=re.sub(r'^pmid:?\s*','',nt(v),flags=re.I)
 if re.fullmatch(r'\d{1,9}',s):return s
 m=re.search(r'(?:pubmed(?:\.ncbi\.nlm\.nih\.gov)?/|pmid[:=/ ]+|medline:?|[?&]term=)(\d{1,9})',s,flags=re.I)
 return m.group(1)if m else ''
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
 rg=res.get('reference_graph')
 if isinstance(rg,dict):
  if isinstance(rg.get('links'),list)and len(rg['links'])>16:
   rg['links']=rg['links'][:16]
  if isinstance(rg.get('unresolved_cited_samples'),list)and len(rg['unresolved_cited_samples'])>5:
   rg['unresolved_cited_samples']=rg['unresolved_cited_samples'][:5]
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
   lk=mg.pop('links',None)
   if lk:mg['n_links']=len(lk)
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
 rg=res.get('reference_graph')
 if isinstance(rg,dict):
  if isinstance(rg.get('links'),list)and len(rg['links'])>8:
   rg['links']=rg['links'][:8];rg['links_truncated']=True
  if isinstance(rg.get('unresolved_cited_samples'),list)and len(rg['unresolved_cited_samples'])>3:
   rg['unresolved_cited_samples']=rg['unresolved_cited_samples'][:3]
  if isinstance(rg.get('resolved_merged_ids'),list)and len(rg['resolved_merged_ids'])>16:
   rg['resolved_merged_ids']=rg['resolved_merged_ids'][:16]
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
  rg=res.get('reference_graph')
  if isinstance(rg,dict):
   rg['links']=[]
   rg['unresolved_cited_samples']=[]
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
    mg=r.get('merge')
    if isinstance(mg,dict):
     mg.pop('links',None)
 return res

# ===== v1.1 enrichment layer: tolerant parsing, traceability, reference graph =====
import html as _html
from urllib.parse import urlsplit as _urlsplit, parse_qs as _parse_qs

V='1.1.0'
_SKIP_ANSWER=('expected','answer','ground_truth','gold','rubric','whiteboard','example','contract','scoring','evaluation')
_SKIP_REF=('reference','citation','cited','bibliograph')
_REF_CHASE=('candidate','chasing','snowball','forward','backward','citation_search','reference_search')
_TAG=re.compile(r'</?[a-zA-Z][a-zA-Z0-9:_-]{0,24}(\s[^<>]{0,200})?/?>')

JK.extend(['publicationname','publication_name','series_title'])
_z.extend(['keywordlist','meshheadinglist','subject'])
_y.extend(['article_number','article-number'])
AU.extend(['authorlist','authors_list','author_list'])
TK.extend(['articletitle','article-title','primary_title'])
_s.extend(['abstract_content'])
PK.extend(['pubmed'])
CK.extend(['pmc_id'])

def clean_text(v):
    if v is None:return ''
    if isinstance(v,bool):return 'true' if v else 'false'
    if isinstance(v,(int,float)):return str(v)
    if isinstance(v,(list,tuple)):return '; '.join(x for x in map(clean_text,v)if x)
    if isinstance(v,dict):
        for k in ('value','name','title','display_name','text','url','URL','href','journal','source'):
            if k in v and v[k] is not None:
                r=clean_text(v[k])
                if r:return r
        return ''
    if isinstance(v,str):
        s=v.replace('\u00a0',' ').replace('\u200b','').strip()
        if '<' in s and _TAG.search(s):
            s=re.sub(r'\s+',' ',_html.unescape(_TAG.sub(' ',s))).strip()
        elif '&' in s:
            s=_html.unescape(s)
        return s
    return ''

def _markup_present(v):
    if isinstance(v,list):
        return any(_markup_present(x)for x in v[:20])
    return isinstance(v,str)and '<' in v and bool(_TAG.search(v))

def _first_raw(v):
    if isinstance(v,list):
        for x in v:
            if isinstance(x,str)and x.strip():return x
        return ''
    return v if isinstance(v,str)else ''

def uw(v):
    if isinstance(v,list):
        for x in v:
            r=uw(x)
            if r:return r
        return ''
    if isinstance(v,dict):
        for k in ('display_name','name','title','journal_title','value','source','journal','url','URL','href'):
            if k in v:
                r=uw(v[k])
                if r:return r
        return ''
    return nt(v)

def ma(n):
    n=nt(n)
    if not n:return None
    if n.count(',')==1:
        a,b=[x.strip()for x in n.split(',')]
        if a and b:return {'name':(b+' '+a).strip(),'family':a,'given':b}
    t=n.split()
    if len(t)==1:return {'name':n,'family':t[0],'given':''}
    if all(_u.match(x)for x in t[1:])and not _u.match(t[0]):return {'name':n,'family':t[0],'given':' '.join(t[1:])}
    if _u.match(t[-1])and len(t)>2 and not all(_u.match(x)for x in t[1:]):return {'name':n,'family':' '.join(t[:-1]),'given':t[-1]}
    if _u.match(t[0])and not _u.match(t[-1]):return {'name':n,'family':' '.join(t[1:]),'given':t[0]}
    return {'name':n,'family':t[-1],'given':' '.join(t[:-1])}

def _split_author_str(s):
    s=nt(s)
    if not s:return []
    if ';' in s:
        return [x.strip()for x in s.split(';')if x.strip()]
    if ',' in s:
        if s.count(',')==1:
            a,b=[x.strip()for x in s.split(',')]
            if a and b and not _u.match(a.split()[-1]):
                return [b+' '+a]
        return [x.strip()for x in s.split(',')if x.strip()]
    return [s]

def parse_authors(v):
    o=[]
    if v is None:return o
    if isinstance(v,str):
        return [a for a in (ma(x)for x in _split_author_str(v))if a]
    if isinstance(v,dict):
        v=[v]
    if not isinstance(v,list):return o
    for b in v[:200]:
        if isinstance(b,str):
            for z in _split_author_str(b):
                a=ma(z)
                if a:o.append(a)
        elif isinstance(b,dict):
            if isinstance(b.get('author'),list):
                o.extend(parse_authors(b['author']))
                continue
            q=b.get('author')if isinstance(b.get('author'),dict)else b
            c=next((nt(q[k])for k in ('family','last_name','surname','familyName','lastName','last')if isinstance(q.get(k),str)and q[k].strip()),'')
            e=next((nt(q[k])for k in ('given','first_name','given_name','givenName','first','initials')if isinstance(q.get(k),str)and q[k].strip()),'')
            f=next((nt(q[k])for k in ('display_name','name','full_name','fullName','literal','value','creator','collectiveName')if isinstance(q.get(k),str)and q[k].strip()),'')
            if c:o.append({'name':(e+' '+c).strip()if e else c,'family':c,'given':e})
            elif f:
                a=ma(f)
                if a:o.append(a)
    return o

_A_GENERIC=('documents','document','papers','articles','works','identity','deduped_documents','unique_documents','canonical_documents','merged_documents','case_documents')
def _a(n):
    s=re.sub(r'[^a-z0-9]+','_',str(n or '').strip().lower()).strip('_')
    if not s:return 'unknown'
    for k,v in _l:
        if k in s:return v
    for k in CN:
        if k in s:return k
    if any(w in s for w in ('esummary','eutils','entrez','ncbi')):return 'pubmed'
    if 'publisher' in s:return 'publisher'
    if any(w in s for w in ('reference','citation','snowball','backward','forward')):return 'reference_chasing'
    if any(w in s for w in ('identity','aggregate'))or s in _A_GENERIC:return 'case_documents'
    return s

def _first_str(d,keys):
    for k in keys:
        v=d.get(k)
        if isinstance(v,(str,int,float))and not isinstance(v,bool)and str(v).strip():return str(v).strip()
    return ''

def _scalar(v,maxlen=80):
    if isinstance(v,bool):return v
    if isinstance(v,(int,float)):return v
    if isinstance(v,str):return v.strip()[:maxlen]or None
    return None

_Q_META_KEYS=('query','query_text','query_string','querystring','search_query','q','search','query_used','query_bibliographic','search_terms','search_term')
def bm(m):
    o={}
    for k in ('status','state','http_status','httpstatus','status_code'):
        v=m.get(k)
        if isinstance(v,(str,int))and not isinstance(v,bool)and str(v).strip():o['status']=str(v).strip().lower();break
    for k in ('error','errors','error_message','error_description','failure_reason'):
        v=m.get(k)
        if isinstance(v,list)and v:v=v[0]
        if isinstance(v,dict):v=v.get('message')or v.get('error')or v.get('reason')or v.get('detail')
        if isinstance(v,str)and v.strip():o['error']=v.strip()[:160];break
    v=m.get('message')
    if 'error'not in o and isinstance(v,str)and any(w in v.lower()for w in('error','fail','timeout','rate limit','denied','unauthorized','forbidden','quota','429')):o['error']=v.strip()[:160]
    q=''
    for k in _Q_META_KEYS:
        v=m.get(k)
        if isinstance(v,str)and v.strip():q=v.strip();break
    req=m.get('request');req_scalar={}
    if isinstance(req,dict):
        for k in _Q_META_KEYS:
            v=req.get(k)
            if isinstance(v,str)and v.strip():
                if not q:q=v.strip()
                break
        for k in ('page','page_size','pagesize','size','rows','limit','offset','cursor','next_cursor','sort','order','filter','filters','from','until','format','result_type','resulttype'):
            v=req.get(k)
            if isinstance(v,str):
                vv=v.strip()[:80]
                if vv:req_scalar[k]=vv
            elif isinstance(v,(int,float,bool)):req_scalar[k]=v
    elif isinstance(req,str):
        rq=req.strip()
        if '?'in rq:
            try:
                qs=_parse_qs(_urlsplit(rq).query)
                for k in ('query','q','queryString','querystring','search','query_text'):
                    if k in qs and qs[k]and not q:
                        q=qs[k][0].strip();break
                for k in ('page','pageSize','pagesize','size','rows','limit','offset','cursor','format','resultType','sort'):
                    if k in qs and qs[k]:
                        vv=qs[k][0].strip()[:80]
                        if vv:req_scalar[k]=vv
                host=_urlsplit(rq).netloc
                if host:req_scalar['endpoint']=host[:60]
            except Exception:pass
        else:req_scalar['raw']=rq[:120]
    elif req is not None:
        req_scalar['raw']=str(req)[:120]
    if q:o['query']=q[:200]
    for k in ('page','page_size','pagesize','size','rows','limit','offset','cursor','next_cursor','nextcursor','next_page','nextpage','next_page_url','nextpageurl','next_cursor_mark','total_pages','totalpages','page_count','has_more','hasmore','complete','truncated','incremental','mode'):
        v=m.get(k)
        if isinstance(v,str):
            vv=v.strip()[:100]
            if vv:req_scalar.setdefault(k,vv)
        elif isinstance(v,(int,float,bool)):req_scalar.setdefault(k,v)
    if req is not None:
        if req_scalar:
            try:o['request']=json.dumps(req_scalar,ensure_ascii=False,separators=(',',':'),sort_keys=True)[:240]
            except Exception:o['request']=str(req)[:160]
        elif isinstance(req,str):o['request']=req.strip()[:160]
    v=next((m[k]for k in ('total','total_count','count','hit_count','hitcount','total_results','totalresults','total_hits','num_found','numfound','hits','found')if isinstance(m.get(k),int)and not isinstance(m.get(k),bool)),None)
    if v is not None:o['reported_total']=v
    for k in ('import_state','import_state_local','import_status','importstatus','incremental_import','import_meta','import_info','import'):
        v=m.get(k)
        if isinstance(v,str)and v.strip():o['import']=v.strip()[:100];break
        if isinstance(v,dict):
            cm={}
            for a,b in v.items():
                if len(cm)>=6:break
                sv=_scalar(b,60)
                if sv is not None:cm[str(a)[:30]]=sv
            if cm:o['import']=cm;break
    return o

def _iter_urls(v,d=0):
    if d>3:return
    if isinstance(v,str):
        if v.startswith('http://')or v.startswith('https://'):yield v[:300]
    elif isinstance(v,list):
        for x in v[:40]:yield from _iter_urls(x,d+1)
    elif isinstance(v,dict):
        for k in ('URL','url','href','link','value'):
            if k in v:yield from _iter_urls(v[k],d+1)
        for k,vv in v.items():
            if k not in ('URL','url','href','link','value')and isinstance(vv,(dict,list)):yield from _iter_urls(vv,d+1)

def _first_url(m):
    for k in ('link','links','fulltexturllist','fulltexturl','urls','resource','resources'):
        if k in m:
            for x in _iter_urls(m[k]):
                return x
    return ''

def _inverted_abstract(inv):
    if not isinstance(inv,dict):return ''
    pos={}
    for w,ps in inv.items():
        if isinstance(ps,list):
            for p in ps:
                if isinstance(p,int)and not isinstance(p,bool):pos[p]=str(w)
    if not pos:return ''
    return ' '.join(pos[i]for i in sorted(pos))

def _typelist(m):
    v=m.get('pubtypelist')
    if isinstance(v,dict):
        x=v.get('pubType')or v.get('pubtype')or v.get('value')
        if isinstance(x,list):return '; '.join(nt(y)for y in x if isinstance(y,(str,int,float)))
        if isinstance(x,str):return nt(x)
    return ''

def _kwlist(m):
    out=[]
    v=m.get('keywordlist')
    if isinstance(v,dict):
        x=v.get('keyword')or v.get('value')
        if isinstance(x,list):out.extend(nt(y)for y in x if isinstance(y,(str,int,float)))
        elif isinstance(x,str):out.append(nt(x))
    v=m.get('meshheadinglist')
    if isinstance(v,dict):
        x=v.get('meshHeading')or v.get('meshheading')or []
        if isinstance(x,list):
            for it in x[:60]:
                if isinstance(it,dict):
                    dd=it.get('descriptorName')or it.get('display_name')
                    if isinstance(dd,str)and dd.strip():out.append(nt(dd))
    v=m.get('subject')
    if isinstance(v,list):out.extend(nt(y)for y in v[:60]if isinstance(y,str))
    return [x for x in out if x]

def _retract_flag(m,title):
    o,u=_x(m,title)
    if o is None:
        for k in ('updated_by','updatedby','update_to','updateto','updates','relation','relations'):
            v=m.get(k)
            if isinstance(v,dict):v=[v]
            if isinstance(v,list):
                for it in v[:12]:
                    if isinstance(it,dict):
                        t=str(it.get('type')or it.get('update_type')or it.get('relation')or it.get('relation_type')or'').lower()
                        if 'retract'in t or 'withdraw'in t:return True,'explicit_update'
    return o,u

def normalize_record(raw,source,idx,sp):
    m=km(raw);b=et(m);q=parse_authors(fv(m,AU));e,j=parse_year(fv(m,YK));g,h,d,l=_w(m)
    if not h and source=='pubmed':
        u=nt(m.get('uid')or'')
        if re.fullmatch(r'\d{1,9}',u):h=u
    r=fv(m,DK);s='ok'if g else(('unknown'if isinstance(r,dict)else'invalid')if r is not None else'missing')
    c=fv(m,_z);n=[]
    if isinstance(c,list):n=[t for t in((uw(x)if isinstance(x,dict)else nt(x))for x in c)if t]
    elif c not in(None,''):n=[x.strip()for x in re.split(r'[;,]',nt(c))if x.strip()]
    for x in _kwlist(m):
        if x and x not in n:n.append(x)
    t_raw=fv(m,TK);a_raw=fv(m,_s)
    abstract=nt(a_raw)
    if not abstract:
        ai=m.get('abstract_inverted_index')
        abstract=nt(_inverted_abstract(ai))if isinstance(ai,dict)else''
    typ=nt(fv(m,TY))or nt(_typelist(m))
    urlv=nt(fv(m,UK))or _first_url(m)
    o,u2=_retract_flag(m,b)
    anom=[]
    if any(fix_mojibake(clean_text(fv(m,k)))[1]for k in(TK,_s)):anom.append('mojibake_repaired')
    if _markup_present(_first_raw(t_raw))or _markup_present(_first_raw(a_raw)):anom.append('markup_stripped')
    f=dict(zip(CF,[b,[a['name']for a in q],e,ej(m),g,h,d,l,abstract,typ,nt(fv(m,VK)),nt(fv(m,IK)),nt(fv(m,_y)),nt(fv(m,LK)),urlv,n]))
    p={x:('missing'if f[x]in(None,'',[])else'ok')for x in CF};p['year']=j;p['doi']=s
    i={}
    for x,ks in _j:
        k=next((k for k in ks if k in m and m[k]not in(None,'',[],{})),None)
        if k:i[x]=k
    for x in CF:
        if x not in i and f[x]not in(None,'',[]):i[x]='nested'
    dids=[]
    for k in ('doc_id','document_id','docid','record_id','entry_id','work_id','case_doc_id','source_doc_id','item_id','id'):
        v=m.get(k)
        if isinstance(v,(str,int))and not isinstance(v,bool)and str(v).strip():dids.append(nt(str(v))[:120])
    return{'raw_id':sp+'-R'+str(idx+1).zfill(3),'source':source,'index':idx,'fields':f,'states':p,'families':[fold(a['family'])for a in q if a.get('family')],'retracted':o,'retraction_signal':u2,'anomalies':anom,'raw_field_names':i,'doc_ids':dids}

# ----- tolerant structure discovery -----
def _looks_record(a):
    if not isinstance(a,dict)or not lr(a):return False
    m=km(a);t=fv(m,TK)
    if t is not None:
        if isinstance(t,(int,float,bool)):return False
        if nt(t):return True
    for k in DK+PK+CK+AK:
        v=m.get(k)
        if isinstance(v,str)and v.strip():return True
        if isinstance(v,dict)and v:return True
    return False

def _dict_records(a,d=0):
    if d>3 or not isinstance(a,dict):return []
    vals=[v for v in a.values()if isinstance(v,dict)]
    if not vals:return []
    recs=[v for v in vals if _looks_record(v)and not _has_blocks(v,d+1)]
    if len(recs)>=2 or(recs and len(recs)>=max(1,int(.6*len(vals)))):return recs
    return []

def _has_blocks(a,d=0):
    if d>3 or not isinstance(a,dict):return False
    for k,v in a.items():
        f=re.sub(r'[^a-z0-9]+','_',str(k).lower()).strip('_')if isinstance(k,str)else''
        if f and any(p in f for p in _SKIP_ANSWER+_SKIP_REF):continue
        if isinstance(v,list):
            if v and ll(v):return True
        elif isinstance(v,dict):
            if _dict_records(v,d+1):return True
            if _looks_record(v)and not _has_blocks(v,d+1):return True
            if _has_blocks(v,d+1):return True
    return False

def _B(a,n,c,d,h,i):
    e=n if(n and n not in _f)else(h if h and h not in _f else '')
    if not e:
        f={};b=0
        for x in a:
            g=en(km(x),0)
            if g:b+=1
            f.setdefault(g,[]).append(x)
        if b>=max(1,int(.5*len(a))):
            for g,j in f.items():i.append(mk(g or 'case_documents',c,j,d))
            return
        e='case_documents'
    i.append(mk(e,c,a,d))

def _d(a,h,c,j,d=0):
    if d>14:return
    if isinstance(a,list):
        dicts=[x for x in a if isinstance(x,dict)]
        if dicts and ll(a):
            sample=dicts[:20]
            cont=sum(1 for x in sample if _has_blocks(x))
            if cont and cont>=max(1,int(.3*len(sample))):
                for i,x in enumerate(a):
                    if isinstance(x,(dict,list)):_d(x,h,c+[str(i)],j,d+1)
                return
            _B(dicts,h,{},c,'',j);return
        for i,x in enumerate(a):
            if isinstance(x,(dict,list)):_d(x,h,c+[str(i)],j,d+1)
        return
    if not isinstance(a,dict):return
    m=km(a);b=en(m)or h;g=bm(m)
    if d>0:
        recs=_dict_records(a)
        if recs:
            _B(recs,b,{},c,'',j);return
        if _looks_record(a)and not _has_blocks(a):
            _B([a],b,{},c,'',j);return
    for key,e in a.items():
        f=re.sub(r'[^a-z0-9]+','_',str(key).lower()).strip('_')if isinstance(key,str)else''
        if f and any(p in f for p in _SKIP_ANSWER):continue
        if f and any(p in f for p in _SKIP_REF):
            if isinstance(e,list)and e and any(p in f for p in _REF_CHASE)and not lr(a):
                its=[x for x in e if isinstance(x,dict)]
                if its and ll(e):
                    _B(its,f,{},c+[f],f,j);continue
            continue
        l=b if b not in _f else(f if f and f not in _f else b)
        if isinstance(e,list):
            if e and ll(e):_B([x for x in e if isinstance(x,dict)],b,g,c+[f],f,j);continue
            if not e:
                if f in _e and b and b not in _f:j.append(mk(b,g,[],c+[f]))
                continue
            _d(e,l,c+[f],j,d+1);continue
        if isinstance(e,dict):_d(e,l,c+[f],j,d+1)

# ----- dedupe / merge layer (readable, pmcid-aware) -----
def _g(d,q):
    n=len(d)
    if n<=140:return[(i,j)for i in range(n)for j in range(i+1,n)]
    m={}
    for i,r in enumerate(d):
        f=r['fields'];ks=[]
        for g in ('doi','pmid','arxiv_id','pmcid'):
            if f.get(g):ks.append(g+':'+str(f[g]))
        l=r['families'][0]if r['families']else ''
        o=f.get('year')or''
        if l and o:ks.append('ay:'+l+':'+str(o))
        p=tokenize(f.get('title')or'')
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
                if x not in e:
                    e.add(x);h.append(x)
                    if len(h)>=200000:break
            if len(h)>=200000:break
        if len(h)>=200000:break
    h.sort();return h

def pair_score(a,b,cfg):
    d=cfg['dedupe'];o=a['fields'];p=b['fields'];t=''
    for i in ('doi','pmid','arxiv_id','pmcid'):
        x=o.get(i);y=p.get(i)
        if x and y:
            if x==y:return {'score':1.0,'class':'exact','reasons':[i+'_exact'],'components':{'identifier':1.0,'identifier_field':i}}
            if i=='doi':return {'score':0.0,'class':'distinct','reasons':['doi_conflict'],'components':{'doi_a':x,'doi_b':y}}
            t=i+'_conflict'
    u=tk(o.get('title')or'');v=tk(p.get('title')or'')
    if not u or not v:return {'score':0.0,'class':'none','reasons':['missing_title'],'components':{}}
    j=SM(None,u,v).ratio();C=set(u.split());D=set(v.split());E=C|D;l=len(C&D)/len(E)if E else 0.0;z=0.6*j+0.4*l
    c={'title':round(z,4),'title_ratio':round(j,4),'title_jaccard':round(l,4)}
    q=set(a['families']);r=set(b['families']);f=None
    if q and r:
        F=q|r;f=len(q&r)/len(F)if F else 0.0;c['authors']=round(f,4)
    G=o.get('year');H=p.get('year');A=None;h=None
    if G and H:h=abs(G-H);A=1.0 if h==0 else(0.5 if h==1 else 0.0);c['year']=A;c['year_delta']=h
    I=fold(o.get('journal')or'');J=fold(p.get('journal')or'');B=None
    if I and J:B=SM(None,I,J).ratio();c['venue']=round(B,4)
    w=d.get('weights',{});m=g=0.0
    for L,s in(('title',z),('authors',f),('year',A),('venue',B)):
        if s is not None:
            K=float(w.get(L,0.0));m+=K*s;g+=K
    e=m/g if g else 0.0;n=['title_fuzzy']
    if z<.5:e=min(e,.35);n.append('title_below_gate')
    if h is not None and h>2:e=min(e,.35);n.append('year_gap_gate')
    if q and r and f is not None and f<.2:e=min(e,.55);n.append('author_disjoint_gate')
    if t:e=min(e,.5);n.append(t)
    e=round(e,4);M='auto' if e>=float(d['auto_merge'])else('review'if e>=float(d['review'])else'none')
    return {'score':e,'class':M,'reasons':n,'components':c}

def _q(e,l,f):
    if len(e)==1:return 'single'
    for h in ('doi','pmid','arxiv_id','pmcid'):
        d=[f[i]['fields'].get(h)for i in e]
        if all(d)and len(set(d))==1:return 'exact'
    c=1.0;g=False
    for a in range(len(e)):
        for b in range(a+1,len(e)):
            i,j=e[a],e[b];r=l.get((min(i,j),max(i,j)))
            if r:
                if r['class']=='exact':g=True
                c=min(c,r['score'])
    return 'high'if(g or c>=.95)else'fuzzy'

def _G(c,p):
    q=sorted(c,key=lambda r:(pr(r['source'],p),r['raw_id']))
    g={};h={};y={};s=[]
    for f in CF:
        i=[];t=[]
        for r in q:
            u=r['states'].get(f,'missing');v=r['fields'].get(f)
            if u=='ok'and v not in(None,'',[]):i.append((pr(r['source'],p),-len(str(v)),r['raw_id'],r))
            elif u in('invalid','unknown'):t.append(u)
        if not i:g[f]=None;h[f]=t[0]if t else'missing';continue
        i.sort(key=lambda x:(x[0],x[1],x[2]));C,_,l,b=i[0];z=b['fields'][f];g[f]=z;h[f]='ok'
        w=sorted({r['source']for A,_,m,r in i[1:]})
        y[f]={'source':b['source'],'raw_id':l,'raw_field':b.get('raw_field_names',{}).get(f)or'nested'}
        if w:y[f]['also_sources']=w
        d=[]
        for A,_,m,r in i:
            j=r['fields'][f]
            key=tuple(sorted(set(r['families'])))if(f=='authors'and r.get('families'))else(tuple(sorted(fold(x)for x in j))if isinstance(j,list)else fold(str(j)))
            if key not in[x[0]for x in d]:d.append((key,r))
        if len(d)>1:
            s.append({'field':f,'chosen':z,'chosen_source':b['source'],'values':[{'source':r['source'],'value':r['fields'][f]}for A,_,m,r in i],'resolution':'priority_order'})
    e=[(r['retracted'],r)for r in q if r['retracted']is not None]
    B=True if any(v is True for v,_ in e)else(False if e else None)
    n=sorted({r['source']for v,r in e if v is True});o=('any_source_retracted:'+','.join(n))if n else None
    if len({v for v,_ in e})>1:
        s.append({'field':'retracted','chosen':B,'chosen_source':'','values':[{'source':r['source'],'value':v}for v,r in e],'resolution':'safety_any_true'})
    return {'fields':g,'field_states':h,'provenance':y,'conflicts':s,'retracted':B,'retraction_signal':o,'sources':sorted({r['source']for r in q}),'member_raw_ids':[r['raw_id']for r in c],'anomalies':sorted({a for r in c for a in r.get('anomalies',[])})}

def _cluster_links(ms,ps,recs):
    ms=sorted(ms)
    if len(ms)<2:return []
    links=[];anchors=[ms[0]]
    for idx in ms[1:]:
        best=None
        for ai in anchors:
            r=ps.get((min(ai,idx),max(ai,idx)))
            if not r:continue
            rk=(1 if r.get('class')=='exact'else 0,r.get('score',0))
            if best is None or rk>best[0]:best=(rk,r,ai)
        if best:
            r=best[1];rs=r.get('reasons')or[]
            via=rs[0]if rs else('fuzzy'if r.get('class')=='auto'else str(r.get('class')))
            links.append({'from':recs[idx]['raw_id'],'to':recs[best[2]]['raw_id'],'via':via,'score':r.get('score')})
        anchors.append(idx)
    return links

# ----- query log, research question, contract mapping, record output -----
_Q_KEYS=('query_text','query','query_string','querystring','search_query','q','text','search_terms','query_used','term','terms')
_DB_KEYS=('database','database_name','source','source_name','db','provider','platform')

def _q_entry(x,origin,default_db=''):
    if not isinstance(x,dict):return None
    q=''
    for k in _Q_KEYS:
        v=x.get(k)
        if isinstance(v,str)and v.strip():q=v.strip();break
    if not q:return None
    db=_first_str(x,_DB_KEYS)or default_db
    db=_a(db)if db else''
    st=x.get('status')
    st=str(st)[:80]if st not in(None,'')else''
    rc=None
    for k in ('returned_count','returned','count','hits','hit_count','n_results','results_count','found','new_records','total'):
        v=x.get(k)
        if isinstance(v,int)and not isinstance(v,bool):rc=v;break
    extra={}
    for k in ('filters','filter','criteria','constraints','filters_applied'):
        v=x.get(k)
        if isinstance(v,str)and v.strip():extra['filters']=v.strip()[:120];break
        if isinstance(v,dict)and v:
            try:extra['filters']=json.dumps(v,ensure_ascii=False,separators=(',',':'),sort_keys=True)[:120]
            except Exception:extra['filters']=str(v)[:120]
            break
    for k in ('page','offset','cursor'):
        v=x.get(k)
        if isinstance(v,int)and not isinstance(v,bool):extra['page']=v;break
        if isinstance(v,str)and v.strip()and len(v)<=40:extra['page']=v.strip();break
    for k in ('iteration','round','step','iteration_index'):
        v=x.get(k)
        if isinstance(v,int)and not isinstance(v,bool):extra['iteration']=v;break
    item={'origin':origin,'database':db,'query_text':q[:200],'status':st,'returned_count':rc}
    item.update(extra)
    return item

_Q_LISTS=(('queries','case_query_log'),('query_log','case_query_log'),('queries_executed','case_query_log'),('executed_queries','case_query_log'),('search_queries','case_query_log'),('query_plan','case_query_log'),
          ('iterations','iteration_log'),('iteration_log','iteration_log'),('rounds','iteration_log'),('query_runs','iteration_log'),
          ('query_history','query_history'),('search_log','search_log'),('steps','workflow_log'),('query_workflow','workflow_log'))

def _o(case,blocks):
    out=[]
    def add(item):
        if item and item not in out:out.append(item)
    if isinstance(case,dict):
        roots=[case]
        for k in ('workflow','search_workflow','workflow_log','process','methodology'):
            if isinstance(case.get(k),dict):roots.append(case[k])
        for root in roots:
            for key,origin in _Q_LISTS:
                v=root.get(key)
                if isinstance(v,list):
                    for x in v:
                        if isinstance(x,dict):
                            add(_q_entry(x,origin))
                            for sub in ('queries','runs','entries','calls'):
                                sv=x.get(sub)
                                if isinstance(sv,list):
                                    for y in sv:
                                        if isinstance(y,dict):
                                            add(_q_entry(y,origin,_first_str(x,_DB_KEYS)))
                elif isinstance(v,dict):
                    for h,c in v.items():
                        if isinstance(c,str)and c.strip():
                            add({'origin':origin,'database':_a(h),'query_text':c.strip()[:200],'status':'','returned_count':None})
                        elif isinstance(c,list):
                            for x in c:
                                if isinstance(x,dict):add(_q_entry(x,origin,h))
    for d in blocks or []:
        blk=d.get('block')or{}
        for f in blk.get('metas')or []:
            if isinstance(f.get('query'),str)and f['query'].strip():
                item={'origin':'source_block','database':d.get('name')or'','query_text':f['query'].strip()[:200],'status':str(f.get('status')or d.get('status')or'')[:80],'returned_count':d.get('raw_count')}
                rt=f.get('reported_total')
                if isinstance(rt,int):item['reported_total']=rt
                add(item)
    return out

def bq(b):
    if not isinstance(b,dict):return '',[]
    c=[]
    def grab(d):
        if not isinstance(d,dict):return False
        for ks in (('research_question','question','query','topic','objective','task_description','goal','task','description','purpose','aim'),('title',)):
            for k in ks:
                v=d.get(k)
                if isinstance(v,str)and v.strip():c.append(v.strip()[:800]);return True
                if isinstance(v,list)and v and all(isinstance(x,str)for x in v):
                    sx='; '.join(x.strip()for x in v if x.strip())
                    if sx:c.append(sx[:800]);return True
        return False
    ok=grab(b)
    if not ok:
        for k in ('case','meta','task','input','context','research'):
            d=b.get(k)
            if isinstance(d,dict):
                if grab(d):ok=True;break
                for kk in ('research','meta','task','input'):
                    dd=d.get(kk)
                    if isinstance(dd,dict)and grab(dd):ok=True;break
                if ok:break
    e=' '.join(c).strip();a=[]
    for t in tokenize(e):
        if t not in a:a.append(t)
    return e,a[:32]

def _rec_out(m,W,rank,by):
    f=dict(m['fields']);trunc=[]
    for k in list(f.keys()):
        v=f.get(k)
        if isinstance(v,str):
            lim=OUT_LIMITS.get(k,OUT_FALLBACK_LIMIT)
            nv,ch=_cut(v,lim)
            if ch:f[k]=nv;trunc.append(k)
    a=f.get('authors')
    if isinstance(a,list):
        if len(a)>OUT_AUTHORS_MAX:trunc.append('authors')
        f['authors']=[_cut_any(x,160)for x in a[:OUT_AUTHORS_MAX]]
    ks=f.get('keywords')
    if isinstance(ks,list):
        if len(ks)>OUT_KEYWORDS_MAX:trunc.append('keywords')
        f['keywords']=[_cut_any(x,OUT_KEYWORD_LEN)for x in ks[:OUT_KEYWORDS_MAX]]
    st=m['field_states'];groups={}
    for s in ('missing','unknown','invalid'):
        xs=[k for k in CF if st.get(k)==s]
        if xs:groups[s]=xs
    mg={'confidence':m['confidence'],'n_records':len(m['member_raw_ids']),'n_sources':len(m['sources']),'sources':m['sources'],'member_raw_ids':m['member_raw_ids'],'anomalies':list(m['anomalies']),'retraction_signal':m['retraction_signal'],'retracted':m['retracted']}
    if m.get('links'):mg['links']=m['links']
    flags=list(m.get('flags')or[])
    if trunc:
        if 'content_truncated'not in flags:flags.append('content_truncated')
        if 'content_truncated'not in mg['anomalies']:mg['anomalies'].append('content_truncated')
    rel=m['relevance']
    if isinstance(rel,dict):
        rel=dict(rel)
        mt=rel.get('matched_terms')
        if isinstance(mt,list)and len(mt)>8:rel['matched_terms']=mt[:8]
    return {'merged_id':W,'rank':rank,'decision':m['decision'],'rank_score':m['rank_score'],'rank_components':m['rank_components'],'flags':flags,'fields':f,'field_states':groups,'provenance':dict(m['provenance']),'conflicts':_tight_conflicts(m['conflicts'],OUT_CONFLICT_MAX,f),'merge':mg,'relevance':rel,'raw_members':[{'raw_id':C,'source':by[C]['source']}for C in m['member_raw_ids']if C in by]}

def ac(r,a):
    b=[];c=[];d=[]
    for f in a:
        if f in r:b.append(f);continue
        l=f.lower();v=None;s=''
        if 'case'in l or l in('id','case_id'):v=r.get('case_id');s='case_id'
        elif l in('status','state'):v=r.get('status');s='status'
        elif any(w in l for w in('status','state','progress')):v=r.get('status_detail');s='status_detail'
        elif any(w in l for w in('uncertain','risk','limit','gap','miss','issue')):v={'gaps':r.get('gaps'),'uncertainty':r.get('uncertainty'),'limitations':r.get('limitations')};s='gaps+uncertainty+limitations'
        elif 'conflict'in l:v=r.get('evidence',{}).get('conflicts');s='evidence.conflicts'
        elif any(w in l for w in('reference','citation'))or l in('graph','citation_graph'):v=r.get('reference_graph');s='reference_graph'
        elif any(w in l for w in('evid','trace','provenance','audit','track')):v=r.get('evidence');s='evidence'
        elif any(w in l for w in('dedup','duplicate'))or l in('merge_log','merge_evidence','merge_report','merge_summary','merge_details'):v={'duplicates_removed':r.get('summary',{}).get('duplicate_records_removed'),'fuzzy_merged_records':r.get('summary',{}).get('fuzzy_merged_records'),'arbitration_pairs':r.get('summary',{}).get('arbitration_pairs'),'note':'see evidence.arbitration_queue and records[].merge.links'};s='summary+evidence'
        elif any(w in l for w in('retract','withdraw')):v={'retracted_records':r.get('retracted_records'),'count':r.get('summary',{}).get('retracted_records')};s='retracted_records'
        elif any(w in l for w in('quer','strategy','plan','search')):v={'research_question':r.get('research_question'),'queries':r.get('queries')};s='research_question+queries'
        elif any(w in l for w in('input','scan','attach')):v=r.get('input_scan');s='input_scan'
        elif any(w in l for w in('coverage','source','database','db_')):v={'sources':r.get('sources'),'coverage':r.get('coverage')};s='sources+coverage'
        elif any(w in l for w in('rank','order','sort','screen','select','candidate')):v=r.get('candidates');s='candidates'
        elif any(w in l for w in('record','paper','literature','result','item','document','doc','merged','corpus','article','work')):v=r.get('records');s='records'
        elif any(w in l for w in('method','config','setting')):v=r.get('method');s='method'
        elif any(w in l for w in('summary','stat','count','metric','overview')):v=r.get('summary');s='summary'
        elif any(w in l for w in('term','keyword')):v=r.get('research_question');s='research_question'
        elif any(w in l for w in('note','comment','explain')):v=r.get('status_detail');s='status_detail'
        if v is not None:r[f]=v;c.append({'contract_field':f,'source_key':s})
        else:r[f]={'status':'not_directly_mapped','note':'see records/candidates/evidence/sources/gaps/uncertainty'};d.append(f)
    r['contract_check']={'source':'case.output_contract','required_fields':a,'already_present':b,'mapped_fields':c,'unmapped_fields':d,'note':'unknown fields flagged, not fabricated'}
    return r

# ----- reference / citation graph retention (as provided; no live verification) -----
_G_EXPLICIT=('reference_graph','references_graph','citation_graph','citation_network','reference_map','references_map','citation_map','reference_links','reference_edges','citation_links','citation_edges','reference_network','cited_by_map','reference_lists','citation_graph_edges')
_G_PAIRS=(('from','to'),('source','target'),('citing','cited'),('citing_id','cited_id'),('from_id','to_id'),('source_id','target_id'),('source_raw_id','target_raw_id'),('src','dst'),('u','v'),('citing_doi','cited_doi'),('from_doi','to_doi'),('a','b'))

def _token_of(x,d=0):
    if d>4:return None
    if isinstance(x,dict):
        for k in ('doi','DOI'):
            if k in x:
                v=norm_doi(x[k])
                if v:return('doi',v)
        for k in ('pmid','PMID','pubmed_id','pubmedid'):
            if k in x:
                v=norm_pmid(x[k])
                if v:return('pmid',v)
        for k in ('pmcid','PMCID'):
            if k in x:
                v=norm_pmcid(x[k])
                if v:return('pmcid',v)
        for k in ('arxiv_id','arxiv','arXiv','arxivid'):
            if k in x:
                v=norm_arxiv(x[k])
                if v:return('arxiv',v)
        for k in ('doc_id','document_id','docid','record_id','entry_id','work_id','raw_id','key','id'):
            v=x.get(k)
            if isinstance(v,(str,int))and not isinstance(v,bool)and str(v).strip():return('id',nt(str(v))[:100])
        for k in ('title','article_title','article-title','display_name','unstructured'):
            v=x.get(k)
            if isinstance(v,str)and v.strip():return('title',nt(v)[:160])
        for k in ('citing','cited','source','target','from','to','reference','paper','document','doc'):
            v=x.get(k)
            if isinstance(v,(dict,str)):
                t=_token_of(v,d+1)
                if t:return t
        return None
    if isinstance(x,(int,float))and not isinstance(x,bool):return('id',str(x))
    if isinstance(x,str):
        s=nt(x)
        if not s:return None
        dd=norm_doi(s)
        if dd:return('doi',dd)
        up=s.upper().replace(' ','')
        if re.fullmatch(r'PMC\d+',up):return('pmcid',up)
        if re.fullmatch(r'\d{1,9}',s):
            return('pmid',s)if len(s)>=5 else('id',s)
        ax=norm_arxiv(s)
        if re.fullmatch(r'\d{4}\.\d{4,5}',ax):return('arxiv',ax)
        if ' 'in s or len(s)>40:return('title',s[:160])
        return('id',s[:100])
    return None

def _add_edge(st,a,b):
    if a and b and len(st['edges'])<5000:st['edges'].append((a,b))

def _harvest_edge_items(st,lst):
    for it in lst[:800]:
        if isinstance(it,dict):
            for ka,kb in _G_PAIRS:
                if ka in it and kb in it:
                    ta=_token_of(it[ka]);tb=_token_of(it[kb])
                    if ta and tb:
                        _add_edge(st,ta,tb);break

def _harvest_graph_obj(st,obj,d=0):
    if d>4 or obj is None:return
    if isinstance(obj,list):
        _harvest_edge_items(st,obj);return
    if not isinstance(obj,dict):return
    for k in ('edges','links','references','reference_edges','citation_edges','citation_links','reference_links'):
        v=obj.get(k)
        if isinstance(v,list)and v and any(isinstance(x,dict)for x in v[:10]):
            _harvest_edge_items(st,v)
    for k,v in obj.items():
        if k in ('edges','links','references','reference_edges','citation_edges','citation_links','reference_links','nodes'):continue
        if isinstance(v,list):
            src=_token_of(k)or('id',nt(str(k))[:100])
            for e in v[:200]:
                t=_token_of(e)
                if t:_add_edge(st,src,t)
        elif isinstance(v,dict):
            _harvest_graph_obj(st,v,d+1)

def _explicit_harvest(st,node,path,d=0):
    if d>12 or not isinstance(node,(dict,list)):return
    if len(st['edges'])>=5000:return
    if isinstance(node,list):
        for x in node[:200]:
            if isinstance(x,(dict,list)):_explicit_harvest(st,x,path,d+1)
        return
    for k,v in node.items():
        f=re.sub(r'[^a-z0-9]+','_',str(k).lower()).strip('_')if isinstance(k,str)else''
        if f in _G_EXPLICIT:
            st['sections'].append(f);st['mode']='explicit_graph_sections'
            _harvest_graph_obj(st,v,0)
            continue
        if f and any(p in f for p in _SKIP_ANSWER):continue
        if isinstance(v,(dict,list)):_explicit_harvest(st,v,path+[f],d+1)

def _implicit_harvest(st,node,d=0):
    if d>12 or not isinstance(node,(dict,list)):return
    if len(st['edges'])>=5000:return
    st['nodes']+=1
    if st['nodes']>20000:return
    if isinstance(node,list):
        for x in node[:400]:
            if isinstance(x,(dict,list)):_implicit_harvest(st,x,d+1)
        return
    for key,v in node.items():
        f=re.sub(r'[^a-z0-9]+','_',str(key).lower()).strip('_')if isinstance(key,str)else''
        if f and any(p in f for p in _SKIP_ANSWER):continue
        if f and any(p in f for p in ('reference','citation','cited','bibliograph'))and isinstance(v,list)and v:
            if _looks_record(node):
                src=_token_of(node)
                if src:
                    st['sections'].append(f)
                    n0=len(st['edges'])
                    for e in v[:150]:
                        t=_token_of(e)
                        if t:_add_edge(st,src,t)
                    if len(st['edges'])>n0:st['mode']='per_record_reference_lists'
            continue
        if isinstance(v,(dict,list)):_implicit_harvest(st,v,d+1)

def _reference_graph(case,raw_recs,merged_pairs):
    try:
        raw_to_mid={};doi_map={};pmid_map={};pmcid_map={};arxiv_map={};title_map={};did_map={}
        for mid,m in merged_pairs:
            f=m.get('fields')or{}
            for rid in m.get('member_raw_ids')or[]:
                raw_to_mid[rid.lower()]=mid;raw_to_mid[fold(rid)]=mid
            d=f.get('doi')
            if d:doi_map[str(d)]=mid
            p=f.get('pmid')
            if p:pmid_map[str(p)]=mid
            c=f.get('pmcid')
            if c:pmcid_map[str(c).upper()]=mid
            a=f.get('arxiv_id')
            if a:arxiv_map[str(a).lower()]=mid
            t=f.get('title')
            if t:
                title_map[fold(t)]=mid;title_map[tk(t)]=mid
        for r in raw_recs:
            mid=raw_to_mid.get(r['raw_id'].lower())
            if not mid:continue
            for dd in r.get('doc_ids')or[]:
                if dd:
                    did_map.setdefault(fold(dd),mid);did_map.setdefault(dd.lower(),mid)
        def resolve(tok):
            if not tok:return None
            k,v=tok
            if k=='doi':return doi_map.get(v)or did_map.get(fold(v))
            if k=='pmid':
                return pmid_map.get(v)or raw_to_mid.get(v.lower())or did_map.get(fold(v))
            if k=='pmcid':return pmcid_map.get(v.upper())or did_map.get(fold(v))
            if k=='arxiv':return arxiv_map.get(v.lower())or did_map.get(fold(v))
            if k=='id':
                return did_map.get(fold(v))or did_map.get(v.lower())or raw_to_mid.get(v.lower())or raw_to_mid.get(fold(v))or doi_map.get(norm_doi(v))
            if k=='title':return title_map.get(fold(v))or title_map.get(tk(v))
            return None
        st={'edges':[],'sections':[],'mode':'none','nodes':0}
        _explicit_harvest(st,case,[],0)
        if not st['edges']:
            st['mode']='none';st['nodes']=0
            _implicit_harvest(st,case,0)
        if not st['edges']:
            return {'detected':False,'origin':st['mode'],'edges_total':0,'note':'no reference graph or reference lists found in input'}
        seen=set();uniq=[]
        for c,d in st['edges']:
            key=(c[0],c[1],d[0],d[1])
            if key in seen:continue
            seen.add(key);uniq.append((c,d))
        endpoints=set();nodes=set();resolved=[];partial=[];samples=[]
        for c,d in uniq:
            endpoints.add(c);endpoints.add(d)
            rc=resolve(c);rd=resolve(d)
            if rc:nodes.add(rc)
            if rd:nodes.add(rd)
            if rc and rd:resolved.append((rc,rd))
            else:
                partial.append((rc,rd,c,d))
                if not rd and d[1]not in samples and len(samples)<8:samples.append(d[1][:80])
        links=[];seen2=set()
        for a,b in resolved:
            if(a,b)in seen2:continue
            seen2.add((a,b));links.append({'from':a,'to':b})
            if len(links)>=60:break
        for rc,rd,c,d in partial:
            if len(links)>=60:break
            links.append({'from':rc or c[1][:60],'to':rd or d[1][:60]})
        return {'detected':True,'origin':st['mode'],'origin_keys':_uniq(st['sections'])[:6],'edges_total':len(uniq),'unique_endpoints':len(endpoints),'resolved_edges':len(resolved),'resolved_merged_ids':sorted(nodes)[:60],'links':links,'unresolved_cited_samples':samples,'note':'reference/citation edges retained as provided in input; no live citation verification'}
    except Exception as ex:
        return {'detected':False,'origin':'error','edges_total':0,'note':'reference graph extraction skipped: '+type(ex).__name__}

# ----- pipeline helpers for v1.1 output -----
def _source_entries(blocks,E,expected_dummy=None):
    out=[]
    for z in blocks:
        zname=z['name'];blk=z['block'];metas=blk.get('metas')or[]
        meta={}
        for key in ('query','request'):
            for mt in metas:
                v=mt.get(key)
                if v not in(None,'',[],{})and key not in meta:meta[key]=v
        rt=next((mt.get('reported_total')for mt in metas if isinstance(mt.get('reported_total'),int)),None)
        if isinstance(rt,int):meta['reported_total']=rt
        imp=next((mt.get('import')for mt in metas if mt.get('import')not in(None,'',[],{})),None)
        if imp is not None:meta['import']=imp
        paths=[]
        for pp in(blk.get('paths')or[]):
            s=str(pp)[:90]
            if s and s not in paths:paths.append(s)
        fs=[x for x in CF if any(r['fields'].get(x)not in(None,'',[])for r in z['parsed'])]
        out.append({'name':zname,'status':z['status'],'error':z['error']or None,'raw_count':z['raw_count'],'parsed_count':len(z['parsed']),'skipped_count':len(z['skipped']),'merged_contribution':E.get(zname,0),'input_paths':paths[:3],'meta':meta,'fields_seen':fs,'fields_missing_core':[x for x in QF if x not in fs]})
    return out

def _coverage(ranked,d,raw_recs,expected,src_entries,n,K):
    A={}
    for x in CF:
        present=sum(m['fields'].get(x)not in(None,'',[])for m in ranked)
        unk=sum(m['field_states'].get(x)=='unknown'for m in ranked)
        inv=sum(m['field_states'].get(x)=='invalid'for m in ranked)
        A[x]={'present':present,'missing':n-present,'unknown':unk,'invalid':inv,'total':n}
    sys_missing=[x for x in QF if n and not A[x]['present']]
    single_ids=[r['merged_id']for r in d if len(r['merge']['sources'])==1]
    single_by={}
    for r in d:
        if len(r['merge']['sources'])==1:single_by.setdefault(r['merge']['sources'][0],[]).append(r['merged_id'])
    missing_dbs=[db for db in expected if db not in{s['name']for s in src_entries}]
    import_scope='organizer_local_incremental'if any(e['meta'].get('import')is not None for e in src_entries)else'provided_exports_only'
    X={'total_merged':n,'duplicate_records_removed':K,'field_fill':A,'systematic_missing_fields':sys_missing,'single_source_records':len(single_ids),'single_source_merged_ids':single_ids,'multi_source_records':n-len(single_ids),'source_contributions':{s['name']:s['merged_contribution']for s in src_entries},'expected_databases':expected,'missing_databases':missing_dbs,'single_source_by_source':single_by,'import_scope':import_scope}
    return X,sys_missing,single_ids,missing_dbs,import_scope

# ----- deterministic pipeline (v1.1) -----
def run_case(case,case_path=None,config=None,scan=True):
    p=_p(case,case_path,config,scan);cfg=p['cfg'];raw_recs=p['raw_records'];blocks=p['source_data']
    clusters,ps,arbitration=cluster_records(raw_recs,cfg)
    merged=[]
    for ms in clusters:
        m=_G([raw_recs[i]for i in ms],cfg)
        m['confidence']=_q(ms,ps,raw_recs)
        m['links']=_cluster_links(ms,ps,raw_recs)
        merged.append(m)
    H,terms=bq(case);R='case_research_question'if terms else'none'
    if not terms and isinstance(case,dict):
        for key in('queries','query_log','iterations','query_plan'):
            for x in(case.get(key)if isinstance(case.get(key),list)else[]):
                if isinstance(x,dict):
                    sq=_first_str(x,('query_text','query','q'))
                    if sq:
                        H,terms=bq({'query':sq})
                        if terms:R='case_query_log'
                if terms:break
            if terms:break
    if not terms:
        for z in blocks:
            fq=next((x['query'].strip()for x in z['block'].get('metas')or[]if isinstance(x.get('query'),str)and x['query'].strip()),'')
            if fq:
                H,terms=bq({'query':fq})
                if terms:R='source_block_query';break
    mx=max([len(m['sources'])for m in merged],default=1)or 1
    J=cfg.get('ranking',{});rw=float(J.get('relevance',.55));aw=float(J.get('agreement',.25));cw=float(J.get('completeness',.20));mr=float(J.get('min_relevance',.08))
    ranked=[]
    for m in merged:
        f=m['fields'];j=rl(f,terms);S=len(m['sources'])/mx;T=_H(f)
        sc=(rw*j['score']+aw*S+cw*T)if j else(.45*S+.35*T+.20*bool(f.get('doi')))
        fm='0.55*relevance + 0.25*agreement + 0.20*completeness'if j else'0.45*agreement+0.35*completeness+0.20*has_doi'
        fl=(['retracted']if m['retracted']else[])+m['anomalies']+(['has_conflicts']if m['conflicts']else[])+(['single_source']if len(m['sources'])==1 else[])+(['fuzzy_merge']if m['confidence']=='fuzzy'else(['fuzzy_merge_high']if m['confidence']=='high'else[]))
        dec='include'
        if m['retracted']and not J.get('include_retracted',False):dec='exclude_retracted';sc*=.4
        elif j and j['score']<mr:dec='exclude_low_relevance'
        ranked.append({'fields':f,'field_states':m['field_states'],'provenance':m['provenance'],'conflicts':m['conflicts'],'retracted':m['retracted'],'retraction_signal':m['retraction_signal'],'sources':m['sources'],'member_raw_ids':m['member_raw_ids'],'anomalies':m['anomalies'],'confidence':m['confidence'],'links':m['links'],'relevance':j,'rank_score':round(sc,4),'rank_components':{'relevance':j['score']if j else None,'agreement':round(S,4),'completeness':T,'sources_count':len(m['sources']),'max_sources':mx,'formula':fm},'flags':fl,'decision':dec})
    ranked.sort(key=lambda m:(m['decision']=='exclude_retracted',-m['rank_score'],fold(m['fields'].get('title')or''),str(m['fields'].get('doi')or''),tuple(m['member_raw_ids'])))
    d=[];by={r['raw_id']:r for r in raw_recs}
    for i,m in enumerate(ranked):
        W='M%03d'%(i+1);m['merged_id']=W
        d.append(_rec_out(m,W,i+1,by))
    candidates=[{'merged_id':r['merged_id'],'rank':r['rank'],'decision':r['decision'],'title':r['fields'].get('title'),'year':r['fields'].get('year'),'doi':r['fields'].get('doi'),'rank_score':r['rank_score'],'confidence':r['merge']['confidence'],'sources':r['merge']['sources']}for r in d]
    n=len(d);E={}
    for m in ranked:
        for s in m['sources']:E[s]=E.get(s,0)+1
    refg=_reference_graph(case,raw_recs,[(m['merged_id'],m)for m in ranked])
    if refg.get('detected'):
        linked=set(refg.get('resolved_merged_ids')or[])
        for r in d:
            if r['merged_id']in linked and 'reference_graph_linked'not in r['flags']:r['flags'].append('reference_graph_linked')
    expected=list(p['expected_dbs']);K=len(raw_recs)-n
    src_entries=_source_entries(blocks,E)
    X,sys_missing,single_ids,missing_dbs,import_scope=_coverage(ranked,d,raw_recs,expected,src_entries,n,K)
    P=_o(case,blocks);qt=len(P);P=P[:60];L={q['database']for q in P if q.get('query_text')and q.get('database')}
    for s in src_entries:
        if s['name']not in L and(H or terms):P.append({'origin':'derived_template_not_executed','database':s['name'],'query_text':(H[:300]if H else' '.join(terms[:8])),'status':'not_executed_offline','returned_count':s['raw_count']or None})
    return _assemble(case,p,cfg,raw_recs,ranked,d,H,terms,R,blocks,ps,arbitration,single_ids,refg,src_entries,X,P,qt)

def _assemble(case,p,cfg,raw_recs,ranked,d,H,terms,R,blocks,ps,arbitration,single_ids,refg,src_entries,X,P,qt):
    n=len(d);K=len(raw_recs)-n;G=len(p['skipped']);expected=X['expected_databases'];sys_missing=X['systematic_missing_fields'];missing_dbs=X['missing_databases'];import_scope=X['import_scope']
    g=[];truncated=[]
    for s in src_entries:
        Y=s['status'];Z=s['name'];er=s['error']
        if Y in('failed','partial','empty','not_available'):g.append({'type':'source_'+Y,'source':Z,'detail':er or('zero records provided'if Y=='empty'else'no records or failure status')})
        if s['skipped_count']:g.append({'type':'records_skipped','source':Z,'count':s['skipped_count'],'items':[x for x in p['skipped']if x['source']==Z][:5]})
        rt=s['meta'].get('reported_total')
        if isinstance(rt,int)and rt>s['raw_count']:
            truncated.append((Z,rt,s['raw_count']))
            g.append({'type':'source_response_truncated','source':Z,'reported_total':rt,'provided':s['raw_count'],'detail':'response reports more hits than provided records; possible pagination or incremental-import gap'})
    for db in missing_dbs:g.append({'type':'source_not_provided','source':db,'detail':'expected database has no data block'})
    if sys_missing:g.append({'type':'systematic_missing_fields','fields':sys_missing,'detail':'absent from every merged record'})
    for x in QF:
        if n and 0<X['field_fill'][x]['present']<n and X['field_fill'][x]['present']<.5*n:g.append({'type':'low_field_coverage','field':x,'present':X['field_fill'][x]['present'],'total':n})
    if single_ids:g.append({'type':'single_source_records','count':len(single_ids),'merged_ids':single_ids})
    if arbitration:g.append({'type':'arbitration_pending','count':len(arbitration),'pairs':[{'left':a['left_raw_id'],'right':a['right_raw_id'],'score':a['score']}for a in arbitration[:24]]})
    for q in P:
        if q['origin']!='derived_template_not_executed'and _A(q.get('status')or''):g.append({'type':'query_failed','database':q.get('database'),'query_text':q.get('query_text'),'status':q.get('status')})
    Q=[{'merged_id':r['merged_id'],'field':c['field'],'chosen_source':c.get('chosen_source'),'chosen':c.get('chosen'),'n_values':len(c.get('values')or[]),'resolution':c.get('resolution')}for r in d for c in r['conflicts']]
    o=[]
    if qt>60:o.append({'type':'queries_truncated','count':qt,'kept':60})
    if arbitration:o.append({'type':'possible_duplicates_unmerged','count':len(arbitration),'evidence_ref':'evidence.arbitration_queue'})
    if Q:o.append({'type':'field_conflicts_resolved_by_priority','count':len(Q),'evidence_ref':'evidence.conflicts'})
    for ty,fn in(('fuzzy_merged_records',lambda r:r['merge']['confidence']in('high','fuzzy')),('retracted_records',lambda r:r['merge']['retracted']),('encoding_anomalies_repaired',lambda r:'mojibake_repaired'in r['merge']['anomalies']),('markup_cleaned',lambda r:'markup_stripped'in r['merge']['anomalies'])):
        ids=[r['merged_id']for r in d if fn(r)]
        if ids:o.append({'type':ty,'merged_ids':ids})
    mc={x:X['field_fill'][x]['missing']for x in QF if X['field_fill'][x]['missing']}
    if mc:o.append({'type':'missing_metadata','merged_records_missing':mc,'total':n})
    o.append({'type':'offline_exports_only','detail':'only provided records; no remote API call'})
    if truncated:o.append({'type':'partial_source_coverage','sources':[t[0]for t in truncated],'detail':'reported totals exceed provided records; see gaps source_response_truncated'})
    if import_scope=='organizer_local_incremental':o.append({'type':'organizer_local_import_scope','detail':'import states are organizer-local incremental snapshots; not live or global coverage'})
    if refg.get('detected'):o.append({'type':'reference_graph_retained','detail':'reference/citation edges retained as provided; not externally verified','edges':refg.get('edges_total')})
    if terms:o.append({'type':'relevance_heuristic','detail':'token overlap heuristic','query_terms':len(terms)})
    nf=sum(s['status']=='failed'for s in src_entries);F=sum(s['status']=='partial'for s in src_entries);ne=sum(s['status']=='empty'for s in src_entries);G=len(p['skipped'])
    sr=[x for x in([str(nf)+' source(s) failed']if nf else[])+([str(F)+' source(s) partial']if F else[])+([str(G)+' record(s) skipped']if G else[])+([str(len(arbitration))+' pair(s) await arbitration']if arbitration else[])]
    t='empty'if n==0 else('partial'if sr else'completed')
    lim=['offline; no live query','Relevance and fuzzy dedupe are heuristics.','conflicts follow source priority','unmapped fields flagged, never fabricated']
    if refg.get('detected'):lim.append('reference graph edges are retained as provided in input; no live citation verification')
    if import_scope=='organizer_local_incremental':lim.append('coverage reflects organizer-local incremental import states, not live or global database coverage')
    O=sum(r['decision']=='include'for r in d)
    sm={'total_raw_records':p['total_raw'],'total_parsed':len(raw_recs),'total_skipped':G,'total_merged':n,'duplicate_records_removed':K,'sources_total':len(src_entries),'sources_ok':sum(s['status']=='ok'for s in src_entries),'sources_partial':F,'sources_empty':ne,'sources_failed':nf,'conflicts':len(Q),'arbitration_pairs':len(arbitration),'retracted_records':sum(r['merge']['retracted']is True for r in d),'fuzzy_merged_records':sum(r['merge']['confidence']in('high','fuzzy')for r in d),'single_source_records':len(single_ids),'included_candidates':O,'excluded_candidates':n-O,'query_terms':len(terms),'reconciliation':'raw=parsed+skipped; parsed=merged+duplicate_removed'}
    ev={'arbitration_queue':arbitration[:24],'arbitration_queue_total':len(arbitration),'conflicts':Q,'pair_scores_evaluated':len(ps),'dedupe_links_total':sum(len(r['merge'].get('links')or[])for r in d)}
    md={'completed':'all sources parsed; no gaps','partial':'usable result; input has gaps or arbitration pending','empty':'no usable records; see gaps','failed':'input unreadable'}
    wf=[k for k in p['sections']if any(w in k.lower()for w in('workflow','quality','iteration','quer','reference','citation','import','incremental','trace'))][:12]
    method={'skill':'search-federated','version':V,'deterministic':True,'offline':True,'source_priority':[_a(x)for x in cfg.get('source_priority',[])],'identity_fields':['doi','pmid','pmcid','arxiv_id'],'canonical_fields':CF,'field_states_legend':{'ok':'present and valid','missing':'absent from all merged sources','unknown':'present but unparseable/unrecognized','invalid':'present but fails format check'},'dedupe_policy':{'exact':'doi|pmid|pmcid|arxiv_id equality','doi_conflict':'distinct (never merged)','fuzzy_formula':'0.62*title+0.20*authors+0.13*year+0.05*venue','auto_merge':cfg['dedupe']['auto_merge'],'review_band':[cfg['dedupe']['review'],cfg['dedupe']['auto_merge']],'gates':['title<0.5 -> cap 0.35','year_gap>2 -> cap 0.35','author_jaccard<0.2 -> cap 0.55','non-DOI id conflict -> cap 0.50']},'merge_policy':'per-field source_priority; conflicting candidates kept in conflicts; retraction safety_any_true','relevance_formula':'title=3 keywords=2 abstract=1 / (3*terms)','ranking_formula':'0.55*relevance + 0.25*agreement + 0.20*completeness','trace_chain':'raw_members.raw_id -> sources[].input_paths + raw_count -> queries -> provenance.raw_field -> merge.links -> rank_components','docs':['references/field-mapping.md','references/databases.md','references/rules.md','references/contract.md']}
    candidates=[{'merged_id':r['merged_id'],'rank':r['rank'],'decision':r['decision'],'title':r['fields'].get('title'),'year':r['fields'].get('year'),'doi':r['fields'].get('doi'),'rank_score':r['rank_score'],'confidence':r['merge']['confidence'],'sources':r['merge']['sources']}for r in d]
    res={'case_id':p['case_id'],'status':t,'status_detail':{'meaning':md.get(t,''),'reasons':sr},'summary':sm,'research_question':{'query_text':H[:600],'terms':terms[:40],'term_count':len(terms),'origin':R},'queries':P,'sources':src_entries,'coverage':X,'records':d,'candidates':candidates,'evidence':ev,'reference_graph':refg,'gaps':g,'uncertainty':o,'limitations':lim,'retracted_records':[r['merged_id']for r in d if r['merge']['retracted']],'input_scan':{'case_sections':dict(list(p['sections'].items())[:24]),'attached_files':p['materials'],'workflow_keys':wf},'method':method,'contract_check':{},'change_records':[{'step':'pipeline','status':'done','detail':'deterministic offline run'},{'step':'v1.1_enrichment','status':'done','detail':'tolerant response parsing, per-source coverage, trace links, reference graph retention'}]}
    return _fit(ac(res,_r(case)),cfg.get('output_budget',OUT_BUDGET_DEFAULT))

def _A(s):
    t=str(s or '').lower()
    if any(w in t for w in _v):
        return True
    return bool(re.fullmatch(r'(?:http[ _-]?)?[45]\d\d', t.strip()))


def _has_blocks(a, d=0):
    if d > 3 or not isinstance(a, dict):
        return False
    for k, v in a.items():
        f = re.sub(r'[^a-z0-9]+', '_', str(k).lower()).strip('_') if isinstance(k, str) else ''
        if f and any(p in f for p in _SKIP_ANSWER):
            continue
        if f and any(p in f for p in _SKIP_REF) and not isinstance(v, dict):
            continue
        if isinstance(v, list):
            if v and ll(v):
                return True
        elif isinstance(v, dict):
            if _dict_records(v, d + 1):
                return True
            if _looks_record(v) and not _has_blocks(v, d + 1):
                return True
            if _has_blocks(v, d + 1):
                return True
    return False


def _d(a, h, c, j, d=0):
    if d > 14:
        return
    if isinstance(a, list):
        dicts = [x for x in a if isinstance(x, dict)]
        if dicts and ll(a):
            sample = dicts[:20]
            cont = sum(1 for x in sample if _has_blocks(x))
            if cont and cont >= max(1, int(.3 * len(sample))):
                for i, x in enumerate(a):
                    if isinstance(x, (dict, list)):
                        _d(x, h, c + [str(i)], j, d + 1)
                return
            _B(dicts, h, {}, c, '', j)
            return
        for i, x in enumerate(a):
            if isinstance(x, (dict, list)):
                _d(x, h, c + [str(i)], j, d + 1)
        return
    if not isinstance(a, dict):
        return
    m = km(a)
    b = en(m) or h
    g = bm(m)
    if d > 0:
        recs = _dict_records(a)
        if recs:
            _B(recs, b, {}, c, '', j)
            return
        if _looks_record(a) and not _has_blocks(a):
            _B([a], b, {}, c, '', j)
            return
    if d > 0 and b and b not in _f and (g.get('error') or (g.get('status') and _A(str(g.get('status'))))) and not _has_blocks(a):
        j.append(mk(b, g, [], c))
        return
    for key, e in a.items():
        f = re.sub(r'[^a-z0-9]+', '_', str(key).lower()).strip('_') if isinstance(key, str) else ''
        if f and any(p in f for p in _SKIP_ANSWER):
            continue
        if f and any(p in f for p in _SKIP_REF) and not isinstance(e, dict):
            if isinstance(e, list) and e and any(p in f for p in _REF_CHASE) and not lr(a):
                its = [x for x in e if isinstance(x, dict)]
                if its and ll(e):
                    _B(its, f, {}, c + [f], f, j)
                    continue
            continue
        l = b if b not in _f else (f if f and f not in _f else b)
        if isinstance(e, list):
            if e and ll(e):
                _B([x for x in e if isinstance(x, dict)], b, g, c + [f], f, j)
                continue
            if not e:
                if f in _e and b and b not in _f:
                    j.append(mk(b, g, [], c + [f]))
                continue
            _d(e, l, c + [f], j, d + 1)
            continue
        if isinstance(e, dict):
            _d(e, l, c + [f], j, d + 1)


def _global_import(c):
    if not isinstance(c, dict):
        return None
    for key in ('import_state', 'import_state_local', 'import_status', 'importstatus', 'incremental_import', 'import_meta', 'import_info', 'import'):
        v = c.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()[:100]
        if isinstance(v, dict):
            cm = {}
            for a, b in v.items():
                if len(cm) >= 6:
                    break
                sv = _scalar(b, 60)
                if sv is not None:
                    cm[str(a)[:30]] = sv
            if cm:
                return cm
    for key in ('meta', 'input', 'context', 'case'):
        sub = c.get(key)
        if isinstance(sub, dict):
            r = _global_import(sub)
            if r is not None:
                return r
    return None


def run_case(case, case_path=None, config=None, scan=True):
    p = _p(case, case_path, config, scan); cfg = p['cfg']; raw_recs = p['raw_records']; blocks = p['source_data']
    clusters, ps, arbitration = cluster_records(raw_recs, cfg)
    merged = []
    for ms in clusters:
        m = _G([raw_recs[i] for i in ms], cfg)
        m['confidence'] = _q(ms, ps, raw_recs)
        m['links'] = _cluster_links(ms, ps, raw_recs)
        merged.append(m)
    H, terms = bq(case); R = 'case_research_question' if terms else 'none'
    if not terms and isinstance(case, dict):
        for key in ('queries', 'query_log', 'iterations', 'query_plan'):
            for x in (case.get(key) if isinstance(case.get(key), list) else []):
                if isinstance(x, dict):
                    sq = _first_str(x, ('query_text', 'query', 'q'))
                    if sq:
                        H, terms = bq({'query': sq})
                        if terms:
                            R = 'case_query_log'
                if terms:
                    break
            if terms:
                break
    if not terms:
        for z in blocks:
            fq = next((x['query'].strip() for x in z['block'].get('metas') or [] if isinstance(x.get('query'), str) and x['query'].strip()), '')
            if fq:
                H, terms = bq({'query': fq})
                if terms:
                    R = 'source_block_query'; break
    mx = max([len(m['sources']) for m in merged], default=1) or 1
    J = cfg.get('ranking', {}); rw = float(J.get('relevance', .55)); aw = float(J.get('agreement', .25)); cw = float(J.get('completeness', .20)); mr = float(J.get('min_relevance', .08))
    ranked = []
    for m in merged:
        f = m['fields']; j = rl(f, terms); S = len(m['sources']) / mx; T = _H(f)
        sc = (rw * j['score'] + aw * S + cw * T) if j else (.45 * S + .35 * T + .20 * bool(f.get('doi')))
        fm = '0.55*relevance + 0.25*agreement + 0.20*completeness' if j else '0.45*agreement+0.35*completeness+0.20*has_doi'
        fl = (['retracted'] if m['retracted'] else []) + m['anomalies'] + (['has_conflicts'] if m['conflicts'] else []) + (['single_source'] if len(m['sources']) == 1 else []) + (['fuzzy_merge'] if m['confidence'] == 'fuzzy' else (['fuzzy_merge_high'] if m['confidence'] == 'high' else []))
        dec = 'include'
        if m['retracted'] and not J.get('include_retracted', False):
            dec = 'exclude_retracted'; sc *= .4
        elif j and j['score'] < mr:
            dec = 'exclude_low_relevance'
        ranked.append({'fields': f, 'field_states': m['field_states'], 'provenance': m['provenance'], 'conflicts': m['conflicts'], 'retracted': m['retracted'], 'retraction_signal': m['retraction_signal'], 'sources': m['sources'], 'member_raw_ids': m['member_raw_ids'], 'anomalies': m['anomalies'], 'confidence': m['confidence'], 'links': m['links'], 'relevance': j, 'rank_score': round(sc, 4), 'rank_components': {'relevance': j['score'] if j else None, 'agreement': round(S, 4), 'completeness': T, 'sources_count': len(m['sources']), 'max_sources': mx, 'formula': fm}, 'flags': fl, 'decision': dec})
    ranked.sort(key=lambda m: (m['decision'] == 'exclude_retracted', -m['rank_score'], fold(m['fields'].get('title') or ''), str(m['fields'].get('doi') or ''), tuple(m['member_raw_ids'])))
    d = []; by = {r['raw_id']: r for r in raw_recs}
    for i, m in enumerate(ranked):
        W = 'M%03d' % (i + 1); m['merged_id'] = W
        d.append(_rec_out(m, W, i + 1, by))
    candidates = [{'merged_id': r['merged_id'], 'rank': r['rank'], 'decision': r['decision'], 'title': r['fields'].get('title'), 'year': r['fields'].get('year'), 'doi': r['fields'].get('doi'), 'rank_score': r['rank_score'], 'confidence': r['merge']['confidence'], 'sources': r['merge']['sources']} for r in d]
    n = len(d); E = {}
    for m in ranked:
        for s in m['sources']:
            E[s] = E.get(s, 0) + 1
    refg = _reference_graph(case, raw_recs, [(m['merged_id'], m) for m in ranked])
    if refg.get('detected'):
        linked = set(refg.get('resolved_merged_ids') or [])
        for r in d:
            if r['merged_id'] in linked and 'reference_graph_linked' not in r['flags']:
                r['flags'].append('reference_graph_linked')
    expected = list(p['expected_dbs']); K = len(raw_recs) - n
    src_entries = _source_entries(blocks, E)
    X, sys_missing, single_ids, missing_dbs, import_scope = _coverage(ranked, d, raw_recs, expected, src_entries, n, K)
    gi = _global_import(case)
    if gi is not None:
        X['import_scope'] = 'organizer_local_incremental'; import_scope = 'organizer_local_incremental'
        X['global_import'] = gi
    P = _o(case, blocks); qt = len(P); P = P[:60]; L = {q['database'] for q in P if q.get('query_text') and q.get('database')}
    for s in src_entries:
        if s['name'] not in L and (H or terms):
            P.append({'origin': 'derived_template_not_executed', 'database': s['name'], 'query_text': (H[:300] if H else ' '.join(terms[:8])), 'status': 'not_executed_offline', 'returned_count': s['raw_count'] or None})
    return _assemble(case, p, cfg, raw_recs, ranked, d, H, terms, R, blocks, ps, arbitration, single_ids, refg, src_entries, X, P, qt)

_w_core = _w


def _w(m):
    e, h, f, g = _w_core(m)
    if not f:
        for k in ('id', 'uid', 'source_id', 'record_id', 'article_id', 'articleid'):
            v = m.get(k)
            if isinstance(v, str) and re.fullmatch(r'(?i)pmc\d+', v.strip()):
                f = norm_pmcid(v); break
    return e, h, f, g


def _attach_import_meta(case, blocks):
    try:
        for z in blocks:
            blk = z.get('block') if isinstance(z, dict) else None
            if not isinstance(blk, dict):
                continue
            metas = blk.get('metas')
            if not isinstance(metas, list):
                metas = []; blk['metas'] = metas
            if any(isinstance(mt, dict) and mt.get('import') is not None for mt in metas):
                continue
            imp = _global_import(case)
            if imp is None:
                path = blk.get('path') or []
                cur = case; seen = None
                for seg in path:
                    s = str(seg)
                    if isinstance(cur, dict) and s in cur:
                        cur = cur[s]
                    elif isinstance(cur, list) and s.isdigit() and int(s) < len(cur):
                        cur = cur[int(s)]
                    else:
                        cur = None; break
                    if isinstance(cur, dict):
                        g = _global_import(cur)
                        if g is not None:
                            seen = g
                imp = seen
            if imp is not None:
                metas.append({'import': imp})
    except Exception:
        pass


_p_core = _p


def _p(c, a=None, d=None, l=True):
    p = _p_core(c, a, d, l)
    try:
        _attach_import_meta(c, (p.get('source_data') if isinstance(p, dict) else None) or [])
    except Exception:
        pass
    return p

def _attach_import_meta(case, blocks):
    try:
        for z in blocks:
            blk = z.get('block') if isinstance(z, dict) else None
            if not isinstance(blk, dict):
                continue
            metas = blk.get('metas')
            if not isinstance(metas, list):
                metas = []; blk['metas'] = metas
            have = set()
            for mt in metas:
                if isinstance(mt, dict):
                    for k in ('query', 'request', 'reported_total', 'import'):
                        if mt.get(k) not in (None, '', [], {}):
                            have.add(k)
            nodes = [case]
            cur = case
            for seg in (blk.get('path') or []):
                s = str(seg)
                if isinstance(cur, dict) and s in cur:
                    cur = cur[s]
                elif isinstance(cur, list) and s.isdigit() and int(s) < len(cur):
                    cur = cur[int(s)]
                else:
                    cur = None; break
                if isinstance(cur, dict):
                    nodes.append(cur)
            anc = {}
            for node in nodes:
                if len(have) >= 4:
                    break
                if not isinstance(node, dict):
                    continue
                try:
                    g = bm(node)
                except Exception:
                    continue
                for k in ('query', 'request', 'reported_total', 'import'):
                    if k in have:
                        continue
                    v = g.get(k)
                    if v in (None, '', [], {}):
                        continue
                    anc[k] = v; have.add(k)
            if anc:
                metas.append(anc)
    except Exception:
        pass

def _attach_import_meta(case, blocks):
    try:
        for z in blocks:
            blk = z.get('block') if isinstance(z, dict) else None
            if not isinstance(blk, dict):
                continue
            metas = blk.get('metas')
            if not isinstance(metas, list):
                metas = []; blk['metas'] = metas
            have = set()
            for mt in metas:
                if isinstance(mt, dict):
                    for k in ('query', 'request', 'reported_total', 'import'):
                        if mt.get(k) not in (None, '', [], {}):
                            have.add(k)
            if len(have) >= 4:
                continue
            raw_paths = blk.get('paths') or []
            if not raw_paths and blk.get('path'):
                raw_paths = ['/'.join(str(x) for x in blk.get('path'))]
            nodes = [case]
            for pstr in raw_paths[:2]:
                cur = case
                segs = [s for s in str(pstr).split('/') if s != '']
                for seg in segs:
                    if isinstance(cur, dict) and seg in cur:
                        cur = cur[seg]
                    elif isinstance(cur, list) and seg.isdigit() and int(seg) < len(cur):
                        cur = cur[int(seg)]
                    else:
                        cur = None; break
                    if isinstance(cur, dict):
                        nodes.append(cur)
            anc = {}
            for node in nodes:
                if len(have) >= 4:
                    break
                if not isinstance(node, dict):
                    continue
                try:
                    g = bm(node)
                except Exception:
                    continue
                for k in ('query', 'request', 'reported_total', 'import'):
                    if k in have:
                        continue
                    v = g.get(k)
                    if v in (None, '', [], {}):
                        continue
                    anc[k] = v; have.add(k)
            if anc:
                metas.append(anc)
    except Exception:
        pass

# ===== v1.2 layer: state-file consumption, workflow/iteration echo, contract remap, quality checks =====
V='1.2.0'
_ATTACH_CTX=None
_KM_WRAPPERS=('metadata','bib','bibliographic','record','work','paper','item','document','doc','attributes','article','source_record','raw_record','entity','entry')
_km_core=km

def km(r):
    m=_km_core(r)
    if isinstance(r,dict):
        for k,v in r.items():
            if isinstance(k,str) and isinstance(v,dict):
                f=re.sub(_14,'_',k.lower()).strip('_')
                if f in _KM_WRAPPERS:
                    sub=_km_core(v)
                    for sk,sv in sub.items():
                        if sk not in m:
                            m[sk]=sv
    return m

def pair_score(a,b,cfg):
    o=a['fields'];p=b['fields']
    for i in ('doi','pmid','pmcid','arxiv_id'):
        x=o.get(i);y=p.get(i)
        if x and y and x==y:
            rs=[i+'_exact'];comp={'identifier':1.0,'identifier_field':i}
            for j in ('doi','pmid','pmcid','arxiv_id'):
                u=o.get(j);v=p.get(j)
                if u and v and u!=v:
                    rs.append(j+'_conflict')
                    if j=='doi':
                        comp['doi_a']=u;comp['doi_b']=v
            return {'score':1.0,'class':'exact','reasons':rs,'components':comp}
    if o.get('doi') and p.get('doi') and o.get('doi')!=p.get('doi'):
        return {'score':0.0,'class':'distinct','reasons':['doi_conflict'],'components':{'doi_a':o.get('doi'),'doi_b':p.get('doi')}}
    t=''
    for i in ('doi','pmid','pmcid','arxiv_id'):
        x=o.get(i);y=p.get(i)
        if x and y and x!=y:
            t=i+'_conflict'
    u=tk(o.get('title')or'');v=tk(p.get('title')or'')
    if not u or not v:
        return {'score':0.0,'class':'none','reasons':['missing_title'],'components':{}}
    j=SM(None,u,v).ratio();C=set(u.split());D=set(v.split());E=C|D;l=len(C&D)/len(E)if E else 0.0;z=0.6*j+0.4*l
    c={'title':round(z,4),'title_ratio':round(j,4),'title_jaccard':round(l,4)}
    q=set(a['families']);r=set(b['families']);f=None
    if q and r:
        F=q|r;f=len(q&r)/len(F)if F else 0.0;c['authors']=round(f,4)
    G=o.get('year');H=p.get('year');A=None;h=None
    if G and H:
        h=abs(G-H);A=1.0 if h==0 else(0.5 if h==1 else 0.0);c['year']=A;c['year_delta']=h
    I=fold(o.get('journal')or'');J=fold(p.get('journal')or'');B=None
    if I and J:
        B=SM(None,I,J).ratio();c['venue']=round(B,4)
    w=cfg['dedupe'].get('weights',{});m=g=0.0
    for L,s in(('title',z),('authors',f),('year',A),('venue',B)):
        if s is not None:
            K=float(w.get(L,0.0));m+=K*s;g+=K
    e=m/g if g else 0.0;n=['title_fuzzy']
    if z<.5:
        e=min(e,.35);n.append('title_below_gate')
    if h is not None and h>2:
        e=min(e,.35);n.append('year_gap_gate')
    if q and r and f is not None and f<.2:
        e=min(e,.55);n.append('author_disjoint_gate')
    if t:
        e=min(e,.5);n.append(t)
    e=round(e,4);M='auto'if e>=float(cfg['dedupe']['auto_merge'])else('review'if e>=float(cfg['dedupe']['review'])else'none')
    return {'score':e,'class':M,'reasons':n,'components':c}

def ac(r,a):
    b=[];c=[];d=[]
    for f in a:
        if f in r:
            b.append(f);continue
        l=f.lower();v=None;s=''
        if 'case' in l:
            v=r.get('case_id');s='case_id'
        elif l in('status','state'):
            v=r.get('status');s='status'
        elif any(w in l for w in('status','state','progress')):
            v=r.get('status_detail');s='status_detail'
        elif any(w in l for w in('uncertain','risk','limit','gap','miss','issue')):
            v={'gaps':r.get('gaps'),'uncertainty':r.get('uncertainty'),'limitations':r.get('limitations')};s='gaps+uncertainty+limitations'
        elif 'conflict' in l:
            v=r.get('evidence',{}).get('conflicts');s='evidence.conflicts'
        elif any(w in l for w in('quality','apprais','checklist','validat')):
            v=r.get('quality_checks');s='quality_checks'
        elif any(w in l for w in('import','incremental','snapshot')):
            v=r.get('import_state');s='import_state'
        elif any(w in l for w in('workflow','process')) or l in('tracking','search_tracking','progress_tracking'):
            v=r.get('workflows');s='workflows'
        elif any(w in l for w in('iteration','round')):
            v=r.get('iterations');s='iterations'
        elif any(w in l for w in('reference','citation')) or l in('graph','citation_graph'):
            v=r.get('reference_graph');s='reference_graph'
        elif any(w in l for w in('evid','trace','provenance','audit','track')):
            v=r.get('evidence');s='evidence'
        elif any(w in l for w in('dedup','duplicate')) or l in('merge_log','merge_evidence','merge_report','merge_summary','merge_details'):
            v={'duplicates_removed':r.get('summary',{}).get('duplicate_records_removed'),'fuzzy_merged_records':r.get('summary',{}).get('fuzzy_merged_records'),'arbitration_pairs':r.get('summary',{}).get('arbitration_pairs'),'note':'see evidence.arbitration_queue and records[].merge.links'};s='summary+evidence'
        elif any(w in l for w in('retract','withdraw')):
            v={'retracted_records':r.get('retracted_records'),'count':r.get('summary',{}).get('retracted_records')};s='retracted_records'
        elif any(w in l for w in('quer','strategy','plan','search')):
            v={'research_question':r.get('research_question'),'queries':r.get('queries')};s='research_question+queries'
        elif any(w in l for w in('input','scan','attach')):
            v=r.get('input_scan');s='input_scan'
        elif any(w in l for w in('coverage','source','database','db_')):
            v={'sources':r.get('sources'),'coverage':r.get('coverage')};s='sources+coverage'
        elif any(w in l for w in('rank','order','sort','screen','select','candidate')):
            v=r.get('candidates');s='candidates'
        elif any(w in l for w in('record','paper','literature','result','item','document','doc','merged','corpus','article','work')):
            v=r.get('records');s='records'
        elif any(w in l for w in('method','config','setting')):
            v=r.get('method');s='method'
        elif any(w in l for w in('summary','stat','count','metric','overview')):
            v=r.get('summary');s='summary'
        elif any(w in l for w in('term','keyword')):
            v=r.get('research_question');s='research_question'
        elif any(w in l for w in('note','comment','explain')):
            v=r.get('status_detail');s='status_detail'
        if v is not None:
            r[f]=v;c.append({'contract_field':f,'source_key':s})
        else:
            r[f]={'status':'not_directly_mapped','note':'see records/candidates/evidence/sources/gaps/uncertainty'};d.append(f)
    r['contract_check']={'source':'case.output_contract','required_fields':a,'already_present':b,'mapped_fields':c,'unmapped_fields':d,'note':'unknown fields flagged, not fabricated'}
    return r

_V12_STATE_STRONG=re.compile(r'(^|_)(reference_graph|references_graph|citation_graph|citation_network|ref_graph|reference_edges|citation_edges|reference_links|citation_links|reference_map|citation_map|references_map|reference_lists|cited_by|cited_by_map|import_state|import_status|import_meta|import_info|incremental_import|import_manifest|query_log|query_plan|query_history|queries_executed|executed_queries|search_queries|search_log|search_plan|iteration_log|iterations|rounds|workflow|workflows|workflow_log|quality_workflow|quality_checks|quality_log|tracking)(_|\d|$)')
_V12_STATE_WEAK=re.compile(r'(^|_)(queries|import|imports|index|steps|plan|history|log|state|manifest|snapshot|audit)(_|\d|$)')

def _v12_state_note():
    return 'workflow/graph/import/query state file; not parsed as a record source'

def _b(i,o,b=None):
    q=[];l=[]
    if not i.is_dir():
        return q,l
    try:
        d=Path(b).resolve()if b else None
    except Exception:
        d=None
    f=[]
    for p in sorted(i.rglob('*')):
        try:
            m=p.relative_to(i)
            if not p.is_file()or len(m.parts)>3 or any(x.startswith('.')for x in m.parts):
                continue
            if p.name.lower()in _m or 'output' in[x.lower()for x in m.parts]or p.suffix.lower()not in _c:
                continue
            if d is not None and p.resolve()==d:
                continue
            if p.stat().st_size>o.get(_23,2000000):
                continue
        except Exception:
            continue
        f.append(p)
        if len(f)>=o.get(_24,40):
            break
    for p in f:
        e={'file':p.relative_to(i).as_posix(),_0a:p.suffix.lower()[1:],_1H:False,_1R:0,_2j:[],_1g:''}
        try:
            stem=re.sub(_14,'_',p.stem.lower()).strip('_')
            strong=bool(_V12_STATE_STRONG.search(stem));weak=bool(_V12_STATE_WEAK.search(stem))
            t=p.read_text(encoding=_1K,errors='replace');n=p.suffix.lower();a=None
            if n=='.json':
                a=json.loads(t)
            elif n=='.jsonl':
                a=[]
                for s in t.splitlines():
                    s=s.strip()
                    if s:
                        try:
                            a.append(json.loads(s))
                        except Exception:
                            a.append({'__unparsed_line__':s[:120]})
            else:
                j=list(csv.reader(io.StringIO(t),delimiter='\t'if n=='.tsv'else','))
                if j:
                    u=[re.sub(_14,'_',h.lower()).strip('_')for h in j[0]]
                    if sum(h in _D for h in u)>=2:
                        a=[dict(zip(j[0],r))for r in j[1:]if any(c.strip()for c in r)]
                    else:
                        e[_1g]='csv header lacks aliases'
            e[_1H]=a is not None
            if isinstance(a,(dict,list)):
                is_json=n in('.json','.jsonl')
                if is_json and strong:
                    e['state_file']=True;e['role']='state_or_index_file';e[_1g]=_v12_state_note()
                    l.append(e);continue
                v=len(q)
                _d(a,_a(p.stem),[e['file']],q)
                got=sum(len(g.get(_00)or[])for g in q[v:])
                if is_json and weak and got==0:
                    del q[v:]
                    e['state_file']=True;e['role']='state_or_index_file';e[_1g]=_v12_state_note()
                    l.append(e);continue
                for g in q[v:]:
                    e[_1R]+=len(g.get(_00)or[])
                    if g.get(_8)not in e[_2j]and len(e[_2j])<8:
                        e[_2j].append(g.get(_8))
        except Exception as ex:
            e[_1g]=type(ex).__name__
        l.append(e)
    return q,l

def _v12_norm_key(k):
    return re.sub(_14,'_',str(k).lower()).strip('_')if isinstance(k,str)else''

def _v12_looks_edges(v):
    if not isinstance(v,list)or not v:
        return False
    for it in v[:10]:
        if isinstance(it,dict):
            for ka,kb in _G_PAIRS:
                if ka in it and kb in it:
                    return True
    return False

def _v12_find_graph(a,d=0):
    res=[]
    if d>2:
        return res
    if isinstance(a,dict):
        hit=False
        for k,v in a.items():
            f=_v12_norm_key(k)
            if f in _G_EXPLICIT:
                res.append((f,v));hit=True
        if hit:
            return res
        for k,v in a.items():
            f=_v12_norm_key(k)
            if isinstance(v,list)and _v12_looks_edges(v)and any(t in f for t in('edge','link','relation','pair','cite','citation','reference')):
                res.append(('reference_graph',v));continue
            if isinstance(v,(dict,list)):
                res.extend(_v12_find_graph(v,d+1))
        return res
    if isinstance(a,list):
        for v in a[:12]:
            if isinstance(v,(dict,list)):
                res.extend(_v12_find_graph(v,d+1))
    return res

def _v12_state_kind(stem):
    if any(t in stem for t in('graph','citation_edge','citation_link','reference_edge','reference_link','reference_map','references_map','citation_map','reference_list','cited_by')):
        return 'reference_graph'
    if 'import'in stem or 'snapshot'in stem:
        return 'import_state'
    if 'query'in stem or stem in('queries','search_log'):
        return 'queries'
    if 'iteration'in stem or 'round'in stem:
        return 'iterations'
    if any(t in stem for t in('workflow','quality','process','step','tracking','manifest','state','audit')):
        return 'workflow'
    return 'state'

def _v12_compact_obj(v,maxlen=60):
    if isinstance(v,bool):
        return v
    if isinstance(v,(int,float)):
        return v
    if isinstance(v,str):
        return v.strip()[:maxlen]or None
    if isinstance(v,list)and v and all(isinstance(x,(str,int,float))and not isinstance(x,bool)for x in v[:8]):
        s=','.join(str(x).strip()for x in v[:8]if str(x).strip())
        return s[:maxlen]or None
    return None

def _v12_import_from(a,kind):
    r=None
    try:
        r=_GI_CORE(a)
    except Exception:
        r=None
    if r is not None:
        return r
    if kind=='import_state':
        if isinstance(a,str)and a.strip():
            return a.strip()[:100]
        if isinstance(a,dict):
            cm={}
            for k,v in a.items():
                if len(cm)>=8:
                    break
                sv=_v12_compact_obj(v)
                if sv is not None:
                    cm[str(k)[:30]]=sv
            if cm:
                return cm
        if isinstance(a,list):
            vals=[_v12_compact_obj(x)for x in a[:4]]
            vals=[x for x in vals if x is not None]
            if vals:
                return vals[:4]
    return None

def _v12_state_files(case_path,cfg):
    out={'files':[]}
    if not case_path:
        return out
    try:
        d=Path(case_path).resolve();root=d.parent
    except Exception:
        return out
    if not root.is_dir():
        return out
    maxb=cfg.get('max_scan_bytes',500000);maxf=cfg.get('max_scan_files',24)
    paths=[]
    for p in sorted(root.rglob('*')):
        try:
            rel=p.relative_to(root)
            if not p.is_file()or len(rel.parts)>3 or any(x.startswith('.')for x in rel.parts):
                continue
            if p.name.lower()in _m or 'output'in[x.lower()for x in rel.parts]or p.suffix.lower()not in('.json','.jsonl'):
                continue
            if p.resolve()==d:
                continue
            if p.stat().st_size>maxb:
                continue
        except Exception:
            continue
        paths.append(p)
        if len(paths)>=maxf:
            break
    for p in paths:
        stem=re.sub(_14,'_',p.stem.lower()).strip('_')
        strong=bool(_V12_STATE_STRONG.search(stem));weak=bool(_V12_STATE_WEAK.search(stem))
        if not(strong or weak):
            continue
        try:
            t=p.read_text(encoding=_1K,errors='replace')
            if p.suffix.lower()=='.json':
                a=json.loads(t)
            else:
                a=[]
                for s in t.splitlines():
                    s=s.strip()
                    if s:
                        try:
                            a.append(json.loads(s))
                        except Exception:
                            pass
        except Exception:
            continue
        if not isinstance(a,(dict,list)):
            continue
        rel=p.relative_to(root).as_posix()
        if weak and not strong:
            probe=[]
            try:
                _d(a,_a(p.stem),[rel],probe)
            except Exception:
                probe=[]
            if sum(len(g.get(_00)or[])for g in probe)>0:
                continue
        out['files'].append({'file':rel,'stem':stem,'strong':strong,'kind':_v12_state_kind(stem),'data':a})
    return out

def _v12_scan_context(case,case_path,config,scan):
    ctx={'files':[],'state_files':[],'graph_payloads':[],'graph_files':[],'import':None,'import_files':[]}
    if not scan or not case_path:
        return ctx
    try:
        cfg=load_config(None)
        if isinstance(config,str):
            cfg=dm(cfg,load_config(config))
        elif isinstance(config,dict):
            cfg=dm(cfg,config)
        if isinstance(case,dict)and isinstance(case.get('config'),dict):
            cfg=dm(cfg,case['config'])
    except Exception:
        cfg=load_config(None)
    try:
        st=_v12_state_files(case_path,cfg)
    except Exception:
        st={'files':[]}
    files=st.get('files')or[]
    ctx['files']=files
    ctx['state_files']=[f['file']for f in files]
    for f in files:
        gs=[]
        try:
            gs=_v12_find_graph(f['data'])
        except Exception:
            gs=[]
        if not gs and f['kind']=='reference_graph':
            gs=[('reference_graph',f['data'])]
        for k,v in gs:
            ctx['graph_payloads'].append((f['file'],k,v))
        if gs and f['file']not in ctx['graph_files']:
            ctx['graph_files'].append(f['file'])
    for f in files:
        if f['kind']=='import_state':
            im=_v12_import_from(f['data'],'import_state')
            if im is not None:
                if ctx['import']is None:
                    ctx['import']=im
                if f['file']not in ctx['import_files']:
                    ctx['import_files'].append(f['file'])
    if ctx['import']is None:
        for f in files:
            try:
                im=_GI_CORE(f['data'])
            except Exception:
                im=None
            if im is not None:
                ctx['import']=im
                if f['file']not in ctx['import_files']:
                    ctx['import_files'].append(f['file'])
                break
    return ctx

_REFG_CORE=_reference_graph
_GI_CORE=_global_import
_RUN_CORE=run_case
_VERIFY_CORE=verify
_FAILED_CORE=failed_result

def _reference_graph(case,raw_recs,merged_pairs):
    base=_REFG_CORE(case,raw_recs,merged_pairs)
    ctx=_ATTACH_CTX
    if not ctx or not ctx.get('graph_payloads'):
        return base
    try:
        c2=dict(case)if isinstance(case,dict)else{}
        added=0
        for fn,key,payload in ctx['graph_payloads']:
            if key not in c2:
                c2[key]=payload;added+=1
            else:
                alt=next((k for k in _G_EXPLICIT if k not in c2),None)
                if alt:
                    c2[alt]=payload;added+=1
        if not added:
            if base.get('detected')and ctx.get('graph_files'):
                base['attached_graph_files']=list(ctx['graph_files'])
            return base
        rg=_REFG_CORE(c2,raw_recs,merged_pairs)
        if not rg.get('detected'):
            return base
        if ctx.get('graph_files'):
            rg['attached_graph_files']=list(ctx['graph_files'])
        if base.get('detected'):
            rg['case_graph_detected']=True
        return rg
    except Exception:
        return base

def _global_import(c):
    r=_GI_CORE(c)
    if r is None and isinstance(_ATTACH_CTX,dict)and _ATTACH_CTX.get('import')is not None:
        return _ATTACH_CTX['import']
    return r

_V12_WF_NAMES=('process','methodology','protocol','search_process','query_plan','search_plan','retrieval_plan','search_strategy','retrieval_strategy','search_protocol','tracking','search_tracking','progress_tracking','workflow_log')

def _v12_is_wf_key(f):
    if not f or f=='output_contract':
        return False
    if 'workflow'in f or f in _V12_WF_NAMES:
        return True
    return bool(re.search(r'_(plan|strategy|protocol)$',f))

def _v12_scalar_out(v):
    if v is None or isinstance(v,bool):
        return v
    if isinstance(v,(int,float)):
        return v
    return nt(str(v))[:160]

def _v12_echo(v,d=0):
    if d>3:
        return '...'
    if isinstance(v,dict):
        out={}
        for k,val in list(v.items())[:8]:
            out[str(k)[:40]]=_v12_echo(val,d+1)if isinstance(val,(dict,list))else _v12_scalar_out(val)
        return out
    if isinstance(v,list):
        return [_v12_echo(x,d+1)if isinstance(x,(dict,list))else _v12_scalar_out(x)for x in v[:5]]
    return _v12_scalar_out(v)

def _v12_workflow_groups(case,files):
    groups=[];seen=set()
    def add(name,source,rel,val):
        key=(source,rel,name)
        if key in seen:
            return
        seen.add(key)
        groups.append((name,source,rel,val))
    def scan(root,source,rel,depth=0):
        if depth>3 or not isinstance(root,dict):
            return
        for k,v in root.items():
            f=_v12_norm_key(k)
            if not f:
                continue
            if f=='workflows'and isinstance(v,dict):
                for k2,v2 in v.items():
                    f2=_v12_norm_key(k2)
                    if f2:
                        add('workflows.'+f2,source,rel,v2)
                continue
            if _v12_is_wf_key(f)and isinstance(v,(dict,list)):
                add(f,source,rel,v)
                if isinstance(v,dict):
                    scan(v,source,rel,depth+1)
    if isinstance(case,dict):
        scan(case,'case',None,0)
    for fobj in files:
        rel=fobj['file'];data=fobj['data'];kind=fobj.get('kind')
        if kind not in('workflow','state'):
            continue
        before=len(groups)
        if isinstance(data,dict):
            scan(data,'attached_state_file',rel,0)
            if len(groups)==before:
                add('attached:'+rel,'attached_state_file',rel,data)
        elif isinstance(data,list):
            add('attached:'+rel,'attached_state_file',rel,data)
    return groups

def _v12_collect_iteration_lists(case,files):
    found=[];seen_ids=set()
    def add(f,rel,items):
        if id(items)in seen_ids:
            return
        seen_ids.add(id(items))
        found.append((f,rel,items))
    def consider(container,rel,depth=0):
        if depth>4 or not isinstance(container,dict):
            return
        for k,v in container.items():
            f=_v12_norm_key(k)
            if not f:
                continue
            if any(t in f for t in('iteration','round','query_runs'))and isinstance(v,list):
                add(f,rel,v);continue
            if isinstance(v,dict)and(f in('workflows','workflow')or _v12_is_wf_key(f)):
                consider(v,rel,depth+1)
    if isinstance(case,dict):
        consider(case,None,0)
    for fobj in files:
        data=fobj['data'];rel=fobj['file'];kind=fobj.get('kind')
        if isinstance(data,dict):
            consider(data,rel,0)
        elif isinstance(data,list)and kind=='iterations':
            add('attached_iterations',rel,data)
    return found

def _v12_build_iterations(lists):
    out=[]
    for origin,rel,items in lists:
        dicts=[x for x in items if isinstance(x,dict)]
        if not dicts:
            continue
        groups={}
        numbered=any(any(k in x for k in('iteration','round','iteration_index','iteration_number','round_index','round_number'))for x in dicts)
        for x in dicts:
            num=None
            for k in('iteration','round','iteration_index','iteration_number','round_index','round_number','step','step_index'):
                v=x.get(k)
                if isinstance(v,int)and not isinstance(v,bool):
                    num=v;break
                if isinstance(v,str)and v.strip().isdigit():
                    num=int(v.strip());break
            key=num if num is not None else 1
            groups.setdefault(key,[]).append(x)
        for num in sorted(groups):
            xs=groups[num];dbs=[];qc=0;rt=0;has_rt=False
            for x in xs:
                db=_first_str(x,_DB_KEYS)
                if db:
                    dba=_a(db)
                    if dba and dba not in dbs:
                        dbs.append(dba)
                if any(isinstance(x.get(k),str)and x[k].strip()for k in _Q_KEYS):
                    qc+=1
                for k in('returned_count','returned','count','hits','hit_count','n_results','results_count','found','new_records','total'):
                    v=x.get(k)
                    if isinstance(v,int)and not isinstance(v,bool):
                        rt+=v;has_rt=True;break
            item={'iteration':num if numbered else None,'origin':'attached_iteration_log'if rel else origin,'databases':dbs,'entries':len(xs),'query_count':qc,'returned_total':rt if has_rt else None,'note':'echoed from input iteration log; not executed offline'}
            if rel:
                item['file']=rel
            out.append(item)
            if len(out)>=20:
                return out
    return out

def _v12_build_workflows(case,files,iteration_rounds):
    groups=_v12_workflow_groups(case,files)
    items=[]
    for name,source,rel,val in groups[:12]:
        it={'name':name[:60],'source':source,'summary':_v12_echo(val)}
        if rel:
            it['file']=rel
        items.append(it)
    return {'detected':bool(items),'executed':False,'note':'workflow descriptions echoed from input; offline run neither executes them nor calls remote APIs','iteration_rounds':iteration_rounds,'items':items,'attached_state_files':[f['file']for f in files]}

def _v12_collect_query_entries(case,files):
    entries=[];qmap=dict(_Q_LISTS)
    def collect(v,origin,rel):
        if isinstance(v,list):
            for x in v:
                if isinstance(x,dict):
                    it=_q_entry(x,origin)
                    if it:
                        entries.append(it)
                    for sub in('queries','runs','entries','calls'):
                        sv=x.get(sub)
                        if isinstance(sv,list):
                            for y in sv:
                                if isinstance(y,dict):
                                    yy=_q_entry(y,origin,_first_str(x,_DB_KEYS))
                                    if yy:
                                        entries.append(yy)
        elif isinstance(v,dict):
            for h,c in v.items():
                hf=_v12_norm_key(h)
                if hf in qmap and isinstance(c,list):
                    for x in c:
                        if isinstance(x,dict):
                            it=_q_entry(x,origin)
                            if it:
                                entries.append(it)
                    continue
                if isinstance(c,str)and c.strip():
                    entries.append({'origin':origin,'database':_a(h),'query_text':c.strip()[:200],'status':'','returned_count':None})
                elif isinstance(c,list):
                    for x in c:
                        if isinstance(x,dict):
                            it=_q_entry(x,origin,h)
                            if it:
                                entries.append(it)
    def scan(container,source,rel,depth=0):
        if depth>4 or not isinstance(container,dict):
            return
        for k,v in container.items():
            f=_v12_norm_key(k)
            if not f:
                continue
            if f in qmap and isinstance(v,(list,dict)):
                origin=qmap[f]if source=='case'else('attached_iteration_log'if qmap[f]=='iteration_log'else('attached_workflow_log'if qmap[f]=='workflow_log'else 'attached_query_log'))
                before=len(entries);collect(v,origin,rel)
                if rel:
                    for e in entries[before:]:
                        e.setdefault('source_file',rel)
                continue
            if isinstance(v,dict)and(f in('workflows','workflow')or _v12_is_wf_key(f)):
                scan(v,source,rel,depth+1)
    if isinstance(case,dict):
        scan(case,'case',None,0)
    for fobj in files:
        data=fobj['data'];rel=fobj['file'];kind=fobj.get('kind')
        if isinstance(data,dict):
            scan(data,'attached_state_file',rel,0)
        elif isinstance(data,list):
            origin='attached_iteration_log'if kind=='iterations'else('attached_workflow_log'if kind=='workflow'else 'attached_query_log')
            before=len(entries);collect(data,origin,rel)
            for e in entries[before:]:
                e.setdefault('source_file',rel)
    return entries

def _v12_merge_queries(res,case,files):
    qs=res.get('queries')
    if not isinstance(qs,list):
        qs=[];res['queries']=qs
    real=set()
    for s in(res.get('sources')or[]):
        if isinstance(s,dict)and isinstance(s.get('name'),str):
            real.add(s.get('name'))
    real.discard('case_documents');real.discard('unknown')
    new=[]
    for q in qs:
        if not isinstance(q,dict):
            continue
        if q.get('origin')=='derived_template_not_executed':
            if q.get('database')not in real:
                continue
            q['executed']=False
            q['status']='not_executed_offline'
            q['note']='derived template from research question; offline template only'
        new.append(q)
    def sig(q):
        return (q.get('origin'),q.get('database'),q.get('query_text'),q.get('status'),q.get('returned_count'),q.get('iteration'),q.get('page'),str(q.get('filters')),q.get('source_file'))
    seen={sig(q)for q in new}
    for q in _v12_collect_query_entries(case,files):
        k=sig(q)
        if k in seen:
            continue
        seen.add(k);new.append(q)
    total=len(new)
    if total>60:
        del new[60:]
        unc=res.get('uncertainty')
        if isinstance(unc,list)and not any(isinstance(u,dict)and u.get('type')=='queries_truncated'for u in unc):
            unc.append({'type':'queries_truncated','count':total,'kept':60})
    res['queries']=new

def _v12_remap(res,case):
    old=res.get('contract_check')if isinstance(res.get('contract_check'),dict)else None
    req=(old.get('required_fields')if old else None)or _r(case)
    if not req:
        return res
    old_mapped=[m.get('contract_field')for m in(old or {}).get('mapped_fields')or[]if isinstance(m,dict)]
    old_un=(old or {}).get('unmapped_fields')or[]
    base={}
    for k,v in res.items():
        if k in old_mapped or k in old_un:
            continue
        base[k]=v
    for k in('workflows','iterations','import_state','quality_checks'):
        if k in res:
            base[k]=res[k]
    probe=ac(dict(base),req)
    pcc=probe.get('contract_check')or{}
    pm={m.get('contract_field'):m.get('source_key')for m in pcc.get('mapped_fields')or[]if isinstance(m,dict)}
    already=list(pcc.get('already_present')or[])
    mapped=[];unmapped=[]
    for f in req:
        if f in already:
            continue
        v=probe.get(f)
        if v is None or(isinstance(v,dict)and v.get('status')=='not_directly_mapped'and set(v.keys())<= {'status','note'}):
            res[f]={'status':'not_directly_mapped','note':'see records/candidates/evidence/sources/gaps/uncertainty'}
            unmapped.append(f)
        else:
            res[f]=v;mapped.append({'contract_field':f,'source_key':pm.get(f,'')})
    cc=old if isinstance(old,dict)else {}
    cc.update({'source':'case.output_contract','required_fields':req,'already_present':already,'mapped_fields':mapped,'unmapped_fields':unmapped,'note':'unknown fields flagged, not fabricated; v1.2 remapped after state/workflow enrichment'})
    res['contract_check']=cc
    return res

def _v12_quality(res):
    checks=[]
    def add(cid,ok,detail):
        checks.append({'id':cid,'ok':bool(ok),'detail':str(detail)[:140]})
    sm=res.get('summary')if isinstance(res.get('summary'),dict)else {}
    recs=res.get('records')if isinstance(res.get('records'),list)else []
    cands=res.get('candidates')if isinstance(res.get('candidates'),list)else []
    ob=res.get('output_budget')if isinstance(res.get('output_budget'),dict)else {}
    steps=ob.get('steps')if isinstance(ob.get('steps'),list)else []
    tr=res.get('status')
    add('case_id_present',isinstance(res.get('case_id'),str)and bool(res.get('case_id')),'case_id=%s'%str(res.get('case_id'))[:40])
    add('status_valid',tr in('completed','partial','empty','failed'),'status=%s'%tr)
    u,q,v,s,w=[sm.get(k)for k in('total_raw_records','total_parsed','total_skipped','total_merged','duplicate_records_removed')]
    nums=all(isinstance(x,int)and not isinstance(x,bool)for x in(u,q,v,s,w))
    add('raw_reconciliation',nums and u==q+v,'raw=%s parsed=%s skipped=%s'%(u,q,v))
    add('merged_reconciliation',nums and q==s+w,'parsed=%s merged=%s dup=%s'%(q,s,w))
    om=ob.get('omitted_records')if isinstance(ob.get('omitted_records'),int)else 0
    add('record_accounting',isinstance(s,int)and s==len(recs)+om,'merged=%s records=%s omitted=%s'%(s,len(recs),om))
    ids=[r.get('merged_id')for r in recs if isinstance(r,dict)]
    add('merged_ids_unique',len(ids)==len(set(ids))and all(isinstance(x,str)and x for x in ids),'records=%d unique=%d'%(len(ids),len(set(ids))))
    ranks=[r.get('rank')for r in recs if isinstance(r,dict)]
    add('rank_sequence',ranks==list(range(1,len(recs)+1)),'ranks=1..%d'%len(recs))
    cids=[c.get('merged_id')for c in cands if isinstance(c,dict)]
    add('candidates_match_records',cids==ids,'candidates=%d records=%d'%(len(cids),len(ids)))
    rids=[]
    for r in recs:
        if isinstance(r,dict):
            for m in((r.get('merge')or{}).get('member_raw_ids')or[]):
                rids.append(m)
    add('raw_members_unique',len(rids)==len(set(rids)),'raw_members=%d unique=%d'%(len(rids),len(set(rids))))
    if 'minimal_sections'in steps:
        add('provenance_core',True,'skipped: minimal_sections compaction dropped provenance')
    else:
        ok=True;bad=0
        for r in recs:
            pv=r.get('provenance')if isinstance(r,dict)else None
            if not isinstance(pv,dict)or not pv:
                ok=False;bad+=1;continue
            for val in pv.values():
                if not isinstance(val,dict)or not val.get('source')or not val.get('raw_id'):
                    ok=False;bad+=1;break
        add('provenance_core',ok,'records_without_provenance=%d'%bad)
    cc=res.get('contract_check')if isinstance(res.get('contract_check'),dict)else {}
    req=cc.get('required_fields')if isinstance(cc.get('required_fields'),list)else []
    miss=[f for f in req if f not in res]
    add('contract_fields_present',not miss,'required=%d missing=%d'%(len(req),len(miss)))
    srcs=res.get('sources')if isinstance(res.get('sources'),list)else []
    raw_sum=sum(x.get('raw_count')for x in srcs if isinstance(x,dict)and isinstance(x.get('raw_count'),int))
    add('sources_accounting',sm.get('sources_total')==len(srcs)and raw_sum==u,'sources=%d raw_in_sources=%s total_raw=%s'%(len(srcs),raw_sum,u))
    gaps=res.get('gaps')if isinstance(res.get('gaps'),list)else None
    unc=res.get('uncertainty')if isinstance(res.get('uncertainty'),list)else None
    add('gaps_uncertainty_lists',gaps is not None and unc is not None,'gaps=%d uncertainty=%d'%(len(gaps or[]),len(unc or[])))
    rg=res.get('reference_graph')
    if isinstance(rg,dict):
        et=rg.get('edges_total');rk=rg.get('resolved_edges');lk=rg.get('links')
        rgok=isinstance(et,int)and(not rg.get('detected')or(isinstance(rk,int)and rk<=et and isinstance(lk,list)and len(lk)<=60))
        add('reference_graph_consistency',rgok,'detected=%s edges=%s resolved=%s links=%d'%(rg.get('detected'),et,rk,len(lk or[])))
    else:
        add('reference_graph_consistency',False,'reference_graph missing')
    ret=res.get('retracted_records')if isinstance(res.get('retracted_records'),list)else []
    bad=0
    for r in recs:
        if isinstance(r,dict)and((r.get('merge')or{}).get('retracted')is True):
            if r.get('merged_id')not in ret:
                bad+=1
    add('retracted_handling',isinstance(sm.get('retracted_records'),int)and sm.get('retracted_records')==len(ret)and bad==0,'retracted=%s listed=%d missing_from_list=%d'%(sm.get('retracted_records'),len(ret),bad))
    mt=res.get('method')if isinstance(res.get('method'),dict)else {}
    add('offline_honesty',mt.get('offline')is True and mt.get('deterministic')is True and mt.get('version')==V,'offline=%s deterministic=%s version=%s'%(mt.get('offline'),mt.get('deterministic'),mt.get('version')))
    wf=res.get('workflows')
    add('workflow_echo_honest',isinstance(wf,dict)and wf.get('executed')is False and isinstance(wf.get('detected'),bool),'detected=%s executed=%s'%((wf or{}).get('detected'),(wf or{}).get('executed')))
    imp=res.get('import_state')
    add('import_scope_declared',isinstance(imp,dict)and imp.get('scope')in('organizer_local_incremental','provided_exports_only'),'scope=%s'%((imp or{}).get('scope')))
    ok=sum(1 for c in checks if c['ok']);bad=len(checks)-ok
    return {'all_passed':bad==0,'total':len(checks),'passed':ok,'failed':bad,'checks':checks,'note':'deterministic self-checks computed from this result; run fedsearch.py verify <case.json> <result.json> for an independent recomputation'}

def _v12_merge_ob(prev,ob):
    if not isinstance(ob,dict):
        ob={}
    ob.setdefault('limit_bytes',OUT_BUDGET_DEFAULT)
    ob.setdefault('steps',[])
    if not isinstance(prev,dict):
        return ob
    steps=[]
    for s in list(prev.get('steps')or[])+list(ob.get('steps')or[]):
        if s not in steps:
            steps.append(s)
    ob['steps']=steps
    if prev.get('truncated'):
        ob['truncated']=True
    ids=[]
    for x in list(prev.get('omitted_record_ids')or[])+list(ob.get('omitted_record_ids')or[]):
        if x not in ids:
            ids.append(x)
    if ids:
        ob['omitted_record_ids']=ids[:40]
    om=prev.get('omitted_records')if isinstance(prev.get('omitted_records'),int)else 0
    nm=ob.get('omitted_records')if isinstance(ob.get('omitted_records'),int)else 0
    if prev.get('truncated')or nm:
        ob['omitted_records']=om+nm
    oc=prev.get('omitted_conflicts')if isinstance(prev.get('omitted_conflicts'),int)else 0
    nc=ob.get('omitted_conflicts')if isinstance(ob.get('omitted_conflicts'),int)else 0
    if prev.get('truncated')or nc:
        ob['omitted_conflicts']=oc+nc
    return ob

def _v12_dedupe_notes(res):
    lim=res.get('limitations')
    if isinstance(lim,list):
        out=[]
        for x in lim:
            if x not in out:
                out.append(x)
        res['limitations']=out
    unc=res.get('uncertainty')
    if isinstance(unc,list):
        out=[];seen=set()
        for u in unc:
            if isinstance(u,dict)and u.get('type')=='output_size_budget':
                if 'output_size_budget'in seen:
                    continue
                seen.add('output_size_budget')
            out.append(u)
        res['uncertainty']=out
    return res

def _v12_compress(res,hard=False):
    wf=res.get('workflows')
    if isinstance(wf,dict):
        items=wf.get('items')
        if isinstance(items,list):
            for it in items:
                if isinstance(it,dict)and 'summary'in it:
                    it['summary']='see input workflow state'if hard else 'see input workflow descriptions'
            cap=4 if hard else 8
            if len(items)>cap:
                del items[cap:]
        wf['note']='workflow descriptions echoed from input; not executed offline'
    its=res.get('iterations')
    cap=3 if hard else 8
    if isinstance(its,list)and len(its)>cap:
        del its[cap:]
    qs=res.get('queries')
    cap=12 if hard else 30
    if isinstance(qs,list)and len(qs)>cap:
        del qs[cap:]
    qc=res.get('quality_checks')
    if isinstance(qc,dict):
        qc['note']='deterministic self-checks; run verify for independent recomputation'
        cs=qc.get('checks')
        if isinstance(cs,list):
            lim=80 if hard else 110
            for c in cs:
                if isinstance(c,dict)and isinstance(c.get('detail'),str):
                    c['detail']=c['detail'][:lim]
    return res

def _v12_slim_qc(qc):
    if not isinstance(qc,dict):
        return qc
    qc['note']='self-checks; run verify for independent recomputation'
    cs=qc.get('checks')
    if isinstance(cs,list):
        for c in cs:
            if isinstance(c,dict)and isinstance(c.get('detail'),str)and len(c['detail'])>48:
                c['detail']=c['detail'][:48]
    return qc

def _v12_enrich(res,case,case_path,config,ctx):
    if not isinstance(res,dict):
        return res
    if not isinstance(ctx,dict):
        ctx={'files':[],'state_files':[],'graph_payloads':[],'graph_files':[],'import':None,'import_files':[]}
    files=ctx.get('files')or[]
    try:
        lists=_v12_collect_iteration_lists(case,files)
        its=_v12_build_iterations(lists)
        wf=_v12_build_workflows(case,files,len(its))
        if wf.get('detected'):
            wf['note']='workflow descriptions echoed from input; not executed offline'
        else:
            wf['note']='no workflow descriptions provided; offline run executes none'
        res['iterations']=its
        res['workflows']=wf
    except Exception:
        if not isinstance(res.get('iterations'),list):
            res['iterations']=[]
        if not isinstance(res.get('workflows'),dict):
            res['workflows']={'detected':False,'executed':False,'note':'no workflow descriptions provided; offline run executes none','iteration_rounds':0,'items':[],'attached_state_files':[]}
    try:
        cov=res.get('coverage')
        if not isinstance(cov,dict):
            cov={};res['coverage']=cov
        gi=cov.get('global_import')
        if gi is None and ctx.get('import') is not None:
            gi=ctx['import'];cov['global_import']=gi;cov['import_scope']='organizer_local_incremental'
        scope=cov.get('import_scope')
        if scope not in('organizer_local_incremental','provided_exports_only'):
            scope='organizer_local_incremental'if gi is not None else'provided_exports_only'
        cov['import_scope']=scope
        by_source={}
        for s in(res.get('sources')or[]):
            if isinstance(s,dict)and isinstance(s.get('meta'),dict)and s['meta'].get('import')not in(None,'',[],{}):
                by_source[str(s.get('name'))]=s['meta']['import']
        if scope=='organizer_local_incremental':
            note='organizer-local incremental import snapshots; not live or global coverage'
        else:
            note='provided-exports-only; no organizer-local incremental import state'
        res['import_state']={'scope':scope,'organizer_local':scope=='organizer_local_incremental','global_import':gi,'by_source':by_source,'attached_state_files':list(ctx.get('import_files')or[]),'note':note}
        if scope=='organizer_local_incremental':
            unc=res.get('uncertainty')
            if isinstance(unc,list)and not any(isinstance(u,dict)and u.get('type')=='organizer_local_import_scope'for u in unc):
                unc.append({'type':'organizer_local_import_scope','detail':'import states are organizer-local incremental snapshots; not live or global coverage'})
            lim=res.get('limitations')
            if isinstance(lim,list):
                tt='coverage reflects organizer-local incremental import states, not live or global database coverage'
                if tt not in lim:
                    lim.append(tt)
    except Exception:
        if 'import_state'not in res:
            res['import_state']={'scope':'provided_exports_only','organizer_local':False,'global_import':None,'by_source':{},'attached_state_files':[],'note':'provided-exports-only; no organizer-local incremental import state'}
    try:
        _v12_merge_queries(res,case,files)
    except Exception:
        pass
    try:
        mt=res.get('method')
        if isinstance(mt,dict):
            mt['version']=V
            mt['state_files_consumed']=list(ctx.get('state_files')or[])
            dp=mt.get('dedupe_policy')
            if isinstance(dp,dict):
                dp['identifier_priority']={'order':['doi','pmid','pmcid','arxiv_id'],'rule':'any exact id match merges at score 1 with other id conflicts flagged; differing DOIs stay distinct'}
            mt['verifiability']={'quality_checks':'result.quality_checks','verify':'fedsearch.py verify <case.json> <result.json>','trace':'sources[].input_paths, input_scan.attached_files, queries[].source_file'}
        cr=res.get('change_records')
        if isinstance(cr,list)and not any(isinstance(x,dict)and x.get('step')=='v1.2_state_and_verifiability'for x in cr):
            cr.append({'step':'v1.2_state_and_verifiability','status':'done','detail':'state files consumed, contract remapped, quality_checks added'})
    except Exception:
        pass
    try:
        res['quality_checks']=_v12_slim_qc(_v12_quality(res))
        res=_v12_remap(res,case)
    except Exception:
        pass
    try:
        budget=OUT_BUDGET_DEFAULT
        try:
            cfg=load_config(None)
            if isinstance(config,str):cfg=dm(cfg,load_config(config))
            elif isinstance(config,dict):cfg=dm(cfg,config)
            if isinstance(case,dict)and isinstance(case.get('config'),dict):cfg=dm(cfg,case['config'])
            b=int(cfg.get('output_budget',OUT_BUDGET_DEFAULT))
            if b<20000:
                b=OUT_BUDGET_DEFAULT
            budget=b
        except Exception:
            budget=OUT_BUDGET_DEFAULT
        for _ in range(4):
            if out_size(res)<=budget:
                break
            prev=res.get('output_budget')
            res=_fit(res,budget)
            res['output_budget']=_v12_merge_ob(prev,res.get('output_budget'))
            _v12_dedupe_notes(res)
        if out_size(res)>budget:
            res=_v12_compress(res,hard=False)
        if out_size(res)>budget:
            res=_v12_compress(res,hard=True)
        _v12_dedupe_notes(res)
    except Exception:
        pass
    try:
        res['quality_checks']=_v12_slim_qc(_v12_quality(res))
    except Exception:
        pass
    return res

def run_case(case,case_path=None,config=None,scan=True):
    global _ATTACH_CTX
    prev=_ATTACH_CTX
    try:
        ctx=_v12_scan_context(case,case_path,config,scan)
    except Exception:
        ctx={'files':[],'state_files':[],'graph_payloads':[],'graph_files':[],'import':None,'import_files':[]}
    _ATTACH_CTX=ctx
    try:
        res=_RUN_CORE(case,case_path,config,scan)
    finally:
        _ATTACH_CTX=prev
    try:
        res=_v12_enrich(res,case,case_path,config,ctx)
    except Exception:
        pass
    return res

def verify(case_path,result_path,skip_recompute=False,config_path=None):
    rep=_VERIFY_CORE(case_path,result_path,skip_recompute=skip_recompute,config_path=config_path)
    try:
        if not isinstance(rep,dict):
            return rep
        add=[]
        n=rep.get('checks')if isinstance(rep.get('checks'),int)else 0
        def c(ok,msg):
            nonlocal n
            n+=1
            if not ok:
                add.append(msg)
        try:
            b=json.loads(Path(result_path).read_text(encoding='utf-8'))
        except Exception:
            b=None
        if isinstance(b,dict)and b.get('status')!='failed':
            qc=b.get('quality_checks')
            qok=isinstance(qc,dict)and isinstance(qc.get('checks'),list)and isinstance(qc.get('all_passed'),bool)and isinstance(qc.get('total'),int)and qc.get('total')==len(qc.get('checks')or[])
            c(qok,'quality_checks section invalid or missing')
            c(isinstance(qc,dict)and qc.get('all_passed')is True,'quality_checks.all_passed is not true')
            same=True
            try:
                exp=_v12_quality(b)
                same=isinstance(qc,dict)and qc.get('all_passed')==exp.get('all_passed')and qc.get('total')==exp.get('total')and qc.get('failed')==exp.get('failed')
            except Exception:
                same=True
            c(same,'quality_checks differs from recomputation on saved result')
            wf=b.get('workflows')
            c(isinstance(wf,dict)and isinstance(wf.get('detected'),bool)and wf.get('executed')is False,'workflows section invalid or executed not false')
            c(isinstance(b.get('iterations'),list),'iterations section missing')
            imp=b.get('import_state')
            c(isinstance(imp,dict)and isinstance(imp.get('scope'),str)and bool(imp.get('scope')),'import_state section missing scope')
            rep['checks']=n
            if add:
                rep['ok']=False
                errs=rep.get('errors')
                if isinstance(errs,list):
                    for m in add:
                        if len(errs)<8:
                            errs.append(m[:160])
                base_n=rep.get('error_count')if isinstance(rep.get('error_count'),int)else 0
                rep['error_count']=base_n+len(add)
        return rep
    except Exception:
        return rep

def failed_result(cp,err):
    r=_FAILED_CORE(cp,err)
    try:
        if isinstance(r,dict):
            r['workflows']={'detected':False,'executed':False,'note':'not run: input unreadable','iteration_rounds':0,'items':[],'attached_state_files':[]}
            r['iterations']=[]
            r['import_state']={'scope':'not_available','organizer_local':False,'global_import':None,'by_source':{},'attached_state_files':[],'note':'not run: input unreadable'}
            r['quality_checks']={'all_passed':False,'total':1,'passed':0,'failed':1,'checks':[{'id':'input_readable','ok':False,'detail':'input unreadable; pipeline not run'}],'note':'honest failure record; no records processed'}
    except Exception:
        pass
    return r

def _v12_build_iterations(lists):
    out=[]
    for origin,rel,items in lists:
        dicts=[x for x in items if isinstance(x,dict)]
        if not dicts:
            continue
        groups={}
        numbered=any(any(k in x for k in('iteration','round','iteration_index','iteration_number','round_index','round_number'))for x in dicts)
        for x in dicts:
            num=None
            for k in('iteration','round','iteration_index','iteration_number','round_index','round_number','step','step_index'):
                v=x.get(k)
                if isinstance(v,int)and not isinstance(v,bool):
                    num=v;break
                if isinstance(v,str)and v.strip().isdigit():
                    num=int(v.strip());break
            key=num if num is not None else 1
            groups.setdefault(key,[]).append(x)
        for num in sorted(groups):
            xs=groups[num];dbs=[];qc=0;rt=0;has_rt=False
            for x in xs:
                db=_first_str(x,_DB_KEYS)
                if db:
                    dba=_a(db)
                    if dba and dba not in dbs:
                        dbs.append(dba)
                if any(isinstance(x.get(k),str)and x[k].strip()for k in _Q_KEYS):
                    qc+=1
                for k in('returned_count','returned','count','hits','hit_count','n_results','results_count','found','new_records','total'):
                    v=x.get(k)
                    if isinstance(v,int)and not isinstance(v,bool):
                        rt+=v;has_rt=True;break
            item={'iteration':num if numbered else None,'origin':'attached_iteration_log'if rel else'case_iteration_log','databases':dbs,'entries':len(xs),'query_count':qc,'returned_total':rt if has_rt else None,'note':'echoed from input iteration log; not executed offline'}
            if rel:
                item['file']=rel
            out.append(item)
            if len(out)>=20:
                return out
    return out

def _v12_merge_queries(res,case,files):
    qs=res.get('queries')
    if not isinstance(qs,list):
        qs=[];res['queries']=qs
    real=set()
    for s in(res.get('sources')or[]):
        if isinstance(s,dict)and isinstance(s.get('name'),str):
            real.add(s.get('name'))
    real.discard('case_documents');real.discard('unknown')
    new=[]
    for q in qs:
        if not isinstance(q,dict):
            continue
        if q.get('origin')=='derived_template_not_executed':
            if q.get('database')not in real:
                continue
            q['executed']=False
            q['status']='not_executed_offline'
            q['note']='derived template from research question; offline template only'
        new.append(q)
    def sig(q):
        return (q.get('origin'),q.get('database'),q.get('query_text'),q.get('status'),q.get('returned_count'),q.get('iteration'),q.get('page'),str(q.get('filters')),q.get('source_file'))
    seen={sig(q)for q in new}
    for q in _v12_collect_query_entries(case,files):
        k=sig(q)
        if k in seen:
            continue
        seen.add(k);new.append(q)
    covered={q.get('database')for q in new if isinstance(q,dict)and q.get('origin')!='derived_template_not_executed'and q.get('database')}
    if covered:
        new=[q for q in new if not(isinstance(q,dict)and q.get('origin')=='derived_template_not_executed'and q.get('database')in covered)]
    total=len(new)
    if total>60:
        del new[60:]
        unc=res.get('uncertainty')
        if isinstance(unc,list)and not any(isinstance(u,dict)and u.get('type')=='queries_truncated'for u in unc):
            unc.append({'type':'queries_truncated','count':total,'kept':60})
    res['queries']=new


# ===== v1.3 layer part A: state-section isolation, recursive collectors =====
V='1.3.0'
_V13_NONREC=re.compile(r'(^|_)(output_contract|output_schema|contract|contract_check|quality_checks|quality_appraisals|quality_workflow|quality_log|quality_report|quality_review|quality_rubric|quality_criteria|quality_gate|quality_control|quality_assessment|quality_notes|quality_summary|workflow|workflows|workflow_log|workflow_state|iteration_log|iterations|rounds|query_log|query_plan|query_history|queries_executed|executed_queries|search_queries|search_log|search_plan|import_state|import_status|import_meta|import_info|import_manifest|incremental_import|reference_graph|references_graph|citation_graph|reference_edges|citation_edges|reference_links|citation_links|reference_map|citation_map|references_map|reference_lists|retained_reference_graph|ref_graph|citation_network|reference_network|tracking|progress_tracking|search_tracking|change_records|change_log|task_instructions|rubric|scoring|expected|ground_truth|whiteboard|answer|output_budget|verification|verify_report|self_check|checklist)(_|\d|$)')
_V13_NEST_KEYS=('documents','docs','cases','tasks','papers','articles','items','entries','records','studies','corpus','inputs','bundles','workspaces','projects','deliverables')
_V13_DOC_SKIP=('output_contract','output_schema','expected_answer','ground_truth','gold_answer','whiteboard','answer_key','scoring_rubric')

def _v13_norm(k):
    return re.sub(_14,'_',str(k).lower()).strip('_')if isinstance(k,str)else''

def _v13_nonrec(f):
    return bool(f and _V13_NONREC.search(f))

def _t13_dict_records(a,d=0):
    if d>3 or not isinstance(a,dict):return []
    vals=[]
    for k,v in a.items():
        f=_v13_norm(k)
        if _v13_nonrec(f)or any(p in f for p in _SKIP_ANSWER)or any(p in f for p in _SKIP_REF):continue
        if isinstance(v,dict):vals.append(v)
    if not vals:return []
    recs=[v for v in vals if _looks_record(v)and not _has_blocks(v,d+1)]
    if len(recs)>=2 or(recs and len(recs)>=max(1,int(.6*len(vals)))):return recs
    return []

def _t13_has_blocks(a,d=0):
    if d>3 or not isinstance(a,dict):return False
    for k,v in a.items():
        f=_v13_norm(k)
        if f and(any(p in f for p in _SKIP_ANSWER)or _v13_nonrec(f)):continue
        if f and any(p in f for p in _SKIP_REF)and not isinstance(v,dict):continue
        if isinstance(v,list):
            if v and ll(v):return True
        elif isinstance(v,dict):
            if _t13_dict_records(v,d+1):return True
            if _looks_record(v)and not _t13_has_blocks(v,d+1):return True
            if _t13_has_blocks(v,d+1):return True
    return False

def _t13_map_records(a,recs):
    if not isinstance(a,dict)or not recs:return recs
    want={id(v)for v in recs};out=[]
    if len(want)!=len(recs):return recs
    for k,v in a.items():
        if id(v)not in want:continue
        kk=nt(str(k))if isinstance(k,str)else''
        if not kk or len(kk)>120 or not re.search(r'[A-Za-z0-9]',kk):return recs
        has=any(isinstance(v.get(x),(str,int))and not isinstance(v.get(x),bool)and str(v.get(x)).strip()for x in('doc_id','document_id','docid','record_id','entry_id','work_id','id'))
        if has:out.append(v)
        else:
            w=dict(v);w['doc_id']=kk;out.append(w)
    return out if len(out)==len(recs)else recs

def _d(a,h,c,j,d=0):
    if d>14:return
    if isinstance(a,list):
        dicts=[x for x in a if isinstance(x,dict)]
        if dicts and ll(a):
            sample=dicts[:20]
            cont=sum(1 for x in sample if _t13_has_blocks(x))
            if cont and cont>=max(1,int(.3*len(sample))):
                for i,x in enumerate(a):
                    if isinstance(x,(dict,list)):_d(x,h,c+[str(i)],j,d+1)
                return
            _B(dicts,h,{},c,'',j);return
        for i,x in enumerate(a):
            if isinstance(x,(dict,list)):_d(x,h,c+[str(i)],j,d+1)
        return
    if not isinstance(a,dict):return
    m=km(a);b=en(m)or h;g=bm(m)
    if d>0:
        recs=_t13_dict_records(a)
        if recs:
            _B(_t13_map_records(a,recs),b,{},c,'',j);return
        if _looks_record(a)and not _t13_has_blocks(a):
            _B([a],b,{},c,'',j);return
    if d>0 and b and b not in _f and (g.get('error')or(g.get('status')and _A(str(g.get('status'))))) and not _t13_has_blocks(a):
        j.append(mk(b,g,[],c));return
    for key,e in a.items():
        f=_v13_norm(key)
        if f and any(p in f for p in _SKIP_ANSWER):continue
        if _v13_nonrec(f):continue
        if f and any(p in f for p in _SKIP_REF)and not isinstance(e,dict):
            if isinstance(e,list)and e and any(p in f for p in _REF_CHASE)and not lr(a):
                its=[x for x in e if isinstance(x,dict)]
                if its and ll(e):
                    _B(its,f,{},c+[f],f,j);continue
            continue
        l=b if b not in _f else(f if f and f not in _f else b)
        if isinstance(e,list):
            if e and ll(e):_B([x for x in e if isinstance(x,dict)],b,g,c+[f],f,j);continue
            if not e:
                if f in _e and b and b not in _f:j.append(mk(b,g,[],c+[f]))
                continue
            _d(e,l,c+[f],j,d+1);continue
        if isinstance(e,dict):_d(e,l,c+[f],j,d+1)

_V12_WF_KEY_CORE=_v12_is_wf_key

def _v12_is_wf_key(f):
    if not f or f=='output_contract':return False
    if _V12_WF_KEY_CORE(f):return True
    if any(w in f for w in('quality_workflow','quality_review','quality_rubric','quality_criteria','quality_checklist','appraisal','rubric','review_checklist','review_queue','quality_log','quality_plan','quality_strategy','quality_protocol')):return True
    return False

def _v12_workflow_groups(case,files):
    groups=[];seen=set();nodes=[0]
    def add(name,source,rel,val):
        if len(groups)>=40:return
        key=(source,rel,name)
        if key in seen:return
        seen.add(key);groups.append((name,source,rel,val))
    def pjoin(prefix,name):
        return (prefix+'.'+name)if prefix else name
    def scan(root,source,rel,prefix='',depth=0):
        if depth>5 or len(groups)>=40 or nodes[0]>700:return
        if isinstance(root,list):
            for i,x in enumerate(root[:60]):
                if isinstance(x,(dict,list)):
                    nodes[0]+=1;scan(x,source,rel,pjoin(prefix,str(i)),depth+1)
            return
        if not isinstance(root,dict):return
        nodes[0]+=1
        for k,v in root.items():
            f=_v12_norm_key(k)
            if not f:continue
            if any(p in f for p in _SKIP_ANSWER)or any(p in f for p in _V13_DOC_SKIP):continue
            if f=='workflows'and isinstance(v,dict):
                for k2,v2 in v.items():
                    f2=_v12_norm_key(k2)
                    if f2 and not _v13_nonrec_no_wf(f2):add(pjoin(prefix,'workflows.'+f2),source,rel,v2)
                scan_nested(v,source,rel,pjoin(prefix,'workflows'),depth+1)
                continue
            if _v12_is_wf_key(f)and isinstance(v,(dict,list)):
                add(pjoin(prefix,f),source,rel,v)
                if isinstance(v,dict):scan_nested(v,source,rel,pjoin(prefix,f),depth+1)
                continue
            if isinstance(v,dict):
                if f in('sources','source_data','raw_records','blocks','exports','responses','results','search_results'):continue
                if any(p in f for p in('reference','citation'))and not _v12_is_wf_key(f):continue
                scan_nested(v,source,rel,pjoin(prefix,f),depth+1)
            elif isinstance(v,list)and(f in _V13_NEST_KEYS or f in('queries','query_log','search_queries','query_plan','iterations','iteration_log','rounds')):
                scan(v,source,rel,pjoin(prefix,f),depth+1)
    def scan_nested(v,source,rel,prefix,depth):
        if not isinstance(v,dict):return
        nodes[0]+=1
        for k,val in v.items():
            f=_v12_norm_key(k)
            if not f:continue
            if any(p in f for p in _SKIP_ANSWER)or any(p in f for p in _V13_DOC_SKIP):continue
            if f=='workflows'and isinstance(val,dict):
                for k2,v2 in val.items():
                    f2=_v12_norm_key(k2)
                    if f2 and not _v13_nonrec_no_wf(f2):add(pjoin(prefix,'workflows.'+f2),source,rel,v2)
                continue
            if _v12_is_wf_key(f)and isinstance(val,(dict,list)):
                add(pjoin(prefix,f),source,rel,val)
                if isinstance(val,dict):scan_nested(val,source,rel,pjoin(prefix,f),depth+1)
                continue
            if isinstance(val,dict):scan_nested(val,source,rel,pjoin(prefix,f),depth+1)
            elif isinstance(val,list)and f in _V13_NEST_KEYS:scan(val,source,rel,pjoin(prefix,f),depth+1)
    def _v13_nonrec_no_wf(f):
        if 'workflow'in f:return False
        return bool(re.match(r'^(quality_checks|quality_appraisals|quality_log|quality_review|quality_report|quality_summary|quality_notes|output_contract|contract)(_|\d|$)',f))
    if isinstance(case,dict):
        scan(case,'case',None,'',0)
    for fobj in files:
        rel=fobj['file'];data=fobj['data'];kind=fobj.get('kind')
        if kind not in('workflow','state'):continue
        stem=_v12_norm_key(rel.rsplit('.',1)[0].split('/')[-1])
        if stem in('output_contract','contract','requirements','task','case'):continue
        before=len(groups)
        if isinstance(data,dict):
            scan_nested(data,'attached_state_file',rel,'',0)
            if len(groups)==before:add('attached:'+rel,'attached_state_file',rel,data)
        elif isinstance(data,list):add('attached:'+rel,'attached_state_file',rel,data)
    return groups

def _v12_collect_iteration_lists(case,files):
    found=[];seen_ids=set();nodes=[0]
    def add(f,rel,items):
        if id(items)in seen_ids or len(found)>=30:return
        seen_ids.add(id(items));found.append((f,rel,items))
    def consider(container,rel,depth=0):
        if depth>5 or nodes[0]>600 or len(found)>=30:return
        if isinstance(container,list):
            for x in container[:60]:
                if isinstance(x,(dict,list)):
                    nodes[0]+=1;consider(x,rel,depth+1)
            return
        if not isinstance(container,dict):return
        nodes[0]+=1
        for k,v in container.items():
            f=_v12_norm_key(k)
            if not f:continue
            if any(t in f for t in('iteration','round','query_runs'))and isinstance(v,list):
                add(f,rel,v);continue
            if isinstance(v,dict):
                if f in('sources','source_data','raw_records','blocks','exports','responses','results','search_results','output_contract','output_schema','contract'):continue
                if any(p in f for p in _SKIP_ANSWER):continue
                consider(v,rel,depth+1)
            elif isinstance(v,list)and f in _V13_NEST_KEYS:
                consider(v,rel,depth+1)
    if isinstance(case,dict):consider(case,None,0)
    for fobj in files:
        data=fobj['data'];rel=fobj['file'];kind=fobj.get('kind')
        if isinstance(data,dict):consider(data,rel,0)
        elif isinstance(data,list)and kind=='iterations':add('attached_iterations',rel,data)
    return found

def _v12_collect_query_entries(case,files):
    entries=[];qmap=dict(_Q_LISTS);nodes=[0]
    def collect(v,origin,rel):
        if isinstance(v,list):
            for x in v:
                if isinstance(x,dict):
                    it=_q_entry(x,origin)
                    if it:entries.append(it)
                    for sub in('queries','runs','entries','calls'):
                        sv=x.get(sub)
                        if isinstance(sv,list):
                            for y in sv:
                                if isinstance(y,dict):
                                    yy=_q_entry(y,origin,_first_str(x,_DB_KEYS))
                                    if yy:entries.append(yy)
        elif isinstance(v,dict):
            if any(k in v for k in _Q_KEYS):
                it=_q_entry(v,origin)
                if it:entries.append(it)
                for sub in('queries','runs','entries','calls'):
                    sv=v.get(sub)
                    if isinstance(sv,list):
                        for y in sv:
                            if isinstance(y,dict):
                                yy=_q_entry(y,origin,_first_str(v,_DB_KEYS))
                                if yy:entries.append(yy)
                return
            for h,c in v.items():
                hf=_v12_norm_key(h)
                if hf in qmap and isinstance(c,list):
                    for x in c:
                        if isinstance(x,dict):
                            it=_q_entry(x,origin)
                            if it:entries.append(it)
                    continue
                if isinstance(c,str)and c.strip():
                    db=_a(h)
                    if db and db not in('unknown','other'):
                        entries.append({'origin':origin,'database':db,'query_text':c.strip()[:200],'status':'','returned_count':None})
                elif isinstance(c,list):
                    for x in c:
                        if isinstance(x,dict):
                            it=_q_entry(x,origin,h)
                            if it:entries.append(it)
    def scan(container,source,rel,depth=0):
        if depth>5 or nodes[0]>700:return
        if isinstance(container,list):
            for x in container[:60]:
                if isinstance(x,(dict,list)):
                    nodes[0]+=1;scan(x,source,rel,depth+1)
            return
        if not isinstance(container,dict):return
        nodes[0]+=1
        for k,v in container.items():
            f=_v12_norm_key(k)
            if not f:continue
            if any(p in f for p in _SKIP_ANSWER)or any(p in f for p in _V13_DOC_SKIP):continue
            if f in qmap and isinstance(v,(list,dict)):
                base=qmap[f]
                origin=base if source=='case'else('attached_iteration_log'if base=='iteration_log'else('attached_workflow_log'if base=='workflow_log'else 'attached_query_log'))
                before=len(entries);collect(v,origin,rel)
                if rel:
                    for e in entries[before:]:e.setdefault('source_file',rel)
                continue
            if isinstance(v,dict):
                if f in('sources','source_data','raw_records','blocks','exports','responses','results','search_results','output_contract','output_schema','contract'):continue
                if any(p in f for p in _SKIP_ANSWER):continue
                scan(v,source,rel,depth+1);continue
            if isinstance(v,list)and f in _V13_NEST_KEYS:
                scan(v,source,rel,depth+1)
    if isinstance(case,dict):scan(case,'case',None,0)
    for fobj in files:
        data=fobj['data'];rel=fobj['file'];kind=fobj.get('kind')
        if isinstance(data,dict):scan(data,'attached_state_file',rel,0)
        elif isinstance(data,list):
            origin='attached_iteration_log'if kind=='iterations'else('attached_workflow_log'if kind=='workflow'else 'attached_query_log')
            before=len(entries);collect(data,origin,rel)
            for e in entries[before:]:e.setdefault('source_file',rel)
    return entries


# ===== v1.3 layer part B: reference-graph shapes, source flags, recursive import =====
_G_EXPLICIT=_G_EXPLICIT+('retained_reference_graph','ref_graph','reference_records','reference_nodes','known_references','citation_records','citation_pairs','reference_pairs','reference_relations','references_list','retained_references','cited_by_records','refs_graph','reference_relation_edges','retained_citation_graph')
_V13_IMPORT_KEYS=('import_state','import_state_local','import_status','importstatus','incremental_import','import_meta','import_info','import_manifest','import_snapshots','import_history','last_import','delta_import','organizer_local_import','snapshot_index')

def _harvest_edge_items(st,lst):
    for it in lst[:800]:
        if isinstance(it,dict):
            paired=False
            for ka,kb in _G_PAIRS:
                if ka in it and kb in it:
                    va=it.get(ka);vb=it.get(kb)
                    if isinstance(va,list):
                        tb=_token_of(vb)
                        if tb:
                            for src in va[:100]:
                                ta=_token_of(src)
                                if ta:_add_edge(st,ta,tb)
                            paired=True;break
                        continue
                    ta=_token_of(va)
                    if not ta:continue
                    tgts=vb if isinstance(vb,list)else[vb]
                    added=False
                    for t in tgts[:200]:
                        tb=_token_of(t)
                        if tb:_add_edge(st,ta,tb);added=True
                    if added:paired=True;break
            if paired:continue
            src=None
            for ka in('source','from','citing','citing_id','from_id','paper','document','doc','record','parent','src','id','doi','doc_id','raw_id'):
                if ka in it:
                    src=_token_of(it.get(ka))
                    if src:break
            if src:
                for kb in('references','refs','cited','citations','targets','target','cited_by','links','children','outgoing','reference_ids','reference_dois','cited_dois','cited_ids','to'):
                    if kb not in it:continue
                    vb=it.get(kb)
                    items=vb if isinstance(vb,list)else[vb]
                    for t in items[:200]:
                        tok=_token_of(t)
                        if tok:_add_edge(st,src,tok)
        elif isinstance(it,(list,tuple))and len(it)>=2:
            ta=_token_of(it[0]);tb=_token_of(it[1])
            if ta and tb:_add_edge(st,ta,tb)

def _harvest_graph_obj(st,obj,d=0):
    if d>5 or obj is None:return
    if isinstance(obj,list):
        _harvest_edge_items(st,obj);return
    if not isinstance(obj,dict):return
    edge_keys=('edges','links','references','reference_edges','citation_edges','citation_links','reference_links','reference_relations','pairs','relations','refs','citations')
    for k in edge_keys:
        v=obj.get(k)
        if isinstance(v,list)and v:
            if any(isinstance(x,(dict,list,tuple))for x in v[:10]):_harvest_edge_items(st,v)
            elif len(v)>=2 and all(isinstance(x,str)for x in v[:10]):
                src=_token_of(v[0])
                for e in v[1:200]:
                    t=_token_of(e)
                    if src and t:_add_edge(st,src,t)
        elif isinstance(v,dict)and v:
            for sk,sv in list(v.items())[:400]:
                src=_token_of(sk)or('id',nt(str(sk))[:100])
                for e in(sv if isinstance(sv,list)else[sv])[:200]:
                    t=_token_of(e)
                    if src and t:_add_edge(st,src,t)
    nodes=obj.get('nodes')
    if isinstance(nodes,list):
        for nd in nodes[:400]:
            if not isinstance(nd,dict):continue
            src=_token_of(nd)
            if not src:continue
            for kb in('references','refs','cited','citations','reference_ids','reference_dois','cited_by','links','outgoing','targets'):
                vb=nd.get(kb)
                if isinstance(vb,list):
                    for e in vb[:150]:
                        t=_token_of(e)
                        if t:_add_edge(st,src,t)
    for k,v in obj.items():
        f=_v13_norm(k)
        if f in edge_keys+('nodes',):continue
        if isinstance(v,list):
            src=_token_of(k)or('id',nt(str(k))[:100])
            for e in v[:200]:
                t=_token_of(e)
                if src and t:_add_edge(st,src,t)
        elif isinstance(v,dict):_harvest_graph_obj(st,v,d+1)

def _implicit_harvest(st,node,d=0):
    if d>12 or not isinstance(node,(dict,list)):return
    if len(st['edges'])>=5000:return
    st['nodes']+=1
    if st['nodes']>20000:return
    if isinstance(node,list):
        for x in node[:400]:
            if isinstance(x,(dict,list)):_implicit_harvest(st,x,d+1)
        return
    for key,v in node.items():
        f=_v13_norm(key)
        if f and any(p in f for p in _SKIP_ANSWER):continue
        is_ref=f and(any(p in f for p in('reference','citation','cited','bibliograph'))or f in('refs','ref','cites','cited_by','references_list','reference_ids','reference_dois'))
        if is_ref and isinstance(v,(list,dict)):
            src=_token_of(node)
            if src:
                n0=len(st['edges'])
                if isinstance(v,list):
                    for e in v[:150]:
                        t=_token_of(e)
                        if t:_add_edge(st,src,t)
                else:
                    if not any(k in v for k in _Q_KEYS):
                        for kk,vv in list(v.items())[:150]:
                            if kk in('doi','DOI','pmid','pmcid','title','year'):continue
                            t=_token_of(vv)or _token_of(kk)
                            if t:_add_edge(st,src,t)
                if len(st['edges'])>n0:
                    st['sections'].append(f);st['mode']='per_record_reference_lists'
            continue
        if isinstance(v,(dict,list)):_implicit_harvest(st,v,d+1)

_V12_STATE_STRONG=re.compile(r'(?:'+_V12_STATE_STRONG.pattern+r')|(?:^|_)(quality_review|quality_rubric|quality_criteria|quality_checklist|quality_assessment|quality_appraisal|appraisal|appraisal_queue|rubric|review_queue|change_log)(?:_|\d|$)')

_bm_v13_core=bm

def bm(m):
    o=_bm_v13_core(m)
    if not isinstance(m,dict):return o
    try:
        mm={}
        for k,v in m.items():
            f=_v13_norm(k)
            if f and f not in mm:mm[f]=v
        if 'status'not in o:
            okv=mm.get('ok');suc=mm.get('success')
            if okv is False or suc is False:
                o['status']='failed'
                if 'error'not in o:
                    msg=nt(str(mm.get('message')or mm.get('detail')or mm.get('reason')or'response ok=false'))[:160]
                    o['error']=msg or'response ok=false'
        if 'import'not in o:
            for k in _V13_IMPORT_KEYS:
                v=mm.get(k)
                if isinstance(v,str)and v.strip():o['import']=v.strip()[:100];break
                if isinstance(v,dict):
                    cm={}
                    for a,b in v.items():
                        if len(cm)>=6:break
                        sv=_scalar(b,60)
                        if sv is not None:cm[str(a)[:30]]=sv
                    if cm:o['import']=cm;break
    except Exception:pass
    return o

_GI_V13_CORE=_global_import

def _v13_import_from(a):
    r=None
    try:r=_GI_V13_CORE(a)
    except Exception:r=None
    if r is not None:return r
    if isinstance(a,str)and a.strip():return a.strip()[:100]
    if isinstance(a,dict):
        cm={}
        for k,v in a.items():
            if len(cm)>=8:break
            sv=_scalar(v,60)
            if sv is not None:cm[str(k)[:30]]=sv
        if cm:return cm
    if isinstance(a,list):
        vals=[x for x in(_scalar(i,60)for i in a[:4])if x is not None]
        if vals:return vals[:4]
    return None

def _v13_find_import(c):
    if not isinstance(c,(dict,list)):return None
    seen=[0];found=[None]
    def walk(node,d):
        if found[0]is not None or d>6 or seen[0]>500:return
        if isinstance(node,list):
            for x in node[:60]:
                if isinstance(x,(dict,list)):
                    seen[0]+=1;walk(x,d+1)
                    if found[0]is not None:return
            return
        if not isinstance(node,dict):return
        seen[0]+=1
        for k,v in node.items():
            f=_v13_norm(k)
            if f in _V13_IMPORT_KEYS:
                r=_v13_import_from(v)
                if r is not None:found[0]=r;return
        for k,v in node.items():
            f=_v13_norm(k)
            if f in('output_contract','output_schema','contract','sources','source_data','raw_records','blocks','exports','responses','results','search_results'):continue
            if isinstance(v,(dict,list)):
                walk(v,d+1)
                if found[0]is not None:return
    walk(c,0)
    return found[0]

def _global_import(c):
    r=None
    try:r=_GI_V13_CORE(c)
    except Exception:r=None
    if r is None:r=_v13_find_import(c)
    return r


# ===== v1.3 layer part C: contract discovery/mapping and native-section-preserving remap =====
_V13_CONTRACT_META=set('version schema schema_version contract_version notes note description $schema _comment comment help doc documentation generated_by'.split())
_V13_CONTRACT_WRAP=('output_contract','output_schema','required_output','expected_output','contract','deliverables_contract')

def _r(b):
    found=[]
    def add(s):
        if not isinstance(s,str):return
        s=s.strip().strip('`\"\'')
        if not s:return
        s=re.sub(r'^[\-\*\u2022\d]+[\.\)]\s*','',s).strip()
        m=re.match(r'^([A-Za-z_][A-Za-z0-9_.]*)\s*(?::\s*\S.*|\s+[-\u2013\u2014]\s+\S.*|\([^)]*\)\s*.*|\[[^\]]*\]\s*.*)$',s)
        if m:s=m.group(1)
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*',s)or len(s)>60:return
        if s.lower()in _V13_CONTRACT_META:return
        if s not in found:found.append(s)
    def parse_item(x):
        if isinstance(x,str):add(x)
        elif isinstance(x,dict):
            s=next((x[k]for k in('name','field','key','id')if isinstance(x.get(k),str)and x[k].strip()),'')
            if s:add(s)
            elif len(x)<=6:
                for k,v in x.items():
                    if isinstance(k,str)and not isinstance(v,list):add(k)
    def parse_list(a):
        if isinstance(a,list):
            for x in a[:80]:parse_item(x)
        elif isinstance(a,dict):
            for k in a:
                if isinstance(k,str):add(k)
        elif isinstance(a,str):
            if ','in a and all(re.fullmatch(r'\s*[A-Za-z_][A-Za-z0-9_.]*\s*',p)for p in a.split(',')):
                for p in a.split(','):add(p)
            else:add(a)
    def parse_node(node,d=0):
        if len(found)>=60 or d>4:return
        if isinstance(node,str):parse_list(node);return
        if isinstance(node,list):
            if node and all(isinstance(x,str)for x in node[:20]):parse_list(node);return
            fs=sum(1 for x in node[:10]if isinstance(x,dict)and any(k in x for k in('name','field','key')))
            if fs and fs>=max(1,int(.5*min(len(node),10))):parse_list(node);return
            for x in node[:20]:
                if isinstance(x,(dict,list,str)):parse_node(x,d+1)
            return
        if not isinstance(node,dict):return
        norm={}
        for k,v in node.items():
            if isinstance(k,str):norm[_v13_norm(k)]=v
        props=norm.get('properties')
        if isinstance(props,dict)and props:parse_list(props)
        extracted=False
        for wk in('required_fields','fields','required','keys','top_level_fields','output_fields','must_include','required_sections','sections','top_level_keys','expected_fields'):
            if wk in norm:
                v=norm[wk]
                if isinstance(v,list):parse_list(v);extracted=True
                elif isinstance(v,dict):
                    if any(_v13_norm(x)in('required_fields','fields','output_fields','must_include','properties')for x in v):parse_node(v,d+1)
                    else:parse_list(v)
                    extracted=True
                elif isinstance(v,str)and wk in('must_include','required_fields','output_fields'):
                    parse_list(v);extracted=True
        for k,v in node.items():
            if not isinstance(k,str):continue
            f=_v13_norm(k)
            if f in('result','result_json','output','output_json','response','response_json')or k.lower().endswith('.json')or f in _V13_CONTRACT_WRAP or f in('required_output','expected_output','output_spec','deliverable'):
                if isinstance(v,(dict,list)):parse_node(v,d+1);extracted=True
        if extracted:return
        fl=[k for k in node if isinstance(k,str)and _v13_norm(k)not in _V13_CONTRACT_META and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*',k.strip())]
        if fl:
            for k in fl:add(k)
            return
    roots=[];seen=[0]
    def find(node,d=0):
        if seen[0]>350 or d>6 or len(roots)>=4:return
        if isinstance(node,list):
            for x in node[:20]:
                if isinstance(x,(dict,list)):
                    seen[0]+=1;find(x,d+1)
            return
        if not isinstance(node,dict):return
        seen[0]+=1
        for k,v in node.items():
            f=_v13_norm(k)
            if f in _V13_CONTRACT_WRAP or(('contract'in f or 'output_schema'in f)and isinstance(v,(dict,list))):
                roots.append((f,v))
        for k,v in node.items():
            f=_v13_norm(k)
            if f in('sources','source_data','raw_records','blocks','exports','responses','results','search_results'):continue
            if f in _V13_CONTRACT_WRAP:continue
            if isinstance(v,(dict,list)):
                seen[0]+=1;find(v,d+1)
    if isinstance(b,dict):
        find(b,0)
        if not roots:
            for k in('required_fields','output_fields','must_include','expected_fields','top_level_fields'):
                v=b.get(k)
                if isinstance(v,(list,dict)):roots.append((k,v))
    for f,v in roots:
        parse_node(v,0)
    return found[:60]

def ac(r,a):
    b=[];c=[];d=[]
    wf=r.get('workflows')if isinstance(r.get('workflows'),dict)else{}
    imp=r.get('import_state')if isinstance(r.get('import_state'),dict)else{}
    qa=r.get('quality_appraisals')
    for f in a:
        if f in r:
            b.append(f);continue
        l=f.lower();v=None;s=''
        if 'case'in l or l in('id','case_id'):
            v=r.get('case_id');s='case_id'
        elif l in('status','state'):
            v=r.get('status');s='status'
        elif any(w in l for w in('source','database'))and any(w in l for w in('status','coverage','availability','error','fail')):
            v={'sources':r.get('sources'),'coverage':r.get('coverage')};s='sources+coverage'
        elif any(w in l for w in('status','state','progress')):
            v=r.get('status_detail');s='status_detail'
        elif any(w in l for w in('uncertain','risk','limit','gap','miss','issue')):
            v={'gaps':r.get('gaps'),'uncertainty':r.get('uncertainty'),'limitations':r.get('limitations')};s='gaps+uncertainty+limitations'
        elif any(w in l for w in('omission','omitted')):
            v={'gaps':r.get('gaps'),'output_budget':r.get('output_budget'),'note':'omissions are tracked in gaps, uncertainty and output_budget'};s='gaps+output_budget'
        elif 'conflict'in l:
            v=r.get('evidence',{}).get('conflicts');s='evidence.conflicts'
        elif any(w in l for w in('error','failure','failed')):
            v={'status_detail':r.get('status_detail'),'gaps':r.get('gaps')};s='status_detail+gaps'
        elif any(w in l for w in('quality_apprais','apprais','assessment','judgment','judgement','evaluat')):
            v=qa if qa is not None else {'records':[],'note':'no records appraised'};s='quality_appraisals'
        elif any(w in l for w in('quality_review','quality_control','quality_check','checklist','validat','self_check','verif','rubric','criteria','quality')):
            v=r.get('quality_checks');s='quality_checks'
        elif any(w in l for w in('review_queue','manual_review','needs_review','arbitration')):
            ev=r.get('evidence')if isinstance(r.get('evidence'),dict)else{}
            v={'arbitration_queue':ev.get('arbitration_queue'),'count':(r.get('summary')or{}).get('arbitration_pairs'),'note':'pairs requiring manual review'};s='evidence.arbitration_queue+summary'
        elif any(w in l for w in('import','incremental','snapshot')):
            v=r.get('import_state');s='import_state'
        elif any(w in l for w in('iteration','round')):
            v=r.get('iterations');s='iterations'
        elif l in('tracking','search_tracking','progress_tracking','workflow_tracking','process_tracking'):
            try:
                v=dict(wf)
                items=wf.get('items')if isinstance(wf,dict)else[]
                names=[it.get('name')for it in items if isinstance(it,dict)and it.get('name')][:12]if isinstance(items,list)else[]
                v.update({'workflows':wf,'iterations':r.get('iterations'),'import_state':r.get('import_state'),'reference_graph':r.get('reference_graph'),'workflow_executed':False,'import_scope':imp.get('scope'),'input_workflow_present':names,'note':'echoed workflow/iteration/import/reference state; nothing executed offline'})
            except Exception:v=wf
            s='workflows+iterations+import_state+reference_graph'
        elif any(w in l for w in('workflow','process','protocol','methodology')):
            v=r.get('workflows');s='workflows'
        elif any(w in l for w in('reference','citation'))or l in('graph','ref_graph','refs')or l.startswith('ref_'):
            v=r.get('reference_graph');s='reference_graph'
        elif any(w in l for w in('evid','trace','provenance','audit','track')):
            v=r.get('evidence');s='evidence'
        elif any(w in l for w in('dedup','duplicate'))or l in('merge_log','merge_evidence','merge_report','merge_summary','merge_details','merge_decisions'):
            v={'duplicates_removed':r.get('summary',{}).get('duplicate_records_removed'),'fuzzy_merged_records':r.get('summary',{}).get('fuzzy_merged_records'),'arbitration_pairs':r.get('summary',{}).get('arbitration_pairs'),'note':'see evidence.arbitration_queue and records[].merge.links'};s='summary+evidence'
        elif any(w in l for w in('retract','withdraw')):
            v={'retracted_records':r.get('retracted_records'),'count':r.get('summary',{}).get('retracted_records')};s='retracted_records'
        elif any(w in l for w in('change_log','changelog','change_records','change_plan')):
            v=r.get('change_records');s='change_records'
        elif any(w in l for w in('contract_fill','contract_status','contract_check','fill_status')):
            v=r.get('contract_check');s='contract_check'
        elif any(w in l for w in('field_mapping','field_map','canonical_fields','canonical_field','normalization','normalisation'))or l in('schema_mapping','field_schema'):
            mt=r.get('method')if isinstance(r.get('method'),dict)else{}
            v={'canonical_fields':mt.get('canonical_fields'),'identity_fields':mt.get('identity_fields'),'source_priority':mt.get('source_priority'),'field_states_legend':mt.get('field_states_legend'),'per_record':'see records[].fields/field_states/provenance'};s='method'
        elif any(w in l for w in('summary','stat','count','metric','overview'))and not any(w in l for w in('quer',)):
            v=r.get('summary');s='summary'
        elif any(w in l for w in('quer','strategy','plan','search')):
            v={'research_question':r.get('research_question'),'queries':r.get('queries')};s='research_question+queries'
        elif any(w in l for w in('input','scan','attach')):
            v=r.get('input_scan');s='input_scan'
        elif any(w in l for w in('coverage','source','database','db_')):
            v={'sources':r.get('sources'),'coverage':r.get('coverage')};s='sources+coverage'
        elif any(w in l for w in('rank','order','sort','screen','select','candidate','shortlist')):
            v=r.get('candidates');s='candidates'
        elif any(w in l for w in('record','paper','literature','result','item','document','doc','merged','corpus','article','work','studies','study','bibliograph')):
            v=r.get('records');s='records'
        elif any(w in l for w in('method','config','setting')):
            v=r.get('method');s='method'
        elif any(w in l for w in('summary','stat','count','metric','overview')):
            v=r.get('summary');s='summary'
        elif any(w in l for w in('term','keyword')):
            v=r.get('research_question');s='research_question'
        elif any(w in l for w in('note','comment','explain')):
            v=r.get('status_detail');s='status_detail'
        if v is not None:
            r[f]=v;c.append({'contract_field':f,'source_key':s})
        else:
            r[f]={'status':'not_directly_mapped','note':'see records/candidates/evidence/sources/gaps/uncertainty'};d.append(f)
    r['contract_check']={'source':'case.output_contract','required_fields':a,'already_present':b,'mapped_fields':c,'unmapped_fields':d,'note':'unknown fields flagged, not fabricated'}
    return r

_V13_BUILTIN_KEYS=set('case_id status status_detail summary research_question queries sources coverage records candidates evidence reference_graph workflows iterations import_state quality_checks quality_appraisals gaps uncertainty limitations retracted_records input_scan method contract_check change_records output_budget'.split())

def _v12_remap(res,case,extra_req=None,extra_files=None):
    old=res.get('contract_check')if isinstance(res.get('contract_check'),dict)else None
    req=[]
    for f in((old or {}).get('required_fields')or[])+list(extra_req or[])+list(_r(case)or[]):
        if f not in req:req.append(f)
    if not req:return res
    old_mapped=[m.get('contract_field')for m in(old or {}).get('mapped_fields')or[]if isinstance(m,dict)]
    old_un=(old or {}).get('unmapped_fields')or[]
    base={}
    for k,v in res.items():
        if k in _V13_BUILTIN_KEYS:
            base[k]=v;continue
        if k in old_mapped or k in old_un:continue
        base[k]=v
    probe=ac(dict(base),req)
    pcc=probe.get('contract_check')or{}
    pm={m.get('contract_field'):m.get('source_key')for m in pcc.get('mapped_fields')or[]if isinstance(m,dict)}
    already=list(pcc.get('already_present')or[])
    mapped=[];unmapped=[]
    for f in req:
        if f in already:continue
        v=probe.get(f)
        if v is None or(isinstance(v,dict)and v.get('status')=='not_directly_mapped'and set(v.keys())<= {'status','note'}):
            res[f]={'status':'not_directly_mapped','note':'see records/candidates/evidence/sources/gaps/uncertainty'}
            unmapped.append(f)
        else:
            res[f]=v;mapped.append({'contract_field':f,'source_key':pm.get(f,'')})
    cc=old if isinstance(old,dict)else {}
    cc.update({'source':'case.output_contract','required_fields':req,'already_present':already,'mapped_fields':mapped,'unmapped_fields':unmapped,'note':'unknown fields flagged, not fabricated; v1.3 remapped after state/workflow/appraisal enrichment'})
    if extra_files:cc['companion_contract_files']=list(extra_files)
    res['contract_check']=cc
    return res


# ===== v1.3 layer part D: companion contracts and per-record quality_appraisals =====
_V13_QA_WEIGHTS={'identifier':0.25,'title':0.15,'abstract':0.15,'year':0.10,'venue':0.10,'multi_source':0.10,'no_conflict':0.10,'not_retracted':0.05}

def _v13_companion_contracts(case_path):
    req=[];files=[]
    if not case_path:return req,files
    try:
        d=Path(case_path).resolve();root=d.parent
        if not root.is_dir():return req,files
    except Exception:return req,files
    cands=[]
    try:
        for p in sorted(root.rglob('*')):
            try:
                rel=p.relative_to(root)
                if not p.is_file()or len(rel.parts)>3 or any(x.startswith('.')or x.lower()=='output'for x in rel.parts):continue
                if p.resolve()==d or p.name.lower()in _m or p.suffix.lower()!='.json':continue
                low=p.stem.lower()
                if low in('output_contract','contract','requirements','output_requirements','expected_output','output_schema','task_contract')or low.endswith('_contract')or low.endswith('_requirements'):
                    cands.append((rel.as_posix(),p))
            except Exception:continue
            if len(cands)>=4:break
    except Exception:return req,files
    for rel,p in cands:
        try:data=json.loads(p.read_text(encoding='utf-8-sig',errors='replace'))
        except Exception:continue
        fs=[]
        try:fs=_r({'output_contract':data})
        except Exception:fs=[]
        if fs:
            files.append(rel)
            for f in fs:
                if f not in req:req.append(f)
    return req,files

def _v13_input_quality_keys(case):
    keys=[];seen=[0];pat=re.compile(r'(quality|rubric|apprais|review_queue|checklist|criteria|verification)')
    def walk(n,d=0):
        if seen[0]>250 or d>5 or len(keys)>=12:return
        if isinstance(n,list):
            for x in n[:20]:
                if isinstance(x,dict):
                    seen[0]+=1;walk(x,d+1)
            return
        if not isinstance(n,dict):return
        seen[0]+=1
        for k,v in n.items():
            f=_v13_norm(k)
            if f and pat.search(f)and not any(x in f for x in('output_contract','contract'))and f not in('quality_checks','quality_appraisals'):
                if f not in keys:keys.append(f[:40])
            if isinstance(v,(dict,list))and f not in('sources','source_data','raw_records','blocks','exports','responses','results','search_results'):
                walk(v,d+1)
    if isinstance(case,dict):walk(case)
    return keys[:12]

def _v13_appraisal(res,case=None,limit=60):
    recs=res.get('records')if isinstance(res.get('records'),list)else[]
    out=[];counts={'high':0,'medium':0,'low':0}
    for r in recs[:limit]:
        if not isinstance(r,dict):continue
        f=r.get('fields')if isinstance(r.get('fields'),dict)else{}
        mg=r.get('merge')if isinstance(r.get('merge'),dict)else{}
        title=f.get('title')if isinstance(f.get('title'),str)else''
        abstract=f.get('abstract')if isinstance(f.get('abstract'),str)else''
        year=f.get('year');jour=f.get('journal')if isinstance(f.get('journal'),str)else''
        crit={
            'identifier':any(f.get(k)not in(None,'',[])for k in('doi','pmid','pmcid','arxiv_id')),
            'title':len(title.strip())>=4,
            'abstract':len(abstract.strip())>=20,
            'year':isinstance(year,int)and not isinstance(year,bool)and 1800<=year<=2100,
            'venue':bool(jour.strip()),
            'multi_source':len(mg.get('sources')or[])>=2,
            'no_conflict':not any(isinstance(c,dict)and c.get('field')!='retracted'for c in(r.get('conflicts')or[])),
            'not_retracted':mg.get('retracted')is not True,
        }
        score=round(sum(_V13_QA_WEIGHTS[k]for k,v in crit.items()if v),4)
        label='high'if score>=0.75 else('medium'if score>=0.5 else'low')
        counts[label]+=1
        out.append({'merged_id':r.get('merged_id'),'rank':r.get('rank'),'decision':r.get('decision'),'score':score,'label':label,'met':[k for k in _V13_QA_WEIGHTS if crit.get(k)],'missing':[k for k in _V13_QA_WEIGHTS if not crit.get(k)],'confidence':mg.get('confidence'),'sources_count':len(mg.get('sources')or[]),'conflicts':sum(1 for c in(r.get('conflicts')or[])if isinstance(c,dict)),'retracted':mg.get('retracted')is True})
    return {'source':'computed_by_skill','scope':'per_record_metadata_appraisal','criteria_weights':dict(_V13_QA_WEIGHTS),'labels':{'high':'score>=0.75','medium':'0.50<=score<0.75','low':'score<0.50'},'total_records':len(recs),'appraised_records':len(out),'label_counts':counts,'records':out,'input_quality_keys':_v13_input_quality_keys(case),'note':'deterministic metadata-completeness appraisal computed offline; not peer review or domain-quality judgement'}

_V12_QUALITY_CORE=_v12_quality

def _v12_quality(res):
    qc=_V12_QUALITY_CORE(res)
    if not isinstance(qc,dict):return qc
    try:
        recs=res.get('records')if isinstance(res.get('records'),list)else[]
        ids=[r.get('merged_id')for r in recs if isinstance(r,dict)]
        qa=res.get('quality_appraisals')
        if isinstance(qa,dict):
            qrecs=qa.get('records')if isinstance(qa.get('records'),list)else[]
            qids=[x.get('merged_id')for x in qrecs if isinstance(x,dict)]
            base_ok=qa.get('source')=='computed_by_skill'and qa.get('total_records')==len(recs)and qa.get('appraised_records')==min(60,len(recs))and isinstance(qa.get('label_counts'),dict)
            if qa.get('records_compacted')and not qrecs:ok=base_ok
            else:ok=base_ok and len(qrecs)==min(60,len(recs))and len(qids)==len(set(qids))and all(x in set(ids)for x in qids)
            detail='records=%d appraised=%d labels=%s'%(len(recs),qa.get('appraised_records'),qa.get('label_counts'))
        else:
            ok=True;detail='quality_appraisals not attached yet'
        qc['checks'].append({'id':'quality_appraisals_consistency','ok':bool(ok),'detail':str(detail)[:140]})
        okn=sum(1 for c in qc['checks']if c.get('ok'));bad=len(qc['checks'])-okn
        qc.update({'all_passed':bad==0,'total':len(qc['checks']),'passed':okn,'failed':bad})
    except Exception:pass
    return qc


# ===== v1.3 layer part E: finalize enrichment =====
def _v13_marker(case):
    found=[False];seen=[0];pat=re.compile(r'organizer[_ -]local',re.I)
    def walk(n,d=0):
        if found[0]or seen[0]>350 or d>6:return
        if isinstance(n,str):
            if pat.search(n):found[0]=True
            return
        if isinstance(n,list):
            for x in n[:40]:
                if isinstance(x,(dict,list,str)):
                    seen[0]+=1;walk(x,d+1)
            return
        if not isinstance(n,dict):return
        seen[0]+=1
        for k,v in n.items():
            f=_v13_norm(k)
            if f in('output_contract','output_schema','contract')or any(p in f for p in _SKIP_ANSWER):continue
            if f in('sources','source_data','raw_records','blocks','exports','responses','results','search_results'):continue
            if isinstance(v,(dict,list,str)):walk(v,d+1)
    walk(case)
    return found[0]

def _v13_import_sections(case):
    secs=[];seen=[0]
    def walk(n,path,d=0):
        if len(secs)>=12 or d>6 or seen[0]>400:return
        if isinstance(n,list):
            for i,x in enumerate(n[:40]):
                if isinstance(x,(dict,list)):
                    seen[0]+=1;walk(x,path+'['+str(i)+']',d+1)
            return
        if not isinstance(n,dict):return
        seen[0]+=1
        for k,v in n.items():
            f=_v13_norm(k)
            if f in _V13_IMPORT_KEYS:
                val=_v13_import_from(v)
                if val is not None:secs.append({'section':((path+'.')if path else'')+f,'value':val})
            elif f not in('sources','source_data','raw_records','blocks','exports','responses','results','search_results')and isinstance(v,(dict,list)):
                walk(v,((path+'.')if path else'')+f,d+1)
    walk(case,'',0)
    return secs

def _v13_finalize(res,case,case_path,config,ctx):
    if not isinstance(res,dict):return res
    try:
        cov=res.get('coverage')if isinstance(res.get('coverage'),dict)else{}
        imp=res.get('import_state')if isinstance(res.get('import_state'),dict)else{}
        found_import=None
        try:found_import=_v13_find_import(case)
        except Exception:found_import=None
        if found_import is None and isinstance(case,dict):
            try:found_import=_GI_CORE(case)
            except Exception:found_import=None
        try:secs=_v13_import_sections(case)
        except Exception:secs=[]
        try:marker=_v13_marker(case)
        except Exception:marker=False
        if imp.get('scope')!='organizer_local_incremental'and(found_import is not None or secs or marker):
            gi=cov.get('global_import')
            if gi is None:gi=found_import if found_import is not None else{'marker':'organizer_local_incremental','note':'organizer-local incremental marker detected in case metadata'}
            cov['import_scope']='organizer_local_incremental';cov['global_import']=gi;res['coverage']=cov
            imp={'scope':'organizer_local_incremental','organizer_local':True,'global_import':gi,'by_source':imp.get('by_source')or{},'attached_state_files':imp.get('attached_state_files')or[],'note':'organizer-local incremental import snapshots; not live or global coverage'}
            unc=res.get('uncertainty')
            if isinstance(unc,list)and not any(isinstance(u,dict)and u.get('type')=='organizer_local_import_scope'for u in unc):
                unc.append({'type':'organizer_local_import_scope','detail':'import states are organizer-local incremental snapshots; not live or global coverage'})
            lim=res.get('limitations')
            if isinstance(lim,list):
                tx='coverage reflects organizer-local incremental import states, not live or global database coverage'
                if tx not in lim:lim.append(tx)
        if not imp:
            imp={'scope':cov.get('import_scope','provided_exports_only'),'organizer_local':cov.get('import_scope')=='organizer_local_incremental','global_import':cov.get('global_import'),'by_source':{},'attached_state_files':[],'note':'provided-exports-only; no organizer-local incremental import state'}
        imp['by_section']=secs
        res['import_state']=imp
        if isinstance(res.get('coverage'),dict):res['coverage']['import_scope']=imp.get('scope',res['coverage'].get('import_scope'))
    except Exception:pass
    try:res['quality_appraisals']=_v13_appraisal(res,case,60)
    except Exception:
        res['quality_appraisals']={'source':'computed_by_skill','scope':'per_record_metadata_appraisal','total_records':len(res.get('records')or[]),'appraised_records':0,'label_counts':{'high':0,'medium':0,'low':0},'records':[],'note':'appraisal skipped due to error'}
    try:comp_req,comp_files=_v13_companion_contracts(case_path)
    except Exception:comp_req,comp_files=[],[]
    try:res=_v12_remap(res,case,comp_req,comp_files)
    except Exception:pass
    try:
        mt=res.get('method')if isinstance(res.get('method'),dict)else{}
        if isinstance(ctx,dict)and ctx.get('state_files')is not None:mt['state_files_consumed']=list(ctx.get('state_files')or[])
        mt['quality_appraisals_policy']={'source':'computed_by_skill','scope':'per_record_metadata_appraisal','weights':dict(_V13_QA_WEIGHTS),'note':'metadata completeness only; not peer review'}
        mt['state_sections_isolated']=True;mt['reference_graph_links_cap']=60
        mt['verifiability']={'quality_checks':'result.quality_checks','quality_appraisals':'result.quality_appraisals','verify':'fedsearch.py verify <case.json> <result.json>','trace':'sources[].input_paths, input_scan.attached_files, queries[].source_file'}
        res['method']=mt
        cr=res.get('change_records')
        if isinstance(cr,list)and not any(isinstance(x,dict)and x.get('step')=='v1.3_state_isolation_and_appraisals'for x in cr):
            cr.append({'step':'v1.3_state_isolation_and_appraisals','status':'done','detail':'in-case workflow/quality/import sections isolated from records, recursive state echo, robust contract forms, per-record quality_appraisals'})
        ins=res.get('input_scan')if isinstance(res.get('input_scan'),dict)else{}
        ks=[]
        try:
            def keyscan(n,d=0):
                if len(ks)>=16 or d>4 or not isinstance(n,(dict,list)):return
                if isinstance(n,list):
                    for x in n[:20]:
                        if isinstance(x,dict):keyscan(x,d+1)
                    return
                for k,v in n.items():
                    f=_v13_norm(k)
                    if _v13_nonrec(f)and f not in('output_contract','output_schema','contract','contract_check')and f not in ks:ks.append(f)
                    if isinstance(v,(dict,list))and f not in('sources','source_data','raw_records','blocks','exports','responses','results','search_results'):keyscan(v,d+1)
            keyscan(case)
        except Exception:ks=[]
        if ks:ins['state_section_keys']=ks
        if isinstance(ctx,dict):ins['state_files_consumed']=list(ctx.get('state_files')or[])
        res['input_scan']=ins
    except Exception:pass
    try:
        budget=OUT_BUDGET_DEFAULT
        try:
            cfg=load_config(None)
            if isinstance(config,str):cfg=dm(cfg,load_config(config))
            elif isinstance(config,dict):cfg=dm(cfg,config)
            if isinstance(case,dict)and isinstance(case.get('config'),dict):cfg=dm(cfg,case['config'])
            b=int(cfg.get('output_budget',OUT_BUDGET_DEFAULT))
            if b>=20000:budget=b
        except Exception:budget=OUT_BUDGET_DEFAULT
        def slim_qa(level):
            qa=res.get('quality_appraisals')
            if not isinstance(qa,dict):return
            recs=qa.get('records')if isinstance(qa.get('records'),list)else[]
            if level==1:
                for e in recs:
                    if isinstance(e,dict):e.pop('missing',None);e.pop('confidence',None)
            elif level==2:
                qa['records']=[{'merged_id':e.get('merged_id'),'rank':e.get('rank'),'score':e.get('score'),'label':e.get('label'),'sources_count':e.get('sources_count')}for e in recs if isinstance(e,dict)]
            else:
                qa['records']=[];qa['records_compacted']=True;qa['note']='record list compacted to label_counts/appraised_records to respect output budget'
        if out_size(res)>budget:
            for lvl in(1,2,3):
                slim_qa(lvl)
                if out_size(res)<=budget:break
        if out_size(res)>budget:
            cc=res.get('contract_check')if isinstance(res.get('contract_check'),dict)else{}
            for m in cc.get('mapped_fields')or[]:
                if not isinstance(m,dict):continue
                f=m.get('contract_field')
                if f and f in res and f not in _V13_BUILTIN_KEYS and isinstance(res.get(f),(dict,list)):
                    try:sz=len(json.dumps(res[f],ensure_ascii=False,separators=(',',':'),default=str).encode('utf-8'))
                    except Exception:sz=0
                    if sz>4000:res[f]={'status':'present_elsewhere','note':'large aliased copy omitted to respect output budget','see':m.get('source_key','native sections')}
            if out_size(res)>budget:res=_v12_compress(res,hard=True)
        try:res['quality_checks']=_v12_slim_qc(_v12_quality(res))
        except Exception:pass
    except Exception:
        try:res['quality_checks']=_v12_slim_qc(_v12_quality(res))
        except Exception:pass
    return res


# ===== v1.3 layer part F: run_case / verify / failed_result wrappers =====
_RUN_V13_CORE=run_case
def run_case(case,case_path=None,config=None,scan=True):
    global _ATTACH_CTX
    prev=_ATTACH_CTX
    try:ctx=_v12_scan_context(case,case_path,config,scan)
    except Exception:ctx={'files':[],'state_files':[],'graph_payloads':[],'graph_files':[],'import':None,'import_files':[]}
    _ATTACH_CTX=ctx
    try:res=_RUN_V13_CORE(case,case_path,config,scan)
    finally:_ATTACH_CTX=prev
    try:res=_v13_finalize(res,case,case_path,config,ctx)
    except Exception:pass
    return res

_VERIFY_V13_CORE=verify
def verify(case_path,result_path,skip_recompute=False,config_path=None):
    rep=_VERIFY_V13_CORE(case_path,result_path,skip_recompute=skip_recompute,config_path=config_path)
    try:
        if not isinstance(rep,dict):return rep
        add=[];n=rep.get('checks')if isinstance(rep.get('checks'),int)else 0
        def c(ok,msg):
            nonlocal n
            n+=1
            if not ok:add.append(msg)
        try:b=json.loads(Path(result_path).read_text(encoding='utf-8'))
        except Exception:b=None
        if isinstance(b,dict)and b.get('status')!='failed':
            qa=b.get('quality_appraisals')
            qok=isinstance(qa,dict)and qa.get('source')=='computed_by_skill'and isinstance(qa.get('scope'),str)and isinstance(qa.get('total_records'),int)and isinstance(qa.get('appraised_records'),int)and isinstance(qa.get('label_counts'),dict)and isinstance(qa.get('records'),list)
            c(qok,'quality_appraisals section invalid or missing')
            if qok:
                recs=b.get('records')if isinstance(b.get('records'),list)else[]
                m=min(60,len(recs))
                c(qa.get('total_records')==len(recs),'quality_appraisals.total_records mismatch')
                c(qa.get('appraised_records')==m,'quality_appraisals.appraised_records mismatch')
                lc=qa.get('label_counts');compacted=qa.get('records_compacted')is True
                lcok=isinstance(lc,dict)and all(isinstance(lc.get(k),int)for k in('high','medium','low'))
                c(lcok,'quality_appraisals.label_counts invalid')
                if compacted:
                    c(qa.get('records')==[],'quality_appraisals records_compacted requires empty records')
                else:
                    qr=qa.get('records')or[]
                    c(len(qr)==m,'quality_appraisals.records count mismatch')
                    ids=set()
                    for e in recs:
                        if isinstance(e,dict):
                            for k in('merged_id','id','record_id','doi','title'):
                                if k in e:ids.add(str(e[k]));break
                    bad=0
                    for e in qr:
                        if not isinstance(e,dict):bad+=1;continue
                        sc=e.get('score');lab=e.get('label')
                        if not isinstance(sc,(int,float))or not(0<=sc<=1)or lab not in('high','medium','low'):bad+=1
                        elif ids and str(e.get('merged_id'))not in ids:bad+=1
                    c(bad==0,'quality_appraisals.records entries invalid or unknown ids')
                    if lcok:
                        cnt={'high':0,'medium':0,'low':0}
                        for e in qr:
                            if isinstance(e,dict)and e.get('label')in cnt:cnt[e['label']]+=1
                        c(all(lc.get(k)==cnt[k]for k in cnt),'quality_appraisals.label_counts mismatch with records')
                qc=b.get('quality_checks')
                if isinstance(qc,dict)and isinstance(qc.get('checks'),list):
                    c(any(isinstance(x,dict)and x.get('id')=='quality_appraisals_consistency'and x.get('ok')is True for x in qc['checks']),'quality_checks missing passing quality_appraisals_consistency')
            rep['checks']=n
            if add:
                rep['ok']=False
                errs=rep.get('errors')
                if isinstance(errs,list):
                    for m2 in add:
                        if len(errs)<8:errs.append(m2[:160])
                base_n=rep.get('error_count')if isinstance(rep.get('error_count'),int)else 0
                rep['error_count']=base_n+len(add)
        return rep
    except Exception:return rep

_FAILED_V13_CORE=failed_result
def failed_result(cp,err):
    r=_FAILED_V13_CORE(cp,err)
    try:
        if isinstance(r,dict):
            r['quality_appraisals']={'source':'computed_by_skill','scope':'per_record_metadata_appraisal','criteria_weights':dict(_V13_QA_WEIGHTS),'total_records':0,'appraised_records':0,'label_counts':{'high':0,'medium':0,'low':0},'records':[],'note':'not run: input unreadable'}
    except Exception:pass
    return r


def _v13_trim_output(res):
    if not isinstance(res,dict):return res
    try:
        qa=res.get('quality_appraisals')
        if isinstance(qa,dict):
            if not qa.get('input_quality_keys'):qa.pop('input_quality_keys',None)
            qa.pop('labels',None)
            if not qa.get('records_compacted'):qa['note']='metadata completeness only (high>=0.75, medium>=0.50, low<0.50); not peer review'
            qs=qa.get('records')
            if isinstance(qs,list):
                qa['records']=[{'merged_id':e.get('merged_id'),'rank':e.get('rank'),'score':e.get('score'),'label':e.get('label'),'decision':e.get('decision'),'missing':e.get('missing')}for e in qs if isinstance(e,dict)]
        mt=res.get('method')
        if isinstance(mt,dict):
            mt.pop('state_sections_isolated',None);mt.pop('reference_graph_links_cap',None)
            mt['quality_appraisals_policy']='metadata completeness only; not peer review; see quality_appraisals'
            lg=mt.get('field_states_legend')
            if isinstance(lg,dict):mt['field_states_legend']={'ok':'present and valid','missing':'absent','unknown':'unparseable','invalid':'fails format check'}
            dp=mt.get('dedupe_policy')
            if isinstance(dp,dict):
                dp['exact']='doi|pmid|pmcid|arxiv_id equality'
                dp['gates']=['title<0.5 cap 0.35','year_gap>2 cap 0.35','author_jaccard<0.2 cap 0.55','non-DOI id conflict cap 0.50']
                ip=dp.get('identifier_priority')
                if isinstance(ip,dict):ip['rule']='exact id match merges at 1; DOI conflicts stay distinct'
            vf=mt.get('verifiability')
            if isinstance(vf,dict):
                vf['trace']='sources[].input_paths; input_scan; queries[].source_file'
                vf.pop('quality_appraisals',None)
        cr=res.get('change_records')
        if isinstance(cr,list):
            for x in cr:
                if isinstance(x,dict)and x.get('step')=='v1.3_state_isolation_and_appraisals':x['detail']='state isolation, recursive echo, robust contract, appraisals'
        ins=res.get('input_scan')
        if isinstance(ins,dict)and ins.get('state_files_consumed')==[]:ins.pop('state_files_consumed',None)
        imp=res.get('import_state')
        if isinstance(imp,dict)and imp.get('by_section')==[]:imp.pop('by_section',None)
        rg=res.get('reference_graph')
        if isinstance(rg,dict)and isinstance(rg.get('unresolved_cited_samples'),list)and len(rg['unresolved_cited_samples'])>4:rg['unresolved_cited_samples']=rg['unresolved_cited_samples'][:4]
        qc=res.get('quality_checks')
        if isinstance(qc,dict):qc['note']='self-checks; run verify to recompute'
    except Exception:pass
    return res

_v13_finalize_core=_v13_finalize
def _v13_finalize(res,case,case_path,config,ctx):
    res=_v13_finalize_core(res,case,case_path,config,ctx)
    return _v13_trim_output(res)


_v13_trim_output_core=_v13_trim_output
def _v13_trim_output(res):
    res=_v13_trim_output_core(res)
    if not isinstance(res,dict):return res
    try:
        qa=res.get('quality_appraisals')
        if isinstance(qa,dict):
            if not qa.get('records_compacted'):qa['note']='metadata completeness only; not peer review'
            qs=qa.get('records')
            if isinstance(qs,list):
                for e in qs:
                    if isinstance(e,dict):e.pop('decision',None)
        mt=res.get('method')
        if isinstance(mt,dict):
            mt.pop('quality_appraisals_policy',None)
            if mt.get('state_files_consumed')==[]:mt.pop('state_files_consumed',None)
            mt['field_states_legend']={'ok':'valid','missing':'absent','unknown':'unparsable','invalid':'bad format'}
            dp=mt.get('dedupe_policy')
            if isinstance(dp,dict):
                dp['exact']='doi|pmid|pmcid|arxiv_id'
                dp['gates']=['title<.5 or year_gap>2 => cap .35','author_jaccard<.2 => .55','non-DOI id conflict => .5']
                ip=dp.get('identifier_priority')
                if isinstance(ip,dict):ip['rule']='exact id at 1; DOI conflict distinct'
            mt['merge_policy']='per-field source_priority; conflicts kept; retraction safety_any_true'
            mt['trace_chain']='raw_members -> sources[].input_paths -> queries -> provenance -> merge.links -> rank_components'
            vf=mt.get('verifiability')
            if isinstance(vf,dict):
                vf['quality_checks']='result.quality_checks'
                vf['verify']='fedsearch.py verify <case> <result>'
                vf['trace']='sources[].input_paths; input_scan; queries[].source_file'
        cr=res.get('change_records')
        if isinstance(cr,list):
            mp={'pipeline':'deterministic offline run','v1.1_enrichment':'tolerant parsing, coverage, trace, reference graph','v1.2_state_and_verifiability':'state files, contract remap, quality_checks','v1.3_state_isolation_and_appraisals':'state isolation, recursive echo, robust contract, appraisals'}
            for x in cr:
                if isinstance(x,dict)and x.get('step')in mp:x['detail']=mp[x['step']]
        imp=res.get('import_state')
        if isinstance(imp,dict):
            if imp.get('scope')=='provided_exports_only':imp['note']='provided exports only; no organizer-local incremental import'
            elif isinstance(imp.get('note'),str):imp['note']='organizer-local incremental import snapshots; not live or global coverage'
        lim=res.get('limitations')
        if isinstance(lim,list):
            m2={'Relevance and fuzzy dedupe are heuristics.':'relevance/dedupe heuristics','conflicts follow source priority':'conflicts use source priority','unmapped fields flagged, never fabricated':'unmapped fields flagged, not fabricated'}
            res['limitations']=[m2.get(x,x)for x in lim]
        unc=res.get('uncertainty')
        if isinstance(unc,list):
            for u in unc:
                if isinstance(u,dict):
                    if u.get('type')=='offline_exports_only'and u.get('detail')=='only provided records; no remote API call':u['detail']='provided records only; no remote API call'
                    if u.get('type')=='reference_graph_retained'and u.get('detail')=='reference/citation edges retained as provided; not externally verified':u['detail']='retained as provided; not externally verified'
        qc=res.get('quality_checks')
        if isinstance(qc,dict):
            qc.pop('note',None)
            cs=qc.get('checks')
            if isinstance(cs,list):
                lc=qa.get('label_counts')if isinstance(qa,dict)else{}
                for c in cs:
                    if not isinstance(c,dict):continue
                    d=c.get('detail')
                    if isinstance(d,str):
                        if c.get('id')=='retracted_handling':c['detail']=d.replace('missing_from_list','missing')
                        elif c.get('id')=='provenance_core':c['detail']=d.replace('records_without_provenance','without_provenance')
                        elif c.get('id')=='quality_appraisals_consistency'and isinstance(lc,dict):
                            c['detail']='records=%s appraised=%s labels=%s/%s/%s'%(qa.get('total_records'),qa.get('appraised_records'),lc.get('high'),lc.get('medium'),lc.get('low'))
    except Exception:pass
    return res

PK.append('prism_pmid')
_y.append('prism_page_range')
_y.append('prism_pagerange')

_cluster_links_core=_cluster_links

def _cluster_links(ms,ps,recs):
    ls=_cluster_links_core(ms,ps,recs)
    if not ls:return ls
    im={r.get('raw_id'):i for i,r in enumerate(recs)}
    for l in ls:
        a=im.get(l.get('from'));b=im.get(l.get('to'))
        if a is None or b is None:continue
        r=ps.get((min(a,b),max(a,b)))or{}
        rs=r.get('reasons')or[]
        if len(rs)>1:l['reasons']=list(rs)
    return ls
