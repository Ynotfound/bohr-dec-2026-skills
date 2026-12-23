import json,sys
from pathlib import Path
H=Path(__file__).resolve().parent
if str(H)not in sys.path:sys.path.insert(0,str(H))
import fs_core as C
US='usage: fedsearch.py {inspect,run,verify,compare,demo} [case] [result] [options] (no case: auto /input/case.json)'
def wj(p,o):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 p.write_text(C.dumps_out(o),encoding='utf-8',newline='\n')
def cg(o):
 c=o.get('config')
 return json.loads(Path(c).read_text(encoding='utf-8'))if c else None
def sh(o):return json.dumps(o,ensure_ascii=False,separators=(',',':'))
def err(e):return sh({'ok':False,'error':type(e).__name__+': '+str(e)[:200]})
def dc():
 for p in(Path('/input/case.json'),Path('case.json')):
  if p.is_file():return str(p)
 try:
  xs=sorted(x for x in Path('/input').glob('*.json')if x.is_file())
  if xs:return str(xs[0])
 except Exception:pass
 return '/input/case.json'
def do():
 p=Path('/app/output')
 return str(p)if p.is_dir()else 'out'
def main(argv=None):
 a=list(sys.argv[1:]if argv is None else argv)
 if not a or a[0]not in('inspect','run','verify','compare','demo'):
  print(US);return 2
 cmd=a.pop(0);pos=[];o={};i=0
 while i<len(a):
  x=a[i];i+=1
  if x in('--no-scan','--skip-recompute'):o[x[2:].replace('-','_')]=True
  elif x.startswith('--'):
   if i>=len(a):print(US);return 2
   o[x[2:].replace('-','_')]=a[i];i+=1
  else:pos.append(x)
 try:
  if cmd=='inspect':
   if len(pos)>1:print(US);return 2
   if not pos:pos=[dc()]
   try:c=C.load_case(pos[0])
   except Exception as e:print(err(e));return 2
   print(sh(C.inspect_case(c,pos[0],cg(o))));return 0
  if cmd=='run':
   if len(pos)>1:print(US);return 2
   if not pos:pos=[dc()]
   out=Path(o.get('out')or do())/'result.json'
   try:c=C.load_case(pos[0])
   except Exception as e:
    r=C.failed_result(pos[0],e);wj(out,r)
    print(sh({'status':'failed','error':type(e).__name__+': '+str(e)[:200],'result':str(out)}));return 2
   r=C.run_case(c,pos[0],cg(o),not o.get('no_scan'));wj(out,r)
   print(sh({'result':str(out),'case_id':r['case_id'],'status':r['status'],'summary':r['summary'],'unmapped':(r.get('contract_check',{}).get('unmapped_fields')or[])[:10],'truncated':bool(r.get('output_budget',{}).get('truncated'))}));return 0
  if cmd=='verify':
   if len(pos)>2:print(US);return 2
   if not pos:pos=[dc()]
   if len(pos)==1:pos.append(str(Path(do())/'result.json'))
   r=C.verify(pos[0],pos[1],skip_recompute=bool(o.get('skip_recompute')),config_path=o.get('config'))
   print(sh(r));return 0 if r.get('ok')else 1
  if cmd=='compare':
   if len(pos)>1:print(US);return 2
   if not pos:pos=[dc()]
   c=C.load_case(pos[0]);r=C.compare_naive(c,pos[0],cg(o))
   if o.get('out'):wj(o['out'],r)
   print(sh(r));return 0
  if len(pos)>1:print(US);return 2
  b=Path(pos[0])if pos else Path('demo-out');b.mkdir(parents=True,exist_ok=True)
  cp=H.parent/'assets'/'demo_case.json';c=C.load_case(cp)
  r=C.run_case(c,cp,None,True);wj(b/'result.json',r)
  cm=C.compare_naive(c,cp,None);wj(b/'compare.json',cm)
  v=C.verify(str(cp),str(b/'result.json'),skip_recompute=False);wj(b/'verify.json',v)
  print(sh({'result':str(b/'result.json'),'status':r['status'],'summary':r['summary'],'compare':cm,'verify_ok':v['ok'],'verify_errors':v['errors']}))
  return 0 if v['ok']else 1
 except BrokenPipeError:
  return 0
 except Exception as e:
  print(err(e));return 2
if __name__=='__main__':sys.exit(main())
